#!/usr/bin/env python3
"""System-Ebene: runde Ecken, Fokusrahmen, Alt+Ziehen zwischen Feldern. Als root in der VM."""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, swaymsg, tiles, wait_painted, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
START = None
BG = (0xE8, 0xE8, 0xED)          # wird beim Start aus state.darstellung gelesen (Einstellungen ändern sie)
AKZENT = (0x00, 0x71, 0xE3)
A, B, C = TEST + "/A.html", TEST + "/B.html", TEST + "/C.html"


def ebene_pid():
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "onehumanity_os.ebene"])
    pids = [int(p) for p in out.split()]
    return pids[0] if pids else None


def px(raw, w, x, y):
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def nah(a, b, tol=6):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def akzentfarben(p):
    return nah(p, AKZENT, tol=40)


def abstand(a, b):
    return sum(abs(x - y) for x, y in zip(a, b))


def ziehen(x1, y1, x2, y2, halten_ms=0, nebenbei=None):
    """Alt halten (wtype) und mit dem virtuellen Zeiger ziehen."""
    env = {"WAYLAND_DISPLAY": wayland_display()}
    base = ["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + env["WAYLAND_DISPLAY"]]
    alt = subprocess.Popen(base + ["wtype", "-M", "alt", "-s", str(1500 + halten_ms), "-m", "alt"])
    time.sleep(0.3)
    z = subprocess.Popen(base + ["python3", os.path.join(HERE, "zeiger.py"), "ziehen",
                                 str(x1), str(y1), str(x2), str(y2), "1280", "800", str(halten_ms)])
    if nebenbei:
        time.sleep(0.3 + 0.4 + halten_ms / 2000.0)
        nebenbei()
    z.wait(20)
    alt.wait(20)
    time.sleep(0.5)


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.4)


def slots():
    return {t["url"]: (t["slot"], t["visible"]) for t in tiles().values()}


def border_of(url_part):
    for o in swaymsg("-t", "get_tree")["nodes"]:
        for ws in o.get("nodes", []):
            for n in ws.get("floating_nodes", []):
                if n.get("pid") and n["rect"]["height"] > 100 and n.get("visible"):
                    yield n.get("border")


def main():
    global START, BG, AKZENT
    START = time.strftime("%Y-%m-%d %H:%M:%S")
    print("Ziehen, runde Ecken, Fokusrahmen")
    start_probe_server()
    restart_service()
    BG, AKZENT = rgb(state()["darstellung"]["bg"]), rgb(state()["darstellung"]["akzent"])
    info("Hintergrund %s, Akzent %s" % (BG, AKZENT))
    p = ebene_pid()
    check("System-Ebene läuft als one", p is not None)
    if p:
        with open("/proc/%d/cgroup" % p) as f:
            cg = f.read()
        check("System-Ebene nicht in der Web-cgroup", "/web" not in cg, cg.strip())
        rc, out, _ = sh(["ss", "-tanp"])
        check("System-Ebene hat keine Netzverbindung", ("pid=%d," % p) not in out)

    ctl("open", A)
    ctl("open", B)
    wait_until(lambda: len([t for t in tiles().values() if t["visible"]]) == 2, 10)
    wait_painted()
    time.sleep(0.8)
    w, h, raw = _pixels()
    # Hälften mit Abstand 12: A (12,12,622,724), B (646,12,622,724); Fokus auf B
    check("Ecke oben links von A in Hintergrundfarbe (rund)", nah(px(raw, w, 12, 12), BG), px(raw, w, 12, 12))
    check("Ecke unten links von A rund", nah(px(raw, w, 12, 12 + 723), BG), px(raw, w, 12, 735))
    check("Kachelinhalt nahe der Ecke sichtbar (nicht abgedeckt)", not nah(px(raw, w, 30, 30), BG), px(raw, w, 30, 30))
    check("Kantenmitte nicht abgedeckt", not nah(px(raw, w, 300, 12), BG), px(raw, w, 300, 12))
    check("Fokusrahmen um B (Akzentfarbe im Abstand links)", akzentfarben(px(raw, w, 646 - 3, 300)), px(raw, w, 643, 300))
    check("kein Fokusrahmen um A", nah(px(raw, w, 12 - 3, 300), BG), px(raw, w, 9, 300))
    check("Sway zeichnet keinen eckigen Rahmen mehr", set(border_of("")) <= {"none"}, list(border_of("")))
    screenshot("ziehen-1-ecken")

    # Klicks gehen durch die Ebene
    klick(300, 300)
    check("Klick durch die Ebene fokussiert A", wait_until(lambda: state()["focused_tile"] == [i for i, t in tiles().items() if t["url"] == A][0], 5))
    w, h, raw = _pixels()
    check("Fokusrahmen wandert zu A", akzentfarben(px(raw, w, 12 - 3, 300)), px(raw, w, 9, 300))

    # Alt+Ziehen: A nach rechts -> Tausch mit B; Zielfeld wird während des Ziehens markiert
    marke = {}
    ww, hh, rr = _pixels()
    vorher_px = px(rr, ww, 900, 400)

    def mitten_im_ziehen():
        ww, hh, rr = _pixels()
        marke["px"] = px(rr, ww, 900, 400)
        screenshot("ziehen-2-zielfeld")
    ziehen(300, 300, 900, 300, halten_ms=1200, nebenbei=mitten_im_ziehen)
    check("Zielfeld während des Ziehens in Akzentfarbe getönt", marke.get("px") and marke["px"] != vorher_px
          and abstand(marke["px"], AKZENT) < abstand(vorher_px, AKZENT), (vorher_px, marke.get("px")))
    s = slots()
    check("Alt+Ziehen tauscht A und B", s.get(A) == (1, True) and s.get(B) == (0, True), s)
    check("gezogene Kachel hat den Fokus",
          state()["focused_tile"] == [i for i, t in tiles().items() if t["url"] == A][0])

    # Viertel: ins leere Feld ziehen
    ctl("befehl", "layout.setzen", "quarters")
    time.sleep(0.5)
    ziehen(300, 200, 900, 600)   # B (Feld 0) -> Feld 3 (unten rechts, leer)
    s = slots()
    check("Ziehen ins leere Feld", s.get(B) == (3, True) and s.get(A) == (1, True), s)

    # Ohne Alt: normales Ziehen bewegt nichts
    vorher = slots()
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), "ziehen", "900", "200", "300", "200", "1280", "800"])
    time.sleep(0.5)
    check("Ziehen ohne Alt verändert das Raster nicht", slots() == vorher, slots())

    # Ausfall der Ebene: Sway-Rahmen als Rückfall, dann Neustart
    p = ebene_pid()
    sh(["kill", "-9", str(p)])
    neu = wait_until(lambda: ebene_pid() not in (None, p), 10)
    check("System-Ebene startet nach Absturz neu", neu, ebene_pid())
    time.sleep(1)
    check("nach Neustart wieder ohne Sway-Rahmen", set(border_of("")) <= {"none"}, list(border_of("")))

    # Bildschirm an und ab: Ebene startet jeweils mit den aktuellen Ausgaben neu
    p = ebene_pid()
    swaymsg("create_output")
    check("Ebene nach neuem Bildschirm neu gestartet", wait_until(lambda: ebene_pid() not in (None, p), 10), ebene_pid())
    time.sleep(1)
    p = ebene_pid()
    swaymsg("output", "HEADLESS-2", "unplug")
    check("Ebene nach Abziehen neu gestartet", wait_until(lambda: ebene_pid() not in (None, p), 10), ebene_pid())
    rc, out, _ = sh(["journalctl", "-t", "onehumanity-os", "--since", START, "-o", "cat", "--no-pager"])
    check("keine Fehler der Ebene im Journal", "ebene.py" not in out and "ebene_dienst.py" not in out)
    restart_service()
    finish()


if __name__ == "__main__":
    main()
