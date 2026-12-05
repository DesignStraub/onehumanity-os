"""App-Store (PLAN.md 3c, Schritte A3 und A5): Suchen und Details über GitHub, Installieren und Aktualisieren aus
Releases; Anfragen an die Store-Kachel (A5).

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
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
import threading
import time
import unicodedata
from collections import OrderedDict

from . import apppaket
from .core import ApiError, bad_request
from .github import github_fehler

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
    return {"repo": "%s/%s" % (besitzer, name), "besitzer": besitzer, "name": name,
            "kennung": apppaket.kennung(besitzer, name),
            "beschreibung": text(item.get("description"), MAX_BESCHREIBUNG),
            "sterne": zahl(item.get("stargazers_count")),
            "aktualisiert": zeit(item.get("pushed_at")) or zeit(item.get("updated_at")),
            "lizenz": lizenz(item.get("license")),
            "bekannt": THEMA in themen,
            "archiviert": item.get("archived") is True}


def _mb(n):
    return (n + 1024 * 1024 - 1) // (1024 * 1024)


class Store:
    """Suchen, Details, Installieren, Aktualisieren. github: github.GitHub; apps: meine_apps.InstallierteApps;
    laden_dir: Ordner für Downloads (auf der Platte, wird beim Start geleert); core: für Neustart und Meldung."""

    def __init__(self, github, apps, laden_dir, core=None, grenzen=None, uhr=time.time, mono=time.monotonic):
        self.gh = github
        self.apps = apps
        self.core = core
        self.grenzen = grenzen or apppaket.Grenzen()
        self.uhr = uhr
        self.mono = mono
        self.laden_dir = laden_dir
        os.makedirs(laden_dir, mode=0o700, exist_ok=True)
        os.chmod(laden_dir, 0o700)
        self._reste_entfernen()
        self._lock = threading.Lock()
        self._angebote = OrderedDict()      # (Repo klein, Tag) -> Angebot
        self._laden = threading.Lock()      # eine Installation zur Zeit
        self._anfrage = (0, None, None, None)                 # nr, Suchtext, Repo, Zeitpunkt (mono)
        self._anfrage_cond = threading.Condition()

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

    def anfrage_warten(self, seit, timeout=25.0):
        """Long-Poll der Store-Seite: zurück, sobald es eine Anfrage nach seit gibt (seit < 0: sofort).

        Rückgabe {nr, text, repo}. Bei seit < 0 (Seite frisch geöffnet) nur mit Inhalt, wenn die Anfrage höchstens
        ANFRAGE_FRISCH Sekunden alt ist."""
        ende = time.monotonic() + max(0.0, timeout)
        with self._anfrage_cond:
            while self._anfrage[0] <= seit:
                rest = ende - time.monotonic()
                if rest <= 0:
                    break
                self._anfrage_cond.wait(rest)
            nr, text, repo, wann = self._anfrage
        if seit < 0 and (wann is None or self.mono() - wann > ANFRAGE_FRISCH):
            text = repo = None
        return {"nr": nr, "text": text, "repo": repo}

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

    # --- Suchen und Details --------------------------------------------------------------------------------
    def suchen(self, eingabe=None):
        """Repos mit dem Topic onehumanity-app; die ersten PRUEFEN Treffer mit Release und Manifest."""
        woerter = suchtext(eingabe)
        daten = self.gh.suche(("%s topic:%s" % (woerter, THEMA)).strip(), TREFFER)
        if not isinstance(daten, dict) or not isinstance(daten.get("items"), list):
            raise github_fehler("Suche ohne Trefferliste")
        liste, geprueft, limit = [], 0, None
        for item in daten["items"][:TREFFER]:
            t = treffer(item)
            if t is None:
                continue
            if "installierbar" not in t:
                t.update({"release": None, "manifest": None, "installierbar": None, "grund": None})
            if geprueft < PRUEFEN and limit is None:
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
        self._installiert_dazu(t)
        return t

    def _repo(self, repo):
        try:
            return apppaket.repo_teile(repo)
        except apppaket.PaketFehler as e:
            raise bad_request("bad_params", str(e))

    def _installiert_dazu(self, t):
        t["installiert"] = None
        try:
            e = self.apps.eintrag(t["kennung"])
        except ApiError:
            return                                          # nicht installiert
        if e["repo"].lower() == t["repo"].lower():
            t["installiert"] = {"version": e["aktuell"]["manifest"]["version"], "tag": e["aktuell"]["tag"]}

    def _pruefen(self, t):
        """Neuestes Release und Manifest prüfen. Installierbar -> Angebot merken. Gibt die Felder release,
        manifest, installierbar und grund (warum nicht, als Text) zurück."""
        out = {"release": None, "manifest": None, "installierbar": False, "grund": None}
        rel = self.gh.release(t["besitzer"], t["name"])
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

    def aktualisieren(self, name):
        """Installierte App auf das zuletzt gezeigte Release ihres Repos bringen; die bisherige Version bleibt."""
        e = self.apps.eintrag(name)
        a = self._angebot(e["repo"])
        if a is None:
            raise ApiError(409, "not_shown", "Kein neues Release angezeigt – bitte erst im App-Store nachsehen")
        if a["tag"] == e["aktuell"]["tag"]:
            m = e["aktuell"]["manifest"]
            raise ApiError(409, "up_to_date", "%s ist aktuell (Version %s)" % (m["name"], m["version"]))
        return self._aus_angebot(a)

    def _aus_angebot(self, a):
        besitzer, name = apppaket.repo_teile(a["repo"])
        k = apppaket.kennung(besitzer, name)
        m = a["manifest"]
        stand = self.apps.vorab(a["repo"], a["tag"], a["sha256"])
        if stand == "aktuell":
            raise ApiError(409, "already_installed", "%s %s ist schon installiert" % (m["name"], m["version"]))
        if stand == "vorher":
            # Genau dieses Paket liegt als vorherige Version da: tauschen statt neu laden.
            erg = self.apps.zuruecksetzen(k)
            erg.update(titel=m["name"], getauscht=True, neu_gestartet=self._neu_starten(k))
            self._melden()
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
        return erg

    def _neu_starten(self, kennung):
        return self.core.app_neu_starten(kennung) if self.core is not None else 0

    def _melden(self):
        if self.core is not None:
            self.core.notify()
