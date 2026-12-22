"""Suche: Was aus der Suche geöffnet wird, ersetzt die aktive Kachel (über der die Suche liegt). Die neue Kachel
bekommt ihr Feld und den Fokus, die alte wird geschlossen wie ein Browser-Tab (entschieden am 6.12.; bis dahin
rückte sie ans Ende). Shift+Enter (suche.ins_freie_feld): nächstes freies Feld, die aktive Kachel bleibt.
Ohne Suche, ohne aktive Kachel, über einem Plus oder mit eigenem Feld (Favorit) wird nichts geschlossen."""
import unittest
from unittest import mock

from onehumanity_os import layout as L
from onehumanity_os.webcache import ordner_name
from tests.unit.test_core import OUT2, ApiError, Base, FakeProc

LINKS = (0, 0, 640, 748)          # Hälften auf 1280 × 800 (Leiste 52 px)
RECHTS = (640, 0, 640, 748)
GANZ = (0, 0, 1280, 748)


class SucheFeld(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()

    def desktops(self):
        o = self.core.snapshot()["outputs"][0]
        return o["seite"], [s["kacheln"] for s in o["seiten"]]

    def aus_der_suche(self, url, frei=False, **kw):
        self.core.open_search()
        if frei:
            self.core.suche_ins_freie_feld()      # Shift+Enter
        return self.open(url, **kw)

    def assertGeschlossen(self, tile):
        self.assertNotIn(tile.id, self.core.tiles)
        self.assertIn(tile.win, self.comp.closed)
        self.assertEqual((tile.proc.stopping, tile.proc.polite), (True, 2.0))   # wie Super+Q: höflich beenden

    def folge_merken(self):
        """Reihenfolge von start und stop der Web-Kacheln ab jetzt."""
        folge = []
        start, stop = FakeProc.start, FakeProc.stop

        def start_(p):
            if p.key.startswith("tile-"):
                folge.append(("start", p.key))
            start(p)

        def stop_(p, polite=0.0, grace=3.0):
            if p.key.startswith("tile-"):
                folge.append(("stop", p.key))
            stop(p, polite, grace)
        for name, f in (("start", start_), ("stop", stop_)):
            patcher = mock.patch.object(FakeProc, name, f)
            patcher.start()
            self.addCleanup(patcher.stop)
        return folge

    @staticmethod
    def haelt_ordner(tile, start_url):
        """Wie WebviewProcess.haelt_ordner_fuer: Der Prozess hält die Ordner der Website seiner Start-Adresse."""
        tile.proc.haelt_ordner_fuer = lambda url: ordner_name(url) == ordner_name(start_url)

    # --- Enter: ersetzen ---------------------------------------------------------
    def test_volles_layout_aktives_feld(self):
        # [A B], aktiv A: N kommt in A's Feld, A wird geschlossen, B bleibt
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(a)
        ta = self.core.tiles[a]
        self.core.open_search()
        r = self.core.open_tile("https://n.example/")
        n = r["id"]
        self.map_all()
        self.assertEqual(r["ersetzt"], a)
        self.assertEqual((self.rect(n), self.rect(b)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[n, b]]))
        self.assertEqual(self.core.focused_tile, n)
        self.assertGeschlossen(ta)

    def test_gleiche_website_geht_zuerst(self):
        # H3: Die aktive Kachel hält Cache und Anmeldungen ihrer Website und gibt sie erst frei, wenn ihr cog beendet
        # ist. Ersetzt sie eine Kachel derselben Website, geht sie darum zuerst; die neue wartet beim Start darauf
        # (webcache.frei_warten) und bleibt angemeldet.
        a = self.open("https://a.example/konto")
        ta = self.core.tiles[a]
        self.haelt_ordner(ta, "https://a.example/konto")
        folge = self.folge_merken()
        n = self.aus_der_suche("https://A.example/einstellungen")
        self.assertEqual(folge, [("stop", ta.proc.key), ("start", self.core.tiles[n].proc.key)])
        self.assertGeschlossen(ta)
        self.assertEqual((self.core.focused_tile, self.rect(n)), (n, LINKS))

    def test_andere_website_geht_nach_dem_start(self):
        a = self.open("https://a.example/")
        ta = self.core.tiles[a]
        self.haelt_ordner(ta, "https://a.example/")
        folge = self.folge_merken()
        n = self.aus_der_suche("https://b.example/")
        self.assertEqual(folge, [("start", self.core.tiles[n].proc.key), ("stop", ta.proc.key)])
        self.assertGeschlossen(ta)

    def test_rechtes_feld(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(b)
        tb = self.core.tiles[b]
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual((self.rect(a), self.rect(n)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[a, n]]))
        self.assertGeschlossen(tb)

    def test_auch_mit_freiem_feld_daneben(self):
        # [A _], aktiv A: Enter ersetzt trotzdem A (ins freie Feld geht es mit Shift+Enter)
        a = self.open("https://a.example/")
        ta = self.core.tiles[a]
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual(self.rect(n), LINKS)
        self.assertEqual(self.desktops(), (0, [[n]]))
        self.assertGeschlossen(ta)

    def test_zweiter_desktop(self):
        # [A B] [C], aktiv C (Einzel-Desktop): N ersetzt C -> [A B] [N]
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        with self.ohne_wachsen():
            c = self.open("https://c.example/")
        tc = self.core.tiles[c]
        self.assertEqual(self.rect(c), GANZ)
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual(self.desktops(), (1, [[a, b], [n]]))
        self.assertEqual(self.rect(n), GANZ)
        self.assertGeschlossen(tc)

    def test_system_kachel_aus_der_suche(self):
        # Auch eine System-Kachel (Einstellungen) aus der Suche ersetzt die aktive Kachel
        self.core.einstellungen_url = lambda: "http://127.0.0.1:7777/einstellungen#token=e"
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(b)
        tb = self.core.tiles[b]
        self.core.open_search()
        e = self.core.open_tile(None, art="einstellungen")["id"]
        self.map_all()
        self.assertEqual((self.rect(a), self.rect(e)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[a, e]]))
        self.assertGeschlossen(tb)

    def test_ungueltige_adresse_schliesst_nichts(self):
        a = self.open("https://a.example/")
        self.core.open_search()
        with self.assertRaises(ApiError):
            self.core.open_tile("file:///etc/passwd")
        self.assertEqual(list(self.core.tiles), [a])
        self.assertEqual(self.comp.closed, [])

    # --- ohne Ersetzen -----------------------------------------------------------
    def test_ohne_suche_waechst_die_ansicht(self):
        # Ohne Suche (Super+I, Zahnrad, kachel.oeffnen): nichts wird ersetzt; ist kein Feld frei, wächst die Ansicht
        # wie nach „+“ (seit 21.12., PLAN.md 3zj; vorher kam das Neue auf einen weiteren Desktop)
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(a)
        c = self.open("https://c.example/")
        self.assertEqual(self.core.layouts["OUT-1"], "columns")
        self.assertEqual(self.desktops(), (0, [[a, c, b]]))
        self.assertEqual(self.comp.closed, [])

    def test_eigenes_feld_gewinnt(self):
        # Favorit mit Feld: sein Feld, nicht das der aktiven Kachel; die Kachel dort rückt ans Ende
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(a)
        n = self.aus_der_suche("https://n.example/", slot=1)
        self.assertEqual((self.rect(a), self.rect(n)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[a, n], [b]]))
        self.assertEqual(self.comp.closed, [])

    def test_ohne_aktive_kachel_naechstes_freies_feld(self):
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual(self.rect(n), LINKS)
        self.assertEqual(self.desktops(), (0, [[n]]))

    # --- Shift+Enter: nächstes freies Feld -----------------------------------------
    def test_shift_ins_freie_feld(self):
        a = self.open("https://a.example/")
        n = self.aus_der_suche("https://n.example/", frei=True)
        self.assertEqual((self.rect(a), self.rect(n)), (LINKS, RECHTS))
        self.assertEqual(self.desktops(), (0, [[a, n]]))
        self.assertEqual(self.core.focused_tile, n)
        self.assertEqual(self.comp.closed, [])

    def test_shift_ohne_freies_feld_waechst_die_ansicht(self):
        # [A B] voll: die Ansicht bekommt ein Feld dazu (Hälften -> Spalten). A bleibt links, B rechts, N kommt in die
        # Lücke dazwischen (L.umziehen, 11.12.)
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(a)
        n = self.aus_der_suche("https://n.example/", frei=True)
        self.assertEqual(self.desktops(), (0, [[a, n, b]]))
        self.assertEqual(self.core.layouts["OUT-1"], "columns")
        self.assertEqual([self.rect(x) for x in (a, n, b)],
                         [(0, 0, 426, 748), (426, 0, 427, 748), (853, 0, 427, 748)])
        self.assertEqual(self.core.focused_tile, n)
        self.assertEqual(self.comp.closed, [])

    def test_wachsen_bis_neuntel_dann_weiterer_desktop(self):
        self.core.set_layout("OUT-1", "full")
        a = self.open("https://a.example/")
        b = self.aus_der_suche("https://b.example/", frei=True)
        c = self.aus_der_suche("https://c.example/", frei=True)
        self.assertEqual((self.core.layouts["OUT-1"], self.desktops()), ("columns", (0, [[a, c, b]])))
        d = self.aus_der_suche("https://d.example/", frei=True)
        self.assertEqual((self.core.layouts["OUT-1"], self.desktops()), ("quarters", (0, [[a, c, d, b]])))
        e = self.aus_der_suche("https://e.example/", frei=True)      # a links doppelt, das Neue oben in die Mitte
        self.assertEqual((L.zusammen_von(self.core.layouts["OUT-1"]), self.desktops()),
                         (("sixths", 1), (0, [[a, e, c, d, b]])))
        self.assertEqual(self.core._eff(self.core.tiles[b]), 4)
        ids = [a, b, c, d, e]
        # Achtel seit 21.12.; seit 22.12. bei sieben mit dem doppelten Feld links
        for i, layout in enumerate(("sixths", ("eighths", 1), "eighths", "ninths")):
            ids.append(self.aus_der_suche("https://f%d.example/" % i, frei=True))
            lay = self.core.layouts["OUT-1"]
            self.assertEqual((L.zusammen_von(lay) or lay, self.desktops()[0]), (layout, 0), i)
            rects = [self.rect(x) for x in ids]
            self.assertEqual(len(set(rects)), len(ids), i)            # kein Feld doppelt
        z = self.aus_der_suche("https://z.example/", frei=True)      # Neuntel ist das größte
        self.assertEqual(self.core.layouts["OUT-1"], "ninths")
        self.assertEqual(self.desktops()[0], 1)
        self.assertEqual(self.desktops()[1][1], [z])
        self.assertEqual(self.comp.closed, [])

    def test_drittel_waechst_zu_spalten(self):
        self.core.set_layout("OUT-1", "thirds")
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        n = self.aus_der_suche("https://n.example/", frei=True)
        self.assertEqual((self.core.layouts["OUT-1"], self.desktops()), ("columns", (0, [[a, b, n]])))

    def test_mehrere_desktops_wachsen_nicht(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        with self.ohne_wachsen():
            c = self.open("https://c.example/")           # zweiter Desktop
        n = self.aus_der_suche("https://n.example/", frei=True)
        self.assertEqual(self.core.layouts["OUT-1"], "halves")
        self.assertEqual(self.desktops(), (1, [[a, b], [c, n]]))    # wie ohne Shift: zwei Desktops in Hälften

    def test_eigenes_layout_waechst_nicht(self):
        from onehumanity_os import layout as L
        L.registrieren("Zwei", [(0, 0, 8, 12), (8, 0, 4, 12)])
        self.addCleanup(L.entfernen, "Zwei")
        self.core.set_layout("OUT-1", "Zwei")
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        n = self.aus_der_suche("https://n.example/", frei=True)
        self.assertEqual(self.core.layouts["OUT-1"], "Zwei")
        self.assertEqual(self.desktops(), (1, [[a, b], [n]]))

    def test_ohne_shift_waechst_nichts(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.focus_tile(b)
        n = self.aus_der_suche("https://n.example/")       # ersetzt b
        self.assertEqual((self.core.layouts["OUT-1"], self.desktops()), ("halves", (0, [[a, n]])))

    def test_neues_fenster_wie_shift(self):
        # Super+N: Suche auf, schon im Modus "dazu"; die Seite erfährt es über den Zustand der Suche
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        r = self.core.neues_fenster()
        self.assertEqual((r["offen"], r["frei"]), (True, True))
        self.assertEqual(self.core.wait_search(-1, timeout=0)["frei"], True)
        n = self.open("https://n.example/")
        self.assertEqual(self.desktops(), (0, [[a, n, b]]))
        self.assertEqual(self.comp.closed, [])

    def test_neues_fenster_bei_offener_suche(self):
        a = self.open("https://a.example/")
        self.core.open_search()
        self.assertEqual(self.core.wait_search(-1, timeout=0)["frei"], False)
        self.core.neues_fenster()
        n = self.open("https://n.example/")
        self.assertEqual(self.desktops(), (0, [[a, n]]))
        self.assertEqual(self.comp.closed, [])

    def test_zustand_ohne_offene_suche_nie_frei(self):
        self.assertEqual(self.core.wait_search(-1, timeout=0)["frei"], False)

    def test_shift_gilt_einmal(self):
        a = self.open("https://a.example/")
        n = self.aus_der_suche("https://n.example/", frei=True)
        tn = self.core.tiles[n]
        m = self.open("https://m.example/")      # Suche noch offen, ohne Shift: ersetzt die aktive (n)
        self.assertEqual(self.desktops(), (0, [[a, m]]))
        self.assertGeschlossen(tn)

    def test_schliessen_vergisst_shift(self):
        a = self.open("https://a.example/")
        ta = self.core.tiles[a]
        self.core.open_search()
        self.core.suche_ins_freie_feld()
        self.core.close_search()
        n = self.aus_der_suche("https://n.example/")
        self.assertEqual(self.desktops(), (0, [[n]]))
        self.assertGeschlossen(ta)

    def test_shift_nur_bei_offener_suche(self):
        with self.assertRaises(ApiError) as cm:
            self.core.suche_ins_freie_feld()
        self.assertEqual(cm.exception.status, 409)

    def test_ueber_einem_plus_bleibt_das_feld(self):
        # Suche über dem Plus rechts: dorthin, mit und ohne Shift; nichts wird geschlossen
        a = self.open("https://a.example/")
        self.core.plus_klick("OUT-1", 900, 300)
        self.core.suche_ins_freie_feld()
        n = self.open("https://n.example/")
        self.assertEqual((self.rect(a), self.rect(n)), (LINKS, RECHTS))
        self.assertEqual(self.comp.closed, [])


class PlusInDerLeiste(Base):
    """„+“ in der Leiste (6.12.): suche.neues_fenster mit der Ausgabe dieser Leiste. Die Suche liegt über dem nächsten
    freien Feld dieser Ausgabe, sonst (seit 10.12.) über dem Feld, in das das Neue kommt (ein Feld mehr oder ein
    weiterer Desktop, layout.naechstes); das Neue kommt auf diese Ausgabe, und ohne freies Feld wächst ihre
    Aufteilung (wie Super+N)."""

    def setUp(self):
        Base.setUp(self)
        self.comp._outputs.append(OUT2)
        self.core.sync_outputs()
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()

    def seiten(self, ausgabe):
        o = [x for x in self.core.snapshot()["outputs"] if x["name"] == ausgabe][0]
        return o["layout"], [s["kacheln"] for s in o["seiten"]]

    def test_freies_feld(self):
        a = self.open("https://a.example/", output="OUT-1")
        r = self.core.neues_fenster("OUT-1")
        self.assertEqual((r["offen"], r["frei"], r["feld"]), (True, True, 1))
        self.assertEqual(self.core._suche_lage, RECHTS)            # über dem Plus rechts
        self.assertEqual(self.core.wait_search(-1, timeout=0)["frei"], True)
        n = self.open("https://n.example/")
        self.assertEqual((self.rect(a), self.rect(n)), (LINKS, RECHTS))
        self.assertEqual(self.comp.closed, [])

    def test_ohne_freies_feld_waechst_die_ansicht(self):
        # Sofort (11.12.): A und B rücken an den Rand, die Suche liegt im neuen Feld in der Mitte
        a = self.open("https://a.example/", output="OUT-1")
        b = self.open("https://b.example/", output="OUT-1")
        r = self.core.neues_fenster("OUT-1")
        self.assertEqual(r["feld"], 1)
        self.assertEqual(self.core._suche_lage, (426, 0, 427, 748))
        self.assertEqual((self.rect(a), self.rect(b)), ((0, 0, 426, 748), (853, 0, 427, 748)))
        n = self.open("https://n.example/")
        self.assertEqual(self.seiten("OUT-1"), ("columns", [[a, n, b]]))
        self.assertEqual(self.rect(n), (426, 0, 427, 748))
        self.assertEqual(self.comp.closed, [])

    def test_auf_der_ausgabe_der_leiste(self):
        # Aktiv ist eine Kachel links; „+“ auf dem zweiten Bildschirm öffnet dort
        a = self.open("https://a.example/", output="OUT-1")
        self.core.focus_tile(a)
        self.core.neues_fenster("OUT-2")
        n = self.open("https://n.example/")
        self.assertEqual(self.core.tiles[n].output, "OUT-2")
        self.assertEqual(self.seiten("OUT-1"), ("halves", [[a]]))

    def test_zweiter_bildschirm_voll_waechst_dort(self):
        b = self.open("https://b.example/", output="OUT-2")
        c = self.open("https://c.example/", output="OUT-2")
        a = self.open("https://a.example/", output="OUT-1")
        self.core.focus_tile(a)
        r = self.core.neues_fenster("OUT-2")
        self.assertEqual(r["rect"][0] >= 1280, True)                # über der Fläche des zweiten Bildschirms
        n = self.open("https://n.example/")
        self.assertEqual(self.seiten("OUT-2"), ("columns", [[b, n, c]]))
        self.assertEqual(self.seiten("OUT-1"), ("halves", [[a]]))
        self.assertEqual(self.comp.closed, [])

    def test_focused_wie_super_n(self):
        a = self.open("https://a.example/", output="OUT-1")
        b = self.open("https://b.example/", output="OUT-1")
        self.core.neues_fenster("focused")
        n = self.open("https://n.example/")
        self.assertEqual(self.seiten("OUT-1"), ("columns", [[a, n, b]]))

    def test_unbekannte_ausgabe(self):
        with self.assertRaises(ApiError) as cm:
            self.core.neues_fenster("OUT-9")
        self.assertEqual(cm.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
