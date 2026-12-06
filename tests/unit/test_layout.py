import itertools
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
            {"full": 1, "halves": 2, "thirds": 2, "columns": 3, "quarters": 4},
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
    """Ein Fenster mehr in derselben Ansicht: Voll → Hälften → Spalten → Viertel, je genau ein Feld mehr."""

    def test_kette(self):
        from onehumanity_os import layout as L
        kette, lay = [], "full"
        while lay is not None:
            kette.append(lay)
            lay = L.groesser(lay)
        self.assertEqual(kette, ["full", "halves", "columns", "quarters"])
        self.assertEqual(L.groesser("thirds"), "columns")

    def test_ein_feld_mehr(self):
        from onehumanity_os import layout as L
        for alt, neu in L.GROESSER.items():
            self.assertEqual(L.slot_count(neu), L.slot_count(alt) + 1, alt)

    def test_eigene_und_unbekannte_wachsen_nicht(self):
        from onehumanity_os import layout as L
        L.registrieren("Breit", [(0, 0, 8, 12), (8, 0, 4, 12)])
        self.addCleanup(L.entfernen, "Breit")
        self.assertIsNone(L.groesser("Breit"))
        self.assertIsNone(L.groesser("quarters"))
        self.assertIsNone(L.groesser("gibtsnicht"))


if __name__ == "__main__":
    unittest.main()
