"""Befehlsmodell: Registry-Prüfung und die Befehle mit echtem Kern (Schein-Compositor)."""
import os
import tempfile
import unittest

from onehumanity_os import commands
from onehumanity_os.commands import Param, Registry
from onehumanity_os.core import ApiError
from onehumanity_os.favorites import Favorites
from onehumanity_os.workspace import Workspaces
from tests.unit.test_core import Base


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.reg = Registry()
        self.calls = []
        self.reg.register("test.eins", "Test", [
            Param("text", "text", "t", max_len=5),
            Param("zahl", "zahl", "z", pflicht=False, min=1, max=9),
            Param("wahl", "wahl", "w", pflicht=False, werte=["a", "b"]),
        ], lambda **kw: self.calls.append(kw) or "ok")

    def code(self, name, args):
        with self.assertRaises(ApiError) as cm:
            self.reg.call(name, args)
        return cm.exception.code, cm.exception.message

    def test_gueltig(self):
        self.assertEqual(self.reg.call("test.eins", {"text": "hallo", "zahl": 3, "wahl": "b"}),
                         {"befehl": "test.eins", "ergebnis": "ok"})
        self.assertEqual(self.calls, [{"text": "hallo", "zahl": 3, "wahl": "b"}])

    def test_optionale_fehlen_duerfen(self):
        self.reg.call("test.eins", {"text": "x"})
        self.assertEqual(self.calls, [{"text": "x"}])

    def test_unbekannter_befehl(self):
        for name in ("test.zwei", "", None, "rm -rf /", "test.eins;x"):
            self.assertEqual(self.code(name, {})[0], "unknown_command")

    def test_ungueltige_parameter(self):
        cases = [
            None,                                   # Pflicht fehlt
            [],                                     # kein Objekt
            {"text": "x", "extra": 1},              # unbekannt
            {"text": 5},                            # falscher Typ
            {"text": ""},                           # leer
            {"text": "zu lang"},                    # > max_len
            {"text": "a\nb"},                       # Steuerzeichen
            {"text": "a‮b"},                   # Bidi-Steuerzeichen
            {"text": "x", "zahl": 0},               # Bereich
            {"text": "x", "zahl": 10},
            {"text": "x", "zahl": True},            # bool ist keine Zahl
            {"text": "x", "zahl": "3"},             # Text ist keine Zahl
            {"text": "x", "wahl": "c"},             # nicht in der Wahl
        ]
        for args in cases:
            code, msg = self.code("test.eins", args)
            self.assertEqual(code, "bad_params", args)
            self.assertIn("test.eins", msg)
        self.assertEqual(self.calls, [])

    def test_liste_beschreibt_alles(self):
        d = self.reg.list()[0]
        self.assertEqual(d["name"], "test.eins")
        self.assertEqual([p["name"] for p in d["parameter"]], ["text", "zahl", "wahl"])
        self.assertEqual(d["parameter"][2]["werte"], ["a", "b"])

    def test_registrierung_prueft_namen(self):
        for bad in ("Gross.klein", "ohne_punkt", "a.b.c", "a.", ".b"):
            with self.assertRaises(ValueError):
                self.reg.register(bad, "x", [], lambda: None)
        with self.assertRaises(ValueError):
            self.reg.register("test.eins", "doppelt", [], lambda: None)


class CommandsTest(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Workspaces(self.core, os.path.join(self.tmp.name, "workspaces"))
        self.favs = Favorites(self.tmp.name, blocked_ports=(7777,), on_change=self.core.notify)
        self.core.extra_state["favoriten"] = self.favs.state
        self.reg = commands.build(self.core, self.ws, self.favs)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cmd(self, cmd, **args):
        r = self.reg.call(cmd, args)["ergebnis"]
        self.map_all()
        return r

    def err(self, cmd, **args):
        with self.assertRaises(ApiError) as cm:
            self.reg.call(cmd, args)
        return cm.exception.code

    def test_alle_geforderten_befehle_vorhanden(self):
        want = {"kachel.oeffnen", "kachel.schliessen", "kachel.verschieben", "layout.setzen", "raum.speichern",
                "raum.laden", "favorit.hinzufuegen", "favorit.oeffnen", "favorit.entfernen"}
        self.assertTrue(want <= set(self.reg.names()), want - set(self.reg.names()))
        for c in self.reg.list():
            self.assertTrue(c["beschreibung"])

    def test_kacheln_und_layout(self):
        a = self.run_cmd("kachel.oeffnen", url="https://a.example/")["id"]
        self.run_cmd("kachel.oeffnen", url="https://b.example/")
        self.run_cmd("layout.setzen", name="quarters")
        self.assertEqual(self.core.layouts["OUT-1"], "quarters")
        self.run_cmd("kachel.verschieben", richtung="weiter")
        self.core.focus_tile(a)
        self.run_cmd("kachel.schliessen")
        self.assertNotIn(a, self.core.tiles)
        self.assertEqual(self.err("kachel.oeffnen", url="file:///etc/passwd"), "bad_url")
        self.assertEqual(self.err("layout.setzen", name="riesig"), "bad_params")
        self.assertEqual(self.err("kachel.verschieben", richtung="hoch"), "bad_params")

    def test_schliessen_ohne_aktive_kachel(self):
        self.assertEqual(self.err("kachel.schliessen"), "not_found")

    def test_favorit_kachel_mit_aktueller_url(self):
        tid = self.run_cmd("kachel.oeffnen", url="https://a.example/start")["id"]
        t = self.core.tiles[tid]
        t.proc.on_url(t.proc, "https://a.example/artikel/7")
        r = self.run_cmd("favorit.hinzufuegen")
        self.assertEqual(r["nummer"], 1)
        self.assertEqual(r["favorit"], {"typ": "kachel", "url": "https://a.example/artikel/7", "feld": 0})
        self.assertFalse(self.run_cmd("favorit.hinzufuegen")["neu"])  # kein Doppel
        self.assertEqual(self.core.snapshot()["favoriten"]["liste"][0]["url"], "https://a.example/artikel/7")
        self.run_cmd("favorit.oeffnen", nummer=1)
        self.assertEqual(sorted(x.url for x in self.core.tiles.values()),
                         ["https://a.example/artikel/7", "https://a.example/start"])
        self.run_cmd("favorit.entfernen", nummer=1)
        self.assertEqual(self.favs.list(), [])
        self.assertEqual(self.err("favorit.oeffnen", nummer=1), "not_found")
        self.assertEqual(self.err("favorit.oeffnen", nummer=0), "bad_params")

    def test_favorit_umschalten(self):
        """Stern der Leiste: merken, noch einmal: entfernen; andere Favoriten behalten ihre Reihenfolge."""
        self.run_cmd("kachel.oeffnen", url="https://b.example/")
        self.run_cmd("favorit.hinzufuegen")
        tid = self.run_cmd("kachel.oeffnen", url="https://a.example/start")["id"]
        t = self.core.tiles[tid]
        t.proc.on_url(t.proc, "https://a.example/artikel/7")
        gemerkt = self.run_cmd("favorit.umschalten")
        self.assertEqual((gemerkt["nummer"], gemerkt["neu"], gemerkt["favorit"]["url"]),
                         (2, True, "https://a.example/artikel/7"))
        self.run_cmd("favorit.hinzufuegen", raum=self.raum_fuer_test())
        self.assertEqual(self.run_cmd("favorit.umschalten"), {"entfernt": 2, "favorit": gemerkt["favorit"]})
        self.assertEqual([f.get("url", f.get("name")) for f in self.favs.list()], ["https://b.example/", "t"])
        self.assertEqual(self.run_cmd("favorit.umschalten")["nummer"], 3)    # wieder gemerkt, jetzt am Ende

    def raum_fuer_test(self):
        self.run_cmd("raum.speichern", name="t")
        return "t"

    def test_favorit_umschalten_ohne_web_kachel(self):
        self.assertEqual(self.err("favorit.umschalten"), "no_tile")

    def test_favorit_raum(self):
        self.run_cmd("kachel.oeffnen", url="https://a.example/")
        self.run_cmd("raum.speichern", name="arbeit")
        self.assertEqual(self.err("favorit.hinzufuegen", raum="gibtsnicht"), "not_found")
        self.assertEqual(self.run_cmd("favorit.hinzufuegen", raum="arbeit")["favorit"], {"typ": "raum", "name": "arbeit"})
        self.run_cmd("favorit.oeffnen", nummer=1)
        self.assertEqual([x.url for x in self.core.tiles.values()], ["https://a.example/"])

    def test_favorit_ohne_aktive_kachel(self):
        self.assertEqual(self.err("favorit.hinzufuegen"), "no_tile")


if __name__ == "__main__":
    unittest.main()
