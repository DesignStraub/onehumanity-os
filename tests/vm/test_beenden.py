#!/usr/bin/env python3
"""Geordnetes Beenden der Sitzung (KillMode=mixed). Als root in der VM (Profil dev), Dienst ohne Bildschirm.

Je Runde etwas ändern (Layout, Kachel öffnen, Kachel schließen; seit 21.12., PLAN.md 3zj, wird die Aufteilung dabei
kleiner, wenn zwei Felder frei blieben, auch das muss gesichert sein) und den Dienst sofort anhalten, ohne Warten: die
Sicherungsschleife schreibt höchstens einmal pro Sekunde, das letzte Sichern macht der Daemon beim Beenden selbst.
Geprüft wird danach:
- Der neue Stand ist da: in zuletzt.json und nach dem nächsten Start im Raster.
- Beim Beenden keine Warnung der System-Ebene (kein „System-Ebene beendet“, also auch kein Neustart), überhaupt
  keine Warnung, kein Fehler, kein Traceback im Journal.
- Alle Webview-Profile sind weg, und zwar vom Daemon gelöscht: für diesen Test bleibt das Laufzeitverzeichnis beim
  Anhalten stehen (Drop-in RuntimeDirectoryPreserve=yes), sonst räumte es systemd ohnehin weg.
- systemd musste keinen Prozess mit SIGKILL beenden; Ergebnis „success“, Daemon mit Code 0; Sway ohne Absturz.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, SERVICE, STATE_DIR, TEST, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, tiles, wait_until, window_of_tile)

DROPIN_DIR = "/run/systemd/system/%s.service.d" % SERVICE
DROPIN = os.path.join(DROPIN_DIR, "beenden-test.conf")
A, B, C = TEST + "/A.html", TEST + "/B.html", TEST + "/C.html"


def cursor():
    out = sh(["journalctl", "-n", "1", "--show-cursor", "--no-pager", "-o", "cat"])[1]
    zeilen = [z for z in out.splitlines() if z.startswith("-- cursor: ")]
    return zeilen[-1][len("-- cursor: "):].strip() if zeilen else None


def journal(c):
    """Seit dem Cursor: Meldungen des Daemons und die von systemd über die Unit."""
    args = ["journalctl", "--no-pager", "-o", "cat", "-u", SERVICE + ".service"]
    return sh(args + (["--after-cursor", c] if c else []))[1]


def wert(eigenschaft):
    return sh(["systemctl", "show", SERVICE, "-p", eigenschaft, "--value"])[1].strip()


def gesichert():
    try:
        with open(os.path.join(STATE_DIR, "zuletzt.json")) as f:
            o = json.load(f)["outputs"][0]
        return o["layout"], sorted(t["url"] for t in o["tiles"])
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None


def jetzt():
    s = state()
    return s["outputs"][0]["layout"], sorted(t["url"] for t in s["outputs"][0]["tiles"])


def bereit(layout, urls):
    """Stand wie erwartet und jede Kachel mit Fenster (cog samt WebKit-Prozessen läuft)."""
    return jetzt() == (layout, sorted(urls)) and all(window_of_tile(t) for t in tiles())


def kachel(url):
    return [t for t, x in tiles().items() if x["url"] == url][0]


def runde(name, aenderung, layout, urls):
    c = cursor()
    aenderung()
    t0 = time.monotonic()
    rc = sh(["systemctl", "stop", SERVICE], timeout=60)[0]          # kehrt zurück, wenn alles beendet ist
    dauer = time.monotonic() - t0
    out = journal(c)
    zeilen = out.splitlines()
    check("%s: Anhalten ohne Fehler, unter 20 s (%.1f s)" % (name, dauer), rc == 0 and dauer < 20, (rc, dauer))
    check("%s: neuer Stand in zuletzt.json" % name, gesichert() == (layout, sorted(urls)), gesichert())
    check("%s: letztes Sichern beim Beenden" % name,
          any("Letzter Stand beim Beenden gesichert" in z or "Letzter Stand beim Beenden unverändert" in z
              for z in zeilen), [z for z in zeilen if "Stand" in z][:3])
    try:
        reste = sorted(os.listdir(RT + "/profiles"))
    except OSError as e:
        reste = ["Laufzeitverzeichnis fehlt (Drop-in?): %s" % e]
    check("%s: alle Profile gelöscht (vom Daemon)" % name, reste == [], reste)
    check("%s: keine Warnung der System-Ebene" % name, "System-Ebene beendet" not in out,
          [z for z in zeilen if "System-Ebene" in z][:3])
    auffaellig = [z for z in zeilen if " WARNING: " in z or " ERROR: " in z or "Traceback" in z]
    check("%s: keine Warnung, kein Fehler im Journal" % name, not auffaellig, auffaellig[:5])
    kills = [z for z in zeilen if "Killing process" in z or "left-over process" in z]
    check("%s: systemd musste nichts beenden" % name, not kills, kills[:5])
    ergebnis = (wert("Result"), wert("ExecMainStatus"))
    check("%s: Ergebnis success, Daemon mit Code 0" % name, ergebnis == ("success", "0"), ergebnis)
    beendet = [z for z in zeilen if "Beendet:" in z]
    code = beendet[-1].rsplit("Sway Code ", 1)[-1] if beendet else None
    # SIGTERM ist ein sauberes Ende; IPC "exit" ließ Sway hier abstürzen (-11)
    check("%s: Sway endet ohne Absturz (Code %s)" % (name, code), code in ("0", "-15"), beendet)
    for z in zeilen:
        if "Beendet:" in z or ("Signal" in z and "geordnet" in z):
            info(z)
    restart_service(keep_state=True)
    check("%s: nach dem Start derselbe Stand" % name, wait_until(lambda: bereit(layout, urls), 30), jetzt())


def main():
    print("Geordnetes Beenden: ändern und sofort neu starten")
    os.makedirs(DROPIN_DIR, exist_ok=True)
    with open(DROPIN, "w") as f:
        f.write("[Service]\n# Nur Test (beenden): Laufzeitverzeichnis beim Anhalten stehen lassen\n"
                "RuntimeDirectoryPreserve=yes\n")
    sh(["systemctl", "daemon-reload"], check_rc=True)
    try:
        restart_service()
        start_probe_server()
        ctl("open", A)
        ctl("open", B)
        check("Ausgangslage: zwei Kacheln mit Fenster", wait_until(lambda: bereit("halves", [A, B]), 30), jetzt())
        time.sleep(1.5)                                                  # Sicherungsschleife: Ausgangslage steht
        runde("Layout Viertel", lambda: ctl("befehl", "layout.setzen", "quarters"), "quarters", [A, B])
        runde("Kachel öffnen", lambda: ctl("open", C), "quarters", [A, B, C])
        runde("Kachel schließen (zwei frei: Hälften)", lambda: ctl("close", kachel(C)), "halves", [A, B])
        runde("Layout Spalten", lambda: ctl("befehl", "layout.setzen", "columns"), "columns", [A, B])
        screenshot("beenden-nach-neustart")
    finally:
        if os.path.exists(DROPIN):
            os.unlink(DROPIN)
        sh(["systemctl", "daemon-reload"])
        restart_service()
    check("aufgeräumt: Drop-in weg, Laufzeitverzeichnis wieder ohne Preserve", wert("RuntimeDirectoryPreserve") == "no",
          wert("RuntimeDirectoryPreserve"))
    finish()


if __name__ == "__main__":
    main()
