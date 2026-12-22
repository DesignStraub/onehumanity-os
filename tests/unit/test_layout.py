import itertools
import random
import unittest

from onehumanity_os import layout as L
from onehumanity_os.layout import Rect

AREAS = [
    Rect(0, 0, 1280, 800),
    Rect(0, 36, 1280, 764),     # Fläche unter der Shell-Leiste
    Rect(1280, 36, 1920, 1044), # zweite Ausgabe rechts daneben
    Rect(0, 0, 1279, 799),      # ungerade Größen
    Rect(7, 3, 1001, 997),
    Rect(0, 0, 12, 12),         # kleinste erlaubte Fläche (Raster 12)
]


def overlap(a, b):
    return a.x < b.x + b.w and b.x < a.x + a.w and a.y < b.y + b.h and b.y < a.y + a.h


class SlotRects(unittest.TestCase):
    def test_slot_counts(self):
        self.assertEqual(
            {n: L.slot_count(n) for n in L.LAYOUT_NAMES},
            {"full": 1, "halves": 2, "thirds": 2, "columns": 3, "quarters": 4, "sixths": 6, "eighths": 8, "ninths": 9},
        )

    def test_cover_without_overlap(self):
        for name in L.LAYOUT_NAMES:
            for area in AREAS:
                with self.subTest(layout=name, area=area):
                    rects = L.slot_rects(name, area)
                    for r in rects:
                        self.assertGreater(r.w, 0)
                        self.assertGreater(r.h, 0)
                        self.assertGreaterEqual(r.x, area.x)
                        self.assertGreaterEqual(r.y, area.y)
                        self.assertLessEqual(r.x + r.w, area.x + area.w)
                        self.assertLessEqual(r.y + r.h, area.y + area.h)
                    for a, b in itertools.combinations(rects, 2):
                        self.assertFalse(overlap(a, b), (a, b))
                    self.assertEqual(sum(r.w * r.h for r in rects), area.w * area.h)

    def test_integer_pixels(self):
        for name in L.LAYOUT_NAMES:
            for r in L.slot_rects(name, Rect(0, 0, 1279, 799)):
                self.assertTrue(all(isinstance(v, int) for v in r))

    def test_full(self):
        self.assertEqual(L.slot_rects("full", Rect(0, 36, 1280, 764)), [Rect(0, 36, 1280, 764)])

    def test_halves(self):
        self.assertEqual(
            L.slot_rects("halves", Rect(0, 0, 1280, 800)),
            [Rect(0, 0, 640, 800), Rect(640, 0, 640, 800)],
        )

    def test_thirds_is_one_third_plus_two_thirds(self):
        self.assertEqual(
            L.slot_rects("thirds", Rect(0, 0, 1200, 800)),
            [Rect(0, 0, 400, 800), Rect(400, 0, 800, 800)],
        )

    def test_columns(self):
        self.assertEqual(
            L.slot_rects("columns", Rect(0, 0, 1280, 800)),
            [Rect(0, 0, 426, 800), Rect(426, 0, 427, 800), Rect(853, 0, 427, 800)],
        )

    def test_quarters_order(self):
        self.assertEqual(
            L.slot_rects("quarters", Rect(1280, 0, 1280, 800)),
            [Rect(1280, 0, 640, 400), Rect(1920, 0, 640, 400),
             Rect(1280, 400, 640, 400), Rect(1920, 400, 640, 400)],
        )

    def test_invalid(self):
        with self.assertRaises(ValueError):
            L.slot_rects("triangle", Rect(0, 0, 100, 100))
        with self.assertRaises(ValueError):
            L.slot_rects("full", Rect(0, 0, 0, 100))
        with self.assertRaises(ValueError):
            L.slot_rects("full", Rect(0, 0, 100.5, 100))
        with self.assertRaises(ValueError):
            L.slot_rects("full", Rect(0, 0, True, 100))


class PopupTeilung(unittest.TestCase):
    """Erweiterung 2, Punkt 3 (gebaut mit 3i S3): Popup 40 % entlang der längeren Seite, mindestens so groß, wie es
    braucht; Reiter, wenn es quer nicht passt oder dem Inhalt weniger als ein Drittel bliebe."""

    def test_quer_nebeneinander(self):
        inhalt, popup = L.popup_teilung((0, 0, 1600, 900), mindest=(1, 1))
        self.assertEqual(inhalt, L.Rect(0, 0, 960, 900))
        self.assertEqual(popup, L.Rect(960, 0, 640, 900))

    def test_hoch_untereinander(self):
        inhalt, popup = L.popup_teilung((100, 40, 800, 1000), mindest=(1, 1))
        self.assertEqual(inhalt, L.Rect(100, 40, 800, 600))
        self.assertEqual(popup, L.Rect(100, 640, 800, 400))

    def test_quadrat_nebeneinander(self):
        inhalt, popup = L.popup_teilung((0, 0, 1000, 1000), mindest=(1, 1))
        self.assertEqual((inhalt.w, popup.w, popup.x), (600, 400, 600))

    def test_abstand_wie_zwischen_kacheln(self):
        for rect in ((10, 20, 1601, 900), (0, 0, 700, 1333), (5, 5, 1919, 1080)):
            for gap in (0, 4, 12):
                inhalt, popup = L.popup_teilung(rect, gap=gap, mindest=(1, 1))
                x, y, w, h = rect
                if w >= h:
                    self.assertEqual(popup.x - (inhalt.x + inhalt.w), gap)
                    self.assertEqual(inhalt.w + gap + popup.w, w)
                    self.assertEqual((inhalt.y, inhalt.h, popup.y, popup.h), (y, h, y, h))
                else:
                    self.assertEqual(popup.y - (inhalt.y + inhalt.h), gap)
                    self.assertEqual(inhalt.h + gap + popup.h, h)
                self.assertGreaterEqual(inhalt.w * inhalt.h, popup.w * popup.h)   # der Inhalt behält mehr

    def test_mindestens_was_das_popup_braucht(self):
        # 40 % wären 400, das Popup braucht 480: der Inhalt gibt ab, behält aber mehr als ein Drittel
        self.assertEqual(L.popup_teilung((0, 0, 1000, 700), mindest=(480, 360)),
                         (L.Rect(0, 0, 520, 700), L.Rect(520, 0, 480, 700)))
        inhalt, popup = L.popup_teilung((0, 0, 1200, 700), mindest=(480, 360))
        self.assertEqual(popup, L.Rect(720, 0, 480, 700))       # 40 % = genau die Mindestbreite
        # untereinander: die Mindesthöhe zählt entlang der Teilung
        self.assertEqual(L.popup_teilung((0, 0, 700, 1000), mindest=(600, 500))[1], L.Rect(0, 500, 700, 500))

    def test_zu_klein_reiter(self):
        # quer zur Teilung zu schmal
        self.assertEqual(L.popup_teilung((0, 0, 1200, 300), mindest=(480, 360)), (None, L.Rect(0, 0, 1200, 300)))
        self.assertEqual(L.popup_teilung((0, 0, 600, 775), mindest=(608, 368)), (None, L.Rect(0, 0, 600, 775)))
        # dem Inhalt bliebe weniger als ein Drittel
        self.assertEqual(L.popup_teilung((0, 0, 800, 700), mindest=(608, 368)), (None, L.Rect(0, 0, 800, 700)))
        self.assertIsNone(L.popup_teilung((0, 0, 640, 387))[0])
        # genau ein Drittel reicht
        self.assertEqual(L.popup_teilung((0, 0, 900, 500), mindest=(600, 368))[0], L.Rect(0, 0, 300, 500))

    def test_standard_mindestgroesse(self):
        """800 × 380: Der deutsche Dialog zum Speichern braucht 786 × 368 (Versuch 9, 9.12.)."""
        # 1920 × 1080 abzüglich Leiste: ganz und als Hälfte (dann untereinander) geteilt; das Viertel ist zu schmal
        self.assertEqual(L.popup_teilung((0, 0, 1920, 1028))[1], L.Rect(1120, 0, 800, 1028))
        self.assertEqual(L.popup_teilung((0, 0, 960, 1028))[1], L.Rect(0, 617, 960, 411))
        self.assertIsNone(L.popup_teilung((0, 0, 960, 514))[0])
        # 1280 × 800 (VM, Abstand 12): ganz geteilt (Dialog 800 statt 497 breit); die Hälfte ist zu schmal
        self.assertEqual(L.popup_teilung((12, 12, 1256, 724), gap=12),
                         (L.Rect(12, 12, 444, 724), L.Rect(468, 12, 800, 724)))
        self.assertIsNone(L.popup_teilung((12, 12, 622, 724), gap=12)[0])
        for rect in ((0, 0, 1920, 1028), (0, 0, 960, 1028), (0, 0, 1280, 752)):
            popup = L.popup_teilung(rect)[1]
            self.assertTrue(popup.w >= 786 and popup.h >= 368, rect)


class PopupReiter(unittest.TestCase):
    KLEIN = (608, 368)          # ein kleiner Dialog (wie der englische zum Öffnen)

    def test_kachel_gross_genug(self):
        self.assertEqual(L.popup_reiter((0, 0, 900, 400), (0, 0, 1280, 748)), L.Rect(0, 0, 900, 400))

    def test_waechst_um_die_mitte(self):
        # Drittel von 1280: 427 breit, der Dialog braucht 608
        self.assertEqual(L.popup_reiter((426, 0, 427, 748), (0, 0, 1280, 748), self.KLEIN),
                         L.Rect(336, 0, 608, 748))   # 426 - (608 - 427) // 2
        # Standard 800 × 380 (deutsch): 426 - (800 - 427) // 2
        self.assertEqual(L.popup_reiter((426, 0, 427, 748), (0, 0, 1280, 748)), L.Rect(240, 0, 800, 748))
        # Hälfte der VM (1280 × 800, Abstand 12): an den linken Rand geschoben
        self.assertEqual(L.popup_reiter((12, 12, 622, 724), (0, 0, 1280, 748)), L.Rect(0, 12, 800, 724))

    def test_bleibt_auf_der_ausgabe(self):
        self.assertEqual(L.popup_reiter((0, 0, 426, 748), (0, 0, 1280, 748), self.KLEIN), L.Rect(0, 0, 608, 748))
        self.assertEqual(L.popup_reiter((853, 400, 427, 300), (0, 0, 1280, 748), self.KLEIN),
                         L.Rect(672, 366, 608, 368))
        self.assertEqual(L.popup_reiter((853, 400, 427, 300), (0, 0, 1280, 748)), L.Rect(480, 360, 800, 380))
        self.assertEqual(L.popup_reiter((1280, 0, 426, 748), (1280, 0, 1280, 748)), L.Rect(1280, 0, 800, 748))
        # kleiner Bildschirm: nie größer als die Fläche
        self.assertEqual(L.popup_reiter((0, 0, 300, 200), (0, 0, 500, 300)), L.Rect(0, 0, 500, 300))

    def test_abstand_zum_rand(self):
        # Hälfte der VM (1280 × 800, Abstand 12): Der Dialog hält 12 zum Rand wie die Kacheln (VM-Test am 9.12.)
        self.assertEqual(L.popup_reiter((12, 12, 622, 724), (0, 0, 1280, 748), gap=12), L.Rect(12, 12, 800, 724))
        self.assertEqual(L.popup_reiter((646, 12, 622, 724), (0, 0, 1280, 748), gap=12), L.Rect(468, 12, 800, 724))
        # reicht der Platz mit Abstand nicht, nutzt er die ganze Fläche
        self.assertEqual(L.popup_reiter((12, 12, 300, 200), (0, 0, 810, 400), gap=12), L.Rect(0, 0, 800, 380))

    def test_mitte(self):
        self.assertEqual(L.popup_mitte((0, 0, 1280, 748)), L.Rect(140, 24, 1000, 700))
        self.assertEqual(L.popup_mitte((1280, 0, 800, 600)), L.Rect(1280, 0, 800, 600))
        # braucht der Dialog mehr als 1000 × 700, bekommt er es (höchstens die Fläche)
        self.assertEqual(L.popup_mitte((0, 0, 1920, 1028), mindest=(1100, 750)), L.Rect(410, 139, 1100, 750))
        self.assertEqual(L.popup_mitte((0, 0, 1280, 748), mindest=(1400, 800)), L.Rect(0, 0, 1280, 748))


class Gap(unittest.TestCase):
    def test_halves_mit_abstand(self):
        self.assertEqual(
            L.slot_rects("halves", Rect(0, 40, 1280, 760), 12),
            [Rect(12, 52, 622, 736), Rect(646, 52, 622, 736)])

    def test_abstaende_gleich(self):
        # Rand und Zwischenraum sind überall genau gap; keine Überlappung
        for name in L.LAYOUT_NAMES:
            for area in (Rect(0, 40, 1280, 760), Rect(1280, 0, 1919, 1081)):
                rs = L.slot_rects(name, area, 12)
                for r in rs:
                    self.assertGreaterEqual(r.x - area.x, 12)
                    self.assertGreaterEqual(r.y - area.y, 12)
                    self.assertLessEqual(r.x + r.w, area.x + area.w - 12)
                    self.assertLessEqual(r.y + r.h, area.y + area.h - 12)
                for a in rs:
                    for b in rs:
                        if a is b:
                            continue
                        dx = max(b.x - (a.x + a.w), a.x - (b.x + b.w))
                        dy = max(b.y - (a.y + a.h), a.y - (b.y + b.h))
                        self.assertTrue(dx == 12 or dy == 12 or max(dx, dy) > 12, (name, a, b))

    def test_null_wie_vorher(self):
        for name in L.LAYOUT_NAMES:
            self.assertEqual(L.slot_rects(name, Rect(0, 0, 1280, 800), 0), L.slot_rects(name, Rect(0, 0, 1280, 800)))

    def test_ungueltig(self):
        for g in (-2, 3, 1.0, True, 700):
            with self.assertRaises(ValueError):
                L.slot_rects("full", Rect(0, 0, 1280, 800), g)

    def test_arrange(self):
        p = L.arrange("full", Rect(0, 40, 1280, 760), [("a", 0)], gap=12)
        self.assertEqual(p["a"].rect, Rect(12, 52, 1256, 736))


class NextFree(unittest.TestCase):
    def test_empty(self):
        for name in L.LAYOUT_NAMES:
            self.assertEqual(L.next_free_slot(name, []), 0)

    def test_fills_in_order(self):
        used = []
        for expected in range(4):
            s = L.next_free_slot("quarters", used)
            self.assertEqual(s, expected)
            used.append(s)
        self.assertIsNone(L.next_free_slot("quarters", used))

    def test_gap_is_filled_first(self):
        self.assertEqual(L.next_free_slot("quarters", [0, 2, 3]), 1)

    def test_full_layout(self):
        self.assertIsNone(L.next_free_slot("full", [0]))
        self.assertIsNone(L.next_free_slot("halves", [0, 1]))

    def test_slots_beyond_layout_count_as_last(self):
        # Kacheln aus Feld 2 und 3 liegen im Layout "halves" im Feld 1.
        self.assertEqual(L.next_free_slot("halves", [2, 3]), 0)
        self.assertIsNone(L.next_free_slot("halves", [0, 3]))

    def test_invalid_slot(self):
        for bad in (-1, 1.0, "0", None, True):
            with self.assertRaises(ValueError):
                L.next_free_slot("halves", [bad])


class Arrange(unittest.TestCase):
    AREA = Rect(0, 0, 1280, 800)

    def test_each_tile_in_own_slot(self):
        p = L.arrange("quarters", self.AREA, [("a", 0), ("b", 1), ("c", 3)])
        self.assertEqual(p["a"].rect, Rect(0, 0, 640, 400))
        self.assertEqual(p["b"].rect, Rect(640, 0, 640, 400))
        self.assertEqual(p["c"].rect, Rect(640, 400, 640, 400))
        self.assertTrue(all(x.visible for x in p.values()))

    def test_visible_tiles_never_overlap(self):
        tiles = [("t%d" % i, i % 4) for i in range(9)]
        for name in L.LAYOUT_NAMES:
            p = L.arrange(name, self.AREA, tiles)
            vis = [x.rect for x in p.values() if x.visible]
            self.assertEqual(len(vis), min(L.slot_count(name), 4))
            for a, b in itertools.combinations(vis, 2):
                self.assertFalse(overlap(a, b))

    def test_switch_to_smaller_layout_stacks_as_tabs(self):
        tiles = [("a", 0), ("b", 1), ("c", 2), ("d", 3)]
        p = L.arrange("halves", self.AREA, tiles)
        self.assertEqual(p["a"].slot, 0)
        self.assertEqual({p[t].slot for t in "bcd"}, {1})
        self.assertEqual([t for t in "bcd" if p[t].visible], ["d"])  # zuletzt geöffnet oben

    def test_switch_back_restores(self):
        tiles = [("a", 0), ("b", 1), ("c", 2), ("d", 3)]
        L.arrange("full", self.AREA, tiles)
        p = L.arrange("quarters", self.AREA, tiles)
        self.assertEqual([p[t].slot for t in "abcd"], [0, 1, 2, 3])

    def test_active_tab(self):
        tiles = [("a", 0), ("b", 0), ("c", 0)]
        p = L.arrange("full", self.AREA, tiles, active={0: "b"})
        self.assertEqual([t for t in "abc" if p[t].visible], ["b"])
        # Unbekannte aktive Kachel -> zuletzt geöffnete
        p = L.arrange("full", self.AREA, tiles, active={0: "zz"})
        self.assertEqual([t for t in "abc" if p[t].visible], ["c"])

    def test_empty(self):
        self.assertEqual(L.arrange("full", self.AREA, []), {})

    def test_pure(self):
        tiles = [("a", 0), ("b", 1)]
        active = {0: "a"}
        L.arrange("halves", self.AREA, tiles, active)
        self.assertEqual(tiles, [("a", 0), ("b", 1)])
        self.assertEqual(active, {0: "a"})



class Groesser(unittest.TestCase):
    """Ein Fenster mehr in derselben Ansicht: Voll → Hälften → Spalten → Viertel → Sechstel → Achtel → Neuntel (11.12.,
    Achtel seit 21.12.), über Viertel hinaus nur mit Feldern ab MIN_FELD (sonst die nächste Stufe)."""

    def test_kette(self):
        from onehumanity_os import layout as L
        kette, lay = [], "full"
        while lay is not None:
            kette.append(lay)
            lay = L.groesser(lay)
        self.assertEqual(kette, ["full", "halves", "columns", "quarters", "sixths", "eighths", "ninths"])
        self.assertEqual(kette, list(L.KETTE))                    # wachsen und schrumpfen auf derselben Kette
        self.assertEqual(L.groesser("thirds"), "columns")

    def test_mehr_felder(self):
        from onehumanity_os import layout as L
        for alt, neu in L.GROESSER.items():
            self.assertGreater(L.slot_count(neu), L.slot_count(alt), alt)

    def test_eigene_und_unbekannte_wachsen_nicht(self):
        from onehumanity_os import layout as L
        L.registrieren("Breit", [(0, 0, 8, 12), (8, 0, 4, 12)])
        self.addCleanup(L.entfernen, "Breit")
        self.assertIsNone(L.groesser("Breit"))
        self.assertIsNone(L.groesser("ninths"))
        self.assertIsNone(L.groesser("gibtsnicht"))

    def test_mindestgroesse_erst_ueber_vier(self):
        """Bis Viertel wächst es wie bisher (auch auf kleinen Bildschirmen); Sechstel, Achtel und Neuntel nur, wenn
        jedes Feld mindestens MIN_FELD groß bliebe (sonst die nächste Stufe, zuletzt ein weiterer Desktop)."""
        from onehumanity_os import layout as L
        gross, hd, klein = Rect(0, 0, 1280, 748), Rect(0, 0, 1920, 1028), Rect(0, 0, 900, 500)
        for lay in ("full", "halves", "columns"):
            self.assertEqual(L.groesser(lay, klein, 12), L.GROESSER[lay])
        self.assertIsNone(L.groesser("quarters", klein, 12))
        self.assertEqual(L.groesser("quarters", gross, 12), "sixths")
        self.assertEqual(L.groesser("sixths", hd, 12), "eighths")           # 465 × 496
        self.assertEqual(L.groesser("eighths", hd, 12), "ninths")
        self.assertEqual(L.groesser("sixths", gross, 12), "ninths")       # Achtel 305 breit: Neuntel 410 × 233 geht
        self.assertEqual(L.groesser("sixths", Rect(0, 0, 1366, 716), 12), "eighths")   # 326 breit: gerade noch
        self.assertIsNone(L.groesser("sixths", Rect(0, 0, 1280, 600), 12))  # Felder unter 200 hoch
        self.assertIsNone(L.groesser("eighths", Rect(0, 0, 1920, 600), 12))
        for r in L.slot_rects("ninths", gross, 12):
            self.assertGreaterEqual((r.w, r.h), L.MIN_FELD)


class Umziehen(unittest.TestCase):
    """Wächst die Aufteilung, ziehen die Fenster in die Felder, die ihre bisherigen am meisten überdecken; das Neue
    kommt dazwischen, nicht immer ans Ende (11.12.)."""

    def test_stufen(self):
        from onehumanity_os import layout as L
        self.assertEqual(L.umziehen("full", "halves", [0]), {0: 0})                    # das alte bleibt links
        self.assertEqual(L.umziehen("halves", "columns", [0, 1]), {0: 0, 1: 2})        # das Neue in die Mitte
        self.assertEqual(L.umziehen("thirds", "columns", [0, 1]), {0: 0, 1: 1})
        self.assertEqual(L.umziehen("columns", "quarters", [0, 1, 2]), {0: 0, 1: 1, 2: 3})
        self.assertEqual(L.umziehen("quarters", "sixths", [0, 1, 2, 3]), {0: 0, 1: 2, 2: 3, 3: 5})   # Ecken bleiben
        self.assertEqual(L.umziehen("sixths", "ninths", list(range(6))),
                         {0: 0, 1: 1, 2: 2, 3: 6, 4: 7, 5: 8})                          # die Mitte wird frei
        self.assertEqual(L.umziehen("sixths", "eighths", list(range(6))),
                         {0: 0, 1: 1, 2: 3, 3: 4, 4: 5, 5: 7})                          # die Ecken bleiben

    def test_jedes_feld_hoechstens_einmal(self):
        from onehumanity_os import layout as L
        for alt, neu in L.GROESSER.items():
            for n in range(1, L.slot_count(alt) + 1):
                belegt = list(range(n))
                ziel = L.umziehen(alt, neu, belegt)
                self.assertEqual(sorted(ziel), belegt)
                self.assertEqual(len(set(ziel.values())), n, (alt, neu, n))

    def test_zu_wenige_felder(self):
        from onehumanity_os import layout as L
        with self.assertRaises(ValueError):
            L.umziehen("quarters", "halves", [0, 1, 2])

    def test_gewachsen(self):
        from onehumanity_os import layout as L
        # Seit 22.12. ohne freies Feld: fünf Fenster in Sechsteln mit dem doppelten Feld links (L.passend)
        self.assertEqual(L.gewachsen("quarters", [("a", 0), ("b", 1), ("c", 2), ("d", 3)]),
                         (L.passend(5), [("a", 0), ("b", 2), ("c", 3), ("d", 4)]))
        self.assertEqual(L.gewachsen(L.passend(5), [(c, i) for i, c in enumerate("abcde")]),
                         ("sixths", [("a", 0), ("b", 1), ("c", 2), ("d", 4), ("e", 5)]))     # das Neue unten links
        self.assertEqual(L.gewachsen("thirds", [("a", 0), ("b", 1)]), ("columns", [("a", 0), ("b", 1)]))
        self.assertIsNone(L.gewachsen("quarters", [("a", 0), ("b", 1), ("c", 2)]))          # ein Feld ist frei
        self.assertIsNone(L.gewachsen("halves", [("a", 0), ("b", 1), ("c", 2)]))            # schon zwei Desktops
        self.assertIsNone(L.gewachsen("ninths", [(str(i), i) for i in range(9)]))           # größer geht nicht
        self.assertIsNone(L.gewachsen("quarters", [(str(i), i) for i in range(4)], Rect(0, 0, 900, 500), 12))


def _enthaelt(gross, klein):
    return (gross[0] <= klein[0] and gross[1] <= klein[1] and gross[0] + gross[2] >= klein[0] + klein[2]
            and gross[1] + gross[3] >= klein[1] + klein[3])


class Passend(unittest.TestCase):
    """Die Ansicht passt genau (22.12., PLAN.md 3zk: „Ein Fenster doppelt“): so viele Felder wie Fenster. Geht kein
    Raster auf (5 in Sechsteln, 7 in Achteln, 7 und 8 in Neunteln, wo Achtel zu schmal sind), nimmt das Fenster links die
    obersten Felder seiner Spalte zusammen."""
    HD = Rect(0, 0, 1920, 1028)
    KLEIN = Rect(0, 0, 1280, 748)
    FLAECHEN = (None, Rect(0, 0, 1920, 1028), Rect(0, 0, 1280, 748), Rect(0, 0, 3840, 2108), Rect(0, 0, 1366, 716),
                Rect(0, 0, 1024, 716))

    def test_felder_wie_fenster(self):
        for flaeche in self.FLAECHEN:
            gap = 12 if flaeche else 0
            for n in range(10):
                lay = L.passend(n, flaeche, gap)
                if lay is None:                             # zu klein für so viele: wie kleinstes
                    self.assertIsNone(L.kleinstes(n, flaeche, gap), (flaeche, n))
                    continue
                self.assertEqual(L.slot_count(lay), max(n, 1), (flaeche, n))
                if flaeche is not None and n > 4:           # Mindestgröße wie in der Kette
                    self.assertTrue(all(r.w >= L.MIN_FELD[0] and r.h >= L.MIN_FELD[1]
                                        for r in L.slot_rects(lay, flaeche, gap)), (flaeche, n))
        self.assertEqual([L.passend(n) for n in (0, 1, 2, 3, 4, 6, 8, 9)],
                         ["full", "full", "halves", "columns", "quarters", "sixths", "eighths", "ninths"])
        self.assertIsNone(L.passend(10))
        self.assertIsNone(L.passend(9, Rect(0, 0, 900, 500), 12))
        for falsch in (-1, True, 1.0, None, "5"):
            with self.assertRaises(ValueError):
                L.passend(falsch)

    def test_zusammengelegte_fuer_die_leiste(self):
        """Die Leiste nennt diese Ansichten nach ihrer Feldzahl (layouts_zusammen im Zustand), nicht „Eigene Ansicht“."""
        namen = L.zusammengelegte()
        self.assertEqual(namen, sorted(namen))
        self.assertEqual(sorted(L.slot_count(n) for n in namen), [5, 7, 7, 8])
        self.assertTrue(all(L.ist_ansicht(n) and L.zusammen_von(n) for n in namen))
        self.assertIn(L.passend(5), namen)
        self.assertIn(L.passend(7, self.HD, 12), namen)
        self.assertNotIn("sixths", namen)
        geteilt = L.ansicht(L.RASTER, [(0, 0, 6, 12), (6, 0, 6, 6), (6, 6, 6, 6)])[0]   # selbst geteilt
        self.addCleanup(L.ansichten_behalten, ())
        self.assertNotIn(geteilt, L.zusammengelegte())

    def test_das_fenster_links_doppelt(self):
        self.assertEqual(L.felder(L.passend(5)),
                         [(0, 0, 4, 12), (4, 0, 4, 6), (8, 0, 4, 6), (4, 6, 4, 6), (8, 6, 4, 6)])
        self.assertEqual(L.felder(L.passend(7)),
                         [(0, 0, 3, 12), (3, 0, 3, 6), (6, 0, 3, 6), (9, 0, 3, 6), (3, 6, 3, 6), (6, 6, 3, 6),
                          (9, 6, 3, 6)])
        # 1280 breit: Achtel zu schmal, also Neuntel; bei acht Fenstern zwei Felder links, bei sieben die ganze Spalte
        self.assertEqual(L.felder(L.passend(8, self.KLEIN, 12)),
                         [(0, 0, 4, 8), (4, 0, 4, 4), (8, 0, 4, 4), (4, 4, 4, 4), (8, 4, 4, 4), (0, 8, 4, 4),
                          (4, 8, 4, 4), (8, 8, 4, 4)])
        self.assertEqual(L.felder(L.passend(7, self.KLEIN, 12)),
                         [(0, 0, 4, 12), (4, 0, 4, 4), (8, 0, 4, 4), (4, 4, 4, 4), (8, 4, 4, 4), (4, 8, 4, 4),
                          (8, 8, 4, 4)])
        for n in (5, 7):
            lay = L.passend(n)
            self.assertTrue(L.ist_ansicht(lay))
            self.assertNotIn(lay, L.namen())                # nicht in der Auswahl der Leiste
            self.assertEqual(L.passend(n), lay)             # gleiche Felder, gleicher Name
            L.ansichten_behalten(())                        # fest: der Kern räumt sie nie weg
            self.assertTrue(L.gilt(lay))
        self.assertIsNone(L.zusammengelegt("quarters", 1))
        self.assertIsNone(L.zusammengelegt("sixths", 2))
        self.assertIsNone(L.zusammengelegt("sixths", 0))

    def test_erkannt_auch_aus_einer_datei(self):
        """Der Arbeitsraum speichert die Ansicht mit ihren Feldern: geladen, in anderer Reihenfolge oder im feinen
        Raster, ist sie dieselbe zusammengelegte Fassung und wächst und schrumpft wie sie."""
        felder = L.felder(L.passend(5))
        name = L.ansicht(L.FEIN, [tuple(4 * v for v in f) for f in reversed(felder)])[0]
        self.assertEqual(L.zusammen_von(name), ("sixths", 1))
        self.assertEqual(L.gewachsen(name, [(c, i) for i, c in enumerate("abcde")])[0], "sixths")
        self.assertEqual(L.kleiner(name, 4), "quarters")
        self.assertIsNone(L.zusammen_von("sixths"))
        geteilt = L.ansicht(L.FEIN, [(0, 0, 24, 48), (24, 0, 24, 24), (24, 24, 24, 24)], standard=False)[0]
        self.assertIsNone(L.zusammen_von(geteilt))
        self.assertIsNone(L.zusammen_von("gibts-nicht"))

    def test_auf_und_zu_nie_ein_freies_feld(self):
        """Fenster für Fenster auf und wieder zu, auf verschiedenen Bildschirmen: Nach jedem Schritt so viele Felder
        wie Fenster, jedes in einem eigenen."""
        rnd = random.Random(22)
        for flaeche in (self.HD, self.KLEIN, Rect(0, 0, 3840, 2108), Rect(0, 0, 1366, 716)):
            lay, e = "full", []
            for schritt in range(300):
                if len(e) < 9 and (not e or rnd.random() < 0.55):
                    lay, e = L.naechstes(lay, e, True, flaeche, 12)
                    e = [("k%d" % schritt if k == L.NEU else k, p) for k, p in e]
                else:
                    weg = rnd.choice(e)[0]
                    e = [x for x in e if x[0] != weg]
                    g = L.geschrumpft(lay, e, flaeche, 12)
                    if g is not None:
                        lay, e = g
                self.assertEqual(L.slot_count(lay), max(len(e), 1), (flaeche, schritt, lay))
                self.assertEqual(sorted(p for _k, p in e), list(range(len(e))), (flaeche, schritt))

    def test_beim_schliessen_rueckt_hoechstens_eines(self):
        """L.umziehen wählt seit 22.12. als Ganzes: Geht in Sechsteln, Achteln oder Neunteln ein Fenster zu, bleibt jedes
        andere in seinem Feld (oder bekommt eines, das es enthält) – bis auf höchstens eines, das in die Lücke rückt."""
        for alt, flaeche in (("sixths", None), ("eighths", None), ("ninths", self.KLEIN),
                             (L.passend(8, self.KLEIN, 12), self.KLEIN)):
            n = L.slot_count(alt)
            neu = L.kleiner(alt, n - 1, flaeche, 12 if flaeche else 0)
            for zu in range(n):
                belegt = [f for f in range(n) if f != zu]
                ziel = L.umziehen(alt, neu, belegt)
                bewegt = [f for f in belegt if not _enthaelt(L.felder(neu)[ziel[f]], L.felder(alt)[f])]
                self.assertLessEqual(len(bewegt), 1, (alt, zu, ziel))
        # Sechstel, das obere mittlere zu: das untere linke wird hoch, das obere linke rückt nach rechts in die Lücke
        self.assertEqual(L.umziehen("sixths", L.passend(5), [0, 2, 3, 4, 5]), {0: 1, 2: 2, 3: 0, 4: 3, 5: 4})

    def test_umziehen_prueft_die_felder(self):
        for belegt in ([0, 0], [-1], [4], [True], [None]):
            with self.assertRaises((ValueError, TypeError), msg=belegt):
                L.umziehen("quarters", "sixths", belegt)


class Schrumpfen(unittest.TestCase):
    """Ein Fenster ist zu (21.12., PLAN.md 3zj: „höchstens ein Plus“): Bleiben zwei oder mehr Felder frei, wird die
    Aufteilung das kleinste Layout der Kette, in das alle passen; die Fenster ziehen um wie beim Wachsen."""
    HD = Rect(0, 0, 1920, 1028)
    KLEIN = Rect(0, 0, 1280, 748)

    def test_kleinstes(self):
        self.assertEqual([L.kleinstes(n, self.HD, 12) for n in range(11)],
                         ["full", "full", "halves", "columns", "quarters", "sixths", "sixths", "eighths", "eighths",
                          "ninths", None])
        # 1280 breit: Achtel wären 305 breit, also Neuntel; ohne Fläche gilt keine Mindestgröße
        self.assertEqual([L.kleinstes(n, self.KLEIN, 12) for n in (7, 8, 9)], ["ninths"] * 3)
        self.assertEqual(L.kleinstes(7), "eighths")
        self.assertIsNone(L.kleinstes(9, Rect(0, 0, 900, 500), 12))      # Neuntel zu klein: nichts passt

    def test_schon_bei_einem_freien_feld(self):
        """Seit 22.12. (PLAN.md 3zk): kein freies Feld, also schon beim ersten (vorher erst ab zweien)."""
        self.assertEqual(L.kleiner("quarters", 3), "columns")
        self.assertEqual(L.kleiner("quarters", 2), "halves")
        self.assertEqual(L.kleiner("quarters", 1), "full")
        self.assertEqual(L.kleiner("quarters", 0), "full")
        self.assertEqual(L.kleiner("halves", 1), "full")
        self.assertEqual(L.kleiner("halves", 0), "full")
        self.assertIsNone(L.kleiner("full", 0))
        self.assertEqual(L.kleiner("sixths", 5), L.passend(5))             # das Fenster links doppelt
        self.assertEqual(L.kleiner(L.passend(5), 4), "quarters")
        self.assertIsNone(L.kleiner(L.passend(5), 5))
        self.assertEqual(L.kleiner("ninths", 8, self.HD, 12), "eighths")
        self.assertEqual(L.kleiner("ninths", 7, self.HD, 12), L.passend(7, self.HD, 12))
        self.assertEqual(L.zusammen_von(L.kleiner("ninths", 7, self.HD, 12)), ("eighths", 1))
        self.assertEqual(L.zusammen_von(L.kleiner("ninths", 8, self.KLEIN, 12)), ("ninths", 1))   # Achtel zu schmal
        self.assertEqual(L.zusammen_von(L.kleiner("ninths", 7, self.KLEIN, 12)), ("ninths", 2))
        self.assertEqual(L.kleiner("ninths", 6, self.KLEIN, 12), "sixths")
        self.assertEqual(L.kleiner("eighths", 6, self.HD, 12), "sixths")
        self.assertIsNone(L.kleiner("quarters", 5))                         # mehrere Desktops: nie
        self.assertIsNone(L.kleiner("quarters", 4))
        self.assertIsNone(L.kleiner("quarters", -1))

    def test_drittel_und_eigene(self):
        self.assertEqual(L.kleiner("thirds", 0), "full")
        self.assertEqual(L.kleiner("thirds", 1), "full")                    # seit 22.12. schon bei einem freien Feld
        L.registrieren("Breit3", [(0, 0, 6, 12), (6, 0, 3, 12), (9, 0, 3, 12)])
        self.addCleanup(L.entfernen, "Breit3")
        self.assertIsNone(L.kleiner("Breit3", 0))                           # eigenes Layout bleibt
        with self.assertRaises(ValueError):
            L.kleiner("gibtsnicht", 0)

    def test_eigene_ansicht(self):
        name = L.ansicht(L.FEIN, [(0, 0, 24, 48), (24, 0, 24, 24), (24, 24, 24, 24)], standard=False)[0]
        self.assertTrue(L.ist_ansicht(name))
        self.assertEqual(L.kleiner(name, 1), "full")                        # geteilte Felder: wieder die Kette
        self.assertEqual(L.kleiner(name, 2), "halves")
        self.assertIsNone(L.kleiner(name, 3))

    def test_geschrumpft(self):
        self.assertEqual(L.geschrumpft("quarters", [("a", 1), ("b", 2)]), ("halves", [("a", 1), ("b", 0)]))
        self.assertEqual(L.geschrumpft("ninths", [("a", 0), ("b", 4), ("c", 8)]),
                         ("columns", [("a", 0), ("b", 1), ("c", 2)]))
        # Die Ecke oben rechts bleibt; c rückt nach unten rechts (L.umziehen wählt seit 22.12. als Ganzes)
        self.assertEqual(L.geschrumpft("eighths", [(c, i) for i, c in enumerate("abcdef")], self.HD, 12),
                         ("sixths", [("a", 0), ("b", 1), ("c", 5), ("d", 2), ("e", 3), ("f", 4)]))
        self.assertEqual(L.geschrumpft("halves", []), ("full", []))
        self.assertEqual(L.geschrumpft("quarters", [("a", 0), ("b", 1), ("c", 3)]),
                         ("columns", [("a", 0), ("b", 1), ("c", 2)]))
        self.assertIsNone(L.geschrumpft("quarters", [(c, i) for i, c in enumerate("abcd")]))
        self.assertIsNone(L.geschrumpft("full", []))
        # Ungültige Positionen ordnet es erst (wie anordnen)
        self.assertEqual(L.geschrumpft("quarters", [("a", None), ("b", 7)]), ("halves", [("a", 0), ("b", 1)]))

    def test_jedes_feld_hoechstens_einmal(self):
        for lay in L.KETTE + ("thirds",):
            n = L.slot_count(lay)
            for k in range(n - 1):
                for belegt in itertools.combinations(range(n), k):
                    g = L.geschrumpft(lay, [("k%d" % f, f) for f in belegt], self.HD, 12)
                    if g is None:
                        continue
                    neu, e = g
                    felder = [p for _k, p in e]
                    self.assertLess(L.slot_count(neu), n)
                    self.assertGreaterEqual(L.slot_count(neu), k)
                    self.assertEqual(len(set(felder)), k, (lay, belegt))
                    self.assertTrue(all(0 <= p < L.slot_count(neu) for p in felder))
                    self.assertLessEqual(L.slot_count(neu) - k, 1, (lay, belegt))   # danach höchstens ein Plus


if __name__ == "__main__":
    unittest.main()
