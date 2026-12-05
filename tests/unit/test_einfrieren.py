"""Stromsparen S3: unsichtbare Web-Kacheln einfrieren, vor dem Zeigen auftauen (einfrieren.py, core, tiles)."""
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

from onehumanity_os import einfrieren as E
from onehumanity_os import tiles
from onehumanity_os.cgroups import KachelGruppe
from tests.unit.test_core import Base


class SchrittTest(unittest.TestCase):
    """Die reine Entscheidung je Kachel."""

    def test_sichtbar_nie(self):
        self.assertEqual(E.schritt(True, None, False, False, True, 100.0), (None, None))
        self.assertEqual(E.schritt(True, 10.0, False, False, True, 100.0), (None, None))   # Wartezeit vergessen

    def test_nach_30_s_einfrieren(self):
        seit, aktion = E.schritt(False, None, False, False, True, 100.0)
        self.assertEqual((seit, aktion), (100.0, None))                     # ab jetzt unsichtbar
        self.assertEqual(E.schritt(False, seit, False, False, True, 129.9), (100.0, None))
        self.assertEqual(E.schritt(False, seit, False, False, True, 130.0), (100.0, "einfrieren"))
        self.assertEqual(E.schritt(False, seit, False, True, True, 500.0), (100.0, None))  # bleibt eingefroren

    def test_nur_wenn_stromsparen_wirkt(self):
        self.assertEqual(E.schritt(False, 0.0, False, False, False, 999.0), (0.0, None))
        self.assertEqual(E.schritt(False, 0.0, False, True, False, 999.0), (0.0, "auftauen"))

    def test_medien_setzen_die_wartezeit_neu(self):
        self.assertEqual(E.schritt(False, 0.0, True, False, True, 999.0), (999.0, None))
        self.assertEqual(E.schritt(False, 0.0, True, True, True, 999.0), (999.0, "auftauen"))
        # nach dem Ton zählt die Wartezeit ab dem letzten Takt mit Ton, auch wenn die Kachel länger versteckt ist
        self.assertEqual(E.schritt(False, 999.0, False, False, True, 1000.0, zuletzt_sichtbar=10.0), (999.0, None))
        self.assertEqual(E.schritt(False, 999.0, False, False, True, 1029.0, zuletzt_sichtbar=10.0),
                         (999.0, "einfrieren"))

    def test_zuletzt_sichtbar_vom_kern(self):
        # eben versteckt: die Wartezeit zählt genau ab dem Verstecken, nicht erst ab dem nächsten Takt
        self.assertEqual(E.schritt(False, None, False, False, True, 100.6, zuletzt_sichtbar=100.0), (100.0, None))
        self.assertEqual(E.schritt(False, 100.0, False, False, True, 130.0, zuletzt_sichtbar=100.0),
                         (100.0, "einfrieren"))
        # kürzer als ein Takt sichtbar (der Takt hat es nie gesehen): die Wartezeit beginnt neu
        self.assertEqual(E.schritt(False, 50.0, False, False, True, 131.0, zuletzt_sichtbar=130.5), (130.5, None))

    def test_sichtbar_und_eingefroren_auftauen(self):
        self.assertEqual(E.schritt(True, 0.0, False, True, True, 999.0), (None, "auftauen"))

    def test_eigene_wartezeit(self):
        self.assertEqual(E.schritt(False, 0.0, False, False, True, 2.0, wartezeit=2.0), (0.0, "einfrieren"))


class Gruppe(KachelGruppe):
    """KachelGruppe mit festem Pfad (ohne laufende Nummer)."""

    def __init__(self, pfad):
        self.pfad = pfad
        self.gefroren = False


class MedienTest(unittest.TestCase):
    """Ton, Mikrofon und Kamera mit nachgebautem /proc/asound und /proc."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cg = os.path.join(self.tmp, "cg")
        self.web = os.path.join(self.cg, "system.slice", "x.service", "web")
        self.asound = os.path.join(self.tmp, "asound")
        self.proc = os.path.join(self.tmp, "proc")
        self.a = self.kachel("tile-t1.1", [101, 102])
        self.b = self.kachel("tile-t2.2", [201])
        self.prozess(9, "/system.slice/x.service/kern")          # Daemon in kern

    def kachel(self, name, pids):
        pfad = os.path.join(self.web, name)
        os.makedirs(pfad)
        with open(os.path.join(pfad, "cgroup.procs"), "w") as f:
            f.write("".join("%d\n" % p for p in pids))
        for p in pids:
            self.prozess(p, "/system.slice/x.service/web/" + name)
        return Gruppe(pfad)

    def prozess(self, pid, cgroup, fds=()):
        d = os.path.join(self.proc, str(pid))
        os.makedirs(os.path.join(d, "fd"), exist_ok=True)
        with open(os.path.join(d, "cgroup"), "w") as f:
            f.write("0::%s\n" % cgroup)
        for i, ziel in enumerate(fds):
            os.symlink(ziel, os.path.join(d, "fd", str(10 + i)))

    def strom(self, karte, pcm, text):
        d = os.path.join(self.asound, karte, pcm, "sub0")
        os.makedirs(d)
        with open(os.path.join(d, "status"), "w") as f:
            f.write(text)

    def medien(self):
        return E.medien_gruppen([self.a, self.b], asound=self.asound, proc=self.proc, cgroot=self.cg)

    def test_nichts(self):
        os.makedirs(self.asound)
        self.strom("card0", "pcm0p", "closed\n")
        self.strom("card0", "pcm0c", "no setup\n")              # geöffnet, aber nicht eingerichtet
        self.assertEqual(self.medien(), set())

    def test_wiedergabe_ueber_owner_pid(self):
        self.strom("card0", "pcm0p", "state: RUNNING\nowner_pid   : 102\ntrigger_time: 1.0\n")
        self.assertEqual(self.medien(), {self.a.pfad})

    def test_owner_pid_ist_ein_thread(self):
        # GStreamer öffnet ALSA in einem eigenen Thread: owner_pid ist dann eine Thread-ID, die cgroup.procs nicht
        # nennt; /proc/<tid>/cgroup kennt sie trotzdem
        self.prozess(205, "/system.slice/x.service/web/tile-t2.2")
        self.strom("card1", "pcm3p", "state: PAUSED\nowner_pid   : 205\n")
        self.assertEqual(self.medien(), {self.b.pfad})

    def test_mikrofon(self):
        self.strom("card0", "pcm0c", "state: RUNNING\nowner_pid   : 201\n")
        self.assertEqual(self.medien(), {self.b.pfad})

    def test_strom_eines_anderen_prozesses_zaehlt_nicht(self):
        self.strom("card0", "pcm0p", "state: RUNNING\nowner_pid   : 9\n")      # Daemon (kern)
        self.strom("card0", "pcm1p", "state: RUNNING\nowner_pid   : 777\n")    # gibt es nicht (mehr)
        self.assertEqual(self.medien(), set())

    def test_offenes_geraet_ueber_dmix(self):
        # dmix: mehrere Programme teilen einen Strom, /proc/asound nennt nur das erste
        self.strom("card0", "pcm0p", "state: RUNNING\nowner_pid   : 9\n")
        self.prozess(201, "/system.slice/x.service/web/tile-t2.2",
                     fds=["/dev/null", "socket:[1234]", "/dev/snd/controlC0", "/dev/snd/pcmC0D0p"])
        self.assertEqual(self.medien(), {self.b.pfad})

    def test_kamera(self):
        self.prozess(101, "/system.slice/x.service/web/tile-t1.1", fds=["/dev/video0"])
        self.assertEqual(self.medien(), {self.a.pfad})

    def test_steuergeraet_allein_zaehlt_nicht(self):
        self.prozess(101, "/system.slice/x.service/web/tile-t1.1",
                     fds=["/dev/snd/controlC0", "/dev/snd/seq", "/dev/videoX", "/dev/snd/pcmC0D0x"])
        self.assertEqual(self.medien(), set())

    def test_ohne_gruppen_nichts_lesen(self):
        self.assertEqual(E.medien_gruppen([], asound="/gibt/es/nicht"), set())


class GruppeEinfrierenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.web = os.path.join(self.tmp, "web")
        os.makedirs(self.web)

    def test_schreibt_freeze(self):
        g = KachelGruppe(self.web, "tile-t1")
        g.anlegen()
        datei = os.path.join(g.pfad, "cgroup.freeze")
        self.assertTrue(g.einfrieren(True))
        self.assertTrue(g.gefroren)
        with open(datei) as f:
            self.assertEqual(f.read(), "1")
        self.assertTrue(g.einfrieren(False))
        self.assertFalse(g.gefroren)
        with open(datei) as f:
            self.assertEqual(f.read(), "0")

    def test_kachel_schon_weg(self):
        g = KachelGruppe(self.web, "tile-t1")
        self.assertFalse(g.einfrieren(True))       # cgroup gibt es nicht: still, ohne Fehler
        self.assertFalse(g.gefroren)

    def test_pids(self):
        g = KachelGruppe(self.web, "tile-t1")
        self.assertEqual(g.pids(), [])
        g.anlegen()
        with open(os.path.join(g.pfad, "cgroup.procs"), "w") as f:
            f.write("12\n34\n")
        self.assertEqual(g.pids(), [12, 34])


class FalscheGruppe:
    def __init__(self, ereignisse, name):
        self.pfad = "/cg/web/" + name
        self.gefroren = False
        self.ereignisse = ereignisse

    def einfrieren(self, an):
        self.ereignisse.append(("einfrieren" if an else "auftauen", self.pfad))
        self.gefroren = bool(an)
        return True


class FalscherProzess:
    def __init__(self, ereignisse, name):
        self.key = name
        self.gruppe = FalscheGruppe(ereignisse, name)
        self.stopping = False


class FalscherKern:
    def __init__(self):
        self.lock = threading.RLock()
        self.kacheln = []            # [(tid, proc, sichtbar)] oder mit "zuletzt sichtbar" als viertem Wert

    def einfrier_kandidaten(self):
        return [k if len(k) == 4 else k + (None,) for k in self.kacheln]


class EinfriererTest(unittest.TestCase):
    def setUp(self):
        self.ereignisse = []
        self.jetzt = [1000.0]
        self.wirksam = [True]
        self.mit_medien = set()
        self.medien_aufrufe = []
        self.kern = FalscherKern()

        def medien(gruppen):
            self.medien_aufrufe.append(sorted(g.pfad for g in gruppen))
            return set(g.pfad for g in gruppen) & self.mit_medien

        self.e = E.Einfrierer(self.kern, lambda: self.wirksam[0], medien=medien, uhr=lambda: self.jetzt[0])
        self.p1 = FalscherProzess(self.ereignisse, "tile-t1")
        self.p2 = FalscherProzess(self.ereignisse, "tile-t2")

    def takt(self, nach=0.0):
        self.jetzt[0] += nach
        return self.e.takt()

    def test_unsichtbare_kachel_nach_30_s(self):
        self.kern.kacheln = [("t1", self.p1, False), ("t2", self.p2, True)]
        self.takt()
        self.takt(29.0)
        self.assertEqual(self.ereignisse, [])
        with self.assertLogs("onehumanity_os.einfrieren", "INFO") as logs:
            self.takt(1.0)
        self.assertEqual(self.ereignisse, [("einfrieren", "/cg/web/tile-t1")])
        self.assertIn("tile-t1 eingefroren (seit 30 s nicht sichtbar)", "\n".join(logs.output))
        self.takt(60.0)                                  # bleibt eingefroren, die sichtbare bleibt, wie sie ist
        self.assertEqual(len(self.ereignisse), 1)
        self.assertTrue(self.p1.gruppe.gefroren)
        self.assertFalse(self.p2.gruppe.gefroren)

    def test_ohne_stromsparen_nie_und_beim_abschalten_auftauen(self):
        self.kern.kacheln = [("t1", self.p1, False)]
        self.wirksam[0] = False
        self.assertFalse(self.takt())                    # langer Takt, solange es nicht wirkt
        self.takt(100.0)
        self.assertEqual(self.ereignisse, [])
        self.wirksam[0] = True
        self.assertTrue(self.takt(1.0))                  # schon 101 s unsichtbar: sofort einfrieren
        self.assertEqual(self.ereignisse, [("einfrieren", "/cg/web/tile-t1")])
        self.wirksam[0] = False
        with self.assertLogs("onehumanity_os.einfrieren", "INFO") as logs:
            self.takt(1.0)
        self.assertEqual(self.ereignisse[-1], ("auftauen", "/cg/web/tile-t1"))
        self.assertIn("aufgetaut (Stromsparen wirkt nicht mehr)", "\n".join(logs.output))

    def test_sichtbar_geworden_taut_der_takt_auf(self):
        # Sicherheitsnetz: eigentlich taut der Kern vor dem Zeigen auf
        self.kern.kacheln = [("t1", self.p1, False)]
        self.takt()
        self.takt(30.0)
        self.kern.kacheln = [("t1", self.p1, True)]
        self.takt(1.0)
        self.assertEqual(self.ereignisse[-1], ("auftauen", "/cg/web/tile-t1"))
        self.kern.kacheln = [("t1", self.p1, False)]    # wieder unsichtbar: die Wartezeit beginnt neu
        self.takt(1.0)
        self.takt(29.0)
        self.assertEqual(len(self.ereignisse), 2)
        self.takt(1.0)
        self.assertEqual(self.ereignisse[-1], ("einfrieren", "/cg/web/tile-t1"))

    def test_ton_schuetzt(self):
        self.kern.kacheln = [("t1", self.p1, False)]
        self.mit_medien = {self.p1.gruppe.pfad}
        for _ in range(20):
            self.takt(5.0)
        self.assertEqual(self.ereignisse, [])
        self.mit_medien = set()                          # Ton aus: 30 s nach dem letzten Takt mit Ton eingefroren
        self.takt(5.0)
        self.takt(24.0)
        self.assertEqual(self.ereignisse, [])
        self.takt(1.0)
        self.assertEqual(self.ereignisse, [("einfrieren", "/cg/web/tile-t1")])

    def test_ton_eben_erst_begonnen(self):
        # Zwischen zwei Prüfungen beginnt Ton: die Prüfung direkt vor dem Einfrieren findet ihn
        self.kern.kacheln = [("t1", self.p1, False)]
        self.takt()
        self.takt(29.0)
        self.mit_medien = {self.p1.gruppe.pfad}
        self.takt(1.0)
        self.assertEqual(self.ereignisse, [])
        self.assertEqual(self.medien_aufrufe[-1], ["/cg/web/tile-t1"])
        self.mit_medien = set()
        self.takt(5.0)                                   # Wartezeit zählt ab dem Fund direkt vor dem Einfrieren
        self.takt(24.0)
        self.assertEqual(self.ereignisse, [])
        self.takt(1.0)
        self.assertEqual(self.ereignisse, [("einfrieren", "/cg/web/tile-t1")])

    def test_medien_nur_fuer_unsichtbare_nicht_eingefrorene(self):
        self.kern.kacheln = [("t1", self.p1, False), ("t2", self.p2, True)]
        self.takt()
        self.assertEqual(self.medien_aufrufe, [["/cg/web/tile-t1"]])
        self.takt(1.0)
        self.assertEqual(len(self.medien_aufrufe), 1)    # alle 5 s, nicht in jedem Takt
        self.takt(29.0)                                  # Prüfung im Takt und direkt vor dem Einfrieren
        self.assertEqual(self.medien_aufrufe[1:], [["/cg/web/tile-t1"], ["/cg/web/tile-t1"]])
        self.takt(5.0)                                   # eingefroren und sichtbar: nichts mehr zu prüfen
        self.assertEqual(len(self.medien_aufrufe), 3)

    def test_inzwischen_geschlossen_sichtbar_oder_beim_beenden(self):
        aufrufe = [0]
        kandidaten = [("t1", self.p1, False), ("t2", self.p2, False)]

        def wechselnd():
            aufrufe[0] += 1
            if aufrufe[0] == 1:
                return [k + (None,) for k in kandidaten]
            return [("t2", self.p2, True, None)]         # t1 geschlossen, t2 eben sichtbar geworden
        self.kern.einfrier_kandidaten = wechselnd
        self.e._seit = {"t1": 0.0, "t2": 0.0}
        self.takt()
        self.assertEqual(self.ereignisse, [])
        # beim Beenden (stopping) nie einfrieren
        self.kern.einfrier_kandidaten = lambda: [("t1", self.p1, False, None)]
        self.p1.stopping = True
        self.takt(1.0)
        self.assertEqual(self.ereignisse, [])

    def test_neuer_prozess_derselben_kachel(self):
        # App neu gestartet: dieselbe Kachel-ID, anderer Prozess -> nichts am alten tun
        neu = FalscherProzess(self.ereignisse, "tile-t1-2")
        aufrufe = [0]

        def wechselnd():
            aufrufe[0] += 1
            return [("t1", self.p1 if aufrufe[0] == 1 else neu, False, None)]
        self.kern.einfrier_kandidaten = wechselnd
        self.e._seit = {"t1": 0.0}
        self.takt()
        self.assertEqual(self.ereignisse, [])

    def test_kurz_sichtbar_wartet_wieder_die_ganze_zeit(self):
        # VM-Befund 6.12.: Kachel eingefroren, zurückgewechselt (der Kern taut auf), nach 0,9 s wieder weg. Der Takt
        # hat sie nie sichtbar gesehen; ohne den Zeitpunkt vom Kern fror er sie sofort wieder ein.
        self.kern.kacheln = [("t1", self.p1, False)]
        self.takt()
        self.takt(30.0)
        self.assertTrue(self.p1.gruppe.gefroren)
        self.p1.gruppe.gefroren = False                  # der Kern taut vor dem Zeigen auf ...
        versteckt = self.jetzt[0] + 0.9                  # ... und versteckt sie 0,9 s später wieder
        self.kern.kacheln = [("t1", self.p1, False, versteckt)]
        self.takt(1.0)
        self.takt(28.0)
        self.assertEqual(len(self.ereignisse), 1)        # nicht sofort wieder eingefroren
        self.takt(1.0)                                   # 30 s nach dem Verstecken
        self.assertEqual(self.ereignisse[-1], ("einfrieren", "/cg/web/tile-t1"))

    def test_zwischendurch_sichtbar_gewesen(self):
        # Entscheidung gefallen, dann unter dem Lock: die Kachel war inzwischen kurz sichtbar -> nichts tun
        aufrufe = [0]

        def wechselnd():
            aufrufe[0] += 1
            return [("t1", self.p1, False, None if aufrufe[0] == 1 else 1000.5)]
        self.kern.einfrier_kandidaten = wechselnd
        self.e._seit = {"t1": 900.0}
        self.takt()
        self.assertEqual(self.ereignisse, [])

    def test_vergessene_kacheln(self):
        self.kern.kacheln = [("t1", self.p1, False)]
        self.takt()
        self.assertIn("t1", self.e._seit)
        self.kern.kacheln = []
        self.takt(1.0)
        self.assertEqual(self.e._seit, {})

    def test_stand_unbekannt(self):
        def kaputt():
            raise KeyError("wirksam")
        self.e.wirksam = kaputt
        self.kern.kacheln = [("t1", self.p1, False)]
        self.e._seit = {"t1": 0.0}
        with self.assertLogs("onehumanity_os.einfrieren", "WARNING"):
            self.assertFalse(self.takt())
        self.assertEqual(self.ereignisse, [])

    def test_lauf_endet_mit_halt(self):
        self.kern.kacheln = []
        self.e.starten()
        self.e.halt()
        self.assertTrue(self.e._halt.is_set())


class AuftauenTest(unittest.TestCase):
    def test_ohne_gruppe_nichts(self):
        self.assertFalse(E.auftauen(None, "x"))
        self.assertFalse(E.auftauen(object(), "x"))

    def test_nur_wenn_eingefroren(self):
        ereignisse = []
        p = FalscherProzess(ereignisse, "tile-t1")
        self.assertFalse(E.auftauen(p, "sichtbar"))
        p.gruppe.gefroren = True
        with self.assertLogs("onehumanity_os.einfrieren", "INFO") as logs:
            self.assertTrue(E.auftauen(p, "sichtbar"))
        self.assertEqual(ereignisse, [("auftauen", "/cg/web/tile-t1")])
        self.assertIn("tile-t1 aufgetaut (sichtbar)", logs.output[0])


class KernTest(Base):
    """Kern: wer gilt als sichtbar, und wann taut der Kern selbst auf (vor dem Zeigen, Bildschirm an)."""

    def setUp(self):
        self.ereignisse = []
        Base.setUp(self)
        alt_make = self.core.make_process

        def make(key, url, bg, on_exit, on_url=None, app=None):
            p = alt_make(key, url, bg, on_exit, on_url)
            p.gruppe = FalscheGruppe(self.ereignisse, key) if key.startswith("tile-") else None
            return p
        self.core.make_process = make
        alt_show = self.comp.show

        def show(win, rect, frame=False):
            self.ereignisse.append(("zeigen", win))
            alt_show(win, rect, frame)
        self.comp.show = show
        self.out = self.core._output_names()[0]

    def sichtbar(self):
        return dict((k[0], k[2]) for k in self.core.einfrier_kandidaten())

    def zuletzt(self, tid):
        return dict((k[0], k[3]) for k in self.core.einfrier_kandidaten())[tid]

    def drei_kacheln(self):
        # halves: zwei Felder; die dritte Kachel liegt auf Desktop 2 und hat den Fokus
        a, b, c = self.open("https://a.example/"), self.open("https://b.example/"), self.open("https://c.example/")
        return a, b, c

    def test_sichtbarkeit(self):
        a, b, c = self.drei_kacheln()
        self.assertEqual(self.sichtbar(), {a: False, b: False, c: True})
        self.core.gesperrt = True                        # Vorhang: nichts sichtbar
        self.assertEqual(self.sichtbar(), {a: False, b: False, c: False})
        self.core.gesperrt = False
        self.core.bildschirm_dunkel = True               # Bildschirm aus: nichts sichtbar
        self.assertEqual(self.sichtbar(), {a: False, b: False, c: False})

    def test_system_kacheln_nie(self):
        self.core.einstellungen_url = lambda: "http://127.0.0.1:7777/einstellungen.html#token=x"
        a = self.open("https://a.example/")
        s = self.core.open_tile(None, art="einstellungen")["id"]
        self.map_all()
        self.assertTrue(self.core.tiles[s].proc.key.startswith("sys-"))
        self.assertEqual(list(self.sichtbar()), [a])     # nur die Web-Kachel hat eine eigene cgroup

    def test_auftauen_vor_dem_zeigen(self):
        a, b, c = self.drei_kacheln()
        ta = self.core.tiles[a]
        ta.proc.gruppe.gefroren = True                   # eingefroren, während Desktop 2 sichtbar war
        del self.ereignisse[:]
        self.core.seite_wechseln(self.out, schritt=1)    # zurück zu Desktop 1
        auftauen = self.ereignisse.index(("auftauen", ta.proc.gruppe.pfad))
        zeigen = self.ereignisse.index(("zeigen", ta.win))
        self.assertLess(auftauen, zeigen)
        self.assertFalse(ta.proc.gruppe.gefroren)

    def test_ohne_umlegen_kein_schreiben(self):
        a = self.open("https://a.example/")
        del self.ereignisse[:]
        self.core._apply_all()                           # nichts geändert: keine Schreibzugriffe
        self.assertEqual([e for e in self.ereignisse if e[0] != "zeigen"], [])

    def test_bildschirm_an_taut_nur_sichtbare_auf(self):
        a, b, c = self.drei_kacheln()
        for tid in (a, b, c):
            self.core.tiles[tid].proc.gruppe.gefroren = True
        self.core.bildschirm_aus_s = 120
        self.core.on_aus()
        del self.ereignisse[:]
        self.core.on_wach()
        self.assertEqual(self.ereignisse, [("auftauen", self.core.tiles[c].proc.gruppe.pfad)])
        self.assertTrue(self.core.tiles[a].proc.gruppe.gefroren)    # Desktop 1 bleibt eingefroren

    def test_bildschirm_an_hinter_dem_vorhang_nichts(self):
        c = self.open("https://c.example/")
        self.core.tiles[c].proc.gruppe.gefroren = True
        self.core.bildschirm_aus_s = 120
        self.core.on_aus()
        self.core.gesperrt = True
        self.core.on_wach()
        self.assertTrue(self.core.tiles[c].proc.gruppe.gefroren)

    def test_verstecken_merkt_den_zeitpunkt(self):
        a = self.open("https://a.example/")
        self.assertIsNone(self.zuletzt(a))               # bisher immer sichtbar
        vorher = time.monotonic()
        self.open("https://b.example/")
        self.open("https://c.example/")                  # Desktop 2: a wird versteckt
        self.assertGreaterEqual(self.zuletzt(a), vorher)
        merk = self.zuletzt(a)
        self.core._apply_all()                           # versteckt bleiben ändert nichts
        self.assertEqual(self.zuletzt(a), merk)

    def test_bildschirm_aus_merkt_den_zeitpunkt(self):
        a = self.open("https://a.example/")
        self.core.bildschirm_aus_s = 120
        vorher = time.monotonic()
        self.core.on_aus()
        self.assertGreaterEqual(self.zuletzt(a), vorher)

    def test_beim_herunterfahren_keine_kandidaten(self):
        self.open("https://a.example/")
        self.core.shutting_down = True
        self.assertEqual(self.core.einfrier_kandidaten(), [])


class StopTautAufTest(unittest.TestCase):
    """tiles.WebviewProcess.stop: erst auftauen, sonst antwortet die Kachel weder aufs Schließen noch auf SIGTERM."""

    def test_stop_taut_sofort_auf(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        p = tiles.WebviewProcess("tile-t1", "https://a.example/", os.path.join(tmp, "profil"), {})
        ereignisse = []
        p.gruppe = FalscheGruppe(ereignisse, "tile-t1.1")
        p.gruppe.gefroren = True
        p.gruppe.toeten = lambda: ereignisse.append(("toeten", None))
        p.proc = mock.Mock(pid=4242)
        p.proc.wait.return_value = 0
        with mock.patch.object(tiles.os, "killpg"):
            p.stop(polite=2.0)
            self.assertEqual(ereignisse[0], ("auftauen", "/cg/web/tile-t1.1"))   # noch im Aufruf, vor allem anderen
            self.assertFalse(p.gruppe.gefroren)


if __name__ == "__main__":
    unittest.main()
