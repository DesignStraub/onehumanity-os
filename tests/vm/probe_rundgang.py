#!/usr/bin/env python3
"""Probe (PLAN.md 3zf): Rundgang aus Nutzersicht. Nimmt jede Oberfläche bildschirmfüllend auf, wie sie jemand sieht,
der das System zum ersten Mal benutzt: Standard-Einstellungen, leerer Arbeitsplatz, Größe auto. Reihenfolge: leere
Felder, Plus, Suche (leer, mit Text, mit Adresse), Webseite mit Kopfleiste und Rechtsklickmenü, Notizen daneben, vier
Fenster, Leiste (Ein/Aus, Aufteilungen), Sperre, jede System-Seite allein, Ladefehler.
Bilder: artifacts/rg-<nr>-<name>.png. Kein Test mit Prüfungen: Die Bilder schaut man an. Die Webseite braucht Netz
(sonst zeigt sie den Ladefehler).
Als root in der VM (Profil dev), nie in der Anzeige-VM:
  python3 /usr/local/lib/onehumanity-os-tests/probe_rundgang.py [BREITExHOEHE]     (Standard 1920x1080)
Am Ende: Kacheln zu, entsperrt, Layout halves, Dienst neu (Ausgabe wieder 1280 x 800)."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (_pixels, ctl, log_von, restart_service, screenshot, sh, state, swaymsg,  # noqa: E402
                 tastatur_halten, tasten, tiles, wait_painted, wait_until, wayland_display, window_of_tile)

HERE = os.path.dirname(os.path.abspath(__file__))
EINST = ["", "darstellung", "leiste", "sperre", "konto", "energie", "sprache", "suche", "updates", "info"]
SEITEN = [("dateien", ["dateien.oeffnen"]), ("store", ["store.oeffnen"]), ("inbox", ["inbox.oeffnen"]),
          ("vorlage", ["vorlage.oeffnen"]), ("rechner", ["app.oeffnen", "rechner"]),
          ("notizen", ["app.oeffnen", "notizen"])]
W, H = 1920, 1080
_nr = [0]


def bild(name):
    _nr[0] += 1
    screenshot("rg-%02d-%s" % (_nr[0], name))


def _zeiger_cmd(*args):
    return ["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
            os.path.join(HERE, "zeiger.py")] + [str(a) for a in args]


def zeiger(art, x, y):
    """klick, rechtsklick oder bewegen an (x, y); wartet, bis zeiger.py fertig ist."""
    sh(_zeiger_cmd(art, int(x), int(y), W, H), check_rc=True)


def zeiger_halten(x, y, ms):
    """Zeiger nach (x, y) und das Gerät ms lang behalten (nebenher): Hover bleibt, das Bild entsteht in der Zeit."""
    return subprocess.Popen(_zeiger_cmd("bewegen", int(x), int(y), W, H, int(ms)),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def zeiger_an_oberkante(x, y, ms):
    """Wie eine Maus von 200 px darunter an die Oberkante (x, y) und dort ms halten (nebenher)."""
    return subprocess.Popen(_zeiger_cmd("pfad", W, H, int(x), int(y) + 200, 150, int(x), int(y), int(ms)),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def zeiger_weg():
    zeiger("bewegen", W - 2, 2)


def alle_zu():
    for tid in list(tiles()):
        ctl("close", tid)
    wait_until(lambda: not tiles(), 10)


def ruhe(s=1.5):
    wait_painted()
    time.sleep(s)


def kachel_mit(teil):
    t = [t for t in tiles().values() if teil in t["url"]]
    return t[0] if t else None


def menue_zeilen(tid):
    """Kontextmenüs der Kachel laut ihrem Log (Patch 0017), etwa „bild,link (Patch 0017)“ oder „leer (…)“."""
    return [z.split("Kontextmenue: ", 1)[1] for z in log_von("tile-" + tid).splitlines() if "Kontextmenue: " in z]


def rect_von(tid):
    return (window_of_tile(tid) or {}).get("rect")


def suche_offen():
    return bool((state() or {}).get("suche_offen"))


def leiste():
    """Linke und rechte Kante der Leiste (Form schwebend, unten) und die Zeile ihrer Mitte: dort die Pille suchen."""
    w, h, px = _pixels()
    y = h - 10 - 19
    i0 = (y * w + 4) * 3
    hg = tuple(px[i0:i0 + 3])
    xs = [x for x in range(w)
          if max(abs(a - b) for a, b in zip(px[(y * w + x) * 3:(y * w + x) * 3 + 3], hg)) > 6]
    return (min(xs), max(xs), y) if xs else None


def oeffnen(befehl, *args):
    vorher = set(tiles())
    rc, out = ctl("befehl", befehl, *args)
    if rc != 0:
        print("   %s: Befehl scheitert: %s" % (befehl, out))
    wait_until(lambda: set(tiles()) - vorher, 10)
    ruhe(2.0)


def ablauf():
    # --- Erster Blick: zwei leere Felder (Standard halves) ---------------------------------------------------------
    alle_zu()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    zeiger_weg()
    time.sleep(2.0)
    bild("leer")
    lx, ly = W // 4, (H - 52) // 2
    h = zeiger_halten(lx, ly + 150, 3000)
    time.sleep(1.0)
    bild("plus-zeiger")
    h.wait()

    # --- Suche: Klick aufs Plus, Text, Adresse --------------------------------------------------------------------
    zeiger("klick", lx, ly)
    wait_until(suche_offen, 5)
    time.sleep(1.2)
    bild("suche")
    tasten("wetter morgen")
    time.sleep(1.5)
    bild("suche-text")
    tasten("-k", "Escape")
    wait_until(lambda: not suche_offen(), 5)
    time.sleep(0.6)
    zeiger("klick", lx, ly)
    wait_until(suche_offen, 5)
    time.sleep(0.8)
    tasten("debian.org")
    time.sleep(1.5)
    bild("suche-adresse")
    tasten("-k", "Return")
    web = wait_until(lambda: kachel_mit("debian.org"), 10)
    time.sleep(6.0)
    zeiger_weg()
    ruhe(1.0)
    bild("webseite")
    if web and rect_von(web["id"]):
        x, y, w, _h = rect_von(web["id"])
        h = zeiger_an_oberkante(x + w // 2, y + 3, 2500)
        time.sleep(1.3)
        bild("kopfleiste")
        h.wait()
        # Rechtsklick auf das Bild „People“ (ein Bild in einem Link; debian.org bei halber Breite in Full HD): Das
        # Menü kommt nur, wo es etwas anzubieten gibt (Patch 0017), hier „Bild herunterladen“ und „Link
        # herunterladen“. Bis 20.12. ging der Klick daneben ins Leere, das Bild zeigte kein Menü. Das Foto der
        # Konferenz ist für WebKit kein Bild (Menü „leer“).
        vorher = len(menue_zeilen(web["id"]))
        zeiger("rechtsklick", x + 63, y + 691)
        neu = wait_until(lambda: menue_zeilen(web["id"])[vorher:], 5)
        print("   Rechtsklick: Menü %s" % (neu[0] if neu else "fehlt im Log"))
        time.sleep(1.0)
        bild("rechtsklick")
        tasten("-k", "Escape")
        time.sleep(0.5)

    # --- Zweites Fenster, dann vier -----------------------------------------------------------------------------
    oeffnen("app.oeffnen", "notizen")
    zeiger_weg()
    bild("notizen-daneben")
    ctl("layout", "quarters", "--output", "HEADLESS-1")
    time.sleep(1.0)
    oeffnen("app.oeffnen", "rechner")
    oeffnen("dateien.oeffnen")
    zeiger_weg()
    ruhe(1.0)
    bild("vier-fenster")

    # --- Leiste: Ein/Aus (Zeiger, Menü), Aufteilungen (Rechtsklick auf die Desktops) -------------------------------
    k = leiste()
    print("   Leiste (links, rechts, Mitte y): %s" % (k,))
    if k:
        links, rechts, y = k
        h = zeiger_halten(rechts - 24, y, 2500)
        time.sleep(1.0)
        bild("leiste-ein-aus-zeiger")
        h.wait()
        zeiger("klick", rechts - 24, y)
        time.sleep(1.0)
        bild("leiste-ein-aus-menue")
        tasten("-k", "Escape")
        time.sleep(0.6)
        zeiger("klick", W // 2, 200)                      # Menü sicher zu (Klick in ein Fenster)
        time.sleep(0.6)
        zeiger("rechtsklick", links + 30, y)
        time.sleep(1.0)
        bild("leiste-aufteilungen")
        tasten("-k", "Escape")
        time.sleep(0.6)
        zeiger("klick", W // 2, 200)
        time.sleep(0.6)

    # --- Sperre -------------------------------------------------------------------------------------------------
    ctl("befehl", "sperre.sperren")
    time.sleep(2.5)
    bild("sperre")
    ctl("befehl", "sperre.entsperren")
    time.sleep(1.5)

    # --- System-Seiten, jede allein in der linken Hälfte ----------------------------------------------------------
    alle_zu()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    time.sleep(1.0)
    for b in EINST:
        if b == "":
            oeffnen("einstellungen.oeffnen")
        else:
            ctl("befehl", "einstellungen.oeffnen", "bereich=" + b)
            ruhe(1.5)
        zeiger_weg()
        bild("einst-" + (b or "start"))
    alle_zu()
    for name, befehl in SEITEN:
        oeffnen(*befehl)
        zeiger_weg()
        bild(name)
        alle_zu()

    # --- Ladefehler (Adresse, die es nicht gibt) ------------------------------------------------------------------
    ctl("open", "https://nicht-erreichbar.invalid/")
    time.sleep(5.0)
    zeiger_weg()
    bild("ladefehler")


def main():
    global W, H
    if len(sys.argv) > 1:
        W, H = (int(v) for v in sys.argv[1].lower().split("x"))
    restart_service()
    tastatur_halten()
    swaymsg("output", "HEADLESS-1", "resolution", "%dx%d" % (W, H))
    time.sleep(2.5)
    try:
        ablauf()
    finally:
        alle_zu()
        ctl("befehl", "sperre.entsperren")
        ctl("layout", "halves", "--output", "HEADLESS-1")
        restart_service()


if __name__ == "__main__":
    main()
