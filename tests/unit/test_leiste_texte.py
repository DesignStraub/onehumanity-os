"""Texte der Leiste (8.12. abends, deine Rückmeldung: die Texte unten verwirrten und brachten nichts). Die Leiste zeigt
nur noch Fehler: keine Tipps beim Zeigen (bis 8.12. eine Blase über der Leiste, PLAN 3l), keine Hinweise der Apps
(seit 9.12. in der Suche unter der App), keine Bestätigungen. Geprüft am Quelltext: alle Texte in beiden Sprachen, jeder benutzte Text
vorhanden, keine Tipps und Erfolgsmeldungen mehr; die Desktops im Kleinen (seit 10.12., statt der Fensterliste)
sprechen nur mit der System-API."""
import os
import re
import unittest

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")


def lesen(name):
    with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
        return f.read()


def ohne_kommentare(q):
    """Quelltext ohne Kommentare (// bis Zeilenende nach Leerraum, /* … */, <!-- … -->): geprüft wird der Code."""
    q = re.sub(r"/\*.*?\*/", "", q, flags=re.S)
    q = re.sub(r"<!--.*?-->", "", q, flags=re.S)
    return re.sub(r"(^|\s)//[^\n]*", r"\1", q)


def texte():
    """(shell.js, {Schlüssel: Text} Deutsch, {Schlüssel: Text} Englisch)"""
    js = lesen("shell.js")
    teil = js.split("window.Texte.dazu({", 1)[1].split("\n  });", 1)[0]
    de, en = teil.split("\n  }, {", 1)
    muster = re.compile(r'"([a-z_0-9]+\.[a-z_0-9.]+)": "((?:[^"\\]|\\.)*)"')      # auch mehrere je Zeile
    return js, dict(muster.findall(de)), dict(muster.findall(en))


class Texte(unittest.TestCase):
    def test_alle_texte_der_leiste_in_beiden_sprachen(self):
        _js, de, en = texte()
        self.assertGreater(len(de), 50)
        self.assertEqual(sorted(set(de) - set(en)), [])
        self.assertEqual(sorted(set(en) - set(de)), [])

    def test_jeder_benutzte_text_vorhanden(self):
        js, de, _en = texte()
        benutzt = set(re.findall(r'\bT\("([a-z_0-9]+\.[a-z_0-9.]+)"', js))
        benutzt |= set(re.findall(r'data-t(?:-title|-label)?="([a-z_0-9]+\.[a-z_0-9.]+)"', lesen("index.html")))
        self.assertGreater(len(benutzt), 30)
        self.assertEqual(sorted(benutzt - set(de)), [])
        # Namen der System-Kacheln (zum Vorlesen in den Desktops, "system." + art)
        for art in ("vorlage", "dateien", "einstellungen", "notizen", "rechner", "store", "inbox", "ansicht"):
            self.assertIn("system." + art, de)


class OhneTexte(unittest.TestCase):
    def setUp(self):
        self.js, self.css, self.html = (ohne_kommentare(lesen(n)) for n in ("shell.js", "shell.css", "index.html"))

    def test_keine_tipps(self):
        for name, q in (("shell.js", self.js), ("shell.css", self.css), ("index.html", self.html),
                        ("texte.js", ohne_kommentare(lesen("texte.js")))):
            self.assertFalse("tipp" in q.lower(), name)           # kein #tipp, kein data-tipp, kein leiste.tipp
        # Der Raum über der Leiste (cog ab Patch 0009) bleibt: durchsichtig, ohne Klicks
        self.assertIn("return senkrecht() ? window.innerWidth - LEISTE_B >= 28 : window.innerHeight - LEISTE_H >= 28;",
                      self.js)

    def test_keine_bestaetigungen_und_keine_hinweise_der_apps(self):
        self.assertIn("async function act(fn) {", self.js)
        self.assertIsNone(re.search(r"\bact\([^;]*\)\s*,\s*T\(", self.js))  # kein Text nach Erfolg
        for k in ("state.meldung", '"ok"', "anpassen.gespeichert", "leiste.neustart_laeuft", "leiste.aus_laeuft"):
            self.assertFalse(k in self.js, k)
        self.assertFalse(".msg.ok" in self.css)
        # Fehler bleiben: warnfarben, nach 6 s weg
        self.assertIn("msg(e.message);", self.js)
        self.assertIn("msgTimer = setTimeout(() => msg(\"\"), 6000);", self.js)

    def test_hover_ruht(self):
        # cog meldet WebKit nicht immer, wenn der Zeiger die Leiste verlässt: nach ZEIGER_RUHE_MS kein Hover mehr
        self.assertRegex(self.js, r"ZEIGER_RUHE_MS = \d+;")
        self.assertIn("zeigerRuhe = setTimeout(hoverRuhe, ZEIGER_RUHE_MS)", self.js)
        self.assertIn('document.documentElement.addEventListener("mouseleave", hoverRuhe);', self.js)


class Ansicht(unittest.TestCase):
    """Seit 10.12. (PLAN.md 3p) keine Fensterliste mit Namen mehr: Jedes Fenster ist ein Farbfeld in den Desktops im
    Kleinen, das aktive steht mit Farbe, Zurück, Domain und Schließen in der Mitte. Namen nur zum Vorlesen."""

    def setUp(self):
        self.js, self.css, self.html = lesen("shell.js"), lesen("shell.css"), lesen("index.html")

    def test_nur_ueber_die_system_api(self):
        for aufruf in ('befehl("kachel.zeigen", { id: id })', 'befehl("kachel.tauschen", { id: z.id, mit: mit })',
                       'api("DELETE", "/api/tiles/" + encodeURIComponent(id))', 'befehl("kachel.zurueck", { id: id })',
                       'befehl("suche.feld", { feld: nr, ausgabe: output })',
                       'api("POST", "/api/tiles/" + encodeURIComponent(z.id) + "/move", { output: output, slot: feld })'):
            self.assertIn(aufruf, self.js)
        self.assertNotIn("leiste.vorschau", self.js)     # seit 11.12. keine Vorschau auf dem Bildschirm (PLAN.md 3u)
        self.assertNotIn(".innerHTML", self.js)
        self.assertNotIn('id="kacheln"', self.html)
        self.assertIn('<div id="desktops" class="el desktops" role="group" data-t-label="leiste.desktops" hidden></div>',
                      self.html)

    def test_namen_nur_als_text_domain_vorne_gekuerzt(self):
        self.assertIn('b = el("button", { type: "button", className: "feld" });', self.js)     # Feld ohne Text
        self.assertIn('b.setAttribute("aria-label", name);', self.js)
        self.assertIn('host = u.hostname.replace(/^www\\./, "");', self.js)   # Punycode wie früher die Adresse
        self.assertIn('vorneKuerzen($("adresse-text"), adrText);', self.js)
        self.assertIn('e.textContent = "…" + text.slice(lo);', self.js)
        self.assertIn(".adresse.unsicher .adr-domain { color: var(--warn); }", self.css)        # http: warnfarben
        self.assertIn('a.classList.toggle("unsicher", info.unsicher);', self.js)

    def test_ziehen(self):
        self.assertRegex(self.js, r"const ZUG_AB = \d+;")
        self.assertIn("b.setPointerCapture(e.pointerId)", self.js)
        self.assertIn("if (feldZug && feldZug.aktiv) { feldZugEnde(null, true); return; }", self.js)   # Esc
        # eben gezogen: der folgende Klick holt das Fenster nicht nach vorn
        self.assertIn("if (zugGerade) {", self.js)

    def test_stufen_fuer_schmale_bildschirme(self):
        stufen = re.search(r"const ENG = \[([^\]]*)\];", self.js).group(1)
        self.assertEqual(stufen.count("eng-"), 8)
        for k in ("body.eng-1 .uhr-datum { display: none; }", "body.eng-2 .adr-domain { max-width: 150px; }",
                  "body.eng-3 .adr-domain { max-width: 100px; }", "body.eng-6 .favs { display: none; }",
                  "body.eng-7 .adr-domain { display: none; }"):
            self.assertIn(k, self.css)


if __name__ == "__main__":
    unittest.main()
