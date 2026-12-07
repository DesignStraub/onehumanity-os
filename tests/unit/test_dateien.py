"""F6: Dateien – Namensprüfung, Path Traversal, Symlinks, Papierkorb; seit 8.12. Ordner in Ordnern, Kopieren,
Ordner umbenennen, verschieben und löschen, Papierkorb leeren."""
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

    def test_nur_echte_dateien_und_ordner(self):
        self.datei("Eingang", "a.txt")
        self.datei("Eingang", ".versteckt")
        os.makedirs(os.path.join(self.wurzel, "Eingang", "tiefer"))
        self.datei("Eingang/tiefer", "b.txt")
        os.symlink(self.geheim, os.path.join(self.wurzel, "Eingang", "link.txt"))
        os.symlink(self.tmp, os.path.join(self.wurzel, "ordnerlink"))
        os.mkfifo(os.path.join(self.wurzel, "Eingang", "fifo"))
        l = self.d.liste()
        self.assertEqual(sorted((d["ordner"], d["name"]) for d in l["dateien"]),
                         [("Eingang", "a.txt"), ("Eingang/tiefer", "b.txt")])
        self.assertEqual(l["ordner"], ["Eingang", "Eingang/tiefer"])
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

    def test_ordner_anlegen_ungueltig(self):
        for n in ("a/b", "..", ".x", "", "Eingang/", "/x", "x//y"):
            with self.assertRaises(ApiError, msg=n):
                self.d.ordner_anlegen(n)                # a/b: a gibt es nicht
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


class OrdnerPfade(unittest.TestCase):
    def test_gueltig(self):
        self.assertEqual(D.pruefe_ordner(""), "")
        self.assertEqual(D.pruefe_ordner("Projekte/Sonne"), "Projekte/Sonne")
        self.assertEqual(D.pruefe_ordner("/".join(["a"] * D.MAX_TIEFE)), "/".join(["a"] * D.MAX_TIEFE))
        self.assertEqual(D.pruefe_ordner("Café/x"), "Café/x")

    def test_ungueltig(self):
        for p in ("/", "/a", "a/", "a//b", "a/../b", "a/./b", "..", "a/.x", "a\\b", "a/‮b",
                  "/".join(["a"] * (D.MAX_TIEFE + 1)), None, 3):
            with self.assertRaises(ApiError, msg=repr(p)):
                D.pruefe_ordner(p)

    def test_helfer(self):
        self.assertEqual((D.eltern("a/b/c"), D.letzter("a/b/c"), D.tiefe("a/b/c")), ("a/b", "c", 3))
        self.assertEqual((D.eltern("a"), D.letzter("a"), D.tiefe("")), ("", "a", 0))
        self.assertEqual((D.verbinden("", "x"), D.verbinden("a", "x")), ("x", "a/x"))

    def test_kopie_name(self):
        frei = lambda n: n not in ("Brief (Kopie).txt",)       # noqa: E731
        self.assertEqual(D.kopie_name("Brief.txt", lambda n: True), "Brief (Kopie).txt")
        self.assertEqual(D.kopie_name("Brief.txt", frei), "Brief (Kopie 2).txt")
        self.assertEqual(D.kopie_name("Liste", lambda n: True), "Liste (Kopie)")
        self.assertEqual(D.kopie_name("Version 1.2", lambda n: True, ordner=True), "Version 1.2 (Kopie)")
        with self.assertRaises(ApiError):
            D.kopie_name("x" * 250 + ".txt", lambda n: True)


class Verschachtelt(Basis):
    def test_anlegen_und_liste(self):
        self.d.ordner_anlegen("Projekte")
        self.d.ordner_anlegen("Projekte/Sonne")
        self.d.ordner_anlegen("Projekte/Sonne/Bilder")
        self.d.ordner_anlegen("Archiv")
        self.datei("Projekte/Sonne", "plan.txt")
        self.datei("", "oben.txt")
        l = self.d.liste()
        self.assertEqual(l["ordner"], ["Eingang", "Archiv", "Projekte", "Projekte/Sonne", "Projekte/Sonne/Bilder"])
        self.assertEqual(sorted((d["ordner"], d["name"]) for d in l["dateien"]),
                         [("", "oben.txt"), ("Projekte/Sonne", "plan.txt")])
        self.assertEqual(set(l["ordner_geaendert"]), set(l["ordner"]))
        self.assertEqual(self.d.inhalt("Projekte/Sonne", "plan.txt")[0], b"hallo")
        self.assertEqual(self.d.inhalt("", "oben.txt")[0], b"hallo")

    def test_hoechstens_max_tiefe(self):
        pfad = ""
        for i in range(D.MAX_TIEFE):
            pfad = D.verbinden(pfad, "e%d" % i)
            self.d.ordner_anlegen(pfad)
        with self.assertRaises(ApiError):
            self.d.ordner_anlegen(pfad + "/zu-tief")
        # von außen tiefer angelegt: erscheint nicht
        os.makedirs(os.path.join(self.wurzel, *pfad.split("/"), "tiefer"))
        self.datei(pfad + "/tiefer", "x.txt")
        l = self.d.liste()
        self.assertIn(pfad, l["ordner"])
        self.assertNotIn(pfad + "/tiefer", l["ordner"])
        self.assertFalse([d for d in l["dateien"] if d["name"] == "x.txt"])

    def test_symlink_mitten_im_pfad_wird_nicht_betreten(self):
        os.makedirs(os.path.join(self.tmp, "draussen", "innen"))
        with open(os.path.join(self.tmp, "draussen", "innen", "geheim.txt"), "w") as f:
            f.write("GEHEIM")
        self.d.ordner_anlegen("A")
        os.symlink(os.path.join(self.tmp, "draussen"), os.path.join(self.wurzel, "A", "link"))
        for f in (lambda: self.d.inhalt("A/link/innen", "geheim.txt"),
                  lambda: self.d.ordner_anlegen("A/link/neu"),
                  lambda: self.d.loeschen("A/link/innen", "geheim.txt"),
                  lambda: self.d.kopieren("A/link/innen", "geheim.txt", "Eingang"),
                  lambda: self.d.ordner_kopieren("A/link", "Eingang"),
                  lambda: self.d.ordner_loeschen("A/link"),
                  lambda: self.d.ordner_verschieben("A/link", "Eingang"),
                  lambda: self.d.text_schreiben("A/link/innen", "x.txt", b"x")):
            with self.assertRaises(ApiError):
                f()
        self.assertEqual(os.listdir(os.path.join(self.tmp, "draussen", "innen")), ["geheim.txt"])
        self.assertNotIn("A/link", self.d.liste()["ordner"])

    def test_text_schreiben_legt_pfad_an(self):
        self.d.text_schreiben("Notizen/2026", "a.txt", b"x")
        self.assertTrue(os.path.isfile(os.path.join(self.wurzel, "Notizen", "2026", "a.txt")))


class OrdnerAendern(Basis):
    def setUp(self):
        super().setUp()
        self.d.ordner_anlegen("Projekte")
        self.d.ordner_anlegen("Projekte/Sonne")
        self.datei("Projekte/Sonne", "plan.txt", b"PLAN")
        self.d.ordner_anlegen("Archiv")

    def test_umbenennen(self):
        self.assertEqual(self.d.ordner_umbenennen("Projekte/Sonne", "Mond"), {"ordner": "Projekte/Mond"})
        self.assertEqual(self.d.inhalt("Projekte/Mond", "plan.txt")[0], b"PLAN")
        for neu in ("../x", "a/b", ".x", ""):
            with self.assertRaises(ApiError, msg=neu):
                self.d.ordner_umbenennen("Projekte/Mond", neu)
        with self.assertRaises(ApiError) as cm:
            self.d.ordner_umbenennen("Projekte", "Archiv")
        self.assertEqual(cm.exception.code, "exists")

    def test_eingang_und_wurzel_bleiben(self):
        for f in (lambda: self.d.ordner_umbenennen("Eingang", "Post"), lambda: self.d.ordner_loeschen("Eingang"),
                  lambda: self.d.ordner_verschieben("Eingang", "Archiv"), lambda: self.d.ordner_loeschen(""),
                  lambda: self.d.ordner_umbenennen("", "x")):
            with self.assertRaises(ApiError):
                f()
        self.assertIn("Eingang", self.d.liste()["ordner"])
        self.d.ordner_anlegen("Eingang/Unter")        # darin geht alles
        self.d.ordner_umbenennen("Eingang/Unter", "Neu")

    def test_verschieben(self):
        self.assertEqual(self.d.ordner_verschieben("Projekte/Sonne", "Archiv"), {"ordner": "Archiv/Sonne"})
        self.assertEqual(self.d.inhalt("Archiv/Sonne", "plan.txt")[0], b"PLAN")
        self.assertEqual(self.d.ordner_verschieben("Archiv/Sonne", ""), {"ordner": "Sonne"})
        with self.assertRaises(ApiError) as cm:
            self.d.ordner_verschieben("Projekte", "Projekte")
        self.assertEqual(cm.exception.code, "into_itself")
        self.d.ordner_anlegen("Projekte/Unter")
        with self.assertRaises(ApiError) as cm:
            self.d.ordner_verschieben("Projekte", "Projekte/Unter")
        self.assertEqual(cm.exception.code, "into_itself")
        self.d.ordner_anlegen("Archiv/Sonne")
        with self.assertRaises(ApiError) as cm:
            self.d.ordner_verschieben("Sonne", "Archiv")
        self.assertEqual(cm.exception.code, "exists")

    def test_verschieben_nicht_zu_tief(self):
        pfad = "Archiv"
        for i in range(D.MAX_TIEFE - 2):
            pfad += "/t%d" % i
            self.d.ordner_anlegen(pfad)                    # Archiv/t0/…/t5: 7 Ebenen
        # Projekte (mit Sonne darunter) nach Archiv/t0/…/t5 wäre 9 Ebenen tief
        with self.assertRaises(ApiError) as cm:
            self.d.ordner_verschieben("Projekte", pfad)
        self.assertEqual(cm.exception.code, "too_deep")
        self.assertEqual(self.d.ordner_verschieben("Projekte/Sonne", pfad), {"ordner": pfad + "/Sonne"})

    def test_datei_verschieben_in_die_wurzel_und_tiefer(self):
        self.d.verschieben("Projekte/Sonne", "plan.txt", "")
        self.assertTrue(os.path.isfile(os.path.join(self.wurzel, "plan.txt")))
        self.d.verschieben("", "plan.txt", "Projekte/Sonne")
        self.assertEqual(self.d.inhalt("Projekte/Sonne", "plan.txt")[0], b"PLAN")


class Kopieren(Basis):
    def setUp(self):
        super().setUp()
        self.d.ordner_anlegen("Projekte")
        self.datei("Eingang", "brief.txt", b"BRIEF")
        os.utime(os.path.join(self.wurzel, "Eingang", "brief.txt"), (1_700_000_000, 1_700_000_000))

    def test_datei_in_anderen_ordner_und_denselben(self):
        self.assertEqual(self.d.kopieren("Eingang", "brief.txt", "Projekte"), {"ordner": "Projekte", "name": "brief.txt"})
        self.assertEqual(self.d.kopieren("Eingang", "brief.txt", "Eingang"),
                         {"ordner": "Eingang", "name": "brief (Kopie).txt"})
        self.assertEqual(self.d.kopieren("Eingang", "brief.txt", "Eingang")["name"], "brief (Kopie 2).txt")
        self.assertEqual(self.d.inhalt("Projekte", "brief.txt")[0], b"BRIEF")
        st = os.stat(os.path.join(self.wurzel, "Eingang", "brief (Kopie).txt"))
        self.assertEqual((int(st.st_mtime), st.st_mode & 0o777), (1_700_000_000, 0o600))
        self.assertEqual(self.d.inhalt("Eingang", "brief.txt")[0], b"BRIEF")      # Original unverändert
        self.assertFalse([n for n in os.listdir(os.path.join(self.wurzel, "Eingang")) if n.startswith(".")])

    def test_symlink_wird_nicht_kopiert(self):
        os.symlink(self.geheim, os.path.join(self.wurzel, "Eingang", "link.txt"))
        with self.assertRaises(ApiError):
            self.d.kopieren("Eingang", "link.txt", "Projekte")
        self.assertEqual(os.listdir(os.path.join(self.wurzel, "Projekte")), [])

    def test_kein_platz(self):
        alt = D._frei
        D._frei = lambda fd: 1024
        self.addCleanup(setattr, D, "_frei", alt)
        with self.assertRaises(ApiError) as cm:
            self.d.kopieren("Eingang", "brief.txt", "Projekte")
        self.assertEqual(cm.exception.code, "no_space")
        self.assertEqual(os.listdir(os.path.join(self.wurzel, "Projekte")), [])

    def test_ordner_mit_inhalt(self):
        self.d.ordner_anlegen("Projekte/Sonne")
        self.d.ordner_anlegen("Projekte/Sonne/Bilder")
        self.datei("Projekte/Sonne", "plan.txt", b"PLAN")
        self.datei("Projekte/Sonne/Bilder", "a.png", b"PNG")
        self.datei("Projekte/Sonne", ".versteckt", b"x")
        os.symlink(self.geheim, os.path.join(self.wurzel, "Projekte", "Sonne", "link.txt"))
        os.symlink(self.tmp, os.path.join(self.wurzel, "Projekte", "Sonne", "ordnerlink"))
        self.assertEqual(self.d.ordner_kopieren("Projekte/Sonne", "Eingang"), {"ordner": "Eingang/Sonne"})
        self.assertEqual(sorted(os.listdir(os.path.join(self.wurzel, "Eingang", "Sonne"))), ["Bilder", "plan.txt"])
        self.assertEqual(self.d.inhalt("Eingang/Sonne/Bilder", "a.png")[0], b"PNG")
        self.assertEqual(self.d.ordner_kopieren("Projekte/Sonne", "Projekte"), {"ordner": "Projekte/Sonne (Kopie)"})
        self.assertEqual(self.d.inhalt("Projekte/Sonne (Kopie)", "plan.txt")[0], b"PLAN")

    def test_ordner_nicht_in_sich_selbst_und_grenzen(self):
        self.d.ordner_anlegen("Projekte/Sonne")
        for ziel in ("Projekte", "Projekte/Sonne"):
            with self.assertRaises(ApiError) as cm:
                self.d.ordner_kopieren("Projekte", ziel)
            self.assertEqual(cm.exception.code, "into_itself")
        alt = D.MAX_KOPIE
        D.MAX_KOPIE = 1
        self.addCleanup(setattr, D, "MAX_KOPIE", alt)
        self.datei("Projekte/Sonne", "a.txt")
        with self.assertRaises(ApiError) as cm:
            self.d.ordner_kopieren("Projekte", "Eingang")
        self.assertEqual(cm.exception.code, "too_many")
        self.assertEqual(os.listdir(os.path.join(self.wurzel, "Eingang")), ["brief.txt"])   # nichts halb kopiert


class OrdnerImPapierkorb(Basis):
    def test_loeschen_wiederherstellen_endgueltig(self):
        self.d.ordner_anlegen("Projekte")
        self.d.ordner_anlegen("Projekte/Sonne")
        self.datei("Projekte/Sonne", "plan.txt", b"PLAN")
        k = self.d.ordner_loeschen("Projekte/Sonne")["papierkorb"]
        self.assertNotIn("Projekte/Sonne", self.d.liste()["ordner"])
        e = self.d.papierkorb_liste()
        self.assertEqual([(x["art"], x["typ"], x["ordner"], x["name"]) for x in e],
                         [("ordner", "ordner", "Projekte", "Sonne")])
        self.assertEqual(self.d.wiederherstellen(k), {"ordner": "Projekte/Sonne", "art": "ordner"})
        self.assertEqual(self.d.inhalt("Projekte/Sonne", "plan.txt")[0], b"PLAN")
        k = self.d.ordner_loeschen("Projekte")["papierkorb"]
        self.assertEqual(self.d.entfernen(k), {"entfernt": 1})
        self.assertEqual(self.d.papierkorb_liste(), [])
        self.assertEqual(os.listdir(self.korb), [])
        with self.assertRaises(ApiError):
            self.d.entfernen(k)

    def test_endgueltig_folgt_keinem_symlink(self):
        os.makedirs(os.path.join(self.tmp, "draussen"))
        with open(os.path.join(self.tmp, "draussen", "wichtig.txt"), "w") as f:
            f.write("X")
        self.d.ordner_anlegen("Weg")
        os.symlink(os.path.join(self.tmp, "draussen"), os.path.join(self.wurzel, "Weg", "link"))
        os.symlink(os.path.join(self.tmp, "draussen", "wichtig.txt"), os.path.join(self.wurzel, "Weg", "l.txt"))
        self.d.ordner_loeschen("Weg")
        self.assertEqual(self.d.leeren(), {"entfernt": 1})
        self.assertEqual(os.listdir(os.path.join(self.tmp, "draussen")), ["wichtig.txt"])
        self.assertEqual(os.listdir(self.korb), [])

    def test_leeren_und_aufraeumen_mit_ordnern(self):
        self.d.ordner_anlegen("A")
        self.datei("A", "x.txt")
        self.datei("Eingang", "y.txt")
        self.d.ordner_loeschen("A")
        self.jetzt[0] += 31 * 86400
        self.d.loeschen("Eingang", "y.txt")
        v = self.d.version
        self.assertEqual(self.d.aufraeumen(), 1)                 # nur der alte Ordner
        self.assertGreater(self.d.version, v)
        self.assertEqual([e["name"] for e in self.d.papierkorb_liste()], ["y.txt"])
        self.assertEqual(self.d.leeren(), {"entfernt": 1})
        self.assertEqual(self.d.leeren(), {"entfernt": 0})

    def test_wiederherstellen_ordner_weg_dann_eingang(self):
        self.d.ordner_anlegen("A")
        self.d.ordner_anlegen("A/B")
        k = self.d.ordner_loeschen("A/B")["papierkorb"]
        self.d.ordner_loeschen("A")
        self.assertEqual(self.d.wiederherstellen(k), {"ordner": "Eingang/B", "art": "ordner"})


if __name__ == "__main__":
    unittest.main()
