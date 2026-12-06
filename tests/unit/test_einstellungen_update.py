"""Updater U3 Teil 2b (PLAN.md 3g): Marken für den Starter im Einstellungs-Dienst, Stabil- und Sauber-Meldung,
Befehle."""
import errno
import hashlib
import importlib.util
import json
import os
import shutil
import stat
import tempfile
import threading
import unittest
from unittest import mock

from onehumanity_os import einstellungen_dienst as D
from onehumanity_os import server
from onehumanity_os.__main__ import eigene_version, sauber_melden, stabil_melden
from onehumanity_os.core import ApiError
from tests.unit.test_apppaket import zip_aus
from tests.unit.test_ospaket import paket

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
        self.assertEqual(D.VERLAUF_ARTEN, S.VERLAUF_ARTEN)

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

    def test_sauber(self):
        # Gleiche Regel wie „stabil“: nur für die aktive Version, sonst bleibt die Marke weg
        self.assertEqual(self.u.sauber("0.1.0"), {"version": "0.1.0"})
        self.assertEqual(S.lies_version(os.path.join(self.ordner, "sauber")), "0.1.0")   # so liest es der Starter
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "stabil")))
        os.unlink(os.path.join(self.ordner, "sauber"))
        for falsch, code in (("0.0.9", "not_possible"), (None, "bad_params"), ("../0.1.0", "bad_params")):
            with self.assertRaises(D.Fehler) as cm:
                self.u.sauber(falsch)
            self.assertEqual(cm.exception.code, code)
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "sauber")))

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
        self.assertEqual(d.ausfuehren({"befehl": "update.sauber", "args": {"version": "0.1.0"}}),
                         {"ok": True, "ergebnis": {"version": "0.1.0"}})
        self.assertEqual(d.ausfuehren({"befehl": "update.sauber", "args": {"version": "0.0.9"}})["code"],
                         "not_possible")
        self.assertEqual(d.ausfuehren({"befehl": "update.sauber", "args": {"version": "0.1.0", "x": 1}})["code"],
                         "bad_params")
        self.assertEqual(d.ausfuehren({"befehl": "update.zurueck"})["code"], "not_possible")
        # Die Marken warten nicht hinter einem langen Befehl, der die Sperre hält (z. B. WLAN verbinden)
        antworten = []
        with d._lock:
            for befehl in ("update.sauber", "update.stabil"):
                t = threading.Thread(target=lambda b=befehl: antworten.append(
                    d.ausfuehren({"befehl": b, "args": {"version": "0.1.0"}})["ok"]))
                t.start()
                t.join(2)
                self.assertFalse(t.is_alive(), befehl)
        self.assertEqual(antworten, [True, True])
        self.assertTrue(d.ausfuehren({"befehl": "update.stand"})["ok"])


class StabilMelden(unittest.TestCase):
    class Schein:
        def __init__(self, antworten):
            self.antworten, self.aufrufe, self.timeouts = list(antworten), [], []

        def dienst(self, befehl, args=None, timeout=None):
            self.aufrufe.append((befehl, args))
            self.timeouts.append(timeout)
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
        self.assertFalse(sauber_melden(e, None))
        self.assertEqual(e.aufrufe, [])

    def test_sauber_melden(self):
        # Beim Beenden: kurze Wartezeit je Verbindung und nur ein zweiter Versuch, damit das Herunterfahren
        # nicht wartet. „stabil“ nimmt die normale Wartezeit des Dienstes (None).
        weg = ApiError(503, "service_unavailable", "nicht erreichbar")
        e = self.Schein([weg, {"version": "0.1.0"}])
        self.assertTrue(sauber_melden(e, "0.1.0", pause=0))
        self.assertEqual(e.aufrufe, [("update.sauber", {"version": "0.1.0"})] * 2)
        self.assertEqual(e.timeouts, [1.0, 1.0])
        e = self.Schein([weg, weg, weg])
        self.assertFalse(sauber_melden(e, "0.1.0", pause=0))
        self.assertEqual(len(e.aufrufe), 2)
        e = self.Schein([ApiError(409, "not_possible", "nicht aktiv")])
        self.assertFalse(sauber_melden(e, "0.1.0", pause=0))
        self.assertEqual(len(e.aufrufe), 1)
        e = self.Schein([{"version": "0.1.0"}])
        self.assertTrue(stabil_melden(e, "0.1.0", pause=0))
        self.assertEqual(e.timeouts, [None])

    def test_eigene_version(self):
        self.assertEqual(eigene_version("/usr/local/lib/onehumanity-os/versionen/0.1.0/onehumanity_os"), "0.1.0")
        self.assertIsNone(eigene_version("/usr/local/lib/onehumanity-os/onehumanity_os"))
        self.assertIsNone(eigene_version())                      # Unit-Tests laufen aus dem Repo


class Befehle(unittest.TestCase):
    def test_rolle_einstellungen(self):
        self.assertTrue({"update.zuruecksetzen", "update.verlauf"} <= server.EINSTELLUNGEN_BEFEHLE)


HAUPT = "RW" + "A" * 54        # öffentliche Schlüssel im Format von minisign (Base64, 56 Zeichen)
TEST = "RW" + "B" * 54
FREMD = "RW" + "C" * 54


def falsches_minisign(aufrufe):
    """Wie minisign -V -H -Q: Die „Signatur“ ist hier JSON mit Schlüssel, SHA-256 der Datei und Kommentar."""
    def run(args, timeout):
        aufrufe.append(list(args))
        k, m, x = (args[args.index(o) + 1] for o in ("-P", "-m", "-x"))
        try:
            with open(x) as f:
                sig = json.load(f)
        except (OSError, ValueError):
            return 2, "", "Error while reading the signature file"
        with open(m, "rb") as f:
            summe = hashlib.sha256(f.read()).hexdigest()
        if sig.get("schluessel") != k:
            return 1, "", "Signature key id ... but the key id in the public key is ..."
        if sig.get("sha256") != summe:
            return 1, "", ""
        return 0, sig["kommentar"] + "\n", ""
    return run


class Installieren(unittest.TestCase):
    """update.installieren (U4): Kopie aus dem Download-Ordner, Signatur, Version und Kanal, Entpacken, Marke."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.basis = os.path.join(self.tmp, "lib")
        self.ordner = os.path.join(self.tmp, "update")
        self.download = os.path.join(self.tmp, "download")
        for v in ("0.1.0", "0.0.9"):
            os.makedirs(os.path.join(self.basis, "versionen", v))
        os.symlink("versionen/0.1.0", os.path.join(self.basis, "aktuell"))
        os.makedirs(os.path.join(self.basis, "eingang"))
        os.makedirs(os.path.join(self.basis, "schluessel"))
        os.makedirs(self.download)
        self.schluessel_ablegen(D.SCHLUESSEL, HAUPT)
        self.schluessel_ablegen(D.TEST_SCHLUESSEL, TEST)
        self.minisign = os.path.join(self.tmp, "minisign")
        open(self.minisign, "w").close()
        self.aufrufe = []
        self.u = self.update("dev")

    def update(self, profil):
        return D.Update(self.basis, self.ordner, download=self.download, besitzer=os.getuid(), profil=profil,
                        run=falsches_minisign(self.aufrufe), minisign=self.minisign, schluessel_uid=os.getuid())

    def schluessel_ablegen(self, name, k):
        pfad = os.path.join(self.basis, "schluessel", name)
        with open(pfad, "w") as f:
            f.write("untrusted comment: minisign public key 0123456789ABCDEF\n%s\n" % k)
        os.chmod(pfad, 0o644)

    def ablegen(self, daten, version="0.2.0", kanal="stabil", schluessel=HAUPT, sig=True):
        with open(os.path.join(self.download, D.PAKET_DATEI), "wb") as f:
            f.write(daten)
        if sig:
            with open(os.path.join(self.download, D.SIGNATUR_DATEI), "w") as f:
                json.dump({"schluessel": schluessel, "sha256": hashlib.sha256(daten).hexdigest(),
                           "kommentar": "version=%s kanal=%s" % (version, kanal)}, f)

    def versionen(self):
        return sorted(os.listdir(os.path.join(self.basis, "versionen")))

    def eingang(self):
        return sorted(os.listdir(os.path.join(self.basis, "eingang")))

    def abgelehnt(self, code, teil, kanal="stabil", u=None, versionen=("0.0.9", "0.1.0"), eingang=()):
        with self.assertRaises(D.Fehler) as cm:
            (u or self.u).installieren(kanal)
        self.assertEqual(cm.exception.code, code, cm.exception.meldung)
        self.assertIn(teil, cm.exception.meldung)
        self.assertEqual(self.versionen(), sorted(versionen), "versionen/ unverändert")
        self.assertEqual(self.eingang(), sorted(eingang), "nichts entpackt")
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "wartend")), "keine Marke")
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "pruefung")), "Prüfordner weg")
        return cm.exception.meldung

    def test_gueltig(self):
        self.ablegen(zip_aus(paket()))
        erg = self.u.installieren("stabil")
        self.assertEqual((erg["version"], erg["kanal"], erg["wirkt"]), ("0.2.0", "stabil", "beim nächsten Neustart"))
        self.assertEqual(erg["changelog"]["punkte"], ["Neue Kacheln", "Schnellere Suche"])
        self.assertEqual(self.versionen(), ["0.0.9", "0.1.0"])           # versionen/ fasst nur der Starter an
        self.assertEqual(self.eingang(), ["0.2.0"])
        self.assertEqual(S.lies_version(os.path.join(self.ordner, "wartend")), "0.2.0")   # so liest es der Starter
        self.assertEqual(self.u.stand()["wartend"], "0.2.0")
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "pruefung")))
        # minisign prüfte die Kopie im root-eigenen Ordner, nicht die Datei im Download-Ordner
        a = self.aufrufe[0]
        self.assertEqual(a[:6], [self.minisign, "-V", "-H", "-Q", "-P", HAUPT])
        self.assertEqual(a[a.index("-m") + 1], os.path.join(self.ordner, "pruefung", D.PAKET_DATEI))
        self.assertEqual(a[a.index("-x") + 1], os.path.join(self.ordner, "pruefung", D.SIGNATUR_DATEI))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.basis, "eingang", "0.2.0")).st_mode), 0o755)

    def test_ohne_oder_mit_falscher_signatur(self):
        daten = zip_aus(paket())
        self.ablegen(daten, sig=False)
        self.abgelehnt("not_possible", "onehumanity-os.zip.minisig fehlt im Download-Ordner")
        with open(os.path.join(self.download, D.SIGNATUR_DATEI), "w") as f:
            f.write("")
        self.abgelehnt("bad_package", "Signatur fehlt, ist ungültig")
        self.ablegen(daten, schluessel=FREMD)
        self.abgelehnt("bad_package", "von keinem vertrauten Schlüssel")
        self.ablegen(daten)
        with open(os.path.join(self.download, D.PAKET_DATEI), "ab") as f:
            f.write(b"x")                                   # nach dem Signieren verändert
        self.abgelehnt("bad_package", "Signatur fehlt, ist ungültig")

    def test_aeltere_oder_gleiche_version(self):
        for v in ("0.0.5", "0.1.0", "0.1.0-rc.1"):
            with self.subTest(v=v):
                self.ablegen(zip_aus(paket(v)), version=v)
                self.abgelehnt("not_possible", "ist nicht neuer als die aktive Version 0.1.0")

    def test_signierte_version_gilt(self):
        # Paket sagt 0.2.0, signiert ist 0.3.0: der Inhalt passt nicht zur Signatur
        self.ablegen(zip_aus(paket("0.2.0")), version="0.3.0")
        self.abgelehnt("bad_package", "passt nicht zur signierten Version 0.3.0")

    def test_kanal(self):
        self.ablegen(zip_aus(paket()), kanal="vorschau")
        self.abgelehnt("not_possible", "für den Kanal vorschau signiert, eingestellt ist stabil")
        self.abgelehnt("not_possible", "nur im Profil dev", kanal="vorschau", u=self.update("user"))
        for k in ("beta", None, 1):
            self.abgelehnt("bad_params", "kanal: stabil oder vorschau", kanal=k)
        self.assertEqual(self.u.installieren("vorschau")["kanal"], "vorschau")

    def test_vorschau_nimmt_auch_stabil(self):
        self.ablegen(zip_aus(paket()))
        self.assertEqual(self.u.installieren("vorschau")["kanal"], "stabil")

    def test_testschluessel_nur_im_profil_dev(self):
        self.ablegen(zip_aus(paket()), schluessel=TEST)
        self.abgelehnt("bad_package", "von keinem vertrauten Schlüssel", u=self.update("user"))
        self.assertEqual([a[a.index("-P") + 1] for a in self.aufrufe], [HAUPT])
        self.assertEqual(self.u.installieren("stabil")["version"], "0.2.0")

    def test_schluessel_nur_sicher_abgelegt(self):
        self.ablegen(zip_aus(paket()), schluessel=TEST)
        pfad = os.path.join(self.basis, "schluessel", D.TEST_SCHLUESSEL)
        os.chmod(pfad, 0o664)                               # für die Gruppe schreibbar
        with self.assertLogs("onehumanity_os.einstellungen_dienst", "WARNING") as logs:
            self.abgelehnt("bad_package", "von keinem vertrauten Schlüssel")
        self.assertIn("test.pub nicht beachtet", logs.output[0])
        os.unlink(pfad)
        os.symlink(os.path.join(self.tmp, "anderswo.pub"), pfad)   # Verweis
        with open(os.path.join(self.tmp, "anderswo.pub"), "w") as f:
            f.write("untrusted comment: x\n%s\n" % TEST)
        with self.assertLogs("onehumanity_os.einstellungen_dienst", "WARNING"):
            self.abgelehnt("bad_package", "von keinem vertrauten Schlüssel")
        os.unlink(pfad)
        for inhalt in ("kein schluessel\n", "x\n%s\n%s\n" % (TEST, TEST), "x\n%s\n" % (TEST + "A")):
            with open(pfad, "w") as f:
                f.write(inhalt)
            with self.subTest(inhalt=inhalt), self.assertLogs("onehumanity_os.einstellungen_dienst", "WARNING"):
                self.abgelehnt("bad_package", "von keinem vertrauten Schlüssel")
        with open(pfad, "w") as f:                          # SLH-DSA von minisign 2.0 ohne -E: Base64 von "SL…"
            f.write("x\n%s\n" % ("U0" + "B" * 54))
        with self.assertLogs("onehumanity_os.einstellungen_dienst", "WARNING") as logs:
            self.abgelehnt("bad_package", "von keinem vertrauten Schlüssel")
        self.assertIn("test.pub nicht beachtet: kein öffentlicher Ed25519-Schlüssel von minisign", logs.output[0])
        os.unlink(pfad)
        os.unlink(os.path.join(self.basis, "schluessel", D.SCHLUESSEL))
        self.abgelehnt("not_available", "kein öffentlicher Schlüssel")
        self.assertEqual(D.Update(self.basis, self.ordner, profil="dev").schluessel_uid, 0)    # im Gerät: root

    def test_minisign_fehlt_oder_kommentar_kaputt(self):
        self.ablegen(zip_aus(paket()))
        os.unlink(self.minisign)
        self.abgelehnt("not_available", "minisign fehlt")
        open(self.minisign, "w").close()
        self.u.run = lambda args, timeout: (0, "version=0.2.0 kanal=stabil extra\n", "")
        self.abgelehnt("bad_package", "Kommentar ist nicht")

    def test_abgelehnte_oder_vorhandene_version(self):
        self.ablegen(zip_aus(paket()))
        os.makedirs(self.ordner)
        with open(os.path.join(self.ordner, "zustand.json"), "w") as f:
            json.dump({"aktiv": "0.1.0", "abgelehnt": ["0.2.0"]}, f)
        self.abgelehnt("not_possible", "wurde schon einmal verlassen")
        os.unlink(os.path.join(self.ordner, "zustand.json"))
        os.makedirs(os.path.join(self.basis, "versionen", "0.2.0"))
        self.abgelehnt("not_possible", "Version 0.2.0 liegt schon vor", versionen=("0.0.9", "0.1.0", "0.2.0"))
        with open(os.path.join(self.ordner, "wartend"), "w") as f:
            f.write("0.2.0\n")
        with self.assertRaises(D.Fehler) as cm:
            self.u.installieren("stabil")
        self.assertIn("wartet schon auf den Neustart", cm.exception.meldung)
        os.rmdir(os.path.join(self.basis, "versionen", "0.2.0"))
        os.makedirs(os.path.join(self.basis, "eingang", "0.2.0"))       # wartet im Eingang
        with self.assertRaises(D.Fehler) as cm:
            self.u.installieren("stabil")
        self.assertIn("Version 0.2.0 wartet schon auf den Neustart", cm.exception.meldung)
        self.assertEqual(self.eingang(), ["0.2.0"])

    def test_kaputter_inhalt_trotz_signatur(self):
        self.ablegen(zip_aus(paket(dazu=[("onehumanity_os/boese.so", b"\x7fELF")])))
        self.abgelehnt("bad_package", "Dateityp")
        self.ablegen(zip_aus(paket(dazu=[("../ausbruch.py", b"x")])))
        self.abgelehnt("bad_package", ". oder ..")

    def test_nur_normale_dateien_des_daemons(self):
        daten = zip_aus(paket())
        self.ablegen(daten)
        paket_pfad = os.path.join(self.download, D.PAKET_DATEI)
        echt = os.path.join(self.tmp, "echt.zip")
        os.rename(paket_pfad, echt)
        os.symlink(echt, paket_pfad)
        self.abgelehnt("bad_package", "ist ein Verweis, keine Datei")
        os.unlink(paket_pfad)
        os.mkfifo(paket_pfad)                               # darf den Dienst nicht blockieren
        self.abgelehnt("bad_package", "keine normale Datei des Daemons")
        os.unlink(paket_pfad)
        os.link(echt, paket_pfad)                           # harter Link (zweiter Name)
        self.abgelehnt("bad_package", "keine normale Datei des Daemons")
        os.unlink(echt)
        self.u.besitzer = os.getuid() + 1
        self.abgelehnt("bad_package", "keine normale Datei des Daemons")
        self.u.besitzer = os.getuid()
        with mock.patch.object(D.ospaket, "MAX_PAKET", 100):
            self.abgelehnt("bad_package", "onehumanity-os.zip zu groß")
        if os.getuid() != 0:                                # wie root ohne CAP_DAC_OVERRIDE im Gerät: nicht lesbar
            os.chmod(paket_pfad, 0)
            self.abgelehnt("not_possible", "der Daemon muss Downloads mit 0644 ablegen")
            os.chmod(paket_pfad, 0o644)
        self.assertEqual(self.u.installieren("stabil")["version"], "0.2.0")

    def test_ersetzt_aeltere_wartende_version(self):
        os.makedirs(self.ordner)
        os.makedirs(os.path.join(self.basis, "eingang", "0.1.5"))
        with open(os.path.join(self.ordner, "wartend"), "w") as f:
            f.write("0.1.5\n")
        self.ablegen(zip_aus(paket()))
        self.u.installieren("stabil")
        self.assertEqual((self.eingang(), self.u.wartend()), (["0.2.0"], "0.2.0"))
        self.ablegen(zip_aus(paket("0.3.0")), version="0.3.0")
        self.u.installieren("stabil")
        self.assertEqual((self.eingang(), self.u.wartend()), (["0.3.0"], "0.3.0"))
        self.assertEqual(self.versionen(), ["0.0.9", "0.1.0"])           # aktive und vorherige: nie angefasst

    def test_nicht_aelter_als_die_wartende(self):
        os.makedirs(self.ordner)
        os.makedirs(os.path.join(self.basis, "eingang", "0.3.0"))
        with open(os.path.join(self.ordner, "wartend"), "w") as f:
            f.write("0.3.0\n")
        self.ablegen(zip_aus(paket()))
        with self.assertRaises(D.Fehler) as cm:
            self.u.installieren("stabil")
        self.assertEqual(cm.exception.code, "not_possible")
        self.assertIn("Version 0.2.0 ist älter als 0.3.0, die schon auf den Neustart wartet", cm.exception.meldung)
        self.assertEqual((self.eingang(), self.u.wartend()), (["0.3.0"], "0.3.0"))

    def test_ohne_marke_bleibt_nichts_im_eingang(self):
        self.ablegen(zip_aus(paket()))
        with mock.patch.object(self.u, "_marke", side_effect=OSError(errno.ENOSPC, "Kein Platz")):
            with self.assertRaises(OSError):
                self.u.installieren("stabil")
        self.assertEqual((self.eingang(), self.versionen()), ([], ["0.0.9", "0.1.0"]))
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "pruefung")))

    def test_platte_voll_ist_kein_paketfehler(self):
        self.ablegen(zip_aus(paket()))
        with mock.patch.object(D.ospaket.os, "sync", side_effect=OSError(errno.ENOSPC, "Kein Platz")):
            meldung = self.abgelehnt("failed", "Speichern fehlgeschlagen")
        self.assertIn("Kein Platz", meldung)

    def test_ueber_den_dienst_ohne_die_anderen_aufzuhalten(self):
        self.ablegen(zip_aus(paket()))
        d = D.Dienst(update=self.u, ton=object(), helligkeit=object(), wlan=object(), energie=object(),
                     zeit=object(), startbild=object(), bluetooth=object(), profil=object())
        self.assertEqual(d.ausfuehren({"befehl": "update.installieren", "args": {"kanal": "stabil", "x": 1}})["code"],
                         "bad_params")
        ergebnis = []
        with d._lock:                       # ein anderer Befehl läuft gerade: die Prüfung wartet nicht auf ihn
            t = threading.Thread(target=lambda: ergebnis.append(
                d.ausfuehren({"befehl": "update.installieren", "args": {"kanal": "stabil"}})))
            t.start()
            t.join(10)
        self.assertEqual(ergebnis[0]["ergebnis"]["version"], "0.2.0")
        self.assertEqual(d.ausfuehren({"befehl": "update.installieren", "args": {"kanal": "stabil"}})["code"],
                         "not_possible")

    def test_codes_im_daemon(self):
        from onehumanity_os.einstellungen import _CODES
        self.assertEqual(_CODES["bad_package"], 422)


if __name__ == "__main__":
    unittest.main()
