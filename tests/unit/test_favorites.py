import json
import os
import tempfile
import unittest

from onehumanity_os.core import ApiError
from onehumanity_os.favorites import FILENAME, MAX_FAVS, Favorites


class FavoritesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.changes = []
        self.f = Favorites(self.tmp.name, blocked_ports=(7777,), on_change=lambda: self.changes.append(1))
        self.path = os.path.join(self.tmp.name, FILENAME)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, obj):
        with open(self.path, "w") as fh:
            fh.write(obj if isinstance(obj, str) else json.dumps(obj))

    def code(self, fn, *a):
        with self.assertRaises(ApiError) as cm:
            fn(*a)
        return cm.exception.code, cm.exception.message

    def test_leer_ohne_datei(self):
        self.assertEqual(self.f.list(), [])
        self.assertEqual(self.f.state(), {"liste": [], "fehler": None})

    def test_anlegen_rechte_und_inhalt(self):
        self.f.add_tile("https://a.example/", feld=1, titel="A")
        self.f.add_workspace("arbeit")
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        with open(self.path) as fh:
            self.assertEqual(json.load(fh), {"version": 1, "favoriten": [
                {"typ": "kachel", "url": "https://a.example/", "feld": 1, "titel": "A"},
                {"typ": "raum", "name": "arbeit"}]})
        self.assertEqual(len(self.changes), 2)

    def test_url_wird_geprueft(self):
        for bad in ("file:///etc/passwd", "javascript:x", "http://127.0.0.1:7777/"):
            self.assertEqual(self.code(self.f.add_tile, bad)[0], "bad_url")
        self.assertEqual(self.code(self.f.add_workspace, "../x")[0], "bad_name")

    def test_ungueltige_datei_wird_abgelehnt_und_nicht_ueberschrieben(self):
        bad = [
            "{kein json",
            {"version": 2, "favoriten": []},
            {"version": 1, "favoriten": [{"typ": "kachel", "url": "file:///etc/shadow"}]},
            {"version": 1, "favoriten": [{"typ": "kachel", "url": "https://a/", "feld": 9}]},
            {"version": 1, "favoriten": [{"typ": "programm", "befehl": "sh"}]},
            {"version": 1, "favoriten": [{"typ": "raum", "name": "../../etc"}]},
            {"version": 1, "favoriten": [], "extra": 1},
            '{"version": 1, "version": 1, "favoriten": []}',
            {"version": 1, "favoriten": [{"typ": "raum", "name": "a"}] * (MAX_FAVS + 1)},
        ]
        for content in bad:
            self.write(content)
            before = open(self.path).read()
            code, msg = self.code(self.f.list)
            self.assertEqual(code, "bad_favorites", content)
            self.assertIn(FILENAME, msg)
            self.assertEqual(self.code(self.f.add_tile, "https://b.example/")[0], "bad_favorites")
            self.assertEqual(open(self.path).read(), before)
            self.assertEqual(self.f.state()["liste"], [])
            self.assertIsNotNone(self.f.state()["fehler"])

    def test_symlink_wird_nicht_gelesen(self):
        target = os.path.join(self.tmp.name, "ziel.json")
        with open(target, "w") as fh:
            json.dump({"version": 1, "favoriten": []}, fh)
        os.symlink(target, self.path)
        self.assertEqual(self.code(self.f.list)[0], "bad_favorites")

    def test_entfernen_und_nummern(self):
        for u in ("https://a.example/", "https://b.example/", "https://c.example/"):
            self.f.add_tile(u)
        self.f.remove(2)
        self.assertEqual([x["url"] for x in self.f.list()], ["https://a.example/", "https://c.example/"])
        self.assertEqual(self.code(self.f.remove, 3)[0], "not_found")
        self.assertEqual(self.f.get(2)["url"], "https://c.example/")


if __name__ == "__main__":
    unittest.main()
