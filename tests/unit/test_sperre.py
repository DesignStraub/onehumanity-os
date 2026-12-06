"""Sperrbildschirm (sperre.py): Passwort (PBKDF2), Fehlversuche mit Wartezeit, Bild nur mit Bild-Signatur."""
import json
import os
import shutil
import stat
import tempfile
import unittest

from onehumanity_os import sperre as S
from onehumanity_os.core import ApiError

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
JPG = b"\xff\xd8\xff\xe0" + b"\0" * 40
GIF = b"GIF89a" + b"\0" * 40
WEBP = b"RIFF\x10\0\0\0WEBPVP8 " + b"\0" * 40


class Uhr:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class Basis(unittest.TestCase):
    def setUp(self):
        self.alt_iter = S.ITERATIONEN
        S.ITERATIONEN = 10000                       # schneller Test (die Datei erlaubt ab 10 000)
        self.addCleanup(setattr, S, "ITERATIONEN", self.alt_iter)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.uhr = Uhr()
        self.wand = Uhr(1.7e9)
        self.s = S.Sperre(self.tmp, uhr=self.uhr, wand=self.wand)

    def neu(self, uhr=None):
        return S.Sperre(self.tmp, uhr=uhr or self.uhr, wand=self.wand)

    def datei(self):
        with open(os.path.join(self.tmp, "sperre.json")) as f:
            return json.load(f)

    def rechte(self, name):
        return stat.S_IMODE(os.stat(os.path.join(self.tmp, name)).st_mode)


class Passwort(Basis):
    def test_ohne_passwort_entsperrt_alles(self):
        self.assertFalse(self.s.hat_passwort)
        self.assertTrue(self.s.pruefen(""))
        self.assertTrue(self.s.pruefen(None))
        self.assertEqual(self.s.zustand()["passwort"], False)

    def test_setzen_pruefen_und_datei(self):
        self.s.passwort_setzen("geheim1")
        self.assertTrue(self.s.pruefen("geheim1"))
        self.assertFalse(self.s.pruefen("geheim2"))
        self.assertFalse(self.s.pruefen(None))
        self.assertEqual(self.rechte("sperre.json"), 0o600)
        with open(os.path.join(self.tmp, "sperre.json")) as f:
            roh = f.read()
        self.assertNotIn("geheim1", roh)                                   # nur der Hash
        d = json.loads(roh)["hash"]
        self.assertEqual((d["verfahren"], d["iterationen"], len(d["salz"]), len(d["wert"])),
                         ("pbkdf2_sha256", 10000, 32, 64))
        self.assertTrue(self.neu().pruefen("geheim1"))                     # übersteht einen Neustart

    def test_gleiches_passwort_anderes_salz(self):
        self.s.passwort_setzen("geheim1")
        a = self.s.daten["hash"]
        self.s.passwort_setzen("geheim1", alt="geheim1")
        self.assertNotEqual(a["salz"], self.s.daten["hash"]["salz"])

    def test_aendern_und_entfernen_nur_mit_altem(self):
        self.s.passwort_setzen("geheim1")
        with self.assertRaises(ApiError) as e:
            self.s.passwort_setzen("neu12345")                            # ohne altes
        self.assertEqual(e.exception.status, 403)
        with self.assertRaises(ApiError):
            self.s.passwort_entfernen("falsch")
        self.s.passwort_setzen("neu12345", alt="geheim1")
        self.assertTrue(self.s.pruefen("neu12345"))
        self.s.passwort_entfernen("neu12345")
        self.assertFalse(self.neu().hat_passwort)

    def test_unicode_normalisiert(self):
        self.s.passwort_setzen("café-123")                         # é als ein Zeichen
        self.assertTrue(self.s.pruefen("café-123"))              # e + Akzent (andere Eingabemethode)

    def test_ungueltige_passwoerter(self):
        for pw in ("abc", "x" * 129, "abc\x00def", "ab‮def", 1234, None):
            with self.assertRaises(ApiError, msg=repr(pw)) as e:
                self.s.passwort_setzen(pw)
            self.assertEqual(e.exception.status, 400)
        self.assertFalse(self.s.hat_passwort)


class Fehlversuche(Basis):
    def setUp(self):
        Basis.setUp(self)
        self.s.passwort_setzen("geheim1")

    def test_wartezeit_waechst_und_endet(self):
        for _ in range(S.FREI_VERSUCHE):
            self.assertFalse(self.s.pruefen("falsch"))
        self.assertEqual(self.s.warten(), 30)
        with self.assertRaises(ApiError) as e:
            self.s.pruefen("geheim1")                                    # auch das richtige: erst warten
        self.assertEqual((e.exception.status, e.exception.code), (429, "too_many_attempts"))
        self.uhr.t += 30
        self.assertFalse(self.s.pruefen("falsch"))                       # nächster Fehler: 60 s
        self.assertEqual(self.s.warten(), 60)
        self.uhr.t += 60
        for _ in range(10):
            self.s.pruefen("falsch")
            self.uhr.t += self.s.warten()
        self.assertFalse(self.s.pruefen("falsch"))
        self.assertEqual(self.s.warten(), S.WARTEN_MAX)                  # höchstens 5 min
        self.uhr.t += S.WARTEN_MAX
        self.assertTrue(self.s.pruefen("geheim1"))
        self.assertEqual(self.s.fehlversuche, 0)

    def test_aendern_in_den_einstellungen_zaehlt_mit(self):
        for _ in range(S.FREI_VERSUCHE):
            with self.assertRaises(ApiError):
                self.s.passwort_entfernen("falsch")
        with self.assertRaises(ApiError) as e:
            self.s.passwort_setzen("neu12345", alt="geheim1")
        self.assertEqual(e.exception.status, 429)


class FehlversucheUeberstehenNeustart(Basis):
    def setUp(self):
        Basis.setUp(self)
        self.s.passwort_setzen("geheim1")

    def test_zaehler_bleibt(self):
        for _ in range(3):
            self.s.pruefen("falsch")
        self.assertEqual(self.datei()["fehlversuche"], 3)
        s = self.neu(Uhr(5.0))                                          # Neustart: neue monotone Uhr
        self.assertEqual((s.fehlversuche, s.warten()), (3, 0))
        s.pruefen("falsch")
        s.pruefen("falsch")
        self.assertEqual(s.warten(), 30)                                  # der fünfte Fehler zählt

    def test_wartezeit_laeuft_weiter(self):
        for _ in range(S.FREI_VERSUCHE):
            self.s.pruefen("falsch")
        self.wand.t += 10
        s = self.neu(Uhr(5.0))
        self.assertEqual(s.warten(), 20)                                  # 30 s, 10 s sind vorbei
        with self.assertRaises(ApiError) as e:
            s.pruefen("geheim1")
        self.assertEqual(e.exception.status, 429)
        self.wand.t += 20
        self.assertEqual(self.neu(Uhr(5.0)).warten(), 0)

    def test_uhr_zurueckgestellt_hoechstens_fuenf_minuten(self):
        for _ in range(S.FREI_VERSUCHE):
            self.s.pruefen("falsch")
        self.wand.t -= 86400 * 365                                        # z. B. Gerät ohne Echtzeituhr
        self.assertEqual(self.neu(Uhr(5.0)).warten(), S.WARTEN_MAX)

    def test_erfolg_setzt_zurueck(self):
        self.s.pruefen("falsch")
        self.assertTrue(self.s.pruefen("geheim1"))
        self.assertNotIn("fehlversuche", self.datei())
        self.assertEqual(self.neu().fehlversuche, 0)
        self.assertTrue(self.neu().hat_passwort)                          # Hash bleibt beim Zurücksetzen

    def test_ungueltige_zaehler_in_der_datei(self):
        h = self.datei()["hash"]
        for extra in ({"fehlversuche": -1}, {"fehlversuche": True}, {"fehlversuche": "3"},
                      {"warten_bis": "x"}, {"warten_bis": -5}, {"warten_bis": 1e12}):
            with open(os.path.join(self.tmp, "sperre.json"), "w") as f:
                json.dump(dict({"hash": h}, **extra), f)
            self.assertIn("ungültig", self.neu().fehler, extra)


class Datei(Basis):
    def schreibe(self, inhalt):
        with open(os.path.join(self.tmp, "sperre.json"), "w") as f:
            f.write(inhalt)

    def test_kaputte_dateien_ohne_passwort_aber_gemeldet(self):
        for inhalt in ("{", "[]", '{"x": 1}', '{"auto": 7}', '{"auto": true}', '{"bild": "image/svg+xml"}',
                       '{"hash": {"verfahren": "md5", "iterationen": 1, "salz": "", "wert": ""}}',
                       '{"hash": {"verfahren": "pbkdf2_sha256", "iterationen": 10000, "salz": "zz", "wert": "00"}}',
                       "x" * 5000):
            self.schreibe(inhalt)
            s = self.neu()
            self.assertFalse(s.hat_passwort, inhalt[:40])
            self.assertIn("ungültig", s.fehler, inhalt[:40])
            # Einstellungen: die Meldung steht beim Sperrbildschirm, nicht beim Konto
            self.assertIn("ungültig", s.zustand()["fehler"], inhalt[:40])
            self.assertIsNone(s.zustand()["konto_fehler"], inhalt[:40])

    def test_auto(self):
        self.assertEqual(self.s.auto, 0)
        self.s.auto_setzen(5)
        self.assertEqual(self.neu().auto, 5)
        for falsch in (7, -1, True, "5"):
            with self.assertRaises(ApiError):
                self.s.auto_setzen(falsch)


class Bild(Basis):
    def test_typen_nur_an_der_signatur(self):
        for data, typ in ((PNG, "image/png"), (JPG, "image/jpeg"), (GIF, "image/gif"), (WEBP, "image/webp")):
            self.s.bild_setzen(data)
            self.assertEqual(self.s.bild(), (data, typ))
            self.assertEqual(self.neu().bild(), (data, typ))
        self.assertEqual(self.rechte("sperre-bild"), 0o600)
        for data in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", b"hallo", b"RIFF\0\0\0\0WAVE", b""):
            with self.assertRaises(ApiError) as e:
                self.s.bild_setzen(data)
            self.assertEqual(e.exception.status, 415)

    def test_zu_gross(self):
        with self.assertRaises(ApiError) as e:
            self.s.bild_setzen(PNG + b"\0" * S.MAX_BILD)
        self.assertEqual(e.exception.status, 413)

    def test_entfernen_und_manipulierte_datei(self):
        self.s.bild_setzen(PNG)
        with open(os.path.join(self.tmp, "sperre-bild"), "wb") as f:
            f.write(b"<script>")                                         # von außen ersetzt
        self.assertIsNone(self.s.bild())
        self.s.bild_entfernen()
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "sperre-bild")))
        self.assertIsNone(self.neu().bild())
        self.s.bild_entfernen()                                          # zweimal: kein Fehler


class Hintergrund(Basis):
    def test_standard_schwarz(self):
        z = self.s.zustand()
        self.assertEqual((z["hintergrund"], z["hintergruende"]), ("schwarz", list(S.HINTERGRUENDE)))

    def test_mitgeliefert_ersetzt_eigenes_bild(self):
        self.s.bild_setzen(PNG)
        nr = self.s.bild_nr
        self.assertEqual(self.s.zustand()["hintergrund"], "bild")
        self.s.hintergrund_setzen("meer")
        self.assertGreater(self.s.bild_nr, nr)                           # Sperr-Seite lädt neu
        self.assertEqual(self.neu().zustand()["hintergrund"], "meer")
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "sperre-bild")))
        self.assertIsNone(self.s.bild())

    def test_unbekannt_oder_bild(self):
        for name in ("bild", "rot", "", "../x"):
            with self.assertRaises(ApiError) as e:
                self.s.hintergrund_setzen(name)
            self.assertEqual(e.exception.status, 400)

    def test_bild_ohne_datei_ist_schwarz(self):
        self.s.bild_setzen(PNG)
        os.unlink(os.path.join(self.tmp, "sperre-bild"))
        self.assertIsNone(self.s.bild())
        with open(os.path.join(self.tmp, "sperre.json"), "w") as f:
            json.dump({"hintergrund": "bild"}, f)                         # ohne "bild": wirkt wie schwarz
        self.assertEqual(self.neu().zustand()["hintergrund"], "schwarz")

    def test_ungueltiger_hintergrund_in_der_datei(self):
        with open(os.path.join(self.tmp, "sperre.json"), "w") as f:
            json.dump({"hintergrund": "javascript:"}, f)
        n = self.neu()
        self.assertIn("ungültig", n.fehler)
        self.assertEqual(n.zustand()["hintergrund"], "schwarz")


if __name__ == "__main__":
    unittest.main()
