#!/usr/bin/env python3
"""Kleiner QMP-Client (nur Standardbibliothek) für die VM-Steuerung vom Host.

  qmp.py SOCKET screendump DATEI.png   Bildschirm der VM als PNG
  qmp.py SOCKET powerdown              ACPI-Ausschalten anfordern
"""
import json
import socket
import sys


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
    else:
        raise SystemExit("unbekannte Aktion")


if __name__ == "__main__":
    main(sys.argv[1:])
