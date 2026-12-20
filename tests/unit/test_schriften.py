"""Schriften für Websites (PLAN.md 3zf): Regeln für fontconfig, wie sie ins Gerät kommen, Pakete begründet.

Ob WebKit sie so nimmt, prüft tests/vm/test_schriften.py in einer Kachel.
"""
import os
import re
import unittest
import xml.etree.ElementTree as ET

HIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAKETE = ("fonts-liberation", "fonts-noto-color-emoji")


def lesen(*teile):
    with open(os.path.join(HIER, *teile), encoding="utf-8") as f:
        return f.read()


class Regeln(unittest.TestCase):
    def setUp(self):
        self.text = lesen("systemd", "fontconfig-onehumanity.conf")
        self.wurzel = ET.fromstring(self.text.encode("utf-8"))

    def test_nur_aliase(self):
        # Keine Ordner, keine eingebundenen Dateien, keine Regeln, die Schriften ein- oder ausschließen
        self.assertEqual(self.wurzel.tag, "fontconfig")
        self.assertEqual({k.tag for k in self.wurzel}, {"alias"})

    def test_zuordnung(self):
        ist = {}
        for a in self.wurzel:
            familie = a.find("family").text
            self.assertNotIn(familie, ist, "doppelt")
            ist[familie] = ([f.text for f in a.find("prefer")], a.get("binding"))
        self.assertEqual(ist, {
            "sans-serif": (["Inter Variable"], None),
            "serif": (["Liberation Serif"], None),
            # Namen brauchen binding="same", sonst verwirft WebKit den Ersatz (es nimmt nur starke Aliase an)
            "system-ui": (["Inter Variable"], "same"),
            "-apple-system": (["Inter Variable"], "same"),
            "BlinkMacSystemFont": (["Inter Variable"], "same"),
            "Segoe UI": (["Inter Variable"], "same"),
        })

    def test_monospace_und_emoji_unangetastet(self):
        familien = {a.find("family").text for a in self.wurzel}
        self.assertNotIn("monospace", familien)
        self.assertNotIn("emoji", familien)

    def test_kopf(self):
        self.assertTrue(self.text.startswith('<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM '
                                             '"urn:fontconfig:fonts.dtd">\n'))


class InsGeraet(unittest.TestCase):
    def test_install(self):
        sh = lesen("vm", "install.sh")
        teil = sh.split("# --- Schriften für Websites", 1)[1].split("# --- Werbeblocker", 1)[0]
        self.assertIn("for PAKET in fonts-liberation fonts-noto-color-emoji; do", teil)
        self.assertIn("apt-get install -y -q --no-install-recommends -o DPkg::Lock::Timeout=300", teil)
        # vor 57-dejavu-*.conf und 60-latin.conf, die DejaVu vorziehen
        self.assertIn('install -o root -g root -m 0644 "$SRC/systemd/fontconfig-onehumanity.conf" '
                      "/etc/fonts/conf.d/52-onehumanity.conf", teil)
        # Fehlen die Schriften, meldet install.sh es, bricht aber nicht ab
        self.assertIn('[ -z "$SCHRIFT_FEHLER" ] || echo "install.sh: Schriften: $SCHRIFT_FEHLER" >&2\n'
                      '[ -z "$ZRAM_FEHLER" ]', sh)

    def test_cloud_init(self):
        text = lesen("vm", "cloud-init", "user-data.in")
        for p in PAKETE:
            self.assertRegex(text, r"\n  - %s\n" % re.escape(p))

    def test_pakete_begruendet(self):
        doku = lesen("docs", "packages.md")
        for p in PAKETE:
            self.assertTrue(re.search(r"\| `%s` \| 3zf \|" % re.escape(p), doku), p)

    def test_im_paket(self):
        # deploy.sh und make-seed.sh packen systemd/ ganz ein: die Datei kommt in jedes Gerät, das install.sh bekommt
        for pfad in (("vm", "deploy.sh"), ("vm", "make-seed.sh")):
            self.assertRegex(lesen(*pfad), r" systemd startbild ", pfad)


if __name__ == "__main__":
    unittest.main()
