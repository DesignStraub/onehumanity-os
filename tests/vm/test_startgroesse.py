#!/usr/bin/env python3
"""Startgröße (7.12., PLAN 3l): Jede Kachel beginnt in der Größe ihres Feldes. Als root in der VM (Profil dev).

Der Daemon gibt cog die Größe des Feldes als Umgebung mit (ONEHUMANITY_COG_START_WIDTH/HEIGHT). Das prüft der Test
immer. Nur unser cog (Paket +onehumanity3 oder neuer, Patch 0003) liest sie: Dann hat das Fenster schon beim ersten
Zeigen die Größe des Feldes, und eine Seite, die noch lädt, füllt ihr Feld (vorher: ein Kasten von 1024 px Breite
mittig im Feld, bis die Seite in voller Größe zeichnet). Mit Debians cog meldet der Test das nur als INFO.
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, cog_pids_mit_url, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, suche_window, swaymsg, wait_until)


def fenster(pids):
    """Container von Sway zum Prozess: {scratch, rect, geometry} oder None."""
    def walk(n, scratch):
        if n.get("type") == "output":
            scratch = n["name"] == "__i3"
        if n.get("pid") in pids:
            r, g = n["rect"], n.get("geometry") or {}
            return {"scratch": scratch, "rect": (r["x"], r["y"], r["width"], r["height"]),
                    "geometry": (g.get("width"), g.get("height"))}
        for c in n.get("nodes", []) + n.get("floating_nodes", []):
            x = walk(c, scratch)
            if x:
                return x
        return None
    return walk(swaymsg("-t", "get_tree"), False)


def umgebung(pid):
    try:
        with open("/proc/%d/environ" % pid, "rb") as f:
            teile = f.read().split(b"\0")
    except OSError:
        return {}
    return dict(t.decode("utf-8", "replace").split("=", 1) for t in teile if b"=" in t)


def weiss_anteil(x0, x1):
    w, h, raw = _pixels()
    n = k = 0
    for y in range(100, 700, 20):
        for x in range(x0, x1, 4):
            i = (y * w + x) * 3
            n += 1
            k += 1 if min(raw[i], raw[i + 1], raw[i + 2]) >= 235 else 0
    return k / n


def oeffnen_und_erstes_zeigen(url):
    """Öffnet url und wartet, bis ihr Fenster sichtbar ist: (Sekunden, pids, fenster)."""
    t0 = time.monotonic()
    ctl("open", url, "--output", "HEADLESS-1")
    pids = set()
    while time.monotonic() - t0 < 5.0:
        if not pids:
            pids = set(cog_pids_mit_url(url))
        if pids:
            f = fenster(pids)
            if f and not f["scratch"]:
                return time.monotonic() - t0, pids, f
        time.sleep(0.02)
    return None, pids, None


def main():
    print("Startgröße – Kacheln beginnen in der Größe ihres Feldes")
    _rc, version, _ = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity(\d+)", version)
    unser = bool(m) and int(m.group(1)) >= 3
    info("cog %s (%s)" % (version, "liest die Startgröße" if unser else "Debians cog: ignoriert sie"))
    start_probe_server()
    restart_service()
    ctl("layout", "full", "--output", "HEADLESS-1")
    check("Leiste und Suche da", wait_until(lambda: suche_window(), 15))
    time.sleep(1.0)

    # Voll: eine Seite, die 3 s lädt
    url = TEST + "/langsam.html"
    t, pids, f = oeffnen_und_erstes_zeigen(url)
    check("Kachel erscheint", f is not None, (t, pids))
    if f is None:
        finish()
        return
    feld = f["rect"][2:]
    env = umgebung(min(pids))
    check("cog bekommt die Größe seines Feldes (%d x %d)" % feld,
          (env.get("ONEHUMANITY_COG_START_WIDTH"), env.get("ONEHUMANITY_COG_START_HEIGHT")) ==
          (str(feld[0]), str(feld[1])), env.get("ONEHUMANITY_COG_START_WIDTH"))
    time.sleep(max(0.0, 1.0 - t))
    screenshot("startgroesse-1-laedt")
    links, mitte = weiss_anteil(20, 120), weiss_anteil(600, 700)
    if unser:
        check("erstes Bild schon in Feldgröße (Sway muss nicht warten)", f["geometry"] == feld, f)
        check("die ladende Seite füllt ihr Feld (links außen weiß wie in der Mitte)", links > 0.9 and mitte > 0.9,
              (links, mitte))
    else:
        info("Debians cog: erstes Bild %s im Feld %s, beim Laden links außen %.0f %% weiß, Mitte %.0f %%"
             % (f["geometry"], feld, links * 100, mitte * 100))

    # Hälften: die zweite Kachel beginnt in ihrem halben Feld
    ctl("befehl", "layout.setzen", "halves")
    time.sleep(1.0)
    url2 = TEST + "/B.html?startgroesse=1"
    t2, pids2, f2 = oeffnen_und_erstes_zeigen(url2)
    check("zweite Kachel erscheint", f2 is not None, (t2, pids2))
    if f2 is not None:
        feld2 = f2["rect"][2:]
        env2 = umgebung(min(pids2))
        check("die zweite bekommt ihr halbes Feld (%d x %d)" % feld2,
              (env2.get("ONEHUMANITY_COG_START_WIDTH"), env2.get("ONEHUMANITY_COG_START_HEIGHT")) ==
              (str(feld2[0]), str(feld2[1])) and feld2[0] < feld[0], (env2.get("ONEHUMANITY_COG_START_WIDTH"), feld2))
        if unser:
            check("auch sie zeigt ihr erstes Bild in Feldgröße", f2["geometry"] == feld2, f2)
    time.sleep(3.5)
    screenshot("startgroesse-2-haelften")
    restart_service()
    finish()


if __name__ == "__main__":
    main()
