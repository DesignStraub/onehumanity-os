"""Unser cog im System (PLAN.md 3k, K5): Das Paket kommt mit dem Programm aufs Gerät, nicht aus Debian.

Geprüft ohne VM: Die Prüfsumme im Repo (cog/paket.sha256) nennt genau das Paket, das cog/bauen.sh baut; Deploy und
Seed legen es bei (vm/pakete.sh); install.sh prüft Prüfsumme, Name, Version und Architektur, pinnt unser cog und
installiert es über apt (Abhängigkeiten aus trixie); cloud-init holt nichts mehr aus forky. Das Verhalten im Gerät
prüfen tests/vm/test_cog_paket.py (Profil dev) und der Selbsttest (beide Profile)."""
import os
import re
import unittest

WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def lesen(*pfad):
    with open(os.path.join(WURZEL, *pfad), encoding="utf-8") as f:
        return f.read()


def bau_version():
    m = re.search(r'^VERSION="([^"]+)"$', lesen("cog", "bauen.sh"), re.M)
    return m.group(1)


class Paket(unittest.TestCase):
    def test_pruefsumme_nennt_das_gebaute_paket(self):
        text = lesen("cog", "paket.sha256")
        self.assertTrue(text.endswith("\n"))
        zeilen = text.splitlines()
        self.assertEqual(len(zeilen), 1, zeilen)
        m = re.fullmatch(r"([0-9a-f]{64})  (cog_[0-9A-Za-z.+~-]+_[a-z0-9]+\.deb)", zeilen[0])
        self.assertIsNotNone(m, zeilen[0])
        self.assertEqual(m.group(2), "cog_%s_arm64.deb" % bau_version())

    def test_version_ist_unser_paket(self):
        # Die Stufe (+onehumanityN) erkennen Selbsttest, Pin und VM-Tests; Debians Quelle bleibt 0.18.5-1.
        self.assertRegex(bau_version(), r"\A0\.18\.5-1\+onehumanity[0-9]+\Z")


class Einbau(unittest.TestCase):
    def test_deploy_und_seed_legen_das_paket_bei(self):
        for name in ("deploy.sh", "make-seed.sh"):
            sh = lesen("vm", name)
            self.assertIn('PAK="$(./vm/pakete.sh)"', sh, name)
            self.assertIn("trap 'rm -rf \"$PAK\"' EXIT", sh, name)
            self.assertIn('-C "$PAK" pakete', sh, name)
        pakete = lesen("vm", "pakete.sh")
        self.assertIn("shasum -a 256 --check --strict --status paket.sha256", pakete)
        self.assertIn('DEB="$HAUPT/build/cog/$NAME"', pakete)

    def test_install_prueft_vor_dem_installieren(self):
        sh = lesen("vm", "install.sh")
        teil = sh.split("# --- Webview: unser cog", 1)[1].split("\nsystemctl daemon-reload", 1)[0]
        pruefen = teil.index("sha256sum --check --strict --status paket.sha256")
        self.assertIn('"$(dpkg-deb -f "$P/$COG" Package || true)" != cog', teil)
        self.assertIn('[ "$COG" != "cog_${COG_VER}_${COG_ARCH}.deb" ]', teil)
        self.assertIn('[ "$COG_ARCH" != "$(dpkg --print-architecture)" ]', teil)
        installieren = teil.index('apt-get install -y -q -o DPkg::Lock::Timeout=300 "$P/$COG"')
        self.assertLess(pruefen, installieren)
        self.assertNotIn("dpkg -i", teil)                   # apt löst die Abhängigkeiten aus trixie auf
        # nur installieren, wenn keine Prüfung fehlschlug
        self.assertEqual(teil.count('if [ -z "$COG_FEHLER" ]; then'), 1)
        self.assertLess(teil.index('if [ -z "$COG_FEHLER" ]; then'), installieren)
        # Ein Fehler beim cog bricht install.sh nicht mittendrin ab (Profil und Dienste kommen trotzdem), aber am Ende
        self.assertTrue(sh.rstrip().endswith('[ -z "$COG_FEHLER" ] || { echo "install.sh: cog: $COG_FEHLER" >&2; '
                                             'exit 1; }\necho "Installiert (Profil $PROFIL)"'))

    def test_pin_haelt_unser_cog(self):
        sh = lesen("vm", "install.sh")
        # Sperre für jedes cog aus Debian-Quellen. Nicht "version *+onehumanity*": ein * am Ende liest apt als
        # Präfix-Vergleich, der Pin griff nicht (in der VM geprüft).
        self.assertIn("'Package: cog' 'Pin: release o=Debian' 'Pin-Priority: -1' "
                      "> /etc/apt/preferences.d/onehumanity-os-cog", sh)
        self.assertNotIn("+onehumanity*", sh)

    def test_kein_forky_mehr(self):
        ud = lesen("vm", "cloud-init", "user-data.in")
        self.assertNotIn("forky", ud)
        pakete = ud.split("\npackages:\n", 1)[1].split("\nwrite_files:", 1)[0]
        self.assertNotRegex(pakete, r"(?m)^\s*- cog\b")
        # Bestehende Geräte: install.sh räumt Quelle und Pin von früher weg
        sh = lesen("vm", "install.sh")
        self.assertIn("for f in /etc/apt/sources.list.d/onehumanity-os-forky.sources "
                      "/etc/apt/preferences.d/onehumanity-os-forky; do", sh)


if __name__ == "__main__":
    unittest.main()
