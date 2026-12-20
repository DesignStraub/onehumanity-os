"""Sperrmodus: Kern (alles versteckt, nur die Sperr-Seite), API (gesperrt nur lesen), Befehle (Passwort, Bild).
Schein-Compositor wie test_core; die API läuft als echter Server auf 127.0.0.1."""
import http.client
import itertools
import json
import os
import shutil
import tempfile
import threading
import time

from onehumanity_os import commands
from onehumanity_os import sperre as SP
from onehumanity_os.compositor import Output
from onehumanity_os.core import BAR_HEIGHT, VERSTECKT, ApiError, Core
from onehumanity_os.dateien import Dateien
from onehumanity_os.server import Api, TcpServer
from tests.unit.test_core import OUT1, Base, FakeComp, FakeProc
from tests.unit.test_server import free_port

OUT2 = Output("OUT-2", 1280, 0, 1280, 800, False)
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


class SperrBasis(Base):
    """Kern mit Suche und Sperr-Seite (je eine eigene Webview)."""

    def setUp(self, gesperrt=False):
        self.comp = FakeComp([OUT1])
        self.procs = []
        self._win = itertools.count(1)

        def make(key, url, bg, on_exit, on_url=None):
            p = FakeProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p

        self.core = Core(self.comp, make, 7777, lambda o: "http://127.0.0.1:7777/#token=x&output=" + o,
                         suche_url=lambda: "http://127.0.0.1:7777/suche#token=z",
                         sperre_url=lambda: "http://127.0.0.1:7777/sperre#token=y")
        if gesperrt:
            self.core.start_gesperrt()
        self.core.sync_outputs()
        self.map_all()

    def map_all(self):
        known = {t.proc.pid for t in self.core.tiles.values() if t.win is not None}
        known |= {s.proc.pid for s in self.core.shells.values() if s.win is not None}
        for v in (self.core.suche, self.core.sperre_view):
            if v is not None and v.win is not None:
                known.add(v.proc.pid)
        for p in self.procs:
            if p.pid not in known and not p.stopping:
                self.core.on_window_new(next(self._win), p.pid)

    def sperren(self, **kw):
        """Sperren, dann erscheint das Fenster der Sperr-Seite (sie startet erst beim Sperren, PLAN.md 3ze)."""
        r = self.core.sperren(**kw)
        self.map_all()
        return r

    @property
    def sperr_win(self):
        return self.core.sperre_view.win

    @property
    def leiste_win(self):
        return self.core.shells["OUT-1"].win


class Sperren(SperrBasis):
    def test_ohne_sperren_laeuft_keine_sperr_seite(self):
        self.assertIsNone(self.core.sperre_view)                            # spart eine ganze Webview (3ze)
        self.assertFalse([p for p in self.procs if p.key == "sperre"])
        self.assertFalse(self.core.gesperrt)

    def test_sperren_startet_die_seite_entsperren_beendet_sie(self):
        self.core.sperren()
        v = self.core.sperre_view
        self.assertEqual(v.proc.key, "sperre")                     # nicht "tile-…": nicht in der Web-cgroup
        alt = v.proc
        self.map_all()
        self.core.entsperren()
        self.assertTrue(alt.stopping)
        self.assertIsNone(v.proc)
        self.assertIsNone(v.win)
        self.core.sperren()                                         # nächstes Sperren: eine neue Seite
        self.assertIsNot(self.core.sperre_view.proc, alt)
        self.assertEqual([p.key for p in self.procs].count("sperre"), 2)

    def test_bis_die_seite_da_ist_ist_alles_versteckt(self):
        a = self.open("https://a.example/")
        self.core.sperren()                                         # Fenster der Sperr-Seite noch nicht da
        self.assertIn(self.core.tiles[a].win, self.comp.hidden)
        self.assertIn(self.leiste_win, self.comp.hidden)
        self.assertEqual(self.comp.shown, {})                       # nur der Hintergrund; versteckte Fenster
                                                                    # (Scratchpad) bekommt Sway keine Tasten
        with self.assertRaises(ApiError) as e:
            self.core.open_search()
        self.assertEqual(e.exception.status, 423)
        self.map_all()                                              # jetzt erscheint sie und bekommt den Fokus
        self.assertEqual(self.comp.shown, {self.sperr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.comp.focused, self.sperr_win)

    def test_endet_die_seite_ohne_sperre_startet_sie_nicht_neu(self):
        self.core.sperren()
        self.map_all()
        v = self.core.sperre_view
        p = v.proc
        self.core.gesperrt = False                                  # z. B. gerade entsperrt, Prozess endet selbst
        p.proc = type("P", (), {"returncode": 0})()
        p.on_exit(p)
        self.assertIsNone(v.proc)
        self.assertEqual([q.key for q in self.procs].count("sperre"), 1)

    def test_sperren_versteckt_alles_ausser_der_sperr_seite(self):
        a, b = self.open("https://a.example/"), self.open("https://b.example/")
        self.assertEqual(self.sperren(), {"gesperrt": True})
        for w in (self.core.tiles[a].win, self.core.tiles[b].win, self.leiste_win):
            self.assertIn(w, self.comp.hidden)
        self.assertEqual(self.comp.shown, {self.sperr_win: (0, 0, 1280, 800)})   # ganze Ausgabe, auch die Leiste
        self.assertEqual(self.comp.focused, self.sperr_win)
        self.assertTrue(self.core.snapshot()["gesperrt"])
        self.assertEqual(self.core._ebene_bild()["ausgaben"]["OUT-1"], {"kacheln": [], "fokus": None, "felder": [], "plus": []})

    def test_entsperren_legt_alles_wieder_an(self):
        a, b = self.open("https://a.example/"), self.open("https://b.example/")
        vorher = dict(self.comp.shown)
        self.sperren()
        sperr_win = self.sperr_win
        self.assertEqual(self.core.entsperren(), {"gesperrt": False})
        self.assertEqual(self.comp.shown, vorher)
        self.assertIn(sperr_win, self.comp.hidden)                          # erst versteckt, dann beendet
        self.assertEqual(self.comp.focused, self.core.tiles[b].win)          # zuletzt gewählte Kachel
        self.assertEqual(self.core.entsperren(), {"gesperrt": False})         # zweites Mal: nichts

    def test_ohne_kachel_bekommt_die_leiste_den_fokus(self):
        self.core.sperren()
        self.core.entsperren()
        self.assertEqual(self.comp.focused, self.leiste_win)
        self.assertEqual(self.comp.shown[self.leiste_win], (0, 800 - BAR_HEIGHT, 1280, BAR_HEIGHT))

    def test_spaetes_fenster_bleibt_versteckt(self):
        self.core.open_tile("https://spaet.example/")                        # Fenster kommt erst nach dem Sperren
        self.sperren()
        t = next(iter(self.core.tiles.values()))
        self.assertIn(t.win, self.comp.hidden)
        self.assertEqual(self.comp.focused, self.sperr_win)

    def test_fokus_gehoert_der_sperr_seite(self):
        a = self.open("https://a.example/")
        self.sperren()
        self.core.on_window_focus(self.core.tiles[a].win)                    # z. B. Sway fokussiert selbst
        self.assertEqual(self.comp.focused, self.sperr_win)
        self.sperren()                                                       # Super+L, während gesperrt
        self.assertEqual(self.comp.focused, self.sperr_win)

    def test_suche_schliesst_und_oeffnet_nicht(self):
        self.core.open_search()
        self.core.sperren()
        self.assertFalse(self.core.suche.offen)
        self.assertIn(self.core.suche.win, self.comp.hidden)
        with self.assertRaises(ApiError) as e:
            self.core.open_search()
        self.assertEqual(e.exception.status, 423)
        with self.assertRaises(ApiError):
            self.core.focus_shell("OUT-1")

    def test_ziehen_geht_nicht(self):
        gefangen = []
        self.core.ebene = type("E", (), {"fangen": lambda s: gefangen.append(1), "bild": lambda s, b: None})()
        a = self.open("https://a.example/")
        self.core.sperren()
        self.core.on_drag_start()
        self.assertEqual(gefangen, [])
        r = self.core.drop_tile("OUT-1", 10, 10, "OUT-1", 900, 10)
        self.assertEqual(r, {"moved": False, "grund": "gesperrt"})
        self.assertIn(self.core.tiles[a].win, self.comp.hidden)

    def test_absturz_der_sperr_seite_entsperrt_nie(self):
        self.open("https://a.example/")
        self.sperren()
        alt, alt_win = self.core.sperre_view.proc, self.sperr_win
        alt.proc = type("P", (), {"returncode": -11})()
        self.comp.shown.pop(alt_win)                                          # Sway: Fenster weg
        self.core.on_window_close(alt_win)
        alt.on_exit(alt)
        alt.stopping = True                                                   # Prozess ist tot (kein Fenster mehr)
        self.assertTrue(self.core.gesperrt)
        self.assertIsNot(self.core.sperre_view.proc, alt)                   # neu gestartet
        self.map_all()
        self.assertEqual(self.comp.shown, {self.sperr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.comp.focused, self.sperr_win)

    def test_nachkontrolle_zeigt_nichts_versteckte_wieder(self):
        self.open("https://a.example/")
        self.sperren()
        self.assertEqual(self.core.shells["OUT-1"].applied, VERSTECKT)
        self.assertEqual(self.core.nachpruefen(), 0)
        self.comp.shown[self.sperr_win] = (0, 0, 640, 400)                  # Sway hat die Größe verändert
        self.assertEqual(self.core.nachpruefen(), 1)
        self.assertEqual(self.comp.shown, {self.sperr_win: (0, 0, 1280, 800)})

    def test_neue_ausgabe_waehrend_gesperrt(self):
        self.open("https://a.example/")
        self.sperren()
        self.comp._outputs.append(OUT2)
        self.core.sync_outputs()
        self.map_all()                                                      # neue Leiste erscheint
        self.assertIn(self.core.shells["OUT-2"].win, self.comp.hidden)
        self.assertEqual(list(self.comp.shown), [self.sperr_win])

    def test_ohne_sperr_seite_kein_sperren(self):
        core = Core(FakeComp([OUT1]), lambda *a, **k: FakeProc(*a, **k), 7777, lambda o: "x")
        with self.assertRaises(ApiError) as e:
            core.sperren()
        self.assertEqual(e.exception.status, 501)

    def test_leerlauf(self):
        self.assertEqual(self.core._ebene_bild()["leerlauf"], 0)
        self.core.on_leerlauf()                                             # aus: nichts
        self.assertFalse(self.core.gesperrt)
        self.core.auto_sperre_setzen(300)
        self.assertEqual(self.core._ebene_bild()["leerlauf"], 300)
        self.core.on_leerlauf()
        self.assertTrue(self.core.gesperrt)

    def test_warten_auf_sperren(self):
        seq = self.core.sperre_warten(-1, timeout=0)["seq"]
        self.assertEqual(self.core.sperre_warten(seq, timeout=0), {"seq": seq, "gesperrt": False})
        erg = []
        t = threading.Thread(target=lambda: erg.append(self.core.sperre_warten(seq, timeout=5)))
        t.start()
        time.sleep(0.05)
        self.core.sperren()
        t.join(5)
        self.assertEqual(erg, [{"seq": seq + 1, "gesperrt": True}])


class GesperrtGestartet(SperrBasis):
    def setUp(self):
        SperrBasis.setUp(self, gesperrt=True)

    def test_leiste_versteckt_sperr_seite_vorn(self):
        self.assertTrue(self.core.gesperrt)
        self.assertIn(self.leiste_win, self.comp.hidden)
        self.assertEqual(self.comp.shown, {self.sperr_win: (0, 0, 1280, 800)})

    def test_startbild_endet_erst_mit_der_sperr_seite(self):
        aufrufe = []
        self.core.bei_erster_shell.append(lambda: aufrufe.append(1))
        self.core.note_shell_request()                  # Leiste (versteckt): zählt nicht
        self.assertEqual(aufrufe, [])
        self.core.note_shell_request("sperre")
        self.assertEqual(aufrufe, [1])


# ---------------------------------------------------------------------------------------------------------
# API und Befehle
# ---------------------------------------------------------------------------------------------------------
SHELL, SPERRE, EINST = "s" * 43, "p" * 43, "e" * 43


class SperrApi(SperrBasis):
    def setUp(self):
        SperrBasis.setUp(self)
        self.alt_iter = SP.ITERATIONEN
        SP.ITERATIONEN = 10000
        self.addCleanup(setattr, SP, "ITERATIONEN", self.alt_iter)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.sperre = SP.Sperre(os.path.join(self.tmp))
        self.dateien = Dateien(os.path.join(self.tmp, "Dateien"), os.path.join(self.tmp, "korb"))
        self.dateien.liste()
        self.port = free_port()
        self.core.api_port = self.port
        reg = commands.build(self.core, None, None, dateien=self.dateien, sperre=self.sperre)
        api = Api(self.core, None, reg, dateien=self.dateien, sperre=self.sperre)
        self.srv = TcpServer(self.port, {"shell": SHELL, "sperre": SPERRE, "einstellungen": EINST}, api, "/nonexistent")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def req(self, method, path, token, body=None, roh=False):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": "127.0.0.1:%d" % self.port, "X-OneHumanity-Token": token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        if roh:
            return r.status, r.getheader("Content-Type"), raw
        return r.status, json.loads(raw or b"null")

    def befehl(self, _befehl, token=SHELL, **args):
        return self.req("POST", "/api/befehle/" + _befehl, token, args)


class Sperrtor(SperrApi):
    def test_gesperrt_nur_lesen(self):
        self.assertEqual(self.befehl("sperre.sperren")[0], 200)
        for method, path, body in (("POST", "/api/tiles", {"url": "https://a.example/"}),
                                   ("POST", "/api/befehle/kachel.oeffnen", {"url": "https://a.example/"}),
                                   ("POST", "/api/befehle/suche.umschalten", {}),
                                   ("POST", "/api/outputs/OUT-1/layout", {"layout": "full"})):
            st, out = self.req(method, path, SHELL, body)
            self.assertEqual((st, out["error"]["code"]), (423, "locked"), path)
        self.assertEqual(self.core.tiles, {})
        self.assertEqual(self.req("GET", "/api/state", SHELL)[0], 200)
        self.assertEqual(self.befehl("sperre.sperren")[0], 200)              # erneut sperren geht
        self.assertEqual(self.befehl("passwort.setzen", EINST, neu="hallo123")[0], 423)
        st, out = self.befehl("sperre.entsperren", SPERRE)                    # ohne Passwort: ohne
        self.assertEqual((st, out["ergebnis"]), (200, {"gesperrt": False}))
        self.assertEqual(self.befehl("kachel.oeffnen", url="https://a.example/")[0], 200)

    def test_system_sperren_wie_sperre_sperren(self):
        # Name aus dem Auftrag des Account-Managers (H2); gleiche Wirkung, auch gesperrt erlaubt
        st, out = self.befehl("system.sperren")
        self.assertEqual((st, self.core.gesperrt), (200, True))
        self.assertEqual(self.befehl("system.sperren")[0], 200)
        self.assertEqual(self.befehl("kachel.oeffnen", url="https://a.example/")[0], 423)
        self.assertEqual(self.befehl("system.sperren", SPERRE)[0], 403)        # die Sperr-Seite darf nur entsperren
        self.assertEqual(self.befehl("sperre.entsperren", SPERRE)[0], 200)
        self.assertFalse(self.core.gesperrt)

    def test_rolle_sperre(self):
        st, out = self.req("GET", "/api/sperre", SPERRE)
        self.assertEqual(st, 200)
        self.assertEqual({k: out[k] for k in ("gesperrt", "passwort", "warten", "hintergrund")},
                         {"gesperrt": False, "passwort": False, "warten": 0, "hintergrund": "schwarz"})
        for method, path in (("POST", "/api/befehle/sperre.sperren"), ("POST", "/api/befehle/passwort.entfernen"),
                             ("GET", "/api/state"), ("GET", "/api/einstellungen"), ("GET", "/api/befehle")):
            self.assertEqual(self.req(method, path, SPERRE, {} if method == "POST" else None)[0], 403, path)

    def test_long_poll(self):
        seq = self.req("GET", "/api/sperre?seit=-1", SPERRE)[1]["seq"]
        erg = []
        t = threading.Thread(target=lambda: erg.append(self.req("GET", "/api/sperre?seit=%d" % seq, SPERRE)))
        t.start()
        time.sleep(0.1)
        self.befehl("sperre.sperren")
        t.join(5)
        self.assertEqual(erg[0][0], 200)
        self.assertEqual((erg[0][1]["seq"], erg[0][1]["gesperrt"]), (seq + 1, True))


class Passwort(SperrApi):
    def test_entsperren_nur_mit_dem_richtigen(self):
        self.sperre.passwort_setzen("geheim1")
        self.befehl("sperre.sperren")
        st, out = self.befehl("sperre.entsperren", SPERRE, passwort="falsch")
        self.assertEqual((st, out["error"]["code"]), (403, "wrong_password"))
        self.assertEqual(self.befehl("sperre.entsperren", SPERRE)[0], 403)   # ohne Passwort
        self.assertTrue(self.core.gesperrt)
        st, out = self.befehl("sperre.entsperren", SPERRE, passwort="geheim1")
        self.assertEqual(st, 200)
        self.assertFalse(self.core.gesperrt)

    def test_wartezeit_nach_fuenf_fehlversuchen(self):
        self.sperre.passwort_setzen("geheim1")
        self.befehl("sperre.sperren")
        for _ in range(SP.FREI_VERSUCHE):
            self.assertEqual(self.befehl("sperre.entsperren", SPERRE, passwort="falsch")[0], 403)
        st, out = self.befehl("sperre.entsperren", SPERRE, passwort="geheim1")
        self.assertEqual((st, out["error"]["code"]), (429, "too_many_attempts"))
        self.assertGreater(self.req("GET", "/api/sperre", SPERRE)[1]["warten"], 0)
        self.assertTrue(self.core.gesperrt)

    def test_entsperrt_prueft_niemand_passwoerter(self):
        self.sperre.passwort_setzen("geheim1")
        for _ in range(10):
            st, out = self.befehl("sperre.entsperren", SPERRE, passwort="falsch")
            self.assertEqual((st, out["ergebnis"]), (200, {"gesperrt": False}))
        self.assertEqual(self.sperre.warten(), 0)
        self.assertEqual(self.sperre.fehlversuche, 0)

    def test_setzen_aendern_entfernen(self):
        st, out = self.befehl("passwort.setzen", EINST, neu="hallo123")
        self.assertEqual((st, out["ergebnis"]["passwort"]), (200, True))
        self.assertEqual(self.befehl("passwort.setzen", EINST, neu="neu12345")[0], 403)          # ohne altes
        self.assertEqual(self.befehl("passwort.setzen", EINST, neu="neu12345", alt="nein")[0], 403)
        self.assertEqual(self.befehl("passwort.setzen", EINST, neu="neu12345", alt="hallo123")[0], 200)
        self.assertEqual(self.befehl("passwort.setzen", EINST, neu="abc", alt="neu12345")[0], 400)  # zu kurz
        self.assertEqual(self.befehl("passwort.entfernen", EINST, alt="neu12345")[0], 200)
        self.assertFalse(self.sperre.hat_passwort)
        z = self.req("GET", "/api/einstellungen", EINST)
        self.assertIn(z[0], (200, 501))      # ohne Einstellungen-Objekt: 501 – der Teil "sperre" kommt dann nicht

    def test_automatisch(self):
        st, out = self.befehl("sperre.automatisch", EINST, minuten=5)
        self.assertEqual((st, out["ergebnis"]["auto"]), (200, 5))
        self.assertEqual(self.core.auto_sperre_s, 300)
        self.assertEqual(self.befehl("sperre.automatisch", EINST, minuten=7)[0], 400)
        self.assertEqual(self.core.auto_sperre_s, 300)


class Nachholen(SperrApi):
    """H3: Beim ersten Entsperren nach einem gesperrten Start kommt erst der letzte Zustand (der Speicher für
    Anmeldungen ist jetzt offen), dann fällt die Sperre – nur mit dem richtigen Passwort."""

    def test_erst_laden_dann_entsperren(self):
        aufrufe = []

        class Zuletzt:
            def nachholen(z):
                aufrufe.append(self.core.gesperrt)
        reg = commands.build(self.core, None, None, zuletzt=Zuletzt(), dateien=self.dateien, sperre=self.sperre)
        self.sperre.passwort_setzen("geheim1")
        self.core.sperren()
        with self.assertRaises(ApiError):
            reg.call("sperre.entsperren", {"passwort": "falsch"})
        self.assertEqual(aufrufe, [])
        reg.call("sperre.entsperren", {"passwort": "geheim1"})
        self.assertEqual(aufrufe, [True])                        # noch gesperrt, als geladen wurde
        self.assertFalse(self.core.gesperrt)
        reg.call("sperre.entsperren", {"passwort": "geheim1"})     # entsperrt: nichts mehr
        self.assertEqual(aufrufe, [True])


class Hintergrund(SperrApi):
    def test_bild_aus_dateien(self):
        eingang = os.path.join(self.tmp, "Dateien", "Eingang")
        with open(os.path.join(eingang, "berg.png"), "wb") as f:
            f.write(PNG)
        with open(os.path.join(eingang, "falsch.png"), "wb") as f:
            f.write(b"<svg onload=alert(1)>")
        with open(os.path.join(eingang, "text.txt"), "wb") as f:
            f.write(b"hallo")
        st, out = self.req("GET", "/api/einstellungen/bilder", EINST)
        self.assertEqual(sorted(b["name"] for b in out["bilder"]), ["berg.png", "falsch.png"])   # nach Endung
        st, out = self.befehl("sperre.bild", EINST, ordner="Eingang", name="falsch.png")
        self.assertEqual((st, out["error"]["code"]), (415, "not_an_image"))                    # Signatur zählt
        st, out = self.befehl("sperre.bild", EINST, ordner="Eingang", name="berg.png")
        self.assertEqual((st, out["ergebnis"]["hintergrund"]), (200, "bild"))
        for tok in (SPERRE, EINST):
            st, ctype, raw = self.req("GET", "/api/sperre/bild", tok, roh=True)
            self.assertEqual((st, ctype, raw), (200, "image/png", PNG))
        self.assertEqual(self.req("GET", "/api/sperre/bild", SHELL, roh=True)[0], 200)
        self.assertEqual(self.befehl("sperre.bild", EINST, ordner="Eingang", name="../x.png")[0], 400)

    def test_mitgelieferter_hintergrund(self):
        st, out = self.befehl("sperre.hintergrund", EINST, name="nacht")
        self.assertEqual((st, out["ergebnis"]["hintergrund"]), (200, "nacht"))
        self.assertEqual(self.req("GET", "/api/sperre", SPERRE)[1]["hintergrund"], "nacht")
        self.assertEqual(self.req("GET", "/api/sperre/bild", SPERRE)[0], 404)
        self.assertEqual(self.befehl("sperre.hintergrund", EINST, name="bild")[0], 400)
