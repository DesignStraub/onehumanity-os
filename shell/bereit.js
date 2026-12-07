"use strict";
// Vorschlag 10 (PLAN.md 3l): Eine System-Kachel meldet dem Daemon, dass ihre Seite mit Inhalt gezeichnet hat. Bis
// dahin liegt ihr Fenster unsichtbar in seinem Feld (höchstens 1,5 s), damit kein leeres Bild aufblitzt; beim Wechsel
// auf einen neuen Desktop bleibt so lange der bisherige stehen.
// Steht vor dem Skript der Seite: liest das Token aus dem Fragment, bevor die Seite es aus der Adresse entfernt.
//   Bereit.melden()  nach dem ersten Zeichnen mit Inhalt (auch mit einer Fehlermeldung); weitere Aufrufe tun nichts.
//                    Sendet erst nach dem nächsten Bild (zwei requestAnimationFrame): Dann hat der Compositor es.
//   Bereit.sofort()  ohne auf ein Bild zu warten, bevor die Seite sich wegnavigiert (PDF in der Ansicht). Promise,
//                    erfüllt nach der Antwort oder einem Fehler.
window.Bereit = (function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token") || "";
  let gemeldet = false;

  function senden() {
    return fetch("/api/bereit", { method: "POST", headers: { "X-OneHumanity-Token": token }, cache: "no-store" })
      .then(() => {}, () => {});
  }
  function melden() {
    if (gemeldet) return;
    gemeldet = true;
    requestAnimationFrame(() => requestAnimationFrame(senden));
  }
  function sofort() {
    if (gemeldet) return Promise.resolve();
    gemeldet = true;
    return senden();
  }
  return { melden: melden, sofort: sofort };
})();
