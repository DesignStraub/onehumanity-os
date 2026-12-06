#!/usr/bin/env python3
"""Fenster der Ansicht per Tastatur (6.12.): Alt+Tab (Fokus reihum), Super+N (ein weiteres Fenster in die Ansicht,
die Aufteilung wächst), Super+F (aktives Fenster allein und zurück), Super+E (Dateien), Super+I (Einstellungen).
Dazu der Knopf „+“ der Leiste: derselbe Befehl mit der Ausgabe der Leiste, hier mit ihrem Token über HTTP geschickt
(wie ihr Klick-Handler; den Klick selbst prüft dieser Test nicht).
Gedrückt wird mit wtype wie auf einer Tastatur; geprüft werden Zustand des Daemons und Lage der Fenster in Sway.
Als root in der VM (Profil dev), headless."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, restart_service, screenshot, start_probe_server,  # noqa: E402
                 state, suche_window, tasten, tiles, wait_painted, wait_tile_rect, wait_until, window_of_tile)
from test_aufteilung import leiste_api  # noqa: E402

HALF_L = (12, 12, 622, 724)
HALF_R = (646, 12, 622, 724)
COLUMNS = [(12, 12, 410, 724), (434, 12, 411, 724), (857, 12, 411, 724)]
FULL = (12, 12, 1256, 724)


def ausgabe():
    return [o for o in state()["outputs"] if o["name"] == "HEADLESS-1"][0]


def fokus():
    return state()["focused_tile"]


def sichtbar(tid):
    return (window_of_tile(tid) or {}).get("scratch") is False


def suche_offen():
    return state().get("suche_offen")


def main():
    print("Fenster der Ansicht per Tastatur")
    restart_service()
    start_probe_server()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    wait_until(lambda: suche_window(), 15)
    a = ctl("open", TEST + "/A.html", "--output", "HEADLESS-1")[1]["id"]
    b = ctl("open", TEST + "/B.html", "--output", "HEADLESS-1")[1]["id"]
    check("zwei Kacheln in Hälften", wait_tile_rect(a, HALF_L) and wait_tile_rect(b, HALF_R))
    check("B hat den Fokus", wait_until(lambda: fokus() == b, 5), fokus())
    time.sleep(1)

    # --- Alt+Tab ------------------------------------------------------------------------------
    tasten("-M", "alt", "-k", "Tab", "-m", "alt")
    check("Alt+Tab: Fokus auf A (reihum)", wait_until(lambda: fokus() == a, 5), fokus())
    check("  Sway gibt A den Tastaturfokus", wait_until(lambda: (window_of_tile(a) or {}).get("focused"), 5))
    tasten("-M", "alt", "-M", "shift", "-k", "Tab", "-m", "shift", "-m", "alt")
    check("Alt+Shift+Tab: Fokus zurück auf B", wait_until(lambda: fokus() == b, 5), fokus())

    # --- Super+N: ein weiteres Fenster in die Ansicht -------------------------------------------
    tasten("-M", "logo", "-k", "n", "-m", "logo")
    check("Super+N öffnet die Suche", wait_until(lambda: suche_offen() and (suche_window() or {}).get("focused"), 5))
    time.sleep(0.5)
    tasten(TEST + "/C.html")
    time.sleep(0.8)
    screenshot("fenster-1-neues-fenster")
    tasten("-k", "Return")
    c = wait_until(lambda: [t["id"] for t in tiles().values() if t["url"].endswith("/C.html")], 10)
    c = c[0] if c else None
    check("Enter öffnet C, A und B bleiben", c and a in tiles() and b in tiles(), tiles())
    o = ausgabe()
    check("  die Ansicht wächst: Hälften werden Spalten, ein Desktop",
          o["layout"] == "columns" and [s["kacheln"] for s in o["seiten"]] == [[a, b, c]],
          (o["layout"], [s["kacheln"] for s in o["seiten"]]))
    check("  A, B, C nebeneinander", c and all(wait_tile_rect(t, r) for t, r in zip((a, b, c), COLUMNS)),
          [(window_of_tile(t) or {}).get("rect") for t in (a, b, c) if t])
    check("  Inhalt füllt die Felder", wait_painted(), None)
    screenshot("fenster-2-drei-spalten")

    # --- Super+F: allein und zurück --------------------------------------------------------------
    ctl("befehl", "kachel.zeigen", b)
    wait_until(lambda: fokus() == b, 5)
    tasten("-M", "logo", "-k", "f", "-m", "logo")
    check("Super+F: B allein (Layout Voll)", wait_until(lambda: ausgabe()["layout"] == "full", 5)
          and wait_tile_rect(b, FULL), ausgabe()["layout"])
    check("  A und C nicht sichtbar", wait_until(lambda: not sichtbar(a) and not sichtbar(c), 5))
    tasten("-M", "logo", "-k", "f", "-m", "logo")
    check("Super+F noch einmal: wieder Spalten, B im mittleren Feld",
          wait_until(lambda: ausgabe()["layout"] == "columns", 5) and wait_tile_rect(b, COLUMNS[1]),
          ausgabe()["layout"])
    check("  B behält den Fokus", fokus() == b, fokus())

    # --- Knopf „+“ der Leiste --------------------------------------------------------------------------
    st, r = leiste_api("suche.neues_fenster", {"ausgabe": "HEADLESS-1"})
    erg = (r or {}).get("ergebnis") or {} if isinstance(r, dict) else {}
    check("Knopf „+“ (Befehl mit dem Token der Leiste): Suche offen im Modus „neues Fenster“",
          st == 200 and erg.get("frei") is True and wait_until(lambda: suche_offen(), 5), (st, r))
    time.sleep(0.5)
    tasten(TEST + "/D.html")
    time.sleep(0.8)
    screenshot("fenster-3-plus")
    tasten("-k", "Return")
    d = wait_until(lambda: [t["id"] for t in tiles().values() if t["url"].endswith("/D.html")], 10)
    d = d[0] if d else None
    o = ausgabe()
    check("  Enter: D kommt dazu, Spalten werden Viertel, ein Desktop, nichts geschlossen",
          d and o["layout"] == "quarters" and [s["kacheln"] for s in o["seiten"]] == [[a, b, c, d]],
          (o["layout"], [s["kacheln"] for s in o["seiten"]]))

    # --- Super+E, Super+I --------------------------------------------------------------------------
    tasten("-M", "logo", "-k", "e", "-m", "logo")
    check("Super+E öffnet Dateien",
          wait_until(lambda: [t for t in tiles().values() if t.get("art") == "dateien"], 10), tiles())
    tasten("-M", "logo", "-k", "i", "-m", "logo")
    check("Super+I öffnet die Einstellungen",
          wait_until(lambda: [t for t in tiles().values() if t.get("art") == "einstellungen"], 10), tiles())
    finish()


if __name__ == "__main__":
    main()
