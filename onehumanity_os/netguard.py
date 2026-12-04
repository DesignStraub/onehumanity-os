"""Netzsperre für Web-Kacheln (E2): eigene cgroup + nftables "socket cgroupv2".

Aufbau:
  - Der Sitzungsdienst läuft mit Delegate=yes: sein cgroup-Teilbaum gehört dem
    Benutzer der Oberfläche.
  - Vor dem Start legt dieser Schritt (als root, ExecStartPre=+) die Unter-cgroup
    "web" an, übergibt sie dem Benutzer und lädt die nft-Regeln für genau diesen Pfad.
  - Web-Kacheln starten über cgexec.py: der Prozess tritt zuerst in "web" ein und
    startet erst dann cog. Geht das nicht, startet die Kachel nicht (fail-closed).
  - Shell und Daemon bleiben in der Dienst-cgroup und erreichen den Daemon.

nft löst den cgroup-Pfad beim Laden der Regel in eine Kennung auf. Deshalb wird
die Tabelle bei jedem Dienststart neu geladen, nachdem "web" angelegt ist.

Aufruf (root): python3 -m onehumanity_os.netguard setup --user one [--erlaube-loopback-port 8099]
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

BLOCK4 = ("0.0.0.0/8", "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
BLOCK6 = ("::/128", "::1/128", "fe80::/10", "fc00::/7")

_PATH_RE = re.compile(r"^[A-Za-z0-9@_.\-\\]+(/[A-Za-z0-9@_.\-\\]+)*$")


def own_cgroup(proc_self_cgroup="/proc/self/cgroup"):
    """cgroup-v2-Pfad des eigenen Prozesses, ohne führenden Schrägstrich."""
    with open(proc_self_cgroup) as f:
        for line in f:
            if line.startswith("0::"):
                path = line.strip()[3:].lstrip("/")
                # Mit Delegate=yes laufen ExecStartPre & Co. in "<unit>/.control";
                # die Web-cgroup gehört aber unter die cgroup der Unit selbst.
                if path.endswith("/.control"):
                    path = path[: -len("/.control")]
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


def setup(user, allow_loopback_ports=(), cgroot=CGROOT, nft="/usr/sbin/nft"):
    me = own_cgroup()
    web_path = (me + "/" + WEB) if me else WEB
    web_dir = os.path.join(cgroot, web_path)
    pw = pwd.getpwnam(user)
    if not os.path.isdir(web_dir):
        os.mkdir(web_dir, 0o755)
    for name in ("", "cgroup.procs", "cgroup.threads", "cgroup.subtree_control"):
        os.chown(os.path.join(web_dir, name), pw.pw_uid, pw.pw_gid)
    # In einer Transaktion: Tabelle sicher anlegen, löschen (alte cgroup-Kennung weg), neu laden.
    text = "table inet %s {}\ndelete table inet %s\n" % (TABLE, TABLE) + ruleset(web_path, allow_loopback_ports)
    subprocess.run([nft, "-f", "-"], input=text.encode(), check=True)
    return web_path


def main(argv):
    ap = argparse.ArgumentParser(prog="onehumanity_os.netguard")
    ap.add_argument("aktion", choices=["setup", "regeln"])
    ap.add_argument("--user", default="one")
    ap.add_argument("--erlaube-loopback-port", type=int, action="append", default=[])
    a = ap.parse_args(argv)
    if a.aktion == "regeln":
        sys.stdout.write(ruleset(own_cgroup() + "/" + WEB, a.erlaube_loopback_port))
        return 0
    path = setup(a.user, a.erlaube_loopback_port)
    print("Netzsperre aktiv für cgroup %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
