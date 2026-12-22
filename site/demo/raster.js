"use strict";
// Raster der Demo (PLAN.md 3za): Nachbau der reinen Layout-Funktionen aus onehumanity_os/layout.py – Standard-Layouts,
// Pixel der Felder, Wachsen, Umziehen, Desktops, Felder teilen. Gleiche Regeln und Namen (in camelCase);
// tests/unit/test_demo_raster.py rechnet beide mit denselben Fällen und vergleicht. Kennt weder Seite noch Zeiger:
// nur Zahlen hinein, Zahlen heraus. Rechtecke sind [x, y, w, h].
(function (wurzel) {
  const RASTER = 12;          // Standard-Raster
  const FEIN = 48;            // feines Raster für geteilte Felder
  const RASTER_ERLAUBT = [RASTER, FEIN];
  const MIN_SEITE = 2;        // jedes Feld mindestens 1/6 der Fläche
  const MAX_SLOTS = 9;
  const MIN_FELD = [320, 200];
  const STANDARD = {
    full: [[0, 0, 12, 12]],
    halves: [[0, 0, 6, 12], [6, 0, 6, 12]],
    thirds: [[0, 0, 4, 12], [4, 0, 8, 12]],
    columns: [[0, 0, 4, 12], [4, 0, 4, 12], [8, 0, 4, 12]],
    quarters: [[0, 0, 6, 6], [6, 0, 6, 6], [0, 6, 6, 6], [6, 6, 6, 6]],
    sixths: [[0, 0, 4, 6], [4, 0, 4, 6], [8, 0, 4, 6], [0, 6, 4, 6], [4, 6, 4, 6], [8, 6, 4, 6]],
    eighths: [[0, 0, 3, 6], [3, 0, 3, 6], [6, 0, 3, 6], [9, 0, 3, 6], [0, 6, 3, 6], [3, 6, 3, 6], [6, 6, 3, 6],
      [9, 6, 3, 6]],
    ninths: [[0, 0, 4, 4], [4, 0, 4, 4], [8, 0, 4, 4], [0, 4, 4, 4], [4, 4, 4, 4], [8, 4, 4, 4],
      [0, 8, 4, 4], [4, 8, 4, 4], [8, 8, 4, 4]],
  };
  const LAYOUT_NAMES = Object.keys(STANDARD);
  const GROESSER = { full: "halves", halves: "columns", thirds: "columns", columns: "quarters", quarters: "sixths",
    sixths: "eighths", eighths: "ninths" };
  // Kette, in der die Ansicht von selbst wächst und schrumpft (21.12.; seit 22.12. ohne freie Felder, passend)
  const KETTE = ["full", "halves", "columns", "quarters", "sixths", "eighths", "ninths"];
  // Wo ein Raster nicht aufgeht, wie viele Felder zu viel sein können: dann nimmt das Fenster links die obersten Felder
  // seiner Spalte zusammen (22.12., „Ein Fenster doppelt“)
  const ZUSAMMEN = { sixths: [1], eighths: [1], ninths: [1, 2] };
  const KANTEN = ["links", "rechts", "oben", "unten"];
  const ANSICHT = "~";        // Anfang der Namen eigener Ansichten (Felder geteilt)
  const NEU = "~neu";         // Kennung des kommenden Fensters in naechstes()
  const ansichten = new Map();  // eigene Ansichten: Name -> {raster, felder}

  const hat = (obj, k) => typeof k === "string" && Object.prototype.hasOwnProperty.call(obj, k);
  const ganz = (v) => Number.isInteger(v);
  const bis = (n) => Array.from({ length: n }, (_x, i) => i);
  const kopie = (rects) => rects.map((r) => r.slice());

  function definition(layout) {
    if (hat(STANDARD, layout)) return { raster: RASTER, felder: STANDARD[layout] };
    const d = typeof layout === "string" ? ansichten.get(layout) : undefined;
    if (!d) throw new Error("Unbekanntes Layout: " + layout);
    return d;
  }
  const felder = (layout) => kopie(definition(layout).felder);
  const rasterVon = (layout) => definition(layout).raster;
  const slotCount = (layout) => definition(layout).felder.length;
  const bekannt = (layout) => hat(STANDARD, layout);
  const istAnsicht = (layout) => typeof layout === "string" && ansichten.has(layout);
  const gilt = (layout) => bekannt(layout) || istAnsicht(layout);
  const minSeite = (raster) => Math.floor(MIN_SEITE * raster / RASTER);

  function pruefeFelder(rects, raster) {
    if (RASTER_ERLAUBT.indexOf(raster) < 0) throw new Error("raster: 12 oder 48 erwartet");
    const m = minSeite(raster);
    if (!Array.isArray(rects)) throw new Error("Felder: Liste erwartet");
    if (rects.length < 1 || rects.length > MAX_SLOTS) throw new Error("1 bis 9 Felder erlaubt");
    const out = [];
    rects.forEach((r, i) => {
      if (!Array.isArray(r) || r.length !== 4 || !r.every(ganz)) throw new Error("Feld " + (i + 1) + ": vier ganze Zahlen");
      const [x, y, w, h] = r;
      if (x < 0 || y < 0 || x + w > raster || y + h > raster) throw new Error("Feld " + (i + 1) + " liegt nicht im Raster");
      if (w < m || h < m) throw new Error("Feld " + (i + 1) + " ist zu klein");
      out.forEach(([ox, oy, ow, oh], j) => {
        if (x < ox + ow && ox < x + w && y < oy + oh && oy < y + h) {
          throw new Error("Feld " + (i + 1) + " überlappt Feld " + (j + 1));
        }
      });
      out.push([x, y, w, h]);
    });
    return out;
  }
  function gueltig(rects, raster) {
    try { pruefeFelder(rects, raster); } catch (e) { return false; }
    return true;
  }

  function verfeinern(rects, raster, ziel) {
    ziel = ziel === undefined ? FEIN : ziel;
    if (ziel % raster) throw new Error("Raster " + raster + " lässt sich nicht in " + ziel + " umrechnen");
    const k = ziel / raster;
    return rects.map((r) => r.map((v) => v * k));
  }
  function kuerzen(rects, raster) {
    for (const r of RASTER_ERLAUBT.slice().sort((a, b) => a - b)) {
      if (r <= raster && raster % r === 0) {
        const k = raster / r;
        if (rects.every((f) => f.every((v) => v % k === 0))) return [r, rects.map((f) => f.map((v) => v / k))];
      }
    }
    return [raster, kopie(rects)];
  }
  function bruchteile(layout) {
    const d = definition(layout), r = d.raster;
    return d.felder.map(([x, y, w, h]) => [x / r, y / r, (x + w) / r, (y + h) / r]);
  }

  // --- Pixel ---------------------------------------------------------------------------------------------------
  function checkArea(area, raster) {
    if (!area.every(ganz)) throw new Error("Fläche muss aus ganzen Zahlen bestehen");
    if (area[2] < raster || area[3] < raster) throw new Error("Fläche zu klein");
  }
  function checkGap(gap, area, raster) {
    if (!ganz(gap) || gap < 0 || gap % 2) throw new Error("Abstand muss eine gerade ganze Zahl >= 0 sein");
    const noetig = raster + gap * (Math.floor(raster / minSeite(raster)) + 1);
    if (area[2] < noetig || area[3] < noetig) throw new Error("Abstand zu groß für die Fläche");
  }
  // Pixel der Rasterlinie u: abgerundet, so teilen sich Nachbarn dieselbe Kante. u * laenge ist ganz; ist es durch
  // raster teilbar, ist die Division exakt, sonst liegt sie mindestens 1/raster neben der nächsten ganzen Zahl.
  const kante = (a0, laenge, u, raster) => a0 + Math.floor(u * laenge / raster);
  function px(raster, rects, area, gap) {
    gap = gap || 0;
    checkArea(area, raster);
    checkGap(gap, area, raster);
    const g = gap / 2;
    const ax = area[0] + g, ay = area[1] + g, aw = area[2] - gap, ah = area[3] - gap;
    return rects.map(([x, y, w, h]) => {
      const links = kante(ax, aw, x, raster), oben = kante(ay, ah, y, raster);
      const rechts = kante(ax, aw, x + w, raster), unten = kante(ay, ah, y + h, raster);
      return [links + g, oben + g, rechts - links - gap, unten - oben - gap];
    });
  }
  function slotRects(layout, area, gap) {
    const d = definition(layout);
    return px(d.raster, d.felder, area, gap);
  }

  // --- Wachsen und Umziehen -----------------------------------------------------------------------------------
  // Bleibt jedes Feld groß genug? Bis vier Felder immer, darüber mit Fläche nur ab MIN_FELD.
  function passt(layout, flaeche, gap) {
    if (!flaeche || slotCount(layout) <= 4) return true;
    return slotRects(layout, flaeche, gap).every((r) => r[2] >= MIN_FELD[0] && r[3] >= MIN_FELD[1]);
  }
  // Ein Feld mehr; ist eine Stufe zu klein, die nächste (Achtel sind schmaler als Neuntel)
  function groesser(layout, flaeche, gap) {
    let neu = hat(GROESSER, layout) ? GROESSER[layout] : null;
    while (neu !== null) {
      if (passt(neu, flaeche, gap)) return neu;
      neu = hat(GROESSER, neu) ? GROESSER[neu] : null;
    }
    return null;
  }
  function kleinstes(anzahl, flaeche, gap) {
    for (const name of KETTE) if (slotCount(name) >= anzahl && passt(name, flaeche, gap)) return name;
    return null;
  }
  // Felder eines Standard-Layouts für frei Fenster weniger: die obersten frei + 1 Felder links werden eines (vorn)
  function zusammengelegt(layout, frei) {
    if (!hat(ZUSAMMEN, layout) || ZUSAMMEN[layout].indexOf(frei) < 0) return null;
    const f = STANDARD[layout];
    const links = f.filter((r) => r[0] === 0).sort((a, b) => a[1] - b[1]);
    if (links.length < frei + 1) return null;
    const oben = links.slice(0, frei + 1);
    let y = 0;
    for (const r of oben) {
      if (r[1] !== y || r[2] !== oben[0][2]) return null;
      y += r[3];
    }
    return [[0, 0, oben[0][2], y]].concat(kopie(f.filter((r) => oben.indexOf(r) < 0)));
  }
  // Die zusammengelegten Fassungen sind beim Laden angelegt (festeAnlegen, unten) und werden nie vergessen
  const zusammenNamen = new Map();    // "Layout:frei" -> Name der Ansicht
  const zusammenFelder = new Map();   // Felder als Text -> [Layout, frei]
  const feste = new Set();
  const felderText = (rects) => rects.map(String).sort().join(";");
  function zusammenVon(layout) {
    if (!istAnsicht(layout)) return null;
    const d = definition(layout);
    return d.raster === RASTER ? (zusammenFelder.get(felderText(d.felder)) || null) : null;
  }
  // Aufteilung für genau anzahl Fenster, ohne freies Feld; ohne Fenster Voll
  function passend(anzahl, flaeche, gap) {
    if (!ganz(anzahl) || anzahl < 0) throw new Error("Anzahl muss eine ganze Zahl >= 0 sein");
    if (anzahl <= 1) return "full";
    const neu = kleinstes(anzahl, flaeche, gap);
    if (neu === null || slotCount(neu) === anzahl) return neu;
    const name = zusammenNamen.get(neu + ":" + (slotCount(neu) - anzahl));
    if (name === undefined) throw new Error("ZUSAMMEN: " + neu + " für " + anzahl + " Fenster fehlt");
    return name;
  }
  // Wohin die Ansicht schrumpft, wenn nur noch anzahl Fenster darauf liegen: seit 22.12. schon bei einem freien Feld
  function kleiner(layout, anzahl, flaeche, gap) {
    const n = slotCount(layout);
    if (!(anzahl >= 0 && anzahl <= n - 1)) return null;
    if (!bekannt(layout) && !istAnsicht(layout)) return null;
    const neu = passend(anzahl, flaeche, gap);
    if (neu === null || slotCount(neu) >= n) return null;
    return neu;
  }
  const runden9 = (x) => Math.round(x * 1e9) / 1e9;
  function vorher(a, b) {                     // a < b für Tupel (wie in Python)
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i];
    return false;
  }
  // Jede Kachel zieht in ein eigenes Feld von neu, so dass die Felder zusammen ihre alten am meisten überdecken; bei
  // Gleichstand so, dass die Mittelpunkte am wenigsten wandern, dann die kleinsten Nummern (seit 22.12. als Ganzes
  // gewählt, wie layout.py). Ganze Einheiten des gemeinsamen Rasters. Rückgabe: {altes Feld: neues Feld}.
  const ggt = (a, b) => (b === 0 ? a : ggt(b, a % b));
  function umziehen(alt, neu, belegt) {
    const da = definition(alt), dn = definition(neu);
    if (dn.felder.length < belegt.length) throw new Error("neu hat zu wenige Felder");
    const alte = belegt.slice().sort((p, q) => p - q);
    if (new Set(alte).size !== alte.length || !alte.every((f) => ganz(f) && f >= 0 && f < da.felder.length)) {
      throw new Error("ungültige Felder");
    }
    const gemeinsam = da.raster / ggt(da.raster, dn.raster) * dn.raster;
    const ka = gemeinsam / da.raster, kn = gemeinsam / dn.raster;
    const werte = alte.map((f) => {
      const [x, y, w, h] = da.felder[f].map((v) => v * ka);
      return dn.felder.map((g) => {
        const [nx, ny, nw, nh] = g.map((v) => v * kn);
        const ueber = Math.max(0, Math.min(x + w, nx + nw) - Math.max(x, nx)) *
          Math.max(0, Math.min(y + h, ny + nh) - Math.max(y, ny));
        return [ueber, (2 * nx + nw - 2 * x - w) ** 2 + (2 * ny + nh - 2 * y - h) ** 2];
      });
    });
    const besetzt = new Map();
    function bestes(k, maske) {
      if (k === alte.length) return [0, 0];
      const schluessel = k * 1024 + maske;
      if (!besetzt.has(schluessel)) {
        let out = null;
        werte[k].forEach(([ueber, abstand], i) => {
          if ((maske >> i) & 1) return;
          const rest = bestes(k + 1, maske | (1 << i));
          const kand = [rest[0] - ueber, rest[1] + abstand, i].concat(rest.slice(2));
          if (out === null || vorher(kand, out)) out = kand;
        });
        besetzt.set(schluessel, out);
      }
      return besetzt.get(schluessel);
    }
    const ziele = bestes(0, 0).slice(2), out = {};
    alte.forEach((f, j) => { out[f] = ziele[j]; });
    return out;
  }

  // --- Desktops ----------------------------------------------------------------------------------------------
  // Passen alle Kacheln ins Layout: ein Desktop. Sonst volle Desktops mit dem Layout, der Rest je einer in "full".
  function seiten(layout, anzahl) {
    if (!ganz(anzahl) || anzahl < 0) throw new Error("Anzahl muss eine ganze Zahl >= 0 sein");
    const n = slotCount(layout);
    if (anzahl <= n) return [[layout, bis(anzahl)]];
    const voll = Math.floor(anzahl / n), out = [];
    for (let i = 0; i < voll; i++) out.push([layout, bis(n).map((j) => i * n + j)]);
    for (let p = voll * n; p < anzahl; p++) out.push(["full", [p]]);
    return out;
  }
  function einzeln(eintraege, n) {
    const f = eintraege.map((e) => e[1]);
    return eintraege.length <= n && new Set(f).size === f.length && f.every((p) => ganz(p) && p >= 0 && p < n);
  }
  // Welche Kachel in welchem Feld läge, wenn die Ausgabe `layout` bekäme (Symbole im Menü der Aufteilungen).
  function felderVorschau(layout, eintraege, fokus) {
    const n = slotCount(layout), teile = seiten(layout, eintraege.length);
    let positionen = teile[0][1];
    for (const [lay, pos] of teile) {
      if (lay === layout && pos.some((i) => eintraege[i][0] === fokus)) { positionen = pos; break; }
    }
    const ein = einzeln(eintraege, n), out = new Array(n).fill(null);
    positionen.forEach((i, feld) => { out[ein ? eintraege[i][1] : feld] = eintraege[i][0]; });
    return out;
  }
  // Platz jeder Kachel: {kennung: {rect, slot, visible, seite}}, die Desktops wie seiten(), die begrenzte Seite.
  function anordnen(layout, area, eintraege, seite, gap) {
    const n = slotCount(layout), teile = seiten(layout, eintraege.length);
    seite = Math.max(0, Math.min(seite || 0, teile.length - 1));
    const out = {}, ein = einzeln(eintraege, n);
    teile.forEach(([lay, positionen], si) => {
      const rects = slotRects(lay, area, gap);
      positionen.forEach((i, feld) => {
        const f = ein ? eintraege[i][1] : feld;
        out[eintraege[i][0]] = { rect: rects[f], slot: f, visible: si === seite, seite: si };
      });
    });
    return [out, teile, seite];
  }
  // Gültige Positionen: Passen alle auf einen Desktop, bleiben belegte Felder; neue oder doppelte bekommen der Reihe
  // nach die freien. Sonst lückenlos 0..n-1 in der bisherigen Reihenfolge.
  function ordnen(layout, eintraege) {
    const n = slotCount(layout);
    if (eintraege.length > n) return eintraege.map((e, i) => [e[0], i]);
    const belegt = new Set(), feld = {}, rest = [];
    eintraege.forEach((e, i) => {
      const p = e[1];
      if (ganz(p) && p >= 0 && p < n && !belegt.has(p)) { belegt.add(p); feld[i] = p; } else rest.push(i);
    });
    const freie = bis(n).filter((f) => !belegt.has(f));
    rest.forEach((i, j) => { feld[i] = freie[j]; });
    return eintraege.map((e, i) => [e[0], feld[i]]);
  }
  function gewachsen(layout, eintraege, flaeche, gap) {
    eintraege = ordnen(layout, eintraege.slice());
    if (eintraege.length !== slotCount(layout)) return null;
    if (istAnsicht(layout) && zusammenVon(layout) === null) {
      const t = flaeche ? groesserGeteilt(layout, flaeche, gap) : null;
      if (t === null) return null;
      return [t[0], eintraege.map(([k, p]) => [k, t[1][p]])];
    }
    if (!bekannt(layout) && zusammenVon(layout) === null) return null;
    const neu = passend(eintraege.length + 1, flaeche, gap);
    if (neu === null || slotCount(neu) <= slotCount(layout)) return null;
    const ziel = umziehen(layout, neu, eintraege.map((e) => e[1]));
    return [neu, eintraege.map(([k, p]) => [k, ziel[p]])];
  }
  function geschrumpft(layout, eintraege, flaeche, gap) {
    eintraege = ordnen(layout, eintraege.slice());
    const neu = kleiner(layout, eintraege.length, flaeche, gap);
    if (neu === null) return null;
    const ziel = umziehen(layout, neu, eintraege.map((e) => e[1]));
    return [neu, eintraege.map(([k, p]) => [k, ziel[p]])];
  }
  function naechstes(layout, eintraege, wachsen, flaeche, gap) {
    eintraege = ordnen(layout, eintraege.slice());
    const g = wachsen === false ? null : gewachsen(layout, eintraege, flaeche, gap);
    if (g !== null) { layout = g[0]; eintraege = g[1]; }
    return [layout, ordnen(layout, eintraege.concat([[NEU, null]]))];
  }

  // --- Felder teilen ------------------------------------------------------------------------------------------
  // Name der Aufteilung mit diesen Feldern und die Nummer jedes Feldes darin: ein Standard-Layout, wenn es gleich ist,
  // sonst eine eigene Ansicht (angelegt, wenn sie neu ist).
  function ansicht(raster, rects, standard) {
    const [r, f] = kuerzen(pruefeFelder(rects, raster), raster);
    if (standard !== false && r === RASTER) {
      const menge = new Set(f.map(String));
      for (const name of LAYOUT_NAMES) {
        const s = STANDARD[name];
        if (s.length === f.length && s.every((x) => menge.has(String(x)))) {
          return [name, f.map((x) => s.findIndex((y) => String(y) === String(x)))];
        }
      }
    }
    const name = ANSICHT + r + ":" + f.map((x) => x.join(",")).join(";");
    ansichten.set(name, { raster: r, felder: f });
    return [name, bis(f.length)];
  }
  function ansichtenBehalten(namen) {
    Array.from(ansichten.keys()).forEach((n) => { if (namen.indexOf(n) < 0 && !feste.has(n)) ansichten.delete(n); });
  }
  function halbiert(f, k) {
    const [x, y, w, h] = f;
    if (k === "links" || k === "rechts") {
      const n = Math.floor(w / 2);
      return k === "rechts" ? [[x, y, w - n, h], [x + w - n, y, n, h]] : [[x + n, y, w - n, h], [x, y, n, h]];
    }
    const n = Math.floor(h / 2);
    return k === "unten" ? [[x, y, w, h - n], [x, y + h - n, w, n]] : [[x, y + n, w, h - n], [x, y, w, n]];
  }
  // Felder, wenn Feld `feld` an `k` geteilt wird: [FEIN, Felder] mit dem neuen am Ende, oder null.
  function geteilt(layout, feld, k, flaeche, gap) {
    if (KANTEN.indexOf(k) < 0) throw new Error("Kante muss eine von links, rechts, oben, unten sein");
    const d = definition(layout);
    if (!ganz(feld) || feld < 0 || feld >= d.felder.length) throw new Error("Feld außerhalb");
    if (d.felder.length >= MAX_SLOTS) return null;
    const rects = verfeinern(d.felder, d.raster);
    const [alt, neu] = halbiert(rects[feld], k);
    rects[feld] = alt;
    rects.push(neu);
    if (!gueltig(rects, FEIN)) return null;
    if (flaeche) {
      const p = px(FEIN, rects, flaeche, gap);
      if ([p[feld], p[p.length - 1]].some((r) => r[2] < MIN_FELD[0] || r[3] < MIN_FELD[1])) return null;
    }
    return [FEIN, rects];
  }
  // [Name, [Feld danach je altem Feld], Feld des Neuen] oder null
  function teilen(layout, feld, k, flaeche, gap) {
    const g = geteilt(layout, feld, k, flaeche, gap);
    if (g === null) return null;
    const [name, nummern] = ansicht(g[0], g[1]);
    return [name, nummern.slice(0, -1), nummern[nummern.length - 1]];
  }
  // Kante von rect, der der Punkt am nächsten liegt (Abstände im Verhältnis zu Breite bzw. Höhe), unter den erlaubten
  function kanteBei(rect, px_, py_, kanten) {
    const [x, y, w, h] = rect;
    const abstand = { links: (px_ - x) / Math.max(1, w), rechts: (x + w - px_) / Math.max(1, w),
      oben: (py_ - y) / Math.max(1, h), unten: (y + h - py_) / Math.max(1, h) };
    const erlaubt = kanten === undefined ? KANTEN : kanten;
    let best = null;
    KANTEN.forEach((k) => {
      if (erlaubt.indexOf(k) >= 0 && (best === null || abstand[k] < abstand[best])) best = k;
    });
    return best;
  }
  // „+“ über Feld `feld` am Punkt: [Kante, Rechteck des neuen Feldes] oder null
  function teilZiel(layout, feld, px_, py_, flaeche, gap) {
    const erlaubt = {};
    KANTEN.forEach((k) => {
      const g = geteilt(layout, feld, k, flaeche, gap);
      if (g !== null) { const p = px(g[0], g[1], flaeche, gap); erlaubt[k] = p[p.length - 1]; }
    });
    const k = kanteBei(slotRects(layout, flaeche, gap)[feld], px_, py_, Object.keys(erlaubt));
    return k === null ? null : [k, erlaubt[k]];
  }
  // Ein Feld mehr in einer eigenen Ansicht: das größte Feld an seiner längeren Seite teilen (rechts bzw. unten)
  function groesserGeteilt(layout, flaeche, gap) {
    const rects = slotRects(layout, flaeche, gap);
    const reihe = bis(rects.length).sort((a, b) => (rects[b][2] * rects[b][3] - rects[a][2] * rects[a][3]) || a - b);
    for (const i of reihe) {
      const r = rects[i];
      for (const k of (r[2] >= r[3] ? ["rechts", "unten"] : ["unten", "rechts"])) {
        const t = teilen(layout, i, k, flaeche, gap);
        if (t !== null) return t;
      }
    }
    return null;
  }

  (function festeAnlegen() {
    for (const name of Object.keys(ZUSAMMEN)) {
      for (const frei of ZUSAMMEN[name]) {
        const f = zusammengelegt(name, frei), n = ansicht(RASTER, f)[0];
        zusammenNamen.set(name + ":" + frei, n);
        zusammenFelder.set(felderText(f), [name, frei]);
        feste.add(n);
      }
    }
  })();

  const R = Object.freeze({
    RASTER, FEIN, MAX_SLOTS, MIN_FELD, STANDARD, LAYOUT_NAMES, GROESSER, KETTE, ZUSAMMEN, KANTEN, NEU, ANSICHT,
    felder, rasterVon, slotCount, bekannt, istAnsicht, gilt, bruchteile, pruefeFelder, verfeinern, kuerzen, px,
    slotRects, groesser, kleinstes, zusammengelegt, zusammenVon, passend, kleiner, umziehen, seiten, felderVorschau, anordnen, ordnen, gewachsen,
    geschrumpft, naechstes, ansicht,
    ansichtenBehalten, ansichtenNamen: () => Array.from(ansichten.keys()), geteilt, teilen, kanteBei, teilZiel,
    groesserGeteilt,
  });
  if (typeof module === "object" && module && module.exports) module.exports = R;
  else wurzel.Raster = R;
})(typeof globalThis !== "undefined" ? globalThis : this);
