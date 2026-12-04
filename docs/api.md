# System-API des Daemons (`onehumanity_os`)

Shell und Kommandozeile sprechen **nur** mit dieser API. Nur der Daemon spricht mit Sway (über `compositor_sway.py`) und mit Linux.

## Zugänge

| Zugang | Adresse | Für | Schutz |
|---|---|---|---|
| HTTP | `http://127.0.0.1:7777` (nur Loopback) | Shell-Webview, Such-Webview | Token je Rolle, Host-, Origin-Prüfung |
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
3. **Rollen:** Es gibt drei Tokens. Das Shell-Token darf alles. Das Such-Token (Rolle `suche`) darf nur `GET /api/suche`, `GET /api/suche/zustand`, `GET /api/vorlage` und `POST /api/befehle/{befehl}` für die Befehle aus `suche.BEFEHLE` (`kachel.oeffnen`, `kachel.zeigen`, `kachel.schliessen`, `kachel.wechseln`, `favorit.oeffnen`, `favorit.hinzufuegen`, `favorit.entfernen`, `raum.laden`, `raum.speichern`, `layout.setzen`, `suche.schliessen`, `vorlage.oeffnen`, `vorlage.setzen`, `layout.speichern`, `layout.loeschen`, `dateien.oeffnen`, `einstellungen.oeffnen`) sowie `GET /api/layouts`. Das Vorlagen-Token (Rolle `vorlage`) darf nur `GET /api/variablen`. Das Dateien-Token (Rolle `dateien`) darf nur `GET /api/dateien`, `GET /api/dateien/inhalt` und die Befehle aus `server.DATEIEN_BEFEHLE` (`ordner.anlegen`, `datei.umbenennen`, `datei.verschieben`, `datei.loeschen`, `datei.wiederherstellen`). Das Einstellungs-Token (Rolle `einstellungen`) darf nur `GET /api/einstellungen`, `GET /api/einstellungen/wlan` und die Befehle aus `server.EINSTELLUNGEN_BEFEHLE` (`ton.setzen`, `ton.stumm`, `helligkeit.setzen`, `wlan.verbinden`, `wlan.trennen`, `energie.neustart`, `energie.ausschalten`, `suchmaschine.setzen`). Alles andere: **403 `forbidden`**.
4. Jedes Token erzeugt der Daemon beim Start: `secrets.token_urlsafe(32)` (256 Bit). Die Shell bekommt es im URL-Fragment `#token=…&output=…`, das der Browser nie an einen Server sendet. Die Shell entfernt es sofort per `history.replaceState` aus der Adresse.
5. Bodies: höchstens 64 KiB (**413 `too_large`**), `Content-Type: application/json` (**415 `bad_content_type`**), gültiges JSON ohne doppelte Schlüssel (**400 `bad_json`**).
6. Alle Antworten tragen `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` sowie `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, `Cache-Control: no-store`.

### Statische Dateien (nur HTTP, ohne Token)
`GET /`, `GET /shell.js`, `GET /shell.css`, `GET /suche`, `GET /suche.js`, `GET /suche.css`, `GET /vorlage`, `GET /vorlage.js`, `GET /vorlage.css`, `GET /dateien(.js|.css)`, `GET /einstellungen(.js|.css)`. Sie enthalten keine Geheimnisse. Die Dateien-Seite hat als einzige `img-src 'self' blob:` (Bildvorschau aus dem eigenen `fetch`).

## Fehlerformat
```json
{"error": {"code": "bad_url", "message": "Schema nicht erlaubt: 'file' (nur http, https)"}}
```
| Status | Codes |
|---|---|
| 400 | `bad_url`, `bad_body`, `bad_json`, `bad_layout`, `bad_slot`, `bad_output`, `bad_direction`, `bad_since`, `bad_name`, `bad_workspace`, `bad_length` |
| 401 | `bad_token` |
| 403 | `bad_host`, `bad_origin`, `no_cors`, `bad_peer` |
| 404 | `not_found` |
| 405 | `method_not_allowed` |
| 409 | `too_many_tiles` (max. 16), `no_output`, `shell_not_ready` |
| 413 | `too_large` |
| 415 | `bad_content_type` |

## Endpunkte

Platzhalter: `{id}` ist eine Kachel-ID (`t1`, `t2`, …) oder `focused` (zuletzt fokussierte Kachel). `{name}` ist ein Ausgabename (`HEADLESS-1`, `Virtual-1`, …) oder `focused`.

### `GET /api/state[?since=N]`
Zustand aller Ausgaben und Kacheln. Mit `since=N` wartet die Anfrage (Long-Poll, max. 25 s), bis `version > N`.
```json
{
  "version": 12,
  "layouts": ["full", "halves", "thirds", "columns", "quarters"],
  "slot_counts": {"full": 1, "halves": 2, "thirds": 2, "columns": 3, "quarters": 4},
  "focused_tile": "t2",
  "outputs": [{
    "name": "HEADLESS-1", "rect": {"x": 0, "y": 0, "w": 1280, "h": 800},
    "layout": "halves", "slots": 2,
    "tiles": [{"id": "t1", "url": "https://example.org/", "current_url": "https://example.org/seite2",
               "slot": 0, "stored_slot": 0,
               "visible": true, "home_output": "HEADLESS-1", "ready": true,
               "rect": {"x": 0, "y": 40, "w": 640, "h": 760}}]
  }],
  "favoriten": {"liste": [{"typ": "kachel", "url": "https://example.org/", "feld": 0},
                          {"typ": "raum", "name": "arbeit"}],
                "fehler": null}
}
```
`url` = Start-URL. `current_url` = zuletzt festgeschriebene Navigation in der Kachel (siehe "Aktuelle URL" unten). `favoriten.fehler` enthält die Meldung, wenn `favoriten.json` ungültig ist (dann ist die Liste leer).

`layouts` / `layout_felder`: alle Layout-Namen (Standard zuerst, dann eigene alphabetisch; `layouts_standard` nennt die fünf festen) und je Layout seine Felder als Bruchteile `[x0, y0, x1, y1]` der Fläche. Die Leiste zeichnet daraus ihre Symbole und bietet nur Layouts an, deren Feldzahl ≤ Zahl der offenen Kacheln der Ausgabe ist (mindestens 1; das aktive immer).

`eigene_layouts` (E5): `{"fehler": text|null}` – Meldung, wenn `layouts.json` ungültig war (dann beiseitegelegt als `layouts-ungueltig.json`); die Leiste zeigt sie als Hinweis.

`zuletzt` (E3): `{"sicherer_start": bool, "fehlstarts": n, "fehler": text|null, "ladbar": bool}`. `sicherer_start` = die letzten zwei Starts sind gescheitert, das Raster startete leer. `fehler` = der gespeicherte Zustand war ungültig. `ladbar` = es gibt einen beiseitegelegten Zustand (`zuletzt-gescheitert.json`), den `zustand.laden` lädt.

### Letzter Zustand und sicherer Start (E3)

Dateien in `~/.local/state/onehumanity-os/` (Rechte `0600`, atomar geschrieben):
- `zuletzt.json` – Arbeitsraum im Schema von M6. Wird höchstens einmal pro Sekunde geschrieben und nur, wenn sich der Inhalt geändert hat. Beim Start wird er geprüft und geladen; fehlt eine Ausgabe, gilt die Stapel-Regel.
- `start.json` – `{"fehlstarts": n}`. Jeder Start zählt +1. Zurück auf 0 geht es, wenn die Shell die API erreicht hat und der Daemon danach 30 s läuft (`ONEHUMANITY_STABIL_NACH`), oder bei sauberem Beenden (SIGTERM).
- `zuletzt-gescheitert.json` – bei `fehlstarts ≥ 2` (sicherer Start) oder ungültiger Datei wird `zuletzt.json` hierher verschoben, damit es nicht überschrieben wird.

Stirbt Sway, enden alle Kacheln. Dieser leere Zwischenstand wird nicht gespeichert.
`slot` = Feld im aktuellen Layout. `stored_slot` = gemerktes Feld (bleibt bei einem Wechsel auf ein kleineres Layout erhalten). `visible: false` = verdeckter Reiter.

### `POST /api/tiles` – Kachel öffnen
Eingabe `{"url": "https://…", "output": "HEADLESS-1"}` (`output` optional, Standard: fokussierte Ausgabe).
Die URL muss `http:` oder `https:` sein, ohne Zugangsdaten, ohne Leer- und Steuerzeichen, max. 2048 Zeichen, und darf nicht auf die API selbst zeigen (Loopback + Port 7777, auch `127.1`, `2130706433`, `[::1]`, `*.localhost`).
Die Kachel kommt ins **nächste freie Feld**. Ist das Raster voll, wird sie Reiter im Feld der fokussierten Kachel.
Antwort **201** `{"id": "t3", "output": "HEADLESS-1", "slot": 1, "url": "https://…/"}`.

### `DELETE /api/tiles/{id}` – Kachel schließen
Antwort `{"closed": "t3"}`. Der Prozess wird beendet, das Profil auf tmpfs gelöscht.

### `POST /api/tiles/{id}/focus`
Kachel fokussieren. Ist sie ein verdeckter Reiter, wird sie der sichtbare Reiter ihres Feldes.

### `POST /api/tiles/{id}/cycle`
Nächsten Reiter im selben Feld nach vorn holen. Antwort `{"focused": "t4"}`.

### `POST /api/tiles/{id}/move`
Entweder `{"direction": "next" | "prev" | "other-output"}` oder `{"output": "HEADLESS-2", "slot": 0}` (`slot` optional, Standard: nächstes freies Feld).
`next`/`prev` laufen durch alle Felder aller Ausgaben (links nach rechts). Antwort `{"id", "output", "slot"}`.

### `POST /api/outputs/{name}/layout`
Eingabe `{"layout": NAME}` – ein Standard-Layout (`full`, `halves`, `thirds`, `columns`, `quarters`) oder ein eigenes.

### Layouts (E5): ein Format, Raster 12 × 12
Jedes Layout ist eine Liste von Feldern `[x, y, b, h]` in ganzen Einheiten eines Rasters von 12 × 12 je Bildschirm. Die Standard-Layouts sind im selben Format beschrieben (`thirds` = `[0,0,4,12]` + `[4,0,8,12]`, `columns` = 3 × `[·,0,4,12]`, `quarters` = 4 × 6 × 6). Pixel: Kante = Fläche × Einheit / 12, abgerundet; benachbarte Felder teilen sich die Kante.

Regeln (geprüft im Daemon, Editor zeigt sie vorher): im Raster; keine Überlappung (Berühren erlaubt); jedes Feld mindestens 2 × 2; 1–9 Felder; Lücken erlaubt (der Editor nennt die freien Einheiten). Name `[A-Za-z0-9_-][A-Za-z0-9_.-]{0,63}`, kein Standard-Name (auch nicht in anderer Schreibweise); höchstens 32 eigene Layouts.

- `GET /api/layouts` (Shell, Suche) → `{"layouts": [{"name", "felder": [[x,y,b,h]…], "luecken": n, "standard": bool}], "raster": 12, "min_seite": 2, "max_felder": 9, "max_eigene": 32, "fehler": text|null}`
- Befehl `layout.speichern` `{"name", "felder": "x,y,b,h;x,y,b,h…"}` → legt an oder überschreibt; Bildschirme mit diesem Layout ordnen sich sofort neu an. Fehler: **400 `bad_layout`** mit Grund (z. B. `Feld 2 überlappt Feld 1`).
- Befehl `layout.loeschen` `{"name"}` → `{"geloescht", "umgestellt": [Ausgaben]}`; Bildschirme mit diesem Layout wechseln auf `halves`. Standard-Layouts: **409 `standard_layout`**.

Datei `~/.local/state/onehumanity-os/layouts.json` (`0600`, atomar geschrieben): `{"version": 1, "layouts": {"NAME": [[x,y,b,h], …]}}`. Vor dem Laden vollständig geprüft; eine ungültige Datei wird abgelehnt, beiseitegelegt und gemeldet, der Start geht mit den Standard-Layouts weiter.

**Darstellung:** Kacheln sind schwebende Fenster mit exakter Position, die nur der Daemon setzt. Sways Tiling kann nur Anordnungen abbilden, die durch fortgesetztes Teilen entstehen – ein "Windrad" (vier Rechtecke um ein Mittelfeld) zum Beispiel nicht. Mit exakten Positionen geht jede gültige Rechteck-Anordnung (`test_e5.py` prüft das Windrad). Nutzer ziehen oder vergrößern Fenster nicht frei; sie tauschen Kacheln zwischen Feldern (Alt+Ziehen).

**Editor:** in der Suche "Neues Layout entwerfen" bzw. "Layout bearbeiten: NAME". Felder im Raster mit der Maus aufziehen, anklicken + Entf löscht (oder ×), Strg+Z nimmt das letzte zurück; Ausgangspunkt per Klick auf ein Standard-Layout. Strg+Enter speichert und wendet an, Escape zurück. Löschen: "löschen NAME" in der Suche.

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
Grenzen: 1–8 Ausgaben, insgesamt höchstens 16 Kacheln, `slot` innerhalb des Layouts, Datei höchstens 64 KiB, keine unbekannten oder doppelten Schlüssel.

### Vorlagen-Kachel (E4)

Text mit Platzhaltern, den das System ersetzt, z. B. `Es ist {zeit}. Akku: {akku}.` Feste Liste (nur lesbar): `zeit` (HH:MM:SS), `datum` (TT.MM.JJJJ), `akku` (erster Akku in `/sys/class/power_supply`, sonst "–"), `netz` ("verbunden"/"getrennt": Standardroute über ein Gerät, das `up` ist), `arbeitsraum` (zuletzt geladen/gespeichert), `layout` (aktiver Bildschirm), `kacheln_anzahl`. Fehlt ein Wert: "–". Unbekannte Platzhalter bleiben Text.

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
- Der Daemon gibt Systemänderungen an den **Einstellungs-Dienst** weiter (`onehumanity_os/einstellungen_dienst.py`, root, Unix-Socket `/run/onehumanity-os-einstellungen/dienst.sock`, `root:one 0660` im Verzeichnis `0750`, zusätzlich Peer-UID = `one`). Protokoll: eine JSON-Zeile `{"befehl", "args"}` hin, `{"ok", "ergebnis" | "code", "meldung"}` zurück. Nur feste Befehle: `status`, `ton.setzen`, `ton.stumm`, `helligkeit.setzen`, `wlan.netze`, `wlan.verbinden`, `wlan.trennen`, `energie.neustart`, `energie.ausschalten`.
- `GET /api/einstellungen` (Rolle `einstellungen`) → `{"dienst": bool, "dienst_meldung", "geraete": {"ton": {"verfuegbar", "lautstaerke", "stumm"}, "helligkeit": {"verfuegbar", "prozent"}, "wlan": {"verfuegbar", "geraet", "verbunden"}}, "suchmaschine", "suchmaschinen": [{"name", "titel"}]}`. Fehlt ein Gerät: `verfuegbar: false` mit Meldung.
- `GET /api/einstellungen/wlan` → `{"geraet", "netze": [{"ssid", "sicherheit", "staerke"}]}` (sucht neu).
- Befehle: `einstellungen.oeffnen [ausgabe]`, `ton.setzen PROZENT`, `ton.stumm an|aus`, `helligkeit.setzen PROZENT` (mindestens 5 %), `wlan.verbinden SSID [PASSWORT]` (Passwort 8–63 ASCII; geht als Datei `0600` an iwd, nie in eine Kommandozeile oder ins Journal), `wlan.trennen`, `energie.neustart`, `energie.ausschalten`, `suchmaschine.setzen duckduckgo|startpage|ecosia|brave|google` (gespeichert in `einstellungen.json`, `0600`). Dienst nicht erreichbar: **503 `service_unavailable`**; Gerät fehlt: **409 `not_available`**.

### Zentrale Suche (F4)
Die Suche ist eine eigene System-Webview (`/suche`, eigenes Token, Rolle `suche`). Sie liegt versteckt bereit und erscheint auf `suche.oeffnen`/`suche.umschalten` als Ebene über der aktiven Kachel. Escape, Klick neben die Karte oder Fokus auf ein anderes Fenster schließt sie.

- `GET /api/suche?q=TEXT` (höchstens 256 Zeichen) → `{"anfrage", "vorschlaege": [{"art", "titel", "detail", "befehl", "args"}]}`. Arten: `adresse` (geprüfte http(s)-URL), `kachel` (offene Kachel), `favorit`, `raum`, `system` (Layouts, merken, schließen, `speichern NAME`, `entfernen …`), `hinweis` (ohne Befehl), `web` ("Im Web suchen", DuckDuckGo). Die Such-Seite führt nur `befehl` mit `args` aus; der Daemon prüft wie bei jedem Befehl.
- `GET /api/suche/zustand?seit=N` – Long-Poll (25 s): kehrt zurück, sobald die Suche geöffnet oder geschlossen wurde → `{"seq", "offen"}`. Ohne `seit`: sofort.
- `GET /api/state` enthält `suche_offen`.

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

Parameter-Typen: `text` (keine Steuerzeichen, Längengrenze), `zahl` (ganze Zahl, kein bool, Bereich), `wahl` (feste Werte).

| Befehl | Parameter | Wirkung |
|---|---|---|
| `kachel.oeffnen` | `url`, `ausgabe`? | Webseite als neue Kachel im nächsten freien Feld |
| `kachel.schliessen` | – | aktive Kachel schließen |
| `kachel.verschieben` | `richtung`: `weiter` \| `zurueck` \| `andere-ausgabe` | aktive Kachel verschieben |
| `kachel.wechseln` | – | nächster Reiter im Feld der aktiven Kachel |
| `layout.setzen` | `name`: Layout (Standard oder eigenes), `ausgabe`? | Layout eines Bildschirms |
| `layout.speichern` | `name`, `felder` (`x,y,b,h;…`) | eigenes Layout im Raster 12 × 12 anlegen oder ändern |
| `layout.loeschen` | `name` | eigenes Layout löschen (Bildschirme damit → Hälften) |
| `leiste.fokus` | `ausgabe`? | Fokus ins URL-Feld der Leiste |
| `raum.speichern` | `name` | offene Kacheln + Layout als Arbeitsraum speichern (mit aktueller URL jeder Kachel) |
| `raum.laden` | `name` | gespeicherten Arbeitsraum laden |
| `zustand.laden` | – | nach einem sicheren Start den letzten (gescheiterten) Zustand trotzdem laden |
| `favorit.hinzufuegen` | `raum`? | ohne Parameter: aktive Kachel (aktuelle URL + Feld) merken; mit `raum`: gespeicherten Arbeitsraum merken |
| `favorit.oeffnen` | `nummer` (1–50) | Favorit öffnen (Kachel ins gemerkte Feld, sonst ins nächste freie; Arbeitsraum laden) |
| `favorit.entfernen` | `nummer` (1–50) | Favorit aus der Liste entfernen |

Die Namen sind kurz und sprechbar (Bereich.Tätigkeit), damit eine spätere Sprachsteuerung sie direkt nutzen kann.

Die Shell nutzt die Befehle für alle Aktionen ohne Kachel-ID (URL öffnen, Layout, Arbeitsräume, Favoriten). Aktionen an einer bestimmten Kachel (Reiter-Knöpfe: fokussieren, verschieben, schließen) laufen über `/api/tiles/{id}/…`, weil die Befehle immer die aktive Kachel meinen.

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
- Untersucht und verworfen: die D-Bus-Schnittstelle von cog (`cogctl`) bietet nur Aktionen (öffnen, zurück, neu laden), keine Abfrage der URL. Der Fenstertitel ist fest "Cog". WebDriver/Automation bräuchte ein Zusatzpaket und öffnet eine Steuerschnittstelle.
- Grenze: Reine Verlaufsänderungen ohne Ladevorgang (`history.pushState` in Single-Page-Apps) erscheinen erst beim nächsten Ladeschritt.

Das Log der Kachel (tmpfs) bekommt dieselben Zeilen, mit maskiertem Sitzungs-Token (`token=***`).

## Kommandozeile `onectl`
```
onectl befehle                                  alle Befehle mit Beschreibung
onectl befehl NAME [WERT ...] [PARAM=WERT ...]  Befehl ausführen
onectl state | open URL [--output N] | close [ID] | focus ID | tab [ID]
onectl layout NAME [--output N] | move next|prev|other-output [ID] | move-to ID OUTPUT [SLOT]
onectl shell [--output N]
onectl workspace export | import DATEI | save NAME | load NAME | list
```
Bei `befehl` gelten Werte ohne `PARAM=` der Reihe nach für die Parameter des Befehls; `onectl` holt dazu die Befehlsliste und wandelt Werte für `zahl`-Parameter in Zahlen um. Beispiele: `onectl befehl kachel.oeffnen https://example.org/`, `onectl befehl favorit.oeffnen 3`, `onectl befehl favorit.hinzufuegen raum=arbeit`.

Ausgabe: JSON. Exit-Code 0 bei Erfolg, 1 bei API-Fehler.

## Tastenkürzel
Siehe `docs/shortcuts.md`. Sway ruft für jedes Kürzel nur `onectl befehl …` auf.
