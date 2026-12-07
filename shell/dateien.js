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
  // Diese Typen öffnet die Ansicht (wie ansicht.TYPEN im Daemon; der prüft selbst).
  const OEFFNEN = ["bild", "text", "pdf"];
  const DOPPEL_MS = 450;
  let letzterKlick = { key: "", zeit: 0 };
  // Nach dem Öffnen zeigt eine schmale Kachel wieder die Liste (die Datei liegt ja daneben in ihrer Ansicht); die
  // Auswahl bleibt markiert. Erst die nächste Wahl zeigt wieder die Vorschau. Breit ändert sich nichts.
  let nurListe = false;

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
      ul.appendChild(li);
    });
  }

  function waehlen(d) {
    auswahl = schluessel(d);
    nurListe = false;
    render();
  }

  // Öffnen: Bilder, Text und PDF in einer eigenen Kachel daneben (Ansicht). Keine Meldung bei Erfolg: Die Kachel
  // erscheint. Andere Typen lassen sich noch nicht öffnen; der Knopf fehlt dann.
  function oeffnen(d) {
    if (!d || ordner === KORB || !OEFFNEN.includes(d.typ)) return;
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
    $("a-oeffnen").hidden = imKorb || !OEFFNEN.includes(d.typ);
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
      } catch (e) {
        melden("Verbindung: " + e.message);
        await new Promise((r) => setTimeout(r, 1500));
      }
    }
  }
  schleife();
})();
