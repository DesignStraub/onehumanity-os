"""Einstellungen (F5), Seite des Daemons.

- Systemänderungen (Ton, Helligkeit, WLAN, Energie) gibt der Daemon an den Einstellungs-Dienst weiter
  (einstellungen_dienst.py, root, Unix-Socket). Nur der Daemon spricht mit ihm; die Einstellungs-Kachel
  spricht nur mit dem Daemon.
- Eigene Einstellungen ohne root (Suchmaschine, Darstellung, Tastatur, Leiste) liegen in
  einstellungen.json im Zustandsverzeichnis. Die Zeitzone setzt der root-Dienst (timedatectl).
"""
from __future__ import annotations

import json
import logging
import os
import re
import socket
import threading
import time

from . import anzeige
from . import geraete
from . import leiste as LEISTE
from . import suche
from .core import ApiError
from .einstellungen_dienst import UTC_NAMEN

log = logging.getLogger("onehumanity_os.einstellungen")

DIENST_SOCKET = "/run/onehumanity-os-einstellungen/dienst.sock"
_CODES = {"not_available": 409, "not_possible": 409, "bad_params": 400, "unknown_command": 400, "bad_request": 400,
          "bad_peer": 403, "too_large": 400, "failed": 502, "bad_package": 422,
          # Passwort des Geräts (H2, Konto im Dienst)
          "bad_password": 400, "wrong_password": 403, "too_many_attempts": 429, "not_writable": 500,
          # Programm-Dienst (3i): Desktop-Programme ausgeschaltet, es läuft schon ein Vorgang; S2: Programm nicht
          # installiert, vom System nicht getragen (Gründe beim Installieren kommen als Fehler im Stand, nicht hier)
          "disabled": 409, "busy": 409, "not_found": 404, "not_supported": 422}


def dienst_befehl(socket_pfad, befehl, args=None, timeout=35.0, name="Einstellungs-Dienst"):
    """Ein Befehl an einen root-Dienst (eine JSON-Zeile hin, eine zurück). Fehler werden zu ApiError; der Dienst prüft
    jeden Wert selbst noch einmal. name steht in den eigenen Meldungen (auch für den Programm-Dienst, 3i)."""
    anfrage = json.dumps({"befehl": befehl, "args": args or {}}).encode("utf-8") + b"\n"
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(socket_pfad)
        s.sendall(anfrage)
        buf = b""
        while not buf.endswith(b"\n") and len(buf) < 256 * 1024:
            teil = s.recv(65536)
            if not teil:
                break
            buf += teil
    except OSError:
        raise ApiError(503, "service_unavailable", "%s nicht erreichbar" % name)
    finally:
        s.close()
    try:
        antwort = json.loads(buf.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % name)
    if not isinstance(antwort, dict):
        raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % name)
    if not antwort.get("ok"):
        code = str(antwort.get("code", "failed"))
        raise ApiError(_CODES.get(code, 502), code, str(antwort.get("meldung", "Fehler"))[:300])
    return antwort.get("ergebnis")


FARBE_RE = re.compile(r"^#[0-9a-f]{6}$")
# Vorschläge in der Kachel; jede andere Farbe #rrggbb ist auch erlaubt.
# Standard: Schwarz und Weiß (core.DESKTOP_BG, core.AKZENT) – jeweils zuerst.
HINTERGRUENDE = [("Schwarz", "#000000"), ("Graphit", "#1c1c1e"), ("Schiefer", "#3a3d45"), ("Weiß", "#ffffff"),
                 ("Nebel", "#e8e8ed"), ("Sand", "#ebe5da"), ("Salbei", "#dce4da"), ("Himmel", "#d9e3ee"),
                 ("Flieder", "#e3def0")]
AKZENTE = [("Weiß", "#ffffff"), ("Schwarz", "#000000"), ("Blau", "#0a84ff"), ("Lila", "#8944ab"),
           ("Rosa", "#e0457b"), ("Rot", "#ff453a"), ("Orange", "#ff9f0a"), ("Grün", "#30d158")]
ABSTAENDE = (0, 4, 8, 12, 16, 24)
# xkb-Namen (in Debian unter /usr/share/X11/xkb/symbols, in der VM geprüft)
TASTATUREN = [("de", "Deutsch"), ("ch", "Deutsch (Schweiz)"), ("at", "Deutsch (Österreich)"),
              ("us", "Englisch (USA)"), ("gb", "Englisch (UK)"), ("fr", "Französisch"), ("es", "Spanisch"),
              ("it", "Italienisch"), ("nl", "Niederländisch"), ("pl", "Polnisch"), ("tr", "Türkisch")]
# Sprache der Oberfläche (Leiste, Seiten des Daemons; shell/texte.js). Standard: Deutsch.
SPRACHEN = [("de", "Deutsch"), ("en", "English")]
STANDARD_SPRACHE = "de"
SCHLUESSEL = ("suchmaschine", "hintergrund", "akzent", "abstand", "tastatur", "leiste", "sprache", "browser_cache",
              "energie_profil", "bildschirm_aus", "stromsparen", "groesse")
# Energie (S0 aus Stromsparen): Profil wie im Einstellungs-Dienst; Bildschirm aus nach … Minuten (0 = nie),
# gedimmt wird nach der halben Zeit.
ENERGIE_PROFILE = [("sparen", "Sparen"), ("ausgeglichen", "Ausgeglichen"), ("leistung", "Leistung")]
BILDSCHIRM_AUS_MINUTEN = (0, 1, 2, 5, 10, 15, 30)
STANDARD_BILDSCHIRM_AUS = 10
# Stromsparen (3f, S1): wirkt bei "an" immer, bei "automatisch" nur im Akkubetrieb eines Laptops (geraete.stromlage)
STROMSPAREN = ("aus", "an", "automatisch")
STANDARD_STROMSPAREN = "automatisch"
# Bereiche der Einstellungs-Kachel (Seitenleiste); die Leiste springt mit einstellungen.oeffnen(bereich) dorthin.
BEREICHE = ("netz", "bluetooth", "ton", "darstellung", "leiste", "sperre", "konto", "energie", "sprache", "suche",
            "dateien", "programme", "updates", "info")
ZONE_TAB = "/usr/share/zoneinfo/zone1970.tab"
MAX_DATEI = 16384               # einstellungen.json (heute < 1 KB)
_ZONE_NAME_RE = re.compile(r"^[A-Za-z0-9_+-]{1,32}(/[A-Za-z0-9_+-]{1,32}){0,2}$")


def pruefe(obj):
    """Werte aus einstellungen.json oder einem Befehl prüfen. Rückgabe: geprüftes dict; wirft ValueError."""
    if not isinstance(obj, dict) or set(obj) - set(SCHLUESSEL):
        raise ValueError("unbekannte Schlüssel")
    if "suchmaschine" in obj and obj["suchmaschine"] not in suche.SUCHMASCHINEN:
        raise ValueError("unbekannte Suchmaschine")
    for k in ("hintergrund", "akzent"):
        if k in obj and not (isinstance(obj[k], str) and FARBE_RE.match(obj[k])):
            raise ValueError("%s: Farbe #rrggbb erwartet" % k)
    if "abstand" in obj and obj["abstand"] not in ABSTAENDE:
        raise ValueError("abstand: einer von %s" % (ABSTAENDE,))
    if "tastatur" in obj and obj["tastatur"] not in dict(TASTATUREN):
        raise ValueError("unbekannte Tastaturbelegung")
    if "sprache" in obj and (not isinstance(obj["sprache"], str) or obj["sprache"] not in dict(SPRACHEN)):
        raise ValueError("unbekannte Sprache")
    if "abstand" in obj and isinstance(obj["abstand"], bool):
        raise ValueError("abstand: Zahl erwartet")
    if "browser_cache" in obj and not isinstance(obj["browser_cache"], bool):
        raise ValueError("browser_cache: true oder false erwartet")
    if "energie_profil" in obj and obj["energie_profil"] not in dict(ENERGIE_PROFILE):
        raise ValueError("energie_profil: sparen, ausgeglichen oder leistung")
    if "bildschirm_aus" in obj and (isinstance(obj["bildschirm_aus"], bool) or
                                    obj["bildschirm_aus"] not in BILDSCHIRM_AUS_MINUTEN):
        raise ValueError("bildschirm_aus: eine von %s Minuten" % (BILDSCHIRM_AUS_MINUTEN,))
    if "stromsparen" in obj and obj["stromsparen"] not in STROMSPAREN:
        raise ValueError("stromsparen: aus, an oder automatisch")
    if "groesse" in obj and not anzeige.gueltig(obj["groesse"]):
        raise ValueError("groesse: auto, 100, 125, 150 oder 200")
    aus = dict(obj)
    if "leiste" in obj:
        aus["leiste"] = LEISTE.pruefe(obj["leiste"])
    return aus


# Stärkere Maßnahmen (3f, S5): nur solange Stromsparen wirkt und das Gerät am Akku läuft
STARK_BILDSCHIRM_AUS = 2      # Minuten bis "Bildschirm aus", gedimmt nach der halben Zeit
STARK_HELLIGKEIT = 20         # Prozentpunkte weniger, mindestens 5 % (wie helligkeit.setzen)


def bildschirm_aus_wirksam(minuten, stark):
    """Reine Funktion (S5): Minuten bis "Bildschirm aus" (0 = nie). Mit den stärkeren Maßnahmen höchstens
    STARK_BILDSCHIRM_AUS, auch statt "nie"; eine kürzere eigene Einstellung bleibt."""
    if not stark:
        return minuten
    return STARK_BILDSCHIRM_AUS if not minuten else min(minuten, STARK_BILDSCHIRM_AUS)


def stark_helligkeit(prozent):
    """Reine Funktion (S5): Helligkeit mit den stärkeren Maßnahmen."""
    return max(5, int(prozent) - STARK_HELLIGKEIT)


# Was die stärkeren Maßnahmen umgestellt und noch nicht zurückgenommen haben. Überlebt einen Neustart des Daemons
# und des Geräts (sysfs und systemd-backlight behalten die Helligkeit): sonst würde sie nach jedem Neustart am Akku
# noch einmal sinken, und am Netzteil käme der eigene Wert nicht zurück.
STARK_DATEI = "stromsparen-stark.json"
MAX_STARK_DATEI = 1024


def stark_laden(pfad):
    """(Profil vorher oder None, (Helligkeit vorher, gesetzt) oder None) aus STARK_DATEI. Fehlt die Datei oder ist
    sie ungültig: (None, None), ungültig mit Warnung."""
    try:
        fd = os.open(pfad, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None, None
    except OSError as e:
        log.warning("%s nicht lesbar: %s", STARK_DATEI, e.strerror)
        return None, None
    with os.fdopen(fd, "rb") as f:
        raw = f.read(MAX_STARK_DATEI + 1)
    try:
        obj = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_STARK_DATEI else None
        if not isinstance(obj, dict) or set(obj) - {"profil", "helligkeit"}:
            raise ValueError("unbekannter Inhalt")
        profil = obj.get("profil")
        if profil is not None and profil not in dict(ENERGIE_PROFILE):
            raise ValueError("profil")
        hell = obj.get("helligkeit")
        if hell is not None:
            if not (isinstance(hell, list) and len(hell) == 2
                    and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 100 for x in hell)):
                raise ValueError("helligkeit")
            hell = (hell[0], hell[1])
        return profil, hell
    except (ValueError, UnicodeDecodeError) as e:
        log.warning("%s ungültig, nicht beachtet: %s", STARK_DATEI, e)
        return None, None


def stromsparen_stand(modus, strom):
    """Reine Funktion (3f): Einstellung und Stromlage (geraete.stromlage) -> Stand fürs Stromsparen.
    wirksam: "an", oder "automatisch" im Akkubetrieb (PLAN.md 3zj, entschieden am 21.12.: Standardmäßig laufen alle
    Fenster frei wie im Browser, auch am Netzteil und in einer VM; von 3ze bis dahin sparte „automatisch“ auch dort).
    stark: wirksam und Akkubetrieb (die stärkeren Maßnahmen). grund (für die Zeile in den Einstellungen): aus | an |
    akkubetrieb (beide wirksam) | netzteil (Laptop am Netzteil) | vm | kein_akku | kein_laptop (automatisch, aus)."""
    akkubetrieb = bool(strom.get("akkubetrieb"))
    if modus == "aus":
        grund = "aus"
    elif akkubetrieb:
        grund = "akkubetrieb"            # an oder automatisch: alle Maßnahmen, dazu die stärkeren
    elif modus == "an":
        grund = "an"
    elif strom.get("laptop"):
        grund = "netzteil"               # automatisch: wirkt erst, wenn der Laptop mit Akku läuft
    elif strom.get("vm"):
        grund = "vm"
    elif not strom.get("systemakku"):
        grund = "kein_akku"
    else:
        grund = "kein_laptop"
    wirksam = grund in ("akkubetrieb", "an")
    return {"modus": modus, "wirksam": wirksam, "stark": wirksam and akkubetrieb, "grund": grund,
            "laptop": bool(strom.get("laptop")), "netzteil": not akkubetrieb}


def _gespeichert(state_dir):
    """Werte aus einstellungen.json schon vor dem Core (Sway-Konfiguration, erste Kacheln). Fehlt die Datei
    oder ist sie ungültig: {} – die Prüfung mit Meldung macht später Einstellungen._laden."""
    try:
        fd = os.open(os.path.join(state_dir, "einstellungen.json"), os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            raw = f.read(MAX_DATEI + 1)
        return pruefe(json.loads(raw.decode("utf-8"))) if len(raw) <= MAX_DATEI else {}
    except (OSError, ValueError, UnicodeDecodeError):
        return {}


def gespeicherte_farben(state_dir, bg="#000000", akzent="#ffffff"):
    """(Hintergrund, Akzent) – schon vor dem Start von Sway (erste Konfiguration)."""
    werte = _gespeichert(state_dir)
    return werte.get("hintergrund", bg), werte.get("akzent", akzent)


def browser_cache_an(state_dir):
    """Browser-Cache auf der Platte erlaubt? (Standard: ja) – vor dem Wiederherstellen der ersten Kacheln."""
    return _gespeichert(state_dir).get("browser_cache", True)


def zeitzone_lokal(pfad="/etc/localtime"):
    """Zeitzone des Systems aus dem Ziel von /etc/localtime (timedatectl setzt diesen Link), ohne root.
    Für die Uhr der Leiste: Die Webview liest die Zone nur beim Start, die Leiste formatiert deshalb
    selbst mit dieser Zone (Intl.DateTimeFormat timeZone). None, wenn unbekannt."""
    try:
        ziel = os.readlink(pfad)
    except OSError:
        return None
    i = ziel.find("zoneinfo/")
    if i < 0:
        return None
    zone = ziel[i + len("zoneinfo/"):]
    if zone in UTC_NAMEN:
        return "UTC"                 # derselbe Name wie in der Liste (zeitzonen) und beim Dienst
    return zone if _ZONE_NAME_RE.match(zone) and ".." not in zone else None


def _zone_tab(pfad):
    """Zeilen aus zone1970.tab als (Länderkürzel, Zone); fehlt die Datei: keine."""
    try:
        with open(pfad, encoding="utf-8") as f:
            for zeile in f:
                if zeile.startswith("#"):
                    continue
                teile = zeile.rstrip("\n").split("\t")
                if len(teile) >= 3:
                    yield teile[0], teile[2]
    except OSError:
        return


def zeitzonen(pfad=ZONE_TAB):
    """Zeitzonen aus tzdata (zone1970.tab, Spalte 3) plus UTC, sortiert."""
    return sorted({"UTC"} | {zone for _c, zone in _zone_tab(pfad)})


_LAND_RE = re.compile(r"^[A-Z]{2}$")


def zeitzonen_laender(pfad=ZONE_TAB):
    """Länder je Zone aus zone1970.tab (Spalte 1, ISO 3166, das eigene zuerst: "DE,DK,NO,SE,SJ" für
    Europe/Berlin) -> {Zone: [Kürzel]}. Die Seiten zeigen damit das Land und finden eine Zone auch über ein Land, das
    keine eigene hat (Dänemark: Europe/Berlin; PLAN.md 3zh). Ungültige Kürzel fallen weg."""
    aus = {}
    for codes, zone in _zone_tab(pfad):
        gut = [c for c in codes.split(",") if _LAND_RE.match(c)]
        if gut:
            aus[zone] = gut
    return aus


def _lies(pfad, n=4096):
    try:
        with open(pfad, "rb") as f:
            return f.read(n).decode("utf-8", "replace")
    except OSError:
        return ""


def system_info(heim=None):
    """Nur lesend, ohne root: Name, Debian, Kernel, Gerät, Speicher, Laufzeit, Updates."""
    os_rel = dict(l.split("=", 1) for l in _lies("/etc/os-release").splitlines() if "=" in l)
    mem = {}
    for l in _lies("/proc/meminfo").splitlines():
        teile = l.split()
        if len(teile) >= 2 and teile[1].isdigit():
            mem[teile[0].rstrip(":")] = int(teile[1]) * 1024
    geraet = (_lies("/proc/device-tree/model") or _lies("/sys/class/dmi/id/product_name")).strip("\x00\n ")
    try:
        st = os.statvfs(heim or os.path.expanduser("~"))
        platte = {"frei": st.f_bavail * st.f_frsize, "gesamt": st.f_blocks * st.f_frsize}
    except OSError:
        platte = None
    try:
        laufzeit = int(float(_lies("/proc/uptime").split()[0]))
    except (IndexError, ValueError):
        laufzeit = None
    stamp = None
    for p in ("/var/lib/apt/periodic/upgrade-stamp", "/var/lib/apt/periodic/update-success-stamp"):
        try:
            stamp = max(stamp or 0, int(os.stat(p).st_mtime))
        except OSError:
            pass
    auto = "Unattended-Upgrade \"1\"" in _lies("/etc/apt/apt.conf.d/20auto-upgrades")
    u = os.uname()
    return {"name": "One Humanity OS", "basis": os_rel.get("PRETTY_NAME", "").strip('"') or None,
            "kernel": u.release, "architektur": u.machine, "geraet": geraet or None,
            "cpus": os.cpu_count(), "speicher": {"gesamt": mem.get("MemTotal"), "frei": mem.get("MemAvailable")},
            "platte": platte, "laufzeit": laufzeit,
            "updates": {"automatisch": auto, "zuletzt": stamp}}


class Einstellungen:
    def __init__(self, core, state_dir, socket_pfad=DIENST_SOCKET, timeout=35.0, zone_tab=ZONE_TAB, strom_pfade=None):
        self.core = core
        self.pfad = os.path.join(state_dir, "einstellungen.json")
        self.socket_pfad = socket_pfad
        self.timeout = timeout
        self.zone_tab = zone_tab
        self._lock = threading.Lock()
        self.werte = {}              # nur gesetzte Werte; fehlende = Standard
        self.fehler = None
        self._auto = {}              # Größe: {Ausgabe: Automatik in Prozent}, beim Setzen der Skalierung bestimmt
        self._laden()
        # Stärkere Maßnahmen (S5): Nur der Thread des Gerätestatus schaltet um (_stark_pruefen). Profil und Helligkeit
        # setzt ein eigener Thread, der immer den neuesten Stand umsetzt (_stark_dienst).
        self.stark = None               # None: noch nicht geprüft, der erste Takt entscheidet immer
        self.stark_pfad = os.path.join(state_dir, STARK_DATEI)
        # Profil vor "Sparen" und (Helligkeit vorher, gesetzt), je None: nicht umgestellt (gemerkt in STARK_DATEI)
        self._vor_stark_profil, self._vor_stark_hell = stark_laden(self.stark_pfad)
        self._stark_lock = threading.Lock()
        # Gerätestatus für die Leiste (Akku, Netz, Bluetooth, Ton); starten() erst, wenn der Daemon läuft.
        # strom_pfade: nur Testschalter (Profil dev), Stromquellen und Gehäuse aus einem Ordner der Tests.
        self.geraete = geraete.Status(core.notify, dienst=self.dienst, nach_lesen=self._stark_pruefen,
                                      **(strom_pfade or {}))
        # Sprung in einen Bereich der Kachel (Klick auf ein Symbol der Leiste): Nummer + Name, Long-Poll der Seite
        self._bereich = (0, None)
        self._bereich_cond = threading.Condition()
        # Dimmen (S0): Hintergrundbeleuchtung da? (erst nach der ersten Antwort des Dienstes bekannt)
        self._hellig_da = False
        self._dimm_soll = False      # gewünscht: gedimmt? Der Thread setzt immer den neuesten Wunsch um.
        self._vor_dimmen = None      # Helligkeit vor dem Dimmen (None = nicht gedimmt)
        self._dimm_lock = threading.Lock()

    @property
    def suchmaschine(self):
        return self.werte.get("suchmaschine", suche.STANDARD_SUCHMASCHINE)

    @property
    def sprache(self):
        return self.werte.get("sprache", STANDARD_SPRACHE)

    def sprache_zustand(self):
        """Teil von GET /api/state: Die Leiste und die Seiten folgen einer Änderung sofort."""
        return self.sprache

    def sprache_setzen(self, sprache):
        if sprache not in dict(SPRACHEN):
            raise ApiError(400, "bad_params", "unbekannte Sprache")
        self._setzen({"sprache": sprache})
        self.core.notify()
        return {"sprache": sprache}

    def _laden(self):
        try:
            fd = os.open(self.pfad, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return
        except OSError as e:
            self.fehler = "einstellungen.json nicht lesbar: %s" % e.strerror
            return
        with os.fdopen(fd, "rb") as f:
            raw = f.read(MAX_DATEI + 1)
        if len(raw) > MAX_DATEI:
            self.fehler = "einstellungen.json ungültig – größer als %d Bytes" % MAX_DATEI
            return
        try:
            self.werte = pruefe(json.loads(raw.decode("utf-8")))
        except (ValueError, UnicodeDecodeError) as e:
            self.fehler = "einstellungen.json ungültig – %s" % e
            return
        # Leiste: Eine Anordnung von vor der Fensterliste (8.12. abends) gilt nicht mehr (leiste.angleichen); beim
        # nächsten Speichern fällt sie auch aus der Datei
        if "leiste" in self.werte:
            self.werte["leiste"] = LEISTE.angleichen(self.werte["leiste"])

    def _schreiben(self):
        data = json.dumps(self.werte, sort_keys=True).encode("utf-8")
        tmp = self.pfad + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, self.pfad)

    def _setzen(self, neu):
        try:
            pruefe(neu)
        except ValueError as e:
            raise ApiError(400, "bad_params", str(e))
        with self._lock:
            self.werte.update(neu)
            self._schreiben()

    def anwenden(self):
        """Beim Start: gespeicherte Darstellung und Tastatur an Core und Compositor geben.
        (Die Größe der Anzeige holt sich der Core selbst über skala_fuer, bevor er Leiste und Fenster startet.)"""
        w = self.werte
        if any(k in w for k in ("hintergrund", "akzent", "abstand")):
            self.core.set_darstellung(w.get("hintergrund"), w.get("akzent"), w.get("abstand"))
        if "tastatur" in w:
            self.core.comp.set_keyboard(w["tastatur"])
        self.core.bildschirm_aus_setzen(60 * bildschirm_aus_wirksam(self.bildschirm_aus, self.stark))
        self.core.helligkeit_dimmen = self.helligkeit_dimmen
        self.core.leiste_ausblenden_setzen(self.leiste()["ausblenden"])
        self.core.leiste_rand_setzen(self.leiste()["rand"])
        threading.Thread(target=self._start_energie, name="energie", daemon=True).start()

    def _start_energie(self):
        self._dimmen_vorbereiten()
        if "energie_profil" in self.werte:
            self._profil_anwenden()

    # --- Dimmen über die Hintergrundbeleuchtung (S0); ohne sie dimmt die Ebene mit einer Fläche ----------
    def _dimmen_vorbereiten(self, versuche=6, pause=5.0):
        for i in range(versuche):
            try:
                st = self.dienst("status").get("helligkeit") or {}
                self._hellig_da = bool(st.get("verfuegbar"))
                return
            except ApiError:
                time.sleep(pause)

    def helligkeit_dimmen(self, an):
        """Haken für den Kern (on_dimmen, wach): True, wenn die Hintergrundbeleuchtung das Dimmen übernimmt.
        Kehrt sofort zurück (der Kern hält dabei sein Lock); den Dienst fragt ein eigener Thread. Der setzt den
        zuletzt gewünschten Zustand um: Kommen Dimmen und Wecken fast gleichzeitig, bleibt es nicht dunkel, egal
        welcher Thread zuerst läuft."""
        if not self._hellig_da:
            return False
        self._dimm_soll = bool(an)
        threading.Thread(target=self._dimmen, name="dimmen", daemon=True).start()
        return True

    def _dimmen(self, an=None):
        with self._dimm_lock:
            if an is not None:
                self._dimm_soll = bool(an)
            try:
                if self._dimm_soll and self._vor_dimmen is None:
                    jetzt = int(self.dienst("status")["helligkeit"]["prozent"])
                    self.dienst("helligkeit.setzen", {"prozent": max(5, jetzt * 3 // 10)})
                    self._vor_dimmen = jetzt
                elif not self._dimm_soll and self._vor_dimmen is not None:
                    self.dienst("helligkeit.setzen", {"prozent": self._vor_dimmen})
                    self._vor_dimmen = None
            except (ApiError, KeyError, TypeError, ValueError) as e:
                log.warning("Dimmen über die Hintergrundbeleuchtung: %s", e)

    def _profil_anwenden(self, versuche=6, pause=5.0):
        """Gespeichertes Energie-Profil nach dem Start setzen (sysfs vergisst es beim Neustart). Der Einstellungs-
        Dienst startet unabhängig vom Daemon: bis zu versuche-mal warten. Ohne Profil auf dem Gerät: nichts. Gelten
        gerade die stärkeren Maßnahmen, setzen sie "Sparen" (_stark_profil); das gespeicherte kommt am Netzteil."""
        for i in range(versuche):
            with self._stark_lock:          # nie zwischen die stärkeren Maßnahmen (_stark_dienst)
                if self.stark:
                    return
                try:
                    self.dienst("energie.profil", {"profil": self.werte["energie_profil"]})
                    return
                except ApiError as e:
                    if e.code != "service_unavailable":
                        if e.code != "not_available":
                            log.warning("Energie-Profil nicht gesetzt: %s", e.message)
                        return
            time.sleep(pause)
        log.warning("Energie-Profil nicht gesetzt: Einstellungs-Dienst nicht erreichbar")

    @property
    def bildschirm_aus(self):
        return self.werte.get("bildschirm_aus", STANDARD_BILDSCHIRM_AUS)

    def energieprofil_setzen(self, profil):
        if profil not in dict(ENERGIE_PROFILE):
            raise ApiError(400, "bad_params", "profil: sparen, ausgeglichen oder leistung")
        erg = self.dienst("energie.profil", {"profil": profil})
        self._setzen({"energie_profil": profil})
        return erg

    def bildschirm_aus_setzen(self, minuten):
        if isinstance(minuten, bool) or minuten not in BILDSCHIRM_AUS_MINUTEN:
            raise ApiError(400, "bad_params", "minuten: eine von %s" % (BILDSCHIRM_AUS_MINUTEN,))
        self._setzen({"bildschirm_aus": minuten})
        self.core.bildschirm_aus_setzen(60 * bildschirm_aus_wirksam(minuten, self.stark))
        return {"bildschirm_aus": minuten}

    @property
    def stromsparen(self):
        return self.werte.get("stromsparen", STANDARD_STROMSPAREN)

    def stromsparen_zustand(self):
        """Teil von GET /api/state (Feld "stromsparen") und Quelle der Variablen stromsparen und netzteil."""
        return stromsparen_stand(self.stromsparen, self.geraete.wert()["strom"])

    def stromsparen_setzen(self, modus):
        if not isinstance(modus, str) or modus not in STROMSPAREN:
            raise ApiError(400, "bad_params", "modus: aus, an oder automatisch")
        self._setzen({"stromsparen": modus})
        self.core.notify()
        self.geraete.wecken()           # stärkere Maßnahmen gleich neu entscheiden (_stark_pruefen)
        return self.stromsparen_zustand()

    # --- Stärkere Maßnahmen im Akkubetrieb (S5) --------------------------------------------------------------
    def _stark_pruefen(self):
        """Im Takt des Gerätestatus, nur dieser Thread schaltet um: stärkere Maßnahmen an oder aus. "Bildschirm aus"
        gleich hier (Kern), Profil und Helligkeit im eigenen Thread (Einstellungs-Dienst, kann dauern). Der erste Takt
        nach dem Start entscheidet immer: Am Netzteil nimmt er zurück, was vor dem Neustart umgestellt war."""
        stark = bool(self.stromsparen_zustand()["stark"])
        if stark == self.stark:
            return
        vorher, self.stark = self.stark, stark
        if stark or vorher:
            log.info("Stärkere Maßnahmen (Stromsparen im Akkubetrieb): %s", "an" if stark else "aus")
        minuten = self.bildschirm_aus
        if bildschirm_aus_wirksam(minuten, stark) != bildschirm_aus_wirksam(minuten, vorher):
            self.core.bildschirm_aus_setzen(60 * bildschirm_aus_wirksam(minuten, stark))
        threading.Thread(target=self._stark_dienst, name="stark", daemon=True).start()

    def _stark_dienst(self, versuche=6, pause=5.0):
        """Profil "Sparen" und Helligkeit −20 setzen oder zurücknehmen, immer für den neuesten Stand. Was der Nutzer
        inzwischen selbst geändert hat, bleibt. Der Einstellungs-Dienst startet unabhängig vom Daemon: bis zu
        versuche-mal warten. Auf echter Hardware UNGETESTET (die VM hat weder Profile noch Hintergrundbeleuchtung)."""
        with self._stark_lock:
            soll = self.stark
            if not soll and self._vor_stark_profil is None and self._vor_stark_hell is None:
                return                                  # nichts umgestellt, nichts zurückzunehmen
            st = fehler = None
            for i in range(versuche):
                if i:
                    time.sleep(pause)
                if self.stark != soll:
                    return                              # neuer Stand: den setzt der nächste Thread um
                try:
                    st = self.dienst("status")
                    break
                except ApiError as e:
                    fehler = e
                    if e.code != "service_unavailable":
                        break
            if st is None:
                log.warning("Stärkere Maßnahmen: %s", fehler.message)
                return
            for teil, f in (("profil", self._stark_profil), ("helligkeit", self._stark_helligkeit)):
                try:
                    f(soll, st.get(teil) or {})
                except (ApiError, KeyError, TypeError, ValueError) as e:
                    log.warning("Stärkere Maßnahmen, %s: %s", teil, e)

    def _stark_profil(self, soll, p):
        """Am Akku "Sparen", auch nach einem Neustart (sysfs vergisst das Profil). Am Netzteil zurück: das gespeicherte
        Profil, sonst das von vorher. Hat der Nutzer inzwischen selbst eins gewählt, bleibt es."""
        if not p.get("verfuegbar") or "sparen" not in (p.get("profile") or []):
            return
        jetzt = p.get("profil")
        if soll:
            if self._vor_stark_profil is None:
                self._vor_stark_profil = jetzt if jetzt in dict(ENERGIE_PROFILE) else "ausgeglichen"
                self._stark_merken()
            if jetzt != "sparen":
                self.dienst("energie.profil", {"profil": "sparen"})
        elif self._vor_stark_profil is not None:
            zurueck = self.werte.get("energie_profil") or self._vor_stark_profil
            self._vor_stark_profil = None
            self._stark_merken()
            if jetzt == "sparen" and zurueck != "sparen":     # sonst inzwischen selbst gewählt: so lassen
                self.dienst("energie.profil", {"profil": zurueck})

    def _stark_helligkeit(self, soll, h):
        """Am Akku −20 Prozentpunkte, einmal je Akkubetrieb, auch über einen Neustart hinweg (STARK_DATEI). Am
        Netzteil der Wert von vorher, außer der Nutzer hat inzwischen selbst etwas eingestellt."""
        if not h.get("verfuegbar"):
            return
        with self._dimm_lock:
            # Gedimmt (S0)? Dann zählt die Helligkeit, die das Wecken zurückbringt, und nur die ändert sich.
            gedimmt = self._vor_dimmen is not None
            jetzt = self._vor_dimmen if gedimmt else int(self.dienst("status")["helligkeit"]["prozent"])
            if soll and self._vor_stark_hell is None:
                neu = stark_helligkeit(jetzt)
                self._vor_stark_hell = (jetzt, neu)
                self._stark_merken()
            elif not soll and self._vor_stark_hell is not None:
                (vorher, gesetzt), self._vor_stark_hell = self._vor_stark_hell, None
                self._stark_merken()
                if jetzt != gesetzt:
                    return                    # inzwischen selbst eingestellt: so lassen
                neu = vorher
            else:
                return
            if gedimmt:
                self._vor_dimmen = neu
            else:
                self.dienst("helligkeit.setzen", {"prozent": neu})

    def _stark_merken(self):
        """Umstellungen der stärkeren Maßnahmen in STARK_DATEI festhalten (0600); nichts mehr umgestellt: Datei weg."""
        daten = {}
        if self._vor_stark_profil is not None:
            daten["profil"] = self._vor_stark_profil
        if self._vor_stark_hell is not None:
            daten["helligkeit"] = list(self._vor_stark_hell)
        try:
            if not daten:
                if os.path.lexists(self.stark_pfad):
                    os.unlink(self.stark_pfad)
                return
            tmp = self.stark_pfad + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(json.dumps(daten, sort_keys=True).encode("utf-8"))
            os.replace(tmp, self.stark_pfad)
        except OSError as e:
            log.warning("Stärkere Maßnahmen nicht gemerkt: %s", e)

    def suchmaschine_setzen(self, name):
        if name not in suche.SUCHMASCHINEN:
            raise ApiError(400, "bad_params", "unbekannte Suchmaschine")
        self._setzen({"suchmaschine": name})
        self.core.notify()
        return {"suchmaschine": name}

    def darstellung_setzen(self, hintergrund=None, akzent=None, abstand=None):
        neu = {k: v for k, v in (("hintergrund", hintergrund), ("akzent", akzent), ("abstand", abstand))
               if v is not None}
        if not neu:
            raise ApiError(400, "bad_params", "hintergrund, akzent oder abstand angeben")
        if "hintergrund" in neu or "akzent" in neu:
            for k in ("hintergrund", "akzent"):
                if k in neu:
                    neu[k] = neu[k].lower()
        try:
            pruefe(neu)
            self.core.set_darstellung(neu.get("hintergrund"), neu.get("akzent"), neu.get("abstand"))
        except ValueError as e:
            raise ApiError(400, "bad_params", str(e))
        self._setzen(neu)
        return self.darstellung()

    def darstellung(self):
        return {"hintergrund": self.core.bg, "akzent": self.core.akzent, "abstand": self.core.gap}

    # --- Größe der Anzeige (Skalierung, anzeige.py) -----------------------------------
    @property
    def groesse(self):
        return self.werte.get("groesse", anzeige.STANDARD)

    def skala_fuer(self, name, px, basis=anzeige.DRM):
        """Für core.skala: Faktor der Ausgabe nach der Einstellung „Größe“. Die Automatik rechnet mit der Auflösung
        (px, vom Compositor) und der Bildgröße aus dem EDID; ohne beides 100 %."""
        auto = anzeige.auto_stufe(px, anzeige.edid_mm(anzeige.edid_lesen(name, basis)))
        self._auto[name] = auto
        return anzeige.faktor(self.groesse, auto)

    def groesse_setzen(self, groesse):
        """Größe der Anzeige: auto, 100, 125, 150 oder 200. Gilt sofort. Wechselt eine Ausgabe dabei die ganze Stufe
        (100 % <-> mehr, anzeige.sofort_moeglich), startet der Kern alle Webviews neu (core.skalen_neu); die
        Einstellungen kommen dann bei „Darstellung“ wieder. Derselbe Wert noch einmal wendet an, was noch nicht gilt
        (angesteckter Bildschirm mit der Stufe der anderen, anzeige_zustand()["neustart"])."""
        if isinstance(groesse, str) and groesse.isdigit():
            groesse = int(groesse)
        if not anzeige.gueltig(groesse):
            raise ApiError(400, "bad_params", "groesse: auto, 100, 125, 150 oder 200")
        self._setzen({"groesse": groesse})
        ist = self.core.skalen()
        soll = self._soll(ist)
        if soll != ist:
            neu_starten = not anzeige.sofort_moeglich(ist, soll)
            if neu_starten:
                self.bereich_zeigen("darstellung")      # die neue Einstellungs-Seite fragt beim Laden danach
            self.core.skalen_neu(neu_starten=neu_starten)
        self.core.notify()
        return self.anzeige_zustand()

    def _soll(self, ist):
        """Faktoren, die zur Einstellung passen, für diese Ausgaben (wie core._skalen_setzen beim Start)."""
        return anzeige.angleichen({name: anzeige.faktor(self.groesse, self._auto.get(name, 1.0)) for name in ist})

    def anzeige_zustand(self):
        """Für die Einstellungs-Kachel: Einstellung und je Ausgabe Automatik, gesetzter Wert und passender Wert
        (Prozent). neustart: Mindestens ein Wert gilt noch nicht (ein neu angesteckter Bildschirm hat die Stufe der
        anderen übernommen); anwenden mit groesse_setzen(groesse), dann laden alle Webviews neu."""
        ist = self.core.skalen()
        soll = self._soll(ist)
        ausgaben = [{"name": name, "auto": anzeige.prozent(self._auto.get(name, 1.0)),
                     "aktuell": anzeige.prozent(ist[name]), "soll": anzeige.prozent(soll[name])}
                    for name in sorted(ist)]
        return {"groesse": self.groesse, "groessen": list(anzeige.GROESSEN), "ausgaben": ausgaben,
                "neustart": any(a["soll"] != a["aktuell"] for a in ausgaben)}

    # --- Leiste ------------------------------------------------------------------
    def leiste(self):
        """Wirksame Einstellung der Leiste (Standard + gespeicherte Werte); Teil von GET /api/state."""
        return LEISTE.wirksam(self.werte.get("leiste"))

    def _raender_moeglich(self):
        """Ränder, an denen die Leiste liegen kann (PLAN.md 3y, 3zd): unten immer; oben als Ebene mit unserem cog ab
        Patch 0020, als Fenster immer; links und rechts nur als Ebene mit Raum für Tipps ab Patch 0021."""
        c = self.core
        ebene = bool(getattr(c, "leiste_ebene", False))
        raender = ["unten"]
        if getattr(c, "leiste_oben_cog", False) or not ebene:
            raender.append("oben")
        if ebene and getattr(c, "leiste_plus", False) and getattr(c, "leiste_seite_cog", False):
            raender += ["links", "rechts"]
        return raender

    def _leiste_zustand(self):
        """Für die Einstellungs-Kachel: Einstellung, Katalog und was das cog kann. raender: nur die möglichen Ränder;
        rand_moeglich: es gibt eine Wahl."""
        moeglich = self._raender_moeglich()
        k = LEISTE.katalog()
        k["raender"] = [r for r in k["raender"] if r["name"] in moeglich]
        return dict(self.leiste(), ausblenden_moeglich=bool(getattr(self.core, "leiste_plus", False)),
                    rand_moeglich=len(moeglich) > 1, **k)

    def uhr(self):
        """Für die Uhr der Leiste (Teil von GET /api/state)."""
        return {"zeitzone": zeitzone_lokal()}

    def leiste_setzen(self, **teile):
        """Teilweise ändern: farbe, form, rand, elemente (Liste), datum, sekunden, animationen, prozent, ausblenden.
        Gespeichert werden nur die geänderten Schlüssel; der Rest bleibt Standard."""
        teile = {k: v for k, v in teile.items() if v is not None}
        if not teile:
            raise ApiError(400, "bad_params", "mindestens einen Wert angeben (farbe, form, rand, elemente, datum, "
                                              "sekunden, animationen, prozent, ausblenden)")
        if "elemente" in teile:
            teile["fassung"] = LEISTE.FASSUNG          # Anordnung dieser Fassung (leiste.angleichen)
        with self._lock:
            neu = dict(self.werte.get("leiste", {}))
            neu.update(teile)
            try:
                neu = LEISTE.pruefe(neu)
            except ValueError as e:
                raise ApiError(400, "bad_params", str(e))
            self.werte["leiste"] = neu
            self._schreiben()
        self.core.leiste_ausblenden_setzen(self.leiste()["ausblenden"])
        self.core.leiste_rand_setzen(self.leiste()["rand"])
        self.core.notify()
        return self.leiste()

    def leiste_zuruecksetzen(self):
        with self._lock:
            if self.werte.pop("leiste", None) is not None:
                self._schreiben()
        self.core.leiste_ausblenden_setzen(self.leiste()["ausblenden"])
        self.core.leiste_rand_setzen(self.leiste()["rand"])
        self.core.notify()
        return self.leiste()

    # --- Browser-Cache (webcache.WebCache am Core; ohne ONEHUMANITY_CACHE_DIR gibt es keinen) -----
    def _webcache(self):
        wc = getattr(self.core, "webcache", None)
        if wc is None:
            raise ApiError(409, "not_available", "Kein Ordner für den Browser-Cache eingerichtet")
        return wc

    def cache_schalten(self, an):
        wc = self._webcache()
        self._setzen({"browser_cache": bool(an)})
        return dict(wc.schalten(an), an=bool(an))

    def cache_leeren(self):
        return self._webcache().leeren()

    def cache_zustand(self):
        wc = getattr(self.core, "webcache", None)
        return wc.zustand() if wc is not None else {"verfuegbar": False, "an": False}

    def tastatur_setzen(self, layout):
        self._setzen({"tastatur": layout})
        self.core.comp.set_keyboard(layout)
        return {"tastatur": layout}

    def zeitzone_setzen(self, zone):
        if zone not in zeitzonen(self.zone_tab):
            raise ApiError(400, "bad_params", "unbekannte Zeitzone")
        erg = self.dienst("zeit.zone", {"zone": zone})
        time.tzset()                 # eigene Uhr (Variablen {zeit}, {datum}) sofort in der neuen Zone
        self.core.notify()
        return erg

    # --- Bereich (Sprung aus der Leiste) ----------------------------------------
    def bereich_zeigen(self, name):
        if name is not None and name not in BEREICHE:
            raise ApiError(400, "bad_params", "unbekannter Bereich")
        with self._bereich_cond:
            self._bereich = (self._bereich[0] + 1, name)
            self._bereich_cond.notify_all()

    def bereich_warten(self, seit, timeout=25.0):
        ende = time.monotonic() + timeout
        with self._bereich_cond:
            while self._bereich[0] <= seit:
                rest = ende - time.monotonic()
                if rest <= 0:
                    break
                self._bereich_cond.wait(rest)
            return {"nr": self._bereich[0], "bereich": self._bereich[1]}

    # --- Geräte (Ton, Bluetooth): nach jeder Änderung den Status der Leiste auffrischen ---------------
    def geraet(self, befehl, args=None):
        try:
            return self.dienst(befehl, args)
        finally:
            self.geraete.aktualisieren()

    # --- Einstellungs-Dienst --------------------------------------------------
    def dienst(self, befehl, args=None, timeout=None):
        """Ein Befehl an den root-Dienst. Fehler werden zu ApiError (der Dienst prüft selbst noch einmal).
        timeout: eigene Wartezeit in Sekunden, sonst self.timeout: länger für update.installieren, kurz beim
        Beenden des Daemons (update.sauber)."""
        return dienst_befehl(self.socket_pfad, befehl, args, self.timeout if timeout is None else timeout)

    def zustand(self):
        """Für die Einstellungs-Kachel: Gerätewerte (soweit der Dienst erreichbar ist) und Suchmaschine."""
        try:
            geraete = self.dienst("status")
            erreichbar = True
        except ApiError as e:
            geraete, erreichbar = {}, e.message
        liste = lambda paare: [{"name": n, "titel": t} for n, t in paare]  # noqa: E731
        farben = lambda paare: [{"name": f, "titel": t} for t, f in paare]  # noqa: E731
        return {"dienst": erreichbar is True, "dienst_meldung": None if erreichbar is True else erreichbar,
                "geraete": geraete, "suchmaschine": self.suchmaschine,
                "suchmaschinen": [{"name": k, "titel": v[0]} for k, v in suche.SUCHMASCHINEN.items()],
                "darstellung": dict(self.darstellung(), hintergruende=farben(HINTERGRUENDE), akzente=farben(AKZENTE),
                                    abstaende=list(ABSTAENDE)),
                "anzeige": self.anzeige_zustand(),
                "tastatur": self.werte.get("tastatur"), "tastaturen": liste(TASTATUREN),
                "sprache": self.sprache, "sprachen": liste(SPRACHEN),
                "leiste": self._leiste_zustand(),
                "geraete_status": self.geraete.wert(),
                "cache": self.cache_zustand(),
                "energie_profil": self.werte.get("energie_profil"), "energie_profile": liste(ENERGIE_PROFILE),
                "bildschirm_aus": self.bildschirm_aus, "bildschirm_aus_minuten": list(BILDSCHIRM_AUS_MINUTEN),
                "stromsparen": self.stromsparen_zustand(), "stromsparen_modi": list(STROMSPAREN),
                # Standard-Öffner (PLAN 3l, Vorschlag 4): je Typ von Datei die Wahl und was es zur Wahl gibt
                "oeffnen": self.core.oeffnen.optionen() if getattr(self.core, "oeffnen", None) is not None else None,
                "system": system_info()}
