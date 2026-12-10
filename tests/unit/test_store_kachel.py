"""App-Store A5: Store-Kachel – System-Kachel mit eigener Rolle "store", Anfrage aus store.oeffnen (Long-Poll),
„Im App-Store suchen“ in der zentralen Suche, Eintrag im App-Katalog, Seite ohne HTML aus Daten."""
import http.client
import os
import re
import shutil
import tempfile
import threading
import time
import unittest

from onehumanity_os import apppaket as P
from onehumanity_os import apps as A
from onehumanity_os import commands
from onehumanity_os import schema
from onehumanity_os import store as S
from onehumanity_os import suche
from onehumanity_os.core import SYSTEM_ARTEN, SYSTEM_TITEL, ApiError
from onehumanity_os.meine_apps import InstallierteApps
from onehumanity_os.server import CSP_SEITE, ROLES, STATIC, STORE_BEFEHLE, Api, TcpServer
from tests.unit.test_core import Base
from tests.unit.test_server import SHELL, free_port

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")
STORE_URL = "http://127.0.0.1:7777/store#token=st"


class FakeGitHub:
    """Für Tests ohne GitHub-Abfragen (die Anfrage braucht keine)."""


def neuer_store(tmp, uhr=None, mono=None):
    apps = InstallierteApps(os.path.join(tmp, "state"))
    kw = {}
    if mono is not None:
        kw["mono"] = mono
    return S.Store(FakeGitHub(), apps, os.path.join(tmp, "state", "laden"), **kw)


OHNE_ANFRAGE = {"text": None, "repo": None, "apps": 0, "updates": 0}    # apps, updates: Stände (A6)


class Anfrage(unittest.TestCase):
    """store.oeffnen legt fest, was die Kachel zeigen soll; die Seite holt es per Long-Poll."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.jetzt = [1000.0]
        self.store = neuer_store(self.tmp, mono=lambda: self.jetzt[0])

    def test_anfang_ohne_anfrage(self):
        self.assertEqual(self.store.anfrage_warten(-1, timeout=0), dict(OHNE_ANFRAGE, nr=0))

    def test_text_und_repo(self):
        r = self.store.anfrage_zeigen(text="  Rechner   App ")
        self.assertEqual(r, {"nr": 1, "text": "Rechner App", "repo": None})
        self.assertEqual(self.store.anfrage_warten(-1, timeout=0), dict(r, apps=0, updates=0))
        r = self.store.anfrage_zeigen(repo="https://github.com/Besitzer/Mein-Repo.git")
        self.assertEqual(r, {"nr": 2, "text": None, "repo": "Besitzer/Mein-Repo"})
        r = self.store.anfrage_zeigen(repo="github.com/a/b/releases")        # ohne https://
        self.assertEqual(r["repo"], "a/b")

    def test_ungueltig(self):
        for kw in ({"text": "a", "repo": "a/b"}, {"repo": "nur-ein-teil"}, {"repo": "https://gitlab.com/a/b"},
                   {"repo": "http://github.com/a/b"}):
            with self.assertRaises(ApiError) as cm:
                self.store.anfrage_zeigen(**kw)
            self.assertEqual(cm.exception.status, 400, kw)
        self.assertEqual(self.store.anfrage_warten(-1, timeout=0)["nr"], 0)     # nichts gezählt

    def test_frisch_geoeffnete_seite_wiederholt_keine_alte_anfrage(self):
        self.store.anfrage_zeigen(text="rechner")
        self.jetzt[0] += S.ANFRAGE_FRISCH - 1
        self.assertEqual(self.store.anfrage_warten(-1, timeout=0)["text"], "rechner")     # kam mit dem Öffnen
        self.jetzt[0] += 2
        self.assertEqual(self.store.anfrage_warten(-1, timeout=0), dict(OHNE_ANFRAGE, nr=1))
        # Eine offene Seite (seit >= 0) bekommt neue Anfragen immer
        self.store.anfrage_zeigen(text="notizen")
        self.jetzt[0] += 1000
        self.assertEqual(self.store.anfrage_warten(1, timeout=0)["text"], "notizen")

    def test_ohne_inhalt_nichts_neues(self):
        self.store.anfrage_zeigen(text="rechner")
        self.assertEqual(self.store.anfrage_zeigen(), {"nr": 2, "text": None, "repo": None})
        self.assertEqual(self.store.anfrage_warten(1, timeout=0), dict(OHNE_ANFRAGE, nr=2))

    def test_long_poll_wacht_auf(self):
        erg = []
        t = threading.Thread(target=lambda: erg.append(self.store.anfrage_warten(0, timeout=5)))
        t.start()
        time.sleep(0.1)
        self.store.anfrage_zeigen(text="karte")
        t.join(3)
        self.assertEqual(erg, [dict(OHNE_ANFRAGE, nr=1, text="karte")])
        start = time.monotonic()
        self.assertEqual(self.store.anfrage_warten(1, timeout=0.2)["nr"], 1)              # nichts Neues: Zeit um
        self.assertGreaterEqual(time.monotonic() - start, 0.15)


class RepoAdresse(unittest.TestCase):
    def test_ohne_schema(self):
        for text in ("github.com/besitzer/repo", "www.github.com/besitzer/repo/", "GitHub.com/besitzer/repo.git",
                     " github.com/besitzer/repo/tree/main "):
            self.assertEqual(P.repo_teile(text), ("besitzer", "repo"), text)
        for text in ("github.com/besitzer", "github.com:8443/a/b", "x.github.com/a/b", "github.community/a/b"):
            with self.assertRaises(P.PaketFehler):
                P.repo_teile(text)


class ZentraleSuche(unittest.TestCase):
    def test_im_app_store_suchen(self):
        v = suche.vorschlaege("rechner", {})
        self.assertEqual([x["art"] for x in v][-2:], ["web", "store"])                    # nach der Websuche
        self.assertEqual((v[-1]["befehl"], v[-1]["args"]), ("store.oeffnen", {"text": "rechner"}))
        self.assertIn("store.oeffnen", suche.BEFEHLE)
        self.assertNotIn("store", [x["art"] for x in suche.vorschlaege("", {})])         # ohne Eingabe nicht

    def test_github_adresse_zeigt_das_repo(self):
        for text in ("https://github.com/a3-test/rechner", "github.com/a3-test/rechner/releases",
                     "https://www.github.com/a3-test/rechner.git"):
            v = suche.vorschlaege(text, {})
            st = [x for x in v if x["art"] == "store"]
            self.assertEqual([(x["befehl"], x["args"]) for x in st], [("store.oeffnen", {"repo": "a3-test/rechner"})],
                             text)

    def test_andere_adressen_ohne_store(self):
        for text in ("example.org/x", "https://github.com/nur-besitzer", "https://gitlab.com/a/b"):
            self.assertNotIn("store", [x["art"] for x in suche.vorschlaege(text, {})], text)

    def test_text_wie_store_oeffnen_ihn_annimmt(self):
        self.assertEqual(suche.MAX_STORE_TEXT, S.MAX_SUCHTEXT)
        p = commands.Param("text", "text", "x", max_len=S.MAX_SUCHTEXT)
        for text in ("a​b\tc", "x" * 300, "  viele   leer  ", "‮txt"):
            v = suche.vorschlaege(text, {})
            st = [x for x in v if x["art"] == "store"]
            self.assertEqual(len(st), 1, text)
            self.assertEqual(p.check("store.oeffnen", st[0]["args"]["text"]), st[0]["args"]["text"])
        self.assertNotIn("store", [x["art"] for x in suche.vorschlaege("​", {})])    # nur Formatzeichen

    def test_hoechstens_acht(self):
        viele = {"kacheln": [{"id": "t%d" % i, "url": "https://x%d.example/" % i} for i in range(20)]}
        v = suche.vorschlaege("x", viele)
        self.assertEqual(len(v), suche.MAX_TREFFER)
        self.assertEqual([x["art"] for x in v][-2:], ["web", "store"])


class Kachel(Base):
    """Die Store-Kachel ist eine System-Kachel: eigene Seite vom Daemon, nicht in der Web-cgroup."""

    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.core.system_urls = {"store": lambda: STORE_URL}
        self.store = neuer_store(self.tmp)
        self.reg = commands.build(self.core, None, None, store=self.store)

    def store_kacheln(self):
        return [t for t in self.core.tiles.values() if t.art == "store"]

    def test_arten_und_katalog(self):
        self.assertEqual(SYSTEM_ARTEN["store"], "store:")
        self.assertEqual(SYSTEM_TITEL["store"], "App-Store")
        self.assertIn("store", schema.SYSTEM_ARTEN)
        self.assertEqual(sorted(schema.SYSTEM_ARTEN), sorted(SYSTEM_ARTEN))
        self.assertIn("store", A.NAMEN)
        self.assertEqual([a for a in A.APPS if a["name"] == "store"][0]["art"], "store")

    def test_store_oeffnen_einmal(self):
        r = self.reg.call("store.oeffnen", {"text": "rechner"})["ergebnis"]
        self.map_all()
        t = self.store_kacheln()
        self.assertEqual(len(t), 1)
        self.assertEqual((t[0].id, t[0].url), (r["id"], "store:"))
        # System-Kachel: Prozess ohne "tile-" (nicht in der Web-cgroup), Adresse der Seite mit eigenem Token
        self.assertTrue(t[0].proc.key.startswith("sys-store-"), t[0].proc.key)
        self.assertEqual(t[0].proc.url, STORE_URL)
        self.assertEqual(self.store.anfrage_warten(-1, timeout=0)["text"], "rechner")
        # zweites Öffnen: dieselbe Kachel nach vorn, neue Anfrage
        self.reg.call("store.oeffnen", {"repo": "a/b"})
        self.reg.call("app.oeffnen", {"name": "store"})
        self.map_all()
        self.assertEqual(len(self.store_kacheln()), 1)
        self.assertEqual(self.store.anfrage_warten(1, timeout=0), dict(OHNE_ANFRAGE, nr=2, repo="a/b"))

    def test_ohne_store_501(self):
        reg = commands.build(self.core, None, None)
        with self.assertRaises(ApiError) as cm:
            reg.call("store.oeffnen", {})
        self.assertEqual(cm.exception.status, 501)
        self.core.system_urls = {}
        with self.assertRaises(ApiError) as cm:
            self.reg.call("app.oeffnen", {"name": "store"})
        self.assertEqual(cm.exception.status, 501)

    def test_store_kachel_im_arbeitsraum(self):
        ws = {"version": 1, "outputs": [{"name": "OUT-1", "layout": "halves",
                                         "tiles": [{"art": "store", "slot": 0}]}]}
        self.assertEqual(schema.validate(ws)["outputs"][0]["tiles"], [{"art": "store", "slot": 0}])


class Rolle(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.core.system_urls = {"store": lambda: STORE_URL}
        self.store = neuer_store(self.tmp)
        self.core.apps = self.store.apps
        self.api = Api(self.core, None, commands.build(self.core, None, None, store=self.store), store=self.store)

    def st(self, method, path, body=None, query=None, role="store"):
        return self.api.handle(method, path, query or {}, body, role=role)

    def test_rolle_und_befehle(self):
        self.assertIn("store", ROLES)
        # store.web_oeffnen (8.12.): nur Webseiten gezeigter Treffer und Seiten auf GitHub (test_store.TestBefehle)
        # store.mitgeliefert (8.12.): die mitgelieferten Apps, nur lesen (test_apps.ImStore)
        self.assertEqual(STORE_BEFEHLE, {"store.suchen", "store.details", "store.updates", "store.web_oeffnen",
                                         "app.installieren", "app.zuruecksetzen", "app.entfernen", "app.oeffnen",
                                         "store.mitgeliefert"})
        alle = {b["name"] for b in self.api.reg.list()}
        self.assertLessEqual(STORE_BEFEHLE, alle)

    def test_darf(self):
        self.assertEqual(self.st("GET", "/api/apps")[0], 200)
        st, out = self.st("GET", "/api/store/anfrage", query={"seit": "-1"})
        self.assertEqual((st, out), (200, dict(OHNE_ANFRAGE, nr=0)))
        self.assertEqual(self.st("GET", "/api/store/anfrage", query={"seit": "x"})[0], 400)
        # A6: Stand der Seite (apps, updates) – weicht er ab, sofort zurück; sonst Zahlen oder 400
        start = time.monotonic()
        st, out = self.st("GET", "/api/store/anfrage", query={"seit": "0", "apps": "5", "updates": "0"})
        self.assertEqual((st, out["apps"], out["updates"]), (200, 0, 0))
        self.assertLess(time.monotonic() - start, 1)
        for q in ({"seit": "0", "apps": "x"}, {"seit": "0", "updates": ""}, {"seit": "0", "apps": "1.5"}):
            self.assertEqual(self.st("GET", "/api/store/anfrage", query=q)[0], 400, q)
        self.assertEqual(self.st("POST", "/api/befehle/app.oeffnen", {"name": "store"})[0], 200)
        # Mitgeliefert (8.12.): ohne GitHub – FakeGitHub kann nichts, eine Abfrage endete mit 500
        st, out = self.st("POST", "/api/befehle/store.mitgeliefert", {"text": "excel"})
        self.assertEqual((st, [a["name"] for a in out["ergebnis"]["apps"]]), (200, ["tabelle"]))
        # Befehle des Stores sind erlaubt (Fehler kommen vom Store, nicht 403)
        self.assertEqual(self.st("POST", "/api/befehle/app.entfernen", {"name": "gibt-es-nicht"})[0], 404)

    def test_darf_nicht(self):
        for method, path, body in (("POST", "/api/befehle/kachel.oeffnen", {"url": "https://a.example/"}),
                                   ("POST", "/api/befehle/store.oeffnen", {"text": "x"}),
                                   ("POST", "/api/befehle/app.aktualisieren", {"name": "a-b"}),
                                   ("POST", "/api/befehle/notiz.speichern", {"text": "x"}),
                                   ("POST", "/api/befehle/energie.ausschalten", {}),
                                   ("POST", "/api/tiles", {"url": "https://a.example/"}),
                                   ("GET", "/api/state", None), ("GET", "/api/suche", None),
                                   ("GET", "/api/dateien", None), ("GET", "/api/einstellungen", None)):
            self.assertEqual(self.st(method, path, body)[0], 403, path)

    def test_andere_rollen_ohne_anfrage(self):
        for rolle in ("suche", "dateien", "einstellungen", "notizen", "sperre", "einrichtung", "vorlage", "rechner"):
            self.assertEqual(self.st("GET", "/api/store/anfrage", role=rolle)[0], 403, rolle)
        # die Such-Seite darf den Store öffnen („Im App-Store suchen“), aber nicht selbst suchen
        self.assertEqual(self.st("POST", "/api/befehle/store.oeffnen", {"text": "x"}, role="suche")[0], 200)
        self.assertEqual(self.st("POST", "/api/befehle/store.suchen", {"text": "x"}, role="suche")[0], 403)
        self.assertEqual(self.st("POST", "/api/befehle/store.mitgeliefert", {}, role="suche")[0], 403)

    def test_ohne_store_501(self):
        api = Api(self.core, None, commands.build(self.core, None, None))
        self.assertEqual(api.handle("GET", "/api/store/anfrage", {}, None, role="store")[0], 501)


class Seite(Base):
    """Die Seite kommt vom Daemon mit strenger CSP (Bilder nur eigene und blob:) und nur mit dem eigenen Token."""

    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.port = free_port()
        self.core.api_port = self.port
        store = neuer_store(self.tmp)
        api = Api(self.core, None, commands.build(self.core, None, None, store=store), store=store)
        self.srv = TcpServer(self.port, {"shell": SHELL, "store": "store-token-0123456789abcdefghij"}, api, SHELL_DIR)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def get(self, path, token=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": "127.0.0.1:%d" % self.port}
        if token:
            h["X-OneHumanity-Token"] = token
        c.request("GET", path, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r.getheader("Content-Type"), r.getheader("Content-Security-Policy") or "", data

    def test_dateien_mit_csp(self):
        for pfad, typ in (("/store", "text/html"), ("/store.js", "text/javascript"), ("/store.css", "text/css")):
            st, ctype, csp, _ = self.get(pfad)
            self.assertEqual(st, 200, pfad)
            self.assertTrue(ctype.startswith(typ), ctype)
            self.assertIn("script-src 'self'", csp)
            self.assertIn("connect-src 'self'", csp)
        csp = self.get("/store")[2]
        self.assertIn("img-src 'self' blob:", csp)                   # Symbole installierter Apps
        self.assertEqual(CSP_SEITE["/store"], csp)
        self.assertNotIn("unsafe-inline", csp)

    def test_anfrage_nur_mit_token_der_seite(self):
        self.assertEqual(self.get("/api/store/anfrage")[0], 401)
        self.assertEqual(self.get("/api/store/anfrage", "store-token-0123456789abcdefghij")[0], 200)
        self.assertEqual(self.get("/api/state", "store-token-0123456789abcdefghij")[0], 403)


class SeitenQuelltext(unittest.TestCase):
    """Daten von GitHub kommen nur als Text auf die Seite: kein innerHTML & Co., keine fremden Quellen."""

    def lesen(self, name):
        with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
            return f.read()

    def test_kein_html_aus_daten(self):
        js = self.lesen("store.js")
        for verboten in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                         "setAttribute(\"on", "srcdoc", "DOMParser", "createContextualFragment"):
            self.assertNotIn(verboten, js, verboten)

    def test_nur_eigene_quellen(self):
        html = self.lesen("store.html")
        for url in re.findall(r'(?:src|href)="([^"]+)"', html):
            self.assertTrue(url.startswith("/") and not url.startswith("//"), url)
        self.assertNotIn("<script>", html)                          # kein Inline-Script
        self.assertNotIn("style=", html)
        js = self.lesen("store.js")
        self.assertNotIn("http://", js.replace("http://127.0.0.1", ""))
        self.assertNotRegex(js, r"fetch\(\s*['\"]https?:")
        for pfad in ("/store", "/store.js", "/store.css"):
            self.assertIn(pfad, STATIC)

    def test_texte_in_beiden_sprachen(self):
        js = self.lesen("store.js")
        de, en = js.split("}, {", 1)
        schluessel_de = set(re.findall(r'"([a-z]+\.[a-z_0-9]+)":', de))
        schluessel_en = set(re.findall(r'"([a-z]+\.[a-z_0-9]+)":', en.split("});", 1)[0]))
        self.assertEqual(schluessel_de, schluessel_en)
        benutzt = set(re.findall(r'T\("([a-z]+\.[a-z_0-9]+)"', js))
        benutzt |= set(re.findall(r'data-t(?:-[a-z]+)?="([a-z]+\.[a-z_0-9]+)"', self.lesen("store.html")))
        self.assertLessEqual(benutzt, schluessel_de)


if __name__ == "__main__":
    unittest.main()
