"use strict";
// Vorlagen-Kachel: zeigt den Vorlagentext mit ersetzten Systemvariablen.
// Nur lesend: eigenes Token (Rolle "vorlage"), einziger Endpunkt GET /api/variablen.
// Alles wird mit textContent gesetzt – Vorlagentext und Werte werden nie als HTML gelesen.
(function () {
  const frag = new URLSearchParams(location.hash.slice(1));
  const token = frag.get("token");
  // Sprache des Systems (21.12.): Text und Werte liefert der Daemon schon übersetzt; hier nur Titel und Fehler
  const EN = frag.get("sprache") === "en";
  history.replaceState(null, "", "/vorlage");  // Token aus der Adresse entfernen
  if (EN) {
    document.documentElement.lang = "en";
    document.title = "Template";
  }
  const out = document.getElementById("text");
  const FEHLT = "–";

  function span(cls, text) {
    const s = document.createElement("span");
    s.className = cls;
    s.textContent = text;
    return s;
  }

  let teileKey = "";
  let wertSpans = [];

  function render(d) {
    const key = JSON.stringify(d.teile);
    if (key !== teileKey) {
      // Aufbau nur, wenn sich der Text geändert hat; sonst nur Werte tauschen (kein Flackern)
      teileKey = key;
      wertSpans = [];
      out.replaceChildren();
      d.teile.forEach((t) => {
        if (t[0] === "var") {
          const s = span("wert", "");
          s.dataset.name = t[1];
          wertSpans.push(s);
          out.appendChild(s);
        } else {
          out.appendChild(document.createTextNode(t[1]));  // Text und unbekannte Platzhalter: nur Text
        }
      });
    }
    wertSpans.forEach((s) => {
      const v = d.werte[s.dataset.name];
      const text = typeof v === "string" ? v : FEHLT;
      if (s.textContent !== text) s.textContent = text;
      s.classList.toggle("fehlt", text === FEHLT);
    });
  }

  async function holen() {
    const r = await fetch("/api/variablen", { headers: { "X-OneHumanity-Token": token || "" }, cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  async function loop() {
    for (;;) {
      try {
        render(await holen());
      } catch (e) {
        out.replaceChildren(span("fehler", (EN ? "Values not reachable (" : "Variablen nicht erreichbar (") + e.message + ")"));
        teileKey = "";
      }
      window.Bereit.melden();             // erstes Bild mit Inhalt: Fenster darf sichtbar werden (Vorschlag 10)
      // zeit jede Sekunde; die übrigen Werte ermittelt der Daemon höchstens alle 5 s neu
      const warte = 1000 - (Date.now() % 1000) + 20;
      await new Promise((res) => setTimeout(res, warte));
    }
  }
  loop();
})();
