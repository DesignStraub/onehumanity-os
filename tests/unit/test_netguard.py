import os
import re
import subprocess
import sys
import tempfile
import unittest

from urllib.parse import urlparse

from onehumanity_os import flathub, github, netguard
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


def kette(text, name):
    """Regeln einer Kette (ohne Kommentare) aus dem letzten Block "chain <name> {"."""
    teil = text.split("chain %s {" % name)[-1].split("}")[0]
    return [l.strip() for l in teil.splitlines() if l.strip() and not l.strip().startswith("#")]


class DienstTest(unittest.TestCase):
    """A4: Daemon, Sway, Shell und System-Kacheln erreichen außer Loopback nur die GitHub-Hosts (U2: und
    deb.debian.org für die Release-Datei)."""

    def test_nur_loopback_github_und_debian(self):
        r = netguard.dienst_ruleset(DIENST)
        self.assertEqual(kette(r, "dienst"), [
            "ip daddr 127.0.0.0/8 accept", "ip6 daddr ::1 accept",
            "ip daddr @github4 tcp dport 443 accept", "ip6 daddr @github6 tcp dport 443 accept",
            "ip daddr @debian4 tcp dport 443 accept", "ip6 daddr @debian6 tcp dport 443 accept",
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
        for name, typ in (("github4", "ipv4"), ("github6", "ipv6"), ("debian4", "ipv4"), ("debian6", "ipv6"),
                          ("flathub4", "ipv4"), ("flathub6", "ipv6")):
            self.assertIn("set %s { type %s_addr; }" % (name, typ), netguard.sets_text())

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
    """Die Hosts in den beiden dnsmasq-Units sind genau die, die der Daemon anfragt (github.HOSTS), der
    Debian-Spiegel (netguard.DEBIAN_HOSTS, U2) und Flathub (netguard.FLATHUB_HOSTS, 3i S2)."""
    ALLE = sorted(set(github.HOSTS) | set(netguard.DEBIAN_HOSTS) | set(netguard.FLATHUB_HOSTS))

    def test_github_dns(self):
        args = exec_start("onehumanity-os-dns-github.service")
        server = [a for a in args if a.startswith("--server=")]
        nftset = [a for a in args if a.startswith("--nftset=")]
        self.assertEqual(len(server), 1)
        self.assertEqual(len(nftset), 3)
        self.assertEqual(domains(server[0]), (self.ALLE, "127.0.0.3"))
        t = netguard.DIENST_TABLE
        self.assertEqual(domains(nftset[0]), (sorted(github.HOSTS), "4#inet#%s#github4,6#inet#%s#github6" % (t, t)))
        self.assertEqual(domains(nftset[1]), (sorted(netguard.DEBIAN_HOSTS),
                                              "4#inet#%s#debian4,6#inet#%s#debian6" % (t, t)))
        self.assertEqual(domains(nftset[2]), (sorted(netguard.FLATHUB_HOSTS),
                                              "4#inet#%s#flathub4,6#inet#%s#flathub6" % (t, t)))
        self.assertIn("--listen-address=" + netguard.GITHUB_DNS, args)
        self.assertIn("--address=/#/", args)      # alles andere: NXDOMAIN
        self.assertIn("--cache-size=0", args)     # jede Antwort trägt ein
        self.assertIn("ExecStartPre=+/usr/bin/python3 -E -s -B -m onehumanity_os.netguard sets",
                      unit_text("onehumanity-os-dns-github.service"))

    def test_haupt_dns_reicht_nur_github_und_debian_weiter(self):
        weiter = [a for a in exec_start("onehumanity-os-dns.service") if a.startswith("--server=/")]
        self.assertEqual(weiter, [weiter[0]])
        self.assertEqual(domains(weiter[0]), (self.ALLE, netguard.GITHUB_DNS))

    def test_flathub_host_ist_der_der_quelle(self):
        # flatpak lädt nur von der Adresse der Quelle (flathub.repo_datei, Url=); genau dieser Host ist frei
        self.assertEqual(netguard.FLATHUB_HOSTS, (urlparse(flathub.URL).hostname,))

    def test_nur_github_dns_darf_an_die_firewall(self):
        def caps(name):
            return [l.split("=", 1)[1].split() for l in unit_text(name).splitlines()
                    if l.startswith(("AmbientCapabilities=", "CapabilityBoundingSet="))]
        self.assertEqual(caps("onehumanity-os-dns-github.service"), [["CAP_NET_BIND_SERVICE", "CAP_NET_ADMIN"]] * 2)
        self.assertEqual(caps("onehumanity-os-dns.service"), [["CAP_NET_BIND_SERVICE"]] * 2)


class AptTest(unittest.TestCase):
    """U2: apt-daily und apt-daily-upgrade erreichen außer dem DNS-Resolver nur deb.debian.org (Port 443). 3i S1:
    ebenso der Programm-Dienst (installiert flatpak mit apt); seit S2 darf nur er zusätzlich dl.flathub.org."""
    DIENSTE = (("system.slice/apt-daily.service", "apt_daily"),
               ("system.slice/apt-daily-upgrade.service", "apt_daily_upgrade"),
               ("system.slice/onehumanity-os-programme.service", "programme"))

    def test_nur_dns_und_debian(self):
        for pfad, _name in self.DIENSTE:
            self.assertEqual(kette(netguard.apt_ruleset(pfad), "apt"), [
                "ip daddr 127.0.0.53 udp dport 53 accept", "ip daddr 127.0.0.53 tcp dport 53 accept",
                "ip daddr @debian4 tcp dport 443 accept", "ip6 daddr @debian6 tcp dport 443 accept",
                "counter reject with icmpx admin-prohibited"])

    def test_eigene_kette_je_dienst(self):
        for pfad, name in self.DIENSTE:
            r = netguard.apt_ruleset(pfad)
            self.assertIn("chain %s { type filter hook output priority filter; policy accept; }" % name, r)
            cg = 'socket cgroupv2 level 2 "%s"' % pfad
            flathub = (["%s ip daddr @flathub4 tcp dport 443 accept" % cg, "%s ip6 daddr @flathub6 tcp dport 443 accept" % cg]
                       if name == "programme" else [])
            self.assertEqual(kette(r, name), flathub + ["%s jump apt" % cg])
            self.assertIn("flush chain inet onehumanity_os_dienst %s" % name, r)
            self.assertIn("flush chain inet onehumanity_os_dienst apt", r)
            for andere in [n for _p, n in self.DIENSTE if n != name]:
                self.assertIsNone(re.search(r"\b%s\b" % andere, r))  # die Ketten der anderen Dienste bleiben

    def test_flathub_nur_fuer_den_programm_dienst(self):
        # apt-daily* bleiben bei deb.debian.org; die gemeinsame Kette "apt" kennt Flathub nicht
        for pfad, name in self.DIENSTE:
            r = netguard.apt_ruleset(pfad)
            self.assertEqual("@flathub" in r.split("chain apt {")[-1], False)
            self.assertEqual("@flathub" in r, name == "programme")

    def test_sets_bleiben(self):
        r = netguard.apt_ruleset("system.slice/apt-daily.service")
        self.assertTrue(r.startswith(netguard.sets_text()))
        for verboten in ("delete", "flush set", "flush table", "flush ruleset"):
            self.assertNotIn(verboten, r)

    def test_nur_die_apt_dienste(self):
        # fail-closed: in jeder anderen cgroup lädt nichts, der Aufruf scheitert und apt startet nicht
        for bad in ("system.slice/apt-daily.service/x", "system.slice/ssh.service", DIENST, "",
                    "system.slice/apt-daily.service\n", "user.slice/apt-daily.service", "apt-daily.service"):
            with self.assertRaises(ValueError):
                netguard.apt_ruleset(bad)

    def test_aufruf_ausserhalb_scheitert(self):
        # Prozess dieses Tests: keine cgroup eines apt-Dienstes -> Exit 1, kein nft
        p = subprocess.run([sys.executable, "-c", "import sys; from onehumanity_os import netguard as n; "
                            "n.NFT = '/nicht/da'; n.own_cgroup = lambda *a: 'user.slice/test'; "
                            "sys.exit(n.main(['apt']))"], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertIn(b"nicht geladen", p.stderr)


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
