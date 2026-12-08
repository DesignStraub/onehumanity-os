"""Account-Manager H3: Der verschlüsselte Speicher hängt am Passwort des Geräts (einstellungen_dienst.Konto mit einem
nachgebauten speicher.Speicher) und der Daemon kennt nur seinen Stand (sperre.Sperre über den echten Dienst).

Reihenfolge, die zählt: Beim Wechsel erst der Schutz des Speichers, dann der Hash (geht der Hash nicht, kommt der alte
Schutz zurück). Ein Fehler am Speicher hält das Entsperren nie auf. Das Passwort geht in NFC an fscrypt, wie an den
Hash."""
import logging
import os
import unicodedata
import unittest

from onehumanity_os import einstellungen_dienst as E
from onehumanity_os import sperre as S
from onehumanity_os import speicher as SPM
from tests.unit.test_konto import MitDienst, Schnell


class FalscherSpeicher:
    def __init__(self, verfuegbar=True):
        self.verfuegbar_ = verfuegbar
        self.da = False
        self.offen = False
        self.pw = None
        self.aufrufe = []
        self.fehler = {}          # Methode -> SpeicherFehler
        self.zu = "zu"            # Ergebnis von schliessen (H6): "zu" oder "teilweise"

    def _auf(self, name, *args):
        self.aufrufe.append((name,) + args)
        if name in self.fehler:
            raise self.fehler[name]

    def verfuegbar(self):
        return self.verfuegbar_

    def stand(self):
        self._auf("stand")
        return {"verfuegbar": self.verfuegbar_, "da": self.da, "offen": self.da and self.offen}

    def anlegen(self, pw):
        self._auf("anlegen", pw)
        self.da, self.offen, self.pw = True, True, pw
        return True

    def oeffnen_oder_anlegen(self, pw):
        self._auf("oeffnen_oder_anlegen", pw)
        if not self.verfuegbar_:
            return "nicht_verfuegbar"
        if not self.da:
            self.anlegen(pw)
            return "angelegt"
        if self.offen:
            return "offen"
        if pw != self.pw:
            raise SPM.SpeicherFehler("wrong_key", "passt nicht")
        self.offen = True
        return "geoeffnet"

    def passwort_aendern(self, alt, neu):
        self._auf("passwort_aendern", alt, neu)
        if not self.da:
            return False
        if alt != self.pw:
            raise SPM.SpeicherFehler("wrong_key", "passt nicht zum bisherigen")
        self.pw = neu
        return True

    def entfernen(self):
        self._auf("entfernen")
        self.da = self.offen = False
        return "weg-1"

    def aufraeumen(self):
        self._auf("aufraeumen")

    def schliessen(self):
        self._auf("schliessen")
        if not (self.verfuegbar_ and self.da):
            return None
        self.offen = False
        return self.zu

    def namen(self):
        return [a[0] for a in self.aufrufe if a[0] != "stand"]


class KontoMitSpeicher(Schnell):
    def setUp(self):
        Schnell.setUp(self)
        self.sp = FalscherSpeicher()

    def konto(self, profil="dev", uhr=None):
        return E.Konto(self.konto_dir, profil=profil, uhr=uhr or self.uhr, wand=self.wand, speicher=self.sp)

    def test_start_raeumt_auf(self):
        self.konto()
        self.assertEqual(self.sp.namen(), ["aufraeumen"])

    def test_stand_ohne_speicher_objekt_wie_vor_h3(self):
        k = E.Konto(self.konto_dir, profil="dev", uhr=self.uhr, wand=self.wand)
        self.assertNotIn("speicher", k.stand())

    def test_erstes_passwort_legt_an(self):
        k = self.konto()
        z = k.setzen("geheim1")
        self.assertEqual(self.sp.namen(), ["aufraeumen", "anlegen"])
        self.assertEqual(z["speicher"], {"verfuegbar": True, "da": True, "offen": True, "fehler": None})

    def test_ohne_fscrypt(self):
        self.sp.verfuegbar_ = False
        k = self.konto()
        z = k.setzen("geheim1")
        self.assertNotIn("anlegen", self.sp.namen())
        self.assertEqual(z["speicher"], {"verfuegbar": False, "da": False, "offen": False, "fehler": None})
        self.assertTrue(k.pruefen("geheim1")["stimmt"])

    def test_pruefen_oeffnet_nur_mit_dem_richtigen(self):
        k = self.konto()
        k.setzen("geheim1")
        self.sp.offen = False                                           # wie nach einem Neustart
        self.assertFalse(k.pruefen("falsch12")["stimmt"])
        self.assertNotIn("oeffnen_oder_anlegen", self.sp.namen())
        z = k.pruefen("geheim1")
        self.assertTrue(z["stimmt"])
        self.assertEqual(self.sp.aufrufe[-2], ("oeffnen_oder_anlegen", "geheim1"))
        self.assertTrue(z["speicher"]["offen"])

    def test_ohne_passwort_kein_speicher(self):
        k = self.konto()
        self.assertTrue(k.pruefen("")["stimmt"])
        self.assertEqual(self.sp.namen(), ["aufraeumen"])

    def test_passwort_von_vor_h3_legt_beim_entsperren_an(self):
        E.Konto(self.konto_dir, profil="dev", uhr=self.uhr, wand=self.wand).setzen("geheim1")   # ohne Speicher
        k = self.konto()
        self.assertFalse(k.stand()["speicher"]["da"])
        self.assertTrue(k.pruefen("geheim1")["speicher"]["da"])
        self.assertIn(("anlegen", "geheim1"), self.sp.aufrufe)

    def test_nfc_wie_beim_hash(self):
        zerlegt = unicodedata.normalize("NFD", "Käse-123")
        self.assertNotEqual(zerlegt, "Käse-123")
        k = self.konto()
        k.setzen(zerlegt)
        self.assertEqual(self.sp.pw, "Käse-123")
        self.sp.offen = False
        self.assertTrue(k.pruefen(zerlegt)["speicher"]["offen"])
        k.setzen("neu12345", zerlegt)
        self.assertIn(("passwort_aendern", "Käse-123", "neu12345"), self.sp.aufrufe)

    def test_fehler_am_speicher_haelt_entsperren_nicht_auf(self):
        k = self.konto()
        k.setzen("geheim1")
        self.sp.offen = False
        self.sp.fehler["oeffnen_oder_anlegen"] = SPM.SpeicherFehler("failed", "fscrypt hängt")
        z = k.pruefen("geheim1")
        self.assertTrue(z["stimmt"])
        self.assertEqual((z["speicher"]["offen"], z["speicher"]["fehler"]), (False, "fscrypt hängt"))
        del self.sp.fehler["oeffnen_oder_anlegen"]
        self.assertIsNone(k.pruefen("geheim1")["speicher"]["fehler"])     # nächstes Entsperren: wieder gut

    def test_wechsel_erst_schutz_dann_hash(self):
        k = self.konto()
        k.setzen("geheim1")
        k.setzen("neu12345", "geheim1")
        self.assertEqual(self.sp.namen(), ["aufraeumen", "anlegen", "passwort_aendern"])
        self.assertEqual(self.sp.pw, "neu12345")
        self.assertTrue(E.Konto(self.konto_dir, profil="dev", uhr=self.uhr, wand=self.wand).pruefen("neu12345")["stimmt"])

    def test_falsches_altes_passwort_aendert_nichts(self):
        k = self.konto()
        k.setzen("geheim1")
        with self.assertRaises(E.Fehler):
            k.setzen("neu12345", "falsch12")
        self.assertNotIn("passwort_aendern", self.sp.namen())
        self.assertEqual(self.sp.pw, "geheim1")

    def test_schutz_scheitert_dann_kein_neues_passwort(self):
        k = self.konto()
        k.setzen("geheim1")
        self.sp.fehler["passwort_aendern"] = SPM.SpeicherFehler("failed", "Zeit abgelaufen")
        with self.assertRaises(E.Fehler) as e:
            k.setzen("neu12345", "geheim1")
        self.assertEqual(e.exception.code, "failed")
        self.assertIn("Zeit abgelaufen", e.exception.meldung)
        self.assertTrue(k.pruefen("geheim1")["stimmt"])                 # das alte gilt weiter, auch im Hash
        self.assertFalse(k.pruefen("neu12345")["stimmt"])

    def test_speicher_passt_nicht_mehr_wird_ersetzt(self):
        k = self.konto()
        k.setzen("geheim1")
        self.sp.pw = "unbekannt"                                        # z. B. Absturz mitten im letzten Wechsel
        z = k.setzen("neu12345", "geheim1")
        self.assertEqual(self.sp.namen()[-2:], ["passwort_aendern", "anlegen"])
        self.assertEqual(self.sp.pw, "neu12345")
        self.assertIsNone(z["speicher"]["fehler"])
        self.assertTrue(k.pruefen("neu12345")["stimmt"])

    @unittest.skipIf(os.geteuid() == 0, "root darf überall schreiben")
    def test_hash_scheitert_schutz_kommt_zurueck(self):
        k = self.konto()
        k.setzen("geheim1")
        os.chmod(self.konto_dir, 0o500)
        self.addCleanup(os.chmod, self.konto_dir, 0o700)
        with self.assertRaises(E.Fehler) as e:
            k.setzen("neu12345", "geheim1")
        self.assertEqual(e.exception.code, "not_writable")
        self.assertEqual(self.sp.aufrufe[-1], ("passwort_aendern", "neu12345", "geheim1"))
        self.assertEqual(self.sp.pw, "geheim1")
        self.assertTrue(k.pruefen("geheim1")["stimmt"])

    def test_entfernen_legt_beiseite(self):
        k = self.konto()
        k.setzen("geheim1")
        z = k.entfernen("geheim1")
        self.assertEqual(self.sp.namen()[-1], "entfernen")
        self.assertEqual((z["passwort"], z["speicher"]["da"]), (False, False))

    def test_entfernen_im_profil_user_fasst_speicher_nicht_an(self):
        k = self.konto(profil="user")
        k.setzen("geheim1")
        with self.assertRaises(E.Fehler):
            k.entfernen("geheim1")
        self.assertNotIn("entfernen", self.sp.namen())

    def test_kaputter_stand_steht_als_fehler_da(self):
        k = self.konto()
        self.sp.fehler["stand"] = SPM.SpeicherFehler("failed", "fscrypt status: kaputt")
        s = k.stand()["speicher"]
        self.assertEqual((s["da"], s["offen"], s["fehler"]), (False, False, "fscrypt status: kaputt"))

    def test_passwort_nie_im_protokoll(self):
        k = self.konto()
        log = logging.getLogger("onehumanity_os")
        log.setLevel(logging.DEBUG)
        with self.assertLogs("onehumanity_os", level="DEBUG") as logs:
            k.setzen("geheim1")
            self.sp.offen = False
            self.sp.fehler["oeffnen_oder_anlegen"] = SPM.SpeicherFehler("failed", "x")
            k.pruefen("geheim1")
            del self.sp.fehler["oeffnen_oder_anlegen"]
            self.sp.pw = "anders"
            k.setzen("neu12345", "geheim1")
        self.assertFalse([z for z in logs.output if "geheim1" in z or "neu12345" in z])


class Abmelden(KontoMitSpeicher):
    """H6: konto.abmelden schließt den Speicher; das nächste richtige Passwort öffnet ihn wieder."""

    def test_schliesst_und_passwort_oeffnet(self):
        k = self.konto()
        k.setzen("geheim1")
        z = k.abmelden()
        self.assertEqual(z["zu"], "zu")
        self.assertEqual(z["speicher"], {"verfuegbar": True, "da": True, "offen": False, "fehler": None})
        self.assertTrue(z["passwort"])                         # das Passwort bleibt
        self.assertFalse(k.pruefen("falsch12")["speicher"]["offen"])
        self.assertTrue(k.pruefen("geheim1")["speicher"]["offen"])

    def test_ohne_speicher(self):
        k = self.konto()
        self.assertIsNone(k.abmelden()["zu"])                 # kein Passwort, kein Speicher
        k2 = E.Konto(self.konto_dir, profil="dev", uhr=self.uhr, wand=self.wand)       # wie vor H3
        self.assertIsNone(k2.abmelden()["zu"])

    def test_teilweise_steht_im_stand(self):
        k = self.konto()
        k.setzen("geheim1")
        self.sp.zu = "teilweise"
        z = k.abmelden()
        self.assertEqual(z["zu"], "teilweise")
        self.assertFalse(z["speicher"]["offen"])
        self.assertIn("nur teilweise zu", z["speicher"]["fehler"])
        self.assertIsNone(k.pruefen("geheim1")["speicher"]["fehler"])    # wieder offen: Meldung weg

    def test_fehler_steht_im_stand(self):
        k = self.konto()
        k.setzen("geheim1")
        self.sp.fehler["schliessen"] = SPM.SpeicherFehler("failed", "Speicher nicht geschlossen: kaputt")
        z = k.abmelden()
        self.assertIsNone(z["zu"])
        self.assertTrue(z["speicher"]["offen"])
        self.assertEqual(z["speicher"]["fehler"], "Speicher nicht geschlossen: kaputt")

    def test_befehl_ohne_argumente(self):
        d = E.Dienst(konto=self.konto())
        d.konto.setzen("geheim1")
        r = d.ausfuehren({"befehl": "konto.abmelden"})
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["ergebnis"]["zu"], "zu")
        r = d.ausfuehren({"befehl": "konto.abmelden", "args": {"passwort": "x"}})
        self.assertEqual(r["code"], "bad_params")


class DaemonSiehtStand(MitDienst):
    """Sperre im Daemon über den echten Dienst: speicher_offen für die Web-Kacheln, Zustand für Einstellungen."""

    def setUp(self):
        MitDienst.setUp(self)
        self.fsp = FalscherSpeicher()
        self.dienst = E.Dienst(konto=E.Konto(self.konto_dir, profil="dev", uhr=self.uhr, wand=self.wand,
                                             speicher=self.fsp))
        self.starten()

    def test_offen_erst_nach_dem_richtigen_passwort(self):
        sp = self.sperre()
        self.assertTrue(sp.abgleichen())
        self.assertFalse(sp.speicher_offen())                          # kein Passwort: kein Speicher
        z = sp.passwort_setzen("geheim1")
        self.assertEqual(z["speicher"], {"verfuegbar": True, "da": True, "offen": True, "websites": None})
        self.assertTrue(sp.speicher_offen())
        self.fsp.offen = False                                          # Neustart: neuer Daemon, Speicher zu
        sp2 = self.sperre()
        sp2.abgleichen()
        self.assertFalse(sp2.speicher_offen())
        self.assertFalse(sp2.pruefen("falsch12"))
        self.assertFalse(sp2.speicher_offen())
        self.assertTrue(sp2.pruefen("geheim1"))
        self.assertTrue(sp2.speicher_offen())

    def test_fehler_im_konto_bereich(self):
        sp = self.sperre()
        sp.passwort_setzen("geheim1")
        self.fsp.offen = False
        self.fsp.fehler["oeffnen_oder_anlegen"] = SPM.SpeicherFehler("wrong_key", "Anmeldungen passen nicht")
        self.assertTrue(sp.pruefen("geheim1"))
        self.assertFalse(sp.speicher_offen())
        self.assertEqual(sp.zustand()["konto_fehler"], "Anmeldungen passen nicht")

    def test_entfernen_ruft_aufraeumen(self):
        sp = self.sperre()
        gerufen = []
        sp.nach_entfernen = lambda: gerufen.append(1)
        sp.passwort_setzen("geheim1")
        sp.passwort_entfernen("geheim1")
        self.assertEqual(gerufen, [1])
        self.assertFalse(sp.speicher_offen())
        self.assertEqual(sp.zustand()["speicher"]["da"], False)

    def test_aufraeumen_darf_scheitern(self):
        sp = self.sperre()

        def kaputt():
            raise OSError("weg")
        sp.nach_entfernen = kaputt
        sp.passwort_setzen("geheim1")
        self.assertFalse(sp.passwort_entfernen("geheim1")["passwort"])


    def test_abmelden_schliesst_ueber_den_dienst(self):
        sp = self.sperre()
        sp.passwort_setzen("geheim1")
        self.assertTrue(sp.speicher_offen())
        self.assertEqual(sp.speicher_schliessen(), "zu")
        self.assertFalse(sp.speicher_offen())                  # neue Web-Kacheln: tmpfs
        self.assertTrue(sp.pruefen("geheim1"))
        self.assertTrue(sp.speicher_offen())

    def test_abmelden_teilweise(self):
        sp = self.sperre()
        sp.passwort_setzen("geheim1")
        self.fsp.zu = "teilweise"
        self.assertEqual(sp.speicher_schliessen(), "teilweise")
        self.assertFalse(sp.speicher_offen())

    def test_abmelden_nicht_geschlossen_ist_ein_fehler(self):
        sp = self.sperre()
        sp.passwort_setzen("geheim1")
        self.fsp.fehler["schliessen"] = SPM.SpeicherFehler("failed", "Speicher nicht geschlossen: kaputt")
        with self.assertRaises(S.ApiError) as e:
            sp.speicher_schliessen()
        self.assertEqual((e.exception.status, e.exception.code), (502, "not_closed"))
        self.assertIn("kaputt", e.exception.message)

    def test_abmelden_ohne_dienst(self):
        sp = self.sperre()
        sp.passwort_setzen("geheim1")
        self.erreichbar = False
        with self.assertRaises(S.ApiError) as e:
            sp.speicher_schliessen()
        self.assertEqual(e.exception.code, "service_unavailable")
        self.assertIsNone(S.Sperre(self.state).speicher_schliessen())       # ohne Dienst: kein Speicher

    def test_websites_nur_offen(self):
        sp = self.sperre()
        sp.websites = lambda: 3
        sp.passwort_setzen("geheim1")
        self.assertEqual(sp.zustand()["speicher"]["websites"], 3)
        sp.speicher_schliessen()
        self.assertIsNone(sp.zustand()["speicher"]["websites"])

        def kaputt():
            raise OSError("weg")
        sp.pruefen("geheim1")
        sp.websites = kaputt
        self.assertIsNone(sp.zustand()["speicher"]["websites"])


class SpeicherLesen(unittest.TestCase):
    def test_gueltig(self):
        self.assertEqual(S.speicher_lesen({"verfuegbar": True, "da": True, "offen": True, "fehler": None}),
                         {"verfuegbar": True, "da": True, "offen": True, "fehler": None})
        self.assertEqual(S.speicher_lesen({"verfuegbar": True, "da": True, "offen": False, "fehler": "x" * 400})["fehler"],
                         "x" * 300)

    def test_offen_nur_wenn_da(self):
        self.assertFalse(S.speicher_lesen({"verfuegbar": True, "da": False, "offen": True})["offen"])

    def test_ungueltig_heisst_unbekannt(self):
        for s in (None, [], "offen", {"verfuegbar": True, "da": True}, {"verfuegbar": 1, "da": True, "offen": True},
                  {"verfuegbar": True, "da": "ja", "offen": True}):
            self.assertIsNone(S.speicher_lesen(s), s)

    def test_ohne_dienst_nie_offen(self):
        import tempfile
        import shutil
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        sp = S.Sperre(d)
        self.assertFalse(sp.speicher_offen())
        self.assertIsNone(sp.zustand()["speicher"])


if __name__ == "__main__":
    unittest.main()
