"""Gerätestatus für die Leiste: Akku, Netz, Bluetooth, Ton – ohne root.

Akku und Netz liest der Daemon selbst (sysfs und /proc sind für alle lesbar), alle paar Sekunden. Daraus und
aus dem Gehäusetyp folgt die Stromlage fürs Stromsparen (Feld "strom": Laptop? Netzteil oder Akkubetrieb?).
Ton und Bluetooth kennt nur der Einstellungs-Dienst (root): Der Daemon fragt ihn selten und nach jeder
Änderung (Befehle ton.*, bluetooth.*). Ohne Bluetooth-Adapter (sysfs) wird nichts gestartet.

Die Leiste bekommt das Ergebnis im Zustand (GET /api/state, Feld "geraete") und zeigt nur, was es gibt:
kein Akku -> kein Akku-Symbol, kein Adapter -> kein Bluetooth-Symbol.
Reine Funktionen mit Pfad-Parametern (Unit-Tests: tests/unit/test_geraete.py).
"""
from __future__ import annotations

import logging
import os
import re
import subprocess
import threading
import time

log = logging.getLogger("onehumanity_os.geraete")

STROM = "/sys/class/power_supply"
NETZ = "/sys/class/net"
ROUTE = "/proc/net/route"
FUNK = "/proc/net/wireless"
BLUETOOTH = "/sys/class/bluetooth"
PHY = "/sys/class/ieee80211"
# systemd-timesyncd legt die Datei bei jedem erfolgreichen Abgleich neu an (für alle lesbar, ohne root)
ZEIT_SYNCHRON = "/run/systemd/timesync/synchronized"
GEHAEUSE = "/sys/class/dmi/id/chassis_type"     # für alle lesbar; fehlt bei vielen ARM-Geräten
# Stromsparen in einer VM (PLAN.md 3ze): systemd erkennt die Art (qemu, kvm, vmware, oracle, microsoft, apple …)
VIRT_BEFEHL = ("systemd-detect-virt", "--vm")
_VIRT_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
_NAME_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
# Stromsparen (3f): SMBIOS-Gehäusetypen, die als mobil gelten – 8 Portable, 9 Laptop, 10 Notebook, 11 Hand Held,
# 14 Sub Notebook, 30 Tablet, 31 Convertible, 32 Detachable. 1 Other und 2 Unknown nennen keinen Typ.
MOBILE_GEHAEUSE = frozenset((8, 9, 10, 11, 14, 30, 31, 32))
_OHNE_TYP = frozenset((1, 2))
# Netzteile: Mains, USB (USB-C; ältere Kernel melden USB_PD, USB_DCP …) und Wireless (Ladepad)
_NETZ_TYPEN = ("Mains", "USB", "Wireless")


def _lies(pfad, n=256):
    try:
        with open(pfad, "rb") as f:
            return f.read(n).decode("utf-8", "replace").strip()
    except OSError:
        return None


def _eintraege(wurzel):
    try:
        return sorted(n for n in os.listdir(wurzel) if _NAME_RE.match(n))
    except OSError:
        return []


def _quellen(wurzel):
    """Akkus und Netzteile aus /sys/class/power_supply, ohne Zubehör (scope=Device, z. B. Funkmaus):
    (akkus, netzteile) mit akkus = [(prozent, gewicht, status)] und netzteile = [online?]."""
    akkus, netzteile = [], []
    for name in _eintraege(wurzel):
        d = os.path.join(wurzel, name)
        if _lies(os.path.join(d, "scope")) == "Device":
            continue
        typ = _lies(os.path.join(d, "type")) or ""
        if typ in _NETZ_TYPEN or typ.startswith("USB_"):
            netzteile.append(_lies(os.path.join(d, "online")) == "1")
            continue
        if typ != "Battery" or _lies(os.path.join(d, "present")) == "0":
            continue
        kap = _lies(os.path.join(d, "capacity"))
        if kap is None or not kap.isdigit():
            continue
        voll = _lies(os.path.join(d, "energy_full")) or _lies(os.path.join(d, "charge_full"))
        akkus.append((min(100, int(kap)), int(voll) if voll and voll.isdigit() and int(voll) > 0 else 1,
                      _lies(os.path.join(d, "status")) or "Unknown"))
    return akkus, netzteile


def akku(wurzel=STROM):
    """{"verfuegbar", "prozent", "laedt", "voll", "netzteil"}. Mehrere Akkus: Mittelwert (nach Kapazität,
    wenn bekannt). Akkus und Netzteile von Zubehör (scope=Device) zählen nicht.
    netzteil: Ein Netzteil (Mains, USB, Wireless) meldet online=1, oder ein Akku lädt. Gibt es gar keinen
    Netzteil-Eintrag, entscheidet der Akku-Status: nur "Discharging" heißt Akkubetrieb."""
    akkus, netzteile = _quellen(wurzel)
    if not akkus:
        return {"verfuegbar": False}
    werte, gewichte, status = zip(*akkus)
    prozent = int(round(sum(w * g for w, g in zip(werte, gewichte)) / float(sum(gewichte))))
    laedt = "Charging" in status
    voll = all(s == "Full" for s in status) or (prozent >= 100 and not laedt and "Discharging" not in status)
    am_netz = (any(netzteile) or laedt) if netzteile else "Discharging" not in status
    return {"verfuegbar": True, "prozent": prozent, "laedt": laedt, "voll": voll, "netzteil": am_netz}


def gehaeuse(pfad=GEHAEUSE):
    """SMBIOS-Gehäusetyp als Zahl, oder None, wenn das Gerät keinen nennt (Datei fehlt, 1 Other, 2 Unknown)."""
    w = _lies(pfad, 16)
    if not w or not w.isdigit():
        return None
    n = int(w)
    return None if n in _OHNE_TYP else n


def virtuelle_maschine(befehl=VIRT_BEFEHL, timeout=5.0):
    """Art der virtuellen Maschine laut systemd-detect-virt (z. B. "qemu"), sonst None: echte Hardware, oder der
    Befehl fehlt bzw. antwortet nicht. Nur ein Prozess mit fester Argumentliste, keine Shell."""
    try:
        r = subprocess.run(list(befehl), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=timeout, close_fds=True)
    except (OSError, subprocess.SubprocessError):
        return None
    art = r.stdout.decode("ascii", "replace").strip()
    return art if r.returncode == 0 and art != "none" and _VIRT_RE.match(art) else None


def stromlage(akku_wert, gehaeuse_typ, vm=None):
    """Für das Stromsparen (3f): {"systemakku", "gehaeuse", "laptop", "netzteil", "akkubetrieb", "vm"}. Reine Funktion.
    Laptop = Systemakku (Regel von akku()) und ein mobiles oder unbestimmtes Gehäuse. Meldet das Gehäuse einen
    festen Typ (Desktop, Tower, Mini-PC …), gilt ein gemeldeter Akku als Fehlmeldung der Firmware.
    Ohne geltenden Akku: Netzteil = ja. vm: Art der virtuellen Maschine (virtuelle_maschine) oder None."""
    systemakku = bool(akku_wert.get("verfuegbar"))
    laptop = systemakku and (gehaeuse_typ is None or gehaeuse_typ in MOBILE_GEHAEUSE)
    netzteil = not laptop or bool(akku_wert.get("netzteil"))
    return {"systemakku": systemakku, "gehaeuse": gehaeuse_typ, "laptop": laptop, "netzteil": netzteil,
            "akkubetrieb": not netzteil, "vm": vm or None}


def _standard_route(route):
    """Name der Schnittstelle mit der Standardroute (Ziel 0.0.0.0), sonst None."""
    try:
        with open(route) as f:
            zeilen = f.read(65536).splitlines()[1:]
    except OSError:
        return None
    beste = None
    for z in zeilen:
        t = z.split()
        if len(t) >= 8 and t[1] == "00000000" and t[7] == "00000000":
            try:
                metrik, flags = int(t[6]), int(t[3], 16)
            except ValueError:
                continue
            if flags & 1 and _NAME_RE.match(t[0]) and (beste is None or metrik < beste[0]):   # RTF_UP
                beste = (metrik, t[0])
    return beste[1] if beste else None


def _funk_qualitaet(funk, geraet):
    """Link-Qualität 0..70 aus /proc/net/wireless (iwd/nl80211 füllt die Zeile), sonst None."""
    try:
        with open(funk) as f:
            for z in f.read(65536).splitlines()[2:]:
                name, sep, rest = z.partition(":")
                if sep and name.strip() == geraet:
                    t = rest.split()
                    if len(t) >= 2:
                        return float(t[1].rstrip("."))
    except (OSError, ValueError):
        pass
    return None


def netz(netz_wurzel=NETZ, route=ROUTE, funk=FUNK):
    """{"art": "lan"|"wlan"|"keins", "geraet", "staerke" 0..4 (nur WLAN)}. Verbunden heißt: Standardroute
    über diese Schnittstelle. Ohne Route, aber mit Kabel (carrier): art "lan", verbunden False."""
    g = _standard_route(route)
    if g is not None:
        funk_geraet = os.path.isdir(os.path.join(netz_wurzel, g, "wireless")) or \
            os.path.exists(os.path.join(netz_wurzel, g, "phy80211"))
        if funk_geraet:
            q = _funk_qualitaet(funk, g)
            staerke = 4 if q is None else max(1, min(4, int(round(q / 70.0 * 4))))
            return {"art": "wlan", "geraet": g, "verbunden": True, "staerke": staerke}
        return {"art": "lan", "geraet": g, "verbunden": True}
    for name in _eintraege(netz_wurzel):
        if name == "lo" or os.path.isdir(os.path.join(netz_wurzel, name, "wireless")):
            continue
        if _lies(os.path.join(netz_wurzel, name, "carrier")) == "1" and \
                os.path.exists(os.path.join(netz_wurzel, name, "device")):
            return {"art": "lan", "geraet": name, "verbunden": False}
    funk_da = any(os.path.isdir(os.path.join(netz_wurzel, n, "wireless")) for n in _eintraege(netz_wurzel))
    return {"art": "keins", "geraet": None, "verbunden": False, "wlan_moeglich": funk_da}


def wlan_hardware(netz_wurzel=NETZ, phy=PHY):
    """Für die Einrichtung: Gibt es WLAN-Hardware (Funk-Schnittstelle oder Gerät in /sys/class/ieee80211)?"""
    if any(os.path.isdir(os.path.join(netz_wurzel, n, "wireless")) for n in _eintraege(netz_wurzel)):
        return True
    return bool(_eintraege(phy))


def zeit_abgleich(pfad=ZEIT_SYNCHRON):
    """Für die Einrichtung: Zeitpunkt (Unix-Sekunden) des letzten Abgleichs mit dem Netz (NTP), sonst None."""
    try:
        return int(os.stat(pfad).st_mtime)
    except OSError:
        return None


def lan_verbunden(netz_wurzel=NETZ, route=ROUTE):
    """Für die Einrichtung: Hat das Gerät schon eine Verbindung über Kabel (Standardroute, keine Funk-Schnittstelle)?"""
    n = netz(netz_wurzel, route, "/nonexistent")
    return n["art"] == "lan" and n["verbunden"]


def bluetooth_adapter(wurzel=BLUETOOTH):
    """Gibt es einen Bluetooth-Adapter (hci0 …)? Nur dann fragt der Daemon den Dienst nach Details."""
    return any(n.startswith("hci") for n in _eintraege(wurzel))


class Status:
    """Hält den Gerätestatus aktuell und meldet Änderungen (Long-Poll der Leiste über core.notify).

    dienst: Funktion(befehl) -> Ergebnis des Einstellungs-Dienstes (wirft bei Fehler).
    """

    def __init__(self, notify, dienst=None, takt=3.0, dienst_takt=30.0, strom=STROM, netz_wurzel=NETZ,
                 route=ROUTE, funk=FUNK, bt=BLUETOOTH, gehaeuse_pfad=GEHAEUSE, nach_lesen=None, virt_befehl=VIRT_BEFEHL):
        self.notify, self.dienst = notify, dienst
        self.nach_lesen = nach_lesen    # nach jedem Lesen im Takt (Stromsparen S5: stärkere Maßnahmen umschalten)
        self.takt, self.dienst_takt = takt, dienst_takt
        self.pfade = dict(strom=strom, netz_wurzel=netz_wurzel, route=route, funk=funk, bt=bt)
        self.gehaeuse = gehaeuse(gehaeuse_pfad)         # ändert sich nicht: einmal lesen
        self.vm = virtuelle_maschine(virt_befehl)      # ebenso: einmal fragen
        self._lock = threading.Lock()
        self._wert = {"akku": {"verfuegbar": False}, "strom": stromlage({}, self.gehaeuse, self.vm),
                      "netz": {"art": "keins"}, "bluetooth": {"verfuegbar": False}, "ton": {"verfuegbar": False}}
        self._dienst_zuletzt = 0.0
        self._wecken = threading.Event()
        self._halt = False

    def wert(self):
        with self._lock:
            return {k: dict(v) for k, v in self._wert.items()}

    def _setze(self, teile):
        with self._lock:
            neu = dict(self._wert)
            neu.update(teile)
            geaendert = neu != self._wert
            self._wert = neu
        if geaendert:
            self.notify()
        return geaendert

    def lokal(self):
        """Akku, Stromlage (Stromsparen) und Netz neu lesen (billig). Ein Wechsel meldet sich über notify."""
        p = self.pfade
        bt_da = bluetooth_adapter(p["bt"])
        a = akku(p["strom"])
        teile = {"akku": a, "strom": stromlage(a, self.gehaeuse, self.vm),
                 "netz": netz(p["netz_wurzel"], p["route"], p["funk"])}
        if not bt_da:
            teile["bluetooth"] = {"verfuegbar": False}
        self._setze(teile)
        return bt_da

    def vom_dienst(self, bt_da=None):
        """Ton (und Bluetooth, wenn es einen Adapter gibt) beim Einstellungs-Dienst erfragen."""
        if self.dienst is None:
            return
        if bt_da is None:
            bt_da = bluetooth_adapter(self.pfade["bt"])
        teile = {}
        try:
            st = self.dienst("status") or {}
            ton = st.get("ton") or {}
            teile["ton"] = {k: ton[k] for k in ("verfuegbar", "lautstaerke", "stumm") if k in ton}
        except Exception as e:  # Dienst fehlt (headless, Tests): kein Ton-Symbol
            log.debug("Ton-Status: %s", e)
            teile["ton"] = {"verfuegbar": False}
        if bt_da:
            try:
                b = self.dienst("bluetooth.status") or {}
                teile["bluetooth"] = {"verfuegbar": True, "an": bool(b.get("an")),
                                      "verbunden": [d.get("name") or d.get("adresse") for d in b.get("geraete", [])
                                                    if d.get("verbunden")][:4]}
            except Exception as e:
                log.debug("Bluetooth-Status: %s", e)
                teile["bluetooth"] = {"verfuegbar": False}
        self._dienst_zuletzt = time.monotonic()
        self._setze(teile)

    def aktualisieren(self):
        """Nach einer Änderung (Ton, Bluetooth, WLAN): bald neu fragen."""
        self._dienst_zuletzt = 0.0
        self._wecken.set()

    def lauf(self):
        while not self._halt:
            try:
                bt_da = self.lokal()
                if time.monotonic() - self._dienst_zuletzt >= self.dienst_takt:
                    self.vom_dienst(bt_da)
            except Exception:
                log.exception("Gerätestatus")
            if self.nach_lesen is not None:
                try:
                    self.nach_lesen()
                except Exception:
                    log.exception("Gerätestatus: nach dem Lesen")
            self._wecken.wait(self.takt)
            self._wecken.clear()

    def wecken(self):
        """Gleich neu lesen (z. B. nach einer Änderung der Einstellung Stromsparen), ohne den Dienst neu zu fragen."""
        self._wecken.set()

    def starten(self):
        threading.Thread(target=self.lauf, name="geraete", daemon=True).start()

    def halt(self):
        self._halt = True
        self._wecken.set()
