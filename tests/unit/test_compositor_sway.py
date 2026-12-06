"""Sway-Adapter ohne Sway: neue Fenster erscheinen nie in der Mitte (Befund vom 6.12.: sie "flogen" von dort an ihren
Platz). Sway legt sie per for_window sofort unsichtbar in den Scratchpad; show() zeigt und platziert in einem Befehl."""
import unittest

from onehumanity_os.compositor_sway import SwayCompositor
from onehumanity_os.sway_ipc import IpcError

PLATZ = "floating enable, border none, resize set 300 px 400 px, move absolute position 10 px 20 px"


class FakeIpc:
    def __init__(self, fehler=()):
        self.befehle = []
        self.fehler = list(fehler)      # je Aufruf: None oder Fehlertext von Sway

    def command(self, c):
        self.befehle.append(c)
        f = self.fehler.pop(0) if self.fehler else None
        if f:
            raise IpcError("Sway-Befehl fehlgeschlagen: %s: %s" % (c, f), [f])
        return [{"success": True}]


class Handler:
    def __init__(self):
        self.ereignisse = []

    def on_window_new(self, win, pid):
        self.ereignisse.append(("neu", win, pid))

    def on_window_close(self, win):
        self.ereignisse.append(("zu", win))

    def on_window_focus(self, win):
        self.ereignisse.append(("fokus", win))


def compositor(fehler=()):
    c = SwayCompositor("/nirgends", [], "/usr/local/bin/onectl")
    c.ipc = FakeIpc(fehler)
    return c


class NeueFenster(unittest.TestCase):
    def test_regel_legt_neue_fenster_in_den_scratchpad(self):
        zeilen = compositor().config_text().splitlines()
        self.assertIn("for_window [all] floating enable, border none, move scratchpad", zeilen)
        self.assertEqual([z for z in zeilen if z.startswith("for_window")],
                         ["for_window [all] floating enable, border none, move scratchpad"])

    def test_neues_fenster_gilt_als_versteckt(self):
        c, h = compositor(), Handler()
        c._fenster_ereignis({"change": "new", "container": {"id": 7, "pid": 1234}}, h)
        self.assertIn(7, c._hidden)
        self.assertEqual(h.ereignisse, [("neu", 7, 1234)])

    def test_fenster_ohne_pid_wird_nicht_gemeldet(self):
        c, h = compositor(), Handler()
        c._fenster_ereignis({"change": "new", "container": {"id": 8}}, h)
        self.assertEqual(h.ereignisse, [])
        self.assertNotIn(8, c._hidden)

    def test_erstes_zeigen_ist_ein_einziger_befehl(self):
        c, h = compositor(), Handler()
        c._fenster_ereignis({"change": "new", "container": {"id": 7, "pid": 1234}}, h)
        c.show(7, (10, 20, 300, 400))
        self.assertEqual(c.ipc.befehle, ["[con_id=7] scratchpad show, " + PLATZ])
        self.assertNotIn(7, c._hidden)

    def test_erstes_verstecken_schickt_nichts(self):
        # Suche und Sperr-Seite liegen nach dem Erscheinen versteckt bereit: sie sind es schon
        c, h = compositor(), Handler()
        c._fenster_ereignis({"change": "new", "container": {"id": 7, "pid": 1234}}, h)
        c.hide(7)
        self.assertEqual(c.ipc.befehle, [])

    def test_fokus_auf_verstecktes_fenster_nie(self):
        c, h = compositor(), Handler()
        c._fenster_ereignis({"change": "new", "container": {"id": 7, "pid": 1234}}, h)
        c.focus(7)
        self.assertEqual(c.ipc.befehle, [])
        c.show(7, (10, 20, 300, 400))
        c.focus(7)
        self.assertEqual(c.ipc.befehle[-1], "[con_id=7] focus")

    def test_schliessen_vergisst_das_fenster(self):
        c, h = compositor(), Handler()
        c._fenster_ereignis({"change": "new", "container": {"id": 7, "pid": 1234}}, h)
        c._fenster_ereignis({"change": "close", "container": {"id": 7}}, h)
        self.assertNotIn(7, c._hidden)
        self.assertEqual(h.ereignisse[-1], ("zu", 7))


class Zeigen(unittest.TestCase):
    def test_sichtbares_fenster_nur_platzieren(self):
        c = compositor()
        c.show(5, (10, 20, 300, 400))
        self.assertEqual(c.ipc.befehle, ["[con_id=5] " + PLATZ])

    def test_rahmen(self):
        c = compositor()
        c.show(5, (10, 20, 300, 400), frame=True)
        self.assertIn("border pixel 2", c.ipc.befehle[-1])

    def test_verstecken_und_wieder_zeigen(self):
        c = compositor()
        c.hide(5)
        self.assertEqual(c.ipc.befehle, ["[con_id=5] move scratchpad"])
        c.show(5, (10, 20, 300, 400))
        self.assertEqual(c.ipc.befehle[-1], "[con_id=5] scratchpad show, " + PLATZ)

    def test_sway_hatte_es_selbst_versteckt(self):
        # Der Daemon hielt es für sichtbar, Sway hatte es im Scratchpad: einmal zeigen und platzieren, in einem Befehl
        c = compositor(fehler=["Can't do that with a hidden scratchpad container"])
        c.show(5, (10, 20, 300, 400))
        self.assertEqual(c.ipc.befehle, ["[con_id=5] " + PLATZ, "[con_id=5] scratchpad show, " + PLATZ])
        self.assertNotIn(5, c._hidden)

    def test_sway_hatte_es_selbst_gezeigt(self):
        # Der Daemon hielt es für versteckt, scratchpad show hat es deshalb versteckt: noch einmal umschalten
        c = compositor(fehler=["Can't do that with a hidden scratchpad container"])
        c._hidden.add(5)
        c.show(5, (10, 20, 300, 400))
        self.assertEqual(c.ipc.befehle, ["[con_id=5] scratchpad show, " + PLATZ] * 2)
        self.assertNotIn(5, c._hidden)

    def test_anderer_fehler_wird_gemeldet(self):
        # Nur Sways Fehlertext zählt, nicht der Befehl (der enthält selbst "scratchpad")
        c = compositor(fehler=["No matching node."])
        c._hidden.add(5)
        with self.assertRaises(IpcError):
            c.show(5, (10, 20, 300, 400))
        self.assertEqual(len(c.ipc.befehle), 1)
        self.assertIn(5, c._hidden)


if __name__ == "__main__":
    unittest.main()
