"""Auslagerung in komprimierten Arbeitsspeicher (PLAN.md 3o): wie zram ins Gerät kommt, und nie eine auf der Platte."""
import os
import re
import unittest

HIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def lesen(*teile):
    with open(os.path.join(HIER, *teile), encoding="utf-8") as f:
        return f.read()


class Zram(unittest.TestCase):
    def test_einstellung(self):
        conf = lesen("systemd", "zram-generator.conf")
        zeilen = [z.strip() for z in conf.splitlines() if z.strip() and not z.startswith("#")]
        self.assertEqual(zeilen, ["[zram0]", "zram-size = min(ram, 8192)", "compression-algorithm = zstd"])

    def test_install(self):
        sh = lesen("vm", "install.sh")
        teil = sh.split("# --- Auslagerung in komprimierten Arbeitsspeicher", 1)[1].split("# --- Werbeblocker", 1)[0]
        self.assertIn("apt-get install -y -q --no-install-recommends -o DPkg::Lock::Timeout=300 \\\n"
                      "    systemd-zram-generator", teil)
        self.assertIn('install -o root -g root -m 0644 "$SRC/systemd/zram-generator.conf" '
                      "/etc/systemd/zram-generator.conf", teil)
        self.assertIn("systemctl start dev-zram0.swap", teil)       # sofort, nicht erst nach dem nächsten Start
        # ein Fehler bricht nicht mittendrin ab, aber install.sh endet mit Fehler
        self.assertIn('[ -z "$ZRAM_FEHLER" ] || { echo "install.sh: zram: $ZRAM_FEHLER" >&2',
                      sh.split("# --- Werbeblocker", 1)[1])

    def test_nie_auf_die_platte(self):
        # Seiten der Kacheln lägen dort unverschlüsselt (docs/security.md, Punkt 33 c)
        for pfad in (("vm", "install.sh"), ("vm", "cloud-init", "user-data.in")):
            text = lesen(*pfad)
            for wort in ("mkswap", "swapon", "fallocate", "swapfile", "dphys-swapfile"):
                self.assertNotIn(wort, text, pfad)

    def test_cloud_init(self):
        self.assertRegex(lesen("vm", "cloud-init", "user-data.in"), r"\n  - systemd-zram-generator\n")

    def test_paket_begruendet(self):
        self.assertTrue(re.search(r"\| `systemd-zram-generator` [0-9]", lesen("docs", "packages.md")))


if __name__ == "__main__":
    unittest.main()
