"""Tipps der Leiste (7.12., PLAN 3l): cog zeigt keine Tooltips (title). Ruht der Zeiger auf einem Element der Leiste,
stehen seine Bedeutung und sein Tastenkürzel in einer Blase darüber (shell.js, tipp(); bis 7.12. mittags im Suchfeld).
Geprüft: alle Texte der Leiste in beiden Sprachen, jeder benutzte Schlüssel vorhanden, jeder Tipp passt in die Blase
(Breite aus gemessenen Zeichen), jedes genannte Kürzel belegt (mit dem passenden Befehl)."""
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

# Texte, die ohne eigenen tipp.*-Schlüssel als Tipp erscheinen (Gerätestatus, Blättern der Desktops)
TIPP_AUCH = ("geraet.lan", "geraet.bt_aus", "geraet.bt_an", "geraet.ton", "geraet.stumm", "geraet.akku",
             "geraet.akku_laedt", "geraet.akku_voll", "leiste.desktop_zurueck", "leiste.desktop_weiter")

# Breite je Zeichen in px: Inter Variable (fonts-inter-variable), 13 px, Gewicht 500 wie in der Leiste, gemessen am
# 7.12. in der VM mit WebKit (Zeichen zwischen zwei "x", ohne die "x"). Die Summe lag bei 132 gemessenen Texten
# höchstens 3,9 px unter der echten Breite (Kerning) und 0,4 px darüber: daher 4 px Rand zur Breite der Blase. Die
# Blase hat eine kleinere Schrift: die Breiten skaliert (feld()).
BREITE = {
    " ": 3.45, "!": 3.95, "\"": 6.42, "#": 8.30, "$": 8.39, "%": 12.91, "&": 8.48, "'": 4.06, "(": 4.78, ")": 4.78,
    "*": 6.77, "+": 8.09, ",": 3.94, "-": 5.72, ".": 3.94, "/": 4.80, "0": 8.39, "1": 5.39, "2": 8.00, "3": 8.14,
    "4": 8.53, "5": 7.83, "6": 8.19, "7": 7.42, "8": 8.17, "9": 8.19, ":": 3.94, ";": 4.09, "<": 8.67, "=": 7.80,
    ">": 8.67, "?": 6.84, "@": 12.77, "A": 9.20, "B": 8.53, "C": 9.53, "D": 9.38, "E": 7.83, "F": 7.66, "G": 9.72,
    "H": 9.67, "I": 3.53, "J": 7.47, "K": 8.94, "L": 7.34, "M": 11.86, "N": 9.83, "O": 9.95, "P": 8.33, "Q": 9.98,
    "R": 8.42, "S": 8.39, "T": 7.12, "U": 9.61, "V": 9.20, "W": 13.03, "X": 9.11, "Y": 9.05, "Z": 8.33, "[": 4.78,
    "\\": 4.80, "]": 4.78, "^": 6.19, "_": 6.02, "`": 4.38, "a": 7.36, "b": 7.75, "c": 6.94, "d": 7.75, "e": 7.06,
    "f": 5.16, "g": 7.77, "h": 7.81, "i": 3.27, "j": 3.27, "k": 7.27, "l": 3.27, "m": 11.55, "n": 7.81, "o": 7.28,
    "p": 7.75, "q": 7.75, "r": 5.22, "s": 7.00, "t": 4.66, "u": 7.81, "v": 7.47, "w": 10.77, "x": 7.23, "y": 7.47,
    "z": 7.27, "{": 5.72, "|": 4.48, "}": 5.72, "~": 8.09, "°": 5.94, "·": 3.34, "Ä": 9.20, "Ö": 9.95, "×": 8.67,
    "Ü": 9.61, "ß": 8.19, "à": 7.36, "ä": 7.36, "ç": 6.94, "è": 7.06, "é": 7.06, "ö": 7.28, "ü": 7.81, "–": 6.50,
    "…": 11.83, "‹": 4.75, "›": 4.75, "€": 8.73, "←": 12.11, "→": 12.11,
}


def breite(text):
    return sum(BREITE.get(z, 13.0) for z in text)


def blase():
    """(größte Breite, Rand links und rechts, Schriftgröße) der Tipp-Blase in shell.css."""
    css = lesen("shell.css")
    regel = re.search(r"\.tipp-blase \{([^}]*)\}", css).group(1)
    w = int(re.search(r"max-width: (\d+)px;", regel).group(1))
    rand = int(re.search(r"padding: \d+px (\d+)px;", regel).group(1))
    schrift = int(re.search(r"font-size: (\d+)px;", regel).group(1))
    return w, rand, schrift


def feld():
    """Platz für den Text in der Blase, in px bei 13 px Schrift (wie BREITE gemessen): Breite - Ränder, skaliert."""
    w, rand, schrift = blase()
    return int((w - 2 * rand) * 13 / schrift)


def eingesetzt(k, text, sprache):
    """Platzhalter mit den breitesten Werten: Favorit 9, Desktop 16, 100 %, 99 Nachrichten."""
    werte = {"{n}": "99" if k == "tipp.inbox" else "9", "{nr}": "16", "{p}": "100", "{s}": "4", "{namen}": "AirPods"}
    for platz, wert in werte.items():
        text = text.replace(platz, wert)
    return text


def lesen(name):
    with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
        return f.read()


def texte():
    """(shell.js, {Schlüssel: Text} Deutsch, {Schlüssel: Text} Englisch)"""
    js = lesen("shell.js")
    teil = js.split("window.Texte.dazu({", 1)[1].split("\n  });", 1)[0]
    de, en = teil.split("\n  }, {", 1)
    muster = re.compile(r'"([a-z_0-9]+\.[a-z_0-9.]+)": "((?:[^"\\]|\\.)*)"')      # auch mehrere je Zeile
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
        platz = feld()
        self.assertEqual(platz, 346)
        layouts = {"de": [], "en": []}
        for sprache, d in (("de", de), ("en", en)):
            for name in ("full", "halves", "thirds", "columns", "quarters"):
                layouts[sprache].append(d["layout." + name].split(" (")[0])   # Kurzname wie layoutTipp()
        for k in sorted(tipps | set(TIPP_AUCH)):
            for sprache, d in (("de", de), ("en", en)):
                texte_k = [eingesetzt(k, d[k], sprache)]
                if "{layout}" in d[k]:
                    texte_k = [d[k].replace("{layout}", n).replace("{n}", str(i + 1))
                               for i, n in enumerate(layouts[sprache])]
                for text in texte_k:
                    self.assertLessEqual(breite(text), platz - 4, "%s (%s): %r %.1f px" % (k, sprache, text,
                                                                                       breite(text)))
        benutzt = set(re.findall(r'"(tipp\.[a-z_0-9]+)"(?!:)', js))
        benutzt |= set(re.findall(r'data-t-tipp="(tipp\.[a-z_0-9]+)"', lesen("index.html")))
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
    def test_tipp_als_blase_ueber_der_leiste(self):
        js = lesen("shell.js")
        css = lesen("shell.css")
        html = lesen("index.html")
        self.assertIn('<div id="tipp" class="tipp-blase" role="tooltip" hidden></div>', html)
        self.assertNotIn('id="suche"', html)                     # das Suchfeld ist weg (7.12.)
        self.assertNotIn(".suche", css)
        # nimmt keine Klicks an; nur mit Raum über der Leiste (cog ab Patch 0009), sonst gar nicht
        self.assertRegex(css, r"\.tipp-blase \{[^}]*pointer-events: none;")
        self.assertIn("return window.innerHeight - LEISTE_H >= 28;", js)
        # angeheftet kommt die Leiste für die Blase über die Fenster (leiste.tipp), ausgeblendet ist sie schon dort
        self.assertIn('befehl("leiste.tipp", { an: "an", ausgabe: output })', js)
        self.assertIn('befehl("leiste.tipp", { an: "aus", ausgabe: output })', js)
        self.assertIn("if (!o || !o.leiste_plus || o.leiste_aus) {", js)
        # nie über den Meldungen und dem Hinweis (deren title ist ihr Text), nur in der Leiste
        self.assertIn('if (!e || e.closest("#msg, #hinweis") || !$("dock").contains(e)) return null;', js)
        self.assertRegex(js, r"TIPP_NACH_MS = \d+, TIPP_LUECKE_MS = \d+, TIPP_ABSTAND = \d+;")
        # über der Lücke zwischen zwei Knöpfen bleibt der Tipp kurz stehen (sonst flackert er und kommt erst nach der
        # Pause wieder)
        self.assertIn('if (!e) { if (tippText) tippAn = setTimeout(() => tipp(""), TIPP_LUECKE_MS); }', js)
        self.assertRegex(js, r"ZEIGER_RUHE_MS = \d+;")
        self.assertIn("zeigerRuhe = setTimeout(hoverRuhe, ZEIGER_RUHE_MS)", js)
        self.assertIn("if (!tippFokus) tippWeg();", js)
        # unser cog ab Patch 0004 meldet das Verlassen: dann sofort (mit Debians cog kommt das Ereignis nie)
        self.assertIn('document.documentElement.addEventListener("mouseleave", hoverRuhe);', js)
        # Gerätestatus: Titel lang (Bildschirmleser), Tipp kurz
        self.assertIn("b.dataset.tipp = tipp;", js)
        self.assertIn('$("uhr").dataset.tipp = format(', js)

    def test_breite_schaetzen(self):
        self.assertAlmostEqual(breite("Einstellungen · Super+I"), 140.5, delta=0.2)   # gemessen: 143,1 px
        self.assertEqual(blase(), (340, 10, 12))
        self.assertEqual(feld(), 346)


if __name__ == "__main__":
    unittest.main()
