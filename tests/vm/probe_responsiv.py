#!/usr/bin/env python3
"""Probe (PLAN.md 3x, Punkt 2 aus 3v): jede System-Seite im Viertel (622 x 356), im Neuntel (410 x 233) und im kleinsten
Feld (320 x 200: Ausgabe 1008 x 700, Neuntel), auf Wunsch schmal und hoch (320 x 624, Spalten). 25 Ansichten: Vorlage,
Dateien, Notizen, Rechner, Store, Inbox, Einstellungen mit allen Bereichen, Ansicht (Text, Bild), Suche (auch mit
Super+N, dann über dem nächsten freien Feld). Nimmt nur das Feld auf (grim -g) und legt die Aufnahmen je Größe zu
Übersichtsblättern zusammen: artifacts/responsiv-<größe>-<n>.png (ohne Beschriftung, die Reihenfolge steht in der
Ausgabe). Kein Test mit Prüfungen: Die Blätter schaut man an.
Als root in der VM (Profil dev), nie in der Anzeige-VM:
  python3 /usr/local/lib/onehumanity-os-tests/probe_responsiv.py [viertel] [neuntel] [kleinst] [spalte]
Ohne Angabe die ersten drei. Am Ende: Kacheln zu, Probe-Dateien weg, Layout full, Dienst neu (Ausgabe 1280 x 800)."""
import os
import struct
import sys
import time
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (ARTIFACTS, RT, ctl, png, restart_service, sh, swaymsg, tastatur_halten, tasten,  # noqa: E402
                 tiles, wait_painted, wait_until, wayland_display)

D = "/home/one/Dateien"
EINST = ["", "netz", "bluetooth", "ton", "darstellung", "leiste", "sperre", "konto", "energie", "sprache", "suche",
         "dateien", "programme", "updates", "info"]
ANSICHTEN = ([("vorlage", ["vorlage.oeffnen"]), ("dateien", ["dateien.oeffnen"]),
              ("notizen", ["app.oeffnen", "notizen"]), ("rechner", ["app.oeffnen", "rechner"]),
              ("store", ["store.oeffnen"]), ("inbox", ["inbox.oeffnen"])]
             + [("einst-" + (b or "start"), ["einstellungen.oeffnen"] + (["bereich=" + b] if b else []))
                for b in EINST]
             + [("ansicht-text", ["datei.oeffnen", "ordner=", "name=probe-text.txt"]),
                ("ansicht-bild", ["datei.oeffnen", "ordner=", "name=probe-bild.png"]),
                ("suche", None), ("suche-neu", None)])
GROESSEN = [("viertel", "1280x800", "quarters", 2, 4), ("neuntel", "1280x800", "ninths", 3, 6),
            ("kleinst", "1008x700", "ninths", 4, 6),
            # schmal und hoch (320 x 624): zeigt, ob weiter unten etwas seitlich übersteht
            ("spalte", "1008x700", "columns", 4, 4, {"vorlage", "dateien", "notizen", "store"} |
             {"einst-" + (b or "start") for b in EINST[1:]})]


def fenster():
    out = []

    def walk(n, output):
        if n.get("type") == "output":
            output = n["name"]
        if n.get("pid") and output != "__i3":
            r = n["rect"]
            out.append({"pid": n["pid"], "rect": (r["x"], r["y"], r["width"], r["height"]),
                        "focused": n.get("focused")})
        for c in n.get("nodes", []) + n.get("floating_nodes", []):
            walk(c, output)

    walk(swaymsg("-t", "get_tree"), None)
    return out


def fokus():
    return next((f for f in fenster() if f["focused"]), None)


def aufnahme(rect):
    """Rohes RGB des Rechtecks (grim -g, PPM)."""
    x, y, w, h = rect
    tmp = RT + "/feld.ppm"
    sh(["grim", "-g", "%d,%d %dx%d" % (x, y, w, h), "-t", "ppm", tmp], user="one",
       env={"WAYLAND_DISPLAY": wayland_display()}, check_rc=True)
    with open(tmp, "rb") as f:
        data = f.read()
    os.unlink(tmp)
    _magic, dims, _maxval, raw = data.split(b"\n", 3)
    gw, gh = map(int, dims.split())
    return gw, gh, raw


def png_rgb(w, h, raw):
    zeilen = b"".join(b"\0" + raw[y * w * 3:(y + 1) * w * 3] for y in range(h))

    def ch(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            ch(b"IDAT", zlib.compress(zeilen, 6)) + ch(b"IEND", b""))


def blatt(name, bilder, spalten):
    """Legt Aufnahmen gleicher Größe in ein Raster (8 px grauer Rand) und schreibt ein PNG."""
    rand = 8
    bw, bh = max(b[0] for b in bilder), max(b[1] for b in bilder)
    zeilen_n = (len(bilder) + spalten - 1) // spalten
    W, H = spalten * (bw + rand) + rand, zeilen_n * (bh + rand) + rand
    leinwand = bytearray(b"\x80\x80\x80" * (W * H))
    for i, (w, h, raw) in enumerate(bilder):
        ox, oy = rand + (i % spalten) * (bw + rand), rand + (i // spalten) * (bh + rand)
        for y in range(h):
            a = ((oy + y) * W + ox) * 3
            leinwand[a:a + w * 3] = raw[y * w * 3:(y + 1) * w * 3]
    pfad = os.path.join(ARTIFACTS, name + ".png")
    with open(pfad, "wb") as f:
        f.write(png_rgb(W, H, bytes(leinwand)))
    print("Blatt: %s (%d x %d, %d Bilder)" % (pfad, W, H, len(bilder)))


def alle_zu():
    for tid in list(tiles()):
        ctl("close", tid)
    wait_until(lambda: not tiles(), 10)


def dateien_anlegen():
    os.makedirs(D, exist_ok=True)
    with open(D + "/probe-text.txt", "w", encoding="utf-8") as f:
        f.write("Probe für Punkt 2: Ein Text mit Umlauten (äöü ß) und einer sehr langen Zeile, die zeigt, ob die "
                "Ansicht umbricht oder seitlich abschneidet. " * 3 + "\n\nZweiter Absatz.\n")
    with open(D + "/probe-bild.png", "wb") as f:
        f.write(png(800, 500, (40, 120, 200)))
    for n in ("probe-text.txt", "probe-bild.png"):
        sh(["chown", "one:one", D + "/" + n])


def dateien_weg():
    for n in ("probe-text.txt", "probe-bild.png"):
        try:
            os.unlink(D + "/" + n)
        except OSError:
            pass


def eine_groesse(gname, aufloesung, layout, spalten, je_blatt, nur_diese=None):
    print("== %s: Ausgabe %s, Layout %s" % (gname, aufloesung, layout))
    swaymsg("output", "HEADLESS-1", "resolution", aufloesung)
    time.sleep(2)
    ctl("layout", layout, "--output", "HEADLESS-1")
    time.sleep(1)
    bilder, legende, feld = [], [], None
    for name, befehl in ANSICHTEN:
        if nur_diese is not None and name not in nur_diese:
            continue
        if befehl is None:          # Suche über der Vorlage (suche) oder mit Super+N über dem nächsten freien Feld
            alle_zu()
            ctl("befehl", "vorlage.oeffnen")
            wait_until(lambda: tiles(), 10)
            time.sleep(1.5)
            ctl("befehl", "suche.neues_fenster" if name == "suche-neu" else "suche.oeffnen")
            time.sleep(1.5)
        else:
            if not name.startswith("einst-") or name == "einst-start" or not any(
                    n.startswith("einst-") for n in legende):
                alle_zu()
            rc, out = ctl("befehl", *befehl)
            if rc != 0:
                print("   %s: Befehl scheitert: %s" % (name, out))
            wait_until(lambda: tiles(), 10)
            wait_until(lambda: (fokus() or {}).get("rect") == feld if feld else fokus(), 10)
            wait_painted()
            time.sleep(1.8)
        f = fokus()
        r = f["rect"] if f else None
        if feld is None and r is not None and name == "vorlage":
            feld = r
        if name == "suche-neu":
            rect = r                                        # die Suche selbst, über dem nächsten freien Feld
        else:
            if r is None or feld is None or r != feld:
                print("   %s: Fenster mit Fokus %s, Feld %s" % (name, r, feld))
            rect = feld or r
        if rect is None:
            continue
        bilder.append(aufnahme(rect))
        legende.append(name)
        if name in ("suche", "suche-neu"):
            tasten("-k", "Escape")
            time.sleep(0.5)
    for i in range(0, len(bilder), je_blatt):
        nr = i // je_blatt + 1
        blatt("responsiv-%s-%d" % (gname, nr), bilder[i:i + je_blatt], spalten)
        print("   Blatt %d: %s" % (nr, ", ".join(legende[i:i + je_blatt])))
    print("   Feld: %s" % (feld,))
    alle_zu()


def main():
    nur = sys.argv[1:] or ["viertel", "neuntel", "kleinst"]   # Größen nach Namen; die Spalte nur auf Wunsch
    restart_service()
    tastatur_halten()
    dateien_anlegen()
    try:
        for g in GROESSEN:
            if g[0] in nur:
                eine_groesse(*g)
    finally:
        alle_zu()
        dateien_weg()
        ctl("layout", "full", "--output", "HEADLESS-1")
        restart_service()


if __name__ == "__main__":
    main()
