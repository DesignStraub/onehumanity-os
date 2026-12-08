"""Programm-Dienst (3i, Sandbox-Runner): das Wenige an Desktop-Programmen (Flatpak), das root braucht.

- Läuft als root und nur bei Bedarf: systemd startet ihn über onehumanity-os-programme.socket (Socket root:one 0660),
  er endet nach LEERLAUF_S ohne Anfrage, wenn kein Vorgang läuft. Jede Verbindung prüft zusätzlich SO_PEERCRED: nur
  die UID des Oberflächen-Benutzers (one), also der Daemon.
- Protokoll wie beim Einstellungs-Dienst: eine JSON-Zeile hin ({"befehl": NAME, "args": {...}}), eine zurück. Nur
  feste Befehle, jeder Wert geprüft, Prozesse nur mit Argumentlisten (nie Shell).
- Einschalten und Ausschalten dauern (apt): Sie laufen im Hintergrund, "status" meldet Schritt und Ergebnis. Immer nur
  ein Vorgang zugleich.
- Netz nur zum DNS-Resolver und zu deb.debian.org, Port 443 (netguard programme, ExecStartPre). Flathub kommt mit S2.
- Arbeitet nie in den Dateien von one (ProtectHome): Daten der Programme in ~/.var/app räumt der Daemon.

Einschalten:
  1. merken, was schon da ist: Pakete, Nutzer _flatpak, Ordner /var/lib/flatpak (zustand.json, vor apt)
  2. apt-get update, dann apt-get install --no-install-recommends PAKETE (8.12. in der VM: 92 Pakete, 134 MiB mehr auf der Platte)
  3. die neuen Pakete merken, damit Ausschalten genau diese wieder entfernt
  4. Flathub einrichten aus flathub.repo_datei() (fester Schlüssel im OS-Paket, ohne Netz)
  5. globale Sperren für alle Programme (flatpak override --system, GLOBAL; Syntax in 1.16.6 geprüft)
  6. erst dann "an"
Ausschalten (auch_programme):
  1. sofort "aus" (ab jetzt lehnt der Dienst installieren und entfernen ab, der Daemon jeden programm.*-Befehl)
  2. auch_programme: alle Programme und Laufzeiten deinstallieren und /var/lib/flatpak löschen; sonst bleiben sie
     liegen und sind nach dem nächsten Einschalten wieder da
  3. genau die beim Einschalten neuen Pakete entfernen, soweit kein anderes Paket sie braucht (Depends; Empfehlungen
     zählen nicht: ohne diese Pakete lief das System vorher auch). Vor jedem Entfernen ein Probelauf: Will apt mehr
     entfernen als diese, bricht der Dienst ab.
  4. Nutzer und Gruppe _flatpak löschen, wenn sie erst beim Einschalten kamen (sysusers.d von flatpak; beim Entfernen
     des Pakets bleiben sie sonst stehen, 8.12. in der VM gesehen)

apt läuft hier mit dem ganzen System wie apt-daily-upgrade: Die Unit hat darum keine Kernel-Schutzschalter. Mit
ProtectKernelModules sah update-initramfs (ausgelöst von fuse3) keine Module und schrieb in der VM still eine
initramfs ohne Module, obwohl apt 0 meldete (8.12.) – das Gerät wäre nicht mehr gestartet.
"""
from __future__ import annotations

import grp
import json
import logging
import os
import pwd
import re
import shutil
import signal
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time

from . import flathub

log = logging.getLogger("onehumanity_os.programme_dienst")

SOCKET = "/run/onehumanity-os-programme/dienst.sock"
ZUSTAND_ORDNER = "/var/lib/onehumanity-os/programme"     # StateDirectory der Unit, root 0755
ZUSTAND = "zustand.json"
# Liegt diese Marke im Zustands-Ordner, hat das Einschalten /var/lib/flatpak angelegt: Nur dann löscht „Ausschalten,
# Programme auch löschen“ den ganzen Ordner (auch nach einem Ausschalten, das die Programme behalten hat).
ORDNER_MARKE = "flatpak-ordner-von-uns"
FLATPAK_ORDNER = "/var/lib/flatpak"
PAKETE = ("flatpak", "xdg-desktop-portal", "xdg-desktop-portal-gtk")
NUTZER = "_flatpak"
APT_GET = "/usr/bin/apt-get"
DPKG_QUERY = "/usr/bin/dpkg-query"
DPKG = "/usr/bin/dpkg"
FLATPAK = "/usr/bin/flatpak"
USERDEL = "/usr/sbin/userdel"
GROUPDEL = "/usr/sbin/groupdel"
MAX_ZEILE = 4096
LEERLAUF_S = 300            # ohne Anfrage und ohne Vorgang: Dienst endet, der Socket startet ihn bei Bedarf neu
# Schritte eines Vorgangs (status.schritt): feste Wörter, die Einstellungs-Kachel übersetzt sie; das Journal nennt sie so
SCHRITTE = {"paketlisten": "Paketlisten laden", "pakete": "Pakete installieren", "flathub": "Flathub einrichten",
            "rechte": "Rechte sperren", "programme_entfernen": "Programme entfernen",
            "pakete_entfernen": "Pakete entfernen", "nutzer_entfernen": "Nutzer %s löschen" % NUTZER}
# apt wartet bis zu 5 min auf die Sperre von dpkg (etwa, wenn gerade apt-daily-upgrade läuft); geladene Pakete
# bleiben nicht im Cache liegen (sonst gut 150 MB in /var/cache/apt/archives). Konfigurationsdateien: nie fragen.
APT_OPTIONEN = ("-y", "-q", "-o", "DPkg::Lock::Timeout=300", "-o", "APT::Keep-Downloaded-Packages=false",
                "-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold")
APT_UPDATE_VERSUCHE = 10    # apt-get update wartet nicht auf die Sperre der Paketlisten: dann nochmal
APT_UPDATE_PAUSE = 15
ZEIT_UPDATE = 600
ZEIT_INSTALL = 1800         # Sekunden: langsames Netz, Pi
ZEIT_ENTFERNEN = 900
ZEIT_FLATPAK = 120
# Globale Sperren für alle Programme, gleich welche Rechte sie anfordern (Auftrag 3i, Punkt 3). Werte und Syntax mit
# flatpak 1.16.6 in der VM geprüft (8.12.; ergibt overrides/global unten). Wayland bleibt, wenn ein Programm es
# anfordert; GPU (dri) bekommen alle, auch eins, das "all" wollte. "host:reset" verwirft zusätzlich jeden Ordner, den
# ein Programm selbst anfordert (etwa xdg-download), nicht nur host und home (flatpak-override(1)); ob das wirkt,
# prüft S2 mit einem echten Programm. D-Bus-Namen lassen sich nicht global sperren: Das macht S2 je Programm.
GLOBAL = ("--unshare=network", "--unshare=ipc",
          "--nosocket=x11", "--nosocket=fallback-x11", "--nosocket=pulseaudio", "--nosocket=session-bus",
          "--nosocket=system-bus", "--nosocket=ssh-auth", "--nosocket=pcsc", "--nosocket=cups",
          "--nosocket=gpg-agent", "--nosocket=inherit-wayland-socket",
          "--nodevice=all", "--nodevice=kvm", "--nodevice=shm", "--nodevice=input", "--nodevice=usb", "--device=dri",
          "--disallow=devel", "--disallow=multiarch", "--disallow=bluetooth", "--disallow=canbus",
          "--nofilesystem=host:reset", "--nofilesystem=host-os", "--nofilesystem=host-etc", "--nofilesystem=home")
# So steht es danach in /var/lib/flatpak/overrides/global (8.12. in der VM gelesen); einschalten prüft es nach.
GLOBAL_DATEI = {
    "shared": "!network;!ipc;",
    "sockets": "!x11;!pulseaudio;!session-bus;!system-bus;!fallback-x11;!ssh-auth;!pcsc;!cups;!gpg-agent;"
               "!inherit-wayland-socket;",
    "devices": "dri;!all;!kvm;!shm;!input;!usb;",
    "features": "!devel;!multiarch;!bluetooth;!canbus;",
    "filesystems": "!host:reset;!host-etc;!host-os;!home;!host;",
}

_NAME = re.compile(r"[a-z0-9][a-z0-9+.-]{0,99}", re.ASCII)          # Debian-Paketname (Policy 5.6.1)
_APT_ENTFERNT = re.compile(r"^(?:Purg|Remv) ([a-z0-9][a-z0-9+.-]*)(?::[a-z0-9]+)? ", re.M)


class Fehler(Exception):
    def __init__(self, code, meldung):
        Exception.__init__(self, meldung)
        self.code, self.meldung = code, meldung


def _run(args, timeout):
    """Prozess mit Argumentliste (nie Shell), ohne Eingabe. -> (Code, Ausgabe)."""
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C", "DEBIAN_FRONTEND": "noninteractive"}
    p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=timeout, env=env, close_fds=True)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def kurz(text, laenge=200):
    """Die aussagekräftigste Zeile einer Ausgabe von apt oder flatpak: die letzte mit "E:" oder "error:", sonst die
    letzte nicht leere. Reine Funktion."""
    zeilen = [z.strip() for z in (text or "").splitlines() if z.strip()]
    fehler = [z for z in zeilen if z.startswith(("E:", "error:", "Error:"))]
    z = (fehler or zeilen or ["ohne Meldung"])[-1]
    return z[:laenge]


def vorhandene_pakete(text):
    """Ausgabe von dpkg-query -W -f '${db:Status-Abbrev}\\t${Package}\\n' -> Menge der Pakete, die auf dem System sind
    (auch halb installiert; nicht: nur Konfiguration übrig "c", nicht installiert "n"). Reine Funktion."""
    namen = set()
    for zeile in text.splitlines():
        status, _, name = zeile.partition("\t")
        if len(status) >= 2 and status[1] not in "nc" and _NAME.fullmatch(name.strip()):
            namen.add(name.strip())
    return namen


def entfernte_pakete(text):
    """Probelauf (apt-get -s purge/autoremove) -> Menge der Pakete, die apt entfernen würde. Reine Funktion."""
    return set(_APT_ENTFERNT.findall(text or ""))


def _menge(wert):
    return frozenset(t for t in (wert or "").split(";") if t)


def sperren_wie_erwartet(werte):
    """True, wenn die globalen Sperren (overrides_lesen) genau GLOBAL_DATEI sind – je Schlüssel als Menge, ohne
    weitere Schlüssel. Reine Funktion."""
    return (set(werte) == set(GLOBAL_DATEI)
            and all(_menge(werte[k]) == _menge(v) for k, v in GLOBAL_DATEI.items()))


def overrides_lesen(text):
    """Inhalt einer Datei aus /var/lib/flatpak/overrides -> {Schlüssel: Wert} aus [Context]. Reine Funktion."""
    werte, im_context = {}, False
    for zeile in (text or "").splitlines():
        zeile = zeile.strip()
        if zeile.startswith("["):
            im_context = zeile == "[Context]"
        elif im_context and "=" in zeile:
            k, _, v = zeile.partition("=")
            werte[k.strip()] = v.strip()
    return werte


class System:
    """Alles, was dieser Dienst am System tut, an einer Stelle (für die Tests austauschbar)."""

    def __init__(self, run=_run, flatpak_ordner=FLATPAK_ORDNER, schlafen=time.sleep):
        self.run = run
        self.flatpak_ordner = flatpak_ordner
        self.schlafen = schlafen

    # Pakete (apt, dpkg)
    def pakete(self):
        code, aus = self.run([DPKG_QUERY, "-W", "-f", "${db:Status-Abbrev}\t${Package}\n"], 60)
        if code != 0:
            raise Fehler("failed", "Paketliste nicht lesbar: %s" % kurz(aus))
        return vorhandene_pakete(aus)

    def apt_update(self):
        for versuch in range(APT_UPDATE_VERSUCHE):
            code, aus = self.run([APT_GET, "update", "-q"], ZEIT_UPDATE)
            if code == 0:
                return
            if "Could not get lock" not in aus or versuch == APT_UPDATE_VERSUCHE - 1:
                raise Fehler("failed", "Paketlisten nicht geladen: %s" % kurz(aus))
            log.info("Paketlisten gesperrt (apt läuft gerade), neuer Versuch in %d s", APT_UPDATE_PAUSE)
            self.schlafen(APT_UPDATE_PAUSE)

    def apt_installieren(self, namen):
        args = [APT_GET, "install", "--no-install-recommends"] + list(APT_OPTIONEN) + list(namen)
        code, aus = self.run(args, ZEIT_INSTALL)
        if code != 0 and "dpkg --configure -a" in aus:
            # Ein früherer Lauf (auch apt-daily-upgrade) wurde unterbrochen, etwa vom Ausschalten des Geräts
            log.warning("dpkg war unterbrochen: dpkg --configure -a, dann noch einmal")
            self.run([DPKG, "--configure", "-a", "--force-confdef", "--force-confold"], ZEIT_INSTALL)
            code, aus = self.run(args, ZEIT_INSTALL)
        if code != 0:
            raise Fehler("failed", "Pakete nicht installiert: %s" % kurz(aus))

    def apt_probe_entfernen(self, namen):
        code, aus = self.run([APT_GET, "-s", "purge"] + list(namen), 120)
        if code != 0:
            raise Fehler("failed", "Probelauf zum Entfernen gescheitert: %s" % kurz(aus))
        return entfernte_pakete(aus)

    def apt_probe_autoremove(self):
        """Was apt als nicht mehr gebraucht entfernen würde – nur nach harten Abhängigkeiten (Depends, Pre-Depends).
        Sonst hält apt auch, was ein anderes Paket nur empfiehlt oder vorschlägt: 8.12. in der VM blieben so 22 der
        92 Pakete stehen (gnupg, fuse3, gstreamer-Plugins …), obwohl das System vor dem Einschalten ohne sie lief."""
        code, aus = self.run([APT_GET, "-s", "autoremove", "--purge",
                              "-o", "APT::AutoRemove::RecommendsImportant=false",
                              "-o", "APT::AutoRemove::SuggestsImportant=false"], 120)
        if code != 0:
            raise Fehler("failed", "Probelauf zum Aufräumen gescheitert: %s" % kurz(aus))
        return entfernte_pakete(aus)

    def apt_entfernen(self, namen):
        code, aus = self.run([APT_GET, "purge"] + list(APT_OPTIONEN) + list(namen), ZEIT_ENTFERNEN)
        if code != 0:
            raise Fehler("failed", "Pakete nicht entfernt: %s" % kurz(aus))

    # Nutzer
    def nutzer_da(self):
        try:
            pwd.getpwnam(NUTZER)
            return True
        except KeyError:
            return False

    def gruppe_da(self):
        try:
            grp.getgrnam(NUTZER)
            return True
        except KeyError:
            return False

    def nutzer_loeschen(self):
        if self.nutzer_da():
            code, aus = self.run([USERDEL, NUTZER], 60)
            if code != 0:
                raise Fehler("failed", "Nutzer %s nicht gelöscht: %s" % (NUTZER, kurz(aus)))
        if self.gruppe_da():
            code, aus = self.run([GROUPDEL, NUTZER], 60)
            if code != 0:
                raise Fehler("failed", "Gruppe %s nicht gelöscht: %s" % (NUTZER, kurz(aus)))

    # Flatpak
    def flatpak_ordner_da(self):
        return os.path.isdir(self.flatpak_ordner)

    def flatpak_da(self):
        return os.path.exists(FLATPAK)

    def flathub_einrichten(self):
        """Flathub aus der festen Datei (kein Netz). Schon da: bleibt, wie es ist (nur root schreibt dort)."""
        ordner = tempfile.mkdtemp(prefix="flathub-")         # PrivateTmp: nur dieser Dienst sieht /tmp
        try:
            pfad = os.path.join(ordner, "flathub.flatpakrepo")
            with open(pfad, "wb") as f:
                f.write(flathub.repo_datei())
            code, aus = self.run([FLATPAK, "remote-add", "--system", "--if-not-exists", flathub.NAME, pfad],
                                 ZEIT_FLATPAK)
        finally:
            shutil.rmtree(ordner, ignore_errors=True)
        if code != 0:
            raise Fehler("failed", "Flathub nicht eingerichtet: %s" % kurz(aus))
        code, aus = self.run([FLATPAK, "remotes", "--system", "--columns=name,url"], ZEIT_FLATPAK)
        quellen = [z.split() for z in aus.splitlines() if z.strip()]
        if code != 0 or [flathub.NAME, flathub.URL] not in quellen:
            raise Fehler("failed", "Flathub fehlt nach dem Einrichten")

    def sperren(self):
        """Globale Sperren setzen und nachlesen (die Datei schreibt flatpak, root 0644). Vorher zurücksetzen: Danach
        gilt global genau GLOBAL, nichts von früher."""
        for args in ([FLATPAK, "override", "--system", "--reset"], [FLATPAK, "override", "--system"] + list(GLOBAL)):
            code, aus = self.run(args, ZEIT_FLATPAK)
            if code != 0:
                raise Fehler("failed", "Sperren nicht gesetzt: %s" % kurz(aus))
        try:
            with open(os.path.join(self.flatpak_ordner, "overrides", "global"), encoding="utf-8") as f:
                da = overrides_lesen(f.read())
        except OSError:
            da = {}
        if not sperren_wie_erwartet(da):
            raise Fehler("failed", "Sperren nicht wie erwartet gesetzt")

    def programme(self):
        """Kennungen der installierten Programme (ohne Laufzeiten); ohne flatpak: keine."""
        if not self.flatpak_da():
            return []
        code, aus = self.run([FLATPAK, "list", "--system", "--app", "--columns=application"], ZEIT_FLATPAK)
        if code != 0:
            raise Fehler("failed", "Programme nicht lesbar: %s" % kurz(aus))
        return sorted(z.strip() for z in aus.splitlines() if flathub.gueltige_kennung(z.strip()))

    def installiert(self):
        """Alles, was flatpak systemweit installiert hat (Programme und Laufzeiten), als Refs; ohne flatpak: nichts."""
        if not self.flatpak_da():
            return []
        code, aus = self.run([FLATPAK, "list", "--system", "--columns=ref"], ZEIT_FLATPAK)
        if code != 0:
            raise Fehler("failed", "Installierte Programme nicht lesbar: %s" % kurz(aus))
        return [z.strip() for z in aus.splitlines() if z.strip().count("/") == 3]

    def alle_programme_entfernen(self):
        if self.installiert():
            code, aus = self.run([FLATPAK, "uninstall", "--system", "--all", "--noninteractive", "-y"], ZEIT_ENTFERNEN)
            if code != 0:
                raise Fehler("failed", "Programme nicht entfernt: %s" % kurz(aus))

    def flatpak_ordner_loeschen(self):
        if os.path.lexists(self.flatpak_ordner):
            shutil.rmtree(self.flatpak_ordner)         # folgt keinem Link (rmtree mit Schutz vor Link-Angriffen)


class Dienst:
    def __init__(self, system=None, zustand_ordner=ZUSTAND_ORDNER):
        self.system = system or System()
        self.zustand_pfad = os.path.join(zustand_ordner, ZUSTAND)
        self.ordner_marke = os.path.join(zustand_ordner, ORDNER_MARKE)
        self._lock = threading.Lock()          # schützt _vorgang, _schritt, _fehler
        self._vorgang = None                   # "einschalten" | "ausschalten" | None
        self._thread = None
        self._schritt = None
        self._fehler = None
        self.letzte_anfrage = time.monotonic()
        self.befehle = {
            "status": ((), lambda d: self.status()),
            "einschalten": ((), lambda d: self.einschalten()),
            "ausschalten": (("auch_programme",), lambda d: self.ausschalten(d.get("auch_programme"))),
            "installieren": (("kennung",), lambda d: self.installieren(d.get("kennung"))),
            "entfernen": (("kennung",), lambda d: self.entfernen(d.get("kennung"))),
        }

    # Zustand auf der Platte: {"an", "vorher", "pakete", "nutzer_neu"}; keine Datei = aus
    def _lesen(self):
        try:
            with open(self.zustand_pfad, encoding="utf-8") as f:
                z = json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            log.error("zustand.json unlesbar: gilt als halb eingerichtet")
            return {"an": False, "vorher": None, "pakete": None}
        return z if isinstance(z, dict) else {"an": False, "vorher": None, "pakete": None}

    def _schreiben(self, z):
        tmp = self.zustand_pfad + ".neu"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(z, f, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, self.zustand_pfad)

    def _loeschen(self):
        try:
            os.unlink(self.zustand_pfad)
        except FileNotFoundError:
            pass

    def an(self):
        z = self._lesen()
        return bool(z and z.get("an") is True)

    def status(self):
        z = self._lesen()
        zustand = "aus" if z is None else "an" if z.get("an") is True else "halb"
        with self._lock:
            vorgang, schritt, fehler = self._vorgang, self._schritt, self._fehler
        try:
            anzahl = len(self.system.programme()) if vorgang is None else None
        except (Fehler, OSError, subprocess.SubprocessError):
            anzahl = None
        return {"zustand": zustand, "vorgang": vorgang, "schritt": schritt, "fehler": fehler, "programme": anzahl}

    def laeuft(self):
        with self._lock:
            return self._vorgang is not None

    def _starten(self, name, ziel):
        with self._lock:
            if self._vorgang is not None:
                raise Fehler("busy", "Es läuft schon: %s" % self._vorgang)
            self._vorgang, self._schritt, self._fehler = name, None, None
        t = threading.Thread(target=self._ablauf, args=(name, ziel), name=name, daemon=True)
        self._thread = t
        t.start()
        return {"gestartet": name}

    def _ablauf(self, name, ziel):
        try:
            ziel()
            log.info("%s fertig", name.capitalize())
        except Fehler as e:
            log.error("%s gescheitert: %s", name.capitalize(), e.meldung)
            with self._lock:
                self._fehler = e.meldung
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            log.error("%s gescheitert: %s: %s", name.capitalize(), type(e).__name__, e)
            with self._lock:
                self._fehler = "Fehler: %s" % type(e).__name__
        finally:
            with self._lock:
                self._vorgang, self._schritt = None, None
            self.letzte_anfrage = time.monotonic()

    def _schritt_setzen(self, schritt):
        log.info("%s", SCHRITTE[schritt])
        with self._lock:
            self._schritt = schritt

    def warten(self, zeit=None):
        """Für Tests: auf das Ende des laufenden Vorgangs warten."""
        t = self._thread
        if t is not None:
            t.join(zeit)

    # Einschalten
    def einschalten(self):
        if self.an():
            return {"gestartet": None}
        return self._starten("einschalten", self._einschalten)

    def _einschalten(self):
        s = self.system
        z = self._lesen()
        if z is None or not isinstance(z.get("vorher"), list):
            z = {"an": False, "vorher": sorted(s.pakete()), "pakete": None,
                 "nutzer_neu": not (s.nutzer_da() or s.gruppe_da())}
            self._schreiben(z)                  # vor apt: Bricht es ab, weiß Ausschalten trotzdem, was neu ist
        if not s.flatpak_ordner_da():
            with open(self.ordner_marke, "w"):
                pass
        vorher = set(z["vorher"])
        try:
            self._schritt_setzen("paketlisten")
            s.apt_update()
            self._schritt_setzen("pakete")
            s.apt_installieren(PAKETE)
        finally:
            neu = sorted(s.pakete() - vorher)
            z["pakete"] = neu
            if not neu and not z.get("an"):
                self._loeschen()                # nichts installiert: wieder ganz aus, nur der Fehler bleibt
            else:
                self._schreiben(z)
        log.info("%d Pakete neu installiert", len(neu))
        self._schritt_setzen("flathub")
        s.flathub_einrichten()
        self._schritt_setzen("rechte")
        s.sperren()
        z["an"] = True
        self._schreiben(z)

    # Ausschalten
    def ausschalten(self, auch_programme):
        if not isinstance(auch_programme, bool):
            raise Fehler("bad_params", "auch_programme: true oder false")
        if self.laeuft():                       # vor dem Blick auf die Datei: Einschalten schreibt sie erst gleich
            raise Fehler("busy", "Gerade wird eingeschaltet")
        if self._lesen() is None:
            return {"gestartet": None}
        return self._starten("ausschalten", lambda: self._ausschalten(auch_programme))

    def _ausschalten(self, auch_programme):
        s = self.system
        z = self._lesen() or {}
        if z.get("an"):
            z["an"] = False
            self._schreiben(z)                  # ab jetzt aus, auch wenn das Aufräumen unten scheitert
        if auch_programme:
            self._schritt_setzen("programme_entfernen")
            s.alle_programme_entfernen()
        jetzt = s.pakete()
        neu = z.get("pakete")
        if not isinstance(neu, list):           # abgebrochen, bevor die neuen Pakete feststanden
            vorher = z.get("vorher")
            if not isinstance(vorher, list):
                raise Fehler("failed", "Unklar, welche Pakete das Einschalten brachte: nichts entfernt")
            neu = sorted(jetzt - set(vorher))
        erlaubt = set(neu)
        self._schritt_setzen("pakete_entfernen")
        oben = [p for p in PAKETE if p in jetzt and p in erlaubt]
        if oben:
            self._entfernen_mit_probe(oben, erlaubt)
        weg = sorted(s.apt_probe_autoremove() & erlaubt)
        if weg:
            self._entfernen_mit_probe(weg, erlaubt)
        bleibt = sorted(s.pakete() & erlaubt)
        if bleibt:
            log.warning("%d der neuen Pakete bleiben, andere Pakete brauchen sie: %s", len(bleibt), " ".join(bleibt))
        if z.get("nutzer_neu"):
            self._schritt_setzen("nutzer_entfernen")
            s.nutzer_loeschen()
        if auch_programme and os.path.exists(self.ordner_marke):
            s.flatpak_ordner_loeschen()
            os.unlink(self.ordner_marke)
        self._loeschen()

    def _entfernen_mit_probe(self, namen, erlaubt):
        probe = self.system.apt_probe_entfernen(namen)
        fremd = sorted(probe - erlaubt)
        if fremd:
            raise Fehler("failed", "Abgebrochen: apt würde auch andere Pakete entfernen (%s)" % " ".join(fremd[:5]))
        self.system.apt_entfernen(namen)

    # Programme (S2)
    def _kennung(self, kennung):
        if not flathub.gueltige_kennung(kennung):
            raise Fehler("bad_params", "kennung: keine gültige Kennung eines Programms")
        if not self.an():
            raise Fehler("disabled", "Desktop-Programme sind ausgeschaltet")
        if self.laeuft():
            raise Fehler("busy", "Gerade wird ein- oder ausgeschaltet")

    def installieren(self, kennung):
        self._kennung(kennung)
        raise Fehler("not_available", "Programme installieren kommt mit S2 (erst mit den Sandbox-Tests)")

    def entfernen(self, kennung):
        self._kennung(kennung)
        raise Fehler("not_available", "Programme entfernen kommt mit S2")

    def ausfuehren(self, anfrage):
        """Anfrage (dict) -> Antwort (dict). Wirft nie."""
        self.letzte_anfrage = time.monotonic()
        try:
            if not isinstance(anfrage, dict) or set(anfrage) - {"befehl", "args"}:
                raise Fehler("bad_request", "{\"befehl\": …, \"args\": {…}} erwartet")
            name, args = anfrage.get("befehl"), anfrage.get("args", {})
            if name not in self.befehle:
                raise Fehler("unknown_command", "unbekannter Befehl")
            erlaubt, fn = self.befehle[name]
            if not isinstance(args, dict) or set(args) - set(erlaubt):
                raise Fehler("bad_params", "unbekannte Argumente")
            return {"ok": True, "ergebnis": fn(args)}
        except Fehler as e:
            return {"ok": False, "code": e.code, "meldung": e.meldung}
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            log.error("Befehl fehlgeschlagen: %s", type(e).__name__)
            return {"ok": False, "code": "failed", "meldung": "Fehler: %s" % type(e).__name__}


class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        creds = self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        _pid, uid, _gid = struct.unpack("3i", creds)
        if uid != self.server.erlaubte_uid:
            log.warning("Verbindung von UID %d abgelehnt", uid)
            self.wfile.write(b'{"ok": false, "code": "bad_peer", "meldung": "nicht erlaubt"}\n')
            return
        zeile = self.rfile.readline(MAX_ZEILE + 1)
        if len(zeile) > MAX_ZEILE:
            antwort = {"ok": False, "code": "too_large", "meldung": "Anfrage zu groß"}
        else:
            try:
                anfrage = json.loads(zeile.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                anfrage = None
            antwort = self.server.dienst.ausfuehren(anfrage)
            befehl = anfrage.get("befehl") if isinstance(anfrage, dict) else "?"
            if befehl != "status":
                log.info("%s: %s", befehl, "ok" if antwort.get("ok") else antwort.get("code"))
        self.wfile.write(json.dumps(antwort, ensure_ascii=False).encode("utf-8") + b"\n")


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, sock, dienst, erlaubte_uid):
        """sock: der Socket, den systemd übergibt (LISTEN_FDS), oder einer, den main() selbst angelegt hat."""
        socketserver.UnixStreamServer.__init__(self, SOCKET, _Handler, bind_and_activate=False)
        self.socket.close()
        self.socket = sock
        self.dienst, self.erlaubte_uid = dienst, erlaubte_uid

    def verify_request(self, request, client_address):
        """Läuft im Haupt-Thread, bevor ein Thread die Anfrage bearbeitet: Ab jetzt zählt der Leerlauf neu. Sonst
        könnte main() genau an der Grenze enden, während der Thread noch antwortet."""
        self.dienst.letzte_anfrage = time.monotonic()
        return True


def geerbter_socket(env=None):
    """Socket aus der Socket-Unit (sd_listen_fds: genau einer, fd 3) oder None."""
    env = os.environ if env is None else env
    if env.get("LISTEN_PID") != str(os.getpid()) or env.get("LISTEN_FDS") != "1":
        return None
    return socket.socket(fileno=3)


def eigener_socket(pfad, gid):
    """Ohne systemd (Handstart zum Prüfen): Socket wie die Socket-Unit, root:one 0660."""
    os.makedirs(os.path.dirname(pfad), mode=0o755, exist_ok=True)
    if os.path.lexists(pfad):
        os.unlink(pfad)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    alt = os.umask(0o177)
    try:
        s.bind(pfad)
    finally:
        os.umask(alt)
    os.chown(pfad, 0, gid)
    os.chmod(pfad, 0o660)
    s.listen(8)
    return s


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s: %(message)s")
    benutzer = (argv or sys.argv[1:] or ["one"])[0]
    if os.getuid() != 0:
        log.error("muss als root laufen")
        return 2
    pw = pwd.getpwnam(benutzer)
    sock = geerbter_socket() or eigener_socket(SOCKET, pw.pw_gid)
    dienst = Dienst()
    srv = Server(sock, dienst, pw.pw_uid)
    srv.timeout = 2
    beenden = []
    # SIGTERM (Stop, Herunterfahren): erst nach dem laufenden Vorgang enden – apt mitten im Installieren abzubrechen
    # ließe dpkg halb zurück. Die Unit schickt SIGTERM nur hierher (KillMode=process) und wartet bis zu 15 min.
    signal.signal(signal.SIGTERM, lambda *_: beenden.append(True))
    log.info("Programm-Dienst bereit (nur UID %d), Desktop-Programme: %s", pw.pw_uid, dienst.status()["zustand"])
    while True:
        srv.handle_request()
        if dienst.laeuft():
            continue
        if beenden:
            log.info("Beendet (kein Vorgang mehr offen)")
            return 0
        if time.monotonic() - dienst.letzte_anfrage > LEERLAUF_S:
            log.info("Seit %d s keine Anfrage: Ende (der Socket startet den Dienst bei Bedarf neu)", LEERLAUF_S)
            return 0


if __name__ == "__main__":
    sys.exit(main())
