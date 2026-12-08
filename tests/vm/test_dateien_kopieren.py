#!/usr/bin/env python3
"""Dateien: „Kopieren nach …“ mit der Ordnerauswahl und Kopieren durch Ziehen mit gedrückter Strg-Taste (8.12.,
PLAN 3l). Beides war nach dem Umbau des Datei-Managers nur in der Vorschau am Mac angesehen. Als root in der VM
(Profil dev), mit dem virtuellen Zeiger (zeiger.py) und wtype; cog ab +onehumanity12 (Patch 0012: Strg kommt mit dem
Mausereignis an).

Geprüft an den Dateien selbst:
- Rechte Taste auf x.txt im Eingang, im Menü mit Pfeil runter „Kopieren nach …“ (fünfter Punkt: Öffnen,
  Schnellansicht, Umbenennen, Duplizieren, Kopieren nach …), Enter. In der Ordnerauswahl (Dateien, Eingang, Archiv,
  Projekte) Esc: nichts kopiert. Noch einmal, dreimal Pfeil runter („Archiv“), Enter: x.txt liegt im Archiv und
  weiter im Eingang.
- x.txt mit gedrückter Strg-Taste auf „Projekte“ im Baum ziehen: kopiert (in Projekte und weiter im Eingang).
  Gegenprobe: y.txt ohne Strg dorthin ziehen verschiebt.

Befund beim ersten Lauf (8.12.): Enter in der Ordnerauswahl kopierte und öffnete die Datei zusätzlich in einer Ansicht
daneben (dasselbe Enter ging nach dem Schließen des Dialogs an die Liste). Daher die Prüfung „nichts geöffnet“.

Lage in der Kachel wie in test_dateien_neu: Baum ab 142 px je 28 px (Eingang, Archiv, Projekte), Zeilen der Liste ab
147 px je 34 px.
"""
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (check, ctl, finish, info, restart_service, screenshot, sh, tastatur_halten, tasten,  # noqa: E402
                 tiles, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
D = "/home/one/Dateien"
SEITE_X = 90
BAUM_Y = 142                    # erste Zeile des Baums (Eingang), dann je 28 px
LISTE_X = 210 + 200
ZEILE_Y = 147                   # erste Zeile der Liste, dann je 34 px


def zeile(i):
    return ZEILE_Y + 34 * i


def baum(i):
    return BAUM_Y + 28 * i


def zeiger(*args):
    return ["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
            os.path.join(HERE, "zeiger.py")] + [str(a) for a in args]


def klick(x, y, art="klick"):
    sh(zeiger(art, x, y, 1280, 800), check_rc=True)
    time.sleep(0.7)


def ziehen(x1, y1, x2, y2, taste=None):
    """Ziehen mit dem virtuellen Zeiger (300 ms); mit taste hält eine eigene virtuelle Tastatur sie die ganze Zeit."""
    t = None
    if taste:
        t = subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "wtype",
                              "-P", "Shift_L", "-p", "Shift_L", "-s", "150", "-M", taste, "-s", "2600", "-m", taste])
        time.sleep(0.6)
    sh(zeiger("ziehen", x1, y1, x2, y2, 1280, 800, 300), check_rc=True)
    time.sleep(1.0)
    if t:
        t.wait()
        time.sleep(0.4)


def cog_stufe():
    _rc, v, _e = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity([0-9]+)\Z", v.strip())
    return int(m.group(1)) if m else 0


def tile_rect(art):
    for t in tiles().values():
        if t.get("art") == art and t["visible"]:
            r = t["rect"]
            return r["x"], r["y"], r["w"], r["h"]


def arten():
    return sorted(str(t.get("art")) for t in tiles().values())


def schreiben(pfad, inhalt):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w") as f:
        f.write(inhalt)


def vorbereiten():
    for e in os.listdir(D) if os.path.isdir(D) else []:
        p = os.path.join(D, e)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    for n in ("x.txt", "y.txt"):
        schreiben(D + "/Eingang/" + n, n + "\n")
    os.makedirs(D + "/Archiv")
    os.makedirs(D + "/Projekte")
    sh(["chown", "-hR", "one:one", D])


def lesen(pfad):
    with open(pfad, encoding="utf-8") as f:
        return f.read()


def inhalt(ordner):
    p = os.path.join(D, ordner)
    return sorted(os.listdir(p)) if os.path.isdir(p) else []


def kopieren_nach_oeffnen(x, y):
    """Rechte Taste auf die erste Zeile, im Menü der fünfte Punkt „Kopieren nach …“, Enter."""
    klick(x + LISTE_X, y + zeile(0), "rechtsklick")
    tasten(*(["-k", "Down"] * 5))
    time.sleep(0.4)
    tasten("-k", "Return")
    time.sleep(0.8)


def main():
    print("Dateien: Kopieren nach … und Ziehen mit Strg")
    stufe = cog_stufe()
    check("unser cog mit Patch 0012 (+onehumanity12 oder neuer)", stufe >= 12, stufe)
    vorbereiten()
    restart_service()
    tastatur_halten()     # wie ein echtes Gerät: mit Tastatur, sonst hat die Kachel nie den Fokus
    ctl("befehl", "layout.setzen", "full")
    rc, r = ctl("befehl", "dateien.oeffnen")
    check("Dateien-Kachel offen", rc == 0 and wait_until(lambda: tile_rect("dateien"), 15), r)
    time.sleep(2.0)
    x, y, w, h = tile_rect("dateien")
    info("Kachel bei %d,%d (%dx%d)" % (x, y, w, h))
    klick(x + SEITE_X, y + baum(0))                         # Eingang: x.txt, y.txt
    klick(x + LISTE_X, y + zeile(0))                        # x.txt gewählt

    # 1) Kopieren nach …: erst Esc in der Ordnerauswahl, dann Archiv
    kopieren_nach_oeffnen(x, y)
    tasten("-k", "Down")
    time.sleep(0.4)
    tasten("-k", "Escape")
    time.sleep(0.8)
    check("Esc in der Ordnerauswahl: nichts kopiert",
          inhalt("Archiv") == [] and inhalt("Projekte") == [] and inhalt("Eingang") == ["x.txt", "y.txt"]
          and "x.txt" not in inhalt(""), (inhalt(""), inhalt("Archiv"), inhalt("Eingang")))
    kopieren_nach_oeffnen(x, y)
    tasten(*(["-k", "Down"] * 3))                           # Dateien, Eingang, Archiv
    time.sleep(0.5)
    screenshot("dateien-kopieren-1-auswahl")
    tasten("-k", "Return")
    check("Kopieren nach … Archiv: x.txt im Archiv und weiter im Eingang",
          wait_until(lambda: inhalt("Archiv") == ["x.txt"], 6) and inhalt("Eingang") == ["x.txt", "y.txt"],
          (inhalt("Archiv"), inhalt("Eingang")))
    time.sleep(0.8)
    check("  dabei nichts geöffnet (nur die Dateien-Kachel)", arten() == ["dateien"], arten())

    # 2) Ziehen auf Projekte im Baum: mit Strg kopiert, ohne Strg verschoben
    ziehen(x + LISTE_X, y + zeile(0), x + SEITE_X, y + baum(2), taste="ctrl")
    check("Mit Strg auf Projekte gezogen: x.txt kopiert (in Projekte und weiter im Eingang)",
          wait_until(lambda: "x.txt" in inhalt("Projekte"), 6) and inhalt("Eingang") == ["x.txt", "y.txt"],
          (inhalt("Projekte"), inhalt("Eingang")))
    screenshot("dateien-kopieren-2-strg-gezogen")
    time.sleep(0.8)
    ziehen(x + LISTE_X, y + zeile(1), x + SEITE_X, y + baum(2))
    check("Gegenprobe ohne Strg: y.txt verschoben (in Projekte, nicht mehr im Eingang)",
          wait_until(lambda: inhalt("Projekte") == ["x.txt", "y.txt"], 6) and inhalt("Eingang") == ["x.txt"],
          (inhalt("Projekte"), inhalt("Eingang")))
    check("Inhalt der Kopien unverändert",
          lesen(D + "/Archiv/x.txt") == "x.txt\n" and lesen(D + "/Projekte/x.txt") == "x.txt\n")

    restart_service()
    finish()


if __name__ == "__main__":
    main()
