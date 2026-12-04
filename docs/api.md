# System-API des Daemons (`onehumanity_os`)

Shell und Kommandozeile sprechen **nur** mit dieser API. Nur der Daemon spricht mit Sway (über `compositor_sway.py`) und mit Linux.

## Zugänge

| Zugang | Adresse | Für | Schutz |
|---|---|---|---|
| HTTP | `http://127.0.0.1:7777` (nur Loopback) | Shell-Webview | Token, Host-, Origin-Prüfung |
| Unix-Socket | `$XDG_RUNTIME_DIR/onehumanity-os.sock` (`/run/onehumanity-os/onehumanity-os.sock`) | `onectl`, Tests, Tastenkürzel | Rechte `0600`, Peer-UID = Daemon-UID |

Beide Zugänge nutzen dieselben Endpunkte und dasselbe JSON-Format.

### Regeln für HTTP (Shell)
1. `Host` muss genau `127.0.0.1:7777` sein, sonst **403 `bad_host`** (Schutz gegen DNS-Rebinding). Das gilt auch für die statischen Shell-Dateien.
2. Für `/api/*`:
   - `Origin` ist optional (Browser senden ihn bei Same-Origin-GET nicht). **Wenn** er gesendet wird, muss er `http://127.0.0.1:7777` sein, sonst **403 `bad_origin`**. Anfragen fremder Seiten (Kacheln) tragen immer einen fremden `Origin`.
   - `Sec-Fetch-Site`, falls vorhanden, muss `same-origin` oder `none` sein, sonst **403 `bad_origin`**.
   - `OPTIONS` (CORS-Preflight) wird immer mit **403 `no_cors`** abgelehnt. Die API sendet nie `Access-Control-*`-Header.
   - Header `X-OneHumanity-Token` muss das Sitzungs-Token sein (Vergleich mit `secrets.compare_digest`), sonst **401 `bad_token`**.
3. Das Token erzeugt der Daemon beim Start: `secrets.token_urlsafe(32)` (256 Bit). Die Shell bekommt es im URL-Fragment `#token=…&output=…`, das der Browser nie an einen Server sendet. Die Shell entfernt es sofort per `history.replaceState` aus der Adresse.
4. Bodies: höchstens 64 KiB (**413 `too_large`**), `Content-Type: application/json` (**415 `bad_content_type`**), gültiges JSON ohne doppelte Schlüssel (**400 `bad_json`**).
5. Alle Antworten tragen `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` sowie `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, `Cache-Control: no-store`.

### Statische Dateien (nur HTTP, ohne Token)
`GET /`, `GET /shell.js`, `GET /shell.css`. Sie enthalten keine Geheimnisse.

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
    "tiles": [{"id": "t1", "url": "https://example.org/", "slot": 0, "stored_slot": 0,
               "visible": true, "home_output": "HEADLESS-1", "ready": true,
               "rect": {"x": 0, "y": 40, "w": 640, "h": 760}}]
  }]
}
```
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
Eingabe `{"layout": "full" | "halves" | "thirds" | "columns" | "quarters"}`.

### `POST /api/outputs/{name}/shell-focus`
Tastaturfokus in die Shell dieser Ausgabe (URL-Feld).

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
Grenzen: 1–8 Ausgaben, insgesamt höchstens 16 Kacheln, `slot` innerhalb des Layouts, Datei höchstens 64 KiB, keine unbekannten oder doppelten Schlüssel.

## Kommandozeile `onectl`
```
onectl state | open URL [--output N] | close [ID] | focus ID | tab [ID]
onectl layout NAME [--output N] | move next|prev|other-output [ID] | move-to ID OUTPUT [SLOT]
onectl shell [--output N]
onectl workspace export | import DATEI | save NAME | load NAME | list
```
Ausgabe: JSON. Exit-Code 0 bei Erfolg, 1 bei API-Fehler.

## Tastenkürzel (Sway ruft nur `onectl` auf)
| Kürzel | Aktion |
|---|---|
| Super+1 … Super+5 (oder Strg+Alt+1 … 5) | Layout full, halves, thirds, columns, quarters |
| Super+→ / Super+← | fokussierte Kachel ins nächste / vorige Feld |
| Super+Shift+→ / ← | fokussierte Kachel auf die andere Ausgabe |
| Super+Tab | nächster Reiter im Feld |
| Super+Q | fokussierte Kachel schließen |
| Super+Enter | URL-Feld der Shell |

Jedes Kürzel gibt es auch mit Strg+Alt statt Super (im sichtbaren QEMU-Fenster auf dem Mac fängt macOS die Cmd-Taste oft ab).
