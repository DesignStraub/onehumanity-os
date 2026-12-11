#!/usr/bin/env python3
"""F4 – Zentrale Suche als eigene System-Webview. Als root in der VM (Profil dev).

Was die Suche öffnet, ersetzt die aktive Kachel (über der sie lag): Es kommt in ihr Feld, sie wird geschlossen.
Shift+Enter: als neues Fenster in die Ansicht (freies Feld, sonst ein Feld mehr), die aktive Kachel bleibt."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (PORT, TEST, check, ctl, finish, http, info, restart_service, screenshot,  # noqa: E402
                 start_probe_server, state, suche_pid, suche_token, suche_window, swaymsg, tasten, tiles,
                 wait_tile_rect, wait_until, window_of_tile)


def key(*args):
    tasten(*args)


def offen():
    return state().get("suche_offen")


def super_tippen():
    key("-P", "Super_L", "-p", "Super_L")


def suche_bereit(timeout=5):
    """Offen und mit dem Tastaturfokus von Sway: erst dann tippen. Sonst landen die ersten Zeichen in der Kachel
    darunter, und aus einer Adresse wird z. B. „8099/D.html“ (dann steht „Im Web suchen“ vorne)."""
    return wait_until(lambda: offen() and (suche_window() or {}).get("focused"), timeout)


def tippen(text):
    key(text)
    time.sleep(0.8)  # Vorschläge laden


def main():
    print("F4 – Zentrale Suche")
    restart_service()
    start_probe_server()
    check("Such-Prozess läuft (eigene Webview)", wait_until(lambda: suche_pid(), 15))
    w = wait_until(lambda: suche_window(), 15)
    check("Such-Fenster liegt versteckt bereit", w and w["scratch"], w)
    check("Suche ist kein Teil der Kacheln", not [t for t in tiles().values() if "/suche" in t["url"]])

    rc, a = ctl("open", TEST + "/A.html")
    rc, b = ctl("open", TEST + "/B.html")
    wait_until(lambda: window_of_tile(b["id"]) and not window_of_tile(b["id"])["scratch"], 15)
    time.sleep(1)

    # --- Öffnen mit der Super-Taste über der aktiven Kachel ------------------
    check("zuletzt geöffnete Kachel hat den Fokus", wait_until(lambda: state()["focused_tile"] == b["id"], 5),
          state()["focused_tile"])
    super_tippen()
    check("Super antippen öffnet die Suche", wait_until(offen, 5))
    w = suche_window()
    tb = window_of_tile(b["id"])
    check("Suche liegt über der aktiven Kachel", w and tb and not w["scratch"] and w["rect"] == tb["rect"], (w, tb))
    check("Suche hat den Tastaturfokus", w and w["focused"], w)
    time.sleep(1)
    tippen("wiki")
    screenshot("f4-1-suche-offen")
    key("-k", "Escape")
    check("Escape schließt die Suche", wait_until(lambda: not offen(), 5))
    check("Fokus zurück auf der Kachel", wait_until(lambda: (window_of_tile(b["id"]) or {}).get("focused"), 5))

    # --- Adresse eintippen -> neue Kachel ersetzt die aktive -----------------
    n = len(tiles())
    feld_b = (window_of_tile(b["id"]) or {}).get("rect")       # B ist aktiv: [A B] in Hälften
    key("-M", "logo", "-k", "space", "-m", "logo")
    check("Super+Leertaste öffnet die Suche mit Tastaturfokus", suche_bereit())
    time.sleep(0.5)
    tippen(TEST + "/D.html")
    key("-k", "Return")
    d = wait_until(lambda: [t for t in tiles().values() if t["url"].endswith("/D.html")], 10)
    check("Adresse + Enter öffnet eine Kachel", d, tiles())
    if d:
        wait_until(lambda: (window_of_tile(d[0]["id"]) or {}).get("scratch") is False, 10)
        wd = window_of_tile(d[0]["id"]) or {}
        check("  im Feld der aktiven Kachel B (dort, wo die Suche lag)", feld_b and wd.get("rect") == feld_b,
              (wd.get("rect"), feld_b))
        check("  sie ersetzt B: B ist geschlossen, sonst keine", wait_until(lambda: b["id"] not in tiles(), 5)
              and len(tiles()) == n, tiles())
    check("danach ist die Suche zu", wait_until(lambda: not offen(), 5))

    # --- Shift+Enter: als neues Fenster in die Ansicht, die aktive Kachel bleibt --------
    # [A D] in Hälften, kein Feld frei: Die Ansicht wächst auf Spalten (6.12.). Die neue Kachel kommt seit 11.12. in die
    # Mitte, A und D bleiben am Rand (PLAN.md 3u, layout.umziehen); vorher kam sie ins dritte Feld.
    vorher = set(tiles())
    key("-M", "logo", "-k", "space", "-m", "logo")
    check("Suche wieder offen", suche_bereit())
    time.sleep(0.5)
    tippen(TEST + "/C.html?frei=1")
    key("-M", "shift", "-k", "Return", "-m", "shift")
    f = wait_until(lambda: [t for t in tiles().values() if t["url"].endswith("/C.html?frei=1")], 10)
    check("Adresse + Shift+Enter öffnet eine Kachel, keine geschlossen",
          f and len(tiles()) == len(vorher) + 1 and vorher <= set(tiles()), tiles())
    if f:
        o = state()["outputs"][0]
        seiten = [x["kacheln"] for x in o["seiten"]]
        check("  in derselben Ansicht: Hälften werden Spalten, die neue in der Mitte",
              o["layout"] == "columns" and len(seiten) == 1 and len(seiten[0]) == 3 and seiten[0][1] == f[0]["id"],
              (o["layout"], seiten))
    check("danach ist die Suche zu", wait_until(lambda: not offen(), 5))

    # --- Favorit finden und öffnen -------------------------------------------
    ctl("befehl", "kachel.zeigen", a["id"])
    ctl("befehl", "favorit.hinzufuegen")
    favs = state().get("favoriten", {}).get("liste", [])
    check("Favorit angelegt", favs and favs[-1]["url"].endswith("/A.html"), favs)
    ctl("close", a["id"])
    wait_until(lambda: a["id"] not in tiles(), 5)
    super_tippen()
    suche_bereit()
    time.sleep(0.5)
    tippen("A.html")
    key("-k", "Return")
    fa = wait_until(lambda: [t for t in tiles().values() if t["url"].endswith("/A.html")], 10)
    check("Favorit über die Suche gefunden und geöffnet", fa, tiles())
    if fa:  # erst weiter, wenn die neue Kachel sichtbar ist (ihr Erscheinen holt den Fokus)
        wait_until(lambda: (window_of_tile(fa[0]["id"]) or {}).get("scratch") is False, 10)
        time.sleep(0.5)

    # --- Befehl über die Suche -----------------------------------------------
    super_tippen()
    suche_bereit()
    time.sleep(0.5)
    tippen("viertel")
    key("-k", "Return")
    lay = wait_until(lambda: [o["layout"] for o in state()["outputs"] if o["name"] == "HEADLESS-1"][0] == "quarters", 5)
    check("Befehl über die Suche: Layout Viertel", lay)

    # --- Fokusverlust schließt -----------------------------------------------
    super_tippen()
    wait_until(offen, 5)
    ziel = next(iter(tiles()))
    swaymsg("[con_id=%d] focus" % window_of_tile(ziel)["id"])  # wie ein Klick auf eine andere Kachel
    check("Fokusverlust schließt die Suche", wait_until(lambda: not offen(), 5))

    # --- Taste gehalten wie auf einer echten Tastatur ------------------------
    # Ein wtype-Aufruf, also eine Belegung wie bei echter Hardware, und die Taste 150 ms gehalten. Die Suche schließt
    # beim Drücken. Gibt sie den Fokus vor dem Loslassen ab, geht das Loslassen an die Kachel, und cog wiederholt die
    # Taste in der versteckten Suche ohne Ende. Bis 6.12. schloss nach Escape die nächste Suche sofort wieder, nach
    # Enter lief dort der erste Vorschlag von selbst. Mit wtype -k (Loslassen nach 2 ms) war das ein Wettlauf und
    # Ursache der zeitweisen Fehler bei „Adresse + Enter“: Die nächste Belegung machte aus der Taste „ “ und „h“.
    key("-P", "Super_L", "-p", "Super_L", "-s", "1000", "-P", "Escape", "-s", "150", "-p", "Escape", "-s", "1500",
        "-P", "Super_L", "-p", "Super_L", "-s", "1000")
    check("Escape gehalten: danach öffnet Super die Suche wieder, und sie bleibt offen", offen())
    key("-k", "Escape")
    check("  Escape schließt sie wieder", wait_until(lambda: not offen(), 5))
    n = len(tiles())
    key("-P", "Super_L", "-p", "Super_L", "-s", "1000", TEST + "/C.html", "-s", "1000",
        "-P", "Return", "-s", "150", "-p", "Return", "-s", "2000", "-P", "Super_L", "-p", "Super_L", "-s", "1000")
    c = [t for t in tiles().values() if t["url"].endswith("/C.html")]
    check("Enter gehalten: genau eine neue Kachel, sie ersetzt die aktive", len(c) == 1 and len(tiles()) == n,
          tiles())
    check("  danach öffnet Super die Suche wieder, und sie führt nichts von selbst aus", offen())
    key("-k", "Escape")
    wait_until(lambda: not offen(), 5)

    # --- Rechte des Such-Tokens ----------------------------------------------
    tok = suche_token()
    check("Such-Token unterscheidet sich vom Shell-Token", tok and len(tok) >= 22)
    hdr = {"X-OneHumanity-Token": tok, "Content-Type": "application/json", "Host": "127.0.0.1:%d" % PORT}
    st, _, body = http("GET", "/api/suche?q=" + "javascript:alert(1)", hdr)
    arten = [v["art"] for v in json.loads(body)["vorschlaege"]] if st == 200 else []
    check("Ungültiges Schema wird nicht als Adresse angeboten", st == 200 and "adresse" not in arten, arten)
    st, _, body = http("POST", "/api/befehle/kachel.oeffnen", hdr, b'{"url": "file:///etc/passwd"}')
    check("Ungültiges Schema über die Suche abgelehnt", st == 400 and b"bad_url" in body, body)
    for method, path, data in (("GET", "/api/state", None), ("POST", "/api/tiles", b'{"url": "https://example.org/"}'),
                               ("POST", "/api/befehle/leiste.fokus", b"{}")):
        st, _, body = http(method, path, hdr, data)
        check("Such-Token darf nicht: %s %s" % (method, path), st == 403, body)
    st, _, body = http("GET", "/api/suche?q=x", dict(hdr, **{"X-OneHumanity-Token": "falsch"}))
    check("falsches Token abgelehnt", st == 401)

    for tid in list(tiles()):
        ctl("close", tid)
    ctl("layout", "halves")
    n = len(state().get("favoriten", {}).get("liste", []))
    if n:
        ctl("befehl", "favorit.entfernen", str(n))  # den Test-Favoriten wieder entfernen
    finish()


if __name__ == "__main__":
    main()
