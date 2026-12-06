"""Such-Seite (shell/suche.*): Jede Trefferart ist eine Klasse der Zeile (.v.<art>). Andere Teile der Seite dürfen
dieselben Klassennamen nicht ohne .v benutzen – sonst erben die Zeilen fremde Stile. So geschehen am 6.12.: Die
Knöpfe im Apps-Raster hießen „app“, und Treffer der Art „app“ (z. B. Wikipedia) standen als Spalte mit dem Symbol
über dem Text."""
import os
import re
import unittest

WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def lies(*teile):
    with open(os.path.join(WURZEL, *teile), encoding="utf-8") as f:
        return f.read()


def selektoren(css):
    """Alle Selektoren der Regeln (ohne Kommentare und @-Regeln)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = []
    for vorspann in re.findall(r"([^{}]+)\{", css):
        for sel in vorspann.split(","):
            sel = sel.strip()
            if sel and not sel.startswith("@"):
                out.append(sel)
    return out


def klassen(selektor):
    return set(re.findall(r"\.([A-Za-z][\w-]*)", selektor))


class Trefferarten(unittest.TestCase):
    def setUp(self):
        self.css, self.js = lies("shell", "suche.css"), lies("shell", "suche.js")
        arten = set(re.findall(r'"art": "([a-z_]+)"', lies("onehumanity_os", "suche.py")))
        icon = self.js.split("const ICON = {", 1)[1].split("};", 1)[0]
        self.arten = arten | set(re.findall(r"([a-z_]+):", icon))

    def test_zeile_traegt_die_art_als_klasse(self):
        self.assertIn('className: "v " + it.art', self.js)
        self.assertIn("app", self.arten)  # die Art, die am 6.12. mit dem Apps-Raster kollidierte

    def test_klassen_der_arten_nur_an_zeilen(self):
        fremd = [s for s in selektoren(self.css) if klassen(s) & self.arten and "v" not in klassen(s)]
        self.assertEqual(fremd, [], "Trefferart als Klasse ohne .v – die Zeilen erben diese Stile")

    def test_selektoren_gefunden(self):
        # Schutz gegen einen Parser, der nichts findet und damit alles durchwinkt
        alle = selektoren(self.css)
        self.assertIn(".v.app .ic", alle)
        self.assertIn(".rasterapp .sym", alle)


class ShiftEnter(unittest.TestCase):
    """Shift+Enter und Shift+Klick: erst suche.ins_freie_feld, dann der Befehl (die aktive Kachel bleibt)."""

    def setUp(self):
        self.js = lies("shell", "suche.js")

    def test_shift_setzt_vor_dem_befehl_das_freie_feld(self):
        fn = self.js.split("async function befehlAusfuehren(", 1)[1].split("\n  }\n", 1)[0]
        frei = fn.index('if (frei) await api("POST", "/api/befehle/suche.ins_freie_feld", {});')
        self.assertLess(frei, fn.index('"/api/befehle/" + encodeURIComponent(befehl)'))

    def test_enter_und_klick_geben_shift_weiter(self):
        self.assertIn("frei = ev.shiftKey", self.js)                       # Enter in der Eingabe
        self.assertIn("ausfuehren(ev.shiftKey)", self.js)                  # Klick auf einen Vorschlag
        self.assertIn('befehlAusfuehren("app.oeffnen", { name: a.name }, ev.shiftKey)', self.js)  # Apps-Raster

    def test_rolle_suche_darf_den_befehl(self):
        from onehumanity_os import suche
        self.assertIn("suche.ins_freie_feld", suche.BEFEHLE)


if __name__ == "__main__":
    unittest.main()
