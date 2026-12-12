"""Arbeitsräume speichern und laden (im MVP lokal als JSON-Datei)."""
from __future__ import annotations

import json
import os

from . import layout as L
from . import schema
from .core import ApiError, not_found


def _kachel(t):
    """Kachel aus dem Zustand -> Eintrag im Arbeitsraum: url (Web), art (System-Kachel), app (installierte App) oder
    programm (Desktop-Programm, 3i S4)."""
    art = t.get("art", "web")
    if art == "app":
        return {"app": t["app"]}
    if art == "programm":
        return {"programm": t["programm"]}
    if art != "web":
        return {"art": art}
    return {"url": t.get("current_url") or t["url"]}


class Workspaces:
    def __init__(self, core, directory):
        self.core = core
        self.dir = directory

    def _path(self, name):
        if not schema.valid_name(name):
            raise ApiError(400, "bad_name", "ungültiger Name (A-Z, a-z, 0-9, _ . -, max. 64)")
        return os.path.join(self.dir, name + ".json")

    def export(self):
        # Unter dem Lock des Kerns: Eigene Ansichten vergisst das Layout-Modul, sobald keine Ausgabe sie mehr zeigt
        with self.core.lock:
            snap = self.core.snapshot()
            eigene = L.eigene()
            defs = {o["layout"]: L.als_json(o["layout"]) for o in snap["outputs"] if o["layout"] in eigene}
            # Eigene Ansichten (Felder geteilt, PLAN.md 3z) wie eigene Layouts unter "Ansicht-N": So lesen auch ältere
            # Versionen die Datei (load_workspace macht wieder Ansichten ohne Namen daraus)
            namen, i = {}, 0
            for o in snap["outputs"]:
                if L.ist_ansicht(o["layout"]) and o["layout"] not in namen:
                    while L.datei_name(i) in defs:     # ein eigenes Layout heißt schon so
                        i += 1
                    namen[o["layout"]] = L.datei_name(i)
                    defs[namen[o["layout"]]] = L.als_json(o["layout"])
        out = {
            "version": schema.VERSION,
            "outputs": [{
                "name": o["name"],
                "layout": namen.get(o["layout"], o["layout"]),
                # Eine Ansicht (geöffnete Datei, 7.12.) gehört nicht in den Arbeitsraum: Sie lebt nur mit ihrer Kachel.
                "tiles": [_kachel(t) | {"slot": t["stored_slot"]} for t in o["tiles"] if t.get("art") != "ansicht"],
            } for o in snap["outputs"]],
        }
        if defs:
            out["layouts"] = defs   # eigene Layouts mitnehmen: der Arbeitsraum bleibt ohne layouts.json ladbar
        return out

    def load(self, obj):
        try:
            ws = schema.validate(obj, blocked_ports=(self.core.api_port,))
        except schema.SchemaError as e:
            raise ApiError(400, "bad_workspace", "Arbeitsraum ungültig – %s" % e)
        return self.core.load_workspace(ws)

    def save(self, name):
        path = self._path(name)
        data = json.dumps(self.export(), indent=2, ensure_ascii=False).encode("utf-8")
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        with self.core.lock:
            self.core.raum = name
        self.core.notify()
        return {"saved": name}

    def load_check(self, name):
        """Prüft, ob ein gespeicherter Arbeitsraum existiert (ohne ihn zu laden)."""
        if not os.path.isfile(self._path(name)):
            raise not_found("Arbeitsraum %r gibt es nicht" % name)

    def load_saved(self, name):
        path = self._path(name)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            raise not_found("Arbeitsraum %r gibt es nicht" % name)
        except OSError as e:
            raise ApiError(400, "bad_workspace", "Datei nicht lesbar: %s" % e.strerror)
        with os.fdopen(fd, "rb") as f:
            raw = f.read(schema.MAX_BYTES + 1)
        try:
            ws = schema.parse(raw, blocked_ports=(self.core.api_port,))
        except schema.SchemaError as e:
            raise ApiError(400, "bad_workspace", "Arbeitsraum %r ungültig – %s" % (name, e))
        r = self.core.load_workspace(ws)
        with self.core.lock:
            self.core.raum = name
        self.core.notify()
        return r

    def list(self):
        try:
            names = os.listdir(self.dir)
        except FileNotFoundError:
            return []
        return sorted(n[:-5] for n in names if n.endswith(".json") and schema.valid_name(n[:-5]))
