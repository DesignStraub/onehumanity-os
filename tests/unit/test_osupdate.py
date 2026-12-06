"""Updater U5: OS-Updates im Daemon (osupdate.py) und die Teile von github.py dafür (Release-Liste, Dateien)."""
import hashlib
import os
import shutil
import stat
import tempfile
import threading
import unittest
from unittest import mock

from onehumanity_os import commands
from onehumanity_os import einstellungen as E
from onehumanity_os import einstellungen_dienst as D
from onehumanity_os import github as G
from onehumanity_os import ospaket
from onehumanity_os import osupdate as O
from onehumanity_os import server
from onehumanity_os.core import ApiError
from tests.unit.test_core import Base
from tests.unit.test_store import FakeGitHub

LISTE = "/api/repos/DesignStraub/onehumanity-os/releases"
WEB = "/web/DesignStraub/onehumanity-os/releases/download/"
HIER = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(os.path.dirname(HIER))


def paket_bytes(version):
    return ("PK paket %s" % version).encode() * 50


def sig_bytes(version):
    return ("untrusted comment: test\nRW... version=%s\n" % version).encode()


def asset(name, daten, **mehr):
    return dict({"name": name, "size": len(daten), "state": "uploaded",
                 "digest": "sha256:" + hashlib.sha256(daten).hexdigest()}, **mehr)


def release(version, prerelease=False, draft=False, paket=None, signatur=None, assets=None, **mehr):
    name = ospaket.paket_name(version)
    if assets is None:
        assets = [asset(name, paket if paket is not None else paket_bytes(version)),
                  asset(name + ".minisig", signatur if signatur is not None else sig_bytes(version))]
    return dict({"tag_name": "v" + version, "name": "Version " + version, "draft": draft, "prerelease": prerelease,
                 "published_at": "2026-12-06T03:00:00Z", "assets": assets}, **mehr)


class PruefeRelease(unittest.TestCase):
    def test_gueltig(self):
        a, grund = O.pruefe_release(release("1.2.3"), "stabil")
        self.assertIsNone(grund)
        self.assertEqual((a["version"], a["tag"], a["vorschau"], a["veroeffentlicht"]),
                         ("1.2.3", "v1.2.3", False, "2026-12-06T03:00:00Z"))
        self.assertEqual(a["paket"], {"name": "onehumanity-os-1.2.3.zip", "groesse": len(paket_bytes("1.2.3")),
                                      "sha256": hashlib.sha256(paket_bytes("1.2.3")).hexdigest()})
        self.assertEqual(a["signatur"]["name"], "onehumanity-os-1.2.3.zip.minisig")
        self.assertIsNone(O.pruefe_release(release("1.2.3", published_at="gestern"), "stabil")[0]["veroeffentlicht"])

    def test_weitere_dateien_stoeren_nicht(self):
        r = release("1.2.3")
        r["assets"].insert(0, asset("notizen.txt", b"abc"))
        self.assertIsNotNone(O.pruefe_release(r, "stabil")[0])

    def test_vorabversion_nur_im_kanal_vorschau(self):
        r = release("1.3.0-rc.1", prerelease=True)
        a, grund = O.pruefe_release(r, "stabil")
        self.assertIsNone(a)
        self.assertIn("Vorabversion", grund)
        a, _ = O.pruefe_release(r, "vorschau")
        self.assertEqual((a["version"], a["vorschau"]), ("1.3.0-rc.1", True))
        self.assertIsNotNone(O.pruefe_release(release("1.3.0"), "vorschau")[0])     # stabile zählen dort auch

    def test_entwurf_und_fehlende_angaben(self):
        for r, teil in ((release("1.2.3", draft=True), "Entwurf"), (dict(release("1.2.3"), draft=None), "Entwurf"),
                        (dict(release("1.2.3"), prerelease="false"), "prerelease"),
                        (dict(release("1.2.3"), assets={}), "Liste"),
                        (dict(release("1.2.3"), assets=[{}] * (O.MAX_ASSETS + 1)), "Liste")):
            a, grund = O.pruefe_release(r, "vorschau")
            self.assertIsNone(a, r)
            self.assertIn(teil, grund)
        self.assertEqual(O.pruefe_release(["v1.2.3"], "stabil"), (None, "Release ist kein Objekt"))
        self.assertIsNone(O.pruefe_release({k: v for k, v in release("1.2.3").items() if k != "draft"}, "stabil")[0])

    def test_tag(self):
        for tag in ("1.2.3", "V1.2.3", "v1.02.3", "v1.2", "v1.2.3-01", "v1.2.3\n", "v", 5, None, "v1.2.3 "):
            a, grund = O.pruefe_release(dict(release("1.2.3"), tag_name=tag), "stabil")
            self.assertIsNone(a, tag)
            self.assertIn("ist nicht v<Version>", grund)

    def test_tag_nur_als_text_in_der_meldung(self):
        _a, grund = O.pruefe_release(dict(release("1.2.3"), tag_name="\x1b[31m‮böse" + "x" * 100), "stabil")
        self.assertNotIn("\x1b", grund)
        self.assertNotIn("‮", grund)
        self.assertIn("\\x1b", grund)
        self.assertLess(len(grund), 120)

    def test_dateien(self):
        name = "onehumanity-os-1.2.3.zip"
        gut_p, gut_s = asset(name, paket_bytes("1.2.3")), asset(name + ".minisig", sig_bytes("1.2.3"))
        faelle = [
            ([gut_p], "minisig fehlt"),
            ([gut_s], "zip fehlt"),
            ([gut_p, gut_p, gut_s], "zip fehlt"),
            ([dict(gut_p, state="new"), gut_s], "nicht fertig hochgeladen"),
            ([dict(gut_p, size=0), gut_s], "Größe"),
            ([dict(gut_p, size=-1), gut_s], "Größe"),
            ([dict(gut_p, size=True), gut_s], "Größe"),
            ([dict(gut_p, size="5"), gut_s], "Größe"),
            ([dict(gut_p, size=ospaket.MAX_PAKET + 1), gut_s], "Größe"),
            ([gut_p, dict(gut_s, size=O.MAX_SIGNATUR + 1)], "Größe"),
            ([{k: v for k, v in gut_p.items() if k != "digest"}, gut_s], "SHA-256"),
            ([dict(gut_p, digest="md5:" + "a" * 32), gut_s], "SHA-256"),
            ([dict(gut_p, digest="sha256:" + "a" * 63), gut_s], "SHA-256"),
            ([gut_p, dict(gut_s, digest=None)], "SHA-256"),
            ([dict(gut_p, name="onehumanity-os-1.2.4.zip"), gut_s], "zip fehlt"),
            (["onehumanity-os-1.2.3.zip", gut_s], "zip fehlt"),
        ]
        for assets, teil in faelle:
            a, grund = O.pruefe_release(release("1.2.3", assets=assets), "stabil")
            self.assertIsNone(a, assets)
            self.assertIn(teil, grund, assets)
        self.assertEqual(O.pruefe_release(release("1.2.3", assets=[dict(gut_p, size=ospaket.MAX_PAKET), gut_s]),
                                          "stabil")[0]["paket"]["groesse"], ospaket.MAX_PAKET)


class Waehle(unittest.TestCase):
    def test_hoechste_neuere_version(self):
        a, gruende = O.waehle([release("1.2.0"), release("1.3.0"), release("1.1.0"), release("1.2.10")],
                              "stabil", "1.2.0")
        self.assertEqual((a["version"], gruende), ("1.3.0", []))

    def test_nichts_neueres(self):
        self.assertEqual(O.waehle([release("1.2.0"), release("1.1.0")], "stabil", "1.2.0"), (None, []))
        self.assertEqual(O.waehle([], "stabil", "1.2.0"), (None, []))
        self.assertEqual(O.waehle({"message": "x"}, "stabil", "1.2.0"), (None, ["Antwort von GitHub ist keine Liste"]))

    def test_abgelehnte_version_uebergangen(self):
        a, gruende = O.waehle([release("1.4.0"), release("1.3.0")], "stabil", "1.2.0", abgelehnt=["1.4.0"])
        self.assertEqual(a["version"], "1.3.0")
        self.assertEqual(len(gruende), 1)
        self.assertIn("v1.4.0 wurde schon einmal verlassen", gruende[0])

    def test_ungueltige_releases_mit_grund(self):
        a, gruende = O.waehle([release("2.0.0", draft=True), dict(release("1.9.0"), tag_name="neu"), release("1.3.0")],
                              "stabil", "1.2.0")
        self.assertEqual(a["version"], "1.3.0")
        self.assertEqual(len(gruende), 2)

    def test_kanal(self):
        liste = [release("1.3.0-rc.1", prerelease=True), release("1.2.5")]
        self.assertEqual(O.waehle(liste, "vorschau", "1.2.0")[0]["version"], "1.3.0-rc.1")
        self.assertEqual(O.waehle(liste, "stabil", "1.2.0")[0]["version"], "1.2.5")
        self.assertEqual(O.waehle([release("1.3.0-rc.1", prerelease=True)], "vorschau", "1.3.0-dev.2")[0]["version"],
                         "1.3.0-rc.1")

    def test_nur_die_ersten(self):
        liste = [release("1.0.%d" % i) for i in range(1, O.ANZAHL + 1)] + [release("9.0.0")]
        self.assertEqual(O.waehle(liste, "stabil", "1.0.0")[0]["version"], "1.0.%d" % O.ANZAHL)


class GitHubReleases(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub()
        self.addCleanup(self.fake.stop)
        self.gh = G.GitHub(self.fake.basis)

    def test_liste_und_zwischenspeicher(self):
        self.fake.json("/api/repos/o/r/releases", [release("1.0.0")])
        self.assertEqual(self.gh.releases("o", "r", 7)[0]["tag_name"], "v1.0.0")
        self.assertEqual(self.fake.abfragen, ["/api/repos/o/r/releases?per_page=7"])
        self.gh.releases("o", "r", 7)
        self.assertEqual(self.fake.anzahl("/api/repos/o/r/releases"), 1)          # aus dem Zwischenspeicher
        self.gh.releases("o", "r", 7, frisch=True)
        self.assertEqual(self.fake.anzahl("/api/repos/o/r/releases"), 2)
        self.assertIsNone(self.gh.releases("o", "fehlt"))                          # 404

    def test_datei_laden(self):
        daten = b"\x00datei" * 1000
        self.fake.antworten["/web/o/r/releases/download/v1.0.0/a%20b.zip"] = (302, {"Location": "/assets/x"}, b"")
        self.fake.antworten["/assets/x"] = (200, {}, daten)
        with tempfile.TemporaryFile() as f:
            sha = self.gh.datei_laden("o", "r", "v1.0.0", "a b.zip", f, len(daten))
            f.seek(0)
            self.assertEqual(f.read(), daten)
        self.assertEqual(sha, hashlib.sha256(daten).hexdigest())
        with tempfile.TemporaryFile() as f, self.assertRaises(ApiError) as cm:
            self.gh.datei_laden("o", "r", "v1.0.0", "a b.zip", f, len(daten) - 1)
        self.assertEqual(cm.exception.code, "github_too_large")
        with tempfile.TemporaryFile() as f, self.assertRaises(ApiError) as cm:
            self.gh.datei_laden("o", "r", "v1.0.0", "fehlt.zip", f, 100)
        self.assertEqual((cm.exception.status, cm.exception.message),
                         (404, "fehlt.zip nicht gefunden (Release gelöscht?)"))

    def test_paket_laden_wie_vorher(self):
        self.assertEqual(self.gh.paket_url("o", "r", "v1"), self.fake.basis + "/web/o/r/releases/download/v1/"
                                                                               "onehumanity-app.zip")
        with tempfile.TemporaryFile() as f, self.assertRaises(ApiError) as cm:
            self.gh.paket_laden("o", "r", "v1", f, 100)
        self.assertEqual(cm.exception.message, "Paket nicht gefunden (Release gelöscht?)")


class FakeEinstellungen:
    """Statt des Einstellungs-Dienstes: update.stand aus self.stand, update.installieren über self.installieren."""

    def __init__(self, stand):
        self.stand = stand
        self.aufrufe = []
        self.installieren = lambda args, timeout: {"version": "?", "changelog": {"punkte": ["neu"]}}

    def dienst(self, befehl, args=None, timeout=None):
        self.aufrufe.append((befehl, args, timeout))
        if befehl == "update.stand":
            return self.stand
        if befehl == "update.installieren":
            return self.installieren(args, timeout)
        raise AssertionError(befehl)

    def befehle(self):
        return [a[0] for a in self.aufrufe]


class Pruefen(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub()
        self.addCleanup(self.fake.stop)
        self.gh = G.GitHub(self.fake.basis)
        self.dl = tempfile.mkdtemp(prefix="u5-")
        self.addCleanup(shutil.rmtree, self.dl, True)
        self.ein = FakeEinstellungen({"aktiv": "1.0.0", "vorherige": None, "wartend": None, "abgelehnt": []})
        self.osu = O.OsUpdate(self.gh, self.ein, download=self.dl)
        leise = mock.patch.object(G.log, "warning")
        leise.start()
        self.addCleanup(leise.stop)

    def veroeffentlichen(self, *releases):
        self.fake.json(LISTE, list(releases))
        for r in releases:
            for a in r["assets"]:
                v = r["tag_name"][1:]
                daten = paket_bytes(v) if a["name"].endswith(".zip") else sig_bytes(v)
                self.fake.antworten[WEB + r["tag_name"] + "/" + a["name"]] = (302, {"Location": "/assets/" + a["name"]},
                                                                             b"")
                self.fake.antworten["/assets/" + a["name"]] = (200, {}, daten)

    def downloads(self):
        return self.fake.anzahl("/web/")

    def test_aktuell(self):
        self.veroeffentlichen(release("1.0.0"), release("0.9.0"))
        erg = self.osu.pruefen()
        self.assertEqual((erg["ergebnis"], erg["version"], erg["neu"], erg["aktiv"], erg["kanal"]),
                         ("aktuell", "1.0.0", False, "1.0.0", "stabil"))
        self.assertEqual((self.downloads(), self.ein.befehle()), (0, ["update.stand"]))
        self.assertEqual(self.fake.abfragen, ["/api/repos/DesignStraub/onehumanity-os/releases?per_page=%d" % O.ANZAHL])

    def test_neue_version_laden_und_pruefen_lassen(self):
        self.veroeffentlichen(release("1.1.0"), release("1.0.0"))
        gesehen = {}

        def installieren(args, timeout):
            gesehen["args"], gesehen["timeout"] = args, timeout
            for name in (O.PAKET_DATEI, O.SIGNATUR_DATEI):
                p = os.path.join(self.dl, name)
                with open(p, "rb") as f:
                    gesehen[name] = (f.read(), stat.S_IMODE(os.lstat(p).st_mode), stat.S_ISREG(os.lstat(p).st_mode))
            gesehen["ordner"] = sorted(os.listdir(self.dl))
            return {"version": "1.1.0", "kanal": "stabil", "changelog": {"version": "1.1.0", "punkte": ["Neu"]}}
        self.ein.installieren = installieren
        erg = self.osu.pruefen()
        self.assertEqual((erg["ergebnis"], erg["version"], erg["neu"]), ("wartet", "1.1.0", True))
        self.assertEqual(erg["changelog"], {"version": "1.1.0", "punkte": ["Neu"]})
        self.assertEqual((gesehen["args"], gesehen["timeout"]), ({"kanal": "stabil"}, O.ZEIT_DIENST))
        self.assertEqual(gesehen[O.PAKET_DATEI], (paket_bytes("1.1.0"), 0o644, True))
        self.assertEqual(gesehen[O.SIGNATUR_DATEI], (sig_bytes("1.1.0"), 0o644, True))
        self.assertEqual(gesehen["ordner"], sorted([O.PAKET_DATEI, O.SIGNATUR_DATEI]))
        self.assertEqual(os.listdir(self.dl), [])                     # danach wieder weg
        self.assertEqual(self.downloads(), 2)

    def test_rechte_unabhaengig_von_umask(self):
        self.veroeffentlichen(release("1.1.0"))
        modi = []
        self.ein.installieren = lambda a, t: modi.append(stat.S_IMODE(os.stat(os.path.join(self.dl, O.PAKET_DATEI))
                                                                      .st_mode)) or {}
        alt = os.umask(0o077)                   # wie in den Units (UMask=0077)
        try:
            self.osu.pruefen()
        finally:
            os.umask(alt)
        self.assertEqual(modi, [0o644])

    def test_pruefsumme_falsch(self):
        r = release("1.1.0")
        r["assets"][0]["digest"] = "sha256:" + "ab" * 32
        self.veroeffentlichen(r)
        with self.assertRaises(ApiError) as cm:
            self.osu.pruefen()
        self.assertEqual((cm.exception.status, cm.exception.code), (422, "bad_package"))
        self.assertIn("onehumanity-os-1.1.0.zip: Prüfsumme", cm.exception.message)
        self.assertNotIn("update.installieren", self.ein.befehle())
        self.assertEqual(os.listdir(self.dl), [])

    def test_groesse_falsch(self):
        r = release("1.1.0")
        r["assets"][0]["size"] -= 1             # GitHub nennt weniger, als kommt: Abbruch beim Laden
        self.veroeffentlichen(r)
        with self.assertRaises(ApiError) as cm:
            self.osu.pruefen()
        self.assertEqual(cm.exception.code, "github_too_large")
        self.assertEqual(os.listdir(self.dl), [])

    def test_wartet_schon(self):
        self.ein.stand["wartend"] = "1.1.0"
        self.veroeffentlichen(release("1.1.0"))
        erg = self.osu.pruefen()
        self.assertEqual((erg["ergebnis"], erg["version"], erg["neu"]), ("wartet", "1.1.0", False))
        self.assertEqual(self.downloads(), 0)
        self.ein.stand["wartend"] = "1.2.0"     # neuere wartet schon (etwa von Hand gelegt)
        self.assertEqual(self.osu.pruefen()["version"], "1.2.0")
        self.assertEqual(self.downloads(), 0)

    def test_neuere_als_die_wartende(self):
        self.ein.stand["wartend"] = "1.1.0"
        self.veroeffentlichen(release("1.2.0"), release("1.1.0"))
        erg = self.osu.pruefen()
        self.assertEqual((erg["ergebnis"], erg["version"], erg["neu"]), ("wartet", "1.2.0", True))
        self.assertIn("update.installieren", self.ein.befehle())

    def test_abgelehnt(self):
        self.ein.stand["abgelehnt"] = ["1.1.0"]
        self.veroeffentlichen(release("1.1.0"))
        erg = self.osu.pruefen()
        self.assertEqual((erg["ergebnis"], self.downloads()), ("aktuell", 0))
        self.assertIn("v1.1.0 wurde schon einmal verlassen", erg["uebergangen"][0])

    def test_dienst_lehnt_ab(self):
        self.veroeffentlichen(release("1.1.0"))

        def ablehnen(args, timeout):
            raise ApiError(422, "bad_package", "Signatur fehlt, ist ungültig oder stammt von keinem vertrauten Schlüssel")
        self.ein.installieren = ablehnen
        with self.assertRaises(ApiError) as cm:
            self.osu.pruefen()
        self.assertEqual((cm.exception.code, os.listdir(self.dl)), ("bad_package", []))
        self.assertEqual(self.ein.befehle(), ["update.stand", "update.installieren", "update.stand"])

    def test_antwort_verloren_aber_entpackt(self):
        self.veroeffentlichen(release("1.1.0"))

        def zeitlimit(args, timeout):
            self.ein.stand = dict(self.ein.stand, wartend="1.1.0")      # der Dienst wurde doch fertig
            raise ApiError(503, "service_unavailable", "Einstellungs-Dienst nicht erreichbar")
        self.ein.installieren = zeitlimit
        erg = self.osu.pruefen()
        self.assertEqual((erg["ergebnis"], erg["version"], erg["neu"], erg["changelog"]), ("wartet", "1.1.0", True, None))
        self.assertEqual(os.listdir(self.dl), [])

    def test_wartet_schon_im_dienst_zaehlt(self):
        """Zwischen Stand und Installieren hat jemand dieselbe Version abgelegt: "wartet schon" ist kein Fehler."""
        self.veroeffentlichen(release("1.1.0"))

        def wartet_schon(args, timeout):
            self.ein.stand = dict(self.ein.stand, wartend="1.1.0")
            raise ApiError(409, "not_possible", "Version 1.1.0 wartet schon auf den Neustart")
        self.ein.installieren = wartet_schon
        self.assertEqual(self.osu.pruefen()["ergebnis"], "wartet")

    def test_eine_pruefung_zur_zeit(self):
        self.veroeffentlichen(release("1.1.0"))
        drin, weiter = threading.Event(), threading.Event()

        def langsam(args, timeout):
            drin.set()
            weiter.wait(10)
            return {}
        self.ein.installieren = langsam
        t = threading.Thread(target=self.osu.pruefen)
        t.start()
        self.assertTrue(drin.wait(10))
        with self.assertRaises(ApiError) as cm:
            self.osu.pruefen()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "busy"))
        weiter.set()
        t.join(10)
        self.assertEqual(self.osu.pruefen()["ergebnis"], "wartet")       # danach wieder frei

    def test_reste_vorher_weg(self):
        for n in (".laden-abc", O.PAKET_DATEI, O.SIGNATUR_DATEI, "fremd.txt"):
            with open(os.path.join(self.dl, n), "wb") as f:
                f.write(b"alt")
        self.veroeffentlichen(release("1.1.0"))
        inhalt = []

        def installieren(args, timeout):
            with open(os.path.join(self.dl, O.PAKET_DATEI), "rb") as f:
                inhalt.append(f.read())
            return {}
        self.ein.installieren = installieren
        self.osu.pruefen()
        self.assertEqual(inhalt, [paket_bytes("1.1.0")])
        self.assertEqual(os.listdir(self.dl), ["fremd.txt"])            # nur eigene Dateien

    def test_download_ordner_fehlt(self):
        shutil.rmtree(self.dl)
        self.veroeffentlichen(release("1.1.0"))
        with self.assertRaises(ApiError) as cm:
            self.osu.pruefen()
        self.assertEqual((cm.exception.status, cm.exception.code), (500, "write_failed"))
        self.assertNotIn("update.installieren", self.ein.befehle())

    def test_repo_fehlt(self):
        with self.assertRaises(ApiError) as cm:
            self.osu.pruefen()
        self.assertEqual((cm.exception.status, cm.exception.code), (404, "not_found"))
        self.assertIn("nicht öffentlich", cm.exception.message)

    def test_limit(self):
        self.fake.antworten[LISTE] = (403, {"X-RateLimit-Remaining": "0", "Retry-After": "120"},
                                      b'{"message": "API rate limit exceeded"}')
        with self.assertRaises(ApiError) as cm:
            self.osu.pruefen()
        self.assertEqual((cm.exception.status, cm.exception.code, cm.exception.extra), (429, "rate_limited",
                                                                                         {"warten": 120}))

    def test_immer_frisch(self):
        self.veroeffentlichen(release("1.0.0"))
        self.osu.pruefen()
        self.osu.pruefen()
        self.assertEqual(self.fake.anzahl("/api/"), 2)

    def test_kanal(self):
        with self.assertRaises(ApiError) as cm:
            self.osu.pruefen("beta")
        self.assertEqual(cm.exception.code, "bad_params")
        self.veroeffentlichen(release("1.1.0-rc.1", prerelease=True))
        self.assertEqual(self.osu.pruefen()["ergebnis"], "aktuell")
        erg = self.osu.pruefen("vorschau")
        self.assertEqual((erg["ergebnis"], erg["version"], erg["kanal"]), ("wartet", "1.1.0-rc.1", "vorschau"))
        self.assertEqual(self.ein.aufrufe[-1][:2], ("update.installieren", {"kanal": "vorschau"}))
        osu = O.OsUpdate(self.gh, self.ein, download=self.dl, kanal=lambda: "vorschau")
        self.assertEqual(osu.pruefen()["kanal"], "vorschau")

    def test_stand_ungueltig(self):
        for stand in (None, [], {"aktiv": None}, {"aktiv": "../x"}):
            self.ein.stand = stand
            with self.assertRaises(ApiError) as cm:
                self.osu.pruefen()
            self.assertEqual(cm.exception.code, "bad_service_reply", stand)
        self.assertEqual(self.fake.abfragen, [])


class Anbindung(Base):
    def test_feste_namen_wie_im_dienst(self):
        self.assertEqual((O.DOWNLOAD, O.PAKET_DATEI, O.SIGNATUR_DATEI, O.MAX_SIGNATUR),
                         (D.DOWNLOAD, D.PAKET_DATEI, D.SIGNATUR_DATEI, D.MAX_SIGNATUR))

    def test_befehl(self):
        aufrufe = []

        class Osu:
            def pruefen(self):
                aufrufe.append(1)
                return {"ergebnis": "aktuell"}
        reg = commands.build(self.core, None, None, osupdate=Osu())
        self.assertEqual(reg.call("update.pruefen")["ergebnis"], {"ergebnis": "aktuell"})
        self.assertEqual(aufrufe, [1])
        with self.assertRaises(ApiError) as cm:
            commands.build(self.core, None, None).call("update.pruefen")
        self.assertEqual((cm.exception.status, cm.exception.code), (501, "not_available"))
        self.assertIn("update.pruefen", server.EINSTELLUNGEN_BEFEHLE)

    def test_eigene_wartezeit_fuer_den_dienst(self):
        ein = object.__new__(E.Einstellungen)
        ein.timeout, ein.socket_pfad = 35.0, "/nirgends"
        with mock.patch.object(E.socket, "socket") as sock:
            sock.return_value.recv.side_effect = [b'{"ok": true, "ergebnis": 1}\n']
            self.assertEqual(ein.dienst("update.installieren", {"kanal": "stabil"}, timeout=O.ZEIT_DIENST), 1)
            sock.return_value.settimeout.assert_called_once_with(O.ZEIT_DIENST)
            sock.return_value.recv.side_effect = [b'{"ok": true, "ergebnis": 2}\n']
            sock.return_value.settimeout.reset_mock()
            self.assertEqual(ein.dienst("update.stand"), 2)
            sock.return_value.settimeout.assert_called_once_with(35.0)

    def test_units_duerfen_in_den_download_ordner(self):
        for name in ("onehumanity-os-session.service", "onehumanity-os-headless.service"):
            with open(os.path.join(REPO_DIR, "systemd", name), encoding="utf-8") as f:
                zeilen = f.read().splitlines()
            self.assertIn("ReadWritePaths=-" + O.DOWNLOAD, zeilen, name)
            self.assertIn("UMask=0077", zeilen, name)       # deshalb setzt osupdate die Rechte selbst
        with open(os.path.join(REPO_DIR, "systemd", "onehumanity-os-einstellungen.service"), encoding="utf-8") as f:
            self.assertNotIn(O.DOWNLOAD, f.read())             # der Dienst liest dort nur


if __name__ == "__main__":
    unittest.main()
