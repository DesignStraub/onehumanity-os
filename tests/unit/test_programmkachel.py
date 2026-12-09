"""3i S4: Desktop-Programme als Kachel im Kern (core: art "programm").

Der Prozess ist hier ein falscher: Er hat eine PID für flatpak run (ohne Fenster) und eine Menge von PIDs in seiner
cgroup (besitzt), aus der die Fenster kommen; im Betrieb liest programmkachel.ProgrammProzess dafür /proc/<pid>/cgroup.
"""
import itertools
import json
import os
import shutil
import signal
import tempfile
import threading
import types
import unittest
from unittest import mock

from onehumanity_os import commands
from onehumanity_os import core as C
from onehumanity_os import layout as L
from onehumanity_os import programmkachel as PK
from onehumanity_os import schema
from onehumanity_os.core import ApiError
from onehumanity_os.workspace import Workspaces
from tests.unit.test_core import Base

K = "io.mpv.Mpv"
_pids = itertools.count(5000)


class FalschesProgramm:
    def __init__(self, key, start, on_exit):
        self.key, self.start_info, self.on_exit = key, start, on_exit
        self.kennung = start["kennung"]
        self.pid = None
        self.kinder = set()          # PIDs in der cgroup der Kachel (die Fenster kommen von hier)
        self.stopping = False
        self.polite = None
        self.startgroesse = None
        self.proc = types.SimpleNamespace(returncode=0)     # wie subprocess.Popen (Protokoll beim Ende)

    def start(self):
        self.pid = next(_pids)
        self.kinder = {self.pid, next(_pids)}

    def fenster_pid(self):
        return max(self.kinder)

    def besitzt(self, pid):
        return pid in self.kinder

    def stop(self, polite=0.0, grace=3.0):
        self.stopping = True
        self.polite = polite

    def warten(self, timeout):
        return self.stopping


class FalscheProgramme:
    """Wie programme.Programme, soweit der Kern es braucht."""

    def __init__(self):
        self.installiert = {K: "mpv-Medienwiedergabe", "org.example.Leer": None}
        self.an = True
        self.starts = []

    def start(self, kennung):
        self.starts.append(kennung)
        if not self.an:
            raise ApiError(409, "disabled", "Desktop-Programme sind ausgeschaltet")
        if kennung not in self.installiert:
            raise ApiError(404, "not_found", "Programm nicht installiert")
        return {"kennung": kennung, "titel": self.installiert[kennung] or kennung,
                "kommando": "mpv" if kennung == K else None, "args": ["--player-operation-mode=pseudo-gui", "--"]
                if kennung == K else []}

    def titel(self, kennung):
        return self.installiert.get(kennung)


class ProgrammBasis(Base):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(L, "POPUP_MIN", (608, 368))     # wie test_dateidialog: Hälften bleiben teilbar
        patcher.start()
        self.addCleanup(patcher.stop)
        self.programme = FalscheProgramme()
        self.progs = []

        def make(key, start, on_exit):
            p = FalschesProgramm(key, start, on_exit)
            self.progs.append(p)
            return p
        self.core.programme = self.programme
        self.core.make_programm = make
        self._fenster = itertools.count(700)

    def programm(self, kennung=K, **kw):
        r = self.core.open_programm(kennung, **kw)
        return r["id"]

    def fenster(self, tid):
        """Das Programm der Kachel öffnet ein Fenster (aus seiner cgroup) -> Fenster-ID."""
        win = next(self._fenster)
        self.core.on_window_new(win, self.core.tiles[tid].proc.fenster_pid())
        return win

    def ende(self, tid):
        p = self.core.tiles[tid].proc
        self.core._on_process_exit(p)


class Oeffnen(ProgrammBasis):
    def test_kachel_mit_dem_fenster_des_programms(self):
        a = self.programm()
        t = self.core.tiles[a]
        self.assertEqual((t.art, t.programm, t.url), (C.PROGRAMM, K, "programm:" + K))
        self.assertEqual(self.progs[0].key, "tile-" + a)        # Schlüssel tile-: cgroup unter "web"
        self.assertEqual(self.progs[0].start_info, {"kennung": K, "kommando": "mpv",
                                                    "args": ["--player-operation-mode=pseudo-gui", "--"]})
        self.assertIsNone(t.win)                                  # flatpak run selbst hat kein Fenster
        self.map_all()
        self.assertIsNone(t.win)
        win = self.fenster(a)
        self.assertEqual(t.win, win)
        self.assertEqual(self.comp.shown[win], (0, 0, 640, 748))   # im Feld wie jede Kachel (Hälften)
        self.assertEqual(self.comp.focused, win)

    def test_je_programm_eine_kachel(self):
        a = self.programm()
        self.fenster(a)
        b = self.open("https://b.example/")
        r = self.core.open_programm(K)
        self.assertEqual((r["id"], r.get("schon_offen")), (a, True))
        self.assertEqual(self.core.focused_tile, a)
        self.assertEqual(len(self.progs), 1)
        self.assertIn(b, self.core.tiles)

    def test_pruefung_vor_dem_start(self):
        for an, kennung, code in ((False, K, "disabled"), (True, "org.example.Fehlt", "not_found")):
            self.programme.an = an
            with self.assertRaises(ApiError) as e:
                self.core.open_programm(kennung)
            self.assertEqual(e.exception.code, code)
        self.assertEqual((self.progs, self.core.tiles), ([], {}))

    def test_ohne_programme_nicht_verfuegbar(self):
        self.core.programme = None
        with self.assertRaises(ApiError) as e:
            self.core.open_programm(K)
        self.assertEqual((e.exception.status, e.exception.code), (501, "not_available"))
        with self.assertRaises(ApiError) as e:
            self.core.open_tile(None, art=C.PROGRAMM, programm="io.mpv.Mpv")   # nur über open_programm
        self.assertEqual(e.exception.status, 501)

    def test_name_fuer_leiste_und_suche(self):
        a = self.programm()
        b = self.programm("org.example.Leer")
        liste = {t["id"]: t for t in self.core.tile_list()}
        self.assertEqual((liste[a]["art"], liste[a]["programm"], liste[a]["titel"]),
                         ("programm", K, "mpv-Medienwiedergabe"))
        self.assertEqual(liste[b]["titel"], "org.example.Leer")  # ohne Namen: die Kennung

    def test_fremdes_fenster_bleibt_unbekannt(self):
        a = self.programm()
        self.fenster(a)
        self.core.on_window_new(999, 31337)                      # aus keiner Kachel-cgroup
        self.assertIn(999, self.comp.closed)


class WeitereFenster(ProgrammBasis):
    def test_im_teilbereich(self):
        a = self.programm()
        haupt = self.fenster(a)
        zweit = self.fenster(a)
        d = self.core.dialoge[zweit]
        self.assertEqual((d.kachel, d.eigen), (a, True))
        self.assertEqual(self.comp.shown[haupt], (0, 0, 640, 380))
        self.assertEqual(self.comp.shown[zweit], (0, 380, 640, 368))
        self.assertEqual(self.comp.focused, zweit)
        self.core.on_window_close(zweit)
        self.assertEqual(self.comp.shown[haupt], (0, 0, 640, 748))

    def test_ohne_fokus_keine_tastatur(self):
        a = self.programm()
        haupt = self.fenster(a)
        b = self.open("https://b.example/")
        self.assertEqual(self.core.focused_tile, b)
        zweit = self.fenster(a)
        self.assertIn(zweit, self.core.dialoge)
        self.assertNotEqual(self.comp.focused, zweit)
        self.assertNotEqual(self.comp.focused, haupt)

    def test_neues_hauptfenster(self):
        """Startfenster geht, das Dokument bleibt: Das weitere Fenster wird die Kachel."""
        a = self.programm()
        start = self.fenster(a)
        dokument = self.fenster(a)
        self.core.on_window_close(start)
        t = self.core.tiles[a]
        self.assertEqual(t.win, dokument)
        self.assertNotIn(dokument, self.core.dialoge)
        self.assertEqual(self.comp.shown[dokument], (0, 0, 640, 748))
        self.assertEqual(self.comp.focused, dokument)

    def test_ohne_fenster_wird_das_naechste_die_kachel(self):
        a = self.programm()
        start = self.fenster(a)
        self.core.on_window_close(start)
        self.assertIsNone(self.core.tiles[a].win)
        neu = self.fenster(a)
        self.assertEqual(self.core.tiles[a].win, neu)
        self.assertEqual(self.core.dialoge, {})

    def test_dateidialog_wird_nie_die_kachel(self):
        self.core.ist_dialog = lambda pid: pid == 4242
        a = self.programm()
        haupt = self.fenster(a)
        self.core.on_window_new(900, 4242)                      # Dateidialog (Portal, S3)
        self.assertFalse(self.core.dialoge[900].eigen)
        self.core.on_window_close(haupt)
        self.assertIsNone(self.core.tiles[a].win)
        self.assertIn(900, self.core.dialoge)


    def test_ende_fasst_seine_fenster_nicht_mehr_an(self):
        """Das Programm endet samt seiner Fenster; Sway kennt sie dann nicht mehr ("No matching node", 9.12. in der
        VM: Der Kern brach beim Aufräumen ab). Der Dateidialog des Portals läuft weiter und geht mit der Kachel."""
        self.core.ist_dialog = lambda pid: pid == 4242
        b = self.open("https://b.example/")
        a = self.programm()
        haupt = self.fenster(a)
        zweit = self.fenster(a)
        self.core.on_window_new(900, 4242)
        self.assertEqual(self.core.dialoge[900].kachel, a)
        weg = {haupt, zweit}
        for name in ("show", "hide", "focus", "close"):
            def nur_lebende(win, *args, _echt=getattr(self.comp, name), **kw):
                if win in weg:
                    raise RuntimeError("No matching node: %s" % win)
                return _echt(win, *args, **kw)
            setattr(self.comp, name, nur_lebende)
        self.ende(a)
        self.assertNotIn(a, self.core.tiles)
        self.assertEqual(self.core.dialoge, {})
        self.assertIn(900, self.comp.closed)
        self.assertEqual(self.core.focused_tile, b)
        self.assertEqual(self.comp.focused, self.core.tiles[b].win)


class Schliessen(ProgrammBasis):
    def setUp(self):
        super().setUp()
        self.timer = []
        patcher = mock.patch.object(C.threading, "Timer", self._timer)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _timer(self, sekunden, fn, args=()):
        test = self

        class T:
            daemon = False

            def start(self):
                test.timer.append((sekunden, fn, args))
        return T()

    def nachsehen(self):
        sekunden, fn, args = self.timer.pop(0)
        self.assertEqual(sekunden, C.PROGRAMM_SCHLIESSEN_S)
        fn(*args)

    def test_hoeflich_dann_endet_es(self):
        a = self.programm()
        haupt = self.fenster(a)
        self.core.close_tile(a)
        self.assertIn(haupt, self.comp.closed)                  # Bitte über den Compositor
        self.assertIn(a, self.core.tiles)                       # die Kachel bleibt, bis es endet
        self.assertFalse(self.progs[0].stopping)
        self.core.on_window_close(haupt)
        self.ende(a)
        self.assertNotIn(a, self.core.tiles)
        self.nachsehen()                                        # danach: nichts mehr zu tun
        self.assertFalse(self.progs[0].stopping)

    def test_fragt_nach_dann_bleibt_die_kachel(self):
        a = self.programm()
        haupt = self.fenster(a)
        self.core.close_tile(a)
        frage = self.fenster(a)                                  # „Änderungen speichern?“
        self.assertEqual(self.comp.shown[frage], (0, 380, 640, 368))
        self.nachsehen()
        t = self.core.tiles[a]
        self.assertIsNone(t.schliesst)
        self.assertFalse(self.progs[0].stopping)
        self.core.on_window_close(frage)                         # „Abbrechen“: alles wie vorher
        self.assertEqual(self.comp.shown[haupt], (0, 0, 640, 748))

    def test_fragt_nach_dann_bittet_ein_zweiter_druck_wieder(self):
        """Fragt das Programm nach, beendet ein schneller zweiter Druck es nicht: Er bittet wieder (9.12.)."""
        a = self.programm()
        haupt = self.fenster(a)
        self.core.close_tile(a)
        frage = self.fenster(a)                                  # „Änderungen speichern?“
        self.assertIsNone(self.core.tiles[a].schliesst)
        self.core.close_tile(a)
        self.assertFalse(self.progs[0].stopping)
        self.assertEqual(self.comp.closed.count(haupt), 2)
        self.assertIn(frage, self.comp.closed)
        self.assertIn(a, self.core.tiles)

    def test_ohne_fenster_beendet(self):
        a = self.programm()
        haupt = self.fenster(a)
        self.core.close_tile(a)
        self.core.on_window_close(haupt)                         # Fenster zu, Prozess hängt
        self.nachsehen()
        self.assertTrue(self.progs[0].stopping)
        self.assertEqual(self.progs[0].polite, 0.0)
        self.assertNotIn(a, self.core.tiles)

    def test_zweimal_schliessen_sofort(self):
        a = self.programm()
        self.fenster(a)
        self.core.close_tile(a)
        self.core.close_tile(a)
        self.assertTrue(self.progs[0].stopping)
        self.assertNotIn(a, self.core.tiles)

    def test_eigene_fenster_bekommen_die_bitte_dateidialoge_nicht(self):
        self.core.ist_dialog = lambda pid: pid == 4242
        a = self.programm()
        haupt = self.fenster(a)
        zweit = self.fenster(a)
        self.core.on_window_new(900, 4242)
        self.core.close_tile(a)
        self.assertIn(haupt, self.comp.closed)
        self.assertIn(zweit, self.comp.closed)
        self.assertNotIn(900, self.comp.closed)


class Schutz(ProgrammBasis):
    def test_suche_ersetzt_kein_programm(self):
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()
        a = self.programm()
        self.fenster(a)
        self.core.open_search()
        r = self.core.open_tile("https://b.example/")
        self.assertNotIn("ersetzt", r)
        self.assertIn(a, self.core.tiles)
        self.assertNotEqual(r["slot"], self.core._eff(self.core.tiles[a]))

    def test_skalierung_startet_kein_programm_neu(self):
        a = self.programm()
        self.fenster(a)
        b = self.open("https://b.example/")
        with self.core.lock:
            self.core._alles_neu_starten()
        self.assertFalse(self.progs[0].stopping)
        self.assertTrue(self.core.tiles[b].neustart)
        self.assertFalse(self.core.tiles[a].neustart)


class Sitzung(unittest.TestCase):
    """Die Sitzung lässt flatpak run arbeiten (3i S4): /tmp und /run/user beschreibbar, beide nicht ausführbar."""

    def test_units(self):
        basis = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "systemd")
        for name in ("onehumanity-os-session.service", "onehumanity-os-headless.service"):
            with open(os.path.join(basis, name)) as f:
                zeilen = [z for z in f.read().splitlines() if not z.startswith("#")]

            def werte(schluessel):
                return [w for z in zeilen if z.startswith(schluessel + "=") for w in z.split("=", 1)[1].split()]
            self.assertIn("-/run/user", werte("ReadWritePaths"), name)
            # ProtectHome=read-only machte /run/user trotz ReadWritePaths nur lesbar (VM, 9.12.)
            self.assertEqual(werte("ProtectHome"), [], name)
            self.assertEqual(werte("ReadOnlyPaths"), ["/home", "-/root", "/var/tmp"], name)
            self.assertEqual(werte("ProtectSystem"), ["strict"], name)
            self.assertEqual(werte("PrivateTmp"), ["yes"], name)
            noexec = werte("NoExecPaths")
            for pfad in ("/home", "/tmp", "/var/tmp", "/dev/shm", "-/run/user"):
                self.assertIn(pfad, noexec, (name, pfad))


if __name__ == "__main__":
    unittest.main()


class Arbeitsraum(ProgrammBasis):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.ws = Workspaces(self.core, os.path.join(self.tmp, "ws"))

    def laden(self, tiles, layout="halves"):
        ws = {"version": 1, "outputs": [{"name": "OUT-1", "layout": layout, "tiles": tiles}]}
        return self.ws.load(json.loads(json.dumps(ws)))

    def test_export(self):
        self.open("https://a.example/")
        self.programm()
        self.assertEqual(self.ws.export()["outputs"][0]["tiles"], [{"url": "https://a.example/", "slot": 0},
                                                                    {"programm": K, "slot": 1}])

    def test_laden_startet_programme(self):
        r = self.laden([{"programm": K, "slot": 0}, {"url": "https://a.example/", "slot": 1},
                        {"programm": K, "slot": 2}, {"programm": "org.example.Fehlt", "slot": 3}])
        self.assertEqual(r["tiles"], 2)                 # doppelt nur einmal, fehlendes weggelassen
        self.assertEqual(sorted((t.art, t.programm) for t in self.core.tiles.values()),
                         [(C.PROGRAMM, K), ("web", None)])
        self.assertEqual(self.programme.starts, [K, "org.example.Fehlt"])   # vor dem Lock geprüft, je einmal
        self.assertEqual(self.progs[0].start_info["kommando"], "mpv")

    def test_offene_programme_bleiben(self):
        a = self.programm()
        haupt = self.fenster(a)
        b = self.programm("org.example.Leer")
        w = self.open("https://w.example/")
        self.programme.starts.clear()
        self.laden([{"url": "https://a.example/", "slot": 0}, {"programm": K, "slot": 1}])
        self.assertNotIn(w, self.core.tiles)                          # Web-Kachel ersetzt
        self.assertFalse(self.progs[0].stopping)
        self.assertFalse(self.progs[1].stopping)
        self.assertEqual(self.programme.starts, [])                   # schon offen: nicht neu gestartet
        reihe = [t.id for t in self.core._reihe("OUT-1")]
        self.assertEqual(reihe[1:], [a, b])                            # an seinem Platz, das andere dahinter
        self.assertNotIn(haupt, self.comp.closed)

    def test_option_aus(self):
        self.programme.an = False
        r = self.laden([{"programm": K, "slot": 0}, {"url": "https://a.example/", "slot": 1}])
        self.assertEqual(r["tiles"], 1)
        self.assertEqual(self.progs, [])


class Befehle(ProgrammBasis):
    """programm.oeffnen geht an den Kern; Entfernen und Ausschalten erst, wenn das Programm zu ist."""

    def setUp(self):
        super().setUp()
        self.dienst = []

        class Dienst:
            def entfernen(_, kennung):
                self.dienst.append(("entfernen", kennung))
                return {"gestartet": True}

            def ausschalten(_, auch):
                self.dienst.append(("ausschalten", auch))
                return {"gestartet": True}
        self.reg = commands.build(self.core, None, None, programme=Dienst())

    def test_oeffnen(self):
        r = self.reg.call("programm.oeffnen", {"kennung": K})["ergebnis"]
        self.assertEqual(self.core.tiles[r["id"]].programm, K)

    def test_favorit(self):
        from onehumanity_os.favorites import Favorites
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        favs = Favorites(tmp)
        reg = commands.build(self.core, None, favs, programme=None)
        a = self.programm()
        r = reg.call("favorit.umschalten")["ergebnis"]
        self.assertEqual(r["favorit"], {"typ": "programm", "kennung": K, "titel": "mpv-Medienwiedergabe"})
        b = self.open("https://b.example/")
        self.assertEqual(self.core.focused_tile, b)
        r = reg.call("favorit.oeffnen", {"nummer": 1})["ergebnis"]
        self.assertEqual((r["kachel"]["id"], self.core.focused_tile), (a, a))     # offen: nach vorn

    def test_offen_nicht_entfernen(self):
        a = self.programm()
        for name, args in (("programm.entfernen", {"kennung": K}), ("programme.ausschalten", {"auch_programme": "ja"})):
            with self.assertRaises(ApiError) as e:
                self.reg.call(name, args)
            self.assertEqual((e.exception.status, e.exception.code), (409, "program_open"))
        self.reg.call("programm.entfernen", {"kennung": "org.example.Leer"})    # ein anderes: geht
        self.assertEqual(self.dienst, [("entfernen", "org.example.Leer")])
        self.core._kachel_schliessen(self.core.tiles[a], sofort=True)
        self.reg.call("programme.ausschalten", {"auch_programme": "nein"})
        self.assertEqual(self.dienst[-1], ("ausschalten", False))


class Suche(unittest.TestCase):
    """suche.vorschlaege: installierte Programme (nur mit Text), offene Programm-Kacheln, Programm-Favoriten."""

    def test_programme(self):
        from onehumanity_os import suche
        quellen = {"programme": [{"kennung": K, "titel": "mpv-Medienwiedergabe"}],
                   "kacheln": [{"id": "t1", "url": "programm:org.example.Leer", "art": "programm",
                                "programm": "org.example.Leer", "titel": "Leer"}],
                   "favoriten": [{"nummer": 1, "typ": "programm", "kennung": K, "titel": "mpv"}]}
        v = suche.vorschlaege("mpv", quellen)
        self.assertIn({"art": "programm", "titel": "mpv-Medienwiedergabe", "detail": "Programm · " + K,
                       "befehl": "programm.oeffnen", "args": {"kennung": K}}, v)
        self.assertIn({"art": "favorit", "titel": "mpv", "detail": "Favorit · Programm", "befehl": "favorit.oeffnen",
                       "args": {"nummer": 1}}, v)
        self.assertEqual([x["args"] for x in suche.vorschlaege("leer", quellen) if x["art"] == "kachel"],
                         [{"id": "t1"}])
        self.assertNotIn("programm", [x["art"] for x in suche.vorschlaege("", quellen)])   # Raster: nur Apps
        self.assertIn("Favorit entfernen: mpv", [x["titel"] for x in suche.vorschlaege("entfernen mpv", quellen)])
        self.assertIn("programm.oeffnen", suche.BEFEHLE)


class Favoriten(unittest.TestCase):
    def setUp(self):
        from onehumanity_os.favorites import Favorites
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.f = Favorites(self.tmp)

    def test_stern_bei_einem_programm(self):
        r = self.f.toggle_programm(K, "mpv\u202e")
        self.assertEqual(r["favorit"], {"typ": "programm", "kennung": K, "titel": "mpv"})
        self.assertEqual(self.f.add_programm(K)["neu"], False)
        self.assertEqual(self.f.toggle_programm(K)["entfernt"], 1)
        self.assertEqual(self.f.list(), [])
        with self.assertRaises(ApiError):
            self.f.add_programm("../x")

    def test_datei(self):
        from onehumanity_os import favorites
        ok = {"version": 1, "favoriten": [{"typ": "programm", "kennung": K}]}
        self.assertEqual(favorites.validate(ok)["favoriten"], [{"typ": "programm", "kennung": K}])
        for f in ({"typ": "programm", "kennung": "mpv"}, {"typ": "programm", "kennung": K, "url": "https://a.b/"},
                  {"typ": "programm"}):
            with self.assertRaises(schema.SchemaError, msg=f):
                favorites.validate({"version": 1, "favoriten": [f]})


class Schema(unittest.TestCase):
    def test_programm(self):
        ws = schema.validate({"version": 1, "outputs": [{"name": "A", "layout": "halves",
                                                          "tiles": [{"programm": K, "slot": 0}]}]})
        self.assertEqual(ws["outputs"][0]["tiles"], [{"programm": K, "slot": 0}])
        for t in ({"programm": "../x", "slot": 0}, {"programm": "mpv", "slot": 0}, {"programm": 3, "slot": 0},
                  {"programm": K, "slot": 0, "url": "https://a.example/"}, {"programm": K}):
            with self.assertRaises(schema.SchemaError, msg=t):
                schema.validate({"version": 1, "outputs": [{"name": "A", "layout": "halves", "tiles": [t]}]})


# --- programmkachel.py: der Prozess --------------------------------------------------------------------------------

START = {"kennung": K, "kommando": "mpv", "args": ["--player-operation-mode=pseudo-gui", "--"]}
GRENZEN = PK.grenzen(4, 8 * 1024 ** 3)                  # S5: Pi 5 mit 8 GB


class Befehl(unittest.TestCase):
    def test_fest(self):
        self.assertEqual(PK.befehl(START), ["/usr/bin/flatpak", "run", "--command=mpv", K,
                                            "--player-operation-mode=pseudo-gui", "--"])
        self.assertEqual(PK.befehl({"kennung": K}), ["/usr/bin/flatpak", "run", K])

    def test_ungueltige_kennung(self):
        for k in ("--filesystem=host", "../x", "", "io.mpv.Mpv; rm"):
            with self.assertRaises(ValueError):
                PK.befehl({"kennung": k})


class Umgebung(unittest.TestCase):
    def test_umgebung(self):
        env = PK.umgebung(1001, "/home/one", "/run/onehumanity-os/wayland-1", "en")
        self.assertEqual(env, {"PATH": "/usr/bin:/bin", "HOME": "/home/one", "LANG": "en_US.UTF-8",
                               "XDG_RUNTIME_DIR": "/run/user/1001", "XDG_SESSION_TYPE": "wayland",
                               "WAYLAND_DISPLAY": "/run/onehumanity-os/wayland-1",
                               "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/onehumanity-os-portale/bus",
                               "FLATPAK_USER_DIR": PK.FLATPAK_NUTZER})
        self.assertEqual(PK.umgebung(1001, "/home/one", "/run/onehumanity-os/wayland-1", "xx")["LANG"],
                         "de_DE.UTF-8")

    def test_nur_ein_socket_der_sitzung(self):
        for w in ("wayland-1", "/run/x/../wayland-1", "/run/x/wayland-1/", "/run/onehumanity-os/x11", None, ""):
            with self.assertRaises(ValueError):
                PK.umgebung(1001, "/home/one", w)

    def test_keine_nutzer_installation(self):
        """Overrides der Nutzer-Installation gelten zusätzlich; der Ordner liegt, wo die Sitzung nicht schreiben kann
        (ProtectSystem=strict) und root ihn nie anlegt."""
        self.assertTrue(PK.FLATPAK_NUTZER.startswith("/var/lib/onehumanity-os/programme/"))


class CgroupVon(unittest.TestCase):
    def setUp(self):
        self.proc = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.proc)

    def pid(self, pid, inhalt):
        os.makedirs(os.path.join(self.proc, str(pid)))
        with open(os.path.join(self.proc, str(pid), "cgroup"), "w") as f:
            f.write(inhalt)

    def test_v2(self):
        self.pid(7, "0::/system.slice/onehumanity-os-session.service/web/tile-3.12/app\n")
        self.assertEqual(PK.cgroup_von(7, self.proc),
                         "/sys/fs/cgroup/system.slice/onehumanity-os-session.service/web/tile-3.12/app")
        self.assertIsNone(PK.cgroup_von(8, self.proc))
        self.assertIsNone(PK.cgroup_von("x", self.proc))

    def test_besitzt(self):
        web = "/sys/fs/cgroup/system.slice/onehumanity-os-session.service/web"
        self.pid(7, "0::/system.slice/onehumanity-os-session.service/web/tile-3.12\n")
        self.pid(8, "0::/system.slice/onehumanity-os-session.service/web/tile-3.12/unter\n")
        self.pid(9, "0::/system.slice/onehumanity-os-session.service/web/tile-3.123\n")
        self.pid(10, "0::/system.slice/onehumanity-os-session.service/kern\n")
        p = PK.ProgrammProzess("tile-3", START, web, None, lambda: "/run/onehumanity-os/wayland-1", self.proc,
                               GRENZEN, proc_root=self.proc)
        self.assertFalse(p.besitzt(7))                       # vor dem Start: keine cgroup
        p.gruppe = mock.Mock(pfad=web + "/tile-3.12")
        self.assertEqual([p.besitzt(x) for x in (7, 8, 9, 10, 11)], [True, True, False, False, False])


class Prozess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.web = os.path.join(self.tmp, "web")
        os.mkdir(self.web)
        self.ende = threading.Event()
        self.p = PK.ProgrammProzess("tile-3", START, self.web, lambda p: self.ende.set(),
                                    lambda: "/run/onehumanity-os/wayland-1", os.path.join(self.tmp, "logs"),
                                    GRENZEN, uid=1001, home="/home/one", sprache="de")
        # S5: Grenzen setzen schriebe hier Dateien in die cgroup (im Kernel keine): dann ginge sie nicht mehr weg
        self.gesetzt = []
        patcher = mock.patch.object(PK.KachelGruppe, "grenzen_setzen",
                                    lambda g, grenzen: self.gesetzt.append((g.pfad, list(grenzen))))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_start_ueber_das_trampolin(self):
        laeuft = threading.Event()
        aufruf = {}

        class Popen:
            pid = 4711
            returncode = None

            def __init__(self, args, **kw):
                aufruf.update(args=args, **kw)

            def wait(self):
                laeuft.wait(5)
                self.returncode = 0
                return 0
        with mock.patch.object(PK.subprocess, "Popen", Popen):
            self.p.start()
        args = aufruf["args"]
        self.assertEqual(args[1:5], ["-E", "-s", "-B", PK.CGEXEC])
        self.assertTrue(args[5].startswith(os.path.join(self.web, "tile-3.")))
        self.assertTrue(os.path.isdir(args[5]))                 # cgroup vor dem Start angelegt
        self.assertEqual(args[6:], PK.befehl(START))
        self.assertNotIn("shell", aufruf)
        self.assertEqual((aufruf["env"]["XDG_RUNTIME_DIR"], aufruf["cwd"], aufruf["start_new_session"]),
                         ("/run/user/1001", "/home/one", True))
        self.assertEqual(self.p.pid, 4711)
        laeuft.set()
        self.assertTrue(self.ende.wait(5))                      # Ende gemeldet, cgroup weg
        self.assertFalse(os.path.exists(args[5]))
        self.assertTrue(self.p.warten(0))

    def test_fehlstart_raeumt_die_cgroup_weg(self):
        with mock.patch.object(PK.subprocess, "Popen", side_effect=OSError("kaputt")):
            with self.assertRaises(OSError):
                self.p.start()
        self.assertEqual(os.listdir(self.web), [])

    def test_beenden(self):
        self.p.proc = mock.Mock()
        self.p.gruppe = mock.Mock(gefroren=True, gedrosselt=False, **{"pids.return_value": [5, 6]})
        with mock.patch.object(PK.os, "kill") as kill:
            self.p._beenden(0.0, 0.0)
        self.p.gruppe.einfrieren.assert_called_once_with(False)
        self.assertEqual(kill.call_args_list, [mock.call(5, signal.SIGTERM), mock.call(6, signal.SIGTERM)])
        self.p.gruppe.toeten.assert_called_once_with()

    def test_beenden_wenn_es_endet(self):
        self.p.proc = mock.Mock()
        self.p.gruppe = mock.Mock(gefroren=False, gedrosselt=False)
        self.p._ende.set()
        with mock.patch.object(PK.os, "kill") as kill:
            self.p._beenden(0.0, 0.0)
        kill.assert_not_called()
        self.p.gruppe.toeten.assert_not_called()
