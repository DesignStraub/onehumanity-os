#!/usr/bin/env python3
"""Mausklicks kommen in Webseiten als click an (nicht als auxclick). Als root in der VM (Profil dev).

Hintergrund: cog 0.18.4 (trixie) meldet jeden Linksklick als auxclick mit buttons=0; Knöpfe auf
Webseiten und in der Leiste reagieren dann nicht. Behoben in cog 0.18.5 (seit K5 unser Paket, PLAN.md 3k).
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, reports, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, tiles, wait_painted, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.5)


def main():
    print("Klicks in Webseiten")
    rc, out, _ = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", out)
    v = tuple(int(x) for x in m.groups()) if m else (0, 0, 0)
    check("cog ≥ 0.18.5 installiert (0.18.4 hat den Klickfehler)", v >= (0, 18, 5), out)
    start_probe_server()
    restart_service()
    ctl("befehl", "layout.setzen", "full")
    ctl("open", TEST + "/klick.html")
    check("Seite offen", wait_until(lambda: [t for t in tiles().values() if t["visible"]], 10), tiles())
    wait_painted()
    time.sleep(1.5)
    r = [t for t in tiles().values() if t["visible"]][0]["rect"]
    vorher = len(reports())
    for i, ziel in enumerate(("b", "d", "a", "i")):
        klick(r["x"] + r["w"] // 2, r["y"] + r["h"] * (2 * i + 1) // 8)
    time.sleep(1)
    neu = reports()[vorher:]
    clicks = [x["click"] for x in neu if "click" in x]
    aux = [x["auxclick"] for x in neu if "auxclick" in x]
    for ziel, name in (("b", "Knopf"), ("d", "div"), ("a", "Link"), ("i", "input")):
        check("click auf %s (b=0)" % name, any(c.startswith(ziel + " b=0") for c in clicks), clicks)
    check("kein auxclick bei Linksklicks", not aux, aux)
    screenshot("klick-1")
    restart_service()
    finish()


if __name__ == "__main__":
    main()
