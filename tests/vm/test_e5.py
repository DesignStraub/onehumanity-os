#!/usr/bin/env python3
"""E5: Layouts im Raster 12 × 12, eigene Layouts, Editor in der Suche. Als root in der VM (Profil dev)."""
import itertools
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (STATE_DIR, TEST, _pixels, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, tasten, tiles, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
LAYOUTS_JSON = os.path.join(STATE_DIR, "layouts.json")
WINDRAD = "0,0,8,4;8,0,4,8;4,8,8,4;0,4,4,8;4,4,4,4"
RASTER_BG = (0x2C, 0x2C, 0x2E)       # #lraster in shell/suche.css (dunkel seit 20.12., 3zg; vorher #e8e8ed)


def key(*args):
    tasten(*args)


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args] + (["1280", "800"]), check_rc=True)


def ausgabe():
    return state()["outputs"][0]


def sichtbar():
    return [t["rect"] for t in tiles().values() if t["visible"]]


def ueberlappt(a, b):
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


def datei():
    try:
        with open(LAYOUTS_JSON) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def px(raw, w, x, y):
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def nah(a, b, tol=5):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def raster_finden():
    """Raster des Editors im Bildschirmfoto: Fläche in RASTER_BG (mit helleren Linien, ≈ 61) in der dunklen Karte.

    Karte ≈ 27; außerhalb der Karte liegt die abgedunkelte Kachel (Testseiten bleiben deutlich heller). Dieselbe Farbe
    haben auch das Namensfeld und die Knöpfe des Editors, die aber viel kleiner sind: Darum muss sie auf einer großen
    Fläche um die Mitte stimmen (300 × 100 px; das Raster ist bei 1280 × 800 etwa 592 × 370 px groß)."""
    w, h, raw = _pixels()
    cx = w // 2

    def rasterfarbe(p):
        return all(RASTER_BG[k] - 6 <= p[k] <= RASTER_BG[k] + 22 for k in range(3))

    oben = None
    for y in range(0, h - 110):
        if all(rasterfarbe(px(raw, w, cx + dx, y + dy)) for dx in (-150, -40, 3, 47, 150)
               for dy in (0, 10, 30, 60, 100)):
            oben = y
            break
    if oben is None:
        return None
    y = oben + 15
    links = cx
    while links > 0 and rasterfarbe(px(raw, w, links - 1, y)):
        links -= 1
    rechts = cx
    while rechts < w - 1 and rasterfarbe(px(raw, w, rechts + 1, y)):
        rechts += 1
    breite = rechts - links + 1
    return links, oben, breite, breite * 10 // 16


def main():
    print("E5 – Layouts im Raster 12 × 12")
    start_probe_server()
    restart_service()
    s = state()
    # Sechstel und Neuntel seit 11.12. (PLAN.md 3u), Achtel seit 21.12. (PLAN.md 3zj)
    check("Standard-Layouts unverändert", s["layouts"] == ["full", "halves", "thirds", "columns", "quarters", "sixths",
                                                           "eighths", "ninths"], s["layouts"])
    check("layout_felder aus Einheiten/12", s["layout_felder"]["thirds"] == [[0, 0, 1 / 3, 1], [1 / 3, 0, 1, 1]],
          s["layout_felder"]["thirds"])

    # Eigenes Layout per Befehl: Windrad (mit Sway-Tiling nicht abbildbar)
    rc, r = ctl("befehl", "layout.speichern", "windrad", WINDRAD)
    check("layout.speichern windrad", rc == 0, r)
    d = datei()
    check("layouts.json geschrieben", d and "windrad" in d["layouts"], d)
    st = os.stat(LAYOUTS_JSON)
    check("layouts.json: Rechte 0600, Eigentümer one", st.st_mode & 0o777 == 0o600 and st.st_uid == int(
        sh(["id", "-u", "one"])[1].strip()), oct(st.st_mode))
    for felder, grund in (("0,0,8,8;4,4,8,8", "überlappt"), ("0,0,1,12", "kleiner"), ("0,0,13,12", "Raster")):
        rc, r = ctl("befehl", "layout.speichern", "kaputt", felder)
        check("ungültiges Layout abgelehnt (%s)" % grund, rc != 0 and grund in json.dumps(r, ensure_ascii=False), r)
    rc, r = ctl("befehl", "layout.speichern", "halves", "0,0,12,12")
    check("Standard-Name nicht überschreibbar", rc != 0, r)

    ctl("befehl", "layout.setzen", "windrad")
    for n in "ABCDE":
        ctl("open", TEST + "/%s.html" % n)
    check("fünf Kacheln sichtbar", wait_until(lambda: len(sichtbar()) == 5, 15), sichtbar())
    rs = sichtbar()
    check("Windrad: keine Überlappung", not any(ueberlappt(a, b) for a, b in itertools.combinations(rs, 2)), rs)
    mitte = [t["rect"] for t in tiles().values() if t["visible"] and t["slot"] == 4]
    info("Mittelfeld: %s" % mitte)
    check("Mittelfeld liegt in der Mitte", mitte and abs(mitte[0]["x"] + mitte[0]["w"] / 2 - 640) < 20, mitte)
    time.sleep(1)
    screenshot("e5-1-windrad")

    # Nach Neustart: eigenes Layout und Zustand bleiben
    time.sleep(1.5)
    restart_service(keep_state=True)
    check("nach Neustart: windrad bekannt und aktiv",
          wait_until(lambda: ausgabe()["layout"] == "windrad" and len(sichtbar()) == 5, 20), ausgabe()["layout"])

    # Arbeitsraum nimmt das Layout mit
    rc, r = ctl("befehl", "raum.speichern", "e5raum")
    with open("/home/one/.local/state/onehumanity-os/workspaces/e5raum.json") as f:
        ws = json.load(f)
    check("Arbeitsraum enthält die Layout-Beschreibung", ws.get("layouts", {}).get("windrad") ==
          [[int(v) for v in t.split(",")] for t in WINDRAD.split(";")], ws.get("layouts"))

    # Löschen: Bildschirm wechselt auf die Aufteilung, die genau passt (seit 22.12., 3zk; 21.12. das kleinste Layout,
    # in das alle passen; vorher Hälften auf drei Desktops): fünf Fenster in Sechsteln mit dem linken doppelt
    rc, r = ctl("befehl", "layout.loeschen", "windrad")

    def fuenf_felder():
        s = state()
        lay = s["outputs"][0]["layout"]
        return lay.startswith("~") and len((s.get("layout_felder") or {}).get(lay) or []) == 5
    check("layout.loeschen: fünf Felder (Sechstel, das linke doppelt), alle fünf sichtbar", rc == 0 and wait_until(
        lambda: fuenf_felder() and len(sichtbar()) == 5, 5), (r, ausgabe()["layout"]))
    check("windrad aus layouts.json entfernt", "windrad" not in (datei() or {}).get("layouts", {}), datei())
    rc, r = ctl("befehl", "raum.laden", "e5raum")
    check("Arbeitsraum mit eigenem Layout lädt ohne layouts.json-Eintrag",
          rc == 0 and wait_until(lambda: ausgabe()["layout"] == "windrad", 10), r)
    check("…und legt das Layout wieder an", "windrad" in (datei() or {}).get("layouts", {}), datei())
    os.unlink("/home/one/.local/state/onehumanity-os/workspaces/e5raum.json")

    # Editor in der Suche: Felder mit der Maus aufziehen, Name tippen, Strg+Enter speichert und wendet an
    ctl("befehl", "layout.setzen", "full")
    time.sleep(1.5)
    key("-P", "Super_L", "-p", "Super_L")
    check("Suche offen", wait_until(lambda: state().get("suche_offen"), 5))
    time.sleep(0.6)
    key("layout entwerfen")
    time.sleep(0.8)
    key("-k", "Return")
    time.sleep(0.8)
    key("probe")
    time.sleep(0.5)
    check("Editor offen (Suche bleibt offen)", state().get("suche_offen"))
    g = raster_finden()
    info("Raster gefunden bei %s" % (g,))
    check("Raster des Editors sichtbar", g is not None and g[2] > 200, g)
    if g:
        gx, gy, gw, gh = g

        def zelle(cx, cy):
            return gx + int((cx + 0.5) * gw / 12), gy + int((cy + 0.5) * gh / 12)
        for (a, b) in (((0, 0), (7, 11)), ((8, 0), (11, 5)), ((8, 6), (11, 11))):
            zeiger("ziehen", *(zelle(*a) + zelle(*b)))
            time.sleep(0.3)
        zeiger("ziehen", *(zelle(1, 1) + zelle(9, 9)))   # überlappt: darf nichts anlegen
        time.sleep(0.4)
        screenshot("e5-2-editor")
        key("-M", "ctrl", "-k", "Return", "-m", "ctrl")
        ok = wait_until(lambda: "probe" in (datei() or {}).get("layouts", {}), 5)
        check("Editor speichert probe", ok, datei())
        check("Felder wie aufgezogen (Überlappung verworfen)",
              ok and datei()["layouts"]["probe"] == [[0, 0, 8, 12], [8, 0, 4, 6], [8, 6, 4, 6]],
              (datei() or {}).get("layouts"))
        check("…und wendet es an", wait_until(lambda: ausgabe()["layout"] == "probe", 5), ausgabe()["layout"])
        check("Suche danach geschlossen", wait_until(lambda: not state().get("suche_offen"), 5))
        time.sleep(0.8)
        screenshot("e5-3-probe")
        s = state()
        check("Dock kennt probe (Felder als Bruchteile)", s["layout_felder"].get("probe") ==
              [[0, 0, 8 / 12, 1], [8 / 12, 0, 1, 0.5], [8 / 12, 0.5, 1, 1]], s["layout_felder"].get("probe"))

    # Kaputte layouts.json: wird abgelehnt, Start geht trotzdem
    with open(LAYOUTS_JSON, "w") as f:
        f.write('{"version": 1, "layouts": {"x": [[0,0,8,8],[4,4,8,8]]}}')
    sh(["chown", "one:one", LAYOUTS_JSON])
    restart_service(keep_state=True)
    s = state()
    check("ungültige layouts.json: Meldung im Zustand (Hinweis in der Leiste)",
          "überlappt" in ((s.get("eigene_layouts") or {}).get("fehler") or ""), s.get("eigene_layouts"))
    check("…kaputte Datei beiseitegelegt", os.path.exists(os.path.join(STATE_DIR, "layouts-ungueltig.json")))
    check("Dienst läuft, letzter Zustand bringt probe mit", s["outputs"][0]["layout"] == "probe", s["outputs"][0]["layout"])
    time.sleep(1)
    screenshot("e5-4-hinweis")
    os.unlink(os.path.join(STATE_DIR, "layouts-ungueltig.json"))
    restart_service()
    finish()


if __name__ == "__main__":
    main()
