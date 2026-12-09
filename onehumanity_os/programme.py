"""Desktop-Programme (3i, Sandbox-Runner): der Teil im Daemon.

Was root braucht (Pakete, Flathub, globale Sperren), macht der Programm-Dienst (programme_dienst.py, root, Socket nur
für UID one). Nur der Daemon spricht mit ihm; die Einstellungs-Kachel und später der Store sprechen nur mit dem Daemon.

- programme.status / programme.einschalten / programme.ausschalten: die Option in Einstellungen › Desktop-Programme.
  Ein- und Ausschalten laufen im Dienst im Hintergrund (apt); status meldet Vorgang und Schritt.
- programm.installieren / programm.entfernen / programm.oeffnen / programm.rechte / programm.netz_erlauben: Befehle aus
  dem Auftrag. Ist die Option aus, lehnt der Dienst sie ab (409 disabled). Seit S2 echt: Installieren und Entfernen
  laufen im Dienst im Hintergrund (status meldet Vorgang, Schritt und Programm), Rechte und Netz sofort. Öffnen kommt
  mit S4 (bis dahin 409 not_available).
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
import shutil
import threading
import time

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


def _im_hintergrund(fn, name):
    threading.Thread(target=fn, name=name, daemon=True).start()


class Programme:
    def __init__(self, dienst=None, socket_pfad=SOCKET, daten_ordner=None, wayland=None, zustand_datei=ZUSTAND_DATEI,
                 hintergrund=_im_hintergrund, schlafen=time.sleep):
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
        try:
            return self._dienst(befehl, args)
        finally:
            with self._lock:
                self._nr += 1
                self._stand = None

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

    def _noch_nicht(self, kennung, was, schritt):
        self._kennung(kennung)
        if self.status()["zustand"] != "an":
            raise ApiError(409, "disabled", "Desktop-Programme sind ausgeschaltet")
        raise ApiError(409, "not_available", "%s kommt mit %s" % (was, schritt))

    def oeffnen(self, kennung):
        self._noch_nicht(kennung, "Programme öffnen", "S4")

    def rechte(self, kennung):
        self._kennung(kennung)
        return _rechte_pruefen(self._dienst("rechte", {"kennung": kennung}), kennung)

    def netz_erlauben(self, kennung, an):
        self._kennung(kennung)
        r = self._befehl("netz", {"kennung": kennung, "an": bool(an)})
        if not isinstance(r, dict) or r.get("kennung") != kennung or r.get("netz") is not bool(an):
            raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % NAME)
        return {"kennung": kennung, "netz": bool(an)}
