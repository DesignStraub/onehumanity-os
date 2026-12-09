"""Texte der Leiste (8.12. abends, deine Rückmeldung: die Texte unten verwirrten und brachten nichts). Die Leiste zeigt
nur noch Fehler: keine Tipps beim Zeigen (bis 8.12. eine Blase über der Leiste, PLAN 3l), keine Hinweise der Apps
(seit 9.12. in der Suche unter der App), keine Bestätigungen. Geprüft am Quelltext: alle Texte in beiden Sprachen, jeder benutzte Text
vorhanden, keine Tipps und Erfolgsmeldungen mehr; die Fensterliste spricht nur mit der System-API."""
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
        # Namen der System-Kacheln in der Fensterliste ("system." + art)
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
        self.assertIn("return window.innerHeight - LEISTE_H >= 28;", self.js)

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


class Fensterliste(unittest.TestCase):
    def setUp(self):
        self.js, self.css, self.html = lesen("shell.js"), lesen("shell.css"), lesen("index.html")

    def test_nur_ueber_die_system_api(self):
        self.assertIn('befehl("kachel.zeigen", { id: id })', self.js)
        self.assertIn('befehl("kachel.tauschen", { id: z.id, mit: mit })', self.js)
        self.assertIn('api("DELETE", "/api/tiles/" + encodeURIComponent(id))', self.js)
        self.assertNotIn(".innerHTML", self.js)
        self.assertIn('<div id="kacheln" class="el kacheln" role="group" data-t-label="leiste.kacheln_gruppe" hidden>',
                      self.html)

    def test_namen_nur_als_text_domain_vorne_gekuerzt(self):
        self.assertIn("txt.textContent = info.name", self.js)
        self.assertIn("z.textContent = info.zeichen", self.js)
        self.assertIn('host = u.hostname.replace(/^www\\./, "");', self.js)   # Punycode wie die Adresse
        self.assertIn('vorneKuerzen(e, e.dataset.voll || "")', self.js)
        self.assertIn(".kachel.unsicher .k-t { color: var(--warn); }", self.css)              # http: warnfarben
        self.assertIn('b.classList.toggle("unsicher", info.unsicher);', self.js)

    def test_ziehen(self):
        self.assertRegex(self.js, r"const ZUG_AB = \d+;")
        self.assertIn("b.setPointerCapture(e.pointerId)", self.js)
        self.assertIn("if (kachelZug && kachelZug.aktiv) { zugEnde(null, true); return; }", self.js)   # Esc

    def test_stufen_fuer_schmale_bildschirme(self):
        stufen = re.search(r"const ENG = \[([^\]]*)\];", self.js).group(1)
        self.assertEqual(stufen.count("eng-"), 8)
        for k in ("body.eng-2 .kachel .k-t", "body.eng-3 .kachel .k-t", "body.eng-5 .kachel .k-t",
                  "body.eng-7 .kachel:not(.aktiv) .k-t", "body.eng-8 .kachel .k-t"):
            self.assertIn(k, self.css)


if __name__ == "__main__":
    unittest.main()
