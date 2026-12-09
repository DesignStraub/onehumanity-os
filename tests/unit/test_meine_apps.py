"""App-Store A2: installierte Apps – Liste apps.json, Installieren aus einer Paketdatei, Entfernen, Zurücksetzen,
App-Kacheln im Kern (eigene Kachel-Art, oneapp-Ausnahme nur für die eigene Kennung), Arbeitsräume, Suche, API."""
import hashlib
import io
import json
import os
import shutil
import stat
import tempfile
import time
import unittest
from unittest import mock

from onehumanity_os import apppaket as P
from onehumanity_os import apps as A
from onehumanity_os import commands, schema, suche, tiles
from onehumanity_os import meine_apps as M
from onehumanity_os.core import ApiError
from onehumanity_os.server import CSP_SEITE, Api, Roh
from onehumanity_os.urlcheck import UrlError, app_url, check_app_url, check_url, gueltige_kennung
from onehumanity_os.workspace import Workspaces
from tests.unit.test_apppaket import SYMBOL, dateien, zip_aus
from tests.unit.test_core import Base, FakeProc


def paket(ordner, version="1.0.0", **manifest):
    """Gültiges Paket als Datei; gibt (Pfad, SHA-256) zurück."""
    daten = zip_aus(dateien(manifest=dict(manifest, version=version)))
    pfad = os.path.join(ordner, "paket-%s-%d.zip" % (version, len(os.listdir(ordner))))
    with open(pfad, "wb") as f:
        f.write(daten)
    return pfad, hashlib.sha256(daten).hexdigest()


def manifest(version="1.0.0", **aenderung):
    m = {"name": "Test-App", "symbol": "symbol.svg", "version": version, "domains": ["api.example.org"],
         "start": "index.html", "wasm": False}
    m.update(aenderung)
    return m


def eintrag(repo="max/rechner", version="1.0.0", vorher=None):
    besitzer, name = repo.split("/")
    v = lambda ver: {"tag": "v" + ver, "sha256": "a" * 64, "manifest": manifest(ver)}
    return {"kennung": P.kennung(besitzer, name), "repo": repo, "aktuell": v(version),
            "vorher": v(vorher) if vorher else None}


class Mit(unittest.TestCase):
    """Zustandsordner und Paketordner je Test."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.state = os.path.join(self.tmp, "state")
        self.pakete = os.path.join(self.tmp, "pakete")
        os.makedirs(self.state)
        os.makedirs(self.pakete)
        self.addCleanup(shutil.rmtree, self.tmp)

    def apps(self):
        return M.InstallierteApps(self.state)

    def installieren(self, a, repo="max/rechner", version="1.0.0", **manifest):
        pfad, sha = paket(self.pakete, version, **manifest)
        return a.installieren(pfad, repo, "v" + version, sha)

    def status(self, fn, *args, **kw):
        with self.assertRaises(ApiError) as cm:
            fn(*args, **kw)
        return cm.exception.status, cm.exception.code


class TestUrl(unittest.TestCase):
    def test_kennung(self):
        for k in ("a", "max-rechner", "a1-b2-c3", "x" * 63):
            self.assertTrue(gueltige_kennung(k), k)
        for k in ("", "A", "-a", "a-", "a--b", "a_b", "a.b", "x" * 64, None, 5, "ä"):
            self.assertFalse(gueltige_kennung(k), k)

    def test_app_url(self):
        self.assertEqual(app_url("max-rechner", "index.html"), "oneapp://max-rechner/index.html")
        self.assertEqual(app_url("a", "x y/(1).html"), "oneapp://a/x%20y/%281%29.html")
        with self.assertRaises(UrlError):
            app_url("Max", "index.html")

    def test_nur_die_eigene_app(self):
        self.assertEqual(check_app_url("oneapp://max-rechner/a?b#c", "max-rechner"), "oneapp://max-rechner/a?b#c")
        self.assertEqual(check_app_url("ONEAPP://max-rechner", "max-rechner"), "oneapp://max-rechner/")
        for bad in ("oneapp://andere/", "oneapp://Max-rechner/", "oneapp://max-rechner:80/",
                    "oneapp://u@max-rechner/", "oneapp:max-rechner/", "https://max-rechner/", "oneapp://max-rechner/\n",
                    "oneapp://max-rechner/\u202e", "oneapp://max-rechner/" + "a" * 2100, "", None):
            with self.assertRaises(UrlError, msg=repr(bad)):
                check_app_url(bad, "max-rechner")

    def test_sonst_bleibt_es_bei_http_und_https(self):
        # Die Ausnahme gilt nur in check_app_url: Kacheln, Favoriten und Arbeitsräume nehmen oneapp: nie an.
        with self.assertRaises(UrlError):
            check_url("oneapp://max-rechner/index.html")


class TestDatei(unittest.TestCase):
    def roh(self, apps, **oben):
        return json.dumps(dict({"version": 1, "apps": apps}, **oben)).encode()

    def nein(self, roh, teil):
        with self.assertRaises(M.DateiFehler) as cm:
            M.pruefe_datei(M.json_laden(roh))
        self.assertIn(teil, str(cm.exception))

    def test_gueltig(self):
        out = M.pruefe_datei(M.json_laden(self.roh([eintrag(), eintrag("foo/bar", "2.0", vorher="1.9")])))
        self.assertEqual(list(out), ["max-rechner", "foo-bar"])
        self.assertEqual(out["foo-bar"]["vorher"]["manifest"]["version"], "1.9")

    def test_ungueltig(self):
        e = eintrag()
        self.nein(self.roh([e], extra=1), "genau die Schlüssel")
        self.nein(json.dumps({"version": 2, "apps": []}).encode(), "version")
        self.nein(json.dumps({"version": True, "apps": []}).encode(), "version")
        self.nein(self.roh([dict(e, mehr=1)]), "apps[0]: genau die Schlüssel")
        self.nein(self.roh([dict(e, kennung="max-rechner2")]), "kennung: passt nicht")
        self.nein(self.roh([dict(e, repo="https://github.com/max/rechner")]), "Format besitzer/repo")
        self.nein(self.roh([dict(e, repo="max/rechner/x")]), "repo")
        self.nein(self.roh([e, eintrag("Max/Rechner")]), "doppelt")
        self.nein(self.roh([dict(e, aktuell=dict(e["aktuell"], sha256="A" * 64))]), "sha256")
        self.nein(self.roh([dict(e, aktuell=dict(e["aktuell"], tag="v2.0"))]), "tag")
        self.nein(self.roh([dict(e, aktuell=dict(e["aktuell"], tag=5))]), "tag")
        m = dict(manifest())
        del m["start"]                                             # nicht in geprüfter Form
        self.nein(self.roh([dict(e, aktuell=dict(e["aktuell"], manifest=m))]), "geprüfter Form")
        self.nein(self.roh([dict(e, aktuell=dict(e["aktuell"], manifest=manifest(domains=["localhost"])))]),
                  "manifest")
        self.nein(self.roh([eintrag(vorher="1.0.0")]), "gleiche Version")
        self.nein(self.roh([eintrag("u%d/r" % i) for i in range(M.MAX_APPS + 1)]), "höchstens")

    def test_json_streng(self):
        self.nein(b'{"version": 1, "version": 1, "apps": []}', "doppelter Schlüssel")
        self.nein(b'{"version": NaN, "apps": []}', "ungültige Zahl")
        self.nein(b"\xff", "UTF-8")
        self.nein(b"[" * 100000, "verschachtelt")
        self.nein(b" " * (M.MAX_BYTES + 1), "zu groß")


class TestInstallieren(Mit):
    def test_installieren_und_laden(self):
        a = self.apps()
        erg = self.installieren(a)
        self.assertEqual(erg, {"name": "max-rechner", "titel": "Test-App", "version": "1.0.0", "vorher": None,
                               "dateien": 4, "bytes": erg["bytes"]})
        ordner = os.path.join(self.state, "apps", "max-rechner", "1.0.0")
        self.assertTrue(os.path.isfile(os.path.join(ordner, "index.html")))
        for d in ("apps", "app-daten"):
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.state, d)).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.state, "apps.json")).st_mode), 0o600)
        b = self.apps()                                             # frisch geladen: gleiche Liste
        self.assertIsNone(b.fehler)
        self.assertEqual(b.liste(), a.liste())
        self.assertEqual(b.liste()[0]["tag"], "v1.0.0")
        s = b.start("max-rechner")
        self.assertEqual(s, {"url": "oneapp://max-rechner/index.html", "ordner": ordner, "titel": "Test-App",
                             "daten": os.path.join(self.state, "app-daten", "max-rechner"), "wasm": False,
                             "inhaltsfilter": P.inhaltsfilter({"domains": ["api.example.org"]}), "oeffnet": []})
        self.assertEqual(b.liste()[0]["oeffnet"], [])               # ohne "oeffnet" im Manifest: öffnet nichts
        self.assertEqual(b.symbol("max-rechner"), (SYMBOL, "image/svg+xml"))

    def test_versionen_wechseln(self):
        a = self.apps()
        self.installieren(a, version="1.0.0")
        self.assertEqual(self.installieren(a, version="1.1.0")["vorher"], "1.0.0")
        self.installieren(a, version="1.2.0")
        app = os.path.join(self.state, "apps", "max-rechner")
        self.assertEqual(sorted(os.listdir(app)), ["1.1.0", "1.2.0"])          # die älteste ist gelöscht
        self.assertEqual((a.liste()[0]["version"], a.liste()[0]["vorher"]), ("1.2.0", "1.1.0"))
        # gleiche Version noch einmal: abgelehnt, nichts geändert
        self.assertEqual(self.status(self.installieren, a, version="1.2.0"), (422, "bad_package"))
        self.assertEqual(sorted(os.listdir(app)), ["1.1.0", "1.2.0"])

    def test_kennung_gehoert_einem_repo(self):
        a = self.apps()
        self.installieren(a, repo="foo-bar/baz")
        self.assertEqual(self.status(self.installieren, a, repo="foo/bar-baz", version="2.0"),
                         (409, "app_conflict"))
        self.installieren(a, repo="Foo-Bar/Baz", version="2.0")             # dasselbe Repo, andere Schreibweise
        self.assertEqual(a.liste()[0]["repo"], "foo-bar/baz")

    def test_fehler_hinterlassen_nichts(self):
        a = self.apps()
        pfad, sha = paket(self.pakete)
        self.assertEqual(self.status(a.installieren, pfad, "max/rechner", "v1.0.0", "0" * 64), (422, "bad_package"))
        self.assertEqual(self.status(a.installieren, pfad, "max/rechner", "v2.0.0", sha), (422, "bad_package"))
        self.assertEqual(self.status(a.installieren, pfad, "max", "v1.0.0", sha), (400, "bad_params"))
        self.assertEqual(self.status(a.installieren, pfad, "max/rechner", "", sha), (400, "bad_params"))
        self.assertEqual(a.liste(), [])
        self.assertFalse(os.path.exists(os.path.join(self.state, "apps.json")))
        app = os.path.join(self.state, "apps", "max-rechner")
        self.assertEqual(os.listdir(app) if os.path.exists(app) else [], [])

    def test_speichern_scheitert(self):
        a = self.apps()
        self.installieren(a)
        with mock.patch.object(M.InstallierteApps, "_schreiben", side_effect=OSError(28, "No space left")):
            self.assertEqual(self.status(self.installieren, a, version="2.0.0"), (500, "write_failed"))
            self.assertEqual(self.status(a.entfernen, "max-rechner"), (500, "write_failed"))
        self.assertEqual(a.liste()[0]["version"], "1.0.0")                   # alles wie vorher
        self.assertEqual(os.listdir(os.path.join(self.state, "apps", "max-rechner")), ["1.0.0"])
        self.assertEqual(self.apps().liste(), a.liste())

    def test_reste_und_verwaiste_ordner(self):
        a = self.apps()
        self.installieren(a)
        app = os.path.join(self.state, "apps", "max-rechner")
        os.mkdir(os.path.join(app, ".neu-abc"))                              # Absturz beim Entpacken
        os.mkdir(os.path.join(app, "0.9"))                                    # nicht in der Liste
        self.apps()                                                           # Start räumt Zwischenordner auf
        self.assertEqual(sorted(os.listdir(app)), ["0.9", "1.0.0"])
        self.installieren(a, version="1.1.0")                                 # Installieren auch Verwaistes
        self.assertEqual(sorted(os.listdir(app)), ["1.0.0", "1.1.0"])

    def test_ungueltige_liste_wird_beiseitegelegt(self):
        with open(os.path.join(self.state, "apps.json"), "w") as f:
            f.write('{"version": 1, "apps": [{"kennung": "x"}]}')
        a = self.apps()
        self.assertIn("apps-ungueltig.json", a.fehler)
        self.assertEqual(a.liste(), [])
        self.assertTrue(os.path.exists(os.path.join(self.state, "apps-ungueltig.json")))
        self.assertFalse(os.path.exists(os.path.join(self.state, "apps.json")))

    def test_link_statt_liste(self):
        ziel = os.path.join(self.tmp, "fremd.json")
        with open(ziel, "w") as f:
            f.write('{"version": 1, "apps": []}')
        os.symlink(ziel, os.path.join(self.state, "apps.json"))
        self.assertIn("nicht lesbar", self.apps().fehler)

    def test_unbekannt_und_ungueltige_kennung(self):
        a = self.apps()
        for k in ("gibt-es-nicht", "../x", "Max"):
            self.assertEqual(self.status(a.start, k), (404, "not_found"))
            self.assertEqual(self.status(a.symbol, k), (404, "not_found"))
            self.assertEqual(self.status(a.entfernen, k), (404, "not_found"))
            self.assertEqual(self.status(a.zuruecksetzen, k), (404, "not_found"))

    def test_dateien_fehlen(self):
        a = self.apps()
        self.installieren(a)
        shutil.rmtree(os.path.join(self.state, "apps", "max-rechner", "1.0.0"))
        self.assertEqual(self.status(a.start, "max-rechner"), (409, "app_missing"))


class Prozess(FakeProc):
    def __init__(self, *args, **kw):
        FakeProc.__init__(self, *args)
        self.app = kw.get("app")
        self.gewartet = []

    def warten(self, timeout):
        self.gewartet.append(timeout)
        return True


class TestEntfernenZuruecksetzen(Mit):
    def test_zuruecksetzen(self):
        a = self.apps()
        self.installieren(a)
        self.assertEqual(self.status(a.zuruecksetzen, "max-rechner"), (409, "no_previous"))
        self.installieren(a, version="2.0.0")
        self.assertEqual(a.zuruecksetzen("max-rechner"), {"name": "max-rechner", "version": "1.0.0", "vorher": "2.0.0"})
        self.assertTrue(a.start("max-rechner")["ordner"].endswith("/1.0.0"))
        self.assertEqual(self.apps().liste()[0]["version"], "1.0.0")         # gespeichert
        a.zuruecksetzen("max-rechner")                                         # und wieder vor
        self.assertTrue(a.start("max-rechner")["ordner"].endswith("/2.0.0"))
        # Mit version (A6): nur, wenn die vorherige Version die angezeigte ist
        self.assertEqual(self.status(a.zuruecksetzen, "max-rechner", "2.0.0"), (409, "stale"))
        self.assertTrue(a.start("max-rechner")["ordner"].endswith("/2.0.0"))   # nichts geändert
        self.assertEqual(a.zuruecksetzen("max-rechner", "1.0.0")["version"], "1.0.0")

    def test_beobachter(self):
        a = self.apps()
        stand, gerufen = [], []
        a.beobachten(lambda: stand.append(a.stand))
        self.installieren(a)
        self.installieren(a, version="2.0.0")
        a.zuruecksetzen("max-rechner")
        self.assertEqual(stand, [1, 2, 3])                                     # nach jeder Änderung, Stand schon neu

        def kaputt():
            gerufen.append(1)
            raise RuntimeError("Beobachter kaputt")
        a.beobachten(kaputt)
        with mock.patch.object(M.log, "exception") as log:
            a.zuruecksetzen("max-rechner")                                     # wieder vor: gilt trotzdem
        self.assertEqual((stand, gerufen, log.call_count), ([1, 2, 3, 4], [1], 1))
        self.assertTrue(self.apps().start("max-rechner")["ordner"].endswith("/2.0.0"))   # gespeichert
        self.assertEqual(self.status(a.zuruecksetzen, "max-rechner", "9.9.9"), (409, "stale"))
        self.assertEqual(stand, [1, 2, 3, 4])                                  # abgelehnt: keine Änderung

    def test_entfernen_wartet_und_loescht_alles(self):
        a = self.apps()
        self.installieren(a)
        daten = a.start("max-rechner")["daten"]
        os.makedirs(os.path.join(daten, "cog"))
        with open(os.path.join(daten, "cog", "localstorage.db"), "wb") as f:
            f.write(b"x")
        p = Prozess("tile-t1", "oneapp://max-rechner/index.html", None, None)
        geschlossen = []

        def schliessen():
            geschlossen.append(True)
            self.assertEqual(self.status(a.start, "max-rechner"), (409, "app_busy"))   # währenddessen gesperrt
            return [p]
        self.assertEqual(a.entfernen("max-rechner", schliessen=schliessen),
                         {"entfernt": "max-rechner", "titel": "Test-App"})
        self.assertEqual(geschlossen, [True])
        self.assertEqual(len(p.gewartet), 1)
        self.assertFalse(os.path.exists(os.path.join(self.state, "apps", "max-rechner")))
        self.assertFalse(os.path.exists(daten))
        self.assertEqual(self.apps().liste(), [])
        self.installieren(a)                                                   # danach wieder installierbar
        self.assertEqual(a.kennungen(), ("max-rechner",))


class AppKern(Base):
    """App-Kacheln im Kern mit echter Liste der installierten Apps (Zustand im Temp-Ordner)."""

    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.pakete = os.path.join(self.tmp, "pakete")
        os.makedirs(self.pakete)
        self.core.apps = M.InstallierteApps(os.path.join(self.tmp, "state"))
        for repo, name in (("max/rechner", "Rechner+"), ("eva/notiz", "Notiz-App")):
            pfad, sha = paket(self.pakete, name=name)
            self.core.apps.installieren(pfad, repo, "v1.0.0", sha)

        def make(key, url, bg, on_exit, on_url=None, app=None):
            p = Prozess(key, url, bg, on_exit, on_url, app=app)
            self.procs.append(p)
            return p
        self.core.make_process = make

    def oeffnen(self, name="max-rechner"):
        r = A.oeffnen(self.core, name)
        self.map_all()
        return self.core.tiles[r["id"]]

    def test_app_kachel(self):
        t = self.oeffnen()
        self.assertEqual((t.art, t.app, t.url), ("app", "max-rechner", "oneapp://max-rechner/index.html"))
        self.assertTrue(t.proc.key.startswith("tile-"))                    # Web-cgroup, Netzsperre wie Web-Kacheln
        self.assertTrue(t.proc.app["ordner"].endswith("/apps/max-rechner/1.0.0"))
        self.assertTrue(t.proc.app["daten"].endswith("/app-daten/max-rechner"))
        kachel = self.core.snapshot()["outputs"][0]["tiles"][0]
        self.assertEqual((kachel["art"], kachel["app"], kachel["titel"]), ("app", "max-rechner", "Rechner+"))
        self.assertEqual(self.core.tile_list()[0]["titel"], "Rechner+")
        self.assertEqual(self.core.active_tile()["app"], "max-rechner")

    def test_je_app_eine_kachel(self):
        t = self.oeffnen()
        andere = self.oeffnen("eva-notiz")
        self.assertEqual(self.core.focused_tile, andere.id)
        r = A.oeffnen(self.core, "max-rechner")
        self.assertEqual((r["id"], r["schon_offen"]), (t.id, True))
        self.assertEqual(self.core.focused_tile, t.id)
        self.assertEqual(len(self.core.tiles), 2)

    def test_url_ausnahme_nur_fuer_die_eigene_kennung(self):
        t = self.oeffnen()
        t.proc.on_url(t.proc, "oneapp://max-rechner/seite.html?x=1")
        self.assertEqual(t.current_url, "oneapp://max-rechner/seite.html?x=1")
        for bad in ("oneapp://eva-notiz/index.html", "oneapp://max-rechner:1/", "file:///etc/passwd",
                    "http://127.0.0.1:7777/api/state", "about:blank"):
            t.proc.on_url(t.proc, bad)
            self.assertEqual(t.current_url, "oneapp://max-rechner/seite.html?x=1", bad)
        # Navigation aus der App heraus: sperrt der Inhaltsfilter; cog zeigt die Fehlerseite unter der gesperrten
        # Adresse, und auch eine erlaubte Domain ist nicht die Adresse der App
        for fremd in ("https://example.org/?daten=x", "https://api.example.org/"):
            t.proc.on_url(t.proc, fremd)
            self.assertEqual(t.current_url, "oneapp://max-rechner/seite.html?x=1", fremd)
        w = self.core.tiles[self.open("https://a.example/")]
        w.proc.on_url(w.proc, "oneapp://max-rechner/index.html")              # Web-Kachel: nie oneapp
        self.assertEqual(w.current_url, "https://a.example/")

    def test_oneapp_nie_ueber_kachel_oeffnen(self):
        with self.assertRaises(ApiError) as cm:
            self.core.open_tile("oneapp://max-rechner/index.html")
        self.assertEqual(cm.exception.code, "bad_url")
        self.assertEqual(self.status_von(lambda: A.oeffnen(self.core, "gibt-es-nicht")), 404)

    def status_von(self, fn):
        with self.assertRaises(ApiError) as cm:
            fn()
        return cm.exception.status

    def test_arbeitsraum(self):
        self.oeffnen()
        self.open("https://a.example/")
        ws = Workspaces(self.core, os.path.join(self.tmp, "ws"))
        export = ws.export()
        self.assertEqual(export["outputs"][0]["tiles"], [{"app": "max-rechner", "slot": 0},
                                                          {"url": "https://a.example/", "slot": 1}])
        export["outputs"][0]["tiles"] += [{"app": "max-rechner", "slot": 2}, {"app": "weg-app", "slot": 3}]
        r = ws.load(json.loads(json.dumps(export)))
        self.assertEqual(r["tiles"], 2)                       # doppelte App nur einmal, fehlende App weggelassen
        arten = sorted((t.art, t.app) for t in self.core.tiles.values())
        self.assertEqual(arten, [("app", "max-rechner"), ("web", None)])

    def test_entfernen_schliesst_die_kachel(self):
        t = self.oeffnen()
        erg = A.entfernen(self.core, "max-rechner")
        self.assertEqual(erg["entfernt"], "max-rechner")
        self.assertTrue(t.proc.stopping)
        self.assertEqual(len(t.proc.gewartet), 1)                 # erst gewartet, dann gelöscht
        self.assertEqual(self.core.tiles, {})
        self.assertEqual(self.core.apps.kennungen(), ("eva-notiz",))
        self.assertNotIn("max-rechner", [a["name"] for a in A.katalog(self.core.apps)])

    def test_zuruecksetzen_startet_am_selben_platz_neu(self):
        pfad, sha = paket(self.pakete, version="2.0.0", name="Rechner+")
        self.core.apps.installieren(pfad, "max/rechner", "v2.0.0", sha)
        self.open("https://a.example/")
        t = self.oeffnen()
        alt = t.proc
        self.assertTrue(alt.app["ordner"].endswith("/2.0.0"))
        erg = A.zuruecksetzen(self.core, "max-rechner")
        self.assertEqual((erg["version"], erg["neu_gestartet"]), ("1.0.0", 1))
        self.assertTrue(alt.stopping)
        self.assertIs(t.proc, alt)                                # neuer Prozess erst nach dem Ende des alten
        self.core.on_window_close(t.win)
        alt.on_exit(alt)                                          # alter Prozess beendet
        self.assertIsNot(t.proc, alt)
        self.assertEqual(t.proc.key, "tile-%s-2" % t.id)          # eigenes Profil (das alte löscht sein _reap)
        self.assertTrue(t.proc.app["ordner"].endswith("/1.0.0"))
        self.assertIn(t.id, self.core.tiles)
        self.assertEqual(self.core.focus_pending, t.id)
        self.map_all()
        self.assertIsNotNone(t.win)
        self.assertEqual(self.core.focused_tile, t.id)


class AppSucheUndApi(AppKern):
    def test_katalog_und_suche(self):
        k = A.katalog(self.core.apps)
        inst = [a for a in k if a.get("installiert")]
        self.assertEqual([a["name"] for a in inst], ["eva-notiz", "max-rechner"])   # nach Titel
        self.assertEqual(inst[1]["zeichen"], "R")
        self.assertEqual([a["name"] for a in k][:len(A.NAMEN)], list(A.NAMEN))
        v = suche.vorschlaege("rechner+", {"apps": A.suchquellen(self.core.apps)})
        self.assertEqual((v[0]["befehl"], v[0]["args"]), ("app.oeffnen", {"name": "max-rechner"}))
        self.assertNotIn("hinweis", v[0])          # Hinweise nur aus dem eigenen Katalog, nie aus einem Manifest
        self.assertFalse([a for a in inst if "hinweis" in a])
        self.oeffnen()
        v = suche.vorschlaege("rechner+", {"kacheln": self.core.tile_list()})
        self.assertEqual((v[0]["art"], v[0]["titel"]), ("kachel", "Rechner+"))

    def test_befehle(self):
        reg = commands.build(self.core, None, None)
        werte = [p for p in reg._cmds["app.oeffnen"].params if p.name == "name"][0].werte
        self.assertIn("max-rechner", werte)
        self.assertIn("notizen", werte)
        reg.call("app.oeffnen", {"name": "max-rechner"})
        with self.assertRaises(ApiError) as cm:
            reg.call("app.zuruecksetzen", {"name": "max-rechner"})
        self.assertEqual(cm.exception.code, "no_previous")
        with self.assertRaises(ApiError) as cm:
            reg.call("app.zuruecksetzen", {"name": "max-rechner", "version": "x" * 33})
        self.assertEqual(cm.exception.status, 400)                              # Version höchstens 32 Zeichen
        with self.assertRaises(ApiError) as cm:
            reg.call("app.entfernen", {"name": "gibt-es-nicht"})
        self.assertEqual(cm.exception.status, 404)
        self.assertEqual(reg.call("app.entfernen", {"name": "max-rechner"})["ergebnis"]["entfernt"], "max-rechner")
        self.assertNotIn("app.entfernen", suche.BEFEHLE)          # die Such-Seite darf keine App entfernen

    def test_api(self):
        api = Api(self.core)
        st, out = api.handle("GET", "/api/apps", {}, None, role="shell")
        self.assertEqual((st, [a["name"] for a in out["apps"]], out["fehler"]), (200, ["eva-notiz", "max-rechner"], None))
        st, out = api.handle("GET", "/api/apps/max-rechner/symbol", {}, None, role="suche")
        self.assertEqual(st, 200)
        self.assertIsInstance(out, Roh)
        self.assertEqual((out.data, out.ctype), (SYMBOL, "image/svg+xml"))
        self.assertEqual(api.handle("GET", "/api/apps", {}, None, role="suche")[0], 403)
        self.assertEqual(api.handle("GET", "/api/apps/max-rechner/symbol", {}, None, role="vorlage")[0], 403)
        self.assertEqual(api.handle("GET", "/api/apps/gibt-es-nicht/symbol", {}, None, role="shell")[0], 404)
        self.assertEqual(api.handle("GET", "/api/apps/..%2F/symbol", {}, None, role="shell")[0], 404)
        self.assertIn("img-src 'self' blob:", CSP_SEITE["/suche"])
        st, out = api.handle("GET", "/api/suche", {"q": ""}, None, role="suche")
        self.assertIn("max-rechner", [a["name"] for a in out["apps"]])


class TestSchema(unittest.TestCase):
    def test_app_kacheln(self):
        ws = {"version": 1, "outputs": [{"name": "A", "layout": "halves", "tiles": [{"app": "max-rechner", "slot": 0}]}]}
        self.assertEqual(schema.validate(ws)["outputs"][0]["tiles"], [{"app": "max-rechner", "slot": 0}])
        for t in ({"app": "Max", "slot": 0}, {"app": "a", "url": "https://x.org/", "slot": 0},
                  {"app": "a", "art": "vorlage", "slot": 0}, {"app": 5, "slot": 0}, {"app": "a"}):
            ws["outputs"][0]["tiles"] = [t]
            with self.assertRaises(schema.SchemaError, msg=t):
                schema.validate(ws)


class TestWebview(unittest.TestCase):
    """Argumente und Umgebung des cog-Prozesses einer App (ohne echtes cog)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def starten(self, key, url, stderr=b"", **kw):
        """Startet den Prozess mit einem falschen Popen (stderr: was cog ausgibt); gibt (Argumente, Umgebung)
        zurück, sobald er beendet und sein Profil gelöscht ist."""
        gestartet = {}

        class Popen:
            def __init__(self, args, env, **kw):
                gestartet.update(args=args, env=env)
                for a in args:
                    if a.startswith("--content-filter="):
                        pfad = a.split("=", 1)[1]
                        with open(pfad, encoding="utf-8") as f:
                            gestartet["filter"] = (pfad, stat.S_IMODE(os.stat(pfad).st_mode), f.read())
                self.pid, self.returncode = 4242, 0
                self.stderr = io.BytesIO(stderr)

            def wait(self, timeout=None):
                return 0
        profil = os.path.join(self.tmp, "profiles", key)
        p = tiles.WebviewProcess(key, url, profil, {}, **kw)
        with mock.patch.object(tiles.subprocess, "Popen", Popen):
            p.start()
        self.assertTrue(p.warten(1))
        for _ in range(200):                      # _reap löscht das Profil im eigenen Thread
            if not os.path.exists(profil):
                break
            time.sleep(0.01)
        self.assertFalse(os.path.exists(profil))
        self.filter = gestartet.get("filter")
        return gestartet["args"], gestartet["env"]

    def test_dir_handler_und_datenordner(self):
        daten = os.path.join(self.tmp, "app-daten", "max-rechner")
        args, env = self.starten("tile-t1", "oneapp://max-rechner/index.html",
                                 app_ordner="/z/apps/max-rechner/1.0.0", daten_dir=daten)
        self.assertEqual(args, tiles.WEBVIEW + tiles.medien_argumente() + ["--dir-handler=oneapp:/z/apps/max-rechner/1.0.0",
                                                "oneapp://max-rechner/index.html"])
        self.assertEqual(env["XDG_DATA_HOME"], daten)
        self.assertTrue(env["XDG_CACHE_HOME"].startswith(os.path.join(self.tmp, "profiles")))
        self.assertEqual(stat.S_IMODE(os.stat(daten).st_mode), 0o700)
        self.assertTrue(os.path.isdir(daten))     # die App-Daten bleiben

    def test_inhaltsfilter(self):
        regeln = P.inhaltsfilter({"domains": ["api.example.org"]})
        profil = os.path.join(self.tmp, "profiles", "tile-t1")
        args, _env = self.starten("tile-t1", "oneapp://max-rechner/index.html", app_ordner="/z/a/1.0.0",
                                  daten_dir=os.path.join(self.tmp, "daten"), inhaltsfilter=regeln)
        pfad = os.path.join(profil, "inhaltsfilter.json")
        self.assertEqual(args, tiles.WEBVIEW + tiles.medien_argumente() + ["--dir-handler=oneapp:/z/a/1.0.0", "--content-filter=" + pfad,
                                                "oneapp://max-rechner/index.html"])
        self.assertEqual(self.filter, (pfad, 0o600, regeln))   # im Profil (tmpfs), gelöscht mit ihm
        for key, url, kw in (("tile-t2", "oneapp://max-rechner/index.html", {"app_ordner": "/z/a/1.0.0"}),
                             ("tile-t3", "https://example.org/", {})):
            args, _env = self.starten(key, url, **kw)
            self.assertEqual([a for a in args if a.startswith("--content-filter")], [], key)
            self.assertIsNone(self.filter, key)

    def test_filter_nicht_uebersetzt(self):
        # cog lädt ohne Filter weiter, wenn WebKit ihn nicht übersetzen kann: die App-Kachel sofort beenden
        zeile = b"(cog:7): Cog-WARNING **: 12:52:12.718: Cannot compile filter: Failed to parse the JSON String.\n"
        for key, kw, erwartet in (
                ("tile-t1", {"app_ordner": "/z/a/1.0.0", "inhaltsfilter": "[]"}, 1),
                ("tile-t2", {"app_ordner": "/z/a/1.0.0", "inhaltsfilter": "[]", "stderr": b"Load started\n"}, 0),
                ("tile-t3", {}, 0)):                         # Web-Kachel ohne Filter: geht cog allein an
            with mock.patch.object(tiles.WebviewProcess, "stop") as stop:
                kw = dict({"stderr": zeile}, **kw)
                self.starten(key, "oneapp://max-rechner/index.html", **kw)
                for _ in range(200):                         # stderr liest ein eigener Thread
                    if stop.call_count >= erwartet and os.path.exists(os.path.join(self.tmp, "logs", key + ".log")):
                        break
                    time.sleep(0.01)
                time.sleep(0.05)
                self.assertEqual(stop.call_count, erwartet, key)

    def test_webassembly_nur_mit_freigabe(self):
        _args, env = self.starten("tile-t1", "oneapp://max-rechner/index.html", app_ordner="/z/a/1.0.0",
                                  daten_dir=os.path.join(self.tmp, "daten"), wasm_aus=True)
        self.assertEqual(env["JSC_useWasm"], "false")
        for key, url, kw in (("tile-t2", "oneapp://max-rechner/index.html", {"app_ordner": "/z/a/1.0.0"}),
                             ("tile-t3", "https://example.org/", {})):
            _args, env = self.starten(key, url, **kw)
            self.assertEqual([k for k in env if k.startswith("JSC_")], [], key)


if __name__ == "__main__":
    unittest.main()
