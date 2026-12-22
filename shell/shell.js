"use strict";
// One-Humanity-Leiste unten, oben (PLAN.md 3y), links oder rechts (3zd) – selbst eine Webview. Elemente nach Einstellung (state.leiste) an
// drei Orten: Desktops (im Kleinen), Neues Fenster, Aufteilungen, Anpassen, Aktives Fenster, Favoriten, Netz,
// Bluetooth, Ton, Akku, Uhr, Inbox, Anheften, Einstellungen, Ein/Aus. Jedes Element ist optional; Gerätesymbole
// erscheinen nur, wenn es das Gerät gibt (state.geraete). Gruppen (Ansicht | Aktives Fenster | Favoriten | System)
// trennt ein feiner Strich.
// Seit 10.12. (PLAN.md 3p): Fenster nur als Farben, keine Logos und keine Namen in der Leiste.
// Texte zeigt die Leiste nur bei Fehlern (8.12. abends: keine Tipps, keine Hinweise der Apps, keine Bestätigungen).
// Mit unserem cog ab Patch 0009 (outputs[].leiste_plus) ist die Seite höher als die Leiste (der Raum darüber ist
// durchsichtig), und die Leiste kann sich ausblenden (state.leiste.ausblenden). Schmale Bildschirme: eng-1 bis eng-8.
// Links oder rechts (cog ab Patch 0021) stehen die Orte untereinander; Menüs und Texte stehen im durchsichtigen Raum
// daneben, und die Leiste meldet dem Daemon, wo (leiste.raum): Nur dort nimmt ihr cog dann Klicks an.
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
    "leiste.aktiv": "Aktives Fenster",
    "leiste.schliessen": "Fenster schließen (Super+Q)",
    "leiste.feld_frei": "Freies Feld: hier ein Fenster öffnen",
    "leiste.desktop_n": "Desktop {nr} von {n} (Rechtsklick: Aufteilung)",
    "leiste.anheften_an": "Leiste angeheftet – klicken: automatisch ausblenden",
    "leiste.anheften_aus": "Leiste blendet sich aus – klicken: anheften",
    "leiste.layout_wahl": "Aufteilung wählen",
    "leiste.desktops": "Desktops",
    "leiste.aufteilung": "Aufteilung",
    "leiste.fenster": "Neues Fenster in dieser Ansicht (Super+N); auf ein Fenster gezogen teilt es dessen Feld",
    "leiste.fenster_kurz": "Neues Fenster",
    "leiste.anpassen": "Aufteilung anpassen: Ränder ziehen, als eigene speichern (Super+R)",
    "leiste.anpassen_aus": "Anpassen beenden, ohne zu speichern",
    "anpassen.gruppe": "Aufteilung anpassen",
    "anpassen.text": "Ränder ziehen",
    "anpassen.name": "Name der eigenen Aufteilung (A–Z, 0–9, _ . -)",
    "anpassen.speichern": "Speichern",
    "anpassen.abbrechen": "Abbrechen",
    "anpassen.name_falsch": "Name: A–Z, a–z, 0–9, _ . - (ohne Leerzeichen, höchstens 64)",
    "leiste.favoriten": "Favoriten",
    "leiste.merken": "Aktives Fenster als Favorit merken (Super+M)",
    "leiste.merken_nicht": "Merken geht bei Webseiten (das aktive Fenster ist keine)",
    "leiste.gemerkt": "Gemerkt als Favorit {n} – klicken entfernt ihn",
    "leiste.einstellungen": "Einstellungen",
    "leiste.ein_aus": "Ein/Aus",
    "leiste.sperren": "Sperren",
    "leiste.neustart": "Neu starten",
    "leiste.ausschalten": "Ausschalten",
    "leiste.verbindung": "Verbindung: {fehler}",
    "leiste.kein_token": "Kein Token – Leiste nur vom Daemon aus startbar.",
    "leiste.sicherer_start": "Der Desktop startete {n}-mal nicht richtig und beginnt diesmal leer.",
    "leiste.nicht_geladen": "Die Fenster vom letzten Mal ließen sich nicht öffnen.",
    "leiste.layouts_fehler": "Eigene Aufteilungen ließen sich nicht laden; die anderen gehen weiter.",
    "leiste.unverschluesselt": "Unverschlüsselt: ",
    "leiste.desktop_zurueck": "Voriger Desktop",
    "leiste.desktop_weiter": "Nächster Desktop",
    "leiste.arbeitsraum": "Arbeitsraum {name}",
    "leiste.zurueck": "Zurück (Alt+←)",
    "leiste.zurueck_nicht": "Zurück: noch nichts davor",
    "leiste.unsicher": "unverschlüsselt",
    "leiste.anpassen_menue": "Anpassen",
    "layout.full": "Voll", "layout.halves": "Hälften", "layout.thirds": "Drittel (1/3 + 2/3)",
    "layout.columns": "Spalten (3 × 1/3)", "layout.quarters": "Viertel (2 × 2)",
    "layout.sixths": "Sechstel (3 × 2)", "layout.eighths": "Achtel (4 × 2)", "layout.ninths": "Neuntel (3 × 3)",
    "layout.ansicht": "Eigene Ansicht",
    "layout.zusammen": "{n} Felder, links groß",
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
    "geraet.ton": "Lautstärke {p}\u00a0%",
    "geraet.stumm": "Ton aus",
    "geraet.rad": "Mausrad: lauter/leiser",
    "geraet.akku": "Akku {p}\u00a0%",
    "geraet.akku_laedt": "Akku {p}\u00a0%, lädt",
    "geraet.akku_netz": "Akku {p}\u00a0%, am Netzteil",
    "geraet.akku_voll": "Akku voll, am Netzteil",
    "geraet.akku_niedrig": "Akku {p}\u00a0% – bald aufladen",
  }, {
    "leiste.zustand_laden": "Load last state anyway",
    "leiste.aktiv": "Active window",
    "leiste.schliessen": "Close window (Super+Q)",
    "leiste.feld_frei": "Free field: open a window here",
    "leiste.desktop_n": "Desktop {nr} of {n} (right-click: layout)",
    "leiste.anheften_an": "Bar pinned – click to hide it automatically",
    "leiste.anheften_aus": "Bar hides itself – click to pin it",
    "leiste.layout_wahl": "Choose a layout",
    "leiste.desktops": "Desktops",
    "leiste.aufteilung": "Layout",
    "leiste.fenster": "New window in this view (Super+N); drag it onto a window to split its field",
    "leiste.fenster_kurz": "New window",
    "leiste.anpassen": "Adjust layout: drag the edges, save as your own (Super+R)",
    "leiste.anpassen_aus": "Stop adjusting without saving",
    "anpassen.gruppe": "Adjust layout",
    "anpassen.text": "Drag the edges",
    "anpassen.name": "Name of your layout (A–Z, 0–9, _ . -)",
    "anpassen.speichern": "Save",
    "anpassen.abbrechen": "Cancel",
    "anpassen.name_falsch": "Name: A–Z, a–z, 0–9, _ . - (no spaces, at most 64)",
    "leiste.favoriten": "Favourites",
    "leiste.merken": "Save the active window as a favourite (Super+M)",
    "leiste.merken_nicht": "Only web pages can be saved (the active window is not one)",
    "leiste.gemerkt": "Saved as favourite {n} – click to remove",
    "leiste.einstellungen": "Settings",
    "leiste.ein_aus": "Power",
    "leiste.sperren": "Lock",
    "leiste.neustart": "Restart",
    "leiste.ausschalten": "Shut down",
    "leiste.verbindung": "Connection: {fehler}",
    "leiste.kein_token": "No token – the bar can only be started by the daemon.",
    "leiste.sicherer_start": "The desktop failed to start {n} times, so it starts empty this time.",
    "leiste.nicht_geladen": "The windows from last time couldn’t be reopened.",
    "leiste.layouts_fehler": "Your own layouts couldn’t be loaded; the others still work.",
    "leiste.unverschluesselt": "Not encrypted: ",
    "leiste.zurueck": "Back (Alt+←)",
    "leiste.zurueck_nicht": "Back: nothing before this yet",
    "leiste.unsicher": "not encrypted",
    "leiste.anpassen_menue": "Adjust",
    "leiste.desktop_zurueck": "Previous desktop",
    "leiste.desktop_weiter": "Next desktop",
    "leiste.arbeitsraum": "Workspace {name}",
    "layout.full": "Full", "layout.halves": "Halves", "layout.thirds": "Thirds (1/3 + 2/3)",
    "layout.columns": "Columns (3 × 1/3)", "layout.quarters": "Quarters (2 × 2)",
    "layout.sixths": "Sixths (3 × 2)", "layout.eighths": "Eighths (4 × 2)", "layout.ninths": "Ninths (3 × 3)",
    "layout.ansicht": "Custom view",
    "layout.zusammen": "{n} fields, large on the left",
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
    "geraet.ton": "Volume {p}\u00a0%",
    "geraet.stumm": "Muted",
    "geraet.rad": "Scroll: louder/quieter",
    "geraet.akku": "Battery {p}\u00a0%",
    "geraet.akku_laedt": "Battery {p}\u00a0%, charging",
    "geraet.akku_netz": "Battery {p}\u00a0%, plugged in",
    "geraet.akku_voll": "Battery full, plugged in",
    "geraet.akku_niedrig": "Battery {p}\u00a0% – charge soon",
  });
  window.Texte.anwenden(document);

  function layoutTitel(name) {
    // Ansichten für 5, 7 und 8 Fenster (ein Feld links groß, 22.12., PLAN.md 3zk): auch "~…", aber fest und von
    // niemandem selbst geteilt, also nach ihrer Feldzahl benannt
    if (state && (state.layouts_zusammen || []).indexOf(name) >= 0)
      return T("layout.zusammen", { n: (felder()[name] || []).length });
    // Eigene Ansicht (Felder geteilt, PLAN.md 3z): ohne Namen, intern "~<Raster>:<Felder>"
    if (typeof name === "string" && name.charAt(0) === "~") return T("layout.ansicht");
    const k = "layout." + name;
    const t = T(k);
    return t === k ? name : t;
  }

  // Element -> ID im Dokument
  const ELEMENT_ID = { desktops: "desktops", fenster: "fenster", layouts: "layouts",
    anpassen: "anpassen", adresse: "adresse", favoriten: "favoriten", netz: "netz", bluetooth: "bluetooth", ton: "ton",
    akku: "akku", uhr: "uhr", inbox: "inbox", anheften: "anheften", einstellungen: "einst", energie: "energie" };
  // Gruppen (7.12., 10.12.): Stehen an einem Ort Elemente zweier Gruppen nebeneinander, trennt sie ein feiner Strich
  // (zonenPflegen). Die Ansicht (Desktops im Kleinen, „+“, Aufteilungen), das aktive Fenster, die Favoriten und das
  // System sind so klar getrennt.
  const GRUPPE = { desktops: "ansicht", fenster: "ansicht", layouts: "ansicht", anpassen: "ansicht",
    adresse: "aktiv", favoriten: "favoriten", netz: "system", bluetooth: "system", ton: "system", akku: "system",
    uhr: "system", inbox: "system", anheften: "system", einst: "system", energie: "system" };
  // Ohne Einstellung im Zustand (älterer Daemon): eine schlichte Leiste
  const STANDARD = { farbe: "#000000", form: "schwebend", datum: true, sekunden: false, animationen: true,
    prozent: true, ausblenden: false,
    elemente: [{ name: "desktops", ort: "links" }, { name: "fenster", ort: "links" },
      { name: "favoriten", ort: "mitte" }] };
  const LEISTE_H = 52;          // = BAR_HEIGHT in core.py; darüber (Patch 0009) ein durchsichtiger Raum
  const LEISTE_B = 64;          // = LEISTE_BREITE in core.py: links oder rechts (Patch 0021), daneben ein Raum
  // Was beim Umbau gleitet: die Elemente in den Orten und die Trennstriche (nie Kinder davon: doppelte Bewegung)
  const AUSWAHL = ".zone > .el, #dock > .trenner";

  let state = null;
  let leiste = STANDARD;
  let ersterLauf = true;
  let imUmbau = false;
  // Lage halten (haltAnker): wie weit das Dock gerade neben der Mitte steht, und wo der Zeiger zuletzt war
  let haltVersatz = 0, zeigerX = -1, zeigerY = -1;
  // Rand der Leiste (renderRand): unten, oben, links oder rechts
  let rand = "unten";

  // Jede Änderung, die Elemente zeigt, versteckt oder verschiebt, läuft hierüber: die Leiste gleitet. Steht der
  // Zeiger auf der Leiste, bleibt dabei das Element unter ihm (oder das nächste), wo es war (haltAnker).
  function umbau(fn) {
    if (imUmbau || ersterLauf) {
      fn();
      return;
    }
    imUmbau = true;
    try {
      // Den Anker erst hier suchen: flip hat laufende Bewegungen schon beendet (ihre Lage gemessen), es zählt, wo die
      // Elemente am Ende stehen. Mittendrin reichte ein gerade breiter gewordenes Element (clip-path schneidet, das
      // Rechteck nicht) unsichtbar über seinen Nachbarn: Nach einem neuen Desktop galten die Bilder als unter dem
      // Zeiger, nicht „+“, und „+“ rückte doch weg (10.12., Schritt 3 von test_leiste_halten)
      B.flip($("dock"), AUSWAHL, () => {
        const anker = haltAnker();
        fn();
        haltNachziehen(anker);
      }, { hintergrund: $("dock-hg"), senkrecht: senkrecht() });
    } finally {
      imUmbau = false;
    }
  }

  // Fehler (seit 8.12. abends der einzige Text der Leiste): warnfarben in der Mitte, nach 6 s wieder weg
  let msgTimer = null;
  function msg(text) {
    clearTimeout(msgTimer);
    umbau(() => {
      const m = $("msg");
      m.textContent = text || "";
      m.title = text || "";
      m.hidden = !text;
      zonenPflegen();
      einpassen();
      energieNachfuehren();
    });
    raumMelden();
    if (text) msgTimer = setTimeout(() => msg(""), 6000);
    // Ausgeblendet: Meldungen holen die Leiste (sonst sähe sie niemand); danach geht sie wieder
    if (text && versteckt()) zeigenWunsch(true);
    else if (!text && ausblendModus() && !zeigerDrin) verbergenBald();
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

  // Ohne Bestätigung (8.12. abends, deine Rückmeldung: die Texte unten verwirrten): Was ein Klick bewirkt, sieht man
  // an der Leiste und den Fenstern; nur ein Fehler steht kurz da. Hinweise der Apps stehen seit 9.12. in der Suche.
  async function act(fn) {
    try {
      if (!$("msg").hidden) msg("");
      await fn();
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

  // Leiste links oder rechts (PLAN.md 3zd): Die Orte stehen untereinander; was sonst entlang x geht (Lage halten,
  // Rücken, Messen), geht dann entlang y (achse: Anfang, Ende und Länge eines Rechtecks entlang der Leiste).
  function senkrecht() {
    return document.body.classList.contains("seite");
  }
  function achse(r) {
    return senkrecht() ? { a: r.top, b: r.bottom, l: r.height } : { a: r.left, b: r.right, l: r.width };
  }
  // Rand: so, wie der Daemon dieses cog gestartet hat (outputs[].leiste_rand; ein älterer Daemon meldet nur
  // leiste_oben). shell.css spiegelt oben und stellt links und rechts die Orte untereinander.
  function renderRand(o) {
    if (o) rand = o.leiste_rand || (o.leiste_oben ? "oben" : "unten");
    const c = document.body.classList;
    c.toggle("oben", rand === "oben");
    c.toggle("seite", rand === "links" || rand === "rechts");
    c.toggle("links", rand === "links");
    c.toggle("rechts", rand === "rechts");
  }

  function alleKacheln() {
    return (state.outputs || []).reduce((a, o) => a.concat(o.tiles), []);
  }

  function felder() {
    return state.layout_felder || {};
  }

  // Layout-Symbol: die Felder als kleine runde Flächen (Prozentangaben über CSSOM, CSP-konform).
  // farben (Feldnummer -> app_farbe): Felder mit einer App in deren Farbe (aktive Aufteilung, feldFarben).
  function ikon(name, farben) {
    const box = el("span", { className: "ikon" });
    (felder()[name] || []).forEach((f, i) => {
      const x = el("i");
      const fa = farben ? farben[i] : null;
      if (fa === FREI) x.className = "frei";
      else if (fa) faerben(x, fa);
      x.style.left = (f[0] * 100) + "%";
      x.style.top = (f[1] * 100) + "%";
      x.style.width = ((f[2] - f[0]) * 100) + "%";
      x.style.height = ((f[3] - f[1]) * 100) + "%";
      box.appendChild(x);
    });
    return box;
  }

  // Farben der Apps (7.12., Wunsch): Der Daemon gibt jeder Kachel einer mitgelieferten App deren Farbe mit (apps.py,
  // farbe_der_kachel), je eine für dunkle und helle Leisten, die sich vom Grund abhebt. Die Leiste zeigt sie in den
  // Feldern der aktiven Aufteilung und als Punkte unter den Desktops; welche gilt, sagt shell.css (body.leiste-hell).
  const FARBE = /^#[0-9a-f]{6}$/i;
  const FREI = "frei";              // Feld ohne Kachel (im Symbol blass)
  function appFarbe(t) {
    const f = t && t.app_farbe;
    return f && FARBE.test(f.dunkel || "") && FARBE.test(f.hell || "") ? f : null;
  }
  function faerben(e, f) {
    e.className = "app";
    e.style.setProperty("--app", f.dunkel);
    e.style.setProperty("--app-hell", f.hell);
  }
  function kachelVon(o, id) {
    return o.tiles.find((t) => t.id === id) || null;
  }
  // Feldnummer -> Farbe auf dem sichtbaren Desktop (seit 10.12. hat jedes Fenster eine, fensterFarbe; FREI: keine
  // Kachel); null, wenn er eine
  // andere Aufteilung zeigt (übrige Kacheln einzeln).
  function feldFarben(o) {
    const s = o && o.seiten && o.seiten[o.seite];
    if (!s || s.layout !== o.layout) return null;
    const farben = new Array((felder()[o.layout] || []).length).fill(FREI);
    o.tiles.forEach((t) => {
      if (t.seite === o.seite && t.slot < farben.length) farben[t.slot] = fensterFarbe(t);
    });
    return farben;
  }
  // Vorschau (7.12. spät, Wunsch): Jede andere Aufteilung zeigt schon vor dem Klick, welche App in welches Feld käme
  // (state outputs[].vorschau, layout.felder_vorschau im Daemon).
  function vorschauFarben(o, name) {
    const v = o && o.vorschau && o.vorschau[name];
    return Array.isArray(v) ? v.map((id) => (id ? fensterFarbe(kachelVon(o, id)) : FREI)) : null;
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

  // Nur umhängen, was sich ändert. Nimmt man das Element unter dem Zeiger aus dem DOM (auch nur kurz), vergisst WebKit
  // es: Verlässt der Zeiger die Leiste danach ohne weitere Bewegung in ihr, kommt kein mouseleave (die ausgeblendete
  // Leiste blieb nach einem Klick auf Anheften stehen, 7.12.). Ein Knopf mit Tastaturfokus verlöre ihn auch.
  function kinderSetzen(zone, liste) {
    const jetzt = zone.children;
    if (jetzt.length === liste.length && liste.every((e, i) => jetzt[i] === e)) return;
    zone.replaceChildren(...liste);
  }

  let leisteKey = "";
  function renderLeiste() {
    const cfg = state.leiste || STANDARD;
    const k = JSON.stringify([cfg, rand]);
    if (k === leisteKey) return;
    leisteKey = k;
    leiste = cfg;
    geraetKey = "";
    B.setzen(cfg.animationen);
    document.body.classList.toggle("still", !cfg.animationen);     // CSS: Tipp-Blase, Ausblenden ohne Bewegung
    $("dock-hg").style.backgroundColor = cfg.farbe;
    document.documentElement.style.setProperty("--leiste", cfg.farbe);   // auch für das Ein/Aus-Menü
    // Standard: dunkle Leiste mit heller Schrift; helle Leistenfarbe -> dunkle Schrift und Flächen
    document.body.classList.toggle("leiste-hell", helligkeit(cfg.farbe) >= 150);
    document.body.classList.toggle("breit", cfg.form === "breit");
    // Elemente auf die Orte verteilen (Reihenfolge der Liste); Hinweis, Anpassen und Meldung immer in der Mitte, bei
    // der senkrechten Leiste im Raum daneben (#seitenfeld, PLAN.md 3zd: in 50 px passt kein Text)
    const seite = senkrecht();
    const texte = [$("hinweis"), $("anpassen-leiste"), $("msg")];
    const orte = { links: [], mitte: seite ? [] : texte.slice(0, 2), rechts: [] };
    const gezeigt = new Set();
    cfg.elemente.forEach((e) => {
      const id = ELEMENT_ID[e.name];
      if (id && orte[e.ort] && !gezeigt.has(id)) {
        orte[e.ort].push($(id));
        gezeigt.add(id);
      }
    });
    if (!seite) orte.mitte.push($("msg"));
    Object.keys(ELEMENT_ID).forEach((name) => {
      const id = ELEMENT_ID[name];
      if (!gezeigt.has(id) && $(id).parentNode !== $("vorrat")) $("vorrat").appendChild($(id));
    });
    kinderSetzen($("z-links"), orte.links);
    kinderSetzen($("z-mitte"), orte.mitte);
    kinderSetzen($("z-rechts"), orte.rechts);
    kinderSetzen($("seitenfeld"), seite ? texte : []);
    if (!gezeigt.has("energie")) energie(false);
  }

  function gezeigt(id) {
    return $(id).parentNode !== $("vorrat");
  }

  // Leere Orte ausblenden; Trennstriche nur zwischen zwei gefüllten Orten (Form "schwebend"). Innerhalb eines Ortes
  // bekommt das erste Element einer neuen Gruppe einen feinen Strich davor (Klasse gruppe-neu, shell.css).
  function zonenPflegen() {
    const voll = ["z-links", "z-mitte", "z-rechts"].map((id) => {
      let vorher = null;
      Array.from($(id).children).forEach((c) => {
        const g = GRUPPE[c.id] || null;
        const sichtbar = !c.hidden && getComputedStyle(c).display !== "none";
        c.classList.toggle("gruppe-neu", !!(sichtbar && g && vorher && g !== vorher));
        if (sichtbar) vorher = g || vorher;
      });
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
    // Ein kurzer Satz ohne Technik, der in den Raum der Leiste passt (etwa 60 Zeichen); was genau nicht ging (Datei,
    // Feld, Grund und wohin die Datei beiseitegelegt ist, vom Daemon), steht im title. Bis 21.12. stand das in der
    // Leiste und brach mitten im Wort ab: „layouts.json ungültig – layouts.x: Feld 2 ü…“
    $("hinweis-text").textContent = z.sicherer_start ? T("leiste.sicherer_start", { n: z.fehlstarts })
      : z.fehler ? T("leiste.nicht_geladen") : T("leiste.layouts_fehler");
    $("hinweis-text").title = z.sicherer_start ? $("hinweis-text").textContent : z.fehler || lf;
    $("hinweis-laden").hidden = !(z.ladbar && (z.sicherer_start || z.fehler));
  }

  // --- Fenster: Name (zum Vorlesen und im title), Farbe ----------------------------------------------------------
  // Name: die App; eine installierte App mit dem Namen aus ihrem Manifest, eine Datei mit ihrem Namen, ein Programm mit
  // seinem (alles nur als Text); eine Webseite mit ihrer Domain. host: Domain einer Webseite (auch einer App, die auf
  // eine Webseite gegangen ist) als Punycode (URL.hostname), unsicher über http.
  function fensterInfo(t) {
    const f = appFarbe(t);
    const url = t.current_url || t.url || "";
    const inApp = t.art === "app" && /^oneapp:/i.test(url);
    let host = "", unsicher = false, voll = "";
    if (t.art === "web" || (t.art === "app" && !inApp)) {
      try {
        const u = new URL(url);
        host = u.hostname.replace(/^www\./, "");
        unsicher = u.protocol !== "https:";
        voll = u.origin;
      } catch (e) { host = ""; }
    }
    let name;
    if (f) name = f.titel;
    else if (host) name = host;
    else if (t.art === "app") name = t.titel || t.app || "App";
    else if (t.art === "ansicht") name = t.titel || T("system.ansicht", { name: "" });
    else if (t.art === "programm") name = t.titel || t.programm || "?";   // Desktop-Programm (3i S4): Name als Text
    else if (t.art === "web") name = kurz(url);
    else {
      const k = "system." + t.art, tx = T(k);
      name = tx === k ? t.art : tx;
    }
    return { name: String(name || "?"), host: host, unsicher: unsicher, voll: voll };
  }
  // Farbe jedes Fensters (10.12.): state tiles[].farbe (apps.py, farbe_des_fensters), je eine für dunkle und helle
  // Leisten, die sich vom Grund abhebt; geprüft (#rrggbb), gesetzt nur über CSSOM (CSP). Ohne (älterer Daemon): die der
  // App, sonst neutral. Favoriten tragen die Farbe der Kachel, die sie öffnen.
  function farbeOk(f) {
    return f && FARBE.test(f.dunkel || "") && FARBE.test(f.hell || "") ? f : null;
  }
  function fensterFarbe(t) {
    return t ? farbeOk(t.farbe) || farbeOk(t.app_farbe) : null;
  }
  function schriftAuf(hex) {
    return helligkeit(hex) >= 150 ? "#000000" : "#ffffff";
  }
  function farbeSetzen(e, f) {
    e.classList.toggle("farbig", !!f);
    if (!f) return;
    e.style.setProperty("--f", f.dunkel);
    e.style.setProperty("--f-hell", f.hell);
    e.style.setProperty("--f-z", schriftAuf(f.dunkel));
    e.style.setProperty("--f-z-hell", schriftAuf(f.hell));
  }
  function kachelSchliessen(id) {
    fokusWeg();
    act(() => api("DELETE", "/api/tiles/" + encodeURIComponent(id)));
  }

  // --- Aktives Fenster (10.12., PLAN.md 3p) ----------------------------------------------------------------------
  // Liegt das aktive Fenster auf diesem Bildschirm: seine Farbe (wie sein Feld in den Desktops), Zurück (in der Seite
  // oder im Feld, PLAN.md 3n: kachel.zurueck), bei Webseiten die Domain, und Schließen. Zurück steht immer da, blass,
  // solange es nichts davor gibt (10.12. abends, PLAN.md 3t: erschien er nur, wenn es ging, fand man ihn nicht); nur
  // bei Programmen nicht, dort gehört Zurück dem Programm.
  // Die Domain nur als Text (Schutz vor Täuschung: cog öffnet Popups im selben Fenster). URL.hostname liefert IDN als
  // Punycode (xn--…), so fallen ähnlich aussehende Zeichen auf. Passt eine Domain nicht, fällt ihr Anfang weg, nicht
  // ihr Ende: Bei "bank.de.anmelden.example" bleibt "…anmelden.example" stehen (6.12.). Über http warnfarben.
  let adrKey = "", adrText = "", adrId = null;
  function vorneKuerzen(e, text) {
    e.textContent = text;
    // Senkrecht (PLAN.md 3zd) steht die Domain hochkant: dann zählt die Höhe
    const passt = senkrecht() ? () => e.scrollHeight <= e.clientHeight : () => e.scrollWidth <= e.clientWidth;
    if (!text || e.clientWidth === 0 || passt()) return;
    let lo = 1, hi = text.length - 1;        // kleinste Zahl Zeichen, die vorne wegfallen müssen
    while (lo < hi) {
      const mitte = (lo + hi) >> 1;
      e.textContent = "…" + text.slice(mitte);
      if (passt()) hi = mitte; else lo = mitte + 1;
    }
    e.textContent = "…" + text.slice(lo);
  }
  function zeigeAdresse() {
    vorneKuerzen($("adresse-text"), adrText);
  }
  function renderAdresse(o) {
    const t = (o && o.tiles.find((x) => x.id === state.focused_tile)) || null;
    const info = t ? fensterInfo(t) : null;
    const f = fensterFarbe(t);
    const k = JSON.stringify([t ? t.id : null, info, f, !!(t && t.zurueck)]);
    if (k === adrKey) return;
    adrKey = k;
    const a = $("adresse");
    a.hidden = !t;
    adrId = t ? t.id : null;
    adrText = info ? info.host : "";
    if (!t) return;
    a.classList.toggle("unsicher", info.unsicher);
    const zr = $("adr-zurueck");
    zr.hidden = t.art === "programm";
    zr.setAttribute("aria-disabled", String(!t.zurueck));
    zr.title = T(t.zurueck ? "leiste.zurueck" : "leiste.zurueck_nicht");
    farbeSetzen($("adr-farbe"), f);
    $("adr-domain").hidden = !info.host;
    $("adr-domain").title = info.voll ? (info.unsicher ? T("leiste.unverschluesselt") : "") + info.voll : "";
    const name = info.unsicher ? info.name + " (" + T("leiste.unsicher") + ")" : info.name;
    a.setAttribute("aria-label", T("leiste.aktiv") + ": " + name);
    zeigeAdresse();
  }

  // --- Desktops im Kleinen (10.12., PLAN.md 3p; deine Rückmeldung: die Leiste ergab keinen Sinn – keine Logos, die
  // Farben, leicht neue Fenster, nie Überlappungen) ------------------------------------------------------------------
  // Jeder Desktop ist ein kleines Bild seiner Aufteilung im Seitenverhältnis der Fläche, jedes Fenster ein Feld in
  // seiner Farbe, freie Felder blass. Der sichtbare Desktop ist umrandet, die anderen leiser; das aktive Fenster trägt
  // einen Ring. Namen nur zum Vorlesen (aria-label, title). Klick auf ein Fenster: nach vorn (kachel.zeigen, sein
  // Desktop wird sichtbar); auf ein freies Feld: die Suche dort (suche.feld), was sie öffnet, kommt in dieses Feld.
  // Ziehen (ab ZUG_AB px) auf ein anderes Fenster: beide tauschen die Plätze (kachel.tauschen), auch über Desktops;
  // auf ein freies Feld: dorthin (POST /api/tiles/<id>/move); Esc bricht ab. Mittlere Maustaste oder Entf: schließen.
  // Rechtsklick: die Aufteilungen (#layout-wahl). Solange der Zeiger auf „+“ liegt (plusZeigt), zeigen die Bilder, wie
  // es mit einem weiteren Fenster aussähe (state outputs[].neu, layout.naechstes im Daemon): das kommende Feld
  // gestrichelt in der Akzentfarbe; käme ein Desktop dazu, „+“ selbst (es ist so groß wie ein Bild).
  // Bis DESKTOPS_KOMPAKT stehen alle da, darüber nur der sichtbare mit ‹ 4 / 16 › (eng-4: ab DESKTOPS_ENG, eng-8: ab
  // zwei). Bilder und Felder bleiben dieselben Elemente: Hover und Tastaturfokus gehen beim Neuzeichnen nicht verloren
  // (siehe kinderSetzen).
  const DESKTOPS_KOMPAKT = 9, DESKTOPS_ENG = 4;
  const MINI_H = 28;                     // Höhe der Bilder (wie die Knöpfe der Leiste); die Breite folgt der Fläche
  const MINI_B_SEITE = 40;               // senkrecht (PLAN.md 3zd): Breite der Bilder; die Höhe folgt der Fläche
  const ZUG_AB = 6;
  let deskKey = "";
  let plusZeigt = false;                 // Zeiger (oder Tastatur) auf „+“: Vorschau des nächsten Fensters
  const feldKnoepfe = new Map();         // Kennung der Kachel -> ihr Feld
  const freiKnoepfe = new Map();         // Nummer eines freien Feldes -> sein Knopf
  const minis = [];                      // je Desktop ein Bild
  let neuFeld = null, blaettern = null;

  function miniMass(o) {
    const r = o.rect || {};
    const seite = senkrecht();
    const w = (r.w | 0) - (seite && !o.leiste_aus ? LEISTE_B : 0);
    const h = (r.h | 0) - (!seite && !o.leiste_aus ? LEISTE_H : 0);
    const v = h > 0 && w > 0 ? w / h : 16 / 9;
    if (seite) return { b: MINI_B_SEITE, h: Math.round(Math.max(20, Math.min(40, MINI_B_SEITE / v))) };
    return { b: Math.round(Math.max(34, Math.min(64, MINI_H * v))), h: MINI_H };
  }
  // Felder einer Aufteilung als Bruchteile [x0, y0, x1, y1]; beim Anpassen die des Entwurfs
  function feldLagen(s) {
    if (s.entwurf && state.anpassen && Array.isArray(state.anpassen.felder)) return state.anpassen.felder;
    return felder()[s.layout] || [[0, 0, 1, 1]];
  }
  function lageSetzen(e, f) {
    e.style.left = (f[0] * 100) + "%";
    e.style.top = (f[1] * 100) + "%";
    e.style.width = ((f[2] - f[0]) * 100) + "%";
    e.style.height = ((f[3] - f[1]) * 100) + "%";
  }
  function feldKnopf(id) {
    let b = feldKnoepfe.get(id);
    if (b) return b;
    b = el("button", { type: "button", className: "feld" });
    b.dataset.kachel = id;
    b.addEventListener("pointerdown", feldZugStart);
    b.addEventListener("click", () => {
      if (zugGerade) {                     // eben gezogen: kein Klick
        zugGerade = false;
        return;
      }
      fokusWeg();
      act(() => befehl("kachel.zeigen", { id: id }));
    });
    b.addEventListener("mousedown", (e) => { if (e.button === 1) e.preventDefault(); });
    b.addEventListener("auxclick", (e) => {
      if (e.button !== 1) return;
      e.preventDefault();
      kachelSchliessen(id);
    });
    b.addEventListener("keydown", (e) => {
      if (e.key !== "Delete") return;
      e.preventDefault();
      kachelSchliessen(id);
    });
    feldKnoepfe.set(id, b);
    return b;
  }
  function freiKnopf(nr) {
    let b = freiKnoepfe.get(nr);
    if (b) return b;
    b = el("button", { type: "button", className: "feld frei" });
    b.dataset.frei = String(nr);
    b.addEventListener("click", () => {
      fokusWeg();
      act(() => befehl("suche.feld", { feld: nr, ausgabe: output }));
    });
    freiKnoepfe.set(nr, b);
    return b;
  }
  function blaetterKnopf(text, befehlName) {
    const b = el("button", { type: "button", className: "desk pfeil bl" }, [el("span", { className: "nr" }, [text])]);
    b.addEventListener("click", () => act(() => befehl(befehlName, { ausgabe: output })));
    return b;
  }
  function renderDesktops(o) {
    const box = $("desktops");
    box.hidden = !o;
    if (!o) {
      deskKey = "";
      return;
    }
    const anpassen = !!(state.anpassen && state.anpassen.ausgabe === o.name);
    const neu = o.neu && Array.isArray(o.neu.seiten) && o.neu.seiten.length ? o.neu : null;
    const vor = plusZeigt && !anpassen ? neu : null;
    const jetzt = o.seiten && o.seiten.length ? o.seiten : [{ layout: o.layout, kacheln: [] }];
    // Vorschau mit so vielen Bildern wie jetzt: Die Leiste behält ihre Breite, „+“ bleibt unter dem Zeiger (sonst
    // rückte es weg, die Vorschau endete, es käme zurück …). Einen Desktop, den es erst mit dem neuen Fenster gäbe
    // (immer der letzte, ganz für das neue Fenster), zeigt „+“ selbst; fallen Desktops zusammen, bleiben leere Plätze.
    const kommt = !!vor && vor.seite >= jetzt.length;
    const seiten = vor ? jetzt.map((_s, i) => vor.seiten[i] || null) : jetzt;
    const einzeln = (vor ? vor.seiten.length : jetzt.length) === 1;
    const zeigen = vor && !kommt ? vor.seite : o.seite;      // beim Blättern: das Bild, in das es käme
    const mass = miniMass(o);
    const k = JSON.stringify([seiten, o.seite, zeigen, kommt, state.focused_tile, vor ? vor.feld : null,
      anpassen ? state.anpassen.felder : null, mass, o.tiles.map((t) => [t.id, t.slot, fensterFarbe(t), fensterInfo(t)])]);
    if (k === deskKey) return;
    deskKey = k;
    const n = jetzt.length;
    box.classList.toggle("viele", n > DESKTOPS_KOMPAKT);
    box.classList.toggle("etliche", n >= DESKTOPS_ENG);
    box.classList.toggle("mehrere", n > 1);
    document.body.style.setProperty("--mini-b", mass.b + "px");    // auch für „+“ (gleich groß)
    document.body.style.setProperty("--mini-h", mass.h + "px");
    $("fenster").classList.toggle("kommt", kommt);
    const bilder = seiten.map((s, i) => {
      if (!minis[i]) {
        minis[i] = el("div", { className: "mini" });
        minis[i].setAttribute("role", "group");
      }
      const m = minis[i];
      m.classList.toggle("sichtbar", i === o.seite);
      m.classList.toggle("gezeigt", i === zeigen);
      m.classList.toggle("leer", !s);
      if (!s) {
        m.setAttribute("aria-hidden", "true");
        m.removeAttribute("aria-label");
        m.title = "";
        kinderSetzen(m, []);
        return m;
      }
      m.removeAttribute("aria-hidden");
      const label = T("leiste.desktop_n", { nr: i + 1, n: n });
      m.setAttribute("aria-label", label);
      m.title = label;
      const lagen = feldLagen(s);
      const kinder = [], belegt = new Set();
      // Feld: Passen alle auf einen Desktop, ist es die Position der Kachel (Lücken möglich), das neue Fenster kommt
      // ins vorhergesagte; sonst zählt die Reihenfolge auf dem Desktop (layout.anordnen)
      // Vorschau zu „+“ mit einem Desktop: das Feld danach (felder; wächst die Aufteilung, ziehen die Fenster um)
      const felder = vor && Array.isArray(s.felder) && s.felder.length === s.kacheln.length ? s.felder : null;
      s.kacheln.forEach((id, j) => {
        const t = id === null ? null : kachelVon(o, id);
        const f = !einzeln ? j : felder ? felder[j] : id === null ? vor.feld : t ? t.slot : j;
        if (!(f >= 0 && f < lagen.length) || belegt.has(f) || (id !== null && !t)) return;
        belegt.add(f);
        if (id === null) {
          if (!neuFeld) {
            neuFeld = el("span", { className: "feld neu" });
            neuFeld.setAttribute("aria-hidden", "true");
          }
          lageSetzen(neuFeld, lagen[f]);
          kinder.push([f, neuFeld]);
          return;
        }
        const b = feldKnopf(id);
        const info = fensterInfo(t);
        const aktiv = t.id === state.focused_tile;
        farbeSetzen(b, fensterFarbe(t));
        b.classList.toggle("aktiv", aktiv);
        if (aktiv) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current");
        const name = info.unsicher ? info.name + " (" + T("leiste.unsicher") + ")" : info.name;
        b.setAttribute("aria-label", name);
        b.title = info.voll ? (info.unsicher ? T("leiste.unverschluesselt") : "") + info.voll : name;
        lageSetzen(b, lagen[f]);
        kinder.push([f, b]);
      });
      if (einzeln) {
        lagen.forEach((lage, f) => {
          if (belegt.has(f)) return;
          const b = freiKnopf(f);
          b.title = T("leiste.feld_frei");
          b.setAttribute("aria-label", b.title);
          b.disabled = anpassen;           // beim Anpassen sind die Felder ein Entwurf
          lageSetzen(b, lage);
          kinder.push([f, b]);
        });
      }
      kinderSetzen(m, kinder.sort((a, b) => a[0] - b[0]).map((x) => x[1]));
      return m;
    });
    minis.length = seiten.length;
    let liste = bilder;
    if (n > 1) {
      if (!blaettern) {
        blaettern = [blaetterKnopf("‹", "seite.zurueck"), el("span", { className: "desk-stand bl" }),
          blaetterKnopf("›", "seite.weiter")];
      }
      [[0, "leiste.desktop_zurueck"], [2, "leiste.desktop_weiter"]].forEach(([i, t]) => {
        blaettern[i].title = T(t);
        blaettern[i].setAttribute("aria-label", T(t));
      });
      blaettern[1].textContent = (o.seite + 1) + " / " + n;
      liste = [blaettern[0]].concat(bilder, [blaettern[1], blaettern[2]]);
    }
    kinderSetzen(box, liste);
    feldKnoepfe.forEach((_b, id) => { if (!kachelVon(o, id)) feldKnoepfe.delete(id); });
  }

  // Ziehen: Das Feld folgt dem Zeiger; Ziel ist das Feld unter dem Zeiger (Ring). Loslassen über einem Fenster tauscht,
  // über einem freien Feld verschiebt, sonst passiert nichts. Mit Pointer-Capture bleibt der Zug beim Feld, auch über
  // die Leiste hinaus.
  let feldZug = null;                    // { id, knopf, x0, y0, aktiv, ziel, pointerId }
  let zugGerade = false;                 // eben gezogen: der folgende click zählt nicht
  function feldZugStart(e) {
    if (e.button !== 0) return;
    const b = e.currentTarget;
    feldZug = { id: b.dataset.kachel, knopf: b, x0: e.clientX, y0: e.clientY, aktiv: false, ziel: null,
      pointerId: e.pointerId };
    try { b.setPointerCapture(e.pointerId); } catch (err) { /* ohne Capture: Ziehen nur über der Leiste */ }
  }
  document.addEventListener("pointermove", (e) => {
    const z = feldZug;
    if (!z || e.pointerId !== z.pointerId) return;
    const dx = e.clientX - z.x0, dy = e.clientY - z.y0;
    if (!z.aktiv) {
      if (Math.abs(dx) + Math.abs(dy) < ZUG_AB) return;
      z.aktiv = true;
      document.body.classList.add("ziehen");
      z.knopf.classList.add("zieht");
      if (layoutWahlOffen) layoutWahl(false);
    }
    z.knopf.style.translate = dx + "px " + dy + "px";
    let ziel = null;
    $("desktops").querySelectorAll(".feld[data-kachel], .feld[data-frei]").forEach((k) => {
      if (k === z.knopf || ziel || k.disabled) return;
      const r = k.getBoundingClientRect();
      if (e.clientX >= r.left && e.clientX < r.right && e.clientY >= r.top && e.clientY < r.bottom) ziel = k;
    });
    if (ziel !== z.ziel) {
      if (z.ziel) z.ziel.classList.remove("ziel");
      z.ziel = ziel;
      if (ziel) ziel.classList.add("ziel");
    }
  });
  function feldZugEnde(e, abbrechen) {
    const z = feldZug;
    if (!z || (e && e.pointerId !== z.pointerId)) return;
    feldZug = null;
    try { z.knopf.releasePointerCapture(z.pointerId); } catch (err) { /* schon frei */ }
    if (!z.aktiv) return;                // kein Zug: der Klick folgt
    zugGerade = true;
    setTimeout(() => { zugGerade = false; }, 0);    // kommt kein click (Esc, Abbruch), gilt der nächste wieder
    document.body.classList.remove("ziehen");
    z.knopf.classList.remove("zieht");
    z.knopf.style.translate = "";
    const ziel = z.ziel;
    if (ziel) ziel.classList.remove("ziel");
    if (!abbrechen && ziel && ziel.dataset.kachel && ziel.dataset.kachel !== z.id) {
      const mit = ziel.dataset.kachel;
      act(() => befehl("kachel.tauschen", { id: z.id, mit: mit }));
    } else if (!abbrechen && ziel && ziel.dataset.frei !== undefined) {
      const feld = Number(ziel.dataset.frei);
      act(() => api("POST", "/api/tiles/" + encodeURIComponent(z.id) + "/move", { output: output, slot: feld }));
    }
    if (ausblendModus() && !zeigerDrin) verbergenBald();
    haltLoesen();
  }
  document.addEventListener("pointerup", (e) => feldZugEnde(e, false));
  document.addEventListener("pointercancel", (e) => feldZugEnde(e, true));

  // „+“ (10.12.): Solange der Zeiger darauf liegt oder die Tastatur (Tab), zeigen die Desktops, wohin das nächste
  // Fenster käme. Auf dem Bildschirm gibt es dafür keine Vorschau mehr (11.12., PLAN.md 3u): Ein Klick legt die Ansicht
  // gleich um, und die Suche liegt im neuen Feld (suche.neues_fenster). Debians cog meldet das Verlassen der Leiste
  // nicht immer: Alle VORSCHAU_MS sieht sie nach, ob der Zeiger noch darauf liegt.
  const VORSCHAU_MS = 2000;
  let vorschauTimer = 0;
  function plusVorschau(an) {
    clearTimeout(vorschauTimer);
    vorschauTimer = 0;
    if (an === plusZeigt) return;
    plusZeigt = an;
    if (state) umbau(() => { renderDesktops(ausgabe()); zonenPflegen(); einpassen(); energieNachfuehren(); });
    if (an) vorschauTimer = setTimeout(nochmalVorschau, VORSCHAU_MS);
  }
  function nochmalVorschau() {
    vorschauTimer = 0;
    const f = $("fenster");
    if (!plusZeigt) return;
    if (!f.matches(":hover") && !(document.activeElement === f && tastaturFokus(f))) {
      plusVorschau(false);
      return;
    }
    vorschauTimer = setTimeout(nochmalVorschau, VORSCHAU_MS);
  }

  // „+“ ziehen (12.12., PLAN.md 3z): mit gedrückter Taste aus der Leiste auf den Bildschirm. Über einem Fenster zeigt
  // die System-Ebene die Hälfte an der nächsten Kante, über einem freien Feld das Feld; Loslassen teilt das Fenster dort
  // (bzw. nimmt das Feld), und die Suche liegt im neuen Feld. Wie beim Ziehen einer Datei aus Dateien kommen die
  // Bewegungen außerhalb der Leiste weiter hierher (Wayland gibt sie bis zum Loslassen der Fläche, auf der der Druck
  // begann). Die Lage geht in Zehntausendsteln der Seite an den Daemon (suche.plus_ziehen): der Reihe nach, höchstens
  // eine wartet und nimmt dann die neueste Lage; steht der Zeiger still, jede Sekunde dieselbe. Loslassen:
  // suche.plus_ablegen. Ohne Ziehen bleibt es ein Klick (suche.neues_fenster).
  const PLUS_SKALA = 10000, PLUS_GRENZE = 1000 * PLUS_SKALA;
  let plusZug = null;                    // { x0, y0, pointerId, aktiv, lage }
  let plusGezogen = false;               // eben gezogen: der folgende click zählt nicht
  let plusKette = Promise.resolve(), plusGeplant = false, plusTakt = 0;
  function plusLage(e) {
    const k = (v, n) => Math.max(-PLUS_GRENZE, Math.min(PLUS_GRENZE, Math.round(v / Math.max(1, n) * PLUS_SKALA)));
    return { x: k(e.clientX, innerWidth), y: k(e.clientY, innerHeight) };
  }
  function plusSenden() {
    if (plusGeplant || !plusZug || !plusZug.aktiv) return;
    plusGeplant = true;
    plusKette = plusKette.then(() => {
      plusGeplant = false;
      const z = plusZug;
      if (!z || !z.aktiv || !z.lage) return undefined;
      return befehl("suche.plus_ziehen", { ausgabe: output, x: z.lage.x, y: z.lage.y }).catch(() => {});
    });
  }
  function plusZugStart(e) {
    if (e.button !== 0 || !state || state.gesperrt) return;
    plusZug = { x0: e.clientX, y0: e.clientY, pointerId: e.pointerId, aktiv: false, lage: null };
    try { $("fenster").setPointerCapture(e.pointerId); } catch (err) { /* ohne Capture kommen sie trotzdem */ }
  }
  // Nicht e.buttons prüfen: cog meldet bei Bewegungen nie eine gedrückte Taste (wie in dateien.js)
  document.addEventListener("pointermove", (e) => {
    const z = plusZug;
    if (!z || e.pointerId !== z.pointerId) return;
    if (!z.aktiv) {
      if (Math.abs(e.clientX - z.x0) + Math.abs(e.clientY - z.y0) < ZUG_AB) return;
      z.aktiv = true;
      $("fenster").classList.add("zieht");
      plusVorschau(false);
      if (layoutWahlOffen) layoutWahl(false);
      plusTakt = setInterval(plusSenden, 1000);
    }
    z.lage = plusLage(e);
    plusSenden();
  });
  function plusZugEnde(e, abbrechen) {
    const z = plusZug;
    if (!z || (e && e.pointerId !== z.pointerId)) return;
    plusZug = null;
    clearInterval(plusTakt);
    plusTakt = 0;
    try { $("fenster").releasePointerCapture(z.pointerId); } catch (err) { /* schon frei */ }
    if (!z.aktiv) return;                // kein Zug: der Klick folgt
    plusGezogen = true;
    setTimeout(() => { plusGezogen = false; }, 0);    // kommt kein click (Esc, Abbruch), gilt der nächste wieder
    $("fenster").classList.remove("zieht");
    fokusWeg();
    const l = e && !abbrechen ? plusLage(e) : null;
    plusKette = plusKette.then(() => (l
      ? act(() => befehl("suche.plus_ablegen", { ausgabe: output, x: l.x, y: l.y }))
      : befehl("suche.plus_ziehen", { ausgabe: output, x: 0, y: 0, ende: "ja" }).catch(() => {})));
    if (ausblendModus() && !zeigerDrin) verbergenBald();
  }
  document.addEventListener("pointerup", (e) => plusZugEnde(e, false));
  document.addEventListener("pointercancel", (e) => plusZugEnde(e, true));

  // Aufteilungen (8.12. abends, deine Rückmeldung: die Leiste ergab keinen Sinn): ein Knopf mit dem Symbol der aktiven
  // und kleinem Pfeil; ein Klick zeigt alle in einer Auswahl über der Leiste (#layout-wahl), dahinter „Anpassen“, wenn
  // der sichtbare Desktop Teilungen hat. Vorher standen fünf Symbole nebeneinander (auf schmalen Bildschirmen nur das
  // aktive). Die Standard-Aufteilungen (seit 21.12. acht) stehen immer in der Auswahl (7.12.): Mit weniger Kacheln als
  // Feldern bleiben Felder frei, jedes mit Plus für ein weiteres Fenster. Eigene Aufteilungen nur, wenn sie zur Zahl
  // der offenen Kacheln passen (bis zu 32 wären zu viele), die aktive immer. Mehr Kacheln als Felder ist erlaubt: der
  // Rest liegt auf weiteren Desktops.
  // Die Knöpfe bleiben dieselben Elemente, es wechseln nur Symbol und Beschriftung (8.12. spät, VM-Befund
  // test_ausblenden): Baute die Leiste nach einer Wahl im Menü Knopf und Einträge neu, vergaß WebKit das Element unter
  // dem Zeiger. Verließ er die Leiste dann mit dem ersten Schritt, kam kein mouseleave, und :hover blieb an #layouts
  // hängen, so dass auch die Rückfallebene nichts merkte: Die ausgeblendete Leiste blieb stehen. Die Symbole nehmen
  // keinen Zeiger an (shell.css), Ziel ist immer der Knopf.
  // Seit 10.12. öffnet die Auswahl auch ein Rechtsklick auf die Desktops im Kleinen (der Knopf ist im Standard aus);
  // sie liegt deshalb im Dock und legt sich über den Anker (Knopf oder Desktops).
  let layKey = "", layHaupt = null, layAnpassen = null;
  const layKnoepfe = new Map();          // Name der Aufteilung -> ihr Knopf im Menü
  function layKnopf(b, name, farben) {
    b.title = layoutTitel(name);
    b.setAttribute("aria-label", b.title);
    b.dataset.layout = name;
    b.replaceChildren(ikon(name, farben));
  }
  function renderLayouts(o) {
    const f = felder();
    const n = Math.max(1, o ? o.tiles.length : 0);
    const standard = new Set(state.layouts_standard || []);
    const passend = state.layouts.filter((name) => standard.has(name) || (f[name] || [0]).length <= n
      || (o && o.layout === name));
    // Jedes Feld trägt die Farbe der App darin: in der aktiven Aufteilung die des sichtbaren Desktops, in den anderen
    // die Vorschau. Beim Anpassen bleibt das Symbol der aktiven ohne Farben (die Felder des Entwurfs sind andere).
    const aktive = feldFarben(o);
    const anpassen = !!(o && state.anpassen && state.anpassen.ausgabe === o.name);
    const farbenVon = (name) => !o ? null : name !== o.layout ? vorschauFarben(o, name)
      : anpassen ? null : aktive || vorschauFarben(o, name);
    const kannAnpassen = !!(o && o.anpassbar && !anpassen);
    const jetzt = o ? o.layout : "full";
    const lk = JSON.stringify([passend, jetzt, passend.map((name) => f[name]), passend.map(farbenVon), kannAnpassen,
      farbenVon(jetzt)]);
    if (lk === layKey) return;
    layKey = lk;
    const lay = $("layouts"), wahl = $("layout-wahl");
    if (!layHaupt) {
      layHaupt = el("button", { type: "button", className: "haupt" });
      layHaupt.setAttribute("aria-haspopup", "true");
      layHaupt.addEventListener("click", () => layoutWahl(!layoutWahlOffen, $("layouts")));
    }
    layKnopf(layHaupt, jetzt, farbenVon(jetzt));
    layHaupt.title = T("leiste.layout_wahl") + ": " + layoutTitel(jetzt);
    layHaupt.setAttribute("aria-label", layHaupt.title);
    layHaupt.setAttribute("aria-expanded", String(layoutWahlOffen));
    kinderSetzen(lay, [layHaupt]);
    const eintraege = passend.map((name) => {
      let b = layKnoepfe.get(name);
      if (!b) {
        b = el("button", { type: "button" });
        b.addEventListener("click", () => {
          layoutWahl(false);
          act(() => befehl("layout.setzen", { name: name, ausgabe: output }));
        });
        layKnoepfe.set(name, b);
      }
      layKnopf(b, name, farbenVon(name));
      b.setAttribute("aria-pressed", String(name === jetzt));
      return b;
    });
    if (kannAnpassen) {
      if (!layAnpassen) {
        layAnpassen = el("button", { type: "button", className: "wahl-anpassen" });
        layAnpassen.addEventListener("click", () => {
          layoutWahl(false);
          act(() => befehl("aufteilung.anpassen", { ausgabe: output }));
        });
      }
      layAnpassen.title = T("leiste.anpassen");
      layAnpassen.textContent = T("leiste.anpassen_menue");
      eintraege.push(layAnpassen);
    }
    kinderSetzen(wahl, eintraege);
  }
  // Auswahl der Aufteilungen: legt sich über die Leiste (wie das Ein/Aus-Menü) an den Anker, bleibt im Bildschirm; zu
  // nach der Wahl, mit Esc, einem Klick daneben oder nach 8 s.
  let layoutWahlOffen = false, layoutWahlTimer = 0;
  // Was das Menü über der Leiste nur zum Teil verdeckt, tritt so lange zurück (21.12.: sonst stand etwa die letzte
  // Ziffer der Uhr neben „Anpassen“). Ohne Zeiger: Ein Klick dorthin schließt das Menü wie jeder Klick daneben.
  function halbVerdeckte() {
    const w = $("layout-wahl");
    // Im ganzen Dokument: Ein Element kann inzwischen im Vorrat liegen (Leiste umgebaut, solange das Menü offen war)
    document.querySelectorAll(".unter-wahl").forEach((e) => e.classList.remove("unter-wahl"));
    if (w.hidden || senkrecht()) return;
    const r = w.getBoundingClientRect();
    $("dock").querySelectorAll(AUSWAHL).forEach((e) => {
      const b = e.getBoundingClientRect();
      if (b.width && b.right > r.left && b.left < r.right && (b.left < r.left || b.right > r.right)) {
        e.classList.add("unter-wahl");
      }
    });
  }
  function layoutWahl(auf, anker) {
    clearTimeout(layoutWahlTimer);
    layoutWahlOffen = auf;
    const w = $("layout-wahl");
    if (layHaupt) layHaupt.setAttribute("aria-expanded", String(auf));
    w.hidden = !auf;
    raumMelden();
    if (!auf) {
      halbVerdeckte();
      haltLoesen();
      return;
    }
    const a = (anker || $("desktops")).getBoundingClientRect();
    const d = $("dock").getBoundingClientRect();
    if (senkrecht()) {
      // Senkrecht (PLAN.md 3zd): im Raum neben der Leiste (die Seite legt shell.css fest), mittig zum Anker, ganz im
      // Bildschirm
      let y = (a.top + a.bottom) / 2 - d.top - w.offsetHeight / 2;
      y = Math.min(y, window.innerHeight - MENUE_RAND - d.top - w.offsetHeight);
      w.style.top = Math.round(Math.max(y, MENUE_RAND - d.top)) + "px";
      w.style.left = "";
    } else {
      let x = a.left - d.left - 6;
      w.style.top = "";
      w.style.left = x + "px";
      const r = w.getBoundingClientRect();
      if (r.right > window.innerWidth - 6) x -= r.right - (window.innerWidth - 6);
      if (r.left < 6) x += 6 - r.left;
      w.style.left = x + "px";
    }
    halbVerdeckte();
    layoutWahlTimer = setTimeout(() => layoutWahl(false), 8000);
  }

  // Anpassen: Der Knopf steht immer da (7.12.; vorher erschien er erst mit einer Teilung, und die Leiste änderte beim
  // Wechsel zwischen einem Feld und mehreren ihre Breite). Ziehen lässt sich nur, wenn der sichtbare Desktop eine
  // Aufteilung mit Teilungen zeigt (o.anpassbar); sonst ist er blass (aria-disabled statt disabled: Er bleibt mit Tab
  // erreichbar, und sein Titel sagt, warum es nicht geht).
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
    act(() => befehl("aufteilung.speichern", { name: n }));
  }

  let favKey = "";
  let favNeu = true;
  function renderFavoriten() {
    const aktiv = alleKacheln().find((x) => x.id === state.focused_tile);
    const programm = !!aktiv && aktiv.art === "programm";      // Desktop-Programm (3i S4): Favorit mit Kennung
    const merkbar = !!aktiv && (aktiv.art === "web" || programm);
    const f = state.favoriten || { liste: [], fehler: null };
    // Stern gefüllt, wenn die Adresse der aktiven Kachel schon ein Favorit ist (6.12.); ein Klick entfernt ihn dann
    // wieder (favorit.umschalten). Der Daemon speichert genau die Adresse, die er als current_url meldet.
    const url = merkbar && !programm ? (aktiv.current_url || aktiv.url) : null;
    const nr = programm ? f.liste.findIndex((x) => x.typ === "programm" && x.kennung === aktiv.programm) + 1
      : url ? f.liste.findIndex((x) => x.typ === "kachel" && x.url === url) + 1 : 0;
    const m = $("merken");
    m.disabled = !merkbar;
    m.hidden = !merkbar;            // nur bei einer Web-Seite (7.12. spät: ein blasser Stern sagte nichts)
    // Ohne Favoriten und ohne Stern (eine App ist aktiv) ist der Ort leer: dann weg, sonst standen zwei Striche
    // nebeneinander, der vor der Gruppe und der Trennstrich (10.12., in Bildern der VM-Tests gesehen)
    $("favoriten").hidden = !merkbar && f.liste.length === 0;
    m.classList.toggle("an", nr > 0);
    m.setAttribute("aria-pressed", nr > 0 ? "true" : "false");
    m.title = !merkbar ? T("leiste.merken_nicht") : nr > 0 ? T("leiste.gemerkt", { n: nr }) : T("leiste.merken");
    const fk = JSON.stringify(f);
    if (fk === favKey && !favNeu) return null;
    const vorher = favKey === "" || favNeu ? null
      : new Set(Array.from($("favs").children).map((b) => b.dataset.schluessel));
    favKey = fk;
    favNeu = false;
    const box = $("favs");
    box.replaceChildren();
    f.liste.forEach((fav, i) => {
      const raum = fav.typ === "raum", prg = fav.typ === "programm";
      const titel = raum ? fav.name : prg ? (fav.titel || fav.kennung) : (fav.titel || kurz(fav.url));
      // Farbfeld mit Nummer (10.12.): in der Farbe der Kachel, die er öffnet (state favoriten.liste[].farbe); ein
      // Arbeitsraum als Umriss. Der Name nur zum Vorlesen und im title.
      const nr = el("span", { className: "nr" }, [String(i + 1)]);
      if (!raum) farbeSetzen(nr, farbeOk(fav.farbe));
      const b = el("button", { type: "button", className: "fav" + (raum ? " raum" : ""),
        title: (raum ? T("leiste.arbeitsraum", { name: fav.name }) : prg ? titel : fav.url)
          + (i < 9 ? " (Super+Shift+" + (i + 1) + ")" : "") }, [nr]);
      b.setAttribute("aria-label", (raum ? T("leiste.arbeitsraum", { name: fav.name }) : titel)
        + (i < 9 ? " (Super+Shift+" + (i + 1) + ")" : ""));
      b.dataset.favorit = String(i + 1);
      b.dataset.schluessel = raum ? "raum:" + fav.name : prg ? "programm:" + fav.kennung : "url:" + fav.url;
      b.addEventListener("click", () => act(() => befehl("favorit.oeffnen", { nummer: i + 1 })));
      box.appendChild(b);
      if (vorher && !vorher.has(b.dataset.schluessel)) B.einblenden(b);
    });
    return f.fehler || null;
  }

  // --- Gerätestatus (state.geraete, geraete.py): nur zeigen, was es gibt -----------------------
  let geraetKey = "";
  function titel(b, text) {
    b.title = text;
    b.setAttribute("aria-label", text);
  }
  // Inbox (Updater U6b): Symbol nur, solange etwas ungelesen ist (wie Gerätesymbole nur mit Gerät)
  function renderInbox() {
    const n = ((state.inbox || {}).ungelesen) | 0;
    const b = $("inbox");
    b.hidden = n < 1;
    if (n > 0) titel(b, n === 1 ? T("leiste.inbox1") : T("leiste.inbox", { n: n }));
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
    // Nur, wenn es etwas zu sagen gibt (7.12. spät): WLAN (Empfang, Wahl des Netzes) oder keine Verbindung. Kabel mit
    // Verbindung ist der Normalfall und braucht kein Symbol; die Einstellungen › Netz erreicht man über das Zahnrad.
    nb.hidden = n.art === "lan" && !!n.verbunden;
    nb.dataset.art = n.art === "wlan" || n.art === "lan" ? n.art : "keins";
    nb.dataset.staerke = String(n.staerke || 0);
    nb.dataset.verbunden = n.verbunden ? "1" : "0";
    const nz = n.art === "wlan" ? "geraet.wlan" : n.art !== "lan" ? "geraet.keins"
      : n.verbunden ? "geraet.lan" : "geraet.lan_ohne";
    titel(nb, T(nz, { s: n.staerke || 0 }) + klick);

    // Bluetooth: nur mit Adapter; aus = blass, verbunden = Punkt
    const bt = g.bluetooth || {};
    const bb = $("bluetooth");
    bb.hidden = !bt.verfuegbar;
    if (bt.verfuegbar) {
      const verbunden = (bt.verbunden || []).filter(Boolean);
      bb.dataset.an = bt.an ? "1" : "0";
      bb.dataset.verbunden = bt.an && verbunden.length ? "1" : "0";
      const bz = !bt.an ? "geraet.bt_aus" : verbunden.length ? "geraet.bt_verbunden" : "geraet.bt_an";
      titel(bb, T(bz, { namen: verbunden.join(", ") }) + klick);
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
      titel(tb, tz + " – " + T("geraet.rad") + klick);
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
      const az = a.voll ? "geraet.akku_voll" : a.laedt ? "geraet.akku_laedt" : niedrig ? "geraet.akku_niedrig"
        : a.netzteil ? "geraet.akku_netz" : "geraet.akku";
      titel(ab, T(az, { p: p }) + klick);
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
    // Senkrecht (PLAN.md 3zd) passt höchstens „14:05“ in eine Zeile: Sekunden und Datum (kürzer) in Zeilen darunter
    const seite = senkrecht();
    $("uhr-zeit").textContent = seite
      ? format(jetzt, { hour: "2-digit", minute: "2-digit" }, zone) +
        (leiste.sekunden ? "\n" + String(jetzt.getSeconds()).padStart(2, "0") : "")
      : format(jetzt, leiste.sekunden ? { hour: "2-digit", minute: "2-digit", second: "2-digit" }
        : { hour: "2-digit", minute: "2-digit" }, zone);
    $("uhr-datum").textContent = !leiste.datum ? ""
      : seite ? format(jetzt, { weekday: "short" }, zone) + "\n" + format(jetzt, { day: "numeric", month: "numeric" }, zone)
        : format(jetzt, { weekday: "short", day: "numeric", month: "short" }, zone);
    $("uhr-datum").hidden = !leiste.datum;
    $("uhr").title = format(jetzt, { weekday: "long", day: "numeric", month: "long", year: "numeric" }, zone) +
      (zone ? " · " + zone.replace(/_/g, " ") : "");
    const schritt = leiste.sekunden ? 1000 : 60000;
    uhrTimer = setTimeout(renderUhr, schritt - (jetzt.getTime() % schritt) + 25);
  }

  // Ein/Aus: erster Klick zeigt "Sperren", "Neu starten" und "Ausschalten", der zweite führt aus. Das Menü
  // verdeckt nichts von der Leiste: Form "schwebend" – eine eigene kleine Pille neben dem Dock, auf der Seite des
  // Knopfs; reicht dort der Platz nicht, gleitet das Dock so weit zur Seite wie nötig. Form "breit" – in der freien
  // Fläche neben der Gruppe des Knopfs (zur Bildmitte hin); steht die Mitte im Weg, rückt sie so weit wie nötig zur
  // anderen Seite (7.12.: mit Adresse und Anheften reichte bei 1280 px der Platz sonst nicht). Nur wenn das alles
  // nicht passt (sehr schmaler Bildschirm), legt es sich wie früher neben dem Knopf über die Leiste. Klicks in den
  // ersten 450 ms zählen nicht (kein versehentlicher Doppelklick), auch nicht auf den Knopf selbst. Schließt nach 8 s,
  // mit Escape, einem Klick daneben oder einem zweiten Klick auf den Knopf.
  // Liegt der Zeiger beim Öffnen auf der Leiste, rückt das Dock nicht (energieFest, 10.12., PLAN.md 3s): Sonst lag
  // danach ein Eintrag unter dem Zeiger, und ein zweiter Klick auf Ein/Aus traf ihn, ohne Rückfrage; bei 1280 Punkten
  // Breite (Full HD mit 150 %) und acht Favoriten rückte das Dock 135 px, darunter lag „Neu starten“. Passt die Pille
  // dann nicht daneben, liegt das Menü neben dem Knopf über der Leiste. „Sperren“ steht immer am Knopf, „Ausschalten“
  // am weitesten weg (links davon in umgekehrter Reihenfolge, Klasse "gespiegelt").
  const SPERRE_MS = 450;
  const MENUE_LUFT = 8;          // Abstand zwischen Menü und Dock bzw. Nachbar
  const MENUE_RAND = 6;          // Mindestabstand zum Bildschirmrand
  let energieOffen = false;
  let energieTimer = 0;
  let energieSeit = 0;
  let energieFest = false;       // geöffnet, während der Zeiger auf der Leiste lag: das Dock rückt nicht
  let energieVersatz = 0;        // wie weit das Dock gerade zur Seite gerückt ist (Form "schwebend")
  let mitteVersatz = 0;          // wie weit die Mitte gerade zur Seite gerückt ist (Form "breit")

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
    const lagen = (id) => sichtbareElemente($(id)).map((e) => {
      const r = ohneVersatz(e.getBoundingClientRect());
      return id === "z-mitte" ? { left: r.left - mitteVersatz, right: r.right - mitteVersatz } : r;
    });
    const gruppe = huelle(lagen(zone.id));
    const andere = [];
    ["z-links", "z-mitte", "z-rechts"].forEach((id) => { if (id !== zone.id) andere.push(...lagen(id)); });
    const grenzeL = Math.max(MENUE_RAND, ...andere.filter((r) => r.right <= gruppe.left).map((r) => r.right + MENUE_LUFT));
    const grenzeR = Math.min(w - MENUE_RAND, ...andere.filter((r) => r.left >= gruppe.right).map((r) => r.left - MENUE_LUFT));
    const links = { x: gruppe.left - MENUE_LUFT - mw, versatz: 0, mitte: 0, rechts: false };
    const rechts = { x: gruppe.right + MENUE_LUFT, versatz: 0, mitte: 0, rechts: true };
    const passt = (z) => z.x >= grenzeL && z.x + mw <= grenzeR;
    const reihe = (gruppe.left + gruppe.right) / 2 > w / 2 ? [links, rechts] : [rechts, links];   // zur Bildmitte hin
    const ziel = reihe.find(passt);
    if (ziel || zone.id === "z-mitte") return ziel || null;
    // Die Mitte steht im Weg: sie rückt so weit wie nötig zur anderen Seite, wenn sie dort Platz hat
    const mitte = lagen("z-mitte");
    if (!mitte.length) return null;
    const m = huelle(mitte), z = reihe[0];
    const gegen = lagen(zone.id === "z-links" ? "z-rechts" : "z-links");
    if (z.rechts) {
      const s = z.x + mw + MENUE_LUFT - m.left;
      const frei = Math.min(w - MENUE_RAND, ...gegen.filter((r) => r.left >= m.right).map((r) => r.left - MENUE_LUFT));
      return m.left >= gruppe.right && s > 0 && m.right + s <= frei ? Object.assign(z, { mitte: s }) : null;
    }
    const s = m.right + MENUE_LUFT - z.x;
    const frei = Math.max(MENUE_RAND, ...gegen.filter((r) => r.right <= m.left).map((r) => r.right + MENUE_LUFT));
    return m.right <= gruppe.left && s > 0 && m.left - s >= frei ? Object.assign(z, { mitte: -s }) : null;
  }

  // Menü (sichtbar) an seinen Platz legen; das Dock rückt dabei, falls nötig (gleitet mit der Leiste), außer der
  // Zeiger lag beim Öffnen auf der Leiste
  function energiePlatz(m) {
    const e = $("energie");
    if (senkrecht()) {
      // Senkrecht (PLAN.md 3zd): als Pille im Raum neben der Leiste auf der Höhe des Knopfs, „Sperren“ am Knopf. Das
      // Dock rückt nie (daneben ist immer Platz).
      const links = rand === "links";
      const d = $("dock").getBoundingClientRect(), r = e.getBoundingClientRect();
      m.classList.add("daneben");
      m.classList.toggle("gespiegelt", !links);
      e.classList.remove("nach-rechts");
      m.style.left = Math.round(links ? d.right + MENUE_LUFT - r.left : d.left - MENUE_LUFT - m.offsetWidth - r.left) + "px";
      m.style.right = "auto";
      dockRuecken(0);
      mitteRuecken(0);
      return links;
    }
    let ziel = energieZiel(m.offsetWidth);
    if (ziel && ziel.versatz && energieFest) ziel = null;
    const k = ohneVersatz($("ein-aus").getBoundingClientRect());
    const rechts = ziel ? ziel.rechts : (k.left + k.right) / 2 < window.innerWidth / 2;   // Knopf links: nach rechts
    m.classList.toggle("daneben", !!ziel);
    m.classList.toggle("gespiegelt", !rechts);
    e.classList.toggle("nach-rechts", !ziel && rechts);
    if (ziel) {
      m.style.left = (ziel.x - ohneVersatz(e.getBoundingClientRect()).left) + "px";
      m.style.right = "auto";
    } else {
      m.style.left = m.style.right = "";
    }
    dockRuecken(ziel ? ziel.versatz : 0);
    mitteRuecken(ziel ? ziel.mitte || 0 : 0);
    return rechts;
  }
  function dockRuecken(v) {
    v = Math.round(v);
    if (v === energieVersatz) return;
    energieVersatz = v;
    dockVersatzSetzen();
  }
  function dockVersatzSetzen() {
    const v = energieVersatz + haltVersatz;
    $("dock").style.transform = !v ? "" : (senkrecht() ? "translateY(" : "translateX(") + v + "px)";
    raumMelden();               // ein offenes Menü rückt mit
  }
  // Form "breit": die Mitte gleitet (ihre Elemente gleiten im Umbau mit, wie beim Dock)
  function mitteRuecken(v) {
    v = v < 0 ? -Math.ceil(-v) : Math.ceil(v);
    if (v === mitteVersatz) return;
    mitteVersatz = v;
    $("z-mitte").style.transform = v ? "translateX(" + v + "px)" : "";
  }

  // Lage halten (10.12., Befund beim Trailer, PLAN.md 3q): Das Dock steht mittig. Wurde es breiter oder schmaler (die
  // Domain einer Website statt des Farbfelds einer App, ein Desktop mehr oder weniger), rückte alles unter dem Zeiger
  // weg, und ein zweiter Klick an derselben Stelle traf daneben (Wikipedia gegen eine App: 74 px). Solange der Zeiger
  // auf der Leiste ist, bleibt das Element unter ihm stehen (liegt er in einer Lücke oder neben dem Dock: das nächste),
  // das Übrige gleitet; erst wenn er sie verlässt, gleitet das Dock zurück in die Mitte (haltLoesen), wie Tabs im
  // Browser beim Schließen.
  // Das Rücken für das Ein/Aus-Menü (energieVersatz) bleibt davon unberührt. Nur in der Form "schwebend": In der Form
  // "breit" stehen die Orte an den Rändern fest. Senkrecht (PLAN.md 3zd) dasselbe entlang y (achse; dort rückt das
  // Dock für das Menü nie, energieVersatz bleibt 0).
  const HALT_RAND = 12;          // wie einpassen(): das Dock bleibt 12 px vom Rand
  function haltAnker() {
    const z = senkrecht() ? zeigerY : zeigerX;
    if (!zeigerDrin || z < 0 || document.body.classList.contains("breit")) return null;
    let el = null, x = 0, naechste = Infinity;
    $("dock").querySelectorAll(AUSWAHL).forEach((e) => {
      if (e.classList.contains("abbild")) return;                        // blendet nur noch aus (bewegung.js)
      const r = achse(e.getBoundingClientRect());
      const d = Math.max(r.a - z, z - r.b, 0);                            // 0: der Zeiger liegt darauf
      if (r.l && d < naechste) {
        naechste = d;
        el = e;
        x = r.a - energieVersatz;
      }
    });
    return { el: el, x: x, hg: achse($("dock-hg").getBoundingClientRect()).a - energieVersatz };
  }
  function haltNachziehen(a) {
    let d = 0;
    if (document.body.classList.contains("breit")) {
      d = -haltVersatz;
    } else if (a || haltVersatz) {
      const r0 = achse($("dock-hg").getBoundingClientRect());
      const hg = { a: r0.a - energieVersatz, b: r0.b - energieVersatz };
      if (a) {
        const r = a.el && a.el.isConnected ? achse(a.el.getBoundingClientRect()) : null;
        d = r && r.l ? a.x - (r.a - energieVersatz) : a.hg - hg.a;     // ist es weg: die linke (obere) Kante
      }
      // im Bildschirm bleiben, auch ohne Anker (gehalten, der Zeiger ist weg, ein Menü noch offen)
      const n = senkrecht() ? window.innerHeight : window.innerWidth;
      if (hg.a + d < HALT_RAND) d = HALT_RAND - hg.a;
      if (hg.b + d > n - HALT_RAND) d = n - HALT_RAND - hg.b;
    }
    d = Math.round(d);
    if (!d) return;
    haltVersatz += d;
    dockVersatzSetzen();
    energieNachfuehren();
  }
  // Zurück in die Mitte, gleitend: wenn der Zeiger weg ist, kein Menü offen und kein Feld gezogen wird
  function haltLoesen() {
    if (!haltVersatz || zeigerDrin || energieOffen || layoutWahlOffen || feldZug) return;
    umbau(() => {
      haltVersatz = 0;
      dockVersatzSetzen();
      energieNachfuehren();
    });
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
      energieFest = zeigerDrin;
      let rechts = true;
      umbau(() => { rechts = energiePlatz(m); });
      energieSeit = performance.now();
      B.gleiten(m, rechts ? -10 : 10);
      energieTimer = setTimeout(() => energie(false), 8000);
    } else {
      B.ausblenden(m, () => { if (!energieOffen) m.hidden = true; });
      if (energieVersatz || mitteVersatz) umbau(() => { dockRuecken(0); mitteRuecken(0); });
      haltLoesen();
    }
    raumMelden();
  }
  // Ändert sich die Leiste bei offenem Menü (Uhr, Meldung, Zustand): Platz neu bestimmen (innerhalb des Umbaus)
  function energieNachfuehren() {
    if (energieOffen && gezeigt("energie")) energiePlatz($("energie-menue"));
    raumMelden();
  }
  function energieBefehl(name) {
    return () => {
      if (performance.now() - energieSeit < SPERRE_MS) return;
      energie(false);
      act(() => befehl(name));
    };
  }

  // Raum neben der senkrechten Leiste (PLAN.md 3zd, cog ab Patch 0021): Was dort offen ist (Ein/Aus, Auswahl der
  // Aufteilungen, Hinweis, Anpassen, Meldung), meldet die Leiste dem Daemon als ein Rechteck (leiste.raum, Pixel der
  // Seite). Nur dort nimmt ihr cog dann Klicks an, und die Leiste liegt dafür über den Fenstern; sonst gehen Klicks
  // neben der Leiste an die Fenster, und es liegt nichts über ihnen. Gemessen im nächsten Bild und noch einmal nach dem
  // Gleiten (Menüs gleiten herein, die Leiste baut um); geschickt wird nur, was sich geändert hat. Nach dem Laden der
  // Seite einmal ohne Rechteck (ein altes vom vorigen Laden fiele sonst nie weg).
  const RAUM_NACH_MS = 350;
  let raumGesendet = "", raumBild = 0, raumSpaeter = 0;
  function raumRechteck() {
    if (!senkrecht() || versteckt() || document.body.classList.contains("verdeckt")) return null;
    const teile = Array.from($("seitenfeld").children).filter((c) => !c.hidden);
    if (energieOffen && !$("energie-menue").hidden) teile.push($("energie-menue"));
    if (layoutWahlOffen) teile.push($("layout-wahl"));
    const rs = teile.map((e) => e.getBoundingClientRect()).filter((r) => r.width > 0 && r.height > 0);
    if (!rs.length) return null;
    // Bis an die Leiste: Der Weg von ihr ins Menü verlässt die Seite nicht (die Lücke von 8 px nähme sonst kurz der
    // Kachel darunter den Zeiger)
    let x = Math.max(0, Math.floor(Math.min(...rs.map((r) => r.left))));
    let x1 = Math.min(window.innerWidth, Math.ceil(Math.max(...rs.map((r) => r.right))));
    if (rand === "links") x = Math.min(x, LEISTE_B); else x1 = Math.max(x1, window.innerWidth - LEISTE_B);
    const y = Math.max(0, Math.floor(Math.min(...rs.map((r) => r.top))));
    const y1 = Math.min(window.innerHeight, Math.ceil(Math.max(...rs.map((r) => r.bottom))));
    return x1 > x && y1 > y ? [x, y, x1 - x, y1 - y] : null;
  }
  function raumSenden() {
    // unten und oben steht alles in der Leiste; gesperrt nimmt der Daemon nichts an (nach dem Entsperren meldet render)
    if (!state || !senkrecht() || state.gesperrt) return;
    const r = raumRechteck();
    const k = JSON.stringify(r);
    if (k === raumGesendet) return;
    raumGesendet = k;
    befehl("leiste.raum", r ? { x: r[0], y: r[1], b: r[2], h: r[3], ausgabe: output } : { ausgabe: output })
      .catch(() => { raumGesendet = ""; });
  }
  function raumMelden() {
    if (raumBild) return;
    raumBild = requestAnimationFrame(() => {
      raumBild = 0;
      raumSenden();
      clearTimeout(raumSpaeter);
      raumSpaeter = setTimeout(raumSenden, RAUM_NACH_MS);
    });
  }

  // Raum über der Leiste (cog ab Patch 0009): Die Seite ist höher als die Leiste, der Raum darüber durchsichtig und
  // ohne Klicks (shell.css, body.plus). Bis 8.12. abends stand dort ein Tipp zum Element unter dem Zeiger; deine
  // Rückmeldung: Die Texte unten verwirrten. Jetzt sagt das Element selbst, was es ist (Fenster mit Namen).
  function raumDarueber() {
    return senkrecht() ? window.innerWidth - LEISTE_B >= 28 : window.innerHeight - LEISTE_H >= 28;
  }

  // Hover bliebe sonst stehen: Debians cog 0.18.5 meldet WebKit nicht, wenn der Zeiger die Leiste verlässt
  // (pointer_on_leave ist leer). Nach einem Klick in der Leiste, wenn eine andere Kachel den Fokus bekommt (der
  // Zeiger ist dann meist woanders) und wenn sich der Zeiger ZEIGER_RUHE_MS lang nicht über der Leiste bewegt hat
  // (7.12.: meist hat er sie verlassen), zeigt die Leiste kein Hover, bis er sich wieder bewegt.
  // Unser cog ab Patch 0004 (docs/webview.md) meldet das Verlassen: dann gleich (mouseleave am Dokument).
  // shell.css: Die :hover-Regeln gelten nur ohne die Klasse "ohne-hover" (:where hält ihre Spezifität gleich).
  const ZEIGER_RUHE_MS = 4000;
  let zeigerLage = "", zeigerRuhe = null, letzterFokus;
  function hoverRuhe() {
    clearTimeout(zeigerRuhe);
    document.body.classList.add("ohne-hover");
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

  // --- Ausblenden (7.12.): Leiste weg, Kacheln mit ganzer Höhe ---------------------------------------------------
  // Mit state.leiste.ausblenden (Knopf „Anheften“) und unserem cog ab Patch 0009 (outputs[].leiste_aus): Die Leiste
  // gleitet an ihren Rand weg, nur ein Streifen an diesem Rand (2 px) nimmt den Zeiger an. Ruht er
  // dort ZEIGEN_NACH_MS (fährt er weiter als ZEIGEN_SPIEL px, beginnt die Wartezeit neu: Vorbeifahren holt sie nicht),
  // kommt sie (leiste.zeigen); verlässt er sie, geht sie nach VERBERGEN_NACH_MS wieder (leiste.verbergen), außer
  // etwas in ihr ist offen (Ein/Aus, Auswahl, Anpassen, Fehler, Ziehen eines Fensters, Tastatur). Super+Enter holt sie
  // mit der Tastatur (Daemon), Meldungen holen sie auch. wunsch: eigene Absicht, bis der Zustand des Daemons sie zeigt
  // (sonst flackert sie).
  const ZEIGEN_NACH_MS = 600, VERBERGEN_NACH_MS = 900, ZEIGEN_SPIEL = 24;
  let zeigenTimer = 0, zeigenAb = null, verbergenTimer = 0, wunsch = null, wunschSeit = 0, zeigerDrin = false;
  let warAus = false;
  function ausblendModus() {
    const o = state && ausgabe();
    return !!(o && o.leiste_aus);
  }
  function versteckt() {
    const o = state && ausgabe();
    if (!o || !o.leiste_aus) return false;
    return wunsch !== null ? !wunsch : !o.leiste_sichtbar;
  }
  function renderVersteckt() {
    const o = state && ausgabe();
    if (wunsch !== null && (!o || !o.leiste_aus || o.leiste_sichtbar === wunsch ||
        performance.now() - wunschSeit > 3000)) wunsch = null;
    const aus = ausblendModus();
    document.body.classList.toggle("ausblenden", aus);
    const v = versteckt();
    if (document.body.classList.contains("versteckt") !== v) {
      document.body.classList.toggle("versteckt", v);
      if (v) {
        energie(false);
        layoutWahl(false);
        feldZugEnde(null, true);
        plusZugEnde(null, true);
        plusVorschau(false);
      }
    }
    // Eben eingeschaltet (Knopf oder Einstellungen): Ist der Zeiger nicht über der Leiste, geht sie gleich
    if (aus && !warAus && !v && !zeigerDrin) verbergenBald();
    warAus = aus;
    raumMelden();               // verborgen: nichts daneben
  }
  // Was die Leiste hält. Fokus nur, wenn er von der Tastatur kommt (Tab: :focus-visible); nach einem Mausklick hat der
  // Knopf auch den Fokus, und die Leiste bliebe stehen (7.12. in der VM gefunden, test_ausblenden)
  function festhalten() {
    const a = document.activeElement;
    return energieOffen || layoutWahlOffen || anpassenAktiv || feldZug !== null || plusZug !== null || plusZeigt ||
      !$("msg").hidden ||
      !$("hinweis").hidden ||
      !!(a && a !== document.body && $("dock").contains(a) && tastaturFokus(a));
  }
  function tastaturFokus(a) {
    try { return a.matches(":focus-visible"); } catch (e) { return true; }
  }
  function zeigenWunsch(an) {
    clearTimeout(zeigenTimer);
    clearTimeout(verbergenTimer);
    zeigenTimer = verbergenTimer = 0;
    wunsch = an;
    wunschSeit = performance.now();
    renderVersteckt();
    befehl(an ? "leiste.zeigen" : "leiste.verbergen", { ausgabe: output }).catch(() => {
      wunsch = null;
      renderVersteckt();
    });
  }
  function verbergenBald() {
    clearTimeout(verbergenTimer);
    verbergenTimer = setTimeout(function nochmal() {
      verbergenTimer = 0;
      if (!ausblendModus() || versteckt() || zeigerDrin) return;
      if (festhalten()) {
        verbergenTimer = setTimeout(nochmal, 1000);
        return;
      }
      // Hat die Leiste die Tastatur (ein Klick in sie gibt sie ihr), geht die mit zurück an die Kachel: sonst tippte
      // man in eine verborgene Leiste (wie Esc)
      if (document.hasFocus()) {
        fokusWeg();
        befehl("leiste.fokus_ende").catch(() => {});
      }
      zeigenWunsch(false);
    }, VERBERGEN_NACH_MS);
  }
  // Rückfallebene: Kommt das Element unter dem Zeiger neu ins DOM und verlässt der Zeiger die Leiste danach ohne
  // weitere Bewegung in ihr, meldet WebKit kein mouseleave (es hat das Element vergessen; kinderSetzen vermeidet das
  // beim Umbau, neu gezeichnete Knöpfe gibt es aber auch sonst). :hover stimmt trotzdem: WebKit prüft es bei jeder
  // Bewegung, außerhalb der Fläche trifft es nichts. Solange der Zeiger in der Leiste sein soll, jede Sekunde nachsehen.
  const ZEIGER_PRUEFEN_MS = 1000;
  let zeigerPruefer = 0;
  function zeigerPruefen() {
    zeigerPruefer = 0;
    if (!zeigerDrin) return;
    if (document.documentElement.matches(":hover")) {
      zeigerPruefer = setTimeout(zeigerPruefen, ZEIGER_PRUEFEN_MS);
      return;
    }
    hoverRuhe();
    zeigerVerlassen();
  }
  document.addEventListener("mousemove", (ev) => {
    zeigerDrin = true;
    zeigerX = ev.clientX;
    zeigerY = ev.clientY;
    if (!zeigerPruefer) zeigerPruefer = setTimeout(zeigerPruefen, ZEIGER_PRUEFEN_MS);
    if (!ausblendModus()) return;
    clearTimeout(verbergenTimer);
    verbergenTimer = 0;
    if (!versteckt()) return;
    if (zeigenTimer && Math.abs(ev.clientX - zeigenAb.x) + Math.abs(ev.clientY - zeigenAb.y) <= ZEIGEN_SPIEL) return;
    clearTimeout(zeigenTimer);
    zeigenAb = { x: ev.clientX, y: ev.clientY };
    zeigenTimer = setTimeout(() => {
      zeigenTimer = 0;
      if (zeigerDrin && versteckt()) zeigenWunsch(true);
    }, ZEIGEN_NACH_MS);
  }, { passive: true });
  // Der Zeiger hat die Leiste verlassen (mouseleave am Dokument oder die Rückfallebene)
  function zeigerVerlassen() {
    clearTimeout(zeigerPruefer);
    zeigerPruefer = 0;
    zeigerDrin = false;
    clearTimeout(zeigenTimer);
    zeigenTimer = 0;
    if (ausblendModus() && !versteckt()) verbergenBald();
    haltLoesen();
  }
  // Nur ein Verlassen nach außen zählt: Unser cog (Patch 0004) meldet es als Bewegung knapp außerhalb der Fläche. Nach
  // einem Klick auf ein Feld meldet WebKit selbst ein mouseleave mit einer Lage innerhalb (10.12. gemessen, der Zeiger
  // lag still auf dem Feld); das galt als Verlassen, die Leiste glitt unter dem Zeiger zurück in die Mitte, und
  // ausgeblendet hätte sie sich nach VERBERGEN_NACH_MS unter ihm versteckt (verbergenBald).
  function draussen(e) {
    return e.clientX < 0 || e.clientY < 0 || e.clientX >= window.innerWidth || e.clientY >= window.innerHeight;
  }
  document.documentElement.addEventListener("mouseleave", (e) => {
    if (draussen(e)) zeigerVerlassen();
  });

  // Anheften (Standard) oder ausblenden: nur mit unserem cog ab Patch 0009
  function renderAnheften(o) {
    const b = $("anheften");
    b.hidden = !(o && o.leiste_plus);
    const aus = !!leiste.ausblenden;
    b.classList.toggle("aus", aus);
    b.setAttribute("aria-pressed", String(!aus));
    const t = T(aus ? "leiste.anheften_aus" : "leiste.anheften_an");
    b.title = t;
    b.setAttribute("aria-label", t);
  }

  // --- Schmale Bildschirme (7.12., 10.12.): Stufe für Stufe kleiner, bis die Leiste passt -----------------------
  // eng-1 ohne Datum, eng-2 kürzere Domain, eng-3 noch kürzere, eng-4 Desktops blättern (ab DESKTOPS_ENG), eng-5 ohne
  // „Anpassen“, eng-6 Favoriten nur der Stern, eng-7 das aktive Fenster ohne Domain, eng-8 Desktops blättern ab zwei
  // (shell.css).
  // Gemessen an der natürlichen Breite der Leiste (body.messen), ohne zu zeichnen.
  const ENG = ["eng-1", "eng-2", "eng-3", "eng-4", "eng-5", "eng-6", "eng-7", "eng-8"];
  function stufeSetzen(s) {
    ENG.forEach((k, i) => document.body.classList.toggle(k, i < s));
    zonenPflegen();
  }
  // Gemessen wird erst, wenn shell.css gilt (Befund 8.12., test_neuladen): Nach F5 lief einpassen() gelegentlich
  // schon 60 bis 80 ms nach dem Laden, bevor WebKit das Stylesheet angewendet hatte (document.styleSheets leer, body
  // mit 8 px Rand). Ohne Stil war die Leiste 1264 px breit; sie nahm die engste Stufe und blieb dabei, bis sich etwas
  // änderte. Jetzt wartet die Messung auf das Stylesheet; ist es da, passt die Leiste neu ein.
  const stil = document.querySelector('link[rel="stylesheet"]');
  let stilWarten = 0, stilFrist = 0;
  function stilDa() {
    if (!stil || stil.sheet) return true;
    if (!stilFrist) stilFrist = performance.now() + 5000;
    return performance.now() > stilFrist;             // kommt es nie, nach 5 s trotzdem messen (kein Dauertakt)
  }
  function neuEinpassen() {
    stilWarten = 0;
    if (state) umbau(() => { zonenPflegen(); einpassen(); energieNachfuehren(); });
  }
  if (stil) stil.addEventListener("load", neuEinpassen);
  function einpassen() {
    if (!state) return;
    if (!stilDa()) {                                  // jedes Bild noch einmal, bis das Stylesheet gilt
      if (!stilWarten) stilWarten = requestAnimationFrame(neuEinpassen);
      return;
    }
    const b = document.body;
    b.classList.toggle("plus", raumDarueber());  // Raum über der Leiste: Seite durchsichtig (shell.css)
    // Senkrecht (PLAN.md 3zd) zählt die Höhe
    const seite = senkrecht();
    const n = seite ? window.innerHeight : window.innerWidth;
    const platz = b.classList.contains("breit") ? n : n - 24;
    $("adresse-text").textContent = adrText;     // gemessen mit der ganzen Domain (vorne gekürzt wäre sie schmaler)
    b.classList.add("messen");
    let s = 0;
    for (; s < ENG.length; s++) {
      stufeSetzen(s);
      if ((seite ? $("dock").offsetHeight : $("dock").offsetWidth) <= platz) break;
    }
    if (s === ENG.length) stufeSetzen(s);
    b.classList.remove("messen");
    zeigeAdresse();
  }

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
      renderRand(ausgabe());
      renderDarstellung();
      renderLeiste();
      renderKontrast();
      renderHinweis();
      const o = ausgabe();
      renderDesktops(o);
      renderAdresse(o);
      renderLayouts(o);
      renderAnpassen(o);
      fehler = renderFavoriten();
      renderGeraete();
      renderInbox();
      renderAnheften(o);
      renderUhr();
      zonenPflegen();
      einpassen();
      energieNachfuehren();
    });
    renderVersteckt();
    raumMelden();
    ersterLauf = false;
    if (fehler) msg(fehler);
  }

  $("hinweis-laden").addEventListener("click", () => act(() => befehl("zustand.laden")));
  // Geht die Tastatur aus der Leiste (Suche, Esc): Fokus dort weg. cog sagt WebKit nie, dass eine Fläche die Tastatur
  // verliert; sonst bliebe der Fokusrahmen (Tab) am Knopf stehen.
  function fokusWeg() {
    const a = document.activeElement;
    if (a && a !== document.body && $("dock").contains(a)) a.blur();
  }
  $("anheften").addEventListener("click", () => {
    const an = !leiste.ausblenden;
    act(() => befehl("leiste.setzen", { ausblenden: an ? "an" : "aus" }));
  });
  $("fenster").addEventListener("click", () => {
    if (plusGezogen) { plusGezogen = false; return; }     // eben gezogen (plusZugEnde)
    fokusWeg();
    plusVorschau(false);
    act(() => befehl("suche.neues_fenster", { ausgabe: output }));
  });
  $("fenster").addEventListener("pointerdown", plusZugStart);
  $("fenster").addEventListener("mouseenter", () => plusVorschau(true));
  $("fenster").addEventListener("mouseleave", () => plusVorschau(false));
  $("fenster").addEventListener("focus", () => { if (tastaturFokus($("fenster"))) plusVorschau(true); });
  $("fenster").addEventListener("blur", () => plusVorschau(false));
  // Aktives Fenster: Zurück und Schließen
  $("adr-zurueck").addEventListener("click", () => {
    const id = adrId;
    if ($("adr-zurueck").getAttribute("aria-disabled") === "true") return;
    fokusWeg();
    if (id) act(() => befehl("kachel.zurueck", { id: id }));
  });
  $("adr-zu").addEventListener("click", () => { if (adrId) kachelSchliessen(adrId); });
  // Rechtsklick auf die Desktops im Kleinen: die Aufteilungen (nicht die Einstellungen der Leiste)
  $("desktops").addEventListener("contextmenu", (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (feldZug && feldZug.aktiv) return;
    layoutWahl(!layoutWahlOffen, $("desktops"));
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
  $("ein-aus").addEventListener("click", () => {
    if (energieOffen && performance.now() - energieSeit < SPERRE_MS) return;   // Doppelklick: bleibt offen
    energie(!energieOffen);
  });
  $("sperren").addEventListener("click", energieBefehl("sperre.sperren"));
  $("neustart").addEventListener("click", energieBefehl("energie.neustart"));
  $("ausschalten").addEventListener("click", energieBefehl("energie.ausschalten"));
  // Esc: schließt das Energie-Menü; sonst geht die Tastatur zurück an die gewählte Kachel (Super+Enter holt sie her).
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (feldZug && feldZug.aktiv) { feldZugEnde(null, true); return; }
    if (plusZug && plusZug.aktiv) { plusZugEnde(null, true); return; }
    if (layoutWahlOffen) { layoutWahl(false); return; }
    if (energieOffen) { energie(false); return; }
    if (e.defaultPrevented || anpassenAktiv || !state || state.gesperrt) return;
    fokusWeg();
    act(() => befehl("leiste.fokus_ende"));
  });
  // Leiste als Ebene (Vorschlag 8): Ein Klick gibt ihr die Tastatur, ohne dass ein Fenster den Fokus verliert. Als
  // Fenster schloss genau das die offene Suche (der Daemon sieht den Fokuswechsel); hier sagt es die Leiste selbst.
  document.addEventListener("pointerdown", (e) => {
    const o = state && ausgabe();
    if (!o || !o.leiste_ebene || !state.suche_offen || e.target.closest("#fenster")) return;
    befehl("suche.schliessen").catch(() => {});
  }, true);
  document.addEventListener("click", (e) => {
    if (energieOffen && !$("energie").contains(e.target)) energie(false);
    if (layoutWahlOffen && !$("layout-wahl").contains(e.target) && !$("layouts").contains(e.target)) layoutWahl(false);
  });
  // Neue Breite (andere Größe der Anzeige): neu einpassen
  window.addEventListener("resize", () => {
    if (state) umbau(() => { zonenPflegen(); einpassen(); energieNachfuehren(); });
    raumMelden();
  });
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
