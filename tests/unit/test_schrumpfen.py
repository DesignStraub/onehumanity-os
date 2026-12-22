"""Die Ansicht wächst und schrumpft von selbst (21.12., PLAN.md 3zj; seit 22.12., 3zk, ohne freies Feld): Geht ein
Fenster zu oder auf einen anderen Bildschirm und bleibt dadurch ein Feld frei, wird die Aufteilung die, die genau passt
(layout.geschrumpft und layout.passend, reine Funktionen: test_layout.Schrumpfen und Passend; bei 5 und 7 Fenstern ist
das linke doppelt). Nicht beim Ersetzen, Abmelden und in eigenen Layouts; ein Programm erst, wenn es wirklich endet.
Umgekehrt wächst sie für jedes neue Fenster ohne eigenes Feld (nicht nur nach „+“), bis Neuntel voll sind; erst dann
kommt ein weiterer Desktop."""
import types
import unittest

from onehumanity_os import core as C
from onehumanity_os import layout as L

from .test_core import OUT2, Base
from .test_programmkachel import FalschesProgramm, ProgrammBasis
from .test_verlauf import KernBasis

LINKS = (0, 0, 640, 748)
RECHTS = (640, 0, 640, 748)
GANZ = (0, 0, 1280, 748)
SPALTEN = [(0, 0, 426, 748), (426, 0, 427, 748), (853, 0, 427, 748)]


def art(layout):
    """Layout-Name oder, für eine zusammengelegte Fassung, (Layout der Kette, freie Felder) wie L.zusammen_von."""
    return L.zusammen_von(layout) or layout


class Schliessen(Base):
    def oeffnen(self, layout, n):
        self.core.set_layout("OUT-1", layout)
        return [self.open("https://%s.example/" % chr(97 + i)) for i in range(n)]

    def layout(self):
        return self.core.layouts["OUT-1"]

    def test_bis_voll(self):
        a, b, c, d = self.oeffnen("quarters", 4)
        self.core.close_tile(b)
        self.assertEqual(self.layout(), "columns")                  # seit 22.12. bleibt kein Feld frei
        self.assertEqual([self.rect(t) for t in (a, c, d)], SPALTEN)
        self.core.close_tile(c)
        self.assertEqual(self.layout(), "halves")
        self.assertEqual((self.rect(a), self.rect(d)), (LINKS, RECHTS))
        self.core.close_tile(a)
        self.assertEqual((self.layout(), self.rect(d)), ("full", GANZ))
        self.core.close_tile(d)
        self.assertEqual(self.layout(), "full")                     # leer: ein Plus

    def test_selbst_gewaehlt_bleibt_bis_zum_naechsten_schliessen(self):
        a, b = self.oeffnen("halves", 2)
        self.core.set_layout("OUT-1", "ninths")
        self.assertEqual(self.layout(), "ninths")                   # wählen schrumpft nicht
        self.core.close_tile(b)
        self.assertEqual((self.layout(), self.rect(a)), ("full", GANZ))

    def test_fokus_auf_das_naechste_in_der_reihenfolge(self):
        a, b, c, d, e = self.oeffnen("sixths", 5)
        self.core.focus_tile(b)
        self.core.close_tile(b)
        self.assertEqual(self.layout(), "quarters")
        self.assertEqual(self.core.focused_tile, c)                 # das nach b, nicht das letzte

    def test_drittel_und_eigene_ansicht(self):
        a, b = self.oeffnen("thirds", 2)
        self.core.close_tile(b)
        self.assertEqual((self.layout(), self.rect(a)), ("full", GANZ))     # seit 22.12. schon bei einem freien Feld
        geteilt = L.ansicht(L.RASTER, [(0, 0, 6, 12), (6, 0, 6, 6), (6, 6, 6, 6)])[0]   # rechte Hälfte geteilt
        self.core.set_layout("OUT-1", geteilt)
        b, c = self.open("https://b.example/"), self.open("https://c.example/")
        self.core.close_tile(c)
        self.assertEqual((self.layout(), self.rect(a), self.rect(b)), ("halves", LINKS, RECHTS))
        self.core.close_tile(a)
        self.assertEqual((self.layout(), self.rect(b)), ("full", GANZ))

    def test_eigenes_layout_bleibt(self):
        L.registrieren("Eigene-9", [(0, 0, 6, 12), (6, 0, 6, 4), (6, 4, 6, 4), (6, 8, 6, 4)])
        self.addCleanup(L.entfernen, "Eigene-9")
        a, b, c, d = self.oeffnen("Eigene-9", 4)
        for t in (b, c, d):
            self.core.close_tile(t)
        self.assertEqual(self.layout(), "Eigene-9")

    def test_ersetzen_schrumpft_nicht(self):
        """Was die Suche öffnet, ersetzt die aktive Kachel: Die Zahl der Fenster bleibt, die gewählte Aufteilung auch."""
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()
        a, b = self.oeffnen("quarters", 2)
        self.core.focus_tile(a)
        self.core.open_search()
        n = self.open("https://n.example/")
        self.assertNotIn(a, self.core.tiles)
        self.assertEqual((self.layout(), sorted(self.core.tiles)), ("quarters", sorted([b, n])))

    def test_prozess_endet_von_selbst(self):
        a, b, c = self.oeffnen("columns", 3)
        self.core.close_tile(b)
        self.assertEqual((self.layout(), self.rect(a), self.rect(c)), ("halves", LINKS, RECHTS))
        p = self.core.tiles[c].proc
        p.proc = types.SimpleNamespace(returncode=1)                # wie subprocess.Popen: abgestürzt
        self.core._on_process_exit(p)
        self.assertEqual((self.layout(), self.rect(a)), ("full", GANZ))

    def test_allein_merkt_die_kleinere_aufteilung(self):
        """Super+F zeigt Voll; was danach zurückkommt, schrumpft beim Schließen mit."""
        a, b, c, d = self.oeffnen("quarters", 4)
        self.core.focus_tile(a)
        self.assertTrue(self.core.allein()["allein"])
        self.core.close_tile(b)
        self.core.close_tile(c)
        self.assertEqual((self.layout(), self.core._vor_allein["OUT-1"]), ("full", "halves"))
        self.core.focus_tile(a)
        r = self.core.allein()
        self.assertEqual((r["allein"], self.layout()), (False, "halves"))
        self.assertEqual((self.rect(a), self.rect(d)), (LINKS, RECHTS))

    def test_nicht_beim_anpassen(self):
        a, b, c, d = self.oeffnen("quarters", 4)
        self.core.aufteilung_anpassen("OUT-1")
        self.core.close_tile(b)
        self.core.close_tile(c)
        self.assertEqual(self.layout(), "quarters")
        self.core.aufteilung_abbrechen()
        self.assertEqual(self.layout(), "quarters")                 # erst beim nächsten Schließen
        self.core.close_tile(d)
        self.assertEqual(self.layout(), "full")

    def test_abmelden_schrumpft_nicht(self):
        """Abmelden schließt alle Kacheln; nach dem Entsperren lädt zuletzt.py sie in dieselbe Aufteilung."""
        self.core.sperre_url = lambda: "http://127.0.0.1:7777/sperre#token=p"
        self.oeffnen("quarters", 4)
        self.core.abmelden()
        self.assertEqual((self.layout(), self.core.tiles), ("quarters", {}))

    def test_vorlaeufig_mit_fenster_im_neuen_feld(self):
        """„+“: Gehen während der Suche Fenster zu, schrumpft die Ansicht, sobald das Neue in seinem Feld liegt."""
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()
        a, b, c, d = self.oeffnen("quarters", 4)
        self.core.neues_fenster("OUT-1")
        self.assertEqual(art(self.layout()), ("sixths", 1))         # vorläufig gewachsen: fünf Felder
        self.core.close_tile(a)
        self.core.close_tile(b)
        self.assertEqual(art(self.layout()), ("sixths", 1))         # wartet, die Suche liegt im neuen Feld
        n = self.open("https://n.example/")
        self.assertEqual(self.core.tiles[n].slot, 1)                # ins neue Feld
        self.core.close_search()                                    # wie die Such-Seite nach dem Öffnen
        self.assertEqual(self.layout(), "columns")                  # c, d und das Neue
        self.assertEqual(len({self.rect(t) for t in (c, d, n)}), 3)


class Oeffnen(Base):
    """Jedes Fenster ohne eigenes Feld lässt die Ansicht wachsen: Super+I, Zahnrad, Super+E, kachel.oeffnen, Apps."""

    def setUp(self):
        Base.setUp(self)
        self.core.einstellungen_url = lambda: "http://127.0.0.1:7777/einstellungen#token=x"
        self.core.set_layout("OUT-1", "full")

    def seiten(self):
        o = self.core.snapshot()["outputs"][0]
        return [s["kacheln"] for s in o["seiten"]], o["seite"]

    def test_einstellungen_neben_der_website(self):
        a = self.open("https://a.example/")
        e = self.core.open_tile(None, art="einstellungen")["id"]          # Super+I oder Zahnrad, ohne Suche
        self.map_all()
        self.assertEqual(self.core.layouts["OUT-1"], "halves")
        self.assertEqual((self.rect(a), self.rect(e)), (LINKS, RECHTS))   # vorher: e allein auf Desktop 2

    def test_bis_neuntel_dann_weiterer_desktop(self):
        folge, ids = [], []
        for i in range(10):
            ids.append(self.open("https://k%d.example/" % i))
            folge.append(art(self.core.layouts["OUT-1"]))
        # Base hat keinen Abstand: Achtel sind 320 Punkte breit und passen (mit 12 Punkten Abstand nicht). Seit 22.12.
        # genau so viele Felder wie Fenster: bei 5 und 7 ist das linke doppelt.
        self.assertEqual(folge, ["full", "halves", "columns", "quarters", ("sixths", 1), "sixths",
                                                   ("eighths", 1), "eighths", "ninths", "ninths"])
        seiten, seite = self.seiten()                                 # Neuntel voll: das zehnte auf Desktop 2
        self.assertEqual((len(seiten), set(seiten[0]), seiten[1], seite), (2, set(ids[:9]), [ids[9]], 1))

    def test_eigenes_layout_waechst_nicht(self):
        L.registrieren("Eigene-8", [(0, 0, 6, 12), (6, 0, 6, 12)])
        self.addCleanup(L.entfernen, "Eigene-8")
        self.core.set_layout("OUT-1", "Eigene-8")
        a, b, c = [self.open("https://%s.example/" % x) for x in "abc"]
        self.assertEqual(self.core.layouts["OUT-1"], "Eigene-8")
        self.assertEqual(self.seiten(), ([[a, b], [c]], 1))

    def test_ersetzen_auf_einem_anderen_desktop(self):
        """Liegt die ersetzte Kachel nicht auf dem sichtbaren Desktop (Store im Hintergrund), kommt das Neue an genau
        ihren Platz, und sie geht. Vorher traf das Feld eine Kachel des sichtbaren Desktops, und eine blieb zu viel."""
        self.core.set_layout("OUT-1", "halves")
        a, b = self.open("https://a.example/"), self.open("https://b.example/")
        with self.ohne_wachsen():
            c = self.open("https://c.example/")
        self.core.focus_tile(a)
        self.assertEqual(self.seiten(), ([[a, b], [c]], 0))
        n = self.open("https://n.example/", ersetze=self.core.tiles[c])
        self.assertNotIn(c, self.core.tiles)
        self.assertEqual((len(self.core.tiles), self.seiten()), (3, ([[a, b], [n]], 1)))


class AndererBildschirm(Base):
    def setUp(self):
        Base.setUp(self)
        self.comp._outputs.append(OUT2)
        self.core.on_outputs_changed()
        self.map_all()

    def test_verschieben_und_ablegen(self):
        self.core.set_layout("OUT-1", "quarters")
        a, b, c = [self.open("https://%s.example/" % x, output="OUT-1") for x in "abc"]
        self.core.move_tile(c, direction="other-output")
        self.assertEqual(self.core.tiles[c].output, "OUT-2")
        self.assertEqual(self.core.layouts["OUT-1"], "halves")      # dort zwei frei: kleiner
        self.core.set_layout("OUT-1", "columns")
        with self.core.lock:
            self.core._ablegen(self.core.tiles[b], "OUT-2", 1)      # Alt+Ziehen ins freie Feld drüben
        self.assertEqual(self.core.layouts["OUT-1"], "full")
        self.assertEqual(self.rect(a), GANZ)

    def test_drueben_waechst_die_ansicht(self):
        """Ohne Feld auf den anderen Bildschirm (Super+Shift+O, kachel.verschieben): Ist dort keins frei, wächst
        seine Ansicht wie beim Öffnen; hier schrumpft sie (seit 22.12. schon bei einem freien Feld)."""
        self.core.set_layout("OUT-1", "halves")
        self.core.set_layout("OUT-2", "full")
        a, b = [self.open("https://%s.example/" % x, output="OUT-1") for x in "ab"]
        x = self.open("https://x.example/", output="OUT-2")
        self.core.move_tile(a, direction="other-output")
        self.assertEqual((self.core.layouts["OUT-1"], self.core.layouts["OUT-2"]), ("full", "halves"))
        self.assertEqual(self.rect(b), GANZ)
        drueben = self.core.snapshot()["outputs"][1]
        self.assertEqual([s["kacheln"] for s in drueben["seiten"]], [[x, a]])

    def test_tausch_schrumpft_nicht(self):
        self.core.set_layout("OUT-1", "quarters")
        a, b = [self.open("https://%s.example/" % x, output="OUT-1") for x in "ab"]
        x = self.open("https://x.example/", output="OUT-2")
        self.core.tauschen(a, x)
        self.assertEqual(self.core.layouts["OUT-1"], "quarters")    # gleich viele Fenster


class AppEntfernt(KernBasis):
    """Entfernt der Store eine App, geht ihre Kachel zu wie mit × (Core.app_schliessen)."""

    def test_wie_geschlossen(self):
        self.core.set_layout("OUT-1", "columns")
        a = self.open("https://a.example/")
        app = self.core.open_app("rechner2")["id"]
        self.map_all()
        b = self.open("https://b.example/")
        self.core.close_tile(b)
        self.assertEqual(self.core.layouts["OUT-1"], "halves")       # seit 22.12. bleibt kein Feld frei
        self.assertEqual(len(self.core.app_schliessen("rechner2")), 1)
        self.assertNotIn(app, self.core.tiles)
        self.assertEqual((self.core.layouts["OUT-1"], self.rect(a)), ("full", GANZ))

    def test_andere_app_bleibt(self):
        self.core.set_layout("OUT-1", "columns")
        a = self.open("https://a.example/")
        app = self.core.open_app("rechner2")["id"]
        self.map_all()
        self.assertEqual(self.core.app_schliessen("notizen2"), [])
        self.assertEqual((sorted(self.core.tiles), self.core.layouts["OUT-1"]), (sorted([a, app]), "columns"))


class Programm(ProgrammBasis):
    def test_erst_wenn_es_endet(self):
        self.core.set_layout("OUT-1", "quarters")
        a, b, c = [self.open("https://%s.example/" % x) for x in "abc"]
        p = self.programm()
        self.fenster(p)
        self.core.close_tile(p)                                     # höflich gebeten: läuft noch
        self.core.close_tile(c)
        self.assertIn(p, self.core.tiles)
        self.assertEqual(self.core.layouts["OUT-1"], "columns")     # a, b und das Programm
        self.ende(p)
        self.assertEqual(self.core.layouts["OUT-1"], "halves")
        self.assertEqual((self.rect(a), self.rect(b)), (LINKS, RECHTS))

    def test_ersetzt_ohne_schrumpfen(self):
        self.core.set_layout("OUT-1", "quarters")
        a = self.open("https://a.example/")
        p = self.programm()
        self.fenster(p)
        with self.core.lock:
            self.core._kachel_schliessen(self.core.tiles[p], schrumpfen=False)   # wie beim Ersetzen
        self.ende(p)
        self.assertEqual(self.core.layouts["OUT-1"], "quarters")

    def test_start_scheitert(self):
        """Wächst die Ansicht für ein Programm, das dann nicht startet, und bleibt so ein Feld frei, wird sie wieder
        kleiner."""
        self.core.set_layout("OUT-1", "quarters")
        ids = [self.open("https://%s.example/" % x) for x in "abcd"]

        def kaputt(key, start, on_exit):
            p = FalschesProgramm(key, start, on_exit)

            def start_():
                raise OSError("Grenzen nicht schreibbar")
            p.start = start_
            return p
        self.core.make_programm = kaputt
        with self.assertRaises(C.ApiError):
            self.programm()
        self.assertEqual(self.core.layouts["OUT-1"], "quarters")
        self.assertEqual(sorted(self.core.tiles), sorted(ids))


if __name__ == "__main__":
    unittest.main()
