#!/usr/bin/env python3
"""G2: Mitgelieferte Apps in der VM. Als root (Profil dev).

Geprüft: Jede Web-App des Katalogs lädt in einer eigenen Kachel (cog meldet die Navigation → current_url) und
ist gemalt (Screenshot je App). Apps mit Hinweis tragen ihn seit 9.12. im Treffer der Suche (PLAN.md 3m; bis dahin
state.meldung, das gibt es nicht mehr); ein Bild zeigt ihn unter der App. Notizen speichert Getipptes als Datei in
~/Dateien/Notizen.
Rechner öffnet als System-Kachel. Braucht Internet über das NAT der VM.

Nicht geprüft: Bedienung in den Web-Apps selbst (Inhalt fremder Seiten), Speichern bei den Diensten.
"""
import glob
import json
import os
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (check, ctl, finish, http, info, restart_service, screenshot, sh, state,  # noqa: E402
                 suche_token, suche_window, tiles, wait_painted, wait_until, wayland_display, windows)

sys.path.insert(0, "/usr/local/lib/onehumanity-os/aktuell")
from onehumanity_os import apps  # noqa: E402

NOTIZEN = "/home/one/Dateien/Notizen"


def key(*args):
    # Wie in test_e4: vorweg eine harmlose Taste, die erste Taste einer neuen virtuellen Tastatur ging verloren
    sh(["wtype", "-P", "Shift_L", "-p", "Shift_L", "-s", "150"] + list(args), user="one",
       env={"WAYLAND_DISPLAY": wayland_display()}, check_rc=True)


def fenster_system(t):
    """Fenster einer System-Kachel: über ihre Seite /ART#token= (lib.window_of_tile kennt nur Web-Kacheln)."""
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/%s#token=" % t["art"]])
    pids = {int(p) for p in out.split()}
    return next((w for w in windows() if w["pid"] in pids), None)


def neue_kachel(vorher, timeout=15):
    return wait_until(lambda: next((t for t in tiles().values() if t["id"] not in vorher), None), timeout)


def schliessen_alle():
    for tid in list(tiles()):
        ctl("close", tid)
    wait_until(lambda: not tiles(), 10)


def web_apps():
    print("G2 – Web-Apps")
    for a in apps.APPS:
        if "url" not in a:
            continue
        vorher = set(tiles())
        rc, _r = ctl("befehl", "app.oeffnen", a["name"])
        t = neue_kachel(vorher)
        check("%s: eigene Kachel (Web)" % a["titel"], rc == 0 and t is not None and t["art"] == "web", t)
        if not t:
            continue
        host = a["url"].split("/")[2]
        geladen = wait_until(lambda: ((tiles().get(t["id"]) or {}).get("current_url") or "").split("/")[2:3]
                             == [host], 40)
        check("%s: Seite geladen (%s)" % (a["titel"], host), geladen, tiles().get(t["id"]))
        check("%s: Kachel gemalt" % a["titel"], wait_painted(timeout=20))
        # Zeit zum Aufbauen fürs Bild: CryptPads Office-Editoren laden lange (nach 6 s noch "Loading")
        time.sleep(15 if a["name"] in ("dokument", "tabelle", "praesentation") else 6 if "cryptpad" in host else 3)
        screenshot("g2-" + a["name"])
        ctl("close", t["id"])
        wait_until(lambda: t["id"] not in tiles(), 10)


def hinweis_in_der_suche():
    """Seit 9.12. (PLAN.md 3m): Der Hinweis einer App (was nach dem Schließen bleibt) steht in der Suche als eigene
    Zeile unter der App. Bis 8.12. zeigte die Leiste ihn nach dem Öffnen 10 s lang (state.meldung); das verwirrte.
    Geprüft über die API der Such-Seite (mit ihrem Token); dass die Seite ihn zeigt, nur im Bild."""
    print("G2 – Hinweis der App: in der Suche unter der App")
    tok = suche_token()
    for a in apps.APPS:
        if "url" not in a:
            continue
        st, _k, body = http("GET", "/api/suche?q=" + urllib.parse.quote(a["titel"]),
                            headers={"X-OneHumanity-Token": tok})
        v = [x for x in (json.loads(body).get("vorschlaege", []) if st == 200 else [])
             if x.get("art") == "app" and x.get("args") == {"name": a["name"]}]
        if a.get("hinweis"):
            check("%s: Hinweis im Treffer der Suche" % a["titel"], len(v) == 1 and v[0].get("hinweis") == a["hinweis"],
                  (st, v))
        else:
            check("%s: Treffer ohne Hinweis" % a["titel"], len(v) == 1 and "hinweis" not in v[0], (st, v))
    check("Kein state.meldung mehr", "meldung" not in state(), sorted(state()))
    ctl("befehl", "suche.oeffnen")
    bereit = wait_until(lambda: state().get("suche_offen") and (suche_window() or {}).get("focused"), 5)
    check("Suche offen und mit Tastatur", bereit)
    if bereit:
        key("dokument")
        time.sleep(1.2)                                   # Vorschläge geladen und gezeichnet
        screenshot("g2-hinweis-suche")
    ctl("befehl", "suche.schliessen")
    wait_until(lambda: not state().get("suche_offen"), 5)


def eigene_apps():
    print("G2 – Notizen und Rechner")
    vorher = set(tiles())
    ctl("befehl", "app.oeffnen", "notizen")
    t = neue_kachel(vorher)
    check("Notizen: System-Kachel", t is not None and t["art"] == "notizen", t)
    if t:
        check("Notizen: hat den Tastaturfokus",
              wait_until(lambda: (fenster_system(t) or {}).get("focused"), 10))
        time.sleep(1.5)                                # Seite geladen, Liste geholt
        marke = "G2-Test %d" % int(time.time())
        key("-M", "ctrl", "n", "-m", "ctrl")
        time.sleep(0.5)
        key(marke)

        def datei():
            for p in glob.glob(os.path.join(NOTIZEN, "*")):
                try:
                    with open(p, encoding="utf-8") as f:
                        if marke in f.read():
                            return p
                except OSError:
                    pass
            return None
        p = wait_until(datei, 8)
        check("Notizen: Getipptes landet als Datei in ~/Dateien/Notizen (Autospeichern)", p is not None,
              sorted(os.listdir(NOTIZEN)) if os.path.isdir(NOTIZEN) else "kein Ordner")
        if p:
            st = os.stat(p)
            check("Notizen: Datei gehört one, nur für one lesbar (0600)",
                  st.st_uid == int(sh(["id", "-u", "one"])[1]) and st.st_mode & 0o777 == 0o600, oct(st.st_mode))
        screenshot("g2-notizen")
        ctl("close", t["id"])
        wait_until(lambda: t["id"] not in tiles(), 10)
        if p:
            os.remove(p)                               # Testnotiz wieder weg
    vorher = set(tiles())
    ctl("befehl", "app.oeffnen", "rechner")
    t = neue_kachel(vorher)
    check("Rechner: System-Kachel", t is not None and t["art"] == "rechner", t)
    check("Rechner: gemalt", wait_painted(timeout=10))
    if t:
        time.sleep(1)
        key("1", "2", "*", "3", "-k", "Return")
        time.sleep(0.8)
        screenshot("g2-rechner")
        ctl("close", t["id"])


def main():
    restart_service()
    ctl("befehl", "leiste.zuruecksetzen")
    ctl("befehl", "layout.setzen", "full")
    schliessen_alle()
    try:
        web_apps()
        hinweis_in_der_suche()
        eigene_apps()
    finally:
        schliessen_alle()
    info("Screenshots: artifacts/g2-*.png (Rechner: 12*3 eingetippt, Ergebnis nur im Bild)")
    finish()


if __name__ == "__main__":
    main()
