"""Dateien (F6): ~/Dateien mit einer Ebene Ordner (Projekte) und dem festen Ordner "Eingang".

Sicherheit (Tests: tests/unit/test_dateien.py):
- Jeder Name wird geprüft: kein "/", kein "\\", nicht "." oder "..", kein führender Punkt (keine versteckten
  Dateien), keine Steuer- oder Richtungszeichen (Cc, Cf – z. B. U+202E gegen "rechnung‮fdp.exe"), höchstens
  255 Byte UTF-8.
- Pfade werden nie als Text zusammengesetzt und aufgelöst. Jeder Zugriff geht relativ zu einem geöffneten
  Verzeichnis (dir_fd) mit O_NOFOLLOW: Ein Symlink (auch ein später untergeschobener) wird nie verfolgt,
  also kann nichts außerhalb von ~/Dateien gelesen, umbenannt oder gelöscht werden.
- Angezeigt werden nur echte Ordner in der Wurzel und echte Dateien in diesen Ordnern. Symlinks, Geräte,
  Sockets, versteckte Einträge und tiefere Ebenen erscheinen nicht.
- Löschen verschiebt in den Papierkorb ~/Dateien/.papierkorb (gleicher Mount, sonst ginge rename nicht).
  Er ist versteckt und über die API nie als Ordner erreichbar (Namen mit führendem Punkt sind ungültig).
  Nach 30 Tagen wird endgültig gelöscht.
Grenze: Zwischen "Ziel existiert nicht" und dem Umbenennen liegt ein kurzes Zeitfenster (die Standardbibliothek
kennt kein RENAME_NOREPLACE). Schlimmstenfalls ersetzt ein gleichzeitig angelegter Eintrag desselben Namens;
nur der Benutzer selbst schreibt in ~/Dateien.
"""
from __future__ import annotations

import json
import os
import secrets
import stat
import threading
import time
import unicodedata

from .core import ApiError, not_found

EINGANG = "Eingang"
PAPIERKORB_TAGE = 30
MAX_EINTRAEGE = 5000
MAX_VORSCHAU = 256 * 1024        # Text
MAX_BILD = 16 * 1024 * 1024      # Bildvorschau (wird ganz in den Speicher gelesen)

TYPEN = {
    "bild": (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".avif"),
    "pdf": (".pdf",),
    "text": (".txt", ".md", ".csv", ".log", ".json", ".xml", ".ini", ".conf"),
    "audio": (".mp3", ".ogg", ".oga", ".opus", ".flac", ".wav", ".m4a"),
    "video": (".mp4", ".webm", ".mkv", ".mov", ".ogv"),
    "archiv": (".zip", ".tar", ".gz", ".tgz", ".xz", ".7z", ".bz2", ".zst"),
    "dokument": (".odt", ".ods", ".odp", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".rtf"),
}
# Vorschau nur für diese Typen; SVG absichtlich nicht (kann Skripte enthalten).
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
        ".webp": "image/webp", ".bmp": "image/bmp", ".avif": "image/avif"}

_O_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
_O_DATEI = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)


def bad_name(msg):
    return ApiError(400, "bad_name", msg)


def pruefe_name(name, was="Name"):
    """Gültiger Datei- oder Ordnername (eine Ebene). Gibt den NFC-normalisierten Namen zurück."""
    if not isinstance(name, str):
        raise bad_name("%s: Text erwartet" % was)
    name = unicodedata.normalize("NFC", name)
    if not name or not name.strip():
        raise bad_name("%s darf nicht leer sein" % was)
    if name in (".", "..") or name.startswith("."):
        raise bad_name("%s darf nicht mit einem Punkt beginnen" % was)
    if "/" in name or "\\" in name:
        raise bad_name("%s darf kein / oder \\ enthalten" % was)
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") for c in name):
        raise bad_name("%s enthält Steuerzeichen" % was)
    if name != name.strip():
        raise bad_name("%s darf nicht mit Leerzeichen beginnen oder enden" % was)
    if len(name.encode("utf-8")) > 255:
        raise bad_name("%s zu lang (höchstens 255 Byte)" % was)
    return name


def endung(name):
    i = name.rfind(".")
    return name[i:].lower() if i > 0 else ""


def anzeige(name):
    """Name ohne Endung (die Endung zeigt das Symbol)."""
    i = name.rfind(".")
    return name[:i] if i > 0 else name


def typ(name):
    e = endung(name)
    for t, endungen in TYPEN.items():
        if e in endungen:
            return t
    return "datei"


class Dateien:
    def __init__(self, wurzel, papierkorb, uhr=time.time):
        self.wurzel = wurzel
        self.papierkorb = papierkorb
        self.uhr = uhr
        self._lock = threading.Condition()
        self.version = 0          # steigt bei jeder Änderung (Kachel und Suche laden dann neu)
        self.auswahl = None       # {"ordner", "name"}: von der Suche gewählte Datei (die Kachel zeigt sie)

    # --- geöffnete Verzeichnisse ---------------------------------------------
    def _oeffne_wurzel(self):
        for pfad in (self.wurzel, self.papierkorb):
            if not os.path.isdir(pfad):
                os.makedirs(pfad, mode=0o700, exist_ok=True)
        fd = os.open(self.wurzel, _O_DIR)
        try:
            os.mkdir(EINGANG, 0o700, dir_fd=fd)
        except FileExistsError:
            pass
        return fd

    def _ordner(self, wfd, ordner):
        ordner = pruefe_name(ordner, "Ordner")
        try:
            return os.open(ordner, _O_DIR, dir_fd=wfd)
        except FileNotFoundError:
            raise not_found("Ordner %r gibt es nicht" % ordner)
        except (NotADirectoryError, OSError) as e:
            raise ApiError(400, "bad_folder", "%r ist kein Ordner (%s)" % (ordner, e.strerror))

    def _datei_stat(self, ofd, name):
        """lstat einer Datei im Ordner; nur reguläre Dateien."""
        try:
            st = os.stat(name, dir_fd=ofd, follow_symlinks=False)
        except FileNotFoundError:
            raise not_found("Datei %r gibt es nicht" % name)
        if not stat.S_ISREG(st.st_mode):
            raise ApiError(400, "not_a_file", "%r ist keine Datei" % name)
        return st

    @staticmethod
    def _existiert(dfd, name):
        try:
            os.stat(name, dir_fd=dfd, follow_symlinks=False)
            return True
        except FileNotFoundError:
            return False

    def _geaendert(self):
        """Nur mit gehaltenem Lock aufrufen."""
        self.version += 1
        self._lock.notify_all()

    def waehlen(self, ordner, name):
        """Die Suche wählt eine Datei; die Dateien-Kachel zeigt sie (Vorschau)."""
        ordner, name = pruefe_name(ordner, "Ordner"), pruefe_name(name)
        with self._lock:
            self.auswahl = {"ordner": ordner, "name": name}
            self._geaendert()
        return dict(self.auswahl)

    def warte_bis(self, bedingung, timeout=25.0):
        """Wartet, bis bedingung() wahr ist (geprüft unter dem Lock), höchstens timeout. Für Long-Polls, die außer der
        Version noch etwas anderes beobachten (Notizen: Text zum Einfügen, Vorschlag 5). Gibt die Version zurück."""
        with self._lock:
            self._lock.wait_for(bedingung, timeout)
            return self.version

    def wecken(self, aenderung):
        """Führt aenderung() unter dem Lock aus und weckt alle Long-Polls, ohne neue Version (warte_bis)."""
        with self._lock:
            aenderung()
            self._lock.notify_all()

    def warte_nur(self, seit, timeout=25.0):
        """Wartet nur, bis version != seit (oder timeout); ohne Liste (Notizen holen ihre selbst)."""
        with self._lock:
            if seit == self.version:
                self._lock.wait_for(lambda: self.version != seit, timeout)
            return self.version

    def warte(self, seit, timeout=25.0):
        """Long-Poll für die Kachel: kehrt zurück, sobald version != seit (oder nach timeout)."""
        with self._lock:
            if seit == self.version:
                self._lock.wait_for(lambda: self.version != seit, timeout)
            auswahl = dict(self.auswahl) if self.auswahl else None
        out = self.liste()
        out["auswahl"] = auswahl
        out["papierkorb"] = self.papierkorb_liste()
        return out

    # --- Lesen ----------------------------------------------------------------
    def liste(self):
        """{"ordner": [...], "dateien": [{ordner, name, anzeige, typ, groesse, geaendert}]} (neueste zuerst)."""
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ordner, dateien = [], []
                with os.scandir(wfd) as it:
                    for e in it:
                        if e.name.startswith(".") or not e.is_dir(follow_symlinks=False):
                            continue
                        try:
                            pruefe_name(e.name)
                        except ApiError:
                            continue
                        ordner.append(e.name)
                for o in ordner:
                    ofd = os.open(o, _O_DIR, dir_fd=wfd)
                    try:
                        with os.scandir(ofd) as it:
                            for e in it:
                                if len(dateien) >= MAX_EINTRAEGE:
                                    break
                                if e.name.startswith(".") or not e.is_file(follow_symlinks=False):
                                    continue
                                try:
                                    pruefe_name(e.name)
                                except ApiError:
                                    continue
                                st = e.stat(follow_symlinks=False)
                                dateien.append({"ordner": o, "name": e.name, "anzeige": anzeige(e.name),
                                                "typ": typ(e.name), "groesse": st.st_size,
                                                "geaendert": int(st.st_mtime)})
                    finally:
                        os.close(ofd)
            finally:
                os.close(wfd)
        ordner.sort(key=lambda n: (n != EINGANG, n.lower()))
        dateien.sort(key=lambda d: (-d["geaendert"], d["name"].lower()))
        return {"ordner": ordner, "dateien": dateien, "eingang": EINGANG, "version": self.version}

    def lesen(self, ordner, name):
        """Öffnet eine reguläre Datei zum Lesen (ohne Symlinks, Pfad geprüft) und gibt das Dateiobjekt zurück;
        der Aufrufer schließt es. Gelesen wird ohne Sperre: Das Objekt bleibt bei dieser Datei, auch wenn sie
        inzwischen umbenannt oder in den Papierkorb gelegt wird (Kopie für eine App, app_eingang)."""
        name = pruefe_name(name)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner(wfd, ordner)
                try:
                    try:
                        fd = os.open(name, _O_DATEI, dir_fd=ofd)
                    except FileNotFoundError:
                        raise not_found("Datei %r gibt es nicht" % name)
                    except OSError as e:
                        raise ApiError(400, "not_a_file", "%r ist keine Datei (%s)" % (name, e.strerror))
                    try:
                        if not stat.S_ISREG(os.fstat(fd).st_mode):      # Ordner, Pipe, Gerät: nie
                            raise ApiError(400, "not_a_file", "%r ist keine Datei" % name)
                        return os.fdopen(fd, "rb")
                    except BaseException:
                        os.close(fd)
                        raise
                finally:
                    os.close(ofd)
            finally:
                os.close(wfd)

    def inhalt(self, ordner, name, limit=MAX_VORSCHAU):
        """(Bytes, Typ, Mime oder None, abgeschnitten) – nur reguläre Dateien, ohne Symlinks."""
        name = pruefe_name(name)
        with self.lesen(ordner, name) as f:
            data = f.read(limit + 1)
        return data[:limit], typ(name), MIME.get(endung(name)), len(data) > limit

    def groesse(self, ordner, name):
        """Größe einer regulären Datei in Byte, ohne sie zu lesen (Pfad geprüft wie bei inhalt, keine Symlinks)."""
        name = pruefe_name(name)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner(wfd, ordner)
                try:
                    return self._datei_stat(ofd, name).st_size
                finally:
                    os.close(ofd)
            finally:
                os.close(wfd)

    # --- Ändern ---------------------------------------------------------------
    def text_schreiben(self, ordner, name, data, neu=False):
        """Schreibt eine Datei atomar (versteckte Zwischendatei im selben Ordner, dann rename).
        Legt den Ordner an, falls er fehlt. neu=True: Fehler, wenn es den Namen schon gibt.
        Ein vorhandener Symlink unter dem Namen wird ersetzt, nie verfolgt (rename arbeitet am Eintrag)."""
        ordner, name = pruefe_name(ordner, "Ordner"), pruefe_name(name)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                try:
                    os.mkdir(ordner, 0o700, dir_fd=wfd)
                except FileExistsError:
                    pass
                ofd = self._ordner(wfd, ordner)
                try:
                    if self._existiert(ofd, name):
                        if neu:
                            raise ApiError(409, "exists", "%r gibt es schon" % name)
                        st = os.stat(name, dir_fd=ofd, follow_symlinks=False)
                        if not (stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                            raise ApiError(400, "not_a_file", "%r ist keine Datei" % name)
                    tmp = ".~%s.tmp" % secrets.token_hex(6)
                    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=ofd)
                    try:
                        with os.fdopen(fd, "wb") as f:
                            f.write(data)
                            f.flush()
                            os.fsync(f.fileno())
                        os.rename(tmp, name, src_dir_fd=ofd, dst_dir_fd=ofd)
                    except BaseException:
                        try:
                            os.unlink(tmp, dir_fd=ofd)
                        except OSError:
                            pass
                        raise
                    self._geaendert()
                finally:
                    os.close(ofd)
            finally:
                os.close(wfd)
        return {"ordner": ordner, "name": name}

    def ordner_anlegen(self, ordner):
        ordner = pruefe_name(ordner, "Ordner")
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                if self._existiert(wfd, ordner):
                    raise ApiError(409, "exists", "%r gibt es schon" % ordner)
                os.mkdir(ordner, 0o700, dir_fd=wfd)
                self._geaendert()
            finally:
                os.close(wfd)
        return {"ordner": ordner}

    def umbenennen(self, ordner, name, neu):
        """Neuer Name ohne Endung: die Endung bleibt (sie wird nicht angezeigt)."""
        name = pruefe_name(name)
        ziel = pruefe_name(pruefe_name(neu, "Neuer Name") + (name[name.rfind("."):] if name.rfind(".") > 0 else ""),
                           "Neuer Name")
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner(wfd, ordner)
                try:
                    self._datei_stat(ofd, name)
                    if ziel != name and self._existiert(ofd, ziel):
                        raise ApiError(409, "exists", "%r gibt es in %s schon" % (ziel, ordner))
                    os.rename(name, ziel, src_dir_fd=ofd, dst_dir_fd=ofd)
                    self._geaendert()
                finally:
                    os.close(ofd)
            finally:
                os.close(wfd)
        return {"ordner": ordner, "name": ziel}

    def verschieben(self, ordner, name, ziel_ordner):
        name = pruefe_name(name)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner(wfd, ordner)
                try:
                    zfd = self._ordner(wfd, ziel_ordner)
                    try:
                        self._datei_stat(ofd, name)
                        if self._existiert(zfd, name):
                            raise ApiError(409, "exists", "%r gibt es in %s schon" % (name, ziel_ordner))
                        os.rename(name, name, src_dir_fd=ofd, dst_dir_fd=zfd)
                        self._geaendert()
                    finally:
                        os.close(zfd)
                finally:
                    os.close(ofd)
            finally:
                os.close(wfd)
        return {"ordner": pruefe_name(ziel_ordner), "name": name}

    def loeschen(self, ordner, name):
        """In den Papierkorb (gleiches Dateisystem, nur umbenennen). Rückgabe: Kennung im Papierkorb."""
        name = pruefe_name(name)
        kennung = secrets.token_hex(8)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner(wfd, ordner)
                pfd = os.open(self.papierkorb, _O_DIR)
                try:
                    self._datei_stat(ofd, name)
                    meta = json.dumps({"ordner": pruefe_name(ordner), "name": name, "zeit": int(self.uhr())},
                                      ensure_ascii=False).encode("utf-8")
                    mfd = os.open(kennung + ".json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
                                  dir_fd=pfd)
                    with os.fdopen(mfd, "wb") as f:
                        f.write(meta)
                    os.rename(name, kennung, src_dir_fd=ofd, dst_dir_fd=pfd)
                    self._geaendert()
                finally:
                    os.close(pfd)
                    os.close(ofd)
            finally:
                os.close(wfd)
        return {"papierkorb": kennung}

    def _papierkorb_eintraege(self, pfd):
        out = []
        with os.scandir(pfd) as it:
            for e in it:
                if not e.name.endswith(".json") or not e.is_file(follow_symlinks=False):
                    continue
                kennung = e.name[:-5]
                if len(kennung) != 16 or any(c not in "0123456789abcdef" for c in kennung):
                    continue
                try:
                    fd = os.open(e.name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=pfd)
                    with os.fdopen(fd, "rb") as f:
                        meta = json.loads(f.read(4096).decode("utf-8"))
                    out.append({"kennung": kennung, "ordner": str(meta["ordner"]), "name": str(meta["name"]),
                                "zeit": int(meta["zeit"])})
                except (OSError, ValueError, KeyError, TypeError):
                    continue
        return out

    def papierkorb_liste(self):
        with self._lock:
            self._oeffne_wurzel_schliessen()
            pfd = os.open(self.papierkorb, _O_DIR)
            try:
                eintraege = self._papierkorb_eintraege(pfd)
            finally:
                os.close(pfd)
        for e in eintraege:
            e["anzeige"], e["typ"] = anzeige(e["name"]), typ(e["name"])
            e["endgueltig_am"] = e["zeit"] + PAPIERKORB_TAGE * 86400
        return sorted(eintraege, key=lambda e: -e["zeit"])

    def _oeffne_wurzel_schliessen(self):
        os.close(self._oeffne_wurzel())

    def wiederherstellen(self, kennung):
        with self._lock:
            wfd = self._oeffne_wurzel()
            pfd = os.open(self.papierkorb, _O_DIR)
            try:
                e = [x for x in self._papierkorb_eintraege(pfd) if x["kennung"] == kennung]
                if not e:
                    raise not_found("nicht im Papierkorb")
                e = e[0]
                ordner = e["ordner"]
                try:
                    ofd = self._ordner(wfd, ordner)
                except ApiError:
                    ordner = EINGANG      # Ordner gibt es nicht mehr: zurück in den Eingang
                    ofd = self._ordner(wfd, ordner)
                try:
                    name = pruefe_name(e["name"])
                    if self._existiert(ofd, name):
                        raise ApiError(409, "exists", "%r gibt es in %s schon" % (name, ordner))
                    os.rename(kennung, name, src_dir_fd=pfd, dst_dir_fd=ofd)
                    os.unlink(kennung + ".json", dir_fd=pfd)
                    self._geaendert()
                finally:
                    os.close(ofd)
            finally:
                os.close(pfd)
                os.close(wfd)
        return {"ordner": ordner, "name": name}

    def aufraeumen(self):
        """Endgültig löschen, was länger als 30 Tage im Papierkorb liegt. Rückgabe: Anzahl."""
        grenze = self.uhr() - PAPIERKORB_TAGE * 86400
        n = 0
        with self._lock:
            self._oeffne_wurzel_schliessen()
            pfd = os.open(self.papierkorb, _O_DIR)
            try:
                for e in self._papierkorb_eintraege(pfd):
                    if e["zeit"] < grenze:
                        for teil in (e["kennung"], e["kennung"] + ".json"):
                            try:
                                os.unlink(teil, dir_fd=pfd)
                            except FileNotFoundError:
                                pass
                        n += 1
            finally:
                os.close(pfd)
        return n
