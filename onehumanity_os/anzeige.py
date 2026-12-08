"""Größe der Anzeige (Skalierung, PLAN.md 3k): Stufen, Automatik aus dem EDID, Umschalten zur Laufzeit.

Sway skaliert jede Ausgabe ("output NAME scale F"). Leiste, Abstände und Ebene rechnen weiter in Sways logischen
Pixeln. cog übernimmt die Skalierung sauber, wenn sie vor seinem Start feststeht (in der VM geprüft: 2 und 1,5 scharf
und richtig groß). Ein Wechsel zwischen 1 und mehr als 1 im laufenden Betrieb lässt laufende cogs doppelt so groß
zeichnen, oder Sway trennt sie ("Buffer size … is not divisible by scale"). Ein Wechsel, bei dem die ganze Stufe
bleibt (1,25 ↔ 1,5 ↔ 2), geht sofort. Wechselt die ganze Stufe, startet der Kern deshalb alle Webviews neu
(core.skalen_neu, seit 8.12.; vorher erst nach dem nächsten Start).

Mehrere Bildschirme haben deshalb immer dieselbe ganze Stufe (angleichen): Suche, Sperre und Ebene folgen der aktiven
Ausgabe, Kacheln wandern beim Trennen auf eine andere.

Die Größe des Bildschirms in Millimetern meldet Sway nicht; sie steht im EDID (/sys/class/drm/card*-<Ausgabe>/edid).
Reine Funktionen bis auf edid_lesen().
"""
from __future__ import annotations

import math
import os
import re

STUFEN = (1.0, 1.25, 1.5, 2.0)          # Faktoren, die der Daemon setzt
GROESSEN = ("auto", 100, 125, 150, 200)  # Einstellung „Größe“ (Prozent; auto = aus dem EDID)
STANDARD = "auto"
REFERENZ_DPI = 110.0    # so viele dpi gelten als 100 % (27" 1440p: 109 dpi -> 100 %; 27" 4K: 163 dpi -> 150 %)
MIN_MM, MAX_MM = 50, 3000   # plausible Breite/Höhe eines Bildschirms (85"-Fernseher: 1880 mm breit)
MAX_EDID = 32768
DRM = "/sys/class/drm"
_KOPF = b"\x00\xff\xff\xff\xff\xff\xff\x00"
_AUSGABE_RE = re.compile(r"[A-Za-z0-9_.-]{1,64}")


def gueltig(groesse):
    """Wert der Einstellung „Größe“ gültig? (bool zählt nicht als Zahl)"""
    return not isinstance(groesse, bool) and groesse in GROESSEN


def ausgabe_gueltig(name):
    return isinstance(name, str) and bool(_AUSGABE_RE.fullmatch(name)) and name not in (".", "..")


def _plausibel(w, h):
    return MIN_MM <= w <= MAX_MM and MIN_MM <= h <= MAX_MM


def edid_mm(edid):
    """EDID (Bytes) -> (Breite, Höhe) des Bildes in mm oder None.
    Zuerst der erste Detailed Timing Descriptor (Bytes 54-71, mm genau), sonst die Größe in cm (Bytes 21/22).
    Ungültiger Kopf, falsche Prüfsumme oder unplausible Werte (0 bei Beamern, Seitenverhältnis statt Größe): None."""
    if not isinstance(edid, (bytes, bytearray)) or len(edid) < 128 or edid[:8] != _KOPF:
        return None
    if sum(edid[:128]) % 256 != 0:
        return None
    if edid[54] or edid[55]:        # Pixeltakt ungleich 0: Detailed Timing Descriptor
        w = edid[66] | ((edid[68] & 0xF0) << 4)
        h = edid[67] | ((edid[68] & 0x0F) << 8)
        if _plausibel(w, h):
            return (w, h)
    w, h = edid[21] * 10, edid[22] * 10
    if _plausibel(w, h):
        return (w, h)
    return None


def auto_stufe(px, mm):
    """Stufe aus Auflösung (Breite, Höhe in Pixeln) und Bildgröße (mm); ohne beides 1,0.
    dpi über die Diagonale, geteilt durch REFERENZ_DPI, dann die nächste Stufe (bei Gleichstand die kleinere)."""
    if not px or not mm:
        return 1.0
    (pw, ph), (mw, mh) = px, mm
    if pw <= 0 or ph <= 0 or mw <= 0 or mh <= 0:
        return 1.0
    dpi = math.hypot(pw, ph) / (math.hypot(mw, mh) / 25.4)
    return naechste_stufe(dpi / REFERENZ_DPI)


def naechste_stufe(f):
    """Die Stufe, die f am nächsten liegt; bei Gleichstand die kleinere."""
    return min(STUFEN, key=lambda s: (abs(s - f), s))


def faktor(groesse, auto):
    """Einstellung (auto oder Prozent) -> Faktor."""
    if groesse == "auto":
        return auto
    return groesse / 100.0


def ganze_stufe(f):
    """1,0 -> 1; 1,25 … 2,0 -> 2. So viel zeichnet cog je logischem Pixel."""
    return int(math.ceil(f - 1e-9))


def sofort_moeglich(ist, soll):
    """Geht der Wechsel, ohne die Webviews neu zu starten? ist/soll: {Ausgabe: Faktor}. Nur, wenn jede Ausgabe ihre
    ganze Stufe behält (sonst zeichnen laufende cogs falsch oder werden getrennt, siehe oben). Ausgaben ohne bekannten
    Faktor gelten als 1,0."""
    return all(ganze_stufe(ist.get(name, 1.0)) == ganze_stufe(f) for name, f in soll.items())


def angleichen(ideal, fest=None):
    """Faktoren so angleichen, dass alle Ausgaben dieselbe ganze Stufe haben (siehe oben).
    ideal: {Ausgabe: Faktor nach der Einstellung} der Ausgaben, die jetzt einen bekommen; fest: {Ausgabe: Faktor}
    der Ausgaben, die schon laufen und bleiben, wie sie sind. Ohne feste Ausgaben gewinnt die größere Stufe (aus 1,0
    wird 1,25: lieber etwas größer als halb so groß). Mit festen übernehmen die neuen deren Stufe: Stufe 1 heißt 1,0,
    Stufe 2 mindestens 1,25. Rückgabe: {Ausgabe: Faktor} für die Ausgaben aus ideal."""
    fest = fest or {}
    werte = list(fest.values()) or list(ideal.values())
    if max([ganze_stufe(f) for f in werte] or [1]) <= 1:
        return {name: 1.0 for name in ideal}
    return {name: max(f, 1.25) for name, f in ideal.items()}


def prozent(f):
    return int(round(f * 100))


def edid_lesen(name, basis=DRM):
    """EDID der Ausgabe (Sway-Name wie "eDP-1", "HDMI-A-1", "Virtual-1") aus sysfs (Ordner card<N>-<Name>, genau
    dieser Name: "A-1" findet nicht card0-HDMI-A-1); None, wenn es keins gibt."""
    if not ausgabe_gueltig(name):
        return None
    muster = re.compile(r"card[0-9]+-" + re.escape(name))
    try:
        eintraege = sorted(os.listdir(basis))
    except OSError:
        return None
    for eintrag in eintraege:
        if not muster.fullmatch(eintrag):
            continue
        try:
            with open(os.path.join(basis, eintrag, "edid"), "rb") as f:
                daten = f.read(MAX_EDID + 1)
        except OSError:
            continue
        if daten and len(daten) <= MAX_EDID:
            return daten
    return None
