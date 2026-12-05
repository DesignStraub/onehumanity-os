"use strict";
// Bewegung: kleine eigene Animations-Hilfe für die Leiste (kein Framework, kein Build-Schritt, keine fremde
// Quelle). Nutzt nur die Web Animations API (Element.animate). Aus, wenn die Einstellung "Animationen" aus ist
// oder das System weniger Bewegung wünscht (prefers-reduced-motion).
//
//   Bewegung.flip(behaelter, auswahl, aendern, {hintergrund})
//     FLIP: Lage aller sichtbaren Elemente (CSS-Auswahl im Behälter) merken (First), aendern() ausführen,
//     neu messen (Last), den Unterschied umkehren (Invert) und abspielen (Play). Neue Elemente blenden ein,
//     verschwundene blenden als Abbild an ihrer alten Stelle aus. "hintergrund" ist eine absolut liegende
//     Fläche im Behälter (die Leiste selbst): sie gleitet von der alten auf die neue Breite.
//   Bewegung.einblenden(element)
//   Bewegung.gleiten(element, dx)          – von dx Pixeln seitlich her einblenden (Menüs)
//   Bewegung.ausblenden(element, fertig)   – ausblenden, danach fertig() (ohne Animation sofort)
//   Bewegung.setzen(an)     – Einstellung "Animationen"
window.Bewegung = (function () {
  const DAUER = 240;
  const KURVE = "cubic-bezier(.2, .8, .2, 1)";
  const wenig = window.matchMedia ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  let erlaubt = true;

  function an() {
    return erlaubt && !(wenig && wenig.matches) && typeof Element.prototype.animate === "function";
  }

  function laufende(e) {
    return typeof e.getAnimations === "function" ? e.getAnimations() : [];
  }

  // display:none (auch über einen Vorfahren) ergibt ein leeres Rechteck
  function lage(e) {
    if (!e.isConnected) return null;
    const r = e.getBoundingClientRect();
    return r.width > 0 || r.height > 0 ? r : null;
  }

  function einblenden(e, dauer) {
    if (!an() || !e.isConnected) return null;
    return e.animate([{ opacity: 0, transform: "scale(.9)" }, { opacity: 1, transform: "none" }],
      { duration: dauer || DAUER, easing: KURVE });
  }

  function gleiten(e, dx) {
    if (!an() || !e.isConnected) return null;
    return e.animate([{ opacity: 0, transform: "translateX(" + dx + "px)" }, { opacity: 1, transform: "none" }],
      { duration: DAUER, easing: KURVE });
  }

  function ausblenden(e, fertig) {
    laufende(e).forEach((a) => a.cancel());
    if (!an() || !e.isConnected) {
      fertig();
      return;
    }
    const anim = e.animate([{ opacity: 1 }, { opacity: 0 }], { duration: DAUER * 0.6, easing: "ease-in" });
    anim.onfinish = fertig;
    anim.oncancel = fertig;
  }

  // Abbild (ohne IDs, ohne Klicks, für Vorleser versteckt) an der alten Stelle ausblenden
  function abbildAusblenden(e, r, behaelter) {
    const a = e.cloneNode(true);
    a.removeAttribute("id");
    a.querySelectorAll("[id]").forEach((k) => k.removeAttribute("id"));
    a.setAttribute("aria-hidden", "true");
    a.hidden = false;
    a.classList.add("abbild");
    const c = behaelter.getBoundingClientRect();
    const s = a.style;                       // CSSOM: mit der CSP (style-src 'self') erlaubt
    s.position = "absolute";
    s.left = (r.left - c.left) + "px";
    s.top = (r.top - c.top) + "px";
    s.width = r.width + "px";
    s.height = r.height + "px";
    s.margin = "0";
    s.pointerEvents = "none";
    behaelter.appendChild(a);
    const anim = a.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "scale(.9)" }],
      { duration: DAUER * 0.7, easing: "ease-in" });
    const weg = () => a.remove();
    anim.onfinish = weg;
    anim.oncancel = weg;
  }

  function flip(behaelter, auswahl, aendern, opt) {
    if (!an()) {
      aendern();
      return;
    }
    const hg = (opt && opt.hintergrund) || null;
    const vorher = new Map();
    behaelter.querySelectorAll(auswahl).forEach((e) => {
      const r = lage(e);
      if (r) vorher.set(e, r);
    });
    const hgVorher = hg ? lage(hg) : null;
    // Laufende Bewegungen beenden: die neue Lage wird ohne Verschiebung gemessen (die alte mit, s. o.)
    vorher.forEach((_r, e) => laufende(e).forEach((a) => a.cancel()));
    if (hg) laufende(hg).forEach((a) => a.cancel());

    aendern();

    const nachher = new Set();
    behaelter.querySelectorAll(auswahl).forEach((e) => {
      const b = lage(e);
      if (!b) return;
      nachher.add(e);
      const a = vorher.get(e);
      if (!a) {
        einblenden(e);
        return;
      }
      const dx = a.left - b.left, dy = a.top - b.top;
      if (Math.abs(dx) < 0.5 && Math.abs(dy) < 0.5) return;
      e.animate([{ transform: "translate(" + dx + "px, " + dy + "px)" }, { transform: "none" }],
        { duration: DAUER, easing: KURVE });
    });
    vorher.forEach((r, e) => {
      if (!nachher.has(e)) abbildAusblenden(e, r, behaelter);
    });
    if (hg && hgVorher) {
      const b = lage(hg);
      if (b) {
        const l = hgVorher.left - b.left, re = b.right - hgVorher.right;
        if (Math.abs(l) >= 0.5 || Math.abs(re) >= 0.5) {
          hg.animate([{ left: l + "px", right: re + "px" }, { left: "0px", right: "0px" }],
            { duration: DAUER, easing: KURVE });
        }
      }
    }
  }

  return {
    setzen: function (b) { erlaubt = !!b; },
    an: an,
    einblenden: einblenden,
    gleiten: gleiten,
    ausblenden: ausblenden,
    flip: flip,
  };
})();
