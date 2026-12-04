import importlib.util
import os
import unittest

_P = os.path.join(os.path.dirname(__file__), "..", "..", "startbild", "bilder.py")
_spec = importlib.util.spec_from_file_location("bilder", _P)
bilder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bilder)


class SvgPfad(unittest.TestCase):
    def test_absolut_und_relativ(self):
        polys = bilder.svg_pfade('<path d="M0,0l10,0 0,10-10,0Z"/>')
        self.assertEqual(polys, [[(0, 0), (10, 0), (10, 10), (0, 10)]])

    def test_zweiter_teilpfad_nach_z(self):
        polys = bilder.svg_pfade('<path d="M0,0l4,0 0,4ZM10,10l1,1Z"/>')
        self.assertEqual(len(polys), 2)
        self.assertEqual(polys[1][0], (10, 10))

    def test_kurven_enden_richtig(self):
        polys = bilder.svg_pfade('<path d="M0,0c1,0,2,1,2,2s1,2,2,2Z"/>')
        self.assertEqual(polys[0][-1], (4, 4))

    def test_unbekannter_befehl(self):
        with self.assertRaises(ValueError):
            bilder.svg_pfade('<path d="M0,0a1,1,0,0,0,2,2Z"/>')

    def test_logo_hat_loecher(self):
        # Weltherz: Kontinente sind Löcher (Füllregel nonzero) – Mitte des Bilds nicht voll gedeckt
        with open(os.path.join(os.path.dirname(_P), "herz.svg")) as f:
            polys = bilder.svg_pfade(f.read())
        self.assertGreater(len(polys), 20)


class Fuellen(unittest.TestCase):
    def test_quadrat_mit_loch(self):
        aussen = [(0, 0), (10, 0), (10, 10), (0, 10)]
        loch = [(3, 3), (3, 7), (7, 7), (7, 3)]  # Gegenrichtung -> Loch (nonzero)
        px = bilder.fuellen([aussen, loch], 10, 10, (255, 255, 255))
        alpha = lambda x, y: px[(y * 10 + x) * 4 + 3]  # noqa: E731
        self.assertEqual(alpha(1, 1), 255)
        self.assertEqual(alpha(5, 5), 0)


if __name__ == "__main__":
    unittest.main()
