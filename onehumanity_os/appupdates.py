"""Gesammelte App-Updates (Updater U7b, PLAN.md 3g).

Der Store (A6) prüft weiter beim Öffnen der Store-Kachel, einmal täglich und mit update.pruefen. Nach jeder
vollständigen Prüfung (store.nach_pruefung) läuft eine Runde im Hintergrund:
1. Die installierbaren Updates aus der Prüfung des Stores (ohne neue Abfrage). Ein Update ändert Rechte, wenn sich
   die Domains ändern (jede Änderung) oder WebAssembly neu dazukommt (apppaket.rechte_geaendert).
2. Automatik (Option „App-Updates automatisch installieren“, Standard aus): installiert jedes Update ohne neue
   Rechte, wenn das Gerät laden darf (im Akkubetrieb unter 30 % nicht, wie bei OS-Updates) und die App gerade keine
   offene Kachel hat (kein Neustart mitten in der Arbeit: Das Update wartet bis zur nächsten Runde). Ein Update mit
   neuen Rechten nie: Das bestätigt der Nutzer einzeln im App-Store, wie in A6.
3. Was noch wartet, geht an die Inbox (inbox.apps_melden): höchstens einmal je Woche eine neue Nachricht.

„Alle installieren“ (update.apps_installieren, in der Inbox und in Einstellungen › Updates) prüft zuerst neu (ein
Angebot des Stores gilt nur eine Stunde) und installiert dann jedes installierbare Update ohne neue Rechte, auch im
Akkubetrieb und mit offener Kachel (sie startet mit der neuen Version neu, wie beim Update im Store): Der Nutzer hat
es selbst ausgelöst. Die bisherige Version bleibt für Zurücksetzen.

Ob ein Update neue Rechte bringt, prüft der Store beim Installieren noch einmal selbst (nur_gleiche_rechte), und
zwar am Manifest, das danach gilt. Die Liste hier entscheidet nur, was angeboten wird.

Zustand app-updates.json im Zustandsverzeichnis: {"version": 1, "automatisch": false}; 0600, atomar, ohne
Verweisen zu folgen, beim Laden streng geprüft (fehlt oder kaputt: aus).
"""
from __future__ import annotations

import json
import logging
import os
import stat
import threading

from . import apppaket
from .core import ApiError
from .github import limit_fehler
from .inbox import APP_FELDER
from .store import RECHTE_GRUND

log = logging.getLogger(__name__)

ZUSTAND_DATEI = "app-updates.json"
MAX_ZUSTAND = 1024
BESCHAEFTIGT = "Die App-Updates werden gerade installiert – bitte warten"
_STILL = ("up_to_date", "already_installed")      # inzwischen erledigt: weder installiert noch übrig


def lies_zustand(roh):
    """Bytes von app-updates.json -> automatisch (bool); ValueError, wenn etwas nicht passt (reine Funktion)."""
    if len(roh) > MAX_ZUSTAND:
        raise ValueError("zu groß")
    try:
        obj = json.loads(roh.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ValueError("kein gültiges JSON")
    if (not isinstance(obj, dict) or set(obj) != {"version", "automatisch"} or obj["version"] != 1
            or isinstance(obj["version"], bool) or not isinstance(obj["automatisch"], bool)):
        raise ValueError("erwartet {\"version\": 1, \"automatisch\": true|false}")
    return obj["automatisch"]


class AppUpdates:
    """store: store.Store; apps: meine_apps.InstallierteApps; inbox: inbox.Inbox oder None; darf_laden: Funktion
    ohne Argumente (apt_bedingung.darf_laden; None: immer); offen: Funktion ohne Argumente -> Kennungen der Apps
    mit offener Kachel (None: keine); zustand_pfad: app-updates.json (None: nur im Speicher)."""

    def __init__(self, store, apps, inbox=None, darf_laden=None, offen=None, zustand_pfad=None):
        self.store, self.apps, self.inbox = store, apps, inbox
        self.darf_laden = darf_laden
        self.offen = offen
        self.zustand_pfad = zustand_pfad
        self._zlock = threading.Lock()
        self._lauf = threading.Lock()       # eine Runde oder „Alle installieren“ zur Zeit
        self._thread = False                # läuft ein Thread mit Runden?
        self._nochmal = False               # danach noch eine Runde (Prüfung während einer Runde)
        self._automatisch = self._laden()

    # --- Zustand -------------------------------------------------------------------------------------------
    def _laden(self):
        if not self.zustand_pfad:
            return False
        try:
            fd = os.open(self.zustand_pfad, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return False
        except OSError as e:
            log.warning("%s nicht lesbar (%s) – automatisch aus", ZUSTAND_DATEI, e.strerror or e)
            return False
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                log.warning("%s ist keine normale Datei – automatisch aus", ZUSTAND_DATEI)
                return False
            with os.fdopen(fd, "rb") as f:
                fd = None
                roh = f.read(MAX_ZUSTAND + 1)
        except OSError as e:
            log.warning("%s nicht lesbar (%s) – automatisch aus", ZUSTAND_DATEI, e.strerror or e)
            return False
        finally:
            if fd is not None:
                os.close(fd)
        try:
            return lies_zustand(roh)
        except ValueError as e:
            log.warning("%s ungültig (%s) – automatisch aus", ZUSTAND_DATEI, e)
            return False

    def _speichern(self, an):
        """Atomar schreiben (Aufrufer hält _zlock); Fehler als ApiError 500."""
        if not self.zustand_pfad:
            return
        tmp = self.zustand_pfad + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(json.dumps({"version": 1, "automatisch": an}).encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.zustand_pfad)
        except OSError as e:
            raise ApiError(500, "write_failed", "%s nicht gespeichert: %s" % (ZUSTAND_DATEI, e.strerror or e))

    def automatisch(self):
        with self._zlock:
            return self._automatisch

    def automatisch_setzen(self, an):
        """Option „App-Updates automatisch installieren“. Eingeschaltet: gleich prüfen, die Runde folgt."""
        an = bool(an)
        with self._zlock:
            self._speichern(an)
            self._automatisch = an
        log.info("App-Updates: automatisch %s", "an" if an else "aus")
        if an:
            self.pruefen_starten()
        return self.stand()

    # --- Runden --------------------------------------------------------------------------------------------
    def pruefen_starten(self):
        """Im Hintergrund nachsehen (update.pruefen, Automatik eingeschaltet); ist die Prüfung vollständig, folgt die
        Runde über store.nach_pruefung."""
        def lauf():
            try:
                self.store.updates_pruefen()
            except Exception:                       # der Thread wirft nichts weiter
                log.exception("App-Updates: Prüfung")
        threading.Thread(target=lauf, name="app-updates-pruefen", daemon=True).start()

    def nach_pruefung(self):
        """Store: Prüfung vollständig. Die Runde läuft im eigenen Thread; läuft er schon, folgt genau eine weitere."""
        with self._zlock:
            if self._thread:
                self._nochmal = True
                return
            self._thread = True
        try:
            threading.Thread(target=self._runden, name="app-updates", daemon=True).start()
        except BaseException:
            with self._zlock:
                self._thread = False
            raise

    def _runden(self):
        while True:
            try:
                with self._lauf:                    # wartet, solange „Alle installieren“ läuft
                    self.runde()
            except Exception:                       # der Thread wirft nichts weiter
                log.exception("App-Updates")
            with self._zlock:
                if not self._nochmal:
                    self._thread = False
                    return
                self._nochmal = False

    def _wartend(self, updates=None):
        """Installierbare Updates aus der letzten Prüfung des Stores (oder updates = deren Liste), wie die Inbox sie
        nennt: [{name, repo, titel, von, auf, rechte}], nach Titel sortiert."""
        aus = []
        for u in self.store.updates()["updates"] if updates is None else updates:
            if not u.get("installierbar") or not u.get("manifest"):
                continue                            # nicht installierbar: steht mit Grund im Store, nicht hier
            try:
                alt = self.apps.eintrag(u["name"])["aktuell"]["manifest"]
            except ApiError:
                continue                            # inzwischen entfernt
            aus.append({"name": u["name"], "repo": u["repo"], "titel": u["titel"],
                        "von": u["installiert"]["version"], "auf": u["manifest"]["version"],
                        "rechte": apppaket.rechte_geaendert(alt, u["manifest"])})
        return aus

    def _darf_laden(self):
        if self.darf_laden is None:
            return True
        try:
            return bool(self.darf_laden())
        except Exception as e:  # noqa: BLE001 – im Zweifel laden, wie OS-Updates und apt (apt_bedingung)
            log.warning("Akku nicht lesbar (%s): App-Updates werden trotzdem geladen", e.__class__.__name__)
            return True

    def _offen(self):
        """Kennungen der Apps mit offener Kachel; nicht lesbar -> None (dann nichts automatisch)."""
        if self.offen is None:
            return set()
        try:
            return set(self.offen())
        except Exception as e:  # noqa: BLE001
            log.warning("Offene Kacheln nicht lesbar (%s): keine automatischen App-Updates", e.__class__.__name__)
            return None

    def runde(self):
        """Eine Runde (Aufrufer hält _lauf, außer in Tests): Automatik, dann die Inbox.
        -> {"installiert": [...], "wartet": [...]} (Einträge wie _wartend)."""
        automatisch = self.automatisch()
        installiert, wartet = [], []
        darf = offen = None
        for e in self._wartend():
            if automatisch and not e["rechte"]:
                if darf is None:
                    darf, offen = self._darf_laden(), self._offen()
                if darf and offen is not None and e["name"] not in offen:
                    try:
                        self.store.aktualisieren(e["name"], automatisch=True, nur_gleiche_rechte=True)
                        installiert.append(e)
                        log.info("App-Update automatisch: %s %s -> %s", e["name"], e["von"], e["auf"])
                        continue
                    except ApiError as err:
                        if err.code in _STILL:
                            continue
                        log.warning("App-Update %s nicht automatisch installiert: %s", e["name"], err.message)
                        if err.code == "new_permissions":
                            e = dict(e, rechte=True)
            wartet.append(e)
        if automatisch and wartet and darf is False:
            log.info("App-Updates: Akkubetrieb unter 30 %% – %d warten", len(wartet))
        if self.inbox is not None:
            self.inbox.apps_melden(wartet)
        return {"installiert": installiert, "wartet": wartet}

    # --- Befehle -------------------------------------------------------------------------------------------
    def alle_installieren(self):
        """update.apps_installieren: neu prüfen, dann jedes installierbare Update ohne neue Rechte installieren.
        -> {"installiert": [{name, repo, titel, von, auf, rechte}], "uebrig": [dazu "grund"]}. Läuft schon eine
        Runde: 409 busy. Bricht die Prüfung ab (GitHub-Limit, kein Netz) und ist nichts installiert: dieser Fehler."""
        if not self._lauf.acquire(blocking=False):
            raise ApiError(409, "busy", BESCHAEFTIGT)
        try:
            erg = self.store.updates_pruefen()
            installiert, uebrig = [], []
            for e in self._wartend():
                if e["rechte"]:
                    uebrig.append(dict(e, grund=RECHTE_GRUND))
                    continue
                try:
                    self.store.aktualisieren(e["name"], nur_gleiche_rechte=True)
                    installiert.append(e)
                except ApiError as err:
                    if err.code in _STILL:
                        continue
                    uebrig.append(dict(e, rechte=err.code == "new_permissions", grund=err.message))
            if self.inbox is not None:
                self.inbox.apps_melden([{k: e[k] for k in APP_FELDER} for e in uebrig])
        finally:
            self._lauf.release()
        log.info("Alle App-Updates: %d installiert, %d übrig", len(installiert), len(uebrig))
        if not installiert and "limit_warten" in erg:
            warten = erg["limit_warten"]
            if isinstance(warten, int) and not isinstance(warten, bool) and warten > 0:
                raise limit_fehler(warten)
            raise ApiError(429, "rate_limited", "GitHub-Limit erreicht – bitte später noch einmal versuchen")
        if not installiert and "fehler" in erg:
            raise ApiError(502, "github_unreachable", erg["fehler"])
        return {"installiert": installiert, "uebrig": uebrig}

    def stand(self):
        """Für Einstellungen › Updates: Option, wie viele installierbare Updates warten (Stand der letzten Prüfung
        des Stores), davon mit neuen Rechten, ob gerade installiert wird und ob der Store seit dem Start des Daemons
        geprüft hat (bekannt; die Liste hält er nur im Speicher)."""
        erg = self.store.updates()
        wartend = self._wartend(erg["updates"])
        return {"automatisch": self.automatisch(), "ausstehend": len(wartend),
                "rechte": sum(1 for e in wartend if e["rechte"]), "laeuft": self._lauf.locked(),
                "bekannt": erg["nr"] > 0}
