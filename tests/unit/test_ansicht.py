"""Ansicht (7.12.): eine Datei in einer eigenen System-Kachel – Kern, Rolle "ansicht", Befehl, Suche, Seite."""
import json
import os
import re
import time
import unittest
from unittest import mock

from onehumanity_os import ansicht, schema, suche
from onehumanity_os import core as C
from onehumanity_os.core import SYSTEM_ARTEN, ApiError
from onehumanity_os.server import CSP, CSP_SEITE, DATEIEN_BEFEHLE, ROLES, STATIC
from onehumanity_os.workspace import Workspaces
from tests.unit.test_core import Base, FakeProc
from tests.unit.test_dateien_api import DAT, PNG, SHELL, SUCHE, MitServer

ANS = "a" * 43
SHELL_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "shell")


def entscheidet(regeln, url):
    """Wie WebKits Inhaltsfilter: Regeln der Reihe nach; "block" sperrt, "ignore-previous-rules" hebt auf."""
    gesperrt = False
    for r in regeln:
        if re.search(r["trigger"]["url-filter"], url, re.IGNORECASE):
            gesperrt = r["action"]["type"] == "block"
    return not gesperrt


class Inhaltsfilter(unittest.TestCase):
    def test_nur_der_daemon(self):
        regeln = json.loads(ansicht.inhaltsfilter(7777))
        erlaubt = ["http://127.0.0.1:7777/ansicht", "http://127.0.0.1:7777/api/ansicht/abc/inhalt",
                   "blob:http://127.0.0.1:7777/0b1c-2d3e"]
        gesperrt = ["https://bank.example/", "http://evil.example/", "http://127.0.0.1:7778/",
                    "http://127.0.0.1:7777.evil.example/", "http://localhost:7777/", "ws://127.0.0.1:7777/",
                    "wss://evil.example/", "HTTPS://EVIL.EXAMPLE/", "http://127.0.0.10:7777/"]
        for url in erlaubt:
            self.assertTrue(entscheidet(regeln, url), url)
        for url in gesperrt:
            self.assertFalse(entscheidet(regeln, url), url)

    def test_port_wird_geprueft(self):
        for port in (None, 0, 65536, True, "7777", 7777.0):
            with self.assertRaises(ValueError):
                ansicht.inhaltsfilter(port)


class Kern(Base):
    def setUp(self):
        Base.setUp(self)
        self.filter = []
        alt = self.core.make_process

        def make(key, url, bg, on_exit, on_url=None, inhaltsfilter=None):
            if inhaltsfilter is None:
                return alt(key, url, bg, on_exit, on_url)
            self.filter.append((key, inhaltsfilter))
            p = FakeProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p

        self.core.make_process = make
        self.core.system_urls["ansicht"] = lambda k: "http://127.0.0.1:7777/ansicht#token=x&ansicht=" + k
        self.core.dateien_url = lambda: "http://127.0.0.1:7777/dateien#token=x"

    def oeffnen(self, name="Foto.png", typ="bild", ordner="Eingang"):
        r = self.core.datei_ansicht(ordner, name, typ)
        self.map_all()
        return r

    def test_daneben_und_waechst(self):
        self.core.set_layout("OUT-1", "full")
        d = self.core.open_tile(None, art="dateien")["id"]
        self.map_all()
        r = self.oeffnen()
        t = self.core.tiles[r["id"]]
        self.assertEqual(t.art, "ansicht")
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual(o["layout"], "halves")                  # Voll -> Hälften: Dateien links, Datei rechts
        self.assertEqual(self.rect(d), (0, 0, 640, 748))
        self.assertEqual(self.rect(r["id"]), (640, 0, 640, 748))
        self.assertEqual(self.core.focused_tile, r["id"])
        # eigener Prozess außerhalb der Web-cgroup, mit Inhaltsfilter, die Kennung nur im Fragment
        self.assertEqual(self.filter, [("sys-ansicht-" + t.id, ansicht.inhaltsfilter(7777))])
        self.assertTrue(t.proc.url.endswith("#token=x&ansicht=" + t.ansicht["id"]))
        self.assertGreaterEqual(len(t.ansicht["id"]), 22)       # 128 Bit (token_urlsafe(16))

    def test_dieselbe_datei_kommt_nach_vorn(self):
        a = self.oeffnen()
        self.oeffnen("Brief.txt", "text")
        b = self.oeffnen()
        self.assertEqual((b["id"], b.get("schon_offen")), (a["id"], True))
        self.assertEqual(self.core.focused_tile, a["id"])
        self.assertEqual(sorted(t.ansicht["name"] for t in self.core.tiles.values()), ["Brief.txt", "Foto.png"])

    def test_kennung_gilt_nur_solange_die_kachel_offen_ist(self):
        r = self.oeffnen()
        kennung = self.core.tiles[r["id"]].ansicht["id"]
        self.assertEqual(self.core.ansicht_datei(kennung), {"ordner": "Eingang", "name": "Foto.png", "typ": "bild"})
        for falsch in ("x", kennung[:-1], kennung + "A", "ä" * 3, ""):
            with self.assertRaises(ApiError) as e:
                self.core.ansicht_datei(falsch)
            self.assertEqual(e.exception.status, 404)
        self.core.close_tile(r["id"])
        with self.assertRaises(ApiError):
            self.core.ansicht_datei(kennung)

    def test_name_in_leiste_und_suche(self):
        r = self.oeffnen("Plan <b>.pdf", "pdf")
        o = self.core.snapshot()["outputs"][0]
        t = [x for x in o["tiles"] if x["id"] == r["id"]][0]
        self.assertEqual((t["art"], t["titel"]), ("ansicht", "Plan <b>.pdf"))
        k = [x for x in self.core.tile_list() if x["id"] == r["id"]][0]
        self.assertEqual(k["titel"], "Plan <b>.pdf")
        v = suche.vorschlaege("plan", {"kacheln": self.core.tile_list()})
        self.assertEqual([(x["titel"], x["befehl"]) for x in v if x["art"] == "kachel"],
                         [("Plan <b>.pdf", "kachel.zeigen")])

    def test_nicht_im_arbeitsraum(self):
        self.open("https://a.example/")
        self.oeffnen()
        out = Workspaces(self.core, None).export()
        kacheln = [k for o in out["outputs"] for k in o["tiles"]]
        self.assertEqual(kacheln, [{"url": "https://a.example/", "slot": 0}])
        schema.validate(out)

    def test_link_oeffnet_daneben_und_die_ansicht_startet_neu(self):
        self.core.set_layout("OUT-1", "full")
        d = self.core.open_tile(None, art="dateien")["id"]
        self.map_all()
        r = self.oeffnen("Verweis.pdf", "pdf")
        t = self.core.tiles[r["id"]]
        alt = t.proc
        # cog meldet auch die PDF (blob:), Seiten des Daemons und den Betrachter von WebKit: dabei passiert nichts
        for eigen in ("blob:http://127.0.0.1:7777/0b1c2d", "http://127.0.0.1:7777/ansicht", "about:blank",
                      "webkit-pdfjs-viewer://pdfjs/web/viewer.html", "file:///etc/passwd", "javascript:alert(1)",
                      "http://localhost:7777/api/state"):
            alt.on_url(alt, eigen)
        self.assertEqual(sorted(self.core.tiles), sorted([d, r["id"]]))
        self.assertFalse(alt.stopping)
        # Link in der PDF: sein Ziel in einer Web-Kachel daneben (Hälften -> Spalten), sie hat den Fokus
        alt.on_url(alt, "https://example.org/info")
        alt.on_url(alt, "https://example.org/info")       # cog: Fehlerseite unter derselben Adresse – kein zweites Mal
        self.map_all()
        web = [k for k in self.core.tiles.values() if k.art == "web"]
        self.assertEqual([k.url for k in web], ["https://example.org/info"])
        self.assertEqual(self.core.snapshot()["outputs"][0]["layout"], "columns")
        # Dateien bleibt links, die Ansicht rechts, der Link kommt dazwischen (L.umziehen, 11.12.)
        self.assertEqual([self.rect(i)[0] for i in (d, web[0].id, r["id"])], sorted(self.rect(i)[0] for i in
                                                                                   (d, r["id"], web[0].id)))
        self.assertEqual(self.core.focused_tile, web[0].id)
        # Die Ansicht startet neu, sobald ihr alter Prozess beendet ist: dieselbe Datei, derselbe Platz
        self.assertTrue(alt.stopping and t.neustart)
        alt.on_exit(alt)
        self.map_all()
        neu = self.core.tiles[r["id"]].proc
        self.assertIsNot(neu, alt)
        self.assertEqual(neu.key, "sys-ansicht-%s-2" % r["id"])
        self.assertEqual(neu.url, alt.url)
        self.assertEqual([k for k, _f in self.filter], ["sys-ansicht-" + r["id"], "sys-ansicht-%s-2" % r["id"]])
        self.assertFalse(self.core.tiles[r["id"]].neustart)
        self.assertEqual(self.core.focused_tile, web[0].id)    # der Fokus bleibt beim Link
        self.assertEqual(self.rect(r["id"])[0], sorted(self.rect(i)[0] for i in self.core.tiles)[2])   # derselbe Platz
        # auch der neue Prozess meldet Links
        neu.on_url(neu, "https://example.org/zwei")
        self.assertEqual(sorted(k.url for k in self.core.tiles.values() if k.art == "web"),
                         ["https://example.org/info", "https://example.org/zwei"])

    def test_link_ohne_platz_die_ansicht_kommt_trotzdem_wieder(self):
        r = self.oeffnen("Verweis.pdf", "pdf")
        alt = self.core.tiles[r["id"]].proc
        with mock.patch.object(C, "MAX_TILES", 1):
            alt.on_url(alt, "https://example.org/")
        self.assertEqual(list(self.core.tiles), [r["id"]])
        alt.on_exit(alt)
        self.map_all()
        self.assertIsNot(self.core.tiles[r["id"]].proc, alt)

    def test_hoechstens_vier_links_je_minute(self):
        # Eine Datei, die selbst immer wieder hinaus will (nach jedem Neustart gleich wieder): begrenzt
        r = self.oeffnen("Verweis.pdf", "pdf")
        for i in range(6):
            p = self.core.tiles[r["id"]].proc
            p.on_url(p, "https://example.org/%d" % i)
            if p.stopping:
                p.on_exit(p)
                self.map_all()
        web = [k.url for k in self.core.tiles.values() if k.art == "web"]
        self.assertEqual(len(web), C.ANSICHT_LINKS_JE_MINUTE)
        t = self.core.tiles[r["id"]]
        self.assertFalse(t.neustart or t.proc.stopping)      # danach bleibt sie, wie sie ist (Fehlerseite)
        with mock.patch.object(C.time, "monotonic", return_value=time.monotonic() + 61):
            t.proc.on_url(t.proc, "https://example.org/spaeter")
        self.assertIn("https://example.org/spaeter", [k.url for k in self.core.tiles.values()])

    def test_link_dann_geschlossen_kein_neustart(self):
        r = self.oeffnen("Verweis.pdf", "pdf")
        alt = self.core.tiles[r["id"]].proc
        alt.on_url(alt, "https://example.org/")
        self.core.close_tile(r["id"])
        alt.on_exit(alt)
        self.assertNotIn(r["id"], self.core.tiles)
        self.assertEqual([k.url for k in self.core.tiles.values()], ["https://example.org/"])

    def test_nur_mit_datei(self):
        for kw in ({"art": "ansicht"}, {"art": "ansicht", "ansicht": None}):
            with self.assertRaises(ApiError) as e:
                self.core.open_tile(None, **kw)
            self.assertEqual(e.exception.status, 501)
        del self.core.system_urls["ansicht"]
        with self.assertRaises(ApiError) as e:
            self.core.datei_ansicht("Eingang", "Foto.png", "bild")
        self.assertEqual(e.exception.status, 501)
        self.assertEqual(self.core.tiles, {})
        # keine System-Art: kein leeres Öffnen aus App-Raster, Suche oder Arbeitsraum
        self.assertNotIn("ansicht", SYSTEM_ARTEN)
        self.assertNotIn("ansicht", schema.SYSTEM_ARTEN)


class Server(Base):
    # Aufbau wie in test_dateien_api (ohne dessen Tests zu erben)
    req = MitServer.req
    tearDown = MitServer.tearDown

    def setUp(self):
        MitServer.setUp(self)
        self.srv.tokens["ansicht"] = ANS.encode("ascii")
        self.core.system_urls["ansicht"] = lambda k: "http://127.0.0.1:%d/ansicht#token=x&ansicht=%s" % (self.port, k)
        alt = self.core.make_process

        def make(key, url, bg, on_exit, on_url=None, inhaltsfilter=None):
            return alt(key, url, bg, on_exit, on_url)

        self.core.make_process = make
        with open(os.path.join(self.tmp, "Dateien", "Eingang", "Liste.zip"), "wb") as f:
            f.write(b"PK")

    def oeffnen(self, name, token=DAT):
        st, out, _ = self.req("POST", "/api/befehle/datei.oeffnen", token, {"ordner": "Eingang", "name": name})
        if st != 200:
            return st, out
        t = self.core.tiles[out["ergebnis"]["id"]]
        return st, t.ansicht["id"]

    def test_bild_text_pdf(self):
        st, k = self.oeffnen("Foto.png")
        self.assertEqual(st, 200, k)
        st, out, _ = self.req("GET", "/api/ansicht/" + k, ANS)
        self.assertEqual((st, out), (200, {"name": "Foto.png", "anzeige": "Foto", "typ": "bild", "ordner": "Eingang"}))
        st, raw, r = self.req("GET", "/api/ansicht/%s/inhalt" % k, ANS)
        self.assertEqual((st, raw, r.getheader("Content-Type")), (200, PNG, "image/png"))
        self.assertEqual(r.getheader("X-Content-Type-Options"), "nosniff")
        _st, k = self.oeffnen("Brief.txt")
        st, out, _ = self.req("GET", "/api/ansicht/%s/inhalt" % k, ANS)
        self.assertEqual((st, out), (200, {"text": "Hallo <b>Welt</b>", "abgeschnitten": False}))
        _st, k = self.oeffnen("Bericht.pdf")
        st, raw, r = self.req("GET", "/api/ansicht/%s/inhalt" % k, ANS)
        self.assertEqual((st, raw, r.getheader("Content-Type")), (200, b"%PDF", "application/pdf"))

    def test_grenzen(self):
        _st, k = self.oeffnen("Bericht.pdf")
        with mock.patch.object(ansicht, "MAX_PDF", 3):
            self.assertEqual(self.req("GET", "/api/ansicht/%s/inhalt" % k, ANS)[0], 413)
        _st, k = self.oeffnen("Brief.txt")
        with mock.patch.object(ansicht, "MAX_TEXT", 5):
            st, out, _ = self.req("GET", "/api/ansicht/%s/inhalt" % k, ANS)
        self.assertEqual((st, out), (200, {"text": "Hallo", "abgeschnitten": True}))

    def test_befehl_prueft_datei_und_typ(self):
        self.assertEqual(self.oeffnen("Bild.svg")[0], 415)          # SVG nie (kann Skripte enthalten)
        self.assertEqual(self.oeffnen("Liste.zip")[0], 415)
        self.assertEqual(self.oeffnen("Fehlt.png")[0], 404)
        self.assertEqual(self.oeffnen("../Foto.png")[0], 400)
        self.assertEqual(self.oeffnen(".papierkorb")[0], 400)
        st, out, _ = self.req("POST", "/api/befehle/datei.oeffnen", DAT, {"ordner": "..", "name": "Foto.png"})
        self.assertEqual(st, 400, out)
        self.assertEqual(self.core.tiles, {})
        self.assertIn("datei.oeffnen", DATEIEN_BEFEHLE)
        self.assertIn("datei.oeffnen", suche.BEFEHLE)
        self.assertEqual(self.oeffnen("Foto.png", SUCHE)[0], 200)   # aus der Suche (Enter auf einer Datei)

    def test_datei_weg(self):
        _st, k = self.oeffnen("Foto.png")
        os.remove(os.path.join(self.tmp, "Dateien", "Eingang", "Foto.png"))
        self.assertEqual(self.req("GET", "/api/ansicht/%s/inhalt" % k, ANS)[0], 404)

    def test_rolle_ansicht_darf_nur_lesen(self):
        _st, k = self.oeffnen("Foto.png")
        for method, path, body in (("GET", "/api/state", None), ("GET", "/api/dateien", None),
                                   ("GET", "/api/dateien/inhalt?ordner=Eingang&name=Brief.txt", None),
                                   ("POST", "/api/befehle/datei.oeffnen", {"ordner": "Eingang", "name": "Brief.txt"}),
                                   ("POST", "/api/befehle/kachel.schliessen", {}), ("GET", "/api/befehle", None),
                                   ("GET", "/api/suche", None)):
            st, out, _ = self.req(method, path, ANS, body)
            self.assertEqual(st, 403, (method, path, out))
        # Andere Rollen lesen keine Ansicht, ohne Token gar nichts; unbekannte Kennung: 404
        for token, status in ((DAT, 403), (SUCHE, 403), (None, 401)):
            self.assertEqual(self.req("GET", "/api/ansicht/" + k, token)[0], status, token)
        self.assertEqual(self.req("GET", "/api/ansicht/%s/inhalt" % ("x" * 22), ANS)[0], 404)
        self.assertEqual(self.req("GET", "/api/ansicht/" + k, SHELL)[0], 200)

    def test_seite_und_csp(self):
        st, _raw, r = self.req("GET", "/ansicht", None)
        self.assertEqual(st, 200)
        csp = r.getheader("Content-Security-Policy")
        self.assertEqual(csp, CSP_SEITE["/ansicht"])
        for teil in ("script-src 'self';", "style-src 'self' 'unsafe-inline';", "img-src 'self' blob:;",
                     "connect-src 'self';", "default-src 'none';", "frame-ancestors 'none'"):
            self.assertIn(teil, csp)
        # nur diese Seite: der PDF-Betrachter von WebKit setzt Stile inline
        self.assertEqual([p for p, c in CSP_SEITE.items() if "unsafe-inline" in c], ["/ansicht"])
        self.assertNotIn("unsafe-inline", CSP)
        self.assertIn("ansicht", ROLES)


class SeitenQuelltext(unittest.TestCase):
    def lesen(self, name):
        with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
            return f.read()

    def test_nur_text_und_eigene_quellen(self):
        js, html = self.lesen("ansicht.js"), self.lesen("ansicht.html")
        for verboten in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                         "srcdoc", "DOMParser", "localStorage", "sessionStorage", "<iframe", "<embed"):
            self.assertNotIn(verboten, js, verboten)
        for url in re.findall(r'(?:src|href)="([^"]+)"', html):
            self.assertTrue(url.startswith("/") and not url.startswith("//"), url)
        self.assertNotIn("<script>", html)
        self.assertNotIn("style=", html)
        self.assertNotRegex(js, r"https?://")
        self.assertIn('history.replaceState(null, "", "/ansicht")', js)
        self.assertIn('{ type: "application/pdf" }', js)              # fester Typ, nie aus der Datei
        for pfad in ("/ansicht", "/ansicht.js", "/ansicht.css"):
            self.assertIn(pfad, STATIC)

    def test_texte_in_beiden_sprachen(self):
        js = self.lesen("ansicht.js")
        teil = js.split("window.Texte.dazu({", 1)[1].split("});", 1)[0]
        de, en = teil.split("}, {", 1)
        schluessel = set(re.findall(r'"(ansicht\.[a-z_]+)":', de))
        self.assertEqual(schluessel, set(re.findall(r'"(ansicht\.[a-z_]+)":', en)))
        self.assertLessEqual(set(re.findall(r'T\("(ansicht\.[a-z_]+)"', js)), schluessel)

    def test_dateien_kennt_dieselben_typen(self):
        js = self.lesen("dateien.js")
        typen = re.search(r"const ANSICHT_TYPEN = \[([^\]]*)\]", js).group(1)   # bis die Liste vom Daemon da ist
        self.assertEqual(tuple(re.findall(r'"([a-z]+)"', typen)), ansicht.TYPEN)


class SucheDateien(unittest.TestCase):
    def test_bild_text_pdf_oeffnet_enter_gleich(self):
        dateien = [{"anzeige": "Urlaub", "name": "Urlaub.%s" % e, "ordner": "Eingang", "typ": t}
                   for e, t in (("jpg", "bild"), ("txt", "text"), ("pdf", "pdf"), ("zip", "archiv"), ("mp3", "audio"))]
        v = [x for x in suche.vorschlaege("urlaub", {"dateien": dateien}) if x["art"] == "datei"]
        self.assertEqual({x["args"]["name"]: x["befehl"] for x in v},
                         {"Urlaub.jpg": "datei.oeffnen", "Urlaub.txt": "datei.oeffnen", "Urlaub.pdf": "datei.oeffnen",
                          "Urlaub.zip": "dateien.oeffnen", "Urlaub.mp3": "dateien.oeffnen"})


if __name__ == "__main__":
    unittest.main()
