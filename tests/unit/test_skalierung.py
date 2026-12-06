"""Größe der Anzeige im Core (Skalierung vor Leiste und Fenstern, Anstecken, Umschalten) und in den Einstellungen."""
import itertools
import json
import os
import shutil
import tempfile
import unittest

from onehumanity_os import commands
from onehumanity_os.compositor import Output
from onehumanity_os.core import ApiError, Core
from onehumanity_os.einstellungen import Einstellungen
from tests.unit.test_anzeige import edid
from tests.unit.test_core import FakeComp, FakeProc

LAPTOP = Output("OUT-1", 0, 0, 2560, 1600, True)       # 13,3", 227 dpi -> 200 %
SCHIRM = Output("OUT-2", 2560, 0, 1920, 1080, False)   # 24" Full HD, 92 dpi -> 100 %
SHELL = "http://127.0.0.1:7777/#token=x&output="


class SkalierComp(FakeComp):
    """Echte Pixel je Ausgabe; set_scale macht daraus logische (wie Sway)."""

    def __init__(self, outputs, ereignisse):
        FakeComp.__init__(self, outputs)
        self.faktor = {}
        self.ereignisse = ereignisse
        self.fehler = None          # set_scale wirft das, wenn gesetzt
        self.modi_fehler = None

    def modi(self):
        if self.modi_fehler:
            raise self.modi_fehler
        return {o.name: (o.w, o.h) for o in self._outputs}

    def set_scale(self, name, faktor):
        if self.fehler:
            raise self.fehler
        self.faktor[name] = faktor
        self.ereignisse.append(("skala", name, faktor))

    def outputs(self):
        return [o._replace(w=int(round(o.w / self.faktor.get(o.name, 1.0))),
                           h=int(round(o.h / self.faktor.get(o.name, 1.0)))) for o in FakeComp.outputs(self)]


class Gestartet(unittest.TestCase):
    """Core mit Schein-Compositor; die Automatik liefert self.ideal je Ausgabe."""

    def starten(self, ausgaben, ideal, haken=True):
        self.ereignisse, self.procs, self.gefragt = [], [], []
        self.ideal = dict(ideal)
        self.comp = SkalierComp(ausgaben, self.ereignisse)
        self._win = itertools.count(1)

        def make(key, url, bg, on_exit, on_url=None):
            p = FakeProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            self.ereignisse.append(("start", key))
            return p

        self.core = Core(self.comp, make, 7777, lambda o: SHELL + o)
        if haken:
            self.core.skala = self.skala
        self.core.sync_outputs()

    def skala(self, name, px):
        self.gefragt.append((name, px))
        f = self.ideal.get(name, 1.0)
        if isinstance(f, Exception):
            raise f
        return f

    def skalierungen(self):
        return [e[1:] for e in self.ereignisse if e[0] == "skala"]

    def groesse(self, name):
        o = [o for o in self.core.outputs if o.name == name][0]
        return (o.w, o.h)


class CoreSkalierung(Gestartet):
    def test_vor_der_leiste(self):
        self.starten([LAPTOP], {"OUT-1": 2.0})
        self.assertEqual(self.ereignisse[0], ("skala", "OUT-1", 2.0))
        self.assertIn(("start", "shell-OUT-1"), self.ereignisse[1:])
        self.assertEqual(self.gefragt, [("OUT-1", (2560, 1600))])          # echte Pixel für die Automatik
        self.assertEqual(self.groesse("OUT-1"), (1280, 800))                 # danach logische
        self.assertEqual(self.core.snapshot()["outputs"][0]["rect"], {"x": 0, "y": 0, "w": 1280, "h": 800})
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0})

    def test_einmal_je_ausgabe(self):
        self.starten([LAPTOP], {"OUT-1": 2.0})
        self.core.sync_outputs()
        self.core.sync_outputs()
        self.assertEqual(self.skalierungen(), [("OUT-1", 2.0)])
        self.assertEqual(len(self.gefragt), 1)

    def test_auch_100_wird_gesetzt(self):
        self.starten([SCHIRM], {"OUT-2": 1.0})                              # sonst wählt Sway selbst
        self.assertEqual(self.skalierungen(), [("OUT-2", 1.0)])

    def test_ohne_haken_nichts(self):
        self.starten([LAPTOP], {"OUT-1": 2.0}, haken=False)
        self.assertEqual(self.skalierungen(), [])
        self.assertEqual(self.groesse("OUT-1"), (2560, 1600))
        self.core.skalen_neu()
        self.assertEqual(self.skalierungen(), [])

    def test_start_mit_zwei_gleicht_an(self):
        self.starten([LAPTOP, SCHIRM], {"OUT-1": 2.0, "OUT-2": 1.0})
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0, "OUT-2": 1.25})   # dieselbe ganze Stufe
        self.assertEqual(self.groesse("OUT-2"), (1536, 864))

    def test_angesteckt_uebernimmt_die_stufe(self):
        self.starten([SCHIRM], {"OUT-2": 1.0, "OUT-1": 2.0})
        self.comp._outputs.append(LAPTOP)
        self.core.sync_outputs()
        self.assertEqual(self.core.skalen(), {"OUT-2": 1.0, "OUT-1": 1.0})    # Stufe 1 der laufenden bleibt
        i = self.ereignisse.index(("skala", "OUT-1", 1.0))
        self.assertLess(i, self.ereignisse.index(("start", "shell-OUT-1")))
        self.starten([LAPTOP], {"OUT-1": 1.5, "OUT-2": 1.0})
        self.comp._outputs.append(SCHIRM)
        self.core.sync_outputs()
        self.assertEqual(self.core.skalen(), {"OUT-1": 1.5, "OUT-2": 1.25})   # Stufe 2: mindestens 1,25

    def test_wieder_angesteckt_neu_bestimmt(self):
        self.starten([LAPTOP, SCHIRM], {"OUT-1": 2.0, "OUT-2": 1.25})
        self.comp._outputs.remove(SCHIRM)
        self.core.sync_outputs()
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0})
        self.ideal["OUT-2"] = 1.5                                           # vielleicht ein anderer Bildschirm
        self.comp._outputs.append(SCHIRM)
        self.core.sync_outputs()
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0, "OUT-2": 1.5})
        self.assertEqual([g[0] for g in self.gefragt], ["OUT-1", "OUT-2", "OUT-2"])

    def test_skalen_neu_setzt_nur_geaenderte(self):
        self.starten([LAPTOP, SCHIRM], {"OUT-1": 1.5, "OUT-2": 2.0})
        self.ideal["OUT-1"] = 2.0
        v = self.core.version
        self.core.skalen_neu()
        self.assertEqual(self.skalierungen()[2:], [("OUT-1", 2.0)])
        self.assertEqual(self.groesse("OUT-1"), (1280, 800))                 # neu angeordnet
        self.assertGreater(self.core.version, v)

    def test_skalen_neu_ohne_aenderung(self):
        self.starten([LAPTOP], {"OUT-1": 2.0})
        v = self.core.version
        self.core.skalen_neu()
        self.assertEqual(self.skalierungen(), [("OUT-1", 2.0)])
        self.assertEqual(self.core.version, v)

    def test_kaputte_automatik_100(self):
        self.starten([LAPTOP], {"OUT-1": RuntimeError("EDID kaputt")})
        self.assertEqual(self.skalierungen(), [("OUT-1", 1.0)])
        self.assertIn(("start", "shell-OUT-1"), self.ereignisse)

    def test_compositor_lehnt_ab(self):
        self.starten([LAPTOP], {"OUT-1": 2.0})
        self.comp.fehler = RuntimeError("nein")
        self.comp._outputs.append(SCHIRM)
        self.core.sync_outputs()                                           # kein Absturz, Leiste startet
        self.assertIn(("start", "shell-OUT-2"), self.ereignisse)
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0})                # nicht gemerkt: nächstes Mal neu
        self.comp.fehler = None
        self.core.sync_outputs()
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0, "OUT-2": 1.25})

    def test_ohne_modi(self):
        self.starten([], {"OUT-1": 2.0})
        self.comp.modi_fehler = RuntimeError("kein IPC")
        self.comp._outputs.append(LAPTOP)
        self.core.sync_outputs()
        self.assertEqual(self.gefragt, [("OUT-1", None)])

    def test_skalen_ist_kopie(self):
        self.starten([LAPTOP], {"OUT-1": 2.0})
        self.core.skalen()["OUT-1"] = 1.0
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0})


class Groesse(Gestartet):
    """Einstellung „Größe“ mit echter Automatik (EDID aus einem Schein-sysfs)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.drm = os.path.join(self.tmp, "drm")
        self.edid_ablegen("card0-OUT-1", edid(286, 179))     # 13,3"
        self.edid_ablegen("card0-OUT-2", edid(531, 299))     # 24"

    def edid_ablegen(self, ordner, daten):
        os.makedirs(os.path.join(self.drm, ordner))
        with open(os.path.join(self.drm, ordner, "edid"), "wb") as f:
            f.write(daten)

    def skala(self, name, px):
        return self.e.skala_fuer(name, px, basis=self.drm)

    def starten(self, ausgaben, ideal=None, haken=True):
        # Wie __main__: Einstellungen vor dem ersten sync_outputs, core.skala zeigt auf sie
        self.ereignisse, self.procs = [], []
        self.comp = SkalierComp(ausgaben, self.ereignisse)

        def make(key, url, bg, on_exit, on_url=None):
            p = FakeProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            self.ereignisse.append(("start", key))
            return p

        self.core = Core(self.comp, make, 7777, lambda o: SHELL + o)
        self.e = Einstellungen(self.core, self.tmp)
        self.core.skala = self.skala
        self.core.sync_outputs()
        self.reg = commands.build(self.core, None, None, einstellungen=self.e)

    def setzen(self, groesse):
        return self.reg.call("darstellung.groesse", {"groesse": groesse})["ergebnis"]

    def test_automatik(self):
        self.starten([LAPTOP])
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0})
        self.assertEqual(self.e.anzeige_zustand(), {
            "groesse": "auto", "groessen": ["auto", 100, 125, 150, 200], "neustart": False,
            "ausgaben": [{"name": "OUT-1", "auto": 200, "aktuell": 200, "soll": 200}]})
        self.assertEqual(self.e.zustand()["anzeige"]["groesse"], "auto")

    def test_ohne_edid_100(self):
        shutil.rmtree(os.path.join(self.drm, "card0-OUT-1"))
        self.starten([LAPTOP])
        self.assertEqual(self.core.skalen(), {"OUT-1": 1.0})

    def test_sofort_in_derselben_stufe(self):
        self.starten([LAPTOP])
        self.assertEqual(self.setzen("150")["neustart"], False)
        self.assertEqual(self.core.skalen(), {"OUT-1": 1.5})
        self.assertEqual(self.groesse("OUT-1"), (1707, 1067))
        with open(os.path.join(self.tmp, "einstellungen.json")) as f:
            self.assertEqual(json.load(f), {"groesse": 150})
        self.assertEqual(Einstellungen(self.core, self.tmp).groesse, 150)

    def test_neustart_noetig(self):
        self.starten([LAPTOP])
        z = self.setzen("100")
        self.assertEqual((z["groesse"], z["neustart"]), (100, True))
        self.assertEqual(z["ausgaben"], [{"name": "OUT-1", "auto": 200, "aktuell": 200, "soll": 100}])
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0})                # laufende Fenster bleiben heil
        self.assertEqual(self.skalierungen(), [("OUT-1", 2.0)])
        # Nächster Start: gilt
        self.starten([LAPTOP])
        self.assertEqual(self.core.skalen(), {"OUT-1": 1.0})
        self.assertFalse(self.e.anzeige_zustand()["neustart"])

    def test_zurueck_ohne_neustart(self):
        self.starten([LAPTOP])
        self.setzen("100")
        z = self.setzen("auto")
        self.assertEqual((z["groesse"], z["neustart"]), ("auto", False))
        self.assertEqual(self.skalierungen(), [("OUT-1", 2.0)])

    def test_ungueltig(self):
        self.starten([LAPTOP])
        for bad in ({"groesse": "175"}, {"groesse": 150}, {"groesse": "AUTO"}, {"groesse": ""}, {}):
            with self.assertRaises(ApiError, msg=repr(bad)):
                self.reg.call("darstellung.groesse", bad)
        for bad in (True, "abc", 175, None, 1.5):
            with self.assertRaises(ApiError, msg=repr(bad)):
                self.e.groesse_setzen(bad)
        self.assertEqual(self.e.groesse, "auto")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "einstellungen.json")))

    def test_kaputte_datei(self):
        self.starten([LAPTOP])
        for inhalt in ('{"groesse": 175}', '{"groesse": "150"}', '{"groesse": true}'):
            with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
                f.write(inhalt)
            e = Einstellungen(self.core, self.tmp)
            self.assertEqual((e.werte, e.groesse), ({}, "auto"), inhalt)
            self.assertIn("ungültig", e.fehler)

    def test_zwei_bildschirme(self):
        self.starten([LAPTOP, SCHIRM])
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0, "OUT-2": 1.25})
        z = self.e.anzeige_zustand()
        self.assertEqual(z["ausgaben"][1], {"name": "OUT-2", "auto": 100, "aktuell": 125, "soll": 125})
        self.assertFalse(z["neustart"])

    def test_angesteckt_mit_anderer_stufe(self):
        self.starten([SCHIRM])
        self.comp._outputs.append(LAPTOP)
        self.core.sync_outputs()
        self.assertEqual(self.core.skalen(), {"OUT-2": 1.0, "OUT-1": 1.0})   # Stufe der laufenden
        z = self.e.anzeige_zustand()
        self.assertTrue(z["neustart"])                                      # nach dem Neustart passend
        self.assertEqual([(a["name"], a["soll"]) for a in z["ausgaben"]], [("OUT-1", 200), ("OUT-2", 125)])

    def test_rolle_der_einstellungs_kachel(self):
        from onehumanity_os.server import EINSTELLUNGEN_BEFEHLE
        self.assertIn("darstellung.groesse", EINSTELLUNGEN_BEFEHLE)


if __name__ == "__main__":
    unittest.main()
