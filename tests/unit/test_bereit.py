"""Vorschlag 10 (PLAN.md 3l): Das Fenster einer System-Kachel wird erst sichtbar, wenn ihre Seite "bereit" meldet.

Bis dahin liegt es unsichtbar (Deckkraft 0) in seinem Feld; beim Wechsel auf einen neuen Desktop bleibt der bisherige
so lange sichtbar. Höchstens bis desktop_bis (DESKTOP_WARTET_S nach dem Start), dann auch ohne "bereit"."""
import http.client
import json
import os
import re
import threading
import unittest

from onehumanity_os import commands
from onehumanity_os.core import ANSICHT, SYSTEM_ARTEN, UNSICHTBAR
from onehumanity_os.server import STATIC, Api, TcpServer
from tests.unit.test_core import Base
from tests.unit.test_server import SHELL, free_port

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")

VOLL = (0, 0, 1280, 748)
LINKS, RECHTS = (0, 0, 640, 748), (640, 0, 640, 748)


class Hilfe(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.einstellungen_url = lambda: "http://127.0.0.1:7777/einstellungen#token=e"
        self.core.system_urls["notizen"] = lambda: "http://127.0.0.1:7777/notizen#token=n"

    def system(self, art):
        tid = self.core.open_tile(None, art=art)["id"]
        self.map_all()
        return tid

    def win(self, tid):
        return self.core.tiles[tid].win

    def sichtbar(self):
        return sorted(t["id"] for t in self.core.snapshot()["outputs"][0]["tiles"] if t["visible"])

    def ebene(self):
        return self.core._ebene_bild()["ausgaben"]["OUT-1"]

    def frist_vorbei(self, tid):
        self.core.tiles[tid].desktop_bis = 0.0
        if self.core._desktop_timer is not None:
            self.core._desktop_timer.cancel()
        self.core._desktop_ablauf()


class Bereit(Hilfe):
    def test_neuer_desktop_wartet_auf_bereit(self):
        self.core.set_layout("OUT-1", "full")
        a = self.open("https://a.example/")
        with self.ohne_wachsen():
            e = self.system("einstellungen")
        t = self.core.tiles[e]
        # Fenster da, Seite noch nicht bereit: unsichtbar in seinem Feld über A; A und sein Desktop bleiben sichtbar
        self.assertEqual(self.core.focused_tile, e)
        self.assertEqual((t.applied, self.rect(e)), ((VOLL, UNSICHTBAR), VOLL))
        self.assertIn(self.win(e), self.comp.unsichtbar)
        self.assertNotIn(self.win(a), self.comp.hidden)
        self.assertEqual(self.sichtbar(), [a])
        self.assertEqual(self.ebene()["kacheln"], [list(VOLL)])         # Ecken nur für A
        self.assertIsNotNone(self.core._desktop_timer)                    # spätestens zu desktop_bis
        n = len(self.comp.folge)
        self.assertTrue(self.core.kachel_bereit("einstellungen"))
        # In einem Schritt: E sichtbar (erst zeigen), dann A versteckt
        self.assertEqual(self.comp.folge[n:], [("zeigen", self.win(e)), ("verstecken", self.win(a))])
        self.assertNotIn(self.win(e), self.comp.unsichtbar)
        self.assertEqual((t.applied, self.sichtbar()), ((VOLL, True), [e]))
        self.assertFalse(self.core.kachel_bereit("einstellungen"))        # nichts wartet mehr

    def test_sways_fokus_waehrend_die_seite_laedt(self):
        """Befund 8.12.: Nach einem Klick in die Leiste hält sie als Ebene die Tastatur. Legt Sway dann das Fenster einer
        neuen Kachel in den Scratchpad, gibt es die Tastatur ab und fokussiert das vorige Fenster (A). Das ist keine Wahl
        des Nutzers: E bleibt gewählt, bekommt die Tastatur zurück, und mit „bereit“ wird ihr Desktop sichtbar."""
        self.core.set_layout("OUT-1", "full")
        a = self.open("https://a.example/")
        with self.ohne_wachsen():
            e = self.system("einstellungen")                               # [a] [e]: E lädt unsichtbar über A
        self.assertEqual((self.core.focused_tile, self.comp.focused), (e, self.win(e)))
        self.core.on_window_focus(self.win(a))                              # Sways Fokus beim Abgeben der Ebene
        self.assertEqual((self.core.focused_tile, self.comp.focused), (e, self.win(e)))
        self.assertEqual(self.sichtbar(), [a])
        self.core.kachel_bereit("einstellungen")
        self.assertEqual((self.sichtbar(), self.comp.focused), ([e], self.win(e)))
        self.assertIn(self.win(a), self.comp.hidden)

    def test_klick_waehrend_die_seite_im_freien_feld_laedt(self):
        """Ohne Wechsel des Desktops zählt ein Klick auf eine andere Kachel sofort, auch wenn E noch lädt."""
        self.core.set_layout("OUT-1", "halves")
        a = self.open("https://a.example/")
        e = self.system("einstellungen")                                   # rechts, unsichtbar
        self.core.on_window_focus(self.win(a))
        self.assertEqual(self.core.focused_tile, a)
        self.core.kachel_bereit("einstellungen")
        self.assertEqual((self.core.focused_tile, self.sichtbar()), (a, sorted([a, e])))

    def test_nach_der_frist_zaehlt_der_fokus_wieder(self):
        """Wartet der Wechsel nicht mehr (Frist vorbei), gilt Sways Fokus wieder wie vorher."""
        self.core.set_layout("OUT-1", "full")
        a = self.open("https://a.example/")
        e = self.system("einstellungen")
        self.frist_vorbei(e)                                                # E sichtbar, A verdeckt
        self.core.set_layout("OUT-1", "halves")                             # [a e] auf einem Desktop
        self.core.on_window_focus(self.win(a))
        self.assertEqual(self.core.focused_tile, a)

    def test_ohne_bereit_nach_der_frist_sichtbar(self):
        self.core.set_layout("OUT-1", "full")
        a = self.open("https://a.example/")
        with self.ohne_wachsen():
            e = self.system("einstellungen")
        self.assertIn(self.win(e), self.comp.unsichtbar)
        with self.assertLogs("onehumanity_os.core", "INFO") as log:
            self.frist_vorbei(e)
        self.assertNotIn(self.win(e), self.comp.unsichtbar)
        self.assertIn(self.win(a), self.comp.hidden)
        self.assertEqual(self.sichtbar(), [e])
        self.assertTrue(any("nicht „bereit“ gemeldet" in z for z in log.output), log.output)

    def test_freies_feld_auf_dem_sichtbaren_desktop(self):
        self.core.set_layout("OUT-1", "halves")
        a = self.open("https://a.example/")
        e = self.system("einstellungen")
        # Kein Wechsel des Desktops: E liegt unsichtbar rechts, die Ebene zeichnet dort den Rand eines ladenden Feldes
        self.assertEqual(self.sichtbar(), sorted([a, e]))
        self.assertEqual((self.core.tiles[e].applied, self.rect(a)), ((RECHTS, UNSICHTBAR), LINKS))
        self.assertEqual(self.ebene()["laden"], [list(RECHTS)])
        self.assertEqual(self.ebene()["kacheln"], [list(LINKS)])
        self.assertIsNone(self.ebene()["fokus"])                          # nur eine wirklich sichtbare Kachel
        self.core.kachel_bereit("einstellungen")
        self.assertEqual(self.core.tiles[e].applied, (RECHTS, True))
        self.assertNotIn("laden", self.ebene())
        self.assertEqual(sorted(self.ebene()["kacheln"]), sorted([list(LINKS), list(RECHTS)]))

    def test_web_kachel_wartet_nie(self):
        self.core.set_layout("OUT-1", "full")
        self.open("https://a.example/")
        with self.ohne_wachsen():
            b = self.open("https://b.example/")
        self.assertTrue(self.core.tiles[b].bereit)
        self.assertEqual(self.comp.unsichtbar, set())
        self.assertEqual((self.core.tiles[b].applied, self.sichtbar()), ((VOLL, True), [b]))
        self.assertFalse(self.core.kachel_bereit("web"))

    def test_bereit_vor_dem_fenster(self):
        """Meldet die Seite, bevor der Daemon ihr Fenster kennt, erscheint es gleich sichtbar."""
        self.core.set_layout("OUT-1", "full")
        a = self.open("https://a.example/")
        with self.ohne_wachsen():
            e = self.core.open_tile(None, art="einstellungen")["id"]
        self.assertTrue(self.core.kachel_bereit("einstellungen"))
        self.assertEqual(self.sichtbar(), [a])                            # wartet noch aufs Fenster
        self.map_all()
        self.assertNotIn(self.win(e), self.comp.unsichtbar)
        self.assertEqual(self.sichtbar(), [e])

    def test_aelteste_wartende_derselben_art(self):
        self.core.set_layout("OUT-1", "halves")
        n1 = self.system("notizen")
        n2 = self.system("notizen")
        self.core.tiles[n2].desktop_bis = self.core.tiles[n1].desktop_bis + 0.5
        self.assertTrue(self.core.kachel_bereit("notizen"))
        self.assertEqual((self.core.tiles[n1].bereit, self.core.tiles[n2].bereit), (True, False))
        self.assertFalse(self.core.kachel_bereit("einstellungen"))        # andere Art: keine wartet
        self.assertTrue(self.core.kachel_bereit("notizen"))
        self.assertEqual(self.comp.unsichtbar, set())

    def test_neustart_wartet_wieder(self):
        self.core.set_layout("OUT-1", "full")
        e = self.system("einstellungen")
        self.core.kachel_bereit("einstellungen")
        t = self.core.tiles[e]
        self.assertTrue(t.bereit)
        self.core._start_tile(t)                                          # z. B. nach einem Absturz
        self.assertFalse(t.bereit)

    def test_wechsel_weg_versteckt_und_zurueck_sichtbar(self):
        """Wechselt der Nutzer weg, solange E unsichtbar wartet, wird es versteckt; zurück erst mit "bereit"."""
        self.core.set_layout("OUT-1", "full")
        a = self.open("https://a.example/")
        with self.ohne_wachsen():
            e = self.system("einstellungen")
        self.core.focus_tile(a)
        self.assertIn(self.win(e), self.comp.hidden)
        self.assertEqual(self.sichtbar(), [a])
        self.core.focus_tile(e)
        self.assertIn(self.win(e), self.comp.unsichtbar)                  # wartet weiter, A bleibt
        self.assertNotIn(self.win(a), self.comp.hidden)
        self.core.kachel_bereit("einstellungen")
        self.assertEqual(self.sichtbar(), [e])


class Route(Hilfe):
    """POST /api/bereit: nur die Rollen der System-Kacheln, ohne Body, auch gesperrt und während der Einrichtung."""

    def setUp(self):
        Hilfe.setUp(self)
        self.api = Api(self.core, None, commands.build(self.core, None, None))

    def post(self, rolle, method="POST"):
        return self.api.handle(method, "/api/bereit", {}, {}, rolle)

    def test_system_kachel_meldet(self):
        self.core.set_layout("OUT-1", "full")
        self.open("https://a.example/")
        with self.ohne_wachsen():
            e = self.system("einstellungen")
        self.assertEqual(self.post("einstellungen"), (200, {"wartete": True}))
        self.assertEqual(self.sichtbar(), [e])
        self.assertEqual(self.post("einstellungen"), (200, {"wartete": False}))    # z. B. Seite neu geladen

    def test_genau_die_arten_die_warten_duerfen_melden(self):
        """Jede Art, die beim Start wartet, darf melden (sonst stünde jedes Öffnen 1,5 s), keine andere Rolle."""
        melden = sorted(r for r, erlaubt in self.api.role_routes.items() if self.api.post_bereit in erlaubt)
        self.assertEqual(melden, sorted(list(SYSTEM_ARTEN) + [ANSICHT]))
        for art in melden:
            self.assertEqual(self.post(art), (200, {"wartete": False}), art)
        for rolle in ("suche", "sperre", "einrichtung", "hinweis"):
            st, out = self.post(rolle)
            self.assertEqual((st, out["error"]["code"]), (403, "forbidden"), rolle)
        self.assertEqual(self.post("shell"), (200, {"wartete": False}))             # die Leiste darf alles
        self.assertEqual(self.post("einstellungen", "GET")[0], 405)

    def test_auch_gesperrt_und_in_der_einrichtung(self):
        self.core.set_layout("OUT-1", "full")
        self.system("einstellungen")
        self.system("notizen")
        self.core.gesperrt = True
        self.assertEqual(self.post("einstellungen"), (200, {"wartete": True}))
        self.core.gesperrt, self.core.einrichtung = False, True
        self.assertEqual(self.post("notizen"), (200, {"wartete": True}))

    def test_ueber_http_wie_bereit_js(self):
        """Wie die Seite: POST ohne Body und ohne Content-Type, Token der Rolle im Header."""
        self.core.set_layout("OUT-1", "full")
        e = self.system("einstellungen")
        port = free_port()
        self.core.api_port = port
        token = "e" * 43
        srv = TcpServer(port, {"shell": SHELL, "einstellungen": token}, self.api, SHELL_DIR)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("POST", "/api/bereit", headers={"Host": "127.0.0.1:%d" % port, "X-OneHumanity-Token": token,
                                                  "Origin": "http://127.0.0.1:%d" % port})
        r = c.getresponse()
        self.assertEqual((r.status, json.loads(r.read())), (200, {"wartete": True}))
        c.close()
        self.assertEqual(self.sichtbar(), [e])


class Seiten(unittest.TestCase):
    """shell/bereit.js: vom Daemon ausgeliefert, in jeder System-Seite vor ihrem Skript, und jede Seite meldet."""
    SEITEN = sorted(list(SYSTEM_ARTEN) + [ANSICHT])

    def lesen(self, name):
        with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
            return f.read()

    def test_ausgeliefert(self):
        self.assertEqual(STATIC["/bereit.js"], ("bereit.js", "text/javascript; charset=utf-8"))
        js = self.lesen("bereit.js")
        self.assertIn('fetch("/api/bereit", { method: "POST", headers: { "X-OneHumanity-Token": token }', js)
        # erst mit Stylesheets (höchstens 1 s warten), laufende Übergänge beendet, dann ein Bild und senden
        # (Befund 8.12.: das erste Bild der Einstellungen zeigte noch Übergänge vom Grundstil des Browsers)
        self.assertIn("Array.prototype.every.call(document.querySelectorAll('link[rel=\"stylesheet\"]'), (l) => l.sheet)",
                      js)
        self.assertIn("nachStil(performance.now() + 1000);", js)
        self.assertIn("if (!stileDa() && performance.now() < bis) {", js)
        self.assertIn("uebergaengeBeenden();\n      requestAnimationFrame(senden);", js)
        self.assertIn("if (a instanceof window.CSSTransition) {", js)          # nur Übergänge, keine Animationen
        self.assertNotIn("CSSAnimation", js)

    def test_jede_system_seite(self):
        for art in self.SEITEN:
            skripte = re.findall(r'<script src="/([a-z]+)\.js" defer></script>', self.lesen(art + ".html"))
            # nach neuladen.js (setzt das Fragment nach F5 wieder ein, test_neuladen) zuerst: liest das Token, bevor die
            # Seite es aus der Adresse entfernt
            self.assertEqual(skripte[:2], ["neuladen", "bereit"], art)
            self.assertEqual(skripte[-1], art, art)
            js = self.lesen(art + ".js")
            self.assertRegex(js, r"window\.Bereit\.(melden|sofort)\(\)", art)

    def test_einstellungen_erst_mit_bereich(self):
        """Einstellungen (8.12.): Werte und gezeigter Bereich kommen mit eigenen Abfragen. Gemeldet wird erst, wenn
        beides gezeichnet ist, sonst zeigte das erste Bild womöglich nur die Liste der Bereiche."""
        js = self.lesen("einstellungen.js")
        self.assertIn("if (werteGezeichnet && aktiv) window.Bereit.melden();", js)
        self.assertEqual(js.count("window.Bereit.melden()"), 1)
        zeige = re.search(r"\n  function zeigeBereich\(n, fokus\) \{\n(.*?)\n  \}\n", js, re.S).group(1)
        self.assertTrue(zeige.rstrip().endswith("bereitWennFertig();"), zeige[-200:])
        laden = re.search(r"\n  async function laden\(\) \{\n(.*?)\n  \}\n", js, re.S).group(1)
        self.assertRegex(laden, r"werteGezeichnet = true;[^\n]*\n    bereitWennFertig\(\);\s*\Z")

    def test_andere_seiten_nicht(self):
        for name in ("index", "suche", "sperre", "einrichtung", "hinweis"):
            self.assertNotIn("bereit.js", self.lesen(name + ".html"), name)


if __name__ == "__main__":
    unittest.main()
