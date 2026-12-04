import os
import subprocess
import sys
import tempfile
import unittest

from onehumanity_os import netguard
from onehumanity_os.tiles import CGEXEC

PATH = "system.slice/onehumanity-os-session.service/web"


class RulesTest(unittest.TestCase):
    def test_pfad_und_ebene(self):
        r = netguard.ruleset(PATH)
        self.assertIn('socket cgroupv2 level 3 "%s" jump web' % PATH, r)

    def test_alle_geforderten_netze_gesperrt(self):
        r = netguard.ruleset(PATH)
        for net in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
                    "::1/128", "fe80::/10", "fc00::/7", "0.0.0.0/8"):
            self.assertIn(net, r)

    def test_nur_resolver_auf_loopback(self):
        r = netguard.ruleset(PATH)
        accepts = [l.strip() for l in r.splitlines() if l.strip().endswith("accept") and "daddr" in l]
        self.assertEqual(accepts, ["ip daddr 127.0.0.53 udp dport 53 accept", "ip daddr 127.0.0.53 tcp dport 53 accept"])
        # Resolver-Ausnahme steht vor der Sperre
        self.assertLess(r.index("127.0.0.53"), r.index("127.0.0.0/8"))

    def test_dev_ausnahme(self):
        r = netguard.ruleset(PATH, [8099])
        self.assertIn("ip daddr 127.0.0.1 tcp dport { 8099 } accept", r)
        self.assertLess(r.index("8099"), r.index("127.0.0.0/8"))
        with self.assertRaises(ValueError):
            netguard.ruleset(PATH, [0])

    def test_pfad_ohne_sonderzeichen(self):
        for bad in ('a"b', "a b", "a;b", "", "/a", "a//b", "a\nb"):
            with self.assertRaises(ValueError):
                netguard.ruleset(bad)

    def test_eigene_cgroup(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("0::/system.slice/x.service\n")
        try:
            self.assertEqual(netguard.own_cgroup(f.name), "system.slice/x.service")
        finally:
            os.unlink(f.name)

    def test_eigene_cgroup_aus_control(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("0::/system.slice/x.service/.control\n")
        self.addCleanup(os.unlink, f.name)
        self.assertEqual(netguard.own_cgroup(f.name), "system.slice/x.service")


class CgexecTest(unittest.TestCase):
    def test_ohne_cgroup_startet_nichts(self):
        with tempfile.TemporaryDirectory() as d:
            marker = os.path.join(d, "gestartet")
            p = subprocess.run([sys.executable, CGEXEC, os.path.join(d, "gibtsnicht"), "touch", marker],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(p.returncode, 126)
            self.assertFalse(os.path.exists(marker))
            self.assertIn(b"Netzsperre nicht aktiv", p.stderr)

    def test_falsche_cgroup_startet_nichts(self):
        # Verzeichnis mit beschreibbarer cgroup.procs, aber keine echte cgroup
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "cgroup.procs"), "w").close()
            marker = os.path.join(d, "gestartet")
            p = subprocess.run([sys.executable, CGEXEC, d, "touch", marker], stderr=subprocess.PIPE)
            self.assertEqual(p.returncode, 126)
            self.assertFalse(os.path.exists(marker))


if __name__ == "__main__":
    unittest.main()
