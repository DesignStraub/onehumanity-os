#!/usr/bin/env python3
"""Leiste als Ebene (7.12., PLAN.md 3l, Vorschlag 8; cog-Patch 0006 und 0008, Paket ab +onehumanity8). Als root in
der VM (Profil dev).

Mit unserem cog ist die Leiste kein Fenster mehr, sondern eine Fläche von wlr-layer-shell unter allen Fenstern (Ebene
„bottom“): Sway hält sie nicht mehr an, während es auf neue Bilder der Kacheln wartet. Geprüft:
- Sway kennt kein Fenster der Leiste, cog hat sie als Ebene angelegt, sie ist unten zu sehen.
- Die Pipe für die Befehle des Daemons hält nur cog, kein Prozess von WebKit.
- Ab +onehumanity9 (Patch 0009) ist die Fläche höher (Raum für die Tipp-Blase, durchsichtig) und nimmt Klicks nur
  unten auf der Leiste an.
- Super+Enter gibt ihr die Tastatur: Tasten kommen nicht mehr in der Kachel an, Tab (über das Fenster) und Enter
  öffnen mit „Neues Fenster“ die Suche (bis 7.12. das Suchfeld der Leiste, bis 8.12. wählten sie „Voll“).
- Esc, ein Klick auf eine Kachel und ein neues Fenster geben die Tastatur zurück.
- Gesperrt holt Super+Enter die Leiste nicht über die Sperre: Das Bild bleibt, die Tasten gehen an die Sperr-Seite.
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, SERVICE, TEST, _pixels, check, ctl, finish, info, leisten, reports, restart_service,  # noqa: E402
                 screenshot, sh, shell_windows, start_probe_server, state, tasten, tasten_neues_fenster, tiles,
                 wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
PW = "leiste8test"                  # nur für diesen Test; wird am Ende wieder entfernt
H = 52                              # die Leiste selbst
RAUM = 40                           # ab Patch 0009 darüber: Raum für die Tipp-Blase


def cog_stufe():
    _rc, v, _e = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity([0-9]+)\Z", v.strip())
    return int(m.group(1)) if m else 0


def super_enter():
    tasten("-M", "logo", "-k", "Return", "-m", "logo")
    time.sleep(0.8)


def tippen(*args):
    tasten(*args)
    time.sleep(0.8)


def von(name):
    return [r["taste"] for r in reports() if r.get("seite") == "tasten" and r.get("name") == name and "taste" in r]


def bereit(name):
    return any(r.get("seite") == "tasten" and r.get("name") == name and r.get("bereit") for r in reports())


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.8)


def unten():
    """Die unteren 52 Zeilen des Bildes (RGB), dazu die Zahl verschiedener Farben."""
    w, h, raw = _pixels()
    teil = raw[(h - H) * w * 3:h * w * 3]
    farben = {teil[i:i + 3] for i in range(0, len(teil), 3 * 7)}
    return teil, len(farben)


def anders(a, b):
    """Anteil der Pixel, die sich unterscheiden."""
    n = min(len(a), len(b)) // 3
    if n == 0:
        return 1.0
    return sum(1 for i in range(0, n * 3, 3) if a[i:i + 3] != b[i:i + 3]) / n


def fds_mit(ziel, pids):
    """PIDs, die eine Datei mit diesem Ziel (z. B. pipe:[123]) offen haben."""
    treffer = []
    for pid in pids:
        try:
            for fd in os.listdir("/proc/%d/fd" % pid):
                try:
                    if os.readlink("/proc/%d/fd/%s" % (pid, fd)) == ziel:
                        treffer.append(pid)
                        break
                except OSError:
                    pass
        except OSError:
            pass
    return treffer


def umgebung(pid):
    with open("/proc/%d/environ" % pid, "rb") as f:
        return dict(t.decode().split("=", 1) for t in f.read().split(b"\0") if b"=" in t)


def main():
    print("Leiste als Ebene (Vorschlag 8)")
    stufe = cog_stufe()
    check("unser cog mit Patch 0006 und 0008 (+onehumanity8 oder neuer)", stufe >= 8, stufe)
    start_probe_server()
    restart_service()
    ctl("befehl", "layout.setzen", "halves")

    # --- Die Leiste ist eine Ebene -------------------------------------------------------------------------------
    ls = wait_until(lambda: leisten(), 15) or []
    check("eine Leiste, als Ebene, unten über die ganze Breite",
          len(ls) == 1 and ls[0]["ebene"] and ls[0]["rect"] == (0, 800 - H, 1280, H) and ls[0]["output"] == "HEADLESS-1",
          ls)
    check("Sway kennt kein Fenster der Leiste", shell_windows() == [], shell_windows())
    pid = ls[0]["pid"] if ls else None
    env = umgebung(pid) if pid else {}
    hoehe = H + RAUM if stufe >= 9 else H
    check("cog bekam Ausgabe und Höhe (ONEHUMANITY_COG_LEISTE, ..._START_HEIGHT; ab Patch 0009 mit Raum)",
          env.get("ONEHUMANITY_COG_LEISTE") == "HEADLESS-1" and env.get("ONEHUMANITY_COG_START_HEIGHT") == str(hoehe),
          {k: v for k, v in env.items() if k.startswith("ONEHUMANITY_COG")})
    if stufe >= 9:
        check("  und die Fläche für Klicks: unten 52 px, verborgen 2 px (ONEHUMANITY_COG_LEISTE_EINGABE)",
              env.get("ONEHUMANITY_COG_LEISTE_EINGABE") == "%d,2" % H, env.get("ONEHUMANITY_COG_LEISTE_EINGABE"))
    fd = env.get("ONEHUMANITY_COG_LEISTE_FD", "")
    ziel = None
    try:
        ziel = os.readlink("/proc/%d/fd/%s" % (pid, fd))
    except (OSError, TypeError):
        pass
    check("cog hält das Lese-Ende der Pipe des Daemons", bool(ziel and ziel.startswith("pipe:")), (fd, ziel))
    _rc, out, _e = sh(["pgrep", "-g", str(pid)]) if pid else (1, "", "")
    gruppe = [int(p) for p in out.split() if int(p) != pid]
    check("kein Prozess von WebKit hat die Pipe (close-on-exec)", gruppe and not fds_mit(ziel, gruppe),
          (gruppe, fds_mit(ziel, gruppe) if ziel else None))
    with open(os.path.join(RT, "logs", "shell-HEADLESS-1.log"), "rb") as f:
        log = f.read().decode(errors="replace")
    check("Log der Leiste: als Ebene angelegt, %d px hoch" % hoehe,
          "Leiste als Ebene auf HEADLESS-1, %d px hoch" % hoehe in log,
          [l for l in log.splitlines() if "Leiste als Ebene" in l][:3])
    check("Log der Leiste: Skalierung an WebKit gemeldet (Patch 0008)", "Leiste: Skalierung 1, 1280 x %d" % hoehe in log,
          [l for l in log.splitlines() if "Leiste: Skalierung" in l][:3])
    if stufe >= 9:
        check("Log der Leiste: Klicks nur unten (Patch 0009)", "Leiste: Eingabe unten %d px, versteckt 2 px" % H in log,
              [l for l in log.splitlines() if "Leiste: Eingabe" in l][:3])
    warnungen = [l for l in log.splitlines() if "Leiste:" in l and "WARNING" in l]
    check("ohne Warnung von cog (Befehlskanal, Ausgabe)", not warnungen, warnungen[:3])
    _rc, j, _e = sh(["journalctl", "-u", SERVICE, "-b", "-o", "cat", "--no-pager", "-n", "300"])
    check("Daemon: cog erkannt, Leiste als Ebene", re.search(r"cog \S+\+onehumanity\d+: Leiste als Ebene", j), "")
    o = (state().get("outputs") or [{}])[0]
    check("Zustand: outputs[].leiste_ebene", o.get("leiste_ebene") is True, o.get("leiste_ebene"))
    # Nach dem Neustart zeichnet die Leiste erst, wenn ihre Seite den Zustand hat (7.12.: einmal erst nach der Prüfung)
    t0 = time.monotonic()
    da = wait_until(lambda: unten()[1] >= 4, 10)
    check("Leiste ist zu sehen (unten mehrere Farben: Leiste, Knöpfe, Schrift)", da, unten()[1])
    info("Leiste gezeichnet nach %.1f s (ab dieser Prüfung)" % (time.monotonic() - t0))
    screenshot("leiste-ebene-1")

    # --- Tastatur ------------------------------------------------------------------------------------------------
    ctl("open", TEST + "/tasten.html?name=eins")
    check("Kachel mit Tasten-Probe bereit", wait_until(lambda: bereit("eins"), 15))
    time.sleep(1.0)
    tippen("a")
    check("Taste geht in die Kachel", "a" in von("eins"), von("eins"))

    super_enter()
    tippen("b")
    check("Super+Enter: Tasten gehen nicht mehr in die Kachel", "b" not in von("eins"), von("eins"))
    tippen(*tasten_neues_fenster(1))
    check("Tab (über das Fenster) und Enter in der Leiste: „Neues Fenster“ öffnet die Suche",
          wait_until(lambda: state().get("suche_offen") is True, 5), state().get("suche_offen"))
    screenshot("leiste-ebene-2-tastatur")
    tippen("-k", "Escape")
    check("  Esc schließt die Suche", wait_until(lambda: not state().get("suche_offen"), 5), state().get("suche_offen"))
    tippen("c")
    check("danach geht die Taste wieder in die Kachel", "c" in von("eins"), von("eins"))

    super_enter()
    tippen("d")
    tippen("-k", "Escape")
    tippen("e")
    check("Esc in der Leiste: Tastatur zurück an die Kachel", "d" not in von("eins") and "e" in von("eins"),
          von("eins"))

    super_enter()
    tippen("f")
    r = [t for t in tiles().values() if t["visible"]][0]["rect"]
    klick(r["x"] + r["w"] // 2, r["y"] + r["h"] // 2)
    tippen("g")
    check("Klick auf die Kachel: Tastatur zurück", "f" not in von("eins") and "g" in von("eins"), von("eins"))

    super_enter()
    ctl("open", TEST + "/tasten.html?name=zwei")
    check("zweite Kachel bereit", wait_until(lambda: bereit("zwei"), 15))
    time.sleep(1.0)
    tippen("h")
    check("neues Fenster bekommt die Tastatur", "h" in von("zwei") and "h" not in von("eins"),
          (von("eins"), von("zwei")))

    # --- Gesperrt: Super+Enter holt die Leiste nicht über die Sperre --------------------------------------------
    rc, r = ctl("befehl", "passwort.setzen", "neu=" + PW)
    check("Passwort setzen", rc == 0, r)
    try:
        rc, r = ctl("befehl", "sperre.sperren")
        check("gesperrt", rc == 0 and wait_until(lambda: state().get("gesperrt"), 5), r)
        time.sleep(3.0)
        vorher, _n = unten()
        super_enter()
        time.sleep(1.0)
        nachher, _n = unten()
        screenshot("leiste-ebene-3-gesperrt")
        check("Super+Enter bei Sperre: unten bleibt das Bild der Sperr-Seite", anders(vorher, nachher) < 0.01,
              "%.3f" % anders(vorher, nachher))
        tippen(PW, "-k", "Return")
        check("die Tasten gingen an die Sperr-Seite: entsperrt", wait_until(lambda: not state().get("gesperrt"), 8))
    finally:
        if state().get("gesperrt"):
            ctl("befehl", "sperre.entsperren", "passwort=" + PW)
        rc, r = ctl("befehl", "passwort.entfernen", "alt=" + PW)
        check("Passwort wieder entfernt", rc == 0, r)
    ls = leisten()
    check("danach: Leiste weiter als Ebene da", len(ls) == 1 and ls[0]["ebene"], ls)
    info("Kacheln: %s" % sorted(t["url"] for t in tiles().values()))
    finish()


if __name__ == "__main__":
    main()
