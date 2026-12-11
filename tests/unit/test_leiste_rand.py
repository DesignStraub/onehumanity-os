"""Leiste am oberen Rand (11.12., PLAN.md 3y; cog-Patch 0020, Paket ab +onehumanity20).

Einstellung leiste.rand: "unten" (Standard) oder "oben". Oben beginnt die Fläche der Kacheln unter der Leiste, der
Hinweis „Was ist neu?“ steht unter ihr, und die Leiste als Ebene startet mit ONEHUMANITY_COG_LEISTE_RAND=oben (ihr cog
verankert sie dann oben, die Eingabe zählt von oben). Ein Wechsel startet jede Leiste neu. Als Ebene geht oben nur mit
unserem cog ab Patch 0020, sonst bleibt sie unten; als Fenster (älteres cog) legt der Kern sie selbst oben hin."""
import io
import json
import os
import shutil
import tempfile
import threading
import types
import unittest
from unittest import mock

from onehumanity_os import commands, tiles
from onehumanity_os import core as core_mod
from onehumanity_os import leiste as L
from onehumanity_os.core import BAR_HEIGHT, HINWEIS_ABSTAND, HINWEIS_GROESSE, ApiError
from onehumanity_os.einstellungen import Einstellungen
from onehumanity_os.selbsttest import cog_stufe
from tests.unit.test_core import Base
from tests.unit.test_kopfleiste import WA, WB, KopfBasis
from tests.unit.test_leiste_ebene import Ebene


def _mit_cog(stufe):
    """Core liest die Ausgaben erst, wenn die Fähigkeiten des cog stehen (wie __main__ mit +onehumanity<stufe>)."""
    def deko(cls):
        orig = cls.setUp

        def setUp(self):
            echt = core_mod.Core.sync_outputs

            def sync(c):
                c.leiste_ebene = stufe >= tiles.LEISTE_EBENE_AB
                c.leiste_plus = c.leiste_ebene and stufe >= tiles.LEISTE_PLUS_AB
                c.leiste_oben_cog = c.leiste_ebene and stufe >= tiles.LEISTE_RAND_AB
                return echt(c)
            with mock.patch.object(core_mod.Core, "sync_outputs", sync):
                orig(self)
        cls.setUp = setUp
        return cls
    return deko


class Einstellung(unittest.TestCase):
    def test_standard_unten(self):
        self.assertEqual(L.STANDARD["rand"], "unten")
        self.assertEqual(L.wirksam()["rand"], "unten")
        self.assertEqual(L.wirksam({"rand": "oben"})["rand"], "oben")

    def test_pruefen(self):
        self.assertEqual(L.pruefe({"rand": "oben"}), {"rand": "oben"})
        self.assertEqual(L.pruefe({"rand": "unten"}), {"rand": "unten"})
        for falsch in ("links", "rechts", "Oben", "", None, 1, True):
            with self.assertRaises(ValueError, msg=repr(falsch)):
                L.pruefe({"rand": falsch})

    def test_katalog(self):
        self.assertEqual([r["name"] for r in L.katalog()["raender"]], ["unten", "oben"])

    def test_ab_stufe_20(self):
        self.assertGreater(tiles.LEISTE_RAND_AB, tiles.LEISTE_PLUS_AB)
        self.assertFalse(cog_stufe("0.18.5-1+onehumanity19") >= tiles.LEISTE_RAND_AB)
        self.assertTrue(cog_stufe("0.18.5-1+onehumanity20") >= tiles.LEISTE_RAND_AB)
        self.assertFalse(cog_stufe("0.18.5-1") >= tiles.LEISTE_RAND_AB)


class Befehl(Base):
    """leiste.setzen rand=… über die Einstellungen bis in den Kern; Zurücksetzen bringt die Leiste wieder nach unten."""

    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.e = Einstellungen(self.core, self.tmp, socket_pfad=os.path.join(self.tmp, "d.sock"), timeout=1)
        self.core.extra_state["leiste"] = self.e.leiste
        self.reg = commands.build(self.core, None, None, einstellungen=self.e)

    def test_oben_und_zurueck(self):
        r = self.reg.call("leiste.setzen", {"rand": "oben"})["ergebnis"]
        self.assertEqual(r["rand"], "oben")
        self.assertEqual(self.core.leiste_rand, "oben")
        with open(os.path.join(self.tmp, "einstellungen.json")) as f:
            self.assertEqual(json.load(f)["leiste"], {"rand": "oben"})
        self.assertEqual(self.core.snapshot()["leiste"]["rand"], "oben")
        self.reg.call("leiste.zuruecksetzen", {})
        self.assertEqual(self.core.leiste_rand, "unten")

    def test_ungueltig(self):
        for falsch in ("links", "Oben", ""):
            with self.assertRaises(ApiError, msg=repr(falsch)):
                self.reg.call("leiste.setzen", {"rand": falsch})
        self.assertEqual(self.core.leiste_rand, "unten")

    def test_zustand_fuer_die_kachel(self):
        z = self.e.zustand()["leiste"]
        self.assertEqual(z["rand"], "unten")
        self.assertEqual([r["name"] for r in z["raender"]], ["unten", "oben"])
        self.assertTrue(z["rand_moeglich"])                  # Base: Leiste als Fenster, oben geht immer
        self.core.leiste_ebene, self.core.leiste_oben_cog = True, False
        self.assertFalse(self.e.zustand()["leiste"]["rand_moeglich"])   # Ebene ohne Patch 0020
        self.core.leiste_oben_cog = True
        self.assertTrue(self.e.zustand()["leiste"]["rand_moeglich"])


@_mit_cog(20)
class Oben(Ebene):
    def oben(self):
        self.core.leiste_rand_setzen("oben")
        alt = self.leiste()
        alt.proc = types.SimpleNamespace(returncode=0)
        alt.on_exit(alt)                                      # das alte cog ist beendet: neues mit Rand
        return self.leiste()

    def test_flaeche_unter_der_leiste(self):
        a = self.open("https://a.example/")                  # Hälften: links
        self.assertEqual(self.rect(a), (0, 0, 640, 800 - BAR_HEIGHT))
        self.core.leiste_rand_setzen("oben")
        self.assertEqual(self.rect(a), (0, BAR_HEIGHT, 640, 800 - BAR_HEIGHT))
        self.core.leiste_rand_setzen("unten")
        self.assertEqual(self.rect(a), (0, 0, 640, 800 - BAR_HEIGHT))

    def test_leiste_startet_neu_mit_rand(self):
        p = self.leiste()
        self.assertIsNone(getattr(p, "leiste_rand", None))
        self.assertFalse(self.core.snapshot()["outputs"][0]["leiste_oben"])
        q = self.oben()
        self.assertTrue(p.stopping)
        self.assertIsNot(q, p)
        self.assertEqual(q.leiste_rand, "oben")
        self.assertEqual(q.leiste, "OUT-1")
        self.assertTrue(self.core.snapshot()["outputs"][0]["leiste_oben"])

    def test_gleicher_rand_kein_neustart(self):
        p = self.leiste()
        self.core.leiste_rand_setzen("unten")
        self.assertFalse(p.stopping)
        q = self.oben()
        self.core.leiste_rand_setzen("oben")
        self.assertFalse(q.stopping)

    def test_hinweis_unter_der_leiste(self):
        self.oben()
        name, r = self.core._hinweis_platz()
        self.assertEqual(name, "OUT-1")
        self.assertEqual((r.y, r.w, r.h), (BAR_HEIGHT + HINWEIS_ABSTAND, HINWEIS_GROESSE[0], HINWEIS_GROESSE[1]))

    def test_griffe_unter_der_leiste(self):
        self.oben()
        self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.aufteilung_anpassen()                       # Entwurf: ein Griff zwischen den Hälften
        g = self.core._griffe(self.core._get_output("OUT-1"))
        self.assertEqual([(x["achse"], x["linie"], x["von"], x["bis"]) for x in g], [("x", 640, BAR_HEIGHT, 800)])

    def test_ungueltig(self):
        with self.assertRaises(ApiError):
            self.core.leiste_rand_setzen("links")
        self.assertEqual(self.core.leiste_rand, "unten")


@_mit_cog(19)
class ObenOhneCog20(Ebene):
    def test_bleibt_unten(self):
        a = self.open("https://a.example/")
        p = self.leiste()
        self.core.leiste_rand_setzen("oben")
        self.assertEqual(self.core.leiste_rand, "oben")      # gespeichert, aber unwirksam
        self.assertEqual(self.rect(a), (0, 0, 640, 800 - BAR_HEIGHT))
        self.assertFalse(p.stopping)                         # kein Neustart: das cog könnte es nicht
        self.assertFalse(self.core.snapshot()["outputs"][0]["leiste_oben"])


class ObenAlsFenster(Base):
    """Ohne Ebene (Debians cog): Die Leiste ist ein Fenster, der Kern legt es oben hin."""

    def test_fenster_oben(self):
        a = self.open("https://a.example/")
        self.core.leiste_rand_setzen("oben")
        p = self.core.shells["OUT-1"].proc
        p.proc = types.SimpleNamespace(returncode=0)
        p.on_exit(p)
        self.map_all()
        self.assertEqual(self.comp.shown[self.core.shells["OUT-1"].win], (0, 0, 1280, BAR_HEIGHT))
        self.assertEqual(self.rect(a), (0, BAR_HEIGHT, 640, 800 - BAR_HEIGHT))
        self.assertIsNone(getattr(self.core.shells["OUT-1"].proc, "leiste_rand", None))   # kein cog-Rand nötig


@_mit_cog(20)
class KopfGriffe(KopfBasis):
    """Griffe der Kopfleiste im Abstand über den oberen Kacheln: oben unter der Leiste; ist sie ausgeblendet, bleibt ihr
    Streifen am oberen Rand frei (die Ebene nähme ihr dort sonst den Zeiger)."""
    map_all = Ebene.map_all                 # die Leiste als Ebene bekommt kein Fenster
    _gemappt = Ebene._gemappt

    def test_unter_der_leiste(self):
        self.open(WA)
        self.open(WB)
        self.assertEqual(self.bild()["koepfe"], [[12, 0, 622, 12], [646, 0, 622, 12]])        # Leiste unten
        self.core.leiste_rand_setzen("oben")
        self.assertEqual(self.bild()["koepfe"], [[12, 52, 622, 12], [646, 52, 622, 12]])
        self.core.leiste_ausblenden_setzen(True)                  # sichtbar, bis ihre Seite sie verbirgt
        self.assertNotIn("koepfe", self.bild())                                                 # unter der Leiste
        self.core.leiste_zeigen("OUT-1", False)
        self.assertEqual(self.bild()["koepfe"], [[12, 2, 622, 10], [646, 2, 622, 10]])        # Streifen frei
        self.core.leiste_zeigen("OUT-1", True)                    # geholt: über der oberen Reihe liegt die Leiste
        self.assertNotIn("koepfe", self.bild())
        self.core.leiste_zeigen("OUT-1", False)
        self.core.leiste_rand_setzen("unten")
        self.assertEqual(self.bild()["koepfe"], [[12, 0, 622, 12], [646, 0, 622, 12]])        # Streifen ist unten


class Umgebung(unittest.TestCase):
    """WebviewProcess: ONEHUMANITY_COG_LEISTE_RAND nur für die Leiste und nur, wenn der Kern „oben“ setzt."""

    def env(self, leiste, rand):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        gesehen = {}
        ende = threading.Event()
        self.addCleanup(ende.set)

        class FakePopen:
            pid = 4242425

            def __init__(self, args, env=None, pass_fds=(), **kw):
                gesehen["env"] = dict(env)
                self.stderr = io.BytesIO(b"")

            def wait(self, timeout=None):
                ende.wait(timeout)
                return 0

        p = tiles.WebviewProcess("shell-OUT-1", "http://127.0.0.1:7777/", os.path.join(tmp, "p"), {})
        p.leiste = leiste
        p.leiste_rand = rand
        with mock.patch.object(tiles.subprocess, "Popen", FakePopen), mock.patch.object(tiles.os, "killpg"):
            p.start()
        return gesehen["env"]

    def test_oben(self):
        self.assertEqual(self.env("HDMI-A-1", "oben")["ONEHUMANITY_COG_LEISTE_RAND"], "oben")

    def test_unten_ohne_variable(self):
        self.assertNotIn("ONEHUMANITY_COG_LEISTE_RAND", self.env("HDMI-A-1", None))

    def test_nur_fuer_die_leiste(self):
        self.assertNotIn("ONEHUMANITY_COG_LEISTE_RAND", self.env(None, "oben"))


if __name__ == "__main__":
    unittest.main()
