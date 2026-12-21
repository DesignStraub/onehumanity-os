"""Einrichtung beim ersten Start (Schritt 10): reine Funktionen, Merker, Vorhang im Kern, API (Rolle, 423), Befehle.
Schein-Compositor wie test_core; die API läuft als echter Server auf 127.0.0.1."""
import http.client
import itertools
import json
import os
import shutil
import stat
import tempfile
import threading
import unittest

from onehumanity_os import commands
from onehumanity_os import einrichtung as EIN
from onehumanity_os import sperre as SP
from onehumanity_os.compositor import Output
from onehumanity_os.core import ApiError, Core
from onehumanity_os.einstellungen import SPRACHEN, TASTATUREN, Einstellungen
from onehumanity_os.server import EINRICHTUNG_BEFEHLE, OHNE_EINRICHTUNG, Api, TcpServer
from tests.unit.test_core import OUT1, Base, FakeComp, FakeProc
from tests.unit.test_server import free_port

OUT2 = Output("OUT-2", 1280, 0, 1280, 800, False)
ZONE_TAB = ("# Kommentar\nDE\t+5230+01322\tEurope/Berlin\nCH\t+4723+00832\tEurope/Zurich\n"
            "US\t+404251-0740023\tAmerica/New_York\n")
KABEL = {"art": "lan", "geraet": "enp0s1", "verbunden": True}
KEINS = {"art": "keins", "geraet": None, "verbunden": False}


class ReineFunktionen(unittest.TestCase):
    def test_schritte(self):
        # So wenig wie möglich: Tastatur und Zeitzone stehen auf der Seite der Sprache, die Uhrzeit hat keinen Schritt
        self.assertEqual(EIN.schritte(True, True), ["sprache", "passwort", "fertig"])     # Kabel: kein WLAN-Schritt
        self.assertEqual(EIN.schritte(False, True), ["sprache", "wlan", "passwort", "fertig"])
        self.assertEqual(EIN.schritte(False, False), ["sprache", "passwort", "fertig"])   # ohne WLAN-Gerät nutzlos
        # Passwort schon gesetzt (erneut gestartet oder eben gesetzt): kein Passwort-Schritt
        self.assertEqual(EIN.schritte(True, False, True), ["sprache", "fertig"])
        self.assertEqual(EIN.schritte(False, True, True), ["sprache", "wlan", "fertig"])
        self.assertEqual(EIN.SCHRITTE, ("sprache", "wlan", "passwort", "fertig"))

    def test_tastatur_zur_sprache(self):
        self.assertEqual([EIN.tastatur_fuer(s) for s in ("de", "en", "xx")], ["de", "us", "us"])
        # Jede Sprache hat eine Tastatur, und jede davon steht in der Liste der Einstellungen
        self.assertEqual(sorted(EIN.TASTATUR_ZUR_SPRACHE), sorted(n for n, _t in SPRACHEN))
        self.assertLessEqual(set(EIN.TASTATUR_ZUR_SPRACHE.values()), {n for n, _t in TASTATUREN})

    def test_jede_tastatur_schlaegt_eine_zone_vor(self):
        self.assertEqual(sorted(EIN.ZONE_ZUR_TASTATUR), sorted(n for n, _t in TASTATUREN))

    def test_zone_vorschlag(self):
        zonen = ["America/New_York", "Europe/Berlin", "Europe/Zurich", "UTC"]
        self.assertEqual(EIN.zone_vorschlag("de", "Europe/Zurich", zonen), "Europe/Zurich")   # gesetzte bleibt
        self.assertEqual(EIN.zone_vorschlag("ch", "UTC", zonen), "Europe/Zurich")             # UTC = Abbild
        self.assertEqual(EIN.zone_vorschlag("us", "Etc/UTC", zonen), "America/New_York")
        self.assertEqual(EIN.zone_vorschlag("de", None, zonen), "Europe/Berlin")
        self.assertEqual(EIN.zone_vorschlag("xx", "UTC", zonen), "Europe/Berlin")             # unbekannte Tastatur
        self.assertEqual(EIN.zone_vorschlag("fr", "UTC", zonen), "Europe/Berlin")             # Paris fehlt
        self.assertEqual(EIN.zone_vorschlag("de", "Mars/Olympus", zonen), "Europe/Berlin")    # Zone nicht in tzdata
        self.assertEqual(EIN.zone_vorschlag("fr", "UTC", ["UTC"]), "UTC")
        self.assertEqual(EIN.zone_vorschlag("fr", "UTC"), "Europe/Paris")                     # ohne Liste

    def test_pruefe(self):
        self.assertTrue(EIN.pruefe({"version": 1, "fertig": True}))
        self.assertFalse(EIN.pruefe({"version": 1, "fertig": False}))
        for falsch in ([], "x", {"version": 1}, {"version": 1, "fertig": True, "mehr": 1},
                       {"version": 2, "fertig": True}, {"version": True, "fertig": True},
                       {"version": "1", "fertig": True}, {"version": 1, "fertig": "ja"}, {"version": 1, "fertig": 1}):
            with self.assertRaises(ValueError, msg=repr(falsch)):
                EIN.pruefe(falsch)


class StubKern:
    """Nur was Einrichtung vom Kern braucht."""

    def __init__(self):
        self.einrichtung = True
        self.enden = 0

    def einrichtung_ende(self):
        self.enden += 1
        self.einrichtung = False
        return {"einrichtung": False}

    def einrichtung_zeigen(self):
        self.einrichtung = True
        return {"einrichtung": True}


class Merker(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.pfad = os.path.join(self.tmp, "einrichtung.json")
        self.kern = StubKern()

    def neu(self, **kw):
        kw.setdefault("lan", lambda: True)
        kw.setdefault("funk", lambda: False)
        kw.setdefault("netz", lambda: dict(KABEL))
        kw.setdefault("abgleich", lambda: None)
        return EIN.Einrichtung(self.kern, self.tmp, **kw)

    def schreibe(self, pfad, inhalt):
        with open(pfad, "w") as f:
            f.write(inhalt)

    def test_ohne_merker_beginnt_die_einrichtung(self):
        e = self.neu()
        self.assertEqual((e.fertig, e.fehler), (False, None))

    def test_ungueltiger_merker_beginnt_sie_auch(self):
        for inhalt in ("kein json", "[]", '{"version": 1}', '{"version": 1, "fertig": "ja"}', " " * 5000, "\xff"):
            self.schreibe(self.pfad, inhalt)
            e = self.neu()
            self.assertFalse(e.fertig, inhalt[:20])
            self.assertIn("einrichtung.json", e.fehler)

    def test_merker_fertig_false(self):
        self.schreibe(self.pfad, '{"version": 1, "fertig": false}')
        self.assertEqual((self.neu().fertig, self.neu().fehler), (False, None))

    def test_symlink_wird_nicht_gelesen(self):
        ziel = os.path.join(self.tmp, "ziel.json")
        self.schreibe(ziel, '{"version": 1, "fertig": true}')
        os.symlink(ziel, self.pfad)
        e = self.neu()
        self.assertFalse(e.fertig)
        self.assertIn("nicht lesbar", e.fehler)

    def test_abschliessen_schreibt_0600_und_haelt(self):
        e = self.neu()
        self.assertEqual(e.abschliessen(), {"einrichtung": False, "fertig": True})
        self.assertEqual(self.kern.enden, 1)
        self.assertEqual(stat.S_IMODE(os.lstat(self.pfad).st_mode), 0o600)
        with open(self.pfad) as f:
            self.assertEqual(json.load(f), {"version": 1, "fertig": True})
        self.assertEqual(os.listdir(self.tmp), ["einrichtung.json"])         # keine .tmp-Reste
        self.assertTrue(e.fertig)
        self.assertTrue(self.neu().fertig)                                   # Neustart: keine Einrichtung

    def test_abschliessen_ersetzt_einen_symlink_statt_ihm_zu_folgen(self):
        ziel = os.path.join(self.tmp, "fremd")
        self.schreibe(ziel, "bleibt")
        os.symlink(ziel, self.pfad)
        self.neu().abschliessen()
        self.assertFalse(os.path.islink(self.pfad))
        with open(ziel) as f:
            self.assertEqual(f.read(), "bleibt")

    def test_tmp_als_symlink_wird_abgelehnt_und_der_vorhang_bleibt(self):
        ziel = os.path.join(self.tmp, "fremd")
        self.schreibe(ziel, "bleibt")
        os.symlink(ziel, self.pfad + ".tmp")
        e = self.neu()
        with self.assertRaises(ApiError) as cm:
            e.abschliessen()
        self.assertEqual((cm.exception.status, cm.exception.code), (500, "write_failed"))
        self.assertEqual((self.kern.enden, e.fertig), (0, False))
        with open(ziel) as f:
            self.assertEqual(f.read(), "bleibt")

    def test_starten_laesst_den_merker_stehen(self):
        e = self.neu()
        e.abschliessen()
        self.assertEqual(e.starten(), {"einrichtung": True})
        self.assertTrue(self.neu().fertig)

    # --- Zustand für die Seite --------------------------------------------------------------------------
    def test_zustand_mit_kabel(self):
        z = self.neu(abgleich=lambda: 1764930000).zustand()
        self.assertEqual(z["schritte"], ["sprache", "passwort", "fertig"])
        self.assertEqual(z["netz"], dict(KABEL, lan=True, wlan_moeglich=False))
        self.assertEqual((z["aktiv"], z["fertig"], z["sprache"], z["tastatur"]), (True, False, "de", None))
        self.assertFalse(z["passwort"])
        self.assertNotIn("darstellung", z)                                     # bleibt schwarz/weiß
        self.assertEqual(z["passwort_laenge"], [SP.MIN_LAENGE, SP.MAX_LAENGE])
        self.assertEqual(z["tastatur_zur_sprache"], {"de": "de", "en": "us"})
        self.assertEqual([s["name"] for s in z["sprachen"]], ["de", "en"])
        self.assertEqual(len(z["tastaturen"]), len(TASTATUREN))
        self.assertEqual((z["zeit"]["zone"], z["zeit"]["vorschlag"], z["zeit"]["abgleich"]),
                         (None, "Europe/Berlin", 1764930000))
        self.assertIsInstance(z["zeit"]["jetzt"], int)
        json.dumps(z)                                                          # geht so über die API

    def test_mit_passwort_kein_passwort_schritt(self):
        class MitPasswort:
            hat_passwort = True
        z = self.neu(sperre=MitPasswort()).zustand()
        self.assertEqual((z["schritte"], z["passwort"]), (["sprache", "fertig"], True))

    def test_wlan_schritt_nur_ohne_kabel_und_mit_wlan_geraet(self):
        z = self.neu(lan=lambda: False, funk=lambda: True, netz=lambda: dict(KEINS)).zustand()
        self.assertEqual(z["schritte"][:2], ["sprache", "wlan"])
        self.assertEqual(z["netz"], dict(KEINS, lan=False, wlan_moeglich=True))
        z = self.neu(lan=lambda: False, funk=lambda: False, netz=lambda: dict(KEINS)).zustand()
        self.assertNotIn("wlan", z["schritte"])

    def test_testschalter_ohne_lan(self):
        # Wie in der VM: Kabel steckt, kein WLAN-Gerät – mit dem Schalter trotzdem der WLAN-Schritt
        z = self.neu(ohne_lan=True).zustand()
        self.assertEqual(z["schritte"][:2], ["sprache", "wlan"])
        self.assertEqual(z["netz"], dict(KEINS, lan=False, wlan_moeglich=True))



# ---------------------------------------------------------------------------------------------------------
# Vorhang im Kern
# ---------------------------------------------------------------------------------------------------------
class VorhangBasis(Base):
    """Kern mit Suche, Sperr-Seite und Einrichtungs-Seite (je eine eigene Webview)."""

    def setUp(self, erster_start=True, gesperrt=False):
        self.comp = FakeComp([OUT1])
        self.procs = []
        self._win = itertools.count(1)

        def make(key, url, bg, on_exit, on_url=None):
            p = FakeProc(key, url, bg, on_exit, on_url)
            self.procs.append(p)
            return p

        self.core = Core(self.comp, make, 7777, lambda o: "http://127.0.0.1:7777/#token=x&output=" + o,
                         suche_url=lambda: "http://127.0.0.1:7777/suche#token=z",
                         sperre_url=lambda: "http://127.0.0.1:7777/sperre#token=y",
                         einrichtung_url=lambda: "http://127.0.0.1:7777/einrichtung#token=w")
        if gesperrt:
            self.core.start_gesperrt()                                   # Passwort gesetzt
        if erster_start:
            self.core.einrichtung_beginnen()
        self.core.sync_outputs()
        self.map_all()

    def map_all(self):
        known = {t.proc.pid for t in self.core.tiles.values() if t.win is not None}
        known |= {s.proc.pid for s in self.core.shells.values() if s.win is not None}
        for v in (self.core.suche, self.core.sperre_view, self.core.einrichtung_view):
            if v is not None and v.win is not None:
                known.add(v.proc.pid)
        for p in self.procs:
            if p.pid not in known and not p.stopping:
                self.core.on_window_new(next(self._win), p.pid)

    @property
    def einr_win(self):
        return self.core.einrichtung_view.win

    @property
    def sperr_win(self):
        return self.core.sperre_view.win

    @property
    def leiste_win(self):
        return self.core.shells["OUT-1"].win

    def absturz(self):
        """Die Einrichtungs-Seite stirbt (wie test_sperrmodus: Fenster weg, dann Prozessende)."""
        alt = self.core.einrichtung_view.proc
        win = self.einr_win
        alt.proc = type("P", (), {"returncode": -11})()
        self.comp.shown.pop(win, None)
        self.comp.hidden.discard(win)
        self.core.on_window_close(win)
        alt.on_exit(alt)
        alt.stopping = True
        return alt


class ErsterStart(VorhangBasis):
    def test_nur_die_einrichtung_ist_sichtbar(self):
        v = self.core.einrichtung_view
        self.assertEqual(v.proc.key, "einrichtung")                     # nicht "tile-…": nicht in der Web-cgroup
        self.assertTrue(v.proc.url.startswith("http://127.0.0.1:7777/einrichtung#token="))
        self.assertTrue(self.core.einrichtung)
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})   # ganze Ausgabe, auch die Leiste
        self.assertEqual(self.comp.focused, self.einr_win)
        self.assertIn(self.leiste_win, self.comp.hidden)
        self.assertIsNone(self.core.sperre_view)                        # startet erst beim Sperren (3ze)
        self.assertTrue(self.core.snapshot()["einrichtung"])
        self.assertEqual(self.core._ebene_bild()["ausgaben"]["OUT-1"], {"kacheln": [], "fokus": None, "felder": [], "plus": []})

    def test_kacheln_bleiben_verdeckt(self):
        a = self.open("https://a.example/")
        self.assertIn(self.core.tiles[a].win, self.comp.hidden)
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.comp.focused, self.einr_win)
        # Ein Klick der Kachel (Fokus-Ereignis von Sway) holt nichts nach vorn
        self.core.on_window_focus(self.core.tiles[a].win)
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})

    def test_startbild_endet_erst_mit_der_einrichtungs_seite(self):
        aufrufe = []
        self.core.bei_erster_shell.append(lambda: aufrufe.append(1))
        self.core.note_shell_request()                                   # Leiste (versteckt): zählt nicht
        self.core.note_shell_request("suche")
        self.assertEqual(aufrufe, [])
        self.core.note_shell_request("einrichtung")
        self.assertEqual(aufrufe, [1])

    def test_kein_automatisches_sperren_waehrend_der_einrichtung(self):
        self.core.auto_sperre_s = 60
        self.core.on_leerlauf()
        self.assertFalse(self.core.gesperrt)

    def test_sperren_mitten_drin_dann_geht_es_weiter(self):
        a = self.open("https://a.example/")
        self.core.sperren()
        self.map_all()                                                   # Sperr-Seite startet erst jetzt (3ze)
        self.assertEqual(self.comp.shown, {self.sperr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.comp.focused, self.sperr_win)
        self.assertIn(self.einr_win, self.comp.hidden)
        self.core.entsperren()
        self.assertTrue(self.core.einrichtung)
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.comp.focused, self.einr_win)
        self.assertIn(self.core.tiles[a].win, self.comp.hidden)
        self.assertIn(self.leiste_win, self.comp.hidden)

    def test_ende_zeigt_den_desktop_und_beendet_die_seite(self):
        a = self.open("https://a.example/")
        v, win = self.core.einrichtung_view, self.einr_win
        self.assertEqual(self.core.einrichtung_ende(), {"einrichtung": False})
        self.assertFalse(self.core.einrichtung)
        self.assertIsNone(self.core.einrichtung_view)
        self.assertTrue(v.proc.stopping)
        self.assertIn(win, self.comp.hidden)
        self.assertEqual(self.comp.shown[self.core.tiles[a].win], (0, 0, 640, 748))     # Hälften, links
        self.assertIn(self.leiste_win, self.comp.shown)
        self.assertEqual(self.comp.focused, self.core.tiles[a].win)
        self.assertFalse(self.core.snapshot()["einrichtung"])
        # Prozessende danach: kein Neustart
        n = len(self.procs)
        v.proc.on_exit(v.proc)
        self.assertEqual(len(self.procs), n)

    def test_ende_ohne_kacheln_fokus_auf_die_leiste(self):
        self.core.einrichtung_ende()
        self.assertEqual(self.comp.focused, self.leiste_win)
        self.assertEqual(self.comp.shown, {self.leiste_win: self.comp.shown[self.leiste_win]})

    def test_absturz_der_seite_startet_neu(self):
        alt = self.absturz()
        self.assertTrue(self.core.einrichtung)                          # der Desktop bleibt verdeckt
        self.assertIsNot(self.core.einrichtung_view.proc, alt)
        self.map_all()
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.comp.focused, self.einr_win)

    def test_staendige_abstuerze_zeigen_den_desktop(self):
        for _ in range(3):
            self.absturz()
            self.map_all()
        self.assertTrue(self.core.einrichtung)
        self.absturz()                                                  # vierter in 60 s: aufgeben
        self.assertFalse(self.core.einrichtung)
        self.assertIsNone(self.core.einrichtung_view)
        self.assertIn(self.leiste_win, self.comp.shown)

    def test_neue_ausgabe_waehrend_der_einrichtung(self):
        self.comp._outputs.append(OUT2)
        self.core.sync_outputs()
        self.map_all()
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})
        self.assertIn(self.core.shells["OUT-2"].win, self.comp.hidden)

    def test_nachkontrolle_haelt_den_vorhang(self):
        self.comp.shown[self.einr_win] = (0, 0, 640, 400)               # Sway hat die Größe verändert
        self.assertEqual(self.core.nachpruefen(), 1)
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})


class ErneutStarten(VorhangBasis):
    def setUp(self):
        VorhangBasis.setUp(self, erster_start=False)

    def test_ohne_ersten_start_keine_seite(self):
        self.assertFalse(self.core.einrichtung)
        self.assertIsNone(self.core.einrichtung_view)
        self.assertNotIn("einrichtung", [p.key for p in self.procs])

    def test_verdeckt_erst_wenn_das_fenster_da_ist(self):
        a = self.open("https://a.example/")
        self.assertEqual(self.core.einrichtung_zeigen(), {"einrichtung": True})
        self.assertFalse(self.core.einrichtung)                          # noch kein Fenster: Desktop bleibt
        self.assertIn(self.core.tiles[a].win, self.comp.shown)
        self.assertEqual(self.core.einrichtung_view.proc.key, "einrichtung")
        self.map_all()                                                   # Fenster erscheint
        self.assertTrue(self.core.einrichtung)
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.comp.focused, self.einr_win)
        self.core.einrichtung_ende()
        self.assertIn(self.core.tiles[a].win, self.comp.shown)
        self.assertEqual(self.comp.focused, self.core.tiles[a].win)

    def test_zweimal_starten_startet_nur_eine_seite(self):
        self.core.einrichtung_zeigen()
        self.core.einrichtung_zeigen()
        self.assertEqual([p.key for p in self.procs].count("einrichtung"), 1)
        self.map_all()
        self.assertEqual(self.core.einrichtung_zeigen(), {"einrichtung": True})
        self.assertEqual([p.key for p in self.procs].count("einrichtung"), 1)

    def test_gesperrt_nicht(self):
        self.core.sperren()
        with self.assertRaises(ApiError) as cm:
            self.core.einrichtung_zeigen()
        self.assertEqual((cm.exception.status, cm.exception.code), (423, "locked"))

    def test_absturz_vor_dem_fenster(self):
        self.core.einrichtung_zeigen()
        alt = self.core.einrichtung_view.proc
        alt.proc = type("P", (), {"returncode": 1})()
        alt.on_exit(alt)
        alt.stopping = True
        self.assertIsNot(self.core.einrichtung_view.proc, alt)          # neu gestartet, weiter "bald"
        self.map_all()
        self.assertTrue(self.core.einrichtung)


class PasswortOhneMerker(VorhangBasis):
    """Merker fehlt (z. B. gelöscht), aber ein Passwort ist gesetzt: erst entsperren, dann die Einrichtung.
    Wer den Merker löscht, kommt also nicht am Passwort vorbei."""

    def setUp(self):
        VorhangBasis.setUp(self, gesperrt=True)

    def test_erst_die_sperre_dann_die_einrichtung(self):
        self.assertTrue(self.core.gesperrt and self.core.einrichtung)
        self.assertEqual(self.comp.shown, {self.sperr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.comp.focused, self.sperr_win)
        self.assertIn(self.einr_win, self.comp.hidden)
        self.core.on_window_focus(self.einr_win)                         # holt nichts nach vorn
        self.assertEqual(self.comp.focused, self.sperr_win)
        sperr_win = self.sperr_win
        self.core.entsperren()
        self.assertTrue(self.core.einrichtung)
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.comp.focused, self.einr_win)
        self.assertIn(self.leiste_win, self.comp.hidden)
        self.assertIn(sperr_win, self.comp.hidden)                       # erst versteckt, dann beendet (3ze)
        self.assertIsNone(self.core.sperre_view.proc)

    def test_startbild_endet_mit_der_sperr_seite(self):
        aufrufe = []
        self.core.bei_erster_shell.append(lambda: aufrufe.append(1))
        self.core.note_shell_request("einrichtung")                     # liegt versteckt: zählt nicht
        self.assertEqual(aufrufe, [])
        self.core.note_shell_request("sperre")
        self.assertEqual(aufrufe, [1])


class OhneEinrichtungsSeite(Base):
    def test_ohne_url_nicht_verfuegbar(self):
        self.core.einrichtung_beginnen()
        self.assertFalse(self.core.einrichtung)
        with self.assertRaises(ApiError) as cm:
            self.core.einrichtung_zeigen()
        self.assertEqual(cm.exception.status, 501)


# ---------------------------------------------------------------------------------------------------------
# API und Befehle
# ---------------------------------------------------------------------------------------------------------
SHELL, EINR, EINST, SPERRE = "s" * 43, "w" * 43, "e" * 43, "p" * 43


class EinrichtungApi(VorhangBasis):
    def setUp(self):
        VorhangBasis.setUp(self)
        self.alt_iter = SP.ITERATIONEN
        SP.ITERATIONEN = 10000
        self.addCleanup(setattr, SP, "ITERATIONEN", self.alt_iter)
        self.tmp = tempfile.mkdtemp(dir="/tmp")                          # kurzer Pfad (Unix-Socket des Dienstes)
        self.addCleanup(shutil.rmtree, self.tmp)
        tab = os.path.join(self.tmp, "zone1970.tab")
        with open(tab, "w") as f:
            f.write(ZONE_TAB)
        self.ein = Einstellungen(self.core, self.tmp, socket_pfad=os.path.join(self.tmp, "d.sock"), timeout=1,
                                 zone_tab=tab)
        self.ein.uhr = lambda: {"zeitzone": "UTC"}                       # nicht die Zone des Testrechners
        self.sperre = SP.Sperre(self.tmp)
        self.einr = EIN.Einrichtung(self.core, self.tmp, self.ein, self.sperre, lan=lambda: True,
                                    funk=lambda: False, netz=lambda: dict(KABEL), abgleich=lambda: None)
        self.port = free_port()
        self.core.api_port = self.port
        reg = commands.build(self.core, None, None, einstellungen=self.ein, sperre=self.sperre,
                             einrichtung=self.einr)
        api = Api(self.core, None, reg, einstellungen=self.ein, sperre=self.sperre, einrichtung=self.einr)
        self.api = api
        self.srv = TcpServer(self.port, {"shell": SHELL, "einrichtung": EINR, "einstellungen": EINST,
                                         "sperre": SPERRE}, api, "/nonexistent")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def req(self, method, path, token, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": "127.0.0.1:%d" % self.port, "X-OneHumanity-Token": token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=data, headers=h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, json.loads(raw or b"null")

    def befehl(self, _befehl, token=EINR, **args):
        return self.req("POST", "/api/befehle/" + _befehl, token, args)


class Rolle(EinrichtungApi):
    def test_zustand_lesen_und_startbild_beenden(self):
        aufrufe = []
        self.core.bei_erster_shell.append(lambda: aufrufe.append(1))
        st, z = self.req("GET", "/api/einrichtung", EINR)
        self.assertEqual(st, 200)
        self.assertEqual((z["aktiv"], z["fertig"], z["schritte"][0], z["zeit"]["vorschlag"]),
                         (True, False, "sprache", "Europe/Berlin"))
        self.assertEqual(aufrufe, [1])                                      # erste Anfrage der Seite
        self.assertEqual(self.req("GET", "/api/einstellungen/zeitzonen", EINR),
                         (200, {"zonen": ["America/New_York", "Europe/Berlin", "Europe/Zurich", "UTC"],
                                "laender": {"America/New_York": ["US"], "Europe/Berlin": ["DE"],
                                            "Europe/Zurich": ["CH"]}}))

    def test_nur_die_eigenen_wege_und_befehle(self):
        for method, path, body in (("GET", "/api/state", None), ("GET", "/api/einstellungen", None),
                                   ("GET", "/api/befehle", None), ("POST", "/api/tiles", {"url": "https://a.example/"}),
                                   ("POST", "/api/befehle/kachel.oeffnen", {"url": "https://a.example/"}),
                                   ("POST", "/api/befehle/darstellung.setzen", {"hintergrund": "#ff0000"}),
                                   ("POST", "/api/befehle/leiste.setzen", {"farbe": "#ff0000"}),
                                   ("POST", "/api/befehle/passwort.entfernen", {}),
                                   ("POST", "/api/befehle/einrichtung.starten", {}),
                                   ("POST", "/api/befehle/energie.ausschalten", {}),
                                   ("GET", "/api/sperre", None)):
            self.assertEqual(self.req(method, path, EINR, body)[0], 403, path)
        self.assertEqual(self.core.tiles, {})
        # Andere Seiten lesen den Zustand der Einrichtung nicht
        for token in (EINST, SPERRE):
            self.assertEqual(self.req("GET", "/api/einrichtung", token)[0], 403)

    def test_befehle_der_einrichtung(self):
        self.assertEqual(self.befehl("sprache.setzen", sprache="en")[0], 200)
        self.assertEqual(self.befehl("tastatur.setzen", layout="ch")[0], 200)
        self.assertEqual(self.comp.keyboard, "ch")
        st, z = self.req("GET", "/api/einrichtung", EINR)
        self.assertEqual((z["sprache"], z["tastatur"], z["zeit"]["vorschlag"]), ("en", "ch", "Europe/Zurich"))
        # Die Darstellung gehört nicht zur Einrichtung (Standard schwarz/weiß, ändern in den Einstellungen)
        self.assertEqual(self.befehl("einrichtung.darstellung", stil="hell")[0], 403)
        namen = {b["name"] for b in self.req("GET", "/api/befehle", SHELL)[1]["befehle"]}
        self.assertNotIn("einrichtung.darstellung", namen)
        self.assertEqual(self.req("GET", "/api/einrichtung", EINR)[1]["schritte"], ["sprache", "passwort", "fertig"])
        st, out = self.befehl("passwort.setzen", neu="geheim1")
        self.assertEqual(st, 200)
        st, z = self.req("GET", "/api/einrichtung", EINR)
        self.assertTrue(z["passwort"])
        self.assertEqual(z["schritte"], ["sprache", "fertig"])                 # gesetzt: der Schritt fällt weg
        # Ohne root-Dienst (Unit-Test): Zeit und Zone melden das sauber
        self.assertEqual(self.befehl("zeit.synchronisieren")[0], 503)
        self.assertEqual(self.befehl("zeitzone.setzen", zone="Mars/Olympus")[0], 400)

    def test_jeder_befehl_der_rolle_ist_registriert(self):
        namen = {b["name"] for b in self.req("GET", "/api/befehle", SHELL)[1]["befehle"]}
        self.assertLessEqual(EINRICHTUNG_BEFEHLE, namen)
        self.assertLessEqual(OHNE_EINRICHTUNG, namen)


class Tor(EinrichtungApi):
    def test_waehrend_der_einrichtung_nur_lesen(self):
        for token, method, path, body in (
                (SHELL, "POST", "/api/tiles", {"url": "https://a.example/"}),
                (SHELL, "POST", "/api/befehle/kachel.oeffnen", {"url": "https://a.example/"}),
                (SHELL, "POST", "/api/befehle/suche.umschalten", {}),
                (SHELL, "POST", "/api/befehle/aufteilung.anpassen", {}),
                (SHELL, "POST", "/api/outputs/OUT-1/layout", {"layout": "full"}),
                (EINST, "POST", "/api/befehle/darstellung.setzen", {"hintergrund": "#ff0000"})):
            st, out = self.req(method, path, token, body)
            self.assertEqual((st, out["error"]["code"]), (423, "setup_running"), path)
        self.assertEqual(self.core.tiles, {})
        self.assertEqual(self.req("GET", "/api/state", SHELL)[0], 200)
        # Socket (Rolle admin, z. B. Tastenkürzel über onectl): ebenso
        st, out = self.api.handle("POST", "/api/befehle/kachel.oeffnen", {}, {"url": "https://a.example/"}, "admin")
        self.assertEqual((st, out["error"]["code"]), (423, "setup_running"))

    def test_system_sperren_geht_auch(self):
        self.assertEqual(self.befehl("system.sperren", SHELL)[0], 200)
        self.assertTrue(self.core.gesperrt)
        self.assertEqual(self.befehl("sperre.entsperren", SPERRE)[0], 200)
        self.assertTrue(self.core.einrichtung)

    def test_sperren_geht_und_danach_weiter(self):
        self.assertEqual(self.befehl("sperre.sperren", SHELL)[0], 200)
        self.assertEqual(self.req("GET", "/api/einrichtung", EINR)[0], 200)            # lesen geht
        st, out = self.befehl("sprache.setzen", sprache="en")                         # gesperrt: auch sie nicht
        self.assertEqual((st, out["error"]["code"]), (423, "locked"))
        self.assertEqual(self.befehl("sperre.entsperren", SPERRE)[0], 200)
        self.assertTrue(self.core.einrichtung)
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.befehl("sprache.setzen", sprache="en")[0], 200)

    def test_abschliessen_oeffnet_den_desktop(self):
        st, out = self.befehl("einrichtung.abschliessen")
        self.assertEqual((st, out["ergebnis"]), (200, {"einrichtung": False, "fertig": True}))
        self.assertFalse(self.core.einrichtung)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "einrichtung.json")))
        self.assertEqual(self.befehl("kachel.oeffnen", SHELL, url="https://a.example/")[0], 200)
        self.assertEqual(self.req("GET", "/api/einrichtung", EINR)[1]["aktiv"], False)

    def test_erneut_starten_aus_den_einstellungen(self):
        self.befehl("einrichtung.abschliessen")
        st, out = self.befehl("einrichtung.starten", EINST)
        self.assertEqual((st, out["ergebnis"]), (200, {"einrichtung": True}))
        self.map_all()
        self.assertTrue(self.core.einrichtung)
        self.assertEqual(self.comp.shown, {self.einr_win: (0, 0, 1280, 800)})
        self.assertEqual(self.befehl("kachel.oeffnen", SHELL, url="https://a.example/")[0], 423)
        self.assertEqual(self.befehl("einrichtung.starten", EINST)[0], 200)            # läuft schon: kein Fehler
        self.assertEqual(self.befehl("einrichtung.abschliessen")[0], 200)
        self.assertFalse(self.core.einrichtung)

    def test_ohne_einrichtung_nicht_verfuegbar(self):
        api = Api(self.core, None, None)
        self.assertEqual(api.handle("GET", "/api/einrichtung", {}, None, "einrichtung")[0], 501)


class PflichtImProfilUser(EinrichtungApi):
    """Account-Manager H2: Im Profil user ist das Passwort Pflicht – kein Überspringen, kein Abschließen ohne,
    kein Entfernen; ein eingerichtetes Gerät ohne Passwort beginnt wieder mit der Einrichtung."""

    def setUp(self):
        EinrichtungApi.setUp(self)
        self.sperre.pflicht = True

    def test_zustand_nennt_die_pflicht(self):
        z = self.req("GET", "/api/einrichtung", EINR)[1]
        self.assertEqual((z["passwort"], z["passwort_pflicht"], z["schritte"][-2]), (False, True, "passwort"))

    def test_abschliessen_erst_mit_passwort(self):
        st, out = self.befehl("einrichtung.abschliessen")
        self.assertEqual((st, out["error"]["code"]), (409, "password_required"))
        self.assertTrue(self.core.einrichtung)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "einrichtung.json")))
        self.assertEqual(self.befehl("passwort.setzen", neu="geheim1")[0], 200)
        self.assertEqual(self.befehl("einrichtung.abschliessen")[0], 200)
        self.assertFalse(self.einr.noetig)

    def test_entfernen_geht_nicht(self):
        self.befehl("passwort.setzen", neu="geheim1")
        self.befehl("einrichtung.abschliessen")
        st, out = self.befehl("passwort.entfernen", EINST, alt="geheim1")
        self.assertEqual((st, out["error"]["code"]), (409, "not_possible"))
        self.assertTrue(self.sperre.hat_passwort)

    def test_eingerichtet_ohne_passwort_beginnt_mit_der_einrichtung(self):
        self.sperre.pflicht = False
        self.befehl("einrichtung.abschliessen")                       # z. B. eingerichtet vor H2
        einr = EIN.Einrichtung(self.core, self.tmp, self.ein, self.sperre)
        self.assertTrue(einr.fertig)
        self.assertFalse(einr.noetig)                                 # Profil dev: bleibt freiwillig
        self.sperre.pflicht = True
        self.assertTrue(einr.noetig)
        self.sperre.passwort_setzen("geheim1")
        self.assertFalse(einr.noetig)


if __name__ == "__main__":
    unittest.main()
