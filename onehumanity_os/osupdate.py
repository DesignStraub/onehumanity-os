"""OS-Updates im Daemon (Updater U5, PLAN.md 3g). Nur der Daemon spricht mit GitHub; prüfen und entpacken darf nur
der Einstellungs-Dienst (root, update.installieren).

Ablauf von update.pruefen (eine Prüfung zur Zeit, sonst 409 busy):
1. Stand vom Einstellungs-Dienst (update.stand): aktive Version, wartende Version, Liste "abgelehnt".
2. Die letzten ANZAHL Releases von REPO (eine API-Abfrage ohne Anmeldung, nicht aus dem Zwischenspeicher).
3. Jedes Release streng prüfen (pruefe_release, reine Funktion): kein Entwurf; Tag v<Version> (SemVer ohne
   führende Nullen); Vorabversion nur im Kanal vorschau; die Dateien onehumanity-os-<v>.zip und .minisig
   hochgeladen, Größe in den Grenzen, SHA-256 aus GitHubs digest. Daten von GitHub sind nicht vertrauenswürdig;
   Meldungen nennen sie nur als druckbares ASCII, gekürzt.
4. Angebot (waehle, reine Funktion): die höchste geprüfte Version, die neuer ist als die aktive und nicht auf der
   Liste "abgelehnt" steht. Wartet sie (oder eine neuere) schon auf den Neustart, lädt der Daemon nichts.
5. Laden in den Download-Ordner (one, 0755): erst als .laden-<zufall>, Rechte 0644 (der Dienst ist root ohne
   CAP_DAC_OVERRIDE und liest nur, was die Rechte erlauben), SHA-256 vergleichen, dann unter die festen Namen
   umbenennen, die der Dienst erwartet.
6. update.installieren mit eigener, längerer Wartezeit (ZEIT_DIENST). Ging die Antwort verloren (Zeitlimit) oder
   wartete die Version schon, zählt es als Erfolg, wenn der Dienst die Version danach als wartend nennt. Danach
   kommen die Dateien wieder weg, auch bei einem Fehler.
"""
from __future__ import annotations

import logging
import os
import re
import tempfile
import threading

from . import ospaket
from .apppaket import PaketFehler, sha256_aus_digest
from .core import ApiError

log = logging.getLogger(__name__)

REPO = ("DesignStraub", "onehumanity-os")       # PLAN.md 3g, Frage 1 (muss öffentlich sein)
DOWNLOAD = "/var/lib/onehumanity-os/download"   # gehört one (install.sh); der Dienst liest von hier
PAKET_DATEI = "onehumanity-os.zip"              # feste Namen, wie einstellungen_dienst.PAKET_DATEI
SIGNATUR_DATEI = PAKET_DATEI + ".minisig"
MAX_SIGNATUR = 4096                             # wie einstellungen_dienst.MAX_SIGNATUR
ANZAHL = 10                                     # Releases je Prüfung (eine Seite, eine API-Abfrage)
MAX_ASSETS = 100
ZEIT_DIENST = 300.0                             # Sekunden für Prüfen und Entpacken im Einstellungs-Dienst
KANAELE = ospaket.KANAELE
_ZEIT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")


def _zeigen(text, laenge=40):
    """Angaben von GitHub in Meldungen nur als druckbares ASCII, gekürzt."""
    s = ascii(text)[1:-1] if isinstance(text, str) else ascii(text)
    return s if len(s) <= laenge else s[:laenge] + "…"


def pruefe_release(rel, kanal):
    """Ein Release aus der GitHub-API -> (Angebot, None) oder (None, Grund). Reine Funktion.

    Angebot: {"version", "tag", "vorschau", "veroeffentlicht" (ISO oder None),
              "paket": {"name", "groesse", "sha256"}, "signatur": {"name", "groesse", "sha256"}}"""
    if not isinstance(rel, dict):
        return None, "Release ist kein Objekt"
    tag = rel.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v") or not ospaket.strenge_version(tag[1:]):
        return None, "Tag %s ist nicht v<Version> (SemVer ohne führende Nullen)" % _zeigen(tag)
    version = tag[1:]
    if rel.get("draft") is not False:
        return None, "%s ist ein Entwurf" % tag
    vorab = rel.get("prerelease")
    if type(vorab) is not bool:
        return None, "%s: Angabe prerelease fehlt" % tag
    if vorab and kanal != "vorschau":
        return None, "%s ist eine Vorabversion (nur im Kanal Vorschau)" % tag
    assets = rel.get("assets")
    if not isinstance(assets, list) or len(assets) > MAX_ASSETS:
        return None, "%s: Liste der Dateien fehlt oder ist zu lang" % tag
    zeit = rel.get("published_at")
    angebot = {"version": version, "tag": tag, "vorschau": vorab,
               "veroeffentlicht": zeit if isinstance(zeit, str) and _ZEIT.fullmatch(zeit) else None}
    name = ospaket.paket_name(version)
    for teil, datei, grenze in (("paket", name, ospaket.MAX_PAKET), ("signatur", name + ".minisig", MAX_SIGNATUR)):
        treffer = [a for a in assets if isinstance(a, dict) and a.get("name") == datei]
        if len(treffer) != 1:
            return None, "%s: Datei %s fehlt" % (tag, datei)
        a = treffer[0]
        if a.get("state") != "uploaded":
            return None, "%s: %s ist nicht fertig hochgeladen" % (tag, datei)
        groesse = a.get("size")
        if type(groesse) is not int or not 0 < groesse <= grenze:
            return None, "%s: Größe von %s fehlt oder ist zu groß (höchstens %d KB)" % (tag, datei, grenze // 1024)
        try:
            sha = sha256_aus_digest(a.get("digest"))
        except PaketFehler:
            return None, "%s: GitHub nennt für %s keine SHA-256" % (tag, datei)
        angebot[teil] = {"name": datei, "groesse": groesse, "sha256": sha}
    return angebot, None


def waehle(releases, kanal, aktiv, abgelehnt=()):
    """Liste der Releases -> (Angebot oder None, Gründe für übergangene Releases). Reine Funktion.
    Angebot: die höchste geprüfte Version, neuer als aktiv und nicht auf der Liste abgelehnt."""
    if not isinstance(releases, list):
        return None, ["Antwort von GitHub ist keine Liste"]
    beste, gruende = None, []
    for rel in releases[:ANZAHL]:
        a, grund = pruefe_release(rel, kanal)
        if a is None:
            gruende.append(grund)
        elif ospaket.ordnung(a["version"]) <= ospaket.ordnung(aktiv):
            continue
        elif a["version"] in abgelehnt:
            gruende.append("%s wurde schon einmal verlassen und wird nicht wieder installiert" % a["tag"])
        elif beste is None or ospaket.ordnung(a["version"]) > ospaket.ordnung(beste["version"]):
            beste = a
    return beste, gruende


class OsUpdate:
    """update.pruefen im Daemon: Release suchen, laden, dem Einstellungs-Dienst zum Prüfen geben."""

    def __init__(self, github, einstellungen, download=DOWNLOAD, repo=REPO, kanal=None):
        self.gh, self.ein, self.download, self.repo = github, einstellungen, download, repo
        self.kanal = kanal or (lambda: "stabil")       # eingestellter Kanal (Einstellung folgt mit U5b)
        self._lock = threading.Lock()

    def pruefen(self, kanal=None):
        """{"ergebnis": "aktuell"|"wartet", "version", "neu" (gerade geladen), "aktiv", "kanal", "uebergangen",
        bei neu auch "changelog"}. Fehler als ApiError (GitHub: 429 rate_limited, 502 github_*; Dienst: wie
        update.installieren; 422 bad_package bei falscher Prüfsumme)."""
        kanal = kanal or self.kanal()
        if kanal not in KANAELE:
            raise ApiError(400, "bad_params", "kanal: stabil oder vorschau")
        if not self._lock.acquire(blocking=False):
            raise ApiError(409, "busy", "Es läuft schon eine Update-Prüfung – bitte warten")
        try:
            return self._pruefen(kanal)
        finally:
            self._lock.release()

    def _stand(self):
        stand = self.ein.dienst("update.stand")
        if not isinstance(stand, dict) or not ospaket.gueltige_version(stand.get("aktiv")):
            raise ApiError(502, "bad_service_reply", "Einstellungs-Dienst nennt keine aktive Version")
        return stand

    def _pruefen(self, kanal):
        stand = self._stand()
        aktiv = stand["aktiv"]
        wartend = stand.get("wartend") if ospaket.gueltige_version(stand.get("wartend")) else None
        abgelehnt = [v for v in stand.get("abgelehnt") or () if isinstance(v, str)]
        releases = self.gh.releases(self.repo[0], self.repo[1], ANZAHL, frisch=True)
        if releases is None:
            raise ApiError(404, "not_found", "Keine Releases gefunden: Das Repo %s/%s fehlt oder ist nicht "
                                             "öffentlich" % self.repo)
        angebot, gruende = waehle(releases, kanal, aktiv, abgelehnt)
        for g in gruende:
            log.info("OS-Release übergangen: %s", g)
        erg = {"aktiv": aktiv, "kanal": kanal, "uebergangen": gruende[:ANZAHL], "neu": False}
        if wartend and (angebot is None or ospaket.ordnung(angebot["version"]) <= ospaket.ordnung(wartend)):
            return dict(erg, ergebnis="wartet", version=wartend)
        if angebot is None:
            return dict(erg, ergebnis="aktuell", version=aktiv)
        changelog = self._laden_und_installieren(angebot, kanal)
        log.info("OS-Version %s geladen und geprüft, wartet auf den Neustart", angebot["version"])
        return dict(erg, ergebnis="wartet", version=angebot["version"], neu=True, changelog=changelog)

    def _laden_und_installieren(self, a, kanal):
        """Lädt Paket und Signatur, ruft update.installieren; gibt den Changelog zurück (oder None)."""
        self._leeren()
        try:
            self._laden(a["tag"], a["paket"], PAKET_DATEI)
            self._laden(a["tag"], a["signatur"], SIGNATUR_DATEI)
            try:
                erg = self.ein.dienst("update.installieren", {"kanal": kanal}, timeout=ZEIT_DIENST)
            except ApiError:
                if self._wartet(a["version"]):     # Antwort verloren (Zeitlimit) oder wartete schon
                    return None
                raise
            return erg.get("changelog") if isinstance(erg, dict) else None
        finally:
            self._leeren()

    def _wartet(self, version):
        try:
            stand = self.ein.dienst("update.stand")
        except ApiError:
            return False
        return isinstance(stand, dict) and stand.get("wartend") == version

    def _laden(self, tag, datei, name):
        try:
            fd, tmp = tempfile.mkstemp(prefix=".laden-", dir=self.download)
        except OSError as e:
            raise ApiError(500, "write_failed", "Download-Ordner nicht beschreibbar: %s" % (e.strerror or e))
        try:
            with os.fdopen(fd, "wb") as f:
                os.fchmod(f.fileno(), 0o644)
                sha = self.gh.datei_laden(self.repo[0], self.repo[1], tag, datei["name"], f, datei["groesse"])
            if sha != datei["sha256"]:
                raise ApiError(422, "bad_package", "%s: Prüfsumme stimmt nicht mit GitHub überein – unterwegs "
                                                   "verändert oder im Release ausgetauscht" % datei["name"])
            os.replace(tmp, os.path.join(self.download, name))
        except OSError as e:
            raise ApiError(500, "write_failed", "Download nicht gespeichert: %s" % (e.strerror or e))
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def _leeren(self):
        """Paket, Signatur und Reste abgebrochener Downloads aus dem Download-Ordner."""
        try:
            namen = os.listdir(self.download)
        except OSError:
            return
        for n in namen:
            if n in (PAKET_DATEI, SIGNATUR_DATEI) or n.startswith(".laden-"):
                try:
                    os.unlink(os.path.join(self.download, n))
                except OSError as e:
                    log.warning("Download-Ordner: %s nicht gelöscht (%s)", n, e.strerror or e)
