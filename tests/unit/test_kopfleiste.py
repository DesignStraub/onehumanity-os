"""Kopfleiste am Fenster (PLAN.md 3u, cog ab Patch 0018), über ihre Pipe auch Adressen ohne Ladevorgang (Patch 0024).

- rein: Zeilen der Kopfleiste (tiles.parse_kopf_line, tiles.parse_adresse_line), Name in der Mitte (core.kopf_name), Griffe und Ziehen im Bild
  der Ebene (koepfe_von, ziehen_von, eingabe_rects, kopf_pille) und die Pille gezeichnet.
- WebviewProcess: eigene Pipe für die Meldungen (Schreib-Ende an cog), Befehle B/b, F/f und K über die Pipe aus
  Patch 0016, zu lange und falsche Zeilen fallen weg.
- Kern: wer welche Kopfleiste bekommt, Schließen, Doppelklick, Ziehen (auch auf den zweiten Bildschirm), Abbruch,
  Griffe im Bild der Ebene, Verweilen und Klick auf einem Griff, Pfeile für den Verlauf im Feld.
- Ebene-Dienst: Meldung "kopf" geprüft an den Kern.
"""
import io
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from onehumanity_os import ebene as E
from onehumanity_os import tiles
from onehumanity_os.core import DESKTOP_BG, KOPF_NAME_BYTE, kopf_name
from onehumanity_os.ebene_dienst import EbeneDienst
from tests.unit.test_core import OUT2
from tests.unit.test_ebene import FakeEbene, px
from tests.unit.test_verlauf import KernBasis, NavProc

WA = "https://a.example/"
WB = "https://b.example/"


class Zeilen(unittest.TestCase):
    def test_gueltig(self):
        p = tiles.parse_kopf_line
        self.assertEqual(p(b"schliessen"), ("schliessen",))
        self.assertEqual(p("voll"), ("voll",))
        self.assertEqual(p(b"zug start"), ("zug", "start"))
        self.assertEqual(p(b"zug 12 -40"), ("zug", "lage", 12, -40))
        self.assertEqual(p(b"zug ende -2147483648 2147483647"), ("zug", "ende", -2147483648, 2147483647))
        self.assertEqual(p(b"zug abbruch"), ("zug", "abbruch"))

    def test_ungueltig(self):
        for falsch in (b"", b"schliessen ", b" voll", b"Schliessen", b"zug", b"zug 1", b"zug a b", b"zug ende 1",
                       b"zug 1 2 3", b"zug 12345678901 1", b"zug +1 2", b"zug \xd9\xa1 2", b"voll\r",
                       "zug ١ 2", b"schliessen" + b" " * 80, None, 5):
            self.assertIsNone(tiles.parse_kopf_line(falsch), falsch)

    def test_adresse(self):
        p = tiles.parse_adresse_line
        doc = "https://cryptpad.fr/presentation/#/2/presentation/edit/AbC-1_x+y/"
        self.assertEqual(p(b"adresse " + doc.encode("ascii")), doc)
        self.assertEqual(p(bytearray(b"adresse https://a.example/?q=%C3%A4")), "https://a.example/?q=%C3%A4")
        self.assertEqual(p(b"adresse " + b"a" * 2048), "a" * 2048)                # so lang, wie urlcheck sie nimmt
        for falsch in (b"adresse ", b"adresse", b"adresse  https://a.example/", b"adresse https://a.example/ ",
                       b"adresse https://a.example/#a b", b"adresse https://\xc3\xa4.example/",
                       b"adresse https://a.example/\r", b"adresse https://a.example/\x00", b"Adresse https://a.example/",
                       b"adresse " + b"a" * 2049, "adresse https://a.example/", None, 5):
            self.assertIsNone(p(falsch), falsch)


class Name(unittest.TestCase):
    def test_bereinigt(self):
        self.assertEqual(kopf_name("Rechner"), "Rechner")
        self.assertEqual(kopf_name("  Bericht\n  2026.pdf "), "Bericht 2026.pdf")
        self.assertEqual(kopf_name("gut‮gnu​.txt"), "gutgnu.txt")       # Richtungs- und Formatzeichen
        self.assertEqual(kopf_name("a\x00b\x1bc d"), "abcd")
        self.assertIsNone(kopf_name(" \n‮ "))
        self.assertIsNone(kopf_name(None))
        self.assertIsNone(kopf_name(42))

    def test_gekuerzt(self):
        for text in ("x" * 200, "ä" * 100, "日本" * 50):
            n = kopf_name(text)
            self.assertLessEqual(len(n.encode("utf-8")), KOPF_NAME_BYTE)
            self.assertTrue(n.endswith("…"))
            self.assertTrue(text.startswith(n[:-1]))
        self.assertEqual(kopf_name("y" * KOPF_NAME_BYTE), "y" * KOPF_NAME_BYTE)


class EbeneRein(unittest.TestCase):
    def test_koepfe_geprueft(self):
        self.assertEqual(E.koepfe_von({"koepfe": [[12, 0, 600, 12]]}), [(12, 0, 600, 12)])
        for falsch in ({"koepfe": [[1, 2, 3]]}, {"koepfe": "x"}, {"koepfe": [[0, 0, 0, 12]]},
                       {"koepfe": [[0, 0, 10, 10]] * (E.MAX_KOEPFE + 1)}, {}, None):
            self.assertEqual(E.koepfe_von(falsch), [], falsch)

    def test_eingabe_mit_griffen(self):
        a = {"plus": [[0, 20, 100, 100]], "koepfe": [[12, 0, 600, 12]]}
        self.assertEqual(E.eingabe_rects(a), ((0, 20, 100, 100), (12, 0, 600, 12)))

    def test_ziehen_geprueft(self):
        felder = [[0, 0, 10, 10], [10, 0, 10, 10]]
        self.assertEqual(E.ziehen_von({"felder": felder, "ziehen": {"quelle": 0, "ziel": 1}}), (1, 0))
        self.assertEqual(E.ziehen_von({"felder": felder, "ziehen": {"quelle": 1, "ziel": None}}), (None, 1))
        for roh in ({"quelle": 2, "ziel": -1}, {"quelle": True, "ziel": "1"}, "x"):
            self.assertEqual(E.ziehen_von({"felder": felder, "ziehen": roh}), (None, None), roh)
        self.assertEqual(E.ziehen_von({"ziehen": {"quelle": 0}}), (None, None))      # ohne Felder
        self.assertEqual(E.ziehen_von(None), (None, None))

    def test_pille(self):
        x, y, w, h = E.kopf_pille((12, 0, 600, 12))
        self.assertEqual((w, h), (E.KOPF_PILLE[0], E.KOPF_PILLE_H))
        self.assertEqual(x + w // 2, 12 + 300)                                 # mittig über der Kachel
        self.assertLessEqual(y + h, 12 - 4)                                    # über dem Fokusrahmen
        self.assertEqual(E.kopf_pille((12, 0, 600, 12), True)[2], E.KOPF_PILLE[1])
        self.assertEqual(E.kopf_pille((0, 0, 30, 12))[2], 14)                  # schmale Kachel: kürzer

    def test_gezeichnet(self):
        lw = E.Leinwand(bytearray(200 * 60 * 4), 200, 60)
        bild = {"bg": DESKTOP_BG, "akzent": "#0071e3", "radius": 10,
                "ausgaben": {"A": {"kacheln": [[0, 12, 200, 48]], "koepfe": [[0, 0, 200, 12]]}}}
        E.zeichne(lw, bild, "A")
        x, y, w, h = E.kopf_pille((0, 0, 200, 12))
        ruhig = px(lw, x + w // 2, y + h // 2)[3]
        self.assertGreater(ruhig, 0)
        self.assertEqual(px(lw, x - 3, y + h // 2)[3], 0)                       # nur die Pille
        E.zeichne(lw, bild, "A", kopf=0)
        x2, y2, w2, h2 = E.kopf_pille((0, 0, 200, 12), True)
        self.assertGreater(px(lw, x2 + w2 // 2, y2 + h2 // 2)[3], ruhig)        # unter dem Zeiger kräftiger
        self.assertGreater(px(lw, x2 + 1, y2 + h2 // 2)[3], 0)                  # und breiter
        bild["ausgaben"]["A"]["felder"] = [[0, 12, 100, 48], [100, 12, 100, 48]]
        E.zeichne(lw, bild, "A", ziel=1, quelle=0)                              # beim Ziehen keine Pille
        self.assertEqual(px(lw, x + w // 2, y + h // 2)[3], 0)


class Prozess(unittest.TestCase):
    """WebviewProcess mit Kopfleiste: eigene Pipe für die Meldungen, Befehle über die Pipe aus Patch 0016."""

    def starten(self, kopf=True, nav=True):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        gesehen = {}
        ende = threading.Event()
        self.addCleanup(ende.set)

        class FakePopen:
            pid = 4242426

            def __init__(self, args, env=None, pass_fds=(), **kw):
                gesehen["env"] = dict(env)
                gesehen["pass_fds"] = tuple(pass_fds)
                fds = {int(env[k]): k for k in ("ONEHUMANITY_COG_NAV_FD", "ONEHUMANITY_COG_KOPF_FD") if k in env}
                gesehen["fds"] = {k: os.dup(fd) for fd, k in fds.items()}       # was cog bekäme
                self.stderr = io.BytesIO(b"")

            def wait(self, timeout=None):
                ende.wait(timeout)
                return 0

        p = tiles.WebviewProcess("tile-t1", WA, os.path.join(tmp, "p"), {})
        self.ereignisse = []
        if nav:
            p.on_nav = lambda proc, ereignis: None
        p.kopf = kopf
        p.on_kopf = lambda proc, ereignis: self.ereignisse.append(ereignis)
        with mock.patch.object(tiles.subprocess, "Popen", FakePopen), mock.patch.object(tiles.os, "killpg"):
            p.start()
        for fd in gesehen["fds"].values():
            self.addCleanup(self._zu, fd)
        return p, gesehen, ende

    @staticmethod
    def _zu(fd):
        try:
            os.close(fd)
        except OSError:
            pass

    def warten_auf(self, n):
        for _ in range(200):
            if len(self.ereignisse) >= n:
                return
            threading.Event().wait(0.01)

    def test_pipe_und_meldungen(self):
        p, g, ende = self.starten()
        env = g["env"]
        self.assertIn(int(env["ONEHUMANITY_COG_KOPF_FD"]), g["pass_fds"])
        self.assertNotIn("ONEHUMANITY_COG_KOPF_NAME", env)                      # Web-Kachel: die Domain
        w = g["fds"]["ONEHUMANITY_COG_KOPF_FD"]
        os.write(w, b"zug start\nzug 10 -5\nquatsch\n" + b"x" * 100)
        os.write(w, b"y" * 100 + b" zug 1 1\nzug ende 300 40\nschli")
        os.write(w, b"essen\nvoll\n")
        os.close(w)                                                              # cog beendet: Leser endet
        self.warten_auf(5)
        self.assertEqual(self.ereignisse, [("zug", "start"), ("zug", "lage", 10, -5), ("zug", "ende", 300, 40),
                                           ("schliessen",), ("voll",)])
        ende.set()
        self.assertTrue(p.warten(5))

    def test_name_fuer_andere_kacheln(self):
        _p, g, _ende = self.starten(kopf="Rechner")
        self.assertEqual(g["env"]["ONEHUMANITY_COG_KOPF_NAME"], "Rechner")

    def test_ohne_verlauf_oder_kopf_keine_pipe(self):
        for kopf, nav in ((True, False), (None, True)):
            p, g, _ende = self.starten(kopf=kopf, nav=nav)
            self.assertNotIn("ONEHUMANITY_COG_KOPF_FD", g["env"])
            self.assertFalse(p.feld_verlauf(True, False))
            self.assertFalse(p.kopf_zeigen())

    def test_befehle(self):
        p, g, ende = self.starten()
        r = g["fds"]["ONEHUMANITY_COG_NAV_FD"]
        self.assertTrue(p.feld_verlauf(False, False))
        self.assertTrue(p.feld_verlauf(False, False))                           # unverändert: nichts
        self.assertTrue(p.feld_verlauf(True, False))
        self.assertTrue(p.kopf_zeigen())
        self.assertTrue(p.feld_verlauf(True, True))
        self.assertEqual(os.read(r, 64), b"bfBfKBF")
        ende.set()
        self.assertTrue(p.warten(5))
        self.assertFalse(p.kopf_zeigen())
        self.assertFalse(p.feld_verlauf(False, False))

    def test_adressen_ohne_laden(self):
        p, g, ende = self.starten()
        adressen = []
        p.on_adresse = lambda proc, url: adressen.append(url)
        w = g["fds"]["ONEHUMANITY_COG_KOPF_FD"]
        lang = WA + "#" + "k" * 1900                                            # länger als jede Zeile der Leiste
        os.write(w, b"adresse " + lang.encode("ascii") + b"\nvoll\n")
        os.write(w, b"adresse " + b"x" * 2100)                                  # zu lang: fällt ganz weg
        os.write(w, b"x" * 100 + b"\nadresse " + WB.encode("ascii") + b"#a b\n")
        os.write(w, b"adresse " + WB.encode("ascii") + b"#doc\nschliessen\n")
        os.close(w)
        self.warten_auf(2)
        for _ in range(200):
            if len(adressen) >= 2:
                break
            threading.Event().wait(0.01)
        self.assertEqual(adressen, [lang, WB + "#doc"])
        self.assertEqual(self.ereignisse, [("voll",), ("schliessen",)])         # an die Leiste geht keine
        ende.set()
        self.assertTrue(p.warten(5))

    def test_adressen_nur_mit_kern_und_nicht_beim_beenden(self):
        p, g, _ende = self.starten()
        w = g["fds"]["ONEHUMANITY_COG_KOPF_FD"]
        os.write(w, b"adresse " + WA.encode("ascii") + b"#1\nvoll\n")         # on_adresse fehlt: nichts
        self.warten_auf(1)
        p.on_adresse = mock.Mock(side_effect=[RuntimeError("kaputt"), None])
        with self.assertLogs("onehumanity_os.tiles", level="ERROR"):
            os.write(w, b"adresse " + WA.encode("ascii") + b"#2\nadresse " + WA.encode("ascii") + b"#3\n")
            for _ in range(200):
                if p.on_adresse.call_count == 2:
                    break
                threading.Event().wait(0.01)
        self.assertEqual(p.on_adresse.call_args[0][1], WA + "#3")
        p.stopping = True
        p._kopf_melden(b"adresse " + WA.encode("ascii") + b"#4")               # beim Beenden nichts mehr
        self.assertEqual(p.on_adresse.call_count, 2)

    def test_kern_fehler_beendet_leser_nicht(self):
        p, g, _ende = self.starten()
        p.on_kopf = mock.Mock(side_effect=[RuntimeError("kaputt"), None])
        w = g["fds"]["ONEHUMANITY_COG_KOPF_FD"]
        with self.assertLogs("onehumanity_os.tiles", level="ERROR"):
            os.write(w, b"voll\nschliessen\n")
            for _ in range(200):
                if p.on_kopf.call_count == 2:
                    break
                threading.Event().wait(0.01)
        self.assertEqual(p.on_kopf.call_args[0][1], ("schliessen",))


class KopfProc(NavProc):
    """Wie WebviewProcess mit unserem cog ab Patch 0018: Kopfleiste mit Meldungen und Befehlen."""

    def __init__(self, *args):
        NavProc.__init__(self, *args)
        self.kopf = None
        self.on_kopf = None
        self.on_adresse = None
        self.sprache = "de"
        self.bits = []
        self.gezeigt = 0

    def feld_verlauf(self, zurueck, vor):
        if not self.kopf or self.stopping:
            return False
        if not self.bits or self.bits[-1] != (zurueck, vor):
            self.bits.append((zurueck, vor))
        return True

    def kopf_zeigen(self):
        if not self.kopf or self.stopping:
            return False
        self.gezeigt += 1
        return True

    def melde(self, *ereignis):
        """Wie WebviewProcess._kopf_melden nach einer Zeile von cog."""
        self.on_kopf(self, ereignis)


class KopfBasis(KernBasis):
    def setUp(self):
        KernBasis.setUp(self)

        def make(key, url, bg, on_exit, on_url=None, **_kw):
            p = KopfProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p
        self.core.make_process = make
        self.core.kopf_cog = True                       # wie mit unserem cog ab +onehumanity18
        self.core.gap = 12
        self.ebene = FakeEbene()
        self.core.set_ebene(self.ebene)

    def proc(self, tid):
        return self.core.tiles[tid].proc

    def bild(self, ausgabe="OUT-1"):
        return self.ebene.bilder[-1]["ausgaben"][ausgabe]

    def slots(self):
        return {t["id"]: (o["name"], t["slot"]) for o in self.core.snapshot()["outputs"] for t in o["tiles"]}


class Kern(KopfBasis):
    def test_wer_welche_kopfleiste_bekommt(self):
        a = self.open(WA)
        self.assertIs(self.proc(a).kopf, True)                                  # Domain zeigt cog
        self.assertEqual(self.proc(a).on_kopf, self.core._on_kopf)
        r = self.core.open_tile(None, art="app", app="rechner2")["id"]
        self.assertEqual(self.proc(r).kopf, "Rechner2")                         # Name aus dem Manifest
        n = self.core.open_tile(None, art="notizen")["id"]
        self.assertEqual(self.proc(n).kopf, "Notizen")
        self.core.kopf_cog = False                                              # älteres cog: keine
        b = self.open(WB)
        self.assertIsNone(self.proc(b).kopf)
        self.assertIsNone(self.proc(b).on_kopf)

    def test_adressen_ohne_laden(self):
        doc = "https://a.example/presentation/#/2/presentation/edit/AbC/"
        a = self.open(WA)
        p = self.proc(a)
        self.assertEqual(p.on_adresse, self.core._on_url)
        v = self.core.version
        p.on_adresse(p, doc)
        self.assertEqual(self.core.tiles[a].current_url, doc)                   # mit dem #-Teil
        self.assertGreater(self.core.version, v)                                # zuletzt.json speichert sie
        p.on_adresse(p, "javascript:alert(1)")                                  # geprüft wie jede Navigation
        self.assertEqual(self.core.tiles[a].current_url, doc)
        r = self.core.open_tile(None, art="app", app="rechner2")["id"]
        self.assertEqual(self.proc(r).on_adresse, self.core._on_url)            # nur Adressen dieser App
        n = self.core.open_tile(None, art="notizen")["id"]
        self.assertIsNone(self.proc(n).on_adresse)
        t = self.core.tiles[a]
        t.art = "ansicht"                                                       # Ziele gehen an _on_ansicht_url
        self.core._proc_starten(t)
        self.assertIsNone(t.proc.on_adresse)
        self.core.kopf_cog = False                                              # älteres cog: keine Pipe
        b = self.open(WB)
        self.assertIsNone(self.proc(b).on_adresse)

    def test_name_auf_englisch(self):
        t = self.core.tiles[self.open(WA)]
        t.art = "store"
        t.proc.sprache = "en"
        self.assertEqual(self.core._kopf_name(t), "App Store")
        t.art = "unbekannt"
        self.assertEqual(self.core._kopf_name(t), "System")

    def test_schliessen(self):
        a = self.open(WA)
        b = self.open(WB)
        self.proc(a).melde("schliessen")
        self.assertNotIn(a, self.core.tiles)
        self.assertIn(b, self.core.tiles)

    def test_doppelklick_allein_und_zurueck(self):
        a = self.open(WA)
        self.open(WB)
        self.proc(a).melde("voll")
        self.assertEqual(self.core.focused_tile, a)
        self.assertEqual(self.core.layouts["OUT-1"], "full")
        self.proc(a).melde("voll")
        self.assertEqual(self.core.layouts["OUT-1"], "halves")

    def test_ziehen_tauscht(self):
        a = self.open(WA)
        b = self.open(WB)
        p = self.proc(a)
        p.melde("zug", "start")
        self.assertEqual(self.bild()["ziehen"], {"quelle": 0, "ziel": 0})
        p.melde("zug", "lage", 700, 10)                                         # über der rechten Kachel
        self.assertEqual(self.bild()["ziehen"], {"quelle": 0, "ziel": 1})
        p.melde("zug", "ende", 700, 10)
        self.assertEqual(self.slots(), {a: ("OUT-1", 1), b: ("OUT-1", 0)})
        self.assertEqual(self.core.focused_tile, a)
        self.assertNotIn("ziehen", self.bild())

    def test_ziehen_auf_den_zweiten_bildschirm(self):
        self.comp._outputs.append(OUT2)
        self.ebene.ausgaben_geaendert = lambda: None                            # die echte startet neu
        self.core.sync_outputs()
        self.map_all()
        a = self.open(WA)
        self.open(WB)
        p = self.proc(a)
        p.melde("zug", "start")
        p.melde("zug", "lage", 1500, 300)
        self.assertEqual(self.bild("OUT-2")["ziehen"], {"quelle": None, "ziel": 0})
        self.assertEqual(self.bild()["ziehen"], {"quelle": 0, "ziel": None})
        p.melde("zug", "ende", 1500, 300)
        self.assertEqual(self.slots()[a][0], "OUT-2")

    def test_abbruch_und_ohne_start(self):
        a = self.open(WA)
        b = self.open(WB)
        vorher = self.slots()
        p = self.proc(a)
        p.melde("zug", "start")
        p.melde("zug", "lage", 700, 10)
        p.melde("zug", "abbruch")
        self.assertNotIn("ziehen", self.bild())
        p.melde("zug", "ende", 700, 10)                                         # ohne Start: nichts
        self.assertEqual(self.slots(), vorher)
        p.melde("zug", "start")                                                  # Ziehen einer anderen Kachel
        self.proc(b).melde("zug", "ende", -600, 10)
        self.assertEqual(self.slots(), vorher)

    def test_ziehen_vergessen(self):
        a = self.open(WA)
        self.open(WB)
        vorher = self.slots()
        p = self.proc(a)
        p.melde("zug", "start")
        self.core._kopf_ziehen["bis"] = 0.0                                     # lange keine Meldung
        p.melde("zug", "ende", 700, 10)
        self.assertEqual(self.slots(), vorher)

    def test_gesperrt_nichts(self):
        a = self.open(WA)
        with self.core.lock:
            self.core.gesperrt = True
        self.proc(a).melde("schliessen")
        self.assertIn(a, self.core.tiles)

    def test_griffe_im_bild(self):
        a = self.open(WA)
        self.open(WB)
        self.assertEqual(self.bild()["koepfe"], [[12, 0, 622, 12], [646, 0, 622, 12]])
        self.core.set_layout(None, "quarters")
        self.core.set_layout(None, "halves")
        self.core.set_darstellung(gap=6)                                        # zu wenig Abstand: keine Griffe
        self.assertNotIn("koepfe", self.bild())
        self.core.set_darstellung(gap=12)
        self.assertEqual(len(self.bild()["koepfe"]), 2)
        self.core.aufteilung_anpassen()                                          # Griffe der Teilungen im Abstand
        self.assertNotIn("koepfe", self.bild())
        self.core.aufteilung_abbrechen()
        self.core.kopf_cog = False
        self.core.set_layout(None, "quarters")
        self.assertNotIn("koepfe", self.bild())
        del a

    def test_griffe_untere_reihe(self):
        self.core.set_layout(None, "quarters")
        for u in (WA, WB, "https://c.example/", "https://d.example/"):
            self.open(u)
        koepfe = self.bild()["koepfe"]
        self.assertEqual(len(koepfe), 4)
        unten = [k for k in koepfe if k[1] > 0]
        self.assertEqual(len(unten), 2)
        self.assertTrue(all(k[3] == 12 for k in koepfe))

    def test_keine_griffe_unter_der_suche(self):
        self.open(WA)
        self.open(WB)
        self.core.open_search()
        self.assertNotIn("koepfe", self.bild())
        self.core.close_search()
        self.assertIn("koepfe", self.bild())

    def test_verweilen_und_klick_auf_dem_griff(self):
        a = self.open(WA)
        b = self.open(WB)
        self.assertEqual(self.core.kopf_griff("OUT-1", 300, 5), {"id": a, "kopf": True})
        self.assertEqual((self.proc(a).gezeigt, self.proc(b).gezeigt), (1, 0))
        self.assertEqual(self.core.focused_tile, b)                              # Verweilen: kein Fokus
        self.assertEqual(self.core.kopf_griff("OUT-1", 300, 5, klick=True)["id"], a)
        self.assertEqual(self.core.focused_tile, a)
        self.assertEqual(self.core.kopf_griff("OUT-1", 300, 400)["id"], None)    # mitten in der Kachel
        self.assertEqual(self.core.kopf_griff("OUT-1", 640, 5)["id"], None)      # zwischen den Kacheln

    def test_pfeile_fuer_den_verlauf_im_feld(self):
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        a = self.open(WA)
        self.assertEqual(self.proc(a).bits, [(False, False)])
        r = self.core.open_tile(WB, ersetze=self.core.tiles[a])                  # die Suche ersetzt die Kachel
        self.map_all()
        self.assertEqual(self.proc(r["id"]).bits[-1], (True, False))


class Dienst(unittest.TestCase):
    def test_meldung_kopf_geprueft(self):
        core = mock.Mock()
        core.kopf_griff.return_value = {"id": "t1", "kopf": True}
        d = EbeneDienst(core, mock.Mock(), {}, "/")
        d._kopf({"ausgabe": "OUT-1", "x": 10, "y": 3})
        d._kopf({"ausgabe": "OUT-1", "x": 10, "y": 3, "klick": True})
        for falsch in ({"ausgabe": 1, "x": 1, "y": 1}, {"ausgabe": "A", "x": 1.5, "y": 1},
                       {"ausgabe": "A", "x": True, "y": 1}, {"ausgabe": "A", "x": 1, "y": 1, "klick": "ja"}):
            d._kopf(falsch)
        self.assertEqual(core.kopf_griff.call_args_list,
                         [mock.call("OUT-1", 10, 3, klick=False), mock.call("OUT-1", 10, 3, klick=True)])


if __name__ == "__main__":
    unittest.main()
