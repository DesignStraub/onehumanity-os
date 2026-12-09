"""Verlauf je Kachel (PLAN.md 3n): Zurück und Vor wie in einem Browser-Tab, über den Anfang der Seite hinaus.

- verlauf.py (rein): Ersetzen merkt den Schritt der alten Kachel, Zurück und Vor im Feld, höchstens MAX_SCHRITTE,
  wohin ein Zurück von außen geht (an cog oder gleich ins Feld).
- Kern: Die Suche ersetzt die aktive Kachel und merkt sie; kachel_navigieren ohne unseren cog gleich im Feld, mit
  unserem cog (Patch 0016) erst an cog, dessen Meldung „Anfang“ öffnet den vorigen Schritt; Öffnen im Feld des Stores
  und Zurück zum Store mit derselben Suche; Schritte, die nicht mehr gehen, fallen weg; was es nur einmal gibt und
  woanders offen ist, kommt nach vorn; Leiste: Knöpfe je Kachel.
- WebviewProcess: Pipe für Zurück und Vor (Lese-Ende an cog), Meldungen von cog auf stderr.
"""
import io
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from onehumanity_os import apps as A
from onehumanity_os import commands
from onehumanity_os import store as S
from onehumanity_os import tiles
from onehumanity_os import verlauf as V
from onehumanity_os.core import MAX_TILES, PROGRAMM, ApiError, Tile
from onehumanity_os.server import Api
from tests.unit.test_core import Base, FakeProc
from tests.unit.test_store_kachel import neuer_store

WA = {"art": "web", "url": "https://a.example/"}
WB = {"art": "web", "url": "https://b.example/"}
WC = {"art": "web", "url": "https://c.example/"}
STORE_URL = "http://127.0.0.1:7777/store#token=s"


class Rein(unittest.TestCase):
    def test_ersetzt(self):
        self.assertEqual(V.ersetzt([WA], WB), ([WA, WB], []))
        self.assertEqual(V.ersetzt([WA], None), ([WA], []))          # Programm: kein Schritt
        self.assertEqual(V.ersetzt([], WA), ([WA], []))

    def test_hoechstens(self):
        alt = [{"n": i} for i in range(V.MAX_SCHRITTE)]
        z, v = V.ersetzt(alt, {"n": 99})
        self.assertEqual((len(z), z[0], z[-1], v), (V.MAX_SCHRITTE, {"n": 1}, {"n": 99}, []))
        ziel, (z, v) = V.im_feld(V.ZURUECK, [WA], [{"n": i} for i in range(V.MAX_SCHRITTE)], WB)
        self.assertEqual((ziel, z, len(v), v[-1]), (WA, [], V.MAX_SCHRITTE, WB))

    def test_zurueck_und_vor(self):
        ziel, (z, v) = V.im_feld(V.ZURUECK, [WA, WB], [], WC)
        self.assertEqual((ziel, z, v), (WB, [WA], [WC]))
        ziel, (z, v) = V.im_feld(V.VOR, z, v, WB)
        self.assertEqual((ziel, z, v), (WC, [WA, WB], []))
        self.assertIsNone(V.im_feld(V.VOR, [WA], [], WB))
        self.assertIsNone(V.im_feld(V.ZURUECK, [], [WA], WB))
        self.assertEqual(V.im_feld(V.ZURUECK, [WA], [], None), (WA, ([], [])))   # jetzt nicht wieder zu öffnen

    def test_ohne(self):
        self.assertEqual(V.ohne(V.ZURUECK, [WA, WB], [WC]), ([WA], [WC]))
        self.assertEqual(V.ohne(V.VOR, [WA], [WB, WC]), ([WA], [WB]))

    def test_wohin(self):
        self.assertEqual(V.wohin(True, False), V.SEITE)                  # cog entscheidet, auch ohne Feld
        self.assertEqual(V.wohin(True, True), V.SEITE)
        self.assertEqual(V.wohin(False, True), V.FELD)
        self.assertIsNone(V.wohin(False, False))
        self.assertTrue(V.moeglich(True, False))
        self.assertTrue(V.moeglich(False, True))
        self.assertFalse(V.moeglich(False, False))

    def test_falsche_richtung(self):
        with self.assertRaises(ValueError):
            V.im_feld("seitwaerts", [WA], [], WB)
        with self.assertRaises(ValueError):
            V.ohne("seitwaerts", [WA], [])


class NavProc(FakeProc):
    """Wie WebviewProcess mit unserem cog ab Patch 0016: meldet seinen Verlauf und nimmt Zurück und Vor an."""

    def __init__(self, *args):
        FakeProc.__init__(self, *args)
        self.on_nav = None
        self.steuerbar = False
        self.kann_zurueck = self.kann_vor = False
        self.befohlen = []

    def navigieren(self, richtung):
        if not self.steuerbar or self.stopping:
            return False
        self.befohlen.append(richtung)
        return True

    def melden(self, ereignis, zurueck=False, vor=False):
        """Wie WebviewProcess._nav_melden nach einer Zeile von cog."""
        if ereignis == "verlauf":
            self.steuerbar, self.kann_zurueck, self.kann_vor = True, zurueck, vor
        self.on_nav(self, ereignis)


class FakeApps:
    """Installierte Apps für den Kern: start, installiert, titel, kennungen."""

    def __init__(self, *kennungen):
        self.da = set(kennungen)

    def start(self, kennung):
        if kennung not in self.da:
            raise ApiError(404, "unknown_app", "App %r ist nicht installiert" % kennung)
        return {"url": "oneapp://%s/" % kennung, "ordner": "/v", "daten": "/d", "wasm": False,
                "inhaltsfilter": "[]"}

    def installiert(self, kennung):
        return kennung in self.da

    def titel(self, kennung):
        return kennung.capitalize() if kennung in self.da else None

    def kennungen(self):
        return sorted(self.da)


class KernBasis(Base):
    """Kern mit Kacheln, die sich wie unser cog ab Patch 0016 verhalten können (NavProc), Store und Apps."""

    def setUp(self):
        Base.setUp(self)

        def make(key, url, bg, on_exit, on_url=None, **_kw):
            p = NavProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p
        self.core.make_process = make
        self.core.verlauf_cog = True                    # wie mit unserem cog ab +onehumanity16
        self.core.system_urls = {"store": lambda: STORE_URL,
                                 "notizen": lambda: "http://127.0.0.1:7777/notizen#token=n",
                                 "ansicht": lambda k: "http://127.0.0.1:7777/ansicht#token=a&ansicht=" + k}
        self.core.apps = FakeApps("rechner2")
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()

    def kachel(self, tid=None):
        return self.core.tiles[tid if tid is not None else self.core.focused_tile]

    def aus_der_suche(self, url):
        """Wie die Suche: öffnen, dann schließt sich die Suche (suche.js: suche.schliessen)."""
        self.core.open_search()
        tid = self.open(url)
        self.core.close_search()
        return tid

    def kachel_info(self, tid):
        return next(t for t in self.core.snapshot()["outputs"][0]["tiles"] if t["id"] == tid)

    def zurueck(self, tid=None):
        r = self.core.kachel_navigieren(V.ZURUECK, tid)
        self.map_all()
        return r

    def vor(self, tid=None):
        r = self.core.kachel_navigieren(V.VOR, tid)
        self.map_all()
        return r

    def store_mit_suche(self, text):
        self.core.store_suche = lambda: text
        self.anfragen = []
        self.core.store_anfrage = self.anfragen.append
        s = self.core.open_tile(None, art="store")["id"]
        self.map_all()
        return s


class Kern(KernBasis):

    # --- Ersetzen merkt den Schritt ---------------------------------------------------------------------------
    def test_suche_ersetzt_und_merkt(self):
        a = self.open("https://a.example/")
        feld = self.rect(a)
        b = self.aus_der_suche("https://b.example/")
        self.assertNotIn(a, self.core.tiles)
        self.assertEqual((self.kachel(b).zurueck, self.kachel(b).vor), ([WA], []))
        self.assertEqual(self.rect(b), feld)
        self.assertEqual((self.kachel_info(b)["zurueck"], self.kachel_info(b)["vor"]), (True, False))

    def test_gemerkt_wird_die_letzte_adresse(self):
        a = self.open("https://a.example/")
        self.kachel(a).proc.on_url(self.kachel(a).proc, "https://a.example/seite2")
        b = self.aus_der_suche("https://b.example/")
        self.assertEqual(self.kachel(b).zurueck, [{"art": "web", "url": "https://a.example/seite2"}])

    def test_ohne_ersetzen_kein_verlauf(self):
        self.open("https://a.example/")
        b = self.open("https://b.example/")                     # ohne Suche: daneben
        self.assertEqual((self.kachel(b).zurueck, self.kachel(b).vor), ([], []))
        self.assertEqual((self.kachel_info(b)["zurueck"], self.kachel_info(b)["vor"]), (False, False))

    # --- Zurück und Vor ohne unseren cog: gleich im Feld --------------------------------------------------------
    def test_zurueck_und_vor_im_feld(self):
        a = self.open("https://a.example/")
        feld = self.rect(a)
        b = self.aus_der_suche("https://b.example/")
        tb = self.kachel(b)
        r = self.zurueck()
        x = r["id"]
        self.assertEqual(r["wie"], V.FELD)
        self.assertEqual((self.kachel(x).url, self.rect(x), self.core.focused_tile), ("https://a.example/", feld, x))
        self.assertEqual((self.kachel(x).zurueck, self.kachel(x).vor), ([], [WB]))
        self.assertTrue(tb.proc.stopping)                       # die alte geht wie ein Tab
        self.assertEqual((self.kachel_info(x)["zurueck"], self.kachel_info(x)["vor"]), (False, True))
        r = self.vor()
        y = r["id"]
        self.assertEqual((r["wie"], self.kachel(y).url, self.rect(y)), (V.FELD, "https://b.example/", feld))
        self.assertEqual((self.kachel(y).zurueck, self.kachel(y).vor), ([WA], []))

    def test_nichts_zu_tun(self):
        a = self.open("https://a.example/")
        self.assertEqual(self.zurueck(), {"id": a, "wie": None})
        self.assertEqual(self.vor(), {"id": a, "wie": None})
        self.assertEqual(list(self.core.tiles), [a])

    def test_neuer_link_loescht_vor(self):
        self.open("https://a.example/")
        self.aus_der_suche("https://b.example/")
        x = self.zurueck()["id"]
        self.assertEqual(self.kachel(x).vor, [WB])
        c = self.aus_der_suche("https://c.example/")
        self.assertEqual((self.kachel(c).zurueck, self.kachel(c).vor), ([WA], []))

    def test_andere_kachel_mit_id(self):
        a = self.open("https://a.example/")
        b = self.aus_der_suche("https://b.example/")
        c = self.open("https://c.example/")                     # daneben, aktiv
        self.assertEqual(self.core.focused_tile, c)
        x = self.zurueck(b)["id"]
        self.assertEqual((self.kachel(x).url, self.core.focused_tile), ("https://a.example/", x))
        self.assertIn(c, self.core.tiles)
        with self.assertRaises(ApiError) as cm:
            self.core.kachel_navigieren(V.ZURUECK, a)           # die gibt es nicht mehr
        self.assertEqual(cm.exception.status, 404)
        with self.assertRaises(ApiError) as cm:
            self.core.kachel_navigieren("seitwaerts")
        self.assertEqual(cm.exception.status, 400)

    # --- mit unserem cog (Patch 0016): erst die Seite ----------------------------------------------------------
    def test_cog_entscheidet(self):
        self.open("https://a.example/")
        b = self.aus_der_suche("https://b.example/")
        pb = self.kachel(b).proc
        pb.melden("verlauf", zurueck=True, vor=False)
        self.assertEqual(self.zurueck(), {"id": b, "wie": V.SEITE})
        self.assertEqual((pb.befohlen, list(self.core.tiles)), (["zurueck"], [b]))
        pb.melden("verlauf", zurueck=False, vor=True)           # in der Seite zurückgegangen
        self.assertEqual((self.kachel_info(b)["zurueck"], self.kachel_info(b)["vor"]), (True, True))  # Feld hat A
        self.assertEqual(self.zurueck(), {"id": b, "wie": V.SEITE})     # cog entscheidet weiter
        pb.melden("anfang")                                     # am Anfang der Seite: jetzt das Feld
        self.map_all()
        x = self.core.focused_tile
        self.assertNotEqual(x, b)
        self.assertEqual((self.kachel(x).url, self.kachel(x).vor), ("https://a.example/", [WB]))
        self.assertTrue(pb.stopping)
        pb.melden("anfang")                                     # Meldung der alten Kachel: zählt nicht mehr
        self.assertEqual(self.core.focused_tile, x)
        self.assertEqual(list(self.core.tiles), [x])

    def test_ende_der_seite_dann_vor_im_feld(self):
        self.open("https://a.example/")
        self.aus_der_suche("https://b.example/")
        x = self.zurueck()["id"]
        px = self.kachel(x).proc
        px.melden("verlauf")
        self.assertEqual(self.vor(), {"id": x, "wie": V.SEITE})
        px.melden("ende")
        self.map_all()
        y = self.core.focused_tile
        self.assertEqual((self.kachel(y).url, self.kachel(y).zurueck), ("https://b.example/", [WA]))

    def test_anfang_ohne_verlauf(self):
        a = self.open("https://a.example/")
        pa = self.kachel(a).proc
        pa.melden("verlauf")
        pa.melden("anfang")
        pa.melden("ende")
        self.assertEqual(list(self.core.tiles), [a])

    def test_aelteres_cog_ohne_pipe(self):
        # Älteres cog (vor Patch 0016): Die Kachel bekommt keine Pipe; Zurück von außen geht gleich ins Feld
        self.core.verlauf_cog = False
        self.open("https://a.example/")
        b = self.aus_der_suche("https://b.example/")
        self.assertIsNone(self.kachel(b).proc.on_nav)
        r = self.zurueck()
        self.assertEqual((r["wie"], self.kachel(r["id"]).url), (V.FELD, "https://a.example/"))

    def test_cog_hoert_nicht_dann_feld(self):
        self.open("https://a.example/")
        b = self.aus_der_suche("https://b.example/")
        pb = self.kachel(b).proc
        pb.melden("verlauf")
        pb.navigieren = lambda richtung: False                  # eben beendet, Pipe zu
        r = self.zurueck()
        self.assertEqual((r["wie"], self.kachel(r["id"]).url), (V.FELD, "https://a.example/"))

    # --- Store: Öffnen im selben Feld, Zurück mit derselben Suche -------------------------------------------------
    def test_store_webseite_im_selben_feld(self):
        self.open("https://a.example/")
        s = self.store_mit_suche("rechner")
        feld = self.rect(s)
        w = self.open("https://w.example/", ersetze=self.core.system_kachel("store"))   # store.web_oeffnen feld=store
        self.assertNotIn(s, self.core.tiles)
        self.assertEqual((self.rect(w), self.kachel(w).zurueck), (feld, [{"art": "store", "text": "rechner"}]))
        x = self.zurueck()["id"]
        self.assertEqual((self.kachel(x).art, self.rect(x), self.anfragen), ("store", feld, ["rechner"]))
        self.assertEqual(self.kachel(x).vor, [{"art": "web", "url": "https://w.example/"}])

    def test_store_ohne_suche(self):
        s = self.store_mit_suche(None)
        w = self.open("https://w.example/", ersetze=self.core.tiles[s])
        self.assertEqual(self.kachel(w).zurueck, [{"art": "store"}])
        self.zurueck()
        self.assertEqual(self.anfragen, [])                     # Startseite des Stores

    def test_store_app_im_selben_feld(self):
        s = self.store_mit_suche("rechner")
        feld = self.rect(s)
        r = A.oeffnen(self.core, "rechner2", ersetze=self.core.system_kachel("store"))     # app.oeffnen feld=store
        self.map_all()
        self.assertEqual((self.kachel(r["id"]).art, self.kachel(r["id"]).app, self.rect(r["id"])),
                         ("app", "rechner2", feld))
        self.assertNotIn(s, self.core.tiles)
        x = self.zurueck()["id"]
        self.assertEqual((self.kachel(x).art, self.kachel(x).vor), ("store", [{"art": "app", "app": "rechner2"}]))
        y = self.vor()["id"]
        self.assertEqual((self.kachel(y).art, self.kachel(y).app), ("app", "rechner2"))

    def test_store_mitgelieferte_system_app(self):
        s = self.store_mit_suche("notiz")
        r = A.oeffnen(self.core, "notizen", ersetze=self.core.system_kachel("store"))
        self.map_all()
        self.assertEqual((self.kachel(r["id"]).art, self.kachel(r["id"]).zurueck),
                         ("notizen", [{"art": "store", "text": "notiz"}]))
        self.assertNotIn(s, self.core.tiles)

    def test_ohne_store_daneben(self):
        a = self.open("https://a.example/")
        self.assertIsNone(self.core.system_kachel("store"))
        w = self.open("https://w.example/", ersetze=self.core.system_kachel("store"))   # Store schon zu: daneben
        self.assertEqual(sorted(self.core.tiles), sorted([a, w]))

    # --- Schritte, die nicht mehr gehen; was es nur einmal gibt ------------------------------------------------
    def test_schritt_geht_nicht_mehr(self):
        a = self.open("https://a.example/")
        t = self.kachel(a)
        t.zurueck = [WB, {"art": "app", "app": "entfernt"}, {"art": "web", "url": "file:///etc/passwd"}]
        r = self.zurueck()
        self.assertEqual((r["wie"], self.kachel(r["id"]).url), (V.FELD, "https://b.example/"))
        self.assertEqual((self.kachel(r["id"]).zurueck, self.kachel(r["id"]).vor), ([], [WA]))

    def test_kein_schritt_geht_mehr(self):
        a = self.open("https://a.example/")
        self.kachel(a).zurueck = [{"art": "web", "url": "javascript:1"}]
        self.assertEqual(self.zurueck(), {"id": a, "wie": None})
        self.assertEqual((list(self.core.tiles), self.kachel(a).zurueck), ([a], []))

    def test_schon_offen_kommt_nach_vorn(self):
        s = self.store_mit_suche(None)
        w = self.open("https://w.example/")                     # daneben, aktiv
        self.kachel(w).zurueck = [{"art": "store"}]
        r = self.zurueck()
        self.assertEqual((r, self.core.focused_tile), ({"id": s, "wie": V.FELD}, s))
        self.assertEqual(self.kachel(w).zurueck, [{"art": "store"}])     # Verlauf bleibt
        self.assertEqual(sorted(self.core.tiles), sorted([s, w]))

    def test_app_schon_offen(self):
        app = self.core.open_app("rechner2")["id"]
        w = self.open("https://w.example/")
        self.kachel(w).zurueck = [{"art": "app", "app": "rechner2"}]
        self.assertEqual(self.zurueck()["id"], app)
        self.assertEqual(self.core.focused_tile, app)

    def test_ansicht_mit_neuer_kennung(self):
        w = self.open("https://w.example/")
        datei = {"ordner": "Projekte", "name": "a.txt", "typ": "text"}
        self.kachel(w).zurueck = [{"art": "ansicht", "ansicht": dict(datei)}]
        x = self.zurueck()["id"]
        t = self.kachel(x)
        self.assertEqual((t.art, {k: t.ansicht[k] for k in datei}), ("ansicht", datei))
        self.assertGreaterEqual(len(t.ansicht["id"]), 20)
        self.assertEqual(t.vor, [{"art": "web", "url": "https://w.example/"}])

    def test_programm_nie_im_verlauf(self):
        t = Tile("t99", "programm:org.example.App", "OUT-1", 0)
        t.art, t.programm = PROGRAMM, "org.example.App"
        self.assertIsNone(self.core._schritt(t))
        # Ein Programm, das (aus der Suche) eine Web-Kachel ersetzt, bekommt keinen Verlauf: Zurück schlösse es
        self.core.tiles[t.id] = t
        t.zurueck = [WA]
        self.core.focused_tile = t.id
        self.assertEqual(self.core.kachel_navigieren(V.ZURUECK), {"id": t.id, "wie": None})
        self.assertIsNone(self.core._feld_navigieren(t, V.ZURUECK))
        self.assertEqual(self.core.tiles[t.id], t)
        self.assertFalse(self.core._kann(t, V.VOR))

    def test_ersetzen_auch_mit_allen_kacheln(self):
        # Zurück und Vor und Öffnen im Feld des Stores ersetzen: auch mit allen Kacheln offen (die Suche prüft wie
        # bisher vorher, ob noch eine Kachel geht)
        for i in range(MAX_TILES - 2):
            self.open("https://k%d.example/" % i)
        s = self.store_mit_suche(None)
        b = self.open("https://b.example/")
        self.assertEqual(len(self.core.tiles), MAX_TILES)
        self.kachel(b).zurueck = [WA]
        x = self.zurueck(b)["id"]
        self.assertEqual((len(self.core.tiles), self.kachel(x).url), (MAX_TILES, "https://a.example/"))
        w = self.open("https://w.example/", ersetze=self.core.tiles[s])
        self.assertEqual((len(self.core.tiles), self.kachel(w).zurueck), (MAX_TILES, [{"art": "store"}]))
        with self.assertRaises(ApiError) as cm:
            self.open("https://zuviel.example/")
        self.assertEqual(cm.exception.status, 409)


class Befehle(KernBasis):
    """Über die API: store.web_oeffnen und app.oeffnen mit feld=store, kachel.zurueck und kachel.vor."""

    def setUp(self):
        KernBasis.setUp(self)

        class Laden:
            def web_adresse(self, repo, ziel):
                return "https://w.example/" if ziel == "webseite" else "https://github.com/" + repo
        self.api = Api(self.core, None, commands.build(self.core, None, None, store=Laden()))

    def befehl(self, name, args, rolle="store"):
        """-> (Status, Ergebnis des Befehls bzw. die Fehlerantwort)."""
        st, out = self.api.handle("POST", "/api/befehle/" + name, {}, args, role=rolle)
        self.map_all()
        if st == 200:
            self.assertEqual(out["befehl"], name)
            out = out["ergebnis"]
        return st, out

    def test_store_feld(self):
        s = self.store_mit_suche("notiz")
        feld = self.rect(s)
        st, out = self.befehl("store.web_oeffnen", {"repo": "a/b", "ziel": "github", "feld": "store"})
        self.assertEqual((st, out.get("ersetzt")), (200, s), out)
        g = out["id"]
        self.assertEqual((self.kachel(g).url, self.rect(g)), ("https://github.com/a/b", feld))
        st, out = self.befehl("kachel.zurueck", {}, rolle="shell")
        self.assertEqual((st, out["wie"]), (200, V.FELD), out)
        s2 = out["id"]
        self.assertEqual((self.kachel(s2).art, self.rect(s2), self.anfragen), ("store", feld, ["notiz"]))
        st, out = self.befehl("app.oeffnen", {"name": "rechner2", "feld": "store"})
        self.assertEqual((st, self.kachel(out["id"]).app, self.rect(out["id"])), (200, "rechner2", feld), out)
        self.assertEqual(self.kachel(out["id"]).zurueck, [{"art": "store", "text": "notiz"}])
        st, out = self.befehl("kachel.zurueck", {"id": out["id"]}, rolle="shell")
        self.assertEqual((st, self.kachel(out["id"]).art), (200, "store"))
        st, out = self.befehl("kachel.vor", {}, rolle="shell")
        self.assertEqual((st, self.kachel(out["id"]).app), (200, "rechner2"))

    def test_daneben(self):
        s = self.store_mit_suche(None)
        for args in ({"repo": "a/b"}, {"repo": "a/b", "ziel": "github", "feld": "daneben"}):
            st, out = self.befehl("store.web_oeffnen", args)
            self.assertEqual((st, "ersetzt" in out), (200, False), out)
            self.assertIn(s, self.core.tiles)
            self.assertEqual(self.kachel(out["id"]).zurueck, [])
        self.assertEqual(len(self.core.tiles), 3)

    def test_parameter_und_rollen(self):
        self.store_mit_suche(None)
        st, _ = self.befehl("store.web_oeffnen", {"repo": "a/b", "feld": "irgendwo"})
        self.assertEqual(st, 400)
        st, _ = self.befehl("kachel.zurueck", {"id": "t" * 65}, rolle="shell")
        self.assertEqual(st, 400)
        st, out = self.befehl("kachel.zurueck", {"id": "t999"}, rolle="shell")
        self.assertEqual((st, out["error"]["code"]), (404, "unknown_tile"))
        for rolle in ("store", "suche", "dateien", "notizen", "inbox", "rechner"):
            st, _ = self.befehl("kachel.zurueck", {}, rolle=rolle)
            self.assertEqual(st, 403, rolle)


class StoreSuche(unittest.TestCase):
    """Der Store merkt sich die letzte Suche, wie sie geschrieben war; Zurück zum Store sucht wieder danach."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.store = neuer_store(self.tmp)
        self.gesucht = []
        self.store.gh.suche = lambda q, n: self.gesucht.append(q) or {"items": []}

    def test_letzte_suche(self):
        self.assertIsNone(self.store.letzte_suche)
        self.store.suchen("  Rechner   App! ")
        self.assertEqual((self.store.letzte_suche, self.gesucht), ("Rechner App!", ["rechner app archived:false"]))
        self.store.suchen("x" * (S.MAX_SUCHTEXT + 50))
        self.assertEqual(len(self.store.letzte_suche), S.MAX_SUCHTEXT)
        self.store.suchen("")                             # Startseite des Stores
        self.assertIsNone(self.store.letzte_suche)

    def test_auftrag_an_die_neue_kachel(self):
        self.store.anfrage_zeigen(text="Rechner App!")
        self.assertEqual(self.store.anfrage_warten(-1, timeout=0)["text"], "Rechner App!")


class Prozess(unittest.TestCase):
    """WebviewProcess: Pipe für Zurück und Vor (Patch 0016) und die Meldungen von cog."""

    def starten(self, nav=True, stderr=b""):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        gesehen = {}
        ende = threading.Event()
        self.addCleanup(ende.set)

        class FakePopen:
            pid = 4242425

            def __init__(self, args, env=None, pass_fds=(), **kw):
                gesehen["env"] = dict(env)
                gesehen["pass_fds"] = tuple(pass_fds)
                gesehen["r"] = os.dup(pass_fds[0]) if pass_fds else None
                self.stderr = io.BytesIO(stderr)

            def wait(self, timeout=None):
                ende.wait(timeout)
                return 0

        p = tiles.WebviewProcess("tile-t1", "https://a.example/", os.path.join(tmp, "p"), {})
        self.meldungen = []
        if nav:
            p.on_nav = lambda proc, ereignis: self.meldungen.append((ereignis, proc.kann_zurueck, proc.kann_vor))
        with mock.patch.object(tiles.subprocess, "Popen", FakePopen), mock.patch.object(tiles.os, "killpg"):
            p.start()
        if gesehen["r"] is not None:
            self.addCleanup(os.close, gesehen["r"])
        return p, gesehen, ende

    def test_zeilen(self):
        w = "Cog-Wayland-Message: "                       # Wayland-Teil von cog (G_LOG_DOMAIN "Cog-Wayland")
        self.assertEqual(tiles.parse_nav_line(w + "12:01:02.345: Verlauf zurueck=1 vor=0 (Patch 0016)\n"),
                         ("verlauf", True, False))
        self.assertEqual(tiles.parse_nav_line(w + "Verlauf zurueck=0 vor=1 (Patch 0016)"), ("verlauf", False, True))
        self.assertEqual(tiles.parse_nav_line(w + "Anfang des Verlaufs (Patch 0016)\n"), ("anfang",))
        self.assertEqual(tiles.parse_nav_line(w + "1:2: Ende des Verlaufs (Patch 0016)"), ("ende",))
        for falsch in (w + "Verlauf zurueck=2 vor=0 (Patch 0016)",
                       "x " + w + "Anfang des Verlaufs (Patch 0016)",
                       "Cog-Message: Anfang des Verlaufs (Patch 0016)",
                       w + "Anfang des Verlaufs (Patch 0016) und mehr",
                       "Cog-Core-Message: <https://a.example/> Loading...",
                       w + "Anfang des Verlaufs" + " " * tiles.MAX_LINE + "(Patch 0016)"):
            self.assertIsNone(tiles.parse_nav_line(falsch), falsch)

    def test_ohne_kern_keine_pipe(self):
        p, g, _ = self.starten(nav=False)
        self.assertEqual(g["pass_fds"], ())
        self.assertNotIn("ONEHUMANITY_COG_NAV_FD", g["env"])
        self.assertFalse(p.navigieren("zurueck"))

    def test_pipe_und_befehle(self):
        p, g, ende = self.starten(stderr=b"Cog-Wayland-Message: 10:00:00.000: Verlauf zurueck=0 vor=0 (Patch 0016)\n")
        self.assertEqual(g["env"]["ONEHUMANITY_COG_NAV_FD"], str(g["pass_fds"][0]))
        with self.assertRaises(OSError):
            os.fstat(g["pass_fds"][0])                    # im Daemon geschlossen
        for _ in range(100):
            if p.steuerbar:
                break
            threading.Event().wait(0.01)
        self.assertTrue(p.steuerbar)                     # einmal gemeldet: unser cog hört zu
        self.assertEqual(self.meldungen, [("verlauf", False, False)])
        self.assertTrue(p.navigieren("zurueck"))
        self.assertTrue(p.navigieren("vor"))
        self.assertEqual(os.read(g["r"], 16), b"zv")
        ende.set()                                        # cog beendet: _reap schließt das Schreib-Ende
        self.assertTrue(p.warten(5))
        self.assertFalse(p.navigieren("zurueck"))
        self.assertEqual(os.read(g["r"], 16), b"")

    def test_debians_cog_meldet_nichts(self):
        p, g, ende = self.starten(stderr=b"Cog-Core-Message: <https://a.example/> Loading...\n")
        ende.set()
        self.assertTrue(p.warten(5))
        self.assertFalse(p.steuerbar)
        self.assertEqual(self.meldungen, [])

    def test_meldungen(self):
        p, _g, _ende = self.starten()
        p._nav_melden("Cog-Wayland-Message: Verlauf zurueck=1 vor=0 (Patch 0016)\n")
        p._nav_melden("Cog-Wayland-Message: Verlauf zurueck=1 vor=0 (Patch 0016)\n")      # unverändert: keine Meldung
        p._nav_melden("Cog-Wayland-Message: Anfang des Verlaufs (Patch 0016)\n")
        p._nav_melden("Cog-Wayland-Message: Ende des Verlaufs (Patch 0016)\n")
        p._nav_melden("Cog-Wayland-Message: irgendwas (Patch 0016)\n")
        self.assertEqual(self.meldungen, [("verlauf", True, False), ("anfang", True, False), ("ende", True, False)])

    def test_ohne_pipe_nie_steuerbar(self):
        p, _g, _ende = self.starten()
        p._leiste_schliessen()                            # Pipe schon zu (cog beendet)
        p._nav_melden("Cog-Wayland-Message: Verlauf zurueck=1 vor=1 (Patch 0016)\n")
        self.assertFalse(p.steuerbar)
        self.assertFalse(p.navigieren("zurueck"))

    def test_kern_fehler_beendet_leser_nicht(self):
        p, _g, _ende = self.starten()
        p.on_nav = mock.Mock(side_effect=RuntimeError("kaputt"))
        with self.assertLogs("onehumanity_os.tiles", level="ERROR"):
            p._nav_melden("Cog-Wayland-Message: Anfang des Verlaufs (Patch 0016)\n")


if __name__ == "__main__":
    unittest.main()
