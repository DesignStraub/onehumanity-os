"""Updater U3 Teil 2b (PLAN.md 3g): Marken für den Starter im Einstellungs-Dienst, Stabil-Meldung, Befehle."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest

from onehumanity_os import einstellungen_dienst as D
from onehumanity_os import server
from onehumanity_os.__main__ import eigene_version, stabil_melden
from onehumanity_os.core import ApiError

HIER = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("onehumanity_starter_2b", os.path.join(HIER, "..", "..", "starter",
                                                                                     "starter.py"))
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


class Update(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.basis = os.path.join(self.tmp, "lib")
        self.ordner = os.path.join(self.tmp, "update")
        for v in ("0.1.0", "0.0.9"):
            os.makedirs(os.path.join(self.basis, "versionen", v))
        os.symlink("versionen/0.1.0", os.path.join(self.basis, "aktuell"))
        self.u = D.Update(self.basis, self.ordner)

    def zustand(self, **z):
        os.makedirs(self.ordner, exist_ok=True)
        with open(os.path.join(self.ordner, "zustand.json"), "w") as f:
            json.dump(z, f)

    def lies(self, name):
        with open(os.path.join(self.ordner, name)) as f:
            return f.read()

    def test_gleiche_versionsregel_wie_starter(self):
        self.assertEqual(D._VERSION.pattern, S._VERSION.pattern)
        self.assertEqual(set(D.VERLAUF_ARTEN), {"wechsel", "zurueck", "verworfen", "ruecksprung",
                                                "ruecksprung_unmoeglich"})

    def test_aktiv(self):
        self.assertEqual(self.u.aktiv(), "0.1.0")
        for ziel in ("/etc", "versionen/../x", "0.1.0"):
            os.unlink(os.path.join(self.basis, "aktuell"))
            os.symlink(ziel, os.path.join(self.basis, "aktuell"))
            with self.assertRaises(D.Fehler) as cm:
                self.u.aktiv()
            self.assertEqual(cm.exception.code, "not_available")

    def test_stabil(self):
        self.assertEqual(self.u.stabil("0.1.0"), {"version": "0.1.0"})
        self.assertEqual(self.lies("stabil"), "0.1.0\n")
        self.assertEqual(S.lies_version(os.path.join(self.ordner, "stabil")), "0.1.0")   # so liest es der Starter

    def test_stabil_nur_fuer_die_aktive_version(self):
        # Ein Daemon, der noch aus einem anderen Versionsordner läuft, beendet nie die Probe der aktiven Version
        with self.assertRaises(D.Fehler) as cm:
            self.u.stabil("0.0.9")
        self.assertEqual(cm.exception.code, "not_possible")
        for falsch in (None, "", "../0.1.0", "0.1.0\n", 1):
            with self.assertRaises(D.Fehler) as cm:
                self.u.stabil(falsch)
            self.assertEqual(cm.exception.code, "bad_params")
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "stabil")))

    def test_zurueck(self):
        with self.assertRaises(D.Fehler) as cm:
            self.u.zurueck()                                      # noch kein Zustand
        self.assertEqual(cm.exception.code, "not_possible")
        self.zustand(aktiv="0.1.0", vorherige="0.2.0")            # Ordner fehlt
        self.assertRaises(D.Fehler, self.u.zurueck)
        self.zustand(aktiv="0.1.0", vorherige="0.1.0")            # wäre dieselbe
        self.assertRaises(D.Fehler, self.u.zurueck)
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "zurueck")))
        self.zustand(aktiv="0.1.0", vorherige="0.0.9")
        self.assertEqual(self.u.zurueck()["vorherige"], "0.0.9")
        self.assertTrue(os.path.exists(os.path.join(self.ordner, "zurueck")))

    def test_stand(self):
        self.zustand(aktiv="0.1.0", vorherige="0.0.9", probe={"version": "0.1.0", "starts": 1},
                     abgelehnt=["0.0.8", "../x"])
        with open(os.path.join(self.ordner, "verlauf.json"), "w") as f:
            json.dump([{"art": "wechsel", "von": "0.0.9", "nach": "0.1.0", "zeit": "2026-12-05T21:00:00Z",
                        "quelle": "starter", "fremd": "<b>x</b>"},
                       {"art": "unbekannt"}, "kaputt",
                       {"art": "ruecksprung", "von": "0.1.1", "nach": "0.1.0", "starts": 2, "zeit": "gestern"}], f)
        st = self.u.stand()
        self.assertEqual((st["aktiv"], st["vorherige"], st["probe"], st["abgelehnt"], st["zurueck_vorgemerkt"]),
                         ("0.1.0", "0.0.9", {"version": "0.1.0", "starts": 1}, ["0.0.8"], False))
        self.assertEqual(st["verlauf"], [{"art": "wechsel", "von": "0.0.9", "nach": "0.1.0",
                                          "zeit": "2026-12-05T21:00:00Z"},
                                         {"art": "ruecksprung", "von": "0.1.1", "nach": "0.1.0", "starts": 2}])

    def test_kaputte_dateien(self):
        os.makedirs(self.ordner)
        for name in ("zustand.json", "verlauf.json"):
            with open(os.path.join(self.ordner, name), "w") as f:
                f.write("{kaputt")
        st = self.u.stand()
        self.assertEqual((st["vorherige"], st["verlauf"]), (None, []))

    def test_ueber_den_dienst(self):
        d = D.Dienst(update=self.u, ton=object(), helligkeit=object(), wlan=object(), energie=object(),
                     zeit=object(), startbild=object(), bluetooth=object(), profil=object())
        self.assertEqual(d.ausfuehren({"befehl": "update.stabil", "args": {"version": "0.1.0"}}),
                         {"ok": True, "ergebnis": {"version": "0.1.0"}})
        self.assertEqual(d.ausfuehren({"befehl": "update.stabil", "args": {"version": "9.9.9"}})["code"],
                         "not_possible")
        self.assertEqual(d.ausfuehren({"befehl": "update.stabil"})["code"], "bad_params")
        self.assertEqual(d.ausfuehren({"befehl": "update.stabil", "args": {"version": "0.1.0", "x": 1}})["code"],
                         "bad_params")
        self.assertEqual(d.ausfuehren({"befehl": "update.zurueck"})["code"], "not_possible")
        self.assertTrue(d.ausfuehren({"befehl": "update.stand"})["ok"])


class StabilMelden(unittest.TestCase):
    class Schein:
        def __init__(self, antworten):
            self.antworten, self.aufrufe = list(antworten), []

        def dienst(self, befehl, args=None):
            self.aufrufe.append((befehl, args))
            a = self.antworten.pop(0)
            if isinstance(a, Exception):
                raise a
            return a

    def test_versuche(self):
        weg = ApiError(503, "service_unavailable", "nicht erreichbar")
        kaputt = ApiError(502, "bad_service_reply", "ungültige Antwort")     # Dienst startet gerade neu
        e = self.Schein([weg, kaputt, {"version": "0.1.0"}])
        self.assertTrue(stabil_melden(e, "0.1.0", versuche=6, pause=0))
        self.assertEqual(e.aufrufe, [("update.stabil", {"version": "0.1.0"})] * 3)
        e = self.Schein([weg] * 3)
        self.assertFalse(stabil_melden(e, "0.1.0", versuche=3, pause=0))

    def test_abgelehnt_ohne_neuen_versuch(self):
        for code in ("not_possible", "not_available", "bad_params"):
            e = self.Schein([ApiError(409, code, "nein")])
            self.assertFalse(stabil_melden(e, "0.1.0", versuche=6, pause=0))
            self.assertEqual(len(e.aufrufe), 1, code)

    def test_ohne_versionsordner(self):
        e = self.Schein([])
        self.assertFalse(stabil_melden(e, None, versuche=6, pause=0))
        self.assertEqual(e.aufrufe, [])

    def test_eigene_version(self):
        self.assertEqual(eigene_version("/usr/local/lib/onehumanity-os/versionen/0.1.0/onehumanity_os"), "0.1.0")
        self.assertIsNone(eigene_version("/usr/local/lib/onehumanity-os/onehumanity_os"))
        self.assertIsNone(eigene_version())                      # Unit-Tests laufen aus dem Repo


class Befehle(unittest.TestCase):
    def test_rolle_einstellungen(self):
        self.assertTrue({"update.zuruecksetzen", "update.verlauf"} <= server.EINSTELLUNGEN_BEFEHLE)


if __name__ == "__main__":
    unittest.main()
