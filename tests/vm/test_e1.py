#!/usr/bin/env python3
"""E1: Befehlsmodell, Favoriten, aktuelle URL, Tastenkürzel. Als root in der VM."""
import glob
import json
import os
import pwd
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (PORT, RT, TEST, check, ctl, finish, http, info, restart_service, screenshot,  # noqa: E402
                 shell_token, start_probe_server, swaymsg, tasten, tiles, unpainted_tiles, wait_painted,
                 wait_until)

STATE = "/home/one/.local/state/onehumanity-os"
FAV = os.path.join(STATE, "favoriten.json")
ONE = pwd.getpwnam("one")
WANT = ["kachel.oeffnen", "kachel.schliessen", "kachel.verschieben", "layout.setzen", "raum.speichern",
        "raum.laden", "favorit.hinzufuegen", "favorit.oeffnen", "favorit.entfernen"]


def key(*args):
    tasten(*args)


def befehl(*args):
    return ctl("befehl", *args)


def layout_of(output="HEADLESS-1"):
    return [o["layout"] for o in ctl("state")[1]["outputs"] if o["name"] == output][0]


def close_all():
    for tid in list(tiles()):
        ctl("close", tid)
    wait_until(lambda: not tiles(), 10)


def favs_file():
    with open(FAV) as f:
        return json.load(f)


def main():
    print("E1 – Befehle")
    start_probe_server()
    if os.path.exists(FAV):
        os.unlink(FAV)
    restart_service()

    rc, out = ctl("befehle")
    names = [c["name"] for c in (out or {}).get("befehle", [])]
    check("Liste enthält alle geforderten Befehle", set(WANT) <= set(names), names)
    check("jeder Befehl hat eine Beschreibung und ein Parameter-Schema",
          all(c["beschreibung"] and isinstance(c["parameter"], list) for c in out["befehle"]))
    info("Befehle: " + ", ".join(names))

    rc, out = befehl("kachel.oeffnen", TEST + "/A.html")
    check("onectl befehl kachel.oeffnen", rc == 0 and out["ergebnis"]["url"] == TEST + "/A.html", out)
    rc, out = befehl("layout.setzen", "quarters")
    check("onectl befehl layout.setzen quarters", rc == 0 and layout_of() == "quarters", out)
    rc, out = befehl("gibts.nicht")
    check("unbekannter Befehl -> unknown_command", rc != 0 and out["error"]["code"] == "unknown_command", out)
    rc, out = befehl("layout.setzen", "riesig")
    check("ungültiger Parameter -> bad_params mit Meldung", rc != 0 and out["error"]["code"] == "bad_params"
          and "layout.setzen(name)" in out["error"]["message"], out)
    info("Meldung: " + out["error"]["message"])
    rc, out = befehl("kachel.oeffnen", "file:///etc/shadow")
    check("kachel.oeffnen mit file: abgelehnt", rc != 0 and out["error"]["code"] == "bad_url", out)
    rc, out = befehl("favorit.oeffnen", "abc")
    check("Zahl-Parameter mit Text abgelehnt", rc != 0 and out["error"]["code"] == "bad_params", out)
    rc, out = befehl("kachel.schliessen", "zuviel")
    check("überzählige Werte abgelehnt", rc != 0 and out["error"]["code"] == "bad_params", out)

    # Über die Shell-API (Token, Host, Origin)
    token = shell_token()
    h = {"Host": "127.0.0.1:%d" % PORT, "X-OneHumanity-Token": token, "Content-Type": "application/json"}
    st, _, body = http("POST", "/api/befehle/kachel.oeffnen", h, json.dumps({"url": TEST + "/B.html"}).encode())
    check("Befehl über die Shell-API", st == 200 and any(t["url"].endswith("/B.html") for t in tiles().values()), body)
    st, _, body = http("GET", "/api/befehle", h)
    check("Befehlsliste über die Shell-API", st == 200 and b"favorit.oeffnen" in body)
    st, _, _ = http("POST", "/api/befehle/kachel.schliessen", {"Host": h["Host"]})
    check("Befehl ohne Token -> 401", st == 401)
    st, _, _ = http("POST", "/api/befehle/kachel.schliessen", dict(h, Origin="http://127.0.0.1:8099"))
    check("Befehl von fremdem Origin -> 403", st == 403)
    st, _, _ = http("POST", "/api/befehle/kachel.oeffnen", dict(h, Host="evil.example:%d" % PORT),
                    json.dumps({"url": TEST + "/C.html"}).encode())
    check("Befehl mit falschem Host -> 403", st == 403)

    # Tastenkürzel starten nichts: Sway meldet sie dem Daemon (nop, IPC-Ereignis "binding"), der führt den Befehl aus
    conf = (glob.glob(RT + "/sway.conf") + glob.glob(RT + "/*.conf"))
    lines = []
    for c in conf:
        with open(c) as f:
            lines += [l.strip() for l in f if l.strip().startswith("bindsym")]
    check("Sway-Konfiguration hat Tastenkürzel", len(lines) >= 40, conf)
    # Dazu Alt+Linksklick, ebenfalls ein "nop", das der Daemon als Ereignis sieht (Ziehen).
    ZIEHEN = "bindsym --whole-window Mod1+button1 nop onehumanity-ziehen"
    andere = [l for l in lines if l != ZIEHEN]

    def nur_befehl(l):
        return " nop onehumanity-befehl befehl " in l and " exec" not in " " + l

    check("jedes Tastenkürzel meldet nur 'befehl …' an den Daemon (nop, kein exec)",
          andere and all(nur_befehl(l) for l in andere), [l for l in andere if not nur_befehl(l)][:3])
    check("Ziehen-Belegung vorhanden", ZIEHEN in lines)
    check("Super+1..9 nicht belegt (reserviert für Arbeitsräume)",
          not any(l.split()[1] in ["Mod4+%d" % n for n in range(1, 10)] for l in lines))
    key("-M", "logo", "-M", "ctrl", "3", "-m", "ctrl", "-m", "logo")
    check("Super+Strg+3 -> layout thirds", wait_until(lambda: layout_of() == "thirds", 5))
    # Nur ein Tastendruck löst ein Kürzel aus: Derselbe nop als IPC-Befehl erzeugt kein binding-Ereignis.
    swaymsg("nop onehumanity-befehl befehl layout.setzen full")
    time.sleep(1)
    check("nop über Sway-IPC löst keinen Befehl aus (nur ein Tastendruck)", layout_of() == "thirds", layout_of())

    # Aktuelle URL
    print("E1 – aktuelle URL und Favoriten")
    close_all()
    befehl("layout.setzen", "halves")
    rc, out = befehl("kachel.oeffnen", TEST + "/nav.html")
    tid = out["ergebnis"]["id"]
    ok = wait_until(lambda: tiles()[tid]["current_url"] == TEST + "/B.html?weiter=1", 15)
    check("Navigation in der Kachel: current_url folgt (Start-URL bleibt)",
          ok and tiles()[tid]["url"] == TEST + "/nav.html", tiles().get(tid))

    # Favoriten
    rc, out = befehl("favorit.hinzufuegen")
    check("favorit.hinzufuegen merkt die aktuelle URL der aktiven Kachel",
          rc == 0 and out["ergebnis"]["favorit"]["url"] == TEST + "/B.html?weiter=1", out)
    st = os.stat(FAV)
    check("favoriten.json: 0600, Eigentümer one, im Zustandsverzeichnis",
          stat.S_IMODE(st.st_mode) == 0o600 and st.st_uid == ONE.pw_uid)
    check("Datei-Inhalt entspricht dem Schema", favs_file() == {"version": 1, "favoriten": [
        {"typ": "kachel", "url": TEST + "/B.html?weiter=1", "feld": 0}]}, favs_file())
    rc, out = befehl("raum.speichern", "e1raum")
    rc, out = befehl("favorit.hinzufuegen", "raum=e1raum")
    check("Arbeitsraum als Favorit 2", rc == 0 and out["ergebnis"]["nummer"] == 2, out)
    rc, out = befehl("favorit.hinzufuegen", "raum=gibtsnicht")
    check("nicht vorhandener Arbeitsraum abgelehnt", rc != 0 and out["error"]["code"] == "not_found", out)
    snap = ctl("state")[1]
    check("Favoriten stehen im Zustand für die Shell", len(snap["favoriten"]["liste"]) == 2 and
          snap["favoriten"]["fehler"] is None, snap.get("favoriten"))

    close_all()
    key("-M", "logo", "-M", "shift", "1", "-m", "shift", "-m", "logo")
    check("Super+Shift+1 öffnet Favorit 1",
          wait_until(lambda: [t for t in tiles().values() if t["url"] == TEST + "/B.html?weiter=1"], 10), tiles())
    key("-M", "ctrl", "-M", "alt", "-M", "shift", "2", "-m", "shift", "-m", "alt", "-m", "ctrl")
    check("Strg+Alt+Shift+2 öffnet Favorit 2 (Arbeitsraum e1raum)",
          wait_until(lambda: [t["url"] for t in tiles().values()] == [TEST + "/B.html?weiter=1"]
                     and len(tiles()) == 1 and layout_of() == "halves", 10), tiles())
    check("geladene Kachel bereit und gezeichnet",
          wait_until(lambda: all(t["ready"] for t in tiles().values()), 10) and wait_painted(), unpainted_tiles())
    screenshot("e1-1-favoriten")

    # Super+M merkt die aktive Kachel
    close_all()
    rc, out = befehl("kachel.oeffnen", TEST + "/C.html")
    wait_until(lambda: all(t["ready"] for t in tiles().values()), 10)
    key("-M", "logo", "m", "-m", "logo")
    check("Super+M merkt die aktive Kachel als Favorit 3",
          wait_until(lambda: len(favs_file()["favoriten"]) == 3 and favs_file()["favoriten"][2]["url"] == TEST + "/C.html", 5),
          favs_file())

    # Stern der Leiste: dieselbe Anfrage wie die Shell (Token). Ein zweiter Klick entfernt den Favoriten (6.12.).
    rc, out = befehl("kachel.oeffnen", TEST + "/D.html")

    def stern():
        st, _, body = http("POST", "/api/befehle/favorit.umschalten", h, b"{}")
        try:
            return st, json.loads(body)["ergebnis"]
        except (ValueError, KeyError, TypeError):
            return st, body
    st, erg = stern()
    check("Stern der Leiste (favorit.umschalten) merkt D als Favorit 4",
          st == 200 and isinstance(erg, dict) and erg.get("nummer") == 4 and len(favs_file()["favoriten"]) == 4, erg)
    st, erg = stern()
    check("  noch einmal: Favorit 4 entfernt",
          st == 200 and isinstance(erg, dict) and erg.get("entfernt") == 4 and len(favs_file()["favoriten"]) == 3, erg)
    st, erg = stern()
    check("  und noch einmal: wieder Favorit 4", st == 200 and len(favs_file()["favoriten"]) == 4, erg)

    rc, out = befehl("favorit.entfernen", "3")
    check("favorit.entfernen 3", rc == 0 and [f.get("url") for f in favs_file()["favoriten"]][2] == TEST + "/D.html")
    rc, out = befehl("favorit.oeffnen", "9")
    check("nicht vorhandener Favorit -> not_found", rc != 0 and out["error"]["code"] == "not_found", out)

    # Überlebt den Neustart
    restart_service()
    check("Favoriten überleben den Neustart", len(ctl("state")[1]["favoriten"]["liste"]) == 3)

    # Ungültige Datei: klare Meldung, Datei bleibt unverändert
    print("E1 – ungültige favoriten.json")
    for name, content in {
        "file-url": json.dumps({"version": 1, "favoriten": [{"typ": "kachel", "url": "file:///etc/shadow"}]}),
        "programm": json.dumps({"version": 1, "favoriten": [{"typ": "programm", "befehl": "xterm"}]}),
        "kein-json": "{ kaputt",
    }.items():
        with open(FAV, "w") as f:
            f.write(content)
        os.chown(FAV, ONE.pw_uid, ONE.pw_gid)
        rc, out = befehl("favorit.oeffnen", "1")
        err = (out or {}).get("error", {})
        check("abgelehnt: %s (bad_favorites, Meldung nennt favoriten.json)" % name,
              rc != 0 and err.get("code") == "bad_favorites" and "favoriten.json" in err.get("message", ""), out)
        rc, out = befehl("favorit.hinzufuegen", "raum=e1raum")
        with open(FAV) as f:
            check("Datei bleibt unverändert (%s)" % name, f.read() == content)
        snap = ctl("state")[1]
        check("Shell sieht die Fehlermeldung (%s)" % name, snap["favoriten"]["fehler"] and not snap["favoriten"]["liste"])
    info("Meldung: " + err.get("message", ""))
    os.unlink(FAV)
    close_all()
    finish()


if __name__ == "__main__":
    main()
