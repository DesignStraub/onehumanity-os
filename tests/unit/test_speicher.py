"""Account-Manager H3: verschlüsselter Speicher für Anmeldungen (speicher.py, nur im Einstellungs-Dienst).

fscrypt selbst läuft hier nicht (Linux, root, ext4 mit encrypt): Ein nachgebautes fscrypt antwortet mit den Texten,
die das echte in der Test-VM ausgab (auch die umgebrochenen Fehlermeldungen). Geprüft wird, was speicher.py daraus
macht, welche Befehle es mit welchen Argumenten aufruft und dass ein Passwort nie in den Argumenten steht."""
import logging
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from unittest import mock

from onehumanity_os import speicher as SP

STATUS = '''"{pfad}" is encrypted with fscrypt.

Policy:   {policy}
Options:  padding:32  contents:AES_256_XTS  filenames:AES_256_CTS  policy_version:2
Unlocked: {offen}

Protected with {n} protector{s}:
PROTECTOR         LINKED  DESCRIPTION
{zeilen}
'''
# so bricht fscrypt seine Meldungen um (aus der Test-VM, 8.12.)
NICHT = '''[ERROR] fscrypt status: file or directory
                        "{pfad}" is not
                        encrypted
'''
SCHON_OFFEN = '''[ERROR] fscrypt unlock: {pfad}: this file or
                        directory is already unlocked
'''
FALSCH = "[ERROR] fscrypt {was}: incorrect key provided\n"
TEILWEISE_LOCK = ("[ERROR] fscrypt lock: Directory was incompletely locked because some files are still open. These "
                  "files remain accessible.\n")


class FalschesFscrypt:
    """Merkt sich verschlüsselte Ordner wie fscrypt (Policy, Schutz, Passwort, offen) und protokolliert jeden Aufruf."""

    def __init__(self):
        self.ordner = {}         # Pfad -> {"policy", "schutz", "pw", "offen"}
        self.metadaten = set()   # vorhandene Policies und Schutze
        self.aufrufe = []        # (args, stdin)
        self.n = 0
        self.fehler = {}         # Befehl -> (Code, Ausgabe): erzwungener Fehler
        self.weitere_schutze = []
        self.nach_lock = []      # Zustand nach dem n-ten lock (sonst False = ganz zu), z. B. "Partially (…)"

    def __call__(self, args, eingabe):
        self.aufrufe.append((list(args), eingabe))
        assert args[0] == "/usr/bin/fscrypt"
        befehl = args[1] if args[1] != "metadata" else "metadata " + args[2]
        if befehl in self.fehler:
            return self.fehler[befehl]
        zeilen = eingabe.decode("utf-8").split("\n")
        if befehl == "status":
            o = self.ordner.get(args[2])
            if o is None:
                return 1, NICHT.format(pfad=args[2])
            schutz = [o["schutz"]] + self.weitere_schutze
            z = "\n".join('%s  No      custom protector "%s"' % (s, SP.SCHUTZ_NAME) for s in schutz)
            offen = o["offen"] if isinstance(o["offen"], str) else ("Yes" if o["offen"] else "No")
            return 0, STATUS.format(pfad=args[2], policy=o["policy"], offen=offen,
                                    n=len(schutz), s="" if len(schutz) == 1 else "s", zeilen=z)
        if befehl == "encrypt":
            pfad = args[2]
            assert "--source=custom_passphrase" in args and "--name=" + SP.SCHUTZ_NAME in args and "--quiet" in args
            self.n += 1
            o = {"policy": "%032x" % (0xabc000 + self.n), "schutz": "%016x" % (0xfe00 + self.n), "pw": zeilen[0],
                 "offen": True}
            self.ordner[pfad] = o
            self.metadaten |= {o["policy"], o["schutz"]}
            os.chmod(pfad, 0o700)                      # wie das echte fscrypt
            return 0, ""
        if befehl == "unlock":
            o = self.ordner[args[2]]
            if o["offen"] is True:                      # "Partially …": unlock stellt den Schlüssel wieder bereit
                return 1, SCHON_OFFEN.format(pfad=args[2])
            if zeilen[0] != o["pw"]:
                return 1, FALSCH.format(was="unlock")
            o["offen"] = True
            return 0, ""
        if befehl == "metadata change-passphrase":
            schutz = args[3].split(":", 1)[1]
            o = [o for o in self.ordner.values() if o["schutz"] == schutz][0]
            if zeilen[0] != o["pw"]:
                return 1, FALSCH.format(was="metadata change-passphrase")
            o["pw"] = zeilen[1]
            return 0, ""
        if befehl == "metadata destroy":
            self.metadaten.discard(args[3].split(":", 1)[1])
            return 0, ""
        if befehl == "lock":
            assert args[3:] == ["--quiet"] and eingabe == b"", args          # kein Passwort, nichts auf stdin
            o = self.ordner[args[2]]
            o["offen"] = self.nach_lock.pop(0) if self.nach_lock else False
            if o["offen"] is False:
                return 0, ""
            return 1, TEILWEISE_LOCK if isinstance(o["offen"], str) else "[ERROR] fscrypt lock: permission denied\n"
        raise AssertionError("unbekannter Aufruf %r" % args)

    def umbenannt(self, alt, neu):
        self.ordner[neu] = self.ordner.pop(alt)


class Basis(unittest.TestCase):
    def setUp(self):
        leise = logging.getLogger("onehumanity_os")
        self.addCleanup(leise.setLevel, leise.level)
        leise.setLevel(logging.CRITICAL)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.basis = os.path.join(self.tmp, "speicher")
        os.mkdir(self.basis, 0o750)
        self.bin = os.path.join(self.tmp, "fscrypt")
        self.konf = os.path.join(self.tmp, "fscrypt.conf")
        for p in (self.bin, self.konf):
            open(p, "w").close()
        self.fs = FalschesFscrypt()
        # fscrypt-Pfad im Aufruf wie im Gerät; verfuegbar() prüft die Dateien im tmp-Ordner
        self.sp = SP.Speicher(self.basis, run=self.lauf, fscrypt=self.bin, konfig=self.konf)
        chown = mock.patch.object(SP.os, "chown")            # root:one geht als Nutzer nicht; der Aufruf zählt
        self.chown = chown.start()
        self.addCleanup(chown.stop)
        umbenennen = os.rename

        def rename(alt, neu):                                # fscrypt kennt den Ordner danach unter neuem Namen
            umbenennen(alt, neu)
            if alt in self.fs.ordner:
                self.fs.umbenannt(alt, neu)
        rn = mock.patch.object(SP.os, "rename", rename)
        rn.start()
        self.addCleanup(rn.stop)

    def lauf(self, args, eingabe):
        return self.fs(["/usr/bin/fscrypt"] + list(args[1:]), eingabe)

    def befehle(self):
        return [a[1] if a[1] != "metadata" else "metadata " + a[2] for a, _ in self.fs.aufrufe]


class Lesen(unittest.TestCase):
    def test_status(self):
        t = STATUS.format(pfad="/x", policy="82ed2353599d398e6c8ba6e26de38dad", offen="No", n=1, s="",
                          zeilen='72461b83bda023a2  No      custom protector "onehumanity-os"')
        self.assertEqual(SP.status_lesen(t), {"offen": False, "zu": True, "policy": "82ed2353599d398e6c8ba6e26de38dad",
                                              "schutz": ["72461b83bda023a2"]})
        offen = SP.status_lesen(t.replace("Unlocked: No", "Unlocked: Yes"))
        self.assertTrue(offen["offen"])
        self.assertFalse(offen["zu"])

    def test_teilweise_und_unbekannt_gelten_als_zu(self):
        # So steht es in der Test-VM nach "fscrypt lock", wenn der Kernel noch Einträge hält (8.12.). Nicht offen
        # (nichts Neues lässt sich anlegen), aber auch nicht ganz zu: Abmelden (H6) versucht es dann weiter.
        for wert in ("Partially (incompletely locked)", "Unknown"):
            t = STATUS.format(pfad="/var/lib/onehumanity-os/speicher/profil", policy="b" * 32, offen=wert, n=1,
                              s="", zeilen='72461b83bda023a2  No      custom protector "onehumanity-os"')
            self.assertEqual(SP.status_lesen(t), {"offen": False, "zu": False, "policy": "b" * 32,
                                                  "schutz": ["72461b83bda023a2"]}, wert)

    def test_fremder_schutz_zaehlt_nicht(self):
        t = STATUS.format(pfad="/x", policy="a" * 32, offen="Yes", n=1, s="",
                          zeilen='72461b83bda023a2  No      custom protector "probe"')
        self.assertEqual(SP.status_lesen(t)["schutz"], [])

    def test_nicht_verschluesselt_auch_umgebrochen(self):
        self.assertIsNone(SP.status_lesen(NICHT.format(pfad="/var/lib/onehumanity-os/speicher/profil")))
        self.assertIsNone(SP.status_lesen('[ERROR] fscrypt status: file or directory "/x" is not encrypted'))

    def test_unbekannt(self):
        for t in ("", "irgendwas", '"/x" is encrypted with fscrypt.\n\nOptions: …\n'):
            with self.assertRaises(ValueError, msg=t):
                SP.status_lesen(t)

    def test_erste_zeile(self):
        self.assertEqual(SP.erste_zeile(SCHON_OFFEN.format(pfad="/p")), "/p: this file or directory is already unlocked")
        self.assertEqual(SP.erste_zeile(""), "ohne Meldung")
        self.assertEqual(len(SP.erste_zeile("x" * 500)), 200)


class Ablauf(Basis):
    def test_nicht_verfuegbar(self):
        os.unlink(self.konf)
        self.assertEqual(self.sp.stand(), {"verfuegbar": False, "da": False, "offen": False})
        self.assertEqual(self.sp.oeffnen_oder_anlegen("geheim1"), "nicht_verfuegbar")
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.anlegen("geheim1")
        self.assertEqual(e.exception.code, "not_available")
        self.assertFalse(self.sp.passwort_aendern("geheim1", "neu12345"))
        self.assertIsNone(self.sp.entfernen())
        self.assertEqual(self.fs.aufrufe, [])

    def test_anlegen_rechte_und_aufruf(self):
        self.assertEqual(self.sp.stand(), {"verfuegbar": True, "da": False, "offen": False})
        self.assertEqual(self.sp.oeffnen_oder_anlegen("geheim1"), "angelegt")
        pfad = os.path.join(self.basis, "profil")
        self.assertEqual(stat.S_IMODE(os.stat(pfad).st_mode), 0o770)     # fscrypt setzt 0700, danach wieder 0770
        self.chown.assert_called_once_with(pfad, 0, os.stat(self.basis).st_gid)
        args, stdin = self.fs.aufrufe[-1]
        self.assertEqual(args, ["/usr/bin/fscrypt", "encrypt", pfad, "--source=custom_passphrase",
                                "--name=onehumanity-os", "--quiet"])
        self.assertEqual(stdin, b"geheim1\n")
        self.assertEqual(self.sp.stand(), {"verfuegbar": True, "da": True, "offen": True})

    def test_passwort_nie_in_den_argumenten(self):
        self.sp.anlegen("geheim1")
        self.fs.ordner[self.sp.pfad]["offen"] = False
        self.sp.oeffnen("geheim1")
        self.sp.passwort_aendern("geheim1", "neu12345")
        self.sp.entfernen()
        for args, stdin in self.fs.aufrufe:
            self.assertFalse(any("geheim1" in a or "neu12345" in a for a in args), args)
        self.assertIn(b"geheim1\nneu12345\n", [s for _, s in self.fs.aufrufe])

    def test_oeffnen(self):
        self.sp.anlegen("geheim1")
        self.assertFalse(self.sp.oeffnen("geheim1"))                    # schon offen: kein unlock
        self.assertNotIn("unlock", self.befehle())
        self.fs.ordner[self.sp.pfad]["offen"] = False                   # wie nach einem Neustart
        self.assertEqual(self.sp.stand()["offen"], False)
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.oeffnen("falsch12")
        self.assertEqual(e.exception.code, "wrong_key")
        self.assertIn("neues Passwort", e.exception.meldung)
        self.assertEqual(self.sp.oeffnen_oder_anlegen("geheim1"), "geoeffnet")
        self.assertEqual(self.sp.oeffnen_oder_anlegen("geheim1"), "offen")

    def test_teilweise_zu_wird_wieder_geoeffnet(self):
        self.sp.anlegen("geheim1")
        self.fs.ordner[self.sp.pfad]["offen"] = "Partially (incompletely locked)"
        self.assertEqual(self.sp.stand(), {"verfuegbar": True, "da": True, "offen": False})
        self.assertEqual(self.sp.oeffnen_oder_anlegen("geheim1"), "geoeffnet")
        self.assertEqual(self.befehle().count("unlock"), 1)
        self.assertEqual(self.sp.stand()["offen"], True)

    def test_schon_offen_zwischen_status_und_unlock(self):
        self.sp.anlegen("geheim1")
        self.fs.ordner[self.sp.pfad]["offen"] = False
        self.fs.fehler["unlock"] = (1, SCHON_OFFEN.format(pfad=self.sp.pfad))       # umgebrochene Meldung
        self.assertFalse(self.sp.oeffnen("geheim1"))

    def test_anderer_fehler_beim_oeffnen(self):
        self.sp.anlegen("geheim1")
        self.fs.ordner[self.sp.pfad]["offen"] = False
        self.fs.fehler["unlock"] = (1, "[ERROR] fscrypt unlock: keyring: operation not permitted\n")
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.oeffnen("geheim1")
        self.assertEqual(e.exception.code, "failed")
        self.assertIn("keyring: operation not permitted", e.exception.meldung)

    def test_ohne_speicher_nicht_oeffnen(self):
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.oeffnen("geheim1")
        self.assertEqual(e.exception.code, "not_found")

    def test_passwort_aendern(self):
        self.assertFalse(self.sp.passwort_aendern("geheim1", "neu12345"))       # noch kein Speicher
        self.sp.anlegen("geheim1")
        schutz = self.fs.ordner[self.sp.pfad]["schutz"]
        self.assertTrue(self.sp.passwort_aendern("geheim1", "neu12345"))
        args, stdin = self.fs.aufrufe[-1]
        self.assertEqual(args, ["/usr/bin/fscrypt", "metadata", "change-passphrase", "--protector=/:" + schutz,
                                "--quiet"])
        self.assertEqual(stdin, b"geheim1\nneu12345\n")
        self.fs.ordner[self.sp.pfad]["offen"] = False
        with self.assertRaises(SP.SpeicherFehler):
            self.sp.oeffnen("geheim1")
        self.assertTrue(self.sp.oeffnen("neu12345"))
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.passwort_aendern("geheim1", "x1234567")
        self.assertEqual(e.exception.code, "wrong_key")

    def test_zwei_schutze_aendert_nichts(self):
        self.sp.anlegen("geheim1")
        self.fs.weitere_schutze.append("1234567890abcdef")
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.passwort_aendern("geheim1", "neu12345")
        self.assertEqual(e.exception.code, "failed")
        self.assertNotIn("metadata change-passphrase", self.befehle())

    def test_untaugliche_passwoerter_gehen_nie_an_fscrypt(self):
        for pw in ("", "a\nb", "a\rb", "a\0b", None):
            with self.assertRaises(SP.SpeicherFehler, msg=repr(pw)) as e:
                self.sp._befehl(["unlock", "/x"], [pw])
            self.assertEqual(e.exception.code, "bad_password")
        self.assertEqual(self.fs.aufrufe, [])

    def test_entfernen_legt_beiseite_und_vernichtet_schluessel(self):
        self.sp.anlegen("geheim1")
        o = dict(self.fs.ordner[self.sp.pfad])
        name = self.sp.entfernen()
        self.assertEqual(name, "weg-" + o["policy"][:16])
        self.assertFalse(os.path.lexists(self.sp.pfad))
        self.assertTrue(os.path.isdir(os.path.join(self.basis, name)))
        self.assertEqual(self.fs.metadaten, set())
        zerstoert = [a for a, _ in self.fs.aufrufe if a[1:3] == ["metadata", "destroy"]]
        self.assertEqual(sorted(a[3] for a in zerstoert), sorted(["--policy=/:" + o["policy"],
                                                                  "--protector=/:" + o["schutz"]]))
        self.assertTrue(all(a[4:] == ["--force", "--quiet"] for a in zerstoert))
        self.assertEqual(self.sp.stand()["da"], False)
        self.assertIsNone(self.sp.entfernen())                          # nichts mehr da

    def test_neuer_speicher_legt_alten_beiseite(self):
        self.sp.anlegen("geheim1")
        open(os.path.join(self.sp.pfad, "rest"), "w").close()          # Inhalt (in Wahrheit gehört er one)
        self.sp.anlegen("neu12345")
        weg = [n for n in os.listdir(self.basis) if n.startswith("weg-")]
        self.assertEqual(len(weg), 1)
        self.assertEqual(os.listdir(self.sp.pfad), [])
        self.assertEqual(self.fs.ordner[self.sp.pfad]["pw"], "neu12345")
        self.sp.aufraeumen()                                            # voll: bleibt
        self.assertTrue(os.path.isdir(os.path.join(self.basis, weg[0])))
        os.unlink(os.path.join(self.basis, weg[0], "rest"))             # der Daemon hat geleert
        self.sp.aufraeumen()
        self.assertEqual(os.listdir(self.basis), ["profil"])

    def test_gleicher_weg_name_zweimal(self):
        self.sp.anlegen("geheim1")
        p = self.fs.ordner[self.sp.pfad]["policy"]
        os.mkdir(os.path.join(self.basis, "weg-" + p[:16]))
        self.assertEqual(self.sp.entfernen(), "weg-%s-2" % p[:16])

    def test_rest_ohne_verschluesselung_wird_ersetzt(self):
        os.mkdir(self.sp.pfad)                                          # gescheitertes Anlegen: leer
        self.assertEqual(self.sp.oeffnen_oder_anlegen("geheim1"), "angelegt")
        self.assertEqual(self.befehle(), ["status", "status", "encrypt"])

    def test_voller_rest_ohne_verschluesselung_bleibt(self):
        os.mkdir(self.sp.pfad)
        open(os.path.join(self.sp.pfad, "klartext"), "w").close()
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.anlegen("geheim1")
        self.assertEqual(e.exception.code, "failed")
        self.assertTrue(os.path.exists(os.path.join(self.sp.pfad, "klartext")))
        self.assertNotIn("encrypt", self.befehle())

    def test_kein_ordner_sondern_link(self):
        os.symlink(self.tmp, self.sp.pfad)
        with self.assertRaises(SP.SpeicherFehler):
            self.sp.stand()
        with self.assertRaises(SP.SpeicherFehler):
            self.sp.anlegen("geheim1")
        self.assertEqual(self.fs.aufrufe, [])

    def test_encrypt_scheitert(self):
        self.fs.fehler["encrypt"] = (1, "[ERROR] fscrypt encrypt: some error\n")
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.anlegen("geheim1")
        self.assertIn("some error", e.exception.meldung)
        self.assertFalse(os.path.lexists(self.sp.pfad))                 # kein halber Ordner bleibt

    def test_status_unverstaendlich(self):
        os.mkdir(self.sp.pfad)
        self.fs.fehler["status"] = (0, "etwas ganz anderes\n")
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.stand()
        self.assertIn("etwas ganz anderes", e.exception.meldung)
        # ohne Unlocked-Zeile: der Grund steht vorn, die Ausgabe wird nicht so früh abgeschnitten
        t = STATUS.format(pfad="/var/lib/onehumanity-os/speicher/profil", policy="c" * 32, offen="Yes", n=1, s="",
                          zeilen="").replace("Unlocked: Yes", "Entsperrt: ?")
        self.fs.fehler["status"] = (0, t)
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.stand()
        self.assertTrue(e.exception.meldung.startswith("fscrypt status (Policy oder Unlocked fehlt): "))
        self.assertIn("Entsperrt: ?", e.exception.meldung)

    def test_fscrypt_nicht_ausfuehrbar(self):
        def kaputt(args, eingabe):
            raise subprocess.TimeoutExpired(args, 60)
        sp = SP.Speicher(self.basis, run=kaputt, fscrypt=self.bin, konfig=self.konf)
        os.mkdir(sp.pfad)
        with self.assertRaises(SP.SpeicherFehler) as e:
            sp.stand()
        self.assertEqual(e.exception.code, "failed")


class Schliessen(Basis):
    """Abmelden (H6): fscrypt lock; bleibt er teilweise zu, Kernel-Cache leeren und noch einmal."""
    TEILWEISE = "Partially (incompletely locked)"

    def setUp(self):
        Basis.setUp(self)
        self.geleert = 0
        self.nach_cache = False          # Zustand nach dem Leeren (False: ganz zu; None: ändert nichts)
        self.sp.cache_leeren = self.cache
        self.sp.schlafen = lambda s: None

    def cache(self):
        self.geleert += 1
        o = self.fs.ordner.get(self.sp.pfad)
        if o is not None and self.nach_cache is not None:
            o["offen"] = self.nach_cache

    def test_ohne_speicher_nichts(self):
        self.assertIsNone(self.sp.schliessen())
        os.unlink(self.konf)
        self.assertIsNone(self.sp.schliessen())
        self.assertNotIn("lock", self.befehle())

    def test_offen_wird_zu(self):
        self.sp.anlegen("geheim1")
        self.assertEqual(self.sp.schliessen(), "zu")
        self.assertEqual([a for a, _ in self.fs.aufrufe if a[1] == "lock"],
                         [["/usr/bin/fscrypt", "lock", self.sp.pfad, "--quiet"]])
        self.assertEqual(self.geleert, 0)                     # ganz zu: kein Cache leeren
        self.assertEqual(self.sp.stand(), {"verfuegbar": True, "da": True, "offen": False})
        self.assertEqual(self.sp.schliessen(), "zu")          # schon zu: kein zweites lock
        self.assertEqual(self.befehle().count("lock"), 1)
        self.assertEqual(self.sp.oeffnen_oder_anlegen("geheim1"), "geoeffnet")     # das Passwort öffnet ihn wieder

    def test_teilweise_kernel_cache_leeren(self):
        # Befund 8.12.: Nach dem Ende der Sitzung blieb er teilweise zu, obwohl nichts mehr offen war; drop_caches half.
        self.sp.anlegen("geheim1")
        self.fs.nach_lock = [self.TEILWEISE]
        self.assertEqual(self.sp.schliessen(), "zu")
        self.assertEqual(self.geleert, 1)
        self.assertEqual(self.befehle().count("lock"), 1)

    def test_teilweise_nach_dem_cache_noch_ein_lock(self):
        self.sp.anlegen("geheim1")
        self.fs.nach_lock = [self.TEILWEISE, False]
        self.nach_cache = None
        self.assertEqual(self.sp.schliessen(), "zu")
        self.assertEqual((self.geleert, self.befehle().count("lock")), (1, 2))

    def test_bleibt_teilweise(self):
        # Eine Datei ist noch offen: Das bleibt so, bis sie zu ist; das Passwort öffnet ihn danach wieder ganz.
        self.sp.anlegen("geheim1")
        self.fs.nach_lock = [self.TEILWEISE, self.TEILWEISE]
        self.nach_cache = None
        self.assertEqual(self.sp.schliessen(), "teilweise")
        self.assertEqual((self.geleert, self.befehle().count("lock")), (1, 2))
        self.assertFalse(self.sp.stand()["offen"])
        self.assertEqual(self.sp.oeffnen_oder_anlegen("geheim1"), "geoeffnet")

    def test_teilweise_vom_letzten_mal(self):
        self.sp.anlegen("geheim1")
        self.fs.ordner[self.sp.pfad]["offen"] = self.TEILWEISE
        self.assertEqual(self.sp.schliessen(), "zu")
        self.assertEqual(self.befehle().count("lock"), 1)

    def test_lock_scheitert_ganz(self):
        self.sp.anlegen("geheim1")
        self.fs.nach_lock = [True]
        with self.assertRaises(SP.SpeicherFehler) as e:
            self.sp.schliessen()
        self.assertEqual(e.exception.code, "failed")
        self.assertIn("permission denied", e.exception.meldung)
        self.assertEqual(self.geleert, 0)

    def test_cache_leeren_scheitert(self):
        self.sp.anlegen("geheim1")
        self.fs.nach_lock = [self.TEILWEISE, self.TEILWEISE]

        def verboten():
            raise PermissionError(13, "Permission denied")
        self.sp.cache_leeren = verboten
        self.assertEqual(self.sp.schliessen(), "teilweise")

    def test_cache_leeren_schreibt_2(self):
        p = os.path.join(self.tmp, "drop_caches")
        open(p, "w").close()
        with mock.patch.object(SP.os, "sync") as sync:
            SP._cache_leeren(p)
        sync.assert_called_once_with()
        with open(p) as f:
            self.assertEqual(f.read(), "2\n")                 # nur Verzeichnis-Einträge und Inodes
        self.assertEqual(SP.DROP_CACHES, "/proc/sys/vm/drop_caches")


class Ausfuehren(unittest.TestCase):
    def test_argumentliste_stdin_und_umgebung(self):
        with mock.patch.object(SP.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, b"ok", None)
            self.assertEqual(SP._ausfuehren(["/usr/bin/fscrypt", "status", "/x"], b"pw\n"), (0, "ok"))
        args, kw = run.call_args
        self.assertEqual(args[0], ["/usr/bin/fscrypt", "status", "/x"])
        self.assertEqual(kw["input"], b"pw\n")
        self.assertNotIn("shell", kw)
        self.assertEqual(kw["env"]["LANG"], "C")
        self.assertEqual(kw["timeout"], SP.ZEIT)

    def test_signal_statt_ohne_meldung(self):
        # In der VM (8.12.) beendete der OOM-Killer fscrypt beim Passwortwechsel: Code -9, keine Ausgabe.
        with mock.patch.object(SP.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], -9, b"", None)
            self.assertEqual(SP._ausfuehren(["/usr/bin/fscrypt", "unlock", "/x"], b"pw\n"),
                             (-9, "fscrypt durch Signal 9 beendet"))



WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def lesen(*pfad):
    with open(os.path.join(WURZEL, *pfad), encoding="utf-8") as f:
        return f.read()


class Einbau(unittest.TestCase):
    """Wie der Speicher ins Gerät kommt: install.sh, cloud-init, die Units der Dienste."""

    def test_install(self):
        sh = lesen("vm", "install.sh")
        teil = sh.split("# --- Verschlüsselter Speicher für Anmeldungen", 1)[1].split("# --- Werbeblocker", 1)[0]
        self.assertIn("apt-get install -y -q --no-install-recommends -o DPkg::Lock::Timeout=300 fscrypt", teil)
        self.assertIn('tune2fs -O encrypt "$WURZEL"', teil)
        self.assertIn("fscrypt setup --quiet </dev/null", teil)
        self.assertIn('install -d -o root -g one -m 0750 "$SP"', teil)
        self.assertIn("none bind,noexec,nosuid,nodev 0 0", teil)            # nie ausführbar
        self.assertIn("SP=" + SP.BASIS, teil)
        self.assertNotIn("curl", teil)
        # ein Fehler bricht nicht mittendrin ab (Dienste kommen trotzdem), aber install.sh endet mit Fehler
        self.assertIn('[ -z "$SPEICHER_FEHLER" ] || { echo "install.sh: Speicher für Anmeldungen: $SPEICHER_FEHLER"',
                      sh.split("# --- Werbeblocker", 1)[1])

    def test_cloud_init(self):
        self.assertRegex(lesen("vm", "cloud-init", "user-data.in"), r"\n  - fscrypt\n")

    def test_einstellungs_dienst(self):
        u = lesen("systemd", "onehumanity-os-einstellungen.service")
        self.assertIn("ReadWritePaths=-/.fscrypt -" + SP.BASIS + "\n", u)
        self.assertIn("\nCapabilityBoundingSet=CAP_CHOWN\n", u)              # keine neue Fähigkeit
        self.assertIn("\nProtectHome=yes\n", u)
        mem = int(re.search(r"^MemoryMax=(\d+)M$", u, re.M).group(1))
        self.assertGreaterEqual(mem, 384)                   # Passwort ändern: zweimal Argon2id, Spitze 262 MiB
        self.assertIn("\nOOMPolicy=continue\n", u)          # fscrypt beendet: Fehler melden, Dienst läuft weiter

    def test_sitzung(self):
        for unit in ("onehumanity-os-session.service", "onehumanity-os-headless.service"):
            u = lesen("systemd", unit)
            self.assertIn("\nReadWritePaths=-" + SP.BASIS + "\n", u, unit)
            noexec = re.search(r"^NoExecPaths=(.*)$", u, re.M).group(1).split()
            self.assertIn("-" + SP.BASIS, noexec, unit)

    def test_paket_dokumentiert(self):
        self.assertIn("| `fscrypt` 0.3.5-1+b5 | H3 |", lesen("docs", "packages.md"))


if __name__ == "__main__":
    unittest.main()
