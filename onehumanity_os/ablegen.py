"""Datei aus der Dateien-Kachel auf eine andere Kachel ziehen (PLAN.md 3l, Vorschlag 5, 7.12.).

WPE kennt kein Ziehen und Ablegen über Prozessgrenzen. Die Dateien-Seite zieht deshalb selbst (Zeiger-Ereignisse).
Verlässt der Zeiger beim Ziehen ihre Fläche, bekommt sie die Bewegungen weiter: Wayland gibt sie der Fläche, auf der
der Druck begann, bis zum Loslassen. Sie meldet dem Daemon die Lage (Befehl datei.ziehen), beim Loslassen
datei.ablegen. Der Daemon bestimmt das Ziel, die System-Ebene hebt es hervor.

Ziele:
- eine Ansicht: zeigt danach die gezogene Datei (Bilder, Text, PDF)
- Notizen: fügt den Text einer Textdatei an der Schreibmarke der offenen Notiz ein (höchstens so groß wie eine Notiz)
- ein freies Feld (mit Plus): öffnet die Datei dort in einer Ansicht
- die Seite einer Web- oder App-Kachel (PLAN.md 3zk, unser cog ab Patch 0025): bekommt die Datei wie beim Ablegen im
  Browser (drop mit dataTransfer.files), wenn sie sie nimmt; nur diese eine Datei, über den Upload-Ordner der Kachel
  wie bei der Dateiauswahl (K4). Der Kern fragt die Seite (ziehen.py) und hebt sie erst hervor, wenn sie die Datei nimmt.

Reine Funktionen: kennen weder Sway noch die Kacheln des Daemons.
"""
from __future__ import annotations

SKALA = 10000             # Lage in Zehntausendsteln der Fläche der Dateien-Seite (0 bis SKALA: innerhalb)
GRENZE = 40 * SKALA       # Betrag darüber: kein Ziel (weiter weg als jede Anordnung von Bildschirmen)
ANSICHT_TYPEN = ("bild", "text", "pdf")    # wie ansicht.TYPEN (Unit-Test)


def punkt(flaeche, x, y):
    """Lage der Seite (x, y in Zehntausendsteln ihrer Fläche) -> Punkt in globalen Koordinaten (ganze Pixel).
    flaeche: (x, y, w, h) des Inhalts der Dateien-Kachel, global."""
    fx, fy, fw, fh = (int(v) for v in flaeche)
    return fx + (int(x) * fw) // SKALA, fy + (int(y) * fh) // SKALA


def drin(rect, px, py):
    x, y, w, h = rect
    return x <= px < x + w and y <= py < y + h


def ziel(px, py, kacheln, freie, typ, notiz_passt, verdeckt=(), seiten=()):
    """Wohin fällt eine Datei vom Typ typ am Punkt (px, py)?

    kacheln:  [(id, art, rect)] sichtbare Kacheln (global; nur fertig gezeigte, keine unsichtbar wartenden)
    freie:    [(ausgabe, feld, rect)] freie Felder mit Plus (global)
    verdeckt: Rechtecke über den Kacheln (offene Suche): dort kein Ziel
    notiz_passt: Die Datei ist Text und passt in eine Notiz.
    seiten:   Kennungen der Kacheln, deren Seite Dateien nimmt (jeden Typ, wie im Browser)

    Rückgabe: {"art": "ansicht" | "notizen", "id", "rect"}, {"art": "feld", "ausgabe", "feld", "rect"},
    {"art": "seite", "id", "rect", "punkt": (px, py)} oder None. Über der Dateien-Kachel selbst, einer anderen Kachel
    oder einem Feld ohne passenden Typ: None.
    """
    if any(drin(r, px, py) for r in verdeckt):
        return None
    for kid, art, rect in kacheln:
        if not drin(rect, px, py):
            continue
        if kid in seiten:
            return {"art": "seite", "id": kid, "rect": tuple(rect), "punkt": (px, py)}
        if art == "ansicht" and typ in ANSICHT_TYPEN:
            return {"art": "ansicht", "id": kid, "rect": tuple(rect)}
        if art == "notizen" and typ == "text" and notiz_passt:
            return {"art": "notizen", "id": kid, "rect": tuple(rect)}
        return None
    if typ in ANSICHT_TYPEN:
        for ausgabe, feld, rect in freie:
            if drin(rect, px, py):
                return {"art": "feld", "ausgabe": ausgabe, "feld": feld, "rect": tuple(rect)}
    return None


def gleich(a, b):
    """Zeigen zwei Ziele dasselbe an (für die Ebene: nur bei einem Wechsel neu zeichnen)?"""
    if a is None or b is None:
        return a is b
    return a["art"] == b["art"] and a["rect"] == b["rect"] and a.get("id") == b.get("id")
