"""Updater U3 Teil 2a (PLAN.md 3g): Versionsordner, Verweis 'aktuell' und Starter in Units und Installation."""
import glob
import importlib.util
import os
import re
import unittest

HIER = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HIER, "..", ".."))
LIB = "/usr/local/lib/onehumanity-os"
_spec = importlib.util.spec_from_file_location("onehumanity_starter_u3", os.path.join(REPO, "starter", "starter.py"))
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


def lies(*teile):
    with open(os.path.join(REPO, *teile), encoding="utf-8") as f:
        return f.read()


def werte(text, schluessel):
    return [z.split("=", 1)[1] for z in text.splitlines() if z.startswith(schluessel + "=")]


class Units(unittest.TestCase):
    def units(self):
        return {os.path.basename(p): lies(p) for p in glob.glob(os.path.join(REPO, "systemd", "*.service"))}

    def test_alles_startet_ueber_aktuell(self):
        nutzer = []
        for name, text in self.units().items():
            for wd in werte(text, "WorkingDirectory"):
                if name == "onehumanity-os-starter.service":
                    self.assertEqual(wd, "/")
                    continue
                self.assertEqual(wd, LIB + "/aktuell", name)
                nutzer.append(name)
            for z in text.splitlines():
                if LIB in z and not z.startswith("#"):
                    self.assertTrue(LIB + "/aktuell" in z or LIB + "/starter.py" in z
                                    or z.startswith("ReadWritePaths=" + LIB)
                                    or z.startswith("ReadWritePaths=-" + LIB), (name, z))
        self.assertEqual(werte(lies("systemd", "apt", "apt-dienst.conf"), "WorkingDirectory"), [LIB + "/aktuell"])
        # Der Starter läuft beim Gerätestart vor allem, was Code aus 'aktuell' startet
        vorher = " ".join(werte(self.units()["onehumanity-os-starter.service"], "Before")).split()
        self.assertEqual(sorted(set(nutzer) - set(vorher)), [])
        self.assertIn("onehumanity-os-session.service", nutzer)

    def test_starter_unit(self):
        t = self.units()["onehumanity-os-starter.service"]
        self.assertEqual(werte(t, "Type"), ["oneshot"])
        self.assertEqual(werte(t, "ExecStart"), ["/usr/bin/python3 -I %s/starter.py boot" % LIB])
        self.assertEqual(werte(t, "ReadWritePaths"), [LIB])
        self.assertEqual(werte(t, "StateDirectory"), ["onehumanity-os/update"])
        self.assertEqual(werte(t, "CapabilityBoundingSet"), [""])
        self.assertEqual(werte(t, "PrivateNetwork"), ["yes"])
        self.assertEqual(werte(t, "WantedBy"), ["multi-user.target"])

    def test_sitzung_zaehlt_zuerst(self):
        for name in ("onehumanity-os-session.service", "onehumanity-os-headless.service"):
            vor = werte(self.units()[name], "ExecStartPre")
            self.assertEqual(vor[0], "+/usr/bin/python3 -I %s/starter.py sitzung" % LIB, name)
            self.assertEqual(werte(self.units()[name], "Environment").count(
                "ONEHUMANITY_SHELL_DIR=%s/aktuell/shell" % LIB), 1, name)

    def test_sitzung_endet_vor_dem_dienst(self):
        # Beim Herunterfahren hält systemd Units in umgekehrter Startreihenfolge an: Die Sitzung startet nach dem
        # Einstellungs-Dienst und endet so vor ihm. Ihr Daemon kann ihm beim Beenden noch „sauber“ melden.
        for name in ("onehumanity-os-session.service", "onehumanity-os-headless.service"):
            nach = " ".join(werte(self.units()[name], "After")).split()
            self.assertIn("onehumanity-os-einstellungen.service", nach, name)
        dienst = " ".join(werte(self.units()["onehumanity-os-einstellungen.service"], "After")
                          + werte(self.units()["onehumanity-os-einstellungen.service"], "Requires")).split()
        self.assertNotIn("onehumanity-os-session.service", dienst)       # keine Schleife


class Installation(unittest.TestCase):
    def test_version(self):
        v = lies("VERSION")
        self.assertTrue(v.endswith("\n") and v.count("\n") == 1)
        self.assertTrue(S.gueltige_version(v.strip()), v)

    def test_install_sh(self):
        t = lies("vm", "install.sh")
        # Muster in install.sh = Muster des Starters
        m = re.search(r"grep -Eqx '([^']+)'", t)
        self.assertEqual(m.group(1).replace("(-", "(?:-").replace("(\\.", "(?:\\."), S._VERSION.pattern)
        self.assertIn('NEU=$(mktemp -d "$LIB/versionen/.neu-XXXXXX")', t)
        self.assertIn('mv -T "$LIB/.aktuell-$$" "$LIB/aktuell"', t)
        # Vorgemerktes für den Starter fällt weg, bevor der Verweis umgesetzt wird
        marken = t.index("rm -f /var/lib/onehumanity-os/update/wartend /var/lib/onehumanity-os/update/zurueck")
        verweis = t.index('mv -T "$LIB/.aktuell-$$" "$LIB/aktuell"')
        self.assertLess(marken, verweis)
        # Marke 'extern' mit der installierten Version, atomar und vor dem Verweis: Der Starter sieht ihn nie ohne sie
        marke = t.index("printf '%s\\n' \"$VERSION\" > \"/var/lib/onehumanity-os/update/.extern-$$\"")
        extern = t.index('mv -f "/var/lib/onehumanity-os/update/.extern-$$" /var/lib/onehumanity-os/update/extern')
        self.assertLess(extern, verweis)
        # Vor dem Umbenennen alles auf die Platte (sonst nach einem Stromausfall womöglich leere Marke/Dateien)
        self.assertIn("\nsync\n", t[marke:extern])
        self.assertLess(t.index("install -d -o root -g root -m 0755 /var/lib/onehumanity-os "
                                "/var/lib/onehumanity-os/update"), extern)
        self.assertIn('install -o root -g root -m 0644 "$SRC/starter/starter.py" "$LIB/starter.py"', t)
        self.assertIn("onehumanity-os-starter.service", re.search(r"systemctl enable seatd[^\n]*", t).group(0))
        self.assertNotIn('cp -r "$SRC/onehumanity_os" "$SRC/shell" "$LIB/"', t)

    def test_pakete_enthalten_starter(self):
        for datei in (("vm", "deploy.sh"), ("vm", "make-seed.sh")):
            t = lies(*datei)
            zeile = [z for z in t.splitlines() if "onehumanity_os shell bin/onectl" in z][0]
            self.assertIn("VERSION starter onehumanity_os", zeile, datei)


if __name__ == "__main__":
    unittest.main()
