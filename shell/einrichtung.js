"use strict";
// Einrichtung beim ersten Start (eigene Seite des Daemons, eigenes Token, Rolle "einrichtung").
// Welche Schritte es gibt, sagt GET /api/einrichtung: sprache, [wlan], zeit, passwort, darstellung, fertig.
// Die Seite spricht nur mit GET /api/einrichtung, GET /api/einstellungen/wlan, GET /api/einstellungen/zeitzonen und
// POST /api/befehle/<name> (nur die Befehle der Einrichtung). Nach einrichtung.abschliessen nimmt der Daemon den
// Vorhang weg und beendet die Seite. Kein innerHTML, keine fremden Quellen, keine Nutzernamen.
// Tastatur: Enter = Weiter (außer in Feldern und Listen), Pfeiltasten wählen in einer Gruppe, Tab wie üblich.
(function () {
  const frag = new URLSearchParams(location.hash.slice(1));
  const TOKEN = frag.get("token") || "";
  history.replaceState(null, "", "/einrichtung");       // Token nicht in der Adresse stehen lassen
  const $ = (id) => document.getElementById(id);
  const T = (k, w) => Texte.t(k, w);

  Texte.dazu({
    "e.willkommen": "Willkommen", "e.sprache_text": "Wähle die Sprache für dein Gerät.", "e.sprache": "Sprache",
    "e.tastatur": "Tastatur", "e.tastatur_andere": "Andere Tastatur",
    "e.tastatur_passt": "Tastatur: {name} – passt zur Sprache", "e.tastatur_eigen": "Tastatur: {name}",
    "e.wlan": "Mit dem Internet verbinden", "e.wlan_text": "Wähle ein WLAN. Das geht auch später in den Einstellungen.",
    "e.wlan_passwort": "WLAN-Passwort", "e.verbinden": "Verbinden", "e.neu_suchen": "Neu suchen",
    "e.wlan_sucht": "Suche Netze …", "e.wlan_keine": "Keine Netze gefunden.",
    "e.wlan_kein_geraet": "Kein WLAN-Gerät gefunden. Du kannst diesen Schritt überspringen.",
    "e.offen": "offen", "e.geschuetzt": "geschützt", "e.wlan_verbindet": "Verbinde mit {ssid} …",
    "e.wlan_verbunden": "Verbunden mit {ssid}", "e.wlan_ist_an": "Mit einem WLAN verbunden",
    "e.wlan_pw_laenge": "Ein WLAN-Passwort hat 8 bis 63 Zeichen.",
    "e.zeit": "Datum und Uhrzeit", "e.zeitzone": "Zeitzone", "e.aendern": "Ändern",
    "e.zone_suchen": "Stadt oder Region suchen", "e.zone_keine": "Keine Zeitzone gefunden",
    "e.zeit_holt": "Uhrzeit wird aus dem Netz geholt …", "e.zeit_ok": "Uhrzeit aus dem Netz übernommen",
    "e.zeit_nein": "Kein Zeitserver erreichbar – die Uhr läuft mit der Zeit des Geräts.",
    "e.passwort": "Gerät schützen",
    "e.passwort_text": "Ein Passwort für den Sperrbildschirm. Ohne Passwort entsperrt ein Klick.",
    "e.pw1": "Passwort", "e.pw2": "Passwort wiederholen",
    "e.pw_gesetzt": "Ein Passwort ist schon gesetzt. Ändern kannst du es in den Einstellungen.",
    "e.pw_kurz": "Mindestens {n} Zeichen", "e.pw_ungleich": "Die beiden Passwörter sind verschieden",
    "e.pw_ok": "Passwort gesetzt",
    "e.darstellung": "Darstellung",
    "e.darstellung_text": "Hintergrund und Leiste. Farben und Abstände findest du später in den Einstellungen.",
    "e.dunkel": "Dunkel", "e.hell": "Hell",
    "e.fertig": "Alles bereit", "e.fertig_text": "Ein paar Tasten für den Anfang:", "e.leertaste": "Leertaste",
    "e.k_suche": "Suchen und öffnen", "e.k_desktops": "Nächster Desktop", "e.k_raender": "Ränder der Aufteilung ziehen",
    "e.k_sperren": "Bildschirm sperren",
    "e.fertig_hinweis": "Ohne Super-Taste (z. B. in einem VM-Fenster): Strg+Alt statt Super.",
    "e.zurueck": "Zurück", "e.weiter": "Weiter", "e.ueberspringen": "Überspringen", "e.los": "Los geht’s",
    "e.verbindung": "Keine Verbindung zum System – gleich noch einmal",
  }, {
    "e.willkommen": "Welcome", "e.sprache_text": "Choose the language for your device.", "e.sprache": "Language",
    "e.tastatur": "Keyboard", "e.tastatur_andere": "Other keyboard",
    "e.tastatur_passt": "Keyboard: {name} – matches the language", "e.tastatur_eigen": "Keyboard: {name}",
    "e.wlan": "Connect to the internet", "e.wlan_text": "Choose a Wi-Fi network. You can also do this later in Settings.",
    "e.wlan_passwort": "Wi-Fi password", "e.verbinden": "Connect", "e.neu_suchen": "Search again",
    "e.wlan_sucht": "Searching for networks …", "e.wlan_keine": "No networks found.",
    "e.wlan_kein_geraet": "No Wi-Fi device found. You can skip this step.",
    "e.offen": "open", "e.geschuetzt": "secured", "e.wlan_verbindet": "Connecting to {ssid} …",
    "e.wlan_verbunden": "Connected to {ssid}", "e.wlan_ist_an": "Connected to a Wi-Fi network",
    "e.wlan_pw_laenge": "A Wi-Fi password has 8 to 63 characters.",
    "e.zeit": "Date and time", "e.zeitzone": "Time zone", "e.aendern": "Change",
    "e.zone_suchen": "Search for a city or region", "e.zone_keine": "No time zone found",
    "e.zeit_holt": "Getting the time from the network …", "e.zeit_ok": "Time set from the network",
    "e.zeit_nein": "No time server reachable – the clock uses the device time.",
    "e.passwort": "Protect your device",
    "e.passwort_text": "A password for the lock screen. Without one, a click unlocks.",
    "e.pw1": "Password", "e.pw2": "Repeat password",
    "e.pw_gesetzt": "A password is already set. You can change it in Settings.",
    "e.pw_kurz": "At least {n} characters", "e.pw_ungleich": "The two passwords are different",
    "e.pw_ok": "Password set",
    "e.darstellung": "Appearance",
    "e.darstellung_text": "Background and bar. You will find colours and spacing later in Settings.",
    "e.dunkel": "Dark", "e.hell": "Light",
    "e.fertig": "All set", "e.fertig_text": "A few keys to get started:", "e.leertaste": "Space",
    "e.k_suche": "Search and open", "e.k_desktops": "Next desktop", "e.k_raender": "Drag the edges of the layout",
    "e.k_sperren": "Lock the screen",
    "e.fertig_hinweis": "No Super key (e.g. in a VM window)? Use Ctrl+Alt instead of Super.",
    "e.zurueck": "Back", "e.weiter": "Next", "e.ueberspringen": "Skip", "e.los": "Get started",
    "e.verbindung": "No connection to the system – try again in a moment",
    // Tastaturen kommen auf Deutsch vom Daemon
    "tastatur.de": "German", "tastatur.ch": "German (Switzerland)", "tastatur.at": "German (Austria)",
    "tastatur.us": "English (US)", "tastatur.gb": "English (UK)", "tastatur.fr": "French", "tastatur.es": "Spanish",
    "tastatur.it": "Italian", "tastatur.nl": "Dutch", "tastatur.pl": "Polish", "tastatur.tr": "Turkish",
  });
  Texte.anwenden(document);

  let z = null;                  // letzte Antwort von GET /api/einrichtung
  let schritte = [];
  let nr = 0;                    // aktueller Schritt (Index in schritte)
  let beschaeftigt = false;      // Weiter läuft
  let erledigt = false;          // abgeschlossen: der Daemon beendet die Seite gleich
  let tastaturOffen = false;     // Liste der Tastaturen sichtbar
  let zoneWahl = null, zonen = null;
  let zeitGestartet = false, uhrTimer = 0;
  let wlanGesucht = false, wlanWahl = null, wlanVerbunden = null;

  // --- Verbindung zum Daemon ------------------------------------------------------------------------------
  async function api(method, pfad, body) {
    const kopf = { "X-OneHumanity-Token": TOKEN };
    if (body !== undefined) kopf["Content-Type"] = "application/json";
    let r;
    try {
      r = await fetch(pfad, { method, headers: kopf, cache: "no-store",
        body: body === undefined ? undefined : JSON.stringify(body) });
    } catch (e) {
      const f = new Error(T("e.verbindung"));
      f.status = 0;
      throw f;
    }
    let d = null;
    try { d = await r.json(); } catch (e) { d = null; }
    if (!r.ok) {
      const f = new Error((d && d.error && d.error.message) || "HTTP " + r.status);
      f.status = r.status;
      f.code = d && d.error ? d.error.code : null;
      throw f;
    }
    return d;
  }
  const befehl = (name, args) => api("POST", "/api/befehle/" + name, args || {});

  function el(tag, props, kinder) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinder || []).forEach((k) => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k));
    return e;
  }
  let meldTimer = 0;
  function melden(text) {
    const m = $("meldung");
    m.textContent = text;
    m.classList.add("sichtbar");
    clearTimeout(meldTimer);
    meldTimer = setTimeout(() => m.classList.remove("sichtbar"), 3600);
  }
  function status(id, text, art) {
    const e = $(id);
    e.textContent = text || "";
    e.classList.toggle("fehler", art === "fehler");
    e.classList.toggle("ok", art === "ok");
  }

  async function laden() {
    const neu = await api("GET", "/api/einrichtung");
    const sprachwechsel = Texte.setzen(neu.sprache || "de");
    z = neu;
    if (sprachwechsel) {
      for (const k in formate) delete formate[k];
      Texte.anwenden(document);
    }
    if (schritte.join() !== z.schritte.join()) {
      // Schritte ändern sich, wenn ein Kabel ein- oder ausgesteckt wird: beim selben Schritt bleiben
      const vorher = schritte[nr];
      schritte = z.schritte.slice();
      const i = schritte.indexOf(vorher);
      nr = i >= 0 ? i : Math.max(0, Math.min(nr, schritte.length - 1));
      if (vorher !== undefined && schritte[nr] !== vorher) {
        zeigen(nr, false);
        return;
      }
    }
    rendern();
  }

  // --- Schritte -------------------------------------------------------------------------------------------
  function zeigen(i, rueck) {
    nr = i;
    const name = schritte[nr];
    document.querySelectorAll(".schritt").forEach((s) => {
      const an = s.dataset.schritt === name;
      if (an && s.hidden) s.classList.toggle("zurueck", !!rueck);
      s.hidden = !an;
    });
    rendern();
    betreten(name);
  }

  function rendern() {
    if (!z) return;
    const name = schritte[nr];
    if (name === "sprache") renderSprache();
    else if (name === "zeit") renderZeit();
    else if (name === "passwort") renderPasswort();
    else if (name === "darstellung") waehlen($("stile"), z.darstellung || "");
    punkte();
    fuss();
  }

  function fokus(name) {
    if (name === "sprache") fokusGruppe($("sprachen"));
    else if (name === "passwort" && !z.passwort) $("pw1").focus();
    else if (name === "darstellung") fokusGruppe($("stile"));
    else $("weiter").focus();
  }
  function betreten(name) {
    fokus(name);
    if (name === "wlan" && !wlanGesucht) wlanSuchen();
    if (name === "zeit") {
      zonenLaden();
      if (!zeitGestartet) zeitAbgleichen();
    }
  }
  // Nach dem Entsperren gibt Sway dem Fenster den Fokus zurück: liegt er in der Seite nirgends, den Schritt fokussieren
  window.addEventListener("focus", () => {
    if (z && !erledigt && (!document.activeElement || document.activeElement === document.body)) fokus(schritte[nr]);
  });

  function punkte() {
    const ol = $("punkte");
    if (ol.childElementCount !== schritte.length) {
      ol.replaceChildren();
      schritte.forEach(() => ol.appendChild(el("li")));
    }
    Array.from(ol.children).forEach((li, i) => { li.className = i === nr ? "jetzt" : i < nr ? "erledigt" : ""; });
  }

  function fuss() {
    const name = schritte[nr];
    $("zurueck").classList.toggle("unsichtbar", nr === 0);
    let k = "e.weiter";
    if (name === "fertig") k = "e.los";
    else if (name === "wlan" && !wlanOk()) k = "e.ueberspringen";
    else if (name === "passwort" && z && !z.passwort && !$("pw1").value && !$("pw2").value) k = "e.ueberspringen";
    $("weiter").dataset.t = k;
    $("weiter").textContent = T(k);
  }

  // Was beim Verlassen eines Schritts passiert. true = weiter, false = bleiben (Meldung steht dann da).
  // Einstellungen (Tastatur, Zone) halten bei einem Fehler nicht auf: Sie lassen sich später ändern.
  const VERLASSEN = {
    sprache: async () => {
      // Sway hat ohne gesetzte Belegung "us": die gewählte (oder zur Sprache passende) jetzt wirklich setzen
      const eff = z.tastatur || tastaturZurSprache();
      if (z.tastatur !== eff) {
        try {
          await befehl("tastatur.setzen", { layout: eff });
          await laden();
        } catch (f) {
          melden(f.message);
        }
      }
      return true;
    },
    zeit: async () => {
      if (zoneWahl && (!z.zeit || z.zeit.zone !== zoneWahl)) {
        try {
          await befehl("zeitzone.setzen", { zone: zoneWahl });
          await laden();
        } catch (f) {
          melden(f.message);
        }
      }
      return true;
    },
    passwort: async () => {
      if (z.passwort) return true;
      const a = $("pw1").value, b = $("pw2").value;
      if (!a && !b) return true;                         // überspringen
      const min = (z.passwort_laenge || [4])[0];
      if (a.length < min) {
        status("pw-status", T("e.pw_kurz", { n: min }), "fehler");
        $("pw1").focus();
        return false;
      }
      if (a !== b) {
        status("pw-status", T("e.pw_ungleich"), "fehler");
        $("pw2").value = "";
        $("pw2").focus();
        return false;
      }
      try {
        await befehl("passwort.setzen", { neu: a });
      } catch (f) {
        status("pw-status", f.message, "fehler");
        return false;
      }
      $("pw1").value = "";
      $("pw2").value = "";
      status("pw-status", "");
      melden(T("e.pw_ok"));
      try { await laden(); } catch (f) { /* Hinweis erscheint beim nächsten Laden */ }
      return true;
    },
    fertig: async () => {
      try {
        await befehl("einrichtung.abschliessen");
        erledigt = true;                                  // der Daemon zeigt den Desktop und beendet die Seite
      } catch (f) {
        melden(f.message);
      }
      return false;
    },
  };

  async function weiter() {
    if (beschaeftigt || erledigt || !z) return;
    beschaeftigt = true;
    $("weiter").disabled = true;
    $("zurueck").disabled = true;
    let ok = false;
    try {
      const f = VERLASSEN[schritte[nr]];
      ok = f ? await f() : true;
    } catch (f) {
      melden(f.message);
    }
    beschaeftigt = false;
    if (erledigt) return;
    $("weiter").disabled = false;
    $("zurueck").disabled = false;
    if (ok && nr < schritte.length - 1) zeigen(nr + 1, false);
  }
  function zurueck() {
    if (!beschaeftigt && !erledigt && nr > 0) zeigen(nr - 1, true);
  }
  $("weiter").addEventListener("click", weiter);
  $("zurueck").addEventListener("click", zurueck);

  // --- Gruppen (Sprache, Tastatur, Darstellung): Pfeiltasten wählen, nur das Gewählte liegt in der Tab-Folge ----
  function radio(wert, f) {
    const b = el("button", { type: "button" });
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", "false");
    b.dataset.wert = wert;
    b.addEventListener("click", () => f(wert));
    return b;
  }
  function waehlen(box, wert) {
    const kn = Array.from(box.querySelectorAll('[role="radio"]'));
    const an = kn.find((b) => b.dataset.wert === wert) || null;
    kn.forEach((b) => {
      b.setAttribute("aria-checked", String(b === an));
      b.tabIndex = (an ? b === an : b === kn[0]) ? 0 : -1;
    });
  }
  function fokusGruppe(box) {
    const b = box.querySelector('[role="radio"][tabindex="0"]');
    if (b) b.focus();
  }
  function pfeile(box) {
    const schritt = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
    box.addEventListener("keydown", (e) => {
      if (!(e.key in schritt) || e.altKey || e.ctrlKey || e.metaKey) return;
      const kn = Array.from(box.querySelectorAll('[role="radio"]'));
      const i = kn.indexOf(document.activeElement);
      if (i < 0) return;
      e.preventDefault();
      const n = kn[(i + schritt[e.key] + kn.length) % kn.length];
      n.focus();
      n.click();
    });
  }

  // --- Sprache und Tastatur -------------------------------------------------------------------------------
  function tastaturZurSprache(s) {
    return (z.tastatur_zur_sprache || {})[s || z.sprache] || "us";
  }
  function tastaturName(n) {
    const t = T("tastatur." + n);
    if (t !== "tastatur." + n) return t;
    const k = (z.tastaturen || []).find((x) => x.name === n);
    return k ? k.titel : n;
  }
  function renderSprache() {
    const box = $("sprachen");
    if (!box.childElementCount) {
      (z.sprachen || []).forEach((s) => {
        const b = radio(s.name, spracheWaehlen);
        b.textContent = s.titel;
        b.lang = s.name;
        box.appendChild(b);
      });
    }
    waehlen(box, z.sprache);
    const passend = tastaturZurSprache();
    const eff = z.tastatur || passend;
    if (eff !== passend) tastaturOffen = true;     // abweichende Belegung: Liste zeigen
    $("tastatur-text").textContent = T(eff === passend ? "e.tastatur_passt" : "e.tastatur_eigen",
      { name: tastaturName(eff) });
    $("tastatur-andere").hidden = tastaturOffen;
    const tb = $("tastaturen");
    tb.hidden = !tastaturOffen;
    if (!tb.childElementCount) (z.tastaturen || []).forEach((k) => tb.appendChild(radio(k.name, tastaturWaehlen)));
    tb.querySelectorAll("button").forEach((b) => { b.textContent = tastaturName(b.dataset.wert); });
    waehlen(tb, eff);
  }
  async function spracheWaehlen(s) {
    if (!z || s === z.sprache) return;
    // Folgt die Tastatur der Sprache (nicht eigens gewählt), wechselt sie mit
    const folgt = !z.tastatur || z.tastatur === tastaturZurSprache();
    waehlen($("sprachen"), s);
    try {
      await befehl("sprache.setzen", { sprache: s });
      if (folgt) await befehl("tastatur.setzen", { layout: tastaturZurSprache(s) });
    } catch (f) {
      melden(f.message);
    }
    try { await laden(); } catch (f) { melden(f.message); }
  }
  async function tastaturWaehlen(k) {
    if (!z) return;
    waehlen($("tastaturen"), k);
    try {
      await befehl("tastatur.setzen", { layout: k });
    } catch (f) {
      melden(f.message);
    }
    try { await laden(); } catch (f) { melden(f.message); }
  }
  $("tastatur-andere").addEventListener("click", () => {
    tastaturOffen = true;
    renderSprache();
    fokusGruppe($("tastaturen"));
  });
  pfeile($("sprachen"));
  pfeile($("tastaturen"));

  // --- WLAN (auf echter Hardware ungetestet; in der VM gibt es kein WLAN-Gerät) ------------------------------
  function wlanOk() {
    return !!wlanVerbunden || !!(z && z.netz && z.netz.art === "wlan" && z.netz.verbunden);
  }
  async function wlanSuchen() {
    wlanGesucht = true;
    const b = $("wlan-suchen");
    b.disabled = true;
    status("wlan-status", T("e.wlan_sucht"));
    try {
      const r = await api("GET", "/api/einstellungen/wlan");
      const netze = r.netze || [];
      const ul = $("netze");
      ul.replaceChildren();
      wlanWahl = null;
      $("wlan-form").hidden = true;
      netze.forEach((n) => {
        const balken = el("span", { className: "balken" },
          [1, 2, 3, 4].map((i) => el("i", { className: i <= n.staerke ? "an" : "" })));
        const li = el("li", { tabIndex: -1 }, [el("span", { className: "n" }, [n.ssid]),
          el("span", { className: "s" }, [T(n.sicherheit === "open" ? "e.offen" : "e.geschuetzt")]), balken]);
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", "false");
        li.addEventListener("click", () => wlanWaehlen(n, li));
        ul.appendChild(li);
      });
      if (ul.firstElementChild) ul.firstElementChild.tabIndex = 0;
      if (wlanVerbunden) status("wlan-status", T("e.wlan_verbunden", { ssid: wlanVerbunden }), "ok");
      else if (wlanOk()) status("wlan-status", T("e.wlan_ist_an"), "ok");
      else status("wlan-status", netze.length ? "" : T("e.wlan_keine"));
      if (netze.length && (document.activeElement === $("weiter") || document.activeElement === document.body)) {
        ul.firstElementChild.focus();
      }
    } catch (f) {
      status("wlan-status", f.code === "not_available" ? T("e.wlan_kein_geraet") : f.message,
        f.code === "not_available" ? "" : "fehler");
    } finally {
      b.disabled = false;
    }
  }
  function wlanWaehlen(n, li) {
    wlanWahl = n;
    $("netze").querySelectorAll("li").forEach((x) => {
      x.setAttribute("aria-selected", String(x === li));
      x.tabIndex = x === li ? 0 : -1;
    });
    const offen = n.sicherheit === "open";
    $("wlan-name").textContent = n.ssid;
    $("wlan-passwort").value = "";
    $("wlan-passwort").hidden = offen;
    $("wlan-form").hidden = false;
    status("wlan-status", "");
    (offen ? $("wlan-verbinden") : $("wlan-passwort")).focus();
  }
  $("wlan-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!wlanWahl || beschaeftigt) return;
    const ssid = wlanWahl.ssid;
    const args = { ssid: ssid };
    if (wlanWahl.sicherheit !== "open") {
      const pw = $("wlan-passwort").value;
      if (pw.length < 8 || pw.length > 63) {
        status("wlan-status", T("e.wlan_pw_laenge"), "fehler");
        $("wlan-passwort").focus();
        return;
      }
      args.passwort = pw;
    }
    $("wlan-passwort").value = "";                     // Passwort nicht im Feld stehen lassen
    $("wlan-verbinden").disabled = true;
    status("wlan-status", T("e.wlan_verbindet", { ssid: ssid }));
    try {
      await befehl("wlan.verbinden", args);
      wlanVerbunden = ssid;
      $("wlan-form").hidden = true;
      status("wlan-status", T("e.wlan_verbunden", { ssid: ssid }), "ok");
      try { await laden(); } catch (f) { /* Anzeige bleibt */ }
      fuss();
      $("weiter").focus();
    } catch (f) {
      status("wlan-status", f.message, "fehler");
    } finally {
      $("wlan-verbinden").disabled = false;
    }
  });
  $("wlan-suchen").addEventListener("click", wlanSuchen);

  // Listen (Netze, Zeitzonen): Pfeile auf/ab, Enter oder Leertaste wählt
  function listenTasten(ul, oben, escape) {
    ul.addEventListener("keydown", (e) => {
      const li = e.target.closest ? e.target.closest('li[role="option"]') : null;
      if (!li || !ul.contains(li)) return;
      const alle = Array.from(ul.querySelectorAll('li[role="option"]'));
      const i = alle.indexOf(li);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const n = alle[i + (e.key === "ArrowDown" ? 1 : -1)];
        if (n) {
          alle.forEach((x) => { x.tabIndex = x === n ? 0 : -1; });
          n.focus();
        } else if (e.key === "ArrowUp" && oben) {
          oben();
        }
      } else if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        li.click();
      } else if (e.key === "Escape" && escape) {
        e.preventDefault();
        escape();
      }
    });
  }
  listenTasten($("netze"), null, null);

  // --- Zeit und Zeitzone ----------------------------------------------------------------------------------
  // Die Webview kennt nur die Zone ihres Starts: Uhr und Datum formatiert die Seite selbst mit der gewählten Zone.
  const formate = {};
  function format(d, opt, zone) {
    const loc = Texte.locale();
    const k = JSON.stringify([loc, opt, zone || ""]);
    let f = formate[k];
    if (!f) {
      try {
        f = new Intl.DateTimeFormat(loc, Object.assign({}, opt, zone ? { timeZone: zone } : {}));
      } catch (e) {
        f = new Intl.DateTimeFormat(loc, opt);
      }
      formate[k] = f;
    }
    return f.format(d);
  }
  function uhr() {
    clearTimeout(uhrTimer);
    const jetzt = new Date();
    const zone = zoneWahl || (z && z.zeit && z.zeit.zone) || null;
    $("uhr").textContent = format(jetzt, { hour: "2-digit", minute: "2-digit" }, zone);
    $("datum").textContent = format(jetzt, { weekday: "long", day: "numeric", month: "long", year: "numeric" }, zone);
    uhrTimer = setTimeout(uhr, 60000 - (jetzt.getTime() % 60000) + 25);
  }
  // "America/Argentina/Buenos_Aires" -> Stadt "Buenos Aires", Region "America / Argentina"
  function zoneTeile(n) {
    const teile = String(n).split("/");
    return { stadt: teile[teile.length - 1].replace(/_/g, " "),
      region: teile.slice(0, -1).join(" / ").replace(/_/g, " ") };
  }
  function renderZeit() {
    if (!zoneWahl) zoneWahl = (z.zeit && (z.zeit.vorschlag || z.zeit.zone)) || "UTC";
    const t = zoneTeile(zoneWahl);
    $("zone-name").textContent = t.region ? t.stadt + " · " + t.region : t.stadt;
    uhr();
  }
  // Einmal beim ersten Betreten: Uhrzeit aus dem Netz (NTP). Fertig, sobald sich der Zeitpunkt des letzten
  // Abgleichs ändert; nach etwa 20 s ohne Abgleich ein ruhiger Hinweis – die Einrichtung geht trotzdem weiter.
  async function zeitAbgleichen() {
    zeitGestartet = true;
    const vorher = z.zeit ? z.zeit.abgleich : null;
    status("zeit-status", T("e.zeit_holt"));
    try {
      await befehl("zeit.synchronisieren");
    } catch (f) {
      status("zeit-status", T("e.zeit_nein"));
      return;
    }
    let runden = 0;
    const runde = async () => {
      try { await laden(); } catch (e) { /* nächste Runde */ }
      const a = z && z.zeit ? z.zeit.abgleich : null;
      if (a && a !== vorher) {
        status("zeit-status", T("e.zeit_ok"), "ok");
        uhr();
        return;
      }
      if (++runden >= 10) {
        status("zeit-status", T("e.zeit_nein"));
        return;
      }
      setTimeout(runde, 2000);
    };
    setTimeout(runde, 1500);
  }
  async function zonenLaden() {
    if (zonen) return zonen;
    try {
      zonen = (await api("GET", "/api/einstellungen/zeitzonen")).zonen || [];
    } catch (f) {
      zonen = null;
    }
    return zonen;
  }
  function zonenFiltern() {
    const ul = $("zonen");
    ul.replaceChildren();
    if (!zonen) {
      ul.appendChild(el("li", { className: "leer" }, [T("e.verbindung")]));
      return;
    }
    const woerter = $("zone-suche").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    let liste;
    if (woerter.length) {
      liste = zonen.filter((n) => {
        const t = n.toLowerCase().replace(/_/g, " ");
        return woerter.every((w) => t.indexOf(w) >= 0);
      });
    } else {
      // Ohne Suchtext: die Region der gewählten Zone (z. B. alle in Europe)
      const region = String(zoneWahl || "").split("/")[0] + "/";
      liste = zonen.filter((n) => n.indexOf(region) === 0);
      if (!liste.length) liste = zonen;
    }
    liste.slice(0, 80).forEach((n) => {
      const t = zoneTeile(n);
      const li = el("li", { tabIndex: -1 }, [el("span", { className: "stadt" }, [t.stadt]),
        el("span", { className: "region" }, [t.region])]);
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", String(n === zoneWahl));
      li.dataset.zone = n;
      li.addEventListener("click", () => zoneSetzen(n));
      ul.appendChild(li);
    });
    if (!liste.length) ul.appendChild(el("li", { className: "leer" }, [T("e.zone_keine")]));
  }
  function zoneSchliessen() {
    $("zone-wahl").hidden = true;
    $("zone-aendern").hidden = false;
    $("zone-aendern").focus();
  }
  async function zoneSetzen(n) {
    zoneWahl = n;
    $("zone-wahl").hidden = true;
    $("zone-aendern").hidden = false;
    $("weiter").focus();                     // gewählt: Enter geht weiter
    renderZeit();
    try {
      await befehl("zeitzone.setzen", { zone: n });
      await laden();
    } catch (f) {
      melden(f.message);
    }
  }
  $("zone-aendern").addEventListener("click", async () => {
    $("zone-aendern").hidden = true;
    $("zone-wahl").hidden = false;
    $("zone-suche").value = "";
    $("zone-suche").focus();
    await zonenLaden();
    zonenFiltern();
  });
  $("zone-suche").addEventListener("input", zonenFiltern);
  $("zone-suche").addEventListener("keydown", (e) => {
    const erstes = $("zonen").querySelector('li[role="option"]');
    if (e.key === "ArrowDown" && erstes) {
      e.preventDefault();
      erstes.tabIndex = 0;
      erstes.focus();
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (erstes) zoneSetzen(erstes.dataset.zone);
    } else if (e.key === "Escape") {
      e.preventDefault();
      zoneSchliessen();
    }
  });
  listenTasten($("zonen"), () => $("zone-suche").focus(), zoneSchliessen);

  // --- Passwort -------------------------------------------------------------------------------------------
  function renderPasswort() {
    $("pw-gesetzt").hidden = !z.passwort;
    $("pw-felder").hidden = !!z.passwort;
  }
  ["pw1", "pw2"].forEach((id) => $(id).addEventListener("input", () => {
    status("pw-status", "");
    fuss();
  }));
  $("pw1").addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    if ($("pw1").value && !$("pw2").value) $("pw2").focus();
    else weiter();
  });
  $("pw2").addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    weiter();
  });

  // --- Darstellung ----------------------------------------------------------------------------------------
  $("stile").querySelectorAll(".stil").forEach((b) => b.addEventListener("click", async () => {
    waehlen($("stile"), b.dataset.wert);
    try {
      await befehl("einrichtung.darstellung", { stil: b.dataset.wert });
      await laden();
    } catch (f) {
      melden(f.message);
    }
  }));
  pfeile($("stile"));

  // --- Tastatur: Enter = Weiter (Felder, Listen und Knöpfe außer den Gruppen machen ihr Eigenes) --------------
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.defaultPrevented || e.isComposing || e.repeat) return;
    if (e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
    const t = e.target;
    if (t.closest && t.closest("form")) return;                     // WLAN: Enter verbindet
    if (t.tagName === "INPUT" || t.tagName === "LI") return;
    if (t.tagName === "BUTTON" && t.getAttribute("role") !== "radio") return;   // Knopf klickt selbst
    e.preventDefault();
    weiter();
  });

  async function start() {
    for (;;) {
      try {
        await laden();
        break;
      } catch (f) {
        await new Promise((ok) => setTimeout(ok, 1500));
      }
    }
    $("karte").classList.remove("laedt");
    zeigen(nr, false);
  }
  start();
})();
