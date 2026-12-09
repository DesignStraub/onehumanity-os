#!/usr/bin/env python3
"""Ansicht (7.12.): Dateien öffnen – Bild, Text und PDF je in einer eigenen Kachel. Als root in der VM (Profil dev).

Prüft: Platz daneben (die Aufteilung wächst), Inhalt sichtbar (Pixel), PDF im Betrachter von WebKit in voller Größe,
eigener Prozess mit Inhaltsfilter außerhalb der Web-cgroup, Rolle "ansicht" darf nur lesen, Öffnen aus Dateien
(Enter, Doppelklick) und aus der Suche, dieselbe Datei kein zweites Mal, nicht im gespeicherten Stand. Dazu der
Inhaltsfilter mit einer PDF, deren ganze Seite ein Link ist: In einer Web-Kachel folgt WebKit dem Link (Gegenprobe).
In der Ansicht geht keine Anfrage hinaus; das Ziel öffnet der Daemon in einer Web-Kachel daneben, und die Ansicht
zeigt wieder ihre PDF (vorher: Fehlerseite von cog „blocked by a content blocker“)."""
import json
import os
import shutil
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, http, info, png, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, tasten, tiles, wait_until, wayland_display)
from probe_server import pdf  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
D = "/home/one/Dateien"
BLAU = (98, 182, 240)


def vorbereiten():
    for e in os.listdir(D) if os.path.isdir(D) else []:
        p = os.path.join(D, e)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    os.makedirs(D + "/Eingang")
    jetzt = time.time()
    dateien = [("Notiz.txt", ("Einkauf\n" + "\n".join("Zeile %d: Äpfel, Brot, Kaffee" % i for i in range(1, 30)))
                .encode("utf-8")),
               ("Urlaub.png", png(320, 200, BLAU)),
               ("Plan.pdf", pdf("Ansicht-Test")),
               ("Liste.zip", b"PK\x05\x06" + b"\0" * 18),
               ("Verweis.pdf", pdf("Link", TEST + "/ansicht-link-test"))]
    for i, (name, inhalt) in enumerate(dateien):
        with open(os.path.join(D, "Eingang", name), "wb") as f:
            f.write(inhalt)
        os.utime(os.path.join(D, "Eingang", name), (jetzt - 60 * i, jetzt - 60 * i))   # Reihenfolge der Liste
    sh(["chown", "-hR", "one:one", D])


def zeiger(art, x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), art, str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.5)


def ansichten():
    return {t["id"]: t for t in tiles().values() if t.get("art") == "ansicht"}


def rechteck(t):
    r = t["rect"]
    return r["x"], r["y"], r["w"], r["h"]


def anteil(rect, pruef, raster=4):
    """Anteil der Pixel im Rechteck (jedes raster-te), für die pruef(rgb) gilt."""
    ww, _hh, raw = _pixels()
    x0, y0, w, h = rect
    n = treffer = 0
    for y in range(y0, y0 + h, raster):
        for x in range(x0, x0 + w, raster):
            i = (y * ww + x) * 3
            n += 1
            treffer += bool(pruef(tuple(raw[i:i + 3])))
    return treffer / float(max(n, 1))


def weiss_unten(rect, ab):
    """Gibt es helle Pixel (Seite der PDF) tiefer als ab Pixel unter der Oberkante? Ein Betrachter mit 300 x 150 px
    hätte dort keine."""
    x0, y0, w, h = rect
    return anteil((x0, y0 + ab, w, h - ab), lambda p: min(p) > 235) > 0.05


def oeffnen(name):
    rc, r = ctl("befehl", "datei.oeffnen", "ordner=Eingang", "name=" + name)
    erg = (r or {}).get("ergebnis") or {}
    return rc, erg.get("id"), r


def api(method, path, token, body=None):
    h = {"X-OneHumanity-Token": token}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    st, _, raw = http(method, path, h, data)
    try:
        return st, json.loads(raw)
    except ValueError:
        return st, raw


def ansicht_prozess():
    """(PID, Argumente) des ersten cog einer Ansicht (Token und Kennung im Fragment); (None, []) ohne."""
    _rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/ansicht#token="])
    for pid in out.split():
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                args = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
        except OSError:
            continue
        return int(pid), args
    return None, []


def fehlerseite(rect):
    """Zeigt das Rechteck eine Fehlerseite von cog? Die von cog selbst beginnt mit einem dunkelgrauen Balken „Page load
    error“, die eigene (ab +onehumanity15, Patch 0015) ist fast schwarz (#0c0c0d); der Betrachter der PDF hat oben
    eine helle Werkzeugleiste."""
    x0, y0, w, _h = rect
    oben = (x0, y0, w, 70)
    return (anteil(oben, lambda p: 60 <= min(p) and max(p) <= 110, raster=2) > 0.15
            or anteil(oben, lambda p: max(p) <= 20, raster=2) > 0.9)


def probe_anfragen(pfad):
    """Wie oft beim Testserver pfad angefragt wurde (er merkt sich alle Pfade, /hits)."""
    with urllib.request.urlopen(TEST + "/hits", timeout=5) as r:
        return json.loads(r.read()).count(pfad)


def main():
    print("Ansicht – Dateien öffnen (Bild, Text, PDF)")
    vorbereiten()
    start_probe_server()
    restart_service()
    ctl("befehl", "layout.setzen", "full")
    ctl("befehl", "dateien.oeffnen")
    check("Dateien-Kachel offen", wait_until(
        lambda: [t for t in tiles().values() if t.get("art") == "dateien" and t.get("ready")], 15), tiles())

    # 1. Bild (wie der Knopf „Öffnen“): daneben, die Aufteilung wächst von Voll auf Hälften
    rc, bild, r = oeffnen("Urlaub.png")
    check("datei.oeffnen öffnet eine Ansicht", rc == 0 and bild, r)
    check("Ansicht erscheint", wait_until(lambda: (tiles().get(bild) or {}).get("ready"), 15), tiles())
    o = state()["outputs"][0]
    check("Aufteilung wächst: Voll -> Hälften", o["layout"] == "halves", o["layout"])
    t = tiles().get(bild, {})
    check("Ansicht rechts neben Dateien", t.get("rect", {}).get("x", 0) >= 600, t.get("rect"))
    check("Leiste kennt den Dateinamen", (t.get("art"), t.get("titel")) == ("ansicht", "Urlaub.png"), t)
    check("Ansicht hat den Fokus", state().get("focused_tile") == bild)
    time.sleep(1.5)
    blau = anteil(rechteck(t), lambda p: all(abs(p[i] - BLAU[i]) < 14 for i in range(3)))
    check("Bild sichtbar (blaue Fläche in der Ansicht)", blau > 0.05, round(blau, 3))
    screenshot("ansicht-1-bild")

    # Prozess: eigene Rolle, Inhaltsfilter, nicht in der Web-cgroup, keine Rechte
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/ansicht#token="])
    pids = out.split()
    args = []
    if pids:
        with open("/proc/%s/cmdline" % pids[0], "rb") as f:
            args = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
    url = args[-1] if args else ""
    tok = url.split("#token=", 1)[1].split("&", 1)[0] if "#token=" in url else ""
    kennung = url.split("&ansicht=", 1)[1].split("&", 1)[0] if "&ansicht=" in url else ""
    check("eigener Prozess mit Token (≥ 43 Zeichen) und Kennung (≥ 22)", len(tok) >= 43 and len(kennung) >= 22,
          (len(tok), len(kennung)))
    check("cog mit Inhaltsfilter und ohne Rechte",
          any(a.startswith("--content-filter=") for a in args) and "--set-permissions=none" in args, args[:-1])
    if pids:
        with open("/proc/%s/cgroup" % pids[0]) as f:
            cg = f.read().strip()
        check("Ansicht nicht in der Web-cgroup", "/web" not in cg, cg)
    st, o = api("GET", "/api/ansicht/" + kennung, tok)
    check("Rolle ansicht: liest ihre Datei", st == 200 and isinstance(o, dict) and o.get("name") == "Urlaub.png",
          (st, o))
    for method, path, body in (("GET", "/api/state", None), ("GET", "/api/dateien", None),
                               ("POST", "/api/befehle/kachel.oeffnen", {"url": "https://example.org/"}),
                               ("POST", "/api/befehle/datei.oeffnen", {"ordner": "Eingang", "name": "Plan.pdf"})):
        st, o = api(method, path, tok, body)
        check("Rolle ansicht: %s %s verboten (403)" % (method, path), st == 403, st)
    st, o = api("GET", "/api/ansicht/%s/inhalt" % ("A" * 22), tok)
    check("unbekannte Kennung: 404", st == 404, st)

    # 2. Text: die Aufteilung wächst weiter (Spalten)
    rc, text, r = oeffnen("Notiz.txt")
    check("Text öffnet eine zweite Ansicht", rc == 0 and text and text != bild, r)
    wait_until(lambda: (tiles().get(text) or {}).get("ready"), 15)
    check("Aufteilung: Spalten", state()["outputs"][0]["layout"] == "columns", state()["outputs"][0]["layout"])
    time.sleep(1.5)
    hell = anteil(rechteck(tiles()[text]), lambda p: min(p) > 200, raster=2)
    check("Text sichtbar (helle Schrift auf dunklem Grund)", 0.004 < hell < 0.3, round(hell, 4))
    screenshot("ansicht-2-text")

    # 3. PDF im eingebauten Betrachter, in voller Größe (mit style-src 'self' allein wäre er 300 x 150 px)
    rc, pdf_id, r = oeffnen("Plan.pdf")
    check("PDF öffnet eine dritte Ansicht", rc == 0 and pdf_id, r)
    wait_until(lambda: (tiles().get(pdf_id) or {}).get("ready"), 15)
    check("Aufteilung: Viertel", state()["outputs"][0]["layout"] == "quarters", state()["outputs"][0]["layout"])
    time.sleep(4.0)
    rr = rechteck(tiles()[pdf_id])
    weiss = anteil(rr, lambda p: min(p) > 235)
    check("PDF-Seite sichtbar (weiße Fläche)", weiss > 0.10, round(weiss, 3))
    check("Betrachter in voller Größe (Seite reicht tiefer als 200 px)", weiss_unten(rr, 200), rr)
    screenshot("ansicht-3-pdf")

    # 4. Dieselbe Datei noch einmal: keine neue Kachel, die vorhandene kommt nach vorn
    vorher = sorted(ansichten())
    rc, wieder, r = oeffnen("Urlaub.png")
    check("dieselbe Datei: keine zweite Kachel",
          wieder == bild and (r or {}).get("ergebnis", {}).get("schon_offen") and sorted(ansichten()) == vorher, r)
    check("und sie hat den Fokus", state().get("focused_tile") == bild)

    # 5. Was sich nicht öffnen lässt
    rc, _i, r = oeffnen("Liste.zip")
    check("ZIP lässt sich nicht öffnen (415)", rc != 0 and "cannot_open" in json.dumps(r), r)
    rc, r = ctl("befehl", "datei.oeffnen", "ordner=..", "name=passwd")
    check("Ordner .. abgelehnt", rc != 0 and "bad_name" in json.dumps(r), r)
    check("dabei keine weitere Ansicht", sorted(ansichten()) == vorher)

    # 6. Aus Dateien: Zeile anklicken, Enter
    for tid in list(ansichten()):
        ctl("close", tid)
    wait_until(lambda: not ansichten(), 10)
    ctl("befehl", "layout.setzen", "full")
    time.sleep(1.5)
    d = [t for t in tiles().values() if t.get("art") == "dateien"][0]
    x, y, w, h = rechteck(d)
    zeiger("klick", x + 90, y + 142)                    # links der Eingang (die Kachel beginnt bei „Dateien“)
    # Zeilen nach Namen (dateien.css: ab 130 px, je 34 px): Liste.zip, Notiz.txt, Plan.pdf, Urlaub.png, Verweis.pdf
    zeiger("klick", x + 210 + 200, y + 181)             # zweite Zeile: Notiz
    time.sleep(0.6)
    tasten("-k", "Return")
    check("Enter in Dateien öffnet die gewählte Datei",
          wait_until(lambda: [a for a in ansichten().values() if a.get("titel") == "Notiz.txt"], 10), ansichten())
    time.sleep(1.0)
    screenshot("ansicht-4-enter")
    # Dateien ist jetzt schmal (linke Hälfte): Sie zeigt wieder die Liste, nicht die Vorschau der geöffneten Datei
    d = [t for t in tiles().values() if t.get("art") == "dateien"][0]
    x, y, w, h = rechteck(d)
    # linker Rand des Symbols der Zeile Urlaub (grün, ohne Schrift): Liste 8 px + Zeile 10 px vom Rand der Kachel,
    # vierte Zeile (130 + 3 * 34 = 232, Symbol 22 px in der Mitte)
    gruen = anteil((x + 19, y + 240, 8, 18), lambda p: p[1] > 150 and p[0] < 120 and p[2] < 140, raster=2)
    check("schmale Dateien-Kachel zeigt nach dem Öffnen die Liste (Symbol der Zeile Urlaub)", gruen > 0.6,
          round(gruen, 2))

    # 7. Doppelklick öffnet (schmal: ohne Seitenleiste, die Liste beginnt am Rand); nichts landet im Papierkorb
    zeiger("doppelklick", x + 150, y + 249)             # vierte Zeile: Urlaub
    check("Doppelklick öffnet die Datei",
          wait_until(lambda: [a for a in ansichten().values() if a.get("titel") == "Urlaub.png"], 10), ansichten())
    check("dabei nichts im Papierkorb", os.path.isfile(D + "/Eingang/Urlaub.png")
          and not [e for e in os.listdir(D + "/.papierkorb") if not e.endswith(".json")]
          if os.path.isdir(D + "/.papierkorb") else os.path.isfile(D + "/Eingang/Urlaub.png"))
    time.sleep(1.0)
    screenshot("ansicht-5-doppelklick")

    # 8. Aus der Suche: „plan“, Enter öffnet die PDF gleich (statt sie in Dateien zu zeigen)
    tasten("-P", "Super_L", "-p", "Super_L")
    check("Suche offen", wait_until(lambda: state().get("suche_offen"), 5))
    time.sleep(0.6)
    tasten("plan")
    time.sleep(0.8)
    tasten("-k", "Return")
    check("Suche öffnet die PDF in einer Ansicht",
          wait_until(lambda: [a for a in ansichten().values() if a.get("titel") == "Plan.pdf"], 10), ansichten())
    time.sleep(3.0)
    screenshot("ansicht-6-aus-der-suche")

    # 9. Inhaltsfilter: Link in einer PDF. Gegenprobe in einer Web-Kachel (dort folgt WebKit dem Link).
    for tid in list(tiles()):
        ctl("close", tid)
    wait_until(lambda: not tiles(), 10)
    ctl("befehl", "layout.setzen", "full")
    ctl("open", TEST + "/verweis.pdf", "--output", "HEADLESS-1")
    time.sleep(4.0)
    zeiger("klick", 640, 420)
    gegenprobe = wait_until(lambda: probe_anfragen("/ansicht-link-test-web") > 0, 6)
    info("Gegenprobe: Web-Kachel folgt dem Link der PDF: %s" % ("ja" if gegenprobe else "nein"))
    for tid in list(tiles()):
        ctl("close", tid)
    wait_until(lambda: not tiles(), 10)
    rc, verweis, r = oeffnen("Verweis.pdf")
    wait_until(lambda: (tiles().get(verweis) or {}).get("ready"), 15)
    time.sleep(4.0)
    pid_vorher, _args = ansicht_prozess()
    zeiger("klick", 640, 420)
    ziel = TEST + "/ansicht-link-test"
    web = wait_until(lambda: [t for t in tiles().values() if t.get("art") == "web" and t.get("url") == ziel], 10)
    if gegenprobe:
        check("Link in der PDF einer Ansicht: das Ziel öffnet eine Web-Kachel", bool(web), tiles())
    else:
        info("UNGETESTET: Link in der PDF – auch die Web-Kachel folgte ihm nicht (Klick daneben?)")
    if web:
        w = web[0]
        o = state()["outputs"][0]
        a = tiles().get(verweis) or {}
        check("  daneben: Voll -> Hälften, die Ansicht links, das Ziel rechts",
              o["layout"] == "halves" and a.get("rect", {}).get("x", 9999) < w["rect"]["x"],
              (o["layout"], a.get("rect"), w["rect"]))
        check("  das Ziel hat den Fokus", state().get("focused_tile") == w["id"], state().get("focused_tile"))
        check("  die Ansicht bleibt und startet neu (neuer Prozess)",
              wait_until(lambda: ansicht_prozess()[0] not in (None, pid_vorher), 10), (pid_vorher, ansicht_prozess()))
        pid_neu, args_neu = ansicht_prozess()
        check("  wieder mit Inhaltsfilter und ohne Rechte", any(x.startswith("--content-filter=") for x in args_neu)
              and "--set-permissions=none" in args_neu, args_neu[:-1])
        wait_until(lambda: (tiles().get(verweis) or {}).get("ready"), 15)
        time.sleep(4.0)
        rr = rechteck(tiles()[verweis])
        weiss = anteil(rr, lambda p: min(p) > 235)
        check("  und zeigt wieder ihre PDF (keine Fehlerseite von cog)", weiss > 0.10 and not fehlerseite(rr),
              (round(weiss, 3), fehlerseite(rr)))
        check("  eine Anfrage beim Ziel: von der Web-Kachel (die Ansicht selbst schickt keine, Inhaltsfilter)",
              probe_anfragen("/ansicht-link-test") == 1, probe_anfragen("/ansicht-link-test"))
    screenshot("ansicht-7-link")

    # 10. Nicht im gespeicherten Stand und nicht nach einem Neustart
    time.sleep(1.5)
    with open("/home/one/.local/state/onehumanity-os/zuletzt.json") as f:
        z = f.read()
    check("zuletzt.json ohne Ansicht", '"ansicht"' not in z and "Verweis.pdf" not in z)
    restart_service(keep_state=True)
    time.sleep(3.0)
    check("nach dem Neustart keine Ansicht", not ansichten(), ansichten())
    restart_service()
    finish()


if __name__ == "__main__":
    main()
