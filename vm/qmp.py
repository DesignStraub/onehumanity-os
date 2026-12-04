#!/usr/bin/env python3
"""Kleiner QMP-Client (nur Standardbibliothek) für die VM-Steuerung vom Host.

  qmp.py SOCKET screendump DATEI.png   Bildschirm der VM als PNG
  qmp.py SOCKET powerdown              ACPI-Ausschalten anfordern
  qmp.py SOCKET klick X Y [B H]        echter Mausklick über das USB-Tablet der VM (libinput-Weg),
                                       X/Y in Pixeln eines Bildschirms B × H (Standard 1280 × 800)
"""
import json
import socket
import sys
import time


def call(sock_path, command, arguments=None):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(30)
    s.connect(sock_path)
    f = s.makefile("rw")
    json.loads(f.readline())  # Begrüßung
    for cmd in ({"execute": "qmp_capabilities"}, dict({"execute": command}, **({"arguments": arguments} if arguments else {}))):
        f.write(json.dumps(cmd) + "\n")
        f.flush()
        while True:
            msg = json.loads(f.readline())
            if "return" in msg or "error" in msg:
                break
        if "error" in msg:
            raise SystemExit("QMP-Fehler: %s" % msg["error"])
    s.close()
    return msg["return"]


def main(argv):
    sock, action = argv[0], argv[1]
    if action == "screendump":
        call(sock, "screendump", {"filename": argv[2], "format": "png"})
    elif action == "powerdown":
        call(sock, "system_powerdown")
    elif action == "klick":
        x, y = int(argv[2]), int(argv[3])
        w, h = (int(argv[4]), int(argv[5])) if len(argv) > 5 else (1280, 800)

        def ev(*events):
            call(sock, "input-send-event", {"events": list(events)})
        for dx in (-3, 0):   # erst daneben, dann aufs Ziel (Bewegung über der Fläche)
            ev({"type": "abs", "data": {"axis": "x", "value": (x + dx) * 32767 // (w - 1)}},
               {"type": "abs", "data": {"axis": "y", "value": y * 32767 // (h - 1)}})
            time.sleep(0.08)
        ev({"type": "btn", "data": {"down": True, "button": "left"}})
        time.sleep(0.08)
        ev({"type": "btn", "data": {"down": False, "button": "left"}})
    else:
        raise SystemExit("unbekannte Aktion")


if __name__ == "__main__":
    main(sys.argv[1:])
