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


class Notizen:
    def __init__(self, dateien, uhr=time.time):
        self.dateien = dateien
        self.uhr = uhr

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
