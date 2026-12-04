"""Befehlsmodell: jede Aktion ist ein Befehl mit Namen und Parametern.

Tastatur (Sway -> onectl), Shell und später Sprache lösen dieselben Befehle aus.
Die Registry kennt Name, Beschreibung, Parameter-Schema und Funktion. Jeder Aufruf
wird gegen das Schema geprüft, bevor die Funktion läuft.

Parameter-Typen:
  text   Zeichenkette, ohne Steuerzeichen, höchstens max_len Zeichen
  zahl   ganze Zahl (kein bool) im Bereich [min, max]
  wahl   eine von mehreren festen Zeichenketten
"""
from __future__ import annotations

import re
import unicodedata

from . import layout as L
from . import suche
from .core import ApiError

NAME_RE = re.compile(r"^[a-z]+\.[a-z]+$")
TYPES = ("text", "zahl", "wahl")


def unknown_command(name):
    return ApiError(404, "unknown_command", "Unbekannter Befehl %r. Liste: GET /api/befehle" % (name,))


def bad_params(msg):
    return ApiError(400, "bad_params", msg)


class Param:
    def __init__(self, name, typ, beschreibung, pflicht=True, werte=None, min=None, max=None, max_len=256,
                 zeilen=False):
        if typ not in TYPES:
            raise ValueError("unbekannter Typ %r" % typ)
        if typ == "wahl" and not werte:
            raise ValueError("wahl braucht werte")
        self.name = name
        self.typ = typ
        self.beschreibung = beschreibung
        self.pflicht = pflicht
        self._werte = werte if callable(werte) else (tuple(werte) if werte else None)
        self.min = min
        self.max = max
        self.max_len = max_len
        self.zeilen = zeilen  # Zeilenumbrüche erlaubt (sonst gilt \n als Steuerzeichen)

    @property
    def werte(self):
        """Feste Werte oder – bei einer Funktion – die aktuellen (z. B. Layout-Namen inkl. eigener)."""
        return tuple(self._werte()) if callable(self._werte) else self._werte

    def describe(self):
        d = {"name": self.name, "typ": self.typ, "pflicht": self.pflicht, "beschreibung": self.beschreibung}
        if self.werte:
            d["werte"] = list(self.werte)
        if self.typ == "zahl":
            d["min"], d["max"] = self.min, self.max
        if self.typ == "text":
            d["max_len"] = self.max_len
        return d

    def check(self, cmd, value):
        where = "%s(%s)" % (cmd, self.name)
        if self.typ == "zahl":
            if isinstance(value, bool) or not isinstance(value, int):
                raise bad_params("%s: ganze Zahl erwartet" % where)
            if (self.min is not None and value < self.min) or (self.max is not None and value > self.max):
                raise bad_params("%s: muss %s..%s sein" % (where, self.min, self.max))
            return value
        if not isinstance(value, str):
            raise bad_params("%s: Text erwartet" % where)
        if self.typ == "wahl":
            if value not in self.werte:
                raise bad_params("%s: muss eines von %s sein" % (where, ", ".join(self.werte)))
            return value
        if not value:
            raise bad_params("%s: darf nicht leer sein" % where)
        if len(value) > self.max_len:
            raise bad_params("%s: höchstens %d Zeichen" % (where, self.max_len))
        if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
               and not (self.zeilen and c == "\n") for c in value):
            raise bad_params("%s: enthält Steuerzeichen" % where)
        return value


class Command:
    def __init__(self, name, beschreibung, params, fn):
        self.name = name
        self.beschreibung = beschreibung
        self.params = list(params)
        self.fn = fn

    def describe(self):
        return {"name": self.name, "beschreibung": self.beschreibung,
                "parameter": [p.describe() for p in self.params]}


class Registry:
    def __init__(self):
        self._cmds = {}

    def register(self, name, beschreibung, params, fn):
        if not NAME_RE.match(name):
            raise ValueError("ungültiger Befehlsname %r" % name)
        if name in self._cmds:
            raise ValueError("Befehl %r doppelt" % name)
        names = [p.name for p in params]
        if len(set(names)) != len(names):
            raise ValueError("Parameter doppelt in %r" % name)
        self._cmds[name] = Command(name, beschreibung, params, fn)

    def names(self):
        return sorted(self._cmds)

    def list(self):
        return [self._cmds[n].describe() for n in self.names()]

    def validate(self, name, args):
        """Prüft Name und Parameter; gibt (Befehl, geprüfte Parameter) zurück."""
        if not isinstance(name, str) or name not in self._cmds:
            raise unknown_command(name)
        cmd = self._cmds[name]
        if args is None:
            args = {}
        if not isinstance(args, dict):
            raise bad_params("%s: Parameter als JSON-Objekt erwartet" % name)
        known = {p.name: p for p in cmd.params}
        extra = sorted(set(args) - set(known))
        if extra:
            raise bad_params("%s: unbekannte Parameter: %s" % (name, ", ".join(extra)))
        out = {}
        for p in cmd.params:
            if p.name not in args or args[p.name] is None:
                if p.pflicht:
                    raise bad_params("%s: Parameter %r fehlt" % (name, p.name))
                continue
            out[p.name] = p.check(name, args[p.name])
        return cmd, out

    def call(self, name, args=None):
        cmd, clean = self.validate(name, args)
        result = cmd.fn(**clean)
        return {"befehl": name, "ergebnis": result}


# ---------------------------------------------------------------------------
# Die Befehle des Systems. Namen kurz und sprechbar (später Sprachsteuerung).
# ---------------------------------------------------------------------------
RICHTUNGEN = {"weiter": "next", "zurueck": "prev", "andere-ausgabe": "other-output"}
MAX_FAV_NUMMER = 50


def build(core, workspaces, favorites, zuletzt=None, vorlage=None, eigene_layouts=None, dateien=None,
          einstellungen=None):
    reg = Registry()
    ausgabe = Param("ausgabe", "text", "Name der Ausgabe (Bildschirm); ohne Angabe die aktive", pflicht=False, max_len=64)
    raumname = Param("name", "text", "Name des Arbeitsraums (A-Z, a-z, 0-9, _ . -)", max_len=64)
    nummer = Param("nummer", "zahl", "Nummer des Favoriten (1 = erster)", min=1, max=MAX_FAV_NUMMER)

    def ws():
        if workspaces is None:
            raise ApiError(501, "not_available", "Arbeitsräume nicht verfügbar")
        return workspaces

    def favs():
        if favorites is None:
            raise ApiError(501, "not_available", "Favoriten nicht verfügbar")
        return favorites

    # Kacheln
    reg.register("kachel.oeffnen", "Öffnet eine Webseite als neue Kachel im nächsten freien Feld.",
                 [Param("url", "text", "Adresse (nur http und https)", max_len=2048), ausgabe],
                 lambda url, ausgabe=None: core.open_tile(url, ausgabe))
    reg.register("kachel.schliessen", "Schließt die aktive Kachel.", [],
                 lambda: core.close_tile("focused"))
    reg.register("kachel.verschieben", "Verschiebt die aktive Kachel ins nächste oder vorige Feld oder auf den anderen Bildschirm.",
                 [Param("richtung", "wahl", "Richtung", werte=list(RICHTUNGEN))],
                 lambda richtung: core.move_tile("focused", direction=RICHTUNGEN[richtung]))
    reg.register("kachel.wechseln", "Zeigt den nächsten Reiter im Feld der aktiven Kachel.", [],
                 lambda: core.cycle_tab("focused"))
    reg.register("kachel.zeigen", "Holt eine offene Kachel nach vorn und gibt ihr den Fokus.",
                 [Param("id", "text", "Kennung der Kachel (z. B. t3)", max_len=64)],
                 lambda id: core.focus_tile(id))

    # Suche
    reg.register("suche.oeffnen", "Öffnet die zentrale Suche über der aktiven Kachel.", [],
                 lambda: core.open_search())
    reg.register("suche.schliessen", "Schließt die zentrale Suche.", [],
                 lambda: core.close_search())
    reg.register("suche.umschalten", "Öffnet die Suche oder schließt sie, wenn sie offen ist.", [],
                 lambda: core.toggle_search())

    # Layout und Leiste
    reg.register("layout.setzen", "Setzt das Layout eines Bildschirms.",
                 [Param("name", "wahl", "Layout", werte=L.namen), ausgabe],
                 lambda name, ausgabe=None: core.set_layout(ausgabe, name))

    def eig():
        if eigene_layouts is None:
            raise ApiError(501, "not_available", "Eigene Layouts nicht verfügbar")
        return eigene_layouts
    reg.register("layout.speichern", "Speichert ein eigenes Layout im Raster 12 × 12 (Felder x,y,Breite,Höhe; "
                 "mit ; getrennt; je Feld mindestens 2 × 2; 1–9 Felder; keine Überlappung).",
                 [Param("name", "text", "Name des Layouts (A-Z, a-z, 0-9, _ . -)", max_len=64),
                  Param("felder", "text", "Felder, z. B. 0,0,8,12;8,0,4,6;8,6,4,6", max_len=200)],
                 lambda name, felder: eig().speichern(name, felder))
    reg.register("layout.loeschen", "Löscht ein eigenes Layout. Bildschirme, die es nutzen, wechseln auf Hälften.",
                 [Param("name", "text", "Name des eigenen Layouts", max_len=64)],
                 lambda name: eig().loeschen(name))
    reg.register("leiste.fokus", "Setzt den Fokus auf die Leiste (Adresszeile) eines Bildschirms.", [ausgabe],
                 lambda ausgabe=None: core.focus_shell(ausgabe))

    # Vorlagen-Kachel (E4)
    def vorl():
        if vorlage is None:
            raise ApiError(501, "not_available", "Vorlage nicht verfügbar")
        return vorlage
    reg.register("vorlage.oeffnen", "Öffnet die Vorlagen-Kachel (Text mit Systemvariablen) im nächsten freien Feld.",
                 [ausgabe], lambda ausgabe=None: core.open_tile(None, ausgabe, art="vorlage"))
    reg.register("vorlage.setzen", "Setzt den Text der Vorlage. Platzhalter: {zeit} {datum} {akku} {netz} "
                 "{arbeitsraum} {layout} {kacheln_anzahl}.",
                 [Param("text", "text", "Vorlagentext mit Platzhaltern", max_len=2000, zeilen=True)],
                 lambda text: vorl().setzen(text))

    # Dateien-Kachel (F6). Namen prüft dateien.pruefe_name (eine Ebene, keine / .. Steuerzeichen).
    def dat():
        if dateien is None:
            raise ApiError(501, "not_available", "Dateien nicht verfügbar")
        return dateien
    ordner = Param("ordner", "text", "Ordner in Dateien (z. B. Eingang)", max_len=255)
    dname = Param("name", "text", "Dateiname mit Endung", max_len=255)

    def dateien_oeffnen(ordner=None, name=None, ausgabe=None):
        if (ordner is None) != (name is None):
            raise bad_params("ordner und name nur zusammen")
        if ordner is not None:
            dat().waehlen(ordner, name)
        offen = [t for t in core.tile_list() if t.get("art") == "dateien"]
        if offen:
            return core.focus_tile(offen[0]["id"])
        dat()
        return core.open_tile(None, ausgabe, art="dateien")
    reg.register("dateien.oeffnen", "Öffnet die Dateien-Kachel (oder holt sie nach vorn); mit ordner und name "
                 "zeigt sie diese Datei.",
                 [Param("ordner", "text", "Ordner", pflicht=False, max_len=255),
                  Param("name", "text", "Dateiname", pflicht=False, max_len=255), ausgabe], dateien_oeffnen)
    reg.register("ordner.anlegen", "Legt in Dateien einen Ordner (Projekt) an. Nur eine Ebene.",
                 [Param("name", "text", "Name des Ordners", max_len=255)], lambda name: dat().ordner_anlegen(name))
    reg.register("datei.umbenennen", "Benennt eine Datei um; die Endung bleibt.",
                 [ordner, dname, Param("neu", "text", "Neuer Name ohne Endung", max_len=255)],
                 lambda ordner, name, neu: dat().umbenennen(ordner, name, neu))
    reg.register("datei.verschieben", "Verschiebt eine Datei in einen anderen Ordner.",
                 [ordner, dname, Param("ziel", "text", "Zielordner", max_len=255)],
                 lambda ordner, name, ziel: dat().verschieben(ordner, name, ziel))
    reg.register("datei.loeschen", "Legt eine Datei in den Papierkorb (endgültig gelöscht nach 30 Tagen).",
                 [ordner, dname], lambda ordner, name: dat().loeschen(ordner, name))
    reg.register("datei.wiederherstellen", "Holt eine Datei aus dem Papierkorb zurück.",
                 [Param("kennung", "text", "Kennung im Papierkorb", max_len=16)],
                 lambda kennung: dat().wiederherstellen(kennung))

    # Einstellungen (F5): Systemänderungen gehen an den root-Dienst (einstellungen_dienst.py)
    def ein():
        if einstellungen is None:
            raise ApiError(501, "not_available", "Einstellungen nicht verfügbar")
        return einstellungen

    def einstellungen_oeffnen(ausgabe=None):
        offen = [t for t in core.tile_list() if t.get("art") == "einstellungen"]
        if offen:
            return core.focus_tile(offen[0]["id"])
        ein()
        return core.open_tile(None, ausgabe, art="einstellungen")
    prozent = Param("prozent", "zahl", "Prozent (0–100)", min=0, max=100)
    reg.register("einstellungen.oeffnen", "Öffnet die Einstellungs-Kachel (oder holt sie nach vorn).", [ausgabe],
                 einstellungen_oeffnen)
    reg.register("ton.setzen", "Setzt die Lautstärke.", [prozent],
                 lambda prozent: ein().dienst("ton.setzen", {"prozent": prozent}))
    reg.register("ton.stumm", "Schaltet den Ton stumm oder wieder an.",
                 [Param("stumm", "wahl", "an = stumm, aus = Ton an", werte=["an", "aus"])],
                 lambda stumm: ein().dienst("ton.stumm", {"stumm": stumm == "an"}))
    reg.register("helligkeit.setzen", "Setzt die Bildschirmhelligkeit (mindestens 5 %).", [prozent],
                 lambda prozent: ein().dienst("helligkeit.setzen", {"prozent": prozent}))
    reg.register("wlan.verbinden", "Verbindet mit einem WLAN. Das Passwort geht nur als Datei an iwd.",
                 [Param("ssid", "text", "Name des Netzes", max_len=32),
                  Param("passwort", "text", "WLAN-Passwort (8–63 Zeichen); leer bei offenem Netz", pflicht=False,
                        max_len=63)],
                 lambda ssid, passwort=None: ein().dienst("wlan.verbinden", {"ssid": ssid, "passwort": passwort}))
    reg.register("wlan.trennen", "Trennt die WLAN-Verbindung.", [], lambda: ein().dienst("wlan.trennen"))
    reg.register("energie.neustart", "Startet das Gerät neu.", [], lambda: ein().dienst("energie.neustart"))
    reg.register("energie.ausschalten", "Schaltet das Gerät aus.", [], lambda: ein().dienst("energie.ausschalten"))
    reg.register("suchmaschine.setzen", "Wählt die Suchmaschine für „Im Web suchen“.",
                 [Param("name", "wahl", "Suchmaschine", werte=list(suche.SUCHMASCHINEN))],
                 lambda name: ein().suchmaschine_setzen(name))

    # Letzter Zustand (E3)
    def zustand_laden():
        if zuletzt is None:
            raise ApiError(501, "not_available", "Letzter Zustand nicht verfügbar")
        return zuletzt.trotzdem_laden()
    reg.register("zustand.laden", "Lädt den letzten Zustand trotzdem (nach einem sicheren Start).", [],
                 zustand_laden)

    # Arbeitsräume
    reg.register("raum.speichern", "Speichert alle offenen Kacheln samt Layout als Arbeitsraum.", [raumname],
                 lambda name: ws().save(name))
    reg.register("raum.laden", "Lädt einen gespeicherten Arbeitsraum (ersetzt die offenen Kacheln).", [raumname],
                 lambda name: ws().load_saved(name))

    # Favoriten
    def fav_add(raum=None):
        if raum is not None:
            ws().load_check(raum)
            return favs().add_workspace(raum)
        t = core.active_tile()
        if t.get("art", "web") != "web":
            raise ApiError(409, "not_a_web_tile", "System-Kacheln (Vorlage, Dateien) lassen sich nicht als Favorit merken")
        return favs().add_tile(t["current_url"], feld=t["slot"])

    def fav_open(nummer):
        f = favs().get(nummer)
        if f["typ"] == "raum":
            return {"favorit": nummer, "raum": ws().load_saved(f["name"])}
        feld = f.get("feld")
        if feld is not None and feld >= core.slot_count_on(None):
            feld = None  # Feld gibt es im aktuellen Layout nicht: nächstes freies Feld
        return {"favorit": nummer, "kachel": core.open_tile(f["url"], None, slot=feld)}

    reg.register("favorit.hinzufuegen",
                 "Merkt die aktive Kachel (aktuelle Adresse und Feld) als Favorit, oder einen gespeicherten Arbeitsraum.",
                 [Param("raum", "text", "Name eines gespeicherten Arbeitsraums statt der aktiven Kachel",
                        pflicht=False, max_len=64)], fav_add)
    reg.register("favorit.oeffnen", "Öffnet einen Favoriten (Kachel oder Arbeitsraum).", [nummer], fav_open)
    reg.register("favorit.entfernen", "Entfernt einen Favoriten aus der Liste.", [nummer],
                 lambda nummer: favs().remove(nummer))
    return reg
