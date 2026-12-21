#!/usr/bin/env python3
"""Adressen ohne Ladevorgang (21.12., PLAN.md 3zj, cog-Patch 0024). Als root in der VM (Profil dev).

Befund in der Anzeige-VM: Nach dem Neustart kamen zwei CryptPad-Präsentationen leer zurück. CryptPad setzt das Dokument
erst nach dem Laden in den #-Teil der Adresse, ohne neu zu laden; das meldete cog nicht, in zuletzt.json stand nur
/presentation/. Ab +onehumanity25 meldet cog solche Adressen über die Pipe der Kopfleiste. Geprüft mit /adresse.html
des Testservers, Schritt für Schritt (der Test setzt den Schritt, die Seite tut ihn):
- #-Teil wie CryptPad (replaceState), pushState, ein neuer #-Teil: current_url folgt, die Start-Adresse bleibt.
- 50 Änderungen in einer halben Sekunde (wie eine Karte beim Verschieben): die letzte kommt an, der Kern zählt nur
  wenige Änderungen (cog sammelt, höchstens eine Meldung je 300 ms).
- Zurück in der Seite (history.back, dasselbe Dokument): current_url folgt.
- Ein Download ohne Klick: WebKit nimmt ihn nicht an, die Seite bleibt, und current_url bleibt die Adresse davor (die
  vorläufige Adresse des Downloads meldet cog nicht).
- zuletzt.json hat die ganze Adresse, und nach einem Neustart des Daemons öffnet die Kachel genau sie.
Mit älterem cog nur, was der Daemon kennt (Ausgabe).
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (STATE_DIR, TEST, check, cog_nr, ctl, finish, info, restart_service,  # noqa: E402
                 start_probe_server, state, tiles, wait_until)

START = TEST + "/adresse.html"
DOKUMENT = START + "#/2/presentation/edit/AbC-1_x/"
WEITER = TEST + "/adresse.html?seite=2#weiter"
ENDE = TEST + "/adresse.html?seite=2#ende"
KARTE = TEST + "/adresse.html?seite=2#karte=50"


def schritt(n):
    with urllib.request.urlopen(TEST + "/adresse-schritt?setzen=%d" % n, timeout=5) as r:
        return r.read().decode() == str(n)


def adresse(tid):
    return (tiles().get(tid) or {}).get("current_url")


def zuletzt_urls():
    try:
        with open(os.path.join(STATE_DIR, "zuletzt.json"), encoding="utf-8") as f:
            daten = json.load(f)
    except (OSError, ValueError):
        return []
    out = []

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("url"), str):
                out.append(x["url"])
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(daten)
    return out


def main():
    restart_service()
    start_probe_server()
    nr = cog_nr()
    info("cog +onehumanity%d" % nr)
    neu = nr >= 25
    try:
        rc, r = ctl("befehl", "kachel.oeffnen", START)
        check("Kachel /adresse.html geöffnet", rc == 0, r)
        tid = r["ergebnis"]["id"]
        check("geladen: current_url = Start-Adresse", wait_until(lambda: adresse(tid) == START, 20), tiles().get(tid))

        print("Adressen in der Seite")
        for n, soll, was in ((1, DOKUMENT, "#-Teil wie CryptPad (replaceState)"),
                             (2, WEITER, "pushState mit neuem Pfad und #-Teil"),
                             (3, ENDE, "neuer #-Teil (location.hash)")):
            schritt(n)
            if neu:
                check("%s: current_url folgt" % was, wait_until(lambda: adresse(tid) == soll, 5), adresse(tid))
            else:
                time.sleep(2)
                info("%s: Daemon kennt %s" % (was, adresse(tid)))
        check("Start-Adresse bleibt", (tiles().get(tid) or {}).get("url") == START, tiles().get(tid))

        v0 = state()["version"]
        schritt(4)
        if neu:
            check("50 Änderungen in 0,5 s: die letzte kommt an", wait_until(lambda: adresse(tid) == KARTE, 5),
                  adresse(tid))
            time.sleep(1.0)
            n = state()["version"] - v0
            info("Kern zählte %d Änderungen für 50 Adressen" % n)
            check("cog sammelt (höchstens 15 Änderungen im Kern)", n <= 15, n)
        else:
            time.sleep(2)
            info("schnelle Folge: Daemon kennt %s" % adresse(tid))

        schritt(5)
        if neu:
            check("Zurück in der Seite: current_url folgt", wait_until(lambda: adresse(tid) == WEITER, 5),
                  adresse(tid))
        schritt(6)
        time.sleep(3.0)
        info("nach dem Download ohne Klick: %s" % adresse(tid))
        if neu:
            check("Download ohne Klick: Kachel bleibt, current_url bleibt die Adresse davor",
                  tid in tiles() and adresse(tid) == WEITER, adresse(tid))
            check("zuletzt.json hat die ganze Adresse", wait_until(lambda: WEITER in zuletzt_urls(), 5),
                  zuletzt_urls())

        print("Neustart des Daemons")
        schritt(0)                                   # die Seite tut nach dem Laden nichts mehr
        restart_service(keep_state=True)
        ok = wait_until(lambda: any(t.get("url") == (WEITER if neu else START) for t in tiles().values()), 30)
        k = [t for t in tiles().values() if t.get("url") in (WEITER, START)]
        if neu:
            check("wiederhergestellt mit der ganzen Adresse", ok, list(tiles().values()))
            if k:
                check("geladen: current_url = dieselbe Adresse",
                      wait_until(lambda: adresse(k[0]["id"]) == WEITER, 20), adresse(k[0]["id"]))
        else:
            info("wiederhergestellt: %s" % [t.get("url") for t in k])
    finally:
        schritt(0)
        for t in list(tiles()):
            ctl("close", t)
    finish()


if __name__ == "__main__":
    main()
