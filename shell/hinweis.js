"use strict";
// Hinweis „Was ist neu?“ (Updater U6b). Eigenes Token (Rolle "hinweis"): nur inbox.oeffnen. Der Daemon zeigt die
// Seite ohne Fokus und schließt sie nach 8 s; ein Klick öffnet die Inbox (der Daemon schließt den Hinweis dabei).
(function () {
  const frag = new URLSearchParams(location.hash.slice(1));
  const token = frag.get("token");
  // wie ospaket.gueltige_version; sonst ohne Nummer
  const version = /^[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(-[a-z0-9]{1,24}(\.[a-z0-9]{1,24}){0,3})?$/.test(frag.get("version") || "")
    ? frag.get("version") : "";
  history.replaceState(null, "", "/hinweis");
  const T = (k, w) => window.Texte.t(k, w);
  window.Texte.dazu({ "hinweis.titel": "Was ist neu?", "hinweis.unter": "Version {v} ist da – ansehen",
    "hinweis.unter_ohne": "Eine neue Version ist da – ansehen" },
  { "hinweis.titel": "What’s new?", "hinweis.unter": "Version {v} is here – take a look",
    "hinweis.unter_ohne": "A new version is here – take a look" });
  window.Texte.anwenden(document);
  const karte = document.getElementById("karte");
  document.getElementById("unter").textContent = version ? T("hinweis.unter", { v: version }) : T("hinweis.unter_ohne");
  requestAnimationFrame(() => karte.classList.add("da"));
  setTimeout(() => karte.classList.remove("da"), 7600);          // der Daemon schließt nach 8 s
  karte.addEventListener("click", () => {
    fetch("/api/befehle/inbox.oeffnen", { method: "POST", cache: "no-store",
      headers: { "X-OneHumanity-Token": token, "Content-Type": "application/json" }, body: "{}" }).catch(() => {});
  });
})();
