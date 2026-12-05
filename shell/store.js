"use strict";
// App-Store (A5): System-Kachel mit eigenem Token (Rolle "store"). Darf nur die installierten Apps lesen (GET /api/apps,
// Symbole), die Anfrage aus store.oeffnen abholen (Long-Poll GET /api/store/anfrage) und die Befehle aus
// server.STORE_BEFEHLE ausführen. Nur der Daemon spricht mit GitHub.
// Alles von GitHub (Namen, Beschreibungen, Lizenzen, Gründe, Domains) ist nicht vertrauenswürdig: Es kommt nur als
// Text auf die Seite (createElement + Textknoten), nie als HTML. READMEs zeigt der Store nicht.
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/store");
  const $ = (id) => document.getElementById(id);
  const T = (k, w) => window.Texte.t(k, w);
  const PAUSE_MS = 500;             // Suche erst nach dieser Pause beim Tippen (oder sofort mit Enter)

  window.Texte.dazu({
    "store.titel": "App-Store", "store.ansicht": "Ansicht", "store.entdecken": "Entdecken",
    "store.installiert": "Installiert", "store.suchen": "Apps suchen",
    "store.direkt": "Repo-Adresse direkt eingeben", "store.repo_platz": "besitzer/repo oder https://github.com/besitzer/repo",
    "store.ansehen": "Ansehen",
    "store.direkt_text": "Repos ohne das Topic „onehumanity-app“ gelten als unbekannte Quelle.",
    "store.sucht": "Suche läuft …", "store.laedt": "Wird geladen …",
    "store.alle": "{n} Apps im Store", "store.alle_1": "1 App im Store",
    "store.gefunden": "{n} Treffer für „{q}“", "store.gefunden_1": "1 Treffer für „{q}“",
    "store.mehr": "{n} von {gesamt} gezeigt",
    "store.geprueft": "Release und Manifest geprüft: die ersten {n}; die übrigen mit „Prüfen“.",
    "store.limit_pruefen": "GitHub-Limit: weitere Prüfungen in {zeit} möglich.",
    "store.leer_titel": "Noch keine Apps gefunden",
    "store.leer_text": "Apps erscheinen hier, sobald ein öffentliches Repo auf GitHub das Topic „onehumanity-app“ trägt. Du kannst auch eine Repo-Adresse direkt eingeben.",
    "store.nichts_titel": "Nichts gefunden", "store.nichts_text": "Keine App passt zu „{q}“.",
    "store.limit": "GitHub lässt gerade keine weitere Anfrage zu. Noch {zeit} – danach sucht der Store von selbst weiter.",
    "store.limit_ende": "Du kannst wieder suchen.",
    "store.fehler": "Nicht möglich: {text}",
    "store.repo_direkt": "Repo {repo}", "store.sterne": "★ {n}", "store.aktualisiert": "Aktualisiert {datum}",
    "store.lizenz_keine": "Ohne Lizenzangabe",
    "store.unbekannt": "Unbekannte Quelle", "store.archiviert": "Archiviert", "store.ohne_beschreibung": "Ohne Beschreibung",
    "store.release": "Release {tag}", "store.kein_release": "Kein Release", "store.manifest_ok": "Manifest gültig",
    "store.manifest_nein": "Kein gültiges Manifest", "store.manifest_offen": "Manifest nicht geprüft",
    "store.offen": "Release und Manifest noch nicht geprüft", "store.ist_installiert": "Installiert · {v}",
    "store.installieren": "Installieren", "store.pruefen": "Prüfen", "store.oeffnen": "Öffnen",
    "store.aktualisieren": "Auf {v} aktualisieren", "store.prueft": "Wird geprüft …",
    "store.statisch": "Installieren lassen sich nur statische Web-Apps (HTML, CSS, JavaScript) mit einem Release-Paket – keine Apps mit eigenem Server (Node.js, Python …).",
    "d.installieren_titel": "„{name}“ installieren?", "d.aktualisieren_titel": "„{name}“ auf {v} aktualisieren?",
    "d.installieren_text": "Installiert wird genau dieses Release mit dieser Prüfsumme.",
    "d.aktualisieren_text": "Die bisherige Version {v} bleibt erhalten – du kannst zu ihr zurück.",
    "d.quelle": "Quelle", "d.release": "Release", "d.version": "Version", "d.paket": "Paket", "d.pruefsumme": "SHA-256",
    "d.domains": "Erlaubte Domains", "d.keine_domains": "Keine – die App kann nichts aus dem Netz laden.",
    "d.neu": "neu", "d.entfaellt": "entfällt",
    "d.domains_geaendert": "Die Liste der erlaubten Domains hat sich geändert (hervorgehoben).",
    "d.unbekannt": "Unbekannte Quelle: Dieses Repo trägt nicht das Topic „onehumanity-app“. Installiere es nur, wenn du dem Besitzer vertraust.",
    "d.archiviert": "Das Repo ist archiviert: Es bekommt keine Updates mehr.",
    "d.wasm": "Die App nutzt WebAssembly.",
    "d.ja_installieren": "Installieren", "d.ja_aktualisieren": "Aktualisieren", "d.installiert_gerade": "Wird installiert …",
    "d.entfernen_titel": "„{name}“ entfernen?",
    "d.entfernen_text": "Die App und alle ihre Daten auf diesem Gerät (z. B. Einstellungen und Inhalte, die sie gespeichert hat) werden gelöscht.",
    "d.ja_entfernen": "Entfernen", "d.entfernt_gerade": "Wird entfernt …",
    "d.zurueck_titel": "„{name}“ auf Version {v} zurücksetzen?",
    "d.zurueck_text": "Version {jetzt} bleibt als vorherige erhalten – du kannst wieder wechseln. Eine offene Kachel der App startet neu.",
    "d.ja_zurueck": "Zurücksetzen",
    "store.abbrechen": "Abbrechen",
    "m.installiert": "„{name}“ {v} installiert", "m.aktualisiert": "„{name}“ ist jetzt Version {v}",
    "m.entfernt": "„{name}“ entfernt", "m.zurueck": "„{name}“ ist jetzt Version {v}",
    "meine.leer": "Noch keine Apps installiert.", "meine.fehler": "Liste der Apps: {text}",
    "meine.version": "Version {v}", "meine.vorher": "vorher {v}", "meine.zurueck": "Zurück auf {v}",
    "meine.entfernen": "Entfernen", "meine.oeffnen": "Öffnen",
    "einheit.kb": "{n} KB", "einheit.mb": "{n} MB", "einheit.byte": "{n} Byte",
    "zeit.sek": "{n} s", "zeit.min": "{m}:{s} min",
  }, {
    "store.titel": "App Store", "store.ansicht": "View", "store.entdecken": "Discover",
    "store.installiert": "Installed", "store.suchen": "Search apps",
    "store.direkt": "Enter a repo address", "store.repo_platz": "owner/repo or https://github.com/owner/repo",
    "store.ansehen": "Show",
    "store.direkt_text": "Repos without the topic “onehumanity-app” count as an unknown source.",
    "store.sucht": "Searching …", "store.laedt": "Loading …",
    "store.alle": "{n} apps in the store", "store.alle_1": "1 app in the store",
    "store.gefunden": "{n} results for “{q}”", "store.gefunden_1": "1 result for “{q}”",
    "store.mehr": "showing {n} of {gesamt}",
    "store.geprueft": "Release and manifest checked: the first {n}; the others with “Check”.",
    "store.limit_pruefen": "GitHub limit: more checks possible in {zeit}.",
    "store.leer_titel": "No apps found yet",
    "store.leer_text": "Apps appear here as soon as a public GitHub repo carries the topic “onehumanity-app”. You can also enter a repo address.",
    "store.nichts_titel": "Nothing found", "store.nichts_text": "No app matches “{q}”.",
    "store.limit": "GitHub allows no further request right now. {zeit} left – then the store searches again by itself.",
    "store.limit_ende": "You can search again.",
    "store.fehler": "Not possible: {text}",
    "store.repo_direkt": "Repo {repo}", "store.sterne": "★ {n}", "store.aktualisiert": "Updated {datum}",
    "store.lizenz_keine": "No licence given",
    "store.unbekannt": "Unknown source", "store.archiviert": "Archived", "store.ohne_beschreibung": "No description",
    "store.release": "Release {tag}", "store.kein_release": "No release", "store.manifest_ok": "Valid manifest",
    "store.manifest_nein": "No valid manifest", "store.manifest_offen": "Manifest not checked",
    "store.offen": "Release and manifest not checked yet", "store.ist_installiert": "Installed · {v}",
    "store.installieren": "Install", "store.pruefen": "Check", "store.oeffnen": "Open",
    "store.aktualisieren": "Update to {v}", "store.prueft": "Checking …",
    "store.statisch": "Only static web apps (HTML, CSS, JavaScript) with a release package can be installed – no apps with their own server (Node.js, Python …).",
    "d.installieren_titel": "Install “{name}”?", "d.aktualisieren_titel": "Update “{name}” to {v}?",
    "d.installieren_text": "Exactly this release with this checksum will be installed.",
    "d.aktualisieren_text": "The current version {v} is kept – you can go back to it.",
    "d.quelle": "Source", "d.release": "Release", "d.version": "Version", "d.paket": "Package", "d.pruefsumme": "SHA-256",
    "d.domains": "Allowed domains", "d.keine_domains": "None – the app cannot load anything from the network.",
    "d.neu": "new", "d.entfaellt": "removed",
    "d.domains_geaendert": "The list of allowed domains has changed (highlighted).",
    "d.unbekannt": "Unknown source: this repo does not carry the topic “onehumanity-app”. Only install it if you trust the owner.",
    "d.archiviert": "The repo is archived: it gets no more updates.",
    "d.wasm": "The app uses WebAssembly.",
    "d.ja_installieren": "Install", "d.ja_aktualisieren": "Update", "d.installiert_gerade": "Installing …",
    "d.entfernen_titel": "Remove “{name}”?",
    "d.entfernen_text": "The app and all its data on this device (such as settings and content it saved) will be deleted.",
    "d.ja_entfernen": "Remove", "d.entfernt_gerade": "Removing …",
    "d.zurueck_titel": "Reset “{name}” to version {v}?",
    "d.zurueck_text": "Version {jetzt} is kept as the previous one – you can switch back. An open tile of the app restarts.",
    "d.ja_zurueck": "Reset",
    "store.abbrechen": "Cancel",
    "m.installiert": "“{name}” {v} installed", "m.aktualisiert": "“{name}” is now version {v}",
    "m.entfernt": "“{name}” removed", "m.zurueck": "“{name}” is now version {v}",
    "meine.leer": "No apps installed yet.", "meine.fehler": "List of apps: {text}",
    "meine.version": "Version {v}", "meine.vorher": "previous {v}", "meine.zurueck": "Back to {v}",
    "meine.entfernen": "Remove", "meine.oeffnen": "Open",
    "einheit.kb": "{n} KB", "einheit.mb": "{n} MB", "einheit.byte": "{n} bytes",
    "zeit.sek": "{n} s", "zeit.min": "{m}:{s} min",
  });
  window.Texte.anwenden();

  // --- Hilfen -------------------------------------------------------------------------------------------------
  function el(tag, props, kinder) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinder || []).forEach((k) => { if (k !== null && k !== undefined) e.appendChild(typeof k === "string" ? document.createTextNode(k) : k); });
    return e;
  }
  async function api(method, pfad, body) {
    const h = { "X-OneHumanity-Token": token };
    if (body !== undefined) h["Content-Type"] = "application/json";
    const r = await fetch(pfad, { method, headers: h, cache: "no-store", body: body === undefined ? undefined : JSON.stringify(body) });
    let d = null;
    try { d = await r.json(); } catch (e) { /* leer */ }
    if (!r.ok) {
      const f = (d && d.error) || {};
      const err = new Error(f.message || "HTTP " + r.status);
      err.code = f.code || "";
      err.warten = typeof f.warten === "number" ? f.warten : null;
      throw err;
    }
    return d;
  }
  const befehl = (name, args) => api("POST", "/api/befehle/" + name, args || {}).then((d) => d.ergebnis);
  const pause = (ms) => new Promise((ok) => setTimeout(ok, ms));

  let meldTimer = 0;
  function melden(t) {
    const m = $("meldung");
    m.textContent = t;
    m.classList.add("sichtbar");
    clearTimeout(meldTimer);
    meldTimer = setTimeout(() => m.classList.remove("sichtbar"), 3500);
  }
  function datum(iso) {
    const d = new Date(iso);
    return isNaN(d) ? "" : d.toLocaleDateString(window.Texte.locale(), { day: "numeric", month: "short", year: "numeric" });
  }
  function groesse(n) {
    if (n >= 1024 * 1024) return T("einheit.mb", { n: (n / 1048576).toLocaleString(window.Texte.locale(), { maximumFractionDigits: 1 }) });
    if (n >= 1024) return T("einheit.kb", { n: Math.ceil(n / 1024) });
    return T("einheit.byte", { n: n });
  }
  function dauer(sek) {
    sek = Math.max(0, Math.ceil(sek));
    if (sek < 60) return T("zeit.sek", { n: sek });
    return T("zeit.min", { m: Math.floor(sek / 60), s: String(sek % 60).padStart(2, "0") });
  }
  // Symbol ohne fremde Bilder: Anfangsbuchstabe auf einer Farbe aus dem Repo-Namen (gleich bei jedem Öffnen)
  const FARBEN = ["#5e5ce6", "#0a84ff", "#30a46c", "#bf5af2", "#ff9f0a", "#ff6482", "#64d2ff", "#8e8e93"];
  function buchstabe(text, schluessel) {
    let h = 0;
    for (const c of schluessel) h = (h * 31 + c.codePointAt(0)) >>> 0;
    const erstes = Array.from(text.trim())[0];
    const s = el("span", { className: "sym" }, [erstes ? erstes.toUpperCase() : "?"]);
    s.style.background = FARBEN[h % FARBEN.length];          // CSSOM, kein style-Attribut (CSP)
    return s;
  }
  // Symbole installierter Apps aus dem Paket (über die API mit Token, als blob:-Bild; geprüft beim Installieren)
  const symbole = {};
  async function symbolLaden(sym, name, version) {
    let s = symbole[name];
    if (!s || s.version !== version) {
      try {
        const r = await fetch("/api/apps/" + encodeURIComponent(name) + "/symbol", { headers: { "X-OneHumanity-Token": token }, cache: "no-store" });
        if (!r.ok) return;
        const url = URL.createObjectURL(await r.blob());
        if (symbole[name]) URL.revokeObjectURL(symbole[name].url);
        s = symbole[name] = { version: version, url: url };
      } catch (e) { return; }
    }
    sym.replaceChildren(el("img", { alt: "", src: s.url }));   // auch wenn das Element noch nicht eingehängt ist
  }

  // --- Installierte Apps --------------------------------------------------------------------------------------
  let meine = [];                   // GET /api/apps: [{name, titel, repo, version, tag, vorher, domains}]
  async function meineLaden() {
    try {
      const r = await api("GET", "/api/apps");
      meine = r.apps || [];
      $("status-meine").textContent = r.fehler ? T("meine.fehler", { text: r.fehler }) : "";
    } catch (e) {
      $("status-meine").textContent = T("meine.fehler", { text: e.message });
    }
    $("anzahl").textContent = meine.length ? String(meine.length) : "";
    meineZeichnen();
    return meine;
  }
  const meineApp = (repo) => meine.find((a) => a.repo.toLowerCase() === repo.toLowerCase()) || null;

  function meineZeichnen() {
    const ul = $("meine");
    // Fokus auf einem Knopf der Liste bleibt beim Neuzeichnen (gleiche App, gleicher Knopf)
    const f = document.activeElement, li0 = f && ul.contains(f) ? f.closest("li") : null;
    const fokus = li0 ? [li0.dataset.app, Array.from(li0.querySelectorAll("button")).indexOf(f)] : null;
    ul.replaceChildren();
    if (!meine.length) {
      ul.appendChild(el("li", { className: "leer-hinweis" }, [T("meine.leer")]));
      return;
    }
    meine.forEach((a) => {
      const sym = buchstabe(a.titel, a.repo);
      symbolLaden(sym, a.name, a.version);
      const knoepfe = [el("button", { type: "button", className: "klein haupt", onclick: () => oeffnen(a.name) }, [T("meine.oeffnen")])];
      if (a.vorher) knoepfe.push(el("button", { type: "button", className: "klein", onclick: (ev) => zurueckFragen(a, ev.currentTarget) }, [T("meine.zurueck", { v: a.vorher })]));
      knoepfe.push(el("button", { type: "button", className: "klein gefahr", onclick: (ev) => entfernenFragen(a, ev.currentTarget) }, [T("meine.entfernen")]));
      const info = [a.repo, T("meine.version", { v: a.version })];
      if (a.vorher) info.push(T("meine.vorher", { v: a.vorher }));
      const li = el("li", { className: "zeile" }, [sym,
        el("div", { className: "text" }, [el("div", { className: "name" }, [a.titel]), el("div", { className: "repo" }, [info.join(" · ")])]),
        el("div", { className: "knoepfe" }, knoepfe)]);
      li.dataset.app = a.name;
      ul.appendChild(li);
      if (fokus && fokus[0] === a.name) {
        const b = li.querySelectorAll("button")[fokus[1]];
        if (b) b.focus();
      }
    });
  }

  async function oeffnen(name) {
    try { await befehl("app.oeffnen", { name: name }); } catch (e) { melden(T("store.fehler", { text: e.message })); }
  }

  // --- Reiter ---------------------------------------------------------------------------------------------------
  function reiter(welcher) {
    const ent = welcher === "entdecken";
    $("r-entdecken").setAttribute("aria-checked", String(ent));
    $("r-installiert").setAttribute("aria-checked", String(!ent));
    $("entdecken").hidden = !ent;
    $("installiert").hidden = ent;
    if (!ent) meineLaden();
  }
  $("r-entdecken").addEventListener("click", () => { reiter("entdecken"); $("q").focus(); });
  $("r-installiert").addEventListener("click", () => reiter("installiert"));

  // --- Treffer --------------------------------------------------------------------------------------------------
  let treffer = [];                 // angezeigte Treffer (Objekte vom Daemon)
  function status(text, art) {
    const s = $("status");
    s.textContent = text || "";
    s.className = art || "";
  }

  function chips(t) {
    const box = el("div", { className: "pruef" });
    const chip = (art, text) => box.appendChild(el("span", { className: "chip " + art }, [text]));
    if (t.installierbar === null || t.installierbar === undefined) {
      chip("", T("store.offen"));
    } else {
      const paket = t.release && t.release.paket;
      if (!t.release) chip("nein", T("store.kein_release"));
      else chip(paket ? "ja" : "nein", T("store.release", { tag: t.release.tag || "?" }));
      if (t.manifest) chip("ja", T("store.manifest_ok"));
      else if (paket) chip("nein", T("store.manifest_nein"));
      else chip("", T("store.manifest_offen"));
    }
    if (t.installiert) chip("inst", T("store.ist_installiert", { v: t.installiert.version }));
    return box;
  }

  function karte(t) {
    const name = (t.manifest && t.manifest.name) || t.name;
    const kopf = el("div", { className: "kopfzeile" }, [el("span", { className: "name" }, [name])]);
    if (!t.bekannt) kopf.appendChild(el("span", { className: "marke" }, [T("store.unbekannt")]));
    if (t.archiviert) kopf.appendChild(el("span", { className: "marke neutral" }, [T("store.archiviert")]));
    const fakten = [T("store.sterne", { n: (t.sterne || 0).toLocaleString(window.Texte.locale()) }), t.lizenz || T("store.lizenz_keine")];
    if (t.aktualisiert) fakten.push(T("store.aktualisiert", { datum: datum(t.aktualisiert) }));
    const aktion = el("div", { className: "aktion" });
    const sym = buchstabe(name, t.repo);
    if (t.installiert) symbolLaden(sym, t.kennung, t.installiert.version);
    const inhalt = el("div", { className: "inhalt" }, [kopf, el("div", { className: "repo" }, [t.repo]),
      el("p", { className: "beschr" + (t.beschreibung ? "" : " ohne") }, [t.beschreibung || T("store.ohne_beschreibung")]),
      el("div", { className: "fakten" }, fakten.map((f) => el("span", {}, [f]))),
      chips(t)]);
    if (t.grund) inhalt.appendChild(el("p", { className: "grund" }, [t.grund]));   // warum nicht installierbar
    inhalt.appendChild(aktion);
    const li = el("li", { className: "karte" }, [sym, inhalt]);
    li.dataset.repo = t.repo;
    // Knöpfe: Installieren nur bei gültigem Release und Manifest; installiert: Öffnen (und ein neueres Release)
    if (t.installiert) {
      aktion.appendChild(el("button", { type: "button", className: "haupt", onclick: () => oeffnen(t.kennung) }, [T("store.oeffnen")]));
      if (t.installierbar && t.release && t.release.tag !== t.installiert.tag) {
        aktion.appendChild(el("button", { type: "button", onclick: (ev) => installierenFragen(t, ev.currentTarget) },
          [T("store.aktualisieren", { v: t.manifest.version })]));
      }
    } else if (t.installierbar) {
      aktion.appendChild(el("button", { type: "button", className: "haupt", onclick: (ev) => installierenFragen(t, ev.currentTarget) }, [T("store.installieren")]));
    } else if (t.installierbar === null || t.installierbar === undefined) {
      aktion.appendChild(el("button", { type: "button", onclick: () => pruefen(t.repo) }, [T("store.pruefen")]));
    }
    if (!aktion.childNodes.length) aktion.remove();
    return li;
  }
  const hauptknopf = (li) => li && li.querySelector(".aktion button");

  function trefferZeichnen() {
    const ul = $("treffer");
    ul.replaceChildren();
    treffer.forEach((t) => ul.appendChild(karte(t)));
    fussZeigen();
  }
  // Einmal unter der Liste statt auf jeder Karte: was sich überhaupt installieren lässt
  function fussZeigen() {
    $("fuss").hidden = !treffer.some((t) => t.installierbar === false && !t.installiert);
  }
  function ersetzen(t) {
    const i = treffer.findIndex((x) => x.repo.toLowerCase() === t.repo.toLowerCase());
    if (i >= 0) treffer[i] = t;
    else treffer.unshift(t);
    const neu = karte(t);
    const alt = Array.from($("treffer").children).find((li) => li.dataset.repo && li.dataset.repo.toLowerCase() === t.repo.toLowerCase());
    if (alt) alt.replaceWith(neu);
    else $("treffer").prepend(neu);
    fussZeigen();
    return neu;
  }
  function leer(titel, text) {
    $("treffer").replaceChildren(el("li", { className: "leer-hinweis" }, [el("strong", {}, [titel]), text]));
    $("fuss").hidden = true;
  }
  function keineTreffer() {
    treffer = [];
    $("treffer").replaceChildren();
    $("fuss").hidden = true;
  }

  // --- Suchen -----------------------------------------------------------------------------------------------------
  let suchNr = 0, suchTimer = 0, gesucht = null, limitTimer = 0;
  function limitZeigen(warten, nochmal) {
    clearInterval(limitTimer);
    const ende = Date.now() + warten * 1000;
    const tick = () => {
      const rest = (ende - Date.now()) / 1000;
      if (rest <= 0) {
        clearInterval(limitTimer);
        status(T("store.limit_ende"));
        if (nochmal) nochmal();
        return;
      }
      status(T("store.limit", { zeit: dauer(rest) }), "warn");
    };
    tick();
    limitTimer = setInterval(tick, 1000);
  }

  async function suchen(text) {
    clearTimeout(suchTimer);
    clearInterval(limitTimer);
    text = (text || "").trim();
    // Eine GitHub-Adresse im Suchfeld: gleich dieses Repo zeigen (wie das Feld „Repo-Adresse“)
    if (/github\.com\//i.test(text)) return repoZeigen(text);
    const nr = ++suchNr;
    gesucht = text;
    status(T("store.sucht"));
    try {
      const r = await befehl("store.suchen", text ? { text: text } : {});
      if (nr !== suchNr) return;          // inzwischen neu gesucht
      treffer = r.treffer || [];
      const teile = [];
      if (!treffer.length) {
        keineTreffer();
        status("");
        if (text) leer(T("store.nichts_titel"), T("store.nichts_text", { q: text }));
        else leer(T("store.leer_titel"), T("store.leer_text"));
        return;
      }
      if (text) teile.push(T(treffer.length === 1 ? "store.gefunden_1" : "store.gefunden", { n: treffer.length, q: text }));
      else teile.push(T(treffer.length === 1 ? "store.alle_1" : "store.alle", { n: r.gesamt || treffer.length }));
      if (r.gesamt > treffer.length) teile.push(T("store.mehr", { n: treffer.length, gesamt: r.gesamt }));
      if (treffer.length > r.geprueft) teile.push(T("store.geprueft", { n: r.geprueft }));
      if (r.limit_warten) teile.push(T("store.limit_pruefen", { zeit: dauer(r.limit_warten) }));
      status(teile.join(" · "));
      trefferZeichnen();
    } catch (e) {
      if (nr !== suchNr) return;
      keineTreffer();
      if (e.code === "rate_limited" && e.warten) limitZeigen(e.warten, () => { if (nr === suchNr) suchen(text); });
      else status(T("store.fehler", { text: e.message }), "fehler");
    }
  }

  const q = $("q");
  q.addEventListener("input", () => {
    clearTimeout(suchTimer);
    suchTimer = setTimeout(() => { if (q.value.trim() !== gesucht) suchen(q.value); }, PAUSE_MS);
  });
  q.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); suchen(q.value); }
  });

  // --- Ein Repo direkt (Feld „Repo-Adresse“, GitHub-Adresse im Suchfeld, store.oeffnen mit repo) ----------------
  async function repoZeigen(text) {
    clearTimeout(suchTimer);
    clearInterval(limitTimer);
    const nr = ++suchNr;
    gesucht = null;
    status(T("store.laedt"));
    try {
      const t = await befehl("store.details", { repo: text.trim() });
      if (nr !== suchNr) return;
      treffer = [t];
      status(T("store.repo_direkt", { repo: t.repo }));
      trefferZeichnen();
      const b = hauptknopf($("treffer").firstElementChild);
      if (b) b.focus();
    } catch (e) {
      if (nr !== suchNr) return;
      keineTreffer();
      if (e.code === "rate_limited" && e.warten) limitZeigen(e.warten, () => { if (nr === suchNr) repoZeigen(text); });
      else status(T("store.fehler", { text: e.message }), "fehler");
    }
  }
  function direktAuf(auf) {
    $("direkt").hidden = !auf;
    $("direkt-auf").setAttribute("aria-expanded", String(auf));
  }
  $("direkt-auf").addEventListener("click", () => {
    const auf = $("direkt").hidden;
    direktAuf(auf);
    if (auf) $("repo").focus();
  });
  $("repo-zeigen").addEventListener("click", () => { if ($("repo").value.trim()) repoZeigen($("repo").value); });
  $("repo").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { ev.preventDefault(); if ($("repo").value.trim()) repoZeigen($("repo").value); }
  });

  // Treffer ohne Prüfung (ab dem sechsten): Release und Manifest jetzt prüfen (store.details)
  async function pruefen(repo) {
    const li = Array.from($("treffer").children).find((x) => x.dataset.repo === repo);
    const knopf = hauptknopf(li);
    if (knopf) { knopf.disabled = true; knopf.textContent = T("store.prueft"); }
    try {
      const t = await befehl("store.details", { repo: repo });
      const b = hauptknopf(ersetzen(t));
      if (b) b.focus();
    } catch (e) {
      if (knopf) { knopf.disabled = false; knopf.textContent = T("store.pruefen"); }
      melden(T("store.fehler", { text: e.message }));
    }
  }

  // --- Dialog -------------------------------------------------------------------------------------------------------
  let dialogOffen = null;           // {aktion, zurueck: Element mit dem Fokus davor, laeuft}
  function dialog(o) {
    $("d-titel").textContent = o.titel;
    $("d-text").textContent = o.text || "";
    const dl = $("d-angaben");
    dl.replaceChildren();
    (o.angaben || []).forEach(([dt, dd]) => {
      dl.appendChild(el("dt", {}, [dt]));
      dl.appendChild(typeof dd === "string" ? el("dd", {}, [dd]) : dd);
    });
    $("d-hinweise").replaceChildren(...(o.hinweise || []));
    $("d-fehler").hidden = true;
    const ja = $("d-ja");
    ja.textContent = o.ja;
    ja.className = o.gefahr ? "bestaetigen" : "haupt";
    ja.disabled = false;
    $("d-nein").disabled = false;
    dialogOffen = { aktion: o.aktion, laeuft: o.laeuft, ja: o.ja, zurueck: o.zurueck || document.activeElement };
    $("schleier").hidden = false;
    $("d-nein").focus();                                // Standard: Abbrechen
  }
  function dialogZu() {
    if (!dialogOffen) return;
    const zurueck = dialogOffen.zurueck;
    dialogOffen = null;
    $("schleier").hidden = true;
    if (zurueck && zurueck.isConnected) zurueck.focus();
  }
  $("d-nein").addEventListener("click", () => { if (dialogOffen && !$("d-nein").disabled) dialogZu(); });
  $("d-ja").addEventListener("click", async () => {
    const d = dialogOffen;
    if (!d || $("d-ja").disabled) return;
    $("d-ja").disabled = $("d-nein").disabled = true;
    $("d-ja").textContent = d.laeuft;
    $("d-fehler").hidden = true;
    try {
      const naechster = await d.aktion();
      if (dialogOffen === d) {
        if (naechster && naechster.isConnected) d.zurueck = naechster;
        dialogZu();
      }
    } catch (e) {
      if (dialogOffen !== d) return;
      $("d-fehler").textContent = e.message;
      $("d-fehler").hidden = false;
      $("d-ja").textContent = d.ja;
      $("d-ja").disabled = $("d-nein").disabled = false;
      $("d-nein").focus();
    }
  });
  document.addEventListener("keydown", (ev) => {
    if (!dialogOffen) return;
    if (ev.key === "Escape") { ev.preventDefault(); if (!$("d-nein").disabled) dialogZu(); return; }
    if (ev.key === "Tab") {                             // Fokus bleibt im Dialog (zwei Knöpfe)
      ev.preventDefault();
      (document.activeElement === $("d-nein") ? $("d-ja") : $("d-nein")).focus();
    }
  });
  $("schleier").addEventListener("mousedown", (ev) => { if (ev.target === $("schleier") && !$("d-nein").disabled) dialogZu(); });

  function sha(text) {                                 // in Achtergruppen, damit man sie vergleichen kann
    return el("dd", { className: "mono" }, [text.match(/.{1,8}/g).join(" ")]);
  }
  function domainListe(neu, alt) {
    if (!neu.length && !(alt && alt.length)) return el("dd", {}, [T("d.keine_domains")]);
    const ul = el("ul", { className: "domains" });
    neu.forEach((d) => {
      const ist_neu = alt && !alt.includes(d);
      ul.appendChild(el("li", { className: ist_neu ? "neu" : "" }, [d, ist_neu ? " (" + T("d.neu") + ")" : ""]));
    });
    (alt || []).filter((d) => !neu.includes(d)).forEach((d) => {
      ul.appendChild(el("li", { className: "weg" }, [d + " (" + T("d.entfaellt") + ")"]));
    });
    if (!neu.length) ul.appendChild(el("li", {}, [T("d.keine_domains")]));
    return el("dd", {}, [ul]);
  }

  function installierenFragen(t, knopf) {
    const m = t.manifest, rel = t.release;
    const update = !!t.installiert;
    const vorher = update ? meineApp(t.repo) : null;
    const alteDomains = vorher ? vorher.domains : null;
    const geaendert = !!alteDomains && (alteDomains.length !== m.domains.length || m.domains.some((d) => !alteDomains.includes(d)));
    const relText = [rel.tag, rel.titel && rel.titel !== rel.tag ? "„" + rel.titel + "“" : "", rel.veroeffentlicht ? datum(rel.veroeffentlicht) : ""].filter(Boolean).join(" · ");
    const hinweise = [];
    if (!t.bekannt) hinweise.push(el("p", { className: "hinweis gefahr" }, [T("d.unbekannt")]));
    if (geaendert) hinweise.push(el("p", { className: "hinweis warn" }, [T("d.domains_geaendert")]));
    if (t.archiviert) hinweise.push(el("p", { className: "hinweis warn" }, [T("d.archiviert")]));
    if (m.wasm) hinweise.push(el("p", { className: "hinweis" }, [T("d.wasm")]));
    dialog({
      titel: update ? T("d.aktualisieren_titel", { name: m.name, v: m.version }) : T("d.installieren_titel", { name: m.name }),
      text: update ? T("d.aktualisieren_text", { v: t.installiert.version }) : T("d.installieren_text"),
      angaben: [[T("d.quelle"), "github.com/" + t.repo], [T("d.release"), relText], [T("d.version"), m.version],
        [T("d.paket"), groesse(rel.paket.groesse)], [T("d.pruefsumme"), sha(rel.paket.sha256)],
        [T("d.domains"), domainListe(m.domains, alteDomains)]],
      hinweise: hinweise,
      ja: update ? T("d.ja_aktualisieren") : T("d.ja_installieren"),
      laeuft: T("d.installiert_gerade"),
      zurueck: knopf,
      aktion: async () => {
        // Auch ein Update genau mit dem gezeigten Release und der gezeigten Prüfsumme (nicht „das neueste“)
        const erg = await befehl("app.installieren", { repo: t.repo, release: rel.tag, sha256: rel.paket.sha256 });
        melden(T(update ? "m.aktualisiert" : "m.installiert", { name: erg.titel || m.name, v: erg.version }));
        await meineLaden();
        const neu = Object.assign({}, t, { installiert: { version: erg.version, tag: rel.tag } });
        return hauptknopf(ersetzen(neu));       // Fokus danach auf „Öffnen“
      },
    });
  }

  function entfernenFragen(a, knopf) {
    dialog({
      titel: T("d.entfernen_titel", { name: a.titel }), text: T("d.entfernen_text"),
      angaben: [[T("d.quelle"), "github.com/" + a.repo], [T("d.version"), a.version]],
      ja: T("d.ja_entfernen"), gefahr: true, laeuft: T("d.entfernt_gerade"), zurueck: knopf,
      aktion: async () => {
        await befehl("app.entfernen", { name: a.name });
        melden(T("m.entfernt", { name: a.titel }));
        await meineLaden();
        const t = treffer.find((x) => x.repo.toLowerCase() === a.repo.toLowerCase());
        if (t) ersetzen(Object.assign({}, t, { installiert: null }));
        return $("meine").querySelector("button") || $("r-installiert");
      },
    });
  }

  function zurueckFragen(a, knopf) {
    dialog({
      titel: T("d.zurueck_titel", { name: a.titel, v: a.vorher }), text: T("d.zurueck_text", { jetzt: a.version }),
      angaben: [[T("d.quelle"), "github.com/" + a.repo]],
      ja: T("d.ja_zurueck"), laeuft: T("store.laedt"), zurueck: knopf,
      aktion: async () => {
        const erg = await befehl("app.zuruecksetzen", { name: a.name });
        melden(T("m.zurueck", { name: a.titel, v: erg.version }));
        await meineLaden();
        const t = treffer.find((x) => x.repo.toLowerCase() === a.repo.toLowerCase());
        const jetzt = meineApp(a.repo);
        if (t && jetzt) ersetzen(Object.assign({}, t, { installiert: { version: jetzt.version, tag: jetzt.tag } }));
        const li = $("meine").querySelector('[data-app="' + a.name + '"]');
        return li ? li.querySelector("button") : null;
      },
    });
  }

  // --- Anfrage aus store.oeffnen (zentrale Suche „Im App-Store suchen“): Long-Poll ----------------------------------
  // Antwort {nr, text, repo}; nach 25 s ohne neue Anfrage kommt dieselbe nr zurück – dann nichts tun.
  async function anfrageSchleife() {
    let seit = -1;
    for (;;) {
      let r;
      try {
        r = await api("GET", "/api/store/anfrage?seit=" + seit);
      } catch (e) {
        if (suchNr === 0) suchen("");       // Anfang auch ohne Anfrage (z. B. Daemon gerade neu gestartet)
        await pause(2000);
        continue;
      }
      if ((seit < 0 || r.nr > seit) && (r.repo || r.text)) {
        if (dialogOffen && !$("d-nein").disabled) dialogZu();   // eine laufende Installation bleibt offen
        reiter("entdecken");
        if (r.repo) {
          direktAuf(true);
          $("repo").value = r.repo;
          q.value = "";
          repoZeigen(r.repo);
        } else {
          q.value = r.text;
          q.focus();
          suchen(r.text);
        }
      } else if (suchNr === 0) {
        q.focus();
        suchen("");                         // Anfang: alle Apps mit dem Topic
      }
      seit = r.nr;
    }
  }

  meineLaden();
  anfrageSchleife();
  window.addEventListener("focus", () => { if (!$("installiert").hidden) meineLaden(); });
})();
