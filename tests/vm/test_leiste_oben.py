#!/usr/bin/env python3
"""Leiste oben (11.12., PLAN.md 3y; cog-Patch 0020, Paket ab +onehumanity20). Als root in der VM (Profil dev).

Einstellungen › Leiste › Position: unten (Standard) oder oben. Oben verankert unser cog die Leiste am oberen Rand
(ONEHUMANITY_COG_LEISTE_RAND=oben), ihre Eingabe zählt von oben, die Kacheln beginnen unter ihr. Geprüft:
- leiste.setzen rand=oben: Die Leiste startet neu, mit dem Rand in der Umgebung; cog meldet „Eingabe oben“.
- Die Kachel beginnt unter der Leiste (und dem Abstand) und reicht bis unten; oben ist die Leiste zu sehen.
- Klicks in die Leiste oben: Rechtsklick auf das Bild des Desktops, dann „Hälften“ im Menü.
- Der Raum unter der Leiste (Patch 0009, unten liegt er über ihr) lässt Klicks durch: Klick trifft die Kachel.
- Der Griff der Kopfleiste liegt zwischen Leiste und Kachel: Ruht der Zeiger darauf, zeigt cog die Kopfleiste.
- Ausgeblendet: Kachel mit ganzer Höhe; ruht der Zeiger am oberen Rand, kommt die Leiste (nicht beim Vorbeifahren),
  obwohl über der Kachel auch der Griff der Kopfleiste liegt (der Kern lässt ihr dort den Streifen frei). Geholt
  liegt kein Griff über ihr (Bild: über der Mitte der Leiste nur ihr Grund). Zeiger weg: sie geht. Super+Enter holt
  sie mit der Tastatur, Esc lässt sie gehen.
- Form „Volle Breite“ oben: über die ganze Breite, die Kachel bleibt darunter.
- Einstellungen › Leiste zeigt die Wahl „Position“, Darstellung die Leiste oben in der Vorschau (nur Bilder).
- Neustart des Daemons (wie nach dem Einschalten): Die Leiste startet gleich oben, neue Kacheln liegen darunter.
- Zurück nach unten: Leiste und Kachel wie vorher.
Am Ende setzt der Test die Einstellungen der Leiste zurück.
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, cog_nr, ctl, fenster_rgb, finish, info, laeufe, leiste_rand_von,  # noqa: E402
                 leisten, log_von, menue_eintrag_x, reports, restart_service, screenshot, sh, start_probe_server,
                 state, tasten, tiles, wait_painted, wait_until, wayland_display, zeile)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
LEISTE_H = 52
DOCK_Y = 10 + 19                # Mitte der Form „schwebend“ oben: 10 px Luft zum Rand, 38 px hoch
GELB = (0xf6, 0xc5, 0x60)       # klick.html: oberes Viertel (#b)
GRUEN = (0x8f, 0xe0, 0x8a)      # unteres Viertel (#i)
LOG = "shell-HEADLESS-1"


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args], check_rc=True)


def zeiger_pfad(*punkte):
    """Ein Gerät für den ganzen Weg (läuft nebenher); halten < 0: dort klicken. angekommen(z): Zeit der Ankunft."""
    args = [str(v) for p in punkte for v in p]
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "pfad", str(W), str(H)] + args,
                            stdout=subprocess.PIPE, universal_newlines=True)


def angekommen(z):
    t = z.stdout.readline().split()
    return float(t[3]) if len(t) == 4 and t[0] == "an" else None


def ausgabe():
    return (state().get("outputs") or [{}])[0]


def rand():
    return (state().get("leiste") or {}).get("rand")


def leiste():
    return next(iter(leisten()), None)


def kachel():
    return next((t for t in tiles().values() if t["url"].endswith("/klick.html")), None)


def rect(t):
    r = t["rect"] if t else None
    return (r["x"], r["y"], r["w"], r["h"]) if r else None


def pixel(raw, w, x, y):
    i = (y * w + x) * 3
    return raw[i], raw[i + 1], raw[i + 2]


def nah(a, b, d=12):
    return max(abs(x - y) for x, y in zip(a, b)) <= d


def zeile_ist(y, farbe):
    """Ist in Höhe y über die ganze Breite (bis auf den Rand) diese Farbe zu sehen?"""
    w, _h, raw = _pixels()
    return all(nah(pixel(raw, w, x, y), farbe) for x in range(40, W - 40, 40))


def leiste_raender(bg, y=DOCK_Y):
    """Ränder der Leiste in Höhe y: erste und letzte Stelle, die anders ist als der Grund (bg)."""
    w, _h, raw = _pixels()
    xs = [x for x in range(0, W) if not nah(pixel(raw, w, x, y), bg, 5)]
    return (min(xs), max(xs)) if xs else (None, None)


def bild_links(farbe):
    """Linke Kante der Bilder der Desktops in der Leiste oben, wie lib.bilder_links (dort für die Leiste unten)."""
    raw = _pixels()
    xs = [r[0] for y in (DOCK_Y - 8, DOCK_Y + 8) for r in laeufe(zeile(y, raw), farbe) if 5 <= r[1] - r[0] + 1 <= 60]
    return min(xs) - 3 if xs else None


def klicks(vorher):
    return [r["click"].split()[0] for r in reports()[vorher:] if "click" in r]


def kopf(key):
    return [z for z in log_von(key).splitlines() if "(Patch 0018)" in z]


def eingabe_zeilen(wo):
    return log_von(LOG).count("Leiste: Eingabe %s %d px, versteckt 2 px" % (wo, LEISTE_H))


def wechsel(wo, abstand):
    """leiste.setzen rand=wo: Die Leiste startet neu, mit diesem Rand; die Kachel liegt danach neben ihr."""
    alt = (leiste() or {}).get("pid")
    n = eingabe_zeilen(wo)
    t0 = time.monotonic()
    rc, r = ctl("befehl", "leiste.setzen", "rand=" + wo)
    check("leiste.setzen rand=%s" % wo, rc == 0 and rand() == wo, r)
    neu = wait_until(lambda: (leiste() or {}).get("pid") not in (None, alt) and
                     ausgabe().get("leiste_oben") is (wo == "oben"), 15)
    pid = (leiste() or {}).get("pid")
    check("  die Leiste startet neu, %s (Umgebung)" % wo, neu and leiste_rand_von(pid) == wo,
          (alt, pid, pid and leiste_rand_von(pid), ausgabe().get("leiste_oben")))
    check("  cog legt sie %s an (Log: Eingabe %s)" % (wo, wo), wait_until(lambda: eingabe_zeilen(wo) > n, 10),
          [z for z in log_von(LOG).splitlines() if "Leiste:" in z][-3:])
    bg = tuple(int(state()["darstellung"]["bg"][i:i + 2], 16) for i in (1, 3, 5))

    def schwebend_da():                                  # die Leiste in der Mitte, daneben der Grund (keine Kachel)
        links, rechts = leiste_raender(bg, DOCK_Y if wo == "oben" else H - DOCK_Y)
        return links is not None and links > 100 and rechts < W - 100
    da = wait_until(schwebend_da, 10, 0.1)
    info("neue Leiste %s zu sehen nach %.1f s (gemessen mit Bildschirmfotos, grob)" %
         (wo, time.monotonic() - t0) if da else "neue Leiste %s nach 10 s nicht zu sehen" % wo)
    y = LEISTE_H + abstand if wo == "oben" else abstand
    soll = (abstand, y, W - 2 * abstand, H - LEISTE_H - 2 * abstand)
    check("  Kachel %s" % ("unter der Leiste, bis unten" if wo == "oben" else "oben, über der Leiste"),
          wait_until(lambda: rect(kachel()) == soll, 5), (rect(kachel()), soll))
    wait_painted()
    time.sleep(1.0)


def main():
    print("Leiste oben (Patch 0020)")
    stufe = cog_nr()
    check("unser cog mit Patch 0020 (+onehumanity20 oder neuer)", stufe >= 20, stufe)
    if stufe < 20:
        finish()
        return
    start_probe_server()
    ctl("befehl", "leiste.zuruecksetzen")
    restart_service()
    try:
        pruefen()
    finally:
        ctl("befehl", "leiste.zuruecksetzen")
        restart_service()
    finish()


def pruefen():
    ctl("layout", "full", "--output", "HEADLESS-1")
    ctl("open", TEST + "/klick.html")
    check("Kachel offen", wait_until(lambda: kachel() and kachel()["visible"], 15))
    wait_painted()
    time.sleep(1.0)
    abstand = state()["darstellung"]["abstand"]
    check("Standard: Leiste unten", rand() == "unten" and ausgabe().get("leiste_oben") is False,
          (rand(), ausgabe().get("leiste_oben")))
    check("  Kachel oben, über der Leiste", rect(kachel()) == (abstand, abstand, W - 2 * abstand,
                                                                H - LEISTE_H - 2 * abstand), rect(kachel()))

    # --- nach oben ---------------------------------------------------------------------------------------------------
    wechsel("oben", abstand)
    check("  unten ist die Kachel zu sehen (dort war die Leiste)", zeile_ist(H - abstand - 20, GRUEN))
    bg = tuple(int(state()["darstellung"]["bg"][i:i + 2], 16) for i in (1, 3, 5))
    links, rechts = leiste_raender(bg)
    check("  oben die Leiste (schwebend, in der Mitte)", links is not None and rechts - links > 300 and
          abs((links + rechts) // 2 - W // 2) < 40, (links, rechts))
    screenshot("leiste-oben-1")
    rc, r = ctl("befehl", "leiste.setzen", "form=breit")
    time.sleep(1.5)
    l2, r2 = leiste_raender(bg)
    check("Form „Volle Breite“ oben: Elemente vom linken bis zum rechten Rand", rc == 0 and l2 is not None and
          l2 < 40 and r2 > W - 40, (r, l2, r2))
    check("  die Kachel bleibt unter der Leiste", rect(kachel()) == (abstand, LEISTE_H + abstand, W - 2 * abstand,
                                                                      H - LEISTE_H - 2 * abstand), rect(kachel()))
    screenshot("leiste-oben-1b-breit")
    ctl("befehl", "leiste.setzen", "form=schwebend")
    time.sleep(1.5)

    # --- Klicks in die Leiste oben -----------------------------------------------------------------------------------
    lay = bild_links(fenster_rgb(kachel()["id"]))
    check("  Bild des Desktops in der Leiste oben gefunden", lay is not None and links < lay < rechts,
          (links, lay, rechts))
    if lay is not None:
        haelften = list(state()["layouts"]).index("halves")
        z = zeiger_pfad((lay + 20, DOCK_Y, "r600"), (menue_eintrag_x(lay, haelften), DOCK_Y, -600), (640, 400, 300))
        z.communicate(timeout=30)
        check("Klick in die Leiste oben: Rechtsklick auf das Bild, dann „Hälften“ im Menü",
              wait_until(lambda: ausgabe().get("layout") == "halves", 3), ausgabe().get("layout"))
        ctl("layout", "full", "--output", "HEADLESS-1")
        wait_until(lambda: (rect(kachel()) or (0, 0, 0, 0))[2] > W - 100, 5)
        time.sleep(0.5)

    # --- Raum unter der Leiste lässt Klicks durch ---------------------------------------------------------------------
    n = len(reports())
    y = LEISTE_H + abstand + 16                       # in der Fläche der Leiste (52 + 40 px), schon in der Kachel
    zeiger("klick", 640, y, W, H)
    check("Klick unter der Leiste (im Raum ihrer Fläche) trifft die Kachel", wait_until(lambda: "b" in klicks(n), 3),
          (y, klicks(n)))

    # --- Griff der Kopfleiste zwischen Leiste und Kachel ------------------------------------------------------------
    key = "tile-" + kachel()["id"]
    v = len(kopf(key))
    z = zeiger_pfad((640, LEISTE_H + abstand // 2, 2000), (640, 400, 300))
    an = wait_until(lambda: any("Kopfleiste an" in k for k in kopf(key)[v:]), 5)
    z.communicate(timeout=30)
    check("Griff unter der Leiste: Ruht der Zeiger darauf, zeigt cog die Kopfleiste", an, kopf(key)[v:])

    # --- ausgeblendet ------------------------------------------------------------------------------------------------
    rc, r = ctl("befehl", "leiste.setzen", "ausblenden=an")
    check("ausblenden (leiste.setzen ausblenden=an)", rc == 0, r)
    check("  Kachel mit ganzer Höhe", wait_until(lambda: rect(kachel()) == (abstand, abstand, W - 2 * abstand,
                                                                            H - 2 * abstand), 5), rect(kachel()))
    zeiger("bewegen", 640, 400, W, H, 300)
    check("  die Leiste geht (der Zeiger ist nicht auf ihr)",
          wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 4), ausgabe().get("leiste_sichtbar"))
    check("  oben ist die Kachel zu sehen", wait_until(lambda: zeile_ist(DOCK_Y, GELB), 3))
    screenshot("leiste-oben-2-verborgen")
    am_rand = [(x, 0, 0) for x in (100, 350, 600, 850, 1100)]
    z = zeiger_pfad(*(am_rand + [(900, 0, 1800), (640, 400, 2500)]))
    for _ in am_rand:
        angekommen(z)
    check("am oberen Rand entlang: die Leiste kommt nicht", ausgabe().get("leiste_sichtbar") is False)
    t_an = angekommen(z)
    da = wait_until(lambda: ausgabe().get("leiste_sichtbar") is True, 3)
    dauer = time.monotonic() - t_an if t_an else None
    check("Zeiger ruht am oberen Rand: die Leiste kommt (trotz Griff der Kopfleiste über der Kachel)", da,
          ausgabe().get("leiste_sichtbar"))
    check("  nach einer Pause (nicht beim Vorbeifahren)", dauer is not None and 0.4 <= dauer <= 2.0,
          dauer and round(dauer, 2))
    time.sleep(0.5)
    check("  zu sehen", not zeile_ist(DOCK_Y, GELB))
    w, _h, raw = _pixels()
    grund = pixel(raw, w, W // 2 - 60, 5)              # neben dem Griff, über der Leiste: Grund im Abstand
    pille = pixel(raw, w, W // 2, 5)                   # Mitte des Griffs (wäre er da: grau, y 4 bis 7)
    check("  kein Griff der Kopfleiste über der geholten Leiste", nah(pille, grund, 20), (pille, grund))
    screenshot("leiste-oben-3-geholt")
    angekommen(z)
    check("Zeiger weg: die Leiste geht wieder", wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 4))
    z.communicate(timeout=30)
    tasten("-M", "logo", "-k", "Return", "-m", "logo")
    check("Super+Enter: die Leiste kommt mit der Tastatur",
          wait_until(lambda: ausgabe().get("leiste_sichtbar") is True, 3))
    time.sleep(0.6)
    check("  oben zu sehen", not zeile_ist(DOCK_Y, GELB))
    tasten("-k", "Escape")
    check("Esc: sie geht wieder", wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 4))
    rc, r = ctl("befehl", "leiste.setzen", "ausblenden=aus")
    check("wieder angeheftet", rc == 0 and wait_until(
        lambda: rect(kachel()) == (abstand, LEISTE_H + abstand, W - 2 * abstand, H - LEISTE_H - 2 * abstand), 5),
        (r, rect(kachel())))

    # --- Einstellungen › Leiste (in der freien Hälfte; die Kachel bleibt) ----------------------------------------
    ctl("layout", "halves", "--output", "HEADLESS-1")
    vorher = set(tiles())
    rc, r = ctl("befehl", "einstellungen.oeffnen", "bereich=leiste")
    neu = wait_until(lambda: set(tiles()) - vorher, 10)
    check("Einstellungen › Leiste offen", rc == 0 and neu and kachel() is not None, r)
    if neu:
        wait_painted()
        time.sleep(1.5)
        screenshot("leiste-oben-4-einstellungen")
        ctl("befehl", "einstellungen.oeffnen", "bereich=darstellung")
        time.sleep(1.5)
        screenshot("leiste-oben-4b-darstellung")
        info("Wahl „Position“ und Vorschau in Darstellung nur im Bild geprüft")
        for tid in set(tiles()) - vorher:
            ctl("close", tid)
    ctl("layout", "full", "--output", "HEADLESS-1")
    wait_until(lambda: (rect(kachel()) or (0, 0, 0, 0))[2] > W - 100, 5)

    # --- Neustart des Daemons (wie nach dem Einschalten): die Leiste kommt gleich oben --------------------------------
    restart_service()                                   # räumt Kacheln und Logs, die Einstellungen bleiben
    pid = (leiste() or {}).get("pid")
    check("Neustart des Daemons: die Leiste startet gleich oben", rand() == "oben" and wait_until(
        lambda: ausgabe().get("leiste_oben") is True and eingabe_zeilen("oben") >= 1, 10) and
        leiste_rand_von(pid) == "oben" and eingabe_zeilen("unten") == 0,
        (rand(), ausgabe().get("leiste_oben"), pid and leiste_rand_von(pid), eingabe_zeilen("unten")))
    ctl("layout", "full", "--output", "HEADLESS-1")
    ctl("open", TEST + "/klick.html")
    check("  neue Kachel unter der Leiste", wait_until(lambda: rect(kachel()) == (
        abstand, LEISTE_H + abstand, W - 2 * abstand, H - LEISTE_H - 2 * abstand), 15), rect(kachel()))
    wait_painted()
    time.sleep(1.0)

    # --- zurück nach unten -------------------------------------------------------------------------------------------
    wechsel("unten", abstand)
    check("  unten wieder die Leiste, oben die Kachel", not zeile_ist(H - 10 - 19, GRUEN) and zeile_ist(DOCK_Y, GELB))
    screenshot("leiste-oben-5-wieder-unten")


if __name__ == "__main__":
    main()
