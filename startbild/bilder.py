"""Erzeugt die Bilder des Startbilds (PNG) – nur Standardbibliothek, keine Binärdateien im Repo.

  python3 bilder.py ZIELVERZEICHNIS

herz.png   – das One-Humanity-Weltherz (herz.svg, Herz mit Kontinenten), hell auf Schwarz
spur.png   – Spur des Fortschrittsbalkens (abgerundet, gedämpft)
kappe-l.png, kappe-r.png, mitte.png – Füllung: zwei runde Kappen + ein Streifen, den das
             Plymouth-Skript auf die passende Breite streckt (bleibt so bei jeder Breite rund)
"""
import os
import re
import struct
import sys
import zlib

HERZ = (0xF5, 0xF5, 0xF7)   # Weltherz hell auf Schwarz, wie das Apple-Logo beim Start
WEISS = (0xFF, 0xFF, 0xFF)
SPUR = (0x3A, 0x3A, 0x3C)
HERZ_BREITE = 150
BALKEN_B, BALKEN_H = 220, 6
SS = 4  # Kantenglättung: 4 × 4 Abtastpunkte je Pixel


def png(path, w, h, rgba):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\0" + bytes(rgba[y * w * 4:(y + 1) * w * 4]) for y in range(h))
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(data)


def bezier(p0, p1, p2, p3, n=10):
    out = []
    for i in range(1, n + 1):
        t = i / n
        u = 1 - t
        out.append((u * u * u * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t * t * t * p3[0],
                    u * u * u * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t * t * t * p3[1]))
    return out


def svg_pfade(svg_text):
    """SVG-Pfad (Befehle M L H V C S Z, absolut und relativ) -> Liste geschlossener Polygone."""
    ds = re.findall(r'\sd="([^"]*)"', svg_text)
    if len(ds) != 1:
        raise ValueError("erwartet genau einen Pfad im Logo")
    toks = re.findall(r"[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", ds[0])
    polys, cur = [], []
    x = y = sx = sy = 0.0
    last_c2 = None
    i, cmd = 0, None
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if cur:
                    polys.append(cur)
                cur, x, y, last_c2 = [], sx, sy, None
                continue
        if cmd is None or cmd not in "MmLlHhVvCcSs":
            raise ValueError("nicht unterstützter Pfadbefehl: %r" % (cmd,))
        rel = cmd.islower()
        n = {"m": 2, "l": 2, "h": 1, "v": 1, "c": 6, "s": 4}[cmd.lower()]
        a = [float(t) for t in toks[i:i + n]]
        i += n
        c = cmd.lower()
        if c == "m":
            if cur:
                polys.append(cur)
            x, y = (x + a[0], y + a[1]) if rel else (a[0], a[1])
            sx, sy, cur, last_c2 = x, y, [(x, y)], None
            cmd = "l" if rel else "L"  # weitere Zahlenpaare nach M sind Linien
            continue
        if c in "lhv":
            if c == "l":
                x, y = (x + a[0], y + a[1]) if rel else (a[0], a[1])
            elif c == "h":
                x = x + a[0] if rel else a[0]
            else:
                y = y + a[0] if rel else a[0]
            cur.append((x, y))
            last_c2 = None
            continue
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if c == "c":
            c1 = (ox + a[0], oy + a[1])
            c2 = (ox + a[2], oy + a[3])
            end = (ox + a[4], oy + a[5])
        else:  # s: erster Kontrollpunkt = Spiegelung des letzten
            c1 = (2 * x - last_c2[0], 2 * y - last_c2[1]) if last_c2 else (x, y)
            c2 = (ox + a[0], oy + a[1])
            end = (ox + a[2], oy + a[3])
        cur += bezier((x, y), c1, c2, end)
        x, y = end
        last_c2 = c2
    if cur:
        polys.append(cur)
    return polys


def fuellen(polys, w, h, farbe):
    """Polygone (Pixelkoordinaten) mit Kantenglättung füllen, Füllregel nonzero (wie SVG) -> RGBA-Bytes."""
    if polys and isinstance(polys[0][0], (int, float)):
        polys = [polys]
    cov = [0] * (w * h)
    kanten = [(p, q) for poly in polys for p, q in zip(poly, poly[1:] + poly[:1]) if p[1] != q[1]]
    for sy in range(h * SS):
        y = (sy + 0.5) / SS
        xs = []
        for (x0, y0), (x1, y1) in kanten:
            if (y0 <= y < y1) or (y1 <= y < y0):
                xs.append((x0 + (y - y0) * (x1 - x0) / (y1 - y0), 1 if y1 > y0 else -1))
        xs.sort()
        row = (sy // SS) * w
        wind = 0
        for j in range(len(xs) - 1):
            wind += xs[j][1]
            if wind == 0:
                continue
            a, b = xs[j][0], xs[j + 1][0]
            for sx in range(max(0, int(a * SS + 0.5)), min(w * SS, int(b * SS + 0.5))):
                cov[row + sx // SS] += 1
    out = bytearray(w * h * 4)
    for i, c in enumerate(cov):
        out[i * 4:i * 4 + 4] = bytes((farbe[0], farbe[1], farbe[2], min(255, c * 255 // (SS * SS))))
    return out


def kreis(cx, cy, r, n=64):
    import math
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def balken(w, h):
    r = h / 2
    import math
    pts = [(r + r * math.cos(math.pi / 2 + math.pi * i / 32), r + r * math.sin(math.pi / 2 + math.pi * i / 32))
           for i in range(33)]
    pts += [(w - r + r * math.cos(-math.pi / 2 + math.pi * i / 32), r + r * math.sin(-math.pi / 2 + math.pi * i / 32))
            for i in range(33)]
    return pts


def main(ziel):
    os.makedirs(ziel, exist_ok=True)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "herz.svg")) as f:
        polys = svg_pfade(f.read())
    pts = [p for poly in polys for p in poly]
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    y0, y1 = min(p[1] for p in pts), max(p[1] for p in pts)
    k = (HERZ_BREITE - 4) / (x1 - x0)
    w, h = HERZ_BREITE, int((y1 - y0) * k) + 4
    png(os.path.join(ziel, "herz.png"), w, h,
        fuellen([[((x - x0) * k + 2, (y - y0) * k + 2) for x, y in poly] for poly in polys], w, h, HERZ))
    png(os.path.join(ziel, "spur.png"), BALKEN_B, BALKEN_H, fuellen(balken(BALKEN_B, BALKEN_H), BALKEN_B, BALKEN_H, SPUR))
    r = BALKEN_H // 2
    png(os.path.join(ziel, "kappe-l.png"), r, BALKEN_H, fuellen(kreis(r, r, r), r, BALKEN_H, WEISS))
    png(os.path.join(ziel, "kappe-r.png"), r, BALKEN_H, fuellen(kreis(0, r, r), r, BALKEN_H, WEISS))
    png(os.path.join(ziel, "mitte.png"), 1, BALKEN_H, bytes(WEISS + (255,)) * BALKEN_H)


if __name__ == "__main__":
    main(sys.argv[1])
