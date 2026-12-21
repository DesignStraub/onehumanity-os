"""System-Ebene über allen Kacheln: runde Ecken, Fokusrahmen, Alt+Ziehen, Griffe zum Anpassen der Aufteilung.

Eigener Prozess (Wayland-Client, wlr-layer-shell, Ebene "top"), gestartet vom Daemon.
Debians Sway kann keine runden Fensterecken. Diese Ebene legt deshalb an jede Kachelecke
eine kleine Maske in Hintergrundfarbe und zeichnet den Fokusrahmen als runde Linie in den
Abstand. Die Eingabe-Region ist leer: alle Klicks gehen durch die Ebene hindurch.

Nur beim Ziehen (Alt + linke Taste, Sway meldet die Belegung an den Daemon) fängt die
Ebene den Zeiger, zeigt das Zielfeld an und meldet beim Loslassen Start- und Zielpunkt.

Aufteilung anpassen (Schritt 9): Steht im Bild einer Ausgabe "anpassen", zeichnet die Ebene die Felder als
Umriss und an jeder Teilung einen Griff. Nur die Griff-Streifen fangen die Maus (Eingabe-Region), alles
andere bleibt bedienbar. Beim Ziehen rastet der Griff auf den erlaubten Stufen ein; beim Loslassen meldet die
Ebene die Stufe. Den Entwurf ändert nur der Daemon – danach kommt ein neues Bild.

Freie Felder ("plus" im Bild, auch der ganze leere Bildschirm): feiner Rand und in der Mitte ein Plus. Nur diese
Felder fangen die Maus; darüber hebt sich das Feld wie eine Kachel (eigener Hand-Zeiger, kein Cursor-Thema
nötig), ein Klick (Drücken und Loslassen im selben Feld) wird gemeldet – der Daemon öffnet dort die Suche.
Felder einer Kachel, deren Fenster noch fehlt ("laden" im Bild): nur der feine Rand, bis das Fenster erscheint.

Kopfleiste (PLAN.md 3u, "koepfe" im Bild): im Abstand über jeder Kachel ein Streifen mit einer kleinen Pille. Nur
die Streifen fangen die Maus (wie die Plus-Felder). Ruht der Zeiger dort, meldet die Ebene das alle KOPF_WIEDER
Sekunden ({"kopf": …}; der Daemon lässt cog die Kopfleiste der Kachel zeigen), ein Klick ebenso mit "klick". Drücken
und Ziehen verschiebt die Kachel wie Alt+Ziehen (Start ist ein Punkt in der Kachel unter dem Streifen, gemeldet wird
"abgelegt"). Zieht man an der Kopfleiste selbst (cog), meldet cog dem Daemon, und das Bild nennt Quelle und Ziel
("ziehen", Feldnummern); die Ebene zeichnet sie wie beim Alt+Ziehen.

Außerdem misst sie den Leerlauf (ext-idle-notify-v1): "leerlauf" im Bild ist die Zeit bis zum automatischen
Sperren in Sekunden (0 = aus); ist sie ohne Eingabe vergangen, meldet die Ebene {"leerlauf": true}. Ebenso
"dimmen" und "aus" (Bildschirm dimmen und ausschalten, S0): {"dimmen": true}, {"aus": true}, und die erste Eingabe
danach meldet einmal {"wach": true}. Mit "gedimmt": true im Bild legt sie Schwarz (60 %) über ihr ganzes Bild.

Protokoll mit dem Daemon: je Zeile ein JSON-Objekt.
  Daemon -> Ebene (stdin):
    {"bild": {"bg": "#rrggbb", "akzent": "#rrggbb", "radius": r,
              "ausgaben": {NAME: {"kacheln": [[x,y,w,h],...], "fokus": [x,y,w,h]|null,
                                  "felder": [[x,y,w,h],...], "plus": [[x,y,w,h],...],
                                  "laden": [[x,y,w,h],...],                                    (nur wenn welche)
                                  "ablage": [x,y,w,h],          (Datei aus Dateien gezogen: Ziel, Vorschlag 5)
                                  "neu": [x,y,w,h],             („+“ aus der Leiste gezogen: neues Feld, 3z)
                                  "koepfe": [[x,y,w,h],...],    (Griffe über den Kacheln, Kopfleiste)
                                  "ziehen": {"quelle": i|null, "ziel": i|null},  (an der Kopfleiste gezogen)
                                  "anpassen": {"stand": N, "griffe": [{"nr": i, "achse": "x"|"y",
                                               "linie": px, "von": px, "bis": px,
                                               "stufen": [[EINHEIT, px], ...]}, ...]}}},   (nur beim Anpassen)
              "leerlauf": SEKUNDEN, "dimmen": SEKUNDEN, "aus": SEKUNDEN, "gedimmt": bool}}
                                                                        (Koordinaten je Ausgabe)
    {"fangen": true}
  Ebene -> Daemon (stdout):
    {"bereit": true}
    {"abgelegt": {"von": [AUSGABE, x, y], "nach": [AUSGABE, x, y]}}
    {"teilung": {"ausgabe": AUSGABE, "nr": i, "pos": EINHEIT, "stand": N}}   Griff losgelassen
    {"plus": {"ausgabe": AUSGABE, "x": x, "y": y}}                            Klick auf ein Plus
    {"kopf": {"ausgabe": AUSGABE, "x": x, "y": y[, "klick": true]}}           Zeiger ruht auf einem Griff, Klick
    {"abbruch": GRUND}
    {"leerlauf": true}            so lange keine Eingabe wie eingestellt (ebenso "dimmen", "aus")
    {"wach": true}                erste Eingabe nach "dimmen" oder "aus"
    {"leerlauf_fehlt": true}      der Compositor bietet ext-idle-notify-v1 nicht an
Liest nur Zahlen und Farben aus festem Format, führt nichts aus.
"""
from __future__ import annotations

import json
import mmap
import os
import re
import select
import sys
import time
from collections import namedtuple

from . import wayland as W

_FARBE = re.compile(r"^#[0-9a-fA-F]{6}$")
NAMESPACE = "onehumanity-ebene"
RING_ABSTAND = 2.0   # Lücke zwischen Kachel und Fokusrahmen (px)
RING_BREITE = 2.5    # Breite des Fokusrahmens (px)
FANG_ZEIT = 8.0
DEBUG = os.environ.get("ONEHUMANITY_EBENE_DEBUG") == "1"      # so lange wartet die Ebene höchstens auf das Loslassen

# Griffe (Aufteilung anpassen)
GRIFF_FANG = 18      # so breit fängt ein Griff die Maus (px, mittig auf der Teilung)
PILLE = 44           # Länge des Griffs in der Mitte der Teilung (px; kürzer bei kurzen Teilungen)
MAX_GRIFFE = 64
MAX_STUFEN = 400
WARTE_ZEIT = 1.0     # so lange bleibt die neue Lage nach dem Loslassen stehen, bis das Bild des Daemons kommt
ZEIGER_GROESSE = 24
Griff = namedtuple("Griff", "nr achse linie von bis stufen")
VOLL = ((0, 0, 1 << 15, 1 << 15),)

# Plus in freien Feldern (Maße und Deckkraft wie die Kacheln und die Leiste)
MAX_PLUS = 64
MAX_LOECHER = 4                 # Aussparungen je Ausgabe (Hinweis „Was ist neu?“, offene Suche)
# Griffe über den Kacheln (Kopfleiste)
MAX_KOEPFE = 64
KOPF_PILLE = (36, 52)  # Breite der Pille (px): ruhig, unter dem Zeiger
KOPF_PILLE_H = 4
KOPF_WARTEN = 0.15     # so lange ruht der Zeiger auf dem Griff, bis die Ebene ihn meldet (s)
KOPF_WIEDER = 0.8      # danach so oft, solange er dort bleibt (cog lässt die Kopfleiste so lange stehen)
KOPF_ZUG = 6           # so weit (px) mit gedrückter Taste, dann wird gezogen
KREIS = 64           # Durchmesser des Kreises um das Plus (px); darüber 6 % größer
NEU_TOENUNG = 0.22   # „+“ aus der Leiste gezogen: Tönung des neuen Feldes über dem Fenster (Akzentfarbe)
NEU_KONTUR = 2.0     # ... Kontur in der Farbe des Hintergrunds innen am Rand und um den Kreis (px)
NEU_KONTUR_ALPHA = 0.7
PLUS_ARM = 8         # halbe Länge der Plus-Balken (px)
PLUS_DICKE = 2       # Dicke der Plus-Balken (px)
HELL_AB = 128        # ab dieser Helligkeit gilt der Hintergrund als hell (wie die Leiste, shell.js)
# Hand-Zeiger über einem Plus: "#" schwarz, "." weiß, sonst durchsichtig; Spitze des Zeigefingers = Hotspot
HAND = (
    "     ##         ",
    "    #..#        ",
    "    #..#        ",
    "    #..#        ",
    "    #..#        ",
    "    #..###      ",
    "    #..#..###   ",
    "    #..#..#..## ",
    "    #..#..#..#.#",
    " ## #..#..#..#.#",
    "#..##..#..#..#.#",
    "#...#..........#",
    " #.............#",
    "  #............#",
    "   #...........#",
    "   #..........# ",
    "    #.........# ",
    "    #........#  ",
    "     #.......#  ",
    "     #########  ",
)
ZEIGER_PUNKT = {"x": (ZEIGER_GROESSE // 2, ZEIGER_GROESSE // 2), "y": (ZEIGER_GROESSE // 2, ZEIGER_GROESSE // 2),
                "hand": (5, 0)}

# wl_seat / wl_pointer
SEAT_GET_POINTER = 0
POINTER_SET_CURSOR, POINTER_RELEASE = 0, 1
EV_SEAT_CAPABILITIES = 0
CAP_POINTER = 1
EV_PTR_ENTER, EV_PTR_LEAVE, EV_PTR_MOTION, EV_PTR_BUTTON = 0, 1, 2, 3
# ext_idle_notifier_v1 / ext_idle_notification_v1 (Leerlauf fürs automatische Sperren)
IDLE_GET_NOTIFICATION = 1
IDLE_NOTIFICATION_DESTROY = 0
EV_IDLE_IDLED, EV_IDLE_RESUMED = 0, 1
MAX_LEERLAUF = 24 * 3600
DIMM_ALPHA = 0.6                # Deckkraft der dunklen Fläche beim Dimmen ohne Hintergrundbeleuchtung


# ----------------------------------------------------------------------------
# Zeichnen (reine Funktionen, Unit-Tests in test_ebene.py)
# ----------------------------------------------------------------------------
def farbe(text):
    if not isinstance(text, str) or not _FARBE.match(text):
        raise ValueError("Farbe muss #rrggbb sein")
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def pixel(rgb, alpha):
    """Vormultipliziertes ARGB8888 in Little-Endian-Reihenfolge (B, G, R, A)."""
    a = max(0.0, min(1.0, alpha))
    r, g, b = rgb
    return bytes((int(b * a + 0.5), int(g * a + 0.5), int(r * a + 0.5), int(255 * a + 0.5)))


def abstand_rund(px, py, rect, radius):
    """Vorzeichenbehafteter Abstand von (px,py) zum abgerundeten Rechteck (negativ = innen)."""
    x, y, w, h = rect
    hx, hy = w / 2.0, h / 2.0
    qx = abs(px - (x + hx)) - (hx - radius)
    qy = abs(py - (y + hy)) - (hy - radius)
    ax, ay = max(qx, 0.0), max(qy, 0.0)
    return (ax * ax + ay * ay) ** 0.5 + min(max(qx, qy), 0.0) - radius


def deckung(d):
    """Abstand -> Deckung eines Pixels (0..1), Kante 1 px weich."""
    return max(0.0, min(1.0, 0.5 - d))


class Leinwand:
    """Zeichnet in einen ARGB8888-Puffer (bytearray oder mmap-Ausschnitt)."""

    def __init__(self, buf, w, h, off=0):
        self.buf, self.w, self.h, self.off = buf, w, h, off

    def _setze(self, x, y, px):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = self.off + (y * self.w + x) * 4
            self.buf[i:i + 4] = px

    def _mischen(self, x, y, px):
        """Vormultipliziertes "over": neues Pixel über das vorhandene legen."""
        if 0 <= x < self.w and 0 <= y < self.h:
            i = self.off + (y * self.w + x) * 4
            alt = self.buf[i:i + 4]
            k = 255 - px[3]
            if k == 255:
                return
            self.buf[i:i + 4] = bytes(min(255, px[j] + (alt[j] * k + 127) // 255) for j in range(4))

    def _zeile(self, x0, x1, y, px):
        x0, x1 = max(0, x0), min(self.w, x1)
        if x1 > x0 and 0 <= y < self.h:
            i = self.off + (y * self.w + x0) * 4
            self.buf[i:i + (x1 - x0) * 4] = px * (x1 - x0)

    def leeren(self):
        n = self.w * self.h * 4
        self.buf[self.off:self.off + n] = bytes(n)

    def loch(self, rect):
        """Rechteck ganz durchsichtig (Aussparung: dort liegt der Hinweis „Was ist neu?“ über allem)."""
        x, y, w, h = rect
        leer = bytes(4)
        for yy in range(max(0, y), min(self.h, y + h)):
            self._zeile(x, x + w, yy, leer)

    def abdunkeln(self, alpha):
        """Schwarz mit Deckkraft alpha über alles Vorhandene legen (vormultipliziertes "over"): Farbe × (1 − alpha),
        Deckkraft alpha + Deckkraft × (1 − alpha). Je Kanal über eine Tabelle – schnell genug für den ganzen Schirm."""
        k = 1.0 - max(0.0, min(1.0, alpha))
        farbe = bytes(int(v * k + 0.5) for v in range(256))
        deck = bytes(min(255, int(255 * (1.0 - k) + v * k + 0.5)) for v in range(256))
        a, e = self.off, self.off + self.w * self.h * 4
        for kanal, tabelle in ((0, farbe), (1, farbe), (2, farbe), (3, deck)):
            self.buf[a + kanal:e:4] = bytes(self.buf[a + kanal:e:4]).translate(tabelle)

    def ecken(self, rect, radius, rgb):
        """Deckt die vier Ecken außerhalb des Radius in Hintergrundfarbe ab (innerhalb des Rechtecks)."""
        x, y, w, h = rect
        r = int(min(radius, w // 2, h // 2))
        if r <= 0:
            return
        cache = {}
        for cy in range(r):
            for cx in range(r):
                d = abstand_rund(x + cx + 0.5, y + cy + 0.5, rect, radius)
                a = 1.0 - deckung(d)
                if a <= 0.0:
                    continue
                px = cache.get(a)
                if px is None:
                    px = cache[a] = pixel(rgb, a)
                # gespiegelt in alle vier Ecken
                self._setze(x + cx, y + cy, px)
                self._setze(x + w - 1 - cx, y + cy, px)
                self._setze(x + cx, y + h - 1 - cy, px)
                self._setze(x + w - 1 - cx, y + h - 1 - cy, px)

    def ring(self, rect, radius, abstand, breite, rgb, alpha=1.0):
        """Runde Linie außen um rect: von abstand bis abstand+breite."""
        x, y, w, h = rect
        aussen_d = abstand + breite
        o = (x - aussen_d, y - aussen_d, w + 2 * aussen_d, h + 2 * aussen_d)
        ro = radius + aussen_d
        i = (x - abstand, y - abstand, w + 2 * abstand, h + 2 * abstand)
        ri = radius + abstand
        x0, y0 = int(o[0]) - 1, int(o[1]) - 1
        x1, y1 = int(o[0] + o[2]) + 1, int(o[1] + o[3]) + 1
        ecke = int(ro) + 2

        def a_at(px, py):
            return (deckung(abstand_rund(px, py, o, ro)) - deckung(abstand_rund(px, py, i, ri))) * alpha

        cache = {}

        def px_for(a):
            p = cache.get(a)
            if p is None:
                p = cache[a] = pixel(rgb, a)
            return p

        # Ecken pixelweise
        for (ex, ey) in ((x0, y0), (x1 - ecke, y0), (x0, y1 - ecke), (x1 - ecke, y1 - ecke)):
            for py in range(ey, ey + ecke):
                for px in range(ex, ex + ecke):
                    a = a_at(px + 0.5, py + 0.5)
                    if a > 0.004:
                        self._mischen(px, py, px_for(a))
        # Gerade Stücke: Profil einmal berechnen, dann zeilen- bzw. spaltenweise füllen
        mx, my = x + w / 2.0, y + h / 2.0
        for py in range(y0, int(i[1]) + 2):
            a = a_at(mx, py + 0.5)
            if a > 0.004:
                p = px_for(a)
                self._zeile(x0 + ecke, x1 - ecke, py, p)
                self._zeile(x0 + ecke, x1 - ecke, int(2 * my) - 1 - py, p)
        for px in range(x0, int(i[0]) + 2):
            a = a_at(px + 0.5, my)
            if a > 0.004:
                p = px_for(a)
                for py in range(y0 + ecke, y1 - ecke):
                    self._setze(px, py, p)
                    self._setze(int(2 * mx) - 1 - px, py, p)

    def flaeche(self, rect, radius, rgb, alpha):
        """Gefülltes abgerundetes Rechteck (Zielfeld beim Ziehen)."""
        x, y, w, h = rect
        r = int(radius)
        voll = pixel(rgb, alpha)
        for py in range(y, y + h):
            rand = py < y + r or py >= y + h - r
            if not rand:
                self._zeile(x, x + w, py, voll)
                continue
            for px in list(range(x, x + r + 1)) + list(range(x + w - r - 1, x + w)):
                a = deckung(abstand_rund(px + 0.5, py + 0.5, rect, radius))
                if a > 0:
                    self._setze(px, py, pixel(rgb, alpha * a))
            self._zeile(x + r + 1, x + w - r - 1, py, voll)

    def formen(self, teile, rgb, alpha):
        """Kleine Form aus abgerundeten Rechtecken [(rect, radius), ...] (auch Kreise, auch halbe Pixel) einmal über
        das Vorhandene legen: je Pixel zählt die größte Deckung, Überschneidungen werden nicht doppelt so dicht.
        Pixelweise – nur für kleine Formen (Kreis, Plus)."""
        x0 = int(min(r[0] for r, _ in teile)) - 1
        y0 = int(min(r[1] for r, _ in teile)) - 1
        x1 = int(max(r[0] + r[2] for r, _ in teile)) + 2
        y1 = int(max(r[1] + r[3] for r, _ in teile)) + 2
        cache = {}
        for py in range(y0, y1):
            for px in range(x0, x1):
                a = max(deckung(abstand_rund(px + 0.5, py + 0.5, r, rad)) for r, rad in teile)
                if a <= 0.0:
                    continue
                k = int(a * 64 + 0.5)
                p = cache.get(k)
                if p is None:
                    p = cache[k] = pixel(rgb, alpha * k / 64.0)
                self._mischen(px, py, p)

    def zeilen(self, x, y, n, zeilen):
        """Fertige Pixelzeilen (je n Pixel) mit der linken oberen Ecke bei (x, y) schreiben, am Rand abgeschnitten."""
        x0, x1 = max(0, x), min(self.w, x + n)
        if x1 <= x0:
            return
        for j, z in enumerate(zeilen):
            py = y + j
            if 0 <= py < self.h:
                i = self.off + (py * self.w + x0) * 4
                self.buf[i:i + (x1 - x0) * 4] = z[(x0 - x) * 4:(x1 - x) * 4]


_KREISE = {}


def _kreis_mit_plus(d, grund, vorne, a_kreis, a_plus, a_feld):
    """Kreis (Durchmesser d) mit Plus als fertige Zeilen über der Tönung a_feld des Feldes: (Seitenlänge, Zeilen).
    Pixelweise berechnet, aber nur einmal je Aussehen (gemerkt) – beim Darüberfahren wird nur noch kopiert.
    Gerade Seitenlänge: die Mitte liegt auf einer Pixelkante, die Balken bleiben scharf."""
    key = (d, grund, vorne, a_kreis, a_plus, a_feld)
    s = _KREISE.get(key)
    if s is None:
        n = 2 * (int(d / 2.0) + 2)
        c = n // 2
        lw = Leinwand(bytearray(n * n * 4), n, n)
        if a_feld:
            for py in range(n):
                lw._zeile(0, n, py, pixel(grund, a_feld))
        lw.formen([((c - d / 2.0, c - d / 2.0, d, d), d / 2.0)], grund, a_kreis)
        arm, r = PLUS_ARM, PLUS_DICKE / 2.0
        lw.formen([((c - arm, c - r, 2 * arm, PLUS_DICKE), r), ((c - r, c - arm, PLUS_DICKE, 2 * arm), r)],
                  vorne, a_plus)
        s = (n, [bytes(lw.buf[j * n * 4:(j + 1) * n * 4]) for j in range(n)])
        if len(_KREISE) >= 32:
            _KREISE.clear()
        _KREISE[key] = s
    return s


def hell(rgb):
    """Gilt die Farbe als hell? Wahrgenommene Helligkeit wie helligkeit() in shell.js, Grenze wie bei der Leiste."""
    r, g, b = rgb
    return 0.299 * r + 0.587 * g + 0.114 * b >= HELL_AB


def plus_von(a, schluessel="plus"):
    """Plus-Felder einer Ausgabe aus dem Bild – geprüft (Rechtecke aus ganzen Zahlen); ungültig: keine."""
    roh = a.get(schluessel) if isinstance(a, dict) else None
    if not isinstance(roh, list) or len(roh) > MAX_PLUS:
        return []
    try:
        return [_rect(v) for v in roh]
    except ValueError:
        return []


def laden_von(a):
    """Felder, deren Kachel noch kein Fenster hat ("laden") – geprüft wie die Plus-Felder; ungültig: keine."""
    return plus_von(a, "laden")


def loecher_von(a):
    """Aussparungen einer Ausgabe (Hinweis „Was ist neu?“, offene Suche über der ganzen Fläche) – geprüft; ungültig:
    keine."""
    roh = a.get("loecher") if isinstance(a, dict) else None
    if not isinstance(roh, list) or len(roh) > MAX_LOECHER:
        return ()
    try:
        return tuple(_rect(v) for v in roh)
    except ValueError:
        return ()


def ablage_von(a, schluessel="ablage"):
    """Ziel einer aus Dateien gezogenen Datei (Vorschlag 5) – geprüft; ungültig oder keins: None. Mit schluessel "neu":
    wohin das neue Fenster käme, solange „+“ aus der Leiste gezogen wird (PLAN.md 3z)."""
    roh = a.get(schluessel) if isinstance(a, dict) else None
    if roh is None:
        return None
    try:
        return _rect(roh)
    except ValueError:
        return None


def koepfe_von(a):
    """Griffe über den Kacheln ("koepfe") – geprüft wie die Plus-Felder; ungültig: keine."""
    roh = a.get("koepfe") if isinstance(a, dict) else None
    if not isinstance(roh, list) or len(roh) > MAX_KOEPFE:
        return []
    try:
        return [_rect(v) for v in roh]
    except ValueError:
        return []


def ziehen_von(a):
    """(Ziel, Quelle) beim Ziehen an einer Kopfleiste ("ziehen", Nummern der Felder), geprüft gegen die Felder;
    ungültig oder keins: (None, None)."""
    roh = a.get("ziehen") if isinstance(a, dict) else None
    felder = a.get("felder") if isinstance(a, dict) else None
    if not isinstance(roh, dict) or not isinstance(felder, list):
        return None, None

    def feld(v):
        return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < len(felder) else None
    return feld(roh.get("ziel")), feld(roh.get("quelle"))


def plus_bei(felder, x, y):
    """Index des Plus-Feldes, in dem (x, y) liegt, sonst None."""
    for i, (fx, fy, fw, fh) in enumerate(felder):
        if fx <= x < fx + fw and fy <= y < fy + fh:
            return i
    return None


def eingabe_rects(a):
    """Eingabe-Region einer Ausgabe außerhalb des Alt+Ziehens: Griff-Streifen, Plus-Felder und die Griffe über den
    Kacheln."""
    return tuple(griff_rect(g) for g in griffe_von(a)) + tuple(plus_von(a)) + tuple(koepfe_von(a))


def kopf_pille(streifen, hover=False):
    """Pille eines Griffs über einer Kachel: mittig im Streifen, etwas über der Mitte (der Fokusrahmen liegt unten im
    Abstand). -> (x, y, w, h)"""
    x, y, w, h = streifen
    pw = min(KOPF_PILLE[1 if hover else 0], max(8, w - 16))
    py = y + max(0, (h - KOPF_PILLE_H) // 2 - 1)
    return (x + (w - pw) // 2, py, pw, KOPF_PILLE_H)


def _rand(lw, f, radius, hell_bg):
    """Feld einer Kachel, deren Fenster noch fehlt: nur der feine Rand eines ruhigen freien Feldes, ohne Plus."""
    lw.ring(f, radius, -1.0, 1.0, (0, 0, 0) if hell_bg else (255, 255, 255), 0.10)


def _plus(lw, f, radius, hell_bg, zustand=None):
    """Freies Feld: feiner Rand, in der Mitte ein Kreis mit Plus. zustand "hover": das Feld hebt sich wie eine
    Kachel, "druck": etwas mehr. Auf hellem Hintergrund schwarz getönt, sonst weiß."""
    x, y, w, h = f
    if hell_bg:
        grund, vorne, a_flaeche, a_kreis = (0, 0, 0), (29, 29, 31), (0.04, 0.06), (0.06, 0.12)
    else:
        grund, vorne, a_flaeche, a_kreis = (255, 255, 255), (245, 245, 247), (0.045, 0.08), (0.08, 0.16)
    an = zustand is not None
    a_feld = a_flaeche[zustand == "druck"] if an else 0.0
    if an:
        lw.flaeche(f, radius, grund, a_feld)
    lw.ring(f, radius, -1.0, 1.0, grund, 0.22 if an else 0.10)
    d = min(KREIS * (1.06 if an else 1.0), w - 16, h - 16)
    if d < 24:
        return                           # sehr kleines Feld: nur der Rand
    n, zeilen = _kreis_mit_plus(d, grund, vorne, a_kreis[an], 1.0 if an else 0.5, a_feld)
    lw.zeilen(x + w // 2 - n // 2, y + h // 2 - n // 2, n, zeilen)


def _neues_feld(lw, f, radius, akzent, bg):
    """„+“ aus der Leiste gezogen (PLAN.md 3z): Hier käme das neue Fenster hin. Leicht getönt, mit Rand innen (die
    andere Hälfte grenzt direkt an) und in der Mitte ein Kreis mit Plus (auch in einem freien Feld: die Tönung deckt
    sein eigenes). Rand und Kreis mit Kontur in der Farbe des Hintergrunds wie die Griffe beim Anpassen: So sind sie
    auf hellen wie dunklen Seiten zu sehen (Akzent Weiß über einer weißen Seite allein: nichts, VM-Befund 12.12.)."""
    lw.flaeche(f, radius, akzent, NEU_TOENUNG)
    lw.ring(f, radius, -RING_BREITE - NEU_KONTUR, NEU_KONTUR, bg, NEU_KONTUR_ALPHA)
    lw.ring(f, radius, -RING_BREITE, RING_BREITE, akzent, 0.95)
    x, y, w, h = f
    d = min(KREIS, w - 16, h - 16)
    if d < 24:
        return
    cx, cy, k = x + w / 2.0, y + h / 2.0, d / 2.0 + NEU_KONTUR
    lw.formen([((cx - k, cy - k, 2 * k, 2 * k), k)], bg, NEU_KONTUR_ALPHA)
    lw.formen([((cx - d / 2.0, cy - d / 2.0, d, d), d / 2.0)], akzent, 0.95)
    arm, r = PLUS_ARM * 1.25, PLUS_DICKE * 1.25 / 2.0
    lw.formen([((cx - arm, cy - r, 2 * arm, 2 * r), r), ((cx - r, cy - arm, 2 * r, 2 * arm), r)],
              bg if hell(akzent) else (255, 255, 255), 1.0)


def zeichne(lw, bild, ausgabe, ziel=None, quelle=None, zug=None, hover=None, plus=None, ohne_plus=False, kopf=None):
    """Malt den Zustand einer Ausgabe (_zeichne). Gedimmt (Leerlauf, S0, ohne Hintergrundbeleuchtung): dasselbe Bild
    und Schwarz mit DIMM_ALPHA darüber – runde Ecken, Rahmen und Plus bleiben, nur dunkler. Die Eingabe-Region bleibt,
    wie sie ist; die erste Eingabe hellt wieder auf."""
    _zeichne(lw, bild, ausgabe, ziel, quelle, zug, hover, plus, ohne_plus, kopf)
    for r in loecher_von(bild.get("ausgaben", {}).get(ausgabe) or {}):
        lw.loch(r)
    if bild.get("gedimmt") is True:
        lw.abdunkeln(DIMM_ALPHA)


def _zeichne(lw, bild, ausgabe, ziel=None, quelle=None, zug=None, hover=None, plus=None, ohne_plus=False, kopf=None):
    """Malt den Zustand einer Ausgabe. Beim Ziehen: ziel = Feld unter dem Zeiger,
    quelle = Feld, aus dem gezogen wird (wird leicht abgeblasst).
    Aufteilung anpassen: zug = (nr, pixel) – Griff nr wird gerade dorthin gezogen; hover = nr unter dem Zeiger.
    Freie Felder: plus = (i, "hover"|"druck") für das Plus-Feld unter dem Zeiger; ohne_plus beim Alt+Ziehen.
    Griffe über den Kacheln: kopf = Nummer des Griffs unter dem Zeiger."""
    bg = farbe(bild.get("bg", "#000000"))
    akzent = farbe(bild.get("akzent", "#ffffff"))
    radius = float(bild.get("radius", 10))
    a = bild.get("ausgaben", {}).get(ausgabe) or {}
    lw.leeren()
    if not ohne_plus and ziel is None and quelle is None:
        hb = hell(bg)
        for i, f in enumerate(plus_von(a)):
            _plus(lw, f, radius, hb, plus[1] if plus is not None and plus[0] == i else None)
        for f in laden_von(a):
            _rand(lw, f, radius, hb)
    for k in a.get("kacheln", []):
        lw.ecken(_rect(k), radius, bg)
    if ziel is not None or quelle is not None:
        felder = a.get("felder", [])
        if quelle is not None and quelle != ziel and 0 <= quelle < len(felder):
            lw.flaeche(_rect(felder[quelle]), radius, bg, 0.55)
        if ziel is not None and 0 <= ziel < len(felder):
            f = _rect(felder[ziel])
            lw.flaeche(f, radius, akzent, 0.16)
            lw.ring(f, radius, 0.0 - RING_BREITE, RING_BREITE, akzent, 0.9)
        return
    ab = ablage_von(a)
    if ab is not None:
        # Datei aus Dateien gezogen (Vorschlag 5): Ring wie der Fokusrahmen außen um das Ziel (über hellen Kacheln wäre
        # eine Tönung kaum zu sehen; der Daemon lässt den Fokusrahmen so lange weg). Ein freies Feld zudem getönt.
        if ab in plus_von(a):
            lw.flaeche(ab, radius, akzent, 0.16)
        lw.ring(ab, radius, RING_ABSTAND, RING_BREITE, akzent, 0.95)
    neu = ablage_von(a, "neu")
    if neu is not None:
        _neues_feld(lw, neu, radius, akzent, bg)
    if a.get("fokus"):
        lw.ring(_rect(a["fokus"]), radius, RING_ABSTAND, RING_BREITE, akzent, 0.95)
    hb = hell(bg)
    for i, st in enumerate(koepfe_von(a)):
        an = kopf == i
        pille = kopf_pille(st, an)
        # In Ruhe 40 % (seit 21.12.; vorher 28 % und 22 %: auf Schwarz #454545, 2,2 : 1 – der Griff, an dem man
        # Fenster zieht, ging leicht unter); auf Schwarz jetzt #626262, 3,4 : 1
        lw.formen([(pille, KOPF_PILLE_H / 2.0)], (29, 29, 31) if hb else (245, 245, 247),
                  (0.6 if an else 0.4) if hb else (0.75 if an else 0.4))
    griffe = griffe_von(a)
    if not griffe:
        return
    # Anpassen: alle Felder als feiner Umriss (auch leere sind so zu sehen), dann die Griffe
    for f in a.get("felder", []):
        lw.ring(_rect(f), radius, -1.5, 1.5, akzent, 0.35)
    for g in griffe:
        if zug is not None and zug[0] == g.nr:
            _griff(lw, g, g.linie, akzent, bg, 0.3)
            _griff(lw, g, zug[1], akzent, bg, 1.0, ziehen=True)
        else:
            _griff(lw, g, g.linie, akzent, bg, 1.0 if hover == g.nr else 0.8)


def _griff(lw, g, linie, akzent, bg, staerke, ziehen=False):
    """Linie über die ganze Teilung, in der Mitte ein Griff (mit Kontur in Hintergrundfarbe: sichtbar auf jedem
    Kachelinhalt). Beim Ziehen kräftiger."""
    laenge = g.bis - g.von
    if laenge <= 0:
        return
    dicke = 4 if ziehen else 2
    pl = max(8, min(PILLE, laenge // 3))
    mitte = g.von + laenge // 2
    teile = [((linie - dicke // 2, g.von, dicke, laenge), 1, akzent, (0.9 if ziehen else 0.5) * staerke),
             ((linie - 5, mitte - pl // 2 - 2, 10, pl + 4), 5, bg, 0.85 * staerke),
             ((linie - 3, mitte - pl // 2, 6, pl), 3, akzent, staerke)]
    for (q, l, dq, dl), r, rgb, alpha in teile:
        lw.flaeche((q, l, dq, dl) if g.achse == "x" else (l, q, dl, dq), r, rgb, alpha)


def griffe_von(a):
    """Griffe einer Ausgabe aus dem Bild – geprüft (ganze Zahlen, feste Grenzen); ungültig: keine."""
    an = a.get("anpassen") if isinstance(a, dict) else None
    roh = an.get("griffe") if isinstance(an, dict) else None
    if not isinstance(roh, list) or len(roh) > MAX_GRIFFE:
        return []
    out = []
    for g in roh:
        if not isinstance(g, dict) or g.get("achse") not in ("x", "y"):
            return []
        werte = [g.get(k) for k in ("nr", "linie", "von", "bis")]
        stufen = g.get("stufen")
        if not all(_zahl(v) for v in werte) or not isinstance(stufen, list) or not 0 < len(stufen) <= MAX_STUFEN:
            return []
        if not all(isinstance(st, list) and len(st) == 2 and _zahl(st[0]) and _zahl(st[1]) for st in stufen):
            return []
        nr, linie, von, bis = werte
        out.append(Griff(nr, g["achse"], linie, von, bis, tuple((u, px) for u, px in stufen)))
    return out


def _zahl(v):
    return isinstance(v, int) and not isinstance(v, bool) and -16384 <= v <= 1 << 15


def griff_rect(g):
    """Eingabe-Streifen eines Griffs: die ganze Teilung, GRIFF_FANG breit."""
    if g.achse == "x":
        return (g.linie - GRIFF_FANG // 2, g.von, GRIFF_FANG, max(1, g.bis - g.von))
    return (g.von, g.linie - GRIFF_FANG // 2, max(1, g.bis - g.von), GRIFF_FANG)


def griff_bei(griffe, x, y):
    """Griff, dessen Streifen (x, y) enthält; an Kreuzungen der mit der nächsten Linie. Sonst None."""
    best, bd = None, None
    for g in griffe:
        gx, gy, gw, gh = griff_rect(g)
        if gx <= x < gx + gw and gy <= y < gy + gh:
            d = abs((x if g.achse == "x" else y) - g.linie)
            if bd is None or d < bd:
                best, bd = g, d
    return best


def stufe_bei(g, wert):
    """Nächste erlaubte Stufe (Einheit, Pixel) zur Zeigerlage entlang der Achse des Griffs."""
    return min(g.stufen, key=lambda st: abs(st[1] - wert))


def zeiger_bild(achse, n=ZEIGER_GROESSE):
    """Doppelpfeil als Mauszeiger (ARGB8888, vormultipliziert): weiß mit schwarzem Rand. achse "x" = Teilung
    wandert waagrecht (↔), "y" = senkrecht (↕). Spitze bei 10,5 px, Mitte = Hotspot (n/2, n/2)."""
    m = n / 2.0

    def innen(i, j):
        dx, dy = abs(i + 0.5 - m), abs(j + 0.5 - m)
        if achse == "y":
            dx, dy = dy, dx
        if dy <= 1.5 and dx <= 7.0:
            return True
        return 5.5 <= dx <= 10.5 and dy <= (10.5 - dx) * 1.05
    maske = [[innen(i, j) for i in range(n)] for j in range(n)]
    weiss, schwarz, leer = b"\xff\xff\xff\xff", b"\x00\x00\x00\xff", b"\x00\x00\x00\x00"
    out = bytearray()
    for j in range(n):
        for i in range(n):
            if maske[j][i]:
                out += weiss
            elif any(0 <= j + b < n and 0 <= i + a < n and maske[j + b][i + a]
                     for a in (-1, 0, 1) for b in (-1, 0, 1)):
                out += schwarz
            else:
                out += leer
    return bytes(out)


def zeiger_hand(n=ZEIGER_GROESSE):
    """Hand als Mauszeiger über einem Plus (ARGB8888, vormultipliziert) aus HAND; Hotspot ZEIGER_PUNKT["hand"]."""
    farben = {"#": b"\x00\x00\x00\xff", ".": b"\xff\xff\xff\xff"}
    out = bytearray()
    for j in range(n):
        zeile = HAND[j] if j < len(HAND) else ""
        for i in range(n):
            out += farben.get(zeile[i] if i < len(zeile) else " ", b"\x00\x00\x00\x00")
    return bytes(out)


def _rect(v):
    if not (isinstance(v, list) and len(v) == 4 and all(isinstance(n, int) and not isinstance(n, bool) for n in v)):
        raise ValueError("Rechteck muss [x, y, w, h] aus ganzen Zahlen sein")
    if v[2] <= 0 or v[3] <= 0 or v[2] > 16384 or v[3] > 16384:
        raise ValueError("Rechteck außerhalb des Bereichs")
    return tuple(v)


def feld_bei(felder, x, y):
    """Index des Feldes, in dem (x,y) liegt, sonst das nächste (Abstände zählen zum nächsten Feld)."""
    best, bd = None, None
    for i, f in enumerate(felder):
        fx, fy, fw, fh = f
        dx = max(fx - x, 0, x - (fx + fw - 1))
        dy = max(fy - y, 0, y - (fy + fh - 1))
        d = dx * dx + dy * dy
        if bd is None or d < bd:
            best, bd = i, d
    return best


# ----------------------------------------------------------------------------
# Wayland-Teil (nur in der VM getestet)
# ----------------------------------------------------------------------------
class Flaeche:
    """Eine Layer-Surface je Ausgabe mit zwei Puffern im selben Shared-Memory."""

    def __init__(self, ebene, out):
        self.e, self.out = ebene, out
        c = ebene.c
        self.surface = c.new_id()
        c.send(ebene.compositor, W.COMPOSITOR_CREATE_SURFACE, W.enc_uint(self.surface))
        self.layer = c.new_id(self._on_layer)
        c.send(ebene.layer_shell, W.LAYER_SHELL_GET_LAYER_SURFACE,
               W.enc_uint(self.layer) + W.enc_uint(self.surface) + W.enc_uint(out.id) + W.enc_uint(W.LAYER_TOP)
               + W.enc_string(NAMESPACE))
        c.send(self.layer, W.LS_SET_ANCHOR, W.enc_uint(W.ANCHOR_ALL))
        c.send(self.layer, W.LS_SET_EXCLUSIVE_ZONE, W.enc_int(-1))
        c.send(self.layer, W.LS_SET_KEYBOARD, W.enc_uint(0))
        self.region = ((), ())          # (Eingabe-Rechtecke, Aussparungen), siehe _regionen
        self.set_input(())
        c.send(self.surface, W.SURFACE_COMMIT)
        self.w = self.h = 0
        self.buffers = []    # [(id, offset, busy)]
        self.pool = None
        self.mm = None
        self.dirty = True
        self.ziel = None
        self.quelle = None
        self.hover = None      # Griff unter dem Zeiger (Aufteilung anpassen)
        self.plus = None       # Plus-Feld unter dem Zeiger: (i, "hover"|"druck")
        self.kopf = None       # Griff über einer Kachel unter dem Zeiger (Nummer)
        self.warte = None      # nach dem Loslassen: {"nr", "px", "stand", "bis"} bis das neue Bild kommt
        self.closed = False

    def set_input(self, rects, loecher=()):
        """Eingabe-Region: leer (Klicks gehen durch), VOLL (Alt+Ziehen) oder Griff-Streifen und Plus-Felder, ohne
        die Aussparungen (Klicks auf den Hinweis „Was ist neu?“ gehen an ihn)."""
        c = self.e.c
        region = c.new_id()
        c.send(self.e.compositor, W.COMPOSITOR_CREATE_REGION, W.enc_uint(region))
        for x, y, w, h in rects:
            c.send(region, 1, W.enc_int(x) + W.enc_int(y) + W.enc_int(w) + W.enc_int(h))  # wl_region.add
        for x, y, w, h in loecher:
            c.send(region, 2, W.enc_int(x) + W.enc_int(y) + W.enc_int(w) + W.enc_int(h))  # wl_region.subtract
        c.send(self.surface, W.SURFACE_SET_INPUT_REGION, W.enc_uint(region))
        c.send(region, W.REGION_DESTROY)

    def _on_layer(self, op, r):
        if op == W.EV_LS_CONFIGURE:
            serial, w, h = r.uint(), r.uint(), r.uint()
            self.e.c.send(self.layer, W.LS_ACK_CONFIGURE, W.enc_uint(serial))
            if (w, h) != (self.w, self.h) and w and h:
                self._alloc(w, h)
            self.dirty = True
        elif op == W.EV_LS_CLOSED:
            self.closed = True

    def _alloc(self, w, h):
        c = self.e.c
        for bid, _, _ in self.buffers:
            c.send(bid, W.BUFFER_DESTROY)
        if self.pool:
            c.send(self.pool, W.POOL_DESTROY)
        if self.mm:
            self.mm.close()
        self.w, self.h = w, h
        size = w * h * 4
        fd = os.memfd_create("onehumanity-ebene", os.MFD_CLOEXEC)
        try:
            os.ftruncate(fd, size * 2)
            self.mm = mmap.mmap(fd, size * 2)
            self.pool = c.new_id()
            c.send(self.e.shm, W.SHM_CREATE_POOL, W.enc_uint(self.pool) + W.enc_int(size * 2), fds=[fd])
        finally:
            os.close(fd)
        self.buffers = []
        for k in range(2):
            bid = c.new_id(self._release_handler(k))
            c.send(self.pool, W.POOL_CREATE_BUFFER, W.enc_uint(bid) + W.enc_int(k * size) + W.enc_int(w)
                   + W.enc_int(h) + W.enc_int(w * 4) + W.enc_uint(W.SHM_FORMAT_ARGB8888))
            self.buffers.append([bid, k * size, False])

    def _release_handler(self, k):
        def h(op, r):
            if op == W.EV_BUFFER_RELEASE:
                self.buffers[k][2] = False
                if self.dirty:
                    self.e.pending = True
        return h

    def draw(self):
        if not self.dirty or not self.w or self.closed:
            return
        frei = [b for b in self.buffers if not b[2]]
        if not frei:
            return  # wartet auf release
        b = frei[0]
        lw = Leinwand(self.mm, self.w, self.h, b[1])
        z = self.e.zug
        if z is not None and z["flaeche"] is self:
            zug = (z["griff"].nr, z["px"])
        elif self.warte is not None:
            zug = (self.warte["nr"], self.warte["px"])
        else:
            zug = None
        ziel, quelle = self.ziel, self.quelle
        if not self.e.fangen and ziel is None and quelle is None:
            # Ziehen an einer Kopfleiste (cog meldet dem Daemon): Quelle und Ziel aus dem Bild
            ziel, quelle = ziehen_von((self.e.bild.get("ausgaben") or {}).get(self.out.name) or {})
        try:
            zeichne(lw, self.e.bild, self.out.name, ziel, quelle, zug, self.hover, self.plus, self.e.fangen,
                    self.kopf)
        except ValueError as ex:
            self.e.melde({"abbruch": "ungültiges Bild: %s" % ex})
            lw.leeren()
        c = self.e.c
        c.send(self.surface, W.SURFACE_ATTACH, W.enc_uint(b[0]) + W.enc_int(0) + W.enc_int(0))
        c.send(self.surface, W.SURFACE_DAMAGE_BUFFER, W.enc_int(0) + W.enc_int(0) + W.enc_int(self.w) + W.enc_int(self.h))
        c.send(self.surface, W.SURFACE_COMMIT)
        b[2] = True
        self.dirty = False


class Ebene:
    def __init__(self):
        self.c = W.Connection()
        self.compositor = self.c.bind("wl_compositor", 4)
        self.shm = self.c.bind("wl_shm", 1)
        self.layer_shell = self.c.bind("zwlr_layer_shell_v1", 1)
        self.seat = self.c.bind("wl_seat", 5, self._on_seat)
        self.pointer = None
        self.bild = {}
        self.flaechen = {}
        self.pending = False
        self.fangen = False
        self.fang_bis = 0.0
        self.von = None
        self.zeiger = None   # (flaeche, x, y)
        self.zug = None      # Griff wird gezogen: {"flaeche", "griff", "u", "px", "start", "stand"}
        self.enter_serial = None
        self.zeiger_art = None        # gesetztes Zeigerbild: "x", "y" (Doppelpfeil) oder "hand"
        self.zeiger_flaechen = None   # eigene Zeigerbilder (wl_surface je Art), beim ersten Bedarf angelegt
        self.plus_druck = None        # linke Taste über einem Plus gedrückt: (Fläche, Rechteck des Feldes)
        self.kopf_druck = None        # linke Taste auf einem Griff über einer Kachel: (Fläche, x, y, Streifen)
        self.kopf_ruht = None         # Zeiger auf einem Griff: {"flaeche", "x", "y", "faellig"} (meldet die Ebene)
        self._zeiger_mm = None
        try:
            self.idle = self.c.bind("ext_idle_notifier_v1", 1)
        except W.WaylandError:
            self.idle = None
        # Leerlauf-Meldungen (ext-idle-notify-v1): Name -> [Sekunden, Objekt]. "leerlauf" = automatisch sperren,
        # "dimmen"/"aus" = Bildschirm dimmen und ausschalten (S0). Nach dimmen oder aus meldet die erste Eingabe
        # einmal {"wach": true}.
        self.meldungen = {}
        self.schlaf = False
        self._fehlt_gemeldet = False
        self._sync_outputs()

    def melde(self, obj):
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()

    def _sync_outputs(self):
        """Eine Fläche je Ausgabe. Ändern sich die Ausgaben, startet der Daemon die Ebene neu."""
        for o in W.outputs(self.c):
            if o.name:
                self.flaechen[o.name] = Flaeche(self, o)
        self.c.roundtrip()

    def _on_seat(self, op, r):
        if op == EV_SEAT_CAPABILITIES:
            caps = r.uint()
            if caps & CAP_POINTER and self.pointer is None:
                self.pointer = self.c.new_id(self._on_pointer)
                self.c.send(self.seat, SEAT_GET_POINTER, W.enc_uint(self.pointer))
            elif not caps & CAP_POINTER and self.pointer is not None:
                # Letztes Zeigegerät weg (z. B. Maus abgezogen): das alte wl_pointer ist tot.
                # Beim nächsten Gerät ein neues anfordern.
                self.c.send(self.pointer, POINTER_RELEASE)
                self.c.handlers.pop(self.pointer, None)
                self.pointer = None
                self.zeiger = None

    def _leerlauf(self, sekunden, name="leerlauf"):
        """Leerlauf-Meldung `name` neu anlegen (alte Zeit verwerfen); 0 = keine."""
        alt = self.meldungen.get(name, [0, None])
        if sekunden == alt[0]:
            return
        if alt[1] is not None:
            self.c.send(alt[1], IDLE_NOTIFICATION_DESTROY)
            self.c.handlers.pop(alt[1], None)
        self.meldungen[name] = [sekunden, None]
        if sekunden <= 0:
            return
        if self.idle is None:
            if not self._fehlt_gemeldet:
                self._fehlt_gemeldet = True
                self.melde({"leerlauf_fehlt": True})
            return
        obj = self.c.new_id(lambda op, _r: self._on_leerlauf(name, op))
        self.meldungen[name][1] = obj
        self.c.send(self.idle, IDLE_GET_NOTIFICATION,
                    W.enc_uint(obj) + W.enc_uint(sekunden * 1000) + W.enc_uint(self.seat))

    def _on_leerlauf(self, name, op):
        if op == EV_IDLE_IDLED:
            self.melde({name: True})
            if name in ("dimmen", "aus"):
                self.schlaf = True
        elif op == EV_IDLE_RESUMED and name in ("dimmen", "aus") and self.schlaf:
            self.schlaf = False
            self.melde({"wach": True})

    def _flaeche_von_surface(self, sid):
        for f in self.flaechen.values():
            if f.surface == sid:
                return f
        return None

    def _on_pointer(self, op, r):
        if DEBUG:
            sys.stderr.write("ebene: zeiger op=%d fangen=%s\n" % (op, self.fangen))
        if op == EV_PTR_ENTER:
            self.enter_serial = r.uint()
            self.zeiger_art = None            # neuer Eintritt: Zeigerbild neu setzen
            f = self._flaeche_von_surface(r.uint())
            x, y = r.int() / 256.0, r.int() / 256.0
            if f is not None:
                self._zeiger(f, x, y)
        elif op == EV_PTR_LEAVE:
            if not self.fangen and self.zug is None:
                self.zeiger = None            # der Zeiger ist woanders (ein neues Bild hebt kein Feld mehr hervor)
                self.plus_druck = None
                self.kopf_druck = self.kopf_ruht = None
                for f in self.flaechen.values():
                    if f.hover is not None or f.plus is not None or f.kopf is not None:
                        f.hover = f.plus = f.kopf = None
                        f.dirty = True
                        self.pending = True
        elif op == EV_PTR_MOTION:
            r.uint()
            x, y = r.int() / 256.0, r.int() / 256.0
            if self.zeiger is not None:
                self._zeiger(self.zeiger[0], x, y)
        elif op == EV_PTR_BUTTON:
            r.uint(); r.uint()
            button, state = r.uint(), r.uint()
            if not self.fangen:
                self._griff_taste(button, state)
                return
            if state == 0 and button == W.BTN_LEFT and self.von is not None and self.zeiger is not None:
                f, x, y = self.zeiger
                self.melde({"abgelegt": {"von": list(self.von), "nach": [f.out.name, int(x), int(y)]}})
                self._ende()
            elif state == 1:
                # Taste war schon los, als die Ebene fing: neuer Klick bricht ab
                self.melde({"abbruch": "klick"})
                self._ende()

    def _zeiger(self, f, x, y):
        self.zeiger = (f, x, y)
        if not self.fangen:
            self._griff_zeiger(f, x, y)
            return
        if self.von is None:
            self.von = (f.out.name, int(x), int(y))
            vf = self._felder(f.out.name)
            f.quelle = feld_bei(vf, x, y) if vf else None
            f.dirty = True
        felder = self._felder(f.out.name)
        ziel = feld_bei(felder, x, y) if felder else None
        for g in self.flaechen.values():
            z = ziel if g is f else None
            if g.ziel != z:  # nur neu zeichnen, wenn sich das Zielfeld ändert (nicht bei jeder Bewegung)
                g.ziel = z
                g.dirty = True
        self.pending = True

    # --- Aufteilung anpassen: Griffe ziehen ---------------------------------------------------
    def _griffe(self, name):
        return griffe_von((self.bild.get("ausgaben") or {}).get(name) or {})

    def _stand(self, name):
        an = ((self.bild.get("ausgaben") or {}).get(name) or {}).get("anpassen")
        return an.get("stand") if isinstance(an, dict) else None

    def _griff_zeiger(self, f, x, y):
        z = self.zug
        if z is not None:
            if z["flaeche"] is f:
                u, px = stufe_bei(z["griff"], x if z["griff"].achse == "x" else y)
                if u != z["u"]:
                    z["u"], z["px"] = u, px
                    f.dirty = True
                    self.pending = True
            return
        g = griff_bei(self._griffe(f.out.name), x, y)
        nr = g.nr if g is not None else None
        if nr != f.hover:
            f.hover = nr
            f.dirty = True
            self.pending = True
        if g is not None:
            self._zeigerbild(g.achse)
        self._plus_zeiger(f, x, y)
        self._kopf_zeiger(f, x, y)

    # --- Griffe über den Kacheln (Kopfleiste) ------------------------------------------------------
    def _koepfe(self, name):
        return koepfe_von((self.bild.get("ausgaben") or {}).get(name) or {})

    def _kopf_zeiger(self, f, x, y):
        """Zeiger über der Ebene (kein Ziehen): Griff hervorheben, Verweilen messen; mit gedrückter Taste auf einem
        Griff ab KOPF_ZUG Pixeln die Kachel ziehen."""
        d = self.kopf_druck
        if d is not None and d[0] is f and (x - d[1]) ** 2 + (y - d[2]) ** 2 >= KOPF_ZUG * KOPF_ZUG:
            self._kopf_ziehen(f, x, y)
            return
        i = plus_bei(self._koepfe(f.out.name), x, y)
        for g in self.flaechen.values():
            z = i if g is f else None
            if g.kopf != z:
                g.kopf = z
                g.dirty = True
                self.pending = True
        if i is None:
            self.kopf_ruht = None
            return
        self._zeigerbild("hand")
        r = self.kopf_ruht
        if r is None or r["flaeche"] is not f:
            self.kopf_ruht = {"flaeche": f, "x": x, "y": y, "faellig": time.monotonic() + KOPF_WARTEN}
        else:
            r["x"], r["y"] = x, y

    def _kopf_melden(self, klick=False):
        r = self.kopf_ruht
        if r is None:
            return
        meldung = {"ausgabe": r["flaeche"].out.name, "x": int(r["x"]), "y": int(r["y"])}
        if klick:
            meldung["klick"] = True
        self.melde({"kopf": meldung})
        r["faellig"] = time.monotonic() + KOPF_WIEDER

    def _kopf_ziehen(self, f, x, y):
        """Ziehen am Griff über einer Kachel: wie Alt+Ziehen; der Start ist ein Punkt in der Kachel unter dem Griff
        (dort sucht der Daemon die Kachel, drop_tile)."""
        _f, dx, _dy, st = self.kopf_druck
        self.kopf_druck = self.kopf_ruht = None
        self.fangen = True
        self.fang_bis = time.monotonic() + FANG_ZEIT
        self.zug = None
        self.plus_druck = None
        for g in self.flaechen.values():
            g.plus = g.kopf = None
            g.dirty = True
        sy = st[1] + st[3] + 2
        self.von = (f.out.name, int(dx), int(sy))
        vf = self._felder(f.out.name)
        f.quelle = feld_bei(vf, dx, sy) if vf else None
        self._regionen()
        self._zeiger(f, x, y)

    # --- Plus in freien Feldern ------------------------------------------------------------------
    def _plus(self, name):
        return plus_von((self.bild.get("ausgaben") or {}).get(name) or {})

    def _plus_zustand(self, f, x, y):
        """(i, "hover"|"druck") für das Plus-Feld unter (x, y) auf Fläche f, sonst None. Gedrückt zählt nur im Feld,
        in dem die Taste gedrückt wurde."""
        felder = self._plus(f.out.name)
        i = plus_bei(felder, x, y)
        if i is None:
            return None
        d = self.plus_druck
        return (i, "druck" if d is not None and d[0] is f and d[1] == felder[i] else "hover")

    def _plus_zeiger(self, f, x, y):
        neu = self._plus_zustand(f, x, y)
        for g in self.flaechen.values():
            z = neu if g is f else None
            if g.plus != z:
                g.plus = z
                g.dirty = True
                self.pending = True
        if neu is not None:
            self._zeigerbild("hand")

    def _plus_taste(self, f, x, y, gedrueckt):
        """Linke Taste über einem Plus: Drücken merken; Loslassen im selben Feld ist ein Klick (melden)."""
        felder = self._plus(f.out.name)
        i = plus_bei(felder, x, y)
        if gedrueckt:
            self.plus_druck = (f, felder[i]) if i is not None else None
        else:
            d, self.plus_druck = self.plus_druck, None
            if d is not None and d[0] is f and i is not None and felder[i] == d[1]:
                self.melde({"plus": {"ausgabe": f.out.name, "x": int(x), "y": int(y)}})
        self._plus_zeiger(f, x, y)

    def _griff_taste(self, button, state):
        if button != W.BTN_LEFT or self.zeiger is None:
            return
        f, x, y = self.zeiger
        if self.zug is None and self._kopf_taste(f, x, y, state == 1):
            return
        if state == 0 and self.zug is None:
            self._plus_taste(f, x, y, False)
            return
        if state == 1 and self.zug is None:
            g = griff_bei(self._griffe(f.out.name), x, y)
            if g is None:
                self._plus_taste(f, x, y, True)
                return
            u, px = min(g.stufen, key=lambda st: abs(st[1] - g.linie))
            self.zug = {"flaeche": f, "griff": g, "u": u, "px": px, "start": u, "stand": self._stand(f.out.name)}
            f.warte = None
            f.dirty = True
            self.pending = True
        elif state == 0 and self.zug is not None:
            z, self.zug = self.zug, None
            zf = z["flaeche"]
            if z["u"] != z["start"] and z["stand"] is not None:
                self.melde({"teilung": {"ausgabe": zf.out.name, "nr": z["griff"].nr, "pos": z["u"],
                                        "stand": z["stand"]}})
                zf.warte = {"nr": z["griff"].nr, "px": z["px"], "stand": z["stand"],
                            "bis": time.monotonic() + WARTE_ZEIT}
            zf.dirty = True
            self.pending = True

    def _kopf_taste(self, f, x, y, gedrueckt):
        """Linke Taste auf einem Griff über einer Kachel: Drücken merken (Ziehen beginnt in _kopf_zeiger), Loslassen
        ohne Ziehen ist ein Klick (melden: Fokus und Kopfleiste). True, wenn die Taste dem Griff gehörte."""
        if gedrueckt:
            koepfe = self._koepfe(f.out.name)
            i = plus_bei(koepfe, x, y)
            if i is None:
                self.kopf_druck = None
                return False
            self.kopf_druck = (f, x, y, koepfe[i])
            return True
        d, self.kopf_druck = self.kopf_druck, None
        if d is None:
            return False
        if self.kopf_ruht is None or self.kopf_ruht["flaeche"] is not f:
            self.kopf_ruht = {"flaeche": f, "x": x, "y": y, "faellig": 0.0}
        self._kopf_melden(klick=True)
        return True

    def _zeigerbild(self, art):
        """Eigenes Zeigerbild: Doppelpfeil ("x"/"y") über einem Griff, Hand über einem Plus
        (wl_pointer.set_cursor mit dem Serial des letzten Eintritts; kein Cursor-Thema nötig)."""
        if art == self.zeiger_art or self.pointer is None or self.enter_serial is None:
            return
        if self.zeiger_flaechen is None:
            self._zeiger_anlegen()
        hx, hy = ZEIGER_PUNKT[art]
        self.c.send(self.pointer, POINTER_SET_CURSOR, W.enc_uint(self.enter_serial)
                    + W.enc_uint(self.zeiger_flaechen[art]) + W.enc_int(hx) + W.enc_int(hy))
        self.zeiger_art = art

    def _zeiger_anlegen(self):
        c, n = self.c, ZEIGER_GROESSE
        size = n * n * 4
        bilder = (("x", zeiger_bild("x", n)), ("y", zeiger_bild("y", n)), ("hand", zeiger_hand(n)))
        fd = os.memfd_create("onehumanity-zeiger", os.MFD_CLOEXEC)
        try:
            os.ftruncate(fd, size * len(bilder))
            self._zeiger_mm = mmap.mmap(fd, size * len(bilder))
            pool = c.new_id()
            c.send(self.shm, W.SHM_CREATE_POOL, W.enc_uint(pool) + W.enc_int(size * len(bilder)), fds=[fd])
        finally:
            os.close(fd)
        self.zeiger_flaechen = {}
        for k, (art, bild) in enumerate(bilder):
            self._zeiger_mm[k * size:(k + 1) * size] = bild
            bid = c.new_id()
            c.send(pool, W.POOL_CREATE_BUFFER, W.enc_uint(bid) + W.enc_int(k * size) + W.enc_int(n) + W.enc_int(n)
                   + W.enc_int(n * 4) + W.enc_uint(W.SHM_FORMAT_ARGB8888))
            sid = c.new_id()
            c.send(self.compositor, W.COMPOSITOR_CREATE_SURFACE, W.enc_uint(sid))
            c.send(sid, W.SURFACE_ATTACH, W.enc_uint(bid) + W.enc_int(0) + W.enc_int(0))
            c.send(sid, W.SURFACE_DAMAGE_BUFFER, W.enc_int(0) + W.enc_int(0) + W.enc_int(n) + W.enc_int(n))
            c.send(sid, W.SURFACE_COMMIT)
            self.zeiger_flaechen[art] = sid

    def _regionen(self):
        """Eingabe-Region je Fläche: VOLL beim Alt+Ziehen, sonst Griff-Streifen und Plus-Felder (eingabe_rects)."""
        for f in self.flaechen.values():
            a = (self.bild.get("ausgaben") or {}).get(f.out.name) or {}
            want = (VOLL, ()) if self.fangen else (eingabe_rects(a), loecher_von(a))
            if want != f.region:
                f.region = want
                f.set_input(*want)
                self.c.send(f.surface, W.SURFACE_COMMIT)

    def _neues_bild(self):
        """Neues Bild: Lage nach dem Loslassen aufgeben, sobald der Daemon geantwortet hat; ein Ziehen abbrechen,
        wenn sich der Entwurf inzwischen anders geändert hat oder das Anpassen endete. Das hervorgehobene Plus-Feld
        neu bestimmen (Felder kommen und gehen, z. B. liegt nach dem Klick die Suche darüber)."""
        for f in self.flaechen.values():
            st = self._stand(f.out.name)
            if f.warte is not None and (st is None or st != f.warte["stand"]):
                f.warte = None
            if f.hover is not None and st is None:
                f.hover = None
            p = self.zeiger
            f.plus = self._plus_zustand(f, p[1], p[2]) if p is not None and p[0] is f and not self.fangen else None
            an = p is not None and p[0] is f and not self.fangen
            f.kopf = plus_bei(self._koepfe(f.out.name), p[1], p[2]) if an else None
            if an and f.kopf is None:
                self.kopf_ruht = None
        d = self.plus_druck
        if d is not None and d[1] not in self._plus(d[0].out.name):
            self.plus_druck = None
        z = self.zug
        if z is not None and self._stand(z["flaeche"].out.name) != z["stand"]:
            self.zug = None
        self._regionen()

    def _felder(self, name):
        try:
            return [_rect(v) for v in ((self.bild.get("ausgaben") or {}).get(name) or {}).get("felder", [])]
        except ValueError:
            return []

    def _beginne(self):
        self.fangen = True
        self.fang_bis = time.monotonic() + FANG_ZEIT
        self.von = None
        self.zeiger = None
        self.zug = None
        self.plus_druck = None
        self.kopf_druck = self.kopf_ruht = None
        for f in self.flaechen.values():     # beim Ziehen kein Plus (zeichne ohne_plus) und kein Griff
            f.plus = f.kopf = None
            f.dirty = True
        self.pending = True
        self._regionen()
        self.c.roundtrip()
        self.melde({"bereit": True})

    def _ende(self):
        self.fangen = False
        self.von = None
        for f in self.flaechen.values():
            f.ziel = None
            f.quelle = None
            f.dirty = True
        self._regionen()
        self.pending = True

    def eingabe(self, line):
        try:
            msg = json.loads(line)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        if isinstance(msg.get("bild"), dict):
            self.bild = msg["bild"]
            for f in self.flaechen.values():
                f.dirty = True
            self._neues_bild()
            self.pending = True
            for name in ("leerlauf", "dimmen", "aus"):
                sek = self.bild.get(name, 0)
                if isinstance(sek, int) and not isinstance(sek, bool) and 0 <= sek <= MAX_LEERLAUF:
                    self._leerlauf(sek, name)
        if msg.get("fangen") is True and not self.fangen:
            self._beginne()

    def run(self):
        stdin = sys.stdin.buffer
        rest = b""
        while True:
            for f in self.flaechen.values():
                f.draw()
            self.pending = False
            timeout = None
            if self.fangen:
                timeout = max(0.0, self.fang_bis - time.monotonic())
                if timeout == 0.0:
                    self.melde({"abbruch": "zeit"})
                    self._ende()
                    continue
            jetzt = time.monotonic()
            r = self.kopf_ruht
            if r is not None and not self.fangen and self.kopf_druck is None:
                if r["faellig"] <= jetzt:
                    self._kopf_melden()
                bleibt = max(0.0, r["faellig"] - jetzt)
                timeout = bleibt if timeout is None else min(timeout, bleibt)
            for f in self.flaechen.values():
                if f.warte is not None:
                    if f.warte["bis"] <= jetzt:      # keine Antwort (z. B. unverändert): alte Lage zeigen
                        f.warte = None
                        f.dirty = True
                        self.pending = True
                    else:
                        bleibt = f.warte["bis"] - jetzt
                        timeout = bleibt if timeout is None else min(timeout, bleibt)
            if self.pending:
                continue
            rd, _, _ = select.select([self.c, stdin], [], [], timeout)
            if self.c in rd and not self.c.read():
                return 0
            if stdin in rd:
                data = os.read(stdin.fileno(), 65536)
                if not data:
                    return 0
                rest += data
                if len(rest) > 1 << 20:
                    rest = b""
                while b"\n" in rest:
                    line, rest = rest.split(b"\n", 1)
                    self.eingabe(line.decode("utf-8", "replace"))


def main():
    try:
        e = Ebene()
    except (OSError, W.WaylandError) as ex:
        sys.stderr.write("Ebene: %s\n" % ex)
        return 1
    try:
        return e.run()
    except W.WaylandError as ex:
        sys.stderr.write("Ebene: %s\n" % ex)
        return 1


if __name__ == "__main__":
    sys.exit(main())
