"""E5: ein Layout-Format (12 × 12 Einheiten), Prüfregeln, eigene Layouts."""
import itertools
import json
import os
import shutil
import tempfile
import unittest

from onehumanity_os import commands, schema
from onehumanity_os import layout as L
from onehumanity_os.core import ApiError
from onehumanity_os.eigene_layouts import EigeneLayouts
from onehumanity_os.layout import LayoutFehler, Rect
from onehumanity_os.workspace import Workspaces
from tests.unit.test_core import Base

AREA = Rect(0, 0, 1280, 800)


class Format(unittest.TestCase):
    def test_standard_im_raster_und_gueltig(self):
        for name, rects in L.STANDARD.items():
            with self.subTest(name=name):
                self.assertEqual(L.pruefe_felder(rects), rects)
                self.assertEqual(L.luecken(rects), 0)

    def test_pixel_wie_vorher(self):
        # Gleiche Pixel wie das alte Bruchteil-Format (1/3 = 4/12 usw.)
        self.assertEqual(L.slot_rects("columns", AREA),
                         [Rect(0, 0, 426, 800), Rect(426, 0, 427, 800), Rect(853, 0, 427, 800)])
        self.assertEqual(L.slot_rects("thirds", Rect(0, 0, 1200, 800)),
                         [Rect(0, 0, 400, 800), Rect(400, 0, 800, 800)])

    def test_bruchteile(self):
        self.assertEqual(L.bruchteile("halves"), [[0, 0, 0.5, 1], [0.5, 0, 1, 1]])


class Regeln(unittest.TestCase):
    def fehler(self, rects):
        with self.assertRaises(LayoutFehler) as cm:
            L.pruefe_felder(rects)
        return str(cm.exception)

    def test_ausserhalb(self):
        self.assertIn("Raster", self.fehler([(10, 0, 4, 12)]))
        self.assertIn("Raster", self.fehler([(-1, 0, 4, 4)]))
        self.assertIn("Raster", self.fehler([(0, 11, 4, 2)]))

    def test_ueberlappung(self):
        self.assertIn("überlappt Feld 1", self.fehler([(0, 0, 6, 6), (5, 5, 4, 4)]))

    def test_beruehren_ist_keine_ueberlappung(self):
        L.pruefe_felder([(0, 0, 6, 6), (6, 0, 6, 6), (0, 6, 12, 6)])

    def test_zu_klein(self):
        self.assertIn("kleiner", self.fehler([(0, 0, 1, 12)]))
        self.assertIn("kleiner", self.fehler([(0, 0, 12, 1)]))
        self.assertIn("kleiner", self.fehler([(0, 0, 0, 0)]))

    def test_anzahl(self):
        self.assertIn("1 bis 9", self.fehler([]))
        zehn = [(x * 2, y * 2, 2, 2) for x in range(5) for y in range(2)]
        self.assertIn("1 bis 9", self.fehler(zehn))
        neun = [(x * 4, y * 4, 4, 4) for x in range(3) for y in range(3)]
        self.assertEqual(len(L.pruefe_felder(neun)), 9)

    def test_typen(self):
        for bad in ("x", [(0, 0, 6)], [(0, 0, 6, 6.0)], [(0, 0, True, 6)], [None], [["0", 0, 6, 6]]):
            with self.subTest(bad=bad):
                self.assertRaises(LayoutFehler, L.pruefe_felder, bad)

    def test_luecken_erlaubt_mit_hinweis(self):
        rects = L.pruefe_felder([(0, 0, 6, 6)])
        self.assertEqual(L.luecken(rects), 144 - 36)

    def test_windrad(self):
        # Vier Rechtecke um ein Mittelfeld: mit Sway-Tiling nicht darstellbar, hier gültig.
        windrad = [(0, 0, 8, 4), (8, 0, 4, 8), (4, 8, 8, 4), (0, 4, 4, 8), (4, 4, 4, 4)]
        L.pruefe_felder(windrad)
        self.assertEqual(L.luecken(windrad), 0)


class Text(unittest.TestCase):
    def test_parsen(self):
        self.assertEqual(L.felder_aus_text("0,0,6,12;6,0,6,12"), [(0, 0, 6, 12), (6, 0, 6, 12)])

    def test_format_falsch(self):
        for bad in ("", "0,0,6", "0,0,6,12;", "a,b,c,d", "0,0,6,12 ", "0,0,-6,12", "100,0,6,12",
                    ";".join(["0,0,2,2"] * 10), 5):
            with self.subTest(bad=bad):
                self.assertRaises(LayoutFehler, L.felder_aus_text, bad)


class Eigene(unittest.TestCase):
    def setUp(self):
        self.addCleanup(L._eigene.clear)

    def test_registrieren_und_nutzen(self):
        windrad = [(0, 0, 8, 4), (8, 0, 4, 8), (4, 8, 8, 4), (0, 4, 4, 8), (4, 4, 4, 4)]
        L.registrieren("windrad", windrad)
        self.assertTrue(L.bekannt("windrad"))
        self.assertEqual(L.namen()[-1], "windrad")
        self.assertEqual(L.slot_count("windrad"), 5)
        rs = L.slot_rects("windrad", AREA, 12)
        for a, b in itertools.combinations(rs, 2):
            self.assertFalse(a.x < b.x + b.w and b.x < a.x + a.w and a.y < b.y + b.h and b.y < a.y + a.h)
        p = L.arrange("windrad", AREA, [("a", 4)])
        self.assertEqual(p["a"].rect, Rect(426, 266, 427, 267))
        L.entfernen("windrad")
        self.assertFalse(L.bekannt("windrad"))
        self.assertRaises(ValueError, L.slot_rects, "windrad", AREA)

    def test_name(self):
        for bad in ("halves", "Halves", "", "a b", "../x", "x" * 65, ".x", None):
            with self.subTest(bad=bad):
                self.assertRaises(LayoutFehler, L.registrieren, bad, [(0, 0, 12, 12)])

    def test_ungueltige_felder_nicht_registriert(self):
        self.assertRaises(LayoutFehler, L.registrieren, "kaputt", [(0, 0, 8, 8), (4, 4, 8, 8)])
        self.assertFalse(L.bekannt("kaputt"))

    def test_hoechstzahl(self):
        for i in range(L.MAX_EIGENE):
            L.registrieren("l%d" % i, [(0, 0, 12, 12)])
        self.assertRaises(LayoutFehler, L.registrieren, "zuviel", [(0, 0, 12, 12)])
        L.registrieren("l0", [(0, 0, 6, 12)])   # überschreiben geht


class MitKern(Base):
    WINDRAD = "0,0,8,4;8,0,4,8;4,8,8,4;0,4,4,8;4,4,4,4"

    def setUp(self):
        Base.setUp(self)
        self.addCleanup(L._eigene.clear)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.el = EigeneLayouts(self.core, self.dir)
        self.reg = commands.build(self.core, None, None, eigene_layouts=self.el)

    def test_speichern_setzen_datei(self):
        r = self.reg.call("layout.speichern", {"name": "windrad", "felder": self.WINDRAD})
        self.assertTrue(r["ergebnis"]["neu"] if "ergebnis" in r else r["neu"])
        st = os.stat(os.path.join(self.dir, "layouts.json"))
        self.assertEqual(st.st_mode & 0o777, 0o600)
        snap = self.core.snapshot()
        self.assertIn("windrad", snap["layouts"])
        self.assertEqual(snap["slot_counts"]["windrad"], 5)
        self.reg.call("layout.setzen", {"name": "windrad"})
        for i in range(5):
            self.open("https://%d.example/" % i)
        rs = self.visible_rects()
        self.assertEqual(len(rs), 5)
        # Neu laden aus der Datei
        L._eigene.clear()
        EigeneLayouts(self.core, self.dir)
        self.assertEqual(L.felder("windrad"), L.felder_aus_text(self.WINDRAD))

    def test_ungueltig_abgelehnt(self):
        for felder in ("0,0,8,8;4,4,8,8", "0,0,1,12", "0,0,13,12", "quatsch"):
            with self.assertRaises(ApiError) as cm:
                self.reg.call("layout.speichern", {"name": "x", "felder": felder})
            self.assertEqual(cm.exception.code, "bad_layout")
        with self.assertRaises(ApiError):
            self.reg.call("layout.speichern", {"name": "quarters", "felder": "0,0,12,12"})
        self.assertFalse(os.path.exists(os.path.join(self.dir, "layouts.json")))
        with self.assertRaises(ApiError):
            self.reg.call("layout.setzen", {"name": "x"})

    def test_loeschen_stellt_auf_das_kleinste_passende(self):
        """Seit 21.12. (PLAN.md 3zj: „höchstens ein Plus“) das kleinste Layout der Kette, in das alle Fenster passen;
        bis dahin immer Hälften."""
        self.reg.call("layout.speichern", {"name": "windrad", "felder": self.WINDRAD})
        self.reg.call("layout.setzen", {"name": "windrad"})
        r = self.reg.call("layout.loeschen", {"name": "windrad"})
        r = r.get("ergebnis", r)
        self.assertEqual(r["umgestellt"], ["OUT-1"])
        self.assertEqual(self.core.snapshot()["outputs"][0]["layout"], "full")         # kein Fenster: ein Plus
        self.reg.call("layout.speichern", {"name": "windrad", "felder": self.WINDRAD})
        self.reg.call("layout.setzen", {"name": "windrad"})
        for c in "abc":
            self.core.open_tile("https://%s.example/" % c)
        self.reg.call("layout.loeschen", {"name": "windrad"})
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual((o["layout"], sorted(t["slot"] for t in o["tiles"])), ("columns", [0, 1, 2]))
        self.assertFalse(L.bekannt("windrad"))
        with self.assertRaises(ApiError) as cm:
            self.reg.call("layout.loeschen", {"name": "halves"})
        self.assertEqual(cm.exception.code, "standard_layout")
        with self.assertRaises(ApiError):
            self.reg.call("layout.loeschen", {"name": "gibtsnicht"})

    def test_arbeitsraum_nimmt_layout_mit(self):
        self.reg.call("layout.speichern", {"name": "windrad", "felder": self.WINDRAD})
        self.reg.call("layout.setzen", {"name": "windrad"})
        self.open("https://a.example/")
        ws = Workspaces(self.core, os.path.join(self.dir, "ws"))
        exp = ws.export()
        self.assertEqual(exp["layouts"], {"windrad": [list(r) for r in L.felder_aus_text(self.WINDRAD)]})
        # Auf einem System ohne das Layout: Arbeitsraum bringt es mit
        L._eigene.clear()
        os.remove(os.path.join(self.dir, "layouts.json"))
        self.assertRaises(schema.SchemaError, schema.validate, dict(exp, layouts={}))
        ws.load(json.loads(json.dumps(exp)))
        self.assertTrue(L.bekannt("windrad"))
        self.assertEqual(self.core.snapshot()["outputs"][0]["layout"], "windrad")
        with open(os.path.join(self.dir, "layouts.json")) as f:
            self.assertIn("windrad", json.load(f)["layouts"])

    def test_schema_prueft_mitgebrachte_layouts(self):
        base = {"version": 1, "outputs": [{"name": "A", "layout": "x", "tiles": []}]}
        for defs in ({"x": [[0, 0, 8, 8], [4, 4, 8, 8]]}, {"x": [[0, 0, 1, 1]]}, {"halves": [[0, 0, 12, 12]]},
                     {"x": "0,0,12,12"}, [["x"]]):
            with self.subTest(defs=defs):
                self.assertRaises(schema.SchemaError, schema.validate, dict(base, layouts=defs))
        ok = schema.validate(dict(base, layouts={"x": [[0, 0, 12, 12]], "unbenutzt": [[0, 0, 12, 12]]}))
        self.assertEqual(ok["layouts"], {"x": L.Definition(12, [(0, 0, 12, 12)])})
        # slot ist die Position: hinter dem letzten Feld beginnt ein weiterer Desktop (gültig), 16+ nicht
        ws = {"version": 1, "outputs": [{"name": "A", "layout": "x", "tiles": [{"url": "https://a.example/", "slot": 1}]}],
              "layouts": {"x": [[0, 0, 12, 12]]}}
        self.assertEqual(schema.validate(ws)["outputs"][0]["tiles"][0]["slot"], 1)
        ws["outputs"][0]["tiles"][0]["slot"] = 16
        self.assertRaises(schema.SchemaError, schema.validate, ws)

    def test_kaputte_datei(self):
        with open(os.path.join(self.dir, "layouts.json"), "w") as f:
            json.dump({"version": 1, "layouts": {"a": [[0, 0, 8, 8], [4, 4, 8, 8]]}}, f)
        L._eigene.clear()
        el = EigeneLayouts(self.core, self.dir)
        self.assertIn("überlappt", el.fehler)
        self.assertEqual(L.eigene(), {})
        self.assertIn("überlappt", el.liste()["fehler"])
        self.assertIn("überlappt", self.core.snapshot()["eigene_layouts"]["fehler"])
        # beiseitegelegt: späteres Speichern überschreibt die kaputte Datei nicht
        self.assertTrue(os.path.exists(os.path.join(self.dir, "layouts-ungueltig.json")))
        el.speichern("neu", "0,0,12,12")
        with open(os.path.join(self.dir, "layouts-ungueltig.json")) as f:
            self.assertIn("[4, 4, 8, 8]", f.read())
        self.assertIsNone(el.fehler)

    def test_liste(self):
        self.reg.call("layout.speichern", {"name": "halb", "felder": "0,0,6,6"})
        li = self.el.liste()
        self.assertEqual([x["name"] for x in li["layouts"]][-1], "halb")
        self.assertEqual(li["layouts"][-1]["luecken"], 144 - 36)
        self.assertEqual(li["raster"], 12)
        self.assertTrue(li["layouts"][0]["standard"])
        # Befehlsbeschreibung liefert aktuelle Werte
        d = [c for c in self.reg.list() if c["name"] == "layout.setzen"][0]
        self.assertIn("halb", d["parameter"][0]["werte"])


class Suche(unittest.TestCase):
    def test_vorschlaege(self):
        from onehumanity_os import suche
        q = {"layouts": ["windrad"]}
        titel = [v["titel"] for v in suche.vorschlaege("windrad", q)]
        # Wie Leiste und Einstellungen: „Aufteilung“ (3zf); „layout“ findet sie weiter
        self.assertIn("Aufteilung: windrad", titel)
        self.assertIn("Aufteilung bearbeiten: windrad", titel)
        for frage in ("layout entwerfen", "aufteilung entwerfen"):
            v = [v for v in suche.vorschlaege(frage, q) if v["befehl"] == "layout.bearbeiten"]
            self.assertTrue(v, frage)
        for frage in ("löschen layout", "löschen aufteilung"):
            weg = [v for v in suche.vorschlaege(frage, q) if v["befehl"] == "layout.loeschen"]
            self.assertEqual([v["titel"] for v in weg], ["Aufteilung löschen: windrad"], frage)
        weg = [v for v in suche.vorschlaege("löschen windrad", q) if v["befehl"] == "layout.loeschen"]
        self.assertEqual(weg[0]["args"], {"name": "windrad"})
        self.assertIn("layout.speichern", suche.BEFEHLE)
        self.assertNotIn("layout.bearbeiten", suche.BEFEHLE)


if __name__ == "__main__":
    unittest.main()
