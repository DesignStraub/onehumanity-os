import copy
import json
import os
import stat
import tempfile
import unittest

from onehumanity_os import schema
from onehumanity_os.core import ApiError
from onehumanity_os.schema import SchemaError
from onehumanity_os.workspace import Workspaces
from tests.unit.test_core import Base

VALID = {
    "version": 1,
    "outputs": [
        {"name": "HEADLESS-1", "layout": "halves",
         "tiles": [{"url": "https://a.example/", "slot": 0}, {"url": "http://127.0.0.1:8099/B.html", "slot": 1}]},
        {"name": "HEADLESS-2", "layout": "full", "tiles": []},
    ],
}


def broken(path, value):
    """Kopie von VALID mit geändertem Wert an `path` (Liste von Schlüsseln/Indizes)."""
    d = copy.deepcopy(VALID)
    cur = d
    for p in path[:-1]:
        cur = cur[p]
    if value is KeyError:
        del cur[path[-1]]
    else:
        cur[path[-1]] = value
    return d


class Validate(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(schema.validate(VALID), VALID)

    def assertInvalid(self, obj, where):
        with self.assertRaises(SchemaError) as e:
            schema.validate(obj, blocked_ports=(7777,))
        self.assertIn(where, str(e.exception))

    def test_top_level(self):
        self.assertInvalid([], "Arbeitsraum")
        self.assertInvalid("x", "Arbeitsraum")
        self.assertInvalid(broken(["version"], 2), "version")
        self.assertInvalid(broken(["version"], True), "version")
        self.assertInvalid(broken(["version"], "1"), "version")
        self.assertInvalid(broken(["version"], KeyError), "fehlende Schlüssel")
        self.assertInvalid(dict(VALID, extra=1), "unbekannte Schlüssel")

    def test_outputs(self):
        self.assertInvalid(broken(["outputs"], {}), "outputs")
        self.assertInvalid(broken(["outputs"], []), "outputs")
        self.assertInvalid(broken(["outputs"], [VALID["outputs"][1]] * 9), "outputs")
        self.assertInvalid(broken(["outputs", 1, "name"], "HEADLESS-1"), "outputs[1].name")
        for bad in ("", "../etc", "a/b", ".hidden", "x" * 65, 5, None, "a b"):
            self.assertInvalid(broken(["outputs", 0, "name"], bad), "outputs[0].name")
        self.assertInvalid(broken(["outputs", 0, "layout"], "triangle"), "outputs[0].layout")
        self.assertInvalid(broken(["outputs", 0, "tiles"], "x"), "outputs[0].tiles")
        self.assertInvalid(broken(["outputs", 0, "extra"], 1), "outputs[0]")

    def test_tiles(self):
        for url in ("file:///etc/passwd", "javascript:alert(1)", "data:text/html,x", "http://127.0.0.1:7777/", 5):
            self.assertInvalid(broken(["outputs", 0, "tiles", 0, "url"], url), "outputs[0].tiles[0].url")
        for slot in (-1, 16, 1.0, "0", True, None):
            self.assertInvalid(broken(["outputs", 0, "tiles", 0, "slot"], slot), "outputs[0].tiles[0].slot")
        self.assertInvalid(broken(["outputs", 0, "tiles", 0, "x"], 1), "outputs[0].tiles[0]")
        self.assertInvalid(broken(["outputs", 0, "tiles", 0, "slot"], KeyError), "fehlende")
        many = [{"url": "https://a.example/", "slot": 0}] * 17
        self.assertInvalid(broken(["outputs", 0, "tiles"], many), "höchstens 16")

    def test_parse(self):
        self.assertEqual(schema.parse(json.dumps(VALID).encode()), VALID)
        for raw, msg in [
            (b"\xff\xfe", "UTF-8"),
            (b"{", "ungültiges JSON"),
            (b'{"version": 1, "version": 1, "outputs": []}', "doppelter Schlüssel"),
            (b" " * (64 * 1024 + 1), "zu groß"),
            ("text", "Bytes"),
        ]:
            with self.assertRaises(SchemaError) as e:
                schema.parse(raw)
            self.assertIn(msg, str(e.exception))


class Files(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self.tmp.name, "ws")
        self.ws = Workspaces(self.core, self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_list_load(self):
        self.open("https://a.example/")
        self.assertEqual(self.ws.save("arbeit"), {"saved": "arbeit"})
        path = os.path.join(self.dir, "arbeit.json")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.dir).st_mode), 0o700)
        self.assertEqual(self.ws.list(), ["arbeit"])
        self.core.close_tile(next(iter(self.core.tiles)))
        self.assertEqual(self.ws.load_saved("arbeit")["tiles"], 1)
        self.assertEqual([t.url for t in self.core.tiles.values()], ["https://a.example/"])

    def test_export_roundtrip(self):
        self.open("https://a.example/")
        self.open("https://b.example/")
        exp = self.ws.export()
        self.assertEqual(schema.validate(exp), exp)
        self.ws.load(exp)
        self.map_all()
        self.assertEqual(self.ws.export(), exp)

    def test_bad_names(self):
        for name in ("../x", "a/b", ".x", "", "x" * 65):
            with self.assertRaises(ApiError) as e:
                self.ws.save(name)
            self.assertEqual(e.exception.code, "bad_name")

    def test_invalid_file_rejected_and_state_unchanged(self):
        a = self.open("https://a.example/")
        os.makedirs(self.dir, mode=0o700)
        with open(os.path.join(self.dir, "kaputt.json"), "w") as f:
            json.dump(broken(["outputs", 0, "tiles", 0, "url"], "file:///etc/shadow"), f)
        with self.assertRaises(ApiError) as e:
            self.ws.load_saved("kaputt")
        self.assertEqual(e.exception.code, "bad_workspace")
        self.assertIn("outputs[0].tiles[0].url", e.exception.message)
        self.assertEqual(list(self.core.tiles), [a])  # nichts geschlossen

    def test_symlink_refused(self):
        os.makedirs(self.dir, mode=0o700)
        target = os.path.join(self.tmp.name, "fremd.json")
        with open(target, "w") as f:
            json.dump(VALID, f)
        os.symlink(target, os.path.join(self.dir, "link.json"))
        with self.assertRaises(ApiError) as e:
            self.ws.load_saved("link")
        self.assertEqual(e.exception.code, "bad_workspace")

    def test_missing(self):
        with self.assertRaises(ApiError) as e:
            self.ws.load_saved("gibtsnicht")
        self.assertEqual(e.exception.status, 404)


if __name__ == "__main__":
    unittest.main()
