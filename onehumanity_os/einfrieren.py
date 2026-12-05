"""Stromsparen S3: unsichtbare Web-Kacheln einfrieren (cgroup.freeze), vor dem Zeigen wieder auftauen.

Regel (PLAN 3f): Eine Web- oder App-Kachel, die seit WARTEZEIT Sekunden nicht sichtbar ist, wird eingefroren, solange
Stromsparen wirkt. Nicht sichtbar heißt: anderer Desktop, gesperrt, unter der Einrichtung oder Bildschirm aus.
Nie eingefroren wird eine Kachel, die ein Ton-, Mikrofon- oder Kamera-Gerät offen hat. Das prüft der Takt alle
MEDIEN_TAKT Sekunden und noch einmal direkt vor dem Einfrieren; solange sie ein Gerät nutzt, beginnt die Wartezeit
immer wieder neu.

Auftauen: vor dem Zeigen (core._apply; Sway wartet beim Umlegen sonst vergeblich auf das Fenster), beim Einschalten
des Bildschirms (core._wach), vor dem Beenden (tiles.WebviewProcess.stop) und im Takt, sobald Stromsparen nicht mehr
wirkt. Leiste, Suche, Dialoge und System-Kacheln liegen in "kern" und haben keine eigene cgroup: nie eingefroren.

cog hat keine eigene Funktion zum Einfrieren (PLAN 3f). Nur Dateien unter /proc und /sys/fs/cgroup lesen und
schreiben, keine Befehle.
"""
from __future__ import annotations

import glob
import logging
import os
import re
import threading
import time

from .netguard import CGROOT

log = logging.getLogger("onehumanity_os.einfrieren")

WARTEZEIT = 30.0      # so lange nicht sichtbar, dann einfrieren
TAKT = 1.0            # Prüftakt, solange Stromsparen wirkt
RUHE_TAKT = 5.0       # ... und solange nicht
MEDIEN_TAKT = 5.0     # Ton, Mikrofon und Kamera der unsichtbaren Kacheln neu prüfen
ASOUND = "/proc/asound"
PROC = "/proc"

# Geräte, die eine Kachel vor dem Einfrieren schützen: ALSA-Ströme (p Wiedergabe, c Aufnahme) und Kameras
MEDIEN_GERAET = re.compile(r"^/dev/(?:snd/pcmC[0-9]+D[0-9]+[pc]|video[0-9]+)$")


def schritt(sichtbar, seit, medien, gefroren, wirksam, jetzt, wartezeit=WARTEZEIT, zuletzt_sichtbar=None):
    """Reine Entscheidung für eine Kachel. -> (seit, Aktion)

    seit: ab wann die Wartezeit zählt (None: sichtbar). zuletzt_sichtbar: vom Kern, wann die Kachel zuletzt sichtbar
    war (beim Verstecken gesetzt); so wartet auch eine Kachel, die kürzer als ein Takt sichtbar war, danach wieder
    die ganze Zeit. Ein offenes Ton-, Mikrofon- oder Kamera-Gerät setzt die Wartezeit in jedem Takt neu.
    Aktion: "einfrieren", "auftauen" oder None."""
    if sichtbar:
        seit = None
    elif medien:
        seit = jetzt
    else:
        bekannt = [x for x in (seit, zuletzt_sichtbar) if x is not None]
        seit = max(bekannt) if bekannt else jetzt
    soll = bool(wirksam) and seit is not None and not medien and jetzt - seit >= wartezeit
    if soll and not gefroren:
        return seit, "einfrieren"
    if not soll and gefroren:
        return seit, "auftauen"
    return seit, None


def _strom_besitzer(asound):
    """PIDs mit einem eingerichteten Ton- oder Mikrofon-Strom: owner_pid in card*/pcm*[pc]/sub*/status."""
    pids = set()
    for status in glob.glob(os.path.join(asound, "card[0-9]*", "pcm[0-9]*[pc]", "sub[0-9]*", "status")):
        try:
            with open(status) as f:
                text = f.read(4096)
        except OSError:
            continue
        for zeile in text.splitlines():
            k, _, v = zeile.partition(":")
            if k.strip() == "owner_pid":
                try:
                    pids.add(int(v.strip()))
                except ValueError:
                    pass
    return pids


def _cgroup_von(pid, proc, cgroot):
    try:
        with open(os.path.join(proc, str(pid), "cgroup")) as f:
            for zeile in f:
                if zeile.startswith("0::"):
                    return os.path.normpath(cgroot + "/" + zeile[3:].strip())
    except OSError:
        pass
    return None


def _geraet_offen(pid, proc):
    fd_dir = os.path.join(proc, str(pid), "fd")
    try:
        fds = os.listdir(fd_dir)
    except OSError:
        return False
    for fd in fds:
        try:
            ziel = os.readlink(os.path.join(fd_dir, fd))
        except OSError:
            continue
        if MEDIEN_GERAET.match(ziel):
            return True
    return False


def medien_gruppen(gruppen, asound=ASOUND, proc=PROC, cgroot=CGROOT):
    """Welche der Kachel-cgroups nutzen gerade Ton, Mikrofon oder Kamera? -> {gruppe.pfad}

    Zwei Quellen, beide ohne besondere Rechte:
    - /proc/asound/card*/pcm*[pc]/sub*/status: owner_pid eines eingerichteten Wiedergabe- oder Aufnahme-Stroms; zu
      welcher Kachel der Prozess gehört, sagt /proc/<pid>/cgroup.
    - offene Geräte der Prozesse der Kachel (/proc/<pid>/fd): /dev/snd/pcmC*D*[pc] – über dmix teilen sich mehrere
      Programme einen Strom, /proc/asound nennt dann nur das erste – und /dev/video* (Kamera).
    Ein offenes Gerät zählt, auch pausiert: lieber einmal zu wenig einfrieren als Ton abschneiden."""
    if not gruppen:
        return set()
    nach_pfad = {os.path.normpath(g.pfad): g for g in gruppen}
    treffer = set()
    for pid in _strom_besitzer(asound):
        pfad = _cgroup_von(pid, proc, cgroot)
        if pfad in nach_pfad:
            treffer.add(nach_pfad[pfad].pfad)
    for g in gruppen:
        if g.pfad not in treffer and any(_geraet_offen(pid, proc) for pid in g.pids()):
            treffer.add(g.pfad)
    return treffer


def auftauen(proc, grund):
    """Taut die Kachel des Prozesses auf, falls sie eingefroren ist. Ohne eigene cgroup (System-Kachel, Leiste):
    nichts zu tun. -> True, wenn sie eingefroren war."""
    g = getattr(proc, "gruppe", None)
    if g is None or not g.gefroren:
        return False
    if g.einfrieren(False):
        log.info("%s aufgetaut (%s)", getattr(proc, "key", "Kachel"), grund)
    return True


class Einfrierer:
    """Takt des Einfrierens in einem eigenen Thread.

    core.einfrier_kandidaten() liefert [(Kachel-ID, Prozess, sichtbar, zuletzt sichtbar)] der Kacheln mit eigener
    cgroup; wirksam() sagt, ob Stromsparen gerade wirkt (einstellungen.stromsparen_zustand)."""

    def __init__(self, core, wirksam, wartezeit=WARTEZEIT, medien=medien_gruppen, uhr=time.monotonic):
        self.core = core
        self.wirksam = wirksam
        self.wartezeit = wartezeit
        self.medien = medien
        self.uhr = uhr
        self._seit = {}             # Kachel-ID -> Zeitpunkt (uhr), ab dem die Wartezeit zählt
        self._mit_medien = set()    # cgroups mit offenem Ton-, Mikrofon- oder Kamera-Gerät (letzte Prüfung)
        self._medien_zeit = None
        self._war_wirksam = None
        self._halt = threading.Event()

    def starten(self):
        threading.Thread(target=self._lauf, name="einfrieren", daemon=True).start()

    def halt(self):
        self._halt.set()

    def _lauf(self):
        while not self._halt.is_set():
            try:
                wirksam = self.takt()
            except Exception:                 # der Takt darf nie enden
                log.exception("Einfrieren: Fehler im Takt")
                wirksam = False
            self._halt.wait(TAKT if wirksam else RUHE_TAKT)

    def _ist_wirksam(self):
        try:
            wirksam = bool(self.wirksam())
        except Exception as e:
            log.warning("Einfrieren: Stand des Stromsparens unbekannt (%s) – nichts einfrieren", e)
            wirksam = False
        if wirksam != self._war_wirksam:
            self._war_wirksam = wirksam
            log.info("Einfrieren unsichtbarer Kacheln: %s", "an" if wirksam else "aus")
        return wirksam

    def takt(self):
        """Ein Durchgang. -> True, solange Stromsparen wirkt (dann der kurze Takt)."""
        jetzt = self.uhr()
        wirksam = self._ist_wirksam()
        with self.core.lock:
            kandidaten = self.core.einfrier_kandidaten()
        if wirksam and (self._medien_zeit is None or jetzt - self._medien_zeit >= MEDIEN_TAKT):
            pruefen = [k[1].gruppe for k in kandidaten if not k[2] and not k[1].gruppe.gefroren]
            self._mit_medien = set(self.medien(pruefen)) if pruefen else set()
            self._medien_zeit = jetzt
        aktionen = []
        for tid, proc, sichtbar, zuletzt in kandidaten:
            g = proc.gruppe
            medien = g.pfad in self._mit_medien
            seit, aktion = schritt(sichtbar, self._seit.get(tid), medien, g.gefroren, wirksam, jetzt, self.wartezeit,
                                   zuletzt)
            if seit is None:
                self._seit.pop(tid, None)
            else:
                self._seit[tid] = seit
            if aktion == "auftauen":
                grund = "Stromsparen wirkt nicht mehr" if not wirksam else \
                    "sichtbar" if sichtbar else "Ton, Mikrofon oder Kamera"
                aktionen.append((tid, proc, zuletzt, aktion, grund))
            elif aktion == "einfrieren":
                aktionen.append((tid, proc, zuletzt, aktion, jetzt - seit))
        lebend = set(k[0] for k in kandidaten)
        for tid in [t for t in self._seit if t not in lebend]:
            del self._seit[tid]
        if aktionen:
            self._anwenden(aktionen, jetzt)
        return wirksam

    def _anwenden(self, aktionen, jetzt):
        # Direkt vor dem Einfrieren noch einmal nachsehen: Ton kann seit der letzten Prüfung begonnen haben
        frieren = [a[1].gruppe for a in aktionen if a[3] == "einfrieren"]
        frisch = set(self.medien(frieren)) if frieren else set()
        with self.core.lock:
            # Unter dem Lock des Kerns neu nachsehen: Was inzwischen sichtbar war, geschlossen oder neu gestartet
            # wurde, bleibt, wie es ist (der Kern taut vor dem Zeigen selbst auf; der nächste Takt entscheidet neu).
            aktuell = dict((k[0], k[1:]) for k in self.core.einfrier_kandidaten())
            for tid, proc, zuletzt, aktion, x in aktionen:
                p, sichtbar, zuletzt_jetzt = aktuell.get(tid, (None, True, None))
                if p is not proc:
                    continue
                if aktion == "auftauen":
                    auftauen(proc, x)
                    continue
                if sichtbar or zuletzt_jetzt != zuletzt or getattr(proc, "stopping", False):
                    continue
                if proc.gruppe.pfad in frisch:
                    self._mit_medien.add(proc.gruppe.pfad)
                    self._seit[tid] = jetzt              # Ton eben erst begonnen: die Wartezeit beginnt neu
                    continue
                if proc.gruppe.einfrieren(True):
                    log.info("%s eingefroren (seit %d s nicht sichtbar)", getattr(proc, "key", tid), x)
