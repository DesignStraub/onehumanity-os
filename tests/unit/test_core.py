"""Kern-Logik mit einem Schein-Compositor (ohne Sway, ohne VM)."""
import contextlib
import itertools
import unittest
from unittest import mock

from onehumanity_os.compositor import Compositor, Output
from onehumanity_os.core import BAR_HEIGHT, ApiError, Core

_pids = itertools.count(1000)


class FakeProc:
    def __init__(self, key, url, bg, on_exit, on_url=None):
        self.key, self.url, self.on_exit, self.on_url = key, url, on_exit, on_url
        self.bg = bg
        self.pid = None
        self.stopping = False
        self.polite = None
        self.leiste = None       # Leiste als Ebene: Name der Ausgabe (setzt der Kern)
        self.befehle = []        # leiste_befehl: True = Tastatur holen, False = abgeben
        self.gesendet = []       # leiste_senden: Befehlsbytes (Patch 0009: Ebene o/u und Eingabe z/v)

    def start(self):
        self.pid = next(_pids)

    def leiste_befehl(self, holen):
        if self.leiste is None or self.pid is None or self.stopping:
            return False
        self.befehle.append(holen)
        return True

    def leiste_senden(self, befehle):
        if self.leiste is None or self.pid is None or self.stopping:
            return False
        self.gesendet.append(befehle)
        return True

    def stop(self, polite=0.0, grace=3.0):
        self.stopping = True
        self.polite = polite

    def warten(self, timeout):
        return self.stopping


class FakeComp(Compositor):
    def __init__(self, outputs):
        self._outputs = list(outputs)
        self.shown = {}      # win -> rect
        self.hidden = set()
        self.unsichtbar = set()  # Fenster mit Deckkraft 0 (Vorschlag 10)
        self.focused = None
        self.closed = []
        self.appearance = None
        self.keyboard = None
        self.power = []      # bildschirme_an(True/False), in Reihenfolge
        self.folge = []      # ("zeigen"|"unsichtbar"|"verstecken", win) in Reihenfolge

    def set_appearance(self, bg, akzent):
        self.appearance = (bg, akzent)

    def set_keyboard(self, layout):
        self.keyboard = layout

    def bildschirme_an(self, an):
        self.power.append(an)

    def outputs(self):
        return sorted(self._outputs, key=lambda o: (o.x, o.y))

    def show(self, win, rect, frame=False, unsichtbar=False):
        self.hidden.discard(win)
        self.shown[win] = tuple(rect)
        if unsichtbar:
            self.unsichtbar.add(win)
        else:
            self.unsichtbar.discard(win)
        self.folge.append(("unsichtbar" if unsichtbar else "zeigen", win))

    def hide(self, win):
        self.hidden.add(win)
        self.shown.pop(win, None)
        self.folge.append(("verstecken", win))

    def focus(self, win):
        self.focused = win

    def close(self, win):
        self.closed.append(win)

    def geometrien(self):
        g = {w: None for w in self.hidden}
        g.update(self.shown)
        return g


OUT1 = Output("OUT-1", 0, 0, 1280, 800, True)
OUT2 = Output("OUT-2", 1280, 0, 1280, 800, False)


class Base(unittest.TestCase):
    def setUp(self):
        self.comp = FakeComp([OUT1])
        self.procs = []
        self._win = itertools.count(1)

        def make(key, url, bg, on_exit, on_url=None):
            p = FakeProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p

        self.core = Core(self.comp, make, 7777, lambda o: "http://127.0.0.1:7777/#token=x&output=" + o)
        self.core.sync_outputs()
        self.map_all()

    def map_all(self):
        """Simuliert: jeder gestartete Prozess bekommt ein Fenster."""
        known = {t.proc.pid for t in self.core.tiles.values() if t.win is not None}
        known |= {s.proc.pid for s in self.core.shells.values() if s.win is not None}
        if self.core.suche is not None and self.core.suche.win is not None:
            known.add(self.core.suche.proc.pid)
        for p in self.procs:
            if p.pid not in known and not p.stopping:
                self.core.on_window_new(next(self._win), p.pid)

    def open(self, url, **kw):
        r = self.core.open_tile(url, **kw)
        self.map_all()
        return r["id"]

    @contextlib.contextmanager
    def ohne_wachsen(self):
        """Ein Fenster ohne freies Feld kommt auf einen weiteren Desktop, ohne dass die Aufteilung wächst. So bauen die
        Tests der Desktops ihre Lage: Bis zum 21.12. (PLAN.md 3zj) geschah das bei jedem Öffnen ohne „+“, heute in
        eigenen Layouts, mit vollen Neunteln oder auf zu kleinen Bildschirmen. Für die Desktops ist der Weg gleich."""
        with mock.patch.object(self.core, "_wachsen", return_value=False):
            yield

    def rect(self, tid):
        return self.comp.shown.get(self.core.tiles[tid].win)

    def visible_rects(self):
        return [r for w, r in self.comp.shown.items() if r[3] != BAR_HEIGHT]


class OpenAndLayout(Base):
    def test_shell_bar_per_output(self):
        shells = [r for r in self.comp.shown.values() if r[3] == BAR_HEIGHT]
        self.assertEqual(shells, [(0, 800 - BAR_HEIGHT, 1280, BAR_HEIGHT)])  # Leiste unten

    def test_next_free_slot_and_desktops(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.assertEqual(self.rect(a), (0, 0, 640, 748))
        self.assertEqual(self.rect(b), (640, 0, 640, 748))
        # Dritte Kachel in "Hälften": Die Aufteilung wächst (seit 21.12., 3zj), das Neue kommt in die Mitte
        c = self.open("https://c.example/")
        self.assertEqual(self.core.layouts["OUT-1"], "columns")
        self.assertEqual([self.rect(t) for t in (a, c, b)],
                         [(0, 0, 426, 748), (426, 0, 427, 748), (853, 0, 427, 748)])
        # Kann sie nicht wachsen: eigener Desktop in der Einzelansicht, der sichtbar wird
        with self.ohne_wachsen():
            d = self.open("https://d.example/")
        self.assertEqual(self.rect(d), (0, 0, 1280, 748))
        for t in (a, b, c):
            self.assertIn(self.core.tiles[t].win, self.comp.hidden)
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual((o["seite"], [x["layout"] for x in o["seiten"]]), (1, ["columns", "full"]))

    def test_bad_url_rejected(self):
        for url in ("file:///etc/passwd", "javascript:alert(1)", "http://127.0.0.1:7777/"):
            with self.assertRaises(ApiError) as e:
                self.core.open_tile(url)
            self.assertEqual(e.exception.code, "bad_url")
        self.assertEqual(self.core.tiles, {})

    def test_layout_switch(self):
        ids = [self.open("https://%s.example/" % c) for c in "ab"]
        self.core.set_layout("OUT-1", "quarters")
        self.assertEqual(self.rect(ids[0]), (0, 0, 640, 374))
        with self.assertRaises(ApiError):
            self.core.set_layout("OUT-1", "hexagon")


class ErsteShell(Base):
    def test_bei_erster_shell_genau_einmal(self):
        aufrufe = []
        self.core.bei_erster_shell.append(lambda: aufrufe.append(1))
        self.core.bei_erster_shell.append(lambda: 1 / 0)        # Fehler darf die Anfrage nicht stören
        self.core.note_shell_request()
        self.core.note_shell_request()
        self.assertEqual(aufrufe, [1])
        self.assertIsNotNone(self.core.first_shell_request)


class Popup(Base):
    def test_zweites_fenster_einer_kachel_wird_geschlossen(self):
        a = self.open("https://a.example/")
        win = self.core.tiles[a].win
        rect = self.rect(a)
        self.core.on_window_new(999, self.core.tiles[a].proc.pid)
        self.assertEqual(self.comp.closed, [999])
        self.assertEqual(self.core.tiles[a].win, win)
        self.assertEqual(self.rect(a), rect)
        self.assertNotIn(999, self.comp.shown)


class TwoOutputs(Base):
    def setUp(self):
        Base.setUp(self)
        self.comp._outputs.append(OUT2)
        self.core.on_outputs_changed()
        self.map_all()

    def test_second_shell(self):
        shells = sorted(r for r in self.comp.shown.values() if r[3] == BAR_HEIGHT)
        self.assertEqual(shells, [(0, 748, 1280, 52), (1280, 748, 1280, 52)])

    def test_open_on_output_and_move(self):
        a = self.open("https://a.example/", output="OUT-2")
        self.assertEqual(self.rect(a), (1280, 0, 640, 748))
        self.core.move_tile(a, direction="other-output")
        self.assertEqual(self.core.tiles[a].output, "OUT-1")
        self.assertEqual(self.rect(a), (0, 0, 640, 748))
        self.assertEqual(self.core.layouts["OUT-2"], "full")      # leer: höchstens ein Plus (3zj)
        self.core.set_layout("OUT-2", "halves")
        self.core.move_tile(a, output="OUT-2", slot=1)
        self.assertEqual(self.rect(a), (1920, 0, 640, 748))
        self.assertEqual(self.core.layouts["OUT-1"], "full")

    def test_move_next_walks_all_fields(self):
        a = self.open("https://a.example/")
        seen = []
        for _ in range(4):
            self.core.move_tile(a, direction="next")
            t = self.core.tiles[a]
            seen.append((t.output, t.slot))
        self.assertEqual(seen, [("OUT-1", 1), ("OUT-2", 0), ("OUT-2", 1), ("OUT-1", 0)])

    def test_unplug_stacks_as_desktops_and_returns(self):
        a = self.open("https://a.example/", output="OUT-1")
        b = self.open("https://b.example/", output="OUT-2")
        c = self.open("https://c.example/", output="OUT-2")
        shell2 = self.core.shells["OUT-2"].proc
        self.comp._outputs.remove(OUT2)
        self.core.on_outputs_changed()
        self.assertTrue(shell2.stopping)
        self.assertEqual({t.output for t in self.core.tiles.values()}, {"OUT-1"})
        # Reihenfolge a, b, c in "Hälften": Desktop 1 = a + b, Desktop 2 = c (Einzelansicht)
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual([x["kacheln"] for x in o["seiten"]], [[a, b], [c]])
        self.assertEqual(len(set(self.visible_rects())), len(self.visible_rects()))
        self.core.seite_wechseln("OUT-1", nummer=2)
        self.assertEqual(self.rect(c), (0, 0, 1280, 748))
        # Ausgabe kommt zurück: b und c kehren heim
        self.comp._outputs.append(OUT2)
        self.core.on_outputs_changed()
        self.map_all()
        self.assertEqual(self.core.tiles[b].output, "OUT-2")
        self.assertEqual(self.core.tiles[c].output, "OUT-2")
        self.assertEqual(self.rect(b), (1280, 0, 640, 748))
        self.assertEqual(self.rect(a), (0, 0, 640, 748))

    def test_unplug_all_but_one_with_full_layout(self):
        self.core.set_layout("OUT-1", "full")
        a = self.open("https://a.example/", output="OUT-1")
        b = self.open("https://b.example/", output="OUT-2")
        self.comp._outputs.remove(OUT2)
        self.core.on_outputs_changed()
        hidden = [t for t in (a, b) if self.core.tiles[t].win in self.comp.hidden]
        self.assertEqual(len(hidden), 1)

    def test_unknown_window_is_closed(self):
        self.core.on_window_new(999, 424242)
        self.assertIn(999, self.comp.closed)


class Workspace(Base):
    def test_load_replaces_tiles_and_missing_output_falls_back(self):
        self.open("https://old.example/")
        ws = {"version": 1, "outputs": [
            {"name": "OUT-1", "layout": "quarters", "tiles": [{"url": "https://a.example/", "slot": 3}]},
            {"name": "GONE", "layout": "halves", "tiles": [{"url": "https://b.example/", "slot": 1}]},
        ]}
        self.core.load_workspace(ws)
        self.map_all()
        urls = sorted(t.url for t in self.core.tiles.values())
        self.assertEqual(urls, ["https://a.example/", "https://b.example/"])
        self.assertEqual({t.output for t in self.core.tiles.values()}, {"OUT-1"})
        b = [t for t in self.core.tiles.values() if t.url.startswith("https://b")][0]
        self.assertEqual(b.home_output, "GONE")
        self.assertEqual(self.core.layouts["OUT-1"], "quarters")


class CurrentUrlTest(Base):
    def test_navigation_wird_uebernommen(self):
        tid = self.open("https://a.example/start")
        t = self.core.tiles[tid]
        v = self.core.version
        t.proc.on_url(t.proc, "https://a.example/weiter?x=1")
        tile = self.core.snapshot()["outputs"][0]["tiles"][0]
        self.assertEqual(tile["url"], "https://a.example/start")
        self.assertEqual(tile["current_url"], "https://a.example/weiter?x=1")
        self.assertGreater(self.core.version, v)

    def test_ungueltige_urls_werden_ignoriert(self):
        tid = self.open("https://a.example/start")
        t = self.core.tiles[tid]
        for bad in ("about:blank", "file:///etc/passwd", "javascript:alert(1)", "http://127.0.0.1:7777/api/state",
                    "data:text/html,x"):
            t.proc.on_url(t.proc, bad)
        self.assertEqual(self.core.tiles[tid].current_url, "https://a.example/start")

    def test_active_tile(self):
        with self.assertRaises(ApiError) as cm:
            self.core.active_tile()
        self.assertEqual(cm.exception.code, "no_tile")
        tid = self.open("https://a.example/")
        self.assertEqual(self.core.active_tile()["id"], tid)



class FokusBeimErscheinen(Base):
    def test_spaet_erscheinende_kachel_stiehlt_keinen_fokus(self):
        ra = self.core.open_tile("https://a.example/")
        rb = self.core.open_tile("https://b.example/")
        b = self.core.tiles[rb["id"]]
        a = self.core.tiles[ra["id"]]
        self.core.on_window_new(901, b.proc.pid)   # B erscheint zuerst
        self.core.on_window_focus(901)
        self.core.on_window_new(902, a.proc.pid)   # A erscheint später; Sway würde A fokussieren
        self.assertEqual(self.comp.focused, 901)
        self.assertEqual(self.core.focused_tile, rb["id"])


class Suche(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()
        self.v = self.core.suche

    def test_startet_versteckt_mit_transparentem_hintergrund(self):
        self.assertIn(self.v.win, self.comp.hidden)
        p = [x for x in self.procs if x.key == "suche"][0]
        self.assertTrue(p.url.endswith("#token=s"))

    def test_oeffnet_ueber_der_aktiven_kachel(self):
        a = self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.focus_tile(a)
        r = self.core.open_search()
        self.assertTrue(r["offen"])
        self.assertEqual(self.comp.shown[self.v.win], self.rect(a))
        self.assertEqual(self.comp.focused, self.v.win)
        self.assertTrue(self.core.snapshot()["suche_offen"])

    def test_ohne_kachel_ueber_der_flaeche(self):
        self.core.open_search()
        self.assertEqual(self.comp.shown[self.v.win], (0, 0, 1280, 800 - BAR_HEIGHT))

    def test_schliessen_gibt_fokus_zurueck(self):
        a = self.open("https://a.example/")
        self.core.open_search()
        self.core.close_search()
        self.assertIn(self.v.win, self.comp.hidden)
        self.assertEqual(self.comp.focused, self.core.tiles[a].win)
        self.assertFalse(self.core.snapshot()["suche_offen"])

    def test_fokusverlust_schliesst(self):
        a = self.open("https://a.example/")
        self.core._neue_fenster.clear()   # Fenster ist nicht eben erst erschienen: Fokus = Klick des Nutzers
        self.core.open_search()                  # mit der Tastatur (Super+Leertaste): kein Aufschub
        self.core.on_window_focus(self.core.tiles[a].win)
        self.assertFalse(self.v.offen)
        self.assertIn(self.v.win, self.comp.hidden)

    def test_fokus_gleich_nach_dem_oeffnen_schliesst_nicht(self):
        # VM-Befund 10.12.: Klick mit der Maus auf „+“ in der Leiste (Ebene). Der Klick gab ihr die Tastatur; zeigt der
        # Daemon die Suche, gibt Sway den Fokus erst dem Fenster zurück, das ihn vorher hatte.
        a = self.open("https://a.example/")
        self.core._neue_fenster.clear()
        self.core.neues_fenster("OUT-1")
        self.core.on_window_focus(self.core.tiles[a].win)
        self.assertTrue(self.v.offen, "Suche bleibt offen")
        self.assertEqual(self.comp.focused, self.v.win, "Fokus zurück auf der Suche")
        self.assertEqual(self.core.focused_tile, a)
        self.core._auto_fokus_bis = 0
        self.core.on_window_focus(self.core.tiles[a].win)   # später: echter Klick auf die Kachel
        self.assertFalse(self.v.offen)

    def test_freies_feld_aus_der_leiste_ebenso(self):
        a = self.open("https://a.example/")
        self.core._neue_fenster.clear()
        self.core.set_layout("OUT-1", "halves")
        self.core.feld_suche("OUT-1", 1)                    # Klick auf das freie Feld rechts in der Leiste
        self.core.on_window_focus(self.core.tiles[a].win)
        self.assertTrue(self.v.offen)

    def test_fokus_nach_fenster_zu_schliesst_die_suche_nicht(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core._neue_fenster.clear()
        self.core.open_search()
        self.core.on_window_close(self.core.tiles[b].win)   # Sway fokussiert danach selbst A
        self.core.on_window_focus(self.core.tiles[a].win)
        self.assertTrue(self.v.offen)
        self.core._auto_fokus_bis = 0
        self.core.on_window_focus(self.core.tiles[a].win)   # später: echter Klick
        self.assertFalse(self.v.offen)

    def test_neues_fenster_schliesst_die_suche_nicht(self):
        # Kachel angefordert, Suche geöffnet, dann erst erscheint das Fenster (Sway fokussiert es selbst)
        self.open("https://a.example/")
        self.core.open_tile("https://b.example/")
        self.core.open_search()
        self.comp.focused = None
        self.map_all()
        neu = [t for t in self.core.tiles.values() if t.url.startswith("https://b.")][0]
        self.core.on_window_focus(neu.win)
        self.assertTrue(self.v.offen, "Suche bleibt offen")
        self.assertEqual(self.comp.focused, self.v.win, "Fokus zurück auf der Suche")
        self.assertEqual(self.core.focused_tile, neu.id, "nach dem Schließen gehört der Fokus der neuen Kachel")
        self.core.close_search()
        self.assertEqual(self.comp.focused, neu.win)

    def test_eigener_fokus_schliesst_nicht(self):
        self.core.open_search()
        self.core.on_window_focus(self.v.win)
        self.assertTrue(self.v.offen)

    def test_umschalten_und_warten(self):
        self.assertEqual(self.core.wait_search(0, timeout=0)["seq"], 0)
        self.core.toggle_search()
        self.assertEqual(self.core.wait_search(0, timeout=0), {"seq": 1, "offen": True, "frei": False})
        self.core.toggle_search()
        self.assertFalse(self.v.offen)
        self.assertEqual(self.core.wait_search(1, timeout=0), {"seq": 2, "offen": False, "frei": False})

    def test_absturz_startet_neu(self):
        old = self.v.proc
        old.proc = type("P", (), {"returncode": -11})()
        self.core._on_process_exit(old)
        self.assertIsNot(self.core.suche.proc, old)

    def test_nicht_bereit(self):
        self.v.win = None
        with self.assertRaises(ApiError):
            self.core.open_search()


if __name__ == "__main__":
    unittest.main()
