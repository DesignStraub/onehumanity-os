"""Dateiauswahl der Web- und App-Kacheln (PLAN.md 3k, K4): Kanal zu cog (Patch 0001), Upload-Ordner mit harten
Links, die Auswahl als Dialog genau auf dem Feld ihrer Kachel und die Befehle der Auswahl-Seite."""
import errno
import os
import shutil
import socket
import sys
import tempfile
import time
import unittest
from unittest import mock

from onehumanity_os import app_eingang, commands, tiles
from onehumanity_os import layout as L
from onehumanity_os import dateiwahl as W
from onehumanity_os.core import ApiError
from onehumanity_os.dateien import Dateien
from onehumanity_os.server import DATEIWAHL_BEFEHLE, Api
from tests.unit.test_core import Base, FakeProc
from tests.unit.test_tiles import warte_bis
from tests.unit.test_verlauf import FakeApps

LINUX = sys.platform.startswith("linux")


class Zeilen(unittest.TestCase):
    """Was von cog kommt, ist nicht vertrauenswürdig: Die Zeile muss genau stimmen."""

    def test_gueltige_anfragen(self):
        self.assertEqual(W.parse_choose(b"choose 1 0 -"), (1, False, ()))
        self.assertEqual(W.parse_choose(b"choose 7 1 image/png,text/plain"), (7, True, ("image/png", "text/plain")))
        self.assertEqual(W.parse_choose(b"choose 4294967295 0 image/*"), (4294967295, False, ("image/*",)))
        self.assertEqual(W.parse_choose(b"choose 3 0 " + b",".join([b"a/b"] * 32))[2], ("a/b",) * 32)

    def test_unsinn_wird_nichts(self):
        for z in (b"", b"choose", b"choose 1 0", b"choose 1 0 - x", b"select 1 0 -", b"cancel 1",
                  b"choose 0 0 -", b"choose 4294967296 0 -", b"choose 12345678901 0 -", b"choose -1 0 -",
                  b"choose 1x 0 -", b"choose  1 0 -", b"choose 1 2 -", b"choose 1 true -", b"choose 1 0 ",
                  b"choose 1 0 image/png,", b"choose 1 0 ,image/png", b"choose 1 0 image/<b>",
                  b"choose 1 0 image/png\tx", b"choose 1 0 image/png\r", b"choose 1 0 " + b",".join([b"a/b"] * 33),
                  b"choose 1 0 " + b"a" * 128, "choose ١ 0 -".encode("utf-8"), b"choose 1 0 image/p\xffng",
                  b"choose 1 0 -\x00"):
            self.assertIsNone(W.parse_choose(z), z)
        self.assertIsNone(W.parse_choose("choose 1 0 -"))       # kein bytes

    def test_antwort(self):
        self.assertEqual(W.antwort(5), b"cancel 5\n")
        self.assertEqual(W.antwort(5, []), b"cancel 5\n")
        self.assertEqual(W.antwort(5, ["/a/b.png", "/a/Über c.txt"]),
                         "select 5 /a/b.png\t/a/Über c.txt\n".encode("utf-8"))

    def test_antwort_lehnt_ab(self):
        for k in (0, -1, 2 ** 32, True, "5", None):
            with self.assertRaises(ValueError):
                W.antwort(k)
        for p in ("relativ.png", "", "/a\tb", "/a\nb", "/a\rb", "/a\x7fb", "/a\x00b", "/a\udcffb", None, b"/a"):
            with self.assertRaises(ValueError, msg=repr(p)):
                W.antwort(5, [p])
        with self.assertRaises(ValueError):
            W.antwort(5, ["/" + "x" * 70000])


class Endungen(unittest.TestCase):
    def test_ohne_filter(self):
        for typen in ((), None, ("*/*",), ("image/png", "*/*"), ("application/x-unbekannt",)):
            self.assertIsNone(W.endungen(typen), typen)

    def test_typen(self):
        self.assertEqual(W.endungen(("image/png",)), [".png"])
        self.assertEqual(W.endungen(("IMAGE/PNG",)), [".png"])
        self.assertEqual(W.endungen(("image/jpg",)), [".jpeg", ".jpg"])      # anderer Name
        bilder = W.endungen(("image/*",))
        for e in (".png", ".jpg", ".webp", ".svg", ".heic"):
            self.assertIn(e, bilder)
        self.assertNotIn(".pdf", bilder)
        self.assertEqual(W.endungen(("application/pdf", "application/x-unbekannt")), [".pdf"])
        self.assertIn(".csv", W.endungen(("text/*",)))


class AuswahlLesen(unittest.TestCase):
    """Die Auswahl-Seite schickt Pfade relativ zu ~/Dateien; der Daemon prüft sie wie in Dateien."""

    def test_pfade(self):
        self.assertEqual(W.auswahl_lesen("Bilder/Urlaub.png\nA.txt\nBilder/Urlaub.png\nX/Y/z"),
                         [("Bilder", "Urlaub.png"), ("", "A.txt"), ("X/Y", "z")])

    def test_boesartige_pfade(self):
        for text in ("", "\n", "a.txt\n", "../etc/passwd", "/etc/passwd", "a/../b", "./a", "a/./b", "a//b", "a/",
                     ".versteckt", ".hochladen/x/a.png", ".app-eingang/x/a.png", ".papierkorb/a.png",
                     "a/.b/c", " a.txt", "a.txt ", "a\tb", "a\x00b", "a\\b", "a‮b", "a\udcffb",
                     "x" * 256, "/".join("o" * 9) + "/d"):
            with self.assertRaises(ApiError, msg=repr(text)):
                W.auswahl_lesen(text)

    def test_hoechstens_hundert(self):
        self.assertEqual(len(W.auswahl_lesen("\n".join("d%d" % i for i in range(W.MAX_DATEIEN)))), W.MAX_DATEIEN)
        with self.assertRaises(ApiError):
            W.auswahl_lesen("\n".join("d%d" % i for i in range(W.MAX_DATEIEN + 1)))


class HochladenBasis(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dateien = os.path.join(self.tmp, "Dateien")
        os.makedirs(os.path.join(self.dateien, "A"))
        os.makedirs(os.path.join(self.dateien, "B"))
        self.wurzel = os.path.join(self.dateien, W.ORDNER)
        self.h = W.Hochladen(self.wurzel)

    def datei(self, rel, inhalt=b"inhalt"):
        p = os.path.join(self.dateien, rel)
        with open(p, "wb") as f:
            f.write(inhalt)
        return p


class Hochladen(HochladenBasis):
    def test_neu(self):
        a, b = self.h.neu(), self.h.neu()
        self.assertNotEqual(a, b)
        for o in (a, b):
            self.assertEqual(os.path.dirname(o), self.wurzel)
            self.assertEqual(os.path.realpath(o), o)                   # kanonisch: so nimmt cog ihn an
            self.assertEqual(os.stat(o).st_mode & 0o777, 0o700)
            self.assertTrue(self.h.gehoert(o))
        self.assertEqual(os.stat(self.wurzel).st_mode & 0o777, 0o700)

    def test_symlink_oder_datei_statt_wurzel(self):
        draussen = os.path.join(self.tmp, "draussen")
        os.mkdir(draussen)
        os.symlink(draussen, self.wurzel)
        o = self.h.neu()
        self.assertFalse(os.path.islink(self.wurzel))
        self.assertEqual(os.listdir(draussen), [])                    # nichts landete hinter dem Symlink
        self.assertEqual(os.path.dirname(o), self.wurzel)
        self.h.aufraeumen()
        with open(self.wurzel, "w") as f:
            f.write("x")
        self.assertTrue(os.path.isdir(os.path.dirname(self.h.neu())))

    def test_ablegen(self):
        o = self.h.neu()
        a, b = self.datei("A/Bild.png", b"eins"), self.datei("B/Bild.png", b"zwei")
        with open(a, "rb") as fa, open(b, "rb") as fb:
            pfade = self.h.ablegen(o, [(fa, "Bild.png"), (fb, "Bild.png")])
        self.assertEqual(len(pfade), 2)
        self.assertNotEqual(pfade[0], pfade[1])                        # gleicher Name, eigener Ordner
        for p, quelle, inhalt in zip(pfade, (a, b), (b"eins", b"zwei")):
            self.assertEqual(os.path.basename(p), "Bild.png")
            self.assertEqual(os.path.dirname(os.path.dirname(p)), o)
            self.assertEqual(os.path.realpath(p), p)
            with open(p, "rb") as f:
                self.assertEqual(f.read(), inhalt)
            if LINUX:                                                  # harter Link: dieselbe Datei
                self.assertEqual(os.stat(p).st_ino, os.stat(quelle).st_ino)

    def test_kopie_wenn_kein_link(self):
        o = self.h.neu()
        a = self.datei("A/x.txt", b"k" * 100)
        with mock.patch.object(app_eingang.os, "link", side_effect=OSError(errno.EPERM, "nein")):
            with open(a, "rb") as f:
                [p] = self.h.ablegen(o, [(f, "x.txt")])
        with open(p, "rb") as f:
            self.assertEqual(f.read(), b"k" * 100)
        self.assertNotEqual(os.stat(p).st_ino, os.stat(a).st_ino)

    def test_zu_gross_fuer_kopie_nichts_bleibt(self):
        h = W.Hochladen(self.wurzel, max_kopie=10)
        o = h.neu()
        klein, gross = self.datei("A/k.txt", b"1"), self.datei("A/g.txt", b"2" * 11)
        with mock.patch.object(app_eingang.os, "link", side_effect=OSError(errno.EXDEV, "anderes Dateisystem")):
            with open(klein, "rb") as fk, open(gross, "rb") as fg:
                with self.assertRaises(ApiError) as cm:
                    h.ablegen(o, [(fk, "k.txt"), (fg, "g.txt")])
        self.assertEqual(cm.exception.status, 413)
        self.assertEqual(os.listdir(o), [])                            # auch die erste ist wieder weg

    def test_nur_eigene_ordner(self):
        a = self.datei("A/x.txt")
        o = self.h.neu()
        for fremd in ("/etc", self.wurzel, self.dateien, os.path.join(self.wurzel, ".."), o + "/..",
                      os.path.join(o, "unter"), None, 5):
            with open(a, "rb") as f:
                with self.assertRaises(ValueError, msg=repr(fremd)):
                    self.h.ablegen(fremd, [(f, "x.txt")])
        self.h.entfernen(self.dateien)                                 # fremd: bleibt
        self.h.entfernen("/")
        self.assertTrue(os.path.exists(a))

    def test_entfernen_und_aufraeumen(self):
        a = self.datei("A/x.txt")
        o = self.h.neu()
        with open(a, "rb") as f:
            self.h.ablegen(o, [(f, "x.txt")])
        self.h.entfernen(o)
        self.assertFalse(os.path.exists(o))
        self.assertTrue(os.path.exists(a))                             # das Original bleibt
        o2 = self.h.neu()
        self.h.aufraeumen()
        self.assertFalse(os.path.exists(o2))
        self.assertFalse(os.path.exists(self.wurzel))
        self.assertTrue(os.path.exists(a))


# Fake-cog für den Kanal: meldet sich mit einer Anfrage (oder Unsinn davor) und schreibt die Antwort in den Spur-Ordner.
FAKE_COG = r'''
import os, socket, sys, time
modus, spur = sys.argv[-1].split(":", 1)
fd = int([a for a in sys.argv if a.startswith("--file-chooser-fd=")][0].split("=", 1)[1])
ordner = [a for a in sys.argv if a.startswith("--file-chooser-dir=")][0].split("=", 1)[1]
with open(os.path.join(spur, "argv"), "w") as f:
    f.write("\n".join(sys.argv))
s = socket.socket(fileno=fd)
if modus == "unsinn":
    s.sendall(b"unsinn\nchoose 9 1 " + b"x" * 9000 + b"\nchoose 1 0 -\x00\nchoose 5 1 image/png\n")
else:
    s.sendall(b"choose 5 1 image/png\n")
puffer, ende = b"", time.monotonic() + 10
while b"\n" not in puffer and time.monotonic() < ende:
    d = s.recv(4096)
    if not d:
        break
    puffer += d
with open(os.path.join(spur, "antwort.neu"), "wb") as f:
    f.write(puffer)
os.rename(os.path.join(spur, "antwort.neu"), os.path.join(spur, "antwort"))
'''


class Kanal(HochladenBasis):
    """WebviewProcess mit echtem Socket-Paar und einem Fake-cog."""

    def setUp(self):
        super().setUp()
        self.spur = os.path.join(self.tmp, "spur")
        os.mkdir(self.spur)
        skript = os.path.join(self.tmp, "fake_cog.py")
        with open(skript, "w") as f:
            f.write(FAKE_COG)
        p = mock.patch.object(tiles, "WEBVIEW", [sys.executable, "-I", skript])
        p.start()
        self.addCleanup(p.stop)
        self.anfragen = []

    def prozess(self, modus="normal", wahl=True):
        p = tiles.WebviewProcess("tile-t1", "%s:%s" % (modus, self.spur), os.path.join(self.tmp, "profiles", "t1"),
                                 {})
        if wahl:
            p.hochladen = self.h
            p.on_dateiwahl = lambda proc, k, m, t: self.anfragen.append((proc, k, m, t))
        self.addCleanup(lambda: p.proc is not None and p.proc.poll() is None and p.proc.kill())
        return p

    def antwort(self):
        pfad = os.path.join(self.spur, "antwort")
        self.assertTrue(warte_bis(lambda: os.path.exists(pfad)))
        with open(pfad, "rb") as f:
            return f.read()

    def test_anfrage_und_antwort(self):
        p = self.prozess()
        p.start()
        self.assertTrue(warte_bis(lambda: self.anfragen))
        self.assertEqual(self.anfragen, [(p, 5, True, ("image/png",))])
        with open(os.path.join(self.spur, "argv")) as f:
            argv = f.read().split("\n")
        self.assertEqual(argv[-3:], ["--file-chooser-fd=%s" % argv[-3].split("=")[1],
                                     "--file-chooser-dir=" + p.dateiwahl_ordner, "normal:" + self.spur])
        self.assertTrue(self.h.gehoert(p.dateiwahl_ordner))
        ziel = os.path.join(p.dateiwahl_ordner, "x.png")
        self.assertTrue(p.dateiwahl_antwort(5, [ziel]))
        self.assertEqual(self.antwort(), ("select 5 %s\n" % ziel).encode("utf-8"))
        self.assertTrue(p.warten(10))
        self.assertTrue(warte_bis(lambda: p.fertig.is_set()))
        self.assertFalse(os.path.exists(p.dateiwahl_ordner))           # geht mit dem Prozess
        self.assertFalse(p.dateiwahl_antwort(5, None))                 # Kanal zu

    def test_unsinn_und_zu_lange_zeilen_fallen_weg(self):
        p = self.prozess("unsinn")
        with self.assertLogs(tiles.log, "WARNING"):
            p.start()
            self.assertTrue(warte_bis(lambda: self.anfragen))
            time.sleep(0.1)
        self.assertEqual([a[1:] for a in self.anfragen], [(5, True, ("image/png",))])
        p.dateiwahl_antwort(5, None)
        self.assertEqual(self.antwort(), b"cancel 5\n")

    def test_fehler_im_kern_bricht_ab(self):
        p = self.prozess()

        def kaputt(*_a):
            raise RuntimeError("kaputt")
        p.on_dateiwahl = kaputt
        with self.assertLogs(tiles.log, "ERROR"):
            p.start()
            self.assertEqual(self.antwort(), b"cancel 5\n")

    def test_ohne_kern_keine_optionen(self):
        p = self.prozess(wahl=False)
        with mock.patch.object(tiles.subprocess, "Popen", side_effect=OSError("nur ansehen")) as popen:
            with self.assertRaises(OSError):
                p.start()
        self.assertFalse([a for a in popen.call_args[0][0] if a.startswith("--file-chooser")])
        self.assertIsNone(p.dateiwahl_ordner)

    def test_start_scheitert_ordner_weg(self):
        p = self.prozess()
        with mock.patch.object(tiles.subprocess, "Popen", side_effect=OSError("geht nicht")):
            with self.assertRaises(OSError):
                p.start()
        self.assertFalse(os.path.exists(p.dateiwahl_ordner))
        self.assertIsNone(p._wahl)


class WahlProc(FakeProc):
    """Prozess einer Kachel mit dem Kanal der Dateiauswahl (wie tiles.WebviewProcess)."""

    def __init__(self, *a, **_kw):
        super().__init__(*a)
        self.on_dateiwahl = None
        self.hochladen = None
        self.dateiwahl_ordner = None
        self.rechtsklick_seite = False
        self.antworten = []

    def start(self):
        super().start()
        if self.on_dateiwahl is not None and self.hochladen is not None:
            self.dateiwahl_ordner = self.hochladen.neu()

    def dateiwahl_antwort(self, kennung, pfade=None):
        self.antworten.append((kennung, list(pfade) if pfade else None))
        return True


WURL = "http://127.0.0.1:7777/dateiwahl#token=w"


class WahlBasis(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

        def make(key, url, bg, on_exit, on_url=None, **_kw):
            p = WahlProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p
        self.core.make_process = make
        self.core.dateiwahl_cog = True                 # wie mit unserem cog (Patch 0001)
        self.w = os.path.join(self.tmp, "Dateien")
        os.makedirs(os.path.join(self.w, "Bilder"))
        self.core.hochladen = W.Hochladen(os.path.join(self.w, W.ORDNER))
        self.core.dateiwahl_url = lambda nr, m, e, f: "%s&anfrage=%d&mehrfach=%d&endungen=%s&fuer=%s" % (
            WURL, nr, m, ",".join(e or ()), f)

    def proc(self, tid):
        return self.core.tiles[tid].proc

    def frage(self, tid, kennung=5, mehrfach=False, typen=()):
        """Wie der Leser in tiles: cog meldet eine Anfrage."""
        p = self.proc(tid)
        p.on_dateiwahl(p, kennung, mehrfach, typen)
        self.map_all()
        return p

    def seite(self):
        return self.core.dateiwahl.view

    def offen(self):
        return self.core.dateiwahl_stand()


class Kern(WahlBasis):
    def test_wer_die_auswahl_bekommt(self):
        a = self.open("https://a.example/")
        self.assertEqual(self.proc(a).on_dateiwahl, self.core._on_dateiwahl)
        self.assertIs(self.proc(a).hochladen, self.core.hochladen)
        self.assertTrue(self.core.hochladen.gehoert(self.proc(a).dateiwahl_ordner))
        self.core.apps = FakeApps("rechner2")
        r = self.core.open_tile(None, art="app", app="rechner2")["id"]
        self.assertEqual(self.proc(r).on_dateiwahl, self.core._on_dateiwahl)          # Apps auch
        self.core.system_urls = {"notizen": lambda: "http://127.0.0.1:7777/notizen#token=n"}
        n = self.core.open_tile(None, art="notizen")["id"]
        self.assertIsNone(self.proc(n).on_dateiwahl)                                  # System-Kacheln nie
        self.core.dateiwahl_cog = False                                               # älteres cog: keine
        b = self.open("https://b.example/")
        self.assertIsNone(self.proc(b).on_dateiwahl)
        self.assertIsNone(self.proc(b).dateiwahl_ordner)

    def test_auswahl_auf_dem_feld_der_kachel(self):
        """Die Auswahl liegt genau auf dem Feld ihrer Kachel, die Kachel ist so lange versteckt (Rückmeldung vom
        11.12.: nicht daneben in eigener Größe). cog startet gleich in dieser Größe (Startgröße wie bei Kacheln)."""
        a = self.open("https://a.example/seite")
        self.core.set_layout("OUT-1", "full")
        self.frage(a, typen=("image/png",))
        v = self.seite()
        self.assertEqual(v.proc.key, "dateiwahl")
        self.assertTrue(v.proc.rechtsklick_seite)
        self.assertIsNone(v.proc.on_dateiwahl)                       # die Auswahl selbst fragt nie
        self.assertTrue(v.proc.url.startswith(WURL + "&anfrage=1&mehrfach=0&endungen=.png&fuer=a.example"))
        self.assertEqual(self.core.dialoge[v.win].kachel, a)
        self.assertTrue(self.core.dialoge[v.win].seite)
        self.assertEqual(self.comp.shown[v.win], (0, 0, 1280, 748))  # das ganze Feld …
        self.assertIsNone(self.rect(a))                              # … die Kachel so lange versteckt
        self.assertEqual(v.proc.startgroesse, (1280, 748))           # cog beginnt in dieser Größe
        self.assertEqual(self.comp.focused, v.win)
        self.assertEqual(self.offen(), {"offen": True, "anfrage": 1, "kachel": a, "mehrfach": False,
                                        "typen": ["image/png"], "gezeigt": True})

    def test_auswahl_im_halben_feld(self):
        """Hochkant: auch hier genau das Feld der Kachel. Vorher lag die Auswahl als niedriger Streifen unter der
        Kachel oder, mit 800 px Mindestbreite, über die Nachbarin hinaus."""
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.core.set_layout("OUT-1", "halves")
        feld, nachbarin = self.rect(a), self.rect(b)
        self.frage(a)
        v = self.seite()
        self.assertEqual(self.comp.shown[v.win], feld)
        self.assertIsNone(self.rect(a))
        self.assertEqual(self.rect(b), nachbarin)                    # die Nachbarin bleibt, wie sie ist
        self.assertEqual(v.proc.startgroesse, (feld[2], feld[3]))
        self.core.dateiwahl_abbrechen(1)
        self.assertEqual(self.rect(a), feld)                         # danach wieder die Kachel

    def test_auswahl_im_sehr_kleinen_feld(self):
        """Kleiner als layout.WAHL_MIN: Die Auswahl wächst um die Mitte des Feldes und bleibt auf dem Bildschirm;
        cog startet in genau dieser Größe."""
        with mock.patch.object(L, "WAHL_MIN", (500, 300)):
            a = self.open("https://a.example/")
            self.core.set_layout("OUT-1", "ninths")
            feld = self.rect(a)
            self.assertLess(feld[2], 500)
            self.frage(a)
            v = self.seite()
            soll = L.popup_reiter(feld, (0, 0, 1280, 748), (500, 300), self.core.gap)
            self.assertEqual(self.comp.shown[v.win], tuple(soll))
            self.assertEqual((soll[2], soll[3]), (500, 300))
            self.assertEqual(v.proc.startgroesse, (500, 300))

    def test_bild_in_alter_groesse_kein_neues_mindestmass(self):
        """Übernimmt Sway ein Bild in alter Größe (schwebendes Fenster), legt nachpruefen die Auswahl neu an. Anders
        als ein GTK-Dialog bekommt sie davon kein größeres Mindestmaß: Ihre Seite passt sich an."""
        a = self.open("https://a.example/")
        self.core.set_layout("OUT-1", "halves")
        feld = self.rect(a)
        self.frage(a)
        v = self.seite()
        self.comp.shown[v.win] = (0, 0, 1024, 768)
        self.assertEqual(self.core.nachpruefen(), 1)
        self.assertEqual(self.core.dialoge[v.win].mindest, L.WAHL_MIN)
        self.assertEqual(self.comp.shown[v.win], feld)
        self.assertEqual(self.core.nachpruefen(), 0)

    def test_fokus_auf_die_kachel_geht_in_die_auswahl(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.frage(a)
        self.assertEqual(self.core.focused_tile, a)
        v = self.seite()
        self.core.focus_tile(b)
        self.core.focus_tile(a)
        self.assertEqual(self.comp.focused, v.win)

    def test_waehlen(self):
        a = self.open("https://a.example/")
        vorher = self.rect(a)
        p = self.frage(a, mehrfach=True)
        self.assertIsNone(self.rect(a))                              # halbes Feld: Auswahl darüber (Reiter)
        v = self.seite()
        ordner = self.core.dateiwahl_ziel(1, 2)
        self.assertEqual(ordner, p.dateiwahl_ordner)
        self.assertEqual(self.core.dateiwahl_fertig(1, ["/x/a", "/x/b"]), {"dateien": 2})
        self.assertEqual(p.antworten, [(5, ["/x/a", "/x/b"])])
        self.assertTrue(v.proc.stopping)
        self.assertNotIn(v.win, self.core.dialoge)
        self.assertEqual(self.rect(a), vorher)                       # wieder das ganze Feld
        self.assertEqual(self.comp.focused, self.core.tiles[a].win)
        self.assertEqual(self.offen(), {"offen": False})

    def test_abbrechen(self):
        a = self.open("https://a.example/")
        vorher = self.rect(a)
        p = self.frage(a)
        v = self.seite()
        self.core.dateiwahl_abbrechen(1)
        self.assertEqual(p.antworten, [(5, None)])
        self.assertTrue(v.proc.stopping)
        self.assertEqual(self.rect(a), vorher)

    def test_nur_die_offene_nummer(self):
        a = self.open("https://a.example/")
        self.frage(a)
        for f in (lambda: self.core.dateiwahl_ziel(2, 1), lambda: self.core.dateiwahl_fertig(2, ["/x"]),
                  lambda: self.core.dateiwahl_abbrechen(2)):
            with self.assertRaises(ApiError) as cm:
                f()
            self.assertEqual(cm.exception.status, 409)
        with self.assertRaises(ApiError) as cm:
            self.core.dateiwahl_ziel(1, 2)                          # Einzelauswahl: nur eine
        self.assertEqual(cm.exception.status, 400)
        self.assertTrue(self.offen()["offen"])

    def test_zweite_anfrage_bricht_gleich_ab(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        self.frage(a)
        pb = self.frage(b, kennung=8)
        self.assertEqual(pb.antworten, [(8, None)])
        self.assertEqual(self.offen()["kachel"], a)
        self.assertEqual(len([p for p in self.procs if p.key == "dateiwahl"]), 1)

    def test_ohne_seite_bricht_ab(self):
        a = self.open("https://a.example/")
        self.core.dateiwahl_url = None
        p = self.frage(a)
        self.assertEqual(p.antworten, [(5, None)])
        self.assertIsNone(self.core.dateiwahl)

    def test_kachel_zu(self):
        a = self.open("https://a.example/")
        self.frage(a)
        v = self.seite()
        self.core.close_tile(a)
        self.assertIsNone(self.core.dateiwahl)
        self.assertTrue(v.proc.stopping)
        self.assertNotIn(v.win, self.core.dialoge)

    def test_kachel_endet(self):
        a = self.open("https://a.example/")
        p = self.frage(a)
        v = self.seite()
        p.proc = type("P", (), {"returncode": -9})()
        p.on_exit(p)
        self.assertIsNone(self.core.dateiwahl)
        self.assertTrue(v.proc.stopping)

    def test_seite_endet_oder_fenster_geht(self):
        a = self.open("https://a.example/")
        vorher = self.rect(a)
        p = self.frage(a)
        v = self.seite()
        v.proc.on_exit(v.proc)                                         # Auswahl-Seite abgestürzt
        self.assertEqual(p.antworten, [(5, None)])
        self.assertEqual(self.rect(a), vorher)
        p = self.frage(a, kennung=6)
        v = self.seite()
        self.core.on_window_close(v.win)
        self.assertEqual(p.antworten[-1], (6, None))
        self.assertTrue(v.proc.stopping)
        self.assertIsNone(self.core.dateiwahl)

    def test_fenster_einer_alten_seite_bleibt_unbekannt(self):
        a = self.open("https://a.example/")
        self.frage(a)
        alt = self.seite().proc
        self.core.dateiwahl_abbrechen(1)
        alt.stopping = False                                           # Fenster kommt doch noch
        self.core.on_window_new(777, alt.pid)
        self.assertIn(777, self.comp.closed)
        self.assertNotIn(777, self.core.dialoge)

    def test_app_nennt_ihren_namen(self):
        self.core.apps = FakeApps("rechner2")
        r = self.core.open_tile(None, art="app", app="rechner2")["id"]
        self.map_all()
        self.frage(r)
        self.assertIn("&fuer=Rechner2", self.seite().proc.url)


class Befehle(WahlBasis):
    """dateiwahl.waehlen über die Registry: echte Dateien, echter Upload-Ordner."""

    def setUp(self):
        super().setUp()
        self.d = Dateien(self.w, os.path.join(self.w, ".papierkorb"))
        self.reg = commands.build(self.core, None, None, dateien=self.d)
        self.a = self.open("https://a.example/")
        self.datei("Bilder/Urlaub.png", b"PNG")
        self.datei("Notiz.txt", b"text")

    def datei(self, rel, inhalt):
        with open(os.path.join(self.w, rel), "wb") as f:
            f.write(inhalt)

    def befehl(self, name, **args):
        return self.reg.call(name, args)["ergebnis"]

    def fehler(self, name, **args):
        with self.assertRaises(ApiError) as cm:
            self.befehl(name, **args)
        return cm.exception

    def test_waehlen(self):
        p = self.frage(self.a, mehrfach=True)
        r = self.befehl("dateiwahl.waehlen", anfrage=1, dateien="Bilder/Urlaub.png\nNotiz.txt")
        self.assertEqual(r, {"dateien": 2})
        [(kennung, pfade)] = p.antworten
        self.assertEqual(kennung, 5)
        self.assertEqual([os.path.basename(x) for x in pfade], ["Urlaub.png", "Notiz.txt"])
        for x, inhalt in zip(pfade, (b"PNG", b"text")):
            self.assertTrue(x.startswith(p.dateiwahl_ordner + "/"))
            with open(x, "rb") as f:
                self.assertEqual(f.read(), inhalt)
        liste = self.d.liste()                                          # versteckt wie der Papierkorb
        self.assertNotIn(W.ORDNER, liste["ordner"])
        self.assertFalse([o for o in liste["ordner"] if o.startswith(".")])
        self.assertEqual(sorted(d["name"] for d in liste["dateien"]), ["Notiz.txt", "Urlaub.png"])

    def test_abbrechen(self):
        p = self.frage(self.a)
        self.assertEqual(self.befehl("dateiwahl.abbrechen", anfrage=1), {"abgebrochen": True})
        self.assertEqual(p.antworten, [(5, None)])
        self.assertEqual(self.befehl("dateiwahl.stand"), {"offen": False})

    def test_boesartige_auswahl(self):
        p = self.frage(self.a, mehrfach=True)
        draussen = os.path.join(self.tmp, "geheim.txt")
        with open(draussen, "w") as f:
            f.write("geheim")
        os.symlink(draussen, os.path.join(self.w, "link.txt"))
        os.symlink(os.path.join(self.tmp), os.path.join(self.w, "linkordner"))
        os.mkfifo(os.path.join(self.w, "rohr.txt"))
        for text in ("../geheim.txt", "/etc/passwd", "link.txt", "linkordner/geheim.txt", "rohr.txt", "Bilder",
                     "fehlt.txt", ".papierkorb/x", W.ORDNER + "/x", "Bilder/Urlaub.png\n../geheim.txt"):
            e = self.fehler("dateiwahl.waehlen", anfrage=1, dateien=text)
            self.assertIn(e.status, (400, 404), text)
        self.assertEqual(p.antworten, [])                              # nichts ging an die Kachel
        self.assertEqual(os.listdir(p.dateiwahl_ordner), [])           # und nichts liegt im Upload-Ordner
        self.assertTrue(self.offen()["offen"])                         # die Auswahl bleibt offen

    def test_einzelauswahl(self):
        p = self.frage(self.a)
        e = self.fehler("dateiwahl.waehlen", anfrage=1, dateien="Bilder/Urlaub.png\nNotiz.txt")
        self.assertEqual(e.status, 400)
        self.assertEqual(self.befehl("dateiwahl.waehlen", anfrage=1, dateien="Notiz.txt"), {"dateien": 1})
        self.assertEqual(len(p.antworten[0][1]), 1)

    def test_steuerzeichen_im_befehl(self):
        self.frage(self.a)
        e = self.fehler("dateiwahl.waehlen", anfrage=1, dateien="Notiz.txt\tx")
        self.assertEqual(e.status, 400)

    def test_ohne_offene_auswahl(self):
        e = self.fehler("dateiwahl.waehlen", anfrage=1, dateien="Notiz.txt")
        self.assertEqual(e.status, 409)


class Rolle(unittest.TestCase):
    """Die Auswahl-Seite darf nur lesen, wählen und abbrechen."""

    def test_rolle(self):
        api = Api(mock.Mock(), registry=mock.Mock())
        erlaubt = {f.__name__ for f in api.role_routes["dateiwahl"]}
        self.assertEqual(erlaubt, {"get_dateien", "get_datei_inhalt", "run_command"})   # die Auswahl ist ein Dialog
        self.assertEqual(api.role_befehle["dateiwahl"], frozenset(["dateiwahl.waehlen", "dateiwahl.abbrechen"]))
        self.assertEqual(DATEIWAHL_BEFEHLE & frozenset(["datei.loeschen", "datei.umbenennen", "dateiwahl.stand"]),
                         frozenset())


if __name__ == "__main__":
    unittest.main()
