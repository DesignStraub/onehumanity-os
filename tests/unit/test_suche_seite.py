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


class HinweisDerApp(unittest.TestCase):
    """Seit 9.12. (PLAN.md 3m): Der Hinweis einer App (was nach dem Schließen bleibt) steht als eigene Zeile unter
    ihr, nur als Text; ausgewählt in der Farbe der Auswahl."""

    def setUp(self):
        self.css, self.js = lies("shell", "suche.css"), lies("shell", "suche.js")

    def test_eigene_zeile_nur_als_text(self):
        self.assertIn('if (it.hinweis) txt.push(el("div", { className: "h" }, [it.hinweis]));', self.js)
        self.assertIn('typeof c === "string" ? document.createTextNode(c) : c', self.js)     # el(): Textknoten
        code = re.sub(r"//[^\n]*", "", self.js)
        for senke in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
            self.assertNotIn(senke, code)

    def test_stil(self):
        alle = selektoren(self.css)
        self.assertIn(".v .h", alle)
        self.assertIn('.v[aria-selected="true"] .h', alle)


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


def bloecke(css):
    """Regeln je Block: None = oberste Ebene, sonst die Bedingung der @media-Regel (z. B. „(max-height: 460px)“)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, oben, i = {}, [], 0
    while True:
        m = re.search(r"@media\s*([^{]+)\{", css[i:])
        if not m:
            oben.append(css[i:])
            break
        oben.append(css[i:i + m.start()])
        j = k = i + m.end()
        tiefe = 1
        while tiefe:
            tiefe += {"{": 1, "}": -1}.get(css[k], 0)
            k += 1
        out[m.group(1).strip()] = css[j:k - 1]
        i = k
    out[None] = "".join(oben)
    return out


def regel(bl, bedingungen, selektor):
    """Deklarationen von selektor in den Blöcken der Reihe nach (später gewinnt), wie im Browser bei passender Größe."""
    d = {}
    for b in bedingungen:
        for sels, inhalt in re.findall(r"([^{}]+)\{([^{}]*)\}", bl[b]):
            if selektor in [s.strip() for s in sels.split(",")]:
                for decl in inhalt.split(";"):
                    if ":" in decl:
                        name, wert = decl.split(":", 1)
                        d[name.strip()] = wert.strip()
    return d


def px(wert):
    assert wert.endswith("px"), wert
    return float(wert[:-2])


def oben_unten(padding):
    """Rand oben und unten aus der Kurzform padding (1 bis 4 Werte)."""
    w = [px(x) for x in padding.split()]
    return w[0], w[2] if len(w) > 2 else w[0]


def rechnen(ausdruck, reihe):
    """calc(…) mit var(--reihe) als Zahl in px; nur + und * (sicher ausgewertet, ohne eval)."""
    import ast
    a = ausdruck.replace("var(--reihe)", "%gpx" % reihe)
    assert a.startswith("calc(") and a.endswith(")"), ausdruck
    a = re.sub(r"(\d+(?:\.\d+)?)px", r"\1", a[5:-1])

    def wert(k):
        if isinstance(k, ast.Constant) and isinstance(k.value, (int, float)):
            return k.value
        if isinstance(k, ast.BinOp) and isinstance(k.op, (ast.Add, ast.Mult)):
            l, r = wert(k.left), wert(k.right)
            return l + r if isinstance(k.op, ast.Add) else l * r
        raise ValueError(ausdruck)
    return wert(ast.parse(a, mode="eval").body)


class GanzeReihen(unittest.TestCase):
    """Apps-Raster (9.12.): Jede Reihe ist --reihe hoch, das Raster zeigt nur ganze Reihen (groß drei, in kleinen Feldern
    zwei, ganz flach eine) und gibt keinen Platz an die Liste ab. Vorher teilten sich Raster und Liste die Höhe; bei
    150 % schnitt ein Viertel (622 x 316) die Namen der zweiten Reihe ab. Gerechnet wird mit den Werten aus der CSS."""

    GROESSEN = [("groß", [None], 3), ("klein", [None, "(max-height: 460px)"], 2),
                ("flach", [None, "(max-height: 460px)", "(max-height: 300px)"], 1)]

    def setUp(self):
        self.bl = bloecke(lies("shell", "suche.css"))

    def test_bloecke_gefunden(self):
        self.assertIn("(max-height: 460px)", self.bl)
        self.assertIn("(max-height: 300px)", self.bl)
        self.assertIn("--reihe", regel(self.bl, [None], "#apps"))

    def test_reihe_passt_zum_inhalt_des_knopfs(self):
        for name, bed, _ in self.GROESSEN:
            apps, knopf = regel(self.bl, bed, "#apps"), regel(self.bl, bed, ".rasterapp")
            sym, n = regel(self.bl, bed, ".rasterapp .sym"), regel(self.bl, bed, ".rasterapp .n")
            o, u = oben_unten(knopf["padding"])
            hoehe = o + px(sym["height"]) + u
            if n.get("display") != "none":
                hoehe += px(knopf["gap"]) + px(n["line-height"])
            self.assertEqual(hoehe, px(apps["--reihe"]), name)

    def test_raster_zeigt_nur_ganze_reihen(self):
        for name, bed, reihen in self.GROESSEN:
            apps = regel(self.bl, bed, "#apps")
            self.assertEqual(apps["grid-auto-rows"], "var(--reihe)", name)
            self.assertEqual(apps["flex"], "none", name)       # gibt keinen Platz an die Liste ab
            self.assertEqual(apps["overflow-y"], "auto", name)
            reihe, abstand = px(apps["--reihe"]), px(apps["gap"])
            o, u = oben_unten(apps["padding"])
            linie = px(apps["border-top"].split()[0])
            soll = linie + o + reihen * reihe + (reihen - 1) * abstand + u
            self.assertEqual(rechnen(apps["max-height"], reihe), soll, name)

    def test_liste_scrollt(self):
        liste = regel(self.bl, [None], "#liste")
        self.assertEqual((liste["overflow-y"], liste["min-height"]), ("auto", "0"))


if __name__ == "__main__":
    unittest.main()
