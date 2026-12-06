"""Großer Sprung (Updater U7a, PLAN.md 3g): Ist eine neue Debian-Hauptversion erschienen?

Alle 6 h (erste Prüfung 5 min nach dem Start, wie die OS-Updates) und bei update.pruefen liest der Daemon den Kopf der
Release-Datei von https://deb.debian.org/debian/dists/stable/Release: höchstens MAX_KOPF Bytes (Range-Anfrage; der
Rest der Datei sind Prüfsummen). Nennt sie einen anderen Codename als /etc/os-release (VERSION_CODENAME, hier trixie)
und eine höhere Hauptversion, kommt einmal je Codename ein Angebot in die Inbox (Art "sprung"). Ob das Gerät bereit
wäre (freier Platz, Netzteil), rechnet die Inbox bei jeder Abfrage neu (bereitschaft). Das Upgrade selbst gibt es
nicht (Grenze).
- Nur HTTPS zu deb.debian.org (Zertifikat und Hostname geprüft), ein fester Pfad, keine Weiterleitung, kein Proxy,
  keine Anmeldung, feste Zeitgrenze. Die Datei ist nicht vertrauenswürdig: Origin Debian, Suite stable, Codename nur
  [a-z]{2,24}, Version nur Ziffern und Punkte – sonst gilt sie als ungültig. Die Inbox zeigt sie nur als Text.
- Fehler (kein Netz, Zeitlimit, unerwartete Antwort): nur ein Eintrag im Journal, neuer Versuch im nächsten Takt.
  Die Netzregel des Daemons erlaubt deb.debian.org nur auf Port 443 (Updater U2).
- Nur im Profil dev: ONEHUMANITY_TESTSCHALTER_DEBIAN=http://127.0.0.1:<port> fragt einen Testserver statt
  deb.debian.org (tests/vm/github_server.py).
Reine Funktionen: lies_release, eigenes_system, bereitschaft, ist_sprung (Unit-Tests: tests/unit/test_sprung.py).
"""
from __future__ import annotations

import http.client
import logging
import os
import re
import ssl
import threading
import time

log = logging.getLogger(__name__)

HOST = "deb.debian.org"
PFAD = "/debian/dists/stable/Release"
AGENT = "OneHumanityOS-Updater"           # nichts Persönliches
MAX_KOPF = 8192                           # der Kopf hat etwa 600 Bytes
ZEIT = 20.0                               # Sekunden von der Verbindung bis zum letzten Byte
OS_RELEASE = "/etc/os-release"
PLATZ_NOETIG = 5 * 1000 ** 3              # freier Platz auf / für einen Sprung: 5 GB (großzügig geschätzt)
START_PAUSE = 300.0                       # wie die OS-Updates: erste Prüfung 5 Minuten nach dem Start
TAKT = 6 * 3600.0                         # danach alle 6 Stunden
TESTSCHALTER = "ONEHUMANITY_TESTSCHALTER_DEBIAN"
_TESTBASIS = re.compile(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})")
_CODENAME = re.compile(r"[a-z]{2,24}")
_VERSION = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,3}){0,2}")
_FELD = re.compile(r"([A-Za-z][A-Za-z0-9-]{0,40}):[ \t]*([\x20-\x7e]*)")


class SprungFehler(Exception):
    pass


def testbasis(env):
    """Adresse des Testservers aus der Umgebung: nur im Profil dev und nur http://127.0.0.1:<port>, sonst None."""
    wert = env.get(TESTSCHALTER)
    if not wert:
        return None
    if env.get("ONEHUMANITY_PROFIL") != "dev":
        log.warning("Testschalter %s ignoriert (nur Profil dev)", TESTSCHALTER)
        return None
    m = _TESTBASIS.fullmatch(wert)
    if not m or int(m.group(1)) > 65535:
        log.warning("Testschalter %s ignoriert (nur http://127.0.0.1:<port>)", TESTSCHALTER)
        return None
    return wert


def lies_release(daten):
    """Kopf einer Release-Datei (Bytes) -> {"codename", "version" (oder None)}. Reine Funktion; SprungFehler, wenn
    etwas nicht passt. Gelesen wird bis zur ersten leeren oder eingerückten Zeile (dahinter die Prüfsummen)."""
    if not isinstance(daten, (bytes, bytearray)):
        raise SprungFehler("keine Daten")
    daten = bytes(daten[:MAX_KOPF])
    if len(daten) == MAX_KOPF and b"\n" in daten:
        daten = daten[:daten.rindex(b"\n") + 1]           # abgeschnitten: die letzte, halbe Zeile fällt weg
    felder = {}
    for zeile in daten.split(b"\n"):
        zeile = zeile[:-1] if zeile.endswith(b"\r") else zeile
        if not zeile or zeile[:1] in (b" ", b"\t"):
            break
        try:
            m = _FELD.fullmatch(zeile.decode("ascii"))
        except UnicodeDecodeError:
            m = None
        if not m:
            raise SprungFehler("keine Release-Datei (Kopfzeile ungültig)")
        k = m.group(1).lower()
        if k in felder:
            raise SprungFehler("Feld %s doppelt" % m.group(1))
        felder[k] = m.group(2).strip()
    if felder.get("origin") != "Debian" or felder.get("suite") != "stable":
        raise SprungFehler("keine Release-Datei von Debian stable")
    codename = felder.get("codename", "")
    if not _CODENAME.fullmatch(codename):
        raise SprungFehler("Codename ungültig")
    version = felder.get("version")
    if version is not None and not _VERSION.fullmatch(version):
        raise SprungFehler("Version ungültig")
    return {"codename": codename, "version": version}


def eigenes_system(pfad=OS_RELEASE):
    """{"codename", "version"} aus /etc/os-release (VERSION_CODENAME, VERSION_ID); ungültig oder fehlend: None."""
    try:
        with open(pfad, "rb") as f:
            text = f.read(8192).decode("utf-8", "replace")
    except OSError:
        return {"codename": None, "version": None}
    werte = {}
    for z in text.splitlines():
        k, sep, w = z.partition("=")
        if sep and k.strip() in ("VERSION_CODENAME", "VERSION_ID"):
            werte[k.strip()] = w.strip().strip("\"'")
    c, v = werte.get("VERSION_CODENAME", ""), werte.get("VERSION_ID", "")
    return {"codename": c if _CODENAME.fullmatch(c) else None, "version": v if _VERSION.fullmatch(v) else None}


def _haupt(version):
    return int(version.split(".")[0]) if version else None


def ist_sprung(eigen, stable):
    """Ist Debian stable eine neue Hauptversion für dieses Gerät? Reine Funktion. Anderer Codename genügt, außer
    beide Hauptversionen sind bekannt und stable ist nicht höher (etwa ein Gerät mit testing)."""
    if stable["codename"] == eigen["codename"]:
        return False
    e, s = _haupt(eigen.get("version")), _haupt(stable.get("version"))
    return e is None or s is None or s > e


def bereitschaft(frei, netzteil, noetig=PLATZ_NOETIG):
    """Wäre das Gerät bereit für den Sprung? Reine Funktion. frei: Bytes frei auf / (None: unbekannt); netzteil: am
    Netz (Stromlage aus geraete.py; ohne Akku immer ja). -> {"platz_frei", "platz_noetig", "platz_ok", "netzteil",
    "bereit"}"""
    platz_ok = frei is not None and frei >= noetig
    netz = None if netzteil is None else bool(netzteil)
    return {"platz_frei": frei, "platz_noetig": noetig, "platz_ok": platz_ok, "netzteil": netz,
            "bereit": platz_ok and netz is True}


def freier_platz(pfad="/"):
    """Freie Bytes für normale Benutzer (f_bavail, die vorsichtigere Zahl) oder None."""
    try:
        st = os.statvfs(pfad)
    except OSError:
        return None
    return st.f_bavail * st.f_frsize


def _kurz(e, laenge=120):
    s = ascii(e.__class__.__name__ + (": %s" % e if str(e) else ""))[1:-1]
    return s if len(s) <= laenge else s[:laenge] + "…"


def hole_release(basis=None, ssl_kontext=None, zeit=ZEIT):
    """Kopf der Release-Datei: höchstens MAX_KOPF Bytes. SprungFehler bei Netz- und Zeitfehlern und jedem Status
    außer 200 und 206 (auch bei Weiterleitungen: ihnen folgt der Daemon nicht)."""
    ende = time.monotonic() + zeit
    if basis is None:
        if ssl_kontext is None:
            ssl_kontext = ssl.create_default_context()      # prüft Zertifikat und Hostnamen
            ssl_kontext.minimum_version = ssl.TLSVersion.TLSv1_2
        conn = http.client.HTTPSConnection(HOST, 443, timeout=zeit, context=ssl_kontext)
    else:
        m = _TESTBASIS.fullmatch(basis)
        if not m:
            raise ValueError("Testserver nur unter http://127.0.0.1:<port>")
        conn = http.client.HTTPConnection("127.0.0.1", int(m.group(1)), timeout=zeit)
    try:
        conn.request("GET", PFAD, headers={"User-Agent": AGENT, "Range": "bytes=0-%d" % (MAX_KOPF - 1),
                                           "Accept-Encoding": "identity"})
        sock = conn.sock
        r = conn.getresponse()
        if r.status not in (200, 206):
            raise SprungFehler("HTTP %d" % r.status)
        teile, summe = [], 0
        while summe < MAX_KOPF:
            rest = ende - time.monotonic()
            if rest <= 0:
                raise SprungFehler("Zeitlimit")
            if sock is not None:
                sock.settimeout(rest)                       # kein Lesen über das Zeitlimit hinaus
            stueck = r.read1(MAX_KOPF - summe)
            if not stueck:
                break
            teile.append(stueck)
            summe += len(stueck)
        return b"".join(teile)[:MAX_KOPF]
    except (OSError, http.client.HTTPException) as e:     # auch Zeitüberschreitung und TLS-Fehler
        raise SprungFehler(_kurz(e))
    finally:
        conn.close()


class Sprung:
    """Prüft auf eine neue Debian-Hauptversion und legt das Angebot in die Inbox (inbox.sprung_anbieten, einmal je
    Codename). hole: Funktion ohne Argumente -> Bytes der Release-Datei (Tests)."""

    def __init__(self, inbox, basis=None, os_release=OS_RELEASE, hole=None):
        self.inbox = inbox
        self.os_release = os_release
        self._hole = hole or (lambda: hole_release(basis))
        self._lock = threading.Lock()
        self._halt = threading.Event()
        if basis is not None:
            log.warning("Testschalter %s: Release-Datei vom Testserver %s statt von %s", TESTSCHALTER, basis, HOST)

    def pruefen(self):
        """-> {"ergebnis": "gleich"|"nicht_neuer"|"neu"|"schon_angeboten"|"fehler"|"laeuft", "eigen", "stable",
        "grund"}. Wirft nie; Fehler stehen im Journal."""
        if not self._lock.acquire(blocking=False):
            return {"ergebnis": "laeuft"}
        try:
            return self._pruefen()
        finally:
            self._lock.release()

    def _pruefen(self):
        eigen = eigenes_system(self.os_release)
        if eigen["codename"] is None:
            log.warning("Großer Sprung: kein gültiger VERSION_CODENAME in %s", self.os_release)
            return {"ergebnis": "fehler", "eigen": eigen, "grund": "eigener Codename unbekannt"}
        try:
            stable = lies_release(self._hole())
        except SprungFehler as e:
            log.warning("Großer Sprung: Release-Datei von Debian stable nicht lesbar (%s)", e)
            return {"ergebnis": "fehler", "eigen": eigen, "grund": str(e)}
        erg = {"eigen": eigen, "stable": stable}
        if stable["codename"] == eigen["codename"]:
            log.info("Großer Sprung: Debian stable ist %s wie dieses Gerät", stable["codename"])
            return dict(erg, ergebnis="gleich")
        if not ist_sprung(eigen, stable):
            log.info("Großer Sprung: Debian stable (%s) ist nicht neuer als dieses Gerät (%s)", stable["codename"],
                     eigen["codename"])
            return dict(erg, ergebnis="nicht_neuer")
        if self.inbox.sprung_anbieten(stable["codename"], stable["version"], eigen["codename"]):
            log.info("Großer Sprung: Debian stable ist jetzt %s (%s) – Angebot in der Inbox", stable["codename"],
                     stable["version"] or "Version unbekannt")
            return dict(erg, ergebnis="neu")
        log.info("Großer Sprung: %s schon angeboten", stable["codename"])
        return dict(erg, ergebnis="schon_angeboten")

    def pruefen_starten(self):
        """Im Hintergrund prüfen (update.pruefen); läuft schon eine Prüfung, passiert nichts."""
        threading.Thread(target=self.pruefen, name="grosser-sprung", daemon=True).start()

    def waechter_starten(self, start_pause=START_PAUSE, takt=TAKT):
        def lauf():
            warten = start_pause
            while not self._halt.wait(warten):
                try:
                    self.pruefen()
                except Exception:                       # der Zeitplan darf nicht stehen bleiben
                    log.exception("Großer Sprung")
                warten = takt
        log.info("Großer Sprung: erste Prüfung in %d s, danach alle %d h", start_pause, takt // 3600)
        threading.Thread(target=lauf, name="grosser-sprung-waechter", daemon=True).start()

    def anhalten(self):
        self._halt.set()
