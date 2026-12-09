#!/usr/bin/env python3
"""Sonde für die Portale (VM-Tests 3i S3): läuft IN der Sandbox eines Programms (python3 der Laufzeit, nur
Standardbibliothek) und ruft dort den Dateidialog über org.freedesktop.portal.FileChooser auf, wie es ein Programm tut.

Ein eigener kleiner D-Bus-Client, weil xdg-desktop-portal eine Anfrage schließt, sobald ihr Aufrufer vom Bus geht: Mit
`gdbus call` verschwände der Dialog sofort wieder. Die Sonde bleibt verbunden, bis die Antwort (Request.Response) da ist,
und schreibt je Schritt eine JSON-Zeile auf stdout.

Aufruf: python3 - '{"methode": "OpenFile", "titel": "…", "warten": 120}' < portal_sonde.py
"""
import json
import os
import socket
import struct
import sys
import time

AUSRICHTUNG = {"y": 1, "b": 4, "n": 2, "q": 2, "i": 4, "u": 4, "x": 8, "t": 8, "d": 8, "h": 4, "s": 4, "o": 4,
               "g": 1, "v": 1, "a": 4, "(": 8, "{": 8}
ZAHLEN = {"n": "<h", "q": "<H", "i": "<i", "u": "<I", "x": "<q", "t": "<Q", "d": "<d", "h": "<I"}


def _ende(sig, i):
    """Index hinter dem vollständigen Typ, der bei sig[i] beginnt."""
    c = sig[i]
    if c == "a":
        return _ende(sig, i + 1)
    if c in "({":
        zu, j = (")" if c == "(" else "}"), i + 1
        while sig[j] != zu:
            j = _ende(sig, j)
        return j + 1
    return i + 1


def typen(sig):
    r, i = [], 0
    while i < len(sig):
        j = _ende(sig, i)
        r.append(sig[i:j])
        i = j
    return r


def _auffuellen(puffer, n):
    puffer.extend(b"\0" * ((-len(puffer)) % n))


def packen(puffer, t, wert):
    c = t[0]
    _auffuellen(puffer, AUSRICHTUNG[c])
    if c == "y":
        puffer.append(wert)
    elif c == "b":
        puffer.extend(struct.pack("<I", 1 if wert else 0))
    elif c in ZAHLEN:
        puffer.extend(struct.pack(ZAHLEN[c], wert))
    elif c in "so":
        b = wert.encode()
        puffer.extend(struct.pack("<I", len(b)) + b + b"\0")
    elif c == "g":
        b = wert.encode()
        puffer.extend(bytes([len(b)]) + b + b"\0")
    elif c == "v":
        sig, w = wert
        packen(puffer, "g", sig)
        packen(puffer, sig, w)
    elif c == "(":
        for tt, w in zip(typen(t[1:-1]), wert):
            packen(puffer, tt, w)
    elif c == "a":
        et = t[1:]
        stelle = len(puffer)
        puffer.extend(b"\0\0\0\0")
        _auffuellen(puffer, AUSRICHTUNG[et[0]])
        anfang = len(puffer)
        if et == "y":
            puffer.extend(bytes(wert))
        elif et[0] == "{":
            kt, wt = typen(et[1:-1])
            for k, w in (wert.items() if isinstance(wert, dict) else wert):
                _auffuellen(puffer, 8)
                packen(puffer, kt, k)
                packen(puffer, wt, w)
        else:
            for w in wert:
                packen(puffer, et, w)
        struct.pack_into("<I", puffer, stelle, len(puffer) - anfang)
    else:
        raise ValueError("Typ %r" % t)


def entpacken(daten, pos, t):
    c = t[0]
    pos += (-pos) % AUSRICHTUNG[c]
    if c == "y":
        return daten[pos], pos + 1
    if c == "b":
        return struct.unpack_from("<I", daten, pos)[0] != 0, pos + 4
    if c in ZAHLEN:
        return struct.unpack_from(ZAHLEN[c], daten, pos)[0], pos + struct.calcsize(ZAHLEN[c])
    if c in "so":
        n = struct.unpack_from("<I", daten, pos)[0]
        return daten[pos + 4:pos + 4 + n].decode("utf-8", "replace"), pos + 5 + n
    if c == "g":
        n = daten[pos]
        return daten[pos + 1:pos + 1 + n].decode(), pos + 2 + n
    if c == "v":
        sig, pos = entpacken(daten, pos, "g")
        w, pos = entpacken(daten, pos, sig)
        return [sig, w], pos
    if c == "(":
        r = []
        for tt in typen(t[1:-1]):
            w, pos = entpacken(daten, pos, tt)
            r.append(w)
        return r, pos
    if c == "a":
        n = struct.unpack_from("<I", daten, pos)[0]
        et = t[1:]
        pos += 4
        pos += (-pos) % AUSRICHTUNG[et[0]]
        ende = pos + n
        if et == "y":
            return bytes(daten[pos:ende]), ende
        if et[0] == "{":
            kt, wt = typen(et[1:-1])
            d = {}
            while pos < ende:
                pos += (-pos) % 8
                k, pos = entpacken(daten, pos, kt)
                d[k], pos = entpacken(daten, pos, wt)
            return d, pos
        r = []
        while pos < ende:
            w, pos = entpacken(daten, pos, et)
            r.append(w)
        return r, pos
    raise ValueError("Typ %r" % t)


class Bus:
    def __init__(self, adresse):
        teile = dict(kv.split("=", 1) for kv in adresse.split(":", 1)[1].split(","))
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(teile["path"] if "path" in teile else "\0" + teile["abstract"])
        self.s.sendall(b"\0AUTH EXTERNAL " + str(os.getuid()).encode().hex().encode() + b"\r\n")
        zeile = b""
        while not zeile.endswith(b"\r\n"):
            c = self.s.recv(1)
            if not c:
                raise EOFError("Bus trennt beim Anmelden")
            zeile += c
        if not zeile.startswith(b"OK"):
            raise RuntimeError("Anmeldung abgelehnt: %r" % zeile)
        self.s.sendall(b"BEGIN\r\n")
        self.nummer = 0
        self.signale = []
        self.name = self.rufen("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "Hello")[0]

    def _genau(self, n):
        b = b""
        while len(b) < n:
            c = self.s.recv(n - len(b))
            if not c:
                raise EOFError("Bus getrennt")
            b += c
        return b

    def senden(self, art, felder, sig="", werte=()):
        self.nummer += 1
        inhalt = bytearray()
        for t, w in zip(typen(sig), werte):
            packen(inhalt, t, w)
        kopf = bytearray(b"l" + bytes([art, 0, 1]))
        kopf.extend(struct.pack("<II", len(inhalt), self.nummer))
        f = [[code, [s, w]] for code, s, w in felder]
        if sig:
            f.append([8, ["g", sig]])
        packen(kopf, "a(yv)", f)
        _auffuellen(kopf, 8)
        self.s.sendall(bytes(kopf) + bytes(inhalt))
        return self.nummer

    def lesen(self):
        kopf = self._genau(16)
        if kopf[0:1] != b"l":
            raise RuntimeError("nur little endian")
        art = kopf[1]
        laenge, _, flaenge = struct.unpack_from("<III", kopf, 4)
        daten = kopf + self._genau(flaenge + (-(16 + flaenge)) % 8 + laenge)
        felder, pos = entpacken(daten, 12, "a(yv)")
        f = {code: w for code, (_, w) in felder}
        pos += (-pos) % 8
        werte = []
        for t in typen(f.get(8, "")):
            w, pos = entpacken(daten, pos, t)
            werte.append(w)
        return art, f, werte

    def rufen(self, ziel, pfad, schnittstelle, methode, sig="", werte=()):
        nr = self.senden(1, [(1, "o", pfad), (2, "s", schnittstelle), (3, "s", methode), (6, "s", ziel)], sig, werte)
        while True:
            art, f, w = self.lesen()
            if art in (2, 3) and f.get(5) == nr:
                if art == 3:
                    raise RuntimeError("%s: %s" % (f.get(4), w))
                return w
            if art == 4:
                self.signale.append((f, w))


def ausgeben(**kw):
    print(json.dumps(kw, ensure_ascii=False), flush=True)


def main():
    auftrag = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    adresse = os.environ.get("DBUS_SESSION_BUS_ADDRESS")
    if not adresse:
        ausgeben(fehler="kein DBUS_SESSION_BUS_ADDRESS in der Sandbox")
        return 2
    try:
        bus = Bus(adresse)
    except Exception as e:      # noqa: BLE001 – Sonde: jeden Fehler als Zeile melden
        ausgeben(fehler="Bus: %s" % e)
        return 2
    ausgeben(verbunden=bus.name, adresse=adresse)
    bus.rufen("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "AddMatch", "s",
              ["type='signal',interface='org.freedesktop.portal.Request',member='Response'"])
    optionen = {"handle_token": ["s", "sonde%d" % os.getpid()]}
    if auftrag.get("ordner"):
        optionen["current_folder"] = ["ay", auftrag["ordner"].encode() + b"\0"]
    if auftrag.get("name"):
        optionen["current_name"] = ["s", auftrag["name"]]
    try:
        handle = bus.rufen("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                           "org.freedesktop.portal.FileChooser", auftrag.get("methode", "OpenFile"), "ssa{sv}",
                           [auftrag.get("eltern", ""), auftrag.get("titel", "Sonde"), optionen])[0]
    except Exception as e:      # noqa: BLE001
        ausgeben(fehler="Aufruf: %s" % e)
        return 3
    ausgeben(handle=handle)
    bus.s.settimeout(float(auftrag.get("warten", 120)))
    ende = time.time() + float(auftrag.get("warten", 120))
    while time.time() < ende:
        if bus.signale:
            f, w = bus.signale.pop(0)
        else:
            try:
                art, f, w = bus.lesen()
            except socket.timeout:
                break
            if art != 4:
                continue
        if f.get(3) == "Response" and f.get(1) == handle:
            code, ergebnis = w
            ausgeben(antwort=code, uris=(ergebnis.get("uris") or ["as", []])[1],
                     schluessel=sorted(ergebnis))
            return 0
    ausgeben(fehler="keine Antwort in %ss" % auftrag.get("warten", 120))
    return 4


if __name__ == "__main__":
    sys.exit(main())
