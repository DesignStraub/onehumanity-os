"""Updater U7a: großer Sprung – neue Debian-Hauptversion (sprung.py), Angebot in der Inbox (Art "sprung")."""
import json
import os
import re
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from onehumanity_os import commands
from onehumanity_os import inbox as I
from onehumanity_os import sprung as S
from tests.unit.test_core import Base

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")
# Kopf wie bei deb.debian.org (gekürzt), dahinter Prüfsummen
KOPF = (b"Origin: Debian\nLabel: Debian\nSuite: stable\nVersion: 13.8\nCodename: trixie\n"
        b"Changelogs: https://metadata.ftp-master.debian.org/changelogs/@CHANGEPATH@_changelog\n"
        b"Date: Sat, 21 Nov 2026 09:15:44 UTC\nAcquire-By-Hash: yes\n"
        b"Architectures: all amd64 arm64 armel armhf i386 ppc64el riscv64 s390x\n"
        b"Components: main contrib non-free-firmware non-free\nDescription: Debian 13.8 Released 21 November 2026\n"
        b"MD5Sum:\n 3e498904a30e240573dac8ddac594e6f  1961125 contrib/Contents-all\n")
TRIXIE = {"codename": "trixie", "version": "13"}


def release(codename="forky", version="14.0", origin="Debian", suite="stable"):
    return ("Origin: %s\nSuite: %s\nVersion: %s\nCodename: %s\nMD5Sum:\n abc 1 main/x\n"
            % (origin, suite, version, codename)).encode()


class Lesen(unittest.TestCase):
    def test_echter_kopf(self):
        self.assertEqual(S.lies_release(KOPF), {"codename": "trixie", "version": "13.8"})

    def test_crlf_und_ohne_version(self):
        self.assertEqual(S.lies_release(b"Origin: Debian\r\nSuite: stable\r\nCodename: forky\r\n\r\nRest: x\r\n"),
                         {"codename": "forky", "version": None})

    def test_nur_der_kopf_zaehlt(self):
        # hinter der ersten eingerückten Zeile steht nichts mehr, was gelesen wird (auch kein zweiter Codename)
        self.assertEqual(S.lies_release(release() + b"Codename: duke\n")["codename"], "forky")

    def test_abgeschnitten_nach_8_kb(self):
        daten = release() + b" " + b"x" * (S.MAX_KOPF * 2)
        self.assertEqual(S.lies_release(daten)["codename"], "forky")
        # ohne Ende des Kopfs in den 8 KB: die halbe letzte Zeile fällt weg, Codename stand davor
        lang = b"Origin: Debian\nSuite: stable\nCodename: forky\n" + b"Description: " + b"y" * S.MAX_KOPF
        self.assertEqual(S.lies_release(lang)["codename"], "forky")

    def test_ungueltig(self):
        faelle = [
            b"", b"<!DOCTYPE html>\n<html>Anmeldung im WLAN</html>\n", b"\x00\x01\x02",
            release(origin="Ubuntu"), release(suite="testing"), release(codename="Forky"), release(codename="f"),
            release(codename="x" * 25), release(codename="for ky"), release(codename="forky\x1b[31m"),
            release(version="14a"), release(version="1.2.3.4"), release(version=""),
            b"Origin: Debian\nSuite: stable\nCodename: forky\nCodename: duke\n",
            b"Origin: Debian\nSuite: stable\n",
            "Origin: Debian\nSuite: stable\nCodename: forky\nDescription: Debian ü\n".encode("utf-8"),
        ]
        for daten in faelle:
            with self.subTest(daten=daten[:60]):
                with self.assertRaises(S.SprungFehler):
                    S.lies_release(daten)
        with self.assertRaises(S.SprungFehler):
            S.lies_release(None)

    def test_eigenes_system(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        p = os.path.join(d, "os-release")
        for text, erwartet in (
                ('PRETTY_NAME="Debian GNU/Linux 13 (trixie)"\nVERSION_ID="13"\nVERSION_CODENAME=trixie\n', TRIXIE),
                ("VERSION_CODENAME='forky'\n", {"codename": "forky", "version": None}),
                ('VERSION_CODENAME="Trixie"\nVERSION_ID="13a"\n', {"codename": None, "version": None}),
                ("", {"codename": None, "version": None})):
            with open(p, "w") as f:
                f.write(text)
            self.assertEqual(S.eigenes_system(p), erwartet, text)
        self.assertEqual(S.eigenes_system(os.path.join(d, "fehlt")), {"codename": None, "version": None})

    def test_ist_sprung(self):
        self.assertFalse(S.ist_sprung(TRIXIE, {"codename": "trixie", "version": "13.8"}))
        self.assertTrue(S.ist_sprung(TRIXIE, {"codename": "forky", "version": "14.0"}))
        self.assertTrue(S.ist_sprung(TRIXIE, {"codename": "forky", "version": None}))
        self.assertTrue(S.ist_sprung({"codename": "trixie", "version": None}, {"codename": "forky", "version": "14"}))
        # Gerät mit testing (forky, 14), stable noch trixie: kein Sprung
        self.assertFalse(S.ist_sprung({"codename": "forky", "version": "14"}, {"codename": "trixie", "version": "13.8"}))

    def test_bereitschaft(self):
        g = 1000 ** 3
        self.assertEqual(S.bereitschaft(12 * g, True), {"platz_frei": 12 * g, "platz_noetig": 5 * g, "platz_ok": True,
                                                        "netzteil": True, "bereit": True})
        self.assertFalse(S.bereitschaft(4 * g, True)["bereit"])
        self.assertFalse(S.bereitschaft(4 * g, True)["platz_ok"])
        self.assertTrue(S.bereitschaft(5 * g, True)["bereit"])
        self.assertEqual(S.bereitschaft(12 * g, False)["bereit"], False)
        self.assertEqual(S.bereitschaft(None, None), {"platz_frei": None, "platz_noetig": 5 * g, "platz_ok": False,
                                                      "netzteil": None, "bereit": False})
        self.assertIsInstance(S.freier_platz("/"), int)
        self.assertIsNone(S.freier_platz("/gibt/es/nicht"))

    def test_testbasis_nur_dev(self):
        dev = {"ONEHUMANITY_PROFIL": "dev"}
        self.assertEqual(S.testbasis(dict(dev, ONEHUMANITY_TESTSCHALTER_DEBIAN="http://127.0.0.1:8097")),
                         "http://127.0.0.1:8097")
        self.assertIsNone(S.testbasis({}))
        for env in ({"ONEHUMANITY_TESTSCHALTER_DEBIAN": "http://127.0.0.1:8097"},
                    {"ONEHUMANITY_PROFIL": "user", "ONEHUMANITY_TESTSCHALTER_DEBIAN": "http://127.0.0.1:8097"},
                    dict(dev, ONEHUMANITY_TESTSCHALTER_DEBIAN="https://deb.debian.org"),
                    dict(dev, ONEHUMANITY_TESTSCHALTER_DEBIAN="http://127.0.0.1:99999"),
                    dict(dev, ONEHUMANITY_TESTSCHALTER_DEBIAN="http://localhost:8097"),
                    dict(dev, ONEHUMANITY_TESTSCHALTER_DEBIAN="http://127.0.0.1:8097/pfad")):
            with self.subTest(env=env), self.assertLogs("onehumanity_os.sprung", "WARNING"):
                self.assertIsNone(S.testbasis(env))
        with self.assertRaises(ValueError):
            S.hole_release("http://example.org:80")

    def test_feste_adresse(self):
        self.assertEqual((S.HOST, S.PFAD), ("deb.debian.org", "/debian/dists/stable/Release"))
        self.assertEqual((S.START_PAUSE, S.TAKT), (300.0, 6 * 3600.0))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        srv = self.server
        srv.abfragen.append((self.path, self.headers.get("Range"), self.headers.get("User-Agent")))
        status, daten, kopf = srv.antwort
        self.send_response(status)
        for k, v in kopf.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def log_message(self, *_a):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass                                # der Client schließt nach 8 KB, mitten in einer großen Antwort


class Holen(unittest.TestCase):
    """hole_release gegen einen Testserver auf 127.0.0.1 (der Weg des Testschalters)."""

    def setUp(self):
        self.srv = Server(("127.0.0.1", 0), Handler)
        self.srv.abfragen = []
        self.srv.antwort = (200, KOPF, {})
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.basis = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def test_liest_den_kopf_mit_range(self):
        self.assertEqual(S.lies_release(S.hole_release(self.basis)), {"codename": "trixie", "version": "13.8"})
        self.assertEqual(self.srv.abfragen, [(S.PFAD, "bytes=0-8191", "OneHumanityOS-Updater")])

    def test_hoechstens_8_kb_auch_ohne_range(self):
        self.srv.antwort = (200, release() + b" x\n" * 20000, {})
        daten = S.hole_release(self.basis)
        self.assertEqual(len(daten), S.MAX_KOPF)
        self.assertEqual(S.lies_release(daten)["codename"], "forky")
        self.srv.antwort = (206, release(), {"Content-Range": "bytes 0-80/100000"})
        self.assertEqual(S.lies_release(S.hole_release(self.basis))["codename"], "forky")

    def test_status_und_weiterleitung_sind_fehler(self):
        for status, kopf in ((404, {}), (500, {}), (302, {"Location": "http://example.org/Release"}),
                             (301, {"Location": "/debian/dists/forky/Release"})):
            self.srv.antwort = (status, b"", kopf)
            with self.subTest(status=status):
                with self.assertRaises(S.SprungFehler) as cm:
                    S.hole_release(self.basis)
                self.assertIn("HTTP %d" % status, str(cm.exception))
        self.assertTrue(all(p == S.PFAD for p, _r, _a in self.srv.abfragen))   # keiner Weiterleitung gefolgt

    def test_nicht_erreichbar(self):
        port = self.srv.server_address[1]
        self.srv.shutdown()
        self.srv.server_close()
        with self.assertRaises(S.SprungFehler):
            S.hole_release("http://127.0.0.1:%d" % port, zeit=2.0)


class Ablauf(unittest.TestCase):
    """Sprung.pruefen mit einer echten Inbox (Datei in einem Testordner) und einer Release-Datei aus dem Speicher."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d)
        self.os_release = os.path.join(self.d, "os-release")
        with open(self.os_release, "w") as f:
            f.write('VERSION_ID="13"\nVERSION_CODENAME=trixie\n')
        self.pfad = os.path.join(self.d, "inbox.json")
        self.bereit = {"platz_frei": 1, "platz_noetig": 2, "platz_ok": False, "netzteil": True, "bereit": False}
        self.gemeldet = []
        self.inbox = I.Inbox(self.pfad, bei_aenderung=lambda: self.gemeldet.append(1),
                             bereitschaft=lambda: dict(self.bereit))
        self.datei = release("trixie", "13.8")
        self.sprung = S.Sprung(self.inbox, os_release=self.os_release, hole=lambda: self.datei)

    def sprung_nachrichten(self):
        return [n for n in self.inbox.liste()["nachrichten"] if n["art"] == "sprung"]

    def test_gleich_kein_angebot(self):
        self.assertEqual(self.sprung.pruefen()["ergebnis"], "gleich")
        self.assertEqual(self.sprung_nachrichten(), [])
        self.assertFalse(os.path.exists(self.pfad))

    def test_neu_einmal_je_codename(self):
        self.datei = release("forky", "14.0")
        erg = self.sprung.pruefen()
        self.assertEqual((erg["ergebnis"], erg["stable"], erg["eigen"]),
                         ("neu", {"codename": "forky", "version": "14.0"}, TRIXIE))
        n = self.sprung_nachrichten()
        self.assertEqual(len(n), 1)
        self.assertEqual({k: n[0][k] for k in ("id", "art", "gelesen", "codename", "version", "von", "bereit")},
                         {"id": "sprung-forky", "art": "sprung", "gelesen": False, "codename": "forky",
                          "version": "14.0", "von": "trixie", "bereit": self.bereit})
        self.assertEqual(self.inbox.liste()["ungelesen"], 1)
        self.assertEqual(self.gemeldet, [1])                          # Punkt in der Leiste
        with open(self.pfad) as f:
            z = json.load(f)
        self.assertEqual(z["sprung_angeboten"], "forky")
        self.assertNotIn("bereit", z["nachrichten"][0])                # nicht gespeichert, jedes Mal neu
        # zweite Prüfung: kein zweites Angebot, gelesen bleibt gelesen
        self.inbox.gelesen()
        self.assertEqual(self.sprung.pruefen()["ergebnis"], "schon_angeboten")
        self.assertEqual([m["gelesen"] for m in self.sprung_nachrichten()], [True])
        # entfernt: kommt nicht wieder, auch nicht nach einem Neustart des Daemons
        self.inbox.entfernen("sprung-forky")
        neu = I.Inbox(self.pfad, bereitschaft=lambda: self.bereit)
        self.assertEqual(S.Sprung(neu, os_release=self.os_release, hole=lambda: self.datei).pruefen()["ergebnis"],
                         "schon_angeboten")
        self.assertEqual([n for n in neu.liste()["nachrichten"] if n["art"] == "sprung"], [])
        # ein noch neuerer Codename: wieder ein Angebot
        self.datei = release("duke", "15.0")
        self.assertEqual(S.Sprung(neu, os_release=self.os_release, hole=lambda: self.datei).pruefen()["ergebnis"],
                         "neu")
        self.assertEqual([n["id"] for n in neu.liste()["nachrichten"] if n["art"] == "sprung"], ["sprung-duke"])

    def test_bereitschaft_jedes_mal_neu(self):
        self.datei = release("forky", "14.0")
        self.sprung.pruefen()
        self.assertFalse(self.sprung_nachrichten()[0]["bereit"]["bereit"])
        self.bereit = dict(self.bereit, platz_frei=9, platz_ok=True, bereit=True)
        self.assertTrue(self.sprung_nachrichten()[0]["bereit"]["bereit"])

    def test_bereitschaft_kaputt_oder_ohne(self):
        self.datei = release("forky", "14.0")
        self.sprung.pruefen()

        def kaputt():
            raise OSError("statvfs")
        self.inbox.bereitschaft = kaputt
        with self.assertLogs("onehumanity_os.inbox", "WARNING"):
            self.assertIsNone(self.sprung_nachrichten()[0]["bereit"])
        self.inbox.bereitschaft = None
        self.assertIsNone(self.sprung_nachrichten()[0]["bereit"])

    def test_fehler_nur_im_journal(self):
        def weg():
            raise S.SprungFehler("ConnectionRefusedError")
        for hole in (weg, lambda: b"<html>Portal</html>", lambda: release("forky", "14.0", suite="testing")):
            sp = S.Sprung(self.inbox, os_release=self.os_release, hole=hole)
            with self.assertLogs("onehumanity_os.sprung", "WARNING") as cm:
                self.assertEqual(sp.pruefen()["ergebnis"], "fehler")
            self.assertIn("nicht lesbar", cm.output[0])
        self.assertEqual(self.sprung_nachrichten(), [])
        self.assertEqual(self.gemeldet, [])

    def test_ohne_eigenen_codename(self):
        with open(self.os_release, "w") as f:
            f.write("ID=debian\n")
        self.datei = release("forky", "14.0")
        with self.assertLogs("onehumanity_os.sprung", "WARNING"):
            self.assertEqual(self.sprung.pruefen()["ergebnis"], "fehler")
        self.assertEqual(self.sprung_nachrichten(), [])

    def test_testing_geraet(self):
        with open(self.os_release, "w") as f:
            f.write('VERSION_ID="14"\nVERSION_CODENAME=forky\n')
        self.assertEqual(self.sprung.pruefen()["ergebnis"], "nicht_neuer")
        self.assertEqual(self.sprung_nachrichten(), [])

    def test_laeuft_schon(self):
        self.sprung._lock.acquire()
        self.addCleanup(self.sprung._lock.release)
        self.assertEqual(self.sprung.pruefen(), {"ergebnis": "laeuft"})

    def test_waechter_wartet_und_prueft(self):
        geprueft = threading.Event()
        self.datei = release("forky", "14.0")
        sp = S.Sprung(self.inbox, os_release=self.os_release, hole=lambda: (geprueft.set(), self.datei)[1])
        self.addCleanup(sp.anhalten)
        sp.waechter_starten(start_pause=0.05, takt=3600)
        self.assertTrue(geprueft.wait(5))
        for _ in range(100):
            if self.sprung_nachrichten():
                break
            threading.Event().wait(0.02)
        self.assertEqual([n["id"] for n in self.sprung_nachrichten()], ["sprung-forky"])


class InboxSchema(unittest.TestCase):
    def nachricht(self, **mehr):
        return dict({"id": "sprung-forky", "art": "sprung", "zeit": 100, "gelesen": False, "codename": "forky",
                     "version": "14.0", "von": "trixie"}, **mehr)

    def test_gueltig(self):
        self.assertEqual(I.pruefe_nachricht(self.nachricht()), self.nachricht())
        self.assertEqual(I.pruefe_nachricht(self.nachricht(version=None))["version"], None)

    def test_ungueltig(self):
        for falsch in (self.nachricht(id="sprung-duke"), self.nachricht(codename="Forky", id="sprung-Forky"),
                       self.nachricht(von="trixie!"), self.nachricht(von="forky"), self.nachricht(version="14a"),
                       self.nachricht(version=14), self.nachricht(bereit={"bereit": True}),
                       {k: v for k, v in self.nachricht().items() if k != "version"}):
            with self.subTest(falsch=falsch):
                with self.assertRaises(ValueError):
                    I.pruefe_nachricht(falsch)

    def test_zustand(self):
        self.assertEqual(I.pruefe_zustand({"sprung_angeboten": "forky"})["sprung_angeboten"], "forky")
        self.assertIsNone(I.pruefe_zustand({})["sprung_angeboten"])
        for falsch in ("Forky", "", 1, ["forky"]):
            with self.assertRaises(ValueError):
                I.pruefe_zustand({"sprung_angeboten": falsch})

    def test_ungueltiges_angebot_wird_nicht_gespeichert(self):
        inbox = I.Inbox(None)
        with self.assertLogs("onehumanity_os.inbox", "WARNING"):
            self.assertFalse(inbox.sprung_anbieten("trixie", "13.8", "trixie"))
        self.assertEqual(inbox.liste()["nachrichten"], [])
        self.assertIsNone(inbox._z["sprung_angeboten"])


class Befehl(Base):
    def test_update_pruefen_startet_auch_den_sprung(self):
        aufrufe = []

        class Osu:
            def pruefen(self):
                aufrufe.append("os")
                return {"ergebnis": "aktuell"}

            def pruefen_starten(self):
                aufrufe.append("os-hintergrund")
                return {"gestartet": True}

        class Sp:
            def pruefen_starten(self):
                aufrufe.append("sprung")
        reg = commands.build(self.core, None, None, osupdate=Osu(), sprung=Sp())
        reg.call("update.pruefen")
        reg.call("update.pruefen", {"hintergrund": "ja"})
        self.assertEqual(aufrufe, ["sprung", "os", "sprung", "os-hintergrund"])


class Seite(unittest.TestCase):
    def test_inbox_seite_zeigt_den_sprung_nur_als_text(self):
        with open(os.path.join(SHELL_DIR, "inbox.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertNotIn("innerHTML", js)
        self.assertNotIn("insertAdjacentHTML", js)
        teil = js[js.index('n.art === "sprung") {'):js.index('n.art === "neustart") {')]
        for k in ("inbox.sprung_text", "inbox.bereit_frage", "inbox.platz", "inbox.netz_ja", "inbox.netz_nein"):
            self.assertIn(k, teil)
        # jeder Text auf Deutsch und Englisch
        for k in ("inbox.sprung", "inbox.sprung_ohne", "inbox.sprung_text", "inbox.bereit_frage", "inbox.platz",
                  "inbox.platz_unbekannt", "inbox.netz_ja", "inbox.netz_nein", "inbox.netz_unbekannt"):
            self.assertEqual(len(re.findall(r'"%s":' % re.escape(k), js)), 2, k)


if __name__ == "__main__":
    unittest.main()
