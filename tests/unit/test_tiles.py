import io
import logging
import os
import shutil
import signal
import sys
import tempfile
import time
import unittest
from unittest import mock

from onehumanity_os import tiles
from onehumanity_os.tiles import meldet_nicht_gezeigte, parse_bleibt_line, parse_load_line, redact

# Echte Zeilen aus der VM (cog 0.18.4), Token gekürzt.
REAL = [
    ("Cog-Core-Message: 18:58:02.203: <http://127.0.0.1:8099/A.html> Loading...\n", "http://127.0.0.1:8099/A.html"),
    ("Cog-Core-Message: 18:58:01.895: <http://127.0.0.1:7777/> Loaded successfully.\n", "http://127.0.0.1:7777/"),
    ("Cog-Core-Message: 18:58:02.202: <http://127.0.0.1:8099/A.html> Load started.\n", None),
]


class ParseTest(unittest.TestCase):
    def test_echte_zeilen(self):
        for line, want in REAL:
            self.assertEqual(parse_load_line(line), want, line)

    def test_fremde_zeilen(self):
        for line in ("CONSOLE LOG <https://x/> Loading...", "xCog-Core-Message: <https://x/> Loading...",
                     "Cog-Core-Message: <https://x/> Loading... extra", "", "Cog-Core-Message: <> Loading..."):
            self.assertIsNone(parse_load_line(line), line)

    def test_zu_lang(self):
        self.assertIsNone(parse_load_line("Cog-Core-Message: <https://x/%s> Loading..." % ("a" * 9000)))

    def test_token_maskiert(self):
        raw = b"<http://127.0.0.1:7777/#token=BGSH_-9x&output=HEADLESS-1> Loading...\n"
        self.assertEqual(redact(raw), b"<http://127.0.0.1:7777/#token=***&output=HEADLESS-1> Loading...\n")


# Echte Zeile aus der VM (cog +onehumanity15, 9.12.): Download aus einer Seite heraus, die Seite blieb stehen.
BLEIBT = "Cog-Message: 08:48:37.444: <http://127.0.0.1:8099/download.bin> Seite bleibt (Patch 0015)\n"


class NichtGezeigtTest(unittest.TestCase):
    """Patch 0015: Ziele, die cog nicht gezeigt hat; nur Ansichten werten sie aus (Link aus einer PDF daneben)."""

    def test_echte_zeile(self):
        self.assertEqual(parse_bleibt_line(BLEIBT), "http://127.0.0.1:8099/download.bin")
        self.assertEqual(parse_bleibt_line("Cog-Message: <https://example.org/a?b=1> Seite bleibt (Patch 0015)"),
                         "https://example.org/a?b=1")

    def test_fremde_zeilen(self):
        for line in ("Cog-Message: 08:48:37.444: Ladefehler: eigene Seite ohne Knopf (Patch 0015)",
                     "Cog-Core-Message: <https://x/> Seite bleibt (Patch 0015)",
                     "xCog-Message: <https://x/> Seite bleibt (Patch 0015)",
                     "CONSOLE LOG Cog-Message: <https://x/> Seite bleibt (Patch 0015)",
                     "Cog-Message: <https://x/> Seite bleibt (Patch 0015) extra",
                     "Cog-Message: <https://x/> Seite bleibt",
                     "Cog-Message: <> Seite bleibt (Patch 0015)", "",
                     "Cog-Core-Message: <https://x/> Loading..."):
            self.assertIsNone(parse_bleibt_line(line), line)
        self.assertIsNone(parse_load_line(BLEIBT))

    def test_zu_lang(self):
        self.assertIsNone(parse_bleibt_line("Cog-Message: <https://x/%s> Seite bleibt (Patch 0015)" % ("a" * 9000)))

    def test_nur_ansichten(self):
        for key in ("sys-ansicht-t3", "sys-ansicht-t3-2"):
            self.assertTrue(meldet_nicht_gezeigte(key), key)
        for key in ("tile-t1", "sys-einstellungen-t2", "sys-dateien-t4", "shell-HEADLESS-1", "suche", "sperre",
                    "sys-ansichtx-t1", "ansicht-t1"):
            self.assertFalse(meldet_nicht_gezeigte(key), key)

    def _gemeldet(self, key, zeilen):
        p = tiles.WebviewProcess(key, "https://example.org/", "/nicht-da", {})
        gemeldet = []
        p.on_url = lambda proc, url: gemeldet.append(url)
        p.proc = mock.Mock(stderr=io.BytesIO("".join(zeilen).encode("utf-8")))
        p._read_stderr(io.BytesIO())
        return gemeldet

    def test_leser(self):
        laden = "Cog-Core-Message: 08:48:35.929: <http://127.0.0.1:8099/zum-download.html> Loading...\n"
        self.assertEqual(self._gemeldet("sys-ansicht-t3", [laden, BLEIBT]),
                         ["http://127.0.0.1:8099/zum-download.html", "http://127.0.0.1:8099/download.bin"])
        self.assertEqual(self._gemeldet("tile-t1", [laden, BLEIBT]), ["http://127.0.0.1:8099/zum-download.html"])


class BerechtigungenTest(unittest.TestCase):
    def test_cog_lehnt_jede_berechtigung_ab(self):
        """Kamera, Mikrofon, Standort, Benachrichtigungen: cog lehnt jede Anfrage einer Seite ab (docs/security.md).
        Jede Webview startet mit tiles.WEBVIEW (Kacheln, Apps, Shell, System-Seiten)."""
        self.assertIn("--set-permissions=none", tiles.WEBVIEW)
        self.assertEqual([a for a in tiles.WEBVIEW if a.startswith("--set-permissions")], ["--set-permissions=none"])


# Ersatz für cog: wie WebKit hinterlässt es ein Kind in seiner Prozessgruppe (dort der Netz-Prozess), das nach dem
# Ende des Elternprozesses noch ins Profil schreibt. Aufruf (letztes Argument = "URL"): MODUS:SPUR-ORDNER
#   nachzuegler  Kind schreibt noch 0,4 s ins Profil, endet dann selbst
#   haengt       Kind schreibt 60 s lang (muss beendet werden)
#   zaeh         Kind übergeht SIGTERM, schreibt 0,4 s fertig und meldet das im Spur-Ordner; cog wartet auf SIGTERM
#   schlafen     kein Kind, cog schläft 0,6 s
FAKE_COG = r'''
import os, signal, sys, time
modus, spur = sys.argv[-1].split(":", 1)
profil = os.environ["HOME"]


def schreiben(dauer):
    ende, i = time.monotonic() + dauer, 0
    while time.monotonic() < ende:
        with open(os.path.join(profil, "data", "spur-%d" % (i % 40)), "w") as f:
            f.write("x")
        i += 1
        time.sleep(0.002)


if modus == "schlafen":
    time.sleep(0.6)
    os._exit(0)
pid = os.fork()
if pid == 0:
    if modus == "zaeh":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        with open(os.path.join(spur, "bereit"), "w") as f:
            f.write("1")
    schreiben(60 if modus == "haengt" else 0.4)
    if modus == "zaeh":
        with open(os.path.join(spur, "fertig-geschrieben"), "w") as f:
            f.write("1")
    os._exit(0)
with open(os.path.join(spur, "kind.pid"), "w") as f:
    f.write(str(pid))
if modus == "zaeh":
    while not os.path.exists(os.path.join(spur, "bereit")):
        time.sleep(0.01)
    with open(os.path.join(spur, "cog-bereit"), "w") as f:
        f.write("1")
    time.sleep(60)          # endet erst mit dem SIGTERM aus stop()
os._exit(0)
'''


def lebt(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def warte_bis(fn, timeout=10.0):
    ende = time.monotonic() + timeout
    while not fn():
        if time.monotonic() > ende:
            return False
        time.sleep(0.01)
    return True


class _still:
    """Ersatz für assertNoLogs (erst ab Python 3.10): prüft, dass tiles nichts ab WARNING meldet."""

    def __enter__(self):
        self.h = _Sammler()
        tiles.log.addHandler(self.h)
        return self.h

    def __exit__(self, *exc):
        tiles.log.removeHandler(self.h)
        if exc[0] is None and self.h.records:
            raise AssertionError("unerwartete Meldungen: %s" % [r.getMessage() for r in self.h.records])
        return False


class _Sammler(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.WARNING)
        self.records = []

    def emit(self, record):
        self.records.append(record)


class Aufraeumen(unittest.TestCase):
    """Ende einer Kachel: das Profil erst löschen, wenn die ganze Prozessgruppe von cog weg ist (echte Prozesse)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.spur = os.path.join(self.tmp, "spur")
        os.mkdir(self.spur)
        skript = os.path.join(self.tmp, "fake_cog.py")
        with open(skript, "w") as f:
            f.write(FAKE_COG)
        p = mock.patch.object(tiles, "WEBVIEW", [sys.executable, "-I", skript])
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self._kind_weg)
        self.beim_ende = []

    def _kind_weg(self):
        pid = self._kind_pid()
        if pid and lebt(pid):
            os.kill(pid, signal.SIGKILL)

    def _kind_pid(self):
        try:
            with open(os.path.join(self.spur, "kind.pid")) as f:
                return int(f.read())
        except (OSError, ValueError):
            return None

    def prozess(self, modus, key="tile-t1"):
        def on_exit(p):
            kind = self._kind_pid()
            self.beim_ende.append({"kind_lebt": bool(kind and lebt(kind)), "profil": os.path.exists(p.profile),
                                   "fertig": p.fertig.is_set()})
        return tiles.WebviewProcess(key, "%s:%s" % (modus, self.spur), os.path.join(self.tmp, "profiles", key), {},
                                    on_exit=on_exit)

    def ende_abwarten(self, p):
        self.assertTrue(p.warten(10))
        self.assertTrue(warte_bis(lambda: self.beim_ende))   # on_exit kommt gleich nach "fertig"

    def test_nachzuegler_schreibt_noch_profil_erst_danach_weg(self):
        p = self.prozess("nachzuegler")
        with _still():
            p.start()
            self.ende_abwarten(p)
        kind = self._kind_pid()
        self.assertIsNotNone(kind)
        # Beim Melden des Endes ist auch das Kind weg und das Profil gelöscht (vorher: Profil gleich nach cog
        # gelöscht, während das Kind weiterschrieb – der Ordner blieb dann manchmal stehen)
        self.assertEqual(self.beim_ende, [{"kind_lebt": False, "profil": False, "fertig": True}])
        self.assertFalse(os.path.exists(p.profile))

    def test_laufende_bis_alles_aufgeraeumt(self):
        # Das geordnete Beenden wartet auch auf Webviews, die der Kern schon vergessen hat (tiles.laufende)
        p = self.prozess("nachzuegler")
        with _still():
            p.start()
            self.assertTrue(warte_bis(lambda: p in tiles.laufende()))   # cog läuft oder sein Kind schreibt noch
            self.ende_abwarten(p)
        self.assertNotIn(p, tiles.laufende())

    def test_haengendes_kind_wird_nach_frist_beendet(self):
        p = self.prozess("haengt")
        p.GRUPPE_FREI_S = 0.3
        with self.assertLogs("onehumanity_os.tiles", "WARNING") as logs:
            p.start()
            self.assertTrue(warte_bis(lambda: self._kind_pid()))
            self.assertFalse(p.warten(0.1))               # das Kind schreibt noch: nicht fertig
            self.ende_abwarten(p)
        self.assertEqual(self.beim_ende, [{"kind_lebt": False, "profil": False, "fertig": True}])
        self.assertIn("SIGKILL an die Gruppe", logs.output[0])
        self.assertIn("tile-t1", logs.output[0])

    def test_stop_laesst_kinder_fertig_schreiben(self):
        # SIGTERM an die Gruppe; cog endet, ein Kind übergeht das Signal und schreibt noch fertig. Es bekommt die
        # Frist (vorher: SIGKILL an die Gruppe, sobald cog weg war).
        p = self.prozess("zaeh")
        p.start()
        self.assertTrue(warte_bis(lambda: os.path.exists(os.path.join(self.spur, "cog-bereit"))))
        p.stop()
        self.ende_abwarten(p)
        self.assertTrue(os.path.exists(os.path.join(self.spur, "fertig-geschrieben")))
        self.assertEqual(self.beim_ende, [{"kind_lebt": False, "profil": False, "fertig": True}])

    def test_profil_eines_neueren_prozesses_bleibt(self):
        # Gleicher Schlüssel (z. B. Leiste einer wieder angesteckten Ausgabe): der Nachfolger legt das Profil neu
        # an, solange der alte Prozess noch läuft. Dessen Ende darf das neue Profil nicht löschen.
        alt = self.prozess("schlafen", key="shell-X")
        alt.start()
        self.assertTrue(warte_bis(lambda: alt in tiles.laufende()))   # _reap hat sich das eigene Profil gemerkt
        weg = os.path.join(self.tmp, "beiseite")
        os.rename(alt.profile, weg)                   # Inode bleibt belegt: der neue Ordner hat sicher einen anderen
        os.makedirs(os.path.join(alt.profile, "data"))
        self.assertTrue(alt.warten(10))
        self.assertTrue(os.path.isdir(os.path.join(alt.profile, "data")))

    def test_profil_nicht_loeschbar_steht_im_log(self):
        p = self.prozess("schlafen")
        with mock.patch.object(tiles, "ordner_loeschen", return_value=False):
            with self.assertLogs("onehumanity_os.tiles", "WARNING") as logs:
                p.start()
                self.ende_abwarten(p)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("tile-t1: Profil %s nicht gelöscht" % p.profile, logs.output[0])
        self.assertIn("(in: cache, config, data, run, tmp)", logs.output[0])
        self.assertEqual(self.beim_ende, [{"kind_lebt": False, "profil": True, "fertig": True}])


class OrdnerLoeschen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pfad = os.path.join(self.tmp, "profil")
        os.makedirs(os.path.join(self.pfad, "data"))

    def test_wiederholt_bis_der_schreiber_aufhoert(self):
        echt = shutil.rmtree
        aufrufe = []

        def rmtree(pfad, ignore_errors=False):
            aufrufe.append(pfad)
            echt(pfad, ignore_errors=ignore_errors)
            if len(aufrufe) < 3:                      # ein Prozess legt gerade wieder etwas an
                os.makedirs(os.path.join(pfad, "data"))
        with mock.patch.object(tiles.shutil, "rmtree", rmtree), mock.patch.object(tiles.time, "sleep"):
            self.assertTrue(tiles.ordner_loeschen(self.pfad))
        self.assertEqual(len(aufrufe), 3)
        self.assertFalse(os.path.exists(self.pfad))

    def test_gibt_auf(self):
        with mock.patch.object(tiles.shutil, "rmtree") as rmtree, mock.patch.object(tiles.time, "sleep"):
            self.assertFalse(tiles.ordner_loeschen(self.pfad, versuche=4))
        self.assertEqual(rmtree.call_count, 4)
        self.assertTrue(os.path.isdir(self.pfad))

    def test_fehlt_schon(self):
        self.assertTrue(tiles.ordner_loeschen(os.path.join(self.tmp, "gibt-es-nicht")))


class Ersatzprozess(unittest.TestCase):
    """Ein Ersatz für Popen (Unit-Tests anderer Module) bekommt nie ein Signal an eine Prozessgruppe."""

    def test_keine_signale_an_fremde_gruppen(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)

        class FakePopen:
            pid = os.getpgid(0)            # absichtlich eine echte Gruppe: die eigene

            def __init__(self, *a, **kw):
                self.stderr = io.BytesIO(b"")

            def wait(self, timeout=None):
                return 0
        p = tiles.WebviewProcess("tile-t1", "https://example.org/", os.path.join(tmp, "p"), {})
        with mock.patch.object(tiles.subprocess, "Popen", FakePopen), \
                mock.patch.object(tiles.os, "killpg", side_effect=AssertionError("killpg")) as killpg:
            p.start()
            self.assertTrue(p.warten(5))
        self.assertEqual(killpg.call_count, 0)
        self.assertFalse(os.path.exists(os.path.join(tmp, "p")))


class AbsturzDesSeitenprozesses(unittest.TestCase):
    """9.12. (PLAN.md 3m, Befund 3): Stirbt der WebKit-Prozess einer Seite, endet cog bei den Seiten ohne Kachel
    (der Kern startet sie neu); Kacheln zeigen die Absturz-Seite unseres cog in der Sprache der Oberfläche."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def starten(self, key, url, **kw):
        gestartet = {}

        class Popen:
            def __init__(self, args, env, **_kw):
                gestartet.update(args=args, env=env)
                self.pid, self.returncode = 4242, 0
                self.stderr = io.BytesIO(b"")

            def wait(self, timeout=None):
                return 0
        p = tiles.WebviewProcess(key, url, os.path.join(self.tmp, "profiles", key), {}, **kw)
        with mock.patch.object(tiles.subprocess, "Popen", Popen), \
                mock.patch.object(tiles, "medien_argumente", lambda: list(self.medien)):
            p.start()
        self.assertTrue(p.warten(5))
        return gestartet["args"], gestartet["env"]

    medien = []

    def test_medien_nur_mit_tonausgang(self):
        """PLAN.md 3o: Ohne autoaudiosink (gstreamer1.0-plugins-good) stürzt WebKit bei <video> und <audio> ab."""
        da = os.path.join(self.tmp, "libgstautodetect.so")
        self.assertEqual(tiles.medien_argumente(da), ["--enable-media=false", "--enable-mediasource=false"])
        open(da, "w").close()
        self.assertEqual(tiles.medien_argumente(da), [])
        self.assertEqual(tiles.medien_argumente(os.path.join(self.tmp, "*.so")), [])     # Muster wie im Kern
        self.assertTrue(tiles.GST_TONAUSGANG.endswith("/gstreamer-1.0/libgstautodetect.so"))
        self.assertIsNot(tiles.medien_argumente(os.path.join(self.tmp, "fehlt")), tiles.OHNE_MEDIEN)  # Kopie

    def test_medien_aus_in_jeder_webview(self):
        """Ohne Tonausgang bekommt jede Webview die Argumente, vor der Adresse."""
        self.medien = tiles.OHNE_MEDIEN
        for key in ("tile-t1", "sys-store-t2", "shell-HEADLESS-1", "suche"):
            args, _env = self.starten(key, "https://example.org/")
            self.assertEqual(args[:len(tiles.WEBVIEW) + 2], tiles.WEBVIEW + tiles.OHNE_MEDIEN, key)
            self.assertEqual(args[-1], "https://example.org/", key)

    def test_wer_endet(self):
        for key in ("shell-HEADLESS-1", "shell-HDMI-A-1", "suche", "sperre", "einrichtung", "hinweis"):
            self.assertTrue(tiles.endet_bei_absturz(key), key)
        for key in ("tile-t1", "tile-t3-2", "sys-einstellungen-t4", "sys-ansicht-t2-3", "shell", "suchen",
                    "tile-suche", "sys-sperre"):
            self.assertFalse(tiles.endet_bei_absturz(key), key)

    def test_argumente(self):
        url = "http://127.0.0.1:1/sperre#token=x"
        args, _env = self.starten("sperre", url)
        self.assertEqual(args, tiles.WEBVIEW + ["--webprocess-failure=exit", url])
        args, _env = self.starten("shell-HEADLESS-1", "http://127.0.0.1:1/#token=x")
        self.assertIn("--webprocess-failure=exit", args)
        for key in ("tile-t1", "sys-einstellungen-t2"):
            args, _env = self.starten(key, "https://example.org/")
            self.assertEqual(args, tiles.WEBVIEW + ["https://example.org/"], key)   # Standard: Seite statt Ende

    def test_sprache_nur_bekannte_werte(self):
        for sprache in ("de", "en"):
            _a, env = self.starten("tile-t1", "https://example.org/", sprache=sprache)
            self.assertEqual(env["ONEHUMANITY_COG_SPRACHE"], sprache)
        for falsch in (None, "", "fr", "DE", "de;x", "de\n", 1, ["de"]):
            _a, env = self.starten("tile-t1", "https://example.org/", sprache=falsch)
            self.assertNotIn("ONEHUMANITY_COG_SPRACHE", env, falsch)


if __name__ == "__main__":
    unittest.main()
