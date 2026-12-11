"""Eingang einer App (PLAN.md 3l, Vorschlag 4: Standard-Öffner).

Öffnet man eine Datei mit einer installierten App (Einstellungen → Dateien, oeffnen.py), bekommt die App sie in
einen eigenen Ordner, den cog unter oneapp://<kennung>/.eingang/ ausliefert (Vertrag: docs/app-paket.md):
- .eingang/liste.json: {"version": 1, "dateien": [{"nr": 1, "datei": "1.png", "name": "Urlaub.png", "typ": "bild",
  "groesse": 1234}]}. Neue Dateien haben eine größere nr; es bleiben die letzten MAX_DATEIEN.
- .eingang/<nr><endung>: die Datei selbst. cog liefert nur aus, die App kann dort nichts ändern.
Die App liest die Liste beim Start und bei jedem focus-Ereignis; der Daemon gibt ihrer Kachel den Fokus, sobald
eine Datei kommt.

So kommt der Ordner in die Kachel: cog liefert oneapp:// aus genau einem Ordner (--dir-handler). Für Apps mit
"oeffnet" baut verbinden() im Profil der Kachel (tmpfs, bei jedem Start neu) einen Ordner aus Symlinks auf die
Einträge der Version und ".eingang" auf den Eingang. Symlinks legt nur der Daemon an: Pakete enthalten nur Dateien
und Ordner, ".eingang" ist im Paket verboten (apppaket).

Zufällige Namen: cog prüft Pfade nur als Text gegen den Ordner (g_file_get_relative_path) und folgt dann Symlinks.
Ein Pfad wie ".eingang/../x" läge als Text im Ordner, im Dateisystem aber neben dem Eingang (bei den Eingängen
anderer Apps). Solche Pfade erreichen cog nicht: WebKit löst ".." und "%2e%2e" in Adressen vorher auf, und cog
dekodiert "%2f" nicht. Zur Sicherheit tragen der Ordner im Profil und jeder Eingang trotzdem einen zufälligen Namen
(128 Bit), den keine Seite erfährt: Auch so ein Pfad führte nur ins Leere.

Wo der Eingang liegt: ~/Dateien/.app-eingang/<zufall> (eine Kachel je App, core.open_app). Im selben Mount wie
die Dateien – der Dienst bekommt jeden schreibbaren Ordner als eigenen Bind-Mount (ReadWritePaths). Dort genügt
ein harter Link auf genau die geöffnete und geprüfte Datei (linkat über /proc/self/fd, nie über einen Pfad): sofort
da, kein zusätzlicher Platz. Die App sieht den Stand beim Öffnen, denn Dateien ersetzt Dateien nur (neu und
rename) und schreibt nie in eine bestehende. Geht der Link nicht, eine Kopie bis MAX_KOPIE. Namen mit Punkt
erreicht die Dateien-API nie (wie den Papierkorb). Der Eingang geht mit der Kachel der App und beim Start des
Daemons.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import secrets
import shutil
import stat
import threading

from .apppaket import EINGANG as ORDNER
from .core import ApiError
from .urlcheck import gueltige_kennung

log = logging.getLogger(__name__)

LISTE = "liste.json"
MAX_DATEIEN = 20
MAX_KOPIE = 64 * 1024 * 1024
_O_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
_O_NEU = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
_ZWISCHEN = ".liste-neu"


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


def _zufall():
    """Name für einen Eingang und für den Ordner, den cog ausliefert (128 Bit, siehe oben)."""
    return secrets.token_hex(16)


def verbinden(version, eingang, profil):
    """Baut den Ordner, den cog einer App mit "oeffnet" ausliefert: Symlinks auf die Einträge des Ordners ihrer
    Version und ".eingang" auf ihren Eingang. Er liegt im Profil der Kachel, mit zufälligem Namen; gibt seinen Pfad
    zurück."""
    ziel = os.path.join(profil, _zufall())
    os.mkdir(ziel, 0o700)
    for name in sorted(os.listdir(version)):
        if name != ORDNER:
            os.symlink(os.path.join(version, name), os.path.join(ziel, name))
    os.symlink(eingang, os.path.join(ziel, ORDNER))
    return ziel


class AppEingang:
    def __init__(self, wurzel, max_dateien=MAX_DATEIEN, max_kopie=MAX_KOPIE):
        self.wurzel = wurzel
        self.max_dateien = max_dateien
        self.max_kopie = max_kopie
        self.lock = threading.Lock()
        # Kennung -> {"ordner": Name des Eingangs, "nr": letzte Nummer, "dateien": [Einträge von liste.json]}
        self._stand = {}

    def aufraeumen(self):
        """Beim Start des Daemons: Eingänge früherer Läufe löschen (ihre Kacheln gibt es nicht mehr)."""
        with self.lock:
            self._stand.clear()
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

    def _oeffnen(self, name):
        """Ein Eingang als geöffnetes Verzeichnis (dir_fd), nie über einen Symlink."""
        wfd = os.open(self.wurzel, _O_DIR)
        try:
            return os.open(name, _O_DIR, dir_fd=wfd)
        finally:
            os.close(wfd)

    def ordner(self, kennung):
        """Legt den Eingang der App an (leere Liste) oder behält ihn (Neustart ihrer Kachel, Datei schon drin) und
        gibt seinen Pfad zurück."""
        if not gueltige_kennung(kennung):
            raise ValueError("ungültige Kennung")
        with self.lock:
            st = self._stand.get(kennung)
            if st is None:
                self._wurzel()
                st = {"ordner": _zufall(), "nr": 0, "dateien": []}
                pfad = os.path.join(self.wurzel, st["ordner"])
                os.mkdir(pfad, 0o700)
                try:
                    efd = self._oeffnen(st["ordner"])
                    try:
                        self._liste_schreiben(efd, st)
                    finally:
                        os.close(efd)
                except BaseException:
                    _weg(pfad)
                    raise
                self._stand[kennung] = st
            return os.path.join(self.wurzel, st["ordner"])

    def pfad(self, kennung):
        """Pfad des Eingangs der App, None ohne Eingang."""
        with self.lock:
            st = self._stand.get(kennung)
            return os.path.join(self.wurzel, st["ordner"]) if st else None

    def hat(self, kennung):
        with self.lock:
            return kennung in self._stand

    def uebergeben(self, kennung, quelle, name, typ, endung):
        """Legt eine Datei in den Eingang der App (vorher ordner()). quelle: zum Lesen geöffnete, geprüfte Datei
        (dateien.Dateien.lesen); name: ihr Name (für die App, nur Text); endung: geprüfte Endung (z. B. ".png").
        Gibt den Eintrag der Liste zurück."""
        with self.lock:
            st = self._stand.get(kennung)
            if st is None:
                raise ApiError(409, "no_inbox", "Diese App hat keinen Eingang für Dateien")
            efd = self._oeffnen(st["ordner"])
            try:
                nr = st["nr"] + 1
                datei = "%d%s" % (nr, endung)
                groesse = self._ablegen(quelle, efd, datei)
                eintrag = {"nr": nr, "datei": datei, "name": name, "typ": typ, "groesse": groesse}
                dateien = st["dateien"] + [eintrag]
                alt = dateien[:-self.max_dateien]
                neu = {"nr": nr, "dateien": dateien[-self.max_dateien:]}
                try:
                    self._liste_schreiben(efd, neu)
                except BaseException:
                    _unlink(datei, efd)
                    raise
                st.update(neu)
                for a in alt:
                    _unlink(a["datei"], efd)
            finally:
                os.close(efd)
        log.info("Datei für die App %s im Eingang (Nr. %d, %s)", kennung, nr, typ)
        return dict(eintrag)

    def _ablegen(self, quelle, efd, datei):
        return ablegen(quelle, efd, datei, self.max_kopie)

    @staticmethod
    def _liste_schreiben(efd, st):
        daten = json.dumps({"version": 1, "dateien": st["dateien"]}, ensure_ascii=False).encode("utf-8")
        _unlink(_ZWISCHEN, efd)
        fd = os.open(_ZWISCHEN, _O_NEU, 0o600, dir_fd=efd)
        with os.fdopen(fd, "wb") as f:
            f.write(daten)
        os.replace(_ZWISCHEN, LISTE, src_dir_fd=efd, dst_dir_fd=efd)

    def entfernen(self, kennung):
        """Die Kachel der App ist zu: Eingang samt Dateien löschen (die Originale in Dateien bleiben)."""
        with self.lock:
            st = self._stand.pop(kennung, None)
            if st is None:
                return False
            _weg(os.path.join(self.wurzel, st["ordner"]))
        log.info("Eingang der App %s gelöscht", kennung)
        return True


def _unlink(name, dfd):
    try:
        os.unlink(name, dir_fd=dfd)
    except FileNotFoundError:
        pass


def ablegen(quelle, dfd, datei, max_kopie=MAX_KOPIE):
    """Legt die zum Lesen geöffnete, geprüfte Datei quelle als datei in den Ordner dfd: ein harter Link auf genau
    diese Datei, geht der nicht, eine Kopie bis max_kopie (sonst 413). -> Größe in Byte. Auch für die Upload-Ordner der
    Kacheln (dateiwahl)."""
    fd = quelle.fileno()
    groesse = os.fstat(fd).st_size
    try:
        # Harter Link auf genau diese Datei (AT_SYMLINK_FOLLOW folgt nur dem Verweis von /proc auf das offene fd)
        os.link("/proc/self/fd/%d" % fd, datei, dst_dir_fd=dfd)
        return groesse
    except OSError as e:
        if e.errno == errno.EEXIST:
            raise
    if groesse > max_kopie:
        raise ApiError(413, "too_large", "Die Datei ist zu groß für eine Kopie (höchstens %d MB)"
                       % (max_kopie // (1024 * 1024)))
    zfd = os.open(datei, _O_NEU, 0o600, dir_fd=dfd)
    try:
        n = 0
        with os.fdopen(zfd, "wb") as ziel:
            while True:
                teil = quelle.read(1024 * 1024)
                if not teil:
                    break
                n += len(teil)
                if n > max_kopie:              # wächst gerade
                    raise ApiError(413, "too_large", "Die Datei ist zu groß für eine Kopie (höchstens %d MB)"
                                   % (max_kopie // (1024 * 1024)))
                ziel.write(teil)
        return n
    except BaseException:
        _unlink(datei, dfd)
        raise
