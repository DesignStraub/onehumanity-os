"""E3: letzter Zustand und sicherer Start (ohne Sway, mit Schein-Compositor)."""
import json
import os
import shutil
import tempfile
import time
import unittest

from onehumanity_os import zuletzt as Z
from onehumanity_os.workspace import Workspaces

from .test_core import Base


class Rein(unittest.TestCase):
    def test_grenze(self):
        self.assertFalse(Z.sicherer_start(0))
        self.assertFalse(Z.sicherer_start(1))
        self.assertTrue(Z.sicherer_start(2))
        self.assertTrue(Z.sicherer_start(7))

    def test_zaehler_lesen(self):
        self.assertEqual(Z.zaehler_lesen('{"fehlstarts": 3}'), 3)
        for kaputt in ("", "{", "[]", '{"fehlstarts": -1}', '{"fehlstarts": "2"}', '{"fehlstarts": true}', "null"):
            self.assertEqual(Z.zaehler_lesen(kaputt), 0, kaputt)
        self.assertEqual(Z.zaehler_lesen('{"fehlstarts": 99999}'), 1000)


class KernBasis(Base):
    """Kern mit Schein-Compositor und Ordner für den letzten Zustand (ohne eigene Tests)."""

    def setUp(self):
        Base.setUp(self)
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.ws = Workspaces(self.core, os.path.join(self.dir, "workspaces"))

    def z(self, **kw):
        return Z.Zuletzt(self.core, self.ws, self.dir, **kw)

    def datei(self, name):
        return os.path.join(self.dir, name)

    def zaehler(self):
        with open(self.datei(Z.START)) as f:
            return json.load(f)["fehlstarts"]


class MitKern(KernBasis):
    def test_speichern_atomar_und_nur_bei_aenderung(self):
        z = self.z()
        self.open("https://a.example/")
        self.assertTrue(z.speichern())
        self.assertFalse(z.speichern())  # unverändert -> kein Schreiben
        st = os.stat(self.datei(Z.ZULETZT))
        self.assertEqual(st.st_mode & 0o777, 0o600)
        self.assertFalse(os.path.exists(self.datei(Z.ZULETZT) + ".tmp"))
        with open(self.datei(Z.ZULETZT)) as f:
            data = json.load(f)
        self.assertEqual(data["outputs"][0]["tiles"][0]["url"], "https://a.example/")
        self.open("https://b.example/")
        self.assertTrue(z.speichern())

    def test_nicht_speichern_wenn_compositor_weg(self):
        z = self.z(aktiv=lambda: False)
        self.open("https://a.example/")
        self.assertFalse(z.speichern())
        self.assertFalse(os.path.exists(self.datei(Z.ZULETZT)))

    def test_wiederherstellen(self):
        self.open("https://a.example/")
        self.open("https://b.example/")
        self.core.set_layout(None, "quarters")
        self.z().speichern()
        # neuer "Start": alle Kacheln weg
        self.core.load_workspace({"version": 1, "outputs": [{"name": "OUT-1", "layout": "full", "tiles": []}]})
        self.assertEqual(len(self.core.tiles), 0)
        z = self.z()
        self.assertEqual(z.beim_start(), {"sicher": False, "fehlstarts": 0})
        r = z.wiederherstellen()
        self.assertEqual(r["tiles"], 2)
        self.assertEqual(sorted(t.url for t in self.core.tiles.values()), ["https://a.example/", "https://b.example/"])
        self.assertEqual(self.core.layouts["OUT-1"], "quarters")
        self.assertEqual(self.zaehler(), 1)

    def test_fehlende_datei_ist_kein_fehler(self):
        z = self.z()
        z.beim_start()
        self.assertIsNone(z.wiederherstellen())
        self.assertIsNone(z.fehler)

    def test_ungueltige_datei_wird_abgelehnt_und_beiseitegelegt(self):
        with open(self.datei(Z.ZULETZT), "w") as f:
            f.write('{"version": 1, "outputs": [{"name": "OUT-1", "layout": "full", "tiles": [{"url": "file:///etc/passwd", "slot": 0}]}]}')
        z = self.z()
        z.beim_start()
        self.assertIsNone(z.wiederherstellen())
        self.assertIn("ungültig", z.fehler)
        self.assertEqual(len(self.core.tiles), 0)
        self.assertFalse(os.path.exists(self.datei(Z.ZULETZT)))
        self.assertTrue(os.path.exists(self.datei(Z.GESCHEITERT)))

    def test_zwei_fehlstarts_sicherer_start(self):
        self.open("https://a.example/")
        self.z().speichern()
        self.core.load_workspace({"version": 1, "outputs": [{"name": "OUT-1", "layout": "full", "tiles": []}]})
        z1 = self.z()
        z1.beim_start()          # Start 1 (stürzt ab: kein Zurücksetzen)
        z2 = self.z()
        self.assertFalse(z2.beim_start()["sicher"])  # Start 2 (stürzt ab)
        z3 = self.z()
        self.assertEqual(z3.beim_start(), {"sicher": True, "fehlstarts": 2})
        self.assertIsNone(z3.wiederherstellen())
        self.assertEqual(len(self.core.tiles), 0)
        self.assertTrue(os.path.exists(self.datei(Z.GESCHEITERT)))
        st = z3.state()
        self.assertTrue(st["sicherer_start"] and st["ladbar"])
        # Knopf "Letzten Zustand trotzdem laden"
        r = z3.trotzdem_laden()
        self.assertEqual(r["geladen"], Z.GESCHEITERT)
        self.assertEqual([t.url for t in self.core.tiles.values()], ["https://a.example/"])
        self.assertFalse(z3.state()["sicherer_start"])

    def test_stabil_setzt_zaehler_zurueck(self):
        with open(self.datei(Z.START), "w") as f:
            f.write('{"fehlstarts": 1}')
        z = self.z(stabil_nach=0.05, intervall=0.02)
        z.beim_start()
        self.assertEqual(self.zaehler(), 2)
        z.starten()
        self.addCleanup(z.halt)
        time.sleep(0.15)
        self.assertEqual(self.zaehler(), 2)  # ohne Shell-Anfrage nicht stabil
        self.core.note_shell_request()
        deadline = time.monotonic() + 2
        while not z.stabil and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(z.stabil)
        self.assertEqual(self.zaehler(), 0)

    def test_stabil_meldet_dem_starter(self):
        # Updater U3: genau eine Meldung, sobald der Start stabil ist; ein Fehler darin stört den Daemon nicht
        aufrufe = []
        z = self.z(stabil_nach=0.05, intervall=0.02)
        z.bei_stabil = lambda: aufrufe.append(1) or 1 / 0
        z.beim_start()
        z.starten()
        self.addCleanup(z.halt)
        self.core.note_shell_request()
        deadline = time.monotonic() + 2
        while not aufrufe and time.monotonic() < deadline:
            time.sleep(0.02)
        time.sleep(0.1)
        self.assertEqual(aufrufe, [1])
        self.assertTrue(z.stabil)
        self.assertFalse(z.stabil_gemeldet)
        z2 = self.z(stabil_nach=0.05, intervall=0.02)
        z2.bei_stabil = lambda: True
        z2.starten()
        self.addCleanup(z2.halt)
        deadline = time.monotonic() + 2
        while not z2.stabil_gemeldet and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(z2.stabil_gemeldet)

    def test_speicher_schleife(self):
        z = self.z(intervall=0.02)
        z.starten()
        self.addCleanup(z.halt)
        self.open("https://c.example/")
        deadline = time.monotonic() + 2
        while not os.path.exists(self.datei(Z.ZULETZT)) and time.monotonic() < deadline:
            time.sleep(0.02)
        with open(self.datei(Z.ZULETZT)) as f:
            self.assertIn("https://c.example/", f.read())

    def test_sauber_beenden(self):
        z = self.z()
        z.beim_start()
        self.open("https://d.example/")
        self.assertTrue(z.sauber_beenden())
        self.assertEqual(self.zaehler(), 0)
        with open(self.datei(Z.ZULETZT)) as f:
            self.assertIn("https://d.example/", f.read())

    def test_sauber_beenden_meldet_dem_starter(self):
        # Updater U3: das saubere Ende nur melden, wenn die Shell die API erreicht hat (sonst soll der Start einer
        # neuen Version zählen) und „stabil“ noch nicht gemeldet ist; ein Fehler darin stört das Beenden nicht
        aufrufe = []
        z = self.z()
        z.bei_sauber = lambda: aufrufe.append(1)
        z.beim_start()
        z.sauber_beenden()
        self.assertEqual(aufrufe, [])
        self.core.note_shell_request()
        z = self.z()
        z.bei_sauber = lambda: aufrufe.append(2) or 1 / 0
        z.beim_start()
        z.sauber_beenden()
        self.assertEqual((aufrufe, self.zaehler()), ([2], 0))
        z = self.z()
        z.bei_sauber = lambda: aufrufe.append(3)
        z.stabil_gemeldet = True
        z.sauber_beenden()
        self.assertEqual(aufrufe, [2])

    def test_nach_dem_letzten_sichern_schreibt_nichts_mehr(self):
        z = self.z()
        self.open("https://a.example/")
        self.assertTrue(z.sauber_beenden())
        with open(self.datei(Z.ZULETZT)) as f:
            vorher = f.read()
        self.open("https://b.example/")
        self.assertFalse(z.speichern())                     # die Schleife hätte womöglich einen älteren Stand
        with open(self.datei(Z.ZULETZT)) as f:
            self.assertEqual(f.read(), vorher)

    def test_sauber_beenden_ohne_compositor_sichert_nichts(self):
        laeuft = [True]
        z = self.z(aktiv=lambda: laeuft[0])
        self.open("https://a.example/")
        self.assertTrue(z.speichern())
        with open(self.datei(Z.ZULETZT)) as f:
            vorher = f.read()
        laeuft[0] = False                                   # Sway ist weg, die Kacheln enden gerade
        self.core.set_layout("OUT-1", "quarters")
        with self.assertLogs("onehumanity_os.zuletzt", "WARNING") as cm:
            self.assertFalse(z.sauber_beenden())
        self.assertIn("Letzter Stand beim Beenden nicht gesichert", cm.output[0])
        with open(self.datei(Z.ZULETZT)) as f:
            self.assertEqual(f.read(), vorher)                # der leere Zwischenstand überschreibt nichts
        self.assertEqual(self.zaehler(), 0)                   # sauberes Ende: kein Fehlstart


class Aufgeschoben(KernBasis):
    """Account-Manager H3: Beginnt die Sitzung gesperrt, kommt der letzte Zustand erst nach dem Entsperren (dann ist
    der Speicher für Anmeldungen offen). Bis dahin überschreibt das leere Raster nichts."""

    def gespeichert(self):
        self.open("https://a.example/")
        self.open("https://b.example/")
        self.z().speichern()
        self.core.load_workspace({"version": 1, "outputs": [{"name": "OUT-1", "layout": "full", "tiles": []}]})
        with open(self.datei(Z.ZULETZT)) as f:
            return f.read()

    def test_erst_nach_dem_entsperren(self):
        vorher = self.gespeichert()
        z = self.z()
        z.beim_start()
        z.aufschieben()
        self.assertFalse(z.speichern())                         # leeres Raster: nichts schreiben
        with open(self.datei(Z.ZULETZT)) as f:
            self.assertEqual(f.read(), vorher)
        r = z.nachholen()
        self.assertEqual(r["tiles"], 2)
        self.assertFalse(z.aufgeschoben)
        self.assertIsNone(z.nachholen())                         # nur einmal
        self.assertEqual(len(self.core.tiles), 2)
        self.open("https://c.example/")
        self.assertTrue(z.speichern())                          # danach wie immer

    def test_nicht_aufgeschoben_laedt_nichts(self):
        self.gespeichert()
        z = self.z()
        self.assertIsNone(z.nachholen())
        self.assertEqual(len(self.core.tiles), 0)

    def test_zwei_entsperren_gleichzeitig_laden_einmal(self):
        import threading
        self.gespeichert()
        z = self.z()
        z.aufschieben()
        laden = self.core.load_workspace
        geladen = []

        def langsam(ws):
            geladen.append(1)
            time.sleep(0.1)
            return laden(ws)
        self.core.load_workspace = langsam
        ergebnisse = []
        ts = [threading.Thread(target=lambda: ergebnisse.append(z.nachholen())) for _ in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(5)
        self.assertEqual(geladen, [1])
        self.assertEqual(sorted(r is None for r in ergebnisse), [False, True])

    def test_fehler_haelt_entsperren_nicht_auf(self):
        self.gespeichert()
        z = self.z()
        z.aufschieben()

        def kaputt(**_kw):
            raise OSError("Platte weg")
        z.wiederherstellen = kaputt
        self.assertIsNone(z.nachholen())
        self.assertFalse(z.aufgeschoben)
        self.assertIn("Platte weg", z.fehler)

    def test_beenden_vor_dem_entsperren_ueberschreibt_nichts(self):
        vorher = self.gespeichert()
        z = self.z()
        z.beim_start()
        z.aufschieben()
        self.assertTrue(z.sauber_beenden())                      # der gespeicherte Stand ist der letzte
        with open(self.datei(Z.ZULETZT)) as f:
            self.assertEqual(f.read(), vorher)
        self.assertEqual(self.zaehler(), 0)


class NachAbmelden(KernBasis):
    """Account-Manager H6: Abmelden sichert den Stand, solange noch alle Kacheln laufen; danach schreibt nichts mehr
    hinein (die Sitzung wird leer), bis das Entsperren ihn lädt – wie nach einem Neustart."""

    LEER = {"version": 1, "outputs": [{"name": "OUT-1", "layout": "full", "tiles": []}]}

    def lesen(self):
        with open(self.datei(Z.ZULETZT)) as f:
            return f.read()

    def abmelden(self, z):
        z.vor_abmelden()
        self.core.load_workspace(self.LEER)                     # wie core.abmelden: alle Kacheln zu

    def test_sichern_dann_aufschieben(self):
        z = self.z()
        z.beim_start()
        self.open("https://a.example/")
        self.assertTrue(z.speichern())
        self.open("https://b.example/")                         # noch nicht gesichert (die Schleife käme später)
        self.abmelden(z)
        vorher = self.lesen()
        self.assertIn("https://b.example/", vorher)
        self.assertTrue(z.aufgeschoben)
        self.assertFalse(z.speichern())                         # leeres Raster: nichts schreiben
        self.assertEqual(self.lesen(), vorher)
        r = z.nachholen()
        self.assertEqual(r["tiles"], 2)
        self.assertEqual(sorted(t.url for t in self.core.tiles.values()), ["https://a.example/", "https://b.example/"])
        self.assertFalse(z.aufgeschoben)
        self.open("https://c.example/")
        self.assertTrue(z.speichern())                          # danach wie immer

    def test_auch_im_sicheren_start(self):
        # Im sicheren Start lädt nichts den Stand vom Start davor; den nach dem Abmelden hat diese Sitzung selbst
        # gesichert, er kommt also zurück. Danach gilt wieder der sichere Start.
        self.gespeichert_und_zwei_fehlstarts()
        z = self.z()
        self.assertTrue(z.beim_start()["sicher"])
        self.assertIsNone(z.wiederherstellen())
        self.open("https://neu.example/")
        self.abmelden(z)
        r = z.nachholen()
        self.assertEqual(r["tiles"], 1)
        self.assertEqual([t.url for t in self.core.tiles.values()], ["https://neu.example/"])
        self.assertIsNone(z.wiederherstellen())                 # nur dieses eine Mal

    def gespeichert_und_zwei_fehlstarts(self):
        self.open("https://alt.example/")
        self.z().speichern()
        self.core.load_workspace(self.LEER)
        self.z().beim_start()
        self.z().beim_start()

    def test_gesperrt_gestartet_dann_abgemeldet(self):
        # Noch nie entsperrt (H3 aufgeschoben): Der gespeicherte Stand ist schon der letzte, im sicheren Start bleibt
        # er beiseite.
        self.gespeichert_und_zwei_fehlstarts()
        z = self.z()
        z.beim_start()
        z.aufschieben()
        self.abmelden(z)
        self.assertIsNone(z.nachholen())
        self.assertEqual(len(self.core.tiles), 0)

    def test_beenden_nach_dem_abmelden_ueberschreibt_nichts(self):
        z = self.z()
        z.beim_start()
        self.open("https://a.example/")
        self.abmelden(z)
        vorher = self.lesen()
        with self.assertLogs("onehumanity_os.zuletzt", "INFO") as cm:
            self.assertTrue(z.sauber_beenden())
        self.assertIn("seit dem Abmelden nicht entsperrt", "\n".join(cm.output))
        self.assertEqual(self.lesen(), vorher)
        self.assertEqual(self.zaehler(), 0)

    def test_sichern_scheitert(self):
        z = self.z()
        self.open("https://a.example/")

        def kaputt():
            raise OSError("Platte voll")
        z.speichern = kaputt
        with self.assertLogs("onehumanity_os.zuletzt", "ERROR") as cm:
            z.vor_abmelden()
        self.assertIn("Platte voll", cm.output[0])
        self.assertTrue(z.aufgeschoben)                         # das leere Raster überschreibt trotzdem nichts


if __name__ == "__main__":
    unittest.main()
