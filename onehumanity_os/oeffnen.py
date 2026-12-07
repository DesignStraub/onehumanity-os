"""Standard-Öffner (PLAN.md 3l, Vorschlag 4): womit sich welcher Typ von Datei öffnet.

Typen wie in Dateien (dateien.TYPEN, apppaket.OEFFNET_TYPEN). Eingebaut ist die Ansicht für Bilder, Text und PDF (ansicht.TYPEN). Apps
geben im Manifest an, welche Typen sie öffnen ("oeffnet", apppaket); in Einstellungen → Dateien wählt man je Typ.
Eine App bekommt eine Datei nur, wenn man sie dort selbst gewählt hat – nie von selbst, auch nicht als einzige App
für einen Typ: Sie darf Daten an ihre Domains schicken.

Gespeichert in oeffnen-mit.json: {"version": 1, "wahl": {"<typ>": "ansicht" | "app:<kennung>"}} (0600, atomar).
Eine Wahl, die gerade nicht geht (App entfernt, öffnet den Typ nicht mehr), gilt nicht: dann die Ansicht, wenn
sie den Typ kann, sonst nichts. Sie bleibt gespeichert (kommt dieselbe App wieder, gilt sie wieder), bis man für
irgendeinen Typ neu wählt: Dann fallen Einträge nicht mehr installierter Apps weg.
"""
from __future__ import annotations

import json
import logging
import os
import threading

from . import ansicht
from .apppaket import OEFFNET_TYPEN
from .core import ApiError
from .urlcheck import gueltige_kennung

log = logging.getLogger(__name__)

DATEI = "oeffnen-mit.json"
VERSION = 1
ANSICHT = "ansicht"
APP = "app:"
TYPEN = OEFFNET_TYPEN          # wie dateien.TYPEN (Test), in dieser Reihenfolge in den Einstellungen
# Für Meldungen des Daemons (die Seiten übersetzen selbst)
TITEL = {"bild": "Bilder", "pdf": "PDFs", "text": "Textdateien", "audio": "Audiodateien", "video": "Videos",
         "archiv": "Archive", "dokument": "Dokumente"}
MAX_DATEI = 4096


def moeglich(typ, apps):
    """Womit sich ein Typ öffnen lässt: [(wert, titel)] – die Ansicht (titel None: zeigt die Seite übersetzt), dann
    jede App, die den Typ öffnet (titel: ihr Name aus dem Manifest, nur als Text zeigen)."""
    opts = [(ANSICHT, None)] if typ in ansicht.TYPEN else []
    for a in apps:
        if typ in (a.get("oeffnet") or ()):
            opts.append((APP + a["name"], a["titel"]))
    return opts


def wirksam(typ, wahl, apps):
    """Der Öffner, der gerade gilt: "ansicht", "app:<kennung>" oder None (lässt sich nicht öffnen)."""
    werte = [w for w, _t in moeglich(typ, apps)]
    w = wahl.get(typ)
    if w in werte:
        return w
    return ANSICHT if ANSICHT in werte else None


def pruefe(obj):
    """Inhalt von oeffnen-mit.json prüfen: geprüftes dict {typ: wert}; wirft ValueError."""
    if not isinstance(obj, dict) or set(obj) != {"version", "wahl"} or type(obj["version"]) is not int \
            or obj["version"] != VERSION:
        raise ValueError("unbekanntes Format")
    wahl = obj["wahl"]
    if not isinstance(wahl, dict):
        raise ValueError("wahl: Objekt erwartet")
    for t, w in wahl.items():
        if t not in TYPEN:
            raise ValueError("unbekannter Typ")
        if not isinstance(w, str) or not (w == ANSICHT or (w.startswith(APP) and gueltige_kennung(w[len(APP):]))):
            raise ValueError("ungültige Wahl")
    return dict(wahl)


class OeffnenMit:
    def __init__(self, state_dir, apps=None):
        self.pfad = os.path.join(state_dir, DATEI)
        self.apps = apps                 # meine_apps.InstallierteApps (setzt __main__) oder None
        self.lock = threading.Lock()
        self._wahl = self._laden()

    def _laden(self):
        try:
            fd = os.open(self.pfad, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return {}
        except OSError as e:
            log.error("%s nicht lesbar: %s", DATEI, e)
            return {}
        try:
            with os.fdopen(fd, "rb") as f:
                raw = f.read(MAX_DATEI + 1)
            if len(raw) > MAX_DATEI:
                raise ValueError("zu groß")
            return pruefe(json.loads(raw.decode("utf-8")))
        except (ValueError, UnicodeDecodeError) as e:
            log.error("%s ungültig, Standard gilt: %s", DATEI, e)
            return {}

    def _schreiben(self, wahl):
        raw = json.dumps({"version": VERSION, "wahl": wahl}, ensure_ascii=False).encode("utf-8")
        tmp = self.pfad + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.pfad)

    def _apps(self):
        if self.apps is None:
            return []
        return self.apps.liste()

    def optionen(self):
        """Für Einstellungen → Dateien: je Typ die Wahl, die gilt, und was es zur Wahl gibt."""
        apps = self._apps()
        with self.lock:
            wahl = dict(self._wahl)
        return [{"typ": t, "wahl": wirksam(t, wahl, apps),
                 "optionen": [{"wert": w, "titel": ti} for w, ti in moeglich(t, apps)]} for t in TYPEN]

    def oeffner(self, typ):
        apps = self._apps()
        with self.lock:
            wahl = dict(self._wahl)
        return wirksam(typ, wahl, apps)

    def apps_fuer(self, typ):
        """Titel der Apps, die diesen Typ öffnen könnten (für die Meldung, wenn keine gewählt ist)."""
        return [ti for w, ti in moeglich(typ, self._apps()) if w != ANSICHT]

    def setzen(self, typ, wert):
        """Wahl für einen Typ; wert "" = Standard (Ansicht, wenn sie den Typ kann, sonst nichts)."""
        if typ not in TYPEN:
            raise ApiError(400, "bad_params", "unbekannter Typ")
        apps = self._apps()
        if wert and wert not in [w for w, _t in moeglich(typ, apps)]:
            raise ApiError(400, "bad_params", "Damit lässt sich dieser Typ nicht öffnen")
        installiert = {a["name"] for a in apps}
        with self.lock:
            neu = {t: w for t, w in self._wahl.items() if w == ANSICHT or w[len(APP):] in installiert}
            if wert:
                neu[typ] = wert
            else:
                neu.pop(typ, None)
            try:
                self._schreiben(neu)
            except OSError as e:
                raise ApiError(500, "write_failed", "%s nicht gespeichert: %s" % (DATEI, e.strerror or e))
            self._wahl = neu
        log.info("Öffnen mit: %s -> %s", typ, wert or "Standard")
        return {"typ": typ, "wahl": wirksam(typ, neu, apps)}
