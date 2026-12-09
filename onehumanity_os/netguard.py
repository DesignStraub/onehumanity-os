"""Netzsperre für Web-Kacheln (E2): eigene cgroup + nftables "socket cgroupv2".

Aufbau:
  - Der Sitzungsdienst läuft mit Delegate=yes: sein cgroup-Teilbaum gehört dem
    Benutzer der Oberfläche.
  - Vor dem Start legt dieser Schritt (als root, ExecStartPre=+) die Unter-cgroup
    "web" an, übergibt sie dem Benutzer und lädt die nft-Regeln für genau diesen Pfad.
  - Web-Kacheln starten über cgexec.py: der Prozess tritt zuerst in seine eigene
    cgroup unter "web" ein (web/<kachel>, Stromsparen S2) und startet erst dann cog.
    Geht das nicht, startet die Kachel nicht (fail-closed). Die Regel prüft den
    Vorfahren auf der Ebene von "web" und greift so für jede Kachel darunter.
  - Daemon, Sway, Shell und System-Kacheln laufen in der Unter-cgroup "kern"
    (cgroups.py; der Daemon zieht beim Start selbst um) und erreichen den Daemon.

nft löst den cgroup-Pfad beim Laden der Regel in eine Kennung auf. Deshalb wird
die Tabelle bei jedem Dienststart neu geladen, nachdem "web" angelegt ist.

Netz des Dienstes (A4, App-Store): Alles in der cgroup des Dienstes außer "web"
(Daemon, Sway, Shell, System-Kacheln) erreicht außer Loopback nur die GitHub-Hosts,
Port 443. Deren Adressen trägt dnsmasq beim Auflösen in die Sets github4/github6 der
Tabelle onehumanity_os_dienst ein (nftset, onehumanity-os-dns-github.service). Die Sets
bleiben beim Neuladen der Regeln stehen: dnsmasq trägt nur bei Antworten von außen ein,
nicht bei Antworten aus dem Cache. Seit U2 (Updater) darf der Dienst außerdem deb.debian.org,
Port 443 (Release-Datei für den großen Sprung; Sets debian4/debian6, ebenso von dnsmasq gefüllt).

Netz von apt (U2): apt-daily.service und apt-daily-upgrade.service erreichen außer dem DNS-Resolver
nur deb.debian.org, Port 443. Ihre cgroup gibt es nur, solange sie laufen; deshalb lädt jeder Lauf
seine Kette selbst (ExecStartPre, Aufruf "apt"). Geht das nicht, läuft apt nicht (fail-closed).
Ebenso der Programm-Dienst (3i S1, onehumanity-os-programme.service): Er installiert flatpak mit apt.
Seit 3i S2 darf er außerdem dl.flathub.org, Port 443 (Programme laden; Sets flathub4/flathub6, ebenso von
dnsmasq gefüllt). Die Ketten der apt-Dienste bleiben dabei, wie sie sind.

Aufruf (root): python3 -m onehumanity_os.netguard setup --user one [--erlaube-loopback-port 8099]
               python3 -m onehumanity_os.netguard sets   (nur Tabelle und Sets, vor dnsmasq)
               python3 -m onehumanity_os.netguard apt    (ExecStartPre der apt-Dienste)
"""
from __future__ import annotations

import argparse
import os
import pwd
import re
import subprocess
import sys

TABLE = "onehumanity_os"
WEB = "web"
CGROOT = "/sys/fs/cgroup"
RESOLVER = "127.0.0.53"  # dnsmasq mit Werbeblocker (resolved dahinter auf 127.0.0.3, für Kacheln gesperrt)
DIENST_TABLE = "onehumanity_os_dienst"
GITHUB_DNS = "127.0.0.4"  # dnsmasq nur für die Hosts mit Netzsperre, trägt in die Sets ein (für Kacheln gesperrt)
NFT = "/usr/sbin/nft"
KERN = "kern"  # Daemon und Oberfläche (cgroups.py, S2)
DEBIAN_HOSTS = ("deb.debian.org",)  # einziger Spiegel in /etc/apt/mirrors/*.list (U2)
FLATHUB_HOSTS = ("dl.flathub.org",)  # Quelle der Desktop-Programme (flathub.URL), nur für den Programm-Dienst (3i S2)
# Nur diese cgroups bekommen eine apt-Kette (Name der Kette je Dienst); sonst startet der Lauf nicht.
# Der Programm-Dienst (3i S1) installiert flatpak mit apt; seit S2 darf nur er zusätzlich Flathub (FLATHUB_KETTE).
APT_DIENSTE = {"system.slice/apt-daily.service": "apt_daily",
               "system.slice/apt-daily-upgrade.service": "apt_daily_upgrade",
               "system.slice/onehumanity-os-programme.service": "programme"}
FLATHUB_KETTE = "programme"

BLOCK4 = ("0.0.0.0/8", "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
BLOCK6 = ("::/128", "::1/128", "fe80::/10", "fc00::/7")

_PATH_RE = re.compile(r"^[A-Za-z0-9@_.\-\\]+(/[A-Za-z0-9@_.\-\\]+)*$")


def own_cgroup(proc_self_cgroup="/proc/self/cgroup"):
    """cgroup-v2-Pfad der eigenen Unit, ohne führenden Schrägstrich (ohne ".control" und "kern")."""
    with open(proc_self_cgroup) as f:
        for line in f:
            if line.startswith("0::"):
                path = line.strip()[3:].lstrip("/")
                # Mit Delegate=yes laufen ExecStartPre & Co. in "<unit>/.control";
                # die Web-cgroup gehört aber unter die cgroup der Unit selbst.
                # Der Daemon selbst zieht in "<unit>/kern" um (S2); auch dann zählt die Unit.
                for unter in ("/.control", "/" + KERN):
                    if path.endswith(unter):
                        path = path[: -len(unter)]
                        break
                return path
    raise RuntimeError("kein cgroup v2")


def ruleset(web_path, allow_loopback_ports=()):
    """nft-Regeln (Text) für die Web-cgroup. Reine Funktion, unit-getestet."""
    if not _PATH_RE.match(web_path):
        raise ValueError("ungültiger cgroup-Pfad: %r" % web_path)
    ports = sorted({int(p) for p in allow_loopback_ports})
    for p in ports:
        if not 1 <= p <= 65535:
            raise ValueError("ungültiger Port: %r" % p)
    level = web_path.count("/") + 1
    lines = [
        "table inet %s {" % TABLE,
        "  chain output {",
        "    type filter hook output priority filter; policy accept;",
        '    socket cgroupv2 level %d "%s" jump web' % (level, web_path),
        "  }",
        "  chain web {",
        "    # Nur der lokale DNS-Resolver auf Loopback",
        "    ip daddr %s udp dport 53 accept" % RESOLVER,
        "    ip daddr %s tcp dport 53 accept" % RESOLVER,
    ]
    if ports:
        lines.append("    # Nur Profil dev: Testserver der automatischen Tests")
        lines.append("    ip daddr 127.0.0.1 tcp dport { %s } accept" % ", ".join(map(str, ports)))
    lines += [
        "    ip daddr { %s } counter reject with icmp admin-prohibited" % ", ".join(BLOCK4),
        "    ip6 daddr { %s } counter reject with icmpv6 admin-prohibited" % ", ".join(BLOCK6),
        "  }",
        "}",
    ]
    return "\n".join(lines) + "\n"


def sets_text():
    """Tabelle des Dienstes mit den Sets für die Adressen der GitHub-Hosts, von deb.debian.org und (3i S2) von
    dl.flathub.org. Laden legt an, was fehlt; vorhandene Einträge bleiben."""
    return ("table inet %s {\n"
            "  set github4 { type ipv4_addr; }\n"
            "  set github6 { type ipv6_addr; }\n"
            "  set debian4 { type ipv4_addr; }\n"
            "  set debian6 { type ipv6_addr; }\n"
            "  set flathub4 { type ipv4_addr; }\n"
            "  set flathub6 { type ipv6_addr; }\n"
            "}\n" % DIENST_TABLE)


def dienst_ruleset(dienst_path):
    """nft-Regeln für die cgroup des Dienstes ohne ihre Web-cgroup (A4). Reine Funktion, unit-getestet.

    Außer Loopback (Daemon-API, DNS, Testserver im Profil dev) nur die GitHub-Hosts auf Port 443. Lädt die
    Ketten neu (neue cgroup-Kennung), leert aber nie die Sets."""
    if not _PATH_RE.match(dienst_path):
        raise ValueError("ungültiger cgroup-Pfad: %r" % dienst_path)
    t = DIENST_TABLE
    level = dienst_path.count("/") + 1
    lines = [
        "table inet %s {" % t,
        "  chain output { type filter hook output priority filter; policy accept; }",
        "  chain dienst { }",
        "}",
        "flush chain inet %s output" % t,
        "flush chain inet %s dienst" % t,
        "table inet %s {" % t,
        "  chain output {",
        "    # Web-Kacheln und Apps: eigene Regeln in der Tabelle %s" % TABLE,
        '    socket cgroupv2 level %d "%s/%s" accept' % (level + 1, dienst_path, WEB),
        '    socket cgroupv2 level %d "%s" jump dienst' % (level, dienst_path),
        "  }",
        "  chain dienst {",
        "    # Loopback: Daemon-API, DNS (%s), Testserver im Profil dev" % RESOLVER,
        "    ip daddr 127.0.0.0/8 accept",
        "    ip6 daddr ::1 accept",
        "    # App-Store: Adressen der GitHub-Hosts, von dnsmasq beim Auflösen eingetragen (nftset)",
        "    ip daddr @github4 tcp dport 443 accept",
        "    ip6 daddr @github6 tcp dport 443 accept",
        "    # Updater: Release-Datei von deb.debian.org (U2, nftset wie oben)",
        "    ip daddr @debian4 tcp dport 443 accept",
        "    ip6 daddr @debian6 tcp dport 443 accept",
        "    counter reject with icmpx admin-prohibited",
        "  }",
        "}",
    ]
    return sets_text() + "\n".join(lines) + "\n"


def apt_ruleset(apt_path):
    """nft-Regeln für einen Lauf von apt-daily oder apt-daily-upgrade (U2). Reine Funktion, unit-getestet.

    Außer dem DNS-Resolver nur deb.debian.org auf Port 443. Jeder der beiden Dienste hat eine eigene Kette,
    die nur seine cgroup prüft; beide springen in die gemeinsame Kette "apt". Lädt beide neu, nie die Sets.
    Der Programm-Dienst (3i) springt ebenso in "apt"; nur seine eigene Kette lässt vorher dl.flathub.org auf
    Port 443 durch (S2: Programme laden).
    Andere cgroups: ValueError (der Lauf startet dann nicht)."""
    kette = APT_DIENSTE.get(apt_path)
    if kette is None:
        raise ValueError("keine cgroup eines apt-Dienstes: %r" % apt_path)
    t = DIENST_TABLE
    cg = 'socket cgroupv2 level %d "%s"' % (apt_path.count("/") + 1, apt_path)
    flathub = []
    if kette == FLATHUB_KETTE:
        flathub = ["    # Flathub (3i S2): Adressen von dl.flathub.org, von dnsmasq beim Auflösen eingetragen (nftset)",
                   "    %s ip daddr @flathub4 tcp dport 443 accept" % cg,
                   "    %s ip6 daddr @flathub6 tcp dport 443 accept" % cg]
    lines = [
        "table inet %s {" % t,
        "  chain %s { type filter hook output priority filter; policy accept; }" % kette,
        "  chain apt { }",
        "}",
        "flush chain inet %s %s" % (t, kette),
        "flush chain inet %s apt" % t,
        "table inet %s {" % t,
        "  chain %s {" % kette,
    ] + flathub + [
        "    %s jump apt" % cg,
        "  }",
        "  chain apt {",
        "    # Loopback nur zum DNS-Resolver",
        "    ip daddr %s udp dport 53 accept" % RESOLVER,
        "    ip daddr %s tcp dport 53 accept" % RESOLVER,
        "    # Debian-Spiegel: Adressen von deb.debian.org, von dnsmasq beim Auflösen eingetragen (nftset)",
        "    ip daddr @debian4 tcp dport 443 accept",
        "    ip6 daddr @debian6 tcp dport 443 accept",
        "    counter reject with icmpx admin-prohibited",
        "  }",
        "}",
    ]
    return sets_text() + "\n".join(lines) + "\n"


def transaktion(dienst_path, allow_loopback_ports=()):
    """Alles, was setup() lädt, als eine nft-Transaktion (reine Funktion): Tabelle der Web-cgroup sicher
    anlegen, löschen (alte cgroup-Kennung weg) und neu laden; Ketten des Dienstes neu laden, Sets behalten.
    Schlägt ein Teil fehl, ändert nft nichts und der Dienst startet nicht."""
    web_path = (dienst_path + "/" + WEB) if dienst_path else WEB
    return ("table inet %s {}\ndelete table inet %s\n" % (TABLE, TABLE) + ruleset(web_path, allow_loopback_ports)
            + dienst_ruleset(dienst_path))


def setup(user, allow_loopback_ports=(), cgroot=CGROOT, nft=NFT):
    me = own_cgroup()
    text = transaktion(me, allow_loopback_ports)
    web_path = (me + "/" + WEB) if me else WEB
    web_dir = os.path.join(cgroot, web_path)
    pw = pwd.getpwnam(user)
    if not os.path.isdir(web_dir):
        os.mkdir(web_dir, 0o755)
    for name in ("", "cgroup.procs", "cgroup.threads", "cgroup.subtree_control"):
        os.chown(os.path.join(web_dir, name), pw.pw_uid, pw.pw_gid)
    subprocess.run([nft, "-f", "-"], input=text.encode(), check=True)
    return web_path


def main(argv):
    ap = argparse.ArgumentParser(prog="onehumanity_os.netguard")
    ap.add_argument("aktion", choices=["setup", "regeln", "sets", "apt"])
    ap.add_argument("--user", default="one")
    ap.add_argument("--erlaube-loopback-port", type=int, action="append", default=[])
    a = ap.parse_args(argv)
    if a.aktion == "regeln":
        sys.stdout.write(transaktion(own_cgroup(), a.erlaube_loopback_port))
        return 0
    if a.aktion == "sets":
        subprocess.run([NFT, "-f", "-"], input=sets_text().encode(), check=True)
        print("Sets für die GitHub-Hosts, deb.debian.org und dl.flathub.org bereit (Tabelle %s)" % DIENST_TABLE)
        return 0
    if a.aktion == "apt":
        pfad = own_cgroup()
        try:
            text = apt_ruleset(pfad)
        except ValueError as e:
            print("Netzsperre für apt nicht geladen: %s" % e, file=sys.stderr)
            return 1
        subprocess.run([NFT, "-f", "-"], input=text.encode(), check=True)
        ziele = "DNS, deb.debian.org und dl.flathub.org" if APT_DIENSTE.get(pfad) == FLATHUB_KETTE else "DNS und deb.debian.org"
        print("Netzsperre für %s: nur %s (Port 443)" % (pfad, ziele))
        return 0
    path = setup(a.user, a.erlaube_loopback_port)
    print("Netzsperre aktiv für cgroup %s, Dienst nur Loopback und GitHub" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
