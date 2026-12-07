"use strict";
// One-Humanity-Leiste unten – selbst eine Webview. Elemente nach Einstellung (state.leiste) an drei Orten:
// Suche/Adresse, Desktops, Aufteilungen, Neues Fenster, Anpassen, Favoriten, Netz, Bluetooth, Ton, Akku, Uhr, Einstellungen,
// Ein/Aus. Jedes Element ist optional; Gerätesymbole erscheinen nur, wenn es das Gerät gibt (state.geraete).
// Spricht nur mit der System-API des Daemons (gleicher Ursprung). Kein Framework, kein innerHTML.
// Bewegung über die eigene kleine Hilfe in bewegung.js (FLIP mit der Web Animations API), Texte über texte.js.
(function () {
  const params = new URLSearchParams(location.hash.slice(1));
  const token = params.get("token");
  const output = params.get("output") || "focused";
  // Token sofort aus der Adresse entfernen.
  history.replaceState(null, "", "/");

  const $ = (id) => document.getElementById(id);
  const B = window.Bewegung;
  const T = window.Texte.t;

  window.Texte.dazu({
    "leiste.zustand_laden": "Letzten Zustand trotzdem laden",
    "leiste.suche": "Suchen (Super antippen oder Super+Leertaste)",
    "leiste.suche_kurz": "Suchen",
    "leiste.desktops": "Desktops",
    "leiste.aufteilung": "Aufteilung",
    "leiste.fenster": "Neues Fenster in dieser Ansicht (Super+N)",
    "leiste.fenster_kurz": "Neues Fenster",
    "leiste.anpassen": "Aufteilung anpassen: Ränder ziehen, als eigene speichern (Super+R)",
    "leiste.anpassen_aus": "Anpassen beenden, ohne zu speichern",
    "anpassen.gruppe": "Aufteilung anpassen",
    "anpassen.text": "Ränder ziehen",
    "anpassen.name": "Name der eigenen Aufteilung (A–Z, 0–9, _ . -)",
    "anpassen.speichern": "Speichern",
    "anpassen.abbrechen": "Abbrechen",
    "anpassen.gespeichert": "Aufteilung „{name}“ gespeichert",
    "anpassen.name_falsch": "Name: A–Z, a–z, 0–9, _ . - (ohne Leerzeichen, höchstens 64)",
    "leiste.favoriten": "Favoriten",
    "leiste.merken": "Aktive Kachel als Favorit merken (Super+M)",
    "leiste.merken_nicht": "Merken geht bei Webseiten (die aktive Kachel ist keine)",
    "leiste.gemerkt": "Gemerkt als Favorit {n} – klicken entfernt ihn",
    "leiste.suche_feld": "Suchen",
    "leiste.einstellungen": "Einstellungen",
    "leiste.ein_aus": "Ein/Aus",
    "leiste.sperren": "Sperren",
    "leiste.neustart": "Neu starten",
    "leiste.ausschalten": "Ausschalten",
    "leiste.neustart_laeuft": "Wird neu gestartet …",
    "leiste.aus_laeuft": "Wird ausgeschaltet …",
    "leiste.verbindung": "Verbindung: {fehler}",
    "leiste.kein_token": "Kein Token – Leiste nur vom Daemon aus startbar.",
    "leiste.sicherer_start": "Sicherer Start: {n} Starts nacheinander gescheitert – leeres Raster.",
    "leiste.nicht_geladen": "Letzter Zustand nicht geladen: {fehler}",
    "leiste.unverschluesselt": "Unverschlüsselt: ",
    "leiste.desktop": "Desktop {nr} von {n}: {layout}, {kacheln} (Super+Tab / Super+Shift+Tab)",
    "leiste.desktop_kurz": "Desktop {nr}",
    "leiste.desktop_zurueck": "Voriger Desktop",
    "leiste.desktop_weiter": "Nächster Desktop",
    "leiste.kachel": "1 Kachel",
    "leiste.kacheln": "{n} Kacheln",
    "leiste.arbeitsraum": "Arbeitsraum {name}",
    // Tipps beim Zeigen (im Suchfeld, höchstens etwa 25 Zeichen)
    "tipp.fenster": "Fenster · Super+N",
    "tipp.anpassen": "Anpassen · Super+R",
    "tipp.anpassen_aus": "Anpassen beenden",
    "tipp.anpassen_nicht": "Erst ab zwei Feldern",
    "tipp.merken": "Merken · Super+M",
    "tipp.gemerkt": "Favorit {n} entfernen",
    "tipp.merken_nicht": "Nur Webseiten merkbar",
    "tipp.favorit": "Öffnen · Super+Shift+{n}",
    "tipp.einstellungen": "Einstellungen · Super+I",
    "tipp.ein_aus": "Sperren, Neustart, Aus",
    "tipp.desktop": "Desktop {nr} · Super+Tab",
    "tipp.layout": "{layout} · Super+Strg+{n}",
    "tipp.anpassen_name": "Erlaubt: A–Z, 0–9, _ . -",
    "tipp.wlan": "WLAN · Empfang {s}/4",
    "tipp.lan_ohne": "LAN ohne Verbindung",
    "tipp.keins": "Kein Netzwerk",
    "tipp.bt_verbunden": "Bluetooth: {namen}",
    "tipp.akku_netz": "Akku {p} %, Netzteil",
    "tipp.akku_niedrig": "Akku {p} %, fast leer",
    "tipp.inbox1": "1 neue Nachricht",
    "tipp.inbox": "{n} neue Nachrichten",
    "layout.full": "Voll", "layout.halves": "Hälften", "layout.thirds": "Drittel (1/3 + 2/3)",
    "layout.columns": "Spalten (3 × 1/3)", "layout.quarters": "Viertel (2 × 2)",
    "system.vorlage": "Vorlage", "system.dateien": "Dateien", "system.einstellungen": "Einstellungen",
    "system.notizen": "Notizen", "system.rechner": "Rechner", "system.app": "App · {name}",
    "system.store": "App-Store", "system.inbox": "Inbox", "system.ansicht": "Datei · {name}",
    "geraet.klick": "Klick: Einstellungen",
    "leiste.inbox1": "Inbox: 1 neue Nachricht", "leiste.inbox": "Inbox: {n} neue Nachrichten",
    "geraet.wlan": "WLAN verbunden, Empfang {s} von 4",
    "geraet.lan": "LAN verbunden",
    "geraet.lan_ohne": "LAN: Kabel steckt, keine Verbindung",
    "geraet.keins": "Keine Netzwerkverbindung",
    "geraet.bt_aus": "Bluetooth aus",
    "geraet.bt_an": "Bluetooth an",
    "geraet.bt_verbunden": "Bluetooth: verbunden mit {namen}",
    "geraet.ton": "Lautstärke {p} %",
    "geraet.stumm": "Ton aus",
    "geraet.rad": "Mausrad: lauter/leiser",
    "geraet.akku": "Akku {p} %",
    "geraet.akku_laedt": "Akku {p} %, lädt",
    "geraet.akku_netz": "Akku {p} %, am Netzteil",
    "geraet.akku_voll": "Akku voll, am Netzteil",
    "geraet.akku_niedrig": "Akku {p} % – bald aufladen",
  }, {
    "leiste.zustand_laden": "Load last state anyway",
    "leiste.suche": "Search (tap Super or Super+Space)",
    "leiste.suche_kurz": "Search",
    "leiste.desktops": "Desktops",
    "leiste.aufteilung": "Layout",
    "leiste.fenster": "New window in this view (Super+N)",
    "leiste.fenster_kurz": "New window",
    "leiste.anpassen": "Adjust layout: drag the edges, save as your own (Super+R)",
    "leiste.anpassen_aus": "Stop adjusting without saving",
    "anpassen.gruppe": "Adjust layout",
    "anpassen.text": "Drag the edges",
    "anpassen.name": "Name of your layout (A–Z, 0–9, _ . -)",
    "anpassen.speichern": "Save",
    "anpassen.abbrechen": "Cancel",
    "anpassen.gespeichert": "Layout “{name}” saved",
    "anpassen.name_falsch": "Name: A–Z, a–z, 0–9, _ . - (no spaces, at most 64)",
    "leiste.favoriten": "Favourites",
    "leiste.merken": "Save the active tile as a favourite (Super+M)",
    "leiste.merken_nicht": "Only web pages can be saved (the active tile is not one)",
    "leiste.gemerkt": "Saved as favourite {n} – click to remove",
    "leiste.suche_feld": "Search",
    "leiste.einstellungen": "Settings",
    "leiste.ein_aus": "Power",
    "leiste.sperren": "Lock",
    "leiste.neustart": "Restart",
    "leiste.ausschalten": "Shut down",
    "leiste.neustart_laeuft": "Restarting …",
    "leiste.aus_laeuft": "Shutting down …",
    "leiste.verbindung": "Connection: {fehler}",
    "leiste.kein_token": "No token – the bar can only be started by the daemon.",
    "leiste.sicherer_start": "Safe start: {n} starts failed in a row – empty grid.",
    "leiste.nicht_geladen": "Last state not loaded: {fehler}",
    "leiste.unverschluesselt": "Not encrypted: ",
    "tipp.fenster": "New window · Super+N",
    "tipp.anpassen": "Adjust · Super+R",
    "tipp.anpassen_aus": "Stop adjusting",
    "tipp.anpassen_nicht": "Needs two fields",
    "tipp.merken": "Favourite · Super+M",
    "tipp.gemerkt": "Remove favourite {n}",
    "tipp.merken_nicht": "Only web pages",
    "tipp.favorit": "Open · Super+Shift+{n}",
    "tipp.einstellungen": "Settings · Super+I",
    "tipp.ein_aus": "Lock, restart, shut down",
    "tipp.desktop": "Desktop {nr} · Super+Tab",
    "tipp.layout": "{layout} · Super+Ctrl+{n}",
    "tipp.anpassen_name": "Allowed: A–Z, 0–9, _ . -",
    "tipp.wlan": "Wi-Fi · signal {s}/4",
    "tipp.lan_ohne": "Ethernet not connected",
    "tipp.keins": "No network",
    "tipp.bt_verbunden": "Bluetooth: {namen}",
    "tipp.akku_netz": "Battery {p} %, on AC",
    "tipp.akku_niedrig": "Battery {p} %, low",
    "tipp.inbox1": "1 new message",
    "tipp.inbox": "{n} new messages",
    "leiste.desktop": "Desktop {nr} of {n}: {layout}, {kacheln} (Super+Tab / Super+Shift+Tab)",
    "leiste.desktop_kurz": "Desktop {nr}",
    "leiste.desktop_zurueck": "Previous desktop",
    "leiste.desktop_weiter": "Next desktop",
    "leiste.kachel": "1 tile",
    "leiste.kacheln": "{n} tiles",
    "leiste.arbeitsraum": "Workspace {name}",
    "layout.full": "Full", "layout.halves": "Halves", "layout.thirds": "Thirds (1/3 + 2/3)",
    "layout.columns": "Columns (3 × 1/3)", "layout.quarters": "Quarters (2 × 2)",
    "system.vorlage": "Template", "system.dateien": "Files", "system.einstellungen": "Settings",
    "system.notizen": "Notes", "system.rechner": "Calculator", "system.app": "App · {name}",
    "system.store": "App Store", "system.inbox": "Inbox", "system.ansicht": "File · {name}",
    "geraet.klick": "Click: settings",
    "leiste.inbox1": "Inbox: 1 new message", "leiste.inbox": "Inbox: {n} new messages",
    "geraet.wlan": "Wi-Fi connected, signal {s} of 4",
    "geraet.lan": "Ethernet connected",
    "geraet.lan_ohne": "Ethernet: cable plugged in, not connected",
    "geraet.keins": "No network connection",
    "geraet.bt_aus": "Bluetooth off",
    "geraet.bt_an": "Bluetooth on",
    "geraet.bt_verbunden": "Bluetooth: connected to {namen}",
    "geraet.ton": "Volume {p} %",
    "geraet.stumm": "Muted",
    "geraet.rad": "Scroll: louder/quieter",
    "geraet.akku": "Battery {p} %",
    "geraet.akku_laedt": "Battery {p} %, charging",
    "geraet.akku_netz": "Battery {p} %, plugged in",
    "geraet.akku_voll": "Battery full, plugged in",
    "geraet.akku_niedrig": "Battery {p} % – charge soon",
  });
  window.Texte.anwenden(document);

  function layoutTitel(name) {
    const k = "layout." + name;
    const t = T(k);
    return t === k ? name : t;
  }
  function layoutTipp(name) {
    const kurz = layoutTitel(name).replace(/\s*\(.*\)$/, "");
    const nr = (state.layouts_standard || []).indexOf(name);
    return nr >= 0 ? T("tipp.layout", { layout: kurz, n: nr + 1 }) : kurz;
  }

  // Element -> ID im Dokument
  const ELEMENT_ID = { suche: "suche", desktops: "desktops", layouts: "layouts", fenster: "fenster", anpassen: "anpassen",
    favoriten: "favoriten", netz: "netz", bluetooth: "bluetooth", ton: "ton", akku: "akku", uhr: "uhr",
    inbox: "inbox", einstellungen: "einst", energie: "energie" };
  // Ohne Einstellung im Zustand (älterer Daemon): eine schlichte Leiste
  const STANDARD = { farbe: "#000000", form: "schwebend", datum: true, sekunden: false, animationen: true,
    prozent: true,
    elemente: [{ name: "suche", ort: "links" }, { name: "layouts", ort: "links" }, { name: "favoriten", ort: "mitte" }] };
  // Was beim Umbau gleitet: die Elemente in den Orten und die Trennstriche (nie Kinder davon: doppelte Bewegung)
  const AUSWAHL = ".zone > .el, #dock > .trenner";

  let state = null;
  let leiste = STANDARD;
  let ersterLauf = true;
  let imUmbau = false;

  // Jede Änderung, die Elemente zeigt, versteckt oder verschiebt, läuft hierüber: die Leiste gleitet.
  function umbau(fn) {
    if (imUmbau || ersterLauf) {
      fn();
      return;
    }
    imUmbau = true;
    try {
      B.flip($("dock"), AUSWAHL, fn, { hintergrund: $("dock-hg") });
    } finally {
      imUmbau = false;
    }
  }

  let msgTimer = null;
  function msg(text, art, dauer) {
    clearTimeout(msgTimer);
    umbau(() => {
      const m = $("msg");
      m.textContent = text || "";
      m.title = text || "";
      m.hidden = !text;
      m.classList.toggle("ok", art === "ok");
      zonenPflegen();
      energieNachfuehren();
    });
    if (text) msgTimer = setTimeout(() => msg(""), dauer || 6000);
  }

  // Hinweis einer eben geöffneten App (state.meldung, apps.py): einmal zeigen, etwas länger als sonst.
  // Der erste Zustand nach dem Laden wird nur gemerkt – ein alter Hinweis kommt nicht wieder.
  let meldungNr = null;
  function neueMeldung() {
    const m = state.meldung;
    if (!m) return null;
    const neu = meldungNr !== null && m.nr !== meldungNr && m.text ? m.text : null;
    meldungNr = m.nr;
    return neu;
  }

  if (!token) {
    document.body.textContent = T("leiste.kein_token");
    return;
  }

  async function api(method, path, body) {
    const opt = { method: method, headers: { "X-OneHumanity-Token": token }, cache: "no-store" };
    if (body !== undefined) {
      opt.headers["Content-Type"] = "application/json";
      opt.body = JSON.stringify(body);
    }
    const r = await fetch(path, opt);
    let data = null;
    try { data = await r.json(); } catch (e) { /* leer */ }
    if (!r.ok) throw new Error(data && data.error ? data.error.message : "HTTP " + r.status);
    return data;
  }

  // Aktionen laufen über das Befehlsmodell (dieselben Befehle wie Tastatur, Suche und onectl).
  function befehl(name, args) {
    return api("POST", "/api/befehle/" + encodeURIComponent(name), args || {});
  }

  async function act(fn, ok) {
    try {
      if (!$("msg").hidden) msg("");
      await fn();
      if (ok) msg(ok, "ok");
    } catch (e) {
      msg(e.message);
    }
  }

  function el(tag, props, children) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (children || []).forEach((c) => e.appendChild(typeof c === "string" ? document.createTextNode(c) : c));
    return e;
  }

  function kurz(url) {
    try {
      const u = new URL(url);
      return u.hostname.replace(/^www\./, "") + (u.pathname.length > 1 ? u.pathname.replace(/\/$/, "") : "");
    } catch (e) { return url; }
  }

  function helligkeit(hex) {
    const n = parseInt(hex.slice(1), 16);
    return 0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255);
  }

  function ausgabe() {
    return (state.outputs || []).find((x) => x.name === output) || null;
  }

  function alleKacheln() {
    return (state.outputs || []).reduce((a, o) => a.concat(o.tiles), []);
  }

  function felder() {
    return state.layout_felder || {};
  }

  // Layout-Symbol: die Felder als kleine runde Flächen (Prozentangaben über CSSOM, CSP-konform).
  // belegt (Set von Feldnummern): belegte Felder voll, freie als Umriss (Desktop-Übersicht).
  function ikon(name, belegt) {
    const box = el("span", { className: "ikon" });
    (felder()[name] || []).forEach((f, i) => {
      const x = el("i");
      if (belegt) x.className = belegt.has(i) ? "voll" : "frei";
      x.style.left = (f[0] * 100) + "%";
      x.style.top = (f[1] * 100) + "%";
      x.style.width = ((f[2] - f[0]) * 100) + "%";
      x.style.height = ((f[3] - f[1]) * 100) + "%";
      box.appendChild(x);
    });
    return box;
  }

  // --- Sprache ---------------------------------------------------------------------
  // Wechselt die Sprache (Einstellungen, Einrichtung): alle festen Texte neu, alle Listen neu zeichnen.
  function renderSprache() {
    if (!window.Texte.setzen(state.sprache || "de")) return;
    window.Texte.anwenden(document);
    adrKey = deskKey = layKey = geraetKey = "";
    favNeu = true;
  }

  // --- Darstellung und Leiste ----------------------------------------------------
  // Hintergrund hinter der Leiste = Sway-Hintergrund, Akzentfarbe (CSSOM, CSP-konform)
  function renderDarstellung() {
    const d = state.darstellung;
    if (!d) return;
    const r = document.documentElement.style;
    r.setProperty("--bg", d.bg);
    r.setProperty("--accent", d.akzent);
    document.body.classList.toggle("dunkel", helligkeit(d.bg) < 128);
  }

  // Akzent auf der Leiste: zu wenig Abstand zur Leistenfarbe (z. B. weißer Akzent auf weißer Leiste) ->
  // Schriftfarbe der Leiste. Am body gesetzt, damit var(--fg) dort (hell/dunkel) aufgelöst wird.
  function renderKontrast() {
    const akz = (state.darstellung && state.darstellung.akzent) || "#ffffff";
    document.body.style.setProperty("--akzent-leiste",
      Math.abs(helligkeit(akz) - helligkeit(leiste.farbe)) < 70 ? "var(--fg)" : akz);
  }

  let leisteKey = "";
  function renderLeiste() {
    const cfg = state.leiste || STANDARD;
    const k = JSON.stringify(cfg);
    if (k === leisteKey) return;
    leisteKey = k;
    leiste = cfg;
    geraetKey = "";
    B.setzen(cfg.animationen);
    $("dock-hg").style.backgroundColor = cfg.farbe;
    document.documentElement.style.setProperty("--leiste", cfg.farbe);   // auch für das Ein/Aus-Menü
    // Standard: dunkle Leiste mit heller Schrift; helle Leistenfarbe -> dunkle Schrift und Flächen
    document.body.classList.toggle("leiste-hell", helligkeit(cfg.farbe) >= 150);
    document.body.classList.toggle("breit", cfg.form === "breit");
    // Elemente auf die Orte verteilen (Reihenfolge der Liste); Hinweis, Anpassen und Meldung immer in der Mitte
    const orte = { links: [], mitte: [$("hinweis"), $("anpassen-leiste")], rechts: [] };
    const gezeigt = new Set();
    cfg.elemente.forEach((e) => {
      const id = ELEMENT_ID[e.name];
      if (id && orte[e.ort] && !gezeigt.has(id)) {
        orte[e.ort].push($(id));
        gezeigt.add(id);
      }
    });
    orte.mitte.push($("msg"));
    Object.keys(ELEMENT_ID).forEach((name) => {
      const id = ELEMENT_ID[name];
      if (!gezeigt.has(id)) $("vorrat").appendChild($(id));
    });
    $("z-links").replaceChildren(...orte.links);
    $("z-mitte").replaceChildren(...orte.mitte);
    $("z-rechts").replaceChildren(...orte.rechts);
    if (!gezeigt.has("energie")) energie(false);
  }

  function gezeigt(id) {
    return $(id).parentNode !== $("vorrat");
  }

  // Leere Orte ausblenden; Trennstriche nur zwischen zwei gefüllten Orten (Form "schwebend")
  function zonenPflegen() {
    const voll = ["z-links", "z-mitte", "z-rechts"].map((id) => {
      const v = Array.from($(id).children).some((c) => !c.hidden);
      $(id).classList.toggle("leer", !v);
      return v;
    });
    $("t1").hidden = !(voll[0] && (voll[1] || voll[2]));
    $("t2").hidden = !(voll[1] && voll[2]);
    // Alles ausgeblendet: keine leere Pille zeigen (Einstellungen bleiben über die Suche erreichbar)
    $("dock").classList.toggle("leer", !voll.some(Boolean));
  }

  // --- Elemente --------------------------------------------------------------
  function renderHinweis() {
    const z = state.zuletzt || {};
    const lf = (state.eigene_layouts || {}).fehler;
    const zeigen = !!(z.sicherer_start || z.fehler || lf);
    $("hinweis").hidden = !zeigen;
    if (!zeigen) return;
    $("hinweis-text").textContent = $("hinweis-text").title = z.sicherer_start
      ? T("leiste.sicherer_start", { n: z.fehlstarts })
      : z.fehler ? T("leiste.nicht_geladen", { fehler: z.fehler }) : lf;
    $("hinweis-laden").hidden = !(z.ladbar && (z.sicherer_start || z.fehler));
  }

  // Domain der aktiven Kachel (Schutz vor Täuschung: cog öffnet Popups im selben Fenster).
  // URL.hostname liefert IDN als Punycode (xn--…), so fallen ähnlich aussehende Zeichen auf.
  // Das Feld hat eine feste Breite (shell.css), damit die Leiste beim Wechsel der aktiven Kachel nicht springt.
  // Passt eine Domain nicht hinein, fällt ihr Anfang weg, nicht ihr Ende: Bei "bank.de.anmelden.example" bleibt
  // "…anmelden.example" stehen, die Domain, die wirklich zählt (6.12.).
  let adrKey = "", adrText = "", adrDomain = false;
  let tippText = "";        // Tipp zum Element unter dem Zeiger (steht an Stelle der Adresse, siehe tipp())
  function zeigeAdresse() {
    const a = $("adresse");
    if (tippText) {
      // Die Texte passen in das Feld (gemessen, test_leiste_tipps.py). Mit einer anderen Schrift bleibt das Kürzel
      // nach " · " ganz, gekürzt wird der Text davor; ohne Kürzel "…" am Ende (shell.css, .suche.tipp).
      a.textContent = tippText;
      const i = tippText.lastIndexOf(" · ");
      if (i < 1 || a.clientWidth === 0 || a.scrollWidth <= a.clientWidth) return;
      const vorn = tippText.slice(0, i), kuerzel = tippText.slice(i);
      let lo = 0, hi = vorn.length - 1;        // die meisten Zeichen von vorn, die mit "…" und dem Kürzel passen
      while (lo < hi) {
        const mitte = (lo + hi + 1) >> 1;
        a.textContent = vorn.slice(0, mitte) + "…" + kuerzel;
        if (a.scrollWidth <= a.clientWidth) lo = mitte; else hi = mitte - 1;
      }
      a.textContent = vorn.slice(0, lo).trimEnd() + "…" + kuerzel;
      return;
    }
    a.textContent = adrText;
    if (!adrDomain || a.clientWidth === 0 || a.scrollWidth <= a.clientWidth) return;
    let lo = 1, hi = adrText.length - 1;     // kleinste Zahl Zeichen, die vorne wegfallen müssen
    while (lo < hi) {
      const mitte = (lo + hi) >> 1;
      a.textContent = "…" + adrText.slice(mitte);
      if (a.scrollWidth <= a.clientWidth) hi = mitte; else lo = mitte + 1;
    }
    a.textContent = "…" + adrText.slice(lo);
  }
  window.addEventListener("resize", zeigeAdresse);
  function renderAdresse(o) {
    const t = o && o.tiles.find((x) => x.id === state.focused_tile);
    let host = "", unsicher = false, voll = "";
    // App-Kachel: unter oneapp:// der Name der App (aus dem Manifest, nur als Text); hat die App auf eine
    // Web-Seite weitergeleitet, deren Domain wie bei jeder Web-Kachel.
    const inApp = t && t.art === "app" && /^oneapp:/i.test(t.current_url || t.url || "");
    if (t && (t.art === "web" || (t.art === "app" && !inApp))) {
      try {
        const u = new URL(t.current_url || t.url);
        host = u.hostname.replace(/^www\./, "");
        unsicher = u.protocol !== "https:";
        voll = u.origin;
      } catch (e) { host = ""; }
    } else if (inApp) {
      host = T("system.app", { name: t.titel || t.app || "" });
    } else if (t && t.art === "ansicht") {
      host = T("system.ansicht", { name: t.titel || "" });     // Name der geöffneten Datei (nur als Text)
    } else if (t) {
      host = T("system." + t.art);
      if (host === "system." + t.art) host = "";
    }
    const k = host + "|" + unsicher + "|" + !!voll;
    if (k === adrKey) return;
    adrKey = k;
    const a = $("adresse");
    a.classList.toggle("unsicher", unsicher);
    a.classList.toggle("leer", !host);
    a.classList.toggle("domain", !!voll);
    adrText = host || T("leiste.suche_feld");
    adrDomain = !!voll;
    zeigeAdresse();
    $("suche").title = (host && voll ? (unsicher ? T("leiste.unverschluesselt") : "") + voll + " – " : "") +
      T("leiste.suche");
  }

  // Desktops: erscheinen, sobald mehr Kacheln offen sind, als das Layout Felder hat.
  // Symbol = Layout des Desktops, belegte Felder voll; ein Klick zeigt den Desktop.
  // Viele Desktops (7.12.): bis DESKTOPS_VOLL Symbol und Nummer, bis DESKTOPS_KOMPAKT nur die Nummer, darüber
  // blättert die Leiste (‹ 4 / 16 ›). Vorher lief sie mit 16 Desktops über den Bildschirm hinaus (Aufteilungen,
  // „+“ und Uhr übereinander, Ein/Aus nicht mehr zu sehen).
  const DESKTOPS_VOLL = 5, DESKTOPS_KOMPAKT = 9;
  let deskKey = "";
  function deskTitel(s, i, n) {
    const k = s.kacheln.length;
    return T("leiste.desktop", { nr: i + 1, n: n, layout: layoutTitel(s.layout),
      kacheln: k === 1 ? T("leiste.kachel") : T("leiste.kacheln", { n: k }) });
  }
  function blaetterKnopf(text, titel, befehlName) {      // Tipp = Titel ("Voriger Desktop"; mit Kürzel zu breit)
    const b = el("button", { type: "button", className: "desk pfeil" }, [el("span", { className: "nr" }, [text])]);
    b.title = titel;
    b.setAttribute("aria-label", titel);
    b.addEventListener("click", () => act(() => befehl(befehlName, { ausgabe: output })));
    return b;
  }
  function renderDesktops(o) {
    const box = $("desktops");
    const seiten = o ? o.seiten : [];
    box.hidden = seiten.length < 2;
    const modus = seiten.length <= DESKTOPS_VOLL ? "voll" : seiten.length <= DESKTOPS_KOMPAKT ? "kompakt" : "blaettern";
    const belegung = seiten.map((_s, i) => o.tiles.filter((t) => t.seite === i).map((t) => t.slot));
    const k = JSON.stringify([modus, seiten.map((s) => [s.layout, felder()[s.layout]]), belegung, o && o.seite]);
    if (k === deskKey) return;
    deskKey = k;
    box.classList.toggle("kompakt", modus === "kompakt");
    box.classList.toggle("blaettern", modus === "blaettern");
    box.replaceChildren();
    if (modus === "blaettern") {
      const stand = el("span", { className: "desk-stand" }, [(o.seite + 1) + " / " + seiten.length]);
      stand.title = deskTitel(seiten[o.seite], o.seite, seiten.length);
      stand.dataset.tipp = T("tipp.desktop", { nr: o.seite + 1 });
      box.append(blaetterKnopf("‹", T("leiste.desktop_zurueck"), "seite.zurueck"), stand,
        blaetterKnopf("›", T("leiste.desktop_weiter"), "seite.weiter"));
      return;
    }
    seiten.forEach((s, i) => {
      const inhalt = modus === "voll" ? [ikon(s.layout, new Set(belegung[i]))] : [];
      const b = el("button", { type: "button", className: "desk" },
        inhalt.concat([el("span", { className: "nr" }, [String(i + 1)])]));
      b.title = deskTitel(s, i, seiten.length);
      b.setAttribute("aria-label", T("leiste.desktop_kurz", { nr: i + 1 }));
      b.dataset.tipp = T("tipp.desktop", { nr: i + 1 });
      b.setAttribute("aria-pressed", String(i === o.seite));
      b.dataset.desktop = String(i + 1);
      b.addEventListener("click", () => act(() => befehl("seite.zeigen", { nummer: i + 1, ausgabe: output })));
      box.appendChild(b);
    });
  }

  // Die fünf Standard-Aufteilungen stehen immer da (7.12.): Mit weniger Kacheln als Feldern bleiben Felder frei,
  // jedes mit Plus für ein weiteres Fenster, und die Leiste springt nicht bei jedem Öffnen und Schließen. Vorher
  // gab es nur Aufteilungen mit höchstens so vielen Feldern, wie Kacheln offen waren. Eigene Aufteilungen weiter
  // nur, wenn sie zur Zahl der offenen Kacheln passen (bis zu 32 wären zu viele), die aktive immer.
  // Mehr Kacheln als Felder ist erlaubt: der Rest liegt auf weiteren Desktops.
  let layKey = "";
  function renderLayouts(o) {
    const f = felder();
    const n = Math.max(1, o ? o.tiles.length : 0);
    const standard = new Set(state.layouts_standard || []);
    const passend = state.layouts.filter((name) => standard.has(name) || (f[name] || [0]).length <= n
      || (o && o.layout === name));
    const lk = JSON.stringify([passend, o && o.layout, passend.map((name) => f[name])]);
    if (lk === layKey) return;
    layKey = lk;
    const lay = $("layouts");
    lay.replaceChildren();
    passend.forEach((name) => {
      const b = el("button", { type: "button", title: layoutTitel(name) }, [ikon(name)]);
      b.setAttribute("aria-label", layoutTitel(name));
      b.dataset.tipp = layoutTipp(name);
      b.dataset.layout = name;
      b.setAttribute("aria-pressed", String(!!o && o.layout === name));
      b.addEventListener("click", () => act(() => befehl("layout.setzen", { name: name, ausgabe: output })));
      lay.appendChild(b);
    });
  }

  // Anpassen: Der Knopf steht immer da (7.12.; vorher erschien er erst mit einer Teilung, und die Leiste änderte beim
  // Wechsel zwischen einem Feld und mehreren ihre Breite). Ziehen lässt sich nur, wenn der sichtbare Desktop eine
  // Aufteilung mit Teilungen zeigt (o.anpassbar); sonst ist er blass (aria-disabled statt disabled: Er bleibt mit Tab
  // erreichbar, und sein Tipp sagt, warum es nicht geht).
  // Läuft das Anpassen auf diesem Bildschirm, ist er gedrückt (Klick: abbrechen), und in der Mitte stehen Name,
  // Speichern und Abbrechen. Den Namen füllt die Leiste einmal mit dem Vorschlag des Daemons.
  const NAME_RE = /^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}$/;
  let anpassenAktiv = false;
  function renderAnpassen(o) {
    const a = state.anpassen;
    const aktiv = !!(a && o && a.ausgabe === o.name);
    const knopf = $("anpassen");
    const moeglich = !!(o && (o.anpassbar || aktiv));
    knopf.hidden = !o;
    knopf.setAttribute("aria-disabled", String(!moeglich));
    knopf.setAttribute("aria-pressed", String(aktiv));
    knopf.title = T(aktiv ? "leiste.anpassen_aus" : "leiste.anpassen");
    knopf.dataset.tipp = T(aktiv ? "tipp.anpassen_aus" : moeglich ? "tipp.anpassen" : "tipp.anpassen_nicht");
    $("anpassen-leiste").hidden = !aktiv;
    if (aktiv && !anpassenAktiv) {
      $("anpassen-name").value = a.vorschlag || "";
      nameStatus();
    }
    anpassenAktiv = aktiv;
  }
  function nameStatus() {
    const n = $("anpassen-name").value.trim();
    const ok = NAME_RE.test(n);
    $("anpassen-name").setAttribute("aria-invalid", String(!!n && !ok));
    $("anpassen-speichern").disabled = !ok;
    return ok ? n : null;
  }
  function anpassenSpeichern() {
    const n = nameStatus();
    if (!n) { msg(T("anpassen.name_falsch")); return; }
    act(() => befehl("aufteilung.speichern", { name: n }), T("anpassen.gespeichert", { name: n }));
  }

  let favKey = "";
  let favNeu = true;
  function renderFavoriten() {
    const aktiv = alleKacheln().find((x) => x.id === state.focused_tile);
    const merkbar = !!aktiv && aktiv.art === "web";
    const f = state.favoriten || { liste: [], fehler: null };
    // Stern gefüllt, wenn die Adresse der aktiven Kachel schon ein Favorit ist (6.12.); ein Klick entfernt ihn dann
    // wieder (favorit.umschalten). Der Daemon speichert genau die Adresse, die er als current_url meldet.
    const url = merkbar ? (aktiv.current_url || aktiv.url) : null;
    const nr = url ? f.liste.findIndex((x) => x.typ !== "raum" && x.url === url) + 1 : 0;
    const m = $("merken");
    m.disabled = !merkbar;
    m.classList.toggle("an", nr > 0);
    m.setAttribute("aria-pressed", nr > 0 ? "true" : "false");
    m.title = !merkbar ? T("leiste.merken_nicht") : nr > 0 ? T("leiste.gemerkt", { n: nr }) : T("leiste.merken");
    m.dataset.tipp = !merkbar ? T("tipp.merken_nicht") : nr > 0 ? T("tipp.gemerkt", { n: nr })
      : T("tipp.merken");
    const fk = JSON.stringify(f);
    if (fk === favKey && !favNeu) return null;
    const vorher = favKey === "" || favNeu ? null
      : new Set(Array.from($("favs").children).map((b) => b.dataset.schluessel));
    favKey = fk;
    favNeu = false;
    const box = $("favs");
    box.replaceChildren();
    f.liste.forEach((fav, i) => {
      const raum = fav.typ === "raum";
      const titel = raum ? fav.name : (fav.titel || kurz(fav.url));
      const b = el("button", { type: "button", className: "fav" + (raum ? " raum" : ""),
        title: (raum ? T("leiste.arbeitsraum", { name: fav.name }) : fav.url) + (i < 9 ? " (Super+Shift+" + (i + 1) + ")" : "") },
      [el("span", { className: "nr" }, [String(i + 1)]), el("span", { className: "t" }, [titel])]);
      b.dataset.favorit = String(i + 1);
      if (i < 9) b.dataset.tipp = T("tipp.favorit", { n: i + 1 });
      b.dataset.schluessel = raum ? "raum:" + fav.name : "url:" + fav.url;
      b.addEventListener("click", () => act(() => befehl("favorit.oeffnen", { nummer: i + 1 })));
      box.appendChild(b);
      if (vorher && !vorher.has(b.dataset.schluessel)) B.einblenden(b);
    });
    return f.fehler || null;
  }

  // --- Gerätestatus (state.geraete, geraete.py): nur zeigen, was es gibt -----------------------
  let geraetKey = "";
  function titel(b, text, tipp) {            // tipp: kurz, passt in das Suchfeld (ohne "Klick: Einstellungen")
    b.title = text;
    b.setAttribute("aria-label", text);
    b.dataset.tipp = tipp;
  }
  // Inbox (Updater U6b): Symbol nur, solange etwas ungelesen ist (wie Gerätesymbole nur mit Gerät)
  function renderInbox() {
    const n = ((state.inbox || {}).ungelesen) | 0;
    const b = $("inbox");
    b.hidden = n < 1;
    if (n > 0) titel(b, n === 1 ? T("leiste.inbox1") : T("leiste.inbox", { n: n }),
      n === 1 ? T("tipp.inbox1") : T("tipp.inbox", { n: n }));
  }
  function renderGeraete() {
    const g = state.geraete || {};
    const k = JSON.stringify([g, leiste.prozent]);
    if (k === geraetKey) return;
    geraetKey = k;
    const klick = " – " + T("geraet.klick");

    // Netz: WLAN mit Empfang (1–4), LAN, oder durchgestrichen
    const n = g.netz || { art: "keins" };
    const nb = $("netz");
    nb.hidden = false;
    nb.dataset.art = n.art === "wlan" || n.art === "lan" ? n.art : "keins";
    nb.dataset.staerke = String(n.staerke || 0);
    nb.dataset.verbunden = n.verbunden ? "1" : "0";
    const nz = n.art === "wlan" ? ["geraet.wlan", "tipp.wlan"] : n.art !== "lan" ? ["geraet.keins", "tipp.keins"]
      : n.verbunden ? ["geraet.lan", "geraet.lan"] : ["geraet.lan_ohne", "tipp.lan_ohne"];
    titel(nb, T(nz[0], { s: n.staerke || 0 }) + klick, T(nz[1], { s: n.staerke || 0 }));

    // Bluetooth: nur mit Adapter; aus = blass, verbunden = Punkt
    const bt = g.bluetooth || {};
    const bb = $("bluetooth");
    bb.hidden = !bt.verfuegbar;
    if (bt.verfuegbar) {
      const verbunden = (bt.verbunden || []).filter(Boolean);
      bb.dataset.an = bt.an ? "1" : "0";
      bb.dataset.verbunden = bt.an && verbunden.length ? "1" : "0";
      const bz = !bt.an ? ["geraet.bt_aus", "geraet.bt_aus"] : verbunden.length
        ? ["geraet.bt_verbunden", "tipp.bt_verbunden"] : ["geraet.bt_an", "geraet.bt_an"];
      titel(bb, T(bz[0], { namen: verbunden.join(", ") }) + klick, T(bz[1], { namen: verbunden.join(", ") }));
    }

    // Ton: nur mit Soundkarte; Wellen nach Lautstärke, durchgestrichen wenn stumm
    const t = g.ton || {};
    const tb = $("ton");
    tb.hidden = !t.verfuegbar;
    if (t.verfuegbar) {
      const p = Math.max(0, Math.min(100, t.lautstaerke | 0));
      tb.dataset.stumm = t.stumm ? "1" : "0";
      tb.dataset.stufe = p === 0 ? "0" : p <= 50 ? "1" : "2";
      const tz = t.stumm ? T("geraet.stumm") : T("geraet.ton", { p: p });
      titel(tb, tz + " – " + T("geraet.rad") + klick, tz);
    }

    // Akku: nur mit Akku (Laptop); Füllung nach Ladezustand, Blitz beim Laden, warnfarben unter 15 %
    const a = g.akku || {};
    const ab = $("akku");
    ab.hidden = !a.verfuegbar;
    if (a.verfuegbar) {
      const p = Math.max(0, Math.min(100, a.prozent | 0));
      const niedrig = p <= 15 && !a.laedt && !a.netzteil;
      $("akku-fuellung").setAttribute("width", Math.max(1.5, 13 * p / 100).toFixed(2));
      ab.classList.toggle("laedt", !!a.laedt);
      ab.classList.toggle("niedrig", niedrig);
      $("akku-text").textContent = p + " %";
      $("akku-text").hidden = !leiste.prozent;
      const az = a.voll ? ["geraet.akku_voll", "geraet.akku_voll"] : a.laedt ? ["geraet.akku_laedt", "geraet.akku_laedt"]
        : niedrig ? ["geraet.akku_niedrig", "tipp.akku_niedrig"] : a.netzteil ? ["geraet.akku_netz", "tipp.akku_netz"]
          : ["geraet.akku", "geraet.akku"];
      titel(ab, T(az[0], { p: p }) + klick, T(az[1], { p: p }));
    }
  }

  // Mausrad über dem Lautsprecher: in Schritten von 5 %, höchstens alle 60 ms ein Schritt
  let tonZiel = null, tonSenden = 0, tonVergessen = 0, tonZuletzt = 0;
  $("ton").addEventListener("wheel", (e) => {
    e.preventDefault();
    const t = (state && state.geraete && state.geraete.ton) || {};
    if (!t.verfuegbar || !e.deltaY || performance.now() - tonZuletzt < 60) return;
    tonZuletzt = performance.now();
    const basis = tonZiel !== null ? tonZiel : (t.lautstaerke | 0);
    tonZiel = Math.max(0, Math.min(100, Math.round((basis + (e.deltaY < 0 ? 5 : -5)) / 5) * 5));
    clearTimeout(tonSenden);
    clearTimeout(tonVergessen);
    const ziel = tonZiel;
    tonSenden = setTimeout(() => act(() => befehl("ton.setzen", { prozent: ziel })), 120);
    tonVergessen = setTimeout(() => { tonZiel = null; }, 1500);
  }, { passive: false });

  // Uhr: Zeitzone vom Daemon (die Webview kennt nur die Zone ihres Starts); Takt genau zur Minute bzw. Sekunde
  const formate = new Map();
  function format(d, opt, zone) {
    const loc = window.Texte.locale();
    const k = JSON.stringify([loc, opt, zone || ""]);
    let f = formate.get(k);
    if (!f) {
      try {
        f = new Intl.DateTimeFormat(loc, Object.assign({}, opt, zone ? { timeZone: zone } : {}));
      } catch (e) {
        f = new Intl.DateTimeFormat(loc, opt);       // unbekannte Zone: Ortszeit der Webview
      }
      formate.set(k, f);
    }
    return f.format(d);
  }
  let uhrTimer = 0;
  function renderUhr() {
    clearTimeout(uhrTimer);
    if (!gezeigt("uhr")) return;
    const jetzt = new Date();
    const zone = (state.uhr && state.uhr.zeitzone) || null;
    $("uhr-zeit").textContent = format(jetzt, leiste.sekunden ? { hour: "2-digit", minute: "2-digit", second: "2-digit" }
      : { hour: "2-digit", minute: "2-digit" }, zone);
    $("uhr-datum").textContent = leiste.datum ? format(jetzt, { weekday: "short", day: "numeric", month: "short" }, zone) : "";
    $("uhr-datum").hidden = !leiste.datum;
    $("uhr").title = format(jetzt, { weekday: "long", day: "numeric", month: "long", year: "numeric" }, zone) +
      (zone ? " · " + zone.replace(/_/g, " ") : "");
    // Tipp: das Datum mit Jahr, kürzer als der Titel (Donnerstag, 24. September 2026 passt nicht in das Suchfeld)
    $("uhr").dataset.tipp = format(jetzt, leiste.datum ? { day: "numeric", month: "long", year: "numeric" }
      : { weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" }, zone);
    const schritt = leiste.sekunden ? 1000 : 60000;
    uhrTimer = setTimeout(renderUhr, schritt - (jetzt.getTime() % schritt) + 25);
  }

  // Ein/Aus: erster Klick zeigt "Sperren", "Neu starten" und "Ausschalten", der zweite führt aus. Das Menü
  // verdeckt nichts von der Leiste: Form "schwebend" – eine eigene kleine Pille neben dem Dock, auf der Seite des
  // Knopfs; reicht dort der Platz nicht, gleitet das Dock so weit zur Seite wie nötig. Form "breit" – in der freien
  // Fläche neben der Gruppe des Knopfs (zur Bildmitte hin). Nur wenn das alles nicht passt (sehr schmaler
  // Bildschirm), legt es sich wie früher neben dem Knopf über die Leiste. Klicks in den ersten 450 ms zählen
  // nicht (kein versehentlicher Doppelklick). Schließt nach 8 s, mit Escape oder einem Klick daneben.
  const SPERRE_MS = 450;
  const MENUE_LUFT = 8;          // Abstand zwischen Menü und Dock bzw. Nachbar
  const MENUE_RAND = 6;          // Mindestabstand zum Bildschirmrand
  let energieOffen = false;
  let energieTimer = 0;
  let energieSeit = 0;
  let energieVersatz = 0;        // wie weit das Dock gerade zur Seite gerückt ist (Form "schwebend")

  // Lage ohne das Rücken des Docks (das gilt für alles in der Leiste gleich)
  function ohneVersatz(r) {
    return { left: r.left - energieVersatz, right: r.right - energieVersatz, width: r.width };
  }
  function sichtbareElemente(behaelter) {
    return Array.from(behaelter.children).filter((c) => !c.hidden && c.getClientRects().length > 0);
  }
  function huelle(rs) {
    return { left: Math.min(...rs.map((r) => r.left)), right: Math.max(...rs.map((r) => r.right)) };
  }

  // Wohin das Menü kommt: { x, versatz, rechts } in Bildschirm-Koordinaten (ohne Versatz) oder null (über die Leiste)
  function energieZiel(mw) {
    const w = window.innerWidth;
    const knopf = ohneVersatz($("ein-aus").getBoundingClientRect());
    const km = (knopf.left + knopf.right) / 2;
    if (!document.body.classList.contains("breit")) {
      const d = ohneVersatz($("dock-hg").getBoundingClientRect());
      const rechts = km >= (d.left + d.right) / 2;
      if (d.right - d.left + MENUE_LUFT + mw > w - 2 * MENUE_RAND) return null;
      if (rechts) {
        const x = d.right + MENUE_LUFT;
        return { x: x, versatz: Math.min(0, w - MENUE_RAND - (x + mw)), rechts: true };
      }
      const x = d.left - MENUE_LUFT - mw;
      return { x: x, versatz: Math.max(0, MENUE_RAND - x), rechts: false };
    }
    // Form "breit": freie Fläche neben der Gruppe (Ort) des Knopfs, bis zum nächsten Element eines anderen Orts
    const zone = $("energie").parentNode;
    const gruppe = huelle(sichtbareElemente(zone).map((e) => ohneVersatz(e.getBoundingClientRect())));
    const andere = [];
    ["z-links", "z-mitte", "z-rechts"].forEach((id) => {
      if ($(id) !== zone) sichtbareElemente($(id)).forEach((e) => andere.push(ohneVersatz(e.getBoundingClientRect())));
    });
    const grenzeL = Math.max(MENUE_RAND, ...andere.filter((r) => r.right <= gruppe.left).map((r) => r.right + MENUE_LUFT));
    const grenzeR = Math.min(w - MENUE_RAND, ...andere.filter((r) => r.left >= gruppe.right).map((r) => r.left - MENUE_LUFT));
    const links = { x: gruppe.left - MENUE_LUFT - mw, versatz: 0, rechts: false };
    const rechts = { x: gruppe.right + MENUE_LUFT, versatz: 0, rechts: true };
    const passt = (z) => z.x >= grenzeL && z.x + mw <= grenzeR;
    const reihe = (gruppe.left + gruppe.right) / 2 > w / 2 ? [links, rechts] : [rechts, links];   // zur Bildmitte hin
    return reihe.find(passt) || null;
  }

  // Menü (sichtbar) an seinen Platz legen; das Dock rückt dabei, falls nötig (gleitet mit der Leiste)
  function energiePlatz(m) {
    const e = $("energie");
    const ziel = energieZiel(m.offsetWidth);
    const k = ohneVersatz($("ein-aus").getBoundingClientRect());
    const rechts = ziel ? ziel.rechts : (k.left + k.right) / 2 < window.innerWidth / 2;   // Knopf links: nach rechts
    m.classList.toggle("daneben", !!ziel);
    e.classList.toggle("nach-rechts", !ziel && rechts);
    if (ziel) {
      m.style.left = (ziel.x - ohneVersatz(e.getBoundingClientRect()).left) + "px";
      m.style.right = "auto";
    } else {
      m.style.left = m.style.right = "";
    }
    dockRuecken(ziel ? ziel.versatz : 0);
    return rechts;
  }
  function dockRuecken(v) {
    v = Math.round(v);
    if (v === energieVersatz) return;
    energieVersatz = v;
    $("dock").style.transform = v ? "translateX(" + v + "px)" : "";
  }

  function energie(auf) {
    if (auf === energieOffen) return;
    energieOffen = auf;
    clearTimeout(energieTimer);
    const m = $("energie-menue");
    $("ein-aus").setAttribute("aria-expanded", String(auf));
    $("energie").classList.toggle("offen", auf);
    if (auf) {
      m.hidden = false;
      let rechts = true;
      umbau(() => { rechts = energiePlatz(m); });
      energieSeit = performance.now();
      B.gleiten(m, rechts ? -10 : 10);
      energieTimer = setTimeout(() => energie(false), 8000);
    } else {
      B.ausblenden(m, () => { if (!energieOffen) m.hidden = true; });
      if (energieVersatz) umbau(() => dockRuecken(0));
    }
  }
  // Ändert sich die Leiste bei offenem Menü (Uhr, Meldung, Zustand): Platz neu bestimmen (innerhalb des Umbaus)
  function energieNachfuehren() {
    if (energieOffen && gezeigt("energie")) energiePlatz($("energie-menue"));
  }
  function energieBefehl(name, textSchluessel) {
    return () => {
      if (performance.now() - energieSeit < SPERRE_MS) return;
      energie(false);
      act(() => befehl(name), textSchluessel ? T(textSchluessel) : null);
    };
  }

  // Tipps (7.12.): cog zeigt keine Tooltips (title). Ruht der Zeiger TIPP_NACH_MS auf einem Element der Leiste,
  // steht seine Bedeutung samt Tastenkürzel im Suchfeld an Stelle der Adresse. Das Feld hat eine feste Breite: nichts
  // rückt. Zum nächsten Element wechselt der Tipp sofort, auch über die Lücke zwischen zwei Knöpfen (dort bleibt
  // er TIPP_LUECKE_MS stehen: kein Flackern, keine neue Pause). Weg ist er über einer leeren Stelle, nach einem Klick,
  // wenn eine andere Kachel den Fokus bekommt, wenn der Zeiger ruht (ZEIGER_RUHE_MS, siehe hoverRuhe: Debians cog
  // meldet nicht, wenn er die Leiste verlässt) und, mit unserem cog, sobald er sie verlässt. Mit der Tastatur
  // (Super+Enter, Tab) erscheint er sofort und bleibt, solange das Element den Fokus hat. Text: data-tipp, sonst title.
  const TIPP_NACH_MS = 600, TIPP_LUECKE_MS = 250;
  let tippEl = null, tippAn = null, tippFokus = false, tippLage = "";
  function tippVon(ziel) {
    const e = ziel && ziel.closest ? ziel.closest("[data-tipp], [title]") : null;
    // Suchfeld (zeigt den Tipp selbst), Meldungen und Hinweis (ihr title ist ihr Text): kein Tipp
    if (!e || e.closest("#suche, #msg, #hinweis") || !$("dock").contains(e)) return null;
    return e;
  }
  function tipp(text) {
    if (text === tippText) return;
    tippText = text;
    $("suche").classList.toggle("tipp", !!text);
    zeigeAdresse();
  }
  function tippWeg() {
    clearTimeout(tippAn);
    tippEl = null;
    tippFokus = false;
    tipp("");
  }
  function tippZu(e) { return e ? e.dataset.tipp || e.title || "" : ""; }
  document.addEventListener("mousemove", (ev) => {
    const lage = ev.clientX + "," + ev.clientY;
    if (lage === tippLage) return;                // dieselbe Lage (etwa nach einem Klick): kein echtes Bewegen
    tippLage = lage;
    const e = tippVon(ev.target);
    if (e === tippEl) return;
    tippEl = e;
    tippFokus = false;
    clearTimeout(tippAn);
    if (!e) { if (tippText) tippAn = setTimeout(() => tipp(""), TIPP_LUECKE_MS); }
    else if (tippText) tipp(tippZu(e));
    else tippAn = setTimeout(() => tipp(tippZu(tippEl)), TIPP_NACH_MS);
  }, { passive: true });
  document.addEventListener("click", tippWeg, true);
  document.addEventListener("focusin", (ev) => {
    const e = tippVon(ev.target);
    if (e && ev.target.matches(":focus-visible")) {
      clearTimeout(tippAn);
      tippEl = e;
      tippFokus = true;
      tipp(tippZu(e));
    }
  });
  document.addEventListener("focusout", () => { if (tippFokus) tippWeg(); });

  // Hover bliebe sonst stehen: Debians cog 0.18.5 meldet WebKit nicht, wenn der Zeiger die Leiste verlässt
  // (pointer_on_leave ist leer). Nach einem Klick in der Leiste, wenn eine andere Kachel den Fokus bekommt (der
  // Zeiger ist dann meist woanders) und wenn sich der Zeiger ZEIGER_RUHE_MS lang nicht über der Leiste bewegt hat
  // (7.12.: meist hat er sie verlassen), zeigt die Leiste kein Hover und keinen Tipp, bis er sich wieder bewegt.
  // Unser cog ab Patch 0004 (docs/webview.md) meldet das Verlassen: dann gleich (mouseleave am Dokument).
  // shell.css: Die :hover-Regeln gelten nur ohne die Klasse "ohne-hover" (:where hält ihre Spezifität gleich).
  const ZEIGER_RUHE_MS = 4000;
  let zeigerLage = "", zeigerRuhe = null, letzterFokus;
  function hoverRuhe() {
    clearTimeout(zeigerRuhe);
    document.body.classList.add("ohne-hover");
    if (!tippFokus) tippWeg();                  // ein Tipp zum Element mit Tastaturfokus bleibt
  }
  document.addEventListener("mousemove", (e) => {
    const lage = e.clientX + "," + e.clientY;
    if (lage === zeigerLage) return;            // dieselbe Lage: kein echtes Bewegen
    zeigerLage = lage;
    document.body.classList.remove("ohne-hover");
    clearTimeout(zeigerRuhe);
    zeigerRuhe = setTimeout(hoverRuhe, ZEIGER_RUHE_MS);
  }, { passive: true });
  document.addEventListener("click", hoverRuhe, true);
  document.documentElement.addEventListener("mouseleave", hoverRuhe);

  function render() {
    let fehler = null;
    if (state.focused_tile !== letzterFokus) {
      if (letzterFokus !== undefined) hoverRuhe();
      letzterFokus = state.focused_tile;
    }
    renderSprache();
    // Gesperrt oder Einrichtung: Die Leiste als Ebene liegt unter dem Vorhang (als Fenster war sie versteckt).
    // Dazu zeigt sie nichts und nimmt keine Klicks an, falls der Vorhang einmal fehlt.
    document.body.classList.toggle("verdeckt", !!(state.gesperrt || state.einrichtung));
    umbau(() => {
      renderDarstellung();
      renderLeiste();
      renderKontrast();
      renderHinweis();
      const o = ausgabe();
      renderAdresse(o);
      renderDesktops(o);
      renderLayouts(o);
      renderAnpassen(o);
      fehler = renderFavoriten();
      renderGeraete();
      renderInbox();
      renderUhr();
      zonenPflegen();
      energieNachfuehren();
    });
    ersterLauf = false;
    const hinweis = neueMeldung();
    if (fehler) msg(fehler);
    else if (hinweis) msg(hinweis, "ok", 10000);
  }

  $("hinweis-laden").addEventListener("click", () => act(() => befehl("zustand.laden")));
  // Geht die Tastatur aus der Leiste (Suche, Esc): Fokus dort weg. cog sagt WebKit nie, dass eine Fläche die Tastatur
  // verliert; sonst bliebe der Fokusrahmen (Tab) am Knopf stehen.
  function fokusWeg() {
    const a = document.activeElement;
    if (a && a !== document.body && $("dock").contains(a)) a.blur();
  }
  $("suche").addEventListener("click", () => { fokusWeg(); act(() => befehl("suche.oeffnen")); });
  $("fenster").addEventListener("click", () => {
    fokusWeg();
    act(() => befehl("suche.neues_fenster", { ausgabe: output }));
  });
  $("anpassen").addEventListener("click", () => {
    if ($("anpassen").getAttribute("aria-disabled") === "true") return;
    act(() => anpassenAktiv ? befehl("aufteilung.abbrechen") : befehl("aufteilung.anpassen", { ausgabe: output }));
  });
  $("anpassen-name").addEventListener("input", nameStatus);
  $("anpassen-name").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); anpassenSpeichern(); }
    else if (e.key === "Escape") { e.preventDefault(); act(() => befehl("aufteilung.abbrechen")); }
  });
  $("anpassen-speichern").addEventListener("click", anpassenSpeichern);
  $("anpassen-abbrechen").addEventListener("click", () => act(() => befehl("aufteilung.abbrechen")));
  $("merken").addEventListener("click", () => act(() => befehl("favorit.umschalten")));
  $("einst").addEventListener("click", () => act(() => befehl("einstellungen.oeffnen")));
  $("inbox").addEventListener("click", () => act(() => befehl("inbox.oeffnen")));
  // Gerätesymbole: Klick öffnet den passenden Bereich der Einstellungen
  ["netz", "bluetooth", "ton", "akku"].forEach((id) => {
    $(id).addEventListener("click", () => act(() => befehl("einstellungen.oeffnen", { bereich: $(id).dataset.bereich })));
  });
  $("ein-aus").addEventListener("click", () => energie(!energieOffen));
  $("sperren").addEventListener("click", energieBefehl("sperre.sperren", null));
  $("neustart").addEventListener("click", energieBefehl("energie.neustart", "leiste.neustart_laeuft"));
  $("ausschalten").addEventListener("click", energieBefehl("energie.ausschalten", "leiste.aus_laeuft"));
  // Esc: schließt das Energie-Menü; sonst geht die Tastatur zurück an die gewählte Kachel (Super+Enter holt sie her).
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (energieOffen) { energie(false); return; }
    if (e.defaultPrevented || anpassenAktiv || !state || state.gesperrt) return;
    fokusWeg();
    act(() => befehl("leiste.fokus_ende"));
  });
  // Leiste als Ebene (Vorschlag 8): Ein Klick gibt ihr die Tastatur, ohne dass ein Fenster den Fokus verliert. Als
  // Fenster schloss genau das die offene Suche (der Daemon sieht den Fokuswechsel); hier sagt es die Leiste selbst.
  document.addEventListener("pointerdown", (e) => {
    const o = state && ausgabe();
    if (!o || !o.leiste_ebene || !state.suche_offen || e.target.closest("#suche, #fenster")) return;
    befehl("suche.schliessen").catch(() => {});
  }, true);
  document.addEventListener("click", (e) => {
    if (energieOffen && !$("energie").contains(e.target)) energie(false);
  });
  window.addEventListener("resize", () => { if (energieOffen) umbau(energieNachfuehren); });
  // Rechtsklick auf die Leiste: Einstellungen, gleich im Bereich "Leiste" (Farbe, Form, Elemente)
  $("dock").addEventListener("contextmenu", (e) => {
    e.preventDefault();
    act(() => befehl("einstellungen.oeffnen", { bereich: "leiste" }));
  });

  async function loop() {
    let version = -1;
    for (;;) {
      try {
        state = await api("GET", "/api/state?since=" + version);
        version = state.version;
        render();
      } catch (e) {
        if (state) msg(T("leiste.verbindung", { fehler: e.message }));
        await new Promise((r) => setTimeout(r, 1000));
      }
    }
  }
  loop();
})();
