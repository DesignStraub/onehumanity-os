"""Layout-Engine: reine Funktionen, kennt keinen Compositor.

Eingabe: Layout-Name, Fläche (Rechteck in Pixeln), Kacheln (id + Feld).
Ausgabe: Rechteck je Kachel. Felder überlappen nie und decken die Fläche lückenlos ab.

Mehrere Kacheln im selben Feld sind "Reiter": sie bekommen dasselbe Rechteck,
genau eine davon ist sichtbar (oben).
"""
from __future__ import annotations

from collections import namedtuple
from fractions import Fraction as F

Rect = namedtuple("Rect", "x y w h")
Placement = namedtuple("Placement", "rect slot visible")

_H = F(1, 2)
_T = F(1, 3)
_TT = F(2, 3)

# Felder je Layout als Bruchteile der Fläche: (x0, y0, x1, y1).
# Reihenfolge = Füllreihenfolge für "nächstes freies Feld".
LAYOUTS = {
    "full": [(0, 0, 1, 1)],
    "halves": [(0, 0, _H, 1), (_H, 0, 1, 1)],
    "thirds": [(0, 0, _T, 1), (_T, 0, 1, 1)],  # 1/3 + 2/3
    "columns": [(0, 0, _T, 1), (_T, 0, _TT, 1), (_TT, 0, 1, 1)],
    "quarters": [(0, 0, _H, _H), (_H, 0, 1, _H), (0, _H, _H, 1), (_H, _H, 1, 1)],
}

LAYOUT_NAMES = tuple(LAYOUTS)
MAX_SLOTS = max(len(v) for v in LAYOUTS.values())


def _check_layout(layout):
    if layout not in LAYOUTS:
        raise ValueError("unbekanntes Layout: %r" % (layout,))


def _check_area(area):
    x, y, w, h = area
    for v in (x, y, w, h):
        if not isinstance(v, int) or isinstance(v, bool):
            raise ValueError("Fläche muss aus ganzen Zahlen bestehen")
    if w < MAX_SLOTS or h < MAX_SLOTS:
        raise ValueError("Fläche zu klein")


def slot_count(layout):
    _check_layout(layout)
    return len(LAYOUTS[layout])


def slot_rects(layout, area):
    """Rechtecke aller Felder eines Layouts in der Fläche `area` (x, y, w, h).

    Kanten werden aus Bruchteilen mit Abrunden berechnet. Benachbarte Felder
    teilen sich dieselbe Kante, daher entstehen weder Lücken noch Überlappungen.
    """
    _check_layout(layout)
    _check_area(area)
    ax, ay, aw, ah = area

    def ex(f):
        return ax + int(F(f) * aw)  # int() rundet positive Brüche ab

    def ey(f):
        return ay + int(F(f) * ah)

    out = []
    for x0, y0, x1, y1 in LAYOUTS[layout]:
        left, top, right, bottom = ex(x0), ey(y0), ex(x1), ey(y1)
        out.append(Rect(left, top, right - left, bottom - top))
    return out


def effective_slot(layout, slot):
    """Feld, in dem eine Kachel mit gespeichertem Feld `slot` im Layout landet.

    Hat das Layout weniger Felder, wandert die Kachel ins letzte Feld (als Reiter).
    Das gespeicherte Feld bleibt erhalten, damit ein späterer Wechsel zurück
    die alte Anordnung wiederherstellt.
    """
    n = slot_count(layout)
    if not isinstance(slot, int) or isinstance(slot, bool) or slot < 0:
        raise ValueError("Feld muss eine ganze Zahl >= 0 sein")
    return min(slot, n - 1)


def next_free_slot(layout, used_slots):
    """Kleinstes Feld ohne Kachel, oder None, wenn alle belegt sind."""
    taken = {effective_slot(layout, s) for s in used_slots}
    for i in range(slot_count(layout)):
        if i not in taken:
            return i
    return None


def arrange(layout, area, tiles, active=None):
    """Berechnet die Platzierung aller Kacheln einer Ausgabe.

    tiles:  Folge von (tile_id, slot) in Öffnungsreihenfolge.
    active: optional {feld: tile_id} – welcher Reiter im Feld oben liegt.
            Fehlt der Eintrag (oder ist die Kachel nicht im Feld), liegt
            die zuletzt geöffnete Kachel des Feldes oben.
    Rückgabe: {tile_id: Placement(rect, slot, visible)}
    """
    rects = slot_rects(layout, area)
    active = active or {}
    groups = {}
    for tile_id, slot in tiles:
        groups.setdefault(effective_slot(layout, slot), []).append(tile_id)
    out = {}
    for slot, ids in groups.items():
        top = active.get(slot)
        if top not in ids:
            top = ids[-1]
        for tid in ids:
            out[tid] = Placement(rects[slot], slot, tid == top)
    return out
