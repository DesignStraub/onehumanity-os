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
- Super+I mit einem Fenster: die Einstellungen daneben in Hälften (bis 21.12. allein auf einem zweiten Desktop); zu:
  Die Hälften bleiben, ein Plus neben dem Fenster (ein freies Feld darf bleiben).
- Super+Strg+7 setzt Achtel, Super+Strg+8 Neuntel (Tastenkürzel über wtype; bis 21.12. lag Neuntel auf 7).
- Breiter Bildschirm: eine zweite virtuelle Ausgabe mit 1920 × 1080 Punkten (so groß wie 3840 × 2160 mit 200 %). Dort
  kommen sieben Fenster in Achtel (ein Plus), und beim Schließen geht es über Achtel zurück bis Voll; danach ist sie
  wieder getrennt.

Nicht hier geprüft: Fenster, die zwischen zwei Bildschirmen wandern (test_m5), und Programme (test_schrumpfen.py der
Unit-Tests).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, freie_felder, info, restart_service, screenshot, swaymsg,  # noqa: E402
                 start_probe_server, state, tasten, tiles, visible_overlaps, wait_painted, wait_tile_rect, wait_until,
                 window_of_tile, windows)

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


def breit():
    """Zweite virtuelle Ausgabe mit 1920 × 1080 Punkten: Achtel beim Wachsen und Schrumpfen."""
    print("Breiter Bildschirm (1920 × 1080 Punkte)")
    aus = "HEADLESS-2"

    def ausgabe():
        o = state()["outputs"]
        i = [x["name"] for x in o].index(aus)
        return o[i], i

    def ansicht():
        o, i = ausgabe()
        return o["layout"], freie_felder(i)

    swaymsg("create_output")
    ids = []
    try:
        if not wait_until(lambda: [o["name"] for o in state()["outputs"]] == [AUSGABE, aus], 10):
            check("zweite Ausgabe da", False, [o["name"] for o in state()["outputs"]])
            return
        swaymsg("output", aus, "mode", "1920x1080")
        check("zweite Ausgabe mit 1920 × 1080, leer: Voll, ein Plus",
              wait_until(lambda: (ausgabe()[0]["rect"]["w"], ausgabe()[0]["rect"]["h"]) == (1920, 1080)
                         and ansicht() == ("full", 1), 10), (ausgabe()[0]["rect"], ansicht()))
        folge = (("full", 0), ("halves", 0), ("columns", 0), ("quarters", 0), ("sixths", 1), ("sixths", 0),
                 ("eighths", 1), ("eighths", 0), ("ninths", 0))
        for n, soll in enumerate(folge):
            rc, t = ctl("open", "%s/%s.html?fenster=%d" % (TEST, SEITEN[n % len(SEITEN)], n), "--output", aus)
            if rc != 0:
                check("Fenster %d geöffnet" % (n + 1), False, t)
                return
            ids.append(t["id"])
            ok = wait_until(lambda: ansicht() == soll and ids[-1] in tiles(), 10)
            check("%d Fenster: %s, %d Plus" % (n + 1, soll[0], soll[1]), ok, ansicht())
            if n == 6:
                lage, detail = an_ihrem_platz(ids)
                check("  sieben Fenster in Achteln an ihrem Platz, nichts überlappt", lage, detail)
                wait_painted(aus, 1280)
                screenshot("schrumpfen-5-breit-sieben", output=aus)
        # Schrumpfen erst, wenn zwei Felder frei blieben: Acht bleiben in Neunteln (ein Plus), sieben kommen in Achtel
        for tid, soll in zip(list(ids), (("ninths", 1), ("eighths", 1), ("sixths", 0), ("sixths", 1), ("quarters", 0),
                                         ("quarters", 1), ("halves", 0), ("halves", 1), ("full", 1))):
            ctl("close", tid)
            ids.remove(tid)
            ok = wait_until(lambda: ansicht() == soll and tid not in tiles(), 10)
            check("zu, %d Fenster: %s, %d Plus" % (len(ids), soll[0], soll[1]), ok, ansicht())
    finally:
        for tid in ids:
            ctl("close", tid)
        wait_until(lambda: not [t for t in tiles().values() if t.get("output") == aus], 10)
        swaymsg("output", aus, "unplug")
        check("zweite Ausgabe wieder getrennt",
              wait_until(lambda: [o["name"] for o in state()["outputs"]] == [AUSGABE], 10),
              [o["name"] for o in state()["outputs"]])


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
        wait_painted()
        screenshot("schrumpfen-1-sieben")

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
            if len(ids) == 4:
                wait_painted()
                screenshot("schrumpfen-2-vier")

        print("Selbst gewählt")
        a, b = oeffnen(0), oeffnen(1)
        rc, r = ctl("layout", "ninths", "--output", AUSGABE)
        check("Neuntel mit zwei Fenstern bleibt", rc == 0 and wait_until(lambda: layout() == "ninths", 5), layout())
        ctl("close", b)
        check("ein Fenster zu: Voll", wait_until(lambda: layout() == "full", 10), layout())
        lage, detail = an_ihrem_platz([a])
        check("  das andere füllt die Fläche", lage and tiles()[a]["rect"]["w"] > 1200, (detail, tiles()[a]["rect"]))

        print("Super+I neben dem Fenster")
        tasten("-M", "logo", "i", "-m", "logo")
        e = wait_until(lambda: next((k for k, v in tiles().items() if v.get("art") == "einstellungen"), None), 10)
        check("Super+I: Einstellungen daneben, Hälften", e and wait_until(lambda: layout() == "halves", 10),
              (e, layout()))
        if e:
            # Das Fenster der Einstellungen findet window_of_tile nicht (System-Kachel); geprüft wird ihr Feld im Zustand
            lage, detail = an_ihrem_platz([a])
            check("  das Fenster links an seinem Platz, die Einstellungen rechts, nichts überlappt",
                  lage and tiles()[e]["rect"]["x"] > 600, (detail, tiles()[e]["rect"]))
            # Ihr Fenster sucht die Prüfung über das Feld: Bis die Seite steht, zeigte das Bild nur ein leeres Feld
            r = tiles()[e]["rect"]
            feld = (r["x"], r["y"], r["w"], r["h"])
            check("  die Einstellungen erscheinen in ihrem Feld (Seite bereit, Fenster dort)",
                  wait_until(lambda: (tiles().get(e) or {}).get("ready")
                             and any(not w["scratch"] and w["rect"] == feld for w in windows()), 15),
                  (tiles().get(e), [w["rect"] for w in windows() if not w["scratch"]]))
            wait_painted()
            screenshot("schrumpfen-3-einstellungen")
            ctl("close", e)
            check("  Einstellungen zu: Die Hälften bleiben, ein Plus neben dem Fenster",
                  wait_until(lambda: e not in tiles() and (layout(), freie_felder()) == ("halves", 1), 10),
                  (layout(), freie_felder()))

        print("Tastenkürzel")
        oeffnen(1)
        tasten("-M", "logo", "-M", "ctrl", "7", "-m", "ctrl", "-m", "logo")
        check("Super+Strg+7: Achtel", wait_until(lambda: layout() == "eighths", 5), layout())
        wait_painted()
        screenshot("schrumpfen-4-achtel")
        tasten("-M", "logo", "-M", "ctrl", "8", "-m", "ctrl", "-m", "logo")
        check("Super+Strg+8: Neuntel", wait_until(lambda: layout() == "ninths", 5), layout())
        info("Layouts: %s" % ", ".join(state()["layouts_standard"]))
        check("acht feste Layouts, Achtel vor Neuntel", state()["layouts_standard"] ==
              ["full", "halves", "thirds", "columns", "quarters", "sixths", "eighths", "ninths"],
              state()["layouts_standard"])
        for tid in list(tiles()):
            ctl("close", tid)
        wait_until(lambda: not tiles(), 10)
        breit()
    finally:
        for tid in list(tiles()):
            ctl("close", tid)
    finish()


if __name__ == "__main__":
    main()
