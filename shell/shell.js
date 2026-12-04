"use strict";
// One-Humanity-Leiste (Dock, unten): Aufteilungen, Favoriten, Suche.
// Alles andere (Adresse, offene Kacheln, Arbeitsräume, Favoriten verwalten) liegt in der Suche.
// Spricht nur mit der System-API des Daemons (gleicher Ursprung). Kein Framework, kein innerHTML.
(function () {
  const params = new URLSearchParams(location.hash.slice(1));
  const token = params.get("token");
  const output = params.get("output") || "focused";
  // Token sofort aus der Adresse entfernen.
  history.replaceState(null, "", "/");

  const $ = (id) => document.getElementById(id);
  const LAYOUT_TITLE = {
    full: "Voll", halves: "Hälften", thirds: "Drittel (1/3 + 2/3)", columns: "Spalten (3 × 1/3)", quarters: "Viertel (2 × 2)",
  };

  let msgTimer = null;
  function msg(text) {
    $("msg").textContent = text || "";
    $("msg").title = text || "";
    clearTimeout(msgTimer);
    if (text) msgTimer = setTimeout(() => msg(""), 6000);
  }

  if (!token) {
    msg("Kein Token – Leiste nur vom Daemon aus startbar.");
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

  async function act(fn) {
    try { msg(""); await fn(); } catch (e) { msg(e.message); }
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

  let state = null;
  let layKey = "";
  let favKey = "";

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
      host = { vorlage: "Vorlage", dateien: "Dateien", einstellungen: "Einstellungen" }[t.art] || "";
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

  function render() {
    renderHinweis();
    const o = state.outputs.find((x) => x.name === output) || null;
    renderAdresse(o);
    // Nur Aufteilungen anbieten, die zur Zahl der offenen Kacheln passen (mind. eine, aktive immer).
    const felder = state.layout_felder || {};
    const n = Math.max(1, o ? o.tiles.length : 0);
    const passend = state.layouts.filter((name) => (felder[name] || [0]).length <= n || (o && o.layout === name));
    const lk = JSON.stringify([passend, o && o.layout]);
    if (lk !== layKey) {
      layKey = lk;
      const lay = $("layouts");
      lay.replaceChildren();
      passend.forEach((name) => {
        // Symbol: die Felder des Layouts als kleine runde Rechtecke (Prozentangaben über CSSOM, CSP-konform)
        const ikon = el("span", { className: "ikon" });
        (felder[name] || []).forEach((f) => {
          const i = el("i");
          i.style.left = (f[0] * 100) + "%";
          i.style.top = (f[1] * 100) + "%";
          i.style.width = ((f[2] - f[0]) * 100) + "%";
          i.style.height = ((f[3] - f[1]) * 100) + "%";
          ikon.appendChild(i);
        });
        const b = el("button", { type: "button", title: LAYOUT_TITLE[name] || name }, [ikon]);
        b.setAttribute("aria-label", LAYOUT_TITLE[name] || name);
        b.dataset.layout = name;
        b.setAttribute("aria-pressed", String(!!o && o.layout === name));
        b.addEventListener("click", () => act(() => befehl("layout.setzen", { name: name, ausgabe: output })));
        lay.appendChild(b);
      });
    }
    const f = state.favoriten || { liste: [], fehler: null };
    const fk = JSON.stringify(f);
    if (fk === favKey) return;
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
      b.addEventListener("click", () => act(() => befehl("favorit.oeffnen", { nummer: i + 1 })));
      box.appendChild(b);
    });
    if (!f.liste.length) box.appendChild(el("span", { className: "leer" }, ["Favoriten: Super+M merkt die aktive Kachel"]));
    if (f.fehler) msg(f.fehler);
  }

  $("hinweis-laden").addEventListener("click", () => act(() => befehl("zustand.laden")));
  $("suche").addEventListener("click", () => act(() => befehl("suche.oeffnen")));

  async function loop() {
    let version = -1;
    for (;;) {
      try {
        state = await api("GET", "/api/state?since=" + version);
        version = state.version;
        render();
      } catch (e) {
        msg("Verbindung: " + e.message);
        await new Promise((r) => setTimeout(r, 1000));
      }
    }
  }
  loop();
})();
