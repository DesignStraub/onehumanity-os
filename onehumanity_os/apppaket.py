"""App-Pakete aus dem App-Store prüfen und sicher entpacken (A1, PLAN.md 3c). Nur Standardbibliothek.

Ein Paket ist genau eine Release-Datei `onehumanity-app.zip` (Regeln für App-Autoren: docs/app-paket.md). Alles
darin gilt als nicht vertrauenswürdig. Die Funktionen hier kennen weder Daemon noch Netz:

- `pruefe_manifest`: `onehumanity.json` gegen das Schema.
- `csp`: die Content-Security-Policy aus dem Manifest. Sie kommt als `<meta>` an den Anfang jeder HTML-Datei,
  weil das cog-Schema `oneapp:` keine Antwort-Header setzen kann.
- `entpacken`: zuerst die Prüfsumme, dann das ganze Inhaltsverzeichnis (Namen, Arten, Typen, Größen); erst danach
  wird geschrieben, in einen frischen Zwischenordner, der am Ende atomar zur Version umbenannt wird. Beim Schreiben
  werden die Grenzen noch einmal gezählt, statt den Angaben im Archiv zu glauben. Bei jedem Fehler bleibt nichts
  zurück.

Warum Typen-Liste und Inhaltsprüfungen: Eine `<meta>`-CSP schützt nur HTML-Dokumente. Jede andere Datei, die
WebKit als Dokument mit Script öffnen würde, liefe ohne CSP. Deshalb kein XML, XHTML oder XSLT; SVG nur ohne
Script, Ereignis-Attribute, foreignObject und fremde Adressen; und keine andere Datei darf wie Markup beginnen
(beim Erraten eines unbekannten Typs liest WebKit höchstens 1445 Bytes und erkennt HTML und XML nur an einem "<"
nach Leerraum). Welchen Inhaltstyp der Dir-Handler von cog je Endung sendet, prüft A2 in der VM.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import stat
import struct
import tempfile
import unicodedata
import zipfile
import zlib
from urllib.parse import urlsplit
from xml.parsers import expat

from .schema import SchemaError, load_json

MB = 1024 * 1024
PAKET_DATEI = "onehumanity-app.zip"
MANIFEST = "onehumanity.json"
MAX_MANIFEST = 16 * 1024
MAX_SYMBOL = 256 * 1024
MAX_NAME = 40
MAX_DOMAINS = 32
MAX_PFAD = 1024
KOPF = 1445            # so viele Bytes liest WebKit höchstens, um einen unbekannten Inhaltstyp zu erraten
ZWISCHEN = ".neu-"     # Zwischenordner beim Entpacken; Versionen beginnen nie mit "."

# Endung -> Behandlung. html: bekommt die CSP; svg: wird geprüft; wasm: nur mit "wasm": true im Manifest;
# roh: unverändert, darf aber nicht wie Markup beginnen. Alles andere wird abgelehnt.
TYPEN = {
    ".html": "html", ".htm": "html",
    ".svg": "svg",
    ".wasm": "wasm",
    # Code, Stil, Daten
    ".js": "roh", ".mjs": "roh", ".css": "roh", ".json": "roh", ".webmanifest": "roh", ".txt": "roh",
    ".csv": "roh",
    # Bilder
    ".png": "roh", ".jpg": "roh", ".jpeg": "roh", ".gif": "roh", ".webp": "roh", ".avif": "roh", ".ico": "roh",
    ".bmp": "roh",
    # Schriften
    ".woff": "roh", ".woff2": "roh", ".ttf": "roh", ".otf": "roh",
    # Ton und Video
    ".mp3": "roh", ".ogg": "roh", ".oga": "roh", ".opus": "roh", ".wav": "roh", ".flac": "roh", ".m4a": "roh",
    ".mp4": "roh", ".webm": "roh", ".ogv": "roh",
}
SYMBOL_ENDUNGEN = (".png", ".svg", ".webp")
# Standard-Öffner (PLAN.md 3l, Vorschlag 4): Typen von Dateien, die eine App öffnen kann ("oeffnet"), dieselben wie
# dateien.TYPEN. Bekommt eine App eine Datei, liegt die Kopie in ihrer Kachel unter /.eingang/ (eingang.py): Diesen
# Ordner darf ein Paket deshalb nicht haben.
OEFFNET_TYPEN = ("bild", "pdf", "text", "audio", "video", "dokument", "archiv")
EINGANG = ".eingang"
START_ENDUNGEN = (".html", ".htm")
# Reste von Packprogrammen (macOS, Windows): werden nicht entpackt, ebenso Quellkarten (*.map, nur für Entwickler)
RESTE = (".DS_Store", "Thumbs.db", "desktop.ini")

_MANIFEST_PFLICHT = frozenset(("name", "symbol", "version", "domains"))
_MANIFEST_SCHLUESSEL = _MANIFEST_PFLICHT | {"start", "wasm", "oeffnet"}
_VERSION = re.compile(r"[0-9A-Za-z](?:[0-9A-Za-z._+-]{0,30}[0-9A-Za-z])?")
_VERSION_TEILE = re.compile(r"[0-9]+|[^0-9]+")
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_TEIL = re.compile(r"[A-Za-z0-9._~+@()\[\]!$&',;= -]{1,255}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_BESITZER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")
_REPO = re.compile(r"[A-Za-z0-9._-]{1,100}")

_SVG = "http://www.w3.org/2000/svg"
_XHTML = "http://www.w3.org/1999/xhtml"
_MATHML = "http://www.w3.org/1998/Math/MathML"
_XML = "http://www.w3.org/XML/1998/namespace"
_SVG_VERBOTEN = frozenset(("script", "foreignobject", "handler", "listener", "iframe", "embed", "object",
                           "frame", "frameset", "applet", "base", "meta", "link", "portal"))
_SVG_ANIMATION = frozenset(("set", "animate", "animatetransform", "animatemotion", "animatecolor", "discard"))
_SVG_ADRESSEN = frozenset(("href", "src", "action", "formaction", "data"))
_SCHEMA = re.compile(r"[a-z][a-z0-9+.-]*:")
_BILD_DATEN = re.compile(r"data:image/(?:png|jpeg|gif|webp)[;,]")

# Was zipfile bei kaputten oder gezielt verbogenen Archiven werfen kann (PaketFehler wird vorher durchgereicht)
_ZIP_FEHLER = (zipfile.BadZipFile, zipfile.LargeZipFile, zlib.error, struct.error, EOFError, NotImplementedError,
               RuntimeError, ValueError, IndexError, KeyError, OSError)


class PaketFehler(ValueError):
    """Paket abgelehnt. Die Meldung nennt die Stelle; die Store-Kachel zeigt sie nur als Text."""


class Grenzen:
    """Grenzen je Paket (PLAN.md 3c, Frage 1); Tests setzen kleinere Werte.

    paket: Größe der ZIP-Datei; entpackt: alle Dateien zusammen; dateien: Anzahl; datei: je Datei; tiefe: Teile
    eines Pfads; eintraege: Einträge im Inhaltsverzeichnis (mit Ordnern und Packresten); verzeichnis: Bytes des
    Inhaltsverzeichnisses (zipfile legt je Eintrag ein Objekt an); geprueft: HTML und SVG werden ganz gelesen.
    """

    def __init__(self, paket=50 * MB, entpackt=200 * MB, dateien=5000, datei=50 * MB, tiefe=16,
                 eintraege=10000, verzeichnis=2 * MB, geprueft=8 * MB):
        self.paket = paket
        self.entpackt = entpackt
        self.dateien = dateien
        self.datei = datei
        self.tiefe = tiefe
        self.eintraege = eintraege
        self.verzeichnis = verzeichnis
        self.geprueft = geprueft


def _fehler(wo, was):
    raise PaketFehler("%s: %s" % (wo, was))


def _zeigen(text, laenge=80):
    """Für Meldungen: nur druckbares ASCII, gekürzt – Namen aus dem Paket sind nicht vertrauenswürdig."""
    s = ascii(text)[1:-1] if isinstance(text, str) else ascii(text)
    return s if len(s) <= laenge else s[:laenge] + "…"


def _groesse(n):
    if n >= MB:
        return "%d MB" % (n // MB)
    return "%d KB" % (n // 1024) if n >= 1024 else "%d Byte" % n


# --- Repo, Kennung, Version, Prüfsumme ----------------------------------------------------------------------
_OHNE_SCHEMA = re.compile(r"(?i)(www\.)?github\.com/")


def repo_teile(text):
    """'besitzer/repo' oder eine Adresse unter https://github.com/besitzer/repo (auch ohne https://) ->
    (besitzer, repo)."""
    if not isinstance(text, str) or len(text) > 300:
        _fehler("Repo", "Text erwartet (besitzer/repo)")
    t = text.strip()
    if _OHNE_SCHEMA.match(t):
        t = "https://" + t                  # so kopieren viele die Adresse: github.com/besitzer/repo
    if "://" in t:
        try:
            teile = urlsplit(t)
            port = teile.port
        except ValueError:
            _fehler("Repo", "ungültige Adresse")
        if (teile.scheme.lower() != "https" or teile.hostname not in ("github.com", "www.github.com")
                or port is not None or "@" in teile.netloc):
            _fehler("Repo", "nur Adressen unter https://github.com")
        pfad = [p for p in teile.path.split("/") if p]
        if len(pfad) < 2:
            _fehler("Repo", "Adresse ohne besitzer/repo")
        besitzer, repo = pfad[0], pfad[1]
    else:
        pfad = t.rstrip("/").split("/")
        if len(pfad) != 2:
            _fehler("Repo", "Format besitzer/repo erwartet")
        besitzer, repo = pfad
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    if not _BESITZER.fullmatch(besitzer) or not _REPO.fullmatch(repo) or repo in (".", ".."):
        _fehler("Repo", "ungültiger Besitzer- oder Repo-Name")
    return besitzer, repo


def kennung(besitzer, repo):
    """App-Kennung = <besitzer>-<repo>, klein, nur a-z 0-9 -, höchstens 63 Zeichen (Origin oneapp://<kennung>).

    Gleich über alle Versionen. Zu lange Namen werden gekürzt und bekommen 8 Zeichen der SHA-256 des Repos.
    Verschiedene Repos können dieselbe Kennung ergeben (foo-bar/baz und foo/bar-baz): Die Liste der installierten
    Apps merkt sich das Repo zur Kennung und lehnt ein zweites ab.
    """
    voll = ("%s/%s" % (besitzer, repo)).lower()
    k = re.sub(r"[^a-z0-9]+", "-", voll).strip("-")
    if len(k) > 63:
        k = k[:54].rstrip("-") + "-" + hashlib.sha256(voll.encode("utf-8")).hexdigest()[:8]
    return k


def version_aus_tag(tag):
    """Release-Tag ohne führendes v (PLAN.md 3c, Frage 7): v1.2.0 -> 1.2.0."""
    if not isinstance(tag, str):
        _fehler("Release", "Tag als Text erwartet")
    return tag[1:] if len(tag) > 1 and tag[0] in "vV" else tag


def gueltiges_tag(tag):
    """Tag eines installierbaren Releases: eine gültige Version, davor höchstens ein v (v1.2.0 oder 1.2.0)."""
    return isinstance(tag, str) and bool(_VERSION.fullmatch(version_aus_tag(tag)))


def gueltige_version(version):
    """Versionsnummer einer App wie im Manifest (1.2.0, 2.0-beta): Text, höchstens 32 Zeichen, ohne Leerzeichen."""
    return isinstance(version, str) and bool(_VERSION.fullmatch(version))


def rechte_geaendert(alt, neu):
    """Braucht ein Update eine eigene Bestätigung (Updater U7b)? Geprüftes Manifest der installierten und der neuen
    Version -> True, wenn sich die Domains ändern (jede Änderung, wie die Store-Kachel sie hervorhebt) oder
    WebAssembly neu dazukommt."""
    return (set(alt.get("domains") or ()) != set(neu.get("domains") or ())
            or (bool(neu.get("wasm")) and not alt.get("wasm")))


def version_schluessel(version):
    """Sortierschlüssel für Versionen (Updates, A6): Zahlen zählen als Zahlen (1.10.0 nach 1.9.0), eine Vorabversion
    (1.2.0-beta) kommt vor der Version selbst, Angaben nach + (Build) zählen nicht. Geht auch für freiere Formen
    wie 2026.12 – das Manifest erlaubt mehr als SemVer."""
    def teile(s):
        return tuple((0, int(x), "") if x.isdigit() else (1, 0, x.lower()) for x in _VERSION_TEILE.findall(s))
    kern, _, vorab = version.split("+", 1)[0].partition("-")
    return teile(kern), ((1, ()) if not vorab else (0, teile(vorab)))


def neuer(version, als):
    """Ist version neuer als als? Gleiche Versionen sind nicht neuer."""
    return version_schluessel(version) > version_schluessel(als)


def sha256_aus_digest(digest):
    """GitHubs Feld digest ("sha256:<hex>") -> Hex. Fehlt es oder ist es ein anderes Verfahren: abgelehnt."""
    if isinstance(digest, str) and digest.startswith("sha256:"):
        h = digest[7:].lower()
        if _SHA256.fullmatch(h):
            return h
    _fehler("Prüfsumme", "GitHub nennt für diese Datei keine SHA-256")


def sha256_datei(pfad):
    with open(pfad, "rb") as f:
        return _sha256(f)


def _sha256(f):
    h = hashlib.sha256()
    f.seek(0)
    for stueck in iter(lambda: f.read(MB), b""):
        h.update(stueck)
    return h.hexdigest()


# --- Manifest -----------------------------------------------------------------------------------------------
def pruefe_pfad(name, wo, tiefe=16):
    """Relativer Pfad in einem Paket (Einträge, start, symbol). Gibt die Teile zurück.

    Nur ASCII-Buchstaben, Ziffern, Leerzeichen und . _ - ~ + @ ( ) [ ] ! $ & ' , ; = – damit sind absolute Pfade,
    Laufwerke, Backslash-Rückwege, Steuerzeichen und Unicode-Tricks (Normalformen, Bidi) ausgeschlossen, und jede
    Datei hat genau eine Adresse.
    """
    if not isinstance(name, str) or not name:
        _fehler(wo, "Pfad fehlt")
    if len(name) > MAX_PFAD:
        _fehler(wo, "Pfad zu lang (höchstens %d Zeichen)" % MAX_PFAD)
    if name.startswith("/"):
        _fehler(wo, "absoluter Pfad")
    if "\\" in name:
        _fehler(wo, "Backslash im Pfad")
    teile = name.split("/")
    if len(teile) > tiefe:
        _fehler(wo, "zu tief verschachtelt (höchstens %d Ebenen)" % tiefe)
    for t in teile:
        if t in ("", ".", ".."):
            _fehler(wo, "leerer Teil, . oder .. im Pfad")
        if len(t) > 255:
            _fehler(wo, "Name zu lang (höchstens 255 Zeichen je Teil)")
        if not _TEIL.fullmatch(t) or t != t.strip(" "):
            _fehler(wo, "unzulässige Zeichen im Namen (erlaubt: A-Z a-z 0-9 Leerzeichen . _ - ~ + @ ( ) [ ] "
                        "! $ & ' , ; =)")
    return teile


def pruefe_domain(d, wo="domains"):
    """Hostname, den eine App erreichen darf. Nur ASCII (internationale Namen als xn--…), keine IP-Adressen,
    keine Ports, keine Platzhalter, nicht localhost."""
    if not isinstance(d, str) or not d.isascii():
        _fehler(wo, "Hostname als ASCII-Text erwartet (internationale Namen als xn--…)")
    h = d.lower()
    teile = h.split(".")
    if len(h) > 253 or len(teile) < 2 or not all(_LABEL.fullmatch(t) for t in teile):
        _fehler(wo, "ungültiger Hostname (ohne Schema, Port und Platzhalter): %s" % _zeigen(d))
    if not re.search(r"[a-z]", teile[-1]):
        _fehler(wo, "IP-Adressen sind nicht erlaubt: %s" % _zeigen(d))
    if teile[-1] == "localhost":
        _fehler(wo, "localhost ist nicht erlaubt")
    return h


def _anzeigetext(v, wo, laenge):
    if not isinstance(v, str) or not v.strip():
        _fehler(wo, "Text erwartet")
    if len(v) > laenge:
        _fehler(wo, "höchstens %d Zeichen" % laenge)
    if v != v.strip():
        _fehler(wo, "Leerraum am Anfang oder Ende")
    for ch in v:
        kat = unicodedata.category(ch)
        if kat[0] == "C" or kat in ("Zl", "Zp") or (kat == "Zs" and ch != " "):
            _fehler(wo, "Steuer-, Format- oder Sonderleerzeichen sind nicht erlaubt")
    return v


def _manifest_pfad(v, wo, endungen):
    if not isinstance(v, str):
        _fehler(wo, "Pfad als Text erwartet")
    pruefe_pfad(v, wo)
    if os.path.splitext(v)[1].lower() not in endungen:
        _fehler(wo, "nur %s" % ", ".join(endungen))
    return v


def pruefe_manifest(roh):
    """onehumanity.json (Bytes) prüfen. Gibt eine bereinigte Kopie mit allen Schlüsseln zurück.

    Pflicht: name (Anzeigename), symbol (Bild im Paket: .png, .svg, .webp), version, domains (Hostnamen, die die
    App erreichen darf). Optional: start (Startseite, Standard index.html), wasm (WebAssembly erlauben, Standard
    false), oeffnet (Typen von Dateien, die die App öffnen kann, OEFFNET_TYPEN; nur in der Kopie, wenn das Manifest
    ihn hat: So bleiben gespeicherte Manifeste von vorher in geprüfter Form, meine_apps). Unbekannte und doppelte
    Schlüssel werden abgelehnt.
    """
    wo = MANIFEST
    if not isinstance(roh, (bytes, bytearray)):
        _fehler(wo, "Bytes erwartet")
    if len(roh) > MAX_MANIFEST:
        _fehler(wo, "zu groß (höchstens %s)" % _groesse(MAX_MANIFEST))
    try:
        obj = load_json(bytes(roh))
    except SchemaError as e:
        _fehler(wo, str(e).replace("Datei: ", "", 1))
    except RecursionError:
        _fehler(wo, "zu tief verschachtelt")
    if not isinstance(obj, dict):
        _fehler(wo, "Objekt erwartet")
    fremd = set(obj) - _MANIFEST_SCHLUESSEL
    if fremd:
        _fehler(wo, "unbekannte Schlüssel: %s" % ", ".join(sorted(_zeigen(k) for k in fremd)))
    fehlt = _MANIFEST_PFLICHT - set(obj)
    if fehlt:
        _fehler(wo, "fehlende Schlüssel: %s" % ", ".join(sorted(fehlt)))
    name = _anzeigetext(obj["name"], wo + ".name", MAX_NAME)
    symbol = _manifest_pfad(obj["symbol"], wo + ".symbol", SYMBOL_ENDUNGEN)
    version = obj["version"]
    if not isinstance(version, str) or not _VERSION.fullmatch(version):
        _fehler(wo + ".version", "1 bis 32 Zeichen aus A-Z a-z 0-9 . _ + -, am Anfang und Ende Buchstabe oder Ziffer")
    domains = obj["domains"]
    if not isinstance(domains, list) or len(domains) > MAX_DOMAINS:
        _fehler(wo + ".domains", "Liste mit höchstens %d Hostnamen erwartet" % MAX_DOMAINS)
    sauber = []
    for i, d in enumerate(domains):
        stelle = "%s.domains[%d]" % (wo, i)
        h = pruefe_domain(d, stelle)
        if h in sauber:
            _fehler(stelle, "doppelt: %s" % h)
        sauber.append(h)
    start = _manifest_pfad(obj.get("start", "index.html"), wo + ".start", START_ENDUNGEN)
    wasm = obj.get("wasm", False)
    if not isinstance(wasm, bool):
        _fehler(wo + ".wasm", "true oder false erwartet")
    m = {"name": name, "symbol": symbol, "version": version, "domains": sauber, "start": start, "wasm": wasm}
    if "oeffnet" in obj:
        m["oeffnet"] = pruefe_oeffnet(obj["oeffnet"], wo + ".oeffnet")
    return m


def pruefe_oeffnet(liste, wo="oeffnet"):
    """Typen von Dateien, die eine App öffnen kann: Liste ohne Doppel aus OEFFNET_TYPEN, in deren Reihenfolge."""
    if not isinstance(liste, list) or len(liste) > len(OEFFNET_TYPEN):
        _fehler(wo, "Liste mit Typen von Dateien erwartet (%s)" % ", ".join(OEFFNET_TYPEN))
    for i, t in enumerate(liste):
        stelle = "%s[%d]" % (wo, i)
        if not isinstance(t, str) or t not in OEFFNET_TYPEN:
            _fehler(stelle, "unbekannter Typ (erlaubt: %s)" % ", ".join(OEFFNET_TYPEN))
        if t in liste[:i]:
            _fehler(stelle, "doppelt: %s" % t)
    return [t for t in OEFFNET_TYPEN if t in liste]


def oeffnet(m):
    """Typen von Dateien, die die App zu diesem (geprüften) Manifest öffnet; ohne den Schlüssel keine."""
    return list(m.get("oeffnet") or ())


# --- CSP ----------------------------------------------------------------------------------------------------
def csp(m):
    """Content-Security-Policy aus einem geprüften Manifest (PLAN.md 3c, Frage 3).

    Scripte nur aus dem Paket (kein Inline-Script, kein eval; WebAssembly nur mit "wasm": true), keine Frames,
    keine Plugins. Die Domains aus dem Manifest gelten für Verbindungen (fetch, WebSocket), Bilder, Ton/Video und
    Schriften – immer mit Schema, denn eine Quelle ohne Schema würde hier nur oneapp: meinen.
    """
    fremd = ["https://" + d for d in m["domains"]]
    script = ["'self'"] + (["'wasm-unsafe-eval'"] if m["wasm"] else [])
    teile = (
        ("default-src", ["'none'"]),
        ("script-src", script),
        ("style-src", ["'self'", "'unsafe-inline'"]),
        ("img-src", ["'self'", "data:", "blob:"] + fremd),
        ("media-src", ["'self'", "data:", "blob:"] + fremd),
        ("font-src", ["'self'", "data:"] + fremd),
        ("connect-src", ["'self'", "data:", "blob:"] + fremd + ["wss://" + d for d in m["domains"]]),
        ("worker-src", ["'self'"]),
        ("manifest-src", ["'self'"]),
        ("frame-src", ["'none'"]),
        ("object-src", ["'none'"]),
        ("base-uri", ["'self'"]),
        ("form-action", ["'self'"]),
    )
    return "; ".join("%s %s" % (k, " ".join(v)) for k, v in teile)


def inhaltsfilter(m):
    """Regeln für den Inhaltsfilter von WebKit (cog --content-filter) aus einem geprüften Manifest; JSON-Text.

    Die CSP hält keine Navigation der ganzen Seite auf: Ohne Filter könnte eine App ihre Kachel per Link oder
    location auf jede Website schicken und Daten in der Adresse mitgeben (in der VM geprüft, tests/vm/test_a2.py).
    Der Filter sperrt in der Kachel jedes Laden über http(s) und ws(s) – Seiten, Unterseiten, Verbindungen –
    außer zu den Domains aus dem Manifest (wie die CSP: https und wss, Standard-Port). Eigene Seiten (oneapp:),
    data: und blob: betrifft er nicht. Die Muster brauchen kein „|“ (das kennt WebKit dort nicht); Hostnamen
    bestehen nach pruefe_domain nur aus a-z, 0-9, „-“ und „.“, zu maskieren ist nur der Punkt.
    """
    regeln = [{"trigger": {"url-filter": "^https?:"}, "action": {"type": "block"}},
              {"trigger": {"url-filter": "^wss?:"}, "action": {"type": "block"}}]
    for d in m["domains"]:
        for schema in ("https", "wss"):
            regeln.append({"trigger": {"url-filter": "^%s://%s/" % (schema, d.replace(".", "\\."))},
                           "action": {"type": "ignore-previous-rules"}})
    return json.dumps(regeln)


def csp_einsetzen(daten, richtlinie, wo="HTML"):
    """Setzt die CSP als erstes Element in eine HTML-Datei (Bytes). Die Datei muss UTF-8 sein.

    Eine <meta>-CSP gilt erst ab der Stelle, an der sie steht – also so früh wie möglich. Nur ein Doctype ganz am
    Anfang darf davor (sonst schaltet WebKit in den Quirks-Modus); er endet wie im HTML-Tokenizer beim ersten ">".
    Kommentare werden nicht übersprungen: "<!-->" ist für den Browser schon ein ganzer Kommentar, ein Script danach
    liefe vor der CSP. Ein UTF-8-BOM am Anfang legt die Kodierung fest, egal welches <meta charset> später kommt.
    """
    if daten.startswith(b"\xef\xbb\xbf"):
        daten = daten[3:]
    try:
        text = daten.decode("utf-8")
    except UnicodeDecodeError:
        _fehler(wo, "kein gültiges UTF-8")
    pos = 0
    rest = text.lstrip("\t\n\x0c\r ")
    if rest[:9].lower() == "<!doctype":
        ende = text.find(">", len(text) - len(rest))
        if ende >= 0:
            pos = ende + 1
    meta = '<meta http-equiv="Content-Security-Policy" content="%s">' % richtlinie
    return ("\ufeff" + text[:pos] + meta + text[pos:]).encode("utf-8")


# --- SVG ----------------------------------------------------------------------------------------------------
def _svg_adresse(wert, wo):
    # Browser entfernen Tab und Zeilenumbruch überall in Adressen und Leerraum am Rand: "java\tscript:" ist
    # javascript:. Erlaubt sind Verweise ohne Schema (#id, bild.png) und eingebettete Rasterbilder.
    w = "".join(ch for ch in wert if ord(ch) > 0x20).lower()
    if _SCHEMA.match(w) and not _BILD_DATEN.match(w):
        _fehler(wo, "Adresse mit Schema ist nicht erlaubt: %s" % _zeigen(wert, 40))


def svg_pruefen(daten, wo="SVG"):
    """Lehnt SVG ab, das als Dokument geöffnet Script ausführen oder Fremdes laden könnte (dort wirkt keine
    <meta>-CSP): Script und andere aktive Elemente, Elemente aus XHTML oder MathML, Ereignis-Attribute (on…),
    Adressen mit Schema (außer data:image/png|jpeg|gif|webp), Animationen von href, xml:base, eine DTD mit
    internem Teil (Entities), Verarbeitungsanweisungen (xml-stylesheet -> XSLT) und andere Kodierungen als UTF-8.
    Prüft beim Lesen (expat), ohne einen Baum aufzubauen.
    """
    if daten.startswith(b"\xef\xbb\xbf"):
        daten = daten[3:]
    try:
        daten.decode("utf-8")
    except UnicodeDecodeError:
        _fehler(wo, "kein gültiges UTF-8")
    gesehen = []

    def deklaration(version, kodierung, standalone):
        if kodierung is not None and kodierung.lower() != "utf-8":
            _fehler(wo, "nur UTF-8 erlaubt")

    def anweisung(ziel, inhalt):
        _fehler(wo, "Verarbeitungsanweisungen (z. B. xml-stylesheet) sind nicht erlaubt")

    def doctype(name, system_id, public_id, intern):
        if intern:
            _fehler(wo, "DTD mit eigenen Entities ist nicht erlaubt")

    def entity(*_):
        _fehler(wo, "Entities sind nicht erlaubt")

    def element(name, attribute):
        ns, _, lokal = name.rpartition(" ")
        if not gesehen:
            if (ns, lokal) != (_SVG, "svg"):
                _fehler(wo, "das oberste Element ist kein <svg>")
            gesehen.append(True)
        klein = lokal.lower()
        if ns in (_XHTML, _MATHML) or klein in _SVG_VERBOTEN:
            _fehler(wo, "Element <%s> ist nicht erlaubt" % _zeigen(lokal, 40))
        for a_name, wert in attribute.items():
            a_ns, _, a_lokal = a_name.rpartition(" ")
            a = a_lokal.lower()
            if a.startswith("on"):
                _fehler(wo, "Ereignis-Attribut %s ist nicht erlaubt" % _zeigen(a_lokal, 40))
            if a_ns == _XML and a == "base":
                _fehler(wo, "xml:base ist nicht erlaubt")
            if a in _SVG_ADRESSEN:
                _svg_adresse(wert, wo)
        if klein in _SVG_ANIMATION:
            ziel = attribute.get("attributeName", "").rpartition(":")[2].strip().lower()
            if ziel in _SVG_ADRESSEN or ziel.startswith("on"):
                _fehler(wo, "Animation von %s ist nicht erlaubt" % _zeigen(ziel, 40))

    p = expat.ParserCreate("utf-8", " ")
    p.XmlDeclHandler = deklaration
    p.ProcessingInstructionHandler = anweisung
    p.StartDoctypeDeclHandler = doctype
    p.EntityDeclHandler = entity
    p.UnparsedEntityDeclHandler = entity
    p.ExternalEntityRefHandler = entity
    p.SkippedEntityHandler = entity       # Verweis auf eine nicht deklarierte Entity (externe DTD)
    p.StartElementHandler = element
    try:
        p.Parse(daten, True)
    except expat.ExpatError as e:
        _fehler(wo, "kein gültiges SVG (%s)" % e)
    if not gesehen:
        _fehler(wo, "kein SVG")


# --- Entpacken ----------------------------------------------------------------------------------------------
def entpacken(paket, app_ordner, sha256, erwartet=None, tag=None, grenzen=None):
    """Prüft und entpackt ein Paket nach <app_ordner>/<version>.

    sha256 (Pflicht, Hex): die Prüfsumme von GitHub; verglichen, bevor das Archiv geöffnet wird.
    erwartet: das vor der Bestätigung angezeigte Manifest (pruefe_manifest); weicht das im Paket ab, bricht die
    Installation ab. tag: das Release-Tag; die Version im Manifest muss dazu passen (ohne führendes v).
    Gibt {"manifest", "pfad", "dateien", "bytes", "csp"} zurück; wirft PaketFehler.
    Dateien sind danach nur lesbar (0400), Ordner 0700 – die Rechte aus dem Archiv gelten nie.
    """
    g = grenzen or Grenzen()
    if not isinstance(sha256, str) or not _SHA256.fullmatch(sha256.lower()):
        _fehler("Prüfsumme", "SHA-256 als Hex erwartet")
    with open(paket, "rb") as f:
        groesse = os.fstat(f.fileno()).st_size
        if groesse > g.paket:
            _fehler("Paket", "zu groß (höchstens %s)" % _groesse(g.paket))
        if not hmac.compare_digest(_sha256(f), sha256.lower()):
            _fehler("Paket", "Prüfsumme stimmt nicht – Datei unterwegs verändert oder falsches Release")
        try:
            _ende_pruefen(f, groesse, g)
            with zipfile.ZipFile(f) as zf:
                return _aus_archiv(zf, f, app_ordner, erwartet, tag, g)
        except PaketFehler:
            raise
        except _ZIP_FEHLER as e:
            raise PaketFehler("Paket: beschädigtes oder nicht unterstütztes ZIP-Archiv (%s)" % _zeigen(str(e)))


def reste_entfernen(app_ordner):
    """Zwischenordner eines abgebrochenen Entpackens (Absturz, Strom weg) löschen. Gibt die Anzahl zurück."""
    try:
        namen = os.listdir(app_ordner)
    except FileNotFoundError:
        return 0
    weg = [n for n in namen if n.startswith(ZWISCHEN)]
    for n in weg:
        shutil.rmtree(os.path.join(app_ordner, n), ignore_errors=True)
    return len(weg)


_ENDE = struct.Struct("<4s4H2LH")       # Ende des Inhaltsverzeichnisses (wie zipfile.structEndArchive)


def _ende_pruefen(f, groesse, g):
    """Liest das Ende des Archivs wie zipfile (_EndRecData) und begrenzt Einträge und Inhaltsverzeichnis, bevor
    zipfile es einliest: Dort kostet jeder Eintrag ein Objekt – ein 50-MB-Paket aus Millionen winziger Einträge
    würde den Speicher des Daemons füllen. ZIP64 und mehrteilige Archive braucht kein Paket dieser Größe."""
    if groesse < _ENDE.size:
        _fehler("Paket", "kein ZIP-Archiv")
    f.seek(groesse - _ENDE.size)
    daten = f.read(_ENDE.size)
    if daten[:4] == b"PK\x05\x06" and daten[-2:] == b"\0\0":
        pos = groesse - _ENDE.size
    else:
        anfang = max(groesse - 0x10000 - _ENDE.size, 0)
        f.seek(anfang)
        daten = f.read()
        i = daten.rfind(b"PK\x05\x06")
        if i < 0 or len(daten) - i < _ENDE.size:
            _fehler("Paket", "kein ZIP-Archiv")
        pos = anfang + i
        daten = daten[i:i + _ENDE.size]
    _sig, disk, disk_vz, anzahl_hier, anzahl, vz_groesse, vz_start, _ = _ENDE.unpack(daten)
    if disk or disk_vz or anzahl_hier != anzahl:
        _fehler("Paket", "mehrteilige ZIP-Archive werden nicht unterstützt")
    zip64 = anzahl == 0xFFFF or vz_groesse == 0xFFFFFFFF or vz_start == 0xFFFFFFFF
    if not zip64 and pos >= 20:
        f.seek(pos - 20)
        zip64 = f.read(4) == b"PK\x06\x07"
    if zip64:
        _fehler("Paket", "ZIP64 wird nicht unterstützt")
    if anzahl > g.eintraege:
        _fehler("Paket", "zu viele Einträge (höchstens %d)" % g.eintraege)
    if vz_groesse > g.verzeichnis:
        _fehler("Paket", "Inhaltsverzeichnis zu groß (höchstens %s)" % _groesse(g.verzeichnis))


def _ist_rest(teile):
    letzter = teile[-1]
    return (teile[0] == "__MACOSX" or letzter in RESTE or letzter.startswith("._")
            or letzter.lower().endswith(".map"))


def _eintraege(zf, f, g):
    """Prüft das ganze Inhaltsverzeichnis, bevor etwas geschrieben wird. Gibt {pfad: (info, typ)} der Dateien
    zurück, die entpackt werden (ohne Ordner und Packreste)."""
    infos = zf.infolist()
    if len(infos) > g.eintraege:
        _fehler("Paket", "zu viele Einträge (höchstens %d)" % g.eintraege)
    namen = set()
    ordner = set()
    dateien = {}
    summe = 0
    for info in infos:
        roh = info.orig_filename
        wo = _zeigen(roh)
        if roh != info.filename:
            _fehler(wo, "Nullzeichen im Namen")
        if info.flag_bits & 0x41:
            _fehler(wo, "verschlüsselt")
        if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            _fehler(wo, "Packverfahren nicht unterstützt (nur ohne Kompression oder Deflate)")
        art = stat.S_IFMT(info.external_attr >> 16)
        if art not in (0, stat.S_IFREG, stat.S_IFDIR):
            _fehler(wo, "Link oder Sonderdatei")
        ist_ordner = roh.endswith("/")
        if art == stat.S_IFDIR and not ist_ordner:
            _fehler(wo, "Ordner ohne / am Ende")
        name = roh[:-1] if ist_ordner else roh
        teile = pruefe_pfad(name, wo, g.tiefe)
        if teile[0] == EINGANG:
            _fehler(wo, "Der Ordner %s ist reserviert: Dort bekommt die App Dateien, die man mit ihr öffnet" % EINGANG)
        if name in namen:
            _fehler(wo, "doppelt im Paket")
        namen.add(name)
        if _ist_rest(teile):
            continue
        for i in range(1, len(teile)):
            ordner.add("/".join(teile[:i]))
        if ist_ordner:
            if info.file_size:
                _fehler(wo, "Ordner mit Inhalt")
            ordner.add(name)
            continue
        endung = os.path.splitext(teile[-1])[1].lower()
        typ = TYPEN.get(endung)
        if typ is None:
            _fehler(wo, "Dateityp %s ist nicht erlaubt" % (_zeigen(endung, 20) if endung else "ohne Endung"))
        if info.file_size > g.datei:
            _fehler(wo, "zu groß (höchstens %s je Datei)" % _groesse(g.datei))
        summe += info.file_size
        if summe > g.entpackt:
            _fehler("Paket", "entpackt zu groß (höchstens %s)" % _groesse(g.entpackt))
        dateien[name] = (info, typ)
        if len(dateien) > g.dateien:
            _fehler("Paket", "zu viele Dateien (höchstens %d)" % g.dateien)
    beides = ordner.intersection(dateien)
    if beides:
        _fehler(_zeigen(sorted(beides)[0]), "ist zugleich Datei und Ordner")
    _ueberlappung(f, infos)
    return dateien


def _ueberlappung(f, infos):
    """Jeder Eintrag braucht einen eigenen Bereich (lokaler Kopf + Daten). Überlappen sich Bereiche, teilen sich
    Einträge Daten – so entstehen Zip-Bomben ("overlapping files"). zipfile prüft das erst ab Python 3.12 und
    bei gleichem Anfang nur mit einer Warnung; hier für alle Versionen gleich, bevor etwas gelesen wird."""
    ende = 0
    for info in sorted(infos, key=lambda i: i.header_offset):
        if info.header_offset < ende:
            _fehler(_zeigen(info.orig_filename), "Einträge überlappen sich (mögliche Zip-Bombe)")
        f.seek(info.header_offset)
        kopf = f.read(30)
        if len(kopf) != 30 or kopf[:4] != b"PK\x03\x04":
            _fehler(_zeigen(info.orig_filename), "lokaler Kopf fehlt (beschädigtes ZIP-Archiv)")
        name_laenge, extra_laenge = struct.unpack("<HH", kopf[26:30])
        ende = info.header_offset + 30 + name_laenge + extra_laenge + info.compress_size


def _passt_zum_manifest(m, dateien):
    start = dateien.get(m["start"])
    if start is None or start[1] != "html":
        _fehler(MANIFEST, "Startseite %s fehlt im Paket" % m["start"])
    symbol = dateien.get(m["symbol"])
    if symbol is None:
        _fehler(MANIFEST, "Symbol %s fehlt im Paket" % m["symbol"])
    if symbol[0].file_size > MAX_SYMBOL:
        _fehler(MANIFEST, "Symbol zu groß (höchstens %s)" % _groesse(MAX_SYMBOL))
    if not m["wasm"]:
        for name, (_info, typ) in dateien.items():
            if typ == "wasm":
                _fehler(_zeigen(name), 'WebAssembly nur mit "wasm": true im Manifest')


def _aus_archiv(zf, f, app_ordner, erwartet, tag, g):
    dateien = _eintraege(zf, f, g)
    if MANIFEST not in dateien:
        _fehler("Paket", "%s fehlt im obersten Ordner" % MANIFEST)
    m = pruefe_manifest(_lesen(zf, dateien[MANIFEST][0], MAX_MANIFEST, MANIFEST))
    if tag is not None and m["version"] != version_aus_tag(tag):
        _fehler(MANIFEST, "Version %s passt nicht zum Release %s" % (m["version"], _zeigen(tag, 40)))
    if erwartet is not None and m != erwartet:
        anders = sorted(k for k in m if m[k] != erwartet.get(k))
        _fehler(MANIFEST, "weicht vom angezeigten Manifest ab (%s)" % ", ".join(anders))
    _passt_zum_manifest(m, dateien)
    richtlinie = csp(m)
    ziel = os.path.join(app_ordner, m["version"])
    zwischen = None
    fertig = False
    try:
        os.makedirs(app_ordner, mode=0o700, exist_ok=True)
        if os.path.lexists(ziel):
            _fehler("Paket", "Version %s ist schon installiert" % m["version"])
        zwischen = tempfile.mkdtemp(prefix=ZWISCHEN, dir=app_ordner)
        summe = _schreiben(zf, dateien, zwischen, richtlinie, g)
        os.sync()                   # erst alles auf der Platte, dann umbenennen: nach Stromausfall ganz oder gar nicht
        os.rename(zwischen, ziel)
        fertig = True
    except OSError as e:
        raise PaketFehler("Paket: Speichern fehlgeschlagen (%s)" % (e.strerror or e))
    finally:
        if zwischen and not fertig:
            shutil.rmtree(zwischen, ignore_errors=True)
    return {"manifest": m, "pfad": ziel, "dateien": len(dateien), "bytes": summe, "csp": richtlinie}


def _lesen(zf, info, grenze, wo):
    with zf.open(info) as quelle:
        daten = quelle.read(grenze + 1)
    if len(daten) > grenze:
        _fehler(wo, "zu groß zum Prüfen (höchstens %s)" % _groesse(grenze))
    return daten


def _grenzen(groesse, summe, wo, g):
    if groesse > g.datei:
        _fehler(wo, "zu groß (höchstens %s je Datei)" % _groesse(g.datei))
    if summe > g.entpackt:
        _fehler("Paket", "entpackt zu groß (höchstens %s)" % _groesse(g.entpackt))


def _kein_markup(kopf, wo):
    rest = kopf[3:] if kopf.startswith(b"\xef\xbb\xbf") else kopf
    if rest.lstrip(b"\t\n\x0c\r ").startswith(b"<"):
        _fehler(wo, "beginnt wie HTML oder XML – Markup nur in .html, .htm und .svg")


def _neu(pfad):
    # O_EXCL und O_NOFOLLOW: nie eine vorhandene Datei oder einen Link überschreiben. 0400 gilt erst für spätere
    # Öffnungen; dieser Dateideskriptor darf schreiben.
    fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o400)
    return open(fd, "wb")


def _kopieren(zf, info, ziel, wo, summe, g):
    """Entpackt eine Datei Stück für Stück und zählt mit (Grenzen gelten unabhängig von den Angaben im Archiv)."""
    groesse = 0
    kopf = b""
    with _neu(ziel) as aus, zf.open(info) as quelle:
        while True:
            stueck = quelle.read(64 * 1024)
            if not stueck:
                break
            groesse += len(stueck)
            summe += len(stueck)
            _grenzen(groesse, summe, wo, g)
            if len(kopf) < KOPF:
                kopf += stueck[:KOPF - len(kopf)]
                if len(kopf) >= KOPF:
                    _kein_markup(kopf, wo)
            aus.write(stueck)
    if len(kopf) < KOPF:
        _kein_markup(kopf, wo)
    return summe


def _schreiben(zf, dateien, zwischen, richtlinie, g):
    erstellt = set()
    summe = 0
    for name, (info, typ) in dateien.items():
        teile = name.split("/")
        ordner = zwischen
        for t in teile[:-1]:
            ordner = os.path.join(ordner, t)
            if ordner not in erstellt:
                os.mkdir(ordner, 0o700)
                erstellt.add(ordner)
        ziel = os.path.join(ordner, teile[-1])
        wo = _zeigen(name)
        if os.path.commonpath([zwischen, os.path.normpath(ziel)]) != zwischen:
            _fehler(wo, "Pfad außerhalb des Pakets")      # nach pruefe_pfad unmöglich; zweite Sicherung
        if typ in ("html", "svg"):
            daten = _lesen(zf, info, g.geprueft, wo)
            if typ == "html":
                daten = csp_einsetzen(daten, richtlinie, wo)
            else:
                svg_pruefen(daten, wo)
            summe += len(daten)
            _grenzen(len(daten), summe, wo, g)
            with _neu(ziel) as aus:
                aus.write(daten)
        else:
            summe = _kopieren(zf, info, ziel, wo, summe, g)
    return summe
