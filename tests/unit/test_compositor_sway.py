"""Sway-Adapter ohne Sway: neue Fenster erscheinen nie in der Mitte (Befund vom 6.12.: sie "flogen" von dort an ihren
Platz). Sway legt sie per for_window sofort unsichtbar in den Scratchpad; show() zeigt und platziert in einem Befehl."""
import os
import threading
import unittest
from unittest import mock

from onehumanity_os import compositor_sway as CS
from onehumanity_os.compositor_sway import SwayCompositor
from onehumanity_os.sway_ipc import IpcError

PLATZ = "floating enable, border none, opacity 1, resize set 300 px 400 px, move absolute position 10 px 20 px"


class FakeIpc:
    def __init__(self, fehler=()):
        self.befehle = []
        self.fehler = list(fehler)      # je Aufruf: None oder Fehlertext von Sway
        self.fokus = None               # con_id des fokussierten Fensters in get_tree (None: Arbeitsbereich)
        self.fenster = [3, 4, 5]        # Fenster im Baum
        self.versteckt = set()          # ... davon im Scratchpad (Arbeitsbereich __i3_scratch)

    def get_tree(self):
        def fenster(i):
            return {"id": i, "type": "floating_con", "pid": 1000 + i, "focused": i == self.fokus, "nodes": [],
                    "floating_nodes": [], "rect": {"x": 0, "y": 0, "width": 10, "height": 10}}
        ws = {"id": 2, "type": "workspace", "name": "1", "focused": self.fokus is None, "nodes": [],
              "floating_nodes": [fenster(i) for i in self.fenster if i not in self.versteckt]}
        scratch = {"id": 6, "type": "workspace", "name": "__i3_scratch", "nodes": [],
                   "floating_nodes": [fenster(i) for i in self.fenster if i in self.versteckt]}
        return {"id": 1, "type": "root", "floating_nodes": [],
                "nodes": [{"id": 8, "type": "output", "name": "__i3", "nodes": [scratch], "floating_nodes": []},
                          {"id": 9, "type": "output", "nodes": [ws], "floating_nodes": []}]}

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
    c = SwayCompositor("/nirgends", [])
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


R = (10, 20, 300, 400)
PLATZ_RAHMEN = PLATZ.replace("border none", "border pixel 2")


class Gemeinsam(unittest.TestCase):
    """Ein Umlegen als ein Sway-Befehl (PLAN.md 3q): Sway wendet ihn als eine Transaktion an und zeigt den neuen Stand
    in einem Schritt. Einzeln kam jedes Fenster nach dem vorigen, dazwischen sah man Lücken."""

    def test_ein_befehl_am_ende(self):
        c = compositor()
        c._hidden.add(4)
        with c.gemeinsam():
            c.show(4, R)
            c.show(5, R, frame=True)
            c.hide(3)
            c.hide(4)               # erst gezeigt, dann doch versteckt: in derselben Reihenfolge
            self.assertEqual(c.ipc.befehle, [])
        self.assertEqual(c.ipc.befehle, ["[con_id=4] scratchpad show, " + PLATZ + "; [con_id=5] " + PLATZ_RAHMEN +
                                         "; [con_id=3] move scratchpad; [con_id=4] move scratchpad"])
        self.assertEqual(c._hidden, {3, 4})
        self.assertIsNone(c._stapel.liste)

    def test_leer_sendet_nichts(self):
        c = compositor()
        with c.gemeinsam():
            c.hide(3)
            c.hide(3)
        self.assertEqual(c.ipc.befehle, ["[con_id=3] move scratchpad"])
        with c.gemeinsam():
            c.hide(3)               # schon versteckt
        self.assertEqual(len(c.ipc.befehle), 1)

    def test_verschachtelt_sendet_der_aeussere(self):
        c = compositor()
        with c.gemeinsam():
            c.show(5, R)
            with c.gemeinsam():
                c.hide(3)
            self.assertEqual(c.ipc.befehle, [])
        self.assertEqual(c.ipc.befehle, ["[con_id=5] " + PLATZ + "; [con_id=3] move scratchpad"])

    def test_fokus_und_schliessen_nach_dem_bisherigen(self):
        c = compositor()
        with c.gemeinsam():
            c.show(5, R)
            c.focus(4)
            c.hide(3)
            c.close(5)
        self.assertEqual(c.ipc.befehle, ["[con_id=5] " + PLATZ, "[con_id=4] focus", "[con_id=3] move scratchpad",
                                         "[con_id=5] kill"])

    def test_fenster_ohne_fokus_einzeln(self):
        c, h = hinweis()
        c._hidden.add(5)
        with c.gemeinsam():
            c.show(5, R)
            c.show(7, R)            # Hinweis: eigener Befehl, die Fokus-Ereignisse folgen direkt darauf
            c.hide(3)
        self.assertEqual(c.ipc.befehle, ["no_focus [pid=4321]", "[con_id=5] scratchpad show, " + PLATZ,
                                         "[con_id=7] " + ZEIGEN_OHNE_FOKUS, "[con_id=3] move scratchpad"])
        self.assertEqual(c._schlucken, [7, 4])

    def test_fehler_einzeln_nachholen(self):
        # Der Daemon hielt 4 für sichtbar, Sway hatte es im Scratchpad: Sway bricht den Befehl ab. Der Stand kommt aus
        # dem Baum, dann jedes Fenster einzeln; 6 ist inzwischen geschlossen.
        c = compositor(fehler=["Can't change floating on hidden scratchpad container"])
        c.ipc.versteckt = {4}
        with c.gemeinsam():
            c.show(4, R)
            c.show(6, R)
            c.hide(3)
        self.assertEqual(c.ipc.befehle[1:], ["[con_id=4] scratchpad show, " + PLATZ, "[con_id=3] move scratchpad"])
        self.assertEqual(c._hidden, {3})

    def test_fehler_beim_nachholen_kommt_nach_den_uebrigen(self):
        c = compositor(fehler=["No matching node.", "No matching node."])
        with self.assertRaises(IpcError):
            with c.gemeinsam():
                c.show(5, R)
                c.hide(3)
        self.assertEqual(c.ipc.befehle[1:], ["[con_id=5] " + PLATZ, "[con_id=3] move scratchpad"])
        self.assertEqual(c._hidden, {3})

    def test_fehler_im_block_sendet_das_bisherige(self):
        c = compositor()
        with self.assertRaises(RuntimeError):
            with c.gemeinsam():
                c.show(5, R)
                raise RuntimeError("Fehler im Daemon")
        self.assertEqual(c.ipc.befehle, ["[con_id=5] " + PLATZ])
        self.assertIsNone(c._stapel.liste)

    def test_anderer_thread_sofort(self):
        c = compositor()
        with c.gemeinsam():
            c.show(5, R)
            t = threading.Thread(target=c.show, args=(3, R))
            t.start()
            t.join()
            self.assertEqual(c.ipc.befehle, ["[con_id=3] " + PLATZ])
        self.assertEqual(c.ipc.befehle[-1], "[con_id=5] " + PLATZ)


ZEIGEN_OHNE_FOKUS = "move container to workspace current, " + PLATZ


def hinweis(fokus=4):
    """Compositor mit dem Fenster 7 eines Prozesses ohne Fokus (kein_fokus wie beim Hinweis), Fokus auf fokus."""
    c, h = compositor(), Handler()
    c.ipc.fokus = fokus
    c.kein_fokus(4321)
    c._fenster_ereignis({"change": "new", "container": {"id": 7, "pid": 4321}}, h)
    return c, h


def fokus(c, h, win):
    c._fenster_ereignis({"change": "focus", "container": {"id": win}}, h)


class OhneFokus(unittest.TestCase):
    """Hinweis „Was ist neu?“ (Befund vom 6.12.): scratchpad show gibt jedem Fenster den Fokus, die Kachel verlor das
    Tippen. Fenster eines Prozesses ohne Fokus zeigt show() mit move container to workspace current: Sway gibt den
    Fokus im selben Befehl zurück und hebt die Kachel dabei nicht über den Hinweis."""

    def test_zeigen_ohne_scratchpad_show(self):
        c, h = hinweis()
        c.show(7, (10, 20, 300, 400))
        self.assertEqual(c.ipc.befehle, ["no_focus [pid=4321]", "[con_id=7] " + ZEIGEN_OHNE_FOKUS])
        self.assertNotIn(7, c._hidden)

    def test_eigene_fokus_ereignisse_sieht_der_daemon_nicht(self):
        c, h = hinweis(fokus=4)
        c.show(7, (10, 20, 300, 400))
        fokus(c, h, 7)                      # Sway: erst der Hinweis (root_scratchpad_show) ...
        fokus(c, h, 4)                      # ... dann zurück an die Kachel
        self.assertEqual(h.ereignisse, [("neu", 7, 4321)])
        fokus(c, h, 5)                      # danach wieder alles
        self.assertEqual(h.ereignisse[-1], ("fokus", 5))

    def test_aeltere_ereignisse_davor_gehen_durch(self):
        # Ein Fokuswechsel kurz vor dem Zeigen, dessen Ereignis noch unterwegs war
        c, h = hinweis(fokus=4)
        c.show(7, (10, 20, 300, 400))
        fokus(c, h, 4)
        fokus(c, h, 7)
        fokus(c, h, 4)
        self.assertEqual(h.ereignisse[1:], [("fokus", 4)])

    def test_klick_genau_dazwischen(self):
        # Statt der Kachel kommt ein anderes Fenster: die Erwartung gilt nicht mehr, alles geht durch
        c, h = hinweis(fokus=4)
        c.show(7, (10, 20, 300, 400))
        fokus(c, h, 7)
        fokus(c, h, 5)
        fokus(c, h, 4)
        self.assertEqual(h.ereignisse[1:], [("fokus", 5), ("fokus", 4)])

    def test_ohne_fokussiertes_fenster(self):
        # Fokus auf dem leeren Arbeitsbereich: Sway meldet nur den Hinweis selbst
        c, h = hinweis(fokus=None)
        c.show(7, (10, 20, 300, 400))
        fokus(c, h, 7)
        fokus(c, h, 5)
        self.assertEqual(h.ereignisse[1:], [("fokus", 5)])

    def test_erwartung_verfaellt(self):
        c, h = hinweis(fokus=4)
        c.show(7, (10, 20, 300, 400))
        c._schlucken_bis = 0.0
        fokus(c, h, 7)
        self.assertEqual(h.ereignisse[1:], [("fokus", 7)])

    def test_fehler_vergisst_die_erwartung(self):
        c, h = hinweis(fokus=4)
        c.ipc.fehler = ["No matching node."]
        with self.assertRaises(IpcError):
            c.show(7, (10, 20, 300, 400))
        fokus(c, h, 7)
        self.assertEqual(h.ereignisse[1:], [("fokus", 7)])

    def test_sichtbar_nur_platzieren(self):
        c, h = hinweis()
        c.show(7, (10, 20, 300, 400))
        c.show(7, (10, 20, 300, 400))
        self.assertEqual(c.ipc.befehle[-1], "[con_id=7] " + PLATZ)

    def test_sway_hatte_es_versteckt(self):
        c, h = hinweis()
        c.show(7, (10, 20, 300, 400))
        c.ipc.fehler = ["Can't do that with a hidden scratchpad container"]
        c.show(7, (10, 20, 300, 400))
        self.assertEqual(c.ipc.befehle[-2:], ["[con_id=7] " + PLATZ, "[con_id=7] " + ZEIGEN_OHNE_FOKUS])

    def test_andere_fenster_wie_bisher(self):
        c, h = hinweis()
        c._fenster_ereignis({"change": "new", "container": {"id": 8, "pid": 1234}}, h)
        c.show(8, (10, 20, 300, 400))
        self.assertEqual(c.ipc.befehle[-1], "[con_id=8] scratchpad show, " + PLATZ)
        fokus(c, h, 8)
        self.assertEqual(h.ereignisse[-1], ("fokus", 8))

    def test_schliessen_vergisst_das_fenster(self):
        c, h = hinweis()
        c._fenster_ereignis({"change": "close", "container": {"id": 7}}, h)
        self.assertNotIn(7, c._ohne_fokus)



class Tastenkuerzel(unittest.TestCase):
    """Seit 7.12. startet ein Kürzel keinen Prozess mehr: Sway meldet es per IPC (nop), der Daemon führt aus."""

    class Melder:
        def __init__(self):
            self.ereignisse = []

        def on_shortcut(self, args):
            self.ereignisse.append(("kuerzel", args))

        def on_drag_start(self):
            self.ereignisse.append(("ziehen",))

    def test_config_nur_nop(self):
        c = SwayCompositor("/nirgends", [("Mod4+Tab", ["befehl", "seite.weiter"]),
                                         ("--release Super_L", ["befehl", "suche.umschalten"]),
                                         ("Mod4+Shift+3", ["befehl", "favorit.oeffnen", "3"])])
        zeilen = c.config_text().splitlines()
        self.assertIn("bindsym Mod4+Tab nop onehumanity-befehl befehl seite.weiter", zeilen)
        self.assertIn("bindsym --release Super_L nop onehumanity-befehl befehl suche.umschalten", zeilen)
        self.assertIn("bindsym Mod4+Shift+3 nop onehumanity-befehl befehl favorit.oeffnen 3", zeilen)
        self.assertEqual([z for z in zeilen if "exec" in z.split()], [])          # kein Prozess, keine Shell

    def test_gesten(self):
        # Wischen mit drei Fingern (PLAN.md 3n): bindgesture, gemeldet wie ein Tastenkürzel
        c = SwayCompositor("/nirgends", [("swipe:3:right", ["befehl", "kachel.zurueck"]),
                                         ("swipe:3:left", ["befehl", "kachel.vor"])])
        zeilen = c.config_text().splitlines()
        self.assertIn("bindgesture swipe:3:right nop onehumanity-befehl befehl kachel.zurueck", zeilen)
        self.assertIn("bindgesture swipe:3:left nop onehumanity-befehl befehl kachel.vor", zeilen)
        self.assertEqual([z for z in zeilen if z.startswith("bindsym swipe")], [])

    def test_ungueltige_kuerzel_abgelehnt(self):
        for keys, args in (("Mod4+Tab; exec foot", ["befehl", "x.y"]), ("Mod4+a", ["befehl", "x.y; exec foot"]),
                           ("Mod4+a", ["befehl", "a b"]), ("swipe:3:right; exec foot", ["befehl", "x.y"]),
                           ("swipe:2:right", ["befehl", "x.y"]), ("pinch:3:inward", ["befehl", "x.y"]),
                           ("swipe:3:right", ["befehl", "x.y; exec foot"])):
            with self.assertRaises(ValueError, msg=(keys, args)):
                SwayCompositor("/nirgends", [(keys, args)]).config_text()

    def test_ereignis(self):
        m = self.Melder()
        for befehl in ("nop onehumanity-befehl befehl seite.weiter", "nop onehumanity-ziehen",
                       "nop onehumanity-befehl befehl favorit.oeffnen 3", "nop onehumanity-befehl", "nop anderes x",
                       "exec onectl befehl seite.weiter", ""):
            SwayCompositor._belegung({"change": "run", "binding": {"command": befehl}}, m)
        SwayCompositor._belegung({"change": "run"}, m)
        self.assertEqual(m.ereignisse, [("kuerzel", ["befehl", "seite.weiter"]), ("ziehen",),
                                        ("kuerzel", ["befehl", "favorit.oeffnen", "3"])])



class Meldungen(unittest.TestCase):
    """Scheitert der Kern an einer Meldung, sieht er die nächste trotzdem. Vorher hielt er Sway danach für beendet und
    sah keine Fenster mehr (9.12. in der VM: Ein Programm mit zwei Fenstern endete, "No matching node")."""

    class Kern(Handler):
        def __init__(self, scheitert_an=()):
            Handler.__init__(self)
            self.scheitert_an = set(scheitert_an)

        def on_window_close(self, win):
            Handler.on_window_close(self, win)
            if win in self.scheitert_an:
                raise IpcError("Sway-Befehl fehlgeschlagen: [con_id=%d] move scratchpad: No matching node." % win,
                               ["No matching node."])

        def on_outputs_changed(self):
            self.ereignisse.append(("ausgaben",))

        def on_shutdown(self):
            self.ereignisse.append(("ende",))

    def lauf(self, meldungen, kern, ende=None):
        class Verbindung:
            def __init__(self, pfad):
                pass

            def subscribe(self, arten):
                for m in meldungen:
                    yield m
                if ende is not None:
                    raise ende

            def close(self):
                pass
        with mock.patch.object(CS, "SwayIPC", Verbindung):
            compositor().run_events(kern)
        return kern.ereignisse

    def test_fehler_des_kerns_beendet_nichts(self):
        kern = self.Kern(scheitert_an=[14])
        meldungen = [("window", {"change": "close", "container": {"id": 14}}),
                     ("window", {"change": "new", "container": {"id": 15, "pid": 77}}),
                     ("output", {})]
        with self.assertLogs("onehumanity_os.compositor_sway", "ERROR"):
            e = self.lauf(meldungen, kern, ende=OSError("Sway ist weg"))
        self.assertEqual(e, [("zu", 14), ("neu", 15, 77), ("ausgaben",), ("ende",)])

    def test_sway_endet(self):
        kern = self.Kern()
        e = self.lauf([("shutdown", {}), ("window", {"change": "close", "container": {"id": 3}})], kern)
        self.assertEqual(e, [("ende",)])
        e = self.lauf([("window", {"change": "close", "container": {"id": 3}})], self.Kern(),
                      ende=IpcError("Verbindung zu"))
        self.assertEqual(e, [("zu", 3), ("ende",)])

class Bildtakt(unittest.TestCase):
    """VM ohne Bildtakt (PLAN.md 3ze): virtio-gpu erkennen, Sway taktet, Ausgabe mit höchstens 60 Hz."""

    def drm(self, karten):
        import tempfile
        d = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, d)
        for name, (hersteller, geraet) in karten.items():
            os.makedirs(os.path.join(d, name, "device"))
            with open(os.path.join(d, name, "device", "vendor"), "w") as f:
                f.write(hersteller + "\n")
            with open(os.path.join(d, name, "device", "device"), "w") as f:
                f.write(geraet + "\n")
        os.makedirs(os.path.join(d, "card0-Virtual-1"))      # Anschluss, keine Karte
        return d

    def test_virtio_gpu_erkannt(self):
        self.assertTrue(CS.virtuelle_grafik(self.drm({"card0": ("0x1af4", "0x1050")})))
        self.assertFalse(CS.virtuelle_grafik(self.drm({"card0": ("0x8086", "0x46a6")})))     # Intel
        self.assertFalse(CS.virtuelle_grafik(self.drm({"card0": ("0x1af4", "0x1041")})))     # virtio-net, keine Grafik
        self.assertTrue(CS.virtuelle_grafik(self.drm({"card0": ("0x8086", "0x46a6"), "card1": ("0x1af4", "0x1050")})))
        self.assertFalse(CS.virtuelle_grafik("/nirgends"))

    def test_modus_hoechstens(self):
        modi = [(1920, 1080, 50000), (1920, 1080, 60000), (1920, 1080, 74998), (3840, 2160, 59940),
                (3840, 2160, 60000), (3840, 2160, 144000)]
        self.assertEqual(CS.modus_hoechstens((1920, 1080, 74998), modi), (1920, 1080, 60000))
        self.assertEqual(CS.modus_hoechstens((3840, 2160, 144000), modi), (3840, 2160, 60000))
        self.assertIsNone(CS.modus_hoechstens((1920, 1080, 60000), modi))                  # schon im Rahmen
        self.assertIsNone(CS.modus_hoechstens((3840, 2160, 59940), modi))
        self.assertIsNone(CS.modus_hoechstens((2560, 1440, 75000), modi))                  # nichts Passendes
        self.assertEqual(CS.modus_hoechstens((3840, 2160, 144000), [(3840, 2160, 59940), (3840, 2160, 144000)]),
                         (3840, 2160, 59940))

    def test_konfiguration_nur_auf_virtio_gpu(self):
        vm = self.drm({"card0": ("0x1af4", "0x1050")})
        self.assertIn("output * max_render_time 1", SwayCompositor("/nirgends", [], drm=vm).config_text().splitlines())
        self.assertNotIn("max_render_time", SwayCompositor("/nirgends", [], drm=self.drm({"card0": ("0x8086", "0x46a6")})).config_text())
        self.assertNotIn("max_render_time", SwayCompositor("/nirgends", [], headless=True, drm=vm).config_text())

    def ausgabe(self, refresh, name="Virtual-1"):
        return {"name": name, "active": True, "focused": True, "rect": {"x": 0, "y": 0, "width": 1920, "height": 1080},
                "current_mode": {"width": 1920, "height": 1080, "refresh": refresh},
                "modes": [{"width": 1920, "height": 1080, "refresh": r} for r in (50000, 60000, 74998)]}

    def compositor(self, ausgaben, vm=True):
        c = SwayCompositor("/nirgends", [], drm=self.drm({"card0": ("0x1af4", "0x1050") if vm else ("0x8086", "1")}))
        c.ipc = FakeIpc()
        c.ipc.get_outputs = lambda: ausgaben
        return c

    def test_ausgabe_bekommt_60_hz(self):
        c = self.compositor([self.ausgabe(74998)])
        self.assertEqual([o.name for o in c.outputs()], ["Virtual-1"])
        self.assertEqual(c.ipc.befehle, ["output Virtual-1 mode 1920x1080@60.000Hz"])

    def test_im_rahmen_ohne_vm_oder_seltsamer_name_nichts(self):
        for c in (self.compositor([self.ausgabe(60000)]), self.compositor([self.ausgabe(74998)], vm=False),
                  self.compositor([self.ausgabe(74998, name="X; exec foot")])):
            c.outputs()
            self.assertEqual(c.ipc.befehle, [])

    def test_nur_ein_versuch_je_fall(self):
        # Übernimmt Sway den Modus nicht, meldet sich die Ausgabe weiter mit 75 Hz: kein zweiter Befehl (keine Schleife)
        c = self.compositor([self.ausgabe(74998)])
        c.outputs()
        c.outputs()
        self.assertEqual(c.ipc.befehle, ["output Virtual-1 mode 1920x1080@60.000Hz"])

    def test_fehler_von_sway_bricht_nichts_ab(self):
        c = self.compositor([self.ausgabe(74998)])
        c.ipc.fehler = ["Unknown mode"]
        self.assertEqual([o.name for o in c.outputs()], ["Virtual-1"])


if __name__ == "__main__":
    unittest.main()
