#!/usr/bin/env python3
"""Die Ansicht wächst und schrumpft von selbst (21.12., PLAN.md 3zj: „höchstens ein Plus“). Als root in der VM
(Profil dev, 1280 × 800, Abstand 12).

Geprüft:
- Ein leerer Bildschirm beginnt mit Voll (ein Plus); bis 21.12. begann er mit Hälften (zwei Plus).
- Mit jedem Fenster wächst die Ansicht: Voll → Hälften → Spalten → Viertel → Sechstel → Neuntel. Achtel (4 × 2) gibt es
  hier nicht: 305 Punkte breit wären die Felder, unter der Mindestgröße 320 × 200 (layout.MIN_FELD).
- Mit jedem Fenster, das zugeht, schrumpft sie, sobald zwei oder mehr Felder frei blieben, bis Voll. Nach jedem Schritt
  liegen die Fenster in Sway wirklich in ihren Feldern (Kern und Sway gleich, nichts überlappt), und die Leiste zeigt
  höchstens ein freies Feld.
- Selbst gewählt (Neuntel mit zwei Fenstern) bleibt sie, bis wieder eins zugeht.
- Super+Strg+7 setzt Achtel, Super+Strg+8 Neuntel (Tastenkürzel über wtype; bis 21.12. lag Neuntel auf 7).

Nicht geprüft: Achtel beim Wachsen (braucht einen breiteren Bildschirm; die Regel prüft test_layout.Schrumpfen), zwei
Bildschirme und Programme (test_schrumpfen.py der Unit-Tests).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, freie_felder, info, restart_service, start_probe_server, state,  # noqa: E402
                 tasten, tiles, visible_overlaps, wait_tile_rect, wait_until, window_of_tile)

AUSGABE = "HEADLESS-1"
SEITEN = "ABCDE"


def layout():
    return state()["outputs"][0]["layout"]


def an_ihrem_platz(ids):
    """Jedes Fenster liegt in Sway dort, wo der Kern es hinlegt, und keins überlappt ein anderes."""
    t = tiles()
    for tid in ids:
        r = t[tid]["rect"]
        if not wait_tile_rect(tid, (r["x"], r["y"], r["w"], r["h"]), 15):
            return False, (tid, r, (window_of_tile(tid) or {}).get("rect"))
    return not visible_overlaps(), visible_overlaps()


def oeffnen(n):
    rc, t = ctl("open", "%s/%s.html?fenster=%d" % (TEST, SEITEN[n % len(SEITEN)], n))
    if rc != 0:
        raise RuntimeError("Kachel nicht geöffnet: %r" % (t,))
    return t["id"]


def main():
    print("Ansicht wächst und schrumpft (3zj)")
    restart_service()
    start_probe_server()
    try:
        s = state()
        check("leerer Bildschirm: Voll, ein freies Feld", (layout(), freie_felder()) == ("full", 1),
              (layout(), freie_felder(), [o["name"] for o in s["outputs"]]))

        print("Fenster dazu")
        ids = []
        for n, soll in enumerate(("full", "halves", "columns", "quarters", "sixths", "sixths", "ninths")):
            ids.append(oeffnen(n))
            ok = wait_until(lambda: layout() == soll and ids[-1] in tiles(), 10)
            check("%d Fenster: %s" % (n + 1, soll), ok, layout())
        lage, detail = an_ihrem_platz(ids)
        check("sieben Fenster in Neunteln an ihrem Platz, nichts überlappt", lage, detail)
        check("Neuntel: zwei Felder frei (Achtel wären zu schmal)", freie_felder() == 2, freie_felder())

        print("Fenster zu")
        for tid, soll in zip(list(ids), ("sixths", "sixths", "quarters", "quarters", "halves", "halves", "full")):
            rc, r = ctl("close", tid)
            ids.remove(tid)
            ok = wait_until(lambda: layout() == soll and tid not in tiles(), 10)
            check("%d Fenster: %s" % (len(ids), soll), rc == 0 and ok, (rc, r, layout()))
            check("  höchstens ein freies Feld", freie_felder() <= 1, freie_felder())
            if ids:
                lage, detail = an_ihrem_platz(ids)
                check("  Fenster an ihrem Platz, nichts überlappt", lage, detail)

        print("Selbst gewählt")
        a, b = oeffnen(0), oeffnen(1)
        rc, r = ctl("layout", "ninths", "--output", AUSGABE)
        check("Neuntel mit zwei Fenstern bleibt", rc == 0 and wait_until(lambda: layout() == "ninths", 5), layout())
        ctl("close", b)
        check("ein Fenster zu: Voll", wait_until(lambda: layout() == "full", 10), layout())
        lage, detail = an_ihrem_platz([a])
        check("  das andere füllt die Fläche", lage and tiles()[a]["rect"]["w"] > 1200, (detail, tiles()[a]["rect"]))

        print("Tastenkürzel")
        oeffnen(1)
        tasten("-M", "logo", "-M", "ctrl", "7", "-m", "ctrl", "-m", "logo")
        check("Super+Strg+7: Achtel", wait_until(lambda: layout() == "eighths", 5), layout())
        tasten("-M", "logo", "-M", "ctrl", "8", "-m", "ctrl", "-m", "logo")
        check("Super+Strg+8: Neuntel", wait_until(lambda: layout() == "ninths", 5), layout())
        info("Layouts: %s" % ", ".join(state()["layouts_standard"]))
        check("acht feste Layouts, Achtel vor Neuntel", state()["layouts_standard"] ==
              ["full", "halves", "thirds", "columns", "quarters", "sixths", "eighths", "ninths"],
              state()["layouts_standard"])
    finally:
        for tid in list(tiles()):
            ctl("close", tid)
    finish()


if __name__ == "__main__":
    main()
