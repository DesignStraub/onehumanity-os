"""Startgröße (7.12., PLAN 3l): Jede Kachel beginnt in der Größe ihres Feldes. Der Kern gibt sie dem Prozess mit, der
Prozess als Umgebung an cog. Nur unser cog liest sie (Patch 0003); Debians cog ignoriert die Variablen."""
import io
import os
import shutil
import tempfile
import unittest
from unittest import mock

from onehumanity_os import tiles
from onehumanity_os.compositor_sway import FRAME, SwayCompositor
from tests.unit.test_core import Base, FakeComp, FakeProc, OUT1

BREITE, HOEHE = "ONEHUMANITY_COG_START_WIDTH", "ONEHUMANITY_COG_START_HEIGHT"


class RahmenComp(FakeComp):
    """Wie Sway: Mit Rahmen ist der Inhalt rundum 2 Pixel kleiner als das Rechteck."""

    def inhalt(self, rect, frame=False):
        w, h = rect[2], rect[3]
        return (w - 4, h - 4) if frame else (w, h)


class Kern(Base):
    def setUp(self):
        Base.setUp(self)
        alt = self.core.make_process

        def make(key, url, bg, on_exit, on_url=None, inhaltsfilter=None):
            return alt(key, url, bg, on_exit, on_url)

        self.core.make_process = make
        self.core.system_urls["ansicht"] = lambda k: "http://127.0.0.1:7777/ansicht#token=x&ansicht=" + k
        self.core.einstellungen_url = lambda: "http://127.0.0.1:7777/einstellungen#token=x"

    def groesse(self, tid):
        return self.core.tiles[tid].proc.startgroesse

    def test_feld_der_aufteilung_und_neuer_desktop(self):
        self.core.set_layout("OUT-1", "halves")
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.assertEqual(self.groesse(a), (640, 748))
        self.assertEqual(self.groesse(b), (640, 748))
        # genau so groß zeigt der Kern sie dann auch: Sway muss auf kein neues Bild warten
        self.assertEqual(self.rect(a)[2:], self.groesse(a))
        self.assertEqual(self.rect(b)[2:], self.groesse(b))
        c = self.open("https://c.example/")              # kein Feld frei: Die Aufteilung wächst (3zj), c in der Mitte
        self.assertEqual(self.groesse(c), (427, 748))
        self.assertEqual(self.rect(c)[2:], (427, 748))
        with self.ohne_wachsen():
            d = self.open("https://d.example/")          # kann sie nicht wachsen: eigener Desktop, ganze Fläche
        self.assertEqual(self.groesse(d), (1280, 748))
        self.assertEqual(self.rect(d)[2:], (1280, 748))

    def test_viertel(self):
        self.core.set_layout("OUT-1", "quarters")
        a = self.open("https://a.example/")
        self.assertEqual(self.groesse(a), (640, 374))
        self.assertEqual(self.rect(a)[2:], (640, 374))

    def test_system_kachel_und_ansicht_nach_dem_wachsen(self):
        self.core.set_layout("OUT-1", "full")
        e = self.core.open_tile(None, art="einstellungen")["id"]
        self.map_all()
        self.assertEqual(self.groesse(e), (1280, 748))
        # Die Ansicht lässt die Aufteilung erst wachsen (Voll -> Hälften) und beginnt dann in ihrem neuen Feld
        r = self.core.datei_ansicht("Eingang", "Foto.png", "bild")
        self.map_all()
        self.assertEqual(self.core.snapshot()["outputs"][0]["layout"], "halves")
        self.assertEqual(self.groesse(r["id"]), (640, 748))
        self.assertEqual(self.rect(r["id"])[2:], (640, 748))

    def test_ohne_feld_keine_startgroesse(self):
        a = self.open("https://a.example/")
        t = self.core.tiles[a]
        t.output = "GIBT-ES-NICHT"
        self.assertIsNone(self.core._startgroesse(t))


class KernMitRahmen(Base):
    """Ohne System-Ebene zeigt Sway einen Rahmen (rahmen=True): Die Startgröße ist dann der Inhalt darin."""

    def setUp(self):
        Base.setUp(self)
        self.comp = RahmenComp([OUT1])
        self.procs = []
        from onehumanity_os.core import Core

        def make(key, url, bg, on_exit, on_url=None):
            p = FakeProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p

        self.core = Core(self.comp, make, 7777, lambda o: "http://127.0.0.1:7777/#token=x&output=" + o)
        self.core.sync_outputs()
        self.map_all()

    def test_rahmen_abgezogen(self):
        self.assertTrue(self.core.rahmen)
        self.core.set_layout("OUT-1", "halves")
        a = self.open("https://a.example/")
        self.assertEqual(self.core.tiles[a].proc.startgroesse, (636, 744))
        self.core.rahmen = False                         # mit Ebene: kein Rahmen von Sway
        b = self.open("https://b.example/")
        self.assertEqual(self.core.tiles[b].proc.startgroesse, (640, 748))


class Sway(unittest.TestCase):
    def test_inhalt(self):
        c = SwayCompositor("/nirgends", [])
        self.assertEqual(c.inhalt((12, 12, 1256, 724)), (1256, 724))
        self.assertEqual(c.inhalt((12, 12, 1256, 724), frame=True), (1256 - 2 * FRAME, 724 - 2 * FRAME))
        self.assertEqual(c.inhalt((0, 0, 2, 3), frame=True), (1, 1))


class Umgebung(unittest.TestCase):
    def test_werte(self):
        self.assertEqual(tiles.startgroesse_env((1256, 724)), {BREITE: "1256", HOEHE: "724"})
        for falsch in (None, (), (0, 724), (1256, 0), (True, 724), (16385, 724), (1256.0, 724), ("1256", "724"),
                       (1, 2, 3), "1256x724", 5):
            self.assertEqual(tiles.startgroesse_env(falsch), {}, falsch)

    def umgebung(self, groesse):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        gesehen = {}

        class FakePopen:
            pid = 4242424

            def __init__(self, args, env=None, **kw):
                gesehen["env"] = dict(env)
                self.stderr = io.BytesIO(b"")

            def wait(self, timeout=None):
                return 0

        p = tiles.WebviewProcess("tile-t1", "https://example.org/", os.path.join(tmp, "p"), {"WAYLAND_DISPLAY": "w"})
        p.startgroesse = groesse
        with mock.patch.object(tiles.subprocess, "Popen", FakePopen), mock.patch.object(tiles.os, "killpg"):
            p.start()
            self.assertTrue(p.warten(5))
        return gesehen["env"]

    def test_prozess_bekommt_sie(self):
        env = self.umgebung((640, 748))
        self.assertEqual((env[BREITE], env[HOEHE]), ("640", "748"))
        self.assertEqual(env["WAYLAND_DISPLAY"], "w")

    def test_ohne_groesse_nichts(self):
        env = self.umgebung(None)
        self.assertNotIn(BREITE, env)
        self.assertNotIn(HOEHE, env)


if __name__ == "__main__":
    unittest.main()
