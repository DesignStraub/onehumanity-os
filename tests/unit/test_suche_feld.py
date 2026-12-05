"""Suche: was aus der Suche geöffnet wird, bekommt das Feld der aktiven Kachel (über der die Suche liegt);
die Kachel dort rückt ans Ende (nichts geht verloren). Ohne Suche, ohne aktive Kachel oder mit eigenem Feld
(Favorit) bleibt es wie bisher: nächstes freies Feld bzw. das eigene Feld."""
import unittest

from tests.unit.test_core import Base

LINKS = (0, 0, 640, 748)          # Hälften auf 1280 × 800 (Leiste 52 px)
RECHTS = (640, 0, 640, 748)
GANZ = (0, 0, 1280, 748)


class SucheFeld(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()

    def desktops(self):
        o = self.core.snapshot()["outputs"][0]
        return o["seite"], [s["kacheln"] for s in o["seiten"]]

    def aus_der_suche(self, url, **kw):
        self.core.open_search()
        return self.open(url, **kw)

    def test_volles_layout_aktives_feld(self):
        # [A B], aktiv A: N kommt in A's Feld, A rückt ans Ende (weiterer Desktop), B bleibt
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(a)
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual((self.rect(n), self.rect(b)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[n, b], [a]]))
        self.assertEqual(self.core.focused_tile, n)
        self.assertIn(self.core.tiles[a].win, self.comp.hidden)

    def test_rechtes_feld(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(b)
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual((self.rect(a), self.rect(n)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[a, n], [b]]))

    def test_freies_feld_daneben(self):
        # [A _], aktiv A: N bekommt A's Feld, A rückt ins freie Feld (bleibt sichtbar)
        a = self.open("https://a.example/")
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual((self.rect(n), self.rect(a)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[n, a]]))

    def test_zweiter_desktop(self):
        # [A B] [C], aktiv C (Einzel-Desktop): N nimmt C's Platz, C rückt dahinter -> [A B] [N C]
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        c = self.open("https://c.example/")
        self.assertEqual(self.rect(c), GANZ)
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual(self.desktops(), (1, [[a, b], [n, c]]))
        self.assertEqual((self.rect(n), self.rect(c)), (LINKS, RECHTS))

    def test_ohne_suche_wie_bisher(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(a)
        c = self.open("https://c.example/")
        self.assertEqual(self.desktops(), (1, [[a, b], [c]]))
        self.assertEqual(self.rect(c), GANZ)

    def test_eigenes_feld_gewinnt(self):
        # Favorit mit Feld: sein Feld, nicht das der aktiven Kachel
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(a)
        n = self.aus_der_suche("https://n.example/", slot=1)
        self.assertEqual((self.rect(a), self.rect(n)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[a, n], [b]]))

    def test_ohne_aktive_kachel_naechstes_freies_feld(self):
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual(self.rect(n), LINKS)
        self.assertEqual(self.desktops(), (0, [[n]]))

    def test_system_kachel_aus_der_suche(self):
        # Auch eine System-Kachel (Einstellungen) aus der Suche nimmt das Feld der aktiven Kachel
        self.core.einstellungen_url = lambda: "http://127.0.0.1:7777/einstellungen#token=e"
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(b)
        self.core.open_search()
        e = self.core.open_tile(None, art="einstellungen")["id"]
        self.map_all()
        self.assertEqual((self.rect(a), self.rect(e)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[a, e], [b]]))


if __name__ == "__main__":
    unittest.main()
