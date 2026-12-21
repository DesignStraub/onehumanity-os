"""Desktops: mehr Kacheln, als das Layout Felder hat (reine Funktion und Kern)."""
import time
import unittest
from unittest import mock

from onehumanity_os import layout as L
from onehumanity_os import schema
from onehumanity_os.core import ApiError
from onehumanity_os.workspace import Workspaces
from tests.unit.test_core import OUT1, OUT2, Base

AREA = (0, 0, 1280, 748)
VOLL = (0, 0, 1280, 748)
LINKS, RECHTS = (0, 0, 640, 748), (640, 0, 640, 748)


class Seiten(unittest.TestCase):
    def test_regel(self):
        self.assertEqual(L.seiten("halves", 0), [("halves", [])])
        self.assertEqual(L.seiten("halves", 2), [("halves", [0, 1])])
        self.assertEqual(L.seiten("halves", 3), [("halves", [0, 1]), ("full", [2])])
        self.assertEqual(L.seiten("halves", 4), [("halves", [0, 1]), ("halves", [2, 3])])
        self.assertEqual(L.seiten("halves", 5), [("halves", [0, 1]), ("halves", [2, 3]), ("full", [4])])
        # Beispiel aus dem Auftrag: 4 Kacheln, Layout mit 3 Feldern -> Rest als Einzelansicht
        self.assertEqual(L.seiten("columns", 4), [("columns", [0, 1, 2]), ("full", [3])])
        # Rest von mehr als einer Kachel: je ein eigener Desktop
        self.assertEqual(L.seiten("quarters", 6), [("quarters", [0, 1, 2, 3]), ("full", [4]), ("full", [5])])
        # Weniger Kacheln als Felder: ein Desktop, Felder bleiben frei
        self.assertEqual(L.seiten("quarters", 3), [("quarters", [0, 1, 2])])
        self.assertEqual(L.seiten("full", 3), [("full", [0]), ("full", [1]), ("full", [2])])
        for bad in (-1, 1.5, True, "2"):
            with self.assertRaises(ValueError):
                L.seiten("halves", bad)

    def test_felder_vorschau(self):
        e = [("a", 0), ("b", 1), ("c", 2), ("d", 3), ("e", 4)]
        # der Desktop mit der aktiven Kachel; ohne sie, oder läge sie allein auf einem Rest-Desktop, der erste
        self.assertEqual(L.felder_vorschau("halves", e, "d"), ["c", "d"])
        self.assertEqual(L.felder_vorschau("halves", e, None), ["a", "b"])
        self.assertEqual(L.felder_vorschau("halves", e, "e"), ["a", "b"])
        self.assertEqual(L.felder_vorschau("columns", e, "e"), ["a", "b", "c"])
        self.assertEqual(L.felder_vorschau("full", e, "e"), ["e"])
        # Passen alle auf einen Desktop: freie Felder sind None, gemerkte Felder zählen (wie in anordnen)
        self.assertEqual(L.felder_vorschau("quarters", [("a", 0), ("b", 3)], "a"), ["a", None, None, "b"])
        self.assertEqual(L.felder_vorschau("quarters", [("a", 0), ("b", 0)], "a"), ["a", "b", None, None])
        self.assertEqual(L.felder_vorschau("halves", [("a", 5)], None), ["a", None])
        self.assertEqual(L.felder_vorschau("halves", [], None), [None, None])
        for lay in L.LAYOUT_NAMES:
            self.assertEqual(len(L.felder_vorschau(lay, e, "c")), L.slot_count(lay))

    def test_jede_kachel_genau_einmal(self):
        for lay in L.LAYOUT_NAMES:
            for n in range(0, 17):
                pos = [p for _l, ps in L.seiten(lay, n) for p in ps]
                self.assertEqual(pos, list(range(n)), (lay, n))

    def test_anordnen(self):
        place, teile, seite = L.anordnen("halves", AREA, [("a", 0), ("b", 1), ("c", 2)], seite=1)
        self.assertEqual(seite, 1)
        self.assertEqual(place["c"], L.Platz(L.Rect(*VOLL), 0, True, 1))
        self.assertEqual(place["a"], L.Platz(L.Rect(*LINKS), 0, False, 0))
        # Seite außerhalb wird begrenzt
        self.assertEqual(L.anordnen("halves", AREA, [("a", 0)], seite=7)[2], 0)
        # Ein Desktop: Position = Feld, freie Felder dazwischen bleiben frei
        place, _t, _s = L.anordnen("quarters", AREA, [("a", 0), ("b", 3)])
        self.assertEqual((place["a"].slot, place["b"].slot), (0, 3))
        self.assertEqual(place["b"].rect, L.Rect(640, 374, 640, 374))


class Kern(Base):
    def ids(self, n):
        # Desktops wie in einem Layout, das nicht wächst (Base.ohne_wachsen): fünf in Hälften [a b] [c d] [e]
        with self.ohne_wachsen():
            return [self.open("https://%s.example/" % c) for c in "abcdefgh"[:n]]

    def out(self):
        return self.core.snapshot()["outputs"][0]

    def sichtbar(self):
        return sorted(t["id"] for t in self.out()["tiles"] if t["visible"])

    def frist_vorbei(self, tid):
        """Das Fenster der Kachel kam in DESKTOP_WARTET_S nicht: der Timer läuft ab."""
        self.core.tiles[tid].desktop_bis = 0.0
        if self.core._desktop_timer is not None:
            self.core._desktop_timer.cancel()
        self.core._desktop_ablauf()

    def test_fuenf_kacheln_haelften(self):
        a, b, c, d, e = self.ids(5)
        o = self.out()
        self.assertEqual([s["kacheln"] for s in o["seiten"]], [[a, b], [c, d], [e]])
        self.assertEqual([s["layout"] for s in o["seiten"]], ["halves", "halves", "full"])
        self.assertEqual((o["seite"], self.sichtbar()), (2, [e]))       # zuletzt geöffnete ist sichtbar
        self.assertEqual(self.rect(e), VOLL)
        # Nie zwei sichtbare Fenster übereinander
        self.assertEqual(len(set(self.visible_rects())), len(self.visible_rects()))

    def test_seite_wechseln(self):
        a, b, c, d, e = self.ids(5)
        r = self.core.seite_wechseln(None, schritt=1)                    # ringsum: nach 3 kommt 1
        self.assertEqual((r["seite"], r["seiten"]), (1, 3))
        self.assertEqual(self.sichtbar(), sorted([a, b]))
        self.assertEqual(self.core.focused_tile, a)
        self.assertEqual((self.rect(a), self.rect(b)), (LINKS, RECHTS))
        self.core.seite_wechseln(None, schritt=-1)
        self.assertEqual(self.sichtbar(), [e])
        self.core.seite_wechseln(None, nummer=2)
        self.assertEqual(self.sichtbar(), sorted([c, d]))
        for bad in (0, 4, True):
            with self.assertRaises(ApiError):
                self.core.seite_wechseln(None, nummer=bad)
        # Kachel auf einem anderen Desktop fokussieren zeigt deren Desktop
        self.core.focus_tile(e)
        self.assertEqual(self.sichtbar(), [e])
        # kachel.wechseln (Super+Tab) = nächster Desktop
        self.core.cycle_tab("focused")
        self.assertEqual(self.sichtbar(), sorted([a, b]))

    def test_layoutwechsel_behaelt_aktive_kachel_im_blick(self):
        a, b, c, d, e = self.ids(5)
        self.core.focus_tile(d)
        self.core.set_layout("OUT-1", "columns")      # [a b c] [d] [e]
        self.assertEqual([s["kacheln"] for s in self.out()["seiten"]], [[a, b, c], [d], [e]])
        self.assertEqual(self.sichtbar(), [d])
        self.core.set_layout("OUT-1", "quarters")     # [a b c d] [e]
        self.assertEqual(self.sichtbar(), sorted([a, b, c, d]))
        self.core.set_layout("OUT-1", "full")
        self.assertEqual(len(self.out()["seiten"]), 5)
        self.assertEqual(self.sichtbar(), [d])

    def test_vorschau_trifft_den_wechsel(self):
        """Vorschau in der Leiste (7.12.): Nach dem Wechsel liegt im sichtbaren Desktop genau, was sie zeigte."""
        a, b, c, d, e = self.ids(5)
        self.core.focus_tile(d)
        v = self.out()["vorschau"]
        self.assertEqual(sorted(v), sorted(L.namen()))
        self.assertEqual((v["quarters"], v["halves"], v["full"]), ([a, b, c, d], [c, d], [d]))
        self.assertEqual(v["columns"], [a, b, c])          # d läge allein: gezeigt wird der erste Desktop
        geprueft = 0
        for lay in L.LAYOUT_NAMES:
            vorher = self.out()["vorschau"][lay]
            self.core.set_layout("OUT-1", lay)
            o = self.out()
            if o["seiten"][o["seite"]]["layout"] != lay:
                continue
            felder = [None] * L.slot_count(lay)
            for t in o["tiles"]:
                if t["visible"]:
                    felder[t["slot"]] = t["id"]
            self.assertEqual(felder, vorher, lay)
            geprueft += 1
        self.assertGreaterEqual(geprueft, 3)

    def test_sways_fokus_waehrend_kachel_startet(self):
        """VM-Befund (G1): D geöffnet, sein Fenster fehlt noch; Sway fokussiert C, weil A und B in den
        Scratchpad gehen. Das ändert die Wahl nicht: nach dem Layoutwechsel ist D sichtbar, nicht C."""
        a, b, c = self.ids(3)
        self.core.seite_wechseln(None, nummer=1)                 # [a b] sichtbar, Fokus a
        d = self.core.open_tile("https://d.example/")["id"]      # [a b] [c d], Fenster von d fehlt
        self.assertEqual((self.core.focused_tile, self.sichtbar()), (d, sorted([a, b])))   # wartet aufs Fenster
        self.frist_vorbei(d)                                       # es kommt nicht: Desktop von d wird sichtbar
        self.assertEqual(self.sichtbar(), sorted([c, d]))
        self.core.on_window_focus(self.core.tiles[c].win)         # Sways eigener Fokus
        self.assertEqual(self.core.focused_tile, d)
        self.core.set_layout("OUT-1", "columns")                  # [a b c] [d]
        self.assertEqual([s["kacheln"] for s in self.out()["seiten"]], [[a, b, c], [d]])
        self.assertEqual(self.sichtbar(), [d])
        self.map_all()                                             # das Fenster von d erscheint
        self.assertEqual((self.core.focused_tile, self.comp.focused), (d, self.core.tiles[d].win))

    def test_neuer_desktop_erst_mit_fenster(self):
        """Befund 6.12.: Eine Kachel auf einem neuen Desktop machte den Bildschirm schwarz, bis ihr Fenster erschien
        (0,3 bis 0,45 s; die alten Fenster waren sofort versteckt). Jetzt bleibt der alte Desktop so lange sichtbar,
        und der Wechsel geschieht mit dem Fenster in einem Schritt."""
        a, b = self.ids(2)
        with self.ohne_wachsen():
            c = self.core.open_tile("https://c.example/")["id"]  # [a b] [c], Fenster von c fehlt
        self.assertEqual((self.core.focused_tile, self.out()["seite"]), (c, 0))
        self.assertEqual((self.rect(a), self.rect(b)), (LINKS, RECHTS))
        self.assertIsNotNone(self.core._desktop_timer)
        self.map_all()                                             # das Fenster erscheint
        self.assertEqual((self.out()["seite"], self.sichtbar(), self.rect(c)), (1, [c], VOLL))
        self.assertTrue({self.core.tiles[a].win, self.core.tiles[b].win} <= self.comp.hidden)
        self.assertEqual(self.comp.focused, self.core.tiles[c].win)
        self.assertIsNone(self.core._desktop_timer)               # abgestellt

    def test_erst_zeigen_dann_verstecken(self):
        """Sway wendet Befehle der Reihe nach an und wartet beim Zeigen in neuer Größe auf das neu gezeichnete
        Fenster. Darum zeigt _apply erst die neuen Fenster und versteckt danach die alten (sonst schwarz dazwischen)."""
        a, b = self.ids(2)
        with self.ohne_wachsen():
            c = self.core.open_tile("https://c.example/")["id"]
        del self.comp.folge[:]
        self.map_all()
        wa, wb, wc = (self.core.tiles[x].win for x in (a, b, c))
        self.assertEqual(self.comp.folge[:3], [("zeigen", wc), ("verstecken", wa), ("verstecken", wb)])
        del self.comp.folge[:]
        self.core.seite_wechseln(None, nummer=1)                   # Super+Tab: ebenso
        self.assertEqual(self.comp.folge[:3], [("zeigen", wa), ("zeigen", wb), ("verstecken", wc)])

    def test_desktop_wartet_nicht_ewig(self):
        a, b = self.ids(2)
        with self.ohne_wachsen():
            c = self.core.open_tile("https://c.example/")["id"]
        self.frist_vorbei(c)                                       # Fenster kam nicht: Desktop von c ohne Fenster
        self.assertEqual((self.out()["seite"], self.sichtbar()), (1, [c]))
        self.assertTrue({self.core.tiles[a].win, self.core.tiles[b].win} <= self.comp.hidden)
        self.map_all()                                             # spätes Fenster
        self.assertEqual((self.rect(c), self.comp.focused), (VOLL, self.core.tiles[c].win))

    def test_desktop_timer_holt_den_wechsel_nach(self):
        a, b = self.ids(2)
        with mock.patch("onehumanity_os.core.DESKTOP_WARTET_S", 0.05), self.ohne_wachsen():
            c = self.core.open_tile("https://c.example/")["id"]
        bis = time.monotonic() + 3.0
        while self.out()["seite"] != 1 and time.monotonic() < bis:
            time.sleep(0.02)
        self.assertEqual((self.out()["seite"], self.sichtbar()), (1, [c]))
        self.assertIsNone(self.core._desktop_timer)

    def test_gewaehlte_kachel_mit_fenster_wechselt_sofort(self):
        a, b, c = self.ids(3)                                      # [a b] [c], c sichtbar
        self.core.focus_tile(a)
        self.assertEqual((self.out()["seite"], self.sichtbar()), (0, sorted([a, b])))
        d = self.core.open_tile("https://d.example/")["id"]      # [a b] [c d]: wartet auf das Fenster von d
        self.core.focus_tile(c)                                    # Wahl einer Kachel mit Fenster: sofort
        self.assertEqual((self.out()["seite"], self.sichtbar()), (1, sorted([c, d])))
        self.map_all()
        self.assertEqual((self.core.focused_tile, self.comp.focused), (c, self.core.tiles[c].win))

    def test_fokus_wartet_nicht_ewig(self):
        self.core.set_layout("OUT-1", "quarters")
        a, b = self.ids(2)
        c = self.core.open_tile("https://c.example/")["id"]      # ein Desktop [a b c], Fenster von c fehlt
        self.core.on_window_focus(self.core.tiles[a].win)
        self.assertEqual(self.core.focused_tile, c)              # noch in der Wartezeit: c bleibt gewählt
        self.core._pending_bis = 0.0                               # Wartezeit vorbei (Fenster kam nie)
        self.core.on_window_focus(self.core.tiles[a].win)         # Klick auf a zählt wieder
        self.assertEqual(self.core.focused_tile, a)
        self.map_all()                                             # spätes Fenster nimmt den Fokus nicht weg
        self.assertEqual((self.core.focused_tile, self.comp.focused), (a, self.core.tiles[a].win))
        self.assertEqual(self.sichtbar(), sorted([a, b, c]))

    def test_schliessen_rueckt_nach(self):
        a, b, c, d, e = self.ids(5)
        self.core.close_tile(e)                        # Einzel-Desktop weg -> Kachel davor bekommt den Fokus
        self.assertEqual([s["kacheln"] for s in self.out()["seiten"]], [[a, b], [c, d]])
        self.assertEqual(self.core.focused_tile, d)
        self.assertEqual(self.sichtbar(), sorted([c, d]))
        self.core.focus_tile(c)
        self.core.close_tile(a)                        # Reihenfolge rückt nach: [b c] [d]
        self.assertEqual([s["kacheln"] for s in self.out()["seiten"]], [[b, c], [d]])
        # Fokus bleibt bei c, und c bleibt sichtbar, obwohl es auf einen anderen Desktop gerückt ist
        self.assertEqual(self.core.focused_tile, c)
        self.assertEqual(self.sichtbar(), sorted([b, c]))
        self.core.close_tile(d)
        self.assertEqual([s["kacheln"] for s in self.out()["seiten"]], [[b, c]])
        self.assertEqual(self.out()["seite"], 0)
        self.core.close_tile(c)
        self.assertEqual((self.core.focused_tile, self.sichtbar()), (b, [b]))

    def test_verschieben_ueber_desktops(self):
        a, b, c = self.ids(3)                          # [a b] [c]
        self.core.move_tile(c, direction="prev")       # c tauscht mit b -> [a c] [b]
        self.assertEqual([s["kacheln"] for s in self.out()["seiten"]], [[a, c], [b]])
        self.assertEqual(self.sichtbar(), sorted([a, c]))   # Desktop folgt der Kachel
        self.assertEqual(self.rect(c), RECHTS)
        self.core.move_tile(a, direction="prev")       # ringsum: a tauscht mit dem letzten (b)
        self.assertEqual([s["kacheln"] for s in self.out()["seiten"]], [[b, c], [a]])

    def test_ein_desktop_freie_felder(self):
        self.core.set_layout(None, "quarters")
        a, b = self.ids(2)
        self.core.move_tile(a, direction="prev")       # ringsum ins letzte (freie) Feld
        st = {t["id"]: t["slot"] for t in self.out()["tiles"]}
        self.assertEqual(st, {a: 3, b: 1})
        c = self.open("https://c.example/")            # neue Kachel: erstes freies Feld
        self.assertEqual({t["id"]: t["slot"] for t in self.out()["tiles"]}, {a: 3, b: 1, c: 0})

    def test_favorit_feld_auf_vollem_desktop(self):
        a, b, c, d = self.ids(4)                       # [a b] [c d], sichtbar: 2
        n = self.core.open_tile("https://n.example/", slot=0)["id"]
        self.map_all()
        # n nimmt Feld 0 des sichtbaren Desktops; c rückt ans Ende (eigener Desktop)
        self.assertEqual([s["kacheln"] for s in self.out()["seiten"]], [[a, b], [n, d], [c]])
        self.assertEqual(self.sichtbar(), sorted([n, d]))
        with self.assertRaises(ApiError):
            self.core.open_tile("https://x.example/", slot=2)

    def test_befehle_und_kuerzel(self):
        from onehumanity_os import commands
        from onehumanity_os.__main__ import bindings
        reg = commands.build(self.core, None, None)
        a, b, c, d, e = self.ids(5)                    # [a b] [c d] [e], sichtbar: 3
        self.assertEqual(reg.call("seite.weiter")["ergebnis"]["seite"], 1)
        self.assertEqual(self.sichtbar(), sorted([a, b]))
        self.assertEqual(reg.call("seite.zurueck")["ergebnis"]["seite"], 3)
        self.assertEqual(reg.call("seite.zeigen", {"nummer": 2, "ausgabe": "OUT-1"})["ergebnis"],
                         {"output": "OUT-1", "seite": 2, "seiten": 3})
        self.assertEqual(self.sichtbar(), sorted([c, d]))
        for bad in ({"nummer": 0}, {"nummer": 4}, {"nummer": "2"}, {"nummer": True}, {}):
            with self.assertRaises(ApiError):
                reg.call("seite.zeigen", bad)
        with self.assertRaises(ApiError):
            reg.call("seite.weiter", {"ausgabe": "GIBTSNICHT"})
        k = dict(bindings())
        for mod in ("Mod4", "Ctrl+Alt"):
            self.assertEqual(k[mod + "+Tab"], ["befehl", "seite.weiter"])
            self.assertEqual(k[mod + "+Shift+Tab"], ["befehl", "seite.zurueck"])

    def test_ohne_kacheln(self):
        r = self.core.seite_wechseln(None, schritt=1)   # ein leerer Desktop: bleibt, kein Fehler
        self.assertEqual((r["seite"], r["seiten"]), (1, 1))
        self.assertIsNone(self.core.focused_tile)

    def test_arbeitsraum_mit_desktops(self):
        a, b, c = self.ids(3)
        ws = Workspaces(self.core, "/nonexistent")
        data = ws.export()
        self.assertEqual([t["slot"] for t in data["outputs"][0]["tiles"]], [0, 1, 2])
        geprueft = schema.validate(data)
        self.core.load_workspace(geprueft)
        self.map_all()
        o = self.out()
        self.assertEqual([[self.core.tiles[k].url for k in s["kacheln"]] for s in o["seiten"]],
                         [["https://a.example/", "https://b.example/"], ["https://c.example/"]])
        # Ältere Datei mit Reitern (gleiches Feld zweimal): Dateireihenfolge bleibt
        alt = {"version": 1, "outputs": [{"name": "OUT-1", "layout": "halves", "tiles": [
            {"url": "https://x.example/", "slot": 1}, {"url": "https://y.example/", "slot": 1},
            {"url": "https://z.example/", "slot": 0}]}]}
        self.core.load_workspace(schema.validate(alt))
        self.map_all()
        urls = [[self.core.tiles[k].url for k in s["kacheln"]] for s in self.out()["seiten"]]
        self.assertEqual(urls, [["https://z.example/", "https://x.example/"], ["https://y.example/"]])


class ZweiAusgaben(Base):
    def setUp(self):
        Base.setUp(self)
        self.comp._outputs.append(OUT2)
        self.core.on_outputs_changed()
        self.map_all()

    def test_seiten_je_ausgabe(self):
        a = self.open("https://a.example/", output="OUT-1")
        b = self.open("https://b.example/", output="OUT-1")
        with self.ohne_wachsen():
            c = self.open("https://c.example/", output="OUT-1")
        x = self.open("https://x.example/", output="OUT-2")
        o1, o2 = self.core.snapshot()["outputs"]
        self.assertEqual(([s["kacheln"] for s in o1["seiten"]], o1["seite"]), ([[a, b], [c]], 1))
        self.assertEqual([s["kacheln"] for s in o2["seiten"]], [[x]])
        self.core.seite_wechseln("OUT-1", nummer=1)
        self.assertEqual(self.core.snapshot()["outputs"][1]["seite"], 0)   # andere Ausgabe unberührt
        self.assertEqual(self.rect(x), (1280, 0, 640, 748))

    def test_ausgabe_trennen_sways_fokus_auf_verdeckter_kachel(self):
        """VM-Befund M5 (Reihenfolge wie von Sway mitgeschrieben): erst die Ausgabe weg, dann fokussiert Sway
        selbst ein Fenster der getrennten Ausgabe, das jetzt auf Desktop 2 liegt. Sichtbar bleibt [a d]."""
        a = self.open("https://a.example/", output="OUT-1")
        b = self.open("https://b.example/", output="OUT-2")
        c = self.open("https://c.example/", output="OUT-2")
        d = self.open("https://d.example/", output="OUT-1")          # zuletzt gewählt
        self.comp._outputs.pop()
        self.core.on_outputs_changed()
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual(([s["kacheln"] for s in o["seiten"]], o["seite"]), ([[a, d], [b, c]], 0))
        self.core.on_window_focus(self.core.tiles[c].win)            # Sways eigener Fokus
        self.core.on_window_focus(self.core.tiles[b].win)
        self.assertEqual(self.core.focused_tile, d)
        self.assertEqual(self.comp.focused, self.core.tiles[d].win)   # Tastatur zurück an d
        self.core._apply("OUT-1")
        self.assertEqual(sorted(t["id"] for t in self.core.snapshot()["outputs"][0]["tiles"] if t["visible"]),
                         sorted([a, d]))
        self.core.on_window_focus(self.core.tiles[a].win)            # Klick auf eine sichtbare Kachel zählt
        self.assertEqual(self.core.focused_tile, a)

    def test_ausgabe_mit_aktiver_kachel_getrennt(self):
        """War die aktive Kachel auf der getrennten Ausgabe, bleibt sie sichtbar (ihr Desktop wird gezeigt)."""
        a = self.open("https://a.example/", output="OUT-1")
        b = self.open("https://b.example/", output="OUT-1")
        x = self.open("https://x.example/", output="OUT-2")           # aktiv
        self.comp._outputs.pop()
        self.core.on_outputs_changed()
        o = self.core.snapshot()["outputs"][0]
        self.assertEqual(([s["kacheln"] for s in o["seiten"]], o["seite"]), ([[a, b], [x]], 1))
        self.assertEqual(self.core.focused_tile, x)

    def test_ziehen_auf_andere_ausgabe_tauscht(self):
        a = self.open("https://a.example/", output="OUT-1")
        x = self.open("https://x.example/", output="OUT-2")
        r = self.core.drop_tile("OUT-1", 100, 100, "OUT-2", 100, 100)
        self.assertEqual((r["moved"], r["getauscht"]), (True, x))
        self.assertEqual((self.core.tiles[a].output, self.core.tiles[x].output), ("OUT-2", "OUT-1"))
        self.assertEqual(self.rect(a), (1280, 0, 640, 748))
        self.assertEqual(self.rect(x), LINKS)


if __name__ == "__main__":
    unittest.main()
