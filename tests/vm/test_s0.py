#!/usr/bin/env python3
"""Stromsparen S0: Bildschirm dimmen und ausschalten, Energieprofil. Als root in der VM (Profil dev),
Headless-Sitzung, echte Eingaben über den virtuellen Zeiger (zeiger.py).

Geprüft von außen (Sway, CLI, Bildschirmpixel, Journal, Dienst-Socket):
- bildschirm.automatisch 1: nach etwa 30 s ohne Eingabe wird es dunkler. Die VM hat keine Hintergrundbeleuchtung,
  also legt die System-Ebene eine dunkle Fläche über alles (Pixel der Kachel auf etwa 40 %).
- Nach etwa 60 s schaltet der Daemon die Ausgabe aus (swaymsg get_outputs: power false).
- Eine Mausbewegung weckt: Ausgabe an, Fläche weg, Pixel wie vorher.
- Danach geht es von vorn los (die Ebene lebt nach dem Aus und An weiter); Wecken aus dem Dimmen allein.
- Die Einstellung gilt nach einem Neustart des Daemons weiter (einstellungen.json).
- 0 = nie: nach 40 s ohne Eingabe noch hell und an.
- Energieprofil: Der Dienst meldet, was das Gerät anbietet. Die VM bietet keines an → 409 not_available und
  nichts gemerkt; bietet ein Gerät eines an, wird es gesetzt und wieder auf "ausgeglichen" gestellt.
Aufräumen (immer): alte Zeit für "Bildschirm aus" zurück, Ausgabe an.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, STATE_DIR, TEST, _pixels, check, ctl, finish, info, restart_service, screenshot,  # noqa: E402
                 sh, start_probe_server, swaymsg, wait_tile_rect, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
VOLL = (12, 12, 1256, 724)                # Abstand 12, Leiste 52
GELB = (0xF6, 0xC5, 0x60)                 # Kachel A des Testservers
SOCK = "/run/onehumanity-os-einstellungen/dienst.sock"


def befehl(*args):
    return ctl("befehl", *args)


def fehlercode(r):
    return ((r or {}).get("error") or {}).get("code")


def zeiger(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "bewegen", str(x), str(y), str(W), str(H)], check_rc=True)


def pixel(x, y):
    w, _h, raw = _pixels()
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def an():
    """Ausgabe an? (Sway 1.10: "power" in get_outputs)"""
    o = [o for o in swaymsg("-t", "get_outputs") if o["name"] == "HEADLESS-1"][0]
    return o.get("power")


def mitte():
    return VOLL[0] + VOLL[2] // 2, VOLL[1] + VOLL[3] // 2


def nah(farbe, soll, toleranz):
    return farbe is not None and all(abs(a - b) <= toleranz for a, b in zip(farbe, soll))


def hell():
    return nah(pixel(*mitte()), GELB, 8)


def dunkel():
    # schwarze Fläche mit 60 % Deckkraft über Gelb: etwa 40 % des Werts (Rundung, pixman)
    return nah(pixel(*mitte()), tuple(int(c * 0.4) for c in GELB), 14)


def journal(seit):
    return sh(["journalctl", "-u", SERVICE, "--since", seit, "-o", "cat"])[1]


def json_datei(name):
    try:
        with open(os.path.join(STATE_DIR, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def dienst(anfrage):
    """Eine Anfrage an den Einstellungs-Dienst als one (wie der Daemon). Antwort als dict."""
    code = ("import socket\ns=socket.socket(socket.AF_UNIX)\ns.connect(%r)\ns.sendall(%r)\n"
            "print(s.makefile().readline().strip())" % (SOCK, json.dumps(anfrage).encode() + b"\n"))
    rc, out, _ = sh(["runuser", "-u", "one", "--", "python3", "-c", code])
    try:
        return json.loads(out)
    except ValueError:
        return {"raw": out}


def warte_dunkel(t0, name):
    """Wartet aufs Dimmen (bis 50 s nach t0) und prüft die Zeit (etwa 30 s)."""
    erreicht = wait_until(dunkel, 50, step=1.0)
    dt = time.monotonic() - t0
    check("%s: nach etwa 30 s ohne Eingabe dunkler (Fläche der Ebene)" % name, erreicht and 22 <= dt <= 45,
          "%.0f s, Pixel %s" % (dt, pixel(*mitte())))
    return erreicht


def ablauf():
    rc, a = ctl("open", TEST + "/A.html")
    check("Kachel A geöffnet (ganze Fläche)", rc == 0 and wait_tile_rect(a["id"], VOLL), a)
    check("Kachel A ist gezeichnet (gelb)", wait_until(hell, 10), pixel(*mitte()))
    check("Ausgabe ist an", an() is True, an())

    # --- 1. Dimmen nach der halben Zeit, Ausschalten nach der ganzen, Wecken mit der Maus ---------------------
    seit = time.strftime("%Y-%m-%d %H:%M:%S")
    rc, r = befehl("bildschirm.automatisch", "1")
    t0 = time.monotonic()
    check("bildschirm.automatisch 1", rc == 0 and r["ergebnis"] == {"bildschirm_aus": 1}, r)
    check("gemerkt in einstellungen.json", json_datei("einstellungen.json").get("bildschirm_aus") == 1)
    if warte_dunkel(t0, "1"):
        screenshot("s0-1-gedimmt")
    check("noch an, solange nur gedimmt", an() is True, an())
    aus = wait_until(lambda: an() is False, 45, step=1.0)
    dt = time.monotonic() - t0
    check("nach etwa 60 s ohne Eingabe: Ausgabe aus (power false)", aus and 52 <= dt <= 80, "%.0f s" % dt)
    j = journal(seit)
    check("Protokoll: gedimmt (Fläche der Ebene) und Bildschirme aus",
          "Bildschirm gedimmt (Fläche der Ebene)" in j and "Bildschirme aus (keine Eingabe seit 1 min)" in j, j[-600:])
    time.sleep(2)
    zeiger(200, 200)
    t1 = time.monotonic()
    check("Mausbewegung weckt: Ausgabe wieder an", wait_until(lambda: an() is True, 5), an())
    check("... und die dunkle Fläche ist weg", wait_until(hell, 5), pixel(*mitte()))
    screenshot("s0-2-wach")

    # --- 2. Von vorn: die Ebene meldet nach dem Aus und An weiter; Wecken aus dem Dimmen allein ----------------
    warte_dunkel(t1, "2 (nach dem Wecken)")
    zeiger(300, 300)
    check("Mausbewegung hellt auf (ohne Aus dazwischen)", wait_until(hell, 5) and an() is True, pixel(*mitte()))

    # --- 3. Nach einem Neustart des Daemons gilt die Einstellung weiter -----------------------------------------
    restart_service()
    t2 = time.monotonic()
    befehl("layout.setzen", "full")
    rc, a = ctl("open", TEST + "/A.html")
    check("nach dem Neustart: Kachel A wieder da", rc == 0 and wait_tile_rect(a["id"], VOLL) and wait_until(hell, 10))
    warte_dunkel(t2, "3 (nach dem Neustart)")
    zeiger(400, 300)
    check("Mausbewegung hellt auf", wait_until(hell, 5), pixel(*mitte()))

    # --- 4. 0 = nie ---------------------------------------------------------------------------------------------
    rc, r = befehl("bildschirm.automatisch", "0")
    check("bildschirm.automatisch 0", rc == 0 and r["ergebnis"] == {"bildschirm_aus": 0}, r)
    time.sleep(40)
    check("0 = nie: nach 40 s ohne Eingabe noch hell und an", hell() and an() is True, (pixel(*mitte()), an()))
    rc, r = befehl("bildschirm.automatisch", "3")
    check("nur feste Werte (3 min abgelehnt)", rc != 0 and fehlercode(r) == "bad_params", r)

    # --- 5. Energieprofil ---------------------------------------------------------------------------------------
    st = dienst({"befehl": "status", "args": {}})
    p = ((st.get("ergebnis") or {}).get("profil")) or {}
    info("Energieprofil laut Dienst: %s" % json.dumps(p, ensure_ascii=False))
    vorher = json_datei("einstellungen.json").get("energie_profil")
    if not p.get("verfuegbar"):
        rc, r = befehl("energieprofil.setzen", "leistung")
        check("Gerät ohne Energieprofil (VM): 409 not_available", rc != 0 and fehlercode(r) == "not_available", r)
        check("... und nichts gemerkt", json_datei("einstellungen.json").get("energie_profil") == vorher)
    else:
        ziel = "leistung" if "leistung" in p["profile"] else p["profile"][-1]
        rc, r = befehl("energieprofil.setzen", ziel)
        st = dienst({"befehl": "status", "args": {}})
        check("Energieprofil %s gesetzt (%s)" % (ziel, p.get("quelle")),
              rc == 0 and st["ergebnis"]["profil"]["profil"] == ziel, (r, st))
        befehl("energieprofil.setzen", "ausgeglichen")
    rc, r = befehl("energieprofil.setzen", "turbo")
    check("unbekanntes Profil abgelehnt", rc != 0 and fehlercode(r) == "bad_params", r)
    r = dienst({"befehl": "energie.profil", "args": {"profil": "performance; reboot"}})
    check("Dienst lehnt Unsinn als Profil ab", r.get("ok") is False and r.get("code") == "bad_params", r)


def main():
    print("S0 – Stromsparen: Bildschirm dimmen und aus, Energieprofil")
    start_probe_server()
    alt_aus = json_datei("einstellungen.json").get("bildschirm_aus", 10)
    restart_service()                     # löscht auch sperre.json: kein automatisches Sperren im Test
    befehl("layout.setzen", "full")
    try:
        ablauf()
    finally:
        try:
            if an() is False:
                zeiger(100, 100)
            befehl("bildschirm.automatisch", str(alt_aus))
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as e:
            info("Aufräumen: %s" % e)
        check("aufgeräumt: alte Zeit (%s min), Ausgabe an" % alt_aus,
              json_datei("einstellungen.json").get("bildschirm_aus", 10) == alt_aus and an() is True)
    finish()


if __name__ == "__main__":
    main()
