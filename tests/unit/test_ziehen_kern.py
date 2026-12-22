"""Ziehen und Ablegen über Kacheln hinweg (PLAN.md 3zk, cog ab Patch 0025): der Ablauf im Kern (Ziel bestimmen,
fragen, hervorheben, ablegen), Dateien aus Dateien in Seiten und der Kanal in tiles mit einem Fake-cog. Die Zeilen
selbst prüft test_ziehen.py, den Ablauf mit echtem Zeiger der VM-Test (tests/vm/test_ziehen.py)."""
import base64
import os
import shutil
import socket
import sys
import tempfile
import time
import unittest
from unittest import mock

from onehumanity_os import commands
from onehumanity_os import core as C
from onehumanity_os import dateiwahl as W
from onehumanity_os import tiles
from onehumanity_os import ziehen as Z
from onehumanity_os.dateien import Dateien
from onehumanity_os.notizen import Notizen
from tests.unit.test_ablegen import PNG, Ebene2, mit_ansicht
from tests.unit.test_core import Base, FakeProc
from tests.unit.test_dateiwahl import warte_bis


def b64(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


class ZProc(FakeProc):
    """Prozess einer Kachel mit dem Kanal zum Ziehen (wie tiles.WebviewProcess): zz sind die gesendeten Zeilen."""

    def __init__(self, *a, **_kw):
        super().__init__(*a)
        self.on_ziehen = None
        self.ziehen_basis = None
        self.on_dateiwahl = None
        self.hochladen = None
        self.dateiwahl_ordner = None
        self.zz = []
        self.kanal = True

    def start(self):
        super().start()
        if self.on_dateiwahl is not None and self.hochladen is not None:
            self.dateiwahl_ordner = self.hochladen.neu()

    def ziehen_senden(self, zeile):
        if self.on_ziehen is None or self.stopping or not self.kanal:
            return False
        self.zz.append(zeile)
        return True

    def melden(self, *ereignis):
        """Wie der Leser in tiles: cog meldet ein Ereignis."""
        self.on_ziehen(self, tuple(ereignis))

    def zeilen(self):
        z, self.zz = self.zz, []
        return z


class KernBasis(Base):
    def setUp(self):
        Base.setUp(self)
        mit_ansicht(self)
        alt = self.core.make_process

        def make(key, url, bg, on_exit, on_url=None, **kw):
            if kw:
                return alt(key, url, bg, on_exit, on_url, **kw)
            p = ZProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p
        self.core.make_process = make
        self.core.ziehen_cog = True                       # wie mit unserem cog (Patch 0025)
        self.core.dateien_url = lambda: "http://127.0.0.1:7777/dateien#token=d"
        self.core.system_urls["notizen"] = lambda: "http://127.0.0.1:7777/notizen#token=n"
        self.core.system_urls["einstellungen"] = lambda: "http://127.0.0.1:7777/einstellungen#token=e"
        self.ebene = Ebene2()
        self.core.set_ebene(self.ebene)                   # ohne Rahmen: die Ansicht ist das ganze Feld
        self.eingefuegt = []
        self.core.notiz_einfuegen = self.eingefuegt.append
        self.core.set_layout("OUT-1", "halves")

    def bereit(self, tid):
        self.map_all()
        self.core.kachel_bereit(self.core.tiles[tid].art)
        return tid

    def proc(self, tid):
        return self.core.tiles[tid].proc

    def ablage(self):
        return self.ebene.bilder[-1]["ausgaben"]["OUT-1"].get("ablage")


class AusSeiten(KernBasis):
    """Ziehen aus einer Web-Kachel (links, 0–640) auf eine andere (rechts, 640–1280)."""

    def setUp(self):
        KernBasis.setUp(self)
        self.a = self.open("https://a.example/")
        self.b = self.open("https://b.example/seite")
        self.assertEqual((self.rect(self.a), self.rect(self.b)), ((0, 0, 640, 748), (640, 0, 640, 748)))
        self.pa, self.pb = self.proc(self.a), self.proc(self.b)
        self.core.focus_tile(self.a)                      # dort beginnt das Ziehen

    def test_verkabelt(self):
        self.assertEqual(self.pa.on_ziehen, self.core._on_ziehen)
        self.core.tiles[self.b].current_url = "https://b.example/weiter"
        self.assertEqual(self.pb.ziehen_basis(), "https://b.example/weiter")
        self.core.ziehen_cog = False                      # älteres cog: kein Kanal
        c = self.core.open_tile("https://c.example/")["id"]
        self.assertIsNone(self.proc(c).on_ziehen)

    def test_text_auf_die_andere_seite(self):
        self.pa.melden("start", "auswahl", {"text/plain": "Hallo", "text/html": "<b>Hallo</b>"})
        self.pa.melden("lage", 900, 300)                  # global (900, 300): in der rechten Kachel bei (260, 300)
        self.assertEqual(self.pb.zeilen(), [b"ueber 1 260 300 text/plain,text/html\n"])
        self.assertIsNone(self.ablage())                  # erst, wenn die Seite es nimmt
        self.pb.melden("ueber-antwort", 1, True)
        self.assertEqual(self.pa.zeilen(), [b"ziel 1\n"])
        self.assertEqual(self.ablage(), [640, 0, 640, 748])
        self.pa.melden("lage", 950, 310)
        self.assertEqual(self.pb.zeilen(), [b"ueber 2 310 310 text/plain,text/html\n"])
        self.pb.melden("ueber-antwort", 2, True)
        self.assertEqual(self.pa.zeilen(), [])            # keine Änderung, keine Zeile
        self.pa.melden("ende", 950, 310)
        self.assertEqual(self.pb.zeilen(), [("fallen 3 310 310 text/plain=%s text/html=%s\n" % (
            b64("Hallo"), b64("<b>Hallo</b>"))).encode("ascii")])
        self.assertIsNone(self.ablage())
        self.assertEqual(self.pa.zeilen(), [])            # wartet auf die Seite
        self.assertNotEqual(self.core.focused_tile, self.b)
        self.pb.melden("gefallen", 3, True)
        self.assertEqual(self.pa.zeilen(), [b"fertig 1\n"])
        self.assertEqual(self.core.focused_tile, self.b)  # dort geht es weiter (Text im Feld)
        self.assertEqual(self.core._zz_fallen, {})

    def test_seite_nimmt_nicht(self):
        self.pa.melden("start", "link", {"text/uri-list": "https://x.example/", "text/plain": "https://x.example/"})
        self.pa.melden("lage", 900, 300)
        self.pb.melden("ueber-antwort", 1, False)
        self.assertEqual(self.pa.zeilen(), [])
        self.assertIsNone(self.ablage())
        # wie im Browser: Sie sagte zur letzten Lage nein, also kein drop, und sie sieht die Daten nie
        self.pa.melden("ende", 900, 300)
        self.assertEqual(self.pb.zeilen(), [b"ueber 1 260 300 text/plain,text/uri-list\n", b"weg\n"])
        self.assertEqual(self.pa.zeilen(), [b"fertig 0\n"])
        self.assertEqual((self.core._zug, self.core._zz_fallen), (None, {}))
        self.assertNotEqual(self.core.focused_tile, self.b)

    def test_antwort_steht_aus_die_seite_entscheidet(self):
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("lage", 900, 300)
        self.pb.melden("ueber-antwort", 1, False)
        self.pa.melden("lage", 950, 300)                  # neue Lage, die Antwort darauf steht noch aus
        self.pb.zeilen()
        self.pa.melden("ende", 950, 300)
        self.assertEqual(self.pb.zeilen(), [("fallen 3 310 300 text/plain=%s\n" % b64("x")).encode("ascii")])
        self.pb.melden("gefallen", 3, True)
        self.assertEqual(self.pa.zeilen(), [b"fertig 1\n"])
        self.assertEqual(self.core.focused_tile, self.b)

    def test_wechsel_zurueck_und_ohne_ziel(self):
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("lage", 900, 300)
        self.pb.melden("ueber-antwort", 1, True)
        self.pa.zeilen()
        # zurück über die eigene Ansicht: "weg" an die Seite, die Quelle zeigt ihren Zeiger selbst
        self.pa.melden("drinnen")
        self.assertEqual(self.pb.zeilen(), [b"ueber 1 260 300 text/plain\n", b"weg\n"])
        self.assertEqual(self.pa.zeilen(), [b"ziel 0\n"])
        self.assertIsNone(self.ablage())
        # über der Leiste (unten) und neben dem Bildschirm: kein Ziel, nichts gesendet
        for x, y in ((900, 770), (1400, 300), (-50, 300)):
            self.pa.melden("lage", x, y)
        self.assertEqual(self.pb.zeilen(), [])
        self.pa.melden("ende", 900, 770)
        self.assertEqual(self.pa.zeilen(), [b"fertig 0\n"])
        self.assertIsNone(self.core._zug)

    def test_alte_antworten_zaehlen_nicht(self):
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("lage", 900, 300)
        self.pa.melden("lage", 901, 300)
        self.pb.melden("ueber-antwort", 2, True)
        self.pb.melden("ueber-antwort", 1, False)         # ältere Antwort: zählt nicht mehr
        self.assertEqual(self.pa.zeilen(), [b"ziel 1\n"])
        self.pa.melden("ueber-antwort", 3, False)         # nicht das Ziel: zählt nicht
        self.assertEqual(self.pa.zeilen(), [])
        self.pb.melden("gefallen", 2, True)               # nichts dazu abgelegt
        self.assertEqual(self.pa.zeilen(), [])

    def test_abbruch_und_neues_ziehen(self):
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("lage", 900, 300)
        self.pb.melden("ueber-antwort", 1, True)
        self.pa.melden("abbruch")                         # Esc in der Quelle
        self.assertEqual(self.pb.zeilen()[-1], b"weg\n")
        self.assertIsNone(self.ablage())
        self.assertIsNone(self.core._zug)
        self.pa.melden("lage", 900, 300)                  # ohne Ziehen: nichts
        self.pa.melden("ende", 900, 300)
        self.assertEqual(self.pa.zeilen(), [b"ziel 1\n", b"fertig 0\n"])
        # neues Ziehen ersetzt ein altes (dessen Ziel bekommt "weg")
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("lage", 900, 300)
        self.pa.melden("start", "bild", {"text/uri-list": "https://a.example/b.png"})
        self.assertEqual(self.pb.zeilen(), [b"ueber 2 260 300 text/plain\n", b"weg\n"])
        self.pa.melden("vorbei")                          # doch in der eigenen Seite abgelegt
        self.assertIsNone(self.core._zug)

    def test_antwort_aus_frueherem_ziehen_zaehlt_nicht(self):
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("lage", 900, 300)                  # ueber 1
        self.pa.melden("abbruch")
        self.pa.melden("start", "auswahl", {"text/plain": "y"})
        self.pa.melden("lage", 900, 300)                  # ueber 2
        self.pb.melden("ueber-antwort", 1, True)          # spät, aus dem ersten Ziehen
        self.assertEqual(self.pa.zeilen(), [])
        self.pb.melden("ueber-antwort", 2, True)
        self.assertEqual(self.pa.zeilen(), [b"ziel 1\n"])

    def test_ziel_endet(self):
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("lage", 900, 300)
        self.pb.melden("ueber-antwort", 1, True)
        self.pa.zeilen()
        self.pb.melden("zu")                              # cog des Ziels beendet
        self.assertEqual(self.pa.zeilen(), [b"ziel 0\n"])
        self.assertIsNone(self.ablage())
        self.pa.melden("lage", 901, 300)                  # neuer Prozess: wieder fragen
        self.assertEqual(self.pb.zeilen()[-1], b"ueber 2 261 300 text/plain\n")
        self.pa.melden("zu")                              # cog der Quelle beendet
        self.assertIsNone(self.core._zug)
        self.assertEqual(self.pb.zeilen()[-1], b"weg\n")

    def test_ohne_antwort_nach_dem_ablegen(self):
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        with mock.patch.object(C, "ZIEHEN_WARTEN_S", 0.05):
            self.pa.melden("ende", 900, 300)
            self.assertTrue(warte_bis(lambda: self.pa.zz == [b"fertig 0\n"], 2.0))
        self.assertEqual(self.core._zz_fallen, {})
        self.pb.melden("gefallen", 1, True)               # zu spät: nichts mehr
        self.assertEqual(self.pa.zeilen(), [b"fertig 0\n"])
        self.assertNotEqual(self.core.focused_tile, self.b)

    def test_ziel_endet_vor_der_antwort(self):
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("ende", 900, 300)
        self.pb.melden("zu")
        self.assertEqual(self.pa.zeilen(), [b"fertig 0\n"])
        self.assertEqual(self.core._zz_fallen, {})

    def test_nicht_unter_der_suche_und_nicht_gesperrt(self):
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        with mock.patch.object(self.core, "_suche_offen", return_value=True):
            self.core._suche_lage = (640, 0, 640, 400)
            self.pa.melden("lage", 900, 300)              # unter der Suche
            self.assertEqual(self.pb.zeilen(), [])
            self.pa.melden("lage", 900, 500)              # darunter wieder die Seite
            self.assertEqual(self.pb.zeilen(), [b"ueber 1 260 500 text/plain\n"])
        self.core.gesperrt = True
        self.pa.melden("lage", 900, 300)
        self.assertEqual(self.pb.zeilen(), [b"weg\n"])
        self.pa.melden("ende", 900, 300)
        self.assertEqual(self.pa.zeilen(), [b"fertig 0\n"])

    def test_ohne_daten_kein_ziel(self):
        self.pa.melden("start", "element", {})
        self.pa.melden("lage", 900, 300)
        self.assertEqual(self.pb.zeilen(), [])
        self.pa.melden("ende", 900, 300)
        self.assertEqual(self.pa.zeilen(), [b"fertig 0\n"])

    def test_versteckte_kachel_ist_kein_ziel(self):
        self.core.tiles[self.b].applied = ((640, 0, 640, 748), C.UNSICHTBAR)
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("lage", 900, 300)
        self.assertEqual(self.pb.zeilen(), [])


class AufSystemKacheln(KernBasis):
    def setUp(self):
        KernBasis.setUp(self)
        self.a = self.open("https://a.example/")
        self.pa = self.proc(self.a)

    def test_text_auf_notizen(self):
        n = self.bereit(self.core.open_tile(None, art="notizen")["id"])
        self.assertEqual(self.rect(n), (640, 0, 640, 748))
        self.pa.melden("start", "auswahl", {"text/plain": "Merken", "text/html": "<i>Merken</i>"})
        self.pa.melden("lage", 900, 300)
        self.assertEqual(self.pa.zeilen(), [b"ziel 1\n"])           # Notizen nimmt Text gleich
        self.assertEqual(self.ablage(), [640, 0, 640, 748])
        self.pa.melden("ende", 900, 300)
        self.assertEqual(self.pa.zeilen(), [b"fertig 1\n"])
        self.assertEqual(self.eingefuegt, ["Merken"])
        self.assertEqual(self.core.focused_tile, n)
        self.assertIsNone(self.ablage())
        # ein Bild: die Adresse
        self.pa.melden("start", "bild", {"text/uri-list": "https://a.example/b.png\r\nhttps://a.example/c.png"})
        self.pa.melden("ende", 900, 300)
        self.assertEqual(self.eingefuegt[-1], "https://a.example/b.png")
        # zu groß für eine Notiz oder nur HTML: Notizen nimmt es nicht
        for daten in ({"text/plain": "x" * (Z.NOTIZ_MAX + 1)}, {"text/html": "<b>x</b>"}):
            self.pa.zeilen()
            self.pa.melden("start", "auswahl", daten)
            self.pa.melden("lage", 900, 300)
            self.pa.melden("ende", 900, 300)
            self.assertEqual(self.pa.zeilen(), [b"fertig 0\n"])
        self.assertEqual(len(self.eingefuegt), 2)

    def test_andere_system_kacheln_nehmen_nichts(self):
        e = self.bereit(self.core.open_tile(None, art="einstellungen")["id"])
        self.assertEqual(self.rect(e), (640, 0, 640, 748))
        self.pa.melden("start", "auswahl", {"text/plain": "x"})
        self.pa.melden("lage", 900, 300)
        self.pa.melden("ende", 900, 300)
        self.assertEqual(self.pa.zeilen(), [b"fertig 0\n"])
        self.assertEqual(self.proc(e).zz, [])

    def test_system_kachel_zieht_nicht(self):
        e = self.bereit(self.core.open_tile(None, art="einstellungen")["id"])
        pe = self.proc(e)
        self.assertIsNone(pe.on_ziehen)                   # bekommt keinen Kanal
        self.core._on_ziehen(pe, ("start", "auswahl", {"text/plain": "x"}))
        self.assertIsNone(self.core._zug)


class DateienInSeiten(KernBasis):
    """Datei aus Dateien (links) auf eine Web-Kachel (rechts): über den Upload-Ordner der Kachel."""

    def setUp(self):
        KernBasis.setUp(self)
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.core.dateiwahl_cog = True
        self.core.hochladen = W.Hochladen(os.path.join(self.tmp, "Dateien", W.ORDNER))
        self.core.dateiwahl_url = lambda nr, m, e, f: "http://127.0.0.1:7777/dateiwahl#token=w"
        self.d = self.bereit(self.core.open_tile(None, art="dateien")["id"])
        self.w = self.open("https://upload.example/")
        self.pw = self.proc(self.w)
        self.assertTrue(self.core.hochladen.gehoert(self.pw.dateiwahl_ordner))
        self.core.focus_tile(self.d)
        self.bereitgestellt = []

    def bereitstellen(self, ordner):
        self.bereitgestellt.append(ordner)
        return os.path.join(ordner, "abc", "Foto 1.png")

    def test_hervorheben_erst_wenn_die_seite_nimmt(self):
        r = self.core.datei_ziehen(15000, 5000, "bild", False, name="Foto 1.png")
        self.assertEqual(r, {"ziel": None})
        self.assertEqual(self.pw.zeilen(), [b"ueber 1 320 374 Files:image/png\n"])
        self.pw.melden("ueber-antwort", 1, True)
        self.assertEqual(self.ablage(), [640, 0, 640, 748])
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "bild", False, name="Foto 1.png"), {"ziel": "seite"})
        self.assertEqual(self.pw.zeilen(), [b"ueber 2 320 374 Files:image/png\n"])
        # zurück über Dateien: "weg"
        self.assertEqual(self.core.datei_ziehen(0, 0, None, False, ende=True), {"ziel": None})
        self.assertEqual(self.pw.zeilen(), [b"weg\n"])
        self.assertIsNone(self.ablage())

    def test_ablegen(self):
        self.core.datei_ziehen(15000, 5000, "bild", False, name="Foto 1.png")
        self.pw.melden("ueber-antwort", 1, True)
        self.pw.zeilen()
        r = self.core.datei_ablegen(15000, 5000, "Eingang", "Foto 1.png", "bild", False,
                                    bereitstellen=self.bereitstellen)
        self.assertEqual(r, {"abgelegt": "seite", "id": self.w})
        self.assertEqual(self.bereitgestellt, [self.pw.dateiwahl_ordner])
        pfad = os.path.join(self.pw.dateiwahl_ordner, "abc", "Foto 1.png")
        self.assertEqual(self.pw.zeilen(), [("fallen 2 320 374 datei=%s\n" % b64(pfad)).encode("ascii")])
        self.assertIsNone(self.ablage())
        self.assertNotEqual(self.core.focused_tile, self.w)
        self.pw.melden("gefallen", 2, True)
        self.assertEqual(self.core.focused_tile, self.w)

    def test_ohne_upload_ordner_oder_kanal_kein_ziel(self):
        self.pw.dateiwahl_ordner = None
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "bild", False, name="a.png"), {"ziel": None})
        self.assertEqual(self.core.datei_ablegen(15000, 5000, "Eingang", "a.png", "bild", False,
                                                 bereitstellen=self.bereitstellen), {"abgelegt": None})
        self.assertEqual((self.pw.zz, self.bereitgestellt), ([], []))

    def test_alte_antwort_zaehlt_nicht(self):
        self.core.datei_ziehen(15000, 5000, "bild", False, name="a.png")     # ueber 1
        self.core.datei_ziehen(0, 0, None, False, ende=True)
        self.core.datei_ziehen(15000, 5000, "bild", False, name="b.png")     # ueber 2, neues Ziehen
        self.pw.melden("ueber-antwort", 1, True)
        self.assertIsNone(self.ablage())
        self.pw.melden("ueber-antwort", 2, True)
        self.assertEqual(self.ablage(), [640, 0, 640, 748])

    def test_seite_nimmt_nicht(self):
        self.core.datei_ziehen(15000, 5000, "bild", False, name="Foto 1.png")
        self.pw.melden("ueber-antwort", 1, False)
        self.pw.zeilen()
        r = self.core.datei_ablegen(15000, 5000, "Eingang", "Foto 1.png", "bild", False,
                                    bereitstellen=self.bereitstellen)
        self.assertEqual(r, {"abgelegt": None})
        self.assertEqual(self.bereitgestellt, [])         # nicht in ihren Upload-Ordner
        self.assertEqual(self.pw.zeilen(), [b"weg\n"])
        self.assertEqual((self.core._datei_ueber, self.core._zz_fallen), (None, {}))

    def test_antwort_steht_aus_die_seite_entscheidet(self):
        self.core.datei_ziehen(15000, 5000, "bild", False, name="Foto 1.png")
        self.pw.melden("ueber-antwort", 1, False)
        self.core.datei_ziehen(15000, 5100, "bild", False, name="Foto 1.png")   # ueber 2, noch ohne Antwort
        self.pw.zeilen()
        r = self.core.datei_ablegen(15000, 5100, "Eingang", "Foto 1.png", "bild", False,
                                    bereitstellen=self.bereitstellen)
        self.assertEqual(r, {"abgelegt": "seite", "id": self.w})
        self.assertEqual(self.pw.zeilen()[0][:9], b"fallen 3 ")

    def test_ablegen_ohne_vorher_drueber(self):
        r = self.core.datei_ablegen(15000, 5000, "Eingang", "Foto 1.png", "bild", False,
                                    bereitstellen=self.bereitstellen)
        self.assertEqual(r, {"abgelegt": "seite", "id": self.w})
        self.assertEqual(self.pw.zeilen()[0][:16], b"fallen 1 320 374")

    def test_bereitstellen_scheitert(self):
        self.core.datei_ziehen(15000, 5000, "bild", False, name="a.png")
        self.pw.zeilen()

        def kaputt(_ordner):
            raise C.ApiError(404, "not_found", "weg")
        with self.assertRaises(C.ApiError):
            self.core.datei_ablegen(15000, 5000, "Eingang", "a.png", "bild", False, bereitstellen=kaputt)
        self.assertEqual(self.pw.zeilen(), [b"weg\n"])

    def test_ohne_meldung_endet_es(self):
        self.core.datei_ziehen(15000, 5000, "bild", False, name="a.png")
        self.pw.zeilen()
        self.assertIsNotNone(self.core._ablage_timer)     # läuft auch ohne Hervorhebung
        self.core._ablage_timer.cancel()
        self.core._ablage_bis = 0.0
        self.core._ablage_ablauf()
        self.assertEqual(self.pw.zeilen(), [b"weg\n"])
        self.assertIsNone(self.core._datei_ueber)

    def test_unbekannter_typ(self):
        self.core.datei_ziehen(15000, 5000, "datei", False, name="Daten.xyz")
        self.assertEqual(self.pw.zeilen(), [b"ueber 1 320 374 Files:\n"])


class Befehl(KernBasis):
    """datei.ablegen legt die Datei wirklich in den Upload-Ordner der Kachel (harter Link, wie die Dateiauswahl)."""

    def setUp(self):
        KernBasis.setUp(self)
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        w = os.path.join(self.tmp, "Dateien")
        self.dat = Dateien(w, os.path.join(w, ".papierkorb"))
        self.dat.liste()
        with open(os.path.join(w, "Eingang", "Foto.png"), "wb") as f:
            f.write(PNG)
        os.symlink("/etc/passwd", os.path.join(w, "Eingang", "Link.png"))
        self.core.dateiwahl_cog = True
        self.core.hochladen = W.Hochladen(os.path.join(w, W.ORDNER))
        self.reg = commands.build(self.core, None, None, dateien=self.dat, notizen=Notizen(self.dat))
        self.bereit(self.core.open_tile(None, art="dateien")["id"])
        self.w = self.open("https://upload.example/")
        self.pw = self.proc(self.w)

    def test_datei_im_upload_ordner(self):
        out = self.reg.call("datei.ziehen", {"ordner": "Eingang", "name": "Foto.png", "x": 15000, "y": 5000})
        self.assertEqual(out["ergebnis"], {"ziel": None})
        self.assertEqual(self.pw.zeilen(), [b"ueber 1 320 374 Files:image/png\n"])
        out = self.reg.call("datei.ablegen", {"ordner": "Eingang", "name": "Foto.png", "x": 15000, "y": 5000})
        self.assertEqual(out["ergebnis"], {"abgelegt": "seite", "id": self.w})
        zeile = self.pw.zeilen()[0].decode("ascii").rstrip("\n").split(" ")
        self.assertEqual(zeile[:4], ["fallen", "2", "320", "374"])
        pfad = base64.b64decode(zeile[4][len("datei="):]).decode("utf-8")
        self.assertEqual(os.path.dirname(os.path.dirname(pfad)), self.pw.dateiwahl_ordner)
        self.assertEqual(os.path.basename(pfad), "Foto.png")
        with open(pfad, "rb") as f:
            self.assertEqual(f.read(), PNG)
        if sys.platform.startswith("linux"):              # harter Link (über /proc), auf dem Mac eine Kopie
            self.assertEqual(os.stat(pfad).st_ino,
                             os.stat(os.path.join(self.dat.wurzel, "Eingang", "Foto.png")).st_ino)

    def test_symlink_nicht(self):
        with self.assertRaises(C.ApiError):
            self.reg.call("datei.ablegen", {"ordner": "Eingang", "name": "Link.png", "x": 15000, "y": 5000})
        self.assertEqual(os.listdir(self.pw.dateiwahl_ordner), [])


# Fake-cog für den Kanal: meldet Zeilen (auch Unsinn und eine zu lange), liest, was kommt, und schreibt es in die Spur.
FAKE_COG = r'''
import os, socket, sys, time
spur = sys.argv[-1]
fd = int(os.environ["ONEHUMANITY_COG_ZIEHEN_FD"])
with open(os.path.join(spur, "env"), "w") as f:
    f.write("\n".join("%s=%s" % (k, v) for k, v in sorted(os.environ.items()) if k.startswith("ONEHUMANITY_COG_ZIEHEN")))
s = socket.socket(fileno=fd)
s.sendall(b"unsinn\nlage 1 " + b"9" * (2 * 1024 * 1024) + b"\nstart auswahl text/plain=SGFsbG8= text/html="
          + __import__("base64").b64encode(b'<a href="x.html">L</a><script>s</script>') + b"\nlage 5 -6\n")
puffer, ende = b"", time.monotonic() + 10
while puffer.count(b"\n") < 3 and time.monotonic() < ende:
    d = s.recv(65536)
    if not d:
        break
    puffer += d
with open(os.path.join(spur, "bekommen.neu"), "wb") as f:
    f.write(puffer)
os.rename(os.path.join(spur, "bekommen.neu"), os.path.join(spur, "bekommen"))
'''


class Kanal(unittest.TestCase):
    """tiles.WebviewProcess mit echtem Socket-Paar und einem Fake-cog."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.spur = os.path.join(self.tmp, "spur")
        os.mkdir(self.spur)
        skript = os.path.join(self.tmp, "fake_cog.py")
        with open(skript, "w") as f:
            f.write(FAKE_COG)
        p = mock.patch.object(tiles, "WEBVIEW", [sys.executable, "-I", skript])
        p.start()
        self.addCleanup(p.stop)
        self.ereignisse = []
        self.h = W.Hochladen(os.path.join(self.tmp, "Dateien", W.ORDNER))

    def prozess(self):
        p = tiles.WebviewProcess("tile-t1", self.spur, os.path.join(self.tmp, "profiles", "t1"), {})
        p.on_ziehen = lambda proc, e: self.ereignisse.append(e)
        p.ziehen_basis = lambda: "https://q.example/o/"
        p.hochladen = self.h
        p.on_dateiwahl = lambda *a: None
        self.addCleanup(lambda: p.proc is not None and p.proc.poll() is None and p.proc.kill())
        return p

    def test_zeilen_hin_und_her(self):
        p = self.prozess()
        with self.assertLogs(tiles.log, "WARNING"):
            p.start()
            self.assertTrue(warte_bis(lambda: len(self.ereignisse) >= 2))
        # Unsinn und die zu lange Zeile fallen weg; relative Adressen gegen die Adresse der Seite, Skripte weg
        self.assertEqual(self.ereignisse[:2], [
            ("start", "auswahl", {"text/plain": "Hallo", "text/html": '<a href="https://q.example/o/x.html">L</a>'}),
            ("lage", 5, -6)])
        self.assertTrue(p.ziehen_senden(b"ziel 1\n"))
        self.assertTrue(p.ziehen_senden(Z.zeile_ueber(1, 2, 3, ["text/plain"])))
        self.assertTrue(p.ziehen_senden(Z.ZEILE_WEG))
        pfad = os.path.join(self.spur, "bekommen")
        self.assertTrue(warte_bis(lambda: os.path.exists(pfad)))
        with open(pfad, "rb") as f:
            self.assertEqual(f.read(), b"ziel 1\nueber 1 2 3 text/plain\nweg\n")
        with open(os.path.join(self.spur, "env")) as f:
            env = dict(z.split("=", 1) for z in f.read().split("\n"))
        self.assertEqual(env["ONEHUMANITY_COG_ZIEHEN"], "1")
        self.assertEqual(env["ONEHUMANITY_COG_ZIEHEN_DIR"], p.dateiwahl_ordner)
        self.assertTrue(env["ONEHUMANITY_COG_ZIEHEN_FD"].isdigit())
        # cog endet: der Kern erfährt es, danach geht nichts mehr hinaus
        self.assertTrue(p.warten(10))
        self.assertTrue(warte_bis(lambda: self.ereignisse[-1:] == [("zu",)]))
        self.assertFalse(p.ziehen_senden(Z.ZEILE_WEG))

    def test_ohne_kern_kein_kanal(self):
        p = self.prozess()
        p.on_ziehen = None
        with mock.patch.object(tiles.subprocess, "Popen", side_effect=OSError("nur ansehen")) as popen:
            with self.assertRaises(OSError):
                p.start()
        self.assertFalse([k for k in popen.call_args[1]["env"] if k.startswith("ONEHUMANITY_COG_ZIEHEN")])
        self.assertFalse(p.ziehen_senden(Z.ZEILE_WEG))

    def test_start_scheitert_kanal_zu(self):
        p = self.prozess()
        with mock.patch.object(tiles.subprocess, "Popen", side_effect=OSError("geht nicht")):
            with self.assertRaises(OSError):
                p.start()
        self.assertIsNone(p._zz)
        self.assertFalse(p.ziehen_senden(Z.ZEILE_WEG))

    def test_cog_haengt(self):
        """Nimmt cog nichts an, gibt der Sender nach der Frist auf; eine volle Schlange schließt den Kanal sofort."""
        a, b = socket.socketpair()
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        a.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4096)
        a.setblocking(False)
        t0 = time.monotonic()
        self.assertFalse(tiles.senden_bis(a, b"x" * (4 * 1024 * 1024), 0.2))
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertTrue(tiles.senden_bis(a, b"", 0.2))
        p = tiles.WebviewProcess("tile-t2", "x", os.path.join(self.tmp, "profiles", "t2"), {})
        c, d = socket.socketpair()
        self.addCleanup(d.close)
        import queue
        p._zz, p._zz_schlange = c, queue.Queue()
        for _ in range(tiles.ZIEHEN_SCHLANGE):
            self.assertTrue(p.ziehen_senden(b"weg\n"))
        with self.assertLogs(tiles.log, "WARNING"):
            self.assertFalse(p.ziehen_senden(b"weg\n"))
        self.assertIsNone(p._zz)
        c.close()


if __name__ == "__main__":
    unittest.main()
