"""Sperrbildschirm: Passwort des Geräts, Fehlversuche, Hintergrundbild, automatisches Sperren.

Rein und ohne Sway: Der Kern (core.py) blendet beim Sperren alle Kacheln, Leisten und die Suche aus und zeigt nur
die Sperr-Seite (/sperre); diese Klasse prüft Passwörter und verwaltet sperre.json (0600) und das Bild.
Keine Nutzernamen: Das Passwort gehört zum Gerät, nicht zu einem Konto.

Grenze (siehe docs/security.md): Das ist eine Sperre der Oberfläche – der Daemon zeigt nichts anderes und nimmt
außer sperre.* keine Befehle an. Es ist keine ext-session-lock des Compositors.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import secrets
import threading
import time
import unicodedata

from .core import ApiError

ITERATIONEN = 200000            # PBKDF2-SHA256; steht mit im Eintrag (später anpassbar)
MIN_LAENGE, MAX_LAENGE = 4, 128
FREI_VERSUCHE = 5               # danach Wartezeit: 30 s, 60 s, 120 s … höchstens 5 min
WARTEN_START, WARTEN_MAX = 30, 300
MAX_BILD = 16 * 1024 * 1024
MAX_DATEI = 4096
AUTO_MINUTEN = (0, 1, 5, 10, 15, 30)     # automatisch sperren nach … Minuten ohne Eingabe; 0 = nie
# Bildtyp nur aus den ersten Bytes (nie aus dem Namen); SVG nie (kann Skripte enthalten)
_SIGNATUREN = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"),
               (b"GIF89a", "image/gif"))
BILD_TYPEN = ("image/png", "image/jpeg", "image/gif", "image/webp")
# Mitgelieferte Hintergründe (Verläufe aus basis.css, keine Dateien) – cog kann nichts herunterladen, darum gibt es
# ohne eigene Bilder in ~/Dateien trotzdem eine Auswahl. "bild" = eigenes Bild (sperre-bild).
HINTERGRUENDE = ("schwarz", "nacht", "graphit", "daemmerung", "wald", "meer")


def bildtyp(data):
    """MIME-Typ aus der Signatur der Datei, sonst None."""
    for sig, typ in _SIGNATUREN:
        if data.startswith(sig):
            return typ
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def pruefe_passwort(pw):
    """Neues Passwort: Text, 4–128 Zeichen (nach NFC), keine Steuerzeichen. Rückgabe: normalisiert."""
    if not isinstance(pw, str):
        raise ApiError(400, "bad_params", "Passwort muss Text sein")
    pw = unicodedata.normalize("NFC", pw)
    if not MIN_LAENGE <= len(pw) <= MAX_LAENGE:
        raise ApiError(400, "bad_password", "Passwort: %d bis %d Zeichen" % (MIN_LAENGE, MAX_LAENGE))
    if any(unicodedata.category(c) in ("Cc", "Cf") for c in pw):
        raise ApiError(400, "bad_password", "Passwort: keine Steuerzeichen")
    return pw


def _hash(pw, salz=None, iterationen=None):
    salz = salz if salz is not None else secrets.token_bytes(16)
    iterationen = iterationen or ITERATIONEN
    wert = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salz, iterationen)
    return {"verfahren": "pbkdf2_sha256", "iterationen": iterationen, "salz": salz.hex(), "wert": wert.hex()}


def _stimmt(pw, eintrag):
    if not isinstance(pw, str) or len(pw) > MAX_LAENGE * 4:
        return False
    pw = unicodedata.normalize("NFC", pw)
    soll = _hash(pw, bytes.fromhex(eintrag["salz"]), eintrag["iterationen"])["wert"]
    return hmac.compare_digest(soll, eintrag["wert"])


def pruefe_datei(d):
    """sperre.json streng prüfen (unbekannte Schlüssel, falsche Typen: ungültig)."""
    if not isinstance(d, dict) or set(d) - {"hash", "auto", "bild", "hintergrund", "fehlversuche", "warten_bis"}:
        raise ValueError("unbekannte Schlüssel")
    h = d.get("hash")
    if h is not None:
        if not isinstance(h, dict) or set(h) != {"verfahren", "iterationen", "salz", "wert"}:
            raise ValueError("hash: Aufbau")
        if h["verfahren"] != "pbkdf2_sha256" or not isinstance(h["iterationen"], int) or \
                not 10000 <= h["iterationen"] <= 10000000:
            raise ValueError("hash: Verfahren")
        for k, n in (("salz", 32), ("wert", 64)):
            if not isinstance(h[k], str) or len(h[k]) != n or any(c not in "0123456789abcdef" for c in h[k]):
                raise ValueError("hash: %s" % k)
    if d.get("auto", 0) not in AUTO_MINUTEN or isinstance(d.get("auto"), bool):
        raise ValueError("auto")
    if d.get("bild") not in (None,) + BILD_TYPEN:
        raise ValueError("bild")
    if d.get("hintergrund", "schwarz") not in HINTERGRUENDE + ("bild",):
        raise ValueError("hintergrund")
    f = d.get("fehlversuche", 0)
    if not isinstance(f, int) or isinstance(f, bool) or not 0 <= f <= 1000000:
        raise ValueError("fehlversuche")
    w = d.get("warten_bis", 0)
    if not isinstance(w, (int, float)) or isinstance(w, bool) or not 0 <= w < 1e11:
        raise ValueError("warten_bis")
    return d


class Sperre:
    def __init__(self, ordner, uhr=time.monotonic, wand=time.time):
        self.datei = os.path.join(ordner, "sperre.json")
        self.bild_datei = os.path.join(ordner, "sperre-bild")
        self.uhr = uhr            # monoton: Wartezeit im laufenden Betrieb
        self.wand = wand          # Wanduhr: nur um eine Wartezeit über einen Neustart zu retten
        self._lock = threading.Lock()
        self.fehlversuche = 0
        self.warten_bis = 0.0
        self.fehler = None
        self.daten = {}
        self.bild_nr = 0          # zählt jede Änderung des Hintergrunds (die Sperr-Seite lädt das Bild dann neu)
        self._laden()

    # --- Datei ----------------------------------------------------------------
    def _laden(self):
        try:
            fd = os.open(self.datei, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return
        except OSError as e:
            self.fehler = "sperre.json nicht lesbar: %s" % e.strerror
            return
        with os.fdopen(fd, "rb") as f:
            raw = f.read(MAX_DATEI + 1)
        try:
            if len(raw) > MAX_DATEI:
                raise ValueError("zu groß")
            d = pruefe_datei(json.loads(raw.decode("utf-8")))
        except (ValueError, UnicodeDecodeError) as e:
            # Lieber ohne Passwort starten als gar nicht – aber laut melden (Journal, Einstellungen)
            self.fehler = "sperre.json ungültig – %s" % e
            self.daten = {}
            return
        # Fehlversuche überstehen einen Neustart (sonst gäbe es nach jedem Ausschalten 5 freie Versuche).
        # Wurde die Uhr zurückgestellt, wartet man höchstens die längste Wartezeit.
        self.fehlversuche = d.pop("fehlversuche", 0)
        rest = d.pop("warten_bis", 0) - self.wand()
        if rest > 0:
            self.warten_bis = self.uhr() + min(rest, WARTEN_MAX)
        self.daten = d

    def _schreiben(self):
        d = dict(self.daten)
        if self.fehlversuche:
            d["fehlversuche"] = self.fehlversuche
            rest = self.warten_bis - self.uhr()
            if rest > 0:
                d["warten_bis"] = round(self.wand() + rest, 3)
        self._atomar(self.datei, json.dumps(d, sort_keys=True).encode("utf-8"))

    def _zaehler_merken(self):
        try:
            self._schreiben()
        except OSError:
            pass                  # Platte voll o. ä.: der Zähler gilt weiter im Speicher

    @staticmethod
    def _atomar(pfad, data):
        tmp = pfad + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, pfad)

    # --- Abfragen ----------------------------------------------------------------
    @property
    def hat_passwort(self):
        return bool(self.daten.get("hash"))

    @property
    def auto(self):
        return self.daten.get("auto", 0)

    @property
    def hintergrund(self):
        """Wirksamer Hintergrund: "bild" nur, wenn auch ein Bild gespeichert ist."""
        h = self.daten.get("hintergrund", "schwarz")
        if h == "bild" and not self.daten.get("bild"):
            return "schwarz"
        return h

    def warten(self):
        """Sekunden bis zum nächsten erlaubten Versuch (0 = jetzt)."""
        return max(0, int(math.ceil(self.warten_bis - self.uhr())))

    def zustand(self):
        return {"passwort": self.hat_passwort, "auto": self.auto, "auto_werte": list(AUTO_MINUTEN),
                "hintergrund": self.hintergrund, "hintergruende": list(HINTERGRUENDE),
                "bild": bool(self.daten.get("bild")), "bild_nr": self.bild_nr, "warten": self.warten(),
                "fehler": self.fehler}

    # --- Prüfen (zählt Fehlversuche, auch beim Ändern in den Einstellungen) ---------------------------
    def _pruefen(self, pw):
        rest = self.warten()
        if rest > 0:
            raise ApiError(429, "too_many_attempts", "Zu viele Versuche – noch %d s warten" % rest)
        if not self.hat_passwort:
            return True
        if _stimmt(pw, self.daten["hash"]):
            if self.fehlversuche:
                self.fehlversuche = 0
                self._zaehler_merken()
            return True
        self.fehlversuche += 1
        if self.fehlversuche >= FREI_VERSUCHE:
            stufe = self.fehlversuche - FREI_VERSUCHE
            self.warten_bis = self.uhr() + min(WARTEN_MAX, WARTEN_START * (2 ** min(stufe, 10)))
        self._zaehler_merken()
        return False

    def pruefen(self, pw):
        """True, wenn entsperrt werden darf (ohne Passwort immer). Wartezeit: ApiError 429."""
        with self._lock:          # Versuche nacheinander (PBKDF2 im Lock: kein paralleles Raten)
            return self._pruefen(pw)

    def _alt_pruefen(self, alt):
        if self.hat_passwort and not self._pruefen(alt):
            raise ApiError(403, "wrong_password", "Bisheriges Passwort stimmt nicht")

    # --- Ändern ----------------------------------------------------------------------
    def passwort_setzen(self, neu, alt=None):
        neu = pruefe_passwort(neu)
        with self._lock:
            self._alt_pruefen(alt)
            self.daten["hash"] = _hash(neu)
            self._schreiben()
        return self.zustand()

    def passwort_entfernen(self, alt=None):
        with self._lock:
            self._alt_pruefen(alt)
            self.daten.pop("hash", None)
            self._schreiben()
        return self.zustand()

    def auto_setzen(self, minuten):
        if minuten not in AUTO_MINUTEN or isinstance(minuten, bool):
            raise ApiError(400, "bad_params", "auto: eine von %s Minuten" % ", ".join(map(str, AUTO_MINUTEN)))
        with self._lock:
            self.daten["auto"] = minuten
            self._schreiben()
        return self.zustand()

    def bild_setzen(self, data):
        """Bytes eines Bildes (PNG, JPEG, GIF, WebP – an der Signatur erkannt) als Hintergrund speichern."""
        if len(data) > MAX_BILD:
            raise ApiError(413, "too_large", "Bild größer als %d MB" % (MAX_BILD // (1024 * 1024)))
        typ = bildtyp(data)
        if typ is None:
            raise ApiError(415, "not_an_image", "Kein Bild (PNG, JPEG, GIF oder WebP)")
        with self._lock:
            self._atomar(self.bild_datei, data)
            self.daten["bild"] = typ
            self.daten["hintergrund"] = "bild"
            self.bild_nr += 1
            self._schreiben()
        return self.zustand()

    def _bild_loeschen(self):
        try:
            os.unlink(self.bild_datei)
        except FileNotFoundError:
            pass
        self.daten.pop("bild", None)

    def hintergrund_setzen(self, name):
        """Mitgelieferten Hintergrund wählen; ein eigenes Bild wird dabei gelöscht (es gibt immer genau einen)."""
        if name not in HINTERGRUENDE:
            raise ApiError(400, "bad_params", "Hintergrund: einer von %s" % ", ".join(HINTERGRUENDE))
        with self._lock:
            self._bild_loeschen()
            self.daten["hintergrund"] = name
            self.bild_nr += 1
            self._schreiben()
        return self.zustand()

    def bild_entfernen(self):
        with self._lock:
            self._bild_loeschen()
            if self.daten.get("hintergrund") == "bild":
                self.daten["hintergrund"] = "schwarz"
            self.bild_nr += 1
            self._schreiben()
        return self.zustand()

    def bild(self):
        """(Bytes, MIME) des Hintergrunds oder None. Typ noch einmal an den Bytes geprüft."""
        if self.hintergrund != "bild":
            return None
        try:
            fd = os.open(self.bild_datei, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            return None
        with os.fdopen(fd, "rb") as f:
            data = f.read(MAX_BILD + 1)
        typ = bildtyp(data)
        if typ is None or len(data) > MAX_BILD:
            return None
        return data, typ
