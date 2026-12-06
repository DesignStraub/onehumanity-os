"""OS-Pakete (Updater U4, PLAN.md 3g): bauen (make release, auf dem Mac) und prüfen und entpacken (Einstellungs-
Dienst, root). Nur Standardbibliothek.

Paket onehumanity-os-<version>.zip:
  VERSION            die Version, eine Zeile (wie die Datei VERSION im Repo)
  CHANGELOG.json     {"version": "<version>", "punkte": [1–3 Texte je höchstens 120 Zeichen], "details": "…"}
                     ("details" optional, höchstens 2000 Zeichen; Anzeige nur als Text)
  onehumanity_os/…   der Daemon und seine Dienste
  shell/…            die Seiten (mit herz.svg aus startbild/)
Signatur: minisign, Datei <paket>.minisig. Der signierte „trusted comment“ ist genau
  version=<version> kanal=<stabil|vorschau>
und bindet Version und Kanal an die Signatur: Ein altes, gültig signiertes Paket lässt sich so nicht als neues
unterschieben, und eine Vorschau nicht als stabile Version.

Entpacken nutzt die Prüfungen des App-Store-Entpackers (apppaket: Ende des Archivs, Pfade, überlappende Einträge,
Grenzen), aber eigene Regeln für Systemcode: nur bekannte Ordner und Dateitypen, kein Link, keine Sonderdatei,
Rechte immer 0755 (Ordner) und 0644 (Dateien), Besitzer der Aufrufer (im Einstellungs-Dienst root). Erst wenn
alles geschrieben ist, wird der Zwischenordner .neu-* in versionen/<version> umbenannt.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import unicodedata
import zipfile

from .apppaket import (MB, Grenzen, PaketFehler, _ende_pruefen, _fehler, _groesse, _ueberlappung, _zeigen,
                       _ZIP_FEHLER, pruefe_pfad)

ZWISCHEN = ".neu-"            # abgebrochene Entpack-Ordner räumt der Starter weg (starter.aus_eingang, aufzuraeumen)
CHANGELOG = "CHANGELOG.json"
VERSION_DATEI = "VERSION"
KANAELE = ("stabil", "vorschau")
MAX_PAKET = 16 * MB
MAX_CHANGELOG = 8 * 1024
MAX_VERSION_DATEI = 64
MAX_PUNKTE = 3
MAX_PUNKT = 120
MAX_DETAILS = 2000
GRENZEN = Grenzen(paket=MAX_PAKET, entpackt=64 * MB, dateien=2000, datei=8 * MB, tiefe=8, eintraege=4000,
                  verzeichnis=1 * MB, geprueft=8 * MB)
# Erlaubte Dateitypen je Ordner. Großzügiger als der Code heute, weil die *alte* Version eine neue prüft: Was sie
# nicht kennt, kann keine spätere Version je mitbringen. Nie: ausführbare Dateien, native Bibliotheken, .pth.
ENDUNGEN = {
    "onehumanity_os": (".py", ".json", ".txt"),
    "shell": (".html", ".css", ".js", ".mjs", ".svg", ".json", ".png", ".webp", ".woff2", ".txt"),
}
PFLICHT = (VERSION_DATEI, CHANGELOG, "onehumanity_os/__init__.py", "onehumanity_os/__main__.py",
           "onehumanity_os/einstellungen_dienst.py")
# Wie starter.py und einstellungen_dienst.py (test_ospaket prüft, dass alle gleich sind)
_VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(?:-[a-z0-9]{1,24}(?:\.[a-z0-9]{1,24}){0,3})?")
_KOMMENTAR = re.compile(r"version=(\S{1,80}) kanal=(\S{1,20})")
_ZEIT = (1980, 1, 1, 0, 0, 0)  # feste Zeit im Archiv: dasselbe Repo ergibt (mit derselben zlib) dasselbe Paket
# Öffentlicher minisign-Schlüssel, wie ihn das Gerät annimmt (Einstellungs-Dienst und make release): eine Zeile mit
# Base64 von "Ed" + Schlüssel-ID + 32 Bytes, also Ed25519. Das Gerät prüft mit minisign 0.12 aus Debian, das nur
# Ed25519 kennt. minisign 2.0 (Homebrew) erzeugt ohne -E Schlüssel mit SLH-DSA (Base64 beginnt mit "U0").
SCHLUESSEL_ZEILE = re.compile(r"RW[A-Za-z0-9+/]{54}")
MAX_SCHLUESSEL = 1024


class SpeichernFehlgeschlagen(Exception):
    """Das Paket war in Ordnung, aber Schreiben ging nicht (Platte voll, E/A-Fehler): kein Fehler des Pakets.
    Absichtlich weder PaketFehler noch OSError (die fängt _mit_archiv als kaputtes Archiv)."""


def gueltige_version(v):
    return isinstance(v, str) and _VERSION.fullmatch(v) is not None


def strenge_version(v):
    """Gültig und wie SemVer ohne führende Null in Zahlen (Kern und rein numerische Teile der Vorabversion). Sonst
    wären 1.2.3 und 1.02.3 zwei Namen mit derselben Reihenfolge; die Liste 'abgelehnt' vergleicht aber Namen.
    Gilt für signierte Kommentare und make release; der Name im Starter bleibt bei gueltige_version."""
    if not gueltige_version(v):
        return False
    kern, _, vor = v.partition("-")
    teile = kern.split(".") + (vor.split(".") if vor else [])
    return not any(t.isdigit() and len(t) > 1 and t.startswith("0") for t in teile)


def ordnung(v):
    """Sortierschlüssel wie starter.ordnung (SemVer): 1.2.3-dev.2 < 1.2.3-dev.10 < 1.2.3 < 1.2.10."""
    kern, _, vor = v.partition("-")
    teile = tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in vor.split(".")) if vor else ()
    return tuple(int(x) for x in kern.split(".")), (0, teile) if vor else (1, ())


def paket_name(version):
    return "onehumanity-os-%s.zip" % version


# --- Changelog und signierter Kommentar -------------------------------------------------------------------------
def _text(v, wo, laenge, zeilen=False):
    if not isinstance(v, str) or not v.strip():
        _fehler(CHANGELOG, "%s: Text erwartet" % wo)
    if len(v) > laenge:
        _fehler(CHANGELOG, "%s: höchstens %d Zeichen" % (wo, laenge))
    for c in v:
        if c == "\n" and zeilen:
            continue
        if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"):
            _fehler(CHANGELOG, "%s: Steuer- oder Formatzeichen U+%04X" % (wo, ord(c)))
    return v


def _ohne_doppelte(paare):
    d = {}
    for k, v in paare:
        if k in d:
            _fehler(CHANGELOG, "Schlüssel %s doppelt" % _zeigen(k, 30))
        d[k] = v
    return d


def lies_changelog(daten, version=None):
    """Bytes von CHANGELOG.json -> geprüftes dict. version: muss dazu passen (sonst gehört er zu einem anderen
    Release)."""
    if len(daten) > MAX_CHANGELOG:
        _fehler(CHANGELOG, "zu groß (höchstens %d Bytes)" % MAX_CHANGELOG)
    try:
        obj = json.loads(daten.decode("utf-8"), object_pairs_hook=_ohne_doppelte)
    except (UnicodeDecodeError, ValueError, RecursionError) as e:
        if isinstance(e, PaketFehler):
            raise
        _fehler(CHANGELOG, "kein gültiges JSON in UTF-8")
    return pruefe_changelog(obj, version)


def pruefe_changelog(obj, version=None):
    if not isinstance(obj, dict) or set(obj) - {"version", "punkte", "details"} or not {"version", "punkte"} <= set(obj):
        _fehler(CHANGELOG, 'erwartet {"version", "punkte", optional "details"}')
    if not gueltige_version(obj["version"]):
        _fehler(CHANGELOG, "version: keine gültige Versionsnummer")
    if version is not None and obj["version"] != version:
        _fehler(CHANGELOG, "gehört zu Version %s, nicht zu %s" % (obj["version"], _zeigen(version, 40)))
    punkte = obj["punkte"]
    if not isinstance(punkte, list) or not 1 <= len(punkte) <= MAX_PUNKTE:
        _fehler(CHANGELOG, "punkte: 1 bis %d Texte" % MAX_PUNKTE)
    for i, p in enumerate(punkte):
        _text(p, "punkte[%d]" % i, MAX_PUNKT)
    aus = {"version": obj["version"], "punkte": list(punkte)}
    if obj.get("details") is not None:
        aus["details"] = _text(obj["details"], "details", MAX_DETAILS, zeilen=True)
    return aus


def kommentar(version, kanal):
    """Der signierte Kommentar für minisign -t (make release)."""
    if not strenge_version(version):
        raise PaketFehler("Version: keine gültige Versionsnummer (ohne führende Nullen): %s" % _zeigen(version, 40))
    if kanal not in KANAELE:
        raise PaketFehler("Kanal: stabil oder vorschau, nicht %s" % _zeigen(kanal, 20))
    return "version=%s kanal=%s" % (version, kanal)


def lies_kommentar(text):
    """Ausgabe von minisign -V -Q (der geprüfte Kommentar) -> (version, kanal); sonst PaketFehler."""
    if not isinstance(text, str):
        raise PaketFehler("Signatur: kein Kommentar")
    m = _KOMMENTAR.fullmatch(text[:-1] if text.endswith("\n") else text)
    if not m or not strenge_version(m.group(1)) or m.group(2) not in KANAELE:
        raise PaketFehler("Signatur: Kommentar ist nicht „version=… kanal=stabil|vorschau“ (%s)" % _zeigen(text, 60))
    return m.group(1), m.group(2)


def schluessel_zeile(text):
    """Inhalt einer öffentlichen minisign-Schlüsseldatei (bytes) -> die Schlüssel-Zeile, wenn das Gerät den Schlüssel
    annimmt: höchstens MAX_SCHLUESSEL Bytes und genau eine Zeile mit einem Ed25519-Schlüssel. Sonst None."""
    if len(text) > MAX_SCHLUESSEL:
        return None
    zeilen = [z for z in text.decode("ascii", "replace").splitlines() if SCHLUESSEL_ZEILE.fullmatch(z)]
    return zeilen[0] if len(zeilen) == 1 else None


# --- Prüfen und Entpacken -------------------------------------------------------------------------------------
def _eintraege(zf, f, g):
    """Prüft das ganze Inhaltsverzeichnis, bevor etwas geschrieben wird -> {pfad: info} der Dateien."""
    infos = zf.infolist()
    if len(infos) > g.eintraege:
        _fehler("Paket", "zu viele Einträge (höchstens %d)" % g.eintraege)
    namen, ordner, dateien = set(), set(), {}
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
        if name in namen:
            _fehler(wo, "doppelt im Paket")
        namen.add(name)
        if len(teile) == 1:
            if (name not in ENDUNGEN if ist_ordner else name not in (VERSION_DATEI, CHANGELOG)):
                _fehler(wo, "gehört nicht in ein OS-Paket (oben nur VERSION, CHANGELOG.json, onehumanity_os/, "
                            "shell/)")
        elif teile[0] not in ENDUNGEN:
            _fehler(wo, "gehört nicht in ein OS-Paket (nur onehumanity_os/ und shell/)")
        for i in range(1, len(teile)):
            ordner.add("/".join(teile[:i]))
        if ist_ordner:
            if info.file_size:
                _fehler(wo, "Ordner mit Inhalt")
            ordner.add(name)
            continue
        if len(teile) > 1:
            endung = os.path.splitext(teile[-1])[1]         # genau so geschrieben: Python lädt nur .py, nicht .PY
            if endung not in ENDUNGEN[teile[0]] or teile[-1].startswith("."):
                _fehler(wo, "Dateityp %s ist in %s/ nicht erlaubt" % (_zeigen(endung, 20) or "ohne Endung", teile[0]))
        if info.file_size > g.datei:
            _fehler(wo, "zu groß (höchstens %s je Datei)" % _groesse(g.datei))
        summe += info.file_size
        if summe > g.entpackt:
            _fehler("Paket", "entpackt zu groß (höchstens %s)" % _groesse(g.entpackt))
        dateien[name] = info
        if len(dateien) > g.dateien:
            _fehler("Paket", "zu viele Dateien (höchstens %d)" % g.dateien)
    beides = ordner.intersection(dateien)
    if beides:
        _fehler(_zeigen(sorted(beides)[0]), "ist zugleich Datei und Ordner")
    for p in PFLICHT:
        if p not in dateien:
            _fehler("Paket", "%s fehlt" % p)
    _ueberlappung(f, infos)
    return dateien


def _lesen(zf, info, grenze, wo):
    with zf.open(info) as quelle:
        daten = quelle.read(grenze + 1)
    if len(daten) > grenze:
        _fehler(wo, "zu groß (höchstens %d Bytes)" % grenze)
    return daten


def _inhalt(zf, dateien, version):
    """VERSION und CHANGELOG.json lesen und gegen die signierte Version prüfen -> Changelog."""
    roh = _lesen(zf, dateien[VERSION_DATEI], MAX_VERSION_DATEI, VERSION_DATEI)
    try:
        v = roh.decode("ascii").strip()
    except UnicodeDecodeError:
        v = None
    if v != version:
        _fehler(VERSION_DATEI, "%s passt nicht zur signierten Version %s" % (
            "unlesbar" if v is None else _zeigen(v, 40), version))
    return lies_changelog(_lesen(zf, dateien[CHANGELOG], MAX_CHANGELOG, CHANGELOG), version)


def pruefen(paket, version, grenzen=None):
    """Prüft ein Paket, ohne etwas zu schreiben -> Changelog (make release prüft so sein eigenes Ergebnis)."""
    g = grenzen or GRENZEN
    return _mit_archiv(paket, g, lambda zf, f: _inhalt(zf, _eintraege(zf, f, g), version))


def entpacken(paket, ziel_ordner, version, grenzen=None):
    """Prüft das Paket und entpackt es nach <ziel_ordner>/<version> (im Gerät: eingang/). version: die signierte
    Version (lies_kommentar); VERSION und CHANGELOG.json im Paket müssen dazu passen. -> {"version", "pfad",
    "dateien", "bytes", "changelog"}; wirft PaketFehler (Paket) oder SpeichernFehlgeschlagen (Platte). Nichts
    bleibt liegen, wenn etwas nicht stimmt."""
    if not gueltige_version(version):
        raise PaketFehler("Version: keine gültige Versionsnummer")
    g = grenzen or GRENZEN
    return _mit_archiv(paket, g, lambda zf, f: _aus_archiv(zf, f, ziel_ordner, version, g))


def _mit_archiv(paket, g, fn):
    with open(paket, "rb") as f:
        groesse = os.fstat(f.fileno()).st_size
        if groesse > g.paket:
            _fehler("Paket", "zu groß (höchstens %s)" % _groesse(g.paket))
        try:
            _ende_pruefen(f, groesse, g)
            with zipfile.ZipFile(f) as zf:
                return fn(zf, f)
        except PaketFehler:
            raise
        except _ZIP_FEHLER as e:
            raise PaketFehler("Paket: beschädigtes oder nicht unterstütztes ZIP-Archiv (%s)" % _zeigen(str(e)))


def _aus_archiv(zf, f, ziel_ordner, version, g):
    dateien = _eintraege(zf, f, g)
    changelog = _inhalt(zf, dateien, version)
    ziel = os.path.join(ziel_ordner, version)
    zwischen = None
    fertig = False
    try:
        if os.path.lexists(ziel):
            _fehler("Paket", "Version %s liegt schon vor" % version)
        zwischen = tempfile.mkdtemp(prefix=ZWISCHEN, dir=ziel_ordner)
        summe = _schreiben(zf, dateien, zwischen, g)
        os.chmod(zwischen, 0o755)
        os.sync()                   # erst alles auf der Platte, dann umbenennen: nach Stromausfall ganz oder gar nicht
        os.rename(zwischen, ziel)
        fertig = True
    except OSError as e:
        raise SpeichernFehlgeschlagen("Speichern fehlgeschlagen (%s)" % (e.strerror or e))
    finally:
        if zwischen and not fertig:
            shutil.rmtree(zwischen, ignore_errors=True)
    return {"version": version, "pfad": ziel, "dateien": len(dateien), "bytes": summe, "changelog": changelog}


def _schreiben(zf, dateien, zwischen, g):
    erstellt = set()
    summe = 0
    for name in sorted(dateien):
        info = dateien[name]
        teile = name.split("/")
        ordner = zwischen
        for t in teile[:-1]:
            ordner = os.path.join(ordner, t)
            if ordner not in erstellt:
                os.mkdir(ordner, 0o755)
                os.chmod(ordner, 0o755)             # unabhängig von der umask
                erstellt.add(ordner)
        ziel = os.path.join(ordner, teile[-1])
        wo = _zeigen(name)
        if os.path.commonpath([zwischen, os.path.normpath(ziel)]) != zwischen:
            _fehler(wo, "Pfad außerhalb des Pakets")      # nach pruefe_pfad unmöglich; zweite Sicherung
        fd = os.open(ziel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o644)
        groesse = 0
        with open(fd, "wb") as aus, zf.open(info) as quelle:
            os.fchmod(aus.fileno(), 0o644)
            while True:
                stueck = quelle.read(64 * 1024)
                if not stueck:
                    break
                groesse += len(stueck)
                summe += len(stueck)
                if groesse > g.datei:
                    _fehler(wo, "zu groß (höchstens %s je Datei)" % _groesse(g.datei))
                if summe > g.entpackt:
                    _fehler("Paket", "entpackt zu groß (höchstens %s)" % _groesse(g.entpackt))
                aus.write(stueck)
    return summe


# --- Bauen (make release) -------------------------------------------------------------------------------------
def _dateien_im_repo(quelle):
    """[(Pfad im Paket, Pfad auf der Platte)] aus onehumanity_os/ und shell/ (ohne __pycache__ und Reste)."""
    aus = []
    for oben, endungen in sorted(ENDUNGEN.items()):
        wurzel = os.path.join(quelle, oben)
        for ordner, unter, namen in os.walk(wurzel):
            unter[:] = sorted(u for u in unter if u != "__pycache__")
            for n in sorted(namen):
                if n.endswith(".pyc") or n == ".DS_Store":
                    continue
                pfad = os.path.join(ordner, n)
                im_paket = os.path.relpath(pfad, quelle).replace(os.sep, "/")
                if not stat.S_ISREG(os.lstat(pfad).st_mode):
                    raise PaketFehler("%s: keine normale Datei (Link?)" % im_paket)
                if os.path.splitext(n)[1] not in endungen:
                    raise PaketFehler("%s: Dateityp in %s/ nicht erlaubt" % (im_paket, oben))
                aus.append((im_paket, pfad))
    herz = os.path.join(quelle, "startbild", "herz.svg")
    if "shell/herz.svg" not in dict(aus) and os.path.isfile(herz):
        aus.append(("shell/herz.svg", herz))       # wie install.sh: das Weltherz auch für die Seiten des Daemons
    return sorted(aus)


def bauen(quelle, ziel_ordner):
    """Baut onehumanity-os-<VERSION>.zip aus dem Repo (VERSION, CHANGELOG.json, onehumanity_os/, shell/) und prüft
    es wie das Gerät. -> (Pfad, Version). Die Signatur macht make release danach mit minisign."""
    with open(os.path.join(quelle, VERSION_DATEI), "rb") as f:
        version = f.read(MAX_VERSION_DATEI + 1).decode("ascii", "replace").strip()
    if not strenge_version(version):
        raise PaketFehler("VERSION: keine gültige Versionsnummer (ohne führende Nullen): %s" % _zeigen(version, 40))
    with open(os.path.join(quelle, CHANGELOG), "rb") as f:
        changelog = f.read(MAX_CHANGELOG + 1)
    lies_changelog(changelog, version)
    os.makedirs(ziel_ordner, exist_ok=True)
    ziel = os.path.join(ziel_ordner, paket_name(version))
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as zf:
        for name, daten in ((VERSION_DATEI, (version + "\n").encode("ascii")), (CHANGELOG, changelog)):
            zf.writestr(_info(name), daten, compress_type=zipfile.ZIP_DEFLATED)
        for name, pfad in _dateien_im_repo(quelle):
            with open(pfad, "rb") as f:
                zf.writestr(_info(name), f.read(), compress_type=zipfile.ZIP_DEFLATED)
    tmp = ziel + ".tmp"
    with open(tmp, "wb") as f:
        f.write(puffer.getvalue())
    try:
        pruefen(tmp, version)                      # so prüft auch das Gerät (ohne Signatur)
    except PaketFehler:
        os.unlink(tmp)
        raise
    os.replace(tmp, ziel)
    return ziel, version


def _info(name):
    i = zipfile.ZipInfo(name, date_time=_ZEIT)
    i.external_attr = (stat.S_IFREG | 0o644) << 16
    i.create_system = 3     # Unix: external_attr gilt
    return i


def main(argv=None):
    """python3 -m onehumanity_os.ospaket bauen QUELLE ZIEL  |  kommentar VERSION KANAL  |  schluessel PUB
    (für make release)"""
    a = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(a) == 3 and a[0] == "bauen":
            pfad, version = bauen(a[1], a[2])
            print(pfad)
            return 0
        if len(a) == 3 and a[0] == "kommentar":
            print(kommentar(a[1], a[2]))
            return 0
        if len(a) == 2 and a[0] == "schluessel":
            with open(a[1], "rb") as f:
                text = f.read(MAX_SCHLUESSEL + 1)
            if schluessel_zeile(text) is None:
                print("ospaket: %s ist kein öffentlicher Ed25519-Schlüssel von minisign. Die Geräte prüfen mit "
                      "minisign 0.12 und kennen nur Ed25519. minisign 2.0 erzeugt ihn mit -E: "
                      "minisign -G -E -s <geheim> -p <öffentlich>" % a[1], file=sys.stderr)
                return 1
            return 0
    except (PaketFehler, OSError) as e:
        print("ospaket: %s" % e, file=sys.stderr)
        return 1
    print(main.__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
