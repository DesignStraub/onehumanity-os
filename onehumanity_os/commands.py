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

import contextlib
import logging
import queue
import re
import threading
import unicodedata

from . import ablegen as AB
from . import layout as L
from . import leiste as LEISTE
from . import suche
from .core import MAX_TILES, ApiError

log = logging.getLogger(__name__)

NAME_RE = re.compile(r"^[a-z]+\.[a-z]+(?:_[a-z]+)*$")   # z. B. update.apps_installieren (Auftrag U7b)
TYPES = ("text", "zahl", "wahl")


def unknown_command(name):
    return ApiError(404, "unknown_command", "Unbekannter Befehl %r. Liste: GET /api/befehle" % (name,))


def bad_params(msg):
    return ApiError(400, "bad_params", msg)


class Param:
    def __init__(self, name, typ, beschreibung, pflicht=True, werte=None, min=None, max=None, max_len=256,
                 zeilen=False, freitext=False, leer=False):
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
        # Freitext (Inhalt einer Notiz, nie Name oder Pfad): darf leer sein, Tab/Zeilenumbruch und Zeichen wie
        # U+200D (Emoji-Folgen) enthalten; verboten bleiben andere Steuerzeichen und Surrogate.
        self.freitext = freitext
        self.leer = leer      # leerer Text erlaubt (Ordner in Dateien: "" ist ~/Dateien selbst)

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
        if self.freitext:
            if len(value) > self.max_len:
                raise bad_params("%s: höchstens %d Zeichen" % (where, self.max_len))
            if any((unicodedata.category(c) == "Cc" and c not in "\n\t\r") or unicodedata.category(c) == "Cs"
                   for c in value):
                raise bad_params("%s: enthält Steuerzeichen" % where)
            return value
        if not value:
            if self.leer:
                return value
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

    def parameter(self, name):
        """Parameter eines Befehls in ihrer Reihenfolge (Param); unbekannter Befehl: ApiError."""
        if not isinstance(name, str) or name not in self._cmds:
            raise unknown_command(name)
        return list(self._cmds[name].params)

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


def werte_zuordnen(reg, name, werte):
    """Werte ohne Namen (Tastenkürzel, wie bei onectl) der Reihe nach den Parametern des Befehls zuordnen; Werte für
    Parameter vom Typ zahl werden Zahlen. Prüfen muss danach reg.call."""
    params = reg.parameter(name)
    if len(werte) > len(params):
        raise bad_params("%s: zu viele Werte" % name)
    return {p.name: int(v) if p.typ == "zahl" and v.lstrip("-").isdigit() else v for p, v in zip(params, werte)}


class Tastenkuerzel:
    """Führt Tastenkürzel aus, die Sway direkt meldet (compositor.EventHandler.on_shortcut): der Reihe nach, in einem
    eigenen Thread, damit der Ereignis-Thread des Compositors nie auf einen Befehl wartet. Jeder Befehl geht durch
    handle (server.Api.handle, Rolle admin) wie vorher über onectl und den Unix-Socket: dieselben Prüfungen, auch
    gesperrt (nur Sperren und Entsperren) und während der Einrichtung (423). Fehler landen im Journal (wie vorher die
    Ausgabe von onectl im Log von Sway)."""

    MAX_WARTEND = 32               # mehr gedrückte Kürzel, als warten dürfen: die weiteren fallen weg

    def __init__(self, reg, handle):
        self.reg = reg
        self.handle = handle
        self._q = queue.Queue(self.MAX_WARTEND)
        self._thread = None

    def starten(self):
        self._thread = threading.Thread(target=self._schleife, name="tastenkuerzel", daemon=True)
        self._thread.start()

    def melden(self, args):
        try:
            self._q.put_nowait(list(args))
        except queue.Full:
            log.warning("Tastenkürzel verworfen (%d warten noch): %s", self.MAX_WARTEND, " ".join(args[:2]))

    def _schleife(self):
        while True:
            self.ausfuehren(self._q.get())

    def ausfuehren(self, args):
        """Gibt (Status, Antwort) von handle zurück, None, wenn der Befehl dort nicht ankam."""
        if len(args) < 2 or args[0] != "befehl":
            log.warning("Tastenkürzel ohne Befehl: %r", args[:3])
            return None
        name = args[1]
        try:
            werte = werte_zuordnen(self.reg, name, args[2:])     # nur Befehle der Registry (Namen ohne "/")
            status, antwort = self.handle("POST", "/api/befehle/" + name, {}, werte)
        except ApiError as e:
            log.info("Tastenkürzel %s: %s (%s)", name, e.message, e.code)
            return None
        except Exception:
            log.exception("Tastenkürzel %s", name)
            return None
        if status != 200:
            fehler = (antwort.get("error") or {}) if isinstance(antwort, dict) else {}
            log.info("Tastenkürzel %s: %s (%s %s)", name, fehler.get("message"), status, fehler.get("code"))
        return status, antwort


# ---------------------------------------------------------------------------
# Die Befehle des Systems. Namen kurz und sprechbar (später Sprachsteuerung).
# ---------------------------------------------------------------------------
RICHTUNGEN = {"weiter": "next", "zurueck": "prev", "andere-ausgabe": "other-output", "oben": "up", "unten": "down"}
MAX_FAV_NUMMER = 50
PLUS_GRENZE = 1000 * AB.SKALA    # „+“ ziehen: Lage in Zehntausendsteln der Seite der Leiste, bis 1000 Leistenhöhen weit


def build(core, workspaces, favorites, zuletzt=None, vorlage=None, eigene_layouts=None, dateien=None,
          einstellungen=None, notizen=None, sperre=None, einrichtung=None, store=None, osupdate=None, inbox=None,
          sprung=None, appupdates=None, konto=None, programme=None):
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
    reg.register("kachel.oeffnen", "Öffnet eine Webseite als neue Kachel im nächsten freien Feld; ist keins frei, "
                 "wächst die Aufteilung (geht das nicht, auf einem weiteren Desktop).",
                 [Param("url", "text", "Adresse (nur http und https)", max_len=2048), ausgabe],
                 lambda url, ausgabe=None: core.open_tile(url, ausgabe))
    reg.register("kachel.schliessen", "Schließt die aktive Kachel.", [],
                 lambda: core.close_tile("focused"))
    reg.register("kachel.tauschen", "Zwei Kacheln tauschen die Plätze, auch über Desktops und Bildschirme hinweg "
                 "(Leiste: ein Fenster auf ein anderes gezogen). Die erste bekommt den Fokus.",
                 [Param("id", "text", "Kennung der gezogenen Kachel (z. B. t3)", max_len=64),
                  Param("mit", "text", "Kennung der Kachel, deren Platz sie bekommt", max_len=64)],
                 lambda id, mit: core.tauschen(id, mit))
    reg.register("kachel.verschieben", "Verschiebt die aktive Kachel ins nächste oder vorige Feld, ins Feld "
                 "darüber oder darunter oder auf den anderen Bildschirm.",
                 [Param("richtung", "wahl", "Richtung", werte=list(RICHTUNGEN))],
                 lambda richtung: core.move_tile("focused", direction=RICHTUNGEN[richtung]))
    reg.register("kachel.wechseln", "Zeigt den nächsten Desktop des Bildschirms der aktiven Kachel "
                 "(älterer Name für seite.weiter).", [],
                 lambda: core.cycle_tab("focused"))
    reg.register("kachel.fokus", "Gibt der nächsten oder vorigen Kachel den Fokus (Reihenfolge der Felder, über Desktops "
                 "und Bildschirme hinweg, ringsum); ihr Desktop wird sichtbar.",
                 [Param("richtung", "wahl", "Richtung", werte=["weiter", "zurueck"])],
                 lambda richtung: core.fokus_wechseln(1 if richtung == "weiter" else -1))
    reg.register("kachel.allein", "Zeigt die aktive Kachel allein (Layout Voll); noch einmal: die vorige Aufteilung.",
                 [], lambda: core.allein())
    reg.register("kachel.zeigen", "Holt eine offene Kachel nach vorn und gibt ihr den Fokus.",
                 [Param("id", "text", "Kennung der Kachel (z. B. t3)", max_len=64)],
                 lambda id: core.focus_tile(id))
    # Verlauf wie in einem Browser-Tab (PLAN.md 3n): erst in der Seite, an ihrem Anfang das, was das Feld vorher zeigte
    kachel_id = Param("id", "text", "Kennung der Kachel (z. B. t3); ohne Angabe die aktive", pflicht=False, max_len=64)
    reg.register("kachel.zurueck", "Geht in der Kachel zurück: erst in der Seite, an ihrem Anfang zu dem, was das Feld "
                 "vorher zeigte (etwa der Store, aus dem man eine App geöffnet hat).", [kachel_id],
                 lambda id=None: core.kachel_navigieren("zurueck", id))
    reg.register("kachel.vor", "Geht in der Kachel wieder vor (nach einem Zurück), erst in der Seite, dann im Feld.",
                 [kachel_id], lambda id=None: core.kachel_navigieren("vor", id))

    # Desktops: mehr Kacheln als Felder im Layout -> weitere Desktops (Rest je ein Einzel-Desktop)
    reg.register("seite.weiter", "Zeigt den nächsten Desktop des Bildschirms (nach dem letzten kommt der erste).",
                 [ausgabe], lambda ausgabe=None: core.seite_wechseln(ausgabe, schritt=1))
    reg.register("seite.zurueck", "Zeigt den vorigen Desktop des Bildschirms (vor dem ersten kommt der letzte).",
                 [ausgabe], lambda ausgabe=None: core.seite_wechseln(ausgabe, schritt=-1))
    reg.register("seite.zeigen", "Zeigt einen bestimmten Desktop des Bildschirms (1 = erster).",
                 [Param("nummer", "zahl", "Nummer des Desktops (1 = erster)", min=1, max=MAX_TILES), ausgabe],
                 lambda nummer, ausgabe=None: core.seite_wechseln(ausgabe, nummer=nummer))

    # Suche
    reg.register("suche.oeffnen", "Öffnet die zentrale Suche über der aktiven Kachel.", [],
                 lambda: core.open_search())
    reg.register("suche.schliessen", "Schließt die zentrale Suche.", [],
                 lambda: core.close_search())
    reg.register("suche.umschalten", "Öffnet die Suche oder schließt sie, wenn sie offen ist.", [],
                 lambda: core.toggle_search())
    reg.register("suche.neues_fenster", "Öffnet die Suche für ein weiteres Fenster in dieser Ansicht: Was sie öffnet, "
                 "kommt ins nächste freie Feld; ist keins frei, bekommt die Aufteilung ein Feld mehr (Voll, Hälften, "
                 "Spalten, Viertel). Mit Ausgabe (der „+“-Knopf ihrer Leiste) auf diesem Bildschirm.", [ausgabe],
                 lambda ausgabe=None: core.neues_fenster(ausgabe))
    reg.register("suche.feld", "Öffnet die Suche über einem freien Feld des Bildschirms (Klick auf das Feld in der "
                 "kleinen Ansicht der Leiste): Was sie öffnet, kommt in dieses Feld.",
                 [Param("feld", "zahl", "Nummer des Feldes (0 = erstes)", min=0, max=L.MAX_SLOTS - 1), ausgabe],
                 lambda feld, ausgabe=None: core.feld_suche(ausgabe, feld))
    # „+“ aus der Leiste ziehen (12.12., PLAN.md 3z): Lage wie bei datei.ziehen in Zehntausendsteln, aber der Seite der
    # Leiste (nur 52 bis 92 px hoch, darum ein weiterer Bereich als AB.GRENZE)
    plus_lage = [Param("x", "zahl", "Zeiger waagrecht in Zehntausendsteln der Seite der Leiste (0 bis 10000: innerhalb)",
                       min=-PLUS_GRENZE, max=PLUS_GRENZE),
                 Param("y", "zahl", "Zeiger senkrecht in Zehntausendsteln der Seite der Leiste (0 bis 10000: innerhalb)",
                       min=-PLUS_GRENZE, max=PLUS_GRENZE)]
    reg.register("suche.plus_ziehen", "Leiste: „+“ wird auf den Bildschirm gezogen. Die System-Ebene zeigt, wohin das "
                 "neue Fenster käme: über einem Fenster in die Hälfte an der nächsten Kante, über einem freien Feld "
                 "dorthin. Eine offene Suche schließt. Mit ende=ja ist das Ziehen vorbei.",
                 [ausgabe] + plus_lage + [Param("ende", "wahl", "ja: Ziehen vorbei", pflicht=False, werte=("ja",))],
                 lambda x, y, ausgabe=None, ende=None: core.plus_ziehen(ausgabe, x, y, ende == "ja"))
    reg.register("suche.plus_ablegen", "Leiste: „+“ losgelassen. Über einem Fenster wird sein Feld an der nächsten "
                 "Kante geteilt, über einem freien Feld nicht; die Suche liegt im neuen Feld. Schließt sie, ohne etwas "
                 "dorthin zu öffnen, wird die Ansicht wieder wie vorher. Sonst passiert nichts.",
                 [ausgabe] + plus_lage, lambda x, y, ausgabe=None: core.plus_ablegen(ausgabe, x, y))
    reg.register("suche.ins_freie_feld", "Shift+Enter in der Suche: Was sie als Nächstes öffnet, kommt ins nächste "
                 "freie Feld; die aktive Kachel bleibt (sonst ersetzt das Neue sie).", [],
                 lambda: core.suche_ins_freie_feld())
    reg.register("suche.gross", "Die Suche öffnet einen Editor (Vorlage, Layout entwerfen): bis zum Schließen über der "
                 "ganzen Fläche ihres Bildschirms statt über einem kleinen Feld.", [],
                 lambda: core.suche_gross())

    # Layout und Leiste
    reg.register("layout.setzen", "Setzt das Layout eines Bildschirms.",
                 [Param("name", "wahl", "Layout", werte=L.namen), ausgabe],
                 lambda name, ausgabe=None: core.set_layout(ausgabe, name))

    def eig():
        if eigene_layouts is None:
            raise ApiError(501, "not_available", "Eigene Layouts nicht verfügbar")
        return eigene_layouts
    reg.register("layout.speichern", "Speichert ein eigenes Layout im Raster 12 × 12 (Felder x,y,Breite,Höhe; "
                 "mit ; getrennt; je Feld mindestens 2 × 2; 1–9 Felder; keine Überlappung). Mit raster=48 im "
                 "feinen Raster (je Feld mindestens 8 × 8).",
                 [Param("name", "text", "Name des Layouts (A-Z, a-z, 0-9, _ . -)", max_len=64),
                  Param("felder", "text", "Felder, z. B. 0,0,8,12;8,0,4,6;8,6,4,6", max_len=200),
                  Param("raster", "wahl", "Raster (Standard 12)", pflicht=False,
                        werte=[str(r) for r in L.RASTER_ERLAUBT])],
                 lambda name, felder, raster=None: eig().speichern(name, felder, int(raster or L.RASTER)))
    reg.register("layout.loeschen", "Löscht ein eigenes Layout. Bildschirme, die es nutzen, bekommen das kleinste "
                 "Layout, in das alle ihre Fenster passen.",
                 [Param("name", "text", "Name des eigenen Layouts", max_len=64)],
                 lambda name: eig().loeschen(name))
    # Aufteilung anpassen (Schritt 9): Teilungen ziehen (Griffe der System-Ebene), als eigenes Layout speichern
    reg.register("aufteilung.anpassen", "Aufteilung des Bildschirms anpassen: die Ränder zwischen den Feldern lassen "
                 "sich mit der Maus ziehen; danach speichern oder abbrechen.", [ausgabe],
                 lambda ausgabe=None: core.aufteilung_anpassen(ausgabe))
    reg.register("aufteilung.verschieben", "Verschiebt beim Anpassen eine Teilung (Nummer wie in der Antwort von "
                 "aufteilung.anpassen) auf eine Lage im feinen Raster 48 × 48; begrenzt auf den erlaubten Bereich.",
                 [Param("teilung", "zahl", "Nummer der Teilung (1 = erste)", min=1, max=64),
                  Param("lage", "zahl", "Lage im Raster 48 × 48", min=0, max=L.FEIN)],
                 lambda teilung, lage: core.aufteilung_verschieben(teilung - 1, lage))
    reg.register("aufteilung.speichern", "Speichert die angepasste Aufteilung als eigenes Layout und setzt sie.",
                 [Param("name", "text", "Name (A-Z, a-z, 0-9, _ . -); ohne Angabe ein Vorschlag", pflicht=False,
                        max_len=64)],
                 lambda name=None: core.aufteilung_speichern(name))
    reg.register("aufteilung.abbrechen", "Beendet das Anpassen der Aufteilung ohne zu speichern.", [],
                 lambda: core.aufteilung_abbrechen())
    reg.register("leiste.fokus", "Setzt den Fokus auf die Leiste (Adresszeile) eines Bildschirms.", [ausgabe],
                 lambda ausgabe=None: core.focus_shell(ausgabe))
    reg.register("leiste.fokus_ende", "Esc in der Leiste: Die Tastatur geht zurück an die gewählte Kachel (oder an "
                 "die offene Suche).", [], lambda: core.leiste_fokus_ende())
    reg.register("leiste.zeigen", "Ausgeblendete Leiste holen (ihre Seite, wenn der Zeiger am unteren Rand ruht).",
                 [ausgabe], lambda ausgabe=None: core.leiste_zeigen(ausgabe, True))
    reg.register("leiste.verbergen", "Ausgeblendete Leiste wieder verbergen (ihre Seite, wenn der Zeiger sie "
                 "verlassen hat).", [ausgabe], lambda ausgabe=None: core.leiste_zeigen(ausgabe, False))
    reg.register("leiste.tipp", "Ein Tipp steht über der Leiste (an) oder ist weg (aus): Die angeheftete Leiste "
                 "liegt dafür über den Fenstern.",
                 [Param("an", "wahl", "an oder aus", werte=["an", "aus"]), ausgabe],
                 lambda an, ausgabe=None: core.leiste_tipp(an == "an", ausgabe))

    def leiste_raum(x=None, y=None, b=None, h=None, ausgabe=None):
        werte = (x, y, b, h)
        if all(v is None for v in werte):
            return core.leiste_raum(None, ausgabe)
        if any(v is None for v in werte):
            raise bad_params("leiste.raum: x, y, b und h zusammen angeben (oder keins)")
        return core.leiste_raum(werte, ausgabe)
    reg.register("leiste.raum", "Neben der senkrechten Leiste (links oder rechts) steht ein Menü oder ein Text: dieses "
                 "Rechteck ihrer Seite nimmt Klicks an, und die Leiste liegt dafür über den Fenstern. Ohne Rechteck: "
                 "keins mehr. Unten und oben ohne Wirkung.",
                 [Param("x", "zahl", "Abstand vom linken Rand der Seite der Leiste (px)", pflicht=False, min=0,
                        max=LEISTE.RAUM_MAX),
                  Param("y", "zahl", "Abstand vom oberen Rand (px)", pflicht=False, min=0, max=LEISTE.RAUM_MAX),
                  Param("b", "zahl", "Breite (px)", pflicht=False, min=1, max=LEISTE.RAUM_MAX),
                  Param("h", "zahl", "Höhe (px)", pflicht=False, min=1, max=LEISTE.RAUM_MAX), ausgabe],
                 leiste_raum)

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

    # Dateien-Kachel (F6). Namen prüft dateien.pruefe_name (keine / .. Steuerzeichen), Ordner dateien.pruefe_ordner
    # (seit 8.12. ein Pfad wie "Projekte/Sonne", "" ist ~/Dateien selbst).
    def dat():
        if dateien is None:
            raise ApiError(501, "not_available", "Dateien nicht verfügbar")
        return dateien
    from .dateien import MAX_PFAD
    ordner = Param("ordner", "text", "Ordner in Dateien, als Pfad (z. B. Eingang oder Projekte/Sonne; leer: "
                   "Dateien selbst)", max_len=MAX_PFAD, leer=True)
    ziel = Param("ziel", "text", "Zielordner, als Pfad (leer: Dateien selbst)", max_len=MAX_PFAD, leer=True)
    dname = Param("name", "text", "Dateiname mit Endung", max_len=255)
    ordnerpfad = Param("ordner", "text", "Ordner, als Pfad (z. B. Projekte/Sonne)", max_len=MAX_PFAD)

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
                 [Param("ordner", "text", "Ordner", pflicht=False, max_len=MAX_PFAD, leer=True),
                  Param("name", "text", "Dateiname", pflicht=False, max_len=255), ausgabe], dateien_oeffnen)

    def datei_oeffnen(ordner, name, ausgabe=None):
        # Erst den Pfad prüfen (Ordner, reguläre Datei, kein Symlink), dann womit sich der Typ öffnet
        # (Standard-Öffner, oeffnen.py): Ansicht (7.12.), eine gewählte App (bekommt genau diese Datei in ihren
        # Eingang, app_eingang) oder nichts.
        from . import dateien as D
        from . import oeffnen as O
        d = dat()
        ordner, name = D.pruefe_ordner(ordner), D.pruefe_name(name)
        typ = D.typ(name)
        with d.lesen(ordner, name) as quelle:
            wahl = O.wirksam(typ, {}, []) if core.oeffnen is None else core.oeffnen.oeffner(typ)
            if wahl == O.ANSICHT:
                return core.datei_ansicht(ordner, name, typ, ausgabe)
            if wahl:
                return core.datei_an_app(wahl[len(O.APP):], quelle, name, typ, D.endung(name), ausgabe)
        if core.oeffnen is not None and core.oeffnen.apps_fuer(typ):
            raise ApiError(415, "choose_opener", "Womit sich %s öffnen, wählst du in Einstellungen → Dateien"
                           % O.TITEL.get(typ, typ))
        raise ApiError(415, "cannot_open", "Für %s gibt es noch nichts zum Öffnen – eine App dafür gibt es "
                       "vielleicht im App-Store" % O.TITEL.get(typ, "diesen Typ"))
    reg.register("datei.oeffnen", "Öffnet eine Datei: in einer Ansicht (Bilder, Text, PDF) oder mit der App, die "
                 "man in Einstellungen → Dateien für ihren Typ gewählt hat. Ist sie schon offen, kommt ihre Kachel "
                 "nach vorn.", [ordner, dname, ausgabe], datei_oeffnen)
    reg.register("ordner.anlegen", "Legt in Dateien einen Ordner an; name ist sein Pfad (Projekte/Sonne legt Sonne "
                 "in Projekte an, höchstens 8 Ebenen).",
                 [Param("name", "text", "Pfad des neuen Ordners", max_len=MAX_PFAD)],
                 lambda name: dat().ordner_anlegen(name))
    reg.register("datei.umbenennen", "Benennt eine Datei um; die Endung bleibt.",
                 [ordner, dname, Param("neu", "text", "Neuer Name ohne Endung", max_len=255)],
                 lambda ordner, name, neu: dat().umbenennen(ordner, name, neu))
    reg.register("datei.verschieben", "Verschiebt eine Datei in einen anderen Ordner.",
                 [ordner, dname, ziel], lambda ordner, name, ziel: dat().verschieben(ordner, name, ziel))
    reg.register("datei.kopieren", "Kopiert eine Datei in einen Ordner (auch denselben: dann heißt sie "
                 "„Name (Kopie)“).", [ordner, dname, ziel], lambda ordner, name, ziel: dat().kopieren(ordner, name, ziel))
    reg.register("datei.loeschen", "Legt eine Datei in den Papierkorb (endgültig gelöscht nach 30 Tagen).",
                 [ordner, dname], lambda ordner, name: dat().loeschen(ordner, name))
    reg.register("datei.wiederherstellen", "Holt eine Datei oder einen Ordner aus dem Papierkorb zurück.",
                 [Param("kennung", "text", "Kennung im Papierkorb", max_len=16)],
                 lambda kennung: dat().wiederherstellen(kennung))
    reg.register("ordner.umbenennen", "Benennt einen Ordner um (nicht den Eingang).",
                 [ordnerpfad, Param("neu", "text", "Neuer Name", max_len=255)],
                 lambda ordner, neu: dat().ordner_umbenennen(ordner, neu))
    reg.register("ordner.verschieben", "Verschiebt einen Ordner mit Inhalt in einen anderen (nicht in sich selbst, "
                 "nicht den Eingang).", [ordnerpfad, ziel], lambda ordner, ziel: dat().ordner_verschieben(ordner, ziel))
    reg.register("ordner.kopieren", "Kopiert einen Ordner mit Inhalt in einen anderen (höchstens 2000 Einträge).",
                 [ordnerpfad, ziel], lambda ordner, ziel: dat().ordner_kopieren(ordner, ziel))
    reg.register("ordner.loeschen", "Legt einen Ordner mit Inhalt in den Papierkorb (nicht den Eingang).",
                 [ordnerpfad], lambda ordner: dat().ordner_loeschen(ordner))
    reg.register("papierkorb.entfernen", "Löscht einen Eintrag im Papierkorb endgültig.",
                 [Param("kennung", "text", "Kennung im Papierkorb", max_len=16)],
                 lambda kennung: dat().entfernen(kennung))
    reg.register("papierkorb.leeren", "Leert den Papierkorb: alles darin wird endgültig gelöscht.", [],
                 lambda: dat().leeren())

    # Dateiauswahl (PLAN.md 3k, K4): Klick auf ein Dateifeld in einer Web- oder App-Kachel. Die Dateien-Seite zum
    # Wählen (Rolle "dateiwahl") gibt die Wahl hierüber zurück; die Kachel bekommt genau diese Dateien (dateiwahl.py).
    anfrage = Param("anfrage", "zahl", "Nummer der offenen Auswahl (aus dateiwahl.stand)", min=1, max=2 ** 31 - 1)

    def dateiwahl_waehlen(anfrage, dateien):
        from . import dateiwahl as W
        d = dat()
        liste = W.auswahl_lesen(dateien)               # Pfade geprüft wie in Dateien
        ordner = core.dateiwahl_ziel(anfrage, len(liste))
        quellen = []
        try:
            for o, name in liste:
                quellen.append((d.lesen(o, name), name))    # reguläre Datei, kein Symlink, Pfad geprüft
            pfade = core.hochladen.ablegen(ordner, quellen)
        finally:
            for f, _name in quellen:
                f.close()
        return core.dateiwahl_fertig(anfrage, pfade)
    reg.register("dateiwahl.waehlen", "Gibt der Kachel, die nach Dateien fragt, die gewählten Dateien: je Zeile der "
                 "Pfad einer Datei in Dateien, z. B. Bilder/Urlaub.png. Die Auswahl geht danach zu.",
                 [anfrage, Param("dateien", "text", "Pfade der Dateien, je Zeile einer", max_len=64 * 1024,
                                 zeilen=True)], dateiwahl_waehlen)
    reg.register("dateiwahl.abbrechen", "Bricht die offene Dateiauswahl ab; die Kachel bekommt keine Datei.",
                 [anfrage], lambda anfrage: core.dateiwahl_abbrechen(anfrage))
    reg.register("dateiwahl.stand", "Zeigt die offene Dateiauswahl einer Kachel: Nummer, Kachel, ob mehrere "
                 "Dateien gehen, erwünschte Typen.", [], lambda: core.dateiwahl_stand())

    # Datei aus Dateien auf eine andere Kachel ziehen (Vorschlag 5, ablegen.py). Nur für die Dateien-Seite.
    lage = [Param("x", "zahl", "Zeiger waagrecht in Zehntausendsteln der Dateien-Seite (0 bis 10000: innerhalb)",
                  min=-AB.GRENZE, max=AB.GRENZE),
            Param("y", "zahl", "Zeiger senkrecht in Zehntausendsteln der Dateien-Seite (0 bis 10000: innerhalb)",
                  min=-AB.GRENZE, max=AB.GRENZE)]

    def gezogen(ordner, name):
        """(Ordner, Name, Typ, passt in Notizen) einer gezogenen Datei; prüft den Pfad (reguläre Datei, kein
        Symlink), liest sie aber nicht."""
        from . import dateien as D
        from .notizen import MAX_EINFUEGEN
        ordner, name = D.pruefe_ordner(ordner), D.pruefe_name(name)
        typ = D.typ(name)
        groesse = dat().groesse(ordner, name)
        return ordner, name, typ, typ == "text" and notizen is not None and groesse <= MAX_EINFUEGEN

    def datei_ziehen(ordner, name, x, y, ende=None):
        if ende == "ja":
            return core.datei_ziehen(0, 0, None, False, ende=True)
        _o, n, typ, passt = gezogen(ordner, name)
        return core.datei_ziehen(x, y, typ, passt, name=n)
    reg.register("datei.ziehen", "Dateien-Seite: Lage des Zeigers beim Ziehen einer Datei außerhalb ihrer Fläche; "
                 "die System-Ebene hebt das Ziel hervor (eine Website oder App, sobald ihre Seite die Datei nimmt). "
                 "Mit ende=ja ist das Ziehen vorbei.",
                 [ordner, dname] + lage + [Param("ende", "wahl", "ja: Ziehen vorbei", pflicht=False, werte=("ja",))],
                 datei_ziehen)

    def datei_ablegen(ordner, name, x, y):
        from .notizen import MAX_EINFUEGEN, einfuegbar
        ordner, name, typ, passt = gezogen(ordner, name)
        text = None
        if passt:
            roh, _t, _m, zu_gross = dat().inhalt(ordner, name, limit=MAX_EINFUEGEN)
            if zu_gross:                                  # inzwischen gewachsen
                passt = False
            else:
                text = einfuegbar(roh)

        def bereitstellen(upload):
            """Über einer Seite: die Datei in den Upload-Ordner der Kachel, wie bei der Dateiauswahl -> Pfad."""
            f = dat().lesen(ordner, name)                   # reguläre Datei, kein Symlink, Pfad geprüft
            try:
                return core.hochladen.ablegen(upload, [(f, name)])[0]
            finally:
                f.close()
        res = core.datei_ablegen(x, y, ordner, name, typ, passt, bereitstellen=bereitstellen)
        if res.get("abgelegt") == "notizen":
            notizen.einfuegen(text)
        return res
    reg.register("datei.ablegen", "Dateien-Seite: Datei außerhalb ihrer Fläche losgelassen. Über einer Ansicht zeigt "
                 "eine neue Ansicht die Datei an ihrer Stelle, über einem freien Feld öffnet sie dort, über Notizen "
                 "kommt der Text (Textdatei) an die Schreibmarke, über einer Website oder App bekommt ihre Seite die "
                 "Datei wie beim Ablegen im Browser, wenn sie sie nimmt. Sonst passiert nichts.",
                 [ordner, dname] + lage, datei_ablegen)

    # Einstellungen (F5): Systemänderungen gehen an den root-Dienst (einstellungen_dienst.py)
    def ein():
        if einstellungen is None:
            raise ApiError(501, "not_available", "Einstellungen nicht verfügbar")
        return einstellungen

    from .einstellungen import BEREICHE

    def einstellungen_oeffnen(ausgabe=None, bereich=None):
        e = ein()
        e.bereich_zeigen(bereich)
        offen = [t for t in core.tile_list() if t.get("art") == "einstellungen"]
        if offen:
            return core.focus_tile(offen[0]["id"])
        return core.open_tile(None, ausgabe, art="einstellungen")
    prozent = Param("prozent", "zahl", "Prozent (0–100)", min=0, max=100)
    reg.register("einstellungen.oeffnen", "Öffnet die Einstellungs-Kachel (oder holt sie nach vorn), auf Wunsch "
                 "gleich in einem Bereich.",
                 [ausgabe, Param("bereich", "wahl", "Bereich der Einstellungen", pflicht=False, werte=list(BEREICHE))],
                 einstellungen_oeffnen)
    reg.register("ton.setzen", "Setzt die Lautstärke.", [prozent],
                 lambda prozent: ein().geraet("ton.setzen", {"prozent": prozent}))
    reg.register("ton.stumm", "Schaltet den Ton stumm oder wieder an.",
                 [Param("stumm", "wahl", "an = stumm, aus = Ton an", werte=["an", "aus"])],
                 lambda stumm: ein().geraet("ton.stumm", {"stumm": stumm == "an"}))
    adresse = Param("adresse", "text", "Bluetooth-Adresse AA:BB:CC:DD:EE:FF", max_len=17)
    reg.register("bluetooth.schalten", "Schaltet Bluetooth ein oder aus.",
                 [Param("an", "wahl", "an oder aus", werte=["an", "aus"])],
                 lambda an: ein().geraet("bluetooth.schalten", {"an": an == "an"}))
    reg.register("bluetooth.suchen", "Sucht einige Sekunden nach Bluetooth-Geräten in der Nähe.", [],
                 lambda: ein().geraet("bluetooth.suchen"))
    reg.register("bluetooth.verbinden", "Koppelt (falls nötig) und verbindet ein Bluetooth-Gerät.", [adresse],
                 lambda adresse: ein().geraet("bluetooth.verbinden", {"adresse": adresse}))
    reg.register("bluetooth.trennen", "Trennt ein verbundenes Bluetooth-Gerät.", [adresse],
                 lambda adresse: ein().geraet("bluetooth.trennen", {"adresse": adresse}))
    reg.register("bluetooth.entfernen", "Entfernt ein gekoppeltes Bluetooth-Gerät.", [adresse],
                 lambda adresse: ein().geraet("bluetooth.entfernen", {"adresse": adresse}))
    reg.register("helligkeit.setzen", "Setzt die Bildschirmhelligkeit (mindestens 5 %).", [prozent],
                 lambda prozent: ein().dienst("helligkeit.setzen", {"prozent": prozent}))
    reg.register("wlan.verbinden", "Verbindet mit einem WLAN. Das Passwort geht nur als Datei an iwd.",
                 [Param("ssid", "text", "Name des Netzes", max_len=32),
                  Param("passwort", "text", "WLAN-Passwort (8–63 Zeichen); leer bei offenem Netz", pflicht=False,
                        max_len=63)],
                 lambda ssid, passwort=None: ein().geraet("wlan.verbinden", {"ssid": ssid, "passwort": passwort}))
    reg.register("wlan.trennen", "Trennt die WLAN-Verbindung.", [], lambda: ein().geraet("wlan.trennen"))
    reg.register("energie.neustart", "Startet das Gerät neu.", [], lambda: ein().dienst("energie.neustart"))
    reg.register("energie.ausschalten", "Schaltet das Gerät aus.", [], lambda: ein().dienst("energie.ausschalten"))
    reg.register("update.zuruecksetzen", "Merkt die Rückkehr zur vorherigen OS-Version vor; sie wirkt beim nächsten "
                 "Neustart.", [], lambda: ein().dienst("update.zurueck"))

    # Inbox (Updater U6b): Nachrichten des Systems; hinein schreibt nur der Daemon selbst
    def inb():
        if inbox is None:
            raise ApiError(501, "not_available", "Inbox nicht verfügbar")
        return inbox

    def inbox_oeffnen(ausgabe=None):
        inb()
        core.hinweis_schliessen()        # Klick auf den Hinweis „Was ist neu?“: er geht weg, die Inbox kommt
        from . import apps as apps_katalog
        return apps_katalog.oeffnen(core, "inbox", ausgabe)
    reg.register("inbox.oeffnen", "Öffnet die Inbox mit den Nachrichten des Systems (oder holt sie nach vorn).",
                 [ausgabe], inbox_oeffnen)
    reg.register("inbox.liste", "Zeigt die Nachrichten des Systems, neueste zuerst, und wie viele ungelesen sind.",
                 [], lambda: inb().liste())
    reg.register("inbox.gelesen", "Markiert alle Nachrichten als gelesen.", [], lambda: inb().gelesen())
    reg.register("inbox.entfernen", "Entfernt eine Nachricht; „Neustart empfohlen“ bleibt bis zum Neustart.",
                 [Param("kennung", "text", "Kennung der Nachricht (aus inbox.liste)", max_len=70)],
                 lambda kennung: inb().entfernen(kennung))

    def osu():
        if osupdate is None:
            raise ApiError(501, "not_available", "OS-Updates nicht verfügbar")
        return osupdate
    def update_verlauf():
        erg = osupdate.verlauf() if osupdate is not None else ein().dienst("update.stand")
        if appupdates is not None and isinstance(erg, dict):
            erg = dict(erg, apps=appupdates.stand())    # App-Updates (U7b): Option und wie viele warten
        return erg
    reg.register("update.verlauf", "Zeigt die aktive und die vorherige OS-Version, Kanal, letzte Prüfung und den "
                 "Verlauf (Wechsel, geladene Updates, App-Updates, Fehler); dazu, wie viele App-Updates warten.", [],
                 update_verlauf)

    def update_pruefen(hintergrund=None):
        if sprung is not None:
            sprung.pruefen_starten()        # neue Debian-Hauptversion? Im Hintergrund, Angebot in der Inbox (U7a)
        if appupdates is not None:
            appupdates.pruefen_starten()    # App-Updates (U7b): im Hintergrund, danach Inbox und Automatik
        return osu().pruefen_starten() if hintergrund == "ja" else osu().pruefen()
    reg.register("update.pruefen", "Sucht jetzt nach einer neuen OS-Version (Releases auf GitHub), lädt sie und lässt "
                 "sie prüfen; sie wird beim nächsten Neustart aktiv. Dazu im Hintergrund: neue Debian-Hauptversion "
                 "(Angebot in der Inbox) und App-Updates. hintergrund=ja kehrt sofort zurück, den Stand zeigt "
                 "update.verlauf.",
                 [Param("hintergrund", "wahl", "ja: sofort zurück, die Prüfung läuft weiter", pflicht=False,
                        werte=["ja", "nein"])],
                 update_pruefen)
    reg.register("update.kanal", "Wählt den Kanal für OS-Updates: stabil oder vorschau (Vorschau nur im Profil dev).",
                 [Param("kanal", "wahl", "Kanal für OS-Updates", werte=["stabil", "vorschau"])],
                 lambda kanal: osu().kanal_setzen(kanal))

    # Gesammelte App-Updates (Updater U7b)
    def apu():
        if appupdates is None:
            raise ApiError(501, "not_available", "App-Updates nicht verfügbar")
        return appupdates
    reg.register("update.apps_installieren", "Installiert alle App-Updates ohne neue Rechte (sieht vorher bei GitHub "
                 "nach); die bisherige Version bleibt für Zurücksetzen. Updates mit neuen Rechten (Domains, "
                 "WebAssembly) bestätigt man einzeln im App-Store.", [], lambda: apu().alle_installieren())
    reg.register("update.apps_automatisch", "Schaltet „App-Updates automatisch installieren“ ein oder aus. Auch "
                 "eingeschaltet nie mit neuen Rechten, nie im Akkubetrieb unter 30 % und nie, solange die App offen "
                 "ist.", [Param("an", "wahl", "an oder aus", werte=["an", "aus"])],
                 lambda an: apu().automatisch_setzen(an == "an"))
    from .einstellungen import ENERGIE_PROFILE, BILDSCHIRM_AUS_MINUTEN, STROMSPAREN
    reg.register("energieprofil.setzen", "Wählt das Energieprofil (nur wenn das Gerät eines anbietet).",
                 [Param("profil", "wahl", "Energieprofil", werte=[p for p, _ in ENERGIE_PROFILE])],
                 lambda profil: ein().energieprofil_setzen(profil))
    reg.register("bildschirm.automatisch", "Schaltet den Bildschirm nach so vielen Minuten ohne Eingabe aus "
                 "(0 = nie); nach der Hälfte der Zeit wird er dunkler.",
                 [Param("minuten", "zahl", "Minuten: %s" % ", ".join(map(str, BILDSCHIRM_AUS_MINUTEN)), min=0,
                        max=max(BILDSCHIRM_AUS_MINUTEN))],
                 lambda minuten: ein().bildschirm_aus_setzen(minuten))
    reg.register("stromsparen.setzen", "Stromsparen aus, an oder automatisch (wirkt dann nur auf einem Laptop).",
                 [Param("modus", "wahl", "Stromsparen", werte=list(STROMSPAREN))],
                 lambda modus: ein().stromsparen_setzen(modus))
    # Standard-Öffner (PLAN 3l, Vorschlag 4; oeffnen.py): Einstellungen → Dateien
    from . import oeffnen as OE

    def oeffnen_mit():
        if core.oeffnen is None:
            raise ApiError(501, "not_available", "Standard-Öffner nicht verfügbar")
        return core.oeffnen
    reg.register("oeffnen.optionen", "Womit sich welcher Typ von Datei öffnet und was es zur Wahl gibt.", [],
                 lambda: {"typen": oeffnen_mit().optionen()})
    reg.register("oeffnen.setzen", "Wählt, womit sich ein Typ von Datei öffnet: ansicht (Bilder, Text, PDF), "
                 "app:<kennung> (eine installierte App, die den Typ öffnet) oder standard.",
                 [Param("typ", "wahl", "Typ der Datei", werte=list(OE.TYPEN)),
                  Param("mit", "text", "ansicht, app:<kennung> oder standard", max_len=80)],
                 lambda typ, mit: oeffnen_mit().setzen(typ, "" if mit == "standard" else mit))
    reg.register("suchmaschine.setzen", "Wählt die Suchmaschine für „Im Web suchen“.",
                 [Param("name", "wahl", "Suchmaschine", werte=list(suche.SUCHMASCHINEN))],
                 lambda name: ein().suchmaschine_setzen(name))
    farbe = "Farbe als #rrggbb"
    reg.register("darstellung.setzen", "Ändert Hintergrund zwischen den Kacheln, Akzentfarbe und/oder Abstand.",
                 [Param("hintergrund", "text", farbe, pflicht=False, max_len=7),
                  Param("akzent", "text", farbe, pflicht=False, max_len=7),
                  Param("abstand", "zahl", "Abstand in Pixeln (0, 4, 8, 12, 16 oder 24)", pflicht=False, min=0, max=24)],
                 lambda hintergrund=None, akzent=None, abstand=None:
                     ein().darstellung_setzen(hintergrund, akzent, abstand))
    from . import anzeige
    reg.register("darstellung.groesse", "Größe der Anzeige: auto (aus dem Bildschirm) oder 100, 125, 150, 200 Prozent. "
                 "Gilt sofort. Von 100 % auf mehr oder zurück laden alle Fenster, Leisten und die Suche neu.",
                 [Param("groesse", "wahl", "Größe", werte=[str(g) for g in anzeige.GROESSEN])],
                 lambda groesse: ein().groesse_setzen(groesse))
    an_aus = ["an", "aus"]

    def leiste_setzen(farbe=None, form=None, rand=None, elemente=None, datum=None, sekunden=None, animationen=None,
                      prozent=None, ausblenden=None):
        if elemente is not None:
            try:
                elemente = LEISTE.elemente_aus_text(elemente)
            except ValueError as e:
                raise bad_params(str(e))
        schalter = {k: (v == "an") for k, v in (("datum", datum), ("sekunden", sekunden),
                                                ("animationen", animationen), ("prozent", prozent),
                                                ("ausblenden", ausblenden))
                    if v is not None}
        return ein().leiste_setzen(farbe=farbe.lower() if farbe else None, form=form, rand=rand, elemente=elemente,
                                   **schalter)
    reg.register("leiste.setzen", "Stellt die Leiste ein: Farbe, Form, Rand (unten, oben, links, rechts), welche "
                 "Elemente wo stehen, Uhr und Animationen, Akku in Prozent. Nur angegebene Werte ändern sich.",
                 [Param("farbe", "text", farbe, pflicht=False, max_len=7),
                  Param("form", "wahl", "schwebend (rund, mittig) oder breit (volle Breite)", pflicht=False,
                        werte=[n for n, _t in LEISTE.FORMEN]),
                  Param("rand", "wahl", "Position: unten, oben, links oder rechts am Bildschirm. Oben braucht unser "
                        "cog ab Patch 0020, links und rechts ab Patch 0021; sonst bleibt die Leiste unten. Die Leiste "
                        "startet dabei neu.", pflicht=False, werte=[n for n, _t in LEISTE.RAENDER]),
                  Param("elemente", "text", "Reihenfolge und Ort, z. B. desktops:links,uhr:rechts,energie:aus "
                        "(Orte: links, mitte, rechts, aus; Elemente: %s). Nicht genannte stehen an ihrem "
                        "Standardort." % ", ".join(LEISTE.NAMEN), pflicht=False, max_len=LEISTE.MAX_TEXT),
                  Param("datum", "wahl", "Datum neben der Uhr", pflicht=False, werte=an_aus),
                  Param("sekunden", "wahl", "Sekunden in der Uhr", pflicht=False, werte=an_aus),
                  Param("animationen", "wahl", "Ein- und Ausblenden in der Leiste animieren", pflicht=False,
                        werte=an_aus),
                  Param("prozent", "wahl", "Ladezustand des Akkus als Zahl neben dem Symbol", pflicht=False,
                        werte=an_aus),
                  Param("ausblenden", "wahl", "Leiste ausblenden: Die Kacheln bekommen die ganze Höhe, die Leiste "
                        "kommt, wenn der Zeiger an ihrem Rand ruht (nur mit unserem cog ab Patch 0009)",
                        pflicht=False, werte=an_aus)],
                 leiste_setzen)
    reg.register("leiste.zuruecksetzen", "Setzt die Leiste auf den Standard zurück.", [],
                 lambda: ein().leiste_zuruecksetzen())
    from .einstellungen import SPRACHEN, TASTATUREN
    reg.register("sprache.setzen", "Wählt die Sprache der Oberfläche.",
                 [Param("sprache", "wahl", "Sprache (de, en)", werte=[n for n, _t in SPRACHEN])],
                 lambda sprache: ein().sprache_setzen(sprache))
    reg.register("tastatur.setzen", "Wählt die Tastaturbelegung.",
                 [Param("layout", "wahl", "Belegung (xkb-Name)", werte=[n for n, _t in TASTATUREN])],
                 lambda layout: ein().tastatur_setzen(layout))
    reg.register("cache.schalten", "Browser-Cache auf der Platte an oder aus (aus: er wird gelöscht). Cookies und "
                 "Anmeldungen bleiben in jedem Fall nur bis zum Schließen der Kachel.",
                 [Param("an", "wahl", "an oder aus", werte=["an", "aus"])],
                 lambda an: ein().cache_schalten(an == "an"))
    reg.register("cache.leeren", "Löscht den Browser-Cache aller Websites (offene Kacheln: beim Schließen).", [],
                 lambda: ein().cache_leeren())
    reg.register("zeit.synchronisieren", "Holt die Uhrzeit sofort aus dem Netz (NTP über systemd-timesyncd).", [],
                 lambda: ein().dienst("zeit.synchronisieren"))
    reg.register("zeitzone.setzen", "Setzt die Zeitzone des Systems (z. B. Europe/Berlin).",
                 [Param("zone", "text", "Name der Zeitzone aus tzdata", max_len=64)],
                 lambda zone: ein().zeitzone_setzen(zone))

    # Sperrbildschirm: Passwort des Geräts (kein Konto, keine Nutzernamen), Hintergrund, automatisch sperren.
    # Gesperrt nimmt der Daemon nur sperre.entsperren und sperre.sperren an (server.OHNE_ENTSPERREN).
    from . import sperre as SP

    def spr():
        if sperre is None:
            raise ApiError(501, "not_available", "Sperrbildschirm nicht verfügbar")
        return sperre

    def entsperren(passwort=None):
        sp = spr()
        # H6: nie mitten im Abmelden (es schließt gleich den Speicher, den das Passwort hier öffnet): darauf warten
        with (konto.vorgang if konto is not None else contextlib.nullcontext()):
            if not core.gesperrt:
                return {"gesperrt": False}       # entsperrt prüft niemand Passwörter (kein Rate-Orakel)
            if not sp.pruefen(passwort or ""):
                raise ApiError(403, "wrong_password", "Passwort stimmt nicht")
            if zuletzt is not None:
                # H3: Beim ersten Entsperren nach dem Start (H6: und nach dem Abmelden) kommt erst jetzt der letzte
                # Zustand – der Speicher für Anmeldungen ist jetzt offen. Vor dem Aufheben der Sperre: Die Kacheln
                # liegen schon, wenn sie fällt.
                zuletzt.nachholen()
            r = core.entsperren()
            if konto is not None:
                konto.nach_entsperren()
            return r

    def automatisch(minuten):
        z = spr().auto_setzen(minuten)
        core.auto_sperre_setzen(minuten * 60)
        return z

    def sperrbild(ordner, name):
        data, _typ, _mime, zu_gross = dat().inhalt(ordner, name, limit=SP.MAX_BILD)
        if zu_gross:
            raise ApiError(413, "too_large", "Bild größer als %d MB" % (SP.MAX_BILD // (1024 * 1024)))
        return spr().bild_setzen(data)

    pw = "Passwort (%d–%d Zeichen)" % (SP.MIN_LAENGE, SP.MAX_LAENGE)
    alt = Param("alt", "text", "Bisheriges Passwort (nötig, wenn eines gesetzt ist)", pflicht=False,
                max_len=SP.MAX_LAENGE)
    reg.register("sperre.sperren", "Sperrt den Bildschirm (Super+L). Entsperren mit dem Passwort des Geräts, "
                 "ohne Passwort mit einem Klick.", [], lambda: core.sperren())
    reg.register("system.sperren", "Sperrt den Bildschirm – gleich wie sperre.sperren (Super+L). Die Kacheln bleiben "
                 "geladen, aber unsichtbar.", [], lambda: core.sperren())
    reg.register("sperre.entsperren", "Entsperrt mit dem Passwort des Geräts (ohne gesetztes Passwort: ohne). "
                 "Nach %d Fehlversuchen wächst die Wartezeit." % SP.FREI_VERSUCHE,
                 [Param("passwort", "text", "Passwort", pflicht=False, max_len=SP.MAX_LAENGE)], entsperren)
    reg.register("sperre.automatisch", "Sperrt automatisch nach so vielen Minuten ohne Eingabe (0 = nie).",
                 [Param("minuten", "zahl", "Minuten: %s" % ", ".join(map(str, SP.AUTO_MINUTEN)), min=0,
                        max=max(SP.AUTO_MINUTEN))], automatisch)
    reg.register("sperre.hintergrund", "Wählt einen mitgelieferten Hintergrund für den Sperrbildschirm "
                 "(ein eigenes Bild wird dabei entfernt).",
                 [Param("name", "wahl", "Hintergrund", werte=list(SP.HINTERGRUENDE))],
                 lambda name: spr().hintergrund_setzen(name))
    reg.register("sperre.bild", "Nimmt ein Bild aus Dateien (PNG, JPEG, GIF oder WebP, bis 16 MB) als Hintergrund "
                 "des Sperrbildschirms; es wird kopiert.", [ordner, dname], sperrbild)
    reg.register("passwort.setzen", "Setzt oder ändert das Passwort des Geräts (für den Sperrbildschirm).",
                 [Param("neu", "text", pw, max_len=SP.MAX_LAENGE), alt],
                 lambda neu, alt=None: spr().passwort_setzen(neu, alt))
    reg.register("passwort.entfernen", "Entfernt das Passwort: Entsperren geht dann ohne (nur Profil dev; im Profil "
                 "user ist es Pflicht).", [alt],
                 lambda alt=None: spr().passwort_entfernen(alt))

    # Account-Manager H6: Abmelden und alle Anmeldungen entfernen (konto.py)
    def kon():
        if konto is None:
            raise ApiError(501, "not_available", "Abmelden nicht verfügbar")
        return konto
    reg.register("konto.abmelden", "Abmelden: schließt alle Kacheln, verschließt die gespeicherten Anmeldungen bei "
                 "Websites (verschlüsselter Speicher) und zeigt den Sperrbildschirm. Nach dem Entsperren kommen die "
                 "Kacheln wieder. Nur mit Passwort.", [], lambda: kon().abmelden())
    reg.register("konto.sitzungen_entfernen", "Entfernt alle Anmeldungen bei Websites: löscht Cookies und Website-Daten "
                 "aller Websites, offene Web-Kacheln laden abgemeldet neu. Passwörter speichert das System nicht.", [],
                 lambda: kon().sitzungen_entfernen())

    # Desktop-Programme (3i, programme.py): die Option (Einstellungen) und die Befehle je Programm aus dem Auftrag
    def prg():
        if programme is None:
            raise ApiError(501, "not_available", "Desktop-Programme nicht verfügbar")
        return programme

    def zu(kennung=None):
        """Offene Programme schließt der Nutzer selbst (S4): nur er weiß, ob noch etwas zu speichern ist."""
        if core.programm_offen(kennung):
            raise ApiError(409, "program_open", "Bitte erst das Programm schließen" if kennung
                           else "Bitte erst alle Desktop-Programme schließen")
    reg.register("programme.status", "Stand der Desktop-Programme (Flatpak): aus, an oder halb eingerichtet, dazu ein "
                 "laufender Vorgang mit Schritt, der letzte Fehler und wie viele Programme installiert sind.", [],
                 lambda: prg().status())
    reg.register("programme.einschalten", "Schaltet Desktop-Programme ein: installiert Flatpak und die Portals (etwa "
                 "135 MB), richtet Flathub ein und sperrt die Rechte aller Programme. Läuft im Hintergrund.", [],
                 lambda: prg().einschalten())
    reg.register("programme.ausschalten", "Schaltet Desktop-Programme aus und entfernt, was das Einschalten "
                 "installiert hat. Läuft im Hintergrund.",
                 [Param("auch_programme", "wahl", "ja = installierte Programme mit löschen, nein = für später behalten",
                        werte=["ja", "nein"])],
                 lambda auch_programme: zu() or prg().ausschalten(auch_programme == "ja"))
    programm = Param("kennung", "text", "Kennung des Programms (Flatpak-ID, z. B. org.gnome.Calculator)", max_len=255)
    reg.register("programm.installieren", "Installiert ein Programm von Flathub und sperrt seine Rechte (nur mit "
                 "Wayland-Fenster). Läuft im Hintergrund, Stand in programme.status.", [programm],
                 lambda kennung: prg().installieren(kennung))
    reg.register("programm.entfernen", "Entfernt ein installiertes Programm samt seinen Daten und nicht mehr "
                 "gebrauchten Laufzeiten. Läuft im Hintergrund.", [programm],
                 lambda kennung: zu(kennung) or prg().entfernen(kennung))
    reg.register("programm.oeffnen", "Öffnet ein installiertes Programm als Kachel (ein offenes kommt nach vorn).",
                 [programm, ausgabe], lambda kennung, ausgabe=None: core.open_programm(kennung, ausgabe))
    reg.register("programm.rechte", "Zeigt die angeforderten Rechte eines installierten Programms und was davon "
                 "nach den Sperren des Systems wirkt.", [programm], lambda kennung: prg().rechte(kennung))
    reg.register("programm.netz_erlauben", "Erlaubt einem installierten Programm Netz oder nimmt es wieder.",
                 [programm, Param("an", "wahl", "an oder aus", werte=["an", "aus"])],
                 lambda kennung, an: prg().netz_erlauben(kennung, an == "an"))

    # Einrichtung beim ersten Start (Schritt 10): Seite mit eigener Rolle; erneut starten aus den Einstellungen.
    def einr():
        if einrichtung is None:
            raise ApiError(501, "not_available", "Einrichtung nicht verfügbar")
        return einrichtung
    reg.register("einrichtung.abschliessen", "Beendet die Einrichtung (erster Start) und zeigt den Desktop.", [],
                 lambda: einr().abschliessen())
    reg.register("einrichtung.starten", "Startet die Einrichtung erneut (Sprache, Tastatur, Zeitzone, Netz, "
                 "Passwort).", [], lambda: einr().starten())

    # Apps (G): fester Katalog, eigene Apps als System-Kachel, Web-Apps als normale Kachel
    from . import apps
    def app_namen():
        return list(apps.NAMEN) + list(core.apps.kennungen() if core.apps is not None else ())
    # Öffnen aus dem Store (PLAN.md 3n): feld=store ersetzt die Store-Kachel wie ein Link im selben Tab (Zurück holt
    # den Store mit derselben Suche); ohne: daneben bzw. wie bisher
    feld = Param("feld", "wahl", "store: im Feld der Store-Kachel (sie geht, Zurück holt sie wieder); daneben "
                 "(Standard): im nächsten freien Feld", pflicht=False, werte=["store", "daneben"])

    def im_feld(feld):
        return core.system_kachel("store") if feld == "store" else None
    reg.register("app.oeffnen", "Öffnet eine mitgelieferte oder installierte App (eine offene kommt nach vorn).",
                 [Param("name", "wahl", "Name der App", werte=app_namen), ausgabe, feld],
                 lambda name, ausgabe=None, feld=None: apps.oeffnen(core, name, ausgabe, ersetze=im_feld(feld)))
    # App-Store (PLAN.md 3c): installierte Apps (meine_apps), Suchen und Installieren über GitHub (store)
    kennung = Param("name", "text", "Kennung der installierten App (onectl apps)", max_len=63)
    reg.register("app.entfernen", "Entfernt eine installierte App samt ihren Daten (localStorage usw.).",
                 [kennung], lambda name: apps.entfernen(core, name))
    reg.register("app.zuruecksetzen", "Setzt eine installierte App auf die vorherige Version zurück.",
                 [kennung, Param("version", "text", "Nur, wenn die vorherige Version diese ist (wie angezeigt); sonst "
                                 "409 stale", pflicht=False, max_len=32)],
                 lambda name, version=None: apps.zuruecksetzen(core, name, version))

    def laden():
        if store is None:
            raise ApiError(501, "not_available", "App-Store nicht verfügbar")
        return store
    from .store import MAX_SUCHTEXT
    repo = Param("repo", "text", "Repo auf GitHub: besitzer/repo oder https://github.com/besitzer/repo", max_len=300)
    reg.register("store.suchen", "Sucht auf GitHub (öffentliche Repos, nicht archiviert); ohne Suchwörter: die Apps "
                 "für One Humanity (Topic onehumanity-app).",
                 [Param("text", "text", "Suchwörter; ohne: alle Apps", pflicht=False, max_len=MAX_SUCHTEXT)],
                 lambda text=None: laden().suchen(text))
    # Mitgeliefert (8.12.): die Apps aus dem Katalog im Store, über den Treffern von GitHub; ohne GitHub, also auch
    # offline und ohne Limit
    reg.register("store.mitgeliefert", "Listet die mitgelieferten Apps, wie der App-Store sie zeigt (ohne "
                 "Einstellungen, App-Store und Inbox); mit Suchwörtern nur passende. Fragt nicht GitHub.",
                 [Param("text", "text", "Suchwörter; ohne: alle", pflicht=False, max_len=MAX_SUCHTEXT)],
                 lambda text=None: {"apps": apps.mitgeliefert(text, core.extra_state.get("sprache", lambda: "de")())})
    reg.register("store.web_oeffnen", "Öffnet die Webseite eines gezeigten Treffers (Homepage oder GitHub Pages, wie "
                 "Suche oder Details sie zeigten) oder die Seite des Repos auf GitHub als Web-Kachel.",
                 [repo, Param("ziel", "wahl", "webseite (Standard) oder github", pflicht=False,
                              werte=["webseite", "github"]), ausgabe, feld],
                 lambda repo, ziel="webseite", ausgabe=None, feld=None:
                 core.open_tile(laden().web_adresse(repo, ziel), ausgabe, ersetze=im_feld(feld)))
    reg.register("store.details", "Zeigt ein Repo mit neuestem Release, Prüfsumme und Manifest (auch ohne Topic: "
                 "dann unbekannte Quelle).", [repo], lambda repo: laden().details(repo))
    reg.register("app.installieren", "Installiert ein angezeigtes Release (store.details) mit der angezeigten "
                 "Prüfsumme.",
                 [repo, Param("release", "text", "Tag des Releases, z. B. v1.2.0", max_len=40),
                  Param("sha256", "text", "SHA-256 des Pakets, wie angezeigt", max_len=64)],
                 lambda repo, release, sha256: laden().installieren(repo, release, sha256))
    reg.register("app.aktualisieren", "Installiert das zuletzt angezeigte neuere Release einer App; die bisherige "
                 "Version bleibt für Zurücksetzen.", [kennung], lambda name: laden().aktualisieren(name))
    reg.register("store.updates", "Zeigt neuere Releases der installierten Apps (Updates); mit pruefen=ja sieht der "
                 "Store vorher bei GitHub nach (eine Abfrage je App, 10 Minuten zwischengespeichert).",
                 [Param("pruefen", "wahl", "ja = jetzt nachsehen; sonst nur das zuletzt Gefundene", pflicht=False,
                        werte=["ja", "nein"])],
                 lambda pruefen="nein": laden().updates(pruefen == "ja"))

    # Store-Kachel (A5): System-Kachel mit eigener Rolle; „Im App-Store suchen“ der zentralen Suche kommt hierher
    def store_oeffnen(text=None, repo=None, ausgabe=None):
        laden().anfrage_zeigen(text, repo)
        offen = [t for t in core.tile_list() if t.get("art") == "store"]
        if offen:
            return core.focus_tile(offen[0]["id"])
        return core.open_tile(None, ausgabe, art="store")
    reg.register("store.oeffnen", "Öffnet die Store-Kachel (oder holt sie nach vorn); mit text sucht sie, mit repo "
                 "zeigt sie dieses Repo.",
                 [Param("text", "text", "Suchwörter", pflicht=False, max_len=MAX_SUCHTEXT),
                  Param("repo", "text", "Repo auf GitHub: besitzer/repo oder https://github.com/besitzer/repo",
                        pflicht=False, max_len=300), ausgabe], store_oeffnen)

    def noz():
        if notizen is None:
            raise ApiError(501, "not_available", "Notizen nicht verfügbar")
        return notizen
    notizname = Param("name", "text", "Dateiname der Notiz (.txt oder .md)", max_len=255)
    reg.register("notiz.speichern", "Speichert eine Notiz (ohne Namen: neue Notiz, benannt nach der ersten Zeile; "
                 "ein automatischer Name folgt ihr).",
                 [Param("text", "text", "Inhalt", max_len=100000, freitext=True),
                  Param("name", "text", "Dateiname; leer = neue Notiz", pflicht=False, max_len=255)],
                 lambda text, name=None: noz().speichern(text, name))
    reg.register("notiz.umbenennen", "Benennt eine Notiz um (Endung bleibt).",
                 [notizname, Param("neu", "text", "Neuer Name ohne Endung", max_len=200)],
                 lambda name, neu: noz().umbenennen(name, neu))
    reg.register("notiz.loeschen", "Legt eine Notiz in den Papierkorb.", [notizname],
                 lambda name: noz().loeschen(name))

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
        if t.get("art") == "programm":
            return favs().add_programm(t["programm"], t.get("titel"))
        if t.get("art", "web") != "web":
            raise ApiError(409, "not_a_web_tile", "Als Favorit merken geht nur bei Webseiten und Programmen")
        return favs().add_tile(t["current_url"], feld=t["slot"])

    def fav_toggle():
        t = core.active_tile()
        if t.get("art") == "programm":
            return favs().toggle_programm(t["programm"], t.get("titel"))
        if t.get("art", "web") != "web":
            raise ApiError(409, "not_a_web_tile", "Als Favorit merken geht nur bei Webseiten und Programmen")
        return favs().toggle_tile(t["current_url"], feld=t["slot"])

    def fav_open(nummer):
        f = favs().get(nummer)
        if f["typ"] == "raum":
            return {"favorit": nummer, "raum": ws().load_saved(f["name"])}
        if f["typ"] == "programm":
            return {"favorit": nummer, "kachel": core.open_programm(f["kennung"])}
        feld = f.get("feld")
        if feld is not None and feld >= core.slot_count_on(None):
            feld = None  # Feld gibt es im aktuellen Layout nicht: nächstes freies Feld
        return {"favorit": nummer, "kachel": core.open_tile(f["url"], None, slot=feld)}

    reg.register("favorit.hinzufuegen",
                 "Merkt die aktive Kachel (aktuelle Adresse und Feld) als Favorit, oder einen gespeicherten Arbeitsraum.",
                 [Param("raum", "text", "Name eines gespeicherten Arbeitsraums statt der aktiven Kachel",
                        pflicht=False, max_len=64)], fav_add)
    reg.register("favorit.umschalten",
                 "Stern der Leiste: merkt die aktive Kachel als Favorit, oder entfernt ihn, wenn ihre Adresse schon "
                 "einer ist.", [], fav_toggle)
    reg.register("favorit.oeffnen", "Öffnet einen Favoriten (Kachel, Programm oder Arbeitsraum).", [nummer], fav_open)
    reg.register("favorit.entfernen", "Entfernt einen Favoriten aus der Liste.", [nummer],
                 lambda nummer: favs().remove(nummer))
    return reg
