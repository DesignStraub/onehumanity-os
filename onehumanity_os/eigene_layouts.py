"""Eigene Layouts (E5): speichern, laden, löschen. Datei layouts.json im Zustandsverzeichnis.

Format: {"version": 1, "layouts": {"NAME": [[x, y, b, h], …]}} in Einheiten des 12 × 12-Rasters; per Ziehen
angepasste Aufteilungen (Schritt 9) als {"raster": 48, "felder": [[x, y, b, h], …]} im feinen Raster.
Die Datei wird vor dem Laden vollständig geprüft (Regeln aus layout.pruefe_definition);
eine ungültige Datei wird abgelehnt und als layouts-ungueltig.json beiseitegelegt (nicht überschrieben);
die Meldung steht in state()["fehler"] (Hinweis in der Leiste), nichts wird geladen.
"""
from __future__ import annotations

import json
import os

from . import layout as L
from .core import ApiError, not_found

VERSION = 1
MAX_BYTES = 64 * 1024
DATEI = "layouts.json"
BEISEITE = "layouts-ungueltig.json"


def pruefe_datei(obj):
    """Inhalt von layouts.json -> {name: Definition(raster, [(x, y, w, h)])}. Wirft L.LayoutFehler mit Stelle."""
    if not isinstance(obj, dict) or set(obj) != {"version", "layouts"}:
        raise L.LayoutFehler("genau die Schlüssel version und layouts erwartet")
    if obj["version"] != VERSION or isinstance(obj["version"], bool):
        raise L.LayoutFehler("version: muss %d sein" % VERSION)
    if not isinstance(obj["layouts"], dict) or len(obj["layouts"]) > L.MAX_EIGENE:
        raise L.LayoutFehler("layouts: Objekt mit höchstens %d Einträgen erwartet" % L.MAX_EIGENE)
    out = {}
    for name, rects in obj["layouts"].items():
        try:
            L.pruefe_name(name)
            out[name] = L.pruefe_definition(rects)
        except L.LayoutFehler as e:
            raise L.LayoutFehler("layouts.%s: %s" % (name, e))
    return out


def beschreibung(name):
    rects, raster = L.felder(name), L.raster_von(name)
    return {"name": name, "felder": [list(r) for r in rects], "raster": raster, "luecken": L.luecken(rects, raster),
            "standard": name in L.STANDARD}


class EigeneLayouts:
    def __init__(self, core, state_dir):
        self.core = core
        self.path = os.path.join(state_dir, DATEI)
        self.fehler = None
        self._laden()
        core.eigene_layouts = self
        core.extra_state["eigene_layouts"] = self.state

    def state(self):
        return {"fehler": self.fehler}

    def _laden(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return
        except OSError as e:
            self.fehler = "%s nicht lesbar: %s" % (DATEI, e.strerror)
            return
        with os.fdopen(fd, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
        try:
            if len(raw) > MAX_BYTES:
                raise L.LayoutFehler("Datei zu groß")
            defs = pruefe_datei(json.loads(raw.decode("utf-8")))
        except (ValueError, UnicodeDecodeError) as e:
            self.fehler = "Eigene Layouts nicht geladen: %s ungültig – %s (beiseitegelegt als %s)" % (DATEI, e, BEISEITE)
            try:
                os.replace(self.path, os.path.join(os.path.dirname(self.path), BEISEITE))
            except OSError:
                pass
            return
        with self.core.lock:
            for name, d in defs.items():
                L.registrieren(name, d.felder, d.raster)

    def schreiben(self):
        """Aktuelle eigene Layouts atomar speichern (Aufrufer muss das Lock nicht halten)."""
        with self.core.lock:
            data = {"version": VERSION, "layouts": {n: L.als_json(n) for n in sorted(L.eigene())}}
        raw = json.dumps(data, indent=1, ensure_ascii=False).encode("utf-8")
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
        os.replace(tmp, self.path)

    def speichern(self, name, felder, raster=L.RASTER):
        """felder: Liste von (x, y, b, h) oder Text "x,y,b,h;…" in Einheiten von raster (12 oder 48)."""
        try:
            if isinstance(felder, str):
                felder = L.felder_aus_text(felder)
            with self.core.lock:
                neu = not L.bekannt(name)
                L.registrieren(name, felder, raster)
        except L.LayoutFehler as e:
            raise ApiError(400, "bad_layout", str(e))
        self.schreiben()
        self.fehler = None
        self.core.layouts_geaendert()
        r = beschreibung(name)
        r["neu"] = neu
        return r

    def loeschen(self, name):
        if name in L.STANDARD:
            raise ApiError(409, "standard_layout", "Standard-Layouts lassen sich nicht löschen")
        if not isinstance(name, str) or name not in L.eigene():
            raise not_found("eigenes Layout %r gibt es nicht" % (name,))
        umgestellt = self.core.layout_entfernen(name)
        self.schreiben()
        return {"geloescht": name, "umgestellt": umgestellt}

    def liste(self):
        with self.core.lock:
            namen = L.namen()
            out = [beschreibung(n) for n in namen]
        # raster/min_seite: Standard für neue Layouts; jedes Layout nennt sein eigenes Raster (fein: 48)
        return {"layouts": out, "raster": L.RASTER, "min_seite": L.MIN_SEITE, "max_felder": L.MAX_SLOTS,
                "raster_erlaubt": list(L.RASTER_ERLAUBT), "max_eigene": L.MAX_EIGENE, "fehler": self.fehler}
