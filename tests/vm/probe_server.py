#!/usr/bin/env python3
"""Testserver für die VM-Tests (nur 127.0.0.1).

/A.html … /D.html   einfarbige Testseiten
/probe.html         Kachel-Seite, die versucht, die Daemon-API zu erreichen
/report?…           Ergebnisse der Probe (merkt sich der Server)
/reports            alle Berichte als JSON (für die Tests)
/netz.html          E2: Kachel versucht Loopback, private Netze und eine öffentliche Seite
/hits               alle angefragten Pfade (zeigt, ob überhaupt eine Verbindung ankam)
/popup.html         F3: oberes Drittel window.open, Mitte Knopf (meldet nur), unten Link mit target=_blank
/datei.html         F3: ganze Seite ist ein Dateiauswahl-Feld
/download.bin       F6: Anhang (Content-Disposition: attachment)
/zum-download.html  Ladefehler (Patch 0015): ruft 1,5 s nach dem Laden /download.bin auf (wie ein Klick auf
                    einen Download-Link); Farbe C
/zu-mailto.html     Ladefehler: ruft 1,5 s nach dem Laden mailto:test@example.invalid auf; Farbe D
/adresse.html       Adressen ohne Ladevorgang (cog-Patch 0024): tut den Schritt, den der Test über
                    /adresse-schritt?setzen=N setzt (#-Teil wie CryptPad, pushState, neuer #-Teil,
                    schnelle Folge, Zurück in der Seite, Download ohne Klick); Farbe B
/zaehler.html       S3: Zähler (alle 250 ms) und Eingabefeld; meldet jede Sekunde Ladekennung, Stand und Eingabe
/ton.html           S3b: Dauerton über Web Audio (leise), Zähler; meldet jede Sekunde Zustand und Stand;
                    dazu einmal, ob getUserMedia (Mikrofon) angeboten wird
/export.html        Probe WebKitGTK (PLAN.md 3v): Knopf „Export“ mit Fokus; Klick oder Leertaste lädt export.txt
                    (Blob, <a download>) herunter; ?selbst: dasselbe 1,5 s nach dem Laden ohne Klick. Für Patch 0019
                    (test_dateiwahl.py): ?zwei: je Klick zwei Downloads (export.txt, 0,8 s später zweiter.txt; zwei im
                    selben Ereignis macht WebKit selbst zu einem, dem letzten); ?warten=MS: erst
                    MS ms nach dem Klick; ?anhang: der Klick geht zu /download.bin (Anhang über http); ?data: Inhalt
                    als data:-Adresse statt Blob
/start.html?name=X  Probe WebKitGTK: meldet beim load-Ereignis name und Date.now() (Startzeit einer Kachel)
/last.html          S4: Dauer-Animation (requestAnimationFrame, je Bild 10 ms Rechenarbeit); meldet jede Sekunde die
                    Zahl der Bilder und einen 250-ms-Zähler
/skala.html         Skalierung: Text, 1-px-Linien, 200 x 100 CSS-px; meldet jede Sekunde devicePixelRatio und Größe
/verweis.pdf        Ansicht: PDF, deren ganze Seite ein Link auf /ansicht-link-test-web ist (Gegenprobe)
/upload.html        Datei-Upload (PLAN 3k): Dateifeld mit Fokus; meldet „geladen“, die gewählte Datei (FileReader:
                    Name, Größe, Anfang des Inhalts; Zahl und Namen aller Dateien) oder Abbruch und schickt sie dann
                    als Formular an POST /upload (der Server meldet Name und Inhalt, die dort ankommen);
                    ?mehrfach: Mehrfachauswahl mit accept="image/png,text/plain,.txt"; ?gross: das Feld ist 320 px
                    hoch und so breit wie die Seite (Klick irgendwo hinein öffnet die Auswahl); ?nicht_senden: kein
                    Formular danach (die Seite bleibt stehen)
/ziehen.html?name=X Ziehen und Ablegen (PLAN.md 3zk): ziehbares Element (Text), Element mit HTML (Skripte darin),
                    Bild /ziehen.png, Verweis, Absatz, Feld und eine Ablage, die meldet, was ankommt (auch Dateien)
/zwa.html           Zwischenablage (Vorschlag 2): Feld #q (textarea) mit ?text= (davor ?gross=N mal "x" und ?zeilen=N
                    Zeilen mit Umlauten, € und CJK), Knopf „Kopieren“ (Auswahl, execCommand("copy")), Knopf „Lesen“
                    (execCommand("paste"), readText), Feld #z, Absatz #r (fett, Umlaute, €, CJK), Feld #k
                    (contenteditable). F2: #q markieren, F4: #z leeren und dorthin, F6: #r markieren, F7: #k leeren
                    und dorthin, F8: eigener Text per clipboardData.setData("text/plain") im copy-Ereignis, F9:
                    Fokus und Auswahl weg, F10: meldet die Auswahl. Meldet „bereit“ (mit typeof navigator.clipboard), jedes copy-Ereignis,
                    was in #z ankommt (nach dem letzten input-Ereignis: Länge, Anfang, Ende, Prüfsumme über UTF-16,
                    inputType, Zahl der paste-Ereignisse, hat_r=1, wenn der Text von #r darin steht), ebenso den
                    Text von #k („eingefuegt-reich“, mit fett=1, wenn „fett“ fett ankam) und Leseversuche (?lesen=1
                    beim Laden, „Lesen“ beim Klick); ?name= unterscheidet die Kacheln
/anmelden.html?name=X  H3: „Anmeldung“ wie bei einer Website: setzt das Cookie h3anmeldung=X (HttpOnly, 1 Tag gültig)
                    und legt X im localStorage ab (Website-Daten)
/konto.html         H3: meldet, welches Cookie beim Server ankam (seite=konto-kopf) und was die Seite im localStorage
                    findet (seite=konto, daten=…)
/link.html          Verlauf (PLAN.md 3n): die ganze Seite ist ein Link auf /C.html?von=link (Farbe E); ein Klick
                    irgendwo navigiert in derselben Kachel
/medien.html?art=A  Medien (PLAN.md 3o): A = video (<video> mit /ton.wav, stumm, autoplay), audio (<audio> mit
                    /ton.wav), webaudio (Oszillator wie /ton.html) oder sprache (speechSynthesis); meldet jede Sekunde
                    art und einen Zähler (seite=medien), solange die Seite lebt
/ton.wav            1 s Sinus 440 Hz, 8 kHz mono, 16 Bit (für /medien.html)
/kontext.html?name=X  Kontextmenü (PLAN.md 3t, Patch 0017): feste Lagen (CSS-px): Bild #bild (/kontext.png, 40/40,
                    160 x 120), Link #link auf /kontext-datei.bin (40/200), Absatz #text (40/280, beim Laden
                    markiert; F2 markiert ihn wieder), Feld #z (40/360, 420 x 80); rechts und unten leer. Meldet
                    „bereit“ (Bild geladen), jedes mousedown (knopf, x, y), was in #z ankommt (nach dem letzten
                    input-Ereignis) und auf F3 die Auswahl (art=auswahl: typ, text, fokus). F4 lädt dieselbe
                    Seite ohne Bild (?ohne=1, meldet „bereit“ mit ohne=1)
/kontext.png        Bild für /kontext.html (64 x 48, eine Farbe)
/kontext-datei.bin  Anhang mit bösartigem Namen (filename* mit "../", U+202E und Punkt am Anfang)
/schriften.html     Schriften (PLAN.md 3zf): Zeilen in den üblichen Schriftfamilien und Emoji (zum Ansehen); misst je
                    Familie die Breite eines Textes (canvas, 40 px) und zählt gelbe Pixel eines gezeichneten 😀
                    (nur eine Farbschrift hat welche); meldet seite=schriften, breiten (JSON), farbig, schwarz
/speicher.html?mb=N Speicher (PLAN.md 3o): belegt N MiB (höchstens 2000) in Blöcken zu 1 MiB, jede 4-KiB-Seite
                    beschrieben, aber gut komprimierbar; meldet jede Sekunde Ladekennung, belegte MiB, fertig, Zähler

Aufruf: probe_server.py PORT [API-PORT] [ADRESSE]
"""
import email
import email.policy
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

API = sys.argv[2] if len(sys.argv) > 2 else "7777"
COLORS = {"A": "#f6c560", "B": "#62b6f0", "C": "#c49bf2", "D": "#8fe08a", "E": "#f08a8a"}
REPORTS = []
HITS = []

# Adressen ohne Ladevorgang (cog-Patch 0024, PLAN.md 3zj): /adresse.html fragt alle 150 ms /adresse-schritt und tut
# jeden Schritt bis zu dem, den der Test gesetzt hat. Nichts davon lädt die Seite neu (bis auf den Download, den WebKit
# ohne Klick gar nicht annimmt): Die Adresse ändert sich nur in der Seite.
ADRESSE_SCHRITT = [0]
ADRESSE_JS = """let getan = 0;
const schritte = {
  1: () => history.replaceState(null, "", "#/2/presentation/edit/AbC-1_x/"),
  2: () => history.pushState(null, "", "/adresse.html?seite=2#weiter"),
  3: () => { location.hash = "#ende"; },
  4: () => { let i = 0; const t = setInterval(() => { history.replaceState(null, "", "#karte=" + (++i));
                                                       if (i === 50) clearInterval(t); }, 10); },
  5: () => history.back(),
  6: () => { location.href = "/download.bin"; },
};
setInterval(() => fetch("/adresse-schritt", {cache: "no-store"}).then(r => r.text()).then(t => {
  const n = parseInt(t, 10);
  while (getan < n) { getan++; if (schritte[getan]) schritte[getan](); }
}).catch(() => {}), 150);
"""

# E2: no-cors-Anfragen. Erreichbarer Server -> Antwort "opaque"; Netzsperre -> TypeError.
NETZ_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>netz</title>
<script src="/netz.js"></script></head>
<body style="margin:0;background:#235;color:#fff;font:24px sans-serif"><h1>Netzsperre</h1><pre id="out"></pre></body></html>"""

NETZ_JS = """
const ziele = new URLSearchParams(location.search);
const results = {};
window.addEventListener("load", async () => {
  for (const [name, url] of ziele) {
    try {
      const r = await fetch(url, {mode: "no-cors", cache: "no-store"});
      results[name] = "ERREICHT:" + r.type;
    } catch (e) { results[name] = "BLOCKIERT:" + e.name; }
  }
  document.getElementById("out").textContent = JSON.stringify(results, null, 1);
  await fetch("/report?" + new URLSearchParams(Object.assign({seite: "netz"}, results)));
});
"""

PROBE_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>probe</title>
<script src="/probe.js"></script></head>
<body style="margin:0;background:#333;color:#fff;font:28px sans-serif"><h1>Probe: Kachel greift API an</h1><pre id="out"></pre></body></html>"""

PROBE_JS = """
const API = "http://127.0.0.1:%(api)s";
const results = {};
async function t(name, fn) {
  try {
    const r = await fn();
    let body = "";
    try { body = (await r.text()).slice(0, 40); } catch (e) {}
    results[name] = "ANTWORT:" + r.status + ":" + r.type + ":" + body;
  } catch (e) { results[name] = "BLOCKIERT:" + e.name; }
}
window.addEventListener("load", async () => {
  await t("get_state", () => fetch(API + "/api/state"));
  await t("get_state_token", () => fetch(API + "/api/state", {headers: {"X-OneHumanity-Token": "geraten"}}));
  await t("get_localhost", () => fetch("http://localhost:%(api)s/api/state"));
  await t("post_json", () => fetch(API + "/api/tiles", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({url: "http://127.0.0.1:8099/pwned-json"})}));
  await t("post_nocors", () => fetch(API + "/api/tiles", {method: "POST", mode: "no-cors",
    headers: {"Content-Type": "text/plain"}, body: JSON.stringify({url: "http://127.0.0.1:8099/pwned-nocors"})}));
  await t("delete_nocors", () => fetch(API + "/api/tiles/t2", {method: "DELETE", mode: "no-cors"}));
  await t("shell_page", () => fetch(API + "/"));
  await t("befehle_liste", () => fetch(API + "/api/befehle"));
  await t("befehl_json", () => fetch(API + "/api/befehle/kachel.oeffnen", {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify({url: "http://127.0.0.1:8099/pwned-befehl"})}));
  await t("befehl_nocors", () => fetch(API + "/api/befehle/kachel.oeffnen", {method: "POST", mode: "no-cors",
    headers: {"Content-Type": "text/plain"}, body: JSON.stringify({url: "http://127.0.0.1:8099/pwned-befehl2"})}));
  await t("befehl_favorit", () => fetch(API + "/api/befehle/favorit.hinzufuegen", {method: "POST", mode: "no-cors"}));
  await t("variablen", () => fetch(API + "/api/variablen"));
  await t("variablen_token", () => fetch(API + "/api/variablen", {headers: {"X-OneHumanity-Token": "geraten"}}));
  await t("vorlage_seite", () => fetch(API + "/vorlage"));
  document.getElementById("out").textContent = JSON.stringify(results, null, 1);
  await fetch("/report?" + new URLSearchParams(results));
});
"""


POPUP_HTML = """<!DOCTYPE html><html><head><style>
html,body{margin:0;height:100%;font:28px sans-serif}
#o,#k{display:block;width:100%;height:33%;border:0;background:#f6c560;font:inherit}
#k{background:#c49bf2}
#l{display:flex;height:34%;align-items:center;justify-content:center;background:#62b6f0;color:#000}
</style><script src="/popup.js"></script></head><body>
<button id="o" type="button">window.open</button><button id="k" type="button">nur melden</button>
<a id="l" href="/C.html?blank=1" target="_blank">target=_blank</a>
</body></html>"""
# Leiste als Ebene (Vorschlag 8): Welche Tasten kommen in der Kachel an? Meldet jedes Zeichen (keine Umschalttasten).
TASTEN_HTML = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>tasten</title><script src="/tasten.js"></script>'
               '</head><body style="margin:0;background:#8fe08a;font:48px sans-serif"><h1 id="z" style="margin:20px">Tasten'
               '</h1></body></html>')
# Meldungen mit laufender Nummer (nr): Die Reihenfolge, in der sie ankommen, ist nicht sicher die der Ereignisse.
# fokus: focus/blur von window, hat: document.hasFocus() beim Laden, sicht: Sichtbarkeit. ?zaehler=1: Bild für Bild
# eine Zahl hochzählen, statt der Überschrift (zeigt, ob die Kachel weiter zeichnet).
TASTEN_JS = """const q = new URLSearchParams(location.search), name = q.get("name") || "";
let nr = 0;
const melden = (p) => fetch("/report?" + new URLSearchParams(Object.assign({seite: "tasten", name: name, nr: ++nr}, p)));
document.addEventListener("keydown", (e) => { if (e.key.length === 1) melden({taste: e.key}); });
window.addEventListener("focus", () => melden({fokus: "1"}));
window.addEventListener("blur", () => melden({fokus: "0"}));
document.addEventListener("visibilitychange", () => melden({sicht: document.visibilityState}));
window.addEventListener("load", () => {
  melden({bereit: "1", hat: document.hasFocus() ? "1" : "0", sicht: document.visibilityState});
  if (q.get("zaehler") === "1") {
    const z = document.getElementById("z");
    let n = 0;
    const schritt = () => { z.textContent = String(++n); requestAnimationFrame(schritt); };
    requestAnimationFrame(schritt);
  }
});
"""
POPUP_JS = """document.addEventListener("mousedown", (e) => fetch("/report?" + new URLSearchParams({maus: e.clientX + "," + e.clientY})));
document.addEventListener("mouseup", (e) => fetch("/report?" + new URLSearchParams({hoch: e.target.id || e.target.tagName})));
document.addEventListener("click", (e) => fetch("/report?" + new URLSearchParams({click: e.target.id || e.target.tagName})), true);
window.addEventListener("DOMContentLoaded", () => {
  document.getElementById("k").addEventListener("click", () => fetch("/report?" + new URLSearchParams({knopf: "k"})));
  document.getElementById("o").addEventListener("click", () => {
    fetch("/report?" + new URLSearchParams({popup: "klick"}));
    let ergebnis;
    try {
      const w = window.open("/D.html?popup=1", "anmeldung", "width=480,height=360");
      ergebnis = w ? "fenster" : "null";
    } catch (e) { ergebnis = "fehler:" + e.name; }
    setTimeout(() => fetch("/report?" + new URLSearchParams({popup: ergebnis})), 300);
  });
});"""
DATEI_HTML = """<!DOCTYPE html><html><head><style>
html,body{margin:0;height:100%}
label{display:flex;width:100%;height:100%;align-items:center;justify-content:center;font:28px sans-serif;background:#8fe08a}
</style><script src="/datei.js"></script></head><body><label for="f">Datei wählen<input id="f" type="file"></label>
</body></html>"""
DATEI_JS = """window.addEventListener("DOMContentLoaded", () => {
  const f = document.getElementById("f");
  f.addEventListener("click", () => fetch("/report?" + new URLSearchParams({datei: "klick"})));
  f.addEventListener("change", () => fetch("/report?" + new URLSearchParams({datei: "gewaehlt:" + f.files.length})));
  f.addEventListener("cancel", () => fetch("/report?" + new URLSearchParams({datei: "abbruch"})));
});"""


KLICK_HTML = open(__file__.replace("probe_server.py", "klick.html")).read() if __file__.endswith("probe_server.py") \
    and __import__("os").path.exists(__file__.replace("probe_server.py", "klick.html")) else ""


def _png(w, h, rgb):
    import struct
    import zlib
    raw = b"".join(b"\0" + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# S3 (Einfrieren): Zähler, der alle 250 ms weiterzählt, und ein Eingabefeld mit Fokus. Meldet jede Sekunde die
# Kennung dieses Ladens (bleibt sie gleich, wurde die Seite nicht neu geladen), den Stand und die Eingabe.
ZAEHLER_HTML = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>zaehler</title>'
                '<script src="/zaehler.js" defer></script></head>'
                '<body style="margin:0;background:#2a6;color:#fff;font:48px sans-serif">'
                '<p id="n" style="margin:24px">0</p><input id="e" style="margin:24px;font:32px sans-serif"></body></html>')
ZAEHLER_JS = """const lade = Math.random().toString(36).slice(2, 10);
let n = 0;
const feld = document.getElementById("e");
feld.focus();
setInterval(() => { n += 1; document.getElementById("n").textContent = n; }, 250);
setInterval(() => fetch("/report?" + new URLSearchParams({seite: "zaehler", lade: lade, n: n, eingabe: feld.value,
                                                         t: Date.now()})), 1000);"""


# Medien (PLAN.md 3o, 10.12.): löst je nach ?art= die Wege aus, über die WebKit GStreamer braucht. Ohne die Plugins
# stürzte der Seitenprozess bei <video> und <audio> ab (fehlender Tonausgang autoaudiosink, yalantis.com).
MEDIEN_HTML = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>medien</title>'
               '<script src="/medien.js" defer></script></head><body style="margin:0;background:#2a6;color:#fff;'
               'font:48px sans-serif"><p id="z" style="margin:24px">Medien</p></body></html>')
MEDIEN_JS = """const art = new URLSearchParams(location.search).get("art") || "video";
let n = 0, fehler = "";
try {
  if (art === "video" || art === "audio") {
    const m = document.createElement(art);
    m.src = "/ton.wav"; m.autoplay = true; m.muted = art === "video"; m.loop = true;
    document.body.appendChild(m);
    const p = m.play(); if (p) p.catch((e) => { fehler = e.name; });
  } else if (art === "webaudio") {
    const ac = new AudioContext(), o = ac.createOscillator();
    o.connect(ac.destination); o.start();
  } else if (art === "sprache") {
    speechSynthesis.speak(new SpeechSynthesisUtterance("Hallo"));
  }
} catch (e) { fehler = e.name + ": " + e.message; }
document.getElementById("z").textContent = "Medien: " + art;
setInterval(() => { n += 1; fetch("/report?" + new URLSearchParams({seite: "medien", art: art, n: n,
                                                                  fehler: fehler})); }, 1000);"""

SPEICHER_HTML = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>speicher</title>'
                 '<script src="/speicher.js" defer></script></head><body style="margin:0;background:#46a;color:#fff;'
                 'font:48px sans-serif"><p id="z" style="margin:24px">Speicher</p></body></html>')
SPEICHER_JS = """const lade = Math.random().toString(36).slice(2, 10);
const mb = Math.min(2000, Number(new URLSearchParams(location.search).get("mb")) || 300);
const bloecke = [];
let fertig = 0, fehler = "", n = 0;
function fuellen() {
  try {
    for (let k = 0; k < 20 && bloecke.length < mb; k++) {
      const a = new Uint8Array(1 << 20);
      for (let j = 0; j < a.length; j += 256) a[j] = (bloecke.length + j) & 255;
      bloecke.push(a);
    }
  } catch (e) { fehler = e.name; }
  if (bloecke.length < mb && !fehler) setTimeout(fuellen, 0); else fertig = 1;
  document.getElementById("z").textContent = "Speicher: " + bloecke.length + " MiB";
}
fuellen();
setInterval(() => { n += 1; fetch("/report?" + new URLSearchParams({seite: "speicher", lade: lade, mb: bloecke.length,
                                                                  fertig: fertig, n: n, fehler: fehler})); }, 1000);"""

def ton_wav():
    """1 s Sinus 440 Hz, 8 kHz mono, 16 Bit, als WAV (RIFF)."""
    import math
    import struct
    daten = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 8000))) for i in range(8000))
    kopf = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(daten), b"WAVE", b"fmt ", 16, 1, 1, 8000, 16000, 2,
                       16, b"data", len(daten))
    return kopf + daten

# S3b (Ton): Dauerton über Web Audio, sehr leise. Startet beim Laden; verlangt WebKit eine Nutzergeste, startet er beim
# ersten Tastendruck. Meldet jede Sekunde Zustand des AudioContext und einen Zähler, dazu einmal, ob getUserMedia da ist.
TON_HTML = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>ton</title><script src="/ton.js" defer></script>'
            '</head><body style="margin:0;background:#a36;color:#fff;font:48px sans-serif"><p id="z" style="margin:24px">'
            'Ton</p></body></html>')
TON_JS = """const lade = Math.random().toString(36).slice(2, 10);
let n = 0, ac = null, fehler = "", gum = "ungeprüft";
function starten() {
  try {
    if (!ac) {
      ac = new AudioContext();
      const o = ac.createOscillator(), g = ac.createGain();
      g.gain.value = 0.02;
      o.frequency.value = 440;
      o.connect(g).connect(ac.destination);
      o.start();
    }
    if (ac.state !== "running") ac.resume();
  } catch (e) { fehler = e.name + ": " + e.message; }
}
starten();
document.addEventListener("keydown", starten);
const md = navigator.mediaDevices;
if (md && md.getUserMedia) {
  md.getUserMedia({audio: true}).then((s) => { gum = "erlaubt"; s.getTracks().forEach((t) => t.stop()); },
                                      (e) => { gum = "abgelehnt:" + e.name; });
} else {
  gum = "nicht angeboten";
}
setInterval(() => { n += 1; document.getElementById("z").textContent = "Ton " + n; }, 250);
setInterval(() => fetch("/report?" + new URLSearchParams({seite: "ton", lade: lade, n: n,
                                                         zustand: ac ? ac.state : "keiner", fehler: fehler,
                                                         gum: gum})), 1000);"""


# S4 (Drosseln): Dauer-Animation mit Rechenarbeit in jedem Bild, damit die Kachel ohne Grenze deutlich CPU braucht.
# Meldet jede Sekunde, wie viele Bilder gezeichnet wurden und wie weit ein 250-ms-Zähler kam (läuft die Seite noch?).
LAST_HTML = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>last</title><script src="/last.js" defer></script>'
             '</head><body style="margin:0;background:#123"><canvas id="c" width="600" height="700"></canvas></body></html>')
LAST_JS = """const lade = Math.random().toString(36).slice(2, 10);
const c = document.getElementById("c"), g = c.getContext("2d");
let bilder = 0, n = 0, winkel = 0, x = 0;
function bild() {
  const start = performance.now();
  while (performance.now() - start < 10) { for (let i = 1; i < 2000; i++) x += Math.sqrt(i * winkel + i); }
  winkel += 0.05;
  g.fillStyle = "#123";
  g.fillRect(0, 0, c.width, c.height);
  g.save();
  g.translate(c.width / 2, c.height / 2);
  g.rotate(winkel);
  g.fillStyle = "#fc3";
  g.fillRect(-150, -150, 300, 300);
  g.restore();
  bilder += 1;
  requestAnimationFrame(bild);
}
requestAnimationFrame(bild);
setInterval(() => { n += 1; }, 250);
setInterval(() => fetch("/report?" + new URLSearchParams({seite: "last", lade: lade, bilder: bilder, n: n,
                                                         t: Date.now()})), 1000);"""


# Browser-Cache (Schritt 6): Seite ohne Cache, Bild einen Tag cachebar. Wird /cache.png beim zweiten
# Öffnen nicht mehr geholt, kam es aus dem Cache auf der Platte (neuer Prozess = leerer Speicher-Cache).
CACHE_HTML = ('<!DOCTYPE html><html><body style="margin:0;background:#246;color:#fff;font:40px sans-serif">'
              '<img src="/cache.png" width="128" height="128" style="margin:24px"><p style="margin:24px">'
              'Cache</p></body></html>')
CACHE_PNG = _png(64, 64, (240, 180, 40))


SKALA_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><script src="/skala.js" defer></script></head>
<body style="margin:0;background:#fff;color:#111;font:16px/1.4 sans-serif"><div style="padding:16px">
<h1 style="font-size:32px;margin:0 0 8px">Skalierung: 32 px</h1><p id="info" style="font:bold 18px monospace">…</p>
<p style="font-size:12px">12 px: Der schnelle braune Fuchs springt über den faulen Hund.</p>
<p style="font-size:16px">16 px: Der schnelle braune Fuchs springt über den faulen Hund.</p>
<div style="display:flex;gap:4px;margin:12px 0">%s</div>
<div style="width:200px;height:100px;border:1px solid #000;box-sizing:border-box">200 × 100 CSS-px</div>
</div></body></html>""" % ('<i style="display:block;width:1px;height:40px;background:#000"></i>' * 8)
SKALA_JS = """const melden = () => {
  const d = {seite: "skala", dpr: String(devicePixelRatio), w: String(innerWidth), h: String(innerHeight)};
  document.getElementById("info").textContent = "dpr=" + d.dpr + " " + d.w + "x" + d.h;
  fetch("/report?" + new URLSearchParams(d));
};
melden();
setInterval(melden, 1000);
"""


# Schriften (PLAN.md 3zf): Welche Schrift bekommt eine Website für sans-serif, Arial, system-ui …, und gibt es farbige
# Emoji? Nur ASCII im Skript (Umlaute als \u-Folgen), die Seite selbst ist UTF-8.
SCHRIFTEN_ZEILEN = (("sans-serif", "sans-serif"), ("serif", "serif"), ("monospace", "monospace"),
                    ("system-ui", "system-ui"), ('-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
                                                 "-apple-system, BlinkMacSystemFont, Segoe UI"),
                    ("Arial, sans-serif", "Arial"), ("Helvetica, sans-serif", "Helvetica"),
                    ('"Times New Roman", serif', "Times New Roman"), ('"Courier New", monospace', "Courier New"))
SCHRIFTEN_HTML = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>schriften</title>'
                  '<script src="/schriften.js" defer></script></head>'
                  '<body style="margin:0;padding:20px 24px;background:#fff;color:#111;font-size:26px;line-height:1.25">' +
                  "".join('<p style="margin:0 0 12px;font-family:%s"><small style="display:block;font:13px '
                          '\'DejaVu Sans Mono\',monospace;color:#888">%s</small>Schöne Grüße aus aller Welt – '
                          'Qualität 0123</p>' % (f.replace('"', "&quot;"), n) for f, n in SCHRIFTEN_ZEILEN) +
                  '<p style="margin:0;font-family:sans-serif"><small style="display:block;font:13px \'DejaVu Sans Mono\','
                  'monospace;color:#888">Emoji</small>😀 👍 🎉 ❤️ 🌍 🇩🇪</p></body></html>')
SCHRIFTEN_JS = r"""const TEXT = "Sch\u00f6ne Gr\u00fc\u00dfe \u2013 Quality 0123 AVWg";
const FAM = ["sans-serif", "serif", "monospace", "system-ui", "-apple-system", "BlinkMacSystemFont", "Segoe UI",
  "Arial", "Helvetica", "Times New Roman", "Courier New", "Inter Variable", "Liberation Sans", "Liberation Serif",
  "Liberation Mono", "DejaVu Sans", "DejaVu Serif", "DejaVu Sans Mono"];
const g = document.createElement("canvas").getContext("2d");
const breiten = {};
FAM.forEach((f) => {
  g.font = "40px " + (f.indexOf(" ") >= 0 ? '"' + f + '"' : f);   // Generika und -apple-system ohne Anfuehrungszeichen
  breiten[f] = Math.round(g.measureText(TEXT).width * 100) / 100;
});
const e = document.createElement("canvas");
e.width = 80; e.height = 80;
const h = e.getContext("2d");
h.font = "56px sans-serif"; h.textBaseline = "top"; h.fillStyle = "#000";
h.fillText("\ud83d\ude00", 8, 8);
const d = h.getImageData(0, 0, 80, 80).data;
let farbig = 0, schwarz = 0;
for (let i = 0; i < d.length; i += 4) {
  if (d[i + 3] < 200) continue;
  if (d[i] > 180 && d[i + 1] > 120 && d[i + 2] < 110) farbig++;
  else if (d[i] < 70 && d[i + 1] < 70 && d[i + 2] < 70) schwarz++;
}
fetch("/report?" + new URLSearchParams({seite: "schriften", breiten: JSON.stringify(breiten),
  farbig: String(farbig), schwarz: String(schwarz)}));
"""


def pdf(text, link=None):
    """Kleinste gültige PDF: eine Seite A4 mit einer Zeile Text; mit link ist die ganze Seite ein Link."""
    seite = b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R " \
            b"/Resources << /Font << /F1 5 0 R >> >>" + (b" /Annots [6 0 R]" if link else b"") + b" >>"
    inhalt = b"BT /F1 48 Tf 72 700 Td (" + text.encode("ascii") + b") Tj ET"
    objekte = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>", seite,
               b"<< /Length %d >>\nstream\n" % len(inhalt) + inhalt + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    if link:
        objekte.append(b"<< /Type /Annot /Subtype /Link /Rect [0 0 595 842] /Border [0 0 0] "
                       b"/A << /S /URI /URI (" + link.encode("ascii") + b") >> >>")
    out = bytearray(b"%PDF-1.4\n")
    stellen = []
    for i, o in enumerate(objekte, 1):
        stellen.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objekte) + 1)
    for s in stellen:
        out += b"%010d 00000 n \n" % s
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objekte) + 1, xref)
    return bytes(out)
ZWA_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><script src="/zwa.js" defer></script></head>
<body style="margin:0;background:#2a6;color:#fff;font:24px sans-serif">
<span style="position:absolute;right:8px;top:0;font-size:14px">zwa</span>
<textarea id="q" rows="1" style="display:block;width:90%;margin:12px;font:inherit"></textarea>
<button id="kopieren" style="display:block;width:40%;height:80px;margin:12px;font:inherit">Kopieren</button>
<button id="lesen" style="display:block;width:40%;height:80px;margin:12px;font:inherit">Lesen</button>
<textarea id="z" style="display:block;width:90%;height:160px;margin:12px;font:inherit"></textarea>
<p id="r" style="margin:12px">Reich: Gr&uuml;&szlig;e <b>fett</b> &ndash; 5 &euro; &ndash; &#x6F22;&#x5B57;</p>
<div id="k" contenteditable="true" style="margin:12px;min-height:60px;background:#fff;color:#000"></div>
<p style="margin:12px;font-size:14px">Ende der Seite</p>
</body></html>"""
ZWA_JS = """const p = new URLSearchParams(location.search);
const name = p.get("name") || "?";
const q = document.getElementById("q"), z = document.getElementById("z");
// Quelle: <textarea>, denn <input> kürzt in WebKit auf 524288 Zeichen
q.value = (p.get("gross") ? "x".repeat(Number(p.get("gross"))) : "") +
  (p.get("zeilen") ? Array.from({length: Number(p.get("zeilen"))},
    (_, i) => "Zeile " + i + ": Gr\\u00fc\\u00dfe \\u2013 \\u20ac \\u2013 \\u6f22\\u5b57\\n").join("") : "") +
  (p.get("text") || "");
function summe(t) { let s = 0; for (let i = 0; i < t.length; i++) s = (s * 31 + t.charCodeAt(i)) >>> 0; return String(s); }
function melden(art, t, mehr) {
  fetch("/report?" + new URLSearchParams(Object.assign({seite: "zwa", name: name, art: art, n: String(t.length),
    anfang: t.slice(0, 120), ende: t.slice(-40), summe: summe(t)}, mehr || {})));
}
// Was in #z ankommt, gemeldet nach dem letzten input-Ereignis; dazu dessen inputType und ob ein paste-Ereignis kam
let typ = "", paste = 0, takt = 0;
z.addEventListener("paste", () => { paste++; });
z.addEventListener("input", (e) => {
  typ = e.inputType;
  clearTimeout(takt);
  takt = setTimeout(() => melden("eingefuegt", z.value, {typ: typ, paste: String(paste),
    hat_r: z.value.replace(/\u00a0/g, " ").includes(r.textContent) ? "1" : "0"}), 80);
});
// Dasselbe für #k (contenteditable): Text ohne geschützte Leerzeichen, und ob „fett“ fett ankam
const r = document.getElementById("r"), k = document.getElementById("k");
let ktyp = "", kpaste = 0, ktakt = 0;
function fett() {
  for (const el of k.querySelectorAll("*"))
    if (el.textContent === "fett" && Number(getComputedStyle(el).fontWeight) >= 600) return "1";
  return "0";
}
k.addEventListener("paste", () => { kpaste++; });
k.addEventListener("input", (e) => {
  ktyp = e.inputType;
  clearTimeout(ktakt);
  ktakt = setTimeout(() => melden("eingefuegt-reich", k.textContent.replace(/\u00a0/g, " ").trim(),
                                  {typ: ktyp, paste: String(kpaste), fett: fett()}), 80);
});
// Jedes copy-Ereignis melden (dann hat WebKit die Taste verarbeitet); F8: eigener Text wie bei vielen Kopier-Knöpfen
const EIGEN = "Eigener Text: Gr\u00fc\u00dfe \u2013 \u20ac \u2013 \u6f22\u5b57 (setData)";
let eigen = false;
document.addEventListener("copy", (e) => {
  if (eigen) { eigen = false; e.clipboardData.setData("text/plain", EIGEN); e.preventDefault(); }
  melden("copy", "");
});
document.addEventListener("keydown", (e) => {
  if (e.key === "F2") { e.preventDefault(); q.focus(); q.select(); }
  if (e.key === "F4") { e.preventDefault(); z.value = ""; typ = ""; paste = 0; z.focus(); }
  if (e.key === "F6") {
    e.preventDefault(); document.activeElement.blur();
    const g = document.createRange(); g.selectNodeContents(r);
    getSelection().removeAllRanges(); getSelection().addRange(g);
  }
  if (e.key === "F7") { e.preventDefault(); k.innerHTML = ""; ktyp = ""; kpaste = 0; k.focus(); }
  if (e.key === "F8") { e.preventDefault(); q.focus(); q.select(); eigen = true; document.execCommand("copy"); }
  if (e.key === "F9") { e.preventDefault(); document.activeElement.blur(); getSelection().removeAllRanges(); }
  if (e.key === "F10") { e.preventDefault(); melden("auswahl", getSelection().toString()); }
});
// Kopier-Knopf wie auf vielen Seiten: Auswahl und execCommand("copy") beim Klick
document.getElementById("kopieren").addEventListener("click", () => {
  q.focus(); q.select();
  melden("kopiert", document.execCommand("copy") ? "OK" : "FEHLER");
});
// Darf die Seite selbst lesen? execCommand("paste") und, falls es sie gibt, navigator.clipboard.readText()
async function lesen(art) {
  z.value = ""; z.focus();
  let r = "paste:" + document.execCommand("paste") + ":" + z.value.length;
  if (navigator.clipboard && navigator.clipboard.readText) {
    try { r += " readText:OK:" + (await navigator.clipboard.readText()).length; }
    catch (e) { r += " readText:" + e.name; }
  } else r += " readText:fehlt";
  melden(art, r);
}
document.getElementById("lesen").addEventListener("click", () => lesen("lesen-klick"));
if (p.get("lesen") === "1") lesen("lesen-laden");
else { q.focus(); q.select(); }
melden("bereit", "", {api: typeof navigator.clipboard, sicher: String(window.isSecureContext)});
"""
# Ziehen und Ablegen (PLAN.md 3zk, cog ab Patch 0025, tests/vm/test_ziehen_seiten.py). Feste Lagen in CSS-px.
# ?name= unterscheidet die Kacheln. Meldet: drop auf der Ablage (Typen, Text, Adressen, HTML, Dateien mit Name, Größe,
# Typ und Inhalt bzw. Prüfsumme), dragleave der Ablage, dragend an jeder Quelle (dropEffect) und jede Eingabe ins Feld.
ZIEHEN_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><script src="/ziehen.js" defer></script>
<style>body{margin:0;font:16px sans-serif;background:#fff;color:#000}
div,img,a,p,input{position:absolute;margin:0;box-sizing:border-box}
#element{left:20px;top:20px;width:160px;height:60px;background:#4a8;color:#fff}
#html{left:20px;top:100px;width:160px;height:60px;background:#a48;color:#fff}
#bild{left:20px;top:180px;width:120px;height:80px}
#link{left:20px;top:280px;font:20px sans-serif}
#text{left:20px;top:330px;width:560px;font:20px/30px sans-serif;white-space:nowrap}
#feld{left:20px;top:400px;width:360px;height:36px;font:18px sans-serif}
#zone{left:300px;top:20px;width:280px;height:260px;background:#ccc}
#zone.ueber{background:#fc6}</style></head>
<body><div id="element" draggable="true">Element</div><div id="html" draggable="true">HTML</div>
<img id="bild" src="/ziehen.png" alt="Bild"><a id="link" href="/C.html?von=ziehen">Verweis</a>
<p id="text">Markierbarer Text zum Ziehen hinüber.</p><input id="feld" value=""><div id="zone">Ablage</div></body></html>"""

ZIEHEN_JS = """const name = new URLSearchParams(location.search).get("name") || "";
const melden = (d) => fetch("/report?" + new URLSearchParams(Object.assign({seite: "ziehen", name: name}, d)));
const zone = document.getElementById("zone"), feld = document.getElementById("feld");
document.getElementById("element").addEventListener("dragstart", (e) => {
  e.dataTransfer.setData("text/plain", "Element " + name);
  e.dataTransfer.effectAllowed = "copy";
});
document.getElementById("html").addEventListener("dragstart", (e) => {
  e.dataTransfer.setData("text/plain", "HTML " + name);
  e.dataTransfer.setData("text/html", '<p onclick="boese()">Fett <b>' + name + '</b> <a href="/rel?x=1" onmouseover="boese()">Link</a>' +
    '<a href="javascript:boese()">JS</a><img src="/ziehen.png" onerror="boese()"><script>boese()<\/script><style>p{}</style></p>');
});
for (const id of ["element", "html", "bild", "link", "text", "feld"]) {
  document.getElementById(id).addEventListener("dragend", (e) => melden({art: "ende", quelle: id,
    wirkung: e.dataTransfer ? e.dataTransfer.dropEffect : "-"}));
}
let enter = 0;
zone.addEventListener("dragenter", (e) => { e.preventDefault(); enter += 1; zone.className = "ueber"; });
zone.addEventListener("dragover", (e) => { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; });
zone.addEventListener("dragleave", (e) => { zone.className = ""; melden({art: "verlassen", enter: enter}); });
const lesen = (f) => f.arrayBuffer().then((b) => {
  const u = new Uint8Array(b);
  let summe = 0;
  for (const x of u) summe = (summe * 31 + x) >>> 0;
  return {name: f.name, groesse: f.size, typ: f.type, summe: summe,
          text: f.type.startsWith("text/") ? new TextDecoder().decode(u).slice(0, 200) : ""};
});
zone.addEventListener("drop", (e) => {
  e.preventDefault();
  zone.className = "";
  const d = e.dataTransfer;
  const daten = {art: "drop", ziel: "zone", enter: enter, x: e.clientX, y: e.clientY, typen: Array.from(d.types).join(","),
    text: d.getData("text/plain"), uri: d.getData("text/uri-list"), html: d.getData("text/html")};
  Promise.all(Array.from(d.files).map(lesen)).then((l) => melden(Object.assign(daten, {dateien: JSON.stringify(l)})),
    (x) => melden(Object.assign(daten, {dateien: "FEHLER " + x})));
});
feld.addEventListener("input", (e) => melden({art: "feld", wert: feld.value, eingabe: e.inputType || ""}));
// Außerhalb der Ablage nimmt die Seite nichts: Sieht sie dort beim Ziehen darüber Daten (Text, Dateien mit Inhalt)
// oder nur die Typen („nichts“)? Gemeldet mit jedem dragleave außerhalb der Ablage
let gesehen = "nichts";
document.addEventListener("dragover", (e) => {
  const d = e.dataTransfer;
  if (!d || zone.contains(e.target)) return;
  const text = ["text/plain", "text/uri-list", "text/html"].map((t) => d.getData(t)).join("");
  if (text || Array.from(d.files).some((f) => f.size > 0)) gesehen = "daten";
}, true);
document.addEventListener("dragleave", (e) => {
  if (zone.contains(e.target)) return;
  melden({art: "weg", gesehen: gesehen});
  gesehen = "nichts";
}, true);
addEventListener("load", () => melden({art: "geladen"}));
"""


ZIEHEN_PNG = _png(120, 80, (40, 90, 200))

# Textauswahl mit der Maus (7.12. abends gemeldet: Markieren ging nur mit Doppelklick; cog-Patch 0011). Feste Lagen,
# damit der Test die Stellen kennt (Schrift 24 px, Zeile 36 px). Meldet Drücken, die ersten Bewegungen mit gedrückter
# Taste und nach dem Loslassen den markierten Text (im Feld: den markierten Teil seines Werts).
AUSWAHL_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><script src="/auswahl.js" defer></script>
<style>
body { margin: 0; background: #fff; color: #111; font: 24px/36px sans-serif; }
.z { position: absolute; left: 40px; margin: 0; white-space: nowrap; }
input, textarea { position: absolute; left: 40px; width: 700px; font: 24px/36px sans-serif; padding: 4px; border: 1px solid #888; }
</style></head><body>
<p class="z" id="a" style="top: 20px">Erste Zeile mit Worten zum Markieren.</p>
<p class="z" id="b" style="top: 70px">Zweiter Absatz, damit man über Zeilen hinweg markieren kann.</p>
<p class="z" id="k" style="top: 120px; -webkit-user-select: none; user-select: none">Dieser Satz lässt sich nicht markieren.</p>
<p class="z" id="v" style="top: 170px">Hier verhindert die Seite das Markieren.</p>
<p class="z" style="top: 220px"><a id="l" href="#ziel">Ein Verweis auf dieser Seite</a></p>
<input id="e" style="top: 270px" value="Eingabefeld mit etwas Text zum Markieren">
<textarea id="f" style="top: 330px; height: 152px">Erste Zeile im Feld
Zweite Zeile im Feld
Dritte Zeile, die so lang ist, dass sie im Feld umbricht und dann weitergeht</textarea>
</body></html>"""

AUSWAHL_JS = """const melden = (d) => fetch("/report?" + new URLSearchParams(Object.assign({seite: "auswahl"}, d)));
let zuege = 0;
const auswahl = () => {
  const f = document.activeElement;
  if (f && (f.tagName === "TEXTAREA" || f.tagName === "INPUT")) return f.value.substring(f.selectionStart, f.selectionEnd);
  return getSelection().toString();
};
document.getElementById("v").addEventListener("mousedown", (e) => e.preventDefault());
document.addEventListener("mousedown", (e) => { zuege = 0; melden({art: "runter", ziel: e.target.id, knopf: e.button,
  buttons: e.buttons, detail: e.detail}); });
document.addEventListener("mousemove", (e) => { if (e.buttons && zuege++ < 3) melden({art: "zug", buttons: e.buttons}); });
document.addEventListener("mouseup", (e) => setTimeout(() => melden({art: "hoch", detail: e.detail,
  feld: (document.activeElement || {}).id || "", text: auswahl()}), 150));
// Seit Patch 0025 zieht ein Druck in der Auswahl sie (wie im Browser): was gezogen wird und die Auswahl danach
document.addEventListener("dragstart", (e) => melden({art: "ziehen", text: e.dataTransfer.getData("text/plain")}));
document.addEventListener("dragend", () => setTimeout(() => melden({art: "los",
  feld: (document.activeElement || {}).id || "", text: auswahl()}), 150));
"""

UPLOAD_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><script src="/upload.js" defer></script></head>
<body style="margin:0;background:#fff;color:#111;font:24px sans-serif"><div style="padding:24px">
<h1 style="margin:0 0 16px">Upload</h1>
<form id="f" method="post" action="/upload" enctype="multipart/form-data">
<input id="datei" name="datei" type="file" autofocus style="font:24px sans-serif">
<button type="submit" style="font:24px sans-serif">Senden</button></form>
<p id="stand">bereit</p></div></body></html>"""
UPLOAD_JS = """const feld = document.getElementById("datei");
const stand = document.getElementById("stand");
const melden = (d) => fetch("/report?" + new URLSearchParams(Object.assign({seite: "upload"}, d)));
const q = new URLSearchParams(location.search);
if (q.has("mehrfach")) {
  feld.multiple = true;
  feld.accept = "image/png,text/plain,.txt";
}
if (q.has("gross")) feld.style.cssText = "display:block;box-sizing:border-box;width:100%;height:320px;" +
  "font:32px sans-serif;background:#e8f0ff;border:2px dashed #0a84ff";
feld.addEventListener("change", () => {
  const f = feld.files[0];
  const namen = Array.from(feld.files, (x) => x.name).join(",");
  if (!f) { stand.textContent = "leer"; melden({ereignis: "leer"}); return; }
  const r = new FileReader();
  r.onload = () => {
    stand.textContent = "gelesen: " + f.name;
    melden({ereignis: "gelesen", name: f.name, groesse: String(f.size), inhalt: String(r.result).slice(0, 200),
            anzahl: String(feld.files.length), namen: namen})
      .then(() => { if (!q.has("nicht_senden")) document.getElementById("f").submit(); });
  };
  r.onerror = () => { stand.textContent = "Lesefehler"; melden({ereignis: "lesefehler", name: f.name, fehler: String(r.error)}); };
  r.readAsText(f);
});
feld.addEventListener("cancel", () => { stand.textContent = "abgebrochen"; melden({ereignis: "abbruch"}); });
feld.focus();
melden({ereignis: "geladen", fokus: String(document.activeElement === feld)});
"""
EXPORT_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>export</title>
<script src="/export.js" defer></script></head><body style="margin:0;background:#fff;font:32px sans-serif">
<button id="export" style="display:block;width:100vw;height:100vh;font:48px sans-serif">Export</button></body></html>"""
EXPORT_JS = """const knopf = document.getElementById("export");
const melden = (d) => fetch("/report?" + new URLSearchParams(Object.assign({seite: "export"}, d)));
const q = new URLSearchParams(location.search);
const speichern = (wie, name) => {
  const a = document.createElement("a");
  a.href = q.has("data") ? "data:text/plain;charset=utf-8,EXPORT-INHALT%0A"
                         : URL.createObjectURL(new Blob(["EXPORT-INHALT\\n"], {type: "text/plain"}));
  a.download = name || "export.txt";
  document.body.appendChild(a);
  a.click();
  melden({ereignis: wie});
};
const los = (wie) => {
  if (q.has("anhang")) { melden({ereignis: wie + "-anhang"}); location.href = "/download.bin"; return; }
  speichern(wie);
  if (q.has("zwei")) setTimeout(() => speichern(wie + "-zwei", "zweiter.txt"), 800);
};
const warten = Number(q.get("warten") || 0);
knopf.addEventListener("click", () => { if (warten) setTimeout(() => los("spaet"), warten); else los("klick"); });
if (q.has("selbst")) setTimeout(() => los("selbst"), 1500);
knopf.focus();
melden({ereignis: "geladen", fokus: String(document.activeElement === knopf)});
"""
START_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>start</title><script src="/start.js"></script>
</head><body style="margin:0;background:#f6c560;font:32px sans-serif"><h1 style="margin:20px">Start</h1>
<p style="margin:20px">Eine einfache Seite mit etwas Text, wie der Anfang einer Website.</p></body></html>"""
START_JS = """addEventListener("load", () => fetch("/report?" + new URLSearchParams({seite: "start",
  name: new URLSearchParams(location.search).get("name") || "", t: String(Date.now())})));
"""
MAX_POST = 1 << 20

KONTO_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>konto</title><script src="/konto.js"></script>
</head><body style="margin:0;background:#2a7;color:#fff;font:40px sans-serif"><h1 id="t" style="margin:20px">…</h1>
</body></html>"""
KONTO_JS = """const q = new URLSearchParams(location.search);
window.addEventListener("load", () => {
  if (q.get("name")) localStorage.setItem("h3daten", q.get("name"));
  const daten = localStorage.getItem("h3daten") || "";
  document.getElementById("t").textContent = location.pathname + ": " + (daten || "keine Daten");
  fetch("/report?" + new URLSearchParams({seite: "konto", pfad: location.pathname, daten: daten}));
});
"""


# Kontextmenü (PLAN.md 3t, cog-Patch 0017). Feste Lagen, damit der Test die Stellen kennt.
KONTEXT_TEXT = "Markiert: Gr\u00fc\u00dfe, 5 \u20ac \u2013 \u6f22\u5b57"
KONTEXT_HTML = ("""<!DOCTYPE html><html><head><meta charset="utf-8"><title>kontext</title>
<script src="/kontext.js" defer></script></head>
<body style="margin:0;background:#345;color:#fff;font:28px sans-serif">
<img id="bild" src="/kontext.png" alt="" style="position:absolute;left:40px;top:40px;width:160px;height:120px">
<a id="link" href="/kontext-datei.bin" style="position:absolute;left:40px;top:200px;color:#9cf">Datei-Link</a>
<p id="text" style="position:absolute;left:40px;top:280px;margin:0">%s</p>
<textarea id="z" style="position:absolute;left:40px;top:360px;width:420px;height:80px;font:20px sans-serif"></textarea>
</body></html>""" % KONTEXT_TEXT)
KONTEXT_JS = """const name = new URLSearchParams(location.search).get("name") || "?";
const ohne = new URLSearchParams(location.search).get("ohne") === "1";
const melden = (d) => fetch("/report?" + new URLSearchParams(Object.assign({seite: "kontext", name: name}, d)));
function markieren() {
  const g = document.createRange(); g.selectNodeContents(document.getElementById("text"));
  getSelection().removeAllRanges(); getSelection().addRange(g);
}
document.addEventListener("keydown", (e) => {
  if (e.key === "F2") { e.preventDefault(); document.activeElement.blur(); markieren(); }
  if (e.key === "F3") {
    e.preventDefault();
    const s = getSelection();
    melden({art: "auswahl", typ: s.type, text: s.toString(), fokus: document.activeElement.tagName});
  }
  if (e.key === "F4") { e.preventDefault(); location.href = "/kontext.html?ohne=1&name=" + encodeURIComponent(name); }
});
document.addEventListener("mousedown", (e) =>
  melden({art: "maus", knopf: String(e.button), x: String(e.clientX), y: String(e.clientY)}));
const z = document.getElementById("z");
let takt = 0;
z.addEventListener("input", () => {
  clearTimeout(takt);
  takt = setTimeout(() => melden({art: "eingefuegt", text: z.value}), 80);
});
markieren();
if (ohne) {
  document.getElementById("bild").remove();
  melden({art: "bereit", ohne: "1"});
} else {
  document.getElementById("bild").decode().then(() => melden({art: "bereit"}),
                                                () => melden({art: "bereit", bild: "fehler"}));
}
"""
KONTEXT_PNG = _png(64, 48, (250, 120, 30))
KONTEXT_DATEI = b"KONTEXT-DATEI\n"
# filename* (RFC 5987): "../../.boese<U+202E>nib.exe" - Pfad, versteckt, Richtungszeichen
KONTEXT_NAME = "attachment; filename=\"kontext.bin\"; filename*=UTF-8''..%2F..%2F.boese%E2%80%AEnib.exe"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlsplit(self.path)
        HITS.append(u.path)
        name = u.path.strip("/").replace(".html", "")
        if name in COLORS:
            self._send(200, '<!DOCTYPE html><html><body style="margin:0;background:%s;font:64px sans-serif">'
                            '<h1 style="margin:20px">Kachel %s</h1></body></html>' % (COLORS[name], name), "text/html")
        elif u.path == "/sprache.html":
            # Sprache der Engine (3zh): meldet den Kopf Accept-Language dieser Anfrage und (sprache.js) navigator.language,
            # navigator.languages und die Sprache von Intl, die eine Website ohne eigene Wahl nimmt.
            REPORTS.append({"art": "sprache-kopf", "accept_language": self.headers.get("Accept-Language", "")})
            self._send(200, '<!DOCTYPE html><html><head><script src="/sprache.js"></script></head>'
                            '<body style="margin:0;background:%s;font:64px sans-serif"><h1 style="margin:20px">Sprache'
                            '</h1></body></html>' % COLORS["A"], "text/html")
        elif u.path == "/sprache.js":
            self._send(200, 'fetch("/report?art=sprache&language=" + encodeURIComponent(navigator.language) +'
                            ' "&languages=" + encodeURIComponent((navigator.languages || []).join(",")) +'
                            ' "&intl=" + encodeURIComponent(Intl.DateTimeFormat().resolvedOptions().locale));',
                            "text/javascript")
        elif u.path == "/adresse.html":
            self._send(200, '<!DOCTYPE html><html><head><script src="/adresse.js"></script></head>'
                            '<body style="margin:0;background:%s;font:64px sans-serif"><h1 style="margin:20px">Adresse'
                            '</h1></body></html>' % COLORS["B"], "text/html")
        elif u.path == "/adresse.js":
            self._send(200, ADRESSE_JS, "text/javascript")
        elif u.path == "/adresse-schritt":
            q = dict(parse_qsl(u.query))
            if q.get("setzen", "").isdigit():
                ADRESSE_SCHRITT[0] = int(q["setzen"])
            self._send(200, str(ADRESSE_SCHRITT[0]), "text/plain")
        elif u.path == "/langsam.html":
            # Startgröße (7.12.): Antwort erst nach 3 s, wie eine Seite im Internet, die lange lädt. Bis dahin zeigt
            # die Kachel nur ihr erstes Bild (ohne Patch 0003: 1024 x 768, mittig im Feld).
            time.sleep(3.0)
            self._send(200, '<!DOCTYPE html><html><body style="margin:0;background:%s;font:64px sans-serif">'
                            '<h1 style="margin:20px">langsam</h1></body></html>' % COLORS["D"], "text/html")
        elif u.path == "/link.html":
            self._send(200, '<!DOCTYPE html><html><body style="margin:0;background:%s;font:64px sans-serif">'
                            '<a href="/C.html?von=link" style="display:block;height:100vh;color:#000;'
                            'text-decoration:none"><h1 style="margin:0;padding:20px">Link</h1></a></body></html>'
                            % COLORS["E"], "text/html")
        elif u.path == "/nav.html":
            # Navigiert nach dem Laden selbst weiter (für den Test "aktuelle URL").
            self._send(200, '<!DOCTYPE html><html><head><script src="/nav.js"></script></head>'
                            '<body style="margin:0;background:#888">nav</body></html>', "text/html")
        elif u.path == "/nav.js":
            self._send(200, 'window.addEventListener("load", () => setTimeout(() => '
                            '{ location.href = "/B.html?weiter=1"; }, 300));', "text/javascript")
        elif u.path == "/probe.html":
            self._send(200, PROBE_HTML, "text/html")
        elif u.path == "/probe.js":
            self._send(200, PROBE_JS % {"api": API}, "text/javascript")
        elif u.path == "/report":
            REPORTS.append(dict(parse_qsl(u.query)))
            self._send(200, "ok", "text/plain")
        elif u.path == "/netz.html":
            self._send(200, NETZ_HTML, "text/html")
        elif u.path == "/netz.js":
            self._send(200, NETZ_JS, "text/javascript")
        elif u.path == "/download.bin":
            # F6: Wie behandelt cog Downloads? (Anhang, unbekannter Typ)
            data = b"DOWNLOAD-INHALT\n"
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", 'attachment; filename="bericht.bin"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        elif u.path in ("/zum-download.html", "/zu-mailto.html"):
            # Ladefehler (Patch 0015): Die Seite soll stehen bleiben, wenn WebKit das Ziel nicht zeigen will.
            name = u.path[1:-len(".html")]
            farbe = COLORS["C"] if name == "zum-download" else COLORS["D"]
            self._send(200, '<!DOCTYPE html><html><head><script src="/%s.js"></script></head>'
                            '<body style="margin:0;background:%s;font:64px sans-serif">'
                            '<h1 style="margin:20px">%s</h1></body></html>' % (name, farbe, name), "text/html")
        elif u.path in ("/zum-download.js", "/zu-mailto.js"):
            ziel = "/download.bin" if u.path == "/zum-download.js" else "mailto:test@example.invalid"
            self._send(200, 'window.addEventListener("load", () => setTimeout(() => '
                            '{ location.href = "%s"; }, 1500));' % ziel, "text/javascript")
        elif u.path == "/klick.html":
            self._send(200, KLICK_HTML, "text/html")
        elif u.path == "/kontext.html":
            self._send(200, KONTEXT_HTML, "text/html")
        elif u.path == "/kontext.js":
            self._send(200, KONTEXT_JS, "text/javascript")
        elif u.path == "/kontext.png":
            self._send(200, KONTEXT_PNG, "image/png")
        elif u.path == "/kontext-datei.bin":
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", KONTEXT_NAME)
            self.send_header("Content-Length", str(len(KONTEXT_DATEI)))
            self.end_headers()
            self.wfile.write(KONTEXT_DATEI)
        elif u.path in ("/popup.html", "/datei.html"):
            self._send(200, POPUP_HTML if u.path == "/popup.html" else DATEI_HTML, "text/html")
        elif u.path in ("/popup.js", "/datei.js"):
            self._send(200, POPUP_JS if u.path == "/popup.js" else DATEI_JS, "text/javascript")
        elif u.path == "/zaehler.html":
            self._send(200, ZAEHLER_HTML, "text/html")
        elif u.path == "/zaehler.js":
            self._send(200, ZAEHLER_JS, "text/javascript")
        elif u.path == "/ton.html":
            self._send(200, TON_HTML, "text/html")
        elif u.path == "/ton.js":
            self._send(200, TON_JS, "text/javascript")
        elif u.path == "/medien.html":
            self._send(200, MEDIEN_HTML, "text/html")
        elif u.path == "/medien.js":
            self._send(200, MEDIEN_JS, "text/javascript")
        elif u.path == "/ton.wav":
            self._send(200, ton_wav(), "audio/wav")
        elif u.path == "/speicher.html":
            self._send(200, SPEICHER_HTML, "text/html")
        elif u.path == "/speicher.js":
            self._send(200, SPEICHER_JS, "text/javascript")
        elif u.path == "/schriften.html":
            self._send(200, SCHRIFTEN_HTML, "text/html; charset=utf-8")
        elif u.path == "/schriften.js":
            self._send(200, SCHRIFTEN_JS, "text/javascript")
        elif u.path == "/skala.html":
            self._send(200, SKALA_HTML, "text/html")
        elif u.path == "/skala.js":
            self._send(200, SKALA_JS, "text/javascript")
        elif u.path == "/tasten.html":
            self._send(200, TASTEN_HTML, "text/html")
        elif u.path == "/tasten.js":
            self._send(200, TASTEN_JS, "text/javascript")
        elif u.path == "/zwa.html":
            self._send(200, ZWA_HTML, "text/html")
        elif u.path == "/zwa.js":
            self._send(200, ZWA_JS, "text/javascript")
        elif u.path == "/ziehen.html":
            self._send(200, ZIEHEN_HTML, "text/html")
        elif u.path == "/ziehen.js":
            self._send(200, ZIEHEN_JS, "text/javascript")
        elif u.path == "/ziehen.png":
            self._send(200, ZIEHEN_PNG, "image/png")
        elif u.path == "/auswahl.html":
            self._send(200, AUSWAHL_HTML, "text/html")
        elif u.path == "/auswahl.js":
            self._send(200, AUSWAHL_JS, "text/javascript")
        elif u.path == "/upload.html":
            self._send(200, UPLOAD_HTML, "text/html")
        elif u.path == "/upload.js":
            self._send(200, UPLOAD_JS, "text/javascript")
        elif u.path == "/export.html":
            self._send(200, EXPORT_HTML, "text/html")
        elif u.path == "/export.js":
            self._send(200, EXPORT_JS, "text/javascript")
        elif u.path == "/start.html":
            self._send(200, START_HTML, "text/html")
        elif u.path == "/start.js":
            self._send(200, START_JS, "text/javascript")
        elif u.path == "/last.html":
            self._send(200, LAST_HTML, "text/html")
        elif u.path == "/last.js":
            self._send(200, LAST_JS, "text/javascript")
        elif u.path == "/cache.html":
            self._send(200, CACHE_HTML, "text/html")
        elif u.path == "/cache.png":
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(CACHE_PNG)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(CACHE_PNG)
        elif u.path == "/verweis.pdf":
            data = pdf("Link", "http://127.0.0.1:%d/ansicht-link-test-web" % self.server.server_address[1])
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
        elif u.path in ("/anmelden.html", "/konto.html"):
            # H3: Was die Kachel mitschickt, sieht nur der Server (HttpOnly wie bei echten Anmeldungen).
            REPORTS.append({"seite": "konto-kopf", "pfad": u.path, "query": u.query,
                            "cookie": self.headers.get("Cookie") or ""})
            data = KONTO_HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            name = dict(parse_qsl(u.query)).get("name")
            if u.path == "/anmelden.html" and name and name.isalnum():
                self.send_header("Set-Cookie", "h3anmeldung=%s; Max-Age=86400; Path=/; HttpOnly; SameSite=Lax" % name)
            self.end_headers()
            self.wfile.write(data)
        elif u.path == "/konto.js":
            self._send(200, KONTO_JS, "text/javascript")
        elif u.path == "/hits":
            self._send(200, json.dumps(HITS), "application/json")
        elif u.path == "/reports":
            self._send(200, json.dumps(REPORTS), "application/json")
        else:
            self._send(404, "nicht gefunden", "text/plain")

    def do_POST(self):
        """POST /upload (multipart/form-data): Name und Anfang des Inhalts jeder Datei als Bericht."""
        u = urlsplit(self.path)
        HITS.append("POST " + u.path)
        laenge = int(self.headers.get("Content-Length") or 0)
        if u.path != "/upload" or not 0 < laenge <= MAX_POST:
            self._send(400, "nein", "text/plain")
            return
        roh = self.rfile.read(laenge)
        kopf = ("Content-Type: %s\r\nMIME-Version: 1.0\r\n\r\n" % self.headers.get("Content-Type", "")).encode()
        nachricht = email.message_from_bytes(kopf + roh, policy=email.policy.HTTP)
        for teil in nachricht.iter_parts() if nachricht.is_multipart() else []:
            if teil.get_param("name", header="content-disposition") == "datei":
                inhalt = teil.get_payload(decode=True) or b""
                REPORTS.append({"seite": "upload-post", "name": teil.get_filename() or "",
                                "groesse": str(len(inhalt)), "inhalt": inhalt[:200].decode("utf-8", "replace")})
        self._send(200, "<!DOCTYPE html><p>angekommen</p>", "text/html")


if __name__ == "__main__":
    addr = sys.argv[3] if len(sys.argv) > 3 else "127.0.0.1"
    ThreadingHTTPServer((addr, int(sys.argv[1])), H).serve_forever()
