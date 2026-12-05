"""F5: Einstellungs-Dienst (feste Befehle, Backends mit Attrappen) und die Seite des Daemons."""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest

from onehumanity_os import commands
from onehumanity_os import einstellungen_dienst as E
from onehumanity_os.core import ApiError
from onehumanity_os.einstellungen import Einstellungen
from tests.unit.test_core import Base

AMIXER_SCONTROLS = "Simple mixer control 'PCM',0\nSimple mixer control 'Master',0\n"
AMIXER_SGET = ("Simple mixer control 'Master',0\n  Capabilities: pvolume pswitch\n"
               "  Front Left: Playback 52 [40%] [-20.00dB] [on]\n")


class Aufrufe:
    """Merkt sich jeden Prozessaufruf; Antworten je erstem Argument."""

    def __init__(self, antworten):
        self.antworten, self.aufrufe = antworten, []

    def __call__(self, args, timeout=10, stdin=None):
        self.aufrufe.append(list(args))
        f = self.antworten.get(tuple(args[:2])) or self.antworten.get(args[0])
        return f(args) if callable(f) else (f if f is not None else (1, ""))


class Ton(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.karten = os.path.join(self.tmp, "cards")
        with open(self.karten, "w") as f:
            f.write(" 0 [Intel]: HDA-Intel\n")
        self.run = Aufrufe({("amixer", "scontrols"): (0, AMIXER_SCONTROLS), ("amixer", "-M"): (0, AMIXER_SGET),
                            ("amixer", "-q"): (0, "")})
        self.ton = E.Ton(run=self.run, asound=self.karten)

    def test_status_und_setzen(self):
        self.assertEqual(self.ton.status(), {"lautstaerke": 40, "stumm": False, "regler": "Master"})
        self.ton.setzen(70)
        self.assertIn(["amixer", "-q", "-M", "sset", "Master", "70%"], self.run.aufrufe)
        for bad in (-1, 101, "50", 5.5, True, None):
            with self.assertRaises(E.Fehler):
                self.ton.setzen(bad)

    def test_ohne_karte(self):
        with open(self.karten, "w") as f:
            f.write("--- no soundcards ---\n")
        with self.assertRaises(E.Fehler) as cm:
            E.Ton(run=self.run, asound=self.karten).status()
        self.assertEqual(cm.exception.code, "not_available")


class Helligkeit(unittest.TestCase):
    def test_setzen_mit_untergrenze(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        g = os.path.join(tmp, "intel_backlight")
        os.makedirs(g)
        for n, v in (("max_brightness", "1000"), ("brightness", "500")):
            with open(os.path.join(g, n), "w") as f:
                f.write(v)
        h = E.Helligkeit(tmp)
        self.assertEqual(h.status(), {"prozent": 50})
        self.assertEqual(h.setzen(80), {"prozent": 80})
        self.assertEqual(h.setzen(0), {"prozent": 5})     # nie ganz dunkel
        with self.assertRaises(E.Fehler):
            E.Helligkeit(os.path.join(tmp, "fehlt")).status()


class Wlan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        iwctl = os.path.join(self.tmp, "iwctl")
        open(iwctl, "w").close()
        liste = ("                            Devices in Station Mode\n" + "-" * 40 + "\n"
                 "  Name   State   Scanning\n" + "-" * 40 + "\n  wlan0  connected\n")
        self.run = Aufrufe({iwctl: lambda a: (0, liste) if a[1:3] == ["station", "list"] else (0, "")})
        phy = os.path.join(self.tmp, "ieee80211")
        os.makedirs(os.path.join(phy, "phy0"))
        self.w = E.Wlan(run=self.run, netze_dir=os.path.join(self.tmp, "iwd"), iwctl=iwctl, phy=phy)

    def test_passwort_nie_als_argument_sondern_datei_0600(self):
        self.w.verbinden("Heim Netz", "geheim-123456")
        for a in self.run.aufrufe:
            self.assertNotIn("geheim-123456", " ".join(a))
        pfad = os.path.join(self.tmp, "iwd", "Heim Netz.psk")
        with open(pfad) as f:
            self.assertEqual(f.read(), "[Security]\nPassphrase=geheim-123456\n")
        self.assertEqual(os.stat(pfad).st_mode & 0o777, 0o600)

    def test_dateiname_nach_iwd(self):
        self.assertEqual(E.iwd_dateiname("Heim_Netz-2"), "Heim_Netz-2.psk")
        self.assertEqual(E.iwd_dateiname("../x"), "=" + b"../x".hex() + ".psk")
        self.assertEqual(E.iwd_dateiname("Café"), "=" + "Café".encode().hex() + ".psk")

    def test_pruefungen(self):
        for ssid in ("", "x" * 33, "a\nb", 5):
            with self.assertRaises(E.Fehler):
                E.pruefe_ssid(ssid)
        for pw in ("kurz", "x" * 64, "zeile\numbruch!", "ümlaut-passwort"):
            with self.assertRaises(E.Fehler):
                E.pruefe_passwort(pw)

    def test_ohne_iwd_oder_ohne_hardware(self):
        with self.assertRaises(E.Fehler) as cm:
            E.Wlan(iwctl="/gibt/es/nicht").status()
        self.assertEqual(cm.exception.code, "not_available")
        leer = os.path.join(self.tmp, "leer")
        os.makedirs(leer)
        with self.assertRaises(E.Fehler):
            E.Wlan(run=self.run, iwctl=self.w.iwctl, phy=leer).status()
        self.assertEqual(self.run.aufrufe, [])     # iwctl gar nicht erst aufgerufen


class Dienst(unittest.TestCase):
    def setUp(self):
        self.energie = Aufrufe({})
        self.d = E.Dienst(ton=E.Ton(run=Aufrufe({}), asound="/gibt/es/nicht"), helligkeit=E.Helligkeit("/gibt/es/nicht"),
                          wlan=E.Wlan(iwctl="/gibt/es/nicht"), energie=E.Energie(run=self.energie))

    def test_nur_feste_befehle(self):
        for anfrage in (None, [], {"befehl": "rm -rf /"}, {"befehl": "status", "x": 1},
                        {"befehl": "ton.setzen", "args": {"prozent": 5, "geraet": "x"}},
                        {"befehl": "ton.setzen", "args": "50"}):
            out = self.d.ausfuehren(anfrage)
            self.assertFalse(out["ok"], anfrage)

    def test_status_ohne_geraete(self):
        out = self.d.ausfuehren({"befehl": "status"})
        self.assertTrue(out["ok"])
        self.assertEqual({k: v["verfuegbar"] for k, v in out["ergebnis"].items()},
                         {"ton": False, "helligkeit": False, "wlan": False, "zeit": True})

    def test_energie_ruft_systemctl(self):
        self.assertTrue(self.d.ausfuehren({"befehl": "energie.neustart"})["ok"])
        self.assertEqual(self.energie.aufrufe, [["systemctl", "reboot"]])


class Startbild(unittest.TestCase):
    """Plymouth erst beenden, wenn Sway zeichnet – immer mit --retain-splash (sonst Textmodus über Sway)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.ply = os.path.join(self.tmp, "plymouth")
        open(self.ply, "w").close()

    def test_laeuft_nicht(self):
        run = Aufrufe({self.ply: (1, "")})
        self.assertEqual(E.Startbild(run=run, plymouth=self.ply).ende(), {"beendet": False})
        self.assertEqual(run.aufrufe, [[self.ply, "--ping"]])

    def test_beendet_mit_retain_splash(self):
        run = Aufrufe({self.ply: (0, "")})
        self.assertEqual(E.Startbild(run=run, plymouth=self.ply).ende(), {"beendet": True})
        self.assertEqual(run.aufrufe, [[self.ply, "--ping"], [self.ply, "quit", "--retain-splash"]])

    def test_fehler(self):
        run = Aufrufe({(self.ply, "--ping"): (0, ""), (self.ply, "quit"): (1, "kaputt")})
        with self.assertRaises(E.Fehler):
            E.Startbild(run=run, plymouth=self.ply).ende()

    def test_ohne_plymouth(self):
        run = Aufrufe({})
        self.assertEqual(E.Startbild(run=run, plymouth="/gibt/es/nicht").ende(), {"beendet": False})
        self.assertEqual(run.aufrufe, [])

    def test_fester_befehl_im_dienst(self):
        run = Aufrufe({self.ply: (0, "")})
        d = E.Dienst(ton=E.Ton(run=Aufrufe({}), asound="/gibt/es/nicht"), helligkeit=E.Helligkeit("/gibt/es/nicht"),
                     wlan=E.Wlan(iwctl="/gibt/es/nicht"), startbild=E.Startbild(run=run, plymouth=self.ply))
        self.assertEqual(d.ausfuehren({"befehl": "startbild.ende"}), {"ok": True, "ergebnis": {"beendet": True}})
        self.assertFalse(d.ausfuehren({"befehl": "startbild.ende", "args": {"x": 1}})["ok"])


class Zeit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.zi = os.path.join(self.tmp, "zoneinfo")
        os.makedirs(os.path.join(self.zi, "Europe"))
        for z in ("Europe/Berlin", "UTC"):
            open(os.path.join(self.zi, z), "w").close()
        self.lt = os.path.join(self.tmp, "localtime")
        os.symlink(os.path.join(self.zi, "Europe/Berlin"), self.lt)
        self.run = Aufrufe({"timedatectl": (0, "")})
        self.z = E.Zeit(run=self.run, localtime=self.lt, zoneinfo=self.zi)

    def test_status_und_setzen(self):
        self.assertEqual(self.z.status(), {"zone": "Europe/Berlin"})
        self.z.zone("UTC")
        self.assertEqual(self.run.aufrufe, [["timedatectl", "set-timezone", "UTC"]])

    def test_nur_gueltige_zonen(self):
        for bad in ("../../etc/passwd", "Europe/../../x", "/etc/localtime", "Europe/Atlantis", "", None, 5,
                    "Europe/Berlin; reboot", "europe/berlin"):
            with self.assertRaises(E.Fehler, msg=bad):
                self.z.zone(bad)
        self.assertEqual(self.run.aufrufe, [])

    def test_etc_utc_heisst_utc(self):
        """Debians Cloud-Image verlinkt Etc/UTC: Dienst und Daemon melden beide "UTC" – den Namen aus der
        Liste. Sonst ließe sich die Zone nach einem Wechsel nicht mehr zurückstellen."""
        from onehumanity_os.einstellungen import zeitzone_lokal, zeitzonen
        os.makedirs(os.path.join(self.zi, "Etc"))
        open(os.path.join(self.zi, "Etc/UTC"), "w").close()
        os.remove(self.lt)
        os.symlink("../usr/share/zoneinfo/Etc/UTC", self.lt)
        self.assertEqual(self.z.status(), {"zone": "UTC"})
        self.assertEqual(zeitzone_lokal(self.lt), "UTC")
        self.assertIn("UTC", zeitzonen(os.path.join(self.tmp, "fehlt.tab")))
        os.remove(self.lt)
        os.symlink("../usr/share/zoneinfo/Europe/Berlin", self.lt)
        self.assertEqual(zeitzone_lokal(self.lt), "Europe/Berlin")

    def test_fehler_von_timedatectl(self):
        self.z.run = Aufrufe({"timedatectl": (1, "Failed to set time zone")})
        with self.assertRaises(E.Fehler):
            self.z.zone("UTC")


class FalscherDienst(threading.Thread):
    """Unix-Socket, der wie der Dienst antwortet (für die Seite des Daemons)."""

    def __init__(self, pfad, antwort):
        threading.Thread.__init__(self, daemon=True)
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.bind(pfad)
        self.s.listen(4)
        self.antwort, self.anfragen = antwort, []

    def run(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            with c:
                self.anfragen.append(json.loads(c.makefile("rb").readline()))
                c.sendall(json.dumps(self.antwort(self.anfragen[-1])).encode() + b"\n")


class MitKern(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp(dir="/tmp")    # kurzer Pfad (Unix-Socket max. ~104 Zeichen)
        self.addCleanup(shutil.rmtree, self.tmp)
        self.sock = os.path.join(self.tmp, "d.sock")
        self.e = Einstellungen(self.core, self.tmp, socket_pfad=self.sock, timeout=2)
        self.core.einstellungen_url = lambda: "http://127.0.0.1:7777/einstellungen#token=x"
        self.reg = commands.build(self.core, None, None, einstellungen=self.e)

    def test_dienst_fehlt(self):
        z = self.e.zustand()
        self.assertFalse(z["dienst"])
        self.assertIn("nicht erreichbar", z["dienst_meldung"])
        with self.assertRaises(ApiError) as cm:
            self.reg.call("ton.setzen", {"prozent": 50})
        self.assertEqual(cm.exception.status, 503)

    def test_befehle_gehen_an_den_dienst(self):
        f = FalscherDienst(self.sock, lambda a: {"ok": True, "ergebnis": {"echo": a}})
        f.start()
        self.addCleanup(f.s.close)
        self.reg.call("ton.setzen", {"prozent": 30})
        self.reg.call("ton.stumm", {"stumm": "an"})
        self.reg.call("wlan.verbinden", {"ssid": "Heim", "passwort": "geheim-123456"})
        self.assertEqual(f.anfragen[0], {"befehl": "ton.setzen", "args": {"prozent": 30}})
        self.assertEqual(f.anfragen[1], {"befehl": "ton.stumm", "args": {"stumm": True}})
        self.assertEqual(f.anfragen[2]["args"]["ssid"], "Heim")
        for bad in ({"prozent": 101}, {"prozent": "50"}, {}):
            with self.assertRaises(ApiError):
                self.reg.call("ton.setzen", bad)

    def test_fehler_des_dienstes(self):
        f = FalscherDienst(self.sock, lambda a: {"ok": False, "code": "not_available", "meldung": "kein Ton"})
        f.start()
        self.addCleanup(f.s.close)
        with self.assertRaises(ApiError) as cm:
            self.reg.call("ton.setzen", {"prozent": 30})
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_available"))

    def test_suchmaschine(self):
        self.reg.call("suchmaschine.setzen", {"name": "startpage"})
        self.assertEqual(Einstellungen(self.core, self.tmp).suchmaschine, "startpage")
        self.assertEqual(os.stat(os.path.join(self.tmp, "einstellungen.json")).st_mode & 0o777, 0o600)
        with self.assertRaises(ApiError):
            self.reg.call("suchmaschine.setzen", {"name": "evil"})
        with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
            f.write('{"suchmaschine": "evil"}')
        e = Einstellungen(self.core, self.tmp)
        self.assertEqual(e.suchmaschine, "duckduckgo")
        self.assertIn("ungültig", e.fehler)

    def test_kachel(self):
        self.reg.call("einstellungen.oeffnen", {})
        self.reg.call("einstellungen.oeffnen", {})
        t = list(self.core.tiles.values())
        self.assertEqual([x.art for x in t], ["einstellungen"])
        self.assertEqual([p.key for p in self.procs if p.key.startswith("sys-einstellungen-")],
                         ["sys-einstellungen-" + t[0].id])


class Darstellung(MitKern):
    def test_hintergrund_akzent_abstand_live(self):
        self.open("https://a.example/")
        vorher = dict(self.comp.shown)
        self.reg.call("darstellung.setzen", {"hintergrund": "#1C1C1E", "akzent": "#8944ab", "abstand": 24})
        self.assertEqual((self.core.bg, self.core.akzent, self.core.gap), ("#1c1c1e", "#8944ab", 24))
        self.assertEqual(self.comp.appearance, ("#1c1c1e", "#8944ab"))
        self.assertNotEqual(vorher, self.comp.shown)            # Kacheln neu gelegt (größerer Abstand)
        snap = self.core.snapshot()
        self.assertEqual(snap["darstellung"], {"bg": "#1c1c1e", "akzent": "#8944ab", "abstand": 24})
        self.assertEqual(self.core._ebene_bild()["bg"], "#1c1c1e")
        # gespeichert und beim nächsten Start angewendet
        e2 = Einstellungen(self.core, self.tmp)
        self.assertEqual(e2.werte["hintergrund"], "#1c1c1e")
        self.core.set_darstellung("#e8e8ed", "#0071e3", 12)
        e2.anwenden()
        self.assertEqual((self.core.bg, self.core.gap), ("#1c1c1e", 24))

    def test_ungueltige_werte(self):
        for bad in ({"hintergrund": "red"}, {"hintergrund": "#12345"}, {"hintergrund": "#1234567"},
                    {"akzent": "url(x)"}, {"abstand": 7}, {"abstand": 13}, {}):
            with self.assertRaises(ApiError, msg=bad):
                self.reg.call("darstellung.setzen", bad)
        self.assertEqual(self.core.bg, "#e8e8ed")

    def test_tastatur(self):
        self.reg.call("tastatur.setzen", {"layout": "de"})
        self.assertEqual(self.comp.keyboard, "de")
        for bad in ({"layout": "xx; exec rm"}, {"layout": "DE"}, {}):
            with self.assertRaises(ApiError):
                self.reg.call("tastatur.setzen", bad)
        self.assertEqual(Einstellungen(self.core, self.tmp).werte, {"tastatur": "de"})
        self.comp.keyboard = None
        Einstellungen(self.core, self.tmp).anwenden()
        self.assertEqual(self.comp.keyboard, "de")

    def test_zeitzone_nur_aus_der_liste(self):
        tab = os.path.join(self.tmp, "zone1970.tab")
        with open(tab, "w") as f:
            f.write("# Kommentar\nDE\t+5230+01322\tEurope/Berlin\n")
        self.e.zone_tab = tab
        f = FalscherDienst(self.sock, lambda a: {"ok": True, "ergebnis": {"zone": a["args"]["zone"]}})
        f.start()
        self.addCleanup(f.s.close)
        self.assertEqual(self.reg.call("zeitzone.setzen", {"zone": "Europe/Berlin"})["ergebnis"], {"zone": "Europe/Berlin"})
        with self.assertRaises(ApiError):
            self.reg.call("zeitzone.setzen", {"zone": "Mars/Olympus"})
        self.assertEqual(len(f.anfragen), 1)

    def test_kaputte_datei(self):
        for inhalt in ('{"abstand": 13}', '{"hintergrund": "javascript:"}', '{"tastatur": "de", "x": 1}', "[]"):
            with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
                f.write(inhalt)
            e = Einstellungen(self.core, self.tmp)
            self.assertEqual(e.werte, {}, inhalt)
            self.assertIn("ungültig", e.fehler)


@unittest.skipUnless(sys.platform.startswith("linux"), "SO_PEERCRED nur unter Linux")
class Peer(unittest.TestCase):
    def test_fremde_uid_wird_abgelehnt(self):
        tmp = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, tmp)
        pfad = os.path.join(tmp, "d.sock")
        srv = E.Server.__new__(E.Server)
        srv.dienst, srv.erlaubte_uid = E.Dienst(energie=E.Energie(run=Aufrufe({}))), os.getuid() + 1
        import socketserver
        socketserver.UnixStreamServer.__init__(srv, pfad, E._Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        c = socket.socket(socket.AF_UNIX)
        c.connect(pfad)
        c.sendall(b'{"befehl": "energie.neustart"}\n')
        self.assertIn(b"bad_peer", c.makefile("rb").readline())


if __name__ == "__main__":
    unittest.main()
