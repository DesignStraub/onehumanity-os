"""F6: Rolle "dateien" am Server, Befehle, Suche, System-Kachel im Kern und im Arbeitsraum."""
import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest

from onehumanity_os import commands, schema, suche
from onehumanity_os.core import DATEIEN_URL, ApiError
from onehumanity_os.dateien import Dateien
from onehumanity_os.server import Api, TcpServer
from onehumanity_os.workspace import Workspaces
from tests.unit.test_core import Base
from tests.unit.test_server import free_port

SHELL, SUCHE, VORL, DAT = "s" * 43, "u" * 43, "v" * 43, "d" * 43
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 20


class MitServer(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        w = os.path.join(self.tmp, "Dateien")
        self.d = Dateien(w, os.path.join(w, ".papierkorb"))
        self.d.liste()
        for name, inhalt in (("Brief.txt", b"Hallo <b>Welt</b>"), ("Foto.png", PNG), ("Bild.svg", b"<svg/>"),
                             ("Bericht.pdf", b"%PDF")):
            with open(os.path.join(w, "Eingang", name), "wb") as f:
                f.write(inhalt)
        self.core.dateien_url = lambda: "http://127.0.0.1:7777/dateien#token=x"
        self.port = free_port()
        self.core.api_port = self.port
        self.reg = commands.build(self.core, None, None, dateien=self.d)
        api = Api(self.core, None, self.reg, None, None, self.d)
        self.srv = TcpServer(self.port, {"shell": SHELL, "suche": SUCHE, "vorlage": VORL, "dateien": DAT},
                             api, os.path.join(os.path.dirname(__file__), "..", "..", "shell"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, path, token, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": "127.0.0.1:%d" % self.port}
        if token:
            h["X-OneHumanity-Token"] = token
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        ctype = r.getheader("Content-Type") or ""
        return r.status, (json.loads(raw or b"null") if ctype.startswith("application/json") else raw), r

    def test_liste(self):
        st, out, _ = self.req("GET", "/api/dateien", DAT)
        self.assertEqual(st, 200)
        self.assertEqual(sorted(d["name"] for d in out["dateien"]), ["Bericht.pdf", "Bild.svg", "Brief.txt", "Foto.png"])
        self.assertEqual(out["papierkorb"], [])
        self.assertNotIn(self.tmp, json.dumps(out))

    def test_vorschau(self):
        st, out, _ = self.req("GET", "/api/dateien/inhalt?ordner=Eingang&name=Brief.txt", DAT)
        self.assertEqual((st, out["text"]), (200, "Hallo <b>Welt</b>"))
        st, raw, r = self.req("GET", "/api/dateien/inhalt?ordner=Eingang&name=Foto.png", DAT)
        self.assertEqual((st, raw, r.getheader("Content-Type")), (200, PNG, "image/png"))
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        for name in ("Bild.svg", "Bericht.pdf"):
            st, out, _ = self.req("GET", "/api/dateien/inhalt?ordner=Eingang&name=" + name, DAT)
            self.assertEqual(st, 415, name)
        for q in ("ordner=..&name=passwd", "ordner=Eingang&name=../../x.txt", "ordner=.papierkorb&name=a.txt",
                  "ordner=Eingang"):
            st, out, _ = self.req("GET", "/api/dateien/inhalt?" + q, DAT)
            self.assertIn(st, (400, 404), q)

    def test_rolle_dateien_darf_nur_datei_befehle(self):
        st, out, _ = self.req("POST", "/api/befehle/datei.umbenennen", DAT,
                              {"ordner": "Eingang", "name": "Brief.txt", "neu": "Antwort"})
        self.assertEqual(st, 200, out)
        for method, path, body in (("GET", "/api/state", None), ("POST", "/api/befehle/kachel.oeffnen",
                                   {"url": "https://a.example/"}), ("GET", "/api/suche", None),
                                   ("POST", "/api/befehle/dateien.oeffnen", {}), ("GET", "/api/variablen", None),
                                   ("GET", "/api/befehle", None)):
            st, out, _ = self.req(method, path, DAT, body)
            self.assertEqual(st, 403, (method, path, out))

    def test_andere_rollen(self):
        self.assertEqual(self.req("GET", "/api/dateien", VORL)[0], 403)
        self.assertEqual(self.req("GET", "/api/dateien", SUCHE)[0], 403)
        self.assertEqual(self.req("GET", "/api/dateien", None)[0], 401)
        self.assertEqual(self.req("POST", "/api/befehle/datei.loeschen", SUCHE,
                                  {"ordner": "Eingang", "name": "Brief.txt"})[0], 403)

    def test_seite_mit_eigener_csp(self):
        st, raw, r = self.req("GET", "/dateien", None)
        self.assertEqual(st, 200)
        csp = r.getheader("Content-Security-Policy")
        self.assertIn("img-src 'self' blob:", csp)
        self.assertIn("script-src 'self';", csp)
        self.assertNotIn("blob:", self.req("GET", "/", None)[2].getheader("Content-Security-Policy"))

    def test_suche_findet_dateien_und_oeffnet(self):
        st, out, _ = self.req("GET", "/api/suche?q=brief", SUCHE)
        v = [x for x in out["vorschlaege"] if x["art"] == "datei"]
        self.assertEqual(v[0]["args"], {"ordner": "Eingang", "name": "Brief.txt"})
        st, out, _ = self.req("POST", "/api/befehle/dateien.oeffnen", SUCHE, v[0]["args"])
        self.assertEqual(st, 200, out)
        self.assertEqual(self.d.auswahl, {"ordner": "Eingang", "name": "Brief.txt"})
        self.assertEqual([t.art for t in self.core.tiles.values()], ["dateien"])
        # zweites Mal: keine zweite Kachel
        self.req("POST", "/api/befehle/dateien.oeffnen", SUCHE, {})
        self.assertEqual(len(self.core.tiles), 1)

    def test_kachel_im_kern_und_arbeitsraum(self):
        self.reg.call("dateien.oeffnen", {})
        t = list(self.core.tiles.values())[0]
        self.assertEqual((t.art, t.url), ("dateien", DATEIEN_URL))
        p = [x for x in self.procs if x.key == "sys-dateien-" + t.id]
        self.assertEqual(len(p), 1, "eigener Schlüssel ohne tile- (nicht in der Web-cgroup)")
        self.assertIn("/dateien#token=", p[0].url)
        exp = Workspaces(self.core, os.path.join(self.tmp, "ws")).export()
        self.assertEqual(exp["outputs"][0]["tiles"], [{"art": "dateien", "slot": 0}])
        self.core.load_workspace(schema.validate(exp))
        self.assertEqual([t.art for t in self.core.tiles.values()], ["dateien"])
        with self.assertRaises(ApiError) as cm:
            self.reg.call("favorit.hinzufuegen", {})
        self.assertEqual(cm.exception.code, "not_a_web_tile")

    def test_unbekannte_art(self):
        with self.assertRaises(ApiError):
            self.core.open_tile(None, art="terminal")
        with self.assertRaises(schema.SchemaError):
            schema.validate({"version": 1, "outputs": [{"name": "A", "layout": "halves",
                                                        "tiles": [{"art": "terminal", "slot": 0}]}]})


class SucheRein(unittest.TestCase):
    def test_dateien_nur_mit_suchtext_und_hoechstens_8(self):
        quellen = {"dateien": [{"ordner": "Eingang", "name": "brief%d.txt" % i, "anzeige": "brief%d" % i,
                                "typ": "text"} for i in range(20)]}
        self.assertEqual([v for v in suche.vorschlaege("", quellen) if v["art"] == "datei"], [])
        v = [v for v in suche.vorschlaege("brief", quellen, limit=50) if v["art"] == "datei"]
        self.assertEqual(len(v), 8)
        self.assertEqual(v[0]["detail"], "Text · Eingang")
        # Ordnername allein ist kein Treffer
        self.assertEqual([v for v in suche.vorschlaege("eingang", quellen, limit=50) if v["art"] == "datei"], [])
        self.assertIn("dateien.oeffnen", suche.BEFEHLE)


if __name__ == "__main__":
    unittest.main()
