"use strict";
// Zentrale Suche: eigene System-Webview mit eigenem Token (Rolle "suche").
// Holt Vorschläge vom Daemon und führt nur deren Befehle aus. Kein innerHTML.
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/suche");
  const $ = (id) => document.getElementById(id);
  const q = $("q");
  const liste = $("liste");
  const ICON = { kachel: "▣", favorit: "★", adresse: "↗", raum: "▦", system: "⚙", hinweis: "i" };
  let items = [];
  let sel = 0;
  let anfrageNr = 0;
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
      const li = el("li", { className: "v " + it.art, id: "v" + i }, [
        el("span", { className: "ic" }, [it.art === "web" ? el("span", { className: "lupe-w" }) : (ICON[it.art] || "•")]),
        el("span", { className: "txt" }, [el("div", { className: "t" }, [it.titel]), el("div", { className: "d" }, [it.detail || ""])]),
      ]);
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", i === sel ? "true" : "false");
      li.addEventListener("mousemove", () => { if (sel !== i) { sel = i; markieren(); } });
      li.addEventListener("click", () => { sel = i; ausfuehren(); });
      liste.appendChild(li);
    });
    q.setAttribute("aria-activedescendant", items.length ? "v" + sel : "");
  }

  function markieren() {
    Array.from(liste.children).forEach((li, i) => li.setAttribute("aria-selected", i === sel ? "true" : "false"));
    const cur = liste.children[sel];
    if (cur) cur.scrollIntoView({ block: "nearest" });
    q.setAttribute("aria-activedescendant", items.length ? "v" + sel : "");
  }

  async function laden() {
    const nr = ++anfrageNr;
    try {
      const out = await api("GET", "/api/suche?q=" + encodeURIComponent(q.value));
      if (nr !== anfrageNr) return; // veraltete Antwort
      items = out.vorschlaege;
      sel = 0;
      zeichnen();
    } catch (e) {
      items = [{ art: "hinweis", titel: "Fehler", detail: e.message, befehl: null, args: {} }];
      sel = 0;
      zeichnen();
    }
  }

  function leeren() {
    // Vor dem Verstecken leeren: beim nächsten Öffnen blitzt kein alter Text auf.
    anfrageNr++;
    editorZu();
    q.value = "";
    items = [];
    zeichnen();
  }

  function schliessen() {
    leeren();
    return api("POST", "/api/befehle/suche.schliessen", {}).catch(() => {});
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
    f.textContent = unbekannt.length ? "Unbekannt: " + unbekannt.join(" ") + " (bleibt als Text stehen)"
      : vtext.value.length + " Zeichen · Platzhalter anklicken zum Einfügen";
  }

  function einfuegen(name) {
    const a = vtext.selectionStart, b = vtext.selectionEnd, ins = "{" + name + "}";
    vtext.value = vtext.value.slice(0, a) + ins + vtext.value.slice(b);
    vtext.focus();
    vtext.selectionStart = vtext.selectionEnd = a + ins.length;
    pruefen();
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
      $("karte").classList.add("bearbeiten");
      $("editor").hidden = false;
      q.value = "Vorlage bearbeiten";
      q.readOnly = true;
      pruefen();
      vtext.focus();
    } catch (e) {
      items = [{ art: "hinweis", titel: "Vorlage nicht verfügbar", detail: e.message, befehl: null, args: {} }];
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

  async function ausfuehren() {
    const it = items[sel];
    if (!it || !it.befehl) return;
    if (it.befehl === "vorlage.bearbeiten") { bearbeiten(); return; }  // nur in der Seite, kein Daemon-Befehl
    try {
      await api("POST", "/api/befehle/" + encodeURIComponent(it.befehl), it.args || {});
      await schliessen();
    } catch (e) {
      items = [{ art: "hinweis", titel: "Nicht möglich", detail: e.message, befehl: null, args: {} }].concat(items);
      sel = 0;
      zeichnen();
    }
  }

  q.addEventListener("input", laden);
  q.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowDown") { sel = Math.min(sel + 1, items.length - 1); markieren(); ev.preventDefault(); }
    else if (ev.key === "ArrowUp") { sel = Math.max(sel - 1, 0); markieren(); ev.preventDefault(); }
    else if (ev.key === "Enter") { ausfuehren(); ev.preventDefault(); }
    else if (ev.key === "Escape") { schliessen(); ev.preventDefault(); }
  });
  // Klick neben die Karte schließt
  document.body.addEventListener("mousedown", (ev) => { if (ev.target === document.body) schliessen(); });

  function neu() {
    q.value = "";
    laden();
    q.focus();
    const k = $("karte");
    k.classList.remove("auf");
    void k.offsetWidth;  // Animation neu starten
    k.classList.add("auf");
  }
  window.addEventListener("focus", () => q.focus());

  // Wartet darauf, dass der Daemon die Suche (erneut) öffnet.
  async function warten() {
    for (;;) {
      try {
        const z = await api("GET", "/api/suche/zustand?seit=" + seq);
        if (z.seq !== seq) {
          seq = z.seq;
          if (z.offen) neu(); else leeren();
        }
      } catch (e) {
        await new Promise((r) => setTimeout(r, 1000));
      }
    }
  }
  if (token) { laden(); warten(); }
})();
