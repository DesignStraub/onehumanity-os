"""Notizen (G): mitgelieferte Offline-App. Jede Notiz ist eine Textdatei in ~/Dateien/Notizen.

Alles geht über dateien.Dateien (dir_fd, O_NOFOLLOW, Namensprüfung); diese Klasse legt nur fest, welcher
Ordner und welche Endungen gelten. Notizen erscheinen damit auch in der Dateien-Kachel und in der Suche.
"""
from __future__ import annotations

import re
import time
import unicodedata

from .core import ApiError
from .dateien import anzeige, endung, pruefe_name

ORDNER = "Notizen"
ENDUNGEN = (".txt", ".md")
MAX_TEXT = 200 * 1024            # Byte UTF-8 je Notiz
MAX_LISTE = 500
# Vorschlag 5: Textdatei aus Dateien in Notizen abgelegt. Höchstens so viele Byte (also auch höchstens so viele Zeichen,
# wie notiz.speichern annimmt); die Seite fügt den Text an der Schreibmarke ein und speichert wie beim Tippen.
MAX_EINFUEGEN = 100000
# Name aus der ersten Zeile (3zh, 21.12.): höchstens so viele Zeichen; Notizen mit automatischem Namen oder mit dem
# Namen ihrer ersten Zeile folgen ihr beim Speichern (wie die Titel in Notiz-Apps). Automatisch heißt eine Notiz, solange
# sie keine brauchbare erste Zeile hat: "Notiz 2026-12-21 01.50" (englisch "Note …").
MAX_TITEL = 60
PRAEFIX = {"de": "Notiz", "en": "Note"}
_AUTOMATISCH = re.compile(r"^(?:Notiz|Note) \d{4}-\d{2}-\d{2} \d{2}\.\d{2}$")
_ZAEHLER = re.compile(r" \((\d{1,2})\)$")
_WEG = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")


def titel_aus_text(text):
    """Name einer Notiz aus ihrer ersten Zeile mit Text: / und \\ als Leerzeichen, ohne Steuerzeichen, Leerraum
    zusammengefasst, ohne führende Punkte; länger als MAX_TITEL Zeichen an einer Wortgrenze gekürzt. Ohne brauchbaren
    Text None. Reine Funktion; das Ergebnis besteht pruefe_name (auch mit " (99)" und Endung)."""
    for zeile in text.split("\n"):
        t = unicodedata.normalize("NFC", zeile).replace("/", " ").replace("\\", " ")
        t = "".join(" " if c.isspace() else c for c in t if unicodedata.category(c) not in _WEG)
        t = " ".join(t.split()).lstrip(". ")
        if not t:
            continue
        if len(t) > MAX_TITEL:
            kurz = t[:MAX_TITEL]
            wort = kurz.rfind(" ")
            t = kurz[:wort] if wort >= MAX_TITEL // 2 else kurz
            t = t.rstrip(" ,;:-–—")
        return t or None
    return None


def _ohne_zaehler(basis):
    return _ZAEHLER.sub("", basis)


def _steht_fuer(basis, titel):
    """Steht der Name (ohne Endung) für den Titel: genau so oder mit Zähler " (2)" dahinter? Der Titel selbst darf auf
    " (2)" enden ("Kapitel (2)"); bis zur Durchsicht vom 21.12. zählte nur der Name ohne Zähler."""
    return titel == basis or titel == _ohne_zaehler(basis)


def einfuegbar(roh):
    """Text einer abgelegten Datei für eine Notiz: UTF-8 (Ungültiges als U+FFFD), Zeilenenden als \\n, ohne
    Steuerzeichen außer Tab und Zeilenumbruch (die nähme notiz.speichern nicht an)."""
    text = roh.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in text if c in "\n\t" or not (ord(c) < 0x20 or 0x7f <= ord(c) < 0xa0))


class Notizen:
    def __init__(self, dateien, uhr=time.time, sprache=lambda: "de"):
        self.dateien = dateien
        self.uhr = uhr
        self.sprache = sprache        # für den automatischen Namen ("de" oder "en")
        self.ein = (0, "")     # (Nummer, Text): zuletzt in Notizen abgelegte Textdatei (Vorschlag 5, warte)

    def einfuegen(self, text):
        """Text aus einer in Notizen abgelegten Datei (schon einfuegbar): Die Seite holt ihn mit dem nächsten
        Long-Poll und fügt ihn an der Schreibmarke ein. Gibt seine Nummer zurück."""
        def setzen():
            self.ein = (self.ein[0] + 1, text)
        self.dateien.wecken(setzen)
        return self.ein[0]

    def warte(self, seit, ein, timeout=25.0):
        """Long-Poll der Seite: zurück, sobald sich in ~/Dateien etwas ändert (Version != seit) oder es neuen Text
        zum Einfügen gibt (Nummer != ein)."""
        self.dateien.warte_bis(lambda: self.dateien.version != seit or self.ein[0] != ein, timeout)

    def _name(self, name):
        name = pruefe_name(name)
        if endung(name) not in ENDUNGEN:
            raise ApiError(400, "bad_name", "Notizen sind .txt- oder .md-Dateien")
        return name

    def liste(self):
        alle = self.dateien.liste()
        out = [{"name": d["name"], "titel": d["anzeige"], "geaendert": d["geaendert"], "groesse": d["groesse"]}
               for d in alle["dateien"] if d["ordner"] == ORDNER and endung(d["name"]) in ENDUNGEN]
        return {"ordner": ORDNER, "notizen": out[:MAX_LISTE], "version": alle["version"]}

    def lesen(self, name):
        name = self._name(name)
        data, _typ, _mime, zu_gross = self.dateien.inhalt(ORDNER, name, limit=MAX_TEXT)
        if zu_gross:
            raise ApiError(413, "too_large", "Notiz zu groß (höchstens %d KB)" % (MAX_TEXT // 1024))
        return {"name": name, "titel": anzeige(name), "text": data.decode("utf-8", "replace")}

    def speichern(self, text, name=None):
        """Ohne Namen: neue Notiz, benannt nach ihrer ersten Zeile (titel_aus_text), ohne sie "Notiz JJJJ-MM-TT
        HH.MM.txt"; bei Gleichstand mit Zähler " (2)". Mit Namen: überschreiben; heißt die Notiz automatisch oder wie ihre
        bisherige erste Zeile (Zähler zählt nicht), folgt ihr Name der neuen ersten Zeile. Wer sie selbst anders
        benannt hat, behält den Namen. Leer gemacht (keine brauchbare Zeile mehr), bekommt eine solche Notiz wieder einen
        automatischen Namen und folgt so der nächsten ersten Zeile. Rückgabe {"ordner", "name"} mit dem Namen danach."""
        data = text.encode("utf-8")
        if len(data) > MAX_TEXT:
            raise ApiError(413, "too_large", "Notiz zu groß (höchstens %d KB)" % (MAX_TEXT // 1024))
        titel = titel_aus_text(text)
        if name is not None:
            name = self._name(name)
            folgt = self._folgt(name)                  # liest den bisherigen Text, also vor dem Schreiben
            r = self.dateien.text_schreiben(ORDNER, name, data)
            if folgt and titel is not None and not _steht_fuer(anzeige(name), titel):
                r = self._umbenennen_frei(name, titel) or r
            elif folgt and titel is None and not _AUTOMATISCH.match(_ohne_zaehler(anzeige(name))):
                r = self._umbenennen_frei(name, self._automatisch()) or r
            return r
        basis = titel or self._automatisch()
        for i in range(1, 100):
            kandidat = basis + (".txt" if i == 1 else " (%d).txt" % i)
            try:
                return self.dateien.text_schreiben(ORDNER, kandidat, data, neu=True)
            except ApiError as e:
                if e.code != "exists":
                    raise
        raise ApiError(409, "exists", "zu viele Notizen mit diesem Namen")

    def _automatisch(self):
        """Automatischer Name ohne Endung: "Notiz JJJJ-MM-TT HH.MM" (englisch "Note …")."""
        praefix = PRAEFIX.get(self.sprache(), PRAEFIX["de"])
        return time.strftime(praefix + " %Y-%m-%d %H.%M", time.localtime(self.uhr()))

    def _folgt(self, name):
        """Folgt der Name der ersten Zeile? Ja, wenn er automatisch ist oder für den Titel des bisherigen Texts steht
        (_steht_fuer). Ohne bisherigen Titel (leere Datei) nein: Dann weiß niemand, ob man ihn selbst gewählt hat."""
        basis = anzeige(name)
        if _AUTOMATISCH.match(_ohne_zaehler(basis)):
            return True
        try:
            alt, _typ, _mime, _zu_gross = self.dateien.inhalt(ORDNER, name, limit=MAX_TEXT)
        except ApiError:
            return False                    # neu unter diesem Namen oder nicht lesbar: so lassen
        alt_titel = titel_aus_text(alt.decode("utf-8", "replace"))
        return alt_titel is not None and _steht_fuer(basis, alt_titel)

    def _umbenennen_frei(self, name, titel):
        """Umbenennen auf titel, sonst "titel (2)" … – None, wenn alles vergeben ist (dann bleibt der Name)."""
        for i in range(1, 100):
            neu = titel if i == 1 else "%s (%d)" % (titel, i)
            if neu + name[name.rfind("."):] == name:
                return None
            try:
                return self.dateien.umbenennen(ORDNER, name, neu)
            except ApiError as e:
                if e.code != "exists":
                    raise
        return None

    def umbenennen(self, name, neu):
        return self.dateien.umbenennen(ORDNER, self._name(name), neu)

    def loeschen(self, name):
        return self.dateien.loeschen(ORDNER, self._name(name))
