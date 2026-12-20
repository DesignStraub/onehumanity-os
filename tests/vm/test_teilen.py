#!/usr/bin/env python3
"""Felder teilen (12.12., PLAN.md 3z; dein Wunsch vom 11.12.: „irgendwo hinklicken, und das neue Fenster kommt
dorthin; eigene Ansichten aus Koordinaten“). „+“ aus der Leiste auf ein Fenster gezogen: Über dem Fenster zeigt die
System-Ebene die Hälfte an der nächsten Kante (getönt, mit Rand und Plus in der Mitte); losgelassen wird das Feld dort
geteilt, das Fenster bleibt in der anderen Hälfte, und die Suche liegt in der neuen. Esc: wieder wie vorher.

Geprüft mit dem virtuellen Zeiger (zeiger.py pfad: Taste auf „+“ drücken, über den Bildschirm ziehen, loslassen):
- Die Leiste bekommt die Bewegungen außerhalb ihrer Fläche (Wayland, wie beim Ziehen einer Datei aus Dateien)
- Voll, rechts gehalten: Die Ebene zeigt die rechte Hälfte (getönt, innen am Rand der Ring, in der Mitte der Kreis
  mit Plus; Notizen ist seit 20.12. dunkel wie alle System-Seiten, 3zg), links bleibt alles; losgelassen: Hälften,
  Notizen links, die Suche rechts; Esc: wieder Voll
- Esc beim Ziehen: Hervorhebung weg, losgelassen passiert nichts (wie beim Ziehen einer Datei aus Dateien)
- unten losgelassen: eine eigene Ansicht (oben, unten), nicht in der Auswahl; Rechner aus der Suche kommt unten hin
- links auf Rechner (die Tönung des unteren Feldes): Rechner rückt nach rechts, die Suche liegt links unten; Esc:
  wieder wie vorher
- Klick auf „+“ in der eigenen Ansicht: das größte Feld wird geteilt (oben, nebeneinander)
- über der Leiste losgelassen: nichts passiert
- Leiste oben (leiste.setzen rand=oben): „+“ von oben auf Notizen gezogen teilt ebenso (die Lage zählt von der
  Leiste oben); danach wieder unten
- Neustart des Daemons: Die eigene Ansicht bleibt (zuletzt.json, darin „Ansicht-1“)
Als root in der VM (Profil dev), 1280 x 800, Abstand 12."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (DOCK_Y, STATE_DIR, _pixels, bilder_links, check, ctl, fenster_rgb, finish, info,  # noqa: E402
                 laeufe, plus_x, restart_service, rgb, screenshot, sh, state, suche_window, tasten, tiles,
                 wait_painted, wait_until, wayland_display, zeile, zeiger_pfad)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
GANZ = (12, 12, 1256, 724)                      # Fläche 1280 x 748 (Leiste unten), Abstand 12
LINKS, RECHTS = (12, 12, 622, 724), (646, 12, 622, 724)
OBEN, UNTEN = (12, 12, 1256, 356), (12, 380, 1256, 356)
UNTEN_LINKS, UNTEN_RECHTS = (12, 380, 622, 356), (646, 380, 622, 356)
OBEN_RECHTS = (646, 12, 622, 356)
DOCK_Y_OBEN = 10 + 19                           # Leiste oben (schwebend): Mitte, wie test_leiste_oben
OBEN_T, UNTEN_T = (12, 64, 1256, 356), (12, 432, 1256, 356)     # Leiste oben: Fläche ab y = 52
OBEN_LINKS_T, OBEN_RECHTS_T = (12, 64, 622, 356), (646, 64, 622, 356)
WEG = (640, 200)
NEU_TOENUNG = 0.22                              # ebene.NEU_TOENUNG


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), str(args[0])] + [str(a) for a in args[1:3]] + [str(W), str(H)] +
       [str(a) for a in args[3:]], check_rc=True)


def suche_rect():
    return tuple((suche_window() or {}).get("rect") or ())


def nah_rect(a, b, d=2):
    return len(a) == 4 and all(abs(p - q) <= d for p, q in zip(a, b))


def rect_von(tid):
    r = (tiles().get(tid) or {}).get("rect") or {}
    return tuple(r.get(k) for k in "xywh") if r else ()


def layout():
    return state()["outputs"][0]["layout"]


def suche_ueber(rect, lay=None):
    """Suche offen über rect, Aufteilung lay (None: eine eigene Ansicht, ihr Name beginnt mit "~")."""
    s = state()
    o = s["outputs"][0]["layout"]
    passt = o.startswith("~") if lay is None else o == lay
    return bool(s.get("suche_offen")) and passt and nah_rect(suche_rect(), rect)


def proben(rect, rand=30, schritt=40, mitte=70):
    """Punkte im Feld rect, ohne den Rand (Ring der Ebene) und ohne die Mitte (Kreis mit Plus)."""
    x0, y0, w, h = rect
    cx, cy = x0 + w // 2, y0 + h // 2
    return [(x, y) for y in range(y0 + rand, y0 + h - rand, schritt) for x in range(x0 + rand, x0 + w - rand, schritt)
            if abs(x - cx) >= mitte or abs(y - cy) >= mitte]


def px(raw, x, y):
    w, _h, data = raw
    i = (y * w + x) * 3
    return tuple(data[i:i + 3])


def anteil(vorher, jetzt, rect, akzent, alpha):
    """Anteil der Punkte in rect, die jetzt aussehen wie vorher mit der Akzentfarbe (alpha) darüber (0: gleich)."""
    pts = proben(rect)
    treffer = sum(1 for x, y in pts
                  if all(abs(j - (v * (1 - alpha) + a * alpha)) <= 12
                         for v, j, a in zip(px(vorher, x, y), px(jetzt, x, y), akzent)))
    return round(treffer / float(len(pts)), 2) if pts else 0.0


def nah_farbe(p, q, d=40):
    return all(abs(a - b) <= d for a, b in zip(p, q))


def hervorhebung(vorher, jetzt, rect, akzent):
    """Hebt die Ebene rect als neues Feld hervor (ebene._neues_feld)? Zu sehen sind die Tönung in der Akzentfarbe
    (NEU_TOENUNG), innen am Rand der Ring (RING_BREITE, 0 bis 2,5 px innen; geprüft 1 px innen am linken Rand) und
    in der Mitte der Kreis um das Plus (KREIS, 64 px; geprüft an vier Punkten neben dem Plus), Ring und Kreis in der
    Akzentfarbe. Sie zählen nur an Punkten, die vorher nicht schon so aussahen (etwa weiße Schrift bei weißem Akzent):
    So ist die Prüfung auf keiner Seite und mit keinem Akzent von selbst wahr.
    Gibt zurück: (Anteil getönt, Anteil des Rings, Kreis zu sehen, Anteil der Randpunkte, an denen ein Ring zu sehen
    wäre). Bis 20.12. sah der Test über der weißen Seite von Notizen nach der dunklen Kontur und dem Plus; seit alle
    System-Seiten dunkel sind (3zg), war das schon vor dem Ziehen erfüllt."""
    x0, y0, w, h = rect
    rand = [(x0 + 1, y) for y in range(y0 + 40, y0 + h - 40, 40)]
    frei = [q for q in rand if not nah_farbe(px(vorher, *q), akzent)]
    ring = sum(1 for q in frei if nah_farbe(px(jetzt, *q), akzent))
    cx, cy = x0 + w // 2, y0 + h // 2
    mitte = [q for q in ((cx + dx, cy + dy) for dx in (-18, 18) for dy in (-18, 18))
             if not nah_farbe(px(vorher, *q), akzent)]
    toenung = anteil(vorher, jetzt, rect, akzent, NEU_TOENUNG)
    kreis = bool(mitte) and all(nah_farbe(px(jetzt, *q), akzent) for q in mitte)
    return toenung, round(ring / float(len(frei)), 2) if frei else 0.0, kreis, round(len(frei) / float(len(rand)), 2)


def gezeigt_ist(k):
    return k[0] >= 0.8 and k[1] >= 0.8 and k[2]


def ohne_ist(k):
    """Nichts hervorgehoben, und an den meisten Randpunkten wäre ein Ring zu sehen (die Seite hat dort nicht schon die
    Akzentfarbe)."""
    return k[0] <= 0.1 and k[1] == 0.0 and not k[2] and k[3] >= 0.8


def ziehen_halten(px_plus, ziel, halten_ms, loslassen=True, y=DOCK_Y):
    """„+“ drücken, nach ziel ziehen, dort halten (und loslassen). Läuft nebenher; gibt den Prozess zurück."""
    pfad = [px_plus, y, "d300", ziel[0], ziel[1], halten_ms]
    if loslassen:
        pfad += [ziel[0], ziel[1], "u300"]
    return zeiger_pfad(*pfad, warten=False)


def leiste_oben(an, notizen, farben):
    """leiste.setzen rand=oben bzw. unten: Die Leiste startet neu; warten, bis die Kacheln gerückt sind und ihr Bild
    am neuen Rand zu sehen ist (die obere Hälfte des Bildes in der Farbe von Notizen)."""
    wo = "oben" if an else "unten"
    rc, r = ctl("befehl", "leiste.setzen", "rand=" + wo)
    y = DOCK_Y_OBEN - 7 if an else DOCK_Y - 7
    ok = rc == 0 and wait_until(lambda: state()["outputs"][0].get("leiste_oben") is an and
                                (rect_von(notizen) or (0, 0))[1] == (64 if an else 12), 15)
    bild = ok and wait_until(lambda: [b for b in laeufe(zeile(y, _pixels()), farben["notizen"])
                                      if 5 <= b[1] - b[0] + 1 <= 60], 10)
    check("Leiste %s: Kacheln gerückt, ihr Bild ist zu sehen" % wo, bool(bild), (r, rect_von(notizen)))
    time.sleep(1.0)                         # die neue Leiste nimmt Eingaben an


def main():
    print("Felder teilen: „+“ aus der Leiste auf ein Fenster ziehen (12.12., PLAN.md 3z)")
    restart_service()
    ctl("layout", "full", "--output", "HEADLESS-1")
    ctl("befehl", "app.oeffnen", "notizen")
    ok = wait_until(lambda: len(tiles()) == 1 and all(t["ready"] for t in tiles().values()), 30)
    check("Notizen offen, Aufteilung Voll", ok and layout() == "full", tiles())
    if not ok:
        return finish()
    notizen = next(iter(tiles()))
    wait_painted()
    time.sleep(1.5)
    zeiger("bewegen", *WEG)
    farben = {"notizen": fenster_rgb(notizen)}
    links = wait_until(lambda: bilder_links(farben), 10)
    check("Bild der Ansicht in der Leiste gefunden", links is not None, links)
    if links is None:
        return finish()
    plus = plus_x(links)
    akzent = rgb(state()["darstellung"]["akzent"])

    # 1. Rechts halten: Die Ebene zeigt die rechte Hälfte, die Aufteilung bleibt noch. Über Notizen (dunkel) zu sehen:
    # Tönung, Ring innen am Rand und der Kreis mit Plus in der Mitte
    time.sleep(0.5)
    vorher = _pixels()
    check("Vorher: rechts nicht getönt, kein Ring, kein Kreis (die Prüfung unten ist nicht von selbst wahr)",
          ohne_ist(hervorhebung(vorher, vorher, RECHTS, akzent)), hervorhebung(vorher, vorher, RECHTS, akzent))
    p = ziehen_halten(plus, (1100, 400), 3000)
    gezeigt = wait_until(lambda: gezeigt_ist(hervorhebung(vorher, _pixels(), RECHTS, akzent)), 5)
    jetzt = _pixels()
    screenshot("teilen-1-rechts-gehalten")
    check("„+“ über die rechte Seite von Notizen gezogen: Die Ebene zeigt die rechte Hälfte, getönt, mit Ring und "
          "Kreis (die Leiste bekommt die Bewegungen außerhalb ihrer Fläche)", gezeigt,
          hervorhebung(vorher, jetzt, RECHTS, akzent))
    check("  die linke Hälfte bleibt, wie sie war", anteil(vorher, jetzt, LINKS, akzent, 0.0) >= 0.8,
          anteil(vorher, jetzt, LINKS, akzent, 0.0))
    check("  dabei bleibt die Aufteilung Voll (nur gezeigt)", layout() == "full", layout())
    p.wait()
    ok = wait_until(lambda: suche_ueber(RECHTS, "halves"), 5)
    check("Losgelassen: Hälften, die Suche liegt rechts", ok, (state().get("suche_offen"), layout(), suche_rect()))
    check("  Notizen links", wait_until(lambda: nah_rect(rect_von(notizen), LINKS), 3), rect_von(notizen))
    time.sleep(0.6)
    screenshot("teilen-2-rechts-suche")
    tasten("-k", "Escape")
    check("  Esc: wieder Voll, Notizen über die ganze Fläche", wait_until(
        lambda: not state().get("suche_offen") and layout() == "full" and nah_rect(rect_von(notizen), GANZ), 5),
        (layout(), rect_von(notizen)))
    zeiger("bewegen", *WEG)
    time.sleep(0.8)

    # 1b. Esc beim Ziehen (die Leiste hat dabei die Tastatur?): Hervorhebung weg, losgelassen passiert nichts
    vorher = _pixels()
    p = ziehen_halten(plus, (1100, 400), 2600)
    gezeigt = wait_until(lambda: gezeigt_ist(hervorhebung(vorher, _pixels(), RECHTS, akzent)), 5)
    tasten("-k", "Escape")
    weg = wait_until(lambda: ohne_ist(hervorhebung(vorher, _pixels(), RECHTS, akzent)), 2)
    p.wait()
    time.sleep(1.0)
    check("Esc beim Ziehen: erst mit Hervorhebung, nach Esc ohne", gezeigt and weg, (gezeigt, weg))
    check("  und losgelassen passiert nichts (Voll, keine Suche)", not state().get("suche_offen") and
          layout() == "full" and nah_rect(rect_von(notizen), GANZ), (state().get("suche_offen"), layout()))
    if state().get("suche_offen"):
        tasten("-k", "Escape")
        wait_until(lambda: not state().get("suche_offen") and layout() == "full", 5)
    zeiger("bewegen", *WEG)
    time.sleep(0.8)

    # 2. Unten losgelassen: eigene Ansicht oben/unten; Rechner aus der Suche kommt ins neue Feld
    ziehen_halten(plus, (640, 690), 600).wait()
    ok = wait_until(lambda: suche_ueber(UNTEN), 5)
    check("Unten losgelassen: eine eigene Ansicht (oben, unten), die Suche liegt unten", ok,
          (state().get("suche_offen"), layout(), suche_rect()))
    s = state()
    eigene = s["outputs"][0]["layout"]
    check("  ohne Namen: nicht in der Auswahl der Aufteilungen, aber mit Feldern im Zustand",
          eigene not in s["layouts"] and s["layout_felder"].get(eigene) == [[0, 0, 1, 0.5], [0, 0.5, 1, 1]],
          (eigene, s["layout_felder"].get(eigene)))
    check("  Notizen oben", nah_rect(rect_von(notizen), OBEN), rect_von(notizen))
    alt = set(tiles())
    ctl("befehl", "app.oeffnen", "rechner")
    neu = wait_until(lambda: sorted(set(tiles()) - alt), 15) or []
    rechner = neu[0] if neu else None
    check("  Rechner aus der Suche kommt ins neue Feld unten", rechner is not None and wait_until(
        lambda: nah_rect(rect_von(rechner), UNTEN), 10), rect_von(rechner) if rechner else None)
    if state().get("suche_offen"):
        ctl("befehl", "suche.schliessen")
    check("  und bleibt dort (die Ansicht wird nicht wieder wie vorher)", wait_until(
        lambda: not state().get("suche_offen") and layout() == eigene and nah_rect(rect_von(rechner), UNTEN) and
        nah_rect(rect_von(notizen), OBEN), 5), (layout(), rect_von(rechner), rect_von(notizen)))
    if rechner is None:
        return finish()
    wait_painted()
    zeiger("bewegen", *WEG)
    time.sleep(1.0)
    screenshot("teilen-3-eigene-ansicht")

    # 3. Links auf Rechner: Rechner rückt nach rechts, die Suche liegt links unten; Esc wie vorher
    vorher = _pixels()
    p = ziehen_halten(plus, (150, 560), 3000)
    getoent = wait_until(lambda: anteil(vorher, _pixels(), UNTEN_LINKS, akzent, NEU_TOENUNG) >= 0.8, 5)
    screenshot("teilen-4-links-gehalten")
    check("„+“ über die linke Seite von Rechner: Die Ebene tönt die linke Hälfte des unteren Feldes", getoent,
          anteil(vorher, _pixels(), UNTEN_LINKS, akzent, NEU_TOENUNG))
    p.wait()
    ok = wait_until(lambda: suche_ueber(UNTEN_LINKS), 5)
    check("Losgelassen: die Suche liegt links unten", ok, (layout(), suche_rect()))
    check("  Rechner rückt nach rechts unten, Notizen bleibt oben", wait_until(
        lambda: nah_rect(rect_von(rechner), UNTEN_RECHTS) and nah_rect(rect_von(notizen), OBEN), 3),
        (rect_von(rechner), rect_von(notizen)))
    time.sleep(0.6)
    screenshot("teilen-5-links-suche")
    tasten("-k", "Escape")
    check("  Esc: wieder oben und unten wie vorher", wait_until(
        lambda: not state().get("suche_offen") and layout() == eigene and nah_rect(rect_von(rechner), UNTEN), 5),
        (layout(), rect_von(rechner)))
    zeiger("bewegen", *WEG)
    time.sleep(0.8)

    # 4. Klick auf „+“ in der eigenen Ansicht: das größte Feld (beide gleich: das erste, oben) wird nebeneinander geteilt
    zeiger("klick", plus, DOCK_Y)
    ok = wait_until(lambda: suche_ueber(OBEN_RECHTS), 5)
    check("Klick auf „+“ in der eigenen Ansicht: Das obere Feld wird geteilt, die Suche liegt oben rechts", ok,
          (layout(), suche_rect()))
    check("  Notizen oben links, Rechner bleibt unten", nah_rect(rect_von(notizen), (12, 12, 622, 356)) and
          nah_rect(rect_von(rechner), UNTEN), (rect_von(notizen), rect_von(rechner)))
    time.sleep(0.6)
    screenshot("teilen-6-plus-klick")
    tasten("-k", "Escape")
    check("  Esc: wieder oben und unten", wait_until(
        lambda: not state().get("suche_offen") and layout() == eigene and nah_rect(rect_von(notizen), OBEN), 5),
        (layout(), rect_von(notizen)))
    zeiger("bewegen", *WEG)
    time.sleep(0.8)

    # 5. Über der Leiste losgelassen: nichts
    zeiger_pfad(plus, DOCK_Y, "d300", 900, DOCK_Y, 400, 900, DOCK_Y, "u300")
    time.sleep(1.0)
    check("Über der Leiste losgelassen: keine Suche, Aufteilung wie vorher",
          not state().get("suche_offen") and layout() == eigene, (state().get("suche_offen"), layout()))
    zeiger("bewegen", *WEG)

    # 5b. Leiste oben: dasselbe von oben (die Leiste meldet die Lage in ihrer Seite, der Kern zählt sie von oben)
    try:
        leiste_oben(True, notizen, farben)
        zeiger("bewegen", *WEG)
        time.sleep(0.5)
        vorher = _pixels()
        check("Leiste oben, vorher: rechts auf Notizen nicht getönt, kein Ring, kein Kreis",
              ohne_ist(hervorhebung(vorher, vorher, OBEN_RECHTS_T, akzent)),
              hervorhebung(vorher, vorher, OBEN_RECHTS_T, akzent))
        p = ziehen_halten(plus, (1150, 200), 3000, y=DOCK_Y_OBEN)
        gezeigt = wait_until(lambda: gezeigt_ist(hervorhebung(vorher, _pixels(), OBEN_RECHTS_T, akzent)), 5)
        screenshot("teilen-8-oben-gehalten")
        check("Leiste oben, „+“ rechts auf Notizen gezogen: Die Ebene zeigt dessen rechte Hälfte", gezeigt,
              hervorhebung(vorher, _pixels(), OBEN_RECHTS_T, akzent))
        p.wait()
        ok = wait_until(lambda: suche_ueber(OBEN_RECHTS_T), 5)
        check("  losgelassen: die Suche liegt oben rechts, Notizen oben links, Rechner bleibt unten", ok and
              nah_rect(rect_von(notizen), OBEN_LINKS_T) and nah_rect(rect_von(rechner), UNTEN_T),
              (layout(), suche_rect(), rect_von(notizen), rect_von(rechner)))
        tasten("-k", "Escape")
        check("  Esc: wieder oben und unten", wait_until(
            lambda: not state().get("suche_offen") and layout() == eigene and nah_rect(rect_von(notizen), OBEN_T),
            5), (layout(), rect_von(notizen)))
        zeiger("bewegen", *WEG)
    finally:
        leiste_oben(False, notizen, farben)
    check("Leiste wieder unten, Notizen oben, Rechner unten", nah_rect(rect_von(notizen), OBEN) and
          nah_rect(rect_von(rechner), UNTEN), (rect_von(notizen), rect_von(rechner)))

    # 6. Neustart: Die eigene Ansicht bleibt (zuletzt.json unter "Ansicht-1", wie ein eigenes Layout)
    time.sleep(2.5)                         # zuletzt.json schreibt höchstens einmal je Sekunde
    try:
        with open(os.path.join(STATE_DIR, "zuletzt.json"), encoding="utf-8") as f:
            ws = json.load(f)
    except (OSError, ValueError) as e:
        ws = {"fehler": str(e)}
    out = (ws.get("outputs") or [{}])[0]
    check("zuletzt.json: Aufteilung „Ansicht-1“, ihre Felder unter layouts", out.get("layout") == "Ansicht-1" and
          (ws.get("layouts") or {}).get("Ansicht-1") == [[0, 0, 12, 6], [0, 6, 12, 6]],
          (out.get("layout"), ws.get("layouts")))
    restart_service(keep_state=True)
    ok = wait_until(lambda: len(tiles()) == 2 and all(t["ready"] for t in tiles().values()), 30)
    arten = {t["art"]: t for t in tiles().values()}
    check("Nach dem Neustart: wieder die eigene Ansicht, Notizen oben, Rechner unten", ok and layout() == eigene and
          nah_rect(tuple(arten.get("notizen", {}).get("rect", {}).get(k) for k in "xywh"), OBEN) and
          nah_rect(tuple(arten.get("rechner", {}).get("rect", {}).get(k) for k in "xywh"), UNTEN),
          (layout(), {a: t.get("rect") for a, t in arten.items()}))
    wait_painted()
    zeiger("bewegen", *WEG)
    time.sleep(1.0)
    screenshot("teilen-7-nach-neustart")
    info("Zum Schluss wieder leer und Voll")
    restart_service()
    finish()


if __name__ == "__main__":
    main()
