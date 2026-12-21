"use strict";
// Dateien-Kachel (F6, neu seit 8.12.): ein Datei-Manager, wie man ihn kennt. Links Orte (Zuletzt, Dateien,
// Papierkorb) und der Ordnerbaum, oben Zurück/Vor, Pfad, Suche über alle Dateien und Liste/Symbole, darunter die
// Aktionen zur Auswahl, rechts die Vorschau (ab 900 px). Mehrfachauswahl (Strg, Umschalt), Kontextmenü (rechte
// Taste), Ziehen auf Ordner, Pfad und Papierkorb (mit Strg: kopieren), Ausschneiden/Kopieren/Einfügen, Umbenennen in
// der Zeile, Schnellansicht mit der Leertaste.
// Eigenes Token (Rolle "dateien"): nur Liste und Vorschau lesen und die Befehle aus DATEIEN_BEFEHLE. Namen und
// Pfade prüft der Daemon. Alles wird mit textContent gesetzt, nie als HTML. Meldungen nur bei Fehlern.
// Dateiauswahl (K4, Adresse /dateiwahl, Rolle "dateiwahl"): dieselbe Seite zum Wählen für eine Kachel, die nach Dateien
// fragt. Nur lesen: kein Papierkorb, kein Ändern, kein Ziehen, kein Kontextmenü. Doppelklick, Enter oder „Öffnen“
// geben die Wahl zurück, Esc oder „Abbrechen“ brechen ab. Nummer, Einzel- oder Mehrfachauswahl, Endungen für den Filter
// und wer fragt (nur Text) stehen im Fragment; Rolle, Pfade und Anzahl prüft der Daemon selbst.
(function () {
  const fragment = new URLSearchParams(location.hash.slice(1));
  const token = fragment.get("token");
  const WAHL = location.pathname === "/dateiwahl";
  const wahl = WAHL ? { anfrage: Number(fragment.get("anfrage")) || 0, mehrfach: fragment.get("mehrfach") === "1",
    endungen: (fragment.get("endungen") || "").split(",").filter(Boolean), fuer: fragment.get("fuer") || "" } : null;
  let alleTypen = !(WAHL && wahl.endungen.length);   // Filter aus accept der Seite; „Alle Dateien“ zeigt jede
  let wahlLaeuft = false;      // Wahl gesendet, Antwort steht aus
  // Token aus der Adresse entfernen; Verlauf: siehe popstate
  history.replaceState({ schritt: 0 }, "", WAHL ? "/dateiwahl" : "/dateien");
  const T = (k, w) => window.Texte.t(k, w);
  window.Texte.dazu({
    "f.dateien": "Dateien", "f.orte_ordner": "Orte und Ordner", "f.orte": "Orte", "f.ordner_n": "Ordner",
    "f.zurueck": "Zurück", "f.zurueck_taste": "Zurück (Alt+Pfeil links)", "f.vor": "Vor", "f.vor_taste": "Vor (Alt+Pfeil rechts)",
    "f.pfad": "Pfad", "f.durchsuchen": "Alle Dateien durchsuchen", "f.suchen": "Suchen", "f.darstellung": "Darstellung",
    "f.liste": "Liste", "f.symbole": "Symbole", "f.aktionen": "Aktionen", "f.dateien_ordner": "Dateien und Ordner",
    "f.vorschau": "Vorschau", "f.zielordner": "Zielordner", "f.wahl_n": "Dateien wählen", "f.wahl_1": "Datei wählen",
    "f.wahl_fuer_n": "Dateien für {fuer}", "f.wahl_fuer_1": "Datei für {fuer}",
    "f.typ_bild": "Bild", "f.typ_pdf": "PDF-Dokument", "f.typ_text": "Text", "f.typ_audio": "Audio", "f.typ_video": "Video",
    "f.typ_archiv": "Archiv", "f.typ_dokument": "Dokument", "f.typ_datei": "Datei", "f.typ_ordner": "Ordner",
    "f.heute": "Heute, {zeit}", "f.gestern": "Gestern, {zeit}", "f.objekt_1": "1 Objekt", "f.objekte": "{n} Objekte",
    "f.morgen": "morgen", "f.in_tagen": "in {n} Tagen", "f.nicht": "{n} von {m} nicht {verb}: {fehler}",
    "f.v_geloescht": "gelöscht", "f.v_wiederhergestellt": "wiederhergestellt", "f.v_kopiert": "kopiert",
    "f.v_verschoben": "verschoben", "f.v_dupliziert": "dupliziert",
    "f.zuletzt": "Zuletzt", "f.korb": "Papierkorb", "f.suche_alle": "Suche in allen Dateien", "f.suche": "Suche",
    "f.name": "Name", "f.geaendert": "Geändert", "f.groesse": "Größe", "f.ort": "Ort", "f.urspruenglich": "Ursprünglich in",
    "f.geloescht": "Gelöscht", "f.endgueltig_weg": "Endgültig weg", "f.inhalt": "Inhalt", "f.art": "Art",
    "f.nichts": "Nichts gefunden", "f.kein_name": "Kein Name enthält „{q}“.", "f.korb_leer": "Der Papierkorb ist leer",
    "f.keine_dateien": "Noch keine Dateien", "f.ordner_leer": "Dieser Ordner ist leer",
    "f.ordner_leer_text": "Zieh Dateien hierher oder leg mit „Neuer Ordner“ einen an.",
    "f.von_ausgewaehlt": "{n} von {m} ausgewählt", "f.ausgewaehlt": "{n} ausgewählt", "f.objekte_ausgewaehlt": "{n} Objekte ausgewählt",
    "f.wiederherstellen": "Wiederherstellen", "f.endgueltig": "Endgültig löschen", "f.endgueltig_p": "Endgültig löschen …",
    "f.korb_hinweis": "Was hier liegt, wird nach 30 Tagen endgültig gelöscht.", "f.leeren": "Papierkorb leeren",
    "f.leeren_p": "Papierkorb leeren …", "f.neuer_ordner": "Neuer Ordner", "f.neuer_ordner_taste": "Neuer Ordner (Strg+Umschalt+N)",
    "f.max_ebenen": "Höchstens {n} Ebenen", "f.oeffnen": "Öffnen", "f.umbenennen": "Umbenennen", "f.umbenennen_taste": "Umbenennen (F2)",
    "f.kopieren_nach": "Kopieren nach …", "f.verschieben_nach": "Verschieben nach …", "f.im_ordner": "Im Ordner zeigen",
    "f.in_korb": "In den Papierkorb", "f.in_korb_taste": "In den Papierkorb (Entf)", "f.nur_passende": "Nur passende",
    "f.alle_dateien": "Alle Dateien", "f.nur_passende_titel": "Nur Dateien zeigen, die die Seite erwartet ({endungen})",
    "f.alle_dateien_titel": "Auch Dateien anderer Typen zeigen", "f.abbrechen": "Abbrechen", "f.abbrechen_taste": "Abbrechen (Esc)",
    "f.oeffnen_taste": "Öffnen (Enter)", "f.oeffnen_mehrere": "Öffnen (Enter); mehrere mit Strg oder Umschalt",
    "f.nur_eine": "Hier geht nur eine Datei", "f.weg_frage": "Endgültig löschen?",
    "f.weg_1": "„{name}“ wird endgültig gelöscht. Das lässt sich nicht rückgängig machen.",
    "f.weg_n": "{n} Einträge werden endgültig gelöscht. Das lässt sich nicht rückgängig machen.",
    "f.weg_alle": "Alle {n} Einträge werden endgültig gelöscht. Das lässt sich nicht rückgängig machen.",
    "f.leeren_frage": "Papierkorb leeren?", "f.gekuerzt": "… (gekürzt, nur die ersten 256\u00a0KB)",
    "f.schnellansicht": "Schnellansicht", "f.duplizieren": "Duplizieren", "f.ausschneiden": "Ausschneiden", "f.kopieren": "Kopieren",
    "f.einfuegen": "Einfügen", "f.alles": "Alles auswählen", "f.als_symbole": "Als Symbole", "f.als_liste": "Als Liste",
    "f.ordner_darin": "Neuer Ordner darin", "f.hier_einfuegen": "Hier einfügen", "f.verschieben": "Verschieben",
    "f.ziel_kopieren": "Kopieren nach …", "f.ziel_verschieben": "Verschieben nach …", "f.wohin": "{was} – wohin?",
    "f.verbindung": "Verbindung: {m}",
    "k.entf": "Entf", "k.enter": "Enter", "k.leer": "Leertaste", "k.d": "Strg+D", "k.x": "Strg+X", "k.c": "Strg+C",
    "k.v": "Strg+V", "k.a": "Strg+A", "k.n": "Strg+Umschalt+N",
  }, {
    "f.dateien": "Files", "f.orte_ordner": "Places and folders", "f.orte": "Places", "f.ordner_n": "Folders",
    "f.zurueck": "Back", "f.zurueck_taste": "Back (Alt+Left arrow)", "f.vor": "Forward", "f.vor_taste": "Forward (Alt+Right arrow)",
    "f.pfad": "Path", "f.durchsuchen": "Search all files", "f.suchen": "Search", "f.darstellung": "View",
    "f.liste": "List", "f.symbole": "Icons", "f.aktionen": "Actions", "f.dateien_ordner": "Files and folders",
    "f.vorschau": "Preview", "f.zielordner": "Destination folder", "f.wahl_n": "Choose files", "f.wahl_1": "Choose a file",
    "f.wahl_fuer_n": "Files for {fuer}", "f.wahl_fuer_1": "File for {fuer}",
    "f.typ_bild": "Image", "f.typ_pdf": "PDF document", "f.typ_text": "Text", "f.typ_audio": "Audio", "f.typ_video": "Video",
    "f.typ_archiv": "Archive", "f.typ_dokument": "Document", "f.typ_datei": "File", "f.typ_ordner": "Folder",
    "f.heute": "Today, {zeit}", "f.gestern": "Yesterday, {zeit}", "f.objekt_1": "1 item", "f.objekte": "{n} items",
    "f.morgen": "tomorrow", "f.in_tagen": "in {n} days", "f.nicht": "{n} of {m} not {verb}: {fehler}",
    "f.v_geloescht": "deleted", "f.v_wiederhergestellt": "restored", "f.v_kopiert": "copied",
    "f.v_verschoben": "moved", "f.v_dupliziert": "duplicated",
    "f.zuletzt": "Recent", "f.korb": "Bin", "f.suche_alle": "Search in all files", "f.suche": "Search",
    "f.name": "Name", "f.geaendert": "Modified", "f.groesse": "Size", "f.ort": "Location", "f.urspruenglich": "Originally in",
    "f.geloescht": "Deleted", "f.endgueltig_weg": "Gone for good", "f.inhalt": "Contents", "f.art": "Kind",
    "f.nichts": "Nothing found", "f.kein_name": "No name contains “{q}”.", "f.korb_leer": "The bin is empty",
    "f.keine_dateien": "No files yet", "f.ordner_leer": "This folder is empty",
    "f.ordner_leer_text": "Drag files here, or create a folder with “New folder”.",
    "f.von_ausgewaehlt": "{n} of {m} selected", "f.ausgewaehlt": "{n} selected", "f.objekte_ausgewaehlt": "{n} items selected",
    "f.wiederherstellen": "Restore", "f.endgueltig": "Delete for good", "f.endgueltig_p": "Delete for good …",
    "f.korb_hinweis": "Items here are deleted for good after 30 days.", "f.leeren": "Empty bin",
    "f.leeren_p": "Empty bin …", "f.neuer_ordner": "New folder", "f.neuer_ordner_taste": "New folder (Ctrl+Shift+N)",
    "f.max_ebenen": "At most {n} levels", "f.oeffnen": "Open", "f.umbenennen": "Rename", "f.umbenennen_taste": "Rename (F2)",
    "f.kopieren_nach": "Copy to …", "f.verschieben_nach": "Move to …", "f.im_ordner": "Show in folder",
    "f.in_korb": "Move to bin", "f.in_korb_taste": "Move to bin (Delete)", "f.nur_passende": "Matching only",
    "f.alle_dateien": "All files", "f.nur_passende_titel": "Show only files the page expects ({endungen})",
    "f.alle_dateien_titel": "Also show files of other types", "f.abbrechen": "Cancel", "f.abbrechen_taste": "Cancel (Esc)",
    "f.oeffnen_taste": "Open (Enter)", "f.oeffnen_mehrere": "Open (Enter); several with Ctrl or Shift",
    "f.nur_eine": "Only one file works here", "f.weg_frage": "Delete for good?",
    "f.weg_1": "“{name}” will be deleted for good. This can’t be undone.",
    "f.weg_n": "{n} items will be deleted for good. This can’t be undone.",
    "f.weg_alle": "All {n} items will be deleted for good. This can’t be undone.",
    "f.leeren_frage": "Empty the bin?", "f.gekuerzt": "… (shortened, only the first 256\u00a0KB)",
    "f.schnellansicht": "Quick look", "f.duplizieren": "Duplicate", "f.ausschneiden": "Cut", "f.kopieren": "Copy",
    "f.einfuegen": "Paste", "f.alles": "Select all", "f.als_symbole": "As icons", "f.als_liste": "As list",
    "f.ordner_darin": "New folder inside", "f.hier_einfuegen": "Paste here", "f.verschieben": "Move",
    "f.ziel_kopieren": "Copy to …", "f.ziel_verschieben": "Move to …", "f.wohin": "{was} – where to?",
    "f.verbindung": "Connection: {m}",
    "k.entf": "Del", "k.enter": "Enter", "k.leer": "Space", "k.d": "Ctrl+D", "k.x": "Ctrl+X", "k.c": "Ctrl+C",
    "k.v": "Ctrl+V", "k.a": "Ctrl+A", "k.n": "Ctrl+Shift+N",
  });
  window.Texte.anwenden();
  if (WAHL) document.title = T(wahl.mehrfach ? "f.wahl_n" : "f.wahl_1");
  const $ = (id) => document.getElementById(id);
  const KORB = "\u0000korb", ZULETZT = "\u0000zuletzt";   // Orte, die kein gültiger Ordnerpfad sein können
  const ZULETZT_ANZAHL = 50;
  // Diese Typen lassen sich öffnen: Ansicht oder eine App (Standard-Öffner); die Liste kommt mit den Daten
  // (daten.oeffnen), bis dahin die Typen der Ansicht. Der Daemon prüft selbst und sagt, wenn es nichts gibt.
  const ANSICHT_TYPEN = ["bild", "text", "pdf"];
  const DOPPEL_MS = 450;
  const TYPNAMEN = {};          // Namen der Typen in der Sprache der Seite (sie wechselt nicht, solange sie offen ist)
  ["bild", "pdf", "text", "audio", "video", "archiv", "dokument", "datei", "ordner"].forEach((t) => { TYPNAMEN[t] = T("f.typ_" + t); });
  const KOMMA = window.Texte.sprache() === "en" ? "." : ",";

  let daten = { ordner: [], ordner_geaendert: {}, dateien: [], papierkorb: [], eingang: "Eingang", max_tiefe: 8,
    version: -1 };
  let kinder = new Map();      // Ordnerpfad -> { ordner: [Pfade], dateien: [Dateien] }
  let alle = new Map();        // Schlüssel -> Eintrag (Ordner, Dateien, Papierkorb)
  let ort = "";                // Ordnerpfad ("" = Dateien selbst), KORB oder ZULETZT
  let suche = "";              // Suchbegriff: dann Ergebnisse aus allen Ordnern
  const zurueckStapel = [], vorStapel = [];   // Orte davor und danach; der Verlauf der Seite zählt mit (popstate)
  let gewaehlt = new Set();    // Schlüssel der gewählten Einträge
  let anker = null;            // Anfang eines Bereichs (Umschalt)
  let cursor = null;           // Eintrag der Tastatur
  let ansicht = "liste";       // oder "raster" (Symbole)
  const sortierungen = { ordner: { nach: "name", auf: true }, suche: { nach: "name", auf: true },
    zuletzt: { nach: "geaendert", auf: false }, korb: { nach: "zeit", auf: false } };
  const offen = new Set();     // aufgeklappte Ordner im Baum
  let ablage = null;           // Ausschneiden/Kopieren: { schneiden, eintraege, keys }
  let letzteAuswahl = null;    // zuletzt von der Suche gemeldete Auswahl
  let eintraege = [];          // sichtbare Einträge in ihrer Reihenfolge
  let letzterKlick = { key: "", zeit: 0 };
  let umbenennen = null;       // laufendes Umbenennen oder neuer Ordner: { key, feld, ende }
  let zug = null;              // Ziehen: { e, liste, x, y, id, geist, ziel } (unten)
  let nachZug = false;         // Daten kamen während des Zugs: danach zeichnen
  let gezogen = false;         // der letzte Druck wurde ein Zug: sein click wählt nichts
  let vorschauKey = "", blobUrl = null;
  const liste = $("liste");

  // --- Helfer -------------------------------------------------------------------
  function el(tag, props, kinderListe) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinderListe || []).forEach((k) => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k));
    return e;
  }
  const SVG_NS = "http://www.w3.org/2000/svg";
  const SYMBOLE = {
    zuletzt: "M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z",
    dateien: "M4 11l8-6 8 6v8a1 1 0 0 1-1 1h-4v-6H9v6H5a1 1 0 0 1-1-1z",
    korb: "M4 7h16M9 7V5h6v2M6 7l1 12a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1l1-12M10 11v6M14 11v6",
    ordner: "M3 7.5A1.5 1.5 0 0 1 4.5 6h4.4l2 2h8.6A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z",
    ordner_voll: "M2.5 6.5a2 2 0 0 1 2-2h4.6a2 2 0 0 1 1.4.6l1.4 1.4h7.6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2z",
    eingang: "M12 4v9M8 9.5l4 4 4-4M4 14v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
    pfeil: "M9 6l6 6-6 6",
    zurueck: "M15 5l-7 7 7 7",
    vor: "M9 5l7 7-7 7",
    liste: "M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01",
    raster: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
    menue: "M4 6h16M4 12h16M4 18h16",
    neuer_ordner: "M3 7.5A1.5 1.5 0 0 1 4.5 6h4.4l2 2h8.6A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5zM12 11v5M9.5 13.5h5",
    oeffnen: "M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5",
    stift: "M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4",
    kopieren: "M9 9h11v11H9zM5 15H4V4h11v1",
    verschieben: "M3 7.5A1.5 1.5 0 0 1 4.5 6h4.4l2 2h8.6A1.5 1.5 0 0 1 21 9.5v8a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5zM9 13.5h6M12.5 11l2.5 2.5-2.5 2.5",
    schliessen: "M6 6l12 12M18 6L6 18",
    filter: "M4 5h16l-6 8v5l-4 2v-7z",
    wiederherstellen: "M9 14l-5-5 5-5M4 9h10a6 6 0 0 1 0 12h-3",
  };
  function svg(name, voll) {
    const s = document.createElementNS(SVG_NS, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    if (voll) s.setAttribute("class", "voll");
    const p = document.createElementNS(SVG_NS, "path");
    p.setAttribute("d", SYMBOLE[name]);
    s.appendChild(p);
    return s;
  }

  async function api(method, pfad, body) {
    const h = { "X-OneHumanity-Token": token };
    if (body !== undefined) h["Content-Type"] = "application/json";
    const r = await fetch(pfad, { method, headers: h, body: body === undefined ? undefined : JSON.stringify(body) });
    const ctype = r.headers.get("Content-Type") || "";
    if (!ctype.startsWith("application/json")) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.blob();
    }
    const d = await r.json();
    if (!r.ok) throw new Error((d.error && d.error.message) || "HTTP " + r.status);
    return d;
  }
  const befehl = (name, args) => api("POST", "/api/befehle/" + name, args || {});

  let meldTimer = 0;
  function melden(text) {
    const m = $("meldung");
    m.textContent = text;
    m.classList.add("sichtbar");
    clearTimeout(meldTimer);
    meldTimer = setTimeout(() => m.classList.remove("sichtbar"), 4000);
  }
  async function tun(f) {
    try { return await f(); } catch (e) { melden(e.message); return undefined; }
  }
  // Mehrere Einträge der Reihe nach; Fehler sammeln und einmal melden. Rückgabe: Ergebnisse der geglückten.
  async function jeder(liste, f, verb) {
    const ok = [];
    let fehler = null, n = 0;
    for (const e of liste) {
      try { ok.push(await f(e)); } catch (err) { n += 1; fehler = fehler || err.message; }
    }
    if (n) melden(liste.length === 1 ? fehler : T("f.nicht", { n: n, m: liste.length, verb: T(verb), fehler: fehler }));
    return ok;
  }

  const eltern = (p) => { const i = p.lastIndexOf("/"); return i < 0 ? "" : p.slice(0, i); };
  const letzter = (p) => p.slice(p.lastIndexOf("/") + 1);
  const verbinden = (a, b) => (a ? a + "/" + b : b);
  const tiefe = (p) => (p ? p.split("/").length : 0);
  const liegtIn = (p, a) => p === a || p.startsWith(a + "/");        // p ist a oder liegt darin
  const ortText = (p) => (p === "" ? T("f.dateien") : p.split("/").join(" › "));
  const normal = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLocaleLowerCase("de");
  const kannOeffnen = (d) => (daten.oeffnen || ANSICHT_TYPEN).includes(d.typ);

  function kuerzel(name) {
    const i = name.lastIndexOf(".");
    return i > 0 ? name.slice(i + 1, i + 5).toUpperCase() : "";
  }
  function datum(sek) {
    if (!sek) return "";
    const d = new Date(sek * 1000), jetzt = new Date();
    const zeit = d.toLocaleTimeString(window.Texte.locale(), { hour: "2-digit", minute: "2-digit" });
    const tag = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
    const diff = Math.round((tag(jetzt) - tag(d)) / 86400000);
    if (diff === 0) return T("f.heute", { zeit: zeit });
    if (diff === 1) return T("f.gestern", { zeit: zeit });
    return d.toLocaleDateString(window.Texte.locale(), { day: "2-digit", month: "2-digit", year: "numeric" }) + ", " + zeit;
  }
  function groesse(b) {
    if (b < 1000) return b + " B";
    if (b < 1e6) return (b / 1e3).toFixed(b < 1e4 ? 1 : 0).replace(".", KOMMA) + " KB";
    if (b < 1e9) return (b / 1e6).toFixed(1).replace(".", KOMMA) + " MB";
    return (b / 1e9).toFixed(1).replace(".", KOMMA) + " GB";
  }
  const objekte = (n) => (n === 1 ? T("f.objekt_1") : T("f.objekte", { n: n }));
  function restTage(sek) {
    const t = Math.max(0, Math.ceil((sek * 1000 - Date.now()) / 86400000));
    return t <= 1 ? T("f.morgen") : T("f.in_tagen", { n: t });
  }

  // --- Daten ---------------------------------------------------------------------
  const dateiKey = (d) => "d:" + d.ordner + "/" + d.name;
  function indexBauen() {
    kinder = new Map();
    const fach = (p) => {
      let k = kinder.get(p);
      if (!k) { k = { ordner: [], dateien: [] }; kinder.set(p, k); }
      return k;
    };
    fach("");
    daten.ordner.forEach((p) => { fach(p); fach(eltern(p)).ordner.push(p); });
    daten.dateien.forEach((d) => fach(d.ordner).dateien.push(d));
    alle = new Map();
    daten.ordner.forEach((p) => {
      const k = kinder.get(p);
      alle.set("o:" + p, { art: "ordner", key: "o:" + p, pfad: p, ordner: eltern(p), name: letzter(p),
        anzeige: letzter(p), typ: "ordner", geaendert: (daten.ordner_geaendert || {})[p] || 0, groesse: 0,
        inhalt: k.ordner.length + k.dateien.length });
    });
    daten.dateien.forEach((d) => alle.set(dateiKey(d), Object.assign({ art: "datei", key: dateiKey(d) }, d)));
    // Papierkorb: "art" des Daemons (datei/ordner) heißt hier "war"; art ist "korb"
    daten.papierkorb.forEach((d) => alle.set("k:" + d.kennung, Object.assign({}, d, { art: "korb", war: d.art,
      key: "k:" + d.kennung, groesse: 0, geaendert: 0 })));
  }
  const istOrdner = (p) => p === "" || kinder.has(p);
  // Ordner, Dateien und der Eingang selbst nicht: umbenennen, verschieben, löschen
  const aenderbar = (e) => e.art === "datei" || (e.art === "ordner" && e.pfad !== daten.eingang);

  function artDerAnsicht() {
    return suche ? "suche" : ort === KORB ? "korb" : ort === ZULETZT ? "zuletzt" : "ordner";
  }
  function sichtbare() {
    const a = artDerAnsicht();
    let l;
    if (a === "suche") {
      const s = normal(suche);
      l = [];
      alle.forEach((e) => { if (e.art !== "korb" && normal(e.name).includes(s)) l.push(e); });
    } else if (a === "korb") {
      l = daten.papierkorb.map((d) => alle.get("k:" + d.kennung));
    } else if (a === "zuletzt") {
      l = daten.dateien.slice(0, ZULETZT_ANZAHL).map((d) => alle.get(dateiKey(d)));   // neueste zuerst
    } else {
      const k = kinder.get(ort) || { ordner: [], dateien: [] };
      l = k.ordner.map((p) => alle.get("o:" + p)).concat(k.dateien.map((d) => alle.get(dateiKey(d))));
    }
    l = l.filter(Boolean);
    if (!alleTypen) l = l.filter((e) => e.art === "ordner" || wahl.endungen.includes(endungVon(e.name)));
    return sortieren(l, sortierungen[a], a !== "korb");
  }
  function endungVon(name) {
    const i = name.lastIndexOf(".");
    return i > 0 ? name.slice(i).toLowerCase() : "";
  }
  function sortieren(l, s, ordnerZuerst) {
    const f = s.auf ? 1 : -1;
    const opt = { sensitivity: "base", numeric: true };
    const nachName = (a, b) => a.anzeige.localeCompare(b.anzeige, "de", opt) || a.name.localeCompare(b.name);
    return l.slice().sort((a, b) => {
      if (ordnerZuerst && (a.art === "ordner") !== (b.art === "ordner")) return a.art === "ordner" ? -1 : 1;
      let c = 0;
      if (s.nach === "name") c = nachName(a, b);
      else if (s.nach === "ort") c = ortText(a.ordner).localeCompare(ortText(b.ordner), "de", opt);
      else if (s.nach === "groesse") c = (a.art === "ordner" ? a.inhalt : a.groesse) - (b.art === "ordner" ? b.inhalt : b.groesse);
      else c = (a[s.nach] || 0) - (b[s.nach] || 0);
      return f * c || nachName(a, b);
    });
  }
  const auswahl = () => eintraege.filter((e) => gewaehlt.has(e.key));

  // --- Navigation ----------------------------------------------------------------
  function gehe(ziel, opt) {
    opt = opt || {};
    if (ziel === ort && !suche) {                          // schon hier: nur die Auswahl
      schliesseSeite();
      if (opt.waehle) {
        gewaehlt = new Set(opt.waehle);
        anker = cursor = opt.waehle[0];
        zeichneAuswahl();
        zeileZeigen(opt.waehle[0]);
      }
      return;
    }
    if (!opt.ohneVerlauf) {
      zurueckStapel.push(ort);
      vorStapel.length = 0;
      history.pushState({ schritt: zurueckStapel.length }, "");
    }
    ort = ziel;
    suche = "";
    $("filter").value = "";
    gewaehlt = new Set(opt.waehle || []);
    anker = cursor = (opt.waehle || [])[0] || null;
    if (ziel !== KORB && ziel !== ZULETZT) {
      for (let p = ziel; p; p = eltern(p)) offen.add(p);   // im Baum sichtbar, mit seinen Unterordnern
    }
    schliesseSeite();
    render();
    $("liste").scrollTop = 0;
    if (opt.waehle) zeileZeigen(opt.waehle[0]);
  }
  // Zurück und Vor gehen über den Verlauf der Seite. cog fängt Alt+Pfeil links/rechts selbst ab und geht im Verlauf
  // (die Seite sieht die Tasten nie): So wirken die Tasten, die Knöpfe und der Verlauf gleich. Jeder Eintrag kennt
  // seinen Schritt (Länge des Zurück-Stapels); popstate geht so viele Schritte, wie der Verlauf gesprungen ist.
  function zurueck() {
    if (zurueckStapel.length) history.back();
  }
  function vor() {
    if (vorStapel.length) history.forward();
  }
  window.addEventListener("popstate", (e) => {
    const ziel = e.state && typeof e.state.schritt === "number" ? e.state.schritt : 0;
    let jetzt = ort, bewegt = false;
    while (zurueckStapel.length > ziel) { vorStapel.push(jetzt); jetzt = zurueckStapel.pop(); bewegt = true; }
    while (zurueckStapel.length < ziel && vorStapel.length) { zurueckStapel.push(jetzt); jetzt = vorStapel.pop(); bewegt = true; }
    if (bewegt) gehe(jetzt, { ohneVerlauf: true });
  });
  function hoch() {
    if (suche || ort === KORB || ort === ZULETZT || ort === "") return;
    gehe(eltern(ort), { waehle: ["o:" + ort] });
  }
  function schliesseSeite() { document.body.classList.remove("seite-offen"); }

  // --- Zeichnen --------------------------------------------------------------------
  function render() {
    if (zug && zug.geist) { nachZug = true; return; }   // während des Ziehens nicht (das Ziel bliebe ohne Zeile)
    if (ort !== KORB && ort !== ZULETZT && !istOrdner(ort)) {
      let p = ort;
      while (p && !istOrdner(p)) p = eltern(p);          // Ordner gibt es nicht mehr: der nächste darüber
      ort = p;
    }
    zeichneSeite();
    zeichneKopf();
    zeichneSpalten();
    zeichneListe();
    zeichneAuswahl();
  }

  function zeichneSeite() {
    const orte = $("orte");
    orte.replaceChildren(ortZeile(ZULETZT, T("f.zuletzt"), "zuletzt"), ortZeile("", T("f.dateien"), "dateien"));
    if (!WAHL) orte.appendChild(ortZeile(KORB, T("f.korb"), "korb", daten.papierkorb.length));
    const baum = $("baum");
    baum.replaceChildren();
    (kinder.get("") || { ordner: [] }).ordner.forEach((p) => baumZeile(baum, p, 0));
  }
  function ortZeile(wert, titel, sym, zahl) {
    const li = el("li", { className: wert === KORB ? "korb" : "" }, [svg(sym), el("span", { className: "n" }, [titel])]);
    if (zahl) li.appendChild(el("span", { className: "zahl" }, [String(zahl)]));
    if (wert === KORB) li.dataset.korb = "1";               // Ziel beim Ziehen (ein Ordner darf "papierkorb" heißen)
    else if (wert !== ZULETZT) li.dataset.ordner = wert;    // "" = Dateien selbst
    li.dataset.ort = wert === KORB ? "papierkorb" : wert === ZULETZT ? "zuletzt" : "dateien";
    if (!suche && ort === wert) li.setAttribute("aria-current", "true");
    li.addEventListener("click", () => gehe(wert));
    if (wert === "") li.addEventListener("contextmenu", (e) => { e.preventDefault(); menueOrdner(e, ""); });
    return li;
  }
  function baumZeile(ul, p, stufe) {
    const k = kinder.get(p);
    const hat = !!k && k.ordner.length > 0;
    const auf = hat && offen.has(p);
    const pfeil = el("span", { className: "auf" + (auf ? " offen" : "") + (hat ? "" : " ohne") }, [svg("pfeil")]);
    const li = el("li", {}, [pfeil, svg(p === daten.eingang ? "eingang" : "ordner"),
      el("span", { className: "n" }, [letzter(p)])]);
    li.style.paddingLeft = (6 + stufe * 14) + "px";
    li.dataset.ordner = p;                                  // Ziel beim Ziehen
    li.title = ortText(p);
    if (!suche && ort === p) li.setAttribute("aria-current", "true");
    pfeil.addEventListener("click", (e) => {
      e.stopPropagation();
      if (offen.has(p)) offen.delete(p); else offen.add(p);
      zeichneSeite();
    });
    li.addEventListener("click", () => gehe(p));
    li.addEventListener("contextmenu", (e) => { e.preventDefault(); menueOrdner(e, p); });
    ul.appendChild(li);
    if (auf) k.ordner.forEach((q) => baumZeile(ul, q, stufe + 1));
  }

  function zeichneKopf() {
    const pfad = $("pfad");
    pfad.replaceChildren();
    const a = artDerAnsicht();
    const teil = (titel, wert) => {
      const b = el("button", { type: "button" }, [el("span", {}, [titel])]);
      if (wert !== null) {
        b.dataset.ordner = wert;                            // Ziel beim Ziehen
        b.addEventListener("click", () => gehe(wert));
      }
      pfad.appendChild(b);
    };
    if (a === "suche") teil(T("f.suche_alle"), null);
    else if (a === "korb") teil(T("f.korb"), null);
    else if (a === "zuletzt") teil(T("f.zuletzt"), null);
    else {
      teil(T("f.dateien"), "");
      let p = "";
      ort.split("/").filter(Boolean).forEach((t) => {
        p = verbinden(p, t);
        pfad.appendChild(el("span", { className: "trenn", ariaHidden: "true" }, ["›"]));
        teil(t, p);
      });
    }
    $("zurueck").disabled = !zurueckStapel.length;
    $("vor").disabled = !vorStapel.length;
    $("als-liste").setAttribute("aria-pressed", String(ansicht === "liste"));
    $("als-raster").setAttribute("aria-pressed", String(ansicht === "raster"));
  }

  const SPALTEN = {
    ordner: [["name", T("f.name"), ""], ["geaendert", T("f.geaendert"), ""], ["groesse", T("f.groesse"), "groesse rechts"]],
    suche: [["name", T("f.name"), ""], ["ort", T("f.ort"), "ort"], ["geaendert", T("f.geaendert"), ""],
      ["groesse", T("f.groesse"), "groesse rechts"]],
    korb: [["name", T("f.name"), ""], ["ort", T("f.urspruenglich"), "ort"], ["zeit", T("f.geloescht"), ""],
      [null, T("f.endgueltig_weg"), "groesse rechts"]],
  };
  SPALTEN.zuletzt = SPALTEN.suche;
  function zeichneSpalten() {
    const a = artDerAnsicht(), s = sortierungen[a];
    const sp = $("spalten");
    sp.replaceChildren(el("span"));
    SPALTEN[a].forEach(([nach, titel, cls]) => {
      if (!nach) { sp.appendChild(el("span", { className: "m " + cls }, [titel])); return; }
      const b = el("button", { type: "button", className: cls + (s.nach === nach ? " an" + (s.auf ? " auf" : "") : "") }, [titel]);
      b.addEventListener("click", () => {
        if (s.nach === nach) s.auf = !s.auf;
        else { s.nach = nach; s.auf = nach === "name" || nach === "ort"; }
        zeichneSpalten();
        zeichneListe();
        zeichneAuswahl();
      });
      sp.appendChild(b);
    });
  }

  function symbol(e) {
    if (e.typ === "ordner") return svg("ordner_voll", true);
    return el("span", { className: "typ " + e.typ }, [kuerzel(e.name) || "•"]);
  }
  function zeichneListe() {
    const ul = $("liste"), a = artDerAnsicht();
    ul.classList.toggle("raster", ansicht === "raster");
    $("flaeche").classList.toggle("mit-ort", a !== "ordner");
    $("spalten").hidden = ansicht === "raster";
    eintraege = sichtbare();
    ul.replaceChildren();
    if (!eintraege.length) {
      const [titel, text] = a === "suche" ? [T("f.nichts"), T("f.kein_name", { q: suche })]
        : a === "korb" ? [T("f.korb_leer"), ""]
          : a === "zuletzt" ? [T("f.keine_dateien"), ""]
            : [T("f.ordner_leer"), T("f.ordner_leer_text")];
      ul.appendChild(el("li", { className: "leer" }, [el("b", {}, [titel]), text]));
      return;
    }
    const geschnitten = ablage && ablage.schneiden ? ablage.keys : null;
    eintraege.forEach((e) => {
      const li = el("li", { className: e.typ === "ordner" ? "ordner" : "" }, [symbol(e), el("span", { className: "n" }, [e.anzeige])]);
      li.dataset.key = e.key;
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", "false");
      if (a !== "ordner") li.appendChild(el("span", { className: "m ort" }, [ortText(e.ordner)]));
      if (a === "korb") {
        li.appendChild(el("span", { className: "m" }, [datum(e.zeit)]));
        li.appendChild(el("span", { className: "m groesse rechts" }, [restTage(e.endgueltig_am)]));
      } else {
        li.appendChild(el("span", { className: "m" }, [datum(e.geaendert)]));
        li.appendChild(el("span", { className: "m groesse rechts" },
          [e.art === "ordner" ? objekte(e.inhalt) : groesse(e.groesse)]));
      }
      if (e.art === "ordner") li.dataset.ordner = e.pfad;   // Ziel beim Ziehen
      li.title = e.art === "datei" ? e.name : e.anzeige;
      if (geschnitten && geschnitten.has(e.key)) li.classList.add("ausgeschnitten");
      ul.appendChild(li);
    });
    if (ansicht === "raster") bildchenLaden();
  }
  const zeileVon = (t) => (t && t.closest ? t.closest("#liste li[data-key]") : null);
  function zeileZu(key) {
    return Array.prototype.find.call($("liste").children, (li) => li.dataset.key === key) || null;
  }
  function zeileZeigen(key) {
    const li = key ? zeileZu(key) : null;
    if (li) li.scrollIntoView({ block: "nearest" });
  }

  function zeichneAuswahl() {
    Array.prototype.forEach.call($("liste").children, (li) => {
      if (!li.dataset.key) return;
      li.setAttribute("aria-selected", String(gewaehlt.has(li.dataset.key)));
      li.classList.toggle("cursor", li.dataset.key === cursor);
    });
    zeichneWerkzeuge();
    zeichneVorschau();
  }

  // --- Aktionen (Leiste über der Liste) -------------------------------------------
  function knopf(sym, wort, f, opt) {
    opt = opt || {};
    const b = el("button", { type: "button", className: opt.gefahr ? "gefahr" : "", title: opt.titel || wort },
      [svg(sym), el("span", { className: "wort" }, [wort])]);
    b.dataset.aktion = sym;
    b.disabled = !!opt.aus;
    b.addEventListener("click", f);
    return b;
  }
  function zeichneWerkzeuge() {
    if (WAHL) { zeichneWahl(); return; }
    const w = $("werkzeuge"), a = artDerAnsicht(), sel = auswahl();
    w.replaceChildren();
    const k = (sym, wort, f, opt) => w.appendChild(knopf(sym, wort, f, opt));
    const zahl = () => el("span", { className: "zahl" },
      [sel.length ? T("f.von_ausgewaehlt", { n: sel.length, m: eintraege.length }) : objekte(eintraege.length)]);
    if (a === "korb") {
      if (sel.length) {
        k("wiederherstellen", T("f.wiederherstellen"), () => wiederherstellen(auswahl()));
        k("korb", T("f.endgueltig_p"), () => endgueltig(auswahl()), { gefahr: true });
      } else {
        w.appendChild(el("span", { className: "hinweis" }, [T("f.korb_hinweis")]));
      }
      w.appendChild(el("span", { className: "raum" }));
      w.appendChild(zahl());
      k("korb", T("f.leeren_p"), leeren, { gefahr: true, aus: !daten.papierkorb.length });
      fokusZurueck();
      return;
    }
    if (a === "ordner") {
      const zuTief = tiefe(ort) >= daten.max_tiefe;
      k("neuer_ordner", T("f.neuer_ordner"), neuerOrdner,
        { aus: zuTief, titel: zuTief ? T("f.max_ebenen", { n: daten.max_tiefe }) : T("f.neuer_ordner_taste") });
    }
    if (sel.length) {
      const alleAenderbar = sel.every(aenderbar);
      if (sel.length === 1) k("oeffnen", T("f.oeffnen"), () => oeffnen(sel[0]));
      if (sel.length === 1 && alleAenderbar) k("stift", T("f.umbenennen"), () => umbenennenStart(sel[0].key), { titel: T("f.umbenennen_taste") });
      k("kopieren", T("f.kopieren_nach"), () => zielWaehlen("kopieren", auswahl()));
      if (alleAenderbar) k("verschieben", T("f.verschieben_nach"), () => zielWaehlen("verschieben", auswahl()));
      if (a !== "ordner" && sel.length === 1) k("ordner", T("f.im_ordner"), () => imOrdnerZeigen(sel[0]));
      if (alleAenderbar) k("korb", T("f.in_korb"), () => inDenKorb(auswahl()), { titel: T("f.in_korb_taste") });
    }
    w.appendChild(el("span", { className: "raum" }));
    w.appendChild(zahl());
    fokusZurueck();
  }
  // Dateiauswahl: wer fragt, Filter, Abbrechen und Öffnen. Öffnen gibt die gewählten Dateien zurück (bei
  // Einzelauswahl genau eine); ist genau ein Ordner gewählt, geht es hinein.
  function zeichneWahl() {
    const w = $("werkzeuge"), sel = auswahl(), dateien = sel.filter((e) => e.art !== "ordner");
    const ordner = sel.length === 1 && sel[0].art === "ordner";
    const gueltig = ordner || (dateien.length > 0 && dateien.length === sel.length &&
      (wahl.mehrfach || dateien.length === 1));
    w.replaceChildren();
    const n1 = wahl.mehrfach ? "n" : "1";
    w.appendChild(el("span", { className: "hinweis fuer", title: wahl.fuer },        // bleibt auch schmal (CSS)
      [wahl.fuer ? T("f.wahl_fuer_" + n1, { fuer: wahl.fuer }) : T("f.wahl_" + n1)]));
    w.appendChild(el("span", { className: "raum" }));
    if (sel.length) w.appendChild(el("span", { className: "zahl" }, [T("f.ausgewaehlt", { n: sel.length })]));
    if (wahl.endungen.length) {
      w.appendChild(knopf("filter", T(alleTypen ? "f.nur_passende" : "f.alle_dateien"), () => { alleTypen = !alleTypen; render(); },
        { titel: alleTypen ? T("f.nur_passende_titel", { endungen: wahl.endungen.join(" ") }) : T("f.alle_dateien_titel") }));
    }
    const ab = knopf("schliessen", T("f.abbrechen"), abbrechen, { titel: T("f.abbrechen_taste") });
    ab.classList.add("wahl");
    w.appendChild(ab);
    const ok = knopf("oeffnen", T("f.oeffnen"), () => (ordner ? gehe(sel[0].pfad) : waehlen(sel)),
      { aus: !gueltig || wahlLaeuft, titel: T(wahl.mehrfach ? "f.oeffnen_mehrere" : "f.oeffnen_taste") });
    ok.classList.add("haupt", "wahl");
    w.appendChild(ok);
    fokusZurueck();
  }
  async function waehlen(liste) {
    const dateien = (liste || []).filter((e) => e && e.art !== "ordner" && e.art !== "korb");
    if (wahlLaeuft || !dateien.length || dateien.length !== liste.length) return;
    if (!wahl.mehrfach && dateien.length !== 1) { melden(T("f.nur_eine")); return; }
    wahlLaeuft = true;
    zeichneWerkzeuge();
    const r = await tun(() => befehl("dateiwahl.waehlen",
      { anfrage: wahl.anfrage, dateien: dateien.map((e) => verbinden(e.ordner, e.name)).join("\n") }));
    if (r === undefined) { wahlLaeuft = false; zeichneWerkzeuge(); }    // Fehler gemeldet, die Auswahl bleibt offen
  }
  function abbrechen() {
    tun(() => befehl("dateiwahl.abbrechen", { anfrage: wahl.anfrage }));
  }

  // Ein Knopf der Leiste hatte den Fokus und ist neu gezeichnet: zurück auf die Liste (sonst bliebe die Auswahl blass)
  function fokusZurueck() {
    if (document.activeElement === document.body && !umbenennen && $("dialog-hg").hidden && $("menue").hidden &&
        $("blick-hg").hidden) liste.focus({ preventScroll: true });
  }

  function oeffnen(e) {
    if (!e || e.art === "korb") return;
    if (WAHL && e.art !== "ordner") { waehlen([e]); return; }     // Doppelklick in der Auswahl: diese Datei
    if (e.art === "ordner") { gehe(e.pfad); return; }
    // in einer eigenen Kachel daneben: Ansicht oder die App aus Einstellungen → Dateien; sonst sagt der Daemon, was fehlt
    tun(() => befehl("datei.oeffnen", { ordner: e.ordner, name: e.name }));
  }
  function imOrdnerZeigen(e) {
    gehe(e.ordner, { waehle: [e.key] });
  }
  const ausDaten = (e) => (e.art === "ordner" ? { ordner: e.pfad } : { ordner: e.ordner, name: e.name });

  async function inDenKorb(liste) {
    liste = liste.filter(aenderbar);
    if (!liste.length) return;
    await jeder(liste, (e) => (e.art === "ordner" ? befehl("ordner.loeschen", { ordner: e.pfad })
      : befehl("datei.loeschen", { ordner: e.ordner, name: e.name })), "f.v_geloescht");
    gewaehlt = new Set();
    zeichneAuswahl();
  }
  async function wiederherstellen(liste) {
    const r = await jeder(liste, (e) => befehl("datei.wiederherstellen", { kennung: e.kennung }), "f.v_wiederhergestellt");
    if (liste.length === 1 && r.length === 1) {
      const z = r[0].ergebnis;                               // gleich dorthin, wo es jetzt liegt
      if (z.art === "ordner") gehe(eltern(z.ordner), { waehle: ["o:" + z.ordner] });
      else gehe(z.ordner, { waehle: ["d:" + z.ordner + "/" + z.name] });
    }
  }
  async function endgueltig(liste) {
    if (!liste.length) return;
    const ok = await frage(T("f.weg_frage"),
      liste.length === 1 ? T("f.weg_1", { name: liste[0].anzeige }) : T("f.weg_n", { n: liste.length }), T("f.endgueltig"));
    if (!ok) return;
    await jeder(liste, (e) => befehl("papierkorb.entfernen", { kennung: e.kennung }), "f.v_geloescht");
    gewaehlt = new Set();
    zeichneAuswahl();
  }
  async function leeren() {
    const n = daten.papierkorb.length;
    if (!n) return;
    // Ein einzelner Eintrag mit Namen, wie beim endgültigen Löschen (bis 21.12. „Der Eintrag wird …“, Befund C6)
    const eins = daten.papierkorb[0];
    const ok = await frage(T("f.leeren_frage"), n === 1 ? T("f.weg_1", { name: eins.anzeige || eins.name })
      : T("f.weg_alle", { n: n }), T("f.leeren"));
    if (ok) await tun(() => befehl("papierkorb.leeren"));
  }

  // Kopieren oder verschieben in einen Ordner. Ergebnis: neue Schlüssel (zum Wählen).
  async function bewegen(wie, liste, ziel) {
    if (wie === "verschieben") liste = liste.filter((e) => aenderbar(e) && e.ordner !== ziel);
    if (!liste.length) return [];
    const r = await jeder(liste, (e) => {
      if (e.art === "ordner") {
        return wie === "kopieren" ? befehl("ordner.kopieren", { ordner: e.pfad, ziel })
          : befehl("ordner.verschieben", { ordner: e.pfad, ziel });
      }
      return wie === "kopieren" ? befehl("datei.kopieren", { ordner: e.ordner, name: e.name, ziel })
        : befehl("datei.verschieben", { ordner: e.ordner, name: e.name, ziel });
    }, wie === "kopieren" ? "f.v_kopiert" : "f.v_verschoben");
    if (ziel !== ort) angekommen(ziel);
    return r.map(neuerKey);
  }
  // Schlüssel eines Ergebnisses: {ordner, name} ist eine Datei, {ordner} allein ein Ordner
  const neuerKey = (x) => (x.ergebnis.name !== undefined ? "d:" + x.ergebnis.ordner + "/" + x.ergebnis.name
    : "o:" + x.ergebnis.ordner);
  // Kurzes Aufleuchten des Zielordners in der Seitenleiste statt einer Meldung
  function angekommen(ziel) {
    let neu = false;
    for (let p = eltern(ziel); p; p = eltern(p)) if (!offen.has(p)) { offen.add(p); neu = true; }
    if (neu && !(zug && zug.geist)) zeichneSeite();
    const li = document.querySelector('#seite li[data-ordner="' + CSS.escape(ziel) + '"]');
    if (!li) return;
    li.classList.remove("angekommen");
    void li.offsetWidth;
    li.classList.add("angekommen");
    setTimeout(() => li.classList.remove("angekommen"), 1000);
  }

  // --- Ausschneiden, Kopieren, Einfügen (nur in dieser Kachel) --------------------------
  function merken(schneiden) {
    const sel = auswahl().filter((e) => e.art !== "korb" && (!schneiden || aenderbar(e)));
    if (!sel.length) return;
    ablage = { schneiden, eintraege: sel, keys: new Set(sel.map((e) => e.key)) };
    zeichneListe();
    zeichneAuswahl();
  }
  async function einfuegen() {
    if (!ablage || artDerAnsicht() !== "ordner") return;
    const a = ablage;
    if (a.schneiden) ablage = null;
    const keys = await bewegen(a.schneiden ? "verschieben" : "kopieren", a.eintraege, ort);
    gewaehlt = new Set(keys);
    anker = cursor = keys[0] || null;
    render();
  }

  // --- Neuer Ordner und Umbenennen in der Zeile ------------------------------------------
  function freierName(basis) {
    const k = kinder.get(ort) || { ordner: [], dateien: [] };
    const belegt = new Set(k.ordner.map(letzter).concat(k.dateien.map((d) => d.name)).map((n) => n.toLocaleLowerCase()));
    if (!belegt.has(basis.toLocaleLowerCase())) return basis;
    for (let i = 2; ; i++) if (!belegt.has((basis + " " + i).toLocaleLowerCase())) return basis + " " + i;
  }
  function feldIn(li, wert, auswahlEnde, speichern) {
    const n = li.querySelector(".n");
    const feld = el("input", { className: "umbenennen", value: wert, spellcheck: false });
    feld.setAttribute("aria-label", T("f.name"));
    n.replaceChildren(feld);
    feld.focus();
    feld.setSelectionRange(0, auswahlEnde);
    let fertig = false;
    const ende = (ok) => {
      if (fertig) return;
      fertig = true;
      umbenennen = null;
      const neu = feld.value.trim();
      speichern(ok && neu ? neu : null);
    };
    feld.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter") { e.preventDefault(); ende(true); }
      if (e.key === "Escape") { e.preventDefault(); ende(false); }
    });
    feld.addEventListener("blur", () => ende(true));
    feld.addEventListener("pointerdown", (e) => e.stopPropagation());
    umbenennen = { feld, ende };
  }
  function neuerOrdner() {
    if (artDerAnsicht() !== "ordner" || tiefe(ort) >= daten.max_tiefe) return;
    const ul = $("liste");
    if (ul.firstChild && ul.firstChild.classList.contains("leer")) ul.replaceChildren();
    // Wie im Finder ist gleich der neue Ordner gewählt, solange sein Name entsteht. Die vorige Auswahl kommt nur
    // zurück, wenn er nicht entsteht (Esc, leerer Name, Fehler). Bis 21.12. blieb sie dabei blau (PLAN.md 3zg).
    const vorher = { gewaehlt: gewaehlt, anker: anker, cursor: cursor };
    gewaehlt = new Set();
    anker = cursor = null;
    zeichneAuswahl();
    const li = el("li", { className: "ordner neu" }, [svg("ordner_voll", true), el("span", { className: "n" }),
      el("span", { className: "m" }), el("span", { className: "m groesse rechts" })]);
    li.setAttribute("aria-selected", "true");
    ul.insertBefore(li, ul.firstChild);
    li.scrollIntoView({ block: "nearest" });
    const vorschlag = freierName(T("f.neuer_ordner"));
    const hier = ort;
    const zurueck = () => {          // ohne Einträge, die es inzwischen nicht mehr gibt (wie in schleife)
      gewaehlt = new Set(Array.from(vorher.gewaehlt).filter((k) => alle.has(k)));
      anker = vorher.anker;
      cursor = vorher.cursor;
    };
    feldIn(li, vorschlag, vorschlag.length, async (name) => {
      li.remove();
      // Fokus wieder in die Liste wie nach dem Umbenennen: Pfeiltasten gehen weiter, die Auswahl bleibt blau
      if (!name) { zurueck(); render(); $("liste").focus({ preventScroll: true }); return; }
      const r = await tun(() => befehl("ordner.anlegen", { name: verbinden(hier, name) }));
      if (r && ort === hier) {
        gewaehlt = new Set(["o:" + r.ergebnis.ordner]);
        anker = cursor = "o:" + r.ergebnis.ordner;
      } else if (!r && ort === hier) {
        zurueck();
      }
      render();
      $("liste").focus({ preventScroll: true });
    });
  }
  function umbenennenStart(key) {
    const e = alle.get(key);
    if (!e || !aenderbar(e)) return;
    const li = zeileZu(key);
    if (!li) { gehe(e.ordner, { waehle: [key] }); setTimeout(() => umbenennenStart(key), 0); return; }
    li.scrollIntoView({ block: "nearest" });
    // Dateien: nur der Name ohne Endung (die bleibt); Ordner: der ganze Name
    feldIn(li, e.anzeige, e.anzeige.length, async (neu) => {
      if (neu && neu !== e.anzeige) {
        const r = await tun(() => (e.art === "ordner" ? befehl("ordner.umbenennen", { ordner: e.pfad, neu })
          : befehl("datei.umbenennen", { ordner: e.ordner, name: e.name, neu })));
        if (r) {
          const z = r.ergebnis;
          const k = e.art === "ordner" ? "o:" + z.ordner : "d:" + z.ordner + "/" + z.name;
          if (e.art === "ordner") {   // Verlauf und Baum zeigen auf den neuen Pfad
            const um = (p) => (liegtIn(p, e.pfad) ? z.ordner + p.slice(e.pfad.length) : p);
            [zurueckStapel, vorStapel].forEach((s) => s.forEach((p, i) => { s[i] = um(p); }));
            if (offen.delete(e.pfad)) offen.add(z.ordner);
          }
          gewaehlt = new Set([k]);
          anker = cursor = k;
        }
      }
      render();
      $("liste").focus({ preventScroll: true });
    });
  }

  // --- Vorschau rechts -------------------------------------------------------------
  function infoZeilen(paare) {
    const dl = $("v-info");
    dl.replaceChildren();
    paare.forEach(([k, v]) => { if (v) { dl.appendChild(el("dt", {}, [k])); dl.appendChild(el("dd", {}, [v])); } });
  }
  function zeichneVorschau() {
    const sec = $("vorschau");
    sec.hidden = false;
    if (window.innerWidth < 900) return;                    // schmal: keine Vorschau (Leertaste: Schnellansicht)
    const sel = auswahl(), f = $("v-flaeche");
    const flaeche = (kind, key) => {
      if (vorschauKey === key) return false;
      vorschauKey = key;
      if (blobUrl) { URL.revokeObjectURL(blobUrl); blobUrl = null; }
      f.replaceChildren(kind);
      return true;
    };
    if (sel.length !== 1) {
      const a = artDerAnsicht();
      if (sel.length > 1) {
        const dateien = sel.filter((e) => e.art === "datei"), ordner = sel.length - dateien.length;
        flaeche(svg("kopieren"), "mehrere");
        $("v-name").textContent = T("f.objekte_ausgewaehlt", { n: sel.length });
        infoZeilen([[T("f.dateien"), dateien.length ? String(dateien.length) : ""], [T("f.ordner_n"), ordner ? String(ordner) : ""],
          [T("f.groesse"), dateien.length ? groesse(dateien.reduce((s, e) => s + (e.groesse || 0), 0)) : ""]]);
        return;
      }
      const sym = a === "korb" ? "korb" : a === "zuletzt" ? "zuletzt" : a === "suche" ? "liste" : ort === "" ? "dateien" : "ordner_voll";
      flaeche(svg(sym, sym === "ordner_voll"), "ort:" + a + ":" + ort);
      $("v-name").textContent = a === "suche" ? T("f.suche") : a === "korb" ? T("f.korb") : a === "zuletzt" ? T("f.zuletzt")
        : ort === "" ? T("f.dateien") : letzter(ort);
      infoZeilen([[T("f.inhalt"), objekte(eintraege.length)], [T("f.ort"), a === "ordner" && ort ? ortText(eltern(ort)) : ""]]);
      return;
    }
    const e = sel[0];
    $("v-name").textContent = e.art === "datei" ? e.name : e.anzeige;
    if (e.art === "korb") {
      infoZeilen([[T("f.art"), TYPNAMEN[e.typ] || TYPNAMEN.datei], [T("f.urspruenglich"), ortText(e.ordner)],
        [T("f.geloescht"), datum(e.zeit)],
        [T("f.endgueltig_weg"), new Date(e.endgueltig_am * 1000).toLocaleDateString(window.Texte.locale())]]);
      flaeche(e.typ === "ordner" ? svg("ordner_voll", true) : symbolGross(e), e.key);
      return;
    }
    if (e.art === "ordner") {
      infoZeilen([[T("f.art"), TYPNAMEN.ordner], [T("f.inhalt"), objekte(e.inhalt)], [T("f.geaendert"), datum(e.geaendert)],
        [T("f.ort"), ortText(e.ordner)]]);
      flaeche(svg("ordner_voll", true), e.key);
      return;
    }
    infoZeilen([[T("f.art"), (TYPNAMEN[e.typ] || TYPNAMEN.datei) + (kuerzel(e.name) ? " (" + kuerzel(e.name) + ")" : "")],
      [T("f.groesse"), groesse(e.groesse)], [T("f.geaendert"), datum(e.geaendert)], [T("f.ort"), ortText(e.ordner)]]);
    const key = e.key + "|" + e.geaendert + "|" + e.groesse;
    if (e.typ !== "bild" && e.typ !== "text") { flaeche(symbolGross(e), key); return; }
    if (!flaeche(el("span"), key)) return;
    inhaltLaden(e).then((kind) => {
      if (vorschauKey !== key) { if (kind.dataset.blob) URL.revokeObjectURL(kind.dataset.blob); return; }
      if (kind.dataset.blob) blobUrl = kind.dataset.blob;
      f.replaceChildren(kind);
    });
  }
  function symbolGross(e) {
    return el("span", { className: "typ " + e.typ }, [kuerzel(e.name) || "•"]);
  }
  // Bild oder Text für Vorschau und Schnellansicht (Fehler: das Typsymbol und die Meldung als Titel)
  async function inhaltLaden(e) {
    try {
      const r = await api("GET", "/api/dateien/inhalt?" + new URLSearchParams({ ordner: e.ordner, name: e.name }));
      if (e.typ === "bild") {
        const url = URL.createObjectURL(r);
        const img = el("img", { src: url, alt: e.anzeige });
        img.dataset.blob = url;
        return img;
      }
      return el("pre", {}, [r.text + (r.abgeschnitten ? "\n\n" + T("f.gekuerzt") : "")]);
    } catch (err) {
      const s = symbolGross(e);
      s.title = err.message;
      return s;
    }
  }

  // Kleine Bilder in der Symbol-Ansicht: nur Bilder bis 2 MB, höchstens 48 je Ansicht, eins nach dem anderen
  const bildchen = new Map();   // key|geaendert|groesse -> blob-URL
  let bildchenLauf = 0;
  async function bildchenLaden() {
    const lauf = ++bildchenLauf;
    const kandidaten = eintraege.filter((e) => e.art === "datei" && e.typ === "bild" && e.groesse <= 2e6).slice(0, 48);
    for (const e of kandidaten) {
      if (lauf !== bildchenLauf || ansicht !== "raster") return;
      const k = e.key + "|" + e.geaendert + "|" + e.groesse;
      let url = bildchen.get(k);
      if (!url) {
        try {
          url = URL.createObjectURL(await api("GET", "/api/dateien/inhalt?" + new URLSearchParams({ ordner: e.ordner, name: e.name })));
        } catch (err) { continue; }
        bildchen.set(k, url);
        if (bildchen.size > 96) {                           // die ältesten freigeben
          const alt = bildchen.keys().next().value;
          URL.revokeObjectURL(bildchen.get(alt));
          bildchen.delete(alt);
        }
      }
      const li = zeileZu(e.key);
      if (li && lauf === bildchenLauf) li.replaceChild(el("img", { className: "bildchen", src: url, alt: "" }), li.firstChild);
    }
  }

  // --- Schnellansicht (Leertaste) -------------------------------------------------
  let blickKey = "";
  async function blick() {
    const sel = auswahl();
    const e = sel.length === 1 ? sel[0] : null;
    if (!e || e.art !== "datei") return;
    blickKey = e.key;
    const b = $("blick"), flaeche = el("div", { className: "flaeche" }, [symbolGross(e)]);
    b.replaceChildren(el("div", { className: "titel" }, [e.name]), flaeche);
    $("blick-hg").hidden = false;
    if (e.typ === "bild" || e.typ === "text") {
      const kind = await inhaltLaden(e);
      if (blickKey !== e.key || $("blick-hg").hidden) { if (kind.dataset.blob) URL.revokeObjectURL(kind.dataset.blob); return; }
      flaeche.replaceChildren(kind);
      if (kind.dataset.blob) flaeche.dataset.blob = kind.dataset.blob;
    }
  }
  function blickZu() {
    const hg = $("blick-hg");
    if (hg.hidden) return;
    hg.hidden = true;
    blickKey = "";
    const f = $("blick").querySelector(".flaeche");
    if (f && f.dataset.blob) URL.revokeObjectURL(f.dataset.blob);
    $("blick").replaceChildren();
    $("liste").focus({ preventScroll: true });
  }
  $("blick-hg").addEventListener("click", (e) => { if (e.target === $("blick-hg")) blickZu(); });

  // --- Kontextmenü -------------------------------------------------------------------
  function menue(x, y, punkte) {
    if (WAHL) return;                // Dateiauswahl: kein Kontextmenü (nur lesen)
    const m = $("menue");
    m.replaceChildren();
    punkte = punkte.filter((p, i) => p !== "-" || (i > 0 && i < punkte.length - 1 && punkte[i - 1] !== "-"));
    punkte.forEach((p) => {
      if (p === "-") { m.appendChild(el("hr")); return; }
      const b = el("button", { type: "button", className: p.gefahr ? "gefahr" : "" }, [p.wort]);
      b.setAttribute("role", "menuitem");
      if (p.kurz) b.appendChild(el("span", { className: "kurz" }, [p.kurz]));
      b.disabled = !!p.aus;
      b.addEventListener("click", () => { menueZu(); p.f(); });
      m.appendChild(b);
    });
    m.hidden = false;
    const r = m.getBoundingClientRect();
    m.style.left = Math.max(4, Math.min(x, innerWidth - r.width - 4)) + "px";
    m.style.top = Math.max(4, Math.min(y, innerHeight - r.height - 4)) + "px";
    m.focus({ preventScroll: true });                       // Pfeiltasten wählen, Maus zeigt
  }
  function menueZu() {
    const m = $("menue");
    if (m.hidden) return false;
    m.hidden = true;
    m.replaceChildren();
    return true;
  }
  function menueAuswahl(x, y) {
    const sel = auswahl(), a = artDerAnsicht();
    if (!sel.length) return;
    if (a === "korb") {
      menue(x, y, [{ wort: T("f.wiederherstellen"), f: () => wiederherstellen(sel) }, "-",
        { wort: T("f.endgueltig_p"), gefahr: true, kurz: T("k.entf"), f: () => endgueltig(sel) }]);
      return;
    }
    const eins = sel.length === 1 ? sel[0] : null, aenderbarAlle = sel.every(aenderbar);
    const punkte = [];
    if (eins) punkte.push({ wort: T("f.oeffnen"), kurz: T("k.enter"), f: () => oeffnen(eins) });
    if (eins && eins.art === "datei" && (eins.typ === "bild" || eins.typ === "text")) {
      punkte.push({ wort: T("f.schnellansicht"), kurz: T("k.leer"), f: blick });
    }
    if (eins && a !== "ordner") punkte.push({ wort: T("f.im_ordner"), f: () => imOrdnerZeigen(eins) });
    punkte.push("-");
    if (eins) punkte.push({ wort: T("f.umbenennen"), kurz: "F2", aus: !aenderbarAlle, f: () => umbenennenStart(eins.key) });
    punkte.push({ wort: T("f.duplizieren"), kurz: T("k.d"), f: duplizieren });
    punkte.push({ wort: T("f.kopieren_nach"), f: () => zielWaehlen("kopieren", sel) });
    punkte.push({ wort: T("f.verschieben_nach"), aus: !aenderbarAlle, f: () => zielWaehlen("verschieben", sel) });
    punkte.push("-");
    punkte.push({ wort: T("f.ausschneiden"), kurz: T("k.x"), aus: !aenderbarAlle, f: () => merken(true) });
    punkte.push({ wort: T("f.kopieren"), kurz: T("k.c"), f: () => merken(false) });
    punkte.push("-");
    punkte.push({ wort: T("f.in_korb"), kurz: T("k.entf"), gefahr: true, aus: !aenderbarAlle, f: () => inDenKorb(sel) });
    menue(x, y, punkte);
  }
  function menueHintergrund(x, y) {
    const a = artDerAnsicht();
    if (a === "korb") {
      menue(x, y, [{ wort: T("f.leeren_p"), gefahr: true, aus: !daten.papierkorb.length, f: leeren }]);
      return;
    }
    const punkte = [];
    if (a === "ordner") {
      punkte.push({ wort: T("f.neuer_ordner"), kurz: T("k.n"), aus: tiefe(ort) >= daten.max_tiefe, f: neuerOrdner });
      punkte.push({ wort: T("f.einfuegen"), kurz: T("k.v"), aus: !ablage, f: einfuegen });
      punkte.push("-");
    }
    punkte.push({ wort: T("f.alles"), kurz: T("k.a"), aus: !eintraege.length, f: allesWaehlen });
    punkte.push({ wort: T(ansicht === "liste" ? "f.als_symbole" : "f.als_liste"), f: () => darstellung(ansicht === "liste" ? "raster" : "liste") });
    menue(x, y, punkte);
  }
  // Rechte Taste auf einem Ordner der Seitenleiste
  function menueOrdner(ev, p) {
    const e = p ? alle.get("o:" + p) : null;
    const punkte = [{ wort: T("f.oeffnen"), f: () => gehe(p) },
      { wort: T("f.ordner_darin"), aus: tiefe(p) >= daten.max_tiefe, f: () => { gehe(p); setTimeout(neuerOrdner, 0); } }];
    if (ablage) punkte.push({ wort: T("f.hier_einfuegen"), f: () => { gehe(p); einfuegen(); } });
    if (e) {
      punkte.push("-", { wort: T("f.umbenennen"), aus: !aenderbar(e), f: () => { gehe(e.ordner, { waehle: [e.key] }); setTimeout(() => umbenennenStart(e.key), 0); } },
        { wort: T("f.kopieren_nach"), f: () => zielWaehlen("kopieren", [e]) },
        { wort: T("f.verschieben_nach"), aus: !aenderbar(e), f: () => zielWaehlen("verschieben", [e]) }, "-",
        { wort: T("f.in_korb"), gefahr: true, aus: !aenderbar(e), f: () => inDenKorb([e]) });
    }
    menue(ev.clientX, ev.clientY, punkte);
  }
  async function duplizieren() {
    const sel = auswahl().filter((e) => e.art !== "korb");
    if (!sel.length) return;
    const r = await jeder(sel, (e) => (e.art === "ordner" ? befehl("ordner.kopieren", { ordner: e.pfad, ziel: e.ordner })
      : befehl("datei.kopieren", { ordner: e.ordner, name: e.name, ziel: e.ordner })), "f.v_dupliziert");
    if (artDerAnsicht() === "ordner") {
      gewaehlt = new Set(r.map(neuerKey));
      render();
    }
  }
  function allesWaehlen() {
    gewaehlt = new Set(eintraege.map((e) => e.key));
    zeichneAuswahl();
  }
  function darstellung(wie) {
    ansicht = wie;
    render();
  }
  document.addEventListener("pointerdown", (e) => {
    if (!$("menue").hidden && !$("menue").contains(e.target)) menueZu();
  }, true);

  // --- Dialoge: Zielordner wählen, Rückfrage ---------------------------------------------
  let dialogEnde = null;
  function dialog(titel, text, knoepfe, baum) {
    $("d-titel").textContent = titel;
    $("d-text").textContent = text || "";
    $("d-baum").hidden = !baum;
    const kn = $("d-knoepfe");
    kn.replaceChildren();
    return new Promise((fertig) => {
      dialogEnde = (wert) => {
        dialogEnde = null;
        $("dialog-hg").hidden = true;
        $("d-baum").replaceChildren();
        $("liste").focus({ preventScroll: true });
        fertig(wert);
      };
      knoepfe.forEach((k) => {
        const b = el("button", { type: "button", className: k.cls || "" }, [k.wort]);
        b.addEventListener("click", () => (k.f ? k.f() : dialogEnde(k.wert)));
        if (k.id) b.id = k.id;
        kn.appendChild(b);
      });
      $("dialog-hg").hidden = false;
      const fokus = baum ? $("d-baum") : kn.firstChild;      // Rückfrage: erst einmal "Abbrechen"
      if (fokus) fokus.focus({ preventScroll: true });
    });
  }
  function frage(titel, text, wort) {
    return dialog(titel, text, [{ wort: T("f.abbrechen"), wert: false }, { wort, wert: true, cls: "bestaetigen" }], false);
  }
  async function zielWaehlen(wie, liste) {
    liste = liste.filter((e) => e.art !== "korb" && (wie === "kopieren" || aenderbar(e)));
    if (!liste.length) return;
    const ordnerPfade = liste.filter((e) => e.art === "ordner").map((e) => e.pfad);
    const hoechste = liste.reduce((m, e) => Math.max(m, e.art === "ordner" ? hoehe(e.pfad) : 0), 0);
    // Nicht wählbar: Ordner, die selbst mitgehen (und alles darin); beim Verschieben auch der Ordner, in dem alles
    // schon liegt; zu tief für die mitgehenden Ordner
    const gesperrt = (p) => ordnerPfade.some((o) => liegtIn(p, o)) ||
      (wie === "verschieben" && liste.every((e) => e.ordner === p)) || tiefe(p) + hoechste > daten.max_tiefe;
    const ul = $("d-baum");
    ul.replaceChildren();
    ul.tabIndex = 0;
    let wahl = null, klickZeit = 0;
    const zeilen = [];
    const zeile = (p, stufe) => {
      const li = el("li", {}, [svg(p === "" ? "dateien" : p === daten.eingang ? "eingang" : "ordner"),
        el("span", { className: "n" }, [p === "" ? "Dateien" : letzter(p)])]);
      li.style.paddingLeft = (8 + stufe * 16) + "px";
      li.setAttribute("role", "option");
      li.dataset.ordner = p;
      if (gesperrt(p)) li.setAttribute("aria-disabled", "true");
      else {
        li.addEventListener("click", () => {                // Doppelklick: gleich los (selbst gezählt)
          const jetzt = performance.now();
          if (wahl === p && jetzt - klickZeit < DOPPEL_MS) { los(); return; }
          klickZeit = jetzt;
          setze(li);
        });
      }
      ul.appendChild(li);
      zeilen.push(li);
      (kinder.get(p) || { ordner: [] }).ordner.forEach((q) => zeile(q, stufe + 1));
    };
    zeile("", 0);
    const setze = (li) => {
      zeilen.forEach((z) => z.setAttribute("aria-selected", String(z === li)));
      wahl = li ? li.dataset.ordner : null;
      const ok = $("d-ok");
      if (ok) ok.disabled = wahl === null;
      if (li) li.scrollIntoView({ block: "nearest" });
    };
    const los = () => { if (wahl !== null && dialogEnde) dialogEnde(wahl); };
    ul.onkeydown = (e) => {
      const frei = zeilen.filter((z) => !z.hasAttribute("aria-disabled"));
      const i = frei.findIndex((z) => z.dataset.ordner === wahl);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const j = e.key === "ArrowDown" ? Math.min(frei.length - 1, i + 1) : Math.max(0, i - 1);
        if (frei[j]) setze(frei[j]);
      } else if (e.key === "Enter") {
        // Nicht weiterreichen: los() schließt den Dialog sofort, dann nähme die Liste dasselbe Enter als „Öffnen“
        // (Befund 8.12., test_dateien_kopieren: kopiert und zusätzlich die Datei in einer Ansicht geöffnet)
        e.preventDefault();
        e.stopPropagation();
        los();
      }
    };
    const was = liste.length === 1 ? (window.Texte.sprache() === "en" ? "“" + liste[0].anzeige + "”" : "„" + liste[0].anzeige + "“")
      : objekte(liste.length);
    const p = dialog(T(wie === "kopieren" ? "f.ziel_kopieren" : "f.ziel_verschieben"), T("f.wohin", { was: was }),
      [{ wort: T("f.abbrechen"), wert: null }, { wort: T(wie === "kopieren" ? "f.kopieren" : "f.verschieben"), f: () => los(), cls: "haupt", id: "d-ok" }], true);
    $("d-ok").disabled = true;
    const ziel = await p;
    if (ziel === null || ziel === undefined) return;
    const keys = await bewegen(wie, liste, ziel);
    if (ziel === ort && keys.length) { gewaehlt = new Set(keys); render(); }
  }
  function hoehe(p) {           // Ebenen unter p (p selbst zählt 1)
    let h = 1;
    daten.ordner.forEach((q) => { if (q.startsWith(p + "/")) h = Math.max(h, tiefe(q) - tiefe(p) + 1); });
    return h;
  }

  // --- Bedienung: Kopf, Liste, Tastatur ---------------------------------------------
  $("seite-zeigen").appendChild(svg("menue"));
  $("zurueck").appendChild(svg("zurueck"));
  $("vor").appendChild(svg("vor"));
  $("als-liste").appendChild(svg("liste"));
  $("als-raster").appendChild(svg("raster"));
  $("seite-zeigen").addEventListener("click", () => document.body.classList.toggle("seite-offen"));
  $("zurueck").addEventListener("click", zurueck);
  $("vor").addEventListener("click", vor);
  $("als-liste").addEventListener("click", () => darstellung("liste"));
  $("als-raster").addEventListener("click", () => darstellung("raster"));
  // Platzhalter der Suche: In schmalen Feldern ist sie 96–120 px breit, „Alle Dateien durchsuchen“ wäre abgeschnitten
  // (Punkt 2). Die Beschriftung für Vorleser bleibt lang.
  const schmal = matchMedia("(max-width: 639px)");
  const platzhalter = () => { $("filter").placeholder = T(schmal.matches ? "f.suchen" : "f.durchsuchen"); };
  schmal.addEventListener("change", platzhalter);
  platzhalter();
  $("filter").addEventListener("input", () => {
    const s = $("filter").value.trim();
    if (s === suche) return;
    suche = s;
    gewaehlt = new Set();
    anker = cursor = null;
    render();
  });
  // Ein Klick neben die Seitenleiste (schmal, als Überlagerung) schließt sie
  $("haupt").addEventListener("pointerdown", (e) => { if (!$("seite-zeigen").contains(e.target)) schliesseSeite(); }, true);

  liste.addEventListener("pointerdown", (e) => {
    gezogen = false;
    if (e.button !== 0) return;
    const li = zeileVon(e.target);
    if (!umbenennen) liste.focus({ preventScroll: true });
    if (!li) {
      if (!e.ctrlKey && !e.metaKey && !e.shiftKey) { gewaehlt = new Set(); anker = cursor = null; zeichneAuswahl(); }
      return;
    }
    const key = li.dataset.key;
    if (e.shiftKey) bereich(key, e.ctrlKey || e.metaKey);
    else if (!(e.ctrlKey || e.metaKey) && !gewaehlt.has(key)) { gewaehlt = new Set([key]); anker = key; }
    cursor = key;
    zeichneAuswahl();
    if (artDerAnsicht() !== "korb") zugStart(e, key);
  });
  liste.addEventListener("click", (e) => {
    const li = zeileVon(e.target);
    if (!li || gezogen) return;
    const key = li.dataset.key;
    if (e.ctrlKey || e.metaKey) {                           // Strg: dazu oder weg
      if (gewaehlt.has(key)) gewaehlt.delete(key); else gewaehlt.add(key);
      anker = cursor = key;
      letzterKlick = { key: "", zeit: 0 };
      zeichneAuswahl();
      return;
    }
    if (e.shiftKey) return;
    // Doppelklick öffnet. Selbst gezählt: WPE meldet keine Klickzahl, auf die man sich verlassen könnte.
    const jetzt = performance.now();
    if (letzterKlick.key === key && jetzt - letzterKlick.zeit < DOPPEL_MS) {
      letzterKlick = { key: "", zeit: 0 };
      oeffnen(alle.get(key));
      return;
    }
    letzterKlick = { key, zeit: jetzt };
    if (gewaehlt.size > 1) {                                // Druck auf eine von mehreren: jetzt nur sie
      gewaehlt = new Set([key]);
      anker = key;
      zeichneAuswahl();
    }
  });
  liste.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    const li = zeileVon(e.target);
    if (li) {
      const key = li.dataset.key;
      if (!gewaehlt.has(key)) { gewaehlt = new Set([key]); anker = key; }
      cursor = key;
      zeichneAuswahl();
      menueAuswahl(e.clientX, e.clientY);
    } else {
      gewaehlt = new Set();
      zeichneAuswahl();
      menueHintergrund(e.clientX, e.clientY);
    }
  });
  function bereich(key, dazu) {
    const idx = (k) => eintraege.findIndex((e) => e.key === k);
    const i = anker ? idx(anker) : -1, j = idx(key);
    if (i < 0 || j < 0) { gewaehlt = new Set([key]); anker = key; return; }
    const neu = eintraege.slice(Math.min(i, j), Math.max(i, j) + 1).map((e) => e.key);
    gewaehlt = new Set(dazu ? Array.from(gewaehlt).concat(neu) : neu);
  }
  function spaltenImRaster() {
    const kinderListe = liste.children;
    if (ansicht !== "raster" || kinderListe.length < 2) return 1;
    const top = kinderListe[0].offsetTop;
    let n = 0;
    while (n < kinderListe.length && kinderListe[n].offsetTop === top) n++;
    return Math.max(1, n);
  }
  function bewegeCursor(schritt, umschalt, absolut) {
    if (!eintraege.length) return;
    const i = eintraege.findIndex((e) => e.key === cursor);
    let j = absolut !== undefined ? absolut : i < 0 ? 0 : i + schritt;
    j = Math.max(0, Math.min(eintraege.length - 1, j));
    const key = eintraege[j].key;
    if (umschalt) { if (!anker) anker = cursor || key; bereich(key, false); }
    else { gewaehlt = new Set([key]); anker = key; }
    cursor = key;
    zeichneAuswahl();
    zeileZeigen(key);
    if (!$("blick-hg").hidden) blick();
  }

  document.addEventListener("keydown", (e) => {
    if (zug) return;                                        // Esc beim Ziehen: unten
    const strg = e.ctrlKey || e.metaKey;
    if (!$("dialog-hg").hidden) {
      if (e.key === "Escape" && dialogEnde) { e.preventDefault(); dialogEnde(null); }
      return;
    }
    if (!$("menue").hidden) {
      const knoepfe = Array.from($("menue").querySelectorAll("button:not(:disabled)"));
      const i = knoepfe.indexOf(document.activeElement);
      if (e.key === "Escape") { e.preventDefault(); menueZu(); liste.focus({ preventScroll: true }); }
      else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const j = i < 0 ? (e.key === "ArrowDown" ? 0 : knoepfe.length - 1)
          : e.key === "ArrowDown" ? (i + 1) % knoepfe.length : (i - 1 + knoepfe.length) % knoepfe.length;
        if (knoepfe[j]) knoepfe[j].focus();
      }
      return;
    }
    if (!$("blick-hg").hidden) {
      if (e.key === "Escape" || e.key === " ") { e.preventDefault(); blickZu(); return; }
      if (e.key === "ArrowDown" || e.key === "ArrowRight") { e.preventDefault(); bewegeCursor(1, false); return; }
      if (e.key === "ArrowUp" || e.key === "ArrowLeft") { e.preventDefault(); bewegeCursor(-1, false); return; }
      return;
    }
    if (e.target.tagName === "INPUT") {
      if (e.target.id !== "filter") return;
      if (e.key === "Escape") { e.target.value = ""; e.target.dispatchEvent(new Event("input")); liste.focus(); }
      else if (e.key === "ArrowDown" || e.key === "Enter") { e.preventDefault(); liste.focus(); if (!cursor) bewegeCursor(0, false, 0); }
      return;
    }
    const sel = auswahl(), a = artDerAnsicht();
    const spalten = spaltenImRaster();
    if (WAHL) {                       // Dateiauswahl: Esc bricht ab, Enter wählt; Ändern geht hier nicht
      if (e.key === "Escape") { e.preventDefault(); abbrechen(); return; }
      if (e.key === "Enter" && sel.length && e.target.tagName !== "BUTTON") {
        e.preventDefault();
        if (sel.length === 1 && sel[0].art === "ordner") gehe(sel[0].pfad); else waehlen(sel);
        return;
      }
      if (e.key === "Delete" || e.key === "F2" || (strg && /^[ncxvdNCXVD]$/.test(e.key))) { e.preventDefault(); return; }
    }
    if (e.altKey && e.key === "ArrowLeft") { e.preventDefault(); zurueck(); }
    else if (e.altKey && e.key === "ArrowRight") { e.preventDefault(); vor(); }
    else if ((e.altKey && e.key === "ArrowUp") || e.key === "Backspace") { e.preventDefault(); hoch(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); bewegeCursor(spalten, e.shiftKey); }
    else if (e.key === "ArrowUp") { e.preventDefault(); bewegeCursor(-spalten, e.shiftKey); }
    else if (e.key === "ArrowRight" && ansicht === "raster") { e.preventDefault(); bewegeCursor(1, e.shiftKey); }
    else if (e.key === "ArrowLeft" && ansicht === "raster") { e.preventDefault(); bewegeCursor(-1, e.shiftKey); }
    else if (e.key === "Home") { e.preventDefault(); bewegeCursor(0, e.shiftKey, 0); }
    else if (e.key === "End") { e.preventDefault(); bewegeCursor(0, e.shiftKey, eintraege.length - 1); }
    else if (e.key === "Enter" && sel.length === 1 && e.target.tagName !== "BUTTON") { e.preventDefault(); oeffnen(sel[0]); }
    else if (e.key === " " && e.target.tagName !== "BUTTON") { e.preventDefault(); blick(); }
    else if (e.key === "Delete" && sel.length) { e.preventDefault(); if (a === "korb") endgueltig(sel); else inDenKorb(sel); }
    else if (e.key === "F2" && sel.length === 1) { e.preventDefault(); umbenennenStart(sel[0].key); }
    else if (strg && e.shiftKey && (e.key === "N" || e.key === "n")) { e.preventDefault(); neuerOrdner(); }
    else if (strg && (e.key === "a" || e.key === "A")) { e.preventDefault(); allesWaehlen(); }
    else if (strg && (e.key === "c" || e.key === "C")) { e.preventDefault(); merken(false); }
    else if (strg && (e.key === "x" || e.key === "X")) { e.preventDefault(); merken(true); }
    else if (strg && (e.key === "v" || e.key === "V")) { e.preventDefault(); einfuegen(); }
    else if (strg && (e.key === "d" || e.key === "D")) { e.preventDefault(); duplizieren(); }
    else if ((strg && (e.key === "f" || e.key === "F")) || e.key === "/") { e.preventDefault(); $("filter").focus(); $("filter").select(); }
    else if (e.key === "Escape") {
      if (ablage) { ablage = null; zeichneListe(); }
      if (gewaehlt.size) { gewaehlt = new Set(); anker = cursor = null; }
      schliesseSeite();
      zeichneAuswahl();
    }
  });
  window.addEventListener("resize", () => { vorschauKey = ""; zeichneAuswahl(); });

  // --- Ziehen auf einen Ordner (7.12., neu 8.12.) -------------------------------------------
  // Die Auswahl (eine oder mehrere Zeilen) auf einen Ordner legen: in der Liste, links im Baum, auf „Dateien“ oder im
  // Pfad: verschieben, mit gedrückter Strg-Taste beim Loslassen: kopieren; auf den Papierkorb: löschen. Ohne Meldung
  // (der Zielordner leuchtet kurz auf). Ziehen und Ablegen von HTML kennt WPE nicht, deshalb selbst mit
  // Zeiger-Ereignissen. Erst ab ZUG_AB_PX Weg wird aus dem Druck ein Zug: Ein Klick wählt weiter, ein Doppelklick
  // öffnet. Esc bricht ab. Im Papierkorb lässt sich nichts ziehen (dafür gibt es Wiederherstellen).
  const ZUG_AB_PX = 6;
  function zugStart(e, key) {
    if (WAHL || e.button !== 0 || e.pointerType === "touch") return;      // Dateiauswahl: nichts ziehen
    zug = { key: key, x: e.clientX, y: e.clientY, id: e.pointerId, geist: null, ziel: null, liste: null, kopie: false };
  }
  // Ein Ordner als Ziel: nicht einer, der selbst mitgeht (oder darin liegt), und nicht der, in dem schon alles liegt
  function zugZiel(x, y) {
    const t = document.elementFromPoint(x, y);
    const li = t && t.closest ? t.closest("#liste li[data-ordner], #seite li[data-ordner], #seite li[data-korb], #pfad button[data-ordner]") : null;
    if (!li || !zug || !zug.liste) return null;
    if (li.dataset.korb) return zug.liste.every(aenderbar) ? li : null;
    const p = li.dataset.ordner;
    if (zug.liste.some((e) => e.art === "ordner" && liegtIn(p, e.pfad))) return null;
    if (zug.liste.every((e) => e.ordner === p)) return null;          // derselbe Ordner
    return li;
  }
  function zugEnde() {
    if (!zug) return;
    if (zug.ziel) zug.ziel.classList.remove("ziel");
    if (zug.geist) { zug.geist.remove(); gezogen = true; }
    document.body.classList.remove("zieht");
    clearInterval(zugRollen);
    zugRollen = 0;
    zug = null;
    aussenZurueck();
    if (nachZug) { nachZug = false; render(); }
  }
  let zugRollen = 0;
  function rollenBeiRand(y) {        // am oberen oder unteren Rand der Liste: weiterrollen
    const r = liste.getBoundingClientRect();
    const v = y < r.top + 28 ? -14 : y > r.bottom - 28 ? 14 : 0;
    clearInterval(zugRollen);
    zugRollen = v ? setInterval(() => { liste.scrollTop += v; }, 40) : 0;
  }

  // --- Aus der Kachel hinaus ziehen (Vorschlag 5, ablegen.py) ---------------------------------
  // Verlässt der Zeiger beim Ziehen einer einzelnen Datei die Seite, kommen seine Bewegungen weiter hierher (Wayland
  // gibt sie bis zum Loslassen der Fläche, auf der der Druck begann). Die Seite meldet dem Daemon die Lage
  // (datei.ziehen, in Zehntausendsteln ihrer Fläche); er bestimmt das Ziel (Ansicht, Notizen, freies Feld), und die
  // System-Ebene hebt es hervor. Loslassen dort: datei.ablegen. Steht der Zeiger still, wiederholt die Seite die Lage
  // jede Sekunde (sonst endet die Hervorhebung nach 3 s). Die Meldungen gehen der Reihe nach (kette), höchstens eine
  // wartet: Sie nimmt beim Senden die neueste Lage. Ohne Ziel lässt der Daemon das Loslassen ohne Folgen. Ordner und
  // mehrere Dateien gehen nicht hinaus.
  const SKALA = 10000, GRENZE = 40 * SKALA;
  const aussen = { d: null, lage: null, geplant: false, kette: Promise.resolve(), takt: 0 };
  const istDraussen = (e) => e.clientX < 0 || e.clientY < 0 || e.clientX >= innerWidth || e.clientY >= innerHeight;
  const einzelneDatei = () => (zug && zug.liste && zug.liste.length === 1 && zug.liste[0].art === "datei" ? zug.liste[0] : null);
  function lageVon(e) {
    const k = (v, n) => Math.max(-GRENZE, Math.min(GRENZE, Math.round(v / Math.max(1, n) * SKALA)));
    return { x: k(e.clientX, innerWidth), y: k(e.clientY, innerHeight) };
  }
  function aussenSenden() {
    if (aussen.geplant || !aussen.d) return;
    aussen.geplant = true;
    aussen.kette = aussen.kette.then(() => {
      aussen.geplant = false;
      const d = aussen.d, l = aussen.lage;
      if (!d) return undefined;
      if (!l) aussen.d = null;                       // zurück über der Seite oder abgebrochen: Ende melden
      return befehl("datei.ziehen", Object.assign({ ordner: d.ordner, name: d.name },
        l ? { x: l.x, y: l.y } : { x: 0, y: 0, ende: "ja" })).catch(() => {});
    });
  }
  function aussenLage(e) {
    const d = einzelneDatei();
    if (!d || !istDraussen(e)) { aussenZurueck(); return; }
    aussen.d = d;
    aussen.lage = lageVon(e);
    document.body.classList.add("draussen");
    aussenSenden();
    if (!aussen.takt) aussen.takt = setInterval(aussenSenden, 1000);
  }
  function aussenZurueck() {
    document.body.classList.remove("draussen");
    clearInterval(aussen.takt);
    aussen.takt = 0;
    if (aussen.lage) { aussen.lage = null; aussenSenden(); }
  }
  function aussenAblegen(e) {
    const d = einzelneDatei(), l = lageVon(e);
    aussen.lage = null;                              // kein Ende melden: ablegen beendet die Hervorhebung
    aussen.d = null;
    zugEnde();
    if (!d) return;
    aussen.kette = aussen.kette.then(() => tun(() => befehl("datei.ablegen",
      { ordner: d.ordner, name: d.name, x: l.x, y: l.y })));
  }
  document.addEventListener("pointermove", (e) => {
    // Nicht e.buttons prüfen: cog meldet bei Bewegungen nie eine gedrückte Taste (button_modifier vergleicht die
    // umgerechnete Nummer 1 mit BTN_LEFT). Das Ende kommt mit pointerup, auch außerhalb der Kachel (Wayland schickt
    // es der Fläche, auf der der Druck begann).
    if (!zug || e.pointerId !== zug.id) return;
    if (!zug.geist) {
      if (Math.hypot(e.clientX - zug.x, e.clientY - zug.y) < ZUG_AB_PX) return;
      zug.liste = gewaehlt.has(zug.key) ? auswahl() : [alle.get(zug.key)].filter(Boolean);
      if (!zug.liste.length) { zug = null; return; }
      const erste = zug.liste[0];
      zug.geist = el("div", { className: "geist" }, [symbol(erste), el("span", { className: "n" }, [erste.anzeige])]);
      if (zug.liste.length > 1) zug.geist.appendChild(el("span", { className: "anzahl" }, [String(zug.liste.length)]));
      document.body.appendChild(zug.geist);
      document.body.classList.add("zieht");
      menueZu();
    }
    zug.geist.style.transform = "translate(" + (e.clientX + 14) + "px, " + (e.clientY + 10) + "px)";
    zug.geist.classList.toggle("kopie", e.ctrlKey || e.altKey);
    aussenLage(e);
    rollenBeiRand(e.clientY);
    const li = zugZiel(e.clientX, e.clientY);
    if (li !== zug.ziel) {
      if (zug.ziel) zug.ziel.classList.remove("ziel");
      zug.ziel = li;
      if (li) li.classList.add("ziel");
    }
  });
  document.addEventListener("pointerup", (e) => {
    if (!zug || e.pointerId !== zug.id) return;
    if (zug.geist && istDraussen(e)) { aussenAblegen(e); return; }
    const l = zug.liste, li = zug.geist ? zugZiel(e.clientX, e.clientY) : null;
    zugEnde();
    if (!li) return;
    if (li.dataset.korb) inDenKorb(l);
    else bewegen(e.ctrlKey || e.altKey ? "kopieren" : "verschieben", l, li.dataset.ordner);
  });
  document.addEventListener("pointercancel", zugEnde);
  window.addEventListener("blur", zugEnde);
  document.addEventListener("keydown", (e) => {
    if (zug && e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); zugEnde(); }
  }, true);

  // Womit sich was öffnet, ändert sich in den Einstellungen (ohne neue Version der Dateien): beim Fokus nachsehen
  window.addEventListener("focus", async () => {
    try {
      const d = await api("GET", "/api/dateien");
      if (JSON.stringify(d.oeffnen) !== JSON.stringify(daten.oeffnen)) {
        daten.oeffnen = d.oeffnen;
        render();
      }
    } catch (e) { /* die Schleife meldet Verbindungsfehler */ }
  });

  // --- Daten: Long-Poll -------------------------------------------------------------
  async function schleife() {
    for (;;) {
      try {
        const d = await api("GET", "/api/dateien?seit=" + daten.version);
        daten = d;
        indexBauen();
        // Gewählte Einträge, die es nicht mehr gibt, fallen weg
        gewaehlt = new Set(Array.from(gewaehlt).filter((k) => alle.has(k)));
        if (ablage) {
          ablage.eintraege = ablage.eintraege.filter((x) => alle.has(x.key));
          ablage.keys = new Set(ablage.eintraege.map((x) => x.key));
          if (!ablage.eintraege.length) ablage = null;
        }
        const a = WAHL ? null : d.auswahl;      // die Dateiauswahl folgt der Suche nicht
        if (a && JSON.stringify(a) !== JSON.stringify(letzteAuswahl)) {
          letzteAuswahl = a;                 // Auswahl aus der Suche: in ihren Ordner und die Datei zeigen
          if (umbenennen) umbenennen.ende(false);
          gehe(a.ordner, { waehle: ["d:" + a.ordner + "/" + a.name] });
          render();
        } else if (!umbenennen) {            // nicht unter dem Feld neu zeichnen: das tut sein Ende
          const oben = liste.scrollTop;
          render();
          liste.scrollTop = oben;
        }
        if (!WAHL) window.Bereit.melden();  // erstes Bild mit Inhalt: Fenster darf sichtbar werden (Vorschlag 10)
      } catch (e) {
        melden(T("f.verbindung", { m: e.message }));
        if (!WAHL) window.Bereit.melden();
        await new Promise((r) => setTimeout(r, 1500));
      }
    }
  }
  schleife();
})();
