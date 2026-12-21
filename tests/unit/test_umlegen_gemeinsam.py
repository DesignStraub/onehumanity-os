"""Ein Umlegen in einem Schritt (PLAN.md 3q): Der Kern legt alle Kacheln einer Ausgabe in einem gemeinsam()-Block an,
der Compositor wendet sie zusammen an (Sway: eine Transaktion). Vorher kam jedes Fenster einzeln nach dem vorigen; in
einer Aufnahme in Full HD sah man beim Wechsel von drei Spalten auf Viertel vier Zwischenbilder mit Lücken."""
import contextlib
import itertools
import unittest

from onehumanity_os.compositor import Compositor
from onehumanity_os.core import Core
from tests.unit.test_core import OUT1, Base, FakeComp, FakeProc


class BlockComp(FakeComp):
    """FakeComp, der mitschreibt, welche show()/hide() in welchem äußeren gemeinsam()-Block kamen."""

    def __init__(self, outputs):
        FakeComp.__init__(self, outputs)
        self.tiefe = 0
        self.bloecke = []       # je äußerem Block die Folge seiner Aufrufe
        self.ausserhalb = []    # show()/hide() ohne Block

    @contextlib.contextmanager
    def gemeinsam(self):
        self.tiefe += 1
        if self.tiefe == 1:
            self.bloecke.append([])
        try:
            yield
        finally:
            self.tiefe -= 1

    def _merken(self, art, win):
        (self.bloecke[-1] if self.tiefe else self.ausserhalb).append((art, win))

    def show(self, win, rect, frame=False, unsichtbar=False):
        self._merken("zeigen", win)
        FakeComp.show(self, win, rect, frame, unsichtbar)

    def hide(self, win):
        self._merken("verstecken", win)
        FakeComp.hide(self, win)


class UmlegenGemeinsam(Base):
    def setUp(self):
        self.comp = BlockComp([OUT1])
        self.procs = []
        self._win = itertools.count(1)

        def make(key, url, bg, on_exit, on_url=None):
            p = FakeProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p

        self.core = Core(self.comp, make, 7777, lambda o: "http://127.0.0.1:7777/#token=x&output=" + o)
        self.core.sync_outputs()
        self.map_all()

    def fenster(self, *tids):
        return [self.core.tiles[t].win for t in tids]

    def neu(self):
        """Ab hier mitschreiben."""
        self.comp.bloecke = []
        self.comp.ausserhalb = []

    def test_layoutwechsel_ein_block(self):
        a, b, c = (self.open("https://%s.example/" % x) for x in "abc")
        self.core.set_layout("OUT-1", "columns")
        self.neu()
        self.core.set_layout("OUT-1", "quarters")
        self.assertEqual(self.comp.ausserhalb, [])
        self.assertEqual(len(self.comp.bloecke), 1)
        self.assertEqual(sorted(w for art, w in self.comp.bloecke[0] if art == "zeigen"), sorted(self.fenster(a, b, c)))

    def test_desktopwechsel_zeigen_und_verstecken_im_selben_block(self):
        with self.ohne_wachsen():
            a, b, c = (self.open("https://%s.example/" % x) for x in "abc")    # Hälften: c auf Desktop 2
        self.neu()
        self.core.seite_wechseln("OUT-1", nummer=1)
        self.assertEqual(self.comp.ausserhalb, [])
        self.assertEqual(len(self.comp.bloecke), 1)
        folge = self.comp.bloecke[0]
        self.assertEqual(sorted(w for art, w in folge if art == "zeigen"), sorted(self.fenster(a, b)))
        self.assertEqual([w for art, w in folge if art == "verstecken"], self.fenster(c))
        # erst zeigen, dann verstecken (wie vorher; in Sway kommt jetzt beides in derselben Transaktion)
        self.assertEqual(folge[-1], ("verstecken", self.core.tiles[c].win))

    def test_neue_kachel_im_block(self):
        # Hälften: a liegt schon links, b kommt mit seinem Fenster rechts dazu
        a = self.open("https://a.example/")
        self.neu()
        b = self.open("https://b.example/")
        self.assertEqual([x for x in self.comp.ausserhalb if x[1] in self.fenster(a, b)], [])
        self.assertEqual([blk for blk in self.comp.bloecke if blk], [[("zeigen", self.core.tiles[b].win)]])


class OhneFaehigkeit(unittest.TestCase):
    def test_schnittstelle_ohne_gemeinsam_wirkt_sofort(self):
        # Ein Compositor ohne eigene Umsetzung: gemeinsam() ist ein leerer Kontext, show/hide wirken wie bisher
        with Compositor().gemeinsam():
            pass


if __name__ == "__main__":
    unittest.main()
