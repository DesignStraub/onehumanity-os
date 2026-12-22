"""Ziehen und Ablegen über Kacheln hinweg (PLAN.md 3zk, cog ab Patch 0025): Zeilen zwischen cog und Daemon und das
Bereinigen fremder Daten (ziehen.py, reine Funktionen). Der Ablauf im Kern steht in test_ziehen_kern.py, der mit echtem
Zeiger im VM-Test (tests/vm/test_ziehen.py)."""
import base64
import os
import re
import unittest

from onehumanity_os import ziehen as Z

PATCH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "cog", "patches",
                     "0025-ziehen.patch")


def b64(text):
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def start(art, **daten):
    teile = ["start", art] + ["%s=%s" % (t.replace("_", "/").replace("uri/list", "uri-list"), b64(v))
                              for t, v in daten.items()]
    return " ".join(teile).encode("ascii")


class Zeilen(unittest.TestCase):
    def test_einfache(self):
        self.assertEqual(Z.parse_zeile(b"drinnen"), ("drinnen",))
        self.assertEqual(Z.parse_zeile(b"abbruch"), ("abbruch",))
        self.assertEqual(Z.parse_zeile(b"vorbei"), ("vorbei",))
        self.assertEqual(Z.parse_zeile(b"lage 12 -40"), ("lage", 12, -40))
        self.assertEqual(Z.parse_zeile(b"ende -2147483648 2147483647"), ("ende", -2147483648, 2147483647))
        self.assertEqual(Z.parse_zeile(b"ueber-antwort 7 1"), ("ueber-antwort", 7, True))
        self.assertEqual(Z.parse_zeile(b"gefallen 7 0"), ("gefallen", 7, False))
        self.assertEqual(Z.parse_zeile(bytearray(b"gefallen 2147483647 1")), ("gefallen", 2147483647, True))

    def test_ungueltige(self):
        for z in (b"", b"lage", b"lage 1", b"lage 1 2 3", b"lage 1.5 2", b"lage 2147483648 0", b"lage -2147483649 0",
                  b"lage 12345678901 0", b"ende x y", b" lage 1 2", b"lage 1 2 ", b"lage  1 2", b"lage 1 2\r",
                  b"ueber-antwort 1 2", b"ueber-antwort -1 1", b"gefallen 2147483648 1", b"gefallen 1",
                  b"drinnen ", b"Drinnen", b"start", b"start ", b"start fenster", b"ziel 1", b"fertig 1",
                  "lage 1 2", None, 5):
            self.assertIsNone(Z.parse_zeile(z), z)
        self.assertIsNone(Z.parse_zeile(b"lage 1 2" + b" " * Z.ZEILE_MAX))

    def test_start(self):
        self.assertEqual(Z.parse_zeile(b"start element"), ("start", "element", {}))
        ev = Z.parse_zeile(start("auswahl", text_plain="Grüße ✓", text_html="<b>Grüße</b>"))
        self.assertEqual(ev, ("start", "auswahl", {"text/plain": "Grüße ✓", "text/html": "<b>Grüße</b>"}))
        ev = Z.parse_zeile(start("link", text_uri_list="https://example.org/a", text_plain="https://example.org/a"))
        self.assertEqual(ev[2], {"text/plain": "https://example.org/a", "text/uri-list": "https://example.org/a"})
        # leerer Wert: fällt weg
        self.assertEqual(Z.parse_zeile(b"start bild text/plain="), ("start", "bild", {}))

    def test_start_ungueltig(self):
        gut = b64("x")
        for z in (b"start auswahl text/plain", b"start auswahl text/plain=" + b"\xc3",
                  b"start auswahl text/plain=eA", b"start auswahl text/plain=e A=", b"start auswahl text/plain=eA==x",
                  b"start auswahl image/png=" + gut.encode(), b"start auswahl Text/plain=" + gut.encode(),
                  b"start auswahl text/plain=" + gut.encode() + b" text/plain=" + gut.encode(),
                  b"start auswahl  text/plain=" + gut.encode(),
                  b"start auswahl text/plain=" + base64.b64encode(b"\xff\xfe"),       # kein UTF-8
                  b"start Auswahl text/plain=" + gut.encode()):
            self.assertIsNone(Z.parse_zeile(z), z)

    def test_start_grenze(self):
        # Alle Typen zusammen höchstens B64_MAX Zeichen Base64 (wie das Skript der Seite)
        n = Z.B64_MAX // 4 * 3
        ok = b"start auswahl text/plain=" + base64.b64encode(b"a" * n)
        self.assertEqual(len(Z.parse_zeile(ok)[2]["text/plain"]), n)
        zu = b"start auswahl text/plain=" + base64.b64encode(b"a" * (n - 3)) + b" text/html=" + \
            base64.b64encode(b"<b>ab</b>")
        self.assertIsNone(Z.parse_zeile(zu))

    def test_start_bereinigt(self):
        ev = Z.parse_zeile(start("auswahl", text_html='<a href="/x" onclick="f()">x</a><script>alert(1)</script>',
                                 text_uri_list="javascript:alert(1)\r\nhttps://ok.example/\r\n"),
                           basis="https://quelle.example/seite/")
        self.assertEqual(ev[2], {"text/uri-list": "https://ok.example/",
                                 "text/html": '<a href="https://quelle.example/x">x</a>'})


class Adressen(unittest.TestCase):
    def test_adresse(self):
        self.assertEqual(Z.adresse("https://a.example/b?c#d"), "https://a.example/b?c#d")
        self.assertEqual(Z.adresse("  HTTP://a.example/ \n"), "HTTP://a.example/")
        self.assertEqual(Z.adresse("https://a.example/\x00"), "https://a.example/")    # Rand wie im Browser
        for w in ("javascript:alert(1)", "java\nscript:alert(1)", "\x01javascript:alert(1)", "data:text/html,x",
                  "file:///etc/passwd", "oneapp://app/x", "http:a", "https://", "/relativ", "x" * 3000,
                  "https://a.example/\x00x", "https://a.example/\x85", "", None, 5, "http://[::1"):
            self.assertIsNone(Z.adresse(w), w)
        self.assertEqual(Z.adresse("mailto:a@b.example", ("http", "https", "mailto")), "mailto:a@b.example")
        self.assertIsNone(Z.adresse("mailto:a@b.example"))

    def test_relativ(self):
        b = "https://q.example/ordner/seite.html"
        self.assertEqual(Z.adresse("bild.png", basis=b), "https://q.example/ordner/bild.png")
        self.assertEqual(Z.adresse("/x", basis=b), "https://q.example/x")
        self.assertEqual(Z.adresse("//anders.example/y", basis=b), "https://anders.example/y")
        self.assertIsNone(Z.adresse("bild.png", basis="oneapp://app/index.html"))
        self.assertIsNone(Z.adresse("bild.png"))

    def test_uri_liste(self):
        self.assertEqual(Z.uri_liste("# Kommentar\r\nhttps://a.example/\r\nftp://b.example/\r\n\r\nhttp://c.example/x"),
                         "https://a.example/\r\nhttp://c.example/x")
        self.assertEqual(Z.uri_liste("javascript:x"), "")
        self.assertEqual(Z.uri_liste(None), "")
        viele = "\n".join("https://a.example/%d" % i for i in range(150))
        self.assertEqual(len(Z.uri_liste(viele).split("\r\n")), Z.ADRESSEN_MAX)


class Html(unittest.TestCase):
    def b(self, h, basis=None):
        return Z.html_bereinigen(h, basis)

    def test_erlaubtes_bleibt(self):
        self.assertEqual(self.b("<p>Ein <b>fetter</b> und <i>schräger</i> Text<br>neu</p>"),
                         "<p>Ein <b>fetter</b> und <i>schräger</i> Text<br>neu</p>")
        self.assertEqual(self.b('<ul><li>a</li><li>b</li></ul><table><tr><td colspan="2">x</td></tr></table>'),
                         '<ul><li>a</li><li>b</li></ul><table><tr><td colspan="2">x</td></tr></table>')
        self.assertEqual(self.b('<img src="https://a.example/b.png" alt="Bild &quot;1&quot;" width="20">'),
                         '<img src="https://a.example/b.png" alt="Bild &quot;1&quot;" width="20">')
        self.assertEqual(self.b('<a href="mailto:x@y.example">m</a>'), '<a href="mailto:x@y.example">m</a>')

    def test_skripte_und_ereignisse_weg(self):
        self.assertEqual(self.b('<b onclick="x()" onmouseover=y style="color:red" class="k" id="i">a</b>'), "<b>a</b>")
        self.assertEqual(self.b("vor<script>alert(1)</script>nach"), "vornach")
        self.assertEqual(self.b("<style>b{}</style><b>x</b>"), "<b>x</b>")
        self.assertEqual(self.b('<iframe src="https://a.example/"><b>x</b></iframe>y'), "y")
        self.assertEqual(self.b("<svg><script>alert(1)</script><a href='https://a.example'>x</a></svg>z"), "z")
        self.assertEqual(self.b('<math><mi xlink:href="javascript:alert(1)">x</mi></math>z'), "z")
        self.assertEqual(self.b("<template><img src=x onerror=alert(1)></template>t"), "t")
        self.assertEqual(self.b('<object data="x"><embed src="y"></object>o'), "o")
        self.assertEqual(self.b("<noscript><p>n</p></noscript>s"), "s")

    def test_adressen_in_html(self):
        self.assertEqual(self.b('<a href="javascript:alert(1)">x</a>'), "<a>x</a>")
        self.assertEqual(self.b('<a href="java&#x0A;script:alert(1)">x</a>'), "<a>x</a>")
        self.assertEqual(self.b('<a href="  javascript:alert(1)">x</a>'), "<a>x</a>")
        self.assertEqual(self.b('<img src="data:image/png;base64,AAAA">'), "<img>")
        self.assertEqual(self.b('<img src="mailto:x@y.example">'), "<img>")
        self.assertEqual(self.b('<a href="seite.html"><img src="/b.png"></a>', "https://q.example/o/"),
                         '<a href="https://q.example/o/seite.html"><img src="https://q.example/b.png"></a>')
        self.assertEqual(self.b('<a href="seite.html">x</a>'), "<a>x</a>")           # ohne Basis: weg

    def test_formulare_und_unbekanntes(self):
        self.assertEqual(self.b('<form action="https://a.example/"><input value="x"><button>Los</button></form>'),
                         "Los")
        self.assertEqual(self.b("<select><option>a</option></select><textarea><b>t</b></textarea>v"), "v")
        self.assertEqual(self.b("<custom-el><b>x</b></custom-el>"), "<b>x</b>")
        self.assertEqual(self.b("<embed src=x>nach"), "nach")      # ohne Ende: schluckt nichts
        self.assertEqual(self.b("<!-- k --><!DOCTYPE html><![CDATA[x]]><?pi?>t"), "t")

    def test_text_maskiert(self):
        self.assertEqual(self.b("a &lt;script&gt; &amp; b"), "a &lt;script&gt; &amp; b")
        self.assertEqual(self.b("a < b & c > d"), "a &lt; b &amp; c &gt; d")
        self.assertEqual(self.b('<a title="x&quot;><script>">t</a>'), '<a title="x&quot;&gt;&lt;script&gt;">t</a>')
        self.assertEqual(self.b("a\x00b"), "ab")

    def test_verschachtelung(self):
        self.assertEqual(self.b("<b><i>x"), "<b><i>x</i></b>")                  # offen am Ende: geschlossen
        self.assertEqual(self.b("<b><i>x</b>y</i>"), "<b><i>x</i></b>y")       # falsche Reihenfolge
        self.assertEqual(self.b("</b>x"), "x")
        tief = "<div>" * 300 + "x" + "</div>" * 300
        aus = self.b(tief)
        self.assertEqual(aus.count("<div>"), Z.TIEFE_MAX)
        self.assertEqual(aus.count("</div>"), Z.TIEFE_MAX)
        self.assertIn("x", aus)
        self.assertEqual(self.b("<script>nie geschlossen <b>x</b>"), "")

    def test_attribute(self):
        self.assertEqual(self.b('<td colspan="2x" rowspan="3">x</td>'), '<td rowspan="3">x</td>')
        self.assertEqual(self.b('<p dir="RTL" lang="de-DE">x</p>'), '<p dir="rtl" lang="de-DE">x</p>')
        self.assertEqual(self.b('<p dir="x" lang="de DE">x</p>'), "<p>x</p>")
        self.assertEqual(self.b('<a href="https://a.example/" href="javascript:x">x</a>'),
                         '<a href="https://a.example/">x</a>')
        self.assertEqual(self.b('<img alt>'), "<img>")

    def test_leer(self):
        self.assertEqual(self.b(""), "")
        self.assertEqual(self.b(None), "")
        self.assertEqual(self.b("<script>x</script>"), "")


class Bereinigen(unittest.TestCase):
    def test_html_faellt_zuerst_weg(self):
        # Maskieren macht HTML länger: passt es mit dem Rest nicht mehr in B64_MAX, fällt es weg
        n = Z.B64_MAX // 4 * 3 - 300
        d = Z.bereinigen({"text/plain": "a" * n, "text/html": "<b>" + "&" * 200 + "</b>"})
        self.assertEqual(set(d), {"text/plain"})
        d = Z.bereinigen({"text/plain": "a" * 10, "text/html": "<b>" + "&" * 200 + "</b>"})
        self.assertEqual(d["text/html"], "<b>" + "&amp;" * 200 + "</b>")

    def test_unbekannte_und_leere_weg(self):
        self.assertEqual(Z.bereinigen({"text/plain": "", "text/html": "<script>x</script>", "image/png": "x"}), {})
        self.assertEqual(Z.bereinigen({"text/plain": "\x00"}), {})


class AnCog(unittest.TestCase):
    def test_ziel_fertig_weg(self):
        self.assertEqual(Z.zeile_ziel(True), b"ziel 1\n")
        self.assertEqual(Z.zeile_ziel(False), b"ziel 0\n")
        self.assertEqual(Z.zeile_fertig(1), b"fertig 1\n")
        self.assertEqual(Z.zeile_fertig(0), b"fertig 0\n")
        self.assertEqual(Z.ZEILE_WEG, b"weg\n")

    def test_ueber(self):
        self.assertEqual(Z.zeile_ueber(3, 10, -5, ["text/plain", "text/html"]), b"ueber 3 10 -5 text/plain,text/html\n")
        self.assertEqual(Z.zeile_ueber(1, 0, 0, []), b"ueber 1 0 0 -\n")
        self.assertEqual(Z.zeile_ueber(2, 1, 1, [Z.datei_typ("Foto.JPG"), Z.datei_typ("x")]),
                         b"ueber 2 1 1 Files:image/jpeg,Files:\n")
        for falsch in (["image/png"], ["Files:a b"], ["Files:a,b"], ["text/plain,x"], [None]):
            with self.assertRaises(ValueError):
                Z.zeile_ueber(1, 0, 0, falsch)
        for n, x, y in ((0, 0, 0), (Z.N_MAX + 1, 0, 0), (1, 2 ** 31, 0), (True, 0, 0), (1, 1.5, 0), ("1", 0, 0)):
            with self.assertRaises(ValueError):
                Z.zeile_ueber(n, x, y, [])

    def test_fallen(self):
        daten = {"text/html": "<b>ä</b>", "text/plain": "ä", "image/png": "x"}
        z = Z.zeile_fallen(5, 100, 200, daten, ["/home/one/Dateien/.hochladen/a/b/Foto 1.png"])
        self.assertTrue(z.endswith(b"\n") and z.count(b"\n") == 1)
        teile = z[:-1].decode("ascii").split(" ")
        self.assertEqual(teile[:4], ["fallen", "5", "100", "200"])
        self.assertEqual(teile[4], "text/plain=" + b64("ä"))          # feste Reihenfolge, nur bekannte Typen
        self.assertEqual(teile[5], "text/html=" + b64("<b>ä</b>"))
        self.assertEqual(base64.b64decode(teile[6][len("datei="):]).decode("utf-8"),
                         "/home/one/Dateien/.hochladen/a/b/Foto 1.png")
        self.assertEqual(Z.zeile_fallen(1, 0, 0, {}), b"fallen 1 0 0\n")
        for pfade in (["relativ"], ["/a\nb"], ["/a\tb"], ["/" + "a" * 5000], [None], ["/x"] * 101):
            with self.assertRaises(ValueError):
                Z.zeile_fallen(1, 0, 0, {}, pfade)

    def test_fallen_zurueck_lesbar(self):
        # wie das Skript der Seite liest: TYP=BASE64 (atob, UTF-8)
        d = Z.bereinigen({"text/plain": "😀 x", "text/uri-list": "https://a.example/"})
        z = Z.zeile_fallen(9, 1, 2, d)[:-1].decode("ascii")
        gelesen = {}
        for t in z.split(" ")[4:]:
            typ, _, wert = t.partition("=")
            gelesen[typ] = base64.b64decode(wert).decode("utf-8")
        self.assertEqual(gelesen, d)

    def test_notiz_text(self):
        self.assertEqual(Z.notiz_text({"text/plain": "x", "text/uri-list": "https://a.example/"}), "x")
        self.assertEqual(Z.notiz_text({"text/uri-list": "https://a.example/\r\nhttps://b.example/"}),
                         "https://a.example/")
        self.assertIsNone(Z.notiz_text({"text/html": "<b>x</b>"}))

    def test_typen(self):
        self.assertEqual(Z.typen({"text/html": "x", "text/plain": "y", "text/uri-list": ""}),
                         ["text/plain", "text/html"])


class WieCog(unittest.TestCase):
    """Grenzen und Typen wie im Patch 0025 (Skript der Seite und cog)."""

    def setUp(self):
        with open(PATCH, encoding="utf-8") as f:
            self.patch = f.read()

    def test_typen_und_grenze_wie_das_skript(self):
        m = re.search(r"var TYPEN = \[([^\]]*)\];", self.patch)
        self.assertEqual(tuple(re.findall(r"'([^']+)'", m.group(1))), Z.TYPEN)
        self.assertIn("var GRENZE = %d;" % Z.B64_MAX, self.patch)
        self.assertIn("SCHWELLE = { auswahl: 3, element: 3, bild: 5, link: 5 }", self.patch)
        for art in Z.ARTEN:
            self.assertIn("strcmp(oh_zz.art, \"%s\")" % art, self.patch)

    def test_zeile_wie_cog(self):
        self.assertIn("#define OH_ZZ_START_MAX (1100 * 1024)", self.patch)
        self.assertEqual(Z.ZEILE_MAX, len(b"start ") + 1100 * 1024)
        self.assertIn("#define OH_ZZ_DATEIEN   %d" % Z.DATEIEN_MAX, self.patch)
        # Die längste Zeile an cog (fallen mit allen Daten und einer Datei) passt in OH_ZZ_ZEILE_MAX
        self.assertIn("#define OH_ZZ_ZEILE_MAX (2 * 1024 * 1024)", self.patch)
        n = Z.B64_MAX // 4 * 3
        z = Z.zeile_fallen(Z.N_MAX, -2 ** 31, -2 ** 31, {"text/plain": "a" * n}, ["/" + "a" * (Z.PFAD_MAX - 1)])
        self.assertLess(len(z), 2 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
