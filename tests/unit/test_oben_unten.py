"""Strg+Alt+↑/↓ und Super+↑/↓ (10.12., PLAN.md 3t): die aktive Kachel ins Feld direkt darüber bzw. darunter.

layout.nachbar ist eine reine Funktion; der Kern tauscht mit der Kachel dort (wie bei ←/→) oder zieht ins freie Feld.
Gibt es in der Richtung kein Feld (Hälften, Spalten, Einzelansicht), bleibt alles, wie es ist."""
import unittest

from onehumanity_os import commands
from onehumanity_os import layout as L
from onehumanity_os.__main__ import bindings
from tests.unit.test_core import Base


class Nachbar(unittest.TestCase):
    def test_viertel(self):
        # Felder: 0 oben links, 1 oben rechts, 2 unten links, 3 unten rechts
        self.assertEqual([L.nachbar("quarters", f, "unten") for f in range(4)], [2, 3, None, None])
        self.assertEqual([L.nachbar("quarters", f, "oben") for f in range(4)], [None, None, 0, 1])

    def test_ohne_zeilen_kein_nachbar(self):
        for lay in ("full", "halves", "thirds", "columns"):
            for f in range(L.slot_count(lay)):
                self.assertIsNone(L.nachbar(lay, f, "oben"), (lay, f))
                self.assertIsNone(L.nachbar(lay, f, "unten"), (lay, f))

    def test_eigenes_layout(self):
        try:
            # links hoch, rechts zwei übereinander
            L.registrieren("Test-Rechts-Zwei", [(0, 0, 6, 12), (6, 0, 6, 6), (6, 6, 6, 6)])
            self.assertEqual(L.nachbar("Test-Rechts-Zwei", 1, "unten"), 2)
            self.assertEqual(L.nachbar("Test-Rechts-Zwei", 2, "oben"), 1)
            self.assertIsNone(L.nachbar("Test-Rechts-Zwei", 0, "unten"))
            # oben zwei, unten eins über die ganze Breite: beide zeigen nach unten aufs breite Feld,
            # von dort nach oben das linke (gleich große Überschneidung)
            L.registrieren("Test-Unten-Breit", [(0, 0, 6, 6), (6, 0, 6, 6), (0, 6, 12, 6)])
            self.assertEqual([L.nachbar("Test-Unten-Breit", f, "unten") for f in range(3)], [2, 2, None])
            self.assertEqual(L.nachbar("Test-Unten-Breit", 2, "oben"), 0)
            # das nächste Feld gewinnt, nicht das größte: drei Zeilen übereinander
            L.registrieren("Test-Drei-Zeilen", [(0, 0, 12, 4), (0, 4, 12, 4), (0, 8, 12, 4)])
            self.assertEqual(L.nachbar("Test-Drei-Zeilen", 0, "unten"), 1)
            self.assertEqual(L.nachbar("Test-Drei-Zeilen", 2, "oben"), 1)
            # bei gleicher Entfernung die größere Überschneidung
            L.registrieren("Test-Versetzt", [(2, 0, 6, 6), (0, 6, 4, 6), (4, 6, 8, 6)])
            self.assertEqual(L.nachbar("Test-Versetzt", 0, "unten"), 2)
        finally:
            for n in ("Test-Rechts-Zwei", "Test-Unten-Breit", "Test-Drei-Zeilen", "Test-Versetzt"):
                if n in L.eigene():
                    L.entfernen(n)

    def test_ungueltig(self):
        with self.assertRaises(ValueError):
            L.nachbar("quarters", 4, "unten")
        with self.assertRaises(ValueError):
            L.nachbar("quarters", True, "unten")
        with self.assertRaises(ValueError):
            L.nachbar("quarters", 0, "links")
        with self.assertRaises(ValueError):
            L.nachbar("hexagon", 0, "oben")


class Kern(Base):
    def ids(self, n):
        return [self.open("https://%s.example/" % c) for c in "abcdefgh"[:n]]

    def felder(self):
        return {t["id"]: t["slot"] for t in self.core.snapshot()["outputs"][0]["tiles"]}

    def test_viertel_tauschen_und_freies_feld(self):
        self.core.set_layout("OUT-1", "quarters")
        a, b, c = self.ids(3)                                  # a 0, b 1, c 2; Feld 3 frei
        self.core.move_tile(a, direction="down")               # a tauscht mit c
        self.assertEqual(self.felder(), {a: 2, b: 1, c: 0})
        self.assertEqual(self.core.focused_tile, a)
        self.core.move_tile(b, direction="down")               # ins freie Feld darunter
        self.assertEqual(self.felder(), {a: 2, b: 3, c: 0})
        self.core.move_tile(a, direction="up")                 # zurück nach oben, c wieder unten
        self.assertEqual(self.felder(), {a: 0, b: 3, c: 2})
        self.core.move_tile(a, direction="up")                 # oben ist nichts mehr: bleibt
        self.assertEqual(self.felder(), {a: 0, b: 3, c: 2})
        # Rechtecke passen zu den Feldern: a oben links, b unten rechts
        self.assertEqual(self.rect(a)[:2], (0, 0))
        self.assertGreater(self.rect(b)[0], 0)
        self.assertGreater(self.rect(b)[1], 0)

    def test_haelften_bleibt(self):
        self.core.set_layout("OUT-1", "halves")
        a, b = self.ids(2)
        vorher = self.felder()
        for richtung in ("up", "down"):
            self.core.move_tile(a, direction=richtung)
            self.assertEqual(self.felder(), vorher, richtung)

    def test_mehrere_desktops(self):
        # Viertel mit fünf Kacheln: [a b c d] [e]; d (Feld 3) nach oben tauscht mit b (Feld 1)
        self.core.set_layout("OUT-1", "quarters")
        with self.ohne_wachsen():
            a, b, c, d, e = self.ids(5)
        self.core.seite_wechseln("OUT-1", nummer=1)
        self.core.move_tile(d, direction="up")
        seiten = [s["kacheln"] for s in self.core.snapshot()["outputs"][0]["seiten"]]
        self.assertEqual(seiten, [[a, d, c, b], [e]])
        # e liegt allein auf einem Desktop in der Einzelansicht: kein Feld darüber
        self.core.move_tile(e, direction="up")
        seiten = [s["kacheln"] for s in self.core.snapshot()["outputs"][0]["seiten"]]
        self.assertEqual(seiten, [[a, d, c, b], [e]])

    def test_befehl_und_tasten(self):
        reg = commands.build(self.core, None, None)
        self.core.set_layout("OUT-1", "quarters")
        a, b, c = self.ids(3)
        self.core._focus(self.core.tiles[c])
        reg.call("kachel.verschieben", {"richtung": "oben"})
        self.assertEqual(self.felder(), {a: 2, b: 1, c: 0})
        reg.call("kachel.verschieben", {"richtung": "unten"})
        self.assertEqual(self.felder(), {a: 0, b: 1, c: 2})
        b_ = dict(bindings())
        for mod in ("Mod4", "Ctrl+Alt"):
            self.assertEqual(b_[mod + "+Up"], ["befehl", "kachel.verschieben", "oben"])
            self.assertEqual(b_[mod + "+Down"], ["befehl", "kachel.verschieben", "unten"])


if __name__ == "__main__":
    unittest.main()
