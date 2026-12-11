#!/usr/bin/env python3
"""Rechner in kleinen Feldern (11.12., PLAN.md 3u). Als root in der Test-VM (Profil dev).

Befund vom 11.12.: Im Neuntel (410 × 233) war der Rechner höher als sein Feld; oben fehlte die Anzeige, unten die
Reihe „0 , =“. Geprüft im Bild (grim) im Neuntel, im Viertel und allein auf der Fläche: Die fünf orangen Tasten
(÷ × − + =) liegen ganz im Feld, und darüber steht die Anzeige („0“, weiß) mit Abstand zur Oberkante.
Nicht geprüft: Bedienung (rechnen prüft test_g2), andere Größen der Anzeige (Einstellungen › Größe).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (_pixels, check, ctl, finish, info, restart_service, screenshot, state, tiles,  # noqa: E402
                 wait_painted, wait_until)

ORANGE = (0xff, 0x9f, 0x0a)          # Tasten ÷ × − + = (rechner.css, --o)


def rechner():
    for tid, t in tiles().items():
        if t.get("art") == "rechner":
            return tid, t
    return None, None


def nah(p, q, d=40):
    return all(abs(a - b) <= d for a, b in zip(p, q))


def vermessen(rect):
    """Im Feld rect (x, y, w, h): Zeilen mit orangen Pixeln zu Flecken zusammengefasst (je Reihe der Tasten einer,
    oben und unten) und die oberste Zeile mit weißen Pixeln über dem ersten Fleck (die Anzeige)."""
    w, _h, px = _pixels()
    x0, y0, rw, rh = rect

    def farbe(x, y):
        i = (y * w + x) * 3
        return tuple(px[i:i + 3])
    zeilen = [y for y in range(y0 + 2, y0 + rh - 2)
              if any(nah(farbe(x, y), ORANGE) for x in range(x0 + 2, x0 + rw - 2, 2))]
    flecken = []
    for y in zeilen:
        if flecken and y - flecken[-1][1] <= 2:
            flecken[-1][1] = y
        else:
            flecken.append([y, y])
    flecken = [(a, b) for a, b in flecken if b - a >= 8]
    oben = flecken[0][0] if flecken else y0 + rh
    weiss = [y for y in range(y0, oben) if any(min(farbe(x, y)) >= 235 for x in range(x0 + 2, x0 + rw - 2))]
    return {"flecken": flecken, "weiss_oben": min(weiss) if weiss else None}


def pruefen(name, layout, bild):
    ctl("befehl", "layout.setzen", "name=" + layout)
    ok = wait_until(lambda: state()["outputs"][0]["layout"] == layout and rechner()[1] is not None, 5)
    time.sleep(1.5)                              # cog bekommt die neue Größe, die Seite ordnet sich neu
    wait_painted(timeout=5)
    _tid, t = rechner()
    r = t["rect"] if t else {}
    rect = (r.get("x", 0), r.get("y", 0), r.get("w", 0), r.get("h", 0))
    screenshot(bild)
    m = vermessen(rect) if t and ok else {"flecken": [], "weiss_oben": None}
    info("%s: Feld %s, orange Reihen %s, Anzeige ab y=%s" % (name, rect, m["flecken"], m["weiss_oben"]))
    f = m["flecken"]
    check("%s (%d × %d): alle fünf Reihen der Tasten ganz im Feld" % (name, rect[2], rect[3]),
          len(f) == 5 and f[0][0] > rect[1] + 2 and f[-1][1] < rect[1] + rect[3] - 3, f)
    check("  darüber die Anzeige, nicht an der Oberkante abgeschnitten",
          m["weiss_oben"] is not None and m["weiss_oben"] >= rect[1] + 4, (m["weiss_oben"], rect[1]))


def main():
    print("Rechner in kleinen Feldern: Neuntel, Viertel, ganze Fläche (11.12., PLAN.md 3u)")
    restart_service()
    try:
        rc, _r = ctl("befehl", "app.oeffnen", "name=rechner")
        check("Rechner geöffnet", rc == 0 and wait_until(lambda: rechner()[0] is not None, 10), tiles())
        check("  gemalt", wait_painted(timeout=10))
        pruefen("Neuntel", "ninths", "rechner-klein-1-neuntel")
        pruefen("Viertel", "quarters", "rechner-klein-2-viertel")
        pruefen("Ganze Fläche", "full", "rechner-klein-3-voll")
    finally:
        restart_service()
    info("Screenshots: artifacts/rechner-klein-*.png")
    return finish()


if __name__ == "__main__":
    sys.exit(main())
