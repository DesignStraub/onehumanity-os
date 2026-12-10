"""Dateien (F6): ~/Dateien mit dem festen Ordner "Eingang". Seit 8.12. mit Ordnern in Ordnern (höchstens MAX_TIEFE
Ebenen) und Dateien auf jeder Ebene, auch direkt in ~/Dateien.

Ein Ordner wird als Pfad relativ zu ~/Dateien angegeben: Namen mit "/" getrennt ("Projekte/Sonne"); "" ist ~/Dateien
selbst.

Sicherheit (Tests: tests/unit/test_dateien.py):
- Jeder Name wird geprüft: kein "/", kein "\\", nicht "." oder "..", kein führender Punkt (keine versteckten
  Dateien), keine Steuer- oder Richtungszeichen (Cc, Cf – z. B. U+202E gegen "rechnung‮fdp.exe"), höchstens
  255 Byte UTF-8. Ein Ordnerpfad besteht nur aus solchen Namen (kein leerer Teil), höchstens MAX_TIEFE Teile.
- Pfade werden nie als Text zusammengesetzt und aufgelöst. Jeder Zugriff geht Teil für Teil relativ zu einem geöffneten
  Verzeichnis (dir_fd) mit O_NOFOLLOW: Ein Symlink (auch ein später untergeschobener) wird nie verfolgt, also kann
  nichts außerhalb von ~/Dateien gelesen, umbenannt, kopiert oder gelöscht werden.
- Angezeigt werden nur echte Ordner und echte Dateien. Symlinks, Geräte, Sockets, versteckte Einträge und Ordner
  unter MAX_TIEFE Ebenen erscheinen nicht. Ein Ordner wandert nie in sich selbst, und nie so, dass etwas darin tiefer
  als MAX_TIEFE läge. Den Ordner "Eingang" gibt es immer: Er lässt sich nicht umbenennen, verschieben oder löschen.
- Löschen verschiebt in den Papierkorb ~/Dateien/.papierkorb (gleicher Mount, sonst ginge rename nicht), Ordner mit
  ihrem Inhalt. Er ist versteckt und über die API nie als Ordner erreichbar (Namen mit führendem Punkt sind ungültig).
  Nach 30 Tagen wird endgültig gelöscht, vorher nur auf Wunsch (entfernen, leeren). Endgültig gelöscht wird nur im
  Papierkorb, Eintrag für Eintrag über Verzeichnis-Deskriptoren (_weg), ohne je einem Symlink zu folgen.
- Kopieren liest über Deskriptoren (O_NOFOLLOW, nur reguläre Dateien und echte Ordner) und schreibt in eine versteckte
  Zwischendatei bzw. einen versteckten Zwischenordner im Ziel, der erst am Ende seinen Namen bekommt. Vorher prüft es
  den freien Platz (RESERVE bleibt frei) und bei Ordnern die Zahl der Einträge (MAX_KOPIE).
Grenze: Zwischen "Ziel existiert nicht" und dem Umbenennen liegt ein kurzes Zeitfenster (die Standardbibliothek
kennt kein RENAME_NOREPLACE). Schlimmstenfalls ersetzt ein gleichzeitig angelegter Eintrag desselben Namens;
nur der Benutzer selbst schreibt in ~/Dateien.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import stat
import threading
import time
import unicodedata

from .core import ApiError, not_found

EINGANG = "Eingang"
PAPIERKORB_TAGE = 30
MAX_EINTRAEGE = 5000
MAX_TIEFE = 8                    # Ordner in Ordnern: höchstens so viele Ebenen unter ~/Dateien
MAX_PFAD = MAX_TIEFE * 256 - 1   # Byte eines Ordnerpfads (8 Namen zu 255 Byte und die Trenner)
MAX_KOPIE = 2000                 # Einträge beim Kopieren eines Ordners
RESERVE = 64 * 1024 * 1024       # so viel bleibt beim Kopieren mindestens frei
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
_O_NEU = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
_MAX_WEG_TIEFE = 64              # endgültig löschen: so tief steigt _weg höchstens ab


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


def pruefe_ordner(pfad, was="Ordner"):
    """Gültiger Ordnerpfad relativ zu ~/Dateien: "" (die Wurzel) oder Namen mit "/" getrennt, jeder wie pruefe_name,
    höchstens MAX_TIEFE. Gibt den normalisierten Pfad zurück."""
    if not isinstance(pfad, str):
        raise bad_name("%s: Text erwartet" % was)
    if pfad == "":
        return ""
    teile = pfad.split("/")
    if len(teile) > MAX_TIEFE:
        raise bad_name("%s: höchstens %d Ebenen" % (was, MAX_TIEFE))
    pfad = "/".join(pruefe_name(t, was) for t in teile)
    if len(pfad.encode("utf-8")) > MAX_PFAD:
        raise bad_name("%s: Pfad zu lang" % was)
    return pfad


def eltern(pfad):
    """Ordner, in dem pfad liegt ("" für die oberste Ebene)."""
    return pfad.rsplit("/", 1)[0] if "/" in pfad else ""


def letzter(pfad):
    return pfad.rsplit("/", 1)[-1]


def verbinden(ordner, name):
    return ordner + "/" + name if ordner else name


def tiefe(pfad):
    return len(pfad.split("/")) if pfad else 0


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


def kopie_name(name, frei, ordner=False):
    """Freier Name für eine Kopie: "Brief (Kopie).txt", dann "Brief (Kopie 2).txt" …; frei(n): gibt es n noch nicht.
    Ordner behalten einen Punkt im Namen ("Version 1.2 (Kopie)")."""
    i = -1 if ordner else name.rfind(".")
    stamm, end = (name[:i], name[i:]) if i > 0 else (name, "")
    for n in range(1, 1000):
        kandidat = "%s (Kopie%s)%s" % (stamm, "" if n == 1 else " %d" % n, end)
        if len(kandidat.encode("utf-8")) > 255:
            raise bad_name("Name zu lang für eine Kopie")
        if frei(kandidat):
            return kandidat
    raise ApiError(409, "exists", "zu viele Kopien von %r" % name)


def _sortierung(pfad):
    """Ordner: Eingang zuerst, sonst nach Namen; jeder Ordner direkt vor seinen Unterordnern."""
    teile = pfad.split("/")
    return [(teile[0] != EINGANG, teile[0].lower(), teile[0])] + [(False, t.lower(), t) for t in teile[1:]]


def _weg(dfd, name, stufe=0):
    """Löscht name in dfd endgültig, einen Ordner mit Inhalt. Folgt nie einem Symlink (Einträge werden mit lstat
    angesehen, Ordner mit O_NOFOLLOW geöffnet); bricht unter _MAX_WEG_TIEFE Ebenen ab."""
    if stufe > _MAX_WEG_TIEFE:
        raise ApiError(400, "too_deep", "zu tief verschachtelt")
    try:
        st = os.stat(name, dir_fd=dfd, follow_symlinks=False)
    except FileNotFoundError:
        return
    if not stat.S_ISDIR(st.st_mode):
        os.unlink(name, dir_fd=dfd)
        return
    fd = os.open(name, _O_DIR, dir_fd=dfd)
    try:
        with os.scandir(fd) as it:
            namen = [e.name for e in it]
        for n in namen:
            _weg(fd, n, stufe + 1)
    finally:
        os.close(fd)
    os.rmdir(name, dir_fd=dfd)


def _frei(fd):
    st = os.fstatvfs(fd)
    return st.f_bavail * st.f_frsize


def _datei_kopieren(sfd, name, dfd, ziel):
    """Kopiert die reguläre Datei name aus sfd nach ziel in dfd (neu angelegt, 0600, mit der Zeit des Originals)."""
    try:
        fd = os.open(name, _O_DATEI, dir_fd=sfd)
    except FileNotFoundError:
        raise not_found("Datei %r gibt es nicht" % name)
    except OSError as e:
        raise ApiError(400, "not_a_file", "%r ist keine Datei (%s)" % (name, e.strerror))
    with os.fdopen(fd, "rb") as q:
        st = os.fstat(q.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise ApiError(400, "not_a_file", "%r ist keine Datei" % name)
        with os.fdopen(os.open(ziel, _O_NEU, 0o600, dir_fd=dfd), "wb") as z:
            shutil.copyfileobj(q, z, 1024 * 1024)
            z.flush()
            os.utime(z.fileno(), ns=(st.st_atime_ns, st.st_mtime_ns))
            os.fsync(z.fileno())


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
        """Öffnet den Ordner (Pfad) Teil für Teil, jeden Teil ohne Symlinks. Der Aufrufer schließt den Deskriptor."""
        ordner = pruefe_ordner(ordner)
        fd = os.open(".", _O_DIR, dir_fd=wfd)
        try:
            for teil in ordner.split("/") if ordner else ():
                try:
                    neu = os.open(teil, _O_DIR, dir_fd=fd)
                except FileNotFoundError:
                    raise not_found("Ordner %r gibt es nicht" % ordner)
                except OSError as e:        # kein Ordner, Symlink (ELOOP)
                    raise ApiError(400, "bad_folder", "%r ist kein Ordner (%s)" % (ordner, e.strerror))
                os.close(fd)
                fd = neu
            return fd
        except BaseException:
            os.close(fd)
            raise

    def _ordner_anlegen_bis(self, wfd, ordner):
        """Wie _ordner, legt aber fehlende Teile an (wie mkdir -p, ohne Symlinks)."""
        ordner = pruefe_ordner(ordner)
        fd = os.open(".", _O_DIR, dir_fd=wfd)
        try:
            for teil in ordner.split("/") if ordner else ():
                try:
                    os.mkdir(teil, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                try:
                    neu = os.open(teil, _O_DIR, dir_fd=fd)
                except OSError as e:
                    raise ApiError(400, "bad_folder", "%r ist kein Ordner (%s)" % (ordner, e.strerror))
                os.close(fd)
                fd = neu
            return fd
        except BaseException:
            os.close(fd)
            raise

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
    def _unterordner_stat(pfd, name):
        """lstat eines Ordners in pfd; nur echte Ordner."""
        try:
            st = os.stat(name, dir_fd=pfd, follow_symlinks=False)
        except FileNotFoundError:
            raise not_found("Ordner %r gibt es nicht" % name)
        if not stat.S_ISDIR(st.st_mode):
            raise ApiError(400, "bad_folder", "%r ist kein Ordner" % name)
        return st

    @staticmethod
    def _existiert(dfd, name):
        try:
            os.stat(name, dir_fd=dfd, follow_symlinks=False)
            return True
        except FileNotFoundError:
            return False

    @staticmethod
    def _aenderbar(ordner):
        """Ein Ordner, den man umbenennen, verschieben oder löschen darf: nicht die Wurzel, nicht der Eingang."""
        ordner = pruefe_ordner(ordner)
        if not ordner:
            raise bad_name("Ordner darf nicht leer sein")
        if ordner == EINGANG:
            raise ApiError(400, "fixed_folder", "Den Eingang gibt es immer: umbenennen, verschieben oder löschen "
                                                "geht nicht")
        return ordner

    def _messen(self, fd, stufe=0):
        """(Einträge, Byte, Tiefe der Unterordner) unter fd: echte Ordner und reguläre Dateien, ohne versteckte.
        Bricht ab, sobald es mehr als MAX_KOPIE Einträge oder mehr als MAX_TIEFE Ebenen sind (dann wird nicht
        weiter gezählt; die Aufrufer lehnen ab)."""
        if stufe > MAX_TIEFE:
            return 0, 0, MAX_TIEFE + 1             # zu tief: nicht weiter absteigen
        n = groesse = t = 0
        unter = []
        with os.scandir(fd) as it:
            for e in it:
                if e.name.startswith("."):
                    continue
                if e.is_dir(follow_symlinks=False):
                    unter.append(e.name)
                    n += 1
                elif e.is_file(follow_symlinks=False):
                    groesse += e.stat(follow_symlinks=False).st_size
                    n += 1
        for name in unter:
            if n > MAX_KOPIE or t > MAX_TIEFE:
                break
            try:
                kfd = os.open(name, _O_DIR, dir_fd=fd)
            except OSError:
                continue
            try:
                kn, kg, kt = self._messen(kfd, stufe + 1)
            finally:
                os.close(kfd)
            n, groesse, t = n + kn, groesse + kg, max(t, kt + 1)
        return n, groesse, t

    def _geaendert(self):
        """Nur mit gehaltenem Lock aufrufen."""
        self.version += 1
        self._lock.notify_all()

    def eingang_pfad(self):
        """Absoluter Pfad des Eingangs (legt ihn an, wenn nötig): Dorthin laden Web-Kacheln (PLAN.md 3t, Patch 0017).
        None, wenn er kein echter Ordner ist (etwa ein Symlink); dann gibt es keine Downloads."""
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                st = os.stat(EINGANG, dir_fd=wfd, follow_symlinks=False)
            finally:
                os.close(wfd)
        if not stat.S_ISDIR(st.st_mode):
            return None
        return os.path.join(os.path.abspath(self.wurzel), EINGANG)

    def extern_geaendert(self):
        """Etwas außerhalb der API hat in ~/Dateien geschrieben (ein Download einer Web-Kachel in den Eingang): neue
        Version, die Kachel und die Suche laden neu."""
        with self._lock:
            self._geaendert()

    def waehlen(self, ordner, name):
        """Die Suche wählt eine Datei; die Dateien-Kachel zeigt sie (Vorschau)."""
        ordner, name = pruefe_ordner(ordner), pruefe_name(name)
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
        """{"ordner": [Pfade], "ordner_geaendert": {Pfad: Zeit}, "dateien": [{ordner, name, anzeige, typ, groesse,
        geaendert}]} – alle Ebenen bis MAX_TIEFE, höchstens MAX_EINTRAEGE Einträge, Dateien neueste zuerst."""
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ordner, dateien = [], []
                self._sammeln(wfd, "", ordner, dateien)
            finally:
                os.close(wfd)
        ordner.sort(key=lambda o: _sortierung(o[0]))
        dateien.sort(key=lambda d: (-d["geaendert"], d["name"].lower()))
        return {"ordner": [o[0] for o in ordner], "ordner_geaendert": {p: z for p, z in ordner},
                "dateien": dateien, "eingang": EINGANG, "max_tiefe": MAX_TIEFE, "version": self.version}

    def _sammeln(self, dfd, pfad, ordner, dateien):
        unter = []
        with os.scandir(dfd) as it:
            for e in it:
                if len(dateien) + len(ordner) + len(unter) >= MAX_EINTRAEGE:
                    break
                if e.name.startswith("."):
                    continue
                try:
                    pruefe_name(e.name)
                    if e.is_dir(follow_symlinks=False):
                        unter.append(e.name)
                    elif e.is_file(follow_symlinks=False):
                        st = e.stat(follow_symlinks=False)
                        dateien.append({"ordner": pfad, "name": e.name, "anzeige": anzeige(e.name),
                                        "typ": typ(e.name), "groesse": st.st_size, "geaendert": int(st.st_mtime)})
                except (ApiError, OSError):
                    continue
        if tiefe(pfad) >= MAX_TIEFE:
            return
        for name in sorted(unter):
            if len(dateien) + len(ordner) >= MAX_EINTRAEGE:
                break
            try:
                kfd = os.open(name, _O_DIR, dir_fd=dfd)
            except OSError:
                continue
            try:
                kind = verbinden(pfad, name)
                ordner.append((kind, int(os.fstat(kfd).st_mtime)))
                self._sammeln(kfd, kind, ordner, dateien)
            finally:
                os.close(kfd)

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
        ordner, name = pruefe_ordner(ordner), pruefe_name(name)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner_anlegen_bis(wfd, ordner)
                try:
                    if self._existiert(ofd, name):
                        if neu:
                            raise ApiError(409, "exists", "%r gibt es schon" % name)
                        st = os.stat(name, dir_fd=ofd, follow_symlinks=False)
                        if not (stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)):
                            raise ApiError(400, "not_a_file", "%r ist keine Datei" % name)
                    tmp = ".~%s.tmp" % secrets.token_hex(6)
                    fd = os.open(tmp, _O_NEU, 0o600, dir_fd=ofd)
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
        """Legt einen Ordner an; ordner ist sein ganzer Pfad (der Ordner darüber muss es geben)."""
        ordner = pruefe_ordner(ordner)
        if not ordner:
            raise bad_name("Ordner darf nicht leer sein")
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                pfd = self._ordner(wfd, eltern(ordner))
                try:
                    if self._existiert(pfd, letzter(ordner)):
                        raise ApiError(409, "exists", "%r gibt es schon" % ordner)
                    os.mkdir(letzter(ordner), 0o700, dir_fd=pfd)
                    self._geaendert()
                finally:
                    os.close(pfd)
            finally:
                os.close(wfd)
        return {"ordner": ordner}

    def umbenennen(self, ordner, name, neu):
        """Neuer Name ohne Endung: die Endung bleibt (sie wird nicht angezeigt)."""
        ordner, name = pruefe_ordner(ordner), pruefe_name(name)
        ziel = pruefe_name(pruefe_name(neu, "Neuer Name") + (name[name.rfind("."):] if name.rfind(".") > 0 else ""),
                           "Neuer Name")
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner(wfd, ordner)
                try:
                    self._datei_stat(ofd, name)
                    if ziel != name and self._existiert(ofd, ziel):
                        raise ApiError(409, "exists", "%r gibt es in %s schon" % (ziel, ordner or "Dateien"))
                    os.rename(name, ziel, src_dir_fd=ofd, dst_dir_fd=ofd)
                    self._geaendert()
                finally:
                    os.close(ofd)
            finally:
                os.close(wfd)
        return {"ordner": ordner, "name": ziel}

    def ordner_umbenennen(self, ordner, neu):
        ordner = self._aenderbar(ordner)
        neu = pruefe_name(neu, "Neuer Name")
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                pfd = self._ordner(wfd, eltern(ordner))
                try:
                    self._unterordner_stat(pfd, letzter(ordner))
                    if neu != letzter(ordner) and self._existiert(pfd, neu):
                        raise ApiError(409, "exists", "%r gibt es schon" % verbinden(eltern(ordner), neu))
                    os.rename(letzter(ordner), neu, src_dir_fd=pfd, dst_dir_fd=pfd)
                    self._geaendert()
                finally:
                    os.close(pfd)
            finally:
                os.close(wfd)
        return {"ordner": verbinden(eltern(ordner), neu)}

    def verschieben(self, ordner, name, ziel_ordner):
        ordner, name, ziel_ordner = pruefe_ordner(ordner), pruefe_name(name), pruefe_ordner(ziel_ordner, "Ziel")
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner(wfd, ordner)
                try:
                    zfd = self._ordner(wfd, ziel_ordner)
                    try:
                        self._datei_stat(ofd, name)
                        if self._existiert(zfd, name):
                            raise ApiError(409, "exists", "%r gibt es in %s schon" % (name, ziel_ordner or "Dateien"))
                        os.rename(name, name, src_dir_fd=ofd, dst_dir_fd=zfd)
                        self._geaendert()
                    finally:
                        os.close(zfd)
                finally:
                    os.close(ofd)
            finally:
                os.close(wfd)
        return {"ordner": ziel_ordner, "name": name}

    def ordner_verschieben(self, ordner, ziel_ordner):
        """Verschiebt einen Ordner mit Inhalt in einen anderen. Nie in sich selbst, nie tiefer als MAX_TIEFE."""
        ordner, ziel_ordner = self._aenderbar(ordner), pruefe_ordner(ziel_ordner, "Ziel")
        if ziel_ordner == ordner or ziel_ordner.startswith(ordner + "/"):
            raise ApiError(400, "into_itself", "Ein Ordner kann nicht in sich selbst liegen")
        name = letzter(ordner)
        neu = verbinden(ziel_ordner, name)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                pfd = self._ordner(wfd, eltern(ordner))
                try:
                    zfd = self._ordner(wfd, ziel_ordner)
                    try:
                        self._unterordner_stat(pfd, name)
                        if self._existiert(zfd, name):
                            raise ApiError(409, "exists", "%r gibt es in %s schon" % (name, ziel_ordner or "Dateien"))
                        kfd = os.open(name, _O_DIR, dir_fd=pfd)
                        try:
                            _n, _g, t = self._messen(kfd)
                        finally:
                            os.close(kfd)
                        if tiefe(neu) + t > MAX_TIEFE:
                            raise ApiError(400, "too_deep", "Dort läge etwas tiefer als %d Ebenen" % MAX_TIEFE)
                        os.rename(name, name, src_dir_fd=pfd, dst_dir_fd=zfd)
                        self._geaendert()
                    finally:
                        os.close(zfd)
                finally:
                    os.close(pfd)
            finally:
                os.close(wfd)
        return {"ordner": neu}

    def kopieren(self, ordner, name, ziel_ordner):
        """Kopiert eine Datei in einen Ordner (auch denselben). Gibt es den Namen dort schon, heißt die Kopie
        "Name (Kopie).endung". Kopiert wird ohne Sperre in eine versteckte Zwischendatei; nur das Umbenennen am Ende
        hält sie (große Dateien halten die anderen Anfragen nicht auf)."""
        ordner, name, ziel_ordner = pruefe_ordner(ordner), pruefe_name(name), pruefe_ordner(ziel_ordner, "Ziel")
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner(wfd, ordner)
                try:
                    zfd = self._ordner(wfd, ziel_ordner)
                except BaseException:
                    os.close(ofd)
                    raise
            finally:
                os.close(wfd)
        tmp = ".~%s.tmp" % secrets.token_hex(6)
        try:
            st = self._datei_stat(ofd, name)
            if st.st_size + RESERVE > _frei(zfd):
                raise ApiError(507, "no_space", "Nicht genug Platz für die Kopie")
            try:
                _datei_kopieren(ofd, name, zfd, tmp)
                with self._lock:
                    neu = name if not self._existiert(zfd, name) else kopie_name(
                        name, lambda n: not self._existiert(zfd, n))
                    os.rename(tmp, neu, src_dir_fd=zfd, dst_dir_fd=zfd)
                    self._geaendert()
            except BaseException:
                try:
                    os.unlink(tmp, dir_fd=zfd)
                except OSError:
                    pass
                raise
        finally:
            os.close(ofd)
            os.close(zfd)
        return {"ordner": ziel_ordner, "name": neu}

    def ordner_kopieren(self, ordner, ziel_ordner):
        """Kopiert einen Ordner mit Inhalt (echte Ordner und reguläre Dateien; Symlinks und Versteckte bleiben weg) in
        einen Ordner, auch denselben ("Name (Kopie)"). Höchstens MAX_KOPIE Einträge, nicht tiefer als MAX_TIEFE, nicht
        in sich selbst. Erst in einen versteckten Zwischenordner, dann umbenannt."""
        ordner, ziel_ordner = pruefe_ordner(ordner), pruefe_ordner(ziel_ordner, "Ziel")
        if not ordner:
            raise bad_name("Ordner darf nicht leer sein")
        if ziel_ordner == ordner or ziel_ordner.startswith(ordner + "/"):
            raise ApiError(400, "into_itself", "Ein Ordner kann nicht in sich selbst kopiert werden")
        name = letzter(ordner)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                pfd = self._ordner(wfd, eltern(ordner))
                try:
                    self._unterordner_stat(pfd, name)
                    try:
                        qfd = os.open(name, _O_DIR, dir_fd=pfd)
                    except OSError as e:
                        raise ApiError(400, "bad_folder", "%r ist kein Ordner (%s)" % (ordner, e.strerror))
                finally:
                    os.close(pfd)
                try:
                    zfd = self._ordner(wfd, ziel_ordner)
                except BaseException:
                    os.close(qfd)
                    raise
            finally:
                os.close(wfd)
        tmp = ".~kopie-%s" % secrets.token_hex(6)
        try:
            n, groesse, t = self._messen(qfd)
            if n > MAX_KOPIE:
                raise ApiError(413, "too_many", "Zu viele Einträge zum Kopieren (höchstens %d)" % MAX_KOPIE)
            if tiefe(verbinden(ziel_ordner, name)) + t > MAX_TIEFE:
                raise ApiError(400, "too_deep", "Dort läge etwas tiefer als %d Ebenen" % MAX_TIEFE)
            if groesse + RESERVE > _frei(zfd):
                raise ApiError(507, "no_space", "Nicht genug Platz für die Kopie")
            os.mkdir(tmp, 0o700, dir_fd=zfd)
            try:
                tfd = os.open(tmp, _O_DIR, dir_fd=zfd)
                try:
                    self._baum_kopieren(qfd, tfd)
                finally:
                    os.close(tfd)
                with self._lock:
                    neu = name if not self._existiert(zfd, name) else kopie_name(
                        name, lambda x: not self._existiert(zfd, x), ordner=True)
                    os.rename(tmp, neu, src_dir_fd=zfd, dst_dir_fd=zfd)
                    self._geaendert()
            except BaseException:
                try:
                    _weg(zfd, tmp)
                except (OSError, ApiError):
                    pass
                raise
        finally:
            os.close(qfd)
            os.close(zfd)
        return {"ordner": verbinden(ziel_ordner, neu)}

    def _baum_kopieren(self, sfd, dfd, stufe=0):
        if stufe > MAX_TIEFE:
            raise ApiError(400, "too_deep", "zu tief verschachtelt")
        with os.scandir(sfd) as it:
            eintraege = [(e.name, e.is_dir(follow_symlinks=False), e.is_file(follow_symlinks=False))
                         for e in it if not e.name.startswith(".")]
        for name, ist_ordner, ist_datei in eintraege:
            if ist_ordner:
                os.mkdir(name, 0o700, dir_fd=dfd)
                kq = os.open(name, _O_DIR, dir_fd=sfd)
                try:
                    kz = os.open(name, _O_DIR, dir_fd=dfd)
                    try:
                        self._baum_kopieren(kq, kz, stufe + 1)
                    finally:
                        os.close(kz)
                finally:
                    os.close(kq)
            elif ist_datei:
                _datei_kopieren(sfd, name, dfd, name)

    def _in_den_papierkorb(self, pfd, name, meta):
        """Legt name aus pfd in den Papierkorb (rename) und schreibt die Metadaten. Mit gehaltenem Lock."""
        kennung = secrets.token_hex(8)
        kfd = os.open(self.papierkorb, _O_DIR)
        try:
            data = json.dumps(dict(meta, zeit=int(self.uhr())), ensure_ascii=False).encode("utf-8")
            mfd = os.open(kennung + ".json", _O_NEU, 0o600, dir_fd=kfd)
            with os.fdopen(mfd, "wb") as f:
                f.write(data)
            try:
                os.rename(name, kennung, src_dir_fd=pfd, dst_dir_fd=kfd)
            except BaseException:
                os.unlink(kennung + ".json", dir_fd=kfd)
                raise
            self._geaendert()
        finally:
            os.close(kfd)
        return kennung

    def loeschen(self, ordner, name):
        """In den Papierkorb (gleiches Dateisystem, nur umbenennen). Rückgabe: Kennung im Papierkorb."""
        ordner, name = pruefe_ordner(ordner), pruefe_name(name)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                ofd = self._ordner(wfd, ordner)
                try:
                    self._datei_stat(ofd, name)
                    kennung = self._in_den_papierkorb(ofd, name, {"ordner": ordner, "name": name, "art": "datei"})
                finally:
                    os.close(ofd)
            finally:
                os.close(wfd)
        return {"papierkorb": kennung}

    def ordner_loeschen(self, ordner):
        """Ein Ordner mit seinem Inhalt in den Papierkorb."""
        ordner = self._aenderbar(ordner)
        with self._lock:
            wfd = self._oeffne_wurzel()
            try:
                pfd = self._ordner(wfd, eltern(ordner))
                try:
                    self._unterordner_stat(pfd, letzter(ordner))
                    kennung = self._in_den_papierkorb(pfd, letzter(ordner),
                                                      {"ordner": eltern(ordner), "name": letzter(ordner),
                                                       "art": "ordner"})
                finally:
                    os.close(pfd)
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
                    st = os.stat(kennung, dir_fd=pfd, follow_symlinks=False)
                    art = "ordner" if stat.S_ISDIR(st.st_mode) else "datei" if stat.S_ISREG(st.st_mode) else None
                    if art is None:
                        continue
                    out.append({"kennung": kennung, "ordner": str(meta["ordner"]), "name": str(meta["name"]),
                                "zeit": int(meta["zeit"]), "art": art})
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
            if e["art"] == "ordner":
                e["anzeige"], e["typ"] = e["name"], "ordner"
            else:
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
                try:
                    ordner = pruefe_ordner(e["ordner"])
                    ofd = self._ordner(wfd, ordner)
                except ApiError:
                    ordner = EINGANG      # Ordner gibt es nicht mehr: zurück in den Eingang
                    ofd = self._ordner(wfd, ordner)
                try:
                    name = pruefe_name(e["name"])
                    if self._existiert(ofd, name):
                        raise ApiError(409, "exists", "%r gibt es in %s schon" % (name, ordner or "Dateien"))
                    os.rename(kennung, name, src_dir_fd=pfd, dst_dir_fd=ofd)
                    os.unlink(kennung + ".json", dir_fd=pfd)
                    self._geaendert()
                finally:
                    os.close(ofd)
            finally:
                os.close(pfd)
                os.close(wfd)
        if e["art"] == "ordner":
            return {"ordner": verbinden(ordner, name), "art": "ordner"}
        return {"ordner": ordner, "name": name}

    def _endgueltig(self, bedingung):
        """Löscht die Einträge im Papierkorb endgültig, für die bedingung(eintrag) gilt. Rückgabe: Anzahl."""
        n = 0
        with self._lock:
            self._oeffne_wurzel_schliessen()
            pfd = os.open(self.papierkorb, _O_DIR)
            try:
                for e in self._papierkorb_eintraege(pfd):
                    if bedingung(e):
                        _weg(pfd, e["kennung"])
                        try:
                            os.unlink(e["kennung"] + ".json", dir_fd=pfd)
                        except FileNotFoundError:
                            pass
                        n += 1
                if n:
                    self._geaendert()
            finally:
                os.close(pfd)
        return n

    def entfernen(self, kennung):
        """Einen Eintrag im Papierkorb endgültig löschen."""
        if self._endgueltig(lambda e: e["kennung"] == kennung) == 0:
            raise not_found("nicht im Papierkorb")
        return {"entfernt": 1}

    def leeren(self):
        """Den Papierkorb leeren (alles endgültig löschen)."""
        return {"entfernt": self._endgueltig(lambda e: True)}

    def aufraeumen(self):
        """Endgültig löschen, was länger als 30 Tage im Papierkorb liegt. Rückgabe: Anzahl."""
        grenze = self.uhr() - PAPIERKORB_TAGE * 86400
        return self._endgueltig(lambda e: e["zeit"] < grenze)
