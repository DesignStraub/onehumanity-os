"""Account-Manager H2: Passwort des Geräts im Einstellungs-Dienst (Klasse Konto, root) und die Seite des Daemons
(sperre.Sperre mit Dienst): Übernahme eines Passworts aus der Zeit vor H2, Fehlversuche im Dienst, Pflicht im Profil
user, Dienst nicht erreichbar (lieber gesperrt), Rückfall, wenn der Dienst nicht speichern kann."""
import json
import logging
import os
import shutil
import socket
import stat
import tempfile
import threading
import time
import unittest

from onehumanity_os import einstellungen_dienst as E
from onehumanity_os import passwort as P
from onehumanity_os import sperre as S
from onehumanity_os.core import ApiError
from onehumanity_os.einstellungen import dienst_befehl


class Uhr:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


class Schnell(unittest.TestCase):
    """PBKDF2 mit 10 000 Runden (die Prüfung erlaubt ab 10 000): schnelle Tests."""

    def setUp(self):
        leise = logging.getLogger("onehumanity_os")              # Warnungen gehören ins Journal, nicht in die Ausgabe
        self.addCleanup(leise.setLevel, leise.level)
        leise.setLevel(logging.CRITICAL)
        for mod in (P, S):
            self.addCleanup(setattr, mod, "ITERATIONEN", mod.ITERATIONEN)
            mod.ITERATIONEN = 10000
        self.tmp = tempfile.mkdtemp(dir="/tmp")         # kurzer Pfad (Unix-Socket max. ~104 Zeichen)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.uhr, self.wand = Uhr(), Uhr(1.7e9)
        self.konto_dir = os.path.join(self.tmp, "konto")

    def konto(self, profil="user", uhr=None):
        return E.Konto(self.konto_dir, profil=profil, uhr=uhr or self.uhr, wand=self.wand)

    def datei(self):
        with open(os.path.join(self.konto_dir, E.KONTO_DATEI)) as f:
            return json.load(f)


class Passwort(Schnell):
    def test_regeln(self):
        self.assertEqual(P.neues("café-123"), "café-123")             # NFC
        for pw, code in ((None, "bad_params"), (1234, "bad_params"), ("abc", "bad_password"),
                         ("x" * 129, "bad_password"), ("ab\x00cd", "bad_password"), ("ab‮cd", "bad_password")):
            with self.assertRaises(P.Ungueltig, msg=repr(pw)) as e:
                P.neues(pw)
            self.assertEqual(e.exception.code, code)

    def test_eintrag(self):
        h = P.hash_neu("geheim1")
        self.assertIs(P.pruefe_eintrag(h), h)
        self.assertTrue(P.stimmt("geheim1", h))
        self.assertFalse(P.stimmt("geheim2", h))
        self.assertFalse(P.stimmt(None, h))
        self.assertFalse(P.stimmt("x" * 1000, h))
        for kaputt in (dict(h, verfahren="md5"), dict(h, iterationen=9999), dict(h, iterationen=True),
                       dict(h, salz="AB" * 16), dict(h, wert="0" * 63), dict(h, extra=1), [], None):
            with self.assertRaises(ValueError, msg=repr(kaputt)[:60]):
                P.pruefe_eintrag(kaputt)

    def test_versuche(self):
        v = P.Versuche(self.uhr, self.wand)
        for _ in range(P.FREI_VERSUCHE - 1):
            v.fehler()
        self.assertEqual(v.warten(), 0)
        v.fehler()
        self.assertEqual(v.warten(), P.WARTEN_START)
        d = v.fuer_datei()
        self.assertEqual((d["fehlversuche"], d["warten_bis"]), (5, 1.7e9 + 30))
        w = P.Versuche(Uhr(3.0), self.wand)                  # Neustart: neue monotone Uhr
        w.laden(d)
        self.assertEqual((w.fehlversuche, w.warten()), (5, 30))
        self.assertTrue(w.erfolg())
        self.assertEqual(w.fuer_datei(), {})


class Konto(Schnell):
    def test_ohne_datei_kein_passwort(self):
        k = self.konto()
        self.assertEqual(k.stand(), {"passwort": False, "warten": 0, "fehler": None})
        self.assertTrue(k.pruefen("")["stimmt"])
        self.assertTrue(k.pruefen(None)["stimmt"])
        self.assertFalse(os.path.exists(self.konto_dir))       # Prüfen schreibt nichts

    def test_setzen_datei_und_rechte(self):
        k = self.konto()
        self.assertEqual(k.setzen("geheim1")["passwort"], True)
        self.assertEqual(stat.S_IMODE(os.stat(self.konto_dir).st_mode), 0o700)
        pfad = os.path.join(self.konto_dir, E.KONTO_DATEI)
        self.assertEqual(stat.S_IMODE(os.stat(pfad).st_mode), 0o600)
        with open(pfad) as f:
            roh = f.read()
        self.assertNotIn("geheim1", roh)
        d = json.loads(roh)
        self.assertEqual((d["version"], d["hash"]["verfahren"], d["hash"]["iterationen"]), (1, "pbkdf2_sha256", 10000))
        neu = self.konto()                                       # Neustart des Dienstes
        self.assertTrue(neu.pruefen("geheim1")["stimmt"])
        self.assertFalse(neu.pruefen("geheim2")["stimmt"])

    def test_aendern_nur_mit_altem(self):
        k = self.konto()
        k.setzen("geheim1")
        for alt in (None, "falsch"):
            with self.assertRaises(E.Fehler) as e:
                k.setzen("neu12345", alt)
            self.assertEqual(e.exception.code, "wrong_password")
        with self.assertRaises(E.Fehler) as e:
            k.setzen("neu12345", 1234)
        self.assertEqual(e.exception.code, "bad_params")
        k.setzen("neu12345", "geheim1")
        self.assertTrue(k.pruefen("neu12345")["stimmt"])
        self.assertEqual(k.versuche.fehlversuche, 0)             # Erfolg setzt den Zähler zurück

    def test_ungueltiges_neues_passwort_zaehlt_nicht(self):
        k = self.konto()
        k.setzen("geheim1")
        with self.assertRaises(E.Fehler) as e:
            k.setzen("abc", "falsch")
        self.assertEqual(e.exception.code, "bad_password")
        self.assertEqual(k.versuche.fehlversuche, 0)

    def test_wartezeit_waechst_und_uebersteht_neustart(self):
        k = self.konto()
        k.setzen("geheim1")
        for _ in range(P.FREI_VERSUCHE):
            self.assertFalse(k.pruefen("falsch")["stimmt"])
        self.assertEqual(k.stand()["warten"], 30)
        with self.assertRaises(E.Fehler) as e:
            k.pruefen("geheim1")                                 # auch das richtige: erst warten
        self.assertEqual(e.exception.code, "too_many_attempts")
        with self.assertRaises(E.Fehler):
            k.setzen("neu12345", "geheim1")                      # Ändern wartet genauso
        self.wand.t += 10
        neu = self.konto(uhr=Uhr(5.0))
        self.assertEqual(neu.stand()["warten"], 20)
        self.assertEqual(self.datei()["fehlversuche"], 5)
        self.wand.t += 20
        neu = self.konto(uhr=Uhr(5.0))
        self.assertFalse(neu.pruefen("falsch")["stimmt"])
        self.assertEqual(neu.stand()["warten"], 60)              # der nächste Fehler verdoppelt

    def test_entfernen_nur_im_profil_dev(self):
        k = self.konto("user")
        k.setzen("geheim1")
        with self.assertRaises(E.Fehler) as e:
            k.entfernen("geheim1")
        self.assertEqual(e.exception.code, "not_possible")
        self.assertEqual(k.versuche.fehlversuche, 0)              # zählt nicht als Versuch
        dev = self.konto("dev")
        with self.assertRaises(E.Fehler):
            dev.entfernen("falsch")
        self.assertFalse(dev.entfernen("geheim1")["passwort"])
        self.assertFalse(self.konto("dev").stand()["passwort"])
        self.assertNotIn("hash", self.datei())

    def test_profil_aus_der_umgebung(self):
        alt = os.environ.get("ONEHUMANITY_PROFIL")
        self.addCleanup(lambda: os.environ.pop("ONEHUMANITY_PROFIL", None) if alt is None else
                        os.environ.__setitem__("ONEHUMANITY_PROFIL", alt))
        os.environ.pop("ONEHUMANITY_PROFIL", None)
        k = E.Konto(self.konto_dir)
        k.setzen("geheim1")
        with self.assertRaises(E.Fehler):
            k.entfernen("geheim1")                                # ohne Angabe: user
        os.environ["ONEHUMANITY_PROFIL"] = "dev"
        self.assertFalse(k.entfernen("geheim1")["passwort"])

    def test_uebernehmen(self):
        alt = P.hash_neu("geheim1")
        k = self.konto()
        z = k.uebernehmen(alt)
        self.assertEqual((z["uebernommen"], z["passwort"]), (True, True))
        self.assertTrue(self.konto().pruefen("geheim1")["stimmt"])
        anderes = P.hash_neu("anderes1")
        self.assertFalse(k.uebernehmen(anderes)["uebernommen"])   # hat schon eins: bleibt
        self.assertTrue(k.pruefen("geheim1")["stimmt"])
        for kaputt in (None, {}, dict(alt, iterationen=5), "geheim1"):
            with self.assertRaises(E.Fehler) as e:
                self.konto().uebernehmen(kaputt)
            self.assertEqual(e.exception.code, "bad_params")

    def test_kaputte_datei(self):
        os.makedirs(self.konto_dir)
        pfad = os.path.join(self.konto_dir, E.KONTO_DATEI)
        for inhalt in ("{", "[]", '{"version": 2}', '{"version": true}', '{"version": 1, "x": 1}', '{"version": 1, "hash": {}}',
                       '{"version": 1, "fehlversuche": -1}', "x" * 5000):
            with open(pfad, "w") as f:
                f.write(inhalt)
            k = self.konto()
            self.assertEqual(k.stand()["passwort"], False, inhalt[:30])
            self.assertIn("ungültig", k.stand()["fehler"], inhalt[:30])
            self.assertTrue(os.path.exists(pfad + ".ungueltig"))
            self.assertFalse(os.path.exists(pfad))
        k.setzen("geheim1")                                      # danach geht es wieder
        self.assertIsNone(self.konto().stand()["fehler"])

    def test_verweis_wird_nicht_gelesen(self):
        os.makedirs(self.konto_dir)
        fremd = os.path.join(self.tmp, "fremd.json")
        with open(fremd, "w") as f:
            json.dump({"version": 1, "hash": P.hash_neu("geheim1")}, f)
        os.symlink(fremd, os.path.join(self.konto_dir, E.KONTO_DATEI))
        k = self.konto()
        self.assertEqual(k.stand()["passwort"], False)
        self.assertIn("nicht lesbar", k.stand()["fehler"])

    @unittest.skipIf(os.geteuid() == 0, "root darf überall schreiben")
    def test_nicht_schreibbar(self):
        os.makedirs(self.konto_dir)
        os.chmod(self.konto_dir, 0o500)
        self.addCleanup(os.chmod, self.konto_dir, 0o700)
        k = self.konto()
        with self.assertRaises(E.Fehler) as e:
            k.setzen("geheim1")
        self.assertEqual(e.exception.code, "not_writable")
        self.assertFalse(k.stand()["passwort"])                  # nichts halb gesetzt
        with self.assertRaises(E.Fehler):
            k.uebernehmen(P.hash_neu("geheim1"))
        self.assertFalse(k.stand()["passwort"])

    def test_passwort_nie_im_protokoll(self):
        k = self.konto("dev")
        with self.assertLogs("onehumanity_os.einstellungen_dienst", logging.INFO) as cm:
            k.setzen("Zebra-4711")
            k.pruefen("Falsch-0815")
            k.setzen("Neu-2342x", "Zebra-4711")
            k.entfernen("Neu-2342x")
        text = "\n".join(cm.output)
        for pw in ("Zebra-4711", "Falsch-0815", "Neu-2342x"):
            self.assertNotIn(pw, text)
        self.assertIn("Falsches Passwort", text)


class DienstBefehle(Schnell):
    def setUp(self):
        Schnell.setUp(self)
        self.d = E.Dienst(konto=self.konto("dev"))

    def befehl(self, name, **args):
        return self.d.ausfuehren({"befehl": name, "args": args})

    def test_befehle(self):
        self.assertEqual(self.befehl("konto.stand")["ergebnis"]["passwort"], False)
        self.assertTrue(self.befehl("konto.setzen", neu="geheim1")["ok"])
        self.assertTrue(self.befehl("konto.pruefen", passwort="geheim1")["ergebnis"]["stimmt"])
        self.assertFalse(self.befehl("konto.pruefen", passwort="nein")["ergebnis"]["stimmt"])
        out = self.befehl("konto.setzen", neu="neu12345", alt="falsch")
        self.assertEqual((out["ok"], out["code"]), (False, "wrong_password"))
        self.assertEqual(self.befehl("konto.pruefen", passwort="x", hash="y")["code"], "bad_params")
        self.assertTrue(self.befehl("konto.entfernen", alt="geheim1")["ok"])

    def test_wartet_nicht_hinter_langen_befehlen(self):
        self.d._lock.acquire()                                    # z. B. WLAN verbinden (bis 30 s)
        self.addCleanup(self.d._lock.release)
        out = []
        t = threading.Thread(target=lambda: out.append(self.befehl("konto.stand")))
        t.start()
        t.join(2)
        self.assertEqual(len(out), 1)
        self.assertTrue(out[0]["ok"])


class FalscherDienst(threading.Thread):
    """Unix-Socket mit dem echten Dienst dahinter (ohne Peer-Prüfung: SO_PEERCRED gibt es nur unter Linux)."""

    def __init__(self, pfad, dienst):
        threading.Thread.__init__(self, daemon=True)
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.bind(pfad)
        self.s.listen(4)
        self.dienst, self.befehle = dienst, []

    def run(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            with c:
                anfrage = json.loads(c.makefile("rb").readline())
                self.befehle.append(anfrage["befehl"])
                c.sendall(json.dumps(self.dienst.ausfuehren(anfrage)).encode() + b"\n")


class MitDienst(Schnell):
    """Seite des Daemons: Sperre spricht über einen echten Unix-Socket mit dem echten Dienst (dienst_befehl)."""

    def setUp(self):
        Schnell.setUp(self)
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(self.state)
        self.sock = os.path.join(self.tmp, "d.sock")
        self.profil = "dev"
        self.dienst = E.Dienst(konto=self.konto(self.profil))
        self.srv = None
        self.erreichbar = True

    def starten(self):
        self.srv = FalscherDienst(self.sock, self.dienst)
        self.srv.start()
        self.addCleanup(self.srv.s.close)

    def aufruf(self, befehl, args=None):
        if not self.erreichbar:
            raise ApiError(503, "service_unavailable", "Einstellungs-Dienst nicht erreichbar")
        return dienst_befehl(self.sock, befehl, args, timeout=2)

    def sperre(self, pflicht=False, uhr=None):
        return S.Sperre(self.state, uhr=uhr or self.uhr, wand=self.wand, dienst=self.aufruf, pflicht=pflicht)

    def sperre_json(self):
        with open(os.path.join(self.state, "sperre.json")) as f:
            return json.load(f)

    def altes_passwort(self, pw="geheim1", fehlversuche=0):
        """sperre.json wie vor H2: Hash im Daemon."""
        alt = S.Sperre(self.state, uhr=self.uhr, wand=self.wand)
        alt.passwort_setzen(pw)
        alt.auto_setzen(5)
        for _ in range(fehlversuche):
            alt.pruefen("falsch")


class Uebernahme(MitDienst):
    def test_altes_passwort_zieht_in_den_dienst(self):
        self.altes_passwort(fehlversuche=2)
        self.assertIn("hash", self.sperre_json())
        self.starten()
        sp = self.sperre()
        self.assertTrue(sp.abgleichen())
        self.assertEqual(self.srv.befehle, ["konto.uebernehmen"])
        d = self.sperre_json()
        self.assertEqual(d, {"auto": 5})                          # Hash und Zähler weg, der Rest bleibt
        self.assertTrue(sp.im_dienst)
        self.assertTrue(sp.hat_passwort)
        self.assertTrue(sp.pruefen("geheim1"))
        self.assertFalse(sp.pruefen("falsch"))
        self.assertEqual(self.datei()["fehlversuche"], 1)         # gezählt wird im Dienst
        self.assertNotIn("fehlversuche", self.sperre_json())
        self.assertTrue(self.sperre().abgleichen())               # nächster Start: nur noch der Stand
        self.assertEqual(self.srv.befehle[-1], "konto.stand")

    def test_dienst_hat_schon_eins(self):
        self.dienst.konto.setzen("neues12")
        self.altes_passwort("geheim1")
        self.starten()
        sp = self.sperre()
        self.assertTrue(sp.abgleichen())
        self.assertNotIn("hash", self.sperre_json())
        self.assertFalse(sp.pruefen("geheim1"))
        self.assertTrue(sp.pruefen("neues12"))

    def test_dienst_nicht_da_altes_passwort_gilt_weiter(self):
        self.altes_passwort("geheim1")
        self.erreichbar = False
        sp = self.sperre()
        self.assertFalse(sp.abgleichen(versuche=3, schlafen=lambda s: None))
        self.assertFalse(sp.im_dienst)
        self.assertTrue(sp.hat_passwort)
        self.assertTrue(sp.pruefen("geheim1"))                    # niemand wird ausgesperrt
        self.assertIn("noch nicht im Einstellungs-Dienst", sp.zustand()["konto_fehler"])
        self.assertIn("hash", self.sperre_json())
        self.erreichbar = True                                    # Dienst kommt: beim nächsten Prüfen übergeben
        self.starten()
        self.assertTrue(sp.pruefen("geheim1"))
        self.assertEqual(self.srv.befehle, ["konto.uebernehmen", "konto.pruefen"])
        self.assertNotIn("hash", self.sperre_json())
        self.assertIsNone(sp.zustand()["konto_fehler"])

    @unittest.skipIf(os.geteuid() == 0, "root darf überall schreiben")
    def test_dienst_kann_nicht_speichern(self):
        os.makedirs(self.konto_dir)
        os.chmod(self.konto_dir, 0o500)                           # wie eine Unit von vor H2 ohne StateDirectory
        self.addCleanup(os.chmod, self.konto_dir, 0o700)
        self.altes_passwort("geheim1")
        self.starten()
        sp = self.sperre()
        self.assertFalse(sp.abgleichen())
        self.assertTrue(sp.pruefen("geheim1"))
        self.assertIn("nicht gespeichert", sp.zustand()["konto_fehler"])


class Dienstbetrieb(MitDienst):
    def setUp(self):
        MitDienst.setUp(self)
        self.starten()

    def test_ohne_passwort(self):
        sp = self.sperre()
        self.assertTrue(sp.abgleichen())
        self.assertFalse(sp.hat_passwort)
        self.assertTrue(sp.pruefen(""))
        self.assertFalse(os.path.exists(os.path.join(self.state, "sperre.json")))

    def test_setzen_aendern_entfernen(self):
        sp = self.sperre()
        z = sp.passwort_setzen("geheim1")
        self.assertEqual((z["passwort"], z["fehler"], z["konto_fehler"]), (True, None, None))
        self.assertFalse(os.path.exists(os.path.join(self.state, "sperre.json")))   # nichts im Daemon
        with self.assertRaises(ApiError) as e:
            sp.passwort_setzen("neu12345")
        self.assertEqual((e.exception.status, e.exception.code), (403, "wrong_password"))
        with self.assertRaises(ApiError) as e:
            sp.passwort_setzen("abc", "geheim1")
        self.assertEqual(e.exception.status, 400)
        sp.passwort_setzen("neu12345", "geheim1")
        self.assertTrue(self.sperre().pruefen("neu12345"))       # neuer Daemon: gleicher Stand
        self.assertFalse(sp.passwort_entfernen("neu12345")["passwort"])
        self.assertFalse(self.dienst.konto.stand()["passwort"])

    def test_wartezeit_vom_dienst(self):
        sp = self.sperre()
        sp.passwort_setzen("geheim1")
        for _ in range(P.FREI_VERSUCHE):
            self.assertFalse(sp.pruefen("falsch"))
        self.assertEqual(sp.warten(), 30)
        self.assertEqual(sp.zustand()["warten"], 30)
        with self.assertRaises(ApiError) as e:
            sp.pruefen("geheim1")
        self.assertEqual((e.exception.status, e.exception.code), (429, "too_many_attempts"))
        with self.assertRaises(ApiError) as e:
            sp.passwort_setzen("neu12345", "geheim1")
        self.assertEqual(e.exception.status, 429)
        self.assertEqual(self.sperre().zustand()["warten"], 30)  # neuer Daemon fragt den Dienst
        self.uhr.t += 30
        self.dienst.konto.versuche.uhr = self.uhr                 # gleiche Uhr wie der Dienst
        self.assertTrue(sp.pruefen("geheim1"))

    def test_pflicht_im_profil_user(self):
        sp = self.sperre(pflicht=True)
        sp.passwort_setzen("geheim1")
        anzahl = len(self.srv.befehle)
        with self.assertRaises(ApiError) as e:
            sp.passwort_entfernen("geheim1")
        self.assertEqual((e.exception.status, e.exception.code), (409, "not_possible"))
        self.assertEqual(len(self.srv.befehle), anzahl)           # gar nicht erst gefragt
        self.assertTrue(sp.zustand()["pflicht"])

    def test_dienst_im_profil_user_lehnt_auch_ab(self):
        self.dienst.konto.profil = "user"
        sp = self.sperre(pflicht=False)                           # auch wenn der Daemon sich irrte
        sp.passwort_setzen("geheim1")
        with self.assertRaises(ApiError) as e:
            sp.passwort_entfernen("geheim1")
        self.assertEqual(e.exception.code, "not_possible")


class DienstWeg(MitDienst):
    def test_unbekannt_heisst_gesperrt(self):
        self.erreichbar = False
        sp = self.sperre()
        self.assertFalse(sp.abgleichen(versuche=2, schlafen=lambda s: None))
        self.assertTrue(sp.hat_passwort)                          # lieber zu als offen
        with self.assertRaises(ApiError) as e:
            sp.pruefen("")
        self.assertEqual(e.exception.status, 503)
        self.assertIn("nicht erreichbar", sp.zustand()["konto_fehler"])
        self.erreichbar = True
        self.starten()
        self.uhr.t += 2                                          # nächster Abgleich ist fällig
        self.assertFalse(sp.hat_passwort)
        self.assertTrue(sp.pruefen(""))

    def test_abgleich_hoechstens_einmal_je_sekunde(self):
        aufrufe = []

        def weg(befehl, args=None):
            aufrufe.append(befehl)
            raise ApiError(503, "service_unavailable", "weg")
        sp = S.Sperre(self.state, uhr=self.uhr, wand=self.wand, dienst=weg)
        for _ in range(20):
            sp.hat_passwort
            sp.zustand()
        self.assertEqual(len(aufrufe), 1)
        self.uhr.t += 1.5
        sp.hat_passwort
        self.assertEqual(len(aufrufe), 2)

    def test_start_wartet_auf_den_dienst(self):
        versuche, pausen = [], []

        def spaet(befehl, args=None):
            versuche.append(befehl)
            if len(versuche) < 3:
                raise ApiError(503, "service_unavailable", "startet noch")
            return {"passwort": True, "warten": 0, "fehler": None}
        sp = S.Sperre(self.state, uhr=self.uhr, wand=self.wand, dienst=spaet)
        self.assertTrue(sp.abgleichen(versuche=10, pause=0.5, schlafen=pausen.append))
        self.assertEqual((len(versuche), pausen), (3, [0.5, 0.5]))
        self.assertTrue(sp.hat_passwort)

    def test_ungueltige_antwort(self):
        sp = S.Sperre(self.state, uhr=self.uhr, wand=self.wand, dienst=lambda b, a=None: {"passwort": "ja"})
        self.assertFalse(sp.abgleichen())
        self.assertTrue(sp.hat_passwort)

    @unittest.skipIf(os.geteuid() == 0, "root darf überall schreiben")
    def test_rueckfall_wenn_dienst_nicht_speichern_kann(self):
        os.makedirs(self.konto_dir)
        os.chmod(self.konto_dir, 0o500)
        self.addCleanup(os.chmod, self.konto_dir, 0o700)
        self.starten()
        sp = self.sperre()
        z = sp.passwort_setzen("geheim1")                         # sonst hinge die Einrichtung im Profil user
        self.assertTrue(z["passwort"])
        self.assertIn("hash", self.sperre_json())
        self.assertFalse(sp.im_dienst)
        self.assertTrue(sp.pruefen("geheim1"))

    @unittest.skipIf(os.geteuid() == 0, "root darf überall schreiben")
    def test_kein_rueckfall_wenn_dienst_ein_passwort_hat(self):
        self.dienst.konto.setzen("geheim1")
        os.chmod(self.konto_dir, 0o500)
        self.addCleanup(os.chmod, self.konto_dir, 0o700)
        self.starten()
        sp = self.sperre()
        with self.assertRaises(ApiError) as e:
            sp.passwort_setzen("neu12345", "geheim1")
        self.assertEqual(e.exception.code, "not_writable")
        self.assertFalse(os.path.exists(os.path.join(self.state, "sperre.json")))
        self.assertTrue(sp.pruefen("geheim1"))


if __name__ == "__main__":
    unittest.main()
