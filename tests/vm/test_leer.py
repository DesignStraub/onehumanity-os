#!/usr/bin/env python3
"""Plus in freien Feldern: Die System-Ebene zeichnet in jedes freie Feld – ohne Kachel in jedes Feld des Layouts –
einen feinen Rand und ein Plus. Darüber hebt sich das Feld wie eine Kachel (eigener Hand-Zeiger), ein Klick öffnet
die Suche über dem Feld, und was sie öffnet, kommt genau dorthin. Klicks auf die Kachel daneben gehen durch.
Kein eigener Prozess. Als root in der VM (Profil dev)."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, TEST, check, ctl, finish, info, reports, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, suche_window, tasten, tiles, wait_painted, wait_until, wayland_display,
                 window_of_tile)

sys.path.insert(0, "/usr/local/lib/onehumanity-os/aktuell")
from onehumanity_os import ebene as E  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
VOLL = (12, 12, 1256, 724)                # Abstand 12, Leiste 52
LINKS = (12, 12, 622, 724)
RECHTS = (646, 12, 622, 724)
HELL = "#f5f5f7"


def zeiger(art, x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), art, str(x), str(y), str(W), str(H)], check_rc=True)


def zeiger_halten(x, y, ms):
    """Zeiger hinbewegen und das Gerät ms lang behalten (läuft nebenher). Ohne Zeigegerät gilt der Zeiger als weg:
    Sway meldet "leave", der Hover endet, und es wird kein Zeiger gezeichnet."""
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "bewegen", str(x), str(y), str(W), str(H), str(ms)])


def sperre_laeuft():
    """Läuft eine Sperr-Seite? Ungesperrt nie (PLAN.md 3ze: sie startet erst beim Sperren)."""
    _rc, out, _ = sh(["pgrep", "-u", "one", "-f", "/sperre#token="])
    return bool(out.split())


def bild(mit_zeiger=False):
    tmp = RT + "/plus.ppm"
    sh(["grim"] + (["-c"] if mit_zeiger else []) + ["-t", "ppm", "-o", "HEADLESS-1", tmp], user="one",
       env={"WAYLAND_DISPLAY": wayland_display()}, check_rc=True)
    with open(tmp, "rb") as f:
        data = f.read()
    os.unlink(tmp)
    _magic, dims, _maxval, raw = data.split(b"\n", 3)
    w = int(dims.split()[0])
    return lambda x, y: tuple(raw[(y * w + x) * 3:(y * w + x) * 3 + 3])


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def abstand(a, b):
    return max(abs(p - q) for p, q in zip(a, b))


def zaehlen(f, test, x0, y0, x1, y1, schritt=4):
    return sum(1 for y in range(y0, y1, schritt) for x in range(x0, x1, schritt) if test(f(x, y), x, y))


def mitte(r):
    return r[0] + r[2] // 2, r[1] + r[3] // 2


def plus_pixel(f, r, bg):
    mx, my = mitte(r)
    return zaehlen(f, lambda p, x, y: abstand(p, bg) > 8, mx - 40, my - 40, mx + 40, my + 40, 2)


def rand_da(f, r, bg):
    x, y, w, h = r
    mx, my = mitte(r)
    punkte = [(x, my), (mx, y), (x + w - 1, my), (mx, y + h - 1)]
    return all(abstand(f(*p), bg) > 8 for p in punkte), [f(*p) for p in punkte]


def hand_anteil(f, x, y):
    """Anteil der Pixel des Hand-Zeigers (HAND, Hotspot bei x, y), die im Bild schwarz bzw. weiß sind."""
    hx, hy = E.ZEIGER_PUNKT["hand"]
    gut = alle = 0
    for j, zeile in enumerate(E.HAND):
        for i, c in enumerate(zeile):
            if c in "#.":
                p = f(x - hx + i, y - hy + j)
                alle += 1
                gut += (c == "#" and max(p) < 70) or (c == "." and min(p) > 190)
    return gut / float(alle)


def offen():
    return state().get("suche_offen")


def suche_ueber(r):
    s = suche_window()
    return s if s and s["rect"] == r and s["focused"] else None


def kachel(url_ende):
    t = [t for t in tiles().values() if t["url"].endswith(url_ende)]
    return t[0] if t else None


def rect_von(tid):
    return (window_of_tile(tid) or {}).get("rect")


def aus_der_suche(adresse):
    time.sleep(0.6)
    tasten(adresse)
    time.sleep(0.6)
    tasten("-k", "Return")


def pruefen():
    bg = rgb(state()["darstellung"]["bg"])
    info("Hintergrund %s" % (bg,))
    # Ungesperrt startet keine Sperr-Seite (3ze); bis 20.12. blitzte sie beim Start kurz auf
    check("ungesperrt keine Sperr-Seite", not sperre_laeuft())
    time.sleep(0.5)
    ctl("befehl", "layout.setzen", "full")
    zeiger("bewegen", 4, 4)                                   # im Abstand neben dem Feld: kein Hover

    # --- Leerer Bildschirm (Voll): ein Plus, feiner Rand, sonst durchsichtig -------------------
    check("Leerer Bildschirm: Plus in der Mitte", wait_until(lambda: plus_pixel(bild(), VOLL, bg) > 50, 10))
    ruhig = bild()
    ok, px = rand_da(ruhig, VOLL, bg)
    check("  feiner Rand an den Kanten des Feldes", ok, (px, bg))
    innen = zaehlen(ruhig, lambda p, x, y: abstand(p, bg) > 2, 60, 60, 1200, 300, 16)
    check("  sonst durchsichtig", innen == 0, innen)
    check("  kein eigener Prozess (keine Seite /leer)", sh(["pgrep", "-f", "/leer#token="])[0] != 0)
    screenshot("leer-1-plus")

    # --- Darüberfahren: das Feld hebt sich, das Plus wird kräftiger, Hand als Zeiger -------------
    mx, my = mitte(VOLL)
    halter = zeiger_halten(mx, my + 150, 5000)
    time.sleep(0.8)
    hover = bild()
    flaeche = zaehlen(hover, lambda p, x, y: abstand(p, ruhig(x, y)) >= 3, 60, 60, 1200, 300, 16)
    check("Darüberfahren hebt das ganze Feld", flaeche > 1000, flaeche)
    check("  Plus kräftiger", abstand(hover(mx, my), bg) > abstand(ruhig(mx, my), bg) + 40,
          (ruhig(mx, my), hover(mx, my), bg))
    anteil = hand_anteil(bild(mit_zeiger=True), mx, my + 150)
    check("  Zeiger ist die Hand der Ebene", anteil > 0.9, round(anteil, 2))
    screenshot("leer-2-hover")
    halter.wait()
    time.sleep(0.5)
    zurueck = zaehlen(bild(), lambda p, x, y: abstand(p, ruhig(x, y)) >= 3, 60, 60, 1200, 300, 16)
    check("  Zeiger weg: das Feld ist wieder ruhig", zurueck == 0, zurueck)

    # --- Klick: Suche über dem Feld, Adresse + Enter: Kachel in diesem Feld ----------------------
    zeiger("klick", mx, my)
    check("Klick auf das Plus öffnet die Suche", wait_until(offen, 5))
    check("  über dem Feld, mit Fokus", wait_until(lambda: suche_ueber(VOLL), 5), suche_window())
    time.sleep(0.8)
    screenshot("leer-3-suche")
    aus_der_suche(TEST + "/klick.html")
    a = wait_until(lambda: kachel("/klick.html"), 10)
    check("Adresse + Enter öffnet die Kachel", a, tiles())
    if not a:
        return
    check("  genau im Feld", wait_until(lambda: rect_von(a["id"]) == VOLL, 10), rect_von(a["id"]))
    check("  Suche zu", wait_until(lambda: not offen(), 5))
    wait_painted()

    # --- Hälften mit einer Kachel: Plus im freien Feld rechts, Klicks links gehen durch ----------
    ctl("befehl", "layout.setzen", "halves")
    check("Hälften: Kachel links", wait_until(lambda: rect_von(a["id"]) == LINKS, 10), rect_von(a["id"]))
    zeiger("bewegen", 640, 4)
    check("  Plus im freien Feld rechts", wait_until(lambda: plus_pixel(bild(), RECHTS, bg) > 50, 10))
    ok, px = rand_da(bild(), RECHTS, bg)
    check("  mit feinem Rand", ok, (px, bg))
    wait_painted()
    time.sleep(1.0)
    screenshot("leer-4-frei")
    vorher = len(reports())
    zeiger("klick", LINKS[0] + LINKS[2] // 2, LINKS[1] + LINKS[3] // 8)    # Knopf der Seite
    time.sleep(1.0)
    klicks = [x["click"] for x in reports()[vorher:] if "click" in x]
    check("Klick auf die Kachel neben dem Plus kommt in der Seite an", any(k.startswith("b ") for k in klicks), klicks)
    check("  öffnet keine Suche", not offen())

    rx, ry = mitte(RECHTS)
    zeiger("klick", rx, ry)
    check("Klick auf das Plus rechts: Suche über dem rechten Feld", wait_until(lambda: suche_ueber(RECHTS), 5),
          suche_window())
    aus_der_suche(TEST + "/B.html")
    b = wait_until(lambda: kachel("/B.html"), 10)
    check("  neue Kachel rechts, die linke bleibt",
          b and wait_until(lambda: rect_von(b["id"]) == RECHTS and rect_von(a["id"]) == LINKS, 10),
          (b and rect_von(b["id"]), rect_von(a["id"])))
    wait_painted()
    time.sleep(0.8)
    screenshot("leer-5-gefuellt")
    zeiger("bewegen", 640, 4)

    # --- Kacheln zu: die Plus kommen wieder ---------------------------------------------------
    if b:
        ctl("close", b["id"])
        check("Kachel rechts zu: Plus wieder da", wait_until(lambda: plus_pixel(bild(), RECHTS, bg) > 50, 10))
    ctl("close", a["id"])
    # Seit 21.12. (PLAN.md 3zj, „höchstens ein Plus“): Hälften ohne Fenster wären zwei Plus, die Ansicht wird Voll
    check("Alle zu: Voll, ein Plus in der Mitte", wait_until(
        lambda: state()["outputs"][0]["layout"] == "full" and plus_pixel(bild(), VOLL, bg) > 50, 10),
        state()["outputs"][0]["layout"])
    f = bild()
    check("  keins mehr in den Hälften", plus_pixel(f, LINKS, bg) == 0 and plus_pixel(f, RECHTS, bg) == 0,
          (plus_pixel(f, LINKS, bg), plus_pixel(f, RECHTS, bg)))

    # --- Heller Hintergrund: dunkles Plus -------------------------------------------------------
    ctl("befehl", "darstellung.setzen", "hintergrund=" + HELL)
    hb = rgb(HELL)
    lx, ly = mitte(VOLL)

    def dunkel():
        f = bild()
        if abstand(f(5, 5), hb) > 2:                          # Hintergrund noch nicht hell
            return 0
        return zaehlen(f, lambda p, x, y: abstand(p, hb) > 8 and max(p) < max(hb), lx - 40, ly - 40, lx + 40,
                       ly + 40, 2)
    check("Heller Hintergrund: Plus dunkel", wait_until(lambda: dunkel() > 50, 10))
    time.sleep(1.5)                                           # die Leiste übernimmt die Farbe etwas später
    screenshot("leer-6-hell")


def main():
    print("Plus in freien Feldern")
    start_probe_server()
    restart_service()                                         # ohne letzte Kacheln: leerer Bildschirm
    alt = state()
    bg_alt = alt["darstellung"]["bg"]
    layout_alt = alt["outputs"][0]["layout"]
    try:
        pruefen()
    finally:
        ctl("befehl", "darstellung.setzen", "hintergrund=" + bg_alt)
        for tid in list(tiles()):
            ctl("close", tid)
        ctl("befehl", "layout.setzen", layout_alt)
    finish()


if __name__ == "__main__":
    main()
