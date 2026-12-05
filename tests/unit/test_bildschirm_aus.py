"""S0 (Stromsparen): Bildschirm dimmen und ausschalten nach X Minuten ohne Eingabe, Energie-Profil im Daemon."""
import os
import shutil
import tempfile
import time
import unittest

from onehumanity_os import commands
from onehumanity_os import ebene as E
from onehumanity_os import einstellungen as ES
from onehumanity_os.core import ApiError
from onehumanity_os.einstellungen import Einstellungen
from tests.unit.test_core import Base
from tests.unit.test_ebene import FakeEbene
from tests.unit.test_einstellungen import FalscherDienst


class KernDimmenUndAus(Base):
    def setUp(self):
        Base.setUp(self)
        self.e = FakeEbene()
        self.core.set_ebene(self.e)

    def bild(self):
        return self.core._ebene_bild()

    def test_zeiten_im_bild(self):
        self.assertEqual((self.bild()["dimmen"], self.bild()["aus"], self.bild()["gedimmt"]), (0, 0, False))
        self.core.bildschirm_aus_setzen(600)
        self.assertEqual((self.bild()["dimmen"], self.bild()["aus"]), (300, 600))   # gedimmt nach der Hälfte
        self.assertEqual(self.e.bilder[-1]["aus"], 600)                              # sofort an die Ebene
        self.core.bildschirm_aus_setzen(0)
        self.assertEqual((self.bild()["dimmen"], self.bild()["aus"]), (0, 0))

    def test_dimmen_mit_flaeche_und_wach(self):
        self.core.bildschirm_aus_setzen(120)
        self.core.on_dimmen()
        self.assertTrue(self.bild()["gedimmt"])
        self.assertTrue(self.e.bilder[-1]["gedimmt"])
        self.core.on_dimmen()                              # zweimal: nichts Neues
        self.core.on_wach()
        self.assertFalse(self.bild()["gedimmt"])
        self.assertFalse(self.e.bilder[-1]["gedimmt"])
        self.assertEqual(self.comp.power, [])              # nur gedimmt, nie aus

    def test_dimmen_ueber_hintergrundbeleuchtung(self):
        aufrufe = []
        self.core.helligkeit_dimmen = lambda an: aufrufe.append(an) or True
        self.core.bildschirm_aus_setzen(120)
        self.core.on_dimmen()
        self.assertEqual(aufrufe, [True])
        self.assertFalse(self.bild()["gedimmt"])           # keine Fläche: die Beleuchtung dimmt
        self.assertTrue(self.core.gedimmt)
        self.core.on_wach()
        self.assertEqual(aufrufe, [True, False])
        self.assertFalse(self.core.gedimmt)

    def test_hintergrundbeleuchtung_kaputt_dann_flaeche(self):
        def kaputt(an):
            raise OSError("Dienst weg")
        self.core.helligkeit_dimmen = kaputt
        self.core.bildschirm_aus_setzen(120)
        self.core.on_dimmen()
        self.assertTrue(self.bild()["gedimmt"])
        self.core.on_wach()                                # ruft den Haken nicht noch einmal (Fläche)
        self.assertFalse(self.bild()["gedimmt"])

    def test_ohne_beleuchtung_meldet_der_haken_false(self):
        self.core.helligkeit_dimmen = lambda an: False
        self.core.bildschirm_aus_setzen(120)
        self.core.on_dimmen()
        self.assertTrue(self.bild()["gedimmt"])

    def test_aus_und_wach(self):
        self.core.bildschirm_aus_setzen(120)
        self.core.on_dimmen()
        self.core.on_aus()
        self.core.on_aus()
        self.assertEqual(self.comp.power, [False])
        self.core.on_wach()
        self.assertEqual(self.comp.power, [False, True])
        self.assertFalse(self.core.gedimmt)
        self.core.on_wach()                                # zweites "wach": nichts mehr zu tun
        self.assertEqual(self.comp.power, [False, True])

    def test_nie_heisst_nie(self):
        self.core.on_dimmen()
        self.core.on_aus()
        self.assertEqual(self.comp.power, [])
        self.assertFalse(self.bild()["gedimmt"])

    def test_neue_zeit_weckt(self):
        self.core.bildschirm_aus_setzen(120)
        self.core.on_aus()
        self.core.bildschirm_aus_setzen(600)
        self.assertEqual(self.comp.power, [False, True])

    def test_neue_ebene_weckt(self):
        self.core.bildschirm_aus_setzen(120)
        self.core.on_dimmen()
        self.core.on_aus()
        self.core.set_ebene(FakeEbene())                   # die neue kennt den Leerlauf nicht
        self.assertEqual(self.comp.power, [False, True])
        self.assertFalse(self.core.gedimmt)

    def test_gesperrt_wird_trotzdem_gedimmt(self):
        self.core.bildschirm_aus_setzen(120)
        self.core.sperre_url = "http://127.0.0.1:7777/sperre#token=x"
        self.core.on_dimmen()
        self.assertTrue(self.bild()["gedimmt"])


class EbeneMeldungen(unittest.TestCase):
    """Leerlauf-Meldungen der Ebene ohne Wayland: eine Attrappe der Verbindung."""

    class _C:
        def __init__(self):
            self.gesendet, self.handlers, self._n = [], {}, 100

        def new_id(self, handler):
            self._n += 1
            self.handlers[self._n] = handler
            return self._n

        def send(self, obj, op, data=b""):
            self.gesendet.append((obj, op))

    def setUp(self):
        self.eb = object.__new__(E.Ebene)
        self.eb.c = self._C()
        self.eb.idle, self.eb.seat = 7, 8
        self.eb.meldungen, self.eb.schlaf, self.eb._fehlt_gemeldet = {}, False, False
        self.out = []
        self.eb.melde = self.out.append

    def ereignis(self, name, op):
        self.eb.c.handlers[self.eb.meldungen[name][1]](op, None)

    def test_drei_meldungen_unabhaengig(self):
        for name, s in (("leerlauf", 300), ("dimmen", 60), ("aus", 120)):
            self.eb._leerlauf(s, name)
        self.assertEqual([g for g in self.eb.c.gesendet if g[1] == E.IDLE_GET_NOTIFICATION], [(7, 1)] * 3)
        self.ereignis("dimmen", E.EV_IDLE_IDLED)
        self.ereignis("aus", E.EV_IDLE_IDLED)
        self.ereignis("dimmen", E.EV_IDLE_RESUMED)
        self.ereignis("aus", E.EV_IDLE_RESUMED)          # nur ein "wach"
        self.ereignis("leerlauf", E.EV_IDLE_IDLED)
        self.ereignis("leerlauf", E.EV_IDLE_RESUMED)     # Sperren kennt kein "wach"
        self.assertEqual(self.out, [{"dimmen": True}, {"aus": True}, {"wach": True}, {"leerlauf": True}])

    def test_neue_zeit_ersetzt_alte_meldung(self):
        self.eb._leerlauf(60, "dimmen")
        alt = self.eb.meldungen["dimmen"][1]
        self.eb._leerlauf(60, "dimmen")                    # gleiche Zeit: nichts
        self.eb._leerlauf(120, "dimmen")
        self.assertIn((alt, E.IDLE_NOTIFICATION_DESTROY), self.eb.c.gesendet)
        self.assertNotIn(alt, self.eb.c.handlers)
        self.eb._leerlauf(0, "dimmen")                     # aus: keine Meldung mehr
        self.assertEqual(self.eb.meldungen["dimmen"], [0, None])

    def test_ohne_idle_protokoll_einmal_melden(self):
        self.eb.idle = None
        self.eb._leerlauf(60, "dimmen")
        self.eb._leerlauf(120, "aus")
        self.assertEqual(self.out, [{"leerlauf_fehlt": True}])


class EbeneZeichnetDimmen(unittest.TestCase):
    BILD = {"bg": "#ffffff", "ausgaben": {"A": {"kacheln": [[0, 0, 20, 30]], "plus": [[20, 0, 20, 30]],
                                                "felder": [], "fokus": None}}}

    def malen(self, **extra):
        lw = E.Leinwand(bytearray(40 * 30 * 4), 40, 30)
        E.zeichne(lw, dict(self.BILD, **extra), "A")
        return lw

    def test_gedimmt_ist_dasselbe_bild_unter_schwarz(self):
        """Runde Ecken, Plus und Rahmen bleiben, nur dunkler: Schwarz mit DIMM_ALPHA "over" das normale Bild."""
        hell, dunkel = self.malen(), self.malen(gedimmt=True)
        k = 1.0 - E.DIMM_ALPHA
        for x, y in ((0, 0), (19, 29), (10, 15), (30, 15), (24, 4), (39, 29)):
            i = (y * 40 + x) * 4
            vorher = bytes(hell.buf[i:i + 4])
            erwartet = bytes([int(c * k + 0.5) for c in vorher[:3]] +
                             [min(255, int(255 * E.DIMM_ALPHA + vorher[3] * k + 0.5))])
            self.assertEqual(bytes(dunkel.buf[i:i + 4]), erwartet, (x, y))
        self.assertEqual(bytes(hell.buf[0:4]), bytes((255, 255, 255, 255)))      # Ecke der Kachel: Hintergrund
        self.assertEqual(bytes(dunkel.buf[0:4]), bytes((102, 102, 102, 255)))    # ... gedimmt: 40 % davon
        mitte = (15 * 40 + 10) * 4
        self.assertEqual(bytes(dunkel.buf[mitte:mitte + 4]), bytes(E.pixel((0, 0, 0), E.DIMM_ALPHA)))  # über der Kachel

    def test_abdunkeln_ganzer_puffer_mit_versatz(self):
        """Auch im mmap-Ausschnitt (Versatz, zweiter Puffer): nur der eigene Teil wird dunkler."""
        w, h = 4, 2
        buf = bytearray(b"\x07" * 4) + bytearray(E.pixel((200, 100, 50), 1.0) * (w * h)) + bytearray(b"\x07" * 4)
        lw = E.Leinwand(buf, w, h, off=4)
        lw.abdunkeln(0.6)
        self.assertEqual(bytes(buf[:4]), b"\x07" * 4)
        self.assertEqual(bytes(buf[-4:]), b"\x07" * 4)
        self.assertEqual(bytes(buf[4:8]), bytes((20, 40, 80, 255)))             # B, G, R × 0,4; deckend bleibt deckend

    def test_ohne_gedimmt_wie_bisher(self):
        w, h = 40, 30
        lw = E.Leinwand(bytearray(w * h * 4), w, h)
        E.zeichne(lw, {"bg": "#000000", "ausgaben": {"A": {"kacheln": [], "felder": [], "fokus": None}}}, "A")
        self.assertEqual(bytes(lw.buf), bytes(w * h * 4))


class DaemonEinstellungen(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp(dir="/tmp")    # kurzer Pfad (Unix-Socket)
        self.addCleanup(shutil.rmtree, self.tmp)
        self.sock = os.path.join(self.tmp, "d.sock")
        self.es = Einstellungen(self.core, self.tmp, socket_pfad=self.sock, timeout=2)
        self.reg = commands.build(self.core, None, None, einstellungen=self.es)

    def test_pruefen(self):
        for gut in ({"bildschirm_aus": 0}, {"bildschirm_aus": 30}, {"energie_profil": "sparen"}):
            ES.pruefe(gut)
        for schlecht in ({"bildschirm_aus": 3}, {"bildschirm_aus": True}, {"bildschirm_aus": "10"},
                         {"energie_profil": "turbo"}, {"energie_profil": None}):
            with self.assertRaises(ValueError):
                ES.pruefe(schlecht)

    def test_bildschirm_aus_standard_10_min(self):
        self.es.anwenden()
        self.assertEqual(self.core.bildschirm_aus_s, 600)
        self.assertEqual(self.es.zustand()["bildschirm_aus"], 10)

    def test_bildschirm_aus_setzen_und_merken(self):
        self.reg.call("bildschirm.automatisch", {"minuten": 2})
        self.assertEqual(self.core.bildschirm_aus_s, 120)
        neu = Einstellungen(self.core, self.tmp, socket_pfad=self.sock, timeout=2)
        self.assertEqual(neu.bildschirm_aus, 2)
        for falsch in ({"minuten": 3}, {"minuten": True}, {}):
            with self.assertRaises(ApiError):
                self.reg.call("bildschirm.automatisch", falsch)

    def test_energieprofil_geht_an_den_dienst_und_wird_gemerkt(self):
        f = FalscherDienst(self.sock, lambda a: {"ok": True, "ergebnis": {"profil": a["args"]["profil"]}})
        f.start()
        self.addCleanup(f.s.close)
        self.reg.call("energieprofil.setzen", {"profil": "leistung"})
        self.assertEqual(f.anfragen[-1], {"befehl": "energie.profil", "args": {"profil": "leistung"}})
        self.assertEqual(Einstellungen(self.core, self.tmp, socket_pfad=self.sock).werte["energie_profil"],
                         "leistung")
        with self.assertRaises(ApiError):
            self.reg.call("energieprofil.setzen", {"profil": "turbo"})

    def test_profil_nicht_verfuegbar_wird_nicht_gemerkt(self):
        f = FalscherDienst(self.sock, lambda a: {"ok": False, "code": "not_available", "meldung": "kein Profil"})
        f.start()
        self.addCleanup(f.s.close)
        with self.assertRaises(ApiError) as cm:
            self.reg.call("energieprofil.setzen", {"profil": "sparen"})
        self.assertEqual(cm.exception.status, 409)
        self.assertNotIn("energie_profil", self.es.werte)

    def test_gespeichertes_profil_beim_start(self):
        f = FalscherDienst(self.sock, lambda a: {"ok": True, "ergebnis": {}})
        f.start()
        self.addCleanup(f.s.close)
        self.es.werte["energie_profil"] = "sparen"
        self.es._profil_anwenden(versuche=1, pause=0)
        self.assertEqual(f.anfragen[-1], {"befehl": "energie.profil", "args": {"profil": "sparen"}})

    def test_dimmen_haken_nur_mit_beleuchtung(self):
        self.assertFalse(self.es.helligkeit_dimmen(True))   # Beleuchtung unbekannt: die Ebene dimmt
        werte = {"prozent": 80}
        def antwort(a):
            if a["befehl"] == "status":
                return {"ok": True, "ergebnis": {"helligkeit": dict(werte, verfuegbar=True)}}
            werte["prozent"] = a["args"]["prozent"]
            return {"ok": True, "ergebnis": dict(werte)}
        f = FalscherDienst(self.sock, antwort)
        f.start()
        self.addCleanup(f.s.close)
        self.es._dimmen_vorbereiten(versuche=1, pause=0)
        self.es._dimmen(True)
        self.assertEqual(werte["prozent"], 24)              # 30 % der eingestellten Helligkeit
        self.es._dimmen(False)
        self.assertEqual(werte["prozent"], 80)
        self.assertTrue(self.es.helligkeit_dimmen(True))

    def test_dimmen_und_wecken_fast_gleichzeitig(self):
        """Wecken kommt, bevor der Thread des Dimmens läuft: Es bleibt hell, auch wenn das Dimmen zuletzt läuft."""
        werte = {"prozent": 80}
        def antwort(a):
            if a["befehl"] == "status":
                return {"ok": True, "ergebnis": {"helligkeit": dict(werte, verfuegbar=True)}}
            werte["prozent"] = a["args"]["prozent"]
            return {"ok": True, "ergebnis": dict(werte)}
        f = FalscherDienst(self.sock, antwort)
        f.start()
        self.addCleanup(f.s.close)
        self.es._dimmen_vorbereiten(versuche=1, pause=0)
        gestartet = []

        class Faden:
            def __init__(self, target, name=None, daemon=None):
                self.target = target

            def start(self):
                gestartet.append(self.target)
        alt = ES.threading.Thread
        ES.threading.Thread = Faden
        try:
            self.assertTrue(self.es.helligkeit_dimmen(True))
            self.assertTrue(self.es.helligkeit_dimmen(False))
        finally:
            ES.threading.Thread = alt
        for t in reversed(gestartet):           # der Thread des Weckens läuft zuerst, der des Dimmens zuletzt
            t()
        self.assertEqual(werte["prozent"], 80)
        self.assertIsNone(self.es._vor_dimmen)
        self.es.helligkeit_dimmen(True)         # danach ganz normal: dimmen …
        frist = time.monotonic() + 2
        while werte["prozent"] != 24 and time.monotonic() < frist:
            time.sleep(0.01)
        self.assertEqual(werte["prozent"], 24)


if __name__ == "__main__":
    unittest.main()
