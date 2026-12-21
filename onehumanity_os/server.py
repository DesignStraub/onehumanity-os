"""System-API des Daemons: HTTP auf 127.0.0.1 (Shell) und Unix-Socket (CLI/Tests).

TCP (Shell):  Host-Header muss exakt 127.0.0.1:PORT sein (gegen DNS-Rebinding).
              /api/*: Origin – falls vorhanden – muss http://127.0.0.1:PORT sein,
              Token im Header X-OneHumanity-Token (Vergleich mit secrets.compare_digest).
              Jedes Token gehört zu einer Rolle: "shell" (alles), "suche" (nur
              Vorschläge und die Befehle aus suche.BEFEHLE), "vorlage" (nur Variablen lesen),
              "dateien" (Dateiliste, Vorschau, Befehle aus DATEIEN_BEFEHLE), "sperre" (nur ihr Zustand,
              ihr Bild und sperre.entsperren), "store" (App-Store: installierte Apps, ihre Symbole, die Anfrage
              aus store.oeffnen und nur die Befehle aus STORE_BEFEHLE), "inbox" (nur die Befehle aus
              INBOX_BEFEHLE), "hinweis" (Hinweis „Was ist neu?“: nur inbox.oeffnen), "ansicht" (nur die Datei
              einer offenen Ansicht lesen, über deren Kennung; keine Befehle), "dateiwahl" (Dateien-Seite zum Wählen
              für eine Kachel: Dateiliste, Vorschau und nur DATEIWAHL_BEFEHLE).
Gesperrt:     Nur lesen (GET), sperre.entsperren und sperre.sperren (gleich: system.sperren) – alles andere 423,
              auch über den Socket.
              Kein CORS: Anfragen fremder Seiten (Kacheln) scheitern.
Unix (CLI):   Socket mit Rechten 0600, zusätzlich Prüfung der Peer-UID.
Beide Wege rufen dieselbe Routing-Funktion (Api.handle) auf.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import socket
import socketserver
import struct
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from . import layout as L
from . import apps
from . import suche
from .core import ApiError, bad_request

log = logging.getLogger("onehumanity_os.api")

MAX_BODY = 256 * 1024          # Notizen bis 200 KB (UTF-8) plus JSON
TOKEN_HEADER = "X-OneHumanity-Token"

CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/shell.js": ("shell.js", "text/javascript; charset=utf-8"),
    "/shell.css": ("shell.css", "text/css; charset=utf-8"),
    "/bewegung.js": ("bewegung.js", "text/javascript; charset=utf-8"),
    "/texte.js": ("texte.js", "text/javascript; charset=utf-8"),
    "/bereit.js": ("bereit.js", "text/javascript; charset=utf-8"),
    "/neuladen.js": ("neuladen.js", "text/javascript; charset=utf-8"),
    "/basis.css": ("basis.css", "text/css; charset=utf-8"),
    "/herz.svg": ("herz.svg", "image/svg+xml"),
    "/suche": ("suche.html", "text/html; charset=utf-8"),
    "/suche.js": ("suche.js", "text/javascript; charset=utf-8"),
    "/suche.css": ("suche.css", "text/css; charset=utf-8"),
    "/vorlage": ("vorlage.html", "text/html; charset=utf-8"),
    "/vorlage.js": ("vorlage.js", "text/javascript; charset=utf-8"),
    "/vorlage.css": ("vorlage.css", "text/css; charset=utf-8"),
    "/dateien": ("dateien.html", "text/html; charset=utf-8"),
    "/dateiwahl": ("dateien.html", "text/html; charset=utf-8"),     # Dateiauswahl (K4): dieselbe Seite zum Wählen
    "/dateien.js": ("dateien.js", "text/javascript; charset=utf-8"),
    "/dateien.css": ("dateien.css", "text/css; charset=utf-8"),
    "/einstellungen": ("einstellungen.html", "text/html; charset=utf-8"),
    "/einstellungen.js": ("einstellungen.js", "text/javascript; charset=utf-8"),
    "/einstellungen.css": ("einstellungen.css", "text/css; charset=utf-8"),
    "/notizen": ("notizen.html", "text/html; charset=utf-8"),
    "/notizen.js": ("notizen.js", "text/javascript; charset=utf-8"),
    "/notizen.css": ("notizen.css", "text/css; charset=utf-8"),
    "/rechner": ("rechner.html", "text/html; charset=utf-8"),
    "/rechner.js": ("rechner.js", "text/javascript; charset=utf-8"),
    "/rechner.css": ("rechner.css", "text/css; charset=utf-8"),
    "/sperre": ("sperre.html", "text/html; charset=utf-8"),
    "/sperre.js": ("sperre.js", "text/javascript; charset=utf-8"),
    "/sperre.css": ("sperre.css", "text/css; charset=utf-8"),
    "/einrichtung": ("einrichtung.html", "text/html; charset=utf-8"),
    "/einrichtung.js": ("einrichtung.js", "text/javascript; charset=utf-8"),
    "/zeitzonen.js": ("zeitzonen.js", "text/javascript; charset=utf-8"),
    "/einrichtung.css": ("einrichtung.css", "text/css; charset=utf-8"),
    "/store": ("store.html", "text/html; charset=utf-8"),
    "/store.js": ("store.js", "text/javascript; charset=utf-8"),
    "/store.css": ("store.css", "text/css; charset=utf-8"),
    "/inbox": ("inbox.html", "text/html; charset=utf-8"),
    "/inbox.js": ("inbox.js", "text/javascript; charset=utf-8"),
    "/inbox.css": ("inbox.css", "text/css; charset=utf-8"),
    "/hinweis": ("hinweis.html", "text/html; charset=utf-8"),
    "/hinweis.js": ("hinweis.js", "text/javascript; charset=utf-8"),
    "/hinweis.css": ("hinweis.css", "text/css; charset=utf-8"),
    "/ansicht": ("ansicht.html", "text/html; charset=utf-8"),
    "/ansicht.js": ("ansicht.js", "text/javascript; charset=utf-8"),
    "/ansicht.css": ("ansicht.css", "text/css; charset=utf-8"),
}
# Dateien, Sperr-Seite und Einstellungen zeigen Bilder als blob:-URL (vom eigenen fetch, nie von fremden Quellen).
_CSP_BLOB = CSP.replace("img-src 'self'", "img-src 'self' blob:")
# Die Suche und der App-Store zeigen die Symbole installierter Apps ebenso (GET /api/apps/<kennung>/symbol, dann blob:).
# Ansicht (7.12.): Bilder als blob: wie oben. Eine PDF zeigt WebKits eingebauter Betrachter: Die Seite navigiert
# sich auf eine blob:-Adresse, und dieses Dokument erbt die CSP der Seite. Der Betrachter setzt Stile inline; mit
# style-src 'self' bliebe er 300 x 150 px klein (in der VM geprüft). Skripte bleiben 'self'; die Seite setzt Inhalte
# nur mit textContent, nie als HTML.
_CSP_ANSICHT = _CSP_BLOB.replace("style-src 'self'", "style-src 'self' 'unsafe-inline'")
CSP_SEITE = {"/dateien": _CSP_BLOB, "/dateiwahl": _CSP_BLOB, "/sperre": _CSP_BLOB, "/einstellungen": _CSP_BLOB, "/suche": _CSP_BLOB,
             "/store": _CSP_BLOB, "/ansicht": _CSP_ANSICHT}
ROLES = ("shell", "suche", "vorlage", "dateien", "einstellungen", "notizen", "rechner", "sperre", "einrichtung",
         "store", "inbox", "hinweis", "ansicht", "dateiwahl")
# Gesperrt nimmt der Daemon nur diese Befehle an (und GET-Anfragen); alles andere: 423.
OHNE_ENTSPERREN = frozenset(["sperre.entsperren", "sperre.sperren", "system.sperren"])
SPERRE_BEFEHLE = frozenset(["sperre.entsperren"])
# Einrichtung (erster Start): nur diese Befehle darf ihre Seite ausführen. Solange sie läuft, nimmt der Daemon von
# allen anderen (Rollen, Socket, Tastenkürzel) nur GET und diese Befehle an; alles andere: 423 setup_running.
EINRICHTUNG_BEFEHLE = frozenset(["sprache.setzen", "tastatur.setzen", "wlan.verbinden", "zeit.synchronisieren",
                                 "zeitzone.setzen", "passwort.setzen", "einrichtung.abschliessen"])
OHNE_EINRICHTUNG = frozenset(["sperre.sperren", "system.sperren", "sperre.entsperren", "einrichtung.abschliessen",
                              "einrichtung.starten"])
# Nur diese Befehle darf die Notizen-App ausführen; der Rechner darf gar nichts (rechnet nur im Browser).
NOTIZEN_BEFEHLE = frozenset(["notiz.speichern", "notiz.umbenennen", "notiz.loeschen"])
# Nur diese Befehle darf die Store-Kachel ausführen (A5, A6). Alles von GitHub geht über den Daemon.
# Ein Update installiert die Seite mit app.installieren (genau das gezeigte Release und die gezeigte Prüfsumme).
# store.mitgeliefert (8.12.): die mitgelieferten Apps zum Öffnen (app.oeffnen), nur lesen, ohne GitHub.
STORE_BEFEHLE = frozenset(["store.suchen", "store.details", "store.updates", "store.web_oeffnen", "app.installieren",
                           "app.zuruecksetzen", "app.entfernen", "app.oeffnen", "store.mitgeliefert"])
# Nur diese Befehle darf die Inbox ausführen (Updater U6b): lesen, gelesen, entfernen; dazu „Jetzt neu starten“
# bei „Neustart empfohlen“ und der Weg in Einstellungen › Updates. Nachrichten schreibt nur der Daemon selbst.
# App-Updates (U7b): „Alle installieren“ und „Ansehen“ (Store-Kachel mit dem Repo, bei neuen Rechten).
INBOX_BEFEHLE = frozenset(["inbox.liste", "inbox.gelesen", "inbox.entfernen", "energie.neustart",
                           "einstellungen.oeffnen", "update.apps_installieren", "store.oeffnen"])
# Der Hinweis „Was ist neu?“ (Updater U6b) darf nur die Inbox öffnen.
HINWEIS_BEFEHLE = frozenset(["inbox.oeffnen"])
# Nur diese Befehle darf die Dateien-Kachel ausführen. datei.oeffnen: in einer Ansicht (7.12.). Seit 8.12. Ordner in
# Ordnern: Ordner umbenennen, verschieben, kopieren, löschen; Dateien kopieren; Papierkorb entfernen und leeren.
DATEIEN_BEFEHLE = frozenset(["ordner.anlegen", "datei.umbenennen", "datei.verschieben", "datei.loeschen",
                             "datei.wiederherstellen", "datei.oeffnen", "datei.ziehen", "datei.ablegen",
                             "datei.kopieren", "ordner.umbenennen", "ordner.verschieben", "ordner.kopieren",
                             "ordner.loeschen", "papierkorb.entfernen", "papierkorb.leeren"])
# Dateiauswahl (K4): Die Dateien-Seite zum Wählen darf nur lesen und die Wahl zurückgeben oder abbrechen.
DATEIWAHL_BEFEHLE = frozenset(["dateiwahl.waehlen", "dateiwahl.abbrechen"])
# Nur diese Befehle darf die Einstellungs-Kachel ausführen.
EINSTELLUNGEN_BEFEHLE = frozenset(["ton.setzen", "ton.stumm", "helligkeit.setzen", "wlan.verbinden", "wlan.trennen",
                                   "energie.neustart", "energie.ausschalten", "energieprofil.setzen",
                                   "bildschirm.automatisch", "stromsparen.setzen", "suchmaschine.setzen",
                                   "darstellung.setzen", "darstellung.groesse", "tastatur.setzen", "zeitzone.setzen", "sprache.setzen", "zeit.synchronisieren",
                                   "leiste.setzen", "leiste.zuruecksetzen", "bluetooth.schalten", "bluetooth.suchen",
                                   "bluetooth.verbinden", "bluetooth.trennen", "bluetooth.entfernen",
                                   "sperre.sperren", "sperre.automatisch", "sperre.hintergrund", "sperre.bild",
                                   "passwort.setzen", "passwort.entfernen", "konto.abmelden",
                                   "konto.sitzungen_entfernen", "cache.schalten", "cache.leeren",
                                   "einrichtung.starten", "update.zuruecksetzen", "update.verlauf",
                                   "update.pruefen", "update.kanal", "update.apps_installieren",
                                   "update.apps_automatisch", "store.oeffnen", "oeffnen.setzen",
                                   "programme.status", "programme.einschalten", "programme.ausschalten"])


class Roh:
    """Antwort ohne JSON (Vorschau): Bytes mit festem Content-Type."""

    def __init__(self, data, ctype):
        self.data, self.ctype = data, ctype
_ID = r"(?P<id>[A-Za-z0-9_-]{1,64})"
_NAME = r"(?P<name>[A-Za-z0-9_.-]{1,64})"
_CMD = r"(?P<cmd>[^/]{1,80})"  # Prüfung in der Registry (klare Meldung)
_KENNUNG = r"(?P<kennung>[a-z0-9-]{1,63})"   # installierte App (urlcheck.gueltige_kennung prüft genau)


class Api:
    """Transportneutrales Routing: (Methode, Pfad, Query, Body) -> (Status, Objekt)."""

    def __init__(self, core, workspaces=None, registry=None, vorlage=None, eigene_layouts=None, dateien=None,
                 einstellungen=None, notizen=None, sperre=None, einrichtung=None, store=None):
        self.core = core
        self.store = store
        self.sperre = sperre
        self.einrichtung = einrichtung
        self.notizen = notizen
        self.einstellungen = einstellungen
        self.dateien = dateien
        self.vorlage = vorlage
        self.eigene_layouts = eigene_layouts
        self.ws = workspaces
        self.reg = registry
        r = re.compile
        self.routes = [
            ("GET", r(r"^/api/state$"), self.get_state),
            ("POST", r(r"^/api/bereit$"), self.post_bereit),
            ("POST", r(r"^/api/tiles$"), self.post_tile),
            ("DELETE", r(r"^/api/tiles/%s$" % _ID), self.delete_tile),
            ("POST", r(r"^/api/tiles/%s/focus$" % _ID), self.focus_tile),
            ("POST", r(r"^/api/tiles/%s/cycle$" % _ID), self.cycle_tile),
            ("POST", r(r"^/api/tiles/%s/move$" % _ID), self.move_tile),
            ("POST", r(r"^/api/outputs/%s/layout$" % _NAME), self.set_layout),
            ("POST", r(r"^/api/outputs/%s/shell-focus$" % _NAME), self.shell_focus),
            ("GET", r(r"^/api/workspace$"), self.get_workspace),
            ("PUT", r(r"^/api/workspace$"), self.put_workspace),
            ("GET", r(r"^/api/workspaces$"), self.list_workspaces),
            ("POST", r(r"^/api/workspaces/%s$" % _NAME), self.save_workspace),
            ("POST", r(r"^/api/workspaces/%s/load$" % _NAME), self.load_workspace),
            ("GET", r(r"^/api/befehle$"), self.list_commands),
            ("POST", r(r"^/api/befehle/%s$" % _CMD), self.run_command),
            ("GET", r(r"^/api/suche$"), self.get_suche),
            ("GET", r(r"^/api/suche/zustand$"), self.get_suche_zustand),
            ("GET", r(r"^/api/vorlage$"), self.get_vorlage),
            ("GET", r(r"^/api/variablen$"), self.get_variablen),
            ("GET", r(r"^/api/layouts$"), self.get_layouts),
            ("GET", r(r"^/api/dateien$"), self.get_dateien),
            ("GET", r(r"^/api/dateien/inhalt$"), self.get_datei_inhalt),
            ("GET", r(r"^/api/ansicht/%s$" % _ID), self.get_ansicht),
            ("GET", r(r"^/api/ansicht/%s/inhalt$" % _ID), self.get_ansicht_inhalt),
            ("GET", r(r"^/api/einstellungen$"), self.get_einstellungen),
            ("GET", r(r"^/api/einstellungen/wlan$"), self.get_wlan_netze),
            ("GET", r(r"^/api/einstellungen/zeitzonen$"), self.get_zeitzonen),
            ("GET", r(r"^/api/einstellungen/bereich$"), self.get_einstellungen_bereich),
            ("GET", r(r"^/api/notizen$"), self.get_notizen),
            ("GET", r(r"^/api/notizen/inhalt$"), self.get_notiz),
            ("GET", r(r"^/api/sperre$"), self.get_sperre),
            ("GET", r(r"^/api/sperre/bild$"), self.get_sperre_bild),
            ("GET", r(r"^/api/einstellungen/bilder$"), self.get_einstellungen_bilder),
            ("GET", r(r"^/api/einrichtung$"), self.get_einrichtung),
            ("GET", r(r"^/api/apps$"), self.get_apps),
            ("GET", r(r"^/api/apps/%s/symbol$" % _KENNUNG), self.get_app_symbol),
            ("GET", r(r"^/api/store/anfrage$"), self.get_store_anfrage),
        ]
        # Erlaubte Endpunkte je eingeschränkter Rolle. "suche": Befehle zusätzlich nur aus suche.BEFEHLE.
        # "vorlage": nur lesend die Variablen (kein Zustand, keine Befehle).
        self.role_routes = {
            "suche": (self.run_command, self.get_suche, self.get_suche_zustand, self.get_vorlage, self.get_layouts,
                      self.get_app_symbol),
            "vorlage": (self.get_variablen, self.post_bereit),
            "dateien": (self.get_dateien, self.get_datei_inhalt, self.run_command, self.post_bereit),
            "einstellungen": (self.get_einstellungen, self.get_wlan_netze, self.get_zeitzonen,
                              self.get_einstellungen_bereich, self.get_einstellungen_bilder, self.get_sperre_bild,
                              self.run_command, self.post_bereit),
            "notizen": (self.get_notizen, self.get_notiz, self.run_command, self.post_bereit),
            "rechner": (self.post_bereit,),
            "sperre": (self.get_sperre, self.get_sperre_bild, self.run_command),
            "einrichtung": (self.get_einrichtung, self.get_wlan_netze, self.get_zeitzonen, self.run_command),
            "store": (self.get_store_anfrage, self.get_apps, self.get_app_symbol, self.run_command, self.post_bereit),
            "inbox": (self.run_command, self.post_bereit),
            "hinweis": (self.run_command,),
            "ansicht": (self.get_ansicht, self.get_ansicht_inhalt, self.post_bereit),
            "dateiwahl": (self.get_dateien, self.get_datei_inhalt, self.run_command),   # kein bereit: ein Dialog
        }
        self.role_befehle = {"suche": suche.BEFEHLE, "dateien": DATEIEN_BEFEHLE,
                             "einstellungen": EINSTELLUNGEN_BEFEHLE, "notizen": NOTIZEN_BEFEHLE,
                             "sperre": SPERRE_BEFEHLE, "einrichtung": EINRICHTUNG_BEFEHLE, "store": STORE_BEFEHLE,
                             "inbox": INBOX_BEFEHLE, "hinweis": HINWEIS_BEFEHLE, "dateiwahl": DATEIWAHL_BEFEHLE}

    def handle(self, method, path, query, body, role="admin"):
        allowed = False
        for m, rx, fn in self.routes:
            mt = rx.match(path)
            if mt:
                allowed = True
                if m == method:
                    erlaubt = self.role_routes.get(role)
                    if erlaubt is not None and (fn not in erlaubt or (fn == self.run_command and mt.group("cmd")
                                                                      not in self.role_befehle.get(role, ()))):
                        return 403, {"error": {"code": "forbidden", "message": "für diese Seite nicht erlaubt"}}
                    # "bereit" (Vorschlag 10) ändert nichts außer dem Zeitpunkt, zu dem ein Fenster sichtbar wird:
                    # auch gesperrt und während der Einrichtung; die Rolle sagt, welche Art von Kachel meldet.
                    if fn == self.post_bereit:
                        return fn(role)
                    # Gesperrt: nichts ändern außer Entsperren/Sperren – gilt für jede Rolle und den Socket
                    # (Tastenkürzel laufen über commands.Tastenkuerzel ebenfalls hier durch).
                    if method != "GET" and getattr(self.core, "gesperrt", False) and not (
                            fn == self.run_command and mt.group("cmd") in OHNE_ENTSPERREN):
                        return 423, {"error": {"code": "locked", "message": "Das Gerät ist gesperrt"}}
                    # Einrichtung läuft (erster Start): nur ihre Seite ändert etwas – Tastenkürzel, Leiste und
                    # Socket bekommen 423, außer Sperren/Entsperren und Abschließen/erneut Starten.
                    if method != "GET" and getattr(self.core, "einrichtung", False) and role != "einrichtung" \
                            and not (fn == self.run_command and mt.group("cmd") in OHNE_EINRICHTUNG):
                        return 423, {"error": {"code": "setup_running", "message": "Die Einrichtung läuft"}}
                    try:
                        return fn(mt.groupdict(), query, body)
                    except ApiError as e:
                        return e.status, {"error": dict(e.extra, code=e.code, message=e.message)}
        if allowed:
            return 405, {"error": {"code": "method_not_allowed", "message": "Methode nicht erlaubt"}}
        return 404, {"error": {"code": "not_found", "message": "Unbekannter Pfad"}}

    # --- Endpunkte ---------------------------------------------------------
    def _need_vorlage(self):
        if self.vorlage is None:
            raise ApiError(501, "not_available", "Vorlage nicht verfügbar")
        return self.vorlage

    def get_vorlage(self, _p, _q, _b):
        return 200, self._need_vorlage().fuer_bearbeiten()

    def get_variablen(self, _p, _q, _b):
        return 200, self._need_vorlage().fuer_kachel()

    def _need_dateien(self):
        if self.dateien is None:
            raise ApiError(501, "not_available", "Dateien nicht verfügbar")
        return self.dateien

    def get_dateien(self, _p, query, _b):
        """Liste, Papierkorb und Auswahl. Mit seit=<version>: wartet bis zu 25 s auf eine Änderung."""
        try:
            seit = int(query.get("seit", "-1"))
        except ValueError:
            raise bad_request("bad_since", "seit muss eine Zahl sein")
        stand = self._need_dateien().warte(seit, timeout=0 if seit < 0 else 25.0)
        # Standard-Öffner (oeffnen.py): Typen, für die die Seite „Öffnen“ zeigt (Ansicht, gewählte App oder eine
        # App zur Wahl: dann sagt datei.oeffnen, wo man wählt)
        return 200, dict(stand, oeffnen=self._oeffenbar())

    def _oeffenbar(self, wirksam=False):
        """Typen, die sich öffnen lassen (wirksam: gerade, sonst auch mit einer App, die man erst wählen muss)."""
        from . import ansicht as A
        o = getattr(self.core, "oeffnen", None)
        if o is None:
            return list(A.TYPEN)
        return [t["typ"] for t in o.optionen() if (t["wahl"] if wirksam else t["optionen"])]

    def get_datei_inhalt(self, _p, query, _b):
        """Vorschau: Bilder als Bytes (fester Bild-Typ, nie SVG), Text als JSON (höchstens 256 KB)."""
        from . import dateien as D
        d = self._need_dateien()
        ordner, name = query.get("ordner"), query.get("name")
        if ordner is None or name is None:
            raise bad_request("bad_params", "ordner und name erwartet")
        D.pruefe_ordner(ordner)
        typ = D.typ(D.pruefe_name(name))
        if typ == "bild":
            data, _t, mime, ab = d.inhalt(ordner, name, limit=D.MAX_BILD)
            if ab or mime is None:
                raise ApiError(413, "too_large", "Bild zu groß für die Vorschau")
            return 200, Roh(data, mime)
        if typ == "text":
            data, _t, _m, ab = d.inhalt(ordner, name)
            return 200, {"text": data.decode("utf-8", "replace"), "abgeschnitten": ab}
        d.inhalt(ordner, name, limit=0)     # erst Pfad prüfen (Ordner, Datei, kein Symlink), dann 415
        raise ApiError(415, "no_preview", "Keine Vorschau für diesen Dateityp")

    def get_ansicht(self, p, _q, _b):
        """Ansicht (7.12.): welche Datei sie zeigt (Name, Anzeige-Name, Typ, Ordner)."""
        from . import dateien as D
        a = self.core.ansicht_datei(p["id"])
        return 200, {"name": a["name"], "anzeige": D.anzeige(a["name"]), "typ": a["typ"], "ordner": a["ordner"]}

    def get_ansicht_inhalt(self, p, _q, _b):
        """Inhalt der Datei einer offenen Ansicht: Bild und PDF als Bytes mit festem Typ (Bild höchstens 16 MB, PDF
        32 MB, sonst 413), Text als JSON (höchstens 1 MB, der Rest abgeschnitten). Nur Dateien, die man geöffnet hat:
        die Kennung kennt nur der Daemon und die Seite dieser Ansicht."""
        from . import ansicht as A
        from . import dateien as D
        a = self.core.ansicht_datei(p["id"])
        d = self._need_dateien()
        if a["typ"] == "bild":
            data, _t, mime, ab = d.inhalt(a["ordner"], a["name"], limit=D.MAX_BILD)
            if ab or mime is None:
                raise ApiError(413, "too_large", "Das Bild ist zu groß (höchstens 16 MB)")
            return 200, Roh(data, mime)
        if a["typ"] == "pdf":
            data, _t, _m, ab = d.inhalt(a["ordner"], a["name"], limit=A.MAX_PDF)
            if ab:
                raise ApiError(413, "too_large", "Die PDF ist zu groß (höchstens 32 MB)")
            return 200, Roh(data, "application/pdf")
        if a["typ"] == "text":
            data, _t, _m, ab = d.inhalt(a["ordner"], a["name"], limit=A.MAX_TEXT)
            return 200, {"text": data.decode("utf-8", "replace"), "abgeschnitten": ab}
        raise ApiError(415, "cannot_open", "Dateien dieses Typs lassen sich nicht öffnen")

    def _need_einstellungen(self):
        if self.einstellungen is None:
            raise ApiError(501, "not_available", "Einstellungen nicht verfügbar")
        return self.einstellungen

    def _need_notizen(self):
        if self.notizen is None:
            raise ApiError(501, "not_available", "Notizen nicht verfügbar")
        return self.notizen

    def get_notizen(self, _p, query, _b):
        """Liste der Notizen. Mit seit=<version>: Long-Poll, zurück, sobald sich in ~/Dateien etwas ändert. Mit
        ein=<Nummer> auch, sobald es Text zum Einfügen gibt (Datei aus Dateien abgelegt, Vorschlag 5); dann steht er
        in "einfuegen". "ein" ist immer die aktuelle Nummer."""
        n = self._need_notizen()
        try:
            seit = int(query.get("seit", "-1"))
            ein = int(query.get("ein", "-1"))
        except ValueError:
            raise bad_request("bad_since", "seit und ein müssen Zahlen sein")
        if seit >= 0:
            n.warte(seit, ein if ein >= 0 else n.ein[0], timeout=25.0)
        nr, text = n.ein
        out = n.liste()
        out["ein"] = nr
        if ein >= 0 and nr != ein:
            out["einfuegen"] = text
        return 200, out

    def get_notiz(self, _p, query, _b):
        return 200, self._need_notizen().lesen(query.get("name", ""))

    def get_zeitzonen(self, _p, _q, _b):
        from .einstellungen import zeitzonen, zeitzonen_laender
        tab = self._need_einstellungen().zone_tab
        return 200, {"zonen": zeitzonen(tab), "laender": zeitzonen_laender(tab)}

    def get_einstellungen(self, _p, _q, _b):
        z = self._need_einstellungen().zustand()
        if self.sperre is not None:
            z["sperre"] = self.sperre.zustand()
        return 200, z

    def get_einstellungen_bilder(self, _p, _q, _b):
        """Bilder in ~/Dateien, die als Hintergrund des Sperrbildschirms taugen (Typ nach Endung; beim Übernehmen
        prüft sperre.py die Signatur)."""
        if self.dateien is None:
            return 200, {"bilder": []}
        from .sperre import MAX_BILD
        endungen = (".png", ".jpg", ".jpeg", ".gif", ".webp")
        return 200, {"bilder": [{"ordner": d["ordner"], "name": d["name"], "groesse": d["groesse"]}
                                for d in self.dateien.liste()["dateien"]
                                if d["name"].lower().endswith(endungen) and d["groesse"] <= MAX_BILD]}

    # --- Sperrbildschirm --------------------------------------------------
    def _need_sperre(self):
        if self.sperre is None:
            raise ApiError(501, "not_available", "Sperrbildschirm nicht verfügbar")
        return self.sperre

    def get_sperre(self, _p, query, _b):
        """Zustand für die Sperr-Seite. Mit seit=N: Long-Poll, zurück sobald gesperrt oder entsperrt wurde."""
        sp = self._need_sperre()
        seit = query.get("seit")
        if seit is not None:
            try:
                seit = int(seit)
            except ValueError:
                raise bad_request("bad_since", "seit muss eine Zahl sein")
            w = self.core.sperre_warten(seit, timeout=0 if seit < 0 else 25.0)
        else:
            w = {"seq": self.core.sperre_seq, "gesperrt": self.core.gesperrt}
        z = sp.zustand()
        w.update(passwort=z["passwort"], warten=z["warten"], hintergrund=z["hintergrund"], bild_nr=z["bild_nr"])
        if self.einstellungen is not None:
            w["sprache"] = self.einstellungen.sprache
            w["uhr"] = self.einstellungen.uhr()
        return 200, w

    def get_einrichtung(self, _p, _q, _b):
        if self.einrichtung is None:
            raise ApiError(501, "not_available", "Einrichtung nicht verfügbar")
        return 200, self.einrichtung.zustand()

    def get_sperre_bild(self, _p, _q, _b):
        b = self._need_sperre().bild()
        if b is None:
            raise ApiError(404, "not_found", "Kein eigenes Bild")
        return 200, Roh(b[0], b[1])

    def get_einstellungen_bereich(self, _p, query, _b):
        """Long-Poll: zurück, sobald die Leiste einen Bereich der Einstellungen zeigen will (seit=-1: sofort)."""
        try:
            seit = int(query.get("seit", "-1"))
        except ValueError:
            raise bad_request("bad_since", "seit muss eine Zahl sein")
        return 200, self._need_einstellungen().bereich_warten(seit, timeout=0 if seit < 0 else 25.0)

    def get_wlan_netze(self, _p, _q, _b):
        return 200, self._need_einstellungen().dienst("wlan.netze")

    def get_layouts(self, _p, _q, _b):
        if self.eigene_layouts is None:
            raise ApiError(501, "not_available", "Eigene Layouts nicht verfügbar")
        return 200, self.eigene_layouts.liste()

    def get_state(self, _p, query, _b):
        since = query.get("since")
        if since is not None:
            try:
                since = int(since)
            except ValueError:
                raise bad_request("bad_since", "since muss eine Zahl sein")
            return 200, self.core.wait_for_change(since)
        return 200, self.core.snapshot()

    def post_tile(self, _p, _q, body):
        _only(body, {"url", "output"}, required={"url"})
        return 201, self.core.open_tile(body["url"], body.get("output"))

    def delete_tile(self, p, _q, _b):
        return 200, self.core.close_tile(p["id"])

    def focus_tile(self, p, _q, _b):
        return 200, self.core.focus_tile(p["id"])

    def cycle_tile(self, p, _q, _b):
        return 200, self.core.cycle_tab(p["id"])

    def move_tile(self, p, _q, body):
        _only(body, {"output", "slot", "direction"})
        if "direction" in body and ("output" in body or "slot" in body):
            raise bad_request("bad_body", "entweder direction oder output/slot")
        return 200, self.core.move_tile(p["id"], body.get("output"), body.get("slot"), body.get("direction"))

    def set_layout(self, p, _q, body):
        _only(body, {"layout"}, required={"layout"})
        return 200, self.core.set_layout(p["name"], body["layout"])

    def shell_focus(self, p, _q, _b):
        return 200, self.core.focus_shell(p["name"])

    def _need_ws(self):
        if self.ws is None:
            raise ApiError(501, "not_available", "Arbeitsräume nicht verfügbar")
        return self.ws

    def get_workspace(self, _p, _q, _b):
        return 200, self._need_ws().export()

    def put_workspace(self, _p, _q, body):
        return 200, self._need_ws().load(body)

    def list_workspaces(self, _p, _q, _b):
        return 200, {"workspaces": self._need_ws().list()}

    def save_workspace(self, p, _q, _b):
        return 200, self._need_ws().save(p["name"])

    def load_workspace(self, p, _q, _b):
        return 200, self._need_ws().load_saved(p["name"])

    # --- Befehle (Registry) ---------------------------------------------
    def _need_reg(self):
        if self.reg is None:
            raise ApiError(501, "not_available", "Befehle nicht verfügbar")
        return self.reg

    def list_commands(self, _p, _q, _b):
        return 200, {"befehle": self._need_reg().list()}

    def post_bereit(self, role):
        """POST /api/bereit (Vorschlag 10): Die Seite einer System-Kachel hat mit Inhalt gezeichnet; ihr Fenster darf
        sichtbar werden. Ohne Inhalt, Antwort immer 200 ({"wartete": bool})."""
        return 200, {"wartete": bool(self.core.kachel_bereit(role))}

    def run_command(self, p, _q, body):
        return 200, self._need_reg().call(p["cmd"], body)

    # --- Suche ------------------------------------------------------------
    def get_suche(self, _p, query, _b):
        q = query.get("q", "")
        if len(q) > suche.MAX_ANFRAGE:
            raise bad_request("bad_query", "Suchtext zu lang (max. %d Zeichen)" % suche.MAX_ANFRAGE)
        favs = self.core.extra_state.get("favoriten", lambda: {"liste": []})()["liste"]
        sprache = self.einstellungen.sprache if self.einstellungen is not None else "de"
        kacheln = self.core.tile_list()
        for k in kacheln:       # Symbol der mitgelieferten App (Farbe, Zeichen) wie im App-Raster (Befund D8, 21.12.)
            a = apps.app_von(k.get("art"), k.get("url"))
            if a is not None:
                k["symbol"] = {"farbe": a["farbe"], "zeichen": a["zeichen"]}
        quellen = {
            "kacheln": kacheln,
            "favoriten": [dict(f, nummer=i) for i, f in enumerate(favs, 1)],
            "raeume": self.ws.list() if self.ws is not None else [],
            "layouts": [n for n in L.namen() if n not in L.STANDARD],
            "dateien": self.dateien.liste()["dateien"] if self.dateien is not None else [],
            "suchmaschine": self.einstellungen.suchmaschine if self.einstellungen is not None
            else suche.STANDARD_SUCHMASCHINE,
            "apps": apps.suchquellen(self._apps(), sprache),
            "oeffnen": self._oeffenbar(wirksam=True),
            # Desktop-Programme (3i S4): nur mit Suchtext; ist die Option aus, fragt liste() den Dienst nicht
            "programme": self.core.programme.liste() if q.strip() and self.core.programme is not None else [],
        }
        # Leere Anfrage: die Such-Seite zeigt die Apps als Raster über der Liste
        # Sprache (3zh): Die Such-Seite bleibt offen, solange das System läuft; mit jeder Antwort folgt sie der Sprache
        return 200, {"anfrage": q, "sprache": sprache,
                     "vorschlaege": suche.vorschlaege(q, quellen, api_port=self.core.api_port, sprache=sprache),
                     "apps": apps.katalog(self._apps(), sprache) if not q.strip() else []}

    # --- Installierte Apps (App-Store) -------------------------------------
    def _apps(self):
        return getattr(self.core, "apps", None)

    def _need_apps(self):
        if self._apps() is None:
            raise ApiError(501, "not_available", "Installierte Apps nicht verfügbar")
        return self._apps()

    def get_apps(self, _p, _q, _b):
        a = self._need_apps()
        return 200, {"apps": a.liste(), "fehler": a.fehler}

    def get_app_symbol(self, p, _q, _b):
        data, mime = self._need_apps().symbol(p["kennung"])
        return 200, Roh(data, mime)

    def get_store_anfrage(self, _p, query, _b):
        """Long-Poll der Store-Kachel: was sie suchen oder zeigen soll (store.oeffnen); kommt auch, sobald sich die
        installierten Apps (apps) oder die Updates (updates) gegenüber dem mitgeschickten Stand ändern.
        seit=-1: sofort."""
        if self.store is None:
            raise ApiError(501, "not_available", "App-Store nicht verfügbar")
        try:
            seit = int(query.get("seit", "-1"))
            apps = int(query["apps"]) if "apps" in query else None
            updates = int(query["updates"]) if "updates" in query else None
        except ValueError:
            raise bad_request("bad_since", "seit, apps und updates müssen Zahlen sein")
        return 200, self.store.anfrage_warten(seit, timeout=0 if seit < 0 else 25.0, apps=apps, updates=updates)

    def get_suche_zustand(self, _p, query, _b):
        try:
            seit = int(query.get("seit", "-1"))
        except ValueError:
            raise bad_request("bad_since", "seit muss eine Zahl sein")
        return 200, self.core.wait_search(seit, timeout=0 if seit < 0 else 25.0)


def _only(body, allowed, required=()):
    if not isinstance(body, dict):
        raise bad_request("bad_body", "JSON-Objekt erwartet")
    extra = set(body) - set(allowed)
    if extra:
        raise bad_request("bad_body", "unbekannte Felder: %s" % ", ".join(sorted(extra)))
    missing = set(required) - set(body)
    if missing:
        raise bad_request("bad_body", "fehlende Felder: %s" % ", ".join(sorted(missing)))


class _Handler(BaseHTTPRequestHandler):
    server_version = "onehumanity_os"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # Von Unterklassen gesetzt
    def check_request(self, path):  # -> None oder (status, code, message)
        raise NotImplementedError

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_OPTIONS(self):
        self._dispatch("OPTIONS")

    def do_HEAD(self):
        self._send_error(405, "method_not_allowed", "Methode nicht erlaubt")

    def _dispatch(self, method):
        parts = urlsplit(self.path)
        path = unquote(parts.path)
        query = {k: v[-1] for k, v in parse_qs(parts.query).items()}
        problem = self.check_request(method, path)
        if problem:
            self._reject(*problem)
            return
        if not path.startswith("/api/"):
            self._static(method, path)
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._reject(400, "bad_length", "ungültige Content-Length")
        if length < 0 or length > MAX_BODY:
            return self._reject(413, "too_large", "Anfrage zu groß (max. %d Byte)" % MAX_BODY)
        body = None
        if method in ("POST", "PUT"):
            raw = self.rfile.read(length) if length else b""
            if raw:
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype != "application/json":
                    return self._reject(415, "bad_content_type", "Content-Type muss application/json sein")
                try:
                    body = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
                except (ValueError, UnicodeDecodeError) as e:
                    return self._reject(400, "bad_json", "ungültiges JSON: %s" % e)
            else:
                body = {}
        status, obj = self.server.api.handle(method, path, query, body, getattr(self, "role", "admin"))
        if isinstance(obj, Roh):
            self._send(status, obj.data, obj.ctype)
        else:
            self._send_json(status, obj)

    def _static(self, method, path):
        if method != "GET" or path not in STATIC:
            return self._send_error(404, "not_found", "Unbekannter Pfad")
        fname, ctype = STATIC[path]
        try:
            with open(os.path.join(self.server.shell_dir, fname), "rb") as f:
                data = f.read()
        except OSError:                   # z. B. herz.svg fehlt, wenn die Shell direkt aus dem Repo läuft
            return self._send_error(404, "not_found", "Datei fehlt")
        self._send(200, data, ctype, CSP_SEITE.get(path, CSP))

    def _reject(self, status, code, message):
        log.warning("abgelehnt %s %s %s: %s", self.command, self.path.split("?")[0], status, code)
        self.close_connection = True  # ungelesenen Body nicht als nächste Anfrage deuten
        self._send_error(status, code, message)

    def _send_error(self, status, code, message):
        self._send_json(status, {"error": {"code": code, "message": message}})

    def _send_json(self, status, obj):
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _send(self, status, data, ctype, csp=CSP):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", csp)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        log.debug("%s " + fmt, self.client_tag(), *args)

    def client_tag(self):
        return "?"


def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("doppelter Schlüssel %r" % k)
        out[k] = v
    return out


class TcpHandler(_Handler):
    def check_request(self, method, path):
        srv = self.server
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0] != srv.expected_host:
            return 403, "bad_host", "Host nicht erlaubt"
        if not path.startswith("/api/"):
            return None  # statische Shell-Dateien enthalten keine Geheimnisse
        origins = self.headers.get_all("Origin") or []
        if len(origins) > 1 or (origins and origins[0] != srv.expected_origin):
            return 403, "bad_origin", "Origin nicht erlaubt"
        site = self.headers.get("Sec-Fetch-Site")
        if site is not None and site not in ("same-origin", "none"):
            return 403, "bad_origin", "Anfrage von fremder Seite"
        if method == "OPTIONS":
            return 403, "no_cors", "CORS wird nicht unterstützt"
        token = (self.headers.get(TOKEN_HEADER) or "").encode("utf-8", "replace")
        self.role = None
        for role, tok in srv.tokens.items():  # alle vergleichen, gleiche Laufzeit
            if secrets.compare_digest(token, tok):
                self.role = role
        if self.role is None:
            return 401, "bad_token", "Token fehlt oder ist falsch"
        if self.role == "shell" and path.startswith("/api/state"):
            srv.api.core.note_shell_request()
        elif self.role == "sperre" and path.startswith("/api/sperre"):
            srv.api.core.note_shell_request("sperre")
        elif self.role == "einrichtung" and path.startswith("/api/einrichtung"):
            srv.api.core.note_shell_request("einrichtung")
        return None

    def client_tag(self):
        return "tcp"


class _LeiseFehler:
    """Abgebrochene Verbindungen (Webview beendet während eines Long-Polls) sind normal: nur eine Zeile."""

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError)):
            log.debug("Verbindung abgebrochen: %s", exc)
            return
        super().handle_error(request, client_address)


class TcpServer(_LeiseFehler, ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port, tokens, api, shell_dir):
        """tokens: {"shell": token, "suche": token} (oder nur das Shell-Token als Text)."""
        if isinstance(tokens, str):
            tokens = {"shell": tokens}
        if set(tokens) - set(ROLES) or len(set(tokens.values())) != len(tokens):
            raise ValueError("ungültige Tokens")
        self.tokens = {r: t.encode("ascii") for r, t in tokens.items()}
        self.api = api
        self.shell_dir = shell_dir
        self.expected_host = "127.0.0.1:%d" % port
        self.expected_origin = "http://127.0.0.1:%d" % port
        ThreadingHTTPServer.__init__(self, ("127.0.0.1", port), TcpHandler)


class UnixHandler(_Handler):
    def check_request(self, method, path):
        if not path.startswith("/api/"):
            return 404, "not_found", "Unbekannter Pfad"
        so_peercred = getattr(socket, "SO_PEERCRED", None)
        if so_peercred is not None:
            creds = self.request.getsockopt(socket.SOL_SOCKET, so_peercred, struct.calcsize("3i"))
            _pid, uid, _gid = struct.unpack("3i", creds)
            if uid != os.getuid():
                return 403, "bad_peer", "falscher Benutzer"
        return None

    def address_string(self):
        return "unix"

    def client_tag(self):
        return "unix"


class UnixServer(_LeiseFehler, socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path, api):
        self.api = api
        self.shell_dir = None
        if os.path.exists(path):
            os.unlink(path)
        old = os.umask(0o177)
        try:
            socketserver.UnixStreamServer.__init__(self, path, UnixHandler)
        finally:
            os.umask(old)
        os.chmod(path, 0o600)
