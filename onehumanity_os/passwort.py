"""Passwort des Geräts: Regeln, Hash und Fehlversuche mit wachsender Wartezeit.

Gemeinsam für den Einstellungs-Dienst (root; seit Account-Manager H2 liegt der Hash dort, Klasse Konto) und den
Daemon (sperre.py: nur noch für ein Passwort aus der Zeit vor H2, das der Dienst nicht übernehmen konnte).
Kein eigener Krypto-Code: PBKDF2-SHA256 aus hashlib, Vergleich mit hmac.compare_digest, Salz aus secrets.
Rein: keine Dateien, kein Netz, keine Uhr außer der übergebenen.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import unicodedata

ITERATIONEN = 200000            # PBKDF2-SHA256; steht mit im Eintrag (später anpassbar)
MIN_LAENGE, MAX_LAENGE = 4, 128
FREI_VERSUCHE = 5               # danach Wartezeit: 30 s, 60 s, 120 s … höchstens 5 min
WARTEN_START, WARTEN_MAX = 30, 300
_HEX = frozenset("0123456789abcdef")


class Ungueltig(ValueError):
    """Neues Passwort verletzt eine Regel. code: bad_params (kein Text) oder bad_password; meldung für den Nutzer."""

    def __init__(self, code, meldung):
        ValueError.__init__(self, meldung)
        self.code, self.meldung = code, meldung


def neues(pw):
    """Neues Passwort: Text, 4–128 Zeichen (nach NFC), keine Steuer- oder Formatzeichen. Rückgabe: normalisiert."""
    if not isinstance(pw, str):
        raise Ungueltig("bad_params", "Passwort muss Text sein")
    pw = unicodedata.normalize("NFC", pw)
    if not MIN_LAENGE <= len(pw) <= MAX_LAENGE:
        raise Ungueltig("bad_password", "Passwort: %d bis %d Zeichen" % (MIN_LAENGE, MAX_LAENGE))
    if any(unicodedata.category(c) in ("Cc", "Cf") for c in pw):
        raise Ungueltig("bad_password", "Passwort: keine Steuerzeichen")
    return pw


def hash_neu(pw, salz=None, iterationen=None):
    """Eintrag {"verfahren", "iterationen", "salz", "wert"} für ein (schon normalisiertes) Passwort."""
    salz = salz if salz is not None else secrets.token_bytes(16)
    iterationen = iterationen or ITERATIONEN
    wert = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salz, iterationen)
    return {"verfahren": "pbkdf2_sha256", "iterationen": iterationen, "salz": salz.hex(), "wert": wert.hex()}


def stimmt(pw, eintrag):
    """Passt pw zum Eintrag? Falsche Typen und überlange Eingaben passen nie (kein Fehler, kein Rechenaufwand)."""
    if not isinstance(pw, str) or len(pw) > MAX_LAENGE * 4:
        return False
    pw = unicodedata.normalize("NFC", pw)
    soll = hash_neu(pw, bytes.fromhex(eintrag["salz"]), eintrag["iterationen"])["wert"]
    return hmac.compare_digest(soll, eintrag["wert"])


def pruefe_eintrag(h):
    """Eintrag streng prüfen (wirft ValueError): nur pbkdf2_sha256, 10 000 bis 10 000 000 Runden, 16 Byte Salz,
    32 Byte Wert, beides als Hex in Kleinbuchstaben."""
    if not isinstance(h, dict) or set(h) != {"verfahren", "iterationen", "salz", "wert"}:
        raise ValueError("hash: Aufbau")
    if h["verfahren"] != "pbkdf2_sha256" or type(h["iterationen"]) is not int or \
            not 10000 <= h["iterationen"] <= 10000000:
        raise ValueError("hash: Verfahren")
    for k, n in (("salz", 32), ("wert", 64)):
        if not isinstance(h[k], str) or len(h[k]) != n or not set(h[k]) <= _HEX:
            raise ValueError("hash: %s" % k)
    return h


def pruefe_zaehler(d):
    """Felder fehlversuche (0 … 1 000 000) und warten_bis (Wanduhr, 0 … 1e11) einer Datei prüfen (wirft ValueError)."""
    f = d.get("fehlversuche", 0)
    if type(f) is not int or not 0 <= f <= 1000000:
        raise ValueError("fehlversuche")
    w = d.get("warten_bis", 0)
    if type(w) not in (int, float) or not 0 <= w < 1e11:
        raise ValueError("warten_bis")
    return d


class Versuche:
    """Fehlversuche: die ersten FREI_VERSUCHE frei, dann 30 s, 60 s, 120 s … höchstens WARTEN_MAX.

    Die Wartezeit läuft auf der monotonen Uhr (uhr). Für die Datei wird sie in die Wanduhr (wand) umgerechnet und
    übersteht so einen Neustart; wurde die Uhr zurückgestellt, wartet man höchstens WARTEN_MAX (sonst gäbe es nach
    jedem Ausschalten wieder freie Versuche oder ewiges Warten)."""

    def __init__(self, uhr, wand):
        self.uhr, self.wand = uhr, wand
        self.fehlversuche = 0
        self.warten_bis = 0.0

    def laden(self, d):
        """Aus geprüften Feldern einer Datei (pruefe_zaehler)."""
        self.fehlversuche = d.get("fehlversuche", 0)
        rest = d.get("warten_bis", 0) - self.wand()
        self.warten_bis = self.uhr() + min(rest, WARTEN_MAX) if rest > 0 else 0.0

    def fuer_datei(self):
        """{"fehlversuche", "warten_bis"} für die Datei; leer ohne Fehlversuche."""
        d = {}
        if self.fehlversuche:
            d["fehlversuche"] = self.fehlversuche
            rest = self.warten_bis - self.uhr()
            if rest > 0:
                d["warten_bis"] = round(self.wand() + rest, 3)
        return d

    def warten(self):
        """Sekunden bis zum nächsten erlaubten Versuch (0 = jetzt)."""
        return max(0, int(math.ceil(self.warten_bis - self.uhr())))

    def fehler(self):
        self.fehlversuche += 1
        if self.fehlversuche >= FREI_VERSUCHE:
            stufe = self.fehlversuche - FREI_VERSUCHE
            self.warten_bis = self.uhr() + min(WARTEN_MAX, WARTEN_START * (2 ** min(stufe, 10)))

    def erfolg(self):
        """Zähler auf null. True, wenn sich etwas geändert hat (dann die Datei schreiben)."""
        alt = self.fehlversuche
        self.fehlversuche = 0
        return alt != 0
