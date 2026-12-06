"""Geordnetes Beenden der Sitzung auf SIGTERM (KillMode=mixed): Reihenfolge, Fehler, Signale, Units."""
import inspect
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from onehumanity_os import __main__ as M
from onehumanity_os import zuletzt as Z
from onehumanity_os.workspace import Workspaces

from .test_core import Base

WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UNITS = ("onehumanity-os-session.service", "onehumanity-os-headless.service")


def werte(text, schluessel):
    return [z.split("=", 1)[1] for z in text.splitlines() if z.startswith(schluessel + "=")]


def teile(fertig=(True, True), code=0):
    """Schein-Teile der Sitzung an einem gemeinsamen Mock: mock_calls zeigt die Reihenfolge aller Aufrufe."""
    t = mock.Mock()
    t.zuletzt.sauber_beenden.return_value = True
    prozesse = []
    for i, f in enumerate(fertig):
        p = getattr(t, "p%d" % (i + 1))
        p.warten.return_value = f
        prozesse.append(p)
    t.core.shutdown.return_value = prozesse
    t.comp.wait.return_value = code
    return t


def beenden(t, **kw):
    return M.geordnet_beenden(t.zuletzt, t.core, t.ebene, t.comp, **kw)


def namen(t):
    return [c[0] for c in t.mock_calls]


class Reihenfolge(unittest.TestCase):
    def test_sichern_webviews_ebene_sway(self):
        t = teile()
        with self.assertLogs("onehumanity_os", "INFO") as cm:
            self.assertEqual(beenden(t), 0)
        self.assertEqual(namen(t), ["zuletzt.sauber_beenden", "core.shutdown", "p1.warten", "p2.warten",
                                    "ebene.stop", "comp.stop", "comp.wait"])
        t.core.shutdown.assert_called_once_with(True)            # höflich: Sway läuft noch
        t.ebene.stop.assert_called_once_with(M.BEENDEN_EBENE_S)
        t.comp.wait.assert_called_once_with(M.BEENDEN_SWAY_S)
        self.assertFalse([r for r in cm.records if r.levelname in ("WARNING", "ERROR")], cm.output)
        self.assertIn("Beendet: 2 Webviews, Profile gelöscht, Sway Code 0", cm.output[-1])

    def test_auch_webviews_die_schon_enden(self):
        # Eben geschlossene Kachel: der Kern kennt sie nicht mehr, sie endet aber noch (höflich) – abwarten, nicht
        # neu beenden. Eine Webview, die niemand beendet, bekommt SIGTERM. Keine doppelt.
        t = teile()
        alt, vergessen = mock.Mock(stopping=True), mock.Mock(stopping=False)
        t.attach_mock(alt, "alt")
        t.attach_mock(vergessen, "vergessen")
        with self.assertLogs("onehumanity_os", "INFO") as cm:
            beenden(t, laufende=lambda: [t.p2, alt, vergessen])
        self.assertEqual(namen(t), ["zuletzt.sauber_beenden", "core.shutdown", "vergessen.stop", "p1.warten",
                                    "p2.warten", "alt.warten", "vergessen.warten", "ebene.stop", "comp.stop",
                                    "comp.wait"])
        self.assertIn("Beendet: 4 Webviews", cm.output[-1])

    def test_ein_fehler_haelt_die_folgenden_schritte_nicht_auf(self):
        t = teile()
        t.zuletzt.sauber_beenden.side_effect = OSError(28, "Kein Platz")
        t.core.shutdown.side_effect = RuntimeError("Kern kaputt")
        t.ebene.stop.side_effect = OSError(32, "Broken pipe")
        with self.assertLogs("onehumanity_os", "INFO") as cm:
            self.assertEqual(beenden(t), 0)
        self.assertEqual(namen(t), ["zuletzt.sauber_beenden", "core.shutdown", "ebene.stop", "comp.stop",
                                    "comp.wait"])
        fehler = [r.getMessage() for r in cm.records if r.levelname == "ERROR"]
        self.assertEqual(fehler, ["Beenden: Stand sichern fehlgeschlagen", "Beenden: Webviews schließen fehlgeschlagen",
                                  "Beenden: System-Ebene beenden fehlgeschlagen"])

    def test_reste_werden_gemeldet(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        os.mkdir(os.path.join(d, "tile-3"))
        t = teile(fertig=(True, False), code=None)
        with self.assertLogs("onehumanity_os", "INFO") as cm:
            self.assertIsNone(beenden(t, profile=d))
        warnungen = [r.getMessage() for r in cm.records if r.levelname == "WARNING"]
        self.assertEqual(warnungen, ["Beenden: 1 von 2 Webviews nach 8 s nicht beendet",
                                     "Beenden: Sway läuft nach 5 s noch – systemd beendet es",
                                     "Beenden: Profile nicht gelöscht: tile-3"])
        self.assertIn("1 Profile übrig", cm.output[-1])

    def test_webviews_teilen_sich_eine_frist(self):
        gesehen = []

        class P:
            def __init__(self, dauer):
                self.dauer = dauer

            def warten(self, timeout):
                gesehen.append(timeout)
                time.sleep(min(self.dauer, timeout))
                return self.dauer <= timeout

        self.assertEqual(M.webviews_abwarten([P(0.3), P(0.0), P(1.0)], 0.2), 2)
        self.assertAlmostEqual(gesehen[0], 0.2, delta=0.05)
        self.assertEqual(len(gesehen), 3)
        self.assertTrue(all(0.0 <= g < 0.02 for g in gesehen[1:]), gesehen)   # Frist aufgebraucht, nie negativ


class MitKern(Base):
    """Echter Kern und echtes Zuletzt mit dem Schein-Compositor aus test_core."""

    def setUp(self):
        Base.setUp(self)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.ws = Workspaces(self.core, os.path.join(self.dir, "workspaces"))
        self.laeuft = True
        self.comp.running = lambda: self.laeuft
        self.comp.stop = lambda: setattr(self, "laeuft", False)
        self.comp.wait = lambda timeout=None: None if self.laeuft else 0
        self.zuletzt = Z.Zuletzt(self.core, self.ws, self.dir, aktiv=self.comp.running)
        self.ebene = mock.Mock()

    def beenden(self):
        return M.geordnet_beenden(self.zuletzt, self.core, self.ebene, self.comp, webviews_s=1.0, ebene_s=0.1,
                                  sway_s=0.1)

    def gesichert(self):
        with open(os.path.join(self.dir, Z.ZULETZT)) as f:
            return json.load(f)

    def zaehler(self):
        with open(os.path.join(self.dir, Z.START)) as f:
            return json.load(f)["fehlstarts"]

    def test_layout_aendern_und_sofort_beenden(self):
        self.zuletzt.beim_start()
        self.open("https://a.example/")
        self.open("https://b.example/")
        self.assertTrue(self.zuletzt.speichern())                  # Stand der Sicherungsschleife
        self.core.set_layout("OUT-1", "quarters")                  # gleich danach kommt SIGTERM
        with self.assertLogs("onehumanity_os", "INFO") as cm:
            self.assertEqual(self.beenden(), 0)
        self.assertEqual(self.gesichert()["outputs"][0]["layout"], "quarters")
        self.assertEqual(len(self.gesichert()["outputs"][0]["tiles"]), 2)
        self.assertIn("Letzter Stand beim Beenden gesichert", "\n".join(cm.output))
        self.assertEqual(self.zaehler(), 0)                          # sauberes Ende zählt nicht als Fehlstart
        self.assertFalse(self.laeuft)

    def test_erst_sichern_dann_sauber_melden_dann_webviews_beenden(self):
        # Updater U3: Die Meldung „sauber“ an den Starter kommt nach dem letzten Sichern und bevor eine Webview endet
        self.zuletzt.beim_start()
        self.open("https://a.example/")
        self.core.note_shell_request()                               # die Shell hat die API erreicht
        self.core.set_layout("OUT-1", "quarters")                    # gleich danach kommt SIGTERM
        gesehen = []
        self.zuletzt.bei_sauber = lambda: gesehen.append(
            (self.gesichert()["outputs"][0]["layout"], [p.stopping for p in self.procs]))
        with self.assertLogs("onehumanity_os", "INFO"):
            self.assertEqual(self.beenden(), 0)
        self.assertEqual(gesehen, [("quarters", [False] * len(self.procs))])
        self.assertTrue(all(p.stopping for p in self.procs))

    def test_fenster_hoeflich_schliessen_und_nichts_neu_starten(self):
        self.open("https://a.example/")
        self.open("https://b.example/")
        prozesse = list(self.procs)                                  # Leiste und zwei Kacheln
        fenster = [t.win for t in self.core.tiles.values()] + [s.win for s in self.core.shells.values()]
        self.beenden()
        self.assertTrue(set(fenster) <= set(self.comp.closed))
        self.assertEqual([(p.stopping, p.polite) for p in prozesse], [(True, 2.0)] * len(prozesse))
        for p in prozesse:
            p.on_exit(p)                                             # die Webviews enden
        self.assertEqual(len(self.procs), len(prozesse))             # kein Neustart
        self.ebene.stop.assert_called_once_with(0.1)


SIGNAL_SKRIPT = r"""
import os, signal, subprocess, sys, time
from onehumanity_os.__main__ import Beenden, Signale
s = Signale()
s.einrichten()
kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
try:
    print("bereit", flush=True)
    kind.wait()
    print("nicht abgebrochen", flush=True)
except Beenden:
    print("abgebrochen", s.empfangen, flush=True)
os.kill(os.getpid(), signal.SIGINT)
time.sleep(0.2)
print("weiter", s.empfangen, flush=True)
kind.kill()
print("Kind", kind.wait(), flush=True)
"""


class Signal(unittest.TestCase):
    def test_erstes_sigterm_bricht_das_warten_ab_weitere_nicht(self):
        p = subprocess.Popen([sys.executable, "-c", SIGNAL_SKRIPT], cwd=WURZEL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, universal_newlines=True)
        self.addCleanup(p.kill)
        self.assertEqual(p.stdout.readline().strip(), "bereit")
        time.sleep(0.3)                                              # das Skript wartet jetzt auf das Kind
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=20)
        self.assertEqual(out.splitlines(), ["abgebrochen [%d]" % signal.SIGTERM,
                                            "weiter [%d, %d]" % (signal.SIGTERM, signal.SIGINT),
                                            "Kind -%d" % signal.SIGKILL], err)
        self.assertEqual(p.returncode, 0, err)


class Fristen(unittest.TestCase):
    def test_meldung_sauber_ist_eingerechnet(self):
        # sauber_melden läuft im ersten Schritt (zuletzt.sauber_beenden): Ihre längste Dauer gehört zum Budget, das
        # TimeoutStopSec der Units abdecken muss (Units unten)
        p = inspect.signature(M.sauber_melden).parameters
        versuche, pause, timeout = (p[n].default for n in ("versuche", "pause", "timeout"))
        self.assertLessEqual(versuche * timeout + (versuche - 1) * pause, M.BEENDEN_SAUBER_S)


class Units(unittest.TestCase):
    def test_sigterm_nur_an_den_daemon_und_genug_zeit(self):
        for name in UNITS:
            with open(os.path.join(WURZEL, "systemd", name), encoding="utf-8") as f:
                text = f.read()
            self.assertEqual(werte(text, "KillMode"), ["mixed"], name)
            frist = werte(text, "TimeoutStopSec")
            self.assertEqual(len(frist), 1, name)
            self.assertGreaterEqual(int(frist[0]), M.BEENDEN_HOECHSTENS_S + 3, name)


if __name__ == "__main__":
    unittest.main()
