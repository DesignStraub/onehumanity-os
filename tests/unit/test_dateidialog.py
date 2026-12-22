"""3i S3: Dateidialog der Desktop-Programme im Teilbereich seiner Kachel (core.Dialog, layout.popup_teilung).

Erkannt wird er an seinem Prozess (portale.ist_dialog: cgroup der Bus-Einheit); hier steht eine feste PID dafür."""
import unittest
from unittest import mock

from onehumanity_os import layout as L
from tests.unit.test_core import Base
from tests.unit.test_sperrmodus import SperrBasis

DIALOG_PID = 4242
DLG = 900                       # Fenster des Dialogs
FLAECHE = (0, 0, 1280, 748)     # OUT-1 ohne Leiste


class DialogBasis(Base):
    """Die Geometrie-Tests rechnen mit einem kleinen Dialog (608 × 368, wie der englische zum Öffnen), damit eine Hälfte
    von 1280 × 800 teilbar bleibt. Mit dem deutschen Mindestmaß (layout.POPUP_MIN): Mindestmass."""
    MINDEST = (608, 368)

    def setUp(self):
        super().setUp()
        if self.MINDEST is not None:
            patcher = mock.patch.object(L, "POPUP_MIN", self.MINDEST)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.core.ist_dialog = lambda pid: pid == DIALOG_PID

    def dialog(self, win=DLG):
        self.core.on_window_new(win, DIALOG_PID)

    def win(self, tid):
        return self.core.tiles[tid].win


class Erkennung(DialogBasis):
    def test_fremdes_fenster_bleibt_unbekannt(self):
        self.core.on_window_new(901, 31337)
        self.assertEqual(self.comp.closed, [901])
        self.assertEqual(self.core.dialoge, {})

    def test_ohne_erkennung_unbekannt(self):
        self.core.ist_dialog = None
        self.dialog()
        self.assertEqual(self.comp.closed, [DLG])


class Teilbereich(DialogBasis):
    def test_haelfte_untereinander(self):
        a = self.open("https://a.example/")
        self.assertEqual(self.rect(a), (0, 0, 640, 748))
        self.dialog()
        self.assertEqual(self.core.dialoge[DLG].kachel, a)
        self.assertEqual(self.rect(a), (0, 0, 640, 380))
        self.assertEqual(self.comp.shown[DLG], (0, 380, 640, 368))
        self.assertEqual(self.comp.focused, DLG)              # die Tastatur gehört dem Dialog

    def test_ganz_nebeneinander(self):
        a = self.open("https://a.example/")
        self.core.set_layout("OUT-1", "full")
        self.dialog()
        self.assertEqual(self.rect(a), (0, 0, 672, 748))
        self.assertEqual(self.comp.shown[DLG], (672, 0, 608, 748))

    def test_schmal_reiter(self):
        a = self.open("https://a.example/")
        self.core.set_layout("OUT-1", "columns")
        feld = self.rect(a)
        self.assertLess(feld[2], L.POPUP_MIN[0])
        self.dialog()
        self.assertIn(self.win(a), self.comp.hidden)          # die Kachel wartet hinter dem Dialog
        self.assertEqual(self.comp.shown[DLG], tuple(L.popup_reiter(feld, FLAECHE, L.POPUP_MIN)))
        self.assertEqual(self.comp.focused, DLG)
        self.core.on_window_close(DLG)
        self.assertEqual(self.rect(a), feld)
        self.assertEqual(self.comp.focused, self.win(a))

    def test_zu_gibt_das_feld_zurueck(self):
        a = self.open("https://a.example/")
        self.dialog()
        self.core.on_window_close(DLG)
        self.assertEqual(self.core.dialoge, {})
        self.assertEqual(self.rect(a), (0, 0, 640, 748))
        self.assertEqual(self.comp.focused, self.win(a))

    def test_kachel_zu_schliesst_dialog(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.dialog()
        self.assertEqual(self.core.dialoge[DLG].kachel, b)
        self.core.close_tile(b)
        self.assertIn(DLG, self.comp.closed)
        self.assertIn(DLG, self.comp.hidden)
        self.assertEqual(self.core.dialoge, {})
        self.core.on_window_close(DLG)                          # danach endet das Fenster: nichts mehr zu tun
        self.assertEqual(self.rect(a), (0, 0, 1280, 748))       # b ist zu: a nimmt die Fläche (seit 22.12.)

    def test_anderer_desktop_versteckt(self):
        a = self.open("https://a.example/")
        self.dialog()
        self.open("https://b.example/")
        with self.ohne_wachsen():
            self.open("https://c.example/")                     # eigener Desktop, a ist verdeckt
        self.assertIn(DLG, self.comp.hidden)
        self.core.focus_tile(a)
        self.assertEqual(self.comp.shown[DLG], (0, 380, 640, 368))
        self.assertEqual(self.rect(a), (0, 0, 640, 380))
        self.assertEqual(self.comp.focused, DLG)

    def test_zweiter_dialog_derselben_kachel(self):
        a = self.open("https://a.example/")
        self.dialog(DLG)
        self.dialog(DLG + 1)
        self.assertIn(DLG, self.comp.hidden)                    # der ältere wartet dahinter
        self.assertEqual(self.comp.shown[DLG + 1], (0, 380, 640, 368))
        self.core.on_window_close(DLG + 1)
        self.assertEqual(self.comp.shown[DLG], (0, 380, 640, 368))
        self.assertEqual(self.rect(a), (0, 0, 640, 380))

    def test_ohne_kachel_mittig(self):
        self.dialog()
        self.assertIsNone(self.core.dialoge[DLG].kachel)
        self.assertEqual(self.comp.shown[DLG], (140, 24, 1000, 700))
        self.assertEqual(self.comp.focused, DLG)

    def plus(self, name="OUT-1"):
        return self.core._ebene_bild()["ausgaben"][name]["plus"]

    def test_kein_plus_unter_dem_dialog(self):
        """Die Ebene liegt über allen Fenstern: Über dem leeren Feld unter dem Dialog zeichnete sie ihr Plus und finge
        seine Klicks (VM-Test, 9.12.)."""
        andere = {n: self.plus(n) for n in self.core._ebene_bild()["ausgaben"] if n != "OUT-1"}
        vorher = self.plus()
        self.assertTrue(vorher)                               # leerer Desktop: Plus in jedem Feld
        self.dialog()
        self.assertEqual(self.core.dialoge[DLG].ausgabe, "OUT-1")
        self.assertEqual(self.plus(), [])                     # der Dialog (1000 x 700) liegt über jedem Feld
        for n, plus in andere.items():                        # die andere Ausgabe behält ihre
            self.assertEqual(self.plus(n), plus)
        self.core.on_window_close(DLG)
        self.assertEqual(self.plus(), vorher)

    def test_reiter_ueber_freiem_nachbarfeld(self):
        """Als Reiter wächst der Dialog über die schmale Kachel hinaus: Das freie Feld daneben verliert sein Plus,
        das weiter weg behält es."""
        self.open("https://a.example/")
        self.core.set_layout("OUT-1", "columns")
        vorher = self.plus()
        self.assertEqual(len(vorher), 2)                      # zwei freie Spalten
        self.dialog()
        d = self.comp.shown[DLG]
        self.assertEqual(self.plus(), [r for r in vorher if r[0] >= d[0] + d[2]])
        self.assertEqual(len(self.plus()), 1)


class Fokus(DialogBasis):
    def test_kachel_waehlen_gibt_dem_dialog_die_tastatur(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.dialog()
        self.core.focus_tile(a)
        self.assertEqual(self.comp.focused, self.win(a))
        self.assertEqual(self.comp.shown[DLG], (640, 380, 640, 368))    # bleibt bei seiner Kachel
        self.core.focus_tile(b)
        self.assertEqual(self.comp.focused, DLG)

    def test_klick_in_den_dialog_waehlt_seine_kachel(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.dialog()
        self.core.focus_tile(a)
        self.core.on_window_focus(DLG)
        self.assertEqual(self.core.focused_tile, b)

    def test_ebene_rundet_und_rahmt_den_dialog(self):
        self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.dialog()
        bild = self.core._ebene_bild()["ausgaben"]["OUT-1"]
        self.assertIn([640, 380, 640, 368], bild["kacheln"])
        self.assertIn([640, 0, 640, 380], bild["kacheln"])
        self.assertEqual(bild["fokus"], [640, 380, 640, 368])
        self.assertEqual(self.core.focused_tile, b)


class Nachkontrolle(DialogBasis):
    def test_dialog_wird_neu_angelegt(self):
        self.open("https://a.example/")
        self.dialog()
        self.comp.shown[DLG] = (40, 300, 600, 368)              # verschoben und kleiner: nur neu anlegen
        self.assertEqual(self.core.nachpruefen(), 1)
        self.assertEqual(self.comp.shown[DLG], (0, 380, 640, 368))
        self.assertEqual(self.core.dialoge[DLG].mindest, (608, 368))

    def test_dialog_macht_sich_groesser(self):
        """GTK zeichnet nie kleiner als seine kleinste Größe; Sway übernimmt sie bei einem schwebenden Fenster. Der
        Kern merkt sie sich und legt neu an: Hier passt der Dialog nicht mehr unter die Kachel (Reiter)."""
        a = self.open("https://a.example/")
        self.dialog()
        self.comp.shown[DLG] = (0, 380, 700, 368)
        self.assertEqual(self.core.nachpruefen(), 1)
        self.assertEqual(self.core.dialoge[DLG].mindest, (700, 368))
        self.assertEqual(self.comp.shown[DLG], (0, 0, 700, 748))
        self.assertIn(self.win(a), self.comp.hidden)
        self.assertEqual(self.core.nachpruefen(), 0)            # liegt jetzt, wie er will


class Mindestmass(DialogBasis):
    """Mit dem deutschen Mindestmaß (800 × 380; Speichern braucht 786 × 368, Versuch 9)."""
    MINDEST = None

    def test_voll_geteilt(self):
        a = self.open("https://a.example/")
        self.core.set_layout("OUT-1", "full")
        self.dialog()
        self.assertEqual(self.rect(a), (0, 0, 480, 748))
        self.assertEqual(self.comp.shown[DLG], (480, 0, 800, 748))

    def test_haelfte_als_reiter(self):
        a = self.open("https://a.example/")
        self.dialog()
        self.assertIn(self.win(a), self.comp.hidden)
        self.assertEqual(self.comp.shown[DLG], (0, 0, 800, 748))
        self.core.on_window_close(DLG)
        self.assertEqual(self.rect(a), (0, 0, 640, 748))

    def test_reiter_mit_abstand_zum_rand(self):
        self.core.gap = 12
        a = self.open("https://a.example/")
        self.assertEqual(self.rect(a), (12, 12, 622, 724))
        self.dialog()
        self.assertEqual(self.comp.shown[DLG], (12, 12, 800, 724))


class Sperre(SperrBasis):
    def test_gesperrt_versteckt(self):
        self.core.ist_dialog = lambda pid: pid == DIALOG_PID
        a = self.open("https://a.example/")
        self.core.on_window_new(DLG, DIALOG_PID)
        self.core.sperren()
        self.assertIn(DLG, self.comp.hidden)
        self.core.entsperren()
        self.assertEqual(self.comp.shown[DLG], (0, 0, 800, 748))        # deutsches Mindestmaß: als Reiter
        self.assertIn(self.core.tiles[a].win, self.comp.hidden)

    def test_ohne_kachel_gesperrt_versteckt(self):
        self.core.ist_dialog = lambda pid: pid == DIALOG_PID
        self.core.on_window_new(DLG, DIALOG_PID)
        self.core.sperren()
        self.assertIn(DLG, self.comp.hidden)
        self.core.entsperren()
        self.assertEqual(self.comp.shown[DLG], (140, 24, 1000, 700))


if __name__ == "__main__":
    unittest.main()
