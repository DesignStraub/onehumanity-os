"""Fenster der Ansicht per Tastatur (6.12.): Alt+Tab gibt der nächsten Kachel den Fokus (kachel.fokus), Super+F
zeigt die aktive Kachel allein und wieder in der vorigen Aufteilung (kachel.allein). Ein weiteres Fenster in die
Ansicht (Super+N) prüft test_suche_feld."""
import unittest

from tests.unit.test_core import OUT2, ApiError, Base


class FokusWechseln(Base):
    def desktop(self):
        o = self.core.snapshot()["outputs"][0]
        return o["seite"]

    def test_reihum_ueber_desktops(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        with self.ohne_wachsen():
            c = self.open("https://c.example/")      # Hälften: c auf Desktop 2
        self.core.focus_tile(a)
        folge = []
        for _ in range(4):
            folge.append((self.core.fokus_wechseln(1)["focused"], self.desktop()))
        self.assertEqual(folge, [(b, 0), (c, 1), (a, 0), (b, 0)])
        self.assertEqual(self.core.focused_tile, b)

    def test_zurueck(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(a)
        self.assertEqual(self.core.fokus_wechseln(-1)["focused"], b)
        self.assertEqual(self.core.fokus_wechseln(-1)["focused"], a)

    def test_reihenfolge_der_felder_nicht_des_oeffnens(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.move_tile(a, direction="next")      # tauscht: [b a]
        self.core.focus_tile(b)
        self.assertEqual(self.core.fokus_wechseln(1)["focused"], a)

    def test_fenster_bekommt_den_fokus(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(a)
        self.core.fokus_wechseln(1)
        self.assertEqual(self.comp.focused, self.core.tiles[b].win)

    def test_eine_kachel_bleibt(self):
        a = self.open("https://a.example/")
        self.assertEqual(self.core.fokus_wechseln(1)["focused"], a)

    def test_ohne_kachel(self):
        with self.assertRaises(ApiError) as cm:
            self.core.fokus_wechseln(1)
        self.assertEqual(cm.exception.code, "no_tile")


class FokusZweiBildschirme(Base):
    def setUp(self):
        Base.setUp(self)
        self.comp._outputs.append(OUT2)
        self.core.sync_outputs()
        self.map_all()

    def test_ueber_bildschirme(self):
        a = self.open("https://a.example/", output="OUT-1")
        b = self.open("https://b.example/", output="OUT-2")
        self.core.focus_tile(a)
        self.assertEqual(self.core.fokus_wechseln(1)["focused"], b)
        self.assertEqual(self.core.fokus_wechseln(1)["focused"], a)


class Allein(Base):
    def test_hin_und_zurueck(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(b)
        r = self.core.allein()
        self.assertEqual((r["layout"], r["allein"]), ("full", True))
        self.assertEqual(self.rect(b), (0, 0, 1280, 748))     # die aktive bleibt sichtbar
        self.assertIn(self.core.tiles[a].win, self.comp.hidden)
        r = self.core.allein()
        self.assertEqual((r["layout"], r["allein"]), ("halves", False))
        self.assertEqual((self.rect(a), self.rect(b)), ((0, 0, 640, 748), (640, 0, 640, 748)))
        self.assertEqual(self.core.focused_tile, b)

    def test_selbst_gewaehltes_layout_vergisst_den_rueckweg(self):
        a = self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.focus_tile(a)
        self.core.allein()
        self.core.set_layout("OUT-1", "quarters")
        r = self.core.allein()                               # wieder allein, gemerkt ist jetzt Viertel
        self.assertEqual(r["layout"], "full")
        self.assertEqual(self.core.allein()["layout"], "quarters")

    def test_schon_voll_ohne_rueckweg(self):
        a = self.open("https://a.example/")
        self.core.set_layout("OUT-1", "full")
        self.core.focus_tile(a)
        r = self.core.allein()
        self.assertEqual((r["layout"], r["allein"]), ("full", True))
        self.assertEqual(self.core.layouts["OUT-1"], "full")

    def test_wachsen_vergisst_den_rueckweg(self):
        a = self.open("https://a.example/")
        self.core.focus_tile(a)
        self.core.allein()                                   # gemerkt: Hälften
        self.core._wachsen("OUT-1")                          # Super+N bei voller Ansicht: Voll -> Hälften
        self.assertEqual(self.core._vor_allein, {})

    def test_ohne_aktive_kachel(self):
        with self.assertRaises(ApiError) as cm:
            self.core.allein()
        self.assertEqual(cm.exception.code, "no_tile")


if __name__ == "__main__":
    unittest.main()
