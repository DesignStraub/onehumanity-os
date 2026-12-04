#!/usr/bin/env python3
"""M5: zwei Ausgaben, Kacheln verschieben, Trennen einer Ausgabe -> Reiter. Als root in der VM."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, TEST, check, ctl, finish, info, restart_service, screenshot, sh, shell_pids,  # noqa: E402
                 shell_windows, start_probe_server, state, suche_pid, swaymsg, tiles, unpainted_tiles,
                 visible_overlaps, wait_painted, wait_tile_rect, wait_until, window_of_tile, windows)

WL = {"WAYLAND_DISPLAY": RT + "/wayland-1"}
# Abstand 12 px rundum und zwischen den Kacheln
L_HALF = (12, 12, 622, 724)
R_HALF = (646, 12, 622, 724)
L2_HALF = (1292, 12, 622, 724)
R2_HALF = (1926, 12, 622, 724)


def key(*args):
    sh(["wtype"] + list(args), user="one", env=WL, check_rc=True)


def outputs():
    return [o["name"] for o in state()["outputs"]]


def main():
    print("M5 – zwei Ausgaben")
    start_probe_server()
    restart_service()

    swaymsg("create_output")
    check("zweite Ausgabe HEADLESS-2 erkannt", wait_until(lambda: outputs() == ["HEADLESS-1", "HEADLESS-2"], 10), outputs())
    sw = wait_until(lambda: len(shell_windows()) == 2 and shell_windows(), 15) or []
    check("je Ausgabe eine Shell-Leiste",
          sorted(w["rect"] for w in sw) == [(0, 748, 1280, 52), (1280, 748, 1280, 52)], [w["rect"] for w in sw])

    rc, a = ctl("open", TEST + "/A.html", "--output", "HEADLESS-1")
    rc2, b = ctl("open", TEST + "/B.html", "--output", "HEADLESS-2")
    check("Kachel A auf HEADLESS-1 links", rc == 0 and wait_tile_rect(a["id"], L_HALF))
    check("Kachel B auf HEADLESS-2 links", rc2 == 0 and wait_tile_rect(b["id"], L2_HALF))
    w = window_of_tile(b["id"])
    check("Sway führt B auf Ausgabe HEADLESS-2", w and w["output"] == "HEADLESS-2", w)

    # Verschieben per CLI
    ctl("move-to", a["id"], "HEADLESS-2", "1")
    check("A per move-to nach HEADLESS-2 Feld 2", wait_tile_rect(a["id"], R2_HALF))
    ctl("move", "next", a["id"])
    check("A per 'next' weiter zu HEADLESS-1 Feld 1 (Umlauf)", wait_tile_rect(a["id"], L_HALF))
    # Verschieben per Tastenkürzel (fokussierte Kachel = A)
    ctl("focus", a["id"])
    key("-M", "logo", "-k", "Right", "-m", "logo")
    check("Super+Rechts: A ins nächste Feld", wait_tile_rect(a["id"], R_HALF))
    key("-M", "logo", "-M", "shift", "-k", "Right", "-m", "shift", "-m", "logo")
    check("Super+Shift+Rechts: A auf die andere Ausgabe (nächstes freies Feld)", wait_tile_rect(a["id"], R2_HALF))
    key("-M", "ctrl", "-M", "alt", "-M", "shift", "-k", "Left", "-m", "shift", "-m", "alt", "-m", "ctrl")
    check("Strg+Alt+Shift+Links: A zurück auf HEADLESS-1", wait_until(lambda: tiles()[a["id"]]["output"] == "HEADLESS-1", 5))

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
    check("Kacheln der getrennten Ausgabe sind als Reiter gestapelt (%d verdeckt)" % len(stacked), len(stacked) == 2, st)
    time.sleep(1)
    vis = [w for w in windows() if not w["scratch"] and w["rect"][3] > 52 and w["pid"] != suche_pid()]
    check("genau zwei Kacheln sichtbar (ein Reiter je Feld)", sorted(w["rect"] for w in vis) == [L_HALF, R_HALF],
          [w["rect"] for w in vis])
    hidden = [w for w in windows() if w["scratch"] and w["pid"] != suche_pid()]  # Suche liegt dort auch bereit
    check("verdeckte Reiter liegen im Scratchpad", len(hidden) == 2, hidden)
    check("keine sichtbaren Überlappungen nach dem Trennen", not visible_overlaps(), visible_overlaps())
    check("Shell der getrennten Ausgabe beendet",
          wait_until(lambda: len(shell_pids()) == 1 and set(shell_pids()) < shells_before, 10))
    check("Inhalt füllt die Felder nach dem Trennen", wait_painted("HEADLESS-1"), unpainted_tiles("HEADLESS-1"))
    screenshot("m5-3-nach-trennen", "HEADLESS-1")

    # Reiter durchschalten
    s1 = [t for t in tiles().values() if t["slot"] == 0]
    top = [t["id"] for t in s1 if t["visible"]][0]
    ctl("tab", top)
    newtop = wait_until(lambda: [t["id"] for t in tiles().values() if t["slot"] == 0 and t["visible"]], 5)
    check("Reiter wechseln: anderer Reiter oben", newtop and newtop[0] != top, newtop)
    check("nach Reiterwechsel keine Überlappung", not visible_overlaps(), visible_overlaps())
    finish()


if __name__ == "__main__":
    main()
