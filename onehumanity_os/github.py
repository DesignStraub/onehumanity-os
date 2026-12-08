"""GitHub-Anbindung des App-Stores (PLAN.md 3c, Schritt A3). Nur der Daemon spricht mit GitHub.

- Nur HTTPS zu festen Hosts (HOSTS). Weiterleitungen nur dorthin (ein Download leitet von github.com auf
  release-assets.githubusercontent.com um), höchstens MAX_WEITER. Kein Proxy, kein Cookie, keine Anmeldung.
- Feste Grenzen für Größe und Zeit jeder Antwort. Ein Download geht in eine Datei, die SHA-256 wird mitgerechnet.
- Ohne Anmeldung erlaubt GitHub 10 Suchen pro Minute und 60 andere API-Abfragen pro Stunde. Antworten bleiben
  ZWISCHENSPEICHER Sekunden gespeichert. Nach einem Limit-Fehler (403/429) fragt der Client bis zum Ende der
  Wartezeit nicht mehr und meldet 429 mit der Wartezeit in Sekunden ("warten").
- Alles von GitHub ist nicht vertrauenswürdig: Die Store-Schicht (store.py) prüft jedes Feld.
- Nur im Profil dev: Basis-Adresse http://127.0.0.1:<port> eines Testservers statt GitHub (testbasis()).
- Auch die OS-Updates (osupdate.py, Updater U5) fragen hierüber: Release-Liste und Dateien eines Releases.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import logging
import re
import ssl
import threading
import time
from collections import OrderedDict
from urllib.parse import quote, urlencode, urljoin, urlsplit

from .apppaket import MANIFEST, MAX_MANIFEST, PAKET_DATEI
from .core import ApiError

log = logging.getLogger(__name__)

API = "https://api.github.com"
WEB = "https://github.com"
RAW = "https://raw.githubusercontent.com"
# API, Downloads (github.com leitet auf release-assets um) und Dateien eines Tags (Manifest)
HOSTS = frozenset(("api.github.com", "github.com", "release-assets.githubusercontent.com",
                   "raw.githubusercontent.com"))
AGENT = "OneHumanityOS-AppStore"        # GitHub verlangt einen User-Agent; nichts Persönliches
API_VERSION = "2022-11-28"
MAX_WEITER = 5
MAX_URL = 8192
MAX_JSON = 2 * 1024 * 1024              # eine Seite Suchtreffer hat etwa 100 KB
ZEIT_API = 20.0                          # Sekunden je Abfrage, von der Verbindung bis zum letzten Byte
ZEIT_LADEN = 300.0                       # ein Paket (höchstens 50 MB)
ZEIT_LESEN = 30.0                        # höchstens so lange ohne ein Byte
STUECK = 64 * 1024
ZWISCHENSPEICHER = 600.0                 # 10 Minuten (Auftrag: Ergebnisse zwischenspeichern)
MAX_SPEICHER = 200
MAX_WARTEN = 3600
TESTSCHALTER = "ONEHUMANITY_TESTSCHALTER_GITHUB"
_TESTBASIS = re.compile(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}")
_ZEICHEN = re.compile(r"[\x21-\x7e]+")
_FEHLT = object()


def testbasis(env):
    """Adresse des Testservers aus der Umgebung: nur im Profil dev und nur http://127.0.0.1:<port>, sonst None."""
    wert = env.get(TESTSCHALTER)
    if not wert:
        return None
    if env.get("ONEHUMANITY_PROFIL") != "dev":
        log.warning("Testschalter %s ignoriert (nur Profil dev)", TESTSCHALTER)
        return None
    if not _TESTBASIS.fullmatch(wert) or int(wert.rsplit(":", 1)[1]) > 65535:
        log.warning("Testschalter %s ignoriert (nur http://127.0.0.1:<port>)", TESTSCHALTER)
        return None
    return wert


def _zeigen(text, laenge=60):
    """Für Meldungen: Angaben von außen nur als druckbares ASCII, gekürzt."""
    s = ascii(text)[1:-1] if isinstance(text, str) else ascii(text)
    return s if len(s) <= laenge else s[:laenge] + "…"


def _dauer(s):
    if s < 90:
        return "1 Sekunde" if s == 1 else "%d Sekunden" % s
    m = (s + 59) // 60
    return "%d Minuten" % m


def nicht_erreichbar(grund):
    return ApiError(502, "github_unreachable", "GitHub nicht erreichbar (%s)" % grund)


def github_fehler(grund):
    return ApiError(502, "github_error", "Unerwartete Antwort von GitHub (%s)" % grund)


def zu_gross(grenze):
    return ApiError(502, "github_too_large", "Antwort von GitHub zu groß (höchstens %d KB)" % (grenze // 1024))


def limit_fehler(warten):
    return ApiError(429, "rate_limited", "GitHub-Limit erreicht – bitte in %s noch einmal versuchen" % _dauer(warten),
                    {"warten": warten})


def json_lesen(daten):
    """JSON von GitHub: UTF-8, ohne NaN/Infinity, nicht zu tief verschachtelt."""
    def konstante(name):
        raise ValueError("Konstante %s" % name)
    try:
        return json.loads(daten.decode("utf-8"), parse_constant=konstante)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise github_fehler("kein gültiges JSON")


class GitHub:
    """Abfragen an GitHub ohne Anmeldung. Thread-sicher; jede Abfrage eine eigene Verbindung."""

    def __init__(self, basis=None, uhr=time.time, ssl_kontext=None):
        if basis is None:
            self.api, self.web, self.raw = API, WEB, RAW
            self._hosts, self._schema = HOSTS, "https"
        else:
            if not _TESTBASIS.fullmatch(basis):
                raise ValueError("Testserver nur unter http://127.0.0.1:<port>")
            # Testserver: ein Host für alles, die Teile über den Pfad getrennt
            self.api, self.web, self.raw = basis + "/api", basis + "/web", basis + "/raw"
            self._hosts, self._schema = frozenset((urlsplit(basis).netloc,)), "http"
        self.test = basis is not None
        self.uhr = uhr
        if ssl_kontext is None:
            ssl_kontext = ssl.create_default_context()      # prüft Zertifikat und Hostnamen
            ssl_kontext.minimum_version = ssl.TLSVersion.TLSv1_2
        self._ssl = ssl_kontext
        self._lock = threading.Lock()
        self._speicher = OrderedDict()      # Adresse -> (Zeitpunkt, Wert)
        self._gesperrt = {}                 # Limit-Gruppe -> Zeitpunkt, bis zu dem nicht gefragt wird
        self.anfragen = 0                   # gesendete Anfragen (Tests, Log)

    # --- Adressen ------------------------------------------------------------------------------------------
    def suche_url(self, q, anzahl):
        return "%s/search/repositories?%s" % (self.api, urlencode({"q": q, "per_page": anzahl}))

    def repo_url(self, besitzer, name):
        return "%s/repos/%s/%s" % (self.api, quote(besitzer, safe=""), quote(name, safe=""))

    def release_url(self, besitzer, name, tag=None):
        basis = self.repo_url(besitzer, name) + "/releases/"
        return basis + ("tags/" + quote(tag, safe="") if tag else "latest")

    def releases_url(self, besitzer, name, anzahl):
        return "%s/releases?%s" % (self.repo_url(besitzer, name), urlencode({"per_page": anzahl}))

    def manifest_url(self, besitzer, name, tag):
        # refs/tags/…: eindeutig das Tag, nie ein gleichnamiger Branch (geprüft: raw.githubusercontent.com, 5.12.)
        return "%s/%s/%s/refs/tags/%s/%s" % (self.raw, quote(besitzer, safe=""), quote(name, safe=""),
                                              quote(tag, safe=""), MANIFEST)

    def datei_url(self, besitzer, name, tag, datei):
        return "%s/%s/%s/releases/download/%s/%s" % (self.web, quote(besitzer, safe=""), quote(name, safe=""),
                                                     quote(tag, safe=""), quote(datei, safe=""))

    def paket_url(self, besitzer, name, tag):
        return self.datei_url(besitzer, name, tag, PAKET_DATEI)

    def repo_seite(self, besitzer, name):
        """Seite des Repos im Browser (store.web_oeffnen ziel=github); beim Testserver dessen /web/…. Keine Abfrage:
        Die Adresse öffnet eine Web-Kachel, der Daemon fragt dort nichts."""
        return "%s/%s/%s" % (self.web, quote(besitzer, safe=""), quote(name, safe=""))

    # --- Abfragen ------------------------------------------------------------------------------------------
    def suche(self, q, anzahl):
        return self.json(self.suche_url(q, anzahl))

    def repo(self, besitzer, name):
        return self.json(self.repo_url(besitzer, name))

    def release(self, besitzer, name, tag=None):
        """Neuestes Release (ohne Entwürfe und Vorabversionen) oder das zum Tag; keins -> None."""
        return self.json(self.release_url(besitzer, name, tag))

    def releases(self, besitzer, name, anzahl=10, frisch=False):
        """Die letzten anzahl Releases, neueste zuerst, auch Vorabversionen (Entwürfe zeigt GitHub ohne Anmeldung
        nicht); Repo fehlt -> None. frisch: nicht aus dem Zwischenspeicher lesen (gemerkt wird trotzdem)."""
        return self.json(self.releases_url(besitzer, name, anzahl), frisch)

    def manifest(self, besitzer, name, tag):
        """onehumanity.json im Repo, Stand des Tags (Bytes); fehlt -> None. Kostet keine API-Abfrage."""
        return self.datei(self.manifest_url(besitzer, name, tag), MAX_MANIFEST)

    def paket_laden(self, besitzer, name, tag, ziel, grenze):
        """onehumanity-app.zip des Releases in die offene Datei ziel; gibt die SHA-256 (Hex) zurück."""
        return self.datei_laden(besitzer, name, tag, PAKET_DATEI, ziel, grenze, "Paket")

    def datei_laden(self, besitzer, name, tag, datei, ziel, grenze, was=None):
        """Datei datei des Releases in die offene Datei ziel, höchstens grenze Bytes; gibt die SHA-256 (Hex) zurück.
        was: Name in der Meldung, wenn die Datei fehlt (sonst datei)."""
        status, _k, sha = self._anfrage(self.datei_url(besitzer, name, tag, datei), grenze, ZEIT_LADEN, ziel=ziel,
                                        accept="application/octet-stream")
        if status == 404:
            raise ApiError(404, "not_found", "%s nicht gefunden (Release gelöscht?)" % (was or _zeigen(datei)))
        if status != 200:
            raise github_fehler("Status %d" % status)
        return sha

    def json(self, url, frisch=False):
        """JSON der API; 404 -> None. Zwischengespeichert, auch 404; frisch: nicht aus dem Speicher lesen."""
        wert = _FEHLT if frisch else self._aus_speicher(url)
        if wert is not _FEHLT:
            return wert
        status, _k, daten = self._anfrage(url, MAX_JSON, ZEIT_API)
        if status == 404:
            wert = None
        elif status == 200:
            wert = json_lesen(daten)
        else:
            raise github_fehler("Status %d" % status)
        self._merken(url, wert)
        return wert

    def datei(self, url, grenze):
        """Datei eines Repos (raw); 404 -> None. Zwischengespeichert."""
        wert = self._aus_speicher(url)
        if wert is not _FEHLT:
            return wert
        status, _k, daten = self._anfrage(url, grenze, ZEIT_API, accept="*/*")
        if status not in (200, 404):
            raise github_fehler("Status %d" % status)
        wert = daten if status == 200 else None
        self._merken(url, wert)
        return wert

    # --- Zwischenspeicher und Limits -----------------------------------------------------------------------
    def _aus_speicher(self, url):
        with self._lock:
            e = self._speicher.get(url)
            if e is None:
                return _FEHLT
            if self.uhr() - e[0] > ZWISCHENSPEICHER:
                del self._speicher[url]
                return _FEHLT
            return e[1]

    def _merken(self, url, wert):
        with self._lock:
            self._speicher.pop(url, None)
            self._speicher[url] = (self.uhr(), wert)
            while len(self._speicher) > MAX_SPEICHER:
                self._speicher.popitem(last=False)

    def leeren(self):
        with self._lock:
            self._speicher.clear()

    def _gruppe(self, url):
        """Limit-Gruppe wie bei GitHub: Suche, übrige API; Downloads und Dateien zählen je für sich."""
        if url.startswith(self.api + "/search/"):
            return "search"
        if url.startswith(self.api + "/"):
            return "core"
        return "raw" if url.startswith(self.raw + "/") else "web"

    def _wartezeit(self, status, kopf):
        """Sekunden bis zur nächsten erlaubten Abfrage, wenn die Antwort ein Limit meldet; sonst None."""
        ra = kopf.get("retry-after", "").strip()
        if ra.isdigit():
            return max(1, min(int(ra), MAX_WARTEN))
        if kopf.get("x-ratelimit-remaining", "").strip() == "0":
            reset = kopf.get("x-ratelimit-reset", "").strip()
            if reset.isdigit():
                return max(1, min(int(reset) - int(self.uhr()), MAX_WARTEN))
            return 60
        return 60 if status == 429 else None      # 403 ohne Limit-Angaben: Zugriff verweigert, kein Limit

    def _limit_pruefen(self, gruppe):
        with self._lock:
            bis = self._gesperrt.get(gruppe)
            if bis is None:
                return
            rest = int(bis - self.uhr() + 0.999)
            if rest <= 0:
                del self._gesperrt[gruppe]
                return
        raise limit_fehler(rest)

    def _sperren(self, gruppe, warten):
        with self._lock:
            self._gesperrt[gruppe] = self.uhr() + warten

    # --- HTTP ----------------------------------------------------------------------------------------------
    def _pruefen(self, url):
        """Nur das eigene Schema, nur erlaubte Hosts, kein Port (außer beim Testserver), keine Anmeldedaten."""
        if len(url) > MAX_URL or not _ZEICHEN.fullmatch(url):
            raise github_fehler("ungültige Adresse")
        try:
            t = urlsplit(url)
            port = t.port
        except ValueError:
            raise github_fehler("ungültige Adresse")
        host = t.hostname or ""
        if t.scheme != self._schema or "@" in t.netloc:
            raise github_fehler("Weiterleitung auf eine nicht erlaubte Adresse (%s)" % _zeigen(t.scheme + "://" + host))
        erlaubt = t.netloc in self._hosts if self.test else (host in self._hosts and port is None
                                                               and t.netloc.lower() == host)
        if not erlaubt:
            raise github_fehler("Weiterleitung zu nicht erlaubtem Host %s" % _zeigen(t.netloc))
        return t

    def _anfrage(self, url, grenze, zeit, ziel=None, accept="application/vnd.github+json"):
        """GET mit Weiterleitungen. Gibt (Status, Kopfzeilen, Bytes) zurück – beim Download (ziel) statt der Bytes
        die SHA-256. Limit -> 429, Netz/Zeit -> 502 github_unreachable, sonst Fehler -> 502 github_error."""
        gruppe = self._gruppe(url)
        self._limit_pruefen(gruppe)
        ende = time.monotonic() + zeit
        for _ in range(MAX_WEITER + 1):
            t = self._pruefen(url)
            rest = ende - time.monotonic()
            if rest <= 0:
                raise nicht_erreichbar("Zeitlimit")
            if t.scheme == "https":
                conn = http.client.HTTPSConnection(t.hostname, t.port, timeout=min(rest, ZEIT_LESEN),
                                                   context=self._ssl)
            else:
                conn = http.client.HTTPConnection(t.hostname, t.port, timeout=min(rest, ZEIT_LESEN))
            try:
                with self._lock:
                    self.anfragen += 1
                conn.request("GET", (t.path or "/") + ("?" + t.query if t.query else ""),
                             headers={"User-Agent": AGENT, "Accept": accept, "X-GitHub-Api-Version": API_VERSION})
                sock = conn.sock
                r = conn.getresponse()
                kopf = {k.lower(): v for k, v in r.getheaders()}
                if r.status in (301, 302, 303, 307, 308):
                    ort = kopf.get("location")
                    if not ort:
                        raise github_fehler("Weiterleitung ohne Ziel")
                    url = urljoin(url, ort.strip())
                    continue
                if r.status in (403, 429):
                    warten = self._wartezeit(r.status, kopf)
                    if warten is not None:
                        self._sperren(gruppe, warten)
                        log.warning("GitHub-Limit (%s): %d s warten", gruppe, warten)
                        raise limit_fehler(warten)
                    raise github_fehler("Zugriff verweigert")
                daten = self._lesen(r, sock, kopf, grenze, ende, ziel if r.status == 200 else None)
                return r.status, kopf, daten
            except (OSError, http.client.HTTPException) as e:     # auch Zeitüberschreitung und TLS-Fehler
                raise nicht_erreichbar(_zeigen(e.__class__.__name__ + (": %s" % e if str(e) else ""), 120))
            finally:
                conn.close()
        raise github_fehler("zu viele Weiterleitungen")

    def _lesen(self, r, sock, kopf, grenze, ende, ziel):
        laenge = kopf.get("content-length")
        if laenge is not None:
            if not laenge.strip().isdigit():
                raise github_fehler("Content-Length")
            if int(laenge) > grenze:
                raise zu_gross(grenze)
        h = hashlib.sha256() if ziel is not None else None
        teile, summe = [], 0
        while True:
            rest = ende - time.monotonic()
            if rest <= 0:
                raise nicht_erreichbar("Zeitlimit")
            if sock is not None:
                sock.settimeout(min(rest, ZEIT_LESEN))     # kein Lesen über das Zeitlimit hinaus
            stueck = r.read1(STUECK)
            if not stueck:
                break
            summe += len(stueck)
            if summe > grenze:
                raise zu_gross(grenze)
            if ziel is not None:
                ziel.write(stueck)
                h.update(stueck)
            else:
                teile.append(stueck)
        return h.hexdigest() if ziel is not None else b"".join(teile)
