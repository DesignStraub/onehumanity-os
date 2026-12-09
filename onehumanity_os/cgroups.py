"""cgroups der Sitzung (Stromsparen S2): Daemon und Oberfläche in "kern", jede Web-Kachel in einer eigenen cgroup.

Aufbau in der delegierten cgroup des Dienstes (Unit mit Delegate=yes, gehört dem Benutzer one):
  <dienst>/kern          Daemon, Sway, Leiste, Suche, System-Ebene und System-Kacheln: nie eingefroren, nie gedrosselt
  <dienst>/web           legt netguard als root vor dem Start an; hier greift die Netzsperre (nft prüft Ebene 3)
  <dienst>/web/<kachel>  eine je Web-Kachel (auch App-Kacheln); cgexec.py tritt ein, bevor cog startet (fail-closed)

Der Daemon zieht beim Start selbst nach "kern". DelegateSubgroup= in der Unit ginge auch, aber die Units gehören zu
keiner OS-Version: Eine ältere Version nach einem Rücksprung (Updater U3) erwartet den Daemon direkt in der cgroup
des Dienstes. systemd legt diese cgroup bei jedem Start neu an, auch beim Neustart nach einem Absturz (in der VM
geprüft). Was der Daemon hier einrichtet, bleibt also nicht für eine ältere Version stehen.

cgroup v2 gibt Regler nur aus cgroups ohne eigene Prozesse an die Kinder weiter. Deshalb erst umziehen, dann den
cpu-Regler an "kern", "web" und die Kacheln weitergeben (cpu.max je Kachel für das Drosseln). Fehlt der Regler,
läuft alles weiter, nur ohne Drosseln. Dazu kommen (3i S5) die Regler für Speicher und Prozesse: Mit ihnen setzt
programmkachel.py die Grenzen eines Desktop-Programms. Fehlen sie, startet kein Programm (es gäbe keine Grenzen).

Nur Dateien unter /sys/fs/cgroup lesen und schreiben, keine Befehle.
"""
from __future__ import annotations

import itertools
import logging
import os
import re
import time

log = logging.getLogger("onehumanity_os.cgroups")

KERN = "kern"
REGLER = "cpu"
GRENZ_REGLER = ("memory", "pids")     # 3i S5: Grenzen der Programm-Kacheln (memory.max, pids.max …)
# Stromsparen S4: eine gedrosselte Kachel bekommt höchstens 25 ms CPU-Zeit je 100 ms, alle ihre Prozesse zusammen
# (also höchstens ein Viertel eines Kerns); FREI hebt die Grenze wieder auf.
DROSSEL = "25000 100000"
FREI = "max 100000"
# Name der cgroup einer Kachel: Schlüssel des Prozesses und eine laufende Nummer. Jeder Start bekommt eine neue
# cgroup; die alte darf noch aufgeräumt werden, während die neue schon läuft.
_NAME_RE = re.compile(r"^tile-[A-Za-z0-9_-]{1,100}\.[0-9]{1,12}$")
_nummer = itertools.count(1)


def _schreiben(pfad, text):
    with open(pfad, "w") as f:
        f.write(text)


def einrichten(dienst_dir, web_dir, pid=None):
    """Zieht den Daemon nach kern und gibt die Regler weiter. -> {"kern": bool, "regler": bool, "grenzen": bool}

    regler: cpu (Drosseln); grenzen: Speicher und Prozesse (Grenzen der Programme, 3i S5). Je ein eigener Schritt:
    Lehnt der Kernel einen Regler ab, nimmt er die ganze Zeile nicht an. Die Netzsperre hängt an keinem der Schritte
    (sie prüft nur "web"). Fehler werden geloggt, und der Start geht weiter: ohne cpu-Regler gibt es kein Drosseln,
    ohne die anderen keine Desktop-Programme."""
    erg = {"kern": False, "regler": False, "grenzen": False}
    kern = os.path.join(dienst_dir, KERN)
    try:
        try:
            os.mkdir(kern, 0o755)
        except FileExistsError:
            pass
        _schreiben(os.path.join(kern, "cgroup.procs"), str(pid or os.getpid()))
        erg["kern"] = True
    except OSError as e:
        log.warning("Daemon nicht nach %s umgezogen: %s – ohne Drosseln und ohne Desktop-Programme", kern, e)
        return erg
    try:
        for d in (dienst_dir, web_dir):
            _schreiben(os.path.join(d, "cgroup.subtree_control"), "+" + REGLER)
        erg["regler"] = True
    except OSError as e:
        log.warning("cpu-Regler nicht an die Kacheln weitergegeben: %s – ohne Drosseln", e)
    try:
        for d in (dienst_dir, web_dir):
            _schreiben(os.path.join(d, "cgroup.subtree_control"), " ".join("+" + r for r in GRENZ_REGLER))
        erg["grenzen"] = True
    except OSError as e:
        log.warning("Regler für Speicher und Prozesse nicht weitergegeben: %s – keine Desktop-Programme", e)
    return erg


class KachelGruppe:
    """cgroup einer Web-Kachel: web/<schlüssel>.<nummer>. Anlegen vor dem Start, entfernen nach dem Ende."""

    def __init__(self, web_dir, key):
        name = "%s.%d" % (key, next(_nummer))
        if not _NAME_RE.match(name):
            raise ValueError("ungültiger Name für die cgroup einer Kachel: %r" % name)
        self.pfad = os.path.join(web_dir, name)
        self.gefroren = False         # zuletzt geschrieben: cgroup.freeze = 1 (Stromsparen S3, einfrieren.py)
        self.gedrosselt = False       # zuletzt geschrieben: cpu.max = DROSSEL (Stromsparen S4, einfrieren.py)
        self.cpu_frei = FREI          # cpu.max ohne Drosseln; bei einem Programm seine Grenze (grenzen_setzen, 3i S5)

    def anlegen(self):
        try:
            os.mkdir(self.pfad, 0o755)
        except FileExistsError:
            # Rest eines früheren Laufs (eigentlich räumt systemd beim Neustart alles weg): erst leeren
            if not self.entfernen(warten=0.0):
                raise
            os.mkdir(self.pfad, 0o755)

    def bevoelkert(self):
        """True, solange ein Prozess der Kachel lebt (cgroup.events: populated 1). Ohne cgroup: False."""
        try:
            with open(os.path.join(self.pfad, "cgroup.events")) as f:
                for zeile in f:
                    k, _, v = zeile.partition(" ")
                    if k == "populated":
                        return v.strip() != "0"
        except FileNotFoundError:
            return False
        return True                         # unbekanntes Format: lieber als bevölkert behandeln

    def leer_warten(self, timeout, takt=0.05):
        """Wartet höchstens timeout Sekunden, bis kein Prozess der Kachel mehr lebt. -> True, wenn leer."""
        ende = time.monotonic() + timeout
        while self.bevoelkert():
            if time.monotonic() >= ende:
                return False
            time.sleep(takt)
        return True

    def pids(self):
        """Prozesse der Kachel (cgroup.procs). Ohne cgroup: []."""
        try:
            with open(os.path.join(self.pfad, "cgroup.procs")) as f:
                return [int(x) for x in f.read().split()]
        except (OSError, ValueError):
            return []

    def einfrieren(self, an):
        """cgroup.freeze = 1 hält alle Prozesse der Kachel an, 0 lässt sie weiterlaufen (Stromsparen S3).
        Der Kernel friert im Hintergrund ein (cgroup.events: frozen 1, sobald alle stehen); SIGKILL und cgroup.kill
        wirken auch auf eingefrorene Prozesse. -> True, wenn geschrieben."""
        try:
            _schreiben(os.path.join(self.pfad, "cgroup.freeze"), "1" if an else "0")
        except FileNotFoundError:
            return False                    # Kachel schon beendet
        except OSError as e:
            log.warning("cgroup.freeze für %s: %s", self.pfad, e)
            return False
        self.gefroren = bool(an)
        return True

    def grenzen_setzen(self, grenzen):
        """Schreibt Grenzen [(Datei, Wert)] in die angelegte cgroup, bevor ein Prozess eintritt (Programme, 3i S5,
        programmkachel.grenzen). Fehler gehen an den Aufrufer: Ohne Grenzen startet das Programm nicht. Die Grenze in
        cpu.max gilt danach auch, wenn das Drosseln endet (cpu_frei)."""
        for datei, wert in grenzen:
            _schreiben(os.path.join(self.pfad, datei), wert)
            if datei == "cpu.max":
                self.cpu_frei = wert

    def drosseln(self, an):
        """cpu.max = DROSSEL (an) oder cpu_frei (aus: FREI, bei einem Programm seine Grenze) für alle Prozesse der
        Kachel zusammen (Stromsparen S4). Ohne cpu-Regler (einrichten) fehlt die Datei: dann wird nie gedrosselt.
        -> True, wenn geschrieben."""
        try:
            _schreiben(os.path.join(self.pfad, "cpu.max"), DROSSEL if an else self.cpu_frei)
        except FileNotFoundError:
            return False                    # Kachel schon beendet oder kein cpu-Regler
        except OSError as e:
            log.warning("cpu.max für %s: %s", self.pfad, e)
            return False
        self.gedrosselt = bool(an)
        return True

    def toeten(self):
        """SIGKILL an jeden Prozess der Kachel (cgroup.kill), auch an die in eigener Sitzung (WebKit über bwrap)."""
        try:
            _schreiben(os.path.join(self.pfad, "cgroup.kill"), "1")
        except FileNotFoundError:
            pass
        except OSError as e:
            log.warning("cgroup.kill für %s: %s", self.pfad, e)

    def entfernen(self, warten=3.0):
        """Nach dem Ende des Hauptprozesses: warten, bis kein Prozess der Kachel mehr lebt (sonst cgroup.kill), dann
        die cgroup löschen. -> True, wenn sie weg ist."""
        if not self.leer_warten(warten):
            self.toeten()
            self.leer_warten(2.0)
        try:
            os.rmdir(self.pfad)
        except FileNotFoundError:
            pass
        except OSError as e:
            log.warning("cgroup %s nicht entfernt: %s", self.pfad, e)
            return False
        return True
