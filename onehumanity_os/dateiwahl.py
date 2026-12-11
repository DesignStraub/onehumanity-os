"""Dateiauswahl für Web- und App-Kacheln (PLAN.md 3k, K4).

Klickt man in einer Kachel auf ein Dateifeld (<input type="file">), fragt unser cog den Daemon über einen eigenen Kanal
(Patch 0001, docs/webview.md „Dateiauswahl im eigenen cog“): "choose <kennung> <mehrfach 0/1> <MIME-Typen oder ->". Der
Kern zeigt dann die Dateien-Seite zum Wählen genau auf dem Feld der Kachel (die Kachel ist so lange versteckt; Kern,
Dialog.seite). Wählt man dort, legt der Daemon genau die gewählten Dateien in den Upload-Ordner der Kachel und antwortet
"select <kennung> <pfad>[<TAB><pfad>…]", sonst "cancel <kennung>". Die Seite bekommt nur, was man gewählt hat.

Upload-Ordner: je Prozess einer Kachel einer unter ~/Dateien/.hochladen/<zufall> (Hochladen.neu). cog gibt ihn der
Sandbox des Web-Prozesses nur lesend frei; sonst sieht sie nichts von ~/Dateien. Darin je gewählte Datei ein Ordner mit
zufälligem Namen und darin ein harter Link auf genau die geöffnete und geprüfte Datei (wie der Eingang der Apps,
app_eingang): sofort da, auch bei großen Dateien, ohne Platz und ohne RAM. Geht der Link nicht, eine Kopie bis
MAX_KOPIE. Der Name bleibt (die Seite sieht ihn als File.name); der Ordner darüber trennt gleiche Namen aus
verschiedenen Ordnern. Der Upload-Ordner geht mit dem Prozess der Kachel (die Seite liest gewählte Dateien oft erst
später, z. B. beim Absenden eines Formulars) und beim Start des Daemons; die Originale in Dateien bleiben. Namen mit
Punkt erreicht die Dateien-API nie (wie den Papierkorb).

Abweichung vom Plantext (3k: Kopie auf tmpfs im Profil der Kachel): Eine Kopie kostete RAM (/run) und bei großen
Dateien Zeit; ein harter Link im Mount von ~/Dateien kostet nichts. Dateien ersetzt Dateien nur (neu und rename) und
schreibt nie in eine bestehende: Die Seite sieht den Stand beim Wählen.
"""
from __future__ import annotations

import os
import re
import secrets
import shutil
import stat
import threading

from . import app_eingang

MAX_DATEIEN = 100                 # so viele Dateien höchstens in einer Auswahl
MAX_KOPIE = app_eingang.MAX_KOPIE  # Kopie, wenn kein harter Link geht (Byte)
MAX_TYPEN = 32                    # wie cog: so viele MIME-Typen höchstens
MAX_ZEILE = 64 * 1024 - 1         # längere Zeilen schließen bei cog den Kanal
MAX_KENNUNG = 2 ** 32 - 1         # cog zählt mit guint, ab 1
ORDNER = ".hochladen"             # in ~/Dateien

_TYP_RE = re.compile(r"^[A-Za-z0-9!#$&^_.+\-/*]{1,127}$")       # wie cog: nur Token-Zeichen
_O_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)

# Endungen und ihre MIME-Typen, für den Filter der Auswahl-Seite. Er ist nur ein Hinweis wie in jedem Browser: Mit
# „Alle Dateien“ wählt man jede Datei, und der Daemon prüft es nicht (accept ist keine Sicherheitsgrenze).
MIME_TYPEN = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
    ".bmp": "image/bmp", ".avif": "image/avif", ".svg": "image/svg+xml", ".ico": "image/x-icon",
    ".tif": "image/tiff", ".tiff": "image/tiff", ".heic": "image/heic",
    ".pdf": "application/pdf",
    ".txt": "text/plain", ".log": "text/plain", ".ini": "text/plain", ".conf": "text/plain", ".md": "text/markdown",
    ".csv": "text/csv", ".html": "text/html", ".htm": "text/html", ".css": "text/css", ".js": "text/javascript",
    ".json": "application/json", ".xml": "application/xml",
    ".mp3": "audio/mpeg", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/opus", ".flac": "audio/flac",
    ".wav": "audio/wav", ".m4a": "audio/mp4",
    ".mp4": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska", ".mov": "video/quicktime",
    ".ogv": "video/ogg",
    ".zip": "application/zip", ".tar": "application/x-tar", ".gz": "application/gzip", ".tgz": "application/gzip",
    ".xz": "application/x-xz", ".7z": "application/x-7z-compressed", ".bz2": "application/x-bzip2",
    ".zst": "application/zstd",
    ".odt": "application/vnd.oasis.opendocument.text", ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation", ".rtf": "application/rtf",
    ".doc": "application/msword", ".xls": "application/vnd.ms-excel", ".ppt": "application/vnd.ms-powerpoint",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
# Andere Namen derselben Typen, wie Seiten sie in accept schreiben
ALIASE = {
    "image/jpg": "image/jpeg", "image/pjpeg": "image/jpeg", "image/vnd.microsoft.icon": "image/x-icon",
    "audio/x-wav": "audio/wav", "audio/wave": "audio/wav", "audio/mp3": "audio/mpeg", "audio/x-flac": "audio/flac",
    "audio/x-m4a": "audio/mp4", "text/xml": "application/xml", "text/x-markdown": "text/markdown",
    "application/javascript": "text/javascript", "text/rtf": "application/rtf",
    "application/x-zip-compressed": "application/zip", "application/x-gzip": "application/gzip",
}


def parse_choose(zeile):
    """Eine Zeile von cog (Bytes ohne Zeilenende) -> (kennung, mehrfach, typen) oder None, wenn sie nicht genau so
    aussieht. typen: Tupel der MIME-Typen (leer: alle)."""
    try:
        teile = zeile.decode("ascii").split(" ")
    except (UnicodeDecodeError, AttributeError):
        return None
    if len(teile) != 4 or teile[0] != "choose":
        return None
    nummer, mehrfach, typen = teile[1:]
    if not (0 < len(nummer) <= 10 and nummer.isdigit()) or mehrfach not in ("0", "1"):
        return None
    kennung = int(nummer)
    if not 0 < kennung <= MAX_KENNUNG:
        return None
    if typen == "-":
        return kennung, mehrfach == "1", ()
    liste = typen.split(",")
    if len(liste) > MAX_TYPEN or not all(_TYP_RE.match(t) for t in liste):
        return None
    return kennung, mehrfach == "1", tuple(liste)


def antwort(kennung, pfade=None):
    """Zeile an cog: "select <kennung> <pfad><TAB>…" für pfade, "cancel <kennung>" ohne (None oder leer). Pfade nur
    absolut und ohne Steuerzeichen (TAB trennt sie, das Zeilenende beendet die Zeile); sonst ValueError."""
    if isinstance(kennung, bool) or not isinstance(kennung, int) or not 0 < kennung <= MAX_KENNUNG:
        raise ValueError("ungültige Kennung")
    if not pfade:
        return ("cancel %d\n" % kennung).encode("ascii")
    for p in pfade:
        if not isinstance(p, str) or not p.startswith("/") or any(ord(c) < 0x20 or ord(c) == 0x7F for c in p):
            raise ValueError("ungültiger Pfad")
    zeile = ("select %d %s\n" % (kennung, "\t".join(pfade))).encode("utf-8")      # Surrogate: UnicodeEncodeError
    if len(zeile) > MAX_ZEILE:
        raise ValueError("zu viele oder zu lange Pfade")
    return zeile


def endungen(typen):
    """Endungen, die zu den MIME-Typen aus accept passen (sortiert), für den Filter der Auswahl-Seite. None (kein
    Filter): keine Typen, einer erlaubt alles, oder zu keinem kennen wir eine Endung (dann zeigt die Seite alles statt
    nichts)."""
    gefunden = set()
    for t in typen or ():
        t = t.lower()
        t = ALIASE.get(t, t)
        if t in ("*", "*/*"):
            return None
        if t.endswith("/*"):
            gefunden.update(e for e, m in MIME_TYPEN.items() if m.startswith(t[:-1]))
        else:
            gefunden.update(e for e, m in MIME_TYPEN.items() if m == t)
    return sorted(gefunden) or None


def auswahl_lesen(text):
    """Auswahl der Seite (Befehl dateiwahl.waehlen): je Zeile der Pfad einer Datei relativ zu ~/Dateien
    ("Ordner/Unterordner/Name" oder "Name"). -> [(ordner, name)] in derselben Reihenfolge, ohne doppelte, geprüft wie
    in Dateien (dateien.pruefe_ordner, pruefe_name: kein "..", kein führender Punkt, keine Steuerzeichen)."""
    from . import dateien as D
    from .core import ApiError
    zeilen = text.split("\n") if isinstance(text, str) else []
    if not zeilen or zeilen == [""]:
        raise ApiError(400, "bad_selection", "Keine Datei gewählt")
    if len(zeilen) > MAX_DATEIEN:
        raise ApiError(400, "bad_selection", "Höchstens %d Dateien auf einmal" % MAX_DATEIEN)
    liste = []
    for z in zeilen:
        ordner, _, name = z.rpartition("/")
        eintrag = (D.pruefe_ordner(ordner), D.pruefe_name(name))
        if eintrag not in liste:
            liste.append(eintrag)
    return liste


def _weg(pfad):
    """Löscht einen Eintrag samt Inhalt, ohne einem Symlink zu folgen (ein Symlink wird selbst gelöscht)."""
    try:
        st = os.lstat(pfad)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(st.st_mode):
        shutil.rmtree(pfad, ignore_errors=True)
    else:
        os.unlink(pfad)


class Hochladen:
    """Die Upload-Ordner der Kacheln unter wurzel (~/Dateien/.hochladen), je Prozess einer."""

    def __init__(self, wurzel, max_kopie=MAX_KOPIE):
        self.wurzel = wurzel
        self.max_kopie = max_kopie
        self.lock = threading.Lock()

    def aufraeumen(self):
        """Beim Start des Daemons: Upload-Ordner früherer Läufe löschen (ihre Kacheln gibt es nicht mehr)."""
        with self.lock:
            _weg(self.wurzel)

    def _wurzel(self):
        os.makedirs(os.path.dirname(self.wurzel), mode=0o700, exist_ok=True)
        try:
            st = os.lstat(self.wurzel)
        except FileNotFoundError:
            st = None
        if st is not None and not stat.S_ISDIR(st.st_mode):
            os.unlink(self.wurzel)               # kein Ordner (oder ein Symlink): weg damit
            st = None
        if st is None:
            os.mkdir(self.wurzel, 0o700)

    def neu(self):
        """Legt einen Upload-Ordner an (für einen Prozess einer Kachel) und gibt seinen kanonischen Pfad zurück: cog
        nimmt nur kanonische Pfade darunter an (realpath gleich dem Pfad)."""
        with self.lock:
            self._wurzel()
            pfad = os.path.join(os.path.realpath(self.wurzel), secrets.token_hex(16))
            os.mkdir(pfad, 0o700)
            return pfad

    def gehoert(self, ordner):
        """Ist ordner ein Upload-Ordner von neu() (direkt unter der Wurzel)?"""
        return isinstance(ordner, str) and os.path.dirname(ordner) == os.path.realpath(self.wurzel) and \
            os.path.basename(ordner) not in ("", ".", "..")

    def ablegen(self, ordner, quellen):
        """Legt die gewählten Dateien in den Upload-Ordner ordner (von neu()). quellen: [(Dateiobjekt, Name)], zum
        Lesen geöffnet und geprüft (dateien.Dateien.lesen), Namen geprüft (dateien.pruefe_name). -> absolute Pfade in
        derselben Reihenfolge. Geht eine nicht, bleibt von dieser Auswahl nichts liegen (Fehler wie app_eingang: 413
        für eine zu große Kopie)."""
        if not self.gehoert(ordner):
            raise ValueError("kein Upload-Ordner")
        pfade, angelegt = [], []
        ofd = os.open(ordner, _O_DIR)
        try:
            for quelle, name in quellen:
                unter = secrets.token_hex(8)
                os.mkdir(unter, 0o700, dir_fd=ofd)
                angelegt.append(unter)
                ufd = os.open(unter, _O_DIR, dir_fd=ofd)
                try:
                    app_eingang.ablegen(quelle, ufd, name, self.max_kopie)
                finally:
                    os.close(ufd)
                pfade.append(os.path.join(ordner, unter, name))
        except BaseException:
            for unter in angelegt:
                _weg(os.path.join(ordner, unter))
            raise
        finally:
            os.close(ofd)
        return pfade

    def entfernen(self, ordner):
        """Der Prozess der Kachel ist beendet: Sein Upload-Ordner geht (die Originale in Dateien bleiben)."""
        if self.gehoert(ordner):
            _weg(ordner)
