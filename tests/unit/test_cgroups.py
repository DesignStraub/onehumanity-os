"""Stromsparen S2: Daemon in kern, eine cgroup je Web-Kachel (cgroups.py, tiles.py, cgexec.py)."""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from onehumanity_os import cgroups, netguard, tiles
from onehumanity_os.cgroups import KachelGruppe


def warte_bis(bedingung, timeout=3.0):
    ende = time.monotonic() + timeout
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.01)
    return bedingung()


def lesen(pfad):
    with open(pfad) as f:
        return f.read()


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dienst = os.path.join(self.tmp, "system.slice", "onehumanity-os-session.service")
        self.web = os.path.join(self.dienst, "web")
        os.makedirs(self.web)


class EinrichtenTest(Basis):
    def schreiben_merken(self, fehler=None):
        """Jedes Schreiben (im Kernel ein Befehl, keine Datei: die nächste Zeile überschreibt hier die vorige)."""
        geschrieben = []
        echt = cgroups._schreiben

        def schreiben(pfad, text):
            if fehler is not None and fehler(pfad, text):
                raise OSError(2, "Regler nicht verfügbar")
            geschrieben.append((os.path.relpath(pfad, self.dienst), text))
            echt(pfad, text)
        patcher = mock.patch.object(cgroups, "_schreiben", schreiben)
        patcher.start()
        self.addCleanup(patcher.stop)
        return geschrieben

    def test_umzug_dann_regler(self):
        geschrieben = self.schreiben_merken()
        erg = cgroups.einrichten(self.dienst, self.web, pid=4711)
        self.assertEqual(erg, {"kern": True, "regler": True, "grenzen": True})
        self.assertEqual(lesen(os.path.join(self.dienst, "kern", "cgroup.procs")), "4711")
        # erst umziehen, dann cpu (Drosseln), dann Speicher und Prozesse (Grenzen der Programme, 3i S5), je Zeile
        self.assertEqual(geschrieben, [("kern/cgroup.procs", "4711"),
                                       ("cgroup.subtree_control", "+cpu"), ("web/cgroup.subtree_control", "+cpu"),
                                       ("cgroup.subtree_control", "+memory +pids"),
                                       ("web/cgroup.subtree_control", "+memory +pids")])

    def test_ohne_speicher_und_prozesse(self):
        # Lehnt der Kernel memory oder pids ab: Drosseln geht, Programme nicht (__main__ bietet dann keine an)
        self.schreiben_merken(fehler=lambda pfad, text: "memory" in text)
        with self.assertLogs("onehumanity_os.cgroups", "WARNING") as logs:
            erg = cgroups.einrichten(self.dienst, self.web, pid=4711)
        self.assertEqual(erg, {"kern": True, "regler": True, "grenzen": False})
        self.assertIn("keine Desktop-Programme", logs.output[0])

    def test_eigener_prozess_und_kern_schon_da(self):
        os.mkdir(os.path.join(self.dienst, "kern"))
        self.assertTrue(cgroups.einrichten(self.dienst, self.web)["kern"])
        self.assertEqual(lesen(os.path.join(self.dienst, "kern", "cgroup.procs")), str(os.getpid()))

    def test_ohne_umzug_kein_regler(self):
        # Kein Umzug möglich (keine delegierte cgroup): kein Abbruch, aber auch keine Regler (cgroup v2 verbietet
        # Regler für Kinder, solange die cgroup eigene Prozesse hat)
        with self.assertLogs("onehumanity_os.cgroups", "WARNING"):
            erg = cgroups.einrichten(os.path.join(self.tmp, "gibt-es-nicht"), self.web)
        self.assertEqual(erg, {"kern": False, "regler": False, "grenzen": False})
        self.assertFalse(os.path.exists(os.path.join(self.web, "cgroup.subtree_control")))

    def test_regler_fehlt(self):
        with self.assertLogs("onehumanity_os.cgroups", "WARNING"):
            erg = cgroups.einrichten(self.dienst, os.path.join(self.dienst, "fehlt"))
        self.assertEqual(erg, {"kern": True, "regler": False, "grenzen": False})


class GruppeTest(Basis):
    def test_name_je_start_neu(self):
        a, b = KachelGruppe(self.web, "tile-t1"), KachelGruppe(self.web, "tile-t1")
        self.assertNotEqual(a.pfad, b.pfad)
        for g in (a, b):
            self.assertEqual(os.path.dirname(g.pfad), self.web)
            self.assertRegex(os.path.basename(g.pfad), r"^tile-t1\.[0-9]+$")
        self.assertRegex(os.path.basename(KachelGruppe(self.web, "tile-t2-3").pfad), r"^tile-t2-3\.[0-9]+$")

    def test_nur_kacheln(self):
        for key in ("shell", "sys-notizen-t1", "tile-", "tile-a/b", "tile-../x", "tile-a b", "cgroup.procs", ""):
            with self.assertRaises(ValueError, msg=key):
                KachelGruppe(self.web, key)

    def test_bevoelkert(self):
        g = KachelGruppe(self.web, "tile-t1")
        self.assertFalse(g.bevoelkert())                     # ohne cgroup
        os.mkdir(g.pfad)
        for inhalt, erwartet in (("populated 1\nfrozen 0\n", True), ("populated 0\nfrozen 0\n", False),
                                 ("frozen 0\n", True)):      # unbekannt: lieber bevölkert
            with open(os.path.join(g.pfad, "cgroup.events"), "w") as f:
                f.write(inhalt)
            self.assertEqual(g.bevoelkert(), erwartet, inhalt)

    def test_leer_entfernen(self):
        g = KachelGruppe(self.web, "tile-t1")
        g.anlegen()
        self.assertTrue(os.path.isdir(g.pfad))
        self.assertTrue(g.entfernen())
        self.assertFalse(os.path.exists(g.pfad))
        self.assertTrue(g.entfernen())                      # schon weg: auch gut

    def test_warten_bis_alle_weg(self):
        # Hauptprozess beendet, WebKit-Kinder leben noch kurz: erst danach löschen, ohne cgroup.kill
        g = KachelGruppe(self.web, "tile-t1")
        os.mkdir(g.pfad)
        ev = os.path.join(g.pfad, "cgroup.events")
        with open(ev, "w") as f:
            f.write("populated 1\n")

        def kinder_enden():
            time.sleep(0.2)
            os.unlink(ev)                                    # wie der Kern: leer, dann löschbar

        threading.Thread(target=kinder_enden).start()
        with mock.patch.object(KachelGruppe, "toeten") as toeten:
            self.assertTrue(g.entfernen(warten=2.0))
        toeten.assert_not_called()
        self.assertFalse(os.path.exists(g.pfad))

    def test_reste_toeten(self):
        g = KachelGruppe(self.web, "tile-t1")
        os.mkdir(g.pfad)
        ev = os.path.join(g.pfad, "cgroup.events")
        with open(ev, "w") as f:
            f.write("populated 1\n")
        with mock.patch.object(KachelGruppe, "toeten", side_effect=lambda: os.unlink(ev)) as toeten:
            self.assertTrue(g.entfernen(warten=0.1))
        toeten.assert_called_once_with()
        self.assertFalse(os.path.exists(g.pfad))

    def test_toeten_schreibt_kill(self):
        g = KachelGruppe(self.web, "tile-t1")
        os.mkdir(g.pfad)
        g.toeten()
        self.assertEqual(lesen(os.path.join(g.pfad, "cgroup.kill")), "1")
        os.unlink(os.path.join(g.pfad, "cgroup.kill"))
        os.rmdir(g.pfad)
        g.toeten()                                           # ohne cgroup: nichts zu tun

    def test_grenzen_setzen(self):
        # 3i S5: Grenzen eines Programms; nach dem Drosseln gilt wieder seine CPU-Grenze, nicht FREI
        g = KachelGruppe(self.web, "tile-t1")
        os.mkdir(g.pfad)
        self.addCleanup(shutil.rmtree, g.pfad, True)
        g.grenzen_setzen([("memory.max", "2147483648"), ("pids.max", "512"), ("cpu.max", "300000 100000")])
        self.assertEqual([lesen(os.path.join(g.pfad, d)) for d in ("memory.max", "pids.max", "cpu.max")],
                         ["2147483648", "512", "300000 100000"])
        self.assertTrue(g.drosseln(True))
        self.assertEqual(lesen(os.path.join(g.pfad, "cpu.max")), cgroups.DROSSEL)
        self.assertTrue(g.drosseln(False))
        self.assertEqual(lesen(os.path.join(g.pfad, "cpu.max")), "300000 100000")

    def test_grenzen_scheitern(self):
        g = KachelGruppe(self.web, "tile-t1")             # keine cgroup: Fehler an den Aufrufer (kein Start)
        with self.assertRaises(OSError):
            g.grenzen_setzen([("memory.max", "2147483648")])
        self.assertEqual(g.cpu_frei, cgroups.FREI)

    def test_nicht_entfernbar(self):
        g = KachelGruppe(self.web, "tile-t1")
        os.mkdir(g.pfad)
        with open(os.path.join(g.pfad, "rest"), "w"):
            pass
        with self.assertLogs("onehumanity_os.cgroups", "WARNING"):
            self.assertFalse(g.entfernen(warten=0.0))

    def test_rest_eines_frueheren_laufs(self):
        g = KachelGruppe(self.web, "tile-t1")
        os.mkdir(g.pfad)
        g.anlegen()                                          # leer: weg und neu
        self.assertTrue(os.path.isdir(g.pfad))
        with open(os.path.join(g.pfad, "rest"), "w"):
            pass
        with self.assertLogs("onehumanity_os.cgroups", "WARNING"), self.assertRaises(FileExistsError):
            g.anlegen()                                      # nicht leer zu bekommen: Kachel startet nicht


class KachelStartTest(Basis):
    """tiles.WebviewProcess: Web-Kacheln bekommen ihre eigene cgroup, System-Seiten keine."""

    def starten(self, key, cgroup_dir, popen_fehler=False, beim_entfernen=None):
        gesehen = {}

        class FakePopen:
            pid = 4242

            def __init__(self, args, env=None, **kw):
                if popen_fehler:
                    raise OSError("kein cog")
                gesehen["args"] = args
                self.stderr = open(os.devnull, "rb")

            def wait(self, timeout=None):
                return 0

        fertig = []
        profil = os.path.join(self.tmp, "run", "profiles", key)
        p = tiles.WebviewProcess(key, "https://example.org/", profil, {}, cgroup_dir=cgroup_dir,
                                 on_exit=fertig.append)
        echt = KachelGruppe.entfernen

        def entfernen(gruppe, *a, **kw):
            if beim_entfernen is not None:
                beim_entfernen.append(os.path.exists(profil))
            return echt(gruppe, *a, **kw)

        with mock.patch.object(tiles.subprocess, "Popen", FakePopen), \
                mock.patch.object(KachelGruppe, "entfernen", entfernen):
            if popen_fehler:
                with self.assertRaises(OSError):
                    p.start()
            else:
                p.start()
                self.assertTrue(warte_bis(lambda: fertig))
        return p, gesehen.get("args"), profil

    def test_eigene_cgroup_ueber_cgexec(self):
        beim_entfernen = []
        p, args, profil = self.starten("tile-t1", self.web, beim_entfernen=beim_entfernen)
        self.assertEqual(args[:5], [sys.executable, "-E", "-s", "-B", tiles.CGEXEC])
        self.assertEqual(os.path.dirname(args[5]), self.web)
        self.assertRegex(os.path.basename(args[5]), r"^tile-t1\.[0-9]+$")
        self.assertEqual(args[6:], tiles.WEBVIEW + tiles.medien_argumente() + ["https://example.org/"])
        self.assertEqual(p.gruppe.pfad, args[5])
        # Nach dem Ende: erst die cgroup (wartet auf alle Prozesse der Kachel), dann das Profil
        self.assertEqual(beim_entfernen, [True])
        self.assertFalse(os.path.exists(args[5]))
        self.assertFalse(os.path.exists(profil))

    def test_system_seite_ohne_cgroup(self):
        p, args, _profil = self.starten("shell", None)
        self.assertEqual(args, tiles.WEBVIEW + tiles.medien_argumente() + ["https://example.org/"])
        self.assertIsNone(p.gruppe)
        self.assertEqual(os.listdir(self.web), [])

    def test_startfehler_raeumt_auf(self):
        p, _args, _profil = self.starten("tile-t1", self.web, popen_fehler=True)
        self.assertIsNotNone(p.gruppe)
        self.assertEqual(os.listdir(self.web), [])

    def test_ohne_web_cgroup_kein_start(self):
        # Fehlt die Web-cgroup, entsteht keine Kachel-cgroup: cog startet gar nicht erst (fail-closed)
        gestartet = []
        p = tiles.WebviewProcess("tile-t1", "https://example.org/", os.path.join(self.tmp, "p"), {},
                                 cgroup_dir=os.path.join(self.tmp, "fehlt"))
        with mock.patch.object(tiles.subprocess, "Popen", side_effect=lambda *a, **kw: gestartet.append(a)):
            with self.assertRaises(FileNotFoundError):
                p.start()
        self.assertEqual(gestartet, [])

    def test_reste_in_der_cgroup_beendet_reap(self):
        # killpg erreicht nicht, was außerhalb der Prozessgruppe läuft (WebKit über bwrap). Lebt nach dem Ende von
        # cog noch etwas in der cgroup der Kachel, beendet _reap es nach der Frist mit cgroup.kill; erst danach wird
        # das Profil gelöscht.
        fristen = []

        def leer_warten(gruppe, timeout, takt=0.05):
            fristen.append(timeout)
            return len(fristen) > 1                          # erst nach cgroup.kill leer

        beim_entfernen = []
        with mock.patch.object(KachelGruppe, "leer_warten", leer_warten), \
                mock.patch.object(KachelGruppe, "toeten") as toeten:
            _p, args, profil = self.starten("tile-t1", self.web, beim_entfernen=beim_entfernen)
        toeten.assert_called_once_with()
        self.assertEqual(fristen, [3.0, 2.0])
        self.assertEqual(beim_entfernen, [True])
        self.assertFalse(os.path.exists(args[5]))
        self.assertFalse(os.path.exists(profil))

    def test_stop_toetet_nach_dem_ende_nichts_sofort(self):
        # Endet cog, kehrt stop() zurück: Die übrigen Prozesse der Kachel bekommen ihre Frist in _reap (WebKit
        # schreibt noch fertig), statt gleich SIGKILL.
        p, _args, _profil = self.starten("tile-t1", self.web)
        p.proc = mock.Mock(pid=4242)
        p.proc.wait.return_value = 0
        with mock.patch.object(tiles.os, "killpg") as killpg, mock.patch.object(KachelGruppe, "toeten") as toeten:
            p.stop()
            self.assertTrue(warte_bis(lambda: p.proc.wait.called))
            time.sleep(0.1)
        self.assertEqual(killpg.call_args_list, [mock.call(4242, tiles.signal.SIGTERM)])
        toeten.assert_not_called()

    def test_stop_cog_haengt_toetet_die_ganze_cgroup(self):
        # cog lebt auch nach SIGKILL noch (hängt im Kernel): dann wenigstens alle übrigen Prozesse der Kachel
        p, _args, _profil = self.starten("tile-t1", self.web)
        p.proc = mock.Mock(pid=4242)
        p.proc.wait.side_effect = subprocess.TimeoutExpired("cog", 0)
        with mock.patch.object(tiles.os, "killpg"), mock.patch.object(KachelGruppe, "toeten") as toeten:
            p.stop()
            self.assertTrue(warte_bis(lambda: toeten.called))


class NetguardTest(unittest.TestCase):
    def test_unit_auch_aus_kern(self):
        for zeile in ("0::/system.slice/x.service/kern\n", "0::/system.slice/x.service/.control\n",
                      "0::/system.slice/x.service\n"):
            with tempfile.NamedTemporaryFile("w", delete=False) as f:
                f.write(zeile)
            self.addCleanup(os.unlink, f.name)
            self.assertEqual(netguard.own_cgroup(f.name), "system.slice/x.service", zeile)


class CgexecTest(unittest.TestCase):
    def lauf(self, ziel):
        with tempfile.TemporaryDirectory() as d:
            marker = os.path.join(d, "gestartet")
            pfad = os.path.join(d, ziel)
            os.makedirs(pfad)
            open(os.path.join(pfad, "cgroup.procs"), "w").close()
            p = subprocess.run([sys.executable, tiles.CGEXEC, pfad, "touch", marker], stderr=subprocess.PIPE)
            return p.returncode, p.stderr.decode(), os.path.exists(marker), os.path.getsize(
                os.path.join(pfad, "cgroup.procs"))

    def test_nur_direkt_unter_web(self):
        for ziel in ("kern", "web", "web/tile-t1.1/x", "andere/tile-t1.1", "webx/tile-t1.1"):
            rc, err, gestartet, geschrieben = self.lauf(ziel)
            self.assertEqual(rc, 126, ziel)
            self.assertFalse(gestartet, ziel)
            self.assertIn("nicht direkt in der Web-cgroup", err, ziel)
            self.assertEqual(geschrieben, 0, ziel)          # gar nicht erst eingetreten

    def test_oom_vorrang(self):
        from onehumanity_os import cgexec
        with tempfile.TemporaryDirectory() as d:
            pfad = os.path.join(d, "oom_score_adj")
            self.assertTrue(cgexec.oom_vorrang(pfad))
            with open(pfad) as f:
                self.assertEqual(f.read(), "500")
            # nicht schreibbar (z. B. ohne /proc): Kachel startet trotzdem, nur ohne Vorrang
            self.assertFalse(cgexec.oom_vorrang(os.path.join(d, "fehlt", "oom_score_adj")))

    def test_unter_web_aber_keine_echte_cgroup(self):
        rc, err, gestartet, _ = self.lauf("web/tile-t1.1")
        self.assertEqual(rc, 126)
        self.assertFalse(gestartet)
        self.assertIn("Netzsperre nicht aktiv", err)


if __name__ == "__main__":
    unittest.main()
