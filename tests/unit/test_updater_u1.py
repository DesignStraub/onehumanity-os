"""Updater U1 (PLAN.md 3g): Debian-Teil – Akku-Bedingung für apt, policy-rc.d, apt-Datei und Timer."""
import io
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from onehumanity_os import apt_bedingung as B
from onehumanity_os import geraete

HIER = os.path.dirname(os.path.abspath(__file__))
APT = os.path.join(HIER, "..", "..", "systemd", "apt")


def lies(name):
    with open(os.path.join(APT, name), encoding="utf-8") as f:
        return f.read()


class DarfLaden(unittest.TestCase):
    def test_regel(self):
        for akku, gehaeuse, erwartet in (
                ({"verfuegbar": False}, None, True),                                         # VM, Desktop
                ({"verfuegbar": True, "prozent": 20, "netzteil": False}, 10, False),         # Laptop, Akku 20 %
                ({"verfuegbar": True, "prozent": 29, "netzteil": False}, None, False),       # ARM ohne Gehäusetyp
                ({"verfuegbar": True, "prozent": 30, "netzteil": False}, 10, True),          # ab 30 %
                ({"verfuegbar": True, "prozent": 5, "netzteil": True}, 10, True),            # am Netzteil
                ({"verfuegbar": True, "prozent": 5, "netzteil": False}, 35, True),           # Mini-PC: Fehlmeldung
                ({"verfuegbar": True, "netzteil": False}, 10, True)):                        # Prozent fehlt
            self.assertEqual(B.darf_laden(akku, gehaeuse), erwartet, (akku, gehaeuse))


class Main(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.strom = os.path.join(self.tmp, "power_supply")
        self.dmi = os.path.join(self.tmp, "chassis_type")
        os.mkdir(self.strom)

    def quelle(self, name, **werte):
        os.makedirs(os.path.join(self.strom, name), exist_ok=True)
        for k, v in werte.items():
            with open(os.path.join(self.strom, name, k), "w") as f:
                f.write("%s\n" % v)

    def lauf(self):
        aus = io.StringIO()
        return B.main(self.strom, self.dmi, aus), aus.getvalue()

    def test_ohne_akku_immer(self):
        self.assertEqual(self.lauf(), (0, ""))

    def test_laptop_im_akkubetrieb(self):
        with open(self.dmi, "w") as f:
            f.write("9\n")
        self.quelle("BAT0", type="Battery", capacity=25, status="Discharging")
        self.quelle("AC", type="Mains", online=0)
        rc, text = self.lauf()
        self.assertEqual(rc, 1)
        self.assertIn("25 %", text)
        self.quelle("AC", type="Mains", online=1)                         # eingesteckt
        self.assertEqual(self.lauf()[0], 0)
        self.quelle("AC", type="Mains", online=0)
        self.quelle("BAT0", type="Battery", capacity=31, status="Discharging")
        self.assertEqual(self.lauf()[0], 0)

    def test_im_zweifel_laden(self):
        alt = geraete.akku

        def kaputt(_wurzel):
            raise RuntimeError("Fehler im Code")
        geraete.akku = kaputt
        self.addCleanup(setattr, geraete, "akku", alt)
        rc, text = self.lauf()
        self.assertEqual(rc, 0)
        self.assertIn("RuntimeError", text)


class PolicyRcD(unittest.TestCase):
    def rc(self, *args):
        return subprocess.run(["/bin/sh", os.path.join(APT, "policy-rc.d")] + list(args)).returncode

    def test_sitzung_bleibt(self):
        for args in (("seatd.service", "restart"), ("seatd", "restart"), ("seatd.service", "stop"),
                     ("--quiet", "seatd", "force-reload"), ("seatd", "start restart"),
                     ("onehumanity-os-session.service", "restart"), ("onehumanity-os-einstellungen", "stop"),
                     ("onehumanity-os-headless.service", "try-restart")):
            self.assertEqual(self.rc(*args), 101, args)

    def test_alles_andere_erlaubt(self):
        for args in (("seatd.service", "start"), ("ssh.service", "restart"), ("iwd", "stop"),
                     ("seatdx.service", "restart"), ("--list", "seatd"), ()):
            self.assertEqual(self.rc(*args), 0, args)

    def test_ausfuehrbar(self):
        self.assertTrue(os.access(os.path.join(APT, "policy-rc.d"), os.X_OK))


class AptDatei(unittest.TestCase):
    def test_nur_erlaubte_quellen(self):
        t = lies("52onehumanity-os")
        zeilen = [z.strip() for z in t.splitlines() if z.strip() and not z.strip().startswith("//")]
        self.assertLess(zeilen.index("#clear Unattended-Upgrade::Origins-Pattern;"),
                        zeilen.index("Unattended-Upgrade::Origins-Pattern {"))
        self.assertIn("#clear Unattended-Upgrade::Allowed-Origins;", zeilen)
        muster = re.findall(r'^\s*"(origin=[^"]+)";', t, re.M)
        self.assertEqual(muster, ["origin=Debian,codename=${distro_codename},label=Debian",
                                  "origin=Debian,codename=${distro_codename}-updates,label=Debian",
                                  "origin=Debian,codename=${distro_codename}-security,label=Debian-Security"])
        self.assertNotIn("forky", " ".join(zeilen))
        self.assertNotIn("backports", " ".join(zeilen))
        self.assertIn('Unattended-Upgrade::Automatic-Reboot "false";', zeilen)
        self.assertIn('Unattended-Upgrade::OnlyOnACPower "false";', zeilen)   # Akku-Regel nur in apt_bedingung
        self.assertIn('APT::Periodic::Update-Package-Lists "always";', zeilen)
        self.assertIn('APT::Periodic::Unattended-Upgrade "always";', zeilen)

    def test_keine_srv_umleitung(self):
        # U2: Die Netzsperre erlaubt apt nur deb.debian.org; dessen SRV-Eintrag zeigt auf einen anderen Namen.
        zeilen = [z.strip() for z in lies("52onehumanity-os").splitlines() if not z.strip().startswith("//")]
        self.assertIn('Acquire::EnableSrvRecords "false";', zeilen)

    def test_timer(self):
        for name, start in (("apt-daily.timer.conf", "5min"), ("apt-daily-upgrade.timer.conf", "10min")):
            zeilen = [z for z in lies(name).splitlines() if z and not z.startswith("#")]
            self.assertEqual(zeilen, ["[Timer]", "OnCalendar=", "RandomizedDelaySec=0", "Persistent=false",
                                      "OnBootSec=" + start, "OnUnitActiveSec=6h"], name)

    def test_akku_bedingung_ersetzt_acpower(self):
        zeilen = [z for z in lies("apt-dienst.conf").splitlines() if z and not z.startswith("#")]
        self.assertEqual(zeilen, ["[Unit]", "ConditionACPower=", "[Service]",
                                  "WorkingDirectory=/usr/local/lib/onehumanity-os/aktuell",
                                  "ExecCondition=/usr/bin/python3 -E -s -B -m onehumanity_os.apt_bedingung",
                                  # U2: Netzsperre je Lauf; ohne Präfix "-", also fail-closed
                                  "ExecStartPre=/usr/bin/python3 -E -s -B -m onehumanity_os.netguard apt"])


if __name__ == "__main__":
    unittest.main()
