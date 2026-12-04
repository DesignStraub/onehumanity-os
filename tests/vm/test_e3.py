#!/usr/bin/env python3
"""E3: letzter Zustand und sicherer Start. Als root in der VM (Profil dev)."""
import json
import os
import pwd
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, STATE_DIR, TEST, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, stop_service, tiles, wait_painted, wait_until)

ZULETZT = os.path.join(STATE_DIR, "zuletzt.json")
GESCHEITERT = os.path.join(STATE_DIR, "zuletzt-gescheitert.json")
START = os.path.join(STATE_DIR, "start.json")
DROPIN_DIR = "/run/systemd/system/%s.service.d" % SERVICE
DROPIN = os.path.join(DROPIN_DIR, "e3-test.conf")
ONE = pwd.getpwnam("one")
A, B = TEST + "/A.html", TEST + "/B.html"


def lesen(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def zaehler():
    d = lesen(START)
    return d.get("fehlstarts") if d else None


def urls_in(d):
    return sorted(t["url"] for o in (d or {}).get("outputs", []) for t in o["tiles"])


def dropin(absturz):
    os.makedirs(DROPIN_DIR, exist_ok=True)
    lines = ["[Service]", "Environment=ONEHUMANITY_STABIL_NACH=3"]
    if absturz:
        lines.append("Environment=ONEHUMANITY_TESTSCHALTER_ABSTURZ_URL=" + absturz)
    with open(DROPIN, "w") as f:
        f.write("\n".join(lines) + "\n")
    sh(["systemctl", "daemon-reload"], check_rc=True)


def dropin_weg():
    if os.path.exists(DROPIN):
        os.unlink(DROPIN)
    sh(["systemctl", "daemon-reload"], check_rc=True)


def aktiv():
    return sh(["systemctl", "is-active", SERVICE])[1].strip()


def main():
    print("E3 – Letzter Zustand, sicherer Start")
    start_probe_server()
    dropin(None)
    try:
        # 1. Speichern
        restart_service()
        check("leer gestartet (kein alter Zustand)", not tiles())
        ctl("befehl", "layout.setzen", "quarters")
        ctl("open", A)
        ctl("open", B)
        check("zuletzt.json geschrieben (≤ 1 s nach Änderung, + Puffer)",
              wait_until(lambda: urls_in(lesen(ZULETZT)) == [A, B], 5), urls_in(lesen(ZULETZT)))
        st = os.stat(ZULETZT)
        check("zuletzt.json gehört one, Rechte 0600", st.st_uid == ONE.pw_uid and stat.S_IMODE(st.st_mode) == 0o600,
              oct(st.st_mode))
        check("keine .tmp-Reste (atomar)", not [n for n in os.listdir(STATE_DIR) if n.endswith(".tmp")])
        check("Startzähler wird nach stabilem Lauf 0", wait_until(lambda: zaehler() == 0, 15), zaehler())
        m1 = os.stat(ZULETZT).st_mtime_ns
        time.sleep(2.5)
        check("ohne Änderung kein erneutes Schreiben", os.stat(ZULETZT).st_mtime_ns == m1)

        # 2. Wiederherstellen nach Neustart
        restart_service(keep_state=True)
        check("nach Neustart: beide Kacheln wieder da",
              wait_until(lambda: sorted(t["url"] for t in tiles().values()) == [A, B], 15),
              sorted(t["url"] for t in tiles().values()))
        lay = [o["layout"] for o in state()["outputs"]]
        check("nach Neustart: Layout quarters", lay[:1] == ["quarters"], lay)
        check("kein sicherer Start", not state().get("zuletzt", {}).get("sicherer_start"))
        wait_painted()
        screenshot("e3-1-wiederhergestellt")

        # 3. Kachel, die beim Wiederherstellen den Daemon abstürzen lässt (Testschalter)
        dropin(B)
        for n in (1, 2):
            restart_service(keep_state=True, wait_shell=False)
            ende = wait_until(lambda: aktiv() in ("failed", "inactive"), 30)
            check("Absturz %d: Dienst beendet sich beim Wiederherstellen" % n, ende, aktiv())
            check("Absturz %d: Zähler = %d" % (n, n), zaehler() == n, zaehler())
        rc, out, _ = sh(["journalctl", "-t", "onehumanity-os", "-n", "200", "-o", "cat", "--no-pager"])
        check("Journal nennt den Testschalter", "Testschalter: Absturz" in out)

        restart_service(keep_state=True)
        z = state().get("zuletzt", {})
        check("3. Start: sicherer Start mit leerem Raster", z.get("sicherer_start") and not tiles(), z)
        check("3. Start: Shell bietet 'trotzdem laden' an", z.get("ladbar") is True, z)
        check("gescheiterter Zustand beiseitegelegt", urls_in(lesen(GESCHEITERT)) == [A, B], urls_in(lesen(GESCHEITERT)))
        check("Dienst läuft im sicheren Start weiter", aktiv() == "active", aktiv())
        time.sleep(1.5)
        screenshot("e3-2-sicherer-start")

        # 4. Knopf "Letzten Zustand trotzdem laden" (derselbe Befehl wie der Knopf)
        rc, r = ctl("befehl", "zustand.laden")
        check("zustand.laden lädt den gescheiterten Zustand", rc == 0 and r and r.get("ergebnis", {}).get("ergebnis", {}).get("tiles") == 2, r)
        check("Kacheln wieder da",
              wait_until(lambda: sorted(t["url"] for t in tiles().values()) == [A, B], 15))
        check("Hinweis verschwindet", not state().get("zuletzt", {}).get("sicherer_start"))
        check("Startzähler nach stabilem Lauf wieder 0", wait_until(lambda: zaehler() == 0, 15), zaehler())

        # 5. Ungültige Datei: klare Meldung, kein Laden, nicht überschrieben
        stop_service()
        dropin(None)
        with open(ZULETZT, "w") as f:
            f.write('{"version": 1, "outputs": [{"name": "HEADLESS-1", "layout": "full", '
                    '"tiles": [{"url": "file:///etc/shadow", "slot": 0}]}]}')
        os.chown(ZULETZT, ONE.pw_uid, ONE.pw_gid)
        restart_service(keep_state=True)
        z = state().get("zuletzt", {})
        check("ungültiger Zustand abgelehnt (Meldung, keine Kachel)",
              not tiles() and "file" in (z.get("fehler") or ""), z)
        check("ungültige Datei beiseitegelegt", os.path.exists(GESCHEITERT))
    finally:
        dropin_weg()
        restart_service()  # leer für die folgenden Tests
    finish()


if __name__ == "__main__":
    main()
