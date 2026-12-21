"""Tastenkürzel: keine Doppelbelegung, nur gültige Befehle, Super+Zahl frei für Arbeitsräume."""
import collections
import time
import unittest

from onehumanity_os import commands
from onehumanity_os.__main__ import bindings
from onehumanity_os.server import Api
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

    def test_layout_kuerzel(self):
        """Super+Strg+1 … 8 (Ersatz Strg+Alt): die Standard-Layouts der Reihe nach, Achtel seit 21.12. auf 7."""
        b = dict(bindings())
        namen = ["full", "halves", "thirds", "columns", "quarters", "sixths", "eighths", "ninths"]
        for n, name in enumerate(namen, 1):
            for mod in ("Mod4+Ctrl", "Ctrl+Alt"):
                self.assertEqual(b["%s+%d" % (mod, n)], ["befehl", "layout.setzen", name])
        self.assertNotIn("Mod4+Ctrl+9", b)

    def test_favoriten_kuerzel(self):
        b = dict(bindings())
        for n in range(1, 10):
            self.assertEqual(b["Mod4+Shift+%d" % n], ["befehl", "favorit.oeffnen", str(n)])

    def test_wischen_zurueck_und_vor(self):
        # Drei Finger nach rechts: zurück, nach links: vor (wie im Browser; zwei Finger scrollen die Seite)
        b = dict(bindings())
        self.assertEqual(b["swipe:3:right"], ["befehl", "kachel.zurueck"])
        self.assertEqual(b["swipe:3:left"], ["befehl", "kachel.vor"])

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
    """Kürzel führt der Daemon selbst aus, der Reihe nach in einem eigenen Thread (statt onectl je Tastendruck), mit
    denselben Prüfungen wie über den Unix-Socket (Api.handle, Rolle admin)."""

    def kuerzel(self, pfade=None):
        reg = commands.build(self.core, None, None)
        api = Api(self.core, None, reg)

        def handle(*a):
            if pfade is not None:
                pfade.append(a[1])
            return api.handle(*a)
        return commands.Tastenkuerzel(reg, handle)

    def layout(self):
        return self.core.snapshot()["outputs"][0]["layout"]

    def test_befehl_laeuft(self):
        st, r = self.kuerzel().ausfuehren(["befehl", "layout.setzen", "quarters"])
        self.assertEqual((st, r["befehl"]), (200, "layout.setzen"))
        self.assertEqual(self.layout(), "quarters")

    def test_gesperrt_aendert_nichts(self):
        """Wie CLI und Leiste: Gesperrt bekommt ein Kürzel 423 (vorher über onectl und den Socket genauso)."""
        k, vorher = self.kuerzel(), self.layout()
        self.core.gesperrt = True
        with self.assertLogs("onehumanity_os.commands", "INFO") as cm:
            st, r = k.ausfuehren(["befehl", "layout.setzen", "quarters"])
        self.assertEqual((st, r["error"]["code"]), (423, "locked"))
        self.assertEqual(self.layout(), vorher)
        self.assertIn("423 locked", cm.output[0])

    def test_einrichtung_aendert_nichts(self):
        k, vorher = self.kuerzel(), self.layout()
        self.core.einrichtung = True
        with self.assertLogs("onehumanity_os.commands", "INFO"):
            st, r = k.ausfuehren(["befehl", "layout.setzen", "quarters"])
        self.assertEqual((st, r["error"]["code"]), (423, "setup_running"))
        self.assertEqual(self.layout(), vorher)

    def test_fehler_nur_ins_journal(self):
        pfade = []
        k = self.kuerzel(pfade)
        with self.assertLogs("onehumanity_os.commands", "INFO") as cm:
            for args in (["befehl", "gibt.esnicht"], ["befehl", "layout.setzen", "gibtesnicht"],
                         ["befehl", "layout.setzen/../x"], ["befehl"], []):
                r = k.ausfuehren(args)
                self.assertTrue(r is None or r[0] == 400, r)
        self.assertEqual(len(cm.output), 5)
        self.assertEqual(pfade, ["/api/befehle/layout.setzen"])     # nur Namen aus der Registry erreichen handle

    def test_reihenfolge_und_grenze(self):
        class Reg:
            def parameter(self, name):
                return []
        aufrufe = []

        def handle(method, path, query, body):
            aufrufe.append(path[len("/api/befehle/"):])
            return 200, {"befehl": aufrufe[-1]}
        k = commands.Tastenkuerzel(Reg(), handle)
        namen = ["a.b%d" % i for i in range(commands.Tastenkuerzel.MAX_WARTEND)]
        for n in namen:
            k.melden(["befehl", n])
        with self.assertLogs("onehumanity_os.commands", "WARNING"):
            k.melden(["befehl", "zu.viel"])           # mehr warten nicht: fällt weg
        k.starten()
        self.assertTrue(wait(lambda: len(aufrufe) == len(namen), 5), aufrufe)
        time.sleep(0.05)
        self.assertEqual(aufrufe, namen)              # der Reihe nach


if __name__ == "__main__":
    unittest.main()
