"use strict";
// Bewegung: kleine eigene Animations-Hilfe für die Leiste (kein Framework, kein Build-Schritt, keine fremde
// Quelle). Nutzt nur die Web Animations API (Element.animate). Aus, wenn die Einstellung "Animationen" aus ist
// oder das System weniger Bewegung wünscht (prefers-reduced-motion).
//
//   Bewegung.flip(behaelter, auswahl, aendern, {hintergrund, senkrecht})
//     FLIP: Lage aller sichtbaren Elemente (CSS-Auswahl im Behälter) merken (First), aendern() ausführen,
//     neu messen (Last), den Unterschied umkehren (Invert) und abspielen (Play). Neue Elemente blenden ein,
//     verschwundene blenden als Abbild an ihrer alten Stelle aus. "hintergrund" ist eine absolut liegende
//     Fläche im Behälter (die Leiste selbst): sie gleitet von der alten auf die neue Breite.
//     Reihenfolge wie bei einem Dock (6.12.): erst blendet aus, was wegfällt, dann gleiten die übrigen, dann
//     blendet ein, was neu ist, in die schon offene Lücke. Vorher lief alles gleichzeitig, und gleitende Knöpfe
//     zogen durch verschwindende und neue hindurch (in Bildfolgen der Leiste gesehen).
//     Wird ein Element breiter (ein Knopf mehr im Feld der Aufteilungen), zeigt es sich erst in der alten Breite
//     und zieht beim Gleiten auf (clip-path). Sonst läge das Neue sofort unter dem Nachbarn, der noch wartet.
//     senkrecht (Leiste links oder rechts, PLAN.md 3zd): dasselbe in der Höhe (die Fläche gleitet auf die neue Höhe,
//     höher Gewordenes zieht nach unten auf).
//   Bewegung.einblenden(element)
//   Bewegung.gleiten(element, dx)          – von dx Pixeln seitlich her einblenden (Menüs)
//   Bewegung.ausblenden(element, fertig)   – ausblenden, danach fertig() (ohne Animation sofort)
//   Bewegung.setzen(an)     – Einstellung "Animationen"
window.Bewegung = (function () {
  const DAUER = 240;
  const KURVE = "cubic-bezier(.2, .8, .2, 1)";
  // flip: Ausblenden, Gleiten, Einblenden (ms); das Einblenden beginnt, wenn das Gleiten zu 60 % durch ist
  const WEG = 90, GLEITEN = 200, NEU = 160;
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
  function abbildAusblenden(e, r, behaelter, dauer) {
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
      { duration: dauer || DAUER * 0.7, easing: "ease-in", fill: "forwards" });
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
    const senk = !!(opt && opt.senkrecht);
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

    const nachher = new Set(), neu = [], bewegt = [];
    behaelter.querySelectorAll(auswahl).forEach((e) => {
      const b = lage(e);
      if (!b) return;
      nachher.add(e);
      const a = vorher.get(e);
      if (!a) {
        neu.push(e);
        return;
      }
      const dx = a.left - b.left, dy = a.top - b.top, dw = senk ? b.height - a.height : b.width - a.width;
      if (Math.abs(dx) >= 0.5 || Math.abs(dy) >= 0.5 || dw >= 0.5) bewegt.push([e, dx, dy, dw]);
    });
    const weg = [];
    vorher.forEach((r, e) => {
      if (!nachher.has(e)) weg.push([e, r]);
    });
    // 1. Was wegfällt, blendet zuerst aus; die übrigen warten so lange an der alten Stelle (fill "backwards").
    const start = weg.length ? WEG : 0;
    weg.forEach(([e, r]) => abbildAusblenden(e, r, behaelter, WEG));
    // 2. Gleiten (breiter Gewordenes zieht dabei von der alten Breite auf, die Ecken bleiben rund)
    bewegt.forEach(([e, dx, dy, dw]) => {
      const von = { transform: "translate(" + dx + "px, " + dy + "px)" }, bis = { transform: "none" };
      if (dw >= 0.5) {
        const rund = " round " + (getComputedStyle(e).borderRadius || "0px") + ")";
        von.clipPath = senk ? "inset(0px 0px " + dw + "px 0px" + rund : "inset(0px " + dw + "px 0px 0px" + rund;
        bis.clipPath = "inset(0px 0px 0px 0px" + rund;
      }
      e.animate([von, bis], { duration: GLEITEN, delay: start, easing: KURVE, fill: "backwards" });
    });
    if (hg && hgVorher) {
      const b = lage(hg);
      if (b) {
        const l = senk ? hgVorher.top - b.top : hgVorher.left - b.left;
        const re = senk ? b.bottom - hgVorher.bottom : b.right - hgVorher.right;
        const [s0, s1] = senk ? ["top", "bottom"] : ["left", "right"];
        if (Math.abs(l) >= 0.5 || Math.abs(re) >= 0.5) {
          hg.animate([{ [s0]: l + "px", [s1]: re + "px" }, { [s0]: "0px", [s1]: "0px" }],
            { duration: GLEITEN, delay: start, easing: KURVE, fill: "backwards" });
        }
      }
    }
    // 3. Neues blendet ein, wenn die Lücke fast offen ist (ohne Gleiten: sofort nach dem Ausblenden)
    const spaeter = bewegt.length || hgVorher ? start + GLEITEN * 0.6 : start;
    neu.forEach((e) => {
      e.animate([{ opacity: 0, transform: "scale(.9)" }, { opacity: 1, transform: "none" }],
        { duration: NEU, delay: spaeter, easing: KURVE, fill: "backwards" });
    });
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
