"use strict";
// Texte der Oberfläche auf Deutsch und Englisch – gemeinsame kleine Hilfe für alle Seiten des Daemons
// (Leiste, Suche, Einstellungen, Sperre, Einrichtung, Apps). Kein Framework, kein innerHTML.
//
// Jede Seite meldet ihre Texte an:  Texte.dazu({ "schluessel": "Deutsch" }, { "schluessel": "English" })
// Text holen:                        Texte.t("schluessel", { name: "wert" })   (Platzhalter {name})
// Elemente übersetzen:               data-t (Inhalt), data-t-title, data-t-label (aria-label),
//                                    data-t-placeholder, data-t-tipp (data-tipp)  ->  Texte.anwenden(wurzel)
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
    r.querySelectorAll("[data-t-tipp]").forEach((e) => { e.dataset.tipp = t(e.dataset.tTipp); });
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

  window.Texte = { dazu: dazu, t: t, anwenden: anwenden, setzen: setzen, locale: locale,
    sprache: function () { return sprache; } };
})();
