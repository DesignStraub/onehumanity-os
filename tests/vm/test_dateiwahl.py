#!/usr/bin/env python3
"""Dateien öffnen und speichern in Web-Apps (PLAN.md 3v, 11.12.): Dateiauswahl (K4: Daemon und Dateien-Seite im Modus
„Auswählen“, cog-Patch 0001) und Downloads der Seite nach einem Klick (cog-Patch 0019, Paket ab +onehumanity19). Als
root in der VM (Profil dev), headless, eine Kachel im Layout „full“, mit dem virtuellen Zeiger (zeiger.py) und wtype.

Lage in der Auswahl (dateien.css, wie test_dateien_neu): Seitenleiste 210 px, Zeilen der Liste ab 130 px, je 34 px
(Mitte der ersten bei 147), Ordner zuerst, dann nach Namen. ~/Dateien legt der Test neu an: Bilder/ (blau.png,
rot.png, plan.pdf), Eingang/, notiz.txt, zweite.txt.

Geprüft:
- Klick in ein Dateifeld einer Web-Kachel: Die Auswahl erscheint genau auf dem Feld der Kachel (die Kachel ist so lange
  versteckt), ihr cog startet gleich in dieser Größe, und sie hat den Fokus. Doppelklick auf notiz.txt: Die Seite liest
  genau diese Datei (Name, Größe, Inhalt mit Umlauten und €) und schickt sie als Formular ab; beim Server kommt sie an.
  Im Upload-Ordner der Kachel liegt ein harter Link (gleicher Inode, eigener Unterordner), sonst ist in ~/Dateien nichts
  neu. Danach ist die Auswahl zu, die Kachel wieder ganz da und hat den Fokus.
- Esc in der Auswahl: Die Seite bekommt „cancel“ und keine Datei.
- Mehrfachauswahl mit accept (png, txt): In Bilder nur blau.png und rot.png (die PDF nicht), Strg+A und Enter: beide
  kommen an.
- Schließen der Kachel nimmt ihren Upload-Ordner mit.
- Kleinere Felder (halbes, Viertel, Sechstel, Neuntel): Die Auswahl liegt genau auf dem Feld (nur unter 320 × 200
  etwas größer), Bilder vom halben Feld und vom Neuntel.
- Downloads der Seite (Web-Kachel): Export-Knopf (Blob) nach Klick und nach Leertaste: Datei im Eingang, gleiche
  Bytes. Ohne Klick: abgelehnt, nichts Neues. Je Klick einer (der zweite: abgelehnt). Export 2 s nach dem Klick: geht,
  7 s danach: abgelehnt. Anhang über http nach Klick: geht. data: geht.
- App-Kachel: Export (Blob) nach Klick geht; ein Download aus dem eigenen Paket (oneapp:) nicht („Schema“); das Menü
  bietet zum http(s)-Link keinen Download. Dateifeld der App: dieselbe Auswahl, die App liest notiz.txt (meldet es über
  ihre Adresse, sie erreicht den Testserver nicht).
- der Daemon meldet jeden Download (Journal).
Am Ende ist ~/Dateien bis auf einen leeren Eingang leer (sonst fände test_kontextmenue unser bericht.bin).
"""
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import zipfile
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, STATE_DIR, TEST, check, cog_nr, cog_pids_mit_url, ctl, finish, info, log_von,  # noqa: E402
                 png, reports, restart_service, screenshot, sh, start_probe_server, stop_service, tastatur_halten,
                 tasten, tiles, wait_until, wayland_display, windows)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
D = "/home/one/Dateien"
EINGANG = D + "/Eingang"
HOCH = D + "/.hochladen"
NOTIZ = "K4-INHALT: Grüße, 5 €\n"
EXPORT = b"EXPORT-INHALT\n"
LISTE_X = 210 + 200
ZEILE_Y = 147
FELD_Y = 230                    # im Dateifeld von /upload.html?gross (oben 24 px Rand und die Überschrift)
FELD_Y_KLEIN = 130              # auch in einem Neuntel noch im Dateifeld (es beginnt rund 96 px unter dem Rand)
WAHL_MIN = (320, 200)           # layout.WAHL_MIN: kleinere Felder überragt die Auswahl um ihre Mitte

APP = "k4-test-app"
PAKETE = "/var/tmp/k4-pakete"
INSTALL = ("import sys; sys.path.insert(0, '/usr/local/lib/onehumanity-os/aktuell'); "
           "from onehumanity_os.meine_apps import InstallierteApps; "
           "print(InstallierteApps(sys.argv[1]).installieren(*sys.argv[2:6]))")
APP_HTML = ('<!DOCTYPE html>\n<html lang="de"><head><meta charset="utf-8"><title>K4</title>\n'
            '<link rel="stylesheet" href="app.css"><script src="app.js" defer></script></head><body>\n'
            '<button id="export">Export</button>\n<a id="paket" href="datei.txt" download="paket.txt">Paket</a>\n'
            '<a id="web" href="https://erlaubt.example/k4">Link</a>\n<input id="datei" type="file">\n</body></html>\n')
APP_CSS = ("body{margin:0;font:32px sans-serif}#export,#paket,#web,#datei{display:block;box-sizing:border-box;"
           "width:100%;height:25vh;margin:0;border:0;font:40px sans-serif;color:#111}#export{background:#0a84ff}"
           "#paket{background:#ffd60a}#web{background:#30d158}#datei{background:#bf5af2}\n")
APP_JS = ('"use strict";\ndocument.getElementById("export").addEventListener("click", () => {\n'
          '  const a = document.createElement("a");\n'
          '  a.href = URL.createObjectURL(new Blob(["APP-EXPORT\\n"], {type: "text/plain"}));\n'
          '  a.download = "app-export.txt";\n  document.body.appendChild(a);\n  a.click();\n});\n'
          # Die App erreicht den Testserver nicht (Inhaltsfilter): Sie meldet die gelesene Datei über ihre Adresse,
          # die der Daemon als current_url der Kachel führt (wie in test_a2).
          'const feld = document.getElementById("datei");\n'
          'feld.addEventListener("change", () => {\n'
          '  const f = feld.files[0];\n  if (!f) return;\n  const r = new FileReader();\n'
          '  r.onload = () => { location.href = "ergebnis.html?" + new URLSearchParams({name: f.name, '
          'groesse: String(f.size), inhalt: String(r.result)}); };\n  r.readAsText(f);\n});\n')
ERGEBNIS_HTML = '<!DOCTYPE html>\n<html lang="de"><head><meta charset="utf-8"><title>Ergebnis</title></head><body></body></html>\n'
SYMBOL = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><rect width="40" height="40" rx="9" '
          'fill="#0a84ff"/></svg>')


def zeiger(art, x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), art, str(x), str(y), str(W), str(H)], check_rc=True)


def schreiben(pfad, inhalt):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "wb") as f:
        f.write(inhalt)


def leeren():
    """~/Dateien leer bis auf den Eingang (am Ende auch, sonst fände test_kontextmenue unser bericht.bin)."""
    for e in os.listdir(D) if os.path.isdir(D) else []:
        p = os.path.join(D, e)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    os.makedirs(EINGANG)
    sh(["chown", "-hR", "one:one", D], check_rc=True)


def vorbereiten():
    leeren()
    schreiben(D + "/Bilder/blau.png", png(40, 30, (10, 132, 255)))
    schreiben(D + "/Bilder/rot.png", png(40, 30, (255, 59, 48)))
    schreiben(D + "/Bilder/plan.pdf", b"%PDF-1.4\n% K4\n")
    schreiben(D + "/notiz.txt", NOTIZ.encode("utf-8"))
    schreiben(D + "/zweite.txt", b"zweite\n")
    sh(["chown", "-hR", "one:one", D], check_rc=True)


def bestand():
    """Alle Dateien in ~/Dateien außer dem Upload-Ordner: {Pfad: (Inode, Größe, mtime)}."""
    out = {}
    for wurzel, ordner, dateien in os.walk(D):
        ordner[:] = [o for o in ordner if os.path.join(wurzel, o) != HOCH]
        for n in dateien:
            st = os.lstat(os.path.join(wurzel, n))
            out[os.path.relpath(os.path.join(wurzel, n), D)] = (st.st_ino, st.st_size, st.st_mtime_ns)
    return out


def neue(n, seite, ereignis):
    return [r for r in reports()[n:] if r.get("seite") == seite and r.get("ereignis", ereignis) == ereignis]


def stand():
    rc, r = ctl("befehl", "dateiwahl.stand")              # {"befehl": …, "ergebnis": {…}}
    r = r.get("ergebnis") if rc == 0 and isinstance(r, dict) else None
    return r if isinstance(r, dict) else {}


def pid_mit(marke):
    """PIDs der cog-Prozesse von one mit marke (Bytes) in einem Argument."""
    _rc, out, _e = sh(["pgrep", "-u", "one", "-x", "cog"])
    pids = set()
    for p in out.split():
        try:
            with open("/proc/%s/cmdline" % p, "rb") as f:
                if any(marke in a for a in f.read().split(b"\0")):
                    pids.add(int(p))
        except OSError:
            pass
    return pids


def wahl_fenster():
    """Fenster der Auswahl (cog mit der Seite /dateiwahl), sichtbar; sonst None."""
    pids = pid_mit(b"/dateiwahl#")
    return next((w for w in windows() if w["pid"] in pids and not w["scratch"]), None)


def fenster_der_kachel(tid):
    t = tiles().get(tid)
    pids = set()
    if t and t.get("art") == "app":
        pids = pid_mit(("/apps/%s/" % t.get("app")).encode())
    elif t:
        pids = cog_pids_mit_url(t["url"])
    return next((w for w in windows() if w["pid"] in pids and not w["scratch"]), None)


def rect(tid):
    w = fenster_der_kachel(tid)
    return w["rect"] if w else None


def upload_ordner(tid):
    t = tiles().get(tid)
    for pid in cog_pids_mit_url(t["url"]) if t else ():
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            for a in f.read().split(b"\0"):
                if a.startswith(b"--file-chooser-dir="):
                    return a.split(b"=", 1)[1].decode()
    return None


def im_upload(ordner):
    out = []
    for wurzel, _o, dateien in os.walk(ordner):
        out += [os.path.join(wurzel, n) for n in dateien]
    return sorted(out)


def oeffnen(url):
    rc, t = ctl("open", url)
    if not check("Kachel offen: %s" % url.replace(TEST, ""), rc == 0 and t and t.get("id"), t):
        return None
    tid = t["id"]
    wait_until(lambda: rect(tid), 15)
    return tid


def schliessen(tid):
    ctl("close", tid)
    wait_until(lambda: tid not in tiles(), 10)


def start_groesse(pid):
    """(Breite, Höhe) aus ONEHUMANITY_COG_START_WIDTH/HEIGHT des Prozesses (Patch 0003); None ohne."""
    try:
        with open("/proc/%d/environ" % pid, "rb") as f:
            env = dict(e.split(b"=", 1) for e in f.read().split(b"\0") if b"=" in e)
        return int(env[b"ONEHUMANITY_COG_START_WIDTH"]), int(env[b"ONEHUMANITY_COG_START_HEIGHT"])
    except (OSError, KeyError, ValueError):
        return None


def platz(voll):
    """Wo die Auswahl liegen soll: das Feld; nur ein Feld unter WAHL_MIN überragt sie um dessen Mitte."""
    x, y, w, h = voll
    if w >= WAHL_MIN[0] and h >= WAHL_MIN[1]:
        return voll
    return None


def auswahl_zeigt(tid, voll):
    """Wartet auf die Auswahl für tid; prüft Lage, Startgröße und Fokus. Gibt ihr Fenster zurück (oder None)."""
    if not check("Auswahl offen und gezeigt", wait_until(lambda: stand().get("gezeigt"), 10), stand()):
        return None
    s = stand()
    check("  für diese Kachel", s.get("kachel") == tid, s)
    f = wait_until(wahl_fenster, 10)
    r = f and f["rect"]
    if platz(voll) is not None:
        check("  genau auf dem Feld der Kachel", r == voll, r)
    else:
        mx, my = voll[0] + voll[2] // 2, voll[1] + voll[3] // 2
        check("  Feld kleiner als %d × %d: so groß, über der Mitte des Feldes" % WAHL_MIN,
              r and (r[2], r[3]) == (max(voll[2], WAHL_MIN[0]), max(voll[3], WAHL_MIN[1]))
              and r[0] <= mx <= r[0] + r[2] and r[1] <= my <= r[1] + r[3], (voll, r))
    check("  die Kachel so lange versteckt", wait_until(lambda: rect(tid) is None, 5), rect(tid))
    check("  cog der Auswahl startet in dieser Größe (wie sein Inhalt im Fenster)",
          bool(f) and start_groesse(f["pid"]) == f["inhalt"], f and (f["inhalt"], start_groesse(f["pid"])))
    check("  Fokus in der Auswahl", wait_until(lambda: (wahl_fenster() or {}).get("focused"), 5))
    time.sleep(1.2)                                  # Seite gezeichnet (die Auswahl meldet kein „bereit“)
    return wahl_fenster()


def auswahl_zu(tid, voll):
    check("Auswahl zu", wait_until(lambda: not stand().get("offen") and not wahl_fenster(), 10), stand())
    check("  die Kachel wieder im ganzen Feld", wait_until(lambda: rect(tid) == voll, 5), rect(tid))
    check("  Fokus wieder in der Kachel", wait_until(lambda: (fenster_der_kachel(tid) or {}).get("focused"), 5))


# --- Kleinere Felder -------------------------------------------------------------------------------------------
def kleine_felder():
    print("Auswahl in kleineren Feldern: genau auf dem Feld der Kachel, die Seite passt sich an")
    for layout, bild in (("halves", "dateiwahl-8-halb"), ("quarters", None), ("sixths", None),
                         ("ninths", "dateiwahl-9-neuntel")):
        ctl("layout", layout, "--output", "HEADLESS-1")
        tid = oeffnen(TEST + "/upload.html?gross&nicht_senden")
        if not tid:
            continue
        try:
            time.sleep(1.0)
            voll = rect(tid)
            info("%s: Feld der Kachel %s" % (layout, voll))
            if not voll:
                continue
            zeiger("klick", voll[0] + voll[2] // 2, voll[1] + FELD_Y_KLEIN)
            if auswahl_zeigt(tid, voll) and bild:
                screenshot(bild)
            tasten("-k", "Escape")
            auswahl_zu(tid, voll)
        finally:
            if tid in tiles():
                schliessen(tid)
    ctl("layout", "full", "--output", "HEADLESS-1")


# --- Hochladen -------------------------------------------------------------------------------------------------
def hochladen():
    print("Hochladen: Klick in ein Dateifeld, in der Auswahl notiz.txt wählen")
    vorher = bestand()
    n = len(reports())
    tid = oeffnen(TEST + "/upload.html?gross")
    if not tid:
        return
    try:
        hochladen_in(tid, n, vorher)
    finally:
        if tid in tiles():
            schliessen(tid)


def hochladen_in(tid, n, vorher):
    check("Seite geladen", wait_until(lambda: neue(n, "upload", "geladen"), 15))
    voll = rect(tid)
    info("Kachel bei %s" % (voll,))
    ordner = upload_ordner(tid)
    check("cog mit Upload-Ordner ~/Dateien/.hochladen/<32 hex>",
          ordner and re.fullmatch(re.escape(HOCH) + "/[0-9a-f]{32}", ordner), ordner)
    if not ordner:
        return
    st = os.lstat(ordner)
    check("  ein echter Ordner (0700, one), leer", os.path.isdir(ordner) and not os.path.islink(ordner)
          and st.st_mode & 0o777 == 0o700 and st.st_uid == os.stat(D).st_uid and not im_upload(ordner),
          (oct(st.st_mode), st.st_uid, im_upload(ordner)))
    zeiger("klick", voll[0] + voll[2] // 2, voll[1] + FELD_Y)
    f = auswahl_zeigt(tid, voll)
    s = stand()
    check("  eine Datei, ohne Typen", s.get("mehrfach") is False and s.get("typen") == [], s)
    screenshot("dateiwahl-1-auswahl")
    if not f:
        return
    zeiger("doppelklick", f["rect"][0] + LISTE_X, f["rect"][1] + ZEILE_Y + 34 * 2)     # Bilder, Eingang, notiz.txt
    g = wait_until(lambda: neue(n, "upload", "gelesen"), 10)
    g = g[0] if g else {}
    check("Seite liest notiz.txt: Name, Größe, Inhalt",
          g.get("name") == "notiz.txt" and g.get("groesse") == str(len(NOTIZ.encode())) and g.get("inhalt") == NOTIZ
          and g.get("anzahl") == "1", g)
    p = wait_until(lambda: neue(n, "upload-post", "-"), 10)
    p = p[0] if p else {}
    check("  als Formular beim Server angekommen", p.get("name") == "notiz.txt" and p.get("inhalt") == NOTIZ, p)
    liegt = im_upload(ordner)
    check("Upload-Ordner: genau eine Datei, <16 hex>/notiz.txt",
          len(liegt) == 1 and re.fullmatch(re.escape(ordner) + "/[0-9a-f]{16}/notiz.txt", liegt[0]), liegt)
    if liegt:
        check("  harter Link auf das Original (gleicher Inode)",
              os.stat(liegt[0]).st_ino == os.stat(D + "/notiz.txt").st_ino, liegt)
    check("sonst nichts Neues oder Geändertes in ~/Dateien", bestand() == vorher,
          set(bestand().items()) ^ set(vorher.items()))
    auswahl_zu(tid, voll)
    time.sleep(0.5)
    screenshot("dateiwahl-2-angekommen")
    schliessen(tid)
    check("Kachel zu: Upload-Ordner weg", wait_until(lambda: not os.path.exists(ordner), 10), ordner)
    check("  das Original bleibt", os.path.isfile(D + "/notiz.txt"))
    check("  keine Auswahl mehr offen", not stand().get("offen"), stand())


def abbrechen():
    print("Esc bricht die Auswahl ab")
    n = len(reports())
    tid = oeffnen(TEST + "/upload.html?gross&nicht_senden")
    if not tid:
        return
    try:
        abbrechen_in(tid, n)
    finally:
        schliessen(tid)


def abbrechen_in(tid, n):
    check("Seite geladen", wait_until(lambda: neue(n, "upload", "geladen"), 15))
    voll = rect(tid)
    zeiger("klick", voll[0] + voll[2] // 2, voll[1] + FELD_Y)
    if auswahl_zeigt(tid, voll):
        tasten("-k", "Escape")
        check("Seite bekommt „cancel“", wait_until(lambda: neue(n, "upload", "abbruch"), 10),
              reports()[n:])
        auswahl_zu(tid, voll)
        check("  keine Datei", not neue(n, "upload", "gelesen"), neue(n, "upload", "gelesen"))
        ordner = upload_ordner(tid)
        check("  Upload-Ordner leer", ordner and not im_upload(ordner), ordner and im_upload(ordner))


def mehrfach():
    print("Mehrfachauswahl mit accept (png, txt)")
    n = len(reports())
    tid = oeffnen(TEST + "/upload.html?gross&nicht_senden&mehrfach")
    if not tid:
        return
    try:
        mehrfach_in(tid, n)
    finally:
        schliessen(tid)


def mehrfach_in(tid, n):
    check("Seite geladen", wait_until(lambda: neue(n, "upload", "geladen"), 15))
    voll = rect(tid)
    zeiger("klick", voll[0] + voll[2] // 2, voll[1] + FELD_Y)
    f = auswahl_zeigt(tid, voll)
    s = stand()
    info("Typen laut WebKit: %s" % s.get("typen"))
    check("  mehrere Dateien, Typen aus accept", s.get("mehrfach") is True and "image/png" in (s.get("typen") or []),
          s)
    if f:
        # Das Fenster ist da, bevor die Seite ihre Liste hat (es kommt jetzt gleich in seiner Größe): erst warten. Ein
        # Klick ins Leere und einer auf „Bilder“ wäre nur ein Klick (11.12.: „Bilder“ gewählt, aber nicht offen).
        time.sleep(1.5)
        zeiger("doppelklick", f["rect"][0] + LISTE_X, f["rect"][1] + ZEILE_Y)            # Bilder
        time.sleep(1.0)
        screenshot("dateiwahl-3-mehrfach")
        tasten("-M", "ctrl", "-k", "a", "-m", "ctrl")
        time.sleep(0.4)
        tasten("-k", "Return")
        g = wait_until(lambda: neue(n, "upload", "gelesen"), 10)
        g = g[0] if g else {}
        check("Seite bekommt blau.png und rot.png (die PDF war nicht zu sehen)",
              g.get("anzahl") == "2" and sorted((g.get("namen") or "").split(",")) == ["blau.png", "rot.png"], g)
        auswahl_zu(tid, voll)
        time.sleep(0.5)
        screenshot("dateiwahl-4-mehrfach-angekommen")


# --- Downloads der Seite (Patch 0019) --------------------------------------------------------------------------
def eingang():
    try:
        return set(os.listdir(EINGANG))
    except OSError:
        return set()


def zeilen(tid, marke):
    return [z for z in log_von("tile-" + tid).splitlines() if marke in z]


def export(name, url, ausloesen, erwartet, inhalt=EXPORT, schema="blob", warten=8):
    """Öffnet url, löst aus (klick, taste, nichts), prüft den Eingang. Gibt die Kachel zurück (offen)."""
    print("Download der Seite: %s" % name)
    n = len(reports())
    vor = eingang()
    tid = oeffnen(TEST + url)
    if not tid:
        return None
    check("Seite geladen", wait_until(lambda: neue(n, "export", "geladen"), 15))
    voll = rect(tid)
    if ausloesen == "klick":
        zeiger("klick", voll[0] + voll[2] // 2, voll[1] + voll[3] // 2)
    elif ausloesen == "taste":
        tasten("-k", "space")
    if erwartet:
        neu = wait_until(lambda: eingang() - vor, warten) or set()
        check("  eine neue Datei im Eingang", len(neu) == 1, neu)
        for d in neu:
            with open(os.path.join(EINGANG, d), "rb") as f:
                check("  %s: gleiche Bytes" % d, f.read() == inhalt)
        check("  cog: „Download gestartet: seite %s“" % schema,
              zeilen(tid, "Download gestartet: seite %s (Patch 0019)" % schema), zeilen(tid, "Download"))
    else:
        check("  cog lehnt ab: „ohne Klick“",
              wait_until(lambda: zeilen(tid, "Download der Seite: ohne Klick (Patch 0019)"), warten),
              zeilen(tid, "Download"))
        time.sleep(1.0)
        check("  nichts Neues im Eingang", eingang() == vor, eingang() - vor)
    return tid


def downloads():
    tid = export("Export-Knopf nach Klick (Blob)", "/export.html", "klick", True)
    if tid:
        vor = eingang()
        tasten("-k", "space")                            # der Knopf hat noch den Fokus
        neu = wait_until(lambda: eingang() - vor, 8) or set()
        check("Leertaste auf dem Knopf: noch eine Datei", len(neu) == 1, neu)
        time.sleep(0.5)
        screenshot("dateiwahl-5-export")
        schliessen(tid)
    tid = export("ohne Klick (die Seite lädt 1,5 s nach dem Laden herunter)", "/export.html?selbst", None, False)
    if tid:
        check("  die alte Zeile von Patch 0017 bleibt",
              zeilen(tid, "Download der Seite abgelehnt (Patch 0017)"), zeilen(tid, "Download"))
        schliessen(tid)
    tid = export("zwei Downloads nach einem Klick (der zweite 0,8 s später)", "/export.html?zwei", "klick", True)
    if tid:
        check("  der zweite abgelehnt („ohne Klick“: je Klick einer)",
              wait_until(lambda: zeilen(tid, "Download der Seite: ohne Klick (Patch 0019)"), 5),
              zeilen(tid, "Download"))
        check("  zweiter.txt nicht im Eingang", "zweiter.txt" not in eingang(), sorted(eingang()))
        schliessen(tid)
    tid = export("Export 2 s nach dem Klick", "/export.html?warten=2000", "klick", True)
    if tid:
        schliessen(tid)
    tid = export("Export 7 s nach dem Klick", "/export.html?warten=7000", "klick", False, warten=12)
    if tid:
        schliessen(tid)
    tid = export("Anhang über http nach Klick", "/export.html?anhang", "klick", True, inhalt=b"DOWNLOAD-INHALT\n",
                 schema="http")
    if tid:
        check("  Name vom Server: bericht.bin", "bericht.bin" in eingang(), eingang())
        schliessen(tid)
    tid = export("data:-Adresse nach Klick", "/export.html?data", "klick", True, schema="data")
    if tid:
        schliessen(tid)


# --- App-Kachel ------------------------------------------------------------------------------------------------
def app_aufraeumen():
    for n in ("apps", "app-daten"):
        shutil.rmtree(os.path.join(STATE_DIR, n), ignore_errors=True)
    for n in ("apps.json", "apps-ungueltig.json", "apps.json.tmp"):
        try:
            os.unlink(os.path.join(STATE_DIR, n))
        except FileNotFoundError:
            pass


def app_installieren():
    shutil.rmtree(PAKETE, ignore_errors=True)
    os.makedirs(PAKETE)
    os.chmod(PAKETE, 0o755)
    m = {"name": "K4 Test", "symbol": "symbol.svg", "version": "1.0.0", "domains": ["erlaubt.example"],
         "wasm": False}
    dateien = {"onehumanity.json": json.dumps(m), "index.html": APP_HTML, "app.css": APP_CSS, "app.js": APP_JS,
               "ergebnis.html": ERGEBNIS_HTML, "datei.txt": "AUS-DEM-PAKET\n", "symbol.svg": SYMBOL}
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in dateien.items():
            zf.writestr(name, text.encode("utf-8"))
    pfad = os.path.join(PAKETE, "%s-1.0.0.zip" % APP)
    with open(pfad, "wb") as f:
        f.write(puffer.getvalue())
    os.chmod(pfad, 0o644)
    sha = hashlib.sha256(puffer.getvalue()).hexdigest()
    rc, out, err = sh(["python3", "-I", "-c", INSTALL, STATE_DIR, pfad, "k4-test/app", "v1.0.0", sha], user="one")
    return check("Test-App installiert (als one, Code des Daemons)", rc == 0, (out + err).strip()[-300:])


def app():
    print("App-Kachel: Export nach Klick ja, Download aus dem Paket nein, kein Download im Menü")
    vor = eingang()
    rc, r = ctl("befehl", "app.oeffnen", APP)
    tid = wait_until(lambda: next((i for i, t in tiles().items() if t.get("app") == APP), None), 15)
    if not check("App-Kachel offen", tid, r):
        return
    if not check("  Fenster da", wait_until(lambda: rect(tid), 15)):
        return
    pids = pid_mit(("/apps/%s/" % APP).encode())
    env = {}
    for pid in pids:
        with open("/proc/%d/environ" % pid, "rb") as f:
            env = dict(e.split(b"=", 1) for e in f.read().split(b"\0") if b"=" in e)
    check("  cog mit Ordner und ONEHUMANITY_COG_DOWNLOADS_APP=1",
          env.get(b"ONEHUMANITY_COG_DOWNLOADS") == EINGANG.encode() and env.get(b"ONEHUMANITY_COG_DOWNLOADS_APP") == b"1",
          {k: v for k, v in env.items() if k.startswith(b"ONEHUMANITY_COG_DOWNLOADS")})
    time.sleep(2.0)
    x, y, w, h = rect(tid)
    zeiger("klick", x + w // 2, y + h // 8)                    # Export (erstes Viertel)
    neu = wait_until(lambda: eingang() - vor, 8) or set()
    check("Export (Blob) nach Klick: eine Datei", len(neu) == 1, neu)
    for d in neu:
        with open(os.path.join(EINGANG, d), "rb") as f:
            check("  %s: gleiche Bytes" % d, f.read() == b"APP-EXPORT\n")
    check("  cog: „Download gestartet: seite blob“", zeilen(tid, "Download gestartet: seite blob (Patch 0019)"),
          zeilen(tid, "Download"))
    screenshot("dateiwahl-6-app")
    vor = eingang()
    zeiger("klick", x + w // 2, y + h * 3 // 8)                # Paket (zweites Viertel): oneapp:
    abgelehnt = wait_until(lambda: zeilen(tid, "Download der Seite: Schema (Patch 0019)"), 8)
    info("Zeilen nach dem Klick auf den Download aus dem Paket: %s" % zeilen(tid, "Download")[-3:])
    check("Download aus dem eigenen Paket (oneapp:): abgelehnt („Schema“)", abgelehnt, zeilen(tid, "Download"))
    time.sleep(1.0)
    check("  nichts Neues im Eingang", eingang() == vor, eingang() - vor)
    menue = len(zeilen(tid, "Kontextmenue: "))
    zeiger("rechtsklick", x + w // 2, y + h * 5 // 8)         # https-Link (drittes Viertel)
    z = wait_until(lambda: zeilen(tid, "Kontextmenue: ")[menue:], 8)
    check("Rechtsklick auf einen https-Link: kein Download im Menü („leer“)",
          z and z[0].endswith("Kontextmenue: leer (Patch 0017)"), z)
    tasten("-k", "Escape")
    time.sleep(0.5)
    # Hochladen in der App: Dateifeld im letzten Viertel; die App meldet über ihre Adresse, was sie las
    voll = rect(tid)
    zeiger("klick", x + w // 2, y + h * 7 // 8)
    f = auswahl_zeigt(tid, voll)
    s = stand()
    check("  Auswahl für die App-Kachel", s.get("kachel") == tid and s.get("mehrfach") is False, s)
    screenshot("dateiwahl-7-app-auswahl")
    if f:
        zeiger("doppelklick", f["rect"][0] + LISTE_X, f["rect"][1] + ZEILE_Y + 34 * 2)     # notiz.txt
        url = wait_until(lambda: "/ergebnis.html?" in (tiles().get(tid) or {}).get("current_url", "") and
                         tiles()[tid]["current_url"], 10) or ""
        r = dict(parse_qsl(urlsplit(url).query))
        check("App liest notiz.txt: Name, Größe, Inhalt",
              r.get("name") == "notiz.txt" and r.get("groesse") == str(len(NOTIZ.encode())) and
              r.get("inhalt") == NOTIZ, r or url)
        auswahl_zu(tid, voll)
    schliessen(tid)


def main():
    print("Dateien öffnen und speichern in Web-Apps (K4, Patch 0019)")
    nr = cog_nr()
    info("cog +onehumanity%d" % nr)
    if not check("unser cog ab +onehumanity19 (Patch 0019)", nr >= 19, nr):
        finish()
    stop_service()
    vorbereiten()
    app_aufraeumen()
    app_installieren()
    start_probe_server()
    restart_service()
    tastatur_halten()
    start = time.time()
    ctl("layout", "full", "--output", "HEADLESS-1")
    try:
        hochladen()
        abbrechen()
        mehrfach()
        kleine_felder()
        downloads()
        app()
        _rc, journal, _e = sh(["journalctl", "-u", SERVICE, "--since", "@%d" % int(start), "-o", "cat",
                               "--no-pager"])
        gemeldet = journal.count("Download in den Eingang: tile-")
        check("Daemon: jeder Download gemeldet (7)", gemeldet == 7, gemeldet)
        rest = [d for d in os.listdir(HOCH)] if os.path.isdir(HOCH) else []
        check("alle Upload-Ordner weg (alle Kacheln zu)", not rest, rest)
    finally:
        for tid in list(tiles()):
            ctl("close", tid)
        stop_service()
        app_aufraeumen()
        shutil.rmtree(PAKETE, ignore_errors=True)
        leeren()
        restart_service()
    finish()


if __name__ == "__main__":
    main()
