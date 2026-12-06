"""Einstellungs-Seite (shell/einstellungen.*): Bereiche, Stichworte und Texte passen zusammen (seit Updater U5c)."""
import os
import re
import unittest

from onehumanity_os.einstellungen import BEREICHE

SHELL = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")


def lies(name):
    with open(os.path.join(SHELL, name), encoding="utf-8") as f:
        return f.read()


class Seite(unittest.TestCase):
    def setUp(self):
        self.html, self.js = lies("einstellungen.html"), lies("einstellungen.js")

    def test_bereiche_in_leiste_und_inhalt(self):
        leiste = re.findall(r'<button type="button" data-bereich="([a-z]+)">', self.html)
        inhalt = re.findall(r'<section class="bereich" id="b-([a-z]+)" data-bereich="\1"', self.html)
        self.assertEqual(leiste, list(BEREICHE))
        self.assertEqual(inhalt, list(BEREICHE))

    def test_stichworte_fuer_jeden_bereich(self):
        block = self.js.split("const STICHWORTE = {", 1)[1].split("};", 1)[0]
        self.assertEqual(re.findall(r"^ {4}([a-z]+):", block, re.M), list(BEREICHE))

    def test_texte_deutsch_und_englisch(self):
        teile = self.js.split("window.Texte.dazu({", 1)[1].split("\n  });", 1)[0].split("\n  }, {", 1)
        self.assertEqual(len(teile), 2)
        de, en = (set(re.findall(r'"([a-z_]+(?:\.[^"\s]+)+)":', t)) for t in teile)
        benutzt = set(re.findall(r'data-t(?:-label|-placeholder)?="([^"]+)"', self.html))
        benutzt |= {k for k in re.findall(r'T\("([a-z_]+\.[a-z_.]+)"', self.js) if not k.endswith(".")}
        benutzt |= {"updates.k.stabil", "updates.k.vorschau"}          # zusammengesetzt: "updates.k." + kanal
        neu = sorted(k for k in benutzt if k.startswith(("updates.", "bereich.")))
        self.assertIn("updates.v.geladen", neu)
        for k in neu:
            self.assertIn(k, de, k)
            self.assertIn(k, en, k)

    def test_updates_nur_als_text(self):
        teil = self.js.split("// --- Updates (Updater U5c)", 1)[1].split("// --- Ganze Seite", 1)[0]
        self.assertNotIn("innerHTML", teil)
        self.assertIn('befehl("update.pruefen", { hintergrund: "ja" })', teil)


if __name__ == "__main__":
    unittest.main()
