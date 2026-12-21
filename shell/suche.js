"use strict";
// Zentrale Suche: eigene System-Webview mit eigenem Token (Rolle "suche").
// Holt Vorschläge vom Daemon und führt nur deren Befehle aus. Kein innerHTML.
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/suche");   // texte.js hat die Sprache schon aus dem Fragment gelesen
  const $ = (id) => document.getElementById(id);
  const T = (k, w) => window.Texte.t(k, w);
  window.Texte.dazu({
    "s.titel": "Suche", "s.feld": "Suchen, Adresse eingeben oder Befehl …", "s.feld_kurz": "Suchen oder Adresse …",
    "s.frei": "Neues Fenster: suchen oder Adresse eingeben …", "s.frei_kurz": "Neues Fenster: suchen …",
    "s.vorschlaege": "Vorschläge", "s.fuss_auswaehlen": "↑↓ auswählen", "s.fuss_enter": "↵ öffnen",
    "s.fuss_enter_frei": "↵ als neues Fenster öffnen", "s.fuss_wechseln": "↵ zum Fenster wechseln", "s.fuss_shift": "⇧↵ als neues Fenster", "s.fuss_esc": "esc schließen",
    "s.fehler": "Fehler", "s.nicht_moeglich": "Nicht möglich",
    "s.vorlage_bearbeiten": "Vorlage bearbeiten", "s.vorlagentext": "Vorlagentext", "s.variablen": "Variablen einfügen",
    "s.als_fenster": "Als Fenster öffnen", "s.speichern": "Speichern", "s.vorlage_fehlt": "Vorlage nicht verfügbar",
    "s.unbekannt": "Unbekannt: {liste} (bleibt als Text stehen)",
    "s.zeichen": "{n} Zeichen · Platzhalter anklicken zum Einfügen",
    "s.entwerfen": "Aufteilung entwerfen", "s.lname": "Name, z. B. arbeit-gross", "s.lname_label": "Name der Aufteilung",
    "s.ausgang": "Ausgangspunkt", "s.ausgang_von": "Ausgangspunkt: {name}",
    "s.raster": "Raster 12 × 12: Felder aufziehen, anklicken und Entf zum Löschen", "s.leeren": "Leeren",
    "s.anwenden": "Speichern & anwenden", "s.feld_loeschen": "Feld löschen", "s.min_feld": "Feld mindestens {m} × {m}",
    "s.ueberlappt": "überlappt Feld {n}", "s.max_felder": "höchstens {n} Felder",
    "s.name_fest": "Name einer festen Aufteilung", "s.abbrechen": "Abbrechen",
    "s.name_regel": "Name nur aus Buchstaben ohne Umlaute, Ziffern und - _ . (bis 64 Zeichen)",
    "s.aufziehen": "Im Raster Felder aufziehen (mind. {m} × {m})", "s.ein_feld": "1 Feld", "s.felder": "{n} Felder",
    "s.frei_einheiten": " · {n} Kästchen frei (Lücken erlaubt)", "s.voll": " · alles belegt",
    "s.layout_bearbeiten": "Aufteilung bearbeiten: {name}", "s.layout_neu": "Neue Aufteilung",
    "s.editor_fehlt": "Editor für Aufteilungen nicht verfügbar",
    "lt.full": "Voll", "lt.halves": "Hälften", "lt.thirds": "Drittel", "lt.columns": "Spalten", "lt.quarters": "Viertel",
    "lt.sixths": "Sechstel", "lt.eighths": "Achtel", "lt.ninths": "Neuntel",
  }, {
    "s.titel": "Search", "s.feld": "Search, enter an address or a command …", "s.feld_kurz": "Search or address …",
    "s.frei": "New window: search or enter an address …", "s.frei_kurz": "New window: search …",
    "s.vorschlaege": "Suggestions", "s.fuss_auswaehlen": "↑↓ select", "s.fuss_enter": "↵ open",
    "s.fuss_enter_frei": "↵ open as new window", "s.fuss_wechseln": "↵ switch to window", "s.fuss_shift": "⇧↵ as new window", "s.fuss_esc": "esc close",
    "s.fehler": "Error", "s.nicht_moeglich": "Not possible",
    "s.vorlage_bearbeiten": "Edit template", "s.vorlagentext": "Template text", "s.variablen": "Insert variables",
    "s.als_fenster": "Open as window", "s.speichern": "Save", "s.vorlage_fehlt": "Template not available",
    "s.unbekannt": "Unknown: {liste} (stays as text)",
    "s.zeichen": "{n} characters · click a placeholder to insert it",
    "s.entwerfen": "Design layout", "s.lname": "Name, e.g. work-large", "s.lname_label": "Layout name",
    "s.ausgang": "Starting point", "s.ausgang_von": "Starting point: {name}",
    "s.raster": "12 × 12 grid: drag out areas, click one and press Delete to remove it", "s.leeren": "Clear",
    "s.anwenden": "Save & apply", "s.feld_loeschen": "Delete area", "s.min_feld": "Area at least {m} × {m}",
    "s.ueberlappt": "overlaps area {n}", "s.max_felder": "at most {n} areas",
    "s.name_fest": "Name of a built-in layout", "s.abbrechen": "Cancel",
    "s.name_regel": "Name only with unaccented letters, digits and - _ . (up to 64 characters)",
    "s.aufziehen": "Drag out areas in the grid (at least {m} × {m})", "s.ein_feld": "1 area", "s.felder": "{n} areas",
    "s.frei_einheiten": " · {n} cells free (gaps allowed)", "s.voll": " · all filled",
    "s.layout_bearbeiten": "Edit layout: {name}", "s.layout_neu": "New layout",
    "s.editor_fehlt": "Layout editor not available",
    "lt.full": "Full", "lt.halves": "Halves", "lt.thirds": "Thirds", "lt.columns": "Columns", "lt.quarters": "Quarters",
    "lt.sixths": "Sixths", "lt.eighths": "Eighths", "lt.ninths": "Ninths",
  });
  window.Texte.anwenden();
  const q = $("q");
  const liste = $("liste");
  const ICON = { kachel: "▣", favorit: "★", adresse: "↗", raum: "▦", system: "⚙", hinweis: "i", datei: "▤", app: "◆",
    store: "↓", programm: "▢" };
  let appsKey = "";
  let items = [];
  let sel = 0;
  let anfrageNr = 0;
  let ladend = Promise.resolve();   // laufende Vorschlags-Anfrage (Enter wartet darauf)
  let seq = -1;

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

  function el(tag, props, children) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (children || []).forEach((c) => e.appendChild(typeof c === "string" ? document.createTextNode(c) : c));
    return e;
  }

  function zeichnen() {
    liste.replaceChildren();
    items.forEach((it, i) => {
      const txt = [el("div", { className: "t" }, [it.titel]), el("div", { className: "d" }, [it.detail || ""])];
      // Hinweis einer App (was nach dem Schließen bleibt, apps.py): eigene Zeile, nur als Text (9.12., PLAN.md 3m)
      if (it.hinweis) txt.push(el("div", { className: "h" }, [it.hinweis]));
      const ic = el("span", { className: "ic" }, [it.art === "web" ? el("span", { className: "lupe-w" }) : (ICON[it.art] || "•")]);
      // Apps und Fenster mitgelieferter Apps: Farbe und Zeichen der App wie im Raster (Befund D8); nur geprüfte Werte
      const s = it.symbol;
      if (s && /^#[0-9a-f]{6}$/i.test(s.farbe || "") && typeof s.zeichen === "string" && s.zeichen.length <= 2) {
        ic.classList.add("farbig");
        ic.style.setProperty("--ic", s.farbe);
        ic.textContent = s.zeichen;
      }
      const li = el("li", { className: "v " + it.art, id: "v" + i }, [ic, el("span", { className: "txt" }, txt)]);
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", i === sel ? "true" : "false");
      li.addEventListener("mousemove", () => { if (sel !== i) { sel = i; markieren(); } });
      li.addEventListener("click", (ev) => { sel = i; ausfuehren(ev.shiftKey); });
      liste.appendChild(li);
    });
    q.setAttribute("aria-activedescendant", items.length && sel >= 0 ? "v" + sel : "");
    fussZeigen();
  }

  // Installierte Apps (App-Store): Symbol aus dem Paket über die API (mit Token) als blob:-Bild. Im <img> laufen
  // auch in SVG keine Scripte; geprüft wurde es beim Installieren. Je App und Version nur einmal geladen.
  const symbole = {};
  async function symbolLaden(sym, a) {
    let s = symbole[a.name];
    if (!s || s.version !== a.version) {
      try {
        const r = await fetch("/api/apps/" + encodeURIComponent(a.name) + "/symbol",
          { headers: { "X-OneHumanity-Token": token }, cache: "no-store" });
        if (!r.ok) return;
        const url = URL.createObjectURL(await r.blob());
        if (symbole[a.name]) URL.revokeObjectURL(symbole[a.name].url);
        s = symbole[a.name] = { version: a.version, url: url };
      } catch (e) { return; }
    }
    if (!sym.isConnected) return;
    sym.replaceChildren(el("img", { alt: "", src: s.url }));
  }

  // Apps (G): bei leerer Eingabe als Raster über der Liste (Symbol = Farbe + Zeichen, über CSSOM)
  function appsZeichnen(apps) {
    const box = $("apps"), key = JSON.stringify(apps);
    if (key === appsKey) return;
    appsKey = key;
    box.replaceChildren();
    apps.forEach((a) => {
      const sym = el("span", { className: "sym" }, [a.zeichen]);
      sym.style.background = a.farbe;
      const titel = a.hinweis ? a.beschreibung + " – " + a.hinweis : a.beschreibung;
      const b = el("button", { type: "button", className: "rasterapp", title: titel }, [sym, el("span", { className: "n" }, [a.titel])]);
      b.dataset.app = a.name;
      if (a.installiert) symbolLaden(sym, a);
      b.addEventListener("click", (ev) => befehlAusfuehren("app.oeffnen", { name: a.name }, ev.shiftKey));
      box.appendChild(b);
    });
  }

  function markieren() {
    Array.from(liste.children).forEach((li, i) => li.setAttribute("aria-selected", i === sel ? "true" : "false"));
    const cur = liste.children[sel];
    if (cur) cur.scrollIntoView({ block: "nearest" });
    q.setAttribute("aria-activedescendant", items.length && sel >= 0 ? "v" + sel : "");
    fussZeigen();
  }

  function laden() {
    ladend = vorschlaegeHolen();
    return ladend;
  }

  async function vorschlaegeHolen() {
    const nr = ++anfrageNr, text = q.value;
    try {
      const out = await api("GET", "/api/suche?q=" + encodeURIComponent(text));
      if (nr !== anfrageNr) return; // veraltete Antwort
      // Die Seite bleibt offen, solange das System läuft: Sie folgt der Sprache mit jeder Antwort (3zh)
      if (window.Texte.setzen(out.sprache)) { window.Texte.anwenden(); modus(freiJetzt); }
      items = out.vorschlaege;
      // Neues Fenster ohne Text (21.12.): nichts vorgewählt. Vorher war es das offene Fenster in der ersten Zeile,
      // und Enter holte es nur nach vorn, obwohl die Fußzeile „als neues Fenster öffnen“ sagte. ↓ wählt die erste Zeile.
      sel = freiJetzt && !text.trim() ? -1 : 0;
      zeichnen();
      appsZeichnen(out.apps || []);
    } catch (e) {
      items = [{ art: "hinweis", titel: T("s.fehler"), detail: e.message, befehl: null, args: {} }];
      sel = 0;
      zeichnen();
    }
  }

  function leeren() {
    // Vor dem Verstecken leeren: beim nächsten Öffnen blitzt kein alter Text auf.
    anfrageNr++;
    editorZu();
    layoutZu();
    q.value = "";
    items = [];
    zeichnen();
    appsZeichnen([]);
    q.focus();  // bereit für die nächste Öffnung: erste Taste landet sofort im Feld
  }

  // Gedrückte Tasten (keydown ohne keyup). Die Suche gibt den Tastaturfokus erst ab, wenn alle losgelassen sind:
  // Sonst geht das Loslassen an die Kachel darunter, und cog wiederholt die Taste in der versteckten Such-Seite
  // ohne Ende (cog 0.18 hört bei Fokusverlust nicht damit auf; in der VM gemessen). Nach Escape schlösse dann die
  // nächste Suche sofort wieder, nach Enter liefe dort der erste Vorschlag von selbst.
  const gedrueckt = new Set();
  let wartenAufLos = [];
  let losUhr = 0;
  function losFertig(abgebrochen) {
    clearTimeout(losUhr);
    wartenAufLos.splice(0).forEach((fertig) => fertig(abgebrochen));
  }
  document.addEventListener("keydown", (ev) => { gedrueckt.add(ev.code || ev.key); }, true);
  document.addEventListener("keyup", (ev) => {
    gedrueckt.delete(ev.code || ev.key);
    if (!gedrueckt.size) losFertig(false);
  }, true);

  // true, wenn der Daemon die Suche inzwischen selbst geschlossen hat (dann fällt das eigene Schließen weg)
  function tastenLos() {
    if (!gedrueckt.size) return Promise.resolve(false);
    return new Promise((fertig) => {
      wartenAufLos.push(fertig);
      clearTimeout(losUhr);
      losUhr = setTimeout(() => { gedrueckt.clear(); losFertig(false); }, 1000);  // Loslassen verpasst
    });
  }

  let schliesst = null;
  function schliessen() {
    leeren();
    // Sofort unsichtbar wie bisher; den Tastaturfokus gibt die Suche erst nach dem Loslassen ab.
    document.documentElement.classList.remove("gezeigt");
    if (!schliesst) {
      schliesst = tastenLos().then((abgebrochen) => {
        schliesst = null;
        return abgebrochen ? undefined : api("POST", "/api/befehle/suche.schliessen", {}).catch(() => {});
      });
    }
    return schliesst;
  }

  // --- Vorlage bearbeiten (E4) -------------------------------------------
  const vtext = $("vtext");
  let namen = [];
  const PLATZHALTER = /\{([A-Za-z0-9_]{1,32})\}/g;

  function pruefen() {
    const unbekannt = [];
    let m;
    PLATZHALTER.lastIndex = 0;
    while ((m = PLATZHALTER.exec(vtext.value))) {
      if (namen.indexOf(m[1]) < 0 && unbekannt.indexOf(m[0]) < 0) unbekannt.push(m[0]);
    }
    const f = $("vfehler");
    f.classList.toggle("fehler", unbekannt.length > 0);
    vtext.setAttribute("aria-invalid", unbekannt.length ? "true" : "false");
    f.textContent = unbekannt.length ? T("s.unbekannt", { liste: unbekannt.join(" ") })
      : T("s.zeichen", { n: vtext.value.length });
  }

  function einfuegen(name) {
    const a = vtext.selectionStart, b = vtext.selectionEnd, ins = "{" + name + "}";
    vtext.value = vtext.value.slice(0, a) + ins + vtext.value.slice(b);
    vtext.focus();
    vtext.selectionStart = vtext.selectionEnd = a + ins.length;
    pruefen();
  }

  // Editoren brauchen Platz: Liegt die Suche über einem kleinen Feld (Viertel, Spalte; 8.12.), liegt sie danach bis
  // zum Schließen über der ganzen Fläche (suche.gross). Klappt das nicht, bleibt sie, wo sie ist.
  function platzFuerEditor() {
    if (window.innerWidth >= 560 && window.innerHeight >= 420) return;
    api("POST", "/api/befehle/suche.gross", {}).catch(() => {});
  }

  async function bearbeiten() {
    try {
      const v = await api("GET", "/api/vorlage");
      namen = v.variablen.map((x) => x.name);
      vtext.maxLength = v.max;
      vtext.value = v.text;
      const chips = $("chips");
      chips.replaceChildren();
      v.variablen.forEach((x) => {
        const b = el("button", { type: "button", title: x.beschreibung }, ["{" + x.name + "}"]);
        b.addEventListener("mousedown", (ev) => ev.preventDefault());  // Cursor im Textfeld behalten
        b.addEventListener("click", () => einfuegen(x.name));
        chips.appendChild(b);
      });
      platzFuerEditor();
      $("karte").classList.add("bearbeiten");
      $("editor").hidden = false;
      q.value = T("s.vorlage_bearbeiten");
      q.readOnly = true;
      pruefen();
      vtext.focus();
    } catch (e) {
      items = [{ art: "hinweis", titel: T("s.vorlage_fehlt"), detail: e.message, befehl: null, args: {} }];
      sel = 0;
      zeichnen();
    }
  }

  function editorZu() {
    $("karte").classList.remove("bearbeiten");
    $("editor").hidden = true;
    q.readOnly = false;
  }

  async function speichern(oeffnen) {
    try {
      await api("POST", "/api/befehle/vorlage.setzen", { text: vtext.value });
      if (oeffnen) await api("POST", "/api/befehle/vorlage.oeffnen", {});
      editorZu();
      await schliessen();
    } catch (e) {
      $("vfehler").classList.add("fehler");
      $("vfehler").textContent = e.message;
    }
  }

  vtext.addEventListener("input", pruefen);
  vtext.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") { editorZu(); q.value = ""; laden(); q.focus(); ev.preventDefault(); }
    else if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { speichern(false); ev.preventDefault(); }
  });
  $("vspeichern").addEventListener("click", () => speichern(false));
  $("vkachel").addEventListener("click", () => speichern(true));

  // --- Layout-Editor (E5): Raster 12 × 12; per Ziehen angepasste Layouts im feinen Raster 48 × 48 -------
  let R = 12;            // Raster des bearbeiteten Layouts (neue: 12)
  const raster = $("lraster");
  const lname = $("lname");
  let lfelder = [];      // [[x, y, b, h], …] in Einheiten
  let lsel = -1;
  let lregeln = { min_seite: 2, max_felder: 9 };
  let lstandard = [];
  let zug = null;        // laufendes Aufziehen: {x0, y0, x1, y1}
  const NAME_RE = /^[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}$/;

  function ueberlappt(a, b) {
    return a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3];
  }

  function zelle(ev) {
    const r = raster.getBoundingClientRect();
    const cx = Math.floor((ev.clientX - r.left) / r.width * R);
    const cy = Math.floor((ev.clientY - r.top) / r.height * R);
    return [Math.max(0, Math.min(R - 1, cx)), Math.max(0, Math.min(R - 1, cy))];
  }

  function zugRect() {
    const x = Math.min(zug.x0, zug.x1), y = Math.min(zug.y0, zug.y1);
    return [x, y, Math.abs(zug.x1 - zug.x0) + 1, Math.abs(zug.y1 - zug.y0) + 1];
  }

  // Kleinste Feldseite im Raster R (immer 1/6 der Fläche; lregeln.min_seite gilt für das Raster 12)
  function minSeite() {
    return lregeln.min_seite * R / (lregeln.raster || 12);
  }

  function fehlerVon(r) {
    const m = minSeite();
    if (r[2] < m || r[3] < m) return T("s.min_feld", { m: m });
    const i = lfelder.findIndex((f) => ueberlappt(f, r));
    if (i >= 0) return T("s.ueberlappt", { n: i + 1 });
    if (lfelder.length >= lregeln.max_felder) return T("s.max_felder", { n: lregeln.max_felder });
    return null;
  }

  function platz(e, r, rr) {
    const q = rr || R;
    e.style.left = (r[0] / q * 100) + "%";
    e.style.top = (r[1] / q * 100) + "%";
    e.style.width = (r[2] / q * 100) + "%";
    e.style.height = (r[3] / q * 100) + "%";
  }

  function lzeichnen() {
    raster.replaceChildren();
    lfelder.forEach((f, i) => {
      const x = el("button", { type: "button", className: "x", title: T("s.feld_loeschen"), tabIndex: -1 }, ["×"]);
      x.addEventListener("mousedown", (ev) => { ev.stopPropagation(); ev.preventDefault(); });
      x.addEventListener("click", (ev) => { ev.stopPropagation(); lfelder.splice(i, 1); lsel = -1; lzeichnen(); });
      const d = el("div", { className: "f" + (i === lsel ? " sel" : "") }, [String(i + 1), x]);
      platz(d, f);
      // preventDefault: kein Markieren/Ziehen durch WebKit (hielte sonst die Maus fest und schluckte Tasten)
      d.addEventListener("mousedown", (ev) => {
        ev.stopPropagation();
        ev.preventDefault();
        lsel = i;
        lzeichnen();
        raster.focus();
      });
      raster.appendChild(d);
    });
    if (zug) {
      const r = zugRect();
      const g = el("div", { className: "geist" + (fehlerVon(r) ? " schlecht" : "") });
      platz(g, r);
      raster.appendChild(g);
    }
    lstatusSetzen(zug ? fehlerVon(zugRect()) : null);
  }

  function lstatusSetzen(fehler) {
    const st = $("lstatus");
    const name = lname.value.trim();
    const nameOk = NAME_RE.test(name) && lstandard.indexOf(name.toLowerCase()) < 0;
    lname.setAttribute("aria-invalid", name && !nameOk ? "true" : "false");
    let text;
    if (fehler) text = fehler;
    else if (name && !nameOk) { fehler = true; text = T(lstandard.indexOf(name.toLowerCase()) >= 0 ? "s.name_fest" : "s.name_regel"); }
    else if (!lfelder.length) text = T("s.aufziehen", { m: minSeite() });
    else {
      const frei = R * R - lfelder.reduce((s, f) => s + f[2] * f[3], 0);
      text = (lfelder.length === 1 ? T("s.ein_feld") : T("s.felder", { n: lfelder.length })) +
        (frei ? T("s.frei_einheiten", { n: frei }) : T("s.voll"));
    }
    st.textContent = text;
    st.classList.toggle("fehler", !!fehler);
    const bereit = nameOk && lfelder.length > 0;
    $("lspeichern").disabled = !bereit;
    $("lanwenden").disabled = !bereit;
  }

  raster.addEventListener("mousedown", (ev) => {
    if (ev.button !== 0) return;
    const [x, y] = zelle(ev);
    zug = { x0: x, y0: y, x1: x, y1: y };
    lsel = -1;
    raster.focus();
    lzeichnen();
    ev.preventDefault();
  });
  window.addEventListener("mousemove", (ev) => {
    if (!zug) return;
    const [x, y] = zelle(ev);
    if (x !== zug.x1 || y !== zug.y1) { zug.x1 = x; zug.y1 = y; lzeichnen(); }
  });
  window.addEventListener("mouseup", () => {
    if (!zug) return;
    const r = zugRect();
    const f = fehlerVon(r);
    zug = null;
    if (!f) { lfelder.push(r); lsel = lfelder.length - 1; }
    lzeichnen();
    if (f && !(r[2] === 1 && r[3] === 1)) lstatusSetzen(f);  // ein einzelner Klick ist kein Fehler
  });
  raster.addEventListener("keydown", (ev) => {
    if ((ev.key === "Delete" || ev.key === "Backspace") && lsel >= 0) {
      lfelder.splice(lsel, 1);
      lsel = Math.min(lsel, lfelder.length - 1);
      lzeichnen();
      ev.preventDefault();
    } else if (ev.key === "z" && (ev.ctrlKey || ev.metaKey) && lfelder.length) {
      lfelder.pop();
      lsel = -1;
      lzeichnen();
      ev.preventDefault();
    }
  });
  lname.addEventListener("input", () => lstatusSetzen(null));

  async function layoutEditor(name) {
    try {
      const li = await api("GET", "/api/layouts");
      lregeln = li;
      lstandard = li.layouts.filter((l) => l.standard).map((l) => l.name.toLowerCase());
      const start = $("lstart");
      start.replaceChildren();
      li.layouts.filter((l) => l.standard).forEach((l) => {
        const ikon = el("span", { className: "ikon" });
        l.felder.forEach((f) => { const i = el("i"); platz(i, f, l.raster || 12); ikon.appendChild(i); });
        const lt = T("lt." + l.name);           // Name wie in der Suche („Hälften“), unbekannte wie vom Daemon
        const b = el("button", { type: "button", title: T("s.ausgang_von", { name: lt === "lt." + l.name ? l.name : lt }) }, [ikon]);
        // Ausgangspunkt im Raster des bearbeiteten Layouts (Standard-Layouts liegen im Raster 12)
        b.addEventListener("click", () => {
          lfelder = l.felder.map((f) => f.map((v) => v * R / (l.raster || 12)));
          lsel = -1;
          lzeichnen();
        });
        start.appendChild(b);
      });
      const vorhanden = name && li.layouts.find((l) => l.name === name && !l.standard);
      R = vorhanden && vorhanden.raster ? vorhanden.raster : 12;
      raster.style.backgroundSize = "calc(100% / " + R + ") calc(100% / " + R + ")";
      lfelder = vorhanden ? vorhanden.felder.map((f) => f.slice()) : [];
      lname.value = vorhanden ? name : "";
      lsel = -1;
      zug = null;
      platzFuerEditor();
      $("karte").classList.add("layout");
      document.body.classList.add("layout");
      $("leditor").hidden = false;
      q.value = vorhanden ? T("s.layout_bearbeiten", { name: name }) : T("s.layout_neu");
      q.readOnly = true;
      lzeichnen();
      if (li.fehler) lstatusSetzen(li.fehler);
      (vorhanden ? raster : lname).focus();
    } catch (e) {
      items = [{ art: "hinweis", titel: T("s.editor_fehlt"), detail: e.message, befehl: null, args: {} }];
      sel = 0;
      zeichnen();
    }
  }

  function layoutZu() {
    $("karte").classList.remove("layout");
    document.body.classList.remove("layout");
    $("leditor").hidden = true;
    zug = null;
    q.readOnly = false;
  }

  async function layoutSpeichern(anwenden) {
    const name = lname.value.trim();
    try {
      const args = { name: name, felder: lfelder.map((f) => f.join(",")).join(";") };
      if (R !== 12) args.raster = String(R);
      await api("POST", "/api/befehle/layout.speichern", args);
      if (anwenden) await api("POST", "/api/befehle/layout.setzen", { name: name });
      layoutZu();
      await schliessen();
    } catch (e) {
      lstatusSetzen(e.message);
    }
  }
  $("lspeichern").addEventListener("click", () => layoutSpeichern(false));
  $("lanwenden").addEventListener("click", () => layoutSpeichern(true));
  $("lleeren").addEventListener("click", () => { lfelder = []; lsel = -1; lzeichnen(); raster.focus(); });
  // Abbrechen wie Esc: zurück zur Suche (seit 21.12. auch als Knopf; vorher ging es nur mit Esc)
  function layoutAbbrechen() {
    layoutZu();
    q.value = "";
    laden();
    q.focus();
  }
  $("labbrechen").addEventListener("click", layoutAbbrechen);
  $("leditor").addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") { layoutAbbrechen(); ev.preventDefault(); }
    else if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) {
      if (!$("lanwenden").disabled) layoutSpeichern(true);
      ev.preventDefault();
    }
  });

  // Befehl ausführen, danach schließt die Suche. Was er öffnet, ersetzt die aktive Kachel (der Daemon schließt sie
  // wie einen Tab). frei (Shift+Enter, Shift+Klick): ins nächste freie Feld, die aktive Kachel bleibt.
  async function befehlAusfuehren(befehl, args, frei) {
    try {
      if (frei) await api("POST", "/api/befehle/suche.ins_freie_feld", {});
      await api("POST", "/api/befehle/" + encodeURIComponent(befehl), args || {});
      await schliessen();
    } catch (e) {
      items = [{ art: "hinweis", titel: T("s.nicht_moeglich"), detail: e.message, befehl: null, args: {} }].concat(items);
      sel = 0;
      zeichnen();
    }
  }

  async function ausfuehren(frei) {
    const it = items[sel];
    if (!it || !it.befehl) return;
    if (it.befehl === "vorlage.bearbeiten") { bearbeiten(); return; }  // nur in der Seite, kein Daemon-Befehl
    if (it.befehl === "layout.bearbeiten") { layoutEditor(it.args && it.args.name); return; }
    await befehlAusfuehren(it.befehl, it.args, frei);
  }

  q.addEventListener("input", laden);
  q.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowDown") { sel = Math.min(sel + 1, items.length - 1); markieren(); ev.preventDefault(); }
    else if (ev.key === "ArrowUp") { sel = Math.max(sel - 1, 0); markieren(); ev.preventDefault(); }
    // Enter erst nach der Antwort auf die zuletzt getippte Eingabe: sonst liefe ein veralteter Vorschlag.
    else if (ev.key === "Enter") {
      const nr = anfrageNr, frei = ev.shiftKey;
      ladend.then(() => { if (nr === anfrageNr) ausfuehren(frei); });
      ev.preventDefault();
    }
    else if (ev.key === "Escape") { schliessen(); ev.preventDefault(); }
  });
  // Klick neben die Karte schließt
  document.body.addEventListener("mousedown", (ev) => { if (ev.target === document.body) schliessen(); });

  function neu() {
    // Nicht leeren: das Feld wurde schon beim Schließen geleert. Was jetzt drinsteht, hat der Nutzer
    // gerade getippt (die Taste kann vor dieser Benachrichtigung ankommen) und darf nicht verloren gehen.
    document.documentElement.classList.add("gezeigt");  // erst ab der ersten Öffnung sichtbar (suche.css)
    laden();
    q.focus();
    const k = $("karte");
    k.classList.remove("auf");
    void k.offsetWidth;  // Animation neu starten
    k.classList.add("auf");
  }
  // Das Fenster bekommt die Tastatur (seit cog-Patch 0007 meldet WebKit das wirklich): ins Suchfeld – außer ein Editor
  // der Seite ist offen (Vorlage, Layout); dessen Feld bekommt die Schreibmarke von WebKit selbst zurück.
  window.addEventListener("focus", () => {
    const k = $("karte").classList;
    if (!k.contains("bearbeiten") && !k.contains("layout")) q.focus();
  });

  // Super+N (suche.neues_fenster): Was die Suche öffnet, kommt als weiteres Fenster in die Ansicht. Das sagen
  // Platzhalter und Fußzeile; Enter wirkt dann wie Shift+Enter (der Daemon kennt den Modus schon).
  // In schmalen Feldern wären die langen Platzhalter abgeschnitten: dann die kurzen (Punkt 2, PLAN 3x). Grenzen nach
  // den Bildern der Probe (tests/vm/probe_responsiv.py): Der lange Text passt im Neuntel (410 px), im kleinsten Feld
  // (320 px) nicht. Der für Super+N braucht rund 460 px und passt erst im Viertel.
  const schmal = matchMedia("(max-width: 399px)"), schmalFrei = matchMedia("(max-width: 479px)");
  let freiJetzt = false;
  function modus(frei) {
    freiJetzt = !!frei;
    if (frei) q.placeholder = T(schmalFrei.matches ? "s.frei_kurz" : "s.frei");
    else q.placeholder = T(schmal.matches ? "s.feld_kurz" : "s.feld");
    fussZeigen();
  }
  // Fußzeile nach der gewählten Zeile (21.12.): Ein offenes Fenster holt Enter nach vorn, auch mit Shift
  function fussZeigen() {
    const it = sel >= 0 ? items[sel] : null;
    const fenster = !!(it && it.art === "kachel");
    $("fuss-enter").textContent = T(fenster ? "s.fuss_wechseln" : freiJetzt ? "s.fuss_enter_frei" : "s.fuss_enter");
    $("fuss-shift").hidden = freiJetzt || fenster;
  }
  schmal.addEventListener("change", () => modus(freiJetzt));
  schmalFrei.addEventListener("change", () => modus(freiJetzt));
  modus(false);

  // Wartet darauf, dass der Daemon die Suche (erneut) öffnet.
  let warOffen = false;
  async function warten() {
    for (;;) {
      try {
        const z = await api("GET", "/api/suche/zustand?seit=" + seq);
        if (z.seq !== seq) {
          seq = z.seq;
          if (!z.offen || warOffen) {  // vom Daemon geschlossen (Klick daneben, Sperre …): Loslassen kommt nicht mehr
            gedrueckt.clear();
            losFertig(true);
          }
          if (z.offen && warOffen) leeren();  // Schließen und Öffnen verpasst: alter Text ist veraltet
          if (z.offen) modus(z.frei);
          if (z.offen) neu(); else leeren();
          warOffen = z.offen;
        }
      } catch (e) {
        await new Promise((r) => setTimeout(r, 1000));
      }
    }
  }
  if (token) { laden(); warten(); }
})();
