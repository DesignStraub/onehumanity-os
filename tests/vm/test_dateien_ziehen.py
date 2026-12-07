#!/usr/bin/env python3
"""Dateien: eine Datei auf einen Ordner ziehen (7.12., Oberfläche neu 8.12., PLAN 3l). Als root in der VM (Profil dev).

WPE kennt kein Ziehen und Ablegen von HTML; die Dateien-Kachel zieht selbst mit Zeiger-Ereignissen. Geprüft mit dem
virtuellen Zeiger (zeiger.py ziehen): Ein Klick wählt weiter, eine Zeile auf einen Ordner links verschiebt die Datei,
auf den Papierkorb legt sie sie dort ab; während des Ziehens ist das Ziel umrandet; auf den eigenen Ordner geschieht
nichts.
"""
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (_pixels, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 tastatur_halten, tiles, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
D = "/home/one/Dateien"
KORB = D + "/.papierkorb"
# Lage in der Kachel (dateien.css, seit 8.12.): Seitenleiste 210 px; Orte Zuletzt, Dateien, Papierkorb (Mitte 24, 52,
# 80), der Baum ab 128 px (Eingang zuerst), Zeilen je 28 px ab 8 px vom Rand. Liste rechts davon: Zeilen ab 130 px,
# je 34 px hoch, nach Namen sortiert.
SEITE_X = 90
ORDNER_Y = (142, 170)           # Eingang, Projekt Sonne
KORB_Y = 80
RING_X = 9                      # linker Innenrand einer Zeile der Seitenleiste (2 px Akzent ab 8 px)
ZEILE_X = 210 + 200
ZEILE_Y = (147, 181)


def zeiger(*args):
    return ["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
            os.path.join(HERE, "zeiger.py")] + [str(a) for a in args]


def klick(x, y):
    sh(zeiger("klick", x, y, 1280, 800), check_rc=True)
    time.sleep(0.6)


def ziehen(x1, y1, x2, y2, halten_ms=0):
    sh(zeiger("ziehen", x1, y1, x2, y2, 1280, 800, halten_ms), check_rc=True)
    time.sleep(0.8)


def tile_rect(art):
    for t in tiles().values():
        if t.get("art") == art and t["visible"]:
            r = t["rect"]
            return r["x"], r["y"], r["w"], r["h"]


def vorbereiten():
    for e in os.listdir(D) if os.path.isdir(D) else []:
        p = os.path.join(D, e)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    os.makedirs(D + "/Eingang")
    os.makedirs(D + "/Projekt Sonne")
    for name, alter in (("Brief an Anna.txt", 0), ("Notiz.txt", 60), ("Rest.txt", 120)):
        with open(D + "/Eingang/" + name, "w") as f:
            f.write(name + "\n")
        os.utime(D + "/Eingang/" + name, (time.time() - alter, time.time() - alter))   # neueste zuerst
    sh(["chown", "-hR", "one:one", D])


def korb_namen():
    """Namen der Dateien im Papierkorb (je Eintrag eine Datei und ihre Angaben als .json)."""
    namen = []
    for e in sorted(os.listdir(KORB)) if os.path.isdir(KORB) else []:
        if e.endswith(".json"):
            with open(os.path.join(KORB, e), encoding="utf-8") as f:
                namen.append(json.load(f).get("name"))
    return namen


def px(x, y):
    w, _h, raw = _pixels()
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def blau(p):
    return p[2] > p[0] + 12


def main():
    print("Dateien – eine Datei auf einen Ordner ziehen")
    vorbereiten()
    restart_service()
    tastatur_halten()     # wie ein echtes Gerät: mit Tastatur, sonst hat die Kachel nie den Fokus
    ctl("befehl", "layout.setzen", "full")
    rc, r = ctl("befehl", "dateien.oeffnen")
    check("Dateien-Kachel offen", rc == 0 and wait_until(lambda: tile_rect("dateien"), 15), r)
    time.sleep(2.0)
    x, y, w, h = tile_rect("dateien")
    info("Kachel bei %d,%d (%dx%d)" % (x, y, w, h))
    klick(x + SEITE_X, y + ORDNER_Y[0])           # in den Eingang (die Kachel beginnt bei „Dateien“)

    # 1) Ein Klick wählt weiter (der Druck wird erst ab 6 px Weg zum Zug)
    klick(x + ZEILE_X, y + ZEILE_Y[0])
    check("Klick wählt die Zeile (blau hinterlegt)", blau(px(x + ZEILE_X + 200, y + ZEILE_Y[0])),
          px(x + ZEILE_X + 200, y + ZEILE_Y[0]))

    # 2) Ziehen auf "Projekt Sonne", während des Haltens: Ziel umrandet
    z = subprocess.Popen(zeiger("ziehen", x + ZEILE_X, y + ZEILE_Y[0], x + SEITE_X, y + ORDNER_Y[1], 1280, 800, 1200))
    time.sleep(1.4)
    rand = px(x + RING_X, y + ORDNER_Y[1])        # linker Innenrand der Zeile (2 px Akzent)
    flaeche = px(x + 170, y + ORDNER_Y[1])        # rechts in der Zeile: Hintergrund (leicht blau)
    screenshot("dateien-ziehen-1-ueber-ordner")
    check("beim Ziehen: Ziel umrandet und hinterlegt", blau(rand) and blau(flaeche), (rand, flaeche))
    check("  noch nichts verschoben", os.path.exists(D + "/Eingang/Brief an Anna.txt"))
    z.wait()
    check("losgelassen: Datei liegt in Projekt Sonne",
          wait_until(lambda: os.path.exists(D + "/Projekt Sonne/Brief an Anna.txt"), 5)
          and not os.path.exists(D + "/Eingang/Brief an Anna.txt"), sorted(os.listdir(D + "/Projekt Sonne")))
    time.sleep(1.0)
    check("  Umrandung danach weg", not blau(px(x + RING_X, y + ORDNER_Y[1])), px(x + RING_X, y + ORDNER_Y[1]))
    screenshot("dateien-ziehen-2-verschoben")

    # 3) Auf den eigenen Ordner: nichts geschieht
    ziehen(x + ZEILE_X, y + ZEILE_Y[0], x + SEITE_X, y + ORDNER_Y[0])
    check("auf den eigenen Ordner: nichts verschoben",
          sorted(os.listdir(D + "/Eingang")) == ["Notiz.txt", "Rest.txt"], sorted(os.listdir(D + "/Eingang")))

    # 4) Auf den Papierkorb: gelöscht (wie der Knopf, wiederherstellbar)
    ziehen(x + ZEILE_X, y + ZEILE_Y[0], x + SEITE_X, y + KORB_Y)
    weg = wait_until(lambda: not os.path.exists(D + "/Eingang/Notiz.txt"), 5)
    check("auf den Papierkorb: Datei liegt im Papierkorb", weg and korb_namen() == ["Notiz.txt"], korb_namen())
    check("  die übrige Datei bleibt", os.path.exists(D + "/Eingang/Rest.txt"))
    screenshot("dateien-ziehen-3-papierkorb")

    # 5) Kurzer Weg (unter 6 px) ist kein Zug
    ziehen(x + ZEILE_X, y + ZEILE_Y[0], x + ZEILE_X + 3, y + ZEILE_Y[0] + 2)
    check("kurzer Weg: nichts verschoben", os.path.exists(D + "/Eingang/Rest.txt"))

    restart_service()
    finish()


if __name__ == "__main__":
    main()
