#!/usr/bin/env python3
"""F3: Popups und Dateiauswahl mit cog. Als root in der VM (Profil dev).

Geprüftes Verhalten von cog 0.18.5 (docs/webview.md, Abschnitt Popups):
- window.open und target=_blank öffnen kein neues Fenster, sondern laden im selben Fenster.
- Alt+← / Alt+→ (in cog eingebaut) gehen zurück / vor.
- Dateiauswahl: Seit K4 (11.12., PLAN.md 3w) öffnet ein Klick in ein Dateifeld die Auswahl aus Dateien über der
  Kachel; Esc bricht ab, das Feld meldet "cancel", danach ist kein Fenster mehr offen als vorher. Bis K4 brach
  cog jede Auswahl sofort ab. Wählen, Filter, Mehrfachauswahl und Downloads prüft test_dateiwahl.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, reports, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, swaymsg, tasten, tiles, wait_painted, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.5)


def taste(*args):
    tasten(*args)


def fenster():
    out = []

    def walk(n):
        if n.get("pid"):
            out.append(n["id"])
        for k in n.get("nodes", []) + n.get("floating_nodes", []):
            walk(k)
    walk(swaymsg("-t", "get_tree"))
    return sorted(out)


def kachel():
    t = [t for t in tiles().values() if t["visible"]]
    return t[0] if len(t) == 1 else None


def neue(vorher, schluessel):
    return [x[schluessel] for x in reports()[vorher:] if schluessel in x]


def stand():
    """dateiwahl.stand wie in test_dateiwahl: {"offen", "gezeigt", …} oder {}."""
    rc, r = ctl("befehl", "dateiwahl.stand")
    r = r.get("ergebnis") if rc == 0 and isinstance(r, dict) else None
    return r if isinstance(r, dict) else {}


def warnfarbe_im_dock():
    """Das Dock zeigt die Adresse der aktiven Kachel; http erscheint in Warnfarbe (#b25000). Wo sie steht, hat sich
    geändert (6.12. links im Suchfeld, seit 7.12. ein eigenes Element in der Mitte): ganze Breite der Leiste."""
    w, h, raw = _pixels()
    n = 0
    for y in range(h - 44, h - 12):
        for x in range(w):
            i = (y * w + x) * 3
            r, g, b = raw[i], raw[i + 1], raw[i + 2]
            n += r > 150 and 60 < g < 130 and b < 70
    return n > 20


def main():
    print("F3 – Popups und Dateiauswahl")
    start_probe_server()
    restart_service()
    # Die Adresse unten in der Leiste ist seit 11.12. standardmäßig aus (PLAN.md 3u: Die Kopfleiste am Fenster zeigt die
    # Domain); hier geprüft wird weiter, dass sie nach window.open der neuen Seite folgt. Darum für den Test an.
    ctl("befehl", "leiste.setzen", "elemente=adresse:mitte")
    try:
        pruefen()
    finally:
        ctl("befehl", "leiste.zuruecksetzen")
    finish()


def pruefen():
    ctl("befehl", "layout.setzen", "full")
    ctl("open", TEST + "/popup.html")
    check("Popup-Testseite offen", wait_until(kachel, 10), tiles())
    wait_painted()
    time.sleep(1.5)
    r = kachel()["rect"]
    mitte = r["x"] + r["w"] // 2
    f0 = fenster()

    # window.open (oberes Drittel)
    v = len(reports())
    klick(mitte, r["y"] + r["h"] // 6)
    # Die Meldung "popup" kann durch die sofortige Navigation verloren gehen; click kommt vorher an.
    check("Klick auf den window.open-Knopf kommt an", wait_until(lambda: "o" in neue(v, "click"), 5), reports()[v:])
    check("window.open lädt im selben Fenster",
          wait_until(lambda: kachel() and "/D.html?popup=1" in kachel()["current_url"], 5), kachel())
    time.sleep(1)
    check("kein neues Fenster in Sway", fenster() == f0, (f0, fenster()))
    check("weiterhin genau eine Kachel", len(tiles()) == 1, tiles())
    check("Dock zeigt die Adresse (http in Warnfarbe)", wait_until(warnfarbe_im_dock, 5))
    screenshot("f3-1-window-open")

    # Alt+← zurück
    taste("-M", "alt", "-k", "Left", "-m", "alt")
    check("Alt+← zurück zur Ausgangsseite",
          wait_until(lambda: kachel()["current_url"].endswith("/popup.html"), 5), kachel())
    time.sleep(1.5)

    # target=_blank (unteres Drittel)
    klick(mitte, r["y"] + r["h"] * 5 // 6)
    check("target=_blank lädt im selben Fenster",
          wait_until(lambda: "/C.html?blank=1" in kachel()["current_url"], 5), kachel())
    check("kein neues Fenster nach target=_blank", fenster() == f0, (f0, fenster()))

    # Dateiauswahl
    ctl("befehl", "kachel.schliessen")
    wait_until(lambda: not tiles(), 5)
    ctl("open", TEST + "/datei.html")
    wait_until(kachel, 10)
    wait_painted()
    time.sleep(1.5)
    f1 = fenster()
    r = kachel()["rect"]
    v = len(reports())
    klick(r["x"] + r["w"] // 2, r["y"] + r["h"] // 2)
    gezeigt = wait_until(lambda: stand().get("gezeigt"), 10)
    check("Dateiauswahl: Klick kommt an, die Auswahl aus Dateien liegt über der Kachel (K4)",
          gezeigt and "klick" in neue(v, "datei"), (stand(), reports()[v:]))
    time.sleep(1.5)                     # die Auswahl hat ihre Liste (test_dateiwahl: Fenster oft vor der Liste da)
    screenshot("f3-2-datei")
    taste("-k", "Escape")
    check("Esc bricht ab: Das Feld meldet „cancel“, die Auswahl ist zu",
          wait_until(lambda: "abbruch" in neue(v, "datei"), 10) and wait_until(lambda: not stand().get("offen"), 5),
          (stand(), reports()[v:]))
    check("danach kein Fenster mehr als vorher", wait_until(lambda: fenster() == f1, 5), (f1, fenster()))
    restart_service()


if __name__ == "__main__":
    main()
