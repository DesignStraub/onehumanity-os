"""Wohin das nächste Fenster kommt (10.12., PLAN.md 3p, A2): reine Funktion layout.naechstes mit denselben Regeln
wie der Kern, Vorhersage im Zustand (outputs[].neu), Suche über dem kommenden Feld („+“) und Klick auf ein freies Feld
der kleinen Ansicht (suche.feld). Nie über ein anderes Fenster. Seit 11.12. (PLAN.md 3u) wächst die Ansicht bei „+“
sofort und wird wieder wie vorher, wenn nichts dorthin kommt (Vorlaeufig); die graue Vorschau gibt es nicht mehr."""
import random
import unittest

from onehumanity_os import commands
from onehumanity_os import core as C
from onehumanity_os import layout as L
from onehumanity_os.compositor import Output
from onehumanity_os.core import ApiError

from .test_core import OUT2, Base
from .test_ebene import FakeEbene

FLAECHE = L.Rect(0, 0, 1280, 748)       # 1280 × 800 mit Leiste (52 px), Abstand 0 wie im Kern der Tests
LINKS = (0, 0, 640, 748)
RECHTS = (640, 0, 640, 748)
LINKS3 = (0, 0, 426, 748)               # Spalten
MITTE = (426, 0, 427, 748)
DRITTES = (853, 0, 427, 748)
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

    def test_waechst(self):
        """Kein Feld frei, alle auf einem Desktop: die nächstgrößere Aufteilung; die Fenster ziehen in die Felder, die
        ihre bisherigen am meisten überdecken (L.umziehen), das Neue ins erste freie."""
        # Seit 22.12. genau so viele Felder wie Fenster: 5 und 7 mit dem doppelten Feld links (L.passend)
        for vorher, n, nachher, feld in (("full", 1, "halves", 1), ("halves", 2, "columns", 1),
                                          ("thirds", 2, "columns", 2), ("columns", 3, "quarters", 2),
                                          ("quarters", 4, L.passend(5), 1), (L.passend(5), 5, "sixths", 3),
                                          ("sixths", 6, L.passend(7), 2), (L.passend(7), 7, "eighths", 4),
                                          ("eighths", 8, "ninths", 5)):
            e = [("k%d" % i, i) for i in range(n)]
            lay, p, d = wohin(vorher, e)
            self.assertEqual((lay, p.slot, p.seite, d), (nachher, feld, 0, [nachher]), vorher)
            self.assertEqual(L.slot_count(lay), n + 1, vorher)                  # kein Feld frei
        self.assertEqual(tuple(wohin("halves", [("a", 0), ("b", 1)])[1].rect), MITTE)

    def test_neuntel_voll_weiterer_desktop(self):
        lay, p, d = wohin("ninths", [("k%d" % i, i) for i in range(9)])
        self.assertEqual((lay, p.slot, p.seite, tuple(p.rect), d), ("ninths", 0, 1, GANZ, ["ninths", "full"]))

    def test_kleiner_bildschirm_bleibt_bei_vierteln(self):
        """Wären die Felder kleiner als L.MIN_FELD, kommt das Neue auf einen weiteren Desktop."""
        klein = L.Rect(0, 0, 900, 500)
        lay, e = L.naechstes("quarters", [("k%d" % i, i) for i in range(4)], True, klein, 12)
        self.assertEqual((lay, e[-1]), ("quarters", (L.NEU, 4)))
        lay, e = L.naechstes("quarters", [("k%d" % i, i) for i in range(4)], True, FLAECHE, 12)
        self.assertEqual((L.zusammen_von(lay), e[-1]), (("sixths", 1), (L.NEU, 1)))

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
                            # Gleiche Aufteilung: jedes behält sein Feld. Gewachsen: jedes zieht, wie umziehen sagt.
                            ziel = (L.umziehen(layout, lay, [p for _k, p in e]) if lay != layout
                                    else {p: p for _k, p in e})
                            for k, p in e:
                                self.assertEqual(place[k].slot, ziel[p], (layout, pos, wachsen))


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
        self.assertEqual(self.neu(), {"seite": 0, "feld": 0,
                                      "seiten": [{"layout": "halves", "kacheln": [None], "felder": [0]}]})
        a = self.open("https://a.example/")
        self.assertEqual(self.neu(), {"seite": 0, "feld": 1,
                                      "seiten": [{"layout": "halves", "kacheln": [a, None], "felder": [0, 1]}]})
        b = self.open("https://b.example/")
        self.assertEqual(self.neu(), {"seite": 0, "feld": 1,
                                      "seiten": [{"layout": "columns", "kacheln": [a, b, None], "felder": [0, 2, 1]}]})

    def test_vorhersage_stimmt(self):
        """Zwölfmal „+“ und öffnen: Das Neue liegt jedes Mal genau, wo der Zustand es vorhergesagt hat, und die anderen
        auch (wächst die Aufteilung, ziehen sie um)."""
        for i in range(12):
            neu = self.neu()
            r = self.core.neues_fenster("OUT-1")
            self.assertTrue(r["offen"])
            n = self.open("https://n%d.example/" % i)
            self.core.close_search()                     # wie die Suche nach dem Öffnen (suche.js)
            o = self.out()
            erwartet = [dict(s, kacheln=[n if k is None else k for k in s["kacheln"]]) for s in neu["seiten"]]
            if len(erwartet) == 1:
                s = erwartet[0]
                slots = {t["id"]: t["slot"] for t in o["tiles"]}
                self.assertEqual(([x["layout"] for x in o["seiten"]], slots), ([s["layout"]],
                                 dict(zip(s["kacheln"], s["felder"]))), i)
            else:
                self.assertEqual(o["seiten"], erwartet, i)
            t = [x for x in o["tiles"] if x["id"] == n][0]
            self.assertEqual((t["seite"], t["slot"] % L.slot_count(erwartet[t["seite"]]["layout"])),
                             (neu["seite"], neu["feld"]), i)
            self.assertEqual(self.comp.closed, [], i)
        self.assertEqual([x["layout"] for x in self.out()["seiten"]], ["ninths", "full", "full", "full"])

    def test_suche_ueber_dem_kommenden_feld(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.neues_fenster("OUT-1")
        self.assertEqual(self.core._suche_lage, MITTE)
        self.assertEqual((self.rect(a), self.rect(b)), (LINKS3, DRITTES))     # schon gerückt
        n = self.open("https://n.example/")
        self.assertEqual((self.rect(a), self.rect(n), self.rect(b)), (LINKS3, MITTE, DRITTES))

    def test_neuer_desktop_suche_ueber_der_flaeche(self):
        self.core.set_layout("OUT-1", "ninths")
        for i in range(9):
            self.open("https://k%d.example/" % i)
        self.core.neues_fenster("OUT-1")
        self.assertEqual((self.core.layouts["OUT-1"], self.core._suche_lage), ("ninths", GANZ))
        self.assertIsNone(self.core._vorlaeufig)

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
        """Freie Felder gibt es seit 22.12. nur noch in einer selbst gewählten Aufteilung (beim Schließen schrumpft sie)."""
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.close_tile(a)
        self.assertEqual((self.core.layouts["OUT-1"], self.rect(b)), ("full", GANZ))
        self.core.set_layout("OUT-1", "columns")
        self.map_all()
        frei = [f for f in range(3) if f != self.core.tiles[b].slot]
        self.core.feld_suche("OUT-1", frei[0])
        self.assertEqual(self.core._suche_lage, (LINKS3, MITTE, DRITTES)[frei[0]])
        n = self.open("https://n.example/")
        self.assertEqual(self.rect(n), (LINKS3, MITTE, DRITTES)[frei[0]])
        self.assertEqual(self.core.layouts["OUT-1"], "columns")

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
        for name, args in (("suche.feld", {"feld": -1}), ("suche.feld", {"feld": L.MAX_SLOTS})):
            with self.assertRaises(ApiError) as cm:
                reg.call(name, args)
            self.assertEqual(cm.exception.status, 400, name)
        with self.assertRaises(ApiError) as cm:
            reg.call("leiste.vorschau", {"an": "an"})       # gibt es seit 11.12. nicht mehr
        self.assertEqual(cm.exception.status, 404)


class Vorlaeufig(Base):
    """„+“ und Super+N (11.12., PLAN.md 3u): Die Ansicht wächst sofort, als wäre das Fenster schon da. Kommt nichts in
    das neue Feld (Esc, Klick daneben), wird sie wieder wie vorher."""

    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()
        self.a = self.open("https://a.example/")
        self.b = self.open("https://b.example/")

    def lage(self):
        return self.core.layouts["OUT-1"], self.rect(self.a), self.rect(self.b)

    def test_waechst_sofort_und_esc_nimmt_zurueck(self):
        self.assertEqual(self.lage(), ("halves", LINKS, RECHTS))
        r = self.core.neues_fenster("OUT-1")
        self.assertEqual((r["offen"], r["feld"], r["frei"]), (True, 1, True))
        self.assertEqual(self.lage(), ("columns", LINKS3, DRITTES))
        self.assertEqual(self.core._suche_lage, MITTE)
        self.core.close_search()
        self.assertEqual(self.lage(), ("halves", LINKS, RECHTS))
        self.assertIsNone(self.core._vorlaeufig)
        self.assertEqual(self.comp.closed, [])

    def test_geoeffnet_bleibt(self):
        self.core.neues_fenster("OUT-1")
        n = self.open("https://n.example/")
        self.core.close_search()                         # die Suche schließt nach dem Öffnen (suche.js)
        self.assertEqual(self.lage(), ("columns", LINKS3, DRITTES))
        self.assertEqual(self.rect(n), MITTE)
        self.assertIsNone(self.core._vorlaeufig)

    def test_klick_auf_ein_anderes_fenster_nimmt_zurueck(self):
        self.core.neues_fenster("OUT-1")
        self.core._neue_fenster.clear()                  # kein eben erschienenes Fenster
        self.core._auto_fokus_bis = 0.0
        self.core.on_window_focus(self.core.tiles[self.a].win)
        self.assertFalse(self.core._suche_offen())
        self.assertEqual(self.lage(), ("halves", LINKS, RECHTS))

    def test_zweites_plus_waechst_nicht_noch_einmal(self):
        self.core.neues_fenster("OUT-1")
        r = self.core.neues_fenster("OUT-1")
        self.assertEqual((self.core.layouts["OUT-1"], r["feld"], self.core._suche_lage), ("columns", 1, MITTE))
        self.core.close_search()
        self.assertEqual(self.lage(), ("halves", LINKS, RECHTS))

    def test_super_n_ohne_ausgabe(self):
        self.core.neues_fenster()
        self.assertEqual(self.core.layouts["OUT-1"], "columns")
        self.core.close_search()
        self.assertEqual(self.core.layouts["OUT-1"], "halves")

    def test_freies_feld_waechst_nicht(self):
        self.core.set_layout("OUT-1", "columns")                      # selbst gewählt: ein Feld bleibt frei
        self.map_all()
        frei = [f for f in range(3) if f not in (self.core.tiles[self.a].slot, self.core.tiles[self.b].slot)]
        self.core.neues_fenster("OUT-1")
        self.assertEqual((self.core.layouts["OUT-1"], self.core._suche_lage),
                         ("columns", (LINKS3, MITTE, DRITTES)[frei[0]]))
        self.assertIsNone(self.core._vorlaeufig)

    def test_selbst_gewaehlte_aufteilung_bleibt(self):
        self.core.neues_fenster("OUT-1")
        self.core.set_layout("OUT-1", "quarters")        # aus der Suche (layout.setzen)
        self.core.close_search()
        self.assertEqual(self.core.layouts["OUT-1"], "quarters")

    def test_fenster_geschlossen_schrumpft(self):
        """Geht derweil ein Fenster zu, wartet das Schrumpfen bis zum Ende der Suche (3zj): dann höchstens ein Plus."""
        self.core.neues_fenster("OUT-1")
        self.core.close_tile(self.b)
        self.map_all()
        self.assertEqual(self.core.layouts["OUT-1"], "columns")      # die Suche liegt noch im neuen Feld
        self.core.close_search()
        self.assertEqual(self.core.layouts["OUT-1"], "full")
        self.assertEqual(self.rect(self.a), GANZ)

    def test_beim_anpassen_kein_wachsen(self):
        self.core.aufteilung_anpassen("OUT-1")
        self.core.neues_fenster("OUT-1")
        self.assertIsNone(self.core._vorlaeufig)
        self.assertEqual(self.core.layouts["OUT-1"], "halves")
        self.core.close_search()
        self.core.aufteilung_abbrechen()

    def test_super_f_merkt_sich_weiter(self):
        """Super+F vor „+“: Nach Esc schaltet Super+F wieder zur vorigen Aufteilung zurück."""
        self.core.allein()
        self.assertEqual(self.core.layouts["OUT-1"], "full")
        self.core.neues_fenster("OUT-1")
        self.core.close_search()
        self.assertEqual(self.core._vor_allein.get("OUT-1"), "halves")

    def test_anderer_bildschirm_nimmt_zurueck(self):
        self.comp._outputs.append(OUT2)
        self.core.sync_outputs()
        self.map_all()
        self.core.neues_fenster("OUT-1")
        self.assertEqual(self.core.layouts["OUT-1"], "columns")
        self.core.neues_fenster("OUT-2")
        self.assertEqual(self.core.layouts["OUT-1"], "halves")
        self.core.close_search()

    def test_suche_nicht_bereit(self):
        self.core.suche.win = None
        with self.assertRaises(ApiError) as cm:
            self.core.neues_fenster("OUT-1")
        self.assertEqual((cm.exception.status, self.core.layouts["OUT-1"]), (409, "halves"))

    def test_kein_grau_auf_dem_bildschirm(self):
        """Die Ebene bekommt keine Vorschau mehr; unter der Suche zeichnet sie kein Plus."""
        e = FakeEbene()
        self.core.set_ebene(e)
        self.core.neues_fenster("OUT-1")
        bild = e.bilder[-1]["ausgaben"]["OUT-1"]
        self.assertNotIn("vorschau", bild)
        self.assertEqual(bild["plus"], [])


if __name__ == "__main__":
    unittest.main()
