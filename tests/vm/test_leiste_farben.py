#!/usr/bin/env python3
"""Farben der Apps in der Leiste (7.12., PLAN 3l, Wunsch des Nutzers). Als root in der VM (Profil dev).

Jede Kachel einer mitgelieferten App trägt im Zustand ihre Farbe (`app_farbe`, apps.farbe_der_kachel). Die Leiste
zeigt sie in den Symbolen der Aufteilungen und als Punkte unter den Desktop-Nummern (ein Punkt je Fenster; Fenster ohne
App grau). Seit 7.12. spät zeigt jedes Symbol schon vor dem Klick, welche App in welches Feld käme (Vorschau,
state outputs[].vorschau aus layout.felder_vorschau); die aktive Aufteilung trägt einen Ring in der Akzentfarbe, beim
Zeigen auf eine andere werden ihre Felder kräftig und sie bekommt einen feinen Ring. Geprüft mit System-Apps; Web-Apps
bräuchten echte Hosts, ihre Zuordnung über die Adresse prüfen die Unit-Tests (tests/unit/test_apps.py):
- Zustand: Notizen mit Farbe, eine Webseite ohne; die Vorschau je Aufteilung.
- Hälften mit Notizen links und einer Webseite rechts. Im Symbol der Hälften (aktiv, Ring) ein gelbes Feld, rechts
  daneben ein weißes. In den anderen die Vorschau: Drittel und Spalten links gelb, daneben grau (Webseite), Spalten
  rechts blass (frei); Viertel oben links gelb, oben rechts grau, unten blass.
- Zeigen auf die Viertel: ihr gelbes Feld wird kräftig (volle Farbe), feiner Ring um den Knopf.
- Dritte Kachel (Dateien) auf einem zweiten Desktop: unter der 1 ein gelber und ein grauer Punkt, unter der 2 ein
  blauer. Das Symbol der Hälften zeigt weiter Desktop 1 (gelb, weiß); Spalten und Viertel zeigen Dateien im dritten
  Feld (blau), Vollbild Dateien (Fokus).
- Helle Leiste: die dunklere Variante der Farbe (dieselbe Farbe, mit Schwarz gemischt).

Pixel: Die Felder werden in ihrer Mitte gemessen. Der Knopf der aktiven Aufteilung ist der Anker (sein Ring ist das
erste Weiß in Höhe der Leiste); die Knöpfe sind 42 px breit mit 2 px Abstand (shell.css .layouts).
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, info, restart_service, screenshot,  # noqa: E402
                 start_probe_server, state, wait_painted, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
DOCK_Y = H - 10 - 19                       # Mitte der Form "schwebend"
SYMBOLE = range(DOCK_Y - 6, DOCK_Y + 7)    # Symbole der Aufteilungen: 14 px hoch, mittig
PUNKTE = range(DOCK_Y + 13, DOCK_Y + 17)   # Punkte: 4 px hoch, 5 px unter dem 24 px hohen Desktop-Knopf
GRAU = (0x5b, 0x5b, 0x5e)                  # Punkt eines Fensters ohne App: --dim #98989d zu 60 % auf Schwarz
KNOPF, LUECKE, IKON_B, IKON_H = 42, 2, 24, 14

# Dunkle Leiste (Standard, #000): Grund der Knöpfe und Deckkraft der Felder (shell.css)
FLAECHE = 0.08 * 255                       # .layouts: --flaeche, Weiß zu 8 %
AKTIV = FLAECHE + 0.18 * (255 - FLAECHE)   # gedrückter Knopf: --aktiv, Weiß zu 18 % darüber
DIM = (0x98, 0x98, 0x9d)


def rgb(farbe):
    return tuple(int(farbe[i:i + 2], 16) for i in (1, 3, 5))


def nah(a, b, d=8):
    return max(abs(x - y) for x, y in zip(a, b)) <= d


def mischen(farbe, deckkraft, grund):
    return tuple(round(grund + deckkraft * (c - grund)) for c in farbe)


def flecken(farbe, zeilen, d=8, raw=None):
    """Stellen der Farbe in diesen Zeilen des Bildschirms: zusammenhängende Bereiche [(x0, x1)] von links nach rechts."""
    if raw is None:
        _w, _h, raw = _pixels()
    xs = set()
    for y in zeilen:
        for x in range(W):
            i = (y * W + x) * 3
            if nah((raw[i], raw[i + 1], raw[i + 2]), farbe, d):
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


def zeiger_halten(x, y, ms):
    """Zeiger hinbewegen und das Gerät ms lang behalten (läuft nebenher), wie in test_tipps."""
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "bewegen", str(x), str(y), str(W), str(H), str(ms)])


def knoepfe():
    """Linke Kante je Knopf der Standard-Aufteilungen {name: x}. Anker: der gedrückte Knopf. Sein Ring (2 px in der
    Akzentfarbe, Standard Weiß) ist in Höhe der Leiste das erste Weiß, hinter dem der Grund des gedrückten Knopfs folgt
    (der gedrückte Desktop davor ist ganz weiß)."""
    s = state()
    o = ausgabe()
    namen = list(s.get("layouts") or [])
    _w, _h, raw = _pixels()

    def p(x):
        i = (DOCK_Y * W + x) * 3
        return raw[i:i + 3]

    def ring(x):
        return min(p(x)) >= 200 and any(all(abs(c - AKTIV) <= 15 for c in p(x + d)) for d in (2, 3, 4))
    links = next((x for x in range(0, W - 5) if ring(x)), None)
    if links is None or o.get("layout") not in namen:
        return {}, raw
    k = namen.index(o["layout"])
    return {n: links + (i - k) * (KNOPF + LUECKE) for i, n in enumerate(namen)
            if n in s.get("layouts_standard", [])}, raw


def felder_gemessen(name, links, raw):
    """Farbe in der Mitte jedes Feldes des Symbols (Mittel aus 2×2 Pixeln)."""
    felder = state()["layout_felder"][name]
    ix, iy = links + (KNOPF - IKON_B) / 2.0, DOCK_Y - IKON_H / 2.0      # Symbol mittig im Knopf
    out = []
    for f in felder:
        cx, cy = ix + (f[0] + f[2]) / 2.0 * IKON_B, iy + (f[1] + f[3]) / 2.0 * IKON_H
        x0, y0 = int(cx - 0.5), int(cy - 0.5)
        px = [raw[((y0 + dy) * W + x0 + dx) * 3:((y0 + dy) * W + x0 + dx) * 3 + 3] for dy in (0, 1) for dx in (0, 1)]
        out.append(tuple(round(sum(p[c] for p in px) / 4.0) for c in range(3)))
    return out


def erwartet(name, gedrueckt, farben):
    """Erwartete Farbe je Feld nach state.vorschau (bzw. dem sichtbaren Desktop): App -> ihre Farbe, Kachel ohne App ->
    grau (gedrückt: Akzent Weiß), frei -> blass."""
    out = []
    for f in farben:
        if f == "frei":
            out.append(mischen((255, 255, 255), 0.3, AKTIV) if gedrueckt else mischen(DIM, 0.2, FLAECHE))
        elif f is None:
            out.append((255, 255, 255) if gedrueckt else mischen(DIM, 0.55, FLAECHE))
        else:
            out.append(rgb(f) if gedrueckt else mischen(rgb(f), 0.85, FLAECHE))
    return out


def soll(name):
    """Farben je Feld, wie die Leiste sie zeigen soll: die aktive Aufteilung den sichtbaren Desktop (wenn er sie hat),
    sonst die Vorschau aus dem Zustand."""
    o = ausgabe()
    farbe = {t["id"]: (t.get("app_farbe") or {}).get("dunkel") for t in o.get("tiles", [])}
    s = (o.get("seiten") or [{}])[o.get("seite", 0)] if o.get("seiten") else {}
    if name == o.get("layout") and s.get("layout") == name:
        n = len(state()["layout_felder"][name])
        out = ["frei"] * n
        for t in o["tiles"]:
            if t.get("seite") == o.get("seite") and t.get("slot", n) < n:
                out[t["slot"]] = farbe.get(t["id"])
        return out
    return [farbe.get(i) if i else "frei" for i in (o.get("vorschau") or {}).get(name, [])]


def symbole_pruefen(titel, d=14):
    pos, raw = knoepfe()
    o = ausgabe()
    if not pos:
        check(titel + ": Knöpfe der Aufteilungen gefunden", False, o.get("layout"))
        return
    falsch = []
    for name, links in sorted(pos.items(), key=lambda p: p[1]):
        ist = felder_gemessen(name, links, raw)
        sl = erwartet(name, name == o.get("layout"), soll(name))
        if len(ist) != len(sl) or not all(nah(a, b, d) for a, b in zip(ist, sl)):
            falsch.append((name, soll(name), ist, sl))
    check(titel, not falsch, falsch or None)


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
    ctl("befehl", "leiste.zuruecksetzen")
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
    v = ausgabe().get("vorschau") or {}
    check("Zustand: Vorschau je Aufteilung (Viertel: Notizen, Webseite, zwei frei; Spalten: dazu eins frei)",
          v.get("quarters") == [notizen, seite_a, None, None] and v.get("columns") == [notizen, seite_a, None]
          and v.get("halves") == [notizen, seite_a] and v.get("thirds") == [notizen, seite_a], v)
    gelb, gelb_hell = rgb(f.get("dunkel", "#ffb800")), rgb(f.get("hell", "#a67800"))
    info("Notizen auf der Leiste: dunkel %s, hell %s" % (f.get("dunkel"), f.get("hell")))

    g = flecken(gelb, SYMBOLE)
    check("volles Gelb nur im Symbol der aktiven Hälften (die Vorschau ist etwas blasser)",
          len(g) == 1 and 8 <= g[0][1] - g[0][0] <= 12, g)
    symbole_pruefen("alle Symbole: Felder in der Farbe ihrer App (aktiv: Desktop 1, sonst Vorschau), frei blass")
    pos, raw = knoepfe()
    hl = pos.get("halves")
    if hl is not None:
        ring = [raw[(DOCK_Y * W + hl + dx) * 3:(DOCK_Y * W + hl + dx) * 3 + 3] for dx in (0, 1, 3)]
        check("Ring um die aktive Aufteilung (2 px Akzent, innen der Grund des Knopfs)",
              min(ring[0]) >= 200 and min(ring[1]) >= 200 and max(ring[2]) <= AKTIV + 12, [tuple(p) for p in ring])
    check("ein Desktop: keine Punkte", not flecken(gelb, PUNKTE), flecken(gelb, PUNKTE))
    screenshot("leiste-farben-1-haelften")

    # Zeigen auf die Viertel: Felder kräftig, feiner Ring
    vl = pos.get("quarters")
    if vl is not None:
        z = zeiger_halten(vl + KNOPF // 2, DOCK_Y + 8, 2500)
        time.sleep(1.2)
        g2 = flecken(gelb, SYMBOLE)
        _w, _h, raw = _pixels()
        rand = [tuple(raw[(DOCK_Y * W + x) * 3:(DOCK_Y * W + x) * 3 + 3]) for x in (vl - 1, vl, vl + 1)]
        check("Zeigen auf die Viertel: ihr gelbes Feld in voller Farbe (zweites volles Gelb)",
              len(g2) == 2 and g2[1][0] > g2[0][1], g2)
        # Ring Weiß zu 30 % über dem Grund beim Zeigen (Weiß zu 10 %): etwa 107
        check("  und ein feiner Ring um den Knopf", any(85 <= min(p) and max(p) <= 135 for p in rand), rand)
        screenshot("leiste-farben-2-zeigen")
        z.wait()
        time.sleep(0.8)
        check("  Zeiger weg: wieder blass", len(flecken(gelb, SYMBOLE)) == 1, flecken(gelb, SYMBOLE))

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
    # Desktop-Knöpfe 30 px breit, 3 px Abstand: Mitte der 2 33 px rechts der Mitte der 1
    check("unter der 2: ein blauer Punkt, einen Desktop weiter (33 px)",
          len(bp) == 1 and len(gp) == 1 and len(grau) == 1
          and 30 <= mitte(bp[0]) - (mitte(gp[0]) + mitte(grau[0])) / 2.0 <= 36, (gp, grau, bp))
    v = ausgabe().get("vorschau") or {}
    check("Zustand: Vorschau mit Dateien (Spalten drittes Feld, Vollbild nach dem Fokus)",
          v.get("columns") == [notizen, seite_a, dateien] and v.get("full") == [dateien]
          and v.get("halves") == [notizen, seite_a], v)
    check("Desktop 2 (einzeln) zu sehen: volles Gelb nur in den Hälften (sie zeigen Desktop 1), kein volles Blau",
          len(flecken(gelb, SYMBOLE)) == 1 and not flecken(blau, SYMBOLE),
          (flecken(gelb, SYMBOLE), flecken(blau, SYMBOLE)))
    symbole_pruefen("  alle Symbole nach Zustand (Vorschau mit Dateien)")
    screenshot("leiste-farben-3-desktops")

    rc, r = ctl("befehl", "seite.zeigen", "nummer=1")
    check("Desktop 1 zeigen", rc == 0 and wait_until(lambda: ausgabe().get("seite") == 0, 5), r)
    time.sleep(1.0)
    check("  das Symbol hat das gelbe Feld", wait_until(lambda: len(flecken(gelb, SYMBOLE)) == 1, 5),
          flecken(gelb, SYMBOLE))
    symbole_pruefen("  alle Symbole nach Zustand")
    check("  die Punkte bleiben", len(flecken(gelb, PUNKTE)) == 1 and len(flecken(blau, PUNKTE)) == 1,
          (flecken(gelb, PUNKTE), flecken(blau, PUNKTE)))

    leiste_hell(True)
    try:
        check("helle Leiste: Feld und Punkt in der dunkleren Farbe",
              wait_until(lambda: len(flecken(gelb_hell, SYMBOLE)) == 1 and len(flecken(gelb_hell, PUNKTE)) == 1, 5)
              and not flecken(gelb, SYMBOLE), (flecken(gelb_hell, SYMBOLE), flecken(gelb_hell, PUNKTE)))
        screenshot("leiste-farben-4-hell")
    finally:
        leiste_hell(False)
    finish()


if __name__ == "__main__":
    main()
