"use strict";
// One-Humanity-Leiste unten – selbst eine Webview. Elemente nach Einstellung (state.leiste) an drei Orten:
// Suche/Adresse, Desktops, Aufteilungen, Favoriten, Uhr, Einstellungen, Ein/Aus.
// Spricht nur mit der System-API des Daemons (gleicher Ursprung). Kein Framework, kein innerHTML.
// Bewegung über die eigene kleine Hilfe in bewegung.js (FLIP mit der Web Animations API).
(function () {
  const params = new URLSearchParams(location.hash.slice(1));
  const token = params.get("token");
  const output = params.get("output") || "focused";
  // Token sofort aus der Adresse entfernen.
  history.replaceState(null, "", "/");

  const $ = (id) => document.getElementById(id);
  const B = window.Bewegung;
  const LAYOUT_TITLE = {
    full: "Voll", halves: "Hälften", thirds: "Drittel (1/3 + 2/3)", columns: "Spalten (3 × 1/3)", quarters: "Viertel (2 × 2)",
  };
  const SYSTEM_TITEL = { vorlage: "Vorlage", dateien: "Dateien", einstellungen: "Einstellungen", notizen: "Notizen",
    rechner: "Rechner" };
  // Element -> ID im Dokument
  const ELEMENT_ID = { suche: "suche", desktops: "desktops", layouts: "layouts", favoriten: "favoriten", uhr: "uhr",
    einstellungen: "einst", energie: "energie" };
  // Ohne Einstellung im Zustand (älterer Daemon): die frühere Leiste
  const STANDARD = { farbe: "#ffffff", form: "schwebend", datum: true, sekunden: false, animationen: true,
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
    document.body.textContent = "Kein Token – Leiste nur vom Daemon aus startbar.";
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

  let leisteKey = "";
  function renderLeiste() {
    const cfg = state.leiste || STANDARD;
    const k = JSON.stringify(cfg);
    if (k === leisteKey) return;
    leisteKey = k;
    leiste = cfg;
    B.setzen(cfg.animationen);
    $("dock-hg").style.backgroundColor = cfg.farbe;
    document.documentElement.style.setProperty("--leiste", cfg.farbe);   // auch für das Ein/Aus-Menü
    // Schrift und Flächen hell auf dunkler Leiste
    document.body.classList.toggle("leiste-dunkel", helligkeit(cfg.farbe) < 150);
    document.body.classList.toggle("breit", cfg.form === "breit");
    // Elemente auf die Orte verteilen (Reihenfolge der Liste); Hinweis und Meldung immer in der Mitte
    const orte = { links: [], mitte: [$("hinweis")], rechts: [] };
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
      ? "Sicherer Start: " + z.fehlstarts + " Starts nacheinander gescheitert – leeres Raster."
      : z.fehler ? "Letzter Zustand nicht geladen: " + z.fehler : lf;
    $("hinweis-laden").hidden = !(z.ladbar && (z.sicherer_start || z.fehler));
  }

  // Domain der aktiven Kachel (Schutz vor Täuschung: cog öffnet Popups im selben Fenster).
  // URL.hostname liefert IDN als Punycode (xn--…), so fallen ähnlich aussehende Zeichen auf.
  let adrKey = "";
  function renderAdresse(o) {
    const t = o && o.tiles.find((x) => x.id === state.focused_tile);
    let host = "", unsicher = false, voll = "";
    if (t && t.art === "web") {
      try {
        const u = new URL(t.current_url || t.url);
        host = u.hostname.replace(/^www\./, "");
        unsicher = u.protocol !== "https:";
        voll = u.origin;
      } catch (e) { host = ""; }
    } else if (t) {
      host = SYSTEM_TITEL[t.art] || "";
    }
    const k = host + "|" + unsicher;
    if (k === adrKey) return;
    adrKey = k;
    const a = $("adresse");
    a.textContent = host;
    a.classList.toggle("unsicher", unsicher);
    $("suche").classList.toggle("mit-adresse", !!host);
    $("suche").title = (host ? (unsicher ? "Unverschlüsselt: " : "") + voll + " – " : "") +
      "Suchen (Super antippen oder Super+Leertaste)";
  }

  // Desktops: erscheinen, sobald mehr Kacheln offen sind, als das Layout Felder hat.
  // Symbol = Layout des Desktops, belegte Felder voll; ein Klick zeigt den Desktop.
  let deskKey = "";
  function renderDesktops(o) {
    const box = $("desktops");
    const seiten = o ? o.seiten : [];
    box.hidden = seiten.length < 2;
    const belegung = seiten.map((_s, i) => o.tiles.filter((t) => t.seite === i).map((t) => t.slot));
    const k = JSON.stringify([seiten.map((s) => [s.layout, felder()[s.layout]]), belegung, o && o.seite]);
    if (k === deskKey) return;
    deskKey = k;
    box.replaceChildren();
    seiten.forEach((s, i) => {
      const n = s.kacheln.length;
      const b = el("button", { type: "button", className: "desk" },
        [ikon(s.layout, new Set(belegung[i])), el("span", { className: "nr" }, [String(i + 1)])]);
      b.title = "Desktop " + (i + 1) + " von " + seiten.length + ": " + (LAYOUT_TITLE[s.layout] || s.layout) +
        ", " + n + (n === 1 ? " Kachel" : " Kacheln") + " (Super+Tab / Super+Shift+Tab)";
      b.setAttribute("aria-label", "Desktop " + (i + 1));
      b.setAttribute("aria-pressed", String(i === o.seite));
      b.dataset.desktop = String(i + 1);
      b.addEventListener("click", () => act(() => befehl("seite.zeigen", { nummer: i + 1, ausgabe: output })));
      box.appendChild(b);
    });
  }

  // Nur Aufteilungen anbieten, die zur Zahl der offenen Kacheln passen (mind. eine, aktive immer).
  // Mehr Kacheln als Felder ist erlaubt: der Rest liegt auf weiteren Desktops.
  let layKey = "";
  function renderLayouts(o) {
    const f = felder();
    const n = Math.max(1, o ? o.tiles.length : 0);
    const passend = state.layouts.filter((name) => (f[name] || [0]).length <= n || (o && o.layout === name));
    const lk = JSON.stringify([passend, o && o.layout, passend.map((name) => f[name])]);
    if (lk === layKey) return;
    layKey = lk;
    const lay = $("layouts");
    lay.replaceChildren();
    passend.forEach((name) => {
      const b = el("button", { type: "button", title: LAYOUT_TITLE[name] || name }, [ikon(name)]);
      b.setAttribute("aria-label", LAYOUT_TITLE[name] || name);
      b.dataset.layout = name;
      b.setAttribute("aria-pressed", String(!!o && o.layout === name));
      b.addEventListener("click", () => act(() => befehl("layout.setzen", { name: name, ausgabe: output })));
      lay.appendChild(b);
    });
  }

  let favKey = "";
  function renderFavoriten() {
    const aktiv = alleKacheln().find((x) => x.id === state.focused_tile);
    const merkbar = !!aktiv && aktiv.art === "web";
    $("merken").disabled = !merkbar;
    $("merken").title = merkbar ? "Aktive Kachel als Favorit merken (Super+M)"
      : "Merken geht bei Webseiten (die aktive Kachel ist keine)";
    const f = state.favoriten || { liste: [], fehler: null };
    const fk = JSON.stringify(f);
    if (fk === favKey) return null;
    const vorher = favKey === "" ? null : new Set(Array.from($("favs").children).map((b) => b.dataset.schluessel));
    favKey = fk;
    const box = $("favs");
    box.replaceChildren();
    f.liste.forEach((fav, i) => {
      const raum = fav.typ === "raum";
      const titel = raum ? fav.name : (fav.titel || kurz(fav.url));
      const b = el("button", { type: "button", className: "fav" + (raum ? " raum" : ""),
        title: (raum ? "Arbeitsraum " + fav.name : fav.url) + (i < 9 ? " (Super+Shift+" + (i + 1) + ")" : "") },
      [el("span", { className: "nr" }, [String(i + 1)]), el("span", { className: "t" }, [titel])]);
      b.dataset.favorit = String(i + 1);
      b.dataset.schluessel = raum ? "raum:" + fav.name : "url:" + fav.url;
      b.addEventListener("click", () => act(() => befehl("favorit.oeffnen", { nummer: i + 1 })));
      box.appendChild(b);
      if (vorher && !vorher.has(b.dataset.schluessel)) B.einblenden(b);
    });
    return f.fehler || null;
  }

  // Uhr: Zeitzone vom Daemon (die Webview kennt nur die Zone ihres Starts); Takt genau zur Minute bzw. Sekunde
  const formate = new Map();
  function format(d, opt, zone) {
    const k = JSON.stringify([opt, zone || ""]);
    let f = formate.get(k);
    if (!f) {
      try {
        f = new Intl.DateTimeFormat("de-DE", Object.assign({}, opt, zone ? { timeZone: zone } : {}));
      } catch (e) {
        f = new Intl.DateTimeFormat("de-DE", opt);       // unbekannte Zone: Ortszeit der Webview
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
    const schritt = leiste.sekunden ? 1000 : 60000;
    uhrTimer = setTimeout(renderUhr, schritt - (jetzt.getTime() % schritt) + 25);
  }

  // Ein/Aus: erster Klick zeigt "Neu starten" und "Ausschalten", der zweite führt aus. Das Menü legt sich
  // neben den Knopf über die Leiste (zur Bildmitte hin): nichts verschiebt sich, unter dem Mauszeiger bleibt
  // der Ein/Aus-Knopf. Klicks in den ersten 450 ms zählen nicht (kein versehentlicher Doppelklick).
  // Schließt nach 8 s, mit Escape oder einem Klick daneben.
  const SPERRE_MS = 450;
  let energieOffen = false;
  let energieTimer = 0;
  let energieSeit = 0;
  function energie(auf) {
    if (auf === energieOffen) return;
    energieOffen = auf;
    clearTimeout(energieTimer);
    const m = $("energie-menue");
    $("ein-aus").setAttribute("aria-expanded", String(auf));
    $("energie").classList.toggle("offen", auf);
    if (auf) {
      const r = $("ein-aus").getBoundingClientRect();
      const rechts = r.left + r.width / 2 < window.innerWidth / 2;     // Knopf links: Menü öffnet nach rechts
      $("energie").classList.toggle("nach-rechts", rechts);
      m.hidden = false;
      energieSeit = performance.now();
      B.gleiten(m, rechts ? -10 : 10);
      energieTimer = setTimeout(() => energie(false), 8000);
    } else {
      B.ausblenden(m, () => { if (!energieOffen) m.hidden = true; });
    }
  }
  function energieBefehl(name, text) {
    return () => {
      if (performance.now() - energieSeit < SPERRE_MS) return;
      energie(false);
      act(() => befehl(name), text);
    };
  }

  function render() {
    let fehler = null;
    umbau(() => {
      renderDarstellung();
      renderLeiste();
      renderHinweis();
      const o = ausgabe();
      renderAdresse(o);
      renderDesktops(o);
      renderLayouts(o);
      fehler = renderFavoriten();
      renderUhr();
      zonenPflegen();
    });
    ersterLauf = false;
    const hinweis = neueMeldung();
    if (fehler) msg(fehler);
    else if (hinweis) msg(hinweis, "ok", 10000);
  }

  $("hinweis-laden").addEventListener("click", () => act(() => befehl("zustand.laden")));
  $("suche").addEventListener("click", () => act(() => befehl("suche.oeffnen")));
  $("merken").addEventListener("click", () => act(() => befehl("favorit.hinzufuegen")));
  $("einst").addEventListener("click", () => act(() => befehl("einstellungen.oeffnen")));
  $("ein-aus").addEventListener("click", () => energie(!energieOffen));
  $("neustart").addEventListener("click", energieBefehl("energie.neustart", "Wird neu gestartet …"));
  $("ausschalten").addEventListener("click", energieBefehl("energie.ausschalten", "Wird ausgeschaltet …"));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") energie(false);
  });
  document.addEventListener("click", (e) => {
    if (energieOffen && !$("energie").contains(e.target)) energie(false);
  });
  // Rechtsklick auf die Leiste: Einstellungen (dort auch die Leiste selbst: Farbe, Form, Elemente)
  $("dock").addEventListener("contextmenu", (e) => {
    e.preventDefault();
    act(() => befehl("einstellungen.oeffnen"));
  });

  async function loop() {
    let version = -1;
    for (;;) {
      try {
        state = await api("GET", "/api/state?since=" + version);
        version = state.version;
        render();
      } catch (e) {
        if (state) msg("Verbindung: " + e.message);
        await new Promise((r) => setTimeout(r, 1000));
      }
    }
  }
  loop();
})();
