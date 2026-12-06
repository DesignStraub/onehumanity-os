"""OS-Updates im Daemon (Updater U5, PLAN.md 3g). Nur der Daemon spricht mit GitHub; prüfen und entpacken darf nur
der Einstellungs-Dienst (root, update.installieren).

Ablauf von update.pruefen (eine Prüfung zur Zeit, sonst 409 busy):
1. Stand vom Einstellungs-Dienst (update.stand): aktive Version, wartende Version, Liste "abgelehnt".
2. Die letzten ANZAHL Releases von REPO (eine API-Abfrage ohne Anmeldung, nicht aus dem Zwischenspeicher).
3. Jedes Release streng prüfen (pruefe_release, reine Funktion): kein Entwurf; Tag v<Version> (SemVer ohne
   führende Nullen); Vorabversion nur im Kanal vorschau; die Dateien onehumanity-os-<v>.zip und .minisig
   hochgeladen, Größe in den Grenzen, SHA-256 aus GitHubs digest. Daten von GitHub sind nicht vertrauenswürdig;
   Meldungen nennen sie nur als druckbares ASCII, gekürzt.
4. Angebot (waehle, reine Funktion): die höchste geprüfte Version, die neuer ist als die aktive, nicht auf der
   Liste "abgelehnt" steht und die der Dienst nicht schon einmal abgelehnt hat (gleiches Paket mit gleicher
   Signatur; eine neu hochgeladene Signatur zählt neu). Wartet sie (oder eine neuere) schon auf den Neustart,
   lädt der Daemon nichts.
5. Akku: Im Akkubetrieb unter 30 % (apt_bedingung.darf_laden) lädt er nichts, Ergebnis "verschoben".
6. Laden in den Download-Ordner (one, 0755): erst als .laden-<zufall>, Rechte 0644 (der Dienst ist root ohne
   CAP_DAC_OVERRIDE und liest nur, was die Rechte erlauben), SHA-256 vergleichen, dann unter die festen Namen
   umbenennen, die der Dienst erwartet. Zuerst die kleine Signatur: Nennt ihr signierter Kommentar eine andere
   Version als das Release oder im Kanal stabil den Kanal vorschau, lädt der Daemon das Paket gar nicht erst
   (vorpruefung_signatur; nur ein Vorfilter, die Signatur prüft allein der Dienst).
7. update.installieren mit eigener, längerer Wartezeit (ZEIT_DIENST). Ging die Antwort verloren (Zeitlimit) oder
   wartete die Version schon, zählt es als Erfolg, wenn der Dienst die Version danach als wartend nennt. Danach
   kommen die Dateien wieder weg, auch bei einem Fehler.

Zeitplan (waechter_starten): erste Prüfung START_PAUSE nach dem Start, dann alle TAKT; nach einem GitHub-Limit
erst nach dessen Wartezeit; im Akkubetrieb verschoben: wieder nach NACH_VERSCHOBEN. Fehler erzeugen keinen Hinweis, nur einen Eintrag im Verlauf (gleiche Fehler
hintereinander: ein Eintrag mit Zähler). Zustand (Kanal, letzte Prüfung, Verlauf, abgelehnte Pakete) in
os-update.json im Zustandsordner: 0600, atomar, beim Laden geprüft.

App-Updates (U7b) stehen im selben Verlauf (art "app": Kennung, Titel, von, nach, automatisch): Der Store meldet
jedes Update einer installierten App (app_eintragen), aus dem Store, aus der Inbox oder automatisch.
"""
from __future__ import annotations

import json
import logging
import os
import re
import stat
import tempfile
import threading
import time

from . import apppaket, ospaket
from .apppaket import PaketFehler, sha256_aus_digest
from .core import ApiError

log = logging.getLogger(__name__)

REPO = ("DesignStraub", "onehumanity-os")       # PLAN.md 3g, Frage 1 (muss öffentlich sein)
DOWNLOAD = "/var/lib/onehumanity-os/download"   # gehört one (install.sh); der Dienst liest von hier
PAKET_DATEI = "onehumanity-os.zip"              # feste Namen, wie einstellungen_dienst.PAKET_DATEI
SIGNATUR_DATEI = PAKET_DATEI + ".minisig"
MAX_SIGNATUR = 4096                             # wie einstellungen_dienst.MAX_SIGNATUR
SIGNIERT = "trusted comment: "                  # Zeile der .minisig mit dem signierten Kommentar
ANZAHL = 10                                     # Releases je Prüfung (eine Seite, eine API-Abfrage)
MAX_ASSETS = 100
ZEIT_DIENST = 300.0                             # Sekunden für Prüfen und Entpacken im Einstellungs-Dienst
KANAELE = ospaket.KANAELE
START_PAUSE = 300.0                             # erste Prüfung 5 Minuten nach dem Start
TAKT = 6 * 3600.0                               # danach alle 6 Stunden
MIN_WARTEN = 60.0
NACH_VERSCHOBEN = 1800.0                        # wegen des Akkus verschoben: in 30 Minuten wieder schauen
ZUSTAND_DATEI = "os-update.json"
MAX_ZUSTAND = 512 * 1024
MAX_VERLAUF = 50
MAX_VERWORFEN = 10
MAX_MELDUNG = 300
VERLAUF_ARTEN = ("geladen", "abgelehnt", "fehler", "app")
ERGEBNISSE = ("aktuell", "wartet", "verschoben", "fehler")
AKKU_GRUND = "Akkubetrieb unter 30 %: Das Update wird erst ab 30 % oder am Netzteil geladen"
BESCHAEFTIGT = "Es läuft schon eine Update-Prüfung – bitte warten"
_ZEIT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_CODE = re.compile(r"[a-z_]{1,40}")
_KENNUNG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_SHA256 = re.compile(r"[0-9a-f]{64}")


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


def waehle(releases, kanal, aktiv, abgelehnt=(), verworfen=()):
    """Liste der Releases -> (Angebot oder None, Gründe für übergangene Releases). Reine Funktion.
    Angebot: die höchste geprüfte Version, neuer als aktiv, nicht auf der Liste abgelehnt (Versionen, die der
    Starter verlassen hat) und nicht in verworfen: Paare (SHA-256 des Pakets, SHA-256 der Signatur), die der Dienst
    abgelehnt hat. Nur das Paar zählt: Dasselbe Paket mit einer neu hochgeladenen Signatur wird neu versucht."""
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
        elif (a["paket"]["sha256"], a["signatur"]["sha256"]) in verworfen:
            gruende.append("%s: Paket und Signatur wurden schon einmal abgelehnt (gleiche Prüfsummen)" % a["tag"])
        elif beste is None or ospaket.ordnung(a["version"]) > ospaket.ordnung(beste["version"]):
            beste = a
    return beste, gruende


def vorpruefung_signatur(daten, version, kanal):
    """Inhalt der .minisig -> None, wenn ihr signierter Kommentar zum Release und zum Kanal passt, sonst der Grund
    (reine Funktion). Geprüft wird hier keine Signatur, das macht allein der Einstellungs-Dienst. Der Daemon spart
    sich nur das Paket, das der Dienst sicher ablehnen würde: ein altes Paket unter neuem Tag (Downgrade), eine
    Vorschau, die als stabile Version veröffentlicht ist."""
    try:
        text = daten.decode("ascii")
    except (UnicodeDecodeError, AttributeError):
        return "Signatur ist keine Textdatei von minisign"
    kommentare = [z[len(SIGNIERT):] for z in text.splitlines() if z.startswith(SIGNIERT)]
    if len(kommentare) != 1:
        return "Signatur hat nicht genau einen signierten Kommentar"
    try:
        signiert, signiert_kanal = ospaket.lies_kommentar(kommentare[0])
    except PaketFehler as e:
        return str(e)
    if signiert != version:
        return "Die Signatur nennt Version %s, das Release Version %s" % (signiert, version)
    if kanal == "stabil" and signiert_kanal != "stabil":
        return "Version %s ist für den Kanal %s signiert, eingestellt ist stabil" % (version, signiert_kanal)
    return None


def naechste_runde(code, warten=None):
    """Sekunden bis zur nächsten automatischen Prüfung nach einem Fehler (reine Funktion): nach einem GitHub-Limit
    dessen Wartezeit (mindestens MIN_WARTEN, höchstens TAKT), sonst der nächste Takt."""
    if code == "rate_limited" and isinstance(warten, (int, float)) and not isinstance(warten, bool) and warten > 0:
        return max(MIN_WARTEN, min(float(warten), TAKT))
    return TAKT


# --- Zustand (os-update.json) --------------------------------------------------------------------------------------
def leerer_zustand():
    return {"kanal": "stabil", "letzte_pruefung": None, "ergebnis": None, "verlauf": [], "verworfen": []}


def _zeit_ok(z):
    return isinstance(z, str) and _ZEIT.fullmatch(z) is not None


def _meldung_ok(m):
    return isinstance(m, str) and 0 < len(m) <= MAX_MELDUNG and m.isprintable()


def _app_eintrag(e):
    """Eintrag "app" (U7b): alle Felder gültig, sonst None."""
    t = e.get("titel")
    if not (isinstance(e.get("name"), str) and _KENNUNG.fullmatch(e["name"])
            and isinstance(t, str) and 0 < len(t) <= apppaket.MAX_NAME and t == t.strip() and t.isprintable()
            and apppaket.gueltige_version(e.get("von")) and apppaket.gueltige_version(e.get("nach"))
            and isinstance(e.get("automatisch"), bool)):
        return None
    return {"art": "app", "zeit": e["zeit"], "name": e["name"], "titel": t, "von": e["von"], "nach": e["nach"],
            "automatisch": e["automatisch"]}


def pruefe_eintrag(e):
    """Ein Eintrag des Verlaufs -> geprüfte Kopie oder None (reine Funktion). Unbekannte Felder fallen weg."""
    if not isinstance(e, dict) or e.get("art") not in VERLAUF_ARTEN or not _zeit_ok(e.get("zeit")):
        return None
    if e["art"] == "app":
        return _app_eintrag(e)
    aus = {"art": e["art"], "zeit": e["zeit"]}
    if ospaket.gueltige_version(e.get("version")):
        aus["version"] = e["version"]
    if isinstance(e.get("code"), str) and _CODE.fullmatch(e["code"]):
        aus["code"] = e["code"]
    if _meldung_ok(e.get("meldung")):
        aus["meldung"] = e["meldung"]
    if type(e.get("mal")) is int and 1 < e["mal"] <= 10 ** 6:
        aus["mal"] = e["mal"]
    if e.get("changelog") is not None and "version" in aus:
        try:
            aus["changelog"] = ospaket.pruefe_changelog(e["changelog"], aus["version"])
        except PaketFehler:
            pass
    return aus


def pruefe_zustand(obj):
    """Gespeicherter Zustand -> geprüfte Kopie (reine Funktion). Ungültige Teile fallen weg, nie das Ganze."""
    z = leerer_zustand()
    if not isinstance(obj, dict):
        return z
    if obj.get("kanal") in KANAELE:
        z["kanal"] = obj["kanal"]
    if _zeit_ok(obj.get("letzte_pruefung")):
        z["letzte_pruefung"] = obj["letzte_pruefung"]
    erg = obj.get("ergebnis")
    if isinstance(erg, dict) and erg.get("art") in ERGEBNISSE:
        z["ergebnis"] = {"art": erg["art"]}
        if ospaket.gueltige_version(erg.get("version")):
            z["ergebnis"]["version"] = erg["version"]
        if _meldung_ok(erg.get("meldung")):
            z["ergebnis"]["meldung"] = erg["meldung"]
    verlauf = obj.get("verlauf") if isinstance(obj.get("verlauf"), list) else []
    z["verlauf"] = [e for e in (pruefe_eintrag(x) for x in verlauf[-MAX_VERLAUF:]) if e]
    verworfen = obj.get("verworfen") if isinstance(obj.get("verworfen"), list) else []
    z["verworfen"] = [{"version": v["version"], "sha256": v["sha256"], "signatur": v["signatur"]}
                      for v in verworfen[-MAX_VERWORFEN:]
                      if isinstance(v, dict) and ospaket.gueltige_version(v.get("version"))
                      and all(isinstance(v.get(k), str) and _SHA256.fullmatch(v[k]) for k in ("sha256", "signatur"))]
    return z


class OsUpdate:
    """update.pruefen, update.verlauf und update.kanal im Daemon, dazu die Prüfung im Hintergrund."""

    def __init__(self, github, einstellungen, download=DOWNLOAD, repo=REPO, zustand_pfad=None, profil="user",
                 darf_laden=None, uhr=time.time, neustart=None):
        self.gh, self.ein, self.download, self.repo = github, einstellungen, download, repo
        self.neustart = neustart                    # U6a: Neustart nötig oder empfohlen (Debian-Pakete)
        self.zustand_pfad, self.profil, self.uhr = zustand_pfad, profil, uhr
        self.darf_laden = darf_laden or (lambda: True)
        self._lock = threading.Lock()               # eine Prüfung zur Zeit
        self._zlock = threading.Lock()              # Zustand
        self._halt = threading.Event()
        self._z = self._zustand_laden()

    # --- Zustand -------------------------------------------------------------------------------------------------
    def _zustand_laden(self):
        if not self.zustand_pfad:
            return leerer_zustand()
        try:
            fd = os.open(self.zustand_pfad, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return leerer_zustand()
        except OSError as e:
            log.warning("%s nicht lesbar (%s) – beginnt leer", ZUSTAND_DATEI, e.strerror or e)
            return leerer_zustand()
        try:
            normal = stat.S_ISREG(os.fstat(fd).st_mode)
        except OSError:
            normal = False
        if not normal:                                  # Ordner, FIFO, Gerät: nicht lesen, kein Absturz
            os.close(fd)
            log.warning("%s ist keine normale Datei – beginnt leer", ZUSTAND_DATEI)
            return leerer_zustand()
        try:
            with os.fdopen(fd, "rb") as f:
                roh = f.read(MAX_ZUSTAND + 1)
        except OSError as e:
            log.warning("%s nicht lesbar (%s) – beginnt leer", ZUSTAND_DATEI, e.strerror or e)
            return leerer_zustand()
        try:
            if len(roh) > MAX_ZUSTAND:
                raise ValueError("zu groß")
            obj = json.loads(roh.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError) as e:
            log.warning("%s ungültig (%s) – beginnt leer", ZUSTAND_DATEI, e)
            return leerer_zustand()
        return pruefe_zustand(obj)

    def _speichern(self):
        """Zustand atomar schreiben (Aufrufer hält _zlock). Fehler nur ins Log: Prüfen geht trotzdem."""
        if not self.zustand_pfad:
            return
        tmp = self.zustand_pfad + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(json.dumps(self._z, ensure_ascii=False).encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.zustand_pfad)
        except OSError as e:
            log.error("%s nicht gespeichert: %s", ZUSTAND_DATEI, e.strerror or e)

    def _jetzt(self):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.uhr()))

    def app_eintragen(self, name, titel, von, nach, automatisch=False):
        """Ein App-Update steht im Verlauf (Store, U7b). Ungültige Angaben: nur ins Log."""
        e = pruefe_eintrag({"art": "app", "zeit": self._jetzt(), "name": name, "titel": titel, "von": von,
                            "nach": nach, "automatisch": automatisch})
        if e is None:
            log.warning("App-Update %s nicht in den Verlauf: Angaben ungültig", ascii(name))
            return
        with self._zlock:
            self._z["verlauf"].append(e)
            del self._z["verlauf"][:-MAX_VERLAUF]
            self._speichern()

    def _eintragen(self, art, **felder):
        """Eintrag in den Verlauf (Aufrufer hält _zlock). Derselbe Fehler wie zuletzt: nur Zeit und Zähler."""
        e = pruefe_eintrag(dict(felder, art=art, zeit=self._jetzt()))
        v = self._z["verlauf"]
        if (art == "fehler" and v and v[-1]["art"] == "fehler" and v[-1].get("code") == e.get("code")
                and v[-1].get("meldung") == e.get("meldung")):
            e["mal"] = v[-1].get("mal", 1) + 1
            v[-1] = e
        else:
            v.append(e)
        del v[:-MAX_VERLAUF]

    def _ergebnis(self, art, version=None, meldung=None):
        """Letzte Prüfung merken (Aufrufer hält _zlock)."""
        erg = {"art": art}
        if version:
            erg["version"] = version
        if meldung:
            erg["meldung"] = meldung[:MAX_MELDUNG]
        self._z["letzte_pruefung"] = self._jetzt()
        self._z["ergebnis"] = erg

    # --- Kanal ---------------------------------------------------------------------------------------------------
    def kanaele(self):
        return list(KANAELE) if self.profil == "dev" else ["stabil"]

    def kanal(self):
        """Eingestellter Kanal; Vorschau gilt nur im Profil dev (sonst stabil)."""
        with self._zlock:
            k = self._z["kanal"]
        return k if k in self.kanaele() else "stabil"

    def kanal_setzen(self, kanal):
        if kanal not in KANAELE:
            raise ApiError(400, "bad_params", "kanal: stabil oder vorschau")
        if kanal not in self.kanaele():
            raise ApiError(409, "not_possible", "Den Kanal Vorschau gibt es nur im Profil dev")
        with self._zlock:
            if self._z["kanal"] != kanal:
                self._z["verworfen"] = []               # im anderen Kanal zählt jedes Paket neu
            self._z["kanal"] = kanal
            self._speichern()
        log.info("OS-Updates: Kanal %s", kanal)
        return {"kanal": kanal}

    # --- Verlauf -------------------------------------------------------------------------------------------------
    def verlauf(self):
        """update.verlauf: Stand des Einstellungs-Dienstes (Versionen, Wechsel des Starters) und der eigene Verlauf,
        nach Zeit sortiert; dazu Kanal, letzte Prüfung und ihr Ergebnis. Ist der Dienst nicht erreichbar, fehlt
        sein Teil und dienst_fehler nennt den Grund."""
        try:
            stand, fehler = self.ein.dienst("update.stand"), None
            if not isinstance(stand, dict):
                stand, fehler = {}, "ungültige Antwort des Einstellungs-Dienstes"
        except ApiError as e:
            stand, fehler = {}, e.message
        with self._zlock:
            eigen = [dict(e) for e in self._z["verlauf"]]
            letzte, erg = self._z["letzte_pruefung"], (dict(self._z["ergebnis"]) if self._z["ergebnis"] else None)
        try:
            neustart = self.neustart.stand() if self.neustart is not None else None
        except Exception as e:  # noqa: BLE001 – der Verlauf kommt trotzdem
            log.warning("Neustart-Stand nicht lesbar: %s", e)
            neustart = None
        dienst = [e for e in stand.get("verlauf") or () if isinstance(e, dict)]
        alle = sorted(dienst + eigen, key=lambda e: e.get("zeit") or "")[-MAX_VERLAUF:]
        return dict(stand, verlauf=alle, kanal=self.kanal(), kanaele=self.kanaele(), letzte_pruefung=letzte,
                    ergebnis=erg, dienst_fehler=fehler, prueft=self._lock.locked(), neustart=neustart)

    # --- Prüfen --------------------------------------------------------------------------------------------------
    def pruefen(self, kanal=None):
        """{"ergebnis": "aktuell"|"wartet"|"verschoben", "version", "neu" (gerade geladen), "aktiv", "kanal",
        "uebergangen", bei neu auch "changelog", bei verschoben "grund"}. Fehler als ApiError (GitHub: 429
        rate_limited, 502 github_*; Dienst: wie update.installieren; 422 bad_package bei falscher Prüfsumme); jeder
        Fehler steht auch im Verlauf."""
        if kanal is not None and kanal not in KANAELE:
            raise ApiError(400, "bad_params", "kanal: stabil oder vorschau")
        kanal = kanal or self.kanal()
        if not self._lock.acquire(blocking=False):
            raise ApiError(409, "busy", BESCHAEFTIGT)
        try:
            return self._pruefen_gesperrt(kanal)
        finally:
            self._lock.release()

    def pruefen_starten(self):
        """update.pruefen hintergrund=ja (Einstellungs-Kachel): startet die Prüfung und kehrt sofort zurück; den
        Stand zeigt update.verlauf (prueft, letzte_pruefung, ergebnis). Laden und Prüfen können Minuten dauern."""
        kanal = self.kanal()
        if not self._lock.acquire(blocking=False):
            raise ApiError(409, "busy", BESCHAEFTIGT)

        def lauf():
            try:
                erg = self._pruefen_gesperrt(kanal)
                log.info("OS-Update-Prüfung: %s (%s)", erg["ergebnis"], erg["version"])
            except ApiError as e:
                log.warning("OS-Update-Prüfung: %s (%s)", e.message, e.code)
            except Exception:                           # steht schon im Verlauf; der Thread wirft nichts weiter
                log.exception("OS-Update-Prüfung")
            finally:
                self._lock.release()
        try:
            threading.Thread(target=lauf, name="os-update-pruefen", daemon=True).start()
        except BaseException:
            self._lock.release()
            raise
        return {"gestartet": True, "kanal": kanal}

    def _pruefen_gesperrt(self, kanal):
        """Eine Prüfung (Aufrufer hält _lock); Ergebnis und Fehler kommen in den Zustand."""
        try:
            erg = self._pruefen(kanal)
        except ApiError as e:
            with self._zlock:
                if not getattr(e, "eingetragen", False):
                    self._eintragen("fehler", code=e.code, meldung=e.message[:MAX_MELDUNG])
                self._ergebnis("fehler", meldung=e.message)
                self._speichern()
            raise
        except Exception as e:                          # unerwartet: trotzdem im Verlauf, dann weiter nach oben
            meldung = "Interner Fehler (%s)" % e.__class__.__name__
            with self._zlock:
                self._eintragen("fehler", code="failed", meldung=meldung)
                self._ergebnis("fehler", meldung=meldung)
                self._speichern()
            raise
        with self._zlock:
            if erg["neu"]:
                self._eintragen("geladen", version=erg["version"], changelog=erg.get("changelog"))
            self._ergebnis(erg["ergebnis"], erg["version"], erg.get("grund"))
            self._speichern()
        return erg

    def _stand(self):
        stand = self.ein.dienst("update.stand")
        if not isinstance(stand, dict) or not ospaket.gueltige_version(stand.get("aktiv")):
            raise ApiError(502, "bad_service_reply", "Einstellungs-Dienst nennt keine aktive Version")
        return stand

    def _darf_laden(self):
        try:
            return bool(self.darf_laden())
        except Exception as e:  # noqa: BLE001 – im Zweifel laden, wie apt (apt_bedingung)
            log.warning("Akku nicht lesbar (%s): OS-Update wird trotzdem geladen", e.__class__.__name__)
            return True

    def _pruefen(self, kanal):
        stand = self._stand()
        aktiv = stand["aktiv"]
        wartend = stand.get("wartend") if ospaket.gueltige_version(stand.get("wartend")) else None
        abgelehnt = [v for v in stand.get("abgelehnt") or () if isinstance(v, str)]
        releases = self.gh.releases(self.repo[0], self.repo[1], ANZAHL, frisch=True)
        if releases is None:
            raise ApiError(404, "not_found", "Keine Releases gefunden: Das Repo %s/%s fehlt oder ist nicht "
                                             "öffentlich" % self.repo)
        with self._zlock:
            verworfen = {(v["sha256"], v["signatur"]) for v in self._z["verworfen"]}
        angebot, gruende = waehle(releases, kanal, aktiv, abgelehnt, verworfen)
        for g in gruende:
            log.info("OS-Release übergangen: %s", g)
        erg = {"aktiv": aktiv, "kanal": kanal, "uebergangen": gruende[:ANZAHL], "neu": False}
        if wartend and (angebot is None or ospaket.ordnung(angebot["version"]) <= ospaket.ordnung(wartend)):
            return dict(erg, ergebnis="wartet", version=wartend)
        if angebot is None:
            return dict(erg, ergebnis="aktuell", version=aktiv)
        if not self._darf_laden():
            log.info("OS-Version %s gefunden, %s", angebot["version"], AKKU_GRUND)
            return dict(erg, ergebnis="verschoben", version=angebot["version"], grund=AKKU_GRUND)
        changelog = self._laden_und_installieren(angebot, kanal)
        log.info("OS-Version %s geladen und geprüft, wartet auf den Neustart", angebot["version"])
        return dict(erg, ergebnis="wartet", version=angebot["version"], neu=True, changelog=changelog)

    def _laden_und_installieren(self, a, kanal):
        """Lädt Paket und Signatur, ruft update.installieren; gibt den Changelog zurück (oder None)."""
        self._leeren()
        try:
            self._laden(a["tag"], a["signatur"], SIGNATUR_DATEI)          # zuerst die kleine Signatur
            grund = vorpruefung_signatur(self._signatur_lesen(), a["version"], kanal)
            if grund:
                e = ApiError(422, "bad_package", grund)
                self._abgelehnt(a, e)
                raise e
            self._laden(a["tag"], a["paket"], PAKET_DATEI)
            try:
                erg = self.ein.dienst("update.installieren", {"kanal": kanal}, timeout=ZEIT_DIENST)
            except ApiError as e:
                if self._wartet(a["version"]):     # Antwort verloren (Zeitlimit) oder wartete schon
                    return None
                if e.code in ("bad_package", "not_possible"):
                    self._abgelehnt(a, e)
                raise
            return erg.get("changelog") if isinstance(erg, dict) else None
        finally:
            self._leeren()

    def _abgelehnt(self, a, e):
        """Der Dienst (oder die Vorprüfung der Signatur) hat das Paket abgelehnt: in den Verlauf; bei bad_package
        (Signatur, Inhalt, Version oder Kanal im Kommentar) Paket und Signatur merken, damit sie nicht bei jeder
        Prüfung neu geladen werden. Ein neu hochgeladenes Paket oder eine neue Signatur (andere SHA-256) zählt neu,
        ebenso alles nach einem Wechsel des Kanals."""
        with self._zlock:
            self._eintragen("abgelehnt", version=a["version"], code=e.code, meldung=e.message[:MAX_MELDUNG])
            if e.code == "bad_package":
                self._z["verworfen"].append({"version": a["version"], "sha256": a["paket"]["sha256"],
                                             "signatur": a["signatur"]["sha256"]})
                del self._z["verworfen"][:-MAX_VERWORFEN]
        e.eingetragen = True

    def _signatur_lesen(self):
        try:
            fd = os.open(os.path.join(self.download, SIGNATUR_DATEI), os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as f:
                return f.read(MAX_SIGNATUR + 1)
        except OSError as e:
            raise ApiError(500, "failed", "Signatur nicht lesbar: %s" % (e.strerror or e))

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

    # --- Zeitplan ------------------------------------------------------------------------------------------------
    def runde(self):
        """Eine automatische Prüfung; gibt die Sekunden bis zur nächsten zurück. Wirft nie."""
        try:
            erg = self.pruefen()
            log.info("OS-Update-Prüfung: %s (%s)", erg["ergebnis"], erg["version"])
            return NACH_VERSCHOBEN if erg["ergebnis"] == "verschoben" else TAKT
        except ApiError as e:
            log.warning("OS-Update-Prüfung: %s (%s)", e.message, e.code)
            return naechste_runde(e.code, e.extra.get("warten"))
        except Exception:                               # der Zeitplan darf nicht stehen bleiben
            log.exception("OS-Update-Prüfung")
            return TAKT

    def waechter_starten(self, start_pause=START_PAUSE):
        def lauf():
            warten = start_pause
            while not self._halt.wait(warten):
                warten = self.runde()
        log.info("OS-Updates: erste Prüfung in %d s, danach alle %d h", start_pause, TAKT // 3600)
        threading.Thread(target=lauf, name="os-updates", daemon=True).start()

    def anhalten(self):
        self._halt.set()
