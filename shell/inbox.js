"use strict";
// Inbox (Updater U6b): Nachrichten des Systems. Eigenes Token (Rolle "inbox"): nur inbox.liste, inbox.gelesen,
// inbox.entfernen, energie.neustart und einstellungen.oeffnen; für App-Updates (U7b) dazu update.apps_installieren
// und store.oeffnen. Nachrichten schreibt nur der Daemon. Alles mit textContent, nie als HTML.
(function () {
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", "/inbox");
  const $ = (id) => document.getElementById(id);
  const T = (k, w) => window.Texte.t(k, w);

  window.Texte.dazu({
    "inbox.titel": "Inbox", "inbox.unter": "Nachrichten des Systems", "inbox.leer": "Keine Nachrichten",
    "inbox.os": "Neu in Version {v}", "inbox.os_ohne": "Version {v} ist jetzt aktiv.",
    "inbox.debian": "Debian {v}",
    "inbox.debian_text": "Debian wurde von {von} auf {v} aktualisiert: Fehlerbehebungen und Sicherheitsupdates.",
    "inbox.neustart": "Neustart empfohlen",
    "inbox.neustart1": "Ein Sicherheitsupdate wartet seit {d} Tagen. Es wirkt erst nach einem Neustart.",
    "inbox.neustart_n": "{n} Sicherheitsupdates warten seit {d} Tagen. Sie wirken erst nach einem Neustart.",
    "inbox.jetzt": "Jetzt neu starten", "inbox.wirklich": "Wirklich neu starten?",
    "inbox.updates": "Updates", "inbox.entfernen": "Ausblenden", "inbox.fehler": "Inbox nicht erreichbar: {m}",
    "inbox.sprung": "Debian {v} „{c}“ ist erschienen", "inbox.sprung_ohne": "Debian „{c}“ ist erschienen",
    "inbox.sprung_text": "Dieses Gerät bleibt bei Debian „{von}“ und bekommt dort weiter Sicherheitsupdates. Der Umstieg ist auf diesem Gerät noch nicht möglich.",
    "inbox.bereit_frage": "Für einen späteren Umstieg",
    "inbox.platz": "Freier Speicher: {f}\u00a0GB (nötig: {n}\u00a0GB)", "inbox.platz_unbekannt": "Freier Speicher: unbekannt",
    "inbox.netz_ja": "Am Netzteil", "inbox.netz_nein": "Im Akkubetrieb",
    "inbox.netz_unbekannt": "Netzteil: unbekannt",
    "inbox.apps": "App-Updates", "inbox.apps_alle": "Alle installieren", "inbox.apps_laeuft": "Wird installiert …",
    "inbox.apps_n1": "1 Update installieren", "inbox.apps_n": "{n} Updates installieren",
    "inbox.apps_rechte": "neue Rechte", "inbox.apps_ansehen": "Ansehen",
    "inbox.apps_rechte_text": "Updates mit neuen Rechten bestätigst du einzeln im App-Store.",
  }, {
    "inbox.titel": "Inbox", "inbox.unter": "Messages from the system", "inbox.leer": "No messages",
    "inbox.os": "New in version {v}", "inbox.os_ohne": "Version {v} is now active.",
    "inbox.debian": "Debian {v}",
    "inbox.debian_text": "Debian was updated from {von} to {v}: bug fixes and security updates.",
    "inbox.neustart": "Restart recommended",
    "inbox.neustart1": "A security update has been waiting for {d} days. It takes effect after a restart.",
    "inbox.neustart_n": "{n} security updates have been waiting for {d} days. They take effect after a restart.",
    "inbox.jetzt": "Restart now", "inbox.wirklich": "Really restart?",
    "inbox.updates": "Updates", "inbox.entfernen": "Dismiss", "inbox.fehler": "Inbox not reachable: {m}",
    "inbox.sprung": "Debian {v} “{c}” is out", "inbox.sprung_ohne": "Debian “{c}” is out",
    "inbox.sprung_text": "This device stays on Debian “{von}” and keeps getting security updates there. Upgrading is not possible on this device yet.",
    "inbox.bereit_frage": "For a later upgrade",
    "inbox.platz": "Free storage: {f}\u00a0GB (needed: {n}\u00a0GB)", "inbox.platz_unbekannt": "Free storage: unknown",
    "inbox.netz_ja": "Connected to power", "inbox.netz_nein": "On battery",
    "inbox.netz_unbekannt": "Power adapter: unknown",
    "inbox.apps": "App updates", "inbox.apps_alle": "Install all", "inbox.apps_laeuft": "Installing …",
    "inbox.apps_n1": "Install 1 update", "inbox.apps_n": "Install {n} updates",
    "inbox.apps_rechte": "new permissions", "inbox.apps_ansehen": "View",
    "inbox.apps_rechte_text": "Confirm updates with new permissions one by one in the App Store.",
  });
  window.Texte.anwenden(document);

  function el(tag, props, kinder) {
    const e = document.createElement(tag);
    Object.assign(e, props || {});
    (kinder || []).forEach((k) => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k));
    return e;
  }
  async function befehl(name, args) {
    const r = await fetch("/api/befehle/" + name, { method: "POST", cache: "no-store",
      headers: { "X-OneHumanity-Token": token, "Content-Type": "application/json" }, body: JSON.stringify(args || {}) });
    let d = null;
    try { d = await r.json(); } catch (e) { /* leer */ }
    if (!r.ok) throw new Error((d && d.error && d.error.message) || "HTTP " + r.status);
    return d.ergebnis;
  }
  // Knopf mit Rückfrage: erst nach einem zweiten Klick innerhalb von 4 s
  function zweiSchritte(b, frage, aktion) {
    let scharf = 0;
    const text = b.textContent;
    b.addEventListener("click", () => {
      if (scharf) {
        clearTimeout(scharf);
        scharf = 0;
        b.textContent = text;
        b.classList.remove("bestaetigen");
        aktion();
        return;
      }
      b.textContent = T(frage);
      b.classList.add("bestaetigen");
      scharf = setTimeout(() => { scharf = 0; b.textContent = text; b.classList.remove("bestaetigen"); }, 4000);
    });
  }
  function datum(sek) {
    return new Date(sek * 1000).toLocaleDateString(window.Texte.locale(), { day: "numeric", month: "short", year: "numeric" });
  }
  const gross = (c) => (c ? c.charAt(0).toUpperCase() + c.slice(1) : "");
  const gb = (b) => (b / 1e9).toLocaleString(window.Texte.locale(), { maximumFractionDigits: 1 });
  // Ein Punkt der Bereitschaft: ok true ✓, false ✗, null unbekannt
  function punkt(ok, text) {
    return el("li", { className: ok === true ? "ok" : ok === false ? "nein" : "" }, [
      el("span", { className: "zeichen" }, [ok === true ? "✓" : ok === false ? "✗" : "–"]), el("span", {}, [text])]);
  }
  function fehler(e) {
    $("fehler").textContent = e ? T("inbox.fehler", { m: e.message || String(e) }) : "";
    $("fehler").hidden = !e;
  }
  // App-Updates (U7b): je App Name und Versionen; mit neuen Rechten nur „Ansehen“ im App-Store (einzeln bestätigen)
  let installiere = false;
  function appZeile(u) {
    const li = el("li", {}, [el("span", { className: "name" }, [u.titel]),
      el("span", { className: "version" }, [u.von + " → " + u.auf])]);
    if (u.rechte) {
      li.appendChild(el("span", { className: "rechte" }, [T("inbox.apps_rechte")]));
      const b = el("button", { type: "button", className: "klein leer" }, [T("inbox.apps_ansehen")]);
      b.addEventListener("click", () => befehl("store.oeffnen", { repo: u.repo }).catch(fehler));
      li.appendChild(b);
    }
    return li;
  }
  // Keine Erfolgsmeldung: die Karte schrumpft oder verschwindet. Nur was nicht ging, steht danach oben (ohne die
  // Updates mit neuen Rechten – die nennt die Karte selbst).
  function alleInstallieren(b) {
    installiere = true;
    b.disabled = true;
    b.textContent = T("inbox.apps_laeuft");
    befehl("update.apps_installieren").then(
      (erg) => (erg.uebrig || []).filter((u) => !u.rechte).map((u) => u.titel + ": " + u.grund).join(" · "),
      (e) => e.message || String(e)
    ).then((text) => {
      installiere = false;
      key = "";
      return laden().then(() => {
        if (text) { $("fehler").textContent = text; $("fehler").hidden = false; }
      });
    });
  }

  function karte(n) {
    const titel = n.art === "os" ? T("inbox.os", { v: n.version }) : n.art === "debian" ? T("inbox.debian", { v: n.nach })
      : n.art === "sprung" ? (n.version ? T("inbox.sprung", { v: n.version.split(".")[0], c: gross(n.codename) })
        : T("inbox.sprung_ohne", { c: gross(n.codename) }))
      : n.art === "apps" ? T("inbox.apps")
      : T("inbox.neustart");
    const li = el("li", { className: "karte" + (n.gelesen ? "" : " neu") + (n.art === "neustart" ? " wichtig" : "") }, [
      el("div", { className: "zeile" }, [el("span", { className: "titel" }, [titel]), el("span", { className: "zeit" }, [datum(n.zeit)])]),
    ]);
    const aktionen = el("div", { className: "aktionen" });
    if (n.art === "os") {
      if ((n.punkte || []).length) li.appendChild(el("ul", { className: "punkte" }, n.punkte.map((p) => el("li", {}, [p]))));
      else li.appendChild(el("p", {}, [T("inbox.os_ohne", { v: n.version })]));
      if (n.details) li.appendChild(el("p", { className: "details" }, [n.details]));
    } else if (n.art === "debian") {
      li.appendChild(el("p", {}, [T("inbox.debian_text", { von: n.von, v: n.nach })]));
    } else if (n.art === "sprung") {
      // Großer Sprung (U7a): nur ein Angebot zum Lesen; die Bereitschaft rechnet der Daemon bei jeder Abfrage neu
      li.appendChild(el("p", {}, [T("inbox.sprung_text", { von: gross(n.von) })]));
      const b = n.bereit;
      if (b) {
        li.appendChild(el("p", { className: "frage" }, [T("inbox.bereit_frage")]));
        li.appendChild(el("ul", { className: "bereit" }, [
          b.platz_frei == null ? punkt(null, T("inbox.platz_unbekannt"))
            : punkt(b.platz_ok, T("inbox.platz", { f: gb(b.platz_frei), n: gb(b.platz_noetig) })),
          punkt(b.netzteil, b.netzteil == null ? T("inbox.netz_unbekannt") : T(b.netzteil ? "inbox.netz_ja" : "inbox.netz_nein")),
        ]));
      }
    } else if (n.art === "neustart") {
      const tage = Math.max(0, Math.floor((Date.now() / 1000 - n.zeit) / 86400));
      li.appendChild(el("p", {}, [n.sicherheit === 1 ? T("inbox.neustart1", { d: tage }) : T("inbox.neustart_n", { n: n.sicherheit, d: tage })]));
      const neu = el("button", { type: "button", className: "klein haupt" }, [T("inbox.jetzt")]);
      zweiSchritte(neu, "inbox.wirklich", () => befehl("energie.neustart").catch(fehler));
      const mehr = el("button", { type: "button", className: "klein" }, [T("inbox.updates")]);
      mehr.addEventListener("click", () => befehl("einstellungen.oeffnen", { bereich: "updates" }).catch(fehler));
      aktionen.append(neu, mehr);
    } else if (n.art === "apps") {
      li.appendChild(el("ul", { className: "apps" }, n.updates.map(appZeile)));
      if (n.updates.some((u) => u.rechte)) li.appendChild(el("p", {}, [T("inbox.apps_rechte_text")]));
      // Der Knopf sagt, was er tut: Bleiben Updates mit neuen Rechten liegen, nennt er die Zahl, die er installiert
      // (bis 21.12. stand „Alle installieren“ über einer App, die danach übrig blieb)
      const ohne = n.updates.filter((u) => !u.rechte).length;
      if (ohne) {
        const text = ohne === n.updates.length ? T("inbox.apps_alle") : ohne === 1 ? T("inbox.apps_n1") : T("inbox.apps_n", { n: ohne });
        const alle = el("button", { type: "button", className: "klein haupt" }, [installiere ? T("inbox.apps_laeuft") : text]);
        alle.disabled = installiere;
        alle.addEventListener("click", () => alleInstallieren(alle));
        aktionen.appendChild(alle);
      }
    }
    if (n.art !== "neustart") {
      const weg = el("button", { type: "button", className: "klein leer" }, [T("inbox.entfernen")]);
      weg.addEventListener("click", () => befehl("inbox.entfernen", { kennung: n.id }).then(zeigen, fehler));
      aktionen.appendChild(weg);
    }
    li.appendChild(aktionen);
    return li;
  }

  let key = "";
  function zeigen(stand) {
    fehler(null);
    const k = JSON.stringify([stand.nachrichten, window.Texte.sprache()]);
    if (k !== key) {
      key = k;
      $("liste").replaceChildren(...stand.nachrichten.map(karte));
      $("leer").hidden = stand.nachrichten.length > 0;
    }
    // Gezeigt = gelesen; der Punkt bleibt bis zum nächsten Laden sichtbar (die Leiste verliert ihren sofort)
    if (stand.ungelesen > 0 && !document.hidden) befehl("inbox.gelesen").catch(fehler);
  }
  function laden() {
    return befehl("inbox.liste").then(zeigen, fehler);
  }
  laden().then(() => window.Bereit.melden());   // erstes Bild mit Inhalt (Vorschlag 10)
  setInterval(() => { if (!document.hidden) laden(); }, 10000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) laden(); });
})();
