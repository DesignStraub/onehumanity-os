"use strict";
// Demo der Oberfläche (PLAN.md 3za): baut die Bedienung von One Humanity OS im Browser nach – Fenster im Raster, Leiste
// mit den Desktops im Kleinen und „+“, Suche, Kopfleiste, Felder teilen. Zeigt das Bedienkonzept, nicht das System.
// Die Regeln des Rasters kommen aus raster.js (wie onehumanity_os/layout.py), die Abläufe folgen dem Kern
// (onehumanity_os/core.py; dessen Namen stehen in Klammern). Alles als Text (textContent), nie als HTML.
(function () {
  const R = window.Raster;
  const APPS = window.DemoApps;
  const $ = (id) => document.getElementById(id);

  // Maße wie im System
  const GAP = 12;                  // Abstand zwischen den Fenstern und zum Rand (core: gap)
  const LEISTE_H = 52;             // core.BAR_HEIGHT
  const RING = 4.5;                // Fokusrahmen: 2 px Luft und 2,5 px breit (ebene.RING_ABSTAND, RING_BREITE)
  const KREIS = 64;                // Kreis um das Plus (ebene.KREIS)
  const SUCHE_MIN = [260, 200];    // core.SUCHE_MIN: in kleineren Feldern liegt die Suche über der ganzen Fläche
  const KOPF_WARTEN = 150;         // ms auf dem Griff, bis die Kopfleiste kommt (ebene.KOPF_WARTEN)
  const KOPF_BLEIBT = 350;         // ms, die sie nach dem Verlassen noch bleibt
  const ZUG = 6;                   // px mit gedrückter Taste, dann wird gezogen (ebene.KOPF_ZUG)
  const MAX_TREFFER = 8;           // suche.MAX_TREFFER
  const ANS_ENDE = 1e6;            // Position „hinten an“ (core.ANS_ENDE)
  const MIN_B = 960, MIN_H = 600;  // kleinster Bildschirm der Demo; kleinere Fenster zeigen ihn verkleinert
  const SEITEN = { notizen: "apps/notizen.html", rechner: "apps/rechner.html" };   // laufen wirklich
  const LAYOUT_TITEL = { full: "Voll", halves: "Hälften", thirds: "Drittel (1/3 + 2/3)", columns: "Spalten (3 × 1/3)",
    quarters: "Viertel (2 × 2)", sixths: "Sechstel (3 × 2)", eighths: "Achtel (4 × 2)", ninths: "Neuntel (3 × 3)" };
  const ICON = { kachel: "▣", adresse: "↗", system: "⚙", hinweis: "i", app: "◆" };
  const APP = {};
  APPS.forEach((a) => { APP[a.name] = a; });

  // --- Hilfen -------------------------------------------------------------------------------------------------
  function el(tag, props, kinder) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinder || []).forEach((k) => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k));
    return e;
  }
  const SVG_NS = "http://www.w3.org/2000/svg";
  function symbol(pfade) {
    const s = document.createElementNS(SVG_NS, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    pfade.forEach((d) => {
      const p = document.createElementNS(SVG_NS, "path");
      p.setAttribute("d", d);
      s.appendChild(p);
    });
    return s;
  }
  function rechteck(e, r) {
    e.style.left = r[0] + "px";
    e.style.top = r[1] + "px";
    e.style.width = r[2] + "px";
    e.style.height = r[3] + "px";
  }
  const drin = (r, x, y) => r[0] <= x && x < r[0] + r[2] && r[1] <= y && y < r[1] + r[3];
  const norm = (s) => s.toLowerCase().split(/\s+/).filter(Boolean).join(" ");

  // Punkte eines Treffers wie suche._punkte: Anfang > Wortanfang > irgendwo; der Titel zählt mehr
  function punkte(anfrage) {
    const texte = Array.prototype.slice.call(arguments, 1);
    if (!anfrage) return 1;
    let best = 0;
    texte.forEach((t, i) => {
      t = norm(t);
      if (t.startsWith(anfrage)) best = Math.max(best, 30 - i);
      else if ((" " + t).includes(" " + anfrage) || t.includes("." + anfrage) || t.includes("/" + anfrage)) best = Math.max(best, 20 - i);
      else if (t.includes(anfrage)) best = Math.max(best, 10 - i);
    });
    return best;
  }
  // Adresse kurz (suche._kurz): Host ohne „www.“ und Pfad
  function kurz(url) {
    let u;
    try { u = new URL(url); } catch (e) { return url; }
    let h = u.hostname || url;
    if (h.startsWith("www.")) h = h.slice(4);
    const pfad = u.pathname.replace(/\/+$/, "");
    return h + (pfad.length <= 40 ? pfad : pfad.slice(0, 39) + "…");
  }
  function hostVon(url) {
    try { const h = new URL(url).hostname; return h.startsWith("www.") ? h.slice(4) : h; } catch (e) { return url; }
  }
  // Sieht die Eingabe wie eine Adresse aus? (suche.als_url) Dann die https-Adresse, sonst null
  function alsUrl(anfrage) {
    let a = anfrage.trim();
    if (!a || a.indexOf(" ") >= 0) return null;
    if (a.indexOf("://") < 0) {
      const teil = a.split("/", 1)[0];
      if (teil.indexOf(".") < 0 || teil.startsWith(".") || teil.endsWith(".")) return null;
      a = "https://" + a;
    }
    let u;
    try { u = new URL(a); } catch (e) { return null; }
    if ((u.protocol !== "https:" && u.protocol !== "http:") || !u.hostname || u.username || u.password) return null;
    return u.href;
  }
  // Mitgelieferte App zu einer Adresse (apps.app_von): https, derselbe Host, Pfad darunter
  const WEB = APPS.filter((a) => a.url).map((a) => {
    const u = new URL(a.url);
    return [u.host.toLowerCase(), u.pathname.replace(/\/+$/, ""), a.name];
  });
  function appVon(url) {
    let u;
    try { u = new URL(url); } catch (e) { return null; }
    if (u.protocol !== "https:") return null;
    for (const [h, p, name] of WEB) {
      if (u.host.toLowerCase() === h && (!p || u.pathname === p || u.pathname.startsWith(p + "/"))) return name;
    }
    return null;
  }

  // Inhalt eines Fensters: {art: "app", app} (System-Kachel) oder {art: "web", url, app, suche}
  const inhaltApp = (a) => (a.url ? { art: "web", url: a.url, app: a.name } : { art: "app", app: a.name });
  const inhaltUrl = (url) => ({ art: "web", url: url, app: appVon(url) });
  const inhaltSuche = (text) => ({ art: "web", app: null, suche: text,
    url: "https://duckduckgo.com/?q=" + encodeURIComponent(text).replace(/%20/g, "+") });
  const titelVon = (i) => (i.art === "app" ? APP[i.app].titel : kurz(i.url));
  const leisteFarbe = (i) => (i.app && APP[i.app] ? APP[i.app].leiste : null);

  // --- Zustand ------------------------------------------------------------------------------------------------
  let naechsteId = 1;
  const Z = {
    b: 1280, h: 800, skala: 1,   // Bildschirm in Punkten
    layout: "halves",
    kacheln: [],                 // in Öffnungsreihenfolge: {id, slot, inhalt, verlauf, pos, dom}
    seite: 0,                    // sichtbarer Desktop
    fokus: null,                 // aktive Kachel
    suche: null,                 // offene Suche: {rect, feld, ueber, frei}
    vorlaeufig: null,            // Ansicht vor „+“ bzw. dem Teilen (core._vorlaeufig)
    vorAllein: null,             // Aufteilung vor „allein“ (core._vor_allein)
    plusHover: false,
  };
  const flaeche = () => [0, 0, Z.b, Z.h - LEISTE_H];
  const kachel = (id) => Z.kacheln.find((t) => t.id === id) || null;
  // Reihenfolge: Position, bei Gleichstand Öffnungsreihenfolge (core._reihe; sort ist stabil)
  const reihe = () => Z.kacheln.slice().sort((a, b) => a.slot - b.slot);
  const eintraege = () => reihe().map((t) => [t.id, t.slot]);

  // Positionen gültig machen (core._ordnen)
  function ordnen() {
    const r = reihe(), n = R.slotCount(Z.layout);
    if (r.length > n) { r.forEach((t, i) => { t.slot = i; }); return; }
    const belegt = new Set(), rest = [];
    r.forEach((t) => {
      if (t.slot >= 0 && t.slot < n && !belegt.has(t.slot)) belegt.add(t.slot); else rest.push(t);
    });
    const freie = [];
    for (let i = 0; i < n; i++) if (!belegt.has(i)) freie.push(i);
    rest.forEach((t, j) => { t.slot = freie[j]; });
  }
  const plan = () => R.anordnen(Z.layout, flaeche(), eintraege(), Z.seite, GAP);
  // Freie Felder des sichtbaren Desktops: nur, wenn alle auf einen passen (core._freie_felder)
  function freieFelder() {
    const [place, teile] = plan();
    if (teile.length !== 1) return [];
    const belegt = new Set(Object.keys(place).map((k) => place[k].slot));
    return R.slotRects(teile[0][0], flaeche(), GAP).map((r, i) => [i, r]).filter((f) => !belegt.has(f[0]));
  }
  // Fokus auf eine Kachel: ihr Desktop wird sichtbar (core._focus)
  function fokus(t) {
    Z.fokus = t ? t.id : null;
    if (!t) return;
    ordnen();
    Z.seite = plan()[0][t.id].seite;
  }
  function seiteZeigen(i) {
    ordnen();
    Z.seite = i;
    const [, teile, seite] = plan();
    Z.seite = seite;
    const erste = teile[seite][1][0];
    if (erste !== undefined) Z.fokus = reihe()[erste].id;
  }
  function seiteWechseln(schritt) {
    ordnen();
    const [, teile, seite] = plan();
    seiteZeigen(((seite + schritt) % teile.length + teile.length) % teile.length);
  }
  // Position für ein Feld des sichtbaren Desktops (core._feld_pos)
  function feldPos(feld) {
    ordnen();
    const [, teile, seite] = plan();
    if (teile.length === 1) return feld;
    return reihe()[teile[seite][1][feld]].slot;
  }

  // Ein Feld mehr, wenn keins frei ist und alle auf einen Desktop passen (core._wachsen)
  function wachsen() {
    if (freieFelder().length) return false;
    ordnen();
    const r = reihe();
    const g = R.gewachsen(Z.layout, r.map((t) => [t.id, t.slot]), flaeche(), GAP);
    if (g === null) return false;
    Z.layout = g[0];
    const felder = new Map(g[1]);
    r.forEach((t) => { t.slot = felder.get(t.id); });
    Z.vorAllein = null;
    return true;
  }
  // Ein Fenster weniger: Bleiben zwei oder mehr Felder frei, wird die Ansicht kleiner (core._schrumpfen, 21.12.)
  function schrumpfen() {
    if (Z.vorlaeufig) return false;
    ordnen();
    const r = reihe();
    if (Z.vorAllein !== null && Z.layout === "full") {
      const neu = R.gilt(Z.vorAllein) ? R.kleiner(Z.vorAllein, r.length, flaeche(), GAP) : null;
      if (neu !== null) Z.vorAllein = neu;
      return false;
    }
    const g = R.geschrumpft(Z.layout, r.map((t) => [t.id, t.slot]), flaeche(), GAP);
    if (g === null) return false;
    Z.layout = g[0];
    const felder = new Map(g[1]);
    r.forEach((t) => { t.slot = felder.get(t.id); });
    return true;
  }
  function merken(extra) {
    const r = reihe();
    return Object.assign({ layout: Z.layout, slots: new Map(r.map((t) => [t.id, t.slot])), vorAllein: Z.vorAllein }, extra);
  }
  // „+“: gleich so tun, als wäre das Fenster da; die Suche liegt im neuen Feld (core._vorlaeufig_wachsen)
  function vorlaeufigWachsen() {
    const vorher = merken();
    if (!wachsen()) return null;
    const belegt = new Set(Z.kacheln.map((t) => t.slot));
    let feld = 0;
    while (belegt.has(feld)) feld++;
    Z.vorlaeufig = Object.assign(vorher, { neu: Z.layout, feld: feld });
    return feld;
  }
  // Die Suche ist zu: Liegt im vorläufigen Feld kein Fenster, wird die Ansicht wie vorher (core._vorlaeufig_ende)
  function vorlaeufigEnde() {
    const v = Z.vorlaeufig;
    Z.vorlaeufig = null;
    if (!v || Z.layout !== v.neu) return;
    const r = reihe();
    if (r.length !== v.slots.size || r.some((t) => !v.slots.has(t.id) || t.slot === v.feld)) return;
    Z.layout = v.layout;
    r.forEach((t) => { t.slot = v.slots.get(t.id); });
    if (v.vorAllein !== null) Z.vorAllein = v.vorAllein;
  }
  // Feld an einer Kante teilen; die Fenster bleiben in ihren Feldern (core._teilen)
  function teilen(feld, kante) {
    vorlaeufigEnde();
    ordnen();
    const r = reihe();
    const t = R.teilen(Z.layout, feld, kante, flaeche(), GAP);
    if (t === null) return null;
    Z.vorlaeufig = merken({ neu: t[0], feld: t[2] });
    Z.layout = t[0];
    r.forEach((k) => { k.slot = t[1][k.slot]; });
    Z.vorAllein = null;
    return t[2];
  }
  // Wohin ein weiteres Fenster käme, wenn nichts frei ist und nichts wächst: aufs nächste Desktop (core._naechstes)
  function naechstesRect() {
    const [lay, ein] = R.naechstes(Z.layout, eintraege(), true, flaeche(), GAP);
    return R.anordnen(lay, flaeche(), ein, 0, GAP)[0][R.NEU].rect;
  }

  function neueKachel(inhalt, slot) {
    const t = { id: "k" + naechsteId++, slot: slot, inhalt: inhalt, verlauf: [inhalt], pos: 0, dom: null };
    Z.kacheln.push(t);
    ordnen();
    return t;
  }
  // Was die Suche öffnet (core._feld_aus_suche): ins Feld, über dem sie liegt; über der aktiven Kachel ersetzt es sie
  // wie ein Tab (mit Zurück); als neues Fenster (⇧↵, „+“) daneben, wenn nötig wächst die Ansicht.
  function oeffnenAusSuche(inhalt, frei) {
    const s = Z.suche;
    if (!s) return;
    let feld = null, ersetzt = null;
    if (s.feld !== null) {
      if (freieFelder().some((f) => f[0] === s.feld)) feld = s.feld;
    } else if (!(s.frei || frei) && s.ueber !== null) {
      ersetzt = kachel(s.ueber);
    }
    // Kein Feld und nichts ersetzt: das nächste freie; ist keins frei, wächst die Ansicht (core.open_tile, 3zj)
    if (feld === null && !ersetzt) wachsen();
    let t;
    if (ersetzt) {
      t = ersetzt;
      t.verlauf = t.verlauf.slice(0, t.pos + 1).concat([inhalt]);
      t.pos = t.verlauf.length - 1;
      t.inhalt = inhalt;
      if (t.dom) inhaltZeigen(t);
    } else {
      t = neueKachel(inhalt, feld !== null ? feldPos(feld) : ANS_ENDE);
    }
    fokus(t);
    sucheZu();               // das vorläufige Feld ist jetzt belegt: die Ansicht bleibt
    render();
    tastatur(t);
  }
  // Als neues Fenster ohne Suche (Zahnrad, Anleitung): wie ⇧↵
  function direktOeffnen(inhalt) {
    if (Z.suche) sucheZu();
    wachsen();
    const t = neueKachel(inhalt, ANS_ENDE);
    fokus(t);
    render();
    tastatur(t);
    return t;
  }
  function kachelZeigen(t) {
    if (Z.suche) sucheZu();
    fokus(t);
    render();
    tastatur(t);
  }
  function schliessen(t) {
    const i = Z.kacheln.indexOf(t);
    if (i < 0) return;
    if (Z.suche) sucheZu();
    Z.kacheln.splice(i, 1);
    if (t.dom) { t.dom.box.remove(); t.dom.griff.remove(); }
    const war = Z.fokus === t.id;
    if (war) Z.fokus = null;
    ordnen();
    const stelle = reihe().filter((k) => k.slot < t.slot).length;   // vor dem Schrumpfen gezählt (core._remove_tile)
    schrumpfen();
    const rest = reihe();
    if (war && rest.length) fokus(rest[Math.min(stelle, rest.length - 1)]);
    render();
  }
  // Kachel in ein Feld des sichtbaren Desktops; liegt dort eine, tauschen sie (core.move_tile)
  function verschieben(t, feld) {
    ordnen();
    const [, teile, seite] = plan();
    let ziel;
    if (teile.length === 1) ziel = feld;
    else {
      const pos = teile[seite][1];
      if (feld >= pos.length) return;
      ziel = reihe()[pos[feld]].slot;
    }
    if (ziel !== t.slot) {
      const andere = Z.kacheln.find((k) => k !== t && k.slot === ziel);
      if (andere) andere.slot = t.slot;
      t.slot = ziel;
    }
    fokus(t);
    render();
  }
  // Allein zeigen (Super+F, Doppelklick auf den Griff); noch einmal: die Aufteilung von vorher (core.allein)
  function allein(t) {
    if (Z.suche) sucheZu();
    fokus(t);
    const vorher = Z.vorAllein;
    Z.vorAllein = null;
    if (Z.layout === "full") {
      if (vorher === null || !R.gilt(vorher)) { render(); return; }
      Z.layout = vorher;
    } else {
      Z.vorAllein = Z.layout;
      Z.layout = "full";
    }
    fokus(t);
    render();
  }
  function setLayout(name) {
    if (!R.gilt(name)) return;
    if (Z.suche) sucheZu();
    Z.vorAllein = null;
    Z.layout = name;
    const t = kachel(Z.fokus);
    if (t) fokus(t); else Z.seite = 0;
    render();
  }

  // --- Bildschirm ---------------------------------------------------------------------------------------------
  const bildschirm = $("bildschirm"), raum = $("flaeche");
  function groesse() {
    const vw = window.innerWidth, vh = window.innerHeight;
    const s = Math.min(1, vw / MIN_B, vh / MIN_H);
    Z.skala = s;
    Z.b = Math.max(MIN_B, Math.round(vw / s));
    Z.h = Math.max(MIN_H, Math.round(vh / s));
    bildschirm.style.width = Z.b + "px";
    bildschirm.style.height = Z.h + "px";
    bildschirm.style.transform = s < 1 ? "scale(" + s + ")" : "";
  }
  const punkt = (ev) => [ev.clientX / Z.skala, ev.clientY / Z.skala];

  // --- Fenster ------------------------------------------------------------------------------------------------
  const SVG = {
    zurueck: ["M19 12H5M11 6l-6 6 6 6"],
    vor: ["M5 12h14M13 6l6 6-6 6"],
    neuladen: ["M19.2 12a7.2 7.2 0 1 1-2.1-5.1", "M19.4 4.6v4.2h-4.2"],
    zu: ["M6.5 6.5l11 11M17.5 6.5l-11 11"],
    schloss: ["M6.5 11h11v8.5h-11z", "M8.8 11V8.6a3.2 3.2 0 0 1 6.4 0V11"],
  };
  function knopf(titel, pfade, wenn) {
    const b = el("button", { type: "button", title: titel }, [symbol(pfade)]);
    b.setAttribute("aria-label", titel);
    b.addEventListener("click", wenn);
    return b;
  }
  function kachelDom(t) {
    const box = el("div", { className: "kachelbox" });
    box.dataset.id = t.id;
    const zurueck = knopf("Zurück", SVG.zurueck, () => blaettern(t, -1));
    const vor = knopf("Vor", SVG.vor, () => blaettern(t, 1));
    const neu = knopf("Neu laden", SVG.neuladen, () => inhaltZeigen(t));
    const domain = el("div", { className: "kopf-domain" });
    const zu = knopf("Schließen", SVG.zu, () => schliessen(t));
    zu.classList.add("zu");
    const kopf = el("div", { className: "kopf" }, [zurueck, vor, neu, domain, zu]);
    kopf.addEventListener("pointerenter", () => kopfHalten(t));
    kopf.addEventListener("pointerleave", (ev) => { if (ev.pointerType !== "touch") kopfSpaeter(t); });
    box.appendChild(kopf);
    box.addEventListener("pointerdown", () => kachelBeruehrt(t));
    raum.appendChild(box);
    t.dom = { box: box, kopf: kopf, zurueck: zurueck, vor: vor, domain: domain, inhalt: null, griff: null, timer: 0,
      lage: "" };
    t.dom.griff = griffDom(t);
    raum.appendChild(t.dom.griff);
    inhaltZeigen(t);
  }
  function inhaltZeigen(t) {
    const d = t.dom, i = t.inhalt;
    if (d.inhalt) d.inhalt.remove();
    let knoten;
    if (i.art === "app" && SEITEN[i.app]) {
      knoten = el("iframe", { title: APP[i.app].titel });
      knoten.src = SEITEN[i.app] + (i.anker ? "#" + i.anker : "");
      knoten.addEventListener("load", () => rahmenVerbinden(t, knoten));
    } else {
      knoten = platzhalter(i);
    }
    d.box.insertBefore(knoten, d.kopf);
    d.inhalt = knoten;
    d.zurueck.disabled = t.pos <= 0;
    d.vor.disabled = t.pos >= t.verlauf.length - 1;
    d.domain.replaceChildren();
    if (i.art === "web") {
      const s = symbol(SVG.schloss);
      s.classList.add("schloss");
      d.domain.append(s, hostVon(i.url));
    } else {
      d.domain.append(APP[i.app].titel);
    }
  }
  function blaettern(t, schritt) {
    const p = t.pos + schritt;
    if (p < 0 || p >= t.verlauf.length) return;
    t.pos = p;
    t.inhalt = t.verlauf[p];
    inhaltZeigen(t);
    fokus(t);
    render();
  }
  // Websites kommen nicht in die Demo: Platzhalter mit Name, Farbe und Adresse
  function platzhalter(i) {
    const a = i.app ? APP[i.app] : null;
    const sym = el("div", { className: "ph-sym" });
    if (i.suche !== undefined) sym.appendChild(el("span", { className: "lupe-w" }));
    else sym.textContent = a ? a.zeichen : (hostVon(i.url).charAt(0) || "?").toUpperCase();
    if (a) sym.style.setProperty("--f", a.farbe);
    const kinder = [sym, el("div", { className: "ph-titel" }, [i.suche !== undefined ? "Websuche" : a ? a.titel : hostVon(i.url)])];
    if (i.art === "web") kinder.push(el("div", { className: "ph-adresse" }, [kurz(i.url)]));
    kinder.push(el("div", { className: "ph-text" }, [
      i.suche !== undefined ? "DuckDuckGo: „" + i.suche + "“" : a ? a.beschreibung : "Website"]));
    kinder.push(el("div", { className: "ph-hinweis" }, [i.art === "web"
      ? "Im System läuft hier die Website in einem eigenen Fenster. Die Demo lädt keine fremden Seiten."
      : "Diese App gibt es nur im System, nicht in der Demo."]));
    return el("div", { className: i.art === "web" ? "platzhalter" : "platzhalter app" }, kinder);
  }
  // Eigene Seiten (Notizen, Rechner): Klicks darin setzen den Fokus, Strg+K und Esc wirken auch dort
  function rahmenVerbinden(t, rahmen) {
    try {
      const doc = rahmen.contentDocument;
      doc.addEventListener("pointerdown", () => { kopfleistenZu(null); kachelBeruehrt(t); }, true);
      doc.addEventListener("keydown", (ev) => tasten(ev, true), true);
    } catch (e) { /* andere Herkunft (etwa als Datei geöffnet): dann ohne */ }
  }
  function tastatur(t) {
    if (!t || !t.dom || !t.dom.inhalt || t.dom.inhalt.tagName !== "IFRAME") return;
    const f = t.dom.inhalt;
    setTimeout(() => { try { f.focus(); } catch (e) { /* egal */ } }, 0);
  }
  function kachelBeruehrt(t) {
    let neu = false;
    if (Z.suche) { sucheZu(); neu = true; }
    if (menueOffen()) menueZu();
    if (Z.fokus !== t.id && Z.kacheln.indexOf(t) >= 0) { fokus(t); neu = true; }
    if (neu) render();
  }

  // Kopfleiste: Griff über der Kachel; ruht der Zeiger darauf, kommt sie und bleibt, solange er dort oder auf ihr ist
  function kopfHalten(t) { clearTimeout(t.dom.timer); t.dom.box.classList.add("kopf-an"); }
  function kopfSpaeter(t) {
    clearTimeout(t.dom.timer);
    t.dom.timer = setTimeout(() => t.dom.box.classList.remove("kopf-an"), KOPF_BLEIBT);
  }
  function kopfZu(t) {
    clearTimeout(t.dom.timer);
    t.dom.box.classList.remove("kopf-an");
    t.dom.griff.classList.remove("an");
  }
  // Ein Druck anderswo (auch in ein Fenster, etwa mit dem Finger, der kein Verlassen kennt) schließt Kopfleisten
  function kopfleistenZu(ziel) {
    Z.kacheln.forEach((t) => {
      if (t.dom && !(ziel && (t.dom.kopf.contains(ziel) || t.dom.griff.contains(ziel)))) kopfZu(t);
    });
  }
  let zug = null;      // laufendes Ziehen: {art: "griff"|"plus", ...}
  function griffDom(t) {
    const g = el("div", { className: "griff", title: "Ziehen: verschieben · Doppelklick: allein" });
    g.addEventListener("pointerenter", () => {
      g.classList.add("an");
      clearTimeout(t.dom.timer);
      t.dom.timer = setTimeout(() => kopfHalten(t), KOPF_WARTEN);
    });
    g.addEventListener("pointerleave", (ev) => {
      if (ev.pointerType === "touch") return;      // Finger: bleibt bis zum nächsten Druck daneben
      g.classList.remove("an");
      kopfSpaeter(t);
    });
    g.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0) return;
      if (Z.suche) { sucheZu(); render(); }
      if (menueOffen()) menueZu();
      g.setPointerCapture(ev.pointerId);
      zug = { art: "griff", t: t, griff: g, start: [ev.clientX, ev.clientY], laeuft: false, feld: null };
    });
    g.addEventListener("pointermove", (ev) => {
      if (!zug || zug.griff !== g) return;
      if (!zug.laeuft) {
        if (Math.hypot(ev.clientX - zug.start[0], ev.clientY - zug.start[1]) < ZUG) return;
        zug.laeuft = true;
        t.dom.box.classList.remove("kopf-an");
        t.dom.box.classList.add("quelle");
        document.body.classList.add("ziehen");
      }
      const [x, y] = punkt(ev);
      zug.feld = feldUnter(x, y);
      zielZeigen(zug.feld === null || zug.feld[0] === plan()[0][t.id].slot ? null : zug.feld[1], "tausch");
    });
    g.addEventListener("pointerup", (ev) => {
      if (!zug || zug.griff !== g) return;
      const z = zug;
      zugEnde();
      if (z.laeuft && z.feld !== null) verschieben(t, z.feld[0]);
      else if (!z.laeuft && ev.pointerType !== "mouse") kopfHalten(t);   // Tippen (ohne Zeiger): Kopfleiste zeigen
    });
    g.addEventListener("pointercancel", zugEnde);
    g.addEventListener("dblclick", () => allein(t));
    return g;
  }
  // Feld des sichtbaren Desktops unter dem Punkt: [Feld, Rechteck] oder null
  function feldUnter(x, y) {
    const [place, teile, seite] = plan();
    const rects = R.slotRects(teile[seite][0], flaeche(), GAP);
    for (let i = 0; i < rects.length; i++) if (drin(rects[i], x, y)) return [i, rects[i]];
    return null;
  }
  const zielEl = el("div", { className: "ziel" });
  zielEl.hidden = true;
  function zielZeigen(r, art) {
    if (!r) { zielEl.hidden = true; return; }
    zielEl.className = "ziel " + art;
    zielEl.replaceChildren();
    rechteck(zielEl, r);
    const d = Math.min(KREIS, r[2] - 16, r[3] - 16);
    if (art === "neu" && d >= 24) {
      const k = el("span", { className: "kreis" });
      k.style.setProperty("--d", d + "px");
      zielEl.appendChild(k);
    }
    zielEl.hidden = false;
  }
  function zugEnde() {
    if (!zug) return;
    if (zug.art === "griff") zug.t.dom.box.classList.remove("quelle");
    if (zug.art === "plus") $("fenster").classList.remove("zieht");
    zug = null;
    zielZeigen(null);
    document.body.classList.remove("ziehen");
  }

  // --- Zeichnen -----------------------------------------------------------------------------------------------
  const ring = el("div", { id: "ring" });
  ring.hidden = true;
  let extras = [];     // freie Felder: bei jedem Zeichnen neu
  function render() {
    ordnen();
    const v = Z.vorlaeufig;
    R.ansichtenBehalten([Z.layout, Z.vorAllein, v && v.layout, v && v.neu].filter(Boolean));
    const [place, teile, seite] = plan();
    Z.seite = seite;
    extras.forEach((e) => e.remove());
    extras = [];
    let sichtbar = 0;
    Z.kacheln.forEach((t) => {
      if (!t.dom) kachelDom(t);
      const p = place[t.id];
      t.dom.box.hidden = t.dom.griff.hidden = !p.visible;
      if (!p.visible) { t.dom.box.classList.remove("kopf-an"); return; }
      sichtbar++;
      // Ein Fenster, das woanders hinkommt, verliert seine Kopfleiste (der Zeiger ist nicht mehr auf ihm)
      const lage = p.rect.join(",");
      if (t.dom.lage && t.dom.lage !== lage) kopfZu(t);
      t.dom.lage = lage;
      rechteck(t.dom.box, p.rect);
      rechteck(t.dom.griff, [p.rect[0], p.rect[1] - GAP, p.rect[2], GAP]);
    });
    // Freie Felder: feiner Rand, Kreis mit Plus; ein Klick öffnet dort die Suche (core.plus_klick)
    freieFelder().forEach(([feld, r]) => {
      if (Z.suche && Z.suche.feld === feld) return;
      const b = el("button", { type: "button", className: "frei", title: "Hier ein Fenster öffnen" });
      b.setAttribute("aria-label", "Freies Feld: hier ein Fenster öffnen");
      rechteck(b, r);
      const d = Math.min(KREIS, r[2] - 16, r[3] - 16);
      if (d >= 24) {
        const k = el("span", { className: "kreis" });
        k.style.setProperty("--d", d + "px");
        b.appendChild(k);
      }
      b.addEventListener("click", () => freiesFeld(r));
      raum.appendChild(b);
      extras.push(b);
    });
    // Fokusrahmen nur bei mehr als einem sichtbaren Fenster und ohne Suche
    const ft = kachel(Z.fokus);
    if (ft && place[ft.id].visible && sichtbar > 1 && !Z.suche) {
      const r = place[ft.id].rect;
      rechteck(ring, [r[0] - RING, r[1] - RING, r[2] + 2 * RING, r[3] + 2 * RING]);
      ring.hidden = false;
    } else {
      ring.hidden = true;
    }
    sucheLegen();
    leisteZeichnen();
  }

  // Klick auf ein freies Feld (core.plus_klick). Ist die Suche offen, schließt sie zuerst; danach zählt das Feld, das
  // jetzt an dieser Stelle frei ist (die Ansicht kann wieder wie vorher sein).
  function freiesFeld(r) {
    if (Z.suche) { sucheZu(); render(); }
    const x = r[0] + r[2] / 2, y = r[1] + r[3] / 2;
    const f = freieFelder().find((g) => drin(g[1], x, y));
    if (f) sucheZeigen(f[1], { feld: f[0] });
  }

  // --- Suche --------------------------------------------------------------------------------------------------
  const q = el("input", { id: "q", type: "text", spellcheck: false, autocomplete: "off" });
  q.setAttribute("aria-label", "Suche");
  q.setAttribute("aria-controls", "liste");
  const appsBox = el("div", { id: "apps" });
  appsBox.setAttribute("role", "group");
  appsBox.setAttribute("aria-label", "Apps");
  const liste = el("ul", { id: "liste" });
  liste.setAttribute("role", "listbox");
  liste.setAttribute("aria-label", "Vorschläge");
  const fussEnter = el("span", {}, ["↵ öffnen"]), fussShift = el("span", {}, ["⇧↵ als neues Fenster"]);
  const fuss = el("div", { id: "fuss" }, [el("span", {}, ["↑↓ auswählen"]), fussEnter, fussShift, el("span", {}, ["esc schließen"])]);
  const karte = el("div", { id: "karte" }, [el("div", { id: "kopf-suche" }, [el("span", { id: "lupe" }), q]), appsBox, liste, fuss]);
  karte.setAttribute("role", "dialog");
  karte.setAttribute("aria-label", "Suche");
  const grund = el("div", { className: "suche-grund" }, [karte]);
  const sucheEl = el("div", { id: "suche" }, [grund]);
  sucheEl.hidden = true;
  grund.addEventListener("pointerdown", (ev) => { if (ev.target === grund) { sucheZu(); render(); } });
  let items = [], sel = 0;

  // Suche über einem Feld; zu klein (unter SUCHE_MIN): über der ganzen Fläche (core._suche_zeigen)
  function sucheZeigen(rect, ziel) {
    if (menueOffen()) menueZu();
    const gross = rect[2] >= SUCHE_MIN[0] && rect[3] >= SUCHE_MIN[1];
    Z.suche = { rect: gross ? rect : flaeche(), feld: ziel.feld === undefined ? null : ziel.feld,
      ueber: ziel.ueber === undefined ? null : ziel.ueber, frei: !!ziel.frei };
    q.value = "";
    render();
    const b = Z.suche.rect[2];
    q.placeholder = Z.suche.frei ? (b < 480 ? "Neues Fenster: suchen …" : "Neues Fenster: suchen oder Adresse eingeben …")
      : (b < 400 ? "Suchen oder Adresse …" : "Suchen, Adresse eingeben oder Befehl …");
    fussEnter.textContent = Z.suche.frei ? "↵ als neues Fenster öffnen" : "↵ öffnen";
    fussShift.hidden = Z.suche.frei;
    laden();
    karte.classList.remove("auf");
    void karte.offsetWidth;          // Animation neu starten
    karte.classList.add("auf");
    q.focus();
  }
  function sucheZu() {
    if (!Z.suche) return;
    Z.suche = null;
    vorlaeufigEnde();
    if (document.activeElement === q) q.blur();
  }
  function sucheLegen() {
    if (!Z.suche) { sucheEl.hidden = true; return; }
    rechteck(sucheEl, Z.suche.rect);
    sucheEl.hidden = false;
  }
  // Ohne Ausgabe der Seite: über der aktiven Kachel (ersetzt sie), sonst über dem ersten freien Feld
  function sucheUmschalten() {
    if (Z.suche) { sucheZu(); render(); return; }
    const t = kachel(Z.fokus), place = plan()[0];
    if (t && place[t.id].visible) { sucheZeigen(place[t.id].rect, { ueber: t.id }); return; }
    const frei = freieFelder();
    if (frei.length) sucheZeigen(frei[0][1], { feld: frei[0][0] });
    else sucheZeigen(naechstesRect(), { frei: true });
  }
  // „+“ und Super+N: ein weiteres Fenster (core.neues_fenster)
  function neuesFenster() {
    let frei = freieFelder();
    const v = Z.vorlaeufig;
    if (v && Z.suche) {
      const gleich = frei.filter((f) => f[0] === v.feld);
      if (gleich.length) frei = gleich;
    }
    if (!frei.length) {
      const feld = vorlaeufigWachsen();
      frei = feld !== null ? freieFelder().filter((f) => f[0] === feld) : [];
    }
    if (frei.length) sucheZeigen(frei[0][1], { feld: frei[0][0], frei: true });
    else sucheZeigen(naechstesRect(), { frei: true });
  }

  const SYSTEM = R.LAYOUT_NAMES.map((name) => ["Aufteilung: " + LAYOUT_TITEL[name], "layout aufteilung raster anordnung " + name,
    () => setLayout(name)]).concat([
    ["Aktives Fenster schließen", "fenster kachel schliessen zu beenden", () => { const t = kachel(Z.fokus); if (t) schliessen(t); }],
    ["Nächster Desktop", "desktop seite weiter naechster wechseln tab bildschirm", () => { seiteWechseln(1); render(); }],
    ["Voriger Desktop", "desktop seite zurueck voriger wechseln tab bildschirm", () => { seiteWechseln(-1); render(); }],
  ]);
  // Vorschläge wie suche.vorschlaege, nur mit dem, was es in der Demo gibt
  function vorschlaege(anfrage) {
    const qn = norm(anfrage.slice(0, 256)), treffer = [];
    const add = (p, rang, e) => { if (p > 0) treffer.push([p, rang, treffer.length, e]); };
    const url = alsUrl(anfrage);
    if (url) {
      treffer.push([100, 0, 0, { art: "adresse", titel: "Öffnen: " + kurz(url), detail: url,
        tun: (frei) => oeffnenAusSuche(inhaltUrl(url), frei) }]);
    }
    Z.kacheln.forEach((t) => {
      const titel = titelVon(t.inhalt), stich = t.inhalt.art === "web" ? t.inhalt.url : t.inhalt.app;
      add(punkte(qn, titel, stich), 1, { art: "kachel", titel: titel,
        detail: "Offenes Fenster" + (t.id === Z.fokus ? " (aktiv)" : ""), tun: () => kachelZeigen(t) });
    });
    if (qn) {
      APPS.forEach((a) => add(punkte(qn, a.titel, a.stichwoerter || ""), 1, { art: "app", titel: a.titel,
        detail: "App · " + a.beschreibung, hinweis: a.hinweis, tun: (frei) => oeffnenAusSuche(inhaltApp(a), frei) }));
    }
    SYSTEM.forEach(([titel, stich, tun]) => add(qn ? punkte(qn, titel, stich) : 0, 4,
      { art: "system", titel: titel, detail: "Systembefehl", tun: () => { sucheZu(); tun(); } }));
    treffer.sort((a, b) => (b[0] - a[0]) || (a[1] - b[1]) || (a[2] - b[2]));
    const leer = !anfrage.trim();
    const out = treffer.map((t) => t[3]).slice(0, leer ? MAX_TREFFER : MAX_TREFFER - 1);
    // Ohne Eingabe und ohne Treffer keine Erklärzeile, wie im System seit 3zf: Sie sah aus wie ein Treffer, den Enter
    // nicht ausführte. Das Feld sagt selbst, was man eintippen kann.
    if (!leer) {
      const text = anfrage.trim();
      out.push({ art: "web", titel: "Im Web suchen: " + text, detail: "DuckDuckGo",
        tun: (frei) => oeffnenAusSuche(inhaltSuche(text), frei) });
    }
    return out;
  }
  function laden() {
    items = vorschlaege(q.value);
    sel = 0;
    listeZeichnen();
    appsZeichnen(!q.value.trim());
  }
  function listeZeichnen() {
    liste.replaceChildren();
    items.forEach((it, i) => {
      const txt = [el("div", { className: "t" }, [it.titel]), el("div", { className: "d" }, [it.detail || ""])];
      if (it.hinweis) txt.push(el("div", { className: "h" }, [it.hinweis]));
      const li = el("li", { className: "v " + it.art, id: "v" + i }, [
        el("span", { className: "ic" }, [it.art === "web" ? el("span", { className: "lupe-w" }) : (ICON[it.art] || "•")]),
        el("span", { className: "txt" }, txt)]);
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", i === sel ? "true" : "false");
      li.addEventListener("mousemove", () => { if (sel !== i) { sel = i; markieren(); } });
      li.addEventListener("click", (ev) => { sel = i; ausfuehren(ev.shiftKey); });
      liste.appendChild(li);
    });
    q.setAttribute("aria-activedescendant", items.length ? "v" + sel : "");
  }
  let appsGezeigt = false;
  function appsZeichnen(zeigen) {
    if (zeigen === appsGezeigt) return;
    appsGezeigt = zeigen;
    appsBox.replaceChildren();
    if (!zeigen) return;
    APPS.forEach((a) => {
      const sym = el("span", { className: "sym" }, [a.zeichen]);
      sym.style.background = a.farbe;
      const b = el("button", { type: "button", className: "rasterapp",
        title: a.hinweis ? a.beschreibung + " – " + a.hinweis : a.beschreibung }, [sym, el("span", { className: "n" }, [a.titel])]);
      b.addEventListener("click", (ev) => oeffnenAusSuche(inhaltApp(a), ev.shiftKey));
      appsBox.appendChild(b);
    });
  }
  function markieren() {
    Array.from(liste.children).forEach((li, i) => li.setAttribute("aria-selected", i === sel ? "true" : "false"));
    const cur = liste.children[sel];
    if (cur) cur.scrollIntoView({ block: "nearest" });
    q.setAttribute("aria-activedescendant", items.length ? "v" + sel : "");
  }
  function ausfuehren(frei) {
    const it = items[sel];
    if (!it || !it.tun) return;
    it.tun(frei);
    render();
  }
  q.addEventListener("input", laden);
  q.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowDown") { sel = Math.min(sel + 1, items.length - 1); markieren(); ev.preventDefault(); }
    else if (ev.key === "ArrowUp") { sel = Math.max(sel - 1, 0); markieren(); ev.preventDefault(); }
    else if (ev.key === "Enter") { ausfuehren(ev.shiftKey); ev.preventDefault(); }
    else if (ev.key === "Escape") { sucheZu(); render(); tastatur(kachel(Z.fokus)); ev.preventDefault(); ev.stopPropagation(); }
  });

  // --- Leiste -------------------------------------------------------------------------------------------------
  const dock = $("dock"), desktops = $("desktops"), plusKnopf = $("fenster");
  // Desktops im Kleinen: je Desktop ein Bild seiner Aufteilung, jedes Fenster ein Feld in der Farbe seiner App.
  // Zeigt der Zeiger auf „+“: das kommende Feld gestrichelt; käme ein Desktop dazu, ist es „+“ selbst.
  function leisteZeichnen() {
    const a = flaeche();
    dock.style.setProperty("--mini-b", Math.max(24, Math.round(28 * a[2] / a[3])) + "px");
    let lay = Z.layout, ein = eintraege(), seite = Z.seite, neuSeite = -1;
    const [, teileJetzt] = plan();
    plusKnopf.classList.remove("kommt");
    if (Z.plusHover && !zug && !Z.suche) {
      const n = R.naechstes(Z.layout, ein, true, a, GAP);
      const vorschau = R.anordnen(n[0], a, n[1], 0, GAP);
      neuSeite = vorschau[0][R.NEU].seite;
      if (neuSeite >= teileJetzt.length) plusKnopf.classList.add("kommt");
      else { lay = n[0]; ein = n[1]; seite = neuSeite; }
    }
    const [place, teile, sicht] = R.anordnen(lay, a, ein, seite, GAP);
    desktops.replaceChildren();
    teile.forEach(([l, positionen], i) => {
      const mini = el("div", { className: "mini" + (i === sicht ? " sichtbar" : "") });
      mini.title = "Desktop " + (i + 1) + " · " + (LAYOUT_TITEL[l] || "eigene Aufteilung") + " (Rechtsklick: Aufteilung wählen)";
      const belegt = {};
      positionen.forEach((p) => { belegt[place[ein[p][0]].slot] = ein[p][0]; });
      R.bruchteile(l).forEach(([x0, y0, x1, y1], feld) => {
        const id = belegt[feld];
        const b = el("button", { type: "button", className: "feld" });
        b.style.left = x0 * 100 + "%";
        b.style.top = y0 * 100 + "%";
        b.style.width = (x1 - x0) * 100 + "%";
        b.style.height = (y1 - y0) * 100 + "%";
        if (id === R.NEU) {
          b.classList.add("neu");
          b.tabIndex = -1;
        } else if (id !== undefined) {
          const t = kachel(id), f = leisteFarbe(t.inhalt);
          b.dataset.kachel = id;
          b.title = titelVon(t.inhalt);
          if (f) { b.classList.add("farbig"); b.style.setProperty("--f", f); }
          if (id === Z.fokus) b.classList.add("aktiv");
          b.addEventListener("click", (ev) => { ev.stopPropagation(); if (b.isConnected) kachelZeigen(t); });
        } else {
          b.classList.add("frei-mini");
          b.title = "Freies Feld";
          b.addEventListener("click", (ev) => {
            ev.stopPropagation();
            const r = freieFelder().find((f) => f[0] === feld);
            if (b.isConnected && r) freiesFeld(r[1]);
          });
        }
        mini.appendChild(b);
      });
      mini.addEventListener("click", () => { if (Z.suche) sucheZu(); seiteZeigen(i); render(); });
      mini.addEventListener("contextmenu", (ev) => { ev.preventDefault(); menueAuf(); });
      desktops.appendChild(mini);
    });
  }
  // „+“: Klick = neues Fenster; ziehen auf ein Fenster teilt dessen Feld, auf ein freies Feld öffnet dort die Suche
  let plusGezogen = false;
  plusKnopf.addEventListener("pointerenter", () => { Z.plusHover = true; leisteZeichnen(); });
  plusKnopf.addEventListener("pointerleave", () => { Z.plusHover = false; leisteZeichnen(); });
  plusKnopf.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0) return;
    plusKnopf.setPointerCapture(ev.pointerId);
    zug = { art: "plus", start: [ev.clientX, ev.clientY], laeuft: false, ziel: null };
  });
  plusKnopf.addEventListener("pointermove", (ev) => {
    if (!zug || zug.art !== "plus") return;
    if (!zug.laeuft) {
      if (Math.hypot(ev.clientX - zug.start[0], ev.clientY - zug.start[1]) < ZUG) return;
      zug.laeuft = true;
      if (menueOffen()) menueZu();
      if (Z.suche) { sucheZu(); render(); }     // core.plus_ziehen: eine offene Suche schließt
      plusKnopf.classList.add("zieht");
      document.body.classList.add("ziehen");
      leisteZeichnen();
    }
    const [x, y] = punkt(ev);
    zug.ziel = plusZiel(x, y);
    zielZeigen(zug.ziel && zug.ziel.rect, "neu");
  });
  plusKnopf.addEventListener("pointerup", (ev) => {
    if (!zug || zug.art !== "plus") return;
    const z = zug;
    zugEnde();
    if (!z.laeuft) return;                       // Klick: siehe click
    plusGezogen = true;
    setTimeout(() => { plusGezogen = false; }, 0);
    const [x, y] = punkt(ev);
    plusAblegen(x, y);
    leisteZeichnen();
  });
  plusKnopf.addEventListener("pointercancel", zugEnde);
  plusKnopf.addEventListener("click", () => {
    if (plusGezogen) return;
    if (menueOffen()) menueZu();
    neuesFenster();
  });
  // Wohin käme ein neues Fenster, wenn „+“ hier losgelassen wird? (core._plus_ziel)
  function plusZiel(x, y) {
    for (const [feld, r] of freieFelder()) if (drin(r, x, y)) return { feld: feld, kante: null, rect: r };
    const [place, teile] = plan();
    if (teile.length !== 1) return null;
    for (const t of reihe()) {
      const p = place[t.id];
      if (p.visible && drin(p.rect, x, y)) {
        const z = R.teilZiel(Z.layout, p.slot, x, y, flaeche(), GAP);
        return z === null ? null : { feld: p.slot, kante: z[0], rect: z[1] };
      }
    }
    return null;
  }
  // „+“ losgelassen (core.plus_ablegen): freies Feld → Suche dort; Fenster → Feld geteilt, Suche im neuen
  function plusAblegen(x, y) {
    const z = plusZiel(x, y);
    if (z === null) return;
    let feld = z.feld;
    if (z.kante !== null) {
      feld = teilen(feld, z.kante);
      if (feld === null) return;
    }
    const r = freieFelder().find((f) => f[0] === feld);
    if (!r) { vorlaeufigEnde(); render(); return; }
    sucheZeigen(r[1], { feld: feld, frei: true });
  }

  // Aufteilung wählen (Rechtsklick auf die Desktops): Symbole in den Farben der Fenster, wie sie dann lägen
  let menue = null;
  const menueOffen = () => menue !== null;
  function menueAuf() {
    menueZu();
    if (Z.suche) { sucheZu(); render(); }
    menue = el("div", { className: "layout-wahl" });
    menue.setAttribute("role", "group");
    menue.setAttribute("aria-label", "Aufteilung");
    R.LAYOUT_NAMES.forEach((name) => {
      const b = el("button", { type: "button", title: LAYOUT_TITEL[name] });
      b.setAttribute("aria-label", LAYOUT_TITEL[name]);
      b.setAttribute("aria-pressed", String(Z.layout === name));
      const ikon = el("span", { className: "ikon" });
      const belegung = R.felderVorschau(name, eintraege(), Z.fokus);
      R.bruchteile(name).forEach(([x0, y0, x1, y1], i) => {
        const f = el("i");
        f.style.left = x0 * 100 + "%";
        f.style.top = y0 * 100 + "%";
        f.style.width = (x1 - x0) * 100 + "%";
        f.style.height = (y1 - y0) * 100 + "%";
        const t = belegung[i] === null ? null : kachel(belegung[i]);
        const farbe = t ? leisteFarbe(t.inhalt) : null;
        if (!t) f.className = "frei-ikon";
        else if (farbe) { f.className = "app"; f.style.setProperty("--f", farbe); }
        ikon.appendChild(f);
      });
      b.appendChild(ikon);
      b.addEventListener("click", () => { menueZu(); setLayout(name); });
      menue.appendChild(b);
    });
    $("z-links").appendChild(menue);
    const erster = menue.querySelector('[aria-pressed="true"]') || menue.firstChild;
    erster.focus();
  }
  function menueZu() {
    if (menue) { menue.remove(); menue = null; }
  }

  // Ton (nur das Symbol), Uhr, Zahnrad, über die Demo
  $("ton").addEventListener("click", () => {
    const b = $("ton");
    b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true"));
  });
  function uhr() {
    const d = new Date();
    $("uhr-zeit").textContent = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    $("uhr-datum").textContent = d.toLocaleDateString("de-DE", { weekday: "short", day: "numeric", month: "short" });
  }
  function appZeigenOderOeffnen(name, anker) {
    const t = Z.kacheln.find((k) => k.inhalt.art === "app" && k.inhalt.app === name);
    if (!t) return direktOeffnen({ art: "app", app: name, anker: anker });
    if (anker) {
      t.inhalt = Object.assign({}, t.inhalt, { anker: anker });
      t.verlauf[t.pos] = t.inhalt;
      const f = t.dom && t.dom.inhalt;
      if (f && f.tagName === "IFRAME") {
        try { f.contentWindow.location.hash = anker; } catch (e) { inhaltZeigen(t); }
      }
    }
    kachelZeigen(t);
    return t;
  }
  $("einst").addEventListener("click", () => appZeigenOderOeffnen("einstellungen"));
  const demoMenue = $("demo-menue"), demoKnopf = $("demo-knopf");
  function demoMenueZeigen(an) {
    demoMenue.hidden = !an;
    demoKnopf.setAttribute("aria-expanded", String(an));
  }
  demoKnopf.addEventListener("click", () => demoMenueZeigen(demoMenue.hidden));
  $("demo-anleitung").addEventListener("click", () => {
    demoMenueZeigen(false);
    appZeigenOderOeffnen("notizen", "willkommen");
  });

  // --- Eingaben -----------------------------------------------------------------------------------------------
  // Klick daneben schließt Suche und Menüs
  document.addEventListener("pointerdown", (ev) => {
    const ziel = ev.target;
    if (menue && !menue.contains(ziel)) menueZu();
    if (!demoMenue.hidden && !$("demo").contains(ziel)) demoMenueZeigen(false);
    kopfleistenZu(ziel);
    const eigen = ziel.closest ? ziel.closest(".kachelbox, .griff, .frei, #leiste, #suche") : null;
    if (Z.suche && !eigen) {
      sucheZu();
      render();
    }
  }, true);
  // Strg+K (am Mac ⌘K): Suche über dem aktiven Fenster; Esc bricht Ziehen ab und schließt Menüs und Suche.
  // Die Windows-Taste kommt im Browser oft nicht an (das Betriebssystem nimmt sie), deshalb Strg+K.
  function tasten(ev, ausRahmen) {
    if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && (ev.key === "k" || ev.key === "K")) {
      ev.preventDefault();
      ev.stopPropagation();
      if (zug) return;
      sucheUmschalten();
      return;
    }
    if (ev.key !== "Escape") return;
    if (zug) {
      ev.preventDefault();
      ev.stopPropagation();
      if (zug.art === "plus") leisteZeichnen();
      zugEnde();
      return;
    }
    if (ausRahmen) return;           // Esc in einer App gehört der App (der Rechner löscht damit)
    if (menue) { menueZu(); ev.preventDefault(); return; }
    if (!demoMenue.hidden) { demoMenueZeigen(false); ev.preventDefault(); return; }
    if (Z.suche) { sucheZu(); render(); tastatur(kachel(Z.fokus)); ev.preventDefault(); }
  }
  document.addEventListener("keydown", (ev) => tasten(ev, false));
  window.addEventListener("resize", () => {
    groesse();
    if (Z.suche) sucheZu();
    zugEnde();
    menueZu();
    render();
  });

  // --- Start: Notizen mit der Anleitung und der Rechner nebeneinander -------------------------------------------
  raum.appendChild(ring);
  raum.appendChild(zielEl);
  raum.appendChild(sucheEl);
  groesse();
  const start = neueKachel({ art: "app", app: "notizen", anker: "willkommen" }, 0);
  neueKachel({ art: "app", app: "rechner" }, 1);
  fokus(start);
  render();
  uhr();
  setInterval(uhr, 10000);
})();
