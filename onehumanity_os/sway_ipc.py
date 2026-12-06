"""Minimale Implementierung des Sway-IPC-Protokolls (i3-kompatibel).

Nachricht: b"i3-ipc" + uint32 Länge + uint32 Typ (Host-Byte-Reihenfolge) + JSON.
Nur Standardbibliothek. Wird ausschließlich von compositor_sway.py benutzt.
"""
from __future__ import annotations

import json
import socket
import struct
import sys
import threading

MAGIC = b"i3-ipc"
_HDR = struct.Struct("=6sII")
MAX_PAYLOAD = 64 * 1024 * 1024

RUN_COMMAND = 0
GET_WORKSPACES = 1
SUBSCRIBE = 2
GET_OUTPUTS = 3
GET_TREE = 4
GET_VERSION = 7
GET_SEATS = 101

EVENT_BIT = 1 << 31
EVENT_NAMES = {
    0: "workspace",
    1: "output",
    2: "mode",
    3: "window",
    4: "barconfig_update",
    5: "binding",
    6: "shutdown",
    7: "tick",
    20: "bar_state_update",
    21: "input",
}


class IpcError(Exception):
    def __init__(self, message, fehler=None):
        Exception.__init__(self, message)
        self.fehler = list(fehler or [])     # nur Sways Fehlertexte (ohne den Befehl selbst)


def encode(msg_type, payload=b""):
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    return _HDR.pack(MAGIC, len(payload), msg_type) + payload


def _recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise IpcError("Verbindung zu Sway geschlossen")
        buf += chunk
    return bytes(buf)


def read_message(sock):
    """Liest eine Nachricht. Rückgabe: (typ, objekt)."""
    magic, length, msg_type = _HDR.unpack(_recv_exact(sock, _HDR.size))
    if magic != MAGIC:
        raise IpcError("ungültiger IPC-Header")
    if length > MAX_PAYLOAD:
        raise IpcError("IPC-Nachricht zu groß: %d" % length)
    data = _recv_exact(sock, length) if length else b""
    try:
        return msg_type, json.loads(data.decode("utf-8")) if data else None
    except ValueError as e:
        raise IpcError("ungültiges JSON von Sway: %s" % e)


class SwayIPC:
    def __init__(self, path, timeout=10.0):
        self.path = path
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        self._sock.connect(path)
        self._lock = threading.Lock()

    def close(self):
        try:
            self._sock.close()
        except OSError:
            pass

    def request(self, msg_type, payload=b""):
        with self._lock:
            self._sock.sendall(encode(msg_type, payload))
            rtype, obj = read_message(self._sock)
        if rtype != msg_type:
            raise IpcError("unerwartete Antwort: Typ %d statt %d" % (rtype, msg_type))
        return obj

    def command(self, cmd):
        """Führt einen Sway-Befehl aus. Wirft IpcError, wenn ein Teil fehlschlägt."""
        results = self.request(RUN_COMMAND, cmd)
        errors = [r.get("error", "?") for r in results if not r.get("success")]
        if errors:
            raise IpcError("Sway-Befehl fehlgeschlagen: %s: %s" % (cmd, "; ".join(errors)), errors)
        return results

    def get_tree(self):
        return self.request(GET_TREE)

    def get_outputs(self):
        return self.request(GET_OUTPUTS)

    def get_version(self):
        return self.request(GET_VERSION)

    def subscribe(self, events):
        """Abonniert Ereignisse und liefert (name, objekt) – blockiert, eigene Verbindung nutzen."""
        reply = self.request(SUBSCRIBE, json.dumps(list(events)))
        if not reply or not reply.get("success"):
            raise IpcError("Abonnement abgelehnt")
        self._sock.settimeout(None)
        while True:
            rtype, obj = read_message(self._sock)
            if rtype & EVENT_BIT:
                yield EVENT_NAMES.get(rtype & ~EVENT_BIT, str(rtype & ~EVENT_BIT)), obj


def walk(node):
    """Alle Knoten eines get_tree-Baums (inkl. schwebender)."""
    yield node
    for child in node.get("nodes", []) + node.get("floating_nodes", []):
        for n in walk(child):
            yield n


if __name__ == "__main__":  # kleines Diagnosewerkzeug: python3 -m onehumanity_os.sway_ipc SOCKET BEFEHL
    ipc = SwayIPC(sys.argv[1])
    print(json.dumps(ipc.command(" ".join(sys.argv[2:])), indent=2))
