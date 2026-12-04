"""Schema-Prüfung für Arbeitsraum-JSON. Nur Standardbibliothek.

Format (Version 1):
{
  "version": 1,
  "outputs": [
    {"name": "HEADLESS-1", "layout": "halves",
     "tiles": [{"url": "https://example.org/", "slot": 0},
               {"art": "vorlage", "slot": 1}]}
  ]
}
Optional "layouts": {"NAME": [[x, y, b, h], …]} – eigene Layouts (E5, Raster 12 × 12), die der
Arbeitsraum nutzt; geprüft mit denselben Regeln wie im Editor.
Eine Kachel hat entweder "url" (Web-Kachel) oder "art": "vorlage" (Vorlagen-Kachel, E4) bzw. "dateien"
(Dateien-Kachel, F6) – nie beides.
Unbekannte Schlüssel, doppelte Schlüssel, falsche Typen und zu große Dateien
werden mit einer Meldung abgelehnt, die die Stelle nennt.
"""
from __future__ import annotations

import json
import re

from . import layout as L
from .urlcheck import UrlError, check_url

VERSION = 1
MAX_BYTES = 64 * 1024
MAX_OUTPUTS = 8
MAX_TILES = 16
NAME_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}$")


class SchemaError(ValueError):
    pass


def _fail(where, msg):
    raise SchemaError("%s: %s" % (where, msg))


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _keys(obj, where, required, optional=()):
    if not isinstance(obj, dict):
        _fail(where, "Objekt erwartet")
    extra = set(obj) - set(required) - set(optional)
    if extra:
        _fail(where, "unbekannte Schlüssel: %s" % ", ".join(sorted(map(str, extra))))
    missing = set(required) - set(obj)
    if missing:
        _fail(where, "fehlende Schlüssel: %s" % ", ".join(sorted(missing)))


def valid_name(name):
    return isinstance(name, str) and bool(NAME_RE.match(name))


def validate(obj, blocked_ports=()):
    """Prüft ein bereits geparstes Objekt. Gibt eine bereinigte Kopie zurück."""
    _keys(obj, "Arbeitsraum", ("version", "outputs"), ("layouts",))
    if not _is_int(obj["version"]) or obj["version"] != VERSION:
        _fail("version", "muss %d sein" % VERSION)
    defs = {}
    if "layouts" in obj:
        if not isinstance(obj["layouts"], dict) or len(obj["layouts"]) > MAX_OUTPUTS:
            _fail("layouts", "Objekt mit höchstens %d Einträgen erwartet" % MAX_OUTPUTS)
        for name, rects in obj["layouts"].items():
            try:
                L.pruefe_name(name)
                defs[name] = L.pruefe_felder(rects)
            except L.LayoutFehler as e:
                _fail("layouts.%s" % name, str(e))
    outs = obj["outputs"]
    if not isinstance(outs, list):
        _fail("outputs", "Liste erwartet")
    if not 1 <= len(outs) <= MAX_OUTPUTS:
        _fail("outputs", "1 bis %d Ausgaben erlaubt" % MAX_OUTPUTS)
    seen = set()
    total = 0
    clean = []
    for i, o in enumerate(outs):
        w = "outputs[%d]" % i
        _keys(o, w, ("name", "layout", "tiles"))
        if not valid_name(o["name"]):
            _fail(w + ".name", "ungültiger Name (A-Z, a-z, 0-9, _ . -, max. 64)")
        if o["name"] in seen:
            _fail(w + ".name", "doppelt: %s" % o["name"])
        seen.add(o["name"])
        if not isinstance(o["layout"], str) or not (o["layout"] in defs or L.bekannt(o["layout"])):
            _fail(w + ".layout", "unbekannt – eines von %s oder unter \"layouts\" beschrieben"
                  % ", ".join(L.LAYOUT_NAMES))
        if not isinstance(o["tiles"], list):
            _fail(w + ".tiles", "Liste erwartet")
        n = len(defs[o["layout"]]) if o["layout"] in defs else L.slot_count(o["layout"])
        tiles = []
        for j, t in enumerate(o["tiles"]):
            tw = "%s.tiles[%d]" % (w, j)
            if isinstance(t, dict) and "art" in t:
                _keys(t, tw, ("art", "slot"))
                if t["art"] not in ("vorlage", "dateien", "einstellungen"):
                    _fail(tw + ".art", "nur \"vorlage\", \"dateien\" oder \"einstellungen\" erlaubt")
                eintrag = {"art": t["art"]}
            else:
                _keys(t, tw, ("url", "slot"))
                try:
                    eintrag = {"url": check_url(t["url"], blocked_ports=blocked_ports)}
                except UrlError as e:
                    _fail(tw + ".url", str(e))
            if not _is_int(t["slot"]) or not 0 <= t["slot"] < n:
                _fail(tw + ".slot", "ganze Zahl 0..%d erwartet (Layout %s)" % (n - 1, o["layout"]))
            eintrag["slot"] = t["slot"]
            tiles.append(eintrag)
        total += len(tiles)
        if total > MAX_TILES:
            _fail("outputs", "höchstens %d Kacheln insgesamt" % MAX_TILES)
        clean.append({"name": o["name"], "layout": o["layout"], "tiles": tiles})
    out = {"version": VERSION, "outputs": clean}
    benutzt = {o["layout"] for o in clean}
    defs = {n: r for n, r in defs.items() if n in benutzt}
    if defs:
        out["layouts"] = defs
    return out


def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise SchemaError("doppelter Schlüssel: %s" % k)
        out[k] = v
    return out


def parse(raw, blocked_ports=()):
    """Prüft Datei-Inhalt (bytes): Größe, UTF-8, JSON, Schema."""
    return validate(load_json(raw), blocked_ports=blocked_ports)


def load_json(raw):
    """Größe, UTF-8, JSON ohne doppelte Schlüssel. Für alle Zustandsdateien."""
    if not isinstance(raw, (bytes, bytearray)):
        raise SchemaError("Datei: Bytes erwartet")
    if len(raw) > MAX_BYTES:
        raise SchemaError("Datei: zu groß (max. %d Byte)" % MAX_BYTES)
    try:
        text = bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        raise SchemaError("Datei: kein gültiges UTF-8")
    try:
        obj = json.loads(text, object_pairs_hook=_no_duplicates)
    except SchemaError:
        raise
    except ValueError as e:
        raise SchemaError("Datei: ungültiges JSON (%s)" % e)
    return obj
