#!/usr/bin/env python3
"""Leiste mit Maus und Tastatur, die schon beim Start da sind (7.12., PLAN 3l; cog-Patch 0010, Paket ab
+onehumanity10). Als root in der VM (Profil dev).

In der echten Sitzung sind Maus und Tastatur schon da, wenn die Leiste startet. Bis +onehumanity9 meldete cog den Sitz
erst nach den Roundtrips, mit denen es die Leiste anlegt (Patch 0006). Name und Fähigkeiten des Sitzes kamen in diesen
Roundtrips und gingen verloren: Die Leiste bekam weder Klicks noch Tasten, bis sich an den Geräten etwas änderte
(gemeldet 7.12. abends in der Anzeige-VM). Die anderen VM-Tests merkten das nicht: In der headless-Sitzung gibt es am
Anfang keine Geräte, die virtuellen kommen erst später, und dann meldet Sway der Leiste die neuen Fähigkeiten.

Hier bleiben ein virtueller Zeiger und eine virtuelle Tastatur die ganze Zeit da. Die Leiste startet neu, während beide
da sind (Prozess beenden, der Daemon startet sie neu). Weitere Geräte ändern danach nichts an den Fähigkeiten des
Sitzes; Sway meldet sie der neuen Leiste also nicht noch einmal. Geprüft:
- Klick auf den Knopf der Aufteilung, dann auf „Hälften“ im Menü: Die Aufteilung wechselt.
- Super+Enter, dann Tab und Enter: „Neues Fenster“ öffnet die Suche, die Tasten kommen also an.
"""
import os
import pwd
import re
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, TEST, _pixels, aufteilung_knopf_x, check, ctl, finish, info, layouts_links, leisten,  # noqa: E402
                 menue_eintrag_x, restart_service, screenshot, sh, start_probe_server, state, swaymsg, tasten,
                 tasten_neues_fenster, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
DOCK_Y = H - 10 - 19            # Mitte der Form "schwebend" (wie test_ausblenden)
ZEIGER = 1                      # wl_seat-Fähigkeiten (Sway: get_seats, "capabilities")
TASTATUR = 2
LOG = os.path.join(RT, "logs", "shell-HEADLESS-1.log")


def cog_stufe():
    _rc, v, _e = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity([0-9]+)\Z", v.strip())
    return int(m.group(1)) if m else 0


def ausgabe():
    return (state().get("outputs") or [{}])[0]


def faehigkeiten():
    sitze = swaymsg("-t", "get_seats")
    return sitze[0].get("capabilities", 0) if sitze else 0


def angelegt():
    """Wie oft cog bisher eine Leiste als Ebene angelegt hat (Patch 0006 schreibt das ins Log der Leiste)."""
    try:
        with open(LOG, "rb") as f:
            return f.read().count(b"Leiste als Ebene auf HEADLESS-1,")
    except OSError:
        return 0


def pixel(raw, w, x, y):
    i = (y * w + x) * 3
    return raw[i], raw[i + 1], raw[i + 2]


def nah(a, b, d=5):
    return max(abs(x - y) for x, y in zip(a, b)) <= d


def leiste_links(bg):
    """Linker Rand der Leiste in Höhe DOCK_Y (erste Stelle, die anders ist als der Grund), sonst None."""
    w, _h, raw = _pixels()
    xs = [x for x in range(0, W) if not nah(pixel(raw, w, x, DOCK_Y), bg)]
    return min(xs) if xs and max(xs) - min(xs) > 400 else None


def als_one(args):
    pw = pwd.getpwnam("one")
    return subprocess.Popen(args, user=pw.pw_uid, group=pw.pw_gid, extra_groups=[],
                            env={"XDG_RUNTIME_DIR": RT, "WAYLAND_DISPLAY": wayland_display()},
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args], check_rc=True)


def ablauf(geraete):
    vorher = faehigkeiten()
    check("Sitz hat Zeiger und Tastatur, bevor die Leiste neu startet", vorher & (ZEIGER | TASTATUR) == ZEIGER | TASTATUR,
          vorher)
    alt = [l["pid"] for l in leisten()]
    check("eine Leiste läuft", len(alt) == 1, alt)
    if len(alt) != 1:
        return
    n = angelegt()
    os.kill(alt[0], signal.SIGTERM)
    neu = wait_until(lambda: [l["pid"] for l in leisten() if l["pid"] != alt[0]], 20)
    check("Daemon startet die Leiste neu", bool(neu), neu)
    check("neue Leiste als Ebene angelegt", wait_until(lambda: angelegt() > n, 20), (n, angelegt()))
    check("Geräte waren die ganze Zeit da", all(p.poll() is None for p in geraete))
    bg = tuple(int(state()["darstellung"]["bg"][i:i + 2], 16) for i in (1, 3, 5))
    links = wait_until(lambda: leiste_links(bg), 20)
    check("neue Leiste gezeichnet", links is not None, links)
    if links is None:
        return
    time.sleep(1.5)
    screenshot("leiste-geraete-1-neu")

    # Zeiger: Klick auf den Knopf der Aufteilung öffnet das Menü, Klick auf „Hälften“ darin (seit 8.12. abends; Lage
    # aus dem Bild: Die Fensterliste davor ist so breit wie die Namen ihrer Fenster, lib.layouts_links)
    ctl("layout", "full", "--output", "HEADLESS-1")
    wait_until(lambda: ausgabe().get("layout") == "full", 5)
    time.sleep(0.5)
    lay = layouts_links(DOCK_Y)
    check("Knopf der Aufteilung gefunden", lay is not None, lay)
    if lay is not None:
        zeiger("klick", aufteilung_knopf_x(lay), DOCK_Y, W, H)
        time.sleep(0.4)
        zeiger("klick", menue_eintrag_x(lay, 1), DOCK_Y, W, H)
        check("Klick in der neuen Leiste kommt an (Knopf, Menü, Hälften)",
              wait_until(lambda: ausgabe().get("layout") == "halves", 5), ausgabe().get("layout"))

    # Tastatur: Super+Enter gibt der Leiste die Tastatur, Tab (über das Fenster) und Enter öffnen mit „Neues Fenster“
    # die Suche (bis 8.12.: Tab, Enter wählten „Voll“)
    tasten("-M", "logo", "-k", "Return", "-m", "logo")
    time.sleep(0.8)
    tasten(*tasten_neues_fenster(1))
    check("Tasten kommen in der neuen Leiste an (Tab, Enter: „Neues Fenster“ öffnet die Suche)",
          wait_until(lambda: state().get("suche_offen") is True, 5), state().get("suche_offen"))
    screenshot("leiste-geraete-2-tasten")
    tasten("-k", "Escape")
    wait_until(lambda: not state().get("suche_offen"), 5)


def main():
    print("Leiste mit Geräten beim Start (Patch 0010)")
    stufe = cog_stufe()
    info("cog-Stufe %d (Patch 0010 ab +onehumanity10)" % stufe)
    start_probe_server()
    restart_service()
    ctl("open", TEST + "/A.html")
    wait_until(lambda: any(t["url"].endswith("/A.html") for o in state()["outputs"] for t in o["tiles"]), 15)
    time.sleep(1.0)
    geraete = [als_one(["/usr/bin/wtype", "-s", "600000"]),
               als_one(["python3", os.path.join(HERE, "zeiger.py"), "bewegen", "640", "300", str(W), str(H),
                        "600000"])]
    try:
        wait_until(lambda: faehigkeiten() & (ZEIGER | TASTATUR) == ZEIGER | TASTATUR, 10)
        ablauf(geraete)
    finally:
        for p in geraete:
            if p.poll() is None:
                p.terminate()
                p.wait(10)
    finish()


if __name__ == "__main__":
    main()
