"""OS-Pakete (Updater U4): Changelog, signierter Kommentar, Bauen und sicheres Entpacken – mit bösartigen Archiven.

Wie bei den App-Paketen entstehen die Archive im Test (zipfile, und roh_zip für alles, was zipfile nicht schreibt).
Jede Ablehnung prüft den Grund in der Meldung und dass danach nichts unter versionen/ liegt.
"""
import base64
import contextlib
import errno
import importlib.util
import io
import json
import os
import shutil
import stat
import tempfile
import unittest
import zipfile
from unittest import mock

from onehumanity_os import einstellungen_dienst as D
from onehumanity_os import ospaket as O
from tests.unit.test_apppaket import roh_zip, zip_aus

MB = 1024 * 1024
HIER = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HIER, "..", ".."))
_spec = importlib.util.spec_from_file_location("onehumanity_starter_u4", os.path.join(REPO, "starter", "starter.py"))
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

CHANGELOG = {"version": "0.2.0", "punkte": ["Neue Kacheln", "Schnellere Suche"], "details": "Mehr dazu:\nnichts."}


def cl(**aenderung):
    return json.dumps(dict(CHANGELOG, **aenderung)).encode("utf-8")


def paket(version="0.2.0", ohne=(), dazu=(), changelog=None):
    """Ein gültiges OS-Paket als Liste (name, bytes)."""
    liste = [("VERSION", (version + "\n").encode()),
             ("CHANGELOG.json", changelog if changelog is not None else cl(version=version)),
             ("onehumanity_os/__init__.py", b""),
             ("onehumanity_os/__main__.py", b"print('start')\n"),
             ("onehumanity_os/einstellungen_dienst.py", b"# dienst\n"),
             ("onehumanity_os/unter/modul.py", b"X = 1\n"),
             ("shell/index.html", b"<!DOCTYPE html><title>t</title>\n"),
             ("shell/herz.svg", b'<svg xmlns="http://www.w3.org/2000/svg"/>')]
    return [d for d in liste if d[0] not in ohne] + list(dazu)


def roh(liste):
    return [{"name": n.encode("ascii"), "daten": d} for n, d in liste]


class Version(unittest.TestCase):
    def test_gleiche_regeln_wie_starter_und_dienst(self):
        self.assertEqual(O._VERSION.pattern, S._VERSION.pattern)
        self.assertEqual(O._VERSION.pattern, D._VERSION.pattern)
        reihe = ["0.0.9", "0.1.0-0", "0.1.0-alpha", "0.1.0-alpha.1", "0.1.0-alpha.beta", "0.1.0-beta.2",
                 "0.1.0-beta.10", "0.1.0-rc.1", "0.1.0", "0.1.1-test1", "0.1.1", "0.1.10", "0.2.0", "1.0.0"]
        for v in reihe:
            self.assertTrue(O.gueltige_version(v), v)
            self.assertEqual(O.ordnung(v), S.ordnung(v), v)
        self.assertEqual(sorted(reversed(reihe), key=O.ordnung), reihe)
        for v in ("1.2", "1.2.3.4", "01.2.3x", "1.2.3-", "1.2.3-A", "1.2.3\n", " 1.2.3", "1.2.3-a..b", None, 1):
            self.assertFalse(O.gueltige_version(v), v)

    def test_paketname(self):
        self.assertEqual(O.paket_name("0.2.0"), "onehumanity-os-0.2.0.zip")


class Changelog(unittest.TestCase):
    def schlecht(self, daten, teil, version=None):
        with self.assertRaises(O.PaketFehler) as ctx:
            O.lies_changelog(daten, version)
        self.assertIn(teil, str(ctx.exception))

    def test_gut(self):
        self.assertEqual(O.lies_changelog(cl(), "0.2.0"), CHANGELOG)
        ohne = dict(CHANGELOG)
        del ohne["details"]
        self.assertEqual(O.lies_changelog(json.dumps(ohne).encode()), ohne)
        self.assertEqual(O.lies_changelog(cl(details=None)), ohne)          # null zählt als „keine Details“
        drei = O.lies_changelog(cl(punkte=["a", "b", "x" * 120]))
        self.assertEqual(len(drei["punkte"]), 3)

    def test_form(self):
        self.schlecht(b"[]", "erwartet")
        self.schlecht(cl(extra=1), "erwartet")
        self.schlecht(json.dumps({"version": "0.2.0"}).encode(), "erwartet")
        self.schlecht(cl(version="0.2"), "keine gültige Versionsnummer")
        self.schlecht(cl(), "gehört zu Version 0.2.0, nicht zu 0.3.0", version="0.3.0")
        self.schlecht(b'{"version": "0.2.0", "version": "0.3.0", "punkte": ["a"]}', "doppelt")

    def test_punkte_und_details(self):
        self.schlecht(cl(punkte=[]), "1 bis 3 Texte")
        self.schlecht(cl(punkte=["a", "b", "c", "d"]), "1 bis 3 Texte")
        self.schlecht(cl(punkte="a"), "1 bis 3 Texte")
        self.schlecht(cl(punkte=["x" * 121]), "höchstens 120 Zeichen")
        self.schlecht(cl(punkte=["", "b"]), "Text erwartet")
        self.schlecht(cl(punkte=["   "]), "Text erwartet")
        self.schlecht(cl(punkte=[3]), "Text erwartet")
        self.schlecht(cl(punkte=["zwei\nZeilen"]), "Steuer- oder Formatzeichen U+000A")
        self.schlecht(cl(punkte=["Glocke\x07"]), "U+0007")
        self.schlecht(cl(punkte=["rechts‮links"]), "U+202E")               # Bidi-Umkehr
        self.schlecht(cl(punkte=["a b"]), "U+2028")
        self.schlecht(cl(details="x" * 2001), "höchstens 2000 Zeichen")
        self.schlecht(cl(details=["a"]), "Text erwartet")
        self.schlecht(cl(details="a\x1b[31m"), "U+001B")

    def test_kein_json(self):
        self.schlecht(b"\xff\xfe", "kein gültiges JSON")
        self.schlecht(b"{", "kein gültiges JSON")
        self.schlecht(b"[" * 5000 + b"]" * 5000, "zu groß")
        self.schlecht(b"[" * 4000 + b"]" * 4000, "")                            # tief verschachtelt: nie Absturz
        self.schlecht(b" " * (8 * 1024 + 1), "zu groß")


class Kommentar(unittest.TestCase):
    def test_bauen_und_lesen(self):
        k = O.kommentar("0.2.0", "stabil")
        self.assertEqual(k, "version=0.2.0 kanal=stabil")
        self.assertEqual(O.lies_kommentar(k + "\n"), ("0.2.0", "stabil"))      # so gibt minisign -Q ihn aus
        self.assertEqual(O.lies_kommentar("version=1.0.0-rc.1 kanal=vorschau"), ("1.0.0-rc.1", "vorschau"))
        for v, k in (("0.2", "stabil"), ("0.2.0", "beta"), ("0.2.0 kanal=stabil", "stabil")):
            with self.assertRaises(O.PaketFehler):
                O.kommentar(v, k)

    def test_ohne_fuehrende_nullen(self):
        for v in ("01.2.0", "1.02.0", "1.2.00", "1.2.0-01", "1.2.0-rc.01"):
            with self.subTest(v=v):
                self.assertTrue(O.gueltige_version(v))          # der Starter kennt den Namen …
                self.assertFalse(O.strenge_version(v))          # … signiert und gebaut wird er nie
                with self.assertRaises(O.PaketFehler):
                    O.kommentar(v, "stabil")
                with self.assertRaises(O.PaketFehler):
                    O.lies_kommentar("version=%s kanal=stabil\n" % v)
        for v in ("0.0.0", "1.2.0-0", "1.2.0-0a", "1.2.0-rc.0", "10.20.30"):
            self.assertTrue(O.strenge_version(v), v)

    def test_falsche_kommentare(self):
        for text in ("", "\n", "version=0.2.0", "version=0.2.0  kanal=stabil", "version=0.2.0 kanal=beta",
                     "version=0.2 kanal=stabil", "Version=0.2.0 kanal=stabil", "version=0.2.0 kanal=stabil x",
                     "version=0.2.0 kanal=stabil\n\n", "version=0.2.0 kanal=stabil\nversion=9.9.9 kanal=stabil",
                     " version=0.2.0 kanal=stabil", "version=0.2.0\tkanal=stabil", None, b"version=0.2.0 kanal=stabil"):
            with self.subTest(text=text), self.assertRaises(O.PaketFehler):
                O.lies_kommentar(text)


class Basis(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.versionen = os.path.join(self.tmp, "versionen")
        os.mkdir(self.versionen)

    def entpacken(self, daten, version="0.2.0", **kw):
        pfad = os.path.join(self.tmp, "paket.zip")
        with open(pfad, "wb") as f:
            f.write(daten)
        return O.entpacken(pfad, self.versionen, version, **kw)

    def abgelehnt(self, daten, teil, version="0.2.0", vorher=(), **kw):
        with self.assertRaises(O.PaketFehler) as ctx:
            self.entpacken(daten, version, **kw)
        self.assertIn(teil, str(ctx.exception))
        self.assertEqual(sorted(os.listdir(self.versionen)), sorted(vorher), "nach einer Ablehnung bleibt nichts")
        return str(ctx.exception)


class Entpacken(Basis):
    def test_gueltiges_paket(self):
        erg = self.entpacken(zip_aus(paket()))
        ziel = os.path.join(self.versionen, "0.2.0")
        self.assertEqual(erg["pfad"], ziel)
        self.assertEqual((erg["version"], erg["dateien"]), ("0.2.0", 8))
        self.assertEqual(erg["changelog"], CHANGELOG)
        self.assertEqual(os.listdir(self.versionen), ["0.2.0"])
        with open(os.path.join(ziel, "onehumanity_os", "unter", "modul.py"), "rb") as f:
            self.assertEqual(f.read(), b"X = 1\n")
        for wurzel, ordner, dateien in os.walk(ziel):
            self.assertEqual(stat.S_IMODE(os.lstat(wurzel).st_mode), 0o755, wurzel)
            for d in dateien:
                st = os.lstat(os.path.join(wurzel, d))
                self.assertTrue(stat.S_ISREG(st.st_mode))
                self.assertEqual(stat.S_IMODE(st.st_mode), 0o644, d)
        # so prüft der Starter, ob er eine Version benutzen darf (hier: Besitzer = der Test)
        self.assertEqual(S.versionen_auf_platte(self.tmp, uid=os.getuid())[0], {"0.2.0"})

    def test_pruefen_schreibt_nichts(self):
        pfad = os.path.join(self.tmp, "p.zip")
        with open(pfad, "wb") as f:
            f.write(zip_aus(paket()))
        self.assertEqual(O.pruefen(pfad, "0.2.0"), CHANGELOG)
        self.assertEqual(os.listdir(self.versionen), [])

    def test_version_passt_zur_signatur(self):
        self.abgelehnt(zip_aus(paket()), "VERSION: 0.2.0 passt nicht zur signierten Version 0.3.0", version="0.3.0")
        self.abgelehnt(zip_aus(paket(changelog=cl(version="0.1.9"))), "gehört zu Version 0.1.9, nicht zu 0.2.0")
        self.abgelehnt(zip_aus(paket(ohne=["VERSION"], dazu=[("VERSION", b"0.2.0 \xff")])), "passt nicht")
        with self.assertRaises(O.PaketFehler):
            self.entpacken(zip_aus(paket()), version="../0.2.0")

    def test_pflichtdateien(self):
        for name in O.PFLICHT:
            with self.subTest(name=name):
                self.abgelehnt(zip_aus(paket(ohne=[name])), "%s fehlt" % name)

    def test_nur_bekannte_orte(self):
        for name, teil in (("evil.py", "oben nur VERSION"), ("starter/starter.py", "nur onehumanity_os/ und shell/"),
                           ("bin/onectl.py", "nur onehumanity_os/"), ("LIESMICH.txt", "oben nur"),
                           ("onehumanity_os", "oben nur"), (".hidden", "oben nur")):
            with self.subTest(name=name):
                self.abgelehnt(zip_aus(paket(dazu=[(name, b"x")])), teil)
        for ordner in ("bin/", "systemd/"):
            with self.subTest(ordner=ordner):
                self.abgelehnt(zip_aus(paket(dazu=[(ordner, b"")])), "gehört nicht in ein OS-Paket")
        self.abgelehnt(zip_aus(paket(ohne=["VERSION"], dazu=[("VERSION/", b"")])), "gehört nicht in ein OS-Paket")
        # Ordner-Einträge für die erlaubten Ordner sind in Ordnung (zipfile -r schreibt sie)
        self.entpacken(zip_aus([("onehumanity_os/", b""), ("shell/", b"")] + paket()))

    def test_dateitypen(self):
        for name in ("onehumanity_os/x.so", "onehumanity_os/x.sh", "onehumanity_os/x.pyc", "onehumanity_os/x.PY",
                     "onehumanity_os/x.pth", "onehumanity_os/LIESMICH", "onehumanity_os/__pycache__/x.cpython-313.pyc",
                     "shell/x.py", "shell/.htaccess", "shell/bild.exe", "onehumanity_os/.versteckt.py",
                     "shell/x.HTML"):
            with self.subTest(name=name):
                self.abgelehnt(zip_aus(paket(dazu=[(name, b"x")])), "Dateityp")
        erg = self.entpacken(zip_aus(paket(dazu=[("shell/schrift.woff2", b"w"), ("onehumanity_os/daten.json", b"{}"),
                                                 ("shell/bild.png", b"p"), ("shell/modul.mjs", b"m")])))
        self.assertEqual(erg["dateien"], 12)

    def test_rechte_aus_dem_archiv(self):
        setuid = zipfile.ZipInfo("onehumanity_os/werkzeug.py")
        setuid.external_attr = (stat.S_IFREG | 0o4777) << 16
        ordner = zipfile.ZipInfo("shell/offen/")
        ordner.external_attr = (stat.S_IFDIR | 0o777) << 16
        erg = self.entpacken(zip_aus(paket(dazu=[(setuid, b"x = 1"), (ordner, b""), ("shell/offen/a.js", b"y()")])))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(erg["pfad"], "onehumanity_os", "werkzeug.py")).st_mode),
                         0o644)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(erg["pfad"], "shell", "offen")).st_mode), 0o755)

    def test_links_und_sonderdateien(self):
        for art in (stat.S_IFLNK, stat.S_IFIFO, stat.S_IFCHR, stat.S_IFBLK, stat.S_IFSOCK):
            info = zipfile.ZipInfo("onehumanity_os/core.py")
            info.external_attr = (art | 0o777) << 16
            with self.subTest(art=oct(art)):
                self.abgelehnt(zip_aus(paket(ohne=[]) + [(info, b"/etc/shadow")]), "Link oder Sonderdatei")
        info = zipfile.ZipInfo("shell/ordner")
        info.external_attr = (stat.S_IFDIR | 0o755) << 16
        self.abgelehnt(zip_aus(paket(dazu=[(info, b"")])), "Ordner ohne / am Ende")

    def test_boese_namen(self):
        for name, teil in ((b"/etc/cron.d/x.py", "absoluter Pfad"),
                           (b"../x.py", ". oder .."),
                           (b"onehumanity_os/../../x.py", ". oder .."),
                           (b"onehumanity_os\\..\\x.py", "Backslash"),
                           (b"onehumanity_os/./x.py", ". oder .."),
                           (b"onehumanity_os/core.py\x00.txt", "Nullzeichen"),
                           (b"onehumanity_os/\xe2\x80\xae.py", "unzulässige"),
                           (b"onehumanity_os/" + b"/".join([b"d"] * 8) + b".py", "zu tief")):
            with self.subTest(name=name):
                eintrag = {"name": name, "daten": b"x", "flags": 0x800 if b"\xe2" in name else 0}
                self.abgelehnt(roh_zip(roh(paket()) + [eintrag]), teil)

    def test_doppelt_und_datei_gleich_ordner(self):
        self.abgelehnt(zip_aus(paket(dazu=[("shell/index.html", b"anders")])), "doppelt im Paket")
        self.abgelehnt(zip_aus(paket(dazu=[("shell/a.js", b"x"), ("shell/a.js/b.js", b"y")])),
                       "ist zugleich Datei und Ordner")
        self.abgelehnt(zip_aus(paket(dazu=[("onehumanity_os/__init__.py/", b"")])), "doppelt im Paket")

    def test_verschluesselt_und_packverfahren(self):
        for flags in (0x1, 0x41):
            self.abgelehnt(roh_zip(roh(paket()) + [{"name": b"shell/g.js", "daten": b"x", "flags": flags}]),
                           "verschlüsselt")
        for methode in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            with self.subTest(methode=methode):
                try:
                    daten = zip_aus(paket(), methode=methode)
                except RuntimeError:
                    self.skipTest("Python ohne bz2/lzma")
                self.abgelehnt(daten, "Packverfahren nicht unterstützt")

    def test_ueberlappung(self):
        eintraege = roh(paket()) + [{"name": b"shell/a.js", "daten": b"a"}, {"name": b"shell/b.js", "daten": b"a",
                                                                               "kopf_von": 8}]
        self.abgelehnt(roh_zip(eintraege), "Einträge überlappen sich")

    def test_zip_bombe(self):
        bombe = zip_aus(paket(dazu=[("onehumanity_os/leer.txt", b"\0" * (3 * MB))]))
        self.assertLess(len(bombe), 20 * 1024)
        self.abgelehnt(bombe, "entpackt zu groß (höchstens 1 MB)", grenzen=O.Grenzen(entpackt=MB))
        self.abgelehnt(bombe, "zu groß (höchstens 2 MB je Datei)", grenzen=O.Grenzen(datei=2 * MB))
        self.abgelehnt(zip_aus(paket()), "zu viele Dateien (höchstens 7)", grenzen=O.Grenzen(dateien=7))

    def test_kein_zip(self):
        daten = zip_aus(paket())
        for kaputt in (b"", b"hallo" * 100, daten[:-30], daten[: len(daten) // 2]):
            with self.subTest(laenge=len(kaputt)):
                self.abgelehnt(kaputt, "ZIP-Archiv")
        self.abgelehnt(daten, "zu groß (höchstens 100 Byte)", grenzen=O.Grenzen(paket=100))

    def test_version_liegt_schon_vor(self):
        os.makedirs(os.path.join(self.versionen, "0.2.0", "alt"))
        self.abgelehnt(zip_aus(paket()), "Version 0.2.0 liegt schon vor", vorher=["0.2.0"])
        self.assertTrue(os.path.isdir(os.path.join(self.versionen, "0.2.0", "alt")), "die alte bleibt unberührt")

    def test_fehler_mittendrin_hinterlaesst_nichts(self):
        # Die Prüfsumme der letzten Datei stimmt nicht: das merkt zipfile erst beim Lesen, dann sind die
        # anderen Dateien schon geschrieben. Der Zwischenordner .neu-* muss trotzdem weg sein.
        marke = b"MARKE-" * 20
        daten = zip_aus(paket(dazu=[("shell/zz.js", marke)]), methode=zipfile.ZIP_STORED)
        self.assertEqual(daten.count(marke), 1)
        kaputt = daten.replace(marke, marke[:-1] + b"X")
        self.abgelehnt(kaputt, "beschädigtes")

    def test_zwischenordner_wie_beim_starter(self):
        # abgebrochene Entpack-Ordner räumt der Starter beim nächsten Start weg (eingang/ und versionen/)
        self.assertEqual(S.aus_eingang([O.ZWISCHEN + "abc", "0.2.0"], "0.2.0"), ("0.2.0", [O.ZWISCHEN + "abc"]))
        self.assertEqual(S.aufzuraeumen([O.ZWISCHEN + "abc", "0.1.0"], "0.1.0", None), [O.ZWISCHEN + "abc"])

    def test_platte_voll_ist_kein_paketfehler(self):
        self.assertFalse(issubclass(O.SpeichernFehlgeschlagen, (O.PaketFehler, OSError)))
        for wo in ("sync", "rename"):
            with self.subTest(wo=wo), mock.patch.object(O.os, wo, side_effect=OSError(errno.ENOSPC, "Kein Platz")):
                with self.assertRaises(O.SpeichernFehlgeschlagen) as ctx:
                    self.entpacken(zip_aus(paket()))
                self.assertIn("Speichern fehlgeschlagen (Kein Platz)", str(ctx.exception))
                self.assertEqual(os.listdir(self.versionen), [], "nichts bleibt liegen")

    def test_standardgrenzen(self):
        g = O.GRENZEN
        self.assertEqual((g.paket, g.entpackt, g.dateien, g.datei, g.tiefe), (16 * MB, 64 * MB, 2000, 8 * MB, 8))


class Bauen(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def test_version_ohne_fuehrende_nullen(self):
        with self.assertRaises(O.PaketFehler) as ctx:
            O.bauen(self.mini_repo("0.02.0"), os.path.join(self.tmp, "aus"))
        self.assertIn("ohne führende Nullen", str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "aus")))

    def mini_repo(self, version="0.2.0", changelog=None):
        q = tempfile.mkdtemp(dir=self.tmp)
        for name, daten in paket(version, changelog=changelog, ohne=["shell/herz.svg"]):
            pfad = os.path.join(q, name)
            os.makedirs(os.path.dirname(pfad), exist_ok=True)
            with open(pfad, "wb") as f:
                f.write(daten)
        os.makedirs(os.path.join(q, "startbild"))
        with open(os.path.join(q, "startbild", "herz.svg"), "wb") as f:
            f.write(b"<svg/>")
        os.makedirs(os.path.join(q, "onehumanity_os", "__pycache__"))
        with open(os.path.join(q, "onehumanity_os", "__pycache__", "x.cpython-39.pyc"), "wb") as f:
            f.write(b"\0")
        return q

    def test_mini_repo(self):
        pfad, version = O.bauen(self.mini_repo(), os.path.join(self.tmp, "aus"))
        self.assertEqual((os.path.basename(pfad), version), ("onehumanity-os-0.2.0.zip", "0.2.0"))
        with zipfile.ZipFile(pfad) as zf:
            namen = zf.namelist()
            self.assertEqual(zf.read("shell/herz.svg"), b"<svg/>")          # wie install.sh aus startbild/
            self.assertTrue(all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in zf.infolist()))
        self.assertEqual(namen[:2], ["VERSION", "CHANGELOG.json"])
        self.assertNotIn("onehumanity_os/__pycache__/x.cpython-39.pyc", namen)
        self.assertEqual(os.listdir(os.path.dirname(pfad)), ["onehumanity-os-0.2.0.zip"])

    def test_das_repo_selbst(self):
        # make release baut aus diesem Repo; dasselbe Repo ergibt dasselbe Paket
        a, version = O.bauen(REPO, os.path.join(self.tmp, "a"))
        b, _ = O.bauen(REPO, os.path.join(self.tmp, "b"))
        with open(a, "rb") as fa, open(b, "rb") as fb:
            self.assertEqual(fa.read(), fb.read())
        with open(os.path.join(REPO, "VERSION")) as f:
            self.assertEqual(version, f.read().strip())
        versionen = os.path.join(self.tmp, "versionen")
        os.mkdir(versionen)
        erg = O.entpacken(a, versionen, version)
        for name in ("onehumanity_os/__main__.py", "onehumanity_os/ospaket.py", "shell/index.html",
                     "shell/herz.svg", "CHANGELOG.json"):
            self.assertTrue(os.path.isfile(os.path.join(erg["pfad"], name)), name)

    def test_links_und_fremde_typen(self):
        q = self.mini_repo()
        os.symlink("/etc/passwd", os.path.join(q, "shell", "passwd.txt"))
        with self.assertRaises(O.PaketFehler) as ctx:
            O.bauen(q, os.path.join(self.tmp, "aus"))
        self.assertIn("keine normale Datei", str(ctx.exception))
        os.unlink(os.path.join(q, "shell", "passwd.txt"))
        with open(os.path.join(q, "shell", "start.sh"), "w") as f:
            f.write("#!/bin/sh\n")
        with self.assertRaises(O.PaketFehler) as ctx:
            O.bauen(q, os.path.join(self.tmp, "aus"))
        self.assertIn("shell/start.sh: Dateityp", str(ctx.exception))

    def test_changelog_und_version(self):
        q = self.mini_repo(changelog=cl(version="0.1.9"))
        with self.assertRaises(O.PaketFehler) as ctx:
            O.bauen(q, os.path.join(self.tmp, "aus"))
        self.assertIn("gehört zu Version 0.1.9", str(ctx.exception))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "aus")))
        q = self.mini_repo(version="0.2")
        with self.assertRaises(O.PaketFehler):
            O.bauen(q, os.path.join(self.tmp, "aus2"))

    def test_kommandozeile(self):
        aus, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(err):
            self.assertEqual(O.main(["kommentar", "0.2.0", "vorschau"]), 0)
            self.assertEqual(O.main(["kommentar", "0.2.0", "beta"]), 1)
            self.assertEqual(O.main(["bauen", self.mini_repo(), os.path.join(self.tmp, "k")]), 0)
            self.assertEqual(O.main([]), 2)
        zeilen = aus.getvalue().splitlines()
        self.assertEqual(zeilen[0], "version=0.2.0 kanal=vorschau")
        self.assertTrue(zeilen[1].endswith("onehumanity-os-0.2.0.zip"))
        self.assertIn("Kanal: stabil oder vorschau", err.getvalue())


def pub(kopf, schluessel=bytes(range(32))):
    """Öffentliche Schlüsseldatei wie von minisign -G: Kommentar, dann Base64 von Kopf + Schlüssel-ID + Schlüssel.
    minisign 2.0 schreibt "Ed" mit -E (Ed25519), sonst "SL" (SLH-DSA); beide 42 Bytes."""
    return ("untrusted comment: minisign public key 0706050403020100\n"
            + base64.b64encode(kopf + bytes(range(8)) + schluessel).decode() + "\n").encode()


class Schluessel(unittest.TestCase):
    """Öffentlicher Schlüssel, wie ihn das Gerät annimmt (Einstellungs-Dienst) und make release prüft: nur Ed25519,
    weil die Geräte mit minisign 0.12 prüfen."""

    def test_ed25519(self):
        z = O.schluessel_zeile(pub(b"Ed"))
        self.assertEqual((z[:2], len(z)), ("RW", 56))
        self.assertEqual(O.schluessel_zeile(pub(b"Ed").replace(b"\n", b"\r\n")), z)

    def test_abgelehnt(self):
        for name, text in (("SLH-DSA (minisign 2.0 ohne -E)", pub(b"SL")),
                           ("zwei Schlüssel", pub(b"Ed") + pub(b"Ed", bytes(32))),
                           ("zu kurz", pub(b"Ed", bytes(31))),
                           ("nur der Kommentar", pub(b"Ed").splitlines()[0]),
                           ("leer", b""),
                           ("größer als 1 KB", pub(b"Ed") + b"#" * O.MAX_SCHLUESSEL)):
            with self.subTest(name):
                self.assertIsNone(O.schluessel_zeile(text))

    def test_kommandozeile(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        for name, kopf in (("ed.pub", b"Ed"), ("slh.pub", b"SL")):
            with open(os.path.join(tmp, name), "wb") as f:
                f.write(pub(kopf))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(O.main(["schluessel", os.path.join(tmp, "ed.pub")]), 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(O.main(["schluessel", os.path.join(tmp, "slh.pub")]), 1)
            self.assertIn("slh.pub ist kein öffentlicher Ed25519-Schlüssel", err.getvalue())
            self.assertIn("minisign -G -E", err.getvalue())
            self.assertEqual(O.main(["schluessel", os.path.join(tmp, "fehlt.pub")]), 1)
            self.assertEqual(O.main(["schluessel"]), 2)


def lies(*teile):
    with open(os.path.join(REPO, *teile), encoding="utf-8") as f:
        return f.read()


class System(unittest.TestCase):
    """Was U4 außerhalb des Codes braucht: Unit, install.sh, Pakete für die VM, minisign."""

    def test_unit_des_dienstes(self):
        t = lies("systemd", "onehumanity-os-einstellungen.service")
        zeilen = [z for z in t.splitlines() if not z.startswith("#")]
        self.assertIn("EnvironmentFile=-/etc/onehumanity-os/profil", zeilen)        # Profil: test.pub nur in dev
        rw = [p.lstrip("-") for z in zeilen if z.startswith("ReadWritePaths=") for p in z.split("=", 1)[1].split()]
        # Nur eingang/. versionen/ (Code von dort läuft auch als root ohne Sandbox), 'aktuell', Starter, Schlüssel:
        # nur lesbar
        self.assertEqual([p for p in rw if p.startswith("/usr/local/lib/onehumanity-os")],
                         ["/usr/local/lib/onehumanity-os/eingang"])
        self.assertIn("ProtectSystem=strict", zeilen)

    def test_install_und_pakete(self):
        t = lies("vm", "install.sh")
        self.assertIn("install -d -o one -g one -m 0755 /var/lib/onehumanity-os/download", t)
        self.assertIn('install -d -o root -g root -m 0755 "$LIB/schluessel"', t)
        self.assertIn('install -d -o root -g root -m 0755 "$LIB" "$LIB/versionen" "$LIB/eingang"', t)
        self.assertIn('cp "$SRC/CHANGELOG.json" "$NEU/CHANGELOG.json"', t)
        self.assertNotIn("test.pub", t.replace("(test.pub legt nur der VM-Test ab)", ""))
        for datei in (("vm", "deploy.sh"), ("vm", "make-seed.sh")):
            zeile = [z for z in lies(*datei).splitlines() if "onehumanity_os shell bin/onectl" in z][0]
            self.assertIn("CHANGELOG.json", zeile, datei)
        self.assertIn("  - minisign\n", lies("vm", "cloud-init", "user-data.in"))
        self.assertIn("| `minisign` 0.12-1 | U4 |", lies("docs", "packages.md"))
        self.assertTrue(O.lies_changelog(lies("CHANGELOG.json").encode("utf-8"), lies("VERSION").strip()))

    def test_make_release(self):
        t = lies("Makefile")
        # gegengeprüft wird mit dem Schlüssel, dem die Geräte vertrauen
        self.assertIn("@test -f schluessel/onehumanity-os.pub ||", t)
        self.assertIn("minisign -V -H -p schluessel/onehumanity-os.pub -m", t)
        # nur Ed25519 wie auf dem Gerät (minisign 2.0 erzeugt sonst SLH-DSA), die Signatur heißt immer <paket>.minisig
        self.assertIn("\t@python3 -m onehumanity_os.ospaket schluessel schluessel/onehumanity-os.pub\n", t)
        self.assertIn('minisign -S -s "$(SCHLUESSEL)" -m "$$P" -x "$$P.minisig" -t "$$K"', t)
        self.assertIn('minisign -V -H -p schluessel/onehumanity-os.pub -m "$$P" -x "$$P.minisig"', t)
        self.assertIn("minisign -G -E -s $(SCHLUESSEL) -p schluessel/onehumanity-os.pub", t)

    def test_oeffentlicher_schluessel_im_repo(self):
        """Dem vertrauen die Geräte (install.sh legt ihn ab): ein Ed25519-Schlüssel, daneben nie ein geheimer."""
        ordner = os.path.join(REPO, "schluessel")
        with open(os.path.join(ordner, "onehumanity-os.pub"), "rb") as f:
            self.assertIsNotNone(O.schluessel_zeile(f.read()))
        for name in os.listdir(ordner):
            with open(os.path.join(ordner, name), "rb") as f:
                self.assertNotIn(b"secret key", f.read(4096), name)


if __name__ == "__main__":
    unittest.main()
