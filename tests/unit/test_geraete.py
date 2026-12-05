"""Gerätestatus für die Leiste (geraete.py): Akku, Netz, Bluetooth-Adapter, Status mit Attrappen."""
import os
import shutil
import tempfile
import unittest

from onehumanity_os import geraete as G

ROUTE_KOPF = "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
FUNK_KOPF = ("Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE\n"
             " face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22\n")


class Baum(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.strom = os.path.join(self.tmp, "power_supply")
        self.netz = os.path.join(self.tmp, "net")
        self.bt = os.path.join(self.tmp, "bluetooth")
        self.route = os.path.join(self.tmp, "route")
        self.funk = os.path.join(self.tmp, "wireless")
        for d in (self.strom, self.netz, self.bt):
            os.mkdir(d)
        self.schreibe(self.route, ROUTE_KOPF)
        self.schreibe(self.funk, FUNK_KOPF)

    def schreibe(self, pfad, text):
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w") as f:
            f.write(text)

    def quelle(self, name, **werte):
        for k, v in werte.items():
            self.schreibe(os.path.join(self.strom, name, k), "%s\n" % v)

    def schnittstelle(self, name, funk=False, carrier=None, geraet=True):
        d = os.path.join(self.netz, name)
        os.makedirs(d, exist_ok=True)
        if funk:
            os.mkdir(os.path.join(d, "wireless"))
        if carrier is not None:
            self.schreibe(os.path.join(d, "carrier"), "%d\n" % carrier)
        if geraet:
            os.mkdir(os.path.join(d, "device"))

    def standardroute(self, *zeilen):
        """zeilen: (Schnittstelle, Flags hex, Metrik)"""
        self.schreibe(self.route, ROUTE_KOPF + "".join(
            "%s\t00000000\t0102A8C0\t%s\t0\t0\t%d\t00000000\t0\t0\t0\n" % z for z in zeilen) +
            "eth9\t0002A8C0\t00000000\t0001\t0\t0\t0\t00FFFFFF\t0\t0\t0\n")      # kein Standard (Netzroute)


class Akku(Baum):
    def test_kein_akku(self):
        self.assertEqual(G.akku(self.strom), {"verfuegbar": False})
        self.quelle("AC", type="Mains", online=1)
        self.assertEqual(G.akku(self.strom), {"verfuegbar": False})        # Desktop am Netz: kein Symbol
        self.assertEqual(G.akku(os.path.join(self.tmp, "fehlt")), {"verfuegbar": False})

    def test_entladen(self):
        self.quelle("BAT0", type="Battery", present=1, capacity=80, status="Discharging", energy_full=50000000)
        self.quelle("AC", type="Mains", online=0)
        self.assertEqual(G.akku(self.strom), {"verfuegbar": True, "prozent": 80, "laedt": False, "voll": False,
                                              "netzteil": False})

    def test_laedt_und_voll(self):
        self.quelle("BAT0", type="Battery", capacity=42, status="Charging")
        a = G.akku(self.strom)
        self.assertEqual((a["prozent"], a["laedt"], a["voll"], a["netzteil"]), (42, True, False, True))
        self.quelle("BAT0", type="Battery", capacity=100, status="Full")
        a = G.akku(self.strom)
        self.assertEqual((a["laedt"], a["voll"], a["netzteil"]), (False, True, True))
        # "Not charging" bei 100 % am Netzteil (Ladegrenze): voll, nicht ladend
        self.quelle("BAT0", type="Battery", capacity=100, status="Not charging")
        self.quelle("AC", type="Mains", online=1)
        a = G.akku(self.strom)
        self.assertEqual((a["laedt"], a["voll"], a["netzteil"]), (False, True, True))

    def test_zwei_akkus_nach_kapazitaet(self):
        self.quelle("BAT0", type="Battery", capacity=100, status="Discharging", energy_full=20)
        self.quelle("BAT1", type="Battery", capacity=40, status="Discharging", charge_full=60)
        self.assertEqual(G.akku(self.strom)["prozent"], 55)                # (100*20 + 40*60) / 80

    def test_zubehoer_und_fehlende_zaehlen_nicht(self):
        self.quelle("hidpp_battery_0", type="Battery", scope="Device", capacity=5, status="Discharging")
        self.quelle("BAT1", type="Battery", present=0, capacity=0)
        self.quelle("BAT2", type="Battery", capacity="kaputt")
        self.assertEqual(G.akku(self.strom), {"verfuegbar": False})
        self.quelle("BAT0", type="Battery", capacity=150, status="Discharging")   # Firmware meldet zu viel
        self.assertEqual(G.akku(self.strom)["prozent"], 100)

    def test_fremde_namen_werden_ignoriert(self):
        self.quelle("BAT 0", type="Battery", capacity=50)
        self.assertEqual(G.akku(self.strom), {"verfuegbar": False})


class Netz(Baum):
    def n(self):
        return G.netz(self.netz, self.route, self.funk)

    def test_lan_mit_route(self):
        self.schnittstelle("lo", geraet=False)
        self.schnittstelle("enp0s1", carrier=1)
        self.standardroute(("enp0s1", "0003", 100))
        self.assertEqual(self.n(), {"art": "lan", "geraet": "enp0s1", "verbunden": True})
        self.assertTrue(G.lan_verbunden(self.netz, self.route))

    def test_wlan_mit_empfang(self):
        self.schnittstelle("wlan0", funk=True)
        self.standardroute(("wlan0", "0003", 600))
        self.schreibe(self.funk, FUNK_KOPF + " wlan0: 0000   52.  -58.  -256        0      0      0      0     12        0\n")
        self.assertEqual(self.n(), {"art": "wlan", "geraet": "wlan0", "verbunden": True, "staerke": 3})
        self.schreibe(self.funk, FUNK_KOPF + " wlan0: 0000   3.  -90.  -256        0      0      0      0     12        0\n")
        self.assertEqual(self.n()["staerke"], 1)                           # mindestens ein Balken
        self.schreibe(self.funk, FUNK_KOPF)
        self.assertEqual(self.n()["staerke"], 4)                           # ohne Angabe: voll
        self.assertFalse(G.lan_verbunden(self.netz, self.route))           # WLAN zählt nicht als Kabel

    def test_kleinste_metrik_gewinnt_und_nur_aktive_routen(self):
        self.schnittstelle("enp0s1", carrier=1)
        self.schnittstelle("wlan0", funk=True)
        self.standardroute(("wlan0", "0003", 600), ("enp0s1", "0003", 100))
        self.assertEqual(self.n()["geraet"], "enp0s1")
        self.standardroute(("enp0s1", "0002", 100), ("wlan0", "0003", 600))   # ohne RTF_UP: zählt nicht
        self.assertEqual(self.n()["art"], "wlan")

    def test_kabel_ohne_route(self):
        self.schnittstelle("enp0s1", carrier=1)
        self.assertEqual(self.n(), {"art": "lan", "geraet": "enp0s1", "verbunden": False})
        self.assertFalse(G.lan_verbunden(self.netz, self.route))

    def test_keins(self):
        self.schnittstelle("lo", geraet=False)
        self.schnittstelle("enp0s1", carrier=0)
        self.assertEqual(self.n(), {"art": "keins", "geraet": None, "verbunden": False, "wlan_moeglich": False})
        self.schnittstelle("wlan0", funk=True)
        self.assertTrue(self.n()["wlan_moeglich"])                          # WLAN-Hardware da: Einrichtung fragt
        self.assertEqual(G.netz(os.path.join(self.tmp, "x"), os.path.join(self.tmp, "y"), self.funk)["art"], "keins")


class Adapter(Baum):
    def test_bluetooth_adapter(self):
        self.assertFalse(G.bluetooth_adapter(self.bt))
        os.mkdir(os.path.join(self.bt, "hci0"))
        self.assertTrue(G.bluetooth_adapter(self.bt))
        self.assertFalse(G.bluetooth_adapter(os.path.join(self.tmp, "fehlt")))


class Status(Baum):
    def setUp(self):
        Baum.setUp(self)
        self.meldungen = 0
        self.fragen = []
        self.antworten = {"status": {"ton": {"verfuegbar": True, "lautstaerke": 40, "stumm": False,
                                             "regler": "Master"}},
                          "bluetooth.status": {"an": True, "geraete": [
                              {"adresse": "AA:BB:CC:DD:EE:01", "name": "Kopfhörer", "verbunden": True},
                              {"adresse": "AA:BB:CC:DD:EE:02", "name": "", "verbunden": True},
                              {"adresse": "AA:BB:CC:DD:EE:03", "name": "Maus", "verbunden": False}]}}
        self.s = G.Status(self.melden, dienst=self.dienst, strom=self.strom, netz_wurzel=self.netz,
                          route=self.route, funk=self.funk, bt=self.bt)

    def melden(self):
        self.meldungen += 1

    def dienst(self, befehl, args=None):
        self.fragen.append(befehl)
        a = self.antworten[befehl]
        if isinstance(a, Exception):
            raise a
        return a

    def test_meldet_nur_aenderungen(self):
        self.quelle("BAT0", type="Battery", capacity=80, status="Discharging")
        self.assertFalse(self.s.lokal())                                   # kein Bluetooth-Adapter
        self.assertEqual(self.meldungen, 1)
        self.assertEqual(self.s.wert()["akku"]["prozent"], 80)
        self.s.lokal()
        self.assertEqual(self.meldungen, 1)                                # nichts geändert: keine Meldung
        self.quelle("BAT0", type="Battery", capacity=79, status="Discharging")
        self.s.lokal()
        self.assertEqual(self.meldungen, 2)

    def test_wert_ist_eine_kopie(self):
        w = self.s.wert()
        w["akku"]["prozent"] = 5
        self.assertNotIn("prozent", self.s.wert()["akku"])

    def test_vom_dienst_ohne_adapter_fragt_kein_bluetooth(self):
        self.s.vom_dienst()
        self.assertEqual(self.fragen, ["status"])
        self.assertEqual(self.s.wert()["ton"], {"verfuegbar": True, "lautstaerke": 40, "stumm": False})
        self.assertEqual(self.s.wert()["bluetooth"], {"verfuegbar": False})

    def test_vom_dienst_mit_adapter(self):
        os.mkdir(os.path.join(self.bt, "hci0"))
        self.s.vom_dienst()
        self.assertEqual(self.fragen, ["status", "bluetooth.status"])
        self.assertEqual(self.s.wert()["bluetooth"], {"verfuegbar": True, "an": True,
                                                      "verbunden": ["Kopfhörer", "AA:BB:CC:DD:EE:02"]})

    def test_dienst_fehlt(self):
        os.mkdir(os.path.join(self.bt, "hci0"))
        self.antworten = {"status": OSError("weg"), "bluetooth.status": OSError("weg")}
        self.s.vom_dienst()
        self.assertEqual(self.s.wert()["ton"], {"verfuegbar": False})
        self.assertEqual(self.s.wert()["bluetooth"], {"verfuegbar": False})
        ohne = G.Status(self.melden, dienst=None, bt=self.bt)
        ohne.vom_dienst()                                                  # headless: nichts zu fragen
        self.assertEqual(ohne.wert()["ton"], {"verfuegbar": False})

    def test_adapter_weg_blendet_bluetooth_aus(self):
        os.mkdir(os.path.join(self.bt, "hci0"))
        self.s.vom_dienst()
        self.assertTrue(self.s.wert()["bluetooth"]["verfuegbar"])
        os.rmdir(os.path.join(self.bt, "hci0"))
        self.assertFalse(self.s.lokal())
        self.assertEqual(self.s.wert()["bluetooth"], {"verfuegbar": False})


if __name__ == "__main__":
    unittest.main()
