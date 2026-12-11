#!/usr/bin/env python3
"""Leiste: Ansicht im Kleinen (10.12., PLAN.md 3p; deine Rückmeldung: die Leiste ergab keinen Sinn – keine Logos, die
Farben, leicht neue Fenster, nie Überlappungen). Links je Desktop ein kleines Bild seiner Aufteilung, jedes Fenster ein
Feld in seiner Farbe; „+“ daneben zeigt, solange der Zeiger darauf liegt, wohin das nächste Fenster käme (im Bild und
auf dem Bildschirm), ein Klick öffnet die Suche genau dort. Das aktive Fenster mit Farbe und „×“ in der Mitte ist
seit 11.12. (PLAN.md 3u) standardmäßig aus; Schließen hat jedes Fenster in seiner Kopfleiste.
Ersetzt test_leiste_fenster.py (die Fensterliste mit Namen ist weg).

Geprüft mit einem virtuellen Zeiger: Felder in der Reihenfolge der Plätze; Klick holt ein Fenster nach vorn; Ziehen
tauscht; „+“: Vorschau im Bild (auf dem Bildschirm seit 11.12. keine mehr), endet mit dem Zeiger; Klick: gleich die
neue Aufteilung, die Suche im freien Feld, Esc wie vorher; Rechtsklick: Menü der Aufteilungen (nicht die
Einstellungen); Klick auf ein freies Feld: Suche dort; mittlere Taste schließt; „×“ in der Kopfleiste schließt; keine
Texte über der Leiste.

Als root in der VM (Profil dev), 1280 x 800, Form der Leiste: schwebend (Standard). Die Lage der Felder liest der Test
aus dem Bild: Die System-Kacheln tragen die Farbe ihrer App (Notizen gelb, Dateien blau, Inbox türkis)."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (BILD_UNTEN_Y, DOCK_Y, MINI_B, _pixels, aktives_fenster, bilder_links, check, ctl,  # noqa: E402
                 felder_im_bild, fenster_rgb, finish, info, kopf_knopf, kopf_zeigen, menue_eintrag_x, nahe, plus_x,
                 restart_service, rgb, screenshot, sh, state, suche_window, tasten, tiles, wait_painted, wait_until,
                 wayland_display, zeiger_pfad)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
# Zwischen den Kacheln und der Leiste (Kacheln bis 735, Fokusrahmen 738 bis 740, Rand der Leiste 751): Hier lag die
# untere Kante jeder Tipp-Blase und jeder Bestätigung. Ohne sie nur Hintergrund.
SPALT_Y = (DOCK_Y - 30, DOCK_Y - 20)
ARTEN = ("notizen", "dateien", "inbox")
VIERTEL_3 = (646, 380, 622, 356)        # Feld 3 der Viertel (rechts unten), Abstand 12 (layout.anordnen)
VIERTEL = ((12, 12, 622, 356), (646, 12, 622, 356), (12, 380, 622, 356), VIERTEL_3)
WEG = (640, 200)                        # Zeiger über den Kacheln: nichts in der Leiste hat Hover


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), str(args[0])] + [str(a) for a in args[1:3]] + [str(W), str(H)] +
       [str(a) for a in args[3:]], check_rc=True)


def ziehen(x1, y1, x2, y2, halten_ms=300):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), "ziehen", str(x1), str(y1), str(x2), str(y2), str(W), str(H),
        str(halten_ms)], check_rc=True)


def zeiger_halten(x, y, ms):
    """Zeiger hinbewegen und das Gerät ms lang behalten (läuft nebenher)."""
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "bewegen", str(x), str(y), str(W), str(H), str(ms)])


def kennungen():
    return {t["art"]: k for k, t in tiles().items()}


def farben(ids):
    return {a: fenster_rgb(k) for a, k in ids.items() if k in tiles()}


def reihenfolge(pos):
    return [a for a, _p in sorted(pos.items(), key=lambda kv: (kv[1][1], kv[1][0]))]


def ueber_der_leiste():
    """Zahl der Pixel im Spalt über der Leiste, die nicht Hintergrund sind (0: keine Blase, kein Text)."""
    bg = tuple(int(state()["darstellung"]["bg"][i:i + 2], 16) for i in (1, 3, 5))
    w, _h, raw = _pixels()
    return sum(1 for i in range(SPALT_Y[0] * w * 3, SPALT_Y[1] * w * 3, 3) if not nahe(tuple(raw[i:i + 3]), bg, 40))


def stichproben(raw=None, rand=40, schritt=24):
    """Pixel im Feld VIERTEL_3 (Raster), ohne den Rand (Ring der Vorschau) und ohne die Mitte (Kreis mit Plus)."""
    w, _h, raw = _pixels() if raw is None else raw
    x0, y0, rw, rh = VIERTEL_3
    cx, cy = x0 + rw // 2, y0 + rh // 2
    return [tuple(raw[(y * w + x) * 3:(y * w + x) * 3 + 3])
            for y in range(y0 + rand, y0 + rh - rand, schritt) for x in range(x0 + rand, x0 + rw - rand, schritt)
            if abs(x - cx) >= 60 or abs(y - cy) >= 60]


def zurueckgetreten(vorher, jetzt, bg, abdecken=0.72):
    """Vorschau zu „+“ (ebene._vorschau): Was im Feld liegt, tritt zurück – die Ebene legt den Hintergrund mit
    VORSCHAU_ABDECKEN darüber. Anteil der Stichproben, die so aussehen, unter denen, bei denen man es sehen kann
    (vorher deutlich anders als der Hintergrund). None: zu wenige solche Stichproben."""
    sichtbar = [(v, j) for v, j in zip(vorher, jetzt) if max(abs(c - b) for c, b in zip(v, bg)) > 40]
    if len(sichtbar) < 20:
        return None
    treffer = sum(1 for v, j in sichtbar
                  if all(abs(jc - (vc * (1 - abdecken) + bc * abdecken)) <= 14 for vc, jc, bc in zip(v, j, bg)))
    return round(treffer / float(len(sichtbar)), 2)


def menue_index(name):
    """Stelle einer Aufteilung im Menü: wie die Leiste (renderLayouts) die Standard-Aufteilungen, eigene nur mit
    höchstens so vielen Feldern wie Fenster, und die aktive."""
    s = state()
    o = s["outputs"][0]
    std, felder = set(s.get("layouts_standard") or []), s.get("layout_felder") or {}
    n = max(1, len(o.get("tiles") or []))
    passend = [l for l in s["layouts"] if l in std or len(felder.get(l, [0])) <= n or l == o["layout"]]
    return passend.index(name)


def suche_rect():
    return tuple((suche_window() or {}).get("rect") or ())


def nah_rect(a, b, d=2):
    return len(a) == 4 and all(abs(p - q) <= d for p, q in zip(a, b))


def main():
    print("Leiste: Ansicht im Kleinen – Felder, Klick, Ziehen, „+“, Menü, freies Feld, Schließen (10.12., 11.12.)")
    restart_service()
    ctl("layout", "columns", "--output", "HEADLESS-1")
    for art in ARTEN:
        ctl("befehl", "app.oeffnen", art)
    ok = wait_until(lambda: sorted(kennungen()) == sorted(ARTEN) and all(t["ready"] for t in tiles().values()), 30)
    check("Drei System-Kacheln offen (Notizen, Dateien, Inbox) in Spalten", ok, tiles())
    if not ok:
        return finish()
    ids = kennungen()
    wait_painted()
    time.sleep(1.5)
    zeiger("bewegen", *WEG)
    f = farben(ids)
    info("Farben auf der Leiste: %s" % {a: "#%02x%02x%02x" % c for a, c in f.items()})

    pos = wait_until(lambda: (lambda p: p if len(p) == 3 else None)(felder_im_bild(f)), 10) or felder_im_bild(f)
    check("Bild: drei Felder in der Farbe ihrer App", len(pos) == 3, pos)
    check("  in der Reihenfolge der Plätze (Spalten: nebeneinander)", reihenfolge(pos) == list(ARTEN), pos)
    links = bilder_links(f)
    check("  ein Bild, so breit wie die Fläche im Kleinen", links is not None and
          max(p[0] for p in pos.values()) - links < MINI_B, (links, pos))
    screenshot("leiste-ansicht-1-felder")
    if len(pos) != 3 or links is None:
        return finish()

    # Keine Texte über der Leiste: Zeiger ruht auf einem Feld
    n0 = ueber_der_leiste()
    check("Spalt über der Leiste leer", n0 < 10, "%d Pixel" % n0)
    z = zeiger_halten(pos["notizen"][0], pos["notizen"][1], 2500)
    time.sleep(1.8)
    n = ueber_der_leiste()
    z.wait()
    check("Kein Text über der Leiste, wenn der Zeiger auf einem Feld ruht", n < 10, "%d Pixel" % n)

    # Klick: holt das Fenster nach vorn; die Felder bleiben, wo sie sind
    zeiger("klick", *pos["dateien"])
    check("Klick auf das Feld von Dateien: Dateien hat den Fokus",
          wait_until(lambda: state()["focused_tile"] == ids["dateien"], 5), state()["focused_tile"])
    zeiger("bewegen", *WEG)
    time.sleep(0.8)
    pos1 = felder_im_bild(f)
    check("  Felder bleiben, wo sie sind", reihenfolge(pos1) == list(ARTEN) and
          all(abs(pos1[a][0] - pos[a][0]) <= 3 for a in ARTEN), (pos, pos1))
    chip = aktives_fenster(f["dateien"])
    check("  kein aktives Fenster mehr in der Mitte (seit 11.12., PLAN.md 3u: Standard aus)", chip is None, chip)

    # Ziehen: Notizen auf Inbox tauscht die Plätze
    slots = {a: tiles()[k]["slot"] for a, k in ids.items()}
    ziehen(pos["notizen"][0], pos["notizen"][1], pos["inbox"][0], pos["inbox"][1])
    getauscht = wait_until(lambda: (lambda t: t[ids["notizen"]]["slot"] == slots["inbox"] and
                                    t[ids["inbox"]]["slot"] == slots["notizen"])(tiles()), 5)
    check("Ziehen von Notizen auf Inbox: die beiden tauschen die Plätze", getauscht,
          {a: tiles()[k]["slot"] for a, k in ids.items()})
    check("  Dateien bleibt, wo es war", tiles()[ids["dateien"]]["slot"] == slots["dateien"])
    zeiger("bewegen", *WEG)
    pos2 = wait_until(lambda: (lambda p: p if reihenfolge(p) == ["inbox", "dateien", "notizen"] else None)(
        felder_im_bild(f)), 5) or felder_im_bild(f)
    check("  Bild folgt: Inbox, Dateien, Notizen", reihenfolge(pos2) == ["inbox", "dateien", "notizen"], pos2)
    screenshot("leiste-ansicht-2-getauscht")

    # „+“: Zeiger darauf zeigt im Bild, wohin das nächste Fenster käme (drei Spalten wachsen zu Vierteln). Auf dem
    # Bildschirm gibt es dafür seit 11.12. (PLAN.md 3u) keine Vorschau mehr: Ein Klick legt die Ansicht gleich um
    px = plus_x(links)
    bg = rgb(state()["darstellung"]["bg"])
    time.sleep(0.5)
    vorher = stichproben()
    z = zeiger_halten(px, DOCK_Y, 3500)
    time.sleep(1.2)
    raw = _pixels()
    anteil = zurueckgetreten(vorher, stichproben(raw), bg)
    pos3 = felder_im_bild(f, raw)
    screenshot("leiste-ansicht-3-plus-unter-dem-zeiger")
    z.wait()
    check("„+“ unter dem Zeiger: auf dem Bildschirm keine Vorschau mehr (seit 11.12.), nichts tritt zurück",
          anteil is not None and anteil <= 0.2, anteil)
    check("  im Bild schon die Viertel (ein Feld unten)", any(p[1] == BILD_UNTEN_Y for p in pos3.values()), pos3)
    check("  dabei bleibt alles offen, wie es war (nur eine Vorschau)", sorted(kennungen()) == sorted(ARTEN) and
          state()["outputs"][0]["layout"] == "columns", (kennungen(), state()["outputs"][0]["layout"]))
    zeiger("bewegen", *WEG)

    # Klick auf „+“ (seit 11.12., PLAN.md 3u): gleich Viertel; die Fenster ziehen in die Felder, die ihre bisherigen am
    # meisten überdecken (layout.umziehen), die Suche liegt im freien Feld. Esc: wieder drei Spalten wie vorher
    plaetze = {k: tiles()[k]["slot"] for k in ids.values()}
    zeiger("klick", px, DOCK_Y)

    def frei_mit_suche():
        o = state()["outputs"][0]
        frei = sorted(set(range(4)) - {t["slot"] for t in o["tiles"] if t.get("visible")})
        if state().get("suche_offen") and o["layout"] == "quarters" and len(frei) == 1 and \
                nah_rect(suche_rect(), VIERTEL[frei[0]]):
            return frei
        return None
    offen = wait_until(frei_mit_suche, 5)
    check("Klick auf „+“: gleich Viertel, die Suche liegt über dem freien Feld", offen,
          (state().get("suche_offen"), state()["outputs"][0]["layout"], suche_rect()))
    time.sleep(0.6)
    screenshot("leiste-ansicht-4-plus")
    tasten("-k", "Escape")
    check("  Esc schließt sie, nichts geöffnet, wieder drei Spalten wie vorher", wait_until(
        lambda: not state().get("suche_offen") and state()["outputs"][0]["layout"] == "columns" and
        {k: tiles()[k]["slot"] for k in ids.values()} == plaetze, 5) and sorted(kennungen()) == sorted(ARTEN),
        (state()["outputs"][0]["layout"], tiles()))
    zeiger("bewegen", *WEG)
    time.sleep(0.8)

    # Rechtsklick auf die Bilder: Menü der Aufteilungen (nicht die Einstellungen wie sonst auf der Leiste)
    i = menue_index("quarters")
    zeiger("rechtsklick", *pos2["dateien"])
    time.sleep(0.8)
    screenshot("leiste-ansicht-5-menue")
    zeiger("klick", menue_eintrag_x(links, i), DOCK_Y)
    check("Rechtsklick auf die Bilder, dann „Viertel“: Aufteilung Viertel",
          wait_until(lambda: state()["outputs"][0]["layout"] == "quarters", 5), state()["outputs"][0]["layout"])
    check("  keine Einstellungen geöffnet (Rechtsklick sonst auf der Leiste)",
          "einstellungen" not in kennungen(), sorted(kennungen()))
    zeiger("bewegen", *WEG)
    time.sleep(1.0)

    # Freies Feld (Viertel mit drei Fenstern: rechts unten frei): Klick öffnet die Suche dort
    frei = (links + 3 * MINI_B // 4, BILD_UNTEN_Y)
    zeiger("klick", *frei)
    offen = wait_until(lambda: state().get("suche_offen") and nah_rect(suche_rect(), VIERTEL_3), 5)
    check("Klick auf das freie Feld im Bild: Suche über diesem Feld", offen, (state().get("suche_offen"), suche_rect()))
    screenshot("leiste-ansicht-6-freies-feld")
    tasten("-k", "Escape")
    wait_until(lambda: not state().get("suche_offen"), 5)
    zeiger("bewegen", *WEG)
    time.sleep(0.8)

    # Mittlere Taste auf einem Feld schließt sein Fenster
    pos4 = wait_until(lambda: (lambda p: p if len(p) == 3 else None)(felder_im_bild(f)), 5) or felder_im_bild(f)
    if "inbox" in pos4:
        zeiger("mittelklick", *pos4["inbox"])
        check("Mittlere Taste auf dem Feld der Inbox schließt sie", wait_until(lambda: ids["inbox"] not in tiles(), 8),
              sorted(kennungen()))
    else:
        check("Feld der Inbox gefunden (Viertel)", False, pos4)

    # „×“ in der Kopfleiste der Notizen schließt sie (seit 11.12., PLAN.md 3u; davor „×“ beim aktiven Fenster)
    ctl("befehl", "kachel.zeigen", "id=" + ids["notizen"])
    wait_until(lambda: state()["focused_tile"] == ids["notizen"], 5)
    r = tiles()[ids["notizen"]]["rect"]
    r = (r["x"], r["y"], r["w"], r["h"])
    zeiger_pfad(*kopf_zeigen(r) + kopf_knopf(r, "schliessen") + (-800,))
    check("„×“ in der Kopfleiste schließt Notizen", wait_until(lambda: ids["notizen"] not in tiles(), 8),
          sorted(kennungen()))
    check("  Dateien bleibt offen", sorted(kennungen()) == ["dateien"], sorted(kennungen()))
    zeiger("bewegen", *WEG)
    time.sleep(0.8)
    n = ueber_der_leiste()
    check("Keine Bestätigung über der Leiste nach alledem", n < 10, "%d Pixel" % n)
    screenshot("leiste-ansicht-7-am-ende")
    info("Screenshots: artifacts/leiste-ansicht-*.png")
    finish()


if __name__ == "__main__":
    main()
