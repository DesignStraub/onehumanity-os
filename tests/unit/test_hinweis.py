"""Updater U6b: Hinweis „Was ist neu?“ (hinweis.py) – Regel, Wächter, Inbox, Kern (ohne Fokus, unten mittig über der
Leiste, 8 s), Aussparung der Ebene, Rolle "hinweis" und Quelltext der Seite."""
import json
import os
import re
import shutil
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

from onehumanity_os import commands
from onehumanity_os import core as C
from onehumanity_os import ebene as E
from onehumanity_os import hinweis as H
from onehumanity_os import inbox as I
from onehumanity_os.server import HINWEIS_BEFEHLE, ROLES, STATIC, Api
from tests.unit.test_core import Base

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")
HINWEIS_URL = "http://127.0.0.1:7777/hinweis#token=h&version="
RUHIG = {"bereit": True, "offen": False, "gesperrt": False, "einrichtung": False, "dunkel": False, "gedimmt": False,
         "seit_leiste": 30.0, "kacheln_bereit": True, "suche": False, "anpassen": False}


def warte(fn, sekunden=2.0):
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if fn():
            return True
        time.sleep(0.01)
    return fn()


class Regel(unittest.TestCase):
    def test_ruhiger_moment(self):
        self.assertEqual(H.darf_zeigen(RUHIG), (True, None))
        self.assertEqual(H.darf_zeigen(dict(RUHIG, seit_leiste=H.NACH_START_S)), (True, None))

    def test_wartet(self):
        faelle = [({"bereit": False}, "nicht bereit"), ({"offen": True}, "schon offen"), ({"gesperrt": True}, "gesperrt"),
                  ({"einrichtung": True}, "Einrichtung läuft"), ({"dunkel": True}, "Bildschirm aus oder gedimmt"),
                  ({"gedimmt": True}, "Bildschirm aus oder gedimmt"), ({"seit_leiste": None}, "gerade gestartet"),
                  ({"seit_leiste": H.NACH_START_S - 0.1}, "gerade gestartet"),
                  ({"kacheln_bereit": False}, "Kacheln laden noch"), ({"suche": True}, "Suche oder Anpassen offen"),
                  ({"anpassen": True}, "Suche oder Anpassen offen")]
        for aenderung, grund in faelle:
            self.assertEqual(H.darf_zeigen(dict(RUHIG, **aenderung)), (False, grund), aenderung)
        self.assertEqual(H.darf_zeigen(RUHIG, medien=1), (False, "Ton, Mikrofon oder Kamera"))
        self.assertEqual(H.darf_zeigen({}), (False, "nicht bereit"))


class InboxMitHinweis(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="hinweis-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.pfad = os.path.join(self.d, "inbox.json")
        self.debian = os.path.join(self.d, "debian_version")
        with open(self.debian, "w") as f:
            f.write("13.8\n")
        p = mock.patch.object(I.log, "warning")                       # kein Changelog im Test
        p.start()
        self.addCleanup(p.stop)

    def inbox(self, version):
        return I.Inbox(self.pfad, os_version=version, debian_pfad=self.debian)

    def gespeichert(self):
        with open(self.pfad) as f:
            return json.load(f)

    def test_einmal_je_version(self):
        self.inbox("0.1.0").beim_start()
        self.assertIsNone(self.inbox("0.1.0").hinweis_faellig())     # erster Start: nichts Neues
        ib = self.inbox("0.2.0")
        self.assertEqual([n["id"] for n in ib.beim_start()], ["os-0.2.0"])
        self.assertEqual(ib.hinweis_faellig(), "0.2.0")
        self.assertEqual(self.inbox("0.2.0").hinweis_faellig(), "0.2.0")   # gilt auch nach einem Neustart
        ib.hinweis_gemerkt("0.2.0")
        self.assertIsNone(ib.hinweis_faellig())
        self.assertEqual(self.gespeichert()["hinweis_gezeigt"], "0.2.0")
        self.assertIsNone(self.inbox("0.2.0").hinweis_faellig())           # nie wieder
        ib3 = self.inbox("0.3.0")
        ib3.beim_start()
        self.assertEqual(ib3.hinweis_faellig(), "0.3.0")                  # nächste Version: wieder einmal

    def test_schon_gelesen_ohne_hinweis(self):
        self.inbox("0.1.0").beim_start()
        ib = self.inbox("0.2.0")
        ib.beim_start()
        ib.gelesen()                                                       # Inbox schon offen gewesen
        self.assertIsNone(ib.hinweis_faellig())

    def test_ruecksprung_ohne_hinweis(self):
        self.inbox("0.1.0").beim_start()
        self.inbox("0.3.0").beim_start()                                   # Nachricht für 0.3.0, ungelesen
        zurueck = self.inbox("0.2.0")
        self.assertEqual(zurueck.beim_start(), [])                         # Rücksprung: keine Nachricht
        self.assertIsNone(zurueck.hinweis_faellig())

    def test_nachricht_entfernt_ohne_hinweis(self):
        self.inbox("0.1.0").beim_start()
        ib = self.inbox("0.2.0")
        ib.beim_start()
        ib.entfernen("os-0.2.0")
        self.assertIsNone(ib.hinweis_faellig())


class FalscheInbox:
    def __init__(self, version="0.2.0"):
        self.version = version
        self.gemerkt = []

    def hinweis_faellig(self):
        return self.version

    def hinweis_gemerkt(self, v):
        self.gemerkt.append(v)
        self.version = None


class FalscherKern:
    def __init__(self):
        self.lage = dict(RUHIG)
        self.gezeigt = []
        self.antwort = True
        self.kandidaten = []

    def hinweis_lage(self):
        return dict(self.lage)

    def einfrier_kandidaten(self):
        return self.kandidaten

    def hinweis_zeigen(self, version, bei_gezeigt=None):
        self.gezeigt.append((version, bei_gezeigt))
        return self.antwort


def kandidat(pfad, gefroren=False):
    g = types.SimpleNamespace(pfad=pfad, gefroren=gefroren)
    return ("t1", types.SimpleNamespace(gruppe=g), True, None, True)


class Waechter(unittest.TestCase):
    def setUp(self):
        self.kern, self.inbox = FalscherKern(), FalscheInbox()
        self.medien_aufrufe = []
        self.mit_medien = set()

        def medien(gruppen):
            self.medien_aufrufe.append([g.pfad for g in gruppen])
            return self.mit_medien
        self.w = H.Hinweis(self.kern, self.inbox, medien=medien, takt=0.01)
        p = mock.patch.object(H.log, "info")
        self.info = p.start()
        self.addCleanup(p.stop)

    def test_zeigt_und_merkt(self):
        self.kern.kandidaten = [kandidat("/cg/a"), kandidat("/cg/b", gefroren=True)]
        self.assertFalse(self.w.schritt())
        self.assertEqual(self.medien_aufrufe, [["/cg/a"]])                 # eingefrorene spielen keinen Ton
        (version, gezeigt), = self.kern.gezeigt
        self.assertEqual(version, "0.2.0")
        gezeigt()                                                          # der Kern meldet: Fenster erschienen
        self.assertEqual(self.inbox.gemerkt, ["0.2.0"])
        self.assertTrue(self.w.schritt())                                  # nichts mehr zu tun

    def test_wartet_auf_ruhe_und_meldet_jeden_grund_einmal(self):
        self.kern.lage["seit_leiste"] = 1.0
        for _ in range(3):
            self.assertFalse(self.w.schritt())
        self.assertEqual(self.kern.gezeigt, [])
        self.assertEqual(self.medien_aufrufe, [])                          # /proc nur, wenn sonst alles passt
        self.assertEqual(self.info.call_count, 1)
        self.kern.lage["seit_leiste"] = 30.0
        self.kern.kandidaten = [kandidat("/cg/a")]
        self.mit_medien = {"/cg/a"}
        self.assertFalse(self.w.schritt())
        self.assertEqual((self.kern.gezeigt, self.info.call_count), ([], 2))
        self.assertIn("Ton, Mikrofon oder Kamera", self.info.call_args[0][2])
        self.mit_medien = set()
        self.assertFalse(self.w.schritt())
        self.assertEqual(len(self.kern.gezeigt), 1)

    def test_ohne_kacheln_mit_cgroup_kein_medien_test(self):
        self.w.schritt()
        self.assertEqual((self.medien_aufrufe, len(self.kern.gezeigt)), ([], 1))

    def test_gibt_nach_drei_versuchen_auf(self):
        with mock.patch.object(H.log, "warning") as warnung:
            for _ in range(H.MAX_VERSUCHE):
                self.assertFalse(self.w.schritt())                         # Fenster erscheint nie
            self.assertTrue(self.w.schritt())
        self.assertEqual((len(self.kern.gezeigt), warnung.call_count), (H.MAX_VERSUCHE, 1))

    def test_gestartet_aber_nicht_gezeigt_zaehlt_nicht(self):
        self.kern.antwort = False                                          # Kern lehnt ab (z. B. gerade gesperrt)
        for _ in range(5):
            self.assertFalse(self.w.schritt())
        self.assertEqual(self.w.versuche, 0)

    def test_starten_nur_wenn_faellig(self):
        self.assertFalse(H.Hinweis(self.kern, FalscheInbox(None)).starten())
        w = H.Hinweis(self.kern, self.inbox, medien=lambda g: set(), takt=0.01)
        self.assertTrue(w.starten())
        self.assertTrue(warte(lambda: self.kern.gezeigt))
        self.kern.gezeigt[0][1]()
        w.halt()


class Kern(Base):
    def setUp(self):
        Base.setUp(self)
        self.kein_fokus = []
        self.comp.kein_fokus = lambda pid: self.kein_fokus.append((pid, dict(self.comp.shown)))
        self.core.hinweis_url = lambda v: HINWEIS_URL + v
        self.bgs = {}
        alt = self.core.make_process

        def make(key, url, bg, on_exit, on_url=None):
            self.bgs[key] = bg
            return alt(key, url, bg, on_exit, on_url)
        self.core.make_process = make
        self.tid = self.open("https://example.org/")
        self.kachel_fenster = self.core.tiles[self.tid].win
        self.gezeigt = threading.Event()

    def zeigen(self, mappen=True):
        ok = self.core.hinweis_zeigen("0.2.0", bei_gezeigt=self.gezeigt.set)
        if mappen:
            self.map_all()
        return ok

    def hinweis_proc(self):
        return [p for p in self.procs if p.key == "hinweis"][-1]

    def test_ohne_fokus_unten_mittig_ueber_der_leiste(self):
        self.assertEqual(self.comp.focused, self.kachel_fenster)
        self.assertTrue(self.zeigen(mappen=False))
        p = self.hinweis_proc()
        self.assertEqual((p.url, self.bgs["hinweis"]), (HINWEIS_URL + "0.2.0", "#00000000"))   # durchsichtig
        self.assertEqual([k[0] for k in self.kein_fokus], [p.pid])          # vor dem Fenster
        self.map_all()
        v = self.core.hinweis_view
        w, h = C.HINWEIS_GROESSE
        erwartet = ((1280 - w) // 2, 800 - C.BAR_HEIGHT - C.HINWEIS_ABSTAND - h, w, h)
        self.assertEqual(self.comp.shown[v.win], erwartet)
        self.assertEqual(self.comp.focused, self.kachel_fenster)          # die Kachel behält den Fokus
        self.assertTrue(self.gezeigt.wait(2))
        self.assertEqual(self.core._ebene_bild()["ausgaben"]["OUT-1"]["loecher"], [list(erwartet)])
        self.assertFalse(self.core.hinweis_zeigen("0.2.0"))                # nur einer
        self.assertTrue(self.core.hinweis_lage()["offen"])

    def test_beim_beenden_hoeflich_geschlossen(self):
        # Geordnetes Beenden: Auch der Hinweis schließt über den Compositor, der Daemon wartet auf ihn, und sein
        # Zeitgeber läuft nicht mehr ab
        self.assertTrue(self.zeigen())
        v, p = self.core.hinweis_view, self.hinweis_proc()
        self.assertIn(p, self.core.shutdown(hoeflich=True))
        self.assertIn(v.win, self.comp.closed)
        self.assertEqual((p.stopping, p.polite), (True, 2.0))
        self.assertIsNone(self.core._hinweis_timer)

    def test_nach_acht_sekunden_weg(self):
        self.assertEqual(C.HINWEIS_DAUER_S, 8.0)
        with mock.patch.object(C, "HINWEIS_DAUER_S", 0.05):
            self.zeigen()
            p = self.hinweis_proc()
            self.assertTrue(warte(lambda: self.core.hinweis_view is None))
        self.assertTrue(p.stopping)
        self.assertNotIn("loecher", self.core._ebene_bild()["ausgaben"]["OUT-1"])

    def test_fenster_erscheint_nicht(self):
        with mock.patch.object(C, "HINWEIS_START_S", 0.05):
            self.zeigen(mappen=False)
            self.assertTrue(warte(lambda: self.core.hinweis_view is None))
        self.assertTrue(self.hinweis_proc().stopping)
        self.assertFalse(self.gezeigt.is_set())

    def test_klick_auf_den_hinweis_aendert_die_wahl_nicht(self):
        self.zeigen()
        win = self.core.hinweis_view.win
        self.core.on_window_focus(win)
        self.assertIsNotNone(self.core.hinweis_view)
        self.assertEqual(self.core.focused_tile, self.tid)

    def test_anderes_fenster_vorn_hinweis_weg(self):
        self.zeigen()
        self.core.on_window_focus(self.kachel_fenster)                  # Sway hebt die Kachel über den Hinweis
        self.assertIsNone(self.core.hinweis_view)
        self.zeigen()
        with self.core.lock:
            self.core._fenster_fokus(self.kachel_fenster)              # ebenso, wenn der Kern fokussiert
        self.assertIsNone(self.core.hinweis_view)

    def test_sperren_und_einrichtung(self):
        self.core.sperre_url = lambda: "http://127.0.0.1:7777/sperre#token=p"
        self.zeigen()
        self.core.sperren()
        self.assertIsNone(self.core.hinweis_view)
        self.assertFalse(self.zeigen())
        self.assertTrue(self.core.hinweis_lage()["gesperrt"])

    def test_ohne_fokus_sperre_kein_hinweis(self):
        del self.comp.kein_fokus                                          # Compositor kann es nicht
        with mock.patch.object(C.log, "warning") as warnung:
            self.assertFalse(self.zeigen(mappen=False))
        self.assertTrue(self.hinweis_proc().stopping)
        self.assertIsNone(self.core.hinweis_view)
        self.assertEqual(warnung.call_count, 1)

    def test_prozess_endet(self):
        self.zeigen()
        p = self.hinweis_proc()
        p.proc = types.SimpleNamespace(returncode=1)
        with mock.patch.object(C.log, "warning"):
            self.core._on_process_exit(p)
        self.assertIsNone(self.core.hinweis_view)
        self.assertEqual(len([x for x in self.procs if x.key == "hinweis"]), 1)    # kein Neustart

    def test_lage(self):
        lage = self.core.hinweis_lage()
        self.assertEqual((lage["seit_leiste"], lage["kacheln_bereit"], lage["bereit"]), (None, True, True))
        self.core.note_shell_request()
        self.assertGreaterEqual(self.core.hinweis_lage()["seit_leiste"], 0.0)
        self.core.open_tile("https://example.com/")                       # Fenster fehlt noch
        self.assertFalse(self.core.hinweis_lage()["kacheln_bereit"])
        self.map_all()
        self.assertTrue(self.core.hinweis_lage()["kacheln_bereit"])
        self.core.hinweis_url = None
        self.assertFalse(self.core.hinweis_lage()["bereit"])

    def test_inbox_oeffnen_schliesst_ihn(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        self.core.system_urls = {"inbox": lambda: "http://127.0.0.1:7777/inbox#token=ib"}
        inbox = I.Inbox(None, os_version="0.1.0", debian_pfad=os.path.join(tmp, "fehlt"))
        reg = commands.build(self.core, None, None, inbox=inbox)
        self.zeigen()
        reg.call("inbox.oeffnen", {})
        self.map_all()
        self.assertIsNone(self.core.hinweis_view)
        self.assertEqual(len([t for t in self.core.tiles.values() if t.art == "inbox"]), 1)
        self.assertFalse(self.core.hinweis_schliessen())


class Ebene(unittest.TestCase):
    def test_loch(self):
        lw = E.Leinwand(bytearray(b"\xff" * (10 * 10 * 4)), 10, 10)
        lw.loch((2, 3, 4, 2))
        for y in range(10):
            for x in range(10):
                drin = 2 <= x < 6 and 3 <= y < 5
                px = bytes(lw.buf[(y * 10 + x) * 4:(y * 10 + x) * 4 + 4])
                self.assertEqual(px, bytes(4) if drin else b"\xff" * 4, (x, y))
        lw.loch((-5, 8, 100, 100))                                       # über den Rand: nur innen
        self.assertEqual(bytes(lw.buf[(9 * 10) * 4:]), bytes(40))

    def test_loecher_von(self):
        self.assertEqual(E.loecher_von({"loecher": [[1, 2, 3, 4]]}), ((1, 2, 3, 4),))
        for falsch in ({}, {"loecher": "x"}, {"loecher": [[1, 2, 3]]}, {"loecher": [[0, 0, 1, 1]] * 5}, None):
            self.assertEqual(E.loecher_von(falsch), (), falsch)

    def test_zeichne_spart_aus(self):
        w, h = 200, 120
        bild = {"bg": "#000000", "akzent": "#ffffff", "radius": 10,
                "ausgaben": {"A": {"kacheln": [[0, 0, 200, 120]], "fokus": [10, 10, 180, 100], "felder": [], "plus": [],
                                   "loecher": [[60, 90, 80, 30]]}}}
        lw = E.Leinwand(bytearray(w * h * 4), w, h)
        E.zeichne(lw, bild, "A")

        def deckung(x, y):
            return lw.buf[(y * w + x) * 4 + 3]
        ring_y = [y for y in range(h) if deckung(20, y)]                    # Fokusrahmen links von der Aussparung
        self.assertTrue(ring_y)
        unten = max(ring_y)
        self.assertGreater(deckung(20, unten), 0)
        self.assertEqual(deckung(100, unten), 0)                            # in der Aussparung: nichts
        self.assertEqual(sum(sum(lw.buf[((90 + yy) * w + 60) * 4:((90 + yy) * w + 140) * 4]) for yy in range(30)), 0)


class Rolle(Base):
    def setUp(self):
        Base.setUp(self)
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        self.core.system_urls = {"inbox": lambda: "http://127.0.0.1:7777/inbox#token=ib"}
        inbox = I.Inbox(None, os_version="0.1.0", debian_pfad=os.path.join(tmp, "fehlt"))
        self.api = Api(self.core, None, commands.build(self.core, None, None, inbox=inbox))

    def st(self, method, path, body=None, role="hinweis"):
        return self.api.handle(method, path, {}, body, role=role)

    def test_nur_inbox_oeffnen(self):
        self.assertIn("hinweis", ROLES)
        self.assertEqual(HINWEIS_BEFEHLE, {"inbox.oeffnen"})
        self.assertEqual(self.st("POST", "/api/befehle/inbox.oeffnen", {})[0], 200)
        for method, path, body in (("POST", "/api/befehle/inbox.liste", {}), ("POST", "/api/befehle/inbox.gelesen", {}),
                                   ("POST", "/api/befehle/kachel.oeffnen", {"url": "https://a.example/"}),
                                   ("POST", "/api/befehle/energie.neustart", {}), ("GET", "/api/state", None)):
            self.assertEqual(self.st(method, path, body)[0], 403, path)


class SeitenQuelltext(unittest.TestCase):
    def lesen(self, name):
        with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
            return f.read()

    def test_nur_text_und_eigene_quellen(self):
        js, html = self.lesen("hinweis.js"), self.lesen("hinweis.html")
        for verboten in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                         "srcdoc", "DOMParser"):
            self.assertNotIn(verboten, js, verboten)
        for url in re.findall(r'(?:src|href)="([^"]+)"', html):
            self.assertTrue(url.startswith("/") and not url.startswith("//"), url)
        self.assertNotIn("<script>", html)
        self.assertNotIn("style=", html)
        self.assertNotRegex(js, r"https?://")
        self.assertEqual(re.findall(r'fetch\("([^"]+)"', js), ["/api/befehle/inbox.oeffnen"])
        for pfad in ("/hinweis", "/hinweis.js", "/hinweis.css"):
            self.assertIn(pfad, STATIC)

    def test_texte_in_beiden_sprachen(self):
        js = self.lesen("hinweis.js")
        teil = js.split("window.Texte.dazu({", 1)[1].split("});", 1)[0]
        de, en = teil.split("},", 1)
        schluessel = set(re.findall(r'"(hinweis\.[a-z_]+)":', de))
        self.assertEqual(schluessel, set(re.findall(r'"(hinweis\.[a-z_]+)":', en)))
        self.assertEqual(schluessel, {"hinweis.titel", "hinweis.unter", "hinweis.unter_ohne"})

    def test_version_wie_ospaket(self):
        js = self.lesen("hinweis.js")
        muster = re.search(r"const version = /\^(.+?)\$/\.test", js).group(1)
        self.assertEqual(muster.replace("(", "(?:"), I.ospaket._VERSION.pattern)


if __name__ == "__main__":
    unittest.main()
