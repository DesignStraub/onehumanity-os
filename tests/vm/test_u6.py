#!/usr/bin/env python3
"""Updater U6a (PLAN.md 3g): Neustart nötig oder empfohlen für Debian-Pakete. Als root in der VM (Profil dev).

Geprüft über onectl als Benutzer one (update.verlauf, Feld neustart), wie Einstellungen › Updates:
- Echtes System: neustart ist da und dpkg.log ist für den Daemon lesbar (Sandbox der Unit). Was dort steht, hängt
  vom Verlauf der VM ab und wird nur ausgegeben.
- Testschalter ONEHUMANITY_TESTSCHALTER_NEUSTART (Drop-in, wirkt nur im Profil dev): ein Ordner mit stat (Start vor
  10 Tagen), dpkg.log und lists/ mit einer Kopie der echten Paketliste von trixie-security. Im dpkg.log: vor 8 Tagen
  ein Update auf eine Version aus dieser Liste, vor 2 Tagen ein anderes Update, dazu ein neu installiertes Paket und
  ein Update vor dem Start (beide zählen nicht). Erwartet: nötig, 2 Pakete, 1 Sicherheitsupdate, empfohlen.
- reboot-required dazu: system, ohne Neustart des Daemons.
- Einstellungen › Updates zeigt „Neustart empfohlen“ (Screenshot u6a-1-neustart-empfohlen).
Aufräumen (immer): Drop-in und Ordner weg, Daemon neu gestartet, danach wieder die Dateien des Systems.
"""
import glob
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import SERVICE, check, ctl, finish, info, restart_service, screenshot, sh, tiles, wait_until  # noqa: E402
from test_a3 import DROPIN_DIR, befehl  # noqa: E402
from test_s1 import token  # noqa: E402

BASIS = "/run/onehumanity-os-test/u6"
DROPIN = os.path.join(DROPIN_DIR, "u6-neustart.conf")
LISTEN = "/var/lib/apt/lists"
FELDER = {"noetig", "empfohlen", "system", "pakete", "sicherheit", "seit", "dpkg_log"}
TAG = 86400


def neustart():
    ok, erg = befehl("update.verlauf")
    return (erg or {}).get("neustart") if ok else None


def erstes_paket(pfad):
    """(Paket, Version) des ersten Eintrags einer echten Paketliste oder None."""
    paket = None
    with open(pfad, encoding="utf-8", errors="replace") as f:
        for z in f:
            if z.startswith("Package: "):
                paket = z[9:].strip()
            elif z.startswith("Version: ") and paket:
                return paket, z[9:].strip()
    return None


def ortszeit(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))      # wie dpkg: Ortszeit


def schreibe(name, text):
    pfad = os.path.join(BASIS, name)
    with open(pfad, "w") as f:
        f.write(text)
    os.chmod(pfad, 0o644)


def testordner(liste, paket, version, jetzt):
    shutil.rmtree(BASIS, ignore_errors=True)
    os.makedirs(os.path.join(BASIS, "lists"))
    for d in (os.path.dirname(BASIS), BASIS, os.path.join(BASIS, "lists")):
        os.chmod(d, 0o755)                                            # der Daemon liest als one
    schreibe("stat", "cpu  1 2 3 4\nbtime %d\nprocesses 1\n" % (jetzt - 10 * TAG))
    schreibe("dpkg.log", "".join([
        "%s upgrade vorher-testpaket:arm64 1.0 1.1\n" % ortszeit(jetzt - 11 * TAG),
        "%s startup archives unpack\n" % ortszeit(jetzt - 8 * TAG),
        "%s upgrade %s:arm64 0~alt %s\n" % (ortszeit(jetzt - 8 * TAG), paket, version),
        "%s status installed %s:arm64 %s\n" % (ortszeit(jetzt - 8 * TAG + 1), paket, version),
        "%s install neu-testpaket:arm64 <none> 1.0\n" % ortszeit(jetzt - 3 * TAG),
        "%s upgrade onehumanity-testpaket:arm64 1.0 1.1\n" % ortszeit(jetzt - 2 * TAG),
    ]))
    ziel = os.path.join(BASIS, "lists", os.path.basename(liste))
    shutil.copyfile(liste, ziel)
    os.chmod(ziel, 0o644)


def einstellungen_bild(name):
    rc, _r = ctl("befehl", "einstellungen.oeffnen", "bereich=updates")
    tok = wait_until(lambda: token("einstellungen"), 15)
    time.sleep(3)                                   # Seite lädt update.verlauf und zeichnet
    screenshot(name)
    for tid, t in tiles().items():
        if t.get("art") == "einstellungen":
            ctl("close", tid)
    return rc == 0 and bool(tok)


def main():
    print("U6a – Updater: Neustart nötig oder empfohlen (Debian-Pakete)")
    pruefen()
    finish()


def pruefen():
    listen = sorted(glob.glob(os.path.join(glob.escape(LISTEN), "*security*_Packages")))
    try:
        restart_service(keep_state=True)
        n = neustart()
        check("Echtes System: update.verlauf nennt neustart, dpkg.log ist für den Daemon lesbar",
              isinstance(n, dict) and set(n) == FELDER and n.get("dpkg_log") is True, n)
        info("Echtes System: %s" % n)
        check("Paketliste von trixie-security vorhanden", bool(listen), os.listdir(LISTEN))
        erst = erstes_paket(listen[0]) if listen else None
        check("erstes Paket der echten Liste: %s" % (erst,), bool(erst), listen)
        if not erst:
            return
        jetzt = int(time.time())
        testordner(listen[0], erst[0], erst[1], jetzt)
        os.makedirs(DROPIN_DIR, exist_ok=True)
        with open(DROPIN, "w") as f:
            f.write("[Service]\nEnvironment=ONEHUMANITY_TESTSCHALTER_NEUSTART=%s\n" % BASIS)
        sh(["systemctl", "daemon-reload"], check_rc=True)
        seit = time.strftime("%Y-%m-%d %H:%M:%S")
        restart_service(keep_state=True)
        journal = sh(["journalctl", "-u", SERVICE, "--since", seit, "--no-pager", "-o", "cat"])[1]
        check("Testschalter wirkt im Profil dev (Warnung im Journal)",
              "Neustart-Stand: Dateien aus %s" % BASIS in journal, journal[-400:])
        n = neustart() or {}
        check("Testordner: nötig, 2 Pakete (neu installiert und vor dem Start zählen nicht), 1 Sicherheitsupdate "
              "(%s %s), wartet seit 8 Tagen: empfohlen" % erst,
              n.get("noetig") is True and n.get("pakete") == 2 and n.get("sicherheit") == 1
              and n.get("empfohlen") is True and n.get("system") is False
              and abs((n.get("seit") or 0) - (jetzt - 8 * TAG)) <= 2, n)
        schreibe("reboot-required", "*** System restart required ***\n")
        n = neustart() or {}
        check("reboot-required dazu: system, ohne Neustart des Daemons", n.get("system") is True
              and n.get("noetig") is True and n.get("empfohlen") is True, n)
        check("Einstellungen › Updates geöffnet (Screenshot u6a-1-neustart-empfohlen)",
              einstellungen_bild("u6a-1-neustart-empfohlen"))
    finally:
        if os.path.lexists(DROPIN):
            os.unlink(DROPIN)
        shutil.rmtree(BASIS, ignore_errors=True)
        sh(["systemctl", "daemon-reload"], check_rc=True)
        restart_service(keep_state=True)
    n = neustart() or {}
    check("aufgeräumt: Drop-in und Ordner weg, wieder die Dateien des Systems",
          not os.path.exists(DROPIN) and not os.path.exists(BASIS) and n.get("dpkg_log") is True
          and n.get("system") is os.path.exists("/run/reboot-required"), n)


if __name__ == "__main__":
    main()
