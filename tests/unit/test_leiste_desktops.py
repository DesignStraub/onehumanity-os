"""Leiste (7.12., PLAN 3l): Mit vielen Desktops lief sie über den Bildschirm hinaus (16 Desktops: Aufteilungen, „+“
und Uhr übereinander, Ein/Aus weg). Jetzt nur Nummern in runden Marken (mit dem Symbol ihres Layouts sahen sie aus wie
die Aufteilungen), bis 9 alle, darüber blättert sie (‹ 4 / 16 ›); auf schmalen Bildschirmen (eng-4) schon ab 4.
Schmale Bildschirme: Stufe für Stufe kleiner, bis die Leiste passt. Der Knopf Anpassen steht immer da; ohne Teilung
ist er blass und tut nichts."""
import os
import re
import unittest

from onehumanity_os.core import MAX_TILES

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")


def lesen(name):
    with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
        return f.read()


class Desktops(unittest.TestCase):
    def test_stufen(self):
        js = lesen("shell.js")
        kompakt, eng = map(int, re.search(r"const DESKTOPS_KOMPAKT = (\d+), DESKTOPS_ENG = (\d+);", js).groups())
        self.assertLess(eng, kompakt)
        self.assertLess(kompakt, MAX_TILES)               # so viele Desktops kann es geben (eine Kachel je Desktop)
        self.assertIn('"seite.zurueck"', js)
        self.assertIn('"seite.weiter"', js)
        css = lesen("shell.css")
        for regel in (".desktops .bl { display: none; }", ".desktops.viele .bl, body.eng-4 .desktops.etliche .bl",
                      "body.eng-4 .desktops.etliche .nummer { display: none; }", ".desk.pfeil", ".desk-stand"):
            self.assertIn(regel, css)
        # keine Layout-Symbole mehr in den Desktops
        self.assertNotIn(".desk .ikon", css)

    def test_schmal_stufen(self):
        js = lesen("shell.js")
        css = lesen("shell.css")
        stufen = re.findall(r'"(eng-\d)"', re.search(r"const ENG = \[([^\]]*)\];", js).group(1))
        self.assertEqual(stufen, ["eng-%d" % i for i in range(1, 7)])
        for s in stufen:
            self.assertIn("body.%s " % s, css)                # jede Stufe macht etwas
        self.assertIn("body.messen #dock { width: max-content !important; max-width: none !important; }", css)
        # die aktive Aufteilung bleibt, ein Klick zeigt alle; Anpassen bleibt, solange es läuft
        self.assertIn('body.eng-3 #layouts > button[aria-pressed="false"] { display: none; }', css)
        self.assertIn('body.eng-5 #anpassen:not([aria-pressed="true"]) { display: none; }', css)
        self.assertIn("layoutWahl(!layoutWahlOffen);", js)


class Anpassen(unittest.TestCase):
    def test_immer_da_ohne_teilung_blass(self):
        js = lesen("shell.js")
        self.assertIn('knopf.hidden = !o;', js)
        self.assertIn('knopf.setAttribute("aria-disabled", String(!moeglich));', js)
        self.assertIn('if ($("anpassen").getAttribute("aria-disabled") === "true") return;', js)
        self.assertIn('button[aria-disabled="true"]', lesen("shell.css"))


if __name__ == "__main__":
    unittest.main()
