"""Leiste unten: Elemente und ihr Ort, Form, Farbe, Uhr – Katalog, Standard und Prüfung.

Reine Funktionen, kennen weder Sway noch HTTP (Unit-Tests: tests/unit/test_leiste.py).
Die Leiste ist selbst eine Webview (shell/index.html). Sie liest ihre Einstellung aus dem Zustand
(GET /api/state, Feld "leiste") und folgt jeder Änderung sofort (Long-Poll). Gespeichert wird sie in
einstellungen.json unter "leiste" (einstellungen.py), geändert über den Befehl leiste.setzen
(Einstellungs-Kachel oder onectl).

Jedes Element steht an einem Ort: links, mitte, rechts oder aus (ausgeblendet). Innerhalb eines Ortes
gilt die Reihenfolge der Liste. Form "schwebend": eine runde Leiste mittig, die Orte nacheinander mit
Trennstrich. Form "breit": volle Breite, links am linken Rand, mitte in der Mitte, rechts am rechten Rand.
"""
from __future__ import annotations

import re

FARBE_RE = re.compile(r"^#[0-9a-f]{6}$")
# Elemente in Standard-Reihenfolge: (Name, Titel)
ELEMENTE = [("suche", "Suche und Adresse"), ("desktops", "Desktops"), ("layouts", "Aufteilungen"),
            ("favoriten", "Favoriten"), ("uhr", "Uhr"), ("einstellungen", "Einstellungen"),
            ("energie", "Ein/Aus")]
NAMEN = tuple(n for n, _t in ELEMENTE)
ORTE = ("links", "mitte", "rechts", "aus")
FORMEN = [("schwebend", "Schwebend"), ("breit", "Volle Breite")]
# Vorschläge in der Einstellungs-Kachel; jede andere Farbe #rrggbb ist auch erlaubt.
FARBEN = [("Weiß", "#ffffff"), ("Nebel", "#f2f2f7"), ("Sand", "#f4eee3"), ("Salbei", "#e4ece1"),
          ("Himmel", "#e2ecf6"), ("Flieder", "#ece7f6"), ("Graphit", "#3a3a3c"), ("Nacht", "#1c1c1e")]
STANDARD_ORTE = {"suche": "links", "desktops": "links", "layouts": "links", "favoriten": "mitte",
                 "uhr": "rechts", "einstellungen": "rechts", "energie": "rechts"}
STANDARD = {"farbe": "#ffffff", "form": "schwebend", "datum": True, "sekunden": False, "animationen": True}
SCHALTER = ("datum", "sekunden", "animationen")
SCHLUESSEL = tuple(STANDARD) + ("elemente",)
MAX_TEXT = 300                  # Länge der Textform von "elemente" (onectl, Befehl leiste.setzen)


def _kurz(wert):
    return repr(wert)[:40]


def pruefe_elemente(liste):
    """Liste von {"name", "ort"}: bekannte Namen, je höchstens einmal, gültige Orte."""
    if not isinstance(liste, list) or len(liste) > len(NAMEN):
        raise ValueError("leiste.elemente: Liste mit höchstens %d Einträgen erwartet" % len(NAMEN))
    gesehen, aus = set(), []
    for e in liste:
        if not isinstance(e, dict) or set(e) != {"name", "ort"}:
            raise ValueError("leiste.elemente: Einträge mit genau name und ort erwartet")
        if not isinstance(e["name"], str) or e["name"] not in NAMEN:
            raise ValueError("leiste.elemente: unbekanntes Element %s (bekannt: %s)" % (_kurz(e["name"]), ", ".join(NAMEN)))
        if e["name"] in gesehen:
            raise ValueError("leiste.elemente: %s doppelt" % e["name"])
        if not isinstance(e["ort"], str) or e["ort"] not in ORTE:
            raise ValueError("leiste.elemente: Ort von %s muss einer von %s sein" % (e["name"], ", ".join(ORTE)))
        gesehen.add(e["name"])
        aus.append({"name": e["name"], "ort": e["ort"]})
    return aus


def pruefe(obj):
    """Gespeicherte oder gesendete Einstellung prüfen (Teilmenge erlaubt). Rückgabe: geprüfte Kopie.
    Wirft ValueError mit einer Meldung für Menschen."""
    if not isinstance(obj, dict):
        raise ValueError("leiste: Objekt erwartet")
    fremd = sorted(str(k) for k in set(obj) - set(SCHLUESSEL))
    if fremd:
        raise ValueError("leiste: unbekannte Schlüssel: %s" % ", ".join(k[:40] for k in fremd))
    aus = {}
    if "farbe" in obj:
        if not (isinstance(obj["farbe"], str) and FARBE_RE.match(obj["farbe"])):
            raise ValueError("leiste.farbe: Farbe #rrggbb erwartet (Kleinbuchstaben)")
        aus["farbe"] = obj["farbe"]
    if "form" in obj:
        if not isinstance(obj["form"], str) or obj["form"] not in dict(FORMEN):
            raise ValueError("leiste.form: eine von %s" % ", ".join(dict(FORMEN)))
        aus["form"] = obj["form"]
    for k in SCHALTER:
        if k in obj:
            if not isinstance(obj[k], bool):
                raise ValueError("leiste.%s: true oder false erwartet" % k)
            aus[k] = obj[k]
    if "elemente" in obj:
        aus["elemente"] = pruefe_elemente(obj["elemente"])
    return aus


def wirksam(gespeichert=None):
    """Vollständige Einstellung aus Standard und (geprüften) gespeicherten Werten. Elemente: gespeicherte
    Reihenfolge, fehlende (z. B. in einer späteren Version neu hinzugekommene) an ihrem Standardort dahinter."""
    gespeichert = gespeichert or {}
    w = dict(STANDARD)
    w.update({k: v for k, v in gespeichert.items() if k != "elemente"})
    liste = [dict(e) for e in gespeichert.get("elemente", [])]
    da = {e["name"] for e in liste}
    liste += [{"name": n, "ort": STANDARD_ORTE[n]} for n in NAMEN if n not in da]
    w["elemente"] = liste
    return w


def elemente_aus_text(text):
    """'suche:links, uhr:rechts, energie:aus' -> geprüfte Liste (Textform für onectl und leiste.setzen)."""
    if not isinstance(text, str) or len(text) > MAX_TEXT:
        raise ValueError("leiste.elemente: Text mit höchstens %d Zeichen erwartet" % MAX_TEXT)
    liste = []
    for teil in text.split(","):
        teil = teil.strip()
        if not teil:
            continue
        name, sep, ort = teil.partition(":")
        if not sep:
            raise ValueError("leiste.elemente: name:ort erwartet, z. B. uhr:rechts (nicht %s)" % _kurz(teil))
        liste.append({"name": name.strip(), "ort": ort.strip()})
    if not liste:
        raise ValueError("leiste.elemente: mindestens ein Element angeben, z. B. uhr:rechts")
    return pruefe_elemente(liste)


def elemente_als_text(liste):
    return ",".join("%s:%s" % (e["name"], e["ort"]) for e in liste)


def katalog():
    """Für die Einstellungs-Kachel: Elemente, Orte, Formen und Farbvorschläge."""
    return {"katalog": [{"name": n, "titel": t} for n, t in ELEMENTE],
            "orte": list(ORTE),
            "formen": [{"name": n, "titel": t} for n, t in FORMEN],
            "farben": [{"name": f, "titel": t} for t, f in FARBEN]}
