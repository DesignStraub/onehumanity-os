"""Nachkontrolle: Fenster, die nicht dort liegen, wo der Daemon sie hingelegt hat, werden neu angelegt
(Core.nachpruefen) – VM-Befund: eine frische Kachel legte ihr erstes Bild in der alten Größe vor."""
import threading
import time

from onehumanity_os.core import BAR_HEIGHT
from tests.unit.test_core import Base


class Nachpruefen(Base):
    def test_client_groesse_wird_zurueckgeholt(self):
        a = self.open("https://a.example/")
        win, soll = self.core.tiles[a].win, self.rect(a)
        self.assertEqual(self.core.nachpruefen(), 0)                    # alles liegt richtig
        self.comp.shown[win] = (soll[0], soll[1], 1256, soll[3])        # Client hat die alte Größe vorgelegt
        self.assertEqual(self.core.nachpruefen(), 1)
        self.assertEqual(self.rect(a), soll)
        self.assertEqual(self.core.nachpruefen(), 0)

    def test_hoechstens_dreimal_je_ziel(self):
        a = self.open("https://a.example/")
        win = self.core.tiles[a].win
        for _ in range(5):
            self.comp.shown[win] = (0, 0, 99, 99)                         # Client nimmt die Größe nie an
            self.core.nachpruefen()
        self.assertEqual(self.comp.shown[win], (0, 0, 99, 99))           # aufgegeben, kein Dauerlauf
        self.core.set_layout("OUT-1", "quarters")                                 # neues Ziel: wieder Versuche
        self.comp.shown[win] = (0, 0, 99, 99)
        self.assertEqual(self.core.nachpruefen(), 1)
        self.assertNotEqual(self.comp.shown[win], (0, 0, 99, 99))

    def test_von_sway_versteckte_kachel_wird_wieder_gezeigt(self):
        a = self.open("https://a.example/")
        win, soll = self.core.tiles[a].win, self.rect(a)
        self.comp.shown.pop(win)
        self.comp.hidden.add(win)
        self.assertEqual(self.core.nachpruefen(), 1)
        self.assertEqual(self.rect(a), soll)

    def test_versteckte_kacheln_bleiben_versteckt(self):
        ids = [self.open("https://%s.example/" % c) for c in "ab"]
        with self.ohne_wachsen():
            ids.append(self.open("https://c.example/"))                  # Hälften: c liegt auf Desktop 2
        verdeckt = [t for t in ids if self.core.tiles[t].win in self.comp.hidden]
        self.assertEqual(len(verdeckt), 2)
        self.assertEqual(self.core.nachpruefen(), 0)
        for t in verdeckt:
            self.assertIn(self.core.tiles[t].win, self.comp.hidden)

    def test_leiste(self):
        s = next(iter(self.core.shells.values()))
        self.comp.shown[s.win] = (0, 0, 10, 10)
        self.assertEqual(self.core.nachpruefen(), 1)
        self.assertEqual(self.comp.shown[s.win], (0, 800 - BAR_HEIGHT, 1280, BAR_HEIGHT))

    def test_ohne_geometrien_keine_nachkontrolle(self):
        self.open("https://a.example/")
        self.comp.geometrien = lambda: None
        self.assertEqual(self.core.nachpruefen(), 0)

    def test_inzwischen_umgelegt_wartet_auf_die_naechste_runde(self):
        a = self.open("https://a.example/")
        win = self.core.tiles[a].win
        echt = self.comp.geometrien

        def mit_umlegen():
            g = echt()
            self.core.set_layout("OUT-1", "quarters")     # während der Abfrage legt der Daemon um
            return g

        self.comp.shown[win] = (0, 0, 99, 99)
        self.comp.geometrien = mit_umlegen
        self.assertEqual(self.core.nachpruefen(), 0)


class Thread(Base):
    def test_prueft_nur_kurz_nach_dem_umlegen(self):
        self.core.NACHKONTROLLE_S = 0.15
        aufrufe = []
        echt = self.comp.geometrien
        self.comp.geometrien = lambda: aufrufe.append(1) or echt()
        th = threading.Thread(target=self.core.nachkontrolle, kwargs={"takt": 0.02}, daemon=True)
        th.start()
        self.addCleanup(self.core.shutdown)
        self.open("https://a.example/")
        time.sleep(0.5)
        self.assertGreater(len(aufrufe), 0)
        n = len(aufrufe)
        time.sleep(0.3)
        self.assertEqual(len(aufrufe), n)                               # Leerlauf: keine Abfragen
        self.core.shutdown()
        th.join(1.0)
        self.assertFalse(th.is_alive())

    def test_sway_weg_beim_herunterfahren_kein_fehler_im_protokoll(self):
        # VM-Befund: endet Sway, schlug die laufende Abfrage mit BrokenPipe fehl (Traceback im Journal)
        from onehumanity_os import core as C
        self.core.NACHKONTROLLE_S = 5.0
        fehler = []
        alt = C.log.exception
        C.log.exception = lambda *a, **k: fehler.append(a)
        self.addCleanup(setattr, C.log, "exception", alt)

        def weg():
            self.core.shutting_down = True              # wie on_shutdown: Sway meldet das Ende
            raise BrokenPipeError(32, "Broken pipe")
        self.comp.geometrien = weg
        th = threading.Thread(target=self.core.nachkontrolle, kwargs={"takt": 0.01}, daemon=True)
        self.core._umgelegt()                           # Anlass: eben umgelegt (5 s nachprüfen)
        th.start()
        th.join(1.0)
        self.assertFalse(th.is_alive())
        self.assertEqual(fehler, [])
