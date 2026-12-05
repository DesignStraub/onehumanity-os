"""App-Pakete (A1): Manifest, CSP, SVG, Namen und sicheres Entpacken – mit bösartigen Archiven (Pflicht).

Die Archive entstehen im Test: mit zipfile, und für alles, was zipfile nicht schreibt (Nullzeichen im Namen,
Verschlüsselt-Flag, anderer Name im lokalen Kopf, überlappende Einträge, verbogenes Ende), mit roh_zip().
Jede Ablehnung prüft den Grund in der Meldung und dass danach nichts im App-Ordner liegt.
"""
import hashlib
import io
import json
import os
import stat
import struct
import tempfile
import unittest
import warnings
import zipfile
import zlib

from onehumanity_os import apppaket as P

MB = P.MB
MANIFEST = {"name": "Test-App", "symbol": "symbol.svg", "version": "1.0.0", "domains": ["api.example.org"]}
SYMBOL = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><rect width="1" height="1"/></svg>'
INDEX = (b'<!DOCTYPE html>\n<html lang="de"><head><meta charset="utf-8"><title>T</title>'
         b'<script src="app.js"></script></head><body><p>\xc3\xa4</p></body></html>\n')
APP_JS = b"document.title = 'ok';\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
META = '<meta http-equiv="Content-Security-Policy" content="%s">'


def mf(**aenderung):
    return json.dumps(dict(MANIFEST, **aenderung)).encode("utf-8")


def dateien(manifest=None, ohne=(), dazu=()):
    """Ein gültiges Paket als Liste (name, bytes); manifest ändert Schlüssel, ohne lässt Dateien weg."""
    liste = [("onehumanity.json", mf(**(manifest or {}))), ("index.html", INDEX), ("app.js", APP_JS),
             ("symbol.svg", SYMBOL)]
    return [d for d in liste if d[0] not in ohne] + list(dazu)


def zip_aus(liste, methode=zipfile.ZIP_DEFLATED, kommentar=b""):
    puffer = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")              # doppelte Namen schreibt zipfile nur mit Warnung
        with zipfile.ZipFile(puffer, "w", methode) as zf:
            for name, daten in liste:
                zf.writestr(name, daten)
            zf.comment = kommentar
    return puffer.getvalue()


def roh_zip(eintraege, ende=None):
    """Baut ein ZIP von Hand. Eintrag (dict): name (bytes), daten, flags, methode (0 oder 8), attr (external_attr),
    lokal_name (anderer Name im lokalen Kopf), kopf_von (Index: das Inhaltsverzeichnis zeigt auf den lokalen Kopf
    eines anderen Eintrags), offset (Kopf-Position im Inhaltsverzeichnis), zentral_groesse (andere Größe im
    Inhaltsverzeichnis). ende: anzahl, disk, davor (Bytes zwischen Inhaltsverzeichnis und Ende)."""
    lokal = b""
    koepfe = []
    for e in eintraege:
        daten = e.get("daten", b"")
        methode = e.get("methode", 0)
        if methode == 8:
            c = zlib.compressobj(9, zlib.DEFLATED, -15)
            gepackt = c.compress(daten) + c.flush()
        else:
            gepackt = daten
        crc = zlib.crc32(daten) & 0xFFFFFFFF
        lname = e.get("lokal_name", e["name"])
        koepfe.append((len(lokal), crc, len(gepackt), len(daten), methode))
        lokal += struct.pack("<4s5H3L2H", b"PK\x03\x04", 20, e.get("flags", 0), methode, 0, 33,
                             crc, len(gepackt), len(daten), len(lname), 0) + lname + gepackt
    zentral = b""
    for e, (offset, crc, gepackt, groesse, methode) in zip(eintraege, koepfe):
        if "kopf_von" in e:
            offset = koepfe[e["kopf_von"]][0]
        offset = e.get("offset", offset)
        if "zentral_groesse" in e:
            gepackt = groesse = e["zentral_groesse"]
        zentral += struct.pack("<4s4B4HL2L5H2L", b"PK\x01\x02", 20, 3, 20, 0, e.get("flags", 0), methode, 0, 33,
                               crc, gepackt, groesse, len(e["name"]), 0, 0, 0, 0,
                               e.get("attr", (stat.S_IFREG | 0o644) << 16), offset) + e["name"]
    ende = dict({"anzahl": len(eintraege), "disk": 0, "davor": b""}, **(ende or {}))
    return (lokal + zentral + ende["davor"]
            + struct.pack("<4s4H2LH", b"PK\x05\x06", ende["disk"], 0, ende["anzahl"], ende["anzahl"],
                          len(zentral), len(lokal), 0))


def roh(liste):
    return [{"name": n.encode("ascii"), "daten": d} for n, d in liste]


class TestManifest(unittest.TestCase):
    def ok(self, **aenderung):
        return P.pruefe_manifest(mf(**aenderung))

    def nein(self, roh_oder_aenderung, teil):
        roh_daten = roh_oder_aenderung if isinstance(roh_oder_aenderung, bytes) else mf(**roh_oder_aenderung)
        with self.assertRaises(P.PaketFehler) as ctx:
            P.pruefe_manifest(roh_daten)
        self.assertIn(teil, str(ctx.exception))

    def test_standardwerte(self):
        self.assertEqual(self.ok(), {"name": "Test-App", "symbol": "symbol.svg", "version": "1.0.0",
                                     "domains": ["api.example.org"], "start": "index.html", "wasm": False})

    def test_alle_schluessel(self):
        m = self.ok(start="app/start.htm", wasm=True)
        self.assertEqual((m["start"], m["wasm"]), ("app/start.htm", True))

    def test_schluessel(self):
        self.nein({"farbe": "rot"}, "unbekannte Schlüssel: farbe")
        self.nein(json.dumps({"name": "x", "symbol": "s.png", "version": "1"}).encode(), "fehlende Schlüssel: domains")
        self.nein(b'{"name": "a", "name": "b", "symbol": "s.png", "version": "1", "domains": []}', "doppelter Schlüssel")

    def test_kaputte_dateien(self):
        self.nein(b"{name: 1}", "ungültiges JSON")
        self.nein(b'{"name": "\xff"}', "UTF-8")
        self.nein(b"[]", "Objekt erwartet")
        self.nein(b" " * (P.MAX_MANIFEST + 1), "zu groß")
        with self.assertRaises(P.PaketFehler):               # RecursionError oder "Objekt erwartet", nie ein Absturz
            P.pruefe_manifest(b"[" * 8000 + b"]" * 8000)
        with self.assertRaises(P.PaketFehler) as ctx:
            P.pruefe_manifest("kein bytes")
        self.assertIn("Bytes erwartet", str(ctx.exception))

    def test_name(self):
        self.assertEqual(self.ok(name="Bildbearbeitung Ü")["name"], "Bildbearbeitung Ü")
        for schlecht, teil in (("", "Text erwartet"), ("  ", "Text erwartet"), (5, "Text erwartet"),
                               ("x" * 41, "höchstens 40"), (" a", "Leerraum"), ("a ", "Leerraum"),
                               ("a\x07b", "Steuer"), ("ab\u202ecd", "Steuer"), ("a\u00a0b", "Steuer")):
            with self.subTest(name=schlecht):
                self.nein({"name": schlecht}, teil)

    def test_version(self):
        for gut in ("1", "1.0.0", "2024.05.01", "1.0.0-beta.1", "1.0.0+build.5", "A" * 32):
            self.assertEqual(self.ok(version=gut)["version"], gut)
        for schlecht in ("", "1.0\n", "../x", ".1", "1.", "-1", "1.0/2", "1 0", "A" * 33, 1, None, "1.0\u0301"):
            with self.subTest(version=schlecht):
                self.nein({"version": schlecht}, "version")

    def test_domains(self):
        m = self.ok(domains=["API.Example.org", "xn--mnchen-3ya.de", "a-b.c-d.example"])
        self.assertEqual(m["domains"], ["api.example.org", "xn--mnchen-3ya.de", "a-b.c-d.example"])
        self.assertEqual(self.ok(domains=[])["domains"], [])
        for schlecht, teil in (("127.0.0.1", "IP-Adressen"), ("example.123", "IP-Adressen"),
                               ("localhost", "ungültiger Hostname"), ("app.localhost", "localhost"),
                               ("*.example.org", "ungültiger Hostname"), ("example.org:443", "ungültiger Hostname"),
                               ("https://example.org", "ungültiger Hostname"), ("example.org.", "ungültiger Hostname"),
                               ("a..example.org", "ungültiger Hostname"), ("-a.example.org", "ungültiger Hostname"),
                               ("a-.example.org", "ungültiger Hostname"), ("a" * 64 + ".org", "ungültiger Hostname"),
                               ("[::1]", "ungültiger Hostname"), ("\u212aexample.org", "ASCII"), (5, "ASCII")):
            with self.subTest(domain=schlecht):
                self.nein({"domains": [schlecht]}, teil)
        self.nein({"domains": ["a.example.org", "A.example.org"]}, "doppelt")
        self.nein({"domains": ["d%d.example.org" % i for i in range(33)]}, "höchstens 32")
        self.nein({"domains": "api.example.org"}, "Liste")

    def test_symbol_und_start(self):
        self.assertEqual(self.ok(symbol="bilder/icon.PNG")["symbol"], "bilder/icon.PNG")
        self.ok(symbol="icon.webp")
        for schlecht, teil in (("icon.gif", "nur .png"), ("../icon.png", ". oder .."), ("/icon.png", "absolut"),
                               (5, "als Text")):
            with self.subTest(symbol=schlecht):
                self.nein({"symbol": schlecht}, teil)
        for schlecht, teil in (("start.js", "nur .html"), ("a/../start.html", ". oder .."), ("", "Pfad fehlt")):
            with self.subTest(start=schlecht):
                self.nein({"start": schlecht}, teil)

    def test_wasm(self):
        for schlecht in ("ja", 1, None):
            with self.subTest(wasm=schlecht):
                self.nein({"wasm": schlecht}, "true oder false")


class TestCsp(unittest.TestCase):
    def test_ohne_domains(self):
        self.assertEqual(
            P.csp(P.pruefe_manifest(mf(domains=[]))),
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "media-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' data: blob:; "
            "worker-src 'self'; manifest-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'self'; "
            "form-action 'self'")

    def test_domains_und_wasm(self):
        c = P.csp(P.pruefe_manifest(mf(domains=["api.example.org", "cdn.example.org"], wasm=True)))
        self.assertIn("script-src 'self' 'wasm-unsafe-eval';", c)
        self.assertIn("connect-src 'self' data: blob: https://api.example.org https://cdn.example.org "
                      "wss://api.example.org wss://cdn.example.org;", c)
        self.assertIn("img-src 'self' data: blob: https://api.example.org https://cdn.example.org;", c)
        for teil in c.split("; "):
            if teil.split()[0] in ("default-src", "script-src", "style-src", "worker-src", "frame-src",
                                   "object-src", "base-uri", "form-action", "manifest-src"):
                self.assertNotIn("example.org", teil)     # fremde Domains nie für Code, Stile, Frames, Formulare


class TestInhaltsfilter(unittest.TestCase):
    """Regeln für cog --content-filter: zuerst alles über http(s) und ws(s) sperren, dann je Domain https und wss
    wieder frei (ignore-previous-rules). Die Wirkung (auch auf die Navigation der Seite) prüft test_a2 in der VM."""

    def test_ohne_domains(self):
        self.assertEqual(json.loads(P.inhaltsfilter(P.pruefe_manifest(mf(domains=[])))), [
            {"trigger": {"url-filter": "^https?:"}, "action": {"type": "block"}},
            {"trigger": {"url-filter": "^wss?:"}, "action": {"type": "block"}}])

    def test_domains(self):
        r = json.loads(P.inhaltsfilter(P.pruefe_manifest(mf(domains=["API.example.org", "xn--mnchen-3ya.de",
                                                                       "cdn-1.example.org"]))))
        self.assertEqual([x["action"]["type"] for x in r], ["block"] * 2 + ["ignore-previous-rules"] * 6)
        self.assertEqual([x["trigger"] for x in r[2:]], [
            {"url-filter": "^https://api\\.example\\.org/"}, {"url-filter": "^wss://api\\.example\\.org/"},
            {"url-filter": "^https://xn--mnchen-3ya\\.de/"}, {"url-filter": "^wss://xn--mnchen-3ya\\.de/"},
            {"url-filter": "^https://cdn-1\\.example\\.org/"}, {"url-filter": "^wss://cdn-1\\.example\\.org/"}])
        for x in r[2:]:
            muster = x["trigger"]["url-filter"]
            # nur ^, Schema, maskierte Punkte und der Schrägstrich danach: kein „|“, keine Klassen, kein Port
            self.assertRegex(muster, r"^\^(https|wss)://([a-z0-9-]+\\\.)+[a-z0-9-]+/$")

    def test_hoechstzahl(self):
        r = json.loads(P.inhaltsfilter(P.pruefe_manifest(mf(domains=["d%d.example.org" % i
                                                                       for i in range(P.MAX_DOMAINS)]))))
        self.assertEqual(len(r), 2 + 2 * P.MAX_DOMAINS)


class TestCspEinsetzen(unittest.TestCase):
    R = "default-src 'none'"
    M = (META % R).encode()
    BOM = b"\xef\xbb\xbf"

    def setze(self, html):
        return P.csp_einsetzen(html, self.R)

    def test_nach_doctype(self):
        self.assertEqual(self.setze(b"<!DOCTYPE html><html></html>"), self.BOM + b"<!DOCTYPE html>" + self.M + b"<html></html>")

    def test_leerraum_und_schreibweise(self):
        self.assertEqual(self.setze(b"\n  <!doctype html>\n<p>"), self.BOM + b"\n  <!doctype html>" + self.M + b"\n<p>")
        self.assertEqual(self.setze(b"<!DoCtYpE html>x"), self.BOM + b"<!DoCtYpE html>" + self.M + b"x")

    def test_ohne_doctype_ganz_vorn(self):
        self.assertEqual(self.setze(b"<html><script>1</script>"), self.BOM + self.M + b"<html><script>1</script>")
        self.assertEqual(self.setze(b""), self.BOM + self.M)

    def test_kommentare_werden_nicht_uebersprungen(self):
        # "<!-->" ist für den Browser schon ein ganzer Kommentar: das Script danach muss hinter der CSP stehen
        for html in (b"<!--><script>alert(1)</script>-->", b"<!-- x --><!DOCTYPE html><script>1</script>"):
            self.assertEqual(self.setze(html), self.BOM + self.M + html)

    def test_doctype_endet_beim_ersten_groesser_als(self):
        html = b'<!DOCTYPE html "><script>1</script>">'
        self.assertEqual(self.setze(html), self.BOM + b'<!DOCTYPE html ">' + self.M + b'<script>1</script>">')
        self.assertEqual(self.setze(b"<!DOCTYPE html"), self.BOM + self.M + b"<!DOCTYPE html")

    def test_genau_ein_bom(self):
        self.assertEqual(self.setze(self.BOM + b"<!DOCTYPE html>x"), self.BOM + b"<!DOCTYPE html>" + self.M + b"x")

    def test_nur_utf8(self):
        for daten in (b"<p>\xe4</p>", "<p>ä</p>".encode("utf-16")):
            with self.assertRaises(P.PaketFehler) as ctx:
                self.setze(daten)
            self.assertIn("UTF-8", str(ctx.exception))


SVG_KOPF = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            'xmlns:h="http://www.w3.org/1999/xhtml">%s</svg>')
GUTES_SVG = b'''<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
     xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
     xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" viewBox="0 0 10 10">
  <sodipodi:namedview inkscape:zoom="1"/>
  <style>.a { fill: #f00 }</style>
  <defs><circle id="c" r="2"/></defs>
  <use href="#c" x="5" y="5" class="a"/>
  <use xlink:href="#c"/>
  <image width="1" height="1" href="data:image/png;base64,iVBORw0KGgo="/>
  <a href="hilfe.html"><text>Hilfe &amp; mehr</text></a>
  <rect width="1" height="1"><animate attributeName="opacity" from="0" to="1" dur="1s"/></rect>
  <!-- Kommentar <script> -->
  <text><![CDATA[ 1 < 2 ]]></text>
</svg>'''


class TestSvg(unittest.TestCase):
    def nein(self, daten, teil):
        with self.assertRaises(P.PaketFehler) as ctx:
            P.svg_pruefen(daten, "bild.svg")
        self.assertIn(teil, str(ctx.exception))

    def test_gutes_svg(self):
        P.svg_pruefen(GUTES_SVG)
        P.svg_pruefen(SYMBOL)
        P.svg_pruefen(b"\xef\xbb\xbf" + SYMBOL)

    def test_aktive_inhalte(self):
        for inhalt, teil in (
                ("<script>alert(1)</script>", "<script>"),
                ("<SCRIPT>alert(1)</SCRIPT>", "<SCRIPT>"),
                ("<foreignObject><h:div/></foreignObject>", "<foreignObject>"),
                ("<h:script>alert(1)</h:script>", "<script>"),
                ('<h:img src="x"/>', "<img>"),
                ("<handler/>", "<handler>"),
                ('<rect onload="alert(1)"/>', "onload"),
                ('<rect ONLOAD="alert(1)"/>', "ONLOAD"),
                ('<a href="javascript:alert(1)"><text>x</text></a>', "Schema"),
                ('<a xlink:href="javascript:alert(1)"/>', "Schema"),
                ('<a href="java&#9;script:alert(1)"/>', "Schema"),
                ('<a href="&#106;avascript:alert(1)"/>', "Schema"),
                ('<a href=" JavaScript:alert(1)"/>', "Schema"),
                ('<image href="https://fremd.example/x.png"/>', "Schema"),
                ('<a href="data:text/html,&lt;script&gt;alert(1)&lt;/script&gt;"/>', "Schema"),
                ('<image href="data:image/svg+xml;base64,PHN2Zz4="/>', "Schema"),
                ('<a><set attributeName="href" to="javascript:alert(1)"/></a>', "Animation"),
                ('<a><animate attributeName="xlink:href" values="javascript:alert(1)"/></a>', "Animation"),
                ('<rect><set attributeName="onclick" to="alert(1)"/></rect>', "Animation"),
                ('<rect xml:base="javascript:alert(1)//"/>', "xml:base")):
            with self.subTest(inhalt=inhalt):
                self.nein((SVG_KOPF % inhalt).encode("utf-8"), teil)

    def test_dtd_anweisungen_kodierung(self):
        lol = (b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "aaaaaaaaaa">'
               b'<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]>'
               b'<svg xmlns="http://www.w3.org/2000/svg"><text>&b;</text></svg>')
        self.nein(lol, "DTD")
        self.nein(b'<!DOCTYPE svg SYSTEM "x.dtd"><svg xmlns="http://www.w3.org/2000/svg">&nbsp;</svg>', "Entities")
        self.nein(b'<?xml version="1.0"?><?xml-stylesheet type="text/xsl" href="x.xsl"?>'
                  b'<svg xmlns="http://www.w3.org/2000/svg"/>', "Verarbeitungsanweisungen")
        self.nein(b'<svg xmlns="http://www.w3.org/2000/svg"><?php echo 1 ?></svg>', "Verarbeitungsanweisungen")
        self.nein(b'<?xml version="1.0" encoding="ISO-8859-1"?><svg xmlns="http://www.w3.org/2000/svg"/>', "UTF-8")
        self.nein(b'<?xml version="1.0" encoding="UTF-16"?><svg xmlns="http://www.w3.org/2000/svg"/>', "UTF-8")
        self.nein('<svg xmlns="http://www.w3.org/2000/svg"/>'.encode("utf-16"), "UTF-8")

    def test_kein_svg(self):
        self.nein(b'<html xmlns="http://www.w3.org/1999/xhtml"/>', "kein <svg>")
        self.nein(b"<svg/>", "kein <svg>")
        self.nein(b'<svg xmlns="http://www.w3.org/2000/svg"><g></svg>', "kein gültiges SVG")
        self.nein(b"", "kein gültiges SVG")
        self.nein(b'<svg xmlns="http://www.w3.org/2000/svg"><x:y/></svg>', "kein gültiges SVG")


class TestPfad(unittest.TestCase):
    def test_gut(self):
        for name in ("index.html", "a/b/c.png", "Bild (1).png", "x~y+z@1.js", "[a]!$&',;=.txt", "a b.css",
                     ".well-known/x.json", "/".join(["d"] * 15) + "/x.js", "x" * 255):
            self.assertEqual(P.pruefe_pfad(name, "t"), name.split("/"))

    def test_schlecht(self):
        for name, teil in (("", "Pfad fehlt"), (None, "Pfad fehlt"), ("/x.html", "absolut"),
                           ("../x.html", ". oder .."), ("a/../../x.html", ". oder .."), ("a/./x.html", ". oder .."),
                           ("a//x.html", "leerer Teil"), ("a/", "leerer Teil"), ("a\\..\\x.html", "Backslash"),
                           ("x\x01.html", "unzulässige"), ("x\n.html", "unzulässige"), ("x\x7f.html", "unzulässige"),
                           ("ü.html", "unzulässige"), ("x\u202e.html", "unzulässige"), ("C:x.html", "unzulässige"),
                           ("a?.html", "unzulässige"), ("a#.html", "unzulässige"), ("a%2e.html", "unzulässige"),
                           ("a*.html", "unzulässige"), ('a".html', "unzulässige"), ("a<.html", "unzulässige"),
                           ("a>.html", "unzulässige"), ("a|.html", "unzulässige"), (" a.html", "unzulässige"),
                           ("a.html ", "unzulässige"), ("a/ b/c.html", "unzulässige"),
                           ("/".join(["d"] * 17), "zu tief"), ("x" * 256, "Name zu lang"),
                           (("x" * 250 + "/") * 5 + "y.js", "Pfad zu lang")):
            with self.subTest(name=name):
                with self.assertRaises(P.PaketFehler) as ctx:
                    P.pruefe_pfad(name, "t")
                self.assertIn(teil, str(ctx.exception))
        self.assertEqual(len(P.pruefe_pfad("/".join(["d"] * 16), "t")), 16)


class TestRepoKennungVersion(unittest.TestCase):
    def test_repo_teile(self):
        for text in ("besitzer/repo", " besitzer/repo ", "besitzer/repo/", "besitzer/repo.git",
                     "https://github.com/besitzer/repo", "https://github.com/besitzer/repo.git",
                     "https://www.github.com/besitzer/repo/releases/tag/v1",
                     "https://github.com/besitzer/repo?tab=readme#x", "HTTPS://GitHub.com/besitzer/repo"):
            with self.subTest(text=text):
                self.assertEqual(P.repo_teile(text), ("besitzer", "repo"))
        self.assertEqual(P.repo_teile("Mein-Name/mein_repo.v2"), ("Mein-Name", "mein_repo.v2"))
        for text in ("besitzer", "a/b/c", "http://github.com/a/b", "https://gitlab.com/a/b", "https://github.com/a",
                     "https://user@github.com/a/b", "https://github.com:8443/a/b", "https://github.com:x/a/b",
                     "-a/b", "a-/b", "a/..", "a/.", "a/.git", "a/b c", "a b/c", "ä/b", 5, None, "a/" + "b" * 301):
            with self.subTest(text=text):
                with self.assertRaises(P.PaketFehler):
                    P.repo_teile(text)

    def test_kennung(self):
        self.assertEqual(P.kennung("Besitzer", "Mein.Repo_2"), "besitzer-mein-repo-2")
        self.assertEqual(P.kennung("a", "b--c"), "a-b-c")
        lang = P.kennung("b" * 39, "r" * 100)
        self.assertEqual(len(lang), 63)
        self.assertIsNotNone(__import__("re").fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", lang))
        self.assertNotEqual(lang, P.kennung("b" * 39, "r" * 99 + "s"))
        self.assertEqual(lang, P.kennung("B" * 39, "R" * 100))      # GitHub unterscheidet nicht nach Groß/Klein

    def test_version_aus_tag(self):
        for tag, version in (("v1.2.0", "1.2.0"), ("V2", "2"), ("1.0", "1.0"), ("v", "v"), ("release-1", "release-1")):
            self.assertEqual(P.version_aus_tag(tag), version)
        with self.assertRaises(P.PaketFehler):
            P.version_aus_tag(None)

    def test_sha256_aus_digest(self):
        self.assertEqual(P.sha256_aus_digest("sha256:" + "ab" * 32), "ab" * 32)
        self.assertEqual(P.sha256_aus_digest("sha256:" + "AB" * 32), "ab" * 32)
        for schlecht in ("sha512:" + "ab" * 64, "SHA256:" + "ab" * 32, "sha256:xyz", "ab" * 32, None, ""):
            with self.subTest(digest=schlecht):
                with self.assertRaises(P.PaketFehler):
                    P.sha256_aus_digest(schlecht)


class Basis(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.ordner = os.path.join(self.tmp, "apps", "besitzer-repo")

    def entpacken(self, daten, **kw):
        pfad = os.path.join(self.tmp, P.PAKET_DATEI)
        with open(pfad, "wb") as f:
            f.write(daten)
        summe = kw.pop("sha256", hashlib.sha256(daten).hexdigest())
        return P.entpacken(pfad, self.ordner, summe, **kw)

    def abgelehnt(self, daten, teil, leer=True, **kw):
        with self.assertRaises(P.PaketFehler) as ctx:
            self.entpacken(daten, **kw)
        self.assertIn(teil, str(ctx.exception))
        if leer and os.path.isdir(self.ordner):
            self.assertEqual(os.listdir(self.ordner), [], "nach einer Ablehnung darf nichts übrig sein")
        return str(ctx.exception)

    def dateiliste(self, ziel):
        alle = []
        for wurzel, _ordner, namen in os.walk(ziel):
            alle += [os.path.relpath(os.path.join(wurzel, n), ziel) for n in namen]
        return sorted(alle)

    def lies(self, *teile):
        with open(os.path.join(self.ordner, *teile), "rb") as f:
            return f.read()


class TestEntpacken(Basis):
    def test_gueltiges_paket(self):
        erg = self.entpacken(zip_aus(dateien(dazu=[("sub/", b""), ("sub/seite.htm", b"<p>Seite</p>"),
                                                   ("ANDERS.HTML", b"<!doctype html><p>"), ("bild.png", PNG)])))
        ziel = os.path.join(self.ordner, "1.0.0")
        self.assertEqual(erg["pfad"], ziel)
        self.assertEqual(erg["manifest"], P.pruefe_manifest(mf()))
        self.assertEqual(os.listdir(self.ordner), ["1.0.0"])                  # kein Zwischenordner übrig
        self.assertEqual(self.dateiliste(ziel), ["ANDERS.HTML", "app.js", "bild.png", "index.html",
                                                 "onehumanity.json", "sub/seite.htm", "symbol.svg"])
        self.assertEqual(erg["dateien"], 7)
        meta = (META % erg["csp"]).encode()
        self.assertEqual(self.lies("1.0.0", "index.html"),
                         b"\xef\xbb\xbf<!DOCTYPE html>" + meta + INDEX[len(b"<!DOCTYPE html>"):])
        self.assertEqual(self.lies("1.0.0", "sub", "seite.htm"), b"\xef\xbb\xbf" + meta + b"<p>Seite</p>")
        self.assertEqual(self.lies("1.0.0", "ANDERS.HTML"), b"\xef\xbb\xbf<!doctype html>" + meta + b"<p>")
        self.assertEqual(self.lies("1.0.0", "app.js"), APP_JS)
        self.assertEqual(self.lies("1.0.0", "symbol.svg"), SYMBOL)
        self.assertEqual(erg["bytes"], sum(os.path.getsize(os.path.join(ziel, n)) for n in self.dateiliste(ziel)))
        for wurzel, _ordner, namen in os.walk(ziel):                         # Rechte aus dem Archiv gelten nie
            self.assertEqual(stat.S_IMODE(os.stat(wurzel).st_mode), 0o700)
            for n in namen:
                self.assertEqual(stat.S_IMODE(os.lstat(os.path.join(wurzel, n)).st_mode), 0o400)

    def test_roh_builder_gueltig(self):
        # Gegenprobe: die von Hand gebauten Archive sind gültig, Ablehnungen unten kommen vom bösen Eintrag
        erg = self.entpacken(roh_zip(roh(dateien())))
        self.assertEqual(erg["dateien"], 4)
        erg = self.entpacken(roh_zip([dict(e, methode=8) for e in roh(dateien(manifest={"version": "2"}))]))
        self.assertEqual(erg["manifest"]["version"], "2")

    def test_kommentar_und_grossbuchstaben_pruefsumme(self):
        daten = zip_aus(dateien(), kommentar=b"PK kein Ende " * 3)
        self.entpacken(daten, sha256=hashlib.sha256(daten).hexdigest().upper())

    def test_pruefsumme(self):
        daten = zip_aus(dateien())
        self.abgelehnt(daten, "Prüfsumme stimmt nicht", sha256="0" * 64)
        for schlecht in ("xyz", "", None, "0" * 63):
            self.abgelehnt(daten, "SHA-256 als Hex", sha256=schlecht)
        self.assertFalse(os.path.exists(self.ordner))

    def test_version_schon_installiert(self):
        daten = zip_aus(dateien())
        self.entpacken(daten)
        self.abgelehnt(daten, "schon installiert", leer=False)
        self.assertEqual(os.listdir(self.ordner), ["1.0.0"])
        self.assertEqual(self.lies("1.0.0", "app.js"), APP_JS)
        self.entpacken(zip_aus(dateien(manifest={"version": "1.1.0"})))
        self.assertEqual(sorted(os.listdir(self.ordner)), ["1.0.0", "1.1.0"])

    def test_tag(self):
        daten = zip_aus(dateien())
        self.entpacken(daten, tag="v1.0.0")
        daten = zip_aus(dateien(manifest={"version": "1.0.1"}))
        self.entpacken(daten, tag="1.0.1")
        self.abgelehnt(zip_aus(dateien(manifest={"version": "1.0.2"})), "passt nicht zum Release", leer=False,
                       tag="v2")
        self.assertEqual(sorted(os.listdir(self.ordner)), ["1.0.0", "1.0.1"])

    def test_erwartetes_manifest(self):
        self.entpacken(zip_aus(dateien()), erwartet=P.pruefe_manifest(mf()))
        anders = P.pruefe_manifest(mf(version="2.0.0", domains=["andere.example"]))
        meldung = self.abgelehnt(zip_aus(dateien(manifest={"version": "2.0.0"})), "weicht vom angezeigten Manifest ab",
                                 leer=False, erwartet=anders)
        self.assertIn("(domains)", meldung)

    def test_manifest(self):
        self.abgelehnt(zip_aus(dateien(ohne=("onehumanity.json",))), "fehlt im obersten Ordner")
        self.abgelehnt(zip_aus(dateien(ohne=("onehumanity.json",), dazu=[("sub/onehumanity.json", mf())])),
                       "fehlt im obersten Ordner")
        self.abgelehnt(zip_aus(dateien(ohne=("onehumanity.json",), dazu=[("onehumanity.json", b"{}")])),
                       "fehlende Schlüssel")
        self.abgelehnt(zip_aus(dateien(ohne=("onehumanity.json",), dazu=[("onehumanity.json", b" " * 17000 + mf())])),
                       "zu groß zum Prüfen (höchstens 16 KB)")

    def test_start_und_symbol(self):
        self.abgelehnt(zip_aus(dateien(ohne=("index.html",))), "Startseite index.html fehlt")
        self.abgelehnt(zip_aus(dateien(ohne=("symbol.svg",))), "Symbol symbol.svg fehlt")
        gross = PNG + b"\0" * (P.MAX_SYMBOL + 1)
        self.abgelehnt(zip_aus(dateien(manifest={"symbol": "gross.png"}, dazu=[("gross.png", gross)])),
                       "Symbol zu groß")
        erg = self.entpacken(zip_aus(dateien(manifest={"start": "app/start.htm", "symbol": "app/s.png"}, ohne=("index.html",),
                                             dazu=[("app/start.htm", b"<p>"), ("app/s.png", PNG)])))
        self.assertEqual(erg["manifest"]["start"], "app/start.htm")

    def test_wasm(self):
        modul = ("modul.wasm", b"\0asm\x01\0\0\0")
        self.abgelehnt(zip_aus(dateien(dazu=[modul])), 'WebAssembly nur mit "wasm": true')
        erg = self.entpacken(zip_aus(dateien(manifest={"wasm": True}, dazu=[modul])))
        self.assertIn("'wasm-unsafe-eval'", erg["csp"])

    def test_dateitypen(self):
        for name in ("tool.exe", "start.sh", "index.php", "seite.xhtml", "daten.xml", "stil.xsl", "bild.svgz",
                     "LICENSE", ".htaccess", "x."):
            with self.subTest(name=name):
                self.abgelehnt(zip_aus(dateien(dazu=[(name, b"x")])), "Dateityp")

    def test_reste_werden_uebersprungen(self):
        reste = [("__MACOSX/._index.html", b"<html>"), ("__MACOSX/sub/._x.png", b"<"), (".DS_Store", b"\0\0\0\1Bud1"),
                 ("sub/._bild.png", b"<x"), ("app.js.map", b'{"version":3}'), ("Thumbs.db", b"x"),
                 ("sub/desktop.ini", b"[x]")]
        erg = self.entpacken(zip_aus(dateien(dazu=reste)))
        self.assertEqual(self.dateiliste(erg["pfad"]), ["app.js", "index.html", "onehumanity.json", "symbol.svg"])

    def test_markup_am_anfang_anderer_dateien(self):
        for name, daten in (("bild.png", b"<html><script>alert(1)</script>"), ("daten.json", b" \n\t<script>1</script>"),
                            ("app2.js", b"<!-- x -->\nalert(1)"), ("text.txt", b"\xef\xbb\xbf<p>x</p>"),
                            ("stil.css", b"\r\n<style>"), ("lang.txt", b"\n" * 100 + b"<x>" + b"a" * 5000)):
            with self.subTest(name=name):
                self.abgelehnt(zip_aus(dateien(dazu=[(name, daten)])), "beginnt wie HTML oder XML")

    def test_svg_im_paket_wird_geprueft(self):
        self.abgelehnt(zip_aus(dateien(dazu=[("bild.svg", b'<svg xmlns="http://www.w3.org/2000/svg" onload="x()"/>')])),
                       "onload")
        self.abgelehnt(zip_aus(dateien(ohne=("symbol.svg",), dazu=[("symbol.svg", b"<svg><script/></svg>")])),
                       "kein <svg>")

    def test_html_zu_gross_zum_pruefen(self):
        self.abgelehnt(zip_aus(dateien(dazu=[("gross.html", b"<p>" + b"x" * 300)])), "zu groß zum Prüfen",
                       grenzen=P.Grenzen(geprueft=256))

    def test_rechte_aus_dem_archiv(self):
        setuid = zipfile.ZipInfo("app2.js")
        setuid.external_attr = (stat.S_IFREG | 0o4777) << 16
        ordner = zipfile.ZipInfo("offen/")
        ordner.external_attr = (stat.S_IFDIR | 0o777) << 16
        erg = self.entpacken(zip_aus(dateien(dazu=[(setuid, b"x()"), (ordner, b""), ("offen/a.js", b"y()")])))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(erg["pfad"], "app2.js")).st_mode), 0o400)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(erg["pfad"], "offen")).st_mode), 0o700)

    def test_links_und_sonderdateien(self):
        for art in (stat.S_IFLNK, stat.S_IFIFO, stat.S_IFCHR, stat.S_IFBLK, stat.S_IFSOCK):
            info = zipfile.ZipInfo("ding.png")
            info.external_attr = (art | 0o777) << 16
            with self.subTest(art=oct(art)):
                self.abgelehnt(zip_aus(dateien(dazu=[(info, b"/etc/passwd")])), "Link oder Sonderdatei")
        info = zipfile.ZipInfo("ordner")
        info.external_attr = (stat.S_IFDIR | 0o755) << 16
        self.abgelehnt(zip_aus(dateien(dazu=[(info, b"")])), "Ordner ohne / am Ende")

    def test_doppelt_und_datei_gleich_ordner(self):
        self.abgelehnt(zip_aus(dateien(dazu=[("app.js", b"anders()")])), "doppelt im Paket")
        self.abgelehnt(zip_aus(dateien(dazu=[("bilder.png", PNG), ("bilder.png/x.png", PNG)])),
                       "ist zugleich Datei und Ordner")
        self.abgelehnt(zip_aus(dateien(dazu=[("a.js/", b""), ("a.js", b"x()")])), "doppelt im Paket")

    def test_boese_namen(self):
        for eintrag, teil in (({"name": b"/etc/x.html"}, "absoluter Pfad"),
                              ({"name": b"../x.html"}, ". oder .."),
                              ({"name": b"a/../../x.html"}, ". oder .."),
                              ({"name": b"a\\..\\x.html"}, "Backslash"),
                              ({"name": b"a/./x.html"}, ". oder .."),
                              ({"name": b"index.html\x00.png"}, "Nullzeichen"),
                              ({"name": b"a\x01.html"}, "unzulässige"),
                              ({"name": b"C:x.html"}, "unzulässige"),
                              ({"name": b"\x81.html"}, "unzulässige"),                   # cp437: ü
                              ({"name": "ü.html".encode(), "flags": 0x800}, "unzulässige"),  # UTF-8-Flag
                              ({"name": b"x\xe2\x80\xae.html", "flags": 0x800}, "unzulässige"),  # Bidi
                              ({"name": b"/".join([b"d"] * 17)}, "zu tief")):
            with self.subTest(name=eintrag["name"]):
                self.abgelehnt(roh_zip(roh(dateien()) + [dict(eintrag, daten=b"<p>")]), teil)

    def test_meldung_ohne_steuerzeichen(self):
        # Namen aus dem Paket erscheinen in Meldungen nur als druckbares ASCII (keine Terminal- oder Bidi-Tricks)
        eintrag = {"name": b"a\x1b[31m\xe2\x80\xae.js", "flags": 0x800, "daten": b"x"}
        meldung = self.abgelehnt(roh_zip(roh(dateien()) + [eintrag]), "unzulässige")
        self.assertNotIn("\x1b", meldung)
        self.assertNotIn("\u202e", meldung)
        self.assertIn("a\\x1b[31m\\u202e.js", meldung)

    def test_verschluesselt_und_packverfahren(self):
        for flags in (0x1, 0x41):
            self.abgelehnt(roh_zip(roh(dateien()) + [{"name": b"geheim.js", "daten": b"x", "flags": flags}]),
                           "verschlüsselt")
        for methode in (zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA):
            with self.subTest(methode=methode):
                try:
                    daten = zip_aus(dateien(), methode=methode)
                except RuntimeError:
                    self.skipTest("Python ohne bz2/lzma")
                self.abgelehnt(daten, "Packverfahren nicht unterstützt")

    def test_lokaler_kopf_und_ueberlappung(self):
        eintraege = roh(dateien()) + [{"name": b"bild.png", "lokal_name": b"bild.pnx", "daten": PNG}]
        self.abgelehnt(roh_zip(eintraege), "ZIP-Archiv")
        # zwei Einträge im Inhaltsverzeichnis zeigen auf dieselben Daten (zipfile 3.12 warnt hier nur)
        eintraege = roh(dateien()) + [{"name": b"a.png", "daten": PNG}, {"name": b"b.png", "daten": PNG, "kopf_von": 4}]
        self.abgelehnt(roh_zip(eintraege), "Einträge überlappen sich")
        # die Daten von a.png reichen laut Inhaltsverzeichnis in den Kopf von b.png ("quoted overlap")
        eintraege = roh(dateien()) + [{"name": b"a.png", "daten": PNG, "zentral_groesse": len(PNG) + 40},
                                      {"name": b"b.png", "daten": PNG}]
        self.abgelehnt(roh_zip(eintraege), "Einträge überlappen sich")
        # a.png zeigt auf die Daten des Manifests
        eintraege = roh(dateien()) + [{"name": b"a.png", "daten": PNG, "kopf_von": 0}]
        self.abgelehnt(roh_zip(eintraege), "Einträge überlappen sich")
        # das Inhaltsverzeichnis zeigt hinter das Ende der Datei
        eintraege = roh(dateien()) + [{"name": b"a.png", "daten": PNG, "offset": 10 ** 6}]
        self.abgelehnt(roh_zip(eintraege), "lokaler Kopf fehlt")

    def test_zip_bombe(self):
        bombe = zip_aus(dateien(dazu=[("leer.txt", b"\0" * (3 * MB))]))
        self.assertLess(len(bombe), 20 * 1024)
        self.abgelehnt(bombe, "entpackt zu groß (höchstens 1 MB)", grenzen=P.Grenzen(entpackt=MB))
        self.abgelehnt(bombe, "zu groß (höchstens 2 MB je Datei)", grenzen=P.Grenzen(datei=2 * MB))
        viele = zip_aus(dateien(dazu=[("t%d.txt" % i, b"\0" * 300 * 1024) for i in range(5)]))
        self.abgelehnt(viele, "entpackt zu groß", grenzen=P.Grenzen(entpackt=MB))
        # schon am Inhaltsverzeichnis erkannt: es wurde nichts angelegt, nichts entpackt
        self.assertFalse(os.path.exists(self.ordner))

    def test_zu_viele_dateien(self):
        self.abgelehnt(zip_aus(dateien()), "zu viele Dateien (höchstens 3)", grenzen=P.Grenzen(dateien=3))
        self.entpacken(zip_aus(dateien()), grenzen=P.Grenzen(dateien=4))

    def test_zaehlen_beim_schreiben(self):
        # Unabhängig von den Angaben im Archiv: _kopieren zählt selbst mit
        zf = zipfile.ZipFile(io.BytesIO(zip_aus([("gross.txt", b"x" * 5000)])))
        self.addCleanup(zf.close)
        info = zf.getinfo("gross.txt")
        with self.assertRaises(P.PaketFehler) as ctx:
            P._kopieren(zf, info, os.path.join(self.tmp, "a.txt"), "gross.txt", 0, P.Grenzen(datei=4096))
        self.assertIn("zu groß (höchstens 4 KB je Datei)", str(ctx.exception))
        g = P.Grenzen()
        with self.assertRaises(P.PaketFehler) as ctx:
            P._kopieren(zf, info, os.path.join(self.tmp, "b.txt"), "gross.txt", g.entpackt - 100, g)
        self.assertIn("entpackt zu groß", str(ctx.exception))
        self.assertEqual(P._kopieren(zf, info, os.path.join(self.tmp, "c.txt"), "gross.txt", 10, g), 5010)

    def test_ende_des_archivs(self):
        gut = roh(dateien())
        self.abgelehnt(roh_zip(gut, {"anzahl": 11}), "zu viele Einträge (höchstens 10)", grenzen=P.Grenzen(eintraege=10))
        viele = roh(dateien(dazu=[("._%d" % i, b"") for i in range(8)]))      # 12 Einträge, das Ende sagt 4
        self.abgelehnt(roh_zip(viele, {"anzahl": 4}), "zu viele Einträge (höchstens 10)",
                       grenzen=P.Grenzen(eintraege=10))
        self.abgelehnt(roh_zip(gut), "Inhaltsverzeichnis zu groß", grenzen=P.Grenzen(verzeichnis=100))
        zip64 = b"PK\x06\x06" + b"\0" * 52 + b"PK\x06\x07" + b"\0" * 16
        self.abgelehnt(roh_zip(gut, {"davor": zip64}), "ZIP64")
        self.abgelehnt(roh_zip(gut, {"anzahl": 0xFFFF}), "ZIP64")
        self.abgelehnt(roh_zip(gut, {"disk": 1}), "mehrteilige")

    def test_kein_zip(self):
        daten = zip_aus(dateien())
        for kaputt in (b"", b"hallo" * 100, daten[:-30], daten[: len(daten) // 2], b"PK\x05\x06" + b"\0" * 10):
            with self.subTest(laenge=len(kaputt)):
                self.abgelehnt(kaputt, "ZIP-Archiv")
        self.abgelehnt(daten, "zu groß (höchstens 100 Byte)", grenzen=P.Grenzen(paket=100))

    def test_fehler_mittendrin_hinterlaesst_nichts(self):
        # Die ersten Dateien sind schon geschrieben, wenn das SVG am Ende abgelehnt wird
        boese = ("zz/b.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>')
        self.abgelehnt(zip_aus(dateien(dazu=[("aa/x.js", b"x()"), boese])), "<script>")
        self.assertTrue(os.path.isdir(self.ordner))

    def test_reste_entfernen(self):
        self.assertEqual(P.reste_entfernen(self.ordner), 0)
        self.entpacken(zip_aus(dateien()))
        rest = os.path.join(self.ordner, P.ZWISCHEN + "abc")
        os.makedirs(os.path.join(rest, "sub"))
        with open(os.path.join(rest, "sub", "x.js"), "wb") as f:
            f.write(b"x")
        os.chmod(os.path.join(rest, "sub", "x.js"), 0o400)
        self.assertEqual(P.reste_entfernen(self.ordner), 1)
        self.assertEqual(os.listdir(self.ordner), ["1.0.0"])

    def test_standardgrenzen_wie_geplant(self):
        g = P.Grenzen()
        self.assertEqual((g.paket, g.entpackt, g.dateien, g.datei, g.tiefe), (50 * MB, 200 * MB, 5000, 50 * MB, 16))


class TestBeispielApp(unittest.TestCase):
    """beispiele/zaehler: Das Paket, das die Anleitung dort baut, nimmt das System an (wie bei der Installation)."""
    ORDNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "beispiele", "zaehler")

    def test_paket_wie_in_der_anleitung(self):
        with open(os.path.join(self.ORDNER, "README.md"), encoding="utf-8") as f:
            befehl = next(z.strip() for z in f if z.strip().startswith("zip -X onehumanity-app.zip "))
        dateien = befehl.split()[3:]
        # alles im Ordner außer der Anleitung, nichts vergessen
        self.assertEqual(sorted(dateien), sorted(n for n in os.listdir(self.ORDNER) if n != "README.md"))
        puffer = io.BytesIO()
        with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as zf:
            for n in dateien:
                zf.write(os.path.join(self.ORDNER, n), n)
        with tempfile.TemporaryDirectory() as tmp:
            pfad = os.path.join(tmp, P.PAKET_DATEI)
            with open(pfad, "wb") as f:
                f.write(puffer.getvalue())
            with open(os.path.join(self.ORDNER, P.MANIFEST), "rb") as f:
                im_repo = P.pruefe_manifest(f.read())          # das zeigt der Store vor der Installation
            r = P.entpacken(pfad, os.path.join(tmp, "apps", "besitzer-zaehler"),
                            hashlib.sha256(puffer.getvalue()).hexdigest(), erwartet=im_repo,
                            tag="v" + im_repo["version"])
            self.assertEqual((r["manifest"]["name"], r["manifest"]["domains"], r["manifest"]["wasm"]),
                             ("Zähler", [], False))
            with open(os.path.join(r["pfad"], "index.html"), "rb") as f:
                html = f.read()
        self.assertTrue(html.startswith(b"\xef\xbb\xbf<!DOCTYPE html>"), html[:40])
        self.assertIn((META % P.csp(im_repo)).encode(), html)
        self.assertEqual(json.loads(P.inhaltsfilter(im_repo)), [
            {"trigger": {"url-filter": "^https?:"}, "action": {"type": "block"}},
            {"trigger": {"url-filter": "^wss?:"}, "action": {"type": "block"}}])     # kein Netz


if __name__ == "__main__":
    unittest.main()
