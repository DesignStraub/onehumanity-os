#!/usr/bin/env python3
"""G2: Mitgelieferte Apps in der VM. Als root (Profil dev).

Geprüft: Jede Web-App des Katalogs lädt in einer eigenen Kachel (cog meldet die Navigation → current_url) und
ist gemalt (Screenshot je App). Apps mit Hinweis setzen ihn im Zustand (state.meldung); die Leiste zeigt ihn
seit 8.12. nicht mehr (sie bleibt gleich breit). Notizen speichert Getipptes als Datei in ~/Dateien/Notizen.
Rechner öffnet als System-Kachel. Braucht Internet über das NAT der VM.

Nicht geprüft: Bedienung in den Web-Apps selbst (Inhalt fremder Seiten), Speichern bei den Diensten.
"""
import glob
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (_pixels, check, ctl, finish, info, restart_service, screenshot, sh, state, tiles,  # noqa: E402
                 wait_painted, wait_until, wayland_display, windows)

sys.path.insert(0, "/usr/local/lib/onehumanity-os/aktuell")
from onehumanity_os import apps  # noqa: E402

W, H = 1280, 800
DOCK_Y = H - 52 + 4 + 19          # Mitte der schwebenden Leiste
NOTIZEN = "/home/one/Dateien/Notizen"


def key(*args):
    # Wie in test_e4: vorweg eine harmlose Taste, die erste Taste einer neuen virtuellen Tastatur ging verloren
    sh(["wtype", "-P", "Shift_L", "-p", "Shift_L", "-s", "150"] + list(args), user="one",
       env={"WAYLAND_DISPLAY": wayland_display()}, check_rc=True)


def linker_rand():
    """Linker Rand der Leiste (schwebend, mittig) in Höhe DOCK_Y – breiter = weiter links. Erste Stelle, die sich vom
    Grund abhebt, wie in test_leiste_geraete. Bis 7.12. suchte der Test das erste weiße Pixel, und das war das Feld der
    aktiven Aufteilung; seit den Farben der Apps hat es die Farbe der App (hier lila, Whiteboard)."""
    bg = tuple(int(state()["darstellung"]["bg"][i:i + 2], 16) for i in (1, 3, 5))
    w, h, raw = _pixels()
    xs = []
    for x in range(0, w):
        i = (DOCK_Y * w + x) * 3
        if max(abs(a - b) for a, b in zip(raw[i:i + 3], bg)) > 5:
            xs.append(x)
    return min(xs) if xs and max(xs) - min(xs) > 400 else None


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
        nr = state()["meldung"]["nr"]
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
        m = state()["meldung"]
        if a.get("hinweis"):
            check("%s: Hinweis in state.meldung" % a["titel"],
                  m["nr"] == nr + 1 and m["text"] == a["titel"] + ": " + a["hinweis"], m)
        else:
            check("%s: kein Hinweis" % a["titel"], m["nr"] == nr, m)
        # Zeit zum Aufbauen fürs Bild: CryptPads Office-Editoren laden lange (nach 6 s noch "Loading")
        time.sleep(15 if a["name"] in ("dokument", "tabelle", "praesentation") else 6 if "cryptpad" in host else 3)
        screenshot("g2-" + a["name"])
        ctl("close", t["id"])
        wait_until(lambda: t["id"] not in tiles(), 10)


def hinweis_in_der_leiste():
    """Seit 8.12. abends (Rückmeldung: die Texte unten verwirrten) zeigt die Leiste Hinweise der Apps nicht mehr; der
    Daemon setzt state.meldung weiter. Bis dahin wurde die schwebende Leiste mit dem Hinweis 10 s lang breiter."""
    print("G2 – Hinweis der App: im Zustand, nicht in der Leiste")
    vorher = set(tiles())
    ctl("befehl", "app.oeffnen", "whiteboard")
    t = neue_kachel(vorher)
    m = wait_until(lambda: (state().get("meldung") or {}).get("text"), 5)
    check("Hinweis der App steht im Zustand (state.meldung)", bool(m), state().get("meldung"))
    time.sleep(1.5)                                    # Zustand angekommen, Bewegung (240 ms) fertig
    mit = linker_rand()
    screenshot("g2-hinweis-leiste")
    time.sleep(11)                                     # früher 10 s sichtbar
    ohne = linker_rand()
    check("Die Leiste zeigt ihn nicht: gleich breit, gleich nach dem Öffnen und 11 s später",
          mit is not None and ohne is not None and abs(ohne - mit) <= 2, (mit, ohne))
    if t:
        ctl("close", t["id"])
        wait_until(lambda: t["id"] not in tiles(), 10)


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
        hinweis_in_der_leiste()
        eigene_apps()
    finally:
        schliessen_alle()
    info("Screenshots: artifacts/g2-*.png (Rechner: 12*3 eingetippt, Ergebnis nur im Bild)")
    finish()


if __name__ == "__main__":
    main()
