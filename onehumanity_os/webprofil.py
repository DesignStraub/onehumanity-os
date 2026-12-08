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
"""
from __future__ import annotations

import logging
import os
import shutil
import threading

from .webcache import FREI_WARTEN_S, frei_warten, ordner_name

log = logging.getLogger("onehumanity_os.webprofil")

BASIS = "/var/lib/onehumanity-os/speicher"     # wie speicher.BASIS (der Dienst legt profil darin an)
PROFIL = os.path.join(BASIS, "profil")
WEB = "web"
DATEN = "daten"
COOKIES = "cookies.sqlite"
WEG = "weg-"


class WebProfil:
    def __init__(self, speicher=PROFIL, offen=lambda: False):
        self.wurzel = os.path.join(speicher, WEB)
        self.offen = offen          # Ist der Speicher gerade offen? (sperre.Sperre.speicher_offen)
        self._lock = threading.Lock()
        self._frei = threading.Condition(self._lock)    # ein Ordner wurde frei (frei_warten)
        self.frist = FREI_WARTEN_S
        self._belegt = {}           # Ordnername -> Besitzer (der Webview-Prozess)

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
        with self._lock:
            namen = [n for n, b in self._belegt.items() if b is besitzer]
            for n in namen:
                del self._belegt[n]
            if namen:
                self._frei.notify_all()

    def in_benutzung(self):
        with self._lock:
            return len(self._belegt)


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
