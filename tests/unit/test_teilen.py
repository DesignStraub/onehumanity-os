"""Felder teilen (12.12., PLAN.md 3z): „+“ aus der Leiste auf ein Fenster ziehen. Über dem Fenster zeigt die Ebene die
Hälfte an der nächsten Kante; loslassen teilt das Feld dort, die Suche liegt im neuen Feld. Reine Funktionen in
layout.py (geteilt, teilen, kante_bei, ansicht, groesser_geteilt), dazu Kern, Befehle, Ebene und Arbeitsraum."""
import json
import os
import re
import unittest

from onehumanity_os import ablegen as AB
from onehumanity_os import commands
from onehumanity_os import layout as L
from onehumanity_os import schema
from onehumanity_os.core import ApiError
from onehumanity_os.layout import Rect
from onehumanity_os.workspace import Workspaces

from .test_core import OUT2, Base
from .test_ebene import FakeEbene, px

KLEIN = Rect(0, 0, 1280, 748)      # 1280 × 800 mit Leiste (52 px)
HD = Rect(0, 0, 1920, 1028)        # 1920 × 1080 mit Leiste
# Kern der Tests: 1280 × 800, Leiste unten (0, 748, 1280, 52), Abstand 0
LEISTE = (0, 748, 1280, 52)
GANZ, LINKS, RECHTS = (0, 0, 1280, 748), (0, 0, 640, 748), (640, 0, 640, 748)
OBEN, UNTEN = (0, 0, 1280, 374), (0, 374, 1280, 374)
SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")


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


def geteilte():
    """Eigene Ansichten ohne die festen zusammengelegten Fassungen (L.passend, 22.12.), die das Modul immer kennt."""
    return [n for n in L.ansichten() if L.zusammen_von(n) is None]


class Ansicht(unittest.TestCase):
    def tearDown(self):
        L.ansichten_behalten(())

    def test_standard_wenn_es_passt_mit_nummern(self):
        self.assertEqual(L.teilen("full", 0, "rechts"), ("halves", {0: 0}, 1))
        self.assertEqual(L.teilen("full", 0, "links"), ("halves", {0: 1}, 0))
        self.assertEqual(geteilte(), [])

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
        self.assertEqual(len(geteilte()), 1)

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
        self.assertEqual(geteilte(), [b])
        self.assertEqual(len(L.ansichten()), 5)                 # b und die vier festen bleiben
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


def lage(px_, py, leiste=LEISTE):
    """Lage für suche.plus_* in Zehntausendsteln der Seite der Leiste, die genau auf (px_, py) fällt (ablegen.punkt)."""
    ox, oy, ow, oh = leiste
    x, y = -(-(px_ - ox) * AB.SKALA // ow), -(-(py - oy) * AB.SKALA // oh)
    assert AB.punkt(leiste, x, y) == (px_, py)
    return x, y


class Ebene(FakeEbene):
    def ausgaben_geaendert(self):
        pass


class Kern(Base):
    """Kern: „+“ aus der Leiste ziehen (plus_ziehen), loslassen (plus_ablegen); die Ebene zeigt das neue Feld."""

    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.ebene = Ebene()
        self.core.set_ebene(self.ebene)
        self.map_all()
        self.core.set_layout("OUT-1", "full")
        self.a = self.open("https://a.example/")

    def tearDown(self):
        L.ansichten_behalten(())

    def ziehen(self, x, y, **kw):
        return self.core.plus_ziehen("OUT-1", *lage(x, y), **kw)

    def ablegen(self, x, y):
        r = self.core.plus_ablegen("OUT-1", *lage(x, y))
        self.map_all()
        return r

    def bild(self):
        return self.ebene.bilder[-1]["ausgaben"]["OUT-1"]

    def layout(self):
        return self.core.layouts["OUT-1"]

    def test_ziehen_zeigt_die_haelfte_und_aendert_nichts(self):
        self.assertEqual(self.ziehen(1000, 300), {"ziel": "teilen", "kante": "rechts"})
        self.assertEqual(self.bild()["neu"], list(RECHTS))
        self.assertNotIn("ablage", self.bild())
        self.assertEqual((self.layout(), self.rect(self.a)), ("full", GANZ))
        self.assertEqual(self.ziehen(300, 700), {"ziel": "teilen", "kante": "unten"})
        self.assertEqual(self.bild()["neu"], list(UNTEN))
        n = len(self.ebene.bilder)
        self.ziehen(310, 710)                        # dasselbe Ziel: kein neues Bild
        self.assertEqual(len(self.ebene.bilder), n)
        self.assertEqual(self.ziehen(0, 0, ende=True), {"ziel": None, "kante": None})
        self.assertNotIn("neu", self.bild())

    def test_loslassen_teilt_die_suche_liegt_im_neuen_feld_esc_nimmt_zurueck(self):
        self.ziehen(1000, 300)
        r = self.ablegen(1000, 300)
        self.assertEqual((r["abgelegt"], r["feld"], r["offen"], r["ausgabe"]), ("teilen", 1, True, "OUT-1"))
        self.assertEqual((self.layout(), self.rect(self.a), self.core._suche_lage), ("halves", LINKS, RECHTS))
        self.assertTrue(self.core._suche_frei)       # wie nach „+“: „Neues Fenster“
        self.assertNotIn("neu", self.bild())
        self.core.close_search()
        self.assertEqual((self.layout(), self.rect(self.a)), ("full", GANZ))
        self.assertIsNone(self.core._vorlaeufig)

    def test_geoeffnet_bleibt(self):
        self.ablegen(1000, 300)
        n = self.open("https://n.example/")
        self.core.close_search()
        self.assertEqual((self.layout(), self.rect(self.a), self.rect(n)), ("halves", LINKS, RECHTS))

    def test_eigene_ansicht_das_fenster_bleibt_in_seiner_haelfte(self):
        self.ablegen(300, 700)                       # unten: eigene Ansicht
        lay = self.layout()
        self.assertTrue(L.ist_ansicht(lay))
        self.assertEqual((self.rect(self.a), self.core._suche_lage), (OBEN, UNTEN))
        n = self.open("https://n.example/")
        self.core.close_search()
        self.assertEqual(self.layout(), lay)
        # links auf n: n rückt nach rechts, das Neue kommt links unten hin (untereinander wäre es zu niedrig)
        self.assertEqual(self.ziehen(100, 600), {"ziel": "teilen", "kante": "links"})
        self.ablegen(100, 600)
        self.assertEqual((self.rect(self.a), self.rect(n), self.core._suche_lage),
                         (OBEN, (640, 374, 640, 374), (0, 374, 640, 374)))
        s = self.core.snapshot()
        neu = s["outputs"][0]["layout"]
        self.assertNotIn(neu, s["layouts"])          # nicht in der Auswahl
        self.assertEqual(s["layout_felder"][neu], [[0, 0, 1, 0.5], [0.5, 0.5, 1, 1], [0, 0.5, 0.5, 1]])
        self.assertEqual(s["slot_counts"][neu], 3)

    def test_freies_feld(self):
        self.core.set_layout("OUT-1", "halves")
        self.assertEqual(self.ziehen(1000, 300), {"ziel": "feld", "kante": None})
        self.assertEqual(self.bild()["neu"], list(RECHTS))
        r = self.ablegen(1000, 300)
        self.assertEqual((r["abgelegt"], r["feld"]), ("feld", 1))
        self.assertEqual((self.layout(), self.core._suche_lage), ("halves", RECHTS))
        self.assertIsNone(self.core._vorlaeufig)

    def test_ueber_der_leiste_nichts(self):
        self.assertEqual(self.ziehen(640, 770), {"ziel": None, "kante": None})
        self.assertNotIn("neu", self.bild())
        self.assertEqual(self.ablegen(640, 770), {"abgelegt": None, "offen": False})
        self.assertEqual((self.layout(), self.core._suche_offen()), ("full", False))

    def test_offene_suche_schliesst_und_vorlaeufiges_geht(self):
        self.core.set_layout("OUT-1", "halves")
        b = self.open("https://b.example/")
        self.core.neues_fenster("OUT-1")
        self.assertEqual(self.layout(), "columns")
        self.assertEqual(self.ziehen(1200, 374), {"ziel": "teilen", "kante": "rechts"})
        self.assertFalse(self.core._suche_offen())
        self.assertEqual((self.layout(), self.rect(b)), ("halves", RECHTS))

    def test_mehrere_desktops_kein_teilen(self):
        with self.ohne_wachsen():
            self.open("https://b.example/")          # Voll mit zwei Kacheln: zwei Desktops
        self.assertEqual(self.ziehen(1000, 300), {"ziel": None, "kante": None})

    def test_nur_kanten_mit_genug_platz(self):
        """Viertel (640 × 374): untereinander geteilt wären die Hälften 187 hoch (unter MIN_FELD), also nur nebeneinander,
        auch nahe der unteren Kante."""
        self.core.set_layout("OUT-1", "quarters")
        for u in ("https://b.example/", "https://c.example/", "https://d.example/"):
            self.open(u)
        self.assertEqual(self.ziehen(400, 360), {"ziel": "teilen", "kante": "rechts"})
        self.assertEqual(self.bild()["neu"], [320, 0, 320, 374])

    def test_beim_anpassen_und_gesperrt_kein_ziel(self):
        self.core.set_layout("OUT-1", "halves")
        self.open("https://b.example/")
        self.core.aufteilung_anpassen("OUT-1")
        self.assertEqual(self.ziehen(1200, 374), {"ziel": None, "kante": None})
        self.core.aufteilung_abbrechen()
        self.core.gesperrt = True
        try:
            self.assertEqual(self.ziehen(1200, 374), {"ziel": None, "kante": None})
            with self.assertRaises(ApiError):
                self.ablegen(1200, 374)
        finally:
            self.core.gesperrt = False

    def test_kein_fokusrahmen_beim_ziehen(self):
        self.core.set_layout("OUT-1", "halves")
        self.open("https://b.example/")
        self.assertIsNotNone(self.bild()["fokus"])
        self.ziehen(1200, 374)
        self.assertIsNone(self.bild()["fokus"])     # das Ziel trägt den Rand
        self.ziehen(0, 0, ende=True)
        self.assertIsNotNone(self.bild()["fokus"])

    def test_vergessene_ansichten(self):
        self.ablegen(300, 700)
        lay = self.layout()
        self.assertIn(lay, L.ansichten())
        self.core.close_search()                     # wieder Voll: die Ansicht braucht keiner mehr
        self.assertNotIn(lay, L.ansichten())
        with self.assertRaises(ApiError):
            self.core.set_layout("OUT-1", lay)

    def test_super_f_und_zurueck(self):
        self.ablegen(300, 700)
        n = self.open("https://n.example/")
        self.core.close_search()
        lay = self.layout()
        self.core.focus_tile(n)
        self.assertEqual(self.core.allein()["layout"], "full")
        self.assertIn(lay, L.ansichten())            # Super+F merkt sie sich
        r = self.core.allein()
        self.assertEqual((r["layout"], r["allein"]), (lay, False))
        self.assertEqual((self.rect(self.a), self.rect(n)), (OBEN, UNTEN))

    def test_plus_in_der_eigenen_ansicht_teilt_das_groesste_feld(self):
        self.ablegen(300, 700)
        n = self.open("https://n.example/")
        self.core.close_search()
        lay = self.layout()
        r = self.core.neues_fenster("OUT-1")
        self.assertEqual((r["feld"], self.core._suche_lage), (2, (640, 0, 640, 374)))
        self.assertEqual((self.rect(self.a), self.rect(n)), ((0, 0, 640, 374), UNTEN))
        self.core.close_search()
        self.assertEqual(self.layout(), lay)

    def test_flaeche_der_leiste(self):
        s = self.core.shells["OUT-1"]
        self.assertEqual(tuple(self.core._leiste_flaeche("OUT-1")), LEISTE)
        alt = (s.plus, s.rand)
        try:
            s.plus = True                            # Ebene mit Raum für Tipps über der Leiste
            self.assertEqual(tuple(self.core._leiste_flaeche("OUT-1")), (0, 708, 1280, 92))
            s.rand = "oben"                          # oben: Raum für Tipps darunter
            self.assertEqual(tuple(self.core._leiste_flaeche("OUT-1")), (0, 0, 1280, 92))
            s.rand = "links"                         # links (PLAN.md 3zd): Leiste und Raum daneben, ganze Höhe
            self.assertEqual(tuple(self.core._leiste_flaeche("OUT-1")), (0, 0, 504, 800))
            s.rand = "rechts"
            self.assertEqual(tuple(self.core._leiste_flaeche("OUT-1")), (776, 0, 504, 800))
        finally:
            s.plus, s.rand = alt

    def test_befehle(self):
        reg = commands.build(self.core, None, None)
        r = reg.call("suche.plus_ziehen", dict(zip("xy", lage(1000, 300)), ausgabe="OUT-1"))
        self.assertEqual(r["ergebnis"], {"ziel": "teilen", "kante": "rechts"})
        r = reg.call("suche.plus_ziehen", {"x": 0, "y": 0, "ende": "ja"})
        self.assertEqual(r["ergebnis"]["ziel"], None)
        r = reg.call("suche.plus_ablegen", dict(zip("xy", lage(1000, 300)), ausgabe="OUT-1"))
        self.assertEqual(r["ergebnis"]["abgelegt"], "teilen")
        for bad in ({"x": commands.PLUS_GRENZE + 1, "y": 0}, {"x": 0, "y": "1"}, {"x": 0, "y": 0, "ende": "nein"}):
            with self.assertRaises(ApiError):
                reg.call("suche.plus_ziehen", bad)
        # bis 1000 Leistenhöhen weit (eine Leiste ist 52 bis 92 px hoch, ein Bildschirm bis 4320 px)
        self.assertGreater(commands.PLUS_GRENZE * 52 // AB.SKALA, 4320)


class Arbeitsraum(Base):
    """Eigene Ansichten im Arbeitsraum (und in zuletzt.json): unter "Ansicht-N" wie ein eigenes Layout."""

    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()
        self.core.set_layout("OUT-1", "full")
        self.a = self.open("https://a.example/")

    def tearDown(self):
        L.ansichten_behalten(())

    def oben_unten(self):
        self.core.plus_ablegen("OUT-1", *lage(300, 700))
        self.map_all()
        self.open("https://n.example/")
        self.core.close_search()
        return self.core.layouts["OUT-1"]

    def test_speichern_und_wieder_laden(self):
        lay = self.oben_unten()
        exp = Workspaces(self.core, None).export()
        self.assertEqual(exp["outputs"][0]["layout"], "Ansicht-1")
        self.assertEqual(exp["layouts"], {"Ansicht-1": [[0, 0, 12, 6], [0, 6, 12, 6]]})
        roh = json.loads(json.dumps(exp))
        # so liest es auch eine ältere Version: ein gültiges eigenes Layout
        self.assertEqual(schema.validate(roh)["outputs"][0]["layout"], "Ansicht-1")
        self.core.set_layout("OUT-1", "halves")      # anderes Layout: die Ansicht ist vergessen
        self.assertNotIn(lay, L.ansichten())
        Workspaces(self.core, None).load(roh)
        self.map_all()
        self.assertEqual(self.core.layouts["OUT-1"], lay)
        self.assertNotIn("Ansicht-1", L.eigene())
        self.assertEqual(sorted(self.rect(t) for t in self.core.tiles), [OBEN, UNTEN])

    def test_reihenfolge_der_felder_aus_der_datei(self):
        """Eine Datei mit Hälften in umgekehrter Reihenfolge bleibt so: die Kacheln nennen die Felder der Datei."""
        ws = {"version": schema.VERSION, "layouts": {"Ansicht-1": [[6, 0, 6, 12], [0, 0, 6, 12]]},
              "outputs": [{"name": "OUT-1", "layout": "Ansicht-1",
                           "tiles": [{"url": "https://a.example/", "slot": 0}, {"url": "https://b.example/", "slot": 1}]}]}
        Workspaces(self.core, None).load(ws)
        self.map_all()
        self.assertTrue(L.ist_ansicht(self.core.layouts["OUT-1"]))
        rects = {self.core.tiles[t].url: self.rect(t) for t in self.core.tiles}
        self.assertEqual(rects, {"https://a.example/": RECHTS, "https://b.example/": LINKS})

    def test_name_eines_eigenen_layouts_wird_uebersprungen(self):
        L.registrieren("Ansicht-1", [(0, 0, 8, 12), (8, 0, 4, 12)])
        self.addCleanup(L.entfernen, "Ansicht-1")
        self.comp._outputs.append(OUT2)
        self.core.sync_outputs()
        self.map_all()
        self.core.set_layout("OUT-2", "Ansicht-1")
        self.oben_unten()
        exp = Workspaces(self.core, None).export()
        self.assertEqual([o["layout"] for o in exp["outputs"]], ["Ansicht-2", "Ansicht-1"])
        self.assertEqual(exp["layouts"], {"Ansicht-1": [[0, 0, 8, 12], [8, 0, 4, 12]],
                                          "Ansicht-2": [[0, 0, 12, 6], [0, 6, 12, 6]]})

    def test_eigenes_layout_mit_diesem_namen_bleibt(self):
        """Von Hand „Ansicht-1“ genannt (vor 3z ging das schon): mit denselben Feldern bleibt es das eigene Layout, mit
        anderen wird die Datei zur Ansicht ohne Namen, und das eigene Layout bleibt unverändert."""
        L.registrieren("Ansicht-1", [(0, 0, 8, 12), (8, 0, 4, 12)])
        self.addCleanup(L.entfernen, "Ansicht-1")
        kacheln = [{"url": "https://a.example/", "slot": 0}, {"url": "https://b.example/", "slot": 1}]
        for felder, erwartet in (([[0, 0, 32, 48], [32, 0, 16, 48]], "Ansicht-1"), ([[0, 0, 4, 12], [4, 0, 8, 12]], None)):
            raster = 48 if felder[0][2] == 32 else 12
            d = {"raster": 48, "felder": felder} if raster == 48 else felder
            ws = schema.validate({"version": schema.VERSION, "layouts": {"Ansicht-1": d},
                                  "outputs": [{"name": "OUT-1", "layout": "Ansicht-1", "tiles": kacheln}]})
            self.core.load_workspace(ws)
            self.map_all()
            lay = self.core.layouts["OUT-1"]
            if erwartet is None:
                self.assertTrue(L.ist_ansicht(lay), lay)
                self.assertEqual(L.felder(lay), [(0, 0, 4, 12), (4, 0, 8, 12)])
            else:
                self.assertEqual(lay, erwartet)
            self.assertEqual(L.felder("Ansicht-1"), [(0, 0, 8, 12), (8, 0, 4, 12)])

    def test_namen_in_dateien(self):
        for n in ("Ansicht-1", "Ansicht-8", "Ansicht-99"):
            self.assertTrue(L.ansicht_in_datei(n), n)
            L.pruefe_name(n)                         # auch ein gültiger Name eines eigenen Layouts
        for n in ("Ansicht-0", "Ansicht-100", "Ansicht", "ansicht-1", "Ansicht-1a", None):
            self.assertFalse(L.ansicht_in_datei(n), n)
        self.assertEqual([L.datei_name(i) for i in range(3)], ["Ansicht-1", "Ansicht-2", "Ansicht-3"])


class Zeichnen(unittest.TestCase):
    """Ebene: das neue Feld getönt, mit Rand und Plus; Kontur in der Hintergrundfarbe auch über hellen Seiten."""

    def test_neues_feld(self):
        from onehumanity_os import ebene as E
        lw = E.Leinwand(bytearray(300 * 200 * 4), 300, 200)
        bild = {"bg": "#000000", "akzent": "#ffffff", "radius": 10,
                "ausgaben": {"A": {"kacheln": [[0, 0, 300, 200]], "fokus": None, "felder": [], "plus": [],
                                   "neu": [150, 0, 150, 200]}}}
        E.zeichne(lw, bild, "A")
        self.assertEqual(px(lw, 75, 100), (0, 0, 0, 0))                 # die andere Hälfte bleibt frei
        b, g, r, a = px(lw, 190, 40)                                    # getönt (Weiß, 22 %)
        self.assertEqual((b, g, r), (a, a, a))
        self.assertAlmostEqual(a, 255 * E.NEU_TOENUNG, delta=2)
        self.assertEqual(px(lw, 150, 100), (242, 242, 242, 242))        # Rand in der Akzentfarbe, innen (vormultipliziert)
        kontur = px(lw, 153, 100)                                       # dahinter die Kontur: dunkel, deckend
        self.assertLess(kontur[2], 60)
        self.assertGreater(kontur[3], 150)
        self.assertEqual(px(lw, 225, 100)[:3], (0, 0, 0))               # Plus in der Mitte: dunkel auf Weiß
        self.assertGreater(px(lw, 225 + 20, 100)[2], 200)               # Kreis: hell
        lw2 = E.Leinwand(bytearray(300 * 200 * 4), 300, 200)
        bild["ausgaben"]["A"]["neu"] = [150, 0, 150, 30]                # zu klein für den Kreis: nur Tönung und Rand
        E.zeichne(lw2, bild, "A")
        self.assertEqual(px(lw2, 225, 15)[:3], px(lw2, 200, 15)[:3])
        for bad in ([1, 2, 3], "x", [0, 0, -1, 5]):
            bild["ausgaben"]["A"]["neu"] = bad
            E.zeichne(lw2, bild, "A")                                   # ungültig: wird nicht gezeichnet
        self.assertIsNone(E.ablage_von({"neu": [1, 2, 3]}, "neu"))


class Leiste(unittest.TestCase):
    """Leiste (shell.js): „+“ ziehen. Der Ablauf selbst ist im VM-Test geprüft (tests/vm/test_teilen.py)."""

    def setUp(self):
        with open(os.path.join(SHELL_DIR, "shell.js"), encoding="utf-8") as f:
            self.js = f.read()
        self.teil = self.js.split("// „+“ ziehen (12.12., PLAN.md 3z)", 1)[1].split("// Aufteilungen (8.12. abends", 1)[0]

    def test_befehle_gibt_es(self):
        namen = set(re.findall(r'befehl\("([a-z_.]+)"', self.teil))
        self.assertEqual(namen, {"suche.plus_ziehen", "suche.plus_ablegen"})
        reg = commands.build(None, None, None)
        for n in namen:
            self.assertIsNotNone(reg.parameter(n))

    def test_klick_bleibt_klick_und_esc_bricht_ab(self):
        self.assertIn("if (Math.abs(e.clientX - z.x0) + Math.abs(e.clientY - z.y0) < ZUG_AB) return;", self.teil)
        self.assertIn("if (plusGezogen) { plusGezogen = false; return; }", self.js)       # kein click nach dem Zug
        self.assertIn('$("fenster").addEventListener("pointerdown", plusZugStart);', self.js)
        self.assertIn("if (plusZug && plusZug.aktiv) { plusZugEnde(null, true); return; }", self.js)
        self.assertIn("feldZug !== null || plusZug !== null", self.js)                     # Leiste bleibt stehen
        self.assertNotIn("e.buttons", self.teil.replace("Nicht e.buttons prüfen", ""))  # cog meldet sie nie

    def test_titel_der_eigenen_ansicht(self):
        self.assertIn('if (typeof name === "string" && name.charAt(0) === "~") return T("layout.ansicht");', self.js)
        self.assertEqual(self.js.count('"layout.ansicht": '), 2)                         # Deutsch und Englisch
        self.assertEqual(L.ANSICHT, "~")

    def test_titel_der_zusammengelegten(self):
        """Die Ansichten für 5, 7 und 8 Fenster sind auch „~…“, heißen aber nach ihrer Feldzahl (PLAN.md 3zk): Die Regel
        steht vor der für eigene Ansichten."""
        zusammen = self.js.index("(state.layouts_zusammen || []).indexOf(name) >= 0")
        self.assertLess(zusammen, self.js.index('return T("layout.ansicht");'))
        self.assertIn('return T("layout.zusammen", { n: (felder()[name] || []).length });', self.js)
        self.assertEqual(self.js.count('"layout.zusammen": "{n} '), 2)                   # Deutsch und Englisch


if __name__ == "__main__":
    unittest.main()
