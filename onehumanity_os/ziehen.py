"""Ziehen und Ablegen über Kacheln hinweg (PLAN.md 3zk, unser cog ab Patch 0025, tiles.ZIEHEN_AB).

WPE ist ohne DRAG_SUPPORT gebaut: Ziehen auf einem Bild, einem Verweis, einem ziehbaren Element oder einer Auswahl
löst nur Maus-Ereignisse aus. Unser cog bildet Ziehen und Ablegen in Web- und App-Kacheln nach (ein Skript in eigener
Welt, docs/webview.md „Ziehen und Ablegen“). Über die Kachel hinaus spricht er mit dem Daemon über ein Socket-Paar
(ONEHUMANITY_COG_ZIEHEN_FD), je Zeile druckbares ASCII:

    cog -> Daemon, als Quelle:
      start ART [TYP=BASE64 …]   Der Zeiger verlässt beim Ziehen die Ansicht (einmal je Ziehen, nur mit Daten).
                                 ART: auswahl, bild, link, element; TYP: text/plain, text/uri-list, text/html (UTF-8)
      lage X Y                   Lage des Zeigers in logischen Pixeln der Ansicht, auch außerhalb (höchstens alle 12 ms)
      drinnen                    wieder über der eigenen Ansicht
      ende X Y                   außerhalb losgelassen; cog wartet auf "fertig" (höchstens 4 s)
      abbruch | vorbei           abgebrochen (Esc, neue Seite) | doch in der eigenen Seite abgelegt
    cog -> Daemon, als Ziel:
      ueber-antwort N 0|1        Nimmt die Seite, was über ihr gezogen wird (dragover verhindert, Textfeld)?
      gefallen N 0|1             Hat sie es genommen?
    Daemon -> cog, als Quelle:
      ziel 0|1                   Das Ziel unter dem Zeiger nimmt es (cog zeigt den Zeiger mit „+“).
      fertig 0|1                 abgelegt oder nicht (die Seite bekommt dragend)
    Daemon -> cog, als Ziel:
      ueber N X Y TYPEN          Zeiger über der Seite (logische Pixel der Ansicht); TYPEN mit Komma, "Files:<MIME>"
                                 je Datei, "-" für keine
      weg                        Der Zeiger ist wieder weg.
      fallen N X Y [TYP=BASE64 …] [datei=BASE64 …]
                                 losgelassen; Dateien nur im Upload-Ordner der Kachel (cog prüft das noch einmal)

Was eine Seite zieht, ist nicht vertrauenswürdig, und eine andere Seite bekommt es: Der Daemon nimmt nur gültiges Base64
und UTF-8 in den Grenzen von cog, gibt Adressen (text/uri-list) nur mit http und https weiter und HTML nur neu
geschrieben aus erlaubten Elementen und Attributen (html_bereinigen: keine Skripte, Stile, Rahmen, Formulare oder
Ereignis-Attribute; Links nur http, https und mailto, Bilder nur http und https). Reine Funktionen.
"""
from __future__ import annotations

import base64
import binascii
import html
import os
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from .urlcheck import MAX_URL_LEN

ARTEN = ("auswahl", "bild", "link", "element")
TYPEN = ("text/plain", "text/uri-list", "text/html")
B64_MAX = 1024 * 1024        # Zeichen Base64 aller Typen zusammen (wie GRENZE im Skript der Seite)
ZEILE_MAX = len(b"start ") + 1100 * 1024     # längste Zeile von cog (OH_ZZ_START_MAX); längere fallen ganz weg
KOORD_MAX = 2 ** 31 - 1
N_MAX = 2 ** 31 - 1          # Nummer einer Anfrage an ein Ziel (zählt der Kern)
DATEIEN_MAX = 100            # wie cog (OH_ZZ_DATEIEN)
PFAD_MAX = 4096
ADRESSEN_MAX = 100           # so viele Adressen höchstens in text/uri-list
TIEFE_MAX = 100              # so tief verschachteltes HTML bleibt erhalten, darunter nur der Text
NOTIZ_MAX = 100000           # Byte Text höchstens für Notizen (wie notizen.MAX_EINFUEGEN)

ZEILE_WEG = b"weg\n"

_KOORD = rb"(-?[0-9]{1,10})"
_LAGE_RE = re.compile(rb"(lage|ende) " + _KOORD + rb" " + _KOORD)
_ANTWORT_RE = re.compile(rb"(ueber-antwort|gefallen) ([0-9]{1,10}) ([01])")
_TYP_RE = re.compile(rb"([a-z]+/[a-z-]+)=([A-Za-z0-9+/]*={0,2})")
_MIME_RE = re.compile(r"[A-Za-z0-9!#$&^_.+\-/]{0,127}")          # Token-Zeichen wie in dateiwahl
_STEUER_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_RAND = "".join(chr(i) for i in range(0x21))                     # Steuerzeichen und Leerzeichen am Rand einer Adresse


def _koord(b):
    v = int(b)
    return v if -KOORD_MAX - 1 <= v <= KOORD_MAX else None


def parse_zeile(zeile, basis=None):
    """Eine Zeile von cog (Bytes ohne Zeilenende) -> Ereignis oder None, wenn sie nicht genau so aussieht:
    ("start", art, daten) mit daten {Typ: Text}, schon bereinigt (relative Adressen gegen basis, die Adresse der
    Seite), ("lage", x, y), ("ende", x, y), ("drinnen",), ("abbruch",), ("vorbei",), ("ueber-antwort", n, ok),
    ("gefallen", n, ok)."""
    if not isinstance(zeile, (bytes, bytearray)) or len(zeile) > ZEILE_MAX:
        return None
    zeile = bytes(zeile)
    if zeile in (b"drinnen", b"abbruch", b"vorbei"):
        return (zeile.decode("ascii"),)
    m = _LAGE_RE.fullmatch(zeile)
    if m is not None:
        x, y = _koord(m.group(2)), _koord(m.group(3))
        return None if x is None or y is None else (m.group(1).decode("ascii"), x, y)
    m = _ANTWORT_RE.fullmatch(zeile)
    if m is not None:
        n = int(m.group(2))
        return (m.group(1).decode("ascii"), n, m.group(3) == b"1") if n <= N_MAX else None
    if zeile.startswith(b"start "):
        return _start(zeile, basis)
    return None


def _start(zeile, basis):
    teile = zeile.split(b" ")
    art = teile[1].decode("ascii", "replace")
    if art not in ARTEN:
        return None
    roh, summe = {}, 0
    for t in teile[2:]:
        m = _TYP_RE.fullmatch(t)
        if m is None:
            return None
        typ = m.group(1).decode("ascii")
        summe += len(m.group(2))
        if typ not in TYPEN or typ in roh or summe > B64_MAX:
            return None
        try:
            roh[typ] = base64.b64decode(m.group(2), validate=True).decode("utf-8")
        except (binascii.Error, ValueError):        # kein Base64, kein UTF-8
            return None
    return ("start", art, bereinigen(roh, basis))


def _b64_laenge(text):
    return (len(text.encode("utf-8")) + 2) // 3 * 4


def bereinigen(daten, basis=None):
    """Daten einer Seite für eine andere: nur bekannte Typen mit Inhalt; text/plain ohne NUL, text/uri-list nur mit
    http- und https-Adressen (uri_liste), text/html neu geschrieben (html_bereinigen), und nur, solange alles zusammen
    in B64_MAX passt (HTML fällt zuerst weg)."""
    aus = {}
    text = daten.get("text/plain")
    if isinstance(text, str) and text:
        text = text.replace("\x00", "")
        if text and _b64_laenge(text) <= B64_MAX:
            aus["text/plain"] = text
    liste = uri_liste(daten.get("text/uri-list"), basis)
    if liste and sum(_b64_laenge(v) for v in aus.values()) + _b64_laenge(liste) <= B64_MAX:
        aus["text/uri-list"] = liste
    roh = daten.get("text/html")
    if isinstance(roh, str) and roh:
        h = html_bereinigen(roh, basis)
        if h and sum(_b64_laenge(v) for v in aus.values()) + _b64_laenge(h) <= B64_MAX:
            aus["text/html"] = h
    return aus


def adresse(wert, schemata=("http", "https"), basis=None):
    """Eine Adresse aus fremden Daten -> die Adresse (relative gegen basis aufgelöst) oder None: nur mit einem der
    Schemata, http und https mit Host, ohne Steuerzeichen, höchstens MAX_URL_LEN Zeichen. Tab und Zeilenumbruch darin
    fallen weg wie im Browser („java\\nscript:“ ist javascript:)."""
    if not isinstance(wert, str):
        return None
    w = wert.replace("\t", "").replace("\n", "").replace("\r", "").strip(_RAND)
    if not w or len(w) > MAX_URL_LEN or _STEUER_RE.search(w):
        return None
    try:
        teile = urlsplit(w)
        if not teile.scheme and basis:
            w = urljoin(basis, w)
            teile = urlsplit(w)
    except ValueError:
        return None
    schema = teile.scheme.lower()
    if schema not in schemata or (schema in ("http", "https") and not teile.netloc):
        return None
    if len(w) > MAX_URL_LEN or _STEUER_RE.search(w):
        return None
    return w


def uri_liste(text, basis=None):
    """text/uri-list (RFC 2483): je Zeile eine Adresse, Kommentare (#) fallen weg, Adressen nur mit http und https
    (adresse), höchstens ADRESSEN_MAX. -> Zeilen mit CRLF, "" ohne eine Adresse."""
    if not isinstance(text, str):
        return ""
    gut = []
    for z in text.split("\n"):
        z = z.strip()
        if not z or z.startswith("#"):
            continue
        a = adresse(z, basis=basis)
        if a is not None:
            gut.append(a)
            if len(gut) >= ADRESSEN_MAX:
                break
    return "\r\n".join(gut)


# --- HTML ------------------------------------------------------------------------------------------------------------
# Erlaubte Elemente: Text, Gliederung, Listen, Tabellen, Links und Bilder. Elemente dazwischen fallen weg, ihr Text
# bleibt; die aus WEG fallen mit Inhalt weg. Attribute nur aus ATTRIBUTE (und GLOBAL), keine Stile, Klassen, Kennungen
# oder Ereignisse. Der Text wird neu maskiert; was am Ende offen ist, wird geschlossen.
ELEMENTE = frozenset((
    "a", "abbr", "b", "bdi", "bdo", "blockquote", "br", "caption", "cite", "code", "col", "colgroup", "dd", "del",
    "dfn", "div", "dl", "dt", "em", "figcaption", "figure", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "i", "img",
    "ins", "kbd", "li", "mark", "ol", "p", "pre", "q", "rp", "rt", "ruby", "s", "samp", "small", "span", "strike",
    "strong", "sub", "sup", "table", "tbody", "td", "tfoot", "th", "thead", "time", "tr", "tt", "u", "ul", "var",
    "wbr"))
LEER = frozenset(("br", "col", "hr", "img", "wbr"))
# HTML-Elemente ohne Inhalt (kein Ende): Sie zählen nie als offen, auch wenn sie nicht erlaubt sind
OHNE_ENDE = frozenset(("area", "base", "basefont", "bgsound", "br", "col", "embed", "frame", "hr", "img", "input",
                       "keygen", "link", "meta", "param", "source", "track", "wbr"))
WEG = frozenset(("applet", "audio", "canvas", "datalist", "dialog", "frameset", "head", "iframe", "map", "math",
                 "noembed", "noframes", "noscript", "object", "optgroup", "option", "script", "select", "style",
                 "svg", "template", "textarea", "title", "video", "xmp", "plaintext"))
ATTRIBUTE = {
    "a": ("href", "title"), "abbr": ("title",), "img": ("src", "alt", "title", "width", "height"),
    "td": ("colspan", "rowspan"), "th": ("colspan", "rowspan"), "col": ("span",), "colgroup": ("span",),
    "ol": ("start",),
}
GLOBAL = ("dir", "lang")
_ZAHL_RE = re.compile(r"[0-9]{1,4}")
_SPRACHE_RE = re.compile(r"[A-Za-z0-9-]{1,35}")


def _attribut(tag, name, wert, basis):
    """Wert eines erlaubten Attributs (schon geprüft) oder None."""
    if wert is None:
        return None
    if name == "href":
        return adresse(wert, ("http", "https", "mailto"), basis)
    if name == "src":
        return adresse(wert, ("http", "https"), basis)
    if name in ("width", "height", "colspan", "rowspan", "span", "start"):
        return wert if _ZAHL_RE.fullmatch(wert.strip()) else None
    if name == "dir":
        return wert.lower() if wert.lower() in ("ltr", "rtl", "auto") else None
    if name == "lang":
        return wert if _SPRACHE_RE.fullmatch(wert) else None
    return _STEUER_RE.sub("", wert)[:1000]          # alt, title: Text


class _Schreiber(HTMLParser):
    def __init__(self, basis):
        super().__init__(convert_charrefs=True)
        self.basis = basis
        self.aus = []
        self.offen = []             # offene erlaubte Elemente
        self.weg = 0                # Tiefe in einem Element aus WEG: nichts übernehmen

    def handle_starttag(self, tag, attrs):
        if self.weg:
            if tag in WEG and tag not in OHNE_ENDE:
                self.weg += 1
            return
        if tag in WEG:
            self.weg = 1
            return
        if tag not in ELEMENTE or (tag not in LEER and len(self.offen) >= TIEFE_MAX):
            return
        teile = [tag]
        erlaubt = ATTRIBUTE.get(tag, ()) + GLOBAL
        gesehen = set()
        for name, wert in attrs:
            if name not in erlaubt or name in gesehen:
                continue
            gesehen.add(name)
            w = _attribut(tag, name, wert, self.basis)
            if w is not None:
                teile.append('%s="%s"' % (name, html.escape(w, quote=True)))
        self.aus.append("<%s>" % " ".join(teile))
        if tag not in LEER:
            self.offen.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in OHNE_ENDE:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.weg:
            if tag in WEG and tag not in OHNE_ENDE:
                self.weg -= 1
            return
        if tag in LEER or tag not in self.offen:
            return
        while self.offen:
            t = self.offen.pop()
            self.aus.append("</%s>" % t)
            if t == tag:
                break

    def handle_data(self, data):
        if not self.weg and data:
            self.aus.append(html.escape(data.replace("\x00", ""), quote=False))

    def fertig(self):
        self.close()
        while self.offen:
            self.aus.append("</%s>" % self.offen.pop())
        return "".join(self.aus)


def html_bereinigen(text, basis=None):
    """HTML aus einer Seite für eine andere, neu geschrieben: nur ELEMENTE mit Attributen aus ATTRIBUTE und GLOBAL,
    Text maskiert, Kommentare und Deklarationen weg, Elemente aus WEG mit Inhalt weg. -> HTML ("" ohne Inhalt)."""
    if not isinstance(text, str) or not text:
        return ""
    s = _Schreiber(basis)
    try:
        s.feed(text)
        return s.fertig().strip()
    except Exception:               # html.parser wirft bei kaputten Deklarationen; dann lieber nichts
        return ""


# --- Zeilen an cog ---------------------------------------------------------------------------------------------------
def typen(daten):
    """Typen der Daten in fester Reihenfolge (für "ueber")."""
    return [t for t in TYPEN if daten.get(t)]


def datei_typ(name):
    """"Files:<MIME>" für eine Datei, nach der Endung wie in der Dateiauswahl; unbekannt: "Files:" (File.type leer wie
    im Browser)."""
    from .dateiwahl import MIME_TYPEN       # hier: dateiwahl lädt über app_eingang den Kern, der dieses Modul lädt
    endung = os.path.splitext(name or "")[1].lower()
    return "Files:" + MIME_TYPEN.get(endung, "")


def _pruefe_zahlen(n, x, y):
    for v, grenze in ((n, (1, N_MAX)), (x, (-KOORD_MAX - 1, KOORD_MAX)), (y, (-KOORD_MAX - 1, KOORD_MAX))):
        if isinstance(v, bool) or not isinstance(v, int) or not grenze[0] <= v <= grenze[1]:
            raise ValueError("ungültige Zahl")


def zeile_ziel(ok):
    return b"ziel 1\n" if ok else b"ziel 0\n"


def zeile_fertig(ok):
    return b"fertig 1\n" if ok else b"fertig 0\n"


def zeile_ueber(n, x, y, liste):
    """"ueber N X Y TYPEN": liste aus TYPEN und "Files:<MIME>"."""
    _pruefe_zahlen(n, x, y)
    for t in liste:
        if t not in TYPEN and not (isinstance(t, str) and t.startswith("Files:") and _MIME_RE.fullmatch(t[6:])):
            raise ValueError("ungültiger Typ")
    if len(liste) > DATEIEN_MAX + len(TYPEN):
        raise ValueError("zu viele Typen")
    return ("ueber %d %d %d %s\n" % (n, x, y, ",".join(liste) or "-")).encode("ascii")


def zeile_fallen(n, x, y, daten, pfade=()):
    """"fallen N X Y [TYP=BASE64 …] [datei=BASE64 …]": daten wie aus bereinigen, pfade absolut (im Upload-Ordner)."""
    _pruefe_zahlen(n, x, y)
    teile = ["fallen", "%d" % n, "%d" % x, "%d" % y]
    for t in TYPEN:
        if daten.get(t):
            teile.append(t + "=" + base64.b64encode(daten[t].encode("utf-8")).decode("ascii"))
    if len(pfade) > DATEIEN_MAX:
        raise ValueError("zu viele Dateien")
    for p in pfade:
        if not isinstance(p, str) or not p.startswith("/") or _STEUER_RE.search(p) or len(p.encode("utf-8")) > PFAD_MAX:
            raise ValueError("ungültiger Pfad")
        teile.append("datei=" + base64.b64encode(p.encode("utf-8")).decode("ascii"))
    return (" ".join(teile) + "\n").encode("ascii")


def notiz_text(daten):
    """Text für Notizen aus gezogenen Daten: text/plain, sonst die erste Adresse. None ohne beides oder wenn er nicht in
    eine Notiz passt (NOTIZ_MAX)."""
    text = daten.get("text/plain") or daten.get("text/uri-list", "").split("\r\n")[0]
    return text if text and len(text.encode("utf-8")) <= NOTIZ_MAX else None
