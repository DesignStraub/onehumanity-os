"""Browser-Cache der Web-Kacheln: je Website ein Ordner auf der Platte (~/.cache/onehumanity-os/web).

Dauerhaft wird nur, was WebKit unter XDG_CACHE_HOME ablegt: HTTP-Cache (wpe/WebKitCache), HSTS,
CacheStorage – und der Shader-Cache von Mesa. Alles andere bleibt im Profil auf tmpfs (Cookies,
localStorage, IndexedDB) und ist beim Schließen der Kachel weg wie bisher.

Ein Ordner hat höchstens einen lebenden Prozess: zwei Netzwerkprozesse von WebKit auf einem Cache-Ordner
sind nicht vorgesehen. Eine zweite Kachel derselben Website bekommt den flüchtigen Cache im Profil. Wird die Kachel,
die den Ordner hält, gerade geschlossen, wartet eine neue kurz, bis sie ihn freigibt (frei_warten).
Alle Ordner zusammen höchstens GRENZE Bytes: nach dem Schließen einer Kachel fliegen die am längsten
unbenutzten Websites zuerst (WebKit begrenzt jeden einzelnen Ordner zusätzlich selbst).

Den Inhalt eines Website-Ordners bestimmt WebKit, auch der Web-Prozess in seiner Sandbox (WebKit hängt den Ordner
dort schreibbar ein; Befund vom 6.12., PLAN 3k). Der Daemon öffnet darin deshalb nie eine Datei: Er zählt nur
(lstat, ohne Links zu folgen) und löscht ganze Ordner. Wann eine Website zuletzt benutzt wurde, steht in einer
eigenen Marke neben den Ordnern (MARKEN), die keine Sandbox sieht.
"""
from __future__ import annotations

import errno
import hashlib
import logging
import os
import shutil
import stat
import threading
import time
from urllib.parse import urlsplit

log = logging.getLogger("onehumanity_os.webcache")

GRENZE = 512 * 1024 * 1024
MARKEN = "-zuletzt"       # Ordner neben dem Cache (web-zuletzt): je Website eine leere Datei, Änderungszeit =
                          # letzte Benutzung. Frühere Versionen legten ".zuletzt" in den Ordner der Website; dort
                          # fasst der Daemon sie nicht mehr an, sie verschwindet mit dem Ordner.
WEG = ".weg-"             # umbenannt, wird gelöscht (Umbenennen geht sofort, Löschen dauert)
NAME_LAENGE = 32
NEU_RECHNEN = 30.0        # Größe für die Einstellungen höchstens so alt (Sekunden)
# Höchstens so lange wartet eine neue Kachel auf den Ordner ihrer Website, wenn ihn eine Kachel hält, die gerade
# endet. Deren _reap gibt ihn erst frei, wenn cog samt Kindern beendet ist (in der VM: 50–80 ms nach dem
# Schließen). Danach beginnt die neue ohne (Cache flüchtig, bei webprofil nicht angemeldet).
FREI_WARTEN_S = 2.0


def ordner_name(url):
    """Ordner einer Website: SHA-256 des Hostnamens – kein Pfad aus Eingaben, kein Klartext auf der Platte."""
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return None
    if not host:
        return None
    return hashlib.sha256(host.lower().encode("utf-8")).hexdigest()[:NAME_LAENGE]


def endet(besitzer):
    """Wird der Prozess, der einen Ordner hält, gerade beendet (oder ist er schon zu Ende)? Unbekannt: nein."""
    try:
        return bool(besitzer.endet())
    except Exception:
        return False


def frei_warten(frei, belegt, name, frist=FREI_WARTEN_S):
    """Mit gehaltenem Lock von frei (threading.Condition, freigeben ruft notify_all): Hält den Ordner name ein
    Prozess, der gerade endet, höchstens frist Sekunden warten, bis er ihn freigibt. Ein lebender Besitzer: gleich
    zurück. Gewartet wird auch unter dem Lock des Kerns (Kachel starten); das Freigeben im Thread _reap braucht
    ihn nicht. -> True, wenn der Ordner frei ist."""
    anfang = time.monotonic()
    ende = anfang + frist
    gewartet = False
    while name in belegt:
        rest = ende - time.monotonic()
        if not endet(belegt[name]):
            return False
        if rest <= 0:
            log.warning("Ordner einer Website nach %.1f s noch von einer endenden Kachel belegt – die neue beginnt "
                        "ohne", frist)
            return False
        gewartet = True
        frei.wait(rest)
    if gewartet:
        log.info("Ordner einer Website nach %d ms frei (die Kachel davor endete gerade)",
                 (time.monotonic() - anfang) * 1000)
    return True


def belegung(pfad):
    """Belegter Platz in Bytes (Blöcke auf der Platte); folgt keinen Links."""
    summe = 0
    for wurzel, ordner, dateien in os.walk(pfad):
        for n in ordner + dateien:
            try:
                summe += os.lstat(os.path.join(wurzel, n)).st_blocks * 512
            except OSError:
                pass
    return summe


class WebCache:
    def __init__(self, ordner, an=True, grenze=GRENZE, uhr=time.monotonic, marken=None):
        self.ordner = ordner
        self.marken = marken or os.path.normpath(ordner) + MARKEN
        self.an = bool(an)
        self.grenze = grenze
        self.uhr = uhr
        self._lock = threading.Lock()
        self._frei = threading.Condition(self._lock)   # ein Ordner wurde frei (frei_warten)
        self.frist = FREI_WARTEN_S
        self._belegt = {}          # Ordnername -> Besitzer (der Webview-Prozess)
        self._verwerfen = set()    # beim Freigeben löschen (geleert oder abgeschaltet, während in Benutzung)
        self._laeuft = False       # Aufräumen läuft (eigener Thread)
        self._nochmal = False
        self._stand = None         # (Bytes, Websites, Zeitpunkt) der letzten Zählung

    def _pfad(self, name):
        return os.path.join(self.ordner, name)

    def _marke(self, name):
        return os.path.join(self.marken, name)

    # --- Kacheln --------------------------------------------------------------------------------
    def belegen(self, besitzer, url):
        """Cache-Ordner für einen Webview-Prozess, oder None: dann bleibt sein Cache flüchtig im Profil."""
        if not self.an:
            return None
        name = ordner_name(url)
        if name is None:
            return None
        with self._lock:
            if not frei_warten(self._frei, self._belegt, name, self.frist) or name in self._verwerfen \
                    or not self.an:
                return None
            pfad = self._pfad(name)
            try:
                os.makedirs(self.ordner, mode=0o700, exist_ok=True)
                os.makedirs(pfad, mode=0o700, exist_ok=True)
                self._markieren(name)
            except OSError as e:
                log.warning("Cache-Ordner nicht nutzbar (%s) – Kachel ohne dauerhaften Cache", e.strerror)
                return None
            self._belegt[name] = besitzer
            return pfad

    def freigeben(self, besitzer):
        """Prozess beendet: Ordner wieder frei (oder weg, falls inzwischen geleert/abgeschaltet)."""
        weg = []
        with self._lock:
            namen = [n for n, b in self._belegt.items() if b is besitzer]
            for n in namen:
                del self._belegt[n]
                if n in self._verwerfen or not self.an:
                    self._verwerfen.discard(n)
                    weg.append(self._wegbenennen(n))
                else:
                    try:
                        self._markieren(n)
                    except OSError as e:
                        log.warning("Browser-Cache: letzte Benutzung nicht gemerkt (%s)", e.strerror)
            if namen:
                self._frei.notify_all()
        self._loeschen(weg)
        if namen:
            self.aufraeumen_spaeter()

    def _markieren(self, name):
        """Letzte Benutzung merken. Die Marke liegt außerhalb jeder Sandbox; trotzdem nie einem Link folgen und nie
        warten (O_NONBLOCK: eine FIFO öffnet sich sofort oder gar nicht), nur eine gewöhnliche Datei berühren."""
        os.makedirs(self.marken, mode=0o700, exist_ok=True)
        fd = os.open(self._marke(name), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError(errno.EINVAL, "Marke ist keine Datei")
            os.utime(fd)
        finally:
            os.close(fd)

    def _zuletzt(self, name):
        """Zeit der letzten Benutzung, 0.0 ohne gültige Marke (dann fliegt die Website zuerst)."""
        try:
            st = os.lstat(self._marke(name))
        except OSError:
            return 0.0
        return st.st_mtime if stat.S_ISREG(st.st_mode) else 0.0

    def _marke_weg(self, name):
        try:
            os.unlink(self._marke(name))
        except FileNotFoundError:
            pass
        except OSError as e:
            log.warning("Browser-Cache: Marke nicht gelöscht (%s)", e.strerror)

    def _wegbenennen(self, name):
        """Unter dem Lock: sofort aus dem Weg (Umbenennen), gelöscht wird danach ohne Lock."""
        ziel = self._pfad("%s%s-%d" % (WEG, name, time.time_ns()))
        try:
            os.rename(self._pfad(name), ziel)
        except OSError:
            return None
        self._marke_weg(name)
        return ziel

    @staticmethod
    def _loeschen(pfade):
        for p in pfade:
            if p:
                shutil.rmtree(p, ignore_errors=True)

    # --- Größe begrenzen ------------------------------------------------------------------------
    def aufraeumen(self):
        """Am längsten unbenutzte freie Ordner löschen, bis alle zusammen unter der Grenze liegen.
        Rückgabe: Zahl der gelöschten Websites."""
        try:
            namen = os.listdir(self.ordner)
        except OSError:
            self._stand = (0, 0, self.uhr())
            return 0
        weg, eintraege, gesamt = [], [], 0
        for n in namen:
            p = self._pfad(n)
            if n.startswith(WEG):
                weg.append(p)              # Rest eines abgebrochenen Löschens
                continue
            if os.path.islink(p) or not os.path.isdir(p):
                continue
            g = belegung(p)
            eintraege.append((self._zuletzt(n), n, g))
            gesamt += g
        eintraege.sort()
        geloescht = 0
        with self._lock:
            for _zuletzt, n, g in eintraege:
                if gesamt <= self.grenze:
                    break
                if n in self._belegt:
                    continue
                weg.append(self._wegbenennen(n))
                gesamt -= g
                geloescht += 1
            self._stand = (gesamt, len(eintraege) - geloescht, self.uhr())
            self._waisen_weg()
        self._loeschen(weg)
        if geloescht:
            log.info("Browser-Cache: %d Website(s) gelöscht (Grenze %d MB)", geloescht, self.grenze >> 20)
        return geloescht

    def _waisen_weg(self):
        """Unter dem Lock: Marken ohne Ordner (Rest eines Absturzes zwischen Umbenennen und Marke löschen)."""
        try:
            namen = os.listdir(self.marken)
        except OSError:
            return
        for n in namen:
            if n not in self._belegt and not os.path.isdir(self._pfad(n)):
                self._marke_weg(n)

    def aufraeumen_spaeter(self):
        """Im eigenen Thread (Zählen dauert bei vollem Cache einen Moment); läuft nie doppelt."""
        with self._lock:
            if self._laeuft:
                self._nochmal = True
                return
            self._laeuft = True

        def lauf():
            while True:
                try:
                    self.aufraeumen()
                except Exception:
                    log.exception("Browser-Cache aufräumen fehlgeschlagen")
                with self._lock:
                    if not self._nochmal:
                        self._laeuft = False
                        return
                    self._nochmal = False
        threading.Thread(target=lauf, name="webcache", daemon=True).start()

    # --- Einstellungen --------------------------------------------------------------------------
    def leeren(self):
        """Alles löschen; Ordner in Benutzung beim Schließen ihrer Kachel."""
        with self._lock:
            try:
                namen = os.listdir(self.ordner)
            except OSError:
                namen = []
            frei = [n for n in namen if not n.startswith(WEG) and n not in self._belegt]
            weg = [self._wegbenennen(n) for n in frei]
            self._verwerfen.update(self._belegt)
            spaeter = len(self._belegt)
            self._stand = None
        threading.Thread(target=self._loeschen, args=(weg,), name="webcache-leeren", daemon=True).start()
        self.aufraeumen_spaeter()
        return {"geloescht": len([p for p in weg if p]), "beim_schliessen": spaeter}

    def schalten(self, an):
        self.an = bool(an)
        if not self.an:
            return self.leeren()
        return {"geloescht": 0, "beim_schliessen": 0}

    def zustand(self):
        stand = self._stand
        if stand is None or self.uhr() - stand[2] > NEU_RECHNEN:
            self.aufraeumen_spaeter()
        with self._lock:
            benutzt = len(self._belegt)
        return {"verfuegbar": True, "an": self.an, "grenze": self.grenze,
                "bytes": stand[0] if stand else None, "websites": stand[1] if stand else None,
                "in_benutzung": benutzt}
