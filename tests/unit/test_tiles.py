import unittest

from onehumanity_os import tiles
from onehumanity_os.tiles import parse_load_line, redact

# Echte Zeilen aus der VM (cog 0.18.4), Token gekürzt.
REAL = [
    ("Cog-Core-Message: 18:58:02.203: <http://127.0.0.1:8099/A.html> Loading...\n", "http://127.0.0.1:8099/A.html"),
    ("Cog-Core-Message: 18:58:01.895: <http://127.0.0.1:7777/> Loaded successfully.\n", "http://127.0.0.1:7777/"),
    ("Cog-Core-Message: 18:58:02.202: <http://127.0.0.1:8099/A.html> Load started.\n", None),
]


class ParseTest(unittest.TestCase):
    def test_echte_zeilen(self):
        for line, want in REAL:
            self.assertEqual(parse_load_line(line), want, line)

    def test_fremde_zeilen(self):
        for line in ("CONSOLE LOG <https://x/> Loading...", "xCog-Core-Message: <https://x/> Loading...",
                     "Cog-Core-Message: <https://x/> Loading... extra", "", "Cog-Core-Message: <> Loading..."):
            self.assertIsNone(parse_load_line(line), line)

    def test_zu_lang(self):
        self.assertIsNone(parse_load_line("Cog-Core-Message: <https://x/%s> Loading..." % ("a" * 9000)))

    def test_token_maskiert(self):
        raw = b"<http://127.0.0.1:7777/#token=BGSH_-9x&output=HEADLESS-1> Loading...\n"
        self.assertEqual(redact(raw), b"<http://127.0.0.1:7777/#token=***&output=HEADLESS-1> Loading...\n")


class BerechtigungenTest(unittest.TestCase):
    def test_cog_lehnt_jede_berechtigung_ab(self):
        """Kamera, Mikrofon, Standort, Benachrichtigungen: cog lehnt jede Anfrage einer Seite ab (docs/security.md).
        Jede Webview startet mit tiles.WEBVIEW (Kacheln, Apps, Shell, System-Seiten)."""
        self.assertIn("--set-permissions=none", tiles.WEBVIEW)
        self.assertEqual([a for a in tiles.WEBVIEW if a.startswith("--set-permissions")], ["--set-permissions=none"])


if __name__ == "__main__":
    unittest.main()
