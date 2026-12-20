#!/usr/bin/env python3
"""Vorschlag 10 (PLAN.md 3l): Eine System-Kachel erscheint erst, wenn ihre Seite gezeichnet hat. Als root in der VM
(Profil dev), headless.

Befund vorher (7.12. nachts): Einstellungen auf einem neuen Desktop zeigten 0,1 bis 0,15 s ein ganz schwarzes Bild.
Jetzt liegt das Fenster unsichtbar über dem bisherigen Desktop, bis seine Seite "bereit" meldet (POST /api/bereit).

Je System-Kachel (Einstellungen, Notizen, Rechner, Dateien, Vorlage, Inbox, Ansicht mit Bild, Text und PDF): im
Layout "voll" über einer gelben Web-Kachel öffnen. Die meisten kommen auf einen neuen Desktop, die Ansicht daneben
(die Aufteilung wächst, ihr Feld ist bis zur Meldung ein freies Feld). Ein eigener Prozess nimmt dabei so schnell er
kann Bilder auf (grim, 0,35-fach). Geprüft wird im Feld der neuen Kachel:
- auf einem neuen Desktop kein fast schwarzes Bild: Bis zur Meldung bleibt die gelbe Kachel stehen
- erst gelb (oder das freie Feld), dann die neue Seite; danach nie wieder gelb oder schwarz
- das erste Bild der neuen Seite gleicht ihrem Bild 1,5 s später (gezeichnet mit Inhalt, nicht nur Hintergrund)
- die Seite hat "bereit" gemeldet: keine Zeile „nicht „bereit“ gemeldet“ im Log des Daemons, sichtbar nach
  höchstens 1,2 s (ohne Meldung wäre es 1,5 s)
"""
import os
import pwd
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, SERVICE, TEST, check, ctl, finish, info, png, restart_service, sh,  # noqa: E402
                 start_probe_server, suche_window, tiles, wait_until, wayland_display)
from probe_server import pdf  # noqa: E402

ZIEL = "/var/tmp/onehumanity-bereit"       # Platte: viele Bilder
D = "/home/one/Dateien"
SCHLEIFE = r'''
import os, subprocess, sys, time
ziel, wl = sys.argv[1], sys.argv[2]
env = dict(os.environ, WAYLAND_DISPLAY=wl)
i = 0
with open(os.path.join(ziel, "zeiten.txt"), "w") as z:
    while not os.path.exists(os.path.join(ziel, "stopp")):
        if not os.path.exists(os.path.join(ziel, "an")):
            time.sleep(0.005)
            continue
        t = time.monotonic()
        subprocess.run(["grim", "-t", "ppm", "-s", "0.35", "-o", "HEADLESS-1", os.path.join(ziel, "f%05d.ppm" % i)],
                       env=env)
        z.write("%d %.3f\n" % (i, t))
        z.flush()
        i += 1
'''
GELB = (0xf6, 0xc5, 0x60)                  # Kachel A des Testservers


def ppm(pfad):
    with open(pfad, "rb") as f:
        data = f.read()
    _magic, dims, _maxval, raw = data.split(b"\n", 3)
    w, h = map(int, dims.split())
    return w, h, raw


MASS = 0.35


def pixel(bild, rect):
    """Jedes zweite Pixel im Rechteck (Koordinaten der Ausgabe, 3 px Rand weg) als (r, g, b)."""
    w, h, raw = bild
    x, y, rw, rh = rect
    x0, y0 = int((x + 3) * MASS), int((y + 3) * MASS)
    x1, y1 = min(w, int((x + rw - 3) * MASS)), min(h, int((y + rh - 3) * MASS))
    return [tuple(raw[(yy * w + xx) * 3:(yy * w + xx) * 3 + 3]) for yy in range(y0, y1, 2) for xx in range(x0, x1, 2)]


def art(px):
    """"schwarz" (über 90 % fast schwarz), "gelb" (über 50 % Kachel A) oder "neu". Fast schwarz: höchstens 6 je Kanal;
    der Grund der dunklen System-Seiten (#0c0c0d, seit 20.12., 3zg) hat 12 und 13."""
    n = float(len(px))
    if sum(1 for p in px if max(p) <= 6) / n > 0.9:
        return "schwarz"
    if sum(1 for p in px if abs(p[0] - GELB[0]) + abs(p[1] - GELB[1]) + abs(p[2] - GELB[2]) < 40) / n > 0.5:
        return "gelb"
    return "neu"


def gleich(a, b):
    """Anteil der Pixel, die sich kaum unterscheiden (Summe über die Kanäle unter 24). Vorher unter 48; seit 20.12.
    (3zg) sind die System-Seiten dunkel, und Schwarz (noch nicht gezeichnet) liegt nur 37 neben ihrem Grund #0c0c0d."""
    return sum(1 for p, q in zip(a, b) if abs(p[0] - q[0]) + abs(p[1] - q[1]) + abs(p[2] - q[2]) < 24) / float(len(a))


def dateien_vorbereiten():
    for e in os.listdir(D) if os.path.isdir(D) else []:
        p = os.path.join(D, e)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    os.makedirs(D + "/Eingang")
    for name, inhalt in (("Bild.png", png(640, 400, (98, 182, 240))),
                         ("Notiz.txt", "\n".join("Zeile %d: bereit" % i for i in range(1, 40)).encode()),
                         ("Plan.pdf", pdf("Bereit-Test"))):
        with open(os.path.join(D, "Eingang", name), "wb") as f:
            f.write(inhalt)
    sh(["chown", "-hR", "one:one", D])


def journal_seit(start):
    _rc, out, _e = sh(["journalctl", "-u", SERVICE, "--since", "@%d" % int(start), "-o", "cat", "--no-pager"])
    return out


def oeffnen_und_aufnehmen(name, befehl):
    """Öffnet eine System-Kachel über Kachel A und nimmt dabei auf. Rückgabe: (Kachel, ihr Rechteck, Sekunden bis
    sichtbar, [(t, pixel im Rechteck)] ab dem Befehl, Log-Zeilen)."""
    alt = set(tiles())
    wand = time.time()
    open(ZIEL + "/an", "w").close()
    time.sleep(0.3)
    t0 = time.monotonic()
    rc, r = ctl(*befehl)
    neu = wait_until(lambda: [tid for tid, t in tiles().items() if tid not in alt and t.get("visible")], 5, 0.02)
    dauer = time.monotonic() - t0
    time.sleep(1.6)
    os.unlink(ZIEL + "/an")
    time.sleep(0.3)
    tid = neu[0] if neu else None
    k = tiles().get(tid) or {}
    rect = tuple(k["rect"][s] for s in ("x", "y", "w", "h")) if k.get("rect") else (0, 0, 1280, 748)
    bilder = []
    for z in open(os.path.join(ZIEL, "zeiten.txt")):
        i, ti = z.split()
        pfad = os.path.join(ZIEL, "f%05d.ppm" % int(i))
        if os.path.exists(pfad):
            if float(ti) >= t0 - 0.05:
                bilder.append((float(ti) - t0, pixel(ppm(pfad), rect)))
            os.unlink(pfad)
    log = [z for z in journal_seit(wand - 1).splitlines() if "bereit" in z and "gemeldet" in z]
    if rc != 0:
        info("%s: onectl rc=%s %s" % (name, rc, r))
    return tid, rect, dauer, bilder, log


def main():
    shutil.rmtree(ZIEL, ignore_errors=True)
    os.makedirs(ZIEL)
    pw = pwd.getpwnam("one")
    os.chown(ZIEL, pw.pw_uid, pw.pw_gid)
    with open(ZIEL + "/schleife.py", "w") as f:
        f.write(SCHLEIFE)
    dateien_vorbereiten()
    start_probe_server()
    restart_service()
    ctl("layout", "full", "--output", "HEADLESS-1")
    wait_until(lambda: suche_window(), 15)
    ctl("open", TEST + "/A.html", "--output", "HEADLESS-1")
    a = wait_until(lambda: [tid for tid, t in tiles().items() if t.get("visible")], 10)
    time.sleep(2.0)
    p = subprocess.Popen(["runuser", "-u", "one", "--", "env", "XDG_RUNTIME_DIR=" + RT, "python3",
                          ZIEL + "/schleife.py", ZIEL, wayland_display()])
    faelle = [("Einstellungen", ("befehl", "einstellungen.oeffnen")),
              ("Notizen", ("befehl", "app.oeffnen", "notizen")),
              ("Rechner", ("befehl", "app.oeffnen", "rechner")),
              ("Dateien", ("befehl", "dateien.oeffnen")),
              ("Vorlage", ("befehl", "vorlage.oeffnen")),
              ("Inbox", ("befehl", "inbox.oeffnen")),
              ("Ansicht Bild", ("befehl", "datei.oeffnen", "ordner=Eingang", "name=Bild.png")),
              ("Ansicht Text", ("befehl", "datei.oeffnen", "ordner=Eingang", "name=Notiz.txt")),
              ("Ansicht PDF", ("befehl", "datei.oeffnen", "ordner=Eingang", "name=Plan.pdf"))]
    try:
        check("Kachel A sichtbar", bool(a), tiles())
        for name, befehl in faelle:
            tid, rect, dauer, bilder, log = oeffnen_und_aufnehmen(name, befehl)
            arten = [art(px) for _t, px in bilder]
            folge = "".join({"schwarz": "S", "gelb": "g", "neu": "N"}[x] for x in arten)
            erstes = folge.find("N")
            aehnlich = gleich(bilder[erstes][1], bilder[-1][1]) if erstes >= 0 else 0.0
            voll = rect[2] >= 1200
            info("%s: Feld %s, sichtbar nach %.2f s, %d Bilder %s, erstes neues Bild bei %+.2f s, %.0f %% wie am "
                 "Ende" % (name, rect, dauer, len(bilder), folge, bilder[erstes][0] if erstes >= 0 else -1,
                           aehnlich * 100))
            check("%s: geöffnet" % name, tid is not None, tiles())
            check("%s: hat „bereit“ gemeldet (kein Eintrag im Log, sichtbar nach höchstens 1,2 s)" % name,
                  not log and dauer <= 1.2, (dauer, log))
            if voll:
                check("%s: neuer Desktop ohne schwarzes Bild" % name, "S" not in folge, folge)
            check("%s: erst die alte Kachel%s, dann die neue Seite, danach nichts anderes" % (
                name, "" if voll else " oder das freie Feld"),
                len(bilder) >= 20 and folge.startswith("g") and erstes > 0 and set(folge[erstes:]) == {"N"}, folge)
            if name != "Ansicht PDF":           # WebKits Betrachter baut die PDF nach dem Wechsel selbst auf
                check("%s: das erste Bild zeigt schon den Inhalt (90 %% wie 1,5 s später)" % name, aehnlich >= 0.9,
                      "%.3f" % aehnlich)
            if tid is not None:
                ctl("close", tid)
                wait_until(lambda: tid not in tiles(), 5)
            ctl("layout", "full", "--output", "HEADLESS-1")
            time.sleep(1.0)
    finally:
        open(ZIEL + "/stopp", "w").close()
        p.wait(10)
        shutil.rmtree(ZIEL, ignore_errors=True)
    finish()


if __name__ == "__main__":
    main()
