"""Leiste: Elemente und ihr Ort, Rand, Form, Farbe, Uhr – Katalog, Standard und Prüfung.

Reine Funktionen, kennen weder Sway noch HTTP (Unit-Tests: tests/unit/test_leiste.py).
Die Leiste ist selbst eine Webview (shell/index.html). Sie liest ihre Einstellung aus dem Zustand
(GET /api/state, Feld "leiste") und folgt jeder Änderung sofort (Long-Poll). Gespeichert wird sie in
einstellungen.json unter "leiste" (einstellungen.py), geändert über den Befehl leiste.setzen
(Einstellungs-Kachel oder onectl).

Jedes Element steht an einem Ort: links, mitte, rechts oder aus (ausgeblendet). Innerhalb eines Ortes
gilt die Reihenfolge der Liste. Form "schwebend": eine runde Leiste mittig, die Orte nacheinander mit
Trennstrich. Form "breit": volle Breite, links am linken Rand, mitte in der Mitte, rechts am rechten Rand.

Ausblenden (7.12.): Mit "ausblenden" bekommen die Kacheln die ganze Höhe, die Leiste verschwindet und kommt, wenn
der Zeiger eine Weile an ihrem Rand ruht. Das kann nur die Leiste als Ebene mit unserem cog ab Patch 0009
(cog_lage, tiles.LEISTE_PLUS_AB); sonst bleibt sie stehen.

Rand (11.12., PLAN.md 3y): Die Leiste liegt unten (Standard) oder oben. Als Ebene kann das nur unser cog ab Patch 0020
(tiles.LEISTE_RAND_AB), als Fenster (älteres cog) immer; sonst bleibt sie unten.
Links und rechts (14.12., PLAN.md 3zd): eine senkrechte Leiste, nur als Ebene mit Raum für Tipps und unserem cog ab
Patch 0021 (tiles.LEISTE_SEITE_AB); sonst bleibt sie unten. Die Orte links, mitte und rechts der Elemente stehen dann
oben, in der Mitte und unten. Menüs und Texte stehen im durchsichtigen Raum neben ihr; nur ein offenes Menü dort nimmt
Klicks an (cog_raum).
"""
from __future__ import annotations

import re

FARBE_RE = re.compile(r"^#[0-9a-f]{6}$")
# Elemente in Standard-Reihenfolge: (Name, Titel). Jedes ist optional (Ort "aus"); alles, was sie zeigen
# oder auslösen, geht auch über die Suche und die Einstellungs-Kachel. Gerätesymbole (netz, bluetooth, ton,
# akku) erscheinen nur, wenn es das Gerät gibt (geraete.py); ein Klick öffnet den passenden Bereich der
# Einstellungen.
# desktops (10.12., PLAN.md 3p): jeder Desktop als kleine Ansicht, jedes Fenster als Feld in seiner Farbe (kein Logo,
# kein Name; der steht beim Zeigen da). Klick holt ein Fenster nach vorn, Klick auf ein freies Feld öffnet dort die
# Suche, Ziehen tauscht die Plätze, Rechtsklick wählt die Aufteilung.
# fenster: „+“ – zeigt, solange der Zeiger darauf liegt, wohin das nächste Fenster käme (in der kleinen Ansicht und auf
# dem Bildschirm); ein Klick öffnet die Suche genau dort.
# adresse: das aktive Fenster – Zurück, bei Webseiten die Domain (nur als Text, Schutz vor Täuschung), Schließen.
# Seit 11.12. (PLAN.md 3u) Standard aus: Das hat jetzt jedes Fenster selbst in seiner Kopfleiste (cog-Patch 0018), wo
# man es braucht; unten war es auf großen Bildschirmen weit weg (deine Rückmeldung: überflüssig).
# anheften: Leiste anheften oder automatisch ausblenden (Schalter "ausblenden").
ELEMENTE = [("desktops", "Desktops"), ("fenster", "Neues Fenster"),
            ("layouts", "Aufteilungen"), ("anpassen", "Aufteilung anpassen"), ("adresse", "Aktives Fenster"),
            ("favoriten", "Favoriten"), ("netz", "Netzwerk"), ("bluetooth", "Bluetooth"), ("ton", "Lautstärke"),
            ("akku", "Akku"), ("uhr", "Uhr"), ("inbox", "Inbox"), ("anheften", "Anheften"),
            ("einstellungen", "Einstellungen"), ("energie", "Ein/Aus")]
NAMEN = tuple(n for n, _t in ELEMENTE)
# Bis 7.12. gab es "suche" (Suchfeld mit der Adresse; entfernt, die Adresse zeigt jetzt "adresse"), bis 10.12.
# "kacheln" (die Fensterliste mit Namen; jetzt zeigen die Desktops jedes Fenster als Farbfeld). Gespeicherte
# Einstellungen damit bleiben gültig: Der Eintrag fällt beim Prüfen weg.
ALTE_NAMEN = ("suche", "kacheln")
ORTE = ("links", "mitte", "rechts", "aus")
FORMEN = [("schwebend", "Schwebend"), ("breit", "Volle Breite")]
RAENDER = [("unten", "Unten"), ("oben", "Oben"), ("links", "Links"), ("rechts", "Rechts")]
SENKRECHT = ("links", "rechts")       # Ränder mit senkrechter Leiste
# Zusätzliches Rechteck der Eingabe neben der senkrechten Leiste (cog_raum): Koordinaten in der Seite der Leiste
RAUM_MAX = 16384
# Vorschläge in der Einstellungs-Kachel; jede andere Farbe #rrggbb ist auch erlaubt.
FARBEN = [("Schwarz", "#000000"), ("Weiß", "#ffffff"), ("Graphit", "#1c1c1e"), ("Grau", "#3a3a3c"),
          ("Nebel", "#f2f2f7"), ("Sand", "#f4eee3"), ("Salbei", "#e4ece1"), ("Himmel", "#e2ecf6")]
# Standard seit 7.12. spät (dein Wunsch: weniger, dafür breitere Knöpfe): "Aufteilung anpassen" und "Anheften" aus.
# Anpassen geht weiter mit Super+R, über die Suche und im Menü der Aufteilungen, Anheften in Einstellungen › Leiste;
# dort lassen sich beide wieder in die Leiste holen.
# Seit 10.12. (PLAN.md 3p, deine Rückmeldung: die Leiste ergab immer noch keinen Sinn, keine Logos, die Farben, leicht
# neue Fenster, nie Überlappungen): links die Desktops im Kleinen und „+“, in der Mitte das aktive Fenster und die
# Favoriten, rechts das System. Die Aufteilungen wählt man per Rechtsklick auf die kleine Ansicht (oder Super+R zum
# Anpassen); der Knopf dafür lässt sich in Einstellungen › Leiste wieder einschalten.
STANDARD_ORTE = {"desktops": "links", "fenster": "links", "layouts": "aus", "anpassen": "aus",
                 "adresse": "aus", "favoriten": "mitte", "netz": "rechts", "bluetooth": "rechts", "ton": "rechts",
                 "akku": "rechts", "uhr": "rechts", "inbox": "rechts", "anheften": "aus", "einstellungen": "rechts",
                 "energie": "rechts"}
# Fassung der gespeicherten Anordnung (elemente). 2 seit der Fensterliste (8.12. abends), 3 seit der kleinen Ansicht
# (10.12.): Eine Anordnung von davor gilt einmal nicht mehr (einstellungen.py beim Laden, angleichen); Farbe, Form und
# Schalter bleiben. 4 seit der Kopfleiste (11.12., PLAN.md 3u): Eine Anordnung der Fassung 3 bleibt, nur das aktive
# Fenster geht einmal aus. 5 seit 22.12. (PLAN.md 3zk, „das Plus unten in die Leiste mit rein“; in den Feldern gibt es
# keins mehr): „+“ kommt einmal direkt hinter die Desktops, an ihren Ort; der Rest der Anordnung bleibt.
FASSUNG = 5
# prozent: Ladezustand des Akkus auch als Zahl neben dem Symbol; ausblenden: siehe oben (Standard: angeheftet)
STANDARD = {"farbe": "#000000", "form": "schwebend", "rand": "unten", "datum": True, "sekunden": False,
            "animationen": True, "prozent": True, "ausblenden": False}
SCHALTER = ("datum", "sekunden", "animationen", "prozent", "ausblenden")
SCHLUESSEL = tuple(STANDARD) + ("elemente", "fassung")
MAX_TEXT = 300                  # Länge der Textform von "elemente" (onectl, Befehl leiste.setzen)


def _kurz(wert):
    return repr(wert)[:40]


def pruefe_elemente(liste):
    """Liste von {"name", "ort"}: bekannte Namen, je höchstens einmal, gültige Orte. Einträge mit einem früheren
    Namen (ALTE_NAMEN) fallen weg."""
    if not isinstance(liste, list) or len(liste) > len(NAMEN) + len(ALTE_NAMEN):
        raise ValueError("leiste.elemente: Liste mit höchstens %d Einträgen erwartet" % len(NAMEN))
    gesehen, aus = set(), []
    for e in liste:
        if not isinstance(e, dict) or set(e) != {"name", "ort"}:
            raise ValueError("leiste.elemente: Einträge mit genau name und ort erwartet")
        if e["name"] in ALTE_NAMEN:
            if e["name"] in gesehen:
                raise ValueError("leiste.elemente: %s doppelt" % e["name"])
            gesehen.add(e["name"])
            continue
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
    if "rand" in obj:
        if not isinstance(obj["rand"], str) or obj["rand"] not in dict(RAENDER):
            raise ValueError("leiste.rand: einer von %s" % ", ".join(dict(RAENDER)))
        aus["rand"] = obj["rand"]
    for k in SCHALTER:
        if k in obj:
            if not isinstance(obj[k], bool):
                raise ValueError("leiste.%s: true oder false erwartet" % k)
            aus[k] = obj[k]
    if "elemente" in obj:
        aus["elemente"] = pruefe_elemente(obj["elemente"])
    if "fassung" in obj:
        f = obj["fassung"]
        if not isinstance(f, int) or isinstance(f, bool) or not 1 <= f <= FASSUNG:
            raise ValueError("leiste.fassung: Zahl 1 bis %d erwartet" % FASSUNG)
        aus["fassung"] = f
    return aus


def _plus_zu_den_desktops(elemente):
    """Fassung 5: "fenster" („+“) direkt hinter "desktops", an deren Ort – wenn beide zu sehen sind (oder „+“ in der
    Liste fehlt). Ausgeblendetes bleibt aus. Rückgabe: neue Liste."""
    liste = [dict(e) for e in elemente]
    d, f = _stelle(liste, "desktops"), _stelle(liste, "fenster")
    if d is None or liste[d]["ort"] == "aus" or (f is not None and liste[f]["ort"] == "aus"):
        return liste
    plus = liste.pop(f) if f is not None else {"name": "fenster"}
    d = _stelle(liste, "desktops")
    liste.insert(d + 1, dict(plus, ort=liste[d]["ort"]))
    return liste


def angleichen(gespeichert):
    """Gespeicherte Einstellung einer älteren Fassung (geprüft). Bis Fassung 2 gilt ihre Anordnung der Elemente nicht
    mehr, der Rest bleibt. Fassung 3: Die Anordnung bleibt, nur "adresse" kommt aus (seit 3u). Fassung 3 und 4: „+“
    kommt direkt hinter die Desktops (seit 3zk). Rückgabe: angeglichene Kopie, ohne Änderung dieselben Werte."""
    fassung = gespeichert.get("fassung", 1) if gespeichert else FASSUNG
    if not gespeichert or "elemente" not in gespeichert or fassung >= FASSUNG:
        return gespeichert
    if fassung < 3:
        return {k: v for k, v in gespeichert.items() if k not in ("elemente", "fassung")}
    elemente = gespeichert["elemente"]
    if fassung == 3:
        elemente = [dict(e, ort="aus") if e["name"] == "adresse" else dict(e) for e in elemente]
    return dict(gespeichert, fassung=FASSUNG, elemente=_plus_zu_den_desktops(elemente))


def _stelle(liste, name):
    for i, e in enumerate(liste):
        if e["name"] == name:
            return i
    return None


def wirksam(gespeichert=None):
    """Vollständige Einstellung aus Standard und (geprüften) gespeicherten Werten. Elemente: gespeicherte
    Reihenfolge. Fehlende (z. B. in einer späteren Version neu hinzugekommene) kommen an ihren Standardort:
    hinter ihren nächsten Vorgänger der Standard-Reihenfolge an diesem Ort, sonst vor den nächsten Nachfolger,
    sonst ans Ende. So landen neue Gerätesymbole links neben der Uhr und nicht hinter Ein/Aus."""
    gespeichert = gespeichert or {}
    w = dict(STANDARD)
    w.update({k: v for k, v in gespeichert.items() if k not in ("elemente", "fassung")})
    liste = [dict(e) for e in gespeichert.get("elemente", [])]
    for i, n in enumerate(NAMEN):
        if _stelle(liste, n) is not None:
            continue
        ort, pos = STANDARD_ORTE[n], None
        for v in reversed(NAMEN[:i]):
            j = _stelle(liste, v)
            if j is not None and liste[j]["ort"] == ort:
                pos = j + 1
                break
        if pos is None:
            for v in NAMEN[i + 1:]:
                j = _stelle(liste, v)
                if j is not None and liste[j]["ort"] == ort:
                    pos = j
                    break
        liste.insert(len(liste) if pos is None else pos, {"name": n, "ort": ort})
    w["elemente"] = liste
    return w


def elemente_aus_text(text):
    """'desktops:links, uhr:rechts, energie:aus' -> geprüfte Liste (Textform für onectl und leiste.setzen)."""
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


def cog_lage(ausblenden, sichtbar, tipp, verdeckt):
    """Was die Leiste als Ebene (cog ab Patch 0009) sein soll, als Befehlsbytes für ihr cog: (Ebene, Eingabe).
    Ebene b"o": über den Fenstern, b"u": darunter. Eingabe b"z": die Leiste nimmt Zeiger und Klicks an, b"v": nur ein
    Streifen an ihrem Rand, welcher es auch ist (ausgeblendet: ruht der Zeiger dort, holt die Seite die Leiste).
    Verdeckt (gesperrt, Einrichtung): immer unter den Fenstern, also unter der Sperr-Seite. Ausblenden: immer über den
    Fenstern (die Kacheln haben die ganze Höhe). Angeheftet: darunter, nur für einen Tipp darüber (er steht über der
    Leiste, also über dem unteren Rand der Kacheln)."""
    if verdeckt:
        return b"u", b"z"
    if ausblenden:
        return b"o", (b"z" if sichtbar else b"v")
    return (b"o" if tipp else b"u"), b"z"


def pruefe_raum(x, y, b, h):
    """Rechteck eines Menüs oder Texts neben der senkrechten Leiste (leiste.raum) in Pixeln der Seite der Leiste:
    ganze Zahlen, x und y ab 0, Breite und Höhe ab 1, alles höchstens RAUM_MAX. Rückgabe (x, y, b, h); wirft
    ValueError."""
    werte = (x, y, b, h)
    for name, wert, kleinster in zip("xybh", werte, (0, 0, 1, 1)):
        if isinstance(wert, bool) or not isinstance(wert, int) or not kleinster <= wert <= RAUM_MAX:
            raise ValueError("leiste.raum: %s muss eine ganze Zahl von %d bis %d sein" % (name, kleinster, RAUM_MAX))
    return werte


def cog_raum(rechteck):
    """Befehl für das cog der senkrechten Leiste (Patch 0021): Dieses Rechteck der Seite (ein offenes Menü, ein Text neben
    der Leiste) nimmt zusätzlich Klicks an, solange die Leiste sie annimmt. b"r;": keins. Die Ziffern liest cog bis
    zum Semikolon als Teil des Befehls (sonst wären "1" und "2" Befehle für die Tastatur): nur an cog ab Patch 0021."""
    if rechteck is None:
        return b"r;"
    return ("r%d,%d,%d,%d;" % tuple(pruefe_raum(*rechteck))).encode("ascii")


def katalog():
    """Für die Einstellungs-Kachel: Elemente, Orte, Formen, Ränder und Farbvorschläge."""
    return {"katalog": [{"name": n, "titel": t} for n, t in ELEMENTE],
            "orte": list(ORTE),
            "formen": [{"name": n, "titel": t} for n, t in FORMEN],
            "raender": [{"name": n, "titel": t} for n, t in RAENDER],
            "farben": [{"name": f, "titel": t} for t, f in FARBEN]}
