"""Größe der Anzeige (anzeige.py): EDID, Automatik, Stufen; dazu die Sway-Befehle dafür."""
import os
import shutil
import tempfile
import unittest

from onehumanity_os import anzeige as A
from onehumanity_os.compositor_sway import SwayCompositor


def edid(w_mm, h_mm, cm=None, takt=True):
    """Kleinstes gültiges EDID: Kopf, Größe in cm (Bytes 21/22), erster Detailed Timing Descriptor, Prüfsumme."""
    e = bytearray(128)
    e[0:8] = b"\x00\xff\xff\xff\xff\xff\xff\x00"
    e[21], e[22] = cm if cm is not None else (round(w_mm / 10), round(h_mm / 10))
    if takt:
        e[54], e[55] = 0x01, 0x1D                # Pixeltakt ungleich 0
    e[66], e[67] = w_mm & 0xFF, h_mm & 0xFF
    e[68] = ((w_mm >> 8) << 4) | (h_mm >> 8)
    e[127] = (-sum(e[:127])) % 256
    return bytes(e)


def pruefsumme(e):
    e = bytearray(e)
    e[127] = (-sum(e[:127])) % 256
    return bytes(e)


class Werte(unittest.TestCase):
    def test_gueltig(self):
        for g in ("auto", 100, 125, 150, 200):
            self.assertTrue(A.gueltig(g), g)
        for g in (True, False, 0, 1, "100", "AUTO", 175, 100.0 + 1, None, [], {}):
            self.assertFalse(A.gueltig(g), repr(g))

    def test_ausgabe_gueltig(self):
        for n in ("eDP-1", "HDMI-A-1", "Virtual-1", "DP-10", "a_b.c"):
            self.assertTrue(A.ausgabe_gueltig(n), n)
        for n in ("", ".", "..", "a/b", "a b", 'x"', "x;y", "Virtual-1\n", "x" * 65, None, 1, "*", "[a]"):
            self.assertFalse(A.ausgabe_gueltig(n), repr(n))

    def test_faktor_und_prozent(self):
        self.assertEqual(A.faktor("auto", 1.5), 1.5)
        self.assertEqual(A.faktor(125, 2.0), 1.25)
        self.assertEqual(A.faktor(200, 1.0), 2.0)
        self.assertEqual([A.prozent(f) for f in A.STUFEN], [100, 125, 150, 200])
        # Jede Einstellung außer auto ergibt eine Stufe, die Sway gesetzt bekommt
        self.assertEqual([A.faktor(g, 1.0) for g in A.GROESSEN[1:]], list(A.STUFEN))

    def test_ganze_stufe(self):
        self.assertEqual([A.ganze_stufe(f) for f in A.STUFEN], [1, 2, 2, 2])


class Edid(unittest.TestCase):
    def test_mm_aus_dem_timing(self):
        self.assertEqual(A.edid_mm(edid(597, 336)), (597, 336))          # 27"
        self.assertEqual(A.edid_mm(edid(1210, 680)), (1210, 680))        # 55" (obere Bits in Byte 68)
        self.assertEqual(A.edid_mm(bytearray(edid(286, 179))), (286, 179))
        self.assertEqual(A.edid_mm(edid(597, 336) + bytes(128)), (597, 336))    # mit Erweiterungsblock

    def test_ersatz_cm(self):
        self.assertEqual(A.edid_mm(edid(597, 336, takt=False)), (600, 340))     # kein Timing: Größe in cm
        self.assertEqual(A.edid_mm(edid(16, 9, cm=(60, 34))), (600, 340))       # Seitenverhältnis statt mm

    def test_unbrauchbar(self):
        self.assertIsNone(A.edid_mm(edid(0, 0, cm=(0, 0))))                     # Beamer: keine Größe
        self.assertIsNone(A.edid_mm(edid(0, 0, cm=(160, 0))))                   # Seitenverhältnis in Byte 21
        self.assertIsNone(A.edid_mm(edid(4000, 3500, cm=(0, 0))))               # unplausibel groß
        self.assertEqual(A.edid_mm(edid(4000, 3500, cm=(121, 68))), (1210, 680))   # dann die Angabe in cm
        kopf = bytearray(edid(597, 336))
        kopf[0] = 1
        self.assertIsNone(A.edid_mm(pruefsumme(kopf)))
        summe = bytearray(edid(597, 336))
        summe[127] ^= 1
        self.assertIsNone(A.edid_mm(bytes(summe)))
        for x in (edid(597, 336)[:127], b"", None, "edid", 128, [0] * 128):
            self.assertIsNone(A.edid_mm(x), repr(x)[:30])


class Automatik(unittest.TestCase):
    def test_gaengige_bildschirme(self):
        tabelle = [
            ((1280, 800), (320, 200), 1.0),       # QEMU (EDID meldet etwa 100 dpi)
            ((1920, 1080), (531, 299), 1.0),      # 24" Full HD, 92 dpi
            ((2560, 1440), (597, 336), 1.0),      # 27" QHD, 109 dpi
            ((3840, 2160), (708, 398), 1.25),     # 32" 4K, 138 dpi
            ((1920, 1080), (344, 194), 1.25),     # 15,6" Full HD, 141 dpi
            ((1920, 1080), (310, 174), 1.5),      # 14" Full HD, 157 dpi
            ((3840, 2160), (597, 336), 1.5),      # 27" 4K, 163 dpi
            ((2560, 1600), (286, 179), 2.0),      # 13,3" 2560 x 1600, 227 dpi
            ((3840, 2400), (344, 215), 2.0),      # 16" 4K, 283 dpi (mehr als 2 gibt es nicht)
        ]
        for px, mm, stufe in tabelle:
            self.assertEqual(A.auto_stufe(px, mm), stufe, (px, mm))

    def test_ohne_daten_100(self):
        for px, mm in ((None, (597, 336)), ((2560, 1440), None), (None, None), ((0, 1440), (597, 336)),
                       ((2560, 1440), (0, 336)), ((-1, 5), (5, 5))):
            self.assertEqual(A.auto_stufe(px, mm), 1.0, (px, mm))

    def test_naechste_stufe(self):
        # Genau dazwischen (1,125; 1,375; 1,75 sind in Binärzahlen exakt): die kleinere Stufe
        for f, stufe in ((1.125, 1.0), (1.126, 1.25), (1.375, 1.25), (1.75, 1.5), (1.76, 2.0), (0.4, 1.0), (3.0, 2.0)):
            self.assertEqual(A.naechste_stufe(f), stufe, f)


class Umschalten(unittest.TestCase):
    def test_sofort_moeglich(self):
        self.assertTrue(A.sofort_moeglich({"A": 1.0}, {"A": 1.0}))
        self.assertTrue(A.sofort_moeglich({"A": 1.5}, {"A": 2.0}))
        self.assertTrue(A.sofort_moeglich({"A": 2.0}, {"A": 1.25}))
        self.assertFalse(A.sofort_moeglich({"A": 1.0}, {"A": 1.25}))
        self.assertFalse(A.sofort_moeglich({"A": 2.0}, {"A": 1.0}))
        self.assertFalse(A.sofort_moeglich({"A": 1.5, "B": 1.0}, {"A": 2.0, "B": 1.25}))
        self.assertTrue(A.sofort_moeglich({}, {"B": 1.0}))            # unbekannt gilt als 1,0
        self.assertFalse(A.sofort_moeglich({}, {"B": 1.5}))
        self.assertTrue(A.sofort_moeglich({"A": 1.0}, {}))

    def test_angleichen_ohne_feste(self):
        self.assertEqual(A.angleichen({"A": 1.0}), {"A": 1.0})
        self.assertEqual(A.angleichen({"A": 1.0, "B": 1.0}), {"A": 1.0, "B": 1.0})
        self.assertEqual(A.angleichen({"A": 1.0, "B": 1.5}), {"A": 1.25, "B": 1.5})     # größere Stufe gewinnt
        self.assertEqual(A.angleichen({"A": 2.0, "B": 1.25}), {"A": 2.0, "B": 1.25})
        self.assertEqual(A.angleichen({}), {})

    def test_angleichen_an_laufende(self):
        self.assertEqual(A.angleichen({"B": 2.0}, {"A": 1.0}), {"B": 1.0})              # Stufe 1 bleibt
        self.assertEqual(A.angleichen({"B": 1.0}, {"A": 1.5}), {"B": 1.25})             # Stufe 2: mindestens 1,25
        self.assertEqual(A.angleichen({"B": 1.5}, {"A": 2.0}), {"B": 1.5})
        self.assertEqual(A.angleichen({}, {"A": 2.0}), {})
        for ideal in ({"A": 1.0, "B": 2.0}, {"A": 1.25, "B": 1.0}, {"A": 1.0}):
            stufen = {A.ganze_stufe(f) for f in A.angleichen(ideal).values()}
            self.assertEqual(len(stufen), 1, ideal)


class EdidLesen(unittest.TestCase):
    def setUp(self):
        self.basis = tempfile.mkdtemp(prefix="drm[1]*")      # Zeichen, die für glob etwas bedeuten
        self.addCleanup(shutil.rmtree, self.basis)

    def ablegen(self, ordner, daten):
        os.makedirs(os.path.join(self.basis, ordner))
        with open(os.path.join(self.basis, ordner, "edid"), "wb") as f:
            f.write(daten)

    def test_findet_genau_den_namen(self):
        self.ablegen("card0-Virtual-1", edid(320, 200))
        self.ablegen("card1-HDMI-A-1", edid(597, 336))
        self.assertEqual(A.edid_mm(A.edid_lesen("Virtual-1", self.basis)), (320, 200))
        self.assertEqual(A.edid_mm(A.edid_lesen("HDMI-A-1", self.basis)), (597, 336))
        for name in ("A-1", "HDMI-A", "Virtual", "1"):
            self.assertIsNone(A.edid_lesen(name, self.basis), name)

    def test_leer_zu_gross_fehlt(self):
        self.ablegen("card0-DP-1", b"")
        self.ablegen("card0-DP-2", b"\x00" * (A.MAX_EDID + 1))
        os.makedirs(os.path.join(self.basis, "card0-DP-3"))                    # ohne edid
        for name in ("DP-1", "DP-2", "DP-3", "DP-4"):
            self.assertIsNone(A.edid_lesen(name, self.basis), name)
        self.assertIsNone(A.edid_lesen("DP-1", os.path.join(self.basis, "fehlt")))

    def test_boese_namen(self):
        self.ablegen("card0-x", edid(320, 200))
        for name in ("../card0-x", "*", "card0-x/..", "", None, ".", ".."):
            self.assertIsNone(A.edid_lesen(name, self.basis), repr(name))


class FakeIpc:
    def __init__(self, outputs=()):
        self.befehle = []
        self._outputs = list(outputs)

    def command(self, c):
        self.befehle.append(c)

    def get_outputs(self):
        return self._outputs


class SwayBefehle(unittest.TestCase):
    def setUp(self):
        self.c = SwayCompositor.__new__(SwayCompositor)     # ohne Sway: nur die Befehle prüfen
        self.c.ipc = FakeIpc([
            {"name": "Virtual-1", "active": True, "current_mode": {"width": 3840, "height": 2160}},
            {"name": "HDMI-A-1", "active": False, "current_mode": {"width": 1920, "height": 1080}},
            {"name": "DP-1", "active": True},
        ])

    def test_set_scale(self):
        for f, text in ((1.0, "1"), (1.25, "1.25"), (1.5, "1.5"), (2.0, "2")):
            self.c.set_scale("Virtual-1", f)
            self.assertEqual(self.c.ipc.befehle[-1], 'output "Virtual-1" scale ' + text)

    def test_set_scale_lehnt_ab(self):
        for name, f in (('x" ; exec rm -rf /', 2.0), ("Virtual-1", 3.0), ("Virtual-1", 1.75), ("Virtual-1", 0),
                        ("Virtual-1", "2"), ("", 1.0), ("Virtual-1\n", 1.0)):
            with self.assertRaises(ValueError, msg=repr((name, f))):
                self.c.set_scale(name, f)
        self.assertEqual(self.c.ipc.befehle, [])

    def test_modi(self):
        self.assertEqual(self.c.modi(), {"Virtual-1": (3840, 2160)})          # nur aktive mit Modus


if __name__ == "__main__":
    unittest.main()
