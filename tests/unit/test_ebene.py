"""System-Ebene: Zeichnen (runde Ecken, Fokusrahmen), Wayland-Draht-Format, Ablegen im Kern."""
import struct
import unittest

from onehumanity_os import ebene as E
from onehumanity_os import wayland as W
from onehumanity_os.core import DESKTOP_BG

from .test_core import Base


def px(lw, x, y):
    i = (y * lw.w + x) * 4
    return tuple(lw.buf[i:i + 4])  # B, G, R, A


class Draht(unittest.TestCase):
    def test_nachricht_und_zerlegen(self):
        m = W.message(7, 3, W.enc_uint(5) + W.enc_string("abc"))
        obj, so = struct.unpack("=II", m[:8])
        self.assertEqual((obj, so & 0xFFFF, so >> 16), (7, 3, len(m)))
        self.assertEqual(len(m) % 4, 0)
        msgs, rest = W.split_messages(m + m[:5])
        self.assertEqual(len(msgs), 1)
        self.assertEqual(rest, m[:5])
        r = W.Reader(msgs[0][2])
        self.assertEqual((r.uint(), r.string()), (5, "abc"))

    def test_text_auffuellen(self):
        self.assertEqual(W.enc_string("abc"), struct.pack("=I", 4) + b"abc\0")
        self.assertEqual(len(W.enc_string("abcd")), 4 + 8)
        self.assertEqual(W.enc_string(None), struct.pack("=I", 0))

    def test_kaputte_groesse(self):
        with self.assertRaises(W.WaylandError):
            W.split_messages(struct.pack("=II", 1, (4 << 16) | 0))

    def test_fixed(self):
        self.assertEqual(struct.unpack("=i", W.enc_fixed(1.5))[0], 384)


class Zeichnen(unittest.TestCase):
    BG = E.farbe(DESKTOP_BG)

    def leinwand(self, w=60, h=50):
        return E.Leinwand(bytearray(w * h * 4), w, h)

    def test_farbe_streng(self):
        self.assertEqual(E.farbe("#0071e3"), (0, 0x71, 0xE3))
        for bad in ("0071e3", "#12345", "#gggggg", "red", None, 5):
            with self.assertRaises(ValueError):
                E.farbe(bad)

    def test_pixel_vormultipliziert(self):
        self.assertEqual(E.pixel((255, 0, 0), 1.0), bytes((0, 0, 255, 255)))
        self.assertEqual(E.pixel((255, 255, 255), 0.0), bytes(4))
        self.assertEqual(E.pixel((200, 100, 50), 0.5), bytes((25, 50, 100, 128)))

    def test_abstand(self):
        r = (10, 10, 20, 20)
        self.assertLess(E.abstand_rund(20, 20, r, 4), 0)       # Mitte innen
        self.assertGreater(E.abstand_rund(10.2, 10.2, r, 4), 0)  # Ecke außen (abgerundet)
        self.assertAlmostEqual(E.abstand_rund(20, 10, r, 4), 0)  # Kante

    def test_ecken_nur_in_den_ecken(self):
        lw = self.leinwand()
        lw.ecken((10, 10, 40, 30), 8, self.BG)
        self.assertEqual(px(lw, 10, 10)[3], 255)          # äußerste Ecke voll abgedeckt
        self.assertEqual(px(lw, 49, 39)[3], 255)          # gegenüberliegende Ecke
        self.assertEqual(px(lw, 30, 25), (0, 0, 0, 0))    # Mitte frei
        self.assertEqual(px(lw, 30, 10), (0, 0, 0, 0))    # Kantenmitte frei
        self.assertEqual(px(lw, 9, 9), (0, 0, 0, 0))      # außerhalb der Kachel nichts
        self.assertEqual(px(lw, 17, 17), (0, 0, 0, 0))    # innerhalb des Radius frei
        # weiche Kante: es gibt Zwischenwerte
        alphas = {px(lw, x, y)[3] for x in range(10, 18) for y in range(10, 18)}
        self.assertTrue(any(0 < a < 255 for a in alphas))

    def test_ring_aussen_um_die_kachel(self):
        lw = self.leinwand(80, 70)
        rect = (15, 15, 50, 40)
        lw.ring(rect, 8, 2.0, 2.5, (0, 0x71, 0xE3))
        self.assertEqual(px(lw, 40, 35), (0, 0, 0, 0))     # innen nichts
        self.assertEqual(px(lw, 40, 15)[3], 0)             # Kachelkante selbst bleibt frei (2 px Abstand)
        self.assertGreater(px(lw, 40, 11)[3], 200)          # Ring oben
        self.assertGreater(px(lw, 40, 69 - 15 - 1 + 1 + 3)[3], 0)  # Ring unten (y = 15+40+3)
        self.assertGreater(px(lw, 11, 35)[3], 200)          # Ring links
        self.assertGreater(px(lw, 15 + 50 + 3, 35)[3], 200)  # Ring rechts
        self.assertEqual(px(lw, 11, 11)[3], 0)               # Ecke abgerundet: diagonal außen frei

    def test_zeichne_und_ziel(self):
        bild = {"bg": "#e8e8ed", "akzent": "#0071e3", "radius": 6,
                "ausgaben": {"A": {"kacheln": [[2, 2, 26, 46]], "fokus": [2, 2, 26, 46],
                                   "felder": [[2, 2, 26, 46], [32, 2, 26, 46]]}}}
        lw = self.leinwand()
        E.zeichne(lw, bild, "A")
        self.assertEqual(px(lw, 2, 2)[3], 255)
        E.zeichne(lw, bild, "A", ziel=1)
        self.assertGreater(px(lw, 45, 25)[3], 0)            # Zielfeld getönt
        self.assertEqual(px(lw, 15, 25), (0, 0, 0, 0))      # anderes Feld nicht
        E.zeichne(lw, bild, "A", ziel=1, quelle=0)
        self.assertGreater(px(lw, 15, 25)[3], 100)          # Ausgangsfeld abgeblasst
        E.zeichne(lw, bild, "unbekannt")                    # fremde Ausgabe: leer, kein Fehler
        self.assertEqual(bytes(lw.buf), bytes(len(lw.buf)))

    def test_ungueltige_rechtecke(self):
        lw = self.leinwand()
        for bad in ([1, 2, 3], [0, 0, -5, 5], [0, 0, 5, True], "x", [0, 0, 99999, 5]):
            with self.assertRaises(ValueError):
                E.zeichne(lw, {"ausgaben": {"A": {"kacheln": [bad]}}}, "A")

    def test_feld_bei(self):
        felder = [(12, 12, 622, 724), (646, 12, 622, 724)]
        self.assertEqual(E.feld_bei(felder, 300, 300), 0)
        self.assertEqual(E.feld_bei(felder, 900, 300), 1)
        self.assertEqual(E.feld_bei(felder, 641, 300), 1)    # im Abstand: nächstes Feld
        self.assertEqual(E.feld_bei(felder, 5, 790), 0)


class FakeEbene:
    def __init__(self):
        self.bilder = []
        self.gefangen = 0

    def bild(self, b):
        self.bilder.append(b)

    def fangen(self):
        self.gefangen += 1


class KernMitEbene(Base):
    def test_bild_und_rahmen(self):
        a = self.open("https://a.example/")
        self.assertTrue(self.core.rahmen)
        e = FakeEbene()
        self.core.set_ebene(e)
        self.assertFalse(self.core.rahmen)
        b = e.bilder[-1]["ausgaben"]["OUT-1"]
        self.assertEqual(b["kacheln"], [[0, 0, 640, 748]])
        self.assertIsNone(b["fokus"])  # nur eine Kachel: kein Fokusrahmen
        self.open("https://b.example/")
        b = e.bilder[-1]["ausgaben"]["OUT-1"]
        self.assertEqual(len(b["kacheln"]), 2)
        self.assertIsNotNone(b["fokus"])
        self.assertEqual(len(b["felder"]), 2)
        n = len(e.bilder)
        self.core.notify()               # keine Änderung am Bild -> nichts senden
        self.assertEqual(len(e.bilder), n)
        self.core.set_ebene(None)
        self.assertTrue(self.core.rahmen)
        del a

    def suche_bereit(self):
        self.core.suche_url = lambda: "http://127.0.0.1:7777/suche#token=s"
        self.core._start_suche()
        self.map_all()

    def test_offene_suche_ueber_der_kachel_ohne_rahmen(self):
        # Die Suche liegt genau über der aktiven Kachel: kein Fokusrahmen (die Suche hat den Fokus), Ecken bleiben
        self.suche_bereit()
        self.open("https://a.example/")
        self.open("https://b.example/")
        e = FakeEbene()
        self.core.set_ebene(e)
        self.assertIsNotNone(e.bilder[-1]["ausgaben"]["OUT-1"]["fokus"])
        self.core.open_search()
        b = e.bilder[-1]["ausgaben"]["OUT-1"]
        self.assertIsNone(b["fokus"])
        self.assertNotIn("loecher", b)
        self.assertEqual(len(b["kacheln"]), 2)
        self.core.close_search()
        b = e.bilder[-1]["ausgaben"]["OUT-1"]
        self.assertIsNotNone(b["fokus"])

    def test_offene_suche_ueber_der_flaeche_ausgespart(self):
        # Liegt die Suche über der ganzen Fläche (Editor in der Suche, suche.gross; winzige Kachel), malt die Ebene
        # dort nichts: weder Rahmen noch Ecken über ihrer Karte (Befund vom 6.12.: der Rahmen kreuzte die Karte)
        self.suche_bereit()
        self.core.set_layout(None, "quarters")
        self.open("https://a.example/")
        self.open("https://b.example/")
        e = FakeEbene()
        self.core.set_ebene(e)
        self.core.open_search()
        self.core.suche_gross()
        b = e.bilder[-1]["ausgaben"]["OUT-1"]
        self.assertEqual((b["fokus"], b["loecher"]), (None, [[0, 0, 1280, 748]]))
        self.core.close_search()
        self.assertNotIn("loecher", e.bilder[-1]["ausgaben"]["OUT-1"])

    def test_drag_start(self):
        e = FakeEbene()
        self.core.set_ebene(e)
        self.core.on_drag_start()
        self.assertEqual(e.gefangen, 1)

    def test_ablegen_tauscht(self):
        a = self.open("https://a.example/")
        b = self.open("https://b.example/")
        r = self.core.drop_tile("OUT-1", 100, 100, "OUT-1", 900, 100)
        self.assertTrue(r["moved"])
        self.assertEqual(r["getauscht"], b)
        st = {t["id"]: t["slot"] for o in self.core.snapshot()["outputs"] for t in o["tiles"]}
        self.assertEqual(st, {a: 1, b: 0})
        self.assertEqual(self.core.focused_tile, a)

    def test_ablegen_ins_leere_feld(self):
        self.core.set_layout(None, "quarters")
        a = self.open("https://a.example/")
        self.open("https://b.example/")
        r = self.core.drop_tile("OUT-1", 100, 100, "OUT-1", 900, 600)   # unten rechts ist frei
        self.assertTrue(r["moved"])
        self.assertIsNone(r["getauscht"])
        st = {t["id"]: (t["slot"], t["visible"]) for o in self.core.snapshot()["outputs"] for t in o["tiles"]}
        self.assertEqual(st[a], (3, True))

    def test_ablegen_ohne_kachel_oder_gleiches_feld(self):
        a = self.open("https://a.example/")
        self.assertFalse(self.core.drop_tile("OUT-1", 100, 100, "OUT-1", 200, 200)["moved"])
        self.core.close_tile(a)
        self.assertFalse(self.core.drop_tile("OUT-1", 100, 100, "OUT-1", 900, 100)["moved"])


class _Proc:
    """Beendete Ebene: keine Meldungen mehr, Code -15 (SIGTERM wie beim Sitzungsende)."""
    stdout = ()

    def wait(self):
        return -15


class _Kern:
    def __init__(self, fehler=None):
        self.shutting_down = False
        self.fehler = fehler
        self.aufrufe = []

    def set_ebene(self, e):
        self.aufrufe.append(e)
        if self.fehler is not None:
            raise self.fehler


class _Sway:
    def __init__(self):
        self.laeuft = True

    def running(self):
        return self.laeuft


class EndeDerEbene(unittest.TestCase):
    """Lese-Thread nach dem Ende der Ebene: Rückfall auf Sways Rahmen, Neustart – beim Sitzungsende ohne
    Traceback, auch wenn Sway im selben Moment weggeht (Wettlauf beim Herunterfahren)."""

    def dienst(self, kern, sway):
        from onehumanity_os.ebene_dienst import EbeneDienst
        d = EbeneDienst(kern, sway, {}, "/")
        d.ENDE_WARTEN_S = 0.3
        d.gestartet = 0

        def start():
            d.gestartet += 1
        d.start = start
        return d

    def test_absturz_rahmen_und_neustart(self):
        kern, sway = _Kern(), _Sway()
        d = self.dienst(kern, sway)
        d._lesen(_Proc())
        self.assertEqual((kern.aufrufe, d.gestartet), ([None], 1))

    def test_sitzungsende_vorher_gemeldet(self):
        kern, sway = _Kern(), _Sway()
        kern.shutting_down = True
        d = self.dienst(kern, sway)
        d._lesen(_Proc())
        self.assertEqual((kern.aufrufe, d.gestartet), ([], 0))

    def test_sway_geht_im_selben_moment_weg(self):
        import threading
        kern, sway = _Kern(BrokenPipeError(32, "Broken pipe")), _Sway()
        d = self.dienst(kern, sway)
        threading.Timer(0.1, lambda: setattr(sway, "laeuft", False)).start()
        with self.assertLogs("onehumanity_os.ebene", "INFO") as cm:
            d._lesen(_Proc())                                        # kein Traceback, kein Neustart
        self.assertEqual((kern.aufrufe, d.gestartet), ([None], 0))
        self.assertFalse([r for r in cm.records if r.levelname == "ERROR"])

    def test_fehler_ohne_sitzungsende_wird_gemeldet_und_neu_gestartet(self):
        kern, sway = _Kern(OSError(5, "E/A-Fehler")), _Sway()
        d = self.dienst(kern, sway)
        with self.assertLogs("onehumanity_os.ebene", "ERROR") as cm:
            d._lesen(_Proc())
        self.assertIn("Rahmen nach dem Ende der System-Ebene nicht gesetzt", cm.output[0])
        self.assertEqual(d.gestartet, 1)


EBENE_SKRIPT = r"""
import os, signal, sys, time
modus = sys.argv[1]
if modus == "stur":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
sys.stdout.write("bereit\n")
sys.stdout.flush()
if modus != "brav":
    time.sleep(60)                  # liest stdin nicht und merkt das Schließen nicht
while os.read(0, 65536):            # wie ebene.py: Ende von stdin -> Code 0
    pass
"""


class StoppDerEbene(unittest.TestCase):
    """stop() beim geordneten Beenden: stdin schließen, die Ebene endet selbst (Code 0); hängt sie, nach der Frist
    SIGTERM, dann SIGKILL. Kein Rückfall, kein Neustart, keine Warnung – bisher starb sie beim Sitzungsende mit -15,
    der Daemon meldete das wie einen Absturz und startete sie neu."""

    def stoppen(self, modus, frist=0.3):
        import subprocess
        import sys
        import threading
        import time
        from unittest import mock
        from onehumanity_os import ebene_dienst
        kern, sway = _Kern(), _Sway()
        d = ebene_dienst.EbeneDienst(kern, sway, {}, "/")
        d.gestartet = 0

        def start():
            d.gestartet += 1
        d.start = start
        d.proc = subprocess.Popen([sys.executable, "-I", "-c", EBENE_SKRIPT, modus], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE)
        self.addCleanup(lambda: d.proc.poll() is None and d.proc.kill())
        self.assertEqual(d.proc.stdout.readline(), b"bereit\n")
        leser = threading.Thread(target=d._lesen, args=(d.proc,), daemon=True)
        with mock.patch.object(ebene_dienst.log, "warning") as warnung, \
                mock.patch.object(ebene_dienst.log, "error") as fehler:
            leser.start()
            t0 = time.monotonic()
            d.stop(frist)
            dauer = time.monotonic() - t0
            leser.join(5)
        self.assertFalse(leser.is_alive())
        self.assertEqual((warnung.call_args_list, fehler.call_args_list), ([], []))
        self.assertEqual((kern.aufrufe, d.gestartet), ([], 0))
        return d.proc.returncode, dauer

    def test_endet_selbst_wenn_stdin_zu_ist(self):
        code, dauer = self.stoppen("brav")
        self.assertEqual(code, 0)
        self.assertLess(dauer, 0.3)

    def test_haengt_sigterm_nach_der_frist(self):
        code, dauer = self.stoppen("taub")
        self.assertEqual(code, -15)
        self.assertGreaterEqual(dauer, 0.3)

    def test_ignoriert_sigterm_dann_sigkill(self):
        code, dauer = self.stoppen("stur")
        self.assertEqual(code, -9)
        self.assertGreaterEqual(dauer, 0.6)

    def test_schon_beendet(self):
        from onehumanity_os.ebene_dienst import EbeneDienst
        d = EbeneDienst(_Kern(), _Sway(), {}, "/")
        d.stop()                                                # ohne Prozess: nichts zu tun
        self.assertTrue(d._stopping)


if __name__ == "__main__":
    unittest.main()
