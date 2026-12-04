"""Tastenkürzel: keine Doppelbelegung, nur gültige Befehle, Super+Zahl frei für Arbeitsräume."""
import collections
import unittest

from onehumanity_os import commands
from onehumanity_os.__main__ import bindings
from tests.unit.test_core import Base


class BindingsTest(Base):
    def test_keine_doppelbelegung(self):
        keys = [k.lower() for k, _ in bindings()]
        self.assertEqual([k for k, n in collections.Counter(keys).items() if n > 1], [])

    def test_super_zahl_bleibt_frei(self):
        keys = {k for k, _ in bindings()}
        for n in range(1, 10):
            self.assertNotIn("Mod4+%d" % n, keys)

    def test_favoriten_kuerzel(self):
        b = dict(bindings())
        for n in range(1, 10):
            self.assertEqual(b["Mod4+Shift+%d" % n], ["befehl", "favorit.oeffnen", str(n)])

    def test_nur_gueltige_befehle(self):
        reg = commands.build(self.core, None, None)
        for keys, args in bindings():
            self.assertEqual(args[0], "befehl", keys)
            name, values = args[1], args[2:]
            spec = [c for c in reg.list() if c["name"] == name]
            self.assertEqual(len(spec), 1, (keys, name))
            params = spec[0]["parameter"]
            parsed = {}
            for p, v in zip(params, values):
                parsed[p["name"]] = int(v) if p["typ"] == "zahl" else v
            self.assertLessEqual(len(values), len(params), keys)
            reg.validate(name, parsed)  # wirft bei ungültigen Parametern


if __name__ == "__main__":
    unittest.main()
