"""Tipps der Leiste (7.12., PLAN 3l): cog zeigt keine Tooltips (title). Ruht der Zeiger auf einem Element der Leiste,
stehen seine Bedeutung und sein Tastenkürzel im Suchfeld (shell.js, tipp()). Geprüft: alle Texte der Leiste in beiden
Sprachen, jeder benutzte Schlüssel vorhanden, jedes genannte Kürzel belegt (mit dem passenden Befehl)."""
import os
import re
import unittest

from onehumanity_os.__main__ import bindings

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")

# Tipp -> Befehl, den sein Kürzel auslöst
BEFEHL = {
    "tipp.fenster": "suche.neues_fenster",
    "tipp.anpassen": "aufteilung.anpassen",
    "tipp.merken": "favorit.hinzufuegen",
    "tipp.favorit": "favorit.oeffnen",
    "tipp.einstellungen": "einstellungen.oeffnen",
    "tipp.desktop": "seite.weiter",
    "tipp.layout": "layout.setzen",
}


def lesen(name):
    with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
        return f.read()


def texte():
    """(shell.js, {Schlüssel: Text} Deutsch, {Schlüssel: Text} Englisch)"""
    js = lesen("shell.js")
    teil = js.split("window.Texte.dazu({", 1)[1].split("\n  });", 1)[0]
    de, en = teil.split("\n  }, {", 1)
    muster = re.compile(r'^\s+"([a-z_0-9]+\.[a-z_0-9.]+)": "((?:[^"\\]|\\.)*)"', re.M)
    return js, dict(muster.findall(de)), dict(muster.findall(en))


def kuerzel(text):
    """"Favorit {n} · Super+Shift+{n}" -> "Mod4+Shift+1" (Schreibweise von bindings()); None ohne Kürzel."""
    m = re.search(r"Super\+[A-Za-z{}+]+", text)
    if not m:
        return None
    teile = []
    for t in m.group(0).split("+"):
        t = {"Super": "Mod4", "Strg": "Ctrl", "{n}": "1"}.get(t, t)
        teile.append(t.lower() if len(t) == 1 else t)
    return "+".join(teile)


class Texte(unittest.TestCase):
    def test_alle_texte_der_leiste_in_beiden_sprachen(self):
        _js, de, en = texte()
        self.assertGreater(len(de), 50)
        self.assertEqual(sorted(set(de) - set(en)), [])
        self.assertEqual(sorted(set(en) - set(de)), [])

    def test_tipps_kurz_und_vorhanden(self):
        js, de, en = texte()
        tipps = {k for k in de if k.startswith("tipp.")}
        self.assertLessEqual(set(BEFEHL), tipps)
        for k in tipps:
            for text in (de[k], en[k]):
                # Platzhalter eingesetzt passt das in das Suchfeld (200 px); länger: "…" am Ende
                self.assertLessEqual(len(text.replace("{n}", "1").replace("{nr}", "1")), 30, text)
        benutzt = set(re.findall(r'"(tipp\.[a-z_]+)"(?!:)', js))
        benutzt |= set(re.findall(r'data-t-tipp="(tipp\.[a-z_]+)"', lesen("index.html")))
        self.assertLessEqual(benutzt, tipps)
        self.assertEqual(tipps - benutzt, set())                  # kein Text ohne Element

    def test_kuerzel_belegt_mit_dem_passenden_befehl(self):
        _js, de, en = texte()
        belegt = dict(bindings())
        for k, befehl in BEFEHL.items():
            taste = kuerzel(de[k])
            self.assertIsNotNone(taste, de[k])
            self.assertEqual(kuerzel(en[k]), taste, (de[k], en[k]))   # Englisch: dasselbe Kürzel (Ctrl statt Strg)
            self.assertIn(taste, belegt, de[k])
            self.assertEqual(belegt[taste][1], befehl, (de[k], belegt[taste]))

    def test_kuerzel_lesen(self):
        self.assertEqual(kuerzel("Neues Fenster · Super+N"), "Mod4+n")
        self.assertEqual(kuerzel("{layout} · Super+Strg+{n}"), "Mod4+Ctrl+1")
        self.assertEqual(kuerzel("Desktop {nr} · Super+Tab"), "Mod4+Tab")
        self.assertIsNone(kuerzel("Sperren, Neustart, Aus"))


class Quelltext(unittest.TestCase):
    def test_tipp_im_suchfeld_ohne_eigenes_fenster(self):
        js = lesen("shell.js")
        css = lesen("shell.css")
        self.assertIn('$("suche").classList.toggle("tipp", !!text)', js)
        self.assertIn(".suche.tipp .adresse", css)
        # nie über dem Suchfeld selbst, den Meldungen und dem Hinweis (deren title ist ihr Text)
        self.assertIn('e.closest("#suche, #msg, #hinweis")', js)
        # cog meldet nicht, wenn der Zeiger die Leiste verlässt: ruht er, gehen Hover und Tipp von selbst
        self.assertRegex(js, r"TIPP_NACH_MS = \d+;")
        self.assertRegex(js, r"ZEIGER_RUHE_MS = \d+;")
        self.assertIn("zeigerRuhe = setTimeout(hoverRuhe, ZEIGER_RUHE_MS)", js)
        self.assertIn("if (!tippFokus) tippWeg();", js)


if __name__ == "__main__":
    unittest.main()
