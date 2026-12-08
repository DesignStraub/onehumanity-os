"""shell/neuladen.js (Befund vom 8.12.): Nach F5 oder Strg+R lud cog eine Seite des Daemons ohne Fragment neu; ohne
Token lehnte der Daemon jede Abfrage ab, dem Sperrbildschirm fehlte das Passwortfeld. Das Skript merkt sich das
Fragment im sessionStorage und setzt es nach dem Neuladen wieder ein. Hier: ausgeliefert, in jeder Seite als erstes
Skript, und es tut nur das. Das Verhalten in cog prüft tests/vm/test_neuladen.py."""
import glob
import os
import re
import unittest

from onehumanity_os.server import CSP, STATIC

SHELL_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "shell")


def lesen(name):
    with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
        return f.read()


class NeuLaden(unittest.TestCase):
    def test_ausgeliefert(self):
        self.assertEqual(STATIC["/neuladen.js"], ("neuladen.js", "text/javascript; charset=utf-8"))
        self.assertIn("script-src 'self'", CSP)

    def test_in_jeder_seite_zuerst(self):
        seiten = sorted(glob.glob(os.path.join(SHELL_DIR, "*.html")))
        self.assertGreaterEqual(len(seiten), 13)
        for pfad in seiten:
            html = lesen(os.path.basename(pfad))
            skripte = re.findall(r'<script src="/([a-z]+)\.js" defer></script>', html)
            # vor allen anderen (auch texte.js liest das Fragment: sprache) und wie sie mit defer, also in dieser Folge
            self.assertEqual(skripte[0], "neuladen", pfad)
            self.assertEqual(html.count("<script"), len(skripte), pfad)
            # eine Seite, die der Daemon ausliefert
            self.assertTrue([k for k, v in STATIC.items() if v[0] == os.path.basename(pfad)], pfad)

    def test_tut_nur_das(self):
        js = lesen("neuladen.js")
        self.assertIn('sessionStorage.setItem(SCHLUESSEL, location.hash)', js)
        self.assertIn('history.replaceState(history.state, "", location.pathname + location.search + f)', js)
        # nur ein gemerktes Fragment, kein anderer Ort; keine Abfragen, nichts in die Seite
        for verboten in ("localStorage", "fetch(", "XMLHttpRequest", "innerHTML", "document.write", "eval(",
                         "cookie"):
            self.assertNotIn(verboten, js, verboten)


if __name__ == "__main__":
    unittest.main()
