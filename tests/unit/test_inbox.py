"""Updater U6b: Inbox – Nachrichten des Systems (inbox.py), System-Kachel mit Rolle "inbox", Symbol in der Leiste."""
import json
import os
import re
import shutil
import stat
import tempfile
import unittest
from unittest import mock

from onehumanity_os import apps as A
from onehumanity_os import commands
from onehumanity_os import inbox as I
from onehumanity_os import leiste as L
from onehumanity_os import schema
from onehumanity_os.core import SYSTEM_ARTEN, SYSTEM_TITEL, ApiError
from onehumanity_os.server import INBOX_BEFEHLE, ROLES, STATIC, Api
from tests.unit.test_core import Base

SHELL_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "shell")
INBOX_URL = "http://127.0.0.1:7777/inbox#token=ib"
CHANGELOG = {"version": "0.2.0", "punkte": ["Neu: die Inbox", "Schneller beim Start"], "details": "Zeile 1\nZeile 2"}


def os_nachricht(version="0.2.0", **mehr):
    return dict({"id": "os-" + version, "art": "os", "zeit": 100, "gelesen": False, "version": version,
                 "punkte": ["Neu"]}, **mehr)


class Rein(unittest.TestCase):
    def test_lies_debian(self):
        for text, erwartet in (("13.8\n", "13.8"), ("13", "13"), ("13.8.1", "13.8.1"), ("trixie/sid\n", None),
                               ("", None), (None, None), ("1.2.3.4", None), ("13.8 x", None), ("-1", None)):
            self.assertEqual(I.lies_debian(text), erwartet, text)

    def test_nachricht_os(self):
        n = os_nachricht(details="Mehr")
        self.assertEqual(I.pruefe_nachricht(n), n)
        ohne = os_nachricht(punkte=[])
        self.assertEqual(I.pruefe_nachricht(ohne), ohne)                       # ohne Changelog: nur die Version
        for falsch in (os_nachricht(id="os-0.3.0"), os_nachricht(version="1.0"), os_nachricht(punkte="x"),
                       os_nachricht(punkte=["a", "b", "c", "d"]), os_nachricht(punkte=["x" * 121]),
                       os_nachricht(punkte=["a‮b"]), os_nachricht(punkte=[], details="nur Details"),
                       os_nachricht(zeit=-1), os_nachricht(zeit=True), os_nachricht(gelesen=1),
                       os_nachricht(fremd=1), {"id": "os-0.2.0", "art": "os"}, "x", None,
                       os_nachricht(art="neustart")):
            with self.assertRaises(ValueError, msg=repr(falsch)[:80]):
                I.pruefe_nachricht(falsch)

    def test_nachricht_debian(self):
        n = {"id": "debian-13.9", "art": "debian", "zeit": 5, "gelesen": True, "von": "13.8", "nach": "13.9"}
        self.assertEqual(I.pruefe_nachricht(n), n)
        for k, v in (("id", "debian-13.8"), ("von", "trixie"), ("nach", "13.9 "), ("id", "debian-<b>")):
            with self.assertRaises(ValueError, msg=k):
                I.pruefe_nachricht(dict(n, **{k: v}))

    def test_zustand(self):
        self.assertEqual(I.pruefe_zustand({}), I.leerer_zustand())             # fehlende Schlüssel: Standard
        z = {"nachrichten": [os_nachricht()], "os_version": "0.2.0", "debian_version": "13.8", "neustart_gelesen": 7,
             "hinweis_gezeigt": "0.2.0", "sprung_angeboten": "forky"}
        self.assertEqual(I.pruefe_zustand(z), z)
        alt = dict(z)
        del alt["hinweis_gezeigt"], alt["sprung_angeboten"]                  # inbox.json von vor Hinweis und Sprung
        self.assertEqual(I.pruefe_zustand(alt), dict(z, hinweis_gezeigt=None, sprung_angeboten=None))
        for falsch in ({"fremd": 1}, {"nachrichten": {}}, {"nachrichten": [os_nachricht()] * 2},
                       {"nachrichten": [os_nachricht(version="0.%d.0" % i) for i in range(I.MAX_NACHRICHTEN + 1)]},
                       {"os_version": "x"}, {"debian_version": "sid"}, {"neustart_gelesen": "1"},
                       {"hinweis_gezeigt": "1.0"}, {"hinweis_gezeigt": 1}, []):
            with self.assertRaises(ValueError, msg=repr(falsch)[:60]):
                I.pruefe_zustand(falsch)


class MitDateien(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="inbox-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.pfad = os.path.join(self.d, "inbox.json")
        self.debian = os.path.join(self.d, "debian_version")
        self.changelog = os.path.join(self.d, "CHANGELOG.json")
        self.schreibe(self.debian, "13.8\n")
        self.schreibe(self.changelog, json.dumps(CHANGELOG))
        self.jetzt = [1000.0]
        self.gemeldet = []
        self.neustart = None

    def schreibe(self, pfad, text):
        with open(pfad, "w") as f:
            f.write(text)

    def inbox(self, version="0.1.0"):
        return I.Inbox(self.pfad, os_version=version, changelog_pfad=self.changelog, debian_pfad=self.debian,
                       neustart=self.neustart, uhr=lambda: self.jetzt[0], bei_aenderung=lambda: self.gemeldet.append(1))

    def gespeichert(self):
        with open(self.pfad) as f:
            return json.load(f)

    def test_ruecksprung_entfernt_nachrichten_hoeherer_versionen(self):
        # 0.1.0 -> 0.2.0 (Nachricht), dann Rücksprung auf 0.1.0: „Neu in Version 0.2.0“ fällt weg
        self.inbox().beim_start()
        self.assertEqual([n["id"] for n in self.inbox("0.2.0")
                          .beim_start()], ["os-0.2.0"])
        zurueck = self.inbox("0.1.0")
        with self.assertLogs("onehumanity_os.inbox", "INFO") as cm:
            self.assertEqual(zurueck.beim_start(), [])
        self.assertIn("os-0.2.0 entfernt", cm.output[-1])
        self.assertEqual(zurueck.liste(), {"nachrichten": [], "ungelesen": 0})
        self.assertEqual(self.gespeichert()["nachrichten"], [])
        self.assertEqual(self.gespeichert()["os_version"], "0.1.0")
        # wieder auf 0.2.0: eine neue Nachricht
        self.assertEqual([n["id"] for n in self.inbox("0.2.0")
                          .beim_start()], ["os-0.2.0"])

    def test_erster_start_nur_merken(self):
        self.assertEqual(self.inbox().beim_start(), [])
        self.assertEqual(self.gespeichert(), {"nachrichten": [], "os_version": "0.1.0", "debian_version": "13.8",
                                              "neustart_gelesen": None, "hinweis_gezeigt": None,
                                              "sprung_angeboten": None})
        self.assertEqual(stat.S_IMODE(os.stat(self.pfad).st_mode), 0o600)
        self.assertEqual(self.inbox().beim_start(), [])                         # gleiche Versionen: nichts
        self.assertEqual(self.inbox().liste(), {"nachrichten": [], "ungelesen": 0})

    def test_neue_os_version_mit_changelog(self):
        self.inbox().beim_start()
        self.jetzt[0] = 2000.0
        ib = self.inbox("0.2.0")
        neu = ib.beim_start()
        self.assertEqual([n["id"] for n in neu], ["os-0.2.0"])
        self.assertEqual(ib.liste(), {"ungelesen": 1, "nachrichten": [dict(CHANGELOG, id="os-0.2.0", art="os",
                                                                           zeit=2000, gelesen=False)]})
        self.assertEqual(ib.ungelesen(), {"ungelesen": 1})
        self.assertEqual(self.inbox("0.2.0").liste()["ungelesen"], 1)           # gespeichert
        self.assertEqual(self.gespeichert()["os_version"], "0.2.0")

    def test_changelog_fehlt_oder_falsch(self):
        self.inbox().beim_start()
        os.unlink(self.changelog)
        with mock.patch.object(I.log, "warning") as warnung:
            n = self.inbox("0.2.0").beim_start()[0]
        self.assertEqual((n["punkte"], "details" in n), ([], False))
        self.assertIn("kein Changelog", warnung.call_args[0][0])
        self.schreibe(self.changelog, json.dumps(dict(CHANGELOG, version="0.2.0")))
        os.symlink(self.changelog, os.path.join(self.d, "verweis.json"))
        self.changelog = os.path.join(self.d, "verweis.json")                  # Verweis: nicht gefolgt
        with mock.patch.object(I.log, "warning"):
            self.assertEqual(self.inbox("0.3.0").beim_start()[0]["punkte"], [])
        self.changelog = os.path.join(self.d, "CHANGELOG.json")                # gehört zu 0.2.0, nicht zu 0.4.0
        with mock.patch.object(I.log, "warning") as warnung:
            self.assertEqual(self.inbox("0.4.0").beim_start()[0]["punkte"], [])
        self.assertIn("ungültig", warnung.call_args[0][0])

    def test_ruecksprung_ohne_nachricht(self):
        self.inbox("0.2.0").beim_start()
        self.assertEqual(self.inbox("0.1.0").beim_start(), [])
        self.assertEqual(self.gespeichert()["os_version"], "0.1.0")
        self.assertEqual([n["id"] for n in self.inbox("0.2.0").beim_start()], ["os-0.2.0"])  # wieder vor: neu
        self.assertEqual(self.inbox(None).beim_start(), [])                    # Entwicklung: keine Version
        self.assertEqual(self.gespeichert()["os_version"], "0.2.0")

    def test_debian_punkt_update(self):
        self.inbox().beim_start()
        self.schreibe(self.debian, "13.9\n")
        self.jetzt[0] = 3000.0
        self.assertEqual(self.inbox().beim_start(), [{"id": "debian-13.9", "art": "debian", "zeit": 3000,
                                                      "gelesen": False, "von": "13.8", "nach": "13.9"}])
        self.schreibe(self.debian, "forky/sid\n")                              # testing: nicht lesbar, nichts
        self.assertEqual(self.inbox().beim_start(), [])
        self.assertEqual(self.gespeichert()["debian_version"], "13.9")
        os.unlink(self.debian)
        self.assertEqual(self.inbox().beim_start(), [])

    def test_gelesen_und_entfernen(self):
        self.inbox().beim_start()
        self.schreibe(self.debian, "13.9\n")
        ib = self.inbox("0.2.0")
        ib.beim_start()
        self.assertEqual([n["id"] for n in ib.liste()["nachrichten"]], ["debian-13.9", "os-0.2.0"])  # neueste zuerst
        self.assertEqual(ib.liste()["ungelesen"], 2)
        r = ib.gelesen()
        self.assertEqual((r["ungelesen"], self.gemeldet), (0, [1]))
        ib.gelesen()
        self.assertEqual(self.gemeldet, [1])                                   # nichts geändert: keine Meldung
        with self.assertRaises(ApiError) as cm:
            ib.entfernen("os-9.9.9")
        self.assertEqual(cm.exception.status, 404)
        self.assertEqual([n["id"] for n in ib.entfernen("os-0.2.0")["nachrichten"]], ["debian-13.9"])
        self.assertEqual([n["id"] for n in self.inbox("0.2.0").liste()["nachrichten"]], ["debian-13.9"])

    def test_hoechstens_50(self):
        ib = self.inbox()
        for i in range(I.MAX_NACHRICHTEN + 5):
            with ib._lock:
                ib._hinzu(os_nachricht(version="1.%d.0" % i))
        ids = [n["id"] for n in ib.liste()["nachrichten"]]
        self.assertEqual((len(ids), ids[0], ids[-1]), (I.MAX_NACHRICHTEN, "os-1.54.0", "os-1.5.0"))

    def test_neustart_empfohlen(self):
        self.neustart = mock.Mock()
        self.neustart.stand.return_value = {"empfohlen": True, "seit": 500, "sicherheit": 2, "pakete": 3,
                                            "system": False, "noetig": True}
        ib = self.inbox()
        ib.beim_start()
        self.assertEqual(ib.liste(), {"ungelesen": 1, "nachrichten": [
            {"id": "neustart", "art": "neustart", "zeit": 500, "gelesen": False, "sicherheit": 2, "pakete": 3,
             "system": False}]})
        with self.assertRaises(ApiError) as cm:
            ib.entfernen("neustart")
        self.assertEqual(cm.exception.status, 409)
        self.assertEqual(ib.gelesen()["ungelesen"], 0)
        self.assertEqual(self.gespeichert()["neustart_gelesen"], 500)
        self.assertTrue(self.inbox().liste()["nachrichten"][0]["gelesen"])      # gemerkt
        self.neustart.stand.return_value = dict(self.neustart.stand.return_value, seit=900)
        self.assertEqual(ib.liste()["ungelesen"], 1)                           # neues Sicherheitsupdate: wieder neu
        self.neustart.stand.return_value = {"empfohlen": False, "seit": None}
        self.assertEqual(ib.liste(), {"nachrichten": [], "ungelesen": 0})      # nach dem Neustart weg
        self.neustart.stand.side_effect = OSError("kaputt")
        with mock.patch.object(I.log, "warning"):
            self.assertEqual(ib.liste()["ungelesen"], 0)

    def test_punkt_in_der_leiste_von_selbst(self):
        self.neustart = mock.Mock()
        self.neustart.stand.return_value = {"empfohlen": False, "seit": None}
        ib = self.inbox()
        ib.pruefen_und_melden()
        self.assertEqual(self.gemeldet, [1])                                   # erster Stand
        ib.pruefen_und_melden()
        self.assertEqual(self.gemeldet, [1])
        self.neustart.stand.return_value = {"empfohlen": True, "seit": 5, "sicherheit": 1, "pakete": 1,
                                            "system": False}
        ib.pruefen_und_melden()
        self.assertEqual(self.gemeldet, [1, 1])

    def test_kaputter_zustand_beginnt_leer(self):
        for inhalt in ("{", json.dumps({"nachrichten": "x"}), json.dumps({"fremd": 1}), "x" * (I.MAX_ZUSTAND + 1)):
            self.schreibe(self.pfad, inhalt)
            with mock.patch.object(I.log, "warning") as warnung:
                self.assertEqual(self.inbox()._z, I.leerer_zustand())
            self.assertIn("ungültig", warnung.call_args[0][0] % warnung.call_args[0][1:])
        os.unlink(self.pfad)
        os.mkdir(self.pfad)                                                     # Ordner statt Datei
        with mock.patch.object(I.log, "warning") as warnung:
            self.assertEqual(self.inbox()._z, I.leerer_zustand())
        self.assertIn("keine normale Datei", warnung.call_args[0][0])
        os.rmdir(self.pfad)
        ziel = os.path.join(self.d, "woanders.json")
        self.schreibe(ziel, json.dumps({"os_version": "0.1.0"}))
        os.symlink(ziel, self.pfad)                                             # Verweis: nicht gefolgt
        with mock.patch.object(I.log, "warning"):
            self.assertEqual(self.inbox()._z, I.leerer_zustand())

    def test_ohne_datei_nur_im_speicher(self):
        ib = I.Inbox(None, os_version="0.1.0", debian_pfad=self.debian)
        self.assertEqual(ib.beim_start(), [])
        self.assertEqual(ib.liste(), {"nachrichten": [], "ungelesen": 0})


class Kachel(Base):
    """Die Inbox ist eine System-Kachel: eigene Seite vom Daemon, nicht in der Web-cgroup; es gibt sie einmal."""

    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.core.system_urls = {"inbox": lambda: INBOX_URL}
        self.inbox = I.Inbox(os.path.join(self.tmp, "inbox.json"), os_version="0.1.0",
                             debian_pfad=os.path.join(self.tmp, "fehlt"))
        self.reg = commands.build(self.core, None, None, inbox=self.inbox)

    def test_arten_katalog_und_leiste(self):
        self.assertEqual((SYSTEM_ARTEN["inbox"], SYSTEM_TITEL["inbox"]), ("inbox:", "Inbox"))
        self.assertEqual(sorted(schema.SYSTEM_ARTEN), sorted(SYSTEM_ARTEN))
        self.assertEqual([a for a in A.APPS if a["name"] == "inbox"][0]["art"], "inbox")
        self.assertIn("inbox", L.NAMEN)
        self.assertEqual(L.STANDARD_ORTE["inbox"], "rechts")
        with open(os.path.join(SHELL_DIR, "shell.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn('inbox: "inbox"', js)                                    # ELEMENT_ID der Leiste
        self.assertIn('befehl("inbox.oeffnen")', js)

    def test_oeffnen_einmal(self):
        r = self.reg.call("inbox.oeffnen", {})["ergebnis"]
        self.map_all()
        t = [k for k in self.core.tiles.values() if k.art == "inbox"]
        self.assertEqual((len(t), t[0].id, t[0].url), (1, r["id"], "inbox:"))
        self.assertTrue(t[0].proc.key.startswith("sys-inbox-"), t[0].proc.key)
        self.assertEqual(t[0].proc.url, INBOX_URL)
        self.reg.call("inbox.oeffnen", {})
        self.reg.call("app.oeffnen", {"name": "inbox"})
        self.map_all()
        self.assertEqual(len([k for k in self.core.tiles.values() if k.art == "inbox"]), 1)

    def test_befehle(self):
        self.assertEqual(self.reg.call("inbox.liste", {})["ergebnis"], {"nachrichten": [], "ungelesen": 0})
        self.assertEqual(self.reg.call("inbox.gelesen", {})["ergebnis"]["ungelesen"], 0)
        with self.assertRaises(ApiError) as cm:
            self.reg.call("inbox.entfernen", {"kennung": "neustart"})
        self.assertEqual(cm.exception.status, 409)
        reg = commands.build(self.core, None, None)
        for name in ("inbox.liste", "inbox.oeffnen"):
            with self.assertRaises(ApiError) as cm:
                reg.call(name, {})
            self.assertEqual(cm.exception.status, 501, name)

    def test_inbox_im_arbeitsraum(self):
        ws = {"version": 1, "outputs": [{"name": "OUT-1", "layout": "halves", "tiles": [{"art": "inbox", "slot": 0}]}]}
        self.assertEqual(schema.validate(ws)["outputs"][0]["tiles"], [{"art": "inbox", "slot": 0}])


class Rolle(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.core.system_urls = {"inbox": lambda: INBOX_URL, "einstellungen": lambda: INBOX_URL}
        inbox = I.Inbox(None, os_version="0.1.0", debian_pfad=os.path.join(self.tmp, "fehlt"))
        self.api = Api(self.core, None, commands.build(self.core, None, None, inbox=inbox))

    def st(self, method, path, body=None, role="inbox"):
        return self.api.handle(method, path, {}, body, role=role)

    def test_rolle_und_befehle(self):
        self.assertIn("inbox", ROLES)
        self.assertEqual(INBOX_BEFEHLE, {"inbox.liste", "inbox.gelesen", "inbox.entfernen", "energie.neustart",
                                         "einstellungen.oeffnen"})
        self.assertNotIn("inbox.oeffnen", INBOX_BEFEHLE)

    def test_darf(self):
        self.assertEqual(self.st("POST", "/api/befehle/inbox.liste", {}), (200, {"befehl": "inbox.liste", "ergebnis": {
            "nachrichten": [], "ungelesen": 0}}))
        self.assertEqual(self.st("POST", "/api/befehle/inbox.gelesen", {})[0], 200)
        self.assertEqual(self.st("POST", "/api/befehle/inbox.entfernen", {"kennung": "os-1.0.0"})[0], 404)

    def test_darf_nicht(self):
        for method, path, body in (("POST", "/api/befehle/kachel.oeffnen", {"url": "https://a.example/"}),
                                   ("POST", "/api/befehle/update.pruefen", {}),
                                   ("POST", "/api/befehle/energie.ausschalten", {}),
                                   ("POST", "/api/befehle/inbox.oeffnen", {}),
                                   ("POST", "/api/tiles", {"url": "https://a.example/"}),
                                   ("GET", "/api/state", None), ("GET", "/api/einstellungen", None),
                                   ("GET", "/api/apps", None)):
            self.assertEqual(self.st(method, path, body)[0], 403, path)

    def test_andere_rollen(self):
        for rolle in ("suche", "dateien", "notizen", "sperre", "einrichtung", "vorlage", "rechner", "store"):
            self.assertEqual(self.st("POST", "/api/befehle/inbox.gelesen", {}, role=rolle)[0], 403, rolle)
        self.assertEqual(self.st("POST", "/api/befehle/inbox.oeffnen", {}, role="shell")[0], 200)


class SeitenQuelltext(unittest.TestCase):
    """Nachrichten kommen nur als Text auf die Seite: kein innerHTML & Co., keine fremden Quellen."""

    def lesen(self, name):
        with open(os.path.join(SHELL_DIR, name), encoding="utf-8") as f:
            return f.read()

    def test_kein_html_aus_daten(self):
        js = self.lesen("inbox.js")
        for verboten in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                         "setAttribute(\"on", "srcdoc", "DOMParser", "createContextualFragment"):
            self.assertNotIn(verboten, js, verboten)

    def test_nur_eigene_quellen(self):
        html = self.lesen("inbox.html")
        for url in re.findall(r'(?:src|href)="([^"]+)"', html):
            self.assertTrue(url.startswith("/") and not url.startswith("//"), url)
        self.assertNotIn("<script>", html)
        self.assertNotIn("style=", html)
        self.assertNotRegex(self.lesen("inbox.js"), r"https?://")
        for pfad in ("/inbox", "/inbox.js", "/inbox.css"):
            self.assertIn(pfad, STATIC)

    def test_texte_in_beiden_sprachen(self):
        js = self.lesen("inbox.js")
        teil = js.split("window.Texte.dazu({", 1)[1].split("\n  });", 1)[0]
        de, en = teil.split("\n  }, {", 1)
        schluessel_de = set(re.findall(r'"(inbox\.[a-z_0-9]+)":', de))
        self.assertEqual(schluessel_de, set(re.findall(r'"(inbox\.[a-z_0-9]+)":', en)))
        benutzt = set(re.findall(r'T\("(inbox\.[a-z_0-9]+)"', js)) | {"inbox.wirklich"}
        benutzt |= set(re.findall(r'data-t="(inbox\.[a-z_0-9]+)"', self.lesen("inbox.html")))
        self.assertLessEqual(benutzt, schluessel_de)
        shell = self.lesen("shell.js")
        for k in ("leiste.inbox1", "leiste.inbox", "system.inbox"):
            self.assertEqual(shell.count('"%s":' % k), 2, k)                    # Deutsch und Englisch


if __name__ == "__main__":
    unittest.main()
