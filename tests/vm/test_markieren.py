#!/usr/bin/env python3
"""Text mit der Maus markieren (7.12., PLAN 3l; cog-Patch 0011, Paket ab +onehumanity11). Als root in der VM (Profil dev).

WPE WebKit ist ohne DRAG_SUPPORT gebaut: Ziehen mit gedrückter Taste verlängerte die Auswahl nie, markieren ging nur mit
Doppelklick (gemeldet 7.12. abends). Patch 0011 markiert beim Ziehen mit einem Skript in cogs eigener Welt. Die
Probe-Seite /auswahl.html (feste Lagen, Schrift 24 px, Zeile 36 px) meldet nach dem Loslassen, was markiert ist.
Geprüft:
- Text der Seite: in einer Zeile, über zwei Absätze. Seit Patch 0025 (Ziehen und Ablegen) zieht ein Druck in einer
  bestehenden Auswahl sie wie im Browser (dragstart mit ihrem Text, kein mouseup, die Auswahl bleibt); ein Klick
  hinein hebt sie auf.
- Einzeiliges Feld vorwärts und rückwärts, mehrzeiliges Feld über zwei Zeilen und in einer umbrochenen Zeile.
- Nicht markiert: Text mit user-select: none, ein Element, dessen mousedown die Seite verhindert, ein Verweis (ab
  Patch 0025 zieht man ihn, wie im Browser), ein Klick ohne Ziehen. Ein Doppelklick markiert weiter ein Wort.
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, info, reports, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
FELD_TEXT = ("Erste Zeile im Feld\nZweite Zeile im Feld\n"
             "Dritte Zeile, die so lang ist, dass sie im Feld umbricht und dann weitergeht")


def cog_stufe():
    _rc, v, _e = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity([0-9]+)\Z", v.strip())
    return int(m.group(1)) if m else 0


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args], check_rc=True)


def kachel():
    return next((t for t in state()["outputs"][0]["tiles"] if t["url"].endswith("/auswahl.html")), None)


def los(*args):
    """Zeiger-Aktion; danach die Meldungen der Seite nach dem Loslassen: [(Feld mit Fokus, markierter Text)]."""
    n = len(reports())
    zeiger(*args)
    time.sleep(0.8)
    return [(r.get("feld", ""), r.get("text", "")) for r in reports()[n:]
            if r.get("seite") == "auswahl" and r.get("art") == "hoch"]


def zug(*args):
    """Zeiger-Aktion; danach die Meldungen der Seite zum Ziehen und Loslassen: [(Art, Text)]."""
    n = len(reports())
    zeiger(*args)
    time.sleep(0.8)
    return [(r.get("art"), r.get("text", "")) for r in reports()[n:]
            if r.get("seite") == "auswahl" and r.get("art") in ("ziehen", "los", "hoch")]


def letzte(ergebnis):
    return ergebnis[-1] if ergebnis else (None, None)


def main():
    print("Text mit der Maus markieren (Patch 0011)")
    stufe = cog_stufe()
    info("cog-Stufe %d (Patch 0011 ab +onehumanity11, 0025 ab +onehumanity26)" % stufe)
    start_probe_server()
    restart_service()
    ctl("layout", "full", "--output", "HEADLESS-1")
    ctl("open", TEST + "/auswahl.html")
    check("Probe-Seite offen", wait_until(lambda: kachel() and kachel().get("visible"), 15))
    time.sleep(2.5)
    r = kachel()["rect"]
    x, y = r["x"], r["y"]

    f, t = letzte(los("ziehen", x + 42, y + 38, x + 300, y + 38, W, H))
    check("Zeile ziehen markiert den Anfang der Zeile", t.startswith("Erste Zeile") and 10 <= len(t) < 37, t)
    erste = t
    if stufe >= 26:
        e = zug("ziehen", x + 150, y + 38, x + 250, y + 88, W, H)
        check("in der Auswahl ziehen zieht sie, die Auswahl bleibt (Patch 0025)",
              e == [("ziehen", erste), ("los", erste)], e)
        f, t = letzte(los("klick", x + 150, y + 38, W, H))
        check("Klick in die Auswahl hebt sie auf", t == "", t)
    f, t = letzte(los("ziehen", x + 150, y + 38, x + 250, y + 88, W, H))
    check("über zwei Absätze", "Markieren." in t and "Zweiter" in t and not t.startswith("Erste"), t)
    f, t = letzte(los("ziehen", x + 42, y + 138, x + 300, y + 138, W, H))
    check("user-select: none bleibt unmarkiert", t == "", t)
    f, t = letzte(los("ziehen", x + 42, y + 188, x + 300, y + 188, W, H))
    check("verhindert die Seite mousedown, wird nichts markiert", t == "", t)
    if stufe >= 26:
        e = zug("ziehen", x + 50, y + 238, x + 200, y + 238, W, H)
        check("auf einem Verweis: zieht ihn (Patch 0025), markiert nichts",
              e == [("ziehen", TEST + "/auswahl.html#ziel"), ("los", "")], e)
    else:
        f, t = letzte(los("ziehen", x + 50, y + 238, x + 200, y + 238, W, H))
        check("auf einem Verweis wird nichts markiert", t == "", t)

    f, t = letzte(los("ziehen", x + 50, y + 293, x + 350, y + 293, W, H))
    check("Eingabefeld vorwärts", f == "e" and t.startswith("Eingabefeld mit") and len(t) >= 18, (f, t))
    vor = t
    if stufe >= 26:     # der Druck am Ende der Auswahl zöge sie (Patch 0025, wie im Browser): erst hinter den Text
        los("klick", x + 650, y + 293, W, H)
    f, t = letzte(los("ziehen", x + 350, y + 293, x + 120, y + 293, W, H))
    check("Eingabefeld rückwärts (gleiches Ende, späterer Anfang)",
          f == "e" and len(t) >= 10 and not t.startswith("Ein") and vor.endswith(t), (f, t))
    f, t = letzte(los("ziehen", x + 50, y + 353, x + 300, y + 389, W, H))
    check("mehrzeiliges Feld über zwei Zeilen", f == "f" and t.startswith("Erste Zeile im Feld\nZweite"), (f, t))
    f, t = letzte(los("ziehen", x + 50, y + 425, x + 150, y + 461, W, H))
    check("mehrzeiliges Feld bis in die umbrochene Zeile",
          f == "f" and t.startswith("Dritte Zeile") and len(t) > 40 and not t.endswith("weitergeht")
          and t in FELD_TEXT, (f, t))

    ergebnis = los("doppelklick", x + 65, y + 38, W, H)
    check("Doppelklick markiert ein Wort", letzte(ergebnis)[1] == "Erste", ergebnis)
    f, t = letzte(los("ziehen", x + 50, y + 88, x + 400, y + 88, W, H))
    check("zweiten Absatz markieren", t.startswith("weiter Absatz") or t.startswith("Zweiter Absatz"), t)
    if stufe < 26:      # ab Patch 0025 zieht ein Druck in der Auswahl sie (oben geprüft)
        f, t2 = letzte(los("ziehen", x + 200, y + 88, x + 600, y + 88, W, H))
        check("in der Auswahl neu ziehen: neue Auswahl bleibt", t2 and t2 != t and "Zeilen" in t2, t2)
    f, t = letzte(los("klick", x + 300, y + 38, W, H))
    check("Klick ohne Ziehen markiert nichts", t == "", t)
    screenshot("markieren")
    finish()


if __name__ == "__main__":
    main()
