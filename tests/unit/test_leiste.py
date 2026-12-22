"""Leiste unten: Katalog, Prüfung, wirksame Einstellung, Befehl leiste.setzen, Rollen, Zeitzone der Uhr."""
import json
import os
import shutil
import tempfile
import unittest

from onehumanity_os import commands
from onehumanity_os import leiste as L
from onehumanity_os.core import ApiError
from onehumanity_os.einstellungen import Einstellungen, zeitzone_lokal
from onehumanity_os.server import EINSTELLUNGEN_BEFEHLE, Api
from onehumanity_os import suche
from tests.unit.test_core import Base


class Rein(unittest.TestCase):
    def test_standard(self):
        w = L.wirksam()
        self.assertEqual(sorted(e["name"] for e in w["elemente"]), sorted(L.NAMEN))
        self.assertEqual({e["name"]: e["ort"] for e in w["elemente"]}, L.STANDARD_ORTE)
        self.assertEqual((w["farbe"], w["form"], w["datum"], w["sekunden"], w["animationen"], w["prozent"],
                          w["ausblenden"]), ("#000000", "schwebend", True, False, True, True, False))   # Schwarz, angeheftet
        # Akku, Bluetooth, Ton, Netz rechts neben der Uhr
        rechts = [e["name"] for e in w["elemente"] if e["ort"] == "rechts"]
        self.assertEqual(rechts, ["netz", "bluetooth", "ton", "akku", "uhr", "inbox", "einstellungen", "energie"])
        # Seit 10.12. (PLAN.md 3p): links die Desktops im Kleinen und „+“, in der Mitte die Favoriten (bis 11.12. davor
        # das aktive Fenster)
        self.assertEqual([e["name"] for e in w["elemente"] if e["ort"] == "links"], ["desktops", "fenster"])
        self.assertEqual([e["name"] for e in w["elemente"] if e["ort"] == "mitte"], ["favoriten"])
        # Aus: der Knopf der Aufteilungen (Rechtsklick auf die Desktops), Anpassen (Super+R, Suche, Menü der
        # Aufteilungen), das aktive Fenster (seit 11.12., PLAN.md 3u: Zurück, Domain und Schließen hat die Kopfleiste
        # jedes Fensters) und Anheften (Einstellungen)
        self.assertEqual([e["name"] for e in w["elemente"] if e["ort"] == "aus"],
                         ["layouts", "anpassen", "adresse", "anheften"])
        self.assertEqual(L.wirksam({}), L.wirksam(None))
        self.assertEqual(set(L.STANDARD_ORTE), set(L.NAMEN))
        for _t, f in L.FARBEN:
            self.assertRegex(f, L.FARBE_RE)

    def test_fehlende_elemente_an_ihren_standardort(self):
        w = L.wirksam({"elemente": [{"name": "energie", "ort": "links"}, {"name": "uhr", "ort": "aus"}]})
        # desktops vor energie (Nachfolger am selben Ort), fenster hinter desktops, layouts und anpassen vor uhr (aus),
        # anheften hinter uhr; der Rest der Reihe nach
        self.assertEqual(L.elemente_als_text(w["elemente"]),
                         "desktops:links,fenster:links,energie:links,layouts:aus,anpassen:aus,adresse:aus,uhr:aus,"
                         "anheften:aus,favoriten:mitte,netz:rechts,bluetooth:rechts,ton:rechts,akku:rechts,"
                         "inbox:rechts,einstellungen:rechts")
        self.assertEqual(len(w["elemente"]), len(L.NAMEN))

    def test_neue_elemente_nach_einem_update(self):
        # Teil-Liste ohne neuere Elemente (Fenster, Neues Fenster, Anpassen, Gerätesymbole), etwa von onectl
        alt = L.elemente_aus_text("suche:links,desktops:links,layouts:links,favoriten:mitte,uhr:rechts,"
                                  "einstellungen:rechts,energie:rechts")
        w = L.wirksam({"elemente": alt})
        # das Suchfeld (bis 7.12.) fällt weg; Neues Fenster kommt hinter die Desktops; Anpassen, das aktive Fenster
        # (seit 11.12.) und Anheften kommen aus
        self.assertEqual(L.elemente_als_text(w["elemente"]),
                         "desktops:links,fenster:links,layouts:links,favoriten:mitte,"
                         "netz:rechts,bluetooth:rechts,ton:rechts,akku:rechts,uhr:rechts,inbox:rechts,"
                         "einstellungen:rechts,energie:rechts,anpassen:aus,adresse:aus,anheften:aus")
        # Uhr nach links verschoben: neue Symbole trotzdem rechts, vor den Einstellungen
        w = L.wirksam({"elemente": [dict(e, ort="links") if e["name"] == "uhr" else e for e in alt]})
        rechts = [e["name"] for e in w["elemente"] if e["ort"] == "rechts"]
        self.assertEqual(rechts, ["netz", "bluetooth", "ton", "akku", "inbox", "einstellungen", "energie"])
        # Elemente vom Nutzer ausgeblendet: bleiben aus
        w = L.wirksam({"elemente": [{"name": "akku", "ort": "aus"}]})
        self.assertIn({"name": "akku", "ort": "aus"}, w["elemente"])

    def test_wirksam_aendert_eingabe_nicht(self):
        g = {"elemente": [{"name": "uhr", "ort": "mitte"}], "farbe": "#000000"}
        kopie = json.loads(json.dumps(g))
        w = L.wirksam(g)
        w["elemente"][0]["ort"] = "links"
        self.assertEqual(g, kopie)

    def test_pruefe(self):
        ok = {"farbe": "#1c1c1e", "form": "breit", "datum": False, "sekunden": True, "animationen": False,
              "elemente": [{"name": "uhr", "ort": "links"}]}
        self.assertEqual(L.pruefe(ok), ok)
        self.assertEqual(L.pruefe({}), {})
        schlecht = [
            [], "x", {"farbe": "#FFFFFF"}, {"farbe": "rot"}, {"farbe": None}, {"form": "rund"}, {"form": ["breit"]},
            {"datum": "an"}, {"sekunden": 1}, {"animationen": None}, {"unbekannt": 1}, {"elemente": {}},
            {"elemente": [{"name": "uhr"}]}, {"elemente": [{"name": "uhr", "ort": "oben"}]},
            {"elemente": [{"name": "uhr", "ort": "links", "x": 1}]},
            {"elemente": [{"name": "terminal", "ort": "links"}]}, {"elemente": [{"name": ["uhr"], "ort": "links"}]},
            {"elemente": [{"name": "uhr", "ort": "links"}, {"name": "uhr", "ort": "rechts"}]},
            {"elemente": [{"name": n, "ort": "links"} for n in L.NAMEN] + [{"name": "uhr", "ort": "aus"}]},
        ]
        for s in schlecht:
            with self.assertRaises(ValueError, msg=repr(s)):
                L.pruefe(s)

    def test_fassung(self):
        self.assertEqual(L.pruefe({"fassung": L.FASSUNG}), {"fassung": L.FASSUNG})
        for bad in (0, L.FASSUNG + 1, True, "2", None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                L.pruefe({"fassung": bad})
        self.assertNotIn("fassung", L.wirksam({"fassung": L.FASSUNG, "elemente": []}))

    def test_angleichen(self):
        """Anordnung von vor der Fensterliste (8.12. abends, ohne Fassung): gilt nicht mehr; der Rest bleibt."""
        alt = {"farbe": "#ffffff", "form": "breit", "elemente": [{"name": "desktops", "ort": "links"}]}
        self.assertEqual(L.angleichen(alt), {"farbe": "#ffffff", "form": "breit"})
        self.assertEqual(L.angleichen(dict(alt, fassung=1)), {"farbe": "#ffffff", "form": "breit"})
        neu = dict(alt, fassung=L.FASSUNG)
        self.assertEqual(L.angleichen(neu), neu)
        self.assertEqual(L.angleichen({"farbe": "#ffffff"}), {"farbe": "#ffffff"})     # ohne Anordnung: nichts
        self.assertEqual(L.angleichen({}), {})
        self.assertIn("elemente", alt)                                                 # Eingabe unverändert

    def test_angleichen_fassung_3(self):
        """Fassung 3 (10.12. bis zur Kopfleiste, 11.12.): Die Anordnung bleibt, nur das aktive Fenster geht aus; danach
        Fassung 4. Wer es wieder einschaltet, behält es (gespeichert mit Fassung 4)."""
        el = [{"name": "uhr", "ort": "links"}, {"name": "adresse", "ort": "rechts"}, {"name": "favoriten", "ort": "mitte"}]
        alt = {"farbe": "#ffffff", "elemente": el, "fassung": 3}
        neu = L.angleichen(alt)
        self.assertEqual(neu, {"farbe": "#ffffff", "fassung": L.FASSUNG,
                               "elemente": [{"name": "uhr", "ort": "links"}, {"name": "adresse", "ort": "aus"},
                                            {"name": "favoriten", "ort": "mitte"}]})
        self.assertEqual(el[1]["ort"], "rechts")                                       # Eingabe unverändert
        self.assertEqual(L.angleichen(neu), neu)
        self.assertEqual(L.pruefe(neu), neu)
        # ohne adresse in der Liste: nur die Fassung
        self.assertEqual(L.angleichen({"elemente": el[:1], "fassung": 3}),
                         {"elemente": el[:1], "fassung": L.FASSUNG})
        # wieder eingeschaltet (Fassung 4): bleibt
        wieder = {"elemente": [{"name": "adresse", "ort": "mitte"}], "fassung": L.FASSUNG}
        self.assertEqual(L.angleichen(wieder), wieder)

    def test_angleichen_fassung_4_plus_zu_den_desktops(self):
        """Seit 22.12. (PLAN.md 3zk) gibt es „+“ nur noch in der Leiste: Es kommt einmal direkt hinter die Desktops, an
        ihren Ort (in der Anzeige-VM stand es allein am linken Rand, die Desktops in der Mitte). Danach bleibt, wie
        man es stellt."""
        el = [{"name": "fenster", "ort": "links"}, {"name": "favoriten", "ort": "mitte"},
              {"name": "desktops", "ort": "mitte"}, {"name": "uhr", "ort": "rechts"}]
        neu = L.angleichen({"form": "breit", "elemente": el, "fassung": 4})
        self.assertEqual(neu, {"form": "breit", "fassung": L.FASSUNG,
                               "elemente": [{"name": "favoriten", "ort": "mitte"}, {"name": "desktops", "ort": "mitte"},
                                            {"name": "fenster", "ort": "mitte"}, {"name": "uhr", "ort": "rechts"}]})
        self.assertEqual(el[0], {"name": "fenster", "ort": "links"})                    # Eingabe unverändert
        self.assertEqual(L.angleichen(neu), neu)
        self.assertEqual(L.pruefe(neu), neu)
        # Ausgeblendetes bleibt aus
        for aus in ({"desktops": "aus", "fenster": "links"}, {"desktops": "links", "fenster": "aus"}):
            liste = [{"name": n, "ort": o} for n, o in sorted(aus.items())]
            self.assertEqual(L.angleichen({"elemente": liste, "fassung": 4})["elemente"], liste)
        # Fehlt „+“ in der Liste, kommt es ebenso hinter die Desktops; Fassung 3 bekommt beides
        self.assertEqual(L.angleichen({"elemente": [{"name": "desktops", "ort": "rechts"}], "fassung": 4})["elemente"],
                         [{"name": "desktops", "ort": "rechts"}, {"name": "fenster", "ort": "rechts"}])
        self.assertEqual(
            L.angleichen({"elemente": [{"name": "fenster", "ort": "rechts"}, {"name": "adresse", "ort": "mitte"},
                                       {"name": "desktops", "ort": "links"}], "fassung": 3})["elemente"],
            [{"name": "adresse", "ort": "aus"}, {"name": "desktops", "ort": "links"}, {"name": "fenster", "ort": "links"}])

    def test_textform(self):
        liste = L.elemente_aus_text(" desktops:links, uhr : rechts ,energie:aus,")
        self.assertEqual(liste, [{"name": "desktops", "ort": "links"}, {"name": "uhr", "ort": "rechts"},
                                 {"name": "energie", "ort": "aus"}])
        self.assertEqual(L.elemente_als_text(liste), "desktops:links,uhr:rechts,energie:aus")
        # das frühere Suchfeld: fällt still weg (gespeicherte Einstellungen bleiben gültig)
        self.assertEqual(L.elemente_aus_text("suche:links,uhr:rechts"), [{"name": "uhr", "ort": "rechts"}])
        for bad in ("", ",", "uhr", "uhr:oben", "uhr:links,uhr:rechts", "x:links", "a" * 301, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                L.elemente_aus_text(bad)

    def test_altes_suchfeld_in_der_datei(self):
        alt = [{"name": "suche", "ort": "links"}] + [{"name": n, "ort": o} for n, o in L.STANDARD_ORTE.items()]
        self.assertEqual(len(alt), len(L.NAMEN) + 1)
        g = L.pruefe({"elemente": alt})
        self.assertNotIn("suche", [e["name"] for e in g["elemente"]])
        nach_ort = lambda elemente: {o: [e["name"] for e in elemente if e["ort"] == o] for o in L.ORTE}  # noqa: E731
        self.assertEqual(nach_ort(L.wirksam(g)["elemente"]), nach_ort(L.wirksam()["elemente"]))
        with self.assertRaises(ValueError):
            L.pruefe({"elemente": alt + [{"name": "suche", "ort": "aus"}]})   # doppelt
        # beide früheren Namen (Suchfeld bis 7.12., Fensterliste bis 10.12.) zugleich: fallen weg
        beide = alt + [{"name": "kacheln", "ort": "links"}]
        self.assertEqual([e["name"] for e in L.pruefe({"elemente": beide})["elemente"]], list(L.STANDARD_ORTE))
        with self.assertRaises(ValueError):
            L.pruefe({"elemente": beide + [{"name": "uhr", "ort": "aus"}]})   # zu viele Einträge

    def test_katalog(self):
        k = L.katalog()
        self.assertEqual([e["name"] for e in k["katalog"]], list(L.NAMEN))
        self.assertEqual(k["orte"], ["links", "mitte", "rechts", "aus"])
        self.assertEqual(k["farben"][:2], [{"name": "#000000", "titel": "Schwarz"}, {"name": "#ffffff", "titel": "Weiß"}])


class Zeitzone(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def link(self, ziel):
        p = os.path.join(self.tmp, "localtime")
        if os.path.lexists(p):
            os.unlink(p)
        os.symlink(ziel, p)
        return p

    def test_aus_dem_link(self):
        self.assertEqual(zeitzone_lokal(self.link("/usr/share/zoneinfo/Europe/Berlin")), "Europe/Berlin")
        # Etc/UTC (Debians Cloud-Image) heißt wie in der Liste der Zeitzonen "UTC"
        self.assertEqual(zeitzone_lokal(self.link("../usr/share/zoneinfo/Etc/UTC")), "UTC")
        self.assertEqual(zeitzone_lokal(self.link("/usr/share/zoneinfo/America/Argentina/Buenos_Aires")),
                         "America/Argentina/Buenos_Aires")
        for ziel in ("/usr/share/zoneinfo/../../etc/passwd", "/etc/irgendwas", "/usr/share/zoneinfo/",
                     "/usr/share/zoneinfo/Europe/Ber lin", "/usr/share/zoneinfo/a/b/c/d"):
            self.assertIsNone(zeitzone_lokal(self.link(ziel)), ziel)
        self.assertIsNone(zeitzone_lokal(os.path.join(self.tmp, "fehlt")))
        datei = os.path.join(self.tmp, "datei")
        open(datei, "w").close()
        self.assertIsNone(zeitzone_lokal(datei))           # kein Link


class MitEinstellungen(Base):
    def setUp(self):
        Base.setUp(self)
        self.tmp = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.e = Einstellungen(self.core, self.tmp, socket_pfad=os.path.join(self.tmp, "d.sock"), timeout=1)
        self.core.extra_state["leiste"] = self.e.leiste
        self.core.extra_state["uhr"] = self.e.uhr
        self.reg = commands.build(self.core, None, None, einstellungen=self.e)

    def gespeichert(self):
        with open(os.path.join(self.tmp, "einstellungen.json")) as f:
            return json.load(f)

    def test_setzen_speichert_nur_geaenderte_schluessel(self):
        v = self.core.version
        r = self.reg.call("leiste.setzen", {"farbe": "#1C1C1E", "datum": "aus", "sekunden": "an"})["ergebnis"]
        self.assertEqual((r["farbe"], r["datum"], r["sekunden"], r["form"]), ("#1c1c1e", False, True, "schwebend"))
        self.assertGreater(self.core.version, v)               # Leiste erfährt es sofort (Long-Poll)
        self.assertEqual(self.gespeichert()["leiste"], {"farbe": "#1c1c1e", "datum": False, "sekunden": True})
        self.reg.call("leiste.setzen", {"form": "breit"})       # Teiländerung: Rest bleibt
        self.assertEqual(self.gespeichert()["leiste"]["farbe"], "#1c1c1e")
        snap = self.core.snapshot()
        self.assertEqual((snap["leiste"]["form"], snap["leiste"]["farbe"]), ("breit", "#1c1c1e"))
        self.assertIn("zeitzone", snap["uhr"])
        # Neu laden (Neustart des Daemons): gleiche Einstellung
        e2 = Einstellungen(self.core, self.tmp)
        self.assertIsNone(e2.fehler)
        self.assertEqual(e2.leiste(), self.e.leiste())

    def test_elemente(self):
        r = self.reg.call("leiste.setzen", {"elemente": "energie:links,favoriten:aus"})["ergebnis"]
        self.assertTrue(L.elemente_als_text(r["elemente"]).startswith(
            "desktops:links,fenster:links,energie:links,layouts:aus,anpassen:aus,adresse:aus,favoriten:aus,"))
        self.assertNotIn("fassung", r)
        self.assertEqual(self.gespeichert()["leiste"]["fassung"], L.FASSUNG)   # Anordnung dieser Fassung
        self.assertIn({"name": "favoriten", "ort": "aus"}, r["elemente"])
        for bad in ({"elemente": "uhr:oben"}, {"elemente": "uhr"}, {"elemente": "uhr:links,uhr:aus"},
                    {"farbe": "rot"}, {"farbe": "#12345"}, {"form": "rund"}, {"datum": "ja"}, {}, {"x": 1}):
            with self.assertRaises(ApiError, msg=repr(bad)):
                self.reg.call("leiste.setzen", bad)
        self.assertEqual(self.gespeichert()["leiste"]["elemente"][0], {"name": "energie", "ort": "links"})

    def test_ausblenden(self):
        self.assertFalse(self.core.leiste_ausblenden)
        r = self.reg.call("leiste.setzen", {"ausblenden": "an"})["ergebnis"]
        self.assertTrue(r["ausblenden"])
        self.assertTrue(self.core.leiste_ausblenden)          # der Kern erfährt es sofort
        self.assertEqual(self.gespeichert()["leiste"], {"ausblenden": True})
        self.assertFalse(self.core.snapshot()["outputs"][0]["leiste_aus"])   # ohne cog ab Patch 0009: bleibt stehen
        self.assertFalse(self.e.zustand()["leiste"]["ausblenden_moeglich"])
        self.core.leiste_plus = True
        self.assertTrue(self.e.zustand()["leiste"]["ausblenden_moeglich"])
        self.reg.call("leiste.zuruecksetzen")
        self.assertFalse(self.core.leiste_ausblenden)
        # beim Start (gespeicherte Einstellung)
        self.reg.call("leiste.setzen", {"ausblenden": "an"})
        self.core.leiste_ausblenden = False
        Einstellungen(self.core, self.tmp).anwenden()
        self.assertTrue(self.core.leiste_ausblenden)

    def test_zuruecksetzen(self):
        self.reg.call("leiste.setzen", {"form": "breit"})
        v = self.core.version
        self.assertEqual(self.reg.call("leiste.zuruecksetzen")["ergebnis"], L.wirksam())
        self.assertNotIn("leiste", self.gespeichert())
        self.assertGreater(self.core.version, v)
        self.reg.call("leiste.zuruecksetzen")                  # zweimal: kein Fehler

    def test_kaputte_leiste_in_der_datei(self):
        for inhalt in ({"leiste": {"form": "rund"}}, {"leiste": {"elemente": [{"name": "x", "ort": "links"}]}},
                       {"leiste": []}):
            with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
                json.dump(inhalt, f)
            e = Einstellungen(self.core, self.tmp)
            self.assertIn("ungültig", e.fehler)
            self.assertEqual(e.leiste(), L.wirksam())          # Standard statt halber Einstellung

    def test_alte_anordnung_beim_laden(self):
        """Gespeichert vor der kleinen Ansicht (10.12., ältere Fassung): Die Leiste kommt mit der neuen Anordnung,
        Farbe und Form bleiben."""
        alt = [{"name": n, "ort": o} for n, o in (("desktops", "links"), ("layouts", "links"), ("fenster", "links"),
                                                  ("adresse", "mitte"), ("favoriten", "mitte"), ("uhr", "rechts"))]
        with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
            json.dump({"leiste": {"farbe": "#ffffff", "elemente": alt}}, f)
        e = Einstellungen(self.core, self.tmp)
        self.assertIsNone(e.fehler)
        self.assertEqual(e.leiste(), dict(L.wirksam(), farbe="#ffffff"))
        # Mit der Fassung von 8.12. (Fensterliste) ebenso
        with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
            json.dump({"leiste": {"farbe": "#ffffff", "elemente": alt + [{"name": "kacheln", "ort": "links"}],
                                  "fassung": 2}}, f)
        self.assertEqual(Einstellungen(self.core, self.tmp).leiste(), dict(L.wirksam(), farbe="#ffffff"))
        # Mit dieser Fassung bleibt die eigene Anordnung
        with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
            json.dump({"leiste": {"elemente": alt, "fassung": L.FASSUNG}}, f)
        w = Einstellungen(self.core, self.tmp).leiste()
        self.assertEqual([e["name"] for e in w["elemente"] if e["ort"] == "links"], ["desktops", "layouts", "fenster"])
        self.assertEqual([e["name"] for e in w["elemente"] if e["ort"] == "mitte"], ["adresse", "favoriten"])
        # Mit Fassung 3 (vor der Kopfleiste, 11.12.) auch, nur das aktive Fenster ist aus und „+“ direkt hinter den
        # Desktops (seit 22.12.)
        with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
            json.dump({"leiste": {"elemente": alt, "fassung": 3}}, f)
        w = Einstellungen(self.core, self.tmp).leiste()
        self.assertEqual([e["name"] for e in w["elemente"] if e["ort"] == "links"], ["desktops", "fenster", "layouts"])
        self.assertEqual([e["name"] for e in w["elemente"] if e["ort"] == "mitte"], ["favoriten"])
        self.assertEqual({e["name"]: e["ort"] for e in w["elemente"]}["adresse"], "aus")

    def test_zu_grosse_datei(self):
        with open(os.path.join(self.tmp, "einstellungen.json"), "w") as f:
            f.write(" " * 20000 + "{}")
        self.assertIn("größer", Einstellungen(self.core, self.tmp).fehler)

    def test_zustand_fuer_die_kachel(self):
        z = self.e.zustand()["leiste"]
        self.assertEqual(z["form"], "schwebend")
        self.assertEqual([k["name"] for k in z["katalog"]], list(L.NAMEN))
        self.assertTrue(z["farben"] and z["formen"] and z["orte"])

    def test_rollen(self):
        self.assertIn("leiste.setzen", EINSTELLUNGEN_BEFEHLE)
        self.assertIn("leiste.zuruecksetzen", EINSTELLUNGEN_BEFEHLE)
        self.assertNotIn("leiste.setzen", suche.BEFEHLE)       # die Such-Seite darf die Leiste nicht umbauen
        api = Api(self.core, None, self.reg, einstellungen=self.e)
        st, _ = api.handle("POST", "/api/befehle/leiste.setzen", {}, {"form": "breit"}, role="suche")
        self.assertEqual(st, 403)
        st, _ = api.handle("POST", "/api/befehle/leiste.setzen", {}, {"form": "breit"}, role="notizen")
        self.assertEqual(st, 403)
        st, d = api.handle("POST", "/api/befehle/leiste.setzen", {}, {"form": "breit"}, role="einstellungen")
        self.assertEqual((st, d["ergebnis"]["form"]), (200, "breit"))
        st, d = api.handle("GET", "/api/state", {}, None, role="shell")
        self.assertEqual((st, d["leiste"]["form"]), (200, "breit"))
        st, _ = api.handle("GET", "/api/state", {}, None, role="einstellungen")
        self.assertEqual(st, 403)                              # Zustand liest nur die Shell


if __name__ == "__main__":
    unittest.main()
