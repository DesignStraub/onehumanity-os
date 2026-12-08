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
        self.assertEqual(stufen, ["eng-%d" % i for i in range(1, 9)])     # seit 8.12. abends acht (Fensterliste)
        for s in stufen:
            self.assertIn("body.%s " % s, css)                # jede Stufe macht etwas
        self.assertIn("body.messen #dock { width: max-content !important; max-width: none !important; }", css)
        # Aufteilungen: seit 8.12. abends immer ein Knopf mit der aktiven, ein Klick zeigt alle; Anpassen bleibt,
        # solange es läuft
        self.assertIn(".layouts > button.haupt { width: 52px;", css)
        self.assertIn('body.eng-5 #anpassen:not([aria-pressed="true"]) { display: none; }', css)
        self.assertIn("layoutWahl(!layoutWahlOffen)", js)

    def test_messen_erst_mit_stylesheet(self):
        """Befund 8.12. (test_neuladen): Nach F5 maß einpassen() gelegentlich, bevor shell.css galt (Leiste ohne Stil
        1264 px breit), nahm die engste Stufe und blieb dabei. Gemessen wird erst mit dem Stylesheet; kommt es an,
        passt die Leiste neu ein."""
        js = lesen("shell.js")
        self.assertEqual(re.findall(r'<link rel="stylesheet" href="([^"]+)">', lesen("index.html")), ["/shell.css"])
        self.assertIn("const stil = document.querySelector('link[rel=\"stylesheet\"]');", js)
        self.assertIn("if (!stil || stil.sheet) return true;", js)
        self.assertIn('if (stil) stil.addEventListener("load", neuEinpassen);', js)
        self.assertIn("return performance.now() > stilFrist;", js)    # nie für immer warten
        rumpf = re.search(r"\n  function einpassen\(\) \{\n(.*?)\n  \}\n", js, re.S).group(1)
        self.assertLess(rumpf.index("if (!stilDa())"), rumpf.index("offsetWidth"))    # erst prüfen, dann messen


class AppFarben(unittest.TestCase):
    """Farben der Apps (7.12.): Felder der aktiven Aufteilung und Punkte unter den Desktops (Verhalten: VM-Test
    test_leiste_farben.py). Farben nur geprüft (#rrggbb) und nur über CSSOM, Namen nur als Text."""

    def test_leiste(self):
        js = lesen("shell.js")
        self.assertIn("const FARBE = /^#[0-9a-f]{6}$/i;", js)
        self.assertIn('e.style.setProperty("--app", f.dunkel);', js)
        self.assertIn('e.style.setProperty("--app-hell", f.hell);', js)
        # aktive Aufteilung: sichtbarer Desktop in dieser Aufteilung, nicht beim Anpassen (Felder des Entwurfs)
        self.assertIn("if (!s || s.layout !== o.layout) return null;", js)
        self.assertIn(": anpassen ? null : aktive || vorschauFarben(o, name);", js)
        # die anderen (7.12. spät): Vorschau aus dem Zustand, freie Felder blass
        self.assertIn("const v = o && o.vorschau && o.vorschau[name];", js)
        self.assertIn('v.map((id) => (id ? appFarbe(kachelVon(o, id)) : FREI))', js)
        self.assertIn('if (fa === FREI) x.className = "frei";', js)
        self.assertIn("layKnopf(b, name, farbenVon(name));", js)
        self.assertIn("layKnopf(layHaupt, jetzt, farbenVon(jetzt));", js)
        self.assertIn("b.replaceChildren(ikon(name, farben));", js)
        # dieselben Knöpfe bei jedem Neuzeichnen (8.12. spät, test_ausblenden): nur umhängen, was sich ändert
        self.assertIn("kinderSetzen(lay, [layHaupt, wahl]);", js)
        self.assertIn("kinderSetzen(wahl, eintraege);", js)
        self.assertNotIn("wahl.replaceChildren(", js)
        self.assertIn("s.kacheln.slice(0, PUNKTE_MAX)", js)
        self.assertNotIn(".innerHTML", js)

    def test_css(self):
        css = lesen("shell.css")
        for regel in (".ikon i.app { --feld: var(--app); }",
                      "body.leiste-hell .ikon i.app { --feld: var(--app-hell); }",
                      '.ikon i.app::before, .layouts button[aria-pressed="true"] .ikon i.app::before,\n'
                      '.layouts > button.haupt .ikon i.app::before { background: var(--feld); }',
                      ".ikon i.frei::before { opacity: .2; }",
                      ".desk .punkte i.app { background: var(--app); opacity: 1; }",
                      "body.leiste-hell .desk .punkte i.app { background: var(--app-hell); }"):
            self.assertIn(regel, css)
        self.assertRegex(css, r"\.desk \.punkte \{[^}]*pointer-events: none;")    # Klicks gehen an den Knopf
        self.assertIn("#dock button .ikon, #dock button svg { pointer-events: none; }", css)   # Ziel: der Knopf
        # aktive Aufteilung mit Ring in der Akzentfarbe (7.12. spät); "none" darf nicht in die Schattenliste
        self.assertIn("box-shadow: inset 0 0 0 2px var(--akzent-leiste), var(--aktiv-schatten);", css)
        self.assertNotIn("--aktiv-schatten: none", css)


class WenigerElemente(unittest.TestCase):
    """7.12. spät (Wunsch: weniger, dafür breitere Knöpfe): Stern nur bei einer Web-Seite, Netz nur mit etwas zu sagen."""

    def test_nur_wenn_es_etwas_zu_sagen_gibt(self):
        js = lesen("shell.js")
        self.assertIn("m.hidden = !merkbar;", js)
        self.assertIn('nb.hidden = n.art === "lan" && !!n.verbunden;', js)

    def test_schloss_vor_der_adresse(self):
        html = lesen("index.html")
        self.assertIn('<div id="adresse" class="el adresse" hidden><svg class="schloss"', html)
        self.assertIn(".adresse.unsicher .schloss { display: none; }", lesen("shell.css"))


class Anpassen(unittest.TestCase):
    def test_immer_da_ohne_teilung_blass(self):
        js = lesen("shell.js")
        self.assertIn('knopf.hidden = !o;', js)
        self.assertIn('knopf.setAttribute("aria-disabled", String(!moeglich));', js)
        self.assertIn('if ($("anpassen").getAttribute("aria-disabled") === "true") return;', js)
        self.assertIn('button[aria-disabled="true"]', lesen("shell.css"))


if __name__ == "__main__":
    unittest.main()
