"""Tastenkürzel: keine Doppelbelegung, nur gültige Befehle, Super+Zahl frei für Arbeitsräume."""
import collections
import time
import unittest

from onehumanity_os import commands
from onehumanity_os.__main__ import bindings
from tests.unit.test_core import Base


def wait(f, timeout):
    ende = time.monotonic() + timeout
    while time.monotonic() < ende:
        if f():
            return True
        time.sleep(0.01)
    return f()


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
        # So ordnet der Daemon die Werte eines gedrückten Kürzels zu (commands.Tastenkuerzel)
        reg = commands.build(self.core, None, None)
        for keys, args in bindings():
            self.assertEqual(args[0], "befehl", keys)
            name, values = args[1], args[2:]
            reg.validate(name, commands.werte_zuordnen(reg, name, values))  # wirft bei ungültigen Parametern

    def test_werte_zuordnen(self):
        reg = commands.build(self.core, None, None)
        self.assertEqual(commands.werte_zuordnen(reg, "favorit.oeffnen", ["3"]), {"nummer": 3})
        self.assertEqual(commands.werte_zuordnen(reg, "kachel.verschieben", ["weiter"]), {"richtung": "weiter"})
        self.assertEqual(commands.werte_zuordnen(reg, "seite.weiter", []), {})
        for name, werte, code in (("kachel.schliessen", ["x"], "bad_params"), ("gibt.esnicht", [], "unknown_command")):
            with self.assertRaises(commands.ApiError) as cm:
                commands.werte_zuordnen(reg, name, werte)
            self.assertEqual(cm.exception.code, code)


class Ausfuehren(Base):
    """Kürzel führt der Daemon selbst aus, der Reihe nach in einem eigenen Thread (statt onectl je Tastendruck)."""

    def test_befehl_laeuft(self):
        reg = commands.build(self.core, None, None)
        k = commands.Tastenkuerzel(reg)
        self.assertEqual(k.ausfuehren(["befehl", "layout.setzen", "quarters"])["befehl"], "layout.setzen")
        self.assertEqual(self.core.snapshot()["outputs"][0]["layout"], "quarters")

    def test_fehler_nur_ins_journal(self):
        k = commands.Tastenkuerzel(commands.build(self.core, None, None))
        with self.assertLogs("onehumanity_os.commands", "INFO") as cm:
            for args in (["befehl", "gibt.esnicht"], ["befehl", "layout.setzen", "gibtesnicht"], ["befehl"], []):
                self.assertIsNone(k.ausfuehren(args))
        self.assertEqual(len(cm.output), 4)

    def test_reihenfolge_und_grenze(self):
        class Reg:
            def __init__(self):
                self.aufrufe = []

            def parameter(self, name):
                return []

            def call(self, name, args):
                self.aufrufe.append(name)
                return {"befehl": name}
        reg = Reg()
        k = commands.Tastenkuerzel(reg)
        namen = ["a.b%d" % i for i in range(commands.Tastenkuerzel.MAX_WARTEND)]
        for n in namen:
            k.melden(["befehl", n])
        with self.assertLogs("onehumanity_os.commands", "WARNING"):
            k.melden(["befehl", "zu.viel"])           # mehr warten nicht: fällt weg
        k.starten()
        self.assertTrue(wait(lambda: len(reg.aufrufe) == len(namen), 5), reg.aufrufe)
        time.sleep(0.05)
        self.assertEqual(reg.aufrufe, namen)          # der Reihe nach


if __name__ == "__main__":
    unittest.main()
