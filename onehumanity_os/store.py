"""App-Store (PLAN.md 3c, Schritte A3, A5 und A6): Suchen und Details über GitHub, Installieren und Aktualisieren
aus Releases; Anfragen an die Store-Kachel (A5); Updates (A6).

Suche (seit 8.12., PLAN.md 3l): Ohne Suchwörter zeigt der Store die Apps für One Humanity (Topic onehumanity-app),
mit Suchwörtern ganz GitHub (öffentliche Repos, nicht archiviert). Jeder Treffer hat eine Art: "app" (Topic; nur
diese prüft die Suche auf Release und Manifest, die ersten PRUEFEN), "web" (eine Webseite zum Benutzen: die Homepage
des Repos, nur https mit einem Namen im Netz, oder seine GitHub-Pages-Seite) oder "projekt" (sonst). Webseiten öffnet
store.web_oeffnen als Web-Kachel, aber nur, was Suche oder Details zu diesem Repo gezeigt haben (WEB_ZEIT): Die
Store-Seite nennt nie selbst eine Adresse.

Angebot: Was store.suchen (die ersten PRUEFEN Treffer) oder store.details als installierbar zeigt, merkt sich der
Store ANGEBOT_ZEIT Sekunden: Repo, Tag, SHA-256 des Pakets (GitHubs digest) und das Manifest aus dem Repo.
Installieren geht nur für ein gezeigtes Angebot und nur mit derselben Prüfsumme (app.installieren repo release
sha256). So sind die Bytes über die SHA-256 festgelegt, und das Manifest im Paket muss dem gezeigten gleichen:
Installiert wird genau das, was der Nutzer bestätigt hat.

Alles von GitHub ist nicht vertrauenswürdig: Texte werden gekürzt, Steuer- und Formatzeichen entfernt, Zahlen und
Zeiten geprüft. Die Store-Kachel zeigt Texte nur mit textContent.

Anfrage (A5): store.oeffnen (z. B. „Im App-Store suchen“ in der zentralen Suche) legt fest, was die Store-Kachel
zeigen soll – Suchwörter oder ein Repo. Die Seite holt sie per Long-Poll (GET /api/store/anfrage). Eine frisch
geöffnete Seite übernimmt nur eine Anfrage, die höchstens ANFRAGE_FRISCH Sekunden alt ist: Sie kam mit dem Öffnen.
Eine ältere (Store danach geschlossen) wiederholt sie nicht.

Updates (A6): updates_pruefen fragt für jede installierte App das neueste Release ab – eine API-Abfrage je App,
10 Minuten zwischengespeichert wie alle Antworten; das Manifest eines neueren Releases kommt über
raw.githubusercontent.com (keine API-Abfrage). Ein neueres, installierbares Release wird ein Angebot wie in
store.details; installiert wird erst nach der Bestätigung in der Store-Kachel (app.installieren mit Tag und
Prüfsumme), die bisherige Version bleibt als vorherige. Geprüft wird beim Öffnen der Store-Kachel (store.updates
pruefen=ja) und einmal täglich im Hintergrund (waechter_starten); wann zuletzt, steht in store.json, damit ein
Neustart nicht jedes Mal eine Prüfung auslöst. Älteres als die installierte Version wird nie angeboten.

Gesammelte App-Updates (U7b, appupdates.py) hängen sich an zwei Stellen ein: nach_pruefung() nach jeder
vollständigen Prüfung (Inbox, Automatik) und bei_update(kennung, titel, von, nach, automatisch) nach jedem Update
einer installierten App (Verlauf in Einstellungen › Updates). Beide laufen ohne Lock des Stores.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import time
import unicodedata
from collections import OrderedDict
from urllib.parse import quote, urlsplit

from . import apppaket
from .core import ApiError, bad_request
from .github import github_fehler
from .urlcheck import UrlError, check_url

log = logging.getLogger(__name__)

THEMA = "onehumanity-app"      # Topic der App-Repos; ohne das Topic: „unbekannte Quelle“
TREFFER = 20                   # Treffer je Suche
PRUEFEN = 5                    # so viele Treffer prüft die Suche gleich (PLAN.md 3c, Frage 5)
MAX_SUCHTEXT = 100
MAX_WOERTER = 10
MAX_BESCHREIBUNG = 300
ANGEBOT_ZEIT = 3600.0          # so lange lässt sich ein gezeigtes Release installieren
MAX_ANGEBOTE = 100
ANFRAGE_FRISCH = 30.0          # so lange übernimmt eine eben geöffnete Store-Kachel die Anfrage, mit der sie kam
TAEGLICH = 24 * 3600.0         # Updates (A6): einmal täglich nachsehen, dazu beim Öffnen der Store-Kachel
START_PAUSE = 300.0            # die tägliche Prüfung frühestens so lange nach dem Start des Daemons
NOCHMAL = 3600.0               # so oft sieht der Wächter nach, ob sie fällig ist; nach einem Fehler so viel später
STAND = "store.json"           # {"version": 1, "updates_geprueft": <Unix-Zeit>} im Zustandsverzeichnis
RECHTE_GRUND = "Neue Rechte: bitte einzeln im App-Store bestätigen"
WEB_ZEIT = ANGEBOT_ZEIT        # so lange lässt sich eine gezeigte Webseite öffnen (store.web_oeffnen)
MAX_WEB = 200
MAX_WEBSEITE = 500
# Name im Netz: mindestens zwei Teile, der letzte beginnt mit einem Buchstaben (keine IP-Adresse, auch nicht 127.1)
_HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")
# Namen, die nur im lokalen Netz gelten (oder gelten sollen): .test ist für lokale Entwicklung reserviert, .home und
# .corp sind in Heimnetzen und Firmen verbreitet
_LOKAL = (".localhost", ".local", ".internal", ".lan", ".home.arpa", ".home", ".corp", ".test")
MAX_STAND = 4096
_STEUER = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))
_ZEIT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_KEIN_WORT = re.compile(r"[^\w.+#-]+")


def text(v, laenge):
    """Text von GitHub für die Anzeige: ohne Steuer- und Formatzeichen, Leerraum zusammengefasst, gekürzt."""
    if not isinstance(v, str):
        return None
    s = " ".join("".join(" " if unicodedata.category(c) in _STEUER else c for c in v).split())
    if not s:
        return None
    return s if len(s) <= laenge else s[:laenge - 1].rstrip() + "…"


def zahl(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 10 ** 12 else 0


def zeit(v):
    return v if isinstance(v, str) and _ZEIT.fullmatch(v) else None


def suchtext(eingabe):
    """Eingabe -> Suchwörter für GitHub: nur Wörter aus Buchstaben, Ziffern und . + # - _, klein geschrieben (so
    sind AND, OR und NOT keine Operatoren), ohne führendes - (kein Ausschluss), ohne Qualifier (kein ':')."""
    woerter = [w.lstrip("-") for w in _KEIN_WORT.sub(" ", (eingabe or "").lower()).split()]
    return " ".join([w for w in woerter if w][:MAX_WOERTER])[:MAX_SUCHTEXT].strip()


def lizenz(v):
    if not isinstance(v, dict):
        return None
    spdx = v.get("spdx_id")
    if isinstance(spdx, str) and spdx and spdx != "NOASSERTION":
        return text(spdx, 40)
    return text(v.get("name"), 60)


def homepage(v):
    """Homepage aus dem Repo (trägt der Besitzer frei ein) -> Adresse für eine Web-Kachel oder None. Nur https, ein
    Name im Netz (keine IP-Adresse, nicht localhost, .local und Ähnliches), kein anderer Port als 443, keine
    Zugangsdaten, nichts, was check_url ablehnt."""
    if not isinstance(v, str):
        return None
    v = v.strip()
    if not v or len(v) > MAX_WEBSEITE or not v.lower().startswith("https://"):
        return None
    try:
        url = check_url(v)
        teile = urlsplit(url)
        port = teile.port
    except (UrlError, ValueError):
        return None
    host = (teile.hostname or "").rstrip(".")
    if port not in (None, 443) or not _HOST.fullmatch(host) or ("." + host).endswith(_LOKAL):
        return None
    return url


def webseite(item, besitzer, name):
    """Wo man das Projekt im Browser benutzt: die Homepage, sonst seine GitHub-Pages-Seite (aus den geprüften Namen
    gebaut, wenn GitHub has_pages meldet), sonst None."""
    url = homepage(item.get("homepage"))
    if url is not None:
        return url
    if item.get("has_pages") is True:
        b = besitzer.lower()
        if name.lower() == b + ".github.io":
            return "https://%s.github.io/" % b
        return "https://%s.github.io/%s/" % (b, quote(name, safe=""))
    return None


def treffer(item):
    """Ein Repo aus der API -> geprüfte Felder für die Anzeige; ungültig -> None."""
    if not isinstance(item, dict):
        return None
    try:
        besitzer, name = apppaket.repo_teile(item.get("full_name"))
    except apppaket.PaketFehler:
        return None
    themen = item.get("topics")
    themen = [t for t in themen if isinstance(t, str)] if isinstance(themen, list) else []
    bekannt = THEMA in themen
    web = webseite(item, besitzer, name)
    roh = item.get("homepage")
    return {"repo": "%s/%s" % (besitzer, name), "besitzer": besitzer, "name": name,
            "kennung": apppaket.kennung(besitzer, name),
            "beschreibung": text(item.get("description"), MAX_BESCHREIBUNG),
            "sterne": zahl(item.get("stargazers_count")),
            "aktualisiert": zeit(item.get("pushed_at")) or zeit(item.get("updated_at")),
            "lizenz": lizenz(item.get("license")),
            "bekannt": bekannt,
            "archiviert": item.get("archived") is True,
            "art": "app" if bekannt else ("web" if web else "projekt"),
            "webseite": web,
            # Eine Homepage steht im Repo, homepage() lehnt sie ab: Die Karte sagt, warum es kein „Öffnen“ gibt
            # (Befund B10, 21.12.); die Adresse selbst geht nicht an die Seite.
            "webseite_abgelehnt": web is None and isinstance(roh, str) and bool(roh.strip())}


def _mb(n):
    return (n + 1024 * 1024 - 1) // (1024 * 1024)


def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)) if t is not None else None


def _keine_konstante(name):
    raise ValueError("Konstante %s" % name)


class Store:
    """Suchen, Details, Installieren, Aktualisieren. github: github.GitHub; apps: meine_apps.InstallierteApps;
    laden_dir: Ordner für Downloads (auf der Platte, wird beim Start geleert); core: für Neustart und Meldung;
    stand_pfad: store.json (wann zuletzt nach Updates gesehen), None = nur im Speicher."""

    def __init__(self, github, apps, laden_dir, core=None, grenzen=None, uhr=time.time, mono=time.monotonic,
                 stand_pfad=None):
        self.gh = github
        self.apps = apps
        self.core = core
        self.letzte_suche = None       # Suchwörter der letzten Suche (Verlauf, PLAN.md 3n); None: Startseite
        self.grenzen = grenzen or apppaket.Grenzen()
        self.uhr = uhr
        self.mono = mono
        self.laden_dir = laden_dir
        os.makedirs(laden_dir, mode=0o700, exist_ok=True)
        os.chmod(laden_dir, 0o700)
        self._reste_entfernen()
        self._lock = threading.Lock()
        self._angebote = OrderedDict()      # (Repo klein, Tag) -> Angebot
        self._web = OrderedDict()           # Repo klein -> (Webseite, Zeitpunkt): gezeigt, store.web_oeffnen
        self._laden = threading.Lock()      # eine Installation zur Zeit
        self._anfrage = (0, None, None, None)                 # nr, Suchtext, Repo, Zeitpunkt (mono)
        self._anfrage_cond = threading.Condition()
        self.stand_pfad = stand_pfad
        self._updates = {}                  # Kennung -> neueres Release (letzte Prüfung)
        self._updates_nr = 0                # zählt Prüfungen (die Store-Seite holt dann die Liste neu)
        self._geprueft = self._stand_laden()                  # letzte vollständige Prüfung (uhr) oder None
        self._pruefung = threading.Lock()   # eine Update-Prüfung zur Zeit
        self._halt = threading.Event()
        self.bei_update = None              # U7b: (kennung, titel, von, nach, automatisch) nach einem App-Update
        self.nach_pruefung = None           # U7b: () nach einer vollständigen Update-Prüfung
        apps.beobachten(self._wecken)       # Apps geändert, auch von außen (onectl, Leiste): die Seite holt neu

    def _reste_entfernen(self):
        """Halbe Downloads (Absturz, Strom weg) löschen; nie einem Link folgen."""
        for n in os.listdir(self.laden_dir):
            p = os.path.join(self.laden_dir, n)
            if not os.path.isdir(p) or os.path.islink(p):
                try:
                    os.unlink(p)
                except OSError as e:
                    log.error("Download-Rest %s nicht gelöscht: %s", n, e.strerror)

    # --- Anfrage an die Store-Kachel (A5) ------------------------------------------------------------------
    def anfrage_zeigen(self, text=None, repo=None):
        """Die Store-Kachel soll nach text suchen oder das Repo zeigen (nie beides). Ohne beides: nichts Neues für
        eine offene Kachel; eine eben geöffnete zeigt dann ihren Anfang."""
        if text is not None and repo is not None:
            raise bad_request("bad_params", "entweder text oder repo")
        if repo is not None:
            repo = "%s/%s" % self._repo(repo)
        if text is not None:
            text = " ".join(text.split())[:MAX_SUCHTEXT] or None
        with self._anfrage_cond:
            self._anfrage = (self._anfrage[0] + 1, text, repo, self.mono())
            self._anfrage_cond.notify_all()
            return {"nr": self._anfrage[0], "text": text, "repo": repo}

    def anfrage_warten(self, seit, timeout=25.0, apps=None, updates=None):
        """Long-Poll der Store-Seite: zurück, sobald es eine Anfrage nach seit gibt (seit < 0: sofort) oder sich etwas
        gegenüber dem geändert hat, was die Seite kennt: apps (Stand der installierten Apps), updates (Nummer der
        letzten Update-Prüfung). Ohne apps bzw. updates zählt nur die Anfrage.

        Rückgabe {nr, text, repo, apps, updates}. Bei seit < 0 (Seite frisch geöffnet) nur mit Inhalt, wenn die
        Anfrage höchstens ANFRAGE_FRISCH Sekunden alt ist."""
        ende = time.monotonic() + max(0.0, timeout)
        with self._anfrage_cond:
            while self._anfrage[0] <= seit and not self._anders(apps, updates):
                rest = ende - time.monotonic()
                if rest <= 0:
                    break
                self._anfrage_cond.wait(rest)
            nr, text, repo, wann = self._anfrage
        if seit < 0 and (wann is None or self.mono() - wann > ANFRAGE_FRISCH):
            text = repo = None
        with self._lock:
            updates = self._updates_nr
        return {"nr": nr, "text": text, "repo": repo, "apps": self.apps.stand, "updates": updates}

    def _anders(self, apps, updates):
        # Zähler nur lesen (ohne self._lock, sonst andere Reihenfolge der Locks als in updates_pruefen): wer sie
        # ändert, weckt danach (_wecken), und der Long-Poll prüft unter _anfrage_cond erneut – es geht nichts verloren.
        return (apps is not None and self.apps.stand != apps) or (updates is not None and self._updates_nr != updates)

    def _wecken(self):
        with self._anfrage_cond:
            self._anfrage_cond.notify_all()

    # --- Angebote ------------------------------------------------------------------------------------------
    def _merken(self, repo, tag, sha256, manifest, groesse):
        with self._lock:
            schluessel = (repo.lower(), tag)
            self._angebote.pop(schluessel, None)
            self._angebote[schluessel] = {"repo": repo, "tag": tag, "sha256": sha256, "manifest": manifest,
                                          "groesse": groesse, "zeit": self.uhr()}
            while len(self._angebote) > MAX_ANGEBOTE:
                self._angebote.popitem(last=False)

    def _angebot(self, repo, tag=None):
        """Gültiges Angebot zu Repo und Tag; ohne Tag das zuletzt gezeigte des Repos. Sonst None."""
        with self._lock:
            for (r, t), a in reversed(self._angebote.items()):
                if r == repo.lower() and (tag is None or t == tag) and self.uhr() - a["zeit"] <= ANGEBOT_ZEIT:
                    return dict(a)
        return None

    def _web_merken(self, t):
        """Webseite eines gezeigten Treffers merken; zeigt ein Treffer keine (mehr), gilt auch die alte nicht mehr."""
        with self._lock:
            k = t["repo"].lower()
            self._web.pop(k, None)
            if t.get("webseite") is None:
                return
            self._web[k] = (t["webseite"], self.uhr())
            while len(self._web) > MAX_WEB:
                self._web.popitem(last=False)

    def web_adresse(self, repo, ziel="webseite"):
        """Adresse für store.web_oeffnen: die Webseite, die Suche oder Details zu diesem Repo gezeigt haben (höchstens
        WEB_ZEIT her), oder die Seite des Repos auf GitHub (ziel=github)."""
        besitzer, name = self._repo(repo)
        if ziel == "github":
            return self.gh.repo_seite(besitzer, name)
        if ziel != "webseite":
            raise bad_request("bad_params", "ziel: webseite oder github")
        with self._lock:
            e = self._web.get(("%s/%s" % (besitzer, name)).lower())
        if e is None or not 0 <= self.uhr() - e[1] <= WEB_ZEIT:
            raise ApiError(409, "not_shown", "Diese Webseite wurde nicht angezeigt (oder ist über eine Stunde her) – "
                                             "bitte noch einmal suchen")
        return e[0]

    # --- Suchen und Details --------------------------------------------------------------------------------
    def suchen(self, eingabe=None):
        """Ohne Suchwörter die Apps für One Humanity (Topic onehumanity-app), mit Suchwörtern ganz GitHub (nicht
        archiviert). Apps zuerst, sonst in der Reihenfolge von GitHub. Release und Manifest prüft die Suche nur bei
        Apps, bei den ersten PRUEFEN: Das spart das Limit (60 Abfragen je Stunde)."""
        woerter = suchtext(eingabe)
        # Verlauf (PLAN.md 3n): Zurück zum Store sucht wieder danach, mit dem Text, wie ihn der Nutzer schrieb
        self.letzte_suche = " ".join((eingabe or "").split())[:MAX_SUCHTEXT] or None
        daten = self.gh.suche("%s archived:false" % woerter if woerter else "topic:%s" % THEMA, TREFFER)
        if not isinstance(daten, dict) or not isinstance(daten.get("items"), list):
            raise github_fehler("Suche ohne Trefferliste")
        liste, geprueft, limit = [], 0, None
        for item in daten["items"][:TREFFER]:
            t = treffer(item)
            if t is None:
                continue
            t.update({"release": None, "manifest": None, "installierbar": None, "grund": None})
            self._web_merken(t)
            if t["art"] == "app" and geprueft < PRUEFEN and limit is None:
                try:
                    t.update(self._pruefen(t))
                    geprueft += 1
                except ApiError as e:
                    if e.code == "rate_limited":
                        limit = e.extra.get("warten")  # Treffer trotzdem zeigen, Prüfung später (Details)
                    else:
                        geprueft += 1
                        t["grund"] = "Nicht geprüft: %s" % e.message
            self._installiert_dazu(t)
            liste.append(t)
        # Apps (auch installierte ohne Topic) zuerst, sonst in der Reihenfolge von GitHub (sort ist stabil)
        liste.sort(key=lambda t: not (t["art"] == "app" or t["installiert"]))
        erg = {"suche": woerter, "treffer": liste, "gesamt": zahl(daten.get("total_count")), "geprueft": geprueft}
        if limit is not None:
            erg["limit_warten"] = limit
        return erg

    def details(self, repo):
        """Ein Repo – auch ohne Topic (dann bekannt: false, „unbekannte Quelle“) – mit Release und Manifest."""
        besitzer, name = self._repo(repo)
        info = self.gh.repo(besitzer, name)
        if info is None:
            raise ApiError(404, "not_found", "Repo %s/%s gibt es nicht (oder es ist nicht öffentlich)" % (besitzer, name))
        t = treffer(info)
        if t is None:
            raise github_fehler("Repo-Angaben unvollständig")
        t.update(self._pruefen(t))
        if t["installierbar"]:
            t["art"] = "app"                                # installierbar, auch ohne Topic (unbekannte Quelle)
        self._web_merken(t)
        self._installiert_dazu(t)
        return t

    def _repo(self, repo):
        try:
            return apppaket.repo_teile(repo)
        except apppaket.PaketFehler as e:
            raise bad_request("bad_params", str(e))

    def _installiert_dazu(self, t):
        """installiert: {version, tag} der installierten App aus diesem Repo (sonst None); update: das gezeigte
        Release ist installierbar und neuer als sie."""
        t["installiert"], t["update"] = None, False
        try:
            e = self.apps.eintrag(t["kennung"])
        except ApiError:
            return                                          # nicht installiert
        if e["repo"].lower() == t["repo"].lower():
            version = e["aktuell"]["manifest"]["version"]
            t["installiert"] = {"version": version, "tag": e["aktuell"]["tag"]}
            t["update"] = bool(t.get("installierbar") and t["release"]["tag"] != e["aktuell"]["tag"]
                               and apppaket.neuer(t["manifest"]["version"], version))

    def _pruefen(self, t):
        """Neuestes Release und Manifest prüfen. Installierbar -> Angebot merken. Gibt die Felder release,
        manifest, installierbar und grund (warum nicht, als Text) zurück."""
        return self._release_pruefen(t, self.gh.release(t["besitzer"], t["name"]))

    def _release_pruefen(self, t, rel):
        out = {"release": None, "manifest": None, "installierbar": False, "grund": None}
        if not isinstance(rel, dict) or rel.get("draft") is True:
            out["grund"] = "Kein Release"
            return out
        tag = rel.get("tag_name")
        if not apppaket.gueltiges_tag(tag):
            out["release"] = {"tag": text(tag, 40)}
            out["grund"] = "Das Release-Tag ist keine Versionsnummer (z. B. v1.2.0)"
            return out
        info = {"tag": tag, "titel": text(rel.get("name"), 80), "veroeffentlicht": zeit(rel.get("published_at")),
                "paket": None}
        out["release"] = info
        assets = rel.get("assets") if isinstance(rel.get("assets"), list) else []
        pakete = [a for a in assets if isinstance(a, dict) and a.get("name") == apppaket.PAKET_DATEI]
        if len(pakete) != 1:
            out["grund"] = "Im Release fehlt die Datei %s" % apppaket.PAKET_DATEI
            return out
        a = pakete[0]
        groesse = a.get("size")
        if a.get("state") != "uploaded" or not isinstance(groesse, int) or isinstance(groesse, bool) or groesse <= 0:
            out["grund"] = "Das Paket im Release ist unvollständig"
            return out
        if groesse > self.grenzen.paket:
            out["grund"] = "Paket zu groß (%d MB, höchstens %d MB)" % (_mb(groesse), _mb(self.grenzen.paket))
            return out
        try:
            sha = apppaket.sha256_aus_digest(a.get("digest"))
        except apppaket.PaketFehler:
            out["grund"] = "GitHub nennt für das Paket keine Prüfsumme (SHA-256)"
            return out
        info["paket"] = {"groesse": groesse, "sha256": sha}
        try:
            roh = self.gh.manifest(t["besitzer"], t["name"], tag)
        except ApiError as e:
            if e.code != "github_too_large":
                raise
            out["grund"] = "Manifest zu groß (höchstens %d KB)" % (apppaket.MAX_MANIFEST // 1024)
            return out
        if roh is None:
            out["grund"] = ("Kein %s im Repo (Stand %s): Installieren lassen sich nur statische Web-Apps mit "
                            "Manifest" % (apppaket.MANIFEST, tag))
            return out
        try:
            m = apppaket.pruefe_manifest(roh)
        except apppaket.PaketFehler as e:
            out["grund"] = text(str(e), 200)
            return out
        out["manifest"] = m
        if m["version"] != apppaket.version_aus_tag(tag):
            out["grund"] = "Version im Manifest (%s) passt nicht zum Release %s" % (m["version"], tag)
            return out
        out["installierbar"] = True
        self._merken(t["repo"], tag, sha, m, groesse)
        return out

    # --- Installieren und Aktualisieren --------------------------------------------------------------------
    def installieren(self, repo, release, sha256):
        """Ein gezeigtes Release installieren; sha256 muss die angezeigte Prüfsumme sein."""
        besitzer, name = self._repo(repo)
        sha = sha256.lower() if isinstance(sha256, str) else ""
        if not _SHA256.fullmatch(sha):
            raise bad_request("bad_params", "sha256: 64 Hex-Zeichen erwartet")
        a = self._angebot("%s/%s" % (besitzer, name), release)
        if a is None:
            raise ApiError(409, "not_shown", "Dieses Release wurde nicht angezeigt (oder ist über eine Stunde her) – "
                                             "bitte erst die Details ansehen")
        if a["sha256"] != sha:
            raise ApiError(409, "changed", "Die Prüfsumme passt nicht zum angezeigten Release")
        return self._aus_angebot(a)

    def aktualisieren(self, name, automatisch=False, nur_gleiche_rechte=False):
        """Installierte App auf das zuletzt gezeigte Release ihres Repos bringen, wenn es neuer ist; die bisherige
        Version bleibt. automatisch: ohne Zutun (U7b), steht so im Verlauf. nur_gleiche_rechte (U7b: Automatik und
        „Alle installieren“): ändert das Update die Rechte (apppaket.rechte_geaendert), 409 new_permissions."""
        e = self.apps.eintrag(name)
        a = self._angebot(e["repo"])
        if a is None:
            raise ApiError(409, "not_shown", "Kein neues Release angezeigt – bitte erst im App-Store nachsehen")
        m = e["aktuell"]["manifest"]
        if a["tag"] == e["aktuell"]["tag"] or not apppaket.neuer(a["manifest"]["version"], m["version"]):
            raise ApiError(409, "up_to_date", "%s ist aktuell (Version %s)" % (m["name"], m["version"]))
        return self._aus_angebot(a, automatisch, nur_gleiche_rechte)

    def _aus_angebot(self, a, automatisch=False, nur_gleiche_rechte=False):
        besitzer, name = apppaket.repo_teile(a["repo"])
        k = apppaket.kennung(besitzer, name)
        m = a["manifest"]
        stand = self.apps.vorab(a["repo"], a["tag"], a["sha256"])
        alt = self._version_von(k)
        if nur_gleiche_rechte:
            self._rechte_pruefen(k, stand, m)
        if stand == "aktuell":
            raise ApiError(409, "already_installed", "%s %s ist schon installiert" % (m["name"], m["version"]))
        if stand == "vorher":
            # Genau dieses Paket liegt als vorherige Version da: tauschen statt neu laden.
            erg = self.apps.zuruecksetzen(k)
            erg.update(titel=m["name"], getauscht=True, neu_gestartet=self._neu_starten(k))
            self._melden()
            self._update_melden(k, m, alt, automatisch)
            return erg
        update = self.apps.installiert(k)
        if not self._laden.acquire(blocking=False):
            raise ApiError(409, "busy", "Es läuft schon eine Installation – bitte warten")
        try:
            fd, pfad = tempfile.mkstemp(prefix="paket-", suffix=".zip", dir=self.laden_dir)
            try:
                with os.fdopen(fd, "wb") as f:
                    sha = self.gh.paket_laden(besitzer, name, a["tag"], f, self.grenzen.paket)
                if sha != a["sha256"]:
                    raise ApiError(422, "bad_package", "Paket: Prüfsumme stimmt nicht – Datei unterwegs verändert "
                                                       "oder im Release ausgetauscht")
                erg = self.apps.installieren(pfad, a["repo"], a["tag"], a["sha256"], erwartet=m,
                                             grenzen=self.grenzen)
            finally:
                try:
                    os.unlink(pfad)
                except OSError:
                    pass
        finally:
            self._laden.release()
        erg["neu_gestartet"] = self._neu_starten(k) if update else 0
        self._melden()
        self._update_melden(k, m, alt, automatisch)
        return erg

    def _rechte_pruefen(self, kennung, stand, m):
        """Ohne neue Rechte? Verglichen wird das Manifest, das danach gilt: beim Tausch das der vorherigen Version,
        sonst das gezeigte (das Paket muss ihm beim Installieren gleichen). So zählt das, was wirklich installiert
        wird, auch wenn der Store inzwischen ein anderes Release gezeigt hat als das, was die Inbox nannte."""
        e = self.apps.eintrag(kennung)
        neu = e["vorher"]["manifest"] if stand == "vorher" else m
        if apppaket.rechte_geaendert(e["aktuell"]["manifest"], neu):
            raise ApiError(409, "new_permissions", RECHTE_GRUND)

    def _version_von(self, kennung):
        """Installierte Version einer App oder None."""
        try:
            return self.apps.eintrag(kennung)["aktuell"]["manifest"]["version"]
        except ApiError:
            return None

    def _update_melden(self, kennung, m, alt, automatisch):
        """Verlauf (U7b): nur für ein Update – die App war installiert, und die neue Version ist höher."""
        if self.bei_update is None or alt is None or not apppaket.neuer(m["version"], alt):
            return
        try:
            self.bei_update(kennung, m["name"], alt, m["version"], automatisch)
        except Exception:                               # der Verlauf darf ein Update nie scheitern lassen
            log.exception("Verlauf: App-Update %s", kennung)

    # --- Updates (A6) --------------------------------------------------------------------------------------
    def updates(self, pruefen=False):
        """Bekannte neuere Releases der installierten Apps; pruefen: vorher nachsehen (updates_pruefen).

        {"updates": [{name, repo, titel, installiert: {version, tag}, release, manifest, installierbar, grund}],
         "geprueft": Zeit der letzten vollständigen Prüfung (ISO, UTC) oder None, "nr": Zähler der Prüfungen}
        Nach einem Abbruch dazu "limit_warten" (Sekunden) oder "fehler" (Text)."""
        return self.updates_pruefen() if pruefen else self._updates_liste()

    def updates_pruefen(self):
        """Für jede installierte App das neueste Release abfragen (eine API-Abfrage je App, zwischengespeichert).
        GitHub-Limit oder kein Netz: Abbruch – was schon geprüft ist, gilt, der Rest bleibt wie vorher."""
        fehler = None
        with self._pruefung:
            for a in self.apps.liste():
                try:
                    u = self._update_suchen(a)
                except ApiError as e:
                    if e.code in ("rate_limited", "github_unreachable"):
                        fehler = e
                        break
                    log.warning("Update-Prüfung %s: %s", a["name"], e.message)
                    continue                                # diese App: Bisheriges bleibt
                with self._lock:
                    if u is None:
                        self._updates.pop(a["name"], None)
                    else:
                        self._updates[a["name"]] = u
            installiert = set(self.apps.kennungen())
            with self._lock:
                for k in [k for k in self._updates if k not in installiert]:
                    del self._updates[k]                    # inzwischen entfernt
                if fehler is None:
                    self._geprueft = self.uhr()
                self._updates_nr += 1
                geprueft = self._geprueft
            self._wecken()                                  # die Store-Seite holt die Liste neu
            if fehler is None:
                self._stand_schreiben(geprueft)
        if fehler is None and self.nach_pruefung is not None:
            try:
                self.nach_pruefung()                        # U7b: Inbox und Automatik (eigener Thread)
            except Exception:
                log.exception("Nach der Update-Prüfung")
        erg = self._updates_liste()
        if fehler is not None:
            if fehler.code == "rate_limited":
                erg["limit_warten"] = fehler.extra.get("warten")
            else:
                erg["fehler"] = fehler.message
        return erg

    def _update_suchen(self, a):
        """Neueres Release für eine installierte App (Eintrag aus apps.liste()) oder None. Gleiches Tag, keine
        gültige Versionsnummer oder nicht neuer: None (ohne weitere Abfrage)."""
        besitzer, name = apppaket.repo_teile(a["repo"])
        rel = self.gh.release(besitzer, name)
        tag = rel.get("tag_name") if isinstance(rel, dict) and rel.get("draft") is not True else None
        if (tag == a["tag"] or not apppaket.gueltiges_tag(tag)
                or not apppaket.neuer(apppaket.version_aus_tag(tag), a["version"])):
            return None
        out = self._release_pruefen({"repo": a["repo"], "besitzer": besitzer, "name": name, "kennung": a["name"]},
                                    rel)
        return {"name": a["name"], "repo": a["repo"], "release": out["release"], "manifest": out["manifest"],
                "installierbar": out["installierbar"], "grund": out["grund"]}

    def _updates_liste(self):
        """Nur, was noch neuer ist als die installierte Version: Nach Aktualisieren oder Zurücksetzen stimmt die
        Liste sofort, ohne neue Abfrage."""
        apps = {a["name"]: a for a in self.apps.liste()}
        liste = []
        with self._lock:
            for k, u in self._updates.items():
                a = apps.get(k)
                if a is None or a["repo"].lower() != u["repo"].lower():
                    continue
                version = apppaket.version_aus_tag(u["release"]["tag"])
                if not apppaket.neuer(version, a["version"]):
                    continue
                liste.append(dict(u, titel=a["titel"], installiert={"version": a["version"], "tag": a["tag"]}))
            geprueft, nr = self._geprueft, self._updates_nr
        liste.sort(key=lambda u: (u["titel"].casefold(), u["name"]))
        return {"updates": liste, "geprueft": _iso(geprueft), "nr": nr}

    def naechste_pruefung(self):
        """Sekunden bis zur täglichen Prüfung; 0 = fällig (noch nie, vor über einem Tag, Uhr zurückgestellt)."""
        with self._lock:
            zuletzt = self._geprueft
        jetzt = self.uhr()
        if zuletzt is None or jetzt < zuletzt:
            return 0.0
        return max(0.0, TAEGLICH - (jetzt - zuletzt))

    def _waechter_runde(self):
        """Prüft, wenn fällig. Gibt zurück, wie viele Sekunden der Wächter bis zur nächsten Runde wartet."""
        rest = self.naechste_pruefung()
        if rest > 0:
            return min(rest, NOCHMAL)
        erg = self.updates_pruefen()
        if "limit_warten" in erg or "fehler" in erg:
            log.warning("Tägliche Update-Prüfung abgebrochen (%s) – später noch einmal",
                        erg.get("fehler") or "GitHub-Limit")
            return max(NOCHMAL, erg.get("limit_warten") or 0)
        log.info("Tägliche Update-Prüfung: %d Update(s)", len(erg["updates"]))
        return NOCHMAL

    def waechter_starten(self):
        """Tägliche Update-Prüfung im Hintergrund; die erste Runde frühestens START_PAUSE nach dem Start."""
        def lauf():
            warten = START_PAUSE
            while not self._halt.wait(warten):
                try:
                    warten = self._waechter_runde()
                except Exception:                       # der Wächter darf nicht stehen bleiben
                    log.exception("Update-Prüfung")
                    warten = NOCHMAL
        threading.Thread(target=lauf, name="store-updates", daemon=True).start()

    def _stand_laden(self):
        """Letzte Prüfung aus store.json; fehlt, unlesbar oder ungültig -> None (dann prüft der Wächter bald)."""
        if not self.stand_pfad:
            return None
        try:
            fd = os.open(self.stand_pfad, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return None
        except OSError as e:
            log.warning("%s nicht lesbar: %s", STAND, e.strerror)
            return None
        with os.fdopen(fd, "rb") as f:
            raw = f.read(MAX_STAND + 1)
        try:
            d = json.loads(raw.decode("utf-8"), parse_constant=_keine_konstante) if len(raw) <= MAX_STAND else None
        except (UnicodeDecodeError, ValueError, RecursionError):
            d = None
        zeit = d.get("updates_geprueft") if isinstance(d, dict) else None
        if (isinstance(d, dict) and set(d) == {"version", "updates_geprueft"} and d["version"] == 1
                and isinstance(zeit, int) and not isinstance(zeit, bool) and 0 <= zeit < 2 ** 40):
            return float(zeit)
        log.warning("%s ungültig – wird beim nächsten Prüfen neu geschrieben", STAND)
        return None

    def _stand_schreiben(self, zeit):
        if not self.stand_pfad:
            return
        raw = json.dumps({"version": 1, "updates_geprueft": int(zeit)}).encode("utf-8")
        tmp = self.stand_pfad + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.stand_pfad)
        except OSError as e:
            log.error("%s nicht gespeichert: %s", STAND, e.strerror or e)

    def _neu_starten(self, kennung):
        return self.core.app_neu_starten(kennung) if self.core is not None else 0

    def _melden(self):
        if self.core is not None:
            self.core.notify()
