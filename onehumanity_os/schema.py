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
Arbeitsraum nutzt; per Ziehen angepasste als {"raster": 48, "felder": [[x, y, b, h], …]} (feines Raster).
Geprüft mit denselben Regeln wie im Editor (layout.pruefe_definition).
Eine Kachel hat genau eins von "url" (Web-Kachel), "art" (System-Kachel: vorlage, dateien, einstellungen,
notizen, rechner, store, inbox), "app" (installierte App, Kennung wie oneapp://<kennung>/; fehlt sie beim Laden, bleibt die
Kachel weg) und "programm" (Desktop-Programm, Flatpak-ID, 3i S4; fehlt es oder ist die Option aus, bleibt sie weg). "slot" ist die Position der Kachel: Passen alle auf einen Desktop, ist es
das Feld; sonst die Reihenfolge, aus der die Desktops entstehen (layout.seiten).
Unbekannte Schlüssel, doppelte Schlüssel, falsche Typen und zu große Dateien
werden mit einer Meldung abgelehnt, die die Stelle nennt.
"""
from __future__ import annotations

import json
import re

from . import flathub
from . import layout as L
from .urlcheck import UrlError, check_url, gueltige_kennung

# Arten der System-Kacheln (= core.SYSTEM_ARTEN; hier ohne Import, das Schema bleibt unabhängig)
SYSTEM_ARTEN = ("vorlage", "dateien", "einstellungen", "notizen", "rechner", "store", "inbox")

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
                defs[name] = L.pruefe_definition(rects)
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
        tiles = []
        for j, t in enumerate(o["tiles"]):
            tw = "%s.tiles[%d]" % (w, j)
            if isinstance(t, dict) and "app" in t:
                _keys(t, tw, ("app", "slot"))
                if not gueltige_kennung(t["app"]):
                    _fail(tw + ".app", "ungültige App-Kennung (a-z, 0-9, -, max. 63)")
                eintrag = {"app": t["app"]}
            elif isinstance(t, dict) and "programm" in t:
                _keys(t, tw, ("programm", "slot"))
                if not flathub.gueltige_kennung(t["programm"]):
                    _fail(tw + ".programm", "ungültige Kennung eines Programms (Flatpak-ID wie org.example.Name)")
                eintrag = {"programm": t["programm"]}
            elif isinstance(t, dict) and "art" in t:
                _keys(t, tw, ("art", "slot"))
                if t["art"] not in SYSTEM_ARTEN:
                    _fail(tw + ".art", "nur %s erlaubt" % ", ".join('"%s"' % a for a in SYSTEM_ARTEN))
                eintrag = {"art": t["art"]}
            else:
                _keys(t, tw, ("url", "slot"))
                try:
                    eintrag = {"url": check_url(t["url"], blocked_ports=blocked_ports)}
                except UrlError as e:
                    _fail(tw + ".url", str(e))
            # slot = Position in der Reihenfolge (mehr Kacheln als Felder ergeben weitere Desktops)
            if not _is_int(t["slot"]) or not 0 <= t["slot"] < MAX_TILES:
                _fail(tw + ".slot", "ganze Zahl 0..%d erwartet (Position)" % (MAX_TILES - 1))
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
