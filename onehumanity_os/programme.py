"""Desktop-Programme (3i, Sandbox-Runner): der Teil im Daemon.

Was root braucht (Pakete, Flathub, globale Sperren), macht der Programm-Dienst (programme_dienst.py, root, Socket nur
für UID one). Nur der Daemon spricht mit ihm; die Einstellungs-Kachel und später der Store sprechen nur mit dem Daemon.

- programme.status / programme.einschalten / programme.ausschalten: die Option in Einstellungen › Desktop-Programme.
  Ein- und Ausschalten laufen im Dienst im Hintergrund (apt); status meldet Vorgang und Schritt.
- programm.installieren / programm.entfernen / programm.oeffnen / programm.rechte / programm.netz_erlauben: Befehle aus
  dem Auftrag. Ist die Option aus, lehnen Daemon und Dienst sie ab (409 disabled). Gebaut werden sie in S2 (Installieren,
  Entfernen, Rechte, Netz) und S4 (Öffnen); bis dahin 409 not_available.

Der Dienst startet bei Bedarf (Socket-Aktivierung) und endet 5 min nach der letzten Anfrage. Damit die Einstellungs-
Seite ihn nicht alle 10 s weckt, merkt sich der Daemon den letzten Stand, solange kein Vorgang läuft. Ändern kann ihn
dann nur ein Befehl, und jeder Befehl geht über den Daemon (der Socket gehört root:one); jeder Befehl vergisst den Stand.
"""
from __future__ import annotations

import threading

from . import flathub
from .core import ApiError
from .einstellungen import dienst_befehl

SOCKET = "/run/onehumanity-os-programme/dienst.sock"
TIMEOUT_S = 10.0              # der Dienst antwortet sofort (Vorgänge laufen im Hintergrund); Start über systemd ~1 s
NAME = "Programm-Dienst"
ZUSTAENDE = ("aus", "an", "halb")
VORGAENGE = (None, "einschalten", "ausschalten")
MAX_TEXT = 300


def _stand_pruefen(st):
    """Antwort von status nur mit bekannten Feldern und Werten weitergeben (Anzeige nur als Text)."""
    if not isinstance(st, dict):
        raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % NAME)
    zustand, vorgang, schritt = st.get("zustand"), st.get("vorgang"), st.get("schritt")
    fehler, programme = st.get("fehler"), st.get("programme")
    if (zustand not in ZUSTAENDE or vorgang not in VORGAENGE
            or not (schritt is None or (isinstance(schritt, str) and schritt.isascii() and len(schritt) <= 40))
            or not (fehler is None or isinstance(fehler, str))
            or not (programme is None or (isinstance(programme, int) and not isinstance(programme, bool)
                                          and programme >= 0))):
        raise ApiError(502, "bad_service_reply", "ungültige Antwort des %ses" % NAME)
    return {"zustand": zustand, "vorgang": vorgang, "schritt": schritt,
            "fehler": None if fehler is None else fehler[:MAX_TEXT], "programme": programme}


class Programme:
    def __init__(self, dienst=None, socket_pfad=SOCKET):
        """dienst(befehl, args) -> ergebnis; ohne Angabe der Programm-Dienst am Socket."""
        self._dienst = dienst if dienst is not None else (
            lambda befehl, args=None: dienst_befehl(socket_pfad, befehl, args, TIMEOUT_S, name=NAME))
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
        return self._befehl("einschalten")

    def ausschalten(self, auch_programme):
        return self._befehl("ausschalten", {"auch_programme": bool(auch_programme)})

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
        return self._befehl("entfernen", {"kennung": kennung})

    def _noch_nicht(self, kennung, was, schritt):
        self._kennung(kennung)
        if self.status()["zustand"] != "an":
            raise ApiError(409, "disabled", "Desktop-Programme sind ausgeschaltet")
        raise ApiError(409, "not_available", "%s kommt mit %s" % (was, schritt))

    def oeffnen(self, kennung):
        self._noch_nicht(kennung, "Programme öffnen", "S4")

    def rechte(self, kennung):
        self._noch_nicht(kennung, "Rechte eines Programms", "S2")

    def netz_erlauben(self, kennung, an):
        self._noch_nicht(kennung, "Netz für ein Programm", "S2")
