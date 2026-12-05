"""System-Ebene über allen Kacheln: runde Ecken, Fokusrahmen, Alt+Ziehen.

Eigener Prozess (Wayland-Client, wlr-layer-shell, Ebene "top"), gestartet vom Daemon.
Debians Sway kann keine runden Fensterecken. Diese Ebene legt deshalb an jede Kachelecke
eine kleine Maske in Hintergrundfarbe und zeichnet den Fokusrahmen als runde Linie in den
Abstand. Die Eingabe-Region ist leer: alle Klicks gehen durch die Ebene hindurch.

Nur beim Ziehen (Alt + linke Taste, Sway meldet die Belegung an den Daemon) fängt die
Ebene den Zeiger, zeigt das Zielfeld an und meldet beim Loslassen Start- und Zielpunkt.

Außerdem misst sie den Leerlauf für das automatische Sperren (ext-idle-notify-v1): "leerlauf" im Bild ist die
Zeit in Sekunden (0 = aus); ist sie ohne Eingabe vergangen, meldet die Ebene {"leerlauf": true}.

Protokoll mit dem Daemon: je Zeile ein JSON-Objekt.
  Daemon -> Ebene (stdin):
    {"bild": {"bg": "#rrggbb", "akzent": "#rrggbb", "radius": r,
              "ausgaben": {NAME: {"kacheln": [[x,y,w,h],...], "fokus": [x,y,w,h]|null,
                                  "felder": [[x,y,w,h],...]}},
              "leerlauf": SEKUNDEN}}                                    (Koordinaten je Ausgabe)
    {"fangen": true}
  Ebene -> Daemon (stdout):
    {"bereit": true}
    {"abgelegt": {"von": [AUSGABE, x, y], "nach": [AUSGABE, x, y]}}
    {"abbruch": GRUND}
    {"leerlauf": true}            so lange keine Eingabe wie eingestellt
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

from . import wayland as W

_FARBE = re.compile(r"^#[0-9a-fA-F]{6}$")
NAMESPACE = "onehumanity-ebene"
RING_ABSTAND = 2.0   # Lücke zwischen Kachel und Fokusrahmen (px)
RING_BREITE = 2.5    # Breite des Fokusrahmens (px)
FANG_ZEIT = 8.0
DEBUG = os.environ.get("ONEHUMANITY_EBENE_DEBUG") == "1"      # so lange wartet die Ebene höchstens auf das Loslassen

# wl_seat / wl_pointer
SEAT_GET_POINTER = 0
POINTER_RELEASE = 1
EV_SEAT_CAPABILITIES = 0
CAP_POINTER = 1
EV_PTR_ENTER, EV_PTR_LEAVE, EV_PTR_MOTION, EV_PTR_BUTTON = 0, 1, 2, 3
# ext_idle_notifier_v1 / ext_idle_notification_v1 (Leerlauf fürs automatische Sperren)
IDLE_GET_NOTIFICATION = 1
IDLE_NOTIFICATION_DESTROY = 0
EV_IDLE_IDLED, EV_IDLE_RESUMED = 0, 1
MAX_LEERLAUF = 24 * 3600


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


def zeichne(lw, bild, ausgabe, ziel=None, quelle=None):
    """Malt den Zustand einer Ausgabe. Beim Ziehen: ziel = Feld unter dem Zeiger,
    quelle = Feld, aus dem gezogen wird (wird leicht abgeblasst)."""
    bg = farbe(bild.get("bg", "#000000"))
    akzent = farbe(bild.get("akzent", "#ffffff"))
    radius = float(bild.get("radius", 10))
    a = bild.get("ausgaben", {}).get(ausgabe) or {}
    lw.leeren()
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
    if a.get("fokus"):
        lw.ring(_rect(a["fokus"]), radius, RING_ABSTAND, RING_BREITE, akzent, 0.95)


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
        self.set_input(False)
        c.send(self.surface, W.SURFACE_COMMIT)
        self.w = self.h = 0
        self.buffers = []    # [(id, offset, busy)]
        self.pool = None
        self.mm = None
        self.dirty = True
        self.ziel = None
        self.quelle = None
        self.closed = False

    def set_input(self, fangen):
        c = self.e.c
        region = c.new_id()
        c.send(self.e.compositor, W.COMPOSITOR_CREATE_REGION, W.enc_uint(region))
        if fangen:
            c.send(region, 1, W.enc_int(0) + W.enc_int(0) + W.enc_int(1 << 15) + W.enc_int(1 << 15))  # wl_region.add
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
        try:
            zeichne(lw, self.e.bild, self.out.name, self.ziel, self.quelle)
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
        try:
            self.idle = self.c.bind("ext_idle_notifier_v1", 1)
        except W.WaylandError:
            self.idle = None
        self.leerlauf_s = 0
        self.leerlauf_obj = None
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

    def _leerlauf(self, sekunden):
        """Leerlauf-Meldung neu anlegen (alte Zeit verwerfen); 0 = keine."""
        if sekunden == self.leerlauf_s:
            return
        self.leerlauf_s = sekunden
        if self.leerlauf_obj is not None:
            self.c.send(self.leerlauf_obj, IDLE_NOTIFICATION_DESTROY)
            self.c.handlers.pop(self.leerlauf_obj, None)
            self.leerlauf_obj = None
        if sekunden <= 0:
            return
        if self.idle is None:
            self.melde({"leerlauf_fehlt": True})
            return
        self.leerlauf_obj = self.c.new_id(self._on_leerlauf)
        self.c.send(self.idle, IDLE_GET_NOTIFICATION,
                    W.enc_uint(self.leerlauf_obj) + W.enc_uint(sekunden * 1000) + W.enc_uint(self.seat))

    def _on_leerlauf(self, op, _r):
        if op == EV_IDLE_IDLED:
            self.melde({"leerlauf": True})

    def _flaeche_von_surface(self, sid):
        for f in self.flaechen.values():
            if f.surface == sid:
                return f
        return None

    def _on_pointer(self, op, r):
        if DEBUG:
            sys.stderr.write("ebene: zeiger op=%d fangen=%s\n" % (op, self.fangen))
        if op == EV_PTR_ENTER:
            r.uint()
            f = self._flaeche_von_surface(r.uint())
            x, y = r.int() / 256.0, r.int() / 256.0
            if f is not None:
                self._zeiger(f, x, y)
        elif op == EV_PTR_MOTION:
            r.uint()
            x, y = r.int() / 256.0, r.int() / 256.0
            if self.zeiger is not None:
                self._zeiger(self.zeiger[0], x, y)
        elif op == EV_PTR_BUTTON:
            r.uint(); r.uint()
            button, state = r.uint(), r.uint()
            if not self.fangen:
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
        for f in self.flaechen.values():
            f.set_input(True)
            self.c.send(f.surface, W.SURFACE_COMMIT)
        self.c.roundtrip()
        self.melde({"bereit": True})

    def _ende(self):
        self.fangen = False
        self.von = None
        for f in self.flaechen.values():
            f.set_input(False)
            f.ziel = None
            f.quelle = None
            f.dirty = True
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
            self.pending = True
            sek = self.bild.get("leerlauf", 0)
            if isinstance(sek, int) and not isinstance(sek, bool) and 0 <= sek <= MAX_LEERLAUF:
                self._leerlauf(sek)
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
