"""Leiste (8.12. abends): ein Fenster in der Fensterliste auf ein anderes ziehen – beide tauschen die Plätze."""
import unittest

from onehumanity_os import commands
from onehumanity_os.core import ApiError
from tests.unit.test_core import OUT2, Base


class Tauschen(Base):
    def seiten(self):
        o = self.core.snapshot()["outputs"][0]
        return [s["kacheln"] for s in o["seiten"]], o["seite"]

    def test_im_selben_desktop(self):
        self.core.set_layout(None, "quarters")
        a, b, c = (self.open("https://%s.example/" % x) for x in "abc")
        r = self.core.tauschen(a, c)
        self.assertEqual((r["id"], r["mit"], r["output"], r["slot"]), (a, c, "OUT-1", 2))
        self.assertEqual(self.rect(a), (0, 374, 640, 374))         # Feld 2 (unten links)
        self.assertEqual(self.rect(c), (0, 0, 640, 374))           # Feld 0
        self.assertEqual(self.rect(b), (640, 0, 640, 374))         # bleibt
        self.assertEqual(self.core.focused_tile, a)                # die gezogene hat den Fokus

    def test_ueber_desktops(self):
        # Hälften mit drei Kacheln: a und b auf Desktop 1, c auf Desktop 2 (sichtbar, eben geöffnet)
        with self.ohne_wachsen():
            a, b, c = (self.open("https://%s.example/" % x) for x in "abc")
        self.assertEqual(self.seiten(), ([[a, b], [c]], 1))
        self.core.tauschen(c, a)                                   # c holt sich den Platz von a
        self.assertEqual(self.seiten(), ([[c, b], [a]], 0))        # ihr Desktop wird sichtbar
        self.assertEqual(self.rect(c), (0, 0, 640, 748))
        self.assertIn(self.core.tiles[a].win, self.comp.hidden)
        self.core.tauschen(a, b)                                   # a zurück auf Desktop 1, b nach 2
        self.assertEqual(self.seiten(), ([[c, a], [b]], 0))
        self.assertEqual(self.rect(a), (640, 0, 640, 748))

    def test_fehler(self):
        a = self.open("https://a.example/")
        with self.assertRaises(ApiError) as e:
            self.core.tauschen(a, a)
        self.assertEqual(e.exception.code, "bad_params")
        with self.assertRaises(ApiError) as e:
            self.core.tauschen(a, "t999")
        self.assertEqual(e.exception.code, "not_found")
        self.assertEqual(self.rect(a), (0, 0, 640, 748))           # nichts verändert

    def test_befehl(self):
        reg = commands.build(self.core, None, None)
        a, b = self.open("https://a.example/"), self.open("https://b.example/")
        r = reg.call("kachel.tauschen", {"id": b, "mit": a})["ergebnis"]
        self.assertEqual((r["id"], r["slot"]), (b, 0))
        self.assertEqual((self.rect(b), self.rect(a)), ((0, 0, 640, 748), (640, 0, 640, 748)))
        with self.assertRaises(ApiError):
            reg.call("kachel.tauschen", {"id": a})                 # mit fehlt


class TauschenZweiBildschirme(Base):
    def setUp(self):
        Base.setUp(self)
        self.comp._outputs.append(OUT2)
        self.core.on_outputs_changed()
        self.map_all()

    def test_ueber_bildschirme(self):
        a = self.open("https://a.example/", output="OUT-1")
        b = self.open("https://b.example/", output="OUT-2")
        self.core.tauschen(a, b)
        self.assertEqual((self.core.tiles[a].output, self.core.tiles[b].output), ("OUT-2", "OUT-1"))
        self.assertEqual((self.rect(a), self.rect(b)), ((1280, 0, 640, 748), (0, 0, 640, 748)))
        self.assertEqual(self.core.focused_tile, a)


if __name__ == "__main__":
    unittest.main()
