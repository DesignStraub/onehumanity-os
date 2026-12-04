"use strict";
// One-Humanity-Shell: spricht nur mit der System-API des Daemons (gleicher Ursprung).
// Kein Framework, kein Build, keine externen Quellen, kein innerHTML.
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

  function msg(text) {
    $("msg").textContent = text || "";
    $("msg").title = text || "";
  }

  if (!token) {
    msg("Kein Token – Shell nur vom Daemon aus startbar.");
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

  // Aktionen laufen über das Befehlsmodell (dieselben Befehle wie Tastatur und onectl).
  function befehl(name, params) {
    return api("POST", "/api/befehle/" + encodeURIComponent(name), params || {});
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

  function labelOf(url) {
    try {
      // Kurz: letzter Pfadteil, sonst Hostname. Die volle URL steht im Tooltip.
      const u = new URL(url);
      const parts = u.pathname.split("/").filter(Boolean);
      return parts.length ? decodeURIComponent(parts[parts.length - 1]) : u.hostname;
    } catch (e) { return url; }
  }

  let state = null;

  function myOutput() {
    if (!state) return null;
    return state.outputs.find((o) => o.name === output) || null;
  }

  function render() {
    const o = myOutput();
    const lay = $("layouts");
    lay.replaceChildren();
    state.layouts.forEach((name) => {
      const b = el("button", { type: "button", title: LAYOUT_TITLE[name] + " – " + name }, [LAYOUT_LABEL[name] || name]);
      b.dataset.layout = name;
      b.setAttribute("aria-pressed", String(!!o && o.layout === name));
      b.addEventListener("click", () => act(() => befehl("layout.setzen", { name: name, ausgabe: output })));
      lay.appendChild(b);
    });

    const box = $("tiles");
    box.replaceChildren();
    if (!o) return;
    o.tiles.slice().sort((a, b) => a.slot - b.slot).forEach((t) => {
      const path = "/api/tiles/" + encodeURIComponent(t.id);
      const cur = t.current_url || t.url;
      const label = el("button", { type: "button", className: "label", title: cur }, [labelOf(cur)]);
      label.addEventListener("click", () => act(() => api("POST", path + "/focus")));
      const next = el("button", { type: "button", title: "In nächstes Feld" }, ["→"]);
      next.addEventListener("click", () => act(() => api("POST", path + "/move", { direction: "next" })));
      const other = el("button", { type: "button", title: "Auf andere Ausgabe" }, ["⇄"]);
      other.addEventListener("click", () => act(() => api("POST", path + "/move", { direction: "other-output" })));
      const close = el("button", { type: "button", title: "Schließen" }, ["×"]);
      close.addEventListener("click", () => act(() => api("DELETE", path)));
      const cls = ["tile", t.visible ? "visible" : "hidden-tab", state.focused_tile === t.id ? "focused" : ""];
      const chip = el("div", { className: cls.join(" ") }, [el("span", { className: "slot" }, [String(t.slot + 1)]), label, next, other, close]);
      chip.dataset.tile = t.id;
      box.appendChild(chip);
    });
    renderFavorites();
  }

  let favKey = "";
  function renderFavorites() {
    const f = state.favoriten || { liste: [], fehler: null };
    const key = JSON.stringify(f);
    if (key === favKey) return;  // Auswahl nicht bei jedem Zustand zurücksetzen
    favKey = key;
    const sel = $("fav-list");
    const keep = sel.value;
    sel.replaceChildren();
    f.liste.forEach((fav, i) => {
      const text = (i + 1) + " · " + (fav.typ === "raum" ? "Raum " + fav.name : (fav.titel || labelOf(fav.url)));
      sel.appendChild(el("option", { value: String(i + 1), title: fav.typ === "raum" ? fav.name : fav.url }, [text]));
    });
    if (keep && Array.from(sel.options).some((o) => o.value === keep)) sel.value = keep;
    if (f.fehler) msg(f.fehler);
  }

  function chosenFavorite() {
    const n = parseInt($("fav-list").value, 10);
    if (!n) throw new Error("Kein Favorit gewählt");
    return n;
  }

  $("fav-add").addEventListener("click", () => act(async () => {
    const r = await befehl("favorit.hinzufuegen");
    msg((r.ergebnis.neu ? "Gemerkt als Favorit " : "Schon Favorit ") + r.ergebnis.nummer);
  }));
  $("fav-open").addEventListener("click", () => act(() => befehl("favorit.oeffnen", { nummer: chosenFavorite() })));
  $("fav-del").addEventListener("click", () => act(() => befehl("favorit.entfernen", { nummer: chosenFavorite() })));

  async function refreshWorkspaces() {
    const r = await api("GET", "/api/workspaces");
    const sel = $("ws-list");
    sel.replaceChildren();
    r.workspaces.forEach((n) => sel.appendChild(el("option", { value: n }, [n])));
  }

  $("open").addEventListener("submit", (ev) => {
    ev.preventDefault();
    let url = $("url").value.trim();
    if (!url) return;
    // Bequemlichkeit: ohne Schema https:// annehmen. Die Prüfung macht der Daemon.
    if (!/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(url)) url = "https://" + url;
    act(async () => {
      await befehl("kachel.oeffnen", { url: url, ausgabe: output });
      $("url").value = "";
    });
  });

  $("ws-save").addEventListener("click", () => act(async () => {
    const name = $("ws-name").value.trim();
    if (!name) throw new Error("Name fehlt");
    await befehl("raum.speichern", { name: name });
    await refreshWorkspaces();
    msg("Gespeichert: " + name);
  }));

  $("ws-load").addEventListener("click", () => act(async () => {
    const name = $("ws-list").value;
    if (!name) throw new Error("Kein Arbeitsraum gewählt");
    await befehl("raum.laden", { name: name });
  }));

  // Das URL-Feld hält den Fokus innerhalb der Seite. Bekommt die Shell den
  // Tastaturfokus (Super+Enter), landet die Eingabe direkt dort. (WPE meldet den
  // Fokuswechsel des Fensters nicht zuverlässig als "focus"-Ereignis.)
  $("url").focus();
  window.addEventListener("focus", () => $("url").focus());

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

  act(refreshWorkspaces);
  loop();
})();
