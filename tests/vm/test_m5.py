#!/usr/bin/env python3
"""M5: zwei Ausgaben, Kacheln verschieben, Trennen einer Ausgabe -> weitere Desktops. Als root in der VM.

Seit 21.12. (PLAN.md 3zj: „höchstens ein Plus“) beginnt jeder leere Bildschirm mit Voll; kommt ein Fenster ohne freies
Feld dazu, wächst dort die Ansicht, und wo eins geht, schrumpft sie, seit 22.12. (3zk) schon beim ersten freien Feld.
Bis 21.12. begann jeder mit Hälften, und die Folge unten verschob A innerhalb der Hälften von HEADLESS-1; seit 22.12.
wählt sie für das Verschieben per Tasten Hälften auf HEADLESS-2 selbst (nur dann gibt es ein freies Feld)."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, freie_felder, info, restart_service, screenshot, shell_pids,  # noqa: E402
                 leisten, sperre_pid, start_probe_server, state, suche_pid, swaymsg, tasten, tiles,
                 unpainted_tiles, visible_overlaps, wait_painted, wait_tile_rect, wait_until, window_of_tile, windows)

# Abstand 12 px rundum und zwischen den Kacheln
L_HALF = (12, 12, 622, 724)
R_HALF = (646, 12, 622, 724)
L2_HALF = (1292, 12, 622, 724)
R2_HALF = (1926, 12, 622, 724)
FULL1 = (12, 12, 1256, 724)
FULL2 = (1292, 12, 1256, 724)


def key(*args):
    tasten(*args)


def outputs():
    return [o["name"] for o in state()["outputs"]]


def ansicht(name):
    """Layout und Zahl der freien Felder (Plus) einer Ausgabe."""
    namen = outputs()
    return state()["outputs"][namen.index(name)]["layout"], freie_felder(namen.index(name))


def main():
    print("M5 – zwei Ausgaben")
    start_probe_server()
    restart_service()

    swaymsg("create_output")
    check("zweite Ausgabe HEADLESS-2 erkannt", wait_until(lambda: outputs() == ["HEADLESS-1", "HEADLESS-2"], 10), outputs())
    sw = wait_until(lambda: len(leisten()) == 2 and leisten(), 15) or []
    check("je Ausgabe eine Shell-Leiste",
          sorted(w["rect"] for w in sw) == [(0, 748, 1280, 52), (1280, 748, 1280, 52)], [w["rect"] for w in sw])

    rc, a = ctl("open", TEST + "/A.html", "--output", "HEADLESS-1")
    rc2, b = ctl("open", TEST + "/B.html", "--output", "HEADLESS-2")
    check("Kachel A füllt HEADLESS-1 (leer beginnt mit Voll)", rc == 0 and wait_tile_rect(a["id"], FULL1))
    check("Kachel B füllt HEADLESS-2", rc2 == 0 and wait_tile_rect(b["id"], FULL2))
    w = window_of_tile(b["id"])
    check("Sway führt B auf Ausgabe HEADLESS-2", w and w["output"] == "HEADLESS-2", w)

    # Verschieben per CLI
    ctl("move-to", a["id"], "HEADLESS-2")
    check("A per move-to nach HEADLESS-2: dort wächst die Ansicht auf Hälften, A rechts neben B",
          wait_tile_rect(a["id"], R2_HALF) and wait_tile_rect(b["id"], L2_HALF))
    check("  HEADLESS-1 ist leer: Voll, ein Plus", ansicht("HEADLESS-1") == ("full", 1), ansicht("HEADLESS-1"))
    ctl("move", "next", a["id"])
    check("A per 'next' weiter zu HEADLESS-1 Feld 1 (Umlauf)", wait_tile_rect(a["id"], FULL1))
    check("  HEADLESS-2 wird wieder Voll, B füllt es (seit 22.12. bleibt kein Feld frei)",
          wait_tile_rect(b["id"], FULL2) and ansicht("HEADLESS-2") == ("full", 0), ansicht("HEADLESS-2"))
    # Verschieben per Tastenkürzel (die fokussierte Kachel), in einer selbst gewählten Aufteilung mit freiem Feld
    ctl("layout", "halves", "--output", "HEADLESS-2")
    check("  Hälften selbst gewählt: B links, ein Plus daneben",
          wait_tile_rect(b["id"], L2_HALF) and ansicht("HEADLESS-2") == ("halves", 1), ansicht("HEADLESS-2"))
    ctl("focus", b["id"])
    key("-M", "logo", "-k", "Right", "-m", "logo")
    check("Super+Rechts: B ins nächste Feld (das freie)", wait_tile_rect(b["id"], R2_HALF))
    key("-M", "logo", "-k", "Left", "-m", "logo")
    check("Super+Links: B zurück ins Feld davor", wait_tile_rect(b["id"], L2_HALF))
    ctl("focus", a["id"])
    key("-M", "logo", "-M", "shift", "-k", "Right", "-m", "shift", "-m", "logo")
    check("Super+Shift+Rechts: A auf die andere Ausgabe (nächstes freies Feld)", wait_tile_rect(a["id"], R2_HALF))
    key("-M", "ctrl", "-M", "alt", "-M", "shift", "-k", "Left", "-m", "shift", "-m", "alt", "-m", "ctrl")
    check("Strg+Alt+Shift+Links: A zurück auf HEADLESS-1", wait_until(lambda: tiles()[a["id"]]["output"] == "HEADLESS-1", 5))
    check("  A füllt HEADLESS-1, B wieder HEADLESS-2 (kein Plus)", wait_tile_rect(a["id"], FULL1)
          and wait_tile_rect(b["id"], FULL2) and ansicht("HEADLESS-1") == ("full", 0)
          and ansicht("HEADLESS-2") == ("full", 0), (ansicht("HEADLESS-1"), ansicht("HEADLESS-2")))

    rc, c = ctl("open", TEST + "/C.html", "--output", "HEADLESS-2")
    rc, d = ctl("open", TEST + "/D.html", "--output", "HEADLESS-1")
    wait_until(lambda: all(t["ready"] for t in tiles().values()), 15)
    check("keine sichtbaren Überlappungen über beide Ausgaben", not visible_overlaps(), visible_overlaps())
    check("HEADLESS-1: Inhalt füllt die Felder", wait_painted("HEADLESS-1"), unpainted_tiles("HEADLESS-1"))
    check("HEADLESS-2: Inhalt füllt die Felder", wait_painted("HEADLESS-2", ox=1280), unpainted_tiles("HEADLESS-2", 1280))
    screenshot("m5-1-ausgabe1", "HEADLESS-1")
    screenshot("m5-2-ausgabe2", "HEADLESS-2")
    before = {t["id"]: (t["output"], t["slot"]) for t in tiles().values()}
    info("vor dem Trennen: %s" % before)

    # Ausgabe trennen
    shells_before = set(shell_pids())
    swaymsg("output", "HEADLESS-2", "unplug")
    check("HEADLESS-2 getrennt", wait_until(lambda: outputs() == ["HEADLESS-1"], 10), outputs())
    check("alle Kacheln jetzt auf HEADLESS-1",
          wait_until(lambda: {t["output"] for t in tiles().values()} == {"HEADLESS-1"}, 10))
    check("keine Kachel ging verloren", set(tiles()) == set(before))
    st = tiles()
    stacked = [tid for tid, t in st.items() if not t["visible"]]
    seiten = [set(s["kacheln"]) for s in state()["outputs"][0]["seiten"]]
    check("Kacheln der getrennten Ausgabe bilden Desktop 2 [B C], Desktop 1 bleibt [A D]",
          seiten == [{a["id"], d["id"]}, {b["id"], c["id"]}], seiten)
    check("sichtbar bleibt der Desktop der aktiven Kachel D (%d verdeckt)" % len(stacked),
          sorted(stacked) == sorted([b["id"], c["id"]]), st)
    time.sleep(1)
    vis = [w for w in windows() if not w["scratch"] and w["rect"][3] > 52 and w["pid"] != suche_pid()]
    check("genau zwei Kacheln sichtbar (Hälften)", sorted(w["rect"] for w in vis) == [L_HALF, R_HALF],
          [w["rect"] for w in vis])
    # Suche und Sperr-Seite liegen dort auch bereit
    hidden = [w for w in windows() if w["scratch"] and w["pid"] not in (suche_pid(), sperre_pid())]
    check("Kacheln des anderen Desktops liegen im Scratchpad", len(hidden) == 2, hidden)
    check("keine sichtbaren Überlappungen nach dem Trennen", not visible_overlaps(), visible_overlaps())
    check("Shell der getrennten Ausgabe beendet",
          wait_until(lambda: len(shell_pids()) == 1 and set(shell_pids()) < shells_before, 10))
    check("Inhalt füllt die Felder nach dem Trennen", wait_painted("HEADLESS-1"), unpainted_tiles("HEADLESS-1"))
    screenshot("m5-3-nach-trennen", "HEADLESS-1")

    # Desktops durchschalten (onectl tab = nächster Desktop)
    vorher = sorted(tid for tid, t in tiles().items() if t["visible"])
    ctl("tab", vorher[0])
    nachher = wait_until(lambda: sorted(tid for tid, t in tiles().items() if t["visible"]) == sorted(stacked), 5)
    check("onectl tab: der andere Desktop [B C] ist sichtbar", nachher,
          sorted(tid for tid, t in tiles().items() if t["visible"]))
    check("  Fenster folgen: B und C sichtbar, A und D im Scratchpad",
          wait_until(lambda: all((window_of_tile(t) or {}).get("scratch") is (t not in stacked) for t in tiles()), 10))
    check("nach dem Desktopwechsel keine Überlappung", not visible_overlaps(), visible_overlaps())
    finish()


if __name__ == "__main__":
    main()
