"""Inbox (Updater U6b, PLAN.md 3g): Nachrichten des Systems, gezeigt in einer System-Kachel (Rolle inbox).

Nur der Daemon schreibt hinein, nie eine Seite:
- "os": Eine neue OS-Version ist aktiv. Erkannt beim Start: Die Version, aus der der Daemon läuft, ist höher als
  beim letzten Start. Dazu ihr Changelog (CHANGELOG.json im Versionsordner, geprüft mit ospaket.lies_changelog wie
  im Einstellungs-Dienst). Fehlt er oder ist er ungültig, steht nur die Version da.
- "debian": Ein Debian-Punkt-Update ist installiert (/etc/debian_version höher als beim letzten Start, etwa 13.8 ->
  13.9). Den kurzen Text dazu hat die Kachel fest, auf Deutsch und Englisch.
- "neustart": „Neustart empfohlen“ (neustart.py). Nicht gespeichert, sondern bei jeder Abfrage aus dem Stand
  abgeleitet: Die Nachricht bleibt bis zum Neustart und lässt sich nicht entfernen.
- "sprung": Eine neue Debian-Hauptversion ist erschienen (sprung.py, Updater U7a), einmal je Codename
  (sprung_angeboten). Ob das Gerät bereit wäre (freier Platz, Netzteil), steht nicht im Zustand: liste() rechnet es
  bei jeder Abfrage neu (bereitschaft). Das Upgrade selbst gibt es nicht.
- "apps": Gesammelte App-Updates (appupdates.py, Updater U7b), höchstens eine solche Nachricht. Der Store prüft
  täglich; eine neue, ungelesene Nachricht gibt es höchstens einmal je WOCHE und nur, wenn etwas dabei ist, das die
  letzte noch nicht nannte (apps_angeboten: Zeit und kennung@version). Dazwischen ändert sich nur die Liste der
  vorhandenen Nachricht, still. liste() zeigt nur, was noch neuer ist als die installierte Version (apps_liste);
  ist alles installiert, verschwindet die Nachricht.
Beim allerersten Start merkt sich die Inbox nur die Versionen: kein „Was ist neu?“ direkt nach der Installation.
Nach einem Rücksprung auf eine ältere Version kommt keine Nachricht (das steht im Verlauf der Updates), und
Nachrichten "os" zu höheren Versionen fallen weg: Sie beschrieben eine Version, die nicht mehr läuft.
Den Hinweis „Was ist neu?“ (hinweis.py) gibt es einmal je OS-Version: hinweis_faellig und hinweis_gemerkt.

Zustand inbox.json im Zustandsverzeichnis: 0600, atomar, ohne Verweisen zu folgen, beim Laden streng geprüft
(kaputt: beginnt leer). Höchstens 50 Nachrichten; die ältesten fallen weg. Die Kachel zeigt alles nur als Text.
"""
from __future__ import annotations

import json
import logging
import os
import re
import stat
import threading
import time

from . import apppaket, ospaket
from .core import ApiError

log = logging.getLogger(__name__)

ZUSTAND_DATEI = "inbox.json"
DEBIAN_VERSION = "/etc/debian_version"
MAX_NACHRICHTEN = 50
MAX_ZUSTAND = 256 * 1024
TAKT = 300.0            # so oft prüft der Wächter, ob sich die Zahl der ungelesenen geändert hat (Punkt in der Leiste)
ARTEN = ("os", "debian", "sprung", "apps")
WOCHE = 7 * 24 * 3600   # App-Updates (U7b): höchstens so oft eine neue Nachricht
MAX_APP_UPDATES = 50
APP_FELDER = ("name", "repo", "titel", "von", "auf", "rechte")
_DEBIAN = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,3}){0,2}")
_CODENAME = re.compile(r"[a-z]{2,24}")
_KENNUNG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_ID = re.compile(r"(?:os|debian|sprung|apps)-[0-9a-z.+~-]{1,60}")
_SCHLUESSEL = ("nachrichten", "os_version", "debian_version", "neustart_gelesen", "hinweis_gezeigt",
               "sprung_angeboten", "apps_angeboten")


def lies_debian(text):
    """Inhalt von /etc/debian_version -> "13.8" oder None (etwa "trixie/sid" auf testing): reine Funktion."""
    v = (text or "").strip()
    return v if _DEBIAN.fullmatch(v) else None


def debian_ordnung(v):
    return tuple(int(x) for x in v.split("."))


def leerer_zustand():
    return {"nachrichten": [], "os_version": None, "debian_version": None, "neustart_gelesen": None,
            "hinweis_gezeigt": None, "sprung_angeboten": None, "apps_angeboten": None}


def _zahl_ok(z):
    return isinstance(z, int) and not isinstance(z, bool) and 0 <= z < 2 ** 40


def pruefe_app_update(u):
    """Ein Eintrag einer Nachricht "apps" -> geprüfte Kopie; ValueError, wenn etwas nicht passt (reine Funktion).
    {name: Kennung, repo: besitzer/repo (die Kennung muss dazu passen), titel: Name aus dem Manifest der
    installierten Version, von: installierte Version, auf: neuere Version, rechte: Domains geändert oder
    WebAssembly neu (dann nur einzeln im App-Store)}."""
    if not isinstance(u, dict) or set(u) != set(APP_FELDER):
        raise ValueError("App-Update: falsche Felder")
    if not (isinstance(u["name"], str) and _KENNUNG.fullmatch(u["name"])):
        raise ValueError("App-Update: name ungültig")
    try:
        besitzer, repo = apppaket.repo_teile(u["repo"])
    except apppaket.PaketFehler:
        raise ValueError("App-Update: repo ungültig")
    if u["repo"] != "%s/%s" % (besitzer, repo) or apppaket.kennung(besitzer, repo) != u["name"]:
        raise ValueError("App-Update: repo passt nicht zur Kennung")
    t = u["titel"]
    if not (isinstance(t, str) and 0 < len(t) <= apppaket.MAX_NAME and t == t.strip() and t.isprintable()):
        raise ValueError("App-Update: titel ungültig")
    if not (apppaket.gueltige_version(u["von"]) and apppaket.gueltige_version(u["auf"])):
        raise ValueError("App-Update: Version ungültig")
    if not apppaket.neuer(u["auf"], u["von"]):
        raise ValueError("App-Update: auf ist nicht neuer als von")
    if not isinstance(u["rechte"], bool):
        raise ValueError("App-Update: rechte muss true oder false sein")
    return {k: u[k] for k in APP_FELDER}


def _app_stand(s):
    """"kennung@version" (apps_angeboten) gültig?"""
    if not isinstance(s, str) or s.count("@") != 1:
        return False
    k, v = s.split("@")
    return bool(_KENNUNG.fullmatch(k)) and apppaket.gueltige_version(v)


def pruefe_nachricht(n):
    """Gespeicherte Nachricht -> geprüfte Kopie; ValueError, wenn etwas nicht passt (reine Funktion)."""
    if not isinstance(n, dict) or n.get("art") not in ARTEN:
        raise ValueError("Nachricht: art muss os, debian, sprung oder apps sein")
    gemeinsam = {"id", "art", "zeit", "gelesen"}
    if n["art"] == "os":
        erlaubt, pflicht = gemeinsam | {"version", "punkte", "details"}, gemeinsam | {"version", "punkte"}
    elif n["art"] == "sprung":
        erlaubt = pflicht = gemeinsam | {"codename", "version", "von"}
    elif n["art"] == "apps":
        erlaubt = pflicht = gemeinsam | {"updates"}
    else:
        erlaubt = pflicht = gemeinsam | {"von", "nach"}
    if set(n) - erlaubt or not pflicht <= set(n):
        raise ValueError("Nachricht %s: falsche Felder" % n["art"])
    if not (isinstance(n["id"], str) and _ID.fullmatch(n["id"])) or not _zahl_ok(n["zeit"]) \
            or not isinstance(n["gelesen"], bool):
        raise ValueError("Nachricht: id, zeit oder gelesen ungültig")
    aus = {"id": n["id"], "art": n["art"], "zeit": n["zeit"], "gelesen": n["gelesen"]}
    if n["art"] == "os":
        if not ospaket.gueltige_version(n["version"]) or n["id"] != "os-" + n["version"]:
            raise ValueError("Nachricht os: Version ungültig")
        punkte = n["punkte"]
        if not isinstance(punkte, list):
            raise ValueError("Nachricht os: punkte muss eine Liste sein")
        if punkte or "details" in n:
            cl = {"version": n["version"], "punkte": punkte}
            if "details" in n:
                cl["details"] = n["details"]
            try:
                cl = ospaket.pruefe_changelog(cl, n["version"])
            except ospaket.PaketFehler as e:
                raise ValueError("Nachricht os: %s" % e)
            aus.update(cl)
        else:
            aus.update(version=n["version"], punkte=[])
    elif n["art"] == "sprung":
        for k in ("codename", "von"):
            if not (isinstance(n[k], str) and _CODENAME.fullmatch(n[k])):
                raise ValueError("Nachricht sprung: %s ungültig" % k)
        if n["version"] is not None and not (isinstance(n["version"], str) and _DEBIAN.fullmatch(n["version"])):
            raise ValueError("Nachricht sprung: version ungültig")
        if n["id"] != "sprung-" + n["codename"] or n["codename"] == n["von"]:
            raise ValueError("Nachricht sprung: id oder von passt nicht")
        aus.update(codename=n["codename"], version=n["version"], von=n["von"])
    elif n["art"] == "apps":
        liste = n["updates"]
        if not isinstance(liste, list) or not 0 < len(liste) <= MAX_APP_UPDATES:
            raise ValueError("Nachricht apps: 1 bis %d Updates erwartet" % MAX_APP_UPDATES)
        updates = [pruefe_app_update(u) for u in liste]
        if len({u["name"] for u in updates}) != len(updates):
            raise ValueError("Nachricht apps: App doppelt")
        if n["id"] != "apps-%d" % n["zeit"]:
            raise ValueError("Nachricht apps: id passt nicht")
        aus["updates"] = updates
    else:
        for k in ("von", "nach"):
            if not (isinstance(n[k], str) and _DEBIAN.fullmatch(n[k])):
                raise ValueError("Nachricht debian: %s ungültig" % k)
        if n["id"] != "debian-" + n["nach"]:
            raise ValueError("Nachricht debian: id passt nicht")
        aus.update(von=n["von"], nach=n["nach"])
    return aus


def pruefe_zustand(obj):
    """inbox.json -> geprüfter Zustand; ValueError, wenn etwas nicht passt. Fehlende Schlüssel: Standard."""
    if not isinstance(obj, dict) or set(obj) - set(_SCHLUESSEL):
        raise ValueError("unbekannte Schlüssel")
    z = leerer_zustand()
    liste = obj.get("nachrichten", [])
    if not isinstance(liste, list) or len(liste) > MAX_NACHRICHTEN:
        raise ValueError("nachrichten: Liste mit höchstens %d Einträgen erwartet" % MAX_NACHRICHTEN)
    z["nachrichten"] = [pruefe_nachricht(n) for n in liste]
    if len({n["id"] for n in z["nachrichten"]}) != len(z["nachrichten"]):
        raise ValueError("nachrichten: id doppelt")
    if sum(1 for n in z["nachrichten"] if n["art"] == "apps") > 1:
        raise ValueError("nachrichten: höchstens eine Nachricht apps")
    v = obj.get("os_version")
    if v is not None and not ospaket.gueltige_version(v):
        raise ValueError("os_version ungültig")
    d = obj.get("debian_version")
    if d is not None and not (isinstance(d, str) and _DEBIAN.fullmatch(d)):
        raise ValueError("debian_version ungültig")
    g = obj.get("neustart_gelesen")
    if g is not None and not _zahl_ok(g):
        raise ValueError("neustart_gelesen ungültig")
    h = obj.get("hinweis_gezeigt")
    if h is not None and not ospaket.gueltige_version(h):
        raise ValueError("hinweis_gezeigt ungültig")
    s = obj.get("sprung_angeboten")
    if s is not None and not (isinstance(s, str) and _CODENAME.fullmatch(s)):
        raise ValueError("sprung_angeboten ungültig")
    a = obj.get("apps_angeboten")
    if a is not None:
        if (not isinstance(a, dict) or set(a) != {"zeit", "updates"} or not _zahl_ok(a["zeit"])
                or not isinstance(a["updates"], list) or len(a["updates"]) > MAX_APP_UPDATES
                or not all(_app_stand(x) for x in a["updates"])):
            raise ValueError("apps_angeboten ungültig")
        a = {"zeit": a["zeit"], "updates": list(a["updates"])}
    z.update(os_version=v, debian_version=d, neustart_gelesen=g, hinweis_gezeigt=h, sprung_angeboten=s,
             apps_angeboten=a)
    return z


def _klein_lesen(pfad, grenze):
    """Bytes einer normalen Datei (höchstens grenze, ohne Verweisen zu folgen) oder None."""
    try:
        fd = os.open(pfad, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        with os.fdopen(fd, "rb") as f:
            fd = None
            daten = f.read(grenze + 1)
    except OSError:
        return None
    finally:
        if fd is not None:
            os.close(fd)
    return daten if len(daten) <= grenze else None


class Inbox:
    """pfad: inbox.json (None: nur im Speicher). os_version: Version, aus der der Daemon läuft (None in der
    Entwicklung). changelog_pfad: CHANGELOG.json dieser Version. neustart: neustart.Neustart oder None.
    bei_aenderung: wird ohne Lock aufgerufen, wenn sich die Zahl der ungelesenen ändern kann (core.notify).
    bereitschaft: Funktion ohne Argumente -> sprung.bereitschaft(...) für das Angebot eines Sprungs (None: ohne).
    apps_liste: Funktion ohne Argumente -> installierte Apps (meine_apps.liste: name, repo, version), damit die
    Nachricht "apps" nur zeigt, was noch nicht installiert ist (None: ungefiltert)."""

    def __init__(self, pfad=None, os_version=None, changelog_pfad=None, debian_pfad=DEBIAN_VERSION, neustart=None,
                 uhr=time.time, bei_aenderung=None, bereitschaft=None, apps_liste=None):
        self.pfad = pfad
        self.os_version = os_version
        self.changelog_pfad = changelog_pfad
        self.debian_pfad = debian_pfad
        self.neustart = neustart
        self.uhr = uhr
        self.bei_aenderung = bei_aenderung
        self.bereitschaft = bereitschaft
        self.apps_liste = apps_liste
        self._lock = threading.Lock()
        self._z = self._laden()
        self._zuletzt_gemeldet = None

    # --- Zustand -------------------------------------------------------------------------------------------
    def _laden(self):
        if not self.pfad:
            return leerer_zustand()
        roh = None
        try:
            fd = os.open(self.pfad, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return leerer_zustand()
        except OSError as e:
            log.warning("%s nicht lesbar (%s) – beginnt leer", ZUSTAND_DATEI, e.strerror or e)
            return leerer_zustand()
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                log.warning("%s ist keine normale Datei – beginnt leer", ZUSTAND_DATEI)
                return leerer_zustand()
            with os.fdopen(fd, "rb") as f:
                fd = None
                roh = f.read(MAX_ZUSTAND + 1)
        except OSError as e:
            log.warning("%s nicht lesbar (%s) – beginnt leer", ZUSTAND_DATEI, e.strerror or e)
            return leerer_zustand()
        finally:
            if fd is not None:
                os.close(fd)
        try:
            if len(roh) > MAX_ZUSTAND:
                raise ValueError("zu groß")
            return pruefe_zustand(json.loads(roh.decode("utf-8")))
        except (UnicodeDecodeError, ValueError, RecursionError) as e:
            log.warning("%s ungültig (%s) – beginnt leer", ZUSTAND_DATEI, e)
            return leerer_zustand()

    def _speichern(self):
        """Atomar schreiben (Aufrufer hält _lock). Fehler nur ins Log."""
        if not self.pfad:
            return
        tmp = self.pfad + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(json.dumps(self._z, ensure_ascii=False).encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.pfad)
        except OSError as e:
            log.error("%s nicht gespeichert: %s", ZUSTAND_DATEI, e.strerror or e)

    def _hinzu(self, n):
        """Nachricht ans Ende (Aufrufer hält _lock); gleiche id ersetzt, die ältesten fallen weg."""
        liste = [m for m in self._z["nachrichten"] if m["id"] != n["id"]] + [pruefe_nachricht(n)]
        self._z["nachrichten"] = liste[-MAX_NACHRICHTEN:]

    # --- Beim Start ------------------------------------------------------------------------------------------
    def beim_start(self):
        """Neue OS-Version oder Debian-Punkt-Update seit dem letzten Start? Dann eine Nachricht. -> neue Nachrichten"""
        debian = lies_debian((_klein_lesen(self.debian_pfad, 64) or b"").decode("ascii", "replace"))
        neu = []
        with self._lock:
            z, geaendert = self._z, False
            v = self.os_version
            if v and ospaket.gueltige_version(v) and v != z["os_version"]:
                if z["os_version"] is not None and ospaket.ordnung(v) > ospaket.ordnung(z["os_version"]):
                    neu.append(self._os_nachricht(v))
                z["os_version"], geaendert = v, True
            if v and ospaket.gueltige_version(v):
                # Rücksprung (Starter oder „Zur vorherigen Version“): „Neu in Version X“ gilt nicht mehr
                weg = [n["id"] for n in z["nachrichten"]
                       if n["art"] == "os" and ospaket.ordnung(n["version"]) > ospaket.ordnung(v)]
                if weg:
                    z["nachrichten"] = [n for n in z["nachrichten"] if n["id"] not in weg]
                    geaendert = True
                    log.info("Inbox: %s entfernt (läuft nicht mehr, aktiv ist %s)", ", ".join(weg), v)
            if debian and debian != z["debian_version"]:
                alt = z["debian_version"]
                if alt is not None and debian_ordnung(debian) > debian_ordnung(alt):
                    neu.append({"id": "debian-" + debian, "art": "debian", "zeit": int(self.uhr()),
                                "gelesen": False, "von": alt, "nach": debian})
                z["debian_version"], geaendert = debian, True
            for n in neu:
                self._hinzu(n)
            if geaendert:
                self._speichern()
        if neu:
            log.info("Inbox: %s", ", ".join(n["id"] for n in neu))
        return neu

    def _os_nachricht(self, version):
        n = {"id": "os-" + version, "art": "os", "zeit": int(self.uhr()), "gelesen": False, "version": version,
             "punkte": []}
        daten = _klein_lesen(self.changelog_pfad, ospaket.MAX_CHANGELOG) if self.changelog_pfad else None
        if daten is None:
            log.warning("Inbox: kein Changelog für %s", version)
            return n
        try:
            n.update(ospaket.lies_changelog(daten, version))
        except ospaket.PaketFehler as e:
            log.warning("Inbox: Changelog von %s ungültig (%s)", version, e)
        return n

    # --- Abfragen und Befehle --------------------------------------------------------------------------------
    def _neustart(self):
        if self.neustart is None:
            return None
        try:
            st = self.neustart.stand()
        except Exception as e:                    # lesen darf die Inbox nie lahmlegen
            log.warning("Inbox: Neustart-Stand nicht lesbar (%s)", e)
            return None
        return st if st.get("empfohlen") and st.get("seit") is not None else None

    def _bereit(self):
        if self.bereitschaft is None:
            return None
        try:
            return self.bereitschaft()
        except Exception as e:                    # lesen darf die Inbox nie lahmlegen
            log.warning("Inbox: Bereitschaft für den Sprung nicht lesbar (%s)", e)
            return None

    def _apps_filtern(self, alle):
        """Nachricht "apps": nur Updates, die noch neuer sind als die installierte Version (von = installierte);
        bleibt keins, fällt sie weg. Sind die Apps nicht lesbar, bleibt sie ungefiltert."""
        if self.apps_liste is None or not any(n["art"] == "apps" for n in alle):
            return alle
        try:
            apps = {a["name"]: a for a in self.apps_liste()}
        except Exception as e:                    # lesen darf die Inbox nie lahmlegen
            log.warning("Inbox: installierte Apps nicht lesbar (%s)", e)
            return alle
        aus = []
        for n in alle:
            if n["art"] == "apps":
                rest = [dict(u, von=apps[u["name"]]["version"]) for u in n["updates"]
                        if u["name"] in apps and apps[u["name"]]["repo"].lower() == u["repo"].lower()
                        and apppaket.neuer(u["auf"], apps[u["name"]]["version"])]
                if not rest:
                    continue
                n = dict(n, updates=rest)
            aus.append(n)
        return aus

    def liste(self):
        """-> {"nachrichten": neueste zuerst, „Neustart empfohlen“ ganz oben, "ungelesen": Zahl}. Das Angebot eines
        Sprungs bekommt "bereit" (sprung.bereitschaft), jedes Mal neu gerechnet; die Nachricht "apps" nur noch
        nicht installierte Updates (_apps_filtern)."""
        st = self._neustart()
        with self._lock:
            alle = [dict(n) for n in reversed(self._z["nachrichten"])]
            gelesen_bis = self._z["neustart_gelesen"]
        alle = self._apps_filtern(alle)
        if any(n["art"] == "sprung" for n in alle):
            bereit = self._bereit()
            for n in alle:
                if n["art"] == "sprung":
                    n["bereit"] = bereit
        if st:
            alle.insert(0, {"id": "neustart", "art": "neustart", "zeit": st["seit"], "gelesen": gelesen_bis == st["seit"],
                            "sicherheit": st["sicherheit"], "pakete": st["pakete"], "system": st["system"]})
        return {"nachrichten": alle, "ungelesen": sum(1 for n in alle if not n["gelesen"])}

    def ungelesen(self):
        """Für die Leiste (extra_state "inbox"): {"ungelesen": Zahl}."""
        return {"ungelesen": self.liste()["ungelesen"]}

    def gelesen(self):
        """Alles als gelesen markieren (die Kachel ruft das, sobald sie die Nachrichten zeigt)."""
        st = self._neustart()
        with self._lock:
            geaendert = False
            for n in self._z["nachrichten"]:
                if not n["gelesen"]:
                    n["gelesen"], geaendert = True, True
            if st and self._z["neustart_gelesen"] != st["seit"]:
                self._z["neustart_gelesen"], geaendert = st["seit"], True
            if geaendert:
                self._speichern()
        if geaendert:
            self._melden()
        return self.liste()

    def entfernen(self, kennung):
        if kennung == "neustart":
            raise ApiError(409, "not_possible", "„Neustart empfohlen“ bleibt bis zum Neustart")
        with self._lock:
            vorher = len(self._z["nachrichten"])
            self._z["nachrichten"] = [n for n in self._z["nachrichten"] if n["id"] != kennung]
            if len(self._z["nachrichten"]) == vorher:
                raise ApiError(404, "not_found", "Diese Nachricht gibt es nicht (mehr)")
            self._speichern()
        self._melden()
        return self.liste()

    # --- Großer Sprung (sprung.py) ----------------------------------------------------------------------------
    def sprung_anbieten(self, codename, version, von):
        """Angebot einer neuen Debian-Hauptversion: einmal je Codename, auch wenn die Nachricht entfernt wurde.
        -> True, wenn die Nachricht neu ist."""
        n = {"id": "sprung-%s" % codename, "art": "sprung", "zeit": int(self.uhr()), "gelesen": False,
             "codename": codename, "version": version, "von": von}
        try:
            pruefe_nachricht(n)
        except ValueError as e:
            log.warning("Inbox: Angebot für %s ungültig (%s)", ascii(codename), e)
            return False
        with self._lock:
            if self._z["sprung_angeboten"] == codename:
                return False
            self._hinzu(n)
            self._z["sprung_angeboten"] = codename
            self._speichern()
        self._melden()
        return True

    # --- Gesammelte App-Updates (appupdates.py) ------------------------------------------------------------
    def apps_melden(self, updates):
        """Nach einer vollständigen Prüfung: updates = alle App-Updates, die noch warten
        ([{name, repo, titel, von, auf, rechte}], so gezeigt). Ergebnis:
        "neu": neue, ungelesene Nachricht (ersetzt die vorige) – nur wenn etwas dabei ist, das die letzte noch nicht
               nannte (kennung@version), und die letzte mindestens eine WOCHE her ist (Uhr zurückgestellt: auch);
        "aktualisiert": die vorhandene Nachricht zeigt still diese Liste (bleibt gelesen oder ungelesen);
        "gleich", "wartet" (Neues, aber noch keine Woche und keine Nachricht da), "bekannt" (nichts Neues, die
        Nachricht wurde entfernt), "entfernt" (nichts wartet mehr) oder "leer"."""
        geprueft, namen = [], set()
        for u in updates:
            try:
                u = pruefe_app_update(u)
            except ValueError as e:
                log.warning("Inbox: App-Update %s nicht gemeldet (%s)",
                            ascii(u.get("name") if isinstance(u, dict) else u), e)
                continue
            if u["name"] not in namen and len(geprueft) < MAX_APP_UPDATES:
                namen.add(u["name"])
                geprueft.append(u)
        jetzt = max(0, int(self.uhr()))
        with self._lock:
            z = self._z
            alt = next((n for n in z["nachrichten"] if n["art"] == "apps"), None)
            if not geprueft:
                if alt is None:
                    return "leer"
                z["nachrichten"] = [n for n in z["nachrichten"] if n["art"] != "apps"]
                ergebnis = "entfernt"
            else:
                staende = sorted("%s@%s" % (u["name"], u["auf"]) for u in geprueft)
                angeboten = z["apps_angeboten"]
                neues = angeboten is None or bool(set(staende) - set(angeboten["updates"]))
                faellig = angeboten is None or not 0 <= jetzt - angeboten["zeit"] < WOCHE
                if neues and faellig:
                    z["nachrichten"] = [n for n in z["nachrichten"] if n["art"] != "apps"]
                    self._hinzu({"id": "apps-%d" % jetzt, "art": "apps", "zeit": jetzt, "gelesen": False,
                                 "updates": geprueft})
                    z["apps_angeboten"] = {"zeit": jetzt, "updates": staende}
                    ergebnis = "neu"
                elif alt is not None and alt["updates"] != geprueft:
                    alt["updates"] = geprueft
                    ergebnis = "aktualisiert"
                elif alt is not None:
                    return "gleich"
                else:
                    return "wartet" if neues else "bekannt"
            self._speichern()
        log.info("Inbox: App-Updates %s (%d)", ergebnis, len(geprueft))
        self._melden()
        return ergebnis

    # --- Hinweis „Was ist neu?“ (hinweis.py) -------------------------------------------------------------
    def hinweis_faellig(self):
        """Version für den Hinweis oder None: Die Nachricht zur aktiven OS-Version ist da und ungelesen, und der
        Hinweis für diese Version wurde noch nicht gezeigt."""
        with self._lock:
            v = self._z["os_version"]
            if not v or v != self.os_version or self._z["hinweis_gezeigt"] == v:
                return None
            n = next((n for n in self._z["nachrichten"] if n["id"] == "os-" + v), None)
            return v if n is not None and not n["gelesen"] else None

    def hinweis_gemerkt(self, version):
        """Der Hinweis für version ist erschienen: nie wieder (gespeichert)."""
        with self._lock:
            if self._z["hinweis_gezeigt"] != version:
                self._z["hinweis_gezeigt"] = version
                self._speichern()

    # --- Punkt in der Leiste -----------------------------------------------------------------------------------
    def _melden(self):
        self._zuletzt_gemeldet = self.ungelesen()["ungelesen"]
        if self.bei_aenderung:
            self.bei_aenderung()

    def pruefen_und_melden(self):
        """Hat sich die Zahl der ungelesenen von selbst geändert (etwa: Neustart jetzt empfohlen)? Dann melden."""
        if self.ungelesen()["ungelesen"] != self._zuletzt_gemeldet:
            self._melden()

    def waechter_starten(self, takt=TAKT):
        def lauf():
            while True:
                try:
                    self.pruefen_und_melden()
                except Exception:
                    log.exception("Inbox-Wächter")
                time.sleep(takt)
        threading.Thread(target=lauf, name="inbox-waechter", daemon=True).start()
