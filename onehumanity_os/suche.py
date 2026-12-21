"""Zentrale Suche: Vorschläge aus Kacheln, Favoriten, Arbeitsräumen, Systembefehlen und dem Web.

Reine Funktion `vorschlaege(anfrage, quellen)` – kennt weder Sway noch HTTP, hat Unit-Tests.
Jeder Vorschlag ist eine Aktion aus dem Befehlsmodell: {"befehl": name, "args": {...}}.
Die Such-Seite führt nur diese Befehle aus; der Daemon prüft sie wie jeden anderen Aufruf.
"""
from __future__ import annotations

import unicodedata
from urllib.parse import quote_plus, urlsplit

from . import apppaket, schema
from .ansicht import TYPEN as ANSICHT_TYPEN
from .core import SYSTEM_TITEL, SYSTEM_TITEL_EN
from .urlcheck import UrlError, check_url

MAX_ANFRAGE = 256
MAX_TREFFER = 8
MAX_STORE_TEXT = 100        # = store.MAX_SUCHTEXT (Test prüft das)
_STEUER = frozenset(("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))

SUCHMASCHINEN = {
    "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/?q="),
    "startpage": ("Startpage", "https://www.startpage.com/do/search?q="),
    "ecosia": ("Ecosia", "https://www.ecosia.org/search?q="),
    "brave": ("Brave Search", "https://search.brave.com/search?q="),
    "google": ("Google", "https://www.google.com/search?q="),
}
STANDARD_SUCHMASCHINE = "duckduckgo"

LAYOUT_NAMEN = {
    "full": "Voll",
    "halves": "Hälften",
    "thirds": "Drittel (1/3 + 2/3)",
    "columns": "Spalten (3 × 1/3)",
    "quarters": "Viertel (2 × 2)",
    "sixths": "Sechstel (3 × 2)",
    "eighths": "Achtel (4 × 2)",
    "ninths": "Neuntel (3 × 3)",
}

# Systembefehle, die die Suche anbietet: (Titel, Stichwörter, Befehl, Argumente)
SYSTEM = [("Aufteilung: %s" % titel, "layout aufteilung raster anordnung " + name, "layout.setzen", {"name": name})
          for name, titel in LAYOUT_NAMEN.items()] + [
    ("Aufteilung anpassen (Ränder ziehen)", "aufteilung anpassen ränder raender ziehen breiter schmaler groesse "
     "größe teilung layout eigenes", "aufteilung.anpassen", {}),
    ("Aktives Fenster merken", "favorit merken stern lesezeichen", "favorit.hinzufuegen", {}),
    ("Aktives Fenster schließen", "fenster kachel schliessen zu beenden", "kachel.schliessen", {}),
    ("Nächster Desktop", "desktop seite weiter naechster wechseln tab bildschirm", "seite.weiter", {}),
    ("Voriger Desktop", "desktop seite zurueck voriger wechseln tab bildschirm", "seite.zurueck", {}),
    ("Bildschirm sperren", "sperren lock bildschirm weggehen pause", "sperre.sperren", {}),
    # Stromsparen (3f): Automatisch wirkt nur auf einem Laptop; den Stand zeigen die Einstellungen › Energie
    ("Stromsparen: Automatisch", "stromsparen energiesparen akku laptop automatisch standard",
     "stromsparen.setzen", {"modus": "automatisch"}),
    ("Stromsparen: An", "stromsparen energiesparen akku sparen an einschalten", "stromsparen.setzen", {"modus": "an"}),
    ("Stromsparen: Aus", "stromsparen energiesparen aus ausschalten", "stromsparen.setzen", {"modus": "aus"}),
    # Allgemein; die einzelnen Bereiche (WLAN, Ton, …) haben unten eigene Einträge mit ihren Stichwörtern
    ("Einstellungen öffnen", "einstellungen settings system optionen konfiguration", "einstellungen.oeffnen", {}),
    ("Dateien öffnen", "dateien ordner eingang downloads dokumente papierkorb", "dateien.oeffnen", {}),
    ("Vorlage als Fenster öffnen", "vorlage variablen uhr zeit akku widget text", "vorlage.oeffnen", {}),
    # Nur in der Such-Seite: wechselt in den Bearbeiten-Modus (kein Daemon-Befehl)
    ("Vorlage bearbeiten", "vorlage variablen text platzhalter bearbeiten", "vorlage.bearbeiten", {}),
    # Nur in der Such-Seite: Layout-Editor (Raster 12 × 12)
    ("Neue Aufteilung entwerfen", "neues layout entwerfen editor raster eigenes aufteilung neu", "layout.bearbeiten", {}),
]
# Jeder Bereich der Einstellungen direkt aus der Suche (Namen wie einstellungen.BEREICHE; Test prüft das)
EINSTELLUNGS_BEREICHE = [
    ("Netzwerk und WLAN", "wlan wifi netz netzwerk lan kabel internet verbindung", "netz"),
    ("Bluetooth", "bluetooth kopfhörer kopfhoerer lautsprecher maus koppeln", "bluetooth"),
    ("Ton", "ton lautstärke lautstaerke stumm sound audio", "ton"),
    ("Darstellung", "darstellung hintergrund farbe fokus rahmen abstand helligkeit", "darstellung"),
    ("Leiste", "leiste dock uhr datum symbole elemente akku prozent position leiste oben leiste unten leiste links "
     "leiste rechts senkrecht seitlich", "leiste"),
    ("Sperrbildschirm", "sperrbildschirm sperren hintergrundbild lock automatisch", "sperre"),
    ("Konto und Passwort", "konto passwort ändern aendern entfernen account password abmelden logout anmeldungen "
     "cookies", "konto"),
    ("Energie und Akku", "energie akku batterie neustart ausschalten stromsparen", "energie"),
    ("Sprache und Region", "sprache tastatur zeitzone uhrzeit zeit region englisch deutsch", "sprache"),
    ("Suchmaschine", "suchmaschine suche web duckduckgo", "suche"),
    ("Dateien öffnen mit", "dateien öffnen oeffnen mit standard app programm typ bild pdf audio video", "dateien"),
    ("Desktop-Programme", "desktop programme programm sandbox flatpak flathub gimp inkscape libreoffice", "programme"),
    ("Updates", "updates update aktualisierung aktualisieren version neustart zurück kanal verlauf apps "
     "app-updates automatisch", "updates"),
    ("Über dieses Gerät", "info system version speicher kernel gerät", "info"),
]
SYSTEM += [("Einstellungen: " + titel, "einstellungen " + stichwoerter, "einstellungen.oeffnen", {"bereich": bereich})
           for titel, stichwoerter, bereich in EINSTELLUNGS_BEREICHE]


DATEI_TYPEN = {"bild": "Bild", "pdf": "PDF", "text": "Text", "audio": "Audio", "video": "Video", "archiv": "Archiv",
               "dokument": "Dokument"}

# Englisch (3zh, 21.12.): Titel der festen Einträge (Schlüssel: der deutsche Titel) mit englischen Stichwörtern dazu.
# Die deutschen Stichwörter gelten weiter: Wer Englisch eingestellt hat, findet auch mit deutschen Wörtern.
LAYOUT_NAMEN_EN = {"full": "Full", "halves": "Halves", "thirds": "Thirds (1/3 + 2/3)", "columns": "Columns (3 × 1/3)",
                   "quarters": "Quarters (2 × 2)", "sixths": "Sixths (3 × 2)", "eighths": "Eighths (4 × 2)",
                   "ninths": "Ninths (3 × 3)"}
BEREICHE_EN = {     # Namen wie in den Einstellungen auf Englisch (einstellungen.js)
    "netz": ("Network and Wi-Fi", "wifi wi-fi network ethernet cable internet connection"),
    "bluetooth": ("Bluetooth", "bluetooth headphones speaker mouse pair"),
    "ton": ("Sound", "sound volume mute audio"),
    "darstellung": ("Appearance", "appearance background colour color focus border gap brightness"),
    "leiste": ("Bar", "bar dock taskbar clock date icons battery percent position top bottom left right"),
    "sperre": ("Lock screen", "lock screen wallpaper automatic"),
    "konto": ("Account and password", "account password change remove sign out log out logins cookies"),
    "energie": ("Power and battery", "power battery restart shut down power saving"),
    "sprache": ("Language and region", "language keyboard time zone clock region english german"),
    "suche": ("Search engine", "search engine web browser"),
    "dateien": ("Open files with", "open files with default app type image pdf audio video"),
    "programme": ("Desktop programs", "desktop programs program sandbox flatpak flathub"),
    "updates": ("Updates", "updates update upgrade version restart channel history apps automatic"),
    "info": ("About this device", "about info system version memory storage kernel device"),
}
SYSTEM_EN = dict([("Aufteilung: %s" % LAYOUT_NAMEN[n], ("Layout: %s" % t, "layout grid arrangement split"))
                  for n, t in LAYOUT_NAMEN_EN.items()] + [
    ("Aufteilung anpassen (Ränder ziehen)", ("Adjust layout (drag the edges)",
                                            "adjust layout resize edges drag wider narrower size split custom")),
    ("Aktives Fenster merken", ("Save active window as favourite", "favourite favorite bookmark star remember")),
    ("Aktives Fenster schließen", ("Close active window", "close window tile quit")),
    ("Nächster Desktop", ("Next desktop", "next desktop page switch screen")),
    ("Voriger Desktop", ("Previous desktop", "previous desktop page back switch screen")),
    ("Bildschirm sperren", ("Lock screen", "lock screen away pause")),
    ("Stromsparen: Automatisch", ("Power saving: Automatic", "power saving energy battery laptop automatic default")),
    ("Stromsparen: An", ("Power saving: On", "power saving energy battery on")),
    ("Stromsparen: Aus", ("Power saving: Off", "power saving energy off")),
    ("Einstellungen öffnen", ("Open settings", "settings preferences options system configuration")),
    ("Dateien öffnen", ("Open files", "files folders downloads documents bin trash")),
    ("Vorlage als Fenster öffnen", ("Open template as window", "template variables clock time battery widget text")),
    ("Vorlage bearbeiten", ("Edit template", "template variables text placeholder edit")),
    ("Neue Aufteilung entwerfen", ("Design a new layout", "new layout design editor grid custom")),
] + [("Einstellungen: " + titel, ("Settings: " + BEREICHE_EN[b][0], "settings " + BEREICHE_EN[b][1]))
     for titel, _s, b in EINSTELLUNGS_BEREICHE])
DATEI_TYPEN_EN = {"bild": "Image", "pdf": "PDF", "text": "Text", "audio": "Audio", "video": "Video",
                  "archiv": "Archive", "dokument": "Document"}
# Texte der Vorschläge mit Platzhalter {} (Namen, Adressen und Suchtext kommen nur als Wert hinein)
TEXTE = {
    "de": {"oeffnen": "Öffnen: {}", "fenster": "Offenes Fenster", "fenster_aktiv": "Offenes Fenster (aktiv)",
           "app": "App · {}", "programm": "Programm · {}", "programm_titel": "Programm", "datei_titel": "Datei",
           "raum": "Raum {}", "fav_raum": "Favorit · Arbeitsraum", "fav_programm": "Favorit · Programm",
           "fav_web": "Favorit · {}", "raum_laden": "Arbeitsraum laden: {}",
           "raum_laden_detail": "Ersetzt die offenen Fenster", "layout": "Aufteilung: {}",
           "layout_eigen": "Eigene Aufteilung", "layout_bearbeiten": "Aufteilung bearbeiten: {}",
           "layout_editor": "Editor (Raster 12 × 12)", "dateien": "Dateien", "systembefehl": "Systembefehl",
           "speichern": "Arbeitsraum speichern: {}", "speichern_detail": "Alle offenen Fenster samt Aufteilung",
           "speichern_hinweis": "Arbeitsraum speichern", "speichern_tippe": "Tippe: speichern NAME (A–Z, 0–9, _ . -)",
           "fav_entfernen": "Favorit entfernen: {}", "favorit_n": "Favorit {}",
           "layout_loeschen": "Aufteilung löschen: {}",
           "layout_loeschen_detail": "Bildschirme damit bekommen die kleinste passende Aufteilung",
           "web": "Im Web suchen: {}",
           "store_repo": "Im App-Store ansehen: {}", "store_repo_detail": "App-Store · Repo auf GitHub",
           "store_suchen": "Im App-Store suchen: {}", "store_suchen_detail": "App-Store · Apps von GitHub"},
    "en": {"oeffnen": "Open: {}", "fenster": "Open window", "fenster_aktiv": "Open window (active)",
           "app": "App · {}", "programm": "Program · {}", "programm_titel": "Program", "datei_titel": "File",
           "raum": "Workspace {}", "fav_raum": "Favourite · Workspace", "fav_programm": "Favourite · Program",
           "fav_web": "Favourite · {}", "raum_laden": "Load workspace: {}",
           "raum_laden_detail": "Replaces the open windows", "layout": "Layout: {}",
           "layout_eigen": "Your own layout", "layout_bearbeiten": "Edit layout: {}",
           "layout_editor": "Editor (12 × 12 grid)", "dateien": "Files", "systembefehl": "System command",
           "speichern": "Save workspace: {}", "speichern_detail": "All open windows and their layout",
           "speichern_hinweis": "Save workspace", "speichern_tippe": "Type: save NAME (A–Z, 0–9, _ . -)",
           "fav_entfernen": "Remove favourite: {}", "favorit_n": "Favourite {}",
           "layout_loeschen": "Delete layout: {}",
           "layout_loeschen_detail": "Desktops using it get the smallest layout that fits",
           "web": "Search the web: {}",
           "store_repo": "View in the App Store: {}", "store_repo_detail": "App Store · repo on GitHub",
           "store_suchen": "Search the App Store: {}", "store_suchen_detail": "App Store · apps from GitHub"},
}

# Nur diese Befehle darf die Such-Seite ausführen (Prüfung in server.py, eigenes Token).
BEFEHLE = frozenset(["kachel.oeffnen", "kachel.zeigen", "kachel.schliessen", "kachel.wechseln",
                     "seite.weiter", "seite.zurueck", "seite.zeigen",
                     "favorit.oeffnen", "favorit.hinzufuegen", "favorit.entfernen",
                     "raum.laden", "raum.speichern", "layout.setzen", "aufteilung.anpassen", "suche.schliessen",
                     "suche.ins_freie_feld", "suche.gross",
                     "vorlage.oeffnen", "vorlage.setzen", "layout.speichern", "layout.loeschen",
                     "dateien.oeffnen", "datei.oeffnen", "einstellungen.oeffnen", "app.oeffnen", "sperre.sperren",
                     "store.oeffnen", "stromsparen.setzen", "programm.oeffnen"])


def _norm(s):
    return " ".join(s.lower().split())


def _punkte(anfrage, *texte):
    """0 = kein Treffer. Höher = besser: Anfang > Wortanfang > irgendwo. Mitten im Wort zählt in Stichwörtern und
    Adresse erst ab drei Zeichen (21.12.): „no“ fand sonst über „anordnung“ alle Aufteilungen."""
    if not anfrage:
        return 1
    best = 0
    for i, t in enumerate(texte):
        t = _norm(t)
        abzug = i  # Treffer im Titel zählen mehr als in Stichwörtern/Adresse
        if t.startswith(anfrage):
            best = max(best, 30 - abzug)
        elif (" " + anfrage) in (" " + t) or ("." + anfrage) in t or ("/" + anfrage) in t:
            best = max(best, 20 - abzug)
        elif anfrage in t and (i == 0 or len(anfrage) >= 3):
            best = max(best, 10 - abzug)
    return best


def _kurz(url):
    try:
        u = urlsplit(url)
    except ValueError:
        return url
    host = u.hostname or url
    if host.startswith("www."):
        host = host[4:]
    pfad = u.path.rstrip("/")
    return host + (pfad if len(pfad) <= 40 else pfad[:39] + "…")


def als_url(anfrage, api_port=None):
    """Sieht die Eingabe wie eine Adresse aus? Dann die geprüfte http(s)-URL, sonst None."""
    a = anfrage.strip()
    if not a or " " in a:
        return None
    if "://" not in a:
        teile = a.split("/", 1)[0]
        if "." not in teile or teile.startswith(".") or teile.endswith("."):
            return None
        a = "https://" + a
    try:
        return check_url(a, blocked_ports=(api_port,) if api_port else ())
    except UrlError:
        return None


def _store_eintrag(text, url, t=TEXTE["de"]):
    """„Im App-Store suchen“ (A5): Repo-Adresse von GitHub -> dieses Repo im Store ansehen; sonst Suchwörter. Bei
    anderen Web-Adressen keiner (die öffnet der erste Vorschlag)."""
    if "github.com/" in text.lower():
        try:
            repo = "%s/%s" % apppaket.repo_teile(text)
        except apppaket.PaketFehler:
            pass
        else:
            return {"art": "store", "titel": t["store_repo"].format(repo), "detail": t["store_repo_detail"],
                    "befehl": "store.oeffnen", "args": {"repo": repo}}
    if url:
        return None
    # Wie store.oeffnen es annimmt: ohne Steuerzeichen, Leerraum zusammengefasst, höchstens MAX_STORE_TEXT Zeichen
    text = " ".join("".join(" " if unicodedata.category(c) in _STEUER else c for c in text).split())
    text = text[:MAX_STORE_TEXT].strip()
    if not text:
        return None
    return {"art": "store", "titel": t["store_suchen"].format(text), "detail": t["store_suchen_detail"],
            "befehl": "store.oeffnen", "args": {"text": text}}


def vorschlaege(anfrage, quellen, api_port=None, limit=MAX_TREFFER, sprache="de"):
    """anfrage: Text aus dem Suchfeld.
    quellen: {"kacheln": [{"id", "url", "aktiv"}], "favoriten": [{"nummer", "typ", "url"|"name"|"kennung", "titel"}],
              "raeume": [name], "layouts": [eigene Layout-Namen], "suchmaschine": schlüssel,
              "programme": [{"kennung", "titel"}] (Desktop-Programme, 3i S4; nur mit Suchtext)}
    sprache: "de" oder "en" (Titel und Details; Namen, Adressen und Suchtext bleiben, wie sie sind).
    Rückgabe: Liste {"art", "titel", "detail", "befehl", "args"[, "hinweis"][, "symbol"]} – beste zuerst; "symbol"
    ({"farbe", "zeichen"}) tragen Apps und Fenster mitgelieferter Apps (Kacheln mit "symbol" in den Quellen).
    """
    en = sprache == "en"
    t = TEXTE["en" if en else "de"]
    if not isinstance(anfrage, str):
        raise ValueError("Anfrage muss Text sein")
    anfrage = anfrage[:MAX_ANFRAGE]
    q = _norm(anfrage)
    treffer = []  # (punkte, rang der art, reihenfolge, eintrag)

    def add(p, rang, eintrag):
        if p > 0:
            treffer.append((p, rang, len(treffer), eintrag))

    url = als_url(anfrage, api_port)
    if url:
        treffer.append((100, 0, 0, {"art": "adresse", "titel": t["oeffnen"].format(_kurz(url)), "detail": url,
                                    "befehl": "kachel.oeffnen", "args": {"url": url}}))
    for k in quellen.get("kacheln", []):
        system = k.get("art", "web") != "web"
        if k.get("art") == "app":
            # Installierte App: Name aus dem Manifest (die Such-Seite zeigt ihn nur als Text)
            titel = k.get("titel") or k.get("app") or "App"
            stich = "app " + (k.get("app") or "")
        elif k.get("art") == "ansicht":
            titel = k.get("titel") or t["datei_titel"]     # Ansicht (7.12.): Name der Datei
            stich = "datei ansicht"
        elif k.get("art") == "programm":
            titel = k.get("titel") or k.get("programm") or t["programm_titel"]  # aus der Desktop-Datei (nur Text)
            stich = "programm " + (k.get("programm") or "")
        else:
            titel = (SYSTEM_TITEL_EN if en else SYSTEM_TITEL).get(k.get("art"), "System") if system else _kurz(k["url"])
            stich = k["art"] if system else k["url"]
        e = {"art": "kachel", "titel": titel, "detail": t["fenster_aktiv" if k.get("aktiv") else "fenster"],
             "befehl": "kachel.zeigen", "args": {"id": k["id"]}}
        if k.get("symbol"):         # mitgelieferte App: ihr Symbol statt des gleichen für jedes Fenster (Befund D8)
            e["symbol"] = dict(k["symbol"])
        add(_punkte(q, titel, stich), 1, e)
    # Apps (G): nur mit Suchtext (ohne Text zeigt die Such-Seite sie als Raster). Mit "hinweis" (was nach dem
    # Schließen bleibt, apps.py): Die Seite zeigt ihn als eigene Zeile unter der App, nur als Text (9.12., PLAN.md 3m).
    for a in quellen.get("apps", []) if q else []:
        e = {"art": "app", "titel": a["titel"], "detail": t["app"].format(a.get("beschreibung", "")),
             "befehl": "app.oeffnen", "args": {"name": a["name"]}}
        if a.get("hinweis"):
            e["hinweis"] = a["hinweis"]
        if a.get("farbe") and a.get("zeichen"):
            e["symbol"] = {"farbe": a["farbe"], "zeichen": a["zeichen"]}
        add(_punkte(q, a["titel"], a.get("stichwoerter", "")), 1, e)
    # Desktop-Programme (3i S4): wie Apps nur mit Suchtext; Name aus der Desktop-Datei (nicht vertrauenswürdig: die
    # Such-Seite zeigt ihn nur als Text), dazu die Kennung
    for pr in quellen.get("programme", []) if q else []:
        add(_punkte(q, pr["titel"], pr["kennung"] + " programm"), 1,
            {"art": "programm", "titel": pr["titel"], "detail": t["programm"].format(pr["kennung"]),
             "befehl": "programm.oeffnen", "args": {"kennung": pr["kennung"]}})
    for f in quellen.get("favoriten", []):
        if f.get("typ") == "raum":
            titel, detail = t["raum"].format(f["name"]), t["fav_raum"]
            p = _punkte(q, f["name"], "raum arbeitsraum favorit" + (" workspace favourite favorite" if en else ""))
        elif f.get("typ") == "programm":
            titel, detail = f.get("titel") or f["kennung"], t["fav_programm"]
            p = _punkte(q, titel, f["kennung"], "favorit programm" + (" favourite favorite program" if en else ""))
        else:
            titel, detail = f.get("titel") or _kurz(f["url"]), t["fav_web"].format(_kurz(f["url"]))
            p = _punkte(q, titel, f["url"], "favorit" + (" favourite favorite" if en else ""))
        add(p, 2, {"art": "favorit", "titel": titel, "detail": detail,
                   "befehl": "favorit.oeffnen", "args": {"nummer": f["nummer"]}})
    for name in quellen.get("raeume", []):
        add(_punkte(q, name, "raum arbeitsraum laden" + (" workspace load" if en else "")) if q else 0, 3,
            {"art": "raum", "titel": t["raum_laden"].format(name), "detail": t["raum_laden_detail"],
             "befehl": "raum.laden", "args": {"name": name}})
    for name in quellen.get("layouts", []):
        add(_punkte(q, t["layout"].format(name), "layout aufteilung raster anordnung eigenes"
                    + (" grid custom" if en else "")) if q else 0, 4,
            {"art": "system", "titel": t["layout"].format(name), "detail": t["layout_eigen"], "befehl": "layout.setzen",
             "args": {"name": name}})
        add(_punkte(q, t["layout_bearbeiten"].format(name), "layout bearbeiten editor ändern aufteilung"
                    + (" edit change" if en else "")) if q else 0, 5,
            {"art": "system", "titel": t["layout_bearbeiten"].format(name), "detail": t["layout_editor"],
             "befehl": "layout.bearbeiten", "args": {"name": name}})
    # Dateien (F6): nur mit Suchtext, höchstens 8 Treffer (neueste zuerst kommen schon so an). Bilder, Text und PDF
    # öffnet Enter gleich in einer Ansicht (7.12.), Typen mit gewählter App in der App (Standard-Öffner, oeffnen.py),
    # alle anderen zeigt die Dateien-Kachel.
    n_dateien = 0
    oeffenbar = quellen.get("oeffnen", ANSICHT_TYPEN)   # Standard-Öffner: Ansicht oder gewählte App
    for d in quellen.get("dateien", []) if q else []:
        p = _punkte(q, d["anzeige"], d["name"])      # nur der Name, nicht der Ordner
        if p > 0 and n_dateien < 8:
            n_dateien += 1
            add(p, 3, {"art": "datei", "titel": d["anzeige"],
                       "detail": "%s · %s" % ((DATEI_TYPEN_EN if en else DATEI_TYPEN).get(d["typ"], t["datei_titel"]),
                                              d["ordner"] or t["dateien"]),
                       "befehl": "datei.oeffnen" if d["typ"] in oeffenbar else "dateien.oeffnen",
                       "args": {"ordner": d["ordner"], "name": d["name"]}})
    for titel, stichwoerter, befehl, args in SYSTEM:
        if en:
            titel, mehr = SYSTEM_EN[titel]
            stichwoerter = stichwoerter + " " + mehr
        add(_punkte(q, titel, stichwoerter) if q else 0, 4,
            {"art": "system", "titel": titel, "detail": t["systembefehl"], "befehl": befehl, "args": dict(args)})

    # "speichern NAME": offene Kacheln als Arbeitsraum speichern
    teile = q.split(" ", 1)
    if teile[0] in ("speichern", "sichern", "save"):
        # an jedem Leerraum trennen wie _norm (Tab, geschütztes Leerzeichen); bis 21.12. IndexError bei "save\tabend"
        name = anfrage.strip().split(None, 1)[1].strip() if len(teile) > 1 else ""
        if name and schema.valid_name(name):
            treffer.append((90, 0, 0, {"art": "system", "titel": t["speichern"].format(name),
                                       "detail": t["speichern_detail"],
                                       "befehl": "raum.speichern", "args": {"name": name}}))
        else:
            treffer.append((90, 0, 0, {"art": "hinweis", "titel": t["speichern_hinweis"],
                                       "detail": t["speichern_tippe"], "befehl": None, "args": {}}))
    # "entfernen …": Favoriten zum Entfernen anbieten
    if teile[0] in ("entfernen", "löschen", "loeschen", "remove", "delete"):
        rest = _norm(teile[1]) if len(teile) > 1 else ""
        for f in quellen.get("favoriten", []):
            titel = (t["raum"].format(f["name"]) if f.get("typ") == "raum" else f.get("titel") or f["kennung"]
                     if f.get("typ") == "programm" else f.get("titel") or _kurz(f["url"]))
            if not rest or rest in _norm(titel):
                treffer.append((80, 0, len(treffer), {"art": "system", "titel": t["fav_entfernen"].format(titel),
                                                      "detail": t["favorit_n"].format(f["nummer"]),
                                                      "befehl": "favorit.entfernen", "args": {"nummer": f["nummer"]}}))
        for name in quellen.get("layouts", []):
            if not rest or rest in _norm(name) or rest in "layout" or rest in "aufteilung":
                treffer.append((80, 0, len(treffer), {"art": "system", "titel": t["layout_loeschen"].format(name),
                                                      "detail": t["layout_loeschen_detail"],
                                                      "befehl": "layout.loeschen", "args": {"name": name}}))

    treffer.sort(key=lambda t: (-t[0], t[1], t[2]))
    # Mit Eingabe stehen am Ende „Im Web suchen“ und „Im App-Store suchen“ (nicht bei Web-Adressen). Die Websuche
    # zuerst: Findet die Suche sonst nichts, sucht Enter im Web, nicht im Store (Wunsch vom 10.12., PLAN.md 3t).
    store = _store_eintrag(anfrage.strip(), url, t) if anfrage.strip() else None
    out = [t[3] for t in treffer][:limit - 1 - (store is not None) if anfrage.strip() else limit]
    # Ohne Eingabe und ohne Treffer bleibt die Liste leer: Die Suche zeigt dann nur die Apps, das Feld sagt selbst,
    # was man eintippen kann. Bis 20.12. stand hier eine Erklärzeile mit Befehlen („viertel“, „speichern arbeit“),
    # markiert wie ein Treffer, den Enter aber nicht ausführte (PLAN.md 3zf).
    if anfrage.strip():
        name, basis = SUCHMASCHINEN.get(quellen.get("suchmaschine"), SUCHMASCHINEN[STANDARD_SUCHMASCHINE])
        out.append({"art": "web", "titel": t["web"].format(anfrage.strip()), "detail": name,
                    "befehl": "kachel.oeffnen", "args": {"url": basis + quote_plus(anfrage.strip())}})
    if store is not None:
        out.append(store)
    return out
