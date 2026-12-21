#!/usr/bin/env python3
"""E4: Vorlagen-Kachel mit Systemvariablen. Als root in der VM (Profil dev)."""
import json
import os
import re
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (PORT, TEST, _pixels, check, ctl, finish, http, info, reports, restart_service,  # noqa: E402
                 screenshot, sh, start_probe_server, state, stop_service, suche_window, tiles, wait_until,
                 wayland_display, windows)

VORLAGE_JSON = "/home/one/.local/state/onehumanity-os/vorlage.json"


def key(*args):
    # wtype legt für jeden Aufruf eine neue virtuelle Tastatur an. Deren erste Taste ging in der VM gelegentlich
    # verloren (5.12.: 3 von 13 Läufen – einmal das Enter, zweimal das "N" nach Strg+A). Deshalb vorweg eine
    # harmlose Umschalttaste und eine kurze Pause. Echte Tastaturen betrifft das nicht (eine Tastatur, ein Keymap).
    sh(["wtype", "-P", "Shift_L", "-p", "Shift_L", "-s", "150"] + list(args), user="one",
       env={"WAYLAND_DISPLAY": wayland_display()}, check_rc=True)


def vorlage_text():
    try:
        with open(VORLAGE_JSON) as f:
            return json.load(f)["text"]
    except (OSError, ValueError, KeyError):
        return None


def vorlage_pid():
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/vorlage#token="])
    p = out.split()
    return int(p[0]) if p else None


def vorlage_token():
    p = vorlage_pid()
    if p is None:
        return None
    with open("/proc/%d/cmdline" % p, "rb") as f:
        for a in f.read().split(b"\0"):
            if b"/vorlage#token=" in a:
                return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()
    return None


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


def hits():
    with urllib.request.urlopen(TEST + "/hits", timeout=5) as r:
        return json.loads(r.read())


def tile_rect(art):
    for t in tiles().values():
        if t.get("art") == art and t["visible"]:
            r = t["rect"]
            return r["x"], r["y"], r["w"], r["h"]
    return None


def region(raw, w, rect):
    x, y, ww, hh = rect
    return b"".join(raw[((y + yy) * w + x) * 3:((y + yy) * w + x + ww) * 3] for yy in range(0, hh, 4))


def main():
    print("E4 – Vorlagen-Kachel")
    start_probe_server()
    restart_service()
    alt = vorlage_text()                  # am Ende wieder so (None: Standardtext, keine Datei)
    ctl("open", TEST + "/A.html")
    rc, r = ctl("befehl", "vorlage.oeffnen")
    check("vorlage.oeffnen öffnet eine Kachel", rc == 0 and r, r)
    check("Vorlagen-Kachel erscheint", wait_until(lambda: tile_rect("vorlage") is not None, 15), tiles())
    p = wait_until(vorlage_pid, 10)
    check("eigener cog-Prozess für die Vorlage", p is not None)
    if p:
        with open("/proc/%d/cgroup" % p) as f:
            cg = f.read().strip()
        check("Vorlagen-Kachel nicht in der Web-cgroup (erreicht den Daemon)", not cg.endswith("/web"), cg)
    tok = vorlage_token()
    check("eigenes Token (≥ 43 Zeichen)", tok is not None and len(tok) >= 43)

    # Endpunkt der Vorlage: nur lesend
    st, out = api("GET", "/api/variablen", tok)
    check("GET /api/variablen mit Vorlagen-Token: 200", st == 200, st)
    w = out.get("werte", {}) if isinstance(out, dict) else {}
    check("zeit im Format HH:MM:SS", re.match(r"^\d\d:\d\d:\d\d$", w.get("zeit", "")), w.get("zeit"))
    check("datum im Format TT.MM.JJJJ", re.match(r"^\d\d\.\d\d\.\d{4}$", w.get("datum", "")), w.get("datum"))
    check("akku in der VM: – (kein Akku)", w.get("akku") == "–", w.get("akku"))
    check("netz: verbunden", w.get("netz") == "verbunden", w.get("netz"))
    check("kacheln_anzahl: 2", w.get("kacheln_anzahl") == "2", w.get("kacheln_anzahl"))
    check("nur Whitelist-Variablen", set(w) == {"zeit", "datum", "akku", "netz", "arbeitsraum", "layout",
                                                 "kacheln_anzahl", "stromsparen", "netzteil"}, sorted(w))
    check("stromsparen in der VM: aus (automatisch wirkt seit 3zj nur im Akkubetrieb), netzteil: ja",
          (w.get("stromsparen"), w.get("netzteil")) == ("aus", "ja"), (w.get("stromsparen"), w.get("netzteil")))
    time.sleep(1.1)
    st, out2 = api("GET", "/api/variablen", tok)
    check("zeit ändert sich nach 1 s", out2["werte"]["zeit"] != w.get("zeit"))
    for method, path, body in (("GET", "/api/state", None), ("GET", "/api/vorlage", None),
                               ("POST", "/api/befehle/vorlage.setzen", {"text": "x"}),
                               ("POST", "/api/befehle/kachel.oeffnen", {"url": TEST + "/pwned-vorlage"}),
                               ("GET", "/api/befehle", None), ("GET", "/api/suche", None)):
        st, o = api(method, path, tok, body)
        check("Vorlagen-Token: %s %s verboten (403)" % (method, path), st == 403, st)
    st, o = api("GET", "/api/variablen", "geraten-" + "x" * 40)
    check("falsches Token: 401", st == 401, st)

    # Script-Injektion im Vorlagentext bleibt Text; unbekannter Platzhalter bleibt sichtbar
    n_vorher = len([h for h in hits() if "injektion" in h])
    text = ('Es ist {zeit}. Akku: {akku}. Netz: {netz}. Raum: {arbeitsraum} {gibtsnicht} '
            '<img src="' + TEST + '/injektion.png"><script>fetch("' + TEST + '/injektion-js")</script>')
    rc, r = ctl("befehl", "vorlage.setzen", text)
    check("vorlage.setzen nimmt den Text", rc == 0 and r and r["ergebnis"]["unbekannt"] == ["{gibtsnicht}"], r)
    time.sleep(3)
    check("Injektion lädt nichts nach (kein Abruf von /injektion*)",
          len([h for h in hits() if "injektion" in h]) == n_vorher, [h for h in hits() if "injektion" in h])
    st, out = api("GET", "/api/variablen", tok)
    check("Teile: Text, Variablen und unbekannter Platzhalter als Text",
          ["unbekannt", "{gibtsnicht}"] in out["teile"] and ["var", "zeit"] in out["teile"], out["teile"][:6])
    rc, r = ctl("befehl", "vorlage.setzen", "Es ist {zeit}.\nAm {datum} · Netz {netz} · Akku {akku}\n"
                "{kacheln_anzahl} Kacheln · {layout}")
    time.sleep(1.5)

    # Seite aktualisiert sich (zeit jede Sekunde): Bildausschnitt ändert sich
    rect = tile_rect("vorlage")
    w1, h1, raw1 = _pixels()
    time.sleep(1.3)
    w2, h2, raw2 = _pixels()
    check("Kachel aktualisiert die Uhrzeit (Bild ändert sich)", rect and region(raw1, w1, rect) != region(raw2, w2, rect))
    screenshot("e4-1-vorlage")

    # Web-Kachel erreicht weder Variablen noch Befehle
    ctl("open", TEST + "/probe.html")
    rep = wait_until(lambda: [r for r in reports() if "variablen" in r], 20)
    if rep:
        r = rep[-1]
        info("Probe: variablen=%s, variablen_token=%s, vorlage_seite=%s, befehl_json=%s" % (
            r.get("variablen"), r.get("variablen_token"), r.get("vorlage_seite"), r.get("befehl_json")))
        check("Web-Kachel liest keine Variablen", r.get("variablen", "").startswith("BLOCKIERT")
              and r.get("variablen_token", "").startswith("BLOCKIERT"), r)
        check("Web-Kachel erreicht die Befehls-API nicht", r.get("befehl_json", "").startswith("BLOCKIERT"), r)
    else:
        check("Probe-Kachel hat gemeldet", False)

    # Bearbeiten in der Suche: "vorlage bearbeiten" tippen, Enter, Text ersetzen, Strg+Enter speichert
    key("-P", "Super_L", "-p", "Super_L")
    check("Suche offen", wait_until(lambda: state().get("suche_offen"), 5))
    check("Suche hat den Tastaturfokus (Sway)", wait_until(lambda: (suche_window() or {}).get("focused"), 5))
    time.sleep(0.6)
    key("vorlage bearbeiten")
    time.sleep(0.8)
    key("-k", "Return")
    time.sleep(0.8)
    key("-M", "ctrl", "a", "-m", "ctrl")
    key("Neu: {zeit} {quatsch}")
    time.sleep(0.5)
    screenshot("e4-2-bearbeiten")
    key("-M", "ctrl", "-k", "Return", "-m", "ctrl")
    check("Strg+Enter speichert den Text aus der Suche",
          wait_until(lambda: vorlage_text() == "Neu: {zeit} {quatsch}", 5), vorlage_text())
    check("Suche danach geschlossen", wait_until(lambda: not state().get("suche_offen"), 5))

    # Letzter Zustand: Vorlagen-Kachel kommt nach Neustart wieder (ohne URL/Token im Zustand)
    time.sleep(1.5)
    with open("/home/one/.local/state/onehumanity-os/zuletzt.json") as f:
        z = f.read()
    check("zuletzt.json enthält die Vorlage ohne Token", '"art": "vorlage"' in z and tok not in z)
    restart_service(keep_state=True)
    check("nach Neustart wieder eine Vorlagen-Kachel (ggf. auf einem weiteren Desktop)",
          wait_until(lambda: [t for t in tiles().values() if t.get("art") == "vorlage"], 15), tiles())
    check("neues Token nach Neustart", wait_until(vorlage_token, 10) not in (None, tok))
    # Vorlage wie vorher: Sonst zeigte die Test-VM danach „Neu: … {quatsch}“ (PLAN.md 3zf)
    if alt is None:
        stop_service()
        try:
            os.remove(VORLAGE_JSON)
        except OSError:
            pass
    else:
        ctl("befehl", "vorlage.setzen", alt)
    restart_service()
    check("Vorlage wieder wie vor dem Test", vorlage_text() == alt, vorlage_text())
    finish()


if __name__ == "__main__":
    main()
