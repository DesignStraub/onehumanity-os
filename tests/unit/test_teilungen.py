"""Schritt 9: Aufteilungen per Ziehen anpassen – Raster je Layout (12/48), Teilungen, Spielraum, Griffe."""
import unittest

from onehumanity_os import layout as L
from onehumanity_os.layout import LayoutFehler, Rect

AREA = Rect(0, 0, 1280, 756)
WINDRAD = [(0, 0, 8, 4), (8, 0, 4, 8), (4, 8, 8, 4), (0, 4, 4, 8), (4, 4, 4, 4)]
T_FORM = [(0, 0, 6, 12), (6, 0, 6, 6), (6, 6, 6, 6)]


def kurz(ts):
    return [(t.achse, t.pos, t.von, t.bis, t.vorne, t.hinten) for t in ts]


class Aufraeumen(unittest.TestCase):
    def setUp(self):
        self.addCleanup(L._eigene.clear)
        self.addCleanup(L._entwuerfe.clear)


class RasterJeLayout(Aufraeumen):
    def test_liste_ist_raster_12(self):
        self.assertEqual(L.pruefe_definition([[0, 0, 6, 12], [6, 0, 6, 12]]),
                         L.Definition(12, [(0, 0, 6, 12), (6, 0, 6, 12)]))

    def test_fein_als_objekt(self):
        d = L.pruefe_definition({"raster": 48, "felder": [[0, 0, 30, 48], [30, 0, 18, 48]]})
        self.assertEqual(d, L.Definition(48, [(0, 0, 30, 48), (30, 0, 18, 48)]))

    def test_ungueltige_formen(self):
        for bad in ({"felder": [[0, 0, 12, 12]]}, {"raster": 48, "felder": [[0, 0, 48, 48]], "x": 1},
                    {"raster": 24, "felder": [[0, 0, 24, 24]]}, {"raster": True, "felder": [[0, 0, 1, 1]]},
                    {"raster": "48", "felder": [[0, 0, 48, 48]]}, "0,0,12,12", None):
            with self.subTest(bad=bad):
                self.assertRaises(LayoutFehler, L.pruefe_definition, bad)

    def test_mindestgroesse_skaliert(self):
        # 1/6 der Fläche: im feinen Raster 8 Einheiten
        with self.assertRaises(LayoutFehler) as cm:
            L.pruefe_definition({"raster": 48, "felder": [[0, 0, 7, 48], [7, 0, 41, 48]]})
        self.assertIn("8 × 8", str(cm.exception))
        L.pruefe_definition({"raster": 48, "felder": [[0, 0, 8, 48], [8, 0, 40, 48]]})
        with self.assertRaises(LayoutFehler) as cm:
            L.pruefe_definition({"raster": 48, "felder": [[0, 0, 49, 48]]})
        self.assertIn("48 × 48", str(cm.exception))

    def test_als_json_rundweg(self):
        L.registrieren("grob", [(0, 0, 6, 12)])
        L.registrieren("fein", [(0, 0, 30, 48), (30, 0, 18, 48)], 48)
        self.assertEqual(L.als_json("grob"), [[0, 0, 6, 12]])          # älteres Format bleibt gleich
        self.assertEqual(L.als_json("fein"), {"raster": 48, "felder": [[0, 0, 30, 48], [30, 0, 18, 48]]})
        for n in ("grob", "fein"):
            d = L.pruefe_definition(L.als_json(n))
            self.assertEqual((d.raster, d.felder), (L.raster_von(n), L.felder(n)))

    def test_fein_rechnet_wie_grob(self):
        # Hälften im feinen Raster: dieselben Pixel wie im Raster 12
        L.registrieren("h48", L.verfeinern(L.felder("halves"), 12), 48)
        for gap in (0, 8):
            self.assertEqual(L.slot_rects("h48", AREA, gap), L.slot_rects("halves", AREA, gap))
        self.assertEqual(L.bruchteile("h48"), L.bruchteile("halves"))

    def test_fein_ohne_luecken_und_ueberlappung(self):
        L.registrieren("schief", [(0, 0, 29, 48), (29, 0, 19, 21), (29, 21, 19, 27)], 48)
        r = L.slot_rects("schief", AREA)
        self.assertEqual(r[0].x + r[0].w, r[1].x)
        self.assertEqual(r[1].y + r[1].h, r[2].y)
        self.assertEqual(r[2].y + r[2].h, AREA.h)
        self.assertEqual(sum(x.w * x.h for x in r), AREA.w * AREA.h)
        self.assertEqual(L.luecken(L.felder("schief"), 48), 0)

    def test_kuerzen(self):
        self.assertEqual(L.kuerzen([(0, 0, 24, 48), (24, 0, 24, 48)], 48), (12, [(0, 0, 6, 12), (6, 0, 6, 12)]))
        self.assertEqual(L.kuerzen([(0, 0, 25, 48), (25, 0, 23, 48)], 48), (48, [(0, 0, 25, 48), (25, 0, 23, 48)]))
        self.assertEqual(L.kuerzen([(0, 0, 6, 12)], 12), (12, [(0, 0, 6, 12)]))

    def test_entwurf_ist_intern(self):
        L.entwurf_setzen([(0, 0, 30, 48), (30, 0, 18, 48)])
        self.assertEqual(L.raster_von(L.ENTWURF), 48)
        self.assertEqual(len(L.slot_rects(L.ENTWURF, AREA)), 2)
        self.assertFalse(L.bekannt(L.ENTWURF))          # niemand kann ihn setzen
        self.assertNotIn(L.ENTWURF, L.namen())
        self.assertEqual(L.eigene(), {})
        self.assertRaises(LayoutFehler, L.pruefe_name, L.ENTWURF)
        self.assertRaises(LayoutFehler, L.registrieren, L.ENTWURF, [(0, 0, 12, 12)])
        L.entwurf_weg()
        self.assertRaises(ValueError, L.felder, L.ENTWURF)

    def test_entwurf_wird_geprueft(self):
        self.assertRaises(LayoutFehler, L.entwurf_setzen, [(0, 0, 30, 48), (20, 0, 28, 48)])


class Teilungen(unittest.TestCase):
    def test_standard(self):
        self.assertEqual(L.teilungen(L.felder("full")), [])
        self.assertEqual(kurz(L.teilungen(L.felder("halves"))), [("x", 6, 0, 12, [0], [1])])
        self.assertEqual(kurz(L.teilungen(L.felder("thirds"))), [("x", 4, 0, 12, [0], [1])])
        self.assertEqual(kurz(L.teilungen(L.felder("columns"))),
                         [("x", 4, 0, 12, [0], [1]), ("x", 8, 0, 12, [1], [2])])

    def test_viertel_vier_einzelne(self):
        # In der Mitte endet alles: oben/unten und links/rechts lassen sich getrennt ziehen
        self.assertEqual(kurz(L.teilungen(L.felder("quarters"))),
                         [("x", 6, 0, 6, [0], [1]), ("x", 6, 6, 12, [2], [3]),
                          ("y", 6, 0, 6, [0], [2]), ("y", 6, 6, 12, [1], [3])])

    def test_ueber_die_stelle_reicht_ein_feld(self):
        # T-Form: das linke Feld reicht über y = 6 – die senkrechte Teilung bewegt sich als Ganzes
        self.assertEqual(kurz(L.teilungen(T_FORM)),
                         [("x", 6, 0, 12, [0], [1, 2]), ("y", 6, 6, 12, [1], [2])])

    def test_windrad(self):
        self.assertEqual(kurz(L.teilungen(WINDRAD)),
                         [("x", 4, 4, 12, [3], [2, 4]), ("x", 8, 0, 8, [0, 4], [1]),
                          ("y", 4, 0, 8, [0], [3, 4]), ("y", 8, 4, 12, [1, 4], [2])])

    def test_kante_zur_luecke(self):
        self.assertEqual(kurz(L.teilungen([(0, 0, 6, 12)])), [("x", 6, 0, 12, [0], [])])
        self.assertEqual(kurz(L.teilungen([(0, 0, 4, 12), (8, 0, 4, 12)])),
                         [("x", 4, 0, 12, [0], []), ("x", 8, 0, 12, [], [1])])

    def test_aussenkanten_zaehlen_nicht(self):
        for t in L.teilungen(WINDRAD) + L.teilungen(L.felder("quarters")):
            self.assertTrue(0 < t.pos < 12)


class Verschieben(unittest.TestCase):
    def test_spielraum_mindestgroesse(self):
        t = L.teilungen(L.felder("halves"))[0]
        self.assertEqual(L.spielraum(L.felder("halves"), 12, t), (2, 10))
        fein = L.verfeinern(L.felder("halves"), 12)
        self.assertEqual(L.spielraum(fein, 48, L.teilungen(fein, 48)[0]), (8, 40))

    def test_begrenzt(self):
        self.assertEqual(L.verschiebe(L.felder("halves"), 12, 0, 11), ([(0, 0, 10, 12), (10, 0, 2, 12)], 10))
        self.assertEqual(L.verschiebe(L.felder("halves"), 12, 0, -5), ([(0, 0, 2, 12), (2, 0, 10, 12)], 2))
        self.assertEqual(L.verschiebe(L.felder("halves"), 12, 0, 6), (list(L.felder("halves")), 6))

    def test_viertel_oben_allein(self):
        neu, pos = L.verschiebe(L.felder("quarters"), 12, 0, 8)
        self.assertEqual(pos, 8)
        self.assertEqual(neu, [(0, 0, 8, 6), (8, 0, 4, 6), (0, 6, 6, 6), (6, 6, 6, 6)])

    def test_waagrecht(self):
        neu, pos = L.verschiebe(L.felder("quarters"), 12, 2, 4)      # links, waagrecht
        self.assertEqual(neu, [(0, 0, 6, 4), (6, 0, 6, 6), (0, 4, 6, 8), (6, 6, 6, 6)])

    def test_luecke_bis_zum_naechsten_feld(self):
        rects = [(0, 0, 4, 12), (8, 0, 4, 12)]
        ts = L.teilungen(rects)
        self.assertEqual(L.spielraum(rects, 12, ts[0]), (2, 8))    # wächst bis ans rechte Feld
        self.assertEqual(L.spielraum(rects, 12, ts[1]), (4, 10))
        self.assertEqual(L.verschiebe(rects, 12, 0, 11)[0], [(0, 0, 8, 12), (8, 0, 4, 12)])

    def test_windrad_bleibt_gueltig(self):
        neu, pos = L.verschiebe(WINDRAD, 12, 1, 10)                 # x = 8, oben: A und Mitte breiter
        self.assertEqual(pos, 10)
        self.assertEqual(neu, [(0, 0, 10, 4), (10, 0, 2, 8), (4, 8, 8, 4), (0, 4, 4, 8), (4, 4, 6, 4)])
        self.assertEqual(L.luecken(neu), 0)

    def test_jede_lage_ergibt_ein_gueltiges_layout(self):
        for name in L.LAYOUT_NAMES:
            fein = L.verfeinern(L.felder(name), 12)
            for nr, t in enumerate(L.teilungen(fein, 48)):
                lo, hi = L.spielraum(fein, 48, t)
                for pos in range(-2, 51):
                    with self.subTest(name=name, nr=nr, pos=pos):
                        neu, echt = L.verschiebe(fein, 48, nr, pos)
                        self.assertEqual(echt, max(lo, min(hi, pos)))
                        self.assertEqual(L.pruefe_felder(neu, 48), neu)
                        self.assertEqual(L.luecken(neu, 48), 0)         # ohne Lücken bleibt es lückenlos

    def test_fehler(self):
        for nr in (-1, 1, True, "0", None):
            with self.subTest(nr=nr):
                self.assertRaises(LayoutFehler, L.verschiebe, L.felder("halves"), 12, nr, 5)
        self.assertRaises(LayoutFehler, L.verschiebe, L.felder("halves"), 12, 0, 5.5)
        self.assertRaises(LayoutFehler, L.verschiebe, L.felder("full"), 12, 0, 5)


class Griffe(Aufraeumen):
    def test_haelften_in_pixeln(self):
        g = L.griffe("halves", AREA, 8)
        self.assertEqual(len(g), 1)
        g = g[0]
        self.assertEqual((g.nr, g.achse, g.linie, g.von, g.bis), (0, "x", 640, 8, 748))
        self.assertEqual(g.stufen[0], [2, 216])
        self.assertEqual(g.stufen[-1], [10, 1064])
        self.assertEqual([u for u, _px in g.stufen], list(range(2, 11)))

    def test_linie_mitten_im_abstand(self):
        L.registrieren("schief", [(0, 0, 29, 48), (29, 0, 19, 21), (29, 21, 19, 27)], 48)
        for gap in (0, 8, 12):
            r = L.slot_rects("schief", AREA, gap)
            senkrecht, waagrecht = L.griffe("schief", AREA, gap)
            self.assertEqual(r[0].x + r[0].w + gap // 2, senkrecht.linie)
            self.assertEqual(r[1].x - gap // 2, senkrecht.linie)
            self.assertEqual((senkrecht.von, senkrecht.bis), (r[0].y, r[0].y + r[0].h))
            self.assertEqual(r[1].y + r[1].h + gap // 2, waagrecht.linie)
            self.assertEqual((waagrecht.von, waagrecht.bis), (r[1].x, r[1].x + r[1].w))
            self.assertIn([29, senkrecht.linie], senkrecht.stufen)

    def test_versatz_der_flaeche(self):
        # Fläche einer zweiten Ausgabe rechts daneben: alle Pixel um genau deren x verschoben
        a = L.griffe("columns", AREA, 8)
        b = L.griffe("columns", Rect(1280, 0, 1280, 756), 8)
        for ga, gb in zip(a, b):
            self.assertEqual(gb.linie, ga.linie + 1280)
            self.assertEqual([p for _u, p in gb.stufen], [p + 1280 for _u, p in ga.stufen])
            self.assertEqual((gb.von, gb.bis), (ga.von, ga.bis))

    def test_ohne_teilung_keine_griffe(self):
        self.assertEqual(L.griffe("full", AREA, 8), [])


if __name__ == "__main__":
    unittest.main()
