#!/usr/bin/env python3
"""Vorschlag 5 (PLAN.md 3l): eine Datei aus Dateien auf eine andere Kachel ziehen. Als root in der VM (Profil dev).

Mit dem virtuellen Zeiger (zeiger.py ziehen), Aufteilung Hälften, Dateien links (schmal: ohne Seitenleiste):
- Bild auf das freie Feld rechts: beim Halten hebt die System-Ebene das Feld hervor (Ring außen wie der Fokusrahmen,
  das freie Feld getönt); losgelassen öffnet dort eine Ansicht mit dem Bild, danach ohne Ring
- PDF auf diese Ansicht: eine neue Ansicht mit der PDF ersetzt sie
- Esc beim Ziehen über der Ansicht: erst trägt sie den Ring, nach Esc nicht mehr; nichts passiert
Gemessen wird neben dem Zeiger (an seiner Spitze läge der Mauszeiger im Bild) und im Abstand links vom Ziel (Ring).
- Textdatei (mit CRLF) auf Notizen: Der Text steht danach in der Notiz (gespeichert, Zeilenenden \\n)
- ZIP auf Notizen, Bild auf eine Web-Kachel: nichts passiert
"""
import glob
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, info, png, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, tasten, tiles, wait_until, wayland_display)
from probe_server import pdf  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
D = "/home/one/Dateien"
BLAU = (98, 182, 240)
# Liste der Dateien-Seite (schmal, ohne Seitenleiste): Zeilen ab 130 px, je 34 px hoch, nach Namen (dateien.css)
ZEILE_X = 200
ZEILEN = {"Abgelegt.txt": 147, "Bild.png": 181, "Paket.zip": 215, "Plan.pdf": 249}
TEXT = "Abgelegt aus Dateien: Grüße aus Köln\r\nZweite Zeile\r\n"


def zeiger(*args):
    return ["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
            os.path.join(HERE, "zeiger.py")] + [str(a) for a in args]


def vorbereiten():
    for e in os.listdir(D) if os.path.isdir(D) else []:
        p = os.path.join(D, e)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    os.makedirs(D + "/Eingang")
    inhalte = {"Bild.png": png(640, 400, BLAU), "Plan.pdf": pdf("Ablegen-Test"), "Abgelegt.txt": TEXT.encode(),
               "Paket.zip": b"PK\x05\x06" + b"\0" * 18}
    for alter, name in enumerate(ZEILEN):
        with open(os.path.join(D, "Eingang", name), "wb") as f:
            f.write(inhalte[name])
        t = time.time() - 60 * alter
        os.utime(os.path.join(D, "Eingang", name), (t, t))
    sh(["chown", "-hR", "one:one", D])


def kachel(art):
    for tid, t in tiles().items():
        if t.get("art") == art and t["visible"]:
            r = t["rect"]
            return tid, (r["x"], r["y"], r["w"], r["h"]), t
    return None


def px(x, y):
    w, _h, raw = _pixels()
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def abstand(a, b):
    return sum(abs(p - q) for p, q in zip(a, b))


def hell(p):
    return min(p) >= 150


def ziehen(quelle, name, ziel, halten_ms=0, warten=True):
    x, y, _w, _h = quelle
    zx, zy = ziel
    z = subprocess.Popen(zeiger("ziehen", x + ZEILE_X, y + ZEILEN[name], zx, zy, 1280, 800, halten_ms))
    if warten:
        z.wait()
        time.sleep(1.0)
    return z


def notiz_texte():
    texte = []
    for p in sorted(glob.glob(D + "/Notizen/*.txt")):
        with open(p, "rb") as f:
            texte.append(f.read())
    return texte


def main():
    print("Datei aus Dateien auf eine andere Kachel ziehen (Vorschlag 5)")
    vorbereiten()
    start_probe_server()
    restart_service()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    ctl("befehl", "dateien.oeffnen", "ordner=Eingang", "name=Abgelegt.txt")     # zeigt den Eingang
    dat = wait_until(lambda: kachel("dateien"), 15)
    check("Dateien-Kachel links offen (schmal: ohne Seitenleiste)", dat and dat[1][0] < 100 and dat[1][2] < 640, dat)
    time.sleep(2.0)
    _d, quelle, _t = dat
    x, y, w, h = quelle
    rechts = (1280 - x - w, y, w, h)                  # freies Feld rechts (gleich breit, gleicher Rand)
    mitte = (rechts[0] + rechts[2] // 2, rechts[1] + rechts[3] // 2)
    neben = (mitte[0] - 90, mitte[1] - 60)            # im Ziel, nicht unter dem Mauszeiger
    ring = (rechts[0] - 3, mitte[1])                  # im Abstand links vom Ziel: dort liegt sein Ring
    info("Dateien bei %s, freies Feld bei %s" % (quelle, rechts))

    # 1) Bild auf das freie Feld: hervorgehoben, dann Ansicht dort
    vorher, ring_vorher = px(*neben), px(*ring)
    z = ziehen(quelle, "Bild.png", mitte, halten_ms=1500, warten=False)
    time.sleep(1.3)
    waehrend, ring_waehrend = px(*neben), px(*ring)
    screenshot("ablegen-1-ueber-freiem-feld")
    check("beim Ziehen über dem freien Feld: Ring außen und getönt",
          not hell(ring_vorher) and hell(ring_waehrend) and abstand(vorher, waehrend) > 20,
          (ring_vorher, ring_waehrend, vorher, waehrend))
    z.wait()
    a = wait_until(lambda: kachel("ansicht"), 5)
    check("losgelassen: Ansicht mit Bild.png im freien Feld", a and a[2].get("titel") == "Bild.png"
          and a[1] == rechts, a)
    time.sleep(1.5)
    farbe = px(*mitte)
    screenshot("ablegen-2-ansicht")
    check("  zeigt das Bild", abstand(farbe, BLAU) <= 24, farbe)

    # 2) PDF auf die Ansicht: eine neue Ansicht ersetzt sie
    alt = a[0] if a else None
    ziehen(quelle, "Plan.pdf", mitte)
    b = wait_until(lambda: [k for k in [kachel("ansicht")] if k and k[0] != alt], 5)
    b = b[0] if b else None
    check("PDF auf die Ansicht: neue Ansicht mit Plan.pdf an ihrer Stelle", b and b[2].get("titel") == "Plan.pdf"
          and b[1] == rechts and alt not in tiles(), (b, sorted(tiles())))
    check("  sie hat den Fokus", b and state().get("focused_tile") == b[0], state().get("focused_tile"))
    time.sleep(1.5)

    # 3) Esc beim Ziehen: Ring weg, nichts passiert
    offen = sorted(tiles())
    z = ziehen(quelle, "Bild.png", mitte, halten_ms=2600, warten=False)
    time.sleep(1.3)
    waehrend = px(*ring)
    screenshot("ablegen-3-ueber-ansicht")
    tasten("-k", "Escape")
    time.sleep(0.8)
    nach_esc = px(*ring)
    z.wait()
    time.sleep(1.0)
    check("Esc beim Ziehen über der Ansicht: erst mit Ring, nach Esc ohne",
          hell(waehrend) and not hell(nach_esc), (waehrend, nach_esc))
    check("  und losgelassen passiert nichts", sorted(tiles()) == offen and kachel("ansicht")[2].get("titel")
          == "Plan.pdf", sorted(tiles()))

    # 4) Textdatei auf Notizen: Text in der Notiz, gespeichert
    ctl("close", b[0] if b else "")
    wait_until(lambda: not kachel("ansicht"), 5)
    ctl("befehl", "app.oeffnen", "notizen")
    n = wait_until(lambda: kachel("notizen"), 10)
    check("Notizen im rechten Feld", n and n[1] == rechts, n)
    time.sleep(2.0)
    ziehen(quelle, "Abgelegt.txt", mitte)
    texte = wait_until(lambda: [t for t in notiz_texte() if b"Abgelegt aus Dateien" in t], 6) or []
    screenshot("ablegen-4-notizen")
    check("Textdatei auf Notizen: Text steht in der gespeicherten Notiz",
          len(texte) == 1 and "Abgelegt aus Dateien: Grüße aus Köln\nZweite Zeile\n" in texte[0].decode(), texte)
    check("  Zeilenenden \\n (kein \\r)", texte and b"\r" not in texte[0], texte)
    check("  Notizen hat den Fokus", n and state().get("focused_tile") == n[0], state().get("focused_tile"))

    # 5) ZIP auf Notizen: nichts
    vorher_texte, offen = notiz_texte(), sorted(tiles())
    ziehen(quelle, "Paket.zip", mitte)
    time.sleep(1.0)
    check("ZIP auf Notizen: nichts eingefügt, nichts geöffnet",
          notiz_texte() == vorher_texte and sorted(tiles()) == offen, (sorted(tiles()), offen))

    # 6) Bild auf eine Web-Kachel: nichts
    ctl("close", n[0] if n else "")
    wait_until(lambda: not kachel("notizen"), 5)
    ctl("open", TEST + "/A.html", "--output", "HEADLESS-1")
    web = wait_until(lambda: kachel("web"), 10)
    time.sleep(1.5)
    offen = sorted(tiles())
    ziehen(quelle, "Bild.png", mitte)
    check("Bild auf eine Web-Kachel: nichts geöffnet", web and sorted(tiles()) == offen, (sorted(tiles()), offen))

    restart_service()
    finish()


if __name__ == "__main__":
    main()
