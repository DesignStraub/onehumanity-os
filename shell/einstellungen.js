"use strict";
// Einstellungs-Kachel (F5). Eigenes Token (Rolle "einstellungen"): Zustand lesen und nur die Befehle
// ton.*, helligkeit.setzen, wlan.*, energie.*, suchmaschine.setzen. Die Kachel spricht nur mit dem Daemon;
// der Daemon gibt Systemänderungen an den root-Dienst weiter. Alles mit textContent, nie als HTML.
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/einstellungen");   // Token aus der Adresse entfernen
  const $ = (id) => document.getElementById(id);
  let zustand = null;
  let wlanWahl = null;      // gewähltes Netz {ssid, sicherheit}
  let ziehend = { ton: false, hell: false };

  function el(tag, props, kinder) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinder || []).forEach((k) => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k));
    return e;
  }
  async function api(method, pfad, body) {
    const h = { "X-OneHumanity-Token": token };
    if (body !== undefined) h["Content-Type"] = "application/json";
    const r = await fetch(pfad, { method, headers: h, body: body === undefined ? undefined : JSON.stringify(body) });
    const d = await r.json();
    if (!r.ok) throw new Error((d.error && d.error.message) || "HTTP " + r.status);
    return d;
  }
  const befehl = (name, args) => api("POST", "/api/befehle/" + name, args || {});

  let meldTimer = 0;
  function melden(text) {
    const m = $("meldung");
    m.textContent = text;
    m.classList.add("sichtbar");
    clearTimeout(meldTimer);
    meldTimer = setTimeout(() => m.classList.remove("sichtbar"), 3200);
  }
  async function tun(f, ok) {
    try { await f(); if (ok) melden(ok); await laden(); } catch (e) { melden(e.message); }
  }

  function karte(id, g, info) {
    const an = !!(g && g.verfuegbar);
    $(id).classList.toggle("aus", !an);
    return an ? info : (g && g.meldung) || "Nicht verfügbar";
  }

  function render() {
    const z = zustand, g = z.geraete || {};
    $("dienst-hinweis").hidden = z.dienst;
    $("dienst-hinweis").textContent = z.dienst ? "" : "Einstellungs-Dienst nicht erreichbar – " + (z.dienst_meldung || "");
    // Ton
    const t = g.ton || {};
    $("ton-info").textContent = karte("k-ton", t, t.stumm ? "Stumm" : t.lautstaerke + " %");
    $("ton-stumm").setAttribute("aria-checked", String(!!t.verfuegbar && !t.stumm));
    if (t.verfuegbar && !ziehend.ton) $("ton-regler").value = t.lautstaerke;
    // Helligkeit
    const h = g.helligkeit || {};
    $("hell-info").textContent = karte("k-hell", h, h.prozent + " %");
    if (h.verfuegbar && !ziehend.hell) $("hell-regler").value = h.prozent;
    // WLAN
    const w = g.wlan || {};
    $("wlan-info").textContent = karte("k-wlan", w, w.verbunden ? "Verbunden mit " + w.verbunden : "Nicht verbunden");
    // Suchmaschine
    const s = $("suchmaschinen");
    s.replaceChildren();
    z.suchmaschinen.forEach((m) => {
      const b = el("button", { type: "button" }, [m.titel]);
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(m.name === z.suchmaschine));
      b.addEventListener("click", () => tun(() => befehl("suchmaschine.setzen", { name: m.name }), "Suchmaschine: " + m.titel));
      s.appendChild(b);
    });
  }

  async function laden() {
    try {
      zustand = await api("GET", "/api/einstellungen");
      render();
    } catch (e) {
      melden("Verbindung: " + e.message);
    }
  }

  // Regler: während des Ziehens nur gedrosselt senden, am Ende sicher
  function regler(id, art, befehlName) {
    const r = $(id);
    let timer = 0;
    const senden = () => tun(() => befehl(befehlName, { prozent: Number(r.value) }));
    r.addEventListener("input", () => {
      ziehend[art] = true;
      clearTimeout(timer);
      timer = setTimeout(senden, 120);
    });
    r.addEventListener("change", () => {
      clearTimeout(timer);
      ziehend[art] = false;
      senden();
    });
  }
  regler("ton-regler", "ton", "ton.setzen");
  regler("hell-regler", "hell", "helligkeit.setzen");
  $("ton-stumm").addEventListener("click", () => {
    const an = $("ton-stumm").getAttribute("aria-checked") === "true";
    tun(() => befehl("ton.stumm", { stumm: an ? "an" : "aus" }));
  });

  // WLAN
  $("wlan-suchen").addEventListener("click", async () => {
    const b = $("wlan-suchen");
    b.disabled = true;
    b.textContent = "Suche …";
    try {
      const r = await api("GET", "/api/einstellungen/wlan");
      const ul = $("wlan-netze");
      ul.replaceChildren();
      r.netze.forEach((n) => {
        const li = el("li", {}, [el("span", { className: "n" }, [n.ssid]),
          el("span", { className: "s" }, [(n.sicherheit === "open" ? "offen" : "geschützt") + " · " + "●".repeat(n.staerke)])]);
        li.addEventListener("click", () => {
          wlanWahl = n;
          ul.querySelectorAll("li").forEach((x) => x.setAttribute("aria-selected", String(x === li)));
          $("wlan-form").hidden = false;
          $("wlan-pw").hidden = n.sicherheit === "open";
          if (n.sicherheit !== "open") $("wlan-pw").focus();
        });
        ul.appendChild(li);
      });
      if (!r.netze.length) melden("Keine Netze gefunden");
    } catch (e) {
      melden(e.message);
    } finally {
      b.disabled = false;
      b.textContent = "Netze suchen";
    }
  });
  $("wlan-form").addEventListener("submit", (e) => {
    e.preventDefault();
    if (!wlanWahl) return;
    const pw = $("wlan-pw").value;
    const args = { ssid: wlanWahl.ssid };
    if (wlanWahl.sicherheit !== "open") args.passwort = pw;
    $("wlan-pw").value = "";     // Passwort nicht im Feld stehen lassen
    tun(() => befehl("wlan.verbinden", args), "Verbunden mit " + wlanWahl.ssid);
  });

  // Energie: zweiter Klick innerhalb von 4 s bestätigt
  function zweiSchritte(id, text, frage, befehlName) {
    const b = $(id);
    let scharf = 0;
    b.addEventListener("click", () => {
      if (scharf) {
        clearTimeout(scharf);
        scharf = 0;
        b.textContent = text;
        b.classList.remove("bestaetigen");
        tun(() => befehl(befehlName));
        return;
      }
      b.textContent = frage;
      b.classList.add("bestaetigen");
      scharf = setTimeout(() => { scharf = 0; b.textContent = text; b.classList.remove("bestaetigen"); }, 4000);
    });
  }
  zweiSchritte("neustart", "Neu starten", "Wirklich neu starten?", "energie.neustart");
  zweiSchritte("ausschalten", "Ausschalten", "Wirklich ausschalten?", "energie.ausschalten");

  laden();
  // Gerätewerte können sich außerhalb ändern (Tasten am Gerät): alle 10 s nachsehen, nur wenn sichtbar
  setInterval(() => { if (!document.hidden) laden(); }, 10000);
})();
