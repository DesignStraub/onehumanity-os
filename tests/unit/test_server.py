"""System-API über TCP: Rollen je Token (Shell, Suche). Echter Server auf 127.0.0.1, Schein-Compositor."""
import http.client
import json
import os
import shutil
import socket
import tempfile
import threading
import unittest

from onehumanity_os import commands
from onehumanity_os.server import Api, TcpServer
from tests.unit.test_core import Base

SHELL, SUCHE = "s" * 43, "u" * 43


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Rollen(Base):
    def setUp(self):
        Base.setUp(self)
        self.port = free_port()
        self.core.api_port = self.port
        api = Api(self.core, None, commands.build(self.core, None, None))
        self.srv = TcpServer(self.port, {"shell": SHELL, "suche": SUCHE}, api, "/nonexistent")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, path, token, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": "127.0.0.1:%d" % self.port, "X-OneHumanity-Token": token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = json.loads(r.read() or b"null")
        c.close()
        return r.status, out

    def test_suche_holt_vorschlaege(self):
        self.open("https://wiki.example/")
        st, out = self.req("GET", "/api/suche?q=wiki", SUCHE)
        self.assertEqual(st, 200)
        self.assertEqual(out["vorschlaege"][0]["befehl"], "kachel.zeigen")

    def test_suche_darf_keinen_zustand_und_keine_fremden_befehle(self):
        for method, path, body in (("GET", "/api/state", None), ("POST", "/api/tiles", {"url": "https://a.example/"}),
                                   ("GET", "/api/workspace", None), ("POST", "/api/befehle/leiste.fokus", {}),
                                   ("POST", "/api/befehle/kachel.verschieben", {"richtung": "weiter"}),
                                   ("GET", "/api/befehle", None)):
            st, out = self.req(method, path, SUCHE, body)
            self.assertEqual(st, 403, path)
            self.assertEqual(out["error"]["code"], "forbidden")

    def test_suche_erlaubte_befehle(self):
        st, out = self.req("POST", "/api/befehle/kachel.oeffnen", SUCHE, {"url": "https://a.example/"})
        self.assertEqual(st, 200, out)
        st, out = self.req("POST", "/api/befehle/kachel.oeffnen", SUCHE, {"url": "javascript:alert(1)"})
        self.assertEqual((st, out["error"]["code"]), (400, "bad_url"))

    def test_shell_darf_alles_auch_suche(self):
        self.assertEqual(self.req("GET", "/api/state", SHELL)[0], 200)
        self.assertEqual(self.req("GET", "/api/suche?q=x", SHELL)[0], 200)

    def test_falsches_token(self):
        self.assertEqual(self.req("GET", "/api/suche?q=x", "x" * 43)[0], 401)

    def test_zustand_ohne_warten(self):
        st, out = self.req("GET", "/api/suche/zustand", SUCHE)
        self.assertEqual((st, out), (200, {"seq": 0, "offen": False, "frei": False}))

    def test_zu_lange_anfrage(self):
        self.assertEqual(self.req("GET", "/api/suche?q=" + "a" * 300, SUCHE)[0], 400)

    def test_tokens_muessen_verschieden_sein(self):
        with self.assertRaises(ValueError):
            TcpServer(free_port(), {"shell": SHELL, "suche": SHELL}, None, "/x")


class Statisch(Base):
    """Feste Dateien der Shell: nur die aus STATIC, immer mit CSP; fehlt eine Datei, 404 statt Absturz."""

    def setUp(self):
        Base.setUp(self)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        with open(os.path.join(self.dir, "basis.css"), "wb") as f:
            f.write(b":root { --bg: #000; }")
        self.port = free_port()
        self.core.api_port = self.port
        self.srv = TcpServer(self.port, {"shell": SHELL}, Api(self.core, None, commands.build(self.core, None, None)),
                             self.dir)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", path, headers={"Host": "127.0.0.1:%d" % self.port})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r.getheader("Content-Type"), r.getheader("Content-Security-Policy") or "", data

    def test_basis_css_mit_csp(self):
        st, ctype, csp, data = self.get("/basis.css")
        self.assertEqual((st, ctype, data), (200, "text/css; charset=utf-8", b":root { --bg: #000; }"))
        self.assertIn("default-src 'none'", csp)

    def test_herz_svg_fehlt_oder_ist_da(self):
        self.assertEqual(self.get("/herz.svg")[0], 404)          # Shell direkt aus dem Repo: nicht da
        with open(os.path.join(self.dir, "herz.svg"), "wb") as f:
            f.write(b"<svg xmlns='http://www.w3.org/2000/svg'/>")
        st, ctype, csp, _ = self.get("/herz.svg")
        self.assertEqual((st, ctype), (200, "image/svg+xml"))
        self.assertIn("script-src 'self'", csp)                  # SVG-Datei mit derselben strengen CSP

    def test_nur_bekannte_pfade(self):
        for p in ("/../server.py", "/basis.css/", "/x.svg", "/herz.svg?x=1"):
            self.assertEqual(self.get(p)[0], 404, p)


if __name__ == "__main__":
    unittest.main()
