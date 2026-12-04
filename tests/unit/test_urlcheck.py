import unittest

from onehumanity_os.urlcheck import UrlError, check_url

API_PORT = 7777


class Allowed(unittest.TestCase):
    def test_ok(self):
        for url in [
            "http://example.org",
            "https://example.org/",
            "https://example.org:8443/pfad?x=1#anker",
            "HTTPS://Example.org/",
            "http://127.0.0.1:8099/",
            "http://[::1]:8099/",
            "https://de.wikipedia.org/wiki/Linux",
            "https://bücher.example/",
        ]:
            with self.subTest(url=url):
                check_url(url, blocked_ports=(API_PORT,))

    def test_scheme_is_normalized(self):
        self.assertEqual(check_url("HTTPS://example.org/a"), "https://example.org/a")


class Rejected(unittest.TestCase):
    def assertRejected(self, url, blocked=(API_PORT,)):
        with self.assertRaises(UrlError, msg=repr(url)):
            check_url(url, blocked_ports=blocked)

    def test_schemes(self):
        for url in [
            "file:///etc/passwd",
            "file://localhost/etc/passwd",
            "file://server/share/datei",
            "javascript://example.org/%0aalert(1)",
            "FILE:///etc/passwd",
            "javascript:alert(1)",
            "JavaScript:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "about:blank",
            "ftp://example.org/",
            "ws://example.org/",
            "blob:https://example.org/uuid",
            "view-source:https://example.org/",
            "chrome://settings",
            "example.org",
            "//example.org/",
            "http:example.org",
            "http:/example.org",
        ]:
            with self.subTest(url=url):
                self.assertRejected(url)

    def test_whitespace_and_control(self):
        for url in [
            "",
            " https://example.org",
            "https://example.org ",
            "https://exa mple.org",
            "https://example.org/\n",
            "java\tscript:alert(1)",
            "https://example.org/\x00",
            "https://example.org/‮",  # Bidi-Override
            "https://example.org/​",  # Zero-Width Space
            "https:\\\\example.org",
        ]:
            with self.subTest(url=url):
                self.assertRejected(url)

    def test_types(self):
        for v in (None, 1, b"https://example.org", ["https://example.org"]):
            with self.assertRaises(UrlError):
                check_url(v)

    def test_too_long(self):
        self.assertRejected("https://example.org/" + "a" * 3000)

    def test_credentials(self):
        self.assertRejected("https://user:pass@example.org/")
        self.assertRejected("https://example.org@evil.example/")

    def test_ports(self):
        self.assertRejected("https://example.org:99999/")
        self.assertRejected("https://example.org:abc/")
        self.assertRejected("https://example.org:0/")

    def test_no_host(self):
        self.assertRejected("http:///pfad")
        self.assertRejected("https://:443/")

    def test_daemon_api_is_blocked(self):
        for url in [
            "http://127.0.0.1:%d/" % API_PORT,
            "http://localhost:%d/api/state" % API_PORT,
            "http://LOCALHOST.:%d/" % API_PORT,
            "http://foo.localhost:%d/" % API_PORT,
            "http://127.1:%d/" % API_PORT,
            "http://2130706433:%d/" % API_PORT,
            "http://0x7f.0.0.1:%d/" % API_PORT,
            "http://0.0.0.0:%d/" % API_PORT,
            "http://[::1]:%d/" % API_PORT,
            "http://127.42.0.9:%d/" % API_PORT,
        ]:
            with self.subTest(url=url):
                self.assertRejected(url)

    def test_other_loopback_ports_allowed(self):
        check_url("http://127.0.0.1:%d/" % (API_PORT + 1), blocked_ports=(API_PORT,))
        check_url("http://example.org:%d/" % API_PORT, blocked_ports=(API_PORT,))


if __name__ == "__main__":
    unittest.main()
