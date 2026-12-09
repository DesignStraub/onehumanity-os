"""Prozess einer Programm-Kachel (3i S4): flatpak run in einer eigenen cgroup unter "web".

- Start über cgexec.py wie eine Web-Kachel (fail-closed): erst in die cgroup web/<schlüssel>.<n>, dann flatpak run.
  Damit gilt die Netzsperre der Web-Kacheln (netguard: nur Internet, kein lokales Netz, DNS nur über den Werbeblocker;
  ohne Netz-Recht hat das Programm in seiner Sandbox ohnehin nur lo). Der Kern erkennt die Fenster des Programms an
  dieser cgroup (besitzt): Ihr Prozess ist ein Kind von bwrap, nicht flatpak run selbst.
- Umgebung: nur was flatpak und das Programm brauchen (umgebung): Laufzeit-Ordner /run/user/<uid> wie die Portale (das
  Dokument-Portal sucht die Instanz des Programms dort, PLAN.md 3i S3, Versuch 5), der Wayland-Socket der Sitzung als
  absoluter Pfad (wie bei cog, compositor_sway.client_env), der Session-Bus der Portale (flatpak gibt dem Programm
  davon nur einen Filter mit den Portalen) und die Sprache der Oberfläche.
- Grenzen (S5, grenzen): Speicher, CPU und Prozesse je Programm, in seiner cgroup gesetzt, bevor flatpak run startet.
  Ohne sie startet es nicht. Einfrieren und Drosseln wie bei Web-Kacheln (einfrieren.py); nach dem Drosseln gilt
  wieder die eigene CPU-Grenze (KachelGruppe.cpu_frei).
- Ende: stop() bittet nicht selbst (das macht der Kern über den Compositor), sondern taut auf, schickt nach polite
  Sekunden SIGTERM an jeden Prozess der cgroup und nach grace SIGKILL (cgroup.kill). Endet flatpak run, räumt _reap die
  cgroup weg (übrige Prozesse bekommen SIGKILL), schreibt ins Journal, ob das Programm an eine Grenze stieß, und
  meldet das Ende (on_exit).

Kein shell=True, Argumente immer als Liste; die Kennung ist geprüft (flathub.gueltige_kennung), bevor sie hierher kommt.
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import threading

from . import flathub, portale
from .cgroups import KachelGruppe
from .tiles import CGEXEC

log = logging.getLogger("onehumanity_os.programmkachel")

FLATPAK = "/usr/bin/flatpak"
# Nutzer-Installation von flatpak: Ihre Overrides gälten zusätzlich zu denen des Diensts (PLAN 3i S2). Dieser Ordner
# liegt unter dem des Diensts (root), in der Sitzung nur lesbar (ProtectSystem=strict); niemand legt ihn an.
FLATPAK_NUTZER = "/var/lib/onehumanity-os/programme/keine-nutzer-installation"
CGROUP_ROOT = "/sys/fs/cgroup"
SPRACHEN = {"de": "de_DE.UTF-8", "en": "en_US.UTF-8"}  # Sprache der Oberfläche -> LANG (flatpak lädt nur de und en)

# Grenzen je Programm (S5, PLAN.md 3i): gerechnet für einen Pi 5 mit 8 GB und 4 Kernen
MIB = 1024 * 1024
SPEICHER_MAX = 2048 * MIB       # memory.max: daran beendet der Kernel einen Prozess des Programms (kein memory.high)
SPEICHER_ANTEIL = 2             # ... aber nie mehr als die Hälfte des Arbeitsspeichers (kleine Geräte, die VM)
PROZESSE_MAX = 512              # pids.max: Prozesse und Threads zusammen
CPU_PERIODE = 100000            # µs, wie in cgroups.DROSSEL und FREI


def befehl(start):
    """Argumente für flatpak run (ohne das Trampolin) aus programme.start: {"kennung", "kommando", "args"}. Optionen
    für flatpak setzt nur dieser Code; aus der Desktop-Datei kommen nur der Befehl in der Sandbox und Argumente für das
    Programm, beide in programme.desktop_start geprüft. Reine Funktion."""
    kennung = start["kennung"]
    if not flathub.gueltige_kennung(kennung):
        raise ValueError("ungültige Kennung: %r" % (kennung,))
    args = [FLATPAK, "run"]
    if start.get("kommando"):
        args.append("--command=" + start["kommando"])
    return args + [kennung] + list(start.get("args") or [])


def umgebung(uid, home, wayland, sprache="de"):
    """Umgebung für flatpak run. wayland: absoluter Pfad des Sockets der Sitzung (/run/onehumanity-os/wayland-1, wie
    compositor_sway.client_env). Reine Funktion."""
    if not (isinstance(wayland, str) and os.path.isabs(wayland) and os.path.normpath(wayland) == wayland
            and portale.gueltiger_wayland_name(os.path.basename(wayland))):
        raise ValueError("ungültiger Wayland-Socket: %r" % (wayland,))
    return {
        "PATH": "/usr/bin:/bin",
        "HOME": home,
        "LANG": SPRACHEN.get(sprache, SPRACHEN["de"]),
        "XDG_RUNTIME_DIR": portale.laufzeit_ordner(uid),
        "XDG_SESSION_TYPE": "wayland",
        "WAYLAND_DISPLAY": wayland,
        "DBUS_SESSION_BUS_ADDRESS": portale.BUS,
        "FLATPAK_USER_DIR": FLATPAK_NUTZER,
    }


def grenzen(kerne, speicher):
    """Grenzen eines Programms (S5) als [(Datei, Wert)] für KachelGruppe.grenzen_setzen. kerne: CPU-Kerne des Geräts,
    speicher: Arbeitsspeicher in Byte (MemTotal). Reine Funktion.

    - memory.max: 2 GiB, höchstens die Hälfte des Speichers. Daran holt der Kernel erst Speicher zurück (Cache) und
      beendet dann einen Prozess des Programms. Kein memory.high: Ohne Swap bremst es ein wachsendes Programm nur, bis
      es praktisch steht, statt es zu beenden (VM 9.12., PLAN.md 3i S5).
    - memory.swap.max: 0. Seit das Gerät in komprimierten Arbeitsspeicher auslagert (zram, PLAN.md 3o), lagerte ein
      Programm an memory.max sonst aus, statt zu enden, und belegte mehr als seine 2 GiB.
    - pids.max: 512 Prozesse und Threads zusammen.
    - cpu.max: alle Kerne bis auf einen, mindestens einer: Einer bleibt immer für die Oberfläche frei.
    Speicher in ganzen MiB (ein Vielfaches jeder Seitengröße: der Kernel liest ihn so zurück, wie geschrieben)."""
    kerne, speicher = int(kerne), int(speicher)
    if kerne < 1 or speicher < 2 * MIB:
        raise ValueError("Gerät unbekannt: %r Kerne, %r Byte" % (kerne, speicher))
    return [("memory.max", str(min(SPEICHER_MAX, speicher // SPEICHER_ANTEIL) // MIB * MIB)),
            ("memory.swap.max", "0"),
            ("pids.max", str(PROZESSE_MAX)),
            ("cpu.max", "%d %d" % (max(1, kerne - 1) * CPU_PERIODE, CPU_PERIODE))]


def geraet(meminfo="/proc/meminfo"):
    """(Kerne, Arbeitsspeicher in Byte) für grenzen(): die Kerne, auf denen der Daemon laufen darf (wie nproc), und
    MemTotal. OSError oder ValueError, wenn das nicht lesbar ist (dann gibt es keine Programme)."""
    try:
        kerne = len(os.sched_getaffinity(0))
    except AttributeError:              # macOS (Tests auf dem Host)
        kerne = os.cpu_count() or 1
    with open(meminfo) as f:
        for zeile in f:
            teile = zeile.split()
            if len(teile) == 3 and teile[0] == "MemTotal:" and teile[2] == "kB":
                return kerne, int(teile[1]) * 1024
    raise ValueError("MemTotal fehlt in %s" % meminfo)


def an_grenzen(pfad):
    """Wie oft stieß das Programm an seine Grenzen? -> {"speicher": memory.events oom_kill, "prozesse": pids.events
    max}; fehlt eine Datei, fehlt ihr Wert. Für das Journal beim Ende."""
    erg = {}
    for datei, felder in (("memory.events", (("oom_kill", "speicher"),)), ("pids.events", (("max", "prozesse"),))):
        try:
            with open(os.path.join(pfad, datei)) as f:
                werte = dict(z.split(None, 1) for z in f if len(z.split()) == 2)
        except OSError:
            continue
        for feld, name in felder:
            try:
                erg[name] = int(werte[feld])
            except (KeyError, ValueError):
                pass
    return erg


def cgroup_von(pid, proc="/proc"):
    """cgroup-Pfad (v2) eines Prozesses, absolut unter CGROUP_ROOT; None, wenn er nicht (mehr) lesbar ist."""
    try:
        with open(os.path.join(proc, str(int(pid)), "cgroup")) as f:
            for zeile in f:
                if zeile.startswith("0::"):
                    return CGROUP_ROOT + zeile[3:].strip()
    except (OSError, ValueError):
        return None
    return None


class ProgrammProzess:
    """flatpak run <kennung> in der cgroup web/<key>.<n>. Schnittstelle wie tiles.WebviewProcess, soweit der Kern sie
    braucht (pid, proc, start, stop, warten, stopping, gruppe), dazu besitzt(pid)."""

    def __init__(self, key, start, web_dir, on_exit, wayland, log_ordner, grenzen, uid=None, home=None, sprache="de",
                 proc_root="/proc"):
        """start: aus programme.start; wayland: Funktion -> absoluter Pfad des Wayland-Sockets (beim Start gelesen);
        grenzen: aus grenzen() (Pflicht: ohne Grenzen kein Programm)."""
        if not grenzen:
            raise ValueError("ohne Grenzen startet kein Programm")
        self.key = key
        self.grenzen = list(grenzen)
        self.start_info = dict(start)
        self.kennung = start["kennung"]
        self.web_dir = web_dir
        self.on_exit = on_exit
        self.wayland = wayland
        self.log_ordner = log_ordner
        self.uid = os.getuid() if uid is None else uid
        self.home = home or os.path.expanduser("~")
        self.sprache = sprache
        self.proc_root = proc_root
        self.proc = None
        self.gruppe = None
        self.stopping = False
        self.startgroesse = None     # setzt der Kern (für cog); ein Programm wählt seine Größe über Wayland
        self._ende = threading.Event()

    @property
    def pid(self):
        return self.proc.pid if self.proc is not None else None

    def start(self):
        args = befehl(self.start_info)
        env = umgebung(self.uid, self.home, self.wayland(), self.sprache)
        os.makedirs(self.log_ordner, mode=0o700, exist_ok=True)
        log_datei = open(os.path.join(self.log_ordner, self.key + ".log"), "ab")
        try:
            # Eigene cgroup (wie eine Web-Kachel): cgexec.py tritt ein, erst dann startet flatpak (fail-closed)
            self.gruppe = KachelGruppe(self.web_dir, self.key)
            self.gruppe.anlegen()
            self.gruppe.grenzen_setzen(self.grenzen)       # S5: vor dem ersten Prozess; scheitert das, kein Start
            self.proc = subprocess.Popen(
                [sys.executable, "-E", "-s", "-B", CGEXEC, self.gruppe.pfad] + args,
                env=env, cwd=self.home, stdin=subprocess.DEVNULL, stdout=log_datei, stderr=log_datei,
                close_fds=True, start_new_session=True)
        except BaseException:
            if self.gruppe is not None:
                self.gruppe.entfernen(warten=0.0)
            raise
        finally:
            log_datei.close()
        log.info("Programm %s gestartet (PID %s, cgroup %s, Grenzen %s)", self.kennung, self.proc.pid,
                 os.path.basename(self.gruppe.pfad), ", ".join("%s %s" % g for g in self.grenzen))
        threading.Thread(target=self._reap, name="reap-%s" % self.key, daemon=True).start()

    def besitzt(self, pid):
        """Liegt der Prozess in der cgroup dieses Programms (oder darunter)?"""
        if self.gruppe is None:
            return False
        pfad = cgroup_von(pid, self.proc_root)
        return pfad is not None and (pfad == self.gruppe.pfad or pfad.startswith(self.gruppe.pfad + "/"))

    def _reap(self):
        code = self.proc.wait()
        # flatpak run ist zu Ende: übrige Prozesse des Programms (falls einer bwrap überlebt) bekommen SIGKILL
        self.gruppe.leer_warten(3.0)
        self._grenzen_melden()
        self.gruppe.entfernen(warten=0.0)
        self._ende.set()
        log.info("Programm %s beendet (Code %s)", self.kennung, code)
        if self.on_exit is not None:
            self.on_exit(self)

    def _grenzen_melden(self):
        """Ins Journal, ob das Programm an seine Grenzen stieß (S5), bevor seine cgroup weg ist."""
        n = an_grenzen(self.gruppe.pfad)
        grenze = dict(self.grenzen)
        if n.get("speicher"):
            log.warning("Programm %s an der Speichergrenze (memory.max %s): der Kernel beendete %d Prozess(e)",
                        self.kennung, grenze.get("memory.max"), n["speicher"])
        if n.get("prozesse"):
            log.warning("Programm %s an der Prozessgrenze (pids.max %s): %d-mal kein neuer Prozess oder Thread",
                        self.kennung, grenze.get("pids.max"), n["prozesse"])

    def _auftauen(self):
        """Eingefroren käme weder die Bitte zu schließen noch SIGTERM an; gedrosselt soll es sich zügig beenden."""
        if self.gruppe is not None and self.gruppe.gefroren:
            self.gruppe.einfrieren(False)
        if self.gruppe is not None and self.gruppe.gedrosselt:
            self.gruppe.drosseln(False)

    def _alle(self, sig):
        for pid in self.gruppe.pids() if self.gruppe is not None else ():
            try:
                os.kill(pid, sig)
            except OSError:
                pass

    def stop(self, polite=0.0, grace=3.0):
        """Beendet das Programm. Nicht blockierend: nach polite Sekunden SIGTERM an alle Prozesse der cgroup, nach
        grace SIGKILL an alle (cgroup.kill)."""
        self.stopping = True
        if self.proc is None:
            return
        self._auftauen()
        threading.Thread(target=self._beenden, args=(polite, grace), name="stop-%s" % self.key, daemon=True).start()

    def _beenden(self, polite, grace):
        if self._ende.wait(polite):
            return
        self._auftauen()                       # falls der Takt inzwischen noch eingefroren hat
        self._alle(signal.SIGTERM)
        if self._ende.wait(grace):
            return
        log.warning("Programm %s endet nicht nach SIGTERM: SIGKILL", self.kennung)
        self.gruppe.toeten()

    def warten(self, timeout):
        return self._ende.wait(timeout)
