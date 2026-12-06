"""Updater U6a: Neustart nötig oder empfohlen (neustart.py), dazu update.verlauf und der Testschalter."""
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from onehumanity_os import neustart as N
from onehumanity_os import osupdate as O

START = 1765000000                                  # btime
TAG = 86400
SICHERHEIT = "lists/deb.debian.org_debian-security_dists_trixie-security_main_binary-arm64_Packages"


def zeit(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def aktualisiert(t, paket, version, alt="0"):
    return "%s upgrade %s %s %s\n" % (zeit(t), paket, alt, version)


class ReineFunktionen(unittest.TestCase):
    def test_startzeit(self):
        self.assertEqual(N.startzeit("cpu  1 2 3\nbtime 1765000000\nprocesses 5\n"), START)
        for text in ("", None, "btime x\n", "btime\n", "cpu 1\n"):
            self.assertIsNone(N.startzeit(text), text)

    def test_seit_dem_start(self):
        log = "".join([
            aktualisiert(START - 60, "alt:arm64", "1.0"),                    # vor dem Start
            "%s install neu:arm64 <none> 1.0\n" % zeit(START + 50),          # neu installiert: kein Neustart nötig
            "%s status installed neu:arm64 1.0\n" % zeit(START + 51),
            aktualisiert(START + 61, "libc6:arm64", "2.41-12+deb13u1", "2.41-12"),
            "%s status installed libc6:arm64 2.41-12+deb13u1\n" % zeit(START + 62),
            aktualisiert(START + 62, "bash:arm64", "5.2.37-2"),
            aktualisiert(START + 99, "bash:arm64", "5.2.37-3", "5.2.37-2"),  # neueste Version, Zeit des ersten
            "kaputt\n", aktualisiert(START + 5, "Gross:arm64", "1"),         # ungültiger Name
            "2026-13-45 99:99:99 upgrade x 0 1\n",                           # ungültige Zeit
            "%s upgrade zsh 0 1 und mehr\n" % zeit(START + 7),               # nicht genau das Format
        ])
        self.assertEqual(N.seit_dem_start(log, START),
                         {"libc6": ("2.41-12+deb13u1", START + 61), "bash": ("5.2.37-3", START + 62)})
        echt = ("2026-12-05 06:53:45 upgrade libssl3t64:arm64 3.5.9-1~deb13u1 3.5.10-1~deb13u1\n"  # aus der VM
                "2026-12-05 06:53:46 status installed libssl3t64:arm64 3.5.10-1~deb13u1\n")
        self.assertEqual(N.seit_dem_start(echt, 0, umrechnen=lambda t: 1),
                         {"libssl3t64": ("3.5.10-1~deb13u1", 1)})
        self.assertEqual(N.seit_dem_start(log, None), {})
        self.assertEqual(N.seit_dem_start(None, START), {})

    def test_sicherheits_versionen(self):
        zeilen = ["Package: libc6", "Version: 2.41-12+deb13u1", "Architecture: arm64", "",
                  "Package: openssl", "Version: 3.5.1-1+deb13u1", "",
                  "Package: bash", "Source: bash", "Version: 5.2.37-3"]
        self.assertEqual(N.sicherheits_versionen(zeilen, {"libc6", "bash"}),
                         {("libc6", "2.41-12+deb13u1"), ("bash", "5.2.37-3")})
        self.assertEqual(N.sicherheits_versionen(["Version: 1", "Package: x"], {"x"}), set())

    def test_testbasis_nur_im_profil_dev(self):
        ok = "/run/onehumanity-os-test/u6"
        with mock.patch.object(N.log, "warning") as warnung:
            self.assertEqual(N.testbasis({N.TESTSCHALTER: ok, "ONEHUMANITY_PROFIL": "dev"}), ok)
            self.assertEqual(warnung.call_count, 1)                    # steht im Journal
            for env in ({}, {N.TESTSCHALTER: ""}, {N.TESTSCHALTER: ok}, {N.TESTSCHALTER: ok, "ONEHUMANITY_PROFIL": "user"},
                        {N.TESTSCHALTER: "run/u6", "ONEHUMANITY_PROFIL": "dev"},
                        {N.TESTSCHALTER: "/run/../etc", "ONEHUMANITY_PROFIL": "dev"},
                        {N.TESTSCHALTER: "/run/u6/", "ONEHUMANITY_PROFIL": "dev"}):
                self.assertIsNone(N.testbasis(env), env)
            self.assertEqual(warnung.call_count, 6)

    def test_bewerten(self):
        pakete = {"libc6": ("2", START + 61), "bash": ("5", START + 99)}
        sicher = {("libc6", "2")}
        self.assertEqual(N.bewerten(False, pakete, sicher, START + 10 * TAG),
                         {"noetig": True, "empfohlen": True, "system": False, "pakete": 2, "sicherheit": 1,
                          "seit": START + 61})
        self.assertFalse(N.bewerten(False, pakete, sicher, START + 61 + 7 * TAG - 1)["empfohlen"])
        self.assertTrue(N.bewerten(False, pakete, sicher, START + 61 + 7 * TAG)["empfohlen"])
        self.assertFalse(N.bewerten(False, pakete, {("libc6", "1")}, START + 10 * TAG)["empfohlen"])  # andere Version
        self.assertEqual(N.bewerten(True, {}, set(), START), {"noetig": True, "empfohlen": False, "system": True,
                                                              "pakete": 0, "sicherheit": 0, "seit": None})
        self.assertFalse(N.bewerten(False, {}, set(), START)["noetig"])


class MitDateien(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="u6-")
        self.addCleanup(shutil.rmtree, self.d, True)
        os.mkdir(os.path.join(self.d, "lists"))
        self.schreibe("stat", "cpu  1 2\nbtime %d\n" % START)
        self.jetzt = [START + 3600]
        self.n = N.Neustart(self.d, uhr=lambda: self.jetzt[0])

    def schreibe(self, name, text, modus="w"):
        with open(os.path.join(self.d, name), modus) as f:
            f.write(text)

    def test_nichts_da(self):
        self.assertEqual(self.n.stand(), {"noetig": False, "empfohlen": False, "system": False, "pakete": 0,
                                          "sicherheit": 0, "seit": None, "dpkg_log": False})

    def test_pakete_und_sicherheitsupdates(self):
        self.schreibe("dpkg.log", aktualisiert(START + 60, "libssl3t64:arm64", "3.5.1-1+deb13u1") +
                      aktualisiert(START + 70, "bash:arm64", "5.2.37-3"))
        self.schreibe(SICHERHEIT, "Package: libssl3t64\nVersion: 3.5.1-1+deb13u1\n\n")
        self.schreibe("lists/deb.debian.org_debian_dists_trixie_main_binary-arm64_Packages",
                      "Package: bash\nVersion: 5.2.37-3\n")                      # keine Liste von trixie-security
        s = self.n.stand()
        self.assertEqual((s["noetig"], s["pakete"], s["sicherheit"], s["empfohlen"], s["seit"], s["dpkg_log"]),
                         (True, 2, 1, False, START + 60, True))
        self.jetzt[0] = START + 60 + 7 * TAG                                   # nur die Zeit ändert sich
        self.assertTrue(self.n.stand()["empfohlen"])

    def test_liest_neu_nach_aenderung(self):
        self.schreibe("dpkg.log", "")
        self.assertEqual((self.n.stand()["noetig"], self.n.stand()["dpkg_log"]), (False, True))
        self.schreibe("dpkg.log", aktualisiert(START + 60, "bash:arm64", "5"), "a")
        self.assertEqual(self.n.stand()["pakete"], 1)
        open(os.path.join(self.d, "reboot-required"), "w").close()
        self.assertTrue(self.n.stand()["system"])
        with mock.patch.object(N, "seit_dem_start", side_effect=AssertionError("nicht neu lesen")):
            self.n.stand()                                                     # nichts geändert: aus dem Speicher

    def test_rotiert_und_lang(self):
        self.schreibe("dpkg.log.1", aktualisiert(START + 60, "bash:arm64", "5"))
        self.schreibe("dpkg.log", "x" * (N.MAX_LOG + 10) + "\n" + aktualisiert(START + 70, "zsh:arm64", "1"))
        self.assertEqual(self.n.stand()["pakete"], 2)

    def test_ohne_startzeit_nichts(self):
        self.schreibe("stat", "cpu 1\n")
        self.schreibe("dpkg.log", aktualisiert(START + 60, "bash:arm64", "5"))
        self.assertEqual(self.n.stand()["pakete"], 0)

    def test_systemdateien(self):
        n = N.Neustart()
        self.assertEqual((n.run, n.log, n.listen, n.stat),
                         ("/run/reboot-required", "/var/log/dpkg.log", "/var/lib/apt/lists", "/proc/stat"))


class ImVerlauf(unittest.TestCase):
    class Ein:
        def dienst(self, befehl, args=None, timeout=None):
            return {"aktiv": "1.0.0", "verlauf": []}

    def test_neustart_in_update_verlauf(self):
        n = mock.Mock()
        n.stand.return_value = {"noetig": True}
        self.assertEqual(O.OsUpdate(None, self.Ein(), neustart=n).verlauf()["neustart"], {"noetig": True})
        self.assertIsNone(O.OsUpdate(None, self.Ein()).verlauf()["neustart"])
        n.stand.side_effect = OSError("kaputt")
        with mock.patch.object(O.log, "warning"):
            self.assertIsNone(O.OsUpdate(None, self.Ein(), neustart=n).verlauf()["neustart"])


if __name__ == "__main__":
    unittest.main()
