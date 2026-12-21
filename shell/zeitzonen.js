"use strict";
// Namen der Zeitzonen für Einrichtung und Einstellungen (PLAN.md 3zh). tzdata nennt Städte und Regionen englisch
// („Europe/Vienna“): Auf Deutsch zeigt die Seite die deutschen Namen bekannter Städte, das Land kommt aus
// Intl.DisplayNames (Kürzel aus zone1970.tab, Spalte 1, vom Daemon: GET /api/einstellungen/zeitzonen, „laender“).
// Die Suche findet Stadt, Region und jedes Land der Zone auf Deutsch und Englisch, ohne Akzente („zurich“ findet
// Zürich), und ein paar Orte ohne eigene Zone (Amsterdam liegt in Europe/Brussels, Peking in Asia/Shanghai).
// Braucht texte.js (Sprache).
(function () {
  const REGIONEN_DE = {
    Africa: "Afrika", America: "Amerika", Antarctica: "Antarktis", Asia: "Asien", Atlantic: "Atlantik",
    Australia: "Australien", Europe: "Europa", Indian: "Indischer Ozean", Pacific: "Pazifik", Argentina: "Argentinien",
    North_Dakota: "North Dakota",
  };
  // Nur, wo der deutsche Name anders ist (sonst bleibt der aus tzdata, ohne „_“)
  const STAEDTE_DE = {
    Algiers: "Algier", Cairo: "Kairo", Khartoum: "Khartum", Ndjamena: "N’Djamena", Sao_Tome: "São Tomé",
    Tripoli: "Tripolis",
    Araguaina: "Araguaína", Asuncion: "Asunción", Belem: "Belém", Bogota: "Bogotá", Cancun: "Cancún",
    Ciudad_Juarez: "Ciudad Juárez", Cordoba: "Córdoba", Cuiaba: "Cuiabá", Eirunepe: "Eirunepé", Havana: "Havanna",
    Maceio: "Maceió", Mazatlan: "Mazatlán", Merida: "Mérida", Mexico_City: "Mexiko-Stadt", Santarem: "Santarém",
    Sao_Paulo: "São Paulo", St_Johns: "St. John’s", Tucuman: "Tucumán",
    Ashgabat: "Aschgabat", Baghdad: "Bagdad", Bishkek: "Bischkek", Chita: "Tschita", Damascus: "Damaskus",
    Dushanbe: "Duschanbe", Ho_Chi_Minh: "Ho-Chi-Minh-Stadt", Hong_Kong: "Hongkong", Kamchatka: "Kamtschatka",
    Karachi: "Karatschi", Kolkata: "Kalkutta", Krasnoyarsk: "Krasnojarsk", Nicosia: "Nikosia",
    Novokuznetsk: "Nowokusnezk", Novosibirsk: "Nowosibirsk", Pyongyang: "Pjöngjang", Qatar: "Katar", Riyadh: "Riad",
    Sakhalin: "Sachalin", Singapore: "Singapur", Taipei: "Taipeh", Tashkent: "Taschkent", Tbilisi: "Tiflis",
    Tehran: "Teheran", Tokyo: "Tokio", Urumqi: "Ürümqi", Vladivostok: "Wladiwostok", Yakutsk: "Jakutsk",
    Yangon: "Rangun", Yekaterinburg: "Jekaterinburg", Yerevan: "Jerewan",
    Azores: "Azoren", Canary: "Kanaren", Cape_Verde: "Kap Verde", Faroe: "Färöer", South_Georgia: "Südgeorgien",
    Astrakhan: "Astrachan", Athens: "Athen", Belgrade: "Belgrad", Brussels: "Brüssel", Bucharest: "Bukarest",
    Chisinau: "Chișinău", Kirov: "Kirow", Kyiv: "Kyjiw", Lisbon: "Lissabon", Moscow: "Moskau", Prague: "Prag",
    Rome: "Rom", Saratov: "Saratow", Tirane: "Tirana", Ulyanovsk: "Uljanowsk", Vienna: "Wien", Volgograd: "Wolgograd",
    Warsaw: "Warschau", Zurich: "Zürich",
    Maldives: "Malediven",
    Easter: "Osterinsel", Fiji: "Fidschi", Galapagos: "Galápagos", Noumea: "Nouméa",
  };
  // Orte ohne eigene Zone (nur für die Suche), mit ihrem Land: Wer „Amsterdam“ sucht, findet Brüssel – Niederlande
  const ORTE = {
    "Europe/Berlin": ["München:DE", "Hamburg:DE", "Köln:DE", "Frankfurt:DE", "Stuttgart:DE", "Düsseldorf:DE",
      "Leipzig:DE", "Dresden:DE", "Kopenhagen:DK", "Copenhagen:DK", "Oslo:NO", "Stockholm:SE"],
    "Europe/Vienna": ["Graz:AT", "Linz:AT", "Salzburg:AT", "Innsbruck:AT"],
    "Europe/Zurich": ["Bern:CH", "Genf:CH", "Geneva:CH", "Basel:CH", "Lausanne:CH", "Luzern:CH", "Vaduz:LI"],
    "Europe/Brussels": ["Amsterdam:NL", "Rotterdam:NL", "Luxemburg:LU", "Luxembourg:LU"],
    "Europe/Paris": ["Monaco:MC"],
    "Europe/Prague": ["Bratislava:SK"],
    "Europe/Belgrade": ["Ljubljana:SI", "Zagreb:HR", "Sarajevo:BA", "Skopje:MK", "Podgorica:ME"],
    "Europe/Rome": ["Vatikan:VA", "Vatican:VA", "San Marino:SM"],
    "Europe/Kyiv": ["Kiew:UA", "Kiev:UA"],
    "Asia/Shanghai": ["Peking:CN", "Beijing:CN"],
    "Asia/Kolkata": ["Neu-Delhi:IN", "New Delhi:IN", "Mumbai:IN", "Bombay:IN", "Bangalore:IN"],
    "Asia/Ulaanbaatar": ["Ulan-Bator:MN"],
    "America/New_York": ["Washington:US", "Boston:US", "Miami:US"],
    "America/Los_Angeles": ["San Francisco:US", "Seattle:US"],
  };

  // Wie man ein Land auch sucht, wo Intl.DisplayNames anders sagt („Vereinigte Staaten“, „United Kingdom“)
  const LAND_AUCH = { US: "USA", GB: "UK England Großbritannien", AE: "VAE", CZ: "Tschechien Czechia" };

  let namenCache = null;           // [Sprache, Intl.DisplayNames der Sprache, Intl.DisplayNames Englisch]
  function laenderNamen() {
    const s = window.Texte.sprache();
    if (!namenCache || namenCache[0] !== s) {
      const dn = (loc) => { try { return new Intl.DisplayNames([loc], { type: "region" }); } catch (e) { return null; } };
      namenCache = [s, dn(window.Texte.locale()), dn("en")];
    }
    return namenCache;
  }
  function land(code, dn) {
    if (!code) return "";
    try { return (dn && dn.of(code)) || code; } catch (e) { return code; }
  }
  // Für den Vergleich: klein, ohne Akzente, ß wie ss
  function flach(s) {
    return String(s).normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/ß/g, "ss").toLowerCase();
  }

  // "Europe/Vienna" -> { stadt: "Wien", region: "Europa", land: "Österreich" } (auf Englisch: Vienna, Europe, Austria)
  function teile(zone, laender) {
    const t = String(zone).split("/");
    const de = window.Texte.sprache() === "de";
    const roh = t[t.length - 1];
    const stadt = (de && STAEDTE_DE[roh]) || roh.replace(/_/g, " ");
    const region = t.slice(0, -1).map((r) => (de && REGIONEN_DE[r]) || r.replace(/_/g, " ")).join(" / ");
    const codes = (laender && laender[zone]) || [];
    return { stadt: stadt, region: region, land: land(codes[0], laenderNamen()[1]) };
  }

  // Titel für eine Auswahlliste: "Wien – Österreich" (ohne Land: Region und Stadt, z. B. UTC)
  function titel(zone, laender) {
    const t = teile(zone, laender);
    return t.land ? t.stadt + " – " + t.land : (t.region ? t.region + " / " : "") + t.stadt;
  }

  // Je Zone einmal je Sprache und Liste: Namen, Suchtext und Einträge (Länder, Orte)
  let index = { sprache: null, laender: null, zonen: new Map() };
  function eintrag(zone, laender) {
    const s = window.Texte.sprache();
    if (index.sprache !== s || index.laender !== laender) index = { sprache: s, laender: laender, zonen: new Map() };
    let e = index.zonen.get(zone);
    if (e) return e;
    const [, dnHier, dnEn] = laenderNamen();
    const t = teile(zone, laender);
    const rohKey = String(zone).split("/").pop();
    // Stadt in beiden Sprachen: Auf Englisch findet „wien“ Vienna, auf Deutsch „vienna“ Wien
    const staedte = [flach(t.stadt), flach(rohKey.replace(/_/g, " ")), flach(STAEDTE_DE[rohKey] || "")].filter(Boolean);
    const codes = (laender && laender[zone]) || [];
    const eintraege = codes.map((c, i) => ({ text: flach([land(c, dnHier), land(c, dnEn), LAND_AUCH[c] || ""].join(" ")),
      land: c, eigen: i === 0 }));
    (ORTE[zone] || []).forEach((o) => {
      const i = o.lastIndexOf(":");
      eintraege.push({ text: flach(o.slice(0, i)), land: o.slice(i + 1), eigen: true });
    });
    const alles = [flach(String(zone).replace(/[_/]/g, " ")), staedte.join(" "), flach(t.region)]
      .concat(eintraege.map((x) => x.text)).join(" ");
    e = { t: t, staedte: staedte, codes: codes, eintraege: eintraege, alles: alles };
    index.zonen.set(zone, e);
    return e;
  }

  // Zonen, die zur Suche passen (jedes Wort irgendwo), beste zuerst: Stadt beginnt mit einem Wort; eigenes Land oder
  // ein Ort beginnt damit („usa“: die Zonen der USA vor Jerusalem); Stadt enthält es; eigenes Land oder Ort enthält
  // es; der Rest. Darin nach Namen. -> [{ zone, stadt, land }]; land ist das Land, das die Suche getroffen hat (sonst
  // das eigene der Zone).
  function suchen(zonen, laender, text) {
    const woerter = flach(text).split(/\s+/).filter(Boolean);
    const dnHier = laenderNamen()[1];
    const loc = window.Texte.locale();
    const aus = [];
    zonen.forEach((zone) => {
      const { t, staedte, codes, eintraege, alles } = eintrag(zone, laender);
      if (!woerter.every((w) => alles.indexOf(w) >= 0)) return;
      const vorn = (text, w) => (" " + text).indexOf(" " + w) >= 0;      // ein Wort darin beginnt mit w
      let rang = 4, getroffen = null;
      if (woerter.some((w) => staedte.some((s) => s.indexOf(w) === 0))) rang = 0;
      else if (woerter.some((w) => staedte.some((s) => s.indexOf(w) >= 0))) rang = 2;
      // Das Land zeigt, was die Suche getroffen hat, aber nur über Wörter, die nicht schon die Stadt trafen
      // („ber“: Berlin – Deutschland, nicht Berlin – Spitzbergen)
      const rest = woerter.filter((w) => !staedte.some((s) => s.indexOf(w) >= 0));
      for (const e of eintraege) {
        if (rest.some((w) => e.text.indexOf(w) >= 0)) {
          getroffen = e;
          if (e.eigen) rang = Math.min(rang, rest.some((w) => vorn(e.text, w)) ? 1 : 3);
          break;
        }
      }
      const code = getroffen ? getroffen.land : codes[0];
      aus.push({ zone: zone, stadt: t.stadt, land: code ? land(code, dnHier) : t.region, rang: rang });
    });
    aus.sort((a, b) => a.rang - b.rang || a.stadt.localeCompare(b.stadt, loc));
    return aus;
  }

  window.Zeitzonen = { teile: teile, titel: titel, suchen: suchen };
})();
