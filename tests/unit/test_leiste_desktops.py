"""Leiste (7.12., PLAN 3l): Mit vielen Desktops lief sie über den Bildschirm hinaus (16 Desktops: Aufteilungen, „+“
und Uhr übereinander, Ein/Aus weg). Jetzt bis 5 Desktops Symbol und Nummer, bis 9 nur die Nummer, darüber blättert
sie (‹ 4 / 16 ›). Der Knopf Anpassen steht immer da; ohne Teilung ist er blass und tut nichts."""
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
        voll, kompakt = map(int, re.search(r"const DESKTOPS_VOLL = (\d+), DESKTOPS_KOMPAKT = (\d+);", js).groups())
        self.assertLess(voll, kompakt)
        self.assertLess(kompakt, MAX_TILES)               # so viele Desktops kann es geben (eine Kachel je Desktop)
        self.assertIn('"seite.zurueck"', js)
        self.assertIn('"seite.weiter"', js)
        css = lesen("shell.css")
        for regel in (".desktops.kompakt .desk", ".desk.pfeil", ".desk-stand"):
            self.assertIn(regel, css)


class Anpassen(unittest.TestCase):
    def test_immer_da_ohne_teilung_blass(self):
        js = lesen("shell.js")
        self.assertIn('knopf.hidden = !o;', js)
        self.assertIn('knopf.setAttribute("aria-disabled", String(!moeglich));', js)
        self.assertIn('if ($("anpassen").getAttribute("aria-disabled") === "true") return;', js)
        self.assertIn('button[aria-disabled="true"]', lesen("shell.css"))


if __name__ == "__main__":
    unittest.main()
