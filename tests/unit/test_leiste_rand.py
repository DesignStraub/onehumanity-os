"""Leiste am oberen Rand (11.12., PLAN.md 3y; cog-Patch 0020, Paket ab +onehumanity20) und links oder rechts (14.12.,
PLAN.md 3zd; cog-Patch 0021, Paket ab +onehumanity22).

Einstellung leiste.rand: "unten" (Standard), "oben", "links" oder "rechts". Oben beginnt die Fläche der Kacheln unter
der Leiste, der Hinweis „Was ist neu?“ steht unter ihr, und die Leiste als Ebene startet mit
ONEHUMANITY_COG_LEISTE_RAND=oben (ihr cog verankert sie dann oben, die Eingabe zählt von oben). Ein Wechsel startet
jede Leiste neu. Als Ebene geht oben nur mit unserem cog ab Patch 0020, sonst bleibt sie unten; als Fenster (älteres
cog) legt der Kern sie selbst oben hin. Links und rechts: eine Spalte von LEISTE_BREITE, ihre Seite um SEITEN_RAUM
breiter (Menüs und Texte daneben, leiste.raum), nur als Ebene mit Raum für Tipps ab Patch 0021."""
import io
import json
import os
import re
import shutil
import tempfile
import threading
import types
import unittest
from unittest import mock

from onehumanity_os import commands, tiles
from onehumanity_os import core as core_mod
from onehumanity_os import leiste as L
from onehumanity_os.core import BAR_HEIGHT, HINWEIS_ABSTAND, HINWEIS_GROESSE, LEISTE_BREITE, SEITEN_RAUM, ApiError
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
                c.leiste_seite_cog = c.leiste_plus and stufe >= tiles.LEISTE_SEITE_AB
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
        for rand in ("unten", "oben", "links", "rechts"):
            self.assertEqual(L.pruefe({"rand": rand}), {"rand": rand})
        for falsch in ("Links", "Oben", "mitte", "", None, 1, True):
            with self.assertRaises(ValueError, msg=repr(falsch)):
                L.pruefe({"rand": falsch})

    def test_katalog(self):
        self.assertEqual([r["name"] for r in L.katalog()["raender"]], ["unten", "oben", "links", "rechts"])
        self.assertEqual(L.SENKRECHT, ("links", "rechts"))

    def test_ab_stufe_22(self):
        self.assertGreater(tiles.LEISTE_SEITE_AB, tiles.LEISTE_RAND_AB)
        self.assertFalse(cog_stufe("0.18.5-1+onehumanity21") >= tiles.LEISTE_SEITE_AB)
        self.assertTrue(cog_stufe("0.18.5-1+onehumanity22") >= tiles.LEISTE_SEITE_AB)

    def test_cog_raum(self):
        """Rechteck neben der senkrechten Leiste als Befehl für ihr cog (Patch 0021): r<x>,<y>,<b>,<h>; oder r;"""
        self.assertEqual(L.cog_raum(None), b"r;")
        self.assertEqual(L.cog_raum((0, 120, 300, 40)), b"r0,120,300,40;")
        self.assertEqual(L.cog_raum((70, 0, 16384, 16384)), b"r70,0,16384,16384;")
        for falsch in ((-1, 0, 10, 10), (0, 0, 0, 10), (0, 0, 10, 0), (0, 0, 16385, 10), (True, 0, 10, 10),
                       (0.5, 0, 10, 10), ("1", 0, 10, 10), (0, None, 10, 10)):
            with self.assertRaises(ValueError, msg=repr(falsch)):
                L.cog_raum(falsch)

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
        for falsch in ("Links", "Oben", "mitte", ""):
            with self.assertRaises(ApiError, msg=repr(falsch)):
                self.reg.call("leiste.setzen", {"rand": falsch})
        self.assertEqual(self.core.leiste_rand, "unten")

    def test_links_und_rechts(self):
        for rand in ("links", "rechts"):
            self.assertEqual(self.reg.call("leiste.setzen", {"rand": rand})["ergebnis"]["rand"], rand)
            self.assertEqual(self.core.leiste_rand, rand)
            with open(os.path.join(self.tmp, "einstellungen.json")) as f:
                self.assertEqual(json.load(f)["leiste"], {"rand": rand})

    def test_zustand_fuer_die_kachel(self):
        def raender():
            z = self.e.zustand()["leiste"]
            return [r["name"] for r in z["raender"]], z["rand_moeglich"]
        self.assertEqual(self.e.zustand()["leiste"]["rand"], "unten")
        self.assertEqual(raender(), (["unten", "oben"], True))          # Base: Leiste als Fenster, oben geht immer
        self.core.leiste_ebene, self.core.leiste_oben_cog = True, False
        self.assertEqual(raender(), (["unten"], False))                 # Ebene ohne Patch 0020
        self.core.leiste_oben_cog = True
        self.assertEqual(raender(), (["unten", "oben"], True))
        self.core.leiste_seite_cog = True                               # Patch 0021, aber ohne Raum für Tipps
        self.assertEqual(raender(), (["unten", "oben"], True))
        self.core.leiste_plus = True
        self.assertEqual(raender(), (["unten", "oben", "links", "rechts"], True))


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
            self.core.leiste_rand_setzen("mitte")
        self.assertEqual(self.core.leiste_rand, "unten")


@_mit_cog(22)
class Seite(Ebene):
    """Links und rechts (PLAN.md 3zd): Spalte von LEISTE_BREITE, Seite um SEITEN_RAUM breiter, Rechteck daneben."""

    def seite(self, rand):
        self.core.leiste_rand_setzen(rand)
        alt = self.leiste()
        alt.proc = types.SimpleNamespace(returncode=0)
        alt.on_exit(alt)                                      # das alte cog ist beendet: neues mit Rand
        return self.leiste()

    def test_flaeche_neben_der_leiste(self):
        a = self.open("https://a.example/")                  # Hälften: links
        self.assertEqual(self.rect(a), (0, 0, 640, 800 - BAR_HEIGHT))
        self.core.leiste_rand_setzen("links")
        self.assertEqual(self.rect(a), (LEISTE_BREITE, 0, (1280 - LEISTE_BREITE) // 2, 800))
        self.core.leiste_rand_setzen("rechts")
        self.assertEqual(self.rect(a), (0, 0, (1280 - LEISTE_BREITE) // 2, 800))
        self.core.leiste_rand_setzen("unten")
        self.assertEqual(self.rect(a), (0, 0, 640, 800 - BAR_HEIGHT))

    def test_leiste_startet_neu_als_spalte(self):
        p = self.leiste()
        self.assertEqual(p.startgroesse, (1280, BAR_HEIGHT + core_mod.TIPP_RAUM))
        q = self.seite("links")
        self.assertTrue(p.stopping)
        self.assertEqual(q.leiste_rand, "links")
        self.assertEqual(q.startgroesse, (LEISTE_BREITE + SEITEN_RAUM, 800))   # Leiste und Raum daneben, ganze Höhe
        self.assertEqual(q.leiste_eingabe, "%d,2" % LEISTE_BREITE)
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual((o["leiste_rand"], o["leiste_oben"]), ("links", False))
        r = self.seite("rechts")
        self.assertTrue(q.stopping)
        self.assertEqual(r.leiste_rand, "rechts")
        self.assertEqual(self.core.snapshot()["outputs"][0]["leiste_rand"], "rechts")
        u = self.seite("unten")
        self.assertIsNone(getattr(u, "leiste_rand", None))
        self.assertEqual(u.startgroesse, (1280, BAR_HEIGHT + core_mod.TIPP_RAUM))
        self.assertEqual(self.core.snapshot()["outputs"][0]["leiste_rand"], "unten")

    def test_hinweis_unten_in_der_flaeche(self):
        self.seite("links")
        name, r = self.core._hinweis_platz()
        w, h = HINWEIS_GROESSE
        self.assertEqual(tuple(r), (LEISTE_BREITE + (1280 - LEISTE_BREITE - w) // 2, 800 - HINWEIS_ABSTAND - h, w, h))
        self.seite("rechts")
        _name, r = self.core._hinweis_platz()
        self.assertEqual(r.x, (1280 - LEISTE_BREITE - w) // 2)

    def test_griffe_neben_der_leiste(self):
        self.seite("links")
        self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.aufteilung_anpassen()                       # Entwurf: ein Griff zwischen den Hälften
        g = self.core._griffe(self.core._get_output("OUT-1"))
        self.assertEqual([(x["achse"], x["linie"], x["von"], x["bis"]) for x in g],
                         [("x", LEISTE_BREITE + (1280 - LEISTE_BREITE) // 2, 0, 800)])

    def test_flaeche_der_seite(self):
        self.seite("links")
        self.assertEqual(tuple(self.core._leiste_flaeche("OUT-1")), (0, 0, LEISTE_BREITE + SEITEN_RAUM, 800))
        self.seite("rechts")
        self.assertEqual(tuple(self.core._leiste_flaeche("OUT-1")),
                         (1280 - LEISTE_BREITE - SEITEN_RAUM, 0, LEISTE_BREITE + SEITEN_RAUM, 800))

    def test_raum_neben_der_leiste(self):
        """Ein Menü daneben: Rechteck an cog, die Leiste über den Fenstern; ohne Menü wieder darunter."""
        p = self.seite("links")
        self.assertEqual(p.gesendet, [b"uzr;"])               # beim Start: unter den Fenstern, kein Rechteck
        self.assertEqual(self.core.leiste_raum((72, 300, 320, 44), "OUT-1"),
                         {"ausgabe": "OUT-1", "raum": [72, 300, 320, 44]})
        self.assertEqual(p.gesendet[-1], b"ozr72,300,320,44;")
        self.core.leiste_raum((72, 300, 320, 44), "OUT-1")    # dasselbe: nichts Neues an cog
        self.assertEqual(len(p.gesendet), 2)
        self.assertEqual(self.core.leiste_raum(None, "OUT-1"), {"ausgabe": "OUT-1", "raum": None})
        self.assertEqual(p.gesendet[-1], b"uzr;")

    def test_raum_als_befehl(self):
        p = self.seite("rechts")
        reg = commands.build(self.core, None, None)
        r = reg.call("leiste.raum", {"x": 10, "y": 20, "b": 30, "h": 40, "ausgabe": "OUT-1"})["ergebnis"]
        self.assertEqual(r["raum"], [10, 20, 30, 40])
        self.assertEqual(p.gesendet[-1], b"ozr10,20,30,40;")
        self.assertIsNone(reg.call("leiste.raum", {"ausgabe": "OUT-1"})["ergebnis"]["raum"])
        with self.assertRaises(ApiError):
            reg.call("leiste.raum", {"x": 10, "y": 20})                         # nur ein Teil
        with self.assertRaises(ApiError):
            reg.call("leiste.raum", {"x": -1, "y": 20, "b": 30, "h": 40})
        with self.assertRaises(ApiError):
            self.core.leiste_raum((0, 0, 0, 10), "OUT-1")

    def test_raum_unten_ohne_wirkung(self):
        p = self.leiste()
        p.gesendet = []
        self.assertIsNone(self.core.leiste_raum((0, 0, 100, 40), "OUT-1")["raum"])
        self.assertEqual(p.gesendet, [])                      # unten kennt cog den Befehl nicht unbedingt

    def test_neustart_vergisst_den_raum(self):
        self.seite("links")
        self.core.leiste_raum((72, 300, 320, 44), "OUT-1")
        q = self.seite("rechts")
        self.assertIsNone(self.core.shells["OUT-1"].raum)
        self.assertNotIn(b"r72", b"".join(q.gesendet))

    def test_gesperrt_kein_raum(self):
        p = self.seite("links")
        self.core.leiste_raum((72, 300, 320, 44), "OUT-1")
        with mock.patch.object(self.core, "_vorhang_zu", return_value=True):
            self.core._leiste_lage(self.core.shells["OUT-1"])
        self.assertEqual(p.gesendet[-1], b"uzr;")


@_mit_cog(21)
class SeiteOhneCog22(Ebene):
    def test_bleibt_unten(self):
        a = self.open("https://a.example/")
        p = self.leiste()
        self.core.leiste_rand_setzen("links")
        self.assertEqual(self.core.leiste_rand, "links")     # gespeichert, aber unwirksam
        self.assertEqual(self.rect(a), (0, 0, 640, 800 - BAR_HEIGHT))
        self.assertFalse(p.stopping)
        self.assertEqual(self.core.snapshot()["outputs"][0]["leiste_rand"], "unten")
        self.core.leiste_rand_setzen("oben")                  # oben geht mit +21
        self.assertEqual(self.rect(a), (0, BAR_HEIGHT, 640, 800 - BAR_HEIGHT))


class SeiteAlsFenster(Base):
    """Ohne Ebene (Debians cog) gibt es links und rechts nicht: Menüs und Texte bräuchten den Raum daneben."""

    def test_bleibt_unten(self):
        a = self.open("https://a.example/")
        self.core.leiste_seite_cog = True
        self.core.leiste_rand_setzen("rechts")
        self.assertEqual(self.rect(a), (0, 0, 640, 800 - BAR_HEIGHT))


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

    def test_neben_der_leiste(self):
        """Links und rechts (PLAN.md 3zd): Verborgen bleibt der Streifen am Rand frei (der Abstand ist breiter), geholt
        wird der Griff der äußeren Spalte um die Leiste kürzer."""
        self.core.leiste_seite_cog = True
        self.open(WA)
        self.open(WB)
        self.core.leiste_rand_setzen("links")
        b = (1280 - LEISTE_BREITE - 3 * 12) // 2
        self.assertEqual(self.bild()["koepfe"], [[LEISTE_BREITE + 12, 0, b, 12], [LEISTE_BREITE + 24 + b, 0, b, 12]])
        self.core.leiste_ausblenden_setzen(True)
        self.core.leiste_zeigen("OUT-1", False)
        self.assertEqual(self.bild()["koepfe"], [[12, 0, 622, 12], [646, 0, 622, 12]])        # Streifen (2 px) frei
        self.core.leiste_zeigen("OUT-1", True)
        self.assertEqual(self.bild()["koepfe"], [[LEISTE_BREITE, 0, 634 - LEISTE_BREITE, 12], [646, 0, 622, 12]])
        self.core.leiste_zeigen("OUT-1", False)
        self.core.leiste_rand_setzen("rechts")
        self.core.leiste_zeigen("OUT-1", True)
        self.assertEqual(self.bild()["koepfe"], [[12, 0, 622, 12], [646, 0, 1280 - LEISTE_BREITE - 646, 12]])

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

    def test_links_und_rechts(self):
        self.assertEqual(self.env("HDMI-A-1", "links")["ONEHUMANITY_COG_LEISTE_RAND"], "links")
        self.assertEqual(self.env("HDMI-A-1", "rechts")["ONEHUMANITY_COG_LEISTE_RAND"], "rechts")

    def test_unten_ohne_variable(self):
        self.assertNotIn("ONEHUMANITY_COG_LEISTE_RAND", self.env("HDMI-A-1", None))

    def test_nur_fuer_die_leiste(self):
        self.assertNotIn("ONEHUMANITY_COG_LEISTE_RAND", self.env(None, "oben"))


if __name__ == "__main__":
    unittest.main()


class ShellSeite(unittest.TestCase):
    """Die Seite der Leiste links oder rechts (PLAN.md 3zd): Orte untereinander, Menüs und Texte im Raum daneben, dessen
    Rechteck sie dem Daemon meldet (leiste.raum). Das Verhalten prüft tests/vm/test_leiste_seite.py in der VM."""

    @classmethod
    def setUpClass(cls):
        d = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")

        def lesen(n):
            with open(os.path.join(d, n), encoding="utf-8") as f:
                return f.read()
        cls.js, cls.css, cls.html = lesen("shell.js"), lesen("shell.css"), lesen("index.html")
        cls.ejs, cls.ecss = lesen("einstellungen.js"), lesen("einstellungen.css")

    def test_rand_aus_dem_zustand(self):
        # so, wie der Daemon dieses cog gestartet hat; ein älterer Daemon meldet nur leiste_oben
        self.assertIn('if (o) rand = o.leiste_rand || (o.leiste_oben ? "oben" : "unten");', self.js)
        self.assertIn('c.toggle("seite", rand === "links" || rand === "rechts");', self.js)
        self.assertIn("renderRand(ausgabe());", self.js)
        self.assertNotIn('toggle("oben", !!(o && o.leiste_oben))', self.js)

    def test_spalte(self):
        self.assertIn("--b: 64px;", self.css)                 # = LEISTE_BREITE
        self.assertIn("const LEISTE_B = 64;", self.js)
        self.assertIn("body.seite #dock { flex-direction: column; width: 50px;", self.css)
        self.assertIn("body.seite .zone { flex-direction: column; }", self.css)
        self.assertIn("body.versteckt.seite.links #dock { translate: calc(-100% - 30px) 0; }", self.css)
        self.assertIn("body.versteckt.seite.rechts #dock { translate: calc(100% + 30px) 0; }", self.css)
        # eingepasst wird senkrecht nach der Höhe
        self.assertIn('if ((seite ? $("dock").offsetHeight : $("dock").offsetWidth) <= platz) break;', self.js)
        self.assertIn("body.seite.messen #dock { height: max-content !important; max-height: none !important; }", self.css)

    def test_texte_im_raum_daneben(self):
        self.assertIn('<div id="seitenfeld" class="seitenfeld"></div>', self.html)
        self.assertIn('const texte = [$("hinweis"), $("anpassen-leiste"), $("msg")];', self.js)
        self.assertIn('kinderSetzen($("seitenfeld"), seite ? texte : []);', self.js)
        self.assertIn("body.versteckt .seitenfeld { visibility: hidden; }", self.css)

    def test_raum_melden(self):
        """Nur senkrecht; was offen ist, als ein Rechteck; verborgen, gesperrt oder ohne Menü: keins."""
        rumpf = re.search(r"function raumRechteck\(\) \{\n(.*?)\n  \}\n", self.js, re.S).group(1)
        self.assertIn('if (!senkrecht() || versteckt() || document.body.classList.contains("verdeckt")) return null;',
                      rumpf)
        self.assertIn('if (energieOffen && !$("energie-menue").hidden) teile.push($("energie-menue"));', rumpf)
        self.assertIn('if (layoutWahlOffen) teile.push($("layout-wahl"));', rumpf)
        senden = re.search(r"function raumSenden\(\) \{\n(.*?)\n  \}\n", self.js, re.S).group(1)
        self.assertIn("if (!state || !senkrecht() || state.gesperrt) return;", senden)
        self.assertIn('befehl("leiste.raum", r ? { x: r[0], y: r[1], b: r[2], h: r[3], ausgabe: output } : '
                      '{ ausgabe: output })', senden)
        for name in ("energie", "layoutWahl", "msg", "render", "renderVersteckt", "dockVersatzSetzen"):
            rumpf = re.search(r"function %s\([^)]*\) \{\n(.*?)\n  \}\n" % name, self.js, re.S).group(1)
            self.assertIn("raumMelden();", rumpf, name)

    def test_menues_daneben(self):
        platz = re.search(r"function energiePlatz\(m\) \{\n(.*?)\n  \}\n", self.js, re.S).group(1)
        self.assertIn('m.classList.toggle("gespiegelt", !links);', platz)   # „Sperren“ am Knopf
        self.assertIn("dockRuecken(0);", platz)
        self.assertIn("body.seite.links .layout-wahl { left: calc(100% + 8px); }", self.css)
        self.assertIn("body.seite.rechts .layout-wahl { left: auto; right: calc(100% + 8px); }", self.css)

    def test_einstellungen(self):
        self.assertIn('"rand.links": "Links"', self.ejs)
        self.assertIn('"rand.links": "Left"', self.ejs)
        self.assertIn('["oben", "links", "rechts"].forEach((k) => v.classList.toggle(k, r === k));', self.ejs)
        self.assertIn(".vorschau-desktop.links b { left: 6px; }", self.ecss)
        # Orte untereinander: links heißt oben, rechts unten
        self.assertIn('const ortName = (ort) => T("ort." + (!senk ? ort : ort === "links" ? "oben" : ort === "rechts" '
                      '? "unten" : ort));', self.ejs)

    def test_texte_senkrecht(self):
        # Datum unter der Uhr, Pfeile hoch und runter: über data-t, damit ein Sprachwechsel den Text behält
        for k in ("leiste.datum_senkrecht", "leiste.elemente_text_senkrecht"):
            self.assertEqual(self.ejs.count('"%s": ' % k), 2, k)                 # deutsch und englisch
        self.assertIn('textSetzen($("leiste-datum-text"), "t", "leiste.datum" + s);', self.ejs)
        self.assertIn('textSetzen($("leiste-datum"), "tLabel", "leiste.datum" + s);', self.ejs)
        self.assertIn('textSetzen($("leiste-elemente-hilfe"), "t", "leiste.elemente_text" + s);', self.ejs)
        self.assertIn("e.dataset[art] = k;", self.ejs)
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell",
                               "einstellungen.html"), encoding="utf-8") as f:
            ehtml = f.read()
        self.assertIn('id="leiste-datum-text" data-t="leiste.datum"', ehtml)
        self.assertIn('id="leiste-elemente-hilfe" data-t="leiste.elemente_text"', ehtml)
