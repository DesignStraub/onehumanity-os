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
  const LAYOUT_LABEL = { full: "1", halves: "½", thirds: "⅓", columns: "|||", quarters: "⊞" };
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
    const zeigen = !!(z.sicherer_start || z.fehler);
    $("hinweis").hidden = !zeigen;
    if (!zeigen) return;
    $("hinweis-text").textContent = z.sicherer_start
      ? "Sicherer Start: " + z.fehlstarts + " Starts nacheinander gescheitert – leeres Raster."
      : "Letzter Zustand nicht geladen: " + z.fehler;
    $("hinweis-laden").hidden = !z.ladbar;
  }

  function render() {
    renderHinweis();
    const o = state.outputs.find((x) => x.name === output) || null;
    const lk = JSON.stringify([state.layouts, o && o.layout]);
    if (lk !== layKey) {
      layKey = lk;
      const lay = $("layouts");
      lay.replaceChildren();
      state.layouts.forEach((name) => {
        const b = el("button", { type: "button", title: LAYOUT_TITLE[name] || name }, [LAYOUT_LABEL[name] || name]);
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
