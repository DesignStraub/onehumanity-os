"use strict";
// Notizen (G): mitgelieferte Offline-App. Eigenes Token (Rolle "notizen"): Liste/Inhalt lesen und nur
// notiz.speichern, notiz.umbenennen, notiz.loeschen. Die Dateien liegen in ~/Dateien/Notizen.
// Alles mit textContent/value, nie als HTML.
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/notizen");
  const $ = (id) => document.getElementById(id);
  const text = $("text"), titel = $("titel");
  let notizen = [];
  let aktuell = null;       // Dateiname der offenen Notiz (null = neu, noch nicht gespeichert)
  let gespeichert = "";     // zuletzt gespeicherter Text
  let speicherTimer = 0;
  let speichernLaeuft = Promise.resolve();

  function el(tag, props, kinder) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinder || []).forEach((k) => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k));
    return e;
  }
  async function api(method, pfad, body) {
    const h = { "X-OneHumanity-Token": token };
    if (body !== undefined) h["Content-Type"] = "application/json";
    const r = await fetch(pfad, { method, headers: h, cache: "no-store", body: body === undefined ? undefined : JSON.stringify(body) });
    let d = null;
    try { d = await r.json(); } catch (e) { /* leer */ }
    if (!r.ok) throw new Error((d && d.error && d.error.message) || "HTTP " + r.status);
    return d;
  }
  const befehl = (name, args) => api("POST", "/api/befehle/" + name, args || {});

  let meldTimer = 0;
  function melden(t) {
    const m = $("meldung");
    m.textContent = t;
    m.classList.add("sichtbar");
    clearTimeout(meldTimer);
    meldTimer = setTimeout(() => m.classList.remove("sichtbar"), 3000);
  }
  function status(t) { $("status").textContent = t; }

  const anzeige = (name) => name.replace(/\.(txt|md)$/i, "");
  function wann(sek) {
    const d = new Date(sek * 1000), heute = new Date();
    return d.toDateString() === heute.toDateString()
      ? d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" })
      : d.toLocaleDateString("de-DE", { day: "numeric", month: "short", year: "numeric" });
  }

  function zeichnen() {
    const f = $("filter").value.trim().toLowerCase();
    const ul = $("liste");
    ul.replaceChildren();
    const sichtbar = notizen.filter((n) => !f || n.titel.toLowerCase().includes(f));
    sichtbar.forEach((n) => {
      const li = el("li", {}, [el("div", { className: "t" }, [n.titel]), el("div", { className: "d" }, [wann(n.geaendert)])]);
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", String(n.name === aktuell));
      li.addEventListener("click", () => oeffnen(n.name));
      ul.appendChild(li);
    });
    if (!sichtbar.length) ul.appendChild(el("li", { className: "leer" }, [f ? "Nichts gefunden" : "Noch keine Notizen"]));
    $("loeschen").disabled = !aktuell;
  }

  // Text aus einer in Notizen abgelegten Datei (Vorschlag 5): kommt mit dem Long-Poll ("einfuegen", Nummer "ein").
  let ein = -1;
  async function liste(seit) {
    const r = await api("GET", "/api/notizen" + (seit !== undefined ? "?seit=" + seit + "&ein=" + ein : ""));
    notizen = r.notizen;
    zeichnen();
    if (typeof r.einfuegen === "string" && ein >= 0) einfuegen(r.einfuegen);
    ein = r.ein;
    return r.version;
  }
  // An der Schreibmarke wie Einfügen, als eigener Absatz; danach speichern wie beim Tippen
  function einfuegen(t) {
    const v = text.value, a = text.selectionStart, b = text.selectionEnd;
    const vorne = a > 0 && v[a - 1] !== "\n" ? "\n" : "";
    const hinten = b < v.length && v[b] !== "\n" && !t.endsWith("\n") ? "\n" : "";
    text.focus();
    text.setRangeText(vorne + t + hinten, a, b, "end");
    text.dispatchEvent(new Event("input"));
  }

  async function speichern() {
    clearTimeout(speicherTimer);
    if (text.value === gespeichert && aktuell) return;
    if (!aktuell && !text.value.trim()) return;           // leere neue Notiz nicht anlegen
    const inhalt = text.value;
    speichernLaeuft = speichernLaeuft.then(async () => {
      try {
        status("Speichert …");
        const args = { text: inhalt };
        if (aktuell) args.name = aktuell;
        const r = await befehl("notiz.speichern", args);
        const neu = !aktuell;
        aktuell = r.ergebnis.name;
        gespeichert = inhalt;
        if (neu) titel.value = anzeige(aktuell);
        status("Gespeichert");
      } catch (e) {
        status("Nicht gespeichert");
        melden(e.message);
      }
    });
    return speichernLaeuft;
  }

  async function oeffnen(name) {
    await speichern();
    try {
      const r = await api("GET", "/api/notizen/inhalt?name=" + encodeURIComponent(name));
      aktuell = r.name;
      gespeichert = r.text;
      text.value = r.text;
      titel.value = r.titel;
      status("");
      zeichnen();
      text.focus();
    } catch (e) {
      melden(e.message);
    }
  }

  async function neu() {
    await speichern();
    aktuell = null;
    gespeichert = "";
    text.value = "";
    titel.value = "";
    status("");
    zeichnen();
    text.focus();
  }

  text.addEventListener("input", () => {
    status("…");
    clearTimeout(speicherTimer);
    speicherTimer = setTimeout(speichern, 700);
  });
  text.addEventListener("blur", speichern);
  // Titel = Dateiname: Enter oder Verlassen benennt um
  async function umbenennen() {
    const t = titel.value.trim();
    if (!aktuell) { if (t && text.value.trim()) await speichern(); else return; }
    if (!t || t === anzeige(aktuell)) { titel.value = anzeige(aktuell); return; }
    try {
      const r = await befehl("notiz.umbenennen", { name: aktuell, neu: t });
      aktuell = r.ergebnis.name;
      titel.value = anzeige(aktuell);
      status("Umbenannt");
    } catch (e) {
      melden(e.message);
      titel.value = anzeige(aktuell);
    }
  }
  titel.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); text.focus(); }
    if (e.key === "Escape") { titel.value = aktuell ? anzeige(aktuell) : ""; text.focus(); }
  });
  titel.addEventListener("change", umbenennen);
  $("neu").addEventListener("click", neu);
  $("filter").addEventListener("input", zeichnen);

  // Löschen in zwei Schritten (zweiter Klick innerhalb von 4 s); landet im Papierkorb der Dateien-Kachel
  let scharf = 0;
  $("loeschen").addEventListener("click", async () => {
    const b = $("loeschen");
    if (!aktuell) return;
    if (!scharf) {
      b.textContent = "Wirklich löschen?";
      scharf = setTimeout(() => { scharf = 0; b.textContent = "Löschen"; }, 4000);
      return;
    }
    clearTimeout(scharf);
    scharf = 0;
    b.textContent = "Löschen";
    clearTimeout(speicherTimer);
    try {
      await befehl("notiz.loeschen", { name: aktuell });
      melden("In den Papierkorb gelegt");
      aktuell = null;
      gespeichert = text.value = titel.value = "";
      zeichnen();
    } catch (e) {
      melden(e.message);
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey && (e.key === "n" || e.key === "N")) { e.preventDefault(); neu(); }
    if (e.ctrlKey && (e.key === "s" || e.key === "S")) { e.preventDefault(); speichern(); }
  });

  // Start: Liste holen, neueste Notiz öffnen; danach Long-Poll auf Änderungen in ~/Dateien
  (async function () {
    let v = -1;
    try {
      v = await liste();
      if (notizen.length) await oeffnen(notizen[0].name); else text.focus();
    } catch (e) {
      melden("Verbindung: " + e.message);
    }
    window.Bereit.melden();               // erstes Bild mit Inhalt: Fenster darf sichtbar werden (Vorschlag 10)
    for (;;) {
      try {
        v = await liste(v);
      } catch (e) {
        await new Promise((r) => setTimeout(r, 2000));
      }
    }
  })();
})();
