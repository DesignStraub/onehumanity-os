import os
import shutil
import stat
import tempfile
import threading
import time
import unittest

from onehumanity_os import webcache as W
from onehumanity_os.webcache import WebCache, ordner_name


def warte_bis(f, timeout=5.0):
    ende = time.time() + timeout
    while time.time() < ende:
        if f():
            return True
        time.sleep(0.02)
    return f()


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ordner = os.path.join(self.tmp, "web")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fuellen(self, pfad, n_bytes):
        with open(os.path.join(pfad, "daten"), "wb") as f:
            f.write(b"x" * n_bytes)

    def warte_ruhig(self, wc):
        self.assertTrue(warte_bis(lambda: not wc._laeuft))


class Name(unittest.TestCase):
    def test_gleicher_host_gleicher_ordner(self):
        self.assertEqual(ordner_name("https://example.org/a"), ordner_name("https://EXAMPLE.org:8443/b?c#d"))

    def test_verschiedene_hosts(self):
        self.assertNotEqual(ordner_name("https://a.example.org/"), ordner_name("https://b.example.org/"))
        self.assertNotEqual(ordner_name("http://127.77.0.1:7780/"), ordner_name("http://127.77.0.2:7780/"))

    def test_kein_host(self):
        for url in ("", "about:blank", "http://", "http://[::1/"):
            self.assertIsNone(ordner_name(url), url)

    def test_nur_hex(self):
        n = ordner_name("https://../../etc/")
        self.assertRegex(n, r"^[0-9a-f]{32}$")


class Belegen(Basis):
    def test_ordner_auf_der_platte_nur_fuer_one(self):
        wc = WebCache(self.ordner)
        p = wc.belegen(object(), "https://example.org/")
        self.assertTrue(p.startswith(self.ordner + os.sep))
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(self.ordner).st_mode), 0o700)
        # Die Marke liegt neben dem Cache, nicht im Ordner der Website (den sieht die Sandbox von WebKit)
        self.assertEqual(wc.marken, self.ordner + "-zuletzt")
        marke = os.path.join(wc.marken, os.path.basename(p))
        self.assertTrue(stat.S_ISREG(os.lstat(marke).st_mode))
        self.assertEqual(stat.S_IMODE(os.stat(marke).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(wc.marken).st_mode), 0o700)
        self.assertEqual(os.listdir(p), [])

    def test_zweite_kachel_derselben_website_fluechtig(self):
        wc = WebCache(self.ordner)
        a, b = object(), object()
        self.assertIsNotNone(wc.belegen(a, "https://example.org/"))
        self.assertIsNone(wc.belegen(b, "https://example.org/other"))
        self.assertIsNotNone(wc.belegen(b, "https://example.com/"))

    def test_nach_freigeben_wieder_da_und_inhalt_bleibt(self):
        wc = WebCache(self.ordner)
        a, b = object(), object()
        p = wc.belegen(a, "https://example.org/")
        self.fuellen(p, 1000)
        wc.freigeben(a)
        self.warte_ruhig(wc)
        self.assertEqual(wc.belegen(b, "https://example.org/"), p)
        self.assertTrue(os.path.exists(os.path.join(p, "daten")))

    def test_freigeben_gibt_nur_eigene_frei(self):
        # Gleicher Prozess-Schlüssel, neuer Prozess (Neustart einer Kachel): der alte gibt nur seinen Ordner frei
        wc = WebCache(self.ordner)
        alt, neu = object(), object()
        wc.belegen(alt, "https://a.example/")
        wc.belegen(neu, "https://b.example/")
        wc.freigeben(alt)
        self.assertIsNone(wc.belegen(object(), "https://b.example/"))

    def test_aus_fluechtig(self):
        wc = WebCache(self.ordner, an=False)
        self.assertIsNone(wc.belegen(object(), "https://example.org/"))
        self.assertFalse(os.path.exists(self.ordner))

    def test_ohne_host_fluechtig(self):
        self.assertIsNone(WebCache(self.ordner).belegen(object(), "about:blank"))

    def test_ordner_nicht_anlegbar_fluechtig(self):
        datei = os.path.join(self.tmp, "datei")
        open(datei, "w").close()
        with self.assertLogs("onehumanity_os.webcache", "WARNING"):
            self.assertIsNone(WebCache(os.path.join(datei, "web")).belegen(object(), "https://example.org/"))


class Besitzer:
    """Prozess, der einen Ordner hält: endet gerade (Kachel geschlossen) oder lebt."""

    def __init__(self, endet=True):
        self._endet = endet

    def endet(self):
        return self._endet


class Warten(Basis):
    """Hält eine Kachel, die gerade endet, den Ordner, wartet eine neue derselben Website kurz auf ihn: Ihr _reap gibt
    ihn erst frei, wenn cog beendet ist (Kachel zu und gleich wieder auf, Arbeitsraum laden, aus der Suche ersetzen)."""

    def spaeter(self, f, *args):
        t = threading.Timer(0.1, f, args)
        t.start()
        self.addCleanup(t.join)

    def test_bekommt_den_ordner_der_endenden(self):
        wc = WebCache(self.ordner)
        alt = Besitzer()
        p = wc.belegen(alt, "https://example.org/")
        self.spaeter(wc.freigeben, alt)
        vorher = time.monotonic()
        self.assertEqual(wc.belegen(object(), "https://example.org/x"), p)
        self.assertGreaterEqual(time.monotonic() - vorher, 0.05)
        self.warte_ruhig(wc)

    def test_lebende_wartet_nicht(self):
        wc = WebCache(self.ordner)
        wc.belegen(Besitzer(endet=False), "https://example.org/")
        vorher = time.monotonic()
        self.assertIsNone(wc.belegen(object(), "https://example.org/"))
        self.assertIsNone(wc.belegen(object(), "https://example.org/"))     # unbekannter Besitzer: lebt
        self.assertLess(time.monotonic() - vorher, 0.5)

    def test_hoechstens_die_frist(self):
        wc = WebCache(self.ordner)
        wc.frist = 0.1
        wc.belegen(Besitzer(), "https://example.org/")
        vorher = time.monotonic()
        with self.assertLogs("onehumanity_os.webcache", "WARNING") as protokoll:
            self.assertIsNone(wc.belegen(object(), "https://example.org/"))
        self.assertGreaterEqual(time.monotonic() - vorher, 0.09)
        self.assertIn("noch von einer endenden Kachel belegt", protokoll.output[0])

    def test_inzwischen_abgeschaltet(self):
        wc = WebCache(self.ordner)
        alt = Besitzer()
        wc.belegen(alt, "https://example.org/")

        def aus():
            wc.an = False
            wc.freigeben(alt)
        self.spaeter(aus)
        self.assertIsNone(wc.belegen(object(), "https://example.org/"))
        self.warte_ruhig(wc)


class Grenze(Basis):
    def site(self, wc, host, n_bytes, alter):
        besitzer = object()
        p = wc.belegen(besitzer, "https://%s/" % host)
        self.fuellen(p, n_bytes)
        wc.freigeben(besitzer)
        self.warte_ruhig(wc)
        t = time.time() - alter
        os.utime(os.path.join(wc.marken, os.path.basename(p)), (t, t))
        return p

    def test_aelteste_zuerst(self):
        wc = WebCache(self.ordner, grenze=10 ** 9)
        alt = self.site(wc, "alt.example", 300000, 300)
        mitte = self.site(wc, "mitte.example", 300000, 200)
        neu = self.site(wc, "neu.example", 300000, 100)
        wc.grenze = 700000
        self.assertEqual(wc.aufraeumen(), 1)
        self.assertFalse(os.path.exists(alt))
        self.assertTrue(os.path.exists(mitte) and os.path.exists(neu))
        self.assertEqual(wc.zustand()["websites"], 2)

    def test_benutzte_bleiben(self):
        wc = WebCache(self.ordner, grenze=10 ** 9)
        p = self.site(wc, "alt.example", 300000, 300)
        besitzer = object()
        self.assertEqual(wc.belegen(besitzer, "https://alt.example/"), p)
        wc.grenze = 1
        wc.aufraeumen()
        self.assertTrue(os.path.exists(p))

    def test_nach_dem_schliessen_von_selbst(self):
        wc = WebCache(self.ordner, grenze=200000)
        besitzer = object()
        p = wc.belegen(besitzer, "https://gross.example/")
        self.fuellen(p, 400000)
        wc.freigeben(besitzer)
        self.assertTrue(warte_bis(lambda: not os.path.exists(p)))

    def test_reste_abgebrochenen_loeschens_weg(self):
        os.makedirs(os.path.join(self.ordner, W.WEG + "abc-1", "x"))
        WebCache(self.ordner).aufraeumen()
        self.assertEqual(os.listdir(self.ordner), [])

    def test_fehlender_ordner(self):
        wc = WebCache(self.ordner)
        self.assertEqual(wc.aufraeumen(), 0)
        self.assertEqual(wc.zustand()["bytes"], 0)


class Marken(Basis):
    def test_freigeben_merkt_die_zeit(self):
        wc = WebCache(self.ordner)
        a = object()
        p = wc.belegen(a, "https://example.org/")
        marke = os.path.join(wc.marken, os.path.basename(p))
        os.utime(marke, (1000, 1000))
        wc.freigeben(a)
        self.warte_ruhig(wc)
        self.assertGreater(os.stat(marke).st_mtime, time.time() - 60)

    def test_geloeschte_website_ohne_marke(self):
        wc = WebCache(self.ordner, grenze=10 ** 9)
        a = object()
        p = wc.belegen(a, "https://gross.example/")
        self.fuellen(p, 300000)
        wc.freigeben(a)
        self.warte_ruhig(wc)
        wc.grenze = 1
        self.assertEqual(wc.aufraeumen(), 1)
        self.assertEqual(os.listdir(wc.marken), [])

    def test_leeren_loescht_die_marken(self):
        wc = WebCache(self.ordner)
        frei, offen = object(), object()
        wc.belegen(frei, "https://frei.example/")
        wc.freigeben(frei)
        self.warte_ruhig(wc)
        p_offen = wc.belegen(offen, "https://offen.example/")
        wc.leeren()
        self.assertEqual(os.listdir(wc.marken), [os.path.basename(p_offen)])
        wc.freigeben(offen)
        self.assertTrue(warte_bis(lambda: os.listdir(wc.marken) == []))

    def test_waisen_weg(self):
        wc = WebCache(self.ordner)
        offen = object()
        p = wc.belegen(offen, "https://offen.example/")
        open(os.path.join(wc.marken, "0" * 32), "w").close()
        wc.aufraeumen()
        self.assertEqual(os.listdir(wc.marken), [os.path.basename(p)])

    def test_eigener_ort_der_marken(self):
        marken = os.path.join(self.tmp, "anderswo")
        wc = WebCache(self.ordner, marken=marken)
        p = wc.belegen(object(), "https://example.org/")
        self.assertEqual(os.listdir(marken), [os.path.basename(p)])


class Sandbox(Basis):
    """Den Inhalt eines Website-Ordners bestimmt die Sandbox von WebKit (Befund vom 6.12.): Was dort liegt, darf den
    Daemon weder aufhalten (FIFO) noch dazu bringen, anderswo zu schreiben (Symlink)."""

    def ohne_haenger(self, f, *args):
        t = threading.Thread(target=f, args=args, daemon=True)
        t.start()
        t.join(3)
        return not t.is_alive()

    def setUp(self):
        super().setUp()
        self.draussen = os.path.join(self.tmp, "Dateien")
        os.mkdir(self.draussen)
        self.wc = WebCache(self.ordner)
        self.besitzer = object()
        self.pfad = self.wc.belegen(self.besitzer, "https://boese.example/")
        self.marke = os.path.join(self.wc.marken, os.path.basename(self.pfad))
        self.fifos = []

    def tearDown(self):
        for f in self.fifos:          # ein hängender Schreiber käme so wieder frei
            try:
                os.close(os.open(f, os.O_RDONLY | os.O_NONBLOCK))
            except OSError:
                pass
        super().tearDown()

    def fifo(self, pfad):
        os.mkfifo(pfad)
        self.fifos.append(pfad)

    def nochmal_oeffnen(self):
        self.wc.freigeben(self.besitzer)
        self.warte_ruhig(self.wc)
        self.besitzer = object()
        return self.wc.belegen(self.besitzer, "https://boese.example/")

    def test_alte_marke_als_fifo_im_ordner(self):
        self.fifo(os.path.join(self.pfad, ".zuletzt"))
        self.assertTrue(self.ohne_haenger(self.nochmal_oeffnen))
        self.assertEqual(self.wc._belegt.get(os.path.basename(self.pfad)), self.besitzer)

    def test_alte_marke_als_symlink_im_ordner(self):
        ziel = os.path.join(self.draussen, "angelegt")
        os.symlink(ziel, os.path.join(self.pfad, ".zuletzt"))
        self.assertTrue(self.ohne_haenger(self.nochmal_oeffnen))
        self.assertFalse(os.path.lexists(ziel))
        self.assertEqual(os.listdir(self.draussen), [])

    def test_marke_als_symlink(self):
        # Verteidigung in der Tiefe: auch die eigene Marke wird nie über einen Link geöffnet
        ziel = os.path.join(self.draussen, "angelegt")
        os.unlink(self.marke)
        os.symlink(ziel, self.marke)
        with self.assertLogs("onehumanity_os.webcache", "WARNING"):
            self.assertTrue(self.ohne_haenger(self.wc.freigeben, self.besitzer))
        self.assertFalse(os.path.lexists(ziel))
        self.assertEqual(self.wc._zuletzt(os.path.basename(self.pfad)), 0.0)

    def test_marke_als_fifo(self):
        os.unlink(self.marke)
        self.fifo(self.marke)
        with self.assertLogs("onehumanity_os.webcache", "WARNING"):
            self.assertTrue(self.ohne_haenger(self.wc.freigeben, self.besitzer))
        self.assertEqual(self.wc._zuletzt(os.path.basename(self.pfad)), 0.0)
        self.warte_ruhig(self.wc)
        # belegen: ohne Marke kein dauerhafter Cache, aber auch kein Hänger
        self.assertTrue(self.ohne_haenger(self.wc.belegen, object(), "https://boese.example/"))

    def test_zaehlen_folgt_keinen_links(self):
        self.fuellen(self.draussen, 400000)
        os.symlink(self.draussen, os.path.join(self.pfad, "link"))
        self.fifo(os.path.join(self.pfad, "fifo"))
        self.assertTrue(self.ohne_haenger(self.nochmal_oeffnen))
        self.assertLess(W.belegung(self.pfad), 100000)

    def test_loeschen_folgt_keinen_links(self):
        self.fuellen(self.draussen, 1000)
        os.symlink(self.draussen, os.path.join(self.pfad, "link"))
        self.wc.freigeben(self.besitzer)
        self.warte_ruhig(self.wc)
        self.wc.leeren()
        self.assertTrue(warte_bis(lambda: not os.path.exists(self.pfad)))
        self.assertEqual(os.listdir(self.draussen), ["daten"])


class Leeren(Basis):
    def test_freie_sofort_benutzte_beim_schliessen(self):
        wc = WebCache(self.ordner)
        frei, offen = object(), object()
        p_frei = wc.belegen(frei, "https://frei.example/")
        wc.freigeben(frei)
        self.warte_ruhig(wc)
        p_offen = wc.belegen(offen, "https://offen.example/")
        r = wc.leeren()
        self.assertEqual(r, {"geloescht": 1, "beim_schliessen": 1})
        self.assertFalse(os.path.exists(p_frei))
        self.assertTrue(os.path.exists(p_offen))
        # Bis zum Schließen bekommt keine neue Kachel den Ordner, der gelöscht wird
        self.assertIsNone(wc.belegen(object(), "https://offen.example/"))
        wc.freigeben(offen)
        self.assertTrue(warte_bis(lambda: not os.path.exists(p_offen)))
        self.assertIsNotNone(wc.belegen(object(), "https://offen.example/"))

    def test_abschalten_loescht_und_bleibt_fluechtig(self):
        wc = WebCache(self.ordner)
        offen = object()
        p = wc.belegen(offen, "https://offen.example/")
        wc.schalten(False)
        self.assertIsNone(wc.belegen(object(), "https://neu.example/"))
        wc.freigeben(offen)
        self.assertTrue(warte_bis(lambda: not os.path.exists(p)))
        wc.schalten(True)
        self.assertIsNotNone(wc.belegen(object(), "https://neu.example/"))

    def test_zustand(self):
        wc = WebCache(self.ordner)
        z = wc.zustand()
        self.assertEqual((z["verfuegbar"], z["an"], z["grenze"]), (True, True, W.GRENZE))
        self.assertTrue(warte_bis(lambda: wc.zustand()["bytes"] is not None))


class Prozess(Basis):
    """tiles.WebviewProcess: XDG_CACHE_HOME zeigt auf den Ordner der Website und wird danach frei."""

    def test_umgebung_und_freigabe(self):
        from onehumanity_os import tiles
        wc = WebCache(self.ordner)
        gesehen = {}

        class FakePopen:
            pid = 4711

            def __init__(self, args, env=None, **kw):
                gesehen.update(env)
                self.stderr = open(os.devnull, "rb")

            def wait(self, timeout=None):
                return 0

        alt = tiles.subprocess.Popen
        tiles.subprocess.Popen = FakePopen
        try:
            fertig = []
            p1 = tiles.WebviewProcess("tile-t1", "https://example.org/", os.path.join(self.tmp, "p1"), {},
                                      cache=wc, on_exit=fertig.append)
            p1.start()
            self.assertTrue(warte_bis(lambda: fertig))
            self.assertEqual(gesehen["XDG_CACHE_HOME"], os.path.join(self.ordner, ordner_name("https://example.org/")))
            self.assertIsNone(p1.cache_dir)
            # wieder frei: die nächste Kachel derselben Website bekommt ihn
            self.assertIsNotNone(wc.belegen(object(), "https://example.org/"))
            p2 = tiles.WebviewProcess("tile-t2", "https://example.org/", os.path.join(self.tmp, "p2"), {},
                                      cache=wc, on_exit=fertig.append)
            p2.start()
            self.assertTrue(warte_bis(lambda: len(fertig) == 2))
            self.assertEqual(gesehen["XDG_CACHE_HOME"], os.path.join(self.tmp, "p2", "cache"))
        finally:
            tiles.subprocess.Popen = alt

    def test_ohne_cache_im_profil(self):
        from onehumanity_os import tiles
        gesehen = {}

        class FakePopen:
            pid = 4712

            def __init__(self, args, env=None, **kw):
                gesehen.update(env)
                self.stderr = open(os.devnull, "rb")

            def wait(self, timeout=None):
                return 0

        alt = tiles.subprocess.Popen
        tiles.subprocess.Popen = FakePopen
        try:
            fertig = []
            p = tiles.WebviewProcess("shell-x", "http://127.0.0.1:7777/", os.path.join(self.tmp, "s"), {},
                                     on_exit=fertig.append)
            p.start()
            self.assertTrue(warte_bis(lambda: fertig))
            self.assertEqual(gesehen["XDG_CACHE_HOME"], os.path.join(self.tmp, "s", "cache"))
        finally:
            tiles.subprocess.Popen = alt


if __name__ == "__main__":
    unittest.main()
