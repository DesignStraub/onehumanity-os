#!/usr/bin/env python3
"""Leiste links und rechts (14.12., PLAN.md 3zd; cog-Patch 0021, Paket ab +onehumanity22). Als root in der VM (Profil
dev).

Einstellungen › Leiste › Position: auch links oder rechts. Unser cog legt die Leiste dann als Spalte an diesem Rand an
(ONEHUMANITY_COG_LEISTE_RAND=links|rechts, 64 px breit); ihre Seite ist um 440 px breiter für Menüs und Texte, ein
durchsichtiger Raum, in dem Klicks an die Fenster gehen, außer auf ein offenes Menü (leiste.raum). Geprüft:
- leiste.setzen rand=links: Die Leiste startet neu, mit dem Rand in der Umgebung; cog meldet „Eingabe links 64 px“.
- Die Kachel beginnt rechts neben der Leiste und reicht über die ganze Höhe; links steht die Leiste als Spalte.
- Der Raum neben der Leiste lässt Klicks durch: Ein Klick dort trifft die Kachel.
- Klick gleich beim Eintreten (cog-Patch 0022, +onehumanity23): Er trifft die Stelle, an der der Zeiger in die Kachel
  kam, nicht die, an der er zuletzt in ihr war; ebenso im Menü daneben (Zeiger aus der Kachel zurück, Klick).
- Rechtsklick auf das Bild des Desktops: Die Auswahl der Aufteilungen steht im Raum daneben. Ein Klick unter ihr trifft
  die Kachel (nur das Menü nimmt Klicks an), ein Klick auf „Hälften“ wählt sie.
- Aufteilung anpassen (Super+R): Name, Speichern und Abbrechen im Raum daneben; „Abbrechen“ lässt sich klicken
  (links und rechts).
- Ein/Aus: Das Menü steht im Raum daneben auf der Höhe des Knopfs, „Ausschalten“ am weitesten weg (nur angesehen, nie
  gedrückt); ein zweiter Klick auf den Knopf schließt es.
- „+“ aus der Leiste auf die rechte Hälfte der Kachel gezogen: Hälften, die Suche rechts; Esc: wieder Voll.
- Form „Volle Höhe“: die Leiste von oben bis unten.
- Rechts: dasselbe gespiegelt (Kachel links daneben, Menü links der Leiste, „Ausschalten“ links außen).
- Ausgeblendet (rechts): Kachel mit ganzer Breite; ruht der Zeiger am rechten Rand, kommt die Leiste; Zeiger weg: sie
  geht. Super+Enter holt sie mit der Tastatur, Esc: sie geht.
- Einstellungen › Leiste mit vier Positionen, Darstellung mit der Leiste rechts in der Vorschau (nur Bilder).
- Neustart des Daemons (wie nach dem Einschalten): Die Leiste startet gleich rechts, neue Kacheln liegen daneben.
- Zurück nach unten: Leiste und Kachel wie vorher.
Am Ende setzt der Test die Einstellungen der Leiste zurück.
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, cog_nr, ctl, finish, info, leiste_rand_von, leisten, log_von,  # noqa: E402
                 reports, restart_service, screenshot, start_probe_server, state, tasten, tiles, wait_painted,
                 wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
LEISTE_H = 52
LEISTE_B = 64                    # core.LEISTE_BREITE
SEITE = LEISTE_B + 440           # Breite der Seite: Leiste und Raum daneben (core.SEITEN_RAUM)
DOCK_X = 10 + 25                 # Mitte der schwebenden Leiste links: 10 px Luft zum Rand, 50 px breit
MINI_H = round(40 / ((W - LEISTE_B) / H))   # Höhe der Bilder der Desktops (shell.js miniMass, senkrecht 40 px breit)
GELB = (0xf6, 0xc5, 0x60)        # klick.html: oberes Viertel (#b)
GRUEN = (0x8f, 0xe0, 0x8a)       # unteres Viertel (#i)
GRAU = (0x3a, 0x3a, 0x3c)        # Leistenfarbe „Grau“: hebt die Leiste vom schwarzen Grund ab
LOG = "shell-HEADLESS-1"


def zeiger(*args):
    subprocess.run(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                    os.path.join(HERE, "zeiger.py")] + [str(a) for a in args], check=True)


def zeiger_pfad(*punkte):
    """Ein Gerät für den ganzen Weg (läuft nebenher); halten < 0: dort klicken, r600: dort rechts klicken."""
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


def klicks(vorher):
    return [r["click"].split()[0] for r in reports()[vorher:] if "click" in r]


def eingabe_zeilen(wo):
    breite = LEISTE_B if wo in ("links", "rechts") else LEISTE_H
    return log_von(LOG).count("Leiste: Eingabe %s %d px, versteckt 2 px" % (wo, breite))


def soll_kachel(wo, abstand):
    if wo == "links":
        return (LEISTE_B + abstand, abstand, W - LEISTE_B - 2 * abstand, H - 2 * abstand)
    if wo == "rechts":
        return (abstand, abstand, W - LEISTE_B - 2 * abstand, H - 2 * abstand)
    return (abstand, abstand, W - 2 * abstand, H - LEISTE_H - 2 * abstand)


def dock_x(wo):
    return DOCK_X if wo == "links" else W - 1 - DOCK_X


def dock(wo):
    """Oberer und unterer Rand der Leiste (Farbe „Grau“), in ihrer Mitte gemessen; (None, None) ohne Leiste."""
    w, h, raw = _pixels()
    ys = [y for y in range(h) if nah(pixel(raw, w, dock_x(wo), y), GRAU, 6)]
    return (min(ys), max(ys)) if len(ys) > 20 else (None, None)


def plus_y(oben):
    """Mitte von „+“ unter dem Bild des Desktops (helle Pixel des Zeichens in der Mitte der Leiste)."""
    w, _h, raw = _pixels()
    y0 = oben + 6 + MINI_H + 2
    ys = [y for y in range(y0, y0 + 30) if min(pixel(raw, w, DOCK_X, y)) > 140]
    return (ys[0] + ys[-1]) // 2 if ys else None


def rote(x0, x1, y0, y1):
    """x der roten Pixel („Ausschalten“, #ff6961 auf dunkler Leiste) im Rechteck."""
    w, _h, raw = _pixels()
    xs = []
    for y in range(max(0, y0), min(H, y1)):
        for x in range(max(0, x0), min(W, x1)):
            r, g, b = pixel(raw, w, x, y)
            if r > 200 and r - g > 100 and r - b > 100:
                xs.append(x)
    return xs


def raum(wo):
    """x-Bereich des Raums neben der Leiste (ohne die Leiste)."""
    return (LEISTE_B, SEITE) if wo == "links" else (W - SEITE, W - LEISTE_B)


def wechsel(wo, abstand):
    """leiste.setzen rand=wo: Die Leiste startet neu, mit diesem Rand; die Kachel liegt danach neben ihr."""
    alt = (leiste() or {}).get("pid")
    n = eingabe_zeilen(wo)
    rc, r = ctl("befehl", "leiste.setzen", "rand=" + wo)
    check("leiste.setzen rand=%s" % wo, rc == 0 and rand() == wo, r)
    neu = wait_until(lambda: (leiste() or {}).get("pid") not in (None, alt) and ausgabe().get("leiste_rand") == wo, 15)
    pid = (leiste() or {}).get("pid")
    check("  die Leiste startet neu, %s (Umgebung)" % wo, neu and leiste_rand_von(pid) == wo,
          (alt, pid, pid and leiste_rand_von(pid), ausgabe().get("leiste_rand")))
    check("  cog legt sie %s an (Log: Eingabe %s)" % (wo, wo), wait_until(lambda: eingabe_zeilen(wo) > n, 10),
          [z for z in log_von(LOG).splitlines() if "Leiste" in z][-3:])
    soll = soll_kachel(wo, abstand)
    check("  Kachel %s" % ("neben der Leiste, ganze Höhe" if wo in ("links", "rechts") else "über der Leiste"),
          wait_until(lambda: rect(kachel()) == soll, 5), (rect(kachel()), soll))
    wait_painted()
    time.sleep(1.5)


def main():
    print("Leiste links und rechts (Patch 0021)")
    stufe = cog_nr()
    check("unser cog mit Patch 0021 (+onehumanity22 oder neuer)", stufe >= 22, stufe)
    if stufe < 22:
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
    check("Standard: Leiste unten", rand() == "unten" and ausgabe().get("leiste_rand") == "unten",
          (rand(), ausgabe().get("leiste_rand")))
    rc, r = ctl("befehl", "leiste.setzen", "farbe=#3a3a3c")
    check("Leistenfarbe „Grau“ (für die Bilder des Tests)", rc == 0, r)

    # --- links -------------------------------------------------------------------------------------------------------
    wechsel("links", abstand)
    oben, unten = dock("links")
    check("  links die Leiste als Spalte (schwebend, in der Mitte der Höhe)", oben is not None and unten - oben > 200 and
          abs((oben + unten) // 2 - H // 2) < 40, (oben, unten))
    w, _h, raw = _pixels()
    check("  daneben die Kachel (im Raum der Seite der Leiste)", nah(pixel(raw, w, 300, 60), GELB) and
          nah(pixel(raw, w, 300, H - 60), GRUEN), (pixel(raw, w, 300, 60), pixel(raw, w, 300, H - 60)))
    screenshot("leiste-seite-1-links")
    n = len(reports())
    zeiger("klick", 300, 60, W, H)
    check("Klick in den Raum neben der Leiste trifft die Kachel", wait_until(lambda: "b" in klicks(n), 3), klicks(n))
    # Klick gleich beim Eintreten (cog-Patch 0022): vorher unten in der Kachel, dann aus der Leiste nach oben in die
    # Kachel, deren letzter Schritt erst hineinführt; danach keine Bewegung. Bis +onehumanity22 kam der Klick dort an,
    # wo der Zeiger zuletzt in der Kachel war (in der VM: unten, „i“).
    zeiger("klick", 640, H - 100, W, H)
    time.sleep(0.5)
    n = len(reports())
    z = zeiger_pfad((DOCK_X, 100, 300), (LEISTE_B + abstand + 4, 100, -400), (640, 400, 300))
    z.communicate(timeout=30)
    check("Klick gleich beim Eintreten in die Kachel trifft die Stelle (oben, nicht die letzte Lage unten)",
          wait_until(lambda: "b" in klicks(n), 3) and "i" not in klicks(n), klicks(n))

    if oben is not None:
        # Auswahl der Aufteilungen: Rechtsklick auf das Bild des Desktops (oben in der Leiste)
        y_bild = oben + 6 + MINI_H // 2
        haelften = list(state()["layouts"]).index("halves")
        x_haelften = 10 + 50 + 8 + 6 + haelften * 44 + 21      # Menü 8 px neben der Leiste (50 px ab x 10), Rand 6
        n = len(reports())
        z = zeiger_pfad((DOCK_X, y_bild, "r900"), (300, H - 60, -400), (x_haelften, y_bild, -800), (640, 400, 300))
        angekommen(z)
        time.sleep(0.4)
        screenshot("leiste-seite-2-aufteilungen")
        z.communicate(timeout=30)
        check("Auswahl der Aufteilungen daneben: ein Klick unter ihr trifft die Kachel", "i" in klicks(n), klicks(n))
        check("  ein Klick auf „Hälften“ wählt sie", wait_until(lambda: ausgabe().get("layout") == "halves", 3),
              (ausgabe().get("layout"), x_haelften, y_bild))

    anpassen("links", abstand, "leiste-seite-3-anpassen")
    energie_menue("links")

    # „+“ aus der Leiste auf die rechte Hälfte der Kachel ziehen (PLAN.md 3z): Die Leiste bekommt die Bewegungen auch
    # außerhalb ihrer Seite; losgelassen teilt sich das Feld, die Suche liegt rechts. Esc: wieder Voll.
    oben, _unten = dock("links")
    yp = plus_y(oben) if oben is not None else None
    check("„+“ in der Leiste links gefunden", yp is not None, (oben, yp))
    if yp is not None:
        z = zeiger_pfad((DOCK_X, yp, "d300"), (1100, 400, 1500), (1100, 400, "u300"), (640, 400, 300))
        z.communicate(timeout=30)
        ok = wait_until(lambda: state().get("suche_offen") and ausgabe().get("layout") == "halves", 5)
        r = rect(kachel())
        check("„+“ auf die rechte Hälfte gezogen: Hälften, die Kachel links, die Suche rechts",
              ok and r is not None and r[0] == LEISTE_B + abstand and r[2] < (W - LEISTE_B) // 2,
              (state().get("suche_offen"), ausgabe().get("layout"), r))
        time.sleep(0.6)
        screenshot("leiste-seite-4a-plus-gezogen")
        tasten("-k", "Escape")
        check("  Esc: wieder Voll, die Kachel neben der Leiste", wait_until(
            lambda: not state().get("suche_offen") and ausgabe().get("layout") == "full" and
            rect(kachel()) == soll_kachel("links", abstand), 5), (ausgabe().get("layout"), rect(kachel())))
        time.sleep(0.5)

    rc, r = ctl("befehl", "leiste.setzen", "form=breit")
    time.sleep(1.5)
    w, _h, raw = _pixels()
    check("Form „Volle Höhe“ links: die Leiste von oben bis unten", rc == 0 and
          nah(pixel(raw, w, 32, 4), GRAU, 6) and nah(pixel(raw, w, 32, H - 5), GRAU, 6),
          (r, pixel(raw, w, 32, 4), pixel(raw, w, 32, H - 5)))
    check("  die Kachel bleibt daneben", rect(kachel()) == soll_kachel("links", abstand), rect(kachel()))
    screenshot("leiste-seite-4-breit")
    ctl("befehl", "leiste.setzen", "form=schwebend")
    time.sleep(1.0)

    # --- rechts ------------------------------------------------------------------------------------------------------
    wechsel("rechts", abstand)
    oben, unten = dock("rechts")
    check("  rechts die Leiste als Spalte", oben is not None and unten - oben > 200, (oben, unten))
    w, _h, raw = _pixels()
    check("  daneben die Kachel", nah(pixel(raw, w, W - 300, 60), GELB), pixel(raw, w, W - 300, 60))
    screenshot("leiste-seite-5-rechts")
    n = len(reports())
    zeiger("klick", W - 300, 60, W, H)
    check("Klick in den Raum neben der Leiste trifft die Kachel", wait_until(lambda: "b" in klicks(n), 3), klicks(n))
    anpassen("rechts", abstand, "leiste-seite-5b-anpassen-rechts")
    energie_menue("rechts")

    # --- ausgeblendet (rechts) ---------------------------------------------------------------------------------------
    rc, r = ctl("befehl", "leiste.setzen", "ausblenden=an")
    check("ausblenden (leiste.setzen ausblenden=an)", rc == 0, r)
    check("  Kachel mit ganzer Breite", wait_until(lambda: rect(kachel()) == (abstand, abstand, W - 2 * abstand,
                                                                              H - 2 * abstand), 5), rect(kachel()))
    zeiger("bewegen", 640, 400, W, H, 300)
    check("  die Leiste geht (der Zeiger ist nicht auf ihr)",
          wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 4), ausgabe().get("leiste_sichtbar"))
    check("  rechts ist die Kachel zu sehen", wait_until(lambda: dock("rechts") == (None, None), 3), dock("rechts"))
    z = zeiger_pfad((W - 1, 400, 1800), (640, 400, 2500))
    t_an = angekommen(z)
    da = wait_until(lambda: ausgabe().get("leiste_sichtbar") is True, 3)
    dauer = time.monotonic() - t_an if t_an else None
    check("Zeiger ruht am rechten Rand: die Leiste kommt", da, ausgabe().get("leiste_sichtbar"))
    check("  nach einer Pause (nicht beim Vorbeifahren)", dauer is not None and 0.4 <= dauer <= 2.0,
          dauer and round(dauer, 2))
    time.sleep(0.5)
    check("  zu sehen", dock("rechts")[0] is not None)
    screenshot("leiste-seite-6-geholt")
    angekommen(z)
    check("Zeiger weg: die Leiste geht wieder", wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 4))
    z.communicate(timeout=30)
    tasten("-M", "logo", "-k", "Return", "-m", "logo")
    check("Super+Enter: die Leiste kommt mit der Tastatur",
          wait_until(lambda: ausgabe().get("leiste_sichtbar") is True, 3))
    time.sleep(0.6)
    check("  rechts zu sehen", dock("rechts")[0] is not None)
    tasten("-k", "Escape")
    check("Esc: sie geht wieder", wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 4))
    rc, r = ctl("befehl", "leiste.setzen", "ausblenden=aus")
    check("wieder angeheftet", rc == 0 and wait_until(lambda: rect(kachel()) == soll_kachel("rechts", abstand), 5),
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
        screenshot("leiste-seite-7-einstellungen")
        ctl("befehl", "einstellungen.oeffnen", "bereich=darstellung")
        time.sleep(1.5)
        screenshot("leiste-seite-7b-darstellung")
        info("Wahl „Position“ (vier Ränder) und Vorschau in Darstellung nur im Bild geprüft")
        for tid in set(tiles()) - vorher:
            ctl("close", tid)
    ctl("layout", "full", "--output", "HEADLESS-1")
    wait_until(lambda: (rect(kachel()) or (0, 0, 0, 0))[2] > W - 200, 5)

    # --- Neustart des Daemons: die Leiste kommt gleich rechts -------------------------------------------------------
    restart_service()                                   # räumt Kacheln und Logs, die Einstellungen bleiben
    pid = (leiste() or {}).get("pid")
    check("Neustart des Daemons: die Leiste startet gleich rechts", rand() == "rechts" and wait_until(
        lambda: ausgabe().get("leiste_rand") == "rechts" and eingabe_zeilen("rechts") >= 1, 10) and
        leiste_rand_von(pid) == "rechts" and eingabe_zeilen("unten") == 0,
        (rand(), ausgabe().get("leiste_rand"), pid and leiste_rand_von(pid), eingabe_zeilen("unten")))
    ctl("layout", "full", "--output", "HEADLESS-1")
    ctl("open", TEST + "/klick.html")
    check("  neue Kachel neben der Leiste", wait_until(lambda: rect(kachel()) == soll_kachel("rechts", abstand), 15),
          rect(kachel()))
    wait_painted()
    time.sleep(1.0)

    # --- zurück nach unten -------------------------------------------------------------------------------------------
    wechsel("unten", abstand)
    w, _h, raw = _pixels()
    check("  rechts wieder die Kachel", nah(pixel(raw, w, W - 30, 60), GELB), pixel(raw, w, W - 30, 60))
    screenshot("leiste-seite-8-wieder-unten")


def anpassen(wo, abstand, bild):
    """Aufteilung anpassen (Super+R): Name, Speichern und Abbrechen stehen mittig im Raum neben der Leiste (links: ab
    ihrem rechten Rand, rechts: bis an ihren linken); ein Klick auf „Abbrechen“ dort beendet es."""
    ctl("layout", "halves", "--output", "HEADLESS-1")
    time.sleep(0.5)
    tasten("-M", "logo", "-k", "r", "-m", "logo")
    an = wait_until(lambda: bool(state().get("anpassen")), 3)
    check("Super+R (%s): Anpassen läuft" % wo, an, state().get("anpassen"))
    if an:
        time.sleep(1.0)
        screenshot(bild)
        w, _h, raw = _pixels()
        y = H // 2 - 11                                # im Knopf „Speichern“, über seiner Schrift
        x0, x1 = raum(wo)
        hell = [x for x in range(x0, x1) if min(pixel(raw, w, x, y)) >= 225]
        laeufe = []
        for x in hell:
            if laeufe and laeufe[-1][1] == x - 1:
                laeufe[-1][1] = x
            else:
                laeufe.append([x, x])
        speichern = max(laeufe, key=lambda r: r[1] - r[0]) if laeufe else None
        check("  „Speichern“ im Raum neben der Leiste", speichern is not None and speichern[1] - speichern[0] > 40,
              (speichern, (x0, x1)))
        if speichern:
            zeiger("klick", speichern[1] + 6 + 40, H // 2, W, H)
        check("  „Abbrechen“ lässt sich klicken", wait_until(lambda: not state().get("anpassen"), 3),
              (speichern, state().get("anpassen")))
        if state().get("anpassen"):
            ctl("befehl", "aufteilung.abbrechen")
    ctl("layout", "full", "--output", "HEADLESS-1")
    wait_until(lambda: rect(kachel()) == soll_kachel(wo, abstand), 5)
    time.sleep(1.0)


def energie_menue(wo):
    """Ein/Aus (unten in der Leiste): Das Menü steht im Raum daneben auf der Höhe des Knopfs, „Ausschalten“ am
    weitesten weg; ein zweiter Klick auf den Knopf schließt es. Gedrückt wird keiner seiner Einträge."""
    oben, unten = dock(wo)
    if oben is None:
        check("Ein/Aus %s: Leiste gefunden" % wo, False)
        return
    y = unten - 6 - 14                                  # Mitte des letzten Elements (Ein/Aus)
    x0, x1 = raum(wo)
    check("Ein/Aus %s: vorher nichts Rotes daneben" % wo, not rote(x0, x1, y - 14, y + 14))
    zeiger("klick", dock_x(wo), y, W, H)
    xs = []

    def offen():
        xs[:] = rote(x0, x1, y - 14, y + 14)
        return len(xs) > 20
    wait_until(offen, 3, 0.2)
    screenshot("leiste-seite-energie-%s" % wo)
    weit = (min(xs) > x0 + 150) if wo == "links" else (max(xs) < x1 - 150)
    check("  das Menü daneben, auf der Höhe des Knopfs, „Ausschalten“ am weitesten weg", len(xs) > 20 and weit,
          (len(xs), xs and (min(xs), max(xs)), (x0, x1), y))
    time.sleep(0.8)                                     # Klicks in den ersten 450 ms zählen nicht (SPERRE_MS)
    zeiger("klick", dock_x(wo), y, W, H)
    check("  ein zweiter Klick auf den Knopf schließt es", wait_until(lambda: not rote(x0, x1, y - 14, y + 14), 3))
    zeiger("bewegen", 640, 400, W, H, 300)


if __name__ == "__main__":
    main()
