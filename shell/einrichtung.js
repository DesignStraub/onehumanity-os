"use strict";
// Einrichtung beim ersten Start (eigene Seite des Daemons, eigenes Token, Rolle "einrichtung").
// Welche Schritte es gibt, sagt GET /api/einrichtung: sprache, [wlan], [passwort], fertig. So wenig fragen wie
// möglich: Tastatur und Zeitzone stehen passend vorgeschlagen auf der ersten Seite und lassen sich dort ändern;
// WLAN nur ohne Kabel; Passwort nur, solange keins gesetzt ist (im Profil user Pflicht: kein Überspringen). Die Uhrzeit holt die Seite ohne eigenen Schritt und
// ohne Meldung aus dem Netz: beim ersten Start und nach jeder WLAN-Verbindung.
// Die Seite spricht nur mit GET /api/einrichtung, GET /api/einstellungen/wlan, GET /api/einstellungen/zeitzonen und
// POST /api/befehle/<name> (nur die Befehle der Einrichtung). Nach einrichtung.abschliessen nimmt der Daemon den
// Vorhang weg und beendet die Seite. Kein innerHTML, keine fremden Quellen, keine Nutzernamen.
// Tastatur: Enter = Weiter (außer in Feldern und Listen), Pfeiltasten wählen in einer Gruppe, Escape klappt zu,
// Tab wie üblich.
(function () {
  const frag = new URLSearchParams(location.hash.slice(1));
  const TOKEN = frag.get("token") || "";
  history.replaceState(null, "", "/einrichtung");       // Token nicht in der Adresse stehen lassen
  const $ = (id) => document.getElementById(id);
  const T = (k, w) => Texte.t(k, w);

  Texte.dazu({
    "e.willkommen": "Willkommen", "e.sprache": "Sprache",
    "e.tastatur": "Tastatur", "e.tastatur_aendern": "Tastatur ändern",
    "e.zeitzone": "Zeitzone", "e.zone_aendern": "Zeitzone ändern", "e.aendern": "Ändern",
    "e.zone_suchen": "Stadt oder Region suchen", "e.zone_keine": "Keine Zeitzone gefunden",
    "e.wlan": "Mit dem Internet verbinden",
    "e.wlan_passwort": "WLAN-Passwort", "e.verbinden": "Verbinden", "e.neu_suchen": "Neu suchen",
    "e.wlan_sucht": "Suche Netze …", "e.wlan_keine": "Keine Netze gefunden.",
    "e.wlan_kein_geraet": "Kein WLAN-Gerät gefunden. Du kannst diesen Schritt überspringen.",
    "e.offen": "offen", "e.geschuetzt": "geschützt", "e.wlan_verbindet": "Verbinde mit {ssid} …",
    "e.wlan_verbunden": "Verbunden mit {ssid}", "e.wlan_ist_an": "Mit einem WLAN verbunden",
    "e.wlan_pw_laenge": "Ein WLAN-Passwort hat 8 bis 63 Zeichen.",
    "e.passwort": "Gerät schützen",
    "e.passwort_text": "Ein Passwort für den Sperrbildschirm. Ohne Passwort entsperrt ein Klick.",
    "e.passwort_text_pflicht": "Mit diesem Passwort entsperrst du das Gerät.",
    "e.pw1": "Passwort", "e.pw2": "Passwort wiederholen",
    "e.pw_kurz": "Mindestens {n} Zeichen", "e.pw_ungleich": "Die Passwörter stimmen nicht überein",
    "e.pw_pflicht": "Bitte ein Passwort festlegen",
    "e.pw_hilfe": "{min} bis {max} Zeichen. Gut merken: Ein vergessenes Passwort lässt sich nicht zurücksetzen.",
    "e.fertig": "Alles bereit", "e.leertaste": "Leertaste", "e.k_suche": "Suchen und öffnen",
    "e.zurueck": "Zurück", "e.weiter": "Weiter", "e.ueberspringen": "Überspringen", "e.los": "Los geht’s",
    "e.verbindung": "Keine Verbindung zum System – gleich noch einmal",
  }, {
    "e.willkommen": "Welcome", "e.sprache": "Language",
    "e.tastatur": "Keyboard", "e.tastatur_aendern": "Change keyboard",
    "e.zeitzone": "Time zone", "e.zone_aendern": "Change time zone", "e.aendern": "Change",
    "e.zone_suchen": "Search for a city or region", "e.zone_keine": "No time zone found",
    "e.wlan": "Connect to the internet",
    "e.wlan_passwort": "Wi-Fi password", "e.verbinden": "Connect", "e.neu_suchen": "Search again",
    "e.wlan_sucht": "Searching for networks …", "e.wlan_keine": "No networks found.",
    "e.wlan_kein_geraet": "No Wi-Fi device found. You can skip this step.",
    "e.offen": "open", "e.geschuetzt": "secured", "e.wlan_verbindet": "Connecting to {ssid} …",
    "e.wlan_verbunden": "Connected to {ssid}", "e.wlan_ist_an": "Connected to a Wi-Fi network",
    "e.wlan_pw_laenge": "A Wi-Fi password has 8 to 63 characters.",
    "e.passwort": "Protect your device",
    "e.passwort_text": "A password for the lock screen. Without one, a click unlocks.",
    "e.passwort_text_pflicht": "You unlock the device with this password.",
    "e.pw1": "Password", "e.pw2": "Repeat password",
    "e.pw_kurz": "At least {n} characters", "e.pw_ungleich": "The passwords don't match",
    "e.pw_pflicht": "Please choose a password",
    "e.pw_hilfe": "{min} to {max} characters. Remember it well: a forgotten password cannot be reset.",
    "e.fertig": "All set", "e.leertaste": "Space", "e.k_suche": "Search and open",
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
  let offen = null;              // erste Seite aufgeklappt: null, "tastatur" oder "zone"
  let zoneEigen = null;          // selbst gewählte Zone; ohne sie gilt der Vorschlag des Daemons
  let zonen = null, uhrTimer = 0;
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
      // Schritte ändern sich, wenn ein Kabel ein- oder ausgesteckt oder das Passwort gesetzt wird: beim selben
      // Schritt bleiben; gibt es ihn nicht mehr, gilt der nächste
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
    if (schritte[nr] === "sprache") renderSprache();
    const pwText = $("pw-text"), k = z.passwort_pflicht ? "e.passwort_text_pflicht" : "e.passwort_text";
    if (pwText.dataset.t !== k) {
      pwText.dataset.t = k;
      pwText.textContent = T(k);
    }
    const laenge = z.passwort_laenge || [4, 128];
    $("pw-hilfe").textContent = T("e.pw_hilfe", { min: laenge[0], max: laenge[1] });
    punkte();
    fuss();
  }

  function fokus(name) {
    if (name === "sprache") fokusGruppe($("sprachen"));
    else if (name === "passwort") $("pw1").focus();
    else $("weiter").focus();
  }
  function betreten(name) {
    fokus(name);
    if (name === "wlan" && !wlanGesucht) wlanSuchen();
  }
  // Nach dem Entsperren gibt Sway dem Fenster den Fokus zurück: liegt er in der Seite nirgends, den Schritt fokussieren
  window.addEventListener("focus", () => {
    if (z && !erledigt && (!document.activeElement || document.activeElement === document.body)) fokus(schritte[nr]);
  });

  // Ein Punkt je Schritt, den es in dieser Einrichtung gab: Fällt einer weg (das Passwort ist gesetzt, ein Kabel
  // steckt), bleibt sein Punkt als erledigt stehen. Bis 21.12. wurden es auf der letzten Seite plötzlich weniger
  // (vier, dann drei; PLAN.md 3zh).
  const REIHE = ["sprache", "wlan", "passwort", "fertig"];
  let gesehen = [];
  function punkte() {
    schritte.forEach((s) => { if (gesehen.indexOf(s) < 0) gesehen.push(s); });
    gesehen.sort((a, b) => REIHE.indexOf(a) - REIHE.indexOf(b));
    const ol = $("punkte");
    if (ol.childElementCount !== gesehen.length) {
      ol.replaceChildren();
      gesehen.forEach(() => ol.appendChild(el("li")));
    }
    const jetzt = gesehen.indexOf(schritte[nr]);
    Array.from(ol.children).forEach((li, i) => { li.className = i === jetzt ? "jetzt" : i < jetzt ? "erledigt" : ""; });
  }

  function fuss() {
    const name = schritte[nr];
    $("zurueck").classList.toggle("unsichtbar", nr === 0);
    let k = "e.weiter";
    if (name === "fertig") k = "e.los";
    else if (name === "wlan" && !wlanOk()) k = "e.ueberspringen";
    else if (name === "passwort" && !(z && z.passwort_pflicht) && !$("pw1").value && !$("pw2").value) {
      k = "e.ueberspringen";
    }
    $("weiter").dataset.t = k;
    $("weiter").textContent = T(k);
  }

  // Was beim Verlassen eines Schritts passiert. true = weiter, false = bleiben (Meldung steht dann da).
  // Einstellungen (Tastatur, Zone) halten bei einem Fehler nicht auf: Sie lassen sich später ändern.
  const VERLASSEN = {
    sprache: async () => {
      // Tastatur und Zone (Vorschlag oder eigene Wahl) jetzt wirklich setzen, falls noch nicht geschehen
      aufklappen(null);
      const eff = z.tastatur || tastaturZurSprache();
      const zone = zoneJetzt();
      let neu = false;
      if (z.tastatur !== eff) {
        try {
          await befehl("tastatur.setzen", { layout: eff });
          neu = true;
        } catch (f) {
          melden(f.message);
        }
      }
      if (!z.zeit || z.zeit.zone !== zone) {
        try {
          await befehl("zeitzone.setzen", { zone: zone });
          neu = true;
        } catch (f) {
          melden(f.message);
        }
      }
      if (neu) {
        try { await laden(); } catch (f) { /* Anzeige bleibt */ }
      }
      return true;
    },
    passwort: async () => {
      if (z.passwort) return true;
      const a = $("pw1").value, b = $("pw2").value;
      if (!a && !b && !z.passwort_pflicht) return true;  // überspringen (nur Profil dev)
      if (!a && !b) {
        status("pw-status", T("e.pw_pflicht"), "fehler");
        $("pw1").focus();
        return false;
      }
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
      // Gesetzt: Der Daemon nimmt den Schritt aus der Liste, laden() zeigt den nächsten
      try { await laden(); } catch (f) { /* dann geht weiter() einen Schritt vor */ }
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
    const vorher = schritte[nr];
    let ok = false;
    try {
      const f = VERLASSEN[vorher];
      ok = f ? await f() : true;
    } catch (f) {
      melden(f.message);
    }
    beschaeftigt = false;
    if (erledigt) return;
    $("weiter").disabled = false;
    $("zurueck").disabled = false;
    // Hat laden() den Schritt schon gewechselt (z. B. Passwort gesetzt), nicht noch einen weiter
    if (ok && schritte[nr] === vorher && nr < schritte.length - 1) zeigen(nr + 1, false);
  }
  function zurueck() {
    if (!beschaeftigt && !erledigt && nr > 0) zeigen(nr - 1, true);
  }
  $("weiter").addEventListener("click", weiter);
  $("zurueck").addEventListener("click", zurueck);

  // --- Gruppen (Sprache, Tastatur): Pfeiltasten wählen, nur das Gewählte liegt in der Tab-Folge -----------------
  function radio(wert, f) {
    const b = el("button", { type: "button" });
    b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", "false");
    b.dataset.wert = wert;
    b.addEventListener("click", (e) => f(wert, e));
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

  // --- Erste Seite: Sprache, darunter Tastatur und Zeitzone (zugeklappt: Name und „Ändern“) ---------------
  function aufklappen(was) {
    offen = was;
    $("tastaturen").hidden = was !== "tastatur";
    $("tastatur-aendern").classList.toggle("weg", was === "tastatur");   // behält seinen Platz: nichts springt
    $("zone-wahl").hidden = was !== "zone";
    $("zone-aendern").classList.toggle("weg", was === "zone");
  }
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
    const eff = z.tastatur || tastaturZurSprache();
    $("tastatur-name").textContent = tastaturName(eff);
    const tb = $("tastaturen");
    if (!tb.childElementCount) (z.tastaturen || []).forEach((k) => tb.appendChild(radio(k.name, tastaturWaehlen)));
    tb.querySelectorAll("button").forEach((b) => { b.textContent = tastaturName(b.dataset.wert); });
    waehlen(tb, eff);
    $("zone-name").textContent = zoneTeile(zoneJetzt()).stadt;
    uhr();
    aufklappen(offen);
  }
  async function spracheWaehlen(s) {
    if (!z || s === z.sprache) return;
    // Folgt die Tastatur der Sprache (nicht eigens gewählt), wechselt sie mit; die Zone folgt dem Vorschlag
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
  async function tastaturWaehlen(k, e) {
    if (!z) return;
    waehlen($("tastaturen"), k);
    $("tastatur-name").textContent = tastaturName(k);
    if (e && e.detail > 0) {                      // mit der Maus gewählt: zuklappen (Pfeiltasten lassen sie offen)
      aufklappen(null);
      $("weiter").focus();
    }
    try {
      await befehl("tastatur.setzen", { layout: k });
    } catch (f) {
      melden(f.message);
    }
    try { await laden(); } catch (f) { melden(f.message); }
  }
  $("tastatur-aendern").addEventListener("click", () => {
    aufklappen("tastatur");
    fokusGruppe($("tastaturen"));
  });
  $("tastaturen").addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    e.preventDefault();
    aufklappen(null);
    $("tastatur-aendern").focus();
  });
  pfeile($("sprachen"));
  pfeile($("tastaturen"));

  // --- Zeitzone (Vorschlag aus der Tastatur; die Uhr daneben zeigt, ob sie stimmt) ----------------------------
  // Die Webview kennt nur die Zone ihres Starts: Die Uhrzeit formatiert die Seite selbst mit der gewählten Zone.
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
  function zoneJetzt() {
    return zoneEigen || (z && z.zeit && (z.zeit.vorschlag || z.zeit.zone)) || "UTC";
  }
  function uhr() {
    clearTimeout(uhrTimer);
    if (!z) return;
    const jetzt = new Date();
    $("zone-uhr").textContent = format(jetzt, { hour: "2-digit", minute: "2-digit" }, zoneJetzt());
    uhrTimer = setTimeout(uhr, 60000 - (jetzt.getTime() % 60000) + 25);
  }
  // "America/Argentina/Buenos_Aires" -> Stadt "Buenos Aires", Region "America / Argentina"
  function zoneTeile(n) {
    const teile = String(n).split("/");
    return { stadt: teile[teile.length - 1].replace(/_/g, " "),
      region: teile.slice(0, -1).join(" / ").replace(/_/g, " ") };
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
    const jetzt = zoneJetzt();
    const woerter = $("zone-suche").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    let liste;
    if (woerter.length) {
      liste = zonen.filter((n) => {
        const t = n.toLowerCase().replace(/_/g, " ");
        return woerter.every((w) => t.indexOf(w) >= 0);
      });
    } else {
      // Ohne Suchtext: die Region der gewählten Zone (z. B. alle in Europe)
      const region = String(jetzt).split("/")[0] + "/";
      liste = zonen.filter((n) => n.indexOf(region) === 0);
      if (!liste.length) liste = zonen;
    }
    liste.slice(0, 80).forEach((n) => {
      const t = zoneTeile(n);
      const li = el("li", { tabIndex: -1 }, [el("span", { className: "stadt" }, [t.stadt]),
        el("span", { className: "region" }, [t.region])]);
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", String(n === jetzt));
      li.dataset.zone = n;
      li.addEventListener("click", () => zoneSetzen(n));
      ul.appendChild(li);
    });
    if (!liste.length) ul.appendChild(el("li", { className: "leer" }, [T("e.zone_keine")]));
  }
  function zoneSchliessen() {
    aufklappen(null);
    $("zone-aendern").focus();
  }
  async function zoneSetzen(n) {
    zoneEigen = n;
    aufklappen(null);
    $("weiter").focus();                     // gewählt: Enter geht weiter
    renderSprache();
    try {
      await befehl("zeitzone.setzen", { zone: n });
      await laden();
    } catch (f) {
      melden(f.message);
    }
  }
  $("zone-aendern").addEventListener("click", async () => {
    aufklappen("zone");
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

  // --- Uhrzeit aus dem Netz: kein eigener Schritt, keine Meldung ------------------------------------------
  // Beim ersten Start gleich am Anfang (mit Kabel ist das Netz meist schon da) und nach jeder WLAN-Verbindung einmal.
  // Ohne Netz läuft die Uhr mit der Zeit des Geräts weiter; timesyncd versucht es von selbst wieder.
  function zeitHolen() {
    befehl("zeit.synchronisieren").then(() => setTimeout(uhr, 3000), () => {});
  }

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
      zeitHolen();                                    // jetzt gibt es Netz: Uhrzeit holen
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
  listenTasten($("zonen"), () => $("zone-suche").focus(), zoneSchliessen);

  // --- Passwort -------------------------------------------------------------------------------------------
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
    // Sway hat ohne gesetzte Belegung "us": gleich die zur Sprache passende setzen, damit schon die Suche nach der
    // Zeitzone so tippt, wie es dasteht
    if (!z.tastatur) {
      try {
        await befehl("tastatur.setzen", { layout: tastaturZurSprache() });
        await laden();
      } catch (f) { /* beim Weiter noch einmal */ }
    }
    if (!z.fertig) zeitHolen();
    $("karte").classList.remove("laedt");
    zeigen(nr, false);
  }
  start();
})();
