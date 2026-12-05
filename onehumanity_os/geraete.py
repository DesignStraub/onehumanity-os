"""Gerätestatus für die Leiste: Akku, Netz, Bluetooth, Ton – ohne root.

Akku und Netz liest der Daemon selbst (sysfs und /proc sind für alle lesbar), alle paar Sekunden.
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
_NAME_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")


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


def akku(wurzel=STROM):
    """{"verfuegbar", "prozent", "laedt", "voll", "netzteil"}. Mehrere Akkus: Mittelwert (nach Kapazität,
    wenn bekannt). Akkus von Zubehör (scope=Device, z. B. Funkmaus) zählen nicht."""
    werte, gewichte, status, netzteil = [], [], [], False
    for name in _eintraege(wurzel):
        d = os.path.join(wurzel, name)
        typ = _lies(os.path.join(d, "type"))
        if typ == "Mains":
            netzteil = netzteil or _lies(os.path.join(d, "online")) == "1"
            continue
        if typ != "Battery" or _lies(os.path.join(d, "scope")) == "Device":
            continue
        if _lies(os.path.join(d, "present")) == "0":
            continue
        kap = _lies(os.path.join(d, "capacity"))
        if kap is None or not kap.isdigit():
            continue
        werte.append(min(100, int(kap)))
        voll = _lies(os.path.join(d, "energy_full")) or _lies(os.path.join(d, "charge_full"))
        gewichte.append(int(voll) if voll and voll.isdigit() and int(voll) > 0 else 1)
        status.append(_lies(os.path.join(d, "status")) or "Unknown")
    if not werte:
        return {"verfuegbar": False}
    prozent = int(round(sum(w * g for w, g in zip(werte, gewichte)) / float(sum(gewichte))))
    laedt = "Charging" in status
    voll = all(s == "Full" for s in status) or (prozent >= 100 and not laedt and "Discharging" not in status)
    return {"verfuegbar": True, "prozent": prozent, "laedt": laedt, "voll": voll,
            "netzteil": netzteil or laedt or voll}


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
                 route=ROUTE, funk=FUNK, bt=BLUETOOTH):
        self.notify, self.dienst = notify, dienst
        self.takt, self.dienst_takt = takt, dienst_takt
        self.pfade = dict(strom=strom, netz_wurzel=netz_wurzel, route=route, funk=funk, bt=bt)
        self._lock = threading.Lock()
        self._wert = {"akku": {"verfuegbar": False}, "netz": {"art": "keins"},
                      "bluetooth": {"verfuegbar": False}, "ton": {"verfuegbar": False}}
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
        """Akku und Netz neu lesen (billig)."""
        p = self.pfade
        bt_da = bluetooth_adapter(p["bt"])
        teile = {"akku": akku(p["strom"]), "netz": netz(p["netz_wurzel"], p["route"], p["funk"])}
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
            self._wecken.wait(self.takt)
            self._wecken.clear()

    def starten(self):
        threading.Thread(target=self.lauf, name="geraete", daemon=True).start()

    def halt(self):
        self._halt = True
        self._wecken.set()
