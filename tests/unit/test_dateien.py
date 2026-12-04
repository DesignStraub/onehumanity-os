"""F6: Dateien – Namensprüfung, Path Traversal, Symlinks, Papierkorb."""
import os
import shutil
import tempfile
import threading
import time
import unittest

from onehumanity_os import dateien as D
from onehumanity_os.core import ApiError


class Namen(unittest.TestCase):
    def test_gueltig(self):
        for n in ("Rechnung.pdf", "Foto 2026.jpg", "Ärger & Co", "a", "x" * 255, "ü" * 127):
            self.assertEqual(D.pruefe_name(n), n)

    def test_nfc(self):
        self.assertEqual(D.pruefe_name("Ärger"), "Ärger")

    def test_ungueltig(self):
        for n in ("", " ", ".", "..", ".versteckt", "a/b", "../x", "/etc", "a\\b", "a\x00b", "a\nb",
                  "rechnung‮fdp.exe", "a​b", " vorne", "hinten ", "x" * 256, "ü" * 128, None, 5):
            with self.assertRaises(ApiError, msg=repr(n)) as cm:
                D.pruefe_name(n)
            self.assertEqual(cm.exception.code, "bad_name")

    def test_anzeige_und_typ(self):
        self.assertEqual(D.anzeige("Bericht.final.pdf"), "Bericht.final")
        self.assertEqual(D.anzeige("ohne"), "ohne")
        self.assertEqual(D.typ("a.PNG"), "bild")
        self.assertEqual(D.typ("a.svg"), "datei")       # SVG nie als Bild (Skripte)
        self.assertEqual(D.typ("a.txt"), "text")


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.wurzel = os.path.join(self.tmp, "Dateien")
        self.korb = os.path.join(self.tmp, "state", "papierkorb")
        self.geheim = os.path.join(self.tmp, "geheim.txt")
        with open(self.geheim, "w") as f:
            f.write("GEHEIM")
        self.jetzt = [1_800_000_000.0]
        self.d = D.Dateien(self.wurzel, self.korb, uhr=lambda: self.jetzt[0])
        self.d.liste()   # legt Wurzel und Eingang an

    def datei(self, ordner, name, inhalt=b"hallo"):
        os.makedirs(os.path.join(self.wurzel, ordner), exist_ok=True)
        with open(os.path.join(self.wurzel, ordner, name), "wb") as f:
            f.write(inhalt)


class Liste(Basis):
    def test_eingang_immer_da_und_zuerst(self):
        self.d.ordner_anlegen("Arbeit")
        self.d.ordner_anlegen("Ablage")
        l = self.d.liste()
        self.assertEqual(l["ordner"], ["Eingang", "Ablage", "Arbeit"])

    def test_nur_echte_dateien_eine_ebene(self):
        self.datei("Eingang", "a.txt")
        self.datei("Eingang", ".versteckt")
        os.makedirs(os.path.join(self.wurzel, "Eingang", "tiefer"))
        self.datei("Eingang/tiefer", "b.txt")
        os.symlink(self.geheim, os.path.join(self.wurzel, "Eingang", "link.txt"))
        os.symlink(self.tmp, os.path.join(self.wurzel, "ordnerlink"))
        os.mkfifo(os.path.join(self.wurzel, "Eingang", "fifo"))
        l = self.d.liste()
        self.assertEqual([d["name"] for d in l["dateien"]], ["a.txt"])
        self.assertNotIn("ordnerlink", l["ordner"])
        self.assertEqual(l["dateien"][0]["anzeige"], "a")
        self.assertNotIn(self.tmp, repr(l))      # keine Systempfade

    def test_neueste_zuerst(self):
        self.datei("Eingang", "alt.txt")
        self.datei("Eingang", "neu.txt")
        os.utime(os.path.join(self.wurzel, "Eingang", "alt.txt"), (1, 1))
        self.assertEqual([d["name"] for d in self.d.liste()["dateien"]], ["neu.txt", "alt.txt"])


class Traversal(Basis):
    def test_inhalt_ausserhalb_unmoeglich(self):
        for ordner, name in (("..", "geheim.txt"), ("Eingang", "../../geheim.txt"), ("Eingang/..", "x"),
                             ("/", "etc"), ("Eingang", "/etc/passwd")):
            with self.assertRaises(ApiError, msg=(ordner, name)):
                self.d.inhalt(ordner, name)

    def test_symlink_auf_datei_wird_nicht_gelesen(self):
        os.symlink(self.geheim, os.path.join(self.wurzel, "Eingang", "link.txt"))
        with self.assertRaises(ApiError) as cm:
            self.d.inhalt("Eingang", "link.txt")
        self.assertEqual(cm.exception.code, "not_a_file")

    def test_symlink_als_ordner_wird_nicht_betreten(self):
        os.symlink(self.tmp, os.path.join(self.wurzel, "raus"))
        with self.assertRaises(ApiError):
            self.d.inhalt("raus", "geheim.txt")
        with self.assertRaises(ApiError):
            self.d.verschieben("raus", "geheim.txt", "Eingang")
        with self.assertRaises(ApiError):
            self.d.loeschen("raus", "geheim.txt")
        self.datei("Eingang", "a.txt")
        with self.assertRaises(ApiError):
            self.d.verschieben("Eingang", "a.txt", "raus")
        self.assertTrue(os.path.exists(self.geheim))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "a.txt")))

    def test_wurzel_als_symlink_wird_abgelehnt(self):
        ziel = os.path.join(self.tmp, "anderswo")
        os.makedirs(os.path.join(ziel, "Eingang"))
        link = os.path.join(self.tmp, "LinkWurzel")
        os.symlink(ziel, link)
        d = D.Dateien(link, self.korb)
        with self.assertRaises(OSError):
            d.liste()

    def test_umbenennen_ohne_ausbruch_und_endung_bleibt(self):
        self.datei("Eingang", "a.txt")
        for neu in ("../b", "x/y", ".b", ""):
            with self.assertRaises(ApiError, msg=neu):
                self.d.umbenennen("Eingang", "a.txt", neu)
        self.assertEqual(self.d.umbenennen("Eingang", "a.txt", "Brief"), {"ordner": "Eingang", "name": "Brief.txt"})
        self.assertTrue(os.path.isfile(os.path.join(self.wurzel, "Eingang", "Brief.txt")))

    def test_umbenennen_ueberschreibt_nicht(self):
        self.datei("Eingang", "a.txt", b"A")
        self.datei("Eingang", "b.txt", b"B")
        with self.assertRaises(ApiError) as cm:
            self.d.umbenennen("Eingang", "a.txt", "b")
        self.assertEqual(cm.exception.code, "exists")
        with open(os.path.join(self.wurzel, "Eingang", "b.txt"), "rb") as f:
            self.assertEqual(f.read(), b"B")

    def test_verschieben(self):
        self.d.ordner_anlegen("Projekt")
        self.datei("Eingang", "a.txt")
        self.d.verschieben("Eingang", "a.txt", "Projekt")
        self.assertTrue(os.path.isfile(os.path.join(self.wurzel, "Projekt", "a.txt")))
        self.datei("Eingang", "a.txt")
        with self.assertRaises(ApiError) as cm:
            self.d.verschieben("Eingang", "a.txt", "Projekt")
        self.assertEqual(cm.exception.code, "exists")
        with self.assertRaises(ApiError):
            self.d.verschieben("Eingang", "a.txt", "Gibtsnicht")

    def test_ordner_anlegen_nur_eine_ebene(self):
        for n in ("a/b", "..", ".x"):
            with self.assertRaises(ApiError):
                self.d.ordner_anlegen(n)
        with self.assertRaises(ApiError) as cm:
            self.d.ordner_anlegen("Eingang")
        self.assertEqual(cm.exception.code, "exists")

    def test_inhalt_und_grenze(self):
        self.datei("Eingang", "a.txt", b"x" * 10)
        self.assertEqual(self.d.inhalt("Eingang", "a.txt"), (b"x" * 10, "text", None, False))
        data, _t, _m, ab = self.d.inhalt("Eingang", "a.txt", limit=4)
        self.assertEqual((data, ab), (b"xxxx", True))
        self.datei("Eingang", "b.png", b"\x89PNG")
        self.assertEqual(self.d.inhalt("Eingang", "b.png")[2], "image/png")


class Papierkorb(Basis):
    def test_loeschen_und_wiederherstellen(self):
        self.datei("Eingang", "a.txt", b"A")
        k = self.d.loeschen("Eingang", "a.txt")["papierkorb"]
        self.assertFalse(os.path.exists(os.path.join(self.wurzel, "Eingang", "a.txt")))
        p = self.d.papierkorb_liste()
        self.assertEqual([(e["kennung"], e["name"]) for e in p], [(k, "a.txt")])
        self.assertEqual(p[0]["endgueltig_am"], int(self.jetzt[0]) + 30 * 86400)
        self.assertEqual(self.d.wiederherstellen(k), {"ordner": "Eingang", "name": "a.txt"})
        self.assertEqual(self.d.papierkorb_liste(), [])

    def test_wiederherstellen_ordner_weg_dann_eingang(self):
        self.d.ordner_anlegen("Projekt")
        self.datei("Projekt", "a.txt")
        k = self.d.loeschen("Projekt", "a.txt")["papierkorb"]
        os.rmdir(os.path.join(self.wurzel, "Projekt"))
        self.assertEqual(self.d.wiederherstellen(k)["ordner"], "Eingang")

    def test_falsche_kennung(self):
        for k in ("../../etc/passwd", "0" * 16, "zz"):
            with self.assertRaises(ApiError):
                self.d.wiederherstellen(k)

    def test_manipulierte_metadaten_schreiben_nicht_ausserhalb(self):
        self.datei("Eingang", "a.txt")
        k = self.d.loeschen("Eingang", "a.txt")["papierkorb"]
        with open(os.path.join(self.korb, k + ".json"), "w") as f:
            f.write('{"ordner": "..", "name": "../../ausbruch", "zeit": 1}')
        with self.assertRaises(ApiError):
            self.d.wiederherstellen(k)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "ausbruch")))

    def test_nach_30_tagen_endgueltig(self):
        self.datei("Eingang", "a.txt")
        self.datei("Eingang", "b.txt")
        self.d.loeschen("Eingang", "a.txt")
        self.jetzt[0] += 29 * 86400
        self.d.loeschen("Eingang", "b.txt")
        self.assertEqual(self.d.aufraeumen(), 0)
        self.jetzt[0] += 1 * 86400 + 1
        self.assertEqual(self.d.aufraeumen(), 1)
        self.assertEqual([e["name"] for e in self.d.papierkorb_liste()], ["b.txt"])
        self.assertEqual(len(os.listdir(self.korb)), 2)   # b und b.json

    def test_symlink_im_papierkorb_wird_nicht_verfolgt(self):
        self.datei("Eingang", "a.txt")
        k = self.d.loeschen("Eingang", "a.txt")["papierkorb"]
        os.unlink(os.path.join(self.korb, k + ".json"))
        os.symlink(self.geheim, os.path.join(self.korb, k + ".json"))
        self.assertEqual(self.d.papierkorb_liste(), [])


class PapierkorbInDerWurzel(unittest.TestCase):
    """Wie im System: ~/Dateien/.papierkorb (gleicher Mount)."""

    def test_versteckt_und_nicht_erreichbar(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        w = os.path.join(tmp, "Dateien")
        d = D.Dateien(w, os.path.join(w, ".papierkorb"))
        d.liste()
        with open(os.path.join(w, "Eingang", "a.txt"), "w") as f:
            f.write("x")
        k = d.loeschen("Eingang", "a.txt")["papierkorb"]
        l = d.liste()
        self.assertEqual(l["ordner"], ["Eingang"])
        self.assertEqual(l["dateien"], [])
        for ordner in (".papierkorb", "..", "."):
            with self.assertRaises(ApiError):
                d.inhalt(ordner, k)
        self.assertEqual(d.wiederherstellen(k)["name"], "a.txt")


class Warten(Basis):
    def test_warte_kehrt_bei_aenderung_zurueck(self):
        v = self.d.version
        threading.Timer(0.1, lambda: self.d.ordner_anlegen("Neu")).start()
        t0 = time.monotonic()
        out = self.d.warte(v, timeout=5)
        self.assertLess(time.monotonic() - t0, 2)
        self.assertIn("Neu", out["ordner"])
        self.assertEqual(out["papierkorb"], [])

    def test_waehlen(self):
        self.datei("Eingang", "a.txt")
        v = self.d.version
        self.d.waehlen("Eingang", "a.txt")
        out = self.d.warte(v, timeout=0)
        self.assertEqual(out["auswahl"], {"ordner": "Eingang", "name": "a.txt"})
        with self.assertRaises(ApiError):
            self.d.waehlen("..", "x")


if __name__ == "__main__":
    unittest.main()
