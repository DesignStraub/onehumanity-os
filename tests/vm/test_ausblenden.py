#!/usr/bin/env python3
"""Leiste ausblenden (7.12., PLAN 3l; cog-Patch 0009, Paket ab +onehumanity9). Als root in der VM (Profil dev).

Mit „Leiste automatisch ausblenden“ (Knopf Anheften in der Leiste, Einstellungen) haben die Kacheln die ganze Höhe.
Die Leiste liegt über ihnen und gleitet weg, wenn der Zeiger sie verlässt; verborgen nimmt nur ein Streifen von 2 px am
unteren Rand den Zeiger an. Ruht er dort, kommt sie wieder. Geprüft:
- Klick auf Anheften: Kachel mit ganzer Höhe; die Leiste geht, sobald der Zeiger weg ist (der Klick gab ihr den
  Fokus; der hält sie nicht, nur ein Fokus von der Tastatur).
- Verborgen: unten ist die Kachel zu sehen, ein Klick dort (wo sonst die Leiste ist) trifft die Kachel.
- Zeiger ruht am unteren Rand: die Leiste kommt, nicht schon beim Vorbeifahren.
- Der Raum über der Leiste lässt Klicks durch (Klick trifft die Kachel), obwohl die Leiste über den Fenstern liegt.
- Zeiger weg: sie geht wieder. Super+Enter holt sie mit der Tastatur, Esc lässt sie gehen.
- Rechtsklick auf die Desktops im Kleinen, dann „Hälften“ im Menü (Bild und Menü werden neu gezeichnet), Zeiger
  gleich weg: sie geht trotzdem (WebKit meldet das Verlassen dann nicht; die Seite merkt es an :hover).
- Gesperrt kommt sie nicht über die Sperr-Seite (Zeiger am Rand, Super+Enter).
- Wieder angeheftet: über der Leiste Platz, die Kachel endet über ihr.
"""
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, bilder_links, check, ctl, felder_im_bild, fenster_rgb, finish, info,  # noqa: E402
                 menue_eintrag_x, reports, restart_service, screenshot, sh, start_probe_server, state, tasten,
                 tiles, wait_painted, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
LEISTE_H = 52
DOCK_Y = H - 10 - 19            # Mitte der Form "schwebend"
GRUEN = (0x8f, 0xe0, 0x8a)      # klick.html: unteres Viertel (#i)
PW = "ausblendtest"             # nur für diesen Test; wird am Ende wieder entfernt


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


def cog_stufe():
    _rc, v, _e = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity([0-9]+)\Z", v.strip())
    return int(m.group(1)) if m else 0


def ausgabe():
    return (state().get("outputs") or [{}])[0]


def kachel():
    return next((t for t in tiles().values() if t["url"].endswith("/klick.html")), None)


def rect(t):
    r = t["rect"] if t else None
    return (r["x"], r["y"], r["w"], r["h"]) if r else None


def unterkante():
    """Unterer Rand der Kachel (y + h); darunter liegen der Abstand und, angeheftet, die Leiste."""
    r = rect(kachel())
    return r[1] + r[3] if r else None


def pixel(raw, w, x, y):
    i = (y * w + x) * 3
    return raw[i], raw[i + 1], raw[i + 2]


def nah(a, b, d=12):
    return max(abs(x - y) for x, y in zip(a, b)) <= d


def unten_gruen():
    """Ist unten (Höhe der Leiste) über die ganze Breite die Kachel zu sehen (keine Leiste)?"""
    w, _h, raw = _pixels()
    return all(nah(pixel(raw, w, x, DOCK_Y), GRUEN) for x in range(40, W - 40, 40))


def unten():
    w, h, raw = _pixels()
    return raw[(h - LEISTE_H) * w * 3:h * w * 3]


def anders(a, b):
    n = min(len(a), len(b)) // 3
    return sum(1 for i in range(0, n * 3, 3) if a[i:i + 3] != b[i:i + 3]) / float(n or 1)


def klicks(vorher):
    return [r["click"].split()[0] for r in reports()[vorher:] if "click" in r]


def leiste_raender(bg):
    """Ränder der angehefteten Leiste in Höhe DOCK_Y: erste und letzte Stelle, die anders ist als der Grund (bg)."""
    w, _h, raw = _pixels()
    xs = [x for x in range(0, W) if not nah(pixel(raw, w, x, DOCK_Y), bg, 5)]
    return (min(xs), max(xs)) if xs else (None, None)


def main():
    print("Leiste ausblenden (Patch 0009)")
    stufe = cog_stufe()
    check("unser cog mit Patch 0009 (+onehumanity9 oder neuer)", stufe >= 9, stufe)
    start_probe_server()
    restart_service()
    ctl("layout", "full", "--output", "HEADLESS-1")
    ctl("open", TEST + "/klick.html")
    check("Kachel offen", wait_until(lambda: kachel() and kachel()["visible"], 15))
    wait_painted()
    time.sleep(1.0)
    o = ausgabe()
    check("Leiste mit Raum und Ausblenden (outputs[].leiste_plus)", o.get("leiste_plus") is True, o.get("leiste_plus"))
    abstand = state()["darstellung"]["abstand"]
    check("angeheftet: Kachel endet über der Leiste (und dem Abstand)", unterkante() == H - LEISTE_H - abstand,
          (rect(kachel()), abstand))

    # --- Klick auf Anheften: ausblenden ----------------------------------------------------------------------------
    # Seit 7.12. spät ist Anheften standardmäßig aus der Leiste (Einstellungen › Leiste): für diesen Test holen
    rc, r = ctl("befehl", "leiste.setzen", "elemente=anheften:rechts")
    check("Anheften in die Leiste geholt", rc == 0 and wait_until(
        lambda: {"name": "anheften", "ort": "rechts"} in (state().get("leiste") or {}).get("elemente", []), 5), r)
    time.sleep(1.0)
    bg = tuple(int(state()["darstellung"]["bg"][i:i + 2], 16) for i in (1, 3, 5))
    links, rechts = leiste_raender(bg)
    check("Leiste gefunden", links is not None and rechts - links > 400, (links, rechts))
    if links is None:
        finish()
        return
    farbe = {"k": fenster_rgb(kachel()["id"])}              # Bild des Desktops (für den Rechtsklick unten)
    lay = bilder_links(farbe)
    bild = felder_im_bild(farbe).get("k")
    check("  mit dem Bild des Desktops (Feld in der Farbe der Kachel)", lay is not None and bild is not None and
          links < lay < rechts, (links, lay, bild, rechts))
    if lay is None or bild is None:
        finish()
        return
    haelften = [l for l in state()["layouts"]].index("halves")
    anheften = rechts - 1 - 6 - 18 - 42 - 42                # vor Einstellungen und Ein/Aus (je 36 px, 6 px Abstand)
    z = zeiger_pfad((anheften, DOCK_Y, -1500), (640, 300, 2500))
    angekommen(z)
    check("Klick auf Anheften: Einstellung „ausblenden“ an",
          wait_until(lambda: state().get("leiste", {}).get("ausblenden") is True, 5), state().get("leiste"))
    check("  Kachel mit ganzer Höhe (bis auf den Abstand)", wait_until(lambda: unterkante() == H - abstand, 5),
          rect(kachel()))
    check("  die Leiste bleibt, solange der Zeiger auf ihr ist", ausgabe().get("leiste_sichtbar") is True,
          ausgabe().get("leiste_sichtbar"))
    t_weg = angekommen(z)
    check("Zeiger weg: die Leiste geht", wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 4),
          ausgabe().get("leiste_sichtbar"))
    info("verborgen nach %.1f s" % (time.monotonic() - t_weg))
    z.wait()
    check("  unten ist die Kachel zu sehen", wait_until(unten_gruen, 3))
    screenshot("ausblenden-1-verborgen")

    # --- Verborgen: Klick unten in die Kachel (wo sonst die Leiste ist) trifft die Kachel ---------------------------
    n = len(reports())
    zeiger("klick", 640, H - abstand - 4, W, H)
    check("verborgen: Klick unten in die Kachel (Höhe der Leiste) trifft sie", wait_until(lambda: "i" in klicks(n), 3),
          klicks(n))
    check("  die Leiste kommt davon nicht", ausgabe().get("leiste_sichtbar") is False)

    # --- Zeiger ruht am unteren Rand: sie kommt; Klick in den Raum darüber trifft die Kachel ------------------------
    # Erst 750 ms am Rand entlang (Vorbeifahren), dann ruhen
    am_rand = [(x, H - 1, 0) for x in (100, 350, 600, 850, 1100)]
    z = zeiger_pfad(*(am_rand + [(900, H - 1, 1800), (640, H - 75, -300), (640, 300, 2500)]))
    for _ in am_rand:
        angekommen(z)
    check("am Rand entlang (750 ms): die Leiste kommt nicht", ausgabe().get("leiste_sichtbar") is False)
    t_an = angekommen(z)
    t = wait_until(lambda: ausgabe().get("leiste_sichtbar") is True, 3)
    dauer = time.monotonic() - t_an
    check("Zeiger ruht am unteren Rand: die Leiste kommt", t, ausgabe().get("leiste_sichtbar"))
    check("  nach einer Pause (nicht beim Vorbeifahren)", 0.4 <= dauer <= 2.0, round(dauer, 2))
    time.sleep(0.5)
    check("  zu sehen", not unten_gruen())
    screenshot("ausblenden-2-da")
    n = len(reports())
    angekommen(z)                                           # Klick 75 px über dem Rand: im Raum der Leiste (92 px)
    check("Raum über der Leiste lässt den Klick durch (trifft die Kachel)", wait_until(lambda: "i" in klicks(n), 3),
          klicks(n))
    angekommen(z)
    check("Zeiger weg: die Leiste geht wieder", wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 4))
    z.wait()

    # --- Wahl einer Aufteilung: Seit 10.12. ein Rechtsklick auf die Desktops im Kleinen, dann das Menü (vorher ein
    # Knopf). Nach der Wahl schließt es, Bild und Einträge werden neu gezeichnet, der Eintrag unter dem Zeiger ist
    # weg. Verlässt der Zeiger die Leiste mit dem ersten Schritt, meldet WebKit das nicht (es kennt das Element nicht
    # mehr); die Seite merkt es an :hover (Rückfallebene, 7.12.). Lage: lib.bilder_links (oben gemessen, angeheftet;
    # geholt liegt die Leiste ebenso).
    z = zeiger_pfad((900, H - 1, 1500), (bild[0], bild[1], "r600"),
                    (menue_eintrag_x(lay, haelften), DOCK_Y, -600), (640, 300, 2500))
    angekommen(z)
    angekommen(z)
    angekommen(z)
    check("Rechtsklick auf das Bild des Desktops, dann „Hälften“ im Menü der geholten Leiste",
          wait_until(lambda: ausgabe().get("layout") == "halves", 3), ausgabe().get("layout"))
    t_weg = angekommen(z)
    check("  Zeiger gleich weg (neu gezeichnetes Menü): die Leiste geht trotzdem",
          wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 5), ausgabe().get("leiste_sichtbar"))
    info("verborgen nach %.1f s" % (time.monotonic() - t_weg))
    z.wait()
    ctl("layout", "full", "--output", "HEADLESS-1")
    check("  wieder eine Kachel über die ganze Breite", wait_until(lambda: (rect(kachel()) or (0, 0, 0, 0))[2] > W - 100, 5),
          rect(kachel()))
    wait_until(unten_gruen, 3)

    # --- Tastatur ----------------------------------------------------------------------------------------------------
    tasten("-M", "logo", "-k", "Return", "-m", "logo")
    check("Super+Enter: die Leiste kommt mit der Tastatur",
          wait_until(lambda: ausgabe().get("leiste_sichtbar") is True, 3))
    time.sleep(0.6)
    check("  zu sehen", not unten_gruen())
    tasten("-k", "Escape")
    check("Esc: sie geht wieder", wait_until(lambda: ausgabe().get("leiste_sichtbar") is False, 4))
    check("  unten wieder die Kachel", wait_until(unten_gruen, 3))

    # --- Gesperrt: nie über der Sperr-Seite ----------------------------------------------------------------------------
    rc, r = ctl("befehl", "passwort.setzen", "neu=" + PW)
    check("Passwort setzen", rc == 0, r)
    try:
        rc, r = ctl("befehl", "sperre.sperren")
        check("gesperrt", rc == 0 and wait_until(lambda: state().get("gesperrt"), 5), r)
        time.sleep(3.0)
        vorher = unten()
        zeiger("bewegen", 640, H - 1, W, H, 1500)
        tasten("-M", "logo", "-k", "Return", "-m", "logo")
        time.sleep(1.0)
        nachher = unten()
        screenshot("ausblenden-3-gesperrt")
        check("gesperrt: Zeiger am Rand und Super+Enter holen die Leiste nicht über die Sperre",
              anders(vorher, nachher) < 0.01, "%.3f" % anders(vorher, nachher))
        tasten(PW, "-k", "Return")
        check("die Tasten gingen an die Sperr-Seite: entsperrt", wait_until(lambda: not state().get("gesperrt"), 8))
    finally:
        if state().get("gesperrt"):
            ctl("befehl", "sperre.entsperren", "passwort=" + PW)
        rc, r = ctl("befehl", "passwort.entfernen", "alt=" + PW)
        check("Passwort wieder entfernt", rc == 0, r)

    # --- wieder anheften --------------------------------------------------------------------------------------------
    rc, r = ctl("befehl", "leiste.setzen", "ausblenden=aus")
    check("anheften (leiste.setzen ausblenden=aus)", rc == 0, r)
    check("  Kachel endet wieder über der Leiste", wait_until(lambda: unterkante() == H - LEISTE_H - abstand, 5),
          rect(kachel()))
    check("  die Leiste ist zu sehen", wait_until(lambda: not unten_gruen(), 3))
    ctl("befehl", "leiste.zuruecksetzen")                     # Anheften wieder aus der Leiste
    restart_service()
    finish()


if __name__ == "__main__":
    main()
