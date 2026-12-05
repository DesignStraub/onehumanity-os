#!/usr/bin/env python3
"""Updater U2 (PLAN.md 3g): Netz von apt und Daemon. Als root in der VM (Profil dev). Braucht Internet in der VM
(deb.debian.org, example.com, GitHub).

Geprüft:
- DNS: deb.debian.org löst über die nftset-Instanz (127.0.0.4) auf; seine Adressen landen in den Sets
  debian4/debian6 der Tabelle onehumanity_os_dienst.
- apt im echten Dienst apt-daily.service: Ein Drop-in ersetzt nur ExecStart, Akku-Bedingung und Netzsperre laufen
  wie immer. Darin: apt-get update holt die Paketlisten von deb.debian.org; apt-helper lädt die InRelease-Datei,
  aber nichts von example.com. Rohe Sockets aus demselben Lauf: deb.debian.org nur auf Port 443; example.com,
  GitHub, 1.1.1.1 und die Daemon-API gesperrt; der DNS-Resolver erreichbar. Der Zähler der Sperre zählt mit.
- Ein unveränderter Lauf von apt-daily.service gelingt.
- fail-closed: In einer fremden cgroup lädt „netguard apt“ nichts und scheitert.
- Daemon (cgroup des Dienstes): deb.debian.org auf Port 443 erreichbar (TLS), Port 80 nicht. Die übrigen Regeln
  des Dienstes prüft test_a4.py.
Aufräumen (immer): Drop-in und Laufordner weg, daemon-reload.
"""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import PORT, check, finish, info, restart_service, sh  # noqa: E402
from test_a4 import (SONDE, TABELLE, cgroup_dir, frage, gesperrt, github_ok as tls_ok, offen,  # noqa: E402
                     set_elemente, sonde)
from test_u1 import apt_ruhig, wert  # noqa: E402

LAUF = "/run/onehumanity-os-u2"
DROPIN = "/etc/systemd/system/apt-daily.service.d/99-u2-sonde.conf"
HELPER = "/usr/lib/apt/apt-helper"


def codename():
    with open("/etc/os-release") as f:
        for z in f:
            if z.startswith("VERSION_CODENAME="):
                return z.split("=", 1)[1].strip().strip('"')
    return "trixie"


def zaehler(kette):
    """Pakete, die der Zähler (reject) der Kette gezählt hat."""
    rc, out, _ = sh(["nft", "-j", "list", "chain", "inet", TABELLE, kette])
    n = 0
    for item in (json.loads(out)["nftables"] if rc == 0 else []):
        for e in item.get("rule", {}).get("expr", []):
            if "counter" in e:
                n += e["counter"]["packets"]
    return n


def aufraeumen():
    if os.path.exists(DROPIN):
        os.unlink(DROPIN)
        sh(["systemctl", "daemon-reload"])
    shutil.rmtree(LAUF, ignore_errors=True)


SKRIPT = """#!/bin/sh
# Test U2: läuft als ExecStart von apt-daily.service, also in der cgroup des Dienstes mit aktiver Netzsperre.
L=%(lauf)s
/usr/bin/apt-get -q update > $L/update.log 2>&1; echo "rc=$?" >> $L/update.log
%(helper)s download-file %(quelle)s $L/debian-InRelease > $L/debian.log 2>&1; echo "rc=$?" >> $L/debian.log
%(helper)s download-file https://example.com/ $L/example > $L/example.log 2>&1; echo "rc=$?" >> $L/example.log
exec /usr/bin/python3 -I $L/sonde.py
"""


def lies(name, n=20000):
    try:
        with open(os.path.join(LAUF, name), errors="replace") as f:
            return f.read(n)
    except OSError:
        return ""


def lauf_mit_sonde(ziele):
    """apt-daily.service einmal mit festem Testskript statt apt.systemd.daily (Drop-in ersetzt nur ExecStart).
    Ergebnis der Sonde; die Ausgaben stehen je Befehl in LAUF."""
    aufraeumen()
    os.makedirs(LAUF, mode=0o755)
    shutil.chown(LAUF, "_apt", "root")          # wie /var/lib/apt/lists: apt lädt als _apt (Sandbox)
    with open(os.path.join(LAUF, "sonde.py"), "w") as f:
        f.write("import sys\nsys.argv[1:] = [%r]\nsys.stdout = open(%r, 'w')\n"
                % (json.dumps(ziele), os.path.join(LAUF, "sonde.json")) + SONDE)
    with open(os.path.join(LAUF, "apt-test.sh"), "w") as f:
        f.write(SKRIPT % {"lauf": LAUF, "helper": HELPER,
                          "quelle": "https://deb.debian.org/debian/dists/%s/InRelease" % codename()})
    with open(DROPIN, "w") as f:
        f.write("[Service]\nExecStart=\nExecStart=/bin/sh %s/apt-test.sh\n" % LAUF)
    sh(["systemctl", "daemon-reload"])
    t0 = time.monotonic()
    rc, out, err = sh(["systemctl", "start", "apt-daily.service"], timeout=400)
    info("apt-daily.service mit Testskript: rc %d, %.0f s, Ergebnis %s" % (rc, time.monotonic() - t0,
                                                                           wert("apt-daily.service", "Result")))
    try:
        return json.loads(lies("sonde.json"))
    except ValueError:
        info("Sonde ohne Ergebnis: %s" % err[-300:])
        return {}


def apt_netz():
    srv = sh(["apt-config", "dump", "Acquire::EnableSrvRecords"])[1]
    check("apt folgt keinen SRV-Einträgen (sonst debian.map.fastly.net statt deb.debian.org)",
          'Acquire::EnableSrvRecords "false";' in srv, srv)
    apt_ruhig()
    ziele = [("debian", "deb.debian.org", 443, True), ("debian_http", "deb.debian.org", 80, False),
             ("example", "example.com", 443, False), ("github", "api.github.com", 443, False),
             ("ip", "1.1.1.1", 443, False), ("api", "127.0.0.1", PORT, False),
             ("dns_tcp", "127.0.0.53", 53, False)]
    r = lauf_mit_sonde(ziele)
    update = lies("update.log").splitlines()
    hole = [z for z in update if z.startswith(("Hit:", "Get:"))]
    fehler = [z for z in update if z.startswith(("Err:", "E:"))]
    check("apt-get update im Dienst: Paketlisten geholt (%d Quellen), kein Fehler" % len(hole),
          "rc=0" in update and bool(hole) and not fehler, update[-6:])
    info("apt-get update, Warnungen: %s" % ([z for z in update if z.startswith("W:")][:3] or "keine"))
    check("apt-helper lädt die InRelease-Datei von deb.debian.org", "Origin: Debian" in lies("debian-InRelease", 4096)
          and "rc=0" in lies("debian.log"), lies("debian.log")[-400:])
    beispiel = lies("example.log")
    check("apt-helper erreicht example.com nicht (Fehler, nichts geladen)",
          "rc=0" not in beispiel and not os.path.exists(os.path.join(LAUF, "example")), beispiel[-400:])
    info("apt zu example.com: %s" % " | ".join(z.strip() for z in beispiel.splitlines() if z.strip())[:300])
    check("Sonde im apt-Dienst: deb.debian.org:443 erreichbar (TLS)", tls_ok(r.get("debian")), r.get("debian"))
    check("... deb.debian.org auf Port 80 gesperrt (nur 443)", gesperrt(r.get("debian_http")), r.get("debian_http"))
    for name, was in (("example", "example.com"), ("github", "api.github.com (nur der Daemon darf GitHub)"),
                      ("ip", "1.1.1.1 ohne DNS"), ("api", "Daemon-API auf Loopback")):
        check("... %s gesperrt" % was, gesperrt(r.get(name)), r.get(name))
    check("... DNS-Resolver (127.0.0.53, TCP) erreichbar", offen(r.get("dns_tcp")), r.get("dns_tcp"))
    n = zaehler("apt")
    check("Zähler der apt-Sperre hat die Versuche gezählt (%d Pakete)" % n, n > 0)
    rc, kette, _ = sh(["nft", "list", "chain", "inet", TABELLE, "apt_daily"])
    check("Kette apt_daily prüft die cgroup des Laufs", rc == 0 and "socket cgroupv2 level 2" in kette
          and "jump apt" in kette, kette[-300:])
    return r


def dns_und_sets(r):
    a = frage("deb.debian.org", "127.0.0.4")
    check("nftset-DNS (127.0.0.4) löst deb.debian.org auf", "has address" in a or "has IPv6" in a, a)
    d4, d6 = set_elemente("debian4"), set_elemente("debian6")
    adr4 = sorted(x for x in (r.get("debian") or {}) if ":" not in x)
    check("Set debian4 enthält die IPv4-Adressen von deb.debian.org", bool(adr4) and set(adr4) <= set(d4 or []),
          (adr4, d4))
    info("debian4: %s; debian6: %s" % (d4, d6))
    g4 = set_elemente("github4") or []
    check("GitHub-Set unverändert getrennt (deb.debian.org nicht in github4)", not set(adr4) & set(g4), g4)


def echter_lauf():
    stamp = "/var/lib/apt/periodic/update-stamp"
    vorher = os.path.getmtime(stamp) if os.path.exists(stamp) else 0
    apt_ruhig()
    rc, out, err = sh(["systemctl", "start", "apt-daily.service"], timeout=400)
    nachher = os.path.getmtime(stamp) if os.path.exists(stamp) else 0
    check("unveränderter Lauf von apt-daily.service gelingt (Paketlisten aktualisiert)",
          rc == 0 and wert("apt-daily.service", "Result") == "success" and nachher > vorher,
          (rc, err[-300:], wert("apt-daily.service", "Result"), vorher, nachher))


def fail_closed():
    rc, out, err = sh(["systemd-run", "--wait", "--collect", "--quiet", "--unit=onehumanity-os-u2-fremd",
                       "-p", "WorkingDirectory=/usr/local/lib/onehumanity-os/aktuell", "/usr/bin/python3", "-E", "-s", "-B",
                       "-m", "onehumanity_os.netguard", "apt"], timeout=60)
    log = sh(["journalctl", "-u", "onehumanity-os-u2-fremd", "--no-pager", "-o", "cat", "-n", "5"])[1]
    check("fail-closed: „netguard apt“ in einer fremden cgroup scheitert und lädt nichts",
          rc != 0 and "nicht geladen" in log, (rc, log[-300:]))


def daemon_netz():
    restart_service()
    r = sonde(cgroup_dir("/kern"), [("debian", "deb.debian.org", 443, True), ("debian_http", "deb.debian.org", 80, False)])
    check("Daemon (kern in der cgroup des Dienstes): deb.debian.org:443 erreichbar (TLS)", tls_ok(r.get("debian")),
          r.get("debian"))
    check("Daemon: deb.debian.org auf Port 80 gesperrt", gesperrt(r.get("debian_http")), r.get("debian_http"))


def main():
    print("U2 – Updater: Netz von apt und Daemon (deb.debian.org, Port 443)")
    try:
        r = apt_netz()
    finally:
        aufraeumen()
    check("aufgeräumt: Drop-in der Sonde weg", not os.path.exists(DROPIN)
          and "99-u2-sonde" not in sh(["systemctl", "cat", "apt-daily.service"])[1])
    dns_und_sets(r)
    echter_lauf()
    fail_closed()
    daemon_netz()
    finish()


if __name__ == "__main__":
    main()
