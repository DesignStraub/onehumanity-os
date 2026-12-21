"""Plus in freien Feldern: Jedes freie Feld des sichtbaren Desktops – ohne Kachel jedes Feld des Layouts – zeichnet
die System-Ebene mit feinem Rand und Plus. Ein Klick öffnet die Suche über diesem Feld (kleines Feld: über der
Fläche der Ausgabe); was sie öffnet, kommt genau dorthin. Kein eigener Prozess, keine Rolle, kein Token."""
import unittest

from onehumanity_os import ebene as E
from onehumanity_os.core import ApiError
from onehumanity_os.ebene_dienst import EbeneDienst

from tests.unit.test_core import OUT2, Base
from tests.unit.test_ebene import FakeEbene

LINKS = (0, 0, 640, 748)          # Hälften auf 1280 × 800 (Leiste 52 px, Abstand 0)
RECHTS = (640, 0, 640, 748)
GANZ = (0, 0, 1280, 748)


class _Ebene(FakeEbene):
    def ausgaben_geaendert(self):       # neue Ausgabe: die echte Ebene startet neu
        pass


class PlusBasis(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core.sperre_url = lambda: "http://127.0.0.1:7777/sperre#token=y"
        self.core._start_suche()
        self.map_all()
        self.e = _Ebene()
        self.core.set_ebene(self.e)

    def plus(self, name="OUT-1"):
        return [tuple(r) for r in self.e.bilder[-1]["ausgaben"][name]["plus"]]

    def suche(self):
        v = self.core.suche
        return self.comp.shown.get(v.win) if v.offen else None

    def desktops(self):
        o = self.core.snapshot()["outputs"][0]
        return o["seite"], [s["kacheln"] for s in o["seiten"]]


class FreieFelder(PlusBasis):
    def test_leerer_bildschirm_jedes_feld(self):
        self.assertEqual(self.plus(), [LINKS, RECHTS])            # Hälften, keine Kachel
        self.core.set_layout(None, "full")
        self.assertEqual(self.plus(), [GANZ])

    def test_freies_feld_neben_der_kachel(self):
        self.open("https://a.example/")
        self.assertEqual(self.plus(), [RECHTS])
        self.open("https://b.example/")
        self.assertEqual(self.plus(), [])
        self.open("https://c.example/")                          # weiterer Desktop: keine freien Felder
        self.assertEqual(self.plus(), [])

    def test_viertel(self):
        self.core.set_layout(None, "quarters")
        a = self.open("https://a.example/")
        self.assertEqual(self.core._eff(self.core.tiles[a]), 0)
        self.assertEqual(self.plus(), [(640, 0, 640, 374), (0, 374, 640, 374), (640, 374, 640, 374)])

    def test_kachel_ohne_fenster_belegt_ihr_feld(self):
        self.core.open_tile("https://a.example/")                # Prozess läuft, Fenster kommt noch
        self.assertEqual(self.plus(), [RECHTS])

    def test_feld_einer_ladenden_kachel_hat_rand(self):
        """Bis ihr Fenster erscheint, zeichnet die Ebene im Feld den feinen Rand ohne Plus (Befund 6.12.: sonst ein
        schwarzes Loch, wo eben noch das Plus war)."""
        self.core.open_tile("https://a.example/")
        self.assertEqual(self.e.bilder[-1]["ausgaben"]["OUT-1"]["laden"], [list(LINKS)])
        self.map_all()
        self.assertNotIn("laden", self.e.bilder[-1]["ausgaben"]["OUT-1"])

    def test_kein_rand_unter_der_offenen_suche(self):
        self.core.plus_klick("OUT-1", 900, 300)                  # Suche über dem rechten Feld
        self.core.open_tile("https://n.example/")                # kommt dorthin, Fenster fehlt noch
        self.assertNotIn("laden", self.e.bilder[-1]["ausgaben"]["OUT-1"])
        self.core.close_search()
        self.assertEqual(self.e.bilder[-1]["ausgaben"]["OUT-1"]["laden"], [list(RECHTS)])

    def test_mit_abstand(self):
        self.core.set_darstellung(gap=12)
        self.assertEqual(self.plus(), [(12, 12, 622, 724), (646, 12, 622, 724)])

    def test_zweite_ausgabe_in_eigenen_koordinaten(self):
        self.comp._outputs.append(OUT2)
        self.core.on_outputs_changed()
        self.map_all()
        self.assertEqual(self.plus("OUT-2"), [LINKS, RECHTS])
        self.open("https://a.example/", output="OUT-2")
        self.assertEqual((self.plus("OUT-1"), self.plus("OUT-2")), ([LINKS, RECHTS], [RECHTS]))

    def test_gesperrt_kein_plus_und_kein_klick(self):
        self.core.sperren()
        self.assertEqual(self.plus(), [])
        with self.assertRaises(ApiError):
            self.core.plus_klick("OUT-1", 100, 100)
        self.core.entsperren()
        self.assertEqual(self.plus(), [LINKS, RECHTS])

    def test_beim_anpassen_kein_plus(self):
        self.core.aufteilung_anpassen()
        self.assertEqual(self.plus(), [])
        self.core.aufteilung_abbrechen()
        self.assertEqual(self.plus(), [LINKS, RECHTS])


class KlickOeffnetSuche(PlusBasis):
    def test_freies_feld_neben_kachel(self):
        a = self.open("https://a.example/")
        r = self.core.plus_klick("OUT-1", 900, 300)
        self.assertEqual((r["offen"], r["feld"], tuple(r["rect"])), (True, 1, RECHTS))
        self.assertEqual(self.suche(), RECHTS)                    # Suche über dem Feld, mit Fokus
        self.assertEqual(self.comp.focused, self.core.suche.win)
        self.assertEqual(self.plus(), [])                         # die Ebene liegt oben: unter der Suche kein Plus
        n = self.open("https://n.example/")
        self.assertEqual((self.rect(a), self.rect(n)), (LINKS, RECHTS))   # a bleibt, n kommt ins Feld
        self.core.close_search()
        self.assertIsNone(self.core._suche_ziel)
        self.assertEqual(self.core.focused_tile, n)
        self.assertEqual(self.comp.focused, self.core.tiles[n].win)

    def test_leerer_bildschirm_rechts_oder_links(self):
        r = self.core.plus_klick("OUT-1", 900, 100)
        self.assertEqual((r["feld"], self.suche(), self.plus()), (1, RECHTS, [LINKS]))
        n = self.open("https://n.example/")
        self.assertEqual(self.rect(n), RECHTS)
        self.core.close_search()
        self.assertEqual(self.plus(), [LINKS])
        r = self.core.plus_klick("OUT-1", 100, 100)
        self.assertEqual((r["feld"], self.suche()), (0, LINKS))
        m = self.open("https://m.example/")
        self.assertEqual((self.rect(m), self.rect(n)), (LINKS, RECHTS))

    def test_viertel_suche_im_feld(self):
        # Seit 8.12. abends liegt die Suche auch über einem Viertel (640 × 374) im Feld; die übrigen Plus bleiben
        self.core.set_layout(None, "quarters")
        self.open("https://a.example/")
        r = self.core.plus_klick("OUT-1", 900, 600)               # unten rechts
        self.assertEqual((r["feld"], self.suche()), (3, (640, 374, 640, 374)))
        self.assertEqual(self.plus(), [(640, 0, 640, 374), (0, 374, 640, 374)])
        n = self.open("https://n.example/")
        self.assertEqual(self.rect(n), (640, 374, 640, 374))

    def test_ohne_plus_passiert_nichts(self):
        self.open("https://a.example/")
        self.open("https://b.example/")
        self.assertEqual(self.core.plus_klick("OUT-1", 900, 300), {"offen": False, "feld": None})
        self.assertIsNone(self.suche())
        self.assertEqual(self.core.plus_klick("OUT-1", 5000, 300)["feld"], None)    # außerhalb
        with self.assertRaises(ApiError):
            self.core.plus_klick("OUT-9", 10, 10)                 # unbekannte Ausgabe

    def test_auf_der_offenen_suche_kein_zweiter_klick(self):
        self.core.plus_klick("OUT-1", 900, 100)
        n = self.core.suche_seq
        self.assertEqual(self.core.plus_klick("OUT-1", 900, 100)["feld"], None)    # Plus liegt unter der Suche
        self.assertEqual(self.core.suche_seq, n)
        r = self.core.plus_klick("OUT-1", 100, 100)               # anderes Plus: Suche zieht dorthin
        self.assertEqual((r["feld"], self.suche(), self.plus()), (0, LINKS, [RECHTS]))

    def test_normale_suche_vergisst_das_ziel(self):
        a = self.open("https://a.example/")
        self.core.plus_klick("OUT-1", 900, 300)
        self.core.open_search()                                   # z. B. Super: über der aktiven Kachel
        self.assertIsNone(self.core._suche_ziel)
        self.assertEqual((self.suche(), self.plus()), (LINKS, [RECHTS]))
        n = self.open("https://n.example/")                       # wie ohne Plus: ersetzt die aktive Kachel
        self.assertEqual(self.rect(n), LINKS)
        self.assertNotIn(a, self.core.tiles)

    def test_feld_inzwischen_belegt(self):
        a = self.open("https://a.example/")
        self.core.plus_klick("OUT-1", 900, 300)
        f = self.open("https://f.example/", slot=1, focus=False)  # z. B. Favorit ins Feld
        n = self.open("https://n.example/")
        # nichts verdrängt: nächster freier Platz, dafür wächst die Ansicht (seit 21.12., 3zj; vorher Desktop 2)
        self.assertEqual(self.desktops(), (0, [[a, n, f]]))

    def test_andere_ausgabe(self):
        self.comp._outputs.append(OUT2)
        self.core.on_outputs_changed()
        self.map_all()
        r = self.core.plus_klick("OUT-2", 100, 100)               # Fokus liegt auf OUT-1
        self.assertEqual((r["feld"], self.suche()), (0, (1280, 0, 640, 748)))
        n = self.open("https://n.example/")
        self.assertEqual((self.core.tiles[n].output, self.rect(n)), ("OUT-2", (1280, 0, 640, 748)))

    def test_suche_neu_gestartet_vergisst_das_ziel(self):
        self.core.plus_klick("OUT-1", 900, 100)
        self.core._start_suche()
        self.assertIsNone(self.core._suche_ziel)
        self.assertIsNone(self.core._suche_lage)


class _KernMitPlus:
    shutting_down = False

    def __init__(self):
        self.klicks = []

    def plus_klick(self, ausgabe, x, y):
        self.klicks.append((ausgabe, x, y))
        if ausgabe == "gesperrt":
            raise ApiError(423, "locked", "gesperrt")
        return {"offen": True, "feld": 1}


class DienstMeldetKlick(unittest.TestCase):
    def test_geprueft_weitergeben(self):
        kern = _KernMitPlus()
        d = EbeneDienst(kern, None, {}, "/")
        d._plus({"ausgabe": "OUT-1", "x": 900, "y": 300})
        for bad in ({"ausgabe": "OUT-1", "x": True, "y": 3}, {"ausgabe": 1, "x": 1, "y": 1},
                    {"ausgabe": "OUT-1", "x": 1.5, "y": 1}, {"x": 1, "y": 1}, {"ausgabe": "OUT-1", "x": "1", "y": 1}):
            d._plus(bad)
        d._plus({"ausgabe": "gesperrt", "x": 1, "y": 1})          # Fehler des Kerns: nur ins Protokoll
        self.assertEqual(kern.klicks, [("OUT-1", 900, 300), ("gesperrt", 1, 1)])


def px(lw, x, y):
    i = (y * lw.w + x) * 4
    b, g, r, a = lw.buf[i:i + 4]
    return r, g, b, a


class PlusZeichnen(unittest.TestCase):
    FELD = [10, 10, 180, 140]
    MITTE = (10 + 90, 10 + 70)

    def zeichne(self, bg="#1d1d1f", plus=None, felder=None, **kw):
        lw = E.Leinwand(bytearray(200 * 160 * 4), 200, 160)
        bild = {"bg": bg, "akzent": "#0071e3", "radius": 10,
                "ausgaben": {"A": {"kacheln": [], "fokus": None, "felder": [],
                                   "plus": [self.FELD] if felder is None else felder}}}
        E.zeichne(lw, bild, "A", plus=plus, **kw)
        return lw

    def test_ruhig_rand_plus_sonst_durchsichtig(self):
        lw = self.zeichne()
        mx, my = self.MITTE
        self.assertGreater(px(lw, mx, my)[3], 100)                # Plus in der Mitte
        self.assertGreater(px(lw, mx, my - 20)[3], 0)            # Kreis um das Plus
        self.assertGreater(px(lw, 10, my)[3], 0)                 # feiner Rand innen an der Kante
        self.assertGreater(px(lw, mx, 10)[3], 0)
        self.assertEqual(px(lw, 9, my)[3], 0)                    # außen nichts
        self.assertEqual(px(lw, 30, 30)[3], 0)                   # sonst durchsichtig
        self.assertEqual(px(lw, 10, 10)[3], 0)                   # Ecke abgerundet

    def test_hover_hebt_das_feld_druck_mehr(self):
        ruhig, hover, druck = self.zeichne(), self.zeichne(plus=(0, "hover")), self.zeichne(plus=(0, "druck"))
        mx, my = self.MITTE
        self.assertGreater(px(hover, 30, 30)[3], 0)                                     # ganze Fläche getönt
        self.assertGreater(px(druck, 30, 30)[3], px(hover, 30, 30)[3])
        self.assertGreater(px(hover, mx, my)[3], px(ruhig, mx, my)[3])                  # Plus kräftiger
        self.assertGreater(px(hover, 10, my)[3], px(ruhig, 10, my)[3])                  # Rand kräftiger
        self.assertEqual(self.zeichne(plus=(1, "hover")).buf, ruhig.buf)                # anderer Index: ruhig

    def test_farben_nach_hintergrund(self):
        mx, my = self.MITTE
        r, g, b, a = px(self.zeichne(bg="#1d1d1f", plus=(0, "hover")), mx, my)
        self.assertGreater(r * 255 // a, 200)                    # dunkler Grund: helles Plus
        r, g, b, a = px(self.zeichne(bg="#f5f5f7", plus=(0, "hover")), mx, my)
        self.assertLess(r * 255 // a, 60)                        # heller Grund: dunkles Plus
        self.assertTrue(E.hell((245, 245, 247)) and not E.hell((29, 29, 31)))
        self.assertTrue(E.hell((140, 140, 140)) and not E.hell((115, 115, 115)))

    def test_beim_ziehen_kein_plus(self):
        self.assertEqual(self.zeichne(ohne_plus=True).buf, bytes(200 * 160 * 4))
        lw = E.Leinwand(bytearray(200 * 160 * 4), 200, 160)
        bild = {"bg": "#1d1d1f", "akzent": "#0071e3", "radius": 10,
                "ausgaben": {"A": {"kacheln": [], "felder": [[10, 10, 80, 140], [100, 10, 90, 140]],
                                   "plus": [[100, 10, 90, 140]]}}}
        E.zeichne(lw, bild, "A", ziel=0)
        self.assertEqual(px(lw, 145, 80), (0, 0, 0, 0))          # Zielfeld getönt, das Plus daneben nicht da

    def test_kreis_nur_einmal_berechnet_und_am_rand_abgeschnitten(self):
        E._KREISE.clear()
        self.zeichne(plus=(0, "hover"))
        n = len(E._KREISE)
        self.zeichne(plus=(0, "hover"))
        self.zeichne(plus=(0, "hover"), bg="#1d1d1f")
        self.assertEqual((n, len(E._KREISE)), (1, 1))            # beim Darüberfahren wird nur kopiert
        lw = self.zeichne(felder=[[120, 90, 120, 120]])          # Feld ragt über die Leinwand: kein Fehler
        self.assertGreater(px(lw, 199, 159)[3], 0)

    def test_ladende_kachel_nur_rand(self):
        lw = E.Leinwand(bytearray(200 * 160 * 4), 200, 160)
        bild = {"bg": "#1d1d1f", "akzent": "#0071e3", "radius": 10,
                "ausgaben": {"A": {"kacheln": [], "fokus": None, "felder": [], "plus": [], "laden": [self.FELD]}}}
        E.zeichne(lw, bild, "A")
        mx, my = self.MITTE
        self.assertEqual(px(lw, 10, my), px(self.zeichne(), 10, my))   # derselbe Rand wie beim freien Feld
        self.assertGreater(px(lw, 10, my)[3], 0)
        self.assertEqual((px(lw, mx, my)[3], px(lw, 9, my)[3], px(lw, 30, 30)[3]), (0, 0, 0))   # kein Plus
        E.zeichne(lw, bild, "A", ohne_plus=True)                  # beim Alt+Ziehen nicht
        self.assertEqual(lw.buf, bytes(200 * 160 * 4))
        self.assertEqual(E.laden_von({"laden": [[1, 2, 3, 4]]}), [(1, 2, 3, 4)])
        for bad in ([[1, 2, 3]], "x", [[0, 0, 1, 1]] * 65):
            self.assertEqual(E.laden_von({"laden": bad}), [])
        self.assertEqual(E.laden_von({}), [])

    def test_kleines_feld_nur_rand(self):
        lw = self.zeichne(felder=[[10, 10, 30, 30]])
        self.assertGreater(px(lw, 10, 25)[3], 0)
        self.assertEqual(px(lw, 25, 25)[3], 0)

    def test_pruefen(self):
        self.assertEqual(E.plus_von({"plus": [[1, 2, 3, 4], [5, 6, 7, 8]]}), [(1, 2, 3, 4), (5, 6, 7, 8)])
        for bad in ([[1, 2, 3]], [[0, 0, 0, 5]], [[0, 0, 5, True]], "x", [[0, 0, 99999, 5]], [[0, 0, 1, 1]] * 65):
            self.assertEqual(E.plus_von({"plus": bad}), [])
        self.assertEqual(E.plus_von({}), [])
        self.assertEqual(self.zeichne(felder=[[1, 2, 3]]).buf, bytes(200 * 160 * 4))   # ungültig: nichts, kein Fehler
        felder = [(12, 12, 622, 724), (646, 12, 622, 724)]
        self.assertEqual((E.plus_bei(felder, 12, 12), E.plus_bei(felder, 1267, 735)), (0, 1))
        self.assertIsNone(E.plus_bei(felder, 640, 300))           # im Abstand: kein Feld
        self.assertIsNone(E.plus_bei(felder, 634, 300))

    def test_eingabe_region(self):
        a = {"plus": [[12, 12, 622, 724]],
             "anpassen": {"stand": 1, "griffe": [{"nr": 0, "achse": "x", "linie": 640, "von": 12, "bis": 736,
                                                  "stufen": [[6, 640]]}]}}
        self.assertEqual(E.eingabe_rects(a), ((631, 12, 18, 724), (12, 12, 622, 724)))
        self.assertEqual(E.eingabe_rects({}), ())

    def test_hand_zeiger(self):
        n = E.ZEIGER_GROESSE
        bild = E.zeiger_hand()
        self.assertEqual(len(bild), n * n * 4)
        hx, hy = E.ZEIGER_PUNKT["hand"]
        self.assertEqual(bild[(hy * n + hx) * 4:(hy * n + hx) * 4 + 4], b"\x00\x00\x00\xff")   # Fingerspitze
        self.assertEqual(bild[0:4], bytes(4))                                                    # sonst durchsichtig
        weiss = sum(1 for i in range(0, len(bild), 4) if bild[i:i + 4] == b"\xff\xff\xff\xff")
        self.assertGreater(weiss, 100)
        self.assertEqual(len(E.zeiger_bild("x")), len(bild))     # gleiche Größe wie der Doppelpfeil


if __name__ == "__main__":
    unittest.main()
