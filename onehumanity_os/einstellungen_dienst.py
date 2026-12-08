"""Einstellungs-Dienst (F5): führt die wenigen Systemänderungen aus, die root brauchen.

- Läuft als root (systemd: onehumanity-os-einstellungen.service, stark eingeschränkt).
- Nur ein Unix-Socket (/run/onehumanity-os-einstellungen/dienst.sock, root:one 0660). Jede Verbindung wird
  zusätzlich per SO_PEERCRED geprüft: nur die UID des Oberflächen-Benutzers (one) – also der Daemon.
- Protokoll: eine JSON-Zeile hin ({"befehl": NAME, "args": {...}}), eine JSON-Zeile zurück.
- Nur feste Befehle (BEFEHLE). Jeder Wert wird geprüft. Prozesse nur mit Argumentlisten, nie mit Shell.
  Ein WLAN-Passwort steht nie in einer Kommandozeile: es geht als Datei (0600) an iwd.

Backends (geprüft, wo die VM es kann – Stand siehe docs/security.md und docs/packages.md):
  Ton         ALSA über amixer (alsa-utils). In der VM mit QEMU-HDA-Karte geprüft.
  Helligkeit  /sys/class/backlight. In der VM gibt es keine – auf echter Hardware UNGETESTET.
  WLAN        iwd (iwctl, Netz-Dateien in /var/lib/iwd). In der VM kein WLAN – UNGETESTET.
  Energie     systemctl reboot / poweroff. Profil (Sparen/Ausgeglichen/Leistung) über sysfs: ACPI platform_profile,
              sonst energy_performance_preference, sonst scaling_governor. In der VM nichts davon – UNGETESTET.
  Bluetooth   bluetoothctl (bluez). In der VM kein Adapter – UNGETESTET.
  Zeit        timedatectl (Zone, NTP an/aus, Synchronisierung), Plymouth (Startbild beenden).
  Konto       Passwort des Geräts (Account-Manager H2): Hash und Fehlversuche nur hier (root, 0600), der Daemon
              fragt mit festen Befehlen. Kein Netz.
              Verschlüsselter Speicher für Anmeldungen (H3, speicher.py): fscrypt mit dem Passwort des Geräts. Angelegt
              mit dem ersten Passwort, geöffnet beim ersten Entsperren nach dem Start oder nach dem Abmelden, neues
              Passwort für den Schutz beim Ändern, geschlossen beim Abmelden (H6); das Passwort geht nur über stdin an
              fscrypt.
  Update      OS-Versionen (Updater U3): schreibt nur die Dateien stabil, sauber und zurueck für den Starter und
              liest dessen zustand.json und verlauf.json (/var/lib/onehumanity-os/update). Kein Netz.
              OS-Pakete (U4): kopiert Paket und Signatur aus dem Download-Ordner des Daemons, prüft nur die Kopie
              (minisign, signierter Kommentar mit Version und Kanal), entpackt nach versionen/<version> und
              schreibt die Marke wartend. Kein Netz.
"""
from __future__ import annotations

import errno
import json
import logging
import os
import pwd
import re
import shutil
import socket
import socketserver
import stat
import struct
import subprocess
import sys
import threading
import time
import unicodedata

from . import ospaket, passwort
from . import speicher as speicher_mod

log = logging.getLogger("onehumanity_os.einstellungen_dienst")

SOCKET = "/run/onehumanity-os-einstellungen/dienst.sock"
MAX_ZEILE = 4096
STARTBILD_SPAETESTENS = 60      # Sekunden nach dem Start des Dienstes: Plymouth spätestens dann beenden


class Fehler(Exception):
    def __init__(self, code, meldung):
        Exception.__init__(self, meldung)
        self.code, self.meldung = code, meldung


def nicht_verfuegbar(was):
    return Fehler("not_available", "%s ist auf diesem Gerät nicht verfügbar" % was)


def _prozent(v):
    if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 100:
        raise Fehler("bad_params", "prozent: ganze Zahl 0..100 erwartet")
    return v


def _run(args, timeout=10, stdin=None):
    """Prozess mit Argumentliste (nie Shell). Rückgabe: (Code, Ausgabe)."""
    p = subprocess.run(args, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
                       env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"}, close_fds=True)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def _run_getrennt(args, timeout=60):
    """Wie _run, aber Ausgabe und Fehlerausgabe getrennt: (Code, Ausgabe, Fehler)."""
    p = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=timeout, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"}, close_fds=True)
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


# --- Ton (ALSA) -------------------------------------------------------------
class Ton:
    _WERT = re.compile(r"\[(\d{1,3})%\](?:.*\[(on|off)\])?")

    def __init__(self, run=_run, asound="/proc/asound/cards"):
        self.run, self.asound = run, asound
        self._regler = None

    def _karte(self):
        try:
            with open(self.asound) as f:
                return "no soundcards" not in f.read()
        except OSError:
            return False

    def regler(self):
        """Erster Regler mit Lautstärke: Master, sonst PCM, sonst der erste mit Wiedergabe-Lautstärke."""
        if self._regler:
            return self._regler
        if not self._karte():
            raise nicht_verfuegbar("Ton")
        rc, out = self.run(["amixer", "scontrols"])
        if rc != 0:
            raise nicht_verfuegbar("Ton")
        namen = re.findall(r"Simple mixer control '([^']{1,64})',0", out)
        for wunsch in ("Master", "PCM", "Speaker", "Headphone"):
            if wunsch in namen:
                self._regler = wunsch
                return wunsch
        if not namen:
            raise nicht_verfuegbar("Ton")
        self._regler = namen[0]
        return self._regler

    def status(self):
        r = self.regler()
        rc, out = self.run(["amixer", "-M", "sget", r])
        m = self._WERT.search(out) if rc == 0 else None
        if not m:
            raise nicht_verfuegbar("Ton")
        return {"lautstaerke": int(m.group(1)), "stumm": m.group(2) == "off", "regler": r}

    def setzen(self, prozent):
        r = self.regler()
        rc, out = self.run(["amixer", "-q", "-M", "sset", r, "%d%%" % _prozent(prozent)])
        if rc != 0:
            raise Fehler("failed", "Lautstärke nicht gesetzt")
        return self.status()

    def stumm(self, stumm):
        if not isinstance(stumm, bool):
            raise Fehler("bad_params", "stumm: true oder false")
        r = self.regler()
        rc, out = self.run(["amixer", "-q", "sset", r, "mute" if stumm else "unmute"])
        if rc != 0:   # z. B. Regler ohne Stummschalter
            raise Fehler("failed", "Stummschalten nicht möglich")
        return self.status()


# --- Helligkeit (sysfs) -------------------------------------------------------
class Helligkeit:
    def __init__(self, wurzel="/sys/class/backlight"):
        self.wurzel = wurzel

    def _geraet(self):
        try:
            namen = sorted(n for n in os.listdir(self.wurzel) if re.match(r"^[A-Za-z0-9_.:-]{1,64}$", n))
        except OSError:
            namen = []
        if not namen:
            raise nicht_verfuegbar("Helligkeit")
        return os.path.join(self.wurzel, namen[0])

    @staticmethod
    def _zahl(pfad):
        with open(pfad) as f:
            return int(f.read(32).strip())

    def status(self):
        g = self._geraet()
        mx = self._zahl(os.path.join(g, "max_brightness"))
        wert = self._zahl(os.path.join(g, "brightness"))
        return {"prozent": round(100 * wert / mx) if mx > 0 else 0}

    def setzen(self, prozent):
        g = self._geraet()
        mx = self._zahl(os.path.join(g, "max_brightness"))
        # nie ganz dunkel (sonst sieht man nichts mehr): mindestens 5 %
        wert = max(1, round(mx * max(5, _prozent(prozent)) / 100))
        with open(os.path.join(g, "brightness"), "w") as f:
            f.write(str(wert))
        return self.status()


# --- Energie-Profil (sysfs, ohne power-profiles-daemon) -----------------------------
PROFILE = ("sparen", "ausgeglichen", "leistung")
_SYSFS_WORT = re.compile(r"^[a-z_-]{1,32}$")
_POLICY = re.compile(r"^policy\d{1,4}$")


class Profil:
    """Energie-Profil über feste sysfs-Dateien. Erste passende Quelle gewinnt:
    1. ACPI platform_profile (Laptops; Werte aus platform_profile_choices),
    2. energy_performance_preference aller CPU-Policies (intel_pstate/amd-pstate im aktiven Modus),
    3. scaling_governor aller CPU-Policies (z. B. Raspberry Pi).
    Je Profil eine Liste möglicher Werte; genommen wird der erste, den das Gerät anbietet. Auf echter Hardware
    UNGETESTET (die VM hat keine dieser Dateien)."""
    # (Quelle, Datei, Datei mit den angebotenen Werten, Werte je Profil)
    QUELLEN = (
        ("platform_profile", "platform_profile", "platform_profile_choices",
         (("low-power", "quiet", "cool"), ("balanced",), ("performance", "balanced-performance"))),
        ("cpu_epp", "energy_performance_preference", "energy_performance_available_preferences",
         (("power", "balance_power"), ("balance_performance", "default"), ("performance",))),
        ("cpu_governor", "scaling_governor", "scaling_available_governors",
         (("powersave",), ("schedutil", "ondemand"), ("performance",))),
    )

    def __init__(self, acpi="/sys/firmware/acpi", cpufreq="/sys/devices/system/cpu/cpufreq"):
        self.acpi = acpi
        self.cpufreq = cpufreq

    @staticmethod
    def _woerter(pfad):
        with open(pfad) as f:
            return [w for w in f.read(1024).split() if _SYSFS_WORT.match(w)]

    def _ordner(self, quelle):
        if quelle == "platform_profile":
            return [self.acpi]
        try:
            namen = sorted(n for n in os.listdir(self.cpufreq) if _POLICY.match(n))
        except OSError:
            namen = []
        return [os.path.join(self.cpufreq, n) for n in namen]

    def _quelle(self):
        """(Quelle, Dateien, angebotene Werte, Werte je Profil) der ersten vorhandenen Quelle."""
        for quelle, datei, angebot, werte in self.QUELLEN:
            ordner = self._ordner(quelle)
            if not ordner or not all(os.path.isfile(os.path.join(o, datei)) and
                                     os.path.isfile(os.path.join(o, angebot)) for o in ordner):
                continue
            # Nur Werte, die alle Policies anbieten
            gemeinsam = None
            for o in ordner:
                w = set(self._woerter(os.path.join(o, angebot)))
                gemeinsam = w if gemeinsam is None else gemeinsam & w
            return quelle, [os.path.join(o, datei) for o in ordner], gemeinsam or set(), werte
        raise nicht_verfuegbar("Energie-Profil")

    @staticmethod
    def _wert(werte, profil, angebot):
        for w in werte[PROFILE.index(profil)]:
            if w in angebot:
                return w
        return None

    def status(self):
        quelle, dateien, angebot, werte = self._quelle()
        aktuell = (self._woerter(dateien[0]) or [""])[0]
        profil = next((p for i, p in enumerate(PROFILE) if aktuell in werte[i]), None)
        return {"profil": profil, "quelle": quelle, "wert": aktuell,
                "profile": [p for p in PROFILE if self._wert(werte, p, angebot)]}

    def setzen(self, profil):
        if profil not in PROFILE:
            raise Fehler("bad_params", "profil: sparen, ausgeglichen oder leistung")
        quelle, dateien, angebot, werte = self._quelle()
        wert = self._wert(werte, profil, angebot)
        if wert is None:
            raise Fehler("not_available", "Profil %s bietet dieses Gerät nicht an" % profil)
        for d in dateien:
            with open(d, "w") as f:
                f.write(wert)
        return self.status()


# --- WLAN (iwd) ---------------------------------------------------------------
def iwd_dateiname(ssid):
    """Dateiname nach iwd.network(5): einfache SSIDs als Text, sonst "=" + Hex der Bytes."""
    roh = ssid.encode("utf-8")
    if re.match(r"^[A-Za-z0-9 _-]+$", ssid):
        return ssid + ".psk"
    return "=" + roh.hex() + ".psk"


def pruefe_ssid(ssid):
    if not isinstance(ssid, str) or not 1 <= len(ssid.encode("utf-8")) <= 32:
        raise Fehler("bad_params", "ssid: 1–32 Byte")
    if any(ord(c) < 32 or ord(c) == 127 for c in ssid):
        raise Fehler("bad_params", "ssid enthält Steuerzeichen")
    return ssid


def pruefe_passwort(pw):
    if pw is None:
        return None
    if not isinstance(pw, str) or not 8 <= len(pw) <= 63 or any(ord(c) < 32 or ord(c) > 126 for c in pw):
        raise Fehler("bad_params", "WLAN-Passwort: 8–63 druckbare ASCII-Zeichen")
    return pw


class Wlan:
    _ANSI = re.compile(r"\x1b\[[0-9;]*m")

    def __init__(self, run=_run, netze_dir="/var/lib/iwd", iwctl="/usr/bin/iwctl", phy="/sys/class/ieee80211"):
        self.run, self.netze_dir, self.iwctl, self.phy = run, netze_dir, iwctl, phy

    def _geraet(self):
        # Ohne WLAN-Hardware läuft iwd nicht (Bedingung im Drop-in) – iwctl würde dann nur warten.
        try:
            hardware = bool(os.listdir(self.phy))
        except OSError:
            hardware = False
        if not hardware or not os.path.exists(self.iwctl):
            raise nicht_verfuegbar("WLAN")
        rc, out = self.run([self.iwctl, "station", "list"], timeout=5)
        if rc != 0:
            raise nicht_verfuegbar("WLAN")
        for zeile in self._ANSI.sub("", out).splitlines():
            f = zeile.split()
            if len(f) >= 2 and re.match(r"^wl[a-z0-9]{1,13}$", f[0]):
                return f[0]
        raise nicht_verfuegbar("WLAN")

    def status(self):
        g = self._geraet()
        rc, out = self.run([self.iwctl, "station", g, "show"])
        verbunden = None
        for zeile in self._ANSI.sub("", out).splitlines():
            m = re.match(r"^\s*Connected network\s+(.+?)\s*$", zeile)
            if m:
                verbunden = m.group(1)
        return {"geraet": g, "verbunden": verbunden}

    def netze(self):
        g = self._geraet()
        self.run([self.iwctl, "station", g, "scan"])
        rc, out = self.run([self.iwctl, "station", g, "get-networks"])
        netze = []
        for zeile in self._ANSI.sub("", out).splitlines()[4:]:
            m = re.match(r"^\s*(?:>\s*)?(.+?)\s{2,}(psk|open|8021x)\s+(\*+)\s*$", zeile)
            if m:
                netze.append({"ssid": m.group(1), "sicherheit": m.group(2), "staerke": len(m.group(3))})
        return {"geraet": g, "netze": netze[:30]}

    def verbinden(self, ssid, passwort=None):
        ssid, passwort = pruefe_ssid(ssid), pruefe_passwort(passwort)
        g = self._geraet()
        if passwort is not None:
            # Passwort als Datei für iwd (0600 root), nie als Argument.
            os.makedirs(self.netze_dir, mode=0o700, exist_ok=True)
            pfad = os.path.join(self.netze_dir, iwd_dateiname(ssid))
            tmp = pfad + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write("[Security]\nPassphrase=%s\n" % passwort)
            os.replace(tmp, pfad)
        rc, out = self.run([self.iwctl, "station", g, "connect", ssid], timeout=30)
        if rc != 0:
            raise Fehler("failed", "Verbindung mit %r fehlgeschlagen" % ssid)
        return self.status()

    def trennen(self):
        g = self._geraet()
        self.run([self.iwctl, "station", g, "disconnect"])
        return self.status()


# --- Bluetooth (BlueZ, bluetoothctl) ------------------------------------------------
_MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")
_GERAET_RE = re.compile(r"^Device ([0-9A-F]{2}(?::[0-9A-F]{2}){5}) ?(.*)$")


def pruefe_mac(mac):
    if not isinstance(mac, str) or not _MAC_RE.match(mac.upper()):
        raise Fehler("bad_params", "adresse: Bluetooth-Adresse AA:BB:CC:DD:EE:FF erwartet")
    return mac.upper()


def geraete_liste(text):
    """Ausgabe von "bluetoothctl devices [Filter]" -> [{"adresse", "name"}]. Namen kommen von fremden Geräten:
    Steuerzeichen raus, höchstens 64 Zeichen (die Seite zeigt sie nur als Text)."""
    out, gesehen = [], set()
    for zeile in Wlan._ANSI.sub("", text or "").splitlines():
        m = _GERAET_RE.match(zeile.strip())
        if m and m.group(1) not in gesehen:
            gesehen.add(m.group(1))
            name = "".join(c for c in m.group(2) if ord(c) >= 32 and ord(c) != 127).strip()[:64]
            out.append({"adresse": m.group(1), "name": name if name and name != m.group(1).replace(":", "-") else ""})
    return out


def schalter_wert(text, schluessel):
    """'Powered: yes' -> True; fehlt der Schlüssel: None."""
    for zeile in Wlan._ANSI.sub("", text or "").splitlines():
        k, sep, v = zeile.strip().partition(":")
        if sep and k.strip() == schluessel:
            return v.strip().lower() == "yes"
    return None


class Bluetooth:
    """Ein/aus, gekoppelte und gefundene Geräte, koppeln/verbinden/trennen/entfernen – über bluetoothctl
    (D-Bus zu bluetoothd). Gibt es keinen Adapter (/sys/class/bluetooth), läuft bluetoothd gar nicht
    (Bedingung in Debians bluetooth.service) und alles meldet "nicht verfügbar".
    In der VM gibt es keinen Adapter (Debians Kernel ohne hci_vhci) – auf echter Hardware UNGETESTET.
    Koppeln geht nur mit Geräten ohne PIN-Eingabe (Kopfhörer, Mäuse, Lautsprecher; Bestätigung "yes")."""

    def __init__(self, run=_run, ctl="/usr/bin/bluetoothctl", sysfs="/sys/class/bluetooth",
                 rfkill="/sys/class/rfkill"):
        self.run, self.ctl, self.sysfs, self.rfkill = run, ctl, sysfs, rfkill

    def _da(self):
        try:
            adapter = any(n.startswith("hci") for n in os.listdir(self.sysfs))
        except OSError:
            adapter = False
        if not adapter or not os.path.exists(self.ctl):
            raise nicht_verfuegbar("Bluetooth")

    def _ctl(self, *args, **kw):
        return self.run([self.ctl] + list(args), timeout=kw.get("timeout", 10), stdin=kw.get("stdin"))

    def status(self):
        self._da()
        rc, out = self._ctl("show")
        if rc != 0:
            raise nicht_verfuegbar("Bluetooth")
        an = bool(schalter_wert(out, "Powered"))
        gekoppelt = geraete_liste(self._ctl("devices", "Paired")[1]) if an else []
        verbunden = {d["adresse"] for d in geraete_liste(self._ctl("devices", "Connected")[1])} if an else set()
        for d in gekoppelt:
            d["verbunden"] = d["adresse"] in verbunden
        return {"an": an, "geraete": gekoppelt[:20]}

    def _rfkill_frei(self):
        """Software-Sperre (rfkill) für Bluetooth lösen – sonst schlägt "power on" fehl (org.bluez.Error.Blocked)."""
        try:
            namen = os.listdir(self.rfkill)
        except OSError:
            return
        for n in namen:
            if not re.match(r"^rfkill\d{1,4}$", n):
                continue
            d = os.path.join(self.rfkill, n)
            try:
                with open(os.path.join(d, "type")) as f:
                    if f.read(32).strip() != "bluetooth":
                        continue
                with open(os.path.join(d, "soft"), "w") as f:
                    f.write("0")
            except OSError:
                pass

    def schalten(self, an):
        if not isinstance(an, bool):
            raise Fehler("bad_params", "an: true oder false")
        self._da()
        if an:
            self._rfkill_frei()
        rc, out = self._ctl("power", "on" if an else "off")
        if rc != 0:
            raise Fehler("failed", "Bluetooth nicht %sgeschaltet" % ("ein" if an else "aus"))
        return self.status()

    def suchen(self, sekunden=8):
        """Einige Sekunden suchen; Rückgabe: gefundene, noch nicht gekoppelte Geräte."""
        self._da()
        self._ctl("--timeout", str(int(sekunden)), "scan", "on", timeout=sekunden + 5)
        alle = geraete_liste(self._ctl("devices")[1])
        gekoppelt = {d["adresse"] for d in geraete_liste(self._ctl("devices", "Paired")[1])}
        return {"gefunden": [d for d in alle if d["adresse"] not in gekoppelt][:30]}

    def verbinden(self, adresse):
        mac = pruefe_mac(adresse)
        self._da()
        gekoppelt = {d["adresse"] for d in geraete_liste(self._ctl("devices", "Paired")[1])}
        if mac not in gekoppelt:
            # Bestätigung ("Confirm passkey … (yes/no)") beantwortet stdin; PIN-Eingabe geht so nicht.
            rc, out = self._ctl("--timeout", "20", "pair", mac, timeout=30, stdin=b"yes\n")
            if rc != 0 or "Failed" in out:
                raise Fehler("failed", "Koppeln fehlgeschlagen")
            self._ctl("trust", mac)
        rc, out = self._ctl("--timeout", "15", "connect", mac, timeout=25)
        if rc != 0 or "Failed" in out:
            raise Fehler("failed", "Verbinden fehlgeschlagen")
        return self.status()

    def trennen(self, adresse):
        mac = pruefe_mac(adresse)
        self._da()
        self._ctl("disconnect", mac)
        return self.status()

    def entfernen(self, adresse):
        mac = pruefe_mac(adresse)
        self._da()
        self._ctl("remove", mac)
        return self.status()


# --- Startbild (Plymouth) ---------------------------------------------------------
class Startbild:
    """Übergabe Startbild -> Oberfläche ohne Flackern (wie GDM): Die Sitzung schaltet Plymouth vor Sway nur
    ab (ExecStartPre "plymouth deactivate": zeichnet nicht mehr, lässt das letzte Bild stehen, Konsole bleibt im
    Grafikmodus). Beendet wird Plymouth erst, wenn Sway zeichnet – mit --retain-splash, sonst schaltet Plymouth
    die Konsole zurück in den Textmodus (schwarzes Bild über Sway). Nur root darf mit plymouthd sprechen,
    darum macht das dieser Dienst. Läuft Plymouth nicht (headless, schon beendet), passiert nichts."""

    def __init__(self, run=_run, plymouth="/usr/bin/plymouth"):
        self.run, self.plymouth = run, plymouth

    def laeuft(self):
        if not os.path.exists(self.plymouth):
            return False
        rc, _out = self.run([self.plymouth, "--ping"], timeout=5)
        return rc == 0

    def ende(self):
        if not self.laeuft():
            return {"beendet": False}
        rc, out = self.run([self.plymouth, "quit", "--retain-splash"], timeout=10)
        if rc != 0:
            raise Fehler("failed", "Startbild nicht beendet: %s" % out.strip()[:200])
        return {"beendet": True}


# --- Energie --------------------------------------------------------------------
class Energie:
    def __init__(self, run=_run):
        self.run = run

    def neustart(self):
        self.run(["systemctl", "reboot"])
        return {"ok": True}

    def ausschalten(self):
        self.run(["systemctl", "poweroff"])
        return {"ok": True}


_ZONE_RE = re.compile(r"^(UTC|[A-Z][A-Za-z_]+(/[A-Za-z0-9_+-]+){1,2})$")
# Andere Namen für UTC (Debians Cloud-Image verlinkt /etc/localtime auf Etc/UTC). Angezeigt und gewählt wird
# immer "UTC" – die Liste der Zeitzonen kennt nur diesen Namen. Der Daemon nutzt dieselbe Liste.
UTC_NAMEN = ("Etc/UTC", "Etc/Universal", "Etc/Zulu", "Etc/UCT", "Universal", "Zulu", "UCT")


def pruefe_zone(zone, zoneinfo="/usr/share/zoneinfo"):
    """Nur Namen wie Europe/Berlin oder UTC, die als Datei unter zoneinfo liegen (kein .., kein Pfad)."""
    if not isinstance(zone, str) or len(zone) > 64 or not _ZONE_RE.match(zone):
        raise Fehler("bad_params", "ungültige Zeitzone")
    if not os.path.isfile(os.path.join(zoneinfo, zone)):
        raise Fehler("bad_params", "unbekannte Zeitzone")
    return zone


class Zeit:
    """Zeitzone über timedatectl (systemd-timedated schreibt /etc/localtime). Uhrzeit selbst: NTP (timesyncd)."""

    def __init__(self, run=_run, localtime="/etc/localtime", zoneinfo="/usr/share/zoneinfo"):
        self.run, self.localtime, self.zoneinfo = run, localtime, zoneinfo

    def status(self):
        try:
            ziel = os.readlink(self.localtime)
            teil = ziel.split("zoneinfo/", 1)
            zone = teil[1] if len(teil) == 2 else "UTC"
        except OSError:
            zone = "UTC"
        return {"zone": "UTC" if zone in UTC_NAMEN else zone, "synchron": self.synchron()}

    def synchron(self):
        """Uhrzeit aus dem Netz übernommen (systemd-timesyncd, NTP)? None, wenn unbekannt."""
        try:
            code, aus = self.run(["timedatectl", "show", "--property=NTPSynchronized", "--value"], timeout=5)
        except (OSError, subprocess.SubprocessError):
            return None
        return {"yes": True, "no": False}.get(aus.strip()) if code == 0 else None

    def synchronisieren(self):
        """Einmal sofort die Uhrzeit aus dem Netz holen (z. B. gleich nach der WLAN-Verbindung in der Einrichtung):
        NTP einschalten und timesyncd neu starten – er fragt dann sofort, statt auf seinen nächsten Versuch zu warten."""
        self.run(["timedatectl", "set-ntp", "true"], timeout=10)
        code, aus = self.run(["systemctl", "restart", "systemd-timesyncd.service"], timeout=15)
        if code != 0:
            raise Fehler("failed", "Zeitabgleich nicht gestartet: %s" % aus.strip()[:200])
        return self.status()

    def zone(self, zone):
        zone = pruefe_zone(zone, self.zoneinfo)
        code, aus = self.run(["timedatectl", "set-timezone", zone])
        if code != 0:
            raise Fehler("failed", "Zeitzone nicht gesetzt: %s" % aus.strip()[:200])
        return self.status()


# --- Befehle ----------------------------------------------------------------------
# --- OS-Versionen (Updater U3) ---------------------------------------------------
# Wie starter.py (dort fest außerhalb der Versionen); test_einstellungen_update prüft, dass beide gleich sind.
_VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(?:-[a-z0-9]{1,24}(?:\.[a-z0-9]{1,24}){0,3})?")
VERLAUF_ARTEN = ("wechsel", "zurueck", "verworfen", "ruecksprung", "ruecksprung_unmoeglich")


def gueltige_version(v):
    return isinstance(v, str) and _VERSION.fullmatch(v) is not None


# OS-Pakete (Updater U4). Den Download-Ordner beschreibt der Daemon (one, 0755); hier wird nur gelesen.
DOWNLOAD = "/var/lib/onehumanity-os/download"
PAKET_DATEI = "onehumanity-os.zip"
SIGNATUR_DATEI = PAKET_DATEI + ".minisig"
MAX_SIGNATUR = 4096
MINISIGN = "/usr/bin/minisign"
SCHLUESSEL = "onehumanity-os.pub"       # fest eingebaut unter <basis>/schluessel/, nie Teil einer Version
TEST_SCHLUESSEL = "test.pub"            # Wegwerf-Schlüssel der VM-Tests: nur im Profil dev vertraut


class Update:
    """Schnittstelle zum Starter (/usr/local/lib/onehumanity-os/starter.py). Dieser Dienst schreibt nur die Marken
    'stabil' (aktive Version hat die Regel des sicheren Starts erfüllt), 'sauber' (ihr Daemon wurde nach dem Start
    sauber beendet: der Start zählt nicht), 'zurueck' (beim nächsten Start zur vorherigen Version) und 'wartend'
    (U4), dazu geprüfte Pakete nach eingang/<version>; nach versionen/ holt sie erst der Starter. zustand.json
    und verlauf.json schreibt nur der Starter, hier werden sie nur gelesen."""

    def __init__(self, basis="/usr/local/lib/onehumanity-os", ordner="/var/lib/onehumanity-os/update",
                 download=DOWNLOAD, besitzer=None, profil=None, run=_run_getrennt, minisign=MINISIGN,
                 schluessel_uid=0):
        self.basis, self.ordner, self.download = basis, ordner, download
        self.besitzer = besitzer            # UID des Daemons: nur seine Dateien im Download-Ordner (None: one)
        self.profil = profil                # None: ONEHUMANITY_PROFIL (EnvironmentFile der Unit)
        self.run, self.minisign, self.schluessel_uid = run, minisign, schluessel_uid

    def aktiv(self):
        try:
            ziel = os.readlink(os.path.join(self.basis, "aktuell"))
        except OSError:
            raise Fehler("not_available", "keine aktive Version (Verweis aktuell fehlt)")
        teile = ziel.split("/")
        if len(teile) != 2 or teile[0] != "versionen" or not gueltige_version(teile[1]):
            raise Fehler("not_available", "Verweis aktuell zeigt auf keine Version")
        return teile[1]

    def _lies_json(self, name, standard):
        try:
            fd = os.open(os.path.join(self.ordner, name), os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            return standard
        with os.fdopen(fd, "rb") as f:
            try:
                return json.loads(f.read(256 * 1024).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return standard

    def _marke(self, name, inhalt):
        os.makedirs(self.ordner, mode=0o755, exist_ok=True)
        ziel = os.path.join(self.ordner, name)
        tmp = ziel + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(inhalt)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ziel)

    def zustand(self):
        z = self._lies_json("zustand.json", {})
        z = z if isinstance(z, dict) else {}
        p = z.get("probe")
        probe = None
        if isinstance(p, dict) and gueltige_version(p.get("version")) and type(p.get("starts")) is int:
            probe = {"version": p["version"], "starts": p["starts"]}
        abgelehnt = z.get("abgelehnt") if isinstance(z.get("abgelehnt"), list) else []
        return {"vorherige": z.get("vorherige") if gueltige_version(z.get("vorherige")) else None,
                "probe": probe, "abgelehnt": [v for v in abgelehnt if gueltige_version(v)][-10:]}

    def _fuer_aktive(self, name, version):
        """Marke mit der Version, aus der der meldende Daemon läuft (sein Versionsordner beim Start). Nur für die
        aktive Version: Ein Daemon, der noch aus einem anderen Versionsordner läuft, wirkt so nie auf die Probe einer
        neueren Version."""
        if not gueltige_version(version):
            raise Fehler("bad_params", "version: Versionsnummer erwartet")
        v = self.aktiv()
        if version != v:
            raise Fehler("not_possible", "Version %s ist nicht die aktive Version %s" % (version, v))
        self._marke(name, v + "\n")
        return {"version": v}

    def stabil(self, version):
        """Die aktive Version hat die Regel des sicheren Starts erfüllt: Der Starter beendet ihre Probe."""
        return self._fuer_aktive("stabil", version)

    def sauber(self, version):
        """Der Daemon der aktiven Version wurde sauber beendet (Neustart, Ausschalten), nachdem die Shell ihn
        erreicht hatte: Der Starter zählt diesen Start nicht."""
        return self._fuer_aktive("sauber", version)

    def zurueck(self):
        v = self.zustand()["vorherige"]
        if not v or not os.path.isdir(os.path.join(self.basis, "versionen", v)) or v == self.aktiv():
            raise Fehler("not_possible", "keine vorherige Version vorhanden")
        self._marke("zurueck", "")
        return {"vorherige": v, "wirkt": "beim nächsten Neustart"}

    def stand(self):
        verlauf = []
        roh = self._lies_json("verlauf.json", [])
        for e in (roh if isinstance(roh, list) else [])[-50:]:
            if not isinstance(e, dict) or e.get("art") not in VERLAUF_ARTEN:
                continue
            eintrag = {"art": e["art"]}
            for k in ("von", "nach", "version"):
                if gueltige_version(e.get(k)):
                    eintrag[k] = e[k]
            if type(e.get("starts")) is int:
                eintrag["starts"] = e["starts"]
            if isinstance(e.get("zeit"), str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", e["zeit"]):
                eintrag["zeit"] = e["zeit"]
            verlauf.append(eintrag)
        return dict(self.zustand(), aktiv=self.aktiv(), verlauf=verlauf, wartend=self.wartend(),
                    zurueck_vorgemerkt=os.path.lexists(os.path.join(self.ordner, "zurueck")))

    # --- OS-Pakete (U4) ---------------------------------------------------------------------------------------
    def wartend(self):
        """Version aus der Marke wartend (so liest sie auch der Starter) oder None."""
        try:
            fd = os.open(os.path.join(self.ordner, "wartend"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            return None
        with os.fdopen(fd, "rb") as f:
            v = f.read(64).decode("ascii", "replace").strip()
        return v if gueltige_version(v) else None

    def _profil(self):
        return self.profil if self.profil is not None else os.environ.get("ONEHUMANITY_PROFIL", "user")

    def _besitzer(self):
        if self.besitzer is None:
            try:
                self.besitzer = pwd.getpwnam("one").pw_uid
            except KeyError:
                raise Fehler("not_available", "Benutzer one fehlt")
        return self.besitzer

    def _lies_schluessel(self, name):
        """Öffentlicher Schlüssel aus <basis>/schluessel/<name> oder None. Nur eine normale Datei von root, für
        andere nicht schreibbar, ohne Verweis; genau eine Schlüsselzeile."""
        pfad = os.path.join(self.basis, "schluessel", name)
        try:
            fd = os.open(pfad, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        except FileNotFoundError:
            return None
        except OSError as e:
            log.warning("Schlüssel %s nicht lesbar: %s", name, e.strerror)
            return None
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode) or st.st_uid != self.schluessel_uid or st.st_mode & 0o022:
                log.warning("Schlüssel %s nicht beachtet: keine normale Datei von root oder für andere schreibbar", name)
                return None
            text = f.read(ospaket.MAX_SCHLUESSEL + 1)
        zeile = ospaket.schluessel_zeile(text)          # dieselbe Regel prüft make release auf dem Mac
        if zeile is None:
            log.warning("Schlüssel %s nicht beachtet: kein öffentlicher Ed25519-Schlüssel von minisign", name)
            return None
        return zeile

    def schluessel(self):
        """Vertraute Schlüssel [(Name, Schlüssel)]: der eingebaute, im Profil dev dazu der Wegwerf-Schlüssel."""
        namen = [SCHLUESSEL] + ([TEST_SCHLUESSEL] if self._profil() == "dev" else [])
        aus = [(n, k) for n, k in ((n, self._lies_schluessel(n)) for n in namen) if k]
        if not aus:
            raise Fehler("not_available", "kein öffentlicher Schlüssel für OS-Updates eingebaut")
        return aus

    def _kopie(self, name, grenze, ziel_ordner):
        """Kopiert <download>/<name> nach ziel_ordner, ohne einem Verweis zu folgen. Nur eine normale Datei des
        Daemons mit einem einzigen Namen (kein harter Link auf fremde Dateien), höchstens grenze Bytes. Geprüft
        wird danach nur die Kopie: der Daemon kann das Original jederzeit ändern."""
        try:
            fd = os.open(os.path.join(self.download, name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        except FileNotFoundError:
            raise Fehler("not_possible", "%s fehlt im Download-Ordner" % name)
        except OSError as e:
            if e.errno == errno.ELOOP:
                raise Fehler("bad_package", "%s ist ein Verweis, keine Datei" % name)
            if e.errno == errno.EACCES:     # root ohne CAP_DAC_OVERRIDE liest nur, was die Rechte erlauben
                raise Fehler("not_possible", "%s nicht lesbar: der Daemon muss Downloads mit 0644 ablegen" % name)
            raise Fehler("bad_package", "%s nicht lesbar: %s" % (name, e.strerror))
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != self._besitzer():
                raise Fehler("bad_package", "%s ist keine normale Datei des Daemons" % name)
            if st.st_size > grenze:
                raise Fehler("bad_package", "%s zu groß (höchstens %d Bytes)" % (name, grenze))
            ziel = os.path.join(ziel_ordner, name)
            with os.fdopen(os.open(ziel, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                                   0o600), "wb") as aus:
                summe = 0
                while True:
                    stueck = os.read(fd, 65536)
                    if not stueck:
                        break
                    summe += len(stueck)
                    if summe > grenze:          # wächst die Datei beim Lesen
                        raise Fehler("bad_package", "%s zu groß (höchstens %d Bytes)" % (name, grenze))
                    aus.write(stueck)
            return ziel
        finally:
            os.close(fd)

    def _signatur(self, paket, signatur):
        """minisign prüft die Kopien mit jedem vertrauten Schlüssel (Signatur und signierten Kommentar)
        -> (version, kanal) aus dem signierten Kommentar. -H: nur das heutige Format (vorab gehasht, Standard seit
        minisign 0.11); -Q: Ausgabe ist nur der geprüfte Kommentar."""
        schluessel = self.schluessel()
        if not os.path.isfile(self.minisign):
            raise Fehler("not_available", "minisign fehlt")
        for _name, k in schluessel:
            rc, aus, _fehler = self.run([self.minisign, "-V", "-H", "-Q", "-P", k, "-m", paket, "-x", signatur], 60)
            if rc == 0:
                try:
                    return ospaket.lies_kommentar(aus)
                except ospaket.PaketFehler as e:
                    raise Fehler("bad_package", str(e))
        raise Fehler("bad_package", "Signatur fehlt, ist ungültig oder stammt von keinem vertrauten Schlüssel")

    def installieren(self, kanal):
        """Prüft Paket und Signatur aus dem Download-Ordner und entpackt eine neuere Version nach eingang/<version>;
        dort wartet sie auf den nächsten Neustart (Marke wartend). Erst der Starter holt sie dann nach versionen/:
        Dorthin darf dieser Dienst nicht schreiben, denn Code aus versionen/ läuft auch als root ohne Sandbox.
        kanal: eingestellter Kanal; stabil nimmt nur stabil signierte Pakete, vorschau (nur Profil dev) beide."""
        if kanal not in ospaket.KANAELE:
            raise Fehler("bad_params", "kanal: stabil oder vorschau")
        if kanal == "vorschau" and self._profil() != "dev":
            raise Fehler("not_possible", "den Kanal Vorschau gibt es nur im Profil dev")
        aktiv = self.aktiv()
        pruefung = os.path.join(self.ordner, "pruefung")
        shutil.rmtree(pruefung, ignore_errors=True)          # Rest eines abgebrochenen Laufs
        os.makedirs(self.ordner, mode=0o755, exist_ok=True)
        os.mkdir(pruefung, 0o700)
        try:
            paket = self._kopie(PAKET_DATEI, ospaket.MAX_PAKET, pruefung)
            signatur = self._kopie(SIGNATUR_DATEI, MAX_SIGNATUR, pruefung)
            version, signiert = self._signatur(paket, signatur)
            if kanal == "stabil" and signiert != "stabil":
                raise Fehler("not_possible", "Version %s ist für den Kanal %s signiert, eingestellt ist stabil"
                             % (version, signiert))
            if ospaket.ordnung(version) <= ospaket.ordnung(aktiv):
                raise Fehler("not_possible", "Version %s ist nicht neuer als die aktive Version %s" % (version, aktiv))
            z = self.zustand()
            if version in z["abgelehnt"]:
                raise Fehler("not_possible", "Version %s wurde schon einmal verlassen und wird nicht wieder "
                                             "installiert" % version)
            versionen, eingang = os.path.join(self.basis, "versionen"), os.path.join(self.basis, "eingang")
            alt = self.wartend()
            if os.path.lexists(os.path.join(versionen, version)) or os.path.lexists(os.path.join(eingang, version)):
                raise Fehler("not_possible", "Version %s %s" % (version, "wartet schon auf den Neustart"
                                                                if alt == version else "liegt schon vor"))
            if alt and ospaket.ordnung(version) < ospaket.ordnung(alt) and os.path.isdir(os.path.join(eingang, alt)):
                raise Fehler("not_possible", "Version %s ist älter als %s, die schon auf den Neustart wartet"
                             % (version, alt))
            try:
                erg = ospaket.entpacken(paket, eingang, version)
            except ospaket.PaketFehler as e:
                raise Fehler("bad_package", str(e)[:300])
            except ospaket.SpeichernFehlgeschlagen as e:      # Platte voll, E/A-Fehler: kein Fehler des Pakets
                raise Fehler("failed", str(e)[:300])
            try:
                self._marke("wartend", version + "\n")
            except BaseException:
                shutil.rmtree(erg["pfad"], ignore_errors=True)    # ohne Marke holte der Starter sie nie
                raise
            if alt and alt != version:
                # eine ältere, noch nicht aktive Version wartete: sie wird nie mehr gebraucht
                shutil.rmtree(os.path.join(eingang, alt), ignore_errors=True)
            log.info("OS-Version %s (Kanal %s) geprüft und entpackt, wartet auf den Neustart", version, signiert)
            return {"version": version, "kanal": signiert, "changelog": erg["changelog"], "dateien": erg["dateien"],
                    "bytes": erg["bytes"], "wirkt": "beim nächsten Neustart"}
        except Fehler as e:
            log.warning("OS-Paket abgelehnt: %s", e.meldung)
            raise
        finally:
            shutil.rmtree(pruefung, ignore_errors=True)


# --- Konto: Passwort des Geräts (Account-Manager H2) ------------------------------------------------------------
KONTO_ORDNER = "/var/lib/onehumanity-os/konto"      # StateDirectory der Unit: root, 0700
KONTO_DATEI = "passwort.json"
MAX_KONTO = 4096


class Konto:
    """Hash und Fehlversuche des Geräte-Passworts liegen nur hier: root, Ordner 0700, Datei 0600. Der Daemon
    (Benutzer one), die Kacheln und die Sperr-Seite sehen den Hash nie; sie können nur über die festen Befehle
    fragen, und jeder Versuch zählt (passwort.Versuche: nach 5 Fehlversuchen 30 s, wachsend bis 5 min, übersteht
    einen Neustart). Entfernen nur im Profil dev (im Profil user ist das Passwort Pflicht). uebernehmen nimmt ein
    Passwort aus der Zeit vor H2 (Eintrag aus sperre.json des Daemons), nur solange hier keins gesetzt ist – das
    gibt dem Daemon nicht mehr Macht als konto.setzen ohne altes Passwort.

    Verschlüsselter Speicher (H3, speicher.Speicher): Er hängt am Passwort. Das erste Passwort legt ihn an, das
    richtige Passwort öffnet ihn nach dem Start (oder legt ihn an, wenn das Passwort älter ist als H3), ein neues
    Passwort ändert erst den Schutz des Speichers und dann den Hash (geht der Hash nicht, kommt das alte zurück),
    Entfernen (nur dev) legt ihn beiseite, Abmelden (H6) schließt ihn (das nächste richtige Passwort öffnet ihn wieder).
    Scheitert etwas am Speicher, bleibt das Entsperren trotzdem möglich: Der Fehler steht im Stand (speicher.fehler),
    der Daemon nutzt den Speicher dann nicht."""

    def __init__(self, ordner=KONTO_ORDNER, profil=None, uhr=time.monotonic, wand=time.time, speicher=None):
        self.ordner = ordner
        self.datei = os.path.join(ordner, KONTO_DATEI)
        self.profil = profil                # None: ONEHUMANITY_PROFIL (EnvironmentFile der Unit)
        self.versuche = passwort.Versuche(uhr, wand)
        self.hash = None
        self.fehler = None
        self.speicher = speicher            # speicher.Speicher; None: ohne verschlüsselten Speicher (Tests, vor H3)
        self.speicher_fehler = None         # letzter Fehler am Speicher (für Einstellungen › Konto), sonst None
        self._laden()
        self._speicher_aufraeumen()

    def _profil(self):
        return self.profil if self.profil is not None else os.environ.get("ONEHUMANITY_PROFIL", "user")

    def _laden(self):
        try:
            fd = os.open(self.datei, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        except FileNotFoundError:
            return
        except OSError as e:
            self.fehler = "Passwort-Datei nicht lesbar: %s" % e.strerror
            log.error("%s", self.fehler)
            return
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(f.fileno())
            raw = f.read(MAX_KONTO + 1)
        try:
            if not stat.S_ISREG(st.st_mode) or len(raw) > MAX_KONTO:
                raise ValueError("keine normale Datei oder zu groß")
            d = json.loads(raw.decode("utf-8"))
            if not isinstance(d, dict) or type(d.get("version")) is not int or d["version"] != 1 or \
                    set(d) - {"version", "hash", "fehlversuche", "warten_bis"}:
                raise ValueError("Aufbau")
            if d.get("hash") is not None:
                passwort.pruefe_eintrag(d["hash"])
            passwort.pruefe_zaehler(d)
        except (ValueError, UnicodeDecodeError) as e:
            # Schreiben kann sie nur root. Ohne gültige Datei gilt: kein Passwort – im Profil user verlangt die
            # Einrichtung dann ein neues. Die kaputte Datei bleibt zur Ansicht liegen.
            self.fehler = "Passwort-Datei ungültig (%s) – kein Passwort gesetzt" % e
            log.error("%s", self.fehler)
            try:
                os.replace(self.datei, self.datei + ".ungueltig")
            except OSError:
                pass
            return
        self.hash = d.get("hash")
        self.versuche.laden(d)

    def _schreiben(self):
        d = {"version": 1}
        if self.hash is not None:
            d["hash"] = self.hash
        d.update(self.versuche.fuer_datei())
        try:
            os.makedirs(self.ordner, mode=0o700, exist_ok=True)
            tmp = self.datei + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(json.dumps(d, sort_keys=True).encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.datei)
        except OSError as e:
            raise Fehler("not_writable", "Passwort nicht gespeichert: %s" % (e.strerror or type(e).__name__))
        self.fehler = None

    def _zaehler_merken(self):
        try:
            self._schreiben()
        except Fehler as e:
            log.error("%s (der Zähler gilt weiter im Speicher)", e.meldung)

    def stand(self):
        d = {"passwort": self.hash is not None, "warten": self.versuche.warten(), "fehler": self.fehler}
        if self.speicher is not None:
            d["speicher"] = self._speicher_stand()
        return d

    # --- Verschlüsselter Speicher (H3) ----------------------------------------------------------------------------
    def _speicher_stand(self):
        try:
            s = self.speicher.stand()
        except speicher_mod.SpeicherFehler as e:
            s = {"verfuegbar": True, "da": False, "offen": False}
            log.error("Speicher: %s", e.meldung)
            return dict(s, fehler=e.meldung)
        return dict(s, fehler=self.speicher_fehler)

    def _speicher_aufraeumen(self):
        if self.speicher is not None:
            self.speicher.aufraeumen()

    def _speicher_tun(self, was, fn, *args):
        """Aktion am Speicher; ein Fehler bleibt im Stand stehen (und im Journal, ohne Passwort), wird nicht geworfen."""
        try:
            erg = fn(*args)
        except speicher_mod.SpeicherFehler as e:
            self.speicher_fehler = e.meldung
            log.error("Speicher (%s): %s", was, e.meldung)
            return None
        except OSError as e:
            self.speicher_fehler = "Speicher (%s): %s" % (was, e.strerror or type(e).__name__)
            log.error("%s", self.speicher_fehler)
            return None
        self.speicher_fehler = None
        return erg

    def _pruefen(self, pw):
        rest = self.versuche.warten()
        if rest > 0:
            raise Fehler("too_many_attempts", "Zu viele Versuche – noch %d s warten" % rest)
        if self.hash is None:
            return True
        if passwort.stimmt(pw, self.hash):
            if self.versuche.erfolg():
                self._zaehler_merken()
            return True
        self.versuche.fehler()
        log.warning("Falsches Passwort (%d. Fehlversuch in Folge)", self.versuche.fehlversuche)
        self._zaehler_merken()
        return False

    def pruefen(self, pw):
        """Ergebnis: Stand und "stimmt". Ohne Passwort stimmt alles; während der Wartezeit: too_many_attempts.
        Richtiges Passwort: Speicher öffnen (erstes Entsperren nach dem Start) bzw. anlegen (Passwort von vor H3)."""
        if pw is not None and not isinstance(pw, str):
            raise Fehler("bad_params", "passwort: Text erwartet")
        stimmt = self._pruefen(pw or "")         # zuerst prüfen: der Stand danach enthält die neue Wartezeit
        if stimmt and self.hash is not None and self.speicher is not None:
            # wie passwort.stimmt: NFC, sonst passte ein anders getipptes „ä“ zum Hash, aber nicht zu fscrypt
            self._speicher_tun("öffnen", self.speicher.oeffnen_oder_anlegen, unicodedata.normalize("NFC", pw))
        return dict(self.stand(), stimmt=stimmt)

    def _neues(self, neu):
        try:
            return passwort.neues(neu)
        except passwort.Ungueltig as e:
            raise Fehler(e.code, e.meldung)

    def _alt_pruefen(self, alt):
        if alt is not None and not isinstance(alt, str):
            raise Fehler("bad_params", "alt: Text erwartet")
        if self.hash is not None and not self._pruefen(alt):
            raise Fehler("wrong_password", "Bisheriges Passwort stimmt nicht")

    def setzen(self, neu, alt=None):
        neu = self._neues(neu)
        self._alt_pruefen(alt)
        vorher = self.hash
        # Erst der Schutz des Speichers (scheitert eher), dann der Hash. Sonst passte das neue Passwort nach einem
        # Fehler zum Hash, aber nicht zum Speicher, und die Anmeldungen ließen sich nach dem Neustart nicht öffnen.
        geaendert = False
        if vorher is not None and self.speicher is not None:
            alt_n = unicodedata.normalize("NFC", alt)
            try:
                geaendert = self.speicher.passwort_aendern(alt_n, neu)
            except speicher_mod.SpeicherFehler as e:
                if e.code != "wrong_key":
                    self.speicher_fehler = e.meldung
                    log.error("Speicher (Passwort ändern): %s", e.meldung)
                    raise Fehler("failed", "Passwort nicht geändert: %s" % e.meldung)
                # Der Speicher passt schon nicht mehr zum Passwort des Geräts (etwa nach einem Absturz mitten im
                # letzten Wechsel): Öffnen ließe er sich nie mehr. Unten legt _speicher_neu ihn beiseite und einen
                # neuen an – sonst ließe sich das Passwort nie mehr ändern.
                log.warning("Speicher passt nicht zum bisherigen Passwort: wird durch einen neuen ersetzt")
        self.hash = passwort.hash_neu(neu)
        try:
            self._schreiben()
        except Fehler:
            self.hash = vorher
            if geaendert:
                self._speicher_tun("Passwort zurück", self.speicher.passwort_aendern, neu, alt_n)
            raise
        if self.speicher is not None and not geaendert:
            # Erstes Passwort (oder eines von vor H3 ohne Speicher): jetzt anlegen. Scheitert das, versucht es das
            # nächste Entsperren noch einmal.
            self._speicher_tun("anlegen", self._speicher_neu, neu)
        log.info("Passwort des Geräts %s", "geändert" if vorher else "gesetzt")
        return self.stand()

    def _speicher_neu(self, pw):
        """Neuer Speicher mit diesem Passwort. Einen alten, den das bisherige Passwort nicht schützte (etwa nach einer
        kaputten Passwort-Datei), legt anlegen vorher beiseite."""
        if not self.speicher.verfuegbar():
            return False
        return self.speicher.anlegen(pw)

    def entfernen(self, alt=None):
        if self._profil() != "dev":
            raise Fehler("not_possible", "Im Profil user ist das Passwort Pflicht")
        self._alt_pruefen(alt)
        vorher = self.hash
        self.hash = None
        try:
            self._schreiben()
        except Fehler:
            self.hash = vorher
            raise
        if self.speicher is not None:
            # Ohne Passwort gibt es keinen Schutz für den Speicher: beiseite (Schlüssel-Metadaten vernichtet), den
            # Inhalt löscht der Daemon, den leeren Ordner aufraeumen.
            self._speicher_tun("entfernen", self.speicher.entfernen)
        log.info("Passwort des Geräts entfernt")
        return self.stand()

    def abmelden(self):
        """H6: Speicher schließen. Der Daemon hat vorher alle Kacheln beendet; ein Passwort braucht das nicht (zu geht
        immer, auf nur mit dem Passwort). -> Stand und "zu": "zu", "teilweise" (Dateien noch in Benutzung, steht dann
        auch in speicher.fehler) oder None (kein Speicher, oder er ließ sich nicht schließen: Fehler im Stand)."""
        zu = None
        if self.speicher is not None:
            zu = self._speicher_tun("schließen", self.speicher.schliessen)
            if zu == "teilweise":
                self.speicher_fehler = ("Beim Abmelden war der Speicher nur teilweise zu: Dateien darin waren noch in "
                                        "Benutzung. Ganz zu ist er erst nach einem Neustart.")
        return dict(self.stand(), zu=zu)

    def uebernehmen(self, eintrag):
        try:
            passwort.pruefe_eintrag(eintrag)
        except ValueError as e:
            raise Fehler("bad_params", str(e))
        if self.hash is not None:
            return dict(self.stand(), uebernommen=False)
        self.hash = dict(eintrag)
        try:
            self._schreiben()
        except Fehler:
            self.hash = None
            raise
        log.info("Passwort aus der Zeit vor H2 vom Daemon übernommen")
        return dict(self.stand(), uebernommen=True)


class Dienst:
    def __init__(self, ton=None, helligkeit=None, wlan=None, energie=None, zeit=None, startbild=None,
                 bluetooth=None, profil=None, update=None, konto=None):
        self.zeit = zeit or Zeit()
        self.ton = ton or Ton()
        self.helligkeit = helligkeit or Helligkeit()
        self.wlan = wlan or Wlan()
        self.energie = energie or Energie()
        self.profil = profil or Profil()
        self.startbild = startbild or Startbild()
        self.bluetooth = bluetooth or Bluetooth()
        self.update = update or Update()
        self.konto = konto or Konto(speicher=speicher_mod.Speicher())
        self._lock = threading.Lock()
        # Passwort (H2): eigene Sperre – Entsperren wartet nie hinter einem langen Befehl (WLAN verbinden, bis 30 s);
        # Versuche laufen nacheinander (PBKDF2 im Lock: kein paralleles Raten).
        self._konto_lock = threading.Lock()
        self._update_lock = threading.Lock()   # Prüfen und Entpacken dauert: hält die anderen Befehle nicht auf
        # Ohne die Sperre: Die Marken für den Starter schreiben nur ihre eigene Datei (atomar). Sie warten so nicht
        # hinter einem langen Befehl (WLAN verbinden, bis 30 s). Die Meldung beim Beenden des Daemons gibt nach 2,5 s
        # auf; verspätet geschrieben, gälte „sauber“ sonst für den nächsten Start.
        self.ohne_sperre = frozenset(("update.stabil", "update.sauber"))
        a = lambda d, *k: tuple(d.get(x) for x in k)  # noqa: E731
        # Name -> (erlaubte Argumente, Funktion)
        self.befehle = {
            "status": ((), lambda d: self.status()),
            "ton.setzen": (("prozent",), lambda d: self.ton.setzen(*a(d, "prozent"))),
            "ton.stumm": (("stumm",), lambda d: self.ton.stumm(*a(d, "stumm"))),
            "helligkeit.setzen": (("prozent",), lambda d: self.helligkeit.setzen(*a(d, "prozent"))),
            "wlan.netze": ((), lambda d: self.wlan.netze()),
            "wlan.verbinden": (("ssid", "passwort"), lambda d: self.wlan.verbinden(d.get("ssid"), d.get("passwort"))),
            "wlan.trennen": ((), lambda d: self.wlan.trennen()),
            "energie.neustart": ((), lambda d: self.energie.neustart()),
            "energie.ausschalten": ((), lambda d: self.energie.ausschalten()),
            "energie.profil": (("profil",), lambda d: self.profil.setzen(d.get("profil"))),
            "zeit.zone": (("zone",), lambda d: self.zeit.zone(d.get("zone"))),
            "zeit.synchronisieren": ((), lambda d: self.zeit.synchronisieren()),
            "startbild.ende": ((), lambda d: self.startbild.ende()),
            "bluetooth.status": ((), lambda d: self.bluetooth.status()),
            "bluetooth.schalten": (("an",), lambda d: self.bluetooth.schalten(d.get("an"))),
            "bluetooth.suchen": ((), lambda d: self.bluetooth.suchen()),
            "bluetooth.verbinden": (("adresse",), lambda d: self.bluetooth.verbinden(d.get("adresse"))),
            "bluetooth.trennen": (("adresse",), lambda d: self.bluetooth.trennen(d.get("adresse"))),
            "bluetooth.entfernen": (("adresse",), lambda d: self.bluetooth.entfernen(d.get("adresse"))),
            "update.stabil": (("version",), lambda d: self.update.stabil(d.get("version"))),
            "update.sauber": (("version",), lambda d: self.update.sauber(d.get("version"))),
            "update.zurueck": ((), lambda d: self.update.zurueck()),
            "update.stand": ((), lambda d: self.update.stand()),
            "update.installieren": (("kanal",), lambda d: self.update.installieren(d.get("kanal"))),
            "konto.stand": ((), lambda d: self.konto.stand()),
            "konto.pruefen": (("passwort",), lambda d: self.konto.pruefen(d.get("passwort"))),
            "konto.setzen": (("neu", "alt"), lambda d: self.konto.setzen(d.get("neu"), d.get("alt"))),
            "konto.entfernen": (("alt",), lambda d: self.konto.entfernen(d.get("alt"))),
            "konto.uebernehmen": (("hash",), lambda d: self.konto.uebernehmen(d.get("hash"))),
            "konto.abmelden": ((), lambda d: self.konto.abmelden()),
        }

    def status(self):
        out = {}
        for name, teil in (("ton", self.ton), ("helligkeit", self.helligkeit), ("wlan", self.wlan),
                           ("zeit", self.zeit), ("bluetooth", self.bluetooth), ("profil", self.profil)):
            try:
                out[name] = dict(teil.status(), verfuegbar=True)
            except Fehler as e:
                out[name] = {"verfuegbar": False, "meldung": e.meldung}
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                out[name] = {"verfuegbar": False, "meldung": "Fehler: %s" % type(e).__name__}
        return out

    def ausfuehren(self, anfrage):
        """Anfrage (dict) -> Antwort (dict). Wirft nie."""
        try:
            if not isinstance(anfrage, dict) or set(anfrage) - {"befehl", "args"}:
                raise Fehler("bad_request", "{\"befehl\": …, \"args\": {…}} erwartet")
            name, args = anfrage.get("befehl"), anfrage.get("args", {})
            if name not in self.befehle:
                raise Fehler("unknown_command", "unbekannter Befehl")
            erlaubt, fn = self.befehle[name]
            if not isinstance(args, dict) or set(args) - set(erlaubt):
                raise Fehler("bad_params", "unbekannte Argumente")
            if name in self.ohne_sperre:
                return {"ok": True, "ergebnis": fn(args)}
            sperre = (self._update_lock if name == "update.installieren" else
                      self._konto_lock if name.startswith("konto.") else self._lock)
            with sperre:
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
            # Protokoll ohne Werte (Passwort!): nur Befehl und Ergebnis
            log.info("%s: %s", anfrage.get("befehl") if isinstance(anfrage, dict) else "?",
                     "ok" if antwort.get("ok") else antwort.get("code"))
        self.wfile.write(json.dumps(antwort, ensure_ascii=False).encode("utf-8") + b"\n")


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, pfad, dienst, erlaubte_uid, gid):
        self.dienst, self.erlaubte_uid = dienst, erlaubte_uid
        if os.path.lexists(pfad):
            os.unlink(pfad)
        alt = os.umask(0o177)
        try:
            socketserver.UnixStreamServer.__init__(self, pfad, _Handler)
        finally:
            os.umask(alt)
        os.chown(pfad, 0, gid)
        os.chmod(pfad, 0o660)
        os.chown(os.path.dirname(pfad), 0, gid)     # Verzeichnis 0750 root:one


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s: %(message)s")
    benutzer = (argv or sys.argv[1:] or ["one"])[0]
    if os.getuid() != 0:
        log.error("muss als root laufen")
        return 2
    pw = pwd.getpwnam(benutzer)
    dienst = Dienst(update=Update(besitzer=pw.pw_uid))
    srv = Server(SOCKET, dienst, pw.pw_uid, pw.pw_gid)
    log.info("Einstellungs-Dienst bereit: %s (nur UID %d)", SOCKET, pw.pw_uid)

    def startbild_notfalls_beenden():
        # Rückfall: Kommt die Sitzung nicht hoch, wartete der Start sonst ewig auf Plymouth
        # (plymouth-quit-wait.service hat kein Zeitlimit, multi-user.target und die Konsolen hängen daran).
        try:
            if dienst.startbild.ende().get("beendet"):
                log.warning("Startbild nach %d s ohne Oberfläche beendet", STARTBILD_SPAETESTENS)
        except (Fehler, OSError, subprocess.SubprocessError) as e:
            log.error("Startbild nicht beendet: %s", e)
    t = threading.Timer(STARTBILD_SPAETESTENS, startbild_notfalls_beenden)
    t.daemon = True
    t.start()
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
