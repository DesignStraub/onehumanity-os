"use strict";
// App-Store (A5, A6): System-Kachel mit eigenem Token (Rolle "store"). Darf nur die installierten Apps lesen (GET /api/apps,
// Symbole), die Anfrage aus store.oeffnen abholen (Long-Poll GET /api/store/anfrage) und die Befehle aus
// server.STORE_BEFEHLE ausführen. Nur der Daemon spricht mit GitHub.
// Updates (A6): beim Öffnen und beim Reiter „Installiert“ sieht der Daemon nach (store.updates pruefen=ja, Antworten
// von GitHub 10 Minuten zwischengespeichert), dazu einmal täglich von selbst. Installiert wird erst nach der Bestätigung.
// Ändern sich die installierten Apps (auch von außen: onectl, Leiste) oder gibt es eine neue Prüfung, weckt der
// Long-Poll die Seite: Liste und Karten zeigen nie einen veralteten Stand.
// Alles von GitHub (Namen, Beschreibungen, Lizenzen, Gründe, Domains) ist nicht vertrauenswürdig: Es kommt nur als
// Text auf die Seite (createElement + Textknoten), nie als HTML. READMEs zeigt der Store nicht.
// Suche (8.12.): ohne Suchwörter die Apps für One Humanity, mit Suchwörtern ganz GitHub. Treffer haben eine Art: "app"
// (installieren), "web" (Webseite als Kachel öffnen: store.web_oeffnen; die Adresse kennt nur der Daemon) oder
// "projekt" (nur „Auf GitHub“).
// Öffnen (9.12., PLAN.md 3n): wie ein Link im selben Tab, im Feld des Stores (feld=store); Zurück (Alt+←, ← in der
// Leiste) holt den Store mit derselben Suche wieder. Mit Shift daneben, der Store bleibt.
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/store");
  const $ = (id) => document.getElementById(id);
  const T = (k, w) => window.Texte.t(k, w);
  // Suche erst nach dieser Pause beim Tippen (oder sofort mit Enter): GitHub erlaubt ohne Anmeldung 10 Suchen je Minute
  const PAUSE_MS = 800;

  window.Texte.dazu({
    "store.titel": "App-Store", "store.ansicht": "Ansicht", "store.entdecken": "Entdecken",
    "store.installiert": "Installiert", "store.suchen": "Auf GitHub suchen",
    "store.direkt": "GitHub-Adresse direkt eingeben", "store.repo_platz": "besitzer/repo oder https://github.com/besitzer/repo",
    "store.ansehen": "Ansehen",
    "store.direkt_text": "Apps, die auf GitHub nicht als App für One Humanity gekennzeichnet sind, gelten als unbekannte Quelle.",
    "store.sucht": "Suche läuft …", "store.laedt": "Wird geladen …",
    "store.alle": "{n} Apps für One Humanity", "store.alle_1": "1 App für One Humanity",
    "store.hinweis_start": "Oben suchst du in ganz GitHub.",
    "store.gefunden": "{n} Treffer für „{q}“", "store.gefunden_1": "1 Treffer für „{q}“",
    "store.mehr": "{n} von {gesamt} gezeigt",
    "store.geprueft": "Geprüft sind die ersten {n} Apps, die übrigen mit „Prüfen“.",
    "store.limit_pruefen": "GitHub-Limit: weitere Prüfungen in {zeit} möglich.",
    "store.mitgeliefert": "Mitgeliefert", "store.auf_github": "Auf GitHub",
    "store.offline": "Läuft auf dem Gerät, ohne Netz", "store.web_app": "Web-App · {host}",
    "store.leer_titel": "Noch keine Apps für One Humanity auf GitHub",
    "store.leer_text": "Installieren lassen sich Apps, die auf GitHub als App für One Humanity gekennzeichnet sind (Thema „onehumanity-app“). Oben suchst du in ganz GitHub: Die Webseite eines Projekts öffnest du gleich als Fenster.",
    "store.nichts_titel": "Nichts gefunden", "store.nichts_text": "Nichts auf GitHub passt zu „{q}“.",
    "store.limit": "GitHub lässt gerade keine weitere Anfrage zu. Noch {zeit} – danach sucht der Store von selbst weiter.",
    "store.limit_ende": "Du kannst wieder suchen.",
    "store.fehler": "Nicht möglich: {text}",
    "store.repo_direkt": "Auf GitHub: {repo}", "store.sterne": "★ {n} auf GitHub", "store.aktualisiert": "Aktualisiert {datum}",
    "store.lizenz": "Lizenz: {l}", "store.lizenz_keine": "Ohne Lizenzangabe",
    "store.unbekannt": "Unbekannte Quelle", "store.archiviert": "Archiviert", "store.ohne_beschreibung": "Ohne Beschreibung",
    "store.art_app": "App für One Humanity", "store.webseite": "Webseite: {host}",
    "store.web_abgelehnt": "Die Webseite dieses Projekts lässt sich hier nicht öffnen: Die Adresse ist unsicher oder ungewöhnlich.",
    "store.nur_github": "Keine Webseite zum Öffnen, nur das Projekt auf GitHub",
    "store.web_oeffnen": "Öffnen", "store.github": "Auf GitHub",
    "store.release": "Version {tag}", "store.kein_release": "Noch keine Version",
    "store.manifest_nein": "Nicht installierbar", "store.manifest_offen": "Noch nicht geprüft",
    "store.offen": "Noch nicht geprüft", "store.ist_installiert": "Installiert · {v}",
    "store.installieren": "Installieren", "store.pruefen": "Prüfen", "store.oeffnen": "Öffnen",
    "store.aktualisieren": "Auf {v} aktualisieren", "store.prueft": "Wird geprüft …",
    "store.statisch": "Installieren lassen sich nur statische Web-Apps (HTML, CSS, JavaScript) mit einem Release-Paket – keine Apps mit eigenem Server (Node.js, Python …).",
    "d.installieren_titel": "„{name}“ installieren?", "d.aktualisieren_titel": "„{name}“ auf {v} aktualisieren?",
    "d.installieren_text": "Installiert wird genau diese Version mit dieser Prüfsumme.",
    "d.aktualisieren_text": "Die bisherige Version {v} bleibt erhalten – du kannst zu ihr zurück.",
    "d.quelle": "Quelle", "d.version": "Version", "d.release_tag": "Release {tag}", "d.titel": "„{t}“",
    "d.paket": "Größe", "d.pruefsumme": "Prüfsumme",
    "d.domains": "Darf Daten laden von", "d.keine_domains": "Nirgends – die App lädt nichts aus dem Netz.",
    "d.neu": "neu", "d.entfaellt": "entfällt",
    "d.domains_geaendert": "Woher die App Daten laden darf, hat sich geändert (siehe „neu“ und „entfällt“).",
    "d.domains_neu": "Die App will Daten von weiteren Adressen laden (siehe „neu“).",
    "d.domains_weg": "Von manchen Adressen lädt die App keine Daten mehr (siehe „entfällt“).",
    "d.unbekannt": "Unbekannte Quelle: Diese App ist auf GitHub nicht als App für One Humanity gekennzeichnet. Installiere sie nur, wenn du dem Besitzer vertraust.",
    "d.archiviert": "Das Projekt ist archiviert: Die App bekommt keine Updates mehr.",
    "d.wasm": "Die App nutzt WebAssembly.",
    "d.oeffnet": "Die App kann {typen} öffnen. Eine Datei bekommt sie nur, wenn du sie dafür in Einstellungen → Dateien wählst.",
    "d.typ.bild": "Bilder", "d.typ.pdf": "PDFs", "d.typ.text": "Text", "d.typ.audio": "Audio", "d.typ.video": "Videos",
    "d.typ.dokument": "Dokumente", "d.typ.archiv": "Archive", "d.und": " und ",
    "d.ja_installieren": "Installieren", "d.ja_aktualisieren": "Aktualisieren", "d.installiert_gerade": "Wird installiert …",
    "d.entfernen_titel": "„{name}“ entfernen?",
    "d.entfernen_text": "Die App und alle ihre Daten auf diesem Gerät (z. B. Einstellungen und Inhalte, die sie gespeichert hat) werden gelöscht.",
    "d.ja_entfernen": "Entfernen", "d.entfernt_gerade": "Wird entfernt …",
    "d.zurueck_titel": "„{name}“ auf Version {v} zurücksetzen?",
    "d.zurueck_text": "Version {jetzt} bleibt als vorherige erhalten – du kannst wieder wechseln. Ein offenes Fenster der App startet neu.",
    "d.ja_zurueck": "Zurücksetzen",
    "store.abbrechen": "Abbrechen",
    "m.geaendert": "Die installierten Apps haben sich inzwischen geändert – bitte noch einmal ansehen.",
    "meine.leer": "Noch keine Apps installiert.", "meine.entdecken": "Apps entdecken",
    "meine.fehler": "Liste der Apps: {text}",
    "meine.version": "Version {v}", "meine.vorher": "vorher {v}", "meine.zurueck": "Zurück auf {v}",
    "meine.entfernen": "Entfernen", "meine.oeffnen": "Öffnen",
    "meine.update": "Update verfügbar: Version {v}",
    "meine.update_nicht": "Neues Release {tag} lässt sich nicht installieren: {grund}",
    "meine.update_nicht_kurz": "Neues Release {tag} lässt sich nicht installieren",
    "store.nicht_installierbar": "Lässt sich nicht installieren",
    "upd.hinweis_1": "Update für „{name}“: Version {v}", "upd.hinweis": "Updates für {n} Apps",
    "upd.ansehen": "Ansehen", "upd.verfuegbar": "Update verfügbar", "upd.sucht": "Sieht nach Updates …",
    "upd.geprueft": "Zuletzt nach Updates gesehen: {zeit}", "upd.limit": "Updates: GitHub-Limit – neuer Versuch in {zeit} möglich.",
    "upd.fehler": "Updates: {text}",
    "einheit.kb": "{n}\u00a0KB", "einheit.mb": "{n}\u00a0MB", "einheit.byte": "{n} Byte",
    "zeit.sek": "{n}\u00a0s", "zeit.min": "{m}:{s}\u00a0min",
  }, {
    "store.titel": "App Store", "store.ansicht": "View", "store.entdecken": "Discover",
    "store.installiert": "Installed", "store.suchen": "Search GitHub",
    "store.direkt": "Enter a GitHub address", "store.repo_platz": "owner/repo or https://github.com/owner/repo",
    "store.ansehen": "Show",
    "store.direkt_text": "Apps that aren’t marked as apps for One Humanity on GitHub count as an unknown source.",
    "store.sucht": "Searching …", "store.laedt": "Loading …",
    "store.alle": "{n} apps for One Humanity", "store.alle_1": "1 app for One Humanity",
    "store.hinweis_start": "Search all of GitHub above.",
    "store.gefunden": "{n} results for “{q}”", "store.gefunden_1": "1 result for “{q}”",
    "store.mehr": "showing {n} of {gesamt}",
    "store.geprueft": "The first {n} apps are checked; the others with “Check”.",
    "store.limit_pruefen": "GitHub limit: more checks possible in {zeit}.",
    "store.mitgeliefert": "Included", "store.auf_github": "On GitHub",
    "store.offline": "Runs on this device, no network", "store.web_app": "Web app · {host}",
    "store.leer_titel": "No apps for One Humanity on GitHub yet",
    "store.leer_text": "You can install apps that are marked as apps for One Humanity on GitHub (topic “onehumanity-app”). Search all of GitHub above: you can open a project’s website right away as a window.",
    "store.nichts_titel": "Nothing found", "store.nichts_text": "Nothing on GitHub matches “{q}”.",
    "store.limit": "GitHub allows no further request right now. {zeit} left – then the store searches again by itself.",
    "store.limit_ende": "You can search again.",
    "store.fehler": "Not possible: {text}",
    "store.repo_direkt": "On GitHub: {repo}", "store.sterne": "★ {n} on GitHub", "store.aktualisiert": "Updated {datum}",
    "store.lizenz": "Licence: {l}", "store.lizenz_keine": "No licence given",
    "store.unbekannt": "Unknown source", "store.archiviert": "Archived", "store.ohne_beschreibung": "No description",
    "store.art_app": "App for One Humanity", "store.webseite": "Website: {host}",
    "store.web_abgelehnt": "This project’s website can’t be opened here: the address is insecure or unusual.",
    "store.nur_github": "No website to open, only the project on GitHub",
    "store.web_oeffnen": "Open", "store.github": "On GitHub",
    "store.release": "Version {tag}", "store.kein_release": "No version yet",
    "store.manifest_nein": "Can’t be installed", "store.manifest_offen": "Not checked yet",
    "store.offen": "Not checked yet", "store.ist_installiert": "Installed · {v}",
    "store.installieren": "Install", "store.pruefen": "Check", "store.oeffnen": "Open",
    "store.aktualisieren": "Update to {v}", "store.prueft": "Checking …",
    "store.statisch": "Only static web apps (HTML, CSS, JavaScript) with a release package can be installed – no apps with their own server (Node.js, Python …).",
    "d.installieren_titel": "Install “{name}”?", "d.aktualisieren_titel": "Update “{name}” to {v}?",
    "d.installieren_text": "Exactly this version with this checksum will be installed.",
    "d.aktualisieren_text": "The current version {v} is kept – you can go back to it.",
    "d.quelle": "Source", "d.version": "Version", "d.release_tag": "release {tag}", "d.titel": "“{t}”",
    "d.paket": "Size", "d.pruefsumme": "Checksum",
    "d.domains": "May load data from", "d.keine_domains": "Nowhere – the app loads nothing from the network.",
    "d.neu": "new", "d.entfaellt": "removed",
    "d.domains_geaendert": "Where the app may load data from has changed (see “new” and “removed”).",
    "d.domains_neu": "The app wants to load data from more addresses (see “new”).",
    "d.domains_weg": "The app no longer loads data from some addresses (see “removed”).",
    "d.unbekannt": "Unknown source: this app isn’t marked as an app for One Humanity on GitHub. Only install it if you trust the owner.",
    "d.archiviert": "The project is archived: the app gets no more updates.",
    "d.wasm": "The app uses WebAssembly.",
    "d.oeffnet": "The app can open {typen}. It only gets a file if you choose it for that in Settings → Files.",
    "d.typ.bild": "images", "d.typ.pdf": "PDFs", "d.typ.text": "text", "d.typ.audio": "audio", "d.typ.video": "videos",
    "d.typ.dokument": "documents", "d.typ.archiv": "archives", "d.und": " and ",
    "d.ja_installieren": "Install", "d.ja_aktualisieren": "Update", "d.installiert_gerade": "Installing …",
    "d.entfernen_titel": "Remove “{name}”?",
    "d.entfernen_text": "The app and all its data on this device (such as settings and content it saved) will be deleted.",
    "d.ja_entfernen": "Remove", "d.entfernt_gerade": "Removing …",
    "d.zurueck_titel": "Reset “{name}” to version {v}?",
    "d.zurueck_text": "Version {jetzt} is kept as the previous one – you can switch back. An open window of the app restarts.",
    "d.ja_zurueck": "Reset",
    "store.abbrechen": "Cancel",
    "m.geaendert": "The installed apps have changed in the meantime – please take another look.",
    "meine.leer": "No apps installed yet.", "meine.entdecken": "Discover apps",
    "meine.fehler": "List of apps: {text}",
    "meine.version": "Version {v}", "meine.vorher": "previous {v}", "meine.zurueck": "Back to {v}",
    "meine.entfernen": "Remove", "meine.oeffnen": "Open",
    "meine.update": "Update available: version {v}",
    "meine.update_nicht": "New release {tag} cannot be installed: {grund}",
    "meine.update_nicht_kurz": "New release {tag} cannot be installed",
    "store.nicht_installierbar": "Can’t be installed",
    "upd.hinweis_1": "Update for “{name}”: version {v}", "upd.hinweis": "Updates for {n} apps",
    "upd.ansehen": "Show", "upd.verfuegbar": "Update available", "upd.sucht": "Checking for updates …",
    "upd.geprueft": "Last checked for updates: {zeit}", "upd.limit": "Updates: GitHub limit – you can try again in {zeit}.",
    "upd.fehler": "Updates: {text}",
    "einheit.kb": "{n}\u00a0KB", "einheit.mb": "{n}\u00a0MB", "einheit.byte": "{n} bytes",
    "zeit.sek": "{n}\u00a0s", "zeit.min": "{m}:{s}\u00a0min",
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
  function zeitpunkt(iso) {
    const d = new Date(iso);
    return isNaN(d) ? "" : d.toLocaleString(window.Texte.locale(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  }
  // Tag eines Releases für die Anzeige: „v1.2.0“ -> „1.2.0“ (sonst unverändert; nur Text)
  function ohneV(tag) {
    return String(tag || "").replace(/^[vV](?=\d)/, "");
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
  let meine = [], meineFehler = "";  // GET /api/apps: [{name, titel, repo, version, tag, vorher, domains}]
  async function meineLaden() {
    try {
      const r = await api("GET", "/api/apps");
      meine = r.apps || [];
      meineFehler = r.fehler ? T("meine.fehler", { text: r.fehler }) : "";
    } catch (e) {
      meineFehler = T("meine.fehler", { text: e.message });
    }
    $("anzahl").textContent = meine.length ? String(meine.length) : "";
    updatesZeigen();                                // Punkt, Hinweis, Status und Liste (zurueckGenommen hängt an meine)
    return meine;
  }
  const meineApp = (repo) => meine.find((a) => a.repo.toLowerCase() === repo.toLowerCase()) || null;
  function meineKnopf(name, aktion) {               // Knopf einer Zeile („oeffnen“, „aktualisieren“ …)
    const li = Array.from($("meine").children).find((x) => x.dataset.app === name);
    return li ? li.querySelector('[data-aktion="' + aktion + '"]') : null;
  }

  function meineZeichnen() {
    const ul = $("meine");
    // Fokus auf einem Knopf der Liste bleibt beim Neuzeichnen (gleiche App, gleicher Knopf)
    const f = document.activeElement, li0 = f && ul.contains(f) ? f.closest("li") : null;
    const fokus = li0 && f.dataset.aktion ? [li0.dataset.app, f.dataset.aktion] : null;
    ul.replaceChildren();
    if (!meine.length) {                           // mit Weg zu den Apps (bis 21.12. nur der Satz)
      const hin = el("button", { type: "button", className: "klein", onclick: () => { reiter("entdecken"); $("q").focus(); } },
        [T("meine.entdecken")]);
      ul.appendChild(el("li", { className: "leer-hinweis" }, [el("p", {}, [T("meine.leer")]), hin]));
      return;
    }
    const knopf = (aktion, klasse, text, fn) => {
      const b = el("button", { type: "button", className: klasse, onclick: fn }, [text]);
      b.dataset.aktion = aktion;
      return b;
    };
    meine.forEach((a) => {
      const sym = buchstabe(a.titel, a.repo);
      symbolLaden(sym, a.name, a.version);
      const u = updates[a.name], neu = !!(u && u.installierbar), zurueck = neu && zurueckGenommen(u);
      const knoepfe = [];
      if (neu) knoepfe.push(knopf("aktualisieren", zurueck ? "klein" : "klein haupt", T("store.aktualisieren", { v: u.manifest.version }), (ev) => updateFragen(u, ev.currentTarget)));
      knoepfe.push(knopf("oeffnen", neu && !zurueck ? "klein" : "klein haupt", T("meine.oeffnen"), (ev) => oeffnen(a.name, ev)));
      // „Zurück auf X“ entfällt, wenn X das angebotene Update ist (dasselbe Paket, nur getauscht)
      if (a.vorher && !(neu && a.vorher === u.manifest.version)) {
        knoepfe.push(knopf("zurueck", "klein", T("meine.zurueck", { v: a.vorher }), (ev) => zurueckFragen(a, ev.currentTarget)));
      }
      knoepfe.push(knopf("entfernen", "klein gefahr", T("meine.entfernen"), (ev) => entfernenFragen(a, ev.currentTarget)));
      const info = [a.repo, T("meine.version", { v: a.version })];
      if (a.vorher && !zurueck) info.push(T("meine.vorher", { v: a.vorher }));
      const text = [el("div", { className: "name" }, [a.titel]), el("div", { className: "repo" }, [info.join(" · ")])];
      if (neu && !zurueck) text.push(el("div", { className: "upd-zeile" }, [T("meine.update", { v: u.manifest.version })]));
      else if (u && !neu) text.push(grundZeile("div", "upd-zeile nein", u.grund, (g) => g ? T("meine.update_nicht", { tag: u.release.tag, grund: g })
        : T("meine.update_nicht_kurz", { tag: u.release.tag })));
      const li = el("li", { className: "zeile" }, [sym, el("div", { className: "text" }, text), el("div", { className: "knoepfe" }, knoepfe)]);
      li.dataset.app = a.name;
      ul.appendChild(li);
      if (fokus && fokus[0] === a.name) {
        const b = li.querySelector('[data-aktion="' + fokus[1] + '"]') || li.querySelector("button");
        if (b) b.focus();
      }
    });
  }

  // --- Updates (A6) ---------------------------------------------------------------------------------------------
  // store.updates: {updates: [{name, repo, titel, installiert, release, manifest, installierbar, grund}], geprueft, nr,
  // limit_warten?, fehler?} – nur, was neuer ist als die installierte Version.
  // geprueft: letzte vollständige Prüfung; pruefStatus: {limit_warten} oder {fehler} der letzten Prüfung dieser Seite
  // (bleibt bis zur nächsten); updatesNr: Nummer der Prüfung, die die Liste zeigt.
  let updates = {}, geprueft = null, pruefStatus = null, updatesNr = -1, updatesSeq = 0, pruefenLaeuft = 0;
  async function updatesLaden(pruefen) {
    // Läuft schon eine Prüfung, prüft auch diese Abfrage: Der Daemon prüft nacheinander (der Zwischenspeicher spart
    // GitHub), die Antwort kommt also nach der laufenden Prüfung. Eine reine Abfrage käme womöglich davor an und
    // gälte (als letzte gestellte) statt des Ergebnisses der Prüfung.
    pruefen = pruefen || pruefenLaeuft > 0;
    const seq = ++updatesSeq;
    if (pruefen) { pruefenLaeuft++; statusMeine(); }
    try {
      const r = await befehl("store.updates", pruefen ? { pruefen: "ja" } : {});
      if (seq === updatesSeq) {                       // nur die zuletzt gestellte Abfrage gilt
        updates = {};
        (r.updates || []).forEach((u) => { updates[u.name] = u; });
        updatesNr = r.nr;
        geprueft = r.geprueft;
        if (pruefen) pruefStatus = r.limit_warten ? { limit_warten: r.limit_warten } : r.fehler ? { fehler: r.fehler } : null;
      }
    } catch (e) {
      if (seq === updatesSeq) pruefStatus = { fehler: e.message };
    } finally {
      if (pruefen) pruefenLaeuft--;
    }
    updatesZeigen();
  }
  // Ein Update auf die Version, von der man gerade zurückgegangen ist (sie liegt als „vorher“ bereit), ist keine
  // Neuigkeit (Befund 21.12.: nach „Zurück auf 1.0.0“ standen „vorher 1.1.0“ und „Update verfügbar: Version 1.1.0“
  // zugleich da, mit Punkt am Reiter): kein Punkt, kein Hinweis, keine Zeile; „Öffnen“ bleibt der Hauptknopf.
  function zurueckGenommen(u) {
    const a = meine.find((x) => x.name === u.name);
    return !!(a && a.vorher && u.manifest && a.vorher === u.manifest.version);
  }
  function updatesZeigen() {
    const neu = Object.values(updates).filter((u) => u.installierbar && !zurueckGenommen(u));
    $("upd-punkt").hidden = !neu.length;
    if (neu.length === 1) $("upd-text").textContent = T("upd.hinweis_1", { name: neu[0].titel, v: neu[0].manifest.version });
    else if (neu.length) $("upd-text").textContent = T("upd.hinweis", { n: neu.length });
    // Verschwindet der Hinweis mit dem Fokus darauf (Update von außen installiert): Fokus ins Suchfeld
    if (!neu.length && $("upd-hinweis").contains(document.activeElement)) $("q").focus();
    $("upd-hinweis").hidden = !neu.length;
    statusMeine();
    meineZeichnen();
  }
  function statusMeine() {
    const teile = meineFehler ? [meineFehler] : [];
    if (pruefenLaeuft > 0) teile.push(T("upd.sucht"));
    else if (pruefStatus && pruefStatus.fehler) teile.push(T("upd.fehler", { text: pruefStatus.fehler }));
    else if (pruefStatus && pruefStatus.limit_warten) teile.push(T("upd.limit", { zeit: dauer(pruefStatus.limit_warten) }));
    else if (geprueft && meine.length) teile.push(T("upd.geprueft", { zeit: zeitpunkt(geprueft) }));
    $("status-meine").textContent = teile.join(" · ");
  }
  $("upd-ansehen").addEventListener("click", () => {
    reiter("installiert");
    const b = $("meine").querySelector('[data-aktion="aktualisieren"]');
    if (b) b.focus();
  });
  function updateFragen(u, knopf) {
    installierenFragen({ repo: u.repo, kennung: u.name, name: u.titel, manifest: u.manifest, release: u.release,
      installiert: u.installiert, bekannt: null, archiviert: false }, knopf, () => meineKnopf(u.name, "oeffnen"));
  }

  // Im Feld des Stores (er geht, Zurück holt ihn wieder); mit Shift daneben
  const feld = (ev) => (ev && ev.shiftKey ? "daneben" : "store");
  async function oeffnen(name, ev) {
    try { await befehl("app.oeffnen", { name: name, feld: feld(ev) }); } catch (e) { melden(T("store.fehler", { text: e.message })); }
  }

  // --- Reiter ---------------------------------------------------------------------------------------------------
  function reiter(welcher) {
    const ent = welcher === "entdecken";
    $("r-entdecken").setAttribute("aria-checked", String(ent));
    $("r-installiert").setAttribute("aria-checked", String(!ent));
    $("entdecken").hidden = !ent;
    $("installiert").hidden = ent;
    if (!ent) { meineLaden(); updatesLaden(true); }
  }
  $("r-entdecken").addEventListener("click", () => { reiter("entdecken"); $("q").focus(); });
  $("r-installiert").addEventListener("click", () => reiter("installiert"));

  // --- Treffer --------------------------------------------------------------------------------------------------
  let treffer = [];                 // angezeigte Treffer (Objekte vom Daemon)
  let gemischt = false;             // Treffer nicht nur Apps (ganz GitHub): dann die Marke „App für One Humanity“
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
      // Bis 21.12. „✓ Version 1.0.0“ und „✓ Geprüft“ in Grün: Neben „Unbekannte Quelle“ las sich das wie eine
      // Sicherheitsprüfung. Gemeint war nur „lässt sich installieren“, und das sagt der Knopf „Installieren“.
      if (!t.release) chip("nein", T("store.kein_release"));
      else chip(paket ? "info" : "nein", T("store.release", { tag: ohneV(t.release.tag) || "?" }));
      if (!t.manifest && paket) chip("nein", T("store.manifest_nein"));
      else if (!t.manifest) chip("", T("store.manifest_offen"));
    }
    if (t.installiert) chip("inst", T("store.ist_installiert", { v: t.installiert.version }));
    return box;
  }

  // Wohin „Öffnen“ führt, kurz: Host und Pfad (nur als Text)
  function wohin(url) {
    try {
      const u = new URL(url);
      const pfad = u.pathname.replace(/\/$/, "");
      const s = u.host + pfad;
      return s.length > 60 ? s.slice(0, 59) + "…" : s;
    } catch (e) { return ""; }
  }
  async function webOeffnen(repo, ziel, ev) {
    try { await befehl("store.web_oeffnen", { repo: repo, ziel: ziel, feld: feld(ev) }); } catch (e) { melden(T("store.fehler", { text: e.message })); }
  }

  // Warum nicht installierbar: Den Grund schreibt der Daemon auf Deutsch (store.py, apppaket.py). Auf Englisch steht
  // nur der Satz ohne ihn da, der Grund im Tooltip (21.12., PLAN.md 3zh). text(g) bekommt den Grund oder "".
  function grundZeile(tag, klasse, grund, text) {
    const en = window.Texte.sprache() === "en";
    const z = el(tag, { className: klasse }, [text(en ? "" : grund)]);
    if (en && grund) z.title = grund;
    return z;
  }

  function karte(t) {
    // App: installieren (oder installiert); Webseite: als Kachel öffnen; sonst nur die Seite auf GitHub
    const app = t.art === "app" || !!t.installiert;
    // Direkt eingegeben (store.details): auch ein Repo ohne Topic ist geprüft – dann zeigt die Karte, was fehlt
    const geprueft = t.installierbar === true || t.installierbar === false;
    const name = (t.manifest && t.manifest.name) || t.name;
    const kopf = el("div", { className: "kopfzeile" }, [el("span", { className: "name" }, [name])]);
    // „App für One Humanity“ nur, wo auch anderes in der Liste steht (sonst stünde es auf jeder Karte)
    if (app && !t.bekannt) kopf.appendChild(el("span", { className: "marke" }, [T("store.unbekannt")]));
    else if (app && gemischt) kopf.appendChild(el("span", { className: "marke app" }, [T("store.art_app")]));
    if (t.archiviert) kopf.appendChild(el("span", { className: "marke neutral" }, [T("store.archiviert")]));
    const fakten = [T("store.sterne", { n: (t.sterne || 0).toLocaleString(window.Texte.locale()) }),
      t.lizenz ? T("store.lizenz", { l: t.lizenz }) : T("store.lizenz_keine")];
    if (t.aktualisiert) fakten.push(T("store.aktualisiert", { datum: datum(t.aktualisiert) }));
    const aktion = el("div", { className: "aktion" });
    const sym = buchstabe(name, t.repo);
    if (t.installiert) symbolLaden(sym, t.kennung, t.installiert.version);
    const inhalt = el("div", { className: "inhalt" }, [kopf, el("div", { className: "repo" }, [t.repo]),
      el("p", { className: "beschr" + (t.beschreibung ? "" : " ohne") }, [t.beschreibung || T("store.ohne_beschreibung")]),
      el("div", { className: "fakten" }, fakten.map((f) => el("span", {}, [f])))]);
    if (app || geprueft) inhalt.appendChild(chips(t));
    if (!app && t.webseite) inhalt.appendChild(el("div", { className: "web" }, [T("store.webseite", { host: wohin(t.webseite) })]));
    // Ohne „Öffnen“ (Befund B10, 21.12.): warum – die Adresse im Repo ist abgelehnt, oder es gibt keine Webseite
    else if (!app && t.webseite_abgelehnt) inhalt.appendChild(el("p", { className: "grund" }, [T("store.web_abgelehnt")]));
    else if (!app && !geprueft) inhalt.appendChild(el("p", { className: "grund" }, [T("store.nur_github")]));
    if (t.grund) inhalt.appendChild(grundZeile("p", "grund", t.grund, (g) => g || T("store.nicht_installierbar")));
    inhalt.appendChild(aktion);
    const li = el("li", { className: "karte" }, [sym, inhalt]);
    li.dataset.repo = t.repo;
    // Knöpfe: Installieren nur bei gültigem Release und Manifest; installiert: Öffnen (und ein neueres Release)
    const knopf = (name, klasse, text, fn) => {
      const b = aktion.appendChild(el("button", { type: "button", className: klasse, onclick: fn }, [text]));
      b.dataset.aktion = name;
    };
    if (t.installiert) {
      knopf("oeffnen", "haupt", T("store.oeffnen"), (ev) => oeffnen(t.kennung, ev));
      if (t.update && t.installierbar && t.release) {
        knopf("aktualisieren", "", T("store.aktualisieren", { v: t.manifest.version }), (ev) => installierenFragen(t, ev.currentTarget));
      }
    } else if (app && t.installierbar) {
      knopf("installieren", "haupt", T("store.installieren"), (ev) => installierenFragen(t, ev.currentTarget));
    } else if (app && (t.installierbar === null || t.installierbar === undefined)) {
      knopf("pruefen", "", T("store.pruefen"), () => pruefen(t.repo));
    } else if (!app && t.webseite) {
      knopf("web", "haupt", T("store.web_oeffnen"), (ev) => webOeffnen(t.repo, "webseite", ev));
    }
    knopf("github", "", T("store.github"), (ev) => webOeffnen(t.repo, "github", ev));
    return li;
  }
  const hauptknopf = (li) => li && li.querySelector(".aktion button");

  // --- Mitgeliefert (8.12.): Apps, die mit dem System kommen, über den Treffern von GitHub -----------------------
  // Der Daemon filtert nach denselben Suchwörtern (store.mitgeliefert) und fragt dafür nicht GitHub: Die Liste steht
  // gleich da, auch ohne Netz oder im GitHub-Limit. Öffnen wie in der zentralen Suche (app.oeffnen).
  let mitNr = 0;
  async function mitgeliefertZeigen(text, aus) {
    const nr = ++mitNr;
    let apps = [];
    if (!aus) {
      try { apps = (await befehl("store.mitgeliefert", text ? { text: text } : {})).apps || []; } catch (e) { apps = []; }
      if (nr !== mitNr) return;           // inzwischen neu gesucht
    }
    const ul = $("mitgeliefert"), namen = apps.map((a) => a.name).join(" ");
    if (ul.dataset.namen !== namen) {     // gleiche Apps: nicht neu zeichnen (sonst liefe die Einblendung bei jeder Suche)
      ul.replaceChildren(...apps.map(mitKarte));
      ul.dataset.namen = namen;
    }
    $("h-mit").hidden = $("h-github").hidden = !apps.length;
  }
  function mitKarte(a) {
    const sym = el("span", { className: "sym" }, [a.zeichen]);
    sym.style.background = a.farbe;                          // CSSOM, kein style-Attribut (CSP)
    const inhalt = el("div", { className: "inhalt" }, [
      el("div", { className: "kopfzeile" }, [el("span", { className: "name" }, [a.titel])]),
      el("p", { className: "beschr" }, [a.beschreibung]),
      el("div", { className: "fakten" }, [el("span", {}, [a.offline ? T("store.offline") : T("store.web_app", { host: a.host })])])]);
    if (a.hinweis) inhalt.appendChild(el("p", { className: "grund" }, [a.hinweis]));
    const b = el("button", { type: "button", className: "haupt", onclick: (ev) => oeffnen(a.name, ev) }, [T("store.oeffnen")]);
    b.dataset.aktion = "oeffnen";
    inhalt.appendChild(el("div", { className: "aktion" }, [b]));
    const li = el("li", { className: "karte" }, [sym, inhalt]);
    li.dataset.app = a.name;
    return li;
  }

  function trefferZeichnen() {
    const ul = $("treffer");
    gemischt = treffer.some((t) => t.art !== "app" && !t.installiert);
    ul.replaceChildren();
    treffer.forEach((t) => ul.appendChild(karte(t)));
    fussZeigen();
  }
  // Einmal unter der Liste statt auf jeder Karte: was sich überhaupt installieren lässt
  function fussZeigen() {
    $("fuss").hidden = !treffer.some((t) => t.art === "app" && t.installierbar === false && !t.installiert);
  }
  function ersetzen(t) {
    const i = treffer.findIndex((x) => x.repo.toLowerCase() === t.repo.toLowerCase());
    if (i >= 0) treffer[i] = t;
    else treffer.unshift(t);
    const neu = karte(t);
    const alt = Array.from($("treffer").children).find((li) => li.dataset.repo && li.dataset.repo.toLowerCase() === t.repo.toLowerCase());
    // Fokus auf der alten Karte (z. B. neu gezeichnet nach einer Änderung von außen): derselbe Knopf auf der neuen
    const f = document.activeElement, fokus = alt && f && alt.contains(f) ? (f.dataset.aktion || "") : null;
    if (alt) alt.replaceWith(neu);
    else $("treffer").prepend(neu);
    if (fokus !== null) {
      const b = (fokus && neu.querySelector('[data-aktion="' + fokus + '"]')) || neu.querySelector("button");
      if (b) b.focus();
    }
    fussZeigen();
    return neu;
  }
  // Karte nach einer Änderung in dieser Kachel (installiert, aktualisiert, zurück, entfernt): Stand aus meine und
  // updates, ohne GitHub zu fragen. Nicht angezeigt: nichts zu tun.
  function karteNeu(repo) {
    const t = treffer.find((x) => x.repo.toLowerCase() === repo.toLowerCase());
    if (!t) return null;
    const a = meineApp(repo), u = a ? updates[a.name] : null;
    return ersetzen(Object.assign({}, t, {
      installiert: a ? { version: a.version, tag: a.tag } : null,
      update: !!(u && u.installierbar && t.release && u.release.tag === t.release.tag),
    }));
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
    mitgeliefertZeigen(text);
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
      if (r.gesamt > treffer.length) teile.push(T("store.mehr", { n: treffer.length.toLocaleString(window.Texte.locale()), gesamt: r.gesamt.toLocaleString(window.Texte.locale()) }));
      if (treffer.filter((t) => t.art === "app").length > r.geprueft) teile.push(T("store.geprueft", { n: r.geprueft }));
      if (!text) teile.push(T("store.hinweis_start"));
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
    mitgeliefertZeigen(null, true);       // ein einzelnes Repo: ohne die mitgelieferten Apps darüber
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
    const zurueck = wiederfinden(dialogOffen.zurueck);
    dialogOffen = null;
    $("schleier").hidden = true;
    if (zurueck) zurueck.focus();
  }
  // Ein Knopf, der inzwischen neu gezeichnet wurde (Liste nach einer Prüfung, Karte nach einer Änderung): derselbe
  // Knopf (data-aktion) in derselben Zeile (App) oder Karte (Repo); sonst deren erster Knopf.
  function wiederfinden(e) {
    if (!e || e.isConnected) return e || null;
    const li = e.closest("li"), aktion = e.dataset.aktion;
    let neu = null;
    if (li && li.dataset.app) neu = Array.from($("meine").children).find((x) => x.dataset.app === li.dataset.app);
    else if (li && li.dataset.repo) neu = Array.from($("treffer").children).find((x) => x.dataset.repo === li.dataset.repo);
    if (!neu) return null;
    return (aktion && neu.querySelector('[data-aktion="' + aktion + '"]')) || neu.querySelector("button");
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
        if (naechster) d.zurueck = naechster;            // inzwischen neu gezeichnet: wiederfinden sucht es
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

  // danach (optional): nach dem Installieren, gibt das Element für den Fokus zurück (sonst „Öffnen“ auf der Karte)
  function installierenFragen(t, knopf, danach) {
    const m = t.manifest, rel = t.release;
    const update = !!t.installiert;
    const vorher = update ? meineApp(t.repo) : null;
    const alteDomains = vorher ? vorher.domains : null;
    // Was sich an den Domains ändert (bis 21.12. ein Satz mit „neu“ und „entfällt“, auch wenn nichts entfiel)
    const dazu = alteDomains ? m.domains.filter((d) => !alteDomains.includes(d)) : [];
    const weg = alteDomains ? alteDomains.filter((d) => !m.domains.includes(d)) : [];
    // Eine Zeile „Version“ (bis 21.12. standen „Release v1.0.0“ und „Version 1.0.0“ untereinander): die Version des
    // Pakets, das Release nur, wenn es anders heißt, dazu sein Titel und Datum. Installiert wird genau dieses Release
    // mit dieser Prüfsumme (beides geht an app.installieren).
    const tagGleich = ohneV(rel.tag) === m.version;
    const versionText = [m.version, tagGleich ? "" : T("d.release_tag", { tag: rel.tag }),
      rel.titel && rel.titel !== rel.tag && rel.titel !== m.version ? T("d.titel", { t: rel.titel }) : "",
      rel.veroeffentlicht ? datum(rel.veroeffentlicht) : ""].filter(Boolean).join(" · ");
    const hinweise = [];
    // Unbekannte Quelle: beim ersten Installieren (ein Update kommt aus demselben, schon bestätigten Repo)
    if (!update && !t.bekannt) hinweise.push(el("p", { className: "hinweis gefahr" }, [T("d.unbekannt")]));
    if (dazu.length && weg.length) hinweise.push(el("p", { className: "hinweis warn" }, [T("d.domains_geaendert")]));
    else if (dazu.length) hinweise.push(el("p", { className: "hinweis warn" }, [T("d.domains_neu")]));
    else if (weg.length) hinweise.push(el("p", { className: "hinweis" }, [T("d.domains_weg")]));
    if (t.archiviert) hinweise.push(el("p", { className: "hinweis warn" }, [T("d.archiviert")]));
    if (m.wasm) hinweise.push(el("p", { className: "hinweis" }, [T("d.wasm")]));
    // Standard-Öffner: welche Typen von Dateien sie öffnen kann (nur bekannte Typen, vom Daemon geprüft)
    if (m.oeffnet && m.oeffnet.length) {
      const typen = m.oeffnet.map((x) => T("d.typ." + x));
      const liste = typen.length > 1 ? typen.slice(0, -1).join(", ") + T("d.und") + typen[typen.length - 1] : typen[0];
      hinweise.push(el("p", { className: "hinweis" }, [T("d.oeffnet", { typen: liste })]));
    }
    dialog({
      titel: update ? T("d.aktualisieren_titel", { name: m.name, v: m.version }) : T("d.installieren_titel", { name: m.name }),
      text: update ? T("d.aktualisieren_text", { v: t.installiert.version }) : T("d.installieren_text"),
      angaben: [[T("d.quelle"), "github.com/" + t.repo], [T("d.version"), versionText],
        [T("d.paket"), groesse(rel.paket.groesse)], [T("d.domains"), domainListe(m.domains, alteDomains)],
        [T("d.pruefsumme"), sha(rel.paket.sha256)]],
      hinweise: hinweise,
      ja: update ? T("d.ja_aktualisieren") : T("d.ja_installieren"),
      laeuft: T("d.installiert_gerade"),
      zurueck: knopf,
      aktion: async () => {
        // Auch ein Update genau mit dem gezeigten Release und der gezeigten Prüfsumme (nicht „das neueste“)
        // Keine Erfolgsmeldung (seit 3zh): Die Karte zeigt „Installiert · Version“, der Fokus liegt auf „Öffnen“
        const erg = await befehl("app.installieren", { repo: t.repo, release: rel.tag, sha256: rel.paket.sha256 });
        await meineLaden();
        await updatesLaden(false);
        const karte = karteNeu(t.repo);
        return danach ? danach(erg) : hauptknopf(karte);        // Fokus danach auf „Öffnen“
      },
    });
  }

  function entfernenFragen(a, knopf) {
    dialog({
      titel: T("d.entfernen_titel", { name: a.titel }), text: T("d.entfernen_text"),
      angaben: [[T("d.quelle"), "github.com/" + a.repo], [T("d.version"), a.version]],
      ja: T("d.ja_entfernen"), gefahr: true, laeuft: T("d.entfernt_gerade"), zurueck: knopf,
      aktion: async () => {
        await befehl("app.entfernen", { name: a.name });              // keine Erfolgsmeldung: die Zeile geht weg
        await meineLaden();
        await updatesLaden(false);
        karteNeu(a.repo);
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
        // Nur auf die angezeigte Version (sonst 409 stale: inzwischen von außen geändert)
        await befehl("app.zuruecksetzen", { name: a.name, version: a.vorher });   // die Zeile zeigt die Version
        await meineLaden();
        await updatesLaden(false);
        karteNeu(a.repo);
        return meineKnopf(a.name, "oeffnen");
      },
    });
  }

  // Store nach vorn geholt oder Apps von außen geändert: Liste, Updates und Karten neu (pruefen: auch bei GitHub
  // nachsehen, zwischengespeichert)
  async function allesNeu(pruefen) {
    await meineLaden();
    await updatesLaden(pruefen);
    treffer.slice().forEach((t) => karteNeu(t.repo));
  }

  // --- Long-Poll: Anfrage aus store.oeffnen (zentrale Suche, Leiste), Änderungen an Apps und Updates -----------------
  // Antwort {nr, text, repo, apps, updates}. Die Seite schickt mit, welchen Stand sie kennt (apps: installierte Apps,
  // updates: Nummer der letzten Prüfung); der Daemon antwortet, sobald es eine neue Anfrage gibt oder sich etwas
  // geändert hat, sonst nach 25 s mit demselben Stand – dann nichts tun.
  async function anfrageSchleife() {
    let seit = -1, apps = null, upd = null;
    for (;;) {
      let r;
      try {
        r = await api("GET", "/api/store/anfrage?seit=" + seit + (apps === null ? "" : "&apps=" + apps) +
          (upd === null ? "" : "&updates=" + upd));
      } catch (e) {
        if (suchNr === 0) suchen("");       // Anfang auch ohne Anfrage (z. B. Daemon gerade neu gestartet)
        window.Bereit.melden();
        await pause(2000);
        continue;
      }
      const neu = seit >= 0 && r.nr > seit;            // store.oeffnen bei offener Kachel: nach vorn geholt
      const geaendert = apps !== null && r.apps !== apps;
      // Ein offener Dialog zeigt dann womöglich Veraltetes (eine laufende Aktion bleibt offen: ihre eigene Änderung)
      if (geaendert && dialogOffen && !$("d-nein").disabled) { dialogZu(); melden(T("m.geaendert")); }
      if (neu || geaendert) allesNeu(neu);
      // Der Daemon hat inzwischen nach Updates gesehen (z. B. die tägliche Prüfung): Liste neu holen (ohne GitHub).
      // Eine eigene Prüfung, die noch läuft, bringt die Liste ohnehin mit.
      else if (upd !== null && r.updates !== upd && r.updates !== updatesNr && pruefenLaeuft === 0) updatesLaden(false);
      apps = typeof r.apps === "number" ? r.apps : null;
      upd = typeof r.updates === "number" ? r.updates : null;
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
      // Reiter und Suchfeld stehen: Fenster darf sichtbar werden (Vorschlag 10); auf GitHub wartet es nicht
      window.Bereit.melden();
    }
  }

  meineLaden().then(() => updatesLaden(true));       // beim Öffnen nach Updates sehen
  anfrageSchleife();
  // Kachel bekommt die Tastatur (seit cog-Patch 0007 kommt das Ereignis wirklich): die bekannte Liste neu holen, ohne
  // GitHub zu fragen – sonst kostete jeder Wechsel zwischen den Kacheln eine Abfrage je App (Limit 60 je Stunde).
  // Nachgesehen wird beim Öffnen, beim Reiter „Installiert“ und mit „Jetzt prüfen“.
  window.addEventListener("focus", () => { if (!$("installiert").hidden) { meineLaden(); updatesLaden(false); } });
})();
