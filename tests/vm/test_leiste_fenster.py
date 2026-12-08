#!/usr/bin/env python3
"""Offene Fenster in der Leiste (8.12., PLAN 3m): Die Leiste zeigt jede offene Kachel mit Namen und der Farbe ihrer
App. Ein Klick holt sie nach vorn (kachel.zeigen), Ziehen auf eine andere tauscht die Plätze (kachel.tauschen), das ×
der aktiven schließt sie. Die Aufteilungen stehen hinter einem Knopf mit Menü. Texte über der Leiste gibt es nicht
mehr (keine Tipps, keine Bestätigungen). Ersetzt test_tipps.py (die Tipps sind weg).

Als root in der VM (Profil dev), 1280 x 800, Form der Leiste: schwebend (Standard). Die Lage der Knöpfe liest der
Test aus dem Bild: Die Symbole der System-Kacheln tragen die Farbe ihrer App (Notizen gelb, Dateien blau, Inbox
türkis, 18 px), das Symbol der Aufteilung dieselben Farben in schmalen Feldern."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (_pixels, check, ctl, finish, info, restart_service, screenshot, sh, state, tiles,  # noqa: E402
                 wait_painted, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
LEISTE_H = 52                   # core.BAR_HEIGHT
DOCK_Y = H - 10 - 19            # Mitte der Form "schwebend" (38 px hoch, 10 px Luft unten)
OBEN_Y = DOCK_Y - 11            # über Symbol und Text, noch im Knopf (Fläche der aktiven Kachel)
SYMBOL_Y = DOCK_Y - 6           # im Symbol (18 px), über seinem Zeichen (▤, ✉ füllen die Mitte fast ganz)
# Zwischen den Kacheln und der Leiste (gemessen: Kacheln bis 735, Fokusrahmen 738 bis 740, Rand der Leiste 751): Hier
# lag die untere Kante jeder Tipp-Blase und jeder Bestätigung. Ohne sie nur Hintergrund, auch wenn Fokus oder
# Aufteilung wechseln (die Kacheln darüber ändern sich dann).
SPALT_Y = (DOCK_Y - 30, DOCK_Y - 20)       # Zeilen 741 bis 750; die schwebende Leiste beginnt bei DOCK_Y - 19
FARBEN = {"notizen": (255, 184, 0), "dateien": (22, 138, 255), "inbox": (48, 176, 199)}   # apps.py, „dunkel“
ARTEN = ("notizen", "dateien", "inbox")


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args[:1]] + [str(a) for a in args[1:3]] +
       [str(W), str(H)] + [str(a) for a in args[3:]], check_rc=True)


def ziehen(x1, y1, x2, y2, halten_ms=300):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), "ziehen", str(x1), str(y1), str(x2), str(y2), str(W), str(H),
        str(halten_ms)], check_rc=True)


def zeiger_halten(x, y, ms):
    """Zeiger hinbewegen und das Gerät ms lang behalten (läuft nebenher)."""
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "bewegen", str(x), str(y), str(W), str(H), str(ms)])


def zeile(y, raw=None):
    w, _h, raw = _pixels() if raw is None else raw
    return [tuple(raw[(y * w + x) * 3:(y * w + x) * 3 + 3]) for x in range(w)]


def nahe(p, f, toleranz=14):
    return max(abs(a - b) for a, b in zip(p, f)) <= toleranz


def laeufe(px, farbe, luecke=8):
    """[(von, bis)] zusammenhängender Pixel in der Farbe; das Zeichen im Symbol unterbricht sie (Lücke bis luecke)."""
    blass = tuple(int(round(c * .55)) for c in farbe)       # .kachel.woanders: Symbol mit opacity .55
    xs = [x for x, p in enumerate(px) if nahe(p, farbe) or nahe(p, blass, 10)]
    out = []
    for x in xs:
        if out and x - out[-1][1] <= luecke:
            out[-1][1] = x
        else:
            out.append([x, x])
    return [tuple(r) for r in out]


def symbole(raw=None):
    """{Art: x der Mitte ihres Symbols in der Fensterliste}: Lauf von 12 bis 22 px in der Farbe der App, gemessen über
    dem Zeichen im Symbol."""
    px = zeile(SYMBOL_Y, raw)
    out = {}
    for art, f in FARBEN.items():
        breit = [r for r in laeufe(px, f, luecke=2) if 12 <= r[1] - r[0] + 1 <= 22]
        if len(breit) == 1:
            out[art] = (breit[0][0] + breit[0][1]) // 2
    return out


def aufteilung_x(raw=None):
    """x der Mitte des Knopfs der Aufteilung: seine Felder tragen die Farben der Apps, schmal (bis 12 px), rechts der
    Fensterliste."""
    px = zeile(DOCK_Y, raw)
    sym = symbole(raw)
    rechts = max(sym.values()) + 12 if sym else 0
    schmal = sorted(r for f in FARBEN.values() for r in laeufe(px, f, luecke=1) if r[1] - r[0] + 1 <= 12
                    and r[0] > rechts)
    return (schmal[0][0] + schmal[-1][1]) // 2 if schmal else None


def reihenfolge(pos):
    return [a for a, _x in sorted(pos.items(), key=lambda kv: kv[1])]


def kennungen():
    return {t["art"]: k for k, t in tiles().items()}


def anders(a, b):
    return sum(1 for p, q in zip(a, b) if not nahe(p, q, 40))


def ueber_der_leiste():
    """Zahl der Pixel im Spalt über der Leiste, die nicht Hintergrund sind (0: keine Blase, kein Text)."""
    bg = tuple(int(state()["darstellung"]["bg"][i:i + 2], 16) for i in (1, 3, 5))
    w, _h, raw = _pixels()
    return sum(1 for i in range(SPALT_Y[0] * w * 3, SPALT_Y[1] * w * 3, 3) if not nahe(tuple(raw[i:i + 3]), bg, 40))


def main():
    print("Offene Fenster in der Leiste – Liste, Klick, Ziehen, ×, Menü der Aufteilungen (8.12.)")
    restart_service()
    ctl("layout", "columns", "--output", "HEADLESS-1")
    for art in ARTEN:
        ctl("befehl", "app.oeffnen", art)
    ok = wait_until(lambda: sorted(kennungen()) == sorted(ARTEN) and all(t["ready"] for t in tiles().values()), 30)
    check("Drei System-Kacheln offen (Notizen, Dateien, Inbox)", ok, tiles())
    if not ok:
        finish()
        return
    ids = kennungen()
    wait_painted()
    time.sleep(1.5)
    zeiger("bewegen", 640, 200)                  # Zeiger über den Kacheln: nichts in der Leiste hat Hover

    pos = wait_until(lambda: (lambda p: p if len(p) == 3 else None)(symbole()), 10) or symbole()
    check("Liste: drei Einträge mit der Farbe ihrer App", len(pos) == 3, pos)
    check("Liste: in der Reihenfolge der Felder", reihenfolge(pos) == list(ARTEN), pos)
    screenshot("leiste-fenster-liste")
    if len(pos) != 3:
        finish()
        return

    # Keine Texte über der Leiste: Zeiger ruht auf einem Eintrag (früher kam nach 0,6 s die Tipp-Blase)
    n0 = ueber_der_leiste()
    check("Spalt über der Leiste leer", n0 < 10, "%d Pixel" % n0)
    z = zeiger_halten(pos["notizen"], DOCK_Y, 2500)
    time.sleep(1.8)
    n = ueber_der_leiste()
    z.wait()
    check("Kein Tipp über der Leiste, wenn der Zeiger ruht", n < 10, "%d Pixel" % n)

    # Klick: holt die Kachel nach vorn (Fokus); die Einträge bleiben, wo sie sind (Platz fürs × hat jeder)
    zeiger("klick", pos["notizen"], DOCK_Y)
    check("Klick auf Notizen: Notizen hat den Fokus",
          wait_until(lambda: state()["focused_tile"] == ids["notizen"], 5), state()["focused_tile"])
    n = ueber_der_leiste()
    check("Keine Bestätigung über der Leiste nach dem Klick", n < 10, "%d Pixel" % n)
    zeiger("bewegen", 640, 200)
    time.sleep(0.8)
    pos1 = symbole()
    check("Einträge rücken beim Klick nicht", pos1 == pos, (pos, pos1))
    screenshot("leiste-fenster-klick")

    # Ziehen: Notizen auf Inbox tauscht die Plätze
    slots = {a: tiles()[k]["slot"] for a, k in ids.items()}
    pos = pos1 if len(pos1) == 3 else pos
    ziehen(pos["notizen"], DOCK_Y, pos["inbox"], DOCK_Y)
    getauscht = wait_until(lambda: (lambda t: t[ids["notizen"]]["slot"] == slots["inbox"] and
                                    t[ids["inbox"]]["slot"] == slots["notizen"])(tiles()), 5)
    check("Ziehen von Notizen auf Inbox: die beiden tauschen die Plätze", getauscht,
          {a: tiles()[k]["slot"] for a, k in ids.items()})
    check("Dateien bleibt, wo es war", tiles()[ids["dateien"]]["slot"] == slots["dateien"])
    zeiger("bewegen", 640, 200)
    pos2 = wait_until(lambda: (lambda p: p if reihenfolge(p) == ["inbox", "dateien", "notizen"] else None)(symbole()),
                      5) or symbole()
    check("Liste folgt: Inbox, Dateien, Notizen", reihenfolge(pos2) == ["inbox", "dateien", "notizen"], pos2)
    time.sleep(0.5)
    screenshot("leiste-fenster-getauscht")

    # Menü der Aufteilungen: Klick auf den Knopf öffnet es über der Leiste, der erste Eintrag liegt an derselben
    # Stelle (.layout-wahl: left -6 px, Rand 6 px) und ist die erste Aufteilung der Liste
    raw = _pixels()
    x = aufteilung_x(raw)
    check("Knopf der Aufteilung gefunden (Felder in den Farben der Apps)", x is not None, x)
    if x is not None:
        vorher = zeile(DOCK_Y, raw)
        zeiger("klick", x, DOCK_Y)
        time.sleep(0.6)
        nachher = zeile(DOCK_Y)
        rechts = anders(vorher[x + 40:x + 240], nachher[x + 40:x + 240])
        check("Menü offen: rechts neben dem Knopf liegen die Aufteilungen", rechts > 60, "%d Pixel anders" % rechts)
        screenshot("leiste-fenster-menue")
        erste = state()["layouts"][0]
        zeiger("klick", x, DOCK_Y)
        lay = wait_until(lambda: (lambda o: o if o == erste else None)(state()["outputs"][0]["layout"]), 5)
        check("Erster Eintrag im Menü setzt die Aufteilung %s" % erste, lay == erste, state()["outputs"][0]["layout"])
        n = ueber_der_leiste()
        check("Keine Bestätigung über der Leiste nach dem Wechsel", n < 10, "%d Pixel" % n)
        ctl("layout", "columns", "--output", "HEADLESS-1")
        time.sleep(1.0)

    # × der aktiven Kachel (Notizen, sie hat den Fokus): rechts in ihrem Eintrag; seine Fläche (aktiv) reicht über
    # Symbol und Text hinaus (Zeile OBEN_Y)
    pos3 = wait_until(lambda: (lambda p: p if len(p) == 3 else None)(symbole()), 5) or symbole()
    if "notizen" in pos3 and state()["focused_tile"] == ids["notizen"]:
        px = zeile(OBEN_Y)
        x0 = pos3["notizen"]
        flaeche = px[x0]
        ende = x0
        while ende + 1 < W and nahe(px[ende + 1], flaeche, 6):
            ende += 1
        check("Aktiver Eintrag hebt sich von der Leiste ab", flaeche != px[ende + 6], (flaeche, px[ende + 6]))
        zeiger("klick", ende - 4 - 10, DOCK_Y)              # .k-x: 20 px, rechts 4 px Rand
        zu = wait_until(lambda: ids["notizen"] not in tiles(), 8)
        check("× im Eintrag schließt Notizen", zu, sorted(kennungen()))
        check("Die anderen bleiben offen", sorted(kennungen()) == ["dateien", "inbox"], sorted(kennungen()))
        zeiger("bewegen", 640, 200)
        time.sleep(0.8)
        screenshot("leiste-fenster-geschlossen")
    else:
        check("Notizen aktiv für den Test des ×", False, (pos3, state()["focused_tile"]))
    info("Screenshots: artifacts/leiste-fenster-*.png")
    finish()


if __name__ == "__main__":
    main()
