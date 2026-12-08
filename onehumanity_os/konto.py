"""Abmelden und alle Anmeldungen entfernen (Account-Manager H6, Variante B: cog).

Abmelden (konto.abmelden, Einstellungen › Konto):
  1. letzten Zustand sichern (zuletzt.vor_abmelden), solange alle Kacheln laufen; danach schreibt nichts mehr hinein;
  2. Sperr-Seite zeigen und alle Kacheln schließen (core.abmelden), Leisten und Suche bleiben;
  3. warten, bis ihre Prozesse samt Kindern beendet sind und kein Ordner im Speicher mehr belegt ist (höchstens FRIST_S);
  4. den Einstellungs-Dienst den Speicher schließen lassen (sperre.speicher_schliessen -> konto.abmelden, fscrypt lock).
Das nächste richtige Passwort öffnet ihn wieder (wie nach dem Start), danach kommen die Kacheln zurück, angemeldet.
Nur mit Passwort: Ohne gibt es keinen Speicher und nichts, was Abmelden schützen könnte.

Alle Anmeldungen entfernen (konto.sitzungen_entfernen): Cookies und Website-Daten aller Websites im Speicher löschen
(webprofil.alle_verwerfen) und jede Web-Kachel abgemeldet neu starten (core.web_neu_starten) – Cookies leben auch im
Prozess, und eine Kachel ohne Ordner im Speicher hat sie im Profil auf tmpfs. Die Bestätigung holt die Oberfläche ein
(zweiter Klick). Gespeicherte Passwörter gibt es mit cog nicht; den Parameter auch_passwoerter aus dem Auftrag gibt es
darum nicht.

Abmelden, Entfernen und Entsperren laufen nacheinander (vorgang): Wer während des Abmeldens entsperrt, wartet, bis der
Speicher zu ist; sonst öffnete das Entsperren ihn, und das Schließen danach träfe die eben gestarteten Kacheln.
"""
from __future__ import annotations

import logging
import threading
import time

from .core import ApiError

log = logging.getLogger("onehumanity_os.konto")

# Kacheln schließen höflich (2 s), dann SIGTERM (3 s), dann SIGKILL; danach wartet _reap bis zu 2 s auf die Kinder
# von cog (SIGKILL an die Gruppe, noch einmal 3 s). Bleibt dann noch etwas offen, ist der Speicher nur teilweise zu.
FRIST_S = 12.0


class Konto:
    def __init__(self, core, sperre, zuletzt=None, webprofil=None, frist=FRIST_S, uhr=time.monotonic):
        self.core = core
        self.sperre = sperre
        self.zuletzt = zuletzt
        self.webprofil = webprofil
        self.frist = frist
        self.uhr = uhr
        self.vorgang = threading.Lock()

    def abmelden(self):
        with self.vorgang:
            if not self.sperre.hat_passwort:
                raise ApiError(409, "no_password", "Abmelden geht nur mit einem Passwort des Geräts")
            if self.core.sperre_url is None:     # vor dem Sichern prüfen: danach schriebe zuletzt nichts mehr
                raise ApiError(501, "not_available", "Sperrbildschirm nicht verfügbar")
            if self.zuletzt is not None:
                self.zuletzt.vor_abmelden()
            prozesse = self.core.abmelden()
            ende = self.uhr() + self.frist
            offen = [p for p in prozesse if not p.warten(max(0.0, ende - self.uhr()))]
            frei = self.webprofil is None or self.webprofil.warten_frei(max(0.0, ende - self.uhr()))
            if offen or not frei:
                log.warning("Abmelden: nach %.0f s noch %d Kachel(n) nicht beendet, Speicher %s", self.frist,
                            len(offen), "frei" if frei else "noch in Benutzung")
            try:
                zu = self.sperre.speicher_schliessen()
            except ApiError as e:
                log.error("Abmelden: Speicher nicht geschlossen: %s", e.message)
                zu = "offen"
            log.info("Abgemeldet: %d Kacheln geschlossen, Speicher: %s", len(prozesse), zu or "keiner")
            return {"abgemeldet": True, "kacheln": len(prozesse), "speicher": zu}

    def sitzungen_entfernen(self):
        with self.vorgang:
            websites = self.webprofil.alle_verwerfen() if self.webprofil is not None else 0
            kacheln = self.core.web_neu_starten()
            log.info("Alle Anmeldungen entfernt: %d Website(s) im Speicher, %d Web-Kachel(n) neu gestartet",
                     websites, kacheln)
            return {"websites": websites, "kacheln": kacheln}

    def nach_entsperren(self):
        """Reste eines abgebrochenen Löschens (web/.weg-*) entfernen, sobald der Speicher offen ist."""
        if self.webprofil is not None and self.sperre.speicher_offen():
            self.webprofil.loeschen_spaeter()
