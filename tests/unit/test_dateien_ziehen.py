"""Dateien: eine Datei auf einen Ordner ziehen (7.12., PLAN 3l). Die Seite zieht selbst mit Zeiger-Ereignissen (WPE
kennt kein Ziehen und Ablegen von HTML); sie nutzt nur Befehle, die die Rolle "dateien" schon hat. Der Ablauf selbst
ist im VM-Test geprüft (tests/vm/test_dateien_ziehen.py); hier die Regeln im Quelltext."""
import os
import re
import unittest

from onehumanity_os import server

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")


def lesen(name):
    with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
        return f.read()


class Ziehen(unittest.TestCase):
    def setUp(self):
        self.js = lesen("dateien.js")
        self.teil = self.js.split("// --- Ziehen auf einen Ordner", 1)[1].split("// --- Daten: Long-Poll", 1)[0]

    def test_nur_befehle_der_rolle(self):
        befehle = set(re.findall(r'befehl\("([a-z_.]+)"', self.teil))
        # dazu aus der Kachel hinaus (Vorschlag 5, test_ablegen.py)
        self.assertEqual(befehle, {"datei.verschieben", "datei.loeschen", "datei.ziehen", "datei.ablegen"})
        self.assertLessEqual(befehle, server.DATEIEN_BEFEHLE)

    def test_klick_bleibt_klick(self):
        # erst ab einem Weg wird aus dem Druck ein Zug; nur die linke Taste, keine Berührung (die scrollt)
        self.assertRegex(self.teil, r"const ZUG_AB_PX = [4-9];")
        self.assertIn('e.button !== 0 || e.pointerType === "touch"', self.teil)
        # Dateien im Papierkorb lassen sich nicht ziehen (Wiederherstellen hat einen eigenen Knopf)
        self.assertIn('if (ordner !== KORB) li.addEventListener("pointerdown"', self.js)

    def test_ziele(self):
        # der Papierkorb über eine eigene Kennzeichnung (ein Ordner darf "papierkorb" heißen); nie der eigene Ordner
        self.assertIn('if (wert === KORB) li.dataset.korb = "1";', self.js)
        self.assertIn("li.dataset.ordner === zug.d.ordner", self.teil)

    def test_cog_meldet_keine_gedrueckte_taste(self):
        # cog setzt bei Bewegungen keine Tasten (buttons == 0): darauf darf der Zug nicht achten
        self.assertNotIn("e.buttons", self.teil.split("document.addEventListener(\"pointermove\"", 1)[1]
                         .split("});", 1)[0].replace("Nicht e.buttons prüfen", ""))
        for ende in ('"pointerup"', '"pointercancel", zugEnde', '"blur", zugEnde', 'e.key === "Escape"'):
            self.assertIn(ende, self.teil)

    def test_waehrend_des_zugs_nicht_neu_zeichnen(self):
        self.assertIn("if (zug && zug.geist) { nachZug = true; return; }", self.js)

    def test_zeilen_ohne_textauswahl(self):
        css = lesen("dateien.css")
        self.assertIn("#liste li { -webkit-user-select: none; user-select: none; }", css)
        self.assertIn("pointer-events: none", css.split(".geist {", 1)[1].split("}", 1)[0])


if __name__ == "__main__":
    unittest.main()
