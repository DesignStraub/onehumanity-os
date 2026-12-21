"use strict";
// Notizen in der Demo (PLAN.md 3za): dieselbe Oberfläche wie shell/notizen.js, aber ohne Daemon. Die Notizen liegen im
// sessionStorage dieses Tabs und sind weg, wenn er zugeht; mehrere Notizen-Fenster sehen dieselben (storage-Ereignis).
// Neue Notizen heißen wie im System „Notiz JJJJ-MM-TT HH.MM“. Alles mit textContent/value, nie als HTML.
(function () {
  const SCHLUESSEL = "onehumanity-demo-notizen";
  const ANLEITUNG = "willkommen";
  const $ = (id) => document.getElementById(id);
  const text = $("text"), titel = $("titel");
  let notizen = [];
  let aktuell = null;       // Name der offenen Notiz (null = neu, noch nicht gespeichert)
  let gespeichert = "";     // zuletzt gespeicherter Text
  let speicherTimer = 0;
  let speicher = null;      // ohne sessionStorage (gesperrt): nur im Speicher dieser Seite

  function anleitung() {
    return { name: ANLEITUNG, titel: "Willkommen", geaendert: Date.now(), text: [
      "Das ist eine Demo der Oberfläche von One Humanity OS. Sie zeigt die Bedienung, nicht das System: Hier läuft kein " +
      "Debian, und Websites erscheinen nur als Platzhalter. Notizen und Rechner laufen wirklich.",
      "",
      "So probierst du es aus:",
      "• „+“ in der Leiste: ein weiteres Fenster. Die Aufteilung wächst, und die Suche liegt gleich im neuen Feld. Esc " +
      "nimmt es zurück.",
      "• „+“ auf ein Fenster ziehen: Sein Feld wird geteilt, an der Kante, die dem Zeiger am nächsten ist.",
      "• Ein freies Feld anklicken: Dort öffnet sich die Suche.",
      "• Strg+K (am Mac ⌘K): die Suche über dem aktiven Fenster. Was du dort öffnest, ersetzt das Fenster wie in einem " +
      "Tab, die Kopfleiste hat ein Zurück. Mit ⇧↵ kommt es als neues Fenster dazu.",
      "• Über jedem Fenster liegt ein kleiner Griff. Zeigst du darauf, erscheint die Kopfleiste. Am Griff ziehen " +
      "verschiebt das Fenster, ein Doppelklick zeigt es allein.",
      "• Rechtsklick auf das kleine Bild in der Leiste: eine andere Aufteilung. Passt kein Fenster mehr dazu, kommt ein " +
      "weiterer Desktop.",
      "",
      "Diese Notizen bleiben nur, solange der Tab offen ist.",
    ].join("\n") };
  }

  function el(tag, props, kinder) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinder || []).forEach((k) => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k));
    return e;
  }
  let meldTimer = 0;
  function melden(t) {
    const m = $("meldung");
    m.textContent = t;
    m.classList.add("sichtbar");
    clearTimeout(meldTimer);
    meldTimer = setTimeout(() => m.classList.remove("sichtbar"), 3000);
  }
  function status(t) { $("status").textContent = t; }
  // Wie im System (texte.js, 21.12.): „Heute, 02:59“, „Gestern, 02:59“, sonst „5. Dez. 2026“
  function wann(ms) {
    const d = new Date(ms), zeit = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    const tag = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
    const diff = Math.round((tag(new Date()) - tag(d)) / 86400000);
    if (diff === 0) return "Heute, " + zeit;
    if (diff === 1) return "Gestern, " + zeit;
    return d.toLocaleDateString("de-DE", { day: "numeric", month: "short", year: "numeric" });
  }

  const gueltig = (n) => n && typeof n.name === "string" && typeof n.titel === "string" && typeof n.text === "string" &&
    typeof n.geaendert === "number";
  function lesen() {
    let d = speicher;
    if (d === null) {
      try {
        const roh = sessionStorage.getItem(SCHLUESSEL);
        d = roh === null ? null : JSON.parse(roh);
      } catch (e) { d = undefined; }
    }
    if (!Array.isArray(d)) {
      d = [anleitung()];
      schreiben(d);
    }
    return d.filter(gueltig);
  }
  function schreiben(d) {
    if (speicher !== null) { speicher = d; return; }
    try { sessionStorage.setItem(SCHLUESSEL, JSON.stringify(d)); } catch (e) { speicher = d; }
  }
  function zwei(n) { return (n < 10 ? "0" : "") + n; }
  function neuerTitel(d) {
    const j = new Date();
    const basis = "Notiz " + j.getFullYear() + "-" + zwei(j.getMonth() + 1) + "-" + zwei(j.getDate()) + " " +
      zwei(j.getHours()) + "." + zwei(j.getMinutes());
    for (let i = 1; i < 100; i++) {
      const k = i === 1 ? basis : basis + " (" + i + ")";
      if (!d.some((n) => n.titel === k)) return k;
    }
    return basis + " (" + Date.now() + ")";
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
  function liste() {
    notizen = lesen().sort((a, b) => b.geaendert - a.geaendert);
    if (aktuell && !notizen.some((n) => n.name === aktuell)) aktuell = null;   // anderswo gelöscht
    zeichnen();
  }

  function speichern() {
    clearTimeout(speicherTimer);
    if (aktuell && text.value === gespeichert) return;
    if (!aktuell && !text.value.trim()) return;           // leere neue Notiz nicht anlegen
    const d = lesen();
    let n = aktuell ? d.find((x) => x.name === aktuell) : null;
    if (!n) {
      n = { name: "n" + Date.now().toString(36) + Math.random().toString(36).slice(2, 7), titel: neuerTitel(d), text: "",
        geaendert: 0 };
      d.push(n);
      aktuell = n.name;
      titel.value = n.titel;
    }
    n.text = text.value;
    n.geaendert = Date.now();
    schreiben(d);
    gespeichert = n.text;
    status("Gespeichert");
    liste();
  }
  function oeffnen(name) {
    speichern();
    const n = lesen().find((x) => x.name === name);
    if (!n) return;
    aktuell = n.name;
    gespeichert = n.text;
    text.value = n.text;
    titel.value = n.titel;
    status("");
    zeichnen();
    text.focus();
    text.setSelectionRange(0, 0);
    text.scrollTop = 0;
  }
  function neu() {
    speichern();
    aktuell = null;
    gespeichert = "";
    text.value = "";
    titel.value = "";
    status("");
    zeichnen();
    text.focus();
  }
  // Die Anleitung (Leiste › Demo › Anleitung, #willkommen): öffnen, wenn gelöscht wieder anlegen
  function anleitungZeigen() {
    const d = lesen();
    if (!d.some((n) => n.name === ANLEITUNG)) { d.push(anleitung()); schreiben(d); }
    liste();
    oeffnen(ANLEITUNG);
    history.replaceState(null, "", location.pathname);   // ohne Anker: so löst der nächste wieder aus
  }

  text.addEventListener("input", () => {
    status("…");
    clearTimeout(speicherTimer);
    speicherTimer = setTimeout(speichern, 700);
  });
  text.addEventListener("blur", speichern);
  // Titel: Enter oder Verlassen benennt um
  function umbenennen() {
    const t = titel.value.trim().slice(0, 200);
    if (!aktuell) { if (t && text.value.trim()) speichern(); else return; }
    const d = lesen(), n = d.find((x) => x.name === aktuell);
    if (!n) return;
    if (!t || t === n.titel) { titel.value = n.titel; return; }
    n.titel = t;
    schreiben(d);
    titel.value = t;
    status("Umbenannt");
    liste();
  }
  titel.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); text.focus(); }
    if (e.key === "Escape") {
      const n = notizen.find((x) => x.name === aktuell);
      titel.value = n ? n.titel : "";
      text.focus();
    }
  });
  titel.addEventListener("change", umbenennen);
  $("neu").addEventListener("click", neu);
  $("filter").addEventListener("input", zeichnen);

  // Löschen in zwei Schritten (zweiter Klick innerhalb von 4 s); in der Demo ohne Papierkorb
  let scharf = 0;
  $("loeschen").addEventListener("click", () => {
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
    schreiben(lesen().filter((n) => n.name !== aktuell));
    melden("Gelöscht");
    aktuell = null;
    gespeichert = text.value = titel.value = "";
    liste();
  });

  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey && (e.key === "n" || e.key === "N")) { e.preventDefault(); neu(); }
    if (e.ctrlKey && (e.key === "s" || e.key === "S")) { e.preventDefault(); speichern(); }
  });
  // Ein anderes Notizen-Fenster hat gespeichert: Liste neu
  window.addEventListener("storage", (e) => { if (e.key === SCHLUESSEL) liste(); });
  window.addEventListener("hashchange", () => { if (location.hash === "#" + ANLEITUNG) anleitungZeigen(); });

  // Start: die Anleitung, wenn sie verlangt ist, sonst die neueste Notiz
  liste();
  if (location.hash === "#" + ANLEITUNG) anleitungZeigen();
  else if (notizen.length) oeffnen(notizen[0].name);
  else text.focus();
})();
