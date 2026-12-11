#!/usr/bin/env python3
"""Farben in der Leiste (10.12., PLAN.md 3p; deine Rückmeldung: keine Logos, die Farben). Jedes Fenster hat eine Farbe
(state tiles[].farbe, apps.farbe_des_fensters): mitgelieferte Apps ihre eigene (Notizen gelb), Webseiten je Website
eine aus zwölf festen (apps.PALETTE), Desktop-Programme und installierte Apps je Kennung. Dieselbe Farbe trägt sein
Feld in den Desktops im Kleinen, das Farbfeld des aktiven Fensters (seit 11.12., PLAN.md 3u, standardmäßig aus; der
Test schaltet es ein), sein Feld im Symbol der Aufteilungen (Menü) und ein Favorit, der es öffnet. Auf der hellen Leiste gilt die Variante „hell“ (genug Abstand zum hellen Grund).
Ersetzt die Prüfung vom 7.12. (Fensterliste, Knopf der Aufteilung, Punkte unter den Desktops).

Als root in der VM (Profil dev), 1280 x 800, Form der Leiste: schwebend, Testserver auf 8099. Die Lage liest der Test
aus dem Bild (lib: felder_im_bild, aktives_fenster)."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, "/usr/local/lib/onehumanity-os/aktuell")
from lib import (DOCK_Y, TEST, aktives_fenster, bilder_links, check, ctl, felder_im_bild,  # noqa: E402
                 finish, info, laeufe, menue_eintrag_x, restart_service, rgb, screenshot, sh, start_probe_server,
                 state, tiles, wait_painted, wait_until, wayland_display, zeile)
from onehumanity_os import apps  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
FAV_Y = DOCK_Y - 8              # obere Zeile der Favoriten (20 px hoch, mittig), über ihrer Nummer
DANEBEN = (8, DOCK_Y)           # Klick hierhin (Fläche der Leiste, neben dem Dock) schließt das Menü
WEG = (640, 200)                # Zeiger über den Kacheln: nichts in der Leiste hat Hover


def zeiger(art, x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), art, str(x), str(y), str(W), str(H)], check_rc=True)


def ausgabe():
    return (state().get("outputs") or [{}])[0]


def favoriten():
    return (state().get("favoriten") or {}).get("liste") or []


def rechts_in_zeile(y, farbe, laenge, ab=0):
    """Rechtester Lauf dieser Farbe und Länge in Zeile y, rechts von ab (Favoriten stehen rechts der Bilder)."""
    rs = [r for r in laeufe(zeile(y), farbe) if laenge[0] <= r[1] - r[0] + 1 <= laenge[1] and r[0] > ab]
    return rs[-1] if rs else None


def main():
    print("Farben in der Leiste (10.12.): Felder der Desktops, aktives Fenster, Menü, Favorit, helle Leiste")
    start_probe_server()
    restart_service()
    ctl("befehl", "leiste.zuruecksetzen")
    ctl("befehl", "leiste.setzen", "elemente=adresse:mitte")       # das aktive Fenster, seit 3u standardmäßig aus
    n_fav = len(favoriten())
    try:
        ablauf(n_fav)
    finally:
        ctl("befehl", "leiste.zuruecksetzen")
        for _ in range(len(favoriten()) - n_fav):
            ctl("befehl", "favorit.entfernen", "nummer=%d" % (n_fav + 1))
        zeiger("bewegen", *WEG)
    finish()


def ablauf(n_fav):
    ctl("layout", "halves")
    rc, r = ctl("befehl", "app.oeffnen", "notizen")
    notizen = r.get("ergebnis", r).get("id") if rc == 0 and isinstance(r, dict) else None
    url = TEST + "/A.html"
    rc2, r2 = ctl("open", url)
    seite = r2.get("id") if rc2 == 0 else None
    check("Notizen und eine Webseite offen", bool(notizen and seite), (r, r2))
    if not (notizen and seite):
        return
    check("Hälften: Notizen links, Webseite rechts", wait_until(
        lambda: (tiles().get(notizen) or {}).get("slot") == 0 and (tiles().get(seite) or {}).get("slot") == 1, 10),
        ausgabe().get("tiles"))
    wait_painted()
    zeiger("bewegen", *WEG)
    time.sleep(1.5)

    # --- Zustand -------------------------------------------------------------------------------------------------
    fn, fs = tiles()[notizen].get("farbe") or {}, tiles()[seite].get("farbe") or {}
    check("Zustand: Notizen in der Farbe ihrer App", fn.get("farbe") == "#ffb800", fn)
    check("Zustand: Webseite in einer Farbe der Palette, je Website fest (farbe_des_fensters)",
          fs.get("farbe") in apps.PALETTE and fs == apps.farbe_des_fensters("web", url), fs)
    info("auf der Leiste: Notizen dunkel %s hell %s, Webseite dunkel %s hell %s"
         % (fn.get("dunkel"), fn.get("hell"), fs.get("dunkel"), fs.get("hell")))
    dunkel = {"notizen": rgb(fn["dunkel"]), "seite": rgb(fs["dunkel"])}

    # --- Dunkle Leiste (Standard): Felder und aktives Fenster ---------------------------------------------------
    pos = wait_until(lambda: (lambda p: p if len(p) == 2 else None)(felder_im_bild(dunkel)), 10) or felder_im_bild(dunkel)
    check("Desktops im Kleinen: Notizen gelb links, die Webseite in ihrer Farbe rechts",
          len(pos) == 2 and pos["notizen"][0] < pos["seite"][0], pos)
    chip = aktives_fenster(dunkel["seite"])
    check("Aktives Fenster (die Webseite, zuletzt geöffnet): Farbfeld in ihrer Farbe", chip is not None, chip)
    screenshot("leiste-farben-1-dunkel")

    # --- Menü der Aufteilungen (Rechtsklick auf die Bilder): die Hälften mit beiden Farben -------------------------
    links = bilder_links(dunkel)
    i = [l for l in state()["layouts"]].index("halves")
    if links is not None and pos.get("notizen"):
        zeiger("rechtsklick", *pos["notizen"])
        time.sleep(0.8)
        x = menue_eintrag_x(links, i)
        px = zeile(DOCK_Y)[x - 21:x + 21]
        gelb, eigen = laeufe(px, dunkel["notizen"], 30), laeufe(px, dunkel["seite"], 30)
        check("Menü: das Symbol der Hälften zeigt links Notizen (gelb), rechts die Webseite in ihrer Farbe",
              bool(gelb and eigen) and gelb[0][0] < eigen[0][0], (gelb, eigen))
        screenshot("leiste-farben-2-menue")
        zeiger("klick", *DANEBEN)
        time.sleep(0.6)
    else:
        check("Bilder gefunden (für das Menü)", False, (links, pos))

    # --- Favorit der Webseite: Farbfeld mit Nummer in ihrer Farbe -------------------------------------------------
    ctl("befehl", "kachel.zeigen", "id=" + seite)
    rc, r = ctl("befehl", "favorit.hinzufuegen")
    fav = wait_until(lambda: favoriten()[n_fav] if len(favoriten()) > n_fav else None, 5)
    check("Favorit der Webseite gemerkt, mit ihrer Farbe", rc == 0 and fav and fav.get("farbe") == fs, (r, fav))
    zeiger("bewegen", *WEG)
    time.sleep(1.0)
    rechts_von = max(p[0] for p in pos.values()) if pos else 0
    lauf = wait_until(lambda: rechts_in_zeile(FAV_Y, dunkel["seite"], (14, 20), rechts_von + 60), 5)
    check("Favoriten: ein Farbfeld (20 px) in der Farbe der Webseite", lauf is not None, lauf)
    screenshot("leiste-farben-3-favorit")

    # --- Helle Leiste: überall die Variante „hell“ ---------------------------------------------------------------
    rc, r = ctl("befehl", "leiste.setzen", "farbe=#ffffff")
    check("Leiste weiß", rc == 0 and wait_until(lambda: (state().get("leiste") or {}).get("farbe") == "#ffffff", 5), r)
    zeiger("bewegen", *WEG)
    time.sleep(1.5)
    hell = {"notizen": rgb(fn["hell"]), "seite": rgb(fs["hell"])}
    pos_h = wait_until(lambda: (lambda p: p if len(p) == 2 else None)(felder_im_bild(hell)), 10) or felder_im_bild(hell)
    check("Helle Leiste: beide Felder in der Variante „hell“", len(pos_h) == 2, pos_h)
    check("  aktives Fenster ebenso", aktives_fenster(hell["seite"]) is not None, aktives_fenster(hell["seite"]))
    gelb_dunkel = felder_im_bild({"notizen": dunkel["notizen"]})
    check("  das Gelb der dunklen Leiste nirgends in den Bildern", not gelb_dunkel or fn["hell"] == fn["dunkel"],
          gelb_dunkel)
    screenshot("leiste-farben-4-hell")
    info("Screenshots: artifacts/leiste-farben-*.png")


if __name__ == "__main__":
    main()
