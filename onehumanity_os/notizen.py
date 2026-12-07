"""Notizen (G): mitgelieferte Offline-App. Jede Notiz ist eine Textdatei in ~/Dateien/Notizen.

Alles geht über dateien.Dateien (dir_fd, O_NOFOLLOW, Namensprüfung); diese Klasse legt nur fest, welcher
Ordner und welche Endungen gelten. Notizen erscheinen damit auch in der Dateien-Kachel und in der Suche.
"""
from __future__ import annotations

import time

from .core import ApiError
from .dateien import anzeige, endung, pruefe_name

ORDNER = "Notizen"
ENDUNGEN = (".txt", ".md")
MAX_TEXT = 200 * 1024            # Byte UTF-8 je Notiz
MAX_LISTE = 500
# Vorschlag 5: Textdatei aus Dateien in Notizen abgelegt. Höchstens so viele Byte (also auch höchstens so viele Zeichen,
# wie notiz.speichern annimmt); die Seite fügt den Text an der Schreibmarke ein und speichert wie beim Tippen.
MAX_EINFUEGEN = 100000


def einfuegbar(roh):
    """Text einer abgelegten Datei für eine Notiz: UTF-8 (Ungültiges als U+FFFD), Zeilenenden als \\n, ohne
    Steuerzeichen außer Tab und Zeilenumbruch (die nähme notiz.speichern nicht an)."""
    text = roh.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in text if c in "\n\t" or not (ord(c) < 0x20 or 0x7f <= ord(c) < 0xa0))


class Notizen:
    def __init__(self, dateien, uhr=time.time):
        self.dateien = dateien
        self.uhr = uhr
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
        """Ohne Namen: neue Notiz "Notiz JJJJ-MM-TT HH.MM.txt" (bei Gleichstand mit Zähler)."""
        data = text.encode("utf-8")
        if len(data) > MAX_TEXT:
            raise ApiError(413, "too_large", "Notiz zu groß (höchstens %d KB)" % (MAX_TEXT // 1024))
        if name is not None:
            return self.dateien.text_schreiben(ORDNER, self._name(name), data)
        basis = time.strftime("Notiz %Y-%m-%d %H.%M", time.localtime(self.uhr()))
        for i in range(1, 100):
            kandidat = basis + (".txt" if i == 1 else " (%d).txt" % i)
            try:
                return self.dateien.text_schreiben(ORDNER, kandidat, data, neu=True)
            except ApiError as e:
                if e.code != "exists":
                    raise
        raise ApiError(409, "exists", "zu viele Notizen mit demselben Zeitstempel")

    def umbenennen(self, name, neu):
        return self.dateien.umbenennen(ORDNER, self._name(name), neu)

    def loeschen(self, name):
        return self.dateien.loeschen(ORDNER, self._name(name))
