"""F5: Einstellungs-Dienst (feste Befehle, Backends mit Attrappen) und die Seite des Daemons."""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest

from onehumanity_os import commands, geraete
from onehumanity_os import einstellungen_dienst as E
from onehumanity_os.core import ApiError
from onehumanity_os.einstellungen import Einstellungen, bildschirm_aus_wirksam, stark_helligkeit, stromsparen_stand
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


class Profil(unittest.TestCase):
    """Energie-Profil (S0) mit nachgebauten sysfs-Bäumen."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.acpi = os.path.join(self.tmp, "acpi")
        self.cpufreq = os.path.join(self.tmp, "cpufreq")
        os.makedirs(self.acpi)
        os.makedirs(self.cpufreq)
        self.p = E.Profil(self.acpi, self.cpufreq)

    def schreibe(self, pfad, text):
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w") as f:
            f.write(text + "\n")

    def lies(self, pfad):
        with open(pfad) as f:
            return f.read().strip()

    def policies(self, datei, angebot_datei, wert, angebot, n=2):
        for i in range(n):
            o = os.path.join(self.cpufreq, "policy%d" % i)
            self.schreibe(os.path.join(o, datei), wert)
            self.schreibe(os.path.join(o, angebot_datei), angebot)

    def test_ohne_quelle_nicht_verfuegbar(self):
        with self.assertRaises(E.Fehler) as cm:
            self.p.status()
        self.assertEqual(cm.exception.code, "not_available")
        with self.assertRaises(E.Fehler):
            self.p.setzen("sparen")

    def test_platform_profile(self):
        self.schreibe(os.path.join(self.acpi, "platform_profile"), "balanced")
        self.schreibe(os.path.join(self.acpi, "platform_profile_choices"), "low-power balanced performance")
        self.assertEqual(self.p.status(), {"profil": "ausgeglichen", "quelle": "platform_profile", "wert": "balanced",
                                           "profile": ["sparen", "ausgeglichen", "leistung"]})
        self.assertEqual(self.p.setzen("sparen")["profil"], "sparen")
        self.assertEqual(self.lies(os.path.join(self.acpi, "platform_profile")), "low-power")

    def test_platform_profile_vor_cpu(self):
        self.schreibe(os.path.join(self.acpi, "platform_profile"), "quiet")
        self.schreibe(os.path.join(self.acpi, "platform_profile_choices"), "quiet balanced performance")
        self.policies("scaling_governor", "scaling_available_governors", "schedutil", "powersave schedutil")
        st = self.p.status()
        self.assertEqual((st["quelle"], st["profil"]), ("platform_profile", "sparen"))   # quiet zählt als Sparen
        self.p.setzen("leistung")
        self.assertEqual(self.lies(os.path.join(self.cpufreq, "policy0", "scaling_governor")), "schedutil")  # unberührt

    def test_epp_alle_policies(self):
        self.policies("energy_performance_preference", "energy_performance_available_preferences",
                      "balance_performance", "default performance balance_performance balance_power power")
        self.assertEqual(self.p.status()["quelle"], "cpu_epp")
        self.p.setzen("leistung")
        for i in range(2):
            self.assertEqual(self.lies(os.path.join(self.cpufreq, "policy%d" % i,
                                                    "energy_performance_preference")), "performance")

    def test_governor_nur_angebotene_werte(self):
        self.policies("scaling_governor", "scaling_available_governors", "ondemand", "ondemand performance")
        st = self.p.status()
        self.assertEqual((st["quelle"], st["profil"], st["profile"]), ("cpu_governor", "ausgeglichen",
                                                                       ["ausgeglichen", "leistung"]))
        with self.assertRaises(E.Fehler) as cm:
            self.p.setzen("sparen")                         # powersave bietet das Gerät nicht an
        self.assertEqual(cm.exception.code, "not_available")
        self.assertEqual(self.lies(os.path.join(self.cpufreq, "policy0", "scaling_governor")), "ondemand")

    def test_angebot_muss_bei_allen_policies_stehen(self):
        self.policies("scaling_governor", "scaling_available_governors", "schedutil", "powersave schedutil", n=1)
        o = os.path.join(self.cpufreq, "policy4")
        self.schreibe(os.path.join(o, "scaling_governor"), "schedutil")
        self.schreibe(os.path.join(o, "scaling_available_governors"), "schedutil performance")
        self.assertEqual(self.p.status()["profile"], ["ausgeglichen"])

    def test_falsche_werte(self):
        self.schreibe(os.path.join(self.acpi, "platform_profile"), "balanced")
        self.schreibe(os.path.join(self.acpi, "platform_profile_choices"), "balanced ; rm -rf / PERFORMANCE")
        self.assertEqual(self.p.status()["profile"], ["ausgeglichen"])  # nur saubere Wörter zählen
        for falsch in ("turbo", "", None, 1, ["sparen"]):
            with self.assertRaises(E.Fehler) as cm:
                self.p.setzen(falsch)
            self.assertEqual(cm.exception.code, "bad_params")

    def test_fremde_ordner_zaehlen_nicht(self):
        self.policies("scaling_governor", "scaling_available_governors", "powersave", "powersave performance", n=1)
        self.schreibe(os.path.join(self.cpufreq, "boost"), "1")
        self.schreibe(os.path.join(self.cpufreq, "policy0x", "scaling_governor"), "x")
        self.assertEqual(self.p.status()["profil"], "sparen")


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
                          wlan=E.Wlan(iwctl="/gibt/es/nicht"), energie=E.Energie(run=self.energie),
                          bluetooth=E.Bluetooth(run=Aufrufe({}), sysfs="/gibt/es/nicht"),
                          profil=E.Profil("/gibt/es/nicht", "/gibt/es/nicht"))

    def test_energie_profil_befehl(self):
        out = self.d.ausfuehren({"befehl": "energie.profil", "args": {"profil": "sparen"}})
        self.assertEqual((out["ok"], out["code"]), (False, "not_available"))
        out = self.d.ausfuehren({"befehl": "energie.profil", "args": {"profil": "sparen", "wert": "performance"}})
        self.assertEqual((out["ok"], out["code"]), (False, "bad_params"))   # keine freien sysfs-Werte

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
                         {"ton": False, "helligkeit": False, "wlan": False, "zeit": True, "bluetooth": False,
                          "profil": False})

    def test_energie_ruft_systemctl(self):
        self.assertTrue(self.d.ausfuehren({"befehl": "energie.neustart"})["ok"])
        self.assertEqual(self.energie.aufrufe, [["systemctl", "reboot"]])


BT = "/usr/bin/bluetoothctl"
BT_SHOW_AN = "Controller 00:1A:7D:DA:71:13 (public)\n\tName: geraet\n\tPowered: yes\n\tDiscoverable: no\n"
BT_GEKOPPELT = ("Device AA:BB:CC:DD:EE:01 Kopfh\u00f6rer\n"
                "\x1b[0;94mDevice AA:BB:CC:DD:EE:02 Maus\x1b[0m\n")


class BluetoothTexte(unittest.TestCase):
    def test_geraete_liste(self):
        text = ("Device AA:BB:CC:DD:EE:01 Kopfh\u00f6rer\n"
                "\x1b[1;39mDevice AA:BB:CC:DD:EE:02 Bo\x07se\tQC\x1b[0m\n"
                "Device AA:BB:CC:DD:EE:03 AA-BB-CC-DD-EE-03\n"      # Name = Adresse: leer
                "Device AA:BB:CC:DD:EE:01 doppelt\n"
                "Device aa:bb:cc:dd:ee:04 klein\n"                  # bluetoothctl schreibt groß: nicht erkannt
                "Controller 00:1A:7D:DA:71:13 geraet\n"
                "Device AA:BB:CC:DD:EE:05 " + "x" * 100 + "\n")
        self.assertEqual(E.geraete_liste(text), [
            {"adresse": "AA:BB:CC:DD:EE:01", "name": "Kopfh\u00f6rer"},
            {"adresse": "AA:BB:CC:DD:EE:02", "name": "BoseQC"},
            {"adresse": "AA:BB:CC:DD:EE:03", "name": ""},
            {"adresse": "AA:BB:CC:DD:EE:05", "name": "x" * 64}])
        self.assertEqual(E.geraete_liste(None), [])

    def test_schalter_und_adresse(self):
        self.assertTrue(E.schalter_wert(BT_SHOW_AN, "Powered"))
        self.assertFalse(E.schalter_wert("\tPowered: no\n", "Powered"))
        self.assertIsNone(E.schalter_wert("", "Powered"))
        self.assertEqual(E.pruefe_mac("aa:bb:cc:dd:ee:0f"), "AA:BB:CC:DD:EE:0F")
        for bad in ("", "AA:BB:CC:DD:EE", "AA:BB:CC:DD:EE:GG", "AA-BB-CC-DD-EE-FF", "AA:BB:CC:DD:EE:FF; rm",
                    None, 5, ["AA:BB:CC:DD:EE:FF"]):
            with self.assertRaises(E.Fehler, msg=repr(bad)):
                E.pruefe_mac(bad)


class Bluetooth(unittest.TestCase):
    """bluetoothctl mit Attrappe; Adapter und rfkill als Verzeichnisse im Temp-Ordner."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.sysfs = os.path.join(self.tmp, "bluetooth")
        self.rfkill = os.path.join(self.tmp, "rfkill")
        os.makedirs(os.path.join(self.sysfs, "hci0"))
        for n, typ in (("rfkill0", "wlan"), ("rfkill1", "bluetooth")):
            os.makedirs(os.path.join(self.rfkill, n))
            for datei, wert in (("type", typ), ("soft", "1")):
                with open(os.path.join(self.rfkill, n, datei), "w") as f:
                    f.write(wert + "\n")
        self.ctl = os.path.join(self.tmp, "bluetoothctl")
        open(self.ctl, "w").close()
        self.gekoppelt = BT_GEKOPPELT
        self.run = Aufrufe({(self.ctl, "show"): (0, BT_SHOW_AN), (self.ctl, "devices"): self.devices,
                            (self.ctl, "power"): (0, ""), (self.ctl, "--timeout"): (0, ""),
                            (self.ctl, "trust"): (0, ""), (self.ctl, "disconnect"): (0, ""),
                            (self.ctl, "remove"): (0, "")})
        self.bt = E.Bluetooth(run=self.run, ctl=self.ctl, sysfs=self.sysfs, rfkill=self.rfkill)

    def devices(self, args):
        if args[2:] == ["Paired"]:
            return 0, self.gekoppelt
        if args[2:] == ["Connected"]:
            return 0, "Device AA:BB:CC:DD:EE:02 Maus\n"
        return 0, self.gekoppelt + "Device AA:BB:CC:DD:EE:09 Lautsprecher\n"

    def soft(self, n):
        with open(os.path.join(self.rfkill, n, "soft")) as f:
            return f.read().strip()

    def test_status(self):
        self.assertEqual(self.bt.status(), {"an": True, "geraete": [
            {"adresse": "AA:BB:CC:DD:EE:01", "name": "Kopfh\u00f6rer", "verbunden": False},
            {"adresse": "AA:BB:CC:DD:EE:02", "name": "Maus", "verbunden": True}]})
        self.run.antworten[(self.ctl, "show")] = (0, "\tPowered: no\n")
        self.assertEqual(self.bt.status(), {"an": False, "geraete": []})

    def test_ohne_adapter_oder_ohne_bluez(self):
        os.rmdir(os.path.join(self.sysfs, "hci0"))
        with self.assertRaises(E.Fehler) as cm:
            self.bt.status()
        self.assertEqual(cm.exception.code, "not_available")
        os.mkdir(os.path.join(self.sysfs, "hci0"))
        os.unlink(self.ctl)
        with self.assertRaises(E.Fehler):
            self.bt.schalten(True)
        self.assertEqual(self.run.aufrufe, [])                               # nie aufgerufen

    def test_einschalten_loest_nur_die_bluetooth_sperre(self):
        self.bt.schalten(True)
        self.assertIn([self.ctl, "power", "on"], self.run.aufrufe)
        self.assertEqual((self.soft("rfkill0"), self.soft("rfkill1")), ("1", "0"))   # WLAN-Sperre bleibt
        self.bt.schalten(False)
        self.assertIn([self.ctl, "power", "off"], self.run.aufrufe)
        for bad in ("an", 1, None):
            with self.assertRaises(E.Fehler):
                self.bt.schalten(bad)

    def test_suchen_zeigt_nur_neue(self):
        self.assertEqual(self.bt.suchen(), {"gefunden": [{"adresse": "AA:BB:CC:DD:EE:09", "name": "Lautsprecher"}]})
        self.assertIn([self.ctl, "--timeout", "8", "scan", "on"], self.run.aufrufe)

    def test_verbinden_koppelt_falls_noetig(self):
        eingaben = []
        echt = self.run

        def run(args, timeout=10, stdin=None):
            eingaben.append(stdin)
            return echt(args, timeout)
        self.bt.run = run
        self.bt.verbinden("aa:bb:cc:dd:ee:09")
        aufrufe = [a[1:] for a in self.run.aufrufe if a[1] != "devices" and a[1] != "show"]
        self.assertEqual(aufrufe, [["--timeout", "20", "pair", "AA:BB:CC:DD:EE:09"], ["trust", "AA:BB:CC:DD:EE:09"],
                                   ["--timeout", "15", "connect", "AA:BB:CC:DD:EE:09"]])
        self.assertIn(b"yes\n", eingaben)                                  # Bestätigung, keine PIN
        self.run.aufrufe.clear()
        self.bt.verbinden("AA:BB:CC:DD:EE:01")                            # schon gekoppelt: nur verbinden
        self.assertEqual([a[1:] for a in self.run.aufrufe if a[1] in ("--timeout", "trust")],
                         [["--timeout", "15", "connect", "AA:BB:CC:DD:EE:01"]])

    def test_fehler_beim_koppeln(self):
        self.run.antworten[(self.ctl, "--timeout")] = (0, "Failed to pair: org.bluez.Error.AuthenticationFailed")
        with self.assertRaises(E.Fehler) as cm:
            self.bt.verbinden("AA:BB:CC:DD:EE:09")
        self.assertEqual(cm.exception.code, "failed")

    def test_trennen_entfernen_pruefen_die_adresse(self):
        self.bt.trennen("AA:BB:CC:DD:EE:02")
        self.bt.entfernen("AA:BB:CC:DD:EE:01")
        self.assertIn([self.ctl, "disconnect", "AA:BB:CC:DD:EE:02"], self.run.aufrufe)
        self.assertIn([self.ctl, "remove", "AA:BB:CC:DD:EE:01"], self.run.aufrufe)
        n = len(self.run.aufrufe)
        for bad in ("AA:BB:CC:DD:EE:02 --help", "-x", ""):
            with self.assertRaises(E.Fehler):
                self.bt.trennen(bad)
        self.assertEqual(len(self.run.aufrufe), n)

    def test_befehle_im_dienst(self):
        d = E.Dienst(energie=E.Energie(run=Aufrufe({})), bluetooth=self.bt)
        self.assertTrue(d.ausfuehren({"befehl": "bluetooth.status"})["ok"])
        self.assertFalse(d.ausfuehren({"befehl": "bluetooth.verbinden", "args": {"adresse": "x"}})["ok"])
        self.assertFalse(d.ausfuehren({"befehl": "bluetooth.schalten", "args": {"an": True, "x": 1}})["ok"])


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
        self.assertEqual(self.z.status(), {"zone": "Europe/Berlin", "synchron": None})
        self.run.aufrufe.clear()
        self.z.zone("UTC")
        self.assertEqual(self.run.aufrufe[0], ["timedatectl", "set-timezone", "UTC"])

    def test_synchron_und_synchronisieren(self):
        self.z.run = Aufrufe({("timedatectl", "show"): (0, "yes\n"), "timedatectl": (0, ""),
                              "systemctl": (0, "")})
        self.assertTrue(self.z.status()["synchron"])
        self.z.synchronisieren()
        self.assertIn(["timedatectl", "set-ntp", "true"], self.z.run.aufrufe)
        self.assertIn(["systemctl", "restart", "systemd-timesyncd.service"], self.z.run.aufrufe)
        self.z.run = Aufrufe({("timedatectl", "show"): (0, "no\n")})
        self.assertIs(self.z.status()["synchron"], False)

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
        self.assertEqual(self.z.status()["zone"], "UTC")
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

    def test_kurze_wartezeit(self):
        # Updater U3: Beim Beenden wartet der Daemon nur kurz auf den Dienst (sauber_melden), sonst self.timeout
        stumm = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(stumm.close)
        stumm.bind(self.sock)
        stumm.listen(4)                            # nimmt an, antwortet nie
        t0 = time.monotonic()
        with self.assertRaises(ApiError) as cm:
            self.e.dienst("update.sauber", {"version": "0.1.0"}, timeout=0.2)
        self.assertLess(time.monotonic() - t0, 1.5)
        self.assertEqual(cm.exception.code, "service_unavailable")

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


class StromsparenStand(unittest.TestCase):
    """Stromsparen (3f, S1): Einstellung + Stromlage -> wirksam, stark, Grund. Reine Funktion."""
    DESKTOP = geraete.stromlage({"verfuegbar": False}, 3)
    OHNE_AKKU = geraete.stromlage({"verfuegbar": False}, None)                     # z. B. ARM-Gerät ohne DMI
    VM = geraete.stromlage({"verfuegbar": False}, 1, "qemu")                       # wie die Test-VM (3ze)
    VM_MIT_AKKU = geraete.stromlage({"verfuegbar": True, "netzteil": False}, None, "oracle")   # Akku vom Wirt
    MINI_PC = geraete.stromlage({"verfuegbar": True, "netzteil": False}, 35)       # Akku = Fehlmeldung
    LAPTOP_AKKU = geraete.stromlage({"verfuegbar": True, "netzteil": False}, 10)
    LAPTOP_NETZ = geraete.stromlage({"verfuegbar": True, "netzteil": True}, 10)

    def test_tabelle(self):
        for modus, lage, wirksam, stark, grund in (
                ("automatisch", self.VM, False, False, "vm"),                    # seit 21.12. (3zj): läuft frei
                ("automatisch", self.VM_MIT_AKKU, True, True, "akkubetrieb"),    # meldet sie Akkubetrieb: stark
                ("automatisch", self.OHNE_AKKU, False, False, "kein_akku"),
                ("automatisch", self.DESKTOP, False, False, "kein_akku"),
                ("automatisch", self.MINI_PC, False, False, "kein_laptop"),
                ("automatisch", self.LAPTOP_AKKU, True, True, "akkubetrieb"),
                ("automatisch", self.LAPTOP_NETZ, False, False, "netzteil"),     # wirkt erst im Akkubetrieb
                ("an", self.VM, True, False, "an"),
                ("an", self.LAPTOP_NETZ, True, False, "an"),
                ("an", self.MINI_PC, True, False, "an"),                         # Fehlmeldung: kein Akkubetrieb
                ("an", self.LAPTOP_AKKU, True, True, "akkubetrieb"),
                ("aus", self.LAPTOP_AKKU, False, False, "aus"),
                ("aus", self.VM, False, False, "aus")):
            st = stromsparen_stand(modus, lage)
            self.assertEqual((st["modus"], st["wirksam"], st["stark"], st["grund"]), (modus, wirksam, stark, grund),
                             (modus, lage))
            self.assertEqual(st["netzteil"], not lage["akkubetrieb"])           # Variable netzteil: unabhängig vom Modus
        self.assertEqual(stromsparen_stand("automatisch", {})["grund"], "kein_akku")
        self.assertEqual(stromsparen_stand("automatisch", {"vm": "qemu"})["grund"], "vm")


class Stromsparen(MitKern):
    def lage(self, akku_status=None, gehaeuse_typ=None, mains=None, vm=None):
        """Test-Backend: Attrappen von power_supply, DMI und systemd-detect-virt, Gerätestatus einmal lesen."""
        strom = os.path.join(self.tmp, "ps")
        shutil.rmtree(strom, ignore_errors=True)
        os.makedirs(strom)
        dmi = os.path.join(self.tmp, "chassis_type")
        if gehaeuse_typ is not None:
            with open(dmi, "w") as f:
                f.write("%d\n" % gehaeuse_typ)
        for name, werte in (("BAT0", akku_status and {"type": "Battery", "capacity": 50, "status": akku_status}),
                            ("AC", mains is not None and {"type": "Mains", "online": int(mains)})):
            if werte:
                os.makedirs(os.path.join(strom, name))
                for k, v in werte.items():
                    with open(os.path.join(strom, name, k), "w") as f:
                        f.write("%s\n" % v)
        self.e.geraete = geraete.Status(self.core.notify, strom=strom, netz_wurzel=self.tmp, route="/nonexistent",
                                        funk="/nonexistent", bt=self.tmp, gehaeuse_pfad=dmi,
                                        virt_befehl=("echo", vm) if vm else ("/nonexistent",))
        self.e.geraete.lokal()
        return self.e.stromsparen_zustand()

    def test_vm_automatisch_laeuft_frei(self):
        # Entscheidung vom 21.12. (PLAN.md 3zj, „Alle laufen frei“): „automatisch“ wirkt nur im Akkubetrieb, in einer
        # VM ohne Akku also nicht (von 3ze bis dahin sparte es dort leicht)
        st = self.lage(gehaeuse_typ=1, vm="qemu")                         # wie in der Test-VM
        self.assertEqual(st, {"modus": "automatisch", "wirksam": False, "stark": False, "grund": "vm",
                              "laptop": False, "netzteil": True})
        self.assertEqual(self.e.geraete.wert()["strom"]["vm"], "qemu")

    def test_standard_automatisch_ohne_akku_aus(self):
        st = self.lage()                                                  # echte Hardware ohne Akku, keine VM
        self.assertEqual(st, {"modus": "automatisch", "wirksam": False, "stark": False, "grund": "kein_akku",
                              "laptop": False, "netzteil": True})
        z = self.e.zustand()
        self.assertEqual(z["stromsparen"], st)
        self.assertEqual(z["stromsparen_modi"], ["aus", "an", "automatisch"])

    def test_laptop_wechsel_akku_netzteil(self):
        st = self.lage("Discharging", 9, mains=False)
        self.assertEqual((st["wirksam"], st["stark"], st["grund"], st["netzteil"]), (True, True, "akkubetrieb", False))
        st = self.lage("Charging", 9, mains=True)
        self.assertEqual((st["wirksam"], st["stark"], st["grund"], st["netzteil"]), (False, False, "netzteil", True))
        st = self.lage("Discharging", 35)                                   # Mini-PC meldet einen Akku
        self.assertEqual((st["wirksam"], st["grund"], st["laptop"]), (False, "kein_laptop", False))

    def test_befehl_speichert_und_prueft(self):
        self.lage()
        st = self.reg.call("stromsparen.setzen", {"modus": "an"})["ergebnis"]
        self.assertEqual((st["modus"], st["wirksam"], st["grund"]), ("an", True, "an"))
        self.assertEqual(Einstellungen(self.core, self.tmp).stromsparen, "an")
        for bad in ({"modus": "immer"}, {"modus": 1}, {"modus": ["an"]}, {}):
            with self.assertRaises(ApiError):
                self.reg.call("stromsparen.setzen", bad)
        with self.assertRaises(ApiError):
            self.e.stromsparen_setzen(["an"])
        self.reg.call("stromsparen.setzen", {"modus": "aus"})
        self.assertEqual(self.e.stromsparen_zustand()["grund"], "aus")
        with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
            f.write('{"stromsparen": "immer"}')
        e = Einstellungen(self.core, self.tmp)
        self.assertEqual(e.stromsparen, "automatisch")
        self.assertIn("stromsparen", e.fehler)


class StarkeMassnahmen(unittest.TestCase):
    """S5: reine Regeln der stärkeren Maßnahmen."""

    def test_bildschirm_aus(self):
        self.assertEqual([bildschirm_aus_wirksam(m, False) for m in (0, 1, 2, 5, 10, 30)], [0, 1, 2, 5, 10, 30])
        # am Akku höchstens 2 min, auch statt "nie"; kürzer bleibt kürzer
        self.assertEqual([bildschirm_aus_wirksam(m, True) for m in (0, 1, 2, 5, 10, 30)], [2, 1, 2, 2, 2, 2])

    def test_helligkeit(self):
        self.assertEqual([stark_helligkeit(p) for p in (100, 50, 25, 20, 5)], [80, 30, 5, 5, 5])


class Stark(MitKern):
    """S5: Umschalten im Takt des Gerätestatus; Profil und Helligkeit über einen falschen Einstellungs-Dienst."""

    lage = Stromsparen.lage

    def falscher_dienst(self, profil="ausgeglichen", prozent=60, profile=("sparen", "ausgeglichen", "leistung"),
                        hell=True):
        stand = {"profil": profil, "prozent": prozent}
        aufrufe = []

        def dienst(befehl, args=None):
            aufrufe.append((befehl, args))
            if befehl == "status":
                return {"profil": {"verfuegbar": bool(profile), "profil": stand["profil"], "profile": list(profile)},
                        "helligkeit": {"verfuegbar": hell, "prozent": stand["prozent"]}}
            if befehl == "energie.profil":
                stand["profil"] = args["profil"]
            elif befehl == "helligkeit.setzen":
                stand["prozent"] = args["prozent"]
            else:
                raise AssertionError(befehl)
            return {}
        self.e.dienst = dienst
        return stand, aufrufe

    def test_bildschirm_aus_am_akku_und_zurueck(self):
        self.falscher_dienst(profile=(), hell=False)
        self.e.bildschirm_aus_setzen(10)
        self.assertEqual(self.core.bildschirm_aus_s, 600)
        self.lage("Discharging", 9, mains=False)               # Laptop am Akku
        with self.assertLogs("onehumanity_os.einstellungen", "INFO") as logs:
            self.e._stark_pruefen()
        self.assertTrue(self.e.stark)
        self.assertEqual(self.core.bildschirm_aus_s, 120)
        self.assertIn("Stärkere Maßnahmen (Stromsparen im Akkubetrieb): an", "\n".join(logs.output))
        self.e.bildschirm_aus_setzen(1)                        # kürzer als 2 min: bleibt
        self.assertEqual(self.core.bildschirm_aus_s, 60)
        self.e.bildschirm_aus_setzen(0)                        # "nie" gilt am Akku nicht
        self.assertEqual(self.core.bildschirm_aus_s, 120)
        self.e.bildschirm_aus_setzen(10)
        self.e._stark_pruefen()                                # nichts geändert: nichts zu tun
        self.assertEqual(self.core.bildschirm_aus_s, 120)
        self.lage("Charging", 9, mains=True)                   # Netzteil: wieder die eigene Einstellung
        self.e._stark_pruefen()
        self.assertFalse(self.e.stark)
        self.assertEqual(self.core.bildschirm_aus_s, 600)
        self.assertEqual(self.e.bildschirm_aus, 10)            # gespeichert bleibt die eigene Einstellung

    def test_nur_solange_stromsparen_wirkt(self):
        self.falscher_dienst(profile=(), hell=False)
        self.lage("Discharging", 9, mains=False)
        self.reg.call("stromsparen.setzen", {"modus": "aus"})
        self.e._stark_pruefen()
        self.assertFalse(self.e.stark)
        self.reg.call("stromsparen.setzen", {"modus": "an"})    # an: am Akku auch die stärkeren
        self.e._stark_pruefen()
        self.assertTrue(self.e.stark)
        self.lage()                                            # ohne Akku (VM): nie
        self.e._stark_pruefen()
        self.assertFalse(self.e.stark)

    def test_profil_und_helligkeit(self):
        stand, aufrufe = self.falscher_dienst()
        self.e.stark = True
        self.e._stark_dienst()
        self.assertEqual(stand, {"profil": "sparen", "prozent": 40})
        self.e._stark_dienst()                                 # zweimal: nichts Neues
        self.assertEqual(stand, {"profil": "sparen", "prozent": 40})
        self.e.stark = False
        self.e._stark_dienst()
        self.assertEqual(stand, {"profil": "ausgeglichen", "prozent": 60})

    def test_selbst_geaendert_bleibt(self):
        stand, _ = self.falscher_dienst()
        self.e.stark = True
        self.e._stark_dienst()
        stand.update(profil="leistung", prozent=70)            # am Akku selbst umgestellt
        self.e.stark = False
        self.e._stark_dienst()
        self.assertEqual(stand, {"profil": "leistung", "prozent": 70})

    def test_ohne_profile_und_hintergrundbeleuchtung_nichts(self):
        stand, aufrufe = self.falscher_dienst(profile=(), hell=False)   # wie in der VM
        self.e.stark = True
        self.e._stark_dienst()
        self.assertEqual([a[0] for a in aufrufe], ["status"])

    def test_gedimmt_aendert_nur_den_wert_fuers_wecken(self):
        stand, aufrufe = self.falscher_dienst(prozent=18)      # S0 hat von 60 auf 18 gedimmt
        self.e._vor_dimmen = 60
        self.e.stark = True
        self.e._stark_dienst()
        self.assertEqual(self.e._vor_dimmen, 40)               # das Wecken bringt 40
        self.assertEqual(stand["prozent"], 18)
        self.assertNotIn("helligkeit.setzen", [a[0] for a in aufrufe])
        self.e.stark = False                                   # Netzteil, noch gedimmt: das Wecken bringt 60
        self.e._stark_dienst()
        self.assertEqual(self.e._vor_dimmen, 60)

    def test_ohne_dienst_nur_warnung(self):
        versuche = []

        def kaputt(befehl, args=None):
            versuche.append(befehl)
            raise ApiError(503, "service_unavailable", "Einstellungs-Dienst nicht erreichbar")
        self.e.dienst = kaputt
        self.e.stark = True
        with self.assertLogs("onehumanity_os.einstellungen", "WARNING") as logs:
            self.e._stark_dienst(pause=0)
        self.assertIn("nicht erreichbar", logs.output[0])
        self.assertEqual(len(versuche), 6)                     # wartet auf den Dienst (startet unabhängig)

    def test_dienst_kommt_spaeter(self):
        stand, _ = self.falscher_dienst()
        echt, fehlt = self.e.dienst, [2]

        def dienst(befehl, args=None):
            if fehlt[0]:
                fehlt[0] -= 1
                raise ApiError(503, "service_unavailable", "Einstellungs-Dienst nicht erreichbar")
            return echt(befehl, args)
        self.e.dienst = dienst
        self.e.stark = True
        self.e._stark_dienst(pause=0)
        self.assertEqual(stand, {"profil": "sparen", "prozent": 40})

    def test_neuer_stand_beim_warten(self):
        stand, _ = self.falscher_dienst()

        def dienst(befehl, args=None):
            self.e.stark = False                               # inzwischen wieder am Netzteil
            raise ApiError(503, "service_unavailable", "Einstellungs-Dienst nicht erreichbar")
        self.e.dienst = dienst
        self.e.stark = True
        with self.assertRaises(AssertionError):                # still: den neuen Stand setzt der nächste Thread um
            with self.assertLogs("onehumanity_os.einstellungen", "WARNING"):
                self.e._stark_dienst(pause=0)
        self.assertEqual((stand, self.e._vor_stark_profil, self.e._vor_stark_hell),
                         ({"profil": "ausgeglichen", "prozent": 60}, None, None))

    # --- Neustart des Daemons oder des Geräts mitten im Akkubetrieb -------------------------------------------
    def _warte_auf_stark(self):
        for t in threading.enumerate():
            if t.name == "stark":
                t.join(5)

    def _neustart(self):
        self.e = Einstellungen(self.core, self.tmp, socket_pfad=self.sock, timeout=2)

    def test_neustart_am_akku_nicht_doppelt(self):
        stand, _ = self.falscher_dienst()
        self.e.stark = True
        self.e._stark_dienst()
        self.assertEqual(stand, {"profil": "sparen", "prozent": 40})
        pfad = os.path.join(self.tmp, "stromsparen-stark.json")
        with open(pfad) as f:
            self.assertEqual(json.load(f), {"profil": "ausgeglichen", "helligkeit": [60, 40]})
        self.assertEqual(os.stat(pfad).st_mode & 0o777, 0o600)
        # Neustart des Geräts: systemd-backlight bringt 40 zurück, das Profil hat sysfs vergessen
        self._neustart()
        stand, _ = self.falscher_dienst(profil="ausgeglichen", prozent=40)
        self.assertEqual((self.e._vor_stark_profil, self.e._vor_stark_hell), ("ausgeglichen", (60, 40)))
        self.e.stark = True
        self.e._stark_dienst()
        self.assertEqual(stand, {"profil": "sparen", "prozent": 40})      # wieder Sparen, aber nicht noch dunkler
        self.e.stark = False
        self.e._stark_dienst()
        self.assertEqual(stand, {"profil": "ausgeglichen", "prozent": 60})
        self.assertFalse(os.path.exists(pfad))

    def test_erster_takt_am_netzteil_nimmt_zurueck(self):
        self.falscher_dienst()
        self.e.stark = True
        self.e._stark_dienst()                                 # am Akku umgestellt, dann Neustart am Netzteil
        self._neustart()
        stand, _ = self.falscher_dienst(profil="sparen", prozent=40)
        self.lage("Charging", 9, mains=True)
        with self.assertRaises(AssertionError):                # kein "aus" im Journal: es war hier nie "an"
            with self.assertLogs("onehumanity_os.einstellungen", "INFO"):
                self.e._stark_pruefen()
        self._warte_auf_stark()
        self.assertIs(self.e.stark, False)
        self.assertEqual(stand, {"profil": "ausgeglichen", "prozent": 60})

    def test_erster_takt_ohne_gemerktes_ruehrt_nichts_an(self):
        stand, aufrufe = self.falscher_dienst(profil="sparen", prozent=30)     # so vorgefunden
        self.lage("Charging", 9, mains=True)
        self.e._stark_pruefen()
        self._warte_auf_stark()
        self.assertIs(self.e.stark, False)
        self.assertEqual(aufrufe, [])                          # nicht einmal gefragt
        self.assertEqual(stand, {"profil": "sparen", "prozent": 30})

    def test_start_profil_nicht_zwischen_die_staerkeren(self):
        stand, aufrufe = self.falscher_dienst()
        self.e._setzen({"energie_profil": "leistung"})
        self.e.stark = True                                    # am Akku: "Sparen" kommt von _stark_dienst
        self.e._profil_anwenden(versuche=1, pause=0)
        self.assertEqual(aufrufe, [])
        self.e.stark = None                                    # noch nicht geprüft: das gespeicherte
        self.e._profil_anwenden(versuche=1, pause=0)
        self.assertEqual(stand["profil"], "leistung")
        self.e.stark = True
        self.e._stark_dienst()
        self.assertEqual(stand["profil"], "sparen")
        self.e.stark = False                                   # Netzteil: das gespeicherte
        self.e._stark_dienst()
        self.assertEqual(stand["profil"], "leistung")

    def test_gemerkte_datei_kaputt(self):
        pfad = os.path.join(self.tmp, "stromsparen-stark.json")
        for inhalt in ('{"profil": "turbo"}', '{"helligkeit": [60]}', '{"helligkeit": [60, true]}',
                       '{"helligkeit": [60, 140]}', '{"helligkeit": "60"}', '{"x": 1}', '[]', 'kaputt',
                       '{"profil": "sparen"' + " " * 2000 + '}'):
            with open(pfad, "w") as f:
                f.write(inhalt)
            with self.assertLogs("onehumanity_os.einstellungen", "WARNING"):
                self._neustart()
            self.assertEqual((self.e._vor_stark_profil, self.e._vor_stark_hell), (None, None), inhalt)
        os.unlink(pfad)
        andere = os.path.join(self.tmp, "andere.json")
        with open(andere, "w") as f:
            f.write('{"profil": "leistung"}')
        os.symlink(andere, pfad)                               # kein Verweis
        with self.assertLogs("onehumanity_os.einstellungen", "WARNING"):
            self._neustart()
        self.assertEqual(self.e._vor_stark_profil, None)
        os.unlink(pfad)
        with open(pfad, "w") as f:
            f.write('{"profil": "leistung", "helligkeit": [70, 50]}')
        self._neustart()
        self.assertEqual((self.e._vor_stark_profil, self.e._vor_stark_hell), ("leistung", (70, 50)))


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
        self.assertEqual(self.core.bg, "#000000")      # Standard: Schwarz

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

    def test_sprache(self):
        self.core.extra_state["sprache"] = self.e.sprache_zustand
        self.assertEqual(self.core.snapshot()["sprache"], "de")               # Standard: Deutsch
        v = self.core.version
        self.assertEqual(self.reg.call("sprache.setzen", {"sprache": "en"})["ergebnis"], {"sprache": "en"})
        self.assertGreater(self.core.version, v)                             # Leiste und Seiten folgen sofort
        self.assertEqual(self.core.snapshot()["sprache"], "en")
        self.assertEqual(Einstellungen(self.core, self.tmp).sprache, "en")
        for bad in ({"sprache": "fr"}, {"sprache": "EN"}, {}):
            with self.assertRaises(ApiError, msg=repr(bad)):
                self.reg.call("sprache.setzen", bad)
        z = self.e.zustand()
        self.assertEqual((z["sprache"], [x["name"] for x in z["sprachen"]]), ("en", ["de", "en"]))

    def test_geraete_befehle_frischen_den_status_auf(self):
        f = FalscherDienst(self.sock, lambda a: {"ok": True, "ergebnis": {}})
        f.start()
        self.addCleanup(f.s.close)
        geweckt = []
        self.e.geraete.aktualisieren = lambda: geweckt.append(1)
        self.reg.call("bluetooth.schalten", {"an": "an"})
        self.reg.call("bluetooth.verbinden", {"adresse": "AA:BB:CC:DD:EE:01"})
        self.assertEqual([a["befehl"] for a in f.anfragen], ["bluetooth.schalten", "bluetooth.verbinden"])
        self.assertEqual(f.anfragen[0]["args"], {"an": True})
        self.assertEqual(len(geweckt), 2)
        with self.assertRaises(ApiError):
            self.reg.call("bluetooth.verbinden", {"adresse": "AA:BB:CC:DD:EE:01:02"})   # zu lang

    def test_bereich_springen(self):
        self.assertEqual(self.e.bereich_warten(-1, timeout=0), {"nr": 0, "bereich": None})
        self.reg.call("einstellungen.oeffnen", {"bereich": "bluetooth"})
        self.assertEqual(self.e.bereich_warten(0, timeout=0), {"nr": 1, "bereich": "bluetooth"})
        with self.assertRaises(ApiError):
            self.reg.call("einstellungen.oeffnen", {"bereich": "root"})

    def test_zeitzonen_mit_laendern(self):
        """3zh: Länder je Zone aus Spalte 1 (das eigene zuerst), damit die Seiten das Land zeigen und eine Zone auch
        über ein Land ohne eigene finden (Dänemark: Europe/Berlin). Ungültige Kürzel fallen weg; UTC hat keins."""
        from onehumanity_os.einstellungen import zeitzonen, zeitzonen_laender
        tab = os.path.join(self.tmp, "zone1970.tab")
        with open(tab, "w") as f:
            f.write("# Kommentar\nDE,DK,NO,SE,SJ\t+5230+01322\tEurope/Berlin\tmost of Germany\n"
                    "CH,DE,LI\t+4723+00832\tEurope/Zurich\tBüsingen\nxx,FR\t+4852+00220\tEurope/Paris\n"
                    "1\t+0\tEtc/Kaputt\nzu kurz\n")
        self.assertEqual(zeitzonen(tab), ["Etc/Kaputt", "Europe/Berlin", "Europe/Paris", "Europe/Zurich", "UTC"])
        self.assertEqual(zeitzonen_laender(tab), {"Europe/Berlin": ["DE", "DK", "NO", "SE", "SJ"],
                                                  "Europe/Zurich": ["CH", "DE", "LI"], "Europe/Paris": ["FR"]})
        self.assertEqual(zeitzonen_laender(os.path.join(self.tmp, "fehlt.tab")), {})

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

    def test_zeit_synchronisieren(self):
        f = FalscherDienst(self.sock, lambda a: {"ok": True, "ergebnis": {"zone": "UTC", "synchron": False}})
        f.start()
        self.addCleanup(f.s.close)
        self.assertEqual(self.reg.call("zeit.synchronisieren", {})["ergebnis"], {"zone": "UTC", "synchron": False})
        self.assertEqual([(a["befehl"], a["args"]) for a in f.anfragen], [("zeit.synchronisieren", {})])
        from onehumanity_os.server import EINSTELLUNGEN_BEFEHLE
        self.assertIn("zeit.synchronisieren", EINSTELLUNGEN_BEFEHLE)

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
