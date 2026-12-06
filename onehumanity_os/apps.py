"""Mitgelieferte Apps (G): ein fester Katalog, keine Installation.

Zwei Sorten, beide als Kachel:
- eigene Apps des Daemons (art = System-Kachel): Notizen und Rechner laufen offline, Dateien,
  Einstellungen und der App-Store (A5) sind die bekannten System-Kacheln;
- Web-Apps (url): quelloffene oder datensparsame Dienste, die ohne Konto im Browser laufen. Sie sind ganz
  normale Web-Kacheln (eigener Prozess, eigenes Profil im RAM, Netzsperre) – nichts davon wird installiert.

Auswahl (in der VM mit cog 0.18.5 geöffnet und geprüft, siehe docs/apps.md): CryptPad (Ende-zu-Ende
verschlüsselt, quelloffen, Betreiber XWiki SAS, Frankreich) für Dokument, Tabelle, Präsentation und Aufgaben;
Excalidraw (MIT) als Whiteboard; diagrams.net (Apache-2.0); OpenStreetMap; Wikipedia. Keine Bildbearbeitung:
cog kann weder Dateien hochladen noch herunterladen (docs/webview.md) – ein Bildprogramm ohne Öffnen und
Speichern wäre nutzlos.

Was ein Dienst speichert, liegt bei ihm bzw. im Kachel-Profil – und das Profil liegt im RAM: Nach dem Schließen
der Kachel ist es weg. Favoriten helfen bei diesen Apps nicht: Sie merken die zuletzt geladene Adresse, die
Apps ändern danach nur noch den #-Teil (docs/api.md, "Aktuelle URL"). Darauf weist "hinweis" hin: Die Leiste
zeigt ihn nach dem Öffnen kurz an (state.meldung, Klasse Meldung).
"""
from __future__ import annotations

import threading

from .core import ApiError
from .urlcheck import check_url

# Hinweise, kurz (die Leiste zeigt sie in einer Zeile). Belegt: Das Profil liegt im RAM und wird beim Ende der
# Kachel gelöscht (tiles.py); Downloads gehen in cog nicht (docs/webview.md, F3). CryptPad: Mit Konto liegen
# die Dokumente im CryptDrive beim Dienst und sind nach dem Anmelden wieder da.
HINWEIS_CRYPTPAD = "Ohne CryptPad-Konto nach dem Schließen nicht mehr auffindbar"
HINWEIS_RAM = "Bleibt nur, bis die Kachel geschlossen wird"

# name, titel, beschreibung, art | url, farbe (Symbol), zeichen (Symbol), stichwoerter, hinweis
APPS = [
    {"name": "notizen", "titel": "Notizen", "art": "notizen", "farbe": "#ffb800", "zeichen": "N",
     "beschreibung": "Texte schreiben – offline, gespeichert in Dateien › Notizen",
     "stichwoerter": "notiz text schreiben editor memo word"},
    {"name": "dokument", "titel": "Dokument", "url": "https://cryptpad.fr/doc/", "farbe": "#2b579a", "zeichen": "W",
     "beschreibung": "Textverarbeitung (CryptPad, verschlüsselt)",
     "stichwoerter": "word text brief dokument docx office textverarbeitung",
     "hinweis": HINWEIS_CRYPTPAD},
    {"name": "tabelle", "titel": "Tabelle", "url": "https://cryptpad.fr/sheet/", "farbe": "#1f7244", "zeichen": "X",
     "beschreibung": "Tabellenkalkulation (CryptPad, verschlüsselt)",
     "stichwoerter": "excel tabelle rechnen xlsx office kalkulation",
     "hinweis": HINWEIS_CRYPTPAD},
    {"name": "praesentation", "titel": "Präsentation", "url": "https://cryptpad.fr/presentation/",
     "farbe": "#c43e1c", "zeichen": "P", "beschreibung": "Folien (CryptPad, verschlüsselt)",
     "stichwoerter": "powerpoint folien praesentation vortrag pptx office",
     "hinweis": HINWEIS_CRYPTPAD},
    {"name": "aufgaben", "titel": "Aufgaben", "url": "https://cryptpad.fr/kanban/", "farbe": "#8a52d6",
     "zeichen": "✓", "beschreibung": "Kanban-Board (CryptPad, verschlüsselt)",
     "stichwoerter": "todo aufgaben kanban liste planen board", "hinweis": HINWEIS_CRYPTPAD},
    {"name": "whiteboard", "titel": "Whiteboard", "url": "https://excalidraw.com/", "farbe": "#6965db",
     "zeichen": "✎", "beschreibung": "Skizzen und Ideen (Excalidraw)",
     "stichwoerter": "zeichnen skizze whiteboard tafel malen excalidraw", "hinweis": HINWEIS_RAM},
    {"name": "diagramm", "titel": "Diagramm", "url": "https://app.diagrams.net/", "farbe": "#f08705",
     "zeichen": "◇", "beschreibung": "Flussdiagramme und Pläne (diagrams.net)",
     "stichwoerter": "diagramm flussdiagramm visio uml plan drawio", "hinweis": HINWEIS_RAM},
    {"name": "karten", "titel": "Karten", "url": "https://www.openstreetmap.org/", "farbe": "#2fa84f",
     "zeichen": "⌖", "beschreibung": "Stadtpläne und Routen (OpenStreetMap)",
     "stichwoerter": "karte map route navi stadtplan osm"},
    {"name": "wikipedia", "titel": "Wikipedia", "url": "https://de.wikipedia.org/", "farbe": "#54595d",
     "zeichen": "W", "beschreibung": "Die freie Enzyklopädie",
     "stichwoerter": "wiki wissen lexikon enzyklopaedie nachschlagen"},
    {"name": "rechner", "titel": "Rechner", "art": "rechner", "farbe": "#636366", "zeichen": "=",
     "beschreibung": "Taschenrechner – offline", "stichwoerter": "rechner taschenrechner rechnen calculator"},
    {"name": "dateien", "titel": "Dateien", "art": "dateien", "farbe": "#0a84ff", "zeichen": "▤",
     "beschreibung": "Ordner, Vorschau, Papierkorb", "stichwoerter": "dateien ordner finder explorer"},
    {"name": "einstellungen", "titel": "Einstellungen", "art": "einstellungen", "farbe": "#8e8e93",
     "zeichen": "⚙", "beschreibung": "Darstellung, Ton, WLAN, Region …",
     "stichwoerter": "einstellungen system optionen konfiguration"},
    {"name": "store", "titel": "App-Store", "art": "store", "farbe": "#5e5ce6", "zeichen": "↓",
     "beschreibung": "Web-Apps aus GitHub finden und installieren",
     "stichwoerter": "app store appstore apps installieren herunterladen github programme erweitern"},
    {"name": "inbox", "titel": "Inbox", "art": "inbox", "farbe": "#30b0c7", "zeichen": "✉",
     "beschreibung": "Nachrichten des Systems: Neues, Neustart",
     "stichwoerter": "inbox nachrichten mitteilungen posteingang neuigkeiten neues changelog was ist neu neustart"},
]
NAMEN = tuple(a["name"] for a in APPS)
_NACH_NAME = {a["name"]: a for a in APPS}

# Installierte Apps (App-Store, meine_apps): Symbol aus dem Paket; bis es geladen ist, Anfangsbuchstabe auf Grau.
FARBE_INSTALLIERT = "#3a3a3c"

# Beim Laden prüfen: jede Web-App hat eine gültige https-Adresse (gleiche Prüfung wie jede Kachel).
for _a in APPS:
    if "url" in _a:
        assert _a["url"].startswith("https://") and check_url(_a["url"]) == _a["url"], _a["name"]


def katalog(installiert=None):
    """Für Suche und App-Raster: mitgelieferte Apps (feste Reihenfolge, ohne interne Felder), dahinter die
    installierten nach Titel. Titel kommen bei installierten Apps aus dem Manifest: nur als Text zeigen."""
    out = [{k: a[k] for k in ("name", "titel", "beschreibung", "farbe", "zeichen") if k in a} for a in APPS]
    for a in (installiert.liste() if installiert is not None else ()):
        out.append({"name": a["name"], "titel": a["titel"], "farbe": FARBE_INSTALLIERT,
                    "zeichen": a["titel"][:1].upper(), "installiert": True, "version": a["version"],
                    "beschreibung": "Installiert · %s · Version %s" % (a["repo"], a["version"])})
    return out


def suchquellen(installiert=None):
    """Apps für die zentrale Suche: Katalog plus Stichwörter."""
    out = []
    for a in katalog(installiert):
        if a.get("installiert"):
            stich = a["titel"] + " " + a["beschreibung"] + " app programm anwendung installiert"
        else:
            stich = stichwoerter(a["name"])
        out.append(dict(a, stichwoerter=stich))
    return out


class Meldung:
    """Kurzer Hinweis für die Leiste (state.meldung = {"nr", "text"}): nach dem Öffnen einer App mit "hinweis".
    nr zählt hoch. Die Leiste zeigt nur Meldungen, deren nr sie nach dem eigenen Start neu sieht – nach einem
    Neuladen kommt kein alter Hinweis wieder."""

    def __init__(self, core):
        self.core = core
        self._lock = threading.Lock()
        self.nr, self.text = 0, ""
        core.extra_state["meldung"] = self.state

    def setzen(self, text):
        with self._lock:
            self.nr += 1
            self.text = text
        self.core.notify()

    def state(self):
        with self._lock:
            return {"nr": self.nr, "text": self.text}


def oeffnen(core, name, ausgabe=None, meldung=None):
    """Öffnet eine App. System-Apps und installierte Apps gibt es nur einmal (eine offene kommt nach vorn)."""
    a = _NACH_NAME.get(name)
    if a is None:
        if core.apps is not None and core.apps.installiert(name):
            return core.open_app(name, ausgabe)
        raise ApiError(404, "unknown_app", "App %r gibt es nicht" % (name,))
    if "art" in a:
        offen = [t for t in core.tile_list() if t.get("art") == a["art"]]
        if offen:
            return core.focus_tile(offen[0]["id"])
        return core.open_tile(None, ausgabe, art=a["art"])
    erg = core.open_tile(a["url"], ausgabe)
    if meldung is not None and a.get("hinweis"):
        meldung.setzen(a["titel"] + ": " + a["hinweis"])
    return erg


def stichwoerter(name):
    a = _NACH_NAME[name]
    return a["titel"] + " " + a.get("stichwoerter", "") + " app programm anwendung"


def _installiert(core):
    if core.apps is None:
        raise ApiError(501, "not_available", "Installierte Apps nicht verfügbar")
    return core.apps


def entfernen(core, name):
    """Installierte App entfernen: Kachel schließen, Dateien und App-Daten löschen (meine_apps)."""
    erg = _installiert(core).entfernen(name, schliessen=lambda: core.app_schliessen(name))
    core.notify()
    return erg


def zuruecksetzen(core, name, version=None):
    """Vorherige Version wieder aktuell machen; eine offene Kachel startet am selben Platz neu. version: nur, wenn
    die vorherige Version diese ist."""
    erg = _installiert(core).zuruecksetzen(name, version)
    erg["neu_gestartet"] = core.app_neu_starten(name)
    core.notify()
    return erg
