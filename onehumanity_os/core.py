"""Kern des Daemons: Zustand von Ausgaben, Layouts und Kacheln.

Kennt nur die Compositor-Schnittstelle (compositor.py), nie Sway direkt.
Alle öffentlichen Methoden sind thread-sicher (ein Lock für alles).
"""
from __future__ import annotations

import logging
import secrets
import threading
import time
import unicodedata

from . import ablegen as AB
from . import anzeige
from . import layout as L
from . import leiste as LEISTE
from . import verlauf as V
from . import ziehen as Z
from .ansicht import inhaltsfilter as ansicht_filter
from .compositor import EventHandler
from .einfrieren import auftauen, entdrosseln
from .layout import Rect
from .urlcheck import UrlError, check_app_url, check_url

log = logging.getLogger("onehumanity_os.core")

BAR_HEIGHT = 52                 # Leiste (Dock) am unteren oder oberen Rand (leiste.rand): Desktops, Favoriten, Uhr
# Senkrechte Leiste links oder rechts (PLAN.md 3zd, cog ab Patch 0021): so breit. Ihre Seite ist um den Raum für Menüs
# und Texte breiter (durchsichtig, zur Mitte hin; Klicks gehen dort an die Fenster, außer auf ein offenes Menü oder
# einen Text, leiste.raum).
LEISTE_BREITE = 64
SEITEN_RAUM = 440
# Leiste als Ebene mit unserem cog ab Patch 0009 (tiles.LEISTE_PLUS_AB): Ihre Fläche ist um den Raum für Tipps höher
# (durchsichtig, Klicks gehen dort an die Fenster; liegt die Leiste oben, ist er unter ihr); ausgeblendet nimmt nur ein
# Streifen an ihrem Rand den Zeiger an.
TIPP_RAUM = 40
LEISTE_STREIFEN = 2
# Design: Standardfarben des Systems sind Schwarz und Weiß (Hintergrund hinter den Kacheln, Akzent = Fokusrahmen)
DESKTOP_BG = "#000000"
AKZENT = "#ffffff"
ECKEN_RADIUS = 10               # runde Kachelecken (zeichnet die System-Ebene, ebene.py)
MAX_TILES = 16
VORLAGE_URL = "vorlage:"        # interne Kennung der Vorlagen-Kachel (keine Web-Adresse, nie an cog)
DATEIEN_URL = "dateien:"        # interne Kennung der Dateien-Kachel (F6)
EINSTELLUNGEN_URL = "einstellungen:"   # interne Kennung der Einstellungs-Kachel (F5)
# System-Kacheln: Seite vom Daemon, eigenes Token, nicht in der Web-cgroup
# Mitgelieferte Apps (G): Notizen (offline, ~/Dateien/Notizen) und Rechner – ebenfalls Seiten des Daemons.
# App-Store (A5): Store-Kachel, spricht nur mit dem Daemon (nur der Daemon spricht mit GitHub).
# Inbox (Updater U6b): Nachrichten des Systems.
SYSTEM_ARTEN = {"vorlage": VORLAGE_URL, "dateien": DATEIEN_URL, "einstellungen": EINSTELLUNGEN_URL,
                "notizen": "notizen:", "rechner": "rechner:", "store": "store:",
                "inbox": "inbox:"}
SYSTEM_TITEL = {"vorlage": "Vorlage", "dateien": "Dateien", "einstellungen": "Einstellungen",
                "notizen": "Notizen", "rechner": "Rechner", "store": "App-Store", "inbox": "Inbox"}
SYSTEM_TITEL_EN = {"vorlage": "Template", "dateien": "Files", "einstellungen": "Settings", "notizen": "Notes",
                   "rechner": "Calculator", "store": "App Store", "inbox": "Inbox"}
# Kopfleiste am Fenster (PLAN.md 3u, cog ab Patch 0018, tiles.KOPF_AB): Über dem oberen Rand jeder Kachel mit cog
# zeigt cog Zurück, Vor, Neu laden, die Domain und Schließen; Web-Kacheln die Domain ihrer Seite, alle anderen einen
# festen Namen (kopf_name). Ziehen an ihr verschiebt die Kachel (_on_kopf), Doppelklick zeigt sie allein. Dazu legt die
# Ebene in den Abstand über jeder Kachel einen Griff ("koepfe" im Bild, ab KOPF_GRIFF_AB): Ruht der Zeiger dort,
# kommt die Kopfleiste (kopf_griff), Ziehen am Griff verschiebt die Kachel wie Alt+Ziehen.
KOPF_NAME_BYTE = 80        # so lang darf der Name sein (cog prüft dasselbe und zeigt sonst die Domain)
KOPF_GRIFF_AB = 8          # Griff im Abstand über der Kachel nur, wenn der Abstand so groß ist (px)
KOPF_ZUG_S = 30.0          # Ziehen an der Kopfleiste, aber so lange keine Meldung mehr: vergessen
# Ansicht (7.12., ansicht.py): eine geöffnete Datei in einer System-Kachel. Nicht in SYSTEM_ARTEN: Es gibt sie nur mit
# einer Datei (datei_ansicht), nicht leer aus der Suche, dem App-Raster oder einem Arbeitsraum.
ANSICHT = "ansicht"


def kopf_name(text):
    """Name für die Kopfleiste (Patch 0018) aus einem Text, der nicht vom System kommen muss (Name einer App aus ihrem
    Manifest, Dateiname): ohne Steuer-, Format- und Trennzeichen, höchstens KOPF_NAME_BYTE Byte UTF-8 (länger: gekürzt,
    mit „…“). None, wenn nichts bleibt."""
    if not isinstance(text, str):
        return None
    text = "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp"))
    text = " ".join(text.split())
    if len(text.encode("utf-8")) > KOPF_NAME_BYTE:
        while len(text.encode("utf-8")) > KOPF_NAME_BYTE - 3:
            text = text[:-1]
        text = text.rstrip() + "\u2026"
    return text or None


# Desktop-Programme (3i S4): das Fenster eines Flatpak-Programms als Kachel, je Programm eine. Erkannt an der cgroup
# seines Prozesses (die der Kachel, programmkachel.py); weitere Fenster des Programms liegen wie ein Dateidialog im
# Teilbereich der Kachel.
PROGRAMM = "programm"
# Schließen: Das Programm bekommt die Bitte, seine Fenster zu schließen, und darf nachfragen (z. B. „Speichern?“ im
# Teilbereich). Hat es so lange danach kein Fenster mehr und läuft noch, beendet es der Kern; ein zweites Schließen
# in dieser Zeit beendet es sofort.
PROGRAMM_SCHLIESSEN_S = 5.0
# Links aus einer Ansicht (_on_ansicht_url): höchstens so viele je Minute und Ansicht. Schutz gegen eine Datei, die
# selbst immer wieder hinaus will (Neustart, Laden, Ziel, …); danach bleibt die Fehlerseite von cog stehen.
ANSICHT_LINKS_JE_MINUTE = 4
DIRECTIONS = ("next", "prev", "other-output", "up", "down")
# Die Suche liegt über der aktiven Kachel bzw. dem freien Feld, auch über einem kleinen (Viertel, Spalte); ihre Seite
# passt sich an (suche.css). Erst unter dieser Größe nimmt sie die ganze Fläche (Wunsch vom 8.12.: „im Fenster,
# schön responsive“; vorher schon unter 560 × 420, ab dem vierten Fenster bei 150 % also in der Mitte).
SUCHE_MIN = (260, 200)
# Hinweis „Was ist neu?“ (Updater U6b, hinweis.py): Fenster (Karte mit 6 px durchsichtigem Rand) mittig an der Leiste
# (unten über ihr, oben unter ihr); so lange sichtbar; erscheint sein Fenster nicht in HINWEIS_START_S, endet er.
HINWEIS_GROESSE = (400, 72)
HINWEIS_ABSTAND = 4
HINWEIS_DAUER_S = 8.0
HINWEIS_START_S = 15.0
ANS_ENDE = 10 ** 6              # Position "hinten anhängen" (wird von _ordnen auf n-1 gezogen)
FOKUS_WARTET_S = 10.0           # so lange wartet der Fokus auf das Fenster einer eben gewählten Kachel
# Fokus auf eine eben gestartete Kachel auf einem anderen Desktop: Der sichtbare Desktop wechselt erst mit ihrem Fenster,
# höchstens so lange nach ihrem Start. Vorher versteckte _apply die alten Fenster sofort, und der Bildschirm blieb bis
# zum neuen Fenster schwarz (VM-Befund 6.12.: 0,3 bis 0,45 s).
DESKTOP_WARTET_S = 1.5
# Vorschlag 10 (PLAN.md 3l): Eine System-Kachel (eigene Seite des Daemons, auch die Ansicht) meldet "bereit", sobald
# ihre Seite mit Inhalt gezeichnet hat (POST /api/bereit). Bis dahin liegt ihr Fenster unsichtbar (opacity 0) in seinem
# Feld, bei einem Wechsel des Desktops über dem bisherigen: Sichtbar zu Sway, zeichnet es weiter; man sieht aber nie
# ihre leere Hintergrundfarbe (Befund 7.12.: Einstellungen auf einem neuen Desktop 0,1 bis 0,15 s ganz schwarz).
# Höchstens bis desktop_bis, dann wird es auch ohne "bereit" sichtbar.
UNSICHTBAR = "unsichtbar"       # Tile.applied[1], solange das Fenster unsichtbar in seinem Feld liegt
VERSTECKT = "versteckt"         # Shell.applied, solange gesperrt (Leiste versteckt; die Nachkontrolle lässt sie)
# Vorschlag 5 (ablegen.py): Meldet die Dateien-Seite beim Ziehen so lange nichts mehr (hängt, geschlossen), endet die
# Hervorhebung des Ziels. Steht der Zeiger still, meldet sie jede Sekunde dieselbe Lage.
ABLAGE_S = 3.0
# Ziehen und Ablegen über Kacheln hinweg (PLAN.md 3zk, cog ab Patch 0025, ziehen.py): cog meldet ein Ziehen aus einer
# Seite nur, wenn sich der Zeiger bewegt. Steht er still, bleibt die Hervorhebung des Ziels so lange; sonst endet sie mit
# dem Loslassen, Esc oder dem Ende von cog. Nach "fallen" wartet der Kern so lange auf "gefallen" (cog wartet 4 s auf
# "fertig").
ZIEHEN_HALTEN_S = 120.0
ZIEHEN_WARTEN_S = 3.5


class ApiError(Exception):
    def __init__(self, status, code, message, extra=None):
        Exception.__init__(self, message)
        self.status = status
        self.code = code
        self.message = message
        self.extra = dict(extra or {})      # weitere Felder der Fehlerantwort, z. B. {"warten": 30}


def bad_request(code, msg):
    return ApiError(400, code, msg)


def not_found(msg):
    return ApiError(404, "not_found", msg)


class Tile:
    def __init__(self, tid, url, output, slot):
        self.id = tid
        self.url = url              # Start-URL
        self.current_url = url      # zuletzt festgeschriebene Navigation oder Adresse ohne Laden (cog, geprüft)
        self.output = output        # aktuelle Ausgabe
        self.home_output = output   # Ausgabe, auf die die Kachel zurückkehrt
        self.slot = slot            # gespeichertes Feld
        self.proc = None
        self.win = None
        self.applied = None         # (rect, True | UNSICHTBAR) bzw. (None, False): zuletzt an den Compositor gegeben
        self.art = "web"            # "web", "app" (installierte App), "ansicht" oder eine System-Kachel (SYSTEM_ARTEN)
        self.app = None             # Kennung der installierten App (art "app"), sonst None
        self.ansicht = None         # art "ansicht": {"id", "ordner", "name", "typ"} der gezeigten Datei
        self.neustart = False       # nach dem Ende des Prozesses sofort neu starten (App: andere Version; Ansicht: Link;
                                    # Web-Kachel: alle Anmeldungen entfernt, H6; jede: Größe wechselt die Stufe)
        self.nr = 0                 # Zahl der gestarteten Prozesse (eigenes Profil je Prozess)
        self.links = []             # Ansicht: Zeitpunkte (monotonic) der Links, die sie geöffnet hat
        self.zuletzt_sichtbar = None  # Stromsparen S3: wann sie zuletzt sichtbar war (monotonic; Verstecken, aus)
        self.desktop_bis = 0.0      # bis dahin wartet der Wechsel zu ihrem Desktop auf ihr Fenster (DESKTOP_WARTET_S)
        self.bereit = True          # Seite hat mit Inhalt gezeichnet (System-Kachel: meldet sie, UNSICHTBAR); Web: immer
        self.eingang = False        # App-Kachel mit Eingang für Dateien (Standard-Öffner, app_eingang)
        self.programm = None        # art "programm": Kennung des Programms (Flatpak-ID), 3i S4
        self.programm_start = None  # dazu {"kennung", "kommando", "args"} aus programme.start (Desktop-Datei)
        self.schliesst = None       # Programm: Zeit (monotonic) der Bitte zu schließen, bis es nachfragt oder endet
        self.schrumpfen = True      # endet ihr Prozess, wird die Ansicht kleiner (3zj); nicht, wenn sie ersetzt wird
        # Verlauf wie in einem Browser-Tab (PLAN.md 3n, verlauf.py): Schritte zum Wieder-Öffnen dessen, was das Feld
        # vorher zeigte (ältester zuerst), und nach einem Zurück die Schritte nach vorn
        self.zurueck = []
        self.vor = []


class Shell:
    def __init__(self, output):
        self.output = output
        self.proc = None
        self.win = None
        self.applied = None
        self.restarts = []
        # Rand, an dem dieses cog die Leiste angelegt hat (leiste.rand; als Ebene oben ab cog-Patch 0020, links und
        # rechts ab 0021), gesetzt beim Start. raum: Rechteck eines Menüs oder Texts neben der senkrechten Leiste
        # (leiste.raum), das Klicks annimmt.
        self.rand = "unten"
        self.raum = None
        # Leiste als Ebene (Vorschlag 8, cog-Patch 0006): kein Fenster von Sway, sondern eine Fläche von
        # wlr-layer-shell unter allen Fenstern. Sway hält sie nicht in seinen Transaktionen fest.
        self.ebene = False
        # Mit Patch 0009 (plus): Raum für Tipps, Ausblenden. sichtbar: ausgeblendete Leiste gerade geholt
        # (leiste.zeigen); tipp: ein Tipp steht über der Leiste (leiste.tipp); lage: zuletzt an cog gesendet.
        self.plus = False
        self.sichtbar = False
        self.tipp = False
        self.lage = None
        self.neustart = False        # nach dem Ende sofort neu starten (Größe wechselt die ganze Stufe, skalen_neu)

    @property
    def oben(self):
        return self.rand == "oben"


class SystemView:
    """System-Webview ohne festen Platz: die Suche liegt versteckt bereit und erscheint auf Befehl; die Sperr-Seite
    läuft nur, solange gesperrt ist (PLAN.md 3ze)."""

    def __init__(self, key):
        self.key = key
        self.proc = None
        self.win = None
        self.offen = False
        self.applied = None          # Sperr-Seite: (x, y, w, h), solange sie gezeigt wird
        self.restarts = []
        self.neustart = False        # nach dem Ende sofort neu starten (Größe wechselt die ganze Stufe, skalen_neu)


class Dateiwahl:
    """Eine Dateiauswahl (PLAN.md 3k, K4): Die Seite einer Web- oder App-Kachel fragt nach Dateien (cog, Patch 0001),
    die Dateien-Seite zum Wählen (view) liegt solange als Dialog im Teilbereich der Kachel."""

    def __init__(self, nr, tile_id, proc, kennung, mehrfach, typen):
        self.nr = nr                 # fortlaufend; steht in der Adresse der Seite, Antworten gelten nur dafür
        self.tile_id = tile_id
        self.proc = proc             # Prozess der Kachel: bekommt die Antwort (dateiwahl_antwort)
        self.kennung = kennung       # Kennung der Anfrage bei cog
        self.mehrfach = mehrfach
        self.typen = typen           # MIME-Typen aus accept (nur Hinweis für den Filter der Seite)
        self.view = SystemView("dateiwahl")


class Dialog:
    """Fenster eines Dateidialogs (3i S3, portale.py), ein weiteres Fenster eines Programms (S4, eigen) oder die
    Dateiauswahl einer Web- oder App-Kachel (K4, seite). Es gehört zur Kachel, die beim Erscheinen gewählt war (eigenes
    Fenster: zu der des Programms), und liegt in deren Teilbereich (layout.popup_teilung); die Dateiauswahl genau auf
    deren Feld, solange ist die Kachel versteckt. Ohne Kachel mittig auf einer Ausgabe."""

    def __init__(self, win, pid, kachel, eigen=False, seite=False):
        self.win = win
        self.pid = pid
        self.kachel = kachel         # Kachel-ID oder None
        self.eigen = eigen           # Fenster des Programms selbst (S4): wird seine Kachel, wenn deren Fenster geht
        self.seite = seite           # Seite des Daemons (Dateiauswahl, K4): passt sich jeder Größe an
        self.ausgabe = None          # ohne Kachel: die Ausgabe, auf der er liegt
        self.applied = None          # zuletzt an den Compositor gegebenes Rechteck; None = versteckt
        # Mindestmaß: wächst, wenn ein GTK-Dialog sich selbst größer macht (nachpruefen); die Dateiauswahl nie
        self.mindest = tuple(L.WAHL_MIN if seite else L.POPUP_MIN)


class Core(EventHandler):
    def __init__(self, comp, make_process, api_port, shell_url, default_layout="halves", gap=0, suche_url=None,
                 vorlage_url=None, dateien_url=None, einstellungen_url=None, system_urls=None, sperre_url=None,
                 einrichtung_url=None):
        """make_process(key, url, bg, on_exit) -> Prozessobjekt mit start(), stop(), pid.
        suche_url: Funktion -> URL der Such-Seite (mit eigenem Token); None = ohne Suche.
        sperre_url: ebenso für die Sperr-Seite; None = ohne Sperrbildschirm.
        einrichtung_url: ebenso für die Einrichtung beim ersten Start; None = ohne Einrichtung."""
        self.comp = comp
        self.make_process = make_process
        self.api_port = api_port
        self.shell_url = shell_url
        self.default_layout = default_layout
        self.gap = gap               # Abstand zwischen Kacheln und zum Rand (gerade Pixelzahl)
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.version = 0
        self.outputs = []            # [compositor.Output]
        # Größe der Anzeige (anzeige.py): Funktion(Ausgabe, (Breite, Höhe) in echten Pixeln oder None) -> Faktor oder
        # None (dann bleibt Sways eigene Wahl); setzt __main__. _skalen: zuletzt gesetzter Faktor je Ausgabe.
        self.skala = None
        self._skalen = {}
        self.layouts = {}            # Ausgabe -> Layout-Name
        # Desktops: Kacheln einer Ausgabe stehen in einer Reihenfolge (Tile.slot = Position). Hat das Layout
        # weniger Felder, gibt es weitere Desktops (layout.seiten); sichtbar ist je Ausgabe einer.
        self.seite = {}              # Ausgabe -> Index des sichtbaren Desktops
        self.tiles = {}              # tile_id -> Tile (Einfügereihenfolge = Öffnungsreihenfolge)
        self.shells = {}             # Ausgabe -> Shell
        self.focused_tile = None
        self.focus_pending = None    # gewählte Kachel ohne Fenster: bekommt den Fokus, sobald es erscheint
        self._pending_bis = 0.0      # bis dahin ändern Sways eigene Fokus-Meldungen die Wahl nicht
        self._desktop_timer = None   # holt einen aufgeschobenen Desktop-Wechsel nach (_desktop_ablauf)
        self.shutting_down = False
        self.first_shell_request = None
        self._erste_shell_mono = None    # dasselbe als time.monotonic() (Hinweis: erst nach einer Weile)
        self.bei_erster_shell = []   # Funktionen ohne Argument, einmal nach der ersten Shell-Anfrage
        self.tastenkuerzel = None    # Funktion(args) für gedrückte Kürzel (commands.Tastenkuerzel, setzt __main__)
        self._seq = 0
        # Zusätzliche Zustandsteile (z. B. Favoriten): Name -> Funktion. Werden
        # außerhalb des Locks abgefragt (keine Lock-Verschachtelung).
        self.extra_state = {}
        self.webcache = None             # webcache.WebCache (setzt __main__), sonst Cache nur im Profil
        self.apps = None                 # meine_apps.InstallierteApps (setzt __main__), sonst keine App-Kacheln
        self.eingang = None              # app_eingang.AppEingang (setzt __main__): Dateien für Apps mit "oeffnet"
        self.oeffnen = None              # oeffnen.OeffnenMit (setzt __main__): womit sich welcher Typ öffnet
        self.suche_url = suche_url
        self.vorlage_url = vorlage_url  # Funktion -> URL der Vorlagen-Seite (mit eigenem Token); None = ohne
        self.dateien_url = dateien_url  # Funktion -> URL der Dateien-Seite (mit eigenem Token); None = ohne
        self.einstellungen_url = einstellungen_url  # ebenso für die Einstellungs-Seite (F5)
        self.system_urls = dict(system_urls or {})  # weitere System-Kacheln: Art -> Funktion -> URL (G: Apps)
        self.raum = None             # zuletzt geladener oder gespeicherter Arbeitsraum (Variable {arbeitsraum})
        self.suche = None            # SystemView, sobald gestartet
        self.suche_seq = 0           # zählt jedes Öffnen und Schließen (die Such-Seite wartet darauf)
        self._suche_lage = None      # Rechteck der offenen Suche (darunter zeichnet die Ebene kein Plus)
        self._suche_ziel = None      # Suche über einem Plus geöffnet: (Ausgabe, Feld) – das Neue kommt dorthin
        self._suche_frei = False     # Shift+Enter: das Nächste aus der Suche ins nächste freie Feld (gilt einmal)
        self._ablage = None          # Datei aus Dateien gezogen (Vorschlag 5): Ziel unter dem Zeiger (ablegen.ziel)
        self._ablage_bis = 0.0       # ohne neue Meldung bis dahin endet die Hervorhebung (ABLAGE_S)
        self._ablage_timer = None
        # Ziehen über Kacheln hinweg (PLAN.md 3zk, cog ab Patch 0025, ziehen.py): ziehen_cog setzt __main__
        # (tiles.ZIEHEN_AB), ebenso notiz_einfuegen(text) (Notizen nimmt Text aus Seiten). _zug: Ziehen aus einer Seite
        # ({"id", "proc", "art", "daten", "typen", "ziel", "ok", "gemeldet", "ab", "gesendet", "beantwortet"}),
        # _datei_ueber: eine Datei aus Dateien über einer Seite ({"id", "proc", "ok", "ab", "gesendet", "beantwortet"});
        # ab: erste Anfrage ("ueber") an dieses Ziel, ältere Antworten zählen nicht; gesendet, beantwortet: Nummer der
        # letzten Anfrage und der letzten Antwort darauf (ok). _zz_fallen: abgelegt, die Antwort der Seite steht aus
        # (Nummer -> {"id", "proc", "quelle", "timer"}); _zz_nr: Nummer der letzten Anfrage an ein Ziel.
        self.ziehen_cog = False
        self.notiz_einfuegen = None
        self._zug = None
        self._datei_ueber = None
        self._zz_fallen = {}
        self._zz_nr = 0
        self._vorlaeufig = None      # „+“ (11.12.): Ansicht vorläufig gewachsen, wie sie vorher war (_vorlaeufig_wachsen)
        self._vor_allein = {}        # Ausgabe -> Layout vor "kachel.allein" (Super+F schaltet zurück)
        # System-Ebene (runde Ecken, Fokusrahmen, Ziehen): Objekt mit bild(dict) und fangen().
        # Ohne Ebene zeichnet Sway einen eckigen Rahmen um die Kacheln (rahmen=True).
        self.ebene = None
        self._neue_fenster = {}      # Fenster -> Zeit des Erscheinens (Sways eigener Fokus auf neue Fenster)
        # Dateidialoge der Desktop-Programme (3i S3): ist_dialog(pid) -> bool (portale.ist_dialog, setzt __main__);
        # ohne bleibt jedes fremde Fenster unbekannt und wird geschlossen. dialoge: Fenster -> Dialog
        self.ist_dialog = None
        self.dialoge = {}
        # Desktop-Programme als Kachel (3i S4): programme.Programme (start, titel) und die Fabrik für ihren Prozess
        # make_programm(key, start, on_exit) (programmkachel.ProgrammProzess, start aus programme.start); setzt
        # __main__ nur mit Netzsperre (web-cgroup), sonst gibt es keine.
        self.programme = None
        self.make_programm = None
        # Verlauf (PLAN.md 3n): letzter Suchtext des Stores (store_suche() -> Text oder None) und der Auftrag an eine
        # frisch geöffnete Store-Kachel, so zu suchen (store_anfrage(text)); setzt __main__, wenn es den Store gibt.
        self.store_suche = None
        self.store_anfrage = None
        # Unser cog ab Patch 0016 (tiles.VERLAUF_AB) meldet den Verlauf der Seite und nimmt Zurück und Vor an; setzt
        # __main__. Sonst bekommt cog keine Pipe dafür, und Zurück von außen geht gleich ins Feld.
        self.verlauf_cog = False
        # Kopfleiste (PLAN.md 3u): unser cog ab Patch 0018 (tiles.KOPF_AB) zeichnet sie; setzt __main__. Solange an ihr
        # gezogen wird: {"id", "ziel": (Ausgabe, Feld) oder None, "bis"} (_on_kopf), sonst None.
        self.kopf_cog = False
        self._kopf_ziehen = None
        # Downloads (PLAN.md 3t, cog ab Patch 0017): Web-Kacheln laden über ihr Kontextmenü in diesen Ordner (der
        # Eingang von ~/Dateien, absolut); downloads_geaendert() danach (Dateien.extern_geaendert: die Dateien-Kachel
        # und die Suche laden neu). Beides setzt __main__; ohne Ordner bietet das Menü nur „Kopieren“.
        self.downloads_ordner = None
        self.downloads_geaendert = None
        # Unser cog ab Patch 0019 (tiles.KLICK_DOWNLOADS_AB): Downloads der Seite nach einem Klick, in Apps nur blob: und
        # data:. Erst dann bekommen auch App-Kacheln den Ordner; setzt __main__.
        self.klick_downloads_cog = False
        # Dateiauswahl (PLAN.md 3k, K4, cog ab Patch 0001, tiles.DATEIWAHL_AB): dateiwahl_cog und die Upload-Ordner
        # (dateiwahl.Hochladen) setzt __main__, ebenso dateiwahl_url(nr, mehrfach, endungen, fuer) -> Adresse der
        # Dateien-Seite zum Wählen mit eigenem Token (Rolle "dateiwahl"). dateiwahl: die offene Auswahl (Dateiwahl).
        self.dateiwahl_cog = False
        self.hochladen = None
        self.dateiwahl_url = None
        self.dateiwahl = None
        self._wahl_nr = 0
        self._auto_fokus_bis = 0.0   # kurz nach dem Schließen eines Fensters: Fokuswechsel kommt von Sway
        # Leiste als Ebene (Vorschlag 8): setzt __main__, wenn unser cog sie kann (tiles.LEISTE_EBENE_AB).
        self.leiste_ebene = False
        self._leiste_tastatur = None  # Ausgabe, deren Leiste (Ebene) gerade die Tastatur hält (leiste.fokus)
        # Raum für Tipps und Ausblenden (cog ab Patch 0009, tiles.LEISTE_PLUS_AB; setzt __main__); ausblenden:
        # Einstellung der Leiste (einstellungen.py ruft leiste_ausblenden_setzen)
        self.leiste_plus = False
        self.leiste_ausblenden = False
        # Rand der Leiste (PLAN.md 3y, 3zd): "unten", "oben", "links" oder "rechts" (einstellungen.py ruft
        # leiste_rand_setzen). Oben als Ebene nur mit unserem cog ab Patch 0020 (tiles.LEISTE_RAND_AB), als Fenster
        # immer; links und rechts nur als Ebene mit Raum für Tipps ab Patch 0021 (tiles.LEISTE_SEITE_AB). Beides setzt
        # __main__.
        self.leiste_rand = "unten"
        self.leiste_oben_cog = False
        self.leiste_seite_cog = False
        self.eigene_layouts = None   # E5: Speicher eigener Layouts (setzt EigeneLayouts selbst)
        self.rahmen = True
        self._ebene_last = None
        self.bg = DESKTOP_BG         # Hintergrund zwischen den Kacheln (Einstellungen → Darstellung)
        self.akzent = AKZENT         # Fokusrahmen, aktive Elemente
        # Nachkontrolle (nachpruefen): bis _pruefen_bis nach jedem Umlegen nachsehen; je Fenster (Ziel, Versuche)
        self._pruefen_bis = 0.0
        self._pruefen = threading.Event()
        self._umlege_nr = 0
        self._nachgelegt = {}
        # Sperrbildschirm: gesperrt = alle Kacheln, Leisten und die Suche versteckt, nur die Sperr-Seite sichtbar.
        # Die Passwortprüfung macht sperre.py (Befehl sperre.entsperren); der Kern kennt nur gesperrt/entsperrt.
        self.sperre_url = sperre_url
        self.sperre_view = None      # SystemView("sperre"), ab dem ersten Sperren; proc nur, solange gesperrt (3ze)
        self.gesperrt = False
        self.sperre_seq = 0          # zählt Sperren und Entsperren (die Sperr-Seite wartet darauf)
        self.auto_sperre_s = 0       # automatisch sperren nach so vielen Sekunden ohne Eingabe (0 = nie; Ebene meldet)
        # Bildschirm aus nach so vielen Sekunden ohne Eingabe (0 = nie), gedimmt nach der Hälfte (S0, Stromsparen).
        # Die Ebene misst den Leerlauf und meldet dimmen, aus und wach. Gedimmt wird über die Hintergrund-
        # beleuchtung (Haken helligkeit_dimmen, gesetzt von den Einstellungen) oder, ohne sie, als dunkle Fläche
        # der Ebene, durch die Eingaben gehen.
        self.bildschirm_aus_s = 0
        self.gedimmt = False             # Leerlauf: gedimmt
        self.dimm_flaeche = False        # ... und zwar mit der Fläche der Ebene (sonst Hintergrundbeleuchtung)
        self.bildschirm_dunkel = False   # Leerlauf: Ausgaben aus
        self.helligkeit_dimmen = None    # callable(an) -> True, wenn die Hintergrundbeleuchtung gedimmt hat
        # Einrichtung beim ersten Start (Schritt 10): Solange sie läuft, verdeckt ihre Seite alles wie die
        # Sperr-Seite ("Vorhang", siehe _vorhang). Sperren geht vor; nach dem Entsperren geht sie weiter.
        self.einrichtung_url = einrichtung_url
        self.einrichtung_view = None     # SystemView("einrichtung"), solange sie gebraucht wird
        self.einrichtung = False         # läuft gerade: der Desktop ist verdeckt
        self._einrichtung_bald = False   # erneut gestartet: verdecken, sobald das Fenster der Seite da ist
        # Hinweis „Was ist neu?“ (Updater U6b, hinweis.py): kleine System-Seite ohne Fokus, unten mittig über der
        # Leiste. Die Ebene spart sein Rechteck aus (kein Rahmen, kein Plus darüber; Klicks gehen an ihn).
        self.hinweis_url = None          # Funktion(version) -> URL mit eigenem Token (setzt __main__); None = ohne
        self.hinweis_view = None         # SystemView("hinweis"), solange er da ist
        self._hinweis_ort = None         # (Ausgabe, Rect), sobald sein Fenster liegt
        self._hinweis_timer = None
        self._hinweis_gezeigt = None     # Funktion ohne Argument: sein Fenster ist erschienen
        # Aufteilung anpassen (Schritt 9): {"ausgabe", "vorher" (Layout davor), "stand" (zählt jede Änderung)}
        # oder None. Solange gilt auf dieser Ausgabe der Entwurf L.ENTWURF (feines Raster); Zustand und
        # zuletzt.json nennen weiter "vorher" – ein Neustart mitten im Anpassen verliert nur den Entwurf.
        self.anpassen = None
        self._griffe_merk = None     # (Schlüssel, Griffe) – die Ebene fragt bei jedem _bump

    # ------------------------------------------------------------------
    # Hilfen (Aufrufer hält das Lock)
    # ------------------------------------------------------------------
    def _bump(self):
        self._ansichten_aufraeumen()
        self.version += 1
        self.cond.notify_all()
        self._ebene_senden()
        self._feld_verlauf_senden()

    def _ansichten_aufraeumen(self):
        """Eigene Ansichten (Felder geteilt, L.ansicht), die keine Ausgabe mehr zeigt und an die sich nichts mehr
        erinnert (Super+F, „+“ vorläufig, Anpassen), vergisst das Layout-Modul wieder. Auch die, die nur die Vorschau
        für „+“ angelegt hat (L.naechstes): Der nächste Zustand legt sie wieder an."""
        namen = set(self.layouts.values()) | set(self._vor_allein.values())
        if self._vorlaeufig is not None:
            namen |= {self._vorlaeufig["layout"], self._vorlaeufig["neu"]}
        if self.anpassen is not None:
            namen.add(self.anpassen["vorher"])
        L.ansichten_behalten(namen)

    def _feld_verlauf_senden(self):
        """Pfeile der Kopfleiste (Patch 0018): Jede Kachel mit Kopfleiste erfährt, ob ihr Feld einen Schritt zurück
        bzw. vor hat (tiles.feld_verlauf schreibt nur Änderungen)."""
        if not self.kopf_cog:
            return
        for t in self.tiles.values():
            senden = getattr(t.proc, "feld_verlauf", None)
            if senden is not None and getattr(t.proc, "kopf", None):
                senden(bool(t.zurueck), bool(t.vor))

    def _ebene_bild(self):
        """Was die System-Ebene zeichnet, je Ausgabe in Ausgabe-Koordinaten (reine Ableitung). Dazu die Zeit bis
        zum automatischen Sperren (Ebene meldet Leerlauf, ext-idle-notify-v1). Gesperrt: keine Ecken, kein Rahmen."""
        sichtbar = [t for t in self.tiles.values() if t.win is not None and t.applied and t.applied[1] is True]
        s = self._suche_lage if self._suche_offen() else None
        ausgaben = {}
        for o in self.outputs:
            def lokal(r):
                return [r[0] - o.x, r[1] - o.y, r[2], r[3]]
            mine = [t for t in sichtbar if t.output == o.name]
            fokus = None
            # Offene Suche auf dieser Ausgabe: Sie hat den Tastaturfokus, die Ebene läge mit dem Rahmen über ihr.
            # Liegt sie über der ganzen Fläche (kleine oder keine aktive Kachel), malt die Ebene dort gar nichts:
            # Rahmen und Ecken der Kacheln darunter kreuzten sonst ihre Karte (Befund vom 6.12.).
            suche_hier = s is not None and o.x <= s[0] < o.x + o.w and o.y <= s[1] < o.y + o.h
            loecher = []
            if suche_hier and not any(tuple(t.applied[0]) == tuple(s) for t in mine):
                loecher.append(lokal(s))
            # Fokusrahmen nur, wenn es mehr als eine sichtbare Kachel gibt (sonst ist klar, wo der Fokus ist). Nicht, solange
            # eine Datei aus Dateien über einem Ziel hängt: Dann trägt das Ziel den Ring (Vorschlag 5).
            dlg = [d for d in self.dialoge.values() if d.applied is not None and self._dialog_ausgabe(d) == o.name]
            if (len(sichtbar) > 1 or dlg) and not suche_hier and self._ablage is None:
                for t in mine:
                    if t.id == self.focused_tile:
                        fokus = lokal(t.applied[0])
                for d in dlg:                    # der Dialog der aktiven Kachel hat die Tastatur
                    if d.kachel is not None and d.kachel == self.focused_tile:
                        fokus = lokal(d.applied)
            ausgaben[o.name] = {
                "kacheln": [lokal(t.applied[0]) for t in mine] + [lokal(d.applied) for d in dlg],
                "fokus": fokus,
                "felder": [lokal(r) for r in L.slot_rects(self._seiten_layout(o.name), self._area(o), self.gap)],
                "plus": [lokal(r) for _feld, r in self._plus_felder(o.name)],
            }
            laden = [lokal(r) for r in self._laden_felder(o.name)]
            if laden:
                ausgaben[o.name]["laden"] = laden
            a = self.anpassen
            if a is not None and a["ausgabe"] == o.name and self._seiten_layout(o.name) == L.ENTWURF:
                ausgaben[o.name]["anpassen"] = {"stand": a["stand"], "griffe": self._griffe(o)}
            # Kopfleiste (PLAN.md 3u): je sichtbare Kachel mit Kopfleiste ein Griff im Abstand über ihr. Nicht beim
            # Anpassen (dort liegen die Griffe der Teilungen im Abstand), nicht unter der offenen Suche, nicht beim
            # Ziehen einer Datei.
            if (self.kopf_cog and self.gap >= KOPF_GRIFF_AB and not suche_hier and self._ablage is None
                    and not (a is not None and a["ausgabe"] == o.name)):
                # Leiste oben, links oder rechts und ausgeblendet (PLAN.md 3y, 3zd): Verborgen bleibt ihr Streifen am
                # Rand frei, geholt die ganze Leiste (oben fallen dann die Griffe der oberen Reihe weg, links und rechts
                # werden die der äußeren Spalte kürzer). Die Ebene liegt dort wie die Leiste über den Fenstern und nähme
                # ihr sonst den Zeiger (11.12. in der VM gesehen: Griff über der Leiste).
                frei_oben, frei_links, frei_rechts = o.y, o.x, o.x + o.w
                rand = self._leiste_rand()
                if rand != "unten" and self._leiste_aus(o.name):
                    leiste = self.shells.get(o.name)
                    da = self._leiste_tastatur == o.name or bool(leiste and leiste.sichtbar)
                    d = self._leiste_dicke_an(rand) if da else LEISTE_STREIFEN
                    if rand == "oben":
                        frei_oben += d
                    elif rand == "links":
                        frei_links += d
                    else:
                        frei_rechts -= d

                def kopf(r):
                    y = max(r[1] - self.gap, frei_oben)
                    x0, x1 = max(r[0], frei_links), min(r[0] + r[2], frei_rechts)
                    return lokal((x0, y, x1 - x0, r[1] - y)) if y < r[1] and x0 < x1 else None
                koepfe = [k for k in (kopf(t.applied[0]) for t in mine
                                      if getattr(t.proc, "kopf", None) and t.applied[0][1] - self.gap >= o.y) if k]
                if koepfe:
                    ausgaben[o.name]["koepfe"] = koepfe
            z = self._kopf_ziehen
            if z is not None:
                k = self.tiles.get(z["id"])
                quelle = self._eff(k) if k is not None and k in mine else None
                ziel = z["ziel"][1] if z["ziel"] is not None and z["ziel"][0] == o.name else None
                if quelle is not None or ziel is not None:
                    ausgaben[o.name]["ziehen"] = {"quelle": quelle, "ziel": ziel}
            if self._hinweis_ort is not None and self._hinweis_ort[0] == o.name:
                loecher.append(lokal(self._hinweis_ort[1]))
            ab = self._ablage
            if ab is not None and o.x <= ab["rect"][0] < o.x + o.w and o.y <= ab["rect"][1] < o.y + o.h:
                # Datei wird gezogen: hier fällt sie hin. „+“ wird gezogen (PLAN.md 3z): hier käme das neue Fenster hin.
                ausgaben[o.name]["neu" if ab["art"] == "neu" else "ablage"] = lokal(ab["rect"])
            if loecher:
                ausgaben[o.name]["loecher"] = loecher
            if self._vorhang_zu():
                ausgaben[o.name] = {"kacheln": [], "fokus": None, "felder": [], "plus": []}
        aus = self.bildschirm_aus_s
        return {"bg": self.bg, "akzent": self.akzent, "radius": ECKEN_RADIUS, "ausgaben": ausgaben,
                "leerlauf": self.auto_sperre_s if self.sperre_url is not None else 0,
                "dimmen": aus // 2 if aus else 0, "aus": aus, "gedimmt": self.gedimmt and self.dimm_flaeche}

    def _griffe(self, o):
        """Griffe des Entwurfs in Ausgabe-Koordinaten (gemerkt, bis sich Entwurf, Fläche oder Abstand ändern)."""
        a = self._area(o)
        flaeche = Rect(a.x - o.x, a.y - o.y, a.w, a.h)
        key = (tuple(L.felder(L.ENTWURF)), flaeche, self.gap)
        if self._griffe_merk is None or self._griffe_merk[0] != key:
            self._griffe_merk = (key, [{"nr": g.nr, "achse": g.achse, "linie": g.linie, "von": g.von, "bis": g.bis,
                                        "stufen": g.stufen} for g in L.griffe(L.ENTWURF, flaeche, self.gap)])
        return self._griffe_merk[1]

    def _ebene_senden(self):
        if self.ebene is None or self.shutting_down:
            return
        bild = self._ebene_bild()
        if bild != self._ebene_last:
            self._ebene_last = bild
            self.ebene.bild(bild)

    def set_ebene(self, ebene):
        """Ebene an (Objekt) oder aus (None). Mit Ebene entfällt Sways eckiger Rahmen."""
        with self.lock:
            if self.shutting_down:
                return
            self.ebene = ebene
            self._ebene_last = None
            # Eine neue Ebene kennt den alten Leerlauf nicht und meldete "wach" nie: lieber gleich aufwachen
            self._wach()
            rahmen = ebene is None
            if rahmen != self.rahmen:
                self.rahmen = rahmen
                for t in self.tiles.values():
                    t.applied = None
                self._apply_all()
            self._ebene_senden()

    def set_darstellung(self, bg=None, akzent=None, gap=None):
        """Hintergrund, Akzentfarbe und Abstand zur Laufzeit ändern (Werte prüft der Aufrufer:
        Farben #rrggbb, Abstand gerade 0..64). Kacheln, Sway-Hintergrund, Ebene und Shell folgen."""
        with self.lock:
            if self.shutting_down:
                return
            if gap is not None and gap != self.gap:
                for o in self.outputs:
                    L.slot_rects(self._layout(o.name), self._area(o), gap)   # wirft bei zu großem Abstand
                self.gap = gap
                for t in self.tiles.values():
                    t.applied = None
                self._apply_all()
            if bg is not None:
                self.bg = bg
            if akzent is not None:
                self.akzent = akzent
            self.comp.set_appearance(self.bg, self.akzent)
            self._bump()

    def _output_names(self):
        return [o.name for o in self.outputs]

    def _get_output(self, name):
        for o in self.outputs:
            if o.name == name:
                return o
        raise not_found("Ausgabe %r gibt es nicht" % (name,))

    def _focused_output_name(self):
        try:
            for o in self.comp.outputs():
                if o.focused:
                    return o.name
        except Exception:  # Compositor-Abfrage fehlgeschlagen: erste Ausgabe nehmen
            log.exception("Fokus-Abfrage fehlgeschlagen")
        if self.focused_tile in self.tiles:
            return self.tiles[self.focused_tile].output
        return self.outputs[0].name if self.outputs else None

    def _resolve_output(self, name):
        if name in (None, "", "focused"):
            name = self._focused_output_name()
            if name is None:
                raise ApiError(409, "no_output", "keine Ausgabe vorhanden")
        if not isinstance(name, str):
            raise bad_request("bad_output", "Ausgabe muss ein Name sein")
        self._get_output(name)
        return name

    def _get_tile(self, tid):
        if tid == "focused":
            tid = self.focused_tile
            if tid not in self.tiles:
                raise not_found("Kein Fenster aktiv")
        if tid not in self.tiles:
            raise not_found("Fenster %r gibt es nicht" % (tid,))
        return self.tiles[tid]

    def _tiles_on(self, name):
        return [t for t in self.tiles.values() if t.output == name]

    def _layout(self, name):
        """Layout, nach dem die Ausgabe angeordnet wird: beim Anpassen der Entwurf, sonst ihr Layout."""
        a = self.anpassen
        if a is not None and a["ausgabe"] == name:
            return L.ENTWURF
        return self.layouts[name]

    def _area(self, o):
        """Fläche der Kacheln: die Ausgabe ohne den Platz der Leiste an ihrem Rand."""
        d = self._leiste_dicke(o.name)
        rand = self._leiste_rand()
        if rand == "oben":
            return Rect(o.x, o.y + d, o.w, o.h - d)
        if rand == "links":
            return Rect(o.x + d, o.y, o.w - d, o.h)
        if rand == "rechts":
            return Rect(o.x, o.y, o.w - d, o.h)
        return Rect(o.x, o.y, o.w, o.h - d)

    def _leiste_dicke(self, name):
        """Platz, den die Leiste an ihrem Rand braucht (unten und oben ihre Höhe, links und rechts ihre Breite):
        keinen, wenn sie ausgeblendet ist."""
        return 0 if self._leiste_aus(name) else self._leiste_dicke_an(self._leiste_rand())

    @staticmethod
    def _leiste_dicke_an(rand):
        return LEISTE_BREITE if rand in LEISTE.SENKRECHT else BAR_HEIGHT

    def _leiste_rand(self):
        """Rand, an dem die Leiste liegt: die Einstellung, wenn ihr cog es kann, sonst unten. Oben als Ebene erst ab
        Patch 0020, als Fenster immer (der Kern legt es hin); links und rechts nur als Ebene mit Raum für Tipps ab Patch
        0021 (Menüs und Texte stehen im Raum neben ihr)."""
        r = self.leiste_rand
        if r == "oben" and (self.leiste_oben_cog or not self.leiste_ebene):
            return r
        if r in LEISTE.SENKRECHT and self.leiste_seite_cog and self.leiste_ebene and self.leiste_plus:
            return r
        return "unten"

    def _leiste_oben(self):
        """Liegt die Leiste oben (_leiste_rand)?"""
        return self._leiste_rand() == "oben"

    def _bar_rect(self, o):
        rand = self._leiste_rand()
        if rand == "links":
            return Rect(o.x, o.y, LEISTE_BREITE, o.h)
        if rand == "rechts":
            return Rect(o.x + o.w - LEISTE_BREITE, o.y, LEISTE_BREITE, o.h)
        return Rect(o.x, o.y if rand == "oben" else o.y + o.h - BAR_HEIGHT, o.w, BAR_HEIGHT)

    @staticmethod
    def _seiten_breite(o):
        """Breite der Seite einer senkrechten Leiste: Leiste und Raum für Menüs und Texte, höchstens die Ausgabe."""
        return max(1, min(o.w, LEISTE_BREITE + SEITEN_RAUM))

    def _reihe(self, name):
        """Kacheln der Ausgabe in ihrer Reihenfolge (Position = Tile.slot; bei Gleichstand Öffnungsreihenfolge)."""
        return sorted(self._tiles_on(name), key=lambda t: t.slot)

    def _ordnen(self, name):
        """Positionen gültig machen. Passen alle Kacheln auf einen Desktop, ist die Position das Feld:
        belegte Felder bleiben, neue oder doppelte Kacheln (z. B. ANS_ENDE) bekommen das erste freie Feld.
        Sonst lückenlos 0..n-1 in der bisherigen Reihenfolge (daraus entstehen die Desktops)."""
        reihe = self._reihe(name)
        n = L.slot_count(self._layout(name))
        if len(reihe) > n:
            for i, t in enumerate(reihe):
                t.slot = i
            return
        belegt, rest = set(), []
        for t in reihe:
            if 0 <= t.slot < n and t.slot not in belegt:
                belegt.add(t.slot)
            else:
                rest.append(t)
        for t, f in zip(rest, [i for i in range(n) if i not in belegt]):
            t.slot = f

    def _plan(self, name):
        """(Plätze je Kachel, Desktops, sichtbarer Desktop) einer Ausgabe – reine Ableitung über layout.anordnen."""
        o = self._get_output(name)
        eintraege = [(t.id, t.slot) for t in self._reihe(name)]
        return L.anordnen(self._layout(name), self._area(o), eintraege, self.seite.get(name, 0), self.gap)

    def _eff(self, t):
        """Feld der Kachel auf ihrem Desktop."""
        return self._plan(t.output)[0][t.id].slot

    def _feld_pos(self, name, feld):
        """Position für Feld `feld` auf dem sichtbaren Desktop (leeres Feld: ans Ende)."""
        self._ordnen(name)
        _place, teile, seite = self._plan(name)
        lay, positionen = teile[seite]
        if not isinstance(feld, int) or isinstance(feld, bool) or not 0 <= feld < L.slot_count(lay):
            raise bad_request("bad_slot", "Feld muss 0..%d sein" % (L.slot_count(lay) - 1))
        if len(teile) == 1:
            return feld                  # ein Desktop: Position = Feld (auch ein freies)
        return self._reihe(name)[positionen[feld]].slot

    def _freie_felder(self, name):
        """Freie Felder einer Ausgabe: [(Feld, Rect)]. Es gibt sie nur, wenn alle Kacheln auf einen Desktop passen;
        ohne Kachel ist jedes Feld des Layouts frei."""
        place, teile, _seite = self._plan(name)
        if len(teile) != 1:
            return []
        belegt = set(p.slot for p in place.values())
        felder = L.slot_rects(teile[0][0], self._area(self._get_output(name)), self.gap)
        return [(i, r) for i, r in enumerate(felder) if i not in belegt]

    def _ueber_feldern(self, name):
        """Was auf der Ausgabe über den Feldern liegt und von der Ebene (über allen Fenstern) frei bleiben muss: die
        offene Suche und gezeigte Dateidialoge (S3; ohne Kachel mittig oder als Reiter über dem Nachbarfeld)."""
        r = [self._suche_lage] if self._suche_offen() and self._suche_lage is not None else []
        return r + [d.applied for d in self.dialoge.values()
                    if d.applied is not None and self._dialog_ausgabe(d) == name]

    @staticmethod
    def _frei_von(r, decken):
        return all(r[0] >= s[0] + s[2] or s[0] >= r[0] + r[2] or r[1] >= s[1] + s[3] or s[1] >= r[1] + r[3]
                   for s in decken)

    def _plus_felder(self, name):
        """Freie Felder, in denen die Ebene ein Plus zeichnet (ein Klick öffnet dort die Suche, plus_klick). Keins
        hinter dem Vorhang, beim Anpassen der Aufteilung dieser Ausgabe, unter der offenen Suche oder unter einem
        Dateidialog: die Ebene liegt über allen Fenstern und finge dort seine Klicks. Seit 22.12. (PLAN.md 3zk) hat
        eine Aufteilung von selbst kein freies Feld mehr (L.passend): Ein Plus gibt es so nur auf einem leeren
        Bildschirm und in einer selbst gewählten Aufteilung mit Platz; sonst ist es das „+“ der Leiste."""
        a = self.anpassen
        if self._vorhang_zu() or (a is not None and a["ausgabe"] == name):
            return []
        decken = self._ueber_feldern(name)
        return [(i, r) for i, r in self._freie_felder(name) if self._frei_von(r, decken)]

    def _laden_felder(self, name):
        """Felder des sichtbaren Desktops, deren Kachel noch kein Fenster hat (eben gestartet) oder deren Fenster noch
        unsichtbar auf "bereit" wartet: Die Ebene zeichnet dort den feinen Rand eines freien Feldes ohne Plus. So bleibt
        das Feld zu sehen, bis das Fenster erscheint, statt eines schwarzen Lochs (Befund 6.12.). Nicht unter der
        offenen Suche und keinem Dateidialog: die Ebene liegt auch über ihnen."""
        place, _teile, _seite = self._plan(name)
        decken = self._ueber_feldern(name)
        return [p.rect for tid, p in place.items() if p.visible and not self._sichtbar_bereit(self.tiles[tid])
                and self._frei_von(p.rect, decken)]

    def _setze(self, t, target, pos):
        """Kachel t an Position pos der Ausgabe target. Liegt dort eine andere Kachel, tauschen beide
        die Plätze (auch über Ausgaben hinweg). pos hinter dem Ende: anhängen. Rückgabe: getauschte Kachel."""
        self._ordnen(t.output)
        if target != t.output:
            self._ordnen(target)
        u = next((x for x in self._tiles_on(target) if x is not t and x.slot == pos), None)
        alt_out, alt_pos = t.output, t.slot
        if u is not None:
            u.output = u.home_output = alt_out
            u.slot = alt_pos
            u.applied = None
        t.output = t.home_output = target
        t.slot = pos
        t.applied = None
        return u

    def _apply(self, name):
        """Legt alle Kacheln einer Ausgabe gemäß Layout und sichtbarem Desktop an den Compositor. Alles in einem
        Schritt (Compositor.gemeinsam): Sway zeigt den neuen Stand erst, wenn alle Fenster in neuer Größe gezeichnet
        haben, ohne Zwischenstände (PLAN.md 3q)."""
        with self.comp.gemeinsam():
            self._anlegen(name)

    def _anlegen(self, name):
        try:
            self._get_output(name)
        except ApiError:
            return
        self._ordnen(name)
        # Regel: Liegt die aktive Kachel auf dieser Ausgabe, ist ihr Desktop der sichtbare (auch nachdem
        # Schließen, Verschieben oder ein Layoutwechsel die Reihenfolge verändert hat).
        # Ausnahme: Fehlt ihr Fenster noch (eben gestartet), bleibt der bisherige Desktop sichtbar, bis es erscheint
        # (on_window_new), höchstens bis desktop_bis (_desktop_ablauf). Der Wechsel geschieht dann in einem Schritt.
        ft = self.tiles.get(self.focused_tile)
        wartend = None
        if ft is not None and ft.output == name:
            ziel = self._plan(name)[0][ft.id].seite
            if ziel != self.seite.get(name, 0) and self._desktop_wartet(ft):
                self._desktop_spaeter(ft)
                wartend = ft            # hat sie schon ein Fenster, liegt es unsichtbar über dem bisherigen Desktop
            else:
                self.seite[name] = ziel
        place, _teile, seite = self._plan(name)
        self.seite[name] = seite
        tiles = self._reihe(name)
        # Erst zeigen, dann verstecken. Sway führt die Befehle als Transaktionen der Reihe nach aus, und eine
        # Transaktion mit einem Fenster in neuer Größe wartet, bis es neu gezeichnet ist (bis 200 ms). Versteckte der
        # Daemon zuerst, waren die alten Fenster sofort weg und der Bildschirm schwarz, bis das neue kam (Befund 6.12.:
        # rund 0,15 s beim Wechsel auf den Desktop einer neuen Kachel). So verschwinden die alten erst, wenn die neuen
        # da sind. Danach liegen nie zwei sichtbare Fenster übereinander.
        # Vorhang (gesperrt, Einrichtung): alle verstecken (danach legt _apply sie wieder an).
        # Dateidialog einer sichtbaren Kachel (3i S3): Er bekommt einen Teil ihres Feldes, die Kachel den Rest
        # (layout.popup_teilung). Reicht das Feld nicht, liegt er auf dem ganzen Feld und ihr Fenster ist so lange
        # versteckt (Reiter-Fallback). Er kommt nach ihr: scratchpad show gibt ihm den Fokus. Die Dateiauswahl (K4,
        # Dialog.seite) liegt immer so auf dem ganzen Feld: Die Seite passt sich an, wie die Kachel selbst.
        gezeigt = set()
        if not self._vorhang_zu():
            for t in tiles:
                p = place[t.id]
                if not (p.visible or t is wartend):
                    continue
                sichtbar = t is not wartend and self._bereit(t)
                rect, d, d_rect = p.rect, None, None
                if sichtbar:
                    d = self._dialog_der_kachel(t.id)
                if d is not None:
                    rect, d_rect = (None, None) if d.seite else L.popup_teilung(p.rect, self.gap, d.mindest)
                    if rect is None:
                        d_rect = L.popup_reiter(p.rect, self._area(self._get_output(name)), d.mindest, self.gap)
                if rect is None:
                    if t.win is not None and t.applied != (None, False):
                        self.comp.hide(t.win)
                        t.applied = (None, False)
                else:
                    want = (tuple(rect), True if sichtbar else UNSICHTBAR)
                    if t.win is None or t.applied != want:
                        # Stromsparen S3: erst auftauen, dann zeigen – Sway wartet beim Umlegen auf die Antwort
                        auftauen(t.proc, "sichtbar")
                    if t.win is not None and t.applied != want:
                        self.comp.show(t.win, rect, frame=self.rahmen, unsichtbar=not sichtbar)
                        t.applied = want
                        self._umgelegt()
                    if t.win is not None and not sichtbar:
                        self._desktop_spaeter(t)    # spätestens zu desktop_bis sichtbar, auch ohne "bereit"
                if d is not None:
                    self._dialog_zeigen(d, d_rect)
                    gezeigt.add(d.win)
        for t in tiles:
            p = place[t.id]
            if t.win is not None and (self._vorhang_zu() or not (p.visible or t is wartend)) \
                    and t.applied != (None, False):
                if t.applied is not None and t.applied[1]:
                    t.zuletzt_sichtbar = time.monotonic()   # Stromsparen S3: ab jetzt zählt die Wartezeit
                self.comp.hide(t.win)
                t.applied = (None, False)
        # Dialoge der Kacheln dieser Ausgabe, die gerade nicht zu sehen sind (Kachel verdeckt oder Vorhang; ein älterer
        # Dialog derselben Kachel wartet hinter dem neuesten)
        for d in self.dialoge.values():
            t = self.tiles.get(d.kachel)
            if t is not None and t.output == name and d.win not in gezeigt and d.applied is not None:
                self.comp.hide(d.win)
                d.applied = None

    def _apply_all(self):
        with self.comp.gemeinsam():
            for name in self._output_names():
                self._apply(name)
            for d in list(self.dialoge.values()):
                if d.kachel is None:
                    self._dialog_mitte(d)

    # ------------------------------------------------------------------
    # Dateidialoge der Desktop-Programme (3i S3)
    # ------------------------------------------------------------------
    def _dialog_der_kachel(self, tid):
        """Der neueste Dialog der Kachel (oder None); ältere warten versteckt dahinter."""
        d = None
        for x in self.dialoge.values():
            if x.kachel == tid:
                d = x
        return d

    def _dialog_zeigen(self, d, rect):
        want = tuple(int(v) for v in rect)
        if d.applied != want:
            self.comp.show(d.win, Rect(*want), frame=self.rahmen)
            d.applied = want
            self._umgelegt()

    def _dialog_mitte(self, d):
        """Dialog ohne Kachel: mittig auf seiner Ausgabe (beim Erscheinen die aktive), hinter dem Vorhang versteckt."""
        if self._vorhang_zu():
            if d.applied is not None:
                self.comp.hide(d.win)
                d.applied = None
            return
        try:
            d.ausgabe = self._resolve_output(d.ausgabe if d.ausgabe in self._output_names() else None)
            o = self._get_output(d.ausgabe)
        except ApiError:
            return
        self._dialog_zeigen(d, L.popup_mitte(self._area(o), mindest=d.mindest))

    def _dialog_neu(self, win, pid):
        t = self.tiles.get(self.focused_tile)
        d = Dialog(win, pid, t.id if t is not None else None)
        self.dialoge[win] = d
        log.info("Dateidialog %s (PID %s) für Kachel %s", win, pid, d.kachel)
        # Die Tastatur in den Dialog (Sways scratchpad show gibt sie ihm schon; die offene Suche behält sie)
        if t is not None:
            self._apply(t.output)
            if d.applied is not None and t.win is not None:
                self._fenster_fokus(t.win)
        else:
            self._dialog_mitte(d)
            if d.applied is not None and not self._suche_offen():
                self._comp_fokus(win)
        self._bump()

    def _programm_fenster(self, t, win, pid):
        """Weiteres Fenster eines Programms (3i S4): wie ein Dateidialog im Teilbereich seiner Kachel. Die Tastatur
        bekommt es nur, wenn seine Kachel gewählt ist. Kommt es nach der Bitte zu schließen, fragt das Programm nach
        („Änderungen speichern?“): Die Bitte ist damit beantwortet, ein weiteres Schließen bittet wieder, statt es zu
        beenden (sonst verlöre ein schneller zweiter Druck die Arbeit, die es eben retten will). Die Frage soll man
        sehen (S5): Eine verdeckte Kachel (über die Leiste geschlossen) kommt dafür nach vorn; sonst bliebe sie
        unbemerkt, und mit Stromsparen fröre der Takt das Programm samt Frage wieder ein."""
        d = Dialog(win, pid, t.id, eigen=True)
        self.dialoge[win] = d
        if t.schliesst is not None:
            t.schliesst = None
            log.info("Programm-Kachel %s (%s) fragt nach", t.id, t.programm)
            if self.focused_tile != t.id and not self._vorhang_zu():
                self.focused_tile = t.id         # vor _apply: zeigt den Desktop dieser Kachel (wie _focus)
                self.focus_pending = None
                entdrosseln(t.proc, "Fokus")
        log.info("Fenster %s des Programms %s (Kachel %s) im Teilbereich", win, t.programm, t.id)
        self._apply(t.output)
        if d.applied is not None and t.win is not None and self.focused_tile == t.id:
            self._fenster_fokus(t.win)
        self._bump()

    def _programm_hauptfenster(self, t):
        """Das Fenster einer Programm-Kachel ist zu, das Programm läuft weiter: Sein neuestes eigenes weiteres Fenster
        wird die Kachel (z. B. das Dokument nach dem Startfenster); sonst wird es das nächste, das erscheint."""
        d = None
        for x in self.dialoge.values():
            if x.kachel == t.id and x.eigen:
                d = x
        if d is not None:
            del self.dialoge[d.win]
            t.win = d.win
            t.applied = None
            log.info("Fenster %s ist jetzt die Kachel %s (%s)", d.win, t.id, t.programm)
            if self.focused_tile == t.id:
                self._fenster_fokus(t.win)

    def _programm_fenster_weg(self, t):
        """Das Programm ist beendet, samt allem in seiner cgroup (ProgrammProzess räumt sie vor on_exit): Auch seine
        weiteren Fenster sind weg oder gehen gleich. Der Kern fasst sie nicht mehr an; Sway lehnt Befehle dafür ab
        ("No matching node", 9.12. in der VM). Dateidialoge laufen im Portal weiter: Die schließt _remove_tile."""
        t.win = t.applied = None
        for w in [w for w, d in self.dialoge.items() if d.kachel == t.id and d.eigen]:
            del self.dialoge[w]

    def _dialoge_schliessen(self, tid):
        """Die Kachel geht zu: ihre Dialoge auch (das Programm bekommt "abgebrochen"). Sofort aus dem Bild, das Fenster
        endet gleich danach (on_window_close findet es dann nicht mehr)."""
        for d in [x for x in self.dialoge.values() if x.kachel == tid]:
            del self.dialoge[d.win]
            log.info("Dateidialog %s geht mit Kachel %s zu", d.win, tid)
            if d.applied is not None:
                self.comp.hide(d.win)
            self.comp.close(d.win)

    # ------------------------------------------------------------------
    # Dateiauswahl der Web- und App-Kacheln (PLAN.md 3k, K4)
    # ------------------------------------------------------------------
    def _on_dateiwahl(self, proc, kennung, mehrfach, typen):
        """cog meldet (eigener Thread, Patch 0001): Die Seite der Kachel will Dateien, nach einem Klick auf ein
        Dateifeld. Die Dateien-Seite zum Wählen startet gleich in der Größe ihres Platzes (_wahl_rect, Startgröße wie
        bei Kacheln) und erscheint genau auf dem Feld der Kachel (_dateiwahl_fenster). Immer nur eine Auswahl
        zugleich: Jede weitere Anfrage bricht gleich ab (die Seite bekommt keine Datei; ein neuer Klick fragt
        wieder)."""
        from . import dateiwahl as W
        with self.lock:
            t = next((x for x in self.tiles.values() if x.proc is proc), None)
            grund = None
            if t is None or proc.stopping or self.shutting_down:
                grund = "Kachel geht zu"
            elif self.dateiwahl is not None:
                grund = "schon eine Auswahl offen"
            elif self.dateiwahl_url is None:
                grund = "keine Auswahl-Seite"
            else:
                self._wahl_nr += 1
                w = Dateiwahl(self._wahl_nr, t.id, proc, kennung, mehrfach, typen)
                url = self.dateiwahl_url(w.nr, mehrfach, W.endungen(typen), self._wahl_fuer(t))
                w.view.proc = self.make_process("dateiwahl", url, self.bg, self._on_process_exit)
                # Ohne Startgröße zeichnete cog erst mit 1024 × 768; bei einem schwebenden Fenster übernimmt Sway das,
                # wenn das Bild vor der neuen Größe kommt (Befund 11.12. in Full HD)
                r = self._wahl_rect(t)
                w.view.proc.startgroesse = self.comp.inhalt(r, frame=self.rahmen) if r is not None else None
                if hasattr(w.view.proc, "rechtsklick_seite"):
                    w.view.proc.rechtsklick_seite = True     # kein Menü von cog (Neu laden verlöre das Token)
                try:
                    w.view.proc.start()
                except Exception as e:
                    grund = "Auswahl-Seite startet nicht (%s)" % e
                else:
                    self.dateiwahl = w
                    log.info("Dateiauswahl %d für Kachel %s (%s, %s)", w.nr, t.id, "mehrere" if mehrfach else "eine",
                             ",".join(typen) or "alle Typen")
                    return
            log.info("Dateiauswahl der Kachel %s abgebrochen: %s", t.id if t is not None else "?", grund)
        proc.dateiwahl_antwort(kennung, None)

    def _wahl_rect(self, t):
        """Platz der Dateiauswahl wie in _apply (Dialog.seite): das Feld der Kachel, in sehr kleinen Feldern etwas
        größer (layout.WAHL_MIN); None, wenn die Kachel noch kein Feld hat."""
        try:
            r = self._plan(t.output)[0][t.id].rect
            bereich = self._area(self._get_output(t.output))
        except (ApiError, KeyError):
            return None
        return L.popup_reiter(r, bereich, L.WAHL_MIN, self.gap)

    def _wahl_fuer(self, t):
        """Wer fragt (nur als Text auf der Auswahl-Seite): bei Web-Kacheln die Domain der Seite, bei Apps ihr Name."""
        if t.art == "app":
            return (self.apps.titel(t.app) if self.apps is not None else None) or t.app or ""
        from urllib.parse import urlsplit
        try:
            return urlsplit(t.current_url or t.url or "").hostname or ""
        except ValueError:
            return ""

    def _dateiwahl_fenster(self, w, win, pid):
        """Das Fenster der Auswahl-Seite ist da: ein Dialog ihrer Kachel genau auf deren Feld (Dialog.seite; die
        Kachel ist so lange versteckt). Die Kachel ist die gewählte, die Tastatur geht in die Auswahl (_fenster_fokus
        leitet auf den Dialog um). Verdeckt oder gesperrt wartet er versteckt wie jeder Dialog."""
        w.view.win = win
        t = self.tiles.get(w.tile_id)
        if t is None:
            self._dateiwahl_ende("Kachel weg")
            return
        d = Dialog(win, pid, t.id, seite=True)
        self.dialoge[win] = d
        log.info("Dateiauswahl %d auf dem Feld der Kachel %s (Fenster %s)", w.nr, t.id, win)
        if self.focused_tile != t.id and not self._vorhang_zu():
            self.focused_tile = t.id
            self.focus_pending = None
            entdrosseln(t.proc, "Fokus")
        self._apply(t.output)
        if d.applied is not None and t.win is not None and self.focused_tile == t.id:
            self._fenster_fokus(t.win)
        self._bump()

    def _dateiwahl_ende(self, grund, pfade=None):
        """Die Auswahl ist vorbei (Aufrufer hält das Lock): Antwort an cog (pfade oder Abbruch), ihr Fenster weg, ihre
        Seite beenden. Die Kachel ist wieder auf ihrem Feld zu sehen und bekommt, wenn sie gewählt ist, die
        Tastatur."""
        w, self.dateiwahl = self.dateiwahl, None
        if w is None:
            return
        w.proc.dateiwahl_antwort(w.kennung, pfade)
        if pfade:
            log.info("Dateiauswahl %d: %d Datei(en) an Kachel %s", w.nr, len(pfade), w.tile_id)
        else:
            log.info("Dateiauswahl %d abgebrochen: %s", w.nr, grund)
        d = self.dialoge.pop(w.view.win, None) if w.view.win is not None else None
        if d is not None:
            if d.applied is not None:
                self.comp.hide(d.win)
            t = self.tiles.get(d.kachel)
            if t is not None and not self.shutting_down:
                t.applied = None
                self._apply(t.output)
                if self.focused_tile == t.id and t.win is not None:
                    self._fenster_fokus(t.win)
        if w.view.proc is not None and not w.view.proc.stopping:
            w.view.proc.stop()
        self._bump()

    def _offene_wahl(self, anfrage):
        w = self.dateiwahl
        if w is None or w.nr != anfrage:
            raise ApiError(409, "selection_closed", "Diese Auswahl ist nicht mehr offen")
        return w

    def dateiwahl_ziel(self, anfrage, anzahl):
        """dateiwahl.waehlen, bevor der Daemon die Dateien ablegt: Ist die Auswahl anfrage noch offen, und passt die
        Zahl (bei Einzelauswahl genau eine)? -> Upload-Ordner der Kachel."""
        with self.lock:
            w = self._offene_wahl(anfrage)
            if anzahl != 1 and not w.mehrfach:
                raise ApiError(400, "single_file", "Hier geht nur eine Datei")
            ordner = getattr(w.proc, "dateiwahl_ordner", None)
            if not ordner or self.hochladen is None:
                raise ApiError(409, "no_upload_dir", "Das Fenster hat keinen Upload-Ordner")
            return ordner

    def dateiwahl_fertig(self, anfrage, pfade):
        """Die gewählten Dateien liegen im Upload-Ordner: Pfade an cog, die Auswahl geht zu."""
        with self.lock:
            self._offene_wahl(anfrage)
            self._dateiwahl_ende("gewählt", list(pfade))
            return {"dateien": len(pfade)}

    def dateiwahl_abbrechen(self, anfrage):
        """Abbrechen auf der Auswahl-Seite (oder Esc): Die Kachel bekommt keine Datei."""
        with self.lock:
            self._offene_wahl(anfrage)
            self._dateiwahl_ende("Abbrechen")
            return {"abgebrochen": True}

    def dateiwahl_stand(self):
        """Die offene Auswahl (für onectl und Tests): Nummer, Kachel, mehrfach, Typen, ob sie zu sehen ist."""
        with self.lock:
            w = self.dateiwahl
            if w is None:
                return {"offen": False}
            d = self.dialoge.get(w.view.win) if w.view.win is not None else None
            return {"offen": True, "anfrage": w.nr, "kachel": w.tile_id, "mehrfach": w.mehrfach,
                    "typen": list(w.typen), "gezeigt": d is not None and d.applied is not None}

    def _dialog_ausgabe(self, d):
        t = self.tiles.get(d.kachel)
        return t.output if t is not None else d.ausgabe

    def _place_shell(self, s):
        self._leiste_lage(s)          # als Ebene (Patch 0009): über oder unter die Fenster, je nach Lage
        if self._vorhang_zu():
            if s.win is not None and s.applied != VERSTECKT:
                self.comp.hide(s.win)
                s.applied = VERSTECKT
            return
        try:
            o = self._get_output(s.output)
        except ApiError:
            return
        want = tuple(self._bar_rect(o))
        if s.win is not None and s.applied != want:
            self.comp.show(s.win, Rect(*want))
            s.applied = want
            self._umgelegt()

    def _suche_offen(self):
        return self.suche is not None and self.suche.offen and self.suche.win is not None

    def _feld_aus_suche(self, name):
        """(Feld, Kachel, die dafür geht) für das, was die offene Suche öffnet. Sie liegt über der aktiven Kachel:
        Das Neue kommt in deren Feld und ersetzt sie, sie wird geschlossen wie ein Browser-Tab (entschieden am
        6.12.). Nach Shift+Enter (suche_ins_freie_feld) bleibt sie, und das Neue kommt ins nächste freie Feld.
        Über einem Plus geöffnet (plus_klick): genau dieses freie Feld; ist es inzwischen belegt, das nächste.
        Ohne Suche oder ohne aktive Kachel auf dieser Ausgabe: (None, None), also das nächste freie Feld.
        Ist bei Shift+Enter (oder Super+N, neues_fenster) kein Feld frei, wächst die Ansicht um eins (_wachsen).
        Ziel (Ausgabe, None): „+“ in der Leiste dieser Ausgabe ohne freies Feld (neues_fenster mit Ausgabe)."""
        if not self._suche_offen():
            return None, None
        frei, self._suche_frei = self._suche_frei, False
        z = self._suche_ziel
        if z is not None and z[1] is not None:
            if z[0] == name and z[1] in [f for f, _r in self._freie_felder(name)]:
                return z[1], None
            return None, None
        if frei and (z is None or z[0] == name):
            self._wachsen(name)
            return None, None
        if z is not None:
            return None, None
        t = self.tiles.get(self.focused_tile)
        if t is None or t.output != name:
            return None, None
        if t.art == PROGRAMM:
            # Ein Programm ersetzt sie nie (es könnte ungespeicherte Arbeit haben): Das Neue kommt daneben, wie nach
            # Shift+Enter (3i S4).
            self._wachsen(name)
            return None, None
        return self._eff(t), t

    def _wachsen(self, name):
        """Ein Fenster mehr in derselben Ansicht: Ist auf der Ausgabe kein Feld frei und passen alle Kacheln auf
        einen Desktop, bekommt sie die Aufteilung, die für ein Fenster mehr genau passt (Voll → Hälften → Spalten →
        Viertel → Sechstel mit doppeltem Feld links → Sechstel → …, L.gewachsen und L.passend, 22.12.; über Viertel
        hinaus nur mit Feldern ab L.MIN_FELD, sonst die nächste Stufe). Die Kacheln
        ziehen dabei in die Felder, die ihre bisherigen am meisten überdecken (L.umziehen); frei bleiben die übrigen. In
        einer eigenen Ansicht (Felder geteilt, 12.12.) wird ihr größtes Feld geteilt, die Kacheln bleiben, wo sie sind.
        Sonst (eigenes Layout, Neuntel voll, zu klein, schon mehrere Desktops, Anpassen läuft) bleibt alles, und das Neue
        kommt wie immer auf einen weiteren Desktop. Gegenstück: _schrumpfen. Rückgabe: True, wenn die Aufteilung
        gewachsen ist."""
        a = self.anpassen
        if (a is not None and a["ausgabe"] == name) or self._freie_felder(name):
            return False
        self._ordnen(name)
        reihe = self._reihe(name)
        g = L.gewachsen(self.layouts[name], [(t.id, t.slot) for t in reihe], self._area(self._get_output(name)),
                        self.gap)
        if g is None:
            return False
        self.layouts[name], eintraege = g
        felder = dict(eintraege)
        for t in reihe:
            t.slot = felder[t.id]
        self._vor_allein.pop(name, None)
        return True

    def _schrumpfen(self, name):
        """Ein Fenster ist zu oder auf einen anderen Bildschirm gegangen (21.12., PLAN.md 3zj; seit 22.12., 3zk, ohne
        freies Feld): Passen alle Kacheln der Ausgabe auf einen Desktop und bleibt ein Feld frei, wird die Aufteilung
        die, die genau passt (L.geschrumpft, L.passend); die Kacheln ziehen um wie beim Wachsen. Nicht
        in eigenen Layouts, nicht während Anpassen und nicht, solange die Suche vorläufig in einem neuen Feld liegt
        (_vorlaeufig_ende holt es nach). Bei Super+F schrumpft die Aufteilung, die danach zurückkommt. Wer selbst ein
        größeres Layout wählt, behält es bis zum nächsten Schließen. Aufrufer hält das Lock; _apply macht er.
        Rückgabe: True, wenn die Aufteilung geschrumpft ist."""
        a, v = self.anpassen, self._vorlaeufig
        if (a is not None and a["ausgabe"] == name) or (v is not None and v["ausgabe"] == name):
            return False
        if name not in self.layouts:
            return False
        try:
            flaeche = self._area(self._get_output(name))
        except ApiError:                    # Ausgabe eben weg
            return False
        vorher = self._vor_allein.get(name)
        if vorher is not None and self.layouts[name] == "full":
            # Super+F: Die Ausgabe zeigt Voll; was zurückkommt, ist die gemerkte Aufteilung (mit allen in Reihenfolge).
            neu = L.kleiner(vorher, len(self._reihe(name)), flaeche, self.gap) if L.gilt(vorher) else None
            if neu is not None:
                self._vor_allein[name] = neu
                log.info("Ansicht nach Super+F schrumpft: %s -> %s", vorher, neu)
            return False
        self._ordnen(name)
        reihe = self._reihe(name)
        alt = self.layouts[name]
        g = L.geschrumpft(alt, [(t.id, t.slot) for t in reihe], flaeche, self.gap)
        if g is None:
            return False
        self.layouts[name], eintraege = g
        felder = dict(eintraege)
        for t in reihe:
            t.slot = felder[t.id]
        log.info("Ansicht schrumpft: %s -> %s (%d Fenster)", alt, self.layouts[name], len(reihe))
        return True

    def _vorlaeufig_wachsen(self, name):
        """„+“ und Super+N (11.12., PLAN.md 3u: „gleich so tun, als wäre das Fenster da“): Die Aufteilung wächst sofort,
        die Fenster rücken, und die Suche liegt im neuen Feld. Merkt sich, wie es vorher war: Schließt die Suche, ohne
        etwas dorthin zu öffnen, wird es wieder so (_vorlaeufig_ende). Rückgabe: das neue freie Feld oder None."""
        reihe = self._reihe(name)
        vorher = {"ausgabe": name, "layout": self.layouts[name], "slots": {t.id: t.slot for t in reihe},
                  "vor_allein": self._vor_allein.get(name)}
        if not self._wachsen(name):
            return None
        belegt = set(t.slot for t in reihe)
        feld = min(i for i in range(L.slot_count(self.layouts[name])) if i not in belegt)
        self._vorlaeufig = dict(vorher, neu=self.layouts[name], feld=feld)
        log.info("Ansicht wächst vorläufig: %s -> %s (Feld %d)", vorher["layout"], self.layouts[name], feld)
        self._apply(name)
        return feld

    def _vorlaeufig_ende(self):
        """Die Suche ist zu. Liegt im vorläufigen Feld (_vorlaeufig_wachsen) kein Fenster, wird die Aufteilung wieder wie
        vorher, mit denselben Feldern. Hat sich inzwischen etwas geändert (anderes Layout, ein Fenster mehr oder weniger,
        eins im Feld), bleibt es, wie es ist. Aufrufer hält das Lock."""
        v, self._vorlaeufig = self._vorlaeufig, None
        if v is None:
            return
        name = v["ausgabe"]
        if self.layouts.get(name) != v["neu"] or (self.anpassen is not None and self.anpassen["ausgabe"] == name):
            return
        reihe = self._reihe(name)
        if any(t.slot == v["feld"] for t in reihe) or {t.id for t in reihe} != set(v["slots"]):
            # Ein Fenster im neuen Feld oder inzwischen eins mehr oder weniger: nicht zurück, aber höchstens ein freies
            # Feld (3zj: etwa wenn derweil ein anderes zuging; _schrumpfen wartete so lange)
            if self._schrumpfen(name):
                self._apply(name)
            return
        self.layouts[name] = v["layout"]
        for t in reihe:
            t.slot = v["slots"][t.id]
        if v["vor_allein"] is not None:
            self._vor_allein[name] = v["vor_allein"]
        log.info("Ansicht wie vorher: %s", v["layout"])
        self._apply(name)

    def _comp_fokus(self, win):
        """Tastaturfokus über Sway. Hält eine Leiste als Ebene die Tastatur, gibt sie sie zuerst ab."""
        self._leiste_abgeben()
        self.comp.focus(win)

    def _leiste_abgeben(self):
        """Leiste als Ebene mit der Tastatur (leiste.fokus): Befehl an ihr cog (Patch 0006), sie geht zurück unter
        die Fenster und gibt die Tastatur ab; Sway gibt sie dem Fenster, das sie zuletzt hatte. Fokus-Meldungen,
        die Sway dabei schickt, kommen nicht vom Nutzer (_auto_fokus_bis)."""
        name, self._leiste_tastatur = self._leiste_tastatur, None
        if name is None:
            return
        s = self.shells.get(name)
        if s is not None and s.ebene and s.proc is not None:
            s.proc.leiste_befehl(False)
            if s.sichtbar and self._leiste_aus(name):
                s.sichtbar = False        # ausgeblendete Leiste: mit der Tastatur geht sie wieder weg
                self._bump()
            self._leiste_lage(s)          # immer: sonst nähme die verborgene Leiste weiter Klicks an
        self._auto_fokus_bis = max(self._auto_fokus_bis, time.monotonic() + 0.5)

    # --- Leiste: Raum für Tipps und Ausblenden (cog ab Patch 0009) -----------------------------------------
    def _leiste_aus(self, name):
        """Ist die Leiste dieser Ausgabe ausgeblendet (Einstellung an, und ihr cog kann es)? Dann haben die Kacheln
        die ganze Höhe."""
        s = self.shells.get(name)
        return self.leiste_ausblenden and s is not None and s.ebene and s.plus

    def _leiste_lage(self, s):
        """Ebene und Eingabe der Leiste (leiste.cog_lage) an ihr cog, wenn sie sich geändert haben. Senkrecht (cog ab
        Patch 0021) dazu das Rechteck eines Menüs oder Texts daneben (leiste.cog_raum); solange es eins gibt, liegt die
        Leiste über den Fenstern (wie für einen Tipp), sonst stünde es unter den Kacheln."""
        if not (s.ebene and s.plus) or s.proc is None or s.proc.pid is None:
            return
        verdeckt = self._vorhang_zu()
        soll = LEISTE.cog_lage(self.leiste_ausblenden, s.sichtbar or self._leiste_tastatur == s.output,
                               s.tipp or s.raum is not None, verdeckt)
        if s.rand in LEISTE.SENKRECHT:
            soll += (LEISTE.cog_raum(None if verdeckt else s.raum),)
        if soll != s.lage and s.proc.leiste_senden(b"".join(soll)):
            s.lage = soll

    def leiste_ausblenden_setzen(self, an):
        """Einstellung „Leiste ausblenden“ (einstellungen.py): Kacheln bekommen die ganze Höhe bzw. wieder Platz für
        die Leiste, die Leisten gehen über bzw. unter die Fenster."""
        with self.lock:
            an = bool(an)
            if an == self.leiste_ausblenden:
                return
            self.leiste_ausblenden = an
            # Sichtbar lassen: Die Seite der Leiste verbirgt sie, sobald der Zeiger nicht über ihr ist (sonst ginge sie
            # unter dem Zeiger weg, der eben „Anheften“ geklickt hat)
            for s in self.shells.values():
                s.sichtbar = True
                s.tipp = False
            if self.shutting_down:
                return
            for t in self.tiles.values():
                t.applied = None
            self._apply_all()
            for s in self.shells.values():
                self._place_shell(s)
            self._bump()

    def leiste_rand_setzen(self, rand):
        """Einstellung „Position“ der Leiste (einstellungen.py): "unten", "oben", "links" oder "rechts". Die Kacheln
        rücken sofort; jede Leiste startet neu, denn ihr cog setzt den Rand nur beim Anlegen der Ebene (Patch 0020,
        0021). Ohne cog dafür bleibt sie unten (_leiste_rand)."""
        with self.lock:
            if rand not in dict(LEISTE.RAENDER):
                raise ApiError(400, "bad_params", "rand: unten, oben, links oder rechts")
            if rand == self.leiste_rand:
                return
            vorher = self._leiste_rand()
            self.leiste_rand = rand
            if self.shutting_down or self._leiste_rand() == vorher:
                return
            for t in self.tiles.values():
                t.applied = None
            self._apply_all()
            for s in self.shells.values():
                if s.proc is not None and not s.neustart and not s.proc.stopping:
                    s.neustart = True
                    s.win = s.applied = None
                    s.proc.stop()
            self._bump()

    def leiste_zeigen(self, ausgabe=None, zeigen=True):
        """Ausgeblendete Leiste holen (der Zeiger ruht an ihrem Rand) bzw. wieder verbergen. Die Seite der Leiste
        entscheidet, wann; ohne Ausblenden ändert sich nichts."""
        with self.lock:
            name = self._resolve_output(ausgabe)
            s = self.shells.get(name)
            if s is None or not self._leiste_aus(name):
                return {"ausgabe": name, "sichtbar": True}
            if s.sichtbar != bool(zeigen):
                s.sichtbar = bool(zeigen)
                self._leiste_lage(s)
                self._bump()
            return {"ausgabe": name, "sichtbar": s.sichtbar or self._leiste_tastatur == name}

    def leiste_raum(self, rechteck, ausgabe=None):
        """Neben der senkrechten Leiste steht ein Menü oder ein Text (rechteck: x, y, Breite, Höhe in Pixeln ihrer
        Seite) oder nichts mehr (None). Ihr cog (Patch 0021) nimmt dort dann Klicks an, und die Leiste liegt dafür
        über den Fenstern. Unten und oben ändert sich nichts: Dort steht alles in der Leiste."""
        try:
            r = LEISTE.pruefe_raum(*rechteck) if rechteck is not None else None
        except ValueError as e:
            raise ApiError(400, "bad_params", str(e))
        with self.lock:
            name = self._resolve_output(ausgabe)
            s = self.shells.get(name)
            if s is not None and s.ebene and s.plus and s.rand in LEISTE.SENKRECHT and s.raum != r:
                s.raum = r
                self._leiste_lage(s)
            return {"ausgabe": name, "raum": list(s.raum) if s is not None and s.raum is not None else None}

    def leiste_tipp(self, an, ausgabe=None):
        """Ein Tipp steht über der Leiste (an) oder ist weg: Die angeheftete Leiste kommt dafür über die Fenster."""
        with self.lock:
            name = self._resolve_output(ausgabe)
            s = self.shells.get(name)
            if s is not None and s.ebene and s.plus and s.tipp != bool(an):
                s.tipp = bool(an)
                self._leiste_lage(s)
            return {"ausgabe": name, "tipp": bool(s and s.tipp)}

    def _fenster_fokus(self, win):
        """Tastaturfokus setzen – außer die Suche ist offen: dann behält sie ihn (und liegt oben).
        Die Kachel bekommt den Fokus beim Schließen der Suche (focused_tile). Vorhang: immer seine Seite.
        Ein sichtbarer Hinweis „Was ist neu?“ geht dabei weg: Sway hebt das fokussierte Fenster über ihn."""
        if self.hinweis_view is not None and self.hinweis_view.win is not None:
            self._hinweis_weg()
        if self._vorhang_zu():
            v = self._vorhang()
            if v is not None and v.win is not None:
                self._comp_fokus(v.win)
            return
        # Kachel mit offenem Dateidialog (3i S3): Die Tastatur gehört dem Dialog (im Reiter-Fallback ist ihr Fenster
        # ohnehin versteckt). Ein Klick in ihren Teil gibt sie ihr direkt (Sway).
        t = next((x for x in self.tiles.values() if x.win == win), None) if self.dialoge else None
        d = self._dialog_der_kachel(t.id) if t is not None else None
        if d is not None and d.applied is not None:
            win = d.win
        self._comp_fokus(self.suche.win if self._suche_offen() else win)

    def _focus(self, t):
        self.focused_tile = t.id         # vor _apply: dessen Regel zeigt den Desktop dieser Kachel
        entdrosseln(t.proc, "Fokus")     # Stromsparen S4: die Kachel mit Fokus hat nie eine CPU-Grenze
        self._apply(t.output)
        if t.win is not None:
            self._fenster_fokus(t.win)
            self.focus_pending = None
        else:
            self.focus_pending = t.id
            self._pending_bis = time.monotonic() + FOKUS_WARTET_S

    def _fokus_wartet(self, t):
        """Wartet die gewählte Kachel noch auf ihr Fenster oder der Wechsel zu ihrem Desktop noch auf ihre Seite
        (_desktop_wartet, höchstens DESKTOP_WARTET_S), kommt eine Fokus-Meldung einer anderen Kachel von Sway selbst:
        Es fokussiert das nächste Fenster, wenn die Kern-Anordnung eines in den Scratchpad legt, und das vorige, wenn
        die Leiste als Ebene die Tastatur abgibt (Befund 8.12.: nach einem Klick in die Leiste kam eine neue Kachel
        auf einem anderen Desktop nicht nach vorn). Sie ändert die Wahl nicht: sonst zeigt das nächste _apply den
        Desktop dieser Kachel statt der neuen."""
        p = self.tiles.get(self.focus_pending)
        if (p is not None and p is not t and p.win is None and p.id == self.focused_tile
                and time.monotonic() < self._pending_bis):
            return True
        ft = self.tiles.get(self.focused_tile)
        return (ft is not None and ft is not t and ft.win is not None and self._desktop_wartet(ft)
                and self._verdeckt(ft))

    def _desktop_wartet(self, t):
        """Wartet der Wechsel zum Desktop der Kachel t noch auf ihr Fenster? Ja, solange es fehlt oder ihre Seite noch
        nicht "bereit" gemeldet hat (UNSICHTBAR), ihr Prozess läuft und desktop_bis (Start + DESKTOP_WARTET_S) nicht
        vorbei ist."""
        return ((t.win is None or not t.bereit) and t.proc is not None and not t.proc.stopping
                and time.monotonic() < t.desktop_bis)

    def _bereit(self, t):
        """Darf das Fenster der Kachel t sichtbar sein? Ja, wenn ihre Seite "bereit" gemeldet hat (Web- und
        App-Kacheln immer) oder desktop_bis vorbei ist (UNSICHTBAR)."""
        return t.bereit or time.monotonic() >= t.desktop_bis

    def _sichtbar_bereit(self, t):
        return t.win is not None and self._bereit(t)

    def kachel_bereit(self, art):
        """POST /api/bereit von der Seite einer System-Kachel (Rolle = art): Sie hat mit Inhalt gezeichnet. Gilt für
        die am längsten wartende Kachel dieser Art (ein Token je Art; eine falsche Zuordnung zeigt nur früher). Ihr
        Fenster wird sichtbar und, wenn sie die aktive ist, ihr Desktop der sichtbare. Rückgabe: ob eine wartete."""
        with self.lock:
            wartend = [t for t in self.tiles.values() if t.art == art and not t.bereit and t.proc is not None]
            if not wartend:
                return False
            t = min(wartend, key=lambda x: x.desktop_bis)
            t.bereit = True
            self._apply(t.output)
            self._bump()
            return True

    def _desktop_spaeter(self, t):
        """Den aufgeschobenen Wechsel spätestens zu t.desktop_bis nachholen (ein Timer für alle Ausgaben)."""
        if self._desktop_timer is not None or self.shutting_down:
            return
        timer = threading.Timer(max(0.0, t.desktop_bis - time.monotonic()) + 0.05, self._desktop_ablauf)
        timer.daemon = True
        timer.start()
        self._desktop_timer = timer

    def _desktop_ablauf(self):
        """Timer zu desktop_bis: Fehlt das Fenster der aktiven Kachel noch, wird ihr Desktop jetzt ohne es sichtbar (die
        Ebene zeichnet in ihrem Feld einen feinen Rand, bis es erscheint). Hat eine System-Kachel bis dahin nicht
        "bereit" gemeldet, wird ihr Fenster jetzt trotzdem sichtbar. Wartet noch eine, stellt _apply einen neuen
        Timer."""
        with self.lock:
            self._desktop_timer = None
            if self.shutting_down:
                return
            for t in self.tiles.values():
                if t.win is not None and t.applied is not None and t.applied[1] == UNSICHTBAR and self._bereit(t):
                    log.info("Kachel %s (%s) hat nicht „bereit“ gemeldet – ihr Fenster wird trotzdem sichtbar",
                             t.id, t.art)
            t = self.tiles.get(self.focused_tile)
            if t is not None and t.win is None and not self._desktop_wartet(t):
                log.info("Fenster der Kachel %s fehlt noch – ihr Desktop wird trotzdem sichtbar", t.id)
            self._apply_all()
            self._bump()

    def _new_id(self):
        self._seq += 1
        return "t%d" % self._seq

    # ------------------------------------------------------------------
    # Prozesse
    # ------------------------------------------------------------------
    def _system_url(self, art):
        return {"vorlage": self.vorlage_url, "dateien": self.dateien_url,
                "einstellungen": self.einstellungen_url}.get(art) or self.system_urls.get(art)

    def _start_tile(self, t, app=None):
        t.desktop_bis = time.monotonic() + DESKTOP_WARTET_S
        t.bereit = not (t.art == ANSICHT or t.art in SYSTEM_ARTEN)   # Seiten des Daemons melden "bereit"
        if t.art == "app":
            # Installierte App: Web-Kachel (Schlüssel "tile-" -> Web-cgroup, Netzsperre), dazu --dir-handler für
            # den Ordner der aktuellen Version und ein eigener, dauerhafter Datenordner (meine_apps).
            info = app or self.apps.start(t.app)
            t.eingang = False
            if info.get("oeffnet") and self.eingang is not None:
                # Standard-Öffner (PLAN 3l, Vorschlag 4): Eingang für Dateien, die man mit ihr öffnet. Er bleibt bei
                # einem Neustart der Kachel (Update) und geht erst mit ihr (_remove_tile).
                try:
                    info = dict(info, eingang=self.eingang.ordner(t.app))
                    t.eingang = True
                except OSError as e:
                    log.error("App-Kachel %s (%s): kein Eingang für Dateien: %s", t.id, t.app, e)
            t.url = info["url"]
            t.nr += 1                                # neuer Prozess = neues Profil (das alte löscht sein _reap)
            key = "tile-" + t.id if t.nr == 1 else "tile-%s-%d" % (t.id, t.nr)
            t.proc = self.make_process(key, info["url"], None, self._on_process_exit, self._on_url, app=info)
            self._proc_starten(t)
            log.info("App-Kachel %s (%s) gestartet (PID %s)", t.id, t.app, t.proc.pid)
            return
        if t.art == PROGRAMM:
            # Programm (3i S4): flatpak run in einer eigenen cgroup unter "web" (Schlüssel "tile-": Netzsperre wie eine
            # Web-Kachel); sein Fenster erkennt on_window_new an dieser cgroup.
            t.nr += 1
            key = "tile-" + t.id if t.nr == 1 else "tile-%s-%d" % (t.id, t.nr)
            t.proc = self.make_programm(key, t.programm_start, self._on_process_exit)
            self._proc_starten(t)
            log.info("Programm-Kachel %s (%s) gestartet (PID %s)", t.id, t.programm, t.proc.pid)
            return
        if t.art == ANSICHT:
            # Ansicht (7.12.): Seite vom Daemon (Rolle "ansicht"), die Kennung der Datei im Fragment; nicht in der
            # Web-cgroup. Der Inhaltsfilter lässt nur den Daemon zu: Ein Link in einer PDF führt nie hinaus, sein
            # Ziel öffnet _on_ansicht_url in einer Web-Kachel daneben (die Ansicht startet dafür neu).
            t.nr += 1                                # neuer Prozess = neues Profil (das alte löscht sein _reap)
            key = "sys-ansicht-%s" % t.id if t.nr == 1 else "sys-ansicht-%s-%d" % (t.id, t.nr)
            t.proc = self.make_process(key, self._system_url(ANSICHT)(t.ansicht["id"]), self.bg,
                                       self._on_process_exit, self._on_ansicht_url,
                                       inhaltsfilter=ansicht_filter(self.api_port))
            self._proc_starten(t)
            log.info("Ansicht %s gestartet (PID %s)", t.id, t.proc.pid)
            return
        if t.art in SYSTEM_ARTEN:
            # System-Kachel: eigene Seite vom Daemon, eigenes Token; Schlüssel ohne "tile-" -> nicht in der Web-cgroup
            t.proc = self.make_process("sys-%s-%s" % (t.art, t.id), self._system_url(t.art)(), self.bg,
                                       self._on_process_exit)
            self._proc_starten(t)
            log.info("System-Kachel %s (%s) gestartet (PID %s)", t.id, t.art, t.proc.pid)
            return
        t.nr += 1                                    # neu gestartet (H6): neues Profil, das alte löscht sein _reap
        key = "tile-" + t.id if t.nr == 1 else "tile-%s-%d" % (t.id, t.nr)
        t.proc = self.make_process(key, t.url, None, self._on_process_exit, self._on_url)
        self._proc_starten(t)
        log.info("Kachel %s gestartet (PID %s): %s", t.id, t.proc.pid, t.url)

    def _startgroesse(self, t):
        """(Breite, Höhe) des Inhalts der Kachel in ihrem Feld (logische Pixel), wie _apply sie zeigen wird; None,
        wenn die Kachel noch kein Feld hat."""
        try:
            r = self._plan(t.output)[0][t.id].rect
        except (ApiError, KeyError):
            return None
        return self.comp.inhalt(r, frame=self.rahmen)

    def _proc_starten(self, t):
        """Startet den Prozess der Kachel in der Größe ihres Feldes (Startgröße, PLAN 3l; wirkt mit unserem cog). Eine
        Webview meldet dazu ihren Verlauf, wenn unser cog das kann (verlauf_cog, Patch 0016, _on_nav); Programme nie.
        Web-Kacheln bekommen den Ordner für Downloads (Patch 0017, _on_download). Apps nur mit cog ab Patch 0019 und
        nur für Downloads der Seite aus blob: und data: (downloads_app): Ein Download übers Netz ginge an ihrem
        Inhaltsfilter vorbei (jede Adresse, die die App als Link zeigt). Ansichten und System-Kacheln nie.
        Die rechte Maustaste bekommt nur die Dateien-Kachel selbst (eigenes Rechtsklickmenü); sonst behält sie cog."""
        t.proc.startgroesse = self._startgroesse(t)
        if self.verlauf_cog and hasattr(t.proc, "on_nav"):
            t.proc.on_nav = self._on_nav
        if hasattr(t.proc, "downloads"):
            web = t.art == "web" and bool(self.downloads_ordner)
            app = (t.art == "app" and bool(self.downloads_ordner) and self.klick_downloads_cog
                   and hasattr(t.proc, "downloads_app"))
            t.proc.downloads = self.downloads_ordner if web or app else None
            t.proc.on_download = self._on_download if web or app else None
            if hasattr(t.proc, "downloads_app"):
                t.proc.downloads_app = app
        if hasattr(t.proc, "rechtsklick_seite"):
            t.proc.rechtsklick_seite = t.art == "dateien"
        if hasattr(t.proc, "kopf"):
            kopf = self.kopf_cog and getattr(t.proc, "on_nav", None) is not None
            t.proc.kopf = self._kopf_name(t) if kopf else None
            t.proc.on_kopf = self._on_kopf if kopf else None
            if hasattr(t.proc, "on_adresse"):
                # Adressen ohne Ladevorgang (Patch 0024) kommen über die Pipe der Kopfleiste: nur von Web- und
                # App-Kacheln, geprüft wie jede Navigation (_on_url). Eine Ansicht meldet ihre Ziele an
                # _on_ansicht_url und öffnet sie daneben; ihr #-Teil (Seite der PDF) ist keins.
                web = kopf and t.art in ("web", "app")
                t.proc.on_adresse = self._on_url if web else None
        if hasattr(t.proc, "on_dateiwahl"):
            # Dateiauswahl (K4): Web- und App-Kacheln. Ansichten und System-Kacheln nie (Seiten des Daemons).
            wahl = self.dateiwahl_cog and self.hochladen is not None and t.art in ("web", "app")
            t.proc.hochladen = self.hochladen if wahl else None
            t.proc.on_dateiwahl = self._on_dateiwahl if wahl else None
        if hasattr(t.proc, "on_ziehen"):
            # Ziehen und Ablegen (Patch 0025): Web- und App-Kacheln. Ansichten und System-Kacheln nie (Seiten des Daemons:
            # Dateien zieht selbst, Notizen nimmt Text über den Kern).
            zz = self.ziehen_cog and t.art in ("web", "app")
            t.proc.on_ziehen = self._on_ziehen if zz else None
            t.proc.ziehen_basis = (lambda t=t: t.current_url) if zz else None
        t.proc.start()

    def _kopf_name(self, t):
        """Mitte der Kopfleiste (Patch 0018): True bei Web-Kacheln (cog zeigt die Domain der Seite), sonst ein Name in
        der Sprache der Oberfläche: App, Datei der Ansicht, System-Kachel."""
        if t.art == "web":
            return True
        if t.art == "app":
            name = (self.apps.titel(t.app) if self.apps is not None else None) or t.app
        elif t.art == ANSICHT:
            name = (t.ansicht or {}).get("name")
        else:
            titel = SYSTEM_TITEL_EN if getattr(t.proc, "sprache", None) == "en" else SYSTEM_TITEL
            name = titel.get(t.art)
        return kopf_name(name) or "System"

    def _start_shell(self, name):
        s = self.shells.get(name) or Shell(name)
        self.shells[name] = s
        s.win = None
        s.applied = None
        if self._leiste_tastatur == name:
            self._leiste_tastatur = None
        s.ebene = self.leiste_ebene
        # Patch 0009: durchsichtig (über der Leiste ist der Raum für Tipps; darunter liegt der Hintergrund von Sway)
        s.plus = s.ebene and self.leiste_plus
        s.rand = self._leiste_rand()     # gilt für dieses cog bis zum nächsten Start (leiste_rand_setzen)
        s.raum = None
        s.lage = None
        s.tipp = False                   # die neue Seite zeigt noch keinen Tipp
        s.proc = self.make_process("shell-" + name, self.shell_url(name), "#00000000" if s.plus else self.bg,
                                   self._on_process_exit)
        # Gleich in der Größe der Leiste (Startgröße, Patch 0003); als Ebene (Patch 0006) auf dieser Ausgabe.
        # Senkrecht (Patch 0021): so breit wie Leiste und Raum daneben, so hoch wie die Ausgabe.
        senkrecht = s.rand in LEISTE.SENKRECHT
        try:
            o = self._get_output(name)
        except ApiError:
            o = None
        if senkrecht and o is not None:
            s.proc.startgroesse = (self._seiten_breite(o), max(1, o.h))
        else:
            s.proc.startgroesse = (max(1, o.w if o is not None else 0), BAR_HEIGHT + (TIPP_RAUM if s.plus else 0))
        if s.ebene:
            s.proc.leiste = name
        if s.plus:
            s.proc.leiste_eingabe = "%d,%d" % (self._leiste_dicke_an(s.rand), LEISTE_STREIFEN)
        if s.ebene and s.rand != "unten":
            # Patch 0020: Ebene am oberen Rand, Raum für Tipps darunter; 0021: links oder rechts, Raum daneben
            s.proc.leiste_rand = s.rand
        s.proc.rechtsklick_seite = True  # eigene Rechtsklickmenüs (Desktops, Leiste); sonst behält cog die Taste
        s.proc.start()
        self._leiste_lage(s)          # wartet in der Pipe, bis cog die Ebene angelegt hat
        log.info("Shell für %s gestartet (PID %s%s%s)", name, s.proc.pid, ", als Ebene" if s.ebene else "",
                 ", " + s.rand if s.rand != "unten" else "")

    def _start_suche(self):
        v = self.suche or SystemView("suche")
        self.suche = v
        v.win = None
        v.offen = False
        self._suche_lage = self._suche_ziel = None
        self._suche_frei = False
        # Transparenter Hintergrund: die Seite zeichnet abgedunkelte Fläche und runde Karte selbst.
        v.proc = self.make_process("suche", self.suche_url(), "#00000000", self._on_process_exit)
        v.proc.start()
        log.info("Suche gestartet (PID %s)", v.proc.pid)

    def _suche_rect(self):
        """Über der aktiven Kachel; ohne Kachel über der Fläche der aktiven Ausgabe."""
        t = self.tiles.get(self.focused_tile)
        if t is not None and t.win is not None and t.applied and t.applied[1] is True:
            r = Rect(*t.applied[0])
            if r.w >= SUCHE_MIN[0] and r.h >= SUCHE_MIN[1]:
                return r
            # Winzige Kachel (unter SUCHE_MIN): Suche und Apps-Raster über der ganzen Fläche ihrer Ausgabe
            try:
                return self._area(self._get_output(t.output))
            except ApiError:
                return r
        name = self._focused_output_name()
        return self._area(self._get_output(name)) if name else None

    def _close_suche(self, refocus=True):
        v = self.suche
        if v is None or not v.offen:
            return False
        v.offen = False
        self._suche_lage = self._suche_ziel = None
        self._suche_frei = False
        self.suche_seq += 1  # auch Schließen weckt die Such-Seite (sie leert sich dann)
        if v.win is not None:
            self.comp.hide(v.win)
        self._vorlaeufig_ende()          # „+“ ohne Wahl: die Ansicht wird wieder wie vorher
        if refocus and self.focused_tile in self.tiles and self.tiles[self.focused_tile].win is not None:
            self._fenster_fokus(self.tiles[self.focused_tile].win)
        self._bump()
        return True

    # --- Sperrbildschirm (Aufrufer hält das Lock) ------------------------------
    def _start_sperre(self):
        v = self.sperre_view or SystemView("sperre")
        self.sperre_view = v
        v.win = None
        v.applied = None
        # Schwarzer Hintergrund schon vor dem ersten Bild der Seite; Schlüssel ohne "tile-": nicht in der Web-cgroup
        v.proc = self.make_process("sperre", self.sperre_url(), "#000000", self._on_process_exit)
        v.proc.start()
        log.info("Sperr-Seite gestartet (PID %s)", v.proc.pid)

    def _sperre_neu(self):
        with self.lock:
            if not self.shutting_down and self.gesperrt and not self._sperre_laeuft():
                self._start_sperre()

    def _sperre_laeuft(self):
        v = self.sperre_view
        return v is not None and v.proc is not None and not v.proc.stopping

    def _sperre_beenden(self):
        """Nach dem Entsperren (PLAN.md 3ze): Die Sperr-Seite endet, beim nächsten Sperren startet sie neu. Solange
        nicht gesperrt ist, spart das eine ganze Webview (rund 170 MiB, in 4K mit 200 % rund 250 MiB)."""
        v = self.sperre_view
        if v is None or v.proc is None:
            return
        p, v.proc = v.proc, None
        v.win = v.applied = None
        v.neustart = False
        p.stop()

    def _start_einrichtung(self):
        v = self.einrichtung_view or SystemView("einrichtung")
        self.einrichtung_view = v
        v.win = None
        v.applied = None
        # Schlüssel ohne "tile-": nicht in der Web-cgroup (die Seite spricht mit dem Daemon)
        v.proc = self.make_process("einrichtung", self.einrichtung_url(), "#000000", self._on_process_exit)
        v.proc.start()
        log.info("Einrichtungs-Seite gestartet (PID %s)", v.proc.pid)

    # --- Hinweis „Was ist neu?“ (Updater U6b) -------------------------------------------------------------------
    def _hinweis_platz(self):
        """(Ausgabe, Rect): mittig in der Fläche der Kacheln der aktiven Ausgabe, unten über der Leiste oder oben unter
        ihr; liegt sie links oder rechts, unten (PLAN.md 3zd). None ohne Ausgabe."""
        name = self._focused_output_name()
        try:
            o = self._get_output(name) if name else None
        except ApiError:
            o = None
        if o is None:
            return None
        a = self._area(o)
        w, h = min(HINWEIS_GROESSE[0], a.w), HINWEIS_GROESSE[1]
        if self._leiste_oben():
            return name, Rect(a.x + (a.w - w) // 2, a.y + HINWEIS_ABSTAND, w, h)
        return name, Rect(a.x + (a.w - w) // 2, a.y + a.h - HINWEIS_ABSTAND - h, w, h)

    def _hinweis_timer_neu(self, sekunden):
        if self._hinweis_timer is not None:
            self._hinweis_timer.cancel()
        t = threading.Timer(sekunden, self._hinweis_ablauf, args=(self.hinweis_view,))
        t.daemon = True
        t.start()
        self._hinweis_timer = t

    def _hinweis_ablauf(self, v):
        with self.lock:
            if v is not None and self.hinweis_view is v:
                log.info("Hinweis „Was ist neu?“ %s", "ausgeblendet" if v.win is not None else
                         "– Fenster erschien nicht, beendet")
                self._hinweis_weg()

    def _hinweis_weg(self):
        """Hinweis schließen (Prozess beenden, Aussparung der Ebene weg). -> True, wenn einer da war."""
        v = self.hinweis_view
        if v is None:
            return False
        self.hinweis_view = None
        self._hinweis_ort = None
        self._hinweis_gezeigt = None
        if self._hinweis_timer is not None:
            self._hinweis_timer.cancel()
            self._hinweis_timer = None
        if v.proc is not None:
            v.proc.stop()
        self._bump()
        return True

    def hinweis_lage(self):
        """Für hinweis.darf_zeigen: Ist gerade ein ruhiger Moment? (Ton, Mikrofon, Kamera prüft hinweis.py.)"""
        with self.lock:
            erst = self._erste_shell_mono
            return {"bereit": self.hinweis_url is not None and not self.shutting_down and bool(self.outputs),
                    "offen": self.hinweis_view is not None,
                    "gesperrt": self.gesperrt,
                    "einrichtung": self.einrichtung or self._einrichtung_bald,
                    "dunkel": self.bildschirm_dunkel,
                    "gedimmt": self.gedimmt,
                    "seit_leiste": None if erst is None else time.monotonic() - erst,
                    "kacheln_bereit": all(t.win is not None for t in self.tiles.values()),
                    "suche": bool(self.suche and self.suche.offen),
                    "anpassen": self.anpassen is not None}

    def hinweis_zeigen(self, version, bei_gezeigt=None):
        """Startet den Hinweis für version, ohne Fokus. bei_gezeigt() kommt, sobald sein Fenster erscheint (in
        einem eigenen Thread). -> True, wenn gestartet."""
        with self.lock:
            if self.hinweis_url is None or self.hinweis_view is not None or self.shutting_down or \
                    self._vorhang_zu() or not self.outputs:
                return False
            v = SystemView("hinweis")
            # Durchsichtiger Hintergrund: die Seite zeichnet nur ihre Karte. Schlüssel ohne "tile-": nicht in der
            # Web-cgroup (die Seite spricht mit dem Daemon), wird nie eingefroren.
            v.proc = self.make_process("hinweis", self.hinweis_url(version), "#00000000", self._on_process_exit)
            v.proc.start()
            try:
                self.comp.kein_fokus(v.proc.pid)     # vor dem ersten Fenster: Tippen in der Kachel geht weiter
            except Exception as e:
                log.warning("Hinweis „Was ist neu?“ nicht gezeigt: ohne Fokus-Sperre (%s)", e)
                v.proc.stop()
                return False
            self.hinweis_view = v
            self._hinweis_gezeigt = bei_gezeigt
            self._hinweis_timer_neu(HINWEIS_START_S)
            log.info("Hinweis „Was ist neu?“ für %s gestartet (PID %s)", version, v.proc.pid)
            return True

    def hinweis_schliessen(self):
        """Klick auf den Hinweis (inbox.oeffnen): er geht weg. -> True, wenn einer da war."""
        with self.lock:
            return self._hinweis_weg()

    def _vorhang(self):
        """Die Seite, die gerade alles verdeckt: gesperrt die Sperr-Seite, sonst während der Einrichtung
        deren Seite, sonst None."""
        if self.gesperrt:
            return self.sperre_view
        if self.einrichtung:
            return self.einrichtung_view
        return None

    def _vorhang_zu(self):
        """Ist der Desktop verdeckt (gesperrt oder Einrichtung)? Dann liegen Kacheln, Leisten und Suche im
        Scratchpad."""
        return self.gesperrt or self.einrichtung

    def _vorhang_zeigen(self):
        """Vorhang: seine Seite über die ganze aktive Ausgabe (auch über die Leiste), Tastaturfokus darauf."""
        v = self._vorhang()
        if v is None or v.win is None:
            return
        name = self._focused_output_name()
        if name is None:
            return
        try:
            o = self._get_output(name)
        except ApiError:
            return
        want = (o.x, o.y, o.w, o.h)
        if v.applied != want:
            self.comp.show(v.win, Rect(*want))
            v.applied = want
            self._umgelegt()
        self._comp_fokus(v.win)

    def _view_verstecken(self, v):
        if v is not None and v.win is not None:
            self.comp.hide(v.win)
        if v is not None:
            v.applied = None

    def _on_url(self, proc, url):
        """Navigation in einer Kachel. Nur gültige http(s)-URLs übernehmen – in einer App-Kachel nur Adressen
        oneapp://<kennung>/… genau dieser App (urlcheck.check_app_url). Andere Ziele sperrt dort der Inhaltsfilter;
        Debians cog zeigt dann eine Fehlerseite unter der gesperrten Adresse, die der Daemon nicht übernimmt (unser cog
        ab Patch 0015 lässt die Seite der App stehen und meldet hier nichts)."""
        with self.lock:
            t = next((t for t in self.tiles.values() if t.proc is proc), None)
            if t is None:
                return
            try:
                if t.art == "app":
                    url = check_app_url(url, t.app)
                else:
                    url = check_url(url, blocked_ports=(self.api_port,))
            except UrlError:
                return
            if t.current_url != url:
                t.current_url = url
                self._bump()

    # --- Verlauf wie in einem Browser-Tab (PLAN.md 3n, verlauf.py) -----------------------------------------------
    # Was eine Kachel ersetzt, merkt sich ihren Schritt (open_tile). Zurück und Vor gehen erst in der Seite (cog ab
    # Patch 0016 entscheidet und meldet sich am Anfang bzw. Ende, _on_nav), dann im Feld (_feld_navigieren).
    # Ohne unseren cog (Debians cog, Tests) geht ein Zurück von außen gleich ins Feld; Alt+Pfeil bleibt dann bei cog.
    VERLAUF_LOESCHT = (400, 403, 404, 410, 415)   # Schritt lässt sich nicht mehr öffnen: weglassen, nächster

    def _steuerbar(self, t):
        """Läuft die Kachel in unserem cog ab Patch 0016 (er hat seinen Verlauf gemeldet und hört auf Befehle)?"""
        return bool(getattr(t.proc, "steuerbar", False)) and not getattr(t.proc, "stopping", False)

    def _kann(self, t, richtung):
        """Zeigt die Leiste Zurück bzw. Vor für diese Kachel? Ja, wenn die Seite es kann oder das Feld einen Schritt
        in diese Richtung hat (verlauf.moeglich)."""
        feld = t.zurueck if richtung == V.ZURUECK else t.vor
        seite = self._steuerbar(t) and bool(getattr(t.proc, "kann_" + richtung, False))
        return V.moeglich(seite, bool(feld))

    def _schritt(self, t):
        """Was es braucht, um diese Kachel wieder zu öffnen (ein Schritt im Verlauf): Art und Adresse, App, Datei
        einer Ansicht, beim Store sein letzter Suchtext. Programme nie (sie ersetzen nie und werden nie ersetzt)."""
        if t.art == PROGRAMM:
            return None
        s = {"art": t.art}
        if t.art == "web":
            s["url"] = t.current_url or t.url
        elif t.art == "app":
            s["app"] = t.app
        elif t.art == ANSICHT:
            s["ansicht"] = {k: t.ansicht.get(k) for k in ("ordner", "name", "typ")}
        elif t.art == "store" and self.store_suche is not None:
            text = self.store_suche()
            if text:
                s["text"] = text
        return s

    def _schon_offen(self, s, ausser):
        """Gibt es das Ziel eines Schritts nur einmal (App, System-Kachel, Datei einer Ansicht) und ist es woanders
        schon offen? -> jene Kachel (sie kommt dann nach vorn, wie bei app.oeffnen) oder None."""
        art = s.get("art")
        datei = s.get("ansicht") or {}
        for u in self.tiles.values():
            if u is ausser or u.art != art:
                continue
            if art in SYSTEM_ARTEN:
                return u
            if art == "app" and u.app == s.get("app"):
                return u
            if art == ANSICHT and (u.ansicht["ordner"], u.ansicht["name"]) == (datei.get("ordner"), datei.get("name")):
                return u
        return None

    def _schritt_oeffnen(self, s, t, verlauf):
        """Öffnet Schritt s an der Stelle der Kachel t (sie geht) mit dem Verlauf (zurück, vor) für die neue. Geprüft
        wird wie beim ersten Öffnen (open_tile: Adresse, App installiert, System-Kachel verfügbar). Eine Ansicht
        bekommt eine neue Kennung; den Inhalt prüft der Daemon wie immer erst beim Lesen (die Datei kann weg sein).
        -> Ergebnis von open_tile."""
        art = s.get("art")
        if art == "web":
            return self.open_tile(s.get("url"), ersetze=t, verlauf=verlauf)
        if art == "app":
            return self.open_tile(None, art="app", app=s.get("app"), ersetze=t, verlauf=verlauf)
        if art == ANSICHT:
            datei = s.get("ansicht") or {}
            info = {"id": secrets.token_urlsafe(16), "ordner": datei.get("ordner"), "name": datei.get("name"),
                    "typ": datei.get("typ")}
            return self.open_tile(None, art=ANSICHT, ansicht=info, ersetze=t, verlauf=verlauf)
        if art in SYSTEM_ARTEN:
            if art == "store" and s.get("text") and self.store_anfrage is not None:
                self.store_anfrage(s["text"])          # die neue Store-Kachel sucht gleich danach
                log.info("Verlauf: Store kommt wieder, mit seiner Suche")
            return self.open_tile(None, art=art, ersetze=t, verlauf=verlauf)
        raise bad_request("bad_art", "unbekannte Kachel-Art")

    def _feld_navigieren(self, t, richtung):
        """Den vorigen (Zurück) bzw. nächsten Schritt (Vor) des Feldes an der Stelle von t öffnen; t geht. Lässt sich ein
        Schritt nicht mehr öffnen (Adresse gesperrt, App entfernt …), fällt er weg, und der nächste kommt dran. Ist
        das Ziel schon woanders offen (App, System-Kachel, Datei), kommt jene Kachel nach vorn, und der Verlauf bleibt.
        -> Ergebnis von open_tile, {"id", "schon_offen": True} oder None (kein Schritt in diese Richtung)."""
        with self.lock:
            if t.art == PROGRAMM or t.id not in self.tiles:
                return None                         # Programme haben keinen Verlauf; t eben geschlossen
            while True:
                ziel = V.im_feld(richtung, t.zurueck, t.vor, self._schritt(t))
                if ziel is None:
                    return None
                s, verlauf = ziel
                offen = self._schon_offen(s, t)
                if offen is not None:
                    self._focus(offen)
                    self._bump()
                    return {"id": offen.id, "schon_offen": True}
                try:
                    res = self._schritt_oeffnen(s, t, verlauf)
                except ApiError as e:
                    if e.status not in self.VERLAUF_LOESCHT:
                        raise
                    log.info("Verlauf von Kachel %s: Schritt (%s) lässt sich nicht mehr öffnen, fällt weg: %s",
                             t.id, s.get("art"), e.message)
                    t.zurueck, t.vor = V.ohne(richtung, t.zurueck, t.vor)
                    self._bump()
                    continue
                log.info("Verlauf: Kachel %s ersetzt %s (%s, %s)", res["id"], t.id, richtung, s.get("art"))
                return res

    def _on_nav(self, proc, ereignis):
        """Meldung von cog ab Patch 0016 (Thread des Lesers): "verlauf" (die Seite kann jetzt anders zurück oder vor;
        steht an proc), "anfang" bzw. "ende" (Zurück bzw. Vor ging in der Seite nicht weiter: jetzt das Feld)."""
        with self.lock:
            t = next((t for t in self.tiles.values() if t.proc is proc), None)
            if t is None or getattr(proc, "stopping", False):
                return
            if ereignis == "verlauf":
                self._bump()                       # Leiste: Knöpfe Zurück und Vor
                return
            richtung = V.ZURUECK if ereignis == "anfang" else V.VOR if ereignis == "ende" else None
            if richtung is None:
                return
            try:
                self._feld_navigieren(t, richtung)
            except ApiError as e:
                log.info("Verlauf von Kachel %s: %s nicht möglich: %s", t.id, richtung, e.message)

    def _on_download(self, proc, byte):
        """Meldung von cog ab Patch 0017 (Thread des Lesers): Eine Web-Kachel hat eine Datei in den Eingang geladen.
        Ohne Erfolgsmeldung (sie steht im Eingang); die Dateien-Kachel und die Suche laden neu. Den Namen schreibt der
        Kern nicht ins Journal."""
        log.info("Download in den Eingang: %s, %d Byte", proc.key, byte)
        geaendert = self.downloads_geaendert
        if geaendert is not None:
            try:
                geaendert()
            except Exception:  # die Meldung darf den Leser nie beenden
                log.exception("Dateien nach einem Download")

    def _on_kopf(self, proc, ereignis):
        """Meldung der Kopfleiste (cog ab Patch 0018, Thread des Lesers; Ereignisse aus tiles.parse_kopf_line):
        Schließen, Doppelklick (die Kachel allein zeigen wie Super+F) und Ziehen (Beginn, Lage, Ende, Abbruch; Lage in
        logischen Pixeln im Fenster der Kachel). Ziel ist das Feld unter dem Zeiger, auch auf einem anderen Bildschirm;
        abgelegt wird wie nach Alt+Ziehen (_ablegen), bis dahin zeigt die Ebene Quelle und Ziel ("ziehen")."""
        with self.lock:
            t = next((t for t in self.tiles.values() if t.proc is proc), None)
            if t is None or getattr(proc, "stopping", False) or self.shutting_down or self._vorhang_zu():
                z = self._kopf_ziehen
                if z is not None and (t is None or z["id"] == t.id):
                    self._kopf_ziehen = None
                    self._ebene_senden()
                return
            if ereignis[0] == "schliessen":
                log.info("Kopfleiste: Kachel %s schließen", t.id)
                self._kachel_schliessen(t)
                self._bump()
            elif ereignis[0] == "voll":
                self._focus(t)
                self._bump()
                try:
                    res = self.allein()
                    log.info("Kopfleiste: Kachel %s %s", t.id,
                             "allein" if res.get("allein") else "wieder in der Aufteilung")
                except ApiError as e:
                    log.info("Kopfleiste: Kachel %s nicht allein: %s", t.id, e.message)
            elif ereignis[0] == "zug":
                self._kopf_zug(t, ereignis[1], ereignis[2:])

    def _kopf_zug(self, t, was, punkt):
        """Ziehen an der Kopfleiste von t (Aufrufer hält das Lock): start, lage, ende, abbruch."""
        jetzt = time.monotonic()
        z = self._kopf_ziehen
        if z is not None and (z["id"] != t.id or z["bis"] < jetzt):
            z = self._kopf_ziehen = None          # Ziehen einer anderen Kachel oder ohne Meldung vergessen
        if was == "start":
            eigen = (t.output, self._eff(t)) if t.applied and t.applied[1] is True else None
            self._kopf_ziehen = {"id": t.id, "ziel": eigen, "bis": jetzt + KOPF_ZUG_S}
            self._ebene_senden()
            return
        if z is None:
            return
        if was == "abbruch":
            self._kopf_ziehen = None
            self._ebene_senden()
            log.info("Kopfleiste: Ziehen von Kachel %s abgebrochen", t.id)
            return
        ziel = self._kopf_ziel(t, punkt[0], punkt[1])
        if was == "lage":
            z["bis"] = jetzt + KOPF_ZUG_S
            if ziel != z["ziel"]:
                z["ziel"] = ziel
                self._ebene_senden()
            return
        self._kopf_ziehen = None                  # ende
        if ziel is None:
            self._ebene_senden()
            return
        self._ablegen(t, ziel[0], ziel[1])

    def _kopf_ziel(self, t, x, y):
        """(Ausgabe, Feld) unter dem Punkt (x, y) im Fenster von t (logische Pixel), sonst None."""
        if not t.applied or t.applied[1] is not True:
            return None
        gx, gy = t.applied[0][0] + x, t.applied[0][1] + y
        for o in self.outputs:
            if o.x <= gx < o.x + o.w and o.y <= gy < o.y + o.h:
                return (o.name, self._feld_bei(o.name, gx, gy))
        return None

    def kopf_griff(self, ausgabe, x, y, klick=False):
        """Der Zeiger ruht auf dem Griff über einer Kachel (Ebene, Punkt in Ausgabe-Koordinaten) oder hat ihn
        angeklickt: Die Kopfleiste der Kachel darunter kommt (tiles.kopf_zeigen), ein Klick gibt ihr dazu den Fokus.
        -> {"id": Kachel oder None, "kopf": bool}"""
        with self.lock:
            if self._vorhang_zu() or self.shutting_down:
                return {"id": None, "kopf": False}
            o = self._get_output(ausgabe)
            gx, gy = x + o.x, y + o.y
            t = None
            for k in self.tiles.values():
                if k.output == ausgabe and k.applied and k.applied[1] is True:
                    kx, ky, kw, _kh = k.applied[0]
                    if kx <= gx < kx + kw and ky - max(self.gap, 1) <= gy < ky + 2:
                        t = k
            if t is None:
                return {"id": None, "kopf": False}
            if klick:
                self._focus(t)
                self._bump()
            zeigen = getattr(t.proc, "kopf_zeigen", None)
            return {"id": t.id, "kopf": bool(zeigen()) if zeigen is not None else False}

    def kachel_navigieren(self, richtung, tid=None):
        """Zurück (richtung verlauf.ZURUECK) oder Vor in einer Kachel, ohne tid in der aktiven (Leiste, Wischen, API).
        Mit unserem cog entscheidet er (Seite, am Anfang meldet er sich: _on_nav); sonst gleich das Feld.
        -> {"id", "wie": "seite" | "feld" | None (nichts zu tun)}; bei "feld" die ID der neuen Kachel."""
        if richtung not in (V.ZURUECK, V.VOR):
            raise bad_request("bad_direction", "Richtung muss zurueck oder vor sein")
        with self.lock:
            t = self.tiles.get(tid if tid is not None else self.focused_tile)
            if t is None:
                raise ApiError(404, "unknown_tile", "Fenster nicht gefunden" if tid is not None else "Kein Fenster aktiv")
            if t.art == PROGRAMM:
                return {"id": t.id, "wie": None}     # Programme: Zurück gehört dem Programm (Alt+Pfeil)
            feld = t.zurueck if richtung == V.ZURUECK else t.vor
            wie = V.wohin(self._steuerbar(t), bool(feld))
            if wie == V.SEITE:
                if t.proc.navigieren(richtung):
                    return {"id": t.id, "wie": V.SEITE}
                wie = V.FELD if feld else None      # cog hört nicht (eben beendet): dann das Feld
            if wie == V.FELD:
                res = self._feld_navigieren(t, richtung)
                if res is not None:
                    return {"id": res["id"], "wie": V.FELD}
            return {"id": t.id, "wie": None}

    def _on_ansicht_url(self, proc, url):
        """Navigation in einer Ansicht (7.12.). Ein Link in einer PDF führt nie hinaus (Inhaltsfilter); cog zeigte
        statt der Datei eine Fehlerseite (unser cog ab Patch 0015 lässt die Datei stehen und nennt das Ziel in einer
        eigenen Zeile, tiles.parse_bleibt_line). Statt dessen öffnet der Kern das Ziel, geprüft wie jede Adresse (nur
        http/https, nie der Port des Daemons), in einer Web-Kachel daneben (open_tile mit daneben) und startet die
        Ansicht neu: Sie zeigt wieder ihre Datei. Eigene Adressen (Daemon, blob: der PDF, Betrachter von WebKit)
        lehnt check_url ab; sie bleiben, wie sie sind."""
        try:
            ziel = check_url(url, blocked_ports=(self.api_port,))
        except UrlError:
            return
        with self.lock:
            t = next((t for t in self.tiles.values() if t.proc is proc), None)
            if t is None or t.art != ANSICHT or t.neustart or self.shutting_down:
                return                               # cog meldet dieselbe Adresse mehrmals (Laden, Fehlerseite)
            jetzt = time.monotonic()
            t.links = [z for z in t.links if jetzt - z < 60.0]
            if len(t.links) >= ANSICHT_LINKS_JE_MINUTE:
                log.warning("Ansicht %s: mehr als %d Links in einer Minute – dieser bleibt zu", t.id,
                            ANSICHT_LINKS_JE_MINUTE)
                return
            t.links.append(jetzt)
            t.neustart = True
            proc.stop()
            try:
                self.open_tile(ziel, t.output, daneben=True)
            except ApiError as e:
                log.warning("Link aus der Ansicht %s nicht geöffnet: %s", t.id, e.message)

    def _on_process_exit(self, proc):
        with self.lock:
            if self.shutting_down:
                return
            w = self.dateiwahl
            if w is not None and (w.view.proc is proc or w.proc is proc):
                self._dateiwahl_ende("Auswahl-Seite beendet" if w.view.proc is proc else "Kachel beendet")
                if w.view.proc is proc:
                    return
            for t in list(self.tiles.values()):
                if t.proc is proc:
                    if t.neustart:
                        # App nach Zurücksetzen/Update: erst jetzt (alter Prozess beendet, Datenordner frei) neu
                        # starten. Ansicht nach einem Link (_on_ansicht_url): wieder mit ihrer Datei. Web-Kachel nach
                        # „Alle Anmeldungen entfernen“ (H6): Ihr Ordner im Speicher ist jetzt frei und verworfen.
                        # Jede Kachel nach einem Wechsel der ganzen Stufe (skalen_neu): mit der neuen Skalierung.
                        t.neustart = False
                        t.win = None
                        t.applied = None
                        try:
                            self._start_tile(t)
                            if self.focused_tile == t.id:
                                self._focus(t)
                            self._bump()
                            return
                        except ApiError as e:
                            log.warning("Kachel %s (%s) nicht neu gestartet: %s", t.id, t.art, e.message)
                    log.info("Kachel %s beendet (Code %s)", t.id, proc.proc.returncode)
                    if t.art == PROGRAMM:
                        self._programm_fenster_weg(t)
                    self._remove_tile(t, schrumpfen=t.schrumpfen)
                    self._bump()
                    return
            if self._view_neu(proc):
                return
            v = self.suche
            if v is not None and v.proc is proc and not proc.stopping:
                now = time.monotonic()
                v.restarts = [r for r in v.restarts if now - r < 60] + [now]
                if len(v.restarts) > 3:
                    log.error("Suche stürzt wiederholt ab – kein Neustart")
                    return
                log.warning("Suche beendet (Code %s) – Neustart", proc.proc.returncode)
                self._start_suche()
                return
            v = self.sperre_view
            if v is not None and v.proc is proc and not proc.stopping:
                if not self.gesperrt:
                    v.proc = None            # nicht gesperrt: keine Seite nötig, sie startet beim Sperren (3ze)
                    v.win = v.applied = None
                    return
                # Nie entsperren, weil die Seite endet: immer neu starten, bei Absturz-Serien langsamer
                now = time.monotonic()
                v.restarts = [r for r in v.restarts if now - r < 60] + [now]
                if len(v.restarts) > 3:
                    log.error("Sperr-Seite stürzt wiederholt ab – Neustart in 10 s (Sperre bleibt)")
                    t = threading.Timer(10.0, self._sperre_neu)
                    t.daemon = True
                    t.start()
                    return
                log.warning("Sperr-Seite beendet (Code %s) – Neustart", proc.proc.returncode)
                self._start_sperre()
                return
            v = self.einrichtung_view
            if v is not None and v.proc is proc and not proc.stopping:
                if not self.einrichtung and not self._einrichtung_bald:
                    self.einrichtung_view = None
                    return
                now = time.monotonic()
                v.restarts = [r for r in v.restarts if now - r < 60] + [now]
                if len(v.restarts) > 3:
                    # Anders als die Sperre schützt die Einrichtung nichts: lieber den Desktop zeigen als einen
                    # schwarzen Bildschirm. Der Merker bleibt ungesetzt – beim nächsten Start kommt sie wieder.
                    log.error("Einrichtungs-Seite stürzt wiederholt ab – Desktop ohne Einrichtung")
                    self._einrichtung_bald = False
                    self._einrichtung_beenden()
                    return
                log.warning("Einrichtungs-Seite beendet (Code %s) – Neustart", proc.proc.returncode)
                self._start_einrichtung()
                return
            v = self.hinweis_view
            if v is not None and v.proc is proc:
                # Kein Neustart: der Hinweis ist nur ein Angebot, die Nachricht steht in der Inbox
                log.warning("Hinweis „Was ist neu?“ beendet (Code %s)", proc.proc.returncode)
                self._hinweis_weg()
                return
            for name, s in list(self.shells.items()):
                if s.proc is proc and not proc.stopping and name in self._output_names():
                    now = time.monotonic()
                    s.restarts = [r for r in s.restarts if now - r < 60] + [now]
                    if len(s.restarts) > 3:
                        log.error("Shell für %s stürzt wiederholt ab – kein Neustart", name)
                        return
                    log.warning("Shell für %s beendet (Code %s) – Neustart", name, proc.proc.returncode)
                    self._start_shell(name)
                    return

    def _view_neu(self, proc):
        """Nach _alles_neu_starten: Leiste, Suche, Sperr- oder Einrichtungs-Seite mit neustart wieder starten (ohne
        die Zählung der Abstürze). -> True, wenn proc eine von ihnen war."""
        for name, s in list(self.shells.items()):
            if s.proc is proc and s.neustart:
                s.neustart = False
                if name in self._output_names():
                    self._start_shell(name)
                return True
        for v, start in ((self.suche, self._start_suche), (self.sperre_view, self._start_sperre),
                         (self.einrichtung_view, self._start_einrichtung)):
            if v is not None and v.proc is proc and v.neustart:
                v.neustart = False
                if v is self.einrichtung_view and not self.einrichtung and not self._einrichtung_bald:
                    self.einrichtung_view = None         # inzwischen fertig: keine neue Seite
                elif v is self.sperre_view and not self.gesperrt:
                    v.proc = None                        # inzwischen entsperrt: startet beim nächsten Sperren
                else:
                    start()
                return True
        return False

    @staticmethod
    def _haelt_ordner(t, url):
        """Hält der Prozess der Kachel t Ordner der Website von url (WebviewProcess.haelt_ordner_fuer)?"""
        f = getattr(t.proc, "haelt_ordner_fuer", None)
        return f is not None and bool(f(url))

    def _kachel_schliessen(self, t, refocus=True, sofort=False, schrumpfen=True):
        """Kachel schließen. schrumpfen: danach wird die Aufteilung kleiner, wenn zwei oder mehr Felder frei bleiben
        (_schrumpfen); nicht, wenn eine neue Kachel ihren Platz bekommt (ersetzen). Ein Programm endet erst später
        (_programm_schliessen); bis dahin merkt sich die Kachel, ob danach geschrumpft wird."""
        t.schrumpfen = schrumpfen
        if t.art == PROGRAMM and not sofort and t.schliesst is None:
            self._programm_schliessen(t)
            return
        if t.win is not None:
            self.comp.close(t.win)
        t.proc.stop(polite=0.0 if t.art == PROGRAMM else 2.0)
        self._remove_tile(t, refocus, schrumpfen)

    def _programm_schliessen(self, t):
        """Programm-Kachel schließen (3i S4): Bitte an alle eigenen Fenster; die Kachel bleibt, bis das Programm endet
        (_on_process_exit) oder nachfragt (ein Dialog im Teilbereich). Nach PROGRAMM_SCHLIESSEN_S sieht
        _programm_nachsehen nach."""
        t.schliesst = seit = time.monotonic()
        # 3i S5: Eingefroren käme die Bitte nicht an. Bis zur Antwort lässt der Takt es aus (einfrier_kandidaten).
        auftauen(t.proc, "schließen")
        entdrosseln(t.proc, "schließen")
        fenster = [t.win] + [d.win for d in self.dialoge.values() if d.kachel == t.id and d.eigen]
        for w in fenster:
            if w is not None:
                self.comp.close(w)
        log.info("Programm-Kachel %s (%s): gebeten zu schließen", t.id, t.programm)
        timer = threading.Timer(PROGRAMM_SCHLIESSEN_S, self._programm_nachsehen, args=(t.id, seit))
        timer.daemon = True
        timer.start()
        self._bump()

    def _programm_nachsehen(self, tid, seit):
        """PROGRAMM_SCHLIESSEN_S nach der Bitte: Läuft das Programm noch ohne ein Fenster, beendet der Kern es. Hat es
        noch eins (es fragt nach oder bleibt offen), bleibt die Kachel wie vorher."""
        with self.lock:
            t = self.tiles.get(tid)
            if t is None or t.schliesst != seit or self.shutting_down:
                return                        # schon beendet oder erneut gebeten
            if t.win is None and self._dialog_der_kachel(t.id) is None:
                log.info("Programm-Kachel %s (%s) ohne Fenster: wird beendet", t.id, t.programm)
                self._kachel_schliessen(t, sofort=True, schrumpfen=t.schrumpfen)
            else:
                log.info("Programm-Kachel %s (%s) bleibt offen (es fragt nach oder schließt nicht)", t.id, t.programm)
                t.schliesst = None
            self._bump()

    def _remove_tile(self, t, refocus=True, schrumpfen=False):
        """Kachel aus dem Kern nehmen. schrumpfen (Schließen, Ende des Prozesses): danach höchstens ein freies Feld
        (_schrumpfen); nicht beim Ersetzen, Abmelden, Laden eines Arbeitsraums und vor dem Update einer App."""
        self.tiles.pop(t.id, None)
        if self.dateiwahl is not None and self.dateiwahl.tile_id == t.id:
            self._dateiwahl_ende("Kachel zu")
        self._dialoge_schliessen(t.id)
        if t.art == "app" and self.eingang is not None and not any(o.art == "app" and o.app == t.app
                                                                   for o in self.tiles.values()):
            try:
                self.eingang.entfernen(t.app)
            except OSError as e:
                log.error("Eingang der App %s nicht gelöscht: %s", t.app, e)
        if self.focused_tile == t.id:
            self.focused_tile = None
        # Fokus danach auf die Kachel, die in der Reihenfolge an der Stelle der geschlossenen steht (sonst die letzte);
        # ihr Desktop wird sichtbar. Gezählt vor dem Schrumpfen: danach haben die Felder neue Nummern.
        stelle = sum(1 for x in self._reihe(t.output) if x.slot < t.slot)
        if schrumpfen and not self.shutting_down:
            self._schrumpfen(t.output)
        self._apply(t.output)
        rest = self._reihe(t.output)
        if refocus and rest and self.focused_tile is None and not self.shutting_down:
            self._focus(rest[min(stelle, len(rest) - 1)])

    # ------------------------------------------------------------------
    # Nachkontrolle: liegen die Fenster dort, wo der Daemon sie hingelegt hat?
    # ------------------------------------------------------------------
    NACHKONTROLLE_S = 3.0        # so lange nach dem letzten Umlegen nachsehen (im Leerlauf: gar nicht)
    NACHLEGEN_MAX = 3            # höchstens so oft je Fenster und Ziel neu anlegen

    def _umgelegt(self):
        self._umlege_nr += 1
        self._pruefen_bis = time.monotonic() + self.NACHKONTROLLE_S
        self._pruefen.set()

    def nachkontrolle(self, takt=0.4):
        """Eigener Thread: nach jedem Umlegen einige Sekunden lang alle takt Sekunden nachpruefen()."""
        while not self.shutting_down:
            self._pruefen.wait()
            time.sleep(takt)
            if time.monotonic() > self._pruefen_bis:
                self._pruefen.clear()
                if time.monotonic() <= self._pruefen_bis:   # gerade eben erneut umgelegt
                    self._pruefen.set()
                continue
            try:
                self.nachpruefen()
            except Exception:                             # der Thread darf nicht sterben
                if self.shutting_down:                    # Sway ist eben weggegangen: nichts mehr zu prüfen
                    return
                log.exception("Nachkontrolle fehlgeschlagen")

    def nachpruefen(self):
        """Fenster, die nicht (mehr) dort liegen, wo der Daemon sie hingelegt hat, neu anlegen.
        Anlass (VM-Befund): Eine eben gestartete Kachel legt ihr erstes Bild noch in der alten Größe vor, nachdem
        der Daemon sie schon umgelegt hat (z. B. über Desktops verschoben) – Sway übernimmt bei schwebenden
        Fenstern dann die Größe des Clients, die Kachel ragt über ihr Feld hinaus. Höchstens NACHLEGEN_MAX-mal je
        Fenster und Ziel: ein Client, der eine Größe nie annimmt, wird kein Dauerlauf.
        Rückgabe: Zahl der neu angelegten Fenster."""
        nr = self._umlege_nr
        geo = self.comp.geometrien()        # außerhalb des Locks (IPC)
        if geo is None:
            return 0
        n = 0
        with self.lock:
            if nr != self._umlege_nr or self.shutting_down:
                return 0                    # inzwischen umgelegt: die nächste Runde sieht den neuen Stand
            soll = [(t.win, t) for t in self.tiles.values()
                    if t.win is not None and t.applied is not None and t.applied[1]]
            soll += [(s.win, s) for s in self.shells.values()
                     if s.win is not None and s.applied not in (None, VERSTECKT)]
            v = self._vorhang()
            if v is not None and v.win is not None and v.applied is not None:
                soll.append((v.win, v))
            soll += [(d.win, d) for d in self.dialoge.values() if d.applied is not None]
            for win, obj in soll:
                ziel = tuple(int(v) for v in (obj.applied[0] if isinstance(obj, Tile) else obj.applied))
                if win not in geo or geo[win] == ziel:
                    continue                # passt (oder Fenster gerade weg)
                if isinstance(obj, Dialog) and not obj.seite and geo[win] is not None and (geo[win][2] > ziel[2]
                                                                                       or geo[win][3] > ziel[3]):
                    # GTK zeichnet einen Dialog nie kleiner als seine kleinste Größe. Übernimmt Sway eine größere Größe
                    # des Clients (bei einem schwebenden Fenster, wenn er seine Geometrie ändert), ist das sein
                    # Mindestmaß. Schneidet Sway stattdessen ab, sieht man das hier nicht: Dafür hat layout.POPUP_MIN
                    # Reserve (3i S3, Befund 1). Die Dateiauswahl (K4) passt sich an: Bei ihr war das nur ein Bild in
                    # alter Größe, sie wird nur neu angelegt.
                    neu = (max(obj.mindest[0], geo[win][2]), max(obj.mindest[1], geo[win][3]))
                    if neu != obj.mindest:
                        log.info("Dateidialog %s braucht mindestens %d x %d", win, neu[0], neu[1])
                        obj.mindest = neu
                alt, versuche = self._nachgelegt.get(win, (None, 0))
                if alt != ziel:
                    versuche = 0
                if versuche >= self.NACHLEGEN_MAX:
                    continue
                self._nachgelegt[win] = (ziel, versuche + 1)
                log.info("Fenster %s liegt bei %s statt %s – neu angelegt (%d. Mal)", win, geo[win], ziel, versuche + 1)
                obj.applied = None
                if isinstance(obj, Tile):
                    self._apply(obj.output)
                elif isinstance(obj, Dialog):
                    if obj.kachel in self.tiles:
                        self._apply(self.tiles[obj.kachel].output)
                    else:
                        self._dialog_mitte(obj)
                elif isinstance(obj, SystemView):
                    self._vorhang_zeigen()
                else:
                    self._place_shell(obj)
                n += 1
            lebend = {w for w, _o in soll}
            self._nachgelegt = {w: v for w, v in self._nachgelegt.items() if w in lebend}
        return n

    # ------------------------------------------------------------------
    # Compositor-Ereignisse
    # ------------------------------------------------------------------
    def on_window_new(self, win, pid):
        with self.lock:
            # Sway fokussiert jedes neue Fenster selbst; dieser Fokus ist kein Klick des Nutzers
            # und darf die offene Suche nicht schließen (siehe on_window_focus).
            now = time.monotonic()
            self._neue_fenster = {w: t for w, t in self._neue_fenster.items() if now - t < 2.0}
            self._neue_fenster[win] = now
            for t in self.tiles.values():
                if t.proc and (t.proc.pid == pid or (t.art == PROGRAMM and t.proc.besitzt(pid))):
                    if t.art == PROGRAMM and t.win is not None and t.win != win:
                        self._programm_fenster(t, win, pid)      # weiteres Fenster: Dialog im Teilbereich
                        return
                    if t.win is not None and t.win != win:
                        # Zweites Fenster derselben Kachel = Popup. cog (0.18.5) öffnet window.open und
                        # target=_blank im selben Fenster; kommt doch eines, überlagert es nie etwas.
                        log.warning("Popup-Fenster %s der Kachel %s wird geschlossen (siehe docs/webview.md)",
                                    win, t.id)
                        self.comp.close(win)
                        return
                    t.win = win
                    t.applied = None
                    self._apply(t.output)
                    if self._desktop_timer is not None and self.focused_tile == t.id:
                        self._desktop_timer.cancel()         # der Wechsel ist geschehen (_apply)
                        self._desktop_timer = None
                    if self.focus_pending == t.id:
                        self._focus(t)
                    elif self.focused_tile in self.tiles and self.tiles[self.focused_tile].win is not None:
                        # Sway fokussiert jedes neue Fenster. Erscheint eine früher geöffnete Kachel
                        # erst nach einer späteren, bleibt der Fokus bei der zuletzt gewählten.
                        self._fenster_fokus(self.tiles[self.focused_tile].win)
                    elif self._suche_offen():
                        self._comp_fokus(self.suche.win)
                    self._bump()
                    return
            for s in self.shells.values():
                if s.proc and s.proc.pid == pid:
                    if s.ebene:
                        log.warning("Leiste für %s kam als Fenster statt als Ebene – als Fenster platziert", s.output)
                        s.ebene = False
                        if self._leiste_tastatur == s.output:
                            self._leiste_tastatur = None
                    s.win = win
                    self._place_shell(s)
                    # Fokus zurück auf die Kachel, die ihn hatte (oder die offene Suche)
                    if self.focused_tile in self.tiles and self.tiles[self.focused_tile].win is not None:
                        self._fenster_fokus(self.tiles[self.focused_tile].win)
                    elif self._suche_offen():
                        self._comp_fokus(self.suche.win)
                    return
            v = self.suche
            if v is not None and v.proc and v.proc.pid == pid:
                v.win = win
                self.comp.hide(win)  # liegt versteckt bereit
                v.offen = False
                if self.focused_tile in self.tiles and self.tiles[self.focused_tile].win is not None:
                    self._fenster_fokus(self.tiles[self.focused_tile].win)
                return
            v = self.sperre_view
            if v is not None and v.proc and v.proc.pid == pid:
                v.win = win
                v.applied = None
                if self.gesperrt:
                    self._vorhang_zeigen()
                else:
                    self.comp.hide(win)  # nicht gesperrt (seit 3ze nur noch im Übergang): versteckt lassen
                    if self.einrichtung:
                        self._vorhang_zeigen()           # Fokus zurück auf die Einrichtung
                    elif self.focused_tile in self.tiles and self.tiles[self.focused_tile].win is not None:
                        self._fenster_fokus(self.tiles[self.focused_tile].win)
                return
            v = self.einrichtung_view
            if v is not None and v.proc and v.proc.pid == pid:
                v.win = win
                v.applied = None
                if self._einrichtung_bald and not self.einrichtung:
                    self._einrichtung_bald = False
                    self._einrichtung_aktivieren()       # erst jetzt verdecken: vorher kein schwarzes Bild
                elif self._vorhang() is v:
                    self._vorhang_zeigen()
                else:
                    self.comp.hide(win)
                return
            v = self.hinweis_view
            if v is not None and v.proc and v.proc.pid == pid:
                platz = None if self._vorhang_zu() else self._hinweis_platz()
                if platz is None:
                    self._hinweis_weg()
                    return
                v.win = win
                self._hinweis_ort = platz
                self.comp.show(win, platz[1])     # ohne Fokus (no_focus): die Kachel behält ihn
                self._hinweis_timer_neu(HINWEIS_DAUER_S)
                fn, self._hinweis_gezeigt = self._hinweis_gezeigt, None
                if fn is not None:
                    threading.Thread(target=fn, name="hinweis-gezeigt", daemon=True).start()
                log.info("Hinweis „Was ist neu?“ gezeigt (%s)", platz[0])
                self._bump()
                return
            w = self.dateiwahl
            if w is not None and w.view.proc is not None and w.view.proc.pid == pid and w.view.win is None:
                self._dateiwahl_fenster(w, win, pid)
                return
            if self.ist_dialog is not None and self.ist_dialog(pid):
                self._dialog_neu(win, pid)
                return
        log.warning("Unbekanntes Fenster %s (PID %s) wird geschlossen", win, pid)
        self.comp.close(win)

    def on_window_close(self, win):
        with self.lock:
            # Danach fokussiert Sway selbst ein anderes Fenster – auch das ist kein Klick (on_window_focus).
            self._auto_fokus_bis = time.monotonic() + 0.5
            for t in self.tiles.values():
                if t.win == win:
                    t.win = None
                    t.applied = None
                    if t.art == PROGRAMM:
                        self._programm_hauptfenster(t)
                        self._apply(t.output)
                        self._bump()
            for s in self.shells.values():
                if s.win == win:
                    s.win = None
                    s.applied = None
            if self.suche is not None and self.suche.win == win:
                self.suche.win = None
                self.suche.offen = False
            if self.sperre_view is not None and self.sperre_view.win == win:
                self.sperre_view.win = None
                self.sperre_view.applied = None
            if self.einrichtung_view is not None and self.einrichtung_view.win == win:
                self.einrichtung_view.win = None
                self.einrichtung_view.applied = None
            if self.hinweis_view is not None and self.hinweis_view.win == win:
                self._hinweis_weg()
            if self.dateiwahl is not None and self.dateiwahl.view.win == win:
                self._dateiwahl_ende("Fenster zu")
            d = self.dialoge.pop(win, None)
            if d is not None:
                log.info("Dateidialog %s ist zu", win)
                t = self.tiles.get(d.kachel)
                if t is not None:
                    t.applied = None             # wieder das ganze Feld (oder der nächste Dialog)
                    self._apply(t.output)
                ft = self.tiles.get(self.focused_tile)
                if ft is not None and ft.win is not None and not self.shutting_down:
                    self._fenster_fokus(ft.win)
                self._bump()

    def _verdeckt(self, t):
        """Liegt die Kachel auf einem nicht sichtbaren Desktop (ihr Fenster ist dann im Scratchpad)?"""
        try:
            return not self._plan(t.output)[0][t.id].visible
        except (ApiError, KeyError):
            return True              # Ausgabe gerade getrennt: kein sichtbarer Platz

    def einfrier_kandidaten(self):
        """Stromsparen S3/S4 (einfrieren.py): [(Kachel-ID, Prozess, sichtbar, zuletzt sichtbar, Fokus)] der Web-,
        App- und Programm-Kacheln (3i S5) mit eigener cgroup. Ein Programm, das gerade gebeten wird zu schließen
        (_programm_schliessen hat es aufgetaut), fehlt: Eingefroren könnte es die Bitte nicht beantworten, und
        gedrosselt soll es sich zügig beenden. Sichtbar heißt: auf dem sichtbaren Desktop ihrer Ausgabe, kein Vorhang
        (gesperrt, Einrichtung) und der Bildschirm an. "zuletzt sichtbar" (monotonic oder None) setzt der Kern beim
        Verstecken und beim Ausschalten des Bildschirms: Auch wer kürzer als ein Takt sichtbar war, wartet danach
        wieder die ganze Zeit. Fokus: die gewählte Kachel (focused_tile), auch während die Suche offen ist. Der
        Aufrufer hält das Lock, solange er nach der Liste einfriert oder drosselt."""
        with self.lock:
            if self.shutting_down:
                return []
            zu = self._vorhang_zu() or self.bildschirm_dunkel
            plaene = {}
            out = []
            for t in self.tiles.values():
                if getattr(t.proc, "gruppe", None) is None or (t.art == PROGRAMM and t.schliesst is not None):
                    continue
                sichtbar = False
                if not zu:
                    if t.output not in plaene:
                        try:
                            plaene[t.output] = self._plan(t.output)[0]
                        except (ApiError, KeyError):
                            plaene[t.output] = {}
                    p = plaene[t.output].get(t.id)
                    sichtbar = p is not None and p.visible
                out.append((t.id, t.proc, sichtbar, t.zuletzt_sichtbar, t.id == self.focused_tile))
            return out

    def on_window_focus(self, win):
        with self.lock:
            # Leiste als Ebene mit der Tastatur: Sway meldet Fokus, wenn man ein Fenster anklickt (die Tastatur
            # bliebe sonst bei der Leiste) oder ein neues erscheint. Dann gibt sie die Tastatur ab.
            if self._leiste_tastatur is not None:
                self._leiste_abgeben()
            # Vorhang (gesperrt, Einrichtung): der Fokus gehört seiner Seite (Sway fokussiert z. B. ein eben
            # erschienenes Fenster selbst)
            if self._vorhang_zu():
                v = self._vorhang()
                if v is not None and v.win is not None and win != v.win:
                    self._comp_fokus(v.win)
                return
            # Hinweis „Was ist neu?“: Klick auf ihn ändert die Wahl nicht (er öffnet gleich die Inbox). Kommt ein
            # anderes Fenster nach vorn, hebt Sway es über den Hinweis: dann geht er weg.
            hv = self.hinweis_view
            if hv is not None and hv.win is not None:
                if win == hv.win:
                    return
                self._hinweis_weg()
            # Klick in einen Dateidialog (3i S3): seine Kachel ist die gewählte
            d = self.dialoge.get(win)
            if d is not None:
                if self._suche_offen():
                    now = time.monotonic()
                    if now - self._neue_fenster.get(win, -1e9) < 2.0 or now < self._auto_fokus_bis:
                        self._comp_fokus(self.suche.win)
                        return
                    self._close_suche(refocus=False)
                if d.kachel in self.tiles and self.focused_tile != d.kachel:
                    self.focused_tile = d.kachel
                    entdrosseln(self.tiles[d.kachel].proc, "Fokus")
                    self.focus_pending = None
                    self._bump()
                return
            # Fokus auf einer verdeckten Kachel kommt nie vom Nutzer (er kann sie nicht anklicken): Sway fokussiert
            # selbst, z. B. nach dem Trennen einer Ausgabe oder wenn ein fokussiertes Fenster in den Scratchpad
            # geht. Die Wahl bleibt, der Tastaturfokus geht zurück an die gewählte Kachel (VM-Befund M5).
            t = next((x for x in self.tiles.values() if x.win == win), None)
            if t is not None and t.id != self.focused_tile and self._verdeckt(t):
                ft = self.tiles.get(self.focused_tile)
                if ft is not None and ft.win is not None and not self._verdeckt(ft):
                    self._fenster_fokus(ft.win)
                return
            # Fokusverlust schließt die Suche sofort (Klick auf eine andere Kachel oder die Leiste) –
            # außer Sway hat nur ein eben erschienenes Fenster fokussiert: dann bleibt die Suche vorn.
            if self._suche_offen() and win != self.suche.win:
                now = time.monotonic()
                if now - self._neue_fenster.get(win, -1e9) < 2.0 or now < self._auto_fokus_bis:
                    self._comp_fokus(self.suche.win)
                else:
                    self._close_suche(refocus=False)
            for t in self.tiles.values():
                if t.win == win:
                    if self.focused_tile == t.id:
                        return
                    if self._fokus_wartet(t):
                        # Die Tastatur gehört der gewählten Kachel (ihr Fenster liegt unsichtbar über dem Desktop)
                        ft = self.tiles[self.focused_tile]
                        if ft.win is not None:
                            self._fenster_fokus(ft.win)
                        return
                    self.focused_tile = t.id
                    entdrosseln(t.proc, "Fokus")
                    self.focus_pending = None      # ein spätes Fenster nimmt den Fokus nicht mehr weg
                    self._bump()
                    return

    def on_outputs_changed(self):
        with self.lock:
            self.sync_outputs()

    def on_shutdown(self):
        log.info("Compositor meldet Ende")
        # Ab jetzt endet alles: Kachel- und Ebenen-Ende nicht mehr neu anordnen (Sway ist weg)
        with self.lock:
            self.shutting_down = True

    def _skalen_setzen(self, namen, neu_rechnen=False):
        """Skalierung je Ausgabe setzen, bevor dort Leiste und Fenster starten (Aufrufer hält das Lock).
        Neue Ausgaben bekommen immer ihren Faktor (auch 1,0: Sway wählt sonst selbst). neu_rechnen: auch bekannte
        Ausgaben neu bestimmen (Größe geändert). Rückgabe: Hat sich eine Skalierung geändert?"""
        for weg in set(self._skalen) - set(namen):
            del self._skalen[weg]            # wieder angesteckt: neu bestimmen (vielleicht ein anderer Bildschirm)
        offen = [n for n in namen if neu_rechnen or n not in self._skalen]
        if self.skala is None or not offen:
            return False
        try:
            modi = self.comp.modi()
        except Exception as e:                       # noqa: BLE001 – ohne Modi rechnet die Automatik mit 100 %
            log.warning("Modi der Ausgaben nicht lesbar: %s", e)
            modi = {}
        ideal = {}
        for name in offen:
            try:
                f = self.skala(name, modi.get(name))
            except Exception:                        # noqa: BLE001 – eine kaputte Automatik darf den Start nicht aufhalten
                log.exception("Größe für %s nicht bestimmbar – 100 %%", name)
                f = 1.0
            if f is not None:
                ideal[name] = f
        # Dieselbe ganze Stufe wie die laufenden Ausgaben (Fenster wandern zwischen ihnen, anzeige.angleichen)
        fest = {n: f for n, f in self._skalen.items() if n not in offen}
        geaendert = False
        for name, f in sorted(anzeige.angleichen(ideal, fest).items()):
            if self._skalen.get(name) != f:
                try:
                    self.comp.set_scale(name, f)
                except Exception as e:                # noqa: BLE001 – Core kennt die Fehler des Compositors nicht
                    log.warning("Skalierung %s für %s nicht gesetzt: %s", f, name, e)
                    continue
                log.info("Ausgabe %s: Skalierung %s", name, f)
                geaendert = True
            self._skalen[name] = f
        return geaendert

    def skalen(self):
        """{Ausgabe: Faktor}, wie der Daemon sie gesetzt hat (Kopie)."""
        with self.lock:
            return dict(self._skalen)

    def skalen_neu(self, neu_starten=False):
        """Nach einer Änderung der Größe: Faktor jeder Ausgabe neu bestimmen und setzen, dann alles neu anordnen.
        Behält jede Ausgabe ihre ganze Stufe (anzeige.sofort_moeglich, prüft der Aufrufer), geht das im laufenden
        Betrieb. Sonst neu_starten: Laufende cogs zeichneten falsch oder würden getrennt (anzeige.py); statt des
        Geräts startet der Kern dann alle Webviews neu (_alles_neu_starten). Alles unter einem Lock: Kein neuer
        Prozess startet vor der neuen Skalierung."""
        with self.lock:
            if neu_starten:
                self._alles_neu_starten()
            if self._skalen_setzen(self._output_names(), neu_rechnen=True):
                self.sync_outputs()

    def _alles_neu_starten(self):
        """Die Größe wechselt die ganze Stufe (skalen_neu): jede Webview beenden. _on_process_exit startet sie neu,
        sobald ihr Prozess samt Kindern beendet ist (Profil gelöscht, Ordner der Website frei), also mit der neuen
        Skalierung. Kacheln bleiben an ihrem Platz und laden ihre aktuelle Adresse (wie F5); Leisten, Suche, Sperr- und
        Einrichtungs-Seite starten neu. Der Hinweis „Was ist neu?“ geht (seine Nachricht steht in der Inbox). Kacheln,
        die schon neu starten (App-Update, Link aus einer Ansicht), tun das ohnehin mit der neuen Skalierung.
        Aufrufer hält das Lock."""
        self._close_suche(refocus=False)
        self._hinweis_weg()
        n = 0
        # Das alte Fenster fasst der Kern danach nicht mehr an: Es kann jederzeit weg sein, und Sway lehnt Befehle
        # dafür ab ("No matching node", 8.12. in der VM). Bis das neue erscheint, zählt die Webview als ohne Fenster.
        for t in self.tiles.values():
            if t.proc is None or t.neustart or t.art == PROGRAMM:
                continue                         # ein Programm skaliert selbst (Wayland); neu gestartet verlöre es Arbeit
            t.neustart = True
            if t.art == "web":
                t.url = t.current_url or t.url
            if t.win is not None:
                self.comp.close(t.win)           # höflich: WebKit schreibt Cookies und Daten fertig
            t.win = t.applied = None
            t.proc.stop(polite=2.0)
            n += 1
        for v in list(self.shells.values()) + [self.suche, self.sperre_view, self.einrichtung_view]:
            if v is not None and v.proc is not None and not v.neustart and not v.proc.stopping:
                v.neustart = True
                v.win = v.applied = None
                v.proc.stop()
                n += 1
        log.info("Größe wechselt die ganze Stufe: %d Webviews starten neu", n)

    def sync_outputs(self):
        """Gleicht Ausgaben mit dem Compositor ab (Start, Anstecken, Trennen)."""
        with self.lock:
            new = self.comp.outputs()
            if self._skalen_setzen([o.name for o in new]):
                new = self.comp.outputs()        # mit Skalierung: logische Pixel
            old_names = set(self._output_names())
            new_names = [o.name for o in new]
            same_geometry = [tuple(o[:5]) for o in new] == [tuple(o[:5]) for o in self.outputs]
            if set(new_names) == old_names and same_geometry:
                self.outputs = new
                return
            self.outputs = new
            removed = old_names - set(new_names)
            added = [n for n in new_names if n not in old_names]
            for name in new_names:
                self.layouts.setdefault(name, self.default_layout)
                self.seite.setdefault(name, 0)
            # Getrennte Ausgaben: Shell beenden, Kacheln als weitere Desktops auf die erste verbleibende Ausgabe.
            if self.anpassen is not None and self.anpassen["ausgabe"] in removed:
                self._anpassen_ende(anwenden=False)
            for name in removed:
                s = self.shells.pop(name, None)
                if s and s.proc:
                    s.proc.stop()
                if new_names:
                    target = new_names[0]
                    for t in self._reihe(name):
                        t.output = target
                        t.slot = ANS_ENDE + t.slot      # hinten anhängen, eigene Reihenfolge bleibt
                        t.applied = None
                    log.info("Ausgabe %s getrennt – Kacheln als weitere Desktops auf %s", name, target)
                self.seite.pop(name, None)
            # Neue Ausgaben: Shell starten, heimatliche Kacheln zurückholen.
            if self.suche is None and self.suche_url is not None and new_names:
                self._start_suche()
            if self.gesperrt and not self._sperre_laeuft() and self.sperre_url is not None and new_names:
                self._start_sperre()         # nur gesperrt (3ze); sonst startet sie erst beim Sperren
            if (self.einrichtung or self._einrichtung_bald) and self.einrichtung_view is None and \
                    self.einrichtung_url is not None and new_names:
                self._start_einrichtung()
            for name in added:
                self._start_shell(name)
                for t in sorted(self.tiles.values(), key=lambda x: x.slot):
                    if t.home_output == name and t.output != name:
                        t.output = name
                        t.slot = ANS_ENDE + t.slot
                        t.applied = None
                        log.info("Kachel %s kehrt auf %s zurück", t.id, name)
            for t in self.tiles.values():
                t.applied = None
            for s in self.shells.values():
                s.applied = None
                self._place_shell(s)
            self._apply_all()
            v = self._vorhang()
            if v is not None:
                v.applied = None
                self._vorhang_zeigen()           # Sperr-Seite bzw. Einrichtung auf die (neue) aktive Ausgabe
            if self.ebene is not None and (added or removed):
                self.ebene.ausgaben_geaendert()
            self._bump()

    # ------------------------------------------------------------------
    # System-API (von server.py aufgerufen)
    # ------------------------------------------------------------------
    def snapshot(self):
        snap = self._snapshot()
        for name, fn in self.extra_state.items():
            snap[name] = fn()
        return snap

    def notify(self):
        """Von außen (z. B. Favoriten geändert): Shells über Long-Poll informieren."""
        with self.lock:
            self._bump()

    def _snapshot(self):
        with self.lock:
            outs = []
            for o in self.outputs:
                lay = self.layouts[o.name]
                tiles = self._reihe(o.name)
                place, teile, seite = self._plan(o.name)
                outs.append({
                    "name": o.name,
                    "rect": {"x": o.x, "y": o.y, "w": o.w, "h": o.h},
                    "layout": lay,
                    "slots": L.slot_count(lay),
                    # Desktops: Layout je Desktop (Rest-Desktops "full") und ihre Kacheln; seite = sichtbarer
                    "seite": seite,
                    "seiten": [dict({"layout": lay if sl == L.ENTWURF else sl, "kacheln": [tiles[i].id for i in pos]},
                                    **({"entwurf": True} if sl == L.ENTWURF else {}))
                               for sl, pos in teile],
                    # Aufteilung anpassen möglich: der sichtbare Desktop zeigt das Layout, und es hat Teilungen
                    "anpassbar": self._anpassbar(o.name, teile[seite][0]),
                    # Vorschau je Aufteilung (7.12.): welche Kachel in welchem Feld läge, wenn die Ausgabe sie bekäme
                    "vorschau": self._vorschau(o.name, tiles),
                    # Wohin ein weiteres Fenster käme („+“, 10.12.): Desktops danach (None = das neue), sein Desktop, Feld
                    "neu": self._neu_zustand(o.name),
                    # Leiste dieser Ausgabe als Ebene von wlr-layer-shell (Vorschlag 8), nicht als Fenster
                    "leiste_ebene": bool(self.shells.get(o.name) and self.shells[o.name].ebene),
                    # Patch 0009: Raum für Tipps und Ausblenden; ausgeblendet und ob sie gerade zu sehen ist
                    "leiste_plus": bool(self.shells.get(o.name) and self.shells[o.name].plus),
                    "leiste_aus": self._leiste_aus(o.name),
                    # am oberen Rand (PLAN.md 3y) bzw. an welchem Rand (3zd): so, wie diese Leiste gestartet ist (neu bei
                    # jedem Wechsel)
                    "leiste_oben": bool(self.shells.get(o.name) and self.shells[o.name].oben),
                    "leiste_rand": self.shells[o.name].rand if self.shells.get(o.name) else "unten",
                    "leiste_sichtbar": not self._leiste_aus(o.name) or self._leiste_tastatur == o.name or
                    bool(self.shells.get(o.name) and self.shells[o.name].sichtbar),
                    "tiles": [{
                        "id": t.id,
                        "art": t.art,
                        "url": t.url,
                        "current_url": t.current_url,
                        "slot": place[t.id].slot,
                        "stored_slot": t.slot,
                        "seite": place[t.id].seite,
                        "visible": place[t.id].visible,
                        "home_output": t.home_output,
                        "ready": t.win is not None,
                        "rect": dict(zip("xywh", place[t.id].rect)),
                        # Verlauf (PLAN.md 3n): Zurück bzw. Vor ginge (in der Seite oder im Feld)
                        "zurueck": self._kann(t, V.ZURUECK),
                        "vor": self._kann(t, V.VOR),
                        **self._app_felder(t),
                        **self._app_farbe(t),
                        **self._fenster_farbe(t),
                    } for t in tiles],
                })
            return {
                "version": self.version,
                "layouts": L.namen(),
                "layouts_standard": list(L.LAYOUT_NAMES),
                # Felder je Layout als Bruchteile (x0, y0, x1, y1): daraus zeichnet die Leiste ihre Symbole. Dazu die
                # eigenen Ansichten (Felder geteilt, PLAN.md 3z): Sie stehen nicht in der Auswahl (layouts).
                "layout_felder": {n: L.bruchteile(n) for n in L.namen() + L.ansichten()},
                # Ansichten für 5, 7 und 8 Fenster (ein Feld links groß, PLAN.md 3zk): fest, nicht selbst geteilt
                "layouts_zusammen": L.zusammengelegte(),
                "slot_counts": {n: L.slot_count(n) for n in L.namen() + L.ansichten()},
                "focused_tile": self.focused_tile,
                "arbeitsraum": self.raum,
                "suche_offen": bool(self.suche and self.suche.offen),
                "gesperrt": self.gesperrt,
                "einrichtung": self.einrichtung,
                "darstellung": {"bg": self.bg, "akzent": self.akzent, "abstand": self.gap},
                "anpassen": self._anpassen_zustand(),
                "outputs": outs,
            }

    def _app_felder(self, t):
        """App-Kachel: Kennung und Name der App (für Leiste und Suche; der Name kommt aus dem Manifest = Text).
        Ansicht: der Name der Datei (Text; die Leiste zeigt ihn statt einer Adresse)."""
        if t.art == ANSICHT:
            return {"titel": t.ansicht["name"]}
        if t.art == PROGRAMM:
            titel = self.programme.titel(t.programm) if self.programme is not None else None
            return {"programm": t.programm, "titel": titel or t.programm}
        if t.art != "app":
            return {}
        return {"app": t.app, "titel": (self.apps.titel(t.app) if self.apps is not None else None) or t.app}

    def _vorschau(self, name, tiles):
        """{Layout: [Kennung oder None je Feld]} für alle Layouts (layout.felder_vorschau); die Leiste färbt damit die
        Felder ihrer Symbole schon vor dem Wechsel in den Farben der Apps."""
        eintraege = [(t.id, t.slot) for t in tiles]
        ft = self.tiles.get(self.focused_tile)
        fokus = ft.id if ft is not None and ft.output == name else None
        return {n: L.felder_vorschau(n, eintraege, fokus) for n in L.namen()}

    @staticmethod
    def _app_farbe(t):
        """Mitgelieferte App der Kachel mit ihrer Farbe (Leiste: Felder der Aufteilung, Punkte unter den Desktops).
        apps braucht core (ApiError), deshalb erst hier geladen."""
        from . import apps
        return apps.farbe_der_kachel(t.art, t.current_url or t.url)

    @staticmethod
    def _fenster_farbe(t):
        """Farbe jeder Kachel für die Leiste (10.12., PLAN.md 3p): die ihrer App, sonst fest aus Domain, Kennung oder
        Name (apps.farbe_des_fensters)."""
        from . import apps
        kennung = t.app if t.art == "app" else t.programm if t.art == PROGRAMM else \
            (t.ansicht or {}).get("name") if t.art == ANSICHT else None
        return {"farbe": apps.farbe_des_fensters(t.art, t.current_url or t.url, kennung)}

    def _naechstes(self, name):
        """Wohin ein weiteres Fenster auf dieser Ausgabe käme (layout.naechstes, dieselben Regeln wie neues_fenster):
        (Layout danach, Platz des Neuen, Desktops danach, Einträge danach)."""
        o = self._get_output(name)
        a = self.anpassen
        wachsen = a is None or a["ausgabe"] != name
        lay, eintraege = L.naechstes(self._layout(name), [(t.id, t.slot) for t in self._reihe(name)], wachsen,
                                     self._area(o), self.gap)
        place, teile, _seite = L.anordnen(lay, self._area(o), eintraege, 0, self.gap)
        return lay, place[L.NEU], teile, eintraege

    def _neu_zustand(self, name):
        """Für die Leiste: die Desktops, wie sie mit einem weiteren Fenster aussähen (Kennungen, None = das neue), dazu
        dessen Desktop und Feld. Sie zeigt das in ihrer kleinen Ansicht, solange der Zeiger auf „+“ liegt. Bei einem
        Desktop steht dazu das Feld jeder Kennung (felder): Wächst die Aufteilung, ziehen die Fenster um (L.umziehen)."""
        lay, platz, teile, eintraege = self._naechstes(name)
        basis = self.layouts[name]
        seiten = []
        for sl, pos in teile:
            s = {"layout": basis if sl == L.ENTWURF else sl,
                 "kacheln": [None if eintraege[i][0] == L.NEU else eintraege[i][0] for i in pos]}
            if len(teile) == 1:
                s["felder"] = [eintraege[i][1] for i in pos]
            seiten.append(s)
        return {"seite": platz.seite, "feld": platz.slot, "seiten": seiten}

    def _anpassbar(self, name, sichtbar):
        if sichtbar == L.ENTWURF:
            return True
        lay = self.layouts[name]
        return sichtbar == lay and bool(L.teilungen(L.felder(lay), L.raster_von(lay)))

    def _anpassen_zustand(self):
        a = self.anpassen
        if a is None:
            return None
        return {"ausgabe": a["ausgabe"], "vorher": a["vorher"], "stand": a["stand"],
                "vorschlag": self._vorschlag(a["vorher"]), "felder": L.bruchteile(L.ENTWURF)}

    def wait_for_change(self, since, timeout=25.0):
        deadline = time.monotonic() + timeout
        with self.cond:
            while self.version <= since:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self.cond.wait(left)
        return self.snapshot()

    def note_shell_request(self, von="shell"):
        """Misst die Startzeit: wann die erste Shell die API erreicht. Danach laufen die Funktionen aus
        bei_erster_shell (z. B. Startbild beenden – Sway zeichnet dann sicher). Gesperrt gestartet: erst die
        Anfrage der Sperr-Seite zählt (die Leiste bleibt ja versteckt; sonst zeigte sich kurz nur Schwarz)."""
        if self.first_shell_request is not None:
            return
        if self.gesperrt and von != "sperre" and self.sperre_url is not None:
            return
        if not self.gesperrt and self.einrichtung and von != "einrichtung":
            return                       # beim ersten Start ist die Einrichtung das Erste, was man sieht
        try:
            with open("/proc/uptime") as f:
                up = f.read().split()[0]
        except OSError:
            up = "?"
        self.first_shell_request = up
        self._erste_shell_mono = time.monotonic()
        log.info("Erste Shell-Anfrage an die API: %s s nach Systemstart", up)
        for fn in list(self.bei_erster_shell):
            try:
                fn()
            except Exception:  # ein Fehler hier darf die Shell-Anfrage nie scheitern lassen
                log.exception("bei_erster_shell")

    def open_tile(self, url, output=None, slot=None, focus=True, home_output=None, art="web", app=None,
                  ansicht=None, daneben=False, ersetze=None, programm=None, verlauf=None):
        """verlauf: (zurück, vor) für die neue Kachel (Zurück und Vor im Feld, _feld_navigieren). Ohne: Ersetzt sie
        eine Kachel (Suche, ersetze), erbt sie deren Verlauf und dazu deren Schritt (verlauf.ersetzt)."""
        with self.lock:
            info = None
            if art == PROGRAMM:
                # Nur über open_programm: programm ist dessen Ergebnis von programme.start (geprüft, vor dem Lock)
                if self.make_programm is None or not isinstance(programm, dict):
                    raise ApiError(501, "not_available", "Desktop-Programme nicht verfügbar")
                url = "programm:" + programm["kennung"]
            elif art == ANSICHT:
                # Nur über datei_ansicht (geprüfte Datei); eine URL von außen gibt es dafür nicht.
                if self._system_url(ANSICHT) is None or ansicht is None or self.api_port is None:
                    raise ApiError(501, "not_available", "Ansicht nicht verfügbar")
                url = "ansicht:"
            elif art == "app":
                # Nur über open_app (installierte Kennung); eine URL von außen gibt es für Apps nicht.
                if self.apps is None:
                    raise ApiError(501, "not_available", "Apps nicht verfügbar")
                info = self.apps.start(app)
                url = info["url"]
            elif art in SYSTEM_ARTEN:
                if self._system_url(art) is None:
                    raise ApiError(501, "not_available", "%s nicht verfügbar" % SYSTEM_TITEL[art])
                url = SYSTEM_ARTEN[art]
            elif art != "web":
                raise bad_request("bad_art", "unbekannte Kachel-Art")
            else:
                try:
                    url = check_url(url, blocked_ports=(self.api_port,))
                except UrlError as e:
                    raise bad_request("bad_url", str(e))
            # Wer eine Kachel ersetzt, bringt keine dazu (sie geht gleich)
            if len(self.tiles) - (1 if ersetze is not None and ersetze.id in self.tiles else 0) >= MAX_TILES:
                raise ApiError(409, "too_many_tiles", "Höchstens %d Fenster gleichzeitig" % MAX_TILES)
            if ersetze is not None:
                output = ersetze.output
            if output in (None, "", "focused") and self._suche_offen() and self._suche_ziel is not None:
                output = self._suche_ziel[0]     # Suche über einem Plus: auf dessen Ausgabe
            name = self._resolve_output(output)
            self._ordnen(name)
            # Ohne Feld: hinten anhängen (füllt freie Felder; sonst wächst die Aufteilung, und kann sie das nicht, entsteht
            # ein weiterer Desktop).
            # Mit Feld (z. B. Favorit): dieses Feld des sichtbaren Desktops; die Kachel dort rückt ans Ende.
            # Aus der Suche (ohne eigenes Feld): das Feld der aktiven Kachel, über der die Suche liegt; sie geht.
            weg = None
            if ersetze is not None:
                # Datei auf eine Ansicht gezogen (datei_ablegen): die neue kommt in ihr Feld, sie geht (wie ein Tab)
                slot, weg = self._eff(ersetze), ersetze
            elif slot is None and daneben:
                # Link aus einer Ansicht (_on_ansicht_url): daneben, unabhängig von der Suche; ist kein Feld frei,
                # wächst die Aufteilung (wie Super+N)
                self._wachsen(name)
            elif slot is None:
                slot, weg = self._feld_aus_suche(name)
                if slot is None and weg is None:
                    # Kein bestimmtes Feld, und nichts wird ersetzt (ohne Suche, etwa Super+I, Zahnrad, eine Datei aus
                    # Dateien, ein Programm; oder die Suche öffnet ins nächste freie): Ist keins frei, wächst die
                    # Aufteilung wie nach „+“ (21.12., PLAN.md 3zj: Die Ansicht wächst und schrumpft von selbst; bis
                    # dahin kam so ein Fenster auf einen weiteren Desktop). Kann sie nicht wachsen, kommt es dorthin.
                    self._wachsen(name)
            if weg is not None:
                # Genau ihr Platz in der Reihenfolge: Liegt sie nicht auf dem sichtbaren Desktop (Store im Hintergrund,
                # aktive Kachel noch ohne Fenster), träfe das Feld dort eine andere Kachel, und sie bliebe offen (21.12.)
                pos = weg.slot
            else:
                pos = ANS_ENDE if slot is None else self._feld_pos(name, slot)
            t = Tile(self._new_id(), url, name, ANS_ENDE)
            t.art = art
            t.app = app if art == "app" else None
            t.ansicht = dict(ansicht) if art == ANSICHT else None
            t.programm = programm["kennung"] if art == PROGRAMM else None
            if art == PROGRAMM:
                t.programm_start = {"kennung": programm["kennung"], "kommando": programm.get("kommando"),
                                    "args": list(programm.get("args") or [])}
            self.tiles[t.id] = t
            u = self._setze(t, name, pos)   # eine Kachel im gewählten Feld rückt dabei ans Ende
            if u is not weg:
                weg = None                  # die aktive Kachel lag nicht im Feld: sie bleibt
            if art == PROGRAMM:
                pass                        # kein Verlauf: Zurück schlösse das Programm (ungespeicherte Arbeit)
            elif verlauf is not None:
                t.zurueck, t.vor = list(verlauf[0]), list(verlauf[1])
            elif weg is not None:
                t.zurueck, t.vor = V.ersetzt(weg.zurueck, self._schritt(weg))   # wie ein Link im selben Tab
            if home_output:
                t.home_output = home_output
            self._ordnen(name)
            # Hält die ersetzte Kachel Ordner derselben Website (Browser-Cache, Anmeldungen H3), geht sie zuerst: Sie
            # gibt sie frei, sobald ihr cog beendet ist, und so lange wartet die neue darauf (webcache.frei_warten).
            # Sonst begänne die neue nicht angemeldet. Andere gehen erst nach dem Start der neuen.
            zuerst = art == "web" and weg is not None and self._haelt_ordner(weg, url)
            if zuerst:
                self._kachel_schliessen(weg, refocus=False, schrumpfen=False)
            try:
                self._start_tile(t, info)
            except (OSError, ValueError) as e:
                if art != PROGRAMM:
                    raise
                # 3i S5: z. B. Grenzen nicht schreibbar. Keine Kachel ohne Prozess; die ersetzte bleibt (zuerst gilt
                # nur für Web-Kacheln).
                log.error("Programm-Kachel %s (%s) nicht gestartet: %s", t.id, t.programm, e)
                self._remove_tile(t, refocus=False, schrumpfen=True)    # blieben so zwei Felder frei: kleiner
                self._bump()
                raise ApiError(503, "service_unavailable", "Das Programm konnte nicht starten")
            if weg is not None and not zuerst:
                self._kachel_schliessen(weg, refocus=False, schrumpfen=False)   # erst nach dem Start der neuen
            if focus or weg is not None:
                self._focus(t)              # die neue erbt den Fokus der ersetzten
            else:
                self._apply(name)
            self._bump()
            res = {"id": t.id, "output": name, "slot": self._eff(t), "url": url}
            if weg is not None:
                res["ersetzt"] = weg.id
            return res

    def open_app(self, kennung, output=None, ersetze=None):
        """Öffnet eine installierte App. Je App eine Kachel: Ist sie offen, kommt sie nach vorn. ersetze: Kachel, an
        deren Stelle sie kommt (aus dem Store, PLAN.md 3n)."""
        with self.lock:
            for t in self.tiles.values():
                if t.art == "app" and t.app == kennung:
                    self._focus(t)
                    self._bump()
                    return {"id": t.id, "output": t.output, "slot": self._eff(t), "url": t.url, "schon_offen": True}
            return self.open_tile(None, output, art="app", app=kennung, ersetze=ersetze)

    def system_kachel(self, art):
        """Die offene Kachel dieser Art (System-Kacheln gibt es nur einmal, etwa den Store) oder None."""
        with self.lock:
            return next((t for t in self.tiles.values() if t.art == art), None)

    def open_programm(self, kennung, output=None):
        """Öffnet ein installiertes Programm als Kachel (3i S4). Je Programm eine Kachel: Ist es offen, kommt sie nach
        vorn. Die Prüfung (Option an, installiert) fragt womöglich den Programm-Dienst, deshalb vor dem Lock."""
        if self.programme is None or self.make_programm is None:
            raise ApiError(501, "not_available", "Desktop-Programme nicht verfügbar")
        info = self.programme.start(kennung)
        with self.lock:
            for t in self.tiles.values():
                if t.art == PROGRAMM and t.programm == info["kennung"]:
                    self._focus(t)
                    self._bump()
                    return {"id": t.id, "output": t.output, "slot": self._eff(t), "url": t.url, "schon_offen": True}
            return self.open_tile(None, output, art=PROGRAMM, programm=info)

    def programm_offen(self, kennung=None):
        """Hat dieses Programm (ohne kennung: irgendeins) eine Kachel? Entfernen und Ausschalten erst danach (3i S4):
        Ein Programm kann ungespeicherte Arbeit haben, und seine Daten würden unter ihm gelöscht."""
        with self.lock:
            return any(t.art == PROGRAMM and kennung in (None, t.programm) for t in self.tiles.values())

    def datei_ansicht(self, ordner, name, typ, output=None):
        """Öffnet eine Datei (Ordner, Name und Typ schon geprüft, commands.datei_oeffnen) in einer Ansicht (7.12.).
        Ist dieselbe Datei schon offen, kommt ihre Kachel nach vorn. Sonst eine neue Kachel daneben (open_tile)."""
        with self.lock:
            for t in self.tiles.values():
                if t.art == ANSICHT and (t.ansicht["ordner"], t.ansicht["name"]) == (ordner, name):
                    self._focus(t)
                    self._bump()
                    return {"id": t.id, "output": t.output, "slot": self._eff(t), "url": t.url, "schon_offen": True}
            info = {"id": secrets.token_urlsafe(16), "ordner": ordner, "name": name, "typ": typ}
            return self.open_tile(None, output, art=ANSICHT, ansicht=info)

    def datei_an_app(self, kennung, quelle, name, typ, endung, output=None):
        """Gibt eine Datei der App, die man für ihren Typ gewählt hat (Standard-Öffner, oeffnen.py): in den Eingang
        der App (app_eingang). quelle: zum Lesen geöffnete, geprüfte Datei (commands.datei_oeffnen). Ist die App
        offen, kommt ihre Kachel nach vorn – mit dem Fokus liest die App ihren Eingang neu. Sonst startet sie daneben
        (wie eine Ansicht) mit der Datei schon im Eingang. Die Datei kommt ohne das Lock in den Eingang (eine Kopie
        kann dauern, wenn kein harter Link geht)."""
        if self.apps is None or self.eingang is None:
            raise ApiError(501, "not_available", "Apps nicht verfügbar")
        with self.lock:
            offen = self._app_kachel(kennung)
            if offen is not None and not offen.eingang:
                raise ApiError(409, "app_restart", "Die App läuft noch ohne Eingang für Dateien – bitte einmal "
                                                   "schließen und wieder öffnen")
            neu = offen is None and not self.eingang.hat(kennung)
            if offen is None:
                if not self.apps.start(kennung).get("oeffnet"):
                    raise ApiError(409, "cannot_open", "Diese App öffnet keine Dateien")
                self.eingang.ordner(kennung)
        try:
            eintrag = self.eingang.uebergeben(kennung, quelle, name, typ, endung)
            with self.lock:
                offen = self._app_kachel(kennung)
                if offen is not None:
                    self._focus(offen)
                    self._bump()
                    res = {"id": offen.id, "output": offen.output, "slot": self._eff(offen), "url": offen.url,
                           "schon_offen": True}
                else:
                    res = self.open_tile(None, output, art="app", app=kennung)
        except BaseException:
            with self.lock:
                if neu and self._app_kachel(kennung) is None:
                    self.eingang.entfernen(kennung)   # die App startet nicht: ihr Eingang geht wieder
            raise
        log.info("Datei an die App %s (Kachel %s, Nr. %d)", kennung, res["id"], eintrag["nr"])
        return dict(res, app=kennung, nr=eintrag["nr"])

    def _app_kachel(self, kennung):
        return next((t for t in self.tiles.values() if t.art == "app" and t.app == kennung), None)

    def ansicht_datei(self, kennung):
        """Die Datei der offenen Ansicht mit dieser Kennung: {"ordner", "name", "typ"}. Sonst 404 (auch nach dem
        Schließen: Die Kennung gilt nur, solange ihre Kachel offen ist)."""
        with self.lock:
            for t in self.tiles.values():
                if t.art == ANSICHT and secrets.compare_digest(t.ansicht["id"].encode(), str(kennung).encode("utf-8")):
                    return {"ordner": t.ansicht["ordner"], "name": t.ansicht["name"], "typ": t.ansicht["typ"]}
        raise not_found("Diese Ansicht gibt es nicht (mehr)")

    def app_schliessen(self, kennung):
        """Schließt die Kachel(n) einer App (vor dem Entfernen). Gibt die Prozesse zurück (zum Warten)."""
        with self.lock:
            prozesse = []
            for t in list(self.tiles.values()):
                if t.art == "app" and t.app == kennung:
                    if t.win is not None:
                        self.comp.close(t.win)
                    t.proc.stop(polite=2.0)
                    prozesse.append(t.proc)
                    self._remove_tile(t, schrumpfen=True)     # App entfernt: wie geschlossen (3zj)
            if prozesse:
                self._bump()
            return prozesse

    def app_neu_starten(self, kennung):
        """Nach Zurücksetzen oder Update: offene Kachel der App am selben Platz mit der jetzt aktuellen Version.
        Der neue Prozess startet erst, wenn der alte beendet ist (_on_process_exit) – nie zwei auf einem
        Datenordner. Gibt die Zahl der betroffenen Kacheln zurück."""
        with self.lock:
            n = 0
            for t in self.tiles.values():
                if t.art == "app" and t.app == kennung and t.proc is not None and not t.neustart:
                    t.neustart = True
                    if t.win is not None:
                        self.comp.close(t.win)
                    t.win = t.applied = None         # das alte Fenster nicht mehr anfassen (_alles_neu_starten)
                    t.proc.stop(polite=2.0)
                    n += 1
            return n

    def web_neu_starten(self):
        """„Alle Anmeldungen entfernen“ (H6): jede Web-Kachel am selben Platz neu, mit ihrer aktuellen Adresse und
        abgemeldet (Cookies leben auch im Prozess). Wie bei app_neu_starten startet der neue Prozess erst, wenn der
        alte samt Kindern beendet ist (_on_process_exit): Bis dahin hat er den Ordner seiner Website freigegeben, und
        webprofil hat ihn verworfen. -> Zahl der Kacheln."""
        with self.lock:
            n = 0
            for t in self.tiles.values():
                if t.art == "web" and t.proc is not None and not t.neustart:
                    t.neustart = True
                    t.url = t.current_url or t.url
                    if t.win is not None:
                        self.comp.close(t.win)
                    t.win = t.applied = None         # das alte Fenster nicht mehr anfassen (_alles_neu_starten)
                    t.proc.stop(polite=2.0)
                    n += 1
            return n

    def abmelden(self):
        """Abmelden (H6, konto.Konto): erst die Sperr-Seite zeigen, dann alle Kacheln schließen (höflich über den
        Compositor, nach 2 s SIGTERM). Leisten, Suche und Sperr-Seite bleiben; nach dem Entsperren lädt zuletzt.py die
        Kacheln wieder. -> Prozesse der Kacheln (zum Warten, bevor der Speicher zugeht)."""
        with self.lock:
            if self.sperre_url is None:
                raise ApiError(501, "not_available", "Sperrbildschirm nicht verfügbar")
            self.sperren(grund="abmelden")
            prozesse = []
            for t in list(self.tiles.values()):
                t.neustart = False
                if t.win is not None:
                    self.comp.close(t.win)
                if t.proc is not None:
                    t.proc.stop(polite=2.0)
                    prozesse.append(t.proc)
                self._remove_tile(t, refocus=False)
            self.focused_tile = None
            self.seite = {n: 0 for n in self._output_names()}
            self._bump()
            log.info("Abmelden: %d Kacheln geschlossen", len(prozesse))
            return prozesse

    def active_tile(self):
        """Die fokussierte Kachel (für Befehle ohne Kachel-Parameter)."""
        with self.lock:
            t = self.tiles.get(self.focused_tile)
            if t is None:
                raise ApiError(409, "no_tile", "Kein Fenster aktiv")
            return dict({"id": t.id, "art": t.art, "url": t.url, "current_url": t.current_url,
                         "output": t.output, "slot": self._eff(t)}, **self._app_felder(t))

    def slot_count_on(self, output=None):
        with self.lock:
            return L.slot_count(self._layout(self._resolve_output(output)))

    def close_tile(self, tid):
        with self.lock:
            t = self._get_tile(tid)
            self._kachel_schliessen(t)
            self._bump()
            return {"closed": t.id}

    def focus_tile(self, tid):
        with self.lock:
            t = self._get_tile(tid)
            self._focus(t)
            self._bump()
            return {"focused": t.id}

    def cycle_tab(self, tid):
        """Früher: nächster Reiter im Feld. Heute: nächster Desktop der Ausgabe dieser Kachel."""
        with self.lock:
            t = self._get_tile(tid)
            return self.seite_wechseln(t.output, schritt=1)

    def seite_wechseln(self, output=None, schritt=1, nummer=None):
        """Anderen Desktop zeigen: schritt +1/-1 (ringsum) oder nummer (1 = erster).
        Die erste Kachel des Desktops bekommt den Fokus."""
        with self.lock:
            name = self._resolve_output(output)
            self._ordnen(name)
            _place, teile, seite = self._plan(name)
            if nummer is not None:
                if not isinstance(nummer, int) or isinstance(nummer, bool) or not 1 <= nummer <= len(teile):
                    raise bad_request("bad_page", "Desktop muss 1..%d sein" % len(teile))
                neu = nummer - 1
            else:
                neu = (seite + schritt) % len(teile)
            self.seite[name] = neu
            reihe = self._reihe(name)
            positionen = teile[neu][1]
            if positionen:
                self._focus(reihe[positionen[0]])     # Index in der Reihenfolge
            else:
                self._apply(name)
            self._bump()
            return {"output": name, "seite": neu + 1, "seiten": len(teile)}

    def set_layout(self, output, layout, _allein=False):
        with self.lock:
            name = self._resolve_output(output)
            if not L.gilt(layout):
                raise bad_request("bad_layout", "Layout muss eines von %s sein" % ", ".join(L.namen()))
            if self.anpassen is not None and self.anpassen["ausgabe"] == name:
                self._anpassen_ende(anwenden=False)      # anderes Layout gewählt: Entwurf verwerfen
            if not _allein:
                self._vor_allein.pop(name, None)         # selbst gewählt: Super+F schaltet nicht mehr zurück
            self.layouts[name] = layout
            ft = self.tiles.get(self.focused_tile)
            if ft is not None and ft.output == name:
                self._focus(ft)              # Desktop mit der aktiven Kachel bleibt sichtbar
            else:
                self.seite[name] = 0
                self._apply(name)
                if ft is not None:
                    self._focus(ft)
            self._bump()
            return {"output": name, "layout": layout}

    def layouts_geaendert(self):
        """Ein eigenes Layout wurde angelegt oder geändert: alle Ausgaben neu anordnen."""
        with self.lock:
            if self.shutting_down:
                return
            self._apply_all()
            self._bump()

    def layout_entfernen(self, name):
        """Eigenes Layout löschen; Ausgaben, die es nutzen, bekommen die Aufteilung, die für ihre Fenster genau passt
        (L.passend, seit 22.12.; die Fenster ziehen um wie beim Wachsen), bei mehr als neun Hälften (bis 21.12.: immer
        Hälften). Rückgabe: diese Ausgaben."""
        with self.lock:
            betroffen = sorted(o for o, lay in self.layouts.items() if lay == name)
            if self.anpassen is not None and self.anpassen["vorher"] == name:
                self._anpassen_ende(anwenden=False)
            for o in betroffen:
                self._ordnen(o)
                reihe = self._reihe(o)
                try:
                    flaeche = self._area(self._get_output(o))
                except ApiError:
                    flaeche = None
                neu = L.passend(len(reihe), flaeche, self.gap)
                if neu is not None and len(reihe) <= L.slot_count(name):
                    felder = L.umziehen(name, neu, [t.slot for t in reihe])
                    for t in reihe:
                        t.slot = felder[t.slot]
                self.layouts[o] = neu or "halves"
            L.entfernen(name)
            if not self.shutting_down:
                self._apply_all()
                self._bump()
            return betroffen

    def fokus_wechseln(self, schritt=1):
        """Alt+Tab: Fokus auf die nächste (schritt 1) oder vorige (-1) Kachel, ringsum. Reihenfolge: Bildschirme
        nacheinander, darin die Felder der Desktops nacheinander. Der Desktop der neuen Kachel wird sichtbar."""
        with self.lock:
            reihe = []
            for name in self._output_names():
                self._ordnen(name)
                reihe += self._reihe(name)
            if not reihe:
                raise ApiError(409, "no_tile", "Kein Fenster offen")
            ids = [t.id for t in reihe]
            i = ids.index(self.focused_tile) if self.focused_tile in ids else (-1 if schritt > 0 else 0)
            t = reihe[(i + schritt) % len(reihe)]
            self._focus(t)
            self._bump()
            return {"focused": t.id, "output": t.output, "slot": self._eff(t)}

    def allein(self):
        """Super+F: die aktive Kachel allein zeigen (Layout Voll); noch einmal: die vorige Aufteilung zurück.
        Wer dazwischen selbst ein Layout wählt, bekommt beim nächsten Mal wieder "allein"."""
        with self.lock:
            t = self.tiles.get(self.focused_tile)
            if t is None:
                raise ApiError(409, "no_tile", "Kein Fenster aktiv")
            name = t.output
            vorher = self._vor_allein.pop(name, None)
            if self.layouts[name] == "full":
                if vorher is None or not L.gilt(vorher):
                    return {"output": name, "layout": "full", "allein": True}
                res = self.set_layout(name, vorher, _allein=True)
                res["allein"] = False
                return res
            self._vor_allein[name] = self.layouts[name]
            res = self.set_layout(name, "full", _allein=True)
            res["allein"] = True
            return res

    def move_tile(self, tid, output=None, slot=None, direction=None):
        with self.lock:
            t = self._get_tile(tid)
            old = t.output
            self._ordnen(old)
            if direction is not None:
                if direction not in DIRECTIONS:
                    raise bad_request("bad_direction", "Richtung muss eines von %s sein" % ", ".join(DIRECTIONS))
                names = self._output_names()
                if direction == "other-output":
                    target = names[(names.index(old) + 1) % len(names)] if len(names) > 1 else old
                    pos = ANS_ENDE if target != old else t.slot
                elif direction in ("up", "down"):
                    # Ins Feld direkt darüber bzw. darunter auf demselben Desktop (10.12., PLAN.md 3t); eine Kachel
                    # dort tauscht den Platz. Ohne Feld in dieser Richtung bleibt alles, wie es ist.
                    place, teile, _seite = self._plan(old)
                    p = place[t.id]
                    lay, positionen = teile[p.seite]
                    feld = L.nachbar(lay, p.slot, "oben" if direction == "up" else "unten")
                    target, pos = old, t.slot
                    if feld is not None:
                        pos = feld if len(teile) == 1 else self._reihe(old)[positionen[feld]].slot
                else:
                    schritt = 1 if direction == "next" else -1
                    n = L.slot_count(self._layout(old))
                    if len(self._tiles_on(old)) > n:
                        # Mehrere Desktops: mit der Nachbarkachel in der Reihenfolge tauschen (ringsum)
                        target, pos = old, (t.slot + schritt) % len(self._tiles_on(old))
                    elif 0 <= t.slot + schritt < n or len(names) == 1:
                        # Ein Desktop: ins Nachbarfeld (auch ein freies), ringsum
                        target, pos = old, (t.slot + schritt) % n
                    else:
                        # Am Rand: erstes bzw. letztes Feld des sichtbaren Desktops der nächsten Ausgabe
                        target = names[(names.index(old) + schritt) % len(names)]
                        _p, teile, seite = self._plan(target)
                        feld = 0 if schritt > 0 else L.slot_count(teile[seite][0]) - 1
                        pos = self._feld_pos(target, feld)
            else:
                target = self._resolve_output(output if output is not None else t.output)
                pos = ANS_ENDE if slot is None else self._feld_pos(target, slot)
            if target != old and pos == ANS_ENDE:
                self._wachsen(target)        # dort eins mehr: Ist kein Feld frei, wächst seine Ansicht (3zj)
            u = self._setze(t, target, pos)
            if target != old and u is None:
                self._schrumpfen(old)        # auf dem anderen Bildschirm: hier eins weniger (3zj)
            self._apply(old)
            self._focus(t)
            self._bump()
            return {"id": t.id, "output": target, "slot": self._eff(t)}

    # ------------------------------------------------------------------
    # Aufteilung anpassen (Schritt 9): Teilungen ziehen, als eigenes Layout speichern
    # ------------------------------------------------------------------
    def _vorschlag(self, vorher):
        """Name zum Speichern: das angepasste eigene Layout selbst, sonst das erste freie "Eigene-N"."""
        if vorher in L.eigene():
            return vorher
        n = 1
        while L.bekannt("Eigene-%d" % n):
            n += 1
        return "Eigene-%d" % n

    def _anpassen_antwort(self):
        a = self.anpassen
        rects = L.felder(L.ENTWURF)
        return {"ausgabe": a["ausgabe"], "vorher": a["vorher"], "stand": a["stand"], "raster": L.FEIN,
                "felder": [list(r) for r in rects], "vorschlag": self._vorschlag(a["vorher"]),
                "teilungen": [{"nr": i + 1, "achse": t.achse, "lage": t.pos, "von": t.von, "bis": t.bis}
                              for i, t in enumerate(L.teilungen(rects, L.FEIN))]}

    def _anpassen_ende(self, anwenden=True):
        """Anpassen beenden und den Entwurf verwerfen (Aufrufer hält das Lock)."""
        a = self.anpassen
        if a is None:
            return
        self.anpassen = None
        self._griffe_merk = None
        L.entwurf_weg()
        if anwenden and not self.shutting_down:
            self._apply(a["ausgabe"])

    def aufteilung_anpassen(self, output=None):
        """Aufteilung eines Bildschirms anpassen: Entwurf im feinen Raster (48 × 48) anlegen; die System-Ebene
        zeigt Griffe an den Teilungen. Ende mit aufteilung_speichern oder aufteilung_abbrechen."""
        with self.lock:
            self._nicht_gesperrt()
            name = self._resolve_output(output)
            a = self.anpassen
            if a is not None and a["ausgabe"] == name:
                return self._anpassen_antwort()
            lay = self.layouts[name]
            fein = L.verfeinern(L.felder(lay), L.raster_von(lay))
            if not L.teilungen(fein, L.FEIN):
                raise ApiError(409, "nothing_to_adjust", "Diese Aufteilung hat keine Teilung zum Ziehen")
            self._anpassen_ende()                     # lief auf einem anderen Bildschirm: dort verwerfen
            L.entwurf_setzen(fein)
            self.anpassen = {"ausgabe": name, "vorher": lay, "stand": 1}
            # Den Desktop mit der Aufteilung zeigen (Rest-Desktops sind Einzelansichten ohne Teilung)
            self._ordnen(name)
            _place, teile, seite = self._plan(name)
            if teile[seite][0] != L.ENTWURF:
                self.seite[name] = 0
                erste = teile[0][1]
                ft = self.tiles.get(self.focused_tile)
                if erste and ft is not None and ft.output == name:
                    self._focus(self._reihe(name)[erste[0]])
            self._apply(name)
            self._bump()
            log.info("Aufteilung anpassen: %s (%s)", name, lay)
            return self._anpassen_antwort()

    def aufteilung_verschieben(self, nr, lage, stand=None, ausgabe=None):
        """Teilung nr (0-basiert wie layout.teilungen) des Entwurfs auf lage (feines Raster) schieben, begrenzt auf
        ihren Spielraum. stand (von der Ebene): passt er nicht mehr, ist die Meldung veraltet – nichts tun."""
        with self.lock:
            a = self.anpassen
            if a is None or (ausgabe is not None and ausgabe != a["ausgabe"]):
                raise ApiError(409, "not_adjusting", "Gerade wird keine Aufteilung angepasst")
            if stand is not None and stand != a["stand"]:
                return dict(self._anpassen_antwort(), veraltet=True)
            try:
                neu, echt = L.verschiebe(L.felder(L.ENTWURF), L.FEIN, nr, lage)
            except L.LayoutFehler as e:
                raise bad_request("bad_divider", str(e))
            if neu != L.felder(L.ENTWURF):
                L.entwurf_setzen(neu)
                a["stand"] += 1
                self._apply(a["ausgabe"])
            self._bump()                               # auch unverändert: die Ebene zeichnet den Griff zurück
            return dict(self._anpassen_antwort(), lage=echt)

    def aufteilung_speichern(self, name=None):
        """Entwurf als eigenes Layout speichern und auf dem Bildschirm setzen. Liegt er auf dem 12er-Raster, im
        einfachen Format, sonst im feinen. Ohne Namen: das angepasste eigene Layout bzw. "Eigene-N"."""
        with self.lock:
            a = self.anpassen
            if a is None:
                raise ApiError(409, "not_adjusting", "Gerade wird keine Aufteilung angepasst")
            if self.eigene_layouts is None:
                raise ApiError(501, "not_available", "Eigene Layouts nicht verfügbar")
            if not name:
                name = self._vorschlag(a["vorher"])
            raster, rects = L.kuerzen(L.felder(L.ENTWURF), L.FEIN)
            r = self.eigene_layouts.speichern(name, rects, raster)   # prüft Name und Felder, schreibt layouts.json
            ausgabe = a["ausgabe"]
            self._anpassen_ende(anwenden=False)
            self.layouts[ausgabe] = name
            self._apply(ausgabe)
            self._bump()
            log.info("Aufteilung gespeichert: %s auf %s (Raster %d)", name, ausgabe, raster)
            return dict(r, ausgabe=ausgabe)

    def aufteilung_abbrechen(self):
        """Anpassen beenden, ohne zu speichern: der Bildschirm zeigt wieder das Layout davor."""
        with self.lock:
            a = self.anpassen
            if a is None:
                return {"abgebrochen": False}
            self._anpassen_ende()
            self._bump()
            return {"abgebrochen": True, "ausgabe": a["ausgabe"], "layout": a["vorher"]}

    def on_shortcut(self, args):
        """Tastenkürzel (Ereignis-Thread des Compositors): weiter an tastenkuerzel, das in eigenem Thread ausführt."""
        f = self.tastenkuerzel
        if f is not None:
            f(args)

    def on_drag_start(self):
        """Alt + linke Taste über einer Kachel: die Ebene fängt den Zeiger bis zum Loslassen."""
        with self.lock:
            if self.ebene is not None and not self.shutting_down and not self.gesperrt:
                self.ebene.fangen()

    def _seiten_layout(self, name):
        """Layout des sichtbaren Desktops (Rest-Desktops: "full")."""
        _place, teile, seite = self._plan(name)
        return teile[seite][0]

    def _feld_bei(self, name, x, y):
        o = self._get_output(name)
        felder = L.slot_rects(self._seiten_layout(name), self._area(o), self.gap)
        best, bd = None, None
        for i, r in enumerate(felder):
            dx = max(r.x - x, 0, x - (r.x + r.w - 1))
            dy = max(r.y - y, 0, y - (r.y + r.h - 1))
            if bd is None or dx * dx + dy * dy < bd:
                best, bd = i, dx * dx + dy * dy
        return best

    def drop_tile(self, von_output, vx, vy, nach_output, nx, ny):
        """Ablegen nach Alt+Ziehen (Ausgabe-Koordinaten). Die Kachel unter dem Startpunkt kommt ins
        Feld unter dem Zielpunkt; die dort sichtbare Kachel tauscht den Platz mit ihr."""
        with self.lock:
            if self.gesperrt:
                return {"moved": False, "grund": "gesperrt"}
            src_o = self._get_output(von_output)
            dst_o = self._get_output(nach_output)
            gx, gy = vx + src_o.x, vy + src_o.y
            t = None
            for k in self.tiles.values():
                if k.output == von_output and k.applied and k.applied[1] is True:   # nicht unsichtbar wartend
                    x, y, w, h = k.applied[0]
                    if x <= gx < x + w and y <= gy < y + h:
                        t = k
            if t is None:
                return {"moved": False, "grund": "keine Kachel am Startpunkt"}
            return self._ablegen(t, nach_output, self._feld_bei(nach_output, nx + dst_o.x, ny + dst_o.y))

    def _ablegen(self, t, nach_output, ziel):
        """Kachel t ins Feld ziel des sichtbaren Desktops von nach_output (Alt+Ziehen, Griff, Kopfleiste); die dort
        sichtbare Kachel tauscht den Platz mit ihr. Aufrufer hält das Lock."""
        alt_out, alt_feld = t.output, self._eff(t)
        if (nach_output, ziel) == (alt_out, alt_feld):
            self._focus(t)
            self._bump()
            return {"moved": False, "grund": "gleiches Feld", "id": t.id}
        # Tausch: die Kachel im Zielfeld (sichtbarer Desktop) geht auf den alten Platz
        u = self._setze(t, nach_output, self._feld_pos(nach_output, ziel))
        if nach_output != alt_out and u is None:
            self._schrumpfen(alt_out)        # auf den anderen Bildschirm gezogen: hier eins weniger (3zj)
        self._apply(alt_out)
        self._focus(t)
        self._bump()
        log.info("Kachel %s gezogen: %s/%d -> %s/%d%s", t.id, alt_out, alt_feld, nach_output, ziel,
                 (" (Tausch mit %s)" % u.id) if u else "")
        return {"moved": True, "id": t.id, "output": nach_output, "slot": ziel, "getauscht": u.id if u else None}

    def tauschen(self, tid, mit):
        """Leiste (8.12. abends): ein Fenster in ihrer Liste auf ein anderes gezogen. Beide tauschen die Plätze,
        auch über Desktops und Bildschirme hinweg. Die gezogene Kachel bekommt den Fokus (wie nach Alt+Ziehen), ihr
        Desktop wird sichtbar."""
        with self.lock:
            t, u = self._get_tile(tid), self._get_tile(mit)
            if t is u:
                raise bad_request("bad_params", "Zum Tauschen zwei verschiedene Fenster angeben")
            alt = t.output
            self._ordnen(alt)
            if u.output != alt:
                self._ordnen(u.output)
            self._setze(t, u.output, u.slot)
            self._apply(alt)
            self._focus(t)
            self._bump()
            log.info("Kachel %s mit %s getauscht", t.id, u.id)
            return {"id": t.id, "mit": u.id, "output": t.output, "slot": self._eff(t)}

    # --- Datei aus Dateien auf eine andere Kachel ziehen (Vorschlag 5, ablegen.py) ------------------------
    def _ablage_daten(self):
        """(Fläche der Dateien-Seite, sichtbare Kacheln, freie Felder, verdeckt, Seiten), alles global, für
        ablegen.ziel. Seiten: Kacheln, deren Seite Dateien nimmt (Web und Apps mit unserem cog ab Patch 0025 und
        Upload-Ordner). None ohne sichtbare Dateien-Kachel, gesperrt oder während der Einrichtung."""
        if self.gesperrt or self._vorhang_zu():
            return None
        quelle, kacheln, seiten = None, [], set()
        for t in self.tiles.values():
            if t.win is None or not t.applied or t.applied[1] is not True:    # versteckt oder unsichtbar wartend
                continue
            r = tuple(t.applied[0])
            if t.art == "dateien":
                cw, ch = self.comp.inhalt(r, frame=self.rahmen)
                quelle = (r[0] + (r[2] - cw) // 2, r[1] + (r[3] - ch) // 2, cw, ch)
            if self._zz_seite(t) and getattr(t.proc, "dateiwahl_ordner", None):
                seiten.add(t.id)
            kacheln.append((t.id, t.art, r))
        if quelle is None:
            return None
        freie = [(o.name, feld, tuple(r)) for o in self.outputs for feld, r in self._plus_felder(o.name)]
        verdeckt = [tuple(self._suche_lage)] if self._suche_offen() and self._suche_lage else []
        return quelle, kacheln, freie, verdeckt, seiten

    def _ablage_ziel(self, x, y, typ, notiz_passt):
        d = self._ablage_daten()
        if d is None:
            return None
        px, py = AB.punkt(d[0], x, y)
        return AB.ziel(px, py, d[1], d[2], typ, notiz_passt, d[3], seiten=d[4])

    def _ablage_setzen(self, z, frist=ABLAGE_S):
        """Ziel unter dem Zeiger merken; die Ebene zeichnet nur neu, wenn es sich ändert. Ohne neue Meldung endet die
        Hervorhebung (und eine Datei über einer Seite: _datei_ueber) nach frist Sekunden."""
        if not AB.gleich(z, self._ablage):
            self._ablage = z
            self._ebene_senden()
        self._ablage_bis = time.monotonic() + frist
        if (z is not None or self._datei_ueber is not None) and self._ablage_timer is None and \
                not self.shutting_down:
            self._ablage_timer_starten(frist)

    def _ablage_timer_starten(self, sekunden):
        timer = threading.Timer(sekunden, self._ablage_ablauf)
        timer.daemon = True
        timer.start()
        self._ablage_timer = timer

    def _ablage_ablauf(self):
        """Timer: Kam ABLAGE_S lang keine Meldung der Dateien-Seite, endet die Hervorhebung."""
        with self.lock:
            self._ablage_timer = None
            if (self._ablage is None and self._datei_ueber is None) or self.shutting_down:
                return
            rest = self._ablage_bis - time.monotonic()
            if rest > 0:
                self._ablage_timer_starten(rest + 0.05)
                return
            self._ablage = None
            self._datei_ueber_ende()
            self._ebene_senden()

    def datei_ziehen(self, x, y, typ, notiz_passt, ende=False, name=None):
        """datei.ziehen: Lage des Zeigers beim Ziehen einer Datei aus Dateien (x, y in Zehntausendsteln der Fläche
        der Dateien-Seite). Bestimmt das Ziel und lässt die Ebene es hervorheben. ende: Ziehen vorbei (zurück über
        Dateien, abgebrochen). Über einer Seite (Web, App) fragt der Kern sie (dragover mit einer Datei vom Typ aus
        name) und hebt sie erst hervor, wenn sie die Datei nimmt. Rückgabe: {"ziel": "ansicht" | "notizen" | "feld" |
        "seite" | None}."""
        with self.lock:
            z = None if ende else self._ablage_ziel(x, y, typ, notiz_passt)
            if z is not None and z["art"] == "seite":
                return {"ziel": self._datei_ueber_seite(z, name)}
            self._datei_ueber_ende()
            self._ablage_setzen(z)
            return {"ziel": z["art"] if z else None}

    def _datei_ueber_seite(self, z, name):
        """Datei aus Dateien über der Seite einer Kachel (Aufrufer hält das Lock): "ueber" an sie; hervorgehoben,
        sobald sie die Datei nimmt (_zz_antwort). -> "seite" oder None."""
        t = self.tiles.get(z["id"])
        lage = self._zz_lage(t, *z["punkt"]) if t is not None else None
        d = self._datei_ueber
        if d is not None and (lage is None or d["proc"] is not t.proc):
            self._datei_ueber_ende()
            d = None
        if lage is None:
            self._ablage_setzen(None)
            return None
        n = self._zz_naechste()
        if d is None:       # ältere Antworten der Seite (aus einem früheren Ziehen) zählen nicht
            d = self._datei_ueber = {"id": t.id, "proc": t.proc, "ok": False, "ab": n, "beantwortet": 0}
        d["gesendet"] = n
        t.proc.ziehen_senden(Z.zeile_ueber(n, lage[0], lage[1], [Z.datei_typ(name)]))
        self._ablage_setzen(self._zz_rahmen(t) if d["ok"] else None)
        return "seite" if d["ok"] else None

    def _datei_ueber_ende(self):
        """Die Datei aus Dateien ist nicht mehr über der Seite: "weg" an sie."""
        d, self._datei_ueber = self._datei_ueber, None
        if d is not None:
            d["proc"].ziehen_senden(Z.ZEILE_WEG)

    def datei_ablegen(self, x, y, ordner, name, typ, notiz_passt, bereitstellen=None):
        """datei.ablegen: Loslassen außerhalb der Dateien-Kachel (Ordner, Name und Typ schon geprüft). Über einer
        Ansicht: Eine neue Ansicht mit dieser Datei ersetzt sie (zeigt sie die Datei schon, kommt sie nur nach vorn).
        Über einem freien Feld: dort eine Ansicht. Über Notizen: Notizen kommt nach vorn, den Text fügt der Aufrufer
        ein (commands). Über einer Seite (Web, App, cog ab Patch 0025): bereitstellen(Upload-Ordner) legt die Datei in
        den Upload-Ordner der Kachel (außerhalb des Locks) und gibt ihren Pfad zurück; die Seite bekommt sie wie beim
        Ablegen im Browser (drop mit dataTransfer.files), wenn sie sie nimmt, und dann den Fokus (_zz_antwort). Sonst
        nichts. Rückgabe: {"abgelegt": Art des Ziels oder None, ...}."""
        with self.lock:
            z = self._ablage_ziel(x, y, typ, notiz_passt)
            self._ablage_setzen(None)
            if z is None or z["art"] != "seite":
                self._datei_ueber_ende()
                return self._datei_ablegen_hier(z, ordner, name, typ)
            t = self.tiles.get(z["id"])
            lage = self._zz_lage(t, *z["punkt"]) if t is not None else None
            d, self._datei_ueber = self._datei_ueber, None
            if d is not None and (lage is None or d["proc"] is not t.proc):
                d["proc"].ziehen_senden(Z.ZEILE_WEG)
                d = None
            upload = getattr(t.proc, "dateiwahl_ordner", None) if lage is not None else None
            if not upload or bereitstellen is None or (d is not None and self._zz_nimmt_nicht(d)):
                # Wie im Browser: Sagte die Seite zur letzten Lage schon, dass sie die Datei nicht nimmt, wird nicht
                # abgelegt, und die Datei kommt nicht in ihren Upload-Ordner
                if d is not None:
                    t.proc.ziehen_senden(Z.ZEILE_WEG)
                return {"abgelegt": None}
            proc = t.proc
        try:
            pfad = bereitstellen(upload)
        except Exception:
            if d is not None:
                proc.ziehen_senden(Z.ZEILE_WEG)
            raise
        with self.lock:
            if self.tiles.get(t.id) is not t or t.proc is not proc:
                return {"abgelegt": None}
            n = self._zz_naechste()
            if not proc.ziehen_senden(Z.zeile_fallen(n, lage[0], lage[1], {}, [pfad])):
                return {"abgelegt": None}
            self._zz_warten(n, t, None)
            log.info("Datei aus Dateien auf die Seite von Kachel %s gezogen (%s)", t.id, typ)
            return {"abgelegt": "seite", "id": t.id}

    def _datei_ablegen_hier(self, z, ordner, name, typ):
        """datei_ablegen über einer Ansicht, Notizen oder einem freien Feld (Aufrufer hält das Lock)."""
        if z is None:
            return {"abgelegt": None}
        info = {"id": secrets.token_urlsafe(16), "ordner": ordner, "name": name, "typ": typ}
        if z["art"] == "notizen":
            t = self.tiles[z["id"]]
            self._focus(t)
            self._bump()
            return {"abgelegt": "notizen", "id": t.id}
        if z["art"] == "feld":
            res = self.open_tile(None, z["ausgabe"], slot=z["feld"], art=ANSICHT, ansicht=info)
        else:
            alt = self.tiles[z["id"]]
            if (alt.ansicht["ordner"], alt.ansicht["name"]) == (ordner, name):
                self._focus(alt)
                self._bump()
                return {"abgelegt": "ansicht", "id": alt.id, "schon_offen": True}
            res = self.open_tile(None, art=ANSICHT, ansicht=info, ersetze=alt)
        log.info("Datei aus Dateien abgelegt: %s -> %s (Kachel %s)", typ, z["art"], res["id"])
        return dict(res, abgelegt=z["art"])

    # --- Ziehen und Ablegen über Kacheln hinweg (PLAN.md 3zk, cog ab Patch 0025, ziehen.py) -----------------------
    # cog meldet ein Ziehen aus einer Seite, sobald der Zeiger ihre Ansicht verlässt ("start" mit den Daten, schon
    # bereinigt), dann jede Lage. Ziel ist die Web- oder App-Kachel darunter (nie die Quelle, nichts unter der offenen
    # Suche): Sie bekommt "ueber" (die Seite sieht dragenter und dragover) und antwortet, ob sie es nimmt; dann hebt die
    # Ebene sie hervor, und die Quelle zeigt den Zeiger mit „+“ ("ziel 1"). Notizen nimmt Text. Loslassen: "fallen" an
    # das Ziel, dessen Antwort ("gefallen") geht als "fertig" an die Quelle, und das Ziel bekommt den Fokus.
    def _zz_seite(self, t):
        """Nimmt die Kachel Gezogenes über ihre Seite (Web, App, cog ab Patch 0025 mit Kanal)?"""
        return t is not None and t.art in ("web", "app") and getattr(t.proc, "on_ziehen", None) is not None and \
            not getattr(t.proc, "stopping", False)

    def _zz_inhalt(self, t):
        """(x, y, w, h) der Ansicht von t, global (wie _ablage_daten)."""
        r = tuple(t.applied[0])
        cw, ch = self.comp.inhalt(r, frame=self.rahmen)
        return r[0] + (r[2] - cw) // 2, r[1] + (r[3] - ch) // 2, cw, ch

    def _zz_sichtbar(self, t):
        return t is not None and t.win is not None and bool(t.applied) and t.applied[1] is True

    def _zz_lage(self, t, gx, gy):
        """Globaler Punkt -> (x, y) in der Ansicht von t, None außerhalb oder wenn t nicht sichtbar ist."""
        if not self._zz_sichtbar(t):
            return None
        ox, oy, cw, ch = self._zz_inhalt(t)
        x, y = gx - ox, gy - oy
        return (x, y) if 0 <= x < cw and 0 <= y < ch else None

    def _zz_rahmen(self, t):
        """Hervorhebung einer Kachel, deren Seite nimmt, was gezogen wird (die Ebene zeichnet "ablage")."""
        return {"art": "seite", "id": t.id, "rect": tuple(t.applied[0])}

    def _zz_naechste(self):
        self._zz_nr = self._zz_nr % Z.N_MAX + 1
        return self._zz_nr

    @staticmethod
    def _zz_nimmt_nicht(f):
        """Hat das Ziel auf die letzte Anfrage ("ueber") geantwortet, dass es nicht nimmt (f: _zug oder _datei_ueber)?
        Steht die Antwort noch aus, entscheidet die Seite beim Ablegen selbst."""
        return f["beantwortet"] == f["gesendet"] and not f["ok"]

    def _zz_ziel(self, quelle, x, y, notiz):
        """Ziel unter (x, y) in der Ansicht der Quelle: ("seite", Kachel, x, y in ihrer Ansicht), ("notizen", Kachel)
        (nur mit notiz: Text, der in Notizen passt) oder None. Nie die Quelle, nichts unter der offenen Suche, nichts
        gesperrt oder während der Einrichtung."""
        if self._vorhang_zu() or self.shutting_down or not self._zz_sichtbar(quelle):
            return None
        ox, oy, _cw, _ch = self._zz_inhalt(quelle)
        gx, gy = ox + x, oy + y
        if self._suche_offen() and self._suche_lage and AB.drin(tuple(self._suche_lage), gx, gy):
            return None
        for u in self.tiles.values():
            if not self._zz_sichtbar(u) or not AB.drin(tuple(u.applied[0]), gx, gy):
                continue
            if u is quelle:
                return None
            if self._zz_seite(u):
                lage = self._zz_lage(u, gx, gy)
                return ("seite", u) + lage if lage is not None else None
            if notiz and u.art == "notizen":
                return ("notizen", u)
            return None
        return None

    def _on_ziehen(self, proc, ereignis):
        """Meldung von cog zum Ziehen und Ablegen (Patch 0025, Thread des Lesers): Ereignisse aus ziehen.parse_zeile,
        ("zu",), wenn der Kanal zu ist (cog beendet)."""
        with self.lock:
            art = ereignis[0]
            if art == "zu":
                self._zz_zu(proc)
                return
            if art in ("ueber-antwort", "gefallen"):
                self._zz_antwort(proc, art, ereignis[1], ereignis[2])
                return
            t = next((k for k in self.tiles.values() if k.proc is proc), None)
            if art == "start":
                self._zug_vorbei()
                if t is None or getattr(proc, "stopping", False) or self.shutting_down or self._vorhang_zu() or \
                        t.art not in ("web", "app"):
                    return
                daten = ereignis[2]
                self._zug = {"id": t.id, "proc": proc, "art": ereignis[1], "daten": daten, "typen": Z.typen(daten),
                             "ziel": None, "ok": False, "gemeldet": False, "ab": 0, "gesendet": 0, "beantwortet": 0}
                log.info("Ziehen aus Kachel %s: %s (%s)", t.id, ereignis[1], ", ".join(Z.typen(daten)) or "leer")
                return
            z = self._zug
            if z is None or z["proc"] is not proc:
                if art == "ende":
                    proc.ziehen_senden(Z.zeile_fertig(False))       # niemand sonst antwortet
                return
            if art == "lage":
                self._zug_ziel(self._zug_ziel_bei(t, ereignis[1], ereignis[2]))
            elif art == "ende":
                self._zug_ende(t, ereignis[1], ereignis[2])
            elif art == "drinnen":
                self._zug_ziel(None)
            else:                                                   # abbruch, vorbei
                self._zug_vorbei()

    def _zug_ziel_bei(self, t, x, y):
        z = self._zug
        if not z["typen"]:
            return None
        return self._zz_ziel(t, x, y, Z.notiz_text(z["daten"]) is not None and self.notiz_einfuegen is not None)

    def _zug_ziel(self, ziel):
        """Das Ziel unter dem Zeiger beim Ziehen aus einer Seite ist ziel (aus _zz_ziel): beim Wechsel "weg" an das
        alte, "ueber" an eine Seite (sie antwortet), Notizen nimmt Text gleich."""
        z = self._zug
        alt = z["ziel"]
        if alt is not None and (ziel is None or alt["proc"] is not ziel[1].proc or alt["id"] != ziel[1].id):
            if alt["art"] == "seite":
                alt["proc"].ziehen_senden(Z.ZEILE_WEG)
            z["ziel"] = None
            self._zug_ok(False)
        if ziel is None:
            return
        u = ziel[1]
        neu = z["ziel"] is None
        if neu:
            z["ziel"] = {"art": ziel[0], "id": u.id, "proc": u.proc}
        if ziel[0] == "notizen":
            self._zug_ok(True)
            return
        n = self._zz_naechste()
        if neu:                         # ältere Antworten der Seite (aus einem früheren Ziehen) zählen nicht
            z["ab"], z["beantwortet"] = n, 0
        z["gesendet"] = n
        u.proc.ziehen_senden(Z.zeile_ueber(n, ziel[2], ziel[3], z["typen"]))

    def _zug_ok(self, ok):
        """Nimmt das Ziel, was gezogen wird? Bei einer Änderung "ziel" an die Quelle und die Hervorhebung."""
        z = self._zug
        if z["ok"] == ok and z["gemeldet"]:
            return
        war = z["ok"]
        z["ok"], z["gemeldet"] = ok, True
        if ok != war:
            z["proc"].ziehen_senden(Z.zeile_ziel(ok))
        u = self.tiles.get(z["ziel"]["id"]) if ok and z["ziel"] is not None else None
        self._ablage_setzen(self._zz_rahmen(u) if u is not None and self._zz_sichtbar(u) else None,
                            frist=ZIEHEN_HALTEN_S)

    def _zug_ende(self, t, x, y):
        """Außerhalb der Quelle losgelassen: "fallen" an die Seite darunter (ihre Antwort geht als "fertig" an die
        Quelle), Text an Notizen, sonst gleich "fertig 0"."""
        z = self._zug
        ziel = self._zug_ziel_bei(t, x, y)
        alt = z["ziel"]
        self._zug = None
        if alt is not None and alt["art"] == "seite" and (ziel is None or ziel[1].proc is not alt["proc"]):
            alt["proc"].ziehen_senden(Z.ZEILE_WEG)
        if z["ok"]:
            self._ablage_setzen(None)
        if ziel is None:
            z["proc"].ziehen_senden(Z.zeile_fertig(False))
            return
        u = ziel[1]
        if ziel[0] == "seite" and alt is not None and alt["proc"] is u.proc and self._zz_nimmt_nicht(z):
            u.proc.ziehen_senden(Z.ZEILE_WEG)       # wie im Browser: Sie nimmt es nicht, also kein drop
            z["proc"].ziehen_senden(Z.zeile_fertig(False))
            return
        if ziel[0] == "notizen":
            self.notiz_einfuegen(Z.notiz_text(z["daten"]))
            z["proc"].ziehen_senden(Z.zeile_fertig(True))
            self._focus(u)
            self._bump()
            log.info("Aus Kachel %s gezogen: Text in Notizen", z["id"])
            return
        n = self._zz_naechste()
        if not u.proc.ziehen_senden(Z.zeile_fallen(n, ziel[2], ziel[3], z["daten"])):
            z["proc"].ziehen_senden(Z.zeile_fertig(False))
            return
        self._zz_warten(n, u, z["proc"])

    def _zug_vorbei(self):
        """Das Ziehen aus einer Seite ist ohne Ablegen vorbei (Esc, in der eigenen Seite abgelegt, neues Ziehen)."""
        z, self._zug = self._zug, None
        if z is None:
            return
        if z["ziel"] is not None and z["ziel"]["art"] == "seite":
            z["ziel"]["proc"].ziehen_senden(Z.ZEILE_WEG)
        if z["ok"]:
            self._ablage_setzen(None)

    def _zz_warten(self, n, u, quelle):
        """Nach "fallen" N an u: auf "gefallen" N warten, höchstens ZIEHEN_WARTEN_S (quelle: Prozess, der "fertig"
        bekommt; None aus Dateien)."""
        timer = threading.Timer(ZIEHEN_WARTEN_S, self._zz_warten_ablauf, args=(n,))
        timer.daemon = True
        self._zz_fallen[n] = {"id": u.id, "proc": u.proc, "quelle": quelle, "timer": timer}
        timer.start()

    def _zz_warten_ablauf(self, n):
        with self.lock:
            f = self._zz_fallen.pop(n, None)
            if f is not None:
                log.info("Kachel %s: keine Antwort auf das Ablegen", f["id"])
                self._zz_fertig(f, False)

    def _zz_fertig(self, f, ok):
        if f["quelle"] is not None:
            f["quelle"].ziehen_senden(Z.zeile_fertig(ok))
        u = self.tiles.get(f["id"])
        if ok and u is not None and u.proc is f["proc"] and not self._vorhang_zu() and not self.shutting_down:
            self._focus(u)
            self._bump()
        log.info("Kachel %s: abgelegt %s", f["id"], "ja" if ok else "nein")

    def _zz_antwort(self, proc, art, n, ok):
        """Antwort einer Seite als Ziel: "ueber-antwort" (nimmt sie, was über ihr ist?) oder "gefallen"."""
        if art == "gefallen":
            f = self._zz_fallen.get(n)
            if f is None or f["proc"] is not proc:
                return
            del self._zz_fallen[n]
            f["timer"].cancel()
            self._zz_fertig(f, ok)
            return
        z = self._zug
        if z is not None and z["ziel"] is not None and z["ziel"]["proc"] is proc and z["ziel"]["art"] == "seite":
            if n >= z["ab"] and n >= z["beantwortet"]:
                z["beantwortet"] = n
                self._zug_ok(ok)
            return
        d = self._datei_ueber
        if d is not None and d["proc"] is proc and n >= d["ab"] and n >= d["beantwortet"]:
            d["beantwortet"], d["ok"] = n, ok
            u = self.tiles.get(d["id"])
            self._ablage_setzen(self._zz_rahmen(u) if ok and u is not None and self._zz_sichtbar(u) else None)

    def _zz_zu(self, proc):
        """Der Kanal eines cog ist zu (beendet): Was er zog, ist vorbei; als Ziel nimmt er nichts mehr."""
        z = self._zug
        if z is not None and z["proc"] is proc:
            self._zug_vorbei()
        elif z is not None and z["ziel"] is not None and z["ziel"]["proc"] is proc:
            z["ziel"] = None
            self._zug_ok(False)
        d = self._datei_ueber
        if d is not None and d["proc"] is proc:
            self._datei_ueber = None
            self._ablage_setzen(None)
        for n, f in list(self._zz_fallen.items()):
            if f["proc"] is proc:
                del self._zz_fallen[n]
                f["timer"].cancel()
                self._zz_fertig(f, False)

    def focus_shell(self, output):
        with self.lock:
            self._nicht_gesperrt()
            name = self._resolve_output(output)
            s = self.shells.get(name)
            if s is not None and s.ebene:
                # Als Ebene: Befehl an ihr cog (Patch 0006), sie kommt über die Fenster und holt die Tastatur. Bis cog
                # die Ebene angelegt hat, wartet der Befehl in der Pipe.
                if s.proc is None or s.proc.pid is None:
                    raise ApiError(409, "shell_not_ready", "Shell noch nicht bereit")
                if self._leiste_tastatur not in (None, name):
                    self._leiste_abgeben()
                # Wie beim Fenster: Fokus auf die Leiste schließt die offene Suche
                self._close_suche(refocus=False)
                if not s.proc.leiste_befehl(True):
                    raise ApiError(409, "shell_not_ready", "Shell noch nicht bereit")
                self._leiste_tastatur = name
                if self._leiste_aus(name):
                    s.sichtbar = True     # ausgeblendete Leiste: kommt mit der Tastatur
                    self._leiste_lage(s)
                    self._bump()
                return {"output": name}
            if not s or s.win is None:
                raise ApiError(409, "shell_not_ready", "Shell noch nicht bereit")
            self._comp_fokus(s.win)
            return {"output": name}

    def leiste_fokus_ende(self):
        """Esc in der Leiste: Die Tastatur geht zurück an die gewählte Kachel (bzw. die offene Suche)."""
        with self.lock:
            hatte = self._leiste_tastatur is not None
            self._leiste_abgeben()
            if self._vorhang_zu():
                return {"abgegeben": hatte}
            ft = self.tiles.get(self.focused_tile)
            if ft is not None and ft.win is not None and not self._verdeckt(ft):
                self._fenster_fokus(ft.win)
            elif self._suche_offen():
                self._comp_fokus(self.suche.win)
            return {"abgegeben": hatte}

    # --- Suche ------------------------------------------------------------
    def open_search(self):
        with self.lock:
            self._nicht_gesperrt()
            v = self.suche
            if v is None or v.win is None:
                raise ApiError(409, "suche_not_ready", "Suche noch nicht bereit")
            rect = self._suche_rect()
            if rect is None:
                raise ApiError(409, "no_output", "keine Ausgabe vorhanden")
            return self._suche_zeigen(rect)

    def _suche_zeigen(self, rect, ziel=None):
        v = self.suche
        if v is None or v.win is None:
            raise ApiError(409, "suche_not_ready", "Suche noch nicht bereit")
        self.comp.show(v.win, rect)
        self._comp_fokus(v.win)
        v.offen = True
        self._suche_lage = tuple(rect)
        self._suche_ziel = ziel
        self._suche_frei = False
        self.suche_seq += 1
        self._bump()
        return {"offen": True, "rect": list(rect)}

    def _suche_aus_der_leiste(self):
        """Die Leiste hat die Suche geöffnet („+“, ein freies Feld der Desktops im Kleinen). Ein Klick in sie (Ebene) gab
        ihr die Tastatur, ohne dass der Daemon davon weiß (anders als leiste.fokus). Zeigt er die Suche, gibt Sway den
        Fokus erst noch dem Fenster zurück, das ihn vorher hatte: Das kommt nicht vom Nutzer und schließt die Suche
        nicht (VM-Befund 10.12.: mit der Maus öffneten „+“ und freie Felder sie nur für einen Augenblick, mit der
        Tastatur ging es). Aufrufer hält das Lock; Sways Meldungen kommen erst danach an (on_window_focus)."""
        self._auto_fokus_bis = max(self._auto_fokus_bis, time.monotonic() + 0.5)

    def plus_klick(self, ausgabe, x, y):
        """Klick der Ebene auf ein Plus (Punkt in Ausgabe-Koordinaten): Suche über diesem freien Feld öffnen, bei
        einem winzigen Feld (unter SUCHE_MIN) über der Fläche der Ausgabe. Was sie öffnet, kommt in dieses Feld
        (_feld_aus_suche).
        Liegt dort kein Plus mehr (das Bild der Ebene war veraltet), passiert nichts."""
        with self.lock:
            self._nicht_gesperrt()
            o = self._get_output(ausgabe)
            gx, gy = o.x + x, o.y + y
            for feld, r in self._plus_felder(ausgabe):
                if r.x <= gx < r.x + r.w and r.y <= gy < r.y + r.h:
                    gross = r.w >= SUCHE_MIN[0] and r.h >= SUCHE_MIN[1]
                    res = self._suche_zeigen(r if gross else self._area(o), (ausgabe, feld))
                    res["feld"] = feld
                    return res
            return {"offen": self._suche_offen(), "feld": None}

    def close_search(self):
        with self.lock:
            return {"offen": False, "geschlossen": self._close_suche()}

    def neues_fenster(self, ausgabe=None):
        """Super+N und „+“ in der Leiste: ein weiteres Fenster in dieser Ansicht (ohne Ausgabe: auf der mit dem Fokus).
        Die Suche liegt gleich dort, wo es hinkommt: über dem nächsten freien Feld. Ist keins frei, wächst die
        Aufteilung sofort (11.12., PLAN.md 3u, deine Worte: „gleich so tun, als wäre das Fenster da“): Die Fenster
        rücken, und die Suche liegt im neuen Feld. Schließt sie, ohne etwas dorthin zu öffnen, wird die Ansicht wieder
        wie vorher (_vorlaeufig_ende). Kann sie nicht wachsen (eigenes Layout, Neuntel voll oder zu klein, schon
        mehrere Desktops, Anpassen läuft), liegt die Suche über der Fläche des weiteren Desktops, auf den das Neue
        käme. Ist das Feld zu klein für die Suche (unter SUCHE_MIN), liegt sie über der Fläche der Ausgabe."""
        with self.lock:
            self._nicht_gesperrt()
            name = self._resolve_output(ausgabe)
            o = self._get_output(name)
            if self.suche is None or self.suche.win is None:
                raise ApiError(409, "suche_not_ready", "Suche noch nicht bereit")     # vor dem Wachsen
            if self._vorlaeufig is not None and self._vorlaeufig["ausgabe"] != name:
                self._vorlaeufig_ende()      # „+“ auf einem anderen Bildschirm: der erste wird wieder wie vorher
            v = self._vorlaeufig
            a = self.anpassen
            frei = [] if a is not None and a["ausgabe"] == name else self._freie_felder(name)
            if v is not None and v["ausgabe"] == name and self._suche_offen():
                frei = [f for f in frei if f[0] == v["feld"]] or frei     # schon gewachsen: dasselbe Feld
            if not frei and (a is None or a["ausgabe"] != name):
                feld = self._vorlaeufig_wachsen(name)
                frei = [f for f in self._freie_felder(name) if f[0] == feld] if feld is not None else []
            if frei:
                feld, r = frei[0]
                gross = r.w >= SUCHE_MIN[0] and r.h >= SUCHE_MIN[1]
                try:
                    res = self._suche_zeigen(r if gross else self._area(o), (name, feld))
                except Exception:
                    self._vorlaeufig_ende()   # ohne Suche kein leeres Feld
                    raise
                res["feld"] = feld
            else:
                # Kein Feld frei und kein Wachsen: über dem Feld, in das das Neue kommt – auf einem weiteren Desktop
                # (_naechstes, wie die kleine Ansicht der Leiste); ist es zu klein, über der Fläche
                r = self._naechstes(name)[1].rect
                gross = r.w >= SUCHE_MIN[0] and r.h >= SUCHE_MIN[1]
                res = self._suche_zeigen(r if gross else self._area(o), (name, None))
            self._suche_frei = True          # die Suche zeigt „als neues Fenster öffnen“ (suche/zustand)
            self._suche_aus_der_leiste()
            return dict(res, frei=True)

    def feld_suche(self, ausgabe, feld):
        """suche.feld: Klick auf ein freies Feld in der kleinen Ansicht der Leiste (10.12.) – wie ein Klick auf das Plus
        dieses Feldes (plus_klick): Suche darüber, was sie öffnet, kommt dorthin. Feld nicht (mehr) frei: 409."""
        with self.lock:
            self._nicht_gesperrt()
            name = self._resolve_output(ausgabe)
            o = self._get_output(name)
            a = self.anpassen
            frei = [] if a is not None and a["ausgabe"] == name else self._freie_felder(name)
            for f, r in frei:
                if f == feld:
                    gross = r.w >= SUCHE_MIN[0] and r.h >= SUCHE_MIN[1]
                    res = self._suche_zeigen(r if gross else self._area(o), (name, f))
                    res["feld"] = f
                    self._suche_aus_der_leiste()
                    return res
            raise ApiError(409, "feld_nicht_frei", "Feld %s ist nicht frei" % (feld,))

    # --- „+“ aus der Leiste ziehen: ein Fenster teilen (12.12., PLAN.md 3z) ------------------------------------
    def _leiste_flaeche(self, name):
        """Fläche der Seite der Leiste dieser Ausgabe (global): so breit wie die Ausgabe, BAR_HEIGHT hoch, als Ebene mit
        Raum für Tipps (Patch 0009) TIPP_RAUM höher; am unteren Rand, oben, wenn ihr cog dort liegt (Shell.rand).
        Links oder rechts (Patch 0021): so hoch wie die Ausgabe, so breit wie Leiste und Raum daneben (_seiten_breite)."""
        s = self.shells.get(name)
        o = self._get_output(name)
        rand = s.rand if s is not None else self._leiste_rand()
        if rand in LEISTE.SENKRECHT:
            b = self._seiten_breite(o)
            return Rect(o.x if rand == "links" else o.x + o.w - b, o.y, b, o.h)
        h = BAR_HEIGHT + (TIPP_RAUM if s is not None and s.plus else 0)
        return Rect(o.x, o.y if rand == "oben" else o.y + o.h - h, o.w, h)

    def _plus_ziel(self, px, py):
        """Wohin käme ein neues Fenster, wenn „+“ am Punkt (px, py) (global) losgelassen wird? Über einem freien Feld mit
        Plus: dorthin ({"art": "neu", "ausgabe", "feld", "kante": None, "rect": das Feld}). Über einem Fenster des
        sichtbaren Desktops: in die Hälfte seines Feldes an der nächsten Kante, an der es sich teilen lässt
        (L.teil_ziel; "kante", "rect": das neue Feld). Sonst None: über der Leiste oder einer Lücke, unter einem
        Dateidialog, mit mehreren Desktops (wie beim Wachsen), beim Anpassen, gesperrt."""
        if self.gesperrt or self._vorhang_zu():
            return None
        for o in self.outputs:
            if not (o.x <= px < o.x + o.w and o.y <= py < o.y + o.h):
                continue
            name = o.name
            for feld, r in self._plus_felder(name):
                if AB.drin(tuple(r), px, py):
                    return {"art": "neu", "ausgabe": name, "feld": feld, "kante": None, "rect": tuple(r)}
            a = self.anpassen
            if (a is not None and a["ausgabe"] == name) or any(AB.drin(tuple(r), px, py)
                                                               for r in self._ueber_feldern(name)):
                return None
            place, teile, _seite = self._plan(name)
            if len(teile) != 1:
                return None
            for t in self._reihe(name):
                p = place[t.id]
                if p.visible and AB.drin(tuple(p.rect), px, py):
                    z = L.teil_ziel(self.layouts[name], p.slot, px, py, self._area(o), self.gap)
                    if z is None:
                        return None
                    return {"art": "neu", "ausgabe": name, "feld": p.slot, "kante": z[0], "rect": tuple(z[1])}
            return None
        return None

    @staticmethod
    def _plus_antwort(z):
        if z is None:
            return {"ziel": None, "kante": None}
        return {"ziel": "feld" if z["kante"] is None else "teilen", "kante": z["kante"]}

    def plus_ziehen(self, ausgabe, x, y, ende=False):
        """suche.plus_ziehen: „+“ wird aus der Leiste gezogen (x, y in Zehntausendsteln der Seite der Leiste dieser
        Ausgabe, ablegen.punkt). Die System-Ebene zeigt, wohin das neue Fenster käme (_plus_ziel), wie beim Ziehen einer
        Datei (ohne Meldung endet das nach ABLAGE_S). Eine offene Suche schließt: Was sie öffnen sollte, gilt nicht
        mehr, und eine vorläufig gewachsene Ansicht wird wieder wie vorher. ende: Ziehen vorbei (Esc, abgebrochen).
        Rückgabe: {"ziel": "feld" | "teilen" | None, "kante": Kante oder None}."""
        with self.lock:
            if ende:
                self._ablage_setzen(None)
                return self._plus_antwort(None)
            name = self._resolve_output(ausgabe)
            if self._suche_offen():
                self._close_suche(refocus=False)
            z = self._plus_ziel(*AB.punkt(self._leiste_flaeche(name), x, y))
            self._ablage_setzen(z)
            return self._plus_antwort(z)

    def plus_ablegen(self, ausgabe, x, y):
        """suche.plus_ablegen: „+“ über dem Bildschirm losgelassen (Lage wie plus_ziehen). Über einem freien Feld: die
        Suche darüber, wie nach einem Klick auf sein Plus. Über einem Fenster: Sein Feld wird an der Kante geteilt
        (_teilen), die Fenster bleiben in ihren Feldern, und die Suche liegt im neuen. Schließt sie, ohne etwas dorthin
        zu öffnen, wird die Ansicht wieder wie vorher (wie nach „+“, _vorlaeufig_ende). Sonst passiert nichts.
        Rückgabe wie suche.feld, dazu "abgelegt": "feld" | "teilen" | None."""
        with self.lock:
            self._nicht_gesperrt()
            name = self._resolve_output(ausgabe)
            if self.suche is None or self.suche.win is None:
                self._ablage_setzen(None)
                raise ApiError(409, "suche_not_ready", "Suche noch nicht bereit")
            if self._suche_offen():
                self._close_suche(refocus=False)
            z = self._plus_ziel(*AB.punkt(self._leiste_flaeche(name), x, y))
            self._ablage_setzen(None)
            if z is None:
                return {"abgelegt": None, "offen": False}
            ziel, feld = z["ausgabe"], z["feld"]
            o = self._get_output(ziel)
            if z["kante"] is not None:
                feld = self._teilen(ziel, feld, z["kante"])
                if feld is None:
                    return {"abgelegt": None, "offen": False}
            r = dict(self._freie_felder(ziel)).get(feld)
            if r is None:                    # kann nicht sein (eben geteilt bzw. eben frei gesehen)
                self._vorlaeufig_ende()
                return {"abgelegt": None, "offen": False}
            gross = r.w >= SUCHE_MIN[0] and r.h >= SUCHE_MIN[1]
            try:
                res = self._suche_zeigen(r if gross else self._area(o), (ziel, feld))
            except Exception:
                self._vorlaeufig_ende()      # ohne Suche kein leeres Feld
                raise
            self._suche_frei = True          # wie nach „+“: die Suche zeigt „Neues Fenster“ (suche/zustand)
            self._suche_aus_der_leiste()
            return dict(res, abgelegt="feld" if z["kante"] is None else "teilen", ausgabe=ziel, feld=feld)

    def _teilen(self, name, feld, kante):
        """Feld `feld` der Ausgabe an `kante` teilen (L.teilen): Die Fenster bleiben in ihren Feldern (neu nummeriert),
        das neue Feld bleibt frei. Merkt sich wie _vorlaeufig_wachsen, wie es vorher war. Aufrufer hält das Lock.
        Rückgabe: das neue Feld oder None, wenn es nicht (mehr) geht."""
        self._vorlaeufig_ende()
        o = self._get_output(name)
        self._ordnen(name)
        reihe = self._reihe(name)
        lay = self.layouts[name]
        t = L.teilen(lay, feld, kante, self._area(o), self.gap)
        if t is None:
            return None
        neu, nummern, feld_neu = t
        self._vorlaeufig = {"ausgabe": name, "layout": lay, "slots": {k.id: k.slot for k in reihe},
                            "vor_allein": self._vor_allein.get(name), "neu": neu, "feld": feld_neu}
        self.layouts[name] = neu
        for k in reihe:
            k.slot = nummern[k.slot]
        self._vor_allein.pop(name, None)
        log.info("Feld geteilt: %s, Feld %d %s -> %s (neues Feld %d)", lay, feld, kante, neu, feld_neu)
        self._apply(name)
        return feld_neu

    def suche_gross(self):
        """Die Suche öffnet einen ihrer Editoren (Vorlage, Layout entwerfen): Sie braucht mehr Platz, als ein kleines
        Feld hat, und liegt bis zum Schließen über der ganzen Fläche ihrer Ausgabe. Wohin sie öffnet, bleibt gleich."""
        with self.lock:
            if not self._suche_offen():
                raise ApiError(409, "suche_not_open", "Suche ist nicht offen")
            s = self._suche_lage
            o = next((o for o in self.outputs if o.x <= s[0] < o.x + o.w and o.y <= s[1] < o.y + o.h), None)
            if o is None:
                return {"rect": list(s)}
            rect = self._area(o)
            if tuple(rect) != tuple(s):
                self.comp.show(self.suche.win, rect)
                self._suche_lage = tuple(rect)
                self._bump()
            return {"rect": list(rect)}

    def suche_ins_freie_feld(self):
        """Shift+Enter in der Suche: Was sie als Nächstes öffnet, kommt ins nächste freie Feld (ohne freies Feld
        auf einen weiteren Desktop); die aktive Kachel bleibt. Gilt einmal und nur, solange die Suche offen ist."""
        with self.lock:
            if not self._suche_offen():
                raise ApiError(409, "suche_not_open", "Suche ist nicht offen")
            self._suche_frei = True
            return {"frei": True}

    def toggle_search(self):
        with self.lock:
            if self.suche is not None and self.suche.offen:
                return self.close_search()
            return self.open_search()

    def wait_search(self, since, timeout=25.0):
        """Long-Poll für die Such-Seite: kehrt zurück, sobald die Suche geöffnet oder geschlossen wurde."""
        deadline = time.monotonic() + timeout
        with self.cond:
            while self.suche_seq <= since:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self.cond.wait(left)
            offen = bool(self.suche and self.suche.offen)
            return {"seq": self.suche_seq, "offen": offen, "frei": offen and self._suche_frei}

    # --- Sperrbildschirm ------------------------------------------------------
    def _nicht_gesperrt(self):
        if self.gesperrt:
            raise ApiError(423, "locked", "Das Gerät ist gesperrt")

    def start_gesperrt(self):
        """Vor dem ersten sync_outputs: Sitzung beginnt gesperrt (ein Passwort ist gesetzt)."""
        with self.lock:
            if self.sperre_url is not None:
                self.gesperrt = True
                self.sperre_seq += 1

    def sperren(self, grund="befehl"):
        """Alles verstecken, nur die Sperr-Seite zeigen. Die Seite startet erst jetzt (PLAN.md 3ze: ungesperrt
        kostete sie ständig eine ganze WebKit-Instanz); bis ihr Fenster da ist, bleibt nur der Hintergrund."""
        with self.lock:
            if self.sperre_url is None:
                raise ApiError(501, "not_available", "Sperrbildschirm nicht verfügbar")
            if self.shutting_down:
                return {"gesperrt": self.gesperrt}
            if self.gesperrt:
                self._vorhang_zeigen()       # z. B. Super+L, während gesperrt: Fokus zurück auf die Sperr-Seite
                return {"gesperrt": True}
            self.gesperrt = True
            self.sperre_seq += 1
            log.info("Gesperrt (%s)", grund)
            if not self._sperre_laeuft():
                # Startet erst jetzt (3ze). Bis ihr Fenster da ist, ist alles versteckt und nur der Hintergrund zu
                # sehen; das Fenster zeigt der Kern, sobald es erscheint (on_window_new).
                self._start_sperre()
            self._anpassen_ende(anwenden=False)          # Anpassen endet ohne Speichern (alles wird versteckt)
            self._vorhang_zeigen()
            if self.einrichtung:
                self._view_verstecken(self.einrichtung_view)   # nach dem Entsperren geht sie weiter
            self._close_suche(refocus=False)
            self._hinweis_weg()
            self._apply_all()
            for s in self.shells.values():
                self._place_shell(s)
            self._bump()
            return {"gesperrt": True}

    def entsperren(self):
        """Nach geprüftem Passwort (sperre.py): Kacheln und Leisten wieder anlegen, dann die Sperr-Seite weg."""
        with self.lock:
            if not self.gesperrt:
                return {"gesperrt": False}
            self.gesperrt = False
            self.sperre_seq += 1
            log.info("Entsperrt")
            if self.einrichtung:
                v = self.einrichtung_view
                if v is not None:
                    v.applied = None
                self._vorhang_zeigen()                   # die Einrichtung geht weiter (erst zeigen, dann weg)
                self._view_verstecken(self.sperre_view)
                self._sperre_beenden()
                self._bump()
                return {"gesperrt": False}
            self._apply_all()
            for s in self.shells.values():
                self._place_shell(s)
            self._view_verstecken(self.sperre_view)
            self._sperre_beenden()
            self._fokus_nach_vorhang()
            self._bump()
            return {"gesperrt": False}

    def _fokus_nach_vorhang(self):
        """Nach Entsperren oder Einrichtung: Fokus auf die zuletzt gewählte Kachel, sonst auf die Leiste."""
        ft = self.tiles.get(self.focused_tile)
        if ft is not None and ft.win is not None:
            self._fenster_fokus(ft.win)
        else:
            s = self.shells.get(self._focused_output_name())
            if s is not None and s.ebene:
                # Leiste als Ebene: sie holt sich die Tastatur (Befehl an ihr cog), wie mit Super+Enter
                if s.proc is not None and s.proc.leiste_befehl(True):
                    self._leiste_tastatur = s.output
                    if self._leiste_aus(s.output):
                        s.sichtbar = True     # ausgeblendete Leiste: kommt mit der Tastatur (wie focus_shell)
                    self._leiste_lage(s)
            elif s is not None and s.win is not None:
                self._comp_fokus(s.win)

    def sperre_warten(self, seit, timeout=25.0):
        """Long-Poll für die Sperr-Seite: zurück, sobald gesperrt oder entsperrt wurde (seit < 0: sofort)."""
        deadline = time.monotonic() + timeout
        with self.cond:
            while self.sperre_seq <= seit:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self.cond.wait(left)
            return {"seq": self.sperre_seq, "gesperrt": self.gesperrt}

    def auto_sperre_setzen(self, sekunden):
        """Automatisch sperren nach `sekunden` ohne Eingabe (0 = nie). Die System-Ebene misst den Leerlauf."""
        with self.lock:
            self.auto_sperre_s = int(sekunden)
            self._ebene_senden()

    # --- Bildschirm dimmen und ausschalten (S0) ------------------------------------------------------------
    def bildschirm_aus_setzen(self, sekunden):
        """Bildschirm aus nach `sekunden` ohne Eingabe (0 = nie), gedimmt nach der halben Zeit."""
        with self.lock:
            self.bildschirm_aus_s = max(0, int(sekunden))
            self._wach()
            self._ebene_senden()

    def on_dimmen(self):
        """Die Ebene meldet: die halbe Zeit ohne Eingabe ist um."""
        with self.lock:
            if not self.bildschirm_aus_s or self.gedimmt or self.shutting_down:
                return
            self.gedimmt = True
            hw = False
            if self.helligkeit_dimmen is not None:
                try:
                    hw = bool(self.helligkeit_dimmen(True))
                except Exception as e:     # Dienst weg o. Ä.: dann eben die Fläche
                    log.warning("Hintergrundbeleuchtung nicht gedimmt: %s", e)
            self.dimm_flaeche = not hw
            log.info("Bildschirm gedimmt (%s)", "Hintergrundbeleuchtung" if hw else "Fläche der Ebene")
            self._ebene_senden()

    def on_aus(self):
        """Die Ebene meldet: die ganze Zeit ohne Eingabe ist um."""
        with self.lock:
            if not self.bildschirm_aus_s or self.bildschirm_dunkel or self.shutting_down:
                return
            try:
                self.comp.bildschirme_an(False)
            except Exception as e:
                log.warning("Bildschirme nicht ausgeschaltet: %s", e)
                return
            self.bildschirm_dunkel = True
            jetzt = time.monotonic()
            for t in self.tiles.values():
                if t.applied is not None and t.applied[1]:
                    t.zuletzt_sichtbar = jetzt          # Stromsparen S3: ab jetzt unsichtbar
            log.info("Bildschirme aus (keine Eingabe seit %d min)", self.bildschirm_aus_s // 60)

    def on_wach(self):
        """Die Ebene meldet die erste Eingabe nach dem Dimmen oder Ausschalten."""
        with self.lock:
            self._wach()
            self._ebene_senden()

    def _wach(self):
        """Bildschirme an, Dimmen zurück (Aufrufer hält das Lock)."""
        if self.bildschirm_dunkel:
            self.bildschirm_dunkel = False
            # Stromsparen S3: Was nur wegen des dunklen Bildschirms eingefroren ist, vor dem Einschalten auftauen
            if not self._vorhang_zu():
                for t in self.tiles.values():
                    if not self._verdeckt(t):
                        auftauen(t.proc, "Bildschirm an")
            try:
                self.comp.bildschirme_an(True)
            except Exception as e:
                log.warning("Bildschirme nicht eingeschaltet: %s", e)
            log.info("Bildschirme an")
        if self.gedimmt:
            self.gedimmt = False
            if not self.dimm_flaeche and self.helligkeit_dimmen is not None:
                try:
                    self.helligkeit_dimmen(False)
                except Exception as e:
                    log.warning("Hintergrundbeleuchtung nicht zurückgesetzt: %s", e)
            self.dimm_flaeche = False

    def on_leerlauf(self):
        """Die Ebene meldet: so lange keine Eingabe wie eingestellt."""
        with self.lock:
            if not self.auto_sperre_s or self.gesperrt or self.einrichtung or self.sperre_url is None or \
                    self.shutting_down:
                return
            self.sperren("keine Eingabe seit %d min" % (self.auto_sperre_s // 60))

    # --- Einrichtung (erster Start, Schritt 10) ----------------------------------------------------------
    def einrichtung_beginnen(self):
        """Vor dem ersten sync_outputs: Die Sitzung beginnt mit der Einrichtung (Merker fehlt)."""
        with self.lock:
            if self.einrichtung_url is not None:
                self.einrichtung = True

    def einrichtung_zeigen(self):
        """Einrichtung erneut (aus den Einstellungen). Die Seite startet; verdeckt wird erst, wenn ihr Fenster
        da ist – bis dahin bleibt der Desktop, wie er ist (kein schwarzer Bildschirm)."""
        with self.lock:
            if self.einrichtung_url is None:
                raise ApiError(501, "not_available", "Einrichtung nicht verfügbar")
            self._nicht_gesperrt()
            if self.einrichtung:
                self._vorhang_zeigen()
                return {"einrichtung": True}
            v = self.einrichtung_view
            if v is not None and v.win is not None:
                self._einrichtung_aktivieren()
            else:
                self._einrichtung_bald = True
                if (v is None or v.proc is None) and self.outputs:
                    self._start_einrichtung()
            log.info("Einrichtung erneut gestartet")
            return {"einrichtung": True}

    def _einrichtung_aktivieren(self):
        """Die Einrichtung wird zum Vorhang: erst ihre Seite zeigen, dann den Rest verstecken (wie sperren)."""
        self.einrichtung = True
        self._anpassen_ende(anwenden=False)
        if self.gesperrt:
            self._view_verstecken(self.einrichtung_view)    # kommt nach dem Entsperren
        else:
            self._vorhang_zeigen()
        self._close_suche(refocus=False)
        self._hinweis_weg()
        self._apply_all()
        for s in self.shells.values():
            self._place_shell(s)
        self._bump()

    def einrichtung_ende(self):
        """Einrichtung abgeschlossen: Desktop wieder anlegen, dann die Seite verstecken und beenden."""
        with self.lock:
            war = self.einrichtung
            self._einrichtung_bald = False
            self._einrichtung_beenden()
            if war:
                log.info("Einrichtung abgeschlossen")
            return {"einrichtung": False}

    def _einrichtung_beenden(self):
        war = self.einrichtung
        self.einrichtung = False
        v, self.einrichtung_view = self.einrichtung_view, None
        if war and not self.gesperrt:
            self._apply_all()
            for s in self.shells.values():
                self._place_shell(s)
        if v is not None:
            if v.win is not None:
                self.comp.hide(v.win)
            if v.proc is not None:
                v.proc.stop()
        if war and not self.gesperrt:
            self._fokus_nach_vorhang()
        self._bump()

    def tile_list(self):
        with self.lock:
            return [dict({"id": t.id, "url": t.current_url, "art": t.art, "aktiv": t.id == self.focused_tile},
                         **self._app_felder(t)) for t in self.tiles.values()]

    def load_workspace(self, ws):
        """Ersetzt alle Kacheln durch die eines (bereits geprüften) Arbeitsraums.

        "slot" ist die Position in der Reihenfolge (ältere Dateien: Feld; gleiche Werte behalten die
        Dateireihenfolge). Fehlt eine gespeicherte Ausgabe, landen ihre Kacheln als weitere Desktops auf
        der ersten vorhandenen Ausgabe und kehren zurück, sobald sie erscheint.

        Desktop-Programme (3i S4): Offene bleiben offen (sie könnten ungespeicherte Arbeit haben). Steht eins im
        Arbeitsraum, kommt seine Kachel an dessen Platz, sonst hinter die neuen. Neue prüft programme.start vor dem
        Lock (fragt den Programm-Dienst); fehlt eins oder ist die Option aus, bleibt seine Kachel weg.
        """
        with self.lock:
            offen = {t.programm for t in self.tiles.values() if t.art == PROGRAMM}
        starts = {}
        for o in ws["outputs"]:
            for t in o["tiles"]:
                k = t.get("programm")
                if k is None or k in offen or k in starts or self.programme is None or self.make_programm is None:
                    continue
                try:
                    starts[k] = self.programme.start(k)
                except ApiError as e:
                    log.warning("Arbeitsraum: Programm %s nicht geöffnet: %s", k, e.message)
        with self.lock:
            if not self.outputs:
                raise ApiError(409, "no_output", "keine Ausgabe vorhanden")
            self._anpassen_ende(anwenden=False)
            # Eigene Ansichten (Felder geteilt, PLAN.md 3z) stehen in der Datei wie eigene Layouts unter "Ansicht-N":
            # wieder als Ansicht ohne Namen, die Felder in der Reihenfolge der Datei (die Kacheln nennen sie so). Ein
            # eigenes Layout, das von Hand so heißt und genau diese Felder hat, bleibt es.
            ansichten = {}
            for n, d in ws.get("layouts", {}).items():
                if not L.ansicht_in_datei(n):
                    continue
                if L.bekannt(n) and L.kuerzen(L.felder(n), L.raster_von(n)) == L.kuerzen(d.felder, d.raster):
                    continue
                ansichten[n] = L.ansicht(d.raster, d.felder, standard=False)[0]
            # Eigene Layouts, die der Arbeitsraum mitbringt und die hier fehlen, übernehmen (E5)
            neu = [(n, r) for n, r in ws.get("layouts", {}).items() if not L.bekannt(n) and n not in ansichten]
            if len(L.eigene()) + len(neu) > L.MAX_EIGENE:
                raise ApiError(409, "too_many_layouts", "zu viele eigene Layouts (höchstens %d)" % L.MAX_EIGENE)
            for n, d in neu:
                L.registrieren(n, d.felder, d.raster)
            behalten = {}
            for t in list(self.tiles.values()):
                if t.art == PROGRAMM:
                    behalten[t.programm] = t
                    continue
                if t.win is not None:
                    self.comp.close(t.win)
                t.proc.stop(polite=2.0)
                self._remove_tile(t, refocus=False)
            self.focused_tile = None
            self.seite = {n: 0 for n in self._output_names()}
            names = self._output_names()
            opened = 0
            apps_offen = set()
            programme_da = set()
            erste = None
            for o in ws["outputs"]:
                self.layouts[o["name"]] = ansichten.get(o["layout"], o["layout"])
                target = o["name"] if o["name"] in names else names[0]
                for t in o["tiles"]:
                    art = t.get("art")
                    info = None
                    if "app" in t:
                        # Installierte App: nur wenn (noch) installiert, je App eine Kachel
                        if self.apps is None or t["app"] in apps_offen:
                            continue
                        try:
                            info = self.apps.start(t["app"])
                        except ApiError as e:
                            log.warning("Arbeitsraum: App %s nicht geöffnet: %s", t["app"], e.message)
                            continue
                        apps_offen.add(t["app"])
                        tile = Tile(self._new_id(), info["url"], target, t["slot"])
                        tile.art, tile.app = "app", t["app"]
                    elif "programm" in t:
                        k = t["programm"]
                        if k in programme_da:
                            continue
                        programme_da.add(k)
                        alt = behalten.pop(k, None)
                        if alt is not None:
                            # offen: an den Platz aus dem Arbeitsraum
                            alt.output, alt.home_output = target, o["name"]
                            alt.slot = t["slot"] if target == o["name"] else ANS_ENDE + t["slot"]
                            erste = erste or alt
                            opened += 1
                            continue
                        if k not in starts:
                            continue
                        tile = Tile(self._new_id(), "programm:" + k, target, t["slot"])
                        tile.art, tile.programm = PROGRAMM, k
                        tile.programm_start = {"kennung": k, "kommando": starts[k].get("kommando"),
                                               "args": list(starts[k].get("args") or [])}
                    elif art in SYSTEM_ARTEN and self._system_url(art) is not None:
                        tile = Tile(self._new_id(), SYSTEM_ARTEN[art], target, t["slot"])
                        tile.art = art
                    elif art is not None:
                        continue  # ohne passende System-Seite (Tests): weglassen
                    else:
                        tile = Tile(self._new_id(), t["url"], target, t["slot"])
                    tile.home_output = o["name"]
                    if target != o["name"]:
                        tile.slot = ANS_ENDE + tile.slot
                    self.tiles[tile.id] = tile
                    try:
                        self._start_tile(tile, info)
                    except (OSError, ValueError) as e:
                        if tile.art != PROGRAMM:
                            raise
                        log.error("Programm %s aus dem Arbeitsraum nicht gestartet: %s", tile.programm, e)
                        del self.tiles[tile.id]
                        continue
                    erste = erste or tile
                    opened += 1
            for t in behalten.values():
                t.slot = ANS_ENDE + t.slot          # offene Programme, die nicht im Arbeitsraum stehen: dahinter
            first = erste or next(iter(self.tiles.values()), None)
            if first is not None:
                self._focus(first)
            self._apply_all()
            self._bump()
        if neu and self.eigene_layouts is not None:
            self.eigene_layouts.schreiben()
        return {"loaded": True, "tiles": opened}

    def shutdown(self, hoeflich=False, frist=2.0):
        """Ende der Sitzung: ab jetzt nichts mehr neu anordnen oder neu starten (shutting_down) und alle Webviews
        beenden – Kacheln, Leisten, Suche, Sperr-Seite, Einrichtung, Hinweis. hoeflich (Sway läuft noch): erst über
        den Compositor schließen lassen, nach `frist` Sekunden SIGTERM. Gibt die Prozesse zurück (zum Warten)."""
        with self.lock:
            self.shutting_down = True
            self._pruefen.set()          # Nachkontrolle-Thread endet
            if self._hinweis_timer is not None:      # Hinweis „Was ist neu?“: kein Ablauf mehr mitten im Beenden
                self._hinweis_timer.cancel()
                self._hinweis_timer = None
            if self._desktop_timer is not None:
                self._desktop_timer.cancel()
                self._desktop_timer = None
            ansichten = list(self.tiles.values()) + list(self.shells.values())
            ansichten += [v for v in (self.suche, self.sperre_view, self.einrichtung_view, self.hinweis_view,
                                      self.dateiwahl.view if self.dateiwahl is not None else None)
                          if v is not None]
            prozesse = []
            for v in ansichten:
                if not v.proc:
                    continue
                polite = 0.0
                if hoeflich and v.win is not None:
                    try:
                        self.comp.close(v.win)
                        polite = frist
                    except Exception as e:  # Compositor antwortet nicht: gleich SIGTERM
                        log.warning("Fenster %s nicht über den Compositor geschlossen: %s", v.win, e)
                v.proc.stop(polite=polite)
                prozesse.append(v.proc)
            self._bump()
            return prozesse
