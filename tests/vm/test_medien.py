#!/usr/bin/env python3
"""Ton und Video ohne GStreamer-Plugins (PLAN.md 3o): Seiten stürzen nicht mehr ab. Als root in der VM (Profil dev),
Testserver auf 8099.

Befund vom 9.12.: Debian liefert WPE ohne GStreamer-Plugins. Wollte eine Seite ein <video>- oder <audio>-Element
abspielen (yalantis.com, aus dem App-Store geöffnet), fand WebKit appsink und den Tonausgang autoaudiosink nicht und
arbeitete mit dem leeren Zeiger weiter: „Seite beendet“. Jetzt startet cog ohne Medien-Elemente, solange
autoaudiosink fehlt (tiles.medien_argumente).

Geprüft je Art eine Kachel mit /medien.html?art=…: video und audio (stürzten vorher ab), webaudio und sprache (blieben
vorher stumm, ohne Absturz). Die Seite meldet sich nach 8 s noch, im Log von cog steht kein „Seite beendet“, cog hat
die Argumente. Ton selbst ist nicht geprüft: Dafür fehlen die Pakete (Frage in PLAN.md 3o).
"""
import glob
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, cog_pids_mit_url, ctl, finish, info, log_von, reports,  # noqa: E402
                 restart_service, screenshot, start_probe_server, tiles, wait_until)

ARTEN = ("video", "audio", "webaudio", "sprache")


def cog_argumente(url):
    """Befehlszeile des cog, dessen letztes Argument url ist."""
    for pid in cog_pids_mit_url(url):
        try:
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                return [a.decode() for a in f.read().split(b"\0") if a]
        except OSError:
            pass
    return []


def main():
    print("Medien ohne GStreamer-Plugins: kein Absturz (PLAN.md 3o)")
    tonausgang = glob.glob("/usr/lib/*/gstreamer-1.0/libgstautodetect.so")
    check("Ausgangslage: kein Tonausgang autoaudiosink (gstreamer1.0-plugins-good fehlt)", not tonausgang, tonausgang)
    restart_service()
    start_probe_server()
    for art in ARTEN:
        url = TEST + "/medien.html?art=" + art
        rc, t = ctl("open", url)
        tid = t.get("id") if isinstance(t, dict) else None
        check("%s: Kachel geöffnet" % art, rc == 0 and tid, t)
        if not tid:
            continue
        lebt = wait_until(lambda: [x for x in reports() if x.get("seite") == "medien" and x.get("art") == art
                                   and int(x.get("n", 0)) >= 8], 20)
        log = log_von("tile-" + tid)
        check("  %s: die Seite meldet sich nach 8 s noch" % art, lebt, log[-400:])
        check("  %s: kein „Seite beendet“ im Log von cog" % art, "Seite beendet" not in log, log[-400:])
        args = cog_argumente(url)
        check("  %s: cog ohne Medien-Elemente (--enable-media=false, --enable-mediasource=false)" % art,
              "--enable-media=false" in args and "--enable-mediasource=false" in args, args)
        letzte = [x for x in reports() if x.get("seite") == "medien" and x.get("art") == art]
        if letzte:
            info("%s: Fehler in der Seite: %r" % (art, letzte[-1].get("fehler")))
        if art == "video":
            screenshot("medien-video")
        ctl("close", tid)
        wait_until(lambda: tid not in tiles(), 10)
        time.sleep(0.5)
    finish()


if __name__ == "__main__":
    main()
