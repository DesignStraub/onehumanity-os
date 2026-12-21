"use strict";
// Einstellungen. Eigenes Token (Rolle "einstellungen"): Zustand lesen und nur die Befehle aus
// server.EINSTELLUNGEN_BEFEHLE. Die Seite spricht nur mit dem Daemon; der Daemon gibt Systemänderungen an den
// root-Dienst weiter. Alles mit textContent, nie als HTML. Texte Deutsch/Englisch über texte.js.
// Aufbau: Seitenleiste mit Bereichen (Filter), rechts genau ein Bereich. Die Leiste springt mit
// einstellungen.oeffnen(bereich) hierher (Long-Poll GET /api/einstellungen/bereich).
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/einstellungen");   // Token aus der Adresse entfernen
  const $ = (id) => document.getElementById(id);
  const T = window.Texte.t;

  window.Texte.dazu({
    "einst.bereiche": "Bereiche", "einst.suchen": "Suchen", "einst.kein_treffer": "Nichts gefunden",
    "bereich.netz": "Netzwerk", "bereich.bluetooth": "Bluetooth", "bereich.ton": "Ton",
    "bereich.darstellung": "Darstellung", "bereich.leiste": "Leiste", "bereich.sperre": "Sperrbildschirm",
    "bereich.energie": "Energie", "bereich.sprache": "Sprache & Region", "bereich.suche": "Browser & Suche",
    "bereich.info": "Über dieses Gerät", "bereich.dateien": "Dateien", "bereich.konto": "Konto",
    "dateien.text": "Womit sich eine Datei öffnet, wenn du sie in Dateien oder in der Suche öffnest",
    "dateien.oeffnen_mit": "Öffnen mit", "dateien.ansicht": "Ansicht", "dateien.nicht_gewaehlt": "Keine App",
    "dateien.keine_app": "Keine App installiert, die das öffnet",
    "dateien.typ.bild": "Bilder", "dateien.typ.pdf": "PDF", "dateien.typ.text": "Text", "dateien.typ.audio": "Audio",
    "dateien.typ.video": "Video", "dateien.typ.dokument": "Dokumente", "dateien.typ.archiv": "Archive",
    "dateien.hilfe": "Eine App bekommt nur die Dateien, die du mit ihr öffnest, und nur, wenn du sie hier gewählt hast. Apps, die Dateien öffnen, findest du im App-Store.",
    "netz.text": "Verbindung über Kabel (LAN) oder WLAN", "netz.verbindung": "Verbindung", "netz.wlan": "WLAN",
    "netz.trennen": "Trennen", "netz.suchen": "Netze suchen", "netz.passwort": "WLAN-Passwort",
    "netz.verbinden": "Verbinden", "netz.lan": "Über Kabel verbunden", "netz.wlan_an": "Über WLAN verbunden",
    "netz.lan_ohne": "Kabel steckt, aber keine Verbindung", "netz.keins": "Nicht verbunden",
    "netz.verbunden_mit": "Verbunden mit {ssid}", "netz.nicht_verbunden": "Nicht verbunden",
    "netz.kein_wlan": "Kein WLAN in diesem Gerät", "netz.sucht": "Suche …", "netz.offen": "offen",
    "netz.geschuetzt": "geschützt", "netz.keine_netze": "Keine Netze gefunden", "st.lan": "LAN", "st.wlan": "WLAN",
    "st.aus": "Aus", "st.an": "An", "st.offline": "Offline", "st.kein_passwort": "Kein Passwort",
    "bt.text": "Kopfhörer, Lautsprecher, Mäuse und Tastaturen", "bt.meine": "Meine Geräte",
    "bt.keine": "Noch keine Geräte gekoppelt", "bt.naehe": "Geräte in der Nähe", "bt.suchen": "Suchen",
    "bt.suchen_text": "Gerät in den Kopplungsmodus bringen und „Suchen“ wählen",
    "bt.kein_adapter": "Kein Bluetooth in diesem Gerät", "bt.an": "An – sichtbar für gekoppelte Geräte",
    "bt.aus": "Aus", "bt.verbunden": "Verbunden", "bt.getrennt": "Nicht verbunden", "bt.verbinden": "Verbinden",
    "bt.trennen": "Trennen", "bt.entfernen": "Entfernen", "bt.wirklich": "Wirklich entfernen?",
    "bt.sucht": "Suche …", "bt.nichts": "Keine neuen Geräte gefunden", "bt.unbenannt": "Unbenanntes Gerät",
    "ton.text": "Lautstärke der Lautsprecher und Kopfhörer", "ton.lautstaerke": "Lautstärke", "ton.an": "Ton an",
    "ton.stumm": "Stumm", "ton.keine_karte": "Keine Soundkarte in diesem Gerät",
    "darst.text": "Größe, Hintergrund zwischen den Fenstern, Fokusrahmen und Abstände", "darst.helligkeit": "Helligkeit",
    "darst.hintergrund": "Hintergrund", "darst.eigene_farbe": "Eigene Farbe als #rrggbb",
    "darst.akzent": "Fokusrahmen", "darst.akzent_text": "Rahmen um das aktive Fenster", "darst.abstand": "Abstand",
    "darst.ohne": "Ohne", "darst.kein_licht": "Nur auf Geräten mit regelbarer Beleuchtung",
    "darst.groesse": "Größe", "darst.groesse_text": "Wie groß alles erscheint. Wechselst du zwischen 100\u00a0% und einer größeren Stufe, laden alle Fenster neu.",
    "darst.auto": "Automatisch", "darst.auto_wert": "Auto ({p}\u00a0%)", "darst.groesse_neustart": "Noch nicht angewendet",
    "darst.groesse_anwenden": "Jetzt anwenden",
    "darst.groesse_wechsel": "Jetzt {jetzt}\u00a0%, danach {dann}\u00a0%", "darst.groesse_wechsel_von": "{name}: jetzt {jetzt}\u00a0%, danach {dann}\u00a0%",
    "leiste.text": "Farbe, Form, Position und was die Leiste zeigt", "leiste.farbe": "Farbe", "leiste.form": "Form",
    "leiste.rand": "Position", "rand.unten": "Unten", "rand.oben": "Oben", "rand.links": "Links",
    "rand.rechts": "Rechts",
    "leiste.ausblenden": "Leiste automatisch ausblenden",
    "leiste.ausblenden_text": "Sie erscheint, wenn der Zeiger kurz an ihrem Bildschirmrand bleibt. Fenster nutzen dann den ganzen Bildschirm.",
    "leiste.datum": "Datum neben der Uhr", "leiste.datum_senkrecht": "Datum unter der Uhr",
    "leiste.sekunden": "Sekunden", "leiste.prozent": "Akku in Prozent",
    "leiste.prozent_text": "Nur auf Geräten mit Akku", "leiste.animationen": "Ein- und Ausblenden animieren",
    "leiste.elemente": "Elemente", "leiste.zurueck": "Zurücksetzen",
    "leiste.elemente_text": "Wähle für jedes Element einen Platz: Links, Mitte, Rechts oder Aus. Mit ‹ › änderst du "
      + "die Reihenfolge an diesem Platz. Ausgeschaltete Elemente findest du weiter über die Suche.",
    "leiste.elemente_text_senkrecht": "Wähle für jedes Element einen Platz: Oben, Mitte, Unten oder Aus. Mit ˄ ˅ änderst "
      + "du die Reihenfolge an diesem Platz. Ausgeschaltete Elemente findest du weiter über die Suche.",
    "leiste.links_hin": "{name} weiter nach links", "leiste.rechts_hin": "{name} weiter nach rechts",
    "leiste.hoch_hin": "{name} weiter nach oben", "leiste.runter_hin": "{name} weiter nach unten",
    "leiste.ort": "Ort: {name}",
    "leiste.el.adresse": "Aktives Fenster", "leiste.el.desktops": "Desktops", "leiste.el.layouts": "Aufteilungen",
    "leiste.el.fenster": "Neues Fenster", "leiste.el.anpassen": "Aufteilung anpassen",
    "leiste.el.favoriten": "Favoriten", "leiste.el.netz": "Netzwerk",
    "leiste.el.bluetooth": "Bluetooth", "leiste.el.ton": "Lautstärke", "leiste.el.akku": "Akku", "leiste.el.uhr": "Uhr",
    "leiste.el.einstellungen": "Einstellungen", "leiste.el.energie": "Ein/Aus", "leiste.el.inbox": "Inbox",
    "leiste.el.anheften": "Anheften",
    "ort.links": "Links", "ort.mitte": "Mitte", "ort.rechts": "Rechts", "ort.aus": "Aus",
    "ort.oben": "Oben", "ort.unten": "Unten",
    "form.schwebend": "Schwebend", "form.breit": "Volle Breite", "form.breit_senkrecht": "Volle Höhe",
    "sperre.text": "Schützt die offenen Fenster, wenn du nicht am Gerät bist", "sperre.jetzt": "Jetzt sperren",
    "sperre.sperren": "Sperren",
    "sperre.auto": "Automatisch sperren", "sperre.auto_text": "Nach so vielen Minuten ohne Eingabe",
    "sperre.nie": "Nie", "sperre.min": "{n}\u00a0min", "sperre.passwort": "Passwort",
    "sperre.pw_an": "Passwort ist gesetzt", "sperre.pw_an_text": "Zum Entsperren nötig",
    "sperre.pw_pflicht_text": "Zum Entsperren nötig – auf diesem Gerät Pflicht",
    "konto.text": "Das Passwort, mit dem du das Gerät entsperrst",
    "konto.speicher_an": "Es schützt auch die gespeicherten Anmeldungen bei Websites",
    "konto.speicher_aus": "Ohne Passwort bleiben Anmeldungen bei Websites nicht gespeichert",
    "konto.anmeldungen": "Anmeldungen bei Websites", "konto.abmelden": "Abmelden",
    "konto.abmelden_text": "Schließt alle Fenster und sperrt das Gerät. Anmeldungen bei Websites bleiben verschlossen, bis du es wieder entsperrst",
    "konto.abmelden_wirklich": "Wirklich abmelden?", "konto.entfernen": "Alle Anmeldungen entfernen",
    "konto.entfernen_knopf": "Entfernen", "konto.entfernen_wirklich": "Wirklich entfernen?",
    "konto.websites": "Für {n} Websites gespeichert. Beim Entfernen laden offene Fenster neu",
    "konto.websites_eins": "Für eine Website gespeichert. Beim Entfernen laden offene Fenster neu",
    "konto.websites_keine": "Keine gespeichert",
    "konto.websites_aus": "Beim Entfernen laden offene Fenster abgemeldet neu",
    "sperre.pw_aus": "Kein Passwort", "sperre.pw_aus_text": "Entsperren geht mit einem Klick",
    "sperre.pw_alt": "Bisheriges Passwort", "sperre.pw_neu": "Neues Passwort", "sperre.pw_wieder": "Neues Passwort wiederholen",
    "sperre.pw_setzen": "Passwort setzen", "sperre.pw_aendern": "Passwort ändern", "sperre.pw_entfernen": "Passwort entfernen",
    "sperre.pw_wirklich": "Wirklich entfernen?",
    "sperre.pw_hilfe": "4 bis 128 Zeichen. Gut merken: Ein vergessenes Passwort lässt sich nicht zurücksetzen.",
    "sperre.pw_kurz": "Das Passwort braucht mindestens 4 Zeichen", "sperre.pw_ungleich": "Die neuen Passwörter stimmen nicht überein",
    "sperre.pw_alt_fehlt": "Bitte zuerst das bisherige Passwort eingeben", "sperre.pw_gesetzt": "Passwort gesetzt",
    "sperre.pw_geaendert": "Passwort geändert", "sperre.pw_entfernt": "Passwort entfernt",
    "sperre.hintergrund": "Hintergrund", "sperre.hg.schwarz": "Schwarz", "sperre.hg.nacht": "Nacht",
    "sperre.hg.graphit": "Graphit", "sperre.hg.daemmerung": "Dämmerung", "sperre.hg.wald": "Wald", "sperre.hg.meer": "Meer",
    "sperre.hg.bild": "Eigenes Bild", "sperre.eigenes": "Eigenes Bild aus Dateien",
    "sperre.eigenes_text": "PNG, JPEG, GIF oder WebP, bis 16\u00a0MB", "sperre.keine_bilder": "Keine Bilder in Dateien",
    "sperre.nehmen": "Übernehmen",
    "energie.text": "Stromsparen, Bildschirm, Sperren, Neustart und Ausschalten", "energie.akku": "Akku",
    "energie.neustart_text": "Offene Fenster kommen danach wieder",
    "energie.neustart": "Neu starten", "energie.aus": "Ausschalten", "energie.wirklich_neu": "Wirklich neu starten?",
    "energie.wirklich_aus": "Wirklich ausschalten?", "energie.laedt": "Lädt", "energie.voll": "Voll geladen",
    "energie.netzteil": "Am Netzteil", "energie.entlaedt": "Läuft mit Akku", "energie.niedrig": "Bald aufladen",
    "energie.bildschirm": "Bildschirm aus", "energie.bildschirm_text": "Nach so vielen Minuten ohne Eingabe; kurz vorher wird er dunkler",
    "energie.profil": "Energieprofil", "energie.profil_text": "Sparen schont den Akku, Leistung macht das Gerät schneller",
    "energie.p.sparen": "Sparen", "energie.p.ausgeglichen": "Ausgeglichen", "energie.p.leistung": "Leistung",
    "energie.stromsparen": "Stromsparen", "energie.sp.aus": "Aus", "energie.sp.an": "An", "energie.sp.automatisch": "Automatisch",
    "energie.sp.aktiv": "Aktiv", "energie.sp.inaktiv": "Aus", "energie.sp.zeile": "{stand}: {grund}",
    "energie.sp.g.kein_akku": "kein Systemakku", "energie.sp.g.kein_laptop": "das Gehäuse ist kein Laptop",
    // Seit 21.12. (PLAN.md 3zj): Standardmäßig laufen alle Fenster frei; „Automatisch“ wirkt nur im Akkubetrieb
    "energie.sp.g.vm": "virtuelle Maschine ohne Akku", "energie.sp.g.netzteil": "am Netzteil – wirkt erst im Akkubetrieb",
    "energie.sp.g.an": "verdeckte Fenster ruhen, andere ohne Fokus laufen langsamer",
    "energie.sp.g.akkubetrieb": "Akkubetrieb – verdeckte Fenster ruhen, andere ohne Fokus laufen langsamer, Bildschirm nach höchstens 2\u00a0min aus",
    "sprache.text": "Sprache, Tastatur, Zeitzone und Uhrzeit", "sprache.sprache": "Sprache",
    "sprache.sprache_text": "Andere schon offene Fenster wechseln die Sprache, wenn du sie neu öffnest",
    "sprache.tastatur": "Tastatur", "sprache.zeitzone": "Zeitzone", "sprache.uhrzeit": "Uhrzeit aus dem Netz",
    "sprache.abgleichen": "Jetzt abgleichen", "sprache.synchron": "Automatisch – mit dem Netz abgeglichen",
    "sprache.nicht_synchron": "Automatisch – noch nicht abgeglichen", "sprache.unbekannt": "Unbekannt",
    "sprache.gleicht_ab": "Uhrzeit wird abgeglichen …", "sprache.standard_tastatur": "Standard (Englisch, USA)",
    "sprache.einrichtung": "Einrichtung", "sprache.einrichtung_text": "Die Schritte vom ersten Start noch einmal durchgehen",
    "sprache.einrichtung_starten": "Wiederholen",
    "suche.text": "Suchmaschine und Zwischenspeicher für Websites", "suche.maschine": "Suchmaschine",
    "suche.maschine_text": "Für „Im Web suchen“ in der Suche (Super antippen)",
    "cache.titel": "Zwischenspeicher", "cache.behalten": "Websites zwischenspeichern",
    "cache.info": "Belegt: {a} für {n} Websites", "cache.info_eins": "Belegt: {a} für eine Website", "cache.info_leer": "Noch nichts gespeichert", "cache.info_aus": "Aus – nichts bleibt auf dem Gerät",
    "cache.info_fehlt": "Auf diesem Gerät nicht eingerichtet", "cache.leeren": "Zwischenspeicher leeren",
    "cache.leeren_text": "Für alle Websites; bei offenen Fenstern, sobald du sie schließt", "cache.leeren_knopf": "Leeren",
    "cache.geleert_spaeter": "Geleert – bei offenen Fenstern ({n}), sobald du sie schließt",
    "cache.hilfe": "Bilder, Skripte und Schriften von Websites bleiben auf dem Gerät, Seiten laden dann schneller (zusammen höchstens 512\u00a0MB). Anmeldungen bei Websites gehören nicht dazu (siehe Konto).",
    "info.version": "Version {v}", "info.system": "System", "info.geraet": "Gerät", "info.prozessor": "Prozessor", "info.kerne": "{n} Kerne",
    "info.speicher": "Arbeitsspeicher", "info.platte": "Speicherplatz", "info.frei": "{a} von {b} frei",
    "info.kernel": "Kernel", "info.laufzeit": "Läuft seit", "info.updates": "Updates",
    "info.auto": "Sicherheitsupdates automatisch", "info.auto_aus": "Automatische Updates aus",
    "info.zuletzt": "zuletzt am {d}",
    "bereich.programme": "Desktop-Programme",
    "programme.text": "Programme wie GIMP, Inkscape oder LibreOffice, abgeschirmt vom System",
    "programme.option": "Desktop-Programme", "programme.ein": "Einschalten", "programme.aus": "Ausschalten",
    "programme.ein_wirklich": "Wirklich einschalten?", "programme.aus_wirklich": "Wirklich ausschalten?",
    "programme.nochmal": "Erneut versuchen",
    "programme.st_aus": "Aus – Einschalten lädt etwa 135\u00a0MB", "programme.st_halb": "Nicht fertig eingerichtet",
    "programme.st_an0": "An – noch keine Programme. Installieren geht hier noch nicht", "programme.st_an1": "An – 1 Programm",
    "programme.st_an": "An – {n} Programme", "programme.st_ein": "Wird eingeschaltet …",
    "programme.st_aus_laeuft": "Wird ausgeschaltet …", "programme.fehler": "Zuletzt nicht geklappt: {f}",
    "programme.s.paketlisten": "Paketlisten laden …", "programme.s.pakete": "Pakete installieren …",
    "programme.s.flathub": "Flathub einrichten …", "programme.s.rechte": "Rechte sperren …",
    "programme.s.programme_entfernen": "Programme entfernen …", "programme.s.pakete_entfernen": "Pakete entfernen …",
    "programme.s.nutzer_entfernen": "Aufräumen …",
    "programme.s.pruefen": "Programm prüfen …", "programme.s.laden": "Programm laden …",
    "programme.s.rechte_programm": "Rechte des Programms sperren …",
    "programme.s.programm_entfernen": "Programm entfernen …", "programme.s.laufzeiten": "Laufzeiten aufräumen …",
    "programme.st_inst": "Programm wird installiert …", "programme.st_entf": "Programm wird entfernt …",
    "programme.hilfe": "Eingeschaltet braucht das System etwa 135\u00a0MB mehr Platz; jedes Programm braucht zusätzlich Platz und mehr Arbeitsspeicher als eine Web-App. Programme sehen nur die Dateien, die du ihnen beim Öffnen oder Speichern gibst, und kommen nicht ins Internet, bis du es erlaubst. Ganz so sicher wie Web-Apps sind sie trotzdem nicht.",
    "bereich.updates": "Updates",
    "updates.text": "Neue Versionen kommen von selbst und werden beim nächsten Neustart aktiv",
    "updates.version": "Version", "updates.version_vorschau": "{v} · Kanal Vorschau",
    "updates.pruefung": "Letzte Prüfung", "updates.pruefen": "Jetzt prüfen", "updates.prueft": "Sucht nach Updates …",
    "updates.nie": "Noch nicht geprüft", "updates.e.aktuell": "Keine neue Version", "updates.e.wartet": "Version {v} ist bereit",
    "updates.e.verschoben": "Version {v} gefunden – lädt am Netzteil oder ab 30\u00a0% Akku", "updates.e.fehler": "Fehler",
    "updates.neustart_noetig": "Wartet auf Neustart", "updates.neustart": "Jetzt neu starten",
    "updates.wird_aktiv": "Danach läuft Version {v}", "updates.zurueck_zu": "Danach läuft wieder Version {v}",
    "updates.st_neustart": "Neustart", "updates.neustart_empfohlen": "Neustart empfohlen",
    "updates.n.system": "Ein Systemupdate wirkt erst nach einem Neustart",
    "updates.n.paket": "1 Systempaket seit dem Start aktualisiert",
    "updates.n.pakete": "{n} Systempakete seit dem Start aktualisiert",
    "updates.n.sicherheit1": "davon 1 Sicherheitsupdate", "updates.n.sicherheit": "davon {n} Sicherheitsupdates",
    "updates.n.seit": "Ein Sicherheitsupdate wartet seit {n} Tagen", "updates.n.seit1": "Ein Sicherheitsupdate wartet seit einem Tag",
    "updates.n.seit0": "Ein Sicherheitsupdate wartet seit heute",
    "updates.n.seit_m": "Sicherheitsupdates warten seit {n} Tagen", "updates.n.seit1_m": "Sicherheitsupdates warten seit einem Tag",
    "updates.n.seit0_m": "Sicherheitsupdates warten seit heute",
    "updates.debian": "Systempakete",
    "updates.kanal": "Kanal", "updates.kanal_text": "Vorschau bekommt neue Versionen früher (nur im Profil dev)",
    "updates.k.stabil": "Stabil", "updates.k.vorschau": "Vorschau",
    "updates.vorherige": "Vorherige Version", "updates.vorherige_text": "{v} – Zurückgehen wirkt beim nächsten Neustart",
    "updates.zurueck": "Zurück", "updates.zurueck_auf": "Zurück auf {v}", "updates.wirklich_zurueck": "Wirklich zurück?",
    "updates.verlauf": "Verlauf", "updates.verlauf_leer": "Noch keine Einträge",
    "updates.v.wechsel": "Auf Version {v} gewechselt", "updates.v.von": "vorher {v}",
    "updates.v.zurueck": "Zurück auf Version {v}", "updates.v.verworfen": "Wartende Version {v} verworfen",
    "updates.v.ruecksprung": "Zurück auf Version {v}", "updates.v.startete_nicht": "Version {v} startete nicht richtig",
    "updates.v.unmoeglich": "Version {v} startete nicht richtig, eine vorherige gibt es nicht",
    "updates.v.geladen": "Version {v} geladen", "updates.v.abgelehnt": "Version {v} abgelehnt",
    "updates.v.fehler": "Prüfung fehlgeschlagen", "updates.v.fehler_mal": "Prüfung {n}-mal fehlgeschlagen",
    "updates.v.app": "{t} auf {v} aktualisiert", "updates.v.app_auto": "{t} automatisch auf {v} aktualisiert",
    "updates.apps": "App-Updates", "updates.apps_keine": "Alle Apps sind aktuell", "updates.apps_nie": "Noch nicht geprüft (täglich und im App-Store)",
    "updates.apps_eins": "1 Update bereit", "updates.apps_n": "{n} Updates bereit",
    "updates.apps_nur_rechte": "Warten auf deine Bestätigung",
    "updates.apps_alle": "Alle installieren", "updates.apps_laeuft": "Wird installiert …",
    "updates.apps_rechte": "Neue Rechte", "updates.apps_store": "App-Store",
    "updates.apps_rechte_eins": "1 App möchte neue Rechte – bitte im App-Store bestätigen",
    "updates.apps_rechte_n": "{n} Apps möchten neue Rechte – bitte im App-Store bestätigen",
    "updates.apps_auto": "Automatisch installieren",
    "updates.apps_auto_text": "Nie mit neuen Rechten, nie im Akkubetrieb unter 30\u00a0% und nie, solange die App offen ist",
    "dienst.fehlt": "{meldung} – Ton, Helligkeit, WLAN, Bluetooth, Zeit und Energie gehen gerade nicht.",
    "dienst.nicht_erreichbar": "Einstellungs-Dienst nicht erreichbar", "verbindung": "Verbindung: {fehler}",
  }, {
    "einst.bereiche": "Sections", "einst.suchen": "Search", "einst.kein_treffer": "Nothing found",
    "bereich.netz": "Network", "bereich.bluetooth": "Bluetooth", "bereich.ton": "Sound",
    "bereich.darstellung": "Appearance", "bereich.leiste": "Bar", "bereich.sperre": "Lock screen",
    "bereich.energie": "Power", "bereich.sprache": "Language & Region", "bereich.suche": "Browser & Search",
    "bereich.info": "About this device", "bereich.dateien": "Files", "bereich.konto": "Account",
    "dateien.text": "What opens a file when you open it in Files or in search",
    "dateien.oeffnen_mit": "Open with", "dateien.ansicht": "Viewer", "dateien.nicht_gewaehlt": "No app",
    "dateien.keine_app": "No installed app opens this",
    "dateien.typ.bild": "Images", "dateien.typ.pdf": "PDF", "dateien.typ.text": "Text", "dateien.typ.audio": "Audio",
    "dateien.typ.video": "Video", "dateien.typ.dokument": "Documents", "dateien.typ.archiv": "Archives",
    "dateien.hilfe": "An app only gets the files you open with it, and only if you chose it here. Apps that open files are in the App Store.",
    "netz.text": "Connection via cable (Ethernet) or Wi-Fi", "netz.verbindung": "Connection", "netz.wlan": "Wi-Fi",
    "netz.trennen": "Disconnect", "netz.suchen": "Find networks", "netz.passwort": "Wi-Fi password",
    "netz.verbinden": "Connect", "netz.lan": "Connected via cable", "netz.wlan_an": "Connected via Wi-Fi",
    "netz.lan_ohne": "Cable plugged in, but not connected", "netz.keins": "Not connected",
    "netz.verbunden_mit": "Connected to {ssid}", "netz.nicht_verbunden": "Not connected",
    "netz.kein_wlan": "This device has no Wi-Fi", "netz.sucht": "Searching …", "netz.offen": "open",
    "netz.geschuetzt": "secured", "netz.keine_netze": "No networks found", "st.lan": "Ethernet", "st.wlan": "Wi-Fi",
    "st.aus": "Off", "st.an": "On", "st.offline": "Offline", "st.kein_passwort": "No password",
    "bt.text": "Headphones, speakers, mice and keyboards", "bt.meine": "My devices",
    "bt.keine": "No devices paired yet", "bt.naehe": "Nearby devices", "bt.suchen": "Search",
    "bt.suchen_text": "Put the device into pairing mode and choose “Search”",
    "bt.kein_adapter": "This device has no Bluetooth", "bt.an": "On – visible to paired devices",
    "bt.aus": "Off", "bt.verbunden": "Connected", "bt.getrennt": "Not connected", "bt.verbinden": "Connect",
    "bt.trennen": "Disconnect", "bt.entfernen": "Remove", "bt.wirklich": "Really remove?",
    "bt.sucht": "Searching …", "bt.nichts": "No new devices found", "bt.unbenannt": "Unnamed device",
    "ton.text": "Volume of speakers and headphones", "ton.lautstaerke": "Volume", "ton.an": "Sound on",
    "ton.stumm": "Muted", "ton.keine_karte": "This device has no sound card",
    "darst.text": "Size, background between the windows, focus ring and gaps", "darst.helligkeit": "Brightness",
    "darst.hintergrund": "Background", "darst.eigene_farbe": "Custom colour as #rrggbb",
    "darst.akzent": "Focus ring", "darst.akzent_text": "Ring around the active window", "darst.abstand": "Gap",
    "darst.ohne": "None", "darst.kein_licht": "Only on devices with adjustable backlight",
    "darst.groesse": "Size", "darst.groesse_text": "How large everything appears. Switching between 100\u00a0% and a larger size reloads all windows.",
    "darst.auto": "Automatic", "darst.auto_wert": "Auto ({p}\u00a0%)", "darst.groesse_neustart": "Not applied yet",
    "darst.groesse_anwenden": "Apply now",
    "darst.groesse_wechsel": "Now {jetzt}\u00a0%, then {dann}\u00a0%", "darst.groesse_wechsel_von": "{name}: now {jetzt}\u00a0%, then {dann}\u00a0%",
    "leiste.text": "Colour, shape, position and what the bar shows", "leiste.farbe": "Colour",
    "leiste.form": "Shape", "leiste.datum": "Date next to the clock",
    "leiste.datum_senkrecht": "Date below the clock", "leiste.sekunden": "Seconds",
    "leiste.rand": "Position", "rand.unten": "Bottom", "rand.oben": "Top", "rand.links": "Left",
    "rand.rechts": "Right",
    "leiste.ausblenden": "Hide the bar automatically",
    "leiste.ausblenden_text": "It appears when the pointer stays at its screen edge for a moment. Windows then use the whole screen.",
    "leiste.prozent": "Battery in percent", "leiste.prozent_text": "Only on devices with a battery",
    "leiste.animationen": "Animate showing and hiding", "leiste.elemente": "Items", "leiste.zurueck": "Reset",
    "leiste.elemente_text": "Choose a place for each item: Left, Centre, Right or Off. Use ‹ › to change the order "
      + "within that place. Items that are off are still in search.",
    "leiste.elemente_text_senkrecht": "Choose a place for each item: Top, Centre, Bottom or Off. Use ˄ ˅ to change the "
      + "order within that place. Items that are off are still in search.",
    "leiste.links_hin": "Move {name} left", "leiste.rechts_hin": "Move {name} right", "leiste.ort": "Place: {name}",
    "leiste.hoch_hin": "Move {name} up", "leiste.runter_hin": "Move {name} down",
    "leiste.el.adresse": "Active window", "leiste.el.desktops": "Desktops", "leiste.el.layouts": "Layouts",
    "leiste.el.fenster": "New window", "leiste.el.anpassen": "Adjust layout",
    "leiste.el.favoriten": "Favourites", "leiste.el.netz": "Network",
    "leiste.el.bluetooth": "Bluetooth", "leiste.el.ton": "Volume", "leiste.el.akku": "Battery", "leiste.el.uhr": "Clock",
    "leiste.el.einstellungen": "Settings", "leiste.el.energie": "Power", "leiste.el.inbox": "Inbox",
    "leiste.el.anheften": "Pin",
    "ort.links": "Left", "ort.mitte": "Centre", "ort.rechts": "Right", "ort.aus": "Off",
    "ort.oben": "Top", "ort.unten": "Bottom",
    "form.schwebend": "Floating", "form.breit": "Full width", "form.breit_senkrecht": "Full height",
    "sperre.text": "Protects your open windows while you are away", "sperre.jetzt": "Lock now", "sperre.sperren": "Lock",
    "sperre.auto": "Lock automatically", "sperre.auto_text": "After this many minutes without input",
    "sperre.nie": "Never", "sperre.min": "{n}\u00a0min", "sperre.passwort": "Password",
    "sperre.pw_an": "Password is set", "sperre.pw_an_text": "Needed to unlock",
    "sperre.pw_pflicht_text": "Needed to unlock – required on this device",
    "konto.text": "The password that unlocks the device",
    "konto.speicher_an": "It also protects your saved website logins",
    "konto.speicher_aus": "Without a password, website logins are not kept",
    "konto.anmeldungen": "Website logins", "konto.abmelden": "Sign out",
    "konto.abmelden_text": "Closes all windows and locks the device. Website logins stay locked away until you unlock it again",
    "konto.abmelden_wirklich": "Really sign out?", "konto.entfernen": "Remove all logins",
    "konto.entfernen_knopf": "Remove", "konto.entfernen_wirklich": "Really remove?",
    "konto.websites": "Saved for {n} websites. Removing them reloads open windows",
    "konto.websites_eins": "Saved for one website. Removing it reloads open windows",
    "konto.websites_keine": "None saved",
    "konto.websites_aus": "Removing reloads open windows signed out",
    "sperre.pw_aus": "No password", "sperre.pw_aus_text": "Unlocking takes one click",
    "sperre.pw_alt": "Current password", "sperre.pw_neu": "New password", "sperre.pw_wieder": "Repeat new password",
    "sperre.pw_setzen": "Set password", "sperre.pw_aendern": "Change password", "sperre.pw_entfernen": "Remove password",
    "sperre.pw_wirklich": "Really remove?",
    "sperre.pw_hilfe": "4 to 128 characters. Remember it well: a forgotten password cannot be reset.",
    "sperre.pw_kurz": "The password needs at least 4 characters", "sperre.pw_ungleich": "The new passwords don't match",
    "sperre.pw_alt_fehlt": "Please enter the current password first", "sperre.pw_gesetzt": "Password set",
    "sperre.pw_geaendert": "Password changed", "sperre.pw_entfernt": "Password removed",
    "sperre.hintergrund": "Background", "sperre.hg.schwarz": "Black", "sperre.hg.nacht": "Night",
    "sperre.hg.graphit": "Graphite", "sperre.hg.daemmerung": "Dusk", "sperre.hg.wald": "Forest", "sperre.hg.meer": "Ocean",
    "sperre.hg.bild": "Your own picture", "sperre.eigenes": "Your own picture from Files",
    "sperre.eigenes_text": "PNG, JPEG, GIF or WebP, up to 16\u00a0MB", "sperre.keine_bilder": "No pictures in Files",
    "sperre.nehmen": "Apply",
    "energie.text": "Power saving, screen, lock, restart and shutdown", "energie.akku": "Battery",
    "energie.neustart_text": "Open windows come back afterwards",
    "energie.neustart": "Restart", "energie.aus": "Shut down", "energie.wirklich_neu": "Really restart?",
    "energie.wirklich_aus": "Really shut down?", "energie.laedt": "Charging", "energie.voll": "Fully charged",
    "energie.netzteil": "Plugged in", "energie.entlaedt": "On battery", "energie.niedrig": "Charge soon",
    "energie.bildschirm": "Screen off", "energie.bildschirm_text": "After this many minutes without input; it dims shortly before",
    "energie.profil": "Power mode", "energie.profil_text": "Saver spares the battery, Performance makes the device faster",
    "energie.p.sparen": "Saver", "energie.p.ausgeglichen": "Balanced", "energie.p.leistung": "Performance",
    "energie.stromsparen": "Power saving", "energie.sp.aus": "Off", "energie.sp.an": "On", "energie.sp.automatisch": "Automatic",
    "energie.sp.aktiv": "Active", "energie.sp.inaktiv": "Off", "energie.sp.zeile": "{stand}: {grund}",
    "energie.sp.g.kein_akku": "no system battery", "energie.sp.g.kein_laptop": "the case is not a laptop",
    "energie.sp.g.vm": "virtual machine without a battery", "energie.sp.g.netzteil": "plugged in – starts on battery",
    "energie.sp.g.an": "hidden windows rest, others without focus run slower",
    "energie.sp.g.akkubetrieb": "on battery – hidden windows rest, others without focus run slower, screen off after 2\u00a0min at most",
    "sprache.text": "Language, keyboard, time zone and time", "sprache.sprache": "Language",
    "sprache.sprache_text": "Other windows that are already open switch language when you reopen them",
    "sprache.tastatur": "Keyboard", "sprache.zeitzone": "Time zone", "sprache.uhrzeit": "Time from the network",
    "sprache.abgleichen": "Sync now", "sprache.synchron": "Automatic – synced with the network",
    "sprache.nicht_synchron": "Automatic – not synced yet", "sprache.unbekannt": "Unknown",
    "sprache.gleicht_ab": "Syncing the time …", "sprache.standard_tastatur": "Default (English, US)",
    "sprache.einrichtung": "Setup", "sprache.einrichtung_text": "Go through the first-time setup again",
    "sprache.einrichtung_starten": "Run again",
    "suche.text": "Search engine and website cache", "suche.maschine": "Search engine",
    "suche.maschine_text": "For “Search the web” in search (tap Super)",
    "cache.titel": "Cache", "cache.behalten": "Keep a cache of websites",
    "cache.info": "{a} used by {n} websites", "cache.info_eins": "{a} used by one website", "cache.info_leer": "Nothing stored yet", "cache.info_aus": "Off – nothing stays on the device",
    "cache.info_fehlt": "Not set up on this device", "cache.leeren": "Clear cache",
    "cache.leeren_text": "For all websites; for open windows once you close them", "cache.leeren_knopf": "Clear",
    "cache.geleert_spaeter": "Cleared – for open windows ({n}) once you close them",
    "cache.hilfe": "Images, scripts and fonts from websites stay on the device so pages load faster (512\u00a0MB at most in total). Website logins are not part of it (see Account).",
    "info.version": "Version {v}", "info.system": "System", "info.geraet": "Device", "info.prozessor": "Processor", "info.kerne": "{n} cores",
    "info.speicher": "Memory", "info.platte": "Storage", "info.frei": "{a} free of {b}",
    "info.kernel": "Kernel", "info.laufzeit": "Running for", "info.updates": "Updates",
    "info.auto": "Automatic security updates", "info.auto_aus": "Automatic updates off",
    "info.zuletzt": "last on {d}",
    "bereich.programme": "Desktop programs",
    "programme.text": "Programs like GIMP, Inkscape or LibreOffice, shielded from the system",
    "programme.option": "Desktop programs", "programme.ein": "Turn on", "programme.aus": "Turn off",
    "programme.ein_wirklich": "Really turn on?", "programme.aus_wirklich": "Really turn off?",
    "programme.nochmal": "Try again",
    "programme.st_aus": "Off – turning on downloads about 135\u00a0MB", "programme.st_halb": "Not fully set up",
    "programme.st_an0": "On – no programs yet. Installing isn’t possible here yet", "programme.st_an1": "On – 1 program",
    "programme.st_an": "On – {n} programs", "programme.st_ein": "Turning on …",
    "programme.st_aus_laeuft": "Turning off …", "programme.fehler": "Last attempt failed: {f}",
    "programme.s.paketlisten": "Loading package lists …", "programme.s.pakete": "Installing packages …",
    "programme.s.flathub": "Setting up Flathub …", "programme.s.rechte": "Locking down permissions …",
    "programme.s.programme_entfernen": "Removing programs …", "programme.s.pakete_entfernen": "Removing packages …",
    "programme.s.nutzer_entfernen": "Cleaning up …",
    "programme.s.pruefen": "Checking program …", "programme.s.laden": "Downloading program …",
    "programme.s.rechte_programm": "Locking down the program …",
    "programme.s.programm_entfernen": "Removing program …", "programme.s.laufzeiten": "Cleaning up runtimes …",
    "programme.st_inst": "Installing program …", "programme.st_entf": "Removing program …",
    "programme.hilfe": "When on, the system needs about 135\u00a0MB more space; each program needs extra space and more memory than a web app. Programs only see the files you give them when opening or saving, and can’t reach the internet until you allow it. Still, they aren’t quite as safe as web apps.",
    "bereich.updates": "Updates",
    "updates.text": "New versions arrive on their own and take effect at the next restart",
    "updates.version": "Version", "updates.version_vorschau": "{v} · Preview channel",
    "updates.pruefung": "Last check", "updates.pruefen": "Check now", "updates.prueft": "Checking for updates …",
    "updates.nie": "Not checked yet", "updates.e.aktuell": "No new version", "updates.e.wartet": "Version {v} is ready",
    "updates.e.verschoben": "Version {v} found – downloads on mains power or above 30\u00a0% battery",
    "updates.e.fehler": "Error",
    "updates.neustart_noetig": "Waiting for a restart", "updates.neustart": "Restart now",
    "updates.wird_aktiv": "Version {v} runs afterwards", "updates.zurueck_zu": "Version {v} runs again afterwards",
    "updates.st_neustart": "Restart", "updates.neustart_empfohlen": "Restart recommended",
    "updates.n.system": "A system update takes effect after a restart",
    "updates.n.paket": "1 system package updated since start",
    "updates.n.pakete": "{n} system packages updated since start",
    "updates.n.sicherheit1": "1 of them a security update", "updates.n.sicherheit": "{n} of them security updates",
    "updates.n.seit": "A security update has been waiting for {n} days", "updates.n.seit1": "A security update has been waiting for a day",
    "updates.n.seit0": "A security update has been waiting since today",
    "updates.n.seit_m": "Security updates have been waiting for {n} days", "updates.n.seit1_m": "Security updates have been waiting for a day",
    "updates.n.seit0_m": "Security updates have been waiting since today",
    "updates.debian": "System packages",
    "updates.kanal": "Channel", "updates.kanal_text": "Preview gets new versions earlier (dev profile only)",
    "updates.k.stabil": "Stable", "updates.k.vorschau": "Preview",
    "updates.vorherige": "Previous version", "updates.vorherige_text": "{v} – going back takes effect at the next restart",
    "updates.zurueck": "Go back", "updates.zurueck_auf": "Go back to {v}", "updates.wirklich_zurueck": "Really go back?",
    "updates.verlauf": "History", "updates.verlauf_leer": "No entries yet",
    "updates.v.wechsel": "Switched to version {v}", "updates.v.von": "previously {v}",
    "updates.v.zurueck": "Back to version {v}", "updates.v.verworfen": "Discarded waiting version {v}",
    "updates.v.ruecksprung": "Back to version {v}", "updates.v.startete_nicht": "Version {v} did not start properly",
    "updates.v.unmoeglich": "Version {v} did not start properly, there is no previous version",
    "updates.v.geladen": "Version {v} downloaded", "updates.v.abgelehnt": "Version {v} rejected",
    "updates.v.fehler": "Check failed", "updates.v.fehler_mal": "Check failed {n} times",
    "updates.v.app": "{t} updated to {v}", "updates.v.app_auto": "{t} updated automatically to {v}",
    "updates.apps": "App updates", "updates.apps_keine": "All apps are up to date", "updates.apps_nie": "Not checked yet",
    "updates.apps_eins": "1 update ready", "updates.apps_n": "{n} updates ready",
    "updates.apps_nur_rechte": "Waiting for your confirmation",
    "updates.apps_alle": "Install all", "updates.apps_laeuft": "Installing …",
    "updates.apps_rechte": "New permissions", "updates.apps_store": "App Store",
    "updates.apps_rechte_eins": "1 app wants new permissions – please confirm in the App Store",
    "updates.apps_rechte_n": "{n} apps want new permissions – please confirm in the App Store",
    "updates.apps_auto": "Install automatically",
    "updates.apps_auto_text": "Never with new permissions, never on battery below 30\u00a0%, and never while the app is open",
    "dienst.fehlt": "{meldung} – sound, brightness, Wi-Fi, Bluetooth, time and power are unavailable right now.",
    "dienst.nicht_erreichbar": "Settings service unreachable", "verbindung": "Connection: {fehler}",
    // Namen aus dem Daemon (Farben, Tastaturen) – auf Deutsch geliefert
    "farbe.Schwarz": "Black", "farbe.Weiß": "White", "farbe.Graphit": "Graphite", "farbe.Grau": "Grey",
    "farbe.Schiefer": "Slate", "farbe.Nebel": "Mist", "farbe.Sand": "Sand", "farbe.Salbei": "Sage",
    "farbe.Himmel": "Sky", "farbe.Flieder": "Lilac", "farbe.Blau": "Blue", "farbe.Lila": "Purple",
    "farbe.Rosa": "Pink", "farbe.Rot": "Red", "farbe.Orange": "Orange", "farbe.Grün": "Green",
    "tastatur.de": "German", "tastatur.ch": "German (Switzerland)", "tastatur.at": "German (Austria)",
    "tastatur.us": "English (US)", "tastatur.gb": "English (UK)", "tastatur.fr": "French", "tastatur.es": "Spanish",
    "tastatur.it": "Italian", "tastatur.nl": "Dutch", "tastatur.pl": "Polish", "tastatur.tr": "Turkish",
  });
  window.Texte.anwenden(document);

  // Seitenleiste nur mit Symbolen (schmal, wie in einstellungen.css): Der Name steht dann im title (Tooltip) und im
  // aria-label (Vorleser), denn der versteckte Text zählt nicht als Name des Knopfs. Breit steht er daneben.
  const nurSymbole = window.matchMedia("(max-width: 760px)");
  function bereichsNamen() {
    document.querySelectorAll("#bereiche button").forEach((b) => {
      const n = b.querySelector(".n").textContent;
      if (nurSymbole.matches) { b.title = n; b.setAttribute("aria-label", n); }
      else { b.removeAttribute("title"); b.removeAttribute("aria-label"); }
    });
  }
  nurSymbole.addEventListener("change", bereichsNamen);
  bereichsNamen();

  // Übersetzung mit Rückfall auf den gelieferten Namen (Farben, Tastaturen kommen auf Deutsch vom Daemon)
  function name(schluessel, sonst) {
    const t = T(schluessel);
    return t === schluessel ? sonst : t;
  }

  // Suchwörter je Bereich (beide Sprachen), zusätzlich zum Titel
  const STICHWORTE = {
    netz: "wlan wifi wi-fi lan ethernet kabel cable internet netz network verbindung connection",
    bluetooth: "bluetooth kopfhörer headphones maus mouse lautsprecher speaker tastatur keyboard koppeln pair",
    ton: "ton lautstärke stumm sound volume mute audio",
    darstellung: "hintergrund farbe akzent fokus rahmen abstand helligkeit größe groesse skalierung zoom schrift " +
      "background colour color accent focus gap brightness size scale scaling text",
    leiste: "leiste dock uhr datum symbole elemente akku position oben unten links rechts senkrecht rand bar clock date " +
      "icons items battery top bottom left right vertical edge",
    sperre: "sperren sperrbildschirm hintergrundbild bild automatisch lock wallpaper image automatic",
    konto: "konto passwort ändern entfernen account password change remove abmelden anmeldungen cookies logout sign out",
    energie: "energie akku batterie neustart ausschalten bildschirm dunkel dimmen profil sparen stromsparen leistung " +
      "power battery restart shut down screen off dim mode saver saving performance",
    sprache: "sprache tastatur zeitzone uhrzeit zeit region einrichtung assistent language keyboard timezone time setup wizard",
    suche: "suche suchmaschine search engine duckduckgo google browser cache zwischenspeicher leeren clear",
    dateien: "dateien öffnen mit standard app programm typ bilder pdf text audio video dokumente archive ansicht " +
      "files open with default program type images documents archives viewer",
    programme: "desktop programme programm sandbox flatpak flathub gimp inkscape libreoffice programs program apps",
    updates: "updates update aktualisierung aktualisieren version neustart kanal vorschau verlauf zurück " +
      "upgrade restart channel preview history rollback",
    info: "info system gerät speicher kernel version about device memory storage",
  };
  const BEREICHE = Object.keys(STICHWORTE);

  let zustand = null;
  let aktiv = null;
  let wlanWahl = null;      // gewähltes Netz {ssid, sicherheit}
  // „bereit“ (Vorschlag 10) erst, wenn die Werte gezeichnet sind UND ein Bereich zu sehen ist: Beide kommen mit eigenen
  // Abfragen (laden, bereichSchleife), in keiner festen Reihenfolge. Ohne Bereich zeigte das erste Bild nur die Liste.
  let werteGezeichnet = false;
  function bereitWennFertig() {
    if (werteGezeichnet && aktiv) window.Bereit.melden();
  }
  const ziehend = { ton: false, hell: false };

  function el(tag, props, kinder) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinder || []).forEach((k) => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k));
    return e;
  }
  async function api(method, pfad, body) {
    const h = { "X-OneHumanity-Token": token };
    if (body !== undefined) h["Content-Type"] = "application/json";
    const r = await fetch(pfad, { method, headers: h, cache: "no-store",
      body: body === undefined ? undefined : JSON.stringify(body) });
    const d = await r.json();
    if (!r.ok) throw new Error((d.error && d.error.message) || "HTTP " + r.status);
    return d;
  }
  const befehl = (n, args) => api("POST", "/api/befehle/" + n, args || {});

  let meldTimer = 0;
  function melden(text) {
    const m = $("meldung");
    m.textContent = text;
    m.classList.add("sichtbar");
    clearTimeout(meldTimer);
    meldTimer = setTimeout(() => m.classList.remove("sichtbar"), 3200);
  }
  // Meldung nur, wenn sie etwas sagt, das die Seite nicht zeigt (Passwort geändert, Speicher erst beim Schließen
  // geleert) und bei Fehlern. Seit 3zh keine Bestätigung mehr für eine Wahl, die man gerade selbst getroffen hat und
  // sieht („Stromsparen: An“); sie widersprach der Regel „keine Erfolgsmeldungen“.
  async function tun(f, ok) {
    try {
      const r = await f();
      const text = typeof ok === "function" ? ok(r) : ok;
      if (text) melden(text);
      await laden();
      return r;
    } catch (e) {
      melden(e.message);
      return null;
    }
  }

  // --- Navigation ------------------------------------------------------------------
  function zeigeBereich(n, fokus) {
    if (BEREICHE.indexOf(n) < 0) n = BEREICHE[0];
    aktiv = n;
    document.querySelectorAll(".bereich").forEach((s) => { s.hidden = s.dataset.bereich !== n; });
    document.querySelectorAll("#bereiche button").forEach((b) => {
      if (b.dataset.bereich === n) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
    $("inhalt").scrollTop = 0;
    if (n === "sperre") bilderLaden(true);
    if (n === "updates") updatesLaden();
    if (n === "programme") programmeLaden();
    if (fokus) {
      const h = $("b-" + n).querySelector("h1");
      if (h) { h.tabIndex = -1; h.focus(); }
    }
    bereitWennFertig();
  }
  document.querySelectorAll("#bereiche button").forEach((b) => {
    b.addEventListener("click", () => zeigeBereich(b.dataset.bereich));
  });

  // Filter: Titel und Stichworte; Enter öffnet den ersten Treffer
  function filtern() {
    const q = $("filter").value.trim().toLowerCase();
    let treffer = [];
    document.querySelectorAll("#bereiche li").forEach((li) => {
      const b = li.querySelector("button");
      const text = (T("bereich." + b.dataset.bereich) + " " + STICHWORTE[b.dataset.bereich]).toLowerCase();
      const ja = !q || q.split(/\s+/).every((w) => text.indexOf(w) >= 0);
      li.classList.toggle("versteckt", !ja);
      if (ja) treffer.push(b.dataset.bereich);
    });
    $("kein-treffer").hidden = treffer.length > 0;
    if (q && treffer.length && treffer.indexOf(aktiv) < 0) zeigeBereich(treffer[0]);
    return treffer;
  }
  $("filter").addEventListener("input", filtern);
  $("filter").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      const t = filtern();
      if (t.length) zeigeBereich(t[0], true);
    } else if (e.key === "Escape") {
      $("filter").value = "";
      filtern();
    }
  });

  // Sprung aus der Leiste (Klick auf ein Symbol): Long-Poll. Antwort {nr, bereich}; nach 25 s ohne neuen Sprung
  // kommt dieselbe nr zurück – dann nichts tun (sonst spränge die Seite in den alten Bereich zurück).
  async function bereichSchleife() {
    let seit = -1;
    for (;;) {
      try {
        const r = await api("GET", "/api/einstellungen/bereich?seit=" + seit);
        if (seit < 0 || r.nr > seit) {
          if (r.bereich) zeigeBereich(r.bereich);
          else if (seit < 0) zeigeBereich(aktiv || BEREICHE[0]);
        }
        seit = r.nr;
      } catch (e) {
        if (!aktiv) zeigeBereich(BEREICHE[0]);
        await new Promise((ok) => setTimeout(ok, 2000));
      }
    }
  }

  // --- Bausteine -----------------------------------------------------------------------
  // Liste von Knöpfen (Farben, Segmente) nur neu bauen, wenn sich die Auswahlmöglichkeiten ändern
  let gebaut = {};
  function knopfgruppe(id, eintraege, aktivWert, bauen, klick) {
    const box = $(id), key = JSON.stringify([eintraege, window.Texte.sprache()]);
    if (gebaut[id] !== key) {
      gebaut[id] = key;
      box.replaceChildren();
      eintraege.forEach((e) => {
        const b = bauen(e);
        b.type = "button";
        b.setAttribute("role", "radio");
        b.dataset.wert = String(e.wert);
        b.addEventListener("click", () => klick(e));
        box.appendChild(b);
      });
    }
    box.querySelectorAll("button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.wert === String(aktivWert))));
  }
  function farbknopf(e) {
    const b = el("button", { title: e.titel });
    b.setAttribute("aria-label", e.titel);
    b.style.background = e.wert;      // CSSOM, kein Inline-Style im HTML (CSP)
    return b;
  }
  const textknopf = (e) => el("button", {}, [e.titel]);
  function auswahl(id, eintraege, aktivWert) {
    const s = $(id), key = JSON.stringify([eintraege, window.Texte.sprache()]);
    if (gebaut[id] !== key) {
      gebaut[id] = key;
      s.replaceChildren(...eintraege.map((e) => el("option", { value: e.wert }, [e.titel])));
    }
    if (document.activeElement !== s) s.value = aktivWert;
  }
  function schalter(id, an, verfuegbar) {
    $(id).setAttribute("aria-checked", String(!!an));
    $(id).disabled = verfuegbar === false;
  }
  function verfuegbar(gruppe, g) {
    const an = !!(g && g.verfuegbar);
    $(gruppe).classList.toggle("aus", !an);
    return an;
  }

  // --- Netzwerk --------------------------------------------------------------------
  function renderNetz(z) {
    const n = (z.geraete_status || {}).netz || {};
    const verbunden = !!n.verbunden;
    $("netz-status").textContent = n.art === "lan" ? (verbunden ? T("netz.lan") : T("netz.lan_ohne"))
      : n.art === "wlan" ? T("netz.wlan_an") : T("netz.keins");
    $("netz-punkt").classList.toggle("an", verbunden);
    $("st-netz").textContent = verbunden ? T(n.art === "wlan" ? "st.wlan" : "st.lan") : T("st.offline");
    const w = (z.geraete || {}).wlan || {};
    const da = verfuegbar("g-wlan", w);
    $("wlan-info").textContent = !da ? T("netz.kein_wlan")
      : w.verbunden ? T("netz.verbunden_mit", { ssid: w.verbunden }) : T("netz.nicht_verbunden");
    $("wlan-trennen").hidden = !(da && w.verbunden);
    $("wlan-suchen").disabled = !da;
    $("wlan-suchen").hidden = !da;          // ohne WLAN im Gerät kein grauer Knopf, der nichts tut (PLAN.md 3zf)
  }

  $("wlan-suchen").addEventListener("click", async () => {
    const b = $("wlan-suchen");
    b.disabled = true;
    b.textContent = T("netz.sucht");
    try {
      const r = await api("GET", "/api/einstellungen/wlan");
      const ul = $("wlan-netze");
      ul.replaceChildren();
      r.netze.forEach((n) => {
        const balken = el("span", { className: "balken" }, [1, 2, 3, 4].map((i) => el("i", { className: i <= n.staerke ? "an" : "" })));
        const li = el("li", { className: "klickbar", tabIndex: 0 }, [el("span", { className: "n" }, [n.ssid]),
          el("span", { className: "s" }, [n.sicherheit === "open" ? T("netz.offen") : T("netz.geschuetzt")]), balken]);
        const waehlen = () => {
          wlanWahl = n;
          ul.querySelectorAll("li").forEach((x) => x.setAttribute("aria-selected", String(x === li)));
          $("wlan-form").hidden = false;
          $("wlan-pw").hidden = n.sicherheit === "open";
          if (n.sicherheit !== "open") $("wlan-pw").focus();
        };
        li.addEventListener("click", waehlen);
        li.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); waehlen(); } });
        ul.appendChild(li);
      });
      if (!r.netze.length) melden(T("netz.keine_netze"));
    } catch (e) {
      melden(e.message);
    } finally {
      b.disabled = false;
      b.textContent = T("netz.suchen");
    }
  });
  $("wlan-form").addEventListener("submit", (e) => {
    e.preventDefault();
    if (!wlanWahl) return;
    const args = { ssid: wlanWahl.ssid };
    if (wlanWahl.sicherheit !== "open") args.passwort = $("wlan-pw").value;
    $("wlan-pw").value = "";     // Passwort nicht im Feld stehen lassen
    tun(() => befehl("wlan.verbinden", args));                 // die Zeile darüber zeigt „Verbunden mit …“
  });
  $("wlan-trennen").addEventListener("click", () => tun(() => befehl("wlan.trennen")));

  // --- Bluetooth (auf echter Hardware ungetestet) ------------------------------------
  // Gefährliches mit zwei Klicks: erst Rückfrage (rot), nach 4 s wieder zurück. Texte erst beim Klick holen
  // (Sprache kann wechseln); feste Knöpfe haben data-t, dynamische behalten ihren Text.
  function zweiSchritte(b, frageSchluessel, aktion) {
    let scharf = 0;
    const text = b.textContent;
    const zurueck = () => {
      scharf = 0;
      b.textContent = b.beschriftung ? b.beschriftung() : b.dataset.t ? T(b.dataset.t) : text;
      b.classList.remove("bestaetigen");
    };
    b.addEventListener("click", () => {
      if (scharf) {
        clearTimeout(scharf);
        zurueck();
        aktion();
        return;
      }
      b.textContent = T(frageSchluessel);
      b.classList.add("bestaetigen");
      scharf = setTimeout(zurueck, 4000);
    });
  }
  function renderBluetooth(z) {
    const b = (z.geraete || {}).bluetooth || {};
    const da = !!b.verfuegbar;
    schalter("bt-schalter", da && b.an, da);
    $("bt-info").textContent = !da ? T("bt.kein_adapter") : b.an ? T("bt.an") : T("bt.aus");
    $("st-bluetooth").textContent = !da ? "" : b.an ? T("st.an") : T("st.aus");
    $("bt-mehr").hidden = !da || !b.an;
    const liste = b.geraete || [];
    const key = JSON.stringify([liste, window.Texte.sprache()]);
    if (gebaut.bt === key) return;
    gebaut.bt = key;
    const ul = $("bt-geraete");
    ul.replaceChildren();
    liste.forEach((d) => {
      const verbinden = el("button", { type: "button", className: "klein" }, [d.verbunden ? T("bt.trennen") : T("bt.verbinden")]);
      verbinden.addEventListener("click", () => tun(() => befehl(d.verbunden ? "bluetooth.trennen" : "bluetooth.verbinden",
        { adresse: d.adresse })));
      const weg = el("button", { type: "button", className: "klein leer" }, [T("bt.entfernen")]);
      zweiSchritte(weg, "bt.wirklich", () => tun(() => befehl("bluetooth.entfernen", { adresse: d.adresse })));
      ul.appendChild(el("li", {}, [el("span", { className: "n", title: d.adresse }, [d.name || T("bt.unbenannt")]),
        el("span", { className: "s" }, [d.verbunden ? T("bt.verbunden") : T("bt.getrennt")]), verbinden, weg]));
    });
    $("bt-keine").hidden = liste.length > 0;
  }
  $("bt-schalter").addEventListener("click", () => {
    const an = $("bt-schalter").getAttribute("aria-checked") === "true";
    tun(() => befehl("bluetooth.schalten", { an: an ? "aus" : "an" }));
  });
  $("bt-suchen").addEventListener("click", async () => {
    const b = $("bt-suchen");
    b.disabled = true;
    b.textContent = T("bt.sucht");
    try {
      const r = (await befehl("bluetooth.suchen")).ergebnis || {};
      const ul = $("bt-gefunden");
      ul.replaceChildren();
      (r.gefunden || []).forEach((d) => {
        const k = el("button", { type: "button", className: "klein haupt" }, [T("bt.verbinden")]);
        k.addEventListener("click", () => {
          k.disabled = true;
          tun(() => befehl("bluetooth.verbinden", { adresse: d.adresse }))
            .then(() => { ul.replaceChildren(); $("bt-gefunden-leer").hidden = false; });
        });
        ul.appendChild(el("li", {}, [el("span", { className: "n", title: d.adresse }, [d.name || T("bt.unbenannt")]), k]));
      });
      $("bt-gefunden-leer").hidden = (r.gefunden || []).length > 0;
      if (!(r.gefunden || []).length) melden(T("bt.nichts"));
    } catch (e) {
      melden(e.message);
    } finally {
      b.disabled = false;
      b.textContent = T("bt.suchen");
    }
  });

  // --- Ton ------------------------------------------------------------------------------
  function renderTon(z) {
    const t = (z.geraete || {}).ton || {};
    const da = verfuegbar("g-ton", t);
    $("ton-info").textContent = !da ? T("ton.keine_karte") : t.stumm ? T("ton.stumm") : t.lautstaerke + " %";
    schalter("ton-stumm", da && !t.stumm, da);
    $("ton-regler").disabled = !da;
    if (da && !ziehend.ton) $("ton-regler").value = t.lautstaerke;
    $("st-ton").textContent = !da ? "" : t.stumm ? T("ton.stumm") : t.lautstaerke + " %";
  }
  // Regler: während des Ziehens nur gedrosselt senden, am Ende sicher
  function regler(id, art, befehlName) {
    const r = $(id);
    let timer = 0;
    const senden = () => tun(() => befehl(befehlName, { prozent: Number(r.value) }));
    r.addEventListener("input", () => {
      ziehend[art] = true;
      clearTimeout(timer);
      timer = setTimeout(senden, 120);
    });
    r.addEventListener("change", () => {
      clearTimeout(timer);
      ziehend[art] = false;
      senden();
    });
  }
  regler("ton-regler", "ton", "ton.setzen");
  regler("hell-regler", "hell", "helligkeit.setzen");
  $("ton-stumm").addEventListener("click", () => {
    const an = $("ton-stumm").getAttribute("aria-checked") === "true";
    tun(() => befehl("ton.stumm", { stumm: an ? "an" : "aus" }));
  });

  // --- Darstellung ---------------------------------------------------------------------
  const FARBE = /^#[0-9a-fA-F]{6}$/;
  const setzeDarstellung = (args) => tun(() => befehl("darstellung.setzen", args));
  function renderDarstellung(z) {
    const d = z.darstellung;
    const h = (z.geraete || {}).helligkeit || {};
    const hellDa = !!h.verfuegbar;
    $("g-hell").hidden = !hellDa;                 // ohne regelbare Beleuchtung (VM, Desktop) gar nicht zeigen
    if (hellDa) {
      $("hell-info").textContent = h.prozent + " %";
      if (!ziehend.hell) $("hell-regler").value = h.prozent;
    }
    const farben = (liste) => liste.map((x) => ({ wert: x.name, titel: name("farbe." + x.titel, x.titel) }));
    knopfgruppe("hintergruende", farben(d.hintergruende), d.hintergrund, farbknopf,
      (e) => setzeDarstellung({ hintergrund: e.wert }));
    knopfgruppe("akzente", farben(d.akzente), d.akzent, farbknopf,
      (e) => setzeDarstellung({ akzent: e.wert }));
    knopfgruppe("abstaende", d.abstaende.map((a) => ({ wert: a, titel: a ? a + " px" : T("darst.ohne") })), d.abstand,
      textknopf, (e) => setzeDarstellung({ abstand: e.wert }));
    renderGroesse(z.anzeige || {});
    if (document.activeElement !== $("hex")) $("hex").value = d.hintergrund;
    $("hex-vorschau").style.background = d.hintergrund;
    // Vorschau: Hintergrund, Fokusrahmen, Leiste, Abstand (halb so groß wie echt)
    const v = $("vorschau");
    v.style.background = d.hintergrund;
    v.style.setProperty("--vorschau-akzent", d.akzent);
    v.style.setProperty("--vorschau-leiste", (z.leiste || {}).farbe || "#000000");
    v.style.setProperty("--abstand", Math.max(0, d.abstand / 2) + "px");
    const r = randWirksam(z.leiste);                    // PLAN.md 3y, 3zd
    ["oben", "links", "rechts"].forEach((k) => v.classList.toggle(k, r === k));
  }
  // Größe der Anzeige (Skalierung): Die Automatik nennt ihren Wert, wenn es nur einen Bildschirm gibt. Eine Änderung
  // gilt sofort; wechselt sie zwischen 100 % und mehr, lädt der Daemon alle Fenster neu, diese Seite kommt bei
  // „Darstellung“ wieder. Hat ein angesteckter Bildschirm die Stufe der anderen übernommen, steht darunter, was
  // „Jetzt anwenden“ ändert (keine Erfolgsmeldung).
  function renderGroesse(an) {
    const ausg = an.ausgaben || [];
    $("g-groesse").hidden = !an.groessen;
    if (!an.groessen) return;
    knopfgruppe("groessen", an.groessen.map((g) => ({ wert: g, titel: g !== "auto" ? g + " %"
      : ausg.length === 1 ? T("darst.auto_wert", { p: ausg[0].auto }) : T("darst.auto") })),
    an.groesse, textknopf, (e) => tun(() => befehl("darstellung.groesse", { groesse: String(e.wert) })));
    const wechsel = ausg.filter((a) => a.soll !== a.aktuell);
    $("groesse-z-neustart").hidden = !an.neustart;
    $("groesse-neustart-text").textContent = ausg.length === 1
      ? wechsel.map((a) => T("darst.groesse_wechsel", { jetzt: a.aktuell, dann: a.soll })).join("")
      : wechsel.map((a) => T("darst.groesse_wechsel_von", { name: a.name, jetzt: a.aktuell, dann: a.soll })).join(" · ");
  }
  $("groesse-neustart").addEventListener("click", () => {
    const an = (zustand || {}).anzeige;
    if (an) tun(() => befehl("darstellung.groesse", { groesse: String(an.groesse) }));
  });
  // Eigene Farbe (Hintergrund, Leiste): Enter übernimmt, ungültige Eingabe wird rot markiert
  function hexFeld(prefix, aktuell, setzen) {
    const form = $(prefix + "-form"), feld = $(prefix), vorschau = $(prefix + "-vorschau");
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      let v = feld.value.trim();
      if (/^[0-9a-fA-F]{6}$/.test(v)) v = "#" + v;
      const ok = FARBE.test(v);
      form.classList.toggle("falsch", !ok);
      if (ok) setzen(v.toLowerCase());
    });
    feld.addEventListener("input", () => {
      const v = feld.value.trim();
      form.classList.remove("falsch");
      if (FARBE.test(v)) vorschau.style.background = v;
    });
    feld.addEventListener("blur", () => { if (zustand) feld.value = aktuell(); });
  }
  hexFeld("hex", () => zustand.darstellung.hintergrund, (v) => setzeDarstellung({ hintergrund: v }));

  // --- Leiste ----------------------------------------------------------------------------
  const ORT_RANG = { links: 0, mitte: 1, rechts: 2, aus: 3 };
  // Rand, an dem die Leiste liegt: die Einstellung, wenn ihr cog ihn kann (raender: nur die möglichen), sonst unten
  function randWirksam(l) {
    return l && (l.raender || []).some((x) => x.name === l.rand) ? l.rand : "unten";
  }
  // Links oder rechts (PLAN.md 3zd) stehen die Orte untereinander: „links“ ist oben, „rechts“ unten
  function senkrecht(l) {
    const r = randWirksam(l);
    return r === "links" || r === "rechts";
  }
  let fokusNach = null;        // nach dem Neuaufbau der Elementliste: {name, knopf}
  const setzeLeiste = (args) => tun(() => befehl("leiste.setzen", args));
  const SCHALTER_LEISTE = ["ausblenden", "datum", "sekunden", "prozent", "animationen"];

  // Anzeige: nach Ort (links, mitte, rechts, aus), innerhalb des Ortes in Listenreihenfolge
  function geordnet(liste) {
    return liste.map((e, i) => ({ e: e, i: i }))
      .sort((a, b) => ORT_RANG[a.e.ort] - ORT_RANG[b.e.ort] || a.i - b.i).map((x) => x.e);
  }
  // Mit dem vorigen/nächsten Element am selben Ort tauschen
  function tausche(liste, n, schritt) {
    const neu = liste.map((x) => ({ name: x.name, ort: x.ort }));
    const i = neu.findIndex((x) => x.name === n);
    let j = i + schritt;
    while (j >= 0 && j < neu.length && neu[j].ort !== neu[i].ort) j += schritt;
    if (i < 0 || j < 0 || j >= neu.length) return null;
    const t = neu[i];
    neu[i] = neu[j];
    neu[j] = t;
    return neu;
  }
  function sendeElemente(liste, fokus) {
    if (!liste) return;
    fokusNach = fokus;
    setzeLeiste({ elemente: liste.map((e) => e.name + ":" + e.ort).join(",") });
  }
  function renderElemente(l) {
    const titel = (n) => name("leiste.el." + n, n);
    const reihe = geordnet(l.elemente);
    const senk = senkrecht(l);
    const ortName = (ort) => T("ort." + (!senk ? ort : ort === "links" ? "oben" : ort === "rechts" ? "unten" : ort));
    const key = JSON.stringify([reihe, window.Texte.sprache(), senk]);
    const ul = $("leiste-elemente");
    if (gebaut.elemente !== key) {
      gebaut.elemente = key;
      ul.replaceChildren();
      reihe.forEach((e) => {
        const amOrt = reihe.filter((x) => x.ort === e.ort);
        const pos = amOrt.indexOf(e);
        const seg = el("div", { className: "segmente klein" });
        seg.setAttribute("role", "radiogroup");
        seg.setAttribute("aria-label", T("leiste.ort", { name: titel(e.name) }));
        l.orte.forEach((ort) => {
          const b = el("button", { type: "button" }, [ortName(ort)]);
          b.setAttribute("role", "radio");
          b.setAttribute("aria-checked", String(ort === e.ort));
          b.dataset.ort = ort;
          // Neuer Ort: ans Ende dieses Ortes
          b.addEventListener("click", () => {
            if (ort !== e.ort) {
              sendeElemente(l.elemente.filter((x) => x.name !== e.name).concat([{ name: e.name, ort: ort }]),
                { name: e.name, knopf: '[data-ort="' + ort + '"]' });
            }
          });
          seg.appendChild(b);
        });
        const pfeil = (zeichen, richtung, schritt, aus) => {
          const b = el("button", { type: "button", className: "pfeil" + (senk ? " senkrecht" : "") }, [zeichen]);
          const text = richtung === "links" ? (senk ? "leiste.hoch_hin" : "leiste.links_hin")
            : (senk ? "leiste.runter_hin" : "leiste.rechts_hin");
          b.setAttribute("aria-label", T(text, { name: titel(e.name) }));
          b.title = b.getAttribute("aria-label");
          b.dataset.knopf = richtung;
          b.disabled = aus;
          b.addEventListener("click", () => sendeElemente(tausche(l.elemente, e.name, schritt),
            { name: e.name, knopf: '[data-knopf="' + richtung + '"]' }));
          return b;
        };
        // Ort und Pfeile bleiben zusammen (brechen in schmalen Kacheln gemeinsam in die nächste Zeile um)
        const steuerung = el("div", { className: "steuerung" }, [seg,
          pfeil("‹", "links", -1, e.ort === "aus" || pos <= 0),
          pfeil("›", "rechts", 1, e.ort === "aus" || pos >= amOrt.length - 1)]);
        const li = el("li", { className: e.ort === "aus" ? "versteckt" : "" },
          [el("span", { className: "n" }, [titel(e.name)]), steuerung]);
        li.dataset.name = e.name;
        ul.appendChild(li);
      });
    }
    // Tastaturfokus zurück auf den bedienten Knopf (die Liste wurde neu gebaut)
    if (fokusNach) {
      const li = Array.from(ul.children).find((x) => x.dataset.name === fokusNach.name);
      let b = li && li.querySelector(fokusNach.knopf);
      if (b && b.disabled) b = li.querySelector(".pfeil:not(:disabled)") || li.querySelector('[aria-checked="true"]');
      if (b) b.focus();
      fokusNach = null;
    }
  }
  function renderLeiste(z) {
    const l = z.leiste;
    if (!l) return;
    knopfgruppe("leiste-farben", l.farben.map((x) => ({ wert: x.name, titel: name("farbe." + x.titel, x.titel) })),
      l.farbe, farbknopf, (e) => setzeLeiste({ farbe: e.wert }));
    const formName = (x) => name("form." + x.name + (x.name === "breit" && senkrecht(l) ? "_senkrecht" : ""), x.titel);
    knopfgruppe("leiste-formen", l.formen.map((x) => ({ wert: x.name, titel: formName(x) })), l.form,
      textknopf, (e) => setzeLeiste({ form: e.wert }));
    // Position (PLAN.md 3y, 3zd): oben braucht als Ebene unser cog ab Patch 0020, links und rechts ab Patch 0021 (es
    // stehen nur die möglichen Ränder da; mit nur einem gibt es die Wahl nicht)
    $("leiste-rand-zeile").hidden = !l.rand_moeglich || !l.raender;
    if (l.raender) {
      knopfgruppe("leiste-raender", l.raender.map((x) => ({ wert: x.name, titel: name("rand." + x.name, x.titel) })),
        l.rand, textknopf, (e) => setzeLeiste({ rand: e.wert }));
    }
    SCHALTER_LEISTE.forEach((k) => schalter("leiste-" + k, l[k]));
    // Ausblenden braucht unser cog ab Patch 0009 (sonst gibt es den Schalter nicht)
    $("leiste-ausblenden-zeile").hidden = !l.ausblenden_moeglich;
    if (document.activeElement !== $("leiste-hex")) $("leiste-hex").value = l.farbe;
    $("leiste-hex-vorschau").style.background = l.farbe;
    // Senkrecht (PLAN.md 3zd): das Datum steht unter der Uhr, die Pfeile der Elemente zeigen hoch und runter. Über
    // data-t, damit ein Sprachwechsel (Texte.anwenden) den passenden Text behält.
    const s = senkrecht(l) ? "_senkrecht" : "";
    textSetzen($("leiste-datum-text"), "t", "leiste.datum" + s);
    textSetzen($("leiste-datum"), "tLabel", "leiste.datum" + s);
    textSetzen($("leiste-elemente-hilfe"), "t", "leiste.elemente_text" + s);
    renderElemente(l);
  }
  function textSetzen(e, art, k) {
    if (e.dataset[art] === k) return;
    e.dataset[art] = k;
    if (art === "t") e.textContent = T(k);
    else e.setAttribute("aria-label", T(k));
  }
  hexFeld("leiste-hex", () => zustand.leiste.farbe, (v) => setzeLeiste({ farbe: v }));
  SCHALTER_LEISTE.forEach((k) => {
    $("leiste-" + k).addEventListener("click", () => {
      const an = $("leiste-" + k).getAttribute("aria-checked") === "true";
      setzeLeiste({ [k]: an ? "aus" : "an" });
    });
  });
  $("leiste-zurueck").addEventListener("click", () => tun(() => befehl("leiste.zuruecksetzen")));

  // --- Sperrbildschirm --------------------------------------------------------------------
  let sperreBildNr = -1, sperreBildUrl = null, bilderZeit = 0;
  function musterknopf(e) {
    const m = el("span", { className: "muster" + (e.wert === "bild" ? "" : " hg-" + e.wert) });
    if (e.wert === "bild") {
      m.id = "sperre-muster-bild";
      if (sperreBildUrl) m.style.backgroundImage = 'url("' + sperreBildUrl + '")';     // CSSOM (CSP)
    }
    const b = el("button", { title: e.titel }, [m, el("span", {}, [e.titel])]);
    b.setAttribute("aria-label", e.titel);
    return b;
  }
  // Vorschau des eigenen Bildes (blob:, vom eigenen fetch)
  async function eigenesBildLaden(nr) {
    sperreBildNr = nr;
    try {
      const r = await fetch("/api/sperre/bild", { headers: { "X-OneHumanity-Token": token }, cache: "no-store" });
      if (!r.ok) throw new Error("HTTP " + r.status);
      const url = URL.createObjectURL(await r.blob());
      if (sperreBildUrl) URL.revokeObjectURL(sperreBildUrl);
      sperreBildUrl = url;
      const m = $("sperre-muster-bild");
      if (m) m.style.backgroundImage = 'url("' + url + '")';
    } catch (e) {
      sperreBildNr = -1;              // beim nächsten Laden noch einmal
    }
  }
  // Bilder in ~/Dateien (nur sichtbar im Bereich; höchstens alle 15 s)
  async function bilderLaden(sofort) {
    if (!sofort && (aktiv !== "sperre" || Date.now() - bilderZeit < 15000)) return;
    bilderZeit = Date.now();
    try {
      const r = await api("GET", "/api/einstellungen/bilder");
      const liste = r.bilder.map((b) => ({ wert: b.ordner + "/" + b.name, titel: b.ordner + " / " + b.name }));
      const leer = !liste.length;
      if (leer) liste.push({ wert: "", titel: T("sperre.keine_bilder") });
      const jetzt = $("sperre-bilder").value;
      auswahl("sperre-bilder", liste, liste.some((x) => x.wert === jetzt) ? jetzt : liste[0].wert);
      $("sperre-bilder").disabled = leer;
      $("sperre-bild-nehmen").disabled = leer;
    } catch (e) { /* nächster Versuch beim nächsten Laden */ }
  }
  function renderSperre(z) {
    const s = z.sperre;
    if (!s) return;
    $("st-sperre").textContent = s.auto ? T("sperre.min", { n: s.auto }) : "";
    $("st-konto").textContent = s.passwort ? "" : T("st.kein_passwort");   // „Konto: Aus“ verstand niemand (3zf)
    $("sperre-fehler").hidden = !s.fehler;
    $("sperre-fehler").textContent = s.fehler || "";
    $("konto-fehler").hidden = !s.konto_fehler;
    $("konto-fehler").textContent = s.konto_fehler || "";
    knopfgruppe("sperre-auto", s.auto_werte.map((m) => ({ wert: m, titel: m ? T("sperre.min", { n: m }) : T("sperre.nie") })),
      s.auto, textknopf, (e) => tun(() => befehl("sperre.automatisch", { minuten: e.wert })));
    $("pw-punkt").classList.toggle("an", s.passwort);
    $("pw-status").textContent = T(s.passwort ? "sperre.pw_an" : "sperre.pw_aus");
    // H3: Das Passwort schützt auch den Speicher für Anmeldungen; ohne Passwort gibt es keinen (nur Profil dev).
    const sp = s.speicher;
    const zusatz = !sp || !sp.verfuegbar ? "" : s.passwort ? (sp.da ? "konto.speicher_an" : "") : "konto.speicher_aus";
    $("pw-text").textContent = T(!s.passwort ? "sperre.pw_aus_text" : s.pflicht ? "sperre.pw_pflicht_text" : "sperre.pw_an_text")
      + (zusatz ? ". " + T(zusatz) : "");
    $("pw-alt").hidden = !s.passwort;
    $("pw-entfernen").hidden = !s.passwort || !!s.pflicht;   // im Profil user Pflicht (der Daemon lehnt es auch ab)
    // H6: Abmelden nur mit Passwort (ohne gibt es nichts zu verschließen); entfernen geht immer
    $("z-abmelden").hidden = !s.passwort;
    const n = sp && sp.offen && typeof sp.websites === "number" ? sp.websites : null;
    $("anmeldungen-info").textContent = n === null ? T("konto.websites_aus")
      : T(n === 0 ? "konto.websites_keine" : n === 1 ? "konto.websites_eins" : "konto.websites", { n: n });
    // Nichts gespeichert (Speicher offen): Entfernen hätte nichts zu tun. Ist er zu, startet es die Web-Kacheln
    // abgemeldet neu (Cookies leben auch im Prozess); dann bleibt der Knopf.
    $("anmeldungen-entfernen").disabled = n === 0;
    if (!$("pw-setzen").classList.contains("bestaetigen")) {
      $("pw-setzen").dataset.t = s.passwort ? "sperre.pw_aendern" : "sperre.pw_setzen";
      $("pw-setzen").textContent = T($("pw-setzen").dataset.t);
    }
    const hg = s.hintergruende.map((n) => ({ wert: n, titel: T("sperre.hg." + n) }));
    if (s.bild) hg.push({ wert: "bild", titel: T("sperre.hg.bild") });
    knopfgruppe("sperre-hg", hg, s.hintergrund, musterknopf, (e) => {
      if (e.wert !== "bild") tun(() => befehl("sperre.hintergrund", { name: e.wert }));
    });
    if (s.bild && s.bild_nr !== sperreBildNr) eigenesBildLaden(s.bild_nr);
    bilderLaden(false);
  }
  $("sperre-jetzt").addEventListener("click", () => tun(() => befehl("sperre.sperren")));
  $("pw-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const s = zustand && zustand.sperre;
    if (!s) return;
    const alt = $("pw-alt").value, neu = $("pw-neu").value, wieder = $("pw-wieder").value;
    if (s.passwort && !alt) { melden(T("sperre.pw_alt_fehlt")); $("pw-alt").focus(); return; }
    if (Array.from(neu).length < 4) { melden(T("sperre.pw_kurz")); $("pw-neu").focus(); return; }
    if (neu !== wieder) { melden(T("sperre.pw_ungleich")); $("pw-wieder").focus(); return; }
    const args = { neu };
    if (s.passwort) args.alt = alt;
    const r = await tun(() => befehl("passwort.setzen", args), T(s.passwort ? "sperre.pw_geaendert" : "sperre.pw_gesetzt"));
    if (r) { $("pw-alt").value = ""; $("pw-neu").value = ""; $("pw-wieder").value = ""; }
  });
  zweiSchritte($("pw-entfernen"), "sperre.pw_wirklich", async () => {
    const alt = $("pw-alt").value;
    if (!alt) { melden(T("sperre.pw_alt_fehlt")); $("pw-alt").focus(); return; }
    const r = await tun(() => befehl("passwort.entfernen", { alt }), T("sperre.pw_entfernt"));
    if (r) $("pw-alt").value = "";
  });
  // Abmelden schließt auch diese Seite (alle Kacheln): keine Meldung. Entfernen lädt die Web-Kacheln neu; danach steht
  // „Keine gespeichert“ da, und der Knopf ist aus (keine Meldung).
  zweiSchritte($("konto-abmelden"), "konto.abmelden_wirklich", () => tun(() => befehl("konto.abmelden")));
  zweiSchritte($("anmeldungen-entfernen"), "konto.entfernen_wirklich",
    () => tun(() => befehl("konto.sitzungen_entfernen")));
  $("sperre-bild-nehmen").addEventListener("click", () => {
    const v = $("sperre-bilder").value, i = v.indexOf("/");
    if (i <= 0) return;
    tun(() => befehl("sperre.bild", { ordner: v.slice(0, i), name: v.slice(i + 1) }));   // die Vorschau zeigt es
  });

  // --- Energie -------------------------------------------------------------------------
  function renderEnergie(z) {
    // Stromsparen (3f): Auswahl und eine Zeile mit Stand und Grund, z. B. „Aus: kein Systemakku“ (bis 21.12. mit der
    // Wahl dazwischen, „Aktiv – An: …“; die Wahl steht schon auf dem Knopf darüber)
    const sp = z.stromsparen || {};
    knopfgruppe("stromsparen", (z.stromsparen_modi || []).map((m) => ({ wert: m, titel: T("energie.sp." + m) })),
      sp.modus, textknopf, (e) => tun(() => befehl("stromsparen.setzen", { modus: e.wert })));
    $("stromsparen-stand").textContent = !sp.modus ? "" : sp.grund === "aus" ? T("energie.sp.inaktiv")
      : T("energie.sp.zeile", { stand: T(sp.wirksam ? "energie.sp.aktiv" : "energie.sp.inaktiv"),
        grund: T("energie.sp.g." + sp.grund) });
    knopfgruppe("bildschirm-aus", (z.bildschirm_aus_minuten || []).map((m) => ({ wert: m, titel: m ? T("sperre.min", { n: m }) : T("sperre.nie") })),
      z.bildschirm_aus, textknopf, (e) => tun(() => befehl("bildschirm.automatisch", { minuten: e.wert })));
    // Energieprofil nur, wenn das Gerät mindestens zwei anbietet (platform_profile, EPP oder Governor)
    const p = (z.geraete || {}).profil || {};
    const angebot = p.verfuegbar ? (p.profile || []) : [];
    $("z-profil").hidden = angebot.length < 2;
    if (angebot.length >= 2) {
      knopfgruppe("energie-profil", angebot.map((n) => ({ wert: n, titel: T("energie.p." + n) })),
        p.profil, textknopf, (e) => tun(() => befehl("energieprofil.setzen", { profil: e.wert })));
    }
    const a = (z.geraete_status || {}).akku || {};
    $("g-akku").hidden = !a.verfuegbar;
    $("st-energie").textContent = a.verfuegbar ? a.prozent + " %" : "";
    if (!a.verfuegbar) return;
    const niedrig = a.prozent <= 15 && !a.laedt && !a.netzteil;
    $("akku-zahl").textContent = a.prozent + " %";
    $("akku-info").textContent = a.voll ? T("energie.voll") : a.laedt ? T("energie.laedt")
      : niedrig ? T("energie.niedrig") : a.netzteil ? T("energie.netzteil") : T("energie.entlaedt");
    $("akku-balken").style.width = Math.max(2, Math.min(100, a.prozent)) + "%";
    $("g-akku").classList.toggle("niedrig", niedrig);
    $("g-akku").classList.toggle("laedt", !!a.laedt);
  }
  $("energie-sperren").addEventListener("click", () => tun(() => befehl("sperre.sperren")));
  zweiSchritte($("neustart"), "energie.wirklich_neu", () => tun(() => befehl("energie.neustart")));
  zweiSchritte($("ausschalten"), "energie.wirklich_aus", () => tun(() => befehl("energie.ausschalten")));

  // --- Sprache & Region ---------------------------------------------------------------------
  // Zeitzonen (tzdata) einmal laden; die gerade eingestellte kommt dazu, falls sie nicht in der Liste steht
  let zonen = null, laender = {}, zonenLaedt = false, zonenListe = null;
  async function zonenLaden() {
    if (zonen || zonenLaedt) return;
    zonenLaedt = true;
    try {
      const r = await api("GET", "/api/einstellungen/zeitzonen");
      laender = r.laender || {};
      zonen = r.zonen;
      if (zustand) renderSprache(zustand);
    } catch (e) {
      /* beim nächsten Laden noch einmal */
    } finally {
      zonenLaedt = false;
    }
  }
  // Einträge der Auswahl: "Wien – Österreich" (zeitzonen.js), nach Namen; einmal je Sprache
  function zonenEintraege() {
    const s = window.Texte.sprache();
    if (!zonenListe || zonenListe[0] !== s) {
      const e = zonen.map((n) => ({ wert: n, titel: Zeitzonen.titel(n, laender) }));
      e.sort((a, b) => a.titel.localeCompare(b.titel, window.Texte.locale()));
      zonenListe = [s, e];
    }
    return zonenListe[1];
  }
  function renderSprache(z) {
    knopfgruppe("sprachen", (z.sprachen || []).map((x) => ({ wert: x.name, titel: x.titel })), z.sprache, textknopf,
      (e) => tun(() => befehl("sprache.setzen", { sprache: e.wert })));
    $("st-sprache").textContent = ((z.sprachen || []).find((x) => x.name === z.sprache) || {}).titel || "";
    const t = z.tastaturen.map((x) => ({ wert: x.name, titel: name("tastatur." + x.name, x.titel) }));
    if (!z.tastatur) t.unshift({ wert: "", titel: T("sprache.standard_tastatur") });
    auswahl("tastatur", t, z.tastatur || "");
    const zeit = (z.geraete || {}).zeit || {};
    const zone = zeit.zone || "UTC";
    if (zonen) {
      const liste = zonenEintraege();
      auswahl("zeitzone", zonen.indexOf(zone) >= 0 ? liste
        : [{ wert: zone, titel: Zeitzonen.titel(zone, laender) }].concat(liste), zone);
    } else {
      zonenLaden();
    }
    $("zeitzone").disabled = !zeit.verfuegbar;
    $("zeit-sync").disabled = !zeit.verfuegbar;
    $("zeit-info").textContent = zeit.synchron === true ? T("sprache.synchron")
      : zeit.synchron === false ? T("sprache.nicht_synchron") : T("sprache.unbekannt");
  }
  $("tastatur").addEventListener("change", () => {
    const v = $("tastatur").value;
    if (v) tun(() => befehl("tastatur.setzen", { layout: v }));
  });
  $("zeitzone").addEventListener("change", () => {
    const v = $("zeitzone").value;
    tun(() => befehl("zeitzone.setzen", { zone: v }));
  });
  $("zeit-sync").addEventListener("click", () => {
    melden(T("sprache.gleicht_ab"));
    tun(() => befehl("zeit.synchronisieren"));
    setTimeout(laden, 4000);                     // timesyncd braucht einen Moment
  });
  // Einrichtung erneut: der Daemon legt sie wie beim ersten Start über alles (der Merker bleibt)
  $("einrichtung-starten").addEventListener("click", () => tun(() => befehl("einrichtung.starten")));

  // --- Suche ------------------------------------------------------------------------------
  function renderSuche(z) {
    const key = JSON.stringify([z.suchmaschinen, z.suchmaschine]);
    if (gebaut.suche === key) return;
    gebaut.suche = key;
    const ul = $("suchmaschinen");
    ul.replaceChildren();
    z.suchmaschinen.forEach((m) => {
      const haken = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      haken.setAttribute("viewBox", "0 0 24 24");
      haken.setAttribute("class", "haken");
      const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
      p.setAttribute("d", "M5 12.5l4.5 4.5L19 7.5");
      haken.appendChild(p);
      const li = el("li", { tabIndex: 0 }, [el("span", { className: "n" }, [m.titel]), haken]);
      li.setAttribute("role", "radio");
      li.setAttribute("aria-checked", String(m.name === z.suchmaschine));
      const waehlen = () => tun(() => befehl("suchmaschine.setzen", { name: m.name }));
      li.addEventListener("click", waehlen);
      li.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); waehlen(); } });
      ul.appendChild(li);
    });
  }

  // --- Dateien: Öffnen mit (Standard-Öffner) -----------------------------------------------------
  // Je Typ eine Zeile: die Ansicht (Bilder, Text, PDF) und die Apps, die den Typ öffnen ("oeffnet" im Manifest;
  // ihr Name nur als Text). Ohne Ansicht gibt es „Keine App“ (bis 21.12. „Nicht öffnen“): Eine App bekommt Dateien
  // nur, wenn man sie wählt.
  function renderOeffnen(z) {
    const typen = z.oeffnen || [];
    const g = $("g-oeffnen"), key = JSON.stringify([typen, window.Texte.sprache()]);
    if (gebaut.oeffnen === key || (g.contains(document.activeElement) && gebaut.oeffnen)) return;
    gebaut.oeffnen = key;
    g.replaceChildren(...typen.map((t) => {
      const name = T("dateien.typ." + t.typ);
      const text = el("div", { className: "z-text" }, [el("div", { className: "t" }, [name])]);
      if (!t.optionen.length) {
        text.appendChild(el("div", { className: "d" }, [T("dateien.keine_app")]));
        return el("div", { className: "zeile" }, [text]);
      }
      const mitAnsicht = t.optionen.some((o) => o.wert === "ansicht");
      const eintraege = (mitAnsicht ? [] : [{ wert: "", titel: T("dateien.nicht_gewaehlt") }]).concat(
        t.optionen.map((o) => ({ wert: o.wert, titel: o.wert === "ansicht" ? T("dateien.ansicht") : o.titel })));
      const s = el("select", {}, eintraege.map((e) => el("option", { value: e.wert }, [e.titel])));
      s.setAttribute("aria-label", T("dateien.oeffnen_mit") + ": " + name);
      s.dataset.typ = t.typ;
      s.value = t.wahl || "";
      s.addEventListener("change", () => tun(() => befehl("oeffnen.setzen", { typ: t.typ, mit: s.value || "standard" })));
      return el("div", { className: "zeile" }, [text, el("span", { className: "sel" }, [s])]);
    }));
  }

  function renderCache(z) {
    const c = z.cache || {};
    schalter("cache-schalter", c.an, !!c.verfuegbar);
    $("cache-leeren").disabled = !c.verfuegbar;
    let info;
    if (!c.verfuegbar) info = T("cache.info_fehlt");
    else if (!c.an) info = T("cache.info_aus");
    else if (c.bytes == null) info = "…";
    else if (!c.websites) info = T("cache.info_leer");
    // Wie in Dateien (Texte.groesse): bis 21.12. hier in MB gerundet, ein kleiner Zwischenspeicher hieß „0 MB“
    else info = T(c.websites === 1 ? "cache.info_eins" : "cache.info", { a: window.Texte.groesse(c.bytes), n: c.websites });
    $("cache-info").textContent = info;
  }
  $("cache-schalter").addEventListener("click", () => {
    const an = $("cache-schalter").getAttribute("aria-checked") !== "true";
    tun(() => befehl("cache.schalten", { an: an ? "an" : "aus" }));   // die Zeile zeigt „Aus – nichts bleibt …“
  });
  $("cache-leeren").addEventListener("click", () => {
    // Meldung nur, wenn offene Fenster ihren Teil erst beim Schließen verlieren; sonst zeigt die Zeile den Stand
    tun(() => befehl("cache.leeren"), (r) => {
      const n = ((r && r.ergebnis) || {}).beim_schliessen;
      return n ? T("cache.geleert_spaeter", { n: n }) : "";
    });
  });

  // --- Desktop-Programme (3i) -----------------------------------------------------------------
  // Stand nur, solange der Bereich offen ist (der Daemon merkt ihn sich, weckt den Programm-Dienst also selten).
  // Läuft Ein- oder Ausschalten, fragt die Seite jede Sekunde. Keine Erfolgsmeldung: Die Zeile zeigt den neuen Stand.
  let prg = null;
  let prgTimer = 0;
  let prgFehler = null;     // Programm-Dienst nicht erreichbar u. Ä.
  async function programmeLaden() {
    clearTimeout(prgTimer);
    try {
      prg = (await befehl("programme.status")).ergebnis || {};
      prgFehler = null;
    } catch (e) {
      prgFehler = e.message;
    }
    renderProgramme();
    if (prg && prg.vorgang && !prgFehler && aktiv === "programme") prgTimer = setTimeout(programmeLaden, 1000);
  }
  function renderProgramme() {
    const p = prg || {};
    const laeuft = !!p.vorgang;
    let stand;
    if (prgFehler && !prg) stand = prgFehler;
    else if (laeuft) {
      stand = T({ einschalten: "programme.st_ein", installieren: "programme.st_inst",
        entfernen: "programme.st_entf" }[p.vorgang] || "programme.st_aus_laeuft");
      if (p.schritt && T("programme.s." + p.schritt) !== "programme.s." + p.schritt) stand = T("programme.s." + p.schritt);
    } else if (p.zustand === "an") {
      stand = p.programme === 1 ? T("programme.st_an1")
        : p.programme > 1 ? T("programme.st_an", { n: p.programme }) : T("programme.st_an0");
    } else if (p.zustand === "halb") stand = T("programme.st_halb");
    else stand = T("programme.st_aus");
    $("prg-stand").textContent = stand;
    const fehler = prgFehler && prg ? prgFehler : (!laeuft && p.fehler) ? T("programme.fehler", { f: p.fehler }) : "";
    $("prg-fehler").textContent = fehler;
    $("prg-fehler").hidden = !fehler;
    const bereit = !!prg && !laeuft;
    $("prg-ein").hidden = !bereit || p.zustand !== "aus";
    $("prg-nochmal").hidden = !bereit || p.zustand !== "halb";
    $("prg-aus").hidden = !bereit || p.zustand === "aus";
  }
  async function prgTun(f) {
    try {
      await f();
    } catch (e) {
      melden(e.message);
    }
    await programmeLaden();
  }
  zweiSchritte($("prg-ein"), "programme.ein_wirklich", () => prgTun(() => befehl("programme.einschalten")));
  $("prg-nochmal").addEventListener("click", () => prgTun(() => befehl("programme.einschalten")));
  // Installieren kann man Programme erst im Store (3j G4); bis dahin löscht Ausschalten nur ohne installierte Programme
  // alles (die Wahl „behalten oder löschen“ kommt mit G4). Mit Programmen bleiben sie im Zweifel liegen.
  zweiSchritte($("prg-aus"), "programme.aus_wirklich", () => prgTun(() =>
    befehl("programme.ausschalten", { auch_programme: (prg && prg.programme === 0) ? "ja" : "nein" })));

  // --- Über dieses Gerät ---------------------------------------------------------------------
  // Arbeitsspeicher und Platte in GiB wie üblich („4,0 GB“ bei 4 GiB); andere Größen mit Texte.groesse
  function groesse(b) {
    if (b == null) return "–";
    const gb = b / 1073741824;
    const s = gb >= 1 ? gb.toFixed(gb >= 10 ? 0 : 1) + " GB" : Math.round(b / 1048576) + " MB";
    return window.Texte.sprache() === "de" ? s.replace(".", ",") : s;
  }
  function dauer(s) {
    if (s == null) return "–";
    const t = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    const d = window.Texte.sprache() === "de" ? "T" : "d";
    return (t ? t + " " + d + " " : "") + (t || h ? h + " h " : "") + m + " min";
  }
  function renderInfo(z) {
    const i = z.system || {};
    const sp = i.speicher || {}, pl = i.platte || {}, up = i.updates || {};
    const zeilen = [
      [T("info.system"), i.basis || "–"],
      [T("info.geraet"), i.geraet || "–"],
      [T("info.prozessor"), T("info.kerne", { n: i.cpus || "?" }) + " · " + (i.architektur || "")],
      [T("info.speicher"), T("info.frei", { a: groesse(sp.frei), b: groesse(sp.gesamt) })],
      [T("info.platte"), T("info.frei", { a: groesse(pl.frei), b: groesse(pl.gesamt) })],
      [T("info.kernel"), i.kernel || "–"],
      [T("info.laufzeit"), dauer(i.laufzeit)],
      [T("info.updates"), (up.automatisch ? T("info.auto") : T("info.auto_aus")) +
        (up.zuletzt ? " · " + T("info.zuletzt", { d: tagDatum(up.zuletzt) }) : "")],
    ];
    const dl = $("info");
    dl.replaceChildren();
    zeilen.forEach(([k, v]) => { dl.appendChild(el("dt", {}, [k])); dl.appendChild(el("dd", {}, [v])); });
    infoKurz();
  }
  // Unter dem Namen die Version des Systems (aus update.verlauf, wie unter Updates), nicht noch einmal Debian: Das
  // steht in der Zeile System (PLAN.md 3zf). Ohne bekannte Version bleibt die Zeile leer.
  function infoKurz() {
    const u = upd || {};
    $("info-kurz").textContent = !u.aktiv ? "" : T("info.version", {
      v: u.kanal === "vorschau" ? T("updates.version_vorschau", { v: u.aktiv }) : u.aktiv });
  }

  // --- Updates (Updater U5c) ----------------------------------------------------------------
  // Stand aus update.verlauf: beim Start, beim Öffnen des Bereichs, nach jeder Aktion und alle 10 s, solange er
  // offen ist; während einer Prüfung (prueft) alle 1,5 s. „Jetzt prüfen“ startet die Prüfung im Hintergrund,
  // denn Laden und Prüfen können Minuten dauern. Alles als Text, auch Meldungen und Changelogs aus dem Daemon.
  let upd = null;
  let updTimer = 0;
  let appsLaeuft = false;            // „Alle installieren“ (U7b) wartet auf die Antwort
  // tagDatum: mitten im Satz („zuletzt am 21. Dez. 2026“), daher ohne „Heute“. datumZeit: für sich stehend, wie überall
  // (Texte.wann: „Heute, 01:36“, „Gestern, 01:36“, „5. Dez. 2026, 01:36“; bis 21.12. hier immer mit Tag und Jahr)
  function tagDatum(sek) {
    return new Date(sek * 1000).toLocaleDateString(window.Texte.locale(), { day: "numeric", month: "short", year: "numeric" });
  }
  function datumZeit(iso) {
    return window.Texte.wann(iso);
  }
  async function updatesLaden() {
    clearTimeout(updTimer);
    try {
      upd = (await befehl("update.verlauf")).ergebnis || {};
    } catch (e) {
      upd = upd || {};
    }
    renderUpdates();
    if ((upd.prueft || (upd.apps || {}).laeuft) && aktiv === "updates") updTimer = setTimeout(updatesLaden, 1500);
  }
  async function updTun(f) {
    try {
      await f();
    } catch (e) {
      melden(e.message);
    }
    await updatesLaden();
  }
  function pruefungText(u) {
    if (u.prueft) return T("updates.prueft");
    if (!u.letzte_pruefung) return T("updates.nie");
    const e = u.ergebnis || {};
    const was = e.art === "aktuell" ? T("updates.e.aktuell")
      : e.art === "wartet" ? T("updates.e.wartet", { v: e.version || "" })
      : e.art === "verschoben" ? T("updates.e.verschoben", { v: e.version || "" })
      : e.art === "fehler" ? (e.meldung || T("updates.e.fehler")) : "";
    return datumZeit(u.letzte_pruefung) + (was ? " · " + was : "");
  }
  function verlaufText(e) {
    const vorher = e.von ? T("updates.v.von", { v: e.von }) : "";
    switch (e.art) {
      case "wechsel": return { titel: T("updates.v.wechsel", { v: e.nach }), detail: vorher };
      case "zurueck": return { titel: T("updates.v.zurueck", { v: e.nach }), detail: vorher };
      case "verworfen": return { titel: T("updates.v.verworfen", { v: e.version }) };
      case "ruecksprung": return { titel: T("updates.v.ruecksprung", { v: e.nach }), detail: T("updates.v.startete_nicht", { v: e.von }) };
      case "ruecksprung_unmoeglich": return { titel: T("updates.v.unmoeglich", { v: e.version }) };
      case "geladen": return { titel: T("updates.v.geladen", { v: e.version }), detail: ((e.changelog || {}).punkte || []).join(" · ") };
      case "abgelehnt": return { titel: T("updates.v.abgelehnt", { v: e.version }), detail: e.meldung || "" };
      case "fehler": return { titel: e.mal ? T("updates.v.fehler_mal", { n: e.mal }) : T("updates.v.fehler"), detail: e.meldung || "" };
      case "app": return { titel: T(e.automatisch ? "updates.v.app_auto" : "updates.v.app", { t: e.titel, v: e.nach }), detail: vorher };
      default: return null;
    }
  }
  // Neustart nötig: OS-Version (wartet oder Rückkehr vorgemerkt) und Debian-Pakete (U6a, Feld neustart). Seit 21.12.
  // kurze Sätze statt einer Kette mit „ · “, in der „Sicherheitsupdate“ zweimal hintereinander stand: Ist der Neustart
  // empfohlen, sagt der Satz „… wartet seit …“ es schon, „davon 1 Sicherheitsupdate“ fällt dann weg.
  function neustartText(u) {
    const n = u.neustart || {};
    const teile = [];
    if (u.zurueck_vorgemerkt && u.vorherige) teile.push(T("updates.zurueck_zu", { v: u.vorherige }));
    else if (u.wartend) teile.push(T("updates.wird_aktiv", { v: u.wartend }));
    const tage = n.empfohlen && n.seit ? Math.floor((Date.now() / 1000 - n.seit) / 86400) : null;
    if (tage !== null) {
      // Empfohlen: Der eine Satz sagt, worum es geht; Pakete und Systemupdate wären hier nur Einzelheiten dazu
      const m = (n.sicherheit || 0) > 1 ? "_m" : "";
      teile.push(tage < 1 ? T("updates.n.seit0" + m) : tage === 1 ? T("updates.n.seit1" + m) : T("updates.n.seit" + m, { n: tage }));
    } else {
      if (n.system) teile.push(T("updates.n.system"));
      if (n.pakete) {
        let p = n.pakete === 1 ? T("updates.n.paket") : T("updates.n.pakete", { n: n.pakete });
        if (n.sicherheit) p += ", " + (n.sicherheit === 1 ? T("updates.n.sicherheit1") : T("updates.n.sicherheit", { n: n.sicherheit }));
        teile.push(p);
      }
    }
    return teile.length > 1 ? teile.join(". ") + "." : teile.join("");
  }
  function renderUpdates() {
    const u = upd || {};
    const neustart = neustartText(u);
    const empfohlen = !!(u.neustart || {}).empfohlen;
    $("st-updates").textContent = neustart ? T("updates.st_neustart") : "";
    $("upd-neustart-titel").textContent = empfohlen ? T("updates.neustart_empfohlen") : T("updates.neustart_noetig");
    $("upd-z-neustart").classList.toggle("empfohlen", empfohlen);
    $("upd-version").textContent = !u.aktiv ? "–" : u.kanal === "vorschau" ? T("updates.version_vorschau", { v: u.aktiv }) : u.aktiv;
    infoKurz();
    $("upd-pruefung").textContent = pruefungText(u);
    $("upd-pruefen").disabled = !!u.prueft || !u.kanaele;     // ohne kanaele: keine OS-Updates im Daemon
    $("upd-z-neustart").hidden = !neustart;
    $("upd-neustart-text").textContent = neustart;
    const up = ((zustand || {}).system || {}).updates || {};
    $("upd-debian").textContent = (up.automatisch ? T("info.auto") : T("info.auto_aus")) +
      (up.zuletzt ? " · " + T("info.zuletzt", { d: tagDatum(up.zuletzt) }) : "");
    const kanaele = u.kanaele || [];
    $("upd-z-kanal").hidden = kanaele.length < 2;
    if (kanaele.length >= 2) {
      knopfgruppe("upd-kanal", kanaele.map((k) => ({ wert: k, titel: T("updates.k." + k) })), u.kanal, textknopf,
        (e) => updTun(() => befehl("update.kanal", { kanal: e.wert })));
    }
    $("upd-z-zurueck").hidden = !u.vorherige || !!u.zurueck_vorgemerkt;
    // Der Knopf nennt die Version (bis 21.12. nur „Zurück“ unter „Neustart nötig“, Befund B7); nicht während der Rückfrage
    const zb = $("upd-zurueck");
    if (zb.beschriftung && !zb.classList.contains("bestaetigen")) zb.textContent = zb.beschriftung();
    $("upd-vorherige").textContent = u.vorherige ? T("updates.vorherige_text", { v: u.vorherige }) : "";
    // App-Updates (U7b): bereit = ohne neue Rechte; die mit neuen Rechten bestätigt man einzeln im App-Store
    const a = u.apps;
    $("upd-apps").hidden = !a;
    if (a) {
      const bereit = a.ausstehend - a.rechte;
      const laeuft = !!a.laeuft || appsLaeuft;
      $("upd-apps-text").textContent = !a.bekannt ? T("updates.apps_nie") : bereit === 1 ? T("updates.apps_eins")
        : bereit > 1 ? T("updates.apps_n", { n: bereit }) : a.rechte ? T("updates.apps_nur_rechte") : T("updates.apps_keine");
      $("upd-apps-alle").hidden = !a.bekannt || (bereit < 1 && !laeuft);
      $("upd-apps-alle").disabled = laeuft;
      $("upd-apps-alle").textContent = T(laeuft ? "updates.apps_laeuft" : "updates.apps_alle");
      $("upd-z-apps-rechte").hidden = !a.bekannt || !a.rechte;
      $("upd-apps-rechte").textContent = a.rechte === 1 ? T("updates.apps_rechte_eins") : T("updates.apps_rechte_n", { n: a.rechte });
      schalter("upd-apps-auto", a.automatisch);
    }
    const ul = $("upd-verlauf");
    ul.replaceChildren();
    (u.verlauf || []).slice().reverse().forEach((e) => {
      const t = verlaufText(e);
      if (!t) return;
      const text = el("div", { className: "z-text" }, [el("div", { className: "t" }, [t.titel])]);
      if (t.detail) text.appendChild(el("div", { className: "d" }, [t.detail]));
      ul.appendChild(el("li", {}, [text, el("span", { className: "s" }, [datumZeit(e.zeit)])]));
    });
    $("upd-verlauf-leer").hidden = ul.children.length > 0;
  }
  $("upd-pruefen").addEventListener("click", () => updTun(() => befehl("update.pruefen", { hintergrund: "ja" })));
  zweiSchritte($("upd-neustart"), "energie.wirklich_neu", () => tun(() => befehl("energie.neustart")));
  $("upd-zurueck").beschriftung = () => T("updates.zurueck_auf", { v: (upd || {}).vorherige || "" });
  zweiSchritte($("upd-zurueck"), "updates.wirklich_zurueck", () => updTun(() => befehl("update.zuruecksetzen")));
  // Keine Erfolgsmeldung; nur was nicht ging (ohne die Updates mit neuen Rechten, die stehen in der Zeile darunter)
  $("upd-apps-alle").addEventListener("click", () => updTun(async () => {
    appsLaeuft = true;
    renderUpdates();
    try {
      const erg = (await befehl("update.apps_installieren")).ergebnis || {};
      const nicht = (erg.uebrig || []).filter((x) => !x.rechte).map((x) => x.titel + ": " + x.grund);
      if (nicht.length) melden(nicht.join(" · "));
    } finally {
      appsLaeuft = false;
    }
  }));
  $("upd-apps-store").addEventListener("click", () => tun(() => befehl("store.oeffnen")));
  $("upd-apps-auto").addEventListener("click", () => {
    const an = $("upd-apps-auto").getAttribute("aria-checked") !== "true";
    updTun(() => befehl("update.apps_automatisch", { an: an ? "an" : "aus" }));
  });

  // --- Ganze Seite -------------------------------------------------------------------------
  function render() {
    const z = zustand;
    // Sprache gewechselt (hier oder anderswo): feste Texte neu, Listen neu bauen
    if (window.Texte.setzen(z.sprache || "de")) {
      window.Texte.anwenden(document);
      bereichsNamen();
      gebaut = {};
      filtern();
    }
    $("dienst-hinweis").hidden = z.dienst;
    $("dienst-hinweis").textContent = z.dienst ? "" : T("dienst.fehlt", { meldung: z.dienst_meldung || T("dienst.nicht_erreichbar") });
    renderNetz(z);
    renderBluetooth(z);
    renderTon(z);
    renderDarstellung(z);
    renderLeiste(z);
    renderSperre(z);
    renderEnergie(z);
    renderSprache(z);
    renderSuche(z);
    renderOeffnen(z);
    renderCache(z);
    renderUpdates();
    renderInfo(z);
  }

  async function laden() {
    try {
      zustand = await api("GET", "/api/einstellungen");
      render();
      if (aktiv === "updates") updatesLaden();
      if (aktiv === "programme") programmeLaden();
    } catch (e) {
      melden(T("verbindung", { fehler: e.message }));
    }
    werteGezeichnet = true;               // erstes Bild mit Inhalt (auch mit Fehlermeldung), sobald ein Bereich da ist
    bereitWennFertig();
  }

  laden();
  updatesLaden();
  bereichSchleife();
  // Gerätewerte können sich außerhalb ändern (Tasten am Gerät, Leiste): alle 10 s nachsehen, nur wenn sichtbar
  setInterval(() => { if (!document.hidden) laden(); }, 10000);
})();
