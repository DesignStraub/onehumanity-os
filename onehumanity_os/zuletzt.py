"""Letzter Zustand ("Zuletzt") und sicherer Start (E3).

- Der Zustand (Layouts, Kacheln, URLs, Ausgaben) wird als Arbeitsraum `zuletzt.json`
  gespeichert: atomar, höchstens einmal pro Sekunde, nur wenn er sich geändert hat. Beim sauberen
  Beenden (SIGTERM) sichert der Daemon ihn sofort noch einmal, bevor er Kacheln und Sway beendet.
- Beim Start wird er geladen. Fehlt eine Ausgabe, gilt die Stapel-Regel des Kerns.
- Startzähler `start.json`: zählt Starts, die nicht stabil wurden. Stabil heißt: Die Shell hat
  die API erreicht und der Daemon läuft danach 30 s ohne Absturz. Ein sauberes Beenden
  (SIGTERM, Herunterfahren) setzt den Zähler ebenfalls zurück – nur Abstürze zählen.
- Sind die zwei letzten Starts gescheitert, startet der Daemon mit leerem Raster ("sicherer
  Start"). Der gescheiterte Zustand wird nach `zuletzt-gescheitert.json` verschoben; die Shell
  bietet "Letzten Zustand trotzdem laden" an (Befehl `zustand.laden`).
- Beginnt die Sitzung gesperrt (Passwort gesetzt), kommt der letzte Zustand erst nach dem ersten Entsperren
  (Account-Manager H3): Dann ist der verschlüsselte Speicher offen, und die Web-Kacheln starten mit ihren
  gespeicherten Anmeldungen. Bis dahin sichert der Daemon nichts – das leere Raster überschriebe sonst den Zustand.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

from . import schema
from .core import ApiError, not_found

log = logging.getLogger("onehumanity_os.zuletzt")

ZULETZT = "zuletzt.json"
GESCHEITERT = "zuletzt-gescheitert.json"
START = "start.json"
GRENZE = 2  # so viele gescheiterte Starts nacheinander -> sicherer Start


def sicherer_start(fehlstarts, grenze=GRENZE):
    """Reine Funktion: Muss dieser Start ohne den letzten Zustand beginnen?"""
    return fehlstarts >= grenze


def zaehler_lesen(text):
    """Inhalt von start.json -> Zahl der nicht stabil gewordenen Starts. Kaputt/fehlt -> 0."""
    try:
        n = json.loads(text).get("fehlstarts", 0)
    except (ValueError, AttributeError):
        return 0
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        return 0
    return min(n, 1000)


def _atomar(path, data):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _lesen(path, limit=64 * 1024):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        return f.read(limit + 1)


class Zuletzt:
    def __init__(self, core, workspaces, state_dir, stabil_nach=30.0, intervall=1.0, absturz_url=None,
                 aktiv=lambda: True):
        self.core = core
        # aktiv(): läuft der Compositor noch? Stirbt Sway, enden alle Kacheln – dieser leere
        # Zwischenstand darf den gespeicherten Zustand nicht überschreiben.
        self.aktiv = aktiv
        self.ws = workspaces
        self.dir = state_dir
        self.stabil_nach = stabil_nach
        self.intervall = intervall
        self.absturz_url = absturz_url  # nur Tests (Profil dev): Absturz beim Wiederherstellen dieser URL beim Start
        self.fehlstarts = 0
        self.sicher = False
        self.stabil = False
        self.fehler = None
        self.bei_stabil = None          # Updater U3: meldet dem Starter (über den Einstellungs-Dienst) „stabil“
        self.bei_sauber = None          # Updater U3: meldet ihm ein sauberes Ende (dieser Start zählt nicht)
        self.stabil_gemeldet = False
        self._stop = threading.Event()
        self._last = None
        self._threads = []
        # Sicherungsschleife und letztes Sichern beim Beenden schreiben nie zugleich; nach dem letzten Sichern
        # (_zu) schreibt nichts mehr – die Schleife hätte womöglich einen älteren Stand.
        self._schreib_lock = threading.Lock()
        self._zu = False
        self.aufgeschoben = False       # H3: Wiederherstellen wartet auf das erste Entsperren (H6: auch nach Abmelden)
        self._nach_abmelden = False     # H6: aufgeschoben durch Abmelden – dann auch im sicheren Start laden
        self._nachholen_lock = threading.Lock()

    def _p(self, name):
        return os.path.join(self.dir, name)

    # --- Start ---------------------------------------------------------------
    def beim_start(self):
        """Zähler lesen, entscheiden, erhöht zurückschreiben. Vor dem Wiederherstellen aufrufen."""
        raw = _lesen(self._p(START))
        self.fehlstarts = zaehler_lesen(raw.decode("utf-8", "replace")) if raw else 0
        self.sicher = sicherer_start(self.fehlstarts)
        if self.sicher and os.path.exists(self._p(ZULETZT)):
            os.replace(self._p(ZULETZT), self._p(GESCHEITERT))
        _atomar(self._p(START), json.dumps({"fehlstarts": self.fehlstarts + 1}).encode())
        if self.sicher:
            log.warning("Sicherer Start: %d Starts nacheinander gescheitert – leeres Raster", self.fehlstarts)
        return {"sicher": self.sicher, "fehlstarts": self.fehlstarts}

    def _laden(self, name, testschalter=False):
        raw = _lesen(self._p(name), schema.MAX_BYTES)
        if raw is None:
            raise not_found("kein gespeicherter Zustand")
        try:
            ws = schema.parse(raw, blocked_ports=(self.core.api_port,))
        except schema.SchemaError as e:
            raise ApiError(400, "bad_workspace", "letzter Zustand ungültig – %s" % e)
        r = self.core.load_workspace(ws)
        if testschalter and self.absturz_url and any(t.get("url") == self.absturz_url for o in ws["outputs"] for t in o["tiles"]):
            log.error("Testschalter: Absturz beim Wiederherstellen von %s", self.absturz_url)
            os._exit(70)
        return r

    def wiederherstellen(self, warten=10.0, auch_sicher=False):
        """Letzten Zustand laden. Im sicheren Start nicht (auch_sicher: nach dem Abmelden, H6 – den Stand hat diese
        Sitzung selbst gesichert)."""
        if (self.sicher and not auch_sicher) or not os.path.exists(self._p(ZULETZT)):
            return None
        ende = time.monotonic() + warten
        while True:
            try:
                r = self._laden(ZULETZT, testschalter=True)
                log.info("Letzter Zustand geladen (%d Kacheln)", r.get("tiles", 0))
                return r
            except ApiError as e:
                if e.code == "no_output" and time.monotonic() < ende:
                    time.sleep(0.2)  # Ausgaben noch nicht da
                    self.core.sync_outputs()
                    continue
                self.fehler = e.message
                log.error("Letzter Zustand nicht geladen: %s", e.message)
                # Nicht überschreiben lassen: zur Seite legen, die Shell bietet ihn an.
                if os.path.exists(self._p(ZULETZT)):
                    os.replace(self._p(ZULETZT), self._p(GESCHEITERT))
                return None

    def aufschieben(self):
        """Beim Start, wenn die Sitzung gesperrt beginnt: statt wiederherstellen(). nachholen() lädt dann."""
        with self._schreib_lock:
            self.aufgeschoben = True
        log.info("Letzter Zustand kommt nach dem Entsperren")

    def vor_abmelden(self):
        """Abmelden (H6), solange noch alle Kacheln laufen: Stand sichern und danach nichts mehr schreiben (die
        Sitzung wird gleich leer), bis nachholen() ihn nach dem Entsperren lädt – wie nach einem Neustart."""
        with self._nachholen_lock:
            try:
                self.speichern()
            except (OSError, ApiError) as e:
                log.error("Letzter Stand vor dem Abmelden nicht gesichert: %s", e)
            with self._schreib_lock:
                if not self.aufgeschoben:
                    self._nach_abmelden = True
                self.aufgeschoben = True
        log.info("Abmelden: der letzte Zustand kommt nach dem Entsperren")

    def nachholen(self):
        """Nach dem richtigen Passwort (sperre.entsperren), vor dem Aufheben der Sperre: den aufgeschobenen Zustand
        laden. Nur einmal (zwei Versuche gleichzeitig: der zweite wartet und lädt nichts). Ein Fehler hält das
        Entsperren nie auf. -> Ergebnis von wiederherstellen oder None."""
        with self._nachholen_lock:
            if not self.aufgeschoben:
                return None
            try:
                return self.wiederherstellen(auch_sicher=self._nach_abmelden)
            except Exception as e:      # z. B. Datei nicht lesbar: entsperren muss trotzdem gehen
                self.fehler = str(e)
                log.error("Letzter Zustand nach dem Entsperren nicht geladen: %s", e)
                return None
            finally:
                with self._schreib_lock:
                    self.aufgeschoben = False
                    self._nach_abmelden = False

    def trotzdem_laden(self):
        name = GESCHEITERT if os.path.exists(self._p(GESCHEITERT)) else ZULETZT
        r = self._laden(name)
        self.sicher = False
        self.fehler = None
        self.core.notify()
        return {"geladen": name, "ergebnis": r}

    # --- Laufzeit ------------------------------------------------------------
    def starten(self):
        for fn, name in ((self._speichern_loop, "zuletzt-speichern"), (self._stabil_loop, "zuletzt-stabil")):
            t = threading.Thread(target=fn, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def speichern(self):
        """Schreibt den aktuellen Zustand, wenn er sich geändert hat. -> True, wenn geschrieben."""
        with self._schreib_lock:
            if self._zu or self.aufgeschoben or not self.aktiv() or self.core.shutting_down:
                return False
            data = json.dumps(self.ws.export(), indent=2, ensure_ascii=False).encode("utf-8")
            if data == self._last:
                return False
            _atomar(self._p(ZULETZT), data)
            self._last = data
            return True

    def _speichern_loop(self):
        version = None
        while not self._stop.wait(self.intervall):
            with self.core.lock:
                v = self.core.version
            if v == version:
                continue
            version = v
            try:
                self.speichern()
            except (OSError, ApiError) as e:
                log.error("Zuletzt nicht gespeichert: %s", e)

    def _stabil_loop(self):
        while not self._stop.is_set() and self.core.first_shell_request is None:
            self._stop.wait(0.5)
        if self._stop.wait(self.stabil_nach):
            return
        self._zaehler_null()
        self.stabil = True
        log.info("Start stabil – Startzähler zurückgesetzt")
        if self.bei_stabil is not None:
            try:
                self.stabil_gemeldet = bool(self.bei_stabil())
            except Exception as e:      # die Meldung an den Starter darf den Daemon nie stören
                log.error("Stabil-Meldung fehlgeschlagen: %s", e)

    def _zaehler_null(self):
        try:
            _atomar(self._p(START), json.dumps({"fehlstarts": 0}).encode())
        except OSError as e:
            log.error("Startzähler nicht zurückgesetzt: %s", e)

    def halt(self):
        self._stop.set()

    def sauber_beenden(self):
        """Sauberes Ende (kein Absturz): letzten Stand sichern, Zähler zurück. Vor core.shutdown(), solange Sway und
        alle Kacheln laufen (der Daemon beendet sie erst danach selbst; KillMode=mixed in den Units).
        Updater U3: dann dem Starter das saubere Ende melden, damit er diesen Start einer neuen Version nicht zählt.
        Nur wenn die Shell die API erreicht hat – eine Version, deren Shell nie lädt, soll auch nach einem sauberen
        Neustart als gescheitert zählen – und „stabil“ nicht schon gemeldet ist (dann endet die Probe ohnehin).
        -> True, wenn der Stand jetzt auf der Platte ist (eben geschrieben oder unverändert)."""
        self._stop.set()
        gesichert = False
        try:
            if not self.aktiv() or self.core.shutting_down:
                log.warning("Letzter Stand beim Beenden nicht gesichert: der Compositor läuft nicht mehr")
            elif self.aufgeschoben:
                gesichert = True        # nie entsperrt (oder abgemeldet): der gespeicherte Stand ist der letzte
                log.info("Letzter Stand beim Beenden unverändert (%s)", "seit dem Abmelden nicht entsperrt"
                         if self._nach_abmelden else "seit dem Start nicht entsperrt")
            else:
                geschrieben = self.speichern()
                gesichert = True
                log.info("Letzter Stand beim Beenden %s", "gesichert" if geschrieben else "unverändert")
        except (OSError, ApiError) as e:
            log.error("Zuletzt beim Beenden nicht gespeichert: %s", e)
        finally:
            with self._schreib_lock:
                self._zu = True
        self._zaehler_null()
        if self.bei_sauber is not None and self.core.first_shell_request is not None and not self.stabil_gemeldet:
            try:
                self.bei_sauber()
            except Exception as e:      # die Meldung an den Starter darf das Beenden nie stören
                log.error("Meldung „sauber beendet“ fehlgeschlagen: %s", e)
        return gesichert

    def state(self):
        """Für die Shell (extra_state["zuletzt"]): Hinweis + Knopf \"Letzten Zustand trotzdem laden\"."""
        return {"sicherer_start": self.sicher, "fehlstarts": self.fehlstarts, "fehler": self.fehler,
                "ladbar": (self.sicher or self.fehler is not None) and os.path.exists(self._p(GESCHEITERT))}
