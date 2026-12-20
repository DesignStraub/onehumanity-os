"""Account-Manager H6: Abmelden und alle Anmeldungen entfernen – im Kern (core.abmelden, core.web_neu_starten), der
Ablauf im Daemon (konto.Konto), Befehle und Rollen, Suche und die Seite Einstellungen › Konto. Den Speicher schließen
der Einstellungs-Dienst und fscrypt: test_speicher.py (Schliessen) und test_konto_speicher.py (Abmelden,
DaemonSiehtStand); die Ordner der Websites: test_webprofil.py (AlleVerwerfen, WartenFrei)."""
import logging
import re
import threading
import unittest

from onehumanity_os import commands, server, suche
from onehumanity_os import konto as K
from onehumanity_os.core import ApiError
from tests.unit.test_core import Base
from tests.unit.test_einstellungen_seite import lies
from tests.unit.test_sperrmodus import EINST, SPERRE, SperrApi, SperrBasis


# --- Kern ----------------------------------------------------------------------------------------------------------
class KernAbmelden(SperrBasis):
    def setUp(self):
        SperrBasis.setUp(self)
        self.core.einstellungen_url = lambda: "http://127.0.0.1:7777/einstellungen#token=e"

    def test_erst_sperren_dann_alle_kacheln_zu(self):
        a, b = self.open("https://a.example/"), self.open("https://b.example/")
        e = self.core.open_tile(None, art="einstellungen")["id"]      # von hier kam der Klick
        self.map_all()
        kacheln = [self.core.tiles[i] for i in (a, b, e)]
        fenster = [t.win for t in kacheln]
        folge = []
        echt = self.core.sperren

        def sperren(grund="befehl"):
            folge.append((grund, len(self.core.tiles)))
            return echt(grund=grund)
        self.core.sperren = sperren
        prozesse = self.core.abmelden()
        self.assertEqual(folge, [("abmelden", 3)])                  # die Sperr-Seite kommt vor dem Schließen
        self.assertEqual(prozesse, [t.proc for t in kacheln])       # auch System-Kacheln: alles zu
        self.assertTrue(all(p.stopping and p.polite == 2.0 for p in prozesse))
        self.assertTrue(set(fenster) <= set(self.comp.closed))      # höflich über den Compositor
        self.assertEqual(self.core.tiles, {})
        self.assertIsNone(self.core.focused_tile)
        self.assertTrue(self.core.gesperrt)
        self.map_all()                                              # die Sperr-Seite startet beim Sperren (3ze)
        self.assertEqual(self.comp.shown, {self.sperr_win: (0, 0, 1280, 800)})
        n = len(self.procs)
        for p in prozesse:                                          # die Prozesse enden: nichts startet neu
            p.on_exit(p)
        self.assertEqual(len(self.procs), n)

    def test_kein_neustart_nach_anmeldungen_entfernen(self):
        a = self.open("https://a.example/")
        alt = self.core.tiles[a].proc
        self.assertEqual(self.core.web_neu_starten(), 1)
        self.assertEqual(self.core.abmelden(), [alt])
        n = len(self.procs)
        alt.on_exit(alt)
        self.assertEqual((len(self.procs), self.core.tiles), (n, {}))

    def test_danach_entsperren_ohne_kacheln(self):
        self.open("https://a.example/")
        self.core.abmelden()
        self.assertEqual(self.core.entsperren(), {"gesperrt": False})
        self.assertEqual(self.core.tiles, {})


class KernOhneSperrSeite(Base):
    def test_ohne_sperr_seite_nichts(self):
        a = self.open("https://a.example/")
        with self.assertRaises(ApiError) as cm:
            self.core.abmelden()
        self.assertEqual(cm.exception.status, 501)
        self.assertFalse(self.core.tiles[a].proc.stopping)


class WebNeuStarten(Base):
    def setUp(self):
        Base.setUp(self)
        self.core.system_urls["notizen"] = lambda: "http://127.0.0.1:7777/notizen#token=n"

    def test_am_selben_platz_mit_der_aktuellen_adresse(self):
        a, b = self.open("https://a.example/"), self.open("https://b.example/")
        n = self.core.open_tile(None, art="notizen")["id"]
        self.map_all()
        ta, tb, tn = (self.core.tiles[i] for i in (a, b, n))
        ta.proc.on_url(ta.proc, "https://a.example/konto?x=1")
        alt_a, alt_b, notizen = ta.proc, tb.proc, tn.proc
        platz = (ta.output, ta.slot)
        fenster_a = ta.win
        self.assertEqual(self.core.web_neu_starten(), 2)
        self.assertTrue(alt_a.stopping and alt_a.polite == 2.0 and alt_b.stopping)
        self.assertFalse(notizen.stopping)                          # System-Kacheln (und Apps) bleiben
        self.assertIn(fenster_a, self.comp.closed)
        self.assertIsNone(ta.win)                                   # das alte Fenster fasst der Kern nicht mehr an
        self.assertIs(ta.proc, alt_a)                               # neuer Prozess erst nach dem Ende des alten
        self.assertEqual(self.core.web_neu_starten(), 0)            # schon unterwegs: nicht noch einmal
        self.core.on_window_close(fenster_a)
        alt_a.on_exit(alt_a)
        self.assertIsNot(ta.proc, alt_a)
        self.assertEqual(ta.proc.key, "tile-%s-2" % ta.id)          # eigenes Profil (das alte löscht sein _reap)
        self.assertEqual(ta.proc.url, "https://a.example/konto?x=1")
        self.assertEqual((ta.output, ta.slot), platz)
        self.assertEqual(sorted(self.core.tiles), sorted([a, b, n]))
        self.map_all()
        self.assertIsNotNone(ta.win)
        self.assertEqual(self.core.web_neu_starten(), 1)            # b wartet noch auf das Ende seines Prozesses
        neu = ta.proc
        neu.on_exit(neu)
        self.assertEqual(ta.proc.key, "tile-%s-3" % ta.id)

    def test_ohne_web_kacheln(self):
        self.core.open_tile(None, art="notizen")
        self.assertEqual(self.core.web_neu_starten(), 0)


# --- Ablauf im Daemon (konto.Konto) mit falschen Teilen ------------------------------------------------------------
class Uhr:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class Prozess:
    def __init__(self, protokoll, uhr, name, dauer=0.0, fertig=True):
        self.protokoll, self.uhr, self.name, self.dauer, self.fertig = protokoll, uhr, name, dauer, fertig

    def warten(self, timeout):
        self.protokoll.append(("warten", self.name, timeout))
        self.uhr.t += min(self.dauer, timeout)
        return self.fertig


class Kern:
    def __init__(self, protokoll, prozesse=()):
        self.protokoll, self.prozesse = protokoll, list(prozesse)
        self.sperre_url = lambda: "http://127.0.0.1:7777/sperre#token=y"

    def abmelden(self):
        self.protokoll.append("core.abmelden")
        return self.prozesse

    def web_neu_starten(self):
        self.protokoll.append("core.web_neu_starten")
        return 2


class Sperre:
    def __init__(self, protokoll, passwort=True, zu="zu", fehler=None, offen=True):
        self.protokoll, self.hat_passwort, self.zu, self.fehler, self.offen = protokoll, passwort, zu, fehler, offen
        self.warten = None                      # threading.Event: Schließen hängt, bis es gesetzt ist

    def speicher_schliessen(self):
        self.protokoll.append("sperre.speicher_schliessen")
        if self.warten is not None:
            self.warten.wait(5)
        if self.fehler is not None:
            raise self.fehler
        return self.zu

    def speicher_offen(self):
        return self.offen


class Zuletzt:
    def __init__(self, protokoll):
        self.protokoll = protokoll

    def vor_abmelden(self):
        self.protokoll.append("zuletzt.vor_abmelden")


class Webprofil:
    def __init__(self, protokoll, frei=True):
        self.protokoll, self.frei = protokoll, frei

    def warten_frei(self, frist):
        self.protokoll.append(("warten_frei", frist))
        return self.frei

    def alle_verwerfen(self):
        self.protokoll.append("webprofil.alle_verwerfen")
        return 3

    def loeschen_spaeter(self):
        self.protokoll.append("webprofil.loeschen_spaeter")


class Ablauf(unittest.TestCase):
    def setUp(self):
        leise = logging.getLogger("onehumanity_os")
        self.addCleanup(leise.setLevel, leise.level)
        leise.setLevel(logging.CRITICAL)
        self.p, self.uhr = [], Uhr()

    def konto(self, prozesse=(), sperre=None, webprofil=True, zuletzt=True):
        self.sperre = sperre or Sperre(self.p)
        return K.Konto(Kern(self.p, prozesse), self.sperre, Zuletzt(self.p) if zuletzt else None,
                       Webprofil(self.p) if webprofil is True else webprofil or None, frist=12.0, uhr=self.uhr)

    def test_reihenfolge(self):
        k = self.konto([Prozess(self.p, self.uhr, "a"), Prozess(self.p, self.uhr, "b")])
        self.assertEqual(k.abmelden(), {"abgemeldet": True, "kacheln": 2, "speicher": "zu"})
        self.assertEqual(self.p, ["zuletzt.vor_abmelden", "core.abmelden", ("warten", "a", 12.0),
                                  ("warten", "b", 12.0), ("warten_frei", 12.0), "sperre.speicher_schliessen"])

    def test_eine_frist_fuer_alles(self):
        # Gewartet wird höchstens FRIST_S insgesamt; bleibt etwas offen, schließt der Dienst trotzdem (dann ist der
        # Speicher womöglich nur teilweise zu, das meldet er).
        self.assertEqual(K.FRIST_S, 12.0)
        a = Prozess(self.p, self.uhr, "a", dauer=5.0)
        b = Prozess(self.p, self.uhr, "b", dauer=30.0, fertig=False)
        k = self.konto([a, b], sperre=Sperre(self.p, zu="teilweise"), webprofil=Webprofil(self.p, frei=False))
        with self.assertLogs("onehumanity_os.konto", "WARNING") as cm:
            r = k.abmelden()
        self.assertEqual(r["speicher"], "teilweise")
        self.assertEqual(self.p[2:], [("warten", "a", 12.0), ("warten", "b", 7.0), ("warten_frei", 0.0),
                                      "sperre.speicher_schliessen"])
        self.assertIn("1 Kachel(n) nicht beendet, Speicher noch in Benutzung", cm.output[0])

    def test_ohne_passwort(self):
        k = self.konto(sperre=Sperre(self.p, passwort=False))
        with self.assertRaises(ApiError) as cm:
            k.abmelden()
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "no_password"))
        self.assertEqual(self.p, [])                                # nichts geschlossen, nichts gesichert

    def test_ohne_sperr_seite(self):
        # Vor dem Sichern geprüft: Sonst schriebe zuletzt nach dem Abbruch nichts mehr (aufgeschoben bis zum Entsperren).
        k = self.konto()
        k.core.sperre_url = None
        with self.assertRaises(ApiError) as cm:
            k.abmelden()
        self.assertEqual(cm.exception.status, 501)
        self.assertEqual(self.p, [])

    def test_speicher_nicht_zu(self):
        # Abgemeldet ist trotzdem (Kacheln zu, gesperrt); den Grund zeigt Einstellungen › Konto (Stand des Dienstes).
        k = self.konto(sperre=Sperre(self.p, fehler=ApiError(502, "not_closed", "Speicher nicht geschlossen")))
        with self.assertLogs("onehumanity_os.konto", "ERROR") as cm:
            r = k.abmelden()
        self.assertEqual(r, {"abgemeldet": True, "kacheln": 0, "speicher": "offen"})
        self.assertIn("Speicher nicht geschlossen", cm.output[0])

    def test_ohne_speicher(self):
        k = self.konto(sperre=Sperre(self.p, zu=None), webprofil=False, zuletzt=False)
        self.assertEqual(k.abmelden(), {"abgemeldet": True, "kacheln": 0, "speicher": None})

    def test_anmeldungen_entfernen(self):
        k = self.konto()
        self.assertEqual(k.sitzungen_entfernen(), {"websites": 3, "kacheln": 2})
        self.assertEqual(self.p, ["webprofil.alle_verwerfen", "core.web_neu_starten"])   # erst verwerfen, dann neu
        self.p.clear()
        self.assertEqual(self.konto(webprofil=False).sitzungen_entfernen(), {"websites": 0, "kacheln": 2})

    def test_reste_nach_dem_entsperren(self):
        k = self.konto()
        k.nach_entsperren()
        self.assertEqual(self.p, ["webprofil.loeschen_spaeter"])
        self.p.clear()
        self.sperre.offen = False
        k.nach_entsperren()
        self.assertEqual(self.p, [])

    def test_nacheinander(self):
        # Entfernen (und Entsperren, siehe Befehle) während des Abmeldens wartet, bis der Speicher zu ist.
        k = self.konto()
        self.sperre.warten = threading.Event()
        t1 = threading.Thread(target=k.abmelden)
        t1.start()
        self.addCleanup(t1.join, 5)
        for _ in range(100):
            if "sperre.speicher_schliessen" in self.p:
                break
            threading.Event().wait(0.01)
        t2 = threading.Thread(target=k.sitzungen_entfernen)
        t2.start()
        self.addCleanup(t2.join, 5)
        t2.join(0.2)
        self.assertTrue(t2.is_alive())
        self.assertNotIn("webprofil.alle_verwerfen", self.p)
        self.sperre.warten.set()
        t1.join(5)
        t2.join(5)
        self.assertEqual(self.p[-2:], ["webprofil.alle_verwerfen", "core.web_neu_starten"])


# --- Befehle und Rollen ------------------------------------------------------------------------------------------------
class Befehle(SperrApi):
    """Echter Kern mit Sperr-Seite und echte Sperre (ohne Einstellungs-Dienst, also ohne Speicher)."""

    def reg(self, konto=True):
        self.konto = K.Konto(self.core, self.sperre) if konto else None
        return commands.build(self.core, None, None, dateien=self.dateien, sperre=self.sperre, konto=self.konto)

    def test_abmelden_und_wieder_entsperren(self):
        reg = self.reg()
        self.sperre.passwort_setzen("geheim1")
        self.open("https://a.example/")
        self.open("https://b.example/")
        r = reg.call("konto.abmelden", {})["ergebnis"]
        self.assertEqual(r, {"abgemeldet": True, "kacheln": 2, "speicher": None})    # ohne Dienst kein Speicher
        self.assertTrue(self.core.gesperrt)
        self.assertEqual(self.core.tiles, {})
        with self.assertRaises(ApiError):
            reg.call("sperre.entsperren", {"passwort": "falsch"})
        reg.call("sperre.entsperren", {"passwort": "geheim1"})
        self.assertFalse(self.core.gesperrt)

    def test_ohne_passwort_409(self):
        reg = self.reg()
        a = self.open("https://a.example/")
        with self.assertRaises(ApiError) as cm:
            reg.call("konto.abmelden", {})
        self.assertEqual(cm.exception.code, "no_password")
        self.assertFalse(self.core.gesperrt)
        self.assertIn(a, self.core.tiles)

    def test_entfernen_startet_web_kacheln_neu(self):
        reg = self.reg()
        a = self.open("https://a.example/")
        alt = self.core.tiles[a].proc
        self.assertEqual(reg.call("konto.sitzungen_entfernen", {})["ergebnis"], {"websites": 0, "kacheln": 1})
        self.assertTrue(alt.stopping)

    def test_entsperren_wartet_auf_das_abmelden(self):
        reg = self.reg()
        self.sperre.passwort_setzen("geheim1")
        self.core.sperren()
        self.konto.vorgang.acquire()                                 # wie mitten im Abmelden
        t = threading.Thread(target=reg.call, args=("sperre.entsperren", {"passwort": "geheim1"}))
        t.start()
        t.join(0.2)
        self.assertTrue(t.is_alive() and self.core.gesperrt)
        self.konto.vorgang.release()
        t.join(5)
        self.assertFalse(self.core.gesperrt)

    def test_ohne_parameter(self):
        reg = self.reg()
        for name in ("konto.abmelden", "konto.sitzungen_entfernen"):
            self.assertEqual(reg.parameter(name), [], name)
        with self.assertRaises(ApiError) as cm:                     # auch_passwoerter gibt es nicht (cog speichert
            reg.call("konto.sitzungen_entfernen", {"auch_passwoerter": True})        # keine Passwörter)
        self.assertEqual(cm.exception.status, 400)

    def test_ohne_konto_501(self):
        reg = self.reg(konto=False)
        for name in ("konto.abmelden", "konto.sitzungen_entfernen"):
            with self.assertRaises(ApiError) as cm:
                reg.call(name, {})
            self.assertEqual(cm.exception.status, 501, name)

    def test_rollen(self):
        neu = {"konto.abmelden", "konto.sitzungen_entfernen"}
        self.assertTrue(neu <= server.EINSTELLUNGEN_BEFEHLE)        # die Einstellungs-Kachel darf
        self.assertFalse(neu & server.OHNE_ENTSPERREN)              # gesperrt: nicht
        self.assertFalse(neu & suche.BEFEHLE)                       # die Such-Seite: nicht
        self.assertEqual(self.befehl("konto.abmelden", SPERRE)[0], 403)
        self.assertEqual(self.befehl("konto.abmelden", EINST)[0], 501)    # erlaubt (dieser Server hat kein Konto)
        self.core.sperren()
        for tok in (EINST, SPERRE):
            self.assertIn(self.befehl("konto.sitzungen_entfernen", tok)[0], (403, 423), tok)
        self.assertEqual(self.befehl("konto.abmelden", EINST)[0], 423)


# --- Suche und Seite ---------------------------------------------------------------------------------------------------
class Oberflaeche(unittest.TestCase):
    def test_suche_findet_konto(self):
        for wort in ("abmelden", "logout", "cookies", "anmeldungen"):
            v = suche.vorschlaege(wort, {})
            self.assertIn(("einstellungen.oeffnen", {"bereich": "konto"}),
                          [(x.get("befehl"), x.get("args")) for x in v], wort)

    def test_seite(self):
        html, js = lies("einstellungen.html"), lies("einstellungen.js")
        for kennung in ('id="z-abmelden"', 'id="konto-abmelden"', 'id="anmeldungen-entfernen"',
                        'id="anmeldungen-info"', 'data-t="konto.anmeldungen"'):
            self.assertIn(kennung, html)
        # beide mit zweitem Klick zur Bestätigung; Abmelden nur mit Passwort; die Zahl nur als Text
        self.assertRegex(js, r'zweiSchritte\(\$\("konto-abmelden"\), "konto\.abmelden_wirklich"')
        self.assertRegex(js, r'zweiSchritte\(\$\("anmeldungen-entfernen"\), "konto\.entfernen_wirklich"')
        self.assertIn('$("z-abmelden").hidden = !s.passwort', js)
        self.assertIn('$("anmeldungen-info").textContent', js)
        stichworte = js.split("const STICHWORTE = {", 1)[1].split("};", 1)[0]
        self.assertIn("abmelden", re.search(r"^ {4}konto:.*$", stichworte, re.M).group(0))

    def test_texte_deutsch_und_englisch(self):
        html, js = lies("einstellungen.html"), lies("einstellungen.js")
        teile = js.split("window.Texte.dazu({", 1)[1].split("\n  });", 1)[0].split("\n  }, {", 1)
        de, en = (set(re.findall(r'"([a-z_]+(?:\.[^"\s]+)+)":', t)) for t in teile)
        code = js.split("\n  });", 1)[1]
        befehle = set(re.findall(r'befehl\("(konto\.[a-z_]+)"', code))     # Namen von Befehlen, keine Texte
        benutzt = set(re.findall(r'data-t="(konto\.[a-z_]+)"', html))
        benutzt |= set(re.findall(r'"(konto\.[a-z_]+)"', code)) - befehle
        self.assertEqual(befehle, {"konto.abmelden", "konto.sitzungen_entfernen"})
        for k in ("konto.abmelden", "konto.abmelden_wirklich", "konto.entfernen_wirklich", "konto.websites",
                  "konto.websites_eins", "konto.websites_keine", "konto.websites_aus", "konto.entfernt"):
            self.assertIn(k, benutzt)
        for k in sorted(benutzt):
            self.assertIn(k, de, k)
            self.assertIn(k, en, k)


if __name__ == "__main__":
    unittest.main()
