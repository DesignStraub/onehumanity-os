"""Einrichtung beim ersten Start (Schritt 10): so wenig fragen wie möglich.

Schritte: sprache (dazu Tastatur und Zeitzone auf derselben Seite, beide passend vorgeschlagen), wlan (nur ohne
Kabel und mit WLAN-Gerät), passwort (nur, solange keins gesetzt ist; im Profil user Pflicht, Account-Manager H2),
fertig. Die Uhrzeit hat keinen eigenen Schritt:
Die Seite holt sie beim ersten Start und nach jeder WLAN-Verbindung einmal aus dem Netz. Die Darstellung bleibt
schwarz/weiß (Standard); ändern lässt sie sich in den Einstellungen.

Die Einrichtungs-Seite (/einrichtung, eigenes Token, Rolle "einrichtung") verdeckt beim ersten Start alles wie die
Sperr-Seite ("Vorhang" im Kern). Sie nutzt die Befehle der Einstellungen (sprache.setzen, tastatur.setzen,
wlan.verbinden, zeit.synchronisieren, zeitzone.setzen, passwort.setzen) und einen eigenen: einrichtung.abschliessen.

Merker: ~/.local/state/onehumanity-os/einrichtung.json = {"version": 1, "fertig": true} (0600, atomar, kein
Symlink). Fehlt er oder ist er ungültig, beginnt die Sitzung mit der Einrichtung – im Profil user auch dann, wenn das
Gerät kein Passwort hat (etwa eine Installation von vor H2, als es dort noch freiwillig war). Erneut starten lässt sie sich aus
den Einstellungen (einrichtung.starten); der Merker bleibt dabei stehen.

Kein Netzdienst für Standort oder Zeitzone: Die Zone schlägt die Tastatur vor (de → Europe/Berlin …), der Nutzer
bestätigt oder wählt selbst. Die Uhrzeit kommt über NTP (systemd-timesyncd, Befehl zeit.synchronisieren).
"""
from __future__ import annotations

import json
import logging
import os
import time

from . import geraete
from .core import ApiError

log = logging.getLogger("onehumanity_os.einrichtung")

DATEI = "einrichtung.json"
MAX_DATEI = 4096
SCHRITTE = ("sprache", "wlan", "passwort", "fertig")
# Tastatur, die zur Sprache passt; eine abweichende Belegung wählt man im selben Schritt.
TASTATUR_ZUR_SPRACHE = {"de": "de", "en": "us"}
# Vorschlag für die Zeitzone aus der Tastatur – nur ein Vorschlag, der Nutzer bestätigt oder wählt selbst.
ZONE_ZUR_TASTATUR = {"de": "Europe/Berlin", "ch": "Europe/Zurich", "at": "Europe/Vienna", "us": "America/New_York",
                     "gb": "Europe/London", "fr": "Europe/Paris", "es": "Europe/Madrid", "it": "Europe/Rome",
                     "nl": "Europe/Amsterdam", "pl": "Europe/Warsaw", "tr": "Europe/Istanbul"}
STANDARD_ZONE = "Europe/Berlin"
UTC_NAMEN = ("UTC", "Etc/UTC", "Etc/UCT", "UCT", "Etc/Universal", "Universal", "Etc/Zulu", "Zulu", "GMT", "Etc/GMT")


def schritte(lan_verbunden, wlan_moeglich, passwort_gesetzt=False):
    """Reihenfolge der Schritte. WLAN nur, wenn kein Kabel verbunden ist und es WLAN-Hardware gibt; das Passwort nur,
    solange keins gesetzt ist (ist es in der Einrichtung gesetzt, fällt der Schritt weg und die Seite geht weiter)."""
    out = ["sprache"]
    if not lan_verbunden and wlan_moeglich:
        out.append("wlan")
    if not passwort_gesetzt:
        out.append("passwort")
    return out + ["fertig"]


def tastatur_fuer(sprache):
    """Belegung, die zur Sprache der Oberfläche passt."""
    return TASTATUR_ZUR_SPRACHE.get(sprache, "us")


def zone_vorschlag(tastatur, aktuelle_zone, zonen=None):
    """Eine schon gesetzte Zone bleibt (außer UTC – das ist die Voreinstellung des Abbilds); sonst die Zone zur
    Tastatur. zonen: erlaubte Namen (tzdata); ein Vorschlag außerhalb wird nie gemacht."""
    if aktuelle_zone and aktuelle_zone not in UTC_NAMEN and (zonen is None or aktuelle_zone in zonen):
        return aktuelle_zone
    z = ZONE_ZUR_TASTATUR.get(tastatur or "", STANDARD_ZONE)
    if zonen is not None and z not in zonen:
        return STANDARD_ZONE if STANDARD_ZONE in zonen else "UTC"
    return z


def pruefe(obj):
    """Inhalt von einrichtung.json prüfen. Rückgabe: fertig (bool); wirft ValueError."""
    if not isinstance(obj, dict) or set(obj) != {"version", "fertig"}:
        raise ValueError("Schlüssel version und fertig erwartet")
    if obj["version"] != 1 or isinstance(obj["version"], bool):
        raise ValueError("unbekannte Version")
    if not isinstance(obj["fertig"], bool):
        raise ValueError("fertig: true oder false erwartet")
    return obj["fertig"]


class Einrichtung:
    def __init__(self, core, state_dir, einstellungen=None, sperre=None, ohne_lan=False,
                 lan=geraete.lan_verbunden, funk=geraete.wlan_hardware, netz=geraete.netz,
                 abgleich=geraete.zeit_abgleich):
        self.core = core
        self.pfad = os.path.join(state_dir, DATEI)
        self.einstellungen = einstellungen
        self.sperre = sperre
        # Testschalter (nur Profil dev): so tun, als hinge kein Kabel und gäbe es WLAN – damit erscheint der
        # WLAN-Schritt auch in der VM; die Netzsuche meldet dort ehrlich „kein WLAN-Gerät“.
        self.ohne_lan = ohne_lan
        self._lan, self._funk, self._netz, self._abgleich = lan, funk, netz, abgleich
        self.fehler = None
        self.fertig = self._lesen()

    # --- Merker ----------------------------------------------------------------------------------------
    def _lesen(self):
        try:
            fd = os.open(self.pfad, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return False
        except OSError as e:
            self.fehler = "einrichtung.json nicht lesbar (%s) – die Einrichtung startet" % e.strerror
            return False
        with os.fdopen(fd, "rb") as f:
            raw = f.read(MAX_DATEI + 1)
        try:
            if len(raw) > MAX_DATEI:
                raise ValueError("größer als %d Bytes" % MAX_DATEI)
            return pruefe(json.loads(raw.decode("utf-8")))
        except (ValueError, UnicodeDecodeError) as e:
            self.fehler = "einrichtung.json ungültig (%s) – die Einrichtung startet" % e
            return False

    def _schreiben(self):
        data = json.dumps({"version": 1, "fertig": True}).encode("utf-8")
        tmp = self.pfad + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.pfad)

    # --- Passwort-Pflicht (Profil user, H2) -------------------------------------------------------------
    @property
    def passwort_pflicht(self):
        return bool(getattr(self.sperre, "pflicht", False))

    @property
    def noetig(self):
        """Beginnt die Sitzung mit der Einrichtung? Ohne Merker immer; im Profil user auch ohne Passwort. Ist der
        Einstellungs-Dienst nicht erreichbar, gilt ein Passwort als gesetzt (die Sitzung beginnt dann gesperrt)."""
        return not self.fertig or (self.passwort_pflicht and not self.sperre.hat_passwort)

    # --- Zustand für die Seite ---------------------------------------------------------------------------
    def lan_verbunden(self):
        return False if self.ohne_lan else bool(self._lan())

    def zustand(self):
        """Für GET /api/einrichtung (Rolle einrichtung). Nichts davon verlässt das Gerät."""
        from .einstellungen import SPRACHEN, TASTATUREN, zeitzonen
        from . import sperre as SP
        ein = self.einstellungen
        sprache = ein.sprache if ein is not None else "de"
        tastatur = ein.werte.get("tastatur") if ein is not None else None
        zone = ein.uhr().get("zeitzone") if ein is not None else None
        zonen = zeitzonen(ein.zone_tab) if ein is not None else None
        lan, funk = self.lan_verbunden(), bool(self._funk()) or self.ohne_lan
        netz = dict(self._netz())
        if self.ohne_lan and netz.get("art") == "lan":
            netz = {"art": "keins", "geraet": None, "verbunden": False}
        netz.update(lan=lan, wlan_moeglich=funk)
        passwort = bool(self.sperre is not None and self.sperre.hat_passwort)
        return {
            "aktiv": bool(self.core.einrichtung),
            "fertig": self.fertig,
            "schritte": schritte(lan, funk, passwort),
            "sprache": sprache,
            "sprachen": [{"name": n, "titel": t} for n, t in SPRACHEN],
            "tastatur": tastatur,
            "tastaturen": [{"name": n, "titel": t} for n, t in TASTATUREN],
            "tastatur_zur_sprache": dict(TASTATUR_ZUR_SPRACHE),
            "netz": netz,
            "zeit": {"zone": zone, "vorschlag": zone_vorschlag(tastatur or tastatur_fuer(sprache), zone, zonen),
                     "abgleich": self._abgleich(), "jetzt": int(time.time())},
            "passwort": passwort,
            "passwort_pflicht": self.passwort_pflicht,
            "passwort_laenge": [SP.MIN_LAENGE, SP.MAX_LAENGE],
        }

    # --- Befehle ---------------------------------------------------------------------------------------
    def abschliessen(self):
        """Merker schreiben, dann den Desktop zeigen (die Seite beendet der Kern). Im Profil user erst mit Passwort."""
        if self.passwort_pflicht and not self.sperre.hat_passwort:
            raise ApiError(409, "password_required", "Im Profil user braucht das Gerät ein Passwort")
        try:
            self._schreiben()
        except OSError as e:
            raise ApiError(500, "write_failed", "Einrichtung nicht gespeichert: %s" % e.strerror)
        self.fertig = True
        self.fehler = None
        log.info("Einrichtung erledigt (Merker gesetzt)")
        return dict(self.core.einrichtung_ende(), fertig=True)

    def starten(self):
        """Erneut durchlaufen (aus den Einstellungen). Der Merker bleibt: ein Neustart zeigt wieder den Desktop."""
        return self.core.einrichtung_zeigen()
