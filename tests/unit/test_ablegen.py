"""Vorschlag 5 (PLAN.md 3l): eine Datei aus der Dateien-Kachel auf eine andere Kachel ziehen.

Die Dateien-Seite meldet beim Ziehen außerhalb ihrer Fläche die Lage (datei.ziehen), beim Loslassen datei.ablegen.
Ziele: Ansicht (zeigt die Datei), Notizen (Text an der Schreibmarke), freies Feld (Ansicht dort). Der Ablauf mit
echtem Zeiger ist im VM-Test geprüft (tests/vm/test_ablegen.py); hier Regeln, Kern, Befehle und Server."""
import http.client
import json
import os
import re
import shutil
import tempfile
import threading
import time
import unittest

from onehumanity_os import ablegen as AB
from onehumanity_os import ansicht, commands, server
from onehumanity_os import core as C
from onehumanity_os import ebene as E
from onehumanity_os.dateien import Dateien
from onehumanity_os.notizen import MAX_EINFUEGEN, Notizen, einfuegbar
from onehumanity_os.server import Api, TcpServer
from tests.unit.test_core import OUT2, Base, FakeProc
from tests.unit.test_ebene import FakeEbene
from tests.unit.test_server import free_port

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 20
DAT, NOZ = "d" * 43, "n" * 43


class Regeln(unittest.TestCase):
    """ablegen.py: reine Funktionen."""
    KACHELN = [("t1", "dateien", (0, 0, 640, 748)), ("t2", "ansicht", (640, 0, 640, 374)),
               ("t3", "notizen", (640, 374, 640, 374))]

    def test_typen_wie_die_ansicht(self):
        self.assertEqual(tuple(AB.ANSICHT_TYPEN), tuple(ansicht.TYPEN))

    def test_punkt(self):
        f = (100, 50, 400, 300)
        self.assertEqual(AB.punkt(f, 0, 0), (100, 50))
        self.assertEqual(AB.punkt(f, 10000, 10000), (500, 350))           # rechter unterer Rand (schon außerhalb)
        self.assertEqual(AB.punkt(f, 5000, 2500), (300, 125))
        self.assertEqual(AB.punkt(f, -2500, 15000), (0, 500))             # links daneben, darunter

    def test_ziele(self):
        z = AB.ziel(900, 100, self.KACHELN, [], "bild", False)
        self.assertEqual(z, {"art": "ansicht", "id": "t2", "rect": (640, 0, 640, 374)})
        for typ in ("text", "pdf"):
            self.assertEqual(AB.ziel(900, 100, self.KACHELN, [], typ, False)["art"], "ansicht")
        for typ in ("datei", "audio", "video", "archiv", "dokument"):
            self.assertIsNone(AB.ziel(900, 100, self.KACHELN, [], typ, True), typ)
        # Notizen: nur Text, der in eine Notiz passt
        self.assertEqual(AB.ziel(900, 500, self.KACHELN, [], "text", True)["art"], "notizen")
        self.assertIsNone(AB.ziel(900, 500, self.KACHELN, [], "text", False))
        self.assertIsNone(AB.ziel(900, 500, self.KACHELN, [], "bild", True))
        # über der Dateien-Kachel selbst (dort zieht die Seite auf Ordner) und daneben: nichts
        self.assertIsNone(AB.ziel(300, 300, self.KACHELN, [], "bild", True))
        self.assertIsNone(AB.ziel(900, 780, self.KACHELN, [], "bild", True))     # Leiste
        # Web-Kacheln, Apps und andere System-Kacheln nehmen nichts an
        for art in ("web", "app", "einstellungen", "rechner", "vorlage", "store", "inbox"):
            k = [("t9", art, (640, 0, 640, 748))]
            self.assertIsNone(AB.ziel(900, 100, k, [], "text", True), art)

    def test_freies_feld(self):
        freie = [("OUT-1", 1, (640, 0, 640, 748))]
        z = AB.ziel(900, 100, self.KACHELN[:1], freie, "pdf", False)
        self.assertEqual(z, {"art": "feld", "ausgabe": "OUT-1", "feld": 1, "rect": (640, 0, 640, 748)})
        self.assertIsNone(AB.ziel(900, 100, self.KACHELN[:1], freie, "archiv", True))   # nichts zum Ansehen
        self.assertIsNone(AB.ziel(300, 100, self.KACHELN[:1], freie, "pdf", True))

    def test_verdeckt(self):
        # offene Suche über der Ansicht: dort kein Ziel
        self.assertIsNone(AB.ziel(900, 100, self.KACHELN, [], "bild", True, verdeckt=[(640, 0, 640, 748)]))

    def test_gleich(self):
        a = AB.ziel(900, 100, self.KACHELN, [], "bild", False)
        self.assertTrue(AB.gleich(a, AB.ziel(1000, 300, self.KACHELN, [], "pdf", False)))
        self.assertFalse(AB.gleich(a, AB.ziel(900, 500, self.KACHELN, [], "text", True)))
        self.assertFalse(AB.gleich(a, None))
        self.assertTrue(AB.gleich(None, None))


class Ebene2(FakeEbene):
    def ausgaben_geaendert(self):
        pass


def mit_ansicht(test):
    """Wie in test_ansicht: Prozesse der Ansicht bekommen einen Inhaltsfilter."""
    alt = test.core.make_process

    def make(key, url, bg, on_exit, on_url=None, inhaltsfilter=None):
        if inhaltsfilter is None:
            return alt(key, url, bg, on_exit, on_url)
        p = FakeProc(key, url, bg, on_exit, on_url)
        test.procs.append(p)
        return p
    test.core.make_process = make


class Kern(Base):
    """Kern: Ziel bestimmen, Ebene hebt es hervor, Ablegen öffnet oder ersetzt."""
    def setUp(self):
        Base.setUp(self)
        mit_ansicht(self)
        self.core.dateien_url = lambda: "http://127.0.0.1:7777/dateien#token=d"
        self.core.system_urls["notizen"] = lambda: "http://127.0.0.1:7777/notizen#token=n"
        self.core.system_urls["ansicht"] = lambda k: "http://127.0.0.1:7777/ansicht#token=a&ansicht=" + k
        self.ebene = Ebene2()
        self.core.set_ebene(self.ebene)

    def bereit(self, tid):
        self.map_all()
        self.core.kachel_bereit(self.core.tiles[tid].art)
        return tid

    def dateien(self):
        return self.bereit(self.core.open_tile(None, art="dateien")["id"])

    def ansicht(self, name="Foto.png", typ="bild"):
        return self.bereit(self.core.datei_ansicht("Eingang", name, typ)["id"])

    def ablage(self):
        return self.ebene.bilder[-1]["ausgaben"]["OUT-1"].get("ablage")

    def test_ansicht_daneben_hervorheben_und_ersetzen(self):
        self.core.set_layout("OUT-1", "halves")
        d = self.dateien()
        a = self.ansicht()
        self.assertEqual((self.rect(d), self.rect(a)), ((0, 0, 640, 748), (640, 0, 640, 748)))
        # Zeiger rechts außerhalb der Dateien-Seite (x = 1,5 Breiten = 960 px): über der Ansicht
        fokus = self.ebene.bilder[-1]["ausgaben"]["OUT-1"]["fokus"]
        self.assertIsNotNone(fokus)
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "pdf", False), {"ziel": "ansicht"})
        self.assertEqual(self.ablage(), [640, 0, 640, 748])
        self.assertIsNone(self.ebene.bilder[-1]["ausgaben"]["OUT-1"]["fokus"])      # nur das Ziel trägt einen Ring
        n = len(self.ebene.bilder)
        self.core.datei_ziehen(16000, 6000, "pdf", False)                 # dasselbe Ziel: kein neues Bild
        self.assertEqual(len(self.ebene.bilder), n)
        # zurück über Dateien (ende): Hervorhebung weg
        self.assertEqual(self.core.datei_ziehen(0, 0, None, False, ende=True), {"ziel": None})
        self.assertIsNone(self.ablage())
        self.assertEqual(self.ebene.bilder[-1]["ausgaben"]["OUT-1"]["fokus"], fokus)
        # Loslassen über der Ansicht: neue Ansicht mit der PDF an ihrer Stelle, die alte geht, die neue hat den Fokus
        self.core.datei_ziehen(15000, 5000, "pdf", False)
        r = self.core.datei_ablegen(15000, 5000, "Eingang", "Plan.pdf", "pdf", False)
        self.map_all()
        self.assertEqual(r["abgelegt"], "ansicht")
        self.assertIsNone(self.ablage())
        neu = self.core.tiles[r["id"]]
        self.assertNotIn(a, self.core.tiles)
        self.assertEqual((neu.art, neu.ansicht["name"], neu.ansicht["typ"]), (C.ANSICHT, "Plan.pdf", "pdf"))
        self.assertEqual(self.core.focused_tile, neu.id)
        self.core.kachel_bereit(C.ANSICHT)
        self.assertEqual(self.rect(neu.id), (640, 0, 640, 748))
        self.assertEqual(self.rect(d), (0, 0, 640, 748))
        # dieselbe Datei noch einmal: nur nach vorn
        self.core.focus_tile(d)
        r = self.core.datei_ablegen(15000, 5000, "Eingang", "Plan.pdf", "pdf", False)
        self.assertEqual((r["abgelegt"], r["id"], r.get("schon_offen")), ("ansicht", neu.id, True))
        self.assertEqual(self.core.focused_tile, neu.id)

    def test_nicht_ansehbar_und_web_kachel(self):
        self.core.set_layout("OUT-1", "halves")
        self.dateien()
        self.ansicht()
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "archiv", True), {"ziel": None})
        self.assertIsNone(self.ablage())
        self.assertEqual(self.core.datei_ablegen(15000, 5000, "Eingang", "a.zip", "archiv", True),
                         {"abgelegt": None})
        self.core.set_layout("OUT-1", "halves")

    def test_web_kachel_nimmt_nichts(self):
        self.core.set_layout("OUT-1", "halves")
        self.dateien()
        w = self.open("https://a.example/")
        n = len(self.core.tiles)
        self.assertEqual(self.rect(w), (640, 0, 640, 748))
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "text", True), {"ziel": None})
        self.assertEqual(self.core.datei_ablegen(15000, 5000, "Eingang", "Brief.txt", "text", True),
                         {"abgelegt": None})
        self.assertEqual(len(self.core.tiles), n)

    def test_freies_feld(self):
        self.core.set_layout("OUT-1", "halves")
        d = self.dateien()
        frei = self.ebene.bilder[-1]["ausgaben"]["OUT-1"]["plus"]
        self.assertEqual(frei, [[640, 0, 640, 748]])
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "bild", False), {"ziel": "feld"})
        self.assertEqual(self.ablage(), [640, 0, 640, 748])
        r = self.core.datei_ablegen(15000, 5000, "Eingang", "Foto.png", "bild", False)
        self.assertEqual((r["abgelegt"], r["slot"]), ("feld", 1))
        self.bereit(r["id"])
        self.assertEqual(self.rect(r["id"]), (640, 0, 640, 748))
        self.assertEqual(self.rect(d), (0, 0, 640, 748))
        self.assertEqual(self.core.tiles[r["id"]].ansicht["name"], "Foto.png")

    def test_notizen(self):
        self.core.set_layout("OUT-1", "halves")
        d = self.dateien()
        z = self.bereit(self.core.open_tile(None, art="notizen")["id"])
        self.core.focus_tile(d)
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "text", True), {"ziel": "notizen"})
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "text", False), {"ziel": None})    # passt nicht
        r = self.core.datei_ablegen(15000, 5000, "Eingang", "Brief.txt", "text", True)
        self.assertEqual((r["abgelegt"], r["id"]), ("notizen", z))
        self.assertEqual(self.core.focused_tile, z)
        self.assertEqual(len(self.core.tiles), 2)                        # nichts geöffnet

    def test_zweite_ausgabe(self):
        self.comp._outputs.append(OUT2)
        self.core.sync_outputs()
        self.map_all()
        self.core.set_layout("OUT-1", "full")
        self.dateien()
        # Zeiger auf dem zweiten Bildschirm (x = 1,5 Breiten = 1920 px): dort ist alles frei (Hälften)
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "bild", False), {"ziel": "feld"})
        b = self.ebene.bilder[-1]["ausgaben"]
        self.assertIsNone(b["OUT-1"].get("ablage"))
        self.assertEqual(b["OUT-2"]["ablage"], [640, 0, 640, 748])       # Koordinaten der Ausgabe
        r = self.core.datei_ablegen(15000, 5000, "Eingang", "Foto.png", "bild", False)
        self.assertEqual((r["abgelegt"], r["output"]), ("feld", "OUT-2"))

    def test_ohne_meldung_endet_die_hervorhebung(self):
        self.core.set_layout("OUT-1", "halves")
        self.dateien()
        self.ansicht()
        self.core.datei_ziehen(15000, 5000, "bild", False)
        self.assertIsNotNone(self.ablage())
        self.assertIsNotNone(self.core._ablage_timer)
        self.core._ablage_timer.cancel()
        self.core._ablage_bis = time.monotonic() + 10
        self.core._ablage_ablauf()                                       # noch nicht vorbei: neuer Timer
        self.assertIsNotNone(self.ablage())
        self.assertIsNotNone(self.core._ablage_timer)
        self.core._ablage_timer.cancel()
        self.core._ablage_bis = 0.0
        self.core._ablage_ablauf()
        self.assertIsNone(self.ablage())

    def test_gesperrt_und_ohne_dateien(self):
        self.core.set_layout("OUT-1", "halves")
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "bild", False), {"ziel": None})   # keine Dateien
        self.dateien()
        self.ansicht()
        self.core.gesperrt = True
        self.assertEqual(self.core.datei_ziehen(15000, 5000, "bild", False), {"ziel": None})
        self.assertEqual(self.core.datei_ablegen(15000, 5000, "Eingang", "Foto.png", "bild", False),
                         {"abgelegt": None})


class Notiz(unittest.TestCase):
    def test_einfuegbar(self):
        self.assertEqual(einfuegbar("Grüße\r\nZeile 2\rZeile 3\n".encode()), "Grüße\nZeile 2\nZeile 3\n")
        self.assertEqual(einfuegbar(b"a\x00b\x1bc\td\x7fe\xc2\x85f"), "abc\tdef")
        self.assertEqual(einfuegbar(b"ok \xff"), "ok �")
        self.assertEqual(einfuegbar("😀 東京".encode()), "😀 東京")

    def test_warte_wacht_beim_einfuegen_auf(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        d = Dateien(os.path.join(tmp, "D"), os.path.join(tmp, "D", ".papierkorb"))
        n = Notizen(d)
        v, ein = d.version, n.ein[0]
        t0 = time.monotonic()
        threading.Timer(0.2, n.einfuegen, ("Hallo",)).start()
        n.warte(v, ein, timeout=5.0)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual(n.ein, (ein + 1, "Hallo"))
        t0 = time.monotonic()
        n.warte(d.version, n.ein[0], timeout=0.2)                         # nichts Neues: wartet bis zum Ende
        self.assertGreaterEqual(time.monotonic() - t0, 0.19)


class MitServer(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        w = os.path.join(self.tmp, "Dateien")
        self.d = Dateien(w, os.path.join(w, ".papierkorb"))
        self.d.liste()
        mit_ansicht(self)
        for name, inhalt in (("Brief.txt", "Liebe Grüße\r\naus Köln\x07\n".encode()), ("Foto.png", PNG),
                             ("Gross.txt", b"x" * (MAX_EINFUEGEN + 1)), ("Paket.zip", b"PK")):
            with open(os.path.join(w, "Eingang", name), "wb") as f:
                f.write(inhalt)
        os.symlink("/etc/passwd", os.path.join(w, "Eingang", "Link.txt"))
        self.n = Notizen(self.d)
        self.core.dateien_url = lambda: "http://127.0.0.1:7777/dateien#token=d"
        self.core.system_urls["notizen"] = lambda: "http://127.0.0.1:7777/notizen#token=n"
        self.core.system_urls["ansicht"] = lambda k: "http://127.0.0.1:7777/ansicht#token=a&ansicht=" + k
        self.ebene = Ebene2()
        self.core.set_ebene(self.ebene)
        self.port = free_port()
        self.core.api_port = self.port
        self.reg = commands.build(self.core, None, None, dateien=self.d, notizen=self.n)
        api = Api(self.core, None, self.reg, None, None, self.d, notizen=self.n)
        self.srv = TcpServer(self.port, {"shell": "s" * 43, "dateien": DAT, "notizen": NOZ}, api,
                             os.path.join(os.path.dirname(__file__), "..", "..", "shell"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.core.set_layout("OUT-1", "halves")
        for art in ("dateien", "notizen"):
            self.core.open_tile(None, art=art)
            self.map_all()
            self.core.kachel_bereit(art)

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def req(self, method, path, token, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": "127.0.0.1:%d" % self.port, "X-OneHumanity-Token": token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        out = json.loads(r.read() or b"null")
        c.close()
        return r.status, out

    def befehl(self, cmd, token=DAT, **args):
        return self.req("POST", "/api/befehle/" + cmd, token, args)

    def test_text_in_notizen(self):
        st, v = self.req("GET", "/api/notizen", NOZ)
        self.assertEqual(st, 200)
        ein = v["ein"]
        self.assertNotIn("einfuegen", v)
        st, out = self.befehl("datei.ziehen", ordner="Eingang", name="Brief.txt", x=15000, y=5000)
        self.assertEqual((st, out["ergebnis"]), (200, {"ziel": "notizen"}), out)
        st, out = self.befehl("datei.ablegen", ordner="Eingang", name="Brief.txt", x=15000, y=5000)
        self.assertEqual((st, out["ergebnis"]["abgelegt"]), (200, "notizen"), out)
        # Long-Poll der Notizen-Seite: kommt gleich zurück, mit dem Text (Zeilenenden \n, ohne Steuerzeichen)
        t0 = time.monotonic()
        st, r = self.req("GET", "/api/notizen?seit=%d&ein=%d" % (v["version"], ein), NOZ)
        self.assertLess(time.monotonic() - t0, 2.0)
        self.assertEqual((st, r["einfuegen"], r["ein"]), (200, "Liebe Grüße\naus Köln\n", ein + 1))
        # mit der neuen Nummer: nichts mehr zum Einfügen
        st, r = self.req("GET", "/api/notizen?ein=%d" % r["ein"], NOZ)
        self.assertNotIn("einfuegen", r)

    def test_zu_gross_oder_kein_text(self):
        for name in ("Gross.txt", "Foto.png", "Paket.zip"):
            st, out = self.befehl("datei.ziehen", ordner="Eingang", name=name, x=15000, y=5000)
            self.assertEqual((st, out["ergebnis"]), (200, {"ziel": None}), name)
            st, out = self.befehl("datei.ablegen", ordner="Eingang", name=name, x=15000, y=5000)
            self.assertEqual((st, out["ergebnis"]), (200, {"abgelegt": None}), name)
        self.assertEqual(self.n.ein[0], 0)

    def test_pfade_geprueft(self):
        for ordner, name in (("Eingang", "Link.txt"), ("Eingang", "../x.txt"), ("..", "Brief.txt"),
                             ("Eingang", "Fehlt.txt"), ("Eingang", "")):
            for cmd in ("datei.ziehen", "datei.ablegen"):
                st, out = self.befehl(cmd, ordner=ordner, name=name, x=15000, y=5000)
                self.assertIn(st, (400, 404), (cmd, ordner, name, out))
        self.assertEqual(self.n.ein[0], 0)

    def test_lage_begrenzt(self):
        for x in (AB.GRENZE + 1, -AB.GRENZE - 1, 1.5, "1", True):
            st, out = self.befehl("datei.ziehen", ordner="Eingang", name="Brief.txt", x=x, y=0)
            self.assertEqual(st, 400, (x, out))

    def test_ende(self):
        self.befehl("datei.ziehen", ordner="Eingang", name="Brief.txt", x=15000, y=5000)
        self.assertIsNotNone(self.ebene.bilder[-1]["ausgaben"]["OUT-1"].get("ablage"))
        st, out = self.befehl("datei.ziehen", ordner="Eingang", name="Brief.txt", x=0, y=0, ende="ja")
        self.assertEqual((st, out["ergebnis"]), (200, {"ziel": None}))
        self.assertIsNone(self.ebene.bilder[-1]["ausgaben"]["OUT-1"].get("ablage"))

    def test_nur_die_rolle_dateien(self):
        self.assertIn("datei.ziehen", server.DATEIEN_BEFEHLE)
        self.assertIn("datei.ablegen", server.DATEIEN_BEFEHLE)
        for cmd in ("datei.ziehen", "datei.ablegen"):
            st, _out = self.befehl(cmd, token=NOZ, ordner="Eingang", name="Brief.txt", x=15000, y=5000)
            self.assertEqual(st, 403, cmd)
        self.assertEqual(self.n.ein[0], 0)


class Ebene(unittest.TestCase):
    def test_ablage_gezeichnet(self):
        bild = {"bg": "#000000", "akzent": "#ffffff", "radius": 6,
                "ausgaben": {"A": {"kacheln": [[6, 6, 22, 40]], "fokus": None,
                                   "felder": [[6, 6, 22, 40], [36, 6, 22, 40]], "plus": [[36, 6, 22, 40]]}}}
        lw = E.Leinwand(bytearray(64 * 52 * 4), 64, 52)

        def alpha(x, y):
            return lw.buf[(y * 64 + x) * 4 + 3]
        E.zeichne(lw, bild, "A")
        leer = bytes(lw.buf)
        # über einer Kachel: Ring außen (im Abstand), die Kachel selbst ungetönt
        bild["ausgaben"]["A"]["ablage"] = [6, 6, 22, 40]
        E.zeichne(lw, bild, "A")
        self.assertGreater(alpha(3, 26), 150)                             # Ring links neben der Kachel
        self.assertEqual(alpha(17, 26), 0)                                # Mitte der Kachel frei
        # über einem freien Feld: getönt und mit Ring
        bild["ausgaben"]["A"]["ablage"] = [36, 6, 22, 40]
        E.zeichne(lw, bild, "A")
        self.assertGreater(alpha(47, 26), 0)
        self.assertGreater(alpha(33, 26), 150)
        for bad in ([1, 2, 3], "x", [0, 0, -1, 5], {"x": 1}):
            bild["ausgaben"]["A"]["ablage"] = bad
            E.zeichne(lw, bild, "A")                                      # ungültig: wie ohne, kein Fehler
            self.assertEqual(bytes(lw.buf), leer)


class Seiten(unittest.TestCase):
    def lesen(self, name):
        with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
            return f.read()

    def test_dateien_meldet_lage_und_legt_ab(self):
        js = self.lesen("dateien.js")
        teil = js.split("// --- Aus der Kachel hinaus ziehen", 1)[1].split("// --- Daten: Long-Poll", 1)[0]
        self.assertEqual(set(re.findall(r'befehl\("([a-z_.]+)"', teil)) - {"datei.verschieben", "datei.loeschen"},
                         {"datei.ziehen", "datei.ablegen"})
        self.assertIn("const SKALA = 10000, GRENZE = 40 * SKALA;", teil)
        self.assertEqual((AB.SKALA, AB.GRENZE), (10000, 40 * 10000))
        self.assertIn("setInterval(aussenSenden, 1000)", teil)          # Lage wiederholen (ABLAGE_S = 3)
        self.assertLess(1.0, C.ABLAGE_S)
        self.assertIn('if (zug.geist && istDraussen(e)) { aussenAblegen(e); return; }', teil)

    def test_notizen_fuegt_als_text_ein(self):
        js = self.lesen("notizen.js")
        self.assertIn('"&ein=" + ein', js)
        self.assertIn("text.setRangeText(", js)
        self.assertNotIn("innerHTML", js)


if __name__ == "__main__":
    unittest.main()
