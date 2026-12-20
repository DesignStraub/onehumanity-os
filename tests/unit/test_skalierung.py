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

    def test_andere_stufe_auch_sofort(self):
        # 8.12.: statt ab dem nächsten Start sofort; die Webviews starten dafür neu (GroesseNeuStart)
        self.starten([LAPTOP])
        z = self.setzen("100")
        self.assertEqual((z["groesse"], z["neustart"]), (100, False))
        self.assertEqual(z["ausgaben"], [{"name": "OUT-1", "auto": 200, "aktuell": 100, "soll": 100}])
        self.assertEqual(self.core.skalen(), {"OUT-1": 1.0})
        self.assertEqual(self.groesse("OUT-1"), (2560, 1600))
        self.assertEqual(self.skalierungen(), [("OUT-1", 2.0), ("OUT-1", 1.0)])
        # Nächster Start: dieselbe Größe
        self.starten([LAPTOP])
        self.assertEqual(self.core.skalen(), {"OUT-1": 1.0})
        self.assertFalse(self.e.anzeige_zustand()["neustart"])

    def test_zurueck_auch_sofort(self):
        self.starten([LAPTOP])
        self.setzen("100")
        z = self.setzen("auto")
        self.assertEqual((z["groesse"], z["neustart"]), ("auto", False))
        self.assertEqual(self.skalierungen(), [("OUT-1", 2.0), ("OUT-1", 1.0), ("OUT-1", 2.0)])

    def test_gleicher_wert_aendert_nichts(self):
        self.starten([LAPTOP])
        self.setzen("200")
        self.assertEqual(self.skalierungen(), [("OUT-1", 2.0)])
        self.assertFalse(any(p.stopping for p in self.procs))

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
        self.assertTrue(z["neustart"])                                      # noch nicht angewendet
        self.assertEqual([(a["name"], a["soll"]) for a in z["ausgaben"]], [("OUT-1", 200), ("OUT-2", 125)])
        # „Jetzt anwenden“: derselbe Wert noch einmal; die Webviews starten mit der passenden Größe neu
        z = self.setzen("auto")
        self.assertFalse(z["neustart"])
        self.assertEqual(self.core.skalen(), {"OUT-1": 2.0, "OUT-2": 1.25})
        self.assertTrue(all(p.stopping for p in self.procs))

    def test_rolle_der_einstellungs_kachel(self):
        from onehumanity_os.server import EINSTELLUNGEN_BEFEHLE
        self.assertIn("darstellung.groesse", EINSTELLUNGEN_BEFEHLE)


class GroesseNeuStart(Groesse):
    """Wechsel der ganzen Stufe (100 % <-> mehr, 8.12.): Laufende cogs überstehen ihn nicht. Statt des Geräts startet
    der Kern alle Webviews neu, jede erst nach dem Ende ihres alten Prozesses und damit mit der neuen Skalierung."""

    def starten(self, ausgaben, ideal=None, haken=True):
        Groesse.starten(self, ausgaben, ideal, haken)
        self._win = itertools.count(1)
        self.pid_win = {}
        # Wie Sway: Das Fenster eines endenden Prozesses kann jederzeit weg sein ("No matching node"). Der Kern darf
        # es nach dem Beenden nicht mehr anfassen (8.12. in der VM: darstellung.groesse brach so ab).
        for name in ("show", "hide", "focus"):
            setattr(self.comp, name, self.nur_lebende(getattr(self.comp, name)))
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core.sperre_url = lambda: "http://127.0.0.1:7777/sperre#token=p"
        self.core.einstellungen_url = lambda: "http://127.0.0.1:7777/einstellungen#token=e"
        with self.core.lock:
            self.core._start_suche()            # die Sperr-Seite startet erst beim Sperren (3ze)
        self.fenster()

    def nur_lebende(self, echt):
        def f(win, *a, **kw):
            if win in self.tote_fenster():
                raise RuntimeError("No matching node: %s" % win)
            return echt(win, *a, **kw)
        return f

    def tote_fenster(self):
        return {self.pid_win[p.pid] for p in self.procs if p.stopping and p.pid in self.pid_win}

    def views(self):
        c = self.core
        return [v for v in list(c.tiles.values()) + list(c.shells.values()) + [c.suche, c.sperre_view]
                if v is not None]

    def fenster(self):
        """Jeder laufende Prozess ohne Fenster bekommt eins (wie test_core.Base.map_all)."""
        for p in list(self.procs):
            if p.pid not in self.pid_win and not p.stopping:
                self.pid_win[p.pid] = w = next(self._win)
                self.core.on_window_new(w, p.pid)

    def enden(self):
        """Jeder beendete Prozess meldet sein Ende (wie tiles._reap nach dem Aufräumen), jeder einmal. Vorher ist
        sein Fenster weg (wie bei Sway)."""
        for p in [p for p in self.procs if p.stopping and not getattr(p, "gemeldet", False)]:
            w = self.pid_win.get(p.pid)
            if w is not None:
                self.comp.shown.pop(w, None)
                self.comp.hidden.discard(w)
                self.core.on_window_close(w)
            p.gemeldet = True
            p.on_exit(p)

    def neu_gestartet(self, seit):
        return sorted(e[1] for e in self.ereignisse[seit:] if e[0] == "start")

    def test_alles_neu_am_selben_platz(self):
        self.starten([LAPTOP])
        a = self.core.open_tile("https://a.example/")["id"]
        e = self.core.open_tile(None, art="einstellungen")["id"]
        self.fenster()
        ta, te = self.core.tiles[a], self.core.tiles[e]
        ta.proc.on_url(ta.proc, "https://a.example/seite?x=1")
        platz = {t.id: (t.output, t.slot) for t in (ta, te)}
        alt = [v.proc for v in self.views()]
        fenster = [ta.win, te.win]
        self.core.focus_tile(e)
        seit = len(self.ereignisse)
        self.setzen("100")
        # Alle alten Prozesse enden: Kacheln höflich (Fenster zu, 2 s), Leiste und Suche sofort (eine Sperr-Seite
        # läuft nur, solange gesperrt ist, 3ze)
        self.assertTrue(all(p.stopping for p in alt))
        self.assertEqual([p.polite for p in alt], [2.0, 2.0, 0.0, 0.0])
        self.assertTrue(set(fenster) <= set(self.comp.closed))
        # Die neue Skalierung gilt, bevor ein neuer Prozess startet: der startet erst nach dem Ende des alten
        self.assertEqual(self.ereignisse[seit:], [("skala", "OUT-1", 1.0)])
        self.assertEqual(self.e.bereich_warten(-1, timeout=0)["bereich"], "darstellung")
        self.enden()
        self.assertEqual(self.neu_gestartet(seit), sorted(["shell-OUT-1", "suche", "tile-%s-2" % a,
                                                           "sys-einstellungen-%s" % e]))
        self.assertEqual(ta.proc.url, "https://a.example/seite?x=1")        # wie F5: die aktuelle Adresse
        self.assertEqual(sorted(self.core.tiles), sorted([a, e]))
        self.assertEqual({t.id: (t.output, t.slot) for t in (ta, te)}, platz)
        self.assertEqual(self.core.focused_tile, e)
        self.assertFalse(any(v.neustart for v in self.views()))
        self.fenster()
        self.assertTrue(all(v.win is not None for v in self.views()))
        # Die Leiste startet gleich in der neuen Breite (logische Pixel bei 100 %)
        self.assertEqual(self.core.shells["OUT-1"].proc.startgroesse[0], 2560)

    def test_offene_suche_zu_hinweis_weg(self):
        self.starten([LAPTOP])
        self.core.open_search()
        self.comp.kein_fokus = lambda pid: None
        self.core.hinweis_url = lambda version: "http://127.0.0.1:7777/hinweis#token=h"
        self.assertTrue(self.core.hinweis_zeigen("0.2.0"))
        hinweis = self.procs[-1]
        seit = len(self.ereignisse)
        self.setzen("100")
        self.assertFalse(self.core.suche.offen)
        self.assertIsNone(self.core.hinweis_view)
        self.assertTrue(hinweis.stopping)
        self.enden()
        self.assertNotIn("hinweis", self.neu_gestartet(seit))                # die Nachricht steht in der Inbox
        self.assertIn("suche", self.neu_gestartet(seit))

    def test_gesperrt_bleibt_alles_verdeckt(self):
        self.starten([LAPTOP])
        self.core.open_tile("https://a.example/")
        self.fenster()
        self.core.sperren()
        self.e.groesse_setzen(100)
        self.enden()
        self.fenster()
        sperre = self.core.sperre_view
        self.assertTrue(self.core.gesperrt)
        self.assertEqual(self.comp.shown, {sperre.win: (0, 0, 2560, 1600)})  # nur die neue Sperr-Seite, ganz

    def test_in_derselben_stufe_startet_nichts_neu(self):
        self.starten([LAPTOP])
        self.core.open_tile("https://a.example/")
        self.fenster()
        self.setzen("150")
        self.assertFalse(any(p.stopping for p in self.procs))
        self.assertIsNone(self.e.bereich_warten(-1, timeout=0)["bereich"])

    def test_kachel_startet_schon_neu(self):
        # Eine Kachel, die schon neu startet (hier: alle Anmeldungen entfernt), startet genau einmal neu
        self.starten([LAPTOP])
        a = self.core.open_tile("https://a.example/")["id"]
        self.fenster()
        self.assertEqual(self.core.web_neu_starten(), 1)
        seit = len(self.ereignisse)
        self.setzen("100")
        self.enden()
        self.assertEqual(self.neu_gestartet(seit).count("tile-%s-2" % a), 1)
        self.assertNotIn("tile-%s-3" % a, self.neu_gestartet(seit))

    def test_getrennte_ausgabe_keine_leiste(self):
        self.starten([LAPTOP, SCHIRM])
        seit = len(self.ereignisse)
        self.setzen("100")
        self.comp._outputs.remove(SCHIRM)
        self.core.sync_outputs()
        self.enden()
        self.assertNotIn("shell-OUT-2", self.neu_gestartet(seit))
        self.assertIn("shell-OUT-1", self.neu_gestartet(seit))


if __name__ == "__main__":
    unittest.main()
