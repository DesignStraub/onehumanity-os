"""Updater U5: OS-Updates im Daemon (osupdate.py) und die Teile von github.py dafür (Release-Liste, Dateien)."""
import hashlib
import os
import shutil
import stat
import tempfile
import threading
import time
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


def sig_bytes(version, kanal="stabil", kennung="RUQf6LRCGA9i53mlYecO4IzT51TGPpvWucNSCh1CBM0QTaLn73Y7GFO3"):
    """Wie eine .minisig (Format von minisign 0.11+, Inhalt nur zum Schein): der signierte Kommentar in Zeile 3."""
    return ("untrusted comment: signature from minisign secret key\n%s\ntrusted comment: version=%s kanal=%s\n"
            "Yl0dnDHgqGmVPcJ0dbRhOm4gvAwKcmI3VkxCE7OoR3Sg2bJp3m7sRcL6MuU1VpUuLy5KdbNfq3xY0r3nM4bQDA==\n"
            % (kennung, version, kanal)).encode()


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

    def test_verworfene_pakete(self):
        paar = (hashlib.sha256(paket_bytes("1.3.0")).hexdigest(), hashlib.sha256(sig_bytes("1.3.0")).hexdigest())
        a, gruende = O.waehle([release("1.3.0"), release("1.2.5")], "stabil", "1.2.0", verworfen={paar})
        self.assertEqual(a["version"], "1.2.5")
        self.assertIn("v1.3.0: Paket und Signatur wurden schon einmal abgelehnt", gruende[0])
        neu_signiert = release("1.3.0", signatur=sig_bytes("1.3.0", kennung="neu"))  # neue Signatur: zählt neu
        self.assertEqual(O.waehle([neu_signiert], "stabil", "1.2.0", verworfen={paar})[0]["version"], "1.3.0")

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


class VorpruefungSignatur(unittest.TestCase):
    def test_passt(self):
        self.assertIsNone(O.vorpruefung_signatur(sig_bytes("1.2.0"), "1.2.0", "stabil"))
        self.assertIsNone(O.vorpruefung_signatur(sig_bytes("1.2.0"), "1.2.0", "vorschau"))
        self.assertIsNone(O.vorpruefung_signatur(sig_bytes("1.2.0-rc.1", "vorschau"), "1.2.0-rc.1", "vorschau"))

    def test_passt_nicht(self):
        f = O.vorpruefung_signatur
        self.assertIn("nennt Version 1.1.0, das Release Version 1.2.0", f(sig_bytes("1.1.0"), "1.2.0", "stabil"))
        self.assertIn("nennt Version 1.3.0", f(sig_bytes("1.3.0"), "1.2.0", "vorschau"))
        self.assertIn("für den Kanal vorschau signiert", f(sig_bytes("1.2.0", "vorschau"), "1.2.0", "stabil"))
        doppelt = sig_bytes("1.2.0") + b"trusted comment: version=1.2.0 kanal=stabil\n"
        for daten in (b"\xff\xfe", None, b"", b"untrusted comment: trusted comment: version=1.2.0 kanal=stabil\n",
                      doppelt, b"trusted comment: version=01.2.0 kanal=stabil\n",
                      b"trusted comment: version=1.2.0 kanal=beta\n", b"trusted comment: version=1.2.0\n"):
            grund = f(daten, "1.2.0", "vorschau")
            self.assertIsInstance(grund, str, daten)
            self.assertTrue(grund.isprintable(), grund)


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

    def test_stand_ungueltig(self):
        for stand in (None, [], {"aktiv": None}, {"aktiv": "../x"}):
            self.ein.stand = stand
            with self.assertRaises(ApiError) as cm:
                self.osu.pruefen()
            self.assertEqual(cm.exception.code, "bad_service_reply", stand)
        self.assertEqual(self.fake.abfragen, [])



ZEIT = 1765000000.0                     # 2025-12-06T05:46:40Z


def iso(t=ZEIT):
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


class Zustand(unittest.TestCase):
    def gueltig(self):
        return {"kanal": "vorschau", "letzte_pruefung": "2026-12-06T04:00:00Z",
                "ergebnis": {"art": "verschoben", "version": "1.1.0", "meldung": O.AKKU_GRUND},
                "verlauf": [{"art": "geladen", "zeit": "2026-12-06T03:00:00Z", "version": "1.1.0",
                             "changelog": {"version": "1.1.0", "punkte": ["Neu"], "details": "Zeile 1\nZeile 2"}},
                            {"art": "fehler", "zeit": "2026-12-06T04:00:00Z", "code": "github_unreachable",
                             "meldung": "GitHub nicht erreichbar (Zeitlimit)", "mal": 3},
                            {"art": "abgelehnt", "zeit": "2026-12-06T04:30:00Z", "version": "1.2.0",
                             "code": "bad_package", "meldung": "Signatur fehlt"}],
                "verworfen": [{"version": "1.2.0", "sha256": "a" * 64, "signatur": "b" * 64}]}

    def test_leer_und_kein_objekt(self):
        for obj in (None, [], "x", 5):
            self.assertEqual(O.pruefe_zustand(obj), O.leerer_zustand())

    def test_gueltig_bleibt(self):
        self.assertEqual(O.pruefe_zustand(self.gueltig()), self.gueltig())

    def test_ungueltige_teile_fallen_weg(self):
        z = self.gueltig()
        z.update(kanal="beta", letzte_pruefung="gestern", ergebnis={"art": "kaputt"}, mehr="x")
        z["verlauf"] += [{"art": "unbekannt", "zeit": "2026-12-06T05:00:00Z"}, {"art": "fehler"},
                         {"art": "fehler", "zeit": "2026-12-06T05:00:00Z", "meldung": "zwei\nZeilen", "mal": 1,
                          "code": "Böse Code", "version": "../x", "fremd": 1},
                         {"art": "geladen", "zeit": "2026-12-06T05:00:00Z", "version": "1.3.0",
                          "changelog": {"version": "1.4.0", "punkte": ["falsche Version"]}},
                         {"art": "fehler", "zeit": "2026-12-06T05:00:00Z", "mal": True}, "kein Objekt"]
        z["verworfen"] += [{"version": "1.3.0", "sha256": "A" * 64, "signatur": "b" * 64},
                           {"version": "x", "sha256": "b" * 64, "signatur": "b" * 64},
                           {"version": "1.3.0", "sha256": "b" * 64}, None]
        p = O.pruefe_zustand(z)
        self.assertEqual((p["kanal"], p["letzte_pruefung"], p["ergebnis"]), ("stabil", None, None))
        self.assertEqual(p["verlauf"][:3], self.gueltig()["verlauf"])
        self.assertEqual(p["verlauf"][3:], [{"art": "fehler", "zeit": "2026-12-06T05:00:00Z"},
                                            {"art": "geladen", "zeit": "2026-12-06T05:00:00Z", "version": "1.3.0"},
                                            {"art": "fehler", "zeit": "2026-12-06T05:00:00Z"}])
        self.assertEqual(p["verworfen"], self.gueltig()["verworfen"])
        self.assertNotIn("mehr", p)

    def test_grenzen(self):
        z = {"verlauf": [{"art": "fehler", "zeit": "2026-12-06T05:00:00Z", "meldung": "m%d" % i} for i in range(80)],
             "verworfen": [{"version": "1.0.%d" % i, "sha256": "c" * 64, "signatur": "d" * 64} for i in range(30)]}
        p = O.pruefe_zustand(z)
        self.assertEqual((len(p["verlauf"]), p["verlauf"][0]["meldung"]), (O.MAX_VERLAUF, "m30"))
        self.assertEqual((len(p["verworfen"]), p["verworfen"][0]["version"]), (O.MAX_VERWORFEN, "1.0.20"))
        lang = {"verlauf": [{"art": "fehler", "zeit": "2026-12-06T05:00:00Z", "meldung": "x" * (O.MAX_MELDUNG + 1)}]}
        self.assertNotIn("meldung", O.pruefe_zustand(lang)["verlauf"][0])


class AppEintrag(unittest.TestCase):
    """Updater U7b: App-Updates im Verlauf (art "app")."""

    def eintrag(self, **mehr):
        return dict({"art": "app", "zeit": "2026-12-06T05:00:00Z", "name": "max-rechner", "titel": "Rechner",
                     "von": "1.0.0", "nach": "1.1.0-beta", "automatisch": False}, **mehr)

    def test_gueltig(self):
        self.assertEqual(O.pruefe_eintrag(self.eintrag()), self.eintrag())
        self.assertEqual(O.pruefe_eintrag(self.eintrag(fremd=1, version="1.0.0")), self.eintrag())   # fällt weg
        z = O.pruefe_zustand({"verlauf": [self.eintrag(automatisch=True)]})
        self.assertEqual(z["verlauf"], [self.eintrag(automatisch=True)])

    def test_ungueltig_faellt_weg(self):
        for k, v in (("name", "Max"), ("name", None), ("titel", ""), ("titel", "x" * 41), ("titel", "a\nb"),
                     ("titel", " a"), ("von", "1 0"), ("nach", None), ("automatisch", 1), ("zeit", "heute")):
            self.assertIsNone(O.pruefe_eintrag(self.eintrag(**{k: v})), (k, v))
        e = self.eintrag()
        del e["automatisch"]
        self.assertIsNone(O.pruefe_eintrag(e))


class MitZustand(Pruefen):
    """Wie Pruefen, dazu der gespeicherte Zustand (Verlauf, Kanal, letzte Prüfung)."""

    def setUp(self):
        super().setUp()
        self.zdir = tempfile.mkdtemp(prefix="u5z-")
        self.addCleanup(shutil.rmtree, self.zdir, True)
        self.pfad = os.path.join(self.zdir, O.ZUSTAND_DATEI)
        self.jetzt = [ZEIT]
        self.akku = [True]
        self.osu = self.neu()

    def neu(self, profil="user"):
        return O.OsUpdate(self.gh, self.ein, download=self.dl, zustand_pfad=self.pfad, profil=profil,
                          darf_laden=lambda: self.akku[0], uhr=lambda: self.jetzt[0])

    def datei(self):
        import json
        with open(self.pfad, encoding="utf-8") as f:
            return json.load(f)

    def verlauf(self):
        return self.osu.verlauf()["verlauf"]

    def test_app_update_im_verlauf(self):
        self.osu.app_eintragen("max-rechner", "Rechner", "1.0.0", "1.1.0", automatisch=True)
        e = {"art": "app", "zeit": iso(), "name": "max-rechner", "titel": "Rechner", "von": "1.0.0", "nach": "1.1.0",
             "automatisch": True}
        self.assertEqual(self.datei()["verlauf"], [e])
        self.assertEqual(stat.S_IMODE(os.stat(self.pfad).st_mode), 0o600)
        self.assertEqual(self.neu().verlauf()["verlauf"], [e])               # gespeichert, im Verlauf
        with self.assertLogs("onehumanity_os.osupdate", "WARNING"):
            self.osu.app_eintragen("../x", "Rechner", "1.0.0", "1.1.0")      # ungültig: nur ins Log
        self.assertEqual(len(self.datei()["verlauf"]), 1)
        for i in range(O.MAX_VERLAUF + 3):
            self.osu.app_eintragen("max-rechner", "Rechner", "1.0.%d" % i, "1.0.%d" % (i + 1))
        self.assertEqual(len(self.datei()["verlauf"]), O.MAX_VERLAUF)
        self.assertEqual(self.datei()["verlauf"][-1]["nach"], "1.0.%d" % (O.MAX_VERLAUF + 3))

    def test_gespeichert_0600_und_wieder_geladen(self):
        self.veroeffentlichen(release("1.0.0"))
        self.osu.pruefen()
        self.assertEqual(stat.S_IMODE(os.stat(self.pfad).st_mode), 0o600)
        self.assertEqual((self.datei()["letzte_pruefung"], self.datei()["ergebnis"]),
                         (iso(), {"art": "aktuell", "version": "1.0.0"}))
        self.assertEqual(self.datei()["verlauf"], [])                  # "aktuell" kommt nicht in den Verlauf
        v = self.neu().verlauf()
        self.assertEqual((v["letzte_pruefung"], v["ergebnis"], v["kanal"], v["kanaele"]),
                         (iso(), {"art": "aktuell", "version": "1.0.0"}, "stabil", ["stabil"]))

    def test_datei_kaputt_oder_verweis(self):
        for inhalt in (b"{", b"\xff", b'"x"', b"[" * 100000 + b"]" * 100000, b" " * (O.MAX_ZUSTAND + 1)):
            with open(self.pfad, "wb") as f:
                f.write(inhalt)
            with mock.patch.object(O.log, "warning"):
                self.assertEqual(self.neu()._z, O.leerer_zustand(), inhalt[:10])
        ziel = os.path.join(self.zdir, "ziel.json")
        with open(ziel, "w") as f:
            f.write('{"kanal": "vorschau"}')
        os.unlink(self.pfad)
        os.symlink(ziel, self.pfad)
        with mock.patch.object(O.log, "warning"):
            osu = self.neu(profil="dev")
        self.assertEqual(osu.kanal(), "stabil")                       # dem Verweis nicht gefolgt
        osu.kanal_setzen("vorschau")
        self.assertFalse(os.path.islink(self.pfad))                    # ersetzt, nicht hindurch geschrieben
        with open(ziel) as f:
            self.assertEqual(f.read(), '{"kanal": "vorschau"}')

    def test_ordner_statt_datei(self):
        os.mkdir(self.pfad)                                           # der Daemon muss trotzdem starten
        self.veroeffentlichen(release("1.0.0"))
        with mock.patch.object(O.log, "warning"), mock.patch.object(O.log, "error") as fehler:
            osu = self.neu()
            self.assertEqual(osu._z, O.leerer_zustand())
            self.assertEqual(osu.pruefen()["ergebnis"], "aktuell")    # Speichern scheitert nur ins Log
        fehler.assert_called()

    def test_gleicher_fehler_einmal_mit_zaehler(self):
        for _ in range(3):
            with self.assertRaises(ApiError):
                self.osu.pruefen()                                     # kein Repo: 404
            self.jetzt[0] += 6 * 3600
        v = self.verlauf()
        self.assertEqual(len(v), 1)
        self.assertEqual((v[0]["art"], v[0]["code"], v[0]["mal"], v[0]["zeit"]),
                         ("fehler", "not_found", 3, iso(ZEIT + 12 * 3600)))
        self.assertIn("nicht öffentlich", v[0]["meldung"])
        self.fake.antworten[LISTE] = (403, {"X-RateLimit-Remaining": "0", "Retry-After": "60"}, b"{}")
        with self.assertRaises(ApiError):
            self.osu.pruefen()
        self.assertEqual([e["code"] for e in self.verlauf()], ["not_found", "rate_limited"])
        self.assertEqual(self.datei()["ergebnis"]["art"], "fehler")

    def test_geladen_mit_changelog(self):
        self.veroeffentlichen(release("1.1.0"))
        self.ein.installieren = lambda a, t: {"version": "1.1.0",
                                              "changelog": {"version": "1.1.0", "punkte": ["Schneller"]}}
        self.osu.pruefen()
        self.assertEqual(self.verlauf(), [{"art": "geladen", "zeit": iso(), "version": "1.1.0",
                                           "changelog": {"version": "1.1.0", "punkte": ["Schneller"]}}])
        self.assertEqual(self.datei()["ergebnis"], {"art": "wartet", "version": "1.1.0"})

    def test_abgelehnt_und_gemerkt(self):
        self.veroeffentlichen(release("1.1.0"))

        def ablehnen(args, timeout):
            raise ApiError(422, "bad_package", "Signatur fehlt, ist ungültig oder stammt von keinem vertrauten Schlüssel")
        self.ein.installieren = ablehnen
        with self.assertRaises(ApiError):
            self.osu.pruefen()
        v = self.verlauf()
        self.assertEqual([(e["art"], e.get("version"), e["code"]) for e in v], [("abgelehnt", "1.1.0", "bad_package")])
        self.assertEqual(self.datei()["verworfen"], [{"version": "1.1.0",
                                                      "sha256": hashlib.sha256(paket_bytes("1.1.0")).hexdigest(),
                                                      "signatur": hashlib.sha256(sig_bytes("1.1.0")).hexdigest()}])
        geladen = self.downloads()
        erg = self.neu().pruefen()                                     # auch nach einem Neustart des Daemons
        self.assertEqual((erg["ergebnis"], self.downloads()), ("aktuell", geladen))
        self.assertIn("v1.1.0: Paket und Signatur wurden schon einmal abgelehnt", erg["uebergangen"][0])
        neu = release("1.1.0", signatur=sig_bytes("1.1.0", kennung="neu"))  # dasselbe Paket, neue Signatur
        self.fake.json(LISTE, [neu])
        self.fake.antworten["/assets/onehumanity-os-1.1.0.zip.minisig"] = (200, {}, sig_bytes("1.1.0", kennung="neu"))
        self.ein.installieren = lambda a, t: {}
        self.assertEqual(self.osu.pruefen()["ergebnis"], "wartet")
        self.assertEqual(self.downloads(), geladen + 2)

    def test_nicht_moeglich_nicht_gemerkt(self):
        self.veroeffentlichen(release("1.1.0"))

        def nicht_lesbar(args, timeout):            # Fehler der Umgebung, nicht des Pakets: nicht merken
            raise ApiError(409, "not_possible", "onehumanity-os.zip nicht lesbar: der Daemon muss Downloads mit 0644 "
                                                "ablegen")
        self.ein.installieren = nicht_lesbar
        for _ in range(2):
            with self.assertRaises(ApiError):
                self.osu.pruefen()
        self.assertEqual(self.datei()["verworfen"], [])
        self.assertEqual(self.downloads(), 4)
        self.assertEqual([e["art"] for e in self.verlauf()], ["abgelehnt", "abgelehnt"])

    def falsche_signatur(self, signatur):
        """Release 1.1.0, dessen Signatur etwas anderes sagt (digest passt zu den gelieferten Bytes)."""
        self.veroeffentlichen(release("1.1.0", signatur=signatur))
        self.fake.antworten["/assets/onehumanity-os-1.1.0.zip.minisig"] = (200, {}, signatur)

    def test_altes_paket_unter_neuem_tag(self):
        self.falsche_signatur(sig_bytes("0.9.0"))
        with self.assertRaises(ApiError) as f:
            self.osu.pruefen()
        self.assertEqual((f.exception.status, f.exception.code), (422, "bad_package"))
        self.assertIn("Die Signatur nennt Version 0.9.0, das Release Version 1.1.0", f.exception.message)
        self.assertEqual((self.downloads(), self.ein.befehle()), (1, ["update.stand"]))  # nur die Signatur geladen
        self.assertEqual(os.listdir(self.dl), [])
        self.assertEqual([(e["art"], e.get("version")) for e in self.verlauf()], [("abgelehnt", "1.1.0")])
        self.osu.kanal_setzen("stabil")                                # derselbe Kanal: Merkliste bleibt
        erg = self.osu.pruefen()                                       # gemerkt: nichts mehr geladen
        self.assertEqual((erg["ergebnis"], self.downloads()), ("aktuell", 1))

    def test_vorschau_als_stabil_veroeffentlicht(self):
        self.osu = self.neu(profil="dev")
        self.falsche_signatur(sig_bytes("1.1.0", kanal="vorschau"))
        with self.assertRaises(ApiError) as f:
            self.osu.pruefen()
        self.assertIn("für den Kanal vorschau signiert, eingestellt ist stabil", f.exception.message)
        self.assertEqual((self.downloads(), self.ein.befehle()), (1, ["update.stand"]))
        self.assertEqual(len(self.datei()["verworfen"]), 1)
        self.osu.kanal_setzen("vorschau")                              # anderer Kanal: zählt neu
        self.assertEqual(self.datei()["verworfen"], [])
        self.assertEqual(self.osu.pruefen()["ergebnis"], "wartet")
        self.assertEqual((self.downloads(), self.ein.aufrufe[-1][:2]),
                         (3, ("update.installieren", {"kanal": "vorschau"})))

    def fertig(self):
        for _ in range(200):
            if not self.osu.verlauf()["prueft"]:
                return True
            time.sleep(0.025)
        return False

    def test_im_hintergrund(self):
        self.veroeffentlichen(release("1.1.0"))
        drin, weiter = threading.Event(), threading.Event()
        echt = self.ein.installieren

        def langsam(args, timeout):
            drin.set()
            weiter.wait(5)
            return echt(args, timeout)
        self.ein.installieren = langsam
        self.assertEqual(self.osu.pruefen_starten(), {"gestartet": True, "kanal": "stabil"})
        self.assertTrue(drin.wait(5))
        self.assertTrue(self.osu.verlauf()["prueft"])
        for f in (self.osu.pruefen_starten, self.osu.pruefen):          # eine Prüfung zur Zeit
            with self.assertRaises(ApiError) as cm:
                f()
            self.assertEqual(cm.exception.code, "busy")
        weiter.set()
        self.assertTrue(self.fertig())
        v = self.osu.verlauf()
        self.assertEqual((v["ergebnis"]["art"], v["ergebnis"]["version"], [e["art"] for e in v["verlauf"]]),
                         ("wartet", "1.1.0", ["geladen"]))

    def test_im_hintergrund_fehler(self):
        with mock.patch.object(O.log, "warning") as warnung:
            self.osu.pruefen_starten()                                 # kein Release: 404
            self.assertTrue(self.fertig())
        warnung.assert_called()
        self.assertEqual(self.osu.verlauf()["ergebnis"]["art"], "fehler")
        with mock.patch.object(self.osu, "_pruefen", side_effect=RuntimeError("kaputt")), \
                mock.patch.object(O.log, "exception") as ausnahme:
            self.osu.pruefen_starten()
            self.assertTrue(self.fertig())
        ausnahme.assert_called_once()
        self.assertEqual((self.verlauf()[-1]["code"], self.verlauf()[-1]["meldung"]), ("failed", "Interner Fehler "
                                                                                       "(RuntimeError)"))

    def test_verlauf_mit_dem_dienst(self):
        self.ein.stand["verlauf"] = [{"art": "wechsel", "von": "0.9.0", "nach": "1.0.0", "zeit": "2025-12-06T01:00:00Z"},
                                     {"art": "ruecksprung", "von": "1.0.1", "nach": "1.0.0",
                                      "zeit": "2025-12-06T09:00:00Z"}]
        with self.assertRaises(ApiError):
            self.osu.pruefen()                                         # Fehler um 05:46:40
        v = self.osu.verlauf()
        self.assertEqual([e["art"] for e in v["verlauf"]], ["wechsel", "fehler", "ruecksprung"])
        self.assertEqual((v["aktiv"], v["dienst_fehler"], v["ergebnis"]["art"]), ("1.0.0", None, "fehler"))

    def test_verlauf_ohne_dienst(self):
        with self.assertRaises(ApiError):
            self.osu.pruefen()
        alt = self.ein.dienst

        def kaputt(befehl, args=None, timeout=None):
            raise ApiError(503, "service_unavailable", "Einstellungs-Dienst nicht erreichbar")
        self.ein.dienst = kaputt
        v = self.osu.verlauf()
        self.ein.dienst = alt
        self.assertEqual((v["dienst_fehler"], [e["art"] for e in v["verlauf"]]),
                         ("Einstellungs-Dienst nicht erreichbar", ["fehler"]))
        self.assertNotIn("aktiv", v)

    def test_akku(self):
        self.veroeffentlichen(release("1.1.0"))
        self.akku[0] = False
        erg = self.osu.pruefen()
        self.assertEqual((erg["ergebnis"], erg["version"], erg["grund"], self.downloads()),
                         ("verschoben", "1.1.0", O.AKKU_GRUND, 0))
        self.assertEqual(self.datei()["ergebnis"], {"art": "verschoben", "version": "1.1.0", "meldung": O.AKKU_GRUND})
        self.assertEqual(self.verlauf(), [])
        self.akku[0] = True
        self.assertEqual(self.osu.pruefen()["ergebnis"], "wartet")

    def test_akku_nicht_lesbar(self):
        self.veroeffentlichen(release("1.1.0"))

        def kaputt():
            raise KeyError("akku")
        osu = O.OsUpdate(self.gh, self.ein, download=self.dl, darf_laden=kaputt)
        with mock.patch.object(O.log, "warning"):
            self.assertEqual(osu.pruefen()["ergebnis"], "wartet")      # im Zweifel laden, wie apt

    def test_kanal_profil_user(self):
        self.assertEqual(self.osu.kanaele(), ["stabil"])
        with self.assertRaises(ApiError) as cm:
            self.osu.kanal_setzen("vorschau")
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_possible"))
        with self.assertRaises(ApiError) as cm:
            self.osu.kanal_setzen("beta")
        self.assertEqual(cm.exception.code, "bad_params")
        dev = self.neu(profil="dev")
        dev.kanal_setzen("vorschau")
        self.assertEqual(self.neu(profil="user").kanal(), "stabil")   # gespeichert, gilt aber nur in dev
        self.assertEqual(self.neu(profil="dev").kanal(), "vorschau")

    def test_kanal_vorschau_im_profil_dev(self):
        self.veroeffentlichen(release("1.1.0-rc.1", prerelease=True))
        osu = self.neu(profil="dev")
        self.assertEqual(osu.pruefen()["ergebnis"], "aktuell")
        self.assertEqual(osu.kanal_setzen("vorschau"), {"kanal": "vorschau"})
        erg = osu.pruefen()
        self.assertEqual((erg["ergebnis"], erg["version"], erg["kanal"]), ("wartet", "1.1.0-rc.1", "vorschau"))
        self.assertEqual(self.ein.aufrufe[-1][:2], ("update.installieren", {"kanal": "vorschau"}))
        self.assertEqual(self.datei()["kanal"], "vorschau")


class Zeitplan(unittest.TestCase):
    def test_naechste_runde(self):
        self.assertEqual(O.naechste_runde("rate_limited", 120), 120)
        self.assertEqual(O.naechste_runde("rate_limited", 10), O.MIN_WARTEN)
        self.assertEqual(O.naechste_runde("rate_limited", 10 ** 9), O.TAKT)
        for code, warten in (("rate_limited", None), ("rate_limited", True), ("rate_limited", "60"),
                             ("rate_limited", 0), ("github_unreachable", 120), ("busy", None)):
            self.assertEqual(O.naechste_runde(code, warten), O.TAKT, (code, warten))
        self.assertEqual((O.START_PAUSE, O.TAKT, O.NACH_VERSCHOBEN), (300, 6 * 3600, 1800))

    def test_runde(self):
        osu = O.OsUpdate(None, None)
        with mock.patch.object(osu, "pruefen", return_value={"ergebnis": "aktuell", "version": "1.0.0"}):
            self.assertEqual(osu.runde(), O.TAKT)
        with mock.patch.object(osu, "pruefen", return_value={"ergebnis": "verschoben", "version": "1.1.0"}):
            self.assertEqual(osu.runde(), O.NACH_VERSCHOBEN)     # Akku: bald wieder schauen, nicht erst in 6 h
        with mock.patch.object(osu, "pruefen", side_effect=ApiError(429, "rate_limited", "Limit", {"warten": 300})), \
                mock.patch.object(O.log, "warning"):
            self.assertEqual(osu.runde(), 300)
        with mock.patch.object(osu, "pruefen", side_effect=RuntimeError("kaputt")), \
                mock.patch.object(O.log, "exception") as ausnahme:
            self.assertEqual(osu.runde(), O.TAKT)
        ausnahme.assert_called_once()

    def test_waechter(self):
        osu = O.OsUpdate(None, None)
        runden = []
        fertig = threading.Event()

        def runde():
            runden.append(1)
            fertig.set()
            return O.TAKT
        with mock.patch.object(osu, "runde", side_effect=runde):
            osu.waechter_starten(start_pause=0.01)
            self.assertTrue(fertig.wait(5))
            osu.anhalten()
        self.assertEqual(runden, [1])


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

    def test_kanal_und_verlauf_befehle(self):
        class Osu:
            def kanal_setzen(self, kanal):
                return {"kanal": kanal}

            def verlauf(self):
                return {"verlauf": [], "kanal": "stabil"}

            def pruefen(self):
                return {"ergebnis": "aktuell"}

            def pruefen_starten(self):
                return {"gestartet": True}
        reg = commands.build(self.core, None, None, osupdate=Osu())
        self.assertEqual(reg.call("update.pruefen")["ergebnis"], {"ergebnis": "aktuell"})
        self.assertEqual(reg.call("update.pruefen", {"hintergrund": "nein"})["ergebnis"], {"ergebnis": "aktuell"})
        self.assertEqual(reg.call("update.pruefen", {"hintergrund": "ja"})["ergebnis"], {"gestartet": True})
        self.assertEqual(reg.call("update.kanal", {"kanal": "vorschau"})["ergebnis"], {"kanal": "vorschau"})
        with self.assertRaises(ApiError) as cm:
            reg.call("update.kanal", {"kanal": "beta"})
        self.assertEqual(cm.exception.code, "bad_params")
        self.assertEqual(reg.call("update.verlauf")["ergebnis"], {"verlauf": [], "kanal": "stabil"})
        self.assertIn("update.kanal", server.EINSTELLUNGEN_BEFEHLE)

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
