"""Felder teilen (12.12., PLAN.md 3z): „+“ aus der Leiste auf ein Fenster ziehen. Über dem Fenster zeigt die Ebene die
Hälfte an der nächsten Kante; loslassen teilt das Feld dort, die Suche liegt im neuen Feld. Reine Funktionen in
layout.py (geteilt, teilen, kante_bei, ansicht, groesser_geteilt)."""
import unittest

from onehumanity_os import layout as L
from onehumanity_os.layout import Rect

KLEIN = Rect(0, 0, 1280, 748)      # 1280 × 800 mit Leiste (52 px)
HD = Rect(0, 0, 1920, 1028)        # 1920 × 1080 mit Leiste


class Geteilt(unittest.TestCase):
    def test_halbe_an_der_kante_neues_ans_ende(self):
        self.assertEqual(L.geteilt("full", 0, "rechts"), (L.FEIN, [(0, 0, 24, 48), (24, 0, 24, 48)]))
        self.assertEqual(L.geteilt("full", 0, "links"), (L.FEIN, [(24, 0, 24, 48), (0, 0, 24, 48)]))
        self.assertEqual(L.geteilt("full", 0, "oben"), (L.FEIN, [(0, 24, 48, 24), (0, 0, 48, 24)]))
        self.assertEqual(L.geteilt("halves", 1, "unten"),
                         (L.FEIN, [(0, 0, 24, 48), (24, 0, 24, 24), (24, 24, 24, 24)]))

    def test_ungerade_seite_das_neue_ist_die_kleinere_haelfte(self):
        L.registrieren("Schief", [(0, 0, 27, 48), (27, 0, 21, 48)], L.FEIN)
        self.addCleanup(L.entfernen, "Schief")
        self.assertEqual(L.geteilt("Schief", 0, "rechts")[1][0::2], [(0, 0, 14, 48), (14, 0, 13, 48)])
        self.assertEqual(L.geteilt("Schief", 0, "links")[1][0::2], [(13, 0, 14, 48), (0, 0, 13, 48)])

    def test_nicht_ueber_neun_felder(self):
        self.assertIsNone(L.geteilt("ninths", 4, "rechts"))

    def test_nicht_unter_der_mindestgroesse_des_rasters(self):
        """Jedes Feld mindestens 1/6 der Fläche (8 Einheiten im feinen Raster): ein Viertel lässt sich einmal teilen,
        die Hälfte davon nicht mehr."""
        self.assertIsNotNone(L.geteilt("quarters", 0, "rechts"))
        L.registrieren("Schmal", [(0, 0, 12, 48), (12, 0, 36, 48)], L.FEIN)
        self.addCleanup(L.entfernen, "Schmal")
        self.assertIsNone(L.geteilt("Schmal", 0, "rechts"))
        self.assertIsNotNone(L.geteilt("Schmal", 0, "unten"))

    def test_mit_flaeche_nicht_unter_min_feld(self):
        """Mit der Fläche: jede Hälfte mindestens 320 × 200 Punkte (wie beim Wachsen über vier Felder). Bei 1280 × 800
        lässt sich eine Hälfte nur noch übereinander teilen, bei 1920 × 1080 auch nebeneinander."""
        self.assertIsNone(L.geteilt("halves", 0, "rechts", KLEIN, 12))
        self.assertIsNone(L.geteilt("halves", 0, "links", KLEIN, 12))
        self.assertIsNotNone(L.geteilt("halves", 0, "unten", KLEIN, 12))
        self.assertIsNotNone(L.geteilt("halves", 0, "rechts", HD, 12))
        self.assertIsNone(L.geteilt("quarters", 0, "unten", KLEIN, 12))       # 172 hoch
        for kante in L.KANTEN:
            g = L.geteilt("full", 0, kante, KLEIN, 12)
            self.assertIsNotNone(g, kante)
            for r in L._px(g[0], g[1], KLEIN, 12):
                self.assertGreaterEqual((r.w, r.h), L.MIN_FELD)

    def test_falsche_eingaben(self):
        with self.assertRaises(ValueError):
            L.geteilt("full", 0, "mitte")
        with self.assertRaises(ValueError):
            L.geteilt("full", 1, "rechts")
        with self.assertRaises(ValueError):
            L.geteilt("full", True, "rechts")
        with self.assertRaises(ValueError):
            L.geteilt("gibtsnicht", 0, "rechts")


class Ansicht(unittest.TestCase):
    def tearDown(self):
        L.ansichten_behalten(())

    def test_standard_wenn_es_passt_mit_nummern(self):
        self.assertEqual(L.teilen("full", 0, "rechts"), ("halves", {0: 0}, 1))
        self.assertEqual(L.teilen("full", 0, "links"), ("halves", {0: 1}, 0))
        self.assertEqual(L.ansichten(), [])

    def test_eigene_ansicht_ohne_namen(self):
        name, nummern, neu = L.teilen("halves", 1, "unten")
        self.assertEqual((nummern, neu), ({0: 0, 1: 1}, 2))
        self.assertTrue(name.startswith(L.ANSICHT))
        self.assertTrue(L.ist_ansicht(name) and L.gilt(name))
        self.assertFalse(L.bekannt(name))                   # nicht setzbar, nicht gelistet
        self.assertNotIn(name, L.namen())
        self.assertEqual(L.felder(name), [(0, 0, 6, 12), (6, 0, 6, 6), (6, 6, 6, 6)])   # gekürzt aufs 12er-Raster
        self.assertEqual(L.raster_von(name), L.RASTER)
        self.assertEqual(L.bruchteile(name), [[0, 0, 0.5, 1], [0.5, 0, 1, 0.5], [0.5, 0.5, 1, 1]])

    def test_gleiche_felder_gleicher_name(self):
        a = L.teilen("halves", 1, "unten")[0]
        b = L.ansicht(L.RASTER, [(0, 0, 6, 12), (6, 0, 6, 6), (6, 6, 6, 6)])[0]
        c = L.ansicht(L.FEIN, [(0, 0, 24, 48), (24, 0, 24, 24), (24, 24, 24, 24)])[0]
        self.assertEqual(a, b)
        self.assertEqual(a, c)
        self.assertEqual(len(L.ansichten()), 1)

    def test_feines_raster_bleibt_fein(self):
        name = L.ansicht(L.FEIN, [(0, 0, 30, 48), (30, 0, 18, 48)])[0]
        self.assertEqual((L.raster_von(name), L.felder(name)), (L.FEIN, [(0, 0, 30, 48), (30, 0, 18, 48)]))

    def test_ohne_standard_bleibt_die_reihenfolge(self):
        """Ein geladener Arbeitsraum nennt seine Kacheln nach seinen Feldern: Hälften in umgekehrter Reihenfolge bleiben
        dann eine eigene Ansicht."""
        self.assertEqual(L.ansicht(L.RASTER, [(6, 0, 6, 12), (0, 0, 6, 12)])[0], "halves")
        name, nummern = L.ansicht(L.RASTER, [(6, 0, 6, 12), (0, 0, 6, 12)], standard=False)
        self.assertTrue(L.ist_ansicht(name))
        self.assertEqual(nummern, [0, 1])

    def test_ungueltige_felder(self):
        with self.assertRaises(L.LayoutFehler):
            L.ansicht(L.RASTER, [(0, 0, 8, 12), (6, 0, 6, 12)])        # überlappen
        with self.assertRaises(L.LayoutFehler):
            L.ansicht(24, [(0, 0, 24, 24)])                            # Raster gibt es nicht

    def test_aufraeumen(self):
        a = L.teilen("halves", 1, "unten")[0]
        b = L.teilen("halves", 0, "unten")[0]
        L.ansichten_behalten({b})
        self.assertEqual(L.ansichten(), [b])
        self.assertFalse(L.gilt(a))
        with self.assertRaises(ValueError):
            L.felder(a)

    def test_gilt(self):
        self.assertTrue(L.gilt("halves"))
        self.assertFalse(L.gilt(L.ENTWURF))
        self.assertFalse(L.gilt("gibtsnicht"))
        self.assertFalse(L.gilt(None))


class KanteBei(unittest.TestCase):
    R = (100, 200, 400, 200)

    def test_naechste_kante_im_verhaeltnis(self):
        self.assertEqual(L.kante_bei(self.R, 120, 300), "links")
        self.assertEqual(L.kante_bei(self.R, 480, 300), "rechts")
        self.assertEqual(L.kante_bei(self.R, 300, 215), "oben")
        self.assertEqual(L.kante_bei(self.R, 300, 390), "unten")
        # 60 px vom linken Rand sind 15 % der Breite, 40 px vom oberen 20 % der Höhe: links ist näher; 90 px sind 22,5 %
        self.assertEqual(L.kante_bei(self.R, 160, 240), "links")
        self.assertEqual(L.kante_bei(self.R, 190, 240), "oben")

    def test_nur_erlaubte(self):
        self.assertEqual(L.kante_bei(self.R, 120, 280, ("oben", "unten")), "oben")
        self.assertEqual(L.kante_bei(self.R, 120, 320, ("oben", "unten")), "unten")
        self.assertEqual(L.kante_bei(self.R, 300, 215, ("rechts",)), "rechts")
        self.assertIsNone(L.kante_bei(self.R, 300, 300, ()))

    def test_gleichstand_in_fester_reihenfolge(self):
        self.assertEqual(L.kante_bei((0, 0, 100, 100), 50, 50), "links")
        self.assertEqual(L.kante_bei((0, 0, 100, 100), 50, 50, ("unten", "oben")), "oben")


class GroesserGeteilt(unittest.TestCase):
    def tearDown(self):
        L.ansichten_behalten(())

    def test_groesstes_feld_an_der_laengeren_seite(self):
        """Linke Hälfte und rechts zwei Viertel: Die Hälfte ist am größten und höher als breit, sie wird unten geteilt –
        das ergibt Viertel, das Neue unten links."""
        ansicht = L.teilen("halves", 1, "unten")[0]
        self.assertEqual(L.groesser_geteilt(ansicht, KLEIN, 12), ("quarters", {0: 0, 1: 1, 2: 3}, 2))

    def test_breites_feld_nebeneinander(self):
        """Oben ein breites Feld (1256 × 356), darunter zwei: Das breite ist am größten und wird rechts geteilt – das
        ergibt Viertel, das Neue oben rechts; die beiden unteren heißen danach wie in den Vierteln."""
        ansicht = L.teilen(L.teilen("full", 0, "unten")[0], 1, "rechts")[0]
        self.assertEqual(L.felder(ansicht), [(0, 0, 12, 6), (0, 6, 6, 6), (6, 6, 6, 6)])
        self.assertEqual(L.groesser_geteilt(ansicht, KLEIN, 12), ("quarters", {0: 0, 1: 2, 2: 3}, 1))

    def test_sonst_die_andere_seite(self):
        """Ein Feld, breiter als hoch (622 × 548), nebeneinander geteilt aber zu schmal (305): dann übereinander."""
        flach = Rect(0, 0, 1280, 560)
        ansicht = L.ansicht(L.RASTER, [(0, 0, 6, 12), (6, 0, 6, 12)], standard=False)[0]
        self.assertGreater(*L.slot_rects(ansicht, flach, 12)[0][2:])
        name, nummern, neu = L.groesser_geteilt(ansicht, flach, 12)
        self.assertEqual((L.felder(name)[neu], nummern), ((0, 6, 6, 6), {0: 0, 1: 1}))

    def test_nichts_mehr_frei(self):
        """Viertel bei 1280 × 800: Jede Hälfte eines Viertels wäre zu klein."""
        ansicht = L.ansicht(L.RASTER, [(0, 0, 6, 6), (6, 0, 6, 6), (0, 6, 6, 6), (6, 6, 6, 6)], standard=False)[0]
        self.assertIsNone(L.groesser_geteilt(ansicht, KLEIN, 12))
        self.assertIsNotNone(L.groesser_geteilt(ansicht, HD, 12))

    def test_gewachsen_und_naechstes(self):
        ansicht = L.teilen("halves", 1, "unten")[0]
        e = [("a", 0), ("b", 1), ("c", 2)]
        self.assertEqual(L.gewachsen(ansicht, e, KLEIN, 12), ("quarters", [("a", 0), ("b", 1), ("c", 3)]))
        self.assertIsNone(L.gewachsen(ansicht, e))                      # ohne Fläche: kein Teilen
        self.assertIsNone(L.gewachsen(ansicht, e[:2], KLEIN, 12))       # ein Feld frei: kein Wachsen
        lay, danach = L.naechstes(ansicht, e, True, KLEIN, 12)
        self.assertEqual((lay, danach[-1]), ("quarters", (L.NEU, 2)))
        lay, danach = L.naechstes(ansicht, e, False, KLEIN, 12)        # beim Anpassen: weiterer Desktop
        self.assertEqual((lay, danach[-1]), (ansicht, (L.NEU, 3)))

    def test_eigene_layouts_wachsen_weiter_nicht(self):
        L.registrieren("Breit", [(0, 0, 8, 12), (8, 0, 4, 12)])
        self.addCleanup(L.entfernen, "Breit")
        self.assertIsNone(L.gewachsen("Breit", [("a", 0), ("b", 1)], KLEIN, 12))


if __name__ == "__main__":
    unittest.main()
