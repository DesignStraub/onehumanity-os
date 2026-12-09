#!/usr/bin/env python3
"""Verlauf je Kachel (PLAN.md 3n, cog ab +onehumanity16): Zurück und Vor wie in einem Browser-Tab, über den Anfang
der Seite hinaus. Als root in der VM (Profil dev), Testserver auf 8099, 1280 x 800, Aufteilung Hälften.

Geprüft, mit echten Tasten (wtype) und einem virtuellen Zeiger (wlr-virtual-pointer):
- Die Suche ersetzt die aktive Kachel A durch B (wie seit 6.12.), A ist zu; B kann zurück (state: zurueck).
- Alt+← in B, am Anfang ihrer Seite: cog meldet „Anfang des Verlaufs“, A kommt im selben Feld wieder, B ist zu.
  Alt+→: wieder B.
- Erst die Seite: Nach einem Klick auf einen Link (link.html → C) geht Alt+← in derselben Kachel zurück, erst das
  nächste Alt+← ins Feld.
- Maustasten Zurück und Vor (BTN_SIDE, BTN_EXTRA) wie Alt+Pfeil.
- kachel.zurueck / kachel.vor über onectl (dieselben Befehle wie „←“ in der Leiste und Wischen): erst an cog („seite“).
- Eine Kachel ohne Verlauf bleibt bei Zurück, wie sie ist; die Kachel im anderen Feld bleibt die ganze Zeit dieselbe.
- Drei Finger: Sway hat die Gesten geladen (echtes Wischen geht ohne Touchpad nicht).
Store im selben Feld und „←“ in der Leiste: test_a5.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, TEST, check, cog_nr, ctl, finish, info, log_von, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, suche_window, swaymsg, tasten, tiles, wait_painted, wait_until,
                 wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800


def offen():
    return state().get("suche_offen")


def aus_der_suche(url):
    """Super+Leertaste, Adresse, Enter: Die Suche liegt über der aktiven Kachel, das Neue ersetzt sie."""
    tasten("-M", "logo", "-k", "space", "-m", "logo")
    if not wait_until(lambda: offen() and (suche_window() or {}).get("focused"), 5):
        return False
    time.sleep(0.5)
    tasten(url)
    time.sleep(0.8)                                   # Vorschläge laden
    tasten("-k", "Return")
    return True


def kachel_mit(url_ende, ausser=()):
    """Die offene Kachel, deren Adresse (zuletzt gemeldet) so endet, ohne die in ausser."""
    for i, t in tiles().items():
        if i not in ausser and (t.get("current_url") or t.get("url") or "").endswith(url_ende):
            return dict(t, id=i)
    return None


def feld(tid):
    t = tiles().get(tid)
    return t and (t["rect"]["x"], t["rect"]["y"], t["rect"]["w"], t["rect"]["h"])


def gemeldet(tid, text, timeout=10):
    """Steht die Zeile von cog (Patch 0016) im Log der Kachel?"""
    return wait_until(lambda: text in log_von("tile-" + tid), timeout)


def alt(pfeil):
    tasten("-M", "alt", "-k", pfeil, "-m", "alt")


def maus(art, tid):
    r = tiles()[tid]["rect"]
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), art, str(r["x"] + r["w"] // 2), str(r["y"] + r["h"] // 2), str(W), str(H)],
       check_rc=True)


def wechsel(vorher_id, url_ende, schritt, f):
    """Nach Zurück oder Vor im Feld: die neue Kachel mit dieser Adresse im Feld f der alten (vorher gemerkt: die alte
    ist dann womöglich schon zu), die alte zu."""
    neu = wait_until(lambda: kachel_mit(url_ende, ausser={vorher_id}), 10)
    check("%s: %s kommt im selben Feld" % (schritt, url_ende.lstrip("/")), neu and feld(neu["id"]) == f,
          (neu, f, tiles()))
    check("  die Kachel davor ist zu", wait_until(lambda: vorher_id not in tiles(), 5), tiles())
    if neu:
        wait_painted()
        gemeldet(neu["id"], "Verlauf zurueck=")       # ihr cog hört zu (erste Meldung nach dem Start)
        time.sleep(0.5)
    return neu


def main():
    print("Verlauf je Kachel: Zurück und Vor (PLAN.md 3n)")
    nr = cog_nr()
    check("unser cog ab +onehumanity16 (Patch 0016)", nr >= 16, nr)
    start_probe_server()
    restart_service()
    ctl("befehl", "layout.setzen", "halves")
    ctl("open", TEST + "/A.html")
    ctl("open", TEST + "/D.html")
    a = wait_until(lambda: kachel_mit("/A.html"), 10)
    d = wait_until(lambda: kachel_mit("/D.html"), 10)
    check("A links, D rechts offen", a and d, tiles())
    if not (a and d):
        return finish()
    d_feld = feld(d["id"])
    ctl("befehl", "kachel.zeigen", "id=" + a["id"])
    wait_painted()
    check("cog meldet seinen Verlauf gleich nach dem Start (Patch 0016)",
          gemeldet(a["id"], "Verlauf zurueck=0 vor=0 (Patch 0016)"), log_von("tile-" + a["id"])[-400:])
    a_feld = feld(a["id"])

    # --- Die Suche ersetzt A durch B; Alt+← holt A wieder, Alt+→ wieder B ------------------------------------------
    check("Suche offen über A", aus_der_suche(TEST + "/B.html"))
    b = wait_until(lambda: kachel_mit("/B.html"), 10)
    check("B ersetzt A im selben Feld, A ist zu", b and feld(b["id"]) == a_feld and wait_until(
        lambda: a["id"] not in tiles(), 5), tiles())
    if not b:
        return finish()
    check("  B kann zurück (Feld), nicht vor", (tiles()[b["id"]].get("zurueck"), tiles()[b["id"]].get("vor"))
          == (True, False), tiles()[b["id"]])
    wait_painted()
    gemeldet(b["id"], "Verlauf zurueck=")
    time.sleep(0.5)
    screenshot("verlauf-1-b-kann-zurueck")
    info("B kann zurück: „←“ am aktiven Eintrag der Leiste (Screenshot verlauf-1-b-kann-zurueck.png)")
    alt("Left")
    check("Alt+← am Anfang der Seite: cog meldet „Anfang des Verlaufs“",
          gemeldet(b["id"], "Anfang des Verlaufs (Patch 0016)"), log_von("tile-" + b["id"])[-400:])
    a2 = wechsel(b["id"], "/A.html", "Alt+←", a_feld)
    if not a2:
        return finish()
    check("  A kann jetzt vor, nicht zurück", (tiles()[a2["id"]].get("zurueck"), tiles()[a2["id"]].get("vor"))
          == (False, True), tiles()[a2["id"]])
    screenshot("verlauf-2-a-wieder-da")
    alt("Right")
    b2 = wechsel(a2["id"], "/B.html", "Alt+→", a_feld)
    if not b2:
        return finish()

    # --- Erst die Seite: Link klicken, Alt+← in derselben Kachel, dann ins Feld ---------------------------------------
    check("Suche offen über B", aus_der_suche(TEST + "/link.html"))
    lk = wait_until(lambda: kachel_mit("/link.html"), 10)
    check("link.html ersetzt B", lk and wait_until(lambda: b2["id"] not in tiles(), 5), tiles())
    if not lk:
        return finish()
    wait_painted()
    gemeldet(lk["id"], "Verlauf zurueck=")
    time.sleep(0.5)
    maus("klick", lk["id"])
    check("Klick auf den Link: dieselbe Kachel zeigt C", wait_until(
        lambda: (tiles().get(lk["id"]) or {}).get("current_url", "").endswith("/C.html?von=link"), 10),
        tiles().get(lk["id"]))
    check("  cog meldet: Seite kann zurück", gemeldet(lk["id"], "Verlauf zurueck=1 vor=0 (Patch 0016)"),
          log_von("tile-" + lk["id"])[-400:])
    time.sleep(0.5)
    alt("Left")
    check("Alt+← geht erst in der Seite zurück (dieselbe Kachel, wieder link.html)", wait_until(
        lambda: (tiles().get(lk["id"]) or {}).get("current_url", "").endswith("/link.html"), 10),
        tiles().get(lk["id"]))
    check("  cog meldet: Seite kann vor, nicht mehr zurück", gemeldet(lk["id"], "Verlauf zurueck=0 vor=1 (Patch 0016)"),
          log_von("tile-" + lk["id"])[-400:])
    check("  keine andere Kachel", sorted(tiles()) == sorted([lk["id"], d["id"]]), tiles())
    time.sleep(0.5)
    alt("Left")
    b3 = wechsel(lk["id"], "/B.html", "Alt+← am Anfang der Seite", a_feld)
    if not b3:
        return finish()

    # --- Maustasten Zurück und Vor --------------------------------------------------------------------------------
    maus("zurueck", b3["id"])
    a3 = wechsel(b3["id"], "/A.html", "Maustaste Zurück", a_feld)
    if not a3:
        return finish()
    maus("vor", a3["id"])
    b4 = wechsel(a3["id"], "/B.html", "Maustaste Vor", a_feld)
    if not b4:
        return finish()
    check("  danach wieder vor möglich (link.html steht noch vorn im Verlauf)", tiles()[b4["id"]].get("vor") is True,
          tiles()[b4["id"]])

    # --- onectl: dieselben Befehle wie „←“ in der Leiste und Wischen ------------------------------------------------
    rc, out = ctl("befehl", "kachel.zurueck")
    erg = (out or {}).get("ergebnis") or {}
    check("kachel.zurueck: erst an cog (wie: seite)", rc == 0 and erg == {"id": b4["id"], "wie": "seite"}, out)
    a4 = wechsel(b4["id"], "/A.html", "kachel.zurueck", a_feld)
    if not a4:
        return finish()
    rc, out = ctl("befehl", "kachel.vor")
    check("kachel.vor: erst an cog (wie: seite)", rc == 0 and ((out or {}).get("ergebnis") or {}).get("wie") == "seite",
          out)
    b5 = wechsel(a4["id"], "/B.html", "kachel.vor", a_feld)
    if not b5:
        return finish()
    vorher = set(tiles())
    rc, out = ctl("befehl", "kachel.zurueck", "id=" + d["id"])
    check("kachel.zurueck in D (ohne Verlauf): cog am Anfang", rc == 0 and gemeldet(
        d["id"], "Anfang des Verlaufs (Patch 0016)"), out)
    time.sleep(1.5)
    check("  D bleibt, wie sie ist, keine neue Kachel", set(tiles()) == vorher and feld(d["id"]) == d_feld, tiles())
    rc, out = ctl("befehl", "kachel.zurueck", "id=t999")
    check("kachel.zurueck einer unbekannten Kachel: Fehler", rc != 0, out)

    # --- Wischen mit drei Fingern: Belegung in Sway -----------------------------------------------------------------
    cfg = swaymsg("-t", "get_config")
    text = cfg.get("config", "") if isinstance(cfg, dict) else str(cfg)
    check("Sway: drei Finger nach rechts = kachel.zurueck, nach links = kachel.vor",
          "bindgesture swipe:3:right nop onehumanity-befehl befehl kachel.zurueck" in text
          and "bindgesture swipe:3:left nop onehumanity-befehl befehl kachel.vor" in text, text[-600:])
    try:
        with open(os.path.join(RT, "sway.log"), encoding="utf-8", errors="replace") as f:
            sway_log = f.read()
    except OSError:
        sway_log = ""
    check("  ohne Fehler geladen (kein „Error“ zu bindgesture im Log von Sway)",
          not [z for z in sway_log.splitlines() if "bindgesture" in z and "rror" in z], sway_log[-600:])
    info("Echtes Wischen nicht geprüft: Die Test-VM hat kein Touchpad")
    finish()


if __name__ == "__main__":
    main()
