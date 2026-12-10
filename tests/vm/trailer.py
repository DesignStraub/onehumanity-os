#!/usr/bin/env python3
"""Nur Test-VM: Trailer des Systems in Full HD (PLAN.md 3q; Wunsch vom 10.12.: „einen kurzen Trailer zu dem OS …
in HD, dass man einfach mal flüssig sieht, wie alles passiert“).

Läuft als root in einer Test-VM mit der echten Sitzung (tty1, DRM, wie auf einem Gerät mit Bildschirm), nicht im
Test-Modus ohne Bildschirm. Die VM dafür mit 1920 × 1080, mehr Kernen und mehr Speicher starten; make vm-trailer
(vm/trailer.sh) nimmt auf, holt die Aufnahme und schneidet sie auf dem Host.
Die Aufnahme macht wf-recorder (Debian-Paket, nur in der Test-VM, nie im Image: docs/packages.md) über
wlr-screencopy: ein Bild je gezeichnetem Bild der Sitzung (variable Bildrate), H.264 nahezu verlustfrei.

Ablauf: Fenster über „+“ öffnen (die Vorschau zeigt vorher, wohin), die Aufteilung wächst von Voll bis Viertel,
Felder in der Leiste holen Fenster nach vorn und tauschen sie, die Aufteilungen per Rechtsklick, ein zweiter Desktop,
Schließen. Ein Zeiger (wlr-virtual-pointer, ein Gerät für den ganzen Ablauf) gleitet weich (ease-in-out, leicht
gebogen, 120 Schritte je Sekunde); getippt wird mit wtype.

  trailer.py                 Aufnahme: /var/tmp/onehumanity-os-trailer/roh.mkv und szenen.json
  trailer.py --probe         nur der Ablauf, ohne Aufnahme (zum Einstellen)
  trailer.py --zeiger B H    (intern) der Zeiger, Befehle zeilenweise auf stdin
"""
import json
import math
import os
import pwd
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import RT, ctl, sh, state, tiles, wait_until, wayland_display  # noqa: E402

HERE = os.path.abspath(__file__)
ZIEL = "/var/tmp/onehumanity-os-trailer"
LEISTE_H = 52            # shell.js LEISTE_H (= core.BAR_HEIGHT)
MINI_H = 28              # shell.js MINI_H
MINI_ABSTAND = 6
TAKT = 120               # Zeigerschritte je Sekunde: doppelt so oft wie das Video (60 Bilder/s), sonst
                         # fehlt beim Umrechnen auf feste Bildrate hier und da ein Schritt
TIPPEN_MS = 85           # zwischen zwei Tasten
FUENFTES = os.environ.get("TRAILER_FUENFTES", "Einstellungen")   # fünftes Fenster (eigener Desktop);
                         # Wikipedia zeigte am 10.12. ein großes Spendenbanner


# --- Zeiger: eigener Prozess als one, ein virtuelles Gerät für den ganzen Ablauf ------------------------------------
def zeiger_dienst(breite, hoehe):
    sys.path.insert(0, os.environ.get("ONEHUMANITY_LIB", "/usr/local/lib/onehumanity-os/aktuell"))
    from onehumanity_os import wayland as W
    c = W.Connection()
    mgr = c.bind("zwlr_virtual_pointer_manager_v1", 1)
    vp = c.new_id()
    c.send(mgr, W.VPM_CREATE_VIRTUAL_POINTER, W.enc_uint(0) + W.enc_uint(vp))
    tasten = {"links": W.BTN_LEFT, "rechts": 0x111, "mitte": 0x112}
    pos = [breite * 0.6, hoehe * 0.55]

    def ms():
        return int(time.monotonic() * 1000) & 0xFFFFFFFF

    def hin(x, y):
        x = min(max(0, int(round(x))), breite - 1)
        y = min(max(0, int(round(y))), hoehe - 1)
        c.send(vp, W.VP_MOTION_ABSOLUTE, W.enc_uint(ms()) + W.enc_uint(x) + W.enc_uint(y) + W.enc_uint(breite) +
               W.enc_uint(hoehe))
        c.send(vp, W.VP_FRAME)
        c.roundtrip()

    def taste(name, gedrueckt):
        c.send(vp, W.VP_BUTTON, W.enc_uint(ms()) + W.enc_uint(tasten[name]) + W.enc_uint(1 if gedrueckt else 0))
        c.send(vp, W.VP_FRAME)
        c.roundtrip()

    hin(*pos)
    for zeile in sys.stdin:
        teile = zeile.split()
        if not teile:
            continue
        cmd = teile[0]
        if cmd == "geh":
            x, y, dauer = float(teile[1]), float(teile[2]), max(1, int(teile[3]))
            x0, y0 = pos
            n = max(1, dauer * TAKT // 1000)
            dx, dy = x - x0, y - y0
            # leichter Bogen quer zur Richtung, wie eine Hand (nicht bei kurzen Wegen)
            bogen = 0.06 * math.hypot(dx, dy) if math.hypot(dx, dy) > 80 else 0.0
            nx, ny = (-dy, dx) if (dx or dy) else (0, 0)
            norm = math.hypot(nx, ny) or 1.0
            start = time.monotonic()
            for i in range(1, n + 1):
                t = i / float(n)
                e = 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2      # ease-in-out (kubisch)
                b = bogen * math.sin(math.pi * e)
                hin(x0 + dx * e + nx / norm * b, y0 + dy * e + ny / norm * b)
                rest = start + i * dauer / 1000.0 / n - time.monotonic()
                if rest > 0:
                    time.sleep(rest)
            pos = [x, y]
        elif cmd == "ruck":
            pos = [pos[0] + int(teile[1]), pos[1]]
            hin(*pos)
        elif cmd in ("drueck", "los"):
            taste(teile[1] if len(teile) > 1 else "links", cmd == "drueck")
        elif cmd == "klick":
            name = teile[1] if len(teile) > 1 else "links"
            taste(name, True)
            time.sleep(0.07)
            taste(name, False)
        print("ok", flush=True)
    c.close()
    return 0


class Zeiger(object):
    def __init__(self, breite, hoehe):
        self.p = subprocess.Popen(
            ["runuser", "-u", "one", "--", "env", "XDG_RUNTIME_DIR=" + RT, "WAYLAND_DISPLAY=" + wayland_display(),
             "python3", HERE, "--zeiger", str(breite), str(hoehe)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, universal_newlines=True, bufsize=1)

    def _cmd(self, text):
        self.p.stdin.write(text + "\n")
        self.p.stdin.flush()
        antwort = self.p.stdout.readline().strip()
        if antwort != "ok":
            raise RuntimeError("Zeiger: %r" % antwort)

    def geh(self, x, y, ms=700):
        self._cmd("geh %d %d %d" % (x, y, ms))

    def klick(self, taste="links"):
        self._cmd("klick " + taste)

    def ziehen(self, x1, y1, x2, y2, ms=900):
        self.geh(x1, y1, 500)
        time.sleep(0.15)
        self._cmd("drueck links")
        time.sleep(0.12)
        self.geh(x2, y2, ms)
        time.sleep(0.25)
        self._cmd("los links")

    def ruck(self, d):
        self._cmd("ruck %d" % d)

    def ende(self):
        try:
            self.p.stdin.close()
            self.p.wait(10)
        except Exception:
            self.p.kill()


# --- Tastatur (wtype, wie lib.tasten: erst eine harmlose Umschalttaste) --------------------------------------------
def wtype(*args):
    sh(["wtype", "-P", "Shift_L", "-p", "Shift_L", "-s", "120"] + list(args), user="one",
       env={"XDG_RUNTIME_DIR": RT, "WAYLAND_DISPLAY": wayland_display()}, check_rc=True)


def tippen(text):
    wtype("-d", str(TIPPEN_MS), text)


def taste(name):
    wtype("-k", name)


# --- Lage der Leiste und der Bilder (Full HD, Form schwebend) -------------------------------------------------------
class Leiste(object):
    def __init__(self, ausgabe):
        self.ausgabe = ausgabe
        r = ausgabe["rect"]
        self.b, self.h = r["w"], r["h"]
        self.y = self.h - 10 - 19                   # Mitte der Leiste (lib.DOCK_Y für 800)
        self.mini_b = int(round(max(34, min(64, MINI_H * self.b / float(self.h - LEISTE_H)))))

    def links(self):
        """Linke Kante der Bilder: erster Pixel der Leiste (Rand) in ihrer Mitte, plus Rand und Innenabstand."""
        tmp = RT + "/trailer-zeile.ppm"
        sh(["grim", "-t", "ppm", "-g", "0,%d %dx1" % (self.y, self.b), tmp], user="one",
           env={"XDG_RUNTIME_DIR": RT, "WAYLAND_DISPLAY": wayland_display()}, check_rc=True)
        with open(tmp, "rb") as f:
            raw = f.read().split(b"\n", 3)[3]
        os.unlink(tmp)
        for x in range(self.b):
            if max(raw[x * 3:x * 3 + 3]) > 30:
                return x + 8
        raise RuntimeError("Leiste nicht gefunden")

    def bild(self, i, links=None):
        links = self.links() if links is None else links
        return (links + i * (self.mini_b + MINI_ABSTAND), self.y - MINI_H // 2, self.mini_b, MINI_H)

    def feld(self, i, f, layout, links=None):
        x, y, b, h = self.bild(i, links)
        x0, y0, x1, y1 = state()["layout_felder"][layout][f]
        return (int(x + (x0 + x1) / 2.0 * b), int(y + (y0 + y1) / 2.0 * h))

    def plus(self, bilder, links=None):
        links = self.links() if links is None else links
        return (links + bilder * (self.mini_b + MINI_ABSTAND) + self.mini_b // 2, self.y)

    def menue(self, i, links=None):
        """Mitte des i-ten Eintrags im Menü der Aufteilungen (über den Bildern, wie lib.menue_eintrag_x)."""
        links = self.links() if links is None else links
        return (links + i * 44 + 21, self.y)


def ausgabe():
    return state()["outputs"][0]


def seiten():
    return ausgabe()["seiten"]


def warte_kacheln(n, timeout=20):
    return wait_until(lambda: len(tiles()) == n and all(t.get("ready") for t in tiles().values()), timeout)


def suche_offen():
    return bool(state().get("suche_offen"))


# --- Aufnahme ---------------------------------------------------------------------------------------------------
class Aufnahme(object):
    """wf-recorder als one (direkt, damit SIGINT ihn erreicht). Er nimmt nur auf, wenn sich etwas ändert, und endet
    erst mit dem nächsten Bild: ende() bewegt dafür den Zeiger um einen Pixel."""

    def __init__(self, name):
        os.makedirs(ZIEL, exist_ok=True)
        pw = pwd.getpwnam("one")
        os.chown(ZIEL, pw.pw_uid, pw.pw_gid)
        self.datei = os.path.join(ZIEL, "roh.mkv")
        if os.path.exists(self.datei):
            os.unlink(self.datei)
        self.p = subprocess.Popen(
            ["wf-recorder", "-o", name, "-f", self.datei, "-c", "libx264", "-p", "preset=ultrafast", "-p", "crf=10",
             "-x", "yuv420p", "-y"],
            user=pw.pw_uid, group=pw.pw_gid, extra_groups=[], cwd=ZIEL,
            env={"XDG_RUNTIME_DIR": RT, "WAYLAND_DISPLAY": wayland_display(), "HOME": pw.pw_dir},
            stdin=subprocess.DEVNULL, stdout=open(os.path.join(ZIEL, "wf-recorder.log"), "w"),
            stderr=subprocess.STDOUT)
        self.start = time.monotonic()
        wait_until(lambda: os.path.exists(self.datei), 10, 0.05)
        time.sleep(0.8)

    def ende(self, z):
        self.p.send_signal(signal.SIGINT)
        for i in range(40):
            try:
                self.p.wait(0.25)
                break
            except subprocess.TimeoutExpired:
                z.ruck(1 if i % 2 else -1)
        else:
            self.p.kill()
        return self.datei


# --- Ablauf -------------------------------------------------------------------------------------------------------
def vorbereiten(name):
    ctl("befehl", "suche.schliessen")
    for k in list(tiles()):
        ctl("close", k)
    wait_until(lambda: not tiles(), 15)
    ordner = "/home/one/Dateien/Notizen"
    for n in (sorted(os.listdir(ordner)) if os.path.isdir(ordner) else []):
        if n.endswith((".txt", ".md")):
            ctl("befehl", "notiz.loeschen", n)
    ctl("layout", "full", "--output", name)
    ctl("befehl", "leiste.zuruecksetzen")
    time.sleep(2.0)


def rect_von(art, url_teil=None):
    for t in tiles().values():
        if t["art"] == art and (url_teil is None or url_teil in (t.get("url") or "")):
            r = t["rect"]
            return (r["x"], r["y"], r["w"], r["h"]) if isinstance(r, dict) else tuple(r)
    return None


def suchen_und_oeffnen(z, wort, n, weg):
    """Suche ist offen: Zeiger aus dem Weg, Wort tippen, Enter, warten bis die neue Kachel bereit ist."""
    pruefen(wait_until(suche_offen, 5, 0.05), "Suche nicht offen")     # sonst ginge das Wort in eine Kachel
    if weg:
        z.geh(weg[0], weg[1], 380)
    time.sleep(0.25)
    tippen(wort)
    time.sleep(0.5)
    taste("Return")
    pruefen(warte_kacheln(n + 1), "neue Kachel nicht bereit")


def oeffnen_ueber_plus(z, leiste, wort, warten_vorschau=1.2):
    """Zum „+“ gleiten, die Vorschau stehen lassen, klicken, das Wort tippen, Enter."""
    n = len(tiles())
    px, py = leiste.plus(len(seiten()), leiste.links())
    z.geh(px, py, 800)
    time.sleep(warten_vorschau)
    z.klick()
    # aus der Leiste heraus, damit „+“ nicht gleich die nächste Vorschau zeigt
    suchen_und_oeffnen(z, wort, n, (px + 90, py - 170))
    time.sleep(0.9)


def pruefen(ok, text):
    """Bricht ab, wenn ein Schritt nicht wirkte: Weitere Klicks an alten Stellen träfen sonst irgendetwas (am 10.12.
    öffnete ein Rechtsklick neben der Leiste die Einstellungen, die nächsten Klicks landeten darin)."""
    if not ok:
        raise RuntimeError("Trailer: " + text)


def desktop_klicken(z, leiste, i):
    """Klick auf das Bild von Desktop i. Position jedes Mal frisch: Die Leiste steht mittig und wird mit dem Chip der
    aktiven Kachel breiter oder schmaler (eine Webseite mit Adresse: bis zu 74 px), ihre Bilder wandern also."""
    x, y, b, h = leiste.bild(i, leiste.links())
    z.geh(x + b // 4, y + h // 4, 700)
    time.sleep(0.3)
    z.klick()
    pruefen(wait_until(lambda: ausgabe().get("seite") == i, 3, 0.05), "Desktop %d nicht sichtbar" % (i + 1))


def aufteilung_waehlen(z, leiste, layout, n_seiten):
    """Rechtsklick auf das Bild des sichtbaren Desktops (frische Position), im Menü die Aufteilung wählen."""
    time.sleep(0.4)                                  # die Leiste hat sich nach dem letzten Wechsel neu eingepasst
    x, y, b, h = leiste.bild(ausgabe().get("seite") or 0, leiste.links())
    z.geh(x + b // 2, y + h // 2, 450)
    time.sleep(0.25)
    z.klick("rechts")
    time.sleep(0.9)
    mx, my = leiste.menue(state()["layouts"].index(layout), leiste.links())
    z.geh(mx, my, 650)
    time.sleep(0.35)
    z.klick()
    pruefen(wait_until(lambda: len(seiten()) == n_seiten, 5, 0.05), "Aufteilung %s nicht gewählt" % layout)


def ablauf(z, leiste, szenen, t0):
    def szene(name):
        szenen.append({"name": name, "t": round(time.monotonic() - t0, 3)})

    szene("leer")
    time.sleep(1.0)

    # 1. Leerer Bildschirm: das Plus in der Mitte öffnet die Suche, Notizen, eine Zeile schreiben
    szene("notizen")
    mx, my = leiste.b // 2, (12 + leiste.h - LEISTE_H - 12) // 2
    z.geh(mx, my, 1000)
    time.sleep(0.6)
    z.klick()
    suchen_und_oeffnen(z, "Notizen", 0, (mx + 60, my + 260))
    time.sleep(0.8)
    tippen("Ideen fürs Wochenende")
    time.sleep(1.0)

    # 2. „+“ in der Leiste: die Vorschau zeigt die rechte Hälfte, Karten kommt dorthin
    szene("karten")
    oeffnen_ueber_plus(z, leiste, "Karten")
    time.sleep(1.6)
    r = rect_von("web", "openstreetmap")
    if r:                                         # Begrüßung von OpenStreetMap schließen (×)
        z.geh(r[0] + 327, r[1] + 151, 750)
        time.sleep(0.3)
        z.klick()
        time.sleep(1.4)

    # 3. und 4. Spalten, dann Viertel
    szene("dateien")
    oeffnen_ueber_plus(z, leiste, "Dateien")
    szene("rechner")
    oeffnen_ueber_plus(z, leiste, "Rechner")
    time.sleep(0.2)
    tippen("12*7")
    time.sleep(0.25)
    taste("Return")
    time.sleep(1.3)

    # 5. Felder in der Leiste: Klick holt ein Fenster nach vorn, Ziehen tauscht
    szene("klick-feld")
    links = leiste.links()
    lay = ausgabe()["layout"]
    fx, fy = leiste.feld(0, 0, lay, links)
    z.geh(fx, fy, 850)
    time.sleep(0.3)
    z.klick()
    time.sleep(1.1)
    szene("tauschen")
    ax, ay = leiste.feld(0, 1, lay, links)
    bx, by = leiste.feld(0, 3, lay, links)
    z.ziehen(ax, ay, bx, by, 800)
    time.sleep(1.4)

    # 6. Ein fünftes Fenster: „+“ wird zum neuen Desktop
    szene("desktop-neu")
    oeffnen_ueber_plus(z, leiste, FUENFTES, 1.4)
    time.sleep(1.6)
    szene("desktop-1")
    desktop_klicken(z, leiste, 0)
    time.sleep(1.3)

    # 7. Aufteilungen per Rechtsklick: Hälften (drei Desktops), dann wieder Viertel
    szene("haelften")
    aufteilung_waehlen(z, leiste, "halves", 3)
    time.sleep(1.3)
    desktop_klicken(z, leiste, 1)
    time.sleep(1.4)
    szene("viertel")
    aufteilung_waehlen(z, leiste, "quarters", 2)
    time.sleep(1.3)

    # 8. Schließen: mittlere Taste auf dem Bild des zweiten Desktops
    szene("schliessen")
    x, y, b, h = leiste.bild(1, leiste.links())
    n = len(tiles())
    z.geh(x + b // 2, y + h // 2, 700)
    time.sleep(0.4)
    z.klick("mitte")
    pruefen(wait_until(lambda: len(tiles()) == n - 1, 5, 0.05), "mittlere Taste hat nicht geschlossen")
    time.sleep(1.0)
    szene("ende")
    z.geh(leiste.b * 0.56, leiste.h * 0.42, 1100)
    time.sleep(2.2)


def main(argv):
    if len(argv) > 1 and argv[1] == "--zeiger":
        return zeiger_dienst(int(argv[2]), int(argv[3]))
    probe = "--probe" in argv
    o = ausgabe()
    name = o["name"]
    if name.startswith("HEADLESS"):
        print("Nur mit der echten Sitzung (tty1, DRM): make vm-trailer")
        return 2
    # Erst den Zeiger bewegen: Nach 10 min ohne Eingabe sind die Bildschirme aus; eine Aufnahme davon brachte Sway
    # einmal zum Absturz (SIGABRT, 10.12.). Die Bewegung schaltet sie wieder ein.
    z = Zeiger(o["rect"]["w"], o["rect"]["h"])
    z.geh(o["rect"]["w"] * 0.62, o["rect"]["h"] * 0.45, 200)
    time.sleep(2.0)
    leiste = Leiste(o)
    print("Trailer: %s %dx%d, Bilder %d px breit" % (name, leiste.b, leiste.h, leiste.mini_b))
    vorbereiten(name)
    time.sleep(1.0)
    szenen = []
    auf = None if probe else Aufnahme(name)
    t0 = auf.start if auf else time.monotonic()
    try:
        ablauf(z, leiste, szenen, t0)
    finally:
        datei = auf.ende(z) if auf else None
        z.ende()
        with open(os.path.join(ZIEL, "szenen.json"), "w") as f:
            json.dump(szenen, f, indent=1)
    if datei:
        print("Aufnahme: %s (%.1f MB)" % (datei, os.path.getsize(datei) / 1e6))
    print("Szenen: %s" % ", ".join("%s %.1f" % (s["name"], s["t"]) for s in szenen))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
