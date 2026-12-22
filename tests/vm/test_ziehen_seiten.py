#!/usr/bin/env python3
"""Ziehen und Ablegen (PLAN.md 3zk, cog-Patch 0025, Paket ab +onehumanity26). Als root in der VM (Profil dev).

WPE WebKit ist ohne DRAG_SUPPORT gebaut: Bis 22.12. ging Ziehen und Ablegen in Seiten gar nicht. Patch 0025 bildet es
mit Skripten in cogs eigener Welt nach, über Kacheln hinweg mit dem Daemon (ziehen.py). Mit dem virtuellen Zeiger
(zeiger.py), Aufteilung Hälften, die Probe-Seite /ziehen.html links („links“) und rechts („rechts“):
- in einer Seite: ein ziehbares Element und ein Bild auf die Ablage, markierten Text ins Feld
- über Kacheln: Element auf die Ablage der anderen Seite (beim Halten ein Ring um das Ziel, danach hat es den Fokus,
  die Quelle erfährt es im dragend), markierten Text in ihr Feld, HTML kommt bereinigt an (keine Skripte, keine
  Ereignis-Attribute, Adressen absolut), ein Verweis als Adresse; auf Stellen, die nichts nehmen, passiert nichts,
  und die Seite sieht dort nur die Typen, nie die Daten (wie im Browser)
- Esc beim Ziehen über der anderen Seite: Ring weg, nichts abgelegt
- markierter Text auf Notizen: steht danach in der Notiz
- Dateien aus Dateien in die Ablage einer Website: Name, Größe, Typ und Inhalt kommen an (Text und Bild); auf einer
  Stelle, die nichts nimmt, sieht die Website die Datei nie, und sie kommt nicht in ihren Upload-Ordner
Gemessen wird der Ring im Abstand links vom Ziel (wie test_ablegen).
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, cog_nr, ctl, finish, info, log_von, png, reports,  # noqa: E402
                 restart_service, screenshot, sh, start_probe_server, state, tasten, tiles, wait_until,
                 wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
D = "/home/one/Dateien"
SEITE = TEST + "/ziehen.html?name="
BRIEF = "Liebe Grüße aus Köln\nzweite Zeile\n"
BILD = png(64, 48, (200, 40, 90))
# Liste der Dateien-Seite (schmal, ohne Seitenleiste): Zeilen ab 130 px, je 34 px hoch (test_ablegen)
ZEILE_X = 200
ZEILEN = {"Bild.png": 147, "Brief.txt": 181}
# Stellen auf /ziehen.html (CSS-px, siehe probe_server.ZIEHEN_HTML)
ELEMENT, HTML, BILD_P, LINK = (100, 50), (100, 130), (80, 220), (50, 292)
TEXT_AB, TEXT_BIS, TEXT_IN = (24, 345), (330, 345), (120, 345)
FELD, ZONE, LEER = (200, 418), (440, 150), (500, 500)


def zeiger(*args, warten=True):
    cmd = ["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
           os.path.join(HERE, "zeiger.py")] + [str(a) for a in args]
    if not warten:
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sh(cmd, check_rc=True)
    return None


def ziehen(von, nach, halten_ms=0, warten=True):
    return zeiger("ziehen", von[0], von[1], nach[0], nach[1], W, H, halten_ms, warten=warten)


def kachel(name):
    for tid, t in tiles().items():
        if t.get("url", "").endswith("name=" + name) and t["visible"]:
            return tid, t["rect"]
    return None


def art_kachel(art):
    for tid, t in tiles().items():
        if t.get("art") == art and t["visible"]:
            return tid, t["rect"]
    return None


def bei(rect, p):
    return rect["x"] + p[0], rect["y"] + p[1]


def neue(n, **bedingung):
    """Meldungen der Probe-Seiten seit n, die zu bedingung passen."""
    return [r for r in reports()[n:] if r.get("seite") == "ziehen"
            and all(r.get(k) == v for k, v in bedingung.items())]


def warte_meldung(n, timeout=6.0, **bedingung):
    m = wait_until(lambda: neue(n, **bedingung), timeout)
    return m[-1] if m else {}


def px(x, y):
    w, _h, raw = _pixels()
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def hell(p):
    return min(p) >= 150


def markieren(rect):
    """Absatz der Seite in rect markieren (Patch 0011), dann ist er ziehbar."""
    ziehen(bei(rect, TEXT_AB), bei(rect, TEXT_BIS))
    time.sleep(0.6)


def hochgeladen():
    """Dateien in den Upload-Ordnern aller Kacheln."""
    _rc, out, _e = sh(["find", D + "/.hochladen", "-type", "f"])
    return sorted(out.splitlines())


def notiz_texte():
    texte = []
    for p in sorted(glob.glob(D + "/Notizen/*.txt")):
        with open(p, "rb") as f:
            texte.append(f.read().decode("utf-8", "replace"))
    return texte


def dateien_vorbereiten():
    for e in os.listdir(D) if os.path.isdir(D) else []:
        p = os.path.join(D, e)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    os.makedirs(D + "/Eingang")
    inhalte = {"Bild.png": BILD, "Brief.txt": BRIEF.encode("utf-8")}
    for alter, name in enumerate(ZEILEN):
        with open(os.path.join(D, "Eingang", name), "wb") as f:
            f.write(inhalte[name])
        t = time.time() - 60 * alter
        os.utime(os.path.join(D, "Eingang", name), (t, t))
    sh(["chown", "-hR", "one:one", D])


def summe(daten):
    s = 0
    for b in daten:
        s = (s * 31 + b) & 0xFFFFFFFF
    return s


def zwei_seiten():
    restart_service()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    n = len(reports())
    ctl("open", SEITE + "links", "--output", "HEADLESS-1")
    ctl("open", SEITE + "rechts", "--output", "HEADLESS-1")
    lk = wait_until(lambda: kachel("links"), 15)
    rk = wait_until(lambda: kachel("rechts"), 15)
    geladen = wait_until(lambda: len(neue(n, art="geladen")) >= 2, 15)
    check("zwei Probe-Seiten nebeneinander", lk and rk and geladen and lk[1]["x"] < rk[1]["x"], (lk, rk))
    time.sleep(1.5)
    return lk, rk


def in_der_seite(lk):
    _l, l = lk
    n = len(reports())
    ziehen(bei(l, ELEMENT), bei(l, ZONE))
    d = warte_meldung(n, name="links", art="drop")
    check("in der Seite: Element auf die Ablage", d.get("text") == "Element links" and "text/plain" in d.get("typen", ""),
          d)
    e = warte_meldung(n, name="links", art="ende", quelle="element")
    check("  dragend an der Quelle mit dropEffect copy", e.get("wirkung") == "copy", e)

    n = len(reports())
    ziehen(bei(l, BILD_P), bei(l, ZONE))
    d = warte_meldung(n, name="links", art="drop")
    check("in der Seite: Bild auf die Ablage bringt seine Adresse", d.get("uri") == TEST + "/ziehen.png", d)

    markieren(l)
    n = len(reports())
    ziehen(bei(l, TEXT_IN), bei(l, FELD))
    f = warte_meldung(n, name="links", art="feld")
    check("in der Seite: markierten Text ins Feld", f.get("wert", "").startswith("Markierbarer Text"), f)


def ueber_kacheln(lk, rk):
    lid, l = lk
    rid, r = rk
    ring = (r["x"] - 3, r["y"] + r["h"] // 2)          # im Abstand links vom Ziel: dort liegt sein Ring
    ring_vorher = px(*ring)

    # Element auf die Ablage rechts, beim Halten der Ring
    n = len(reports())
    z = ziehen(bei(l, ELEMENT), bei(r, ZONE), halten_ms=1500, warten=False)
    time.sleep(1.3)
    ring_waehrend = px(*ring)
    screenshot("ziehen-1-ueber-der-anderen-seite")
    z.wait()
    d = warte_meldung(n, name="rechts", art="drop")
    check("über Kacheln: Element auf die Ablage der anderen Seite",
          d.get("text") == "Element links" and d.get("typen") == "text/plain", d)
    check("  beim Halten ein Ring um das Ziel", not hell(ring_vorher) and hell(ring_waehrend),
          (ring_vorher, ring_waehrend))
    e = warte_meldung(n, name="links", art="ende", quelle="element")
    check("  die Quelle erfährt es (dragend, dropEffect copy)", e.get("wirkung") == "copy", e)
    check("  das Ziel hat danach den Fokus (der Ring bleibt: Fokusrahmen)",
          wait_until(lambda: state().get("focused_tile") == rid, 3), state().get("focused_tile"))

    # markierter Text ins Feld rechts
    markieren(l)
    n = len(reports())
    ziehen(bei(l, TEXT_IN), bei(r, FELD))
    f = warte_meldung(n, name="rechts", art="feld")
    # wie Tippen eingefügt (execCommand, mit Rückgängig), daher inputType insertText statt insertFromDrop
    check("über Kacheln: markierten Text ins Feld der anderen Seite",
          f.get("wert", "").startswith("Markierbarer Text") and f.get("eingabe") in ("insertText", "insertFromDrop"),
          f)

    # HTML kommt bereinigt an
    n = len(reports())
    ziehen(bei(l, HTML), bei(r, ZONE))
    d = warte_meldung(n, name="rechts", art="drop")
    html = d.get("html", "")
    check("über Kacheln: HTML kommt an", "<b>links</b>" in html and d.get("text") == "HTML links", d)
    check("  bereinigt: keine Skripte, Stile oder Ereignis-Attribute, kein javascript:",
          html and not any(s in html.lower() for s in ("script", "style", "onclick", "onerror", "onmouseover",
                                                       "javascript", "boese")), html)
    check("  Adressen absolut (gegen die Adresse der Quelle)", 'href="%s/rel?x=1"' % TEST in html
          and 'src="%s/ziehen.png"' % TEST in html, html)

    # Verweis: seine Adresse
    n = len(reports())
    ziehen(bei(l, LINK), bei(r, ZONE))
    d = warte_meldung(n, name="rechts", art="drop")
    check("über Kacheln: Verweis bringt seine Adresse", d.get("uri") == TEST + "/C.html?von=ziehen", d)
    check("  die Seite links blieb, wo sie war (kein Klick)", kachel("links") is not None, tiles())

    # Stelle, die nichts nimmt (gehalten, bis ihre Antwort da ist): nichts passiert, die Quelle erfährt es
    n = len(reports())
    ziehen(bei(l, ELEMENT), bei(r, LEER), halten_ms=800)
    e = warte_meldung(n, name="links", art="ende", quelle="element")
    check("über Kacheln auf eine Stelle, die nichts nimmt: nichts abgelegt (dropEffect none)",
          e.get("wirkung") == "none" and not neue(n, name="rechts", art="drop"), (e, neue(n, name="rechts")))
    w = neue(n, name="rechts", art="weg")
    check("  die Seite sah dort nur die Typen, nie die Daten (wie im Browser)",
          w and all(m.get("gesehen") == "nichts" for m in w), w)

    # Esc beim Ziehen
    n = len(reports())
    z = ziehen(bei(l, ELEMENT), bei(r, ZONE), halten_ms=2600, warten=False)
    time.sleep(1.3)
    waehrend = px(*ring)
    tasten("-k", "Escape")
    time.sleep(0.8)
    nach_esc = px(*ring)
    z.wait()
    time.sleep(1.0)
    check("Esc beim Ziehen über der anderen Seite: erst mit Ring, nach Esc ohne",
          hell(waehrend) and not hell(nach_esc), (waehrend, nach_esc))
    e = neue(n, name="links", art="ende", quelle="element")
    check("  nichts abgelegt, die Quelle bekommt dragend mit none",
          not neue(n, name="rechts", art="drop") and e and e[-1].get("wirkung") == "none", (e, neue(n, name="rechts")))
    check("  die Ablage rechts bekam dragleave", neue(n, name="rechts", art="verlassen"), neue(n, name="rechts"))

    # Text auf Notizen
    ctl("close", rid)
    wait_until(lambda: kachel("rechts") is None, 5)
    ctl("befehl", "app.oeffnen", "notizen")
    nz = wait_until(lambda: art_kachel("notizen"), 10)
    lk = wait_until(lambda: kachel("links"), 5)
    check("Notizen neben der Seite", nz and lk and nz[1]["x"] > lk[1]["x"], (nz, lk))
    if nz and lk:
        time.sleep(2.0)
        l = lk[1]
        markieren(l)
        ziehen(bei(l, TEXT_IN), (nz[1]["x"] + nz[1]["w"] // 2, nz[1]["y"] + nz[1]["h"] // 2))
        texte = wait_until(lambda: [t for t in notiz_texte() if "Markierbarer Text" in t], 6) or []
        screenshot("ziehen-2-notizen")
        check("markierter Text auf Notizen: steht in der gespeicherten Notiz", len(texte) == 1, notiz_texte())
        check("  Notizen hat den Fokus", state().get("focused_tile") == nz[0], state().get("focused_tile"))


def aus_dateien():
    dateien_vorbereiten()
    restart_service()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    ctl("befehl", "dateien.oeffnen", "ordner=Eingang", "name=Brief.txt")
    dat = wait_until(lambda: art_kachel("dateien"), 15)
    n = len(reports())
    ctl("open", SEITE + "rechts", "--output", "HEADLESS-1")
    rk = wait_until(lambda: kachel("rechts"), 15)
    wait_until(lambda: neue(n, art="geladen"), 10)
    check("Dateien links, Website rechts", dat and rk and dat[1]["x"] < rk[1]["x"], (dat, rk))
    if not (dat and rk):
        return
    time.sleep(2.0)
    d, r = dat[1], rk[1]
    ring = (r["x"] - 3, r["y"] + r["h"] // 2)
    zeile = lambda name: (d["x"] + ZEILE_X, d["y"] + ZEILEN[name])     # noqa: E731

    n = len(reports())
    z = ziehen(zeile("Brief.txt"), bei(r, ZONE), halten_ms=1500, warten=False)
    time.sleep(1.4)
    waehrend = px(*ring)
    screenshot("ziehen-3-datei-ueber-website")
    z.wait()
    m = warte_meldung(n, name="rechts", art="drop")
    try:
        liste = json.loads(m.get("dateien", "[]"))
    except ValueError:
        liste = []
    check("Textdatei aus Dateien in die Ablage der Website: eine Datei, Typ Files", len(liste) == 1
          and "Files" in m.get("typen", ""), m)
    if liste:
        f = liste[0]
        check("  Name, Größe, Typ und Inhalt stimmen", f.get("name") == "Brief.txt"
              and f.get("groesse") == len(BRIEF.encode("utf-8")) and f.get("typ") == "text/plain"
              and f.get("text") == BRIEF, f)
    check("  beim Halten ein Ring um die Website (sie nimmt Dateien)", hell(waehrend), waehrend)
    check("  die Website hat danach den Fokus", wait_until(lambda: state().get("focused_tile") == rk[0], 3),
          state().get("focused_tile"))

    n = len(reports())
    ziehen(zeile("Bild.png"), bei(r, ZONE))
    m = warte_meldung(n, name="rechts", art="drop")
    try:
        liste = json.loads(m.get("dateien", "[]"))
    except ValueError:
        liste = []
    check("Bild aus Dateien: Name, Größe, Typ und Inhalt (Prüfsumme)", len(liste) == 1
          and liste[0].get("name") == "Bild.png" and liste[0].get("groesse") == len(BILD)
          and liste[0].get("typ") == "image/png" and liste[0].get("summe") == summe(BILD), liste)

    n = len(reports())
    vorher = hochgeladen()
    ziehen(zeile("Brief.txt"), bei(r, LEER), halten_ms=1200)
    time.sleep(1.5)
    check("Datei auf eine Stelle der Website, die nichts nimmt: nichts", not neue(n, name="rechts", art="drop"),
          neue(n, name="rechts"))
    w = neue(n, name="rechts", art="weg")
    check("  die Website sah die Datei nie, und sie kam nicht in ihren Upload-Ordner",
          w and all(m.get("gesehen") == "nichts" for m in w) and hochgeladen() == vorher,
          (w, vorher, hochgeladen()))


def main():
    print("Ziehen und Ablegen in Seiten, über Kacheln und aus Dateien (Patch 0025)")
    nr = cog_nr()
    if nr < 26:
        info("cog-Stufe %d: Ziehen und Ablegen erst ab +onehumanity26, übersprungen" % nr)
        finish()
        return
    start_probe_server()
    lk, rk = zwei_seiten()
    if lk and rk:
        check("cog meldet den Kanal zum Daemon", "Ziehen: an, mit Daemon" in log_von("tile-" + lk[0]),
              log_von("tile-" + lk[0])[-600:])
        in_der_seite(lk)
        ueber_kacheln(lk, rk)
    aus_dateien()
    restart_service()
    finish()


if __name__ == "__main__":
    main()
