"use strict";
// Texte der Oberfläche auf Deutsch und Englisch – gemeinsame kleine Hilfe für alle Seiten des Daemons
// (Leiste, Suche, Einstellungen, Sperre, Einrichtung, Apps). Kein Framework, kein innerHTML.
//
// Jede Seite meldet ihre Texte an:  Texte.dazu({ "schluessel": "Deutsch" }, { "schluessel": "English" })
// Text holen:                        Texte.t("schluessel", { name: "wert" })   (Platzhalter {name})
// Elemente übersetzen:               data-t (Inhalt), data-t-title, data-t-label (aria-label),
//                                    data-t-placeholder  ->  Texte.anwenden(wurzel)
// Zeitpunkt und Größe (21.12.):       Texte.wann(wert, mitZeit), Texte.groesse(bytes) – überall dieselbe Form
// Sprache: Fragment der Seite (sprache=en, vom Daemon gesetzt) und danach state.sprache bzw. die Antwort der
// Seite; Texte.setzen(s) gibt true zurück, wenn sie sich geändert hat. Fehlt ein Text: Deutsch, sonst der Schlüssel.
(function () {
  const tabellen = { de: {}, en: {} };
  let sprache = "de";
  const frag = new URLSearchParams(location.hash.slice(1)).get("sprache");
  if (frag && frag in tabellen) sprache = frag;
  document.documentElement.lang = sprache;

  function dazu(de, en) {
    Object.assign(tabellen.de, de || {});
    Object.assign(tabellen.en, en || {});
  }

  function t(schluessel, werte) {
    let s = tabellen[sprache][schluessel];
    if (s === undefined) s = tabellen.de[schluessel];
    if (s === undefined) return schluessel;
    if (werte) s = s.replace(/\{(\w+)\}/g, (m, n) => (Object.prototype.hasOwnProperty.call(werte, n) ? String(werte[n]) : m));
    return s;
  }

  function anwenden(wurzel) {
    const r = wurzel || document;
    r.querySelectorAll("[data-t]").forEach((e) => { e.textContent = t(e.dataset.t); });
    r.querySelectorAll("[data-t-title]").forEach((e) => { e.title = t(e.dataset.tTitle); });
    r.querySelectorAll("[data-t-label]").forEach((e) => { e.setAttribute("aria-label", t(e.dataset.tLabel)); });
    r.querySelectorAll("[data-t-placeholder]").forEach((e) => { e.placeholder = t(e.dataset.tPlaceholder); });
    document.documentElement.lang = sprache;
  }

  function setzen(s) {
    if (!(s in tabellen) || s === sprache) return false;
    sprache = s;
    document.documentElement.lang = s;
    return true;
  }

  // Für Intl (Uhr, Datum, Zahlen): 24-Stunden-Uhr auch auf Englisch
  function locale() {
    return sprache === "en" ? "en-GB" : "de-DE";
  }

  dazu({ "wann.heute": "Heute, {zeit}", "wann.gestern": "Gestern, {zeit}",
    "groesse.byte": "{n}\u00a0Byte", "groesse.byte_1": "1\u00a0Byte" },
  { "wann.heute": "Today, {zeit}", "wann.gestern": "Yesterday, {zeit}",
    "groesse.byte": "{n}\u00a0bytes", "groesse.byte_1": "1\u00a0byte" });

  // Zeitpunkte überall gleich (21.12.; bis dahin je Seite anders: „02:59“, „Heute, 03:28“, „21. Dez., 03:28“,
  // „21.12.2026“): heute „Heute, 03:28“, gestern „Gestern, 03:28“, sonst „5. Dez. 2026, 03:28“, mit mitZeit false
  // nur „5. Dez. 2026“ (heute und gestern immer mit Uhrzeit). wert: Date, ISO-Text oder Sekunden seit 1970; leer
  // oder ungültig: "". Nur, wo der Zeitpunkt für sich steht (Spalte, nach einem Doppelpunkt), nicht mitten im Satz.
  function wann(wert, mitZeit) {
    if (wert === null || wert === undefined || wert === "") return "";
    const d = wert instanceof Date ? wert : new Date(typeof wert === "number" ? wert * 1000 : wert);
    if (isNaN(d.getTime())) return "";
    const zeit = d.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" });
    const tag = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
    const diff = Math.round((tag(new Date()) - tag(d)) / 86400000);
    if (diff === 0) return t("wann.heute", { zeit: zeit });
    if (diff === 1) return t("wann.gestern", { zeit: zeit });
    const datum = d.toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" });
    return mitZeit === false ? datum : datum + ", " + zeit;
  }

  // Größen überall gleich (21.12.; bis dahin „99 B“ in Dateien, „1012 Byte“ im Store): bis 999 Byte, dann KB, MB, GB
  // in 1000er-Schritten, KB unter 10 mit einer Nachkommastelle, MB und GB immer („1,2 MB“), mit festem Leerzeichen.
  function groesse(b) {
    const zahl = (x, n) => x.toLocaleString(locale(), { minimumFractionDigits: n, maximumFractionDigits: n });
    if (b < 1000) return b === 1 ? t("groesse.byte_1") : t("groesse.byte", { n: b });
    // Gerundet nie „1.000 KB“: ab 999,5 KB schon MB (ebenso GB)
    const kb = b / 1e3, mb = b / 1e6;
    if (kb < 999.5) return zahl(kb, kb < 9.95 ? 1 : 0) + "\u00a0KB";
    if (mb < 999.95) return zahl(mb, 1) + "\u00a0MB";
    return zahl(b / 1e9, 1) + "\u00a0GB";
  }

  window.Texte = { dazu: dazu, t: t, anwenden: anwenden, setzen: setzen, locale: locale, wann: wann, groesse: groesse,
    sprache: function () { return sprache; } };
})();
