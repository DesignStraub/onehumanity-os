"""Mitgelieferte Apps (G): ein fester Katalog, keine Installation.

Zwei Sorten, beide als Kachel:
- eigene Apps des Daemons (art = System-Kachel): Notizen und Rechner laufen offline, Dateien,
  Einstellungen und der App-Store (A5) sind die bekannten System-Kacheln;
- Web-Apps (url): quelloffene oder datensparsame Dienste, die ohne Konto im Browser laufen. Sie sind ganz
  normale Web-Kacheln (eigener Prozess, eigenes Profil im RAM, Netzsperre) – nichts davon wird installiert.

Auswahl (in der VM mit cog 0.18.5 geöffnet und geprüft, siehe docs/apps.md): CryptPad (Ende-zu-Ende
verschlüsselt, quelloffen, Betreiber XWiki SAS, Frankreich) für Dokument, Tabelle, Präsentation und Aufgaben;
Excalidraw (MIT) als Whiteboard; diagrams.net (Apache-2.0); OpenStreetMap; Wikipedia. Keine Bildbearbeitung:
cog kann weder Dateien hochladen noch herunterladen (docs/webview.md) – ein Bildprogramm ohne Öffnen und
Speichern wäre nutzlos.

Was ein Dienst speichert, liegt bei ihm bzw. im Kachel-Profil – und das Profil liegt im RAM: Nach dem Schließen
der Kachel ist es weg. Bis 21.12. halfen Favoriten bei diesen Apps nicht: Die Apps ändern nach dem Laden nur noch
den #-Teil, und den meldete cog erst ab Patch 0024 (docs/api.md, "Aktuelle URL"). Ohne Favorit ist der Link nach dem
Schließen weiter weg. Darauf weist "hinweis" hin: Die Suche
zeigt ihn in der Trefferliste unter der App, der App-Store in ihrer Karte – dort, wo man die App wählt. Bis 8.12.
zeigte die Leiste ihn nach dem Öffnen 10 s lang (state.meldung); das verwirrte (PLAN.md 3m), seit 9.12. gibt es
state.meldung nicht mehr.
"""
from __future__ import annotations

import hashlib
from urllib.parse import urlsplit

from .core import ApiError
from .suche import _norm, _punkte
from .urlcheck import check_url

# Hinweise, kurz (die Suche zeigt sie in einer Zeile unter der App), seit 21.12. ganze Sätze mit „du“ (bis dahin ohne
# Subjekt: „Bleibt nur, bis …“, Befund B11). Belegt: Das Profil liegt im RAM und wird beim
# Ende der Kachel gelöscht (tiles.py); Downloads gehen in cog nicht (docs/webview.md, F3). CryptPad: Mit Konto
# liegen die Dokumente im CryptDrive beim Dienst und sind nach dem Anmelden wieder da.
# CryptPad (21.12.): „deine Arbeit“ statt „es“, das zu Tabelle und Präsentation nicht passte.
HINWEIS_CRYPTPAD = "Ohne CryptPad-Konto findest du deine Arbeit später nicht wieder"
HINWEIS_RAM = "Deine Arbeit ist weg, sobald du das Fenster schließt"

# name, titel, beschreibung, art | url, farbe (Symbol), zeichen (Symbol), stichwoerter, hinweis
# zeichen: nur Zeichen, die eine installierte Schrift hat (test_schriften prüft es; „⌖“ für Karten hatte keine
# und erschien bis 21.12. als Kästchen mit „2316“).
APPS = [
    {"name": "notizen", "titel": "Notizen", "art": "notizen", "farbe": "#ffb800", "zeichen": "N",
     "beschreibung": "Texte schreiben – offline, gespeichert in Dateien › Notizen",
     "stichwoerter": "notiz text schreiben editor memo word"},
    {"name": "dokument", "titel": "Dokument", "url": "https://cryptpad.fr/doc/", "farbe": "#2b579a", "zeichen": "W",
     "beschreibung": "Textverarbeitung (CryptPad, verschlüsselt)",
     "stichwoerter": "word text brief dokument docx office textverarbeitung",
     "hinweis": HINWEIS_CRYPTPAD},
    {"name": "tabelle", "titel": "Tabelle", "url": "https://cryptpad.fr/sheet/", "farbe": "#1f7244", "zeichen": "X",
     "beschreibung": "Tabellenkalkulation (CryptPad, verschlüsselt)",
     "stichwoerter": "excel tabelle rechnen xlsx office kalkulation",
     "hinweis": HINWEIS_CRYPTPAD},
    {"name": "praesentation", "titel": "Präsentation", "url": "https://cryptpad.fr/presentation/",
     "farbe": "#c43e1c", "zeichen": "P", "beschreibung": "Folien (CryptPad, verschlüsselt)",
     "stichwoerter": "powerpoint folien praesentation vortrag pptx office",
     "hinweis": HINWEIS_CRYPTPAD},
    {"name": "aufgaben", "titel": "Aufgaben", "url": "https://cryptpad.fr/kanban/", "farbe": "#8a52d6",
     "zeichen": "✓", "beschreibung": "Aufgaben in Spalten planen (CryptPad, verschlüsselt)",
     "stichwoerter": "todo aufgaben kanban liste planen board", "hinweis": HINWEIS_CRYPTPAD},
    {"name": "whiteboard", "titel": "Whiteboard", "url": "https://excalidraw.com/", "farbe": "#6965db",
     "zeichen": "✎", "beschreibung": "Skizzen und Ideen (Excalidraw)",
     "stichwoerter": "zeichnen skizze whiteboard tafel malen excalidraw", "hinweis": HINWEIS_RAM},
    {"name": "diagramm", "titel": "Diagramm", "url": "https://app.diagrams.net/", "farbe": "#f08705",
     "zeichen": "◇", "beschreibung": "Flussdiagramme und Pläne (diagrams.net)",
     "stichwoerter": "diagramm flussdiagramm visio uml plan drawio", "hinweis": HINWEIS_RAM},
    {"name": "karten", "titel": "Karten", "url": "https://www.openstreetmap.org/", "farbe": "#2fa84f",
     "zeichen": "◎", "beschreibung": "Stadtpläne und Routen (OpenStreetMap)",
     "stichwoerter": "karte map route navi stadtplan osm"},
    {"name": "wikipedia", "titel": "Wikipedia", "url": "https://de.wikipedia.org/", "farbe": "#54595d",
     "zeichen": "W", "beschreibung": "Die freie Enzyklopädie",
     "stichwoerter": "wiki wissen lexikon enzyklopaedie nachschlagen"},
    {"name": "rechner", "titel": "Rechner", "art": "rechner", "farbe": "#636366", "zeichen": "=",
     "beschreibung": "Taschenrechner – offline", "stichwoerter": "rechner taschenrechner rechnen calculator"},
    {"name": "dateien", "titel": "Dateien", "art": "dateien", "farbe": "#0a84ff", "zeichen": "▤",
     "beschreibung": "Ordner, Vorschau, Papierkorb", "stichwoerter": "dateien ordner finder explorer"},
    {"name": "einstellungen", "titel": "Einstellungen", "art": "einstellungen", "farbe": "#8e8e93",
     "zeichen": "⚙", "beschreibung": "Darstellung, Ton, WLAN, Region …",
     "stichwoerter": "einstellungen system optionen konfiguration"},
    {"name": "store", "titel": "App-Store", "art": "store", "farbe": "#5e5ce6", "zeichen": "↓",
     "beschreibung": "Apps finden und installieren (von GitHub)",
     "stichwoerter": "app store appstore apps installieren herunterladen github programme erweitern"},
    {"name": "inbox", "titel": "Inbox", "art": "inbox", "farbe": "#30b0c7", "zeichen": "✉",
     "beschreibung": "Nachrichten des Systems: Neues, Neustart",
     "stichwoerter": "inbox nachrichten mitteilungen posteingang neuigkeiten neues changelog was ist neu neustart"},
]
NAMEN = tuple(a["name"] for a in APPS)
_NACH_NAME = {a["name"]: a for a in APPS}

# Englisch (3zh, 21.12.): Titel, Beschreibung und englische Stichwörter je App (die deutschen gelten weiter); Kennungen
# und Farben bleiben. Wikipedia öffnet auf Englisch die englische Ausgabe (gleiche Prüfung wie jede Kachel, unten).
# Den Ordner der Notizen nennt die Beschreibung nicht: Er heißt auf der Platte „Notizen“, in jeder Sprache.
EN = {
    "notizen": ("Notes", "Write text – offline, saved in Files", "note notes text write editor memo"),
    "dokument": ("Document", "Word processing (CryptPad, encrypted)", "word text letter document docx office"),
    "tabelle": ("Spreadsheet", "Spreadsheets (CryptPad, encrypted)", "excel spreadsheet sheet calculate xlsx office"),
    "praesentation": ("Presentation", "Slides (CryptPad, encrypted)", "powerpoint slides presentation talk pptx office"),
    "aufgaben": ("Tasks", "Plan tasks in columns (CryptPad, encrypted)", "todo tasks kanban list plan board"),
    "whiteboard": ("Whiteboard", "Sketches and ideas (Excalidraw)", "draw sketch whiteboard board paint excalidraw"),
    "diagramm": ("Diagram", "Flowcharts and plans (diagrams.net)", "diagram flowchart visio uml plan drawio"),
    "karten": ("Maps", "City maps and routes (OpenStreetMap)", "map maps route navigation directions osm"),
    "wikipedia": ("Wikipedia", "The free encyclopedia", "wiki knowledge encyclopedia encyclopaedia look up"),
    "rechner": ("Calculator", "Basic calculator – offline", "calculator calculate maths math"),
    "dateien": ("Files", "Folders, preview, bin", "files folders finder explorer"),
    "einstellungen": ("Settings", "Appearance, sound, Wi-Fi, region …", "settings system preferences options"),
    "store": ("App Store", "Find and install apps (from GitHub)",
              "app store appstore apps install download github programs"),
    "inbox": ("Inbox", "Messages from the system: what’s new, restart",
              "inbox messages notifications news changelog what's new restart"),
}
HINWEIS_EN = {HINWEIS_CRYPTPAD: "Without a CryptPad account, you can’t get back to your work later",
              HINWEIS_RAM: "Your work is gone once you close the window"}
URL_EN = {"wikipedia": "https://en.wikipedia.org/"}
assert set(EN) == set(NAMEN)


def lokal(a, sprache):
    """Mitgelieferte App a in der Sprache der Oberfläche: auf Englisch Titel, Beschreibung, Hinweis und Adresse aus
    EN, HINWEIS_EN und URL_EN, die Stichwörter um die englischen ergänzt. Sonst a selbst."""
    if sprache != "en" or a["name"] not in EN:
        return a
    titel, beschreibung, stich = EN[a["name"]]
    b = dict(a, titel=titel, beschreibung=beschreibung, stichwoerter=a.get("stichwoerter", "") + " " + stich)
    if a.get("hinweis"):
        b["hinweis"] = HINWEIS_EN[a["hinweis"]]
    if a["name"] in URL_EN:
        b["url"] = URL_EN[a["name"]]
    return b


def _sprache(core):
    f = getattr(core, "extra_state", {}).get("sprache")
    return f() if f is not None else "de"

# Installierte Apps (App-Store, meine_apps): Symbol aus dem Paket; bis es geladen ist, Anfangsbuchstabe auf Grau.
FARBE_INSTALLIERT = "#3a3a3c"

# Beim Laden prüfen: jede Web-App hat eine gültige https-Adresse (gleiche Prüfung wie jede Kachel).
for _a in APPS:
    if "url" in _a:
        assert _a["url"].startswith("https://") and check_url(_a["url"]) == _a["url"], _a["name"]
for _n, _u in URL_EN.items():
    assert _u.startswith("https://") and check_url(_u) == _u, _n


# Kachel -> mitgelieferte App (Leiste, 7.12.): System-Kacheln nach ihrer Art, Web-Kacheln nach Host und Pfad
_NACH_ART = {a["art"]: a for a in APPS if "art" in a}
_WEB = [(urlsplit(a["url"]).netloc.lower(), urlsplit(a["url"]).path.rstrip("/"), a) for a in APPS if "url" in a] + \
    [(urlsplit(u).netloc.lower(), urlsplit(u).path.rstrip("/"), _NACH_NAME[n]) for n, u in URL_EN.items()]

# Farben auf der Leiste (7.12.): Die Felder der aktiven Aufteilung liegen auf dem Grund des gedrückten Knopfs, die
# Punkte unter den Desktops auf der Leiste selbst. Damit sich jede Farbe abhebt (WCAG 1.4.11, Grafik: mindestens
# 3:1), mischt die Leiste sie so weit wie nötig mit Weiß (dunkle Leiste) bzw. Schwarz (helle Leiste). Die Leiste
# wählt nach ihrer Farbe (shell.js, body.leiste-hell). Gründe, gegen die geprüft wird (shell.css):
# - dunkel: die Standard-Leiste Schwarz, darauf der gedrückte Knopf (--aktiv, 18 % Weiß) in der Auswahl über der
#   Leiste (#2e2e2e) und in der Gruppe der Aufteilungen (--flaeche, 8 % Weiß, darunter: #3f3f3f). Auf den dunklen
#   Leistenfarben Graphit und Grau heben sich manche Farben weniger ab.
# - hell: die hellen Leistenfarben der Einstellungen (leiste.FARBEN); der gedrückte Knopf ist dort Weiß.
LEISTE_GRUND = {"dunkel": ("#000000", "#2e2e2e", "#3f3f3f"),
                "hell": ("#ffffff", "#f2f2f7", "#f4eee3", "#e4ece1", "#e2ecf6")}
MIN_KONTRAST = 3.0


def _rgb(farbe):
    return [int(farbe[i:i + 2], 16) for i in (1, 3, 5)]


def leuchtdichte(farbe):
    """Relative Leuchtdichte nach WCAG 2 (#rrggbb)."""
    def linear(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (linear(c) for c in _rgb(farbe))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kontrast(a, b):
    """Kontrastverhältnis nach WCAG 2, 1 bis 21."""
    hell, dunkel = sorted((leuchtdichte(a), leuchtdichte(b)), reverse=True)
    return (hell + 0.05) / (dunkel + 0.05)


def auf_der_leiste(farbe, art):
    """Farbe für eine dunkle oder helle Leiste (art): in Schritten von 5 % zum Gegenpol gemischt, bis sie sich von
    jedem Grund dieser Art mit mindestens MIN_KONTRAST abhebt."""
    ziel = _rgb("#ffffff" if art == "dunkel" else "#000000")
    quelle = _rgb(farbe)
    for schritt in range(21):
        f = "#%02x%02x%02x" % tuple(int(round(q + (z - q) * schritt / 20.0)) for q, z in zip(quelle, ziel))
        if all(kontrast(f, g) >= MIN_KONTRAST for g in LEISTE_GRUND[art]):
            return f
    return "#%02x%02x%02x" % tuple(ziel)


_AUF_DER_LEISTE = {a["name"]: {art: auf_der_leiste(a["farbe"], art) for art in LEISTE_GRUND} for a in APPS}


def app_von(art, url):
    """Mitgelieferte App, zu der eine Kachel gehört, sonst None. Für die Leiste: Sie zeigt die Farbe der App in der
    Aufteilung und unter den Desktops (7.12., Wunsch des Nutzers).
    - System-Kacheln nach ihrer Art (Notizen, Rechner, Dateien, Einstellungen, App-Store, Inbox).
    - Web-Kacheln nach ihrer Adresse: https, derselbe Host und ein Pfad unter dem der App (cryptpad.fr/doc/… ist
      Dokument, cryptpad.fr/sheet/… Tabelle). Folgt man in einer App einem Verweis auf eine andere Seite, gehört die
      Kachel zu keiner App mehr.
    - Keine App: installierte Apps (sie haben ein Bild statt einer Farbe), Vorlage, Ansicht, andere Webseiten."""
    if art != "web":
        return _NACH_ART.get(art)
    try:
        u = urlsplit(url or "")
    except ValueError:
        return None
    if u.scheme.lower() != "https":
        return None
    host, pfad = u.netloc.lower(), u.path
    for h, p, a in _WEB:
        if host == h and (not p or pfad == p or pfad.startswith(p + "/")):
            return a
    return None


def farbe_der_kachel(art, url):
    """Für den Zustand jeder Kachel (core.snapshot): {"app_farbe": {"name", "titel", "farbe", "zeichen", "dunkel",
    "hell"}} der mitgelieferten App oder {}. farbe und zeichen wie in der Suche (die Fensterliste der Leiste zeigt
    beides als kleines Symbol); dunkel und hell für die Leiste (auf_der_leiste)."""
    a = app_von(art, url)
    if a is None:
        return {}
    return {"app_farbe": dict(name=a["name"], titel=a["titel"], farbe=a["farbe"], zeichen=a["zeichen"],
                              **_AUF_DER_LEISTE[a["name"]])}


# Farben für jedes andere Fenster (10.12., PLAN.md 3p: „keine Logos … mit den Farben“): Websites, installierte Apps,
# Desktop-Programme, Dateien in der Ansicht und die Vorlage bekommen eine Farbe aus PALETTE, gewählt über SHA-256 ihres
# Schlüssels (Domain, Kennung, Name). Dieselbe Website hat so immer dieselbe Farbe, auf jedem Gerät. Eine feste Liste
# statt eines Farbkreises: zwölf Farben, die sich auf der dunklen Leiste voneinander abheben; zwei Websites können
# dieselbe haben (ihr Name steht beim Zeigen da). Für dunkle und helle Leisten gemischt wie die Farben der Apps.
PALETTE = ("#e5484d", "#ff8b3e", "#f5d90a", "#99d52a", "#30a46c", "#12a594",
           "#05a2c2", "#3e63dd", "#8e4ec6", "#d6409f", "#e54666", "#ad7f58")
_PALETTE_LEISTE = {f: {art: auf_der_leiste(f, art) for art in LEISTE_GRUND} for f in PALETTE}
MAX_SCHLUESSEL = 512


def farbe_fuer(schluessel):
    """Feste Farbe für einen Schlüssel (Text): eine aus PALETTE, gewählt über SHA-256."""
    h = hashlib.sha256(str(schluessel)[:MAX_SCHLUESSEL].encode("utf-8", "replace")).digest()
    return PALETTE[int.from_bytes(h[:4], "big") % len(PALETTE)]


def host_von(url):
    """Domain einer Adresse ohne „www.“, klein (Punycode bleibt Punycode, wie in der Adresse der Leiste), sonst ""."""
    try:
        h = urlsplit(url or "").hostname or ""
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


def farbe_des_fensters(art, url, kennung=None):
    """Farbe einer Kachel in der Leiste (10.12.): {"farbe", "dunkel", "hell"} – für jede Kachel.
    - mitgelieferte App (app_von): ihre Farbe, wie bisher;
    - Website: aus ihrer Domain (https und http gleich);
    - installierte App, Desktop-Programm: aus ihrer Kennung; Datei in der Ansicht: aus ihrem Namen;
    - sonst (Vorlage, eine Seite ohne Domain): aus der Art.
    kennung: Kennung der App bzw. des Programms, Name der Datei (aus dem Zustand des Kerns)."""
    a = app_von(art, url)
    if a is not None:
        return dict(farbe=a["farbe"], **_AUF_DER_LEISTE[a["name"]])
    if art == "web":
        schluessel = host_von(url) or "web"
    elif art in ("app", "programm", "ansicht") and isinstance(kennung, str) and kennung:
        schluessel = art + ":" + kennung
    else:
        schluessel = "art:" + str(art)
    f = farbe_fuer(schluessel)
    return dict(farbe=f, **_PALETTE_LEISTE[f])


def katalog(installiert=None, sprache="de"):
    """Für Suche und App-Raster: mitgelieferte Apps (feste Reihenfolge, ohne interne Felder; "hinweis", wenn es
    einen gibt), dahinter die installierten nach Titel. Titel kommen bei installierten Apps aus dem Manifest: nur als
    Text zeigen."""
    out = [{k: b[k] for k in ("name", "titel", "beschreibung", "farbe", "zeichen", "hinweis") if k in b}
           for b in (lokal(a, sprache) for a in APPS)]
    for a in (installiert.liste() if installiert is not None else ()):
        out.append({"name": a["name"], "titel": a["titel"], "farbe": FARBE_INSTALLIERT,
                    "zeichen": a["titel"][:1].upper(), "installiert": True, "version": a["version"],
                    "beschreibung": ("Installed · %s · version %s" if sprache == "en"
                                     else "Installiert · %s · Version %s") % (a["repo"], a["version"])})
    return out


def suchquellen(installiert=None, sprache="de"):
    """Apps für die zentrale Suche: Katalog plus Stichwörter."""
    out = []
    for a in katalog(installiert, sprache):
        if a.get("installiert"):
            stich = a["titel"] + " " + a["beschreibung"] + " app programm anwendung installiert" + \
                (" program application installed" if sprache == "en" else "")
        else:
            stich = stichwoerter(a["name"], sprache)
        out.append(dict(a, stichwoerter=stich))
    return out


# App-Store (8.12.): Er zeigt die mitgelieferten Apps über den Treffern von GitHub – ohne die Teile des Systems selbst.
NICHT_IM_STORE = ("einstellungen", "store", "inbox")


def mitgeliefert(text=None, sprache="de"):
    """Für den App-Store (store.mitgeliefert): die mitgelieferten Apps ohne NICHT_IM_STORE, in der Reihenfolge des
    Katalogs. Mit Suchwörtern nur Apps, zu denen jedes Wort passt (Titel, Stichwörter, Beschreibung; Wertung wie in
    der zentralen Suche), beste zuerst. Je App: name, titel, beschreibung, farbe, zeichen, dazu offline (eigene App,
    braucht kein Netz) oder host (Web-App: der Dienst, den sie öffnet) und hinweis, falls es einen gibt. Fragt nicht
    GitHub: geht auch ohne Netz und kostet kein Limit."""
    woerter = _norm(text or "").split()
    gefunden = []
    for i, a in enumerate(lokal(a, sprache) for a in APPS):
        if a["name"] in NICHT_IM_STORE:
            continue
        punkte = 0
        for w in woerter:
            p = _punkte(w, a["titel"], a.get("stichwoerter", ""), a["beschreibung"])
            if not p:
                break
            punkte += p
        else:
            e = {k: a[k] for k in ("name", "titel", "beschreibung", "farbe", "zeichen")}
            if "url" in a:
                host = urlsplit(a["url"]).hostname
                e["host"] = host[4:] if host.startswith("www.") else host
            else:
                e["offline"] = True
            if a.get("hinweis"):
                e["hinweis"] = a["hinweis"]
            gefunden.append((-punkte, i, e))
    return [e for _p, _i, e in sorted(gefunden, key=lambda g: g[:2])]


def oeffnen(core, name, ausgabe=None, ersetze=None):
    """Öffnet eine App. System-Apps und installierte Apps gibt es nur einmal (eine offene kommt nach vorn).
    ersetze: Kachel, an deren Stelle sie kommt (aus dem Store, PLAN.md 3n: wie ein Link im selben Tab)."""
    a = _NACH_NAME.get(name)
    if a is None:
        if core.apps is not None and core.apps.installiert(name):
            return core.open_app(name, ausgabe, ersetze=ersetze)
        raise ApiError(404, "unknown_app", "App %r gibt es nicht" % (name,))
    if "art" in a:
        offen = [t for t in core.tile_list() if t.get("art") == a["art"]]
        if offen:
            return core.focus_tile(offen[0]["id"])
        return core.open_tile(None, ausgabe, art=a["art"], ersetze=ersetze)
    return core.open_tile(lokal(a, _sprache(core))["url"], ausgabe, ersetze=ersetze)


def stichwoerter(name, sprache="de"):
    a = _NACH_NAME[name]
    if sprache != "en":
        return a["titel"] + " " + a.get("stichwoerter", "") + " app programm anwendung"
    return lokal(a, "en")["titel"] + " " + a["titel"] + " " + lokal(a, "en")["stichwoerter"] + \
        " app programm anwendung program application"


def _installiert(core):
    if core.apps is None:
        raise ApiError(501, "not_available", "Installierte Apps nicht verfügbar")
    return core.apps


def entfernen(core, name):
    """Installierte App entfernen: Kachel schließen, Dateien und App-Daten löschen (meine_apps)."""
    erg = _installiert(core).entfernen(name, schliessen=lambda: core.app_schliessen(name))
    core.notify()
    return erg


def zuruecksetzen(core, name, version=None):
    """Vorherige Version wieder aktuell machen; eine offene Kachel startet am selben Platz neu. version: nur, wenn
    die vorherige Version diese ist."""
    erg = _installiert(core).zuruecksetzen(name, version)
    erg["neu_gestartet"] = core.app_neu_starten(name)
    core.notify()
    return erg
