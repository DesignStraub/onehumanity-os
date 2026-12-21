"""Schritt 9: Aufteilung anpassen – Kern (Entwurf, Verschieben, Speichern, Abbrechen), Befehle, Dateien, Ebene."""
import json
import os
import shutil
import tempfile
import unittest

from onehumanity_os import commands, schema
from onehumanity_os import ebene as E
from onehumanity_os import layout as L
from onehumanity_os.core import ApiError
from onehumanity_os.eigene_layouts import EigeneLayouts
from onehumanity_os.workspace import Workspaces

from .test_core import OUT1, OUT2, Base
from .test_ebene import FakeEbene, px


class Ebene2(FakeEbene):
    def ausgaben_geaendert(self):
        pass


class Kern(Base):
    def setUp(self):
        Base.setUp(self)
        self.addCleanup(L._eigene.clear)
        self.addCleanup(L._entwuerfe.clear)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.el = EigeneLayouts(self.core, self.dir)
        self.reg = commands.build(self.core, None, None, eigene_layouts=self.el)
        self.ebene = Ebene2()
        self.core.set_ebene(self.ebene)

    def befehl(self, name, args):
        return self.reg.call(name, args)["ergebnis"]

    def bild(self):
        return self.ebene.bilder[-1]["ausgaben"]["OUT-1"]

    def zwei(self):
        return self.open("https://a.example/"), self.open("https://b.example/")

    def test_anpassen_legt_entwurf_an(self):
        a, b = self.zwei()
        r = self.core.aufteilung_anpassen()
        self.assertEqual((r["ausgabe"], r["vorher"], r["raster"], r["vorschlag"]), ("OUT-1", "halves", 48, "Eigene-1"))
        self.assertEqual(r["felder"], [[0, 0, 24, 48], [24, 0, 24, 48]])
        self.assertEqual(r["teilungen"], [{"nr": 1, "achse": "x", "lage": 24, "von": 0, "bis": 48}])
        snap = self.core.snapshot()
        o = snap["outputs"][0]
        self.assertEqual(o["layout"], "halves")              # gemeldet und gespeichert wird weiter das alte
        self.assertEqual([s["layout"] for s in o["seiten"]], ["halves"])
        self.assertTrue(o["anpassbar"])
        self.assertEqual(snap["anpassen"]["ausgabe"], "OUT-1")
        self.assertEqual(snap["anpassen"]["felder"], [[0, 0, 0.5, 1], [0.5, 0, 1, 1]])
        an = self.bild()["anpassen"]
        self.assertEqual(an["stand"], 1)
        self.assertEqual(len(an["griffe"]), 1)
        g = an["griffe"][0]
        self.assertEqual((g["achse"], g["linie"], g["von"], g["bis"]), ("x", 640, 0, 748))
        self.assertEqual(g["stufen"][0], [8, 213])
        self.assertEqual(g["stufen"][-1], [40, 1066])
        self.assertEqual(self.rect(a), (0, 0, 640, 748))      # nichts verschoben

    def test_verschieben_und_speichern_fein(self):
        a, b = self.zwei()
        self.core.aufteilung_anpassen()
        r = self.core.aufteilung_verschieben(0, 30)
        self.assertEqual((r["lage"], r["stand"]), (30, 2))
        self.assertEqual(self.rect(a), (0, 0, 800, 748))
        self.assertEqual(self.rect(b), (800, 0, 480, 748))
        self.assertEqual(self.bild()["anpassen"]["griffe"][0]["linie"], 800)
        # Arbeitsraum mitten im Anpassen: der Entwurf taucht nicht auf
        exp = Workspaces(self.core, self.dir).export()
        self.assertEqual(exp["outputs"][0]["layout"], "halves")
        self.assertNotIn("layouts", exp)
        r = self.core.aufteilung_speichern(None)
        self.assertEqual((r["name"], r["raster"], r["ausgabe"]), ("Eigene-1", 48, "OUT-1"))
        self.assertIsNone(self.core.anpassen)
        self.assertNotIn("anpassen", self.bild())
        self.assertEqual(self.core.snapshot()["outputs"][0]["layout"], "Eigene-1")
        self.assertEqual(self.rect(a), (0, 0, 800, 748))      # bleibt so
        self.assertRaises(ValueError, L.felder, L.ENTWURF)
        with open(os.path.join(self.dir, "layouts.json")) as f:
            self.assertEqual(json.load(f)["layouts"]["Eigene-1"],
                             {"raster": 48, "felder": [[0, 0, 30, 48], [30, 0, 18, 48]]})
        # Neu geladen: gleiches Raster, gleiche Felder
        L._eigene.clear()
        EigeneLayouts(self.core, self.dir)
        self.assertEqual((L.raster_von("Eigene-1"), L.felder("Eigene-1")), (48, [(0, 0, 30, 48), (30, 0, 18, 48)]))
        # Arbeitsraum nimmt das feine Layout mit, und das Schema nimmt es an
        exp = Workspaces(self.core, self.dir).export()
        self.assertEqual(exp["layouts"]["Eigene-1"]["raster"], 48)
        self.assertEqual(schema.validate(json.loads(json.dumps(exp)))["layouts"]["Eigene-1"].raster, 48)

    def test_auf_dem_12er_raster_einfach_gespeichert(self):
        self.zwei()
        self.core.aufteilung_anpassen()
        self.core.aufteilung_verschieben(0, 32)
        r = self.core.aufteilung_speichern("Breit")
        self.assertEqual((r["name"], r["raster"]), ("Breit", 12))
        self.assertEqual(L.felder("Breit"), [(0, 0, 8, 12), (8, 0, 4, 12)])
        with open(os.path.join(self.dir, "layouts.json")) as f:
            self.assertEqual(json.load(f)["layouts"]["Breit"], [[0, 0, 8, 12], [8, 0, 4, 12]])

    def test_eigenes_layout_anpassen_ueberschreibt_vorschlag(self):
        self.el.speichern("Mein", [(0, 0, 4, 12), (4, 0, 8, 12)])
        self.core.set_layout(None, "Mein")
        self.zwei()
        r = self.core.aufteilung_anpassen()
        self.assertEqual(r["vorschlag"], "Mein")
        self.core.aufteilung_verschieben(0, 21)
        self.assertEqual(self.core.aufteilung_speichern(None)["name"], "Mein")
        self.assertEqual(L.felder("Mein"), [(0, 0, 21, 48), (21, 0, 27, 48)])

    def test_begrenzt_und_veraltet(self):
        a, _b = self.zwei()
        self.core.aufteilung_anpassen()
        self.assertEqual(self.core.aufteilung_verschieben(0, 47)["lage"], 40)   # rechts mindestens 1/6
        self.assertEqual(self.rect(a), (0, 0, 1066, 748))
        stand = self.core.anpassen["stand"]
        r = self.core.aufteilung_verschieben(0, 20, stand=stand - 1)          # Meldung der Ebene zu alt
        self.assertTrue(r["veraltet"])
        self.assertEqual(self.rect(a), (0, 0, 1066, 748))
        with self.assertRaises(ApiError) as cm:
            self.core.aufteilung_verschieben(3, 20)
        self.assertEqual(cm.exception.code, "bad_divider")
        with self.assertRaises(ApiError) as cm:
            self.core.aufteilung_verschieben(0, 20, ausgabe="OUT-9")
        self.assertEqual(cm.exception.code, "not_adjusting")

    def test_abbrechen_stellt_wieder_her(self):
        a, b = self.zwei()
        self.core.aufteilung_anpassen()
        self.core.aufteilung_verschieben(0, 12)
        self.assertEqual(self.rect(a), (0, 0, 320, 748))
        self.assertEqual(self.core.aufteilung_abbrechen(), {"abgebrochen": True, "ausgabe": "OUT-1", "layout": "halves"})
        self.assertEqual(self.rect(a), (0, 0, 640, 748))
        self.assertEqual(self.rect(b), (640, 0, 640, 748))
        self.assertNotIn("anpassen", self.bild())
        self.assertIsNone(self.core.snapshot()["anpassen"])
        self.assertEqual(self.core.aufteilung_abbrechen(), {"abgebrochen": False})
        with self.assertRaises(ApiError) as cm:
            self.core.aufteilung_speichern("x")
        self.assertEqual(cm.exception.code, "not_adjusting")

    def test_layoutwechsel_beendet(self):
        a, _b = self.zwei()
        self.core.aufteilung_anpassen()
        self.core.aufteilung_verschieben(0, 12)
        self.core.set_layout(None, "quarters")
        self.assertIsNone(self.core.anpassen)
        self.assertRaises(ValueError, L.felder, L.ENTWURF)
        self.assertEqual(self.rect(a), (0, 0, 640, 374))

    def test_geloeschtes_vorher_beendet(self):
        self.el.speichern("Mein", [(0, 0, 4, 12), (4, 0, 8, 12)])
        self.core.set_layout(None, "Mein")
        self.zwei()
        self.core.aufteilung_anpassen()
        self.el.loeschen("Mein")
        self.assertIsNone(self.core.anpassen)
        self.assertEqual(self.core.snapshot()["outputs"][0]["layout"], "halves")

    def test_nichts_zu_ziehen(self):
        self.core.set_layout(None, "full")
        self.open("https://a.example/")
        self.assertFalse(self.core.snapshot()["outputs"][0]["anpassbar"])
        with self.assertRaises(ApiError) as cm:
            self.core.aufteilung_anpassen()
        self.assertEqual(cm.exception.code, "nothing_to_adjust")
        self.assertIsNone(self.core.anpassen)

    def test_rest_desktop_zeigt_erst_die_aufteilung(self):
        a, b = self.zwei()
        with self.ohne_wachsen():
            c = self.open("https://c.example/")                # dritter: Einzel-Desktop, sichtbar
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual((o["seite"], o["anpassbar"]), (1, False))
        self.core.aufteilung_anpassen()
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual(o["seite"], 0)
        self.assertEqual(self.core.focused_tile, a)
        self.assertEqual(self.rect(a), (0, 0, 640, 748))
        self.assertIn(self.core.tiles[c].win, self.comp.hidden)
        self.assertIn("anpassen", self.bild())
        # Auf den Rest-Desktop wechseln: dort keine Griffe (Einzelansicht), Anpassen läuft weiter
        self.core.seite_wechseln(None, nummer=2)
        self.assertNotIn("anpassen", self.bild())
        self.assertIsNotNone(self.core.anpassen)
        del b

    def test_zweimal_anpassen_behaelt_den_entwurf(self):
        self.zwei()
        self.core.aufteilung_anpassen()
        self.core.aufteilung_verschieben(0, 30)
        self.assertEqual(self.core.aufteilung_anpassen()["felder"], [[0, 0, 30, 48], [30, 0, 18, 48]])

    def test_ausgabe_getrennt_beendet(self):
        self.comp._outputs = [OUT1, OUT2]
        self.core.sync_outputs()
        self.map_all()
        self.core.aufteilung_anpassen("OUT-2")
        self.assertEqual(self.core.anpassen["ausgabe"], "OUT-2")
        self.comp._outputs = [OUT1]
        self.core.sync_outputs()
        self.assertIsNone(self.core.anpassen)

    def test_anderer_bildschirm_verwirft_den_ersten(self):
        self.comp._outputs = [OUT1, OUT2]
        self.core.sync_outputs()
        self.map_all()
        a, _b = self.zwei()
        self.core.aufteilung_anpassen("OUT-1")
        self.core.aufteilung_verschieben(0, 12)
        self.core.aufteilung_anpassen("OUT-2")
        self.assertEqual(self.core.anpassen["ausgabe"], "OUT-2")
        self.assertEqual(self.rect(a), (0, 0, 640, 748))

    def test_befehle(self):
        a, _b = self.zwei()
        r = self.befehl("aufteilung.anpassen", {})
        self.assertEqual(r["teilungen"][0]["nr"], 1)
        r = self.befehl("aufteilung.verschieben", {"teilung": 1, "lage": 36})
        self.assertEqual(r["lage"], 36)
        self.assertEqual(self.rect(a), (0, 0, 960, 748))
        r = self.befehl("aufteilung.speichern", {"name": "Dreiviertel"})
        self.assertEqual((r["name"], r["raster"]), ("Dreiviertel", 12))
        self.befehl("aufteilung.anpassen", {})
        self.assertEqual(self.befehl("aufteilung.abbrechen", {})["layout"], "Dreiviertel")
        with self.assertRaises(ApiError):
            self.befehl("aufteilung.verschieben", {"teilung": 0, "lage": 20})   # 1-basiert

    def test_ungueltiger_name_laesst_anpassen_offen(self):
        self.zwei()
        self.core.aufteilung_anpassen()
        for bad in ("halves", "mit leerzeichen", "~entwurf"):
            with self.assertRaises(ApiError) as cm:
                self.core.aufteilung_speichern(bad)
            self.assertEqual(cm.exception.code, "bad_layout")
        self.assertIsNotNone(self.core.anpassen)

    def test_layout_speichern_fein(self):
        r = self.befehl("layout.speichern", {"name": "f", "felder": "0,0,30,48;30,0,18,48", "raster": "48"})
        self.assertEqual(r["raster"], 48)
        with self.assertRaises(ApiError):
            self.befehl("layout.speichern", {"name": "g", "felder": "0,0,30,48;30,0,18,48"})   # Raster 12
        li = self.el.liste()
        self.assertEqual([x["raster"] for x in li["layouts"] if x["name"] == "f"], [48])
        self.assertEqual(li["raster_erlaubt"], [12, 48])


class Datei(unittest.TestCase):
    def setUp(self):
        self.addCleanup(L._eigene.clear)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def schreiben(self, obj):
        with open(os.path.join(self.dir, "layouts.json"), "w") as f:
            json.dump(obj, f)

    def test_fein_und_grob_nebeneinander(self):
        self.schreiben({"version": 1, "layouts": {"alt": [[0, 0, 6, 12]],
                                                  "neu": {"raster": 48, "felder": [[0, 0, 29, 48], [29, 0, 19, 48]]}}})
        k = Kern("test_befehle")
        k.setUp()
        try:
            EigeneLayouts(k.core, self.dir)
            self.assertEqual((L.raster_von("alt"), L.raster_von("neu")), (12, 48))
        finally:
            k.doCleanups()

    def test_kaputtes_feines_layout_beiseite(self):
        self.schreiben({"version": 1, "layouts": {"neu": {"raster": 48, "felder": [[0, 0, 4, 48]]}}})
        k = Kern("test_befehle")
        k.setUp()
        try:
            el = EigeneLayouts(k.core, self.dir)
            self.assertIn("8 × 8", el.fehler)
            self.assertTrue(os.path.exists(os.path.join(self.dir, "layouts-ungueltig.json")))
        finally:
            k.doCleanups()

    def test_schema_arbeitsraum(self):
        ws = {"version": 1, "layouts": {"f": {"raster": 48, "felder": [[0, 0, 30, 48], [30, 0, 18, 48]]}},
              "outputs": [{"name": "OUT-1", "layout": "f", "tiles": []}]}
        self.assertEqual(schema.validate(ws)["layouts"]["f"], L.Definition(48, [(0, 0, 30, 48), (30, 0, 18, 48)]))
        ws["layouts"]["f"]["raster"] = 24
        self.assertRaises(schema.SchemaError, schema.validate, ws)


class Ebene(unittest.TestCase):
    G = {"nr": 0, "achse": "x", "linie": 30, "von": 4, "bis": 46, "stufen": [[8, 10], [24, 30], [40, 50]]}

    def leinwand(self, w=60, h=50):
        return E.Leinwand(bytearray(w * h * 4), w, h)

    def bild(self, griffe):
        return {"bg": "#000000", "akzent": "#ffffff", "radius": 4,
                "ausgaben": {"A": {"kacheln": [], "fokus": None, "felder": [[2, 2, 26, 46], [32, 2, 26, 46]],
                                   "anpassen": {"stand": 3, "griffe": griffe}}}}

    def test_griffe_geprueft(self):
        a = self.bild([self.G])["ausgaben"]["A"]
        self.assertEqual(E.griffe_von(a), [E.Griff(0, "x", 30, 4, 46, ((8, 10), (24, 30), (40, 50)))])
        kaputt = [dict(self.G, achse="z"), dict(self.G, linie=True), dict(self.G, stufen=[]),
                  dict(self.G, stufen=[[1, 2, 3]]), dict(self.G, stufen=[["1", 2]]), dict(self.G, nr=None),
                  dict(self.G, von=10 ** 9), "griff"]
        for g in kaputt:
            with self.subTest(g=g):
                self.assertEqual(E.griffe_von(self.bild([g])["ausgaben"]["A"]), [])
        self.assertEqual(E.griffe_von(self.bild([self.G] * (E.MAX_GRIFFE + 1))["ausgaben"]["A"]), [])
        self.assertEqual(E.griffe_von({"kacheln": []}), [])

    def test_streifen_und_treffer(self):
        senk = E.Griff(0, "x", 100, 0, 200, ((50, 100),))
        waag = E.Griff(1, "y", 120, 0, 200, ((60, 120),))
        self.assertEqual(E.griff_rect(senk), (91, 0, 18, 200))
        self.assertEqual(E.griff_rect(waag), (0, 111, 200, 18))
        self.assertEqual(E.griff_bei([senk, waag], 104, 20), senk)
        self.assertEqual(E.griff_bei([senk, waag], 20, 125), waag)
        self.assertEqual(E.griff_bei([senk, waag], 101, 118), senk)    # Kreuzung: nächste Linie
        self.assertEqual(E.griff_bei([senk, waag], 106, 121), waag)
        self.assertIsNone(E.griff_bei([senk, waag], 20, 20))

    def test_stufe(self):
        g = E.griffe_von(self.bild([self.G])["ausgaben"]["A"])[0]
        self.assertEqual(E.stufe_bei(g, 0), (8, 10))
        self.assertEqual(E.stufe_bei(g, 38), (24, 30))
        self.assertEqual(E.stufe_bei(g, 999), (40, 50))

    def test_zeichnen(self):
        lw = self.leinwand()
        E.zeichne(lw, self.bild([self.G]), "A")
        self.assertEqual(px(lw, 30, 25), (204, 204, 204, 204))       # Griff in der Mitte der Teilung (80 %)
        E.zeichne(lw, self.bild([self.G]), "A", hover=0)
        self.assertEqual(px(lw, 30, 25), (255, 255, 255, 255))       # unter dem Zeiger: voll
        self.assertGreater(px(lw, 30, 6)[3], 0)                       # Linie über die ganze Teilung
        self.assertEqual(px(lw, 40, 6)[3], 0)                         # daneben frei
        self.assertGreater(px(lw, 2, 25)[3], 0)                       # Felder als Umriss
        self.assertEqual(px(lw, 15, 25)[3], 0)                        # Feldinneres frei
        # Beim Ziehen: Griff an der neuen Stelle, die alte blass
        E.zeichne(lw, self.bild([self.G]), "A", zug=(0, 50))
        self.assertEqual(px(lw, 50, 25), (255, 255, 255, 255))
        self.assertLess(px(lw, 30, 25)[3], 255)
        # Ohne "anpassen" keine Griffe
        b = self.bild([self.G])
        del b["ausgaben"]["A"]["anpassen"]
        E.zeichne(lw, b, "A")
        self.assertEqual(bytes(lw.buf), bytes(len(lw.buf)))

    def test_zeiger(self):
        n = E.ZEIGER_GROESSE
        x, y = E.zeiger_bild("x"), E.zeiger_bild("y")
        self.assertEqual(len(x), n * n * 4)

        def p(b, i, j):
            return b[(j * n + i) * 4:(j * n + i) * 4 + 4]
        self.assertEqual(p(x, n // 2, n // 2), b"\xff\xff\xff\xff")     # Hotspot weiß
        self.assertEqual(p(x, 0, 0), b"\0\0\0\0")
        self.assertEqual(p(x, 1, n // 2), b"\0\0\0\xff")               # Rand schwarz, Spitze links
        self.assertEqual(p(x, n // 2, 3), b"\0\0\0\0")                  # ↔: oben frei
        for i in range(n):                                              # ↕ ist ↔ gespiegelt an der Diagonalen
            for j in range(n):
                self.assertEqual(p(x, i, j), p(y, j, i))


if __name__ == "__main__":
    unittest.main()
