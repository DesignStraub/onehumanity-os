#!/usr/bin/env python3
"""Fenster ins Feld darüber bzw. darunter (PLAN.md 3t, 10.12.): Strg+Alt+↑/↓, der Ersatz für Super+↑/↓ (beide Paare
bindet der Daemon an kachel.verschieben oben/unten). Als root in der VM (Profil dev), headless, Layout „quarters“
(Felder 0 1 oben, 2 3 unten). Geprüft, mit den echten Tasten über Sway:
- Strg+Alt+↓ bringt die aktive Kachel aus Feld 1 (oben rechts) in Feld 3 (unten rechts), Strg+Alt+↑ wieder zurück;
  die andere Kachel bleibt, wo sie ist, und die verschobene behält den Fokus
- ohne Feld in der Richtung (↑ in der oberen Reihe) bleibt alles, wie es war
- liegt im Feld darüber eine Kachel, tauschen beide den Platz
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, restart_service, start_probe_server, state, tasten, tiles,  # noqa: E402
                 wait_until)

A, B, C = TEST + "/A.html", TEST + "/B.html", TEST + "/C.html"


def kennung(url):
    return next((i for i, t in tiles().items() if t["url"] == url), None)


def felder():
    """URL -> Feld (slot) der sichtbaren Kacheln"""
    return {t["url"]: t["slot"] for t in tiles().values() if t.get("visible")}


def taste(richtung):
    tasten("-M", "ctrl", "-M", "alt", "-k", richtung, "-m", "alt", "-m", "ctrl")


def main():
    print("Fenster nach oben und unten (Strg+Alt+↑/↓)")
    start_probe_server()
    restart_service()
    try:
        ctl("befehl", "layout.setzen", "quarters")
        ctl("open", A)
        ctl("open", B)
        check("A und B offen", wait_until(lambda: felder() == {A: 0, B: 1}, 15), felder())
        b = kennung(B)
        check("B hat den Fokus", wait_until(lambda: state()["focused_tile"] == b, 5), state()["focused_tile"])
        time.sleep(0.5)
        taste("Down")
        check("Strg+Alt+↓: B ins Feld darunter (3), A bleibt", wait_until(lambda: felder() == {A: 0, B: 3}, 5),
              felder())
        check("B behält den Fokus", state()["focused_tile"] == b, state()["focused_tile"])
        taste("Up")
        check("Strg+Alt+↑: B wieder oben (1)", wait_until(lambda: felder() == {A: 0, B: 1}, 5), felder())
        taste("Up")
        time.sleep(1.0)
        check("Strg+Alt+↑ in der oberen Reihe: nichts ändert sich", felder() == {A: 0, B: 1}, felder())
        ctl("open", C)
        check("C im nächsten freien Feld (2)", wait_until(lambda: felder() == {A: 0, B: 1, C: 2}, 15), felder())
        c = kennung(C)
        check("C hat den Fokus", wait_until(lambda: state()["focused_tile"] == c, 5), state()["focused_tile"])
        time.sleep(0.5)
        taste("Up")
        check("Strg+Alt+↑ auf eine Kachel: C und A tauschen", wait_until(lambda: felder() == {A: 2, B: 1, C: 0}, 5),
              felder())
    finally:
        for tid in list(tiles()):
            ctl("close", tid)
    finish()


if __name__ == "__main__":
    main()
