"use strict";
// Dateien-Kachel (F6). Eigenes Token (Rolle "dateien"): Liste/Vorschau lesen und nur die Befehle
// ordner.anlegen, datei.umbenennen, datei.verschieben, datei.loeschen, datei.wiederherstellen und datei.oeffnen
// (Ansicht in einer eigenen Kachel, 7.12.).
// Namen und Pfade prüft der Daemon. Alles wird mit textContent gesetzt, nie als HTML.
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/dateien");   // Token aus der Adresse entfernen
  const $ = (id) => document.getElementById(id);
  const KORB = "\u0000korb";                    // Kennung der Papierkorb-Ansicht (kein gültiger Ordnername)

  let daten = { ordner: [], dateien: [], papierkorb: [], eingang: "Eingang", version: -1 };
  let ordner = null;          // aktueller Ordner oder KORB
  let auswahl = null;         // Schlüssel "ordner/name" bzw. Papierkorb-Kennung
  let sortierung = "datum";   // oder "name"
  let letzteAuswahl = null;   // zuletzt von der Suche gemeldete Auswahl
  let vorschauKey = "";
  let blobUrl = null;
  // Diese Typen lassen sich öffnen: Ansicht oder eine App (Standard-Öffner); die Liste kommt mit den Daten
  // (daten.oeffnen), bis dahin die Typen der Ansicht. Der Daemon prüft selbst.
  const ANSICHT_TYPEN = ["bild", "text", "pdf"];
  const kannOeffnen = (d) => (daten.oeffnen || ANSICHT_TYPEN).includes(d.typ);
  const DOPPEL_MS = 450;
  let letzterKlick = { key: "", zeit: 0 };
  // Nach dem Öffnen zeigt eine schmale Kachel wieder die Liste (die Datei liegt ja daneben in ihrer Ansicht); die
  // Auswahl bleibt markiert. Erst die nächste Wahl zeigt wieder die Vorschau. Breit ändert sich nichts.
  let nurListe = false;
  let zug = null;             // Ziehen auf einen Ordner: { d, x, y, id, geist, ziel } (unten)
  let nachZug = false;        // Daten kamen während des Zugs: danach zeichnen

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
    const ctype = r.headers.get("Content-Type") || "";
    if (!ctype.startsWith("application/json")) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.blob();
    }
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
    try { await f(); if (ok) melden(ok); } catch (e) { melden(e.message); }
  }

  // --- Anzeige-Helfer --------------------------------------------------------
  function kuerzel(name) {
    const i = name.lastIndexOf(".");
    return i > 0 ? name.slice(i + 1, i + 5).toUpperCase() : "";
  }
  function typSymbol(d) {
    return el("span", { className: "typ " + d.typ }, [kuerzel(d.name) || "•"]);
  }
  function datum(sek) {
    const d = new Date(sek * 1000), jetzt = new Date();
    const zeit = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    const tag = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
    const diff = Math.round((tag(jetzt) - tag(d)) / 86400000);
    if (diff === 0) return "Heute " + zeit;
    if (diff === 1) return "Gestern " + zeit;
    return d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });
  }
  function groesse(b) {
    if (b < 1000) return b + " B";
    if (b < 1e6) return (b / 1e3).toFixed(b < 1e4 ? 1 : 0).replace(".", ",") + " KB";
    if (b < 1e9) return (b / 1e6).toFixed(1).replace(".", ",") + " MB";
    return (b / 1e9).toFixed(1).replace(".", ",") + " GB";
  }
  const schluessel = (d) => d.kennung || d.ordner + "/" + d.name;

  // --- Ordner ------------------------------------------------------------------
  function renderOrdner() {
    const ul = $("ordner"), wahl = $("ordner-wahl");
    ul.replaceChildren();
    wahl.replaceChildren();
    const zahl = {};
    daten.dateien.forEach((d) => { zahl[d.ordner] = (zahl[d.ordner] || 0) + 1; });
    const eintrag = (wert, titel, cls, n) => {
      const li = el("li", { className: cls, tabIndex: 0 },
        [el("span", { className: "sym" }), el("span", { className: "n" }, [titel]),
         el("span", { className: "zahl" }, [n ? String(n) : ""])]);
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", String(wert === ordner));
      li.dataset.ordner = wert === KORB ? "papierkorb" : wert;
      if (wert === KORB) li.dataset.korb = "1";      // Ziel beim Ziehen (ein Ordner darf auch "papierkorb" heißen)
      li.addEventListener("click", () => wechseln(wert));
      li.addEventListener("keydown", (e) => { if (e.key === "Enter") wechseln(wert); });
      ul.appendChild(li);
      const o = el("option", { value: wert }, [titel]);
      o.selected = wert === ordner;
      wahl.appendChild(o);
    };
    daten.ordner.forEach((o) => eintrag(o, o, o === daten.eingang ? "eingang" : "", zahl[o]));
    ul.appendChild(el("li", { className: "trenner" }));
    eintrag(KORB, "Papierkorb", "korb", daten.papierkorb.length);
  }

  function wechseln(o) {
    ordner = o;
    auswahl = null;
    $("filter").value = "";
    render();
  }

  // --- Liste -------------------------------------------------------------------
  function sichtbare() {
    const f = $("filter").value.trim().toLocaleLowerCase("de");
    let l = ordner === KORB ? daten.papierkorb : daten.dateien.filter((d) => d.ordner === ordner);
    if (f) l = l.filter((d) => d.anzeige.toLocaleLowerCase("de").includes(f) || d.name.toLocaleLowerCase("de").includes(f));
    l = l.slice();
    if (sortierung === "name") l.sort((a, b) => a.anzeige.localeCompare(b.anzeige, "de", { sensitivity: "base" }));
    return l;   // sonst: neueste zuerst (so liefert der Daemon)
  }

  function renderListe() {
    const ul = $("liste");
    ul.replaceChildren();
    const l = sichtbare();
    $("titel").textContent = ordner === KORB ? "Papierkorb" : ordner;
    $("sortierung").textContent = sortierung === "datum" ? "Neueste" : "Name";
    if (!l.length) {
      const text = $("filter").value.trim() ? "Nichts gefunden"
        : ordner === KORB ? "Der Papierkorb ist leer" : "Keine Dateien in diesem Ordner";
      ul.appendChild(el("li", { className: "leer" }, [text]));
      return;
    }
    l.forEach((d) => {
      const meta = ordner === KORB ? "gelöscht " + datum(d.zeit) : datum(d.geaendert) + " · " + groesse(d.groesse);
      const li = el("li", {}, [typSymbol(d), el("span", { className: "n" }, [d.anzeige]), el("span", { className: "m" }, [meta])]);
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", String(schluessel(d) === auswahl));
      li.title = d.name;
      // Doppelklick öffnet. Selbst gezählt: Der erste Klick zeichnet die Liste neu (die Zeile ist danach ein neues
      // Element), und WPE meldet keine Klickzahl, auf die man sich verlassen könnte.
      li.addEventListener("click", () => {
        const k = schluessel(d), jetzt = performance.now();
        if (letzterKlick.key === k && jetzt - letzterKlick.zeit < DOPPEL_MS) {
          letzterKlick = { key: "", zeit: 0 };
          oeffnen(d);
          return;
        }
        letzterKlick = { key: k, zeit: jetzt };
        waehlen(d);
      });
      if (ordner !== KORB) li.addEventListener("pointerdown", (e) => zugStart(e, d));
      ul.appendChild(li);
    });
  }

  function waehlen(d) {
    auswahl = schluessel(d);
    nurListe = false;
    render();
  }

  // Öffnen: in einer eigenen Kachel daneben – Bilder, Text und PDF in einer Ansicht, andere Typen mit der App aus
  // Einstellungen → Dateien (ist keine gewählt, sagt die Meldung das). Keine Meldung bei Erfolg: Die Kachel
  // erscheint. Lässt sich ein Typ gar nicht öffnen, fehlt der Knopf.
  function oeffnen(d) {
    if (!d || ordner === KORB || !kannOeffnen(d)) return;
    tun(async () => {
      await befehl("datei.oeffnen", { ordner: d.ordner, name: d.name });
      nurListe = true;
      render();
    });
  }

  // --- Vorschau ------------------------------------------------------------------
  function aktuelle() {
    return sichtbare().find((d) => schluessel(d) === auswahl) ||
      (ordner === KORB ? daten.papierkorb : daten.dateien).find((d) => schluessel(d) === auswahl) || null;
  }

  async function renderVorschau() {
    const d = aktuelle();
    const sec = $("vorschau");
    $("inhalt").classList.toggle("mit-vorschau", !!d);
    $("inhalt").classList.toggle("nur-liste", !!d && nurListe);
    sec.hidden = !d;
    if (!d) { vorschauKey = ""; return; }
    const imKorb = ordner === KORB;
    $("v-name").textContent = d.anzeige;
    $("v-info").textContent = imKorb
      ? "Aus " + d.ordner + " · endgültig gelöscht am " + new Date(d.endgueltig_am * 1000).toLocaleDateString("de-DE")
      : (kuerzel(d.name) || "Datei") + " · " + groesse(d.groesse) + " · " + datum(d.geaendert);
    $("a-oeffnen").hidden = imKorb || !kannOeffnen(d);
    $("a-umbenennen").hidden = imKorb;
    $("a-verschieben").parentNode.hidden = imKorb;
    $("a-loeschen").hidden = imKorb;
    $("a-wiederherstellen").hidden = !imKorb;
    const v = $("a-verschieben");
    v.replaceChildren(el("option", { value: "" }, ["Verschieben …"]));
    daten.ordner.filter((o) => o !== d.ordner).forEach((o) => v.appendChild(el("option", { value: o }, [o])));
    v.disabled = daten.ordner.length < 2;

    const key = schluessel(d) + "|" + (d.geaendert || d.zeit) + "|" + d.groesse;
    if (key === vorschauKey) return;
    vorschauKey = key;
    const f = $("v-flaeche");
    if (blobUrl) { URL.revokeObjectURL(blobUrl); blobUrl = null; }
    const keine = (text) => f.replaceChildren(el("div", { className: "keine" }, [typSymbol(d), text]));
    if (imKorb || (d.typ !== "bild" && d.typ !== "text")) {
      keine(imKorb ? "Im Papierkorb" : "Keine Vorschau für diesen Dateityp");
      return;
    }
    f.replaceChildren();
    try {
      const q = "/api/dateien/inhalt?" + new URLSearchParams({ ordner: d.ordner, name: d.name });
      const r = await api("GET", q);
      if (vorschauKey !== key) return;       // inzwischen andere Datei gewählt
      if (d.typ === "bild") {
        blobUrl = URL.createObjectURL(r);
        f.replaceChildren(el("img", { src: blobUrl, alt: d.anzeige }));
      } else {
        f.replaceChildren(el("pre", {}, [r.text + (r.abgeschnitten ? "\n\n… (gekürzt, nur die ersten 256 KB)" : "")]));
      }
    } catch (e) {
      if (vorschauKey === key) keine(e.message);
    }
  }

  function render() {
    if (zug && zug.geist) { nachZug = true; return; }   // während des Ziehens nicht (das Ziel bliebe ohne Zeile)
    if (ordner === null || (ordner !== KORB && !daten.ordner.includes(ordner))) ordner = daten.eingang;
    renderOrdner();
    renderListe();
    renderVorschau();
  }

  // --- Aktionen ------------------------------------------------------------------
  $("a-oeffnen").addEventListener("click", () => oeffnen(aktuelle()));
  // Doppelklick in einer schmalen Kachel (unter 900 px): Nach dem ersten Klick liegt die Vorschau über der Liste,
  // der zweite trifft sie, womöglich einen ihrer Knöpfe („In den Papierkorb“). Er öffnet dann nur die Datei.
  $("vorschau").addEventListener("click", (e) => {
    if (!auswahl || letzterKlick.key !== auswahl || performance.now() - letzterKlick.zeit >= DOPPEL_MS) return;
    e.stopPropagation();
    e.preventDefault();
    letzterKlick = { key: "", zeit: 0 };
    oeffnen(aktuelle());
  }, true);
  $("a-loeschen").addEventListener("click", () => {
    const d = aktuelle();
    if (d) tun(() => befehl("datei.loeschen", { ordner: d.ordner, name: d.name }), "„" + d.anzeige + "“ liegt im Papierkorb (30 Tage)");
  });
  $("a-wiederherstellen").addEventListener("click", () => {
    const d = aktuelle();
    if (d) tun(async () => {
      const r = await befehl("datei.wiederherstellen", { kennung: d.kennung });
      ordner = r.ergebnis.ordner;
      auswahl = r.ergebnis.ordner + "/" + r.ergebnis.name;
    }, "Wiederhergestellt");
  });
  $("a-verschieben").addEventListener("change", (e) => {
    const d = aktuelle(), ziel = e.target.value;
    if (d && ziel) tun(async () => {
      await befehl("datei.verschieben", { ordner: d.ordner, name: d.name, ziel });
      auswahl = null;
    }, "Nach „" + ziel + "“ verschoben");
  });
  $("a-umbenennen").addEventListener("click", () => {
    const d = aktuelle();
    if (!d) return;
    const feld = el("input", { className: "umbenennen", value: d.anzeige, spellcheck: false });
    feld.setAttribute("aria-label", "Neuer Name");
    $("v-name").replaceChildren(feld);
    feld.focus();
    feld.select();
    let fertig = false;
    const ende = (speichern) => {
      if (fertig) return;
      fertig = true;
      const neu = feld.value.trim();
      if (speichern && neu && neu !== d.anzeige) {
        tun(async () => {
          const r = await befehl("datei.umbenennen", { ordner: d.ordner, name: d.name, neu });
          auswahl = r.ergebnis.ordner + "/" + r.ergebnis.name;
        });
      }
      $("v-name").textContent = d.anzeige;
    };
    feld.addEventListener("keydown", (e) => {
      if (e.key === "Enter") ende(true);
      if (e.key === "Escape") { e.stopPropagation(); ende(false); }
    });
    feld.addEventListener("blur", () => ende(true));
  });
  $("neu-ordner").addEventListener("click", () => {
    const feld = el("input", { className: "umbenennen", placeholder: "Name des Ordners", spellcheck: false });
    const li = el("li", {}, [feld]);
    $("ordner").insertBefore(li, $("ordner").querySelector(".trenner"));
    feld.focus();
    let fertig = false;
    const ende = (speichern) => {
      if (fertig) return;
      fertig = true;
      const name = feld.value.trim();
      li.remove();
      if (speichern && name) tun(async () => { await befehl("ordner.anlegen", { name }); ordner = name; }, "Ordner „" + name + "“ angelegt");
    };
    feld.addEventListener("keydown", (e) => {
      if (e.key === "Enter") ende(true);
      if (e.key === "Escape") ende(false);
    });
    feld.addEventListener("blur", () => ende(true));
  });
  $("zurueck").addEventListener("click", () => { auswahl = null; render(); });
  $("ordner-wahl").addEventListener("change", (e) => wechseln(e.target.value));
  $("filter").addEventListener("input", () => renderListe());
  $("sortierung").addEventListener("click", () => {
    sortierung = sortierung === "datum" ? "name" : "datum";
    renderListe();
  });

  // Tastatur: ↑/↓ wählen, Enter öffnet, Entf löscht, F2 benennt um, Escape schließt die Vorschau, / sucht
  document.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") {
      if (e.key === "Escape" && e.target.id === "filter") { e.target.value = ""; renderListe(); $("liste").focus(); }
      if (e.key === "ArrowDown" && e.target.id === "filter") { $("liste").focus(); }
      else return;
    }
    const l = sichtbare();
    const i = l.findIndex((d) => schluessel(d) === auswahl);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (!l.length) return;
      const j = e.key === "ArrowDown" ? Math.min(l.length - 1, i + 1) : Math.max(0, i < 0 ? 0 : i - 1);
      waehlen(l[j]);
      const li = $("liste").children[j];
      if (li) li.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter" && auswahl && (e.target === $("liste") || e.target === document.body)) {
      e.preventDefault();
      oeffnen(aktuelle());
    } else if (e.key === "Delete" && auswahl) {
      (ordner === KORB ? $("a-wiederherstellen") : $("a-loeschen")).click();
    } else if (e.key === "F2" && auswahl && ordner !== KORB) {
      e.preventDefault();
      $("a-umbenennen").click();
    } else if (e.key === "Escape" && auswahl) {
      auswahl = null;
      render();
    } else if (e.key === "/") {
      e.preventDefault();
      $("filter").focus();
    }
  });

  // --- Ziehen auf einen Ordner (7.12.) -----------------------------------------------------
  // Eine Datei aus der Liste auf einen Ordner links legen: verschieben; auf den Papierkorb: löschen (wie die Knöpfe,
  // ohne Meldung: Die Zeile verschwindet, die Zahl am Ordner wächst). Ziehen und Ablegen von HTML kennt WPE nicht,
  // deshalb selbst mit Zeiger-Ereignissen. Erst ab ZUG_AB_PX Weg wird aus dem Druck ein Zug: Ein Klick wählt weiter,
  // ein Doppelklick öffnet. Esc bricht ab. Schmal (ohne Seitenleiste) gibt es hier kein Ziel, nur außerhalb (unten).
  const ZUG_AB_PX = 6;
  function zugStart(e, d) {
    if (e.button !== 0 || e.pointerType === "touch") return;
    zug = { d: d, x: e.clientX, y: e.clientY, id: e.pointerId, geist: null, ziel: null };
  }
  function zugZiel(x, y) {
    const e = document.elementFromPoint(x, y);
    const li = e && e.closest ? e.closest("#ordner li[data-ordner]") : null;
    if (!li || !zug || (!li.dataset.korb && li.dataset.ordner === zug.d.ordner)) return null;   // derselbe Ordner
    return li;
  }
  function zugEnde() {
    if (!zug) return;
    if (zug.ziel) zug.ziel.classList.remove("ziel");
    if (zug.geist) zug.geist.remove();
    document.body.classList.remove("zieht");
    zug = null;
    aussenZurueck();
    if (nachZug) { nachZug = false; render(); }
  }

  // --- Aus der Kachel hinaus ziehen (Vorschlag 5, ablegen.py) ---------------------------------
  // Verlässt der Zeiger beim Ziehen die Seite, kommen seine Bewegungen weiter hierher (Wayland gibt sie bis zum
  // Loslassen der Fläche, auf der der Druck begann). Die Seite meldet dem Daemon die Lage (datei.ziehen, in
  // Zehntausendsteln ihrer Fläche); er bestimmt das Ziel (Ansicht, Notizen, freies Feld), und die System-Ebene hebt es
  // hervor. Loslassen dort: datei.ablegen. Steht der Zeiger still, wiederholt die Seite die Lage jede Sekunde (sonst
  // endet die Hervorhebung nach 3 s). Die Meldungen gehen der Reihe nach (kette), höchstens eine wartet: Sie nimmt
  // beim Senden die neueste Lage. Ohne Ziel lässt der Daemon das Loslassen ohne Folgen.
  const SKALA = 10000, GRENZE = 40 * SKALA;
  const aussen = { d: null, lage: null, geplant: false, kette: Promise.resolve(), takt: 0 };
  const istDraussen = (e) => e.clientX < 0 || e.clientY < 0 || e.clientX >= innerWidth || e.clientY >= innerHeight;
  function lageVon(e) {
    const k = (v, n) => Math.max(-GRENZE, Math.min(GRENZE, Math.round(v / Math.max(1, n) * SKALA)));
    return { x: k(e.clientX, innerWidth), y: k(e.clientY, innerHeight) };
  }
  function aussenSenden() {
    if (aussen.geplant || !aussen.d) return;
    aussen.geplant = true;
    aussen.kette = aussen.kette.then(() => {
      aussen.geplant = false;
      const d = aussen.d, l = aussen.lage;
      if (!d) return undefined;
      if (!l) aussen.d = null;                       // zurück über der Seite oder abgebrochen: Ende melden
      return befehl("datei.ziehen", Object.assign({ ordner: d.ordner, name: d.name },
        l ? { x: l.x, y: l.y } : { x: 0, y: 0, ende: "ja" })).catch(() => {});
    });
  }
  function aussenLage(e) {
    if (!istDraussen(e)) { aussenZurueck(); return; }
    aussen.d = zug.d;
    aussen.lage = lageVon(e);
    document.body.classList.add("draussen");
    aussenSenden();
    if (!aussen.takt) aussen.takt = setInterval(aussenSenden, 1000);
  }
  function aussenZurueck() {
    document.body.classList.remove("draussen");
    clearInterval(aussen.takt);
    aussen.takt = 0;
    if (aussen.lage) { aussen.lage = null; aussenSenden(); }
  }
  function aussenAblegen(e) {
    const d = zug.d, l = lageVon(e);
    aussen.lage = null;                              // kein Ende melden: ablegen beendet die Hervorhebung
    aussen.d = null;
    zugEnde();
    aussen.kette = aussen.kette.then(() => tun(() => befehl("datei.ablegen",
      { ordner: d.ordner, name: d.name, x: l.x, y: l.y })));
  }
  document.addEventListener("pointermove", (e) => {
    // Nicht e.buttons prüfen: cog meldet bei Bewegungen nie eine gedrückte Taste (button_modifier vergleicht die
    // umgerechnete Nummer 1 mit BTN_LEFT). Das Ende kommt mit pointerup, auch außerhalb der Kachel (Wayland schickt
    // es der Fläche, auf der der Druck begann).
    if (!zug || e.pointerId !== zug.id) return;
    if (!zug.geist) {
      if (Math.hypot(e.clientX - zug.x, e.clientY - zug.y) < ZUG_AB_PX) return;
      zug.geist = el("div", { className: "geist" }, [typSymbol(zug.d), el("span", { className: "n" }, [zug.d.anzeige])]);
      document.body.appendChild(zug.geist);
      document.body.classList.add("zieht");
    }
    zug.geist.style.transform = "translate(" + (e.clientX + 14) + "px, " + (e.clientY + 10) + "px)";
    aussenLage(e);
    const li = zugZiel(e.clientX, e.clientY);
    if (li !== zug.ziel) {
      if (zug.ziel) zug.ziel.classList.remove("ziel");
      zug.ziel = li;
      if (li) li.classList.add("ziel");
    }
  });
  document.addEventListener("pointerup", (e) => {
    if (!zug || e.pointerId !== zug.id) return;
    if (zug.geist && istDraussen(e)) { aussenAblegen(e); return; }
    const d = zug.d, li = zug.geist ? zugZiel(e.clientX, e.clientY) : null;
    zugEnde();
    if (!li) return;
    if (li.dataset.korb) tun(() => befehl("datei.loeschen", { ordner: d.ordner, name: d.name }));
    else tun(() => befehl("datei.verschieben", { ordner: d.ordner, name: d.name, ziel: li.dataset.ordner }));
  });
  document.addEventListener("pointercancel", zugEnde);
  window.addEventListener("blur", zugEnde);
  document.addEventListener("keydown", (e) => {
    if (zug && e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); zugEnde(); }
  }, true);

  // Womit sich was öffnet, ändert sich in den Einstellungen (ohne neue Version der Dateien): beim Fokus nachsehen
  window.addEventListener("focus", async () => {
    try {
      const d = await api("GET", "/api/dateien");
      if (JSON.stringify(d.oeffnen) !== JSON.stringify(daten.oeffnen)) {
        daten.oeffnen = d.oeffnen;
        render();
      }
    } catch (e) { /* die Schleife meldet Verbindungsfehler */ }
  });

  // --- Daten: Long-Poll -------------------------------------------------------------
  async function schleife() {
    for (;;) {
      try {
        const d = await api("GET", "/api/dateien?seit=" + daten.version);
        daten = d;
        const a = d.auswahl;
        if (a && JSON.stringify(a) !== JSON.stringify(letzteAuswahl)) {
          letzteAuswahl = a;                 // Auswahl aus der Suche: Ordner wechseln und Datei zeigen
          ordner = a.ordner;
          auswahl = a.ordner + "/" + a.name;
          $("filter").value = "";
        }
        if (auswahl && !aktuelle()) auswahl = null;
        render();
        window.Bereit.melden();             // erstes Bild mit Inhalt: Fenster darf sichtbar werden (Vorschlag 10)
      } catch (e) {
        melden("Verbindung: " + e.message);
        window.Bereit.melden();
        await new Promise((r) => setTimeout(r, 1500));
      }
    }
  }
  schleife();
})();
