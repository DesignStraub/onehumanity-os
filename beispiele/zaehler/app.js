"use strict";
// Zähler – Beispiel-App für den App-Store von One Humanity OS.
// Kein Netz ("domains": []), kein Inline-Script: Das System setzt eine strenge CSP in jede HTML-Datei.
// Der Stand liegt im localStorage der App; das System hebt ihn je App auf dem Gerät auf.
const SCHLUESSEL = "stand";
const wert = document.getElementById("wert");

let stand = Number.parseInt(localStorage.getItem(SCHLUESSEL) || "0", 10);
if (!Number.isSafeInteger(stand)) stand = 0;

function setzen(neu) {
  stand = neu;
  wert.textContent = String(stand);
  localStorage.setItem(SCHLUESSEL, String(stand));
}

document.getElementById("plus").addEventListener("click", () => setzen(stand + 1));
document.getElementById("minus").addEventListener("click", () => setzen(stand - 1));
document.getElementById("null").addEventListener("click", () => setzen(0));
document.addEventListener("keydown", (e) => {
  if (e.altKey || e.ctrlKey || e.metaKey) return;
  const schritt = { "+": 1, "ArrowUp": 1, "-": -1, "ArrowDown": -1 }[e.key];
  if (schritt) setzen(stand + schritt);
  else if (e.key === "0") setzen(0);
  else return;
  e.preventDefault();
});
setzen(stand);
