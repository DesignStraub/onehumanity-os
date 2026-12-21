#!/usr/bin/env python3
"""Stromsparen S1: Erkennung, Einstellung, Befehl, Variablen, Anzeige. Als root in der VM (Profil dev).

Die VM hat keinen Akku (/sys/class/power_supply leer), meldet als Gehäuse 1 (Other), und systemd-detect-virt erkennt sie:
- Standard „Automatisch“ wirkt dort seit PLAN.md 3zj nicht (nur im Akkubetrieb; Entscheidung vom 21.12.: alle
  Fenster laufen frei), Grund „virtuelle Maschine“ – im Zustand (GET /api/state), in der Einstellungs-Kachel
  (GET /api/einstellungen) und in den Variablen (stromsparen = aus, netzteil = ja).
- Echter Klick auf „An“ in Einstellungen › Energie: wirkt (Grund „an“, ohne Akku nur die leichten Maßnahmen),
  gemerkt in einstellungen.json, Variable stromsparen = an; bleibt nach einem Neustart des Daemons.
- Die zentrale Suche findet den Befehl und darf ihn ausführen; Unsinn wird abgelehnt, die Vorlage darf nichts.
Akku, Wechsel zum Netzteil und Gehäusetypen prüfen nur die Unit-Tests mit Test-Backend (test_geraete.py,
test_einstellungen.py); auf einem echten Laptop ungetestet.
Aufräumen (immer): Modus wie vorher (fehlte er, „automatisch“ = Standard).
"""
import json
import os
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (STATE_DIR, _pixels, check, ctl, finish, http, info, restart_service, screenshot, sh,  # noqa: E402
                 shell_token, suche_token, tiles, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
AUTO_VM = {"modus": "automatisch", "wirksam": False, "stark": False, "grund": "vm", "laptop": False,
           "netzteil": True}


def json_datei(name):
    try:
        with open(os.path.join(STATE_DIR, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def lies(pfad):
    try:
        with open(pfad) as f:
            return f.read().strip()
    except OSError as e:
        return "fehlt (%s)" % e.strerror


def api(method, path, tok, body=None):
    h = {"X-OneHumanity-Token": tok}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    st, _, raw = http(method, path, h, data)
    try:
        return st, json.loads(raw or b"null")
    except ValueError:
        return st, raw


def token(seite):
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/%s#token=" % seite])
    for p in out.split()[:1]:
        with open("/proc/%s/cmdline" % p, "rb") as f:
            for a in f.read().split(b"\0"):
                if ("/%s#token=" % seite).encode() in a:
                    return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()
    return None


def variablen():
    """Werte der Variablen (Shell-Token: darf alles lesen). Der Daemon frischt sie höchstens alle 5 s auf."""
    st, out = api("GET", "/api/variablen", shell_token())
    return (out or {}).get("werte", {}) if st == 200 else {"status": st}


def stand():
    return (ctl("state")[1] or {}).get("stromsparen")


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), str(W), str(H)], check_rc=True)
    time.sleep(0.6)


def einstellungen_rect():
    for t in tiles().values():
        if t.get("art") == "einstellungen" and t["visible"]:
            return t["rect"]
    return None


def gewaehlte_knoepfe(rect):
    """Gewählte Segment-Knöpfe (weiß, var(--wahl), 24 px hoch) im Inhalt der Einstellungs-Kachel, von oben:
    [(x0, x1, y_mitte)]. Gesucht werden waagrechte weiße Läufe ab 16 px; Zeilen mit Schrift dazwischen (kürzere
    Läufe) überbrückt die Lücke von höchstens 12 Zeilen. Die Seitenleiste (256 px) bleibt außen vor."""
    w, _h, raw = _pixels()
    x_a, x_e = rect["x"] + 260, rect["x"] + rect["w"] - 2
    zeilen = []
    for y in range(rect["y"], rect["y"] + rect["h"]):
        laeufe, start = [], None
        for x in range(x_a, x_e):
            i = (y * w + x) * 3
            weiss = min(raw[i:i + 3]) >= 235
            if weiss and start is None:
                start = x
            elif not weiss and start is not None:
                if x - start >= 16:
                    laeufe.append((start, x))
                start = None
        if laeufe:
            zeilen.append((y, min(a for a, _ in laeufe), max(e for _, e in laeufe)))
    knoepfe, akt = [], None
    for y, a, e in zeilen:
        if akt and y - akt[3] <= 12 and a < akt[1] + 4 and e > akt[0] - 4:
            akt = [min(akt[0], a), max(akt[1], e), akt[2], y]
        else:
            if akt:
                knoepfe.append(akt)
            akt = [a, e, y, y]
    if akt:
        knoepfe.append(akt)
    return [(a, e, (y0 + y1) // 2) for a, e, y0, y1 in knoepfe if 18 <= y1 - y0 + 1 <= 30]


def ablauf():
    info("power_supply: %s; chassis_type: %s" % (sorted(os.listdir("/sys/class/power_supply"))
                                                 if os.path.isdir("/sys/class/power_supply") else "fehlt",
                                                 lies("/sys/class/dmi/id/chassis_type")))
    # --- 1. Standard: Automatisch, in der VM ohne Wirkung („virtuelle Maschine“, 3zj) --------------------------
    s = ctl("state")[1] or {}
    check("Zustand: Stromsparen automatisch, wirkt nicht, Grund virtuelle Maschine", s.get("stromsparen") == AUTO_VM,
          s.get("stromsparen"))
    strom = (s.get("geraete") or {}).get("strom") or {}
    info("systemd-detect-virt: %s" % strom.get("vm"))
    check("Stromlage der VM: kein Systemakku, kein Laptop, Netzteil, als VM erkannt",
          dict(strom, vm=None) == {"systemakku": False, "gehaeuse": None, "laptop": False, "netzteil": True,
                                   "akkubetrieb": False, "vm": None} and bool(strom.get("vm")), strom)
    v = wait_until(lambda: variablen().get("stromsparen") == "aus" and variablen(), 8)
    check("Variablen: stromsparen = aus, netzteil = ja", v and v.get("netzteil") == "ja", variablen())

    rc, r = ctl("befehl", "einstellungen.oeffnen", "bereich=energie")
    check("Einstellungen › Energie geöffnet", rc == 0 and wait_until(einstellungen_rect, 15), r)
    tok = wait_until(lambda: token("einstellungen"), 10)
    st, z = api("GET", "/api/einstellungen", tok)
    check("Einstellungs-Kachel: gleicher Stand und die drei Modi",
          st == 200 and z.get("stromsparen") == AUTO_VM and z.get("stromsparen_modi") == ["aus", "an", "automatisch"],
          (st, z.get("stromsparen") if isinstance(z, dict) else z))
    rect = einstellungen_rect()
    knoepfe = wait_until(lambda: gewaehlte_knoepfe(rect), 10)
    screenshot("s1-1-automatisch-vm")
    check("Zeile Stromsparen sichtbar: gewählter Knopf (Automatisch) oben im Bereich", bool(knoepfe), knoepfe)

    # --- 2. Echter Klick auf „An“ (links neben „Automatisch“) ---------------------------------------------------
    if knoepfe:
        x0, _x1, y = knoepfe[0]
        klick(x0 - 14, y)
        an = wait_until(lambda: (stand() or {}).get("modus") == "an", 5)
        st = stand() or {}
        check("Klick auf „An“: wirkt, Grund „an“, ohne Akku nur leichte Maßnahmen",
              an and st.get("wirksam") is True and st.get("stark") is False and st.get("grund") == "an", st)
        check("gemerkt in einstellungen.json", json_datei("einstellungen.json").get("stromsparen") == "an")
        neu = wait_until(lambda: [k for k in gewaehlte_knoepfe(rect) if abs(k[2] - y) <= 3 and k[1] <= x0 + 1], 5)
        screenshot("s1-2-an")
        check("gewählter Knopf ist jetzt „An“ (links von Automatisch)", bool(neu),
              (knoepfe[0], gewaehlte_knoepfe(rect)))
    v = wait_until(lambda: variablen().get("stromsparen") == "an" and variablen(), 8)
    check("Variablen: stromsparen = an, netzteil = ja", v and v.get("netzteil") == "ja", variablen())

    # --- 3. Rollen und Unsinn -----------------------------------------------------------------------------------
    rc, r = ctl("befehl", "stromsparen.setzen", "immer")
    check("Unsinn abgelehnt (bad_params)", rc != 0 and ((r or {}).get("error") or {}).get("code") == "bad_params", r)
    st, o = api("POST", "/api/befehle/stromsparen.setzen", tok, {"modus": "aus"})
    check("Einstellungs-Token darf stromsparen.setzen (aus)",
          st == 200 and o["ergebnis"]["grund"] == "aus" and o["ergebnis"]["wirksam"] is False, (st, o))
    ctl("befehl", "vorlage.oeffnen")
    vtok = wait_until(lambda: token("vorlage"), 10)
    st, o = api("POST", "/api/befehle/stromsparen.setzen", vtok, {"modus": "an"})
    check("Vorlagen-Token darf es nicht (403)", st == 403, (st, o))

    # --- 4. Zentrale Suche: findet den Befehl und darf ihn ausführen ---------------------------------------------
    ctl("befehl", "suche.oeffnen")
    stok = wait_until(suche_token, 10)
    st, o = api("GET", "/api/suche?q=" + urllib.parse.quote("stromsparen"), stok)
    treffer = [x for x in (o.get("vorschlaege", []) if isinstance(o, dict) else [])
               if x.get("befehl") == "stromsparen.setzen"]
    check("Suche „stromsparen“: An, Aus und Automatisch",
          st == 200 and sorted(x["args"]["modus"] for x in treffer) == ["an", "aus", "automatisch"], (st, o))
    st, o = api("POST", "/api/befehle/stromsparen.setzen", stok, {"modus": "an"})
    check("Such-Token darf stromsparen.setzen (an)", st == 200 and o["ergebnis"]["modus"] == "an", (st, o))
    ctl("befehl", "suche.schliessen")

    # --- 5. Nach einem Neustart des Daemons gilt die Einstellung weiter ------------------------------------------
    restart_service()
    st = wait_until(stand, 10) or {}
    check("nach dem Neustart: weiter an", st.get("modus") == "an" and st.get("wirksam") is True, st)


def main():
    print("S1 – Stromsparen: Erkennung, Einstellung, Befehl, Variablen, Anzeige")
    alt = json_datei("einstellungen.json").get("stromsparen")
    restart_service()
    ctl("befehl", "layout.setzen", "full")
    if alt not in (None, "automatisch"):
        info("Modus war %s: für den Test auf automatisch" % alt)
        ctl("befehl", "stromsparen.setzen", "automatisch")
    try:
        ablauf()
    finally:
        ctl("befehl", "stromsparen.setzen", alt or "automatisch")
        check("aufgeräumt: Modus wie vorher (%s)" % (alt or "automatisch"),
              json_datei("einstellungen.json").get("stromsparen") == (alt or "automatisch"))
        restart_service()
    finish()


if __name__ == "__main__":
    main()
