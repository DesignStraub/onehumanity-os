#!/usr/bin/env python3
"""Sonde für die VM-Tests: Welche Wayland-Globale bietet der Compositor einem Client auf diesem Socket an?
(10.12., PLAN.md 3s.) Nur Standardbibliothek. Sway 1.10 verbirgt die privilegierten Protokolle vor Clients mit
Sicherheitskontext (wp_security_context_v1); den legt flatpak 1.16 für jedes Programm an, mit eigenem Socket. Die
Tests verbinden sich als root über /proc/<pid>/root mit dem Socket, den ein Programm in seiner Sandbox sieht.

Aufruf von Hand: wayland_globale.py [PFAD] (ohne Pfad der aus WAYLAND_DISPLAY), Ausgabe als JSON."""
import json
import os
import socket
import struct
import sys


def globale(pfad, timeout=5.0):
    """{Name: Version}: wl_display.get_registry, dann sync; alle wl_registry.global bis wl_callback.done."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(pfad)
        # wl_display (Objekt 1): get_registry (Opcode 1) -> neues Objekt 2, sync (Opcode 0) -> neues Objekt 3
        s.sendall(struct.pack("<III", 1, (12 << 16) | 1, 2) + struct.pack("<III", 1, (12 << 16) | 0, 3))
        puffer, out = b"", {}
        while True:
            teil = s.recv(65536)
            if not teil:
                raise OSError("Compositor hat die Verbindung beendet")
            puffer += teil
            while len(puffer) >= 8:
                obj, kopf = struct.unpack("<II", puffer[:8])
                groesse, op = kopf >> 16, kopf & 0xFFFF
                if groesse < 8:
                    raise OSError("ungültige Nachricht")
                if len(puffer) < groesse:
                    break
                rumpf, puffer = puffer[8:groesse], puffer[groesse:]
                if obj == 2 and op == 0:                       # wl_registry.global(name, interface, version)
                    n = struct.unpack("<I", rumpf[4:8])[0]
                    o = 8 + ((n + 3) & ~3)
                    out[rumpf[8:8 + n - 1].decode("ascii", "replace")] = struct.unpack("<I", rumpf[o:o + 4])[0]
                elif obj == 3 and op == 0:                     # wl_callback.done
                    return out
                elif obj == 1 and op == 0:                     # wl_display.error
                    raise OSError("wl_display.error " + rumpf.hex())
    finally:
        s.close()


def main(argv):
    if len(argv) > 1:
        pfad = argv[1]
    else:
        d = os.environ.get("WAYLAND_DISPLAY", "wayland-0")
        pfad = d if d.startswith("/") else os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), d)
    print(json.dumps(sorted(globale(pfad).items())))


if __name__ == "__main__":
    main(sys.argv)
