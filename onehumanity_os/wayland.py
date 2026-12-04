"""Kleinster Wayland-Client in reiner Standardbibliothek (wie sway_ipc.py für die Sway-IPC).

Kann genau das, was One Humanity OS braucht:
- ecken.py: eine durchklickbare Ebene (wlr-layer-shell) mit runden Ecken und Fokusrahmen,
- Tests: einen virtuellen Mauszeiger (wlr-virtual-pointer) für Alt+Ziehen.

Draht-Format (wayland.freedesktop.org, "Wire Format"): je Nachricht Objekt-ID (u32),
dann (Größe << 16 | Opcode) (u32), dann die Argumente, alles in der Byte-Reihenfolge der
Maschine. Zeichenketten und Felder: Länge (u32, bei Text inkl. NUL), Daten auf 4 Byte
aufgefüllt. Datei-Deskriptoren reisen als SCM_RIGHTS neben den Daten.

Die Opcodes stehen fest im Code (nur die verwendeten). Quelle: wayland.xml,
wlr-layer-shell-unstable-v1.xml, wlr-virtual-pointer-unstable-v1.xml.
"""
from __future__ import annotations

import array
import os
import socket
import struct

# wl_display
DISPLAY_SYNC, DISPLAY_GET_REGISTRY = 0, 1
EV_DISPLAY_ERROR, EV_DISPLAY_DELETE_ID = 0, 1
# wl_registry
REGISTRY_BIND = 0
EV_REGISTRY_GLOBAL, EV_REGISTRY_GLOBAL_REMOVE = 0, 1
# wl_callback
EV_CALLBACK_DONE = 0
# wl_compositor
COMPOSITOR_CREATE_SURFACE, COMPOSITOR_CREATE_REGION = 0, 1
# wl_shm / wl_shm_pool / wl_buffer
SHM_CREATE_POOL = 0
POOL_CREATE_BUFFER, POOL_DESTROY = 0, 1
BUFFER_DESTROY = 0
EV_BUFFER_RELEASE = 0
SHM_FORMAT_ARGB8888 = 0
# wl_surface
SURFACE_DESTROY, SURFACE_ATTACH, SURFACE_SET_INPUT_REGION, SURFACE_COMMIT, SURFACE_DAMAGE_BUFFER = 0, 1, 5, 6, 9
# wl_region
REGION_DESTROY = 0
# wl_output
EV_OUTPUT_GEOMETRY, EV_OUTPUT_MODE, EV_OUTPUT_DONE, EV_OUTPUT_SCALE, EV_OUTPUT_NAME = 0, 1, 2, 3, 4
# zwlr_layer_shell_v1 / zwlr_layer_surface_v1
LAYER_SHELL_GET_LAYER_SURFACE = 0
LAYER_TOP = 2
LS_SET_SIZE, LS_SET_ANCHOR, LS_SET_EXCLUSIVE_ZONE, LS_SET_KEYBOARD, LS_ACK_CONFIGURE, LS_DESTROY = 0, 1, 2, 4, 6, 7
EV_LS_CONFIGURE, EV_LS_CLOSED = 0, 1
ANCHOR_ALL = 1 | 2 | 4 | 8
# zwlr_virtual_pointer_manager_v1 / zwlr_virtual_pointer_v1
VPM_CREATE_VIRTUAL_POINTER = 0
VP_MOTION, VP_MOTION_ABSOLUTE, VP_BUTTON, VP_FRAME = 0, 1, 2, 4
BTN_LEFT = 0x110

_HDR = struct.Struct("=II")


class WaylandError(Exception):
    pass


def _pad(n):
    return (n + 3) & ~3


def enc_uint(v):
    return struct.pack("=I", v & 0xFFFFFFFF)


def enc_int(v):
    return struct.pack("=i", v)


def enc_fixed(v):
    return struct.pack("=i", int(round(v * 256)))


def enc_string(s):
    if s is None:
        return enc_uint(0)
    b = s.encode("utf-8") + b"\0"
    return enc_uint(len(b)) + b + b"\0" * (_pad(len(b)) - len(b))


def message(obj, opcode, payload):
    """Eine Nachricht (ohne Datei-Deskriptoren). Reine Funktion, hat Unit-Tests."""
    size = 8 + len(payload)
    if size > 0xFFFF:
        raise ValueError("Nachricht zu groß")
    return _HDR.pack(obj, (size << 16) | opcode) + payload


def split_messages(buf):
    """Puffer -> ([(objekt, opcode, nutzdaten)], rest). Reine Funktion, hat Unit-Tests."""
    out = []
    i = 0
    while len(buf) - i >= 8:
        obj, so = _HDR.unpack_from(buf, i)
        size, op = so >> 16, so & 0xFFFF
        if size < 8:
            raise WaylandError("kaputte Nachricht (Größe %d)" % size)
        if len(buf) - i < size:
            break
        out.append((obj, op, bytes(buf[i + 8:i + size])))
        i += size
    return out, buf[i:]


class Reader:
    """Liest Argumente aus den Nutzdaten eines Ereignisses."""

    def __init__(self, data):
        self.d = data
        self.i = 0

    def uint(self):
        v = struct.unpack_from("=I", self.d, self.i)[0]
        self.i += 4
        return v

    def int(self):
        v = struct.unpack_from("=i", self.d, self.i)[0]
        self.i += 4
        return v

    def string(self):
        n = self.uint()
        if n == 0:
            return None
        s = self.d[self.i:self.i + n - 1].decode("utf-8", "replace")
        self.i += _pad(n)
        return s


class Connection:
    """Verbindung zum Compositor. Handler je Objekt-ID: fn(opcode, Reader)."""

    def __init__(self, path=None):
        if path is None:
            name = os.environ.get("WAYLAND_DISPLAY", "wayland-0")
            path = name if name.startswith("/") else os.path.join(os.environ.get("XDG_RUNTIME_DIR", ""), name)
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self._next = 2
        self.handlers = {}
        self._buf = b""
        self._out = []
        self.globals = {}  # name -> (interface, version)
        self.registry = self.new_id(self._on_registry)
        self.send(1, DISPLAY_GET_REGISTRY, enc_uint(self.registry))
        self.handlers[1] = self._on_display
        self.roundtrip()

    # --- Objekte und Nachrichten ----------------------------------------
    def new_id(self, handler=None):
        i = self._next
        self._next += 1
        if handler is not None:
            self.handlers[i] = handler
        return i

    def send(self, obj, opcode, payload=b"", fds=()):
        data = message(obj, opcode, payload)
        if fds:
            self.sock.sendmsg([data], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, array.array("i", fds))])
        else:
            self.sock.sendall(data)

    def bind(self, interface, version, handler=None):
        """Bindet das erste globale Objekt dieser Schnittstelle (höchstens die gewünschte Version)."""
        for name, (iface, ver) in sorted(self.globals.items()):
            if iface == interface:
                return self.bind_name(name, interface, min(version, ver), handler)
        raise WaylandError("Compositor bietet %s nicht an" % interface)

    def bind_name(self, name, interface, version, handler=None):
        i = self.new_id(handler)
        self.send(self.registry, REGISTRY_BIND, enc_uint(name) + enc_string(interface) + enc_uint(version) + enc_uint(i))
        return i

    def _on_display(self, op, r):
        if op == EV_DISPLAY_ERROR:
            obj, code, msg = r.uint(), r.uint(), r.string()
            raise WaylandError("Protokollfehler an Objekt %d (Code %d): %s" % (obj, code, msg))
        if op == EV_DISPLAY_DELETE_ID:
            self.handlers.pop(r.uint(), None)

    def _on_registry(self, op, r):
        if op == EV_REGISTRY_GLOBAL:
            name, iface, ver = r.uint(), r.string(), r.uint()
            self.globals[name] = (iface, ver)
        elif op == EV_REGISTRY_GLOBAL_REMOVE:
            self.globals.pop(r.uint(), None)

    # --- Ereignisse ----------------------------------------------------
    def fileno(self):
        return self.sock.fileno()

    def read(self):
        """Liest verfügbare Daten und ruft die Handler. False, wenn die Verbindung zu ist."""
        data = self.sock.recv(65536)
        if not data:
            return False
        self._buf += data
        msgs, self._buf = split_messages(self._buf)
        for obj, op, payload in msgs:
            h = self.handlers.get(obj)
            if h is not None:
                h(op, Reader(payload))
        return True

    def roundtrip(self):
        """Wartet, bis der Compositor alles bisher Gesendete verarbeitet hat."""
        done = []
        cb = self.new_id(lambda op, r: done.append(1))
        self.send(1, DISPLAY_SYNC, enc_uint(cb))
        while not done:
            if not self.read():
                raise WaylandError("Verbindung zum Compositor beendet")

    def close(self):
        self.sock.close()


class Output:
    def __init__(self, global_name):
        self.global_name = global_name
        self.id = None
        self.name = None
        self.scale = 1

    def handler(self, op, r):
        if op == EV_OUTPUT_NAME:
            self.name = r.string()
        elif op == EV_OUTPUT_SCALE:
            self.scale = r.int()


def outputs(conn):
    """Bindet alle wl_output (Version 4: liefert den Namen wie Sway, z. B. HEADLESS-1)."""
    out = []
    for name, (iface, ver) in sorted(conn.globals.items()):
        if iface == "wl_output":
            o = Output(name)
            o.id = conn.bind_name(name, "wl_output", min(ver, 4), o.handler)
            out.append(o)
    conn.roundtrip()
    return out
