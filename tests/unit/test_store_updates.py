"""App-Store A6: Updates – Prüfung (eine API-Abfrage je App, zwischengespeichert), Versionsvergleich (nie älter),
Angebot und Installieren, Zurück, täglicher Wächter mit store.json, Befehl store.updates und Rolle store."""
import json
import os
import socket
import stat
import threading
import time
import unittest
from unittest import mock

from onehumanity_os import apppaket as P
from onehumanity_os import commands
from onehumanity_os import github as G
from onehumanity_os import store as S
from onehumanity_os.core import ApiError
from onehumanity_os.server import Api
from tests.unit.test_core import Base
from tests.unit.test_store import StoreTest, repo_json

REPO, KENNUNG = "max/rechner", "max-rechner"
LATEST = "/api/repos/%s/releases/latest"


class TestVersion(unittest.TestCase):
    def test_neuer(self):
        for a, b, erwartet in (("1.10.0", "1.9.0", True), ("1.9.0", "1.10.0", False), ("1.0.0", "1.0.0", False),
                               ("1.0.1", "1.0.0", True), ("2.0.0", "10.0.0", False), ("1.0.0", "1.0.0-beta", True),
                               ("1.0.0-beta", "1.0.0", False), ("1.0.0-rc.10", "1.0.0-rc.9", True),
                               ("1.0.0-beta", "1.0.0-alpha", True), ("1.0.0+build.2", "1.0.0+build.1", False),
                               ("2026.12", "2026.9", True), ("r10", "r9", True), ("1.0.1", "1.0", True),
                               ("1.0.0-Beta", "1.0.0-alpha", True), ("0.9", "1.0", False)):
            self.assertIs(P.neuer(a, b), erwartet, (a, b))

    def test_jede_gueltige_version_vergleichbar(self):
        # Gemischte Teile (Zahl gegen Buchstaben) dürfen nie einen Fehler werfen
        versionen = ["1", "a", "1a", "a1", "1.a", "1-a", "1.0.0-1", "1.0.0-a.1", "1.0.0-1.a", "x.y.z", "1_2", "Z9"]
        for v in versionen:
            self.assertTrue(P._VERSION.fullmatch(v), v)
            for w in versionen:
                P.neuer(v, w)


class UpdateTest(StoreTest):
    def installiert(self, version="1.0.0", repo=REPO, **kw):
        tag, sha = self.veroeffentlichen(repo, version, **kw)
        self.gh.leeren()
        self.store.details(repo)
        self.store.installieren(repo, tag, sha)
        self.gh.leeren()
        return tag, sha

    def abfragen(self, repo=REPO):
        return self.fake.anzahl(LATEST % repo)


class TestPruefen(UpdateTest):
    def test_findet_neueres_release(self):
        self.installiert("1.0.0")
        tag, sha = self.veroeffentlichen(REPO, "1.1.0", paket_manifest={"domains": ["api.example.org", "neu.example"]})
        vorher_api, vorher_raw = self.abfragen(), self.fake.anzahl("/raw/")
        erg = self.store.updates(pruefen=True)
        self.assertEqual(self.abfragen() - vorher_api, 1)                  # eine API-Abfrage je App
        self.assertEqual(self.fake.anzahl("/raw/") - vorher_raw, 1)        # Manifest des neuen Tags (raw)
        self.assertEqual(self.fake.anzahl("/web/"), 1)                      # nichts geladen (nur die Installation)
        self.assertEqual(len(erg["updates"]), 1)
        u = erg["updates"][0]
        self.assertEqual((u["name"], u["repo"], u["titel"], u["installiert"]),
                         (KENNUNG, REPO, "Test-App", {"version": "1.0.0", "tag": "v1.0.0"}))
        self.assertEqual((u["release"]["tag"], u["release"]["paket"]["sha256"], u["installierbar"], u["grund"]),
                         (tag, sha, True, None))
        self.assertEqual(u["manifest"]["domains"], ["api.example.org", "neu.example"])
        self.assertEqual(erg["geprueft"], time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.jetzt[0])))
        self.assertNotIn("limit_warten", erg)
        self.assertNotIn("fehler", erg)
        # Ohne pruefen: nur das Bekannte, keine Abfrage
        self.assertEqual(self.store.updates()["updates"], erg["updates"])
        self.assertEqual(self.abfragen() - vorher_api, 1)

    def test_zwischengespeichert(self):
        self.installiert("1.0.0")
        self.installiert("2.0.0", repo="eva/uhr")
        self.veroeffentlichen(REPO, "1.1.0")
        a, b = self.abfragen(), self.abfragen("eva/uhr")
        self.store.updates(pruefen=True)
        self.store.updates(pruefen=True)                     # 10 Minuten zwischengespeichert: keine neue Abfrage
        self.assertEqual((self.abfragen() - a, self.abfragen("eva/uhr") - b), (1, 1))
        self.jetzt[0] += G.ZWISCHENSPEICHER + 1
        self.assertEqual(len(self.store.updates(pruefen=True)["updates"]), 1)
        self.assertEqual((self.abfragen() - a, self.abfragen("eva/uhr") - b), (2, 2))

    def test_kein_update(self):
        self.installiert("1.0.0")
        raw = self.fake.anzahl("/raw/")
        erg = self.store.updates(pruefen=True)
        self.assertEqual(erg["updates"], [])
        self.assertEqual(self.fake.anzahl("/raw/"), raw)    # gleiches Tag: Manifest gar nicht erst geholt
        self.assertIsNotNone(erg["geprueft"])

    def test_nie_aelter(self):
        self.installiert("1.0.0")
        self.veroeffentlichen(REPO, "1.1.0")
        self.store.updates(pruefen=True)
        u = self.store.updates()["updates"][0]
        self.store.installieren(REPO, u["release"]["tag"], u["release"]["paket"]["sha256"])
        self.veroeffentlichen(REPO, "1.0.5")                 # neuestes Release ist älter als das installierte
        self.gh.leeren()
        raw = self.fake.anzahl("/raw/")
        self.assertEqual(self.store.updates(pruefen=True)["updates"], [])
        self.assertEqual(self.fake.anzahl("/raw/"), raw)
        d = self.store.details(REPO)
        self.assertEqual((d["installiert"]["version"], d["release"]["tag"], d["update"]), ("1.1.0", "v1.0.5", False))
        with self.assertRaises(ApiError) as cm:
            self.store.aktualisieren(KENNUNG)                # zuletzt gezeigt: v1.0.5 – kein Update
        self.assertEqual(cm.exception.code, "up_to_date")

    def test_tag_ohne_version_wird_ignoriert(self):
        self.installiert("1.0.0")
        rel = json.loads(self.fake.antworten[LATEST % REPO][2])
        rel["tag_name"] = "release/1.1.0"                   # keine gültige Version: nicht vergleichbar
        self.fake.json(LATEST % REPO, rel)
        self.assertEqual(self.store.updates(pruefen=True)["updates"], [])

    def test_nicht_installierbar_mit_grund(self):
        self.installiert("1.0.0")
        tag, _sha = self.veroeffentlichen(REPO, "1.1.0")
        del self.fake.antworten["/raw/%s/refs/tags/%s/onehumanity.json" % (REPO, tag)]
        u = self.store.updates(pruefen=True)["updates"][0]
        self.assertEqual((u["release"]["tag"], u["installierbar"], u["manifest"]), (tag, False, None))
        self.assertIn("onehumanity.json", u["grund"])
        with self.assertRaises(ApiError) as cm:
            self.store.aktualisieren(KENNUNG)
        self.assertEqual(cm.exception.code, "up_to_date")   # zuletzt angeboten ist nur die installierte Version

    def test_karte_zeigt_update(self):
        self.installiert("1.0.0")
        d = self.store.details(REPO)
        self.assertEqual((d["installiert"]["tag"], d["update"]), ("v1.0.0", False))
        self.veroeffentlichen(REPO, "1.1.0")
        self.veroeffentlichen("eva/uhr", "1.0.0")
        self.fake.json("/api/search/repositories", {"total_count": 2, "items": [repo_json(REPO), repo_json("eva/uhr")]})
        self.gh.leeren()
        self.assertTrue(self.store.details(REPO)["update"])
        self.assertEqual([(t["repo"], t["update"]) for t in self.store.suchen()["treffer"]],
                         [(REPO, True), ("eva/uhr", False)])                # nicht installiert: kein Update


class TestAngebot(UpdateTest):
    def test_installieren_zurueck_und_wieder_vor(self):
        self.installiert("1.0.0")
        tag, sha = self.veroeffentlichen(REPO, "1.1.0")
        self.store.updates(pruefen=True)
        erg = self.store.installieren(REPO, tag, sha)        # wie die Store-Seite: genau das Gezeigte
        self.assertEqual((erg["version"], erg["vorher"]), ("1.1.0", "1.0.0"))
        self.assertTrue(os.path.isdir(os.path.join(self.state, "apps", KENNUNG, "1.0.0")))   # bleibt für Zurück
        nr = self.store.updates()["nr"]
        self.assertEqual(self.store.updates()["updates"], [])                # sofort aus der Liste
        self.apps.zuruecksetzen(KENNUNG)
        liste = self.store.updates()["updates"]                              # 1.0.0 läuft: 1.1.0 ist wieder neuer
        self.assertEqual([(u["release"]["tag"], u["installiert"]["version"]) for u in liste], [(tag, "1.0.0")])
        self.assertEqual(self.store.updates()["nr"], nr)                     # ohne neue Prüfung
        downloads = self.fake.anzahl("/web/")
        erg = self.store.installieren(REPO, tag, sha)
        self.assertEqual((erg["version"], erg.get("getauscht")), ("1.1.0", True))
        self.assertEqual(self.fake.anzahl("/web/"), downloads)               # nur getauscht

    def test_aktualisieren_nach_pruefung(self):
        self.installiert("1.0.0")
        self.veroeffentlichen(REPO, "1.1.0")
        with self.assertRaises(ApiError) as cm:
            self.store.aktualisieren(KENNUNG)                # noch nichts Neues gezeigt
        self.assertEqual(cm.exception.code, "up_to_date")
        self.store.updates(pruefen=True)
        self.assertEqual(self.store.aktualisieren(KENNUNG)["version"], "1.1.0")

    def test_angebot_laeuft_ab(self):
        self.installiert("1.0.0")
        tag, sha = self.veroeffentlichen(REPO, "1.1.0")
        self.store.updates(pruefen=True)
        self.jetzt[0] += S.ANGEBOT_ZEIT + 1
        with self.assertRaises(ApiError) as cm:
            self.store.installieren(REPO, tag, sha)
        self.assertEqual(cm.exception.code, "not_shown")
        self.store.updates(pruefen=True)                     # neu geprüft: wieder ein Angebot
        self.assertEqual(self.store.installieren(REPO, tag, sha)["version"], "1.1.0")

    def test_entfernte_app_faellt_raus(self):
        self.installiert("1.0.0")
        self.veroeffentlichen(REPO, "1.1.0")
        self.store.updates(pruefen=True)
        self.apps.entfernen(KENNUNG)
        self.assertEqual(self.store.updates()["updates"], [])
        self.store.updates(pruefen=True)
        self.assertEqual(self.store._updates, {})


class TestHakenU7b(UpdateTest):
    """Updater U7b: bei_update (Verlauf), nach_pruefung (Inbox, Automatik) und nur_gleiche_rechte."""

    def setUp(self):
        super().setUp()
        self.updates, self.pruefungen = [], []
        self.store.bei_update = lambda *a: self.updates.append(a)
        self.store.nach_pruefung = lambda: self.pruefungen.append(1)

    def test_bei_update_nur_fuer_updates(self):
        self.installiert("1.0.0")                                           # neu installiert: kein Eintrag
        self.assertEqual(self.updates, [])
        self.veroeffentlichen(REPO, "1.1.0")
        self.store.updates(pruefen=True)
        self.store.aktualisieren(KENNUNG, automatisch=True)
        self.assertEqual(self.updates, [(KENNUNG, "Test-App", "1.0.0", "1.1.0", True)])
        self.apps.zuruecksetzen(KENNUNG)                                    # zurück auf 1.0.0 (kein Eintrag)
        self.assertEqual(len(self.updates), 1)
        self.store.aktualisieren(KENNUNG)                                   # Tausch statt Download: auch ein Update
        self.assertEqual(self.updates[-1], (KENNUNG, "Test-App", "1.0.0", "1.1.0", False))

    def test_fehler_im_haken_laesst_das_update_gelten(self):
        def kaputt(*a):
            raise RuntimeError("Verlauf kaputt")
        self.store.bei_update = kaputt
        self.installiert("1.0.0")
        self.veroeffentlichen(REPO, "1.1.0")
        self.store.updates(pruefen=True)
        with self.assertLogs("onehumanity_os.store", "ERROR"):
            self.assertEqual(self.store.aktualisieren(KENNUNG)["version"], "1.1.0")

    def test_nach_pruefung_nur_wenn_vollstaendig(self):
        self.installiert("1.0.0")
        self.store.updates(pruefen=True)
        self.assertEqual(self.pruefungen, [1])
        self.store.updates()                                                # ohne Prüfung: nichts
        self.assertEqual(self.pruefungen, [1])
        self.gh.leeren()
        self.fake.json(LATEST % REPO, {"message": "API rate limit exceeded"}, 403,
                       {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(self.jetzt[0]) + 300)})
        with mock.patch.object(S.log, "warning"):
            self.assertIn("limit_warten", self.store.updates(pruefen=True))
        self.assertEqual(self.pruefungen, [1])                              # abgebrochen: keine Runde

    def test_nur_gleiche_rechte(self):
        self.installiert("1.0.0")
        for manifest in ({"domains": ["api.example.org", "neu.example"]}, {"domains": []},
                         {"domains": ["api.example.org"], "wasm": True}):
            self.gh.leeren()
            version = "1.%d.0" % (len(self.updates) + 1)
            self.veroeffentlichen(REPO, version, paket_manifest=manifest)
            self.store.updates(pruefen=True)
            with self.assertRaises(ApiError) as cm:
                self.store.aktualisieren(KENNUNG, nur_gleiche_rechte=True)
            self.assertEqual((cm.exception.status, cm.exception.code, cm.exception.message),
                             (409, "new_permissions", S.RECHTE_GRUND), manifest)
            self.assertEqual(self.apps.liste()[0]["version"], "1.0.0")      # nichts installiert
            self.assertEqual(self.store.aktualisieren(KENNUNG)["version"], version)   # einzeln bestätigt: geht
            self.apps.zuruecksetzen(KENNUNG)
            self.updates.append(manifest)
        self.gh.leeren()
        self.veroeffentlichen(REPO, "2.0.0", paket_manifest={"domains": ["api.example.org"], "name": "Neu"})
        self.store.updates(pruefen=True)
        self.assertEqual(self.store.aktualisieren(KENNUNG, nur_gleiche_rechte=True)["version"], "2.0.0")

    def test_nur_gleiche_rechte_beim_tausch(self):
        # 1.0.0 (eine Domain) -> 1.1.0 (zwei Domains, einzeln bestätigt) -> zurück: Der Tausch zu 1.1.0 brächte
        # wieder neue Rechte gegenüber 1.0.0 – zählt also wie ein Update mit neuen Rechten.
        self.installiert("1.0.0")
        self.veroeffentlichen(REPO, "1.1.0", paket_manifest={"domains": ["api.example.org", "neu.example"]})
        self.store.updates(pruefen=True)
        self.store.aktualisieren(KENNUNG)
        self.apps.zuruecksetzen(KENNUNG)
        downloads = self.fake.anzahl("/web/")
        with self.assertRaises(ApiError) as cm:
            self.store.aktualisieren(KENNUNG, nur_gleiche_rechte=True)
        self.assertEqual(cm.exception.code, "new_permissions")
        self.assertEqual((self.apps.liste()[0]["version"], self.fake.anzahl("/web/")), ("1.0.0", downloads))


class TestFehler(UpdateTest):
    def setUp(self):
        super().setUp()
        leise = mock.patch.object(S.log, "warning")
        self.warnung = leise.start()
        self.addCleanup(leise.stop)

    def test_limit_bricht_ab(self):
        self.installiert("1.0.0")
        self.installiert("1.0.0", repo="eva/uhr")               # geprüft wird nach Titel, dann Kennung: eva-uhr zuerst
        self.fake.json(LATEST % "eva/uhr", {"message": "API rate limit exceeded"}, 403,
                       {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(self.jetzt[0]) + 300)})
        a = self.abfragen()
        erg = self.store.updates(pruefen=True)
        self.assertEqual((erg["limit_warten"], erg["geprueft"], erg["updates"]), (300, None, []))
        self.assertEqual(self.abfragen() - a, 0)                # nach dem Limit nichts mehr gefragt
        self.assertEqual(self.store.naechste_pruefung(), 0.0)
        self.assertFalse(os.path.exists(os.path.join(self.state, S.STAND)))

    def test_kein_netz(self):
        self.installiert("1.0.0")
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()                                           # Port frei: Verbindung abgelehnt
        store = S.Store(G.GitHub("http://127.0.0.1:%d" % port), self.apps, self.store.laden_dir,
                        uhr=lambda: self.jetzt[0])
        erg = store.updates(pruefen=True)
        self.assertIn("GitHub nicht erreichbar", erg["fehler"])
        self.assertEqual((erg["updates"], erg["geprueft"]), ([], None))

    def test_fehler_bei_einer_app_haelt_die_anderen_nicht_auf(self):
        self.installiert("1.0.0")
        self.installiert("1.0.0", repo="eva/uhr")
        self.veroeffentlichen(REPO, "1.1.0")
        self.veroeffentlichen("eva/uhr", "1.1.0")
        self.assertEqual(len(self.store.updates(pruefen=True)["updates"]), 2)
        self.gh.leeren()
        self.fake.antworten[LATEST % "eva/uhr"] = (500, {}, b"kaputt")
        erg = self.store.updates(pruefen=True)
        self.assertEqual(sorted(u["repo"] for u in erg["updates"]), ["eva/uhr", REPO])   # Bisheriges bleibt
        self.assertIsNotNone(erg["geprueft"])
        self.assertTrue(self.warnung.called)


class TestTaeglich(UpdateTest):
    def test_faellig(self):
        self.assertEqual(self.store.naechste_pruefung(), 0.0)              # noch nie
        self.store.updates(pruefen=True)
        self.assertEqual(self.store.naechste_pruefung(), S.TAEGLICH)
        self.jetzt[0] += 23 * 3600
        self.assertEqual(self.store.naechste_pruefung(), 3600.0)
        self.jetzt[0] += 3601
        self.assertEqual(self.store.naechste_pruefung(), 0.0)
        self.store.updates(pruefen=True)
        self.jetzt[0] -= 10                                                # Uhr zurückgestellt
        self.assertEqual(self.store.naechste_pruefung(), 0.0)

    def test_waechter_runde(self):
        self.installiert("1.0.0")
        self.veroeffentlichen(REPO, "1.1.0")
        a = self.abfragen()
        with mock.patch.object(S.log, "info"):
            self.assertEqual(self.store._waechter_runde(), S.NOCHMAL)      # fällig: geprüft
        self.assertEqual(self.abfragen() - a, 1)
        self.assertEqual(len(self.store.updates()["updates"]), 1)
        self.jetzt[0] += 2 * 3600
        self.assertEqual(self.store._waechter_runde(), S.NOCHMAL)          # nicht fällig: nur warten
        self.jetzt[0] += 21 * 3600 + 1800
        self.assertEqual(self.store._waechter_runde(), 1800.0)
        self.assertEqual(self.abfragen() - a, 1)
        self.jetzt[0] += 1800
        self.fake.json(LATEST % REPO, {"message": "API rate limit exceeded"}, 403,
                       {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(self.jetzt[0]) + 600)})
        with mock.patch.object(S.log, "warning") as warnung:
            self.assertEqual(self.store._waechter_runde(), S.NOCHMAL)      # Limit: in einer Stunde wieder
        warnung.assert_called_once()
        self.assertEqual(self.store.naechste_pruefung(), 0.0)              # noch fällig
        self.assertEqual(len(self.store.updates()["updates"]), 1)          # Bisheriges bleibt

    def test_waechter_laeuft_nach_fehler_weiter(self):
        runden = []

        def runde():
            runden.append(time.monotonic())
            if len(runden) == 1:
                raise RuntimeError("kaputt")
            self.store._halt.set()
            return 0.01
        with mock.patch.object(S, "START_PAUSE", 0.01), mock.patch.object(S, "NOCHMAL", 0.01), \
                mock.patch.object(self.store, "_waechter_runde", side_effect=runde), \
                mock.patch.object(S.log, "exception") as ausnahme:
            self.store.waechter_starten()
            ende = time.monotonic() + 5
            while len(runden) < 2 and time.monotonic() < ende:
                time.sleep(0.01)
        self.assertEqual(len(runden), 2)
        ausnahme.assert_called_once()
        ende = time.monotonic() + 5                                         # Halt gesetzt: der Wächter endet
        while any(t.name == "store-updates" for t in threading.enumerate()) and time.monotonic() < ende:
            time.sleep(0.01)
        self.assertFalse(any(t.name == "store-updates" for t in threading.enumerate()))


class TestStand(UpdateTest):
    def neu(self):
        return S.Store(self.gh, self.apps, self.store.laden_dir, uhr=lambda: self.jetzt[0], stand_pfad=self.pfad)

    def setUp(self):
        super().setUp()
        self.pfad = os.path.join(self.state, S.STAND)
        self.store = self.neu()

    def test_geschrieben_und_gelesen(self):
        self.assertFalse(os.path.exists(self.pfad))
        self.store.updates(pruefen=True)
        with open(self.pfad, "rb") as f:
            self.assertEqual(json.loads(f.read()), {"version": 1, "updates_geprueft": int(self.jetzt[0])})
        self.assertEqual(stat.S_IMODE(os.stat(self.pfad).st_mode), 0o600)
        self.jetzt[0] += 3600
        self.assertEqual(self.neu().naechste_pruefung(), S.TAEGLICH - 3600)  # Neustart: kein neuer Grund zu prüfen
        self.assertFalse(os.path.exists(self.pfad + ".tmp"))

    def test_ungueltig_wird_ignoriert(self):
        for inhalt in (b"", b"{", b"[]", b"null", b'{"version": 1}', b'{"version": 2, "updates_geprueft": 5}',
                       b'{"version": 1, "updates_geprueft": true}', b'{"version": 1, "updates_geprueft": -1}',
                       b'{"version": 1, "updates_geprueft": 1.5}', b'{"version": 1, "updates_geprueft": "5"}',
                       b'{"version": 1, "updates_geprueft": 5, "x": 1}', b'{"version": 1, "updates_geprueft": NaN}',
                       b'{"version": 1, "updates_geprueft": 99999999999999}', b"\xff\xfe",
                       b'{"version": 1, "updates_geprueft": 5}' + b" " * S.MAX_STAND):
            with open(self.pfad, "wb") as f:
                f.write(inhalt)
            with mock.patch.object(S.log, "warning") as warnung:
                self.assertEqual(self.neu().naechste_pruefung(), 0.0, inhalt[:60])
            warnung.assert_called_once()

    def test_kein_link(self):
        ziel = os.path.join(self.tmp, "anderswo.json")
        with open(ziel, "w") as f:
            json.dump({"version": 1, "updates_geprueft": int(self.jetzt[0])}, f)
        os.symlink(ziel, self.pfad)
        with mock.patch.object(S.log, "warning"):
            self.assertEqual(self.neu().naechste_pruefung(), 0.0)          # einem Link wird nicht gefolgt
        with mock.patch.object(S.log, "error") as fehler, mock.patch.object(S.log, "warning"):
            self.neu().updates(pruefen=True)                               # .tmp ist kein Link: wird ersetzt
        fehler.assert_not_called()
        self.assertFalse(os.path.islink(self.pfad))
        with open(ziel) as f:
            self.assertEqual(json.load(f)["updates_geprueft"], int(self.jetzt[0]))   # Ziel unverändert

    def test_long_poll_meldet_pruefungen(self):
        self.assertEqual(self.store.anfrage_warten(-1, timeout=0)["updates"], 0)
        self.store.updates(pruefen=True)
        self.assertEqual(self.store.anfrage_warten(-1, timeout=0)["updates"], 1)
        self.assertEqual(self.store.updates()["nr"], 1)


class TestLongPoll(UpdateTest):
    """Die Store-Seite schickt mit, was sie kennt (apps, updates). Der Long-Poll kommt zurück, sobald sich das ändert –
    auch bei Änderungen von außen (onectl, Leiste), damit die Liste „Installiert“ nie veraltet."""

    def warten(self, **kw):
        erg = []
        t = threading.Thread(target=lambda: erg.append(self.store.anfrage_warten(0, timeout=5, **kw)), daemon=True)
        t.start()
        time.sleep(0.1)
        self.assertTrue(t.is_alive())                                       # nichts Neues: wartet
        return t, erg

    def test_aenderung_von_aussen_weckt(self):
        self.installiert("1.0.0")
        self.installiert("1.1.0")                                           # vorher 1.0.0
        r = self.store.anfrage_warten(-1, timeout=0)
        t, erg = self.warten(apps=r["apps"], updates=r["updates"])
        start = time.monotonic()
        self.apps.zuruecksetzen(KENNUNG)                                    # nicht über den Store
        t.join(3)
        self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(erg[0], dict(r, apps=r["apps"] + 1))
        # Kennt die Seite einen alten Stand: sofort zurück
        start = time.monotonic()
        self.assertEqual(self.store.anfrage_warten(0, timeout=5, apps=r["apps"])["apps"], r["apps"] + 1)
        self.assertLess(time.monotonic() - start, 1)

    def test_pruefung_weckt(self):
        self.installiert("1.0.0")
        r = self.store.anfrage_warten(-1, timeout=0)
        t, erg = self.warten(apps=r["apps"], updates=r["updates"])
        self.store.updates(pruefen=True)
        t.join(3)
        self.assertEqual(erg[0], dict(r, updates=r["updates"] + 1))

    def test_ohne_stand_nur_neue_anfragen(self):
        r = self.store.anfrage_warten(-1, timeout=0)
        t, erg = self.warten()                                              # wie in A5: ohne apps und updates
        self.installiert("1.0.0")
        self.store.updates(pruefen=True)
        time.sleep(0.2)
        self.assertTrue(t.is_alive())
        self.store.anfrage_zeigen(text="rechner")
        t.join(3)
        self.assertEqual(erg[0]["text"], "rechner")
        self.assertEqual((erg[0]["apps"], erg[0]["updates"]), (r["apps"] + 1, r["updates"] + 1))


class TestBefehl(Base):
    def test_store_updates(self):
        aufrufe = []

        class Laden:
            def updates(self, pruefen=False):
                aufrufe.append(pruefen)
                return {"updates": [], "geprueft": None, "nr": len(aufrufe)}
        api = Api(self.core, None, commands.build(self.core, None, None, store=Laden()))
        self.assertEqual(api.handle("POST", "/api/befehle/store.updates", {}, {}, role="store")[0], 200)
        st, out = api.handle("POST", "/api/befehle/store.updates", {}, {"pruefen": "ja"}, role="store")
        self.assertEqual((st, out["ergebnis"]["nr"]), (200, 2))
        api.handle("POST", "/api/befehle/store.updates", {}, {"pruefen": "nein"}, role="shell")
        self.assertEqual(aufrufe, [False, True, False])
        self.assertEqual(api.handle("POST", "/api/befehle/store.updates", {}, {"pruefen": "1"}, role="store")[0], 400)
        for rolle in ("suche", "dateien", "einstellungen", "notizen", "sperre", "einrichtung", "vorlage", "rechner"):
            self.assertEqual(api.handle("POST", "/api/befehle/store.updates", {}, {}, role=rolle)[0], 403, rolle)
        self.assertEqual(len(aufrufe), 3)
        api = Api(self.core, None, commands.build(self.core, None, None))
        self.assertEqual(api.handle("POST", "/api/befehle/store.updates", {}, {}, role="store")[0], 501)


if __name__ == "__main__":
    unittest.main()
