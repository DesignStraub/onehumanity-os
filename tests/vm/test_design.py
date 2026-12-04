#!/usr/bin/env python3
"""Design: Abstände zwischen Kacheln, heller Hintergrund, Schrift Inter. Als root in der VM (Profil dev)."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, tiles, windows, wait_painted, wait_tile_rect, wait_until)

BG = (0xe8, 0xe8, 0xed)
COLUMNS = [(12, 12, 410, 724), (434, 12, 411, 724), (857, 12, 411, 724)]


def pixel(w, raw, x, y):
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def main():
    print("Design – Abstände, Hintergrund, Schrift")
    check("Schrift Inter installiert", os.path.exists("/usr/share/fonts/truetype/inter-vf/InterVariable.ttf"))
    restart_service()
    start_probe_server()
    ctl("layout", "columns")
    ids = []
    for page in ("A", "B", "C"):
        rc, out = ctl("open", TEST + "/%s.html" % page)
        ids.append(out.get("id") if isinstance(out, dict) else None)
    for tid, rect in zip(ids, COLUMNS):
        check("Kachel %s im Feld mit 12 px Abstand %s" % (tid, rect), wait_tile_rect(tid, rect))
    wait_painted()
    info("Fenster: %s" % [(x["id"], x["rect"], x["scratch"]) for x in windows()])
    # Punkte in den Abständen: Rand links/unten, zwischen Kachel 1 und 2, unter der Leiste.
    # Sway meldet die neue Lage sofort, zeichnet sie aber erst, wenn die Kachel in der
    # neuen Größe neu gezeichnet hat – daher kurz warten.
    punkte = (("Rand links", (5, 400)), ("Rand oben", (640, 5)),
              ("zwischen Kacheln", (428, 400)), ("über der Leiste", (640, 744)))
    shot = {}

    def alle_hell():
        w, h, raw = _pixels()
        shot.update((n, pixel(w, raw, x, y)) for n, (x, y) in punkte + (("Leiste neben dem Dock", (1270, 780)),))
        return all(v == BG for v in shot.values())
    wait_until(alle_hell, 10, 0.5)
    for name, _ in punkte:
        check("Hintergrund %s ist hell (#e8e8ed)" % name, shot[name] == BG, shot[name])
    check("Leiste neben dem Dock hell", shot["Leiste neben dem Dock"] == BG, shot["Leiste neben dem Dock"])
    screenshot("design-1-spalten")
    for tid in list(tiles()):
        ctl("close", tid)
    # Nur zum Ansehen: echte Webseiten (braucht Internet, keine Prüfung)
    vorher = len(state().get("favoriten", {}).get("liste", []))
    for url in ("https://www.debian.org/", "https://duckduckgo.com/", "https://example.com/"):
        rc, t = ctl("open", url)
        time.sleep(1)
        ctl("befehl", "kachel.zeigen", t["id"])
        ctl("befehl", "favorit.hinzufuegen")  # nur für das Bild: Favoriten im Dock
    wait_until(lambda: False, 8)
    screenshot("design-2-webseiten")
    for _ in range(len(state().get("favoriten", {}).get("liste", [])) - vorher):
        ctl("befehl", "favorit.entfernen", str(vorher + 1))
    for tid in list(tiles()):
        ctl("close", tid)
    ctl("layout", "halves")
    finish()


if __name__ == "__main__":
    main()
