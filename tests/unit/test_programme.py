"""Desktop-Programme im Daemon (3i S1): Befehle, Rollen, Stand mit Gedächtnis, Weitergabe an den Programm-Dienst."""
import os
import re
import tempfile
import unittest

from onehumanity_os import commands, server
from onehumanity_os import programme as PR
from onehumanity_os.core import ApiError
from onehumanity_os.einstellungen import _CODES, dienst_befehl
from tests.unit.test_core import Base

AUS = {"zustand": "aus", "vorgang": None, "schritt": None, "fehler": None, "programme": 0}
AN = {"zustand": "an", "vorgang": None, "schritt": None, "fehler": None, "programme": 0}


class FalscherDienst:
    """Antwortet wie der Programm-Dienst (nur das, was der Daemon davon sieht)."""

    def __init__(self, stand=None):
        self.stand = dict(stand or AUS)
        self.aufrufe = []
        self.bei_status = None       # läuft während einer Status-Anfrage (Wettlauf mit einem Befehl)

    def __call__(self, befehl, args=None):
        self.aufrufe.append((befehl, args))
        if befehl == "status":
            antwort = dict(self.stand)
            if self.bei_status is not None:
                f, self.bei_status = self.bei_status, None
                f()
            return antwort
        if befehl == "einschalten":
            self.stand = dict(AUS, vorgang="einschalten", schritt="paketlisten", programme=None)
            return {"gestartet": "einschalten"}
        if befehl == "ausschalten":
            self.stand = dict(AN, vorgang="ausschalten", schritt="pakete_entfernen", programme=None)
            return {"gestartet": "ausschalten"}
        if befehl in ("installieren", "entfernen"):
            if self.stand["zustand"] != "an":
                raise ApiError(409, "disabled", "Desktop-Programme sind ausgeschaltet")
            raise ApiError(409, "not_available", "Programme installieren kommt mit S2 (erst mit den Sandbox-Tests)")
        raise AssertionError(befehl)

    def anzahl(self, befehl):
        return sum(1 for b, _a in self.aufrufe if b == befehl)


class Stand(unittest.TestCase):
    def setUp(self):
        self.dienst = FalscherDienst()
        self.p = PR.Programme(dienst=self.dienst)

    def test_gemerkt_ohne_vorgang(self):
        self.assertEqual(self.p.status(), AUS)
        self.assertEqual(self.p.status(), AUS)
        self.assertEqual(self.dienst.anzahl("status"), 1)      # die Seite fragt alle 10 s: der Dienst schläft weiter

    def test_waehrend_eines_vorgangs_jedes_mal(self):
        self.assertEqual(self.p.einschalten(), {"gestartet": "einschalten"})
        for _ in range(3):
            self.assertEqual(self.p.status()["vorgang"], "einschalten")
        self.assertEqual(self.dienst.anzahl("status"), 3)
        self.dienst.stand = dict(AN)                           # fertig
        self.assertEqual(self.p.status(), AN)
        self.assertEqual(self.p.status(), AN)
        self.assertEqual(self.dienst.anzahl("status"), 4)

    def test_jeder_befehl_vergisst(self):
        self.p.status()
        self.p.ausschalten(True)
        self.p.status()
        self.assertEqual(self.dienst.anzahl("status"), 2)
        self.dienst.stand = dict(AN)
        with self.assertRaises(ApiError):
            self.p.installieren("org.gnome.Calculator")       # auch ein abgelehnter Befehl
        self.p.status()
        self.assertEqual(self.dienst.anzahl("status"), 3)

    def test_alter_stand_nach_befehl_nicht_gemerkt(self):
        # Status-Anfrage läuft, währenddessen schaltet jemand ein: die alte Antwort darf nicht hängen bleiben
        self.dienst.bei_status = self.p.einschalten
        self.assertEqual(self.p.status(), AUS)
        self.assertEqual(self.p.status()["vorgang"], "einschalten")
        self.assertEqual(self.dienst.anzahl("status"), 2)

    def test_dienst_fehlt(self):
        def weg(befehl, args=None):
            raise ApiError(503, "service_unavailable", "Programm-Dienst nicht erreichbar")
        p = PR.Programme(dienst=weg)
        with self.assertRaises(ApiError) as e:
            p.status()
        self.assertEqual(e.exception.status, 503)

    def test_antwort_geprueft(self):
        gut = dict(AN, programme=2, schritt=None, fehler="x" * 900)
        self.assertEqual(len(PR._stand_pruefen(gut)["fehler"]), PR.MAX_TEXT)
        self.assertEqual(PR._stand_pruefen(dict(AUS, extra="<b>")), AUS)        # nur bekannte Felder
        for schlecht in (None, [], dict(AUS, zustand="kaputt"), dict(AUS, vorgang="rm"), dict(AUS, programme=True),
                         dict(AUS, programme=-1), dict(AUS, programme="3"), dict(AUS, fehler=5),
                         dict(AUS, schritt="x" * 41), dict(AUS, schritt="päckchen")):
            with self.assertRaises(ApiError, msg=schlecht) as e:
                PR._stand_pruefen(schlecht)
            self.assertEqual(e.exception.code, "bad_service_reply")

    def test_ausschalten_reicht_bool_weiter(self):
        self.p.ausschalten(False)
        self.assertIn(("ausschalten", {"auch_programme": False}), self.dienst.aufrufe)


class ProgrammBefehle(unittest.TestCase):
    def setUp(self):
        self.dienst = FalscherDienst()
        self.p = PR.Programme(dienst=self.dienst)

    def test_option_aus_lehnt_alles_ab(self):
        for f in (self.p.installieren, self.p.entfernen, self.p.oeffnen, self.p.rechte,
                  lambda k: self.p.netz_erlauben(k, True)):
            with self.assertRaises(ApiError) as e:
                f("org.gnome.Calculator")
            self.assertEqual((e.exception.status, e.exception.code), (409, "disabled"))

    def test_an_noch_nicht_gebaut(self):
        self.dienst.stand = dict(AN)
        for f in (self.p.installieren, self.p.entfernen, self.p.oeffnen, self.p.rechte,
                  lambda k: self.p.netz_erlauben(k, True)):
            with self.assertRaises(ApiError) as e:
                f("org.gnome.Calculator")
            self.assertEqual((e.exception.status, e.exception.code), (409, "not_available"))

    def test_kennung_vor_dem_dienst(self):
        for f in (self.p.installieren, self.p.entfernen, self.p.oeffnen, self.p.rechte,
                  lambda k: self.p.netz_erlauben(k, True)):
            for kennung in ("gimp", "../org.x.Y", "org.gnome.Calculator --system", "org..x", "org.x.Y\n"):
                with self.assertRaises(ApiError) as e:
                    f(kennung)
                self.assertEqual(e.exception.code, "bad_params")
        self.assertEqual(self.dienst.aufrufe, [])

    def test_installieren_geht_an_den_dienst(self):
        with self.assertRaises(ApiError):
            self.p.installieren("org.gnome.Calculator")
        self.assertEqual(self.dienst.aufrufe, [("installieren", {"kennung": "org.gnome.Calculator"})])


class Registry(Base):
    def setUp(self):
        super().setUp()
        self.dienst = FalscherDienst()
        self.reg = commands.build(self.core, None, None, programme=PR.Programme(dienst=self.dienst))

    def test_befehle(self):
        namen = set(self.reg.names())
        self.assertTrue({"programme.status", "programme.einschalten", "programme.ausschalten", "programm.installieren",
                         "programm.entfernen", "programm.oeffnen", "programm.rechte",
                         "programm.netz_erlauben"} <= namen)

    def test_aufrufe(self):
        self.assertEqual(self.reg.call("programme.status")["ergebnis"], AUS)
        self.assertEqual(self.reg.call("programme.einschalten")["ergebnis"], {"gestartet": "einschalten"})
        self.reg.call("programme.ausschalten", {"auch_programme": "ja"})
        self.assertIn(("ausschalten", {"auch_programme": True}), self.dienst.aufrufe)
        self.reg.call("programme.ausschalten", {"auch_programme": "nein"})
        self.assertIn(("ausschalten", {"auch_programme": False}), self.dienst.aufrufe)
        for falsch in ({}, {"auch_programme": True}, {"auch_programme": "an"}):
            with self.assertRaises(ApiError):
                self.reg.call("programme.ausschalten", falsch)

    def test_option_aus_installieren_abgelehnt(self):
        with self.assertRaises(ApiError) as e:
            self.reg.call("programm.installieren", {"kennung": "org.gnome.Calculator"})
        self.assertEqual((e.exception.status, e.exception.code), (409, "disabled"))
        with self.assertRaises(ApiError) as e:
            self.reg.call("programm.netz_erlauben", {"kennung": "org.gnome.Calculator", "an": "an"})
        self.assertEqual(e.exception.code, "disabled")

    def test_ohne_programme(self):
        reg = commands.build(self.core, None, None)
        with self.assertRaises(ApiError) as e:
            reg.call("programme.status")
        self.assertEqual(e.exception.status, 501)


class Rollen(unittest.TestCase):
    def test_einstellungen_nur_die_option(self):
        self.assertTrue({"programme.status", "programme.einschalten", "programme.ausschalten"}
                        <= server.EINSTELLUNGEN_BEFEHLE)
        # Programme installiert und öffnet später der Store (3j), nicht die Einstellungs-Kachel
        for rolle, befehle in (("einstellungen", server.EINSTELLUNGEN_BEFEHLE), ("store", server.STORE_BEFEHLE),
                               ("dateien", server.DATEIEN_BEFEHLE), ("inbox", server.INBOX_BEFEHLE),
                               ("notizen", server.NOTIZEN_BEFEHLE)):
            self.assertEqual([b for b in befehle if b.startswith("programm.")], [], rolle)
        for rolle, befehle in (("store", server.STORE_BEFEHLE), ("dateien", server.DATEIEN_BEFEHLE),
                               ("inbox", server.INBOX_BEFEHLE), ("notizen", server.NOTIZEN_BEFEHLE)):
            self.assertEqual([b for b in befehle if b.startswith("programme.")], [], rolle)

    def test_codes_des_dienstes(self):
        self.assertEqual(_CODES["disabled"], 409)
        self.assertEqual(_CODES["busy"], 409)


class Socket(unittest.TestCase):
    def test_nicht_erreichbar_mit_namen(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ApiError) as e:
                dienst_befehl(os.path.join(d, "fehlt.sock"), "status", timeout=1.0, name=PR.NAME)
        self.assertEqual((e.exception.status, e.exception.code), (503, "service_unavailable"))
        self.assertEqual(e.exception.message, "Programm-Dienst nicht erreichbar")

    def test_einstellungs_dienst_wie_bisher(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ApiError) as e:
                dienst_befehl(os.path.join(d, "fehlt.sock"), "status", timeout=1.0)
        self.assertEqual(e.exception.message, "Einstellungs-Dienst nicht erreichbar")

    def test_socket_wie_die_unit(self):
        unit = os.path.join(os.path.dirname(__file__), "..", "..", "systemd", "onehumanity-os-programme.socket")
        with open(unit, encoding="utf-8") as f:
            self.assertIn("ListenStream=%s\n" % PR.SOCKET, f.read())


class Seite(unittest.TestCase):
    """Einstellungs-Kachel: jeder Schritt des Dienstes hat einen Text in beiden Sprachen."""

    def test_schritte_uebersetzt(self):
        from onehumanity_os.programme_dienst import SCHRITTE
        pfad = os.path.join(os.path.dirname(__file__), "..", "..", "shell", "einstellungen.js")
        with open(pfad, encoding="utf-8") as f:
            js = f.read()
        for schritt in SCHRITTE:
            self.assertEqual(len(re.findall(r'"programme\.s\.%s":' % schritt, js)), 2, schritt)


if __name__ == "__main__":
    unittest.main()
