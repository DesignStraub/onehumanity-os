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
            self.assertLessEqual(set(a), {"name", "titel", "beschreibung", "farbe", "zeichen"})

    def test_stichwoerter(self):
        s = A.stichwoerter("dokument")
        self.assertIn("Dokument", s)
        self.assertIn("word", s)
        self.assertIn("app", s)


class Oeffnen(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.system_urls = dict(SYSTEM_URLS)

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

    def test_hinweis_der_app_in_der_leiste(self):
        """Web-App mit "hinweis": state.meldung zählt hoch und trägt den Text; sonst bleibt sie, wie sie ist."""
        reg = commands.build(self.core, None, None)
        self.assertEqual(self.core.snapshot()["meldung"], {"nr": 0, "text": ""})
        v = self.core.snapshot()["version"]
        reg.call("app.oeffnen", {"name": "dokument"})
        m = self.core.snapshot()["meldung"]
        self.assertEqual(m, {"nr": 1, "text": "Dokument: " + A.HINWEIS_CRYPTPAD})
        self.assertGreater(self.core.snapshot()["version"], v)                # die Leiste erfährt es per Long-Poll
        for name in ("karten", "notizen", "rechner"):                        # ohne Hinweis
            reg.call("app.oeffnen", {"name": name})
        self.assertEqual(self.core.snapshot()["meldung"]["nr"], 1)
        reg.call("app.oeffnen", {"name": "diagramm"})
        self.assertEqual(self.core.snapshot()["meldung"], {"nr": 2, "text": "Diagramm: " + A.HINWEIS_RAM})
        with self.assertRaises(ApiError):
            reg.call("app.oeffnen", {"name": "solitaer"})
        self.assertEqual(self.core.snapshot()["meldung"]["nr"], 2)

    def test_hinweise_kurz_und_nur_bei_web_apps(self):
        for a in A.APPS:
            if "hinweis" in a:
                self.assertIn("url", a, a["name"])
                self.assertLessEqual(len(a["titel"] + ": " + a["hinweis"]), 80, a["name"])   # eine Zeile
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
    def test_neue_notiz_mit_datum_und_zaehler(self):
        basis = time.strftime("Notiz %Y-%m-%d %H.%M", time.localtime(self.jetzt[0]))
        r = self.n.speichern("Einkauf\nMilch")
        self.assertEqual(r, {"ordner": "Notizen", "name": basis + ".txt"})   # Ordner wird angelegt
        self.assertEqual(self.lies(basis + ".txt"), "Einkauf\nMilch".encode())
        self.assertEqual(self.n.speichern("zweite")["name"], basis + " (2).txt")
        self.assertEqual(self.n.lesen(basis + ".txt"), {"name": basis + ".txt", "titel": basis,
                                                        "text": "Einkauf\nMilch"})

    def test_ueberschreiben_atomar_ohne_reste(self):
        name = self.n.speichern("alt")["name"]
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

    def test_viertel_ist_zu_klein(self):
        self.core.set_layout("OUT-1", "quarters")
        a = self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.focus_tile(a)
        w, h = self.rect(a)[2:]
        self.assertTrue(w < SUCHE_MIN[0] or h < SUCHE_MIN[1], (w, h))
        self.core.open_search()
        self.assertEqual(self.comp.shown[self.core.suche.win], (0, 0, 1280, 800 - BAR_HEIGHT))

    def test_haelfte_reicht(self):
        a = self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.focus_tile(a)
        self.core.open_search()
        self.assertEqual(self.comp.shown[self.core.suche.win], self.rect(a))


if __name__ == "__main__":
    unittest.main()
