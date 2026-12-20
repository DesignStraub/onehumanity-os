#!/usr/bin/env python3
"""Schritt 5: Sperrbildschirm. Als root in der VM (Profil dev), Headless-Sitzung, echte Tasten über wtype.

Geprüft von außen (Sway-Baum, CLI, HTTP, Bildschirmpixel):
- Die Sperr-Seite läuft von Anfang an mit eigenem Token, aber versteckt (Scratchpad). Ihre Rolle darf nur den
  eigenen Zustand lesen und entsperren; die Antwort nennt keine Nutzernamen.
- Super+L sperrt: nur die Sperr-Seite ist sichtbar (ganze Ausgabe, mit Fokus); Kacheln, Leiste und Suche liegen
  im Scratchpad. Befehle bekommen 423 – über die CLI und von der Leiste –, Sperren und Entsperren gehen weiter.
- Ohne Passwort entsperrt eine Taste; Kacheln und Leiste stehen danach wieder genau an ihren Plätzen.
- Mit Passwort (die Leiste sperrt wie ihr Menüpunkt "Sperren"): falsches Passwort getippt → bleibt gesperrt,
  richtiges → entsperrt. Seit H2 liegen Hash und Fehlversuche beim Einstellungs-Dienst (root 0600), nicht in
  sperre.json; system.sperren sperrt wie sperre.sperren (mehr dazu: test_h2.py).
- Neustart mit gesetztem Passwort startet gesperrt; auch später erscheinende Fenster bleiben versteckt.
- Hintergrund: mitgelieferter Verlauf; eigenes Bild aus Dateien (an der Signatur erkannt: SVG mit Endung .png wird
  abgelehnt), auf dem Bildschirm sichtbar, als Datei nur für one lesbar.
- Sperr-Seite auf Englisch (Bild zur Sichtprüfung).
- Automatisch sperren nach 1 min ohne Eingabe (ext-idle-notify-v1 über die eigene Ebene).
Aufräumen (immer): Passwort, Automatik, Hintergrund, Sprache und Testbilder zurück.
"""
import json
import os
import pwd
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (KONTO, SERVICE, STATE_DIR, TEST, _pixels, check, clear_zuletzt, ctl, finish, http, info,  # noqa: E402
                 konto, png, restart_service, screenshot, sh, shell_token, leisten, sperre_pid, start_probe_server,
                 state, swaymsg, tasten, tiles, wait_painted, wait_until, windows)

PW = "sperre5test"              # nur für diesen Test; wird am Ende wieder entfernt
EINGANG = "/home/one/Dateien/Eingang"
BILD = "s5-hintergrund.png"
KEIN_BILD = "s5-kein-bild.png"
BLAU = (40, 90, 170)
# Mehr gibt GET /api/sperre nicht heraus (keine Nutzernamen, nichts von den Kacheln)
SCHLUESSEL = {"seq", "gesperrt", "passwort", "warten", "hintergrund", "bild_nr", "sprache", "uhr"}


def key(*args):
    tasten(*args)               # mit Vorlauf (Umschalttaste); die Sperr-Seite übergeht Umschalttasten


def befehl(*args):
    return ctl("befehl", *args)


def fehlercode(r):
    return ((r or {}).get("error") or {}).get("code")


def abgelehnt_im_journal(start, befehl, code):
    """Der Daemon hat ein Tastenkürzel abgelehnt (commands.Tastenkuerzel schreibt es ins Journal)."""
    _rc, out, _e = sh(["journalctl", "-u", SERVICE, "--since", "@%d" % int(start), "-o", "cat", "-a", "--no-pager"])
    return any(befehl + ":" in z and "(%s)" % code in z for z in out.splitlines())


def sperre_token():
    pid = sperre_pid()
    if pid is None:
        return None
    with open("/proc/%d/cmdline" % pid, "rb") as f:
        for a in f.read().split(b"\0"):
            if b"/sperre#token=" in a:
                return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()
    return None


def sperre_fenster():
    pid = sperre_pid()
    return next((w for w in windows() if w["pid"] == pid), None)


def gesperrt():
    return bool(state().get("gesperrt"))


def sperre_json():
    try:
        with open(os.path.join(STATE_DIR, "sperre.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def api(method, path, tok, body=None):
    h = {"X-OneHumanity-Token": tok}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    return http(method, path, h, data)


def api_json(method, path, tok, body=None):
    st, _, raw = api(method, path, tok, body)
    try:
        return st, json.loads(raw)
    except ValueError:
        return st, None


def ausgabe():
    r = [o for o in swaymsg("-t", "get_outputs") if o["name"] == "HEADLESS-1"][0]["rect"]
    return (r["x"], r["y"], r["width"], r["height"])


def sichtbar():
    """{pid: rect} aller sichtbaren Fenster (jede Webview ist ein eigener Prozess mit einem Fenster)."""
    return {w["pid"]: w["rect"] for w in windows() if not w["scratch"]}


def nur_sperre_sichtbar():
    w = sperre_fenster()
    return w is not None and not w["scratch"] and w["rect"] == ausgabe() and list(sichtbar()) == [w["pid"]]


def pixel(x, y):
    w, _h, raw = _pixels()
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def sperren_cli():
    rc, r = befehl("sperre.sperren")
    return rc == 0 and wait_until(nur_sperre_sichtbar, 10)


def entsperren_cli():
    rc, r = befehl("sperre.entsperren", "passwort=" + PW)
    return rc == 0 and wait_until(lambda: not gesperrt(), 5)


def datei(name, data):
    u = pwd.getpwnam("one")
    if not os.path.isdir(EINGANG):
        os.makedirs(EINGANG, mode=0o700)
        os.chown(EINGANG, u.pw_uid, u.pw_gid)
    p = os.path.join(EINGANG, name)
    with open(p, "wb") as f:
        f.write(data)
    os.chown(p, u.pw_uid, u.pw_gid)


def ablauf(sprache_vorher):
    voll = ausgabe()
    befehl("layout.setzen", "halves")
    for n in ("A", "B"):
        ctl("open", TEST + "/%s.html" % n)
    check("zwei Kacheln sichtbar", wait_until(lambda: len([t for t in tiles().values() if t["visible"]]) == 2, 15))
    time.sleep(1.0)

    # --- 1. Ohne Sperren läuft keine Sperr-Seite (PLAN.md 3ze: spart eine ganze Webview) ---------------------
    check("ungesperrt läuft keine Sperr-Seite", sperre_pid() is None and sperre_fenster() is None, sperre_pid())

    # --- 2. Super+L sperrt: die Seite startet, nur sie ist sichtbar, Befehle bekommen 423 -----------------------
    wait_painted()                      # beide Kachel-Fenster zeigt Sway (sonst fehlt eins im Vorher-Bild)
    vorher = sichtbar()
    t0 = time.monotonic()
    key("-M", "logo", "-k", "l", "-m", "logo")
    check("Super+L sperrt", wait_until(gesperrt, 5))
    check("sofort: keine Kachel und keine Leiste mehr sichtbar (vor dem ersten Bild der Sperr-Seite)",
          wait_until(lambda: set(sichtbar()) <= {sperre_pid()}, 2, step=0.02), sichtbar())
    sp = sperre_pid()
    luecke = [(w["pid"], w["scratch"]) for w in windows() if w["focused"] and w["pid"] != sp]
    check("sofort: kein anderes Fenster hat den Fokus, auch keins im Scratchpad (Sperr-Seite %s)"
          % ("schon da" if sperre_fenster() else "noch nicht da"), luecke == [], luecke)
    check("nur die Sperr-Seite ist sichtbar (ganze Ausgabe); Kacheln, Leiste und Suche im Scratchpad",
          wait_until(nur_sperre_sichtbar, 10, step=0.05), sichtbar())
    info("Sperr-Seite nach %.2f s sichtbar (startet erst beim Sperren)" % (time.monotonic() - t0))
    check("Sperr-Seite hat den Fokus", wait_until(lambda: (sperre_fenster() or {}).get("focused"), 5), sperre_fenster())
    tok = wait_until(sperre_token, 15)
    check("Sperr-Seite läuft mit eigenem Token", tok is not None and len(tok) >= 43)
    st, z = api_json("GET", "/api/sperre", tok)
    check("GET /api/sperre: gesperrt, kein Passwort", st == 200 and z["gesperrt"] is True
          and z["passwort"] is False, (st, z))
    check("Antwort nennt keine Nutzernamen (nur Sperr-Zustand, Sprache, Uhr)", st == 200 and set(z) <= SCHLUESSEL,
          sorted(z or {}))
    for method, path, body in (("GET", "/api/state", None), ("GET", "/api/einstellungen", None),
                               ("POST", "/api/befehle/kachel.oeffnen", {"url": TEST + "/C.html"}),
                               ("POST", "/api/befehle/passwort.entfernen", {}),
                               ("POST", "/api/befehle/sperre.automatisch", {"minuten": 0})):
        st, _ = api_json(method, path, tok, body)
        check("Sperr-Token: %s %s verboten (403)" % (method, path), st == 403, st)
    st, kopf, _ = http("GET", "/sperre")
    csp = kopf.get("Content-Security-Policy", "")
    check("/sperre: strenge CSP (Skripte nur von sich selbst, Bilder von sich selbst und blob:)",
          st == 200 and "script-src 'self';" in csp and "img-src 'self' blob:" in csp, csp)
    time.sleep(1.0)
    screenshot("s5-1-gesperrt")
    check("Hintergrund schwarz (Standard)", pixel(10, 10) == (0, 0, 0), pixel(10, 10))
    rc, r = ctl("open", TEST + "/C.html")
    check("gesperrt: Kachel öffnen über die CLI → 423", rc != 0 and fehlercode(r) == "locked", r)
    rc, r = befehl("layout.setzen", "quarters")
    check("gesperrt: Layout setzen → 423", rc != 0 and fehlercode(r) == "locked", r)
    stok = shell_token()
    st, r = api_json("POST", "/api/befehle/seite.weiter", stok, {})
    check("gesperrt: auch die Leiste bekommt 423", st == 423 and fehlercode(r) == "locked", (st, r))
    pid_vorher = sperre_pid()
    rc, r = befehl("sperre.sperren")
    check("gesperrt: noch einmal sperren geht (ändert nichts, dieselbe Seite)",
          rc == 0 and gesperrt() and sperre_pid() == pid_vorher, (r, pid_vorher, sperre_pid()))
    check("gesperrt: keine neue Kachel", len(tiles()) == 2, len(tiles()))

    # --- 3. Ohne Passwort entsperrt eine Taste --------------------------------------------------------------
    time.sleep(1.0)                     # die Seite nimmt Tasten erst 0,8 s nach dem Sperren an (nicht Super+L selbst)
    key("a")
    check("ohne Passwort: eine Taste entsperrt", wait_until(lambda: not gesperrt(), 5))
    check("Kacheln und Leiste stehen wieder genau an ihren Plätzen", wait_until(lambda: sichtbar() == vorher, 10),
          (sichtbar(), vorher))
    check("Sperr-Seite endet nach dem Entsperren (3ze)", wait_until(lambda: sperre_pid() is None, 10), sperre_pid())

    # --- 4. Mit Passwort: die Leiste sperrt (Menüpunkt "Sperren"), falsch/richtig getippt ---------------------
    rc, r = befehl("passwort.setzen", "neu=" + PW)
    check("Passwort setzen", rc == 0 and r["ergebnis"]["passwort"] is True, r)
    k, st = konto() or {}, os.lstat(KONTO) if os.path.exists(KONTO) else None
    check("Hash beim Einstellungs-Dienst (root, 0600), nicht in sperre.json",
          "hash" in k and st and st.st_uid == 0 and stat.S_IMODE(st.st_mode) == 0o600
          and "hash" not in sperre_json(), (sorted(k), st))
    st, r = api_json("POST", "/api/befehle/sperre.sperren", stok, {})
    check("die Leiste darf sperren (Menüpunkt Sperren)", st == 200 and wait_until(gesperrt, 5), (st, r))
    check("nur die Sperr-Seite ist sichtbar", wait_until(nur_sperre_sichtbar, 10), sichtbar())
    time.sleep(1.2)
    # Tastenkürzel gehen gesperrt durch dieselbe Prüfung wie CLI und Leiste: 423, nichts ändert sich
    start, n = time.time() - 1, len(tiles())
    key("-M", "logo", "-k", "q", "-m", "logo")                 # Kachel schließen
    key("-M", "logo", "-k", "Tab", "-m", "logo")               # nächster Desktop
    check("gesperrt: Super+Q und Super+Tab kommen beim Daemon an und bekommen 423",
          wait_until(lambda: abgelehnt_im_journal(start, "kachel.schliessen", "423 locked")
                     and abgelehnt_im_journal(start, "seite.weiter", "423 locked"), 5))
    check("gesperrt: keine Kachel geschlossen, nur die Sperr-Seite sichtbar",
          gesperrt() and len(tiles()) == n and nur_sperre_sichtbar(), (len(tiles()), sichtbar()))
    key("falsch999", "-k", "Return")
    time.sleep(1.5)
    screenshot("s5-2-falsches-passwort")
    st, z = api_json("GET", "/api/sperre", tok)
    check("falsches Passwort (getippt): bleibt gesperrt, noch keine Wartezeit",
          gesperrt() and st == 200 and z["gesperrt"] and z["warten"] == 0, z)
    check("der Fehlversuch zählt beim Einstellungs-Dienst", (konto() or {}).get("fehlversuche") == 1, konto())
    key(PW, "-k", "Return")
    check("richtiges Passwort (getippt): entsperrt", wait_until(lambda: not gesperrt(), 8))
    check("Kacheln und Leiste wieder an ihren Plätzen", wait_until(lambda: sichtbar() == vorher, 10), sichtbar())

    rc, r = befehl("system.sperren")
    check("system.sperren sperrt wie sperre.sperren", rc == 0 and wait_until(nur_sperre_sichtbar, 10), r)
    check("entsperren (CLI, mit Passwort)", entsperren_cli())

    # --- 5. Neustart mit Passwort: startet gesperrt -----------------------------------------------------------
    restart_service(keep_state=True)
    check("Neustart mit Passwort: startet gesperrt", wait_until(gesperrt, 15))
    check("Neustart: nur die Sperr-Seite ist sichtbar", wait_until(nur_sperre_sichtbar, 20), sichtbar())
    tok = wait_until(sperre_token, 10)
    time.sleep(3.0)                     # später erscheinende Fenster (Leiste, Suche) müssen versteckt bleiben
    check("Neustart: auch nach 3 s nur die Sperr-Seite sichtbar", nur_sperre_sichtbar(), sichtbar())
    screenshot("s5-3-start-gesperrt")
    key(PW, "-k", "Return")
    check("Neustart: Passwort getippt → entsperrt", wait_until(lambda: not gesperrt(), 8))
    check("Neustart: Leiste danach sichtbar", wait_until(lambda: [w for w in leisten() if not w["scratch"]], 10))

    # --- 6. Hintergrund: Verlauf und eigenes Bild aus Dateien -------------------------------------------------
    rc, r = befehl("sperre.hintergrund", "nacht")
    check("mitgelieferter Hintergrund wählbar (Nacht)", rc == 0 and r["ergebnis"]["hintergrund"] == "nacht", r)
    st, z = api_json("GET", "/api/sperre", tok)
    check("Sperr-Seite sieht den neuen Hintergrund", st == 200 and z["hintergrund"] == "nacht", z)
    st, _, _ = api("GET", "/api/sperre/bild", tok)
    check("ohne eigenes Bild: GET /api/sperre/bild → 404", st == 404, st)
    check("sperren (CLI)", sperren_cli(), sichtbar())
    time.sleep(1.2)
    p = pixel(voll[2] // 2, 4)
    check("Verlauf Nacht auf dem Bildschirm (oben blau)", p[2] > 60 and p[2] > p[0] + 25, p)
    screenshot("s5-4-nacht")
    check("entsperren (CLI, mit Passwort)", entsperren_cli())

    bild = png(320, 200, BLAU)
    datei(BILD, bild)
    datei(KEIN_BILD, b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="9" height="9"/></svg>')
    rc, r = befehl("sperre.bild", "Eingang", KEIN_BILD)
    check("SVG mit Endung .png abgelehnt (415, an der Signatur erkannt)", rc != 0 and fehlercode(r) == "not_an_image", r)
    rc, r = befehl("sperre.bild", "Eingang", BILD)
    check("eigenes Bild aus Dateien übernommen", rc == 0 and r["ergebnis"]["hintergrund"] == "bild", r)
    st, kopf, raw = api("GET", "/api/sperre/bild", tok)
    check("Sperr-Seite bekommt das Bild (image/png, dieselben Bytes)", st == 200 and raw == bild
          and kopf.get("Content-Type", "").startswith("image/png"), (st, kopf.get("Content-Type"), len(raw)))
    s = os.stat(os.path.join(STATE_DIR, "sperre-bild"))
    check("Bild als Datei nur für one lesbar (0600)", stat.S_IMODE(s.st_mode) == 0o600
          and s.st_uid == pwd.getpwnam("one").pw_uid, oct(s.st_mode))
    check("sperren (CLI)", sperren_cli(), sichtbar())
    time.sleep(1.5)
    p = pixel(10, 10)
    check("eigenes Bild auf dem Sperrbildschirm sichtbar (blau, leicht abgedunkelt)", p[2] > 100 and p[2] > p[0] + 60, p)
    screenshot("s5-5-eigenes-bild")
    check("entsperren (CLI, mit Passwort)", entsperren_cli())

    # --- 7. Englisch --------------------------------------------------------------------------------------
    befehl("sprache.setzen", "en")
    befehl("sperre.hintergrund", "schwarz")
    st, z = api_json("GET", "/api/sperre", tok)
    check("Sperr-Seite bekommt die Sprache (en)", st == 200 and z["sprache"] == "en", z)
    check("sperren (CLI)", sperren_cli(), sichtbar())
    time.sleep(1.5)
    screenshot("s5-6-englisch")
    info("Sichtprüfung: artifacts/s5-6-englisch.png (Password, Datum auf Englisch)")
    check("entsperren (CLI, mit Passwort)", entsperren_cli())
    befehl("sprache.setzen", sprache_vorher)

    # --- 8. Automatisch sperren nach 1 min ohne Eingabe -----------------------------------------------------
    rc, r = befehl("sperre.automatisch", "1")
    check("automatisch sperren: 1 min", rc == 0 and r["ergebnis"]["auto"] == 1, r)
    t0 = time.monotonic()
    erreicht = wait_until(gesperrt, 90, step=1.0)
    dt = time.monotonic() - t0
    check("nach 1 min ohne Eingabe gesperrt (ext-idle-notify-v1)", erreicht and 50 <= dt <= 80, "%.0f s" % dt)
    rc, out, _ = sh(["journalctl", "-u", SERVICE, "--since", "-3min", "-o", "cat"])
    check("Protokoll nennt den Grund", "keine Eingabe seit 1 min" in out)
    check("nur die Sperr-Seite ist sichtbar", wait_until(nur_sperre_sichtbar, 10), sichtbar())
    check("entsperren (CLI, mit Passwort)", entsperren_cli())


def aufraeumen(sprache_vorher):
    try:
        if gesperrt():
            befehl("sperre.entsperren", "passwort=" + PW)
        befehl("passwort.entfernen", "alt=" + PW)
        befehl("sperre.automatisch", "0")
        befehl("sperre.hintergrund", "schwarz")
        befehl("sprache.setzen", sprache_vorher)
    except Exception as e:      # noqa: BLE001 – Aufräumen soll nie den Bericht verdecken
        info("Aufräumen über die CLI: %s" % e)
    for n in (BILD, KEIN_BILD):
        try:
            os.unlink(os.path.join(EINGANG, n))
        except FileNotFoundError:
            pass
    clear_zuletzt()
    check("aufgeräumt: nicht gesperrt, kein Passwort, keine Sperr-Dateien",
          not gesperrt() and not (konto() or {}).get("hash")
          and not os.path.exists(os.path.join(STATE_DIR, "sperre.json"))
          and not os.path.exists(os.path.join(STATE_DIR, "sperre-bild")), konto())


def main():
    print("S5 – Sperrbildschirm")
    start_probe_server()
    restart_service()
    sprache_vorher = "de"
    tok = wait_until(sperre_token, 15)
    if tok:
        st, z = api_json("GET", "/api/sperre", tok)
        if st == 200 and z.get("sprache") in ("de", "en"):
            sprache_vorher = z["sprache"]
    try:
        ablauf(sprache_vorher)
    finally:
        aufraeumen(sprache_vorher)
    finish()


if __name__ == "__main__":
    main()
