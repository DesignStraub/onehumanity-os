"""Dateien: Auswahl auf einen Ordner ziehen (7.12., neu 8.12., PLAN 3l). Die Seite zieht selbst mit Zeiger-Ereignissen
(WPE kennt kein Ziehen und Ablegen von HTML); sie nutzt nur Befehle, die die Rolle "dateien" hat. Der Ablauf selbst ist
im VM-Test geprüft (tests/vm/test_dateien_ziehen.py, test_dateien_neu.py); hier die Regeln im Quelltext."""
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
        # jeder Befehlsname im Skript (auch die, die bewegen() je nach Art wählt) gehört zur Rolle
        namen = set(re.findall(r'"((?:datei|ordner|papierkorb)\.[a-z]+)"', self.js))
        self.assertLessEqual(namen, server.DATEIEN_BEFEHLE)
        # im Modus Auswählen (Dateiauswahl, K4, Rolle "dateiwahl") nur deren Befehle
        wahl = set(re.findall(r'"(dateiwahl\.[a-z]+)"', self.js))
        self.assertEqual(wahl, server.DATEIWAHL_BEFEHLE)
        self.assertEqual(set(re.findall(r'befehl\("([a-z_.]+)"', self.js)), namen | wahl)
        # der Zug selbst ruft direkt nur das Hinausziehen (Vorschlag 5); Verschieben und Löschen gehen über
        # dieselben Wege wie die Knöpfe
        self.assertEqual(set(re.findall(r'befehl\("([a-z_.]+)"', self.teil)), {"datei.ziehen", "datei.ablegen"})
        self.assertIn('if (li.dataset.korb) inDenKorb(l);', self.teil)
        self.assertIn('bewegen(e.ctrlKey || e.altKey ? "kopieren" : "verschieben", l, li.dataset.ordner)', self.teil)

    def test_klick_bleibt_klick(self):
        # erst ab einem Weg wird aus dem Druck ein Zug; nur die linke Taste, keine Berührung (die scrollt)
        self.assertRegex(self.teil, r"const ZUG_AB_PX = [4-9];")
        self.assertIn('e.button !== 0 || e.pointerType === "touch"', self.teil)
        # im Papierkorb lässt sich nichts ziehen (Wiederherstellen hat einen eigenen Knopf)
        self.assertIn('if (artDerAnsicht() !== "korb") zugStart(e, key);', self.js)
        # ein Zug, der war, wählt danach nichts mehr (sein click)
        self.assertIn("if (!li || gezogen) return;", self.js)

    def test_ziele(self):
        # der Papierkorb über eine eigene Kennzeichnung (ein Ordner darf "papierkorb" heißen); nie der Ordner, in dem
        # schon alles liegt, nie ein Ordner, der selbst mitgeht (oder darin liegt)
        self.assertIn('if (wert === KORB) li.dataset.korb = "1";', self.js)
        self.assertIn("if (zug.liste.every((e) => e.ordner === p)) return null;", self.teil)
        self.assertIn('if (zug.liste.some((e) => e.art === "ordner" && liegtIn(p, e.pfad))) return null;', self.teil)
        # in den Papierkorb nur, was sich ändern lässt (nicht der Eingang)
        self.assertIn("if (li.dataset.korb) return zug.liste.every(aenderbar) ? li : null;", self.teil)

    def test_cog_meldet_keine_gedrueckte_taste(self):
        # cog setzt bei Bewegungen keine Tasten (buttons == 0): darauf darf der Zug nicht achten
        self.assertNotIn("e.buttons", self.teil.split("document.addEventListener(\"pointermove\"", 1)[1]
                         .split("});", 1)[0].replace("Nicht e.buttons prüfen", ""))
        for ende in ('"pointerup"', '"pointercancel", zugEnde', '"blur", zugEnde', 'e.key === "Escape"'):
            self.assertIn(ende, self.teil)

    def test_waehrend_des_zugs_nicht_neu_zeichnen(self):
        self.assertIn("if (zug && zug.geist) { nachZug = true; return; }", self.js)

    def test_hinaus_nur_eine_datei(self):
        # aus der Kachel hinaus (Vorschlag 5) nur eine einzelne Datei: Ordner und mehrere kennt datei.ablegen nicht
        self.assertIn('zug.liste.length === 1 && zug.liste[0].art === "datei"', self.teil)

    def test_ohne_textauswahl(self):
        # cogs Markieren (Patch 0011) wählt beim Ziehen Text, wo die Seite es nicht abstellt: in der ganzen
        # Bedienung aus, nur Eingabefelder und Text in der Vorschau lassen sich markieren
        css = lesen("dateien.css")
        self.assertIn("#app, #menue, #dialog, #blick { -webkit-user-select: none; user-select: none; }", css)
        self.assertIn("pointer-events: none", css.split(".geist {", 1)[1].split("}", 1)[0])


class Sicherheit(unittest.TestCase):
    def test_kein_html_aus_daten(self):
        js = lesen("dateien.js")
        for verboten in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
            self.assertNotIn(verboten, js)

    def test_endgueltig_nur_nach_rueckfrage(self):
        js = lesen("dateien.js")
        for befehl, f in (("papierkorb.entfernen", "async function endgueltig("),
                          ("papierkorb.leeren", "async function leeren(")):
            koerper = js.split(f, 1)[1].split("\n  }\n", 1)[0]
            self.assertIn(befehl, koerper)
            vor = koerper.split(befehl, 1)[0]
            self.assertIn("await frage(", vor)
            self.assertIn("if (!ok) return;", vor.replace("if (ok) await tun(", "if (!ok) return;"))
        self.assertEqual(js.count('"papierkorb.entfernen"') + js.count('"papierkorb.leeren"'), 2)


class Tasten(unittest.TestCase):
    def test_enter_schliesst_nur_den_dialog(self):
        """Befund 8.12. (VM-Test test_dateien_kopieren): Enter in der Ordnerauswahl von „Kopieren nach …“ schloss den
        Dialog, dann nahm die Liste dasselbe Enter als „Öffnen“. Die Datei wurde kopiert und zusätzlich in einer
        Ansicht geöffnet. Handler, die auf eine Taste hin den Dialog oder das Feld schließen, reichen sie nicht weiter."""
        js = lesen("dateien.js")
        auswahl = js.split("ul.onkeydown = (e) => {", 1)[1].split("\n    };", 1)[0]
        enter = auswahl.split('e.key === "Enter"', 1)[1]
        self.assertIn("e.stopPropagation();", enter)
        self.assertLess(enter.index("e.stopPropagation();"), enter.index("los();"))
        feld = js.split('feld.addEventListener("keydown", (e) => {', 1)[1].split("\n    });", 1)[0]
        self.assertTrue(feld.strip().startswith("e.stopPropagation();"), feld)


if __name__ == "__main__":
    unittest.main()
