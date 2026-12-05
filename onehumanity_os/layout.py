"""Layout-Engine: reine Funktionen, kennt keinen Compositor.

Ein Format für alle Layouts (E5): Jede Ausgabe hat ein Raster von 12 × 12 Einheiten.
Ein Layout ist eine Liste von Rechtecken (x, y, Breite, Höhe) in ganzen Einheiten.
Die fünf Standard-Layouts sind so beschrieben; eigene Layouts (Editor) kommen dazu.

Eingabe: Layout-Name, Fläche (Rechteck in Pixeln), Kacheln (id + Feld).
Ausgabe: Rechteck je Kachel. Felder überlappen nie. Eigene Layouts dürfen Lücken haben.

Mehr Kacheln als Felder: weitere Desktops (seiten, anordnen) – je volle Gruppe ein Desktop im Layout,
ein Rest je Kachel ein Einzel-Desktop. Sichtbar ist genau ein Desktop je Ausgabe.

Altes Reiter-Modell (mehrere Kacheln übereinander in einem Feld): effective_slot, next_free_slot und
arrange nutzt der Daemon seit G nicht mehr. Sie bleiben mit ihren Tests stehen, bis sie aufgeräumt werden.

Darstellung: Kacheln sind schwebende Fenster mit exakter Position, die nur der Daemon setzt
(compositor_sway.py). Sways Tiling kann nur Anordnungen abbilden, die durch fortlaufendes
Teilen entstehen (z. B. kein "Windrad" aus vier Rechtecken um ein Mittelfeld); mit exakten
Positionen geht jede gültige Rechteck-Anordnung. Nutzer können Fenster nicht frei ziehen oder
in der Größe ändern – nur Kacheln zwischen Feldern tauschen (Alt+Ziehen).
"""
from __future__ import annotations

import re
from collections import namedtuple
from fractions import Fraction as F

RASTER = 12
MIN_SEITE = 2       # jedes Feld mindestens 2 × 2 Einheiten
MAX_SLOTS = 9       # höchstens 9 Felder pro Layout
MAX_EIGENE = 32     # höchstens so viele eigene Layouts

Rect = namedtuple("Rect", "x y w h")
Placement = namedtuple("Placement", "rect slot visible")
# Desktops (Seiten): wie Placement, dazu die Seite, auf der die Kachel liegt
Platz = namedtuple("Platz", "rect slot visible seite")

# Standard-Layouts in Einheiten (x, y, w, h). Reihenfolge = Füllreihenfolge für "nächstes freies Feld".
STANDARD = {
    "full": [(0, 0, 12, 12)],
    "halves": [(0, 0, 6, 12), (6, 0, 6, 12)],
    "thirds": [(0, 0, 4, 12), (4, 0, 8, 12)],  # 1/3 + 2/3
    "columns": [(0, 0, 4, 12), (4, 0, 4, 12), (8, 0, 4, 12)],
    "quarters": [(0, 0, 6, 6), (6, 0, 6, 6), (0, 6, 6, 6), (6, 6, 6, 6)],
}
LAYOUT_NAMES = tuple(STANDARD)   # Standard-Layouts (feste Tastenkürzel Super+Strg+1…5)

_eigene = {}                      # eigene Layouts: Name -> [(x, y, w, h)] (vom Daemon registriert)
_NAME_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}$")


class LayoutFehler(ValueError):
    pass


def felder(layout):
    """Rechtecke (Einheiten) eines bekannten Layouts."""
    if isinstance(layout, str):
        if layout in STANDARD:
            return STANDARD[layout]
        if layout in _eigene:
            return _eigene[layout]
    raise ValueError("unbekanntes Layout: %r" % (layout,))


def bekannt(layout):
    return isinstance(layout, str) and (layout in STANDARD or layout in _eigene)


def namen():
    """Alle Layout-Namen: Standard zuerst, dann eigene alphabetisch."""
    return list(LAYOUT_NAMES) + sorted(_eigene)


def eigene():
    return {n: list(v) for n, v in _eigene.items()}


def pruefe_felder(rects):
    """Prüfregeln für ein Layout. Rückgabe: bereinigte Liste von Tupeln. Wirft LayoutFehler."""
    if not isinstance(rects, (list, tuple)):
        raise LayoutFehler("Felder: Liste erwartet")
    if not 1 <= len(rects) <= MAX_SLOTS:
        raise LayoutFehler("1 bis %d Felder erlaubt (sind %d)" % (MAX_SLOTS, len(rects)))
    out = []
    for i, r in enumerate(rects):
        if not isinstance(r, (list, tuple)) or len(r) != 4 or \
                not all(isinstance(v, int) and not isinstance(v, bool) for v in r):
            raise LayoutFehler("Feld %d: vier ganze Zahlen (x, y, Breite, Höhe) erwartet" % (i + 1))
        x, y, w, h = r
        if x < 0 or y < 0 or x + w > RASTER or y + h > RASTER:
            raise LayoutFehler("Feld %d liegt nicht im Raster %d × %d" % (i + 1, RASTER, RASTER))
        if w < MIN_SEITE or h < MIN_SEITE:
            raise LayoutFehler("Feld %d ist kleiner als %d × %d Einheiten" % (i + 1, MIN_SEITE, MIN_SEITE))
        for j, (ox, oy, ow, oh) in enumerate(out):
            if x < ox + ow and ox < x + w and y < oy + oh and oy < y + h:
                raise LayoutFehler("Feld %d überlappt Feld %d" % (i + 1, j + 1))
        out.append((x, y, w, h))
    return out


def luecken(rects):
    """Zahl der Einheiten, die kein Feld abdeckt (Hinweis im Editor; erlaubt)."""
    return RASTER * RASTER - sum(w * h for _, _, w, h in rects)


def felder_aus_text(text):
    """"x,y,w,h;x,y,w,h" -> [(x, y, w, h)] (Befehlsparameter des Editors). Prüft das Format, nicht die Regeln."""
    if not isinstance(text, str) or not re.match(r"^\d{1,2}(,\d{1,2}){3}(;\d{1,2}(,\d{1,2}){3}){0,8}$", text):
        raise LayoutFehler("Felder als \"x,y,b,h;x,y,b,h…\" (höchstens %d) erwartet" % MAX_SLOTS)
    return [tuple(int(v) for v in t.split(",")) for t in text.split(";")]


def pruefe_name(name):
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise LayoutFehler("ungültiger Name (A-Z, a-z, 0-9, _ . -, max. 64)")
    if name in STANDARD or name.lower() in {n.lower() for n in STANDARD}:
        raise LayoutFehler("%r ist ein Standard-Layout" % name)
    return name


def registrieren(name, rects):
    """Eigenes Layout anmelden (Aufrufer hält das Lock des Kerns)."""
    pruefe_name(name)
    rects = pruefe_felder(rects)
    if name not in _eigene and len(_eigene) >= MAX_EIGENE:
        raise LayoutFehler("höchstens %d eigene Layouts" % MAX_EIGENE)
    _eigene[name] = rects


def entfernen(name):
    _eigene.pop(name, None)


def bruchteile(layout):
    """Felder als Bruchteile [x0, y0, x1, y1] (für die Symbole der Leiste)."""
    return [[x / RASTER, y / RASTER, (x + w) / RASTER, (y + h) / RASTER] for x, y, w, h in felder(layout)]


def _check_layout(layout):
    felder(layout)


def _check_area(area):
    x, y, w, h = area
    for v in (x, y, w, h):
        if not isinstance(v, int) or isinstance(v, bool):
            raise ValueError("Fläche muss aus ganzen Zahlen bestehen")
    if w < RASTER or h < RASTER:
        raise ValueError("Fläche zu klein")


def slot_count(layout):
    return len(felder(layout))


def _check_gap(gap, area):
    if not isinstance(gap, int) or isinstance(gap, bool) or gap < 0 or gap % 2:
        raise ValueError("Abstand muss eine gerade ganze Zahl >= 0 sein")
    need = RASTER + gap * (RASTER // MIN_SEITE + 1)  # jede Einheit mindestens 1 Pixel
    if area[2] < need or area[3] < need:
        raise ValueError("Abstand zu groß für die Fläche")


def slot_rects(layout, area, gap=0):
    """Rechtecke aller Felder eines Layouts in der Fläche `area` (x, y, w, h).

    Kanten werden aus Einheiten/12 mit Abrunden berechnet. Benachbarte Felder
    teilen sich dieselbe Kante, daher entstehen weder Lücken noch Überlappungen.
    gap (gerade): Abstand in Pixeln zwischen den Feldern und zum Rand. Dazu wird
    die Fläche um gap/2 verkleinert und danach jedes Feld um gap/2 – so sind
    äußere und innere Abstände gleich groß.
    """
    _check_layout(layout)
    _check_area(area)
    _check_gap(gap, area)
    g = gap // 2
    ax, ay, aw, ah = area[0] + g, area[1] + g, area[2] - gap, area[3] - gap

    def ex(u):
        return ax + int(F(u, RASTER) * aw)  # int() rundet positive Brüche ab

    def ey(u):
        return ay + int(F(u, RASTER) * ah)

    out = []
    for x, y, w, h in felder(layout):
        left, top, right, bottom = ex(x), ey(y), ex(x + w), ey(y + h)
        out.append(Rect(left + g, top + g, right - left - gap, bottom - top - gap))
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


def arrange(layout, area, tiles, active=None, gap=0):
    """Berechnet die Platzierung aller Kacheln einer Ausgabe.

    tiles:  Folge von (tile_id, slot) in Öffnungsreihenfolge.
    active: optional {feld: tile_id} – welcher Reiter im Feld oben liegt.
            Fehlt der Eintrag (oder ist die Kachel nicht im Feld), liegt
            die zuletzt geöffnete Kachel des Feldes oben.
    Rückgabe: {tile_id: Placement(rect, slot, visible)}
    """
    rects = slot_rects(layout, area, gap)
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


# ---------------------------------------------------------------------------
# Desktops (Seiten): mehr Kacheln, als das Layout Felder hat
# ---------------------------------------------------------------------------
def seiten(layout, anzahl):
    """Teilt `anzahl` Kacheln (in Reihenfolge 0..anzahl-1) auf Desktops auf.

    Regel: Passen alle in das Layout, gibt es einen Desktop (Felder dürfen frei bleiben).
    Sonst: so viele volle Desktops mit dem Layout wie möglich; was übrig bleibt, bekommt je
    einen eigenen Desktop in der Einzelansicht ("full").
      halves, 5 Kacheln  -> [halves 0,1] [halves 2,3] [full 4]
      columns, 4 Kacheln -> [columns 0,1,2] [full 3]
      quarters, 3        -> [quarters 0,1,2]
    Rückgabe: Liste von (Layout-Name, [Positionen]); nie leer.
    """
    if not isinstance(anzahl, int) or isinstance(anzahl, bool) or anzahl < 0:
        raise ValueError("Anzahl muss eine ganze Zahl >= 0 sein")
    n = slot_count(layout)
    if anzahl <= n:
        return [(layout, list(range(anzahl)))]
    voll = anzahl // n
    out = [(layout, list(range(i * n, (i + 1) * n))) for i in range(voll)]
    out += [("full", [p]) for p in range(voll * n, anzahl)]
    return out


def seite_von(layout, anzahl, position):
    """Index des Desktops, auf dem die Kachel an `position` liegt."""
    for i, (_lay, positionen) in enumerate(seiten(layout, anzahl)):
        if position in positionen:
            return i
    raise ValueError("Position außerhalb")


def anordnen(layout, area, eintraege, seite=0, gap=0):
    """Platzierung aller Kacheln einer Ausgabe mit Desktops.

    eintraege: [(kennung, position)] in Reihenfolge. Passen alle auf einen Desktop, ist position das Feld
               (freie Felder dazwischen sind erlaubt, z. B. nach Ziehen in ein leeres Feld); sonst zählt nur
               die Reihenfolge (seiten()).
    seite:     sichtbarer Desktop (wird auf den gültigen Bereich begrenzt).
    Rückgabe: ({kennung: Platz(rect, feld auf seinem Desktop, sichtbar, seite)}, Seitenliste wie seiten()
               mit Indizes in eintraege, begrenzte Seite)
    """
    n = slot_count(layout)
    teile = seiten(layout, len(eintraege))
    seite = max(0, min(seite, len(teile) - 1))
    out = {}
    felder = [p for _k, p in eintraege]
    einzeln = len(eintraege) <= n and len(set(felder)) == len(felder) and all(
        isinstance(p, int) and not isinstance(p, bool) and 0 <= p < n for p in felder)
    for si, (lay, positionen) in enumerate(teile):
        rects = slot_rects(lay, area, gap)
        for feld, i in enumerate(positionen):
            f = eintraege[i][1] if einzeln else feld
            out[eintraege[i][0]] = Platz(rects[f], f, si == seite, si)
    return out, teile, seite
