"""Sperrbildschirm: Passwort des Geräts, Fehlversuche, Hintergrundbild, automatisches Sperren.

Rein und ohne Sway: Der Kern (core.py) blendet beim Sperren alle Kacheln, Leisten und die Suche aus und zeigt nur
die Sperr-Seite (/sperre); diese Klasse verwaltet sperre.json (0600) und das Bild und lässt Passwörter prüfen.
Keine Nutzernamen: Das Passwort gehört zum Gerät, nicht zu einem Konto.

Seit Account-Manager H2 prüft der Einstellungs-Dienst (root) das Passwort: Hash und Fehlversuche liegen nur bei ihm
(Klasse Konto, root 0600). Der Daemon und alles andere als Benutzer one können den Hash nicht lesen, also auch nicht
offline durchprobieren, und das Passwort nicht durch eine kaputte sperre.json entfernen. Ein Passwort aus der Zeit
vor H2 (Feld "hash" in sperre.json) übergibt der Daemon beim ersten Kontakt an den Dienst und löscht es danach hier.
Bis das geklappt hat, prüft er es wie vor H2 selbst – niemand wird ausgesperrt. Ist der Dienst nicht erreichbar und
kein Passwort mehr hier, gilt das Gerät als gesperrt (lieber zu als offen).

Seit H3 hängt am Passwort auch der verschlüsselte Speicher für Anmeldungen: Der Dienst öffnet ihn beim ersten
richtigen Passwort nach dem Start (und nach dem Abmelden, H6) und meldet seinen Stand in jeder Antwort ("speicher").
Der Daemon merkt sich nur diesen Stand (speicher_offen, für webprofil.py); er öffnet und sieht keine Schlüssel.
Schließen lässt er ihn beim Abmelden (speicher_schliessen, konto.py).

Grenze (siehe docs/security.md): Das ist eine Sperre der Oberfläche – der Daemon zeigt nichts anderes und nimmt
außer sperre.* keine Befehle an. Es ist keine ext-session-lock des Compositors.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time

from . import passwort
from .core import ApiError
from .passwort import FREI_VERSUCHE, MAX_LAENGE, MIN_LAENGE, WARTEN_MAX, WARTEN_START  # noqa: F401 (für Befehle)

log = logging.getLogger("onehumanity_os.sperre")

ITERATIONEN = passwort.ITERATIONEN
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
    try:
        return passwort.neues(pw)
    except passwort.Ungueltig as e:
        raise ApiError(400, e.code, e.meldung)


def _hash(pw, salz=None, iterationen=None):
    return passwort.hash_neu(pw, salz, iterationen or ITERATIONEN)


def speicher_lesen(s):
    """Stand des verschlüsselten Speichers aus einer Antwort des Dienstes (H3) -> {"verfuegbar", "da", "offen",
    "fehler"} oder None (fehlt oder ungültig: dann gilt er als zu). Reine Funktion."""
    if not isinstance(s, dict) or not all(isinstance(s.get(k), bool) for k in ("verfuegbar", "da", "offen")):
        return None
    f = s.get("fehler")
    return {"verfuegbar": s["verfuegbar"], "da": s["da"], "offen": s["da"] and s["offen"],
            "fehler": f[:300] if isinstance(f, str) and f else None}


def pruefe_datei(d):
    """sperre.json streng prüfen (unbekannte Schlüssel, falsche Typen: ungültig). "hash" und die Zähler gibt es nur
    noch für ein Passwort aus der Zeit vor H2, das der Einstellungs-Dienst noch nicht übernommen hat."""
    if not isinstance(d, dict) or set(d) - {"hash", "auto", "bild", "hintergrund", "fehlversuche", "warten_bis"}:
        raise ValueError("unbekannte Schlüssel")
    if d.get("hash") is not None:
        passwort.pruefe_eintrag(d["hash"])
    if d.get("auto", 0) not in AUTO_MINUTEN or isinstance(d.get("auto"), bool):
        raise ValueError("auto")
    if d.get("bild") not in (None,) + BILD_TYPEN:
        raise ValueError("bild")
    if d.get("hintergrund", "schwarz") not in HINTERGRUENDE + ("bild",):
        raise ValueError("hintergrund")
    passwort.pruefe_zaehler(d)
    return d


class Sperre:
    def __init__(self, ordner, uhr=time.monotonic, wand=time.time, dienst=None, pflicht=False):
        self.datei = os.path.join(ordner, "sperre.json")
        self.bild_datei = os.path.join(ordner, "sperre-bild")
        self.uhr = uhr            # monoton: Wartezeit im laufenden Betrieb
        self.wand = wand          # Wanduhr: nur um eine Wartezeit über einen Neustart zu retten
        # Befehl an den Einstellungs-Dienst: dienst(befehl, args) -> Ergebnis, Fehler als ApiError
        # (einstellungen.dienst_befehl). None: kein Dienst, das Passwort liegt wie vor H2 in sperre.json (Tests).
        self.dienst = dienst
        self.pflicht = pflicht    # Profil user: ein Passwort ist Pflicht, Entfernen geht nicht
        self._lock = threading.RLock()
        self._versuche = passwort.Versuche(uhr, wand)     # nur für ein Passwort in sperre.json (vor H2)
        # letzter Stand des Dienstes {"passwort": bool, "fehler": str|None, "speicher": speicher_lesen(…)};
        # None: unbekannt
        self._konto = None
        self.nach_entfernen = None    # H3: nach „Passwort entfernen“ (beiseitegelegten Speicher leeren, __main__)
        self.websites = None          # H6: () -> Zahl der Websites mit Anmeldungen im Speicher (webprofil.anzahl)
        self._konto_warten_bis = 0.0                      # monoton: so lange nimmt der Dienst keinen Versuch an
        self._abgleich_zeit = None                        # monoton: letzter Versuch, den Dienst zu erreichen
        self.lokal_grund = None   # warum ein Passwort aus der Zeit vor H2 noch hier liegt (Meldung des Dienstes)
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
            # Hintergrund und Zeit fallen auf den Standard zurück – laut melden (Journal, Einstellungen). Ein Passwort
            # verliert das Gerät dadurch seit H2 nicht mehr: Das liegt im Einstellungs-Dienst.
            self.fehler = "sperre.json ungültig – %s" % e
            self.daten = {}
            return
        # Fehlversuche überstehen einen Neustart (sonst gäbe es nach jedem Ausschalten 5 freie Versuche).
        # Wurde die Uhr zurückgestellt, wartet man höchstens die längste Wartezeit.
        self._versuche.laden({"fehlversuche": d.pop("fehlversuche", 0), "warten_bis": d.pop("warten_bis", 0)})
        self.daten = d

    def _schreiben(self):
        d = dict(self.daten)
        d.update(self._versuche.fuer_datei())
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

    # --- Einstellungs-Dienst (H2) --------------------------------------------------
    @property
    def im_dienst(self):
        """Prüft der Einstellungs-Dienst das Passwort? Nicht ohne Dienst und nicht, solange ein Passwort aus der Zeit
        vor H2 noch in sperre.json liegt."""
        return self.dienst is not None and not self.daten.get("hash")

    def _an_dienst(self, befehl, args=None):
        """Befehl an den Dienst; jede Antwort enthält seinen Stand (passwort, warten, fehler) und wird gemerkt."""
        z = self.dienst(befehl, args or {})
        if not isinstance(z, dict) or not isinstance(z.get("passwort"), bool):
            raise ApiError(502, "bad_service_reply", "ungültige Antwort des Einstellungs-Dienstes")
        w = z.get("warten")
        w = w if type(w) is int and 0 <= w <= WARTEN_MAX else 0
        f = z.get("fehler")
        self._konto = {"passwort": z["passwort"], "fehler": f[:300] if isinstance(f, str) else None,
                       "speicher": speicher_lesen(z.get("speicher"))}
        self._konto_warten_bis = self.uhr() + w
        return z

    def _stand_nach_fehler(self):
        """Nach einer Ablehnung (Wartezeit, falsches Passwort): Stand neu holen, damit die Seite die Wartezeit sieht."""
        try:
            self._an_dienst("konto.stand")
        except ApiError:
            pass

    def _abgleichen(self, nur_wenn_faellig=False):
        """Stand vom Dienst holen; ein Passwort aus sperre.json (vor H2) dabei übergeben und hier löschen.
        False: Dienst nicht erreicht (oder er konnte das Passwort nicht übernehmen – dann bleibt es hier)."""
        if self.dienst is None:
            return False
        jetzt = self.uhr()
        if nur_wenn_faellig and self._abgleich_zeit is not None and jetzt - self._abgleich_zeit < 1.0:
            return False
        self._abgleich_zeit = jetzt
        alt = self.daten.get("hash")
        try:
            if not alt:
                self._an_dienst("konto.stand")
                return True
            z = self._an_dienst("konto.uebernehmen", {"hash": alt})
        except ApiError as e:
            if alt:
                self.lokal_grund = e.message
            return False
        if z.get("uebernommen") is True:
            log.info("Passwort aus sperre.json an den Einstellungs-Dienst übergeben")
        else:
            log.warning("Der Einstellungs-Dienst hat schon ein Passwort; das aus sperre.json verfällt")
        self.daten.pop("hash", None)
        self._versuche = passwort.Versuche(self.uhr, self.wand)
        self.lokal_grund = None
        try:
            self._schreiben()
        except OSError as e:
            log.error("sperre.json nicht geschrieben (%s): das alte Passwort steht dort noch", e.strerror)
        return True

    def abgleichen(self, versuche=1, pause=0.5, schlafen=time.sleep):
        """Beim Start des Daemons: den Dienst bis zu versuche-mal fragen (er startet kurz vor der Sitzung).
        True: Stand bekannt bzw. Passwort übergeben."""
        for i in range(max(1, versuche)):
            with self._lock:
                if self._abgleichen():
                    return True
            if i + 1 < versuche:
                schlafen(pause)
        if self.dienst is not None:
            log.warning("Einstellungs-Dienst nicht erreicht: %s", "Passwort wie vor H2 im Daemon geprüft"
                        if self.daten.get("hash") else "Gerät bleibt gesperrt, bis er antwortet")
        return False

    # --- Abfragen ----------------------------------------------------------------
    @property
    def hat_passwort(self):
        if not self.im_dienst:
            return bool(self.daten.get("hash"))
        with self._lock:
            if self._konto is None:
                self._abgleichen(nur_wenn_faellig=True)
            return True if self._konto is None else self._konto["passwort"]    # unbekannt: lieber gesperrt

    @property
    def speicher(self):
        """Letzter Stand des verschlüsselten Speichers vom Dienst (H3) oder None (unbekannt, kein Dienst, vor H3)."""
        k = self._konto
        return k.get("speicher") if k is not None and self.im_dienst else None

    def speicher_offen(self):
        """Ist der Speicher für Anmeldungen offen? Für webprofil.WebProfil (jede neue Web-Kachel fragt hier)."""
        s = self.speicher
        return bool(s and s["offen"])

    def speicher_schliessen(self):
        """Abmelden (H6, konto.Konto): den Dienst den Speicher schließen lassen, wenn alle Kacheln beendet sind.
        -> "zu", "teilweise" (Dateien darin noch in Benutzung) oder None (kein Speicher oder kein Dienst). Dienst nicht
        erreichbar oder Speicher nicht geschlossen: ApiError (dann bleibt er offen)."""
        if not self.im_dienst:
            return None
        with self._lock:
            z = self._an_dienst("konto.abmelden")
        if self.speicher_offen():
            raise ApiError(502, "not_closed", self._konto_meldung() or "Speicher nicht geschlossen")
        zu = z.get("zu")
        return zu if zu in ("zu", "teilweise") else None

    @property
    def fehlversuche(self):
        """Fehlversuche eines Passworts in sperre.json (vor H2); die des Dienstes kennt der Daemon nicht."""
        return self._versuche.fehlversuche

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
        if self.im_dienst:
            return max(0, int(math.ceil(self._konto_warten_bis - self.uhr())))
        return self._versuche.warten()

    def _konto_meldung(self):
        """Was mit dem Passwort nicht stimmt (Einstellungen › Konto); Fehler von sperre.json stehen in fehler."""
        if self.lokal_grund:
            return "Passwort noch nicht im Einstellungs-Dienst (%s) – der Daemon prüft es wie bisher" % self.lokal_grund
        if self.im_dienst and self._konto is None:
            return "Einstellungs-Dienst nicht erreichbar – das Passwort lässt sich gerade nicht prüfen"
        if self.im_dienst and self._konto.get("fehler"):
            return self._konto["fehler"]
        s = self.speicher
        if s and s["fehler"]:
            return s["fehler"]
        return None

    def zustand(self):
        pw = self.hat_passwort
        return {"passwort": pw, "pflicht": self.pflicht, "auto": self.auto, "auto_werte": list(AUTO_MINUTEN),
                "hintergrund": self.hintergrund, "hintergruende": list(HINTERGRUENDE),
                "bild": bool(self.daten.get("bild")), "bild_nr": self.bild_nr, "warten": self.warten(),
                "fehler": self.fehler, "konto_fehler": self._konto_meldung(), "speicher": self._speicher_zustand()}

    def _speicher_zustand(self):
        """Für Einstellungen › Konto: {"verfuegbar", "da", "offen", "websites"} oder None (unbekannt). websites (H6):
        Zahl der Websites mit gespeicherten Anmeldungen, nur solange er offen ist (sonst None)."""
        s = self.speicher
        if s is None:
            return None
        d = {k: s[k] for k in ("verfuegbar", "da", "offen")}
        n = None
        if s["offen"] and self.websites is not None:
            try:
                n = self.websites()
            except Exception as e:      # zählen darf die Einstellungen nie aufhalten
                log.warning("Websites im Speicher nicht gezählt: %s", e)
        d["websites"] = n
        return d

    # --- Prüfen (zählt Fehlversuche, auch beim Ändern in den Einstellungen) ---------------------------
    def _lokal_pruefen(self, pw):
        """Passwort aus sperre.json (vor H2) selbst prüfen; Wartezeit: ApiError 429."""
        rest = self._versuche.warten()
        if rest > 0:
            raise ApiError(429, "too_many_attempts", "Zu viele Versuche – noch %d s warten" % rest)
        if not self.daten.get("hash"):
            return True
        if passwort.stimmt(pw, self.daten["hash"]):
            if self._versuche.erfolg():
                self._zaehler_merken()
            return True
        self._versuche.fehler()
        self._zaehler_merken()
        return False

    def _vorbereiten(self):
        """Vor jedem Prüfen und Ändern: ein Passwort aus der Zeit vor H2 an den Dienst übergeben, wenn er antwortet."""
        if self.dienst is not None and self.daten.get("hash"):
            self._abgleichen()

    def pruefen(self, pw):
        """True, wenn entsperrt werden darf (ohne Passwort immer). Wartezeit: ApiError 429; Dienst nicht erreichbar:
        ApiError 503 (dann bleibt es gesperrt)."""
        with self._lock:          # Versuche nacheinander (PBKDF2 im Lock: kein paralleles Raten)
            self._vorbereiten()
            if not self.im_dienst:
                return self._lokal_pruefen(pw)
            try:
                z = self._an_dienst("konto.pruefen", {"passwort": pw if isinstance(pw, str) else ""})
            except ApiError as e:
                if e.code == "too_many_attempts":
                    self._stand_nach_fehler()
                raise
            return z.get("stimmt") is True

    def _alt_lokal(self, alt):
        if self.daten.get("hash") and not self._lokal_pruefen(alt):
            raise ApiError(403, "wrong_password", "Bisheriges Passwort stimmt nicht")

    # --- Ändern ----------------------------------------------------------------------
    def passwort_setzen(self, neu, alt=None):
        neu = pruefe_passwort(neu)
        alt = alt if isinstance(alt, str) else None
        with self._lock:
            self._vorbereiten()
            if self.im_dienst:
                try:
                    self._an_dienst("konto.setzen", {"neu": neu, "alt": alt})
                    return self.zustand()
                except ApiError as e:
                    self._stand_nach_fehler()
                    # Der Dienst kann nicht speichern (Unit von vor H2 ohne Zustandsordner) und hat kein Passwort:
                    # dann wie vor H2 hier – sonst bliebe ein Gerät im Profil user in der Einrichtung hängen.
                    if e.code != "not_writable" or self._konto is None or self._konto["passwort"]:
                        raise
                    log.warning("Einstellungs-Dienst kann das Passwort nicht speichern (%s): es liegt im Daemon",
                                e.message)
                    self.lokal_grund = e.message
            self._alt_lokal(alt)
            self.daten["hash"] = _hash(neu)
            self._schreiben()
        return self.zustand()

    def passwort_entfernen(self, alt=None):
        if self.pflicht:
            raise ApiError(409, "not_possible", "Im Profil user ist das Passwort Pflicht")
        alt = alt if isinstance(alt, str) else None
        with self._lock:
            self._vorbereiten()
            if self.im_dienst:
                try:
                    self._an_dienst("konto.entfernen", {"alt": alt})
                except ApiError:
                    self._stand_nach_fehler()
                    raise
                if self.nach_entfernen is not None:
                    try:
                        self.nach_entfernen()
                    except Exception as e:    # Aufräumen darf das Entfernen nie scheitern lassen
                        log.error("Aufräumen nach „Passwort entfernen“: %s", e)
                return self.zustand()
            self._alt_lokal(alt)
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
