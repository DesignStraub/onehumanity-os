"use strict";
// Neu laden mit F5 oder Strg+R (PLAN.md 3l, Befund vom 8.12.). cog lädt die Seite dann ohne Fragment neu, denn jede
// Seite nimmt Token und Angaben gleich beim Start aus der Adresse (history.replaceState). Ohne Token lehnte der
// Daemon jede Abfrage ab (401): Die Kachel blieb leer, und dem Sperrbildschirm fehlte das Passwortfeld.
// Deshalb steht dieses Skript in jeder Seite des Daemons als erstes. Es merkt sich das Fragment im sessionStorage und
// setzt es nach dem Neuladen wieder in die Adresse, bevor die anderen Skripte es lesen. sessionStorage gehört nur zu
// dieser Seite in diesem cog-Prozess (Origin des Daemons, im Speicher, mit dem Prozess weg); jede Kachel und jede
// Fläche ist ein eigener Prozess. Öffnet der Daemon die Seite neu, ersetzt das neue Fragment das gemerkte.
(function () {
  const SCHLUESSEL = "onehumanity-fragment";
  try {
    if (location.hash.length > 1) {
      sessionStorage.setItem(SCHLUESSEL, location.hash);
    } else {
      const f = sessionStorage.getItem(SCHLUESSEL);
      if (f && f.charAt(0) === "#") history.replaceState(history.state, "", location.pathname + location.search + f);
    }
  } catch (e) {
    // ohne sessionStorage wie vorher: Neu laden geht dann nicht
  }
})();
