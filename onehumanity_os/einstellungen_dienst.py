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
  Energie     systemctl reboot / poweroff.
"""
from __future__ import annotations

import json
import logging
import os
import pwd
import re
import socket
import socketserver
import struct
import subprocess
import sys
import threading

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
        except OSError:
            return {"zone": "UTC"}
        teil = ziel.split("zoneinfo/", 1)
        zone = teil[1] if len(teil) == 2 else "UTC"
        return {"zone": "UTC" if zone in UTC_NAMEN else zone}

    def zone(self, zone):
        zone = pruefe_zone(zone, self.zoneinfo)
        code, aus = self.run(["timedatectl", "set-timezone", zone])
        if code != 0:
            raise Fehler("failed", "Zeitzone nicht gesetzt: %s" % aus.strip()[:200])
        return self.status()


# --- Befehle ----------------------------------------------------------------------
class Dienst:
    def __init__(self, ton=None, helligkeit=None, wlan=None, energie=None, zeit=None, startbild=None):
        self.zeit = zeit or Zeit()
        self.ton = ton or Ton()
        self.helligkeit = helligkeit or Helligkeit()
        self.wlan = wlan or Wlan()
        self.energie = energie or Energie()
        self.startbild = startbild or Startbild()
        self._lock = threading.Lock()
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
            "zeit.zone": (("zone",), lambda d: self.zeit.zone(d.get("zone"))),
            "startbild.ende": ((), lambda d: self.startbild.ende()),
        }

    def status(self):
        out = {}
        for name, teil in (("ton", self.ton), ("helligkeit", self.helligkeit), ("wlan", self.wlan),
                           ("zeit", self.zeit)):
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
            with self._lock:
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
    dienst = Dienst()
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
