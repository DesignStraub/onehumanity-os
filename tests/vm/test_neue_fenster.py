#!/usr/bin/env python3
"""Neue Fenster erscheinen nie in der Mitte (Befund vom 6.12.: neue Kacheln "flogen" von der Mitte des Bildschirms an
ihren Platz). Sway legt sie per for_window sofort in den Scratchpad, der Daemon zeigt sie in einem Befehl an ihrem
Platz. Geprüft von außen: Während eine Kachel aufgeht, liest der Test den Baum von Sway so oft er kann und merkt sich
jede sichtbare Lage des neuen Fensters. Erlaubt ist nur das Feld, in dem die Kachel am Ende liegt.
Als root in der VM (Profil dev), headless."""
import glob
import json
import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, TEST, check, ctl, finish, info, restart_service, start_probe_server, suche_window,  # noqa: E402
                 tiles, wait_until, window_of_tile)

MAGIC = b"i3-ipc"
GET_TREE = 4


class Ipc:
    """Kleinster i3/Sway-IPC-Client: nur GET_TREE, eigene Verbindung (schneller als swaymsg je Abfrage)."""

    def __init__(self):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(glob.glob(RT + "/sway-ipc.*.sock")[0])

    def _lesen(self, n):
        buf = b""
        while len(buf) < n:
            teil = self.s.recv(n - len(buf))
            if not teil:
                raise OSError("Sway hat die Verbindung geschlossen")
            buf += teil
        return buf

    def baum(self):
        self.s.sendall(MAGIC + struct.pack("<II", 0, GET_TREE))
        kopf = self._lesen(14)
        laenge, _typ = struct.unpack("<II", kopf[6:])
        return json.loads(self._lesen(laenge))


def sichtbare_fenster(baum):
    """{pid: (x, y, w, h)} der sichtbaren Client-Fenster (nicht im Scratchpad)."""
    out = {}

    def gehe(n, scratch):
        if n.get("type") == "output" and n.get("name") == "__i3":
            scratch = True
        if n.get("pid") and not scratch and n.get("visible"):
            r = n["rect"]
            out[n["pid"]] = (r["x"], r["y"], r["width"], r["height"])
        for c in n.get("nodes", []) + n.get("floating_nodes", []):
            gehe(c, scratch)

    gehe(baum, False)
    return out


def beobachten(stopp, gesehen):
    """Bis stopp gesetzt ist: jede sichtbare Lage jedes Fensters, das vorher nicht da war."""
    ipc = Ipc()
    vorher = set(sichtbare_fenster(ipc.baum()))
    n = 0
    while not stopp.is_set():
        for pid, r in sichtbare_fenster(ipc.baum()).items():
            if pid not in vorher:
                gesehen.setdefault(pid, []).append((time.monotonic(), r))
        n += 1
    gesehen[None] = n


def kachel_oeffnen(url):
    """Öffnet eine Kachel und gibt (Kachel-ID, PID ihres Fensters, Lage am Ende, gesehene Lagen, Abfragen) zurück."""
    alt = set(tiles())
    stopp, gesehen = threading.Event(), {}
    t = threading.Thread(target=beobachten, args=(stopp, gesehen), daemon=True)
    t.start()
    time.sleep(0.3)
    ctl("open", url, "--output", "HEADLESS-1")
    neu = wait_until(lambda: set(tiles()) - alt, 10) or set()
    tid = sorted(neu)[0] if neu else None
    w = wait_until(lambda: (lambda x: x if x and not x["scratch"] else None)(window_of_tile(tid)), 15) if tid else None
    time.sleep(1.5)                  # weiter beobachten: auch spätes Umlegen zählt
    stopp.set()
    t.join(5)
    if not w:
        return tid, None, None, [], gesehen.get(None, 0)
    w = window_of_tile(tid)
    return tid, w["pid"], w["rect"], [r for _t, r in gesehen.get(w["pid"], [])], gesehen.get(None, 0)


def main():
    restart_service()
    start_probe_server()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    wait_until(lambda: suche_window(), 15)           # Suche liegt versteckt bereit: nicht mehr neu

    for nr, seite in enumerate(("A.html", "B.html", "C.html"), 1):
        tid, pid, ziel, lagen, abfragen = kachel_oeffnen(TEST + "/" + seite)
        if not ziel:
            check("Kachel %d (%s) erscheint" % (nr, seite), False, "kein sichtbares Fenster")
            continue
        fremd = sorted(set(lagen) - {tuple(ziel)})
        info("Kachel %d: %d Abfragen, %d sichtbare Lagen, Ziel %s" % (nr, abfragen, len(lagen), ziel))
        check("Kachel %d (%s): Baum oft genug gelesen" % (nr, seite), abfragen >= 50, abfragen)
        check("Kachel %d (%s) ist nie anderswo sichtbar als in ihrem Feld" % (nr, seite), not fremd,
              "auch sichtbar bei %s" % fremd[:5])
    finish()


if __name__ == "__main__":
    main()
