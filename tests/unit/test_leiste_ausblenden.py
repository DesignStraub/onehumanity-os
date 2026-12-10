"""Leiste mit Raum für Tipps und Ausblenden (7.12., PLAN 3l; cog-Patch 0009, Paket ab +onehumanity9).

Mit unserem cog ab Patch 0009 ist die Leiste als Ebene höher als sie selbst (Raum für die Tipp-Blase, durchsichtig, lässt
Klicks durch) und kann über die Fenster kommen, ohne die Tastatur zu holen. Mit der Einstellung „ausblenden“ haben die
Kacheln die ganze Höhe; die Leiste liegt über ihnen und nimmt verborgen nur in einem Streifen am unteren Rand den
Zeiger an. Ihre Seite entscheidet, wann sie kommt und geht (leiste.zeigen, leiste.verbergen). Gesperrt liegt sie immer
unter den Fenstern, also unter der Sperr-Seite. Geprüft wird, was der Kern an cog schickt (Ebene o/u, Eingabe z/v)."""
import os
import re
import types
import unittest
from unittest import mock

from onehumanity_os import commands, tiles
from onehumanity_os import leiste as L
from onehumanity_os.core import BAR_HEIGHT, LEISTE_STREIFEN, TIPP_RAUM
from tests.unit.test_leiste_ebene import Ebene, _mit_ebene


def _mit_plus(cls):
    """Wie _mit_ebene, dazu cog ab Patch 0009 (wie __main__ mit +onehumanity9)."""
    orig = cls.setUp

    def setUp(self):
        from onehumanity_os import core as core_mod
        echt = core_mod.Core.sync_outputs

        def sync(c):
            c.leiste_ebene = True
            c.leiste_plus = True
            return echt(c)
        with mock.patch.object(core_mod.Core, "sync_outputs", sync):
            orig(self)
    cls.setUp = setUp
    return cls


class Lage(unittest.TestCase):
    def test_tabelle(self):
        # (ausblenden, sichtbar, tipp, verdeckt) -> (Ebene, Eingabe)
        self.assertEqual(L.cog_lage(False, True, False, False), (b"u", b"z"))     # angeheftet: unter den Fenstern
        self.assertEqual(L.cog_lage(False, False, False, False), (b"u", b"z"))    # (sichtbar zählt nur ausgeblendet)
        self.assertEqual(L.cog_lage(False, True, True, False), (b"o", b"z"))      # Tipp: darüber, Klicks wie immer
        self.assertEqual(L.cog_lage(True, True, False, False), (b"o", b"z"))      # ausgeblendet, gerade da
        self.assertEqual(L.cog_lage(True, False, False, False), (b"o", b"v"))     # verborgen: nur der Streifen
        self.assertEqual(L.cog_lage(True, False, True, False), (b"o", b"v"))
        for a in (False, True):
            for s in (False, True):
                for t in (False, True):
                    self.assertEqual(L.cog_lage(a, s, t, True), (b"u", b"z"), (a, s, t))   # verdeckt: immer darunter

    def test_ab_stufe_9(self):
        from onehumanity_os.selbsttest import cog_stufe
        self.assertGreater(tiles.LEISTE_PLUS_AB, tiles.LEISTE_EBENE_AB)
        self.assertFalse(cog_stufe("0.18.5-1+onehumanity8") >= tiles.LEISTE_PLUS_AB)
        self.assertTrue(cog_stufe("0.18.5-1+onehumanity9") >= tiles.LEISTE_PLUS_AB)
        self.assertFalse(cog_stufe("0.18.5-1") >= tiles.LEISTE_PLUS_AB)

    def test_raum_und_streifen(self):
        self.assertGreaterEqual(TIPP_RAUM, 28 + 8)          # Blase (28 px) mit Abstand zum Knopf
        self.assertTrue(1 <= LEISTE_STREIFEN <= 4)          # schmal: nimmt den Kacheln unten kaum etwas


@_mit_plus
class Start(Ebene):
    def test_mit_raum_durchsichtig(self):
        p = self.leiste()
        self.assertEqual(p.startgroesse, (1280, BAR_HEIGHT + TIPP_RAUM))
        self.assertEqual(p.leiste_eingabe, "%d,%d" % (BAR_HEIGHT, LEISTE_STREIFEN))
        self.assertEqual(p.bg, "#00000000")
        self.assertEqual(p.gesendet, [b"uz"])                # angeheftet: unter den Fenstern, Klicks auf die Leiste
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual((o["leiste_plus"], o["leiste_aus"], o["leiste_sichtbar"]), (True, False, True))

    def test_tipp(self):
        p = self.leiste()
        self.assertEqual(self.core.leiste_tipp(True, "OUT-1"), {"ausgabe": "OUT-1", "tipp": True})
        self.core.leiste_tipp(True, "OUT-1")                 # zweimal: nichts Neues an cog
        self.core.leiste_tipp(False, "OUT-1")
        self.assertEqual(p.gesendet, [b"uz", b"oz", b"uz"])

    def test_neu_gestartet_lage_neu(self):
        p = self.leiste()
        self.core.leiste_tipp(True, "OUT-1")
        p.proc = types.SimpleNamespace(returncode=-11)
        p.on_exit(p)                                          # cog beendet: neues cog, Lage neu senden
        q = self.leiste()
        self.assertIsNot(q, p)
        self.assertEqual(q.gesendet, [b"uz"])


@_mit_plus
class Ausblenden(Ebene):
    def setUp(self):
        Ebene.setUp(self)
        self.core.sperre_url = lambda: "http://127.0.0.1:7777/sperre#token=y"

    def an(self):
        self.core.leiste_ausblenden_setzen(True)
        return self.leiste()

    def test_ganze_hoehe(self):
        a = self.open("https://a.example/")
        self.assertEqual(self.rect(a)[3], 800 - BAR_HEIGHT)
        p = self.an()
        self.assertEqual(self.rect(a)[3], 800)
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual((o["leiste_aus"], o["leiste_sichtbar"]), (True, True))   # die Seite verbirgt sie
        self.assertEqual(p.gesendet[-1], b"oz")
        self.core.leiste_ausblenden_setzen(False)
        self.assertEqual(self.rect(a)[3], 800 - BAR_HEIGHT)
        self.assertEqual(p.gesendet[-1], b"uz")
        self.assertFalse(self.core.snapshot()["outputs"][0]["leiste_aus"])

    def test_zeigen_und_verbergen(self):
        p = self.an()
        v = self.core.version
        self.assertEqual(self.core.leiste_zeigen("OUT-1", False), {"ausgabe": "OUT-1", "sichtbar": False})
        self.assertGreater(self.core.version, v)
        self.assertEqual(p.gesendet[-1], b"ov")
        self.assertFalse(self.core.snapshot()["outputs"][0]["leiste_sichtbar"])
        n = len(p.gesendet)
        self.core.leiste_zeigen("OUT-1", False)
        self.assertEqual(len(p.gesendet), n)                 # schon verborgen
        self.assertEqual(self.core.leiste_zeigen("OUT-1", True), {"ausgabe": "OUT-1", "sichtbar": True})
        self.assertEqual(p.gesendet[-1], b"oz")

    def test_angeheftet_aendert_zeigen_nichts(self):
        p = self.leiste()
        self.assertEqual(self.core.leiste_zeigen("OUT-1", False), {"ausgabe": "OUT-1", "sichtbar": True})
        self.assertEqual(p.gesendet, [b"uz"])

    def test_tipp_ausgeblendet_nichts_neues(self):
        p = self.an()
        n = len(p.gesendet)
        self.core.leiste_tipp(True, "OUT-1")
        self.assertEqual(len(p.gesendet), n)                 # liegt schon über den Fenstern

    def test_tastatur_holt_und_verbirgt(self):
        p = self.an()
        self.core.leiste_zeigen("OUT-1", False)
        self.core.focus_shell("OUT-1")                        # Super+Enter
        self.assertEqual(p.befehle, [True])
        self.assertEqual(p.gesendet[-1], b"oz")
        self.assertTrue(self.core.snapshot()["outputs"][0]["leiste_sichtbar"])
        self.core.leiste_fokus_ende()                         # Esc
        self.assertEqual(p.befehle, [True, False])
        self.assertEqual(p.gesendet[-1], b"ov")
        self.assertFalse(self.core.snapshot()["outputs"][0]["leiste_sichtbar"])

    def test_tastatur_angeheftet_ohne_lage(self):
        p = self.leiste()
        self.core.focus_shell("OUT-1")
        self.core.leiste_fokus_ende()
        self.assertEqual(p.befehle, [True, False])
        self.assertEqual(p.gesendet, [b"uz"])                # Ebene macht cog selbst (1/2)

    def test_gesperrt_unter_der_sperre(self):
        a = self.open("https://a.example/")
        p = self.an()
        self.core.sperren()
        self.assertEqual(p.gesendet[-1], b"uz")              # unter allen Fenstern, also unter der Sperr-Seite
        self.core.leiste_zeigen("OUT-1", True)
        self.core.leiste_tipp(True, "OUT-1")
        self.assertEqual(p.gesendet[-1], b"uz")
        self.core.entsperren()
        self.assertEqual(p.gesendet[-1], b"oz")
        self.assertEqual(self.rect(a)[3], 800)

    def test_entsperrt_ohne_kachel_mit_tastatur(self):
        p = self.an()
        self.core.leiste_zeigen("OUT-1", False)
        self.core.sperren()
        self.core.entsperren()                                # ohne Kachel: die Leiste holt die Tastatur
        self.assertEqual(p.befehle[-1], True)
        self.assertEqual(p.gesendet[-1], b"oz")
        self.core.leiste_fokus_ende()
        self.assertEqual(p.gesendet[-1], b"ov")

    def test_befehle(self):
        p = self.an()
        reg = commands.build(self.core, None, None)
        self.assertEqual(reg.call("leiste.verbergen", {})["ergebnis"], {"ausgabe": "OUT-1", "sichtbar": False})
        self.assertEqual(reg.call("leiste.zeigen", {"ausgabe": "OUT-1"})["ergebnis"]["sichtbar"], True)
        self.assertEqual(reg.call("leiste.tipp", {"an": "an"})["ergebnis"]["tipp"], True)
        self.assertEqual(p.gesendet[-2:], [b"ov", b"oz"])


@_mit_ebene
class OhnePatch9(Ebene):
    """cog +onehumanity8: Leiste als Ebene, aber ohne Raum und ohne Ausblenden."""

    def test_bleibt_stehen(self):
        a = self.open("https://a.example/")
        p = self.leiste()
        self.assertEqual(p.startgroesse, (1280, BAR_HEIGHT))
        self.assertIsNone(getattr(p, "leiste_eingabe", None))
        self.core.leiste_ausblenden_setzen(True)
        self.assertEqual(self.rect(a)[3], 800 - BAR_HEIGHT)
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual((o["leiste_plus"], o["leiste_aus"], o["leiste_sichtbar"]), (False, False, True))
        self.core.leiste_tipp(True, "OUT-1")
        self.core.leiste_zeigen("OUT-1", False)
        self.assertEqual(p.gesendet, [])


SHELL_JS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell", "shell.js")


def _funktion(js, kopf):
    """Rumpf einer Funktion der Seite (bis zur schließenden Klammer auf ihrer Einrückung)."""
    i = js.index(kopf)
    return js[i:js.index("\n  }\n", i)]


class Seite(unittest.TestCase):
    """Die Seite der Leiste (shell/shell.js) entscheidet, wann sie kommt und geht. Das Verhalten prüft der VM-Test
    tests/vm/test_ausblenden.py; hier nur Zeiten und Regeln, die leicht verloren gehen."""

    @classmethod
    def setUpClass(cls):
        with open(SHELL_JS, encoding="utf-8") as f:
            cls.js = f.read()

    def test_zeiten(self):
        m = re.search(r"const ZEIGEN_NACH_MS = (\d+), VERBERGEN_NACH_MS = (\d+), ZEIGEN_SPIEL = (\d+);", self.js)
        self.assertIsNotNone(m)
        zeigen, verbergen, spiel = (int(x) for x in m.groups())
        self.assertTrue(400 <= zeigen <= 1000, zeigen)      # Ruhen am Rand, nicht Vorbeifahren; nicht zu träge
        self.assertTrue(500 <= verbergen <= 2000, verbergen)
        self.assertTrue(8 <= spiel <= 48, spiel)            # Zittern zählt nicht, am Rand entlangfahren schon

    def test_nur_fokus_von_der_tastatur_haelt(self):
        # Nach einem Mausklick hat der Knopf auch den Fokus; der darf die Leiste nicht halten (7.12., VM)
        self.assertIn("tastaturFokus(a)", _funktion(self.js, "function festhalten()"))
        self.assertIn(":focus-visible", _funktion(self.js, "function tastaturFokus("))

    def test_verbergen_gibt_die_tastatur_zurueck(self):
        f = _funktion(self.js, "function verbergenBald()")
        self.assertIn("document.hasFocus()", f)
        self.assertIn('befehl("leiste.fokus_ende")', f)
        self.assertLess(f.index('befehl("leiste.fokus_ende")'), f.index("zeigenWunsch(false)"))

    def test_umbau_haengt_nur_um_was_sich_aendert(self):
        # Kommt das Element unter dem Zeiger aus dem DOM, meldet WebKit das Verlassen nicht mehr (7.12., VM): Die
        # Orte werden nur neu befüllt, wenn sich ihre Elemente ändern.
        f = _funktion(self.js, "function kinderSetzen(")
        self.assertIn("return;", f)
        self.assertLess(f.index("return;"), f.index("replaceChildren"))
        for ort in ("z-links", "z-mitte", "z-rechts"):
            self.assertIn('kinderSetzen($("%s"), ' % ort, self.js)
            self.assertNotIn('$("%s").replaceChildren(' % ort, self.js)

    def test_rueckfall_ueber_hover(self):
        # Neu gezeichnete Knöpfe (Aufteilungen, Desktops) gibt es trotzdem: Die Seite sieht an :hover nach, solange der
        # Zeiger in der Leiste sein soll, und behandelt ein fehlendes :hover wie mouseleave.
        m = re.search(r"const ZEIGER_PRUEFEN_MS = (\d+);", self.js)
        self.assertIsNotNone(m)
        self.assertTrue(300 <= int(m.group(1)) <= 2000, m.group(1))
        f = _funktion(self.js, "function zeigerPruefen()")
        self.assertIn('document.documentElement.matches(":hover")', f)
        self.assertIn("zeigerVerlassen()", f)
        # mouseleave nur nach außen (cog-Patch 0004); WebKits eigenes nach einem Klick liegt innerhalb (3q)
        self.assertIn("if (draussen(e)) zeigerVerlassen();", self.js)


if __name__ == "__main__":
    unittest.main()
