import os
import tempfile
import unittest

from onehumanity_os.state import migrate


class MigrateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.path.join(self.tmp.name, "alt")
        self.new = os.path.join(self.tmp.name, "neu", "workspaces")
        os.makedirs(self.old)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, d, name, text):
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, name), "w") as f:
            f.write(text)

    def test_verschiebt_json_und_entfernt_altes_verzeichnis(self):
        self.put(self.old, "a.json", "A")
        self.put(self.old, "b.json", "B")
        self.assertEqual(migrate(self.old, self.new), ["a.json", "b.json"])
        self.assertFalse(os.path.exists(self.old))
        with open(os.path.join(self.new, "a.json")) as f:
            self.assertEqual(f.read(), "A")
        self.assertEqual(os.stat(os.path.join(self.new, "a.json")).st_mode & 0o777, 0o600)

    def test_ueberschreibt_nichts(self):
        self.put(self.old, "a.json", "ALT")
        self.put(self.new, "a.json", "NEU")
        self.assertEqual(migrate(self.old, self.new), [])
        with open(os.path.join(self.new, "a.json")) as f:
            self.assertEqual(f.read(), "NEU")
        self.assertTrue(os.path.exists(os.path.join(self.old, "a.json")))

    def test_nur_einmal(self):
        self.put(self.old, "a.json", "A")
        migrate(self.old, self.new)
        self.assertEqual(migrate(self.old, self.new), [])

    def test_ignoriert_links_und_fremdes(self):
        self.put(self.tmp.name, "geheim.json", "X")
        os.symlink(os.path.join(self.tmp.name, "geheim.json"), os.path.join(self.old, "link.json"))
        self.put(self.old, "notiz.txt", "T")
        self.assertEqual(migrate(self.old, self.new), [])

    def test_anderes_dateisystem(self):
        import errno
        from unittest import mock
        self.put(self.old, "a.json", "A")
        with mock.patch("onehumanity_os.state.os.replace", side_effect=OSError(errno.EXDEV, "cross-device")):
            self.assertEqual(migrate(self.old, self.new), ["a.json"])
        with open(os.path.join(self.new, "a.json")) as f:
            self.assertEqual(f.read(), "A")
        self.assertFalse(os.path.exists(self.old))

    def test_kein_altes_verzeichnis(self):
        self.assertEqual(migrate(os.path.join(self.tmp.name, "gibtsnicht"), self.new), [])
        self.assertEqual(migrate("", self.new), [])


if __name__ == "__main__":
    unittest.main()
