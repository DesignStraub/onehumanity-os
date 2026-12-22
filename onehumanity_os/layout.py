"""Layout-Engine: reine Funktionen, kennt keinen Compositor.

Ein Format für alle Layouts (E5): Ein Layout ist eine Liste von Rechtecken (x, y, Breite, Höhe) in ganzen
Einheiten eines quadratischen Rasters über der Fläche. Standard ist das Raster 12 × 12 (Standard-Layouts,
Editor, ältere Dateien). Aufteilungen, die per Ziehen angepasst wurden (Schritt 9), liegen im feinen Raster
48 × 48 – das Raster gehört zum Layout (Definition), beide gelten nebeneinander.

Eingabe: Layout-Name, Fläche (Rechteck in Pixeln), Kacheln (id + Feld).
Ausgabe: Rechteck je Kachel. Felder überlappen nie. Eigene Layouts dürfen Lücken haben.

Mehr Kacheln als Felder: weitere Desktops (seiten, anordnen) – je volle Gruppe ein Desktop im Layout,
ein Rest je Kachel ein Einzel-Desktop. Sichtbar ist genau ein Desktop je Ausgabe.

Teilungen (teilungen, spielraum, verschiebe, griffe): Grenzen zwischen Feldern, die sich verschieben lassen.
Daraus zeichnet die System-Ebene ihre Griffe; der Kern schiebt damit die Aufteilung, die gerade angepasst wird
(ENTWURF – nie gespeichert, nie gelistet, kein gültiger Name für eigene Layouts).

Felder teilen (geteilt, teilen, kante_bei; 12.12., PLAN.md 3z): Ein Feld wird an einer Kante halbiert, das Neue kommt
ans Ende. Was dabei entsteht, ist ein Standard-Layout oder eine eigene Ansicht (ansicht): ohne Namen, nie gelistet,
intern "~<Raster>:<Felder>" – gleiche Felder, gleicher Name. Der Arbeitsraum speichert sie mit ihren Feldern.

Die Ansicht passt genau (passend, zusammengelegt; 22.12., PLAN.md 3zk): Von selbst bekommt eine Ausgabe so viele Felder,
wie sie Fenster hat. Geht kein Raster der KETTE auf (5 Fenster in Sechsteln, 7 in Achteln), nimmt das Fenster links die
obersten Felder seiner Spalte zusammen, als eigene Ansicht mit festen Feldern. Ein Plus in einem freien Feld gibt es nur
noch auf einem leeren Bildschirm und in einer selbst gewählten Aufteilung; neue Fenster kommen über das Plus der Leiste.

Altes Reiter-Modell (mehrere Kacheln übereinander in einem Feld): effective_slot, next_free_slot und
arrange nutzt der Daemon seit G nicht mehr. Sie bleiben mit ihren Tests stehen, bis sie aufgeräumt werden.

Darstellung: Kacheln sind schwebende Fenster mit exakter Position, die nur der Daemon setzt
(compositor_sway.py). Sways Tiling kann nur Anordnungen abbilden, die durch fortlaufendes
Teilen entstehen (z. B. kein "Windrad" aus vier Rechtecken um ein Mittelfeld); mit exakten
Positionen geht jede gültige Rechteck-Anordnung. Nutzer können Fenster nicht frei ziehen –
nur Kacheln zwischen Feldern tauschen (Alt+Ziehen) und die Teilungen einer Aufteilung verschieben.
"""
from __future__ import annotations

import re
from collections import namedtuple
from fractions import Fraction as F
from math import gcd

RASTER = 12         # Standard-Raster (Standard-Layouts, Editor, ältere Dateien)
FEIN = 48           # feines Raster für per Ziehen angepasste Aufteilungen (Schritte von 1/48 der Fläche)
RASTER_ERLAUBT = (RASTER, FEIN)
MIN_SEITE = 2       # jedes Feld mindestens 2 × 2 Einheiten im Raster 12 (1/6 der Fläche; fein: 8 × 8)
MAX_SLOTS = 9       # höchstens 9 Felder pro Layout
MAX_EIGENE = 32     # höchstens so viele eigene Layouts
ENTWURF = "~entwurf"  # Aufteilung, die gerade angepasst wird (intern; "~" ist in Namen nicht erlaubt)

Rect = namedtuple("Rect", "x y w h")
Placement = namedtuple("Placement", "rect slot visible")
# Desktops (Seiten): wie Placement, dazu die Seite, auf der die Kachel liegt
Platz = namedtuple("Platz", "rect slot visible seite")
# Ein Layout: Raster und Felder (x, y, w, h) in dessen Einheiten
Definition = namedtuple("Definition", "raster felder")
# Teilung: achse "x" = senkrechte Linie bei x = pos von y = von bis y = bis; achse "y" = waagrechte Linie bei
# y = pos von x = von bis x = bis. vorne: anliegende Felder links bzw. oben, hinten: rechts bzw. unten
# (Indizes). Eine Seite darf leer sein (Lücke in einem eigenen Layout).
Teilung = namedtuple("Teilung", "achse pos von bis vorne hinten")
# Griff in Pixeln: linie = Mitte des Abstands zwischen den Feldern, von/bis = Länge entlang der Felder,
# stufen = erlaubte Lagen [[Einheit, Pixel], …] (dazwischen rastet der Griff ein)
Griff = namedtuple("Griff", "nr achse linie von bis stufen")

# Standard-Layouts in Einheiten (x, y, w, h). Reihenfolge = Füllreihenfolge für "nächstes freies Feld".
STANDARD = {
    "full": [(0, 0, 12, 12)],
    "halves": [(0, 0, 6, 12), (6, 0, 6, 12)],
    "thirds": [(0, 0, 4, 12), (4, 0, 8, 12)],  # 1/3 + 2/3
    "columns": [(0, 0, 4, 12), (4, 0, 4, 12), (8, 0, 4, 12)],
    "quarters": [(0, 0, 6, 6), (6, 0, 6, 6), (0, 6, 6, 6), (6, 6, 6, 6)],
    # Mehr als vier Fenster in einer Ansicht (11.12., PLAN.md 3u): 3 × 2 und 3 × 3, dazu 4 × 2 (21.12., PLAN.md 3zj:
    # sieben Fenster im Neuntel ließen zwei Felder frei)
    "sixths": [(0, 0, 4, 6), (4, 0, 4, 6), (8, 0, 4, 6), (0, 6, 4, 6), (4, 6, 4, 6), (8, 6, 4, 6)],
    "eighths": [(0, 0, 3, 6), (3, 0, 3, 6), (6, 0, 3, 6), (9, 0, 3, 6), (0, 6, 3, 6), (3, 6, 3, 6), (6, 6, 3, 6),
                (9, 6, 3, 6)],
    "ninths": [(0, 0, 4, 4), (4, 0, 4, 4), (8, 0, 4, 4), (0, 4, 4, 4), (4, 4, 4, 4), (8, 4, 4, 4),
               (0, 8, 4, 4), (4, 8, 4, 4), (8, 8, 4, 4)],
}
LAYOUT_NAMES = tuple(STANDARD)   # Standard-Layouts (feste Tastenkürzel Super+Strg+1…8)
# Ein Fenster mehr in derselben Ansicht (Super+N, „+“, Shift+Enter in der Suche): das nächstgrößere Standard-Layout
# mit mindestens einem Feld mehr. Die vorhandenen Kacheln ziehen dabei in die Felder, die ihren bisherigen am meisten
# überdecken (umziehen); das Neue kommt ins erste freie. Neuntel ist das größte; eigene Layouts wachsen nicht (dann
# kommt das Neue wie immer auf einen weiteren Desktop). Über vier Felder hinaus wächst es nur, solange jedes Feld
# mindestens MIN_FELD groß bleibt (groesser mit Fläche, sonst die nächste Stufe: Achtel sind schmaler als Neuntel); die
# Stufen bis Viertel bleiben, wie sie seit 6.12. sind.
GROESSER = {"full": "halves", "halves": "columns", "thirds": "columns", "columns": "quarters", "quarters": "sixths",
            "sixths": "eighths", "eighths": "ninths"}
MIN_FELD = (320, 200)   # kleinstes Feld beim Wachsen über vier Felder (Punkte): sonst kommt ein weiterer Desktop
# Kette, in der die Aufteilung von selbst wächst und schrumpft (21.12., PLAN.md 3zj; seit 22.12. ohne freie Felder,
# passend). Drittel (1/3 + 2/3) und eigene Layouts gehören nicht dazu: Sie schrumpfen nie von selbst zu etwas anderem
# als dieser Kette.
KETTE = ("full", "halves", "columns", "quarters", "sixths", "eighths", "ninths")
# Wo ein Raster der KETTE für die Fenster nicht aufgeht, wie viele Felder zu viel sein können (passend, zusammengelegt;
# 22.12.): 5 Fenster in Sechsteln, 7 in Achteln, und wo Achtel zu schmal sind (1280 Punkte Breite) 7 oder 8 in Neunteln.
# Mehr kommt nicht vor: Bis vier Fenster geht ein Raster immer auf, und ein Raster mit kleineren Feldern als Sechstel
# passt nie, wo Sechstel nicht passen.
ZUSAMMEN = {"sixths": (1,), "eighths": (1,), "ninths": (1, 2)}

_eigene = {}                      # eigene Layouts: Name -> Definition (vom Daemon registriert)
_entwuerfe = {}                   # ENTWURF -> Definition, solange eine Aufteilung angepasst wird
_ansichten = {}                   # eigene Ansichten (Felder geteilt): interner Name -> Definition
_NAME_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}$")


class LayoutFehler(ValueError):
    pass


def _ganz(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _definition(layout):
    if isinstance(layout, str):
        if layout in STANDARD:
            return Definition(RASTER, STANDARD[layout])
        d = _eigene.get(layout) or _entwuerfe.get(layout) or _ansichten.get(layout)
        if d is not None:
            return d
    raise ValueError("unbekanntes Layout: %r" % (layout,))


def felder(layout):
    """Rechtecke (Einheiten seines Rasters) eines bekannten Layouts."""
    return _definition(layout).felder


def raster_von(layout):
    """Raster eines bekannten Layouts (12 oder 48)."""
    return _definition(layout).raster


def bekannt(layout):
    """Standard- oder eigenes Layout (der Entwurf zählt nicht: ihn kann niemand setzen)."""
    return isinstance(layout, str) and (layout in STANDARD or layout in _eigene)


def namen():
    """Alle Layout-Namen: Standard zuerst, dann eigene alphabetisch."""
    return list(LAYOUT_NAMES) + sorted(_eigene)


def eigene():
    return {n: list(d.felder) for n, d in _eigene.items()}


def min_seite(raster=RASTER):
    """Kleinste Feldseite in Einheiten des Rasters (immer 1/6 der Fläche)."""
    return MIN_SEITE * raster // RASTER


def _pruefe_raster(raster):
    if not _ganz(raster) or raster not in RASTER_ERLAUBT:
        raise LayoutFehler("raster: %s erwartet" % " oder ".join(str(r) for r in RASTER_ERLAUBT))
    return raster


def pruefe_felder(rects, raster=RASTER):
    """Prüfregeln für ein Layout. Rückgabe: bereinigte Liste von Tupeln. Wirft LayoutFehler."""
    _pruefe_raster(raster)
    m = min_seite(raster)
    if not isinstance(rects, (list, tuple)):
        raise LayoutFehler("Felder: Liste erwartet")
    if not 1 <= len(rects) <= MAX_SLOTS:
        raise LayoutFehler("1 bis %d Felder erlaubt (sind %d)" % (MAX_SLOTS, len(rects)))
    out = []
    for i, r in enumerate(rects):
        if not isinstance(r, (list, tuple)) or len(r) != 4 or not all(_ganz(v) for v in r):
            raise LayoutFehler("Feld %d: vier ganze Zahlen (x, y, Breite, Höhe) erwartet" % (i + 1))
        x, y, w, h = r
        if x < 0 or y < 0 or x + w > raster or y + h > raster:
            raise LayoutFehler("Feld %d liegt nicht im Raster %d × %d" % (i + 1, raster, raster))
        if w < m or h < m:
            raise LayoutFehler("Feld %d ist kleiner als %d × %d Einheiten" % (i + 1, m, m))
        for j, (ox, oy, ow, oh) in enumerate(out):
            if x < ox + ow and ox < x + w and y < oy + oh and oy < y + h:
                raise LayoutFehler("Feld %d überlappt Feld %d" % (i + 1, j + 1))
        out.append((x, y, w, h))
    return out


def pruefe_definition(obj):
    """Ein Layout aus einer Datei (layouts.json, Arbeitsraum): schlichte Liste von Feldern im Raster 12 (älteres
    Format) oder {"raster": 12|48, "felder": [...]}. Rückgabe: Definition. Wirft LayoutFehler."""
    if isinstance(obj, dict):
        if set(obj) != {"raster", "felder"}:
            raise LayoutFehler("genau die Schlüssel raster und felder erwartet")
        raster = _pruefe_raster(obj["raster"])
        return Definition(raster, pruefe_felder(obj["felder"], raster))
    return Definition(RASTER, pruefe_felder(obj))


def als_json(layout):
    """Gegenstück zu pruefe_definition: Raster 12 als schlichte Liste (so lesen es auch ältere Versionen)."""
    d = _definition(layout)
    rects = [list(r) for r in d.felder]
    return rects if d.raster == RASTER else {"raster": d.raster, "felder": rects}


def luecken(rects, raster=RASTER):
    """Zahl der Einheiten, die kein Feld abdeckt (Hinweis im Editor; erlaubt)."""
    return raster * raster - sum(w * h for _, _, w, h in rects)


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


def registrieren(name, rects, raster=RASTER):
    """Eigenes Layout anmelden (Aufrufer hält das Lock des Kerns)."""
    pruefe_name(name)
    rects = pruefe_felder(rects, raster)
    if name not in _eigene and len(_eigene) >= MAX_EIGENE:
        raise LayoutFehler("höchstens %d eigene Layouts" % MAX_EIGENE)
    _eigene[name] = Definition(raster, rects)


def entfernen(name):
    _eigene.pop(name, None)


def entwurf_setzen(rects, raster=FEIN):
    """Die Aufteilung, die gerade angepasst wird (Name ENTWURF). Setzt nur der Kern; nie gespeichert."""
    _entwuerfe[ENTWURF] = Definition(raster, pruefe_felder(rects, raster))


def entwurf_weg():
    _entwuerfe.pop(ENTWURF, None)


def verfeinern(rects, raster, ziel=FEIN):
    """Felder in ein feineres Raster umrechnen (ziel ist ein Vielfaches von raster)."""
    if ziel % raster:
        raise LayoutFehler("Raster %d lässt sich nicht in %d umrechnen" % (raster, ziel))
    k = ziel // raster
    return [tuple(v * k for v in r) for r in rects]


def kuerzen(rects, raster):
    """Gröbstes erlaubtes Raster, in dem die Felder genau liegen: (Raster, Felder). Liegt eine angepasste
    Aufteilung wieder auf dem 12er-Raster, bleibt sie im einfachen Format (Editor, ältere Versionen)."""
    for r in sorted(RASTER_ERLAUBT):
        if r <= raster and raster % r == 0:
            k = raster // r
            if all(v % k == 0 for f in rects for v in f):
                return r, [tuple(v // k for v in f) for f in rects]
    return raster, [tuple(f) for f in rects]


def bruchteile(layout):
    """Felder als Bruchteile [x0, y0, x1, y1] (für die Symbole der Leiste)."""
    d = _definition(layout)
    r = d.raster
    return [[x / r, y / r, (x + w) / r, (y + h) / r] for x, y, w, h in d.felder]


def _check_layout(layout):
    felder(layout)


def _check_area(area, raster=RASTER):
    x, y, w, h = area
    for v in (x, y, w, h):
        if not _ganz(v):
            raise ValueError("Fläche muss aus ganzen Zahlen bestehen")
    if w < raster or h < raster:
        raise ValueError("Fläche zu klein")


def slot_count(layout):
    return len(felder(layout))


def _passt(layout, flaeche, gap):
    """Bleibt in layout jedes Feld groß genug? Bis vier Felder immer; darüber mit flaeche (Punkte) nur, wenn jedes Feld
    mindestens MIN_FELD groß ist."""
    if flaeche is None or slot_count(layout) <= 4:
        return True
    return all(r.w >= MIN_FELD[0] and r.h >= MIN_FELD[1] for r in slot_rects(layout, flaeche, gap))


def groesser(layout, flaeche=None, gap=0):
    """Layout mit mindestens einem Feld mehr (GROESSER) oder None. Mit flaeche (Rechteck in Punkten) über vier Felder
    hinaus nur eines, in dem jedes Feld mindestens MIN_FELD groß bliebe; ist eine Stufe zu klein, die nächste (Achtel
    sind schmaler als Neuntel: auf 1280 Punkten Breite wird aus Sechsteln gleich Neuntel)."""
    neu = GROESSER.get(layout)
    while neu is not None:
        if slot_count(neu) <= slot_count(layout):
            raise AssertionError("GROESSER: %s -> %s hat nicht mehr Felder" % (layout, neu))
        if _passt(neu, flaeche, gap):
            return neu
        neu = GROESSER.get(neu)
    return None


def kleinstes(anzahl, flaeche=None, gap=0):
    """Kleinstes Layout der KETTE mit mindestens anzahl Feldern, über vier Felder nur mit Feldern ab MIN_FELD (wie
    groesser), oder None (mehr als neun Fenster, oder die Fläche ist für alle zu klein)."""
    for name in KETTE:
        if slot_count(name) >= anzahl and _passt(name, flaeche, gap):
            return name
    return None


def zusammengelegt(layout, frei):
    """Felder des Standard-Layouts `layout` (Raster 12) für `frei` Fenster weniger, als es Felder hat (22.12.): Die
    obersten frei + 1 Felder der linken Spalte werden eines, es steht vorn; die übrigen folgen in ihrer Reihenfolge.
    Rein, legt nichts an. None, wenn das nicht geht (nicht in ZUSAMMEN, frei kleiner 1, die linke Spalte zu kurz)."""
    if layout not in ZUSAMMEN or frei not in ZUSAMMEN[layout]:
        return None
    felder = STANDARD[layout]
    links = sorted((f for f in felder if f[0] == 0), key=lambda f: f[1])
    if len(links) < frei + 1:
        return None
    oben = links[:frei + 1]
    y = 0
    for f in oben:                      # lückenlos von oben, gleich breit
        if f[1] != y or f[2] != oben[0][2]:
            return None
        y += f[3]
    return [(0, 0, oben[0][2], y)] + [f for f in felder if f not in oben]


# Die zusammengelegten Fassungen legt das Modul beim Laden als eigene Ansichten an (_feste_anlegen, ganz unten), und
# ansichten_behalten vergisst sie nie: Sie sind feste Aufteilungen wie die Standard-Layouts, nur nicht in der Auswahl.
_zusammen_namen = {}              # (Layout der KETTE, frei) -> Name der Ansicht
_zusammen_felder = {}             # frozenset(Felder) -> (Layout der KETTE, frei)
_feste = set()                    # Namen, die ansichten_behalten nie vergisst


def zusammen_von(layout):
    """(Layout der KETTE, frei), wenn `layout` eine zusammengelegte Fassung ist (eine eigene Ansicht mit genau diesen
    Feldern, auch aus einer Arbeitsraum-Datei geladen, in anderer Reihenfolge), sonst None."""
    if not ist_ansicht(layout):
        return None
    d = _definition(layout)
    return _zusammen_felder.get(frozenset(d.felder)) if d.raster == RASTER else None


def zusammengelegte():
    """Namen der zusammengelegten Fassungen (fest, beim Laden angelegt), sortiert. Die Leiste nennt sie nach ihrer
    Feldzahl („5 Felder, links groß“), nicht „Eigene Ansicht“: Niemand hat sie selbst geteilt."""
    return sorted(_zusammen_namen.values())


def passend(anzahl, flaeche=None, gap=0):
    """Aufteilung für genau `anzahl` Fenster, ohne freies Feld (22.12., PLAN.md 3zk): das kleinste Layout der KETTE mit
    genug Feldern (kleinstes, über vier Felder nur mit Feldern ab MIN_FELD); hat es Felder zu viel, seine
    zusammengelegte Fassung (zusammengelegt), angelegt als eigene Ansicht. Ohne Fenster Voll (der leere Bildschirm mit
    seinem Plus). None bei mehr als neun Fenstern oder wenn die Fläche für alle zu klein ist."""
    if not _ganz(anzahl) or anzahl < 0:
        raise ValueError("Anzahl muss eine ganze Zahl >= 0 sein")
    if anzahl <= 1:
        return "full"
    neu = kleinstes(anzahl, flaeche, gap)
    if neu is None or slot_count(neu) == anzahl:
        return neu
    name = _zusammen_namen.get((neu, slot_count(neu) - anzahl))
    if name is None:
        raise AssertionError("ZUSAMMEN: %s für %d Fenster fehlt" % (neu, anzahl))
    return name


def kleiner(layout, anzahl, flaeche=None, gap=0):
    """Wohin die Aufteilung schrumpft, wenn auf ihr nur noch anzahl Fenster liegen (seit 22.12., PLAN.md 3zk, schon bei
    einem freien Feld; vom 21.12., 3zj, an erst bei zwei): die Aufteilung, die genau passt (passend), wenn sie weniger
    Felder hat – sonst, bei eigenen Layouts und wenn es nichts Kleineres gibt, None. Drittel und eigene Ansichten
    (Felder geteilt) werden dabei eine der KETTE."""
    n = slot_count(layout)
    if not 0 <= anzahl <= n - 1:
        return None
    if layout not in STANDARD and not ist_ansicht(layout):
        return None                     # eigenes Layout: bleibt, wie man es gemacht hat
    neu = passend(anzahl, flaeche, gap)
    if neu is None or slot_count(neu) >= n:
        return None
    return neu


def umziehen(alt, neu, belegt):
    """Wohin die Kacheln ziehen, wenn die Aufteilung von alt nach neu wechselt (Wachsen 11.12., Schrumpfen 21.12.):
    jede in ein eigenes Feld von neu, so dass die Felder zusammen ihre bisherigen am meisten überdecken; bei Gleichstand
    so, dass die Mittelpunkte zusammen am wenigsten wandern, dann die kleinsten Nummern in der Reihenfolge der alten
    Felder. Seit 22.12. als Ganzes gewählt, nicht mehr Kachel für Kachel: Geht ein Fenster zu, rückt nur eines nach
    (Sechstel, das obere mittlere zu: das untere linke wird hoch, das obere linke rückt in die Lücke), statt dass drei
    im Kreis ziehen. So bleiben Ecken und Ränder, wo sie waren, und das Neue kommt dazwischen (Spalten: links und rechts
    bleiben, das Neue kommt in die Mitte). Gerechnet in ganzen Einheiten des gemeinsamen Rasters, also genau.
    belegt: Felder von alt mit einer Kachel, jedes einmal. Rückgabe: {altes Feld: neues Feld}."""
    da, dn = _definition(alt), _definition(neu)
    if len(dn.felder) < len(belegt):
        raise ValueError("neu hat zu wenige Felder")
    alte = sorted(belegt)
    if len(set(alte)) != len(alte) or not all(_ganz(f) and 0 <= f < len(da.felder) for f in alte):
        raise ValueError("ungültige Felder: %r" % (belegt,))
    gemeinsam = da.raster * dn.raster // gcd(da.raster, dn.raster)
    ka, kn = gemeinsam // da.raster, gemeinsam // dn.raster
    werte = []                          # je altem Feld und neuem: (Überdeckung, Abstand² der Mittelpunkte, doppelt)
    for f in alte:
        x, y, w, h = (v * ka for v in da.felder[f])
        zeile = []
        for nx, ny, nw, nh in ((v * kn for v in g) for g in dn.felder):
            ueber = max(0, min(x + w, nx + nw) - max(x, nx)) * max(0, min(y + h, ny + nh) - max(y, ny))
            zeile.append((ueber, (2 * nx + nw - 2 * x - w) ** 2 + (2 * ny + nh - 2 * y - h) ** 2))
        werte.append(zeile)
    besetzt = {}

    def bestes(k, maske):
        """Bestes (−Überdeckung, Abstand, Ziele…) für die alten Felder ab k, wenn die Felder in maske vergeben sind."""
        if k == len(alte):
            return (0, 0)
        if (k, maske) not in besetzt:
            out = None
            for i, (ueber, abstand) in enumerate(werte[k]):
                if not maske >> i & 1:
                    rest = bestes(k + 1, maske | 1 << i)
                    kand = (rest[0] - ueber, rest[1] + abstand, i) + rest[2:]
                    if out is None or kand < out:
                        out = kand
            besetzt[(k, maske)] = out
        return besetzt[(k, maske)]
    return dict(zip(alte, bestes(0, 0)[2:]))


def _check_gap(gap, area, raster=RASTER):
    if not _ganz(gap) or gap < 0 or gap % 2:
        raise ValueError("Abstand muss eine gerade ganze Zahl >= 0 sein")
    need = raster + gap * (raster // min_seite(raster) + 1)  # jede Einheit mindestens 1 Pixel
    if area[2] < need or area[3] < need:
        raise ValueError("Abstand zu groß für die Fläche")


def _kante(a0, laenge, u, raster):
    """Pixel der Rasterlinie u: abgerundet, so teilen sich Nachbarn dieselbe Kante (keine Lücken)."""
    return a0 + int(F(u, raster) * laenge)  # int() rundet positive Brüche ab


def _innen(area, gap):
    g = gap // 2
    return area[0] + g, area[1] + g, area[2] - gap, area[3] - gap


def slot_rects(layout, area, gap=0):
    """Rechtecke aller Felder eines Layouts in der Fläche `area` (x, y, w, h).

    Kanten werden aus Einheiten/Raster mit Abrunden berechnet. Benachbarte Felder
    teilen sich dieselbe Kante, daher entstehen weder Lücken noch Überlappungen.
    gap (gerade): Abstand in Pixeln zwischen den Feldern und zum Rand. Dazu wird
    die Fläche um gap/2 verkleinert und danach jedes Feld um gap/2 – so sind
    äußere und innere Abstände gleich groß.
    """
    d = _definition(layout)
    return _px(d.raster, d.felder, area, gap)


def _px(raster, felder, area, gap):
    """Rechtecke von Feldern (Einheiten des Rasters) in Pixeln, wie slot_rects – auch für Felder ohne Namen."""
    _check_area(area, raster)
    _check_gap(gap, area, raster)
    g = gap // 2
    ax, ay, aw, ah = _innen(area, gap)
    out = []
    for x, y, w, h in felder:
        left, top = _kante(ax, aw, x, raster), _kante(ay, ah, y, raster)
        right, bottom = _kante(ax, aw, x + w, raster), _kante(ay, ah, y + h, raster)
        out.append(Rect(left + g, top + g, right - left - gap, bottom - top - gap))
    return out


# ---------------------------------------------------------------------------
# Popups: Teilbereich der eigenen Kachel (Erweiterung 2, Punkt 3; gebaut mit 3i S3 für den Dateidialog)
# ---------------------------------------------------------------------------
POPUP_ANTEIL = F(2, 5)      # das Popup bekommt 40 % der längeren Seite …
POPUP_MIN = (800, 380)      # … mindestens aber so viel (Breite, Höhe in Punkten). Der Dateidialog (GTK 3, deutsch)
                            # braucht zum Speichern 786 × 368, zum Öffnen 635 × 368 (englisch 607 × 362; 3i S3, Versuch 9
                            # am 9.12.). Kleiner zeichnet GTK ihn nicht, Sway schneidet ihn dann ab: Der Knopf
                            # „Speichern“ fehlte. Braucht ein Dialog mehr, merkt sich das der Kern (core.Dialog.mindest).
INHALT_MIN = F(1, 3)        # dem Inhalt bleibt mindestens ein Drittel der längeren Seite, sonst Reiter
WAHL_MIN = (320, 200)       # Dateiauswahl der Kacheln (K4): eine Seite des Daemons, die sich jeder Größe anpasst. Sie
                            # liegt genau auf dem Feld ihrer Kachel (popup_reiter), auch in einem Neuntel (bei
                            # 1280 × 800 rund 410 × 233); nur in noch kleineren Feldern wächst sie um dessen Mitte.
                            # Kein Teilbereich mit eigener Mindestgröße (Rückmeldung vom 11.12.).


def popup_teilung(rect, gap=0, mindest=POPUP_MIN):
    """Teilt die Fläche einer Kachel für ein Popup entlang der längeren Seite (gleich lange Seiten: nebeneinander).
    Der Inhalt bleibt vorn (links bzw. oben), das Popup bekommt 40 % der Seite, mindestens aber mindest (Breite,
    Höhe); dazwischen der Abstand gap wie zwischen Kacheln. Ergebnis (inhalt, popup) als Rect.

    Keine Teilung, (None, rect), wenn das Popup quer zur Teilung nicht genug Platz hätte oder dem Inhalt weniger als
    ein Drittel der Seite bliebe: Das Popup liegt dann auf der ganzen Fläche der Kachel (Reiter-Fallback); nichts
    überlagert sich teilweise."""
    x, y, w, h = rect
    quer = w >= h
    lang, breit = (w, h) if quer else (h, w)
    min_lang, min_breit = (mindest[0], mindest[1]) if quer else (mindest[1], mindest[0])
    rest = lang - gap
    pl = max(int(rest * POPUP_ANTEIL), min_lang)
    il = rest - pl
    if breit < min_breit or il < 1 or il < rest * INHALT_MIN:
        return None, Rect(x, y, w, h)
    if quer:
        return Rect(x, y, il, h), Rect(x + il + gap, y, pl, h)
    return Rect(x, y, w, il), Rect(x, y + il + gap, w, pl)


def popup_reiter(rect, bereich, mindest=POPUP_MIN, gap=0):
    """Reiter-Fallback: das Popup liegt auf der Fläche der Kachel. Ist sie kleiner als mindest, wächst es um ihre Mitte
    (sonst klemmte Sway den Dialog auf seine kleinste Größe und er ragte nur auf einer Seite hinaus) und bleibt in
    bereich (Fläche der Ausgabe ohne Leiste), mit dem Abstand gap zum Rand wie die Kacheln, wenn der Platz dafür reicht."""
    x, y, w, h = rect
    bx, by, bw, bh = bereich
    if bw - 2 * gap >= mindest[0] and bh - 2 * gap >= mindest[1]:
        bx, by, bw, bh = bx + gap, by + gap, bw - 2 * gap, bh - 2 * gap
    nw, nh = min(max(w, mindest[0]), bw), min(max(h, mindest[1]), bh)
    nx = min(max(x - (nw - w) // 2, bx), bx + bw - nw)
    ny = min(max(y - (nh - h) // 2, by), by + bh - nh)
    return Rect(nx, ny, nw, nh)


POPUP_MITTE = (1000, 700)   # Popup ohne Kachel (keine gewählt): so groß, mittig


def popup_mitte(bereich, groesse=POPUP_MITTE, mindest=(0, 0)):
    """Popup ohne eigene Kachel: mittig in bereich, so groß wie groesse, mindestens mindest, höchstens bereich."""
    bx, by, bw, bh = bereich
    w, h = min(max(groesse[0], mindest[0]), bw), min(max(groesse[1], mindest[1]), bh)
    return Rect(bx + (bw - w) // 2, by + (bh - h) // 2, w, h)


# ---------------------------------------------------------------------------
# Teilungen: Grenzen zwischen Feldern verschieben (Aufteilung anpassen, Schritt 9)
# ---------------------------------------------------------------------------
def _spannen(f, achse):
    """(a0, a1, b0, b1): Ausdehnung quer zur Linie (a) und entlang der Linie (b)."""
    x, y, w, h = f
    return (x, x + w, y, y + h) if achse == "x" else (y, y + h, x, x + w)


def teilungen(rects, raster=RASTER):
    """Grenzen zwischen Feldern, die sich per Ziehen verschieben lassen (reine Ableitung aus den Feldern).

    Auf jeder inneren Linie x = c (bzw. y = c) zählen die Abschnitte, an denen Felder anliegen (vorne endet
    ein Feld bei c, hinten beginnt eines). Benachbarte Abschnitte bilden eine Teilung, wenn ein anliegendes Feld
    über die Stelle zwischen ihnen hinwegreicht – sie können sich nur zusammen bewegen. Endet dort alles, sind
    es zwei Teilungen: Viertel haben oben und unten je eine senkrechte, links und rechts je eine waagrechte.
    Reihenfolge: senkrechte vor waagrechten, dann nach Lage. Rückgabe: [Teilung].
    """
    out = []
    for achse in ("x", "y"):
        linien = sorted({c for f in rects for c in _spannen(f, achse)[:2] if 0 < c < raster})
        for c in linien:
            anliegend = []          # (b0, b1, Index, vorne?)
            for i, f in enumerate(rects):
                a0, a1, b0, b1 = _spannen(f, achse)
                if a1 == c:
                    anliegend.append((b0, b1, i, True))
                elif a0 == c:
                    anliegend.append((b0, b1, i, False))
            punkte = sorted({p for b0, b1, _i, _v in anliegend for p in (b0, b1)})
            gruppen, offen = [], None
            for p0, p1 in zip(punkte, punkte[1:]):
                if not any(b0 <= p0 and p1 <= b1 for b0, b1, _i, _v in anliegend):
                    offen = None                      # hier liegt nichts an: Teilung endet
                    continue
                if offen is not None and any(b0 < p0 < b1 for b0, b1, _i, _v in anliegend):
                    offen[1] = p1                     # ein Feld reicht über p0: gehört dazu
                else:
                    offen = [p0, p1]
                    gruppen.append(offen)
            for von, bis in gruppen:
                dabei = [(i, v) for b0, b1, i, v in anliegend if b0 < bis and b1 > von]
                out.append(Teilung(achse, c, von, bis, sorted(i for i, v in dabei if v),
                                   sorted(i for i, v in dabei if not v)))
    return out


def _versetzt(rects, t, pos):
    """Felder, wenn Teilung t auf Lage pos liegt (ohne Prüfung)."""
    d = pos - t.pos
    out = list(rects)
    for i in t.vorne:
        x, y, w, h = rects[i]
        out[i] = (x, y, w + d, h) if t.achse == "x" else (x, y, w, h + d)
    for i in t.hinten:
        x, y, w, h = rects[i]
        out[i] = (x + d, y, w - d, h) if t.achse == "x" else (x, y + d, w, h - d)
    return out


def _gueltig(rects, raster):
    try:
        pruefe_felder(rects, raster)
    except LayoutFehler:
        return False
    return True


def spielraum(rects, raster, t):
    """(kleinste, größte) Lage, auf die sich Teilung t schieben lässt; jede Lage dazwischen ist gültig
    (Mindestgröße, Raster, keine Überlappung – wer weiter schiebt, verletzt sie nur mehr)."""
    lo = hi = t.pos
    while _gueltig(_versetzt(rects, t, lo - 1), raster):
        lo -= 1
    while _gueltig(_versetzt(rects, t, hi + 1), raster):
        hi += 1
    return lo, hi


def verschiebe(rects, raster, nr, pos):
    """Teilung nr (Index in teilungen()) auf Lage pos schieben, begrenzt auf ihren Spielraum.
    Rückgabe: (neue Felder, tatsächliche Lage). Wirft LayoutFehler bei unbekannter Teilung."""
    ts = teilungen(rects, raster)
    if not _ganz(nr) or not 0 <= nr < len(ts):
        raise LayoutFehler("Teilung %r gibt es nicht (%d vorhanden)" % (nr, len(ts)))
    if not _ganz(pos):
        raise LayoutFehler("Lage muss eine ganze Zahl sein")
    t = ts[nr]
    lo, hi = spielraum(rects, raster, t)
    pos = max(lo, min(hi, pos))
    return pruefe_felder(_versetzt(rects, t, pos), raster), pos


def griffe(layout, area, gap=0):
    """Griffe zum Ziehen in Pixeln (Fläche und Abstand wie slot_rects). Rückgabe: [Griff]."""
    d = _definition(layout)
    _check_area(area, d.raster)
    _check_gap(gap, area, d.raster)
    g = gap // 2
    ax, ay, aw, ah = _innen(area, gap)
    out = []
    for nr, t in enumerate(teilungen(d.felder, d.raster)):
        (q0, ql), (l0, ll) = ((ax, aw), (ay, ah)) if t.achse == "x" else ((ay, ah), (ax, aw))
        lo, hi = spielraum(d.felder, d.raster, t)
        out.append(Griff(nr, t.achse, _kante(q0, ql, t.pos, d.raster),
                         _kante(l0, ll, t.von, d.raster) + g, _kante(l0, ll, t.bis, d.raster) - g,
                         [[u, _kante(q0, ql, u, d.raster)] for u in range(lo, hi + 1)]))
    return out


def nachbar(layout, feld, richtung):
    """Feld direkt über ("oben") bzw. unter ("unten") Feld `feld` eines bekannten Layouts (Strg+Alt+↑/↓, 10.12.,
    PLAN.md 3t): das nächste in dieser Richtung, das sich waagrecht mit ihm überschneidet; bei mehreren das mit der
    größten Überschneidung, dann das linke. None, wenn es keins gibt (etwa in Hälften oder Spalten)."""
    if richtung not in ("oben", "unten"):
        raise ValueError("Richtung muss oben oder unten sein")
    rects = felder(layout)
    if not _ganz(feld) or not 0 <= feld < len(rects):
        raise ValueError("Feld außerhalb")
    x, y, w, h = rects[feld]
    best = None
    for i, (gx, gy, gw, gh) in enumerate(rects):
        ueber = min(x + w, gx + gw) - max(x, gx)
        if i == feld or ueber <= 0:
            continue
        if richtung == "unten" and gy >= y + h:
            abstand = gy - (y + h)
        elif richtung == "oben" and gy + gh <= y:
            abstand = y - (gy + gh)
        else:
            continue
        key = (abstand, -ueber, gx)
        if best is None or key < best[0]:
            best = (key, i)
    return None if best is None else best[1]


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


def _einzeln(eintraege, n):
    """Passen alle Kacheln auf einen Desktop mit n Feldern und hat jede ein eigenes gültiges Feld? Dann zählt das Feld,
    sonst nur die Reihenfolge (anordnen, felder_vorschau)."""
    felder = [p for _k, p in eintraege]
    return len(eintraege) <= n and len(set(felder)) == len(felder) and all(
        isinstance(p, int) and not isinstance(p, bool) and 0 <= p < n for p in felder)


def felder_vorschau(layout, eintraege, fokus=None):
    """Welche Kachel in welchem Feld läge, wenn die Ausgabe `layout` bekäme (Vorschau in den Symbolen der Leiste,
    7.12.). Dieselben Regeln wie anordnen(): eintraege [(kennung, position)] in Reihenfolge.

    Gezeigt wird der Desktop, der nach dem Wechsel zu sehen wäre: der mit der aktiven Kachel `fokus` (set_layout hält
    ihn sichtbar). Liegt sie auf einem Rest-Desktop in der Einzelansicht oder gibt es keine, der erste.
    Rückgabe: [kennung oder None] je Feld des Layouts (None = frei).
    """
    n = slot_count(layout)
    teile = seiten(layout, len(eintraege))
    positionen = teile[0][1]
    for lay, pos in teile:
        if lay == layout and any(eintraege[i][0] == fokus for i in pos):
            positionen = pos
            break
    einzeln = _einzeln(eintraege, n)
    out = [None] * n
    for feld, i in enumerate(positionen):
        out[eintraege[i][1] if einzeln else feld] = eintraege[i][0]
    return out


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
    einzeln = _einzeln(eintraege, n)
    for si, (lay, positionen) in enumerate(teile):
        rects = slot_rects(lay, area, gap)
        for feld, i in enumerate(positionen):
            f = eintraege[i][1] if einzeln else feld
            out[eintraege[i][0]] = Platz(rects[f], f, si == seite, si)
    return out, teile, seite


# Kennung des kommenden Fensters in der Vorschau zu „+“ (naechstes); keine Kachel heißt so („~“ gibt es in Kennungen
# nicht).
NEU = "~neu"


def ordnen(layout, eintraege):
    """Gültige Positionen, rein (wie core._ordnen): eintraege [(kennung, position)] in Reihenfolge. Passen alle auf einen
    Desktop, ist die Position das Feld: belegte Felder bleiben, neue oder doppelte Einträge (etwa Position None)
    bekommen der Reihe nach die freien Felder. Sonst lückenlos 0..n-1 in der bisherigen Reihenfolge."""
    n = slot_count(layout)
    if len(eintraege) > n:
        return [(k, i) for i, (k, _p) in enumerate(eintraege)]
    belegt, feld, rest = set(), {}, []
    for i, (_k, p) in enumerate(eintraege):
        if _ganz(p) and 0 <= p < n and p not in belegt:
            belegt.add(p)
            feld[i] = p
        else:
            rest.append(i)
    for i, f in zip(rest, [f for f in range(n) if f not in belegt]):
        feld[i] = f
    return [(k, feld[i]) for i, (k, _p) in enumerate(eintraege)]


def gewachsen(layout, eintraege, flaeche=None, gap=0):
    """Ein Feld mehr für ein weiteres Fenster (Kern: _wachsen; Vorschau: naechstes). Nur, wenn kein Feld frei ist und
    alle auf einen Desktop passen: Standard-Layouts und zusammengelegte Fassungen bekommen die Aufteilung, die für ein
    Fenster mehr genau passt (passend, 22.12.; mit flaeche über vier Felder nur mit Feldern ab MIN_FELD), wenn sie mehr
    Felder hat. Die Einträge ziehen dabei um (umziehen). eintraege: [(kennung, position)] wie bei anordnen.
    Rückgabe: (Layout, Einträge) danach – oder None, wenn es nicht wächst."""
    eintraege = ordnen(layout, list(eintraege))
    if len(eintraege) != slot_count(layout):
        return None
    if ist_ansicht(layout) and zusammen_von(layout) is None:
        # Eigene Ansicht (12.12.): Das größte Feld wird geteilt, die Felder behalten ihre Lage (teilen).
        t = groesser_geteilt(layout, flaeche, gap) if flaeche is not None else None
        if t is None:
            return None
        neu, nummern, _feld = t
        return neu, [(k, nummern[p]) for k, p in eintraege]
    if layout not in STANDARD and zusammen_von(layout) is None:
        return None                     # eigenes Layout: das Neue kommt auf einen weiteren Desktop
    neu = passend(len(eintraege) + 1, flaeche, gap)
    if neu is None or slot_count(neu) <= slot_count(layout):
        return None
    felder = umziehen(layout, neu, [p for _k, p in eintraege])
    return neu, [(k, felder[p]) for k, p in eintraege]


def geschrumpft(layout, eintraege, flaeche=None, gap=0):
    """Ein Fenster ist zu (Kern: _schrumpfen; 21.12., PLAN.md 3zj; seit 22.12. schon bei einem freien Feld): Passen
    alle auf einen Desktop und bleibt ein Feld frei, wird die Aufteilung kleiner (kleiner: die, die genau passt), und
    die Einträge ziehen um wie beim Wachsen (umziehen).
    eintraege: [(kennung, position)] wie bei anordnen. Rückgabe: (Layout, Einträge) danach – oder None, wenn sie
    bleibt."""
    eintraege = ordnen(layout, list(eintraege))
    neu = kleiner(layout, len(eintraege), flaeche, gap)
    if neu is None:
        return None
    felder = umziehen(layout, neu, [p for _k, p in eintraege])
    return neu, [(k, felder[p]) for k, p in eintraege]


def naechstes(layout, eintraege, wachsen=True, flaeche=None, gap=0):
    """Wohin ein weiteres Fenster käme (Vorschau zu „+“ in der Leiste, 10.12.; PLAN.md 3p). Dieselben Regeln wie der
    Kern (core.neues_fenster, _feld_aus_suche, _wachsen, open_tile): Das Neue kommt ins erste freie Feld. Ist keins
    frei und passen alle auf einen Desktop, bekommt die Aufteilung mehr Felder (gewachsen: die Fenster ziehen um, in
    einer eigenen Ansicht wird das größte Feld geteilt), und das Neue kommt ins erste freie – nicht, wenn wachsen falsch
    ist (die Aufteilung wird gerade angepasst). Sonst kommt es hinten an: auf einen weiteren Desktop (seiten). Nie über
    ein anderes Fenster.
    eintraege: [(kennung, position)] in Reihenfolge wie bei anordnen. Rückgabe: (Layout danach, Einträge danach mit
    NEU als letztem) – mit anordnen ergibt das Feld, Rechteck und Desktop des Neuen."""
    eintraege = ordnen(layout, list(eintraege))
    g = gewachsen(layout, eintraege, flaeche, gap) if wachsen else None
    if g is not None:
        layout, eintraege = g
    return layout, ordnen(layout, eintraege + [(NEU, None)])


# ---------------------------------------------------------------------------
# Felder teilen (12.12., PLAN.md 3z): „+“ aus der Leiste auf ein Fenster ziehen
# ---------------------------------------------------------------------------
KANTEN = ("links", "rechts", "oben", "unten")
ANSICHT = "~"            # Anfang der internen Namen eigener Ansichten ("~" gibt es in Namen eigener Layouts nicht)
# In Arbeitsraum-Dateien (auch zuletzt.json) steht eine eigene Ansicht unter einem dieser Namen mit ihren Feldern
# unter "layouts", wie ein eigenes Layout: So lesen auch ältere Versionen die Datei (als eigenes Layout).
_DATEI_ANSICHT = re.compile(r"^Ansicht-[1-9][0-9]?$")


def ansicht_in_datei(name):
    """Steht dieser Name in einer Arbeitsraum-Datei für eine eigene Ansicht (nicht für ein eigenes Layout)?"""
    return isinstance(name, str) and bool(_DATEI_ANSICHT.match(name))


def datei_name(i):
    """Name der i-ten eigenen Ansicht (ab 0) in einer Arbeitsraum-Datei."""
    return "Ansicht-%d" % (i + 1)


def ist_ansicht(layout):
    """Eigene Ansicht (durch Teilen entstanden, ohne Namen)?"""
    return isinstance(layout, str) and layout in _ansichten


def gilt(layout):
    """Kann der Kern diese Aufteilung zeigen? Standard, eigenes Layout oder eigene Ansicht (nicht der Entwurf: den setzt
    nur das Anpassen)."""
    return bekannt(layout) or ist_ansicht(layout)


def ansicht(raster, felder, standard=True):
    """Name der Aufteilung mit diesen Feldern und die Nummer jedes Feldes darin. Gleicht sie einem Standard-Layout (etwa
    Voll, rechts geteilt = Hälften), ist es dieses, die Felder in dessen Reihenfolge (nicht mit standard=False: ein
    geladener Arbeitsraum nennt seine Kacheln nach den Feldern, wie sie dort stehen). Sonst eine eigene Ansicht: Name
    aus Raster und Feldern (gleiche Felder, gleicher Name), angelegt, wenn sie neu ist. Prüft die Felder (LayoutFehler).
    Rückgabe: (Name, [Feld im Ergebnis je Feld der Eingabe])."""
    raster, felder = kuerzen(pruefe_felder(felder, raster), raster)
    if standard and raster == RASTER:
        menge = set(felder)
        for name in LAYOUT_NAMES:
            s = STANDARD[name]
            if len(s) == len(felder) and set(s) == menge:
                return name, [s.index(f) for f in felder]
    name = ANSICHT + "%d:%s" % (raster, ";".join(",".join(str(v) for v in f) for f in felder))
    _ansichten[name] = Definition(raster, felder)
    return name, list(range(len(felder)))


def ansichten():
    """Namen aller eigenen Ansichten, die das Modul kennt."""
    return list(_ansichten)


def ansichten_behalten(namen):
    """Eigene Ansichten vergessen, die keiner mehr braucht (der Kern nennt die, die er noch braucht). Die
    zusammengelegten Fassungen (passend) bleiben immer."""
    for n in [n for n in list(_ansichten) if n not in namen and n not in _feste]:
        _ansichten.pop(n, None)


def _halbiert(f, kante):
    """(altes Feld, neues Feld): f (x, y, w, h) an kante halbiert. Das Neue liegt an der Kante, bei ungerader Seite ist
    es die kleinere Hälfte."""
    x, y, w, h = f
    if kante in ("links", "rechts"):
        n = w // 2
        if kante == "rechts":
            return (x, y, w - n, h), (x + w - n, y, n, h)
        return (x + n, y, w - n, h), (x, y, n, h)
    n = h // 2
    if kante == "unten":
        return (x, y, w, h - n), (x, y + h - n, w, n)
    return (x, y + n, w, h - n), (x, y, w, n)


def geteilt(layout, feld, kante, flaeche=None, gap=0):
    """Felder, wenn Feld `feld` des Layouts an `kante` geteilt wird (rein, legt nichts an): Das alte Feld behält die
    Hälfte von der Kante weg, das neue (halb so groß, an der Kante) kommt ans Ende. Im feinen Raster, damit auch ungerade
    Felder des 12er-Rasters halbiert werden können. Rückgabe: (FEIN, Felder) oder None, wenn es nicht geht: schon
    MAX_SLOTS Felder, eine Hälfte unter der Mindestgröße des Rasters (1/6 der Fläche) oder – mit flaeche (Rechteck in
    Punkten, wie slot_rects) – unter MIN_FELD, wie beim Wachsen über vier Felder."""
    if kante not in KANTEN:
        raise ValueError("Kante muss eine von %s sein" % ", ".join(KANTEN))
    d = _definition(layout)
    if not _ganz(feld) or not 0 <= feld < len(d.felder):
        raise ValueError("Feld außerhalb")
    if len(d.felder) >= MAX_SLOTS:
        return None
    rects = verfeinern(d.felder, d.raster)
    rects[feld], neu = _halbiert(rects[feld], kante)
    rects.append(neu)
    if not _gueltig(rects, FEIN):
        return None
    if flaeche is not None:
        px = _px(FEIN, rects, flaeche, gap)
        if any(r.w < MIN_FELD[0] or r.h < MIN_FELD[1] for r in (px[feld], px[-1])):
            return None
    return FEIN, rects


def teilen(layout, feld, kante, flaeche=None, gap=0):
    """Teilt Feld `feld` an `kante` (geteilt) und legt die Aufteilung an (ansicht). Rückgabe: (Name, {altes Feld: Feld
    danach}, Feld des Neuen) oder None, wenn es nicht geht."""
    g = geteilt(layout, feld, kante, flaeche, gap)
    if g is None:
        return None
    name, nummern = ansicht(*g)
    return name, dict(enumerate(nummern[:-1])), nummern[-1]


def kante_bei(rect, px, py, kanten=KANTEN):
    """Kante von rect (x, y, w, h), der der Punkt (px, py) am nächsten liegt, unter den erlaubten kanten. Abstände im
    Verhältnis zu Breite bzw. Höhe: Das Rechteck zerfällt entlang seiner Diagonalen in vier Dreiecke, je Kante eins;
    fehlt eine Kante, teilen sich die übrigen ihr Dreieck. Gleichstand: in der Reihenfolge von KANTEN. None ohne Kante."""
    x, y, w, h = rect
    abstand = {"links": (px - x) / max(1, w), "rechts": (x + w - px) / max(1, w),
               "oben": (py - y) / max(1, h), "unten": (y + h - py) / max(1, h)}
    erlaubt = [k for k in KANTEN if k in kanten]
    return min(erlaubt, key=lambda k: abstand[k]) if erlaubt else None


def teil_ziel(layout, feld, px, py, flaeche, gap=0):
    """„+“ aus der Leiste über Feld `feld` am Punkt (px, py) (Punkte wie slot_rects): (Kante, Rechteck des neuen Feldes
    in Punkten) an der nächsten Kante, an der sich das Feld teilen lässt (geteilt mit Fläche, also auch MIN_FELD), oder
    None, wenn es an keiner geht."""
    erlaubt = {}
    for k in KANTEN:
        g = geteilt(layout, feld, k, flaeche, gap)
        if g is not None:
            erlaubt[k] = _px(g[0], g[1], flaeche, gap)[-1]
    kante = kante_bei(tuple(slot_rects(layout, flaeche, gap)[feld]), px, py, erlaubt)
    return None if kante is None else (kante, erlaubt[kante])


def groesser_geteilt(layout, flaeche, gap=0):
    """Ein Feld mehr in einer eigenen Ansicht („+“ ohne freies Feld, 12.12.): Das größte Feld (Fläche in Punkten; bei
    Gleichstand das erste) wird an seiner längeren Seite geteilt, das Neue kommt rechts bzw. unten hin; geht das nicht,
    an der anderen Seite, sonst beim nächstgrößeren Feld. Rückgabe wie teilen() oder None."""
    rects = slot_rects(layout, flaeche, gap)
    for i in sorted(range(len(rects)), key=lambda j: (-(rects[j].w * rects[j].h), j)):
        r = rects[i]
        for kante in (("rechts", "unten") if r.w >= r.h else ("unten", "rechts")):
            t = teilen(layout, i, kante, flaeche, gap)
            if t is not None:
                return t
    return None


def _feste_anlegen():
    for name, freie in ZUSAMMEN.items():
        for frei in freie:
            felder = zusammengelegt(name, frei)
            n = ansicht(RASTER, felder)[0]
            _zusammen_namen[(name, frei)] = n
            _zusammen_felder[frozenset(felder)] = (name, frei)
            _feste.add(n)


_feste_anlegen()
