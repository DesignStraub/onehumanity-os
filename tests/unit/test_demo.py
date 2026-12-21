"""Demo der Oberfläche im Browser (PLAN.md 3za, site/demo/).

- raster.js rechnet wie layout.py: Beide bekommen dieselben Fälle in derselben Reihenfolge (eigene Ansichten entstehen
  unterwegs), node führt die JS-Seite aus. Ohne node übersprungen.
- Die Apps der Demo (apps.js) sind die aus apps.py, Rechner und Notizen sind Kopien der System-Seiten (bis auf das, was
  es ohne Daemon nicht gibt).
- Nur eigene Dateien: strenge CSP ohne Inline-Script, keine fremden Quellen, kein innerHTML.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

from onehumanity_os import apps
from onehumanity_os import layout as L

WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEMO = os.path.join(WURZEL, "site", "demo")
SHELL = os.path.join(WURZEL, "shell")
NODE = shutil.which("node")

# Führt Aufrufe [Name, [Argumente]] auf raster.js aus; Fehler als {"fehler": true}
LAEUFER = r"""
const R = require(process.argv[1]);
let s = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (d) => { s += d; });
process.stdin.on("end", () => {
  const out = JSON.parse(s).map(([fn, args]) => {
    try { return { ok: R[fn](...args) }; } catch (e) { return { fehler: true }; }
  });
  process.stdout.write(JSON.stringify(out));
});
"""


def _lesen(*teile):
    with open(os.path.join(*teile), encoding="utf-8") as f:
        return f.read()


def _j(v):
    """Ergebnis von layout.py in der Form, die die JS-Seite liefert (Listen statt Tupel, Platz als Objekt)."""
    if isinstance(v, tuple) and type(v).__name__ == "Platz":
        return {f: _j(getattr(v, f)) for f in v._fields}
    if isinstance(v, (tuple, list)):
        return [_j(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _j(x) for k, x in v.items()}
    return v


def _teilen_j(t):
    """teilen/groesser_geteilt: {altes Feld: neues} kommt in JS als Liste."""
    if t is None:
        return None
    name, nummern, feld = t
    return [name, [nummern[i] for i in range(len(nummern))], feld]


FLAECHEN = [(0, 0, 1280, 748), (0, 52, 1280, 748), (0, 0, 1920, 1028), (0, 0, 960, 548), (0, 0, 1366, 716),
            (0, 0, 2560, 1388), (0, 0, 1024, 716), (0, 0, 1365, 715), (0, 0, 3840, 2108)]


class _Faelle:
    """Sammelt Aufrufe von layout.py mit ihrem Ergebnis: (JS-Name, Argumente, erwartet)."""

    def __init__(self):
        self.liste = []

    def fall(self, js, py, *args, umformen=_j):
        try:
            erwartet = {"ok": umformen(py(*args))}
        except (ValueError, L.LayoutFehler):
            erwartet = {"fehler": True}
        self.liste.append((js, _j(list(args)), erwartet))
        return erwartet.get("ok")


def faelle_pixel():
    f = _Faelle()
    for name in L.LAYOUT_NAMES:
        for fl in FLAECHEN + [(0, 0, 300, 200), (0, 0, 90, 90)]:
            for gap in (0, 12, 7):
                f.fall("slotRects", L.slot_rects, name, fl, gap)
            f.fall("groesser", L.groesser, name, fl, 12)
        f.fall("groesser", L.groesser, name, None, 0)
        for n in range(-1, 11):                         # Schrumpfen (21.12.): dieselbe Kette, dieselbe Mindestgröße
            for fl in (None, FLAECHEN[0], FLAECHEN[2], FLAECHEN[4], (0, 0, 900, 500)):
                f.fall("kleiner", L.kleiner, name, n, fl, 12)
        f.fall("bruchteile", L.bruchteile, name)
        for n in range(0, 13):
            f.fall("seiten", L.seiten, name, n)
        if name in L.GROESSER:
            neu = L.GROESSER[name]
            k = L.slot_count(name)
            for belegt in ([], list(range(k)), [k - 1], [0, k - 1] if k > 1 else [0]):
                f.fall("umziehen", L.umziehen, name, neu, belegt)
    f.fall("bruchteile", L.bruchteile, "gibts-nicht")
    f.fall("kleiner", L.kleiner, "gibts-nicht", 0, None, 0)
    for n in range(0, 11):
        for fl in (None,) + tuple(FLAECHEN) + ((0, 0, 900, 500),):
            f.fall("kleinstes", L.kleinstes, n, fl, 12)
    return f.liste


def faelle_ordnen():
    f = _Faelle()
    listen = [[], [["a", 0]], [["a", 1]], [["a", 0], ["b", 0]], [["a", None], ["b", 3]], [["a", 2], ["b", 1], ["c", 0]],
              [["a", 0], ["b", 1], ["c", 2], ["d", 3]], [["a", 5], ["b", 7], ["c", 1], ["d", 0], ["e", 2]],
              [[c, i] for i, c in enumerate("abcdefghi")], [[c, i] for i, c in enumerate("abcdefghijk")]]
    for name in L.LAYOUT_NAMES:
        for ein in listen:
            f.fall("ordnen", L.ordnen, name, ein)
            for fl in (FLAECHEN[0], FLAECHEN[3], FLAECHEN[2]):
                f.fall("gewachsen", L.gewachsen, name, ein, fl, 12)
                f.fall("naechstes", L.naechstes, name, ein, True, fl, 12)
                for seite in (0, 1, 5):
                    f.fall("anordnen", L.anordnen, name, fl, ein, seite, 12)
            f.fall("gewachsen", L.gewachsen, name, ein, None, 0)
            f.fall("naechstes", L.naechstes, name, ein, False, FLAECHEN[0], 12)
            for fl in (None, FLAECHEN[0], FLAECHEN[2]):
                f.fall("geschrumpft", L.geschrumpft, name, ein, fl, 12)
            f.fall("felderVorschau", L.felder_vorschau, name, ein, "b")
    return f.liste


def faelle_teilen():
    """Teilen legt eigene Ansichten an; mit ihnen geht es weiter (Wachsen, Ziel unter dem Zeiger, weiter teilen)."""
    f = _Faelle()
    namen = []
    for name in L.LAYOUT_NAMES:
        for feld in range(L.slot_count(name)):
            for kante in L.KANTEN:
                for fl in (None, FLAECHEN[0], FLAECHEN[3], FLAECHEN[5]):
                    f.fall("geteilt", L.geteilt, name, feld, kante, fl, 12)
                    t = f.fall("teilen", L.teilen, name, feld, kante, fl, 12, umformen=_teilen_j)
                    if t is not None and t[0] not in namen:
                        namen.append(t[0])
    f.fall("geteilt", L.geteilt, "halves", 0, "mitte", None, 0)
    f.fall("geteilt", L.geteilt, "halves", 5, "links", None, 0)
    for name in namen + list(L.LAYOUT_NAMES):
        n = L.slot_count(name)
        voll = [["k%d" % i, i] for i in range(n)]
        for fl in (FLAECHEN[0], FLAECHEN[3], FLAECHEN[2]):
            f.fall("slotRects", L.slot_rects, name, fl, 12)
            f.fall("groesserGeteilt", L.groesser_geteilt, name, fl, 12, umformen=_teilen_j)
            f.fall("gewachsen", L.gewachsen, name, voll, fl, 12)
            f.fall("naechstes", L.naechstes, name, voll, True, fl, 12)
            for k in range(n):
                f.fall("geschrumpft", L.geschrumpft, name, voll[:k], fl, 12)
                f.fall("geschrumpft", L.geschrumpft, name, voll[n - k:], fl, 12)
            rects = L.slot_rects(name, fl, 12)
            for feld, r in enumerate(rects):
                for fx, fy in ((0.05, 0.5), (0.95, 0.5), (0.5, 0.04), (0.5, 0.97), (0.5, 0.5), (0.3, 0.2), (0.8, 0.9)):
                    px, py = int(r.x + fx * r.w), int(r.y + fy * r.h)
                    f.fall("teilZiel", L.teil_ziel, name, feld, px, py, fl, 12)
                    f.fall("kanteBei", L.kante_bei, tuple(r), px, py)
        for feld in range(n):
            for kante in L.KANTEN:
                t = f.fall("teilen", L.teilen, name, feld, kante, FLAECHEN[2], 12, umformen=_teilen_j)
                if t is not None:
                    f.fall("slotRects", L.slot_rects, t[0], FLAECHEN[2], 12)
    for raster, felder in ((12, [[0, 0, 6, 12], [6, 0, 6, 12]]), (48, [[0, 0, 24, 48], [24, 0, 24, 48]]),
                           (48, [[0, 0, 24, 48], [24, 0, 24, 24], [24, 24, 24, 24]]), (12, [[0, 0, 6, 6]]),
                           (48, [[0, 0, 30, 48], [30, 0, 18, 48]]), (12, [[0, 0, 12, 12], [0, 0, 6, 6]])):
        for standard in (True, False):
            f.fall("ansicht", L.ansicht, raster, felder, standard)
        f.fall("kuerzen", L.kuerzen, felder, raster)
    return f.liste


# Die Python-Seite rechnet in einem eigenen Prozess: Eigene Ansichten liegen in layout.py global, und im Gesamtlauf
# räumt sie ein Kern aus einem anderen Test im Hintergrund weg (Befund vom 12.12.: nur dort schlug der Test fehl).
REFERENZ = "import json, sys\nfrom tests.unit import test_demo as T\nprint(json.dumps(getattr(T, sys.argv[1])()))\n"


class RasterWieLayout(unittest.TestCase):
    """raster.js und layout.py liefern für dieselben Fälle dasselbe."""

    def setUp(self):
        if NODE is None:
            self.skipTest("node fehlt")

    def pruefen(self, wer):
        r = subprocess.run([sys.executable, "-c", REFERENZ, wer], cwd=WURZEL, capture_output=True, text=True,
                           timeout=120, check=True)
        faelle = json.loads(r.stdout)
        eingabe = json.dumps([[js, args] for js, args, _e in faelle])
        r = subprocess.run([NODE, "-e", LAEUFER, os.path.join(DEMO, "raster.js")], input=eingabe,
                           capture_output=True, text=True, timeout=60, check=True)
        aus = json.loads(r.stdout)
        self.assertEqual(len(aus), len(faelle))
        falsch = [(js, args, e, a) for (js, args, e), a in zip(faelle, aus) if a != e]
        self.assertEqual(falsch[:3], [], "%d von %d Fällen weichen ab" % (len(falsch), len(faelle)))
        return faelle

    def test_pixel_und_desktops(self):
        self.pruefen("faelle_pixel")

    def test_ordnen_wachsen_naechstes(self):
        self.pruefen("faelle_ordnen")

    def test_teilen_und_ansichten(self):
        faelle = self.pruefen("faelle_teilen")
        geteilt = [e["ok"][0] for js, _a, e in faelle if js == "teilen" and e.get("ok")]
        self.assertTrue(any(n.startswith(L.ANSICHT) for n in geteilt))     # eigene Ansichten waren dabei


class DemoDateien(unittest.TestCase):
    """Apps wie im System, Kopien der System-Seiten, nur eigene Dateien."""

    def test_apps_wie_apps_py(self):
        text = _lesen(DEMO, "apps.js")
        m = re.search(r"^window\.DemoApps = Object\.freeze\((\[.*\])\);\s*$", text, re.S | re.M)
        self.assertIsNotNone(m)
        felder = ("name", "titel", "beschreibung", "hinweis", "farbe", "zeichen", "stichwoerter", "url", "art")
        erwartet = []
        for a in apps.APPS:
            e = {k: a[k] for k in felder if k in a}
            e["leiste"] = apps.auf_der_leiste(a["farbe"], "dunkel")
            erwartet.append(e)
        self.assertEqual(json.loads(m.group(1)), erwartet)

    def test_rechner_und_notizen_wie_im_system(self):
        self.assertEqual(_lesen(DEMO, "apps", "rechner.css"), _lesen(SHELL, "rechner.css"))
        self.assertEqual(_lesen(DEMO, "apps", "notizen.css"), _lesen(SHELL, "notizen.css"))
        # Rechner: dieselbe Logik, nur ohne Token-Adresse und Bereit-Meldung (gibt es ohne Daemon nicht)
        system = [z for z in _lesen(SHELL, "rechner.js").splitlines()
                  if "history.replaceState" not in z and "window.Bereit.melden" not in z]
        self.assertEqual(_lesen(DEMO, "apps", "rechner.js").splitlines(), system)
        for name in ("rechner", "notizen"):
            koerper = lambda t: t.split("<body>", 1)[1]
            self.assertEqual(koerper(_lesen(DEMO, "apps", name + ".html")), koerper(_lesen(SHELL, name + ".html")), name)

    def test_nur_eigene_dateien(self):
        seiten = [os.path.join(DEMO, "index.html"), os.path.join(DEMO, "apps", "rechner.html"),
                  os.path.join(DEMO, "apps", "notizen.html")]
        for pfad in seiten:
            html = _lesen(pfad)
            csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html)
            self.assertIsNotNone(csp, pfad)
            regeln = dict((t.split(" ", 1) + [""])[:2] for t in (r.strip() for r in csp.group(1).split(";")) if t)
            self.assertEqual(regeln["default-src"], "'none'", pfad)
            self.assertEqual(regeln["script-src"], "'self'", pfad)
            self.assertEqual(regeln["style-src"], "'self'", pfad)
            self.assertNotIn("unsafe", csp.group(1), pfad)
            self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)", pfad)          # kein Inline-Script
            self.assertNotRegex(html, r"\son[a-z]+\s*=", pfad)                  # keine Inline-Handler
            self.assertNotRegex(html, r"\sstyle\s*=", pfad)                     # keine Inline-Styles
            for url in re.findall(r'(?:src|href)="([^"]+)"', html):
                self.assertNotRegex(url, r"^(?:[a-z]+:|//)", pfad)              # nur relative, eigene Adressen
        js = [os.path.join(DEMO, f) for f in ("raster.js", "apps.js", "demo.js")] + \
             [os.path.join(DEMO, "apps", f) for f in ("rechner.js", "notizen.js")]
        for pfad in js:
            text = _lesen(pfad)
            for verboten in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                             "fetch(", "XMLHttpRequest", "WebSocket", "setAttribute(\"style\""):
                self.assertNotIn(verboten, text, pfad)

    def test_keine_fremden_hosts_geladen(self):
        """Fremde Adressen stehen nur als Daten (Apps, Websuche) im Code; geladen wird keine: kein src mit http."""
        demo = _lesen(DEMO, "demo.js")
        self.assertNotRegex(demo, r"\.src\s*=\s*[\"']https?:")
        self.assertIn('SEITEN[i.app]', demo)


if __name__ == "__main__":
    unittest.main()
