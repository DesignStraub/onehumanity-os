#!/usr/bin/env python3
"""Ladefehler (9.12., PLAN.md 3m, Nebenbefund zu Befund 3; cog-Patch 0015). Als root (Profil dev).

Lud eine Seite nicht, zeigte cog seine englische Seite „Page load error“ bzw. „TLS Error“ und setzte die Adresse
ungeprüft in HTML und Skript ein. Einen Download aus einer Seite heraus quittierte es mit derselben Seite; die Seite
davor war weg. Ab +onehumanity15 zeigt cog eigene Seiten. Geprüft:
- Nicht erreichbar (Testserver aus, die Verbindung wird abgewiesen): Die Kachel bleibt offen, eigene Seite (dunkle
  Fläche im Bild; im Log der Fehler mit Bereich und Code). Dann startet der Testserver, Enter auf „Erneut versuchen“
  lädt die Testseite (zu sehen, dieselbe Adresse). Dasselbe auf Englisch.
- TLS (HTTPS mit einem selbst signierten Zertifikat): eigene Seite „Keine sichere Verbindung“; beim Server kommt
  keine Anfrage an.
- Download als erste Seite einer Kachel: eigene Seite „Lässt sich hier nicht öffnen“ (ohne Knopf).
- Download aus einer Seite heraus: Die Seite bleibt stehen. Ebenso eine mailto:-Adresse (dort nur, dass die Seite
  bleibt; ob WebKit dafür einen Ladefehler meldet, steht in der Ausgabe).
Mit älterem cog nur, was cog tut (Log, Bild).

Nicht geprüft: System-Kacheln und Ansichten des Daemons (dafür müsste der Daemon nicht erreichbar sein), echtes Netz
(DNS, Zeitüberschreitung).
"""
import http.server
import os
import shutil
import ssl
import sys
import tempfile
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, cog_nr, cog_pids_mit_url, ctl, farbe_ist, finish, info, log_von,  # noqa: E402
                 restart_service, screenshot, sh, start_probe_server, state, tasten, tiles, wait_until, windows)

SEITE = (0x0c, 0x0c, 0x0d)          # Fläche der eigenen Seiten (Patch 0014, 0015)
TESTSEITE = (0xf6, 0xc5, 0x60)      # A.html (probe_server.COLORS)
DOWNLOADSEITE = (0xc4, 0x9b, 0xf2)  # zum-download.html (Farbe C)
MAILTOSEITE = (0x8f, 0xe0, 0x8a)    # zu-mailto.html (Farbe D)
PORT = 8099                         # der einzige Port auf 127.0.0.1, den Kacheln erreichen (Profil dev)


def erreichbar():
    try:
        urllib.request.urlopen(TEST + "/A.html", timeout=1).close()
        return True
    except OSError:
        return False


def testserver_aus():
    sh(["systemctl", "stop", "onehumanity-os-probe"])
    return wait_until(lambda: not erreichbar(), 5)


def oeffnen(url):
    """Kachel mit url öffnen: (id, pid von cog, Fenster) oder None."""
    rc, t = ctl("open", url)
    check("Kachel geöffnet", rc == 0 and t, t)
    if rc != 0 or not t:
        return None
    pids = wait_until(lambda: cog_pids_mit_url(url), 15)
    check("cog der Kachel läuft", pids and len(pids) == 1, pids)
    if not pids or len(pids) != 1:
        return None
    cog = next(iter(pids))
    fenster = wait_until(lambda: next((w for w in windows() if w["pid"] == cog and not w["scratch"]), None), 15)
    check("Fenster der Kachel zu sehen", fenster, windows())
    return (t["id"], cog, fenster) if fenster else None


def schliessen(tid):
    ctl("close", tid)
    wait_until(lambda: tid not in tiles(), 10)


def zeile_ladefehler(key, marke="Page load error"):
    """Die Zeile ab marke im Log (gekürzt), sonst None."""
    log = log_von(key)
    i = log.find(marke)
    return log[i:i + 240].splitlines()[0] if i >= 0 else None


def nicht_erreichbar(sprache="de"):
    print("Ladefehler – nicht erreichbar (%s)" % sprache)
    check("Testserver aus", testserver_aus())
    url = TEST + "/A.html?ladefehler=" + sprache
    k = oeffnen(url)
    if not k:
        start_probe_server()
        return
    tid, _cog, fenster = k
    key = "tile-" + tid
    check("Log: Ladefehler", wait_until(lambda: zeile_ladefehler(key), 15), log_von(key)[-600:])
    info(zeile_ladefehler(key) or "-")
    if cog_nr() < 15:
        info("cog %d: zeigt seine Seite „Page load error“ (eigene Seite erst ab +onehumanity15)" % cog_nr())
        time.sleep(1.0)
        screenshot("ladefehler-alt")
        start_probe_server()
        schliessen(tid)
        return
    check("Log: eigene Seite mit „Erneut versuchen“ (Patch 0015)",
          wait_until(lambda: "Ladefehler: eigene Seite mit Erneut versuchen" in log_von(key), 10),
          log_von(key)[-600:])
    check("Eigene Seite gezeichnet (ihre dunkle Fläche)", wait_until(lambda: farbe_ist(fenster["rect"], SEITE), 10))
    check("Kachel bleibt offen", tid in tiles())
    time.sleep(0.5)
    screenshot("ladefehler-nicht-erreichbar" + ("" if sprache == "de" else "-" + sprache))
    start_probe_server()
    check("Kachel hat den Fokus", wait_until(lambda: state()["focused_tile"] == tid, 5), state()["focused_tile"])
    vorher = log_von(key).count("Loaded successfully")
    tasten("-k", "Return")                           # der Knopf hat den Fokus
    check("Log: Neu laden nach Ladefehler", wait_until(lambda: "Neu laden nach Ladefehler" in log_von(key), 10),
          log_von(key)[-600:])
    check("Erneut versuchen: Testseite geladen",
          wait_until(lambda: log_von(key).count("Loaded successfully") > vorher, 10), log_von(key)[-600:])
    check("Erneut versuchen: Testseite zu sehen", wait_until(lambda: farbe_ist(fenster["rect"], TESTSEITE), 10))
    check("Erneut versuchen: dieselbe Adresse", tiles().get(tid, {}).get("url") == url, tiles().get(tid))
    schliessen(tid)


class _Seite(http.server.BaseHTTPRequestHandler):
    anfragen = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        _Seite.anfragen.append(self.path)
        data = b"<!DOCTYPE html><html><body style='margin:0;background:#f6c560'>tls</body></html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def tls():
    print("Ladefehler – TLS (selbst signiertes Zertifikat)")
    if not shutil.which("openssl"):
        info("openssl fehlt: TLS nicht geprüft")
        return
    check("Testserver aus (der Port ist frei für HTTPS)", testserver_aus())
    d = tempfile.mkdtemp()
    schluessel, zert = os.path.join(d, "schluessel.pem"), os.path.join(d, "zert.pem")
    rc, _o, e = sh(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", schluessel, "-out", zert,
                    "-days", "1", "-subj", "/CN=onehumanity-test"])
    check("Wegwerf-Zertifikat erzeugt", rc == 0, e)
    if rc != 0:
        shutil.rmtree(d, ignore_errors=True)
        return
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), _Seite)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(zert, schluessel)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    tid = None
    try:
        url = "https://127.0.0.1:%d/A.html" % PORT
        k = oeffnen(url)
        if not k:
            return
        tid, _cog, fenster = k
        key = "tile-" + tid
        check("Log: TLS-Fehler", wait_until(lambda: zeile_ladefehler(key, "TLS error") or zeile_ladefehler(key), 15),
              log_von(key)[-600:])
        info(zeile_ladefehler(key, "TLS error") or zeile_ladefehler(key) or "-")
        if cog_nr() < 15:
            time.sleep(1.0)
            screenshot("ladefehler-tls-alt")
            return
        check("Log: eigene Seite (Patch 0015)",
              wait_until(lambda: "Ladefehler TLS: eigene Seite" in log_von(key), 10), log_von(key)[-600:])
        check("Eigene Seite gezeichnet", wait_until(lambda: farbe_ist(fenster["rect"], SEITE), 10))
        check("Beim Server kam keine Anfrage an (die Seite wurde nicht geladen)", not _Seite.anfragen,
              _Seite.anfragen)
        time.sleep(0.5)
        screenshot("ladefehler-tls")
    finally:
        if tid:
            schliessen(tid)
        server.shutdown()
        server.server_close()
        shutil.rmtree(d, ignore_errors=True)


def download_erste_seite():
    print("Ladefehler – Download als erste Seite einer Kachel")
    k = oeffnen(TEST + "/download.bin")
    if not k:
        return
    tid, _cog, fenster = k
    key = "tile-" + tid
    check("Log: Ladefehler", wait_until(lambda: zeile_ladefehler(key), 15), log_von(key)[-600:])
    info(zeile_ladefehler(key) or "-")
    if cog_nr() >= 15:
        check("Log: eigene Seite ohne Knopf (Patch 0015)",
              wait_until(lambda: "Ladefehler: eigene Seite ohne Knopf" in log_von(key), 10), log_von(key)[-600:])
        check("Eigene Seite gezeichnet", wait_until(lambda: farbe_ist(fenster["rect"], SEITE), 10))
    time.sleep(0.5)
    screenshot("ladefehler-download" if cog_nr() >= 15 else "ladefehler-download-alt")
    schliessen(tid)


def bleibt(pfad, farbe, name):
    """Seite pfad ruft nach 1,5 s ein Ziel auf, das WebKit nicht zeigen will; sie soll stehen bleiben."""
    print("Ladefehler – %s aus einer Seite heraus" % name)
    k = oeffnen(TEST + pfad)
    if not k:
        return
    tid, _cog, fenster = k
    key = "tile-" + tid
    check("Seite zu sehen", wait_until(lambda: farbe_ist(fenster["rect"], farbe), 10))
    wait_until(lambda: zeile_ladefehler(key), 6)
    info("%s: %s" % (name, zeile_ladefehler(key) or "kein Ladefehler im Log"))
    if cog_nr() < 15:
        time.sleep(1.0)
        screenshot("ladefehler-%s-alt" % name)
        schliessen(tid)
        return
    if zeile_ladefehler(key):
        check("Log: Seite bleibt (Patch 0015)", wait_until(lambda: "Seite bleibt (Patch 0015)" in log_von(key), 5),
              log_von(key)[-600:])
    time.sleep(1.0)
    check("Die Seite bleibt zu sehen", farbe_ist(fenster["rect"], farbe))
    check("Kachel bleibt offen", tid in tiles())
    info("Adresse beim Daemon: %s" % (tiles().get(tid) or {}).get("current_url"))
    schliessen(tid)


def main():
    restart_service()
    start_probe_server()
    info("cog +onehumanity%d" % cog_nr())
    try:
        nicht_erreichbar()
        if cog_nr() >= 15:
            rc, r = ctl("befehl", "sprache.setzen", "sprache=en")
            check("Sprache Englisch", rc == 0, r)
            nicht_erreichbar("en")
            rc, r = ctl("befehl", "sprache.setzen", "sprache=de")
            check("Sprache wieder Deutsch", rc == 0, r)
        tls()
        start_probe_server()
        download_erste_seite()
        bleibt("/zum-download.html", DOWNLOADSEITE, "download")
        bleibt("/zu-mailto.html", MAILTOSEITE, "mailto")
    finally:
        for tid in list(tiles()):
            ctl("close", tid)
        ctl("befehl", "sprache.setzen", "sprache=de")
        if not erreichbar():
            start_probe_server()
    finish()


if __name__ == "__main__":
    main()
