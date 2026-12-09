"""Account-Manager H3: Anmeldungen der Web-Kacheln je Website im verschlüsselten Speicher (webprofil.py) und wie eine
Kachel sie bekommt (tiles.WebviewProcess: XDG_DATA_HOME und --cookie-jar). Ohne echtes cog und ohne fscrypt: Ob der
Speicher offen ist, sagt hier eine Funktion (im Daemon: der Stand des Einstellungs-Dienstes über die Sperre)."""
import io
import logging
import os
import shutil
import stat
import tempfile
import threading
import time
import unittest
from unittest import mock

from onehumanity_os import tiles
from onehumanity_os import webprofil as WP
from onehumanity_os.webcache import WebCache, ordner_name


class Basis(unittest.TestCase):
    def setUp(self):
        leise = logging.getLogger("onehumanity_os")
        self.addCleanup(leise.setLevel, leise.level)
        leise.setLevel(logging.CRITICAL)
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.speicher = os.path.join(self.tmp, "speicher", "profil")
        os.makedirs(self.speicher, 0o770)
        self.offen = True
        self.wp = WP.WebProfil(self.speicher, offen=lambda: self.offen)


class Besitzer:
    """Prozess, der einen Ordner hält: endet gerade (Kachel geschlossen) oder lebt."""

    def __init__(self, endet=True):
        self._endet = endet

    def endet(self):
        return self._endet


class Belegen(Basis):
    def test_ordner_je_website(self):
        p = self.wp.belegen(object(), "https://example.org/a")
        self.assertEqual(p, os.path.join(self.speicher, "web", ordner_name("https://example.org/")))
        self.assertTrue(os.path.isdir(os.path.join(p, "daten")))
        for d in (os.path.join(self.speicher, "web"), p, os.path.join(p, "daten")):
            self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o700, d)
        self.assertEqual(WP.umgebung(p), (os.path.join(p, "daten"),
                                          "--cookie-jar=sqlite:" + os.path.join(p, "cookies.sqlite")))
        self.assertNotIn("example", p)                                  # kein Klartext-Host im Pfad

    def test_zu_heisst_tmpfs(self):
        self.offen = False
        self.assertIsNone(self.wp.belegen(object(), "https://example.org/"))
        self.assertFalse(os.path.exists(os.path.join(self.speicher, "web")))

    def test_stand_unbekannt_heisst_tmpfs(self):
        def kaputt():
            raise RuntimeError("Dienst weg")
        wp = WP.WebProfil(self.speicher, offen=kaputt)
        self.assertIsNone(wp.belegen(object(), "https://example.org/"))

    def test_nur_eine_kachel_je_website(self):
        a, b = object(), object()
        self.assertIsNotNone(self.wp.belegen(a, "https://example.org/"))
        self.assertIsNone(self.wp.belegen(b, "https://example.org/anders"))        # zweite: frisch, nicht angemeldet
        self.assertIsNotNone(self.wp.belegen(b, "https://example.com/"))
        self.assertEqual(self.wp.in_benutzung(), 2)
        self.wp.freigeben(a)
        self.assertIsNotNone(self.wp.belegen(object(), "https://example.org/"))
        self.wp.freigeben(object())                                     # fremder Besitzer: nichts passiert
        self.assertEqual(self.wp.in_benutzung(), 2)

    def test_wartet_auf_die_endende_kachel(self):
        # Kachel zu und gleich wieder auf (in der VM 317 ms danach, test_h3): Die alte gibt den Ordner erst frei, wenn
        # ihr cog beendet ist. Die neue wartet darauf und bleibt angemeldet.
        alt = Besitzer()
        p = self.wp.belegen(alt, "https://example.org/")
        t = threading.Timer(0.1, self.wp.freigeben, (alt,))
        t.start()
        self.addCleanup(t.join)
        self.assertEqual(self.wp.belegen(object(), "https://example.org/konto"), p)
        self.assertEqual(self.wp.in_benutzung(), 1)

    def test_lebende_kachel_wartet_nicht(self):
        self.wp.belegen(Besitzer(endet=False), "https://example.org/")
        vorher = time.monotonic()
        self.assertIsNone(self.wp.belegen(object(), "https://example.org/"))
        self.assertLess(time.monotonic() - vorher, 0.5)

    def test_hoechstens_die_frist(self):
        self.wp.frist = 0.1
        self.wp.belegen(Besitzer(), "https://example.org/")
        vorher = time.monotonic()
        self.assertIsNone(self.wp.belegen(object(), "https://example.org/"))
        self.assertGreaterEqual(time.monotonic() - vorher, 0.09)

    def test_ohne_host_nichts(self):
        self.assertIsNone(self.wp.belegen(object(), "about:blank"))
        self.assertIsNone(self.wp.belegen(object(), "http://[::1"))

    def test_speicher_nicht_nutzbar(self):
        # Wie ENOKEY (zwischen Stand und Anlegen geschlossen): Anlegen scheitert, die Kachel startet ohne.
        datei = os.path.join(self.tmp, "datei")
        open(datei, "w").close()
        wp = WP.WebProfil(os.path.join(datei, "profil"), offen=lambda: True)
        self.assertIsNone(wp.belegen(object(), "https://example.org/"))
        self.assertEqual(wp.in_benutzung(), 0)


class WegLeeren(Basis):
    def test_leert_nur_weg_ordner_und_folgt_keinem_link(self):
        basis = os.path.dirname(self.speicher)
        weg = os.path.join(basis, "weg-0123456789abcdef")
        os.makedirs(os.path.join(weg, "web", "x", "daten"))
        open(os.path.join(weg, "web", "x", "cookies.sqlite"), "w").close()
        draussen = os.path.join(self.tmp, "draussen")
        os.makedirs(draussen)
        open(os.path.join(draussen, "bleibt"), "w").close()
        os.symlink(draussen, os.path.join(weg, "link"))                # Link im weg-Ordner: nur der Link geht
        os.symlink(draussen, os.path.join(basis, "weg-link"))           # weg-Ordner als Link: unberührt
        open(os.path.join(self.speicher, "bleibt"), "w").close()        # der offene Speicher: unberührt
        self.assertEqual(WP.weg_leeren(basis), 1)
        self.assertEqual(os.listdir(weg), [])
        self.assertTrue(os.path.exists(os.path.join(draussen, "bleibt")))
        self.assertTrue(os.path.exists(os.path.join(self.speicher, "bleibt")))

    def test_ohne_ordner(self):
        self.assertEqual(WP.weg_leeren(os.path.join(self.tmp, "fehlt")), 0)


class Kachel(Basis):
    """Was cog bekommt: mit offenem Speicher XDG_DATA_HOME und --cookie-jar im Ordner der Website, sonst tmpfs."""

    def starten(self, key, url, **kw):
        gestartet = {}

        class Popen:
            def __init__(self, args, env, **kw):
                gestartet.update(args=args, env=env)
                self.pid, self.returncode = 4243, 0
                self.stderr = io.BytesIO(b"")

            def wait(self, timeout=None):
                return 0
        profil = os.path.join(self.tmp, "profiles", key)
        p = tiles.WebviewProcess(key, url, profil, {}, **kw)
        with mock.patch.object(tiles.subprocess, "Popen", Popen):
            p.start()
        self.assertTrue(p.warten(1))
        for _ in range(200):                      # _reap gibt frei und löscht das Profil im eigenen Thread
            if not os.path.exists(profil):
                break
            time.sleep(0.01)
        return p, gestartet["args"], gestartet["env"], profil

    def test_offen(self):
        p, args, env, profil = self.starten("tile-t1", "https://example.org/", webprofil=self.wp)
        ordner = os.path.join(self.speicher, "web", ordner_name("https://example.org/"))
        self.assertEqual(env["XDG_DATA_HOME"], os.path.join(ordner, "daten"))
        self.assertEqual(args, tiles.WEBVIEW + tiles.medien_argumente() + ["--cookie-jar=sqlite:" + os.path.join(ordner, "cookies.sqlite"),
                                                "https://example.org/"])
        self.assertTrue(env["XDG_CONFIG_HOME"].startswith(profil))      # alles andere bleibt auf tmpfs
        self.assertIsNone(p.profil_dir)
        self.assertEqual(self.wp.in_benutzung(), 0)                     # nach dem Ende wieder frei

    def test_zu(self):
        self.offen = False
        p, args, env, profil = self.starten("tile-t1", "https://example.org/", webprofil=self.wp)
        self.assertEqual(env["XDG_DATA_HOME"], os.path.join(profil, "data"))
        self.assertFalse([a for a in args if a.startswith("--cookie-jar")])

    def test_zweite_kachel_frisch(self):
        besetzt = object()
        self.wp.belegen(besetzt, "https://example.org/")
        p, args, env, profil = self.starten("tile-t2", "https://example.org/x", webprofil=self.wp)
        self.assertEqual(env["XDG_DATA_HOME"], os.path.join(profil, "data"))
        self.assertFalse([a for a in args if a.startswith("--cookie-jar")])
        self.assertEqual(self.wp.in_benutzung(), 1)

    def test_mit_cache(self):
        wc = WebCache(os.path.join(self.tmp, "cache", "web"))
        p, args, env, profil = self.starten("tile-t1", "https://example.org/", webprofil=self.wp, cache=wc)
        self.assertTrue(env["XDG_CACHE_HOME"].startswith(os.path.join(self.tmp, "cache", "web")))
        self.assertTrue(env["XDG_DATA_HOME"].startswith(self.speicher))
        self.assertEqual((p.cache_dir, p.profil_dir, self.wp.in_benutzung()), (None, None, 0))

    def test_endet(self):
        p = tiles.WebviewProcess("tile-t1", "https://example.org/", os.path.join(self.tmp, "p"), {})
        self.assertFalse(p.endet())                                     # noch nicht gestartet
        p.proc = mock.Mock(returncode=None)
        self.assertFalse(p.endet())                                     # läuft
        p.proc.returncode = -9
        self.assertTrue(p.endet())                                      # von selbst zu Ende, _reap räumt auf
        p.proc.returncode, p.stopping = None, True
        self.assertTrue(p.endet())                                      # wird geschlossen (stop)

    def test_neue_kachel_bekommt_den_ordner_der_endenden(self):
        cog_ende = threading.Event()
        umgebungen = []

        class Popen:
            def __init__(self, args, env, **kw):
                umgebungen.append(env)
                self.pid, self.returncode = 4244, None
                self.stderr = io.BytesIO(b"")

            def wait(self, timeout=None):
                cog_ende.wait(5)
                self.returncode = 0
                return 0
        ordner = os.path.join(self.speicher, "web", ordner_name("https://example.org/"))
        p1 = tiles.WebviewProcess("tile-t1", "https://example.org/", os.path.join(self.tmp, "p1"), {},
                                  webprofil=self.wp)
        p2 = tiles.WebviewProcess("tile-t2", "https://example.org/konto", os.path.join(self.tmp, "p2"), {},
                                  webprofil=self.wp)
        with mock.patch.object(tiles.subprocess, "Popen", Popen):
            p1.start()
            self.assertFalse(p1.endet())
            self.assertTrue(p1.haelt_ordner_fuer("https://EXAMPLE.org/anders"))
            self.assertFalse(p1.haelt_ordner_fuer("https://example.com/"))
            self.assertFalse(p2.haelt_ordner_fuer("https://example.org/"))     # noch nicht gestartet
            p1.stopping = True             # wie stop() (das schickte Signale an die Schein-PID)
            t = threading.Timer(0.1, cog_ende.set)
            t.start()
            self.addCleanup(t.join)
            p2.start()
        self.assertEqual(umgebungen[1]["XDG_DATA_HOME"], os.path.join(ordner, "daten"))
        self.assertTrue(p1.warten(2) and p2.warten(2))
        self.assertEqual(self.wp.in_benutzung(), 0)

    def test_startfehler_gibt_frei(self):
        def kaputt(*a, **kw):
            raise OSError("cog fehlt")
        p = tiles.WebviewProcess("tile-t1", "https://example.org/", os.path.join(self.tmp, "p"), {},
                                 webprofil=self.wp)
        with mock.patch.object(tiles.subprocess, "Popen", kaputt):
            with self.assertRaises(OSError):
                p.start()
        self.assertEqual(self.wp.in_benutzung(), 0)


class AlleVerwerfen(Basis):
    """H6 „Alle Anmeldungen entfernen“: freie Ordner gleich weg, belegte, sobald ihre Kachel sie freigibt."""

    def anlegen(self, url, besitzer=None):
        besitzer = besitzer if besitzer is not None else object()
        p = self.wp.belegen(besitzer, url)
        with open(os.path.join(p, "cookies.sqlite"), "w") as f:
            f.write("sitzung=geheim")
        os.makedirs(os.path.join(p, "daten", "storage"))
        return besitzer, p

    def web(self):
        return sorted(os.listdir(os.path.join(self.speicher, "web")))

    def test_freie_ordner_gleich(self):
        b1, p1 = self.anlegen("https://example.org/")
        b2, _ = self.anlegen("https://example.com/")
        self.wp.freigeben(b1)
        self.wp.freigeben(b2)
        self.assertEqual(self.wp.anzahl(), 2)
        self.assertEqual(self.wp.alle_verwerfen(), 2)
        self.assertEqual(self.wp.anzahl(), 0)                           # umbenannt: zählt nicht mehr
        self.assertTrue(self.wp.warten_frei(2))
        self.assertEqual(self.web(), [])
        self.assertEqual(self.wp.belegen(object(), "https://example.org/"), p1)     # danach: leer, nicht angemeldet
        self.assertEqual(os.listdir(p1), ["daten"])
        self.assertEqual(os.listdir(os.path.join(p1, "daten")), [])

    def test_belegte_erst_wenn_die_kachel_ihn_freigibt(self):
        b, p = self.anlegen("https://example.org/")
        self.assertEqual(self.wp.alle_verwerfen(), 1)
        self.assertTrue(os.path.exists(os.path.join(p, "cookies.sqlite")))    # die Kachel läuft noch damit
        self.assertEqual(self.wp.anzahl(), 1)
        self.wp.freigeben(b)
        self.assertTrue(self.wp.warten_frei(2))
        self.assertEqual(self.web(), [])
        self.assertEqual(self.wp.belegen(object(), "https://example.org/"), p)
        self.assertEqual(os.listdir(p), ["daten"])

    def test_neu_gestartete_kachel_wartet_und_bekommt_einen_leeren(self):
        # Wie core.web_neu_starten: Die alte Kachel endet gerade, die neue wartet auf ihren Ordner. Beim Freigeben
        # wird er unter dem Lock umbenannt, bevor die neue ihn anlegt: Sie sieht nie die alten Cookies.
        alt, p = self.anlegen("https://example.org/", Besitzer())
        self.wp.alle_verwerfen()
        t = threading.Timer(0.1, self.wp.freigeben, (alt,))
        t.start()
        self.addCleanup(t.join)
        self.assertEqual(self.wp.belegen(object(), "https://example.org/konto"), p)
        self.assertFalse(os.path.exists(os.path.join(p, "cookies.sqlite")))
        self.assertFalse(self.wp.warten_frei(0))                        # die neue hält ihn
        self.wp._loescher.join(2)
        self.assertEqual(self.web(), [os.path.basename(p)])             # der alte ist gelöscht

    def test_nur_einmal_verworfen(self):
        # Die neue Kachel bekommt den leeren Ordner; gibt sie ihn frei, bleibt er (er ist nicht mehr markiert).
        b, p = self.anlegen("https://example.org/")
        self.wp.alle_verwerfen()
        self.wp.freigeben(b)
        neu = object()
        self.assertEqual(self.wp.belegen(neu, "https://example.org/"), p)
        open(os.path.join(p, "cookies.sqlite"), "w").close()            # neu angemeldet
        self.wp.freigeben(neu)
        self.assertTrue(self.wp.warten_frei(2))
        self.assertTrue(os.path.exists(os.path.join(p, "cookies.sqlite")))

    def test_ordner_schon_weg(self):
        b, p = self.anlegen("https://example.org/")
        self.wp.alle_verwerfen()
        shutil.rmtree(p)
        self.wp.freigeben(b)                                            # Umbenennen scheitert: nur ein Eintrag im Log
        self.assertTrue(self.wp.warten_frei(2))
        self.assertEqual(self.wp.in_benutzung(), 0)

    def test_speicher_zu(self):
        b, p = self.anlegen("https://example.org/")
        self.wp.freigeben(b)
        self.offen = False
        self.assertIsNone(self.wp.anzahl())
        self.assertEqual(self.wp.alle_verwerfen(), 0)
        self.assertTrue(os.path.exists(os.path.join(p, "cookies.sqlite")))

    def test_stand_unbekannt(self):
        def kaputt():
            raise RuntimeError("Dienst weg")
        wp = WP.WebProfil(self.speicher, offen=kaputt)
        self.assertIsNone(wp.anzahl())
        self.assertEqual(wp.alle_verwerfen(), 0)

    def test_ohne_websites(self):
        self.assertEqual(self.wp.anzahl(), 0)                           # web/ gibt es noch nicht
        self.assertEqual(self.wp.alle_verwerfen(), 0)
        self.assertTrue(self.wp.warten_frei(2))

    def test_anzahl_zaehlt_nur_ordner_von_websites(self):
        web = os.path.join(self.speicher, "web")
        os.makedirs(os.path.join(web, "a" * 32))
        os.makedirs(os.path.join(web, ".weg-" + "b" * 32 + "-1"))
        open(os.path.join(web, "datei"), "w").close()
        os.symlink(self.tmp, os.path.join(web, "link"))
        self.assertEqual(self.wp.anzahl(), 1)
        self.assertEqual(self.wp.alle_verwerfen(), 1)
        self.assertTrue(self.wp.warten_frei(2))
        self.assertEqual(sorted(os.listdir(web)), ["datei", "link"])    # nur Ordner von Websites, und Reste
        self.assertTrue(os.path.isdir(self.tmp))


class ResteLoeschen(Basis):
    def test_nur_umbenannte_und_folgt_keinem_link(self):
        web = os.path.join(self.speicher, "web")
        rest = os.path.join(web, ".weg-" + "a" * 32 + "-1")
        os.makedirs(os.path.join(rest, "daten"))
        open(os.path.join(rest, "cookies.sqlite"), "w").close()
        draussen = os.path.join(self.tmp, "draussen")
        os.makedirs(draussen)
        open(os.path.join(draussen, "bleibt"), "w").close()
        os.symlink(draussen, os.path.join(rest, "link"))               # Link darin: nur der Link geht
        os.symlink(draussen, os.path.join(web, ".weg-link"))            # umbenannt als Link: nur der Link geht
        open(os.path.join(web, ".weg-datei"), "w").close()
        os.makedirs(os.path.join(web, "b" * 32))                        # Ordner einer Website: bleibt
        self.assertEqual(self.wp.reste_loeschen(), 1)
        self.assertEqual(os.listdir(web), ["b" * 32])
        self.assertEqual(os.listdir(draussen), ["bleibt"])

    def test_ohne_ordner(self):
        self.assertEqual(self.wp.reste_loeschen(), 0)


class WartenFrei(Basis):
    """Abmelden schließt den Speicher erst, wenn keine Kachel mehr einen Ordner darin hält und nichts mehr gelöscht
    wird (sonst wäre er nur teilweise zu)."""

    def test_nichts_belegt(self):
        self.assertTrue(self.wp.warten_frei(0))

    def test_wartet_bis_alle_frei(self):
        a, b = object(), object()
        self.wp.belegen(a, "https://example.org/")
        self.wp.belegen(b, "https://example.com/")
        for i, x in enumerate((a, b)):
            t = threading.Timer(0.05 * (i + 1), self.wp.freigeben, (x,))
            t.start()
            self.addCleanup(t.join)
        self.assertTrue(self.wp.warten_frei(2))
        self.assertEqual(self.wp.in_benutzung(), 0)

    def test_hoechstens_die_frist(self):
        self.wp.belegen(object(), "https://example.org/")
        vorher = time.monotonic()
        self.assertFalse(self.wp.warten_frei(0.1))
        self.assertGreaterEqual(time.monotonic() - vorher, 0.09)

    def test_wartet_auf_den_loescher(self):
        weiter = threading.Event()
        echt = self.wp.reste_loeschen

        def langsam():
            weiter.wait(5)
            return echt()
        self.wp.reste_loeschen = langsam
        b = object()
        p = self.wp.belegen(b, "https://example.org/")
        self.wp.freigeben(b)
        self.wp.alle_verwerfen()
        self.assertFalse(self.wp.warten_frei(0.1))
        weiter.set()
        self.assertTrue(self.wp.warten_frei(2))
        self.assertEqual(os.listdir(os.path.dirname(p)), [])

    def test_nie_zwei_loescher_zugleich(self):
        stand = {"laufend": 0, "hoechstens": 0, "laeufe": 0}
        lock = threading.Lock()

        def zaehlen():
            with lock:
                stand["laufend"] += 1
                stand["laeufe"] += 1
                stand["hoechstens"] = max(stand["hoechstens"], stand["laufend"])
            time.sleep(0.03)
            with lock:
                stand["laufend"] -= 1
        self.wp.reste_loeschen = zaehlen
        for _ in range(3):
            self.wp.loeschen_spaeter()
        self.assertTrue(self.wp.warten_frei(2))
        self.assertEqual((stand["laeufe"], stand["hoechstens"]), (3, 1))

    def test_fehler_beim_loeschen(self):
        def kaputt():
            raise OSError("EIO")
        self.wp.reste_loeschen = kaputt
        self.wp.loeschen_spaeter()
        self.assertTrue(self.wp.warten_frei(2))


if __name__ == "__main__":
    unittest.main()
