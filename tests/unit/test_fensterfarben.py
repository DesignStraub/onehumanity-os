"""Farben für jedes Fenster (10.12., PLAN.md 3p, A1): Apps behalten ihre Farbe; Websites, installierte Apps,
Desktop-Programme, Dateien in der Ansicht und die Vorlage bekommen eine feste aus apps.PALETTE (SHA-256 ihres
Schlüssels). Die Leiste zeigt damit jedes Fenster als Farbfeld, ohne Logos und Namen."""
import os
import shutil
import tempfile
import unittest

from onehumanity_os import apps as A
from onehumanity_os import favorites as F
from tests.unit.test_core import Base

SYSTEM_URLS = {"notizen": lambda: "http://127.0.0.1:7777/notizen.html#token=n"}


class Palette(unittest.TestCase):
    def test_zwoelf_verschiedene(self):
        self.assertEqual(len(A.PALETTE), 12)
        self.assertEqual(len(set(A.PALETTE)), 12)
        for f in A.PALETTE:
            self.assertRegex(f, r"^#[0-9a-f]{6}$")

    def test_jede_hebt_sich_auf_der_leiste_ab(self):
        """Wie die Farben der Apps: auf jedem Grund der Leiste mindestens 3:1."""
        self.assertEqual(set(A.farbe_des_fensters("web", "https://x.example/")), {"farbe", "dunkel", "hell"})
        for f in A.PALETTE:
            for art, gruende in A.LEISTE_GRUND.items():
                v = A.auf_der_leiste(f, art)
                for grund in gruende:
                    self.assertGreaterEqual(A.kontrast(v, grund), A.MIN_KONTRAST, (f, art, grund))

    def test_keine_gleicht_einer_app(self):
        """Websites sollen nicht wie eine mitgelieferte App aussehen."""
        self.assertFalse(set(A.PALETTE) & {a["farbe"] for a in A.APPS})


class FarbeFuer(unittest.TestCase):
    def test_immer_dieselbe(self):
        self.assertEqual(A.farbe_fuer("zeit.de"), A.farbe_fuer("zeit.de"))
        self.assertIn(A.farbe_fuer("zeit.de"), A.PALETTE)
        self.assertIn(A.farbe_fuer(""), A.PALETTE)

    def test_verteilt(self):
        """Verschiedene Domains bekommen verschiedene Farben (nicht alle dieselbe)."""
        farben = {A.farbe_fuer("seite%d.example" % i) for i in range(60)}
        self.assertGreaterEqual(len(farben), 10)

    def test_feste_werte(self):
        """Gleich auf jedem Gerät und nach jedem Neustart: SHA-256, nicht Pythons hash()."""
        self.assertEqual(A.farbe_fuer("zeit.de"), "#05a2c2")
        self.assertEqual(A.farbe_fuer("programm:io.mpv.Mpv"), "#99d52a")

    def test_langer_schluessel(self):
        self.assertIn(A.farbe_fuer("x" * 100000), A.PALETTE)
        self.assertEqual(A.farbe_fuer("x" * 100000), A.farbe_fuer("x" * A.MAX_SCHLUESSEL))


class FarbeDesFensters(unittest.TestCase):
    def f(self, *args):
        return A.farbe_des_fensters(*args)["farbe"]

    def test_apps_behalten_ihre_farbe(self):
        self.assertEqual(A.farbe_des_fensters("notizen", "notizen:"),
                         {"farbe": "#ffb800", "dunkel": "#ffb800", "hell": "#a67800"})
        self.assertEqual(self.f("web", "https://cryptpad.fr/doc/"), "#2b579a")
        self.assertEqual(A.farbe_des_fensters("web", "https://cryptpad.fr/doc/")["dunkel"], "#7592bd")

    def test_website_nach_domain(self):
        z = self.f("web", "https://www.zeit.de/politik/")
        self.assertEqual(z, A.farbe_fuer("zeit.de"))
        self.assertEqual(self.f("web", "http://zeit.de/"), z)                 # http und https gleich, ohne www.
        self.assertEqual(self.f("web", "https://ZEIT.de:443/x?y#z"), z)       # Groß/klein, Port, Pfad egal
        self.assertEqual(self.f("web", "https://a.example/"), A.farbe_fuer("a.example"))
        self.assertEqual(self.f("web", "https://xn--mnchen-3ya.de/"), A.farbe_fuer("xn--mnchen-3ya.de"))

    def test_website_ohne_domain(self):
        for url in ("about:blank", "", None, "https://[::1"):
            self.assertEqual(self.f("web", url), A.farbe_fuer("web"), url)

    def test_installierte_app_programm_ansicht(self):
        self.assertEqual(self.f("app", "oneapp://spiel/", "spiel"), A.farbe_fuer("app:spiel"))
        self.assertEqual(self.f("app", "https://umgeleitet.example/", "spiel"), A.farbe_fuer("app:spiel"))
        self.assertEqual(self.f("programm", "programm:io.mpv.Mpv", "io.mpv.Mpv"), A.farbe_fuer("programm:io.mpv.Mpv"))
        self.assertEqual(self.f("ansicht", "ansicht:", "bild.png"), A.farbe_fuer("ansicht:bild.png"))
        self.assertEqual(self.f("app", "oneapp://spiel/"), A.farbe_fuer("art:app"))           # ohne Kennung

    def test_vorlage_nach_art(self):
        self.assertEqual(self.f("vorlage", "vorlage:"), A.farbe_fuer("art:vorlage"))

    def test_hell_und_dunkel_aus_der_palette(self):
        g = A.farbe_des_fensters("web", "https://a.example/")
        self.assertEqual(g["dunkel"], A.auf_der_leiste(g["farbe"], "dunkel"))
        self.assertEqual(g["hell"], A.auf_der_leiste(g["farbe"], "hell"))


class ImZustand(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.system_urls = dict(SYSTEM_URLS)

    def kachel(self, tid):
        return next(t for t in self.core.snapshot()["outputs"][0]["tiles"] if t["id"] == tid)

    def test_jede_kachel_hat_eine_farbe(self):
        n = A.oeffnen(self.core, "notizen")["id"]
        w = self.open("https://www.zeit.de/")
        self.map_all()
        self.assertEqual(self.kachel(n)["farbe"]["farbe"], "#ffb800")
        self.assertEqual(self.kachel(w)["farbe"]["farbe"], A.farbe_fuer("zeit.de"))
        self.assertNotIn("app_farbe", self.kachel(w))                    # app_farbe bleibt nur für Apps

    def test_folgt_der_aktuellen_adresse(self):
        w = self.open("https://a.example/")
        t = self.core.tiles[w]
        t.proc.on_url(t.proc, "https://b.example/weiter")
        self.assertEqual(self.kachel(w)["farbe"]["farbe"], A.farbe_fuer("b.example"))
        t.proc.on_url(t.proc, "https://cryptpad.fr/sheet/#/2/sheet/edit/x/")
        self.assertEqual(self.kachel(w)["farbe"]["farbe"], "#1f7244")    # Tabelle


class Favoriten(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        self.f = F.Favorites(self.d)

    def test_farbe_wie_die_kachel(self):
        self.f.add_tile("https://www.zeit.de/")
        self.f.add_workspace("arbeit")
        liste = self.f.state()["liste"]
        self.assertEqual(liste[0]["farbe"], A.farbe_des_fensters("web", "https://www.zeit.de/"))
        self.assertIsNone(liste[1]["farbe"])
        self.assertNotIn("farbe", self.f.list()[0])                      # nur im Zustand, nicht in der Datei
        with open(os.path.join(self.d, F.FILENAME), encoding="utf-8") as fh:
            self.assertNotIn("farbe", fh.read())

    def test_programm(self):
        self.assertEqual(F.farbe_von({"typ": "programm", "kennung": "io.mpv.Mpv"}),
                         A.farbe_des_fensters("programm", "programm:io.mpv.Mpv", "io.mpv.Mpv"))


if __name__ == "__main__":
    unittest.main()
