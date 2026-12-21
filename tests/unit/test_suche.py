import unittest

from onehumanity_os import suche as S

QUELLEN = {
    "kacheln": [{"id": "t1", "url": "https://www.debian.org/intro/", "aktiv": True},
                {"id": "t2", "url": "https://example.com/", "aktiv": False}],
    "favoriten": [{"nummer": 1, "typ": "kachel", "url": "https://wiki.debian.org/", "titel": "Debian-Wiki"},
                  {"nummer": 2, "typ": "raum", "name": "arbeit"}],
    "raeume": ["arbeit", "freizeit"],
}


def befehle(v):
    return [(x["befehl"], x["args"]) for x in v]


class Englisch(unittest.TestCase):
    """3zh (21.12.): Titel und Details auf Englisch; Namen, Adressen und Suchtext bleiben, deutsche Wörter finden weiter."""

    def test_feste_eintraege_alle_uebersetzt(self):
        self.assertEqual(set(S.SYSTEM_EN), {t for t, _s, _b, _a in S.SYSTEM})
        self.assertEqual(set(S.BEREICHE_EN), {b for _t, _s, b in S.EINSTELLUNGS_BEREICHE})
        self.assertEqual(set(S.TEXTE["en"]), set(S.TEXTE["de"]))
        for titel, _stich in S.SYSTEM_EN.values():
            self.assertNotRegex(titel, r"[äöüÄÖÜß]", titel)

    def test_englische_vorschlaege(self):
        v = S.vorschlaege("sound", {}, sprache="en")
        self.assertEqual(v[0]["titel"], "Settings: Sound")
        self.assertEqual(v[0]["detail"], "System command")
        self.assertEqual(v[-1]["titel"], "Search the App Store: sound")
        self.assertEqual(v[-2]["titel"], "Search the web: sound")
        self.assertEqual(S.vorschlaege("lautstärke", {}, sprache="en")[0]["titel"], "Settings: Sound")
        self.assertEqual(S.vorschlaege("debian.org", {}, sprache="en")[0]["titel"], "Open: debian.org")
        k = S.vorschlaege("", QUELLEN, sprache="en")
        self.assertIn({"art": "raum", "titel": "Load workspace: arbeit", "detail": "Replaces the open windows",
                       "befehl": "raum.laden", "args": {"name": "arbeit"}}, S.vorschlaege("arbeit", QUELLEN, sprache="en"))
        self.assertTrue(all(x["detail"] in ("Open window", "Open window (active)") for x in k if x["art"] == "kachel"))

    def test_speichern_und_entfernen_auch_englisch(self):
        v = S.vorschlaege("save abend", {}, sprache="en")
        self.assertEqual((v[0]["titel"], v[0]["befehl"], v[0]["args"]),
                         ("Save workspace: abend", "raum.speichern", {"name": "abend"}))
        v = S.vorschlaege("remove debian", QUELLEN, sprache="en")
        self.assertEqual((v[0]["titel"], v[0]["befehl"]), ("Remove favourite: Debian-Wiki", "favorit.entfernen"))
        self.assertEqual(S.vorschlaege("speichern abend", {})[0]["titel"], "Arbeitsraum speichern: abend")

    def test_ohne_sprache_deutsch(self):
        self.assertEqual(S.vorschlaege("ton", {})[0]["titel"], "Einstellungen: Ton")


class SpeichernMitLeerraum(unittest.TestCase):
    """Durchsicht 21.12.: „save“ oder „speichern“ mit Tab oder geschütztem Leerzeichen warf IndexError."""

    def test_tab_und_geschuetztes_leerzeichen(self):
        for anfrage in ("save\tabend", "speichern\u00a0abend", "sichern \t abend"):
            v = S.vorschlaege(anfrage, {"kacheln": []}, limit=8)
            self.assertEqual(v[0]["befehl"], "raum.speichern", anfrage)
            self.assertEqual(v[0]["args"], {"name": "abend"}, anfrage)


class KurzeAnfrage(unittest.TestCase):
    """21.12.: Mitten im Wort zählt in Stichwörtern erst ab drei Zeichen; „no“ fand über „anordnung“ alle
    Aufteilungen. Im Titel zählt es weiter („ti“ findet Notizen)."""

    def test_zwei_zeichen_nicht_mitten_im_stichwort(self):
        from onehumanity_os import apps as A
        q = {"kacheln": [], "apps": A.suchquellen()}
        titel = [v["titel"] for v in S.vorschlaege("no", q, limit=20)]
        self.assertEqual(titel[0], "Notizen")
        self.assertFalse([t for t in titel if t.startswith("Aufteilung")], titel)
        self.assertIn("Notizen", [v["titel"] for v in S.vorschlaege("ti", q, limit=20)])
        self.assertTrue([v for v in S.vorschlaege("ord", q, limit=40) if v["titel"].startswith("Aufteilung")])


class Symbole(unittest.TestCase):
    """Befund D8 (21.12.): Fenster mitgelieferter Apps und Apps tragen Farbe und Zeichen der App."""

    def test_fenster_und_apps_mit_symbol(self):
        from onehumanity_os import apps as A
        q = {"kacheln": [{"id": "n", "url": "notizen:", "art": "notizen", "aktiv": False,
                          "symbol": {"farbe": "#ffb800", "zeichen": "N"}},
                         {"id": "w", "url": "https://example.com/", "aktiv": True}],
             "apps": A.suchquellen()}
        v = {x["args"].get("id") or x["args"].get("name"): x for x in S.vorschlaege("n", q, limit=50)}
        self.assertEqual(v["n"]["symbol"], {"farbe": "#ffb800", "zeichen": "N"})
        self.assertNotIn("symbol", S.vorschlaege("example", q)[0])           # Website: kein App-Symbol
        self.assertEqual(v["notizen"]["symbol"], {"farbe": "#ffb800", "zeichen": "N"})


class Vorschlaege(unittest.TestCase):
    def test_app_mit_hinweis(self):
        """Seit 9.12. (PLAN.md 3m): Der App-Treffer trägt den Hinweis der App (was nach dem Schließen bleibt); die
        Seite zeigt ihn als eigene Zeile. Bis dahin zeigte die Leiste ihn nach dem Öffnen (state.meldung)."""
        from onehumanity_os import apps as A
        v = S.vorschlaege("dokument", dict(QUELLEN, apps=A.suchquellen()))
        app = [x for x in v if x["art"] == "app"]
        self.assertEqual((app[0]["args"], app[0]["hinweis"]), ({"name": "dokument"}, A.HINWEIS_CRYPTPAD))
        self.assertEqual([x["art"] for x in v if "hinweis" in x], ["app"] * len(app))   # nur App-Treffer
        app = [x for x in S.vorschlaege("karten", {"apps": A.suchquellen()}) if x["art"] == "app"]
        self.assertEqual(app[0]["args"], {"name": "karten"})
        self.assertNotIn("hinweis", app[0])

    def test_leer_zeigt_kacheln_und_favoriten_ohne_web(self):
        v = S.vorschlaege("", QUELLEN)
        self.assertEqual([x["art"] for x in v], ["kachel", "kachel", "favorit", "favorit"])

    def test_favorit_finden(self):
        v = S.vorschlaege("wiki", QUELLEN)
        self.assertEqual(v[0]["befehl"], "favorit.oeffnen")
        self.assertEqual(v[0]["args"], {"nummer": 1})
        self.assertEqual([x["art"] for x in v][-2:], ["web", "store"])

    def test_ohne_treffer_zuerst_die_websuche(self):
        # Findet die Suche nichts, wählt Enter den ersten Vorschlag: die Websuche, nicht den Store (10.12.)
        v = S.vorschlaege("qxzzy unbekannt", QUELLEN)
        self.assertEqual([x["art"] for x in v], ["web", "store"])
        self.assertEqual(v[0]["args"]["url"], "https://duckduckgo.com/?q=qxzzy+unbekannt")

    def test_offene_kachel_finden(self):
        v = S.vorschlaege("debian.org", QUELLEN)
        self.assertIn(("kachel.zeigen", {"id": "t1"}), befehle(v))

    def test_adresse_zuerst(self):
        v = S.vorschlaege("example.org/x", QUELLEN)
        self.assertEqual(befehle(v)[0], ("kachel.oeffnen", {"url": "https://example.org/x"}))

    def test_websuche_duckduckgo_kodiert(self):
        v = S.vorschlaege("a&b c", QUELLEN)
        web = [x for x in v if x["art"] == "web"]
        self.assertEqual(web[0]["args"]["url"], "https://duckduckgo.com/?q=a%26b+c")

    def test_systembefehl_finden(self):
        v = S.vorschlaege("viertel", QUELLEN)
        self.assertEqual(befehle(v)[0], ("layout.setzen", {"name": "quarters"}))

    def test_einstellungsbereiche_direkt(self):
        from onehumanity_os.einstellungen import BEREICHE
        # jeder Bereich der Einstellungen genau einmal, mit dem Namen, den einstellungen.oeffnen annimmt
        self.assertEqual([b for _t, _s, b in S.EINSTELLUNGS_BEREICHE], list(BEREICHE))
        for anfrage, bereich in (("wlan", "netz"), ("bluetooth", "bluetooth"), ("lautstärke", "ton"),
                                 ("sperrbildschirm", "sperre"), ("zeitzone", "sprache"), ("akku", "energie"),
                                 ("leiste oben", "leiste"), ("position", "leiste"), ("leiste links", "leiste"),
                                 ("leiste rechts", "leiste"), ("senkrecht", "leiste")):
            v = S.vorschlaege(anfrage, QUELLEN)
            self.assertEqual(befehle(v)[0], ("einstellungen.oeffnen", {"bereich": bereich}), anfrage)
        self.assertNotIn("einstellungen.oeffnen", [x["befehl"] for x in S.vorschlaege("", QUELLEN)])

    def test_sperren(self):
        # "sperren" sperrt sofort; der Bereich der Einstellungen kommt gleich danach
        for anfrage in ("sperr", "sperren", "lock"):
            v = befehle(S.vorschlaege(anfrage, QUELLEN))
            self.assertEqual(v[0], ("sperre.sperren", {}), anfrage)
        self.assertIn(("einstellungen.oeffnen", {"bereich": "sperre"}), befehle(S.vorschlaege("sperren", QUELLEN)))

    def test_raum_laden_nur_mit_eingabe(self):
        self.assertNotIn("raum", [x["art"] for x in S.vorschlaege("", QUELLEN)])
        self.assertIn(("raum.laden", {"name": "freizeit"}), befehle(S.vorschlaege("frei", QUELLEN)))

    def test_ungueltige_schemata_sind_keine_adresse(self):
        for a in ("javascript:alert(1)", "file:///etc/passwd", "data:text/html,x", "about:blank",
                  "ftp://example.org/", "http://127.0.0.1:7777/"):
            v = S.vorschlaege(a, QUELLEN, api_port=7777)
            self.assertNotIn("adresse", [x["art"] for x in v], a)
            # Websuche bleibt erlaubt: die Eingabe landet nur als Suchtext in der https-Adresse
            web = [x for x in v if x["art"] == "web"]
            self.assertTrue(web[0]["args"]["url"].startswith("https://duckduckgo.com/?q="))

    def test_hoechstens_acht(self):
        viele = {"kacheln": [{"id": "t%d" % i, "url": "https://x%d.example/" % i} for i in range(20)]}
        self.assertEqual(len(S.vorschlaege("x", viele)), S.MAX_TREFFER)
        self.assertEqual(len(S.vorschlaege("", viele)), S.MAX_TREFFER)

    def test_speichern(self):
        v = S.vorschlaege("speichern projekt-x", QUELLEN)
        self.assertEqual(befehle(v)[0], ("raum.speichern", {"name": "projekt-x"}))
        v = S.vorschlaege("speichern ../x", QUELLEN)
        self.assertEqual(v[0]["art"], "hinweis")
        self.assertIsNone(v[0]["befehl"])

    def test_favorit_entfernen(self):
        v = S.vorschlaege("entfernen wiki", QUELLEN)
        self.assertEqual(befehle(v)[0], ("favorit.entfernen", {"nummer": 1}))

    def test_alle_befehle_erlaubt(self):
        for a in ("", "wiki", "debian.org", "viertel", "frei", "speichern x", "entfernen", "a b"):
            for x in S.vorschlaege(a, QUELLEN):
                if x["befehl"]:
                    self.assertIn(x["befehl"], S.BEFEHLE, x)

    def test_leer_ohne_quellen_keine_zeile(self):
        # Keine Erklärzeile, die wie ein Treffer aussieht (PLAN.md 3zf): ohne Eingabe nur, was es wirklich gibt
        self.assertEqual(S.vorschlaege("", {}), [])
        self.assertEqual(S.vorschlaege("   ", {}), [])
        self.assertTrue(S.vorschlaege("", QUELLEN))

    def test_kein_text(self):
        with self.assertRaises(ValueError):
            S.vorschlaege(None, QUELLEN)


if __name__ == "__main__":
    unittest.main()
