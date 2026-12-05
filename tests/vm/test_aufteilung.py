#!/usr/bin/env python3
"""Schritt 9: Aufteilung per Ziehen anpassen und als eigene speichern. Als root in der VM (Profil dev).

Von außen geprüft (Bildschirmpixel mit grim, virtuelle Maus und Tastatur, onectl, HTTP mit dem Token der Leiste):
- aufteilung.anpassen: die System-Ebene zeichnet einen Griff auf der Teilung; das Layout im Zustand bleibt.
- Ziehen mit der Maus (ohne Alt): während des Ziehens steht der Griff an der neuen Stelle; beim Loslassen
  ändern sich die Kacheln (feines Raster 48), außerhalb der Griffe gehen Klicks weiter durch.
- In der Leiste: Namensfeld (Fokus per Klick, Tippen, Enter) speichert; layouts.json mit Raster 48.
- Nach dem Neustart bleibt die Aufteilung. Abbrechen stellt den Stand davor her. Super+R startet das Anpassen.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (STATE_DIR, TEST, _pixels, check, ctl, finish, http, info, restart_service, screenshot,  # noqa: E402
                 sh, shell_token, start_probe_server, state, tasten, tiles, wait_painted, wait_until,
                 wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
A, B = TEST + "/A.html", TEST + "/B.html"
NAME = "Breit-Test"


def zuletzt_layout():
    try:
        with open(os.path.join(STATE_DIR, "zuletzt.json")) as f:
            return json.load(f)["outputs"][0]["layout"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None


BAR_Y = 800 - 52


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def px(raw, w, x, y):
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def nah(a, b, tol=40):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def misch(a, b, anteil):
    """Farbe a mit Deckung anteil über b (der Griff ruht mit 80 %)."""
    return tuple(int(x * anteil + y * (1 - anteil)) for x, y in zip(a, b))


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args], check_rc=True)


def ergebnis(r):
    data = r[1] or {}
    return data.get("ergebnis", data)


def rects():
    t = {v["url"]: v["rect"] for v in tiles().values() if v["visible"]}
    return t.get(A), t.get(B)


def leiste_api(befehl, body):
    tok = shell_token()
    st, _h, raw = http("POST", "/api/befehle/" + befehl,
                       {"X-OneHumanity-Token": tok, "Content-Type": "application/json"}, json.dumps(body).encode())
    try:
        return st, json.loads(raw or b"{}")
    except ValueError:
        return st, raw


def knopf_laeufe(raw, w, y, leiste_hell, mindest=40):
    """Waagrechte Läufe in Zeile y in der Farbe des Knopfs "Speichern" (Schriftfarbe der Leiste: hell auf dunkler
    Leiste, dunkel auf heller) – die einzige so gefüllte Fläche der Leiste."""
    def knopf(p):
        return max(p) <= 60 if leiste_hell else min(p) >= 200
    out, start = [], None
    for x in range(w + 1):
        if x < w and knopf(px(raw, w, x, y)):
            start = x if start is None else start
        elif start is not None:
            if x - start >= mindest:
                out.append((start, x))
            start = None
    return out


def main():
    start = time.strftime("%Y-%m-%d %H:%M:%S")
    print("Schritt 9 – Aufteilung per Ziehen anpassen")
    start_probe_server()
    restart_service()
    ctl("befehl", "aufteilung.abbrechen")
    ctl("befehl", "layout.loeschen", "name=" + NAME)
    ctl("befehl", "layout.setzen", "halves")
    for tid in list(tiles()):
        ctl("close", tid)
    ctl("open", A)
    ctl("open", B)
    wait_until(lambda: all(rects()), 15)
    wait_painted()
    d = state()["darstellung"]
    bg, akzent, gap = rgb(d["bg"]), rgb(d["akzent"]), d["abstand"]
    info("Hintergrund %s, Akzent %s, Abstand %d" % (d["bg"], d["akzent"], gap))
    ra0, rb0 = rects()
    check("Ausgangslage: Hälften", ra0["w"] == rb0["w"] or abs(ra0["w"] - rb0["w"]) <= 1, (ra0, rb0))
    o = state()["outputs"][0]
    check("Zustand: anpassbar", o.get("anpassbar") is True, o.get("anpassbar"))

    # 1) Anpassen: Griff auf der Teilung, Layout im Zustand unverändert
    r = ergebnis(ctl("befehl", "aufteilung.anpassen"))
    check("aufteilung.anpassen: eine senkrechte Teilung bei 24/48",
          r.get("teilungen") == [{"nr": 1, "achse": "x", "lage": 24, "von": 0, "bis": 48}], r)
    s = state()
    check("Zustand: anpassen läuft, Layout bleibt halves", s.get("anpassen") and s["outputs"][0]["layout"] == "halves",
          (s.get("anpassen"), s["outputs"][0]["layout"]))
    linie = ra0["x"] + ra0["w"] + gap // 2
    mitte_y = (BAR_Y) // 2
    time.sleep(0.8)
    w, h, raw = _pixels()
    griff = misch(akzent, bg, 0.8)
    check("Griff in Akzentfarbe mitten auf der Teilung", nah(px(raw, w, linie, mitte_y), griff, 12),
          px(raw, w, linie, mitte_y))
    check("Kachelinhalt neben dem Griff frei", not nah(px(raw, w, linie - 60, mitte_y), akzent, 10),
          px(raw, w, linie - 60, mitte_y))
    screenshot("s9-1-griffe")

    # 2) Ziehen mit der Maus (ohne Alt): Griff wandert mit, beim Loslassen ändern sich die Kacheln
    ziel_x = 900
    marke = {}

    def mitten():
        time.sleep(1.0)
        ww, hh, rr = _pixels()
        marke["neu"] = [x for x in range(ziel_x - 30, ziel_x + 31) if nah(px(rr, ww, x, mitte_y), akzent)]
        marke["kacheln"] = rects()
        screenshot("s9-2-ziehen")
    env = ["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display()]
    z = subprocess.Popen(env + ["python3", os.path.join(HERE, "zeiger.py"), "ziehen", str(linie), str(mitte_y),
                                str(ziel_x), str(mitte_y), "1280", "800", "1500"])
    mitten()
    z.wait(20)
    check("Während des Ziehens: Griff an der neuen Stelle", bool(marke.get("neu")), marke.get("neu"))
    check("Während des Ziehens: Kacheln noch unverändert", marke.get("kacheln") == (ra0, rb0), marke.get("kacheln"))
    ok = wait_until(lambda: rects()[0] and rects()[0]["w"] > ra0["w"] + 150, 5)
    ra1, rb1 = rects()
    check("Nach dem Loslassen: A breiter, B schmaler", ok and rb1["w"] < rb0["w"], (ra1, rb1))
    check("Kacheln schließen bündig mit Abstand an", ra1["x"] + ra1["w"] + gap == rb1["x"], (ra1, rb1, gap))
    an = state().get("anpassen") or {}
    check("Entwurf geändert (Stand 2)", an.get("stand") == 2, an)
    neu_linie = ra1["x"] + ra1["w"] + gap // 2
    check("Neue Lage nah am Ziel (eingerastet, 1/48-Schritte)", abs(neu_linie - ziel_x) <= 14, neu_linie)
    time.sleep(0.5)
    w, h, raw = _pixels()
    check("Griff steht an der neuen Teilung", nah(px(raw, w, neu_linie, mitte_y), griff, 12),
          px(raw, w, neu_linie, mitte_y))
    screenshot("s9-3-nach-dem-ziehen")

    # Klicks außerhalb der Griffe gehen weiter durch (Fokus auf A)
    zeiger("klick", 300, 300, 1280, 800)
    tid_a = [i for i, t in tiles().items() if t["url"] == A][0]
    check("Klick neben den Griffen erreicht die Kachel", wait_until(lambda: state()["focused_tile"] == tid_a, 5))

    # 3) Leiste: Name eintippen und mit Enter speichern
    w, h, raw = _pixels()
    zeile = BAR_Y + 13                       # im Knopf über der Schrift (Form schwebend und breit)
    lf = (state().get("leiste") or {}).get("farbe", "#000000")
    leiste_hell = 0.299 * int(lf[1:3], 16) + 0.587 * int(lf[3:5], 16) + 0.114 * int(lf[5:7], 16) >= 150
    laeufe = knopf_laeufe(raw, w, zeile, leiste_hell)
    info("Helle Flächen in der Leiste (Zeile %d): %s" % (zeile, laeufe))
    check("Leiste zeigt den Knopf Speichern", len(laeufe) == 1, laeufe)
    screenshot("s9-4-leiste")
    if laeufe:
        x0 = laeufe[0][0]
        feld_x = x0 - 6 - 75                 # Namensfeld (150 px) links vom Knopf
        zeiger("klick", feld_x, BAR_Y + 23, 1280, 800)
        time.sleep(0.4)
        tasten("-M", "ctrl", "a", "-m", "ctrl")
        tasten(NAME)
        tasten("-k", "Return")
        ok = wait_until(lambda: state().get("anpassen") is None, 5)
        check("Enter im Namensfeld speichert", ok, state().get("anpassen"))
    if state().get("anpassen") is not None:
        info("Rückfall: speichern über die API der Leiste")
        leiste_api("aufteilung.speichern", {"name": NAME})
    s = state()
    check("Layout des Bildschirms ist jetzt %s" % NAME, s["outputs"][0]["layout"] == NAME, s["outputs"][0]["layout"])
    check("Kacheln bleiben, wie gezogen", rects() == (ra1, rb1), rects())
    with open(os.path.join(STATE_DIR, "layouts.json")) as f:
        lj = json.load(f)["layouts"].get(NAME)
    check("layouts.json: feines Raster 48", isinstance(lj, dict) and lj.get("raster") == 48, lj)
    time.sleep(0.5)
    w, h, raw = _pixels()
    check("Nach dem Speichern keine Griffe mehr", not nah(px(raw, w, neu_linie, mitte_y), akzent, 10),
          px(raw, w, neu_linie, mitte_y))
    screenshot("s9-5-gespeichert")

    # 4) Neustart: Aufteilung bleibt. Den Stand schreibt der Daemon spätestens nach 1 s (zuletzt.py); erst dann neu
    # starten. Beim Anhalten bekommen Sway und Daemon das SIGTERM von systemd zugleich: ist Sway schneller, fällt
    # das letzte Sichern weg (kein Absturz, aber eine Änderung der letzten Sekunde ginge verloren).
    check("Stand mit dem neuen Layout gesichert (zuletzt.json)", wait_until(lambda: zuletzt_layout() == NAME, 5),
          zuletzt_layout())
    restart_service(keep_state=True)
    wait_until(lambda: all(rects()), 15)
    check("Nach dem Neustart: gleiches Layout", state()["outputs"][0]["layout"] == NAME, state()["outputs"][0]["layout"])
    check("Nach dem Neustart: gleiche Kachelgrößen", wait_until(lambda: rects() == (ra1, rb1), 10), rects())

    # 5) Abbrechen (über die Leiste) stellt den Stand davor her
    st, r = leiste_api("aufteilung.anpassen", {})
    check("Leiste darf anpassen", st == 200, (st, r))
    time.sleep(0.5)
    zeiger("ziehen", neu_linie, mitte_y, 400, mitte_y, 1280, 800)
    check("Zweites Ziehen verändert die Kacheln", wait_until(lambda: rects()[0]["w"] < ra1["w"] - 200, 5), rects())
    st, r = leiste_api("aufteilung.abbrechen", {})
    check("Abbrechen", st == 200, (st, r))
    check("Abbrechen stellt die gespeicherte Aufteilung wieder her", wait_until(lambda: rects() == (ra1, rb1), 5),
          rects())

    # 6) Super+R startet das Anpassen
    tasten("-M", "logo", "r", "-m", "logo")
    check("Super+R: Anpassen läuft", wait_until(lambda: state().get("anpassen") is not None, 5))
    ctl("befehl", "layout.setzen", "quarters")
    check("Layoutwechsel beendet das Anpassen", wait_until(lambda: state().get("anpassen") is None, 5))

    # Aufräumen
    ctl("befehl", "layout.setzen", "halves")
    ctl("befehl", "layout.loeschen", "name=" + NAME)
    rc, out, _ = sh(["journalctl", "-t", "onehumanity-os", "--since", start, "-o", "cat", "--no-pager"])
    check("keine Tracebacks im Journal", "Traceback" not in out, [l for l in out.splitlines() if "Error" in l][:5])
    # Code -15 = SIGTERM von systemd beim Neustart oben (ein Absturz endet anders)
    abstuerze = [l for l in out.splitlines() if "System-Ebene beendet" in l and "(Code -15)" not in l]
    check("System-Ebene lief durch (kein Neustart nach einem Absturz)", not abstuerze,
          [l for l in out.splitlines() if "System-Ebene" in l][:5])
    finish()


if __name__ == "__main__":
    main()
