"""Wohin das nächste Fenster kommt (10.12., PLAN.md 3p, A2): reine Funktion layout.naechstes mit denselben Regeln
wie der Kern, Vorhersage im Zustand (outputs[].neu), Suche über dem kommenden Feld („+“), Klick auf ein freies Feld
der kleinen Ansicht (suche.feld) und die Hervorhebung auf dem Bildschirm, solange der Zeiger auf „+“ liegt
(leiste.vorschau). Nie über ein anderes Fenster."""
import random
import time
import unittest

from onehumanity_os import commands
from onehumanity_os import core as C
from onehumanity_os import ebene as E
from onehumanity_os import layout as L
from onehumanity_os.compositor import Output
from onehumanity_os.core import ApiError

from .test_core import OUT2, Base
from .test_ebene import FakeEbene, px

FLAECHE = L.Rect(0, 0, 1280, 748)       # 1280 × 800 mit Leiste (52 px), Abstand 0 wie im Kern der Tests
LINKS = (0, 0, 640, 748)
RECHTS = (640, 0, 640, 748)
DRITTES = (853, 0, 427, 748)            # letztes Feld der Spalten
GANZ = (0, 0, 1280, 748)


def wohin(layout, eintraege, wachsen=True):
    """(Layout danach, Platz des Neuen, Layouts der Desktops danach)."""
    lay, e = L.naechstes(layout, eintraege, wachsen)
    place, teile, _s = L.anordnen(lay, FLAECHE, e, 0, 0)
    return lay, place[L.NEU], [t[0] for t in teile]


def ueberlappen(a, b):
    return a.x < b.x + b.w and b.x < a.x + a.w and a.y < b.y + b.h and b.y < a.y + a.h


class Ordnen(unittest.TestCase):
    def test_belegte_bleiben_neue_in_freie(self):
        self.assertEqual(L.ordnen("quarters", [("a", 2), ("b", None), ("c", 0), ("d", 2)]),
                         [("a", 2), ("b", 1), ("c", 0), ("d", 3)])

    def test_mehr_als_felder_lueckenlos(self):
        self.assertEqual(L.ordnen("halves", [("a", 1), ("b", 0), ("c", 5)]), [("a", 0), ("b", 1), ("c", 2)])

    def test_ungueltige_positionen_wie_neu(self):
        for p in (True, -1, 4, "1", 1.0, None, C.ANS_ENDE):
            self.assertEqual(L.ordnen("quarters", [("a", 1), ("b", p)]), [("a", 1), ("b", 0)], p)

    def test_wie_der_kern(self):
        """Dieselben Positionen wie core._ordnen nach dem Öffnen (ein Neues hinten: ANS_ENDE)."""
        self.assertEqual(L.ordnen("halves", [("a", 1), ("n", C.ANS_ENDE)]), [("a", 1), ("n", 0)])


class Naechstes(unittest.TestCase):
    def test_leer(self):
        lay, p, d = wohin("full", [])
        self.assertEqual((lay, p.slot, p.seite, tuple(p.rect), d), ("full", 0, 0, GANZ, ["full"]))

    def test_erstes_freies_feld(self):
        self.assertEqual(wohin("quarters", [("a", 0), ("b", 2)])[1].slot, 1)
        lay, p, d = wohin("halves", [("b", 1)])
        self.assertEqual((lay, p.slot, tuple(p.rect), d), ("halves", 0, LINKS, ["halves"]))

    def test_waechst_um_ein_feld(self):
        """Kein Feld frei, alle auf einem Desktop: die nächstgrößere Aufteilung, das Neue ins letzte Feld."""
        for vorher, n, nachher in (("full", 1, "halves"), ("halves", 2, "columns"), ("thirds", 2, "columns"),
                                    ("columns", 3, "quarters")):
            e = [("k%d" % i, i) for i in range(n)]
            lay, p, d = wohin(vorher, e)
            self.assertEqual((lay, p.slot, p.seite, d), (nachher, n, 0, [nachher]), vorher)
        self.assertEqual(tuple(wohin("halves", [("a", 0), ("b", 1)])[1].rect), DRITTES)

    def test_viertel_voll_weiterer_desktop(self):
        lay, p, d = wohin("quarters", [("k%d" % i, i) for i in range(4)])
        self.assertEqual((lay, p.slot, p.seite, tuple(p.rect), d), ("quarters", 0, 1, GANZ, ["quarters", "full"]))

    def test_beim_anpassen_waechst_nichts(self):
        lay, p, d = wohin("halves", [("a", 0), ("b", 1)], wachsen=False)
        self.assertEqual((lay, p.seite, d), ("halves", 1, ["halves", "full"]))

    def test_eigenes_layout_waechst_nicht(self):
        L.registrieren("breit", [(0, 0, 8, 12), (8, 0, 4, 12)])
        self.addCleanup(L.entfernen, "breit")
        lay, p, d = wohin("breit", [("a", 0), ("b", 1)])
        self.assertEqual((lay, p.seite, d), ("breit", 1, ["breit", "full"]))

    def test_schon_mehrere_desktops(self):
        lay, p, d = wohin("quarters", [("k%d" % i, i) for i in range(5)])
        self.assertEqual((p.seite, d), (2, ["quarters", "full", "full"]))
        lay, p, d = wohin("quarters", [("k%d" % i, i) for i in range(7)])
        self.assertEqual((p.seite, p.slot, d), (1, 3, ["quarters", "quarters"]))

    def test_nie_ueberlappend_und_nichts_springt(self):
        """Für jede Aufteilung und Anzahl, mit Lücken: Auf keinem Desktop überdecken sich zwei Fenster, das Neue
        liegt in der Fläche, und passen danach alle auf einen Desktop, behält jedes Fenster sein Feld."""
        rnd = random.Random(10)
        for layout in L.LAYOUT_NAMES:
            n = L.slot_count(layout)
            for anzahl in range(0, 14):
                for _ in range(6):
                    if anzahl <= n:
                        pos = rnd.sample(range(n), anzahl)
                    else:
                        pos = list(range(anzahl))
                    e = [("k%d" % i, p) for i, p in enumerate(pos)]
                    for wachsen in (True, False):
                        lay, e2 = L.naechstes(layout, e, wachsen)
                        self.assertEqual([k for k, _p in e2], [k for k, _p in e] + [L.NEU])
                        place, teile, _s = L.anordnen(lay, FLAECHE, e2, 0, 0)
                        self.assertEqual(set(place), set(k for k, _p in e2))
                        nr = place[L.NEU]
                        self.assertTrue(0 <= nr.rect.x and nr.rect.x + nr.rect.w <= FLAECHE.w)
                        for k, p in place.items():
                            for k2, p2 in place.items():
                                if k < k2 and p.seite == p2.seite:
                                    self.assertFalse(ueberlappen(p.rect, p2.rect), (layout, pos, wachsen, k, k2))
                        if len(teile) == 1:
                            for k, p in e:
                                self.assertEqual(place[k].slot, p, (layout, pos, wachsen))


class Kern(Base):
    """Vorhersage im Zustand, Suche über dem kommenden Feld (neues_fenster), Klick auf ein freies Feld (suche.feld)."""

    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()

    def out(self, name="OUT-1"):
        return [x for x in self.core.snapshot()["outputs"] if x["name"] == name][0]

    def neu(self, name="OUT-1"):
        return self.out(name)["neu"]

    def test_zustand(self):
        self.assertEqual(self.neu(), {"seite": 0, "feld": 0, "seiten": [{"layout": "halves", "kacheln": [None]}]})
        a = self.open("https://a.example/")
        self.assertEqual(self.neu(), {"seite": 0, "feld": 1, "seiten": [{"layout": "halves", "kacheln": [a, None]}]})
        b = self.open("https://b.example/")
        self.assertEqual(self.neu(), {"seite": 0, "feld": 2,
                                      "seiten": [{"layout": "columns", "kacheln": [a, b, None]}]})

    def test_vorhersage_stimmt(self):
        """Zehnmal „+“ und öffnen: Das Neue liegt jedes Mal genau, wo der Zustand es vorhergesagt hat."""
        for i in range(10):
            neu = self.neu()
            r = self.core.neues_fenster("OUT-1")
            self.assertTrue(r["offen"])
            n = self.open("https://n%d.example/" % i)
            o = self.out()
            erwartet = [dict(s, kacheln=[n if k is None else k for k in s["kacheln"]]) for s in neu["seiten"]]
            self.assertEqual(o["seiten"], erwartet, i)
            t = [x for x in o["tiles"] if x["id"] == n][0]
            self.assertEqual((t["seite"], t["slot"] % L.slot_count(erwartet[t["seite"]]["layout"])),
                             (neu["seite"], neu["feld"]), i)
            self.assertEqual(self.comp.closed, [], i)

    def test_suche_ueber_dem_kommenden_feld(self):
        self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.neues_fenster("OUT-1")
        self.assertEqual(self.core._suche_lage, DRITTES)
        n = self.open("https://n.example/")
        self.assertEqual(self.rect(n), DRITTES)

    def test_neuer_desktop_suche_ueber_der_flaeche(self):
        self.core.set_layout("OUT-1", "quarters")
        for i in range(4):
            self.open("https://k%d.example/" % i)
        self.core.neues_fenster("OUT-1")
        self.assertEqual(self.core._suche_lage, GANZ)

    def test_kleines_feld_suche_ueber_der_flaeche(self):
        klein = Output("KLEIN", 2560, 0, 600, 452, False)         # Spalten: 200 px breit, unter SUCHE_MIN
        self.comp._outputs.append(klein)
        self.core.sync_outputs()
        self.map_all()
        self.open("https://a.example/", output="KLEIN")
        self.open("https://b.example/", output="KLEIN")
        self.core.neues_fenster("KLEIN")
        self.assertEqual(self.core._suche_lage, (2560, 0, 600, 400))

    def test_feld_suche(self):
        a = self.open("https://a.example/")
        r = self.core.feld_suche("OUT-1", 1)
        self.assertEqual((r["offen"], r["feld"], self.core._suche_lage), (True, 1, RECHTS))
        n = self.open("https://n.example/")
        self.assertEqual((self.rect(a), self.rect(n)), (LINKS, RECHTS))
        self.assertEqual(self.comp.closed, [])

    def test_feld_suche_lueckenfeld(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.close_tile(a)
        self.map_all()
        self.core.feld_suche("OUT-1", 0)
        self.assertEqual(self.core._suche_lage, LINKS)
        n = self.open("https://n.example/")
        self.assertEqual((self.rect(n), self.rect(b)), (LINKS, RECHTS))

    def test_feld_suche_nicht_frei(self):
        self.open("https://a.example/")
        for feld in (0, 5):
            with self.assertRaises(ApiError) as cm:
                self.core.feld_suche("OUT-1", feld)
            self.assertEqual((cm.exception.status, cm.exception.code), (409, "feld_nicht_frei"), feld)
        self.assertFalse(self.core._suche_offen())

    def test_feld_suche_gesperrt_und_unbekannt(self):
        self.core.gesperrt = True
        with self.assertRaises(ApiError) as cm:
            self.core.feld_suche("OUT-1", 0)
        self.assertEqual(cm.exception.status, 423)
        self.core.gesperrt = False
        with self.assertRaises(ApiError) as cm:
            self.core.feld_suche("OUT-9", 0)
        self.assertEqual(cm.exception.status, 404)

    def test_befehle(self):
        reg = commands.build(self.core, None, None)
        self.open("https://a.example/")
        r = reg.call("suche.feld", {"feld": 1, "ausgabe": "OUT-1"})["ergebnis"]
        self.assertEqual(r["feld"], 1)
        self.core.close_search()
        self.assertEqual(reg.call("leiste.vorschau", {"an": "an", "ausgabe": "OUT-1"})["ergebnis"],
                         {"ausgabe": "OUT-1", "an": True})
        self.assertEqual(reg.call("leiste.vorschau", {"an": "aus", "ausgabe": "OUT-1"})["ergebnis"],
                         {"ausgabe": "OUT-1", "an": False})
        if self.core._neu_vorschau_timer is not None:
            self.core._neu_vorschau_timer.cancel()
        for name, args in (("suche.feld", {"feld": -1}), ("suche.feld", {"feld": L.MAX_SLOTS}),
                           ("leiste.vorschau", {"an": "vielleicht"})):
            with self.assertRaises(ApiError) as cm:
                reg.call(name, args)
            self.assertEqual(cm.exception.status, 400, name)


class Vorschau(Base):
    """leiste.vorschau: Solange der Zeiger auf „+“ liegt, hebt die Ebene das kommende Feld hervor."""

    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()
        self.e = FakeEbene()
        self.core.set_ebene(self.e)
        self.addCleanup(self.timer_weg)

    def timer_weg(self):
        if self.core._neu_vorschau_timer is not None:
            self.core._neu_vorschau_timer.cancel()

    def bild(self, name="OUT-1"):
        return self.e.bilder[-1]["ausgaben"][name]

    def test_an_und_aus(self):
        self.open("https://a.example/")
        self.assertNotIn("vorschau", self.bild())
        self.assertEqual(self.core.neu_vorschau("OUT-1", True), {"ausgabe": "OUT-1", "an": True})
        self.assertEqual(self.bild()["vorschau"], list(RECHTS))
        self.assertEqual(self.core.neu_vorschau("OUT-1", False), {"ausgabe": "OUT-1", "an": False})
        self.assertNotIn("vorschau", self.bild())

    def test_feld_mehr(self):
        self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.neu_vorschau("OUT-1", True)
        self.assertEqual(self.bild()["vorschau"], list(DRITTES))

    def test_neuer_desktop_nur_in_der_leiste(self):
        self.core.set_layout("OUT-1", "quarters")
        for i in range(4):
            self.open("https://k%d.example/" % i)
        self.core.neu_vorschau("OUT-1", True)
        self.assertNotIn("vorschau", self.bild())

    def test_andere_ausgabe(self):
        self.core.set_ebene(None)
        self.comp._outputs.append(OUT2)
        self.core.sync_outputs()
        self.map_all()
        self.core.set_ebene(self.e)
        self.core.neu_vorschau("OUT-2", True)
        self.assertEqual(self.bild("OUT-2")["vorschau"], [0, 0, 640, 748])     # Koordinaten der Ausgabe
        self.assertNotIn("vorschau", self.bild("OUT-1"))
        with self.assertRaises(ApiError) as cm:
            self.core.neu_vorschau("OUT-9", True)
        self.assertEqual(cm.exception.status, 404)

    def test_suche_beendet_die_vorschau(self):
        self.open("https://a.example/")
        self.core.neu_vorschau("OUT-1", True)
        self.core.neues_fenster("OUT-1")
        self.assertIsNone(self.core._neu_vorschau)
        self.assertNotIn("vorschau", self.bild())

    def test_nicht_beim_anpassen_und_gesperrt(self):
        self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.neu_vorschau("OUT-1", True)
        self.core.aufteilung_anpassen("OUT-1")
        self.assertNotIn("vorschau", self.bild())
        self.assertEqual(self.out_neu()["seite"], 1)                    # beim Anpassen wächst nichts
        self.core.aufteilung_abbrechen()
        self.core.neu_vorschau("OUT-1", True)
        self.assertEqual(self.bild()["vorschau"], list(DRITTES))
        self.core.gesperrt = True
        self.core.notify()
        self.assertNotIn("vorschau", self.bild())

    def out_neu(self):
        return self.core.snapshot()["outputs"][0]["neu"]

    def test_endet_ohne_meldung(self):
        self.open("https://a.example/")
        self.core.neu_vorschau("OUT-1", True)
        self.assertIsNotNone(self.core._neu_vorschau_timer)
        self.core._neu_vorschau_timer.cancel()
        self.core._neu_vorschau_bis = time.monotonic() + 10
        self.core._neu_vorschau_ablauf()                                 # noch nicht vorbei: neuer Timer
        self.assertIn("vorschau", self.bild())
        self.assertIsNotNone(self.core._neu_vorschau_timer)
        self.core._neu_vorschau_timer.cancel()
        self.core._neu_vorschau_bis = 0.0
        self.core._neu_vorschau_ablauf()
        self.assertNotIn("vorschau", self.bild())
        self.assertLess(2.0, C.NEU_VORSCHAU_S)          # die Leiste meldet sich alle 2 s (shell.js)


class Zeichnen(unittest.TestCase):
    def test_vorschau_von(self):
        self.assertEqual(E.vorschau_von({"vorschau": [1, 2, 30, 40]}), (1, 2, 30, 40))
        for bad in ({}, {"vorschau": None}, {"vorschau": [1, 2, 3]}, {"vorschau": "x"},
                    {"vorschau": [0, 0, -1, 5]}, None, []):
            self.assertIsNone(E.vorschau_von(bad), bad)

    def test_feld_mit_plus_und_ring(self):
        lw = E.Leinwand(bytearray(200 * 160 * 4), 200, 160)
        bild = {"bg": "#e8e8ed", "akzent": "#0071e3", "radius": 6,
                "ausgaben": {"A": {"kacheln": [[0, 0, 100, 160]], "fokus": None, "felder": [],
                                   "plus": [[100, 0, 100, 160]], "vorschau": [100, 0, 100, 160]}}}
        E.zeichne(lw, bild, "A")
        self.assertGreater(px(lw, 150, 20)[3], 150)          # Feld abgedeckt
        self.assertGreater(px(lw, 101, 80)[0], 150)           # Ring in der Akzentfarbe (Blau) innen am Rand
        mitte = px(lw, 150, 80)
        self.assertNotEqual(mitte, px(lw, 150, 20))           # Plus in der Mitte
        self.assertEqual(px(lw, 50, 80), (0, 0, 0, 0))        # die Kachel daneben bleibt frei


if __name__ == "__main__":
    unittest.main()
