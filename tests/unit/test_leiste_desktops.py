"""Leiste: Desktops im Kleinen (10.12., PLAN.md 3p; deine Rückmeldung: die Leiste ergab keinen Sinn – keine Logos, die
Farben, leicht neue Fenster, nie Überlappungen). Jeder Desktop ist ein kleines Bild seiner Aufteilung, jedes Fenster
ein Feld in seiner Farbe; bis 9 Desktops alle, darüber blättert sie (‹ 4 / 16 ›), auf schmalen Bildschirmen (eng-4)
schon ab 4, ganz schmal (eng-8) ab 2. „+“ zeigt, solange der Zeiger darauf liegt, wohin das nächste Fenster käme, ohne
dass sich die Leiste verschiebt. Schmale Bildschirme: Stufe für Stufe kleiner, bis die Leiste passt. Der Knopf Anpassen
steht immer da; ohne Teilung ist er blass und tut nichts. Steht der Zeiger auf der Leiste, bleibt das Element unter
ihm stehen, wenn sie breiter oder schmaler wird (3q). Geprüft am Quelltext; das Verhalten prüfen die VM-Tests
test_leiste_ansicht.py, test_leiste_farben.py und test_leiste_halten.py."""
import os
import re
import unittest

from onehumanity_os.core import MAX_TILES

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")


def lesen(name):
    with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
        return f.read()


class Desktops(unittest.TestCase):
    def setUp(self):
        self.js, self.css, self.html = lesen("shell.js"), lesen("shell.css"), lesen("index.html")

    def test_stufen(self):
        kompakt, eng = map(int, re.search(r"const DESKTOPS_KOMPAKT = (\d+), DESKTOPS_ENG = (\d+);", self.js).groups())
        self.assertLess(eng, kompakt)
        self.assertLess(kompakt, MAX_TILES)               # so viele Desktops kann es geben (eine Kachel je Desktop)
        self.assertIn('"seite.zurueck"', self.js)
        self.assertIn('"seite.weiter"', self.js)
        for regel in (".desktops .bl { display: none; }",
                      ".desktops.viele .bl, body.eng-4 .desktops.etliche .bl, body.eng-8 .desktops.mehrere .bl "
                      "{ display: flex; }",
                      ".desktops.viele .mini:not(.gezeigt), body.eng-4 .desktops.etliche .mini:not(.gezeigt),\n"
                      "body.eng-8 .desktops.mehrere .mini:not(.gezeigt) { display: none; }",
                      ".desk.pfeil", ".desk-stand"):
            self.assertIn(regel, self.css)
        # keine Nummern, Punkte und Layout-Symbole mehr in den Desktops (bis 10.12.)
        for alt in (".desk .ikon", ".nummer", ".punkte", "PUNKTE_MAX"):
            self.assertNotIn(alt, self.css + self.js)

    def test_bilder(self):
        # Bild im Seitenverhältnis der Fläche (ohne Leiste), so hoch wie die Knöpfe
        self.assertIn("const MINI_H = 28;", self.js)
        self.assertIn("return { b: Math.round(Math.max(34, Math.min(64, MINI_H * v))), h: MINI_H };", self.js)
        self.assertIn(".mini { position: relative; flex: none; width: var(--mini-b, 46px); height: var(--mini-h, 28px);",
                      self.css)
        # Leiste links oder rechts (PLAN.md 3zd): gleich breit, die Höhe folgt der Fläche (ohne die Leiste daneben)
        self.assertIn("const MINI_B_SEITE = 40;", self.js)
        self.assertIn("if (seite) return { b: MINI_B_SEITE, h: Math.round(Math.max(20, Math.min(40, MINI_B_SEITE / v))) };",
                      self.js)
        self.assertIn("const w = (r.w | 0) - (seite && !o.leiste_aus ? LEISTE_B : 0);", self.js)
        # Felder in Bruchteilen der Fläche (dieselben wie die Aufteilung, beim Anpassen der Entwurf)
        self.assertIn('e.style.left = (f[0] * 100) + "%";', self.js)
        self.assertIn("if (s.entwurf && state.anpassen && Array.isArray(state.anpassen.felder)) "
                      "return state.anpassen.felder;", self.js)
        # der sichtbare Desktop umrandet, das aktive Fenster mit Ring, freie Felder blass
        self.assertIn('m.classList.toggle("sichtbar", i === o.seite);', self.js)
        self.assertIn('b.classList.toggle("aktiv", aktiv);', self.js)
        self.assertIn(".mini.sichtbar { opacity: 1; box-shadow: 0 0 0 1.5px var(--fg); }", self.css)
        self.assertIn(".feld.frei::before { background: currentColor; opacity: .16; }", self.css)
        # dieselben Elemente bei jedem Neuzeichnen (Hover und Tastaturfokus bleiben)
        self.assertIn("kinderSetzen(m, kinder.sort((a, b) => a[0] - b[0]).map((x) => x[1]));", self.js)
        self.assertIn("kinderSetzen(box, liste);", self.js)

    def test_vorschau_ohne_verschieben(self):
        """„+“ bleibt unter dem Zeiger (Befund 10.12. in der Vorschau: kam ein Desktop dazu, rückte „+“ weg, die
        Vorschau endete, es kam zurück …): so viele Bilder wie jetzt; einen kommenden Desktop zeigt „+“ selbst."""
        self.assertIn("const kommt = !!vor && vor.seite >= jetzt.length;", self.js)
        self.assertIn("const seiten = vor ? jetzt.map((_s, i) => vor.seiten[i] || null) : jetzt;", self.js)
        self.assertIn('$("fenster").classList.toggle("kommt", kommt);', self.js)
        self.assertIn('document.body.style.setProperty("--mini-b", mass.b + "px");', self.js)
        self.assertIn('document.body.style.setProperty("--mini-h", mass.h + "px");', self.js)
        # so groß wie ein Bild, seit 22.12. gefüllt (PLAN.md 3zk: das Plus steht nur noch in der Leiste)
        self.assertIn("#fenster { width: var(--mini-b, 46px); height: var(--mini-h, 28px); border-radius: 6px; "
                      "color: var(--fg);\n  background: var(--flaeche); box-shadow: 0 0 0 1px var(--rand); }", self.css)
        self.assertIn("#fenster.kommt { color: var(--fg); outline: 1.5px dashed var(--akzent-leiste);", self.css)
        self.assertIn(".mini.leer { visibility: hidden; }", self.css)      # zusammenfallende Desktops: Platz bleibt
        # Vorschau nur solange Zeiger oder Tastatur auf „+“; ein Klick beendet sie und öffnet die Suche
        self.assertIn('$("fenster").addEventListener("mouseenter", () => plusVorschau(true));', self.js)
        self.assertIn('$("fenster").addEventListener("mouseleave", () => plusVorschau(false));', self.js)
        self.assertRegex(self.js, r"const VORSCHAU_MS = \d+;")
        self.assertIn('if (!f.matches(":hover") && !(document.activeElement === f && tastaturFokus(f))) {', self.js)
        klick = re.search(r'\$\("fenster"\)\.addEventListener\("click", \(\) => \{\n(.*?)\n  \}\);', self.js, re.S)
        self.assertLess(klick.group(1).index("plusVorschau(false);"), klick.group(1).index('"suche.neues_fenster"'))

    def test_lage_halten(self):
        """Steht der Zeiger auf der Leiste, bleibt das Element unter ihm stehen, wenn das Dock breiter oder schmaler
        wird (Befund beim Trailer 10.12.: Website gegen App 74 px, der zweite Klick traf daneben, PLAN.md 3q); erst
        ohne Zeiger gleitet es zurück in die Mitte. Das Verhalten prüft test_leiste_halten.py in der VM."""
        js = self.js
        # jede Änderung läuft über umbau(): Anker, Änderung und Nachziehen im selben FLIP (nichts springt, das Übrige
        # gleitet); den Anker erst, wenn flip laufende Bewegungen beendet hat (es zählt die Lage am Ende)
        self.assertIn('B.flip($("dock"), AUSWAHL, () => {\n        const anker = haltAnker();\n        fn();\n'
                      '        haltNachziehen(anker);\n      }, { hintergrund: $("dock-hg"), senkrecht: senkrecht() });', js)
        self.assertEqual(js.count("haltAnker();"), 1)                          # nur dort
        self.assertIn("zeigerX = ev.clientX;", js)
        self.assertIn("zeigerY = ev.clientY;", js)
        # Anker: das Element unter dem Zeiger, in einer Lücke oder neben dem Dock das nächste (Abstand 0 = darauf);
        # entlang der Leiste (achse: x, links oder rechts y, PLAN.md 3zd)
        anker = re.search(r"function haltAnker\(\) \{\n(.*?)\n  \}\n", js, re.S).group(1)
        self.assertIn('$("dock").querySelectorAll(AUSWAHL).forEach((e) => {', anker)
        self.assertIn("const z = senkrecht() ? zeigerY : zeigerX;", anker)
        self.assertIn("const r = achse(e.getBoundingClientRect());", anker)
        self.assertIn("const d = Math.max(r.a - z, z - r.b, 0);", anker)
        self.assertIn("return senkrecht() ? { a: r.top, b: r.bottom, l: r.height } : { a: r.left, b: r.right, l: r.width };",
                      js)
        self.assertIn('if (e.classList.contains("abbild")) return;', anker)      # Abbild eines Trennstrichs
        # Halten und das Rücken für das Ein/Aus-Menü ergeben zusammen die Verschiebung; nur eine Stelle setzt sie
        self.assertIn("const v = energieVersatz + haltVersatz;", js)
        self.assertEqual(js.count('$("dock").style.transform'), 1)
        # nur in der Form "schwebend"; das Dock bleibt im Bildschirm
        self.assertIn('document.body.classList.contains("breit")', anker)
        self.assertIn("if (hg.a + d < HALT_RAND) d = HALT_RAND - hg.a;", js)
        self.assertIn("if (hg.b + d > n - HALT_RAND) d = n - HALT_RAND - hg.b;", js)
        self.assertIn('$("dock").style.transform = !v ? "" : (senkrecht() ? "translateY(" : "translateX(") + v + "px)";',
                      js)
        # zurück in die Mitte erst ohne Zeiger, ohne offenes Menü und ohne Ziehen; versucht wird es bei jedem davon
        self.assertIn("if (!haltVersatz || zeigerDrin || energieOffen || layoutWahlOffen || feldZug) return;", js)
        for name in ("zeigerVerlassen", "energie", "layoutWahl", "feldZugEnde"):
            rumpf = re.search(r"function %s\([^)]*\) \{\n(.*?)\n  \}\n" % name, js, re.S).group(1)
            self.assertIn("haltLoesen();", rumpf, name)
        # verlassen hat der Zeiger die Leiste nur nach außen (cog-Patch 0004); WebKits eigenes mouseleave nach einem
        # Klick auf ein Feld liegt innerhalb und zählt nicht
        self.assertIn('document.documentElement.addEventListener("mouseleave", (e) => {\n'
                      '    if (draussen(e)) zeigerVerlassen();\n  });', js)
        self.assertNotIn('addEventListener("mouseleave", zeigerVerlassen)', js)
        self.assertIn("return e.clientX < 0 || e.clientY < 0 || e.clientX >= window.innerWidth || "
                      "e.clientY >= window.innerHeight;", js)

    def test_ein_aus_rueckt_nicht_unter_dem_zeiger(self):
        """Ein/Aus mit dem Zeiger auf der Leiste geöffnet: Das Dock rückt für das Menü nicht (10.12., PLAN.md 3s). Bis
        dahin lag danach ein Eintrag unter dem Zeiger, und ein zweiter Klick auf Ein/Aus traf ihn ohne Rückfrage
        („Neu starten“ ab 133 px Rücken). Das Verhalten prüft test_leiste_halten.py (Schritt 4) in der VM."""
        js = self.js
        rumpf = re.search(r"function energie\(auf\) \{\n(.*?)\n  \}\n", js, re.S).group(1)
        self.assertIn("energieFest = zeigerDrin;\n      let rechts = true;\n"
                      "      umbau(() => { rechts = energiePlatz(m); });", rumpf)   # vorher entschieden, gilt bis zu
        platz = re.search(r"function energiePlatz\(m\) \{\n(.*?)\n  \}\n", js, re.S).group(1)
        self.assertIn("let ziel = energieZiel(m.offsetWidth);\n"
                      "    if (ziel && ziel.versatz && energieFest) ziel = null;", platz)   # die Mitte (breit) darf
        # „Sperren“ immer am Knopf, „Ausschalten“ am weitesten weg
        self.assertIn('m.classList.toggle("gespiegelt", !rechts);', platz)
        self.assertIn(".energie-menue.gespiegelt { flex-direction: row-reverse; }", self.css)
        self.assertLess(self.html.index('id="sperren"'), self.html.index('id="neustart"'))
        self.assertLess(self.html.index('id="neustart"'), self.html.index('id="ausschalten"'))
        # ein Doppelklick auf den Knopf schließt das Menü nicht gleich wieder (er bleibt ja unter dem Zeiger)
        self.assertIn('$("ein-aus").addEventListener("click", () => {\n'
                      '    if (energieOffen && performance.now() - energieSeit < SPERRE_MS) return;', js)

    def test_rechtsklick_waehlt_die_aufteilung(self):
        self.assertIn('$("desktops").addEventListener("contextmenu", (e) => {', self.js)
        self.assertIn('layoutWahl(!layoutWahlOffen, $("desktops"));', self.js)
        # die Auswahl liegt im Dock (der Knopf „Aufteilung“ ist im Standard aus) und schließt bei einem Klick daneben
        self.assertLess(self.html.index('<div id="z-rechts"'), self.html.index('<div id="layout-wahl"'))
        self.assertLess(self.html.index('<div id="layout-wahl"'), self.html.index("</nav>"))
        self.assertIn('if (layoutWahlOffen && !$("layout-wahl").contains(e.target) && !$("layouts").contains(e.target))'
                      ' layoutWahl(false);', self.js)

    def test_schmal_stufen(self):
        stufen = re.findall(r'"(eng-\d)"', re.search(r"const ENG = \[([^\]]*)\];", self.js).group(1))
        self.assertEqual(stufen, ["eng-%d" % i for i in range(1, 9)])
        for s in stufen:
            self.assertIn("body.%s " % s, self.css)           # jede Stufe macht etwas
        self.assertIn("body.messen #dock { width: max-content !important; max-width: none !important; }", self.css)
        # Aufteilungen: ein Knopf mit der aktiven (im Standard aus), ein Klick zeigt alle; Anpassen bleibt, solange es
        # läuft
        self.assertIn(".layouts > button.haupt { width: 52px;", self.css)
        self.assertIn('body.eng-5 #anpassen:not([aria-pressed="true"]) { display: none; }', self.css)
        self.assertIn('layoutWahl(!layoutWahlOffen, $("layouts"))', self.js)

    def test_messen_erst_mit_stylesheet(self):
        """Befund 8.12. (test_neuladen): Nach F5 maß einpassen() gelegentlich, bevor shell.css galt (Leiste ohne Stil
        1264 px breit), nahm die engste Stufe und blieb dabei. Gemessen wird erst mit dem Stylesheet; kommt es an,
        passt die Leiste neu ein."""
        self.assertEqual(re.findall(r'<link rel="stylesheet" href="([^"]+)">', self.html), ["/shell.css"])
        self.assertIn("const stil = document.querySelector('link[rel=\"stylesheet\"]');", self.js)
        self.assertIn("if (!stil || stil.sheet) return true;", self.js)
        self.assertIn('if (stil) stil.addEventListener("load", neuEinpassen);', self.js)
        self.assertIn("return performance.now() > stilFrist;", self.js)    # nie für immer warten
        rumpf = re.search(r"\n  function einpassen\(\) \{\n(.*?)\n  \}\n", self.js, re.S).group(1)
        self.assertLess(rumpf.index("if (!stilDa())"), rumpf.index("offsetWidth"))    # erst prüfen, dann messen


class Farben(unittest.TestCase):
    """Farben (10.12.): jedes Fenster hat eine (state tiles[].farbe, apps.farbe_des_fensters), dieselbe im Feld der
    Desktops, beim aktiven Fenster, in den Symbolen der Aufteilungen und bei Favoriten, die es öffnen. Nur geprüft
    (#rrggbb) und nur über CSSOM (CSP), Namen nur als Text."""

    def setUp(self):
        self.js, self.css = lesen("shell.js"), lesen("shell.css")

    def test_leiste(self):
        js = self.js
        self.assertIn("const FARBE = /^#[0-9a-f]{6}$/i;", js)
        self.assertIn('return f && FARBE.test(f.dunkel || "") && FARBE.test(f.hell || "") ? f : null;', js)
        self.assertIn("return t ? farbeOk(t.farbe) || farbeOk(t.app_farbe) : null;", js)
        for v in ('"--f", f.dunkel', '"--f-hell", f.hell', '"--f-z", schriftAuf(f.dunkel)',
                  '"--f-z-hell", schriftAuf(f.hell)'):
            self.assertIn("e.style.setProperty(%s);" % v, js)
        self.assertIn('e.style.setProperty("--app", f.dunkel);', js)          # Symbole der Aufteilungen
        self.assertIn('e.style.setProperty("--app-hell", f.hell);', js)
        # aktive Aufteilung: sichtbarer Desktop in dieser Aufteilung, nicht beim Anpassen (Felder des Entwurfs)
        self.assertIn("if (!s || s.layout !== o.layout) return null;", js)
        self.assertIn(": anpassen ? null : aktive || vorschauFarben(o, name);", js)
        self.assertIn("if (t.seite === o.seite && t.slot < farben.length) farben[t.slot] = fensterFarbe(t);", js)
        # die anderen (7.12. spät): Vorschau aus dem Zustand, freie Felder blass
        self.assertIn("const v = o && o.vorschau && o.vorschau[name];", js)
        self.assertIn("v.map((id) => (id ? fensterFarbe(kachelVon(o, id)) : FREI))", js)
        self.assertIn('if (fa === FREI) x.className = "frei";', js)
        self.assertIn("layKnopf(b, name, farbenVon(name));", js)
        self.assertIn("layKnopf(layHaupt, jetzt, farbenVon(jetzt));", js)
        self.assertIn("b.replaceChildren(ikon(name, farben));", js)
        # dieselben Knöpfe bei jedem Neuzeichnen (8.12. spät, test_ausblenden): nur umhängen, was sich ändert
        self.assertIn("kinderSetzen(lay, [layHaupt]);", js)
        self.assertIn("kinderSetzen(wahl, eintraege);", js)
        self.assertNotIn("wahl.replaceChildren(", js)
        # Favoriten: Farbfeld mit Nummer in der Farbe der Kachel, die sie öffnen; ein Arbeitsraum ohne
        self.assertIn("if (!raum) farbeSetzen(nr, farbeOk(fav.farbe));", js)
        self.assertNotIn(".innerHTML", js)

    def test_css(self):
        for regel in (".feld.farbig { --fx: var(--f); }", "body.leiste-hell .feld.farbig { --fx: var(--f-hell); }",
                      ".feld.farbig::before { background: var(--fx); }",
                      ".adr-farbe.farbig { background: var(--f); }",
                      "body.leiste-hell .adr-farbe.farbig { background: var(--f-hell); }",
                      ".fav .nr.farbig { background: var(--f); color: var(--f-z); }",
                      "body.leiste-hell .fav .nr.farbig { background: var(--f-hell); color: var(--f-z-hell); }",
                      ".ikon i.app { --feld: var(--app); }",
                      "body.leiste-hell .ikon i.app { --feld: var(--app-hell); }",
                      '.ikon i.app::before, .layouts button[aria-pressed="true"] .ikon i.app::before,\n'
                      '.layout-wahl button[aria-pressed="true"] .ikon i.app::before, '
                      '.layouts > button.haupt .ikon i.app::before { background: var(--feld); }',
                      ".ikon i.frei::before { opacity: .2; }"):
            self.assertIn(regel, self.css)
        self.assertIn("#dock button .ikon, #dock button svg { pointer-events: none; }", self.css)   # Ziel: der Knopf
        # aktive Aufteilung mit Ring in der Akzentfarbe (7.12. spät); "none" darf nicht in die Schattenliste
        self.assertIn("box-shadow: inset 0 0 0 2px var(--akzent-leiste), var(--aktiv-schatten);", self.css)
        self.assertNotIn("--aktiv-schatten: none", self.css)

    def test_menue_wie_die_knoepfe(self):
        # 10.12. (VM-Befund, test_leiste_farben): Das Menü der Aufteilungen liegt seit A3 nicht mehr in #layouts (es
        # öffnet über den Desktops im Kleinen). Jede Regel für die Knöpfe muss auch dort gelten, sonst fehlt der aktiven
        # Aufteilung ihr Ring und die Farben der Fenster sind blass.
        html = lesen("index.html")
        self.assertIn('<div id="layout-wahl" class="layout-wahl"', html)
        self.assertNotIn('<div id="layout-wahl" class="layout-wahl" role="group" data-t-label="leiste.layout_wahl" '
                         'hidden></div></div>', html)
        css = re.sub(r"/\*.*?\*/", "", self.css, flags=re.S)
        teile = [t.strip() for regel in re.findall(r"([^{}]+)\{", css) for t in regel.split(",")]
        knoepfe = [t for t in teile if ".layouts button" in t]
        self.assertGreaterEqual(len(knoepfe), 8, knoepfe)
        self.assertEqual([t for t in knoepfe if t.replace(".layouts button", ".layout-wahl button") not in teile], [])


class WenigerElemente(unittest.TestCase):
    """7.12. spät (Wunsch: weniger, dafür breitere Knöpfe): Stern nur bei einer Web-Seite, Netz nur mit etwas zu sagen."""

    def test_nur_wenn_es_etwas_zu_sagen_gibt(self):
        js = lesen("shell.js")
        self.assertIn("m.hidden = !merkbar;", js)
        self.assertIn('nb.hidden = n.art === "lan" && !!n.verbunden;', js)
        # ohne Favoriten und ohne Stern ist der Ort leer: weg, sonst zwei Striche nebeneinander (10.12.); vor dem frühen
        # return, denn der Stern hängt am Fokus, nicht an der Liste
        f = re.search(r"function renderFavoriten\(\) \{\n(.*?)\n  \}\n", js, re.S).group(1)
        zeile = '$("favoriten").hidden = !merkbar && f.liste.length === 0;'
        self.assertIn(zeile, f)
        self.assertLess(f.index(zeile), f.index("if (fk === favKey && !favNeu) return null;"))

    def test_schloss_vor_der_domain(self):
        html = lesen("index.html")
        self.assertIn('<span id="adr-domain" class="adr-domain"><svg class="schloss"', html)
        css = lesen("shell.css")
        self.assertIn(".adresse.unsicher .schloss { display: none; }", css)
        # unverschlüsselt: durchgestrichenes Schloss in Warnfarbe statt „http · “ (21.12., Befund D12)
        self.assertIn('<svg class="schloss-unsicher"', html)
        self.assertIn(".adresse.unsicher .schloss-unsicher { display: block; color: var(--warn); }", css)
        self.assertNotIn('content: "http', css)


class Anpassen(unittest.TestCase):
    def test_immer_da_ohne_teilung_blass(self):
        js = lesen("shell.js")
        self.assertIn('knopf.hidden = !o;', js)
        self.assertIn('knopf.setAttribute("aria-disabled", String(!moeglich));', js)
        self.assertIn('if ($("anpassen").getAttribute("aria-disabled") === "true") return;', js)
        self.assertIn('button[aria-disabled="true"]', lesen("shell.css"))


if __name__ == "__main__":
    unittest.main()
