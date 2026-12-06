"""Neustart nötig oder empfohlen? (Updater U6a, PLAN.md 3g) Der Daemon liest dafür nur Dateien, ohne root und ohne
Prozesse zu starten:

- /run/reboot-required: legt der Hook von unattended-upgrades bei Kernel-Updates an.
- /var/log/dpkg.log (und dpkg.log.1 nach der monatlichen Rotation): Pakete, die seit dem Start aktualisiert wurden
  ("upgrade <paket> <alt> <neu>" mit einer Zeit nach dem Start, so in der VM gesehen). Laufende Programme nutzen bis
  zum Neustart noch die alten Dateien; policy-rc.d (U1) hält dazu seatd und unsere Dienste an. Neu installierte
  Pakete ("install <paket> <none> <neu>") brauchen keinen Neustart und zählen nicht.
- /var/lib/apt/lists/*security*_Packages: Steht die installierte Version dort, war es ein Sicherheitsupdate. Wartet
  eins länger als 7 Tage auf den Neustart, ist er "empfohlen".
Die OS-Version, die auf den Neustart wartet, kennt osupdate (update.verlauf zeigt beides).

Reine Funktionen bis auf Neustart.stand(). Das liest die Dateien nur neu, wenn sie sich geändert haben (Größe und
Zeit), denn die Einstellungs-Kachel fragt alle 10 s.
"""
from __future__ import annotations

import glob
import logging
import os
import re
import threading
import time

log = logging.getLogger(__name__)

RUN_REBOOT = "/run/reboot-required"
DPKG_LOG = "/var/log/dpkg.log"
APT_LISTEN = "/var/lib/apt/lists"
PROC_STAT = "/proc/stat"
EMPFOHLEN_NACH = 7 * 86400                      # PLAN: Sicherheitsupdate wartet länger als 7 Tage
MAX_LOG = 4 * 1024 * 1024                       # vom Ende jeder dpkg.log-Datei
MAX_LISTE = 64 * 1024 * 1024                    # je Paketliste
MAX_LISTEN = 20
_UPGRADE = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) upgrade (\S{1,200}) (\S{1,200}) (\S{1,200})")
_PAKET = re.compile(r"[a-z0-9][a-z0-9+.-]{0,199}")
TESTSCHALTER = "ONEHUMANITY_TESTSCHALTER_NEUSTART"


def testbasis(env):
    """Testschalter (Drop-in von root): Ordner mit reboot-required, dpkg.log, lists/ und stat statt der Dateien des
    Systems. Gilt nur im Profil dev und nur als absoluter, normalisierter Pfad, sonst None mit Warnung."""
    wert = env.get(TESTSCHALTER) or None
    if not wert:
        return None
    if env.get("ONEHUMANITY_PROFIL") != "dev" or not os.path.isabs(wert) or os.path.normpath(wert) != wert:
        log.warning("Testschalter %s ignoriert (nur Profil dev, absoluter Pfad)", TESTSCHALTER)
        return None
    log.warning("Neustart-Stand: Dateien aus %s statt vom System (Testschalter, Profil dev)", wert)
    return wert


def startzeit(text):
    """Inhalt von /proc/stat -> Zeit des Starts (Sekunden seit 1970) oder None (reine Funktion)."""
    for zeile in (text or "").splitlines():
        if zeile.startswith("btime "):
            try:
                return int(zeile.split()[1])
            except (IndexError, ValueError):
                return None
    return None


def _ortszeit(text):
    return time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S"))


def seit_dem_start(log_text, start, umrechnen=_ortszeit):
    """dpkg.log -> {paket: (version, zeit)}: was seit dem Start aktualisiert wurde (reine Funktion), mit der neuesten
    Version und der Zeit des ersten Updates: Seitdem läuft eine alte Fassung, und ein zweites Update desselben Pakets
    schiebt die Empfehlung nicht hinaus. dpkg schreibt Ortszeit; Paketnamen ohne Architektur (libc6:arm64 -> libc6).
    Ohne Startzeit: nichts."""
    pakete = {}
    if start is None:
        return pakete
    for zeile in (log_text or "").splitlines():
        m = _UPGRADE.fullmatch(zeile.rstrip("\r"))
        if not m:
            continue
        try:
            zeit = umrechnen(m.group(1))
        except (ValueError, OverflowError):
            continue
        name = m.group(2).split(":", 1)[0]
        if zeit >= start and _PAKET.fullmatch(name):
            erste = pakete[name][1] if name in pakete else zeit
            pakete[name] = (m.group(4), min(erste, zeit))
    return pakete


def sicherheits_versionen(zeilen, gesucht):
    """Zeilen einer Paketliste (Format Packages) -> {(paket, version)}, nur für Pakete aus gesucht (reine Funktion)."""
    paare, paket = set(), None
    for z in zeilen:
        if z.startswith("Package: "):
            paket = z[9:].strip()
        elif z.startswith("Version: ") and paket in gesucht:
            paare.add((paket, z[9:].strip()))
        elif not z.strip():
            paket = None
    return paare


def bewerten(system, pakete, sicherheit, jetzt):
    """-> {"noetig", "empfohlen", "system", "pakete", "sicherheit", "seit"} (reine Funktion).
    system: /run/reboot-required da. pakete: seit dem Start aktualisiert ({paket: (version, zeit)}). sicherheit:
    {(paket, version)} aus den Listen von trixie-security. seit: wann das erste dieser Sicherheitsupdates kam
    (Sekunden seit 1970) oder None. empfohlen: es wartet länger als EMPFOHLEN_NACH."""
    zeiten = [zeit for name, (version, zeit) in pakete.items() if (name, version) in sicherheit]
    seit = min(zeiten) if zeiten else None
    return {"noetig": bool(system or pakete), "empfohlen": seit is not None and jetzt - seit >= EMPFOHLEN_NACH,
            "system": bool(system), "pakete": len(pakete), "sicherheit": len(zeiten),
            "seit": int(seit) if seit is not None else None}


def _ende(pfad, grenze):
    """Die letzten grenze Bytes einer Datei als Text ('' wenn sie fehlt); eine angeschnittene erste Zeile fällt weg."""
    try:
        with open(pfad, "rb") as f:
            f.seek(0, os.SEEK_END)
            groesse = f.tell()
            f.seek(max(0, groesse - grenze))
            daten = f.read(grenze)
    except OSError:
        return None
    if groesse > grenze:
        daten = daten.split(b"\n", 1)[1] if b"\n" in daten else b""
    return daten.decode("utf-8", "replace")


def _zeilen(pfad, grenze):
    try:
        with open(pfad, encoding="utf-8", errors="replace") as f:
            gelesen = 0
            for z in f:
                gelesen += len(z)
                if gelesen > grenze:
                    return
                yield z.rstrip("\n")
    except OSError:
        return


class Neustart:
    """Stand für update.verlauf. basis (Testschalter, nur Profil dev): ein Ordner mit reboot-required, dpkg.log,
    lists/ und stat statt der Dateien des Systems."""

    def __init__(self, basis=None, uhr=time.time):
        if basis:
            self.run, self.log, self.listen, self.stat = (os.path.join(basis, n) for n in
                                                          ("reboot-required", "dpkg.log", "lists", "stat"))
        else:
            self.run, self.log, self.listen, self.stat = RUN_REBOOT, DPKG_LOG, APT_LISTEN, PROC_STAT
        self.uhr = uhr
        self._lock = threading.Lock()
        self._schluessel, self._daten = None, None

    def _merkmal(self, pfad):
        try:
            st = os.stat(pfad)
            return st.st_size, st.st_mtime_ns
        except OSError:
            return None

    def stand(self):
        """-> bewerten(...) und dazu "dpkg_log": ob dpkg.log lesbar war."""
        with self._lock:
            schluessel = tuple(self._merkmal(p) for p in (self.log + ".1", self.log, self.listen, self.stat))
            if schluessel != self._schluessel:
                self._daten = self._lesen()
                self._schluessel = schluessel
            pakete, sicherheit, lesbar = self._daten
        erg = bewerten(os.path.exists(self.run), pakete, sicherheit, self.uhr())
        erg["dpkg_log"] = lesbar
        return erg

    def _lesen(self):
        stat_text = _ende(self.stat, 256 * 1024) if self.stat != PROC_STAT else self._proc_stat()
        start = startzeit(stat_text)
        alt, neu = _ende(self.log + ".1", MAX_LOG), _ende(self.log, MAX_LOG)
        pakete = seit_dem_start((alt or "") + "\n" + (neu or ""), start)
        sicherheit = set()
        if pakete:
            muster = os.path.join(glob.escape(self.listen), "*security*_Packages")
            for pfad in sorted(glob.glob(muster))[:MAX_LISTEN]:
                sicherheit |= sicherheits_versionen(_zeilen(pfad, MAX_LISTE), set(pakete))
        return pakete, sicherheit, neu is not None

    @staticmethod
    def _proc_stat():
        try:
            with open(PROC_STAT, encoding="ascii", errors="replace") as f:     # procfs: Größe 0, also ganz lesen
                return f.read(256 * 1024)
        except OSError:
            return None
