"""Favoriten: eine Kachel (URL + optional Feld), ein Desktop-Programm (3i S4) oder ein gespeicherter Arbeitsraum.

Datei: <Zustandsverzeichnis>/favoriten.json, Rechte 0600, atomar geschrieben.
{
  "version": 1,
  "favoriten": [
    {"typ": "kachel", "url": "https://example.org/", "feld": 0, "titel": "example.org"},
    {"typ": "programm", "kennung": "io.mpv.Mpv", "titel": "mpv"},
    {"typ": "raum", "name": "arbeit"}
  ]
}
Die Datei wird bei jedem Zugriff gelesen und gegen das Schema geprüft. Ist sie
ungültig, lehnt der Daemon Lesen und Schreiben mit einer klaren Meldung ab und
lässt die Datei unverändert (kein stilles Überschreiben).
"""
from __future__ import annotations

import json
import os
import threading
import unicodedata

from . import flathub
from . import layout as L
from . import schema
from .core import ApiError, not_found
from .urlcheck import UrlError, check_url

VERSION = 1
MAX_FAVS = 50
MAX_TITLE = 80
MAX_FELD = L.MAX_SLOTS - 1
FILENAME = "favoriten.json"


def _fail(where, msg):
    raise schema.SchemaError("%s: %s" % (where, msg))


def _clean_title(t):
    t = "".join(c for c in t if unicodedata.category(c)[0] != "C")
    return t.strip()[:MAX_TITLE]


def validate(obj, blocked_ports=()):
    schema._keys(obj, "Favoriten", ("version", "favoriten"))
    if not schema._is_int(obj["version"]) or obj["version"] != VERSION:
        _fail("version", "muss %d sein" % VERSION)
    favs = obj["favoriten"]
    if not isinstance(favs, list):
        _fail("favoriten", "Liste erwartet")
    if len(favs) > MAX_FAVS:
        _fail("favoriten", "höchstens %d Einträge" % MAX_FAVS)
    clean = []
    for i, f in enumerate(favs):
        w = "favoriten[%d]" % i
        if not isinstance(f, dict) or f.get("typ") not in ("kachel", "programm", "raum"):
            _fail(w + ".typ", "muss \"kachel\", \"programm\" oder \"raum\" sein")
        if f["typ"] == "kachel":
            schema._keys(f, w, ("typ", "url"), ("feld", "titel"))
            try:
                url = check_url(f["url"], blocked_ports=blocked_ports)
            except UrlError as e:
                _fail(w + ".url", str(e))
            item = {"typ": "kachel", "url": url}
            if "feld" in f:
                if not schema._is_int(f["feld"]) or not 0 <= f["feld"] <= MAX_FELD:
                    _fail(w + ".feld", "ganze Zahl 0..%d erwartet" % MAX_FELD)
                item["feld"] = f["feld"]
            if "titel" in f:
                if not isinstance(f["titel"], str) or len(f["titel"]) > MAX_TITLE:
                    _fail(w + ".titel", "Text bis %d Zeichen erwartet" % MAX_TITLE)
                item["titel"] = _clean_title(f["titel"])
        elif f["typ"] == "programm":
            schema._keys(f, w, ("typ", "kennung"), ("titel",))
            if not flathub.gueltige_kennung(f["kennung"]):
                _fail(w + ".kennung", "ungültige Kennung eines Programms (Flatpak-ID wie org.example.Name)")
            item = {"typ": "programm", "kennung": f["kennung"]}
            if "titel" in f:
                if not isinstance(f["titel"], str) or len(f["titel"]) > MAX_TITLE:
                    _fail(w + ".titel", "Text bis %d Zeichen erwartet" % MAX_TITLE)
                item["titel"] = _clean_title(f["titel"])
        else:
            schema._keys(f, w, ("typ", "name"))
            if not schema.valid_name(f["name"]):
                _fail(w + ".name", "ungültiger Name (A-Z, a-z, 0-9, _ . -, max. 64)")
            item = {"typ": "raum", "name": f["name"]}
        clean.append(item)
    return {"version": VERSION, "favoriten": clean}


def farbe_von(fav):
    """Farbe eines Favoriten für die Leiste: wie die Kachel, die er öffnet (apps.farbe_des_fensters); Arbeitsraum: None."""
    from . import apps
    if fav.get("typ") == "kachel":
        return apps.farbe_des_fensters("web", fav.get("url"))
    if fav.get("typ") == "programm":
        k = fav.get("kennung")
        return apps.farbe_des_fensters("programm", "programm:%s" % k, k)
    return None


class Favorites:
    def __init__(self, directory, blocked_ports=(), on_change=None):
        self.path = os.path.join(directory, FILENAME)
        self.dir = directory
        self.blocked_ports = tuple(blocked_ports)
        self.on_change = on_change or (lambda: None)
        self.lock = threading.Lock()

    # --- Datei ---------------------------------------------------------
    def _read(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return []
        except OSError as e:
            raise ApiError(409, "bad_favorites", "%s nicht lesbar: %s" % (FILENAME, e.strerror))
        with os.fdopen(fd, "rb") as f:
            raw = f.read(schema.MAX_BYTES + 1)
        try:
            return validate(schema.load_json(raw), self.blocked_ports)["favoriten"]
        except schema.SchemaError as e:
            raise ApiError(409, "bad_favorites",
                           "%s ungültig – %s. Die Datei bleibt unverändert; bitte korrigieren oder löschen." % (FILENAME, e))

    def _write(self, favs):
        data = {"version": VERSION, "favoriten": favs}
        validate(data, self.blocked_ports)  # nie etwas Ungültiges schreiben
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"))
        os.replace(tmp, self.path)

    # --- Zugriff -------------------------------------------------------
    def list(self):
        with self.lock:
            return self._read()

    def state(self):
        """Für den Zustand der Shell: nie eine Ausnahme. Jeder Favorit mit der Farbe, die seine Kachel hätte (10.12.,
        PLAN.md 3p: die Leiste zeigt Favoriten als Farbfelder); ein Arbeitsraum ohne (farbe None)."""
        try:
            liste = self.list()
        except ApiError as e:
            return {"liste": [], "fehler": e.message}
        return {"liste": [dict(f, farbe=farbe_von(f)) for f in liste], "fehler": None}

    def get(self, nummer):
        favs = self.list()
        if not 1 <= nummer <= len(favs):
            raise not_found("Favorit %d gibt es nicht (vorhanden: %d)" % (nummer, len(favs)))
        return favs[nummer - 1]

    def _add(self, item):
        with self.lock:
            favs = self._read()
            for i, f in enumerate(favs, 1):
                same = (f["typ"] == item["typ"] == "raum" and f["name"] == item["name"]) or \
                       (f["typ"] == item["typ"] == "kachel" and f["url"] == item["url"]) or \
                       (f["typ"] == item["typ"] == "programm" and f["kennung"] == item["kennung"])
                if same:
                    return {"nummer": i, "favorit": f, "neu": False}
            if len(favs) >= MAX_FAVS:
                raise ApiError(409, "too_many_favorites", "höchstens %d Favoriten" % MAX_FAVS)
            favs.append(item)
            self._write(favs)
        self.on_change()  # erst nach dem Freigeben des eigenen Locks
        return {"nummer": len(favs), "favorit": item, "neu": True}

    def add_tile(self, url, feld=None, titel=None):
        try:
            url = check_url(url, blocked_ports=self.blocked_ports)
        except UrlError as e:
            raise ApiError(400, "bad_url", str(e))
        item = {"typ": "kachel", "url": url}
        if feld is not None:
            item["feld"] = max(0, min(int(feld), MAX_FELD))
        if titel:
            item["titel"] = _clean_title(titel)
        return self._add(item)

    def toggle_tile(self, url, feld=None):
        """Stern der Leiste: Ist die Adresse schon ein Favorit (Kachel), wird er entfernt, sonst gemerkt."""
        try:
            url = check_url(url, blocked_ports=self.blocked_ports)
        except UrlError as e:
            raise ApiError(400, "bad_url", str(e))
        gone = None
        with self.lock:
            favs = self._read()
            for i, f in enumerate(favs, 1):
                if f["typ"] == "kachel" and f["url"] == url:
                    gone = (i, favs.pop(i - 1))
                    self._write(favs)
                    break
        if gone is None:
            return self.add_tile(url, feld=feld)
        self.on_change()  # erst nach dem Freigeben des eigenen Locks
        return {"entfernt": gone[0], "favorit": gone[1]}

    def _programm(self, kennung, titel):
        if not flathub.gueltige_kennung(kennung):
            raise ApiError(400, "bad_params", "ungültige Kennung eines Programms")
        item = {"typ": "programm", "kennung": kennung}
        if titel:
            item["titel"] = _clean_title(titel)
        return item

    def add_programm(self, kennung, titel=None):
        return self._add(self._programm(kennung, titel))

    def toggle_programm(self, kennung, titel=None):
        """Stern der Leiste bei einem Programm (3i S4): gemerkt -> entfernt, sonst gemerkt."""
        item = self._programm(kennung, titel)
        gone = None
        with self.lock:
            favs = self._read()
            for i, f in enumerate(favs, 1):
                if f["typ"] == "programm" and f["kennung"] == kennung:
                    gone = (i, favs.pop(i - 1))
                    self._write(favs)
                    break
        if gone is None:
            return self._add(item)
        self.on_change()
        return {"entfernt": gone[0], "favorit": gone[1]}

    def add_workspace(self, name):
        if not schema.valid_name(name):
            raise ApiError(400, "bad_name", "ungültiger Name (A-Z, a-z, 0-9, _ . -, max. 64)")
        return self._add({"typ": "raum", "name": name})

    def remove(self, nummer):
        with self.lock:
            favs = self._read()
            if not 1 <= nummer <= len(favs):
                raise not_found("Favorit %d gibt es nicht (vorhanden: %d)" % (nummer, len(favs)))
            gone = favs.pop(nummer - 1)
            self._write(favs)
        self.on_change()
        return {"entfernt": nummer, "favorit": gone}
