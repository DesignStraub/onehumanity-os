"use strict";
// Rechner (G): rechnet nur im Browser, spricht nie mit der API (Rolle "rechner" hat keine Endpunkte).
// Kein eval: einfache Zustandsmaschine wie ein Taschenrechner (Eingabe, Operator, Ergebnis).
(function () {
  // Sprache aus dem Fragment (vom Daemon, wie bei den anderen System-Seiten), bevor es verschwindet. Ohne texte.js:
  // data-t heißt hier die Taste. Englisch: Punkt als Dezimal-, Komma als Tausendertrennzeichen (seit 3zh).
  const EN = new URLSearchParams(location.hash.slice(1)).get("sprache") === "en";
  history.replaceState(null, "", "/rechner");        // Token aus der Adresse entfernen (wird nicht gebraucht)
  const KOMMA = EN ? "." : ",", TAUSEND = EN ? "," : ".", FEHLER = EN ? "Error" : "Fehler";
  document.documentElement.lang = EN ? "en" : "de";
  if (EN) {
    document.title = "Calculator";
    document.getElementById("rechner").setAttribute("aria-label", "Calculator");
  }
  document.querySelector('#tasten [data-t=","]').textContent = KOMMA;
  const anzeige = document.getElementById("anzeige");
  const verlauf = document.getElementById("verlauf");
  const SYM = { "+": "+", "-": "−", "*": "×", "/": "÷" };
  let eingabe = "0";       // aktuelle Zahl als Text (mit Punkt)
  let wert = null;         // linker Operand
  let op = null;           // offener Operator
  let neu = true;          // nächste Ziffer beginnt eine neue Zahl
  let fehler = false;

  function format(x) {
    if (!isFinite(x)) return FEHLER;
    const r = Math.round(x * 1e10) / 1e10;
    const s = Math.abs(r) >= 1e15 || (Math.abs(r) < 1e-9 && r !== 0) ? r.toExponential(6) : String(r);
    const [ganz, rest] = s.split(".");
    if (s.includes("e")) return s.replace(".", KOMMA);
    const g = ganz.replace(/\B(?=(\d{3})+(?!\d))/g, TAUSEND);
    return rest !== undefined ? g + KOMMA + rest : g;
  }
  function zeigeEingabe() {
    const [ganz, rest] = eingabe.split(".");
    const g = ganz.replace(/\B(?=(\d{3})+(?!\d))/g, TAUSEND);
    anzeige.textContent = rest !== undefined ? g + KOMMA + rest : g;
  }
  function markiere() {
    document.querySelectorAll("button.o").forEach((b) => b.classList.toggle("aktiv", neu && b.dataset.t === op));
    document.querySelector('[data-t="c"]').textContent = eingabe !== "0" && !neu ? "C" : "AC";
  }
  function rechne(a, b, o) {
    switch (o) {
      case "+": return a + b;
      case "-": return a - b;
      case "*": return a * b;
      case "/": return b === 0 ? NaN : a / b;
    }
    return b;
  }
  function taste(t) {
    if (fehler && t !== "c") return;
    if (/^[0-9]$/.test(t)) {
      if (neu) { eingabe = "0"; neu = false; }
      if (eingabe.replace(/[-.]/g, "").length >= 15) return;
      eingabe = eingabe === "0" ? t : eingabe === "-0" ? "-" + t : eingabe + t;
      zeigeEingabe();
    } else if (t === ",") {
      if (neu) { eingabe = "0"; neu = false; }
      if (!eingabe.includes(".")) eingabe += ".";
      zeigeEingabe();
    } else if (t === "pm") {
      eingabe = eingabe.startsWith("-") ? eingabe.slice(1) : "-" + eingabe;
      if (neu) { neu = false; }
      zeigeEingabe();
    } else if (t === "%") {
      const x = parseFloat(eingabe);
      const p = wert !== null && (op === "+" || op === "-") ? wert * x / 100 : x / 100;
      eingabe = String(Math.round(p * 1e10) / 1e10);
      neu = false;
      zeigeEingabe();
    } else if (t === "c") {
      if (!neu && eingabe !== "0") { eingabe = "0"; zeigeEingabe(); }
      else { eingabe = "0"; wert = null; op = null; verlauf.textContent = ""; fehler = false; zeigeEingabe(); }
      neu = true;
    } else if (t === "back") {
      if (neu) return;
      eingabe = eingabe.length > 1 && eingabe !== "-0" ? eingabe.slice(0, -1) : "0";
      if (eingabe === "-") eingabe = "0";
      zeigeEingabe();
    } else if (SYM[t]) {
      if (op && !neu) {
        wert = rechne(wert, parseFloat(eingabe), op);
        anzeige.textContent = format(wert);
        if (!isFinite(wert)) { fehler = true; }
      } else if (!op || wert === null) {
        wert = parseFloat(eingabe);
      }
      op = t;
      neu = true;
      verlauf.textContent = format(wert) + " " + SYM[t];
    } else if (t === "=") {
      if (op === null) return;
      const b = parseFloat(eingabe);
      const erg = rechne(wert, b, op);
      verlauf.textContent = format(wert) + " " + SYM[op] + " " + format(b) + " =";
      anzeige.textContent = format(erg);
      fehler = !isFinite(erg);
      eingabe = fehler ? "0" : String(Math.round(erg * 1e10) / 1e10);
      wert = null; op = null; neu = true;
    }
    markiere();
  }
  document.querySelectorAll("#tasten button").forEach((b) => b.addEventListener("click", () => taste(b.dataset.t)));
  const KEYS = { Enter: "=", "=": "=", Escape: "c", Delete: "c", Backspace: "back", ",": ",", ".": ",",
    "+": "+", "-": "-", "*": "*", "/": "/", "%": "%" };
  document.addEventListener("keydown", (e) => {
    const t = /^[0-9]$/.test(e.key) ? e.key : KEYS[e.key];
    if (!t || e.ctrlKey || e.altKey || e.metaKey) return;
    e.preventDefault();
    taste(t);
    const b = document.querySelector('#tasten [data-t="' + (t === "back" ? "c" : t) + '"]');
    if (b) { b.classList.add("gedrueckt"); setTimeout(() => b.classList.remove("gedrueckt"), 110); }
  });
  zeigeEingabe();
  markiere();
  window.Bereit.melden();                 // Fenster darf sichtbar werden (Vorschlag 10)
})();
