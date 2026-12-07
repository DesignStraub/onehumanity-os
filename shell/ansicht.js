"use strict";
// Ansicht (7.12.). Eigenes Token (Rolle "ansicht"): liest nur die Datei dieser Ansicht, über die Kennung aus dem
// Fragment; keine Befehle. Bilder als blob:-Adresse, Text mit textContent. Eine PDF zeigt WebKits eingebauter
// Betrachter: Die Seite navigiert sich auf eine blob:-Adresse mit festem Typ application/pdf (ein iframe oder embed
// bliebe in WPE leer; in der VM geprüft). Token und Kennung bleiben nur in dieser Funktion, nie im Speicher der Seite.
(function () {
  const frag = new URLSearchParams(location.hash.slice(1));
  const token = frag.get("token");
  const kennung = /^[A-Za-z0-9_-]{1,64}$/.test(frag.get("ansicht") || "") ? frag.get("ansicht") : "";
  history.replaceState(null, "", "/ansicht");          // Token und Kennung aus der Adresse entfernen
  const $ = (id) => document.getElementById(id);
  const T = (k, w) => window.Texte.t(k, w);
  window.Texte.dazu({
    "ansicht.laedt": "Lädt …",
    "ansicht.weg": "Diese Datei gibt es nicht mehr.",
    "ansicht.fehler": "Die Datei lässt sich nicht zeigen: {m}",
    "ansicht.gekuerzt": "… gekürzt: Die Ansicht zeigt nur das erste MB.",
  }, {
    "ansicht.laedt": "Loading …",
    "ansicht.weg": "This file no longer exists.",
    "ansicht.fehler": "The file cannot be shown: {m}",
    "ansicht.gekuerzt": "… shortened: only the first MB is shown.",
  });

  async function holen(pfad) {
    const r = await fetch(pfad, { headers: { "X-OneHumanity-Token": token }, cache: "no-store" });
    const ctype = r.headers.get("Content-Type") || "";
    if (ctype.startsWith("application/json")) {
      const d = await r.json();
      if (r.ok) return d;
      const e = new Error((d.error && d.error.message) || "HTTP " + r.status);
      e.status = r.status;
      throw e;
    }
    if (!r.ok) {
      const e = new Error("HTTP " + r.status);
      e.status = r.status;
      throw e;
    }
    return r.blob();
  }

  const f = $("flaeche");
  function melden(text) {
    const m = $("meldung");
    m.textContent = text;
    m.hidden = !text;
  }

  // Bild: passt es nicht in die Kachel, wechselt ein Klick zwischen „eingepasst“ und Originalgröße.
  function zoombar(img) {
    f.classList.toggle("zoombar", f.classList.contains("original")
      || img.naturalWidth > window.innerWidth || img.naturalHeight > window.innerHeight);
  }
  function bild(blob, info) {
    const img = document.createElement("img");
    img.alt = info.anzeige;
    img.addEventListener("load", () => zoombar(img));
    img.addEventListener("click", () => {
      if (!f.classList.contains("zoombar")) return;
      f.classList.toggle("original");
      zoombar(img);
    });
    window.addEventListener("resize", () => zoombar(img));
    img.src = URL.createObjectURL(blob);
    f.className = "bild";
    f.replaceChildren(img);
    return img.decode().catch(() => {});   // erst melden, wenn das Bild gezeichnet werden kann (Vorschlag 10)
  }

  async function zeigen() {
    if (!kennung) throw new Error("keine Datei");
    const pfad = "/api/ansicht/" + kennung;
    const info = await holen(pfad);
    document.title = info.name;
    const inhalt = await holen(pfad + "/inhalt");
    if (info.typ === "pdf") {
      await window.Bereit.sofort();       // danach zeichnet WebKits Betrachter, ohne Skript von uns
      location.replace(URL.createObjectURL(new Blob([inhalt], { type: "application/pdf" })));
      return;
    }
    if (info.typ === "bild") {
      await bild(inhalt, info);
      return;
    }
    const pre = document.createElement("pre");
    pre.textContent = inhalt.text + (inhalt.abgeschnitten ? "\n\n" + T("ansicht.gekuerzt") : "");
    f.className = "text";
    f.replaceChildren(pre);
  }

  window.Texte.anwenden(document);
  const laedt = setTimeout(() => melden(T("ansicht.laedt")), 600);   // nur, wenn es dauert: kein Aufblitzen
  zeigen().then(() => {
    clearTimeout(laedt);
    melden("");
  }, (e) => {
    clearTimeout(laedt);
    melden(e.status === 404 ? T("ansicht.weg") : T("ansicht.fehler", { m: e.message }));
  }).then(() => window.Bereit.melden());   // erstes Bild mit Inhalt (Vorschlag 10)
})();
