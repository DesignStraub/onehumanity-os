"""G: mitgelieferte Apps – Katalog, Öffnen, Notizen (Textdateien in ~/Dateien/Notizen), Freitext-Parameter,
Rechte der App-Seiten und die Größe der Suche über kleinen Kacheln."""
import os
import re
import shutil
import stat
import tempfile
import time
import unittest

from onehumanity_os import apps as A
from onehumanity_os import commands
from onehumanity_os import dateien as D
from onehumanity_os import notizen as N
from onehumanity_os.commands import Param
from onehumanity_os.compositor import Output
from onehumanity_os.core import BAR_HEIGHT, SUCHE_MIN, SYSTEM_ARTEN, ApiError
from onehumanity_os.server import NOTIZEN_BEFEHLE, Api
from onehumanity_os.urlcheck import check_url
from tests.unit.test_core import Base

SYSTEM_URLS = {"notizen": lambda: "http://127.0.0.1:7777/notizen#token=n",
               "rechner": lambda: "http://127.0.0.1:7777/rechner#token=r"}


class Katalog(unittest.TestCase):
    def test_eintraege(self):
        self.assertEqual(len(set(A.NAMEN)), len(A.APPS))
        for a in A.APPS:
            self.assertRegex(a["name"], r"^[a-z]+$")
            self.assertTrue(a["titel"] and a["beschreibung"] and a["zeichen"], a["name"])
            self.assertRegex(a["farbe"], r"^#[0-9a-f]{6}$")
            self.assertNotEqual("url" in a, "art" in a, a["name"])          # genau eines von beiden
            if "art" in a:
                self.assertIn(a["art"], SYSTEM_ARTEN)
            else:
                self.assertTrue(a["url"].startswith("https://"), a["name"])
                self.assertEqual(check_url(a["url"]), a["url"])

    def test_katalog_ohne_interne_felder(self):
        k = A.katalog()
        self.assertEqual([a["name"] for a in k], list(A.NAMEN))
        for a in k:
            self.assertLessEqual(set(a), {"name", "titel", "beschreibung", "farbe", "zeichen", "hinweis"})

    def test_katalog_traegt_den_hinweis(self):
        """Seit 9.12. zeigt die Suche den Hinweis unter der App (PLAN.md 3m): Katalog und Suchquellen tragen ihn."""
        k = {a["name"]: a for a in A.katalog()}
        self.assertEqual(k["dokument"]["hinweis"], A.HINWEIS_CRYPTPAD)
        self.assertEqual(k["whiteboard"]["hinweis"], A.HINWEIS_RAM)
        for name in ("notizen", "karten", "wikipedia", "rechner"):
            self.assertNotIn("hinweis", k[name], name)
        q = {a["name"]: a for a in A.suchquellen()}
        self.assertEqual(q["tabelle"]["hinweis"], A.HINWEIS_CRYPTPAD)
        self.assertNotIn("hinweis", q["karten"])

    def test_stichwoerter(self):
        s = A.stichwoerter("dokument")
        self.assertIn("Dokument", s)
        self.assertIn("word", s)
        self.assertIn("app", s)


class ImStore(unittest.TestCase):
    """Mitgeliefert (8.12.): die Apps des Katalogs im App-Store, ohne die Teile des Systems selbst."""

    def namen(self, text=None):
        return [a["name"] for a in A.mitgeliefert(text)]

    def test_ohne_suchwoerter_alle_ausser_system(self):
        self.assertLessEqual(set(A.NICHT_IM_STORE), set(A.NAMEN))
        self.assertEqual(self.namen(), [n for n in A.NAMEN if n not in ("einstellungen", "store", "inbox")])
        self.assertEqual(self.namen(""), self.namen())
        self.assertEqual(self.namen("   "), self.namen())

    def test_felder(self):
        hosts = {}
        for a in A.mitgeliefert():
            k = A._NACH_NAME[a["name"]]
            for f in ("titel", "beschreibung", "farbe", "zeichen"):
                self.assertEqual(a[f], k[f], (a["name"], f))
            self.assertNotIn("url", a)                     # öffnen nur über app.oeffnen, die Seite kennt keine Adresse
            self.assertNotIn("stichwoerter", a)
            self.assertEqual(a.get("hinweis"), k.get("hinweis"), a["name"])
            if "art" in k:
                self.assertEqual((a.get("offline"), "host" in a), (True, False), a["name"])
            else:
                self.assertNotIn("offline", a)
                hosts[a["name"]] = a["host"]
        self.assertEqual(hosts, {"dokument": "cryptpad.fr", "tabelle": "cryptpad.fr", "praesentation": "cryptpad.fr",
                                 "aufgaben": "cryptpad.fr", "whiteboard": "excalidraw.com",
                                 "diagramm": "app.diagrams.net", "karten": "openstreetmap.org",
                                 "wikipedia": "de.wikipedia.org"})

    def test_suchwoerter(self):
        self.assertEqual(self.namen("excel"), ["tabelle"])                   # Stichwort
        self.assertEqual(self.namen("Notiz"), ["notizen"])                   # Titel, groß/klein egal
        self.assertEqual(self.namen("cryptpad"), ["dokument", "tabelle", "praesentation", "aufgaben"])  # Beschreibung
        self.assertEqual(self.namen("tabelle  EXCEL"), ["tabelle"])          # jedes Wort muss passen
        self.assertEqual(self.namen("excel word"), [])
        self.assertEqual(self.namen("rechne"), ["rechner", "tabelle"])       # Titel vor Stichwort
        for text in ("einstellungen", "store", "inbox", "zzz", "github"):
            self.assertEqual(self.namen(text), [], text)


class ImStoreBefehl(Base):
    def test_befehl_ohne_github(self):
        reg = commands.build(self.core, None, None)         # ohne Store (kein GitHub): nur der Katalog
        self.assertEqual(reg.call("store.mitgeliefert", {})["ergebnis"], {"apps": A.mitgeliefert()})
        self.assertEqual(reg.call("store.mitgeliefert", {"text": "karte"})["ergebnis"]["apps"][0]["name"], "karten")
        with self.assertRaises(ApiError) as cm:
            reg.call("store.mitgeliefert", {"text": "x" * 101})
        self.assertEqual(cm.exception.code, "bad_params")


class FarbeInDerLeiste(unittest.TestCase):
    """Leiste (7.12.): Kachel -> mitgelieferte App, für die Farbe in der Aufteilung und unter den Desktops."""

    def name(self, art, url):
        a = A.app_von(art, url)
        return a["name"] if a else None

    def test_system_kacheln_nach_art(self):
        for a in A.APPS:
            if "art" in a:
                self.assertEqual(self.name(a["art"], SYSTEM_ARTEN[a["art"]]), a["name"])
        for art in ("vorlage", "app", "ansicht"):
            self.assertIsNone(self.name(art, "oneapp://spiel/"))

    def test_web_apps_nach_host_und_pfad(self):
        for a in A.APPS:
            if "url" in a:
                self.assertEqual(self.name("web", a["url"]), a["name"])
        self.assertEqual(self.name("web", "https://cryptpad.fr/doc/#/2/doc/edit/abc/"), "dokument")
        self.assertEqual(self.name("web", "https://cryptpad.fr/sheet/#/2/sheet/edit/x/"), "tabelle")
        self.assertEqual(self.name("web", "https://cryptpad.fr/doc"), "dokument")
        self.assertEqual(self.name("web", "https://CryptPad.fr/kanban/"), "aufgaben")
        self.assertEqual(self.name("web", "https://de.wikipedia.org/wiki/Erde"), "wikipedia")
        self.assertEqual(self.name("web", "https://en.wikipedia.org/wiki/Earth"), "wikipedia")    # Englisch (3zh)
        self.assertEqual(self.name("web", "https://excalidraw.com/#room=1,2"), "whiteboard")

    def test_andere_seiten_keine_app(self):
        for url in ("https://cryptpad.fr/", "https://cryptpad.fr/drive/", "https://cryptpad.fr/document/",
                    "http://cryptpad.fr/doc/", "https://cryptpad.fr.example/doc/", "https://x.cryptpad.fr/doc/",
                    "https://fr.wikipedia.org/", "https://excalidraw.com.evil.example/", "https://a.example/",
                    "", None, "https://[::1/", "notizen:"):
            self.assertIsNone(self.name("web", url), url)

    def test_felder_fuer_den_zustand(self):
        self.assertEqual(A.farbe_der_kachel("notizen", "notizen:"), {"app_farbe": {
            "name": "notizen", "titel": "Notizen", "farbe": "#ffb800", "zeichen": "N", "dunkel": "#ffb800",
            "hell": "#a67800"}})
        self.assertEqual(A.farbe_der_kachel("web", "https://cryptpad.fr/doc/")["app_farbe"]["dunkel"], "#7592bd")
        self.assertEqual(A.farbe_der_kachel("web", "https://a.example/"), {})
        self.assertEqual(A.farbe_der_kachel("app", "oneapp://spiel/"), {})

    def test_kontrast_nach_wcag(self):
        self.assertAlmostEqual(A.kontrast("#000000", "#ffffff"), 21.0)
        self.assertAlmostEqual(A.kontrast("#ffffff", "#000000"), 21.0)
        self.assertAlmostEqual(A.kontrast("#777777", "#777777"), 1.0)
        self.assertAlmostEqual(A.kontrast("#767676", "#ffffff"), 4.54, places=2)    # bekannter Grenzwert für Text

    def test_jede_farbe_hebt_sich_auf_der_leiste_ab(self):
        """Auf jedem Grund der Leiste mindestens 3:1; was schon reicht, bleibt unverändert (Wiedererkennen)."""
        for a in A.APPS:
            for art, gruende in A.LEISTE_GRUND.items():
                f = A.farbe_der_kachel(a.get("art", "web"), a.get("url"))["app_farbe"][art]
                self.assertRegex(f, r"^#[0-9a-f]{6}$")
                for g in gruende:
                    self.assertGreaterEqual(A.kontrast(f, g), A.MIN_KONTRAST, (a["name"], art, g, f))
                if all(A.kontrast(a["farbe"], g) >= A.MIN_KONTRAST for g in gruende):
                    self.assertEqual(f, a["farbe"], (a["name"], art))
        # dunkle Farben werden auf der dunklen Leiste heller, helle auf der hellen dunkler
        self.assertGreater(A.leuchtdichte(A.auf_der_leiste("#2b579a", "dunkel")), A.leuchtdichte("#2b579a"))
        self.assertLess(A.leuchtdichte(A.auf_der_leiste("#ffb800", "hell")), A.leuchtdichte("#ffb800"))
        self.assertEqual(A.auf_der_leiste("#000000", "dunkel"), "#8c8c8c")      # Schwarz: 55 % Weiß

    def test_gruende_wie_in_der_leiste(self):
        """Die hellen Gründe sind genau die hellen Leistenfarben der Einstellungen (Regel wie shell.js: Helligkeit ab
        150), die dunklen die Standard-Leiste und die gedrückten Knöpfe darauf (aus den Werten in shell.css)."""
        from onehumanity_os import leiste
        hell = [f for _n, f in leiste.FARBEN
                if 0.299 * int(f[1:3], 16) + 0.587 * int(f[3:5], 16) + 0.114 * int(f[5:7], 16) >= 150]
        self.assertEqual(set(hell), set(A.LEISTE_GRUND["hell"]))
        self.assertEqual(leiste.STANDARD["farbe"], A.LEISTE_GRUND["dunkel"][0])
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               "shell", "shell.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertIn("--flaeche: rgba(255, 255, 255, .08);", css)
        self.assertIn("--aktiv: rgba(255, 255, 255, .18);", css)

        def weiss_ueber_schwarz(*alphas):          # Weiß mit diesen Deckungen übereinander auf Schwarz
            rest = 1.0
            for a in alphas:
                rest *= 1 - a
            return "#%02x%02x%02x" % ((int(round(255 * (1 - rest))),) * 3)
        self.assertEqual(A.LEISTE_GRUND["dunkel"][1], weiss_ueber_schwarz(.18))
        self.assertEqual(A.LEISTE_GRUND["dunkel"][2], weiss_ueber_schwarz(.08, .18))


class Englisch(unittest.TestCase):
    """3zh (21.12.): Auf Englisch heißen die mitgelieferten Apps englisch, in Raster, Suche und App-Store."""

    def test_jede_app_hat_englische_texte(self):
        self.assertEqual(set(A.EN), set(A.NAMEN))
        for name, (titel, beschreibung, stich) in A.EN.items():
            self.assertTrue(titel and beschreibung and stich, name)
            self.assertNotRegex(beschreibung + titel, r"[äöüÄÖÜß]", name)
        self.assertEqual(set(A.HINWEIS_EN), {a["hinweis"] for a in A.APPS if a.get("hinweis")})

    def test_katalog_suchquellen_store(self):
        k = {a["name"]: a for a in A.katalog(sprache="en")}
        self.assertEqual([a["name"] for a in A.katalog(sprache="en")], list(A.NAMEN))
        self.assertEqual((k["notizen"]["titel"], k["rechner"]["titel"], k["store"]["titel"]),
                         ("Notes", "Calculator", "App Store"))
        self.assertEqual(k["dokument"]["hinweis"], A.HINWEIS_EN[A.HINWEIS_CRYPTPAD])
        self.assertEqual(A.katalog()[0]["titel"], "Notizen")                     # ohne Sprache: Deutsch
        q = {a["name"]: a for a in A.suchquellen(sprache="en")}
        for wort in ("Spreadsheet", "Tabelle", "excel", "spreadsheet", "program"):
            self.assertIn(wort, q["tabelle"]["stichwoerter"], wort)
        m = {a["name"]: a for a in A.mitgeliefert(sprache="en")}
        self.assertEqual((m["karten"]["titel"], m["wikipedia"]["host"]), ("Maps", "en.wikipedia.org"))
        self.assertEqual([a["name"] for a in A.mitgeliefert("spreadsheet", sprache="en")], ["tabelle"])
        self.assertEqual(A.mitgeliefert(sprache="de")[0]["titel"], "Notizen")

    def test_lokal_aendert_den_katalog_nicht(self):
        vorher = repr(A.APPS)
        A.lokal(A.APPS[0], "en")
        A.katalog(sprache="en")
        self.assertEqual(repr(A.APPS), vorher)
        self.assertIs(A.lokal(A.APPS[0], "de"), A.APPS[0])


class Oeffnen(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.system_urls = dict(SYSTEM_URLS)

    def test_wikipedia_in_der_sprache_des_systems(self):
        self.core.extra_state["sprache"] = lambda: "en"
        t = self.core.tiles[A.oeffnen(self.core, "wikipedia")["id"]]
        self.assertEqual(t.url, "https://en.wikipedia.org/")
        self.core.extra_state["sprache"] = lambda: "de"
        t = self.core.tiles[A.oeffnen(self.core, "wikipedia")["id"]]
        self.assertEqual(t.url, "https://de.wikipedia.org/")

    def test_web_app_ist_normale_kachel(self):
        r = A.oeffnen(self.core, "whiteboard")
        t = self.core.tiles[r["id"]]
        self.assertEqual((t.art, t.url), ("web", "https://excalidraw.com/"))
        self.assertTrue(t.proc.key.startswith("tile-"))                  # Web-cgroup wie jede Web-Kachel

    def test_eigene_app_als_system_kachel_nur_einmal(self):
        r = A.oeffnen(self.core, "notizen")
        self.map_all()
        t = self.core.tiles[r["id"]]
        self.assertEqual(t.art, "notizen")
        self.assertTrue(t.proc.key.startswith("sys-notizen-"))           # nicht in der Web-cgroup
        self.assertEqual(t.proc.url, SYSTEM_URLS["notizen"]())
        self.open("https://a.example/")
        r2 = A.oeffnen(self.core, "notizen")                               # holt die offene nach vorn
        self.assertEqual(r2, {"focused": r["id"]})
        self.assertEqual(self.core.focused_tile, r["id"])
        self.assertEqual(len([x for x in self.core.tiles.values() if x.art == "notizen"]), 1)

    def test_farbe_im_zustand(self):
        """Jede Kachel einer mitgelieferten App trägt im Zustand Farbe, Zeichen und Name; eine Web-Kachel folgt ihrer
        aktuellen Adresse."""
        n = A.oeffnen(self.core, "notizen")["id"]
        d = A.oeffnen(self.core, "dokument")["id"]
        w = self.open("https://a.example/")
        self.map_all()

        def kachel(tid):
            return next(t for t in self.core.snapshot()["outputs"][0]["tiles"] if t["id"] == tid)
        self.assertEqual((kachel(n)["app_farbe"]["farbe"], kachel(n)["app_farbe"]["titel"]), ("#ffb800", "Notizen"))
        self.assertEqual((kachel(d)["app_farbe"]["name"], kachel(d)["app_farbe"]["farbe"]), ("dokument", "#2b579a"))
        self.assertNotIn("app_farbe", kachel(w))
        t = self.core.tiles[d]
        t.proc.on_url(t.proc, "https://cryptpad.fr/sheet/#/2/sheet/edit/x/")
        self.assertEqual(kachel(d)["app_farbe"]["titel"], "Tabelle")
        t.proc.on_url(t.proc, "https://a.example/weiter")
        self.assertNotIn("app_farbe", kachel(d))

    def test_unbekannte_app(self):
        with self.assertRaises(ApiError) as cm:
            A.oeffnen(self.core, "solitaer")
        self.assertEqual((cm.exception.status, cm.exception.code), (404, "unknown_app"))

    def test_ohne_seite_nicht_verfuegbar(self):
        self.core.system_urls = {}
        with self.assertRaises(ApiError) as cm:
            A.oeffnen(self.core, "rechner")
        self.assertEqual(cm.exception.status, 501)

    def test_befehl(self):
        reg = commands.build(self.core, None, None)
        r = reg.call("app.oeffnen", {"name": "rechner"})["ergebnis"]
        self.assertEqual(self.core.tiles[r["id"]].art, "rechner")
        with self.assertRaises(ApiError) as cm:
            reg.call("app.oeffnen", {"name": "../dateien"})
        self.assertEqual(cm.exception.code, "bad_params")

    def test_oeffnen_ohne_meldung_im_zustand(self):
        """Bis 8.12. setzte das Öffnen einer App mit Hinweis state.meldung, die Leiste zeigte ihn 10 s lang. Das
        verwirrte (PLAN.md 3m); seit 9.12. gibt es state.meldung nicht mehr, der Hinweis steht in der Suche."""
        reg = commands.build(self.core, None, None)
        r = reg.call("app.oeffnen", {"name": "dokument"})["ergebnis"]
        self.assertEqual(self.core.tiles[r["id"]].art, "web")
        self.assertNotIn("meldung", self.core.snapshot())

    def test_hinweise_kurz_und_nur_bei_web_apps(self):
        for a in A.APPS:
            if "hinweis" in a:
                self.assertIn("url", a, a["name"])
                self.assertLessEqual(len(a["hinweis"]), 64, a["name"])     # eine Zeile unter der App in der Suche
        self.assertNotIn("bild", A.NAMEN)            # Bildbearbeitung ohne Öffnen/Speichern: bewusst nicht dabei


class NotizenBasis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.wurzel = os.path.join(self.tmp, "Dateien")
        self.geheim = os.path.join(self.tmp, "geheim.txt")
        with open(self.geheim, "w") as f:
            f.write("GEHEIM")
        self.jetzt = [1_800_000_000.0]
        self.d = D.Dateien(self.wurzel, os.path.join(self.tmp, "korb"), uhr=lambda: self.jetzt[0])
        self.n = N.Notizen(self.d, uhr=lambda: self.jetzt[0])
        self.ordner = os.path.join(self.wurzel, N.ORDNER)

    def lies(self, name):
        with open(os.path.join(self.ordner, name), "rb") as f:
            return f.read()

    def fehler(self, fn, *args, **kw):
        with self.assertRaises(ApiError) as cm:
            fn(*args, **kw)
        return cm.exception.status, cm.exception.code


class Notizen(NotizenBasis):
    def test_neue_notiz_heisst_wie_ihre_erste_zeile(self):
        r = self.n.speichern("Einkauf\nMilch")
        self.assertEqual(r, {"ordner": "Notizen", "name": "Einkauf.txt"})     # Ordner wird angelegt
        self.assertEqual(self.lies("Einkauf.txt"), "Einkauf\nMilch".encode())
        self.assertEqual(self.n.speichern("Einkauf\nBrot")["name"], "Einkauf (2).txt")
        self.assertEqual(self.n.lesen("Einkauf.txt"), {"name": "Einkauf.txt", "titel": "Einkauf",
                                                       "text": "Einkauf\nMilch"})

    def test_ohne_brauchbare_zeile_datum_und_zaehler(self):
        basis = time.strftime("Notiz %Y-%m-%d %H.%M", time.localtime(self.jetzt[0]))
        self.assertEqual(self.n.speichern("...")["name"], basis + ".txt")
        self.assertEqual(self.n.speichern("\n . \n")["name"], basis + " (2).txt")
        n = N.Notizen(self.d, uhr=lambda: self.jetzt[0], sprache=lambda: "en")
        self.assertEqual(n.speichern(" . ")["name"], basis.replace("Notiz", "Note") + ".txt")

    def test_titel_aus_text(self):
        t = N.titel_aus_text
        self.assertEqual(t("\n\n  Hallo \t  Welt  \nzwei"), "Hallo Welt")
        self.assertEqual(t("../geheim/a\\b"), "geheim a b")              # kein Pfad, kein Punkt vorn
        self.assertEqual(t("a\x00b\u200bc\u2028d"), "abcd")                 # Steuer- und Formatzeichen weg
        self.assertEqual(t("Café"), "Café")             # NFC
        self.assertIsNone(t(""))
        self.assertIsNone(t(" \n\t\n. "))
        lang = "Ein sehr langer Titel, der weit über sechzig Zeichen hinausgeht und gekürzt wird"
        self.assertEqual(t(lang), "Ein sehr langer Titel, der weit über sechzig Zeichen")
        self.assertEqual(t("x" * 80), "x" * N.MAX_TITEL)                  # ohne Wortgrenze hart gekürzt
        for text in ("x" * 80, "👩‍💻" * 40, "ä " * 50, "Ünïcödé/\\" * 20):
            name = t(text) + " (99).txt"
            self.assertEqual(D.pruefe_name(name), name)

    def test_name_folgt_der_ersten_zeile(self):
        name = self.n.speichern("Eink")["name"]
        self.assertEqual(name, "Eink.txt")
        self.assertEqual(self.n.speichern("Einkaufsliste", name=name)["name"], "Einkaufsliste.txt")
        self.assertEqual(self.n.speichern("Einkaufsliste\nMilch", name="Einkaufsliste.txt")["name"], "Einkaufsliste.txt")
        self.assertEqual(sorted(os.listdir(self.ordner)), ["Einkaufsliste.txt"])
        self.assertEqual(self.lies("Einkaufsliste.txt"), b"Einkaufsliste\nMilch")
        # automatischer Name: folgt, sobald es eine erste Zeile gibt
        auto = self.n.speichern("...")["name"]
        self.assertEqual(self.n.speichern("Termin", name=auto)["name"], "Termin.txt")
        # selbst umbenannt: bleibt
        self.n.umbenennen("Termin.txt", "Arzt")
        self.assertEqual(self.n.speichern("Termin am Montag", name="Arzt.txt")["name"], "Arzt.txt")
        # Gleichstand: Zähler; mit Zähler folgt er weiter
        self.n.speichern("Liste", name="Liste.txt")
        self.assertEqual(self.n.speichern("Liste", name="Einkaufsliste.txt")["name"], "Liste (2).txt")
        self.assertEqual(self.n.speichern("Liste\nzwei", name="Liste (2).txt")["name"], "Liste (2).txt")
        self.assertEqual(self.n.speichern("Neu", name="Liste (2).txt")["name"], "Neu.txt")
        # leer gemacht (Durchsicht 21.12.): wieder ein automatischer Name, dann folgt er der nächsten ersten Zeile;
        # bis dahin blieb „Neu“ für immer, auch wenn man danach etwas ganz anderes schrieb
        auto = time.strftime("Notiz %Y-%m-%d %H.%M", time.localtime(self.jetzt[0])) + ".txt"
        self.assertEqual(self.n.speichern("", name="Neu.txt")["name"], auto)
        self.assertEqual(self.n.speichern("", name=auto)["name"], auto)                 # automatisch bleibt
        self.assertEqual(self.n.speichern("Arzt am Montag", name=auto)["name"], "Arzt am Montag.txt")
        # selbst umbenannt und leer gemacht: bleibt, auch mit neuem Text
        self.assertEqual(self.n.speichern("", name="Arzt.txt")["name"], "Arzt.txt")
        self.assertEqual(self.n.speichern("Etwas anderes", name="Arzt.txt")["name"], "Arzt.txt")
        # Titel, der selbst auf " (2)" endet, folgt weiter (bis 21.12. blieb er hängen)
        k = self.n.speichern("Kapitel (2)")["name"]
        self.assertEqual(k, "Kapitel (2).txt")
        self.assertEqual(self.n.speichern("Kapitel (2)\nText", name=k)["name"], k)       # gleicher Titel: bleibt
        self.assertEqual(self.n.speichern("Kapitel (2) Entwurf", name=k)["name"], "Kapitel (2) Entwurf.txt")
        n1 = self.n.speichern("Todo (1")["name"]                                          # Schritt für Schritt getippt
        n2 = self.n.speichern("Todo (1)", name=n1)["name"]
        self.assertEqual(n2, "Todo (1).txt")
        self.assertEqual(self.n.speichern("Todo (1) kaufen", name=n2)["name"], "Todo (1) kaufen.txt")
        # .md behält die Endung
        self.n.speichern("Plan", name="Plan.md")
        self.assertEqual(self.n.speichern("Wochenplan", name="Plan.md")["name"], "Wochenplan.md")

    def test_ueberschreiben_atomar_ohne_reste(self):
        name = self.n.speichern("alt", name="Fest.txt")["name"]           # eigener Name: folgt nicht
        self.n.speichern("neu – mit Umlauten: äöü 👩‍💻", name=name)
        self.assertEqual(self.lies(name).decode(), "neu – mit Umlauten: äöü 👩‍💻")
        self.assertEqual(os.listdir(self.ordner), [name])                 # keine Zwischendatei übrig
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.ordner, name)).st_mode), 0o600)

    def test_liste_nur_notizen(self):
        self.n.speichern("a", name="a.txt")
        self.n.speichern("b", name="b.md")
        with open(os.path.join(self.ordner, "c.png"), "wb") as f:
            f.write(b"\x89PNG")
        self.d.text_schreiben("Eingang", "d.txt", b"nicht im Notizen-Ordner")
        l = self.n.liste()
        self.assertEqual(sorted(x["name"] for x in l["notizen"]), ["a.txt", "b.md"])
        self.assertEqual({x["titel"] for x in l["notizen"]}, {"a", "b"})
        self.assertEqual(l["ordner"], "Notizen")

    def test_namen(self):
        for name in ("bild.png", "ohne-endung", "../geheim.txt", "a/b.txt", ".versteckt.txt", " a.txt", "a\x00.txt"):
            self.assertEqual(self.fehler(self.n.speichern, "x", name=name)[0], 400, name)
            self.assertEqual(self.fehler(self.n.lesen, name)[0], 400, name)
        self.assertEqual(self.fehler(self.n.lesen, "fehlt.txt")[0], 404)

    def test_groesse(self):
        self.assertEqual(self.fehler(self.n.speichern, "x" * (N.MAX_TEXT + 1)), (413, "too_large"))
        self.assertEqual(self.fehler(self.n.speichern, "ä" * (N.MAX_TEXT // 2 + 1)), (413, "too_large"))  # Byte zählen
        self.d.text_schreiben(N.ORDNER, "gross.txt", b"x" * (N.MAX_TEXT + 1))
        self.assertEqual(self.fehler(self.n.lesen, "gross.txt"), (413, "too_large"))

    def test_umbenennen_und_papierkorb(self):
        name = self.n.speichern("x")["name"]
        self.assertEqual(self.n.umbenennen(name, "Einkauf"), {"ordner": "Notizen", "name": "Einkauf.txt"})
        self.n.speichern("y", name="Liste.txt")
        self.assertEqual(self.fehler(self.n.umbenennen, "Liste.txt", "Einkauf"), (409, "exists"))
        self.n.loeschen("Einkauf.txt")
        self.assertEqual([x["name"] for x in self.n.liste()["notizen"]], ["Liste.txt"])
        self.assertEqual(len(self.d.papierkorb_liste()), 1)

    def test_symlink_wird_nicht_verfolgt(self):
        os.makedirs(self.ordner)
        os.symlink(self.geheim, os.path.join(self.ordner, "link.txt"))
        status, _ = self.fehler(self.n.lesen, "link.txt")
        self.assertEqual(status, 400)
        self.n.speichern("eigener Text", name="link.txt")                  # ersetzt den Link, nicht das Ziel
        self.assertFalse(os.path.islink(os.path.join(self.ordner, "link.txt")))
        with open(self.geheim) as f:
            self.assertEqual(f.read(), "GEHEIM")

    def test_ordner_als_symlink(self):
        draussen = os.path.join(self.tmp, "draussen")
        os.makedirs(draussen)
        os.makedirs(self.wurzel)
        os.symlink(draussen, self.ordner)
        self.assertEqual(self.fehler(self.n.speichern, "x", name="a.txt"), (400, "bad_folder"))
        self.assertEqual(os.listdir(draussen), [])

    def test_text_schreiben_neu_und_kein_ordner_als_datei(self):
        self.d.text_schreiben("Eingang", "a.txt", b"1")
        self.assertEqual(self.fehler(self.d.text_schreiben, "Eingang", "a.txt", b"2", neu=True), (409, "exists"))
        os.makedirs(os.path.join(self.wurzel, "Eingang", "ordner.txt"))
        self.assertEqual(self.fehler(self.d.text_schreiben, "Eingang", "ordner.txt", b"x")[1], "not_a_file")


class Freitext(unittest.TestCase):
    def test_inhalt_einer_notiz(self):
        p = Param("text", "text", "Inhalt", max_len=20, freitext=True)
        for gut in ("", "a\nb\tc\r\n", "👩‍💻 und „Zitat“", "Größe – ok"):
            self.assertEqual(p.check("notiz.speichern", gut), gut)
        for schlecht in ("a\x00b", "\x1b[31m", "\ud800", "x" * 21, 5, None):
            with self.assertRaises(ApiError, msg=repr(schlecht)):
                p.check("notiz.speichern", schlecht)

    def test_normaler_text_bleibt_streng(self):
        p = Param("name", "text", "Name", max_len=20)
        for schlecht in ("", "a\nb", "👩‍💻", "a‮b"):                 # leer, Umbruch, ZWJ, Richtungszeichen
            with self.assertRaises(ApiError, msg=repr(schlecht)):
                p.check("x", schlecht)


class Rollen(NotizenBasis):
    def setUp(self):
        NotizenBasis.setUp(self)
        b = Base("run")
        b.setUp()
        self.core = b.core
        self.core.system_urls = dict(SYSTEM_URLS)
        reg = commands.build(self.core, None, None, dateien=self.d, notizen=self.n)
        self.api = Api(self.core, None, reg, dateien=self.d, notizen=self.n)

    def st(self, method, path, body=None, query=None, role="notizen"):
        return self.api.handle(method, path, query or {}, body, role=role)[0]

    def test_befehle_der_notizen_seite(self):
        self.assertEqual(NOTIZEN_BEFEHLE, {"notiz.speichern", "notiz.umbenennen", "notiz.loeschen"})

    def test_notizen_seite(self):
        self.assertEqual(self.st("POST", "/api/befehle/notiz.speichern", {"text": "", "name": "a.txt"}), 200)
        self.assertEqual(self.st("GET", "/api/notizen"), 200)
        self.assertEqual(self.st("GET", "/api/notizen/inhalt", query={"name": "a.txt"}), 200)
        for method, path, body in (("POST", "/api/befehle/kachel.oeffnen", {"url": "https://a.example/"}),
                                   ("POST", "/api/befehle/app.oeffnen", {"name": "dateien"}),
                                   ("POST", "/api/befehle/leiste.setzen", {"form": "breit"}),
                                   ("POST", "/api/befehle/datei.loeschen", {"ordner": "Notizen", "name": "a.txt"}),
                                   ("GET", "/api/state", None),
                                   ("GET", "/api/dateien", None)):
            self.assertEqual(self.st(method, path, body), 403, path)

    def test_rechner_seite_darf_nichts(self):
        for method, path, body in (("GET", "/api/state", None), ("GET", "/api/notizen", None),
                                   ("POST", "/api/befehle/notiz.speichern", {"text": "x"}),
                                   ("POST", "/api/befehle/app.oeffnen", {"name": "notizen"})):
            self.assertEqual(self.st(method, path, body, role="rechner"), 403, path)


class SucheUeberKleinerKachel(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()

    def test_viertel_reicht(self):
        # Wunsch vom 8.12.: auch über einem Viertel liegt die Suche im Fenster (vorher über der ganzen Fläche, in der
        # Mitte des Bildschirms); ihre Seite passt sich an (suche.css)
        self.core.set_layout("OUT-1", "quarters")
        a = self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.focus_tile(a)
        self.core.open_search()
        self.assertEqual(self.comp.shown[self.core.suche.win], self.rect(a))

    def test_winzige_kachel_ganze_flaeche(self):
        # Unter SUCHE_MIN doch über der ganzen Fläche: Bildschirm 480 × 400, Viertel 240 × 174
        self.comp._outputs = [Output("OUT-1", 0, 0, 480, 400, True)]
        self.core.sync_outputs()
        self.core.set_layout("OUT-1", "quarters")
        a = self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.focus_tile(a)
        w, h = self.rect(a)[2:]
        self.assertTrue(w < SUCHE_MIN[0] or h < SUCHE_MIN[1], (w, h))
        self.core.open_search()
        self.assertEqual(self.comp.shown[self.core.suche.win], (0, 0, 480, 400 - BAR_HEIGHT))

    def test_editor_holt_die_ganze_flaeche(self):
        # suche.gross (Vorlage oder Layout entwerfen in einem kleinen Feld): bis zum Schließen über der ganzen Fläche
        self.core.set_layout("OUT-1", "quarters")
        a = self.open("https://a.example/")
        self.core.focus_tile(a)
        self.core.open_search()
        self.assertEqual(self.core.suche_gross(), {"rect": [0, 0, 1280, 800 - BAR_HEIGHT]})
        self.assertEqual(self.comp.shown[self.core.suche.win], (0, 0, 1280, 800 - BAR_HEIGHT))
        self.core.close_search()
        with self.assertRaises(ApiError):
            self.core.suche_gross()                     # nur bei offener Suche

    def test_haelfte_reicht(self):
        a = self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.focus_tile(a)
        self.core.open_search()
        self.assertEqual(self.comp.shown[self.core.suche.win], self.rect(a))


if __name__ == "__main__":
    unittest.main()
