"""E4: Vorlagen-Kachel – Platzhalter, Whitelist, Werte, Rolle "vorlage", Schema, Kern."""
import json
import os
import shutil
import tempfile
import threading
import time
import unittest

from onehumanity_os import commands, schema
from onehumanity_os import vorlage as V
from onehumanity_os.core import ApiError, VORLAGE_URL
from onehumanity_os.server import Api, TcpServer
from onehumanity_os.workspace import Workspaces
from tests.unit.test_core import Base
from tests.unit.test_server import free_port

SHELL, SUCHE, VORL = "s" * 43, "u" * 43, "v" * 43


class Rein(unittest.TestCase):
    def test_zerlegen(self):
        self.assertEqual(V.zerlegen("Es ist {zeit}. {foo} {akku}!"),
                         [["text", "Es ist "], ["var", "zeit"], ["text", ". "], ["unbekannt", "{foo}"],
                          ["text", " "], ["var", "akku"], ["text", "!"]])
        self.assertEqual(V.zerlegen("{ zeit } {zeit-x} {}"), [["text", "{ zeit } {zeit-x} {}"]])
        self.assertEqual(V.zerlegen(""), [])

    def test_unbekannte(self):
        self.assertEqual(V.unbekannte("{token} {zeit} {token} {Zeit}"), ["{Zeit}", "{token}"])

    def test_whitelist_ohne_geheimes(self):
        self.assertEqual(set(V.NAMEN), {"zeit", "datum", "akku", "netz", "arbeitsraum", "layout", "kacheln_anzahl",
                                        "stromsparen", "netzteil"})
        for bad in ("token", "url", "pfad", "passwort"):
            self.assertNotIn(bad, V.NAMEN)

    def test_injektion_bleibt_text(self):
        t = '<img src=x onerror="alert(1)">{zeit}<script>alert(2)</script>'
        teile = V.zerlegen(t)
        self.assertEqual(teile[0], ["text", '<img src=x onerror="alert(1)">'])
        self.assertEqual(teile[2], ["text", "<script>alert(2)</script>"])

    def test_text_pruefen(self):
        self.assertEqual(V.pruefe_text("a\tb\nc"), "a b\nc")
        for bad in ("x" * (V.MAX_TEXT + 1), "a\x00b", "a\x1bb", 5):
            with self.assertRaises(ApiError):
                V.pruefe_text(bad)

    def test_akku_und_netz(self):
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root)
        self.assertIsNone(V.akku(root))
        ps = os.path.join(root, "class", "power_supply")
        for name, typ, cap, status in (("AC", "Mains", None, None), ("BAT0", "Battery", "87", "Charging")):
            os.makedirs(os.path.join(ps, name))
            with open(os.path.join(ps, name, "type"), "w") as f:
                f.write(typ + "\n")
            if cap:
                with open(os.path.join(ps, name, "capacity"), "w") as f:
                    f.write(cap)
                with open(os.path.join(ps, name, "status"), "w") as f:
                    f.write(status)
        self.assertEqual(V.akku(root), "87 % (lädt)")
        self.assertEqual(V.akku(root, "en"), "87% (charging)")
        proc = os.path.join(root, "proc")
        os.makedirs(os.path.join(proc, "net"))
        with open(os.path.join(proc, "net", "route"), "w") as f:
            f.write("Iface\tDestination\tGateway\n")
        self.assertEqual(V.netz(proc, root), "getrennt")
        with open(os.path.join(proc, "net", "route"), "w") as f:
            f.write("Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n"
                    "enp0s1\t00000000\t0202000A\t0003\t0\t0\t100\t00000000\n")
        os.makedirs(os.path.join(root, "class", "net", "enp0s1"))
        with open(os.path.join(root, "class", "net", "enp0s1", "operstate"), "w") as f:
            f.write("up\n")
        self.assertEqual(V.netz(proc, root), "verbunden")


class MitKern(Base):
    def setUp(self):
        Base.setUp(self)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.core.vorlage_url = lambda: "http://127.0.0.1:7777/vorlage#token=x"
        self.v = V.Vorlage(self.core, self.dir, sys_root=self.dir, proc_root=self.dir,
                           uhr=lambda: time.mktime((2026, 12, 4, 21, 5, 9, 0, 0, -1)))

    def test_werte(self):
        self.open("https://a.example/")
        w = self.v.werte()
        self.assertEqual(w["zeit"], "21:05:09")
        self.assertEqual(w["datum"], "04.12.2026")
        self.assertEqual(w["akku"], V.FEHLT)      # kein Akku -> "–"
        self.assertEqual(w["arbeitsraum"], V.FEHLT)
        self.assertEqual(w["layout"], "Hälften")
        self.assertEqual(w["kacheln_anzahl"], "1")
        self.assertEqual(set(w), set(V.NAMEN))

    def test_stromsparen_und_netzteil(self):
        w = self.v.werte()
        self.assertEqual([w["stromsparen"], w["netzteil"]], [V.FEHLT, V.FEHLT])     # ohne Einstellungen
        stand = {"modus": "automatisch", "wirksam": False, "netzteil": True}
        self.core.extra_state["stromsparen"] = lambda: dict(stand)
        self.v._cache_t -= 10
        w = self.v.werte()
        self.assertEqual([w["stromsparen"], w["netzteil"]], ["aus", "ja"])
        stand.update(wirksam=True, netzteil=False)
        self.v._cache_t -= 10
        w = self.v.werte()
        self.assertEqual([w["stromsparen"], w["netzteil"]], ["an", "nein"])

    def test_englisch(self):
        """3zh (21.12.): Werte, Beschreibungen und Standardtext in der Sprache des Systems; ein eigener Text bleibt."""
        self.open("https://a.example/")
        self.core.extra_state["stromsparen"] = lambda: {"wirksam": True, "netzteil": False}
        w = self.v.werte("en")
        self.assertEqual([w["datum"], w["layout"], w["netz"], w["stromsparen"], w["netzteil"], w["zeit"]],
                         ["04/12/2026", "Halves", "disconnected", "on", "no", "21:05:09"])
        de = self.v.werte("de")                                   # derselbe Zwischenspeicher, deutsch
        self.assertEqual([de["datum"], de["layout"], de["netz"], de["stromsparen"], de["netzteil"]],
                         ["04.12.2026", "Hälften", "getrennt", "an", "nein"])
        self.core.extra_state["sprache"] = lambda: "en"
        k = self.v.fuer_kachel()
        self.assertEqual(k["teile"], V.zerlegen(V.STANDARD_TEXT_EN))
        self.assertEqual(k["werte"]["layout"], "Halves")
        b = self.v.fuer_bearbeiten()
        self.assertEqual(b["text"], V.STANDARD_TEXT_EN)
        self.assertEqual({x["name"]: x["beschreibung"] for x in b["variablen"]}, V.VARIABLEN_EN)
        self.assertEqual(set(V.VARIABLEN_EN), set(V.NAMEN))
        self.v.setzen("Hallo {zeit}")                              # eigener Text: bleibt in jeder Sprache
        self.assertEqual(self.v.fuer_kachel()["teile"], V.zerlegen("Hallo {zeit}"))
        self.core.extra_state["sprache"] = lambda: "de"
        self.assertEqual(self.v.fuer_bearbeiten()["text"], "Hallo {zeit}")
        self.assertEqual(V.Vorlage(self.core, self.dir).fuer_bearbeiten()["text"], "Hallo {zeit}")

    def test_langsame_werte_hoechstens_alle_5_s(self):
        self.assertEqual(self.v.werte()["kacheln_anzahl"], "0")
        self.open("https://a.example/")
        self.assertEqual(self.v.werte()["kacheln_anzahl"], "0")   # Zwischenspeicher
        self.v._cache_t -= 5.1
        self.assertEqual(self.v.werte()["kacheln_anzahl"], "1")

    def test_arbeitsraum_nach_speichern(self):
        ws = Workspaces(self.core, os.path.join(self.dir, "ws"))
        self.open("https://a.example/")
        ws.save("arbeit")
        self.v._cache_t -= 10
        self.assertEqual(self.v.werte()["arbeitsraum"], "arbeit")

    def test_setzen_speichert_und_laedt(self):
        r = self.v.setzen("Hallo {zeit} {quatsch}")
        self.assertEqual(r["unbekannt"], ["{quatsch}"])
        st = os.stat(os.path.join(self.dir, "vorlage.json"))
        self.assertEqual(st.st_mode & 0o777, 0o600)
        v2 = V.Vorlage(self.core, self.dir)
        self.assertEqual(v2.text, "Hallo {zeit} {quatsch}")
        self.assertEqual(v2.fuer_bearbeiten()["unbekannt"], ["{quatsch}"])

    def test_kaputte_datei(self):
        with open(os.path.join(self.dir, "vorlage.json"), "w") as f:
            f.write('{"text": "a", "mehr": 1}')
        v = V.Vorlage(self.core, self.dir)
        self.assertIn("ungültig", v.fehler)
        self.assertEqual(v.text, V.STANDARD_TEXT)

    def test_vorlagen_kachel_im_kern(self):
        r = self.core.open_tile(None, art="vorlage")
        t = self.core.tiles[r["id"]]
        self.assertEqual(t.art, "vorlage")
        self.assertEqual(t.url, VORLAGE_URL)
        p = [x for x in self.procs if x.key == "sys-vorlage-" + t.id]
        self.assertEqual(len(p), 1, "eigener Schlüssel ohne tile- (nicht in der Web-cgroup)")
        self.assertIn("/vorlage#token=", p[0].url)
        # Export ohne URL und ohne Token
        ws = Workspaces(self.core, os.path.join(self.dir, "ws"))
        exp = ws.export()
        self.assertEqual(exp["outputs"][0]["tiles"], [{"art": "vorlage", "slot": 0}])
        self.assertNotIn("token", json.dumps(exp))
        # und wieder laden
        self.core.load_workspace(schema.validate(exp))
        self.assertEqual([t.art for t in self.core.tiles.values()], ["vorlage"])

    def test_kein_favorit(self):
        self.core.open_tile(None, art="vorlage")
        reg = commands.build(self.core, None, object(), vorlage=self.v)
        with self.assertRaises(ApiError) as cm:
            reg.call("favorit.hinzufuegen", {})
        self.assertEqual(cm.exception.code, "not_a_web_tile")

    def test_ohne_vorlagen_seite(self):
        self.core.vorlage_url = None
        with self.assertRaises(ApiError):
            self.core.open_tile(None, art="vorlage")

    def test_befehl_mit_zeilenumbruch(self):
        reg = commands.build(self.core, None, None, vorlage=self.v)
        reg.call("vorlage.setzen", {"text": "Zeile 1\nZeile 2 {datum}"})
        self.assertEqual(self.v.text, "Zeile 1\nZeile 2 {datum}")
        with self.assertRaises(ApiError):
            reg.call("vorlage.setzen", {"text": "a\x07b"})


class Schema(unittest.TestCase):
    def ws(self, tile):
        return {"version": 1, "outputs": [{"name": "A", "layout": "halves", "tiles": [tile]}]}

    def test_vorlage_im_arbeitsraum(self):
        self.assertEqual(schema.validate(self.ws({"art": "vorlage", "slot": 1}))["outputs"][0]["tiles"],
                         [{"art": "vorlage", "slot": 1}])
        for bad in ({"art": "web", "slot": 0}, {"art": "vorlage", "url": "https://a.example/", "slot": 0},
                    {"art": "vorlage"}, {"art": "vorlage", "slot": 16}):
            with self.assertRaises(schema.SchemaError):
                schema.validate(self.ws(bad))


class RolleVorlage(Base):
    def setUp(self):
        Base.setUp(self)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.port = free_port()
        self.core.api_port = self.port
        self.v = V.Vorlage(self.core, self.dir)
        api = Api(self.core, None, commands.build(self.core, None, None, vorlage=self.v), self.v)
        self.srv = TcpServer(self.port, {"shell": SHELL, "suche": SUCHE, "vorlage": VORL}, api, "/nonexistent")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, path, token, body=None, origin=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": "127.0.0.1:%d" % self.port}
        if token:
            h["X-OneHumanity-Token"] = token
        if origin:
            h["Origin"] = origin
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = json.loads(r.read() or b"null")
        c.close()
        return r.status, out

    def test_vorlage_liest_nur_variablen(self):
        st, out = self.req("GET", "/api/variablen", VORL)
        self.assertEqual(st, 200)
        self.assertEqual(set(out), {"teile", "werte"})
        self.assertNotIn(SHELL, json.dumps(out))
        for method, path, body in (("GET", "/api/state", None), ("GET", "/api/vorlage", None),
                                   ("POST", "/api/befehle/vorlage.setzen", {"text": "x"}),
                                   ("POST", "/api/befehle/kachel.oeffnen", {"url": "https://a.example/"}),
                                   ("GET", "/api/befehle", None), ("GET", "/api/suche", None),
                                   ("GET", "/api/workspace", None)):
            st, out = self.req(method, path, VORL, body)
            self.assertEqual(st, 403, (method, path, out))

    def test_ohne_oder_mit_falschem_token_oder_fremdem_origin(self):
        self.assertEqual(self.req("GET", "/api/variablen", None)[0], 401)
        self.assertEqual(self.req("GET", "/api/variablen", "geraten")[0], 401)
        self.assertEqual(self.req("GET", "/api/variablen", VORL, origin="http://evil.example")[0], 403)

    def test_suche_bearbeitet(self):
        st, out = self.req("GET", "/api/vorlage", SUCHE)
        self.assertEqual(st, 200)
        self.assertEqual(len(out["variablen"]), len(V.NAMEN))
        st, out = self.req("POST", "/api/befehle/vorlage.setzen", SUCHE, {"text": "Uhr: {zeit}"})
        self.assertEqual(st, 200, out)
        self.assertEqual(self.v.text, "Uhr: {zeit}")
        self.assertEqual(self.req("GET", "/api/variablen", SUCHE)[0], 403)


if __name__ == "__main__":
    unittest.main()
