#!/usr/bin/env python3
"""Farben der Apps in der Leiste (7.12., PLAN 3l, Wunsch des Nutzers; seit 8.12. abends mit Fensterliste und Menü der
Aufteilungen, PLAN 3m). Als root in der VM (Profil dev).

Jede Kachel einer mitgelieferten App trägt im Zustand ihre Farbe (`app_farbe`, apps.farbe_der_kachel). Die Leiste
zeigt sie im Symbol ihres Eintrags in der Fensterliste, in den Feldern der Aufteilungen und, wenn das Element Desktops
an ist, als Punkte unter den Desktop-Nummern (ein Punkt je Fenster; Fenster ohne App grau). Die Aufteilungen stehen
hinter einem Knopf (er zeigt die aktive); ein Klick öffnet das Menü mit allen. Jedes Symbol dort zeigt schon vor der
Wahl, welche App in welches Feld käme (Vorschau, state outputs[].vorschau aus layout.felder_vorschau); die aktive
trägt einen Ring in der Akzentfarbe, beim Zeigen auf eine andere werden ihre Felder kräftig und sie bekommt einen
feinen Ring. Geprüft mit System-Apps; Web-Apps bräuchten echte Hosts, ihre Zuordnung über die Adresse prüfen die
Unit-Tests (tests/unit/test_apps.py):
- Zustand: Notizen mit Farbe, eine Webseite ohne; die Vorschau je Aufteilung.
- Hälften mit Notizen links und einer Webseite rechts. Fensterliste: Notizen mit gelbem Symbol. Menü: die Hälften
  (aktiv, Ring) links gelb, rechts weiß; in den anderen die Vorschau: Drittel und Spalten links gelb, daneben grau
  (Webseite), Spalten rechts blass (frei); Viertel oben links gelb, oben rechts grau, unten blass. Der Knopf (Menü zu)
  zeigt die Hälften wie die aktive im Menü.
- Zeigen auf die Viertel im Menü: ihr gelbes Feld wird kräftig (volle Farbe), feiner Ring um den Knopf.
- Desktops an, dritte Kachel (Dateien) auf einem zweiten Desktop: unter der 1 ein gelber und ein grauer Punkt, unter
  der 2 ein blauer. Fensterliste: Dateien blau, Notizen gedämpft (anderer Desktop). Knopf und Menü nach Zustand.
- Helle Leiste: die dunklere Variante der Farbe (dieselbe Farbe, mit Schwarz gemischt) in Symbol, Feld und Punkt.

Pixel: Die Felder werden in ihrer Mitte gemessen. Anker ist der gedrückte Eintrag im offenen Menü: Sein Ring ist
rechts der Fensterliste das erste Weiß in Höhe der Leiste, hinter dem sein Grund folgt. Die Einträge sind 42 px breit
mit 2 px Abstand, der erste liegt an der linken Kante von #layouts (.layout-wahl: left -6 px, Rand 6 px). Der Knopf
liegt 2 px weiter (Rand von .layouts), 52 px breit, darin mittig Symbol (24), Abstand (5) und Pfeil (4 und 1,5 Rand:
`* { box-sizing }` gilt nicht für ::after), das Symbol also 8,75 px innen. Das Menü schließt ein Klick daneben (oder
es selbst nach 8 s).
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, wait_painted, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
DOCK_Y = H - 10 - 19                       # Mitte der Form "schwebend"
SYMBOL_Y = DOCK_Y - 6                      # Fensterliste: im Symbol (18 px), über seinem Zeichen
SYMBOLE = range(DOCK_Y - 6, DOCK_Y + 7)    # Symbole der Aufteilungen: 14 px hoch, mittig
PUNKTE = range(DOCK_Y + 13, DOCK_Y + 17)   # Punkte: 4 px hoch, 5 px unter dem 24 px hohen Desktop-Knopf
GRAU = (0x5b, 0x5b, 0x5e)                  # Punkt eines Fensters ohne App: --dim #98989d zu 60 % auf Schwarz
KNOPF, LUECKE, IKON_B, IKON_H = 42, 2, 24, 14
HAUPT_IKON = 2 + (52 - (IKON_B + 5 + 5.5)) / 2.0   # Symbol im Knopf der aktiven, ab der linken Kante von #layouts
DANEBEN = (8, DOCK_Y)                      # Klick hierhin (Fläche der Leiste, neben dem Dock) schließt das Menü
WEG = (640, 200)                           # Zeiger über den Kacheln: nichts in der Leiste hat Hover

# Dunkle Leiste (Standard, #000): Grund und Deckkraft (shell.css)
FLAECHE = 0.08 * 255                       # .layouts: --flaeche, Weiß zu 8 % (Grund des Knopfs, Menü zu)
AKTIV = 0.18 * 255                         # Menü (Grund: die Leiste, Schwarz): gedrückter Eintrag, --aktiv
DIM = (0x98, 0x98, 0x9d)
WEISS = (255, 255, 255)


def rgb(farbe):
    return tuple(int(farbe[i:i + 2], 16) for i in (1, 3, 5))


def nah(a, b, d=8):
    return max(abs(x - y) for x, y in zip(a, b)) <= d


def mischen(farbe, deckkraft, grund):
    return tuple(round(grund + deckkraft * (c - grund)) for c in farbe)


def laeufe(raw, farbe, zeilen, von=0, bis=W, d=8, luecke=2):
    """Zusammenhängende Bereiche [(x0, x1)] der Farbe in diesen Zeilen, von links nach rechts (nur von <= x < bis)."""
    xs = set()
    for y in zeilen:
        for x in range(max(0, von), min(W, bis)):
            i = (y * W + x) * 3
            if nah((raw[i], raw[i + 1], raw[i + 2]), farbe, d):
                xs.add(x)
    out = []
    for x in sorted(xs):
        if out and x - out[-1][1] <= luecke:
            out[-1][1] = x
        else:
            out.append([x, x])
    return [tuple(f) for f in out]


def flecken(farbe, zeilen, von=0, bis=W):
    _w, _h, raw = _pixels()
    return laeufe(raw, farbe, zeilen, von, bis)


def mitte(fleck):
    return (fleck[0] + fleck[1]) / 2.0


def ausgabe():
    return (state().get("outputs") or [{}])[0]


def kachel(tid):
    return next((t for t in ausgabe().get("tiles", []) if t["id"] == tid), None)


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), args[0], str(args[1]), str(args[2]), str(W), str(H)], check_rc=True)


def zeiger_halten(x, y, ms):
    """Zeiger hinbewegen und das Gerät ms lang behalten (läuft nebenher)."""
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "bewegen", str(x), str(y), str(W), str(H), str(ms)])


def symbole_liste(raw, farbe, bis=W):
    """Symbole der Fensterliste in dieser Farbe: Läufe von 12 bis 22 px in Zeile SYMBOL_Y (über dem Zeichen im Symbol),
    links von bis."""
    return [r for r in laeufe(raw, farbe, [SYMBOL_Y], 0, bis, d=14) if 12 <= r[1] - r[0] + 1 <= 22]


def knopf_x(raw, farben):
    """x in einem Feld mit App-Farbe im Symbol des Knopfs der Aufteilung (Menü zu): erster schmaler Lauf (bis 12 px) in
    Höhe der Leiste rechts der Fensterliste. Deren Symbole (voll oder gedämpft, .kachel.woanders: Deckkraft 55 %) teilt
    das Zeichen darin in Höhe der Leiste in schmale Stücke; sie liegen links von `rechts`."""
    rechts = 0
    for f in farben:
        for g in (f, mischen(f, 0.55, 0)):
            for r in symbole_liste(raw, g):
                rechts = max(rechts, r[1] + 3)
    schmal = sorted(r for f in farben for r in laeufe(raw, f, [DOCK_Y], rechts, W, d=14, luecke=1)
                    if r[1] - r[0] + 1 <= 12)
    return (schmal[0][0] + schmal[0][1]) // 2 if schmal else None


def passend(s, o):
    """Aufteilungen im Menü, wie shell.js renderLayouts: die Standard-Aufteilungen, eigene nur, wenn ihre Felder für
    die offenen Kacheln reichen, die aktive immer."""
    f = s.get("layout_felder") or {}
    n = max(1, len(o.get("tiles", [])))
    std = set(s.get("layouts_standard") or [])
    return [name for name in s.get("layouts") or []
            if name in std or len(f.get(name) or [0]) <= n or o.get("layout") == name]


def p(raw, x):
    i = (DOCK_Y * W + x) * 3
    return raw[i:i + 3]


def ring(raw, x):
    """Ring des gedrückten Eintrags im Menü (2 px Akzent, Standard Weiß), dahinter sein Grund."""
    return min(p(raw, x)) >= 200 and any(all(abs(c - AKTIV) <= 15 for c in p(raw, x + d)) for d in (2, 3, 4))


def menue(von, bis):
    """Offenes Menü der Aufteilungen: ({Name: linke Kante seines Eintrags}, raw). Gesucht nur zwischen von und bis
    (rechts der Fensterliste: Ihr aktiver Eintrag hat denselben Grund wie der gedrückte und weiße Schrift)."""
    s = state()
    o = (s.get("outputs") or [{}])[0]
    namen = passend(s, o)
    _w, _h, raw = _pixels()
    links = next((x for x in range(max(0, von), min(W - 5, bis)) if ring(raw, x)), None)
    if links is None or o.get("layout") not in namen:
        return {}, raw
    k = namen.index(o["layout"])
    return {n: links + (i - k) * (KNOPF + LUECKE) for i, n in enumerate(namen)}, raw


def menue_auf(farben, titel):
    """Klick auf den Knopf der Aufteilung öffnet das Menü; danach Zeiger weg. -> (Einträge, raw, x des Klicks)."""
    _w, _h, raw = _pixels()
    x = knopf_x(raw, farben)
    if x is None:
        check(titel + ": Knopf der Aufteilung gefunden (Feld in App-Farbe)", False, x)
        return {}, raw, None
    zeiger("klick", x, DOCK_Y)
    zeiger("bewegen", *WEG)
    pr = wait_until(lambda: (lambda m: m if m[0] else None)(menue(x - 30, x + 8 * (KNOPF + LUECKE))), 3)
    pos, raw = pr if pr else ({}, raw)
    check(titel + ": Menü offen, Einträge gefunden (Anker: Ring der aktiven)", bool(pos), x)
    return pos, raw, x


def menue_zu(pos):
    """Klick neben das Dock schließt das Menü (sonst schließt es nach 8 s selbst): Der Ring der aktiven ist weg."""
    xa = pos.get(ausgabe().get("layout"))
    zeiger("klick", *DANEBEN)
    zeiger("bewegen", *WEG)
    zu = wait_until(lambda: (lambda raw: not ring(raw, xa))(_pixels()[2]), 10) if xa is not None else False
    check("  Menü wieder zu", zu, xa)
    time.sleep(0.4)


def felder_gemessen(name, ikon_links, raw):
    """Farbe in der Mitte jedes Feldes des Symbols (Mittel aus 2×2 Pixeln); ikon_links: linke Kante des Symbols."""
    felder = state()["layout_felder"][name]
    iy = DOCK_Y - IKON_H / 2.0                                          # Symbol mittig in der Leiste
    out = []
    for f in felder:
        cx, cy = ikon_links + (f[0] + f[2]) / 2.0 * IKON_B, iy + (f[1] + f[3]) / 2.0 * IKON_H
        x0, y0 = int(cx - 0.5), int(cy - 0.5)
        px = [raw[((y0 + dy) * W + x0 + dx) * 3:((y0 + dy) * W + x0 + dx) * 3 + 3] for dy in (0, 1) for dx in (0, 1)]
        out.append(tuple(round(sum(q[c] for q in px) / 4.0) for c in range(3)))
    return out


def erwartet(art, farben):
    """Erwartete Farbe je Feld (farben wie soll()). art "menue": Eintrag im Menü (App etwas blasser, Kachel ohne App
    grau, frei blass), "gedrueckt": die aktive im Menü, "knopf": der Knopf bei geschlossenem Menü (App in voller
    Farbe, Kachel ohne App in der Akzentfarbe Weiß, frei blass)."""
    out = []
    for f in farben:
        if art == "menue":
            out.append(mischen(DIM, 0.2, 0) if f == "frei" else mischen(DIM, 0.55, 0) if f is None
                       else mischen(rgb(f), 0.85, 0))
        else:
            grund = AKTIV if art == "gedrueckt" else FLAECHE
            out.append(mischen(WEISS, 0.3, grund) if f == "frei" else WEISS if f is None else rgb(f))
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


def menue_pruefen(titel, pos, raw, d=14):
    o = ausgabe()
    falsch = []
    for name, links in sorted(pos.items(), key=lambda q: q[1]):
        ist = felder_gemessen(name, links + (KNOPF - IKON_B) / 2.0, raw)
        sl = erwartet("gedrueckt" if name == o.get("layout") else "menue", soll(name))
        if len(ist) != len(sl) or not all(nah(a, b, d) for a, b in zip(ist, sl)):
            falsch.append((name, soll(name), ist, sl))
    check(titel, bool(pos) and not falsch, falsch or None)


def knopf_pruefen(titel, x0, d=14):
    """Knopf der aktiven Aufteilung (Menü zu); x0: linke Kante von #layouts (= erster Eintrag im Menü)."""
    _w, _h, raw = _pixels()
    jetzt = ausgabe().get("layout")
    ist = felder_gemessen(jetzt, x0 + HAUPT_IKON, raw)
    sl = erwartet("knopf", soll(jetzt))
    check(titel, len(ist) == len(sl) and all(nah(a, b, d) for a, b in zip(ist, sl)), (jetzt, soll(jetzt), ist, sl))


def leiste_hell(an):
    if an:
        rc, r = ctl("befehl", "leiste.setzen", "farbe=#ffffff")
        check("Leiste weiß", rc == 0 and wait_until(lambda: (state().get("leiste") or {}).get("farbe") == "#ffffff",
                                                       5), r)
    else:
        ctl("befehl", "leiste.zuruecksetzen")
    time.sleep(1.0)


def main():
    print("Farben der Apps in der Leiste (Fensterliste, Knopf und Menü der Aufteilungen, Punkte)")
    start_probe_server()
    restart_service()
    ctl("befehl", "leiste.zuruecksetzen")
    try:
        ablauf()
    finally:
        ctl("befehl", "leiste.zuruecksetzen")
        zeiger("bewegen", *WEG)
    finish()


def ablauf():
    rc, r = ctl("befehl", "leiste.setzen", "elemente=desktops:links")
    check("Element Desktops eingeschaltet (für die Punkte; Standard seit 8.12.: aus)", rc == 0 and wait_until(
        lambda: {"name": "desktops", "ort": "links"} in (state().get("leiste") or {}).get("elemente", []), 5), r)
    ctl("layout", "halves")
    rc, r = ctl("befehl", "app.oeffnen", "notizen")
    notizen = r.get("ergebnis", r).get("id") if rc == 0 and isinstance(r, dict) else None
    rc2, r2 = ctl("open", TEST + "/A.html")
    seite_a = r2.get("id") if rc2 == 0 else None
    check("Notizen und eine Webseite offen", bool(notizen and seite_a), (r, r2))
    if not (notizen and seite_a):
        return
    check("Hälften: Notizen links, Webseite rechts",
          wait_until(lambda: (kachel(notizen) or {}).get("slot") == 0 and (kachel(seite_a) or {}).get("slot") == 1,
                     10), ausgabe().get("tiles"))
    wait_painted()
    zeiger("bewegen", *WEG)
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

    # --- Menü der Aufteilungen: alle mit Vorschau, die aktive mit Ring ----------------------------------------------
    pos, raw, kx = menue_auf([gelb], "Hälften")
    if not pos:
        return
    x0 = min(pos.values())                     # erster Eintrag = linke Kante von #layouts
    bis = x0 + len(pos) * (KNOPF + LUECKE)
    menue_pruefen("Menü: Felder in der Farbe ihrer App (aktiv: Desktop 1, sonst Vorschau), frei blass", pos, raw)
    hl = pos.get("halves")
    rg = [tuple(p(raw, hl + dx)) for dx in (0, 1, 3)] if hl is not None else []
    check("Ring um die aktive Aufteilung (2 px Akzent, innen der Grund des Eintrags)",
          len(rg) == 3 and min(rg[0]) >= 200 and min(rg[1]) >= 200 and max(rg[2]) <= AKTIV + 12, rg)
    g = laeufe(raw, gelb, SYMBOLE, x0, bis)
    check("Menü: volles Gelb nur im Symbol der aktiven Hälften (die Vorschau ist etwas blasser)",
          len(g) == 1 and 8 <= g[0][1] - g[0][0] <= 12, g)
    screenshot("leiste-farben-1-menue")
    menue_zu(pos)

    # --- Knopf (Menü zu) und Fensterliste ----------------------------------------------------------------------------
    knopf_pruefen("Knopf der Aufteilung (Menü zu): die Hälften, links gelb (Notizen), rechts weiß (Webseite)", x0)
    _w, _h, raw = _pixels()
    check("Fensterliste: Notizen mit gelbem Symbol (ein Eintrag in App-Farbe)",
          len(symbole_liste(raw, gelb, x0)) == 1, symbole_liste(raw, gelb, x0))
    check("ein Desktop: keine Punkte", not laeufe(raw, gelb, PUNKTE), laeufe(raw, gelb, PUNKTE))
    screenshot("leiste-farben-2-knopf")

    # --- Zeigen auf die Viertel im Menü: Felder kräftig, feiner Ring --------------------------------------------------
    zeiger("klick", kx, DOCK_Y)
    vl = pos.get("quarters")
    if vl is not None:
        z = zeiger_halten(vl + KNOPF // 2, DOCK_Y + 8, 1500)
        time.sleep(0.9)
        _w, _h, raw = _pixels()
        g2 = laeufe(raw, gelb, SYMBOLE, x0, bis)
        rand = [tuple(p(raw, x)) for x in (vl - 1, vl, vl + 1)]
        check("Zeigen auf die Viertel: ihr gelbes Feld in voller Farbe (zweites volles Gelb im Menü)",
              len(g2) == 2 and g2[1][0] > g2[0][1], g2)
        # Ring Weiß zu 30 % über dem Grund beim Zeigen (Weiß zu 10 % auf Schwarz): etwa 94
        check("  und ein feiner Ring um den Eintrag", any(80 <= min(q) and max(q) <= 135 for q in rand), rand)
        screenshot("leiste-farben-3-zeigen")
        z.wait()
        zeiger("bewegen", *WEG)
        time.sleep(0.5)
        g3 = flecken(gelb, SYMBOLE, x0, bis)
        check("  Zeiger weg: wieder blass (volles Gelb nur in den Hälften)", len(g3) == 1, g3)
    menue_zu(pos)

    # --- Dritte Kachel: Dateien auf einem eigenen Desktop (Rest einzeln), Desktop 2 sichtbar -------------------------
    rc, r = ctl("befehl", "app.oeffnen", "dateien")
    dateien = r.get("ergebnis", r).get("id") if rc == 0 and isinstance(r, dict) else None
    check("Dateien auf Desktop 2, zu sehen",
          wait_until(lambda: len(ausgabe().get("seiten", [])) == 2 and ausgabe().get("seite") == 1
                     and (kachel(dateien) or {}).get("seite") == 1, 10), (r, ausgabe().get("seiten")))
    blau = rgb(((kachel(dateien) or {}).get("app_farbe") or {}).get("dunkel", "#168aff"))
    zeiger("bewegen", *WEG)
    time.sleep(2.0)
    _w, _h, raw = _pixels()
    gp, grau, bp = laeufe(raw, gelb, PUNKTE), laeufe(raw, GRAU, PUNKTE), laeufe(raw, blau, PUNKTE)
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
    screenshot("leiste-farben-4-desktops")

    pos, raw, kx = menue_auf([gelb, blau], "Desktop 2")
    if pos:
        x0 = min(pos.values())
        bis = x0 + len(pos) * (KNOPF + LUECKE)
        menue_pruefen("Desktop 2 zu sehen: Menü nach Zustand (Vorschau mit Dateien)", pos, raw)
        menue_zu(pos)
        knopf_pruefen("  Knopf nach Zustand", x0)
        _w, _h, raw = _pixels()
        check("  Fensterliste: Dateien blau (sichtbarer Desktop), Notizen gedämpft (anderer Desktop)",
              len(symbole_liste(raw, blau, x0)) == 1 and not symbole_liste(raw, gelb, x0)
              and len(symbole_liste(raw, mischen(gelb, 0.55, 0), x0)) == 1,
              (symbole_liste(raw, blau, x0), symbole_liste(raw, gelb, x0),
               symbole_liste(raw, mischen(gelb, 0.55, 0), x0)))

    rc, r = ctl("befehl", "seite.zeigen", "nummer=1")
    check("Desktop 1 zeigen", rc == 0 and wait_until(lambda: ausgabe().get("seite") == 0, 5), r)
    zeiger("bewegen", *WEG)
    time.sleep(1.0)
    pos, raw, kx = menue_auf([gelb, blau], "Desktop 1")
    if pos:
        x0 = min(pos.values())
        menue_pruefen("  Menü nach Zustand", pos, raw)
        menue_zu(pos)
        knopf_pruefen("  Knopf: die Hälften mit dem gelben Feld", x0)
    check("  die Punkte bleiben", len(flecken(gelb, PUNKTE)) == 1 and len(flecken(blau, PUNKTE)) == 1,
          (flecken(gelb, PUNKTE), flecken(blau, PUNKTE)))

    leiste_hell(True)
    if pos:
        _w, _h, raw = _pixels()
        jetzt = ausgabe().get("layout")
        feld = felder_gemessen(jetzt, x0 + HAUPT_IKON, raw)
        i = next((k for k, c in enumerate(soll(jetzt)) if c not in (None, "frei") and rgb(c) == gelb), None)
        check("helle Leiste: im Knopf das Feld der Notizen in der dunkleren Farbe",
              i is not None and nah(feld[i], gelb_hell, 14), (feld, i, gelb_hell))
        check("  ihr Symbol in der Fensterliste und ihr Punkt auch, nirgends das Gelb der dunklen Leiste",
              len(symbole_liste(raw, gelb_hell, x0)) == 1 and len(laeufe(raw, gelb_hell, PUNKTE)) == 1
              and not laeufe(raw, gelb, SYMBOLE) and not laeufe(raw, gelb, PUNKTE),
              (symbole_liste(raw, gelb_hell, x0), laeufe(raw, gelb_hell, PUNKTE), laeufe(raw, gelb, SYMBOLE)))
    screenshot("leiste-farben-5-hell")
    leiste_hell(False)


if __name__ == "__main__":
    main()
