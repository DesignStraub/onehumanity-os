#!/usr/bin/env python3
"""Leiste: Lage halten, solange der Zeiger auf ihr ist (10.12., PLAN.md 3q; Befund beim Trailer). Das Dock steht
mittig und ist mit einer Website als aktivem Fenster breiter (Domain) als mit einer App. Holte ein Klick in der Leiste
ein anderes Fenster nach vorn, rückten die Bilder unter dem Zeiger weg (Wikipedia gegen eine App: 74 px), und ein
zweiter Klick an derselben Stelle traf daneben. Jetzt bleibt das Element unter dem Zeiger stehen; erst wenn er die
Leiste verlässt, gleitet das Dock zurück in die Mitte.

Geprüft mit einem virtuellen Zeiger, ein Gerät für den ganzen Weg (zeiger.py pfad; endet ein Gerät, meldet Sway
„leave“, und das Dock ginge sofort zurück): Hälften mit der Testseite (Website) und Notizen (App), Notizen aktiv.
Klick auf das Feld der Website im Bild: sie ist aktiv, die Felder stehen still; Zeiger auf die Kacheln: die Felder
rücken nach links (das breitere Dock steht wieder mittig). Klick auf das Feld von Notizen: wieder still; Zeiger weg:
zurück an der Anfangsstelle. Dann ruht der Zeiger auf „+“, und der Rechner kommt dazu (onectl): Er bekommt einen
neuen Desktop, links von „+“ erscheint ein Bild mehr, „+“ bleibt unter dem Zeiger (so klickt man es mehrmals
hintereinander); Zeiger weg: das breitere Dock steht wieder mittig. Das neue Bild liegt dann genau dort, wo vorher das
erste lag; gemessen am Feld des Rechners (das erste Bild ist jetzt blasser, .mini ohne .sichtbar). Solange der Zeiger
auf „+“ liegt, zeigen die Bilder, wohin ein weiteres Fenster käme ("neu" der Ausgabe): das Feld des Rechners dann in
dieser Aufteilung.

Gemessen wird die Mitte der Felder: Ring (aktiv) und Hover liegen innen und ringsum gleich breit, die Mitte bleibt.
Der Mauszeiger ist im Bildschirmfoto zu sehen; geklickt wird deshalb unter den Zeilen, in denen der Test die Felder
liest (die Spitze des Pfeils ist seine linke obere Ecke).

Gefunden damit (10.12.): Nach dem Klick auf ein Feld meldete WebKit ein mouseleave mit einer Lage innerhalb der
Fläche; die Leiste hielt sich für verlassen und glitt unter dem Zeiger zurück. Jetzt zählt nur ein Verlassen nach außen.

Als root in der VM (Profil dev), 1280 x 800, Form der Leiste: schwebend (Standard)."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (BILD_UNTEN_Y, DOCK_Y, MINI_ABSTAND, MINI_B, TEST, check, ctl, felder_im_bild,  # noqa: E402
                 fenster_rgb, finish, info, nahe, plus_x, restart_service, screenshot, sh, start_probe_server,
                 state, tiles, wait_painted, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
WEG = (640, 200)                        # Zeiger über den Kacheln, nicht auf der Leiste
STILL = 2                               # px: so genau liest der Test die Mitte eines Feldes aus dem Bild
KLICK_Y = BILD_UNTEN_Y + 3              # noch im Feld (Bild 28 px hoch), unter beiden Zeilen von felder_im_bild
FELDER = {"full": [(0, 12)], "halves": [(0, 6), (6, 6)], "columns": [(0, 4), (4, 4), (8, 4)],
          "quarters": [(0, 6), (6, 6), (0, 6), (6, 6)]}    # (x, w) je Feld in Zwölfteln (layout.STANDARD)


def mitte_im_bild(layout, feld):
    """Wo die Mitte eines Feldes im Bild liegt, ab dessen linker Kante (px)."""
    x, w = FELDER[layout][feld]
    return (x + w / 2.0) / 12 * MINI_B


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args], check_rc=True)


def pfad(*punkte):
    """Ein Gerät für den ganzen Weg (läuft nebenher): (x, y, halten_ms), halten < 0: dort erst klicken."""
    args = [str(v) for p in punkte for v in p]
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "pfad", str(W), str(H)] + args,
                            stdout=subprocess.PIPE, universal_newlines=True)


def angekommen(z):
    t = z.stdout.readline().split()
    return float(t[3]) if len(t) == 4 and t[0] == "an" else None


def gleich(a, b):
    """Beide Felder an derselben Stelle (Mitte, auf STILL genau)."""
    return sorted(a) == sorted(b) and all(abs(a[k][0] - b[k][0]) <= STILL for k in a)


def wechsel(ids, farben, ziel, pos, schritt):
    """Klick auf das Feld von ziel, der Zeiger bleibt dort; dann auf die Kacheln. Lage der Felder danach."""
    z = pfad((pos[ziel][0], KLICK_Y, -2600), (WEG[0], WEG[1], 1600))
    t = angekommen(z)
    ok = wait_until(lambda: state()["focused_tile"] == ids[ziel], 2, 0.05)
    check("%s: Klick auf das Feld von %s holt es nach vorn" % (schritt, ziel), ok, state()["focused_tile"])
    time.sleep(max(0.0, t + 1.0 - time.monotonic()) if t else 1.0)     # Umbau und Gleiten sind vorbei
    gehalten = felder_im_bild(farben)
    screenshot("leiste-halten-%s-gehalten" % schritt)
    check("%s: Zeiger auf der Leiste: die Felder stehen still, das Feld bleibt unter dem Zeiger" % schritt,
          gleich(gehalten, pos), (pos, gehalten))
    angekommen(z)                                                   # Zeiger auf den Kacheln
    time.sleep(1.0)
    mitte = felder_im_bild(farben)
    screenshot("leiste-halten-%s-mitte" % schritt)
    z.wait()
    return mitte


def main():
    print("Leiste: Lage halten, solange der Zeiger auf ihr ist (10.12.)")
    restart_service()
    start_probe_server()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    ctl("open", TEST + "/A.html", "--output", "HEADLESS-1")
    ok = wait_until(lambda: len(tiles()) == 1 and all(t["ready"] for t in tiles().values()), 30)
    ctl("befehl", "app.oeffnen", "notizen")
    ok = ok and wait_until(lambda: len(tiles()) == 2 and all(t["ready"] for t in tiles().values()), 30)
    check("Hälften: die Testseite (Website) und Notizen (App)", ok, tiles())
    if not ok:
        return finish()
    ids = {("web" if t["art"] == "web" else "app"): k for k, t in tiles().items()}
    ctl("focus", ids["app"])
    wait_painted()
    time.sleep(1.5)
    zeiger("bewegen", WEG[0], WEG[1], W, H)
    farben = {a: fenster_rgb(k) for a, k in ids.items()}
    info("Farben auf der Leiste: %s" % {a: "#%02x%02x%02x" % c for a, c in farben.items()})
    check("Website und App haben verschiedene Farben", not nahe(farben["web"], farben["app"], 40), farben)
    time.sleep(0.8)
    pos0 = felder_im_bild(farben)
    check("Bild: zwei Felder, Notizen aktiv", len(pos0) == 2 and state()["focused_tile"] == ids["app"], pos0)
    screenshot("leiste-halten-0-anfang")
    if len(pos0) != 2:
        return finish()

    # Website nach vorn: Das Dock wird breiter (Domain)
    pos1 = wechsel(ids, farben, "web", pos0, "1")
    check("1: Zeiger weg: das breitere Dock steht wieder mittig, die Felder weiter links",
          len(pos1) == 2 and all(pos1[k][0] <= pos0[k][0] - 8 for k in pos0), (pos0, pos1))
    if len(pos1) != 2:
        return finish()
    # Notizen nach vorn: Das Dock wird wieder schmaler
    pos2 = wechsel(ids, farben, "app", pos1, "2")
    check("2: Zeiger weg: die Felder wieder an der Anfangsstelle", gleich(pos2, pos0), (pos0, pos2))

    # „+“: Der Zeiger ruht darauf, ein drittes Fenster kommt auf einen neuen Desktop (ein Bild mehr links von „+“)
    links = pos2["web"][0] - mitte_im_bild("halves", 0)              # linke Kante des Bildes (Website: Feld 0)
    # unten auf „+“ (gleich groß wie ein Bild): Der Pfeil verdeckt keine der beiden Zeilen von felder_im_bild
    z = pfad((int(round(plus_x(links, 1))), KLICK_Y, 6000), (WEG[0], WEG[1], 1600))   # zeiger.py: ganze Zahlen
    t = angekommen(z)
    if t is None:
        check("3: Zeiger liegt auf „+“", False, z.communicate())
        return finish()
    time.sleep(0.6)                                                 # Vorschau zu „+“ steht
    ctl("befehl", "app.oeffnen", "rechner")
    ok = wait_until(lambda: len(tiles()) == 3 and all(x["ready"] for x in tiles().values()) and
                    len((state().get("outputs") or [{}])[0].get("seiten") or []) == 2, 10, 0.05)
    check("3: Rechner offen, auf einem zweiten Desktop", ok, [(x["art"], x.get("slot")) for x in tiles().values()])
    if not ok:
        z.wait()
        return finish()
    rid = next(k for k, x in tiles().items() if x["art"] == "rechner")
    o = state()["outputs"][0]
    seite = o["seiten"][1]
    vor = ((o.get("neu") or {}).get("seiten") or [None, None])[1:2]
    vor = vor[0] if vor else None                                   # derselbe Desktop in der Vorschau zu „+“
    if not all(x and x.get("layout") in FELDER and rid in (x.get("kacheln") or []) for x in (seite, vor)):
        check("3: Aufteilung des neuen Desktops bekannt, jetzt und in der Vorschau", False, (seite, vor))
        z.wait()
        return finish()
    versatz = mitte_im_bild(vor["layout"], vor["kacheln"].index(rid))           # Zeiger auf „+“: mit Vorschau
    versatz4 = mitte_im_bild(seite["layout"], seite["kacheln"].index(rid))      # Zeiger weg
    rechner = {"rechner": fenster_rgb(rid)}
    info("Rechner auf der Leiste: #%02x%02x%02x, neuer Desktop: %s, in der Vorschau: %s" %
         (rechner["rechner"] + (seite, vor)))
    time.sleep(0.8)                                                 # Umbau und Gleiten sind vorbei
    r3 = felder_im_bild(rechner).get("rechner")
    rechtzeitig = t is not None and time.monotonic() < t + 5.5      # der Zeiger lag dabei noch auf „+“
    screenshot("leiste-halten-3-plus")
    check("3: Zeiger auf „+“: es bleibt unter ihm, das neue Bild liegt, wo das erste lag",
          rechtzeitig and r3 is not None and abs(r3[0] - (links + versatz)) <= STILL,
          (links, versatz, r3, "gemessen nach %.1f s" % (time.monotonic() - t) if t else None))
    angekommen(z)
    time.sleep(1.0)
    r4 = felder_im_bild(rechner).get("rechner")
    screenshot("leiste-halten-3-mitte")
    z.wait()
    # mittig: ein Bild mehr (MINI_B + MINI_ABSTAND), sonst gleich breit (Notizen und Rechner: Farbe und „ד)
    halb = (MINI_B + MINI_ABSTAND) / 2.0
    check("3: Zeiger weg: das breitere Dock steht wieder mittig",
          r4 is not None and abs(r4[0] - (links + versatz4 + halb)) <= STILL + 1, (links, versatz4, r4))
    return finish()


if __name__ == "__main__":
    sys.exit(main())
