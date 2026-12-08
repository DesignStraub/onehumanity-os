"""Anmeldungen der Web-Kacheln: je Website ein Ordner im verschlüsselten Speicher (Account-Manager H3, Variante B).

Ist der Speicher offen (nach dem ersten Entsperren mit dem Passwort des Geräts, Stand aus konto.stand), bekommt die
erste Kachel einer Website ihren Ordner darin:
  <speicher>/web/<sha256(Host)[:32]>/daten           XDG_DATA_HOME: localStorage, IndexedDB, Service Worker …
  <speicher>/web/<sha256(Host)[:32]>/cookies.sqlite  cog --cookie-jar=sqlite:… – Cookies, also die Anmeldungen
Sonst (kein Passwort, Speicher zu oder nicht angelegt) bleibt alles wie vor H3 im Profil auf tmpfs.

Wie beim Browser-Cache (webcache.py) hat ein Ordner höchstens einen lebenden Prozess: Zwei Netzwerkprozesse von WebKit
auf denselben Cookies sind nicht vorgesehen. Eine zweite Kachel derselben Website beginnt frisch (nicht angemeldet).
Wird die Kachel, die den Ordner hält, gerade geschlossen (gleich wieder geöffnet, Arbeitsraum geladen, aus der Suche
ersetzt), wartet die neue kurz, bis sie ihn freigibt (webcache.frei_warten), und bleibt so angemeldet.
Den Inhalt bestimmt WebKit; der Daemon legt nur die Ordner an und öffnet darin nie eine Datei. Eine Größengrenze wie
beim Cache gibt es nicht: Löschen hieße abmelden.

Nach „Passwort entfernen“ (nur Profil dev) legt der Einstellungs-Dienst den Speicher als weg-* beiseite und vernichtet
seine Schlüssel-Metadaten. Die Dateien darin gehören one: weg_leeren löscht sie, den leeren Ordner entfernt der Dienst.

H6: „Alle Anmeldungen entfernen“ (alle_verwerfen) benennt die Ordner aller Websites in web/.weg-* um und löscht sie
danach ohne Lock; belegte erst, wenn ihre Kachel sie freigibt (der Kern startet die Web-Kacheln dafür neu). Abmelden
wartet, bis kein Ordner mehr belegt ist (warten_frei), bevor der Dienst den Speicher schließt.
"""
from __future__ import annotations

import logging
import os
import shutil
import threading
import time

from .webcache import FREI_WARTEN_S, frei_warten, ordner_name

log = logging.getLogger("onehumanity_os.webprofil")

BASIS = "/var/lib/onehumanity-os/speicher"     # wie speicher.BASIS (der Dienst legt profil darin an)
PROFIL = os.path.join(BASIS, "profil")
WEB = "web"
DATEN = "daten"
COOKIES = "cookies.sqlite"
WEG = "weg-"
WEB_WEG = ".weg-"              # in web/: umbenannt beim Entfernen aller Anmeldungen, wird gelöscht


class WebProfil:
    def __init__(self, speicher=PROFIL, offen=lambda: False):
        self.wurzel = os.path.join(speicher, WEB)
        self.offen = offen          # Ist der Speicher gerade offen? (sperre.Sperre.speicher_offen)
        self._lock = threading.Lock()
        self._frei = threading.Condition(self._lock)    # ein Ordner wurde frei (frei_warten)
        self.frist = FREI_WARTEN_S
        self._belegt = {}           # Ordnername -> Besitzer (der Webview-Prozess)
        self._verwerfen = set()     # H6: beim Freigeben löschen (alle Anmeldungen entfernen, während in Benutzung)
        self._loescher = None       # Thread, der umbenannte Ordner löscht (Abmelden wartet auf ihn)

    def belegen(self, besitzer, url):
        """Ordner der Website für einen Webview-Prozess, oder None: dann bleibt alles im Profil auf tmpfs."""
        try:
            if not self.offen():
                return None
        except Exception as e:        # der Stand darf eine Kachel nie aufhalten
            log.warning("Stand des Speichers unbekannt (%s) – Kachel ohne gespeicherte Anmeldung", e)
            return None
        name = ordner_name(url)
        if name is None:
            return None
        with self._lock:
            if not frei_warten(self._frei, self._belegt, name, self.frist):
                return None
            pfad = os.path.join(self.wurzel, name)
            try:
                for d in (self.wurzel, pfad, os.path.join(pfad, DATEN)):   # jede Stufe 0700 (makedirs: nur die letzte)
                    os.makedirs(d, mode=0o700, exist_ok=True)
            except OSError as e:
                # z. B. ENOKEY: der Speicher wurde inzwischen geschlossen
                log.warning("Speicher für Anmeldungen nicht nutzbar (%s) – Kachel ohne gespeicherte Anmeldung",
                            e.strerror or type(e).__name__)
                return None
            self._belegt[name] = besitzer
            return pfad

    def freigeben(self, besitzer):
        weg = False
        with self._lock:
            namen = [n for n, b in self._belegt.items() if b is besitzer]
            for n in namen:
                del self._belegt[n]
                if n in self._verwerfen:
                    self._verwerfen.discard(n)
                    weg = self._wegbenennen(n) or weg
            if namen:
                self._frei.notify_all()
        if weg:
            self.loeschen_spaeter()

    def in_benutzung(self):
        with self._lock:
            return len(self._belegt)

    def warten_frei(self, frist):
        """Abmelden (H6): warten, bis kein Ordner mehr belegt ist (alle Kacheln enden gerade) und umbenannte gelöscht
        sind, höchstens frist Sekunden. -> True, wenn nichts mehr im Speicher in Benutzung ist."""
        ende = time.monotonic() + frist
        with self._lock:
            while self._belegt:
                rest = ende - time.monotonic()
                if rest <= 0:
                    return False
                self._frei.wait(rest)
            t = self._loescher
        if t is not None:
            t.join(max(0.0, ende - time.monotonic()))
            return not t.is_alive()
        return True

    def _namen(self):
        """Ordner der Websites in web/ (ohne umbenannte). Speicher zu oder web/ fehlt: []."""
        try:
            return [n for n in os.listdir(self.wurzel) if not n.startswith(".")
                    and os.path.isdir(os.path.join(self.wurzel, n)) and not os.path.islink(os.path.join(self.wurzel, n))]
        except OSError:
            return []

    def anzahl(self):
        """Zahl der Websites mit einem Ordner im Speicher (Einstellungen › Konto); None, wenn er zu ist."""
        if not self._ist_offen():
            return None
        return len(self._namen())

    def _ist_offen(self):
        try:
            return bool(self.offen())
        except Exception:
            return False

    def _wegbenennen(self, name):
        """Unter dem Lock: Ordner einer Website sofort aus dem Weg (web/.weg-…), gelöscht wird ohne Lock."""
        try:
            os.rename(os.path.join(self.wurzel, name),
                      os.path.join(self.wurzel, "%s%s-%d" % (WEB_WEG, name, time.time_ns())))
            return True
        except OSError as e:
            log.warning("Ordner einer Website nicht entfernt: %s", e.strerror or type(e).__name__)
            return False

    def alle_verwerfen(self):
        """„Alle Anmeldungen entfernen“ (H6): Cookies und Website-Daten aller Websites löschen. Freie Ordner gleich,
        belegte, sobald ihre Kachel sie freigibt (der Kern startet die Web-Kacheln dafür neu; die neue wartet dann auf
        den Ordner und bekommt einen leeren). -> Zahl der Websites. Speicher zu: 0 (dann liegt nichts darin offen)."""
        if not self._ist_offen():
            return 0
        with self._lock:
            namen = self._namen()
            for n in namen:
                if n in self._belegt:
                    self._verwerfen.add(n)
                else:
                    self._wegbenennen(n)
        self.loeschen_spaeter()
        return len(namen)

    def reste_loeschen(self):
        """Umbenannte Ordner (web/.weg-*) löschen, auch Reste eines abgebrochenen Löschens. Folgt keinem Link."""
        try:
            namen = os.listdir(self.wurzel)
        except OSError:
            return 0
        n = 0
        for name in namen:
            p = os.path.join(self.wurzel, name)
            if not name.startswith(WEB_WEG):
                continue
            if os.path.islink(p) or not os.path.isdir(p):
                try:
                    os.unlink(p)
                except OSError:
                    pass
                continue
            shutil.rmtree(p, ignore_errors=True)
            n += 1
        return n

    def loeschen_spaeter(self):
        """Im eigenen Thread, nach dem vorigen (nie zwei zugleich); Abmelden wartet auf den letzten (warten_frei),
        sonst hielte er beim Schließen Dateien im Speicher offen."""
        with self._lock:
            vorher = self._loescher

            def lauf():
                if vorher is not None:
                    vorher.join()
                try:
                    self.reste_loeschen()
                except Exception:
                    log.exception("Entfernte Anmeldungen nicht gelöscht")
            t = threading.Thread(target=lauf, name="webprofil-weg", daemon=True)
            self._loescher = t
        t.start()


def umgebung(pfad):
    """(XDG_DATA_HOME, Argument für cog) für den Ordner einer Website. Reine Funktion."""
    return os.path.join(pfad, DATEN), "--cookie-jar=sqlite:" + os.path.join(pfad, COOKIES)


def weg_leeren(basis=BASIS):
    """Inhalt beiseitegelegter Speicher (weg-*) löschen; die Ordner selbst entfernt der Einstellungs-Dienst, sobald
    sie leer sind. Folgt keinem Link (rmtree löscht Links, statt ihnen zu folgen). -> Zahl der geleerten Ordner."""
    try:
        namen = os.listdir(basis)
    except OSError:
        return 0
    n = 0
    for name in namen:
        p = os.path.join(basis, name)
        if not name.startswith(WEG) or os.path.islink(p) or not os.path.isdir(p):
            continue
        try:
            eintraege = os.listdir(p)
        except OSError as e:
            log.warning("Alter Speicher %s nicht lesbar: %s", name, e.strerror)
            continue
        for e in eintraege:
            q = os.path.join(p, e)
            if os.path.isdir(q) and not os.path.islink(q):
                shutil.rmtree(q, ignore_errors=True)
            else:
                try:
                    os.unlink(q)
                except OSError:
                    pass
        n += 1
    return n
