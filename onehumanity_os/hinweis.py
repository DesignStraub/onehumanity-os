"""Hinweis „Was ist neu?“ (Updater U6b, PLAN.md 3g): einmal je OS-Version eine kleine Karte unten mittig über der
Leiste, 8 s lang, ohne Fokus. Ein Klick öffnet die Inbox (inbox.oeffnen, Rolle "hinweis").

Fällig ist er, solange die Inbox eine ungelesene Nachricht zur aktiven OS-Version hat und er für diese Version noch
nicht gezeigt wurde (Inbox.hinweis_faellig). Er wartet auf einen ruhigen Moment (darf_zeigen, reine Funktion):
- die Leiste ist seit NACH_START_S da und alle Kacheln haben ihr Fenster;
- nicht gesperrt, keine Einrichtung, der Bildschirm ist an und nicht gedimmt, Suche und Anpassen sind zu;
- keine Kachel nutzt Ton, Mikrofon oder Kamera (einfrieren.medien_gruppen, dieselbe Erkennung wie beim Stromsparen).
  Grenze: Video ohne Ton ist so nicht erkennbar.
Gezeigt heißt: Sein Fenster ist erschienen. Dann merkt sich die Inbox die Version, und er kommt nie wieder. Erscheint
das Fenster nicht, versucht es der Wächter höchstens MAX_VERSUCHE-mal je Lauf des Daemons. Die Nachricht selbst
steht immer in der Inbox; der Hinweis ist nur ein Angebot und zeigt keine Fehler.
"""
from __future__ import annotations

import logging
import threading

from . import einfrieren

log = logging.getLogger(__name__)

TAKT = 5.0              # so oft schaut der Wächter, ob der Moment ruhig ist
NACH_START_S = 10.0     # frühestens so lange nach der ersten Anfrage der Leiste
MAX_VERSUCHE = 3


def darf_zeigen(lage, medien=0):
    """lage: Core.hinweis_lage(); medien: Zahl der Kacheln mit Ton, Mikrofon oder Kamera.
    -> (True, None) oder (False, Grund zum Warten)."""
    if not lage.get("bereit"):
        return False, "nicht bereit"
    if lage.get("offen"):
        return False, "schon offen"
    if lage.get("gesperrt"):
        return False, "gesperrt"
    if lage.get("einrichtung"):
        return False, "Einrichtung läuft"
    if lage.get("dunkel") or lage.get("gedimmt"):
        return False, "Bildschirm aus oder gedimmt"
    seit = lage.get("seit_leiste")
    if seit is None or seit < NACH_START_S:
        return False, "gerade gestartet"
    if not lage.get("kacheln_bereit"):
        return False, "Kacheln laden noch"
    if lage.get("suche") or lage.get("anpassen"):
        return False, "Suche oder Anpassen offen"
    if medien:
        return False, "Ton, Mikrofon oder Kamera"
    return True, None


class Hinweis:
    """Wächter in einem eigenen Thread; endet, sobald der Hinweis gezeigt, die Nachricht gelesen oder er aufgegeben
    ist. medien(gruppen) -> Menge der cgroups mit Ton, Mikrofon oder Kamera (einfrieren.medien_gruppen)."""

    def __init__(self, core, inbox, medien=einfrieren.medien_gruppen, takt=TAKT):
        self.core = core
        self.inbox = inbox
        self.medien = medien
        self.takt = takt
        self.versuche = 0
        self._grund = None
        self._halt = threading.Event()

    def starten(self):
        """Startet den Wächter, wenn ein Hinweis fällig ist. -> True, wenn er läuft."""
        if self.inbox.hinweis_faellig() is None:
            return False
        threading.Thread(target=self._lauf, name="hinweis", daemon=True).start()
        return True

    def halt(self):
        self._halt.set()

    def _lauf(self):
        while not self._halt.wait(self.takt):
            try:
                if self.schritt():
                    return
            except Exception:                 # der Wächter darf nie mit einem Fehler enden
                log.exception("Hinweis „Was ist neu?“: Fehler im Takt")

    def _mit_medien(self):
        kandidaten = self.core.einfrier_kandidaten()
        gruppen = [k[1].gruppe for k in kandidaten if not k[1].gruppe.gefroren]
        return len(self.medien(gruppen)) if gruppen else 0

    def schritt(self):
        """Ein Durchgang. -> True, wenn nichts mehr zu tun ist."""
        version = self.inbox.hinweis_faellig()
        if version is None:
            return True
        lage = self.core.hinweis_lage()
        ok, grund = darf_zeigen(lage)
        if ok:                                # /proc nur durchsehen, wenn sonst alles passt
            ok, grund = darf_zeigen(lage, self._mit_medien())
        if not ok:
            if grund != self._grund and grund != "schon offen":
                log.info("Hinweis „Was ist neu?“ für %s wartet: %s", version, grund)
            self._grund = grund
            return False
        if self.versuche >= MAX_VERSUCHE:
            log.warning("Hinweis „Was ist neu?“ für %s: Fenster erschien %d-mal nicht – aufgegeben", version,
                        self.versuche)
            return True
        self._grund = None
        if self.core.hinweis_zeigen(version, bei_gezeigt=lambda: self.inbox.hinweis_gemerkt(version)):
            self.versuche += 1
        return False
