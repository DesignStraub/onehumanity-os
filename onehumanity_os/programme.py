"""Desktop-Programme (3i, Sandbox-Runner): der Teil im Daemon.

Was root braucht (Pakete, Flathub, globale Sperren), macht der Programm-Dienst (programme_dienst.py, root, Socket nur
für UID one). Nur der Daemon spricht mit ihm; die Einstellungs-Kachel und später der Store sprechen nur mit dem Daemon.

- programme.status / programme.einschalten / programme.ausschalten: die Option in Einstellungen › Desktop-Programme.
  Ein- und Ausschalten laufen im Dienst im Hintergrund (apt); status meldet Vorgang und Schritt.
- programm.installieren / programm.entfernen / programm.oeffnen / programm.rechte / programm.netz_erlauben: Befehle aus
  dem Auftrag. Ist die Option aus, lehnt der Dienst sie ab (409 disabled). Seit S2 echt: Installieren und Entfernen
  laufen im Dienst im Hintergrund (status meldet Vorgang, Schritt und Programm), Rechte und Netz sofort. Öffnen (S4):
  start prüft Option, Installation und die wirksamen Sperren (sperren_verletzt) und liest aus der Desktop-Datei, wie das
  Programm „wie aus dem Menü“ startet (desktop_start); die Kachel startet der Kern (programmkachel.py).
- Daten der Programme (~/.var/app/<kennung>, flatpak legt sie beim ersten Start an) gehören one; der Dienst sieht sie
  nicht (ProtectHome). Entfernen löscht sie hier, sobald der Dienst den Vorgang angenommen hat; scheitert das
  Deinstallieren danach, bleibt das Programm ohne seine Daten (wie zurückgesetzt). Ebenso Ausschalten mit
  auch_programme: alle Ordner dort, die wie eine Kennung heißen.

Portale (S3, portale.py): Ist die Option an, startet der Dienst für diese Sitzung einen eigenen Session-Bus mit
Dateidialog und das Dokument-Portal (Befehl portale). Der Daemon bittet ihn darum beim Start der Sitzung (nach der
ersten Anfrage der Leiste; ob die Option an ist, liest er aus der Zustands-Datei des Dienstes, ohne ihn zu wecken) und
nach dem Einschalten. Ausschalten stoppt sie im Dienst; sonst enden sie mit der Sitzung.

Der Dienst startet bei Bedarf (Socket-Aktivierung) und endet 5 min nach der letzten Anfrage. Damit die Einstellungs-
Seite ihn nicht alle 10 s weckt, merkt sich der Daemon den letzten Stand, solange kein Vorgang läuft. Ändern kann ihn
dann nur ein Befehl, und jeder Befehl geht über den Daemon (der Socket gehört root:one); jeder Befehl vergisst den Stand.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import threading
import time
import unicodedata

from . import flathub
from .core import ApiError
from .einstellungen import dienst_befehl

SOCKET = "/run/onehumanity-os-programme/dienst.sock"
TIMEOUT_PORTALE_S = 60.0     # portale: Konfiguration, beim ersten Mal die Locale, Bus, Mount (in der VM unter 1 s)
ZUSTAND_DATEI = "/var/lib/onehumanity-os/programme/zustand.json"   # des Dienstes, root 0644: lesen weckt ihn nicht
WARTEN_EINSCHALTEN_S = 3600   # so lange wartet der Daemon nach dem Einschalten auf dessen Ende, dann die Portale
TAKT_EINSCHALTEN_S = 3.0
TIMEOUT_S = 10.0              # der Dienst antwortet sofort (Vorgänge laufen im Hintergrund); Start über systemd ~1 s
NAME = "Programm-Dienst"
ZUSTAENDE = ("aus", "an", "halb")
VORGAENGE = (None, "einschalten", "ausschalten", "installieren", "entfernen")
MAX_TEXT = 300
MAX_PROGRAMME = 1000
MAX_RECHTE = 200             # Einträge je Liste in programm.rechte
DATEN = os.path.join("~", ".var", "app")      # Daten der Programme (flatpak), je Programm ein Ordner
RECHTE_FELDER = ("netz", "geteilt", "sockets", "geraete", "features", "dateien", "session_bus", "system_bus")
# Name eines Programms (S4): aus seiner Desktop-Datei in der systemweiten Installation (root 0755, für one lesbar).
# Sie kommt von Flathub, ist also nicht vertrauenswürdig: nur der Name, nur als Text, gekürzt (desktop_name).
FLATPAK_APPS = "/var/lib/flatpak/app"
DESKTOP_DATEI = os.path.join("{kennung}", "current", "active", "export", "share", "applications", "{kennung}.desktop")
MAX_DESKTOP = 64 * 1024
MAX_NAME = 60
# Start „wie aus dem Menü“ (S4): flatpak schreibt beim Installieren die Exec-Zeile der exportierten Desktop-Datei um
# (/usr/bin/flatpak run --branch=… --arch=… --command=<befehl> --file-forwarding <kennung> <argumente> @@u %U @@).
# Übernommen werden nur der Befehl (streng geprüft) und die Argumente nach der Kennung, die das Programm selbst bekommt;
# jede andere Option für flatpak verwirft die ganze Zeile (dann: flatpak run <kennung>).
MAX_ARGUMENTE = 16
MAX_ARGUMENT = 256
_EXEC_OPTIONEN = ("--branch=", "--arch=")
_KOMMANDO = re.compile(r"(?:/[A-Za-z0-9_+-][A-Za-z0-9._+-]*)*/?[A-Za-z0-9_+-][A-Za-z0-9._+-]*\Z")
_FELDCODES = re.compile(r"%[fFuUdDnNickvm]")
_WEITERLEITUNG = ("@@", "@@u", "@@f")       # flatpak --file-forwarding: umschließt die Feldcodes für Dateien
# Sperren, die für jedes Programm gelten müssen, bevor es startet (S4; gesetzt vom Dienst, GLOBAL und je Programm).
ERLAUBT_SOCKETS = frozenset(("wayland",))
ERLAUBT_GERAETE = frozenset(("dri",))
ERLAUBT_GETEILT = frozenset(("network",))   # nur mit programm.netz_erlauben; ipc nie
VERBOTEN_FEATURES = frozenset(("devel", "multiarch", "bluetooth", "canbus"))
PORTALE = "org.freedesktop.portal."
NAME_SCHLUESSEL = ("Name[de_DE]", "Name[de]", "Name")
_STEUER = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))

log = logging.getLogger("onehumanity_os.programme")


def _gueltige_liste(liste):
    return (isinstance(liste, list) and len(liste) <= MAX_PROGRAMME
            and all(flathub.gueltige_kennung(k) for k in liste))


def _stand_pruefen(st):
    """Antwort von status nur mit bekannten Feldern und Werten weitergeben (Anzeige nur als Text)."""
    if not isinstance(st, dict):
        raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % NAME)
    zustand, vorgang, schritt = st.get("zustand"), st.get("vorgang"), st.get("schritt")
    fehler, programme, liste, kennung = st.get("fehler"), st.get("programme"), st.get("liste"), st.get("kennung")
    if (zustand not in ZUSTAENDE or vorgang not in VORGAENGE
            or not (liste is None or _gueltige_liste(liste))
            or not (kennung is None or flathub.gueltige_kennung(kennung))
            or not (schritt is None or (isinstance(schritt, str) and schritt.isascii() and len(schritt) <= 40))
            or not (fehler is None or isinstance(fehler, str))
            or not (programme is None or (isinstance(programme, int) and not isinstance(programme, bool)
                                          and programme >= 0))):
        raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % NAME)
    return {"zustand": zustand, "vorgang": vorgang, "schritt": schritt,
            "fehler": None if fehler is None else fehler[:MAX_TEXT], "programme": programme,
            "liste": None if liste is None else list(liste), "kennung": kennung}


def _rechte_liste(werte):
    return (isinstance(werte, list) and len(werte) <= MAX_RECHTE
            and all(isinstance(w, str) and w.isprintable() and 0 < len(w) <= MAX_TEXT for w in werte))   # auch Umlaute (Ordner); keine Steuer- und Richtungszeichen


def _rechte_pruefen(r, kennung):
    """Antwort von rechte nur mit bekannten Feldern weitergeben (Anzeige nur als Text)."""
    def teil(t):
        if (not isinstance(t, dict) or set(t) != set(RECHTE_FELDER) or not isinstance(t["netz"], bool)
                or not all(_rechte_liste(t[f]) for f in RECHTE_FELDER if f != "netz")):
            raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % NAME)
        return {f: t[f] if f == "netz" else list(t[f]) for f in RECHTE_FELDER}
    if not isinstance(r, dict) or r.get("kennung") != kennung:
        raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % NAME)
    return {"kennung": kennung, "angefordert": teil(r.get("angefordert")), "wirksam": teil(r.get("wirksam"))}


_ESCAPES = {"s": " ", "n": " ", "t": " ", "r": " ", "\\": "\\"}


def _ohne_escapes(wert):
    """Escapes der Desktop-Datei von links nach rechts (\\s, \\n, \\t, \\r als Leerzeichen, \\\\ als \\)."""
    aus, i = [], 0
    while i < len(wert):
        if wert[i] == "\\" and i + 1 < len(wert):
            aus.append(_ESCAPES.get(wert[i + 1], wert[i:i + 2]))
            i += 2
        else:
            aus.append(wert[i])
            i += 1
    return "".join(aus)


def _desktop_werte(text):
    """Schlüssel der Gruppe [Desktop Entry] -> Wert (roh; je Schlüssel gilt der erste). Reine Funktion."""
    werte = {}
    gruppe = None
    for zeile in text.split("\n"):        # nur \n trennt Zeilen (splitlines trennte auch an U+2028 u. a.)
        z = zeile.strip()
        if not z or z.startswith("#"):
            continue
        if z.startswith("[") and z.endswith("]"):
            gruppe = z[1:-1]
            continue
        if gruppe != "Desktop Entry" or "=" not in z:
            continue
        schluessel, wert = z.split("=", 1)
        werte.setdefault(schluessel.strip(), wert.strip())
    return werte


def desktop_name(text):
    """Name eines Programms aus dem Text seiner Desktop-Datei: Name[de_DE], Name[de], sonst Name, nur aus der Gruppe
    [Desktop Entry] (je Schlüssel gilt der erste). Ohne Steuer- und Richtungszeichen, Leerraum zusammengefasst,
    höchstens MAX_NAME Zeichen; None, wenn keiner da ist. Reine Funktion (der Text ist nicht vertrauenswürdig)."""
    if not isinstance(text, str):
        return None
    werte = _desktop_werte(text)
    for schluessel in NAME_SCHLUESSEL:
        wert = werte.get(schluessel)
        if wert is None:
            continue
        wert = "".join(" " if unicodedata.category(c) in _STEUER else c for c in _ohne_escapes(wert))
        wert = " ".join(wert.split())[:MAX_NAME].strip()
        if wert:
            return wert
    return None


_EXEC_ESCAPES = {"s": " ", "n": "\n", "t": "\t", "r": "\r", "\\": "\\"}


def _exec_teilen(wert):
    """Exec-Wert -> Argumente nach der Desktop-Entry-Spezifikation: erst die Escapes eines Textwerts, dann Argumente
    an Leerzeichen getrennt, in "…" mit \\", \\`, \\$, \\\\. None bei offenen Anführungszeichen. Reine Funktion."""
    roh, i = [], 0
    while i < len(wert):
        if wert[i] == "\\" and i + 1 < len(wert) and wert[i + 1] in _EXEC_ESCAPES:
            roh.append(_EXEC_ESCAPES[wert[i + 1]])
            i += 2
        else:
            roh.append(wert[i])
            i += 1
    roh = "".join(roh)
    args, akt, zitat, da, i = [], [], False, False, 0
    while i < len(roh):
        c = roh[i]
        if zitat:
            if c == "\\" and i + 1 < len(roh) and roh[i + 1] in '"`$\\':
                akt.append(roh[i + 1])
                i += 2
                continue
            if c == '"':
                zitat = False
            else:
                akt.append(c)
        elif c == '"':
            zitat = da = True
        elif c == " ":
            if akt or da:
                args.append("".join(akt))
            akt, da = [], False
        else:
            akt.append(c)
        i += 1
    if zitat:
        return None
    if akt or da:
        args.append("".join(akt))
    return args


def _argument_ok(a):
    return (0 < len(a) <= MAX_ARGUMENT and "%" not in a.replace("%%", "")
            and not any(unicodedata.category(c) in _STEUER for c in a))


def desktop_start(text, kennung):
    """Wie startet das Programm „wie aus dem Menü“? -> {"kommando": Befehl in der Sandbox oder None (Standard),
    "args": [Argumente für das Programm]}. Aus der von flatpak umgeschriebenen Exec-Zeile nur --command und die
    Argumente nach der Kennung, ohne Feldcodes und Weiterleitung (Dateien kommen über den Dateidialog). Passt etwas
    nicht (fremde Option, andere Kennung, Steuerzeichen, zu lang): Standard ohne Argumente. Reine Funktion."""
    standard = {"kommando": None, "args": []}
    if not isinstance(text, str):
        return standard
    teile = _exec_teilen(_desktop_werte(text).get("Exec", ""))
    if not teile or len(teile) < 3 or not (teile[0] == "flatpak" or teile[0].endswith("/flatpak")) \
            or teile[1] != "run":
        return standard
    kommando, i = None, 2
    while i < len(teile) and teile[i].startswith("-"):
        t = teile[i]
        if t.startswith("--command="):
            kommando = t[len("--command="):]
            if len(kommando) > 128 or not _KOMMANDO.match(kommando):
                return standard
        elif t != "--file-forwarding" and not t.startswith(_EXEC_OPTIONEN):
            return standard
        i += 1
    if i >= len(teile) or teile[i] != kennung:
        return standard
    args, weiter = [], False
    for a in teile[i + 1:]:
        if a in _WEITERLEITUNG:
            weiter = a != "@@"            # @@u / @@f öffnen den Abschnitt, @@ schließt ihn
            continue
        if weiter or _FELDCODES.fullmatch(a):
            continue
        if not _argument_ok(a):
            return standard
        args.append(a.replace("%%", "%"))
    if len(args) > MAX_ARGUMENTE:
        return standard
    return {"kommando": kommando, "args": args}


def sperren_verletzt(wirksam):
    """Wirksame Rechte eines Programms (programm.rechte, "wirksam") gegen die Sperren, die für jedes gelten müssen
    (Dienst: GLOBAL und je Programm). -> Liste der Verstöße (leer: darf starten). Reine Funktion."""
    v = []
    if wirksam["dateien"]:
        v.append("dateien")
    if not set(wirksam["sockets"]) <= ERLAUBT_SOCKETS:
        v.append("sockets")
    if not set(wirksam["geraete"]) <= ERLAUBT_GERAETE:
        v.append("geraete")
    if not set(wirksam["geteilt"]) <= ERLAUBT_GETEILT:
        v.append("geteilt")
    if set(wirksam["features"]) & VERBOTEN_FEATURES:
        v.append("features")
    if any(not n.startswith(PORTALE) for n in wirksam["session_bus"]):
        v.append("session_bus")
    if wirksam["system_bus"]:
        v.append("system_bus")
    return v


def desktop_lesen(pfad):
    """Text einer Desktop-Datei: nur eine reguläre Datei, höchstens MAX_DESKTOP Bytes; sonst None. Öffnet nicht
    blockierend (ein Link auf eine Pipe hielte den Daemon sonst fest)."""
    try:
        fd = os.open(pfad, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0))
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        daten = b""
        while len(daten) <= MAX_DESKTOP:
            stueck = os.read(fd, MAX_DESKTOP + 1 - len(daten))
            if not stueck:
                break
            daten += stueck
    except OSError:
        return None
    finally:
        os.close(fd)
    if len(daten) > MAX_DESKTOP:
        return None
    return daten.decode("utf-8", errors="replace")


def _im_hintergrund(fn, name):
    threading.Thread(target=fn, name=name, daemon=True).start()


class Programme:
    def __init__(self, dienst=None, socket_pfad=SOCKET, daten_ordner=None, wayland=None, zustand_datei=ZUSTAND_DATEI,
                 hintergrund=_im_hintergrund, schlafen=time.sleep, apps_ordner=FLATPAK_APPS):
        """dienst(befehl, args) -> ergebnis; ohne Angabe der Programm-Dienst am Socket. daten_ordner: ~/.var/app.
        wayland: Funktion -> Name des Wayland-Sockets der Sitzung (setzt __main__); ohne: keine Portale (S3).
        hintergrund(fn, name): startet fn nebenher (Tests: sofort)."""
        self._daten = daten_ordner or os.path.expanduser(DATEN)
        self._dienst = dienst if dienst is not None else (
            lambda befehl, args=None: dienst_befehl(socket_pfad, befehl, args,
                                                    TIMEOUT_PORTALE_S if befehl == "portale" else TIMEOUT_S,
                                                    name=NAME))
        self.wayland = wayland
        self._zustand_datei = zustand_datei
        self._hintergrund = hintergrund
        self._schlafen = schlafen
        self._lock = threading.Lock()
        self._stand = None        # letzter Stand ohne laufenden Vorgang
        self._nr = 0              # zählt Befehle: Ein Stand von vor einem Befehl wird nicht gemerkt
        self._apps_ordner = apps_ordner
        self._namen = {}          # Kennung -> Name aus der Desktop-Datei (oder None); jeder Befehl vergisst sie

    # Option (Rolle einstellungen)
    def status(self):
        with self._lock:
            if self._stand is not None:
                return dict(self._stand)
            nr = self._nr
        st = _stand_pruefen(self._dienst("status"))
        with self._lock:
            if st["vorgang"] is None and nr == self._nr:
                self._stand = dict(st)
        return st

    def _befehl(self, befehl, args=None):
        with self._lock:
            self._nr += 1
            self._stand = None
            self._namen = {}
        try:
            return self._dienst(befehl, args)
        finally:
            with self._lock:
                self._nr += 1
                self._stand = None
                self._namen = {}

    def einschalten(self):
        r = self._befehl("einschalten")
        if self.wayland is not None:
            if (r or {}).get("gestartet"):
                self._hintergrund(self._nach_einschalten, "portale-nach-einschalten")
            else:
                self._hintergrund(self.portale_starten, "portale")       # war schon an
        return r

    # Portale (S3)
    def option_an(self):
        """Steht die Option an? Liest nur die Zustands-Datei des Dienstes, weckt ihn also nicht."""
        try:
            with open(self._zustand_datei, encoding="utf-8") as f:
                z = json.load(f)
        except (OSError, ValueError):
            return False
        return isinstance(z, dict) and z.get("an") is True

    def portale_starten(self):
        """Portale für diese Sitzung im Dienst starten (laufen sie schon: nichts). -> laufen sie?"""
        name = self.wayland() if self.wayland is not None else None
        if not name:
            return False
        try:
            r = self._dienst("portale", {"an": True, "wayland": name})
        except ApiError as e:
            log.warning("Portale nicht gestartet: %s", e.message)
            return False
        if not isinstance(r, dict) or r.get("laeuft") is not True:
            log.warning("Portale: ungültige Antwort des %ses", NAME)
            return False
        if r.get("gestartet"):
            log.info("Portale gestartet (Dateidialog für Desktop-Programme)")
        return True

    def beim_start(self):
        """Start der Sitzung: Ist die Option an, die Portale starten (nebenher)."""
        if self.wayland is not None and self.option_an():
            self._hintergrund(self.portale_starten, "portale")

    def _nach_einschalten(self):
        """Wartet, bis das Einschalten im Dienst fertig ist; ist die Option dann an, die Portale starten."""
        bis = time.monotonic() + WARTEN_EINSCHALTEN_S
        while time.monotonic() < bis:
            self._schlafen(TAKT_EINSCHALTEN_S)
            try:
                st = _stand_pruefen(self._dienst("status"))
            except ApiError:
                continue
            if st["vorgang"] is None:
                if st["zustand"] == "an":
                    self.portale_starten()
                return

    def ausschalten(self, auch_programme):
        r = self._befehl("ausschalten", {"auch_programme": bool(auch_programme)})
        if auch_programme and (r or {}).get("gestartet"):
            try:
                namen = os.listdir(self._daten)
            except OSError:
                namen = []
            for k in namen:
                if flathub.gueltige_kennung(k):
                    self._daten_loeschen(k)
        return r

    def _daten_loeschen(self, kennung):
        """~/.var/app/<kennung> weg (kennung ist geprüft); folgt keinem Link."""
        pfad = os.path.join(self._daten, kennung)
        try:
            if os.path.islink(pfad):
                os.unlink(pfad)
            elif os.path.isdir(pfad):
                shutil.rmtree(pfad)
            else:
                return
            log.info("Daten von %s gelöscht", kennung)
        except OSError as e:
            log.warning("Daten von %s nicht gelöscht: %s", kennung, type(e).__name__)

    # Programme (S2, S4)
    @staticmethod
    def _kennung(kennung):
        if not flathub.gueltige_kennung(kennung):
            raise ApiError(400, "bad_params", "Keine gültige Kennung eines Programms (z. B. org.gnome.Calculator)")

    def installieren(self, kennung):
        self._kennung(kennung)
        return self._befehl("installieren", {"kennung": kennung})

    def entfernen(self, kennung):
        self._kennung(kennung)
        r = self._befehl("entfernen", {"kennung": kennung})
        self._daten_loeschen(kennung)          # der Dienst hat angenommen: Das Programm war installiert
        return r

    # Programme als Kachel (S4): Name, Liste für die Suche, Prüfung vor dem Öffnen
    def titel(self, kennung):
        """Name des Programms aus seiner Desktop-Datei (gemerkt bis zum nächsten Befehl); None, wenn keiner da ist."""
        if not flathub.gueltige_kennung(kennung):
            return None
        with self._lock:
            if kennung in self._namen:
                return self._namen[kennung]
        name = desktop_name(desktop_lesen(self._desktop_pfad(kennung)))
        with self._lock:
            self._namen[kennung] = name
        return name

    def _desktop_pfad(self, kennung):
        return os.path.join(self._apps_ordner, DESKTOP_DATEI.format(kennung=kennung))

    def liste(self):
        """Installierte Programme [{"kennung", "titel"}] für Suche und Leiste; leer, wenn die Option aus ist (dann
        fragt er den Dienst nicht, weckt ihn also nicht) oder der Dienst nicht antwortet."""
        if not self.option_an():
            return []
        try:
            st = self.status()
        except ApiError as e:
            log.warning("Programme für die Suche nicht gelesen: %s", e.message)
            return []
        if st["zustand"] != "an":
            return []
        return [{"kennung": k, "titel": self.titel(k) or k} for k in st["liste"] or []]

    def start(self, kennung):
        """Vor jedem Öffnen (core.open_programm): Option an, installiert und die Sperren wirksam (fragt den Dienst)?
        -> {"kennung", "titel", "kommando", "args"} (desktop_start)."""
        self._kennung(kennung)
        st = self.status()
        if st["zustand"] != "an":
            raise ApiError(409, "disabled", "Desktop-Programme sind ausgeschaltet")
        if kennung not in (st["liste"] or []):
            raise ApiError(404, "not_found", "Programm nicht installiert")
        verletzt = sperren_verletzt(self.rechte(kennung)["wirksam"])
        if verletzt:
            log.error("%s startet nicht: Sperren nicht wirksam (%s)", kennung, ", ".join(verletzt))
            raise ApiError(409, "not_sandboxed", "Die Sperren für dieses Programm sind nicht wirksam (%s)"
                           % ", ".join(verletzt))
        # Ohne Portale fehlen dem Programm Session-Bus und Laufzeit-Ordner (/run/user/<uid>): flatpak run scheiterte
        if not self.portale_starten():
            raise ApiError(503, "service_unavailable", "Die Portale für Desktop-Programme laufen nicht")
        info = desktop_start(desktop_lesen(self._desktop_pfad(kennung)), kennung)
        return dict(info, kennung=kennung, titel=self.titel(kennung) or kennung)

    def rechte(self, kennung):
        self._kennung(kennung)
        return _rechte_pruefen(self._dienst("rechte", {"kennung": kennung}), kennung)

    def netz_erlauben(self, kennung, an):
        self._kennung(kennung)
        r = self._befehl("netz", {"kennung": kennung, "an": bool(an)})
        if not isinstance(r, dict) or r.get("kennung") != kennung or r.get("netz") is not bool(an):
            raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % NAME)
        return {"kennung": kennung, "netz": bool(an)}
