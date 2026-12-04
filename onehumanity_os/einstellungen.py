"""Einstellungen (F5), Seite des Daemons.

- Systemänderungen (Ton, Helligkeit, WLAN, Energie) gibt der Daemon an den Einstellungs-Dienst weiter
  (einstellungen_dienst.py, root, Unix-Socket). Nur der Daemon spricht mit ihm; die Einstellungs-Kachel
  spricht nur mit dem Daemon.
- Eigene Einstellungen ohne root (Suchmaschine) liegen in einstellungen.json im Zustandsverzeichnis.
"""
from __future__ import annotations

import json
import os
import socket
import threading

from . import suche
from .core import ApiError

DIENST_SOCKET = "/run/onehumanity-os-einstellungen/dienst.sock"
_CODES = {"not_available": 409, "bad_params": 400, "unknown_command": 400, "bad_request": 400,
          "bad_peer": 403, "too_large": 400, "failed": 502}


class Einstellungen:
    def __init__(self, core, state_dir, socket_pfad=DIENST_SOCKET, timeout=35.0):
        self.core = core
        self.pfad = os.path.join(state_dir, "einstellungen.json")
        self.socket_pfad = socket_pfad
        self.timeout = timeout
        self._lock = threading.Lock()
        self.suchmaschine = suche.STANDARD_SUCHMASCHINE
        self.fehler = None
        self._laden()

    def _laden(self):
        try:
            fd = os.open(self.pfad, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return
        except OSError as e:
            self.fehler = "einstellungen.json nicht lesbar: %s" % e.strerror
            return
        with os.fdopen(fd, "rb") as f:
            raw = f.read(4096)
        try:
            obj = json.loads(raw.decode("utf-8"))
            if not isinstance(obj, dict) or set(obj) - {"suchmaschine"}:
                raise ValueError("unbekannte Schlüssel")
            if obj.get("suchmaschine", self.suchmaschine) not in suche.SUCHMASCHINEN:
                raise ValueError("unbekannte Suchmaschine")
            self.suchmaschine = obj.get("suchmaschine", self.suchmaschine)
        except (ValueError, UnicodeDecodeError) as e:
            self.fehler = "einstellungen.json ungültig – %s" % e

    def _schreiben(self):
        data = json.dumps({"suchmaschine": self.suchmaschine}).encode("utf-8")
        tmp = self.pfad + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, self.pfad)

    def suchmaschine_setzen(self, name):
        if name not in suche.SUCHMASCHINEN:
            raise ApiError(400, "bad_params", "unbekannte Suchmaschine")
        with self._lock:
            self.suchmaschine = name
            self._schreiben()
        self.core.notify()
        return {"suchmaschine": name}

    # --- Einstellungs-Dienst --------------------------------------------------
    def dienst(self, befehl, args=None):
        """Ein Befehl an den root-Dienst. Fehler werden zu ApiError (der Dienst prüft selbst noch einmal)."""
        anfrage = json.dumps({"befehl": befehl, "args": args or {}}).encode("utf-8") + b"\n"
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        try:
            s.connect(self.socket_pfad)
            s.sendall(anfrage)
            buf = b""
            while not buf.endswith(b"\n") and len(buf) < 256 * 1024:
                teil = s.recv(65536)
                if not teil:
                    break
                buf += teil
        except OSError:
            raise ApiError(503, "service_unavailable", "Einstellungs-Dienst nicht erreichbar")
        finally:
            s.close()
        try:
            antwort = json.loads(buf.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(502, "bad_service_reply", "ungültige Antwort des Einstellungs-Dienstes")
        if not antwort.get("ok"):
            code = str(antwort.get("code", "failed"))
            raise ApiError(_CODES.get(code, 502), code, str(antwort.get("meldung", "Fehler"))[:300])
        return antwort.get("ergebnis")

    def zustand(self):
        """Für die Einstellungs-Kachel: Gerätewerte (soweit der Dienst erreichbar ist) und Suchmaschine."""
        try:
            geraete = self.dienst("status")
            erreichbar = True
        except ApiError as e:
            geraete, erreichbar = {}, e.message
        return {"dienst": erreichbar is True, "dienst_meldung": None if erreichbar is True else erreichbar,
                "geraete": geraete, "suchmaschine": self.suchmaschine,
                "suchmaschinen": [{"name": k, "titel": v[0]} for k, v in suche.SUCHMASCHINEN.items()]}
