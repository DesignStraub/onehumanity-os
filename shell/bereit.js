"use strict";
// Vorschlag 10 (PLAN.md 3l): Eine System-Kachel meldet dem Daemon, dass ihre Seite mit Inhalt gezeichnet hat. Bis
// dahin liegt ihr Fenster unsichtbar in seinem Feld (höchstens 1,5 s), damit kein leeres Bild aufblitzt; beim Wechsel
// auf einen neuen Desktop bleibt so lange der bisherige stehen.
// Steht vor dem Skript der Seite: liest das Token aus dem Fragment, bevor die Seite es aus der Adresse entfernt.
//   Bereit.melden()  nach dem ersten Zeichnen mit Inhalt (auch mit einer Fehlermeldung); weitere Aufrufe tun nichts.
//                    Sendet erst, wenn die Stylesheets gelten, und nach dem nächsten Bild (zwei
//                    requestAnimationFrame): Dann hat der Compositor es.
//   Bereit.sofort()  ohne auf ein Bild zu warten, bevor die Seite sich wegnavigiert (PDF in der Ansicht). Promise,
//                    erfüllt nach der Antwort oder einem Fehler.
window.Bereit = (function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token") || "";
  let gemeldet = false;

  function senden() {
    return fetch("/api/bereit", { method: "POST", headers: { "X-OneHumanity-Token": token }, cache: "no-store" })
      .then(() => {}, () => {});
  }
  // Das erste sichtbare Bild soll den fertigen Stil zeigen (Befund 8.12., test_bereit, Einstellungen): Fragte die Seite
  // schon vor ihren Stylesheets nach Maßen, rechnete WebKit mit dem Grundstil des Browsers. Kamen die Stylesheets
  // danach, liefen Übergänge (transition) von dort zum eigenen Stil, und das erste Bild zeigte helle Knöpfe und
  // blassen Text. Deshalb erst melden, wenn alle Stylesheets gelten (höchstens 1 s warten), und Übergänge, die dann
  // noch laufen, gleich beenden. Animationen (keyframes) bleiben, wie sie sind.
  function stileDa() {
    return Array.prototype.every.call(document.querySelectorAll('link[rel="stylesheet"]'), (l) => l.sheet);
  }
  function uebergaengeBeenden() {
    if (!document.getAnimations || !window.CSSTransition) return;
    document.getAnimations().forEach((a) => {
      if (a instanceof window.CSSTransition) {
        try { a.finish(); } catch (e) { /* schon vorbei */ }
      }
    });
  }
  function nachStil(bis) {
    if (!stileDa() && performance.now() < bis) {
      requestAnimationFrame(() => nachStil(bis));
      return;
    }
    requestAnimationFrame(() => {
      uebergaengeBeenden();
      requestAnimationFrame(senden);
    });
  }
  function melden() {
    if (gemeldet) return;
    gemeldet = true;
    nachStil(performance.now() + 1000);
  }
  function sofort() {
    if (gemeldet) return Promise.resolve();
    gemeldet = true;
    return senden();
  }
  return { melden: melden, sofort: sofort };
})();
