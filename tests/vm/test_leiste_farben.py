#!/usr/bin/env python3
"""Farben der Apps in der Leiste (7.12., PLAN 3l, Wunsch des Nutzers). Als root in der VM (Profil dev).

Jede Kachel einer mitgelieferten App trägt im Zustand ihre Farbe (`app_farbe`, apps.farbe_der_kachel). Die Leiste
zeigt sie im Symbol der aktiven Aufteilung (jedes Feld in der Farbe der App darin, sichtbarer Desktop) und als Punkte
unter den Desktop-Nummern (ein Punkt je Fenster; Fenster ohne App grau). Geprüft mit System-Apps; Web-Apps bräuchten
echte Hosts, ihre Zuordnung über die Adresse prüfen die Unit-Tests (tests/unit/test_apps.py):
- Zustand: Notizen mit Farbe, eine Webseite ohne.
- Hälften mit Notizen links und einer Webseite rechts: im Symbol ein gelbes Feld, rechts daneben ein weißes.
- Dritte Kachel (Dateien) auf einem zweiten Desktop: unter der 1 ein gelber und ein grauer Punkt, unter der 2 ein
  blauer. Solange Desktop 2 (einzeln) zu sehen ist, hat das Symbol der Hälften keine Farben; auf Desktop 1 wieder.
- Helle Leiste: die dunklere Variante der Farbe (dieselbe Farbe, mit Schwarz gemischt).
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, info, restart_service, screenshot,  # noqa: E402
                 start_probe_server, state, wait_painted, wait_until)

W, H = 1280, 800
DOCK_Y = H - 10 - 19                       # Mitte der Form "schwebend"
SYMBOLE = range(DOCK_Y - 5, DOCK_Y + 6)    # Symbole der Aufteilungen: 12 px hoch, mittig
PUNKTE = range(DOCK_Y + 13, DOCK_Y + 17)   # Punkte: 4 px hoch, 5 px unter dem 24 px hohen Desktop-Knopf
WEISS = (0xff, 0xff, 0xff)                 # Feld mit einer Webseite (Akzent der Leiste, Standard Weiß)
GRAU = (0x5b, 0x5b, 0x5e)                  # Punkt eines Fensters ohne App: --dim #98989d zu 60 % auf Schwarz


def rgb(farbe):
    return tuple(int(farbe[i:i + 2], 16) for i in (1, 3, 5))


def nah(a, b, d=8):
    return max(abs(x - y) for x, y in zip(a, b)) <= d


def flecken(farbe, zeilen):
    """Stellen der Farbe in diesen Zeilen des Bildschirms: zusammenhängende Bereiche [(x0, x1)] von links nach rechts."""
    w, _h, raw = _pixels()
    xs = set()
    for y in zeilen:
        for x in range(W):
            i = (y * w + x) * 3
            if nah((raw[i], raw[i + 1], raw[i + 2]), farbe):
                xs.add(x)
    out = []
    for x in sorted(xs):
        if out and x - out[-1][1] <= 2:
            out[-1][1] = x
        else:
            out.append([x, x])
    return [tuple(f) for f in out]


def mitte(fleck):
    return (fleck[0] + fleck[1]) / 2.0


def ausgabe():
    return (state().get("outputs") or [{}])[0]


def kachel(tid):
    return next((t for t in ausgabe().get("tiles", []) if t["id"] == tid), None)


def leiste_hell(an):
    if an:
        rc, r = ctl("befehl", "leiste.setzen", "farbe=#ffffff")
        check("Leiste weiß", rc == 0 and wait_until(lambda: (state().get("leiste") or {}).get("farbe") == "#ffffff",
                                                       5), r)
    else:
        ctl("befehl", "leiste.zuruecksetzen")
    time.sleep(1.0)


def main():
    print("Farben der Apps in der Leiste")
    start_probe_server()
    restart_service()
    ctl("layout", "halves")
    rc, r = ctl("befehl", "app.oeffnen", "notizen")
    notizen = r.get("ergebnis", r).get("id") if rc == 0 and isinstance(r, dict) else None
    rc2, r2 = ctl("open", TEST + "/A.html")
    seite_a = r2.get("id") if rc2 == 0 else None
    check("Notizen und eine Webseite offen", bool(notizen and seite_a), (r, r2))
    if not (notizen and seite_a):
        finish()
        return
    check("Hälften: Notizen links, Webseite rechts",
          wait_until(lambda: (kachel(notizen) or {}).get("slot") == 0 and (kachel(seite_a) or {}).get("slot") == 1,
                     10), ausgabe().get("tiles"))
    wait_painted()
    time.sleep(1.5)

    f = (kachel(notizen) or {}).get("app_farbe") or {}
    check("Zustand: Notizen mit Farbe", f.get("name") == "notizen" and f.get("farbe") == "#ffb800", f)
    check("Zustand: Webseite ohne Farbe", "app_farbe" not in (kachel(seite_a) or {}), kachel(seite_a))
    gelb, gelb_hell = rgb(f.get("dunkel", "#ffb800")), rgb(f.get("hell", "#a67800"))
    info("Notizen auf der Leiste: dunkel %s, hell %s" % (f.get("dunkel"), f.get("hell")))

    g = flecken(gelb, SYMBOLE)
    check("Symbol der Hälften: ein gelbes Feld", len(g) == 1 and 4 <= g[0][1] - g[0][0] <= 9, g)
    if g:
        w = [x for x in flecken(WEISS, SYMBOLE) if 0 < x[0] - g[0][1] <= 4]
        check("  rechts daneben ein weißes (die Webseite)", len(w) == 1 and 4 <= w[0][1] - w[0][0] <= 9,
              (g, flecken(WEISS, SYMBOLE)[:6]))
    check("ein Desktop: keine Punkte", not flecken(gelb, PUNKTE), flecken(gelb, PUNKTE))
    screenshot("leiste-farben-1-haelften")

    # Dritte Kachel: Dateien auf einem eigenen Desktop (Rest einzeln), Desktop 2 sichtbar
    rc, r = ctl("befehl", "app.oeffnen", "dateien")
    dateien = r.get("ergebnis", r).get("id") if rc == 0 and isinstance(r, dict) else None
    check("Dateien auf Desktop 2, zu sehen",
          wait_until(lambda: len(ausgabe().get("seiten", [])) == 2 and ausgabe().get("seite") == 1
                     and (kachel(dateien) or {}).get("seite") == 1, 10), (r, ausgabe().get("seiten")))
    blau = rgb(((kachel(dateien) or {}).get("app_farbe") or {}).get("dunkel", "#168aff"))
    time.sleep(2.0)
    gp, grau, bp = flecken(gelb, PUNKTE), flecken(GRAU, PUNKTE), flecken(blau, PUNKTE)
    # Punkte 4 px breit, 2 px Abstand: Mitten 6 px auseinander (die Ränder sind geglättet, getroffen wird nur der Kern)
    check("unter der 1: ein gelber Punkt, rechts daneben ein grauer",
          len(gp) == 1 and len(grau) == 1 and 5 <= mitte(grau[0]) - mitte(gp[0]) <= 7 and gp[0][1] - gp[0][0] <= 4,
          (gp, grau))
    check("unter der 2: ein blauer Punkt, einen Desktop weiter (27 px)",
          len(bp) == 1 and len(gp) == 1 and 25 <= bp[0][0] - gp[0][0] <= 35, (gp, bp))
    check("Desktop 2 (einzeln) zu sehen: das Symbol der Hälften ohne Farben",
          not flecken(gelb, SYMBOLE) and not flecken(blau, SYMBOLE), (flecken(gelb, SYMBOLE), flecken(blau, SYMBOLE)))
    screenshot("leiste-farben-2-desktops")

    rc, r = ctl("befehl", "seite.zeigen", "nummer=1")
    check("Desktop 1 zeigen", rc == 0 and wait_until(lambda: ausgabe().get("seite") == 0, 5), r)
    check("  das Symbol hat das gelbe Feld wieder", wait_until(lambda: len(flecken(gelb, SYMBOLE)) == 1, 5),
          flecken(gelb, SYMBOLE))
    check("  die Punkte bleiben", len(flecken(gelb, PUNKTE)) == 1 and len(flecken(blau, PUNKTE)) == 1,
          (flecken(gelb, PUNKTE), flecken(blau, PUNKTE)))

    leiste_hell(True)
    try:
        check("helle Leiste: Feld und Punkt in der dunkleren Farbe",
              wait_until(lambda: len(flecken(gelb_hell, SYMBOLE)) == 1 and len(flecken(gelb_hell, PUNKTE)) == 1, 5)
              and not flecken(gelb, SYMBOLE), (flecken(gelb_hell, SYMBOLE), flecken(gelb_hell, PUNKTE)))
        screenshot("leiste-farben-3-hell")
    finally:
        leiste_hell(False)
    finish()


if __name__ == "__main__":
    main()
