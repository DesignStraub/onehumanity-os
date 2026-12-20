#!/usr/bin/env python3
"""Dateien, neue Oberfläche (8.12., PLAN 3l): Ordner in Ordnern, Mehrfachauswahl, Kopieren und Einfügen,
Umbenennen in der Zeile, neuer Ordner, Ordner ziehen, Kontextmenü, Papierkorb (wiederherstellen, leeren mit
Rückfrage), Suche über alle Ordner. Als root in der VM (Profil dev), mit dem virtuellen Zeiger (zeiger.py) und
wtype. Geprüft wird an den Dateien selbst und an wenigen Pixeln; dazu Bilder in artifacts/.

Strg+Klick und Umschalt+Klick brauchen cog ab +onehumanity12 (Patch 0012: Zusatztasten bei Mausereignissen), Alt+Pfeil
den Verlauf der Seite (cog fängt die Tasten ab und geht im Verlauf). Der Test hält eine virtuelle Tastatur wie ein
echtes Gerät (lib.tastatur_halten), sonst hätte die Kachel nie den Fokus.

Lage in der Kachel (dateien.css): Seitenleiste 210 px (Orte Zuletzt, Dateien, Papierkorb: Mitte 24, 52, 80; Baum ab
128 px, je 28 px, Eingang zuerst), Aktionen in 50..94 px, Zeilen der Liste ab 130 px, je 34 px, Ordner zuerst, dann
nach Namen.
"""
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (_pixels, check, ctl, finish, info, restart_service, screenshot, sh, state,  # noqa: E402
                 tastatur_halten, tasten, tiles, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
D = "/home/one/Dateien"
KORB = D + "/.papierkorb"
SEITE_X = 90
ORT_Y = {"zuletzt": 24, "dateien": 52, "papierkorb": 80}
BAUM_Y = 142                    # erste Zeile des Baums, dann je 28 px
LISTE_X = 210 + 200
ZEILE_Y = 147                   # erste Zeile der Liste, dann je 34 px
SYMBOL_X = 210 + 8 + 10 + 10    # Mitte des Symbols einer Zeile
FREI_X = 210 + 430              # zwischen Name und „Geändert“: in jeder Zeile leer (Kachel 1256 px breit)
DATUM_X = 210 + 540             # Spalte „Geändert“: in der Zeile eines neuen Ordners leer, solange er entsteht
AKTION_Y = 72                   # Leiste der Aktionen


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


def cog_stufe():
    _rc, v, _e = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity([0-9]+)\Z", v.strip())
    return int(m.group(1)) if m else 0


def mit_taste(taste, x, y):
    """Klick, während Strg oder Umschalt gedrückt ist (eigene virtuelle Tastatur, parallel)."""
    t = subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "wtype",
                          "-P", "Shift_L", "-p", "Shift_L", "-s", "150", "-M", taste, "-s", "1600", "-m", taste])
    time.sleep(0.6)
    klick(x, y)
    t.wait()
    time.sleep(0.4)


def ziehen(x1, y1, x2, y2):
    sh(zeiger("ziehen", x1, y1, x2, y2, 1280, 800, 300), check_rc=True)
    time.sleep(1.0)


def tile_rect(art):
    for t in tiles().values():
        if t.get("art") == art and t["visible"]:
            r = t["rect"]
            return r["x"], r["y"], r["w"], r["h"]


def px(x, y):
    w, _h, raw = _pixels()
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def gewaehlt(p):
    """Zeile gewählt (Liste mit Fokus: kräftiges Blau)."""
    return p[2] > 180 and p[0] < 80


def ordner_symbol(p):
    """Ordnersymbol (74, 163, 255); nicht das Zeichen einer Datei (CSV: 94, 92, 230, mit weißer Schrift)."""
    return p[2] > 200 and p[0] < 110 and p[1] - p[0] > 50


def leer(p):
    """Keine Zeile: Grund der Liste (#0c0c0d; dunkel wie alle System-Seiten seit 20.12., 3zg). Unter der letzten
    Zeile gibt es keine Streifen."""
    return max(abs(a - b) for a, b in zip(p, (12, 12, 13))) <= 6


def blau(p):
    """Markierter Punkt im Kontextmenü (#0071e3)."""
    return p[2] > 180 and p[0] < 60


def schreiben(pfad, inhalt):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w") as f:
        f.write(inhalt)


def vorbereiten():
    for e in os.listdir(D) if os.path.isdir(D) else []:
        p = os.path.join(D, e)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    os.makedirs(D + "/Eingang")
    os.makedirs(D + "/Archiv")
    for n in ("a.txt", "b.txt", "c.txt"):
        schreiben(D + "/Eingang/" + n, n + "\n")
    schreiben(D + "/Projekte/Sonne/plan.txt", "Plan für die Sonne\n")
    schreiben(D + "/Liste.csv", "a,b\n1,2\n")
    sh(["chown", "-hR", "one:one", D])


def im_korb():
    return sorted(e for e in os.listdir(KORB) if not e.endswith(".json")) if os.path.isdir(KORB) else []


def ansichten():
    return [t for t in tiles().values() if t.get("art") == "ansicht"]


def main():
    print("Dateien – neue Oberfläche: Ordner, Auswahl, Kopieren, Papierkorb")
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

    # 1) Start bei „Dateien“: Ordner zuerst (Archiv, Eingang, Projekte), dann Liste.csv
    screenshot("dateien-neu-1-start")
    check("Start bei Dateien: erste Zeile ein Ordner", ordner_symbol(px(x + SYMBOL_X, y + zeile(0))),
          px(x + SYMBOL_X, y + zeile(0)))
    check("  vierte Zeile die Datei Liste.csv (kein Ordnersymbol)",
          not ordner_symbol(px(x + SYMBOL_X, y + zeile(3))) and not leer(px(x + SYMBOL_X, y + zeile(3))),
          px(x + SYMBOL_X, y + zeile(3)))

    # 2) Doppelklick auf Projekte: darin nur der Ordner Sonne; Alt+Pfeil links: zurück
    klick(x + LISTE_X, y + zeile(2), "doppelklick")
    time.sleep(0.6)
    screenshot("dateien-neu-2-projekte")
    check("Doppelklick öffnet Projekte: eine Zeile, ein Ordner",
          ordner_symbol(px(x + SYMBOL_X, y + zeile(0))) and leer(px(x + SYMBOL_X, y + zeile(1))),
          (px(x + SYMBOL_X, y + zeile(0)), px(x + SYMBOL_X, y + zeile(1))))
    tasten("-M", "alt", "-k", "Left", "-m", "alt")
    time.sleep(0.8)
    check("Alt+Pfeil links: zurück bei Dateien (wieder vier Zeilen)", not leer(px(x + SYMBOL_X, y + zeile(3))),
          px(x + SYMBOL_X, y + zeile(3)))

    # 3) Eingang (links im Baum): a, b, c. Klick a, Umschalt+Klick c: alle drei. Klick a (nur noch a), Strg+Klick c:
    #    a und c; Entf: beide im Papierkorb
    klick(x + SEITE_X, y + baum(0))
    klick(x + LISTE_X, y + zeile(0))
    mit_taste("shift", x + LISTE_X, y + zeile(2))
    a, b, c = (px(x + LISTE_X + 200, y + zeile(i)) for i in range(3))
    check("Umschalt+Klick: alle drei Zeilen gewählt", gewaehlt(a) and gewaehlt(b) and gewaehlt(c), (a, b, c))
    klick(x + LISTE_X, y + zeile(0))
    mit_taste("ctrl", x + LISTE_X, y + zeile(2))
    a, b, c = (px(x + LISTE_X + 200, y + zeile(i)) for i in range(3))
    screenshot("dateien-neu-3-mehrfachauswahl")
    check("Strg+Klick: zwei Zeilen gewählt, die mittlere nicht", gewaehlt(a) and gewaehlt(c) and not gewaehlt(b),
          (a, b, c))
    tasten("-k", "Delete")
    check("Entf: beide gewählten im Papierkorb, b bleibt",
          wait_until(lambda: sorted(os.listdir(D + "/Eingang")) == ["b.txt"], 6) and len(im_korb()) == 2,
          (sorted(os.listdir(D + "/Eingang")), im_korb()))

    # 4) Strg+C auf b, Archiv (links), Strg+V: kopiert; Umbenennen mit F2; neuer Ordner mit Strg+Umschalt+N
    klick(x + LISTE_X, y + zeile(0))
    tasten("-M", "ctrl", "-k", "c", "-m", "ctrl")
    klick(x + SEITE_X, y + baum(1))
    tasten("-M", "ctrl", "-k", "v", "-m", "ctrl")
    check("Strg+C, Strg+V: b.txt im Archiv und weiter im Eingang",
          wait_until(lambda: os.path.isfile(D + "/Archiv/b.txt"), 6) and os.path.isfile(D + "/Eingang/b.txt"),
          sorted(os.listdir(D + "/Archiv")))
    time.sleep(0.8)
    tasten("-k", "F2")
    time.sleep(0.5)
    screenshot("dateien-neu-4a-umbenennen")     # das Feld in der gewählten Zeile (Aussehen wie beim neuen Ordner)
    tasten("umbenannt")
    tasten("-k", "Return")
    check("F2: in der Zeile umbenannt, die Endung bleibt",
          wait_until(lambda: sorted(os.listdir(D + "/Archiv")) == ["umbenannt.txt"], 6),
          sorted(os.listdir(D + "/Archiv")))
    time.sleep(0.6)
    tasten("-M", "ctrl", "-M", "shift", "-k", "n", "-m", "shift", "-m", "ctrl")
    time.sleep(0.6)
    screenshot("dateien-neu-4-neuer-ordner")
    # Wie im Finder ist gleich der neue Ordner gewählt (oberste Zeile), nicht mehr umbenannt.txt darunter; bis 21.12.
    # blieb es blau (PLAN.md 3zh). Esc legt keinen Ordner an und bringt die vorige Auswahl zurück.
    w_px, _h_px, raw = _pixels()
    punkt = lambda qx, qy: tuple(raw[(qy * w_px + qx) * 3:(qy * w_px + qx) * 3 + 3])  # noqa: E731
    neu_p, alt_p = punkt(x + DATUM_X, y + zeile(0)), punkt(x + FREI_X, y + zeile(1))
    check("Strg+Umschalt+N: gewählt ist der neue Ordner, nicht mehr die Datei davor",
          gewaehlt(neu_p) and not gewaehlt(alt_p), (neu_p, alt_p))
    tasten("-k", "Escape")
    time.sleep(0.6)
    zurueck_p = px(x + FREI_X, y + zeile(0))
    check("Esc: kein neuer Ordner, die Datei wieder gewählt",
          gewaehlt(zurueck_p) and sorted(os.listdir(D + "/Archiv")) == ["umbenannt.txt"],
          (zurueck_p, sorted(os.listdir(D + "/Archiv"))))
    tasten("-M", "ctrl", "-M", "shift", "-k", "n", "-m", "shift", "-m", "ctrl")
    time.sleep(0.6)
    tasten("Bilder")
    tasten("-k", "Return")
    check("Strg+Umschalt+N: neuer Ordner im Archiv",
          wait_until(lambda: os.path.isdir(D + "/Archiv/Bilder"), 6), sorted(os.listdir(D + "/Archiv")))
    time.sleep(1.0)

    # 5) Ordner Bilder (erste Zeile) links auf Projekte ziehen. Der Baum zeigt Archiv offen: Eingang, Archiv,
    #    Bilder, Projekte
    ziehen(x + LISTE_X, y + zeile(0), x + SEITE_X, y + baum(3))
    check("Ordner auf Projekte gezogen: verschoben",
          wait_until(lambda: os.path.isdir(D + "/Projekte/Bilder"), 6) and not os.path.exists(D + "/Archiv/Bilder"),
          (sorted(os.listdir(D + "/Archiv")), sorted(os.listdir(D + "/Projekte"))))
    time.sleep(0.8)
    screenshot("dateien-neu-5-gezogen")

    # 6) Kontextmenü (rechte Taste) auf umbenannt.txt, Pfeil runter markiert „Öffnen“, Esc schließt
    klick(x + LISTE_X, y + zeile(0), "rechtsklick")
    tasten("-k", "Down")
    time.sleep(0.5)
    punkt = px(x + LISTE_X + 60, y + zeile(0) + 5 + 14)
    screenshot("dateien-neu-6-kontextmenue")
    check("Kontextmenü offen, erster Punkt markiert (blau)", blau(punkt), punkt)
    tasten("-k", "Escape")
    time.sleep(0.5)
    check("  Esc schließt es", not blau(px(x + LISTE_X + 60, y + zeile(0) + 19)),
          px(x + LISTE_X + 60, y + zeile(0) + 19))

    # 7) Papierkorb: erste Zeile wiederherstellen (erster Knopf der Aktionen), dann leeren (rechte Taste auf die
    #    freie Fläche, „Papierkorb leeren …“, in der Rückfrage Tab auf „Papierkorb leeren“, Enter)
    klick(x + SEITE_X, y + ORT_Y["papierkorb"])
    klick(x + LISTE_X, y + zeile(0))
    screenshot("dateien-neu-7-papierkorb")
    klick(x + 210 + 50, y + AKTION_Y)
    check("Wiederherstellen: eine Datei zurück im Eingang",
          wait_until(lambda: len(os.listdir(D + "/Eingang")) == 2, 6) and len(im_korb()) == 1,
          (sorted(os.listdir(D + "/Eingang")), im_korb()))
    klick(x + SEITE_X, y + ORT_Y["papierkorb"])
    klick(x + LISTE_X + 100, y + 500, "rechtsklick")
    tasten("-k", "Down", "-k", "Return")
    time.sleep(0.8)
    screenshot("dateien-neu-8-rueckfrage")
    check("  Rückfrage vor dem Leeren: noch nichts gelöscht", len(im_korb()) == 1, im_korb())
    tasten("-k", "Tab", "-k", "Return")
    check("Papierkorb leeren nach der Rückfrage: leer", wait_until(lambda: not im_korb(), 6), im_korb())

    # 8) Suche über alle Ordner: „/“, „plan“, Pfeil runter, Enter öffnet plan.txt aus Projekte/Sonne
    klick(x + SEITE_X, y + ORT_Y["dateien"])
    tasten("/")
    time.sleep(0.4)
    tasten("plan")
    time.sleep(0.8)
    screenshot("dateien-neu-9-suche")
    tasten("-k", "Down", "-k", "Return")
    check("Suche in allen Ordnern: Enter öffnet Projekte/Sonne/plan.txt",
          wait_until(lambda: [a for a in ansichten() if a.get("titel") == "plan.txt"], 10), ansichten())
    time.sleep(1.0)
    for t in ansichten():
        ctl("close", t["id"])
    wait_until(lambda: not ansichten(), 10)

    # 9) Schmal (Viertel): ohne Seitenleiste, Aktionen nur als Symbole
    ctl("befehl", "layout.setzen", "quarters")
    time.sleep(1.5)
    screenshot("dateien-neu-10-schmal")
    check("Ordnerstruktur unverändert (nichts verloren)",
          os.path.isfile(D + "/Projekte/Sonne/plan.txt") and os.path.isfile(D + "/Liste.csv")
          and os.path.isfile(D + "/Archiv/umbenannt.txt"), sorted(os.listdir(D)))
    check("Kachel lief durch (keine weitere Dateien-Kachel)",
          len([t for t in tiles().values() if t.get("art") == "dateien"]) == 1, state().get("focused_tile"))

    restart_service()
    finish()


if __name__ == "__main__":
    main()
