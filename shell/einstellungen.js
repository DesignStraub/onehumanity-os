"use strict";
// Einstellungs-Kachel (F5). Eigenes Token (Rolle "einstellungen"): Zustand lesen und nur die Befehle aus
// server.EINSTELLUNGEN_BEFEHLE (ton.*, helligkeit.setzen, wlan.*, energie.*, suchmaschine.setzen,
// darstellung.setzen, tastatur.setzen, zeitzone.setzen, leiste.*). Die Kachel spricht nur mit dem Daemon;
// der Daemon gibt Systemänderungen an den root-Dienst weiter. Alles mit textContent, nie als HTML.
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/einstellungen");   // Token aus der Adresse entfernen
  const $ = (id) => document.getElementById(id);
  let zustand = null;
  let wlanWahl = null;      // gewähltes Netz {ssid, sicherheit}
  let ziehend = { ton: false, hell: false };

  function el(tag, props, kinder) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinder || []).forEach((k) => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k));
    return e;
  }
  async function api(method, pfad, body) {
    const h = { "X-OneHumanity-Token": token };
    if (body !== undefined) h["Content-Type"] = "application/json";
    const r = await fetch(pfad, { method, headers: h, body: body === undefined ? undefined : JSON.stringify(body) });
    const d = await r.json();
    if (!r.ok) throw new Error((d.error && d.error.message) || "HTTP " + r.status);
    return d;
  }
  const befehl = (name, args) => api("POST", "/api/befehle/" + name, args || {});

  let meldTimer = 0;
  function melden(text) {
    const m = $("meldung");
    m.textContent = text;
    m.classList.add("sichtbar");
    clearTimeout(meldTimer);
    meldTimer = setTimeout(() => m.classList.remove("sichtbar"), 3200);
  }
  async function tun(f, ok) {
    try { await f(); if (ok) melden(ok); await laden(); } catch (e) { melden(e.message); }
  }

  function karte(id, g, info) {
    const an = !!(g && g.verfuegbar);
    $(id).classList.toggle("aus", !an);
    return an ? info : (g && g.meldung) || "Nicht verfügbar";
  }

  // Liste von Knöpfen (Farben, Segmente) nur neu bauen, wenn sich die Auswahlmöglichkeiten ändern
  const gebaut = {};
  function knopfgruppe(id, eintraege, aktiv, bauen, klick) {
    const box = $(id), key = JSON.stringify(eintraege);
    if (gebaut[id] !== key) {
      gebaut[id] = key;
      box.replaceChildren();
      eintraege.forEach((e) => {
        const b = bauen(e);
        b.type = "button";
        b.setAttribute("role", "radio");
        b.dataset.wert = String(e.wert);
        b.addEventListener("click", () => klick(e));
        box.appendChild(b);
      });
    }
    box.querySelectorAll("button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.wert === String(aktiv))));
  }
  function farbknopf(e) {
    const b = el("button", { title: e.titel });
    b.setAttribute("aria-label", e.titel);
    b.style.background = e.wert;      // CSSOM, kein Inline-Style im HTML (CSP)
    return b;
  }
  const textknopf = (e) => el("button", {}, [e.titel]);
  function auswahl(id, eintraege, aktiv) {
    const s = $(id), key = JSON.stringify(eintraege);
    if (gebaut[id] !== key) {
      gebaut[id] = key;
      s.replaceChildren(...eintraege.map((e) => el("option", { value: e.wert }, [e.titel])));
    }
    if (document.activeElement !== s) s.value = aktiv;
  }
  const FARBE = /^#[0-9a-fA-F]{6}$/;
  function setzeDarstellung(args, text) {
    tun(() => befehl("darstellung.setzen", args), text);
  }

  function renderDarstellung(z) {
    const d = z.darstellung;
    knopfgruppe("hintergruende", d.hintergruende.map((x) => ({ wert: x.name, titel: x.titel })), d.hintergrund,
      farbknopf, (e) => setzeDarstellung({ hintergrund: e.wert }, "Hintergrund: " + e.titel));
    knopfgruppe("akzente", d.akzente.map((x) => ({ wert: x.name, titel: x.titel })), d.akzent,
      farbknopf, (e) => setzeDarstellung({ akzent: e.wert }, "Akzent: " + e.titel));
    knopfgruppe("abstaende", d.abstaende.map((a) => ({ wert: a, titel: a ? a + " px" : "Ohne" })), d.abstand,
      textknopf, (e) => setzeDarstellung({ abstand: e.wert }));
    if (document.activeElement !== $("hex")) $("hex").value = d.hintergrund;
    $("hex-vorschau").style.background = d.hintergrund;
    document.documentElement.style.setProperty("--accent", d.akzent);
  }

  // --- Leiste -----------------------------------------------------------------
  const ORT_TITEL = { links: "Links", mitte: "Mitte", rechts: "Rechts", aus: "Aus" };
  const ORT_RANG = { links: 0, mitte: 1, rechts: 2, aus: 3 };
  let fokusNach = null;        // nach dem Neuaufbau der Elementliste: {name, knopf}
  const setzeLeiste = (args, text) => tun(() => befehl("leiste.setzen", args), text);

  // Anzeige: nach Ort (links, mitte, rechts, aus), innerhalb des Ortes in Listenreihenfolge
  function geordnet(liste) {
    return liste.map((e, i) => ({ e: e, i: i }))
      .sort((a, b) => ORT_RANG[a.e.ort] - ORT_RANG[b.e.ort] || a.i - b.i).map((x) => x.e);
  }
  // Mit dem vorigen/nächsten Element am selben Ort tauschen
  function tausche(liste, name, schritt) {
    const neu = liste.map((x) => ({ name: x.name, ort: x.ort }));
    const i = neu.findIndex((x) => x.name === name);
    let j = i + schritt;
    while (j >= 0 && j < neu.length && neu[j].ort !== neu[i].ort) j += schritt;
    if (i < 0 || j < 0 || j >= neu.length) return null;
    const t = neu[i];
    neu[i] = neu[j];
    neu[j] = t;
    return neu;
  }
  function sendeElemente(liste, fokus) {
    if (!liste) return;
    fokusNach = fokus;
    setzeLeiste({ elemente: liste.map((e) => e.name + ":" + e.ort).join(",") });
  }

  function renderElemente(l) {
    const titel = {};
    l.katalog.forEach((k) => { titel[k.name] = k.titel; });
    const reihe = geordnet(l.elemente);
    const key = JSON.stringify(reihe);
    const ul = $("leiste-elemente");
    if (gebaut.elemente !== key) {
      gebaut.elemente = key;
      ul.replaceChildren();
      reihe.forEach((e) => {
        const amOrt = reihe.filter((x) => x.ort === e.ort);
        const pos = amOrt.indexOf(e);
        const seg = el("div", { className: "segmente klein" });
        seg.setAttribute("role", "radiogroup");
        seg.setAttribute("aria-label", "Ort: " + titel[e.name]);
        l.orte.forEach((ort) => {
          const b = el("button", { type: "button" }, [ORT_TITEL[ort] || ort]);
          b.setAttribute("role", "radio");
          b.setAttribute("aria-checked", String(ort === e.ort));
          b.dataset.ort = ort;
          // Neuer Ort: ans Ende dieses Ortes
          b.addEventListener("click", () => {
            if (ort !== e.ort) {
              sendeElemente(l.elemente.filter((x) => x.name !== e.name).concat([{ name: e.name, ort: ort }]),
                { name: e.name, knopf: '[data-ort="' + ort + '"]' });
            }
          });
          seg.appendChild(b);
        });
        const nachLinks = el("button", { type: "button", className: "pfeil", title: "Weiter nach links" }, ["‹"]);
        nachLinks.setAttribute("aria-label", titel[e.name] + " weiter nach links");
        nachLinks.dataset.knopf = "links";
        nachLinks.disabled = e.ort === "aus" || pos <= 0;
        nachLinks.addEventListener("click", () => sendeElemente(tausche(l.elemente, e.name, -1),
          { name: e.name, knopf: '[data-knopf="links"]' }));
        const nachRechts = el("button", { type: "button", className: "pfeil", title: "Weiter nach rechts" }, ["›"]);
        nachRechts.setAttribute("aria-label", titel[e.name] + " weiter nach rechts");
        nachRechts.dataset.knopf = "rechts";
        nachRechts.disabled = e.ort === "aus" || pos >= amOrt.length - 1;
        nachRechts.addEventListener("click", () => sendeElemente(tausche(l.elemente, e.name, 1),
          { name: e.name, knopf: '[data-knopf="rechts"]' }));
        const li = el("li", { className: "element" + (e.ort === "aus" ? " versteckt" : "") },
          [el("span", { className: "n" }, [titel[e.name] || e.name]), seg, nachLinks, nachRechts]);
        li.dataset.name = e.name;
        ul.appendChild(li);
      });
    }
    // Tastaturfokus zurück auf den bedienten Knopf (die Liste wurde neu gebaut)
    if (fokusNach) {
      const li = Array.from(ul.children).find((x) => x.dataset.name === fokusNach.name);
      let b = li && li.querySelector(fokusNach.knopf);
      if (b && b.disabled) b = li.querySelector(".pfeil:not(:disabled)") || li.querySelector('[aria-checked="true"]');
      if (b) b.focus();
      fokusNach = null;
    }
  }

  function renderLeiste(z) {
    const l = z.leiste;
    if (!l) return;
    knopfgruppe("leiste-farben", l.farben.map((x) => ({ wert: x.name, titel: x.titel })), l.farbe,
      farbknopf, (e) => setzeLeiste({ farbe: e.wert }, "Leiste: " + e.titel));
    knopfgruppe("leiste-formen", l.formen.map((x) => ({ wert: x.name, titel: x.titel })), l.form,
      textknopf, (e) => setzeLeiste({ form: e.wert }, "Leiste: " + e.titel));
    ["datum", "sekunden", "animationen"].forEach((k) => $("leiste-" + k).setAttribute("aria-checked", String(!!l[k])));
    if (document.activeElement !== $("leiste-hex")) $("leiste-hex").value = l.farbe;
    $("leiste-hex-vorschau").style.background = l.farbe;
    renderElemente(l);
  }

  let zonenGeladen = false;
  async function zonenLaden() {
    if (zonenGeladen) return;
    zonenGeladen = true;
    try {
      const r = await api("GET", "/api/einstellungen/zeitzonen");
      // Anzeige: "Europe/Berlin" -> "Europe / Berlin" (Unterstriche als Leerzeichen)
      auswahl("zeitzone", r.zonen.map((n) => ({ wert: n, titel: n.replace(/_/g, " ").replace(/\//g, " / ") })), aktuelleZone);
    } catch (e) {
      zonenGeladen = false;
    }
  }
  let aktuelleZone = "UTC";
  function renderRegion(z) {
    const t = z.tastaturen.map((x) => ({ wert: x.name, titel: x.titel }));
    if (!z.tastatur) t.unshift({ wert: "", titel: "Standard (Englisch, USA)" });
    auswahl("tastatur", t, z.tastatur || "");
    const zeit = (z.geraete || {}).zeit || {};
    aktuelleZone = zeit.zone || "UTC";
    if (gebaut.zeitzone && document.activeElement !== $("zeitzone")) $("zeitzone").value = aktuelleZone;
    $("zeitzone").disabled = !zeit.verfuegbar;
    zonenLaden();
  }

  function groesse(b) {
    if (b == null) return "–";
    const gb = b / 1073741824;
    return gb >= 1 ? gb.toFixed(gb >= 10 ? 0 : 1).replace(".", ",") + " GB" : Math.round(b / 1048576) + " MB";
  }
  function dauer(s) {
    if (s == null) return "–";
    const t = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    return (t ? t + " T " : "") + (t || h ? h + " h " : "") + m + " min";
  }
  function renderInfo(z) {
    const i = z.system || {};
    const sp = i.speicher || {}, pl = i.platte || {}, up = i.updates || {};
    const zeilen = [
      ["System", i.name + (i.basis ? " · " + i.basis : "")],
      ["Gerät", i.geraet || "–"],
      ["Prozessor", (i.cpus || "?") + " Kerne · " + (i.architektur || "")],
      ["Arbeitsspeicher", groesse(sp.frei) + " frei von " + groesse(sp.gesamt)],
      ["Speicherplatz", groesse(pl.frei) + " frei von " + groesse(pl.gesamt)],
      ["Kernel", i.kernel || "–"],
      ["Läuft seit", dauer(i.laufzeit)],
      ["Updates", (up.automatisch ? "Sicherheitsupdates automatisch" : "Automatische Updates aus") +
        (up.zuletzt ? " · zuletzt " + new Date(up.zuletzt * 1000).toLocaleDateString("de-DE") : "")],
    ];
    const dl = $("info");
    dl.replaceChildren();
    zeilen.forEach(([k, v]) => { dl.appendChild(el("dt", {}, [k])); dl.appendChild(el("dd", {}, [v])); });
    $("info-kurz").textContent = i.basis || "";
  }

  function render() {
    const z = zustand, g = z.geraete || {};
    renderDarstellung(z);
    renderLeiste(z);
    renderRegion(z);
    renderInfo(z);
    $("dienst-hinweis").hidden = z.dienst;
    $("dienst-hinweis").textContent = z.dienst ? "" : (z.dienst_meldung || "Einstellungs-Dienst nicht erreichbar") +
      " – Ton, Helligkeit, WLAN, Zeitzone und Energie gehen gerade nicht.";
    // Ton
    const t = g.ton || {};
    $("ton-info").textContent = karte("k-ton", t, t.stumm ? "Stumm" : t.lautstaerke + " %");
    $("ton-stumm").setAttribute("aria-checked", String(!!t.verfuegbar && !t.stumm));
    if (t.verfuegbar && !ziehend.ton) $("ton-regler").value = t.lautstaerke;
    // Helligkeit
    const h = g.helligkeit || {};
    $("hell-info").textContent = karte("k-hell", h, h.prozent + " %");
    if (h.verfuegbar && !ziehend.hell) $("hell-regler").value = h.prozent;
    // WLAN
    const w = g.wlan || {};
    $("wlan-info").textContent = karte("k-wlan", w, w.verbunden ? "Verbunden mit " + w.verbunden : "Nicht verbunden");
    // Suchmaschine
    const s = $("suchmaschinen");
    s.replaceChildren();
    z.suchmaschinen.forEach((m) => {
      const b = el("button", { type: "button" }, [m.titel]);
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(m.name === z.suchmaschine));
      b.addEventListener("click", () => tun(() => befehl("suchmaschine.setzen", { name: m.name }), "Suchmaschine: " + m.titel));
      s.appendChild(b);
    });
  }

  async function laden() {
    try {
      zustand = await api("GET", "/api/einstellungen");
      render();
    } catch (e) {
      melden("Verbindung: " + e.message);
    }
  }

  // Regler: während des Ziehens nur gedrosselt senden, am Ende sicher
  function regler(id, art, befehlName) {
    const r = $(id);
    let timer = 0;
    const senden = () => tun(() => befehl(befehlName, { prozent: Number(r.value) }));
    r.addEventListener("input", () => {
      ziehend[art] = true;
      clearTimeout(timer);
      timer = setTimeout(senden, 120);
    });
    r.addEventListener("change", () => {
      clearTimeout(timer);
      ziehend[art] = false;
      senden();
    });
  }
  regler("ton-regler", "ton", "ton.setzen");
  regler("hell-regler", "hell", "helligkeit.setzen");
  $("ton-stumm").addEventListener("click", () => {
    const an = $("ton-stumm").getAttribute("aria-checked") === "true";
    tun(() => befehl("ton.stumm", { stumm: an ? "an" : "aus" }));
  });

  // Eigene Farbe (Hintergrund, Leiste): Enter übernimmt, ungültige Eingabe wird rot markiert
  function hexFeld(prefix, aktuell, setzen) {
    const form = $(prefix + "-form"), feld = $(prefix), vorschau = $(prefix + "-vorschau");
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      let v = feld.value.trim();
      if (/^[0-9a-fA-F]{6}$/.test(v)) v = "#" + v;
      const ok = FARBE.test(v);
      form.classList.toggle("falsch", !ok);
      if (ok) setzen(v.toLowerCase());
    });
    feld.addEventListener("input", () => {
      const v = feld.value.trim();
      form.classList.remove("falsch");
      if (FARBE.test(v)) vorschau.style.background = v;
    });
    feld.addEventListener("blur", () => { if (zustand) feld.value = aktuell(); });
  }
  hexFeld("hex", () => zustand.darstellung.hintergrund, (v) => setzeDarstellung({ hintergrund: v }, "Hintergrund: " + v));
  hexFeld("leiste-hex", () => zustand.leiste.farbe, (v) => setzeLeiste({ farbe: v }, "Leiste: " + v));
  ["datum", "sekunden", "animationen"].forEach((k) => {
    $("leiste-" + k).addEventListener("click", () => {
      const an = $("leiste-" + k).getAttribute("aria-checked") === "true";
      setzeLeiste({ [k]: an ? "aus" : "an" });
    });
  });
  $("leiste-zurueck").addEventListener("click", () => tun(() => befehl("leiste.zuruecksetzen"), "Leiste zurückgesetzt"));
  $("tastatur").addEventListener("change", () => {
    const v = $("tastatur").value;
    if (v) tun(() => befehl("tastatur.setzen", { layout: v }), "Tastatur: " + $("tastatur").selectedOptions[0].textContent);
  });
  $("zeitzone").addEventListener("change", () => {
    const v = $("zeitzone").value;
    tun(() => befehl("zeitzone.setzen", { zone: v }), "Zeitzone: " + v);
  });

  // WLAN
  $("wlan-suchen").addEventListener("click", async () => {
    const b = $("wlan-suchen");
    b.disabled = true;
    b.textContent = "Suche …";
    try {
      const r = await api("GET", "/api/einstellungen/wlan");
      const ul = $("wlan-netze");
      ul.replaceChildren();
      r.netze.forEach((n) => {
        const li = el("li", {}, [el("span", { className: "n" }, [n.ssid]),
          el("span", { className: "s" }, [(n.sicherheit === "open" ? "offen" : "geschützt") + " · " + "●".repeat(n.staerke)])]);
        li.addEventListener("click", () => {
          wlanWahl = n;
          ul.querySelectorAll("li").forEach((x) => x.setAttribute("aria-selected", String(x === li)));
          $("wlan-form").hidden = false;
          $("wlan-pw").hidden = n.sicherheit === "open";
          if (n.sicherheit !== "open") $("wlan-pw").focus();
        });
        ul.appendChild(li);
      });
      if (!r.netze.length) melden("Keine Netze gefunden");
    } catch (e) {
      melden(e.message);
    } finally {
      b.disabled = false;
      b.textContent = "Netze suchen";
    }
  });
  $("wlan-form").addEventListener("submit", (e) => {
    e.preventDefault();
    if (!wlanWahl) return;
    const pw = $("wlan-pw").value;
    const args = { ssid: wlanWahl.ssid };
    if (wlanWahl.sicherheit !== "open") args.passwort = pw;
    $("wlan-pw").value = "";     // Passwort nicht im Feld stehen lassen
    tun(() => befehl("wlan.verbinden", args), "Verbunden mit " + wlanWahl.ssid);
  });

  // Energie: zweiter Klick innerhalb von 4 s bestätigt
  function zweiSchritte(id, text, frage, befehlName) {
    const b = $(id);
    let scharf = 0;
    b.addEventListener("click", () => {
      if (scharf) {
        clearTimeout(scharf);
        scharf = 0;
        b.textContent = text;
        b.classList.remove("bestaetigen");
        tun(() => befehl(befehlName));
        return;
      }
      b.textContent = frage;
      b.classList.add("bestaetigen");
      scharf = setTimeout(() => { scharf = 0; b.textContent = text; b.classList.remove("bestaetigen"); }, 4000);
    });
  }
  zweiSchritte("neustart", "Neu starten", "Wirklich neu starten?", "energie.neustart");
  zweiSchritte("ausschalten", "Ausschalten", "Wirklich ausschalten?", "energie.ausschalten");

  laden();
  // Gerätewerte können sich außerhalb ändern (Tasten am Gerät): alle 10 s nachsehen, nur wenn sichtbar
  setInterval(() => { if (!document.hidden) laden(); }, 10000);
})();
