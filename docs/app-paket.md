# App-Pakete für den App-Store (für App-Autoren)

One Humanity OS installiert **statische Web-Apps** (HTML, CSS, JavaScript, Bilder, Schriften, Ton) aus GitHub-Releases.
Es gibt keinen Build und kein `npm install` auf dem Gerät, und Server-Teile (Node.js, Python …) sind nicht möglich.
Geprüft und entpackt wird in `onehumanity_os/apppaket.py`; die Tests liegen in `tests/unit/test_apppaket.py`.

Stand: Schritt A7 (Paket prüfen und entpacken, installierte Apps als Kacheln mit CSP und Inhaltsfilter, Suchen und
Installieren aus GitHub über die System-API, Netz des Daemons nur zu GitHub, Store-Kachel, Updates).

## So veröffentlichst du eine App

1. Das Repo bekommt das Topic `onehumanity-app` (z. B. `gh repo edit --add-topic onehumanity-app`). Nur solche Repos
   zeigt der Store ohne Suchwörter, und mit Suchwörtern stehen sie vor allen anderen Treffern aus GitHub. Andere Repos
   lassen sich über die Repo-Adresse prüfen und installieren, mit der Warnung „unbekannte Quelle“. In der Suche erscheinen
   sie nur als Webseite oder Projekt.
2. Pro Release genau **eine** Datei `onehumanity-app.zip` hochladen (z. B. `gh release create v1.2.0 onehumanity-app.zip`).
   GitHub nennt für hochgeladene Release-Dateien eine SHA-256 (`digest`). Das System prüft sie vor dem Entpacken. Releases
   ohne diese Angabe lassen sich nicht installieren.
3. Die Version im Manifest muss zum Tag passen, ohne führendes `v`: Tag `v1.2.0` → `"version": "1.2.0"`.
4. Dasselbe `onehumanity.json` liegt im Repo (Stand des Tags) und im Paket. Vor der Installation zeigt die Store-Kachel das
   Manifest aus dem Repo an. Weicht das im Paket davon ab, bricht die Installation ab.

Paket bauen, z. B. aus dem fertigen Ordner `dist/`:

```
cd dist && zip -r -X ../onehumanity-app.zip .
```

## Aufbau des Pakets

- Im obersten Ordner des ZIP liegt `onehumanity.json` (nicht in einem Unterordner wie `dist/onehumanity.json`).
- Dazu die Startseite (Standard `index.html`) und alle Dateien der App.
- ZIP ohne Kompression oder mit Deflate. Nicht erlaubt: Verschlüsselung, ZIP64, mehrteilige Archive, Links und Sonderdateien.

## Manifest `onehumanity.json`

```json
{
  "name": "Bildbearbeitung",
  "symbol": "bilder/symbol.svg",
  "version": "1.2.0",
  "domains": ["api.example.org"],
  "start": "index.html",
  "wasm": false
}
```

| Schlüssel | Pflicht | Regel |
|---|---|---|
| `name` | ja | Anzeigename, 1–40 Zeichen, keine Steuer- oder Formatzeichen, kein Leerraum am Rand |
| `symbol` | ja | Pfad zu einem Bild im Paket: `.png`, `.svg` oder `.webp`, höchstens 256 KB |
| `version` | ja | 1–32 Zeichen aus `A-Z a-z 0-9 . _ + -`, am Anfang und Ende ein Buchstabe oder eine Ziffer |
| `domains` | ja | Liste mit höchstens 32 Hostnamen, die die App erreichen darf, z. B. `api.example.org`. Ohne Schema, ohne Port, ohne `*`, keine IP-Adressen, nicht `localhost`; internationale Namen als `xn--…`. Leere Liste = kein Netz. |
| `start` | nein | Startseite im Paket (`.html` oder `.htm`), Standard `index.html` |
| `wasm` | nein | `true` erlaubt WebAssembly, Standard `false` |
| `oeffnet` | nein | Typen von Dateien, die die App öffnen kann: Liste aus `bild`, `pdf`, `text`, `audio`, `video`, `dokument`, `archiv` (je höchstens einmal). Siehe „Dateien öffnen“. |

Andere Schlüssel, doppelte Schlüssel und Dateien über 16 KB werden abgelehnt. Die Datei ist UTF-8.

## Content-Security-Policy

Das System setzt in **jede** HTML-Datei am Anfang (nach einem `<!DOCTYPE …>`) ein
`<meta http-equiv="Content-Security-Policy">` und ein UTF-8-BOM. Die Richtlinie folgt aus dem Manifest:

```
default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline';
img-src 'self' data: blob: https://<domain>…; media-src 'self' data: blob: https://<domain>…;
font-src 'self' data: https://<domain>…; connect-src 'self' data: blob: https://<domain>… wss://<domain>…;
worker-src 'self'; manifest-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'self'
```

Was das für die App heißt:

- JavaScript nur aus Dateien im Paket. Inline-Script (`<script>…</script>`, `onclick="…"`), `eval` und `new Function`
  laufen nicht. Scripte von fremden Servern (CDN) auch nicht: Bibliotheken gehören ins Paket.
- CSS aus dem Paket, Inline-Stile sind erlaubt.
- Netz (fetch, WebSocket), Bilder, Ton/Video und Schriften von außen nur von den Domains im Manifest, nur über `https:` und
  `wss:`.
- WebAssembly nur mit `"wasm": true` (dann `'wasm-unsafe-eval'`). Ohne diese Freigabe gibt es in der App kein
  `WebAssembly`-Objekt, und ein Paket mit `.wasm`-Dateien wird abgelehnt.
- Keine Frames, keine Plugins.

In der VM geprüft (WPE WebKit 2.48.3, cog 0.18.5; `tests/vm/test_a2.py`): `'self'` passt zu `oneapp://<app-id>`,
Scripte aus dem Paket laufen, und `fetch()` auf eigene Dateien geht. Inline-Script, `eval`, `new Function`, fremde
Domains und die Daemon-API blockiert die CSP. Das BOM erzwingt UTF-8 auch gegen ein `<meta charset>`. Ein Kommentar vor
dem Doctype bringt kein Script an der CSP vorbei. **Nicht** durchgesetzt hat WebKit 2.48 das Fehlen von
`'wasm-unsafe-eval'`: WebAssembly lief trotzdem. Deshalb schaltet das System WebAssembly im Prozess einer App ohne
`"wasm": true` ganz ab (Option `JSC_useWasm=false` von JavaScriptCore, ebenfalls in der VM geprüft).

### Navigation: nur eigene Seiten und Domains aus dem Manifest

Die CSP hält keine Navigation der ganzen Seite auf. Ohne weitere Sperre könnte eine App ihre Kachel per Link oder
`location.href` auf jede Website schicken und dabei Daten in der Adresse mitgeben (in der VM geprüft: die fremde Seite
lud). Deshalb bekommt jede App-Kachel zusätzlich einen Inhaltsfilter von WebKit (`cog --content-filter`, Regeln aus
`apppaket.inhaltsfilter`): Laden über `http:`/`https:` und `ws:`/`wss:` ist gesperrt, außer zu den Domains im Manifest
(`https:` und `wss:`, Standard-Port) – für Seiten, Unterseiten und Verbindungen. Die eigenen Seiten
(`oneapp://<app-id>/…`), `data:` und `blob:` betrifft er nicht.

Was das für die App heißt:

- Links und `location` nur auf eigene Seiten oder auf Domains aus dem Manifest. Ein Link auf eine andere Website (z. B.
  die Projektseite auf GitHub) zeigt statt der App eine Fehlerseite („The URL was blocked by a content blocker“);
  Schließen und erneut Öffnen startet die App wieder auf ihrer Startseite. Adressen von Websites besser als Text zeigen.
- Neue Fenster: `window.open()` gibt `null` zurück, und ein per Script angeklickter Link mit `target="_blank"` lädt
  nichts (in der VM geprüft; ein echter Mausklick nicht eigens).
- Navigiert die App zu einer Domain aus dem Manifest, zeigt die Kachel diese Website. Für das System bleibt es die App:
  Es übernimmt in einer App-Kachel nur Adressen `oneapp://<app-id>/…` dieser App.

In der VM geprüft (`tests/vm/test_a2.py`, drei Test-Apps): Navigation zu einer fremden Domain und zur Daemon-API
gesperrt, zu einer Domain aus dem Manifest nicht. Kann WebKit den Filter nicht übersetzen, lädt cog ohne ihn weiter (in
der VM mit absichtlich kaputten Regeln geprüft); das System beendet die Kachel dann, sobald cog das meldet.

## Erlaubte Dateien

| Art | Endungen |
|---|---|
| Seiten (bekommen die CSP) | `.html`, `.htm` |
| Code, Stil, Daten | `.js`, `.mjs`, `.css`, `.json`, `.webmanifest`, `.txt`, `.csv` |
| WebAssembly (nur mit `"wasm": true`) | `.wasm` |
| Bilder | `.png`, `.jpg`, `.jpeg`, `.gif`, `.webp`, `.avif`, `.ico`, `.bmp`, `.svg` (geprüft, siehe unten) |
| Schriften | `.woff`, `.woff2`, `.ttf`, `.otf` |
| Ton und Video | `.mp3`, `.ogg`, `.oga`, `.opus`, `.wav`, `.flac`, `.m4a`, `.mp4`, `.webm`, `.ogv` |

Alles andere wird abgelehnt, auch Dateien ohne Endung (`LICENSE` → `LICENSE.txt`), `.xml`, `.xhtml`, `.xsl` und `.svgz`.

**Übersprungen** (nicht entpackt, kein Fehler): `__MACOSX/`, `.DS_Store`, `._*`, `Thumbs.db`, `desktop.ini` und
Quellkarten `*.map`.

### Warum so streng

Die CSP steht als `<meta>` in den HTML-Dateien und schützt nur HTML-Dokumente. Würde WebKit eine andere Datei als Dokument
mit Script öffnen, liefe sie ohne CSP. Deshalb gilt:

- **HTML** muss UTF-8 sein.
- **SVG** muss UTF-8 sein und darf nichts Aktives enthalten. Abgelehnt werden: `<script>`, `<foreignObject>` und andere
  aktive Elemente, Elemente aus XHTML oder MathML, Ereignis-Attribute (`onload`, `onclick` …), Adressen mit Schema in
  `href`/`xlink:href` (außer eingebetteten Bildern `data:image/png|jpeg|gif|webp`), Animationen von `href` oder
  Ereignissen, `xml:base`, eine DTD mit eigenem Teil (`<!DOCTYPE svg [ … ]>`, Entities),
  Verarbeitungsanweisungen wie `<?xml-stylesheet?>` und andere Kodierungen als UTF-8. Ein Doctype, der nur auf die
  SVG-1.1-DTD verweist, ist in Ordnung.
- **Alle anderen Dateien** dürfen nicht wie Markup beginnen: Steht in den ersten 1445 Bytes nach einem BOM und Leerraum
  als Erstes ein `<`, wird das Paket abgelehnt.

## Namen und Grenzen

- Dateinamen nur aus ASCII-Buchstaben, Ziffern, Leerzeichen und `. _ - ~ + @ ( ) [ ] ! $ & ' , ; =`. Kein Leerzeichen am
  Anfang oder Ende eines Namens; keine absoluten Pfade, kein `..`, kein `\`, keine doppelten Namen, keine Datei mit dem
  Namen eines Ordners.
- Höchstens 255 Zeichen je Name, 1024 je Pfad, 16 Ebenen.
- `.eingang` (oben im Paket) ist reserviert: Dort bekommt eine App die Dateien, die man mit ihr öffnet.

| Grenze | Wert |
|---|---|
| Paketdatei | 50 MB |
| Entpackt zusammen | 200 MB |
| Dateien | 5 000 |
| Je Datei | 50 MB |
| Je HTML- oder SVG-Datei (wird ganz geprüft) | 8 MB |
| Einträge im ZIP-Inhaltsverzeichnis (mit Ordnern und übersprungenen Dateien) | 10 000 |

Die Grenzen werden beim Entpacken mitgezählt; die Größenangaben im ZIP allein reichen nicht.

## Was der Store prüft, bevor er „Installieren“ anbietet

Die Suche zeigt bis zu 20 Repos. Von den Apps (Topic) prüft sie die ersten fünf gleich, jede andere die Detailansicht
(`store.details`). Repos ohne Topic prüft nur die Detailansicht. Geprüft wird das neueste Release (`releases/latest`, also keine Entwürfe und keine Vorabversionen).
Fehlt etwas, steht statt des Knopfs der Grund da:

- „Kein Release“, oder der Tag ohne führendes `v` ist keine gültige `version` (siehe Manifest).
- Im Release fehlt `onehumanity-app.zip`, sie ist mehrfach da, noch nicht fertig hochgeladen, größer als 50 MB oder
  ohne SHA-256 (`digest`).
- Kein `onehumanity.json` im Repo beim Stand des Tags, es ist größer als 16 KB oder ungültig, oder seine Version passt
  nicht zum Tag.

Antworten von GitHub speichert das System 10 Minuten zwischen: Ein neues Release erscheint im Store spätestens nach
10 Minuten. Ohne Anmeldung erlaubt GitHub nur wenige Abfragen (Suche 10 je Minute, sonst 60 je Stunde); ist das Limit
erreicht, nennt der Store die Wartezeit.

## Was das System beim Installieren tut

Geladen wird in `onehumanity_os/github.py` (A3), geprüft und entpackt in `apppaket.entpacken()` (A1) und
`meine_apps.InstallierteApps.installieren()` (A2); den Ablauf steuert `onehumanity_os/store.py`.

1. Installiert wird nur ein Release, das der Store vorher angezeigt hat, und nur mit genau der angezeigten SHA-256.
   Die geladene Datei muss diese SHA-256 haben; vorher wird nichts geöffnet. Der Download folgt höchstens fünf
   Weiterleitungen, und nur zu den GitHub-Hosts des Stores (`api.github.com`, `github.com`,
   `raw.githubusercontent.com`, `release-assets.githubusercontent.com`).
2. Inhaltsverzeichnis prüfen: Namen, Arten, Typen, Größen, überlappende Einträge (Zip-Bomben). Erst danach wird geschrieben.
3. Manifest prüfen; Version gegen Tag und gegen das angezeigte Manifest.
4. In einen frischen Zwischenordner entpacken, dabei HTML mit CSP versehen und SVG prüfen. Dateien sind danach nur lesbar
   (0400), Ordner 0700; Rechte aus dem ZIP gelten nie.
5. Erst wenn alles stimmt: auf die Platte schreiben lassen und den Zwischenordner atomar in
   `~/.local/state/onehumanity-os/apps/<app-id>/<version>/` umbenennen. Bei jedem Fehler bleibt nichts zurück. Die
   vorherige Version bleibt für „Zurücksetzen“ liegen, ältere werden gelöscht.

Die App-Kennung ist `<besitzer>-<repo>` in Kleinbuchstaben (nur `a-z 0-9 -`, höchstens 63 Zeichen; längere Namen werden
gekürzt und bekommen 8 Zeichen einer Prüfsumme). Ergeben zwei Repos dieselbe Kennung (`foo-bar/baz` und `foo/bar-baz`),
lehnt das System das zweite ab, solange das erste installiert ist.

## So läuft eine installierte App

In der VM geprüft mit zwei Test-Apps (`tests/vm/test_a2.py`):

- Adresse `oneapp://<app-id>/<start>`: ein eigener Origin je App, sicherer Kontext wie bei `https:`. Die Dateien liefert
  WebKit direkt aus dem Ordner der Version, es läuft kein Server.
- Jede App hat eine eigene Kachel und einen eigenen Prozess mit derselben Sandbox und Netzsperre wie eine Web-Kachel:
  keine Verbindungen ins lokale Netz und zum Gerät selbst, die Daemon-API ist nicht erreichbar. Dazu laden CSP und
  Inhaltsfilter nur aus dem Paket und von den Domains im Manifest, auch beim Navigieren. Eine App ist höchstens einmal
  offen; „Öffnen“ holt die offene Kachel nach vorn.
- Daten der App (localStorage, IndexedDB …) bleiben auf dem Gerät, je App in einem eigenen Ordner
  (`~/.local/state/onehumanity-os/app-daten/<app-id>/`). Andere Apps sehen sie nicht. Der Ordner gehört zur App, nicht
  zur Version: Nach dem Schließen und beim Zurücksetzen sind die Daten noch da. „Entfernen“ löscht Dateien und Daten.
- „Zurücksetzen“ wechselt zur vorherigen Version und startet eine offene Kachel der App am selben Platz neu.

## Dateien öffnen

Eine App mit `"oeffnet"` im Manifest lässt sich in Einstellungen → Dateien als Öffner für diese Typen wählen. Die Typen
richten sich nach der Endung (wie in der Dateien-Kachel):

| Typ | Endungen |
|---|---|
| `bild` | `.png .jpg .jpeg .gif .webp .bmp .avif` |
| `pdf` | `.pdf` |
| `text` | `.txt .md .csv .log .json .xml .ini .conf` |
| `audio` | `.mp3 .ogg .oga .opus .flac .wav .m4a` |
| `video` | `.mp4 .webm .mkv .mov .ogv` |
| `dokument` | `.odt .ods .odp .doc .docx .xls .xlsx .ppt .pptx .rtf` |
| `archiv` | `.zip .tar .gz .tgz .xz .7z .bz2 .zst` |

Eine App bekommt eine Datei nur, wenn man sie dafür gewählt hat und die Datei mit ihr öffnet – nie von selbst, auch
nicht als einzige App für einen Typ. Öffnet man eine Datei, startet die App (oder ihre offene Kachel kommt nach vorn)
und findet die Datei in ihrem Eingang, unter ihrer eigenen Adresse:

- `oneapp://<app-id>/.eingang/liste.json`:
  ```json
  {"version": 1, "dateien": [{"nr": 1, "datei": "1.png", "name": "Urlaub.png", "typ": "bild", "groesse": 48213}]}
  ```
  `nr` steigt mit jeder Datei; es bleiben die letzten 20. `name` ist der Name in Dateien – nur als Text zeigen.
- `oneapp://<app-id>/.eingang/<datei>`: die Datei selbst, nur zum Lesen (z. B. `fetch`, `<img src>`).

Die App liest die Liste beim Start und bei jedem `focus`-Ereignis ihres Fensters neu, mit `cache: "no-store"`; der
Daemon gibt ihrer Kachel den Fokus, sobald eine Datei kommt. Was sie schon gezeigt hat, erkennt sie an `nr`:

```js
let gesehen = 0;
async function eingang() {
  const r = await fetch("/.eingang/liste.json", { cache: "no-store" });
  if (!r.ok) return;                                  // App ohne "oeffnet": kein Eingang
  for (const d of (await r.json()).dateien) {
    if (d.nr <= gesehen) continue;
    gesehen = d.nr;
    zeigen(d.name, "/.eingang/" + d.datei);           // eigene Funktion der App
  }
}
eingang();
window.addEventListener("focus", eingang);
```

Der Eingang gehört zur offenen Kachel: Schließt man sie, sind die Dateien dort weg (die Originale in Dateien bleiben).
Ändern kann die App dort nichts; was sie behalten will, speichert sie in ihren eigenen Daten. Ohne Tastatur (z. B. nur
Touch) gibt es kein `focus`-Ereignis; eine Datei für eine schon offene App zeigt sich dann erst beim nächsten Start.

## Updates

Eine neue Version veröffentlichst du wie die erste: neues Release mit höherer Version, Tag und Manifest passend
(Tag `v1.3.0` → `"version": "1.3.0"`, in Paket und Repo). So kommt sie zu den Nutzern (A6, geprüft in
`tests/unit/test_store_updates.py` und in der VM mit `tests/vm/test_a6.py`):

1. Das System sieht nach, wenn jemand den Store öffnet oder den Reiter „Installiert“ wählt, und von selbst, sobald die
   letzte vollständige Prüfung einen Tag her ist (frühestens 5 Minuten nach dem Start). Es fragt je installierter App
   einmal `releases/latest` ab und speichert die Antwort 10 Minuten zwischen. Das Manifest des neuen Tags kommt über
   raw.githubusercontent.com; geladen wird dabei nichts.
2. Ist das Release neuer als die installierte Version, zeigt der Store einen Hinweis über der Suche, einen Punkt am
   Reiter „Installiert“ und dort „Auf 1.3.0 aktualisieren“. Fehlt etwas (siehe oben), steht der Grund da.
3. Installiert wird erst nach der Bestätigung, und nur genau das angezeigte Release mit der angezeigten SHA-256. Hat sich
   die Liste der erlaubten Domains geändert, hebt der Dialog neue Domains hervor („neu“) und nennt weggefallene
   („entfällt“). Die Warnung „unbekannte Quelle“ kommt nur beim ersten Installieren, nicht beim Update.

Was als neuer zählt:

- Verglichen wird die Version Teil für Teil: Zahlen als Zahlen (`1.10.0` ist neuer als `1.9.0`), andere Teile nach dem
  Alphabet ohne Groß- und Kleinschreibung. Eine Vorabversion ist älter als dieselbe Version ohne Zusatz
  (`1.3.0-beta.1` < `1.3.0`); was nach `+` steht, zählt nicht (`1.3.0+build.7` = `1.3.0`).
- Es zählt nur das neueste Release auf GitHub (`releases/latest`): ohne Entwürfe und ohne als Vorabversion markierte
  Releases.
- Ein älteres oder gleiches Release bietet der Store nie an, auch wenn es das neueste auf GitHub ist (z. B. nachdem du
  ein Release gelöscht hast).

Nach dem Update:

- Eine offene Kachel der App startet am selben Platz neu.
- Die Daten der App bleiben (localStorage, IndexedDB …): Origin und Datenordner gehören zur App, nicht zur Version. Die
  neue Version muss also mit den Daten der alten zurechtkommen, z. B. mit einer Versionsnummer im Speicher und einer
  Umstellung beim Start.
- Die bisherige Version bleibt auf dem Gerät: „Zurück auf 1.2.0“ wechselt ohne Download. Danach bietet der Store das
  Update wieder an; erneut aktualisieren tauscht nur (auch ohne Download).

Ohne Anmeldung erlaubt GitHub 60 Abfragen je Stunde. Ist das Limit erreicht, nennt der Store die Wartezeit, und die
tägliche Prüfung versucht es frühestens nach einer Stunde wieder. Wann zuletzt vollständig geprüft wurde, steht in
`~/.local/state/onehumanity-os/store.json`.
