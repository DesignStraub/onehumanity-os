import os
import subprocess
import sys
import tempfile
import unittest

from onehumanity_os import github, netguard
from onehumanity_os.tiles import CGEXEC

PATH = "system.slice/onehumanity-os-session.service/web"
DIENST = "system.slice/onehumanity-os-session.service"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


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


class DienstTest(unittest.TestCase):
    """A4: Daemon, Sway, Shell und System-Kacheln erreichen außer Loopback nur die GitHub-Hosts."""

    def test_nur_loopback_und_github(self):
        r = netguard.dienst_ruleset(DIENST)
        kette = r.split("chain dienst {")[-1].split("}")[0]
        regeln = [l.strip() for l in kette.splitlines() if l.strip() and not l.strip().startswith("#")]
        self.assertEqual(regeln, ["ip daddr 127.0.0.0/8 accept", "ip6 daddr ::1 accept",
                                  "ip daddr @github4 tcp dport 443 accept", "ip6 daddr @github6 tcp dport 443 accept",
                                  "counter reject with icmpx admin-prohibited"])

    def test_web_cgroup_ausgenommen(self):
        r = netguard.dienst_ruleset(DIENST)
        web = 'socket cgroupv2 level 3 "%s/web" accept' % DIENST
        dienst = 'socket cgroupv2 level 2 "%s" jump dienst' % DIENST
        self.assertIn(web, r)
        self.assertIn(dienst, r)
        self.assertLess(r.index(web), r.index(dienst))

    def test_sets_bleiben_beim_neuladen(self):
        # dnsmasq trägt aus seinem Cache nichts ein: geleerte Sets würden GitHub sperren, bis die Einträge ablaufen.
        r = netguard.dienst_ruleset(DIENST)
        self.assertTrue(r.startswith(netguard.sets_text()))
        for verboten in ("delete", "flush set", "flush table", "flush ruleset"):
            self.assertNotIn(verboten, r)
        self.assertIn("flush chain inet onehumanity_os_dienst output", r)
        self.assertIn("flush chain inet onehumanity_os_dienst dienst", r)
        self.assertIn("set github4 { type ipv4_addr; }", netguard.sets_text())
        self.assertIn("set github6 { type ipv6_addr; }", netguard.sets_text())

    def test_pfad_geprueft(self):
        for bad in ('a"b', "a b", "a;b", "", "/a", "a//b", "a\nb"):
            with self.assertRaises(ValueError):
                netguard.dienst_ruleset(bad)

    def test_eine_transaktion(self):
        t = netguard.transaktion(DIENST, [8099])
        self.assertTrue(t.startswith("table inet onehumanity_os {}\ndelete table inet onehumanity_os\n"))
        self.assertIn(netguard.ruleset(PATH, [8099]), t)          # Web-Regeln unverändert
        self.assertTrue(t.endswith(netguard.dienst_ruleset(DIENST)))
        self.assertEqual(t.count("delete table"), 1)
        with self.assertRaises(ValueError):                        # ohne eigene cgroup: Dienst startet nicht
            netguard.transaktion("")

    def test_web_kacheln_erreichen_github_dns_nicht(self):
        r = netguard.ruleset(PATH)
        self.assertNotIn(netguard.GITHUB_DNS, r)                   # liegt in 127.0.0.0/8, das gesperrt ist
        self.assertTrue(netguard.GITHUB_DNS.startswith("127."))


def unit_text(name):
    with open(os.path.join(ROOT, "systemd", name), encoding="utf-8") as f:
        return f.read().replace("\\\n", " ")


def exec_start(name):
    zeilen = [l for l in unit_text(name).splitlines() if l.startswith("ExecStart=")]
    return zeilen[0][len("ExecStart="):].split()


def domains(arg):
    """--server=/a/b/ziel -> (["a", "b"], "ziel")"""
    teile = arg.split("=", 1)[1].split("/")
    return sorted(teile[1:-1]), teile[-1]


class DnsUnitsTest(unittest.TestCase):
    """Die Hosts in den beiden dnsmasq-Units sind genau die, die der Daemon anfragt (github.HOSTS)."""

    def test_github_dns(self):
        args = exec_start("onehumanity-os-dns-github.service")
        server = [a for a in args if a.startswith("--server=")]
        nftset = [a for a in args if a.startswith("--nftset=")]
        self.assertEqual(len(server), 1)
        self.assertEqual(len(nftset), 1)
        self.assertEqual(domains(server[0]), (sorted(github.HOSTS), "127.0.0.3"))
        t = netguard.DIENST_TABLE
        self.assertEqual(domains(nftset[0]), (sorted(github.HOSTS), "4#inet#%s#github4,6#inet#%s#github6" % (t, t)))
        self.assertIn("--listen-address=" + netguard.GITHUB_DNS, args)
        self.assertIn("--address=/#/", args)      # alles andere: NXDOMAIN
        self.assertIn("--cache-size=0", args)     # jede Antwort trägt ein
        self.assertIn("ExecStartPre=+/usr/bin/python3 -E -s -B -m onehumanity_os.netguard sets",
                      unit_text("onehumanity-os-dns-github.service"))

    def test_haupt_dns_reicht_nur_github_weiter(self):
        weiter = [a for a in exec_start("onehumanity-os-dns.service") if a.startswith("--server=/")]
        self.assertEqual(weiter, [weiter[0]])
        self.assertEqual(domains(weiter[0]), (sorted(github.HOSTS), netguard.GITHUB_DNS))

    def test_nur_github_dns_darf_an_die_firewall(self):
        def caps(name):
            return [l.split("=", 1)[1].split() for l in unit_text(name).splitlines()
                    if l.startswith(("AmbientCapabilities=", "CapabilityBoundingSet="))]
        self.assertEqual(caps("onehumanity-os-dns-github.service"), [["CAP_NET_BIND_SERVICE", "CAP_NET_ADMIN"]] * 2)
        self.assertEqual(caps("onehumanity-os-dns.service"), [["CAP_NET_BIND_SERVICE"]] * 2)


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
