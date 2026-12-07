"""Leiste als Ebene (7.12., PLAN 3l, Vorschlag 8): Mit unserem cog ab +onehumanity8 (Patch 0006 und 0008) ist die
Leiste kein Fenster, sondern eine Fläche von wlr-layer-shell unter allen Fenstern. Der Kern startet sie mit dem Namen
ihrer Ausgabe, lässt sie mit Super+Enter (leiste.fokus) über die Fenster kommen und die Tastatur holen und gibt sie
wieder ab, sobald ein Fenster den Fokus bekommt, man eins anklickt oder Esc drückt. Befehle gehen über eine Pipe zu
cog."""
import io
import os
import shutil
import tempfile
import threading
import types
import unittest
from unittest import mock

from onehumanity_os import tiles
from onehumanity_os.compositor import Output
from onehumanity_os.core import BAR_HEIGHT, ApiError
from tests.unit.test_core import Base

OUT2 = Output("OUT-2", 1280, 0, 1920, 1080, False)


class Ebene(Base):
    """Wie Base, aber die Leisten kommen als Ebene: ohne Fenster von Sway (mit @_mit_ebene)."""

    def map_all(self):
        # Leisten als Ebene haben kein Fenster; alle anderen Prozesse bekommen eins
        for p in self.procs:
            if p.leiste is None and p.pid is not None and not p.stopping and p.pid not in self._gemappt():
                self.core.on_window_new(next(self._win), p.pid)

    def _gemappt(self):
        known = {t.proc.pid for t in self.core.tiles.values() if t.win is not None}
        known |= {s.proc.pid for s in self.core.shells.values() if s.win is not None}
        return known

    def leiste(self, name="OUT-1"):
        return self.core.shells[name].proc


def _mit_ebene(cls):
    """Core erst nach leiste_ebene = True die Ausgaben einlesen lassen (wie __main__)."""
    orig = cls.setUp

    def setUp(self):
        from onehumanity_os import core as core_mod
        echt = core_mod.Core.sync_outputs

        def sync(c):
            c.leiste_ebene = True
            return echt(c)
        with mock.patch.object(core_mod.Core, "sync_outputs", sync):
            orig(self)
    cls.setUp = setUp
    return cls


@_mit_ebene
class Start(Ebene):
    def test_als_ebene_ohne_fenster(self):
        p = self.leiste()
        self.assertEqual(p.leiste, "OUT-1")
        self.assertEqual(p.startgroesse, (1280, BAR_HEIGHT))
        self.assertTrue(self.core.shells["OUT-1"].ebene)
        self.assertIsNone(self.core.shells["OUT-1"].win)
        self.assertEqual([r for r in self.comp.shown.values() if r[3] == BAR_HEIGHT], [])   # nichts platziert
        self.assertTrue(self.core.snapshot()["outputs"][0]["leiste_ebene"])

    def test_kommt_doch_als_fenster(self):
        # cog ohne wlr-layer-shell (Rückfall in Patch 0006): Die Leiste erscheint als Fenster, der Kern platziert sie
        p = self.leiste()
        self.core.on_window_new(999, p.pid)
        s = self.core.shells["OUT-1"]
        self.assertFalse(s.ebene)
        self.assertEqual(self.comp.shown[999], (0, 800 - BAR_HEIGHT, 1280, BAR_HEIGHT))
        self.assertFalse(self.core.snapshot()["outputs"][0]["leiste_ebene"])
        self.core.focus_shell("OUT-1")
        self.assertEqual(self.comp.focused, 999)
        self.assertEqual(p.befehle, [])


class OhneUnserCog(Base):
    def test_fenster_wie_bisher(self):
        p = self.core.shells["OUT-1"].proc
        self.assertIsNone(p.leiste)
        self.assertEqual(p.startgroesse, (1280, BAR_HEIGHT))   # Startgröße auch als Fenster (Patch 0003)
        self.assertFalse(self.core.shells["OUT-1"].ebene)
        self.assertFalse(self.core.snapshot()["outputs"][0]["leiste_ebene"])
        win = self.core.shells["OUT-1"].win
        self.core.focus_shell("OUT-1")
        self.assertEqual(self.comp.focused, win)
        self.assertEqual(self.core.leiste_fokus_ende(), {"abgegeben": False})


@_mit_ebene
class Tastatur(Ebene):
    def test_super_enter_holt_sie(self):
        self.assertEqual(self.core.focus_shell(None), {"output": "OUT-1"})
        self.assertEqual(self.leiste().befehle, [True])
        self.assertIsNone(self.comp.focused)             # kein Fenster bekommt den Fokus

    def test_neues_fenster_nimmt_sie(self):
        self.core.focus_shell("OUT-1")
        a = self.open("https://a.example/")
        self.assertEqual(self.leiste().befehle, [True, False])
        self.assertEqual(self.comp.focused, self.core.tiles[a].win)

    def test_klick_auf_kachel(self):
        a = self.open("https://a.example/")
        self.core.focus_shell("OUT-1")
        self.core.on_window_focus(self.core.tiles[a].win)   # Sway meldet den Fokus der angeklickten Kachel
        self.assertEqual(self.leiste().befehle, [True, False])
        self.core.on_window_focus(self.core.tiles[a].win)   # weitere Meldungen: nichts mehr abzugeben
        self.assertEqual(self.leiste().befehle, [True, False])

    def test_esc(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_shell("OUT-1")
        self.comp.focused = None
        self.assertEqual(self.core.leiste_fokus_ende(), {"abgegeben": True})
        self.assertEqual(self.leiste().befehle, [True, False])
        self.assertEqual(self.comp.focused, self.core.tiles[b].win)     # zurück an die gewählte Kachel
        self.assertEqual(self.core.leiste_fokus_ende(), {"abgegeben": False})
        self.assertEqual(self.leiste().befehle, [True, False])

    def test_zweimal_holen(self):
        self.core.focus_shell("OUT-1")
        self.core.focus_shell("OUT-1")
        self.assertEqual(self.leiste().befehle, [True, True])           # cog ignoriert das zweite

    def test_gesperrt(self):
        self.core.gesperrt = True
        with self.assertRaises(ApiError) as e:
            self.core.focus_shell("OUT-1")
        self.assertEqual(e.exception.status, 423)
        self.assertEqual(self.leiste().befehle, [])

    def test_beendet(self):
        p = self.leiste()
        p.stopping = True
        with self.assertRaises(ApiError) as e:
            self.core.focus_shell("OUT-1")
        self.assertEqual(e.exception.status, 409)

    def test_neustart_vergisst_tastatur(self):
        self.core.focus_shell("OUT-1")
        alt = self.leiste()
        alt.proc = types.SimpleNamespace(returncode=-11)
        alt.on_exit(alt)                                  # abgestürzt: der Kern startet sie neu
        neu = self.leiste()
        self.assertIsNot(neu, alt)
        self.assertEqual(neu.leiste, "OUT-1")
        a = self.open("https://a.example/")
        self.assertEqual(neu.befehle, [])                 # die neue hat die Tastatur nicht, nichts abzugeben
        self.assertEqual(self.comp.focused, self.core.tiles[a].win)

    def test_nach_dem_entsperren_ohne_kachel(self):
        self.core._fokus_nach_vorhang()
        self.assertEqual(self.leiste().befehle, [True])
        a = self.open("https://a.example/")
        self.assertEqual(self.leiste().befehle, [True, False])
        self.core._fokus_nach_vorhang()                   # mit Kachel: die bekommt ihn, die Leiste nicht
        self.assertEqual(self.leiste().befehle, [True, False])
        self.assertEqual(self.comp.focused, self.core.tiles[a].win)


@_mit_ebene
class ZweiAusgaben(Ebene):
    def setUp(self):
        Ebene.setUp(self)
        self.comp._outputs.append(OUT2)
        self.core.sync_outputs()
        self.map_all()

    def test_nur_eine_hat_sie(self):
        self.core.focus_shell("OUT-1")
        self.core.focus_shell("OUT-2")
        self.assertEqual(self.leiste("OUT-1").befehle, [True, False])
        self.assertEqual(self.leiste("OUT-2").befehle, [True])
        self.assertEqual(self.leiste("OUT-2").startgroesse, (1920, BAR_HEIGHT))
        self.assertEqual([o["leiste_ebene"] for o in self.core.snapshot()["outputs"]], [True, True])


class Pipe(unittest.TestCase):
    """WebviewProcess: Lese-Ende der Pipe an cog (gleiche Nummer, in der Umgebung), Befehle als je ein Byte."""

    def starten(self, leiste):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        gesehen = {}
        ende = threading.Event()
        self.addCleanup(ende.set)

        class FakePopen:
            pid = 4242424

            def __init__(self, args, env=None, pass_fds=(), **kw):
                gesehen["env"] = dict(env)
                gesehen["pass_fds"] = tuple(pass_fds)
                # wie cog: hält das Lese-Ende (das des Daemons schließt start() gleich nach dem Start)
                gesehen["r"] = os.dup(pass_fds[0]) if pass_fds else None
                self.stderr = io.BytesIO(b"")

            def wait(self, timeout=None):
                ende.wait(timeout)
                return 0

        p = tiles.WebviewProcess("shell-OUT-1", "http://127.0.0.1:7777/", os.path.join(tmp, "p"), {})
        p.leiste = leiste
        with mock.patch.object(tiles.subprocess, "Popen", FakePopen), mock.patch.object(tiles.os, "killpg"):
            p.start()
        return p, gesehen, ende

    def test_ohne_leiste_keine_pipe(self):
        p, g, _ = self.starten(None)
        self.assertEqual(g["pass_fds"], ())
        self.assertNotIn("ONEHUMANITY_COG_LEISTE", g["env"])
        self.assertNotIn("ONEHUMANITY_COG_LEISTE_FD", g["env"])
        self.assertFalse(p.leiste_befehl(True))

    def test_befehle(self):
        p, g, ende = self.starten("HDMI-A-1")
        r = g["r"]
        self.addCleanup(os.close, r)
        self.assertEqual(g["env"]["ONEHUMANITY_COG_LEISTE"], "HDMI-A-1")
        self.assertEqual(g["env"]["ONEHUMANITY_COG_LEISTE_FD"], str(g["pass_fds"][0]))
        with self.assertRaises(OSError):
            os.fstat(g["pass_fds"][0])                    # im Daemon geschlossen
        self.assertTrue(p.leiste_befehl(True))
        self.assertTrue(p.leiste_befehl(False))
        self.assertEqual(os.read(r, 16), b"12")
        ende.set()                                        # cog beendet: _reap schließt das Schreib-Ende
        self.assertTrue(p.warten(5))
        self.assertFalse(p.leiste_befehl(True))
        self.assertEqual(os.read(r, 16), b"")             # Ende der Pipe: cog gibt die Tastatur ab

    def test_cog_weg(self):
        p, g, _ = self.starten("HDMI-A-1")
        os.close(g["r"])                                  # Leser weg (cog abgestürzt): kein Hängen, kein Signal
        self.assertFalse(p.leiste_befehl(True))

    def test_pipe_voll_blockiert_nicht(self):
        p, g, _ = self.starten("HDMI-A-1")
        self.addCleanup(os.close, g["r"])
        n = 0
        while p.leiste_befehl(True):                      # cog hängt und liest nicht
            n += 1
            self.assertLess(n, 10 ** 7)
        self.assertGreater(n, 1000)

    def test_beim_beenden_nichts_mehr(self):
        p, g, _ = self.starten("HDMI-A-1")
        self.addCleanup(os.close, g["r"])
        p.stopping = True
        self.assertFalse(p.leiste_befehl(False))


class CogVersion(unittest.TestCase):
    def test_dpkg_query(self):
        class Fertig:
            def __init__(self, rc, out):
                self.returncode, self.stdout = rc, out
        with mock.patch.object(tiles.subprocess, "run", return_value=Fertig(0, b"0.18.5-1+onehumanity6")) as run:
            self.assertEqual(tiles.cog_version(), "0.18.5-1+onehumanity6")
        args = run.call_args[0][0]
        self.assertEqual(args, ["/usr/bin/dpkg-query", "-W", "-f", "${Version}", "cog"])
        self.assertNotIn("shell", run.call_args[1])
        with mock.patch.object(tiles.subprocess, "run", return_value=Fertig(1, b"")):
            self.assertEqual(tiles.cog_version(), "")
        with mock.patch.object(tiles.subprocess, "run", side_effect=FileNotFoundError()):
            self.assertEqual(tiles.cog_version(), "")

    def test_ab_stufe_8(self):
        """Ab 8: Mit 6 und 7 (Patch 0006 ohne 0008) blieb die Leiste bei Skalierung 2 unsichtbar."""
        from onehumanity_os.selbsttest import cog_stufe
        self.assertFalse(cog_stufe("0.18.5-1+onehumanity5") >= tiles.LEISTE_EBENE_AB)
        self.assertFalse(cog_stufe("0.18.5-1+onehumanity7") >= tiles.LEISTE_EBENE_AB)
        self.assertTrue(cog_stufe("0.18.5-1+onehumanity8") >= tiles.LEISTE_EBENE_AB)
        self.assertFalse(cog_stufe("0.18.5-1+b1") >= tiles.LEISTE_EBENE_AB)


if __name__ == "__main__":
    unittest.main()
