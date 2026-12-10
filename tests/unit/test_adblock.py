import os
import tempfile
import unittest

from onehumanity_os import adblock


class DomainsTest(unittest.TestCase):
    def test_nur_reine_domain_regeln(self):
        d = adblock.domains([
            "||ads.example.com^",
            "||tracker.example^$third-party",
            "||x.example^$important,3p",
            "||pfad.example/werbung/",          # Pfad: nicht per DNS
            "||opt.example^$script",            # Typ-Einschränkung: nicht per DNS
            "||seite.example^$domain=a.com",    # nur auf einer Seite: nicht per DNS
            "/regex/",
            "example.org##.werbung",
            "! Kommentar",
            "[Adblock Plus 2.0]",
        ])
        self.assertEqual(d, ["ads.example.com", "tracker.example", "x.example"])

    def test_ausnahmen_schuetzen(self):
        d = adblock.domains([
            "||cdn.example^", "@@||cdn.example/lib.js$script",
            "||teil.example^", "@@||login.teil.example^",
            "||frei.example^",
        ])
        self.assertEqual(d, ["frei.example"])

    def test_subdomains_zusammengefasst(self):
        d = adblock.domains(["||ads.example^", "||a.ads.example^", "||b.c.ads.example^"])
        self.assertEqual(d, ["ads.example"])

    def test_ungueltige_namen(self):
        d = adblock.domains(["||-boese.example^", "||boese_.example^", "||ümlaut.example^",
                             "||" + "a" * 64 + ".example^", "||ohnetld^", "||ok.example^"])
        self.assertEqual(d, ["ok.example"])

    def test_hosts_liste_gilt_trotz_ausnahme(self):
        d = adblock.domains(["@@||doubleclick.net/gpt.js$script,domain=a.com"],
                            ["127.0.0.1 doubleclick.net", "0.0.0.0 tracker.example", "127.0.0.1 localhost",
                             "# Kommentar", "127.0.0.1 kaputt name"])
        self.assertEqual(d, ["doubleclick.net", "tracker.example"])

    def test_nie_sperren(self):
        d = adblock.domains(["||deb.debian.org^", "||debian.org^", "||github.io^", "||x.github.io^"],
                            ["127.0.0.1 security.debian.org", "127.0.0.1 pgl.yoyo.org"])
        self.assertEqual(d, [])

    def test_dnsmasq_format(self):
        self.assertEqual(adblock.dnsmasq_conf(["a.example", "b.example"]),
                         "server=/a.example/\nserver=/b.example/\n")


class SchreibenTest(unittest.TestCase):
    def test_unplausibel_bleibt_alt(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "sperr.conf")
            with open(p, "w") as f:
                f.write("alt\n")
            with self.assertRaises(ValueError):
                adblock.schreiben(p, ["a.example"])
            with open(p) as f:
                self.assertEqual(f.read(), "alt\n")

    def test_schreiben_atomar(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "sperr.conf")
            doms = ["d%d.example" % i for i in range(adblock.MIN_DOMAINS)]
            adblock.schreiben(p, doms)
            with open(p) as f:
                lines = f.read().splitlines()
            self.assertEqual(len(lines), adblock.MIN_DOMAINS + 1)
            self.assertFalse(os.path.exists(p + ".neu"))

    def test_nur_https(self):
        with self.assertRaises(ValueError):
            adblock.laden("http://example.com/liste.txt")


class ListenTest(unittest.TestCase):
    def test_feste_quellen_nur_https(self):
        for url in adblock.LISTEN + adblock.HOSTS_LISTEN:
            self.assertTrue(url.startswith("https://"), url)
        self.assertEqual(len(adblock.LISTEN), 8)

    def test_urlhaus_in_der_fassung_fuer_dns(self):
        """Die Fassung für uBlock/AdGuard (-ag-) besteht fast nur aus Pfad-Regeln, die DNS nicht abbildet; am 10.12.
        21 MB, über MAX_LISTE, und keine Liste wurde mehr aktualisiert. Die für AdGuard Home (-agh-) hat dieselben
        Regeln ||domain^ (dieselben 624 Domains), 41 KB."""
        urlhaus = [u for u in adblock.LISTEN if "urlhaus-filter" in u]
        self.assertEqual(urlhaus, ["https://malware-filter.gitlab.io/urlhaus-filter/urlhaus-filter-agh-online.txt"])
        # so sehen ihre Zeilen aus: Domains werden übernommen, IP-Adressen nicht (wie bisher)
        self.assertEqual(adblock.domains(["! Title: Online Malicious URL Blocklist (AdGuard Home)",
                                          "||114514shit.top^", "||1.117.74.144^", "||120fps.pages.dev^"]),
                         ["114514shit.top", "120fps.pages.dev"])


if __name__ == "__main__":
    unittest.main()
