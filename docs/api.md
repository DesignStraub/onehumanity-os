# System-API des Daemons (`onehumanity_os`)

Shell und Kommandozeile sprechen **nur** mit dieser API. Nur der Daemon spricht mit Sway (über `compositor_sway.py`) und mit Linux.

## Zugänge

| Zugang | Adresse | Für | Schutz |
|---|---|---|---|
| HTTP | `http://127.0.0.1:7777` (nur Loopback) | Leiste (Shell), Suche, System-Kacheln (auch der App-Store) | Token je Rolle, Host-, Origin-Prüfung |
| Unix-Socket | `$XDG_RUNTIME_DIR/onehumanity-os.sock` (`/run/onehumanity-os/onehumanity-os.sock`) | `onectl`, Tests, Tastenkürzel | Rechte `0600`, Peer-UID = Daemon-UID |

Beide Zugänge nutzen dieselben Endpunkte und dasselbe JSON-Format.

**Wer die API erreicht (E2):** Die Shell (System-Kachel) läuft in der cgroup des Dienstes und erreicht `127.0.0.1:7777`. Web-Kacheln laufen in der cgroup `web`; für sie verwirft nftables jede Verbindung nach Loopback (außer dem DNS-Resolver `127.0.0.53:53`) und in private Netze. Eine Webseite kommt also schon auf Netzebene nicht an den Daemon – die Prüfungen unten (Token, Host, Origin) sind die zweite Schicht. Details: `docs/security.md`.

### Regeln für HTTP (Shell)
1. `Host` muss genau `127.0.0.1:7777` sein, sonst **403 `bad_host`** (Schutz gegen DNS-Rebinding). Das gilt auch für die statischen Shell-Dateien.
2. Für `/api/*`:
   - `Origin` ist optional (Browser senden ihn bei Same-Origin-GET nicht). **Wenn** er gesendet wird, muss er `http://127.0.0.1:7777` sein, sonst **403 `bad_origin`**. Anfragen fremder Seiten (Kacheln) tragen immer einen fremden `Origin`.
   - `Sec-Fetch-Site`, falls vorhanden, muss `same-origin` oder `none` sein, sonst **403 `bad_origin`**.
   - `OPTIONS` (CORS-Preflight) wird immer mit **403 `no_cors`** abgelehnt. Die API sendet nie `Access-Control-*`-Header.
   - Header `X-OneHumanity-Token` muss das Sitzungs-Token sein (Vergleich mit `secrets.compare_digest`), sonst **401 `bad_token`**.
3. **Rollen:** Jede Seite des Daemons hat ein eigenes Token und damit eine Rolle. Was nicht in der Tabelle steht: **403 `forbidden`**.

   | Rolle (Seite) | darf |
   |---|---|
   | `shell` (Leiste) | alles |
   | `suche` | `GET /api/suche`, `GET /api/suche/zustand`, `GET /api/vorlage`, `GET /api/layouts`, `GET /api/apps/{kennung}/symbol`; Befehle aus `suche.BEFEHLE`: `kachel.oeffnen`, `kachel.zeigen`, `kachel.schliessen`, `kachel.wechseln`, `seite.weiter`, `seite.zurueck`, `seite.zeigen`, `app.oeffnen`, `favorit.oeffnen`, `favorit.hinzufuegen`, `favorit.entfernen`, `raum.laden`, `raum.speichern`, `layout.setzen`, `layout.speichern`, `layout.loeschen`, `aufteilung.anpassen`, `suche.schliessen`, `vorlage.oeffnen`, `vorlage.setzen`, `dateien.oeffnen`, `einstellungen.oeffnen`, `store.oeffnen`, `sperre.sperren`, `stromsparen.setzen` |
   | `vorlage` | `GET /api/variablen` |
   | `dateien` | `GET /api/dateien`, `GET /api/dateien/inhalt`; Befehle aus `server.DATEIEN_BEFEHLE`: `ordner.anlegen`, `datei.umbenennen`, `datei.verschieben`, `datei.loeschen`, `datei.wiederherstellen` |
   | `einstellungen` | `GET /api/einstellungen`, `GET /api/einstellungen/wlan`, `GET /api/einstellungen/zeitzonen`, `GET /api/einstellungen/bereich`, `GET /api/einstellungen/bilder`, `GET /api/sperre/bild`; Befehle aus `server.EINSTELLUNGEN_BEFEHLE`: `darstellung.setzen`, `leiste.setzen`, `leiste.zuruecksetzen`, `tastatur.setzen`, `zeitzone.setzen`, `sprache.setzen`, `zeit.synchronisieren`, `ton.setzen`, `ton.stumm`, `helligkeit.setzen`, `wlan.verbinden`, `wlan.trennen`, `bluetooth.schalten`, `bluetooth.suchen`, `bluetooth.verbinden`, `bluetooth.trennen`, `bluetooth.entfernen`, `energie.neustart`, `energie.ausschalten`, `energieprofil.setzen`, `bildschirm.automatisch`, `stromsparen.setzen`, `suchmaschine.setzen`, `sperre.sperren`, `sperre.automatisch`, `sperre.hintergrund`, `sperre.bild`, `passwort.setzen`, `passwort.entfernen`, `cache.schalten`, `cache.leeren`, `einrichtung.starten`, `update.zuruecksetzen`, `update.verlauf`, `update.pruefen`, `update.kanal` |
   | `notizen` | `GET /api/notizen`, `GET /api/notizen/inhalt`; Befehle aus `server.NOTIZEN_BEFEHLE`: `notiz.speichern`, `notiz.umbenennen`, `notiz.loeschen` |
   | `rechner` | nichts – der Rechner rechnet nur in der Seite |
   | `sperre` | `GET /api/sperre`, `GET /api/sperre/bild`; Befehl aus `server.SPERRE_BEFEHLE`: `sperre.entsperren` |
   | `einrichtung` | `GET /api/einrichtung`, `GET /api/einstellungen/wlan`, `GET /api/einstellungen/zeitzonen`; Befehle aus `server.EINRICHTUNG_BEFEHLE`: `sprache.setzen`, `tastatur.setzen`, `wlan.verbinden`, `zeit.synchronisieren`, `zeitzone.setzen`, `passwort.setzen`, `einrichtung.abschliessen` |
   | `store` (App-Store) | `GET /api/apps`, `GET /api/apps/{kennung}/symbol`, `GET /api/store/anfrage`; Befehle aus `server.STORE_BEFEHLE`: `store.suchen`, `store.details`, `store.updates`, `app.installieren`, `app.zuruecksetzen`, `app.entfernen`, `app.oeffnen` – mit GitHub spricht nur der Daemon |
   | `inbox` (Inbox, U6b) | Befehle aus `server.INBOX_BEFEHLE`: `inbox.liste`, `inbox.gelesen`, `inbox.entfernen`, `energie.neustart` („Jetzt neu starten“ bei „Neustart empfohlen“), `einstellungen.oeffnen` – Nachrichten schreibt nur der Daemon selbst |
   | `hinweis` (Hinweis „Was ist neu?“, U6b) | nur `inbox.oeffnen` (`server.HINWEIS_BEFEHLE`); keine GET-Endpunkte |

   Den Zustand (`GET /api/state`) liest nur die Leiste.

   **Gesperrt (S5):** Solange der Bildschirm gesperrt ist, bekommt jede Rolle und auch der Unix-Socket (also auch Tastenkürzel) für alles außer `GET` **423 `locked`** – ausgenommen `sperre.entsperren` und `sperre.sperren`. Siehe Sperrbildschirm.

   **Einrichtung läuft (Schritt 10):** Solange die Einrichtung beim ersten Start läuft, bekommt jede andere Rolle und der Unix-Socket (also auch Tastenkürzel) für alles außer `GET` **423 `setup_running`** – ausgenommen `sperre.sperren`, `sperre.entsperren`, `einrichtung.abschliessen` und `einrichtung.starten`. Gesperrt bekommt auch die Einrichtung **423 `locked`**. Siehe Einrichtung.
4. Jedes Token erzeugt der Daemon beim Start: `secrets.token_urlsafe(32)` (256 Bit). Die Shell bekommt es im URL-Fragment `#token=…&output=…`, das der Browser nie an einen Server sendet. Die Shell entfernt es sofort per `history.replaceState` aus der Adresse.
5. Bodies: höchstens 64 KiB (**413 `too_large`**), `Content-Type: application/json` (**415 `bad_content_type`**), gültiges JSON ohne doppelte Schlüssel (**400 `bad_json`**).
6. Alle Antworten tragen `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` sowie `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, `Cache-Control: no-store`.

### Statische Dateien (nur HTTP, ohne Token)
`GET /`, `GET /shell.js`, `GET /shell.css`, `GET /bewegung.js` (kleine Animations-Hilfe der Leiste, Web Animations API), `GET /suche(.js|.css)`, `GET /vorlage(.js|.css)`, `GET /dateien(.js|.css)`, `GET /einstellungen(.js|.css)`, `GET /notizen(.js|.css)`, `GET /rechner(.js|.css)`, `GET /sperre(.js|.css)`, `GET /einrichtung(.js|.css)`, `GET /store(.js|.css)`, `GET /herz.svg` (Weltherz für Einstellungen und Einrichtung). Sie enthalten keine Geheimnisse. Nur die Seiten Dateien, Einstellungen, Sperre, Suche und Store haben `img-src 'self' blob:` (Bildvorschau, Hintergrundbild bzw. Symbole installierter Apps aus dem eigenen `fetch`).

## Fehlerformat
```json
{"error": {"code": "bad_url", "message": "Schema nicht erlaubt: 'file' (nur http, https)"}}
```
Manche Fehler tragen weitere Felder, z. B. `rate_limited` die Wartezeit: `{"error": {"code": "rate_limited", "message": "…", "warten": 42}}`.

| Status | Codes |
|---|---|
| 400 | `bad_url`, `bad_body`, `bad_json`, `bad_layout`, `bad_slot`, `bad_page`, `bad_output`, `bad_direction`, `bad_since`, `bad_name`, `bad_workspace`, `bad_length`, `bad_params`, `bad_password`, `bad_divider` |
| 401 | `bad_token` |
| 403 | `bad_host`, `bad_origin`, `no_cors`, `bad_peer`, `forbidden` (Rolle), `wrong_password` |
| 404 | `not_found`, `unknown_command`, `unknown_app` |
| 405 | `method_not_allowed` |
| 409 | `too_many_tiles` (max. 16), `no_output`, `shell_not_ready`, `exists`, `not_available`, `nothing_to_adjust`, `not_adjusting`; App-Store: `not_shown`, `changed`, `up_to_date`, `already_installed`, `busy`, `app_busy`, `app_conflict`, `app_missing`, `version_exists`, `too_many_apps`, `no_previous`, `stale` |
| 413 | `too_large` |
| 415 | `bad_content_type`, `not_an_image` |
| 422 | `bad_package` (App-Paket ungültig, siehe `docs/app-paket.md`) |
| 423 | `locked` (Bildschirm gesperrt), `setup_running` (Einrichtung läuft) |
| 429 | `too_many_attempts` (Wartezeit nach falschen Passwörtern), `rate_limited` (GitHub-Limit; Feld `warten` in Sekunden) |
| 500 | `write_failed` (Merker der Einrichtung bzw. `apps.json` nicht geschrieben) |
| 501 | `not_available` (Teil des Daemons nicht verfügbar, z. B. der App-Store in Tests) |
| 502 | `github_unreachable`, `github_error`, `github_too_large` (App-Store: GitHub nicht erreichbar, unerwartete oder zu große Antwort) |

## Endpunkte

Platzhalter: `{id}` ist eine Kachel-ID (`t1`, `t2`, …) oder `focused` (zuletzt fokussierte Kachel). `{name}` ist ein Ausgabename (`HEADLESS-1`, `Virtual-1`, …) oder `focused`.

### `GET /api/state[?since=N]`
Zustand aller Ausgaben und Kacheln. Mit `since=N` wartet die Anfrage (Long-Poll, max. 25 s), bis `version > N`.
```json
{
  "version": 12,
  "layouts": ["full", "halves", "thirds", "columns", "quarters"],
  "slot_counts": {"full": 1, "halves": 2, "thirds": 2, "columns": 3, "quarters": 4},
  "focused_tile": "t3",
  "suche_offen": false,
  "anpassen": null,
  "darstellung": {"bg": "#000000", "akzent": "#ffffff", "abstand": 12},
  "outputs": [{
    "name": "HEADLESS-1", "rect": {"x": 0, "y": 0, "w": 1280, "h": 800},
    "layout": "halves", "slots": 2, "anpassbar": true,
    "seite": 1,
    "seiten": [{"layout": "halves", "kacheln": ["t1", "t2"]}, {"layout": "full", "kacheln": ["t3"]}],
    "tiles": [{"id": "t3", "art": "web", "url": "https://example.org/", "current_url": "https://example.org/seite2",
               "slot": 0, "stored_slot": 2, "seite": 1,
               "visible": true, "home_output": "HEADLESS-1", "ready": true,
               "rect": {"x": 12, "y": 12, "w": 1256, "h": 724}}]
  }],
  "favoriten": {"liste": [{"typ": "kachel", "url": "https://example.org/", "feld": 0},
                          {"typ": "raum", "name": "arbeit"}],
                "fehler": null},
  "leiste": {"farbe": "#000000", "form": "schwebend", "datum": true, "sekunden": false, "animationen": true,
             "prozent": true,
             "elemente": [{"name": "suche", "ort": "links"}, {"name": "desktops", "ort": "links"}, "…"]},
  "uhr": {"zeitzone": "Europe/Berlin"},
  "sprache": "de",
  "geraete": {"akku": {"verfuegbar": true, "prozent": 87, "laedt": false, "voll": false, "netzteil": false},
              "strom": {"systemakku": true, "gehaeuse": 10, "laptop": true, "netzteil": false, "akkubetrieb": true},
              "netz": {"art": "wlan", "geraet": "wlan0", "verbunden": true, "staerke": 3},
              "bluetooth": {"verfuegbar": true, "an": true, "verbunden": ["Kopfhörer"]},
              "ton": {"verfuegbar": true, "lautstaerke": 40, "stumm": false}},
  "stromsparen": {"modus": "automatisch", "wirksam": true, "stark": true, "grund": "akkubetrieb", "laptop": true,
                  "netzteil": false},
  "meldung": {"nr": 3, "text": "Dokument: Ohne CryptPad-Konto nach dem Schließen nicht mehr auffindbar"}
}
```
**Desktops:** Die Kacheln einer Ausgabe stehen in einer Reihenfolge (`stored_slot` = Position). Hat das Layout weniger Felder, als Kacheln offen sind, entstehen weitere Desktops (`seiten`, Regel `layout.seiten`): je volle Gruppe ein Desktop im Layout der Ausgabe; ein Rest, der nicht aufgeht, bekommt je Kachel einen Einzel-Desktop (`full`). Beispiel: 4 Kacheln, Layout `columns` (3 Felder) → `[t1 t2 t3]`, `[t4]`. `seite` der Ausgabe = sichtbarer Desktop (0 = erster). Je Kachel: `seite` = ihr Desktop, `slot` = ihr Feld dort, `visible: false` = sie liegt auf einem anderen Desktop (Fenster im Scratchpad, verdeckt nie etwas). Sichtbar ist immer der Desktop der aktiven Kachel. Passen alle Kacheln auf einen Desktop, ist die Position das Feld (freie Felder dazwischen bleiben frei).

`url` = Start-URL. `current_url` = zuletzt festgeschriebene Navigation in der Kachel (siehe "Aktuelle URL" unten). `favoriten.fehler` enthält die Meldung, wenn `favoriten.json` ungültig ist (dann ist die Liste leer).

`meldung` (G): Hinweis der zuletzt geöffneten App mit Hinweis (`app.oeffnen`, siehe Apps). `nr` zählt ab 0 hoch. Die Leiste zeigt den Text 10 s lang, wenn sie eine neue `nr` sieht; die erste nach ihrem eigenen Start merkt sie sich nur.

`layouts` / `layout_felder`: alle Layout-Namen (Standard zuerst, dann eigene alphabetisch; `layouts_standard` nennt die fünf festen) und je Layout seine Felder als Bruchteile `[x0, y0, x1, y1]` der Fläche. Die Leiste zeichnet daraus ihre Symbole und bietet nur Layouts an, deren Feldzahl ≤ Zahl der offenen Kacheln der Ausgabe ist (mindestens 1; das aktive immer).

`anpassen` (Schritt 9): `null` oder, solange eine Aufteilung angepasst wird, `{"ausgabe", "vorher", "stand", "vorschlag", "felder": [[x0, y0, x1, y1]…]}` (Felder des Entwurfs als Bruchteile). `outputs[].anpassbar`: Der sichtbare Desktop zeigt das Layout der Ausgabe und es hat mindestens eine Teilung – nur dann zeigt die Leiste den Knopf "Aufteilung anpassen". `layout` und `seiten` nennen auch beim Anpassen das Layout davor. Siehe Aufteilung anpassen.

`eigene_layouts` (E5): `{"fehler": text|null}` – Meldung, wenn `layouts.json` ungültig war (dann beiseitegelegt als `layouts-ungueltig.json`); die Leiste zeigt sie als Hinweis.

`sprache`: Sprache der Oberfläche (`de` oder `en`, Befehl `sprache.setzen`). Die Leiste und die Seiten des Daemons übersetzen sich sofort (`shell/texte.js`); neue Seiten bekommen sie zusätzlich im Fragment (`#token=…&sprache=en`).

`geraete`: Gerätestatus für die Symbole der Leiste (`geraete.py`). Akku und Netz liest der Daemon selbst alle 3 s aus `/sys/class/power_supply`, `/proc/net/route` und `/proc/net/wireless` (ohne root); Ton und Bluetooth fragt er den Einstellungs-Dienst alle 30 s und sofort nach jedem `ton.*`/`bluetooth.*`/`wlan.*`-Befehl. Nur Änderungen wecken den Long-Poll. `akku.verfuegbar: false` (kein Akku, Zubehör zählt nicht) blendet das Akku-Symbol aus, ebenso Bluetooth ohne Adapter und Ton ohne Soundkarte. `netz.art`: `wlan` (mit `staerke` 1–4), `lan` (`verbunden: false` = Kabel ohne Standardroute) oder `keins` (`wlan_moeglich` = es gibt WLAN-Hardware). Ein Klick auf ein Symbol öffnet die Einstellungen im passenden Bereich (`einstellungen.oeffnen bereich=…`). **Bluetooth auf echter Hardware ungetestet** (die VM hat keinen Adapter).

`zuletzt` (E3): `{"sicherer_start": bool, "fehlstarts": n, "fehler": text|null, "ladbar": bool}`. `sicherer_start` = die letzten zwei Starts sind gescheitert, das Raster startete leer. `fehler` = der gespeicherte Zustand war ungültig. `ladbar` = es gibt einen beiseitegelegten Zustand (`zuletzt-gescheitert.json`), den `zustand.laden` lädt.

### Letzter Zustand und sicherer Start (E3)

Dateien in `~/.local/state/onehumanity-os/` (Rechte `0600`, atomar geschrieben):
- `zuletzt.json` – Arbeitsraum im Schema von M6. Wird höchstens einmal pro Sekunde geschrieben und nur, wenn sich der Inhalt geändert hat. Beim Start wird er geprüft und geladen; fehlt eine Ausgabe, gilt die Stapel-Regel.
- `start.json` – `{"fehlstarts": n}`. Jeder Start zählt +1. Zurück auf 0 geht es, wenn die Shell die API erreicht hat und der Daemon danach 30 s läuft (`ONEHUMANITY_STABIL_NACH`), oder bei sauberem Beenden (SIGTERM).
- `zuletzt-gescheitert.json` – bei `fehlstarts ≥ 2` (sicherer Start) oder ungültiger Datei wird `zuletzt.json` hierher verschoben, damit es nicht überschrieben wird.

Stirbt Sway, enden alle Kacheln. Dieser leere Zwischenstand wird nicht gespeichert.

### `POST /api/tiles` – Kachel öffnen
Eingabe `{"url": "https://…", "output": "HEADLESS-1"}` (`output` optional, Standard: fokussierte Ausgabe).
Die URL muss `http:` oder `https:` sein, ohne Zugangsdaten, ohne Leer- und Steuerzeichen, max. 2048 Zeichen, und darf nicht auf die API selbst zeigen (Loopback + Port 7777, auch `127.1`, `2130706433`, `[::1]`, `*.localhost`).
Die Kachel kommt ans Ende der Reihenfolge: ins **nächste freie Feld**, und ist der letzte Desktop voll, auf einen **weiteren Desktop**. Sie bekommt den Fokus, ihr Desktop wird sichtbar.
Antwort **201** `{"id": "t3", "output": "HEADLESS-1", "slot": 1, "url": "https://…/"}`.

### `DELETE /api/tiles/{id}` – Kachel schließen
Antwort `{"closed": "t3"}`. Der Prozess wird beendet, das Profil auf tmpfs gelöscht.

### `POST /api/tiles/{id}/focus`
Kachel fokussieren. Liegt sie auf einem anderen Desktop, wird dieser sichtbar.

### `POST /api/tiles/{id}/cycle`
Nächsten Desktop der Ausgabe dieser Kachel zeigen (wie `seite.weiter`; früher: nächster Reiter im Feld). Antwort `{"output": "HEADLESS-1", "seite": 2, "seiten": 3}` (`seite` ab 1).

### `POST /api/tiles/{id}/move`
Entweder `{"direction": "next" | "prev" | "other-output"}` oder `{"output": "HEADLESS-2", "slot": 0}` (`slot` optional, Standard: nächstes freies Feld).
`next`/`prev` laufen durch alle Felder aller Ausgaben (links nach rechts). Antwort `{"id", "output", "slot"}`.

### `POST /api/outputs/{name}/layout`
Eingabe `{"layout": NAME}` – ein Standard-Layout (`full`, `halves`, `thirds`, `columns`, `quarters`) oder ein eigenes.

### Layouts (E5): ein Format, Raster 12 × 12 oder fein 48 × 48
Jedes Layout ist eine Liste von Feldern `[x, y, b, h]` in ganzen Einheiten eines Rasters je Bildschirm: 12 × 12 (Standard) oder fein 48 × 48 (entsteht beim Ziehen der Ränder, Schritt 9). Die Standard-Layouts sind im selben Format beschrieben (`thirds` = `[0,0,4,12]` + `[4,0,8,12]`, `columns` = 3 × `[·,0,4,12]`, `quarters` = 4 × 6 × 6). Pixel: Kante = Fläche × Einheit / Raster, abgerundet; benachbarte Felder teilen sich die Kante.

Regeln (geprüft im Daemon, Editor zeigt sie vorher): im Raster; keine Überlappung (Berühren erlaubt); jedes Feld mindestens 1/6 der Fläche breit und hoch (2 × 2 Einheiten im 12er-, 8 × 8 im 48er-Raster); 1–9 Felder; Lücken erlaubt (der Editor nennt die freien Einheiten). Name `[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}`, kein Standard-Name (auch nicht in anderer Schreibweise); höchstens 32 eigene Layouts.

- `GET /api/layouts` (Shell, Suche) → `{"layouts": [{"name", "felder": [[x,y,b,h]…], "raster": 12|48, "luecken": n, "standard": bool}], "raster": 12, "raster_erlaubt": [12, 48], "min_seite": 2, "max_felder": 9, "max_eigene": 32, "fehler": text|null}` (`raster`/`min_seite`: Vorgabe für neue Layouts; jedes Layout nennt sein eigenes Raster)
- Befehl `layout.speichern` `{"name", "felder": "x,y,b,h;x,y,b,h…", "raster"?: "12"|"48"}` → legt an oder überschreibt; Bildschirme mit diesem Layout ordnen sich sofort neu an. Fehler: **400 `bad_layout`** mit Grund (z. B. `Feld 2 überlappt Feld 1`).
- Befehl `layout.loeschen` `{"name"}` → `{"geloescht", "umgestellt": [Ausgaben]}`; Bildschirme mit diesem Layout wechseln auf `halves`. Standard-Layouts: **409 `standard_layout`**.

Datei `~/.local/state/onehumanity-os/layouts.json` (`0600`, atomar geschrieben): `{"version": 1, "layouts": {"NAME": [[x,y,b,h], …], "FEIN": {"raster": 48, "felder": [[x,y,b,h], …]}}}` – ein Layout im 12er-Raster steht als Liste (wie bisher), eins im feinen Raster als Objekt mit genau den Schlüsseln `raster` und `felder`; gleiches Format im Arbeitsraum. Vor dem Laden vollständig geprüft; eine ungültige Datei wird abgelehnt, beiseitegelegt und gemeldet, der Start geht mit den Standard-Layouts weiter.

**Darstellung:** Kacheln sind schwebende Fenster mit exakter Position, die nur der Daemon setzt. Sways Tiling kann nur Anordnungen abbilden, die durch fortgesetztes Teilen entstehen – ein "Windrad" (vier Rechtecke um ein Mittelfeld) zum Beispiel nicht. Mit exakten Positionen geht jede gültige Rechteck-Anordnung (`test_e5.py` prüft das Windrad). Nutzer ziehen oder vergrößern Fenster nicht frei; sie tauschen Kacheln zwischen Feldern (Alt+Ziehen). **Nachkontrolle:** Nach jedem Umlegen sieht der Daemon etwa 3 s lang alle 0,4 s nach, ob jedes sichtbare Fenster wirklich dort und so groß liegt wie geplant (`Core.nachpruefen`, Compositor `geometrien()`), und legt es sonst neu an – höchstens dreimal je Fenster und Ziel. Anlass (VM-Befund): Eine eben gestartete Kachel legt ihr erstes Bild noch in der alten Größe vor, nachdem der Daemon sie schon umgelegt hat; Sway übernimmt bei schwebenden Fenstern dann die Größe des Clients, die Kachel ragte über ihr Feld hinaus. Im Leerlauf fragt die Nachkontrolle nichts ab.

**Editor:** in der Suche "Neues Layout entwerfen" bzw. "Layout bearbeiten: NAME". Felder im Raster mit der Maus aufziehen, anklicken + Entf löscht (oder ×), Strg+Z nimmt das letzte zurück; Ausgangspunkt per Klick auf ein Standard-Layout. Strg+Enter speichert und wendet an, Escape zurück. Löschen: "löschen NAME" in der Suche. Der Editor arbeitet im Raster des Layouts (ein gezogenes Layout also in 48 × 48); Vorlagen rechnet er um.

### Aufteilung anpassen (Schritt 9): Ränder ziehen, als eigenes Layout speichern
Die Ränder zwischen den Feldern lassen sich mit der Maus verschieben. Start: Knopf "Aufteilung anpassen" in der Leiste (neben den Layouts, nur bei `anpassbar`), Super+R bzw. Strg+Alt+R, "Aufteilung anpassen (Ränder ziehen)" in der Suche oder Befehl `aufteilung.anpassen [ausgabe]`.

- **Entwurf:** Der Daemon legt eine Kopie des Layouts im feinen Raster 48 × 48 an (interner Name `~entwurf`: nie in einer Liste, nie in einer Datei, nicht setzbar). Der Bildschirm zeigt den ersten Desktop (Rest-Desktops sind Einzelansichten ohne Teilung). Zustand, Arbeitsraum-Export und `zuletzt.json` nennen weiter das Layout davor.
- **Teilungen:** Jede innere Linie besteht aus Abschnitten; reicht ein Feld über eine Stelle hinweg, bewegen sich die Abschnitte gemeinsam. Eine Teilung darf auch nur auf einer Seite Felder haben (Rand einer Lücke). Spielraum: der zusammenhängende Bereich, in dem jedes Feld mindestens 1/6 der Fläche behält und nichts überlappt.
- **Griffe:** Die System-Ebene zeichnet die Felder als Umriss und an jeder Teilung eine Linie mit einem Griff. Nur Streifen von 18 px um die Teilungen fangen die Maus, alles andere bleibt bedienbar; über einem Griff wird der Zeiger zum Doppelpfeil. Beim Ziehen rastet der Griff auf ganzen Einheiten ein (alte Lage blass, neue kräftig); beim Loslassen schiebt der Daemon die Teilung, die Kacheln bekommen sofort die neue Größe.
- **Leiste:** "Ränder ziehen", Namensfeld (vorbelegt: das angepasste eigene Layout, sonst das erste freie `Eigene-N`), "Speichern", "Abbrechen". Enter im Namensfeld speichert, Escape bricht ab, ein zweiter Klick auf den Knopf ebenfalls.
- **Speichern** (`aufteilung.speichern [name]`): im gröbsten passenden Raster (12, wenn alle Ränder darauf liegen, sonst 48), mit denselben Prüfungen und Grenzen wie `layout.speichern`; danach gilt das Layout auf dem Bildschirm. Ein eigenes Layout gleichen Namens wird überschrieben.
- **Ende ohne Speichern:** `aufteilung.abbrechen`, ein anderes Layout setzen, das Layout davor löschen, sperren, einen Arbeitsraum laden, Bildschirm ab. Danach gilt wieder das Layout davor.

Antwort von `aufteilung.anpassen` und `aufteilung.verschieben`: `{"ausgabe", "vorher", "stand", "raster": 48, "felder": [[x,y,b,h]…], "vorschlag", "teilungen": [{"nr", "achse", "lage", "von", "bis"}]}`. `nr` zählt ab 1 (so erwartet sie `aufteilung.verschieben teilung lage`); `achse: "x"` ist eine senkrechte Linie bei x = `lage` von y = `von` bis `bis`. `verschieben` nennt zusätzlich `lage` = die tatsächliche, auf den Spielraum begrenzte Lage. `stand` zählt jede Änderung des Entwurfs; eine Meldung der Ebene mit altem Stand wird nicht ausgeführt (`"veraltet": true`). `aufteilung.abbrechen` → `{"abgebrochen": bool, "ausgabe", "layout"}`.
Fehler: **409 `nothing_to_adjust`** (Layout ohne Teilung, z. B. `full`), **409 `not_adjusting`** (verschieben oder speichern, ohne dass angepasst wird), **400 `bad_divider`** (unbekannte Teilung).

### `POST /api/outputs/{name}/shell-focus`
Tastaturfokus auf die Leiste (Dock) dieser Ausgabe.

### Arbeitsräume (M6)
| Methode und Pfad | Eingabe | Antwort |
|---|---|---|
| `GET /api/workspace` | – | aktueller Arbeitsraum als JSON (Format siehe unten) |
| `PUT /api/workspace` | Arbeitsraum-JSON | `{"loaded": true, "tiles": N}` – ersetzt alle Kacheln |
| `GET /api/workspaces` | – | `{"workspaces": ["arbeit", …]}` |
| `POST /api/workspaces/{name}` | – | `{"saved": "arbeit"}` – speichert den aktuellen Zustand |
| `POST /api/workspaces/{name}/load` | – | `{"loaded": true, "tiles": N}` |

Namen: `[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}`. Jede Datei wird vor dem Laden gegen das Schema geprüft (`onehumanity_os/schema.py`); ungültige Dateien lehnt der Daemon mit **400 `bad_workspace`** und der genauen Stelle ab, z. B. `Arbeitsraum ungültig – outputs[0].tiles[1].url: Schema nicht erlaubt: 'file' (nur http, https)`.

Format (Version 1):
```json
{"version": 1,
 "outputs": [{"name": "HEADLESS-1", "layout": "halves",
              "tiles": [{"url": "https://example.org/", "slot": 0}]}]}
```
Nutzt ein Bildschirm ein eigenes Layout, steht dessen Beschreibung unter `"layouts": {"NAME": [[x,y,b,h], …]}` mit im Arbeitsraum (gleiche Regeln). So bleibt er auch dort ladbar, wo das Layout fehlt; beim Laden wird es dann angelegt.
Grenzen: 1–8 Ausgaben, insgesamt höchstens 16 Kacheln, `slot` 0–15 (Position in der Reihenfolge, aus der die Desktops entstehen), Datei höchstens 64 KiB, keine unbekannten oder doppelten Schlüssel. Ältere Dateien aus der Zeit der Reiter (gleiches Feld mehrfach) laden weiter; die Reihenfolge in der Datei bestimmt dann die Desktops.

### Vorlagen-Kachel (E4)

Text mit Platzhaltern, den das System ersetzt, z. B. `Es ist {zeit}. Akku: {akku}.` Feste Liste (nur lesbar): `zeit` (HH:MM:SS), `datum` (TT.MM.JJJJ), `akku` (erster Akku in `/sys/class/power_supply`, sonst "–"), `netz` ("verbunden"/"getrennt": Standardroute über ein Gerät, das `up` ist), `arbeitsraum` (zuletzt geladen/gespeichert), `layout` (aktiver Bildschirm), `kacheln_anzahl`, `stromsparen` ("an"/"aus": wirkt Stromsparen gerade?), `netzteil` ("ja"/"nein"; ohne geltenden Systemakku immer "ja"). Fehlt ein Wert: "–". Unbekannte Platzhalter bleiben Text.

- `GET /api/variablen` (nur Rolle `vorlage`) → `{"teile": [["text", s] | ["var", name] | ["unbekannt", "{x}"]], "werte": {name: text}}`. `zeit`/`datum` bei jeder Anfrage frisch, alles andere höchstens alle 5 s neu ermittelt. Die Seite fragt jede Sekunde und setzt alles mit `textContent`.
- `GET /api/vorlage` (Shell, Suche) → `{"text", "variablen": [{"name", "beschreibung"}], "unbekannt": ["{x}"], "fehler", "max": 2000}`.
- Befehle `vorlage.oeffnen [ausgabe]` (System-Kachel im nächsten freien Feld) und `vorlage.setzen TEXT` (höchstens 2000 Zeichen, Zeilenumbrüche erlaubt, keine anderen Steuerzeichen). Gespeichert in `~/.local/state/onehumanity-os/vorlage.json` (`0600`, nur `{"text": …}`).
- Bearbeiten: in der Suche "vorlage" tippen → "Vorlage bearbeiten": Textfeld, Variablen zum Anklicken, unbekannte Platzhalter rot markiert, Strg+Enter speichert.
- Im Arbeitsraum steht die Kachel als `{"art": "vorlage", "slot": n}` – ohne URL und ohne Token. `GET /api/state` nennt je Kachel `art` (`web`/`vorlage`).
- Die Vorlagen-Kachel ist eine System-Kachel: eigener `cog`-Prozess, eigenes Profil, **nicht** in der cgroup `web` (sie muss den Daemon erreichen). Als Favorit lässt sie sich nicht merken (409 `not_a_web_tile`).

### Dateien-Kachel (F6)
- Wurzel `~/Dateien`, eine Ebene Ordner, fester Ordner `Eingang` (immer zuerst). Papierkorb `~/Dateien/.papierkorb` (versteckt; gleicher Mount, sonst ginge `rename` nicht), endgültig gelöscht nach 30 Tagen (Prüfung beim Start und alle 6 h).
- `GET /api/dateien[?seit=V]` (Rolle `dateien`) → `{"ordner": [...], "dateien": [{"ordner", "name", "anzeige", "typ", "groesse", "geaendert"}], "papierkorb": [{"kennung", "ordner", "name", "anzeige", "typ", "zeit", "endgueltig_am"}], "auswahl": {"ordner", "name"} | null, "version"}`. Mit `seit`: wartet bis zu 25 s auf eine Änderung (Long-Poll). Keine Systempfade, keine versteckten Einträge, keine Symlinks, keine tieferen Ebenen.
- `GET /api/dateien/inhalt?ordner=&name=` → Bild (`png jpg gif webp bmp avif`, nie SVG) als Bytes mit festem Typ (höchstens 16 MB), Text als `{"text", "abgeschnitten"}` (höchstens 256 KB), sonst **415 `no_preview`** (auch PDF: WPE zeigt hier keine PDFs). Pfad wird immer zuerst geprüft.
- Befehle: `dateien.oeffnen [ordner name] [ausgabe]` (holt die Kachel nach vorn oder öffnet sie; mit Datei: Auswahl), `ordner.anlegen NAME`, `datei.umbenennen ORDNER NAME NEU` (Endung bleibt), `datei.verschieben ORDNER NAME ZIEL`, `datei.loeschen ORDNER NAME` (Papierkorb), `datei.wiederherstellen KENNUNG`. Ein vorhandenes Ziel wird nie überschrieben (**409 `exists`**). Ungültige Namen: **400 `bad_name`**.
- Namen: NFC, nicht leer, kein `/` `\`, kein führender Punkt, keine Steuer-/Formatzeichen (z. B. U+202E), keine Leerzeichen am Rand, höchstens 255 Byte. Zugriff nur über `dir_fd` mit `O_NOFOLLOW`.
- Die Suche findet Dateien (Name, höchstens 8 Treffer) und öffnet sie mit `dateien.oeffnen`.

### Einstellungen (F5)
- Der Daemon gibt Systemänderungen an den **Einstellungs-Dienst** weiter (`onehumanity_os/einstellungen_dienst.py`, root, Unix-Socket `/run/onehumanity-os-einstellungen/dienst.sock`, `root:one 0660` im Verzeichnis `0750`, zusätzlich Peer-UID = `one`). Protokoll: eine JSON-Zeile `{"befehl", "args"}` hin, `{"ok", "ergebnis" | "code", "meldung"}` zurück. Nur feste Befehle: `status`, `ton.setzen`, `ton.stumm`, `helligkeit.setzen`, `wlan.netze`, `wlan.verbinden`, `wlan.trennen`, `energie.neustart`, `energie.ausschalten`, `energie.profil`, `zeit.zone`, `zeit.synchronisieren`, `startbild.ende`, `bluetooth.status`, `bluetooth.schalten`, `bluetooth.suchen`, `bluetooth.verbinden`, `bluetooth.trennen`, `bluetooth.entfernen`, `update.stabil`, `update.zurueck`, `update.stand`, `update.installieren`.
- `GET /api/einstellungen` (Rolle `einstellungen`) → `{"dienst": bool, "dienst_meldung", "geraete": {"ton": {"verfuegbar", "lautstaerke", "stumm"}, "helligkeit": {"verfuegbar", "prozent"}, "wlan": {"verfuegbar", "geraet", "verbunden"}, "zeit": {"verfuegbar", "zone", "synchron"}, "bluetooth": {"verfuegbar", "an", "geraete": [{"adresse", "name", "verbunden"}]}, "profil": {"verfuegbar", "profil", "quelle", "wert", "profile"}}, "geraete_status": {…wie im Zustand…}, "suchmaschine", "suchmaschinen": [{"name", "titel"}], "sprache", "sprachen": [{"name", "titel"}]}`. Fehlt ein Gerät: `verfuegbar: false` mit Meldung.
- `GET /api/einstellungen/bereich?seit=N` – Long-Poll (25 s) für den Sprung in einen Bereich: kehrt zurück, sobald `einstellungen.oeffnen` aufgerufen wurde → `{"nr", "bereich"}` (`bereich` null = ohne Bereich). Ohne Änderung kommt nach 25 s dieselbe `nr` zurück. `seit=-1`: sofort.
- `GET /api/einstellungen/wlan` → `{"geraet", "netze": [{"ssid", "sicherheit", "staerke"}]}` (sucht neu).
- Befehle: `einstellungen.oeffnen [ausgabe] [bereich=netz|bluetooth|ton|darstellung|leiste|sperre|energie|sprache|suche|updates|info]` (holt die Kachel nach vorn und springt in den Bereich; die Symbole der Leiste nutzen das), `ton.setzen PROZENT`, `ton.stumm an|aus`, `helligkeit.setzen PROZENT` (mindestens 5 %), `wlan.verbinden SSID [PASSWORT]` (Passwort 8–63 ASCII; geht als Datei `0600` an iwd, nie in eine Kommandozeile oder ins Journal), `wlan.trennen`, `bluetooth.schalten an|aus`, `bluetooth.suchen` (8 s, Ergebnis `{"gefunden": [{"adresse", "name"}]}`, nur noch nicht gekoppelte), `bluetooth.verbinden ADRESSE` (koppelt falls nötig; Bestätigung mit „yes“, PIN-Eingabe geht nicht), `bluetooth.trennen ADRESSE`, `bluetooth.entfernen ADRESSE` (Adresse `AA:BB:CC:DD:EE:FF`; **auf echter Hardware ungetestet**), `zeit.synchronisieren` (NTP an, `systemd-timesyncd` neu starten: fragt sofort), `energie.neustart`, `energie.ausschalten`, `suchmaschine.setzen duckduckgo|startpage|ecosia|brave|google` (gespeichert in `einstellungen.json`, `0600`). Dienst nicht erreichbar: **503 `service_unavailable`**; Gerät fehlt: **409 `not_available`**.
- **Stromsparen (3f, S0):** `bildschirm.automatisch minuten` (0 = nie, 1, 2, 5, 10, 15, 30; Standard 10; andere Werte: **400 `bad_params`**). Nach der halben Zeit ohne Eingabe wird der Bildschirm dunkler: über die Hintergrundbeleuchtung auf 30 % des aktuellen Werts (mindestens 5 %), ohne sie (VM, externer Monitor) legt die System-Ebene eine schwarze Fläche mit 60 % Deckkraft über alles; Eingaben gehen wie sonst an Kacheln und Ebene. Nach der ganzen Zeit schaltet der Daemon die Ausgaben über Sway aus (`output * power off`). Die erste Eingabe weckt: Ausgaben an, alte Helligkeit zurück, Fläche weg. Den Leerlauf misst die System-Ebene (`ext-idle-notify-v1`, zwei weitere Meldungen neben dem automatischen Sperren) und meldet ihn über ihre Pipe (`{"dimmen": true}`, `{"aus": true}`, danach einmal `{"wach": true}`). `energieprofil.setzen sparen|ausgeglichen|leistung` schreibt über den Einstellungs-Dienst (`energie.profil`) feste Wörter: in `/sys/firmware/acpi/platform_profile`, wo vorhanden (`low-power`/`quiet`/`cool`, `balanced`, `performance`); sonst `energy_performance_preference` aller cpufreq-Policies (`power`, `balance_performance`, `performance`); sonst `scaling_governor` (`powersave`, `schedutil`/`ondemand`, `performance`). Nur Werte, die das Gerät in der passenden Auswahl-Datei anbietet; bietet es nichts davon an: **409 `not_available`**, nichts wird gemerkt, und die Einstellungs-Kachel zeigt die Zeile nicht (erst ab zwei angebotenen Profilen). Beides steht in `einstellungen.json` (`energie_profil`, `bildschirm_aus`) und gilt nach dem Start wieder. **Auf echter Hardware ungetestet:** Die VM hat weder Hintergrundbeleuchtung noch ein Energieprofil; geprüft sind dort Fläche, Ausschalten und Wecken (`tests/vm/test_s0.py`), Profile und Hintergrundbeleuchtung nur mit Attrappen in den Unit-Tests.
- **OS-Versionen (Updater U3):** `update.zuruecksetzen` merkt die Rückkehr zur vorherigen OS-Version vor; sie wirkt erst beim nächsten Neustart (Antwort `{"vorherige", "wirkt"}`; ohne vorherige Version: **409 `not_possible`**). `update.verlauf` liefert `{"aktiv", "vorherige", "probe", "abgelehnt", "wartend", "zurueck_vorgemerkt", "verlauf"}` (`wartend`: entpackte Version, die beim nächsten Neustart aktiv wird, sonst `null`; seit U4); `verlauf` sind die letzten 50 Wechsel `{"art": wechsel|zurueck|verworfen|ruecksprung|ruecksprung_unmoeglich, "von", "nach", "version", "starts", "zeit"}` (nur geprüfte Felder, Anzeige nur als Text). Beide Befehle laufen über den Einstellungs-Dienst (`update.zurueck`, `update.stand`; seit U5b ergänzt der Daemon die Antwort von `update.verlauf`, siehe „OS-Update suchen und laden“); er schreibt nur die Marken `zurueck` und `stabil` (seit U4 auch `wartend`) in `/var/lib/onehumanity-os/update/` und liest `zustand.json` und `verlauf.json` des Starters (`/usr/local/lib/onehumanity-os/starter.py`). „Stabil“ meldet der Daemon selbst (`update.stabil` mit `{"version"}`), sobald der Start nach der Regel des sicheren Starts stabil ist (`zuletzt.py`). Er nennt die Version, aus der er läuft (sein Versionsordner beim Start); der Dienst nimmt sie nur an, wenn sie die aktive Version laut Verweis `aktuell` ist (sonst **409 `not_possible`**). So beendet ein Daemon, der noch aus einem anderen Versionsordner läuft, nie die Probe einer neueren Version. Rolle `einstellungen`; die Einstellungs-Kachel zeigt beides im Bereich Updates (U5c, siehe unten).
- **OS-Pakete (Updater U4):** Der Einstellungs-Dienst kennt `update.installieren` mit `{"kanal": "stabil" | "vorschau"}`, dem eingestellten Kanal (`vorschau` nur im Profil dev). Im Daemon ruft ihn `update.pruefen` auf (seit U5, nächster Punkt).
  - **Ablauf:** Paket und Signatur legt der Daemon in seinen Download-Ordner (`/var/lib/onehumanity-os/download/onehumanity-os.zip` und `onehumanity-os.zip.minisig`, `one`, `0755`). Der Dienst kopiert beide in einen Ordner nur für root (`/var/lib/onehumanity-os/update/pruefung`, danach gelöscht) und prüft nur die Kopie. Kopiert wird nur eine normale Datei von `one` mit genau einem Namen, ohne einem Verweis zu folgen, bis 16 MB (Signatur 4 KB).
  - **Prüfungen:** `minisign -V -H` mit einem vertrauten Schlüssel. Der signierte Kommentar muss genau `version=<v> kanal=<stabil|vorschau>` lauten. Danach: Der Kanal passt (eingestellt `stabil` nimmt nur `stabil`, `vorschau` beide), die Version ist neuer als die aktive (Reihenfolge wie SemVer, `ordnung` wie im Starter), steht nicht auf `abgelehnt`, liegt noch nicht vor und ist nicht älter als eine schon wartende Version. Die Versionsnummer im Kommentar muss SemVer ohne führende Nullen sein (`1.02.0` lehnt schon das Lesen des Kommentars ab).
  - **Erst dann** entpackt `ospaket.entpacken` nach `/usr/local/lib/onehumanity-os/eingang/<v>`, und der Dienst schreibt die Marke `wartend`. Nur in `eingang/` darf er schreiben. Nach `versionen/` holt der Starter die Version beim nächsten Gerätestart (umbenennen) und räumt `eingang/` dabei leer. Eine ältere, noch nicht aktive wartende Version räumt der Dienst sofort weg; scheitert die Marke, nimmt er das Entpackte wieder weg.
  - **Antwort:** `{"version", "kanal", "changelog", "dateien", "bytes", "wirkt"}`.
  - **Fehler:** `not_possible` (409: Datei fehlt oder ist nicht lesbar, Kanal, Version nicht neuer, älter als die wartende, abgelehnt, schon vorhanden), `bad_package` (422: Signatur, Kommentar, Verweis oder keine normale Datei, Inhalt des Pakets), `failed` (502: Speichern fehlgeschlagen, etwa Platte voll; kein Fehler des Pakets), `not_available` (409: kein Schlüssel, minisign fehlt), `bad_params` (400). Der Dienst ist root, aber ohne `CAP_DAC_OVERRIDE`: Er liest nur, was die Rechte erlauben. Der Daemon muss Downloads deshalb mit `0644` ablegen. Jede Ablehnung steht mit Grund im Journal des Dienstes.
  - **Paket** `onehumanity-os-<version>.zip`: `VERSION`, `CHANGELOG.json`, `onehumanity_os/` (nur `.py`, `.json`, `.txt`) und `shell/` (nur `.html`, `.css`, `.js`, `.mjs`, `.svg`, `.json`, `.png`, `.webp`, `.woff2`, `.txt`). Sonst nichts: keine Links, keine versteckten Dateien. `VERSION` und Changelog müssen zur signierten Version passen.
  - **Changelog:** `{"version", "punkte": [1–3 Texte, je höchstens 120 Zeichen], "details": höchstens 2000 Zeichen, optional}`, ohne Steuer- und Formatzeichen (in `details` sind Zeilenumbrüche erlaubt). Anzeige nur als Text. Der Versionsordner enthält ihn als `CHANGELOG.json`, auch nach `install.sh`.
  - **Signieren:** `make release` auf dem Mac (`KANAL=stabil|vorschau`, Schlüssel `~/.minisign/onehumanity-os.key`). Es baut das Paket mit `python3 -m onehumanity_os.ospaket bauen . build/release`, prüft es wie das Gerät und signiert mit `minisign -S -t "version=… kanal=…"`. Danach prüft es die Signatur mit `schluessel/onehumanity-os.pub`, dem Schlüssel der Geräte; fehlt er im Repo, bricht es vorher ab. Es lädt nichts hoch.
  - **Schlüssel:** `/usr/local/lib/onehumanity-os/schluessel/onehumanity-os.pub`, fest eingebaut aus `schluessel/` im Repo, sobald es ihn gibt. Dazu `test.pub` nur im Profil dev; den legt nur der VM-Test ab.
- **OS-Update suchen und laden (Updater U5):** `update.pruefen [hintergrund=ja|nein]` (Rolle `einstellungen`) sucht im Repo `DesignStraub/onehumanity-os` eine neuere Version, lädt sie und lässt sie vom Einstellungs-Dienst prüfen (`osupdate.py`). Eine Prüfung zur Zeit, sonst **409 `busy`**.
  - **Releases:** die letzten 10 (`/repos/DesignStraub/onehumanity-os/releases?per_page=10`), eine API-Abfrage ohne Anmeldung, nie aus dem Zwischenspeicher. Ein Release zählt nur, wenn es kein Entwurf ist und das Tag `v<Version>` lautet (SemVer ohne führende Nullen). Die Dateien `onehumanity-os-<v>.zip` (höchstens 16 MB) und `onehumanity-os-<v>.zip.minisig` (höchstens 4 KB) müssen fertig hochgeladen sein, und GitHub muss für beide eine SHA-256 nennen (`digest`). Vorabversionen (`prerelease`) zählen nur im Kanal `vorschau`. Gewählt wird die höchste solche Version, die neuer ist als die aktive, nicht auf der Liste `abgelehnt` steht und die der Dienst nicht schon einmal abgelehnt hat (gleiches Paket mit gleicher Signatur, gemerkt nach **422 `bad_package`**, die letzten 10; eine neu hochgeladene Signatur oder ein neues Paket zählt neu, nach einem Wechsel des Kanals alles). Übergangene Releases stehen mit Grund in `uebergangen` (nur Text, Angaben von GitHub nur als druckbares ASCII).
  - **Laden:** in den Download-Ordner `/var/lib/onehumanity-os/download/`: erst als `.laden-*` mit Rechten `0644`, dann umbenannt in `onehumanity-os.zip` und `onehumanity-os.zip.minisig`. Jede Datei höchstens so groß, wie GitHub sie nennt; die SHA-256 muss zum `digest` passen, sonst **422 `bad_package`**, und nichts geht an den Dienst. Zuerst kommt die Signatur (seit U5b): Nennt ihr signierter Kommentar eine andere Version als das Release oder im Kanal `stabil` den Kanal `vorschau`, lädt der Daemon das Paket nicht und meldet **422 `bad_package`**. Das ist nur ein Vorfilter; die Signatur prüft allein der Einstellungs-Dienst. Danach `update.installieren` mit dem Kanal und einer eigenen Wartezeit von 300 s. Die Dateien kommen danach wieder weg, auch bei einem Fehler. Ging die Antwort des Dienstes verloren, zählt es als Erfolg, wenn er die Version danach als `wartend` nennt.
  - **Antwort:** `{"ergebnis": "aktuell" | "wartet" | "verschoben", "version", "neu", "aktiv", "kanal", "uebergangen"}`, bei `"neu": true` (gerade geladen) dazu `changelog`. `wartet`: Diese Version wird beim nächsten Neustart aktiv. Wartet sie schon, lädt der Daemon nichts. `verschoben` (seit U5b): Im Akkubetrieb unter 30 % (dieselbe Regel wie bei apt, `apt_bedingung.darf_laden`) lädt er nichts und nennt die gefundene Version mit `grund`. Ist der Akku nicht lesbar, lädt er.
  - **Fehler:** wie bei `update.installieren` (Signatur, Kanal, Version …). Dazu **404 `not_found`** (Repo fehlt oder ist nicht öffentlich), **429 `rate_limited`** mit `warten`, **502 `github_*`**, **500 `write_failed`** (Download-Ordner) und **502 `bad_service_reply`**.
  - **Zeitplan (U5b):** Der Daemon prüft von selbst, zuerst 5 Minuten nach seinem Start, dann alle 6 Stunden. Nach `verschoben` schaut er nach 30 Minuten wieder, nach **429 `rate_limited`** nach der Wartezeit von GitHub (mindestens 60 s, höchstens 6 h). Auch dabei läuft nur eine Prüfung zur Zeit. Auf dem Bildschirm erscheint dazu nichts; Fehler stehen im Verlauf und im Journal.
  - **Kanal (U5b):** `update.kanal` mit `{"kanal": "stabil" | "vorschau"}` (Rolle `einstellungen`), Antwort `{"kanal"}`. `vorschau` gibt es nur im Profil dev, sonst **409 `not_possible`**. Steht in der Datei noch `vorschau`, das Profil ist aber nicht dev, gilt `stabil`.
  - **Verlauf (U5b):** `update.verlauf` liefert zusätzlich `kanal`, `kanaele` (außerhalb des Profils dev nur `["stabil"]`), `letzte_pruefung` (Zeit in UTC, `JJJJ-MM-TTThh:mm:ssZ`, oder `null`), `ergebnis` (`{"art": "aktuell" | "wartet" | "verschoben" | "fehler", "version"?, "meldung"?}` oder `null`) und `dienst_fehler` (`null`, sonst der Grund, warum der Einstellungs-Dienst nicht antwortete; dann fehlen seine Felder). `verlauf` mischt die Wechsel des Starters mit den Einträgen des Daemons, nach `zeit` sortiert, höchstens 50: `{"art": "geladen", "version", "changelog"?, "zeit"}`, `{"art": "abgelehnt", "version", "code", "meldung", "zeit"}` (der Dienst hat das Paket abgelehnt) und `{"art": "fehler", "code", "meldung", "mal"?, "zeit"}` (derselbe Fehler mehrmals hintereinander: ein Eintrag, `mal` zählt). Alles nur als Text anzeigen.
  - **Zustand (U5b):** `os-update.json` im Zustandsordner von `one`: Kanal, letzte Prüfung, Ergebnis, Verlauf (50) und abgelehnte Pakete (10). Rechte `0600`, atomar geschrieben, ohne einem Verweis zu folgen; beim Laden geprüft, ungültige Teile fallen weg. Ist die Datei kaputt oder keine normale Datei, beginnt der Daemon leer.
  - **Im Hintergrund (U5c):** `update.pruefen hintergrund=ja` startet die Prüfung und antwortet sofort mit `{"gestartet": true, "kanal"}` (läuft schon eine: **409 `busy`**). Solange sie läuft, liefert `update.verlauf` `"prueft": true`; Ergebnis und Fehler stehen danach in `ergebnis` und im Verlauf. Ohne den Parameter wartet der Befehl wie bisher, bis alles fertig ist. Ein unerwarteter Fehler steht als `{"art": "fehler", "code": "failed", "meldung": "Interner Fehler (…)"}` im Verlauf.
  - **Einstellungen › Updates (U5c):** Bereich `updates` der Einstellungs-Kachel, Stand über `update.verlauf` (beim Öffnen, nach jeder Aktion, alle 10 s und während einer Prüfung alle 1,5 s). Zeigt die Version (mit Kanal, wenn Vorschau), die letzte Prüfung mit Ergebnis und „Jetzt prüfen“ (im Hintergrund). „Neustart nötig“ erscheint nur, wenn eine Version wartet, die Rückkehr vorgemerkt ist oder Debian-Pakete einen Neustart brauchen (seit U6a, siehe unten); „Jetzt neu starten“ fragt einmal nach (`energie.neustart`). Dazu Debian-Pakete (wie unter „Über dieses Gerät“), den Kanal nur bei mehr als einem Eintrag in `kanaele` (Profil dev) und die vorherige Version mit „Zurück“ (fragt nach, `update.zuruecksetzen`). Der Verlauf steht neueste zuerst, alles nur als Text. Die Suche findet den Bereich („Einstellungen: Updates“).
  - **Inbox (U6b):** System-Kachel `inbox` (Seite `/inbox`, eigenes Token, Rolle `inbox`, nicht in der Web-cgroup; im App-Katalog als „Inbox“, also auch in der Suche). Nur Nachrichten des Systems, hinein schreibt nur der Daemon: `os` (eine höhere OS-Version ist aktiv, erkannt beim Start, mit `version`, `punkte` und optional `details` aus `CHANGELOG.json` des eigenen Versionsordners, geprüft wie im Einstellungs-Dienst; ohne gültigen Changelog `punkte: []`), `debian` (Debian-Punkt-Update, `/etc/debian_version` höher als beim letzten Start, mit `von` und `nach`; den Text hat die Kachel fest) und `neustart` („Neustart empfohlen“ aus `neustart.py`, nicht gespeichert: steht da, solange er empfohlen ist, mit `sicherheit`, `pakete`, `system`). Jede Nachricht hat `id`, `art`, `zeit` (Sekunden seit 1970) und `gelesen`. Beim allerersten Start und nach einem Rücksprung auf eine ältere Version gibt es keine Nachricht. Nach einem Rücksprung entfernt der Daemon beim Start außerdem Nachrichten `os` zu höheren Versionen als der aktiven: Sie beschrieben eine Version, die nicht mehr läuft. Befehle: `inbox.oeffnen [ausgabe]` (Kachel öffnen oder nach vorn holen; Leiste und Suche), `inbox.liste` → `{"nachrichten": neueste zuerst, „Neustart empfohlen“ oben, "ungelesen"}`, `inbox.gelesen` (alles gelesen; die Kachel ruft das, sobald sie die Nachrichten zeigt; bei `neustart` gilt das bis zum nächsten Sicherheitsupdate), `inbox.entfernen kennung=…` (unbekannt: **404 `not_found`**; `neustart`: **409 `not_possible`**). Seit U7a gibt es die Art `sprung` (nächster Punkt). Zustand `inbox.json` im Zustandsverzeichnis (`0600`, atomar, ohne Verweisen zu folgen, beim Laden geprüft, kaputt: beginnt leer; höchstens 50 Nachrichten). `GET /api/state` hat dafür `inbox: {"ungelesen"}`; die Leiste zeigt das Element `inbox` (Ort wie jedes Element in `leiste.setzen`, Standard rechts vor den Einstellungen) nur, solange etwas ungelesen ist, mit einem Punkt in der Akzentfarbe. Ändert sich die Zahl von selbst (etwa: Neustart jetzt empfohlen), weckt der Daemon die Leiste spätestens nach 5 Minuten.
  - **Hinweis „Was ist neu?“ (U6b):** einmal je OS-Version eine kleine System-Seite (`/hinweis`, eigenes Token, Rolle `hinweis`, nicht in der Web-cgroup) unten mittig über der Leiste der aktiven Ausgabe (400 × 72 px, durchsichtiger Rand), 8 s lang. Fällig ist er, solange die Nachricht `os` zur aktiven Version ungelesen in der Inbox steht und `inbox.json` unter `hinweis_gezeigt` diese Version noch nicht nennt (`Inbox.hinweis_faellig`). Er wartet auf einen ruhigen Moment (`hinweis.darf_zeigen`, Takt 5 s): frühestens 10 s nach der ersten Anfrage der Leiste, alle Kacheln haben ihr Fenster, nicht gesperrt, keine Einrichtung, Bildschirm an und nicht gedimmt, Suche und Aufteilung-Anpassen zu, und keine Kachel nutzt Ton, Mikrofon oder Kamera (`einfrieren.medien_gruppen`). Sein Fenster bekommt keinen Fokus: Vor dem Start setzt der Daemon in Sway `no_focus [pid=…]`; kann der Compositor das nicht, gibt es keinen Hinweis. Die System-Ebene spart sein Rechteck aus (`loecher` im Bild an die Ebene: dort weder Rahmen noch Plus, und die Eingabe-Region der Plus-Felder endet dort). Ein Klick öffnet die Inbox (`inbox.oeffnen`, das schließt den Hinweis). Er geht auch früher weg: wenn ein anderes Fenster den Fokus bekommt (Sway hebt es über ihn), beim Sperren und bei der Einrichtung. Gezeigt heißt: Sein Fenster ist erschienen; dann setzt der Daemon `hinweis_gezeigt`. Erscheint es nicht in 15 s, endet der Prozess; höchstens 3 Versuche je Lauf des Daemons. Kein neuer Befehl, kein Feld in `GET /api/state`; im Journal: „Hinweis „Was ist neu?“ für X wartet: Grund“, „… gestartet“, „… gezeigt“, „… ausgeblendet“.
  - **Großer Sprung (U7a):** Alle 6 h (erste Prüfung 5 min nach dem Start) und bei jedem `update.pruefen` (dort im Hintergrund, die Antwort bleibt wie bisher) liest der Daemon den Kopf von `https://deb.debian.org/debian/dists/stable/Release` (`sprung.py`): eine Range-Anfrage auf die ersten 8 KB, keine Weiterleitung. Geprüft wird nur der Kopf bis zur ersten eingerückten Zeile: `Origin: Debian`, `Suite: stable`, `Codename` nur `[a-z]{2,24}`, `Version` nur Ziffern und Punkte. Nennt er einen anderen Codename als `VERSION_CODENAME` in `/etc/os-release` und eine höhere Hauptversion als `VERSION_ID` (fehlt eine der beiden Versionen: anderer Codename genügt), kommt einmal je Codename die Nachricht `{"id": "sprung-<codename>", "art": "sprung", "codename", "version" (oder null), "von"}` in die Inbox; `inbox.json` merkt sich `sprung_angeboten`. Entfernt oder gelesen, kommt sie für diesen Codename nicht wieder. `inbox.liste` gibt ihr bei jeder Abfrage neu `bereit`: `{"platz_frei": Bytes frei auf / (f_bavail), "platz_noetig": 5000000000, "platz_ok", "netzteil" (Stromlage wie beim Stromsparen; ohne Akku ja), "bereit"}`; gespeichert wird das nicht. Das Upgrade selbst gibt es nicht; die Kachel sagt das. Fehler (kein Netz, Status außer 200/206, ungültige Datei) stehen nur im Journal („Großer Sprung: Release-Datei von Debian stable nicht lesbar (…)“), neuer Versuch im nächsten Takt. Weitere Journal-Zeilen: „… Debian stable ist X wie dieses Gerät“, „… ist jetzt X (V) – Angebot in der Inbox“, „… X schon angeboten“.
  - **Neustart nötig oder empfohlen (U6a):** `update.verlauf` liefert zusätzlich `neustart`: `{"noetig", "empfohlen", "system", "pakete", "sicherheit", "seit", "dpkg_log"}`, oder `null`, wenn der Stand nicht zu lesen war. `system`: `/run/reboot-required` existiert (legt unattended-upgrades bei Kernel-Updates an). `pakete`: wie viele Debian-Pakete seit dem Start aktualisiert wurden (Zeilen `upgrade` in `/var/log/dpkg.log` und `dpkg.log.1`; neu installierte Pakete brauchen keinen Neustart und zählen nicht). `sicherheit`: wie viele davon in der installierten Version in einer Paketliste von `trixie-security` stehen (`/var/lib/apt/lists/*security*_Packages`). `seit`: Zeit des ersten Updates nach dem Start unter diesen Sicherheitsupdates (Sekunden seit 1970) oder `null`. `noetig`: `system` oder mindestens ein Paket. `empfohlen`: ein Sicherheitsupdate wartet seit mindestens 7 Tagen. `dpkg_log`: ob `dpkg.log` lesbar war. Der Daemon liest nur Dateien (ohne root, ohne Prozesse) und nur neu, wenn sich Größe oder Zeit ändern. Die Einstellungs-Kachel nennt die Gründe in der Zeile „Neustart nötig“; ist er empfohlen, heißt die Zeile „Neustart empfohlen“ (mit Punkt in Warnfarbe) und nennt die Tage. Die OS-Version, die auf den Neustart wartet, steht wie bisher in `wartend`.
- **Stromsparen (3f, S1):** `stromsparen.setzen aus|an|automatisch` (Standard `automatisch`, gespeichert als `stromsparen` in `einstellungen.json`; andere Werte: **400 `bad_params`**). Rollen `einstellungen` und `suche` (die zentrale Suche bietet „Stromsparen: An/Aus/Automatisch“ an). Antwort und Zustand (`GET /api/state` und `GET /api/einstellungen`, Feld `stromsparen`): `{"modus", "wirksam", "stark", "grund", "laptop", "netzteil"}`. `wirksam`: `an`, oder `automatisch` auf einem Laptop. `stark`: wirksam und Akkubetrieb (die stärkeren Maßnahmen). `grund`: `aus`, `kein_akku`, `kein_laptop`, `akkubetrieb` oder `netzteil`; daraus macht die Einstellungs-Kachel die Zeile „Aktiv – Automatisch: Akkubetrieb“, „Aus – Automatisch: kein Systemakku“ usw. `GET /api/einstellungen` liefert dazu `stromsparen_modi`. Die Erkennung (`geraete.stromlage`, im 3-s-Takt des Gerätestatus, Feld `geraete.strom` im Zustand): **Systemakku** = `power_supply` vom Typ `Battery`, nicht `scope=Device`, `present` nicht 0, mit Ladestand. **Laptop** = Systemakku und ein mobiles Gehäuse (`/sys/class/dmi/id/chassis_type` 8 Portable, 9 Laptop, 10 Notebook, 11 Hand Held, 14 Sub Notebook, 30 Tablet, 31 Convertible, 32 Detachable) oder keins (Datei fehlt, 1 Other, 2 Unknown: der Akku entscheidet allein); ein anderer, fester Typ (z. B. 3 Desktop, 35 Mini PC) macht einen gemeldeten Akku zur Fehlmeldung der Firmware. **Netzteil** = ein `power_supply` vom Typ `Mains`, `USB` (auch `USB_*`) oder `Wireless`, nicht `scope=Device`, mit `online=1`, oder ein Akku lädt; gibt es keinen solchen Eintrag, heißt nur `Discharging` Akkubetrieb; ohne geltenden Akku: Netzteil = ja. Dieselbe Netzteil-Regel gilt für `geraete.akku.netzteil` der Leiste. Was Stromsparen tut, steht im nächsten Punkt. Akku, Netzteil-Wechsel und Gehäusetypen sind nur mit Attrappen geprüft (`tests/unit/test_geraete.py`), **auf einem echten Laptop ungetestet**; die VM (kein Akku, Gehäuse 1) prüft „Automatisch = aus, kein Systemakku“ (`tests/vm/test_s1.py`).
- **Stromsparen – was es tut (3f, S3–S5):** Solange `wirksam`:
  - **Einfrieren (S3, `einfrieren.py`):** Eine Web- oder App-Kachel, die seit 30 s nicht sichtbar ist (anderer Desktop, gesperrt, unter der Einrichtung, Bildschirm aus), bekommt `cgroup.freeze = 1`. Der Daemon taut sie vor dem Zeigen auf, beim Einschalten des Bildschirms, vor dem Beenden und sobald Stromsparen nicht mehr wirkt. Die Seite lädt nicht neu und zeigt keine Meldung; `GET /api/state` nennt das nicht, das Journal schon („tile-… eingefroren (seit N s nicht sichtbar)“).
  - **Drosseln (S4):** Jede Web- oder App-Kachel ohne Fokus bekommt `cpu.max = 25000 100000`: alle ihre Prozesse zusammen höchstens ein Viertel eines Kerns. Die Kachel mit Fokus (`focused_tile`) nie; ein Fokuswechsel hebt ihre Grenze sofort auf.
  - **Ausnahmen (immer):** Kacheln, die Ton abspielen oder Mikrofon oder Kamera offen haben (`/proc/asound/…/status` und offene Geräte der Kachel-Prozesse, alle 5 s und direkt vorher geprüft), werden nie eingefroren oder gedrosselt. Leiste, Suche, Einstellungen, Dialoge und alle System-Kacheln liegen in der cgroup `kern` und sind nie betroffen. Ohne cpu-Regler im Kernel wird nie gedrosselt.
  - **Stärkere Maßnahmen (S5, `stark`: dazu im Akkubetrieb):** „Bildschirm aus“ nach höchstens 2 min (gedimmt nach 1 min), auch statt „nie“; eine kürzere eigene Einstellung bleibt, und `bildschirm_aus` in `GET /api/einstellungen` bleibt die eigene Einstellung. Energieprofil `sparen` und Helligkeit −20 Prozentpunkte (mindestens 5 %), nur wenn das Gerät sie anbietet; beides wird nicht in `einstellungen.json` gespeichert. Am Netzteil oder sobald Stromsparen nicht mehr wirkt, kommen das gespeicherte Profil (sonst das von vorher) und die Helligkeit von vorher zurück, außer der Nutzer hat inzwischen selbst etwas eingestellt. Umgeschaltet wird im 3-s-Takt des Gerätestatus und sofort nach `stromsparen.setzen`; das Journal nennt „Stärkere Maßnahmen (Stromsparen im Akkubetrieb): an“ bzw. „aus“. Was umgestellt ist, merkt sich der Daemon in `stromsparen-stark.json` (Zustandsordner, `0600`): Ein Neustart des Daemons oder des Geräts am Akku senkt die Helligkeit nicht noch einmal, und am Netzteil kommt der alte Wert auch nach einem Neustart zurück. **Auf echter Hardware ungetestet:** Profil, Helligkeit und Akku (die VM hat nichts davon; Unit-Tests mit einem falschen Dienst). In der VM geprüft mit dem Testschalter (`tests/vm/test_s5.py`): gedimmt nach 61 s, aus nach 121 s, am Netzteil wieder die eigenen 10 min.
  - **Testschalter** (nur Profil `dev`): `ONEHUMANITY_TESTSCHALTER_STROM=/absoluter/ordner` lässt den Daemon Akku und Netzteil aus diesem Ordner lesen (aufgebaut wie `/sys/class/power_supply`) und den Gehäusetyp aus `chassis_type` darin. In anderen Profilen oder mit einem relativen oder nicht normalisierten Pfad wird er mit Warnung ignoriert.
- Ohne root (im Daemon, gespeichert in `einstellungen.json`): `darstellung.setzen [hintergrund=#rrggbb] [akzent=#rrggbb] [abstand=0|4|8|12|16|24]` (Hintergrund zwischen den Kacheln, Akzent für Fokusrahmen und aktive Elemente, Abstand), `tastatur.setzen BELEGUNG` (Sway `input type:keyboard xkb_layout`), `leiste.setzen …` / `leiste.zuruecksetzen` (siehe Leiste). Über den Dienst: `zeitzone.setzen ZONE` (Namen aus tzdata `zone1970.tab` plus `UTC`, `GET /api/einstellungen/zeitzonen` liefert die Liste; der Dienst ruft `timedatectl set-timezone`).
- **Browser-Cache (Schritt 6):** `cache.schalten an|aus` (gespeichert als `browser_cache` in `einstellungen.json`; aus = der Cache auf der Platte wird gelöscht, neue Kacheln cachen nur im Profil), `cache.leeren` → `{"geloescht", "beim_schliessen"}` (Ordner offener Kacheln verschwinden beim Schließen). Ohne `ONEHUMANITY_CACHE_DIR` (Entwicklung auf dem Host): **409 `not_available`**. `GET /api/einstellungen` enthält `cache`: `{"verfuegbar", "an", "grenze", "bytes", "websites", "in_benutzung"}` (`bytes`/`websites` null, solange noch nicht gezählt). Was gespeichert wird, steht in `docs/security.md`.
- `GET /api/einstellungen` enthält außerdem `energie_profil`/`energie_profile` (gemerktes Profil, Auswahl), `bildschirm_aus`/`bildschirm_aus_minuten`, `darstellung` (aktuelle Werte und Auswahl), `tastatur`/`tastaturen`, `system` (nur lesend: Debian-Version, Kernel, Gerät, Speicher, freier Platz, Laufzeit, Updates) und `leiste` (Einstellung plus Katalog: Elemente, Orte, Formen, Farben).
- Die Seite (`/einstellungen`, dunkel, gemeinsame Grundlage `/basis.css`): Seitenleiste mit Filter und den Bereichen Netzwerk, Bluetooth, Ton, Darstellung, Leiste, Sperrbildschirm, Energie, Sprache & Region, Browser & Suche (Suchmaschine, Zwischenspeicher), Über dieses Gerät; rechts genau ein Bereich. Breite Kachel: Namen und Kurzstatus; ab 760 px nur Symbole; ab 520 px Bereiche oben als Reihe, Bedienelemente rutschen unter ihre Beschriftung. Deutsch/Englisch live (`shell/texte.js`). Die Suche bietet jeden Bereich direkt an („Einstellungen: Ton“ …).

### Sperrbildschirm (S5)
Eine eigene System-Webview (`/sperre`, eigenes Token, Rolle `sperre`). Sie läuft ab dem Start versteckt (Scratchpad) und liegt beim Sperren über der ganzen Ausgabe mit dem Fokus. Es gibt keine Nutzernamen: Das Passwort gehört zum Gerät.
- **Sperren:** `sperre.sperren` – Super+L / Strg+Alt+L, „Sperren“ im Ein/Aus-Menü der Leiste, Suche („sperren“), Einstellungen („Jetzt sperren“). Außerdem automatisch nach `auto` Minuten ohne Eingabe und beim Start, wenn ein Passwort gesetzt ist.
- **Gesperrt:** Kacheln, Leisten und Suche liegen im Scratchpad, sichtbar ist nur die Sperr-Seite. Will Sway den Fokus woanders hin geben, holt der Daemon ihn zurück; später erscheinende Fenster bleiben versteckt; Alt+Ziehen ist aus. Alles außer `GET` bekommt **423 `locked`** (siehe Regeln oben). `GET /api/state` meldet `gesperrt`.
- **Entsperren:** `sperre.entsperren [passwort]` – ohne gesetztes Passwort ohne. Falsch: **403 `wrong_password`**. Nach 5 Fehlversuchen wartet jeder weitere Versuch 30 s, dann jeweils doppelt so lange, höchstens 300 s (**429 `too_many_attempts`**). Falsche alte Passwörter in den Einstellungen zählen mit. Nicht gesperrt prüft der Befehl nichts (`{"gesperrt": false}`): so kann niemand nebenbei Passwörter durchprobieren.
- **Passwort:** `passwort.setzen neu [alt]`, `passwort.entfernen [alt]`; ist ein Passwort gesetzt, muss `alt` stimmen. 4–128 Zeichen (Unicode, NFC), sonst **400 `bad_password`**. Gespeichert wird nur PBKDF2-SHA256 (200 000 Runden, 16 Byte Salz) in `~/.local/state/onehumanity-os/sperre.json` (`0600`, atomar). Passwort vergessen: `admin` löscht `sperre.json` und startet die Sitzung neu.
- **Automatisch:** `sperre.automatisch minuten` (0 = nie, 1, 5, 10, 15, 30). Die System-Ebene meldet den Leerlauf über das Sway-Protokoll `ext-idle-notify-v1` (kein Zusatzpaket). Bietet Sway es nicht an, steht eine Warnung im Journal.
- **Hintergrund:** `sperre.hintergrund name` (`schwarz` = Standard, `nacht`, `graphit`, `daemmerung`, `wald`, `meer`; CSS-Verläufe aus `basis.css`) oder `sperre.bild ordner name`: ein Bild aus Dateien. Erkannt wird es an der Signatur (PNG, JPEG, GIF, WebP; nie SVG), höchstens 16 MB, sonst **415 `not_an_image`** bzw. **413 `too_large`**. Der Daemon kopiert es nach `~/.local/state/onehumanity-os/sperre-bild` (`0600`); ein mitgelieferter Hintergrund löscht die Kopie wieder.
- `GET /api/sperre[?seit=N]` (Rolle `sperre`) → `{"seq", "gesperrt", "passwort", "warten", "hintergrund", "bild_nr", "sprache", "uhr"}`. Mit `seit`: Long-Poll (25 s) bis zum nächsten Sperren oder Entsperren; `seit=-1`: sofort. `bild_nr` ändert sich mit jedem neuen Hintergrund.
- `GET /api/sperre/bild` (Rollen `sperre`, `einstellungen`) → das eigene Bild mit festem Typ, ohne eigenes Bild **404**. Die Seiten zeigen es über eine `blob:`-Adresse.
- `GET /api/einstellungen/bilder` (Rolle `einstellungen`) → `{"bilder": [{"ordner", "name", "groesse"}]}`: Bilder aus Dateien für die Auswahl (nach Endung; die Signatur prüft erst `sperre.bild`). `GET /api/einstellungen` enthält `sperre`: `{"passwort", "auto", "auto_werte", "hintergrund", "hintergruende", "bild", "bild_nr", "warten", "fehler"}`.
- Die Seite: Uhr und Datum (Sprache und Zeitzone wie die Leiste) und ein rundes Passwortfeld. Ohne Passwort steht dort ein Knopf „Entsperren“, und jede Taste entsperrt (erst 0,8 s nach dem Sperren, damit Super+L selbst nicht zählt). Falsches Passwort: Das Feld wackelt, darunter ein Hinweis; eine Wartezeit läuft als Countdown. Escape leert das Feld. Deutsch/Englisch.
- Stürzt die Sperr-Seite ab, startet der Daemon sie neu; gesperrt bleibt gesperrt (nach mehr als 3 Abstürzen in 60 s alle 10 s ein neuer Versuch).

### Einrichtung beim ersten Start (Schritt 10)
Eine eigene System-Webview (`/einrichtung`, eigenes Token, Rolle `einrichtung`, nicht in der Web-cgroup). Fehlt der Merker, beginnt die Sitzung mit ihr: Sie liegt wie die Sperr-Seite über der ganzen Ausgabe und hat den Fokus; Kacheln, Leisten und Suche liegen im Scratchpad. Das Startbild endet erst mit ihrer ersten Anfrage an `GET /api/einrichtung` – der Desktop blitzt vorher nicht auf.
- **Schritte** (welche, sagt der Daemon in `schritte`): `sprache` (Deutsch oder English; darunter Tastatur und Zeitzone, schon passend vorbelegt – die Zone kommt aus der Tastatur, z. B. `de` → `Europe/Berlin`; „Ändern“ klappt die Auswahl bzw. eine Suche auf, nötig ist das nicht), `wlan` (nur ohne Kabelverbindung und mit WLAN-Hardware; überspringbar), `passwort` (freiwillig, für den Sperrbildschirm; nur, solange keins gesetzt ist – wird es hier gesetzt, fällt der Schritt weg), `fertig` (die eine Taste: Super+Leertaste). Die Uhrzeit hat keinen Schritt: Die Seite ruft `zeit.synchronisieren` beim ersten Start (`fertig` false) und nach jeder WLAN-Verbindung einmal auf, ohne Meldung. Die Darstellung bleibt schwarz/weiß (Standard); ändern lässt sie sich in den Einstellungen.
- `GET /api/einrichtung` (Rolle `einrichtung`) → `{"aktiv", "fertig", "schritte", "sprache", "sprachen", "tastatur", "tastaturen", "tastatur_zur_sprache", "netz": {…wie `geraete.netz`…, "lan", "wlan_moeglich"}, "zeit": {"zone", "vorschlag", "abgleich", "jetzt"}, "passwort", "passwort_laenge"}`. `zeit.abgleich` = Zeitpunkt (Unix-Sekunden) des letzten erfolgreichen NTP-Abgleichs (Änderungszeit von `/run/systemd/timesync/synchronized`) oder null. `zeit.vorschlag`: eine schon gesetzte Zone außer UTC bleibt, sonst die Zone zur Tastatur. `passwort`: ob schon eins gesetzt ist.
- **Befehle:** die der Einstellungen (`sprache.setzen`, `tastatur.setzen`, `wlan.verbinden`, `zeit.synchronisieren`, `zeitzone.setzen`, `passwort.setzen`) und zwei eigene: `einrichtung.abschliessen` (schreibt den Merker, zeigt den Desktop, beendet die Seite; geht das Schreiben nicht: **500 `write_failed`**, die Einrichtung bleibt offen), `einrichtung.starten` (Rolle `einstellungen`: Knopf „Erneut starten“ unter Sprache & Region; verdeckt wird erst, wenn das Fenster der Seite da ist; der Merker bleibt, ein Neustart zeigt also den Desktop).
- **Merker:** `~/.local/state/onehumanity-os/einrichtung.json` = `{"version": 1, "fertig": true}` (`0600`, atomar, kein Symlink, höchstens 4 KiB). Fehlt er oder ist er ungültig (Meldung im Journal), kommt die Einrichtung. Im Profil dev legt `install.sh` ihn an (die Tests erwarten den Desktop); im Profil user fehlt er, der erste Start zeigt die Einrichtung.
- **Sperren geht vor:** Super+L sperrt auch während der Einrichtung; nach dem Entsperren geht sie weiter. Automatisch gesperrt wird während der Einrichtung nicht. Ein in der Einrichtung gesetztes Passwort gilt sofort: Die nächste Sitzung startet gesperrt.
- Stürzt die Seite ab, startet der Daemon sie neu. Nach mehr als 3 Abstürzen in 60 s zeigt er den Desktop ohne Einrichtung (sie schützt nichts, ein schwarzer Bildschirm hilft niemandem) und lässt den Merker ungesetzt – beim nächsten Start kommt sie wieder.
- `GET /api/state` meldet `einrichtung` (true, solange sie läuft).
- Die Seite: eine runde Karte auf Schwarz, Punkte für den Fortschritt, Zurück und Weiter. Ganz mit der Tastatur bedienbar (Enter = Weiter, Pfeiltasten in Auswahlgruppen, Tab wie überall). Deutsch/Englisch sofort beim Wählen. Nichts verlässt das Gerät außer der WLAN-Anmeldung und dem NTP-Abgleich: Die Zeitzone kommt nicht aus einer Standort-Abfrage.

### Zentrale Suche (F4)
Die Suche ist eine eigene System-Webview (`/suche`, eigenes Token, Rolle `suche`). Sie liegt versteckt bereit und erscheint auf `suche.oeffnen`/`suche.umschalten` als Ebene über der aktiven Kachel. Escape, Klick neben die Karte oder Fokus auf ein anderes Fenster schließt sie.
Was bei offener Suche geöffnet wird (Adresse, App, System-Kachel, Favorit ohne eigenes Feld), bekommt das Feld der aktiven Kachel: Die neue Kachel liegt dort, wo die Suche lag, und hat den Fokus; die bisherige rückt ans Ende (freies Feld oder weiterer Desktop, nichts wird geschlossen). Ohne aktive Kachel: nächstes freies Feld. Ein Favorit mit eigenem Feld behält sein Feld.

- `GET /api/suche?q=TEXT` (höchstens 256 Zeichen) → `{"anfrage", "vorschlaege": [{"art", "titel", "detail", "befehl", "args"}]}`. Arten: `adresse` (geprüfte http(s)-URL), `kachel` (offene Kachel), `favorit`, `raum`, `system` (Layouts, merken, schließen, `speichern NAME`, `entfernen …`), `hinweis` (ohne Befehl), `web` ("Im Web suchen", DuckDuckGo). Die Such-Seite führt nur `befehl` mit `args` aus; der Daemon prüft wie bei jedem Befehl.
- `GET /api/suche/zustand?seit=N` – Long-Poll (25 s): kehrt zurück, sobald die Suche geöffnet oder geschlossen wurde → `{"seq", "offen"}`. Ohne `seit`: sofort.
- `GET /api/state` enthält `suche_offen`.

**Plus in freien Feldern:** Jedes freie Feld des sichtbaren Desktops – ohne Kachel jedes Feld des Layouts – zeigt die System-Ebene mit feinem Rand und einem Plus; darüber hebt sich das Feld wie eine Kachel (eigener Hand-Zeiger). Ein Klick öffnet die Suche über diesem Feld (ist es kleiner als 560 × 420 px, über der Fläche des Bildschirms), und was sie öffnet, kommt genau in dieses Feld – auch auf einem anderen Bildschirm als dem aktiven. Ist das Feld inzwischen belegt, gilt das nächste freie. Freie Felder gibt es nur, solange alle Kacheln auf einen Desktop passen. Kein Plus unter der offenen Suche (die Ebene liegt über allen Fenstern), beim Anpassen der Aufteilung, gesperrt und während der Einrichtung. Das ist kein Endpunkt und keine Rolle der System-API: Die Ebene meldet den Klick über ihre Pipe (`{"plus": {"ausgabe", "x", "y"}}`), und der Daemon öffnet die Suche nur, wenn dort nach seinem Zustand noch ein freies Feld liegt. Liegt der Hinweis „Was ist neu?“ über einem freien Feld, zeichnet die Ebene dort nichts und nimmt dort keine Klicks an (`loecher`).

### Desktops (G)
Weitere Desktops entstehen von selbst, wenn mehr Kacheln offen sind, als das Layout Felder hat (Regel oben bei `GET /api/state`). Es gibt keine leeren Desktops und nichts zu verwalten: Schließt man Kacheln, rücken die folgenden nach.
- Befehle: `seite.weiter [ausgabe]`, `seite.zurueck [ausgabe]` (ringsum), `seite.zeigen nummer [ausgabe]` (1 = erster; gibt es den Desktop nicht: **400 `bad_page`**). Die erste Kachel des gezeigten Desktops bekommt den Fokus. `kachel.wechseln` ist der ältere Name für `seite.weiter`.
- Tasten: Super+Tab / Super+Shift+Tab (auch Strg+Alt+Tab / Strg+Alt+Shift+Tab). Die Leiste zeigt ab zwei Desktops je Desktop einen Knopf mit dem Layout-Symbol (belegte Felder voll, freie als Umriss) und der Nummer.
- Layoutwechsel: Die Desktops werden neu gebildet; sichtbar bleibt der Desktop der aktiven Kachel.
- Ausgabe getrennt: Ihre Kacheln kommen hinten an die Reihenfolge der verbleibenden Ausgabe (eigene Reihenfolge bleibt) und bilden dort weitere Desktops.
- Welche Kachel aktiv ist, entscheidet der Daemon; Sway meldet nur Fokuswechsel. Zwei Arten dieser Meldungen kommen nicht vom Nutzer und ändern die Wahl nicht:
  - Fokus auf einer Kachel eines verdeckten Desktops (anklicken kann man sie nicht): Sway fokussiert so selbst, z. B. nach dem Trennen einer Ausgabe oder wenn ein fokussiertes Fenster in den Scratchpad geht. Der Tastaturfokus geht zurück an die aktive Kachel.
  - Fokus auf einer anderen Kachel, solange die eben geöffnete noch auf ihr Fenster wartet (höchstens 10 s, `core.FOKUS_WARTET_S`): Die neue Kachel bleibt aktiv und bekommt den Fokus, sobald ihr Fenster erscheint.

### Leiste (G)
Die Leiste unten ist selbst eine Webview (Rolle `shell`). Ihre Einstellung steht in `einstellungen.json` unter `"leiste"` und kommt mit `GET /api/state` (Feld `leiste`, wirksame Werte) zur Leiste.
- `leiste.setzen [farbe=#rrggbb] [form=schwebend|breit] [elemente=NAME:ORT,…] [datum=an|aus] [sekunden=an|aus] [animationen=an|aus]` – setzt nur die genannten Teile. Elemente: `suche` (Suche und Adresse), `desktops`, `layouts`, `favoriten`, `uhr`, `einstellungen`, `energie` (Ein/Aus); Orte: `links`, `mitte`, `rechts`, `aus`. Die Reihenfolge in `elemente` ist die Reihenfolge innerhalb eines Ortes; nicht genannte Elemente behalten ihren Standardort. Ungültiges: **400**.
- `leiste.zuruecksetzen` – Standard: weiß, schwebend, Suche/Desktops/Aufteilungen links, Favoriten Mitte, Uhr/Einstellungen/Ein/Aus rechts, Datum an, Sekunden aus, Animationen an.
- Nur die Leiste und die Einstellungs-Kachel dürfen das (die Suche nicht).
- Uhr: Die Leiste formatiert die Zeit mit `Intl.DateTimeFormat` in der Zone aus `uhr.zeitzone` (Ziel des Symlinks `/etc/localtime`). WebKit liest die Zone nur beim Start; so stimmt die Uhr auch direkt nach `zeitzone.setzen`.
- Ein/Aus öffnet "Sperren", "Neu starten" und "Ausschalten". Das Menü verdeckt nichts von der Leiste: in der Form "schwebend" als eigene kleine Pille neben dem Dock, auf der Seite des Knopfs (reicht der Platz dort nicht, gleitet das Dock so weit wie nötig zur Seite); in der Form "breit" in der freien Fläche neben der Gruppe des Knopfs, zur Bildmitte hin. Nur wenn auch das nicht passt (sehr schmaler Bildschirm), legt es sich wie früher neben dem Knopf über die Leiste. Klicks in den ersten 450 ms nach dem Öffnen zählen nicht; das Menü schließt nach 8 s, mit Escape oder einem Klick daneben. Rechtsklick auf die Leiste öffnet die Einstellungen.
- Animationen: eigene kleine Hilfe `bewegung.js` (Web Animations API, kein Framework): Elemente gleiten an ihren neuen Platz (FLIP), neue blenden ein, entfernte blenden aus. Aus, wenn `animationen=aus` oder das System weniger Bewegung wünscht.

### Apps (G)
Ein fester Katalog (`onehumanity_os/apps.py`), nichts wird installiert. Die Suche zeigt ihn als Raster (leere Suche) und findet Apps über Stichwörter (z. B. "word", "excel").
- `app.oeffnen name [ausgabe]` – Web-Apps (Dokument, Tabelle, Präsentation, Aufgaben: CryptPad; Whiteboard: Excalidraw; Diagramm: diagrams.net; Karten; Wikipedia) sind normale Web-Kacheln (eigener Prozess, Profil im RAM, Netzsperre). Hat die App einen Hinweis (CryptPad, Excalidraw, diagrams.net: was nach dem Schließen bleibt), setzt der Daemon `state.meldung`. Eigene Apps (Notizen, Rechner, Dateien, Einstellungen) sind System-Kacheln; eine offene wird nach vorn geholt statt doppelt geöffnet. Unbekannt: **400 `bad_params`** (Befehl) bzw. **404 `unknown_app`**. Katalog, Datenablage und Grenzen: `docs/apps.md`.
- **Notizen** (Rolle `notizen`): jede Notiz ist eine Datei `.txt` oder `.md` in `~/Dateien/Notizen` (damit auch in der Dateien-Kachel und der Suche). `GET /api/notizen[?seit=V]` → `{"ordner", "notizen": [{"name", "titel", "geaendert", "groesse"}], "version"}` (mit `seit`: Long-Poll bis 25 s); `GET /api/notizen/inhalt?name=` → `{"name", "titel", "text"}`. Befehle `notiz.speichern text [name]` (ohne Namen: neue Datei `Notiz JJJJ-MM-TT HH.MM.txt`; atomar über eine Zwischendatei, `0600`), `notiz.umbenennen name neu`, `notiz.loeschen name` (Papierkorb). Höchstens 200 KB je Notiz (**413 `too_large`**). Der Text ist ein Freitext-Parameter: leer, Zeilenumbrüche, Tabs und Emoji-Folgen (U+200D) erlaubt, andere Steuerzeichen nicht.
- **Rechner** (Rolle `rechner`): rechnet nur in der Seite (eigener kleiner Parser, kein `eval`); er darf an der API nichts.

### App-Store (A1–A6)
Installierbar sind statische Web-Apps aus GitHub-Releases. Paket, Manifest, Grenzen und Updates für App-Autoren: `docs/app-paket.md`; Schutz: `docs/security.md`. Nur der Daemon spricht mit GitHub (`github.py`: Standardbibliothek, nur HTTPS, Netz nur zu den GitHub-Hosts, Antworten 10 Minuten zwischengespeichert). Die Store-Kachel (Rolle `store`) spricht nur mit dem Daemon.
- **Installierte Apps:** `GET /api/apps` (Rollen `shell`, `store`; `onectl apps`) → `{"apps": [{"name", "titel", "repo", "version", "tag", "vorher", "domains"}], "fehler"}`. `name` ist die App-Kennung `<besitzer>-<repo>` in Kleinbuchstaben, `vorher` die vorherige Version oder `null`; `fehler` ist ein Text, wenn `apps.json` ungültig war (beiseitegelegt). `GET /api/apps/{kennung}/symbol` (auch Rolle `suche`) → das Symbol aus dem Paket mit passendem `Content-Type`; die Seiten zeigen es als `blob:`.
- **Öffnen:** `app.oeffnen name` öffnet auch installierte Apps: eine eigene Kachel mit `oneapp://<kennung>/<start>`, höchstens eine je App (eine offene kommt nach vorn). `oneapp:` gibt es nur dafür; `kachel.oeffnen` und `POST /api/tiles` nehmen weiter nur `http:`/`https:`. Installierte Apps stehen in der Suche und im App-Raster.
- `store.oeffnen [text] [repo] [ausgabe]` – öffnet die Store-Kachel oder holt sie nach vorn; mit `text` sucht sie, mit `repo` (`besitzer/repo` oder GitHub-Adresse) zeigt sie dieses Repo (beides zugleich: **400 `bad_params`**). Auch die Such-Seite darf das („Im App-Store suchen“).
- `store.suchen [text]` → `{"suche", "treffer", "gesamt", "geprueft"[, "limit_warten"]}`: höchstens 20 Repos mit dem Topic `onehumanity-app`. Ein Treffer: `{"repo", "besitzer", "name", "kennung", "beschreibung", "sterne", "aktualisiert", "lizenz", "bekannt", "archiviert", "release", "manifest", "installierbar", "grund", "installiert", "update"}` mit `release` = `{"tag", "titel", "veroeffentlicht", "paket": {"sha256", "groesse"}}`, `grund` = warum nicht installierbar (Text), `installiert` = `{"version", "tag"}` der installierten App aus diesem Repo oder `null`, `update` = das gezeigte Release ist installierbar und neuer. Release und Manifest prüft die Suche nur für die ersten 5 Treffer (GitHub-Limit); die übrigen haben `installierbar: null`, bis `store.details` sie prüft.
- `store.details repo` → ein Treffer wie oben, auch für Repos ohne Topic (`bekannt: false`: „unbekannte Quelle“). Unbekanntes oder privates Repo: **404 `not_found`**.
- **Angebot:** Was `store.suchen`, `store.details` oder die Update-Prüfung als installierbar zeigt, merkt sich der Daemon eine Stunde: Repo, Tag, SHA-256 des Pakets (GitHubs `digest`) und das Manifest aus dem Repo.
- `app.installieren repo release sha256` – installiert genau ein gezeigtes Angebot (nicht gezeigt oder über eine Stunde her: **409 `not_shown`**; andere Prüfsumme: **409 `changed`**). Der Daemon lädt das Paket (höchstens 50 MB, höchstens fünf Weiterleitungen und nur zu GitHub-Hosts), prüft die SHA-256 vor dem Öffnen, dann Inhalt und Manifest (muss dem gezeigten gleichen); sonst **422 `bad_package`**, und nichts bleibt zurück. → `{"name", "titel", "version", "vorher", "dateien", "bytes", "neu_gestartet"}`. Liegt genau dieses Paket als vorherige Version da, wird nur getauscht (`"getauscht": true`, kein Download). Weitere Fehler (409): `already_installed`, `busy` (es läuft schon eine Installation), `app_busy` (an der App wird gerade gearbeitet), `app_conflict` (die Kennung gehört schon zu einem anderen Repo), `version_exists` (dieselbe Version mit anderem Inhalt), `too_many_apps` (höchstens 100).
- `app.aktualisieren name` – installiert das zuletzt gezeigte neuere Release dieser App wie `app.installieren`; nicht neuer: **409 `up_to_date`**, nichts gezeigt: **409 `not_shown`**. Die Store-Kachel nimmt stattdessen `app.installieren` mit Tag und Prüfsumme des gezeigten Updates.
- `store.updates [pruefen=ja|nein]` → `{"updates": [{"name", "repo", "titel", "installiert": {"version", "tag"}, "release", "manifest", "installierbar", "grund"}], "geprueft", "nr"[, "limit_warten" | "fehler"]}`: nur Releases, die neuer sind als die installierte Version (Vergleich in `docs/app-paket.md`). Mit `pruefen=ja` fragt der Daemon vorher je installierter App einmal `releases/latest` ab (zwischengespeichert); GitHub-Limit oder kein Netz bricht ab (`limit_warten` in Sekunden bzw. `fehler`), schon Gefundenes bleibt. `geprueft` = letzte vollständige Prüfung (UTC, ISO 8601), `nr` zählt die Prüfungen. Von selbst prüft der Daemon, sobald die letzte vollständige Prüfung einen Tag her ist (frühestens 5 Minuten nach dem Start; Zeitpunkt in `store.json`).
- `app.zuruecksetzen name [version]` – die vorherige Version wird wieder aktuell (die aktuelle wird zur vorherigen); eine offene Kachel startet am selben Platz neu. Mit `version` nur, wenn die vorherige Version diese ist, sonst **409 `stale`** (die Store-Kachel schickt die angezeigte mit). Keine vorherige: **409 `no_previous`**.
- `app.entfernen name` – schließt die Kachel der App, löscht Dateien und App-Daten → `{"entfernt", "titel"[, "fehler"]}` (`fehler`: was sich nicht löschen ließ). Nicht installiert: **404 `not_found`**.
- `GET /api/store/anfrage?seit=N[&apps=A][&updates=U]` (nur Rolle `store`) – Long-Poll (25 s) → `{"nr", "text", "repo", "apps", "updates"}`. Kommt zurück, sobald es eine neue Anfrage aus `store.oeffnen` gibt (`nr > seit`) oder sich `apps` (Stand der installierten Apps) bzw. `updates` (Nummer der letzten Prüfung) gegenüber dem mitgeschickten Wert geändert hat – auch bei Änderungen von außen (`onectl`, Leiste). `seit=-1`: sofort; eine eben geöffnete Seite bekommt `text` bzw. `repo` nur, wenn die Anfrage höchstens 30 s alt ist. Keine ganze Zahl: **400 `bad_since`**.
- **GitHub-Fehler:** Limit erreicht **429 `rate_limited`** mit `warten` (ohne Anmeldung: Suche 10 je Minute, sonst 60 je Stunde); nicht erreichbar **502 `github_unreachable`**; unerwartete Antwort **502 `github_error`**; zu große Antwort **502 `github_too_large`**. Ohne App-Store (z. B. in Tests): **501 `not_available`**.
- **Testschalter** (nur Profil `dev`): `ONEHUMANITY_TESTSCHALTER_GITHUB=http://127.0.0.1:<port>` lenkt alle GitHub-Abfragen auf einen Testserver (`tests/vm/github_server.py`); der Daemon schreibt das als Warnung ins Journal. In anderen Profilen oder mit anderer Adresse wird er ignoriert.

## Befehle (Befehlsmodell)

Jede Aktion ist ein Befehl mit Namen und Parametern. Tastatur (Sway → `onectl`), Shell und später Sprache lösen dieselben Befehle aus. Die Registry (`onehumanity_os/commands.py`) kennt zu jedem Befehl Name, Beschreibung, Parameter-Schema und Funktion. Jeder Aufruf wird vor der Ausführung gegen das Schema geprüft.

### `GET /api/befehle`
Liste aller Befehle mit Beschreibung und Parametern:
```json
{"befehle": [{"name": "layout.setzen", "beschreibung": "Setzt das Layout eines Bildschirms.",
              "parameter": [{"name": "name", "typ": "wahl", "pflicht": true, "beschreibung": "Layout",
                             "werte": ["full", "halves", "thirds", "columns", "quarters"]},
                            {"name": "ausgabe", "typ": "text", "pflicht": false, "max_len": 64,
                             "beschreibung": "Name der Ausgabe (Bildschirm); ohne Angabe die aktive"}]}]}
```

### `POST /api/befehle/{befehl}`
Body: Parameter als JSON-Objekt (oder leer). Antwort: `{"befehl": "...", "ergebnis": {...}}`.

Fehler: **404 `unknown_command`** (unbekannter Befehl), **400 `bad_params`** (unbekannter, fehlender oder ungültiger Parameter; die Meldung nennt Befehl und Parameter, z. B. `layout.setzen(name): muss eines von full, halves, thirds, columns, quarters sein`). Fehler der Ausführung kommen mit ihrem eigenen Code (`bad_url`, `not_found`, `no_tile`, `bad_favorites`, …).

Parameter-Typen: `text` (keine Steuer- oder Formatzeichen, nicht leer, Längengrenze), `zahl` (ganze Zahl, kein bool, Bereich), `wahl` (feste Werte). Freitext (nur der Inhalt einer Notiz): darf leer sein und Zeilenumbrüche, Tabs und U+200D enthalten.

| Befehl | Parameter | Wirkung |
|---|---|---|
| `kachel.oeffnen` | `url`, `ausgabe`? | Webseite als neue Kachel (nächstes freies Feld, sonst ein weiterer Desktop) |
| `kachel.zeigen` | `id` | offene Kachel nach vorn holen (ihr Desktop wird sichtbar) |
| `kachel.schliessen` | – | aktive Kachel schließen |
| `kachel.verschieben` | `richtung`: `weiter` \| `zurueck` \| `andere-ausgabe` | aktive Kachel verschieben |
| `seite.weiter` / `seite.zurueck` | `ausgabe`? | nächster / voriger Desktop (ringsum) |
| `seite.zeigen` | `nummer` (ab 1), `ausgabe`? | bestimmter Desktop |
| `kachel.wechseln` | – | älterer Name für `seite.weiter` (Desktop der aktiven Kachel) |
| `layout.setzen` | `name`: Layout (Standard oder eigenes), `ausgabe`? | Layout eines Bildschirms |
| `layout.speichern` | `name`, `felder` (`x,y,b,h;…`), `raster`? (`12` \| `48`) | eigenes Layout im Raster 12 × 12 (Standard) oder 48 × 48 anlegen oder ändern |
| `aufteilung.anpassen` | `ausgabe`? | Ränder der Aufteilung ziehen (siehe Aufteilung anpassen) |
| `aufteilung.verschieben` | `teilung` (ab 1), `lage` (0–48) | beim Anpassen eine Teilung verschieben |
| `aufteilung.speichern` / `aufteilung.abbrechen` | `name`? / – | angepasste Aufteilung speichern und setzen / verwerfen |
| `layout.loeschen` | `name` | eigenes Layout löschen (Bildschirme damit → Hälften) |
| `suche.oeffnen` / `suche.schliessen` / `suche.umschalten` | – | zentrale Suche |
| `leiste.fokus` | `ausgabe`? | Tastaturfokus auf die Leiste |
| `leiste.setzen` | `farbe`?, `form`?, `elemente`?, `datum`?, `sekunden`?, `animationen`? | Leiste einstellen (siehe Leiste) |
| `leiste.zuruecksetzen` | – | Leiste auf den Standard |
| `app.oeffnen` | `name`, `ausgabe`? | mitgelieferte App öffnen (siehe Apps) |
| `notiz.speichern` / `notiz.umbenennen` / `notiz.loeschen` | siehe Apps | Notizen |
| `raum.speichern` | `name` | offene Kacheln + Layout als Arbeitsraum speichern (mit aktueller URL jeder Kachel) |
| `raum.laden` | `name` | gespeicherten Arbeitsraum laden |
| `zustand.laden` | – | nach einem sicheren Start den letzten (gescheiterten) Zustand trotzdem laden |
| `favorit.hinzufuegen` | `raum`? | ohne Parameter: aktive Kachel (aktuelle URL + Feld) merken; mit `raum`: gespeicherten Arbeitsraum merken |
| `favorit.oeffnen` | `nummer` (1–50) | Favorit öffnen (Kachel ins gemerkte Feld des sichtbaren Desktops – die Kachel dort rückt ans Ende –, ohne Feld ans Ende; Arbeitsraum laden) |
| `favorit.entfernen` | `nummer` (1–50) | Favorit aus der Liste entfernen |
| `vorlage.oeffnen` / `vorlage.setzen` | siehe Vorlagen-Kachel | |
| `dateien.oeffnen`, `ordner.anlegen`, `datei.*` | siehe Dateien-Kachel | |
| `einstellungen.oeffnen`, `darstellung.setzen`, `tastatur.setzen`, `zeitzone.setzen`, `ton.*`, `helligkeit.setzen`, `wlan.*`, `energie.*`, `energieprofil.setzen`, `bildschirm.automatisch`, `stromsparen.setzen`, `suchmaschine.setzen` | siehe Einstellungen | |
| `sperre.sperren`, `sperre.entsperren`, `sperre.automatisch`, `sperre.hintergrund`, `sperre.bild`, `passwort.setzen`, `passwort.entfernen` | siehe Sperrbildschirm | |
| `cache.schalten`, `cache.leeren` | siehe Einstellungen (Browser-Cache) | |
| `einrichtung.abschliessen`, `einrichtung.starten` | siehe Einrichtung | |

Die vollständige, aktuelle Liste mit allen Parametern liefert `GET /api/befehle` (bzw. `onectl befehle`).

Die Namen sind kurz und sprechbar (Bereich.Tätigkeit), damit eine spätere Sprachsteuerung sie direkt nutzen kann.

Die Leiste nutzt die Befehle für alle Aktionen (Suche, Desktops, Layouts, Favoriten, Einstellungen, Ein/Aus mit Sperren). Aktionen an einer bestimmten Kachel laufen über `/api/tiles/{id}/…`, weil die Befehle immer die aktive Kachel meinen.

### Favoriten
Datei `~/.local/state/onehumanity-os/favoriten.json` (Rechte `0600`). Ein Favorit ist eine Kachel (URL, optional Feld 0–3 und Titel) oder ein gespeicherter Arbeitsraum:
```json
{"version": 1,
 "favoriten": [{"typ": "kachel", "url": "https://example.org/", "feld": 0},
               {"typ": "raum", "name": "arbeit"}]}
```
Der Daemon liest und prüft die Datei bei jedem Zugriff (Schema in `onehumanity_os/favorites.py`: Version, Typen, URLs über `urlcheck`, Feld, Namen, höchstens 50 Einträge, keine unbekannten oder doppelten Schlüssel, höchstens 64 KiB, kein Symlink). Ist sie ungültig, antwortet jeder Favoriten-Befehl mit **409 `bad_favorites`** und der Stelle, und die Datei bleibt unverändert. Gleiche URL oder gleicher Arbeitsraum wird nicht doppelt angelegt.

### Aktuelle URL einer Kachel
Navigiert man in einer Kachel, weicht die aktuelle URL von der Start-URL ab. So erfährt der Daemon sie, ohne der Seite zu vertrauen:
- `cog` schreibt bei jedem Ladeschritt eine Zeile auf stderr (`core/cog-webkit-utils.c`, `cog_handle_web_view_load_changed`), z. B. `Cog-Core-Message: 18:58:02.203: <http://…/B.html> Loading...`. Die URL kommt aus `webkit_web_view_get_uri()` im UI-Prozess, nicht aus dem Seiteninhalt.
- Der Daemon liest stderr jeder Kachel über eine Pipe und wertet nur vollständige Zeilen in genau diesem Format aus (`Loading...` = Navigation festgeschrieben, `Loaded successfully.`). Zeilen über 8 KiB werden verworfen.
- Jede gemeldete URL läuft erneut durch `urlcheck` (nur http/https, kein API-Port usw.). Andere Schemas (`about:`, `data:`, `file:`) werden ignoriert, die letzte gültige URL bleibt stehen.
- In einer App-Kachel gilt nur eine Adresse `oneapp://<kennung>/…` genau dieser App (`urlcheck.check_app_url`), keine andere – auch keine Domain aus dem Manifest. Eine Navigation zu einer fremden Adresse sperrt dort der Inhaltsfilter (`docs/app-paket.md`); cog zeigt dann eine Fehlerseite unter der gesperrten Adresse, die der Daemon nicht übernimmt.
- Untersucht und verworfen: die D-Bus-Schnittstelle von cog (`cogctl`) bietet nur Aktionen (öffnen, zurück, neu laden), keine Abfrage der URL. Der Fenstertitel ist fest "Cog". WebDriver/Automation bräuchte ein Zusatzpaket und öffnet eine Steuerschnittstelle.
- Grenze: Reine Verlaufsänderungen ohne Ladevorgang (`history.pushState`, Änderungen nur am `#`-Teil) erscheinen erst beim nächsten Ladeschritt – cog meldet sie nicht. Folge: Ein Favorit merkt bei solchen Seiten die zuletzt geladene Adresse (geprüft 5.12.: CryptPad-Dokument → `https://cryptpad.fr/doc/` ohne den Schlüssel im `#`-Teil). Abhilfe bräuchte eine Änderung an cog (Meldung bei `notify::uri`).

Das Log der Kachel (tmpfs) bekommt dieselben Zeilen, mit maskiertem Sitzungs-Token (`token=***`).

## Kommandozeile `onectl`
```
onectl befehle                                  alle Befehle mit Beschreibung
onectl befehl NAME [WERT ...] [PARAM=WERT ...]  Befehl ausführen
onectl state | open URL [--output N] | close [ID] | focus ID | tab [ID]
onectl layout NAME [--output N] | move next|prev|other-output [ID] | move-to ID OUTPUT [SLOT]
onectl shell [--output N]
onectl workspace export | import DATEI | save NAME | load NAME | list
onectl apps                                     installierte Apps (App-Store)
```
`tab [ID]` zeigt den nächsten Desktop (wie `seite.weiter`). Bei `befehl` gelten Werte ohne `PARAM=` der Reihe nach für die Parameter des Befehls; `onectl` holt dazu die Befehlsliste und wandelt Werte für `zahl`-Parameter in Zahlen um. Beispiele: `onectl befehl kachel.oeffnen https://example.org/`, `onectl befehl favorit.oeffnen 3`, `onectl befehl favorit.hinzufuegen raum=arbeit`.

Ausgabe: JSON. Exit-Code 0 bei Erfolg, 1 bei API-Fehler.

## Tastenkürzel
Siehe `docs/shortcuts.md`. Sway ruft für jedes Kürzel nur `onectl befehl …` auf.

## Testschalter (nur Profil `dev`)
Umgebungsvariablen des Daemons, nur für die VM-Tests. Setzen kann sie nur root (Drop-in der Unit). In anderen Profilen ignoriert der Daemon sie mit einer Warnung im Journal.

| Schalter | Wirkung | Test |
|---|---|---|
| `ONEHUMANITY_TESTSCHALTER_GITHUB=http://127.0.0.1:<port>` | alle GitHub-Abfragen an einen Testserver (App-Store und OS-Updates); andere Adressen ignoriert | `tests/vm/github_server.py`, `test_a3.py`, `test_u5.py` u. a. |
| `ONEHUMANITY_TESTSCHALTER_ABSTURZ_URL=<url>` | der Daemon beendet sich hart, wenn er beim Wiederherstellen eine Kachel mit dieser URL öffnet (sicherer Start, E3) | `test_e3.py` |
| `ONEHUMANITY_TESTSCHALTER_OHNE_LAN=1` | die Einrichtung tut so, als hinge kein Kabel und gäbe es WLAN (Schritt 10) | `test_einrichtung.py` |
| `ONEHUMANITY_TESTSCHALTER_STROM=/absoluter/ordner` | Akku, Netzteil und Gehäusetyp aus diesem Ordner statt aus sysfs (Stromsparen S5); relative oder nicht normalisierte Pfade ignoriert | `test_s5.py` |
| `ONEHUMANITY_TESTSCHALTER_DEBIAN=http://127.0.0.1:<port>` | Release-Datei von Debian stable vom Testserver statt von `deb.debian.org` (großer Sprung, Updater U7a); andere Adressen ignoriert | `tests/vm/github_server.py`, `test_sprung.py` |
| `ONEHUMANITY_TESTSCHALTER_NEUSTART=/absoluter/ordner` | `reboot-required`, `dpkg.log`, `lists/` und `stat` aus diesem Ordner statt vom System (Neustart nötig oder empfohlen, Updater U6a); relative oder nicht normalisierte Pfade ignoriert | `test_u6.py` |
