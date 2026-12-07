"""Standard-Öffner (PLAN.md 3l, Vorschlag 4): Wahl je Typ (oeffnen.py), Eingang der Apps (app_eingang.py),
Manifest "oeffnet" (apppaket), Kern (datei_an_app), Befehle datei.oeffnen und oeffnen.setzen, Dateien-Liste und
Suche."""
import errno
import json
import os
import shutil
import stat
import tempfile
import unittest
from unittest import mock

from onehumanity_os import app_eingang as E
from onehumanity_os import apppaket as P
from onehumanity_os import commands, dateien, suche
from onehumanity_os import meine_apps as M
from onehumanity_os import oeffnen as O
from onehumanity_os.core import ApiError
from onehumanity_os.dateien import Dateien
from onehumanity_os.server import EINSTELLUNGEN_BEFEHLE, Api
from tests.unit.test_apppaket import PNG, dateien as paket_dateien, zip_aus
from tests.unit.test_core import Base
from tests.unit.test_meine_apps import Prozess, paket

APPS = [{"name": "max-foto", "titel": "Foto+", "oeffnet": ["bild"]},
        {"name": "eva-spieler", "titel": "Spieler <b>", "oeffnet": ["audio", "video"]},
        {"name": "max-rechner", "titel": "Rechner", "oeffnet": []}]


def status(fn, *args, **kw):
    with unittest.TestCase().assertRaises(ApiError) as cm:
        fn(*args, **kw)
    return cm.exception.status, cm.exception.code


class Manifest(unittest.TestCase):
    def test_oeffnet(self):
        m = P.pruefe_manifest(json.dumps({"name": "A", "symbol": "s.svg", "version": "1", "domains": [],
                                          "oeffnet": ["video", "bild"]}).encode())
        self.assertEqual(m["oeffnet"], ["bild", "video"])            # feste Reihenfolge, wie OEFFNET_TYPEN
        self.assertEqual(P.oeffnet(m), ["bild", "video"])

    def test_ohne_oeffnet_bleibt_das_manifest_wie_bisher(self):
        # Gespeicherte Manifeste werden beim Laden noch einmal geprüft und müssen gleich bleiben (meine_apps)
        m = P.pruefe_manifest(json.dumps({"name": "A", "symbol": "s.svg", "version": "1", "domains": []}).encode())
        self.assertNotIn("oeffnet", m)
        self.assertEqual(P.oeffnet(m), [])

    def test_falsch(self):
        for falsch in ("bild", ["bild", "bild"], ["exe"], [1], [None], ["Bild"], list(P.OEFFNET_TYPEN) + ["bild"],
                       {"bild": True}, ["datei"]):
            with self.assertRaises(P.PaketFehler, msg=repr(falsch)):
                P.pruefe_manifest(json.dumps({"name": "A", "symbol": "s.svg", "version": "1", "domains": [],
                                              "oeffnet": falsch}).encode())

    def test_typen_wie_in_dateien(self):
        self.assertEqual(set(P.OEFFNET_TYPEN), set(dateien.TYPEN))
        self.assertEqual(O.TYPEN, P.OEFFNET_TYPEN)
        self.assertEqual(set(O.TITEL), set(O.TYPEN))

    def test_eingang_im_paket_verboten(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        for name in (".eingang/liste.json", ".eingang"):
            pfad = os.path.join(tmp, "p.zip")
            with open(pfad, "wb") as f:
                f.write(zip_aus(paket_dateien(dazu=[(name, b"{}")])))
            with self.assertRaises(P.PaketFehler) as cm:
                P.entpacken(pfad, os.path.join(tmp, "app"), P.sha256_datei(pfad))
            self.assertIn(".eingang", str(cm.exception))


class Wahl(unittest.TestCase):
    def test_standard(self):
        self.assertEqual([O.wirksam(t, {}, []) for t in O.TYPEN],
                         ["ansicht", "ansicht", "ansicht", None, None, None, None])
        # Eine App gilt nie von selbst, auch nicht als einzige für ihren Typ
        self.assertIsNone(O.wirksam("audio", {}, APPS))
        self.assertEqual(O.wirksam("bild", {}, APPS), "ansicht")

    def test_moeglich(self):
        self.assertEqual(O.moeglich("bild", APPS), [("ansicht", None), ("app:max-foto", "Foto+")])
        self.assertEqual(O.moeglich("video", APPS), [("app:eva-spieler", "Spieler <b>")])
        self.assertEqual(O.moeglich("archiv", APPS), [])

    def test_gewaehlt(self):
        wahl = {"bild": "app:max-foto", "audio": "app:eva-spieler", "pdf": "ansicht"}
        self.assertEqual(O.wirksam("bild", wahl, APPS), "app:max-foto")
        self.assertEqual(O.wirksam("audio", wahl, APPS), "app:eva-spieler")
        self.assertEqual(O.wirksam("video", wahl, APPS), None)

    def test_wahl_gilt_nur_solange_sie_geht(self):
        wahl = {"bild": "app:max-foto", "audio": "app:eva-spieler", "text": "app:max-foto"}
        ohne = [a for a in APPS if a["name"] != "max-foto"]
        self.assertEqual(O.wirksam("bild", wahl, ohne), "ansicht")             # App entfernt: wieder die Ansicht
        anders = [dict(a, oeffnet=["video"]) if a["name"] == "eva-spieler" else a for a in APPS]
        self.assertIsNone(O.wirksam("audio", wahl, anders))                    # öffnet den Typ nicht mehr
        self.assertEqual(O.wirksam("text", wahl, APPS), "ansicht")             # öffnet Text gar nicht

    def test_pruefe(self):
        self.assertEqual(O.pruefe({"version": 1, "wahl": {"bild": "app:max-foto", "pdf": "ansicht"}}),
                         {"bild": "app:max-foto", "pdf": "ansicht"})
        for falsch in ([], {"version": 1}, {"version": 2, "wahl": {}}, {"version": 1, "wahl": []},
                       {"version": 1, "wahl": {}, "x": 1}, {"version": 1, "wahl": {"exe": "ansicht"}},
                       {"version": 1, "wahl": {"bild": "app:"}}, {"version": 1, "wahl": {"bild": "app:../x"}},
                       {"version": 1, "wahl": {"bild": "app:Max"}}, {"version": 1, "wahl": {"bild": "ansichtx"}},
                       {"version": 1, "wahl": {"bild": 5}}, {"version": True, "wahl": {}}):
            with self.assertRaises(ValueError, msg=repr(falsch)):
                O.pruefe(falsch)


class FakeApps:
    def __init__(self, liste):
        self.apps = list(liste)

    def liste(self):
        return [dict(a) for a in self.apps]


class Speicher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.apps = FakeApps(APPS)

    def neu(self):
        return O.OeffnenMit(self.tmp, self.apps)

    def test_setzen_und_laden(self):
        o = self.neu()
        self.assertEqual(o.setzen("audio", "app:eva-spieler"), {"typ": "audio", "wahl": "app:eva-spieler"})
        self.assertEqual(o.oeffner("audio"), "app:eva-spieler")
        pfad = os.path.join(self.tmp, O.DATEI)
        self.assertEqual(stat.S_IMODE(os.stat(pfad).st_mode), 0o600)
        with open(pfad, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"version": 1, "wahl": {"audio": "app:eva-spieler"}})
        self.assertEqual(self.neu().oeffner("audio"), "app:eva-spieler")      # nach dem Neustart gleich
        optionen = {t["typ"]: t for t in self.neu().optionen()}
        self.assertEqual(list(optionen), list(O.TYPEN))
        self.assertEqual(optionen["audio"], {"typ": "audio", "wahl": "app:eva-spieler",
                                             "optionen": [{"wert": "app:eva-spieler", "titel": "Spieler <b>"}]})
        self.assertEqual(optionen["bild"]["optionen"], [{"wert": "ansicht", "titel": None},
                                                        {"wert": "app:max-foto", "titel": "Foto+"}])
        self.assertEqual(optionen["archiv"], {"typ": "archiv", "wahl": None, "optionen": []})

    def test_falsche_wahl(self):
        o = self.neu()
        for typ, wert in (("exe", "ansicht"), ("audio", "ansicht"), ("audio", "app:max-foto"),
                          ("bild", "app:gibt-es-nicht"), ("bild", "app:max-rechner"), ("bild", "Ansicht")):
            self.assertEqual(status(o.setzen, typ, wert), (400, "bad_params"), (typ, wert))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, O.DATEI)))

    def test_standard(self):
        o = self.neu()
        o.setzen("bild", "app:max-foto")
        self.assertEqual(o.setzen("bild", ""), {"typ": "bild", "wahl": "ansicht"})
        o.setzen("audio", "app:eva-spieler")
        self.assertEqual(o.setzen("audio", ""), {"typ": "audio", "wahl": None})
        self.assertEqual(self.neu()._wahl, {})

    def test_entfernte_app(self):
        o = self.neu()
        o.setzen("bild", "app:max-foto")
        o.setzen("video", "app:eva-spieler")
        self.apps.apps = [a for a in APPS if a["name"] != "max-foto"]
        self.assertEqual(o.oeffner("bild"), "ansicht")
        self.apps.apps = list(APPS)                      # dieselbe App wieder da: ihre Wahl gilt wieder
        self.assertEqual(o.oeffner("bild"), "app:max-foto")
        self.apps.apps = [a for a in APPS if a["name"] != "max-foto"]
        o.setzen("pdf", "ansicht")                       # neue Wahl: Einträge nicht installierter Apps fallen weg
        self.assertEqual(self.neu()._wahl, {"video": "app:eva-spieler", "pdf": "ansicht"})

    def test_kaputte_datei(self):
        pfad = os.path.join(self.tmp, O.DATEI)
        for inhalt in (b"{", b"\xff", json.dumps({"version": 1, "wahl": {"bild": "app:../../x"}}).encode(),
                       b" " * (O.MAX_DATEI + 1)):
            with open(pfad, "wb") as f:
                f.write(inhalt)
            with self.assertLogs("onehumanity_os.oeffnen", "ERROR"):
                self.assertEqual(self.neu().oeffner("bild"), "ansicht")
        os.unlink(pfad)
        ziel = os.path.join(self.tmp, "anderswo.json")
        with open(ziel, "w") as f:
            json.dump({"version": 1, "wahl": {"audio": "app:eva-spieler"}}, f)
        os.symlink(ziel, pfad)                             # Symlink: nicht gefolgt
        with self.assertLogs("onehumanity_os.oeffnen", "ERROR"):
            self.assertIsNone(self.neu().oeffner("audio"))

    def test_ohne_apps(self):
        o = O.OeffnenMit(self.tmp, None)
        self.assertEqual([t["wahl"] for t in o.optionen()], ["ansicht"] * 3 + [None] * 4)
        self.assertEqual(o.apps_fuer("bild"), [])
        self.assertEqual(self.neu().apps_fuer("audio"), ["Spieler <b>"])


class Eingang(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.wurzel = os.path.join(self.tmp, "Dateien", ".app-eingang")
        self.e = E.AppEingang(self.wurzel, max_dateien=3, max_kopie=1000)
        self.quelle = os.path.join(self.tmp, "Urlaub.png")
        with open(self.quelle, "wb") as f:
            f.write(PNG)

    def geben(self, kennung="max-foto", name="Urlaub.png", pfad=None):
        with open(pfad or self.quelle, "rb") as f:
            return self.e.uebergeben(kennung, f, name, "bild", ".png")

    def liste(self, kennung="max-foto"):
        with open(os.path.join(self.e.pfad(kennung), E.LISTE), encoding="utf-8") as f:
            return json.load(f)

    def test_ordner(self):
        pfad = self.e.ordner("max-foto")
        self.assertEqual(os.path.dirname(pfad), self.wurzel)
        self.assertRegex(os.path.basename(pfad), r"\A[0-9a-f]{32}\Z")           # zufällig, nicht die Kennung
        self.assertEqual(self.e.pfad("max-foto"), pfad)
        self.assertIsNone(self.e.pfad("eva-spieler"))
        for p in (self.wurzel, pfad):
            self.assertEqual(stat.S_IMODE(os.lstat(p).st_mode), 0o700)
        self.assertEqual(self.liste(), {"version": 1, "dateien": []})
        self.assertEqual(os.listdir(pfad), [E.LISTE])
        self.geben()
        self.assertEqual(self.e.ordner("max-foto"), pfad)                    # Neustart der Kachel: bleibt
        self.assertEqual(len(self.liste()["dateien"]), 1)
        self.assertNotEqual(self.e.ordner("eva-spieler"), pfad)
        for falsch in ("", "..", "../x", "a/b", "Max", "-a", "a" * 64, None):
            with self.assertRaises(ValueError, msg=repr(falsch)):
                self.e.ordner(falsch)

    def test_uebergeben(self):
        pfad = self.e.ordner("max-foto")
        e1 = self.geben(name="Urlaub <b>.png")
        e2 = self.geben()
        self.assertEqual(e1, {"nr": 1, "datei": "1.png", "name": "Urlaub <b>.png", "typ": "bild",
                              "groesse": len(PNG)})
        self.assertEqual(e2["nr"], 2)
        self.assertEqual(self.liste(), {"version": 1, "dateien": [e1, e2]})
        for e in (e1, e2):
            with open(os.path.join(pfad, e["datei"]), "rb") as f:
                self.assertEqual(f.read(), PNG)
        self.assertEqual(sorted(os.listdir(pfad)), ["1.png", "2.png", E.LISTE])
        self.assertEqual(status(self.geben, "eva-spieler"), (409, "no_inbox"))

    def test_hoechstens_n_dateien(self):
        pfad = self.e.ordner("max-foto")
        for _ in range(5):
            self.geben()
        self.assertEqual([d["nr"] for d in self.liste()["dateien"]], [3, 4, 5])
        self.assertEqual(sorted(os.listdir(pfad)), ["3.png", "4.png", "5.png", E.LISTE])

    @unittest.skipUnless(os.path.isdir("/proc/self/fd"), "nur unter Linux (/proc)")
    def test_harter_link(self):
        self.e.max_kopie = 1                              # keine Kopie: es muss der Link sein
        pfad = self.e.ordner("max-foto")
        self.geben()
        self.assertEqual(os.stat(os.path.join(pfad, "1.png")).st_ino, os.stat(self.quelle).st_ino)

    def test_kopie_wenn_kein_link_geht(self):
        pfad = self.e.ordner("max-foto")
        with mock.patch("os.link", side_effect=OSError(errno.EXDEV, "anderer Mount")):
            self.geben()
        ziel = os.path.join(pfad, "1.png")
        self.assertNotEqual(os.stat(ziel).st_ino, os.stat(self.quelle).st_ino)
        self.assertEqual(stat.S_IMODE(os.stat(ziel).st_mode), 0o600)
        with open(ziel, "rb") as f:
            self.assertEqual(f.read(), PNG)

    def test_zu_gross_fuer_eine_kopie(self):
        gross = os.path.join(self.tmp, "Gross.png")
        with open(gross, "wb") as f:
            f.write(b"x" * 1001)
        pfad = self.e.ordner("max-foto")
        with mock.patch("os.link", side_effect=OSError(errno.EXDEV, "anderer Mount")):
            self.assertEqual(status(self.geben, pfad=gross), (413, "too_large"))
            self.geben()
        self.assertEqual(sorted(os.listdir(pfad)), ["1.png", E.LISTE])
        self.assertEqual([d["nr"] for d in self.liste()["dateien"]], [1])

    def test_entfernen_und_aufraeumen(self):
        pfad = self.e.ordner("max-foto")
        self.geben()
        self.assertTrue(self.e.entfernen("max-foto"))
        self.assertFalse(os.path.exists(pfad))
        self.assertIsNone(self.e.pfad("max-foto"))
        self.assertFalse(self.e.entfernen("max-foto"))
        self.assertTrue(os.path.isfile(self.quelle))                       # das Original bleibt
        self.assertNotEqual(self.e.ordner("max-foto"), pfad)               # neue Kachel, neuer Name
        self.e.ordner("eva-spieler")
        E.AppEingang(self.wurzel).aufraeumen()
        self.assertFalse(os.path.exists(self.wurzel))
        # Ein Symlink an Stelle der Wurzel wird gelöscht, nicht verfolgt
        fremd = os.path.join(self.tmp, "fremd")
        os.mkdir(fremd)
        with open(os.path.join(fremd, "wichtig"), "w") as f:
            f.write("x")
        os.symlink(fremd, self.wurzel)
        E.AppEingang(self.wurzel).aufraeumen()
        self.assertFalse(os.path.lexists(self.wurzel))
        self.assertTrue(os.path.isfile(os.path.join(fremd, "wichtig")))
        os.symlink(fremd, self.wurzel)
        E.AppEingang(self.wurzel).ordner("max-foto")                       # ordner() ersetzt ihn durch einen Ordner
        self.assertFalse(os.path.islink(self.wurzel))
        self.assertEqual(os.listdir(fremd), ["wichtig"])

    def test_verbinden(self):
        version = os.path.join(self.tmp, "apps", "max-foto", "1.0.0")
        os.makedirs(os.path.join(version, "bilder"))
        for name in ("index.html", "app.js", ".eingang"):
            with open(os.path.join(version, name), "w") as f:
                f.write(name)
        eingang = self.e.ordner("max-foto")
        profil = os.path.join(self.tmp, "profil")
        os.mkdir(profil)
        ziel = E.verbinden(version, eingang, profil)
        self.assertEqual(os.path.dirname(ziel), profil)
        self.assertRegex(os.path.basename(ziel), r"\A[0-9a-f]{32}\Z")
        self.assertEqual(stat.S_IMODE(os.lstat(ziel).st_mode), 0o700)
        self.assertNotEqual(E.verbinden(version, eingang, profil), ziel)  # jedes Mal ein neuer Name
        self.assertEqual(sorted(os.listdir(ziel)), [".eingang", "app.js", "bilder", "index.html"])
        for name in ("app.js", "bilder", "index.html"):
            self.assertEqual(os.readlink(os.path.join(ziel, name)), os.path.join(version, name))
        self.assertEqual(os.readlink(os.path.join(ziel, ".eingang")), eingang)
        with open(os.path.join(ziel, ".eingang", E.LISTE)) as f:
            self.assertEqual(json.load(f)["dateien"], [])
        shutil.rmtree(profil)                                              # wie das Profil am Ende der Kachel
        self.assertEqual(sorted(os.listdir(version)), [".eingang", "app.js", "bilder", "index.html"])
        self.assertTrue(os.path.isfile(os.path.join(eingang, E.LISTE)))


class Lesen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.w = os.path.join(self.tmp, "Dateien")
        self.d = Dateien(self.w, os.path.join(self.w, ".papierkorb"))
        self.d.liste()
        with open(os.path.join(self.w, "Eingang", "Foto.png"), "wb") as f:
            f.write(PNG)

    def test_lesen(self):
        with self.d.lesen("Eingang", "Foto.png") as f:
            os.rename(os.path.join(self.w, "Eingang", "Foto.png"), os.path.join(self.w, "Eingang", "B.png"))
            self.assertEqual(f.read(), PNG)                    # bleibt bei der geöffneten Datei

    def test_nur_regulaere_dateien(self):
        os.symlink(os.path.join(self.w, "Eingang", "Foto.png"), os.path.join(self.w, "Eingang", "Link.png"))
        os.mkfifo(os.path.join(self.w, "Eingang", "Rohr.png"))
        os.mkdir(os.path.join(self.w, "Eingang", "Ordner.png"))
        for name in ("Link.png", "Rohr.png", "Ordner.png"):
            self.assertEqual(status(self.d.lesen, "Eingang", name), (400, "not_a_file"), name)
        self.assertEqual(status(self.d.lesen, "Eingang", "Fehlt.png")[0], 404)
        self.assertEqual(status(self.d.lesen, "Eingang", "../x.png")[1], "bad_name")
        self.assertEqual(status(self.d.lesen, ".papierkorb", "x.png")[1], "bad_name")


class Kern(Base):
    """Kern und Befehle mit echten Apps, echtem Eingang und echter Wahl (Zustand im Temp-Ordner)."""

    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        pakete = os.path.join(self.tmp, "pakete")
        os.makedirs(pakete)
        state = os.path.join(self.tmp, "state")
        self.core.apps = M.InstallierteApps(state)
        for repo, name, oeffnet in (("max/foto", "Foto+", ["bild"]), ("eva/spieler", "Spieler", ["audio"]),
                                    ("max/rechner", "Rechner", None)):
            extra = {"oeffnet": oeffnet} if oeffnet is not None else {}
            pfad, sha = paket(pakete, name=name, **extra)
            self.core.apps.installieren(pfad, repo, "v1.0.0", sha)
        self.w = os.path.join(self.tmp, "Dateien")
        self.d = Dateien(self.w, os.path.join(self.w, ".papierkorb"))
        self.d.liste()
        for name, inhalt in (("Foto.png", PNG), ("Lied.mp3", b"ID3"), ("Archiv.zip", b"PK")):
            with open(os.path.join(self.w, "Eingang", name), "wb") as f:
                f.write(inhalt)
        self.core.eingang = E.AppEingang(os.path.join(self.w, ".app-eingang"))
        self.core.oeffnen = O.OeffnenMit(state, self.core.apps)
        self.core.dateien_url = lambda: "http://127.0.0.1:7777/dateien#token=x"
        self.core.system_urls["ansicht"] = lambda k: "http://127.0.0.1:7777/ansicht#token=x&ansicht=" + k
        self.beim_start = {}                         # Kennung -> Inhalt des Eingangs, als ihr Prozess entstand

        def make(key, url, bg, on_exit, on_url=None, app=None, inhaltsfilter=None):
            p = Prozess(key, url, bg, on_exit, on_url, app=app)
            if app and app.get("eingang"):
                with open(os.path.join(app["eingang"], E.LISTE)) as f:
                    self.beim_start[os.path.basename(app["daten"])] = json.load(f)["dateien"]
            self.procs.append(p)
            return p
        self.core.make_process = make
        self.reg = commands.build(self.core, None, None, dateien=self.d)

    def befehl(self, _befehl, **args):
        r = self.reg.call(_befehl, args)["ergebnis"]
        self.map_all()
        return r

    def eingang(self, kennung):
        return self.core.eingang.pfad(kennung)

    def eingaenge(self):
        w = os.path.join(self.w, ".app-eingang")
        return os.listdir(w) if os.path.isdir(w) else []

    def test_app_mit_oeffnet_bekommt_einen_eingang(self):
        foto = self.core.tiles[self.befehl("app.oeffnen", name="max-foto")["id"]]
        rechner = self.core.tiles[self.befehl("app.oeffnen", name="max-rechner")["id"]]
        pfad = foto.proc.app["eingang"]
        self.assertEqual(pfad, self.eingang("max-foto"))
        self.assertTrue(foto.eingang)
        self.assertNotIn("eingang", rechner.proc.app)
        self.assertFalse(rechner.eingang)
        self.assertEqual(self.beim_start, {"max-foto": []})
        self.core.close_tile(foto.id)
        self.assertFalse(os.path.exists(pfad))                            # der Eingang geht mit der Kachel
        self.assertEqual(self.eingaenge(), [])

    def test_ansicht_bleibt_standard(self):
        r = self.befehl("datei.oeffnen", ordner="Eingang", name="Foto.png")
        self.assertEqual(self.core.tiles[r["id"]].art, "ansicht")
        self.assertEqual(self.beim_start, {})

    def test_gewaehlte_app_startet_daneben_mit_der_datei(self):
        self.core.set_layout("OUT-1", "full")
        d = self.core.open_tile(None, art="dateien")["id"]
        self.map_all()
        self.befehl("oeffnen.setzen", typ="bild", mit="app:max-foto")
        r = self.befehl("datei.oeffnen", ordner="Eingang", name="Foto.png")
        t = self.core.tiles[r["id"]]
        self.assertEqual((t.art, t.app, r["app"], r["nr"]), ("app", "max-foto", "max-foto", 1))
        # Die Datei lag schon im Eingang, als der Prozess der App entstand
        self.assertEqual(self.beim_start["max-foto"], [{"nr": 1, "datei": "1.png", "name": "Foto.png",
                                                       "typ": "bild", "groesse": len(PNG)}])
        with open(os.path.join(self.eingang("max-foto"), "1.png"), "rb") as f:
            self.assertEqual(f.read(), PNG)
        self.assertEqual(self.core.snapshot()["outputs"][0]["layout"], "halves")   # daneben, wie die Ansicht
        self.assertEqual(self.rect(d), (0, 0, 640, 748))
        self.assertEqual(self.core.focused_tile, t.id)

    def test_offene_app_kommt_nach_vorn(self):
        self.befehl("oeffnen.setzen", typ="audio", mit="app:eva-spieler")
        a = self.befehl("app.oeffnen", name="eva-spieler")["id"]
        b = self.open("https://a.example/")
        self.map_all()
        self.assertEqual(self.core.focused_tile, b)
        r = self.befehl("datei.oeffnen", ordner="Eingang", name="Lied.mp3")
        self.assertEqual((r["id"], r["schon_offen"], r["nr"]), (a, True, 1))
        self.assertEqual(self.core.focused_tile, a)                        # Fokus: die App liest nach
        self.befehl("datei.oeffnen", ordner="Eingang", name="Lied.mp3")
        with open(os.path.join(self.eingang("eva-spieler"), E.LISTE)) as f:
            self.assertEqual([d["datei"] for d in json.load(f)["dateien"]], ["1.mp3", "2.mp3"])
        self.assertEqual(len([t for t in self.core.tiles.values() if t.art == "app"]), 1)

    def test_ohne_wahl(self):
        # Audio: eine App gibt es, gewählt ist keine -> Hinweis auf die Einstellungen; Archiv: nichts dafür
        self.assertEqual(status(self.befehl, "datei.oeffnen", ordner="Eingang", name="Lied.mp3"),
                         (415, "choose_opener"))
        self.assertEqual(status(self.befehl, "datei.oeffnen", ordner="Eingang", name="Archiv.zip"),
                         (415, "cannot_open"))
        self.assertEqual(self.core.tiles, {})
        self.assertEqual(self.eingaenge(), [])

    def test_app_ohne_oeffnet_bekommt_nichts(self):
        self.assertEqual(status(self.befehl, "oeffnen.setzen", typ="bild", mit="app:max-rechner"),
                         (400, "bad_params"))
        self.assertEqual(status(self.core.datei_an_app, "max-rechner", None, "x.png", "bild", ".png"),
                         (409, "cannot_open"))
        self.assertEqual(self.eingaenge(), [])

    def test_app_startet_nicht(self):
        self.befehl("oeffnen.setzen", typ="bild", mit="app:max-foto")
        with mock.patch.object(self.core, "open_tile", side_effect=ApiError(409, "too_many_tiles", "voll")):
            self.assertEqual(status(self.befehl, "datei.oeffnen", ordner="Eingang", name="Foto.png"),
                             (409, "too_many_tiles"))
        self.assertEqual(self.eingaenge(), [])                            # der Eingang geht wieder

    def test_rolle_und_liste(self):
        self.assertIn("oeffnen.setzen", EINSTELLUNGEN_BEFEHLE)
        api = Api(self.core, None, self.reg, None, None, self.d)
        self.assertEqual(api._oeffenbar(), ["bild", "pdf", "text", "audio"])
        self.assertEqual(api._oeffenbar(wirksam=True), ["bild", "pdf", "text"])
        self.befehl("oeffnen.setzen", typ="audio", mit="app:eva-spieler")
        self.assertEqual(api._oeffenbar(wirksam=True), ["bild", "pdf", "text", "audio"])
        st, out = api.get_dateien({}, {}, None)
        self.assertEqual(out["oeffnen"], ["bild", "pdf", "text", "audio"])

    def test_suche(self):
        quellen = {"dateien": self.d.liste()["dateien"], "oeffnen": ["bild", "pdf", "text", "audio"]}

        def befehl(q, quellen):
            return [v["befehl"] for v in suche.vorschlaege(q, quellen) if v["art"] == "datei"]
        self.assertEqual([befehl(q, quellen) for q in ("foto", "lied", "archiv")],
                         [["datei.oeffnen"], ["datei.oeffnen"], ["dateien.oeffnen"]])
        self.assertEqual(befehl("lied", {"dateien": quellen["dateien"]}), ["dateien.oeffnen"])  # nur die Ansicht


if __name__ == "__main__":
    unittest.main()
