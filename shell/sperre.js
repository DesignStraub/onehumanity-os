"use strict";
// Sperrbildschirm (eigene Seite des Daemons, eigenes Token, Rolle "sperre"). Zeigt Uhr, Datum und ein Passwortfeld –
// ohne gesetztes Passwort nur einen Knopf. Keine Nutzernamen: das Passwort gehört zum Gerät.
// Spricht nur mit GET /api/sperre (Long-Poll auf Sperren/Entsperren), GET /api/sperre/bild und
// POST /api/befehle/sperre.entsperren. Der Daemon versteckt die Seite nach dem Entsperren selbst.
(function () {
  const frag = new URLSearchParams(location.hash.slice(1));
  const TOKEN = frag.get("token") || "";
  history.replaceState(null, "", "/sperre");            // Token nicht in der Adresse stehen lassen
  const $ = (id) => document.getElementById(id);
  const T = (k, w) => Texte.t(k, w);
  const HINTERGRUENDE = ["schwarz", "nacht", "graphit", "daemmerung", "wald", "meer"];

  Texte.dazu({
    "sperre.passwort": "Passwort",
    "sperre.entsperren": "Entsperren",
    "sperre.falsch": "Falsches Passwort",
    "sperre.warten": "Zu viele Versuche – noch {s}\u00a0s",
    "sperre.verbindung": "Keine Verbindung zum System – gleich noch einmal",
  }, {
    "sperre.passwort": "Password",
    "sperre.entsperren": "Unlock",
    "sperre.falsch": "Wrong password",
    "sperre.warten": "Too many attempts – wait {s}\u00a0s",
    "sperre.verbindung": "No connection to the system – try again in a moment",
  });

  let zustand = null;        // letzte Antwort von GET /api/sperre
  let seq = -1;
  let bildNr = -1, bildUrl = null;
  let wartenTimer = 0, wartenBis = 0;
  let sendet = false;
  let gesperrtSeit = 0;      // ohne Passwort: Tasten erst kurz nach dem Sperren annehmen (nicht die von Super+L)

  async function api(method, pfad, body) {
    const kopf = { "X-OneHumanity-Token": TOKEN };
    if (body) kopf["Content-Type"] = "application/json";
    const r = await fetch(pfad, { method, headers: kopf, body: body ? JSON.stringify(body) : undefined, cache: "no-store" });
    let d = null;
    try { d = await r.json(); } catch (e) { d = null; }
    if (!r.ok) {
      const f = new Error((d && d.error && d.error.message) || "HTTP " + r.status);
      f.status = r.status;
      throw f;
    }
    return d;
  }

  // --- Uhr: Zeitzone vom Daemon (die Webview kennt nur die Zone ihres Starts) -----------------------------
  const formate = {};
  function format(d, opt, zone) {
    const loc = Texte.locale();
    const k = JSON.stringify([loc, opt, zone || ""]);
    let f = formate[k];
    if (!f) {
      try {
        f = new Intl.DateTimeFormat(loc, Object.assign({}, opt, zone ? { timeZone: zone } : {}));
      } catch (e) {
        f = new Intl.DateTimeFormat(loc, opt);          // unbekannte Zone: Ortszeit der Webview
      }
      formate[k] = f;
    }
    return f.format(d);
  }
  let uhrTimer = 0;
  function uhr() {
    clearTimeout(uhrTimer);
    const jetzt = new Date();
    const zone = (zustand && zustand.uhr && zustand.uhr.zeitzone) || null;
    $("zeit").textContent = format(jetzt, { hour: "2-digit", minute: "2-digit" }, zone);
    $("datum").textContent = format(jetzt, { weekday: "long", day: "numeric", month: "long" }, zone);
    uhrTimer = setTimeout(uhr, 60000 - (jetzt.getTime() % 60000) + 25);
  }

  // --- Hintergrund: mitgelieferter Verlauf oder eigenes Bild (blob:, nie eine fremde Quelle) ----------------
  async function hintergrund(z) {
    let name = z.hintergrund;
    if (name === "bild") {
      if (z.bild_nr !== bildNr || !bildUrl) {
        try {
          const r = await fetch("/api/sperre/bild", { headers: { "X-OneHumanity-Token": TOKEN }, cache: "no-store" });
          if (!r.ok) throw new Error("HTTP " + r.status);
          const neu = URL.createObjectURL(await r.blob());
          if (bildUrl) URL.revokeObjectURL(bildUrl);
          bildUrl = neu;
          bildNr = z.bild_nr;
        } catch (e) {
          bildUrl = null;
        }
      }
      if (bildUrl) {
        document.body.className = "mit-bild";
        $("bild").style.backgroundImage = 'url("' + bildUrl + '")';
        return;
      }
      name = "schwarz";
    }
    document.body.className = "hg-" + (HINTERGRUENDE.indexOf(name) >= 0 ? name : "schwarz");
    $("bild").style.backgroundImage = "";
  }

  // --- Feld, Hinweis, Wartezeit ---------------------------------------------------------------------------
  function hinweis(text, fehler) {
    $("hinweis").textContent = text || "";
    $("hinweis").classList.toggle("fehler", !!fehler);
  }
  function feldText() {
    $("feld").classList.toggle("hat-text", $("passwort").value.length > 0);
  }
  function leeren() {
    $("passwort").value = "";
    feldText();
  }
  function wackeln() {
    const f = $("feld");
    f.classList.remove("wackeln");
    void f.offsetWidth;                                  // Animation neu starten
    f.classList.add("wackeln");
  }
  function fokus() {
    if (!zustand || !zustand.gesperrt) return;
    if (zustand.passwort) {
      if (!$("passwort").disabled) $("passwort").focus();
    } else {
      $("entsperren").focus();
    }
  }
  function warten(s) {
    clearInterval(wartenTimer);
    wartenBis = Date.now() + s * 1000;
    const tick = () => {
      const rest = Math.ceil((wartenBis - Date.now()) / 1000);
      const wartet = rest > 0;
      $("passwort").disabled = wartet;
      $("feld").classList.toggle("wartet", wartet);
      if (!wartet) {
        clearInterval(wartenTimer);
        hinweis("");
        fokus();
        return;
      }
      hinweis(T("sperre.warten", { s: rest }), true);
    };
    tick();
    wartenTimer = setInterval(tick, 500);
  }
  function ansicht() {
    const mitPasswort = !!(zustand && zustand.passwort);
    $("feld").hidden = !mitPasswort;
    $("entsperren").hidden = mitPasswort;
  }

  function uebernehmen(z, neu) {
    const sprachwechsel = Texte.setzen(z.sprache || "de");
    zustand = z;
    if (sprachwechsel) {
      for (const k in formate) delete formate[k];
    }
    Texte.anwenden(document);
    hintergrund(z);
    uhr();
    ansicht();
    if (neu) {
      leeren();
      hinweis("");
      if (z.gesperrt) gesperrtSeit = Date.now();
    }
    if (z.gesperrt && z.warten > 0) warten(z.warten);
    else if (Date.now() >= wartenBis) { $("passwort").disabled = false; $("feld").classList.remove("wartet"); }
    fokus();
  }

  async function entsperren(e) {
    if (e) e.preventDefault();
    if (sendet || !zustand || !zustand.gesperrt) return;
    const mitPasswort = !!zustand.passwort;
    const pw = $("passwort").value;
    if (mitPasswort && !pw) return;
    sendet = true;
    try {
      await api("POST", "/api/befehle/sperre.entsperren", mitPasswort ? { passwort: pw } : {});
      leeren();
      hinweis("");
    } catch (f) {
      leeren();
      if (f.status === 403) {
        hinweis(T("sperre.falsch"), true);
        wackeln();
      } else if (f.status !== 429) {
        hinweis(T("sperre.verbindung"), true);
      }
      // Nach einem Fehlversuch kann eine Wartezeit begonnen haben (ab dem fünften): gleich anzeigen
      try {
        const z = await api("GET", "/api/sperre");
        zustand = z;
        if (z.warten > 0) warten(z.warten);
      } catch (e2) { /* nächste Runde der Schleife */ }
    } finally {
      sendet = false;
      fokus();
    }
  }

  // --- Ereignisse ---------------------------------------------------------------------------------------
  $("form").addEventListener("submit", entsperren);
  $("passwort").addEventListener("input", () => {
    feldText();
    if ($("hinweis").classList.contains("fehler") && Date.now() >= wartenBis) hinweis("");
  });
  document.addEventListener("keydown", (e) => {
    if (!zustand || !zustand.gesperrt) return;
    if (e.key === "Escape") {
      leeren();
      return;
    }
    if (zustand.passwort) {
      // Tippen geht immer ins Feld, auch wenn der Fokus kurz woanders lag
      if (document.activeElement !== $("passwort") && e.key.length === 1 && !e.ctrlKey && !e.altKey && !e.metaKey) fokus();
      return;
    }
    // Ohne Passwort: jede Taste (außer Umschalt-/Steuertasten) entsperrt – nicht die Tasten von Super+L selbst
    const steuer = ["Shift", "Control", "Alt", "AltGraph", "Meta", "OS", "Super", "Hyper", "CapsLock", "Tab"];
    if (e.repeat || steuer.indexOf(e.key) >= 0 || Date.now() - gesperrtSeit < 800) return;
    if (e.key !== "Enter" && e.key !== " ") entsperren(e);
  });
  window.addEventListener("focus", fokus);
  document.addEventListener("mousedown", (e) => {
    // Klick daneben: Fokus bleibt im Feld
    if (zustand && zustand.passwort && e.target !== $("passwort")) {
      e.preventDefault();
      fokus();
    }
  });

  async function schleife() {
    for (;;) {
      try {
        const z = await api("GET", "/api/sperre?seit=" + seq);
        const neu = z.seq !== seq;
        seq = z.seq;
        uebernehmen(z, neu);
      } catch (e) {
        await new Promise((ok) => setTimeout(ok, 2000));
      }
    }
  }
  uhr();
  schleife();
})();
