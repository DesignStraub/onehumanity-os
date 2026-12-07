#!/usr/bin/env python3
"""Skalierung (PLAN 3k, Einstellung „Größe“): Der Daemon setzt die Größe je Ausgabe, bevor Leiste und Kacheln
starten. Ein Wechsel in derselben ganzen Stufe (200 -> 150 %) gilt sofort, einer über 100 % hinweg erst nach dem
Neustart. Als root in der VM (Profil dev); headless mit zwei Ausgaben ohne EDID (Automatik: 100 %).
Die Leiste prüft er auch im Bild (7.12.): Als Ebene blieb sie mit cog +onehumanity6 und 7 bei 150 und 200 %
unsichtbar, ihre Lage stimmte trotzdem (leisten() rechnet sie aus der Ausgabe). Behoben mit cog-Patch 0008.
Am Ende immer wieder Automatik und Neustart, damit die folgenden Tests bei 100 % laufen."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (LEISTE_H, TEST, _pixels, check, ctl, finish, info, reports, restart_service, screenshot,  # noqa: E402
                 leisten, start_probe_server, state, swaymsg, tiles, wait_until, window_of_tile)

AUSGABEN = []          # aktive Ausgaben beim Start (headless: HEADLESS-1)


def skalen():
    return {o["name"]: o.get("scale") for o in swaymsg("-t", "get_outputs") if o.get("active")}


def alle(faktor):
    return {n: faktor for n in AUSGABEN}


def groesse(wert):
    rc, out = ctl("befehl", "darstellung.groesse", wert)
    erg = out.get("ergebnis") if isinstance(out, dict) else None
    if rc != 0 or not isinstance(erg, dict):
        info("darstellung.groesse %s: rc=%s %s" % (wert, rc, out))
        return {}
    return erg


def rect(name="HEADLESS-1"):
    for o in state()["outputs"]:
        if o["name"] == name:
            return o["rect"]
    return None


def bericht(nach, passt):
    """Letzter Bericht der Seite skala.html ab Nummer nach, wenn er passt (cog meldet anfangs seine Startgröße)."""
    b = [r for r in reports()[nach:] if r.get("seite") == "skala"]
    return b[-1] if b and passt(b[-1]) else None


def leiste(name="HEADLESS-1"):
    return {w["output"]: w["rect"] for w in leisten()}.get(name)


def leiste_unten(breite, hoehe):
    """Leiste über die ganze (logische) Breite, unten; Sway braucht nach dem Start einen Moment."""
    r = wait_until(lambda: (lambda x: x if x and x[0] == 0 and x[2] == breite and x[1] + x[3] == hoehe else None)(leiste()),
                   10)
    return bool(r), r or leiste()


def farben_der_leiste(logisch_h):
    """Zahl der Farben im Streifen der Leiste (mittlere Hälfte ihrer Höhe) im Bildschirmfoto, das grim in Bildpunkten
    liefert. Ohne Bild der Leiste steht dort nur der Hintergrund: eine Farbe. Schrift, Symbole und Rand der Leiste
    ergeben Hunderte (7.12.: 400 bis 700)."""
    w, h, raw = _pixels()
    px = int(round(LEISTE_H * h / float(logisch_h)))
    farben = set()
    for y in range(h - px * 3 // 4, h - px // 4):
        zeile = raw[y * w * 3:(y + 1) * w * 3]
        farben.update(zeile[x:x + 3] for x in range(0, len(zeile), 3))
    return len(farben)


def leiste_zu_sehen(logisch_h):
    """Die Leiste ist im Bild (nicht nur ihre Lage): mindestens 20 Farben im Streifen; nach dem Start einen Moment."""
    n = wait_until(lambda: (lambda k: k if k >= 20 else 0)(farben_der_leiste(logisch_h)), 10)
    return bool(n), "%s Farben" % (n or farben_der_leiste(logisch_h))


def einstellungen_zeigen(name):
    """Einstellungs-Kachel allein (Layout full) im Bereich Darstellung öffnen, Screenshot, wieder schließen."""
    for k in list(tiles()):
        ctl("close", k)
    ctl("layout", "full")
    ctl("befehl", "einstellungen.oeffnen", "bereich=darstellung")
    wait_until(lambda: any(x.get("art") == "einstellungen" for x in tiles().values()), 10)
    time.sleep(3)
    screenshot(name)
    for k in list(tiles()):
        ctl("close", k)
    ctl("layout", "halves")


def lauf():
    restart_service()
    start_probe_server()
    AUSGABEN[:] = sorted(skalen())
    if skalen() != alle(1.0):
        info("Größe von einem früheren Lauf: %s – zurück auf Automatik" % skalen())
        groesse("auto")
        restart_service()
    check("Start: Automatik ohne EDID setzt 100 %% auf %s" % ", ".join(AUSGABEN), AUSGABEN and skalen() == alle(1.0),
          skalen())
    check("Start: Ausgabe 1280 x 800", rect() == {"x": 0, "y": 0, "w": 1280, "h": 800}, rect())
    check("Start: Leiste im Bild", *leiste_zu_sehen(800))

    # 200 %: über 100 % hinweg -> erst nach dem Neustart, laufende Fenster bleiben heil
    z = groesse("200")
    check("200 %: gilt nach dem Neustart", z.get("neustart") is True and z.get("groesse") == 200, z)
    check("200 %: jetzt 100, danach 200", [(a.get("aktuell"), a.get("soll")) for a in z.get("ausgaben", [])]
          == [(100, 200)] * len(AUSGABEN), z.get("ausgaben"))
    check("200 %: Sway bleibt bis dahin bei 100 %", skalen() == alle(1.0), skalen())
    check("200 %: Leiste bleibt", leiste_unten(1280, 800)[0], leiste())
    einstellungen_zeigen("skalierung-einstellungen-neustart")
    restart_service()
    check("Nach dem Neustart: 200 %", skalen() == alle(2.0), skalen())
    check("Nach dem Neustart: Ausgabe in logischen Pixeln (640 x 400)", rect() == {"x": 0, "y": 0, "w": 640, "h": 400},
          rect())
    gut, r = leiste_unten(640, 400)
    check("200 %: Leiste über die ganze logische Breite, unten", gut, r)
    check("200 %: Leiste im Bild (cog-Patch 0008)", *leiste_zu_sehen(400))
    n0 = len(reports())
    rc, t = ctl("open", TEST + "/skala.html")
    tid = t.get("id") if isinstance(t, dict) else None
    b = wait_until(lambda: bericht(n0, lambda x: int(x["w"]) <= 640), 20)
    check("200 %: Kachel zeichnet mit devicePixelRatio 2 in logischer Größe", b and b.get("dpr") == "2", b or bericht(n0, bool))
    w200 = int(b["w"]) if b else 0
    time.sleep(1)
    screenshot("skalierung-200")

    # 150 %: dieselbe ganze Stufe -> sofort, die Kachel läuft weiter
    z = groesse("150")
    check("150 %: gilt sofort", z.get("neustart") is False and z.get("groesse") == 150, z)
    check("150 %: Sway hat 1,5", wait_until(lambda: skalen() == alle(1.5), 5), skalen())
    r = rect()
    check("150 %: Ausgabe neu angeordnet (853 x 533)", r is not None and (r["w"], r["h"]) == (853, 533), r)
    n1 = len(reports())
    b = wait_until(lambda: bericht(n1, lambda x: w200 < int(x["w"]) <= 853), 10)
    check("150 %: Kachel lebt, folgt der neuen Größe und zeichnet weiter mit dpr 2", b and b.get("dpr") == "2",
          b or bericht(n1, bool))
    check("150 %: Fenster der Kachel noch da", tid is not None and window_of_tile(tid) is not None)
    gut, r = leiste_unten(853, 533)
    check("150 %: Leiste folgt (ganze Breite, unten)", gut, r)
    check("150 %: Leiste im Bild", *leiste_zu_sehen(533))
    time.sleep(1)
    screenshot("skalierung-150")
    einstellungen_zeigen("skalierung-einstellungen-150")

    # Zurück auf Automatik (100 %): wieder über 100 % hinweg -> nach dem Neustart
    z = groesse("auto")
    check("Automatik: zurück auf 100 % gilt nach dem Neustart", z.get("neustart") is True and z.get("groesse") == "auto", z)
    check("Automatik: auto 100, aktuell 150, danach 100",
          [(a.get("auto"), a.get("aktuell"), a.get("soll")) for a in z.get("ausgaben", [])]
          == [(100, 150, 100)] * len(AUSGABEN), z.get("ausgaben"))


def main():
    print("Skalierung – Größe der Anzeige")
    try:
        lauf()
    finally:
        groesse("auto")
        restart_service()
        check("Danach wieder 100 %", AUSGABEN and skalen() == alle(1.0), skalen())
    finish()


if __name__ == "__main__":
    main()
