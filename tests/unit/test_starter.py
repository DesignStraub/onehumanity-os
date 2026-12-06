"""Updater U3 Teil 1 (PLAN.md 3g): Starter der OS-Versionen – Entscheidungen, Verweis, Aufräumen, Läufe."""
import datetime
import errno
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HIER = os.path.dirname(os.path.abspath(__file__))
DATEI = os.path.join(HIER, "..", "..", "starter", "starter.py")
_spec = importlib.util.spec_from_file_location("onehumanity_starter", DATEI)
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

ZEIT = datetime.datetime(2026, 12, 5, 21, 0, 0, tzinfo=datetime.timezone.utc)
SPAETER = ZEIT + datetime.timedelta(hours=1)


def zustand(**k):
    z = S.leer()
    z.update(k)
    return S.pruefe_zustand(z)


class Version(unittest.TestCase):
    def test_gueltig(self):
        for v in ("0.1.0", "1.2.3", "10.0.12", "1.2.3-dev", "1.2.3-dev.4", "1.2.3-rc1.b2"):
            self.assertTrue(S.gueltige_version(v), v)

    def test_ungueltig(self):
        for v in ("1.2", "1.2.3.4", "v1.2.3", "1.2.3\n", " 1.2.3", "1.2.3-", "1.2.3-RC1", "../1.2.3",
                  "1.2.3/..", "1.2.3-a/b", "", None, 123, "1.2.3-a.b.c.d.e", "1234567.0.0"):
            self.assertFalse(S.gueltige_version(v), repr(v))


    def test_ordnung(self):
        reihe = ["0.9.9", "1.2.3-3", "1.2.3-dev", "1.2.3-dev.2", "1.2.3-dev.10", "1.2.3-rc1", "1.2.3", "1.2.10",
                 "2.0.0"]
        self.assertEqual(sorted(reversed(reihe), key=S.ordnung), reihe)


class Zustand(unittest.TestCase):
    def test_kaputt_wird_leer(self):
        for d in (None, [], "x", 3, {"aktiv": "../x"}):
            self.assertEqual(S.pruefe_zustand(d)["aktiv"], None)

    def test_teile(self):
        z = S.pruefe_zustand({"aktiv": "1.0.0", "vorherige": "0.9.0\n", "probe": {"version": "1.0.0", "starts": True},
                              "abgelehnt": ["0.8.0", "x", 3] + ["0.%d.1" % i for i in range(20)], "fremd": 1})
        self.assertEqual(z["aktiv"], "1.0.0")
        self.assertIsNone(z["vorherige"])
        self.assertIsNone(z["probe"])                     # bool ist kein Zähler
        self.assertEqual(len(z["abgelehnt"]), S.MAX_ABGELEHNT)
        self.assertNotIn("fremd", z)
        self.assertEqual(S.pruefe_zustand({"probe": {"version": "1.0.0", "starts": 1}})["probe"],
                         {"version": "1.0.0", "starts": 1})


class Boot(unittest.TestCase):
    def test_nichts_zu_tun(self):
        z = zustand(aktiv="1.0.0", vorherige="0.9.0")
        neu, ziel, e, _ = S.boot_schritt(z, "1.0.0", {"1.0.0", "0.9.0"}, None, False)
        self.assertEqual((neu, ziel, e), (z, None, []))

    def test_wartende_version(self):
        z = zustand(aktiv="1.0.0", vorherige="0.9.0")
        neu, ziel, e, _ = S.boot_schritt(z, "1.0.0", {"1.0.0", "0.9.0", "1.1.0"}, "1.1.0", False)
        self.assertEqual(ziel, "1.1.0")
        self.assertEqual((neu["aktiv"], neu["vorherige"]), ("1.1.0", "1.0.0"))
        self.assertEqual(neu["probe"], {"version": "1.1.0", "starts": 0})
        self.assertEqual(e, [{"art": "wechsel", "von": "1.0.0", "nach": "1.1.0"}])
        self.assertEqual(z["aktiv"], "1.0.0")            # Eingabe bleibt unverändert

    def test_wartende_fehlt_oder_abgelehnt(self):
        z = zustand(aktiv="1.0.0", abgelehnt=["1.1.0"])
        for vorhanden, wartend in (({"1.0.0"}, "1.2.0"), ({"1.0.0", "1.1.0"}, "1.1.0")):
            neu, ziel, e, m = S.boot_schritt(z, "1.0.0", vorhanden, wartend, False)
            self.assertEqual((neu["aktiv"], ziel, e), ("1.0.0", None, []), wartend)
            self.assertIn("verworfen", m[-1])

    def test_zurueck(self):
        z = zustand(aktiv="1.1.0", vorherige="1.0.0")
        neu, ziel, e, _ = S.boot_schritt(z, "1.1.0", {"1.0.0", "1.1.0"}, None, True)
        self.assertEqual(ziel, "1.0.0")
        self.assertEqual((neu["aktiv"], neu["vorherige"], neu["probe"]), ("1.0.0", None, None))
        self.assertEqual(neu["abgelehnt"], ["1.1.0"])
        self.assertEqual(e, [{"art": "zurueck", "von": "1.1.0", "nach": "1.0.0"}])

    def test_zurueck_hat_vorrang_und_verwirft(self):
        z = zustand(aktiv="1.1.0", vorherige="1.0.0")
        neu, ziel, e, _ = S.boot_schritt(z, "1.1.0", {"1.0.0", "1.1.0", "1.2.0"}, "1.2.0", True)
        self.assertEqual(ziel, "1.0.0")
        self.assertEqual(e[-1], {"art": "verworfen", "version": "1.2.0"})

    def test_zurueck_ohne_vorherige(self):
        z = zustand(aktiv="1.1.0")
        neu, ziel, e, m = S.boot_schritt(z, "1.1.0", {"1.1.0"}, None, True)
        self.assertEqual((ziel, e, neu), (None, [], z))
        self.assertIn("keine vorherige", m[-1])

    def test_von_aussen_gesetzt(self):
        # deploy.sh/install.sh hat 'aktuell' umgesetzt: der Verweis gilt, eine alte Probe endet
        z = zustand(aktiv="1.0.0", vorherige="0.9.0", probe={"version": "1.0.0", "starts": 1})
        neu, ziel, e, m = S.boot_schritt(z, "0.9.0", {"1.0.0", "0.9.0"}, None, False)
        self.assertEqual((neu["aktiv"], neu["vorherige"], neu["probe"], ziel, e), ("0.9.0", None, None, None, []))
        self.assertIn("von außen", m[0])

    def test_ohne_vermerk_nicht_raten(self):
        # 'aktuell' zeigt auf die wartende Version, aber zustand.json hat keinen Vermerk „Wechsel läuft“: Das war nicht
        # der Starter (der speichert vorher). Es gilt nur der Verweis; kein Wechsel, keine Probe, vorherige bleibt.
        z = zustand(aktiv="1.0.0", vorherige="0.9.0")
        neu, ziel, e, m = S.boot_schritt(z, "1.1.0", {"0.9.0", "1.0.0", "1.1.0"}, "1.1.0", False)
        self.assertEqual((neu["aktiv"], neu["vorherige"], neu["probe"], ziel, e), ("1.1.0", "0.9.0", None, None, []))
        self.assertIn("von außen", m[0])

    def test_verweis_kaputt(self):
        z = zustand(aktiv="1.0.0", vorherige="0.9.0")
        neu, ziel, e, m = S.boot_schritt(z, None, {"0.9.0", "2.0.0"}, None, False)
        self.assertEqual((ziel, neu["aktiv"], neu["vorherige"]), ("0.9.0", "0.9.0", None))   # bekannte zuerst
        neu, ziel, e, m = S.boot_schritt(S.leer(), None, {"0.9.0", "1.0.0", "1.0.0-dev"}, None, False)
        self.assertEqual(ziel, "1.0.0")                                                      # sonst die höchste
        neu, ziel, e, m = S.boot_schritt(z, None, set(), "1.1.0", False)
        self.assertIsNone(ziel)
        self.assertIn("keine benutzbare Version", m[0])

    def test_reparatur_behaelt_probe(self):
        # Verweis fehlt, die aktive Version ist noch in Probe: sie bleibt in Probe (entkommt ihr nicht)
        z = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 1})
        neu, ziel, e, m = S.boot_schritt(z, None, {"1.0.0", "1.1.0"}, None, False)
        self.assertEqual((ziel, neu["vorherige"], neu["probe"]), ("1.1.0", "1.0.0", {"version": "1.1.0", "starts": 1}))
        neu, ziel, e, m = S.boot_schritt(z, None, {"1.0.0"}, None, False)            # 1.1.0 fehlt: zurück auf 1.0.0
        self.assertEqual((ziel, neu["aktiv"], neu["vorherige"], neu["probe"]), ("1.0.0", "1.0.0", None, None))

    def test_stabil_beim_boot(self):
        z = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 1})
        neu, ziel, e, _ = S.boot_schritt(z, "1.1.0", {"1.0.0", "1.1.0"}, None, False, "1.1.0")
        self.assertEqual((neu["probe"], ziel), (None, None))

    def test_neue_version_waehrend_probe(self):
        # Die vorherige bleibt die letzte bewährte Version, nicht die unbewiesene aus der Probe
        z = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 1})
        v = {"1.0.0", "1.1.0", "1.2.0"}
        neu, ziel, e, _ = S.boot_schritt(z, "1.1.0", v, "1.2.0", False)
        self.assertEqual((ziel, neu["vorherige"], neu["probe"]), ("1.2.0", "1.0.0", {"version": "1.2.0", "starts": 0}))
        neu, ziel, e, _ = S.boot_schritt(z, "1.1.0", v, "1.2.0", False, "1.1.0")         # 1.1.0 wurde stabil
        self.assertEqual((ziel, neu["vorherige"]), ("1.2.0", "1.1.0"))


class Sitzung(unittest.TestCase):
    def test_zwei_starts_dann_ruecksprung(self):
        z = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 0})
        v = {"1.0.0", "1.1.0"}
        for n in (1, 2):
            z, ziel, e, _ = S.sitzung_schritt(z, "1.1.0", v, None)
            self.assertEqual((z["probe"]["starts"], ziel, e), (n, None, []))
        z, ziel, e, _ = S.sitzung_schritt(z, "1.1.0", v, None)
        self.assertEqual(ziel, "1.0.0")
        self.assertEqual((z["aktiv"], z["vorherige"], z["probe"], z["abgelehnt"]), ("1.0.0", None, None, ["1.1.0"]))
        self.assertEqual(e, [{"art": "ruecksprung", "von": "1.1.0", "nach": "1.0.0", "starts": 2}])

    def test_stabil_beendet_probe(self):
        z = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 2})
        neu, ziel, e, _ = S.sitzung_schritt(z, "1.1.0", {"1.0.0", "1.1.0"}, "1.1.0")
        self.assertEqual((neu["probe"], neu["vorherige"], ziel, e), (None, "1.0.0", None, []))
        # Eine Marke für eine andere Version zählt nicht
        neu, ziel, e, _ = S.sitzung_schritt(z, "1.1.0", {"1.0.0", "1.1.0"}, "1.0.0")
        self.assertEqual(ziel, "1.0.0")

    def test_ohne_probe_nichts(self):
        z = zustand(aktiv="1.0.0")
        self.assertEqual(S.sitzung_schritt(z, "1.0.0", {"1.0.0"}, None)[:3], (z, None, []))

    def test_probe_passt_nicht(self):
        z = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 2})
        neu, ziel, e, _ = S.sitzung_schritt(z, "1.0.0", {"1.0.0", "1.1.0"}, None)
        self.assertEqual((neu["probe"], ziel), (None, None))

    def test_sauber_beendet_zaehlt_nicht(self):
        # Neustart oder Ausschalten nach dem Start (der Daemon meldete „sauber“): Dieser Start zählt nicht
        v = {"1.0.0", "1.1.0"}
        z = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 1})
        for _ in range(3):
            z, ziel, e, m = S.sitzung_schritt(z, "1.1.0", v, None, "1.1.0")
            self.assertEqual((z["probe"]["starts"], ziel, e), (1, None, []))
        self.assertTrue(any("zählt nicht" in x for x in m), m)
        # Auch nach dem zweiten Start: kein Rücksprung, wenn der Start davor sauber endete
        z = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 2})
        neu, ziel, e, _ = S.sitzung_schritt(z, "1.1.0", v, None, "1.1.0")
        self.assertEqual((neu["probe"]["starts"], ziel, e), (2, None, []))
        # Marke einer anderen Version: zählt wie sonst
        self.assertEqual(S.sitzung_schritt(z, "1.1.0", v, None, "1.0.0")[1], "1.0.0")
        # Noch kein gezählter Start (neue Probe): nichts abzuziehen
        z0 = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 0})
        self.assertEqual(S.sitzung_schritt(z0, "1.1.0", v, None, "1.1.0")[0]["probe"]["starts"], 1)
        # „stabil“ beendet die Probe trotzdem
        neu, ziel, e, _ = S.sitzung_schritt(z, "1.1.0", v, "1.1.0", "1.1.0")
        self.assertEqual((neu["probe"], ziel), (None, None))

    def test_ruecksprung_unmoeglich(self):
        z = zustand(aktiv="1.1.0", probe={"version": "1.1.0", "starts": 2})
        neu, ziel, e, _ = S.sitzung_schritt(z, "1.1.0", {"1.1.0"}, None)
        self.assertEqual((neu["probe"], ziel), (None, None))
        self.assertEqual(e, [{"art": "ruecksprung_unmoeglich", "version": "1.1.0"}])


class Abschluss(unittest.TestCase):
    """Vermerk „Wechsel läuft“: Ein Lauf wurde zwischen Speichern der Entscheidung und Abschluss unterbrochen."""
    W = {"von": "1.0.0", "nach": "1.1.0", "lauf": "boot", "zeit": "2026-12-05T21:00:00Z",
         "eintraege": [{"art": "wechsel", "von": "1.0.0", "nach": "1.1.0"}]}

    def test_fertig_nachholen_verwerfen(self):
        v = {"1.0.0", "1.1.0"}
        for ist, vorhanden, extern, was in (
                ("1.1.0", v, None, "fertig"),             # Verweis stand schon: nur Marken und Verlauf fehlen
                ("1.1.0", v, "1.1.0", "fertig"),
                ("1.0.0", v, None, "nachholen"),          # Strom weg vor dem Umsetzen
                (None, v, None, "nachholen"),             # Verweis fehlt
                ("1.0.0", {"1.0.0"}, None, "verwerfen"),  # Ziel fehlt inzwischen
                ("0.9.0", v, None, "verwerfen"),          # jemand anderes hat 'aktuell' gesetzt
                ("1.0.0", v, "1.0.0", "verwerfen")):      # install.sh hat danach die alte Version installiert
            self.assertEqual(S.abschluss_schritt(self.W, ist, vorhanden, extern)[0], was, (ist, extern))
        w = dict(self.W, von=None)                        # Reparatur eines fehlenden Verweises
        self.assertEqual(S.abschluss_schritt(w, None, v)[0], "nachholen")
        self.assertEqual(S.abschluss_schritt(w, "1.0.0", v)[0], "verwerfen")

    def test_vermerk_pruefen(self):
        self.assertEqual(S.pruefe_vermerk(self.W), self.W)
        self.assertIsNone(S.pruefe_vermerk(dict(self.W, von=None))["von"])
        e = lambda **k: dict(self.W, eintraege=[k])  # noqa: E731
        for falsch in (None, [], "x", dict(self.W, nach="../x"), dict(self.W, nach=None), dict(self.W, von="1.0"),
                       dict(self.W, lauf="neu"), dict(self.W, zeit="gestern"), dict(self.W, eintraege={}),
                       dict(self.W, eintraege=[{}] * 5), e(art="unbekannt"), e(art="wechsel", von=1),
                       e(art="ruecksprung", starts=True), e(art="ruecksprung", starts=101),
                       {k: x for k, x in self.W.items() if k != "zeit"}):
            self.assertIsNone(S.pruefe_vermerk(falsch), falsch)
        # Unbekannte Felder eines Eintrags fallen weg, sie kommen nie in den Verlauf
        w = S.pruefe_vermerk(e(art="wechsel", von="1.0.0", nach="1.1.0", fremd="<b>x</b>"))
        self.assertEqual(w["eintraege"], [{"art": "wechsel", "von": "1.0.0", "nach": "1.1.0"}])


class VonHand(unittest.TestCase):
    """Marke 'extern': install.sh hat 'aktuell' von Hand gesetzt."""

    def test_bisher_aktive_wird_vorherige(self):
        z = zustand(aktiv="1.0.0", vorherige="0.9.0")
        neu, m = S.von_hand(z, "1.1.0", "1.1.0")
        self.assertEqual((neu["aktiv"], neu["vorherige"], neu["probe"]), ("1.1.0", "1.0.0", None))
        self.assertIn("von Hand installiert", m[0])
        self.assertEqual(z["aktiv"], "1.0.0")                                     # Eingabe bleibt unverändert
        # Danach stimmt der Verweis mit dem Zustand überein: nichts „von außen“
        self.assertEqual(S.boot_schritt(neu, "1.1.0", {"0.9.0", "1.0.0", "1.1.0"}, None, False), (neu, None, [], []))

    def test_waehrend_probe_bleibt_die_bewaehrte(self):
        z = zustand(aktiv="1.1.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 1})
        neu, _ = S.von_hand(z, "1.2.0", "1.2.0")
        self.assertEqual((neu["aktiv"], neu["vorherige"], neu["probe"]), ("1.2.0", "1.0.0", None))

    def test_gleiche_oder_vorherige_version(self):
        # Dieselbe Version noch einmal (Deploy in dev): neuer Code, eine Probe endet (ihre Starts galten dem alten)
        z = zustand(aktiv="1.0.0", vorherige="0.9.0", probe={"version": "1.0.0", "starts": 1})
        neu, m = S.von_hand(z, "1.0.0", "1.0.0")
        self.assertEqual(neu, dict(z, probe=None))
        self.assertIn("Probe beendet", m[0])
        z = zustand(aktiv="1.0.0", vorherige="0.9.0")
        self.assertEqual(S.von_hand(z, "1.0.0", "1.0.0")[0], z)                   # ohne Probe ändert sich nichts
        neu, _ = S.von_hand(zustand(aktiv="1.0.0", vorherige="0.9.0"), "0.9.0", "0.9.0")
        self.assertEqual((neu["aktiv"], neu["vorherige"]), ("0.9.0", "1.0.0"))
        neu, _ = S.von_hand(S.leer(), "1.0.0", "1.0.0")                            # erste Installation
        self.assertEqual((neu["aktiv"], neu["vorherige"]), ("1.0.0", None))

    def test_marke_passt_nicht(self):
        z = zustand(aktiv="1.0.0", vorherige="0.9.0")
        for ist, extern in (("1.0.0", "1.1.0"), (None, "1.1.0"), ("1.1.0", None)):
            neu, m = S.von_hand(z, ist, extern)
            self.assertEqual(neu, z)
            self.assertIn("passt nicht", m[0])


class Stromausfall(Exception):
    pass


class Aufraeumen(unittest.TestCase):
    def test_nur_bekanntes(self):
        z = zustand(aktiv="1.1.0", vorherige="1.0.0")
        namen = ["0.9.0", "1.0.0", "1.1.0", "0.8.0-dev", ".neu-abc", "README", ".aktuell-x", "1.2"]
        self.assertEqual(S.aufzuraeumen(namen, "1.1.0", "1.0.0"), [".neu-abc", "0.8.0-dev", "0.9.0"])
        self.assertEqual(S.aufzuraeumen(namen, None, "1.0.0"), [])          # ohne aktive Version: nichts


class Eingang(unittest.TestCase):
    """aus_eingang (rein): was beim Gerätestart mit BASIS/eingang geschieht."""

    def test_nur_die_wartende_version(self):
        self.assertEqual(S.aus_eingang([], None), (None, []))
        self.assertEqual(S.aus_eingang(["1.1.0"], "1.1.0"), ("1.1.0", []))
        self.assertEqual(S.aus_eingang(["notiz", "1.1.0", ".neu-ab", "1.0.5"], "1.1.0"),
                         ("1.1.0", [".neu-ab", "1.0.5", "notiz"]))
        self.assertEqual(S.aus_eingang(["1.1.0"], None), (None, ["1.1.0"]))              # ohne Marke: weg
        self.assertEqual(S.aus_eingang(["1.0.5"], "1.1.0"), (None, ["1.0.5"]))           # die wartende fehlt
        self.assertEqual(S.aus_eingang(["..", "1.1.0"], ".."), (None, ["..", "1.1.0"]))  # nur gültige Namen


class Dateien(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.basis = os.path.join(self.tmp, "lib")
        self.ordner = os.path.join(self.tmp, "update")
        os.makedirs(os.path.join(self.basis, "versionen"))
        os.chmod(os.path.join(self.basis, "versionen"), 0o755)
        self.uid = os.getuid()
        self.aufrufe = []

    def version(self, v, modus=0o755):
        p = os.path.join(self.basis, "versionen", v)
        os.makedirs(os.path.join(p, "onehumanity_os"))
        os.chmod(p, modus)
        return p

    def lauf(self, modus, jetzt=ZEIT):
        return S.lauf(modus, self.basis, self.ordner, self.uid, jetzt,
                      systemctl=lambda args: self.aufrufe.append(args) or 0)

    def unterbrochen(self, modus, name, vorher=False):
        """Ein Lauf, bei dem der Strom bei S.<name> ausfällt: direkt nach dem Aufruf (oder schon davor)."""
        echt = getattr(S, name)

        def ausfall(*a, **k):
            if not vorher:
                echt(*a, **k)
            raise Stromausfall(name)
        with mock.patch.object(S, name, ausfall), self.assertRaises(Stromausfall):
            self.lauf(modus)

    def json(self, name):
        with open(os.path.join(self.ordner, name)) as f:
            return json.load(f)

    def schreibe(self, name, text):
        os.makedirs(self.ordner, exist_ok=True)
        with open(os.path.join(self.ordner, name), "w") as f:
            f.write(text)

    def eingang(self, v=None, modus=0o755):
        e = os.path.join(self.basis, "eingang")
        if not os.path.isdir(e):
            os.makedirs(e)
            os.chmod(e, 0o755)
        if v is None:
            return e
        p = os.path.join(e, v)
        os.makedirs(os.path.join(p, "onehumanity_os"))
        os.chmod(p, modus)
        return p

    def inhalt(self, *teile):
        return sorted(os.listdir(os.path.join(self.basis, *teile)))

    def da(self, name):
        return os.path.lexists(os.path.join(self.ordner, name))

    def versionen(self):
        return sorted(os.listdir(os.path.join(self.basis, "versionen")))

    def anfang(self, aktiv, *weitere, **zustand):
        """Versionen anlegen, 'aktuell' auf aktiv setzen, zustand.json schreiben."""
        for v in (aktiv,) + weitere:
            self.version(v)
        S.setze_aktuell(self.basis, aktiv)
        self.schreibe("zustand.json", json.dumps(dict(S.leer(), aktiv=aktiv, **zustand)))

    def test_setze_aktuell(self):
        self.version("1.0.0")
        self.version("1.1.0")
        S.setze_aktuell(self.basis, "1.0.0")
        S.setze_aktuell(self.basis, "1.1.0")
        self.assertEqual(os.readlink(os.path.join(self.basis, "aktuell")), "versionen/1.1.0")
        self.assertEqual(S.ist_version(self.basis), "1.1.0")
        self.assertEqual(sorted(os.listdir(self.basis)), ["aktuell", "versionen"])     # kein Rest
        with self.assertRaises(ValueError):
            S.setze_aktuell(self.basis, "../1.0.0")
        with self.assertRaises(OSError):
            S.setze_aktuell(self.basis, "2.0.0")
        self.assertEqual(S.ist_version(self.basis), "1.1.0")

    def test_ist_version_fremdes_ziel(self):
        for ziel in ("/tmp", "versionen/../x", "versionen/1.0.0/onehumanity_os", "1.0.0"):
            p = os.path.join(self.basis, "aktuell")
            if os.path.lexists(p):
                os.unlink(p)
            os.symlink(ziel, p)
            self.assertIsNone(S.ist_version(self.basis), ziel)

    def test_nur_sichere_ordner(self):
        self.version("1.0.0")
        self.version("1.1.0", 0o775)                                  # für die Gruppe schreibbar
        os.symlink("1.0.0", os.path.join(self.basis, "versionen", "1.2.0"))
        open(os.path.join(self.basis, "versionen", "1.3.0"), "w").close()
        self.version("kaputt")
        gut, namen = S.versionen_auf_platte(self.basis, self.uid)
        self.assertEqual(gut, {"1.0.0"})
        self.assertEqual(len(namen), 5)
        self.assertEqual(S.versionen_auf_platte(self.basis, self.uid + 1)[0], set())   # fremder Besitzer
        os.chmod(os.path.join(self.basis, "versionen"), 0o777)
        self.assertEqual(S.versionen_auf_platte(self.basis, self.uid), (set(), []))    # versionen/ unsicher

    def test_wechsel_probe_ruecksprung(self):
        self.version("1.0.0")
        S.setze_aktuell(self.basis, "1.0.0")
        log = self.lauf("boot")
        self.assertEqual(self.json("zustand.json")["aktiv"], "1.0.0")
        self.assertTrue(any("von außen" in z for z in log), log)
        # Der Einstellungs-Dienst hat 1.1.0 abgelegt; eine alte Stabil-Marke liegt noch da
        self.version("1.1.0")
        self.schreibe("wartend", "1.1.0\n")
        self.schreibe("stabil", "1.1.0\n")
        self.lauf("boot")
        self.assertEqual(S.ist_version(self.basis), "1.1.0")
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "wartend")))
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "stabil")))
        z = self.json("zustand.json")
        self.assertEqual((z["aktiv"], z["vorherige"], z["probe"]), ("1.1.0", "1.0.0", {"version": "1.1.0", "starts": 0}))
        self.assertNotIn("wechsel", z)                                  # Vermerk nur, solange der Wechsel läuft
        self.lauf("sitzung")
        self.lauf("sitzung")
        self.assertEqual(self.aufrufe, [])
        log = self.lauf("sitzung")                                       # dritter Start ohne „stabil“
        self.assertEqual(S.ist_version(self.basis), "1.0.0")
        self.assertEqual(self.aufrufe, [["--no-block", "restart", "onehumanity-os-einstellungen.service"]])
        v = self.json("verlauf.json")
        self.assertEqual([e["art"] for e in v], ["wechsel", "ruecksprung"])
        self.assertEqual((v[1]["von"], v[1]["nach"], v[1]["zeit"], v[1]["quelle"]),
                         ("1.1.0", "1.0.0", "2026-12-05T21:00:00Z", "starter"))
        self.assertTrue(any("nicht stabil" in z for z in log), log)
        # Nächster Gerätestart räumt die gescheiterte Version weg
        self.lauf("boot")
        self.assertEqual(sorted(os.listdir(os.path.join(self.basis, "versionen"))), ["1.0.0"])
        self.assertEqual(self.json("zustand.json")["abgelehnt"], ["1.1.0"])

    def test_stabil_und_zurueck(self):
        self.version("1.0.0")
        S.setze_aktuell(self.basis, "1.0.0")
        self.lauf("boot")
        self.version("1.1.0")
        self.schreibe("wartend", "1.1.0")
        self.lauf("boot")
        self.lauf("sitzung")
        self.schreibe("stabil", "1.1.0")                                 # Regel des sicheren Starts erfüllt
        self.lauf("sitzung")
        self.lauf("sitzung")
        self.assertEqual(S.ist_version(self.basis), "1.1.0")
        self.assertIsNone(self.json("zustand.json")["probe"])
        # „Zur vorherigen Version zurück“ wirkt erst beim nächsten Gerätestart
        self.schreibe("zurueck", "")
        self.lauf("sitzung")
        self.assertEqual(S.ist_version(self.basis), "1.1.0")
        self.lauf("boot")
        self.assertEqual(S.ist_version(self.basis), "1.0.0")
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "zurueck")))
        self.assertEqual([e["art"] for e in self.json("verlauf.json")], ["wechsel", "zurueck"])
        self.assertEqual(os.listdir(os.path.join(self.basis, "versionen")), ["1.0.0"])

    def test_sauberes_ende_zaehlt_nicht(self):
        # Neustarts kurz nach dem Start (vor „stabil“) führen nicht zum Rücksprung, zwei Abstürze schon
        self.anfang("1.0.0", "1.1.0")
        self.schreibe("wartend", "1.1.0")
        self.lauf("boot")
        self.lauf("sitzung")                                             # Start 1
        for _ in range(3):
            self.schreibe("sauber", "1.1.0\n")                          # der Daemon meldet beim Beenden
            self.lauf("boot")
            self.assertTrue(self.da("sauber"))                           # gilt für den nächsten Start der Sitzung
            log = self.lauf("sitzung")
            self.assertFalse(self.da("sauber"))
            self.assertEqual(self.json("zustand.json")["probe"], {"version": "1.1.0", "starts": 1})
        self.assertTrue(any("zählt nicht" in z for z in log), log)
        self.lauf("sitzung")                                             # Absturz: Start 2
        self.lauf("sitzung")                                             # noch ein Absturz: Rücksprung
        self.assertEqual(S.ist_version(self.basis), "1.0.0")
        self.assertEqual(self.json("zustand.json")["abgelehnt"], ["1.1.0"])
        self.assertEqual([e["art"] for e in self.json("verlauf.json")], ["wechsel", "ruecksprung"])

    def test_marke_sauber_nur_einmal(self):
        # Eine Marke gilt nur für den Start davor: Jeder Lauf vor der Sitzung löscht sie, auch ohne Probe oder
        # wenn sie zu einer anderen Version gehört; eine neue Probe beginnt ohne alte Marke.
        self.anfang("1.0.0")
        self.schreibe("sauber", "1.0.0\n")
        self.lauf("sitzung")
        self.assertFalse(self.da("sauber"))
        self.version("1.1.0")
        self.schreibe("sauber", "1.1.0\n")                              # z. B. von einer früheren Probe
        self.schreibe("wartend", "1.1.0")
        self.lauf("boot")
        self.assertFalse(self.da("sauber"))
        self.lauf("sitzung")
        self.schreibe("sauber", "1.0.0\n")                              # falsche Version
        self.lauf("sitzung")
        self.assertFalse(self.da("sauber"))
        self.assertEqual(self.json("zustand.json")["probe"], {"version": "1.1.0", "starts": 2})

    # --- Strom weg mitten im Wechsel (Vermerk „Wechsel läuft“) -------------------------------------------------

    def test_stromausfall_beim_wechsel(self):
        # Strom weg direkt nach dem Umsetzen von 'aktuell'. Die Entscheidung war vorab gespeichert: Der nächste
        # Gerätestart schließt den Wechsel ab (Verlauf mit der Zeit des Wechsels, Marke weg), ohne zu raten.
        self.anfang("1.0.0", "1.1.0")
        self.schreibe("wartend", "1.1.0\n")
        self.unterbrochen("boot", "setze_aktuell")
        self.assertEqual(S.ist_version(self.basis), "1.1.0")
        self.assertEqual(self.json("zustand.json")["wechsel"]["nach"], "1.1.0")
        self.assertTrue(self.da("wartend"))
        self.assertFalse(self.da("verlauf.json"))
        log = self.lauf("boot", SPAETER)
        self.assertEqual(self.json("zustand.json"), {"aktiv": "1.1.0", "vorherige": "1.0.0", "abgelehnt": [],
                                                    "probe": {"version": "1.1.0", "starts": 0}})
        self.assertEqual(self.json("verlauf.json"), [{"art": "wechsel", "von": "1.0.0", "nach": "1.1.0",
                                                     "zeit": "2026-12-05T21:00:00Z", "quelle": "starter"}])
        self.assertFalse(self.da("wartend"))
        self.assertEqual(self.versionen(), ["1.0.0", "1.1.0"])
        self.assertTrue(any("abgeschlossen" in x for x in log) and not any("von außen" in x for x in log), log)

    def test_stromausfall_vor_dem_umsetzen(self):
        # Der Lauf beim Gerätestart bricht nach dem Speichern ab, vor dem Umsetzen (eine Ausnahme; nach einem
        # Stromausfall liefe zuerst wieder der Gerätestart). Der Start der Sitzung holt den Wechsel nach, zählt den
        # ersten Start und startet den Einstellungs-Dienst neu.
        self.anfang("1.0.0", "1.1.0")
        self.schreibe("wartend", "1.1.0\n")
        self.unterbrochen("boot", "setze_aktuell", vorher=True)
        self.assertEqual(S.ist_version(self.basis), "1.0.0")
        log = self.lauf("sitzung", SPAETER)
        self.assertEqual(S.ist_version(self.basis), "1.1.0")
        self.assertEqual(self.json("zustand.json"), {"aktiv": "1.1.0", "vorherige": "1.0.0", "abgelehnt": [],
                                                    "probe": {"version": "1.1.0", "starts": 1}})
        self.assertEqual([e["art"] for e in self.json("verlauf.json")], ["wechsel"])
        self.assertFalse(self.da("wartend"))
        self.assertEqual(self.aufrufe, [["--no-block", "restart", "onehumanity-os-einstellungen.service"]])
        self.assertTrue(any("nachgeholt" in x for x in log), log)

    def test_stromausfall_bei_zurueck(self):
        # „Zurück“ verwirft eine wartende Version. Ohne Vermerk hielt der nächste Start den Verweis für „von außen
        # gesetzt“, konnte 'zurück' nicht mehr ausführen (vorherige weg) und übernahm die wartende Version.
        self.anfang("1.1.0", "1.0.0", "1.2.0", vorherige="1.0.0")
        self.schreibe("zurueck", "")
        self.schreibe("wartend", "1.2.0\n")
        self.unterbrochen("boot", "setze_aktuell")
        log = self.lauf("boot", SPAETER)
        self.assertEqual(S.ist_version(self.basis), "1.0.0")
        self.assertEqual(self.json("zustand.json"), {"aktiv": "1.0.0", "vorherige": None, "probe": None,
                                                    "abgelehnt": ["1.1.0"]})
        zeit = {"zeit": "2026-12-05T21:00:00Z", "quelle": "starter"}
        self.assertEqual(self.json("verlauf.json"), [dict(zeit, art="zurueck", von="1.1.0", nach="1.0.0"),
                                                     dict(zeit, art="verworfen", version="1.2.0")])
        self.assertFalse(self.da("zurueck") or self.da("wartend"))
        self.assertEqual(self.versionen(), ["1.0.0"])
        self.assertFalse(any("von außen" in x for x in log), log)

    def ruecksprung_unterbrochen(self):
        # Dritter Start ohne „stabil“: Rücksprung. Strom weg nach dem Umsetzen, der Dienst wurde nie neu gestartet.
        self.anfang("1.1.0", "1.0.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 2})
        self.unterbrochen("sitzung", "setze_aktuell")
        self.assertEqual((S.ist_version(self.basis), self.aufrufe), ("1.0.0", []))

    def pruefe_ruecksprung(self):
        self.assertEqual(self.json("zustand.json"), {"aktiv": "1.0.0", "vorherige": None, "probe": None,
                                                    "abgelehnt": ["1.1.0"]})
        self.assertEqual(self.json("verlauf.json"), [{"art": "ruecksprung", "von": "1.1.0", "nach": "1.0.0",
                                                     "starts": 2, "zeit": "2026-12-05T21:00:00Z",
                                                     "quelle": "starter"}])

    def test_stromausfall_beim_ruecksprung(self):
        self.ruecksprung_unterbrochen()
        self.lauf("boot", SPAETER)                  # der Dienst startet nach dem Gerätestart ohnehin neu
        self.pruefe_ruecksprung()
        self.assertEqual((self.versionen(), self.aufrufe), (["1.0.0"], []))

    def test_ruecksprung_vor_der_sitzung_abgeschlossen(self):
        # Ohne Neustart des Geräts (der Starter wurde mitten im Lauf beendet): Der nächste Start der Sitzung schließt
        # ab und startet den Einstellungs-Dienst neu, der womöglich noch aus der verlassenen Version läuft.
        self.ruecksprung_unterbrochen()
        self.lauf("sitzung", SPAETER)
        self.pruefe_ruecksprung()
        self.assertEqual(self.aufrufe, [["--no-block", "restart", "onehumanity-os-einstellungen.service"]])

    def test_stromausfall_ruecksprung_unmoeglich(self):
        # Eine Entscheidung ohne Umsetzen, aber mit Verlaufseintrag, hängt ebenso am Vermerk (von = nach). Strom weg
        # vor dem Eintrag: Der nächste Lauf holt ihn mit der Zeit der Entscheidung nach, ohne den Dienst neu zu starten.
        self.anfang("1.1.0", probe={"version": "1.1.0", "starts": 2})
        self.unterbrochen("sitzung", "verlauf_anhaengen", vorher=True)
        z = self.json("zustand.json")
        self.assertEqual((z["probe"], z["wechsel"]["von"], z["wechsel"]["nach"]), (None, "1.1.0", "1.1.0"))
        log = self.lauf("sitzung", SPAETER)
        self.assertEqual(self.json("verlauf.json"), [{"art": "ruecksprung_unmoeglich", "version": "1.1.0",
                                                     "zeit": "2026-12-05T21:00:00Z", "quelle": "starter"}])
        self.assertNotIn("wechsel", self.json("zustand.json"))
        self.assertEqual((S.ist_version(self.basis), self.aufrufe), ("1.1.0", []))
        self.assertTrue(any("Verlaufseintrag für 1.1.0 war unterbrochen – abgeschlossen" in x for x in log), log)

    def test_marke_extern_und_wechsel_im_selben_lauf(self):
        # install.sh hat 1.5.0 eingespielt, danach wartet schon 1.6.0. Der Gerätestart übernimmt 1.5.0 und wechselt
        # auf 1.6.0; Strom weg vor dem Umsetzen. Die Marke ist da schon weg (die Übernahme steht im Zustand): Der
        # nächste Start holt den Wechsel nach, statt ihn wegen der alten Marke zu verwerfen.
        self.anfang("1.0.0", "1.5.0", "1.6.0")
        self.schreibe("extern", "1.5.0\n")
        S.setze_aktuell(self.basis, "1.5.0")
        self.schreibe("wartend", "1.6.0\n")
        self.unterbrochen("boot", "setze_aktuell", vorher=True)
        self.assertFalse(self.da("extern"))
        log = self.lauf("boot", SPAETER)
        self.assertEqual(S.ist_version(self.basis), "1.6.0")
        z = self.json("zustand.json")
        self.assertEqual((z["aktiv"], z["vorherige"], z["probe"]),
                         ("1.6.0", "1.5.0", {"version": "1.6.0", "starts": 0}))
        self.assertEqual(self.json("verlauf.json"), [{"art": "wechsel", "von": "1.5.0", "nach": "1.6.0",
                                                     "zeit": "2026-12-05T21:00:00Z", "quelle": "starter"}])
        self.assertTrue(any("nachgeholt" in x for x in log) and not any("verworfen" in x for x in log), log)
        self.assertEqual(self.versionen(), ["1.5.0", "1.6.0"])

    def test_neu_installiert_waehrend_probe(self):
        # install.sh spielt die Version in Probe noch einmal ein (Deploy in dev): kein Rücksprung wegen der Starts,
        # die dem alten Code galten, und die frische Installation bleibt
        self.anfang("1.1.0", "1.0.0", vorherige="1.0.0", probe={"version": "1.1.0", "starts": 2})
        self.schreibe("extern", "1.1.0\n")
        log = self.lauf("sitzung")
        self.assertEqual(S.ist_version(self.basis), "1.1.0")
        z = self.json("zustand.json")
        self.assertEqual((z["aktiv"], z["vorherige"], z["probe"], z["abgelehnt"]), ("1.1.0", "1.0.0", None, []))
        self.assertFalse(self.da("extern"))
        self.assertTrue(any("Probe beendet" in x for x in log), log)
        self.lauf("boot")
        self.assertEqual(self.versionen(), ["1.0.0", "1.1.0"])

    def test_kein_doppelter_eintrag(self):
        # Strom weg nach dem Eintrag in den Verlauf, aber bevor der Vermerk weg ist
        self.anfang("1.0.0", "1.1.0")
        self.schreibe("wartend", "1.1.0\n")
        self.unterbrochen("boot", "verlauf_anhaengen")
        self.assertIn("wechsel", self.json("zustand.json"))
        self.lauf("boot", SPAETER)
        self.assertNotIn("wechsel", self.json("zustand.json"))
        self.assertEqual([e["art"] for e in self.json("verlauf.json")], ["wechsel"])

    def test_unterbrochener_wechsel_dann_install_sh(self):
        # Strom weg vor dem Umsetzen auf 1.1.0; danach installiert jemand 1.2.0 von Hand. Die Installation gilt, der
        # Wechsel wird verworfen; vorherige ist die Version, die zuletzt lief (1.1.0 war nur in der Probe).
        self.anfang("1.0.0", "1.1.0", "1.2.0")
        self.schreibe("wartend", "1.1.0\n")
        self.unterbrochen("boot", "setze_aktuell", vorher=True)
        os.unlink(os.path.join(self.ordner, "wartend"))                 # so macht es install.sh
        self.schreibe("extern", "1.2.0\n")
        S.setze_aktuell(self.basis, "1.2.0")
        log = self.lauf("boot")
        self.assertEqual(S.ist_version(self.basis), "1.2.0")
        self.assertEqual(self.json("zustand.json"), {"aktiv": "1.2.0", "vorherige": "1.0.0", "probe": None,
                                                    "abgelehnt": []})
        self.assertFalse(self.da("verlauf.json") or self.da("extern"))
        self.assertEqual(self.versionen(), ["1.0.0", "1.2.0"])
        self.assertTrue(any("verworfen" in x for x in log), log)

    def test_kaputter_vermerk(self):
        self.anfang("1.0.0")
        self.schreibe("zustand.json", json.dumps(dict(S.leer(), aktiv="1.0.0", wechsel={"nach": "../x"})))
        log = self.lauf("boot")
        self.assertIn("ungültig", log[0])
        self.assertEqual(self.json("zustand.json"), dict(S.leer(), aktiv="1.0.0"))
        self.assertEqual(S.ist_version(self.basis), "1.0.0")

    # --- Installation von Hand (Marke 'extern' von install.sh) --------------------------------------------------

    def test_install_sh_marke_extern(self):
        # install.sh schreibt die Marke und setzt dann 'aktuell': Die zuletzt gelaufene Version wird die vorherige
        # und bleibt. Ohne Marke bliebe die alte vorherige (0.9.0), und 1.0.0 käme weg.
        self.anfang("1.0.0", "0.9.0", "1.1.0", vorherige="0.9.0")
        self.schreibe("extern", "1.1.0\n")
        S.setze_aktuell(self.basis, "1.1.0")
        log = self.lauf("boot")
        self.assertEqual(self.json("zustand.json"), {"aktiv": "1.1.0", "vorherige": "1.0.0", "probe": None,
                                                    "abgelehnt": []})
        self.assertEqual(self.versionen(), ["1.0.0", "1.1.0"])
        self.assertFalse(self.da("extern"))
        self.assertTrue(any("von Hand installiert" in x for x in log), log)

    def test_marke_extern_vor_der_sitzung(self):
        # install.sh ohne Neustart des Geräts: Der Start der Sitzung übernimmt die Marke, sobald sie zum Verweis
        # passt. Eine Marke, die nicht passt, bleibt dort (install.sh kann noch laufen); der Gerätestart räumt sie weg.
        self.anfang("1.0.0", "1.1.0")
        self.schreibe("extern", "1.1.0\n")                              # Marke geschrieben, Verweis noch nicht
        self.lauf("sitzung")
        self.assertTrue(self.da("extern"))
        self.assertEqual(self.json("zustand.json")["aktiv"], "1.0.0")
        S.setze_aktuell(self.basis, "1.1.0")
        self.lauf("sitzung")
        self.assertFalse(self.da("extern"))
        z = self.json("zustand.json")
        self.assertEqual((z["aktiv"], z["vorherige"]), ("1.1.0", "1.0.0"))
        self.schreibe("extern", "0.5.0\n")                              # alt: install.sh hatte abgebrochen
        log = self.lauf("boot")
        self.assertFalse(self.da("extern"))
        self.assertEqual(self.json("zustand.json"), z)
        self.assertTrue(any("passt nicht" in x for x in log), log)

    def test_aufraeumen_beim_boot(self):
        for v in ("0.9.0", "1.0.0", "1.1.0"):
            self.version(v)
        os.makedirs(os.path.join(self.basis, "versionen", ".neu-123", "x"))
        open(os.path.join(self.basis, "versionen", "notiz"), "w").close()
        S.setze_aktuell(self.basis, "1.1.0")
        self.schreibe("zustand.json", json.dumps({"aktiv": "1.1.0", "vorherige": "1.0.0"}))
        self.lauf("boot")
        self.assertEqual(sorted(os.listdir(os.path.join(self.basis, "versionen"))), ["1.0.0", "1.1.0", "notiz"])

    def test_version_ohne_wartend_kommt_weg(self):
        self.version("1.0.0")
        S.setze_aktuell(self.basis, "1.0.0")
        self.version("1.1.0")                       # z. B. Strom weg zwischen Entpacken und 'wartend'
        self.lauf("boot")
        self.assertEqual(os.listdir(os.path.join(self.basis, "versionen")), ["1.0.0"])

    def test_verweis_ins_leere_repariert(self):
        # 'aktuell' zeigt auf einen Ordner, den es nicht (mehr) gibt: alle Units scheiterten am Arbeitsordner
        self.version("1.0.0")
        self.schreibe("zustand.json", json.dumps(dict(S.leer(), aktiv="1.1.0", vorherige="1.0.0")))
        os.symlink("versionen/1.1.0", os.path.join(self.basis, "aktuell"))
        log = self.lauf("boot")
        self.assertEqual(S.ist_version(self.basis), "1.0.0")
        self.assertTrue(any("den es nicht gibt" in z for z in log) and any("repariert: 1.0.0" in z for z in log), log)
        self.assertEqual((self.json("zustand.json")["aktiv"], self.json("zustand.json")["vorherige"]), ("1.0.0", None))
        self.assertEqual(os.listdir(os.path.join(self.basis, "versionen")), ["1.0.0"])

    def test_unsicher_nichts_loeschen(self):
        # 'aktuell' zeigt auf einen Ordner, den der Starter nicht benutzen darf: nichts weg, nichts umgesetzt
        self.version("1.0.0", 0o775)
        self.version("0.9.0")
        S.setze_aktuell(self.basis, "1.0.0")
        log = self.lauf("boot")
        self.assertEqual(sorted(os.listdir(os.path.join(self.basis, "versionen"))), ["0.9.0", "1.0.0"])
        self.assertTrue(any("nichts weggeräumt" in z for z in log), log)
        self.assertEqual(S.ist_version(self.basis), "1.0.0")

    def test_boot_holt_die_wartende_version_aus_dem_eingang(self):
        self.version("1.0.0")
        S.setze_aktuell(self.basis, "1.0.0")
        self.lauf("boot")
        self.eingang("1.1.0")
        self.eingang("1.0.5")                       # ersetzt, aber nicht weggeräumt (etwa Strom weg)
        os.makedirs(os.path.join(self.eingang(), ".neu-abc", "x"))
        self.schreibe("wartend", "1.1.0\n")
        log = self.lauf("boot")
        self.assertEqual(S.ist_version(self.basis), "1.1.0")
        self.assertEqual((self.inhalt("versionen"), self.inhalt("eingang")), (["1.0.0", "1.1.0"], []))
        self.assertIn("übernommen: eingang/1.1.0 -> versionen/1.1.0", log)
        self.assertIn("weggeräumt: eingang/.neu-abc", log)
        z = self.json("zustand.json")
        self.assertEqual((z["aktiv"], z["vorherige"], z["probe"]), ("1.1.0", "1.0.0", {"version": "1.1.0", "starts": 0}))

    def test_eingang_ohne_marke_kommt_weg(self):
        self.version("1.0.0")
        S.setze_aktuell(self.basis, "1.0.0")
        self.eingang("1.1.0")                       # Strom weg zwischen Entpacken und 'wartend'
        self.lauf("boot")
        self.assertEqual(S.ist_version(self.basis), "1.0.0")
        self.assertEqual((self.inhalt("versionen"), self.inhalt("eingang")), (["1.0.0"], []))

    def test_eingang_nur_sicher(self):
        self.version("1.0.0")
        S.setze_aktuell(self.basis, "1.0.0")
        self.eingang("1.1.0", 0o775)                # für die Gruppe schreibbar
        self.schreibe("wartend", "1.1.0")
        log = self.lauf("boot")
        self.assertEqual(S.ist_version(self.basis), "1.0.0")
        self.assertEqual((self.inhalt("versionen"), self.inhalt("eingang")), (["1.0.0"], []))
        self.assertTrue(any("kein sicherer Ordner" in z for z in log), log)
        # eingang/ selbst unsicher: nichts anfassen
        self.eingang("1.2.0")
        os.chmod(self.eingang(), 0o777)
        self.schreibe("wartend", "1.2.0")
        log = self.lauf("boot")
        self.assertEqual((S.ist_version(self.basis), self.inhalt("eingang")), ("1.0.0", ["1.2.0"]))
        self.assertTrue(any("nicht angefasst" in z for z in log), log)

    def test_vorhandene_version_wird_nicht_ersetzt(self):
        self.version("1.0.0")
        S.setze_aktuell(self.basis, "1.0.0")
        open(os.path.join(self.version("1.1.0"), "marke"), "w").close()
        self.eingang("1.1.0")
        self.schreibe("wartend", "1.1.0")
        log = self.lauf("boot")
        self.assertTrue(any("gibt es schon" in z for z in log), log)
        self.assertTrue(os.path.exists(os.path.join(self.basis, "versionen", "1.1.0", "marke")))
        self.assertEqual((S.ist_version(self.basis), self.inhalt("eingang")), ("1.1.0", []))

    def test_fehler_im_eingang_haelt_den_start_nicht_auf(self):
        self.version("1.0.0")
        self.version("0.9.0")
        S.setze_aktuell(self.basis, "1.0.0")
        self.schreibe("zustand.json", json.dumps(dict(S.leer(), aktiv="1.0.0", vorherige="0.9.0")))
        self.eingang("1.1.0")
        self.schreibe("wartend", "1.1.0")
        self.schreibe("zurueck", "")
        with mock.patch.object(S.os, "rename", side_effect=OSError(errno.EIO, "E/A-Fehler")):
            log = self.lauf("boot")
        self.assertTrue(any(z.startswith("eingang/: ") for z in log), log)
        self.assertEqual(S.ist_version(self.basis), "0.9.0")            # das vorgemerkte „zurück“ wirkt trotzdem

    def test_kaputter_zustand(self):
        self.version("1.0.0")
        S.setze_aktuell(self.basis, "1.0.0")
        self.schreibe("zustand.json", "{kaputt")
        self.schreibe("verlauf.json", "[1, 2")
        self.schreibe("wartend", "../../etc\n")
        log = self.lauf("boot")
        self.assertIn("kein gültiges JSON", log[0])
        self.assertEqual(self.json("zustand.json")["aktiv"], "1.0.0")
        self.assertEqual(S.ist_version(self.basis), "1.0.0")

    def test_main_haelt_nie_auf(self):
        aus = io.StringIO()
        alt = S.lauf

        def kaputt(*a, **k):
            raise PermissionError("kein Zugriff")
        S.lauf = kaputt
        self.addCleanup(setattr, S, "lauf", alt)
        self.assertEqual(S.main(["sitzung"], aus), 0)
        self.assertIn("PermissionError", aus.getvalue())
        self.assertEqual(S.main(["unsinn"], aus), 0)

    def test_laeuft_isoliert(self):
        # Wie im Betrieb: python3 -I, eine Datei ohne Importe aus dem eigenen Ordner
        r = subprocess.run([sys.executable, "-I", DATEI], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, timeout=30)
        self.assertEqual(r.returncode, 0)
        self.assertIn("Aufruf: starter.py boot|sitzung", r.stderr)


if __name__ == "__main__":
    unittest.main()
