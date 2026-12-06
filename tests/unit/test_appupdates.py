"""Updater U7b: gesammelte App-Updates (appupdates.py) – Runde nach der Prüfung des Stores, Automatik (nie mit neuen
Rechten, nie im Akkubetrieb unter 30 %, nie bei offener App), „Alle installieren“, Option in app-updates.json,
Befehle und Rollen."""
import json
import os
import socket
import stat
import threading
import time
import unittest
from unittest import mock

from onehumanity_os import appupdates as AU
from onehumanity_os import commands
from onehumanity_os import github as G
from onehumanity_os import inbox as I
from onehumanity_os import server
from onehumanity_os import store as S
from onehumanity_os.core import ApiError
from tests.unit.test_core import Base
from tests.unit.test_store_updates import KENNUNG, LATEST, REPO, UpdateTest

UHR, UHR_KENNUNG = "eva/uhr", "eva-uhr"
NEUE_DOMAIN = {"domains": ["api.example.org", "neu.example"]}


class LiesZustand(unittest.TestCase):
    def test_gueltig(self):
        self.assertIs(AU.lies_zustand(b'{"version": 1, "automatisch": true}'), True)
        self.assertIs(AU.lies_zustand(b'{"automatisch": false, "version": 1}'), False)

    def test_ungueltig(self):
        for roh in (b"", b"{", b"\xff", b"[]", b'{"version": 1}', b'{"version": 2, "automatisch": true}',
                    b'{"version": true, "automatisch": true}', b'{"version": 1, "automatisch": 1}',
                    b'{"version": 1, "automatisch": true, "mehr": 1}', b'{"version": NaN, "automatisch": true}',
                    b"[" * 50000 + b"]" * 50000, b" " * (AU.MAX_ZUSTAND + 1)):
            with self.assertRaises(ValueError, msg=roh[:20]):
                AU.lies_zustand(roh)


class AppUpdatesTest(UpdateTest):
    def setUp(self):
        super().setUp()
        self.akku = [True]
        self.offen = set()
        self.verlauf = []
        self.store.bei_update = lambda *a: self.verlauf.append(a)
        self.inbox = I.Inbox(None, os_version="0.1.0", debian_pfad=os.path.join(self.tmp, "fehlt"),
                             uhr=lambda: self.jetzt[0], apps_liste=self.apps.liste)
        self.pfad = os.path.join(self.tmp, AU.ZUSTAND_DATEI)
        self.au = self.neu()

    def neu(self):
        return AU.AppUpdates(self.store, self.apps, inbox=self.inbox, darf_laden=lambda: self.akku[0],
                             offen=lambda: self.offen, zustand_pfad=self.pfad)

    def zwei_updates(self):
        """Rechner 1.0.0 -> 1.1.0 (gleiche Rechte), Uhr 1.0.0 -> 1.1.0 (neue Domain), Prüfung des Stores."""
        self.installiert("1.0.0")
        self.installiert("1.0.0", repo=UHR)
        self.veroeffentlichen(REPO, "1.1.0")
        self.veroeffentlichen(UHR, "1.1.0", paket_manifest=NEUE_DOMAIN)
        self.store.updates(pruefen=True)

    def versionen(self):
        return {a["name"]: a["version"] for a in self.apps.liste()}

    def nachricht(self):
        apps = [n for n in self.inbox.liste()["nachrichten"] if n["art"] == "apps"]
        return apps[0] if apps else None


class Option(AppUpdatesTest):
    def test_standard_aus_gespeichert_und_geladen(self):
        self.assertFalse(self.au.automatisch())
        self.assertFalse(os.path.exists(self.pfad))
        with mock.patch.object(self.au, "pruefen_starten") as pruefen:
            erg = self.au.automatisch_setzen(True)
        pruefen.assert_called_once_with()                       # eingeschaltet: gleich nachsehen
        self.assertEqual(erg, {"automatisch": True, "ausstehend": 0, "rechte": 0, "laeuft": False, "bekannt": False})
        with open(self.pfad, "rb") as f:
            self.assertEqual(json.loads(f.read()), {"version": 1, "automatisch": True})
        self.assertEqual(stat.S_IMODE(os.stat(self.pfad).st_mode), 0o600)
        self.assertTrue(self.neu().automatisch())
        with mock.patch.object(self.au, "pruefen_starten") as pruefen:
            self.au.automatisch_setzen(False)
        pruefen.assert_not_called()
        self.assertFalse(self.neu().automatisch())

    def test_kaputt_ordner_oder_verweis(self):
        for inhalt in (b"{", b'{"version": 1, "automatisch": "ja"}', b" " * 5000):
            with open(self.pfad, "wb") as f:
                f.write(inhalt)
            with self.assertLogs("onehumanity_os.appupdates", "WARNING"):
                self.assertFalse(self.neu().automatisch(), inhalt[:10])
        ziel = os.path.join(self.tmp, "ziel.json")
        with open(ziel, "w") as f:
            f.write('{"version": 1, "automatisch": true}')
        os.unlink(self.pfad)
        os.symlink(ziel, self.pfad)
        with self.assertLogs("onehumanity_os.appupdates", "WARNING"):
            au = self.neu()
        self.assertFalse(au.automatisch())                      # dem Verweis nicht gefolgt
        with mock.patch.object(au, "pruefen_starten"):
            au.automatisch_setzen(True)
        self.assertFalse(os.path.islink(self.pfad))             # ersetzt, nicht hindurch geschrieben
        with open(ziel) as f:
            self.assertEqual(f.read(), '{"version": 1, "automatisch": true}')
        os.unlink(self.pfad)
        os.mkdir(self.pfad)
        with self.assertLogs("onehumanity_os.appupdates", "WARNING"):
            au = self.neu()                                     # Ordner: startet trotzdem, aus
        with self.assertRaises(ApiError) as cm:
            au.automatisch_setzen(True)
        self.assertEqual((cm.exception.status, cm.exception.code), (500, "write_failed"))
        self.assertFalse(au.automatisch())                      # nicht gespeichert: bleibt aus


class Runde(AppUpdatesTest):
    def test_ohne_automatik_nur_die_inbox(self):
        self.zwei_updates()
        erg = self.au.runde()
        self.assertEqual(erg["installiert"], [])
        # beide heißen „Test-App“: nach Titel, dann Kennung sortiert
        self.assertEqual([(e["name"], e["von"], e["auf"], e["rechte"]) for e in erg["wartet"]],
                         [(UHR_KENNUNG, "1.0.0", "1.1.0", True), (KENNUNG, "1.0.0", "1.1.0", False)])
        n = self.nachricht()
        self.assertEqual((n["gelesen"], [u["name"] for u in n["updates"]]), (False, [UHR_KENNUNG, KENNUNG]))
        self.assertEqual(self.versionen(), {KENNUNG: "1.0.0", UHR_KENNUNG: "1.0.0"})
        self.assertEqual(self.au.stand(), {"automatisch": False, "ausstehend": 2, "rechte": 1, "laeuft": False,
                                           "bekannt": True})

    def test_automatik_nie_mit_neuen_rechten(self):
        self.zwei_updates()
        self.au._automatisch = True
        erg = self.au.runde()
        self.assertEqual([e["name"] for e in erg["installiert"]], [KENNUNG])
        self.assertEqual(self.versionen(), {KENNUNG: "1.1.0", UHR_KENNUNG: "1.0.0"})
        self.assertEqual(self.verlauf, [(KENNUNG, "Test-App", "1.0.0", "1.1.0", True)])
        self.assertEqual([(u["name"], u["rechte"]) for u in self.nachricht()["updates"]], [(UHR_KENNUNG, True)])

    def test_automatik_wartet_auf_akku_und_geschlossene_app(self):
        self.zwei_updates()
        self.au._automatisch = True
        self.offen = {KENNUNG}
        self.assertEqual(self.au.runde()["installiert"], [])            # App offen: kein Neustart mitten drin
        self.offen, self.akku[0] = set(), False
        with self.assertLogs("onehumanity_os.appupdates", "INFO") as cm:
            self.assertEqual(self.au.runde()["installiert"], [])        # Akkubetrieb unter 30 %
        self.assertIn("Akkubetrieb", cm.output[-1])

        def kaputt():
            raise OSError("weg")
        self.akku[0], self.au.offen = True, kaputt
        with self.assertLogs("onehumanity_os.appupdates", "WARNING"):
            self.assertEqual(self.au.runde()["installiert"], [])        # offene Kacheln unbekannt: nichts
        self.au.offen = lambda: self.offen
        self.assertEqual([e["name"] for e in self.au.runde()["installiert"]], [KENNUNG])
        self.assertEqual([u["name"] for u in self.nachricht()["updates"]], [UHR_KENNUNG])

    def test_automatik_prueft_was_wirklich_installiert_wird(self):
        # Die Prüfung fand 1.1.0 (gleiche Rechte); danach zeigt der Store 1.2.0 mit neuer Domain (Details). Das
        # Angebot, das aktualisieren nähme, ist jetzt 1.2.0 – der Store lehnt es ab, nichts wird installiert.
        self.installiert("1.0.0")
        self.veroeffentlichen(REPO, "1.1.0")
        self.store.updates(pruefen=True)
        self.gh.leeren()
        self.veroeffentlichen(REPO, "1.2.0", paket_manifest=NEUE_DOMAIN)
        self.store.details(REPO)
        self.au._automatisch = True
        with self.assertLogs("onehumanity_os.appupdates", "WARNING") as cm:
            erg = self.au.runde()
        self.assertIn("Neue Rechte", cm.output[-1])
        self.assertEqual((erg["installiert"], self.versionen()), ([], {KENNUNG: "1.0.0"}))
        self.assertEqual([(e["auf"], e["rechte"]) for e in erg["wartet"]], [("1.1.0", True)])

    def test_nicht_installierbares_bleibt_weg(self):
        self.installiert("1.0.0")
        tag, _sha = self.veroeffentlichen(REPO, "1.1.0")
        del self.fake.antworten["/raw/%s/refs/tags/%s/onehumanity.json" % (REPO, tag)]   # kein Manifest im Repo
        self.store.updates(pruefen=True)
        self.assertFalse(self.store.updates()["updates"][0]["installierbar"])
        self.assertEqual(self.au.runde(), {"installiert": [], "wartet": []})
        self.assertIsNone(self.nachricht())

    def test_nach_pruefung_eine_runde_und_genau_eine_weitere(self):
        laeuft, weiter, runden = threading.Event(), threading.Event(), []

        def runde():
            runden.append(1)
            laeuft.set()
            weiter.wait(5)
        self.au.runde = runde
        self.au.nach_pruefung()
        self.assertTrue(laeuft.wait(5))
        for _ in range(3):
            self.au.nach_pruefung()                                     # während der Runde: merkt sich eine
        weiter.set()
        ende = time.monotonic() + 5
        while self.au._thread and time.monotonic() < ende:
            time.sleep(0.01)
        self.assertFalse(self.au._thread)
        self.assertEqual(len(runden), 2)

    def test_ueber_den_store(self):
        # store.nach_pruefung -> Runde im eigenen Thread -> Nachricht in der Inbox
        self.store.nach_pruefung = self.au.nach_pruefung
        self.installiert("1.0.0")
        self.veroeffentlichen(REPO, "1.1.0")
        self.store.updates(pruefen=True)
        ende = time.monotonic() + 5
        while (self.au._thread or self.nachricht() is None) and time.monotonic() < ende:
            time.sleep(0.01)
        self.assertEqual([u["auf"] for u in self.nachricht()["updates"]], ["1.1.0"])


class AlleInstallieren(AppUpdatesTest):
    def test_installiert_alles_ohne_neue_rechte(self):
        self.zwei_updates()
        self.au.runde()
        self.offen, self.akku[0] = {KENNUNG}, False                     # von Hand: auch offen und im Akkubetrieb
        self.jetzt[0] += S.ANGEBOT_ZEIT + 1                             # Angebote abgelaufen: prüft selbst neu
        erg = self.au.alle_installieren()
        self.assertEqual([(e["name"], e["von"], e["auf"]) for e in erg["installiert"]], [(KENNUNG, "1.0.0", "1.1.0")])
        self.assertEqual([(e["name"], e["rechte"], e["grund"]) for e in erg["uebrig"]],
                         [(UHR_KENNUNG, True, S.RECHTE_GRUND)])
        self.assertEqual(self.versionen(), {KENNUNG: "1.1.0", UHR_KENNUNG: "1.0.0"})
        self.assertEqual(self.verlauf, [(KENNUNG, "Test-App", "1.0.0", "1.1.0", False)])
        self.assertEqual([u["name"] for u in self.nachricht()["updates"]], [UHR_KENNUNG])
        # die Uhr einzeln im Store bestätigt: nichts wartet mehr, die Nachricht ist weg
        self.store.aktualisieren(UHR_KENNUNG)
        self.assertIsNone(self.nachricht())
        self.assertEqual(self.au.alle_installieren(), {"installiert": [], "uebrig": []})
        self.assertEqual([n for n in self.inbox._z["nachrichten"] if n["art"] == "apps"], [])

    def test_beschaeftigt(self):
        with self.au._lauf:
            with self.assertRaises(ApiError) as cm:
                self.au.alle_installieren()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "busy"))

    def test_github_limit(self):
        self.installiert("1.0.0")
        self.fake.json(LATEST % REPO, {"message": "API rate limit exceeded"}, 403,
                       {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(self.jetzt[0]) + 300)})
        with mock.patch.object(S.log, "warning"), self.assertRaises(ApiError) as cm:
            self.au.alle_installieren()
        self.assertEqual((cm.exception.status, cm.exception.code, cm.exception.extra), (429, "rate_limited",
                                                                                       {"warten": 300}))
        self.assertFalse(self.au._lauf.locked())

    def test_kein_netz(self):
        self.installiert("1.0.0")
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()                                                       # Port frei: Verbindung abgelehnt
        store = S.Store(G.GitHub("http://127.0.0.1:%d" % port), self.apps, self.store.laden_dir,
                        uhr=lambda: self.jetzt[0])
        au = AU.AppUpdates(store, self.apps, inbox=self.inbox, zustand_pfad=self.pfad)
        with mock.patch.object(S.log, "warning"), self.assertRaises(ApiError) as cm:
            au.alle_installieren()
        self.assertEqual((cm.exception.status, cm.exception.code), (502, "github_unreachable"))
        self.assertIn("GitHub nicht erreichbar", cm.exception.message)
        self.assertEqual(self.versionen(), {KENNUNG: "1.0.0"})
        self.assertFalse(au._lauf.locked())


class Befehle(Base):
    def test_befehle_und_verlauf(self):
        aufrufe = []

        class Apu:
            def alle_installieren(self):
                aufrufe.append("alle")
                return {"installiert": [], "uebrig": []}

            def automatisch_setzen(self, an):
                aufrufe.append(an)
                return {"automatisch": an}

            def pruefen_starten(self):
                aufrufe.append("pruefen")

            def stand(self):
                return {"automatisch": False, "ausstehend": 1, "rechte": 0, "laeuft": False}

        class Osu:
            def verlauf(self):
                return {"verlauf": [], "kanal": "stabil"}

            def pruefen_starten(self):
                return {"gestartet": True}
        reg = commands.build(self.core, None, None, osupdate=Osu(), appupdates=Apu())
        self.assertEqual(reg.call("update.apps_installieren")["ergebnis"], {"installiert": [], "uebrig": []})
        self.assertEqual(reg.call("update.apps_automatisch", {"an": "an"})["ergebnis"], {"automatisch": True})
        self.assertEqual(reg.call("update.apps_automatisch", {"an": "aus"})["ergebnis"], {"automatisch": False})
        with self.assertRaises(ApiError):
            reg.call("update.apps_automatisch", {"an": "ja"})
        self.assertEqual(reg.call("update.verlauf")["ergebnis"],
                         {"verlauf": [], "kanal": "stabil", "apps": Apu().stand()})
        self.assertEqual(reg.call("update.pruefen", {"hintergrund": "ja"})["ergebnis"], {"gestartet": True})
        self.assertEqual(aufrufe, ["alle", True, False, "pruefen"])
        ohne = commands.build(self.core, None, None)
        for name, args in (("update.apps_installieren", {}), ("update.apps_automatisch", {"an": "an"})):
            with self.assertRaises(ApiError) as cm:
                ohne.call(name, args)
            self.assertEqual((cm.exception.status, cm.exception.code), (501, "not_available"), name)

    def test_rollen(self):
        for name in ("update.apps_installieren", "update.apps_automatisch", "store.oeffnen"):
            self.assertIn(name, server.EINSTELLUNGEN_BEFEHLE)
        self.assertIn("update.apps_installieren", server.INBOX_BEFEHLE)
        self.assertNotIn("update.apps_installieren", server.STORE_BEFEHLE)

    def test_name_mit_unterstrich(self):
        self.assertTrue(commands.NAME_RE.match("update.apps_installieren"))
        for falsch in ("update.apps_", "update._apps", "update.apps__x", "Update.apps", "update.apps-x",
                       "update_x.apps", "update..apps", "update"):
            self.assertIsNone(commands.NAME_RE.match(falsch), falsch)
