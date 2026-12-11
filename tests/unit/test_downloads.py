"""Downloads aus dem Kontextmenü (PLAN.md 3t, cog ab Patch 0017).

- WebviewProcess: den Ordner bekommt cog nur, wenn der Kern ihn setzt (ONEHUMANITY_COG_DOWNLOADS); die Zeile
  „Download fertig: … (n Byte) (Patch 0017)“ meldet er dem Kern, andere Zeilen nicht.
- Kern: nur Web-Kacheln bekommen den Ordner, Apps (Inhaltsfilter), Ansichten und System-Kacheln nie; eine Meldung
  lässt die Dateien neu laden, ein Fehler dabei beendet den Leser nicht.
- Dateien: Pfad des Eingangs (legt ihn an; kein Symlink), extern_geaendert weckt die Long-Polls.
- Rechte Maustaste: behält cog (WPE 2.48 nähme nach einem Rechtsklick keinen Mausklick mehr an); nur Leiste und
  Dateien-Kachel mit eigenem Rechtsklickmenü bekommen ONEHUMANITY_COG_RECHTSKLICK=seite.
"""
import io
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from onehumanity_os import apps as A
from onehumanity_os import dateien as D
from onehumanity_os import tiles
from tests.unit.test_verlauf import KernBasis, NavProc

EINGANG = "/home/one/Dateien/Eingang"
W = "Cog-Wayland-Message: "


class Zeilen(unittest.TestCase):
    def test_fertig(self):
        self.assertEqual(tiles.parse_download_line(W + "20:31:01.234: Download fertig: bild.png (1234 Byte) "
                                                   "(Patch 0017)\n"), 1234)
        self.assertEqual(tiles.parse_download_line(W + "Download fertig: Name (2).png (0 Byte) (Patch 0017)"), 0)
        # der Name kommt von der Website: auch „(5 Byte) (Patch 0017)“ darin ändert nichts an der Zahl am Ende
        self.assertEqual(tiles.parse_download_line(W + "Download fertig: a (5 Byte) (Patch 0017).txt (77 Byte) "
                                                   "(Patch 0017)"), 77)

    def test_andere_zeilen(self):
        for falsch in (W + "Download gestartet: bild (Patch 0017)",
                       W + "Download fehlgeschlagen: WebKitDownloadError 400 (Patch 0017)",
                       W + "Download der Seite abgelehnt (Patch 0017)",
                       W + "Download fertig:  (12 Byte) (Patch 0017)",
                       W + "Download fertig: a.png (zwölf Byte) (Patch 0017)",
                       W + "Download fertig: a.png (12 Byte) (Patch 0016)",
                       W + "Download fertig: a.png (12 Byte) (Patch 0017) und mehr",
                       "Cog-Message: Download fertig: a.png (12 Byte) (Patch 0017)",
                       "x " + W + "Download fertig: a.png (12 Byte) (Patch 0017)",
                       W + "Download fertig: " + "a" * tiles.MAX_LINE + " (12 Byte) (Patch 0017)"):
            self.assertIsNone(tiles.parse_download_line(falsch), falsch)


class Prozess(unittest.TestCase):
    def starten(self, downloads=None, melden=True, stderr=b"", rechtsklick=False, app=False):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        gesehen = {}
        ende = threading.Event()
        self.addCleanup(ende.set)

        class FakePopen:
            pid = 4242426

            def __init__(self, args, env=None, pass_fds=(), **kw):
                gesehen["env"] = dict(env)
                self.stderr = io.BytesIO(stderr)

            def wait(self, timeout=None):
                ende.wait(timeout)
                return 0

        p = tiles.WebviewProcess("tile-t1", "https://a.example/", os.path.join(tmp, "p"), {})
        self.meldungen = []
        p.downloads = downloads
        p.downloads_app = app
        p.rechtsklick_seite = rechtsklick
        if melden:
            p.on_download = lambda proc, byte: self.meldungen.append((proc.key, byte))
        with mock.patch.object(tiles.subprocess, "Popen", FakePopen), mock.patch.object(tiles.os, "killpg"):
            p.start()
        return p, gesehen, ende

    def test_ordner_nur_wenn_gesetzt(self):
        _p, g, _e = self.starten()
        self.assertNotIn("ONEHUMANITY_COG_DOWNLOADS", g["env"])
        _p, g, _e = self.starten(downloads=EINGANG)
        self.assertEqual(g["env"]["ONEHUMANITY_COG_DOWNLOADS"], EINGANG)
        self.assertNotIn("ONEHUMANITY_COG_DOWNLOADS_APP", g["env"])

    def test_app_nur_mit_ordner(self):
        _p, g, _e = self.starten(downloads=EINGANG, app=True)
        self.assertEqual(g["env"]["ONEHUMANITY_COG_DOWNLOADS"], EINGANG)
        self.assertEqual(g["env"]["ONEHUMANITY_COG_DOWNLOADS_APP"], "1")
        _p, g, _e = self.starten(app=True)                 # ohne Ordner gar nichts
        self.assertNotIn("ONEHUMANITY_COG_DOWNLOADS", g["env"])
        self.assertNotIn("ONEHUMANITY_COG_DOWNLOADS_APP", g["env"])

    def test_rechte_taste_nur_wenn_gesetzt(self):
        _p, g, _e = self.starten()
        self.assertNotIn("ONEHUMANITY_COG_RECHTSKLICK", g["env"])
        _p, g, _e = self.starten(rechtsklick=True)
        self.assertEqual(g["env"]["ONEHUMANITY_COG_RECHTSKLICK"], "seite")

    def test_meldung_aus_stderr(self):
        p, _g, ende = self.starten(downloads=EINGANG, stderr=(
            b"Cog-Wayland-Message: 20:00:00.000: Kontextmenue: bild,link (Patch 0017)\n"
            b"Cog-Wayland-Message: 20:00:01.000: Download gestartet: bild (Patch 0017)\n"
            b"Cog-Wayland-Message: 20:00:02.000: Download fertig: bild.png (4096 Byte) (Patch 0017)\n"
            b"Cog-Wayland-Message: 20:00:03.000: Download fertig: " + "Grün ü.txt".encode() + b" (3 Byte) (Patch 0017)\n"))
        for _ in range(500):                          # der Leser ist ein eigener Thread
            if len(self.meldungen) >= 2:
                break
            threading.Event().wait(0.01)
        self.assertEqual(self.meldungen, [("tile-t1", 4096), ("tile-t1", 3)])
        ende.set()
        self.assertTrue(p.warten(5))

    def test_ohne_kern_keine_meldung(self):
        p, _g, ende = self.starten(melden=False, stderr=b"Cog-Wayland-Message: Download fertig: a (1 Byte) "
                                                         b"(Patch 0017)\n")
        ende.set()
        self.assertTrue(p.warten(5))
        self.assertEqual(self.meldungen, [])

    def test_kern_fehler_beendet_leser_nicht(self):
        p, _g, _e = self.starten(downloads=EINGANG)
        p.on_download = mock.Mock(side_effect=RuntimeError("kaputt"))
        with self.assertLogs("onehumanity_os.tiles", level="ERROR"):
            p._download_melden(W + "Download fertig: a (1 Byte) (Patch 0017)\n")
        p._download_melden(W + "Kontextmenue zu: esc (Patch 0017)\n")     # keine Meldung, kein Fehler
        self.assertEqual(p.on_download.call_count, 1)


class DlProc(NavProc):
    """Wie WebviewProcess ab Patch 0017: Ordner für Downloads und die Meldung fertiger Dateien."""

    def __init__(self, *args):
        NavProc.__init__(self, *args)
        self.downloads = None
        self.on_download = None
        self.downloads_app = False
        self.rechtsklick_seite = False


class Kern(KernBasis):
    def setUp(self):
        KernBasis.setUp(self)

        def make(key, url, bg, on_exit, on_url=None, **_kw):
            p = DlProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p
        self.core.make_process = make
        self.core.downloads_ordner = EINGANG
        self.geaendert = mock.Mock()
        self.core.downloads_geaendert = self.geaendert

    def proc(self, tid):
        return self.core.tiles[tid].proc

    def test_nur_web_kacheln(self):
        web = self.open("https://a.example/")
        self.assertEqual(self.proc(web).downloads, EINGANG)
        self.assertIsNotNone(self.proc(web).on_download)
        store = self.core.open_tile(None, art="store")["id"]
        app = A.oeffnen(self.core, "rechner2")["id"]
        notizen = self.core.open_tile(None, art="notizen")["id"]
        self.map_all()
        for tid in (store, app, notizen):
            self.assertIsNone(self.proc(tid).downloads, self.core.tiles[tid].art)
            self.assertIsNone(self.proc(tid).on_download, self.core.tiles[tid].art)
        self.assertEqual(self.core.tiles[app].art, "app")
        for tid in (web, store, app, notizen):           # die rechte Maustaste behält cog (eigenes Menü)
            self.assertFalse(self.proc(tid).rechtsklick_seite, self.core.tiles[tid].art)
            self.assertFalse(self.proc(tid).downloads_app, self.core.tiles[tid].art)

    def test_apps_erst_mit_klick_downloads(self):
        """Apps bekommen den Ordner erst mit cog ab Patch 0019 und dann nur mit ONEHUMANITY_COG_DOWNLOADS_APP (nur
        blob: und data:, kein Download im Menü). Älteres cog böte der App sonst Downloads am Inhaltsfilter vorbei an."""
        self.core.klick_downloads_cog = True
        app = A.oeffnen(self.core, "rechner2")["id"]
        web = self.open("https://a.example/")
        store = self.core.open_tile(None, art="store")["id"]
        self.map_all()
        self.assertEqual(self.core.tiles[app].art, "app")
        self.assertEqual(self.proc(app).downloads, EINGANG)
        self.assertTrue(self.proc(app).downloads_app)
        self.assertIsNotNone(self.proc(app).on_download)
        self.assertEqual(self.proc(web).downloads, EINGANG)
        self.assertFalse(self.proc(web).downloads_app)
        self.assertIsNone(self.proc(store).downloads)
        self.assertFalse(self.proc(store).downloads_app)

    def test_app_ohne_ordner(self):
        self.core.klick_downloads_cog = True
        self.core.downloads_ordner = None
        app = A.oeffnen(self.core, "rechner2")["id"]
        self.map_all()
        self.assertIsNone(self.proc(app).downloads)
        self.assertFalse(self.proc(app).downloads_app)

    def test_app_ohne_merkmal_im_prozess(self):
        """Ein Prozess ohne downloads_app (etwa ein anderer Starter) bekommt in Apps keinen Ordner."""
        self.core.klick_downloads_cog = True
        alt = self.core.make_process

        def make(*a, **kw):
            p = alt(*a, **kw)
            del p.downloads_app
            return p
        self.core.make_process = make
        app = A.oeffnen(self.core, "rechner2")["id"]
        self.map_all()
        self.assertIsNone(self.proc(app).downloads)

    def test_rechte_taste_bekommt_die_dateien_kachel(self):
        self.core.dateien_url = lambda: "http://127.0.0.1:7777/dateien#token=d"
        dateien = self.core.open_tile(None, art="dateien")["id"]
        self.map_all()
        self.assertEqual(self.core.tiles[dateien].art, "dateien")
        self.assertTrue(self.proc(dateien).rechtsklick_seite)
        self.assertIsNone(self.proc(dateien).downloads)

    def test_rechte_taste_bekommt_die_leiste(self):
        self.assertTrue(self.core.shells)
        for s in self.core.shells.values():
            self.assertTrue(s.proc.rechtsklick_seite, s)
        self.assertFalse(getattr(self.core.suche.proc, "rechtsklick_seite", False))

    def test_ansicht_nie(self):
        w = self.open("https://w.example/")
        self.kachel(w).zurueck = [{"art": "ansicht", "ansicht": {"ordner": "", "name": "a.txt", "typ": "text"}}]
        x = self.zurueck()["id"]
        self.assertEqual(self.core.tiles[x].art, "ansicht")
        self.assertIsNone(self.proc(x).downloads)

    def test_ohne_ordner(self):
        self.core.downloads_ordner = None
        web = self.open("https://a.example/")
        self.assertIsNone(self.proc(web).downloads)
        self.assertIsNone(self.proc(web).on_download)

    def test_meldung_laedt_dateien_neu(self):
        web = self.open("https://a.example/")
        with self.assertLogs("onehumanity_os.core", level="INFO") as logs:
            self.proc(web).on_download(self.proc(web), 1234)
        self.assertEqual(self.geaendert.call_count, 1)
        self.assertIn("1234 Byte", "\n".join(logs.output))

    def test_fehler_beim_neu_laden(self):
        web = self.open("https://a.example/")
        self.geaendert.side_effect = OSError("weg")
        with self.assertLogs("onehumanity_os.core", level="ERROR"):
            self.proc(web).on_download(self.proc(web), 1)          # wirft nicht


class Eingang(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.wurzel = os.path.join(self.tmp, "Dateien")
        self.d = D.Dateien(self.wurzel, os.path.join(self.wurzel, ".papierkorb"))

    def test_legt_an_und_gibt_absolut(self):
        pfad = self.d.eingang_pfad()
        self.assertEqual(pfad, os.path.join(os.path.abspath(self.wurzel), D.EINGANG))
        self.assertTrue(os.path.isdir(pfad) and not os.path.islink(pfad))
        self.assertEqual(os.stat(pfad).st_mode & 0o777, 0o700)

    def test_kein_symlink(self):
        os.makedirs(self.wurzel)
        os.mkdir(os.path.join(self.tmp, "woanders"))
        os.symlink(os.path.join(self.tmp, "woanders"), os.path.join(self.wurzel, D.EINGANG))
        self.assertIsNone(self.d.eingang_pfad())

    def test_extern_geaendert_weckt(self):
        v = self.d.liste()["version"]
        ergebnis = []
        t = threading.Thread(target=lambda: ergebnis.append(self.d.warte_nur(v, timeout=5)))
        t.start()
        self.d.extern_geaendert()
        t.join(5)
        self.assertEqual(ergebnis, [v + 1])


if __name__ == "__main__":
    unittest.main()
