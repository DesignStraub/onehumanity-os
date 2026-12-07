"""Installierte Apps (App-Store, PLAN.md 3c, Schritt A2): Ablage, Liste apps.json, Entfernen, Zurücksetzen.

Ablage im Zustandsverzeichnis (in der VM ein eigener Mount mit noexec, nosuid, nodev):
  apps/<kennung>/<version>/   entpackte Dateien (apppaket.entpacken: Dateien 0400, Ordner 0700)
  app-daten/<kennung>/        Daten der App: XDG_DATA_HOME ihrer Webview (localStorage, IndexedDB …), dauerhaft
  apps.json                   Liste: Kennung, Repo, aktuelle und vorherige Version

Eine App läuft als Web-Kachel (cgroup web, Sandbox an, Profil auf tmpfs bis auf die App-Daten), gestartet mit
cog --dir-handler=oneapp:<Ordner der aktuellen Version> unter oneapp://<kennung>/<start>. Der Prozess kann so nur
die Dateien dieser einen Version lesen. Je App höchstens eine Kachel (ein zweites Öffnen holt sie nach vorn):
Zwei Webviews auf einem Datenordner wären nicht sicher.

apps.json (Version 1) wird vor dem Laden vollständig geprüft (jedes Manifest mit apppaket.pruefe_manifest);
eine ungültige Datei wird als apps-ungueltig.json beiseitegelegt, die Meldung steht in fehler:
{"version": 1, "apps": [{"kennung": "max-rechner", "repo": "max/rechner",
  "aktuell": {"tag": "v1.2.0", "sha256": "<64 Hex-Zeichen>", "manifest": {…geprüftes Manifest…}},
  "vorher": null}]}
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time

from . import apppaket
from .core import ApiError, bad_request, not_found
from .urlcheck import app_url, gueltige_kennung

log = logging.getLogger("onehumanity_os.meine_apps")

VERSION = 1
DATEI = "apps.json"
BEISEITE = "apps-ungueltig.json"
MAX_APPS = 100
MAX_BYTES = 4 * 1024 * 1024      # 100 Apps × 2 Versionen × Manifest bis 16 KB, mit Luft
MAX_TAG = 40
MIME = {".png": "image/png", ".svg": "image/svg+xml", ".webp": "image/webp"}
_SHA256 = re.compile(r"[0-9a-f]{64}")
_SCHLUESSEL = frozenset(("kennung", "repo", "aktuell", "vorher"))
_VERSION_SCHLUESSEL = frozenset(("tag", "sha256", "manifest"))


class DateiFehler(ValueError):
    pass


def _ohne_doppelte(paare):
    out = {}
    for k, v in paare:
        if k in out:
            raise DateiFehler("doppelter Schlüssel: %s" % k)
        out[k] = v
    return out


def _keine_konstante(name):
    raise DateiFehler("ungültige Zahl: %s" % name)


def json_laden(raw):
    """Größe, UTF-8, JSON ohne doppelte Schlüssel und ohne NaN/Infinity."""
    if len(raw) > MAX_BYTES:
        raise DateiFehler("Datei zu groß")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=_ohne_doppelte, parse_constant=_keine_konstante)
    except UnicodeDecodeError:
        raise DateiFehler("kein gültiges UTF-8")
    except RecursionError:
        raise DateiFehler("zu tief verschachtelt")
    except DateiFehler:
        raise
    except ValueError as e:
        raise DateiFehler("ungültiges JSON (%s)" % e)


def _pruefe_version(v, wo):
    if not isinstance(v, dict) or set(v) != _VERSION_SCHLUESSEL:
        raise DateiFehler("%s: genau die Schlüssel tag, sha256 und manifest erwartet" % wo)
    if not isinstance(v["sha256"], str) or not _SHA256.fullmatch(v["sha256"]):
        raise DateiFehler("%s.sha256: 64 Hex-Zeichen (klein) erwartet" % wo)
    m = v["manifest"]
    if not isinstance(m, dict):
        raise DateiFehler("%s.manifest: Objekt erwartet" % wo)
    try:
        sauber = apppaket.pruefe_manifest(json.dumps(m, ensure_ascii=False).encode("utf-8"))
    except apppaket.PaketFehler as e:
        raise DateiFehler("%s.manifest: %s" % (wo, e))
    if sauber != m:
        raise DateiFehler("%s.manifest: nicht in geprüfter Form" % wo)
    tag = v["tag"]
    if not isinstance(tag, str) or not 0 < len(tag) <= MAX_TAG or apppaket.version_aus_tag(tag) != m["version"]:
        raise DateiFehler("%s.tag: passt nicht zur Version %s" % (wo, m["version"]))
    return {"tag": tag, "sha256": v["sha256"], "manifest": sauber}


def pruefe_datei(obj):
    """Inhalt von apps.json -> {kennung: Eintrag} (Reihenfolge der Datei). Wirft DateiFehler mit Stelle."""
    if not isinstance(obj, dict) or set(obj) != {"version", "apps"}:
        raise DateiFehler("genau die Schlüssel version und apps erwartet")
    if isinstance(obj["version"], bool) or obj["version"] != VERSION:
        raise DateiFehler("version: muss %d sein" % VERSION)
    if not isinstance(obj["apps"], list) or len(obj["apps"]) > MAX_APPS:
        raise DateiFehler("apps: Liste mit höchstens %d Einträgen erwartet" % MAX_APPS)
    out = {}
    for i, a in enumerate(obj["apps"]):
        wo = "apps[%d]" % i
        if not isinstance(a, dict) or set(a) != _SCHLUESSEL:
            raise DateiFehler("%s: genau die Schlüssel kennung, repo, aktuell und vorher erwartet" % wo)
        try:
            besitzer, repo = apppaket.repo_teile(a["repo"])
        except apppaket.PaketFehler as e:
            raise DateiFehler("%s.repo: %s" % (wo, e))
        if a["repo"] != "%s/%s" % (besitzer, repo):
            raise DateiFehler("%s.repo: Format besitzer/repo erwartet" % wo)
        k = apppaket.kennung(besitzer, repo)
        if a["kennung"] != k:
            raise DateiFehler("%s.kennung: passt nicht zum Repo (erwartet %s)" % (wo, k))
        if k in out:
            raise DateiFehler("%s.kennung: doppelt (%s)" % (wo, k))
        aktuell = _pruefe_version(a["aktuell"], wo + ".aktuell")
        vorher = None if a["vorher"] is None else _pruefe_version(a["vorher"], wo + ".vorher")
        if vorher is not None and vorher["manifest"]["version"] == aktuell["manifest"]["version"]:
            raise DateiFehler("%s.vorher: gleiche Version wie aktuell" % wo)
        out[k] = {"kennung": k, "repo": a["repo"], "aktuell": aktuell, "vorher": vorher}
    return out


def _version(v):
    return v["manifest"]["version"] if v else None


def _loeschen(pfad):
    """Ordner samt Inhalt löschen; nie einem Link folgen. Gibt eine Fehlermeldung zurück oder None."""
    try:
        if os.path.islink(pfad) or not os.path.isdir(pfad):
            os.unlink(pfad)
        else:
            shutil.rmtree(pfad)
    except FileNotFoundError:
        pass
    except OSError as e:
        log.error("Löschen von %s fehlgeschlagen: %s", pfad, e)
        return "%s: %s" % (os.path.basename(pfad), e.strerror or e)
    return None


class InstallierteApps:
    def __init__(self, state_dir):
        self.wurzel = os.path.join(state_dir, "apps")
        self.daten_wurzel = os.path.join(state_dir, "app-daten")
        self.pfad = os.path.join(state_dir, DATEI)
        self.lock = threading.RLock()
        self.fehler = None
        self._apps = {}              # Kennung -> Eintrag (wie in apps.json)
        self._belegt = set()         # Kennungen, an denen gerade installiert oder entfernt wird
        self.stand = 0               # zählt jede Änderung (Suche und Raster zeichnen dann neu)
        self._beobachter = []        # nach jeder Änderung gerufen (beobachten)
        for d in (self.wurzel, self.daten_wurzel):
            os.makedirs(d, mode=0o700, exist_ok=True)
            os.chmod(d, 0o700)
        self._laden()
        self._reste_entfernen()

    # --- Datei -----------------------------------------------------------------------------------------------
    def _laden(self):
        try:
            fd = os.open(self.pfad, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return
        except OSError as e:
            self.fehler = "%s nicht lesbar: %s" % (DATEI, e.strerror)
            return
        with os.fdopen(fd, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
        try:
            self._apps = pruefe_datei(json_laden(raw))
        except DateiFehler as e:
            self.fehler = "Installierte Apps nicht geladen: %s ungültig – %s (beiseitegelegt als %s)" % (
                DATEI, e, BEISEITE)
            log.error("%s", self.fehler)
            try:
                os.replace(self.pfad, os.path.join(os.path.dirname(self.pfad), BEISEITE))
            except OSError:
                pass

    def _schreiben(self):
        """apps.json atomar ersetzen (Aufrufer hält das Lock)."""
        data = {"version": VERSION, "apps": [self._apps[k] for k in self._apps]}
        raw = json.dumps(data, indent=1, ensure_ascii=False).encode("utf-8")
        tmp = self.pfad + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.pfad)
        self.stand += 1
        for fn in self._beobachter:
            try:
                fn()
            except Exception:                    # gespeichert ist schon: ein Beobachter darf das nicht kippen
                log.exception("Beobachter nach Änderung an %s", DATEI)

    def beobachten(self, fn):
        """fn() nach jeder Änderung rufen (z. B. weckt der Store seine Seite). fn läuft unter dem Lock dieser Liste:
        nur kurz, und nichts von hier aufrufen."""
        self._beobachter.append(fn)

    def _aendern(self, kennung, eintrag):
        """Eintrag setzen (None = entfernen) und speichern; schlägt das Speichern fehl, bleibt alles wie vorher."""
        vorher = dict(self._apps)
        if eintrag is None:
            self._apps.pop(kennung, None)
        else:
            self._apps[kennung] = eintrag
        try:
            self._schreiben()
        except OSError as e:
            self._apps = vorher
            raise ApiError(500, "write_failed", "%s nicht gespeichert: %s" % (DATEI, e.strerror or e))

    def _reste_entfernen(self):
        """Zwischenordner abgebrochener Installationen (Absturz, Strom weg) löschen."""
        try:
            namen = os.listdir(self.wurzel)
        except OSError:
            return
        for n in namen:
            p = os.path.join(self.wurzel, n)
            if os.path.isdir(p) and not os.path.islink(p):
                weg = apppaket.reste_entfernen(p)
                if weg:
                    log.info("App %s: %d Rest(e) einer abgebrochenen Installation gelöscht", n, weg)

    # --- Lesen -----------------------------------------------------------------------------------------------
    def _eintrag(self, kennung):
        e = self._apps.get(kennung) if gueltige_kennung(kennung) else None
        if e is None:
            raise not_found("App %r ist nicht installiert" % (kennung,))
        return e

    def eintrag(self, kennung):
        """Kopie des Eintrags (Kennung, Repo, aktuelle und vorherige Version); nicht installiert -> 404."""
        with self.lock:
            return json.loads(json.dumps(self._eintrag(kennung)))

    def vorab(self, repo, tag, sha256):
        """Vor einem Download: Konflikte melden (409) und sagen, ob genau dieses Paket schon da ist.

        Gibt "aktuell" oder "vorher" zurück (gleiches Tag, gleiche Prüfsumme), sonst None. Dieselbe Version mit
        anderem Inhalt wird abgelehnt: Der Ordner einer Version wird nie überschrieben.
        """
        try:
            besitzer, name = apppaket.repo_teile(repo)
            version = apppaket.version_aus_tag(tag)
        except apppaket.PaketFehler as e:
            raise bad_request("bad_params", str(e))
        k = apppaket.kennung(besitzer, name)
        with self.lock:
            e = self._apps.get(k)
            if e is None:
                if len(self._apps) >= MAX_APPS:
                    raise ApiError(409, "too_many_apps", "Höchstens %d Apps" % MAX_APPS)
                return None
            if e["repo"].lower() != ("%s/%s" % (besitzer, name)).lower():
                raise ApiError(409, "app_conflict", "Die Kennung %s gehört schon zur App aus %s" % (k, e["repo"]))
            if k in self._belegt:
                raise ApiError(409, "app_busy", "An dieser App wird gerade gearbeitet – bitte gleich noch einmal")
            for wo in ("aktuell", "vorher"):
                v = e[wo]
                if v is None or _version(v) != version:
                    continue
                if v["tag"] == tag and v["sha256"] == sha256.lower():
                    return wo
                raise ApiError(409, "version_exists", "Version %s ist schon %s, aber mit anderem Inhalt – bitte die "
                               "App erst entfernen" % (version, "installiert" if wo == "aktuell" else
                                                      "als vorherige Version da"))
        return None

    def kennungen(self):
        with self.lock:
            return tuple(self._apps)

    def installiert(self, kennung):
        with self.lock:
            return kennung in self._apps

    def titel(self, kennung):
        with self.lock:
            e = self._apps.get(kennung)
            return e["aktuell"]["manifest"]["name"] if e else None

    def liste(self):
        """Für Suche, App-Raster und CLI, nach Titel sortiert."""
        with self.lock:
            out = [{"name": k, "titel": e["aktuell"]["manifest"]["name"], "repo": e["repo"],
                    "version": _version(e["aktuell"]), "tag": e["aktuell"]["tag"], "vorher": _version(e["vorher"]),
                    "domains": list(e["aktuell"]["manifest"]["domains"]),
                    "oeffnet": apppaket.oeffnet(e["aktuell"]["manifest"])}
                   for k, e in self._apps.items()]
        return sorted(out, key=lambda a: (a["titel"].casefold(), a["name"]))

    def start(self, kennung):
        """Was eine Kachel zum Starten braucht: Adresse, Ordner der aktuellen Version, Datenordner, Titel, ob die
        App WebAssembly nutzen darf ("wasm" im Manifest), den Inhaltsfilter (nur ihre Domains) und welche Typen
        von Dateien sie öffnet ("oeffnet": dann bekommt ihre Kachel einen Eingang, app_eingang)."""
        with self.lock:
            e = self._eintrag(kennung)
            if kennung in self._belegt:
                raise ApiError(409, "app_busy", "Die App wird gerade installiert oder entfernt")
            m = e["aktuell"]["manifest"]
            ordner = os.path.join(self.wurzel, kennung, m["version"])
        if os.path.islink(ordner) or not os.path.isdir(ordner):
            raise ApiError(409, "app_missing", "Die Dateien der App %s fehlen – bitte neu installieren" % m["name"])
        return {"url": app_url(kennung, m["start"]), "ordner": ordner,
                "daten": os.path.join(self.daten_wurzel, kennung), "titel": m["name"], "wasm": m["wasm"],
                "inhaltsfilter": apppaket.inhaltsfilter(m), "oeffnet": apppaket.oeffnet(m)}

    def symbol(self, kennung):
        """Symbol der aktuellen Version: (Bytes, Inhaltstyp). Beim Installieren geprüft (SVG ohne aktive Teile)."""
        with self.lock:
            m = self._eintrag(kennung)["aktuell"]["manifest"]
            pfad = os.path.join(self.wurzel, kennung, m["version"], *m["symbol"].split("/"))
        try:
            fd = os.open(pfad, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            raise not_found("Symbol der App fehlt")
        with os.fdopen(fd, "rb") as f:
            data = f.read(apppaket.MAX_SYMBOL + 1)
        if len(data) > apppaket.MAX_SYMBOL:
            raise ApiError(413, "too_large", "Symbol zu groß")
        return data, MIME[os.path.splitext(m["symbol"])[1].lower()]

    # --- Ändern ----------------------------------------------------------------------------------------------
    def _belegen(self, kennung):
        if kennung in self._belegt:
            raise ApiError(409, "app_busy", "An dieser App wird gerade gearbeitet – bitte gleich noch einmal")
        self._belegt.add(kennung)

    def installieren(self, paket, repo, tag, sha256, erwartet=None, grenzen=None):
        """Paket (Datei) prüfen, entpacken, eintragen. Die bisherige Version wird zur vorherigen, die davor gelöscht.

        repo: besitzer/repo; tag: Release-Tag (Version im Manifest muss passen); sha256: Prüfsumme von GitHub;
        erwartet: das vor der Bestätigung angezeigte Manifest. Gibt eine kurze Zusammenfassung zurück.
        """
        try:
            besitzer, name = apppaket.repo_teile(repo)
            if not isinstance(tag, str) or not 0 < len(tag) <= MAX_TAG:
                raise apppaket.PaketFehler("Release: Tag mit 1 bis %d Zeichen erwartet" % MAX_TAG)
        except apppaket.PaketFehler as e:
            raise bad_request("bad_params", str(e))
        repo = "%s/%s" % (besitzer, name)
        k = apppaket.kennung(besitzer, name)
        with self.lock:
            e = self._apps.get(k)
            if e is not None and e["repo"].lower() != repo.lower():
                raise ApiError(409, "app_conflict", "Die Kennung %s gehört schon zur App aus %s" % (k, e["repo"]))
            if e is None and len(self._apps) >= MAX_APPS:
                raise ApiError(409, "too_many_apps", "Höchstens %d Apps" % MAX_APPS)
            self._belegen(k)
            behalten = {_version(e["aktuell"]), _version(e["vorher"])} if e is not None else set()
        try:
            app_ordner = os.path.join(self.wurzel, k)
            self._verwaiste_entfernen(app_ordner, behalten)
            try:
                erg = apppaket.entpacken(paket, app_ordner, sha256, erwartet=erwartet, tag=tag, grenzen=grenzen)
            except apppaket.PaketFehler as fehler:
                raise ApiError(422, "bad_package", str(fehler))
            neu = {"tag": tag, "sha256": sha256.lower(), "manifest": erg["manifest"]}
            with self.lock:
                e = self._apps.get(k)
                alt = e["vorher"] if e is not None else None
                eintrag = {"kennung": k, "repo": e["repo"] if e is not None else repo, "aktuell": neu,
                           "vorher": e["aktuell"] if e is not None else None}
                try:
                    self._aendern(k, eintrag)
                except ApiError:
                    _loeschen(erg["pfad"])
                    raise
            if alt is not None:
                _loeschen(os.path.join(app_ordner, _version(alt)))
        finally:
            with self.lock:
                self._belegt.discard(k)
        log.info("App %s (%s) %s installiert: %d Dateien, %d Byte", k, repo, _version(neu), erg["dateien"],
                 erg["bytes"])
        return {"name": k, "titel": neu["manifest"]["name"], "version": _version(neu),
                "vorher": _version(eintrag["vorher"]), "dateien": erg["dateien"], "bytes": erg["bytes"]}

    def _verwaiste_entfernen(self, app_ordner, behalten):
        """Alles im Ordner der App, was die Liste nicht nennt (Reste nach Absturz oder kaputter apps.json)."""
        try:
            namen = os.listdir(app_ordner)
        except FileNotFoundError:
            return
        for n in namen:
            if n not in behalten:
                _loeschen(os.path.join(app_ordner, n))

    def entfernen(self, kennung, schliessen=None, warten=10.0):
        """App aus der Liste nehmen und Dateien samt App-Daten löschen.

        schliessen: Funktion, die offene Kacheln der App schließt und deren Prozesse zurückgibt. Gelöscht wird
        erst, wenn diese beendet sind (höchstens `warten` Sekunden): Ein laufender WebKit-Prozess legte sonst
        Teile des Datenordners wieder an.
        """
        with self.lock:
            e = self._eintrag(kennung)
            self._belegen(kennung)
        try:
            prozesse = list(schliessen() or []) if schliessen is not None else []
            ende = time.monotonic() + warten
            for p in prozesse:
                p.warten(max(0.0, ende - time.monotonic()))
            with self.lock:
                self._aendern(kennung, None)
            fehler = [f for f in (_loeschen(os.path.join(self.wurzel, kennung)),
                                  _loeschen(os.path.join(self.daten_wurzel, kennung))) if f]
        finally:
            with self.lock:
                self._belegt.discard(kennung)
        log.info("App %s entfernt", kennung)
        erg = {"entfernt": kennung, "titel": e["aktuell"]["manifest"]["name"]}
        if fehler:
            erg["fehler"] = fehler
        return erg

    def zuruecksetzen(self, kennung, version=None):
        """Vorherige Version wird wieder aktuell (und die aktuelle zur vorherigen: ein zweites Zurück geht vor).
        version: nur, wenn die vorherige Version diese ist (so gilt die Bestätigung genau für das Angezeigte)."""
        with self.lock:
            e = self._eintrag(kennung)
            if kennung in self._belegt:
                raise ApiError(409, "app_busy", "An dieser App wird gerade gearbeitet – bitte gleich noch einmal")
            if e["vorher"] is None:
                raise ApiError(409, "no_previous", "Keine vorherige Version von %s" % e["aktuell"]["manifest"]["name"])
            if version is not None and _version(e["vorher"]) != version:
                raise ApiError(409, "stale", "Inzwischen geändert: Die vorherige Version von %s ist %s, nicht %s" % (
                    e["aktuell"]["manifest"]["name"], _version(e["vorher"]), version))
            self._aendern(kennung, dict(e, aktuell=e["vorher"], vorher=e["aktuell"]))
        log.info("App %s zurückgesetzt auf %s", kennung, _version(e["vorher"]))
        return {"name": kennung, "version": _version(e["vorher"]), "vorher": _version(e["aktuell"])}
