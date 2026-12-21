"""3i S5: Grenzen und Einfrieren der Desktop-Programme.

- programmkachel.grenzen (rein): Speicher, CPU und Prozesse je Programm, aus Kernen und Arbeitsspeicher des Geräts
- ProgrammProzess: Grenzen vor dem Start (sonst kein Start), Auftauen beim Beenden, Grenzen im Journal beim Ende
- Kern: Programme frieren ein und werden gedrosselt wie Web-Kacheln; wer gebeten wird zu schließen, wird aufgetaut und
  bleibt bis zur Antwort ausgelassen; scheitert der Start, bleibt keine Kachel ohne Prozess
"""
import json
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from onehumanity_os import core as C
from onehumanity_os import programmkachel as PK
from onehumanity_os.core import ApiError
from onehumanity_os.einfrieren import Einfrierer
from onehumanity_os.workspace import Workspaces
from tests.unit.test_einfrieren import FalscheGruppe
from tests.unit.test_programmkachel import GRENZEN, START, K, ProgrammBasis

MIB = PK.MIB
GIB = 1024 * MIB


class Grenzen(unittest.TestCase):
    def test_pi5(self):
        self.assertEqual(PK.grenzen(4, 8 * GIB), [("memory.max", str(2048 * MIB)), ("memory.swap.max", "0"),
                                                  ("pids.max", "512"), ("cpu.max", "300000 100000")])
        self.assertEqual(GRENZEN, PK.grenzen(4, 8 * GIB))

    def test_kein_memory_high(self):
        # VM 9.12.: Ohne Swap bremst memory.high ein wachsendes Programm, bis es steht, statt es zu beenden
        self.assertNotIn("memory.high", dict(PK.grenzen(4, 8 * GIB)))

    def test_keine_auslagerung(self):
        # PLAN.md 3o: Mit zram lagerte ein Programm an memory.max sonst aus, statt zu enden
        for speicher in (GIB, 4006884 * 1024, 8 * GIB, 64 * GIB):
            self.assertEqual(dict(PK.grenzen(4, speicher))["memory.swap.max"], "0", speicher)

    def test_hoechstens_der_halbe_speicher(self):
        # die VM: 4 Kerne, MemTotal 4006884 kB -> 1956 MiB
        self.assertEqual(dict(PK.grenzen(4, 4006884 * 1024))["memory.max"], str(1956 * MIB))
        self.assertEqual(dict(PK.grenzen(4, GIB))["memory.max"], str(512 * MIB))
        self.assertEqual(dict(PK.grenzen(4, 64 * GIB))["memory.max"], str(2048 * MIB))   # nie mehr als 2 GiB

    def test_ein_kern_bleibt_frei(self):
        for kerne, quote in ((1, 100000), (2, 100000), (3, 200000), (4, 300000), (8, 700000)):
            self.assertEqual(dict(PK.grenzen(kerne, 8 * GIB))["cpu.max"], "%d 100000" % quote, kerne)

    def test_ganze_mib(self):
        for speicher in (1000 * MIB + 12345, 3 * GIB + 7, 4006884 * 1024, 2 * MIB):
            hart = int(dict(PK.grenzen(4, speicher))["memory.max"])
            self.assertEqual(hart % MIB, 0, speicher)
            self.assertGreater(hart, 0)

    def test_unsinn(self):
        for kerne, speicher in ((0, 8 * GIB), (-1, GIB), (4, 0), (4, MIB), (4, -GIB)):
            with self.assertRaises(ValueError, msg=(kerne, speicher)):
                PK.grenzen(kerne, speicher)
        with self.assertRaises((TypeError, ValueError)):
            PK.grenzen("x", GIB)
        with self.assertRaises((TypeError, ValueError)):
            PK.grenzen(4, None)

    def test_geraet(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        meminfo = os.path.join(tmp, "meminfo")
        with open(meminfo, "w") as f:
            f.write("MemTotal:        8388608 kB\nMemFree:         1234 kB\n")
        kerne, speicher = PK.geraet(meminfo)
        self.assertGreaterEqual(kerne, 1)
        self.assertEqual(speicher, 8 * GIB)
        with open(meminfo, "w") as f:
            f.write("MemFree:         1234 kB\nMemTotal: viel\n")
        with self.assertRaises(ValueError):
            PK.geraet(meminfo)
        with self.assertRaises(OSError):
            PK.geraet(os.path.join(tmp, "fehlt"))

    def test_an_grenzen(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        self.assertEqual(PK.an_grenzen(tmp), {})                    # Dateien fehlen (Kachel schon weg)
        with open(os.path.join(tmp, "memory.events"), "w") as f:
            f.write("low 0\nhigh 7\nmax 2\noom 1\noom_kill 1\noom_group_kill 0\n")
        with open(os.path.join(tmp, "pids.events"), "w") as f:
            f.write("max 3\n")
        self.assertEqual(PK.an_grenzen(tmp), {"speicher": 1, "prozesse": 3})
        with open(os.path.join(tmp, "pids.events"), "w") as f:
            f.write("max x\n")
        self.assertNotIn("prozesse", PK.an_grenzen(tmp))


class Prozess(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.web = os.path.join(self.tmp, "web")
        os.mkdir(self.web)
        self.ende = threading.Event()
        self.p = self.prozess(GRENZEN)

    def prozess(self, grenzen):
        return PK.ProgrammProzess("tile-3", START, self.web, lambda p: self.ende.set(),
                                  lambda: "/run/onehumanity-os/wayland-1", os.path.join(self.tmp, "logs"), grenzen,
                                  uid=1001, home="/home/one")

    def test_ohne_grenzen_kein_programm(self):
        for g in (None, []):
            with self.assertRaises(ValueError):
                self.prozess(g)

    def test_grenzen_vor_dem_start(self):
        ablauf = []
        laeuft = threading.Event()

        class Popen:
            pid = 4711
            returncode = None

            def __init__(self, args, **kw):
                ablauf.append(("start", args[5]))

            def wait(self):
                laeuft.wait(5)
                return 0
        with mock.patch.object(PK.KachelGruppe, "grenzen_setzen",
                               lambda g, grenzen: ablauf.append(("grenzen", g.pfad, list(grenzen)))), \
                mock.patch.object(PK.subprocess, "Popen", Popen):
            self.p.start()
            laeuft.set()
            self.assertTrue(self.ende.wait(5))
        pfad = ablauf[0][1]
        self.assertEqual(ablauf, [("grenzen", pfad, GRENZEN), ("start", pfad)])    # in die cgroup des Starts

    def test_grenzen_scheitern_kein_start(self):
        with mock.patch.object(PK.KachelGruppe, "grenzen_setzen", side_effect=PermissionError(13, "kein Regler")), \
                mock.patch.object(PK.subprocess, "Popen") as popen:
            with self.assertRaises(OSError):
                self.p.start()
        popen.assert_not_called()
        self.assertEqual(os.listdir(self.web), [])                  # cgroup wieder weg
        self.assertIsNone(self.p.pid)

    def test_grenzen_in_der_echten_gruppe(self):
        # Ohne Kernel: KachelGruppe schreibt die Dateien; das Drosseln endet bei der Grenze des Programms
        g = PK.KachelGruppe(self.web, "tile-3")
        os.mkdir(g.pfad)
        g.grenzen_setzen(GRENZEN)
        for datei, wert in GRENZEN:
            with open(os.path.join(g.pfad, datei)) as f:
                self.assertEqual(f.read(), wert)
        g.drosseln(True)
        g.drosseln(False)
        with open(os.path.join(g.pfad, "cpu.max")) as f:
            self.assertEqual(f.read(), "300000 100000")

    def test_stop_taut_sofort_auf(self):
        ereignisse = []
        self.p.proc = mock.Mock(pid=4711)
        self.p.gruppe = FalscheGruppe(ereignisse, "tile-3.1")
        self.p.gruppe.gefroren = self.p.gruppe.gedrosselt = True
        with mock.patch.object(self.p, "_alle") as alle:
            self.p.stop(polite=5.0)
            # noch im Aufruf: die Bitte des Kerns (schon unterwegs) und später SIGTERM kommen an
            self.assertEqual(ereignisse, [("auftauen", "/cg/web/tile-3.1"), ("entdrosseln", "/cg/web/tile-3.1")])
            self.p._ende.set()                                      # es endet selbst: kein SIGTERM
        alle.assert_not_called()

    def test_vor_sigterm_noch_einmal(self):
        # Der Takt hat in der Wartezeit noch eingefroren (lief gerade): vor SIGTERM wieder auftauen
        ereignisse = []
        self.p.proc = mock.Mock(pid=4711)
        self.p.gruppe = FalscheGruppe(ereignisse, "tile-3.1")
        self.p.gruppe.gefroren = True
        self.p.gruppe.pids = lambda: []
        self.p.gruppe.toeten = lambda: ereignisse.append(("toeten", None))
        self.p._beenden(0.0, 0.0)
        self.assertEqual(ereignisse, [("auftauen", "/cg/web/tile-3.1"), ("toeten", None)])

    def test_ende_meldet_grenzen(self):
        pfad = os.path.join(self.web, "tile-3.1")
        os.mkdir(pfad)
        self.p.gruppe = mock.Mock(pfad=pfad)
        with open(os.path.join(pfad, "memory.events"), "w") as f:
            f.write("low 0\nhigh 40\nmax 3\noom 1\noom_kill 1\noom_group_kill 0\n")
        with open(os.path.join(pfad, "pids.events"), "w") as f:
            f.write("max 2\n")
        with self.assertLogs("onehumanity_os.programmkachel", "WARNING") as logs:
            self.p._grenzen_melden()
        self.assertEqual(len(logs.output), 2)
        self.assertIn("an der Speichergrenze (memory.max %d): der Kernel beendete 1 Prozess(e)" % (2048 * MIB),
                      logs.output[0])
        self.assertIn("an der Prozessgrenze (pids.max 512): 2-mal", logs.output[1])

    def test_ende_ohne_grenzen_still(self):
        pfad = os.path.join(self.web, "tile-3.1")
        os.mkdir(pfad)
        with open(os.path.join(pfad, "memory.events"), "w") as f:
            f.write("low 0\nhigh 0\nmax 4\noom 0\noom_kill 0\n")      # an max, aber Cache zurückgeholt
        self.p.gruppe = mock.Mock(pfad=pfad)
        with mock.patch.object(PK, "log") as log:
            self.p._grenzen_melden()
        self.assertEqual(log.mock_calls, [])

    def test_reap_meldet_vor_dem_entfernen(self):
        ablauf = []
        self.p.proc = mock.Mock(**{"wait.return_value": 0})
        self.p.gruppe = mock.Mock(pfad="/cg/web/tile-3.1")
        self.p.gruppe.leer_warten.side_effect = lambda t: ablauf.append(("leer_warten", t))
        self.p.gruppe.entfernen.side_effect = lambda warten: ablauf.append(("entfernen", warten))
        with mock.patch.object(PK, "an_grenzen", lambda pfad: ablauf.append(("melden", pfad)) or {}):
            self.p._reap()
        self.assertEqual(ablauf, [("leer_warten", 3.0), ("melden", "/cg/web/tile-3.1"), ("entfernen", 0.0)])
        self.assertTrue(self.ende.is_set())


class KernBasis(ProgrammBasis):
    def setUp(self):
        super().setUp()
        self.ereignisse = []
        alt_programm, alt_process = self.core.make_programm, self.core.make_process

        def make_programm(key, start, on_exit):
            p = alt_programm(key, start, on_exit)
            p.gruppe = FalscheGruppe(self.ereignisse, key)
            return p

        def make_process(key, url, bg, on_exit, on_url=None, app=None, **kw):
            p = alt_process(key, url, bg, on_exit, on_url)
            p.gruppe = FalscheGruppe(self.ereignisse, key) if key.startswith("tile-") else None
            return p
        self.core.make_programm = make_programm
        self.core.make_process = make_process
        alt_show = self.comp.show

        def show(win, rect, frame=False, unsichtbar=False):
            self.ereignisse.append(("zeigen", win))
            alt_show(win, rect, frame, unsichtbar)
        self.comp.show = show
        alt_close = self.comp.close

        def close(win):
            self.ereignisse.append(("bitte", win))
            alt_close(win)
        self.comp.close = close
        self.timer = []
        patcher = mock.patch.object(C.threading, "Timer", self._timer)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.takt = Einfrierer(self.core, lambda: True, wartezeit=0.0, medien=lambda gruppen: [], drosseln=True,
                               ladefrist=0.0)

    def _timer(self, sekunden, fn, args=()):
        test = self

        class T:                                    # Timer des Kerns: nur merken (der Test ruft sie selbst)
            daemon = False

            def start(self):
                test.timer.append((sekunden, fn, args))

            def cancel(self):
                pass
        return T()

    def kandidaten(self):
        return dict((k[0], k[2:]) for k in self.core.einfrier_kandidaten())

    def gruppe(self, tid):
        return self.core.tiles[tid].proc.gruppe

    def programm_hinten(self):
        """Programm mit Fenster auf Desktop 1, dahinter zwei Web-Kacheln: die zweite liegt auf Desktop 2 (sichtbar)."""
        a = self.programm()
        haupt = self.fenster(a)
        b = self.open("https://b.example/")
        with self.ohne_wachsen():
            c = self.open("https://c.example/")
        self.map_all()
        return a, haupt, b, c


class KernEinfrieren(KernBasis):
    def test_programme_sind_kandidaten(self):
        a = self.programm()
        self.fenster(a)
        self.assertEqual(self.kandidaten()[a], (True, None, True))    # sichtbar, nie versteckt, Fokus

    def test_unsichtbar_eingefroren_und_gedrosselt(self):
        a, haupt, b, c = self.programm_hinten()
        self.assertEqual(self.kandidaten()[a][0], False)
        del self.ereignisse[:]
        self.takt.takt()
        self.assertTrue(self.gruppe(a).gefroren)
        self.assertTrue(self.gruppe(a).gedrosselt)
        self.assertTrue(self.gruppe(b).gefroren)                    # wie die Web-Kachel daneben
        self.assertFalse(self.gruppe(c).gefroren or self.gruppe(c).gedrosselt)   # sichtbar, Fokus

    def test_sichtbar_aufgetaut_vor_dem_zeigen(self):
        a, haupt, b, c = self.programm_hinten()
        self.takt.takt()
        del self.ereignisse[:]
        self.core.focus_tile(a)
        pfad = self.gruppe(a).pfad
        self.assertLess(self.ereignisse.index(("auftauen", pfad)), self.ereignisse.index(("zeigen", haupt)))
        self.assertIn(("entdrosseln", pfad), self.ereignisse)       # Fokus: keine CPU-Grenze außer der eigenen
        self.assertFalse(self.gruppe(a).gefroren or self.gruppe(a).gedrosselt)

    def test_schliessen_taut_auf_und_der_takt_laesst_es_aus(self):
        a, haupt, b, c = self.programm_hinten()
        self.takt.takt()
        self.assertTrue(self.gruppe(a).gefroren)
        del self.ereignisse[:]
        self.core.close_tile(a)                                     # unsichtbar, eingefroren
        pfad = self.gruppe(a).pfad
        self.assertEqual(self.ereignisse[:3], [("auftauen", pfad), ("entdrosseln", pfad), ("bitte", haupt)])
        self.assertNotIn(a, self.kandidaten())
        self.takt.takt()                                            # unsichtbar seit langem, trotzdem nicht
        self.assertFalse(self.gruppe(a).gefroren or self.gruppe(a).gedrosselt)
        self.fenster(a)                                             # es fragt nach: wieder wie jede Kachel
        self.assertIn(a, self.kandidaten())                         # (und vorn: test_fragt_nach_dann_kommt_es_nach_vorn)

    def test_fragt_nach_dann_kommt_es_nach_vorn(self):
        # Über die Leiste geschlossen, während es verdeckt war: Seine Frage („Speichern?“) soll man sehen
        a, haupt, b, c = self.programm_hinten()
        self.takt.takt()
        self.core.close_tile(a)
        frage = self.fenster(a)
        self.assertEqual(self.core.focused_tile, a)
        self.assertEqual(self.kandidaten()[a], (True, self.core.tiles[a].zuletzt_sichtbar, True))   # vorn, Fokus
        self.assertIn(frage, self.comp.shown)                       # im Teilbereich der Kachel
        self.takt.takt()
        self.assertFalse(self.gruppe(a).gefroren or self.gruppe(a).gedrosselt)
        self.assertTrue(self.gruppe(c).gedrosselt)                  # die vorige Kachel hat den Fokus nicht mehr

    def test_fragt_nach_hinter_dem_vorhang_bleibt_es(self):
        a, haupt, b, c = self.programm_hinten()
        self.core.close_tile(a)
        self.core.gesperrt = True
        self.fenster(a)
        self.assertEqual(self.core.focused_tile, c)

    def test_ohne_fenster_beendet_der_kern_es(self):
        a, haupt, b, c = self.programm_hinten()
        self.takt.takt()
        self.core.close_tile(a)
        self.core.on_window_close(haupt)                            # Fenster zu, Prozess läuft noch
        sekunden, fn, args = [x for x in self.timer if x[0] == C.PROGRAMM_SCHLIESSEN_S][-1]
        fn(*args)
        self.assertTrue(self.progs[0].stopping)                     # ProgrammProzess.stop taut selbst auf
        self.assertNotIn(a, self.core.tiles)


class Fehlstart(KernBasis):
    def setUp(self):
        super().setUp()
        alt = self.core.make_programm
        self.fehler = None

        def make(key, start, on_exit):
            p = alt(key, start, on_exit)
            if self.fehler is not None:
                p.start = mock.Mock(side_effect=self.fehler)
            return p
        self.core.make_programm = make

    def test_keine_kachel_ohne_prozess(self):
        w = self.open("https://w.example/")
        self.fehler = PermissionError(13, "Grenzen nicht schreibbar")
        with self.assertLogs("onehumanity_os.core", "ERROR"):
            with self.assertRaises(ApiError) as e:
                self.programm()
        self.assertEqual((e.exception.status, e.exception.code), (503, "service_unavailable"))
        self.assertEqual(list(self.core.tiles), [w])
        self.assertEqual(self.core.focused_tile, w)
        self.fehler = None
        a = self.programm()                                         # später geht es wieder
        self.assertIn(a, self.core.tiles)

    def test_arbeitsraum_laesst_es_aus(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        ws = Workspaces(self.core, os.path.join(tmp, "ws"))
        self.fehler = PermissionError(13, "Grenzen nicht schreibbar")
        daten = {"version": 1, "outputs": [{"name": "OUT-1", "layout": "halves",
                                            "tiles": [{"programm": K, "slot": 0}, {"url": "https://a.example/",
                                                                                   "slot": 1}]}]}
        with self.assertLogs("onehumanity_os.core", "ERROR"):
            r = ws.load(json.loads(json.dumps(daten)))
        self.assertEqual(r["tiles"], 1)
        self.assertEqual([t.art for t in self.core.tiles.values()], ["web"])

    def test_andere_fehler_bleiben(self):
        self.fehler = RuntimeError("unerwartet")                    # nur Start-Fehler werden zu 503
        with self.assertRaises(RuntimeError):
            self.programm()


if __name__ == "__main__":
    unittest.main()
