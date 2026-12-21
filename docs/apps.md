# Mitgelieferte Apps (G)

Das System bringt einen festen Katalog mit (`onehumanity_os/apps.py`). Installiert wird nichts: Jede App ist eine Kachel.

**Öffnen:** Suche (Super) – ohne Suchtext zeigt sie alle Apps als Raster; mit Text findet sie Apps auch über Stichwörter („word“, „excel“, „todo“ …). Per Befehl: `onectl befehl app.oeffnen NAME` bzw. `POST /api/befehle/app.oeffnen {"name": NAME}`.

**Im App-Store** (8.12.): Unter „Mitgeliefert“ stehen die Apps des Katalogs über den Treffern von GitHub, ohne Einstellungen, App-Store und Inbox (Teile des Systems). Mit Suchwörtern nur passende (jedes Wort muss im Titel, in den Stichwörtern oder in der Beschreibung vorkommen). Die Liste kommt vom Daemon (`store.mitgeliefert`), nicht von GitHub: Sie steht auch ohne Netz und im GitHub-Limit da. „Öffnen“ wie in der Suche (`app.oeffnen`). Titel und Beschreibungen gibt es nur auf Deutsch, wie im Raster der Suche.

## Zwei Sorten

| Sorte | Apps | Wie sie laufen |
|---|---|---|
| Eigene Apps (System-Kacheln) | Notizen, Rechner, Dateien, Einstellungen | Seiten des Daemons mit eigenem Token und eigener Rolle, nicht in der Web-cgroup, laufen offline. Jede gibt es nur einmal: Eine offene wird nach vorn geholt. |
| Web-Apps | Dokument, Tabelle, Präsentation, Aufgaben, Whiteboard, Diagramm, Karten, Wikipedia | Ganz normale Web-Kacheln: eigener Prozess, eigenes Profil im RAM, Netzsperre (kein Zugriff auf den Daemon und das lokale Netz). |

## Katalog

| Name | Titel | Dienst | Lizenz / Betreiber | Hinweis (Suche, App-Store) |
|---|---|---|---|---|
| `notizen` | Notizen | eigene App | – | – |
| `dokument` | Dokument | CryptPad (`cryptpad.fr/doc/`) | AGPL-3.0, XWiki SAS (Frankreich), Ende-zu-Ende verschlüsselt | Ohne CryptPad-Konto findest du deine Arbeit später nicht wieder |
| `tabelle` | Tabelle | CryptPad (`/sheet/`) | wie oben | wie oben |
| `praesentation` | Präsentation | CryptPad (`/presentation/`) | wie oben | wie oben |
| `aufgaben` | Aufgaben | CryptPad Kanban (`/kanban/`) | wie oben | wie oben |
| `whiteboard` | Whiteboard | Excalidraw (`excalidraw.com`) | MIT | Deine Arbeit ist weg, sobald du das Fenster schließt |
| `diagramm` | Diagramm | diagrams.net (`app.diagrams.net`) | Apache-2.0 | wie oben |
| `karten` | Karten | OpenStreetMap | ODbL (Daten) | – |
| `wikipedia` | Wikipedia | de.wikipedia.org (auf Englisch en.wikipedia.org, 3zh) | CC BY-SA (Inhalte) | – |
| `rechner` | Rechner | eigene App | – | – |
| `dateien` | Dateien | eigene App (F6) | – | – |
| `einstellungen` | Einstellungen | eigene App (F5, G) | – | – |

Auswahl: quelloffen oder datensparsam, ohne Konto nutzbar, läuft in cog 0.18.5. Jede Web-Adresse prüft der Daemon beim Laden mit derselben Prüfung wie jede Kachel (`https://`, `urlcheck`).

## Wo die Daten liegen (wichtig)

- **Profil im RAM:** Jede Web-Kachel hat ein eigenes Profil auf tmpfs. Es wird gelöscht, wenn die Kachel endet (`tiles.py`, `_reap`). Was eine Web-App im Browser speichert (localStorage, IndexedDB), ist danach weg. Das ist gewollt: Sicherheitsregel „eigenes Profil auf tmpfs“. Nur der Browser-Cache (Bilder, Skripte, Schriften) bleibt seit Schritt 6 auf der Platte, je Website ein Ordner.
- **Keine Downloads, keine Uploads:** cog kann beides nicht (`docs/webview.md`, F3). „Speichern auf dem Gerät“ und „Datei öffnen“ in Web-Apps gehen deshalb nicht.
- **Favoriten und Neustart behalten das Dokument (seit 21.12.):** CryptPad und Excalidraw ändern nach dem Laden nur noch den `#`-Teil der Adresse, und dort steht das Dokument. Bis 21.12. meldete cog diese Änderung nicht: Der Daemon kannte nach dem Anlegen eines CryptPad-Dokuments weiter nur `https://cryptpad.fr/doc/` (geprüft am 5.12. in der VM), ein Favorit öffnete ein neues, leeres Dokument, und nach dem Neustart des Geräts kam ein offenes Dokument leer zurück. Seit cog `+onehumanity25` (Patch 0024) kennt der Daemon die ganze Adresse (`docs/api.md`, „Aktuelle URL“). Schließt man das Fenster ohne Favorit, ist der Link aber weiter weg.
- **Was dauerhaft geht:** Mit einem CryptPad-Konto liegen die Dokumente verschlüsselt im CryptDrive beim Dienst und sind nach dem Anmelden wieder da (in jeder neuen Kachel neu anmelden, da das Profil im RAM liegt). Ohne Konto: Das Dokument liegt zwar bei cryptpad.fr, ist aber nur über seinen Link erreichbar – und den kennt nach dem Schließen niemand mehr.
- **Notizen** sind die eine Text-App, die lokal und dauerhaft speichert (siehe unten).

Deshalb steht bei diesen Web-Apps ein kurzer Hinweis dort, wo man sie wählt: in der Suche als eigene Zeile unter der App und im App-Store in ihrer Karte (Tabelle oben). Bis 8.12. zeigte die Leiste ihn nach dem Öffnen 10 Sekunden lang (`state.meldung`); das verwirrte (PLAN.md 3m), seit 9.12. gibt es `state.meldung` nicht mehr.

## Notizen

- Jede Notiz ist eine Textdatei (`.txt` oder `.md`) in `~/Dateien/Notizen`. Sie erscheint auch in der Dateien-Kachel und in der Suche.
- Neue Notizen heißen „Notiz JJJJ-MM-TT HH.MM.txt“ (bei Gleichstand mit Zähler, z. B. „… (2).txt“). Den Namen ändert man oben im Titelfeld (Enter übernimmt, Escape verwirft).
- Speichert von selbst 700 ms nach der letzten Eingabe und beim Verlassen des Textfelds. Strg+S speichert sofort, Strg+N beginnt eine neue Notiz.
- Löschen: erster Klick macht den Knopf „scharf“, ein zweiter innerhalb von 4 s löscht. Die Notiz geht in den Papierkorb der Dateien-Kachel (dort 30 Tage).
- Grenzen: höchstens 200 KB je Notiz, die Liste zeigt höchstens 500. Dateien werden atomar geschrieben (Rechte 0600), symbolische Links nie verfolgt (gleiche Prüfung wie die Dateien-Kachel).
- Rolle `notizen`: darf nur die Notiz-Endpunkte, sonst nichts (403).

## Rechner

- Rechnet nur in der Seite, spricht nie mit der API (Rolle `rechner` ohne Endpunkte). Kein `eval`: eine kleine Zustandsmaschine wie ein Taschenrechner.
- Tastatur: Ziffern, `+ - * /` und `%`, Komma oder Punkt, Enter oder `=` rechnet, Escape oder Entf löscht alles, Rücktaste die letzte Ziffer. Anzeige in deutscher Schreibweise (Komma, Tausenderpunkte).

## Bewusst nicht im Katalog

- **Bildbearbeitung** (z. B. miniPaint): ohne Datei öffnen und ohne Download wäre sie nutzlos. War im Entwurf, am 5.12. entfernt.
- **Office offline** (z. B. LibreOffice): keine Web-App (Konzept: jede App ist eine Webview-Kachel) und mehrere hundert MB groß – gegen die Schlank-Regel.

## Geprüft

- Unit-Tests (`tests/unit/test_apps.py`): Katalog (Namen, Farben, genau `url` oder `art`, jede Adresse durch `urlcheck`), Öffnen (Web-App als Web-Kachel, System-App nur einmal), Hinweis im Katalog und im App-Treffer der Suche (nur bei mitgelieferten Web-Apps, höchstens 64 Zeichen; seit 9.12. kein `state.meldung`), Notizen (Namen, atomar, `0600`, Größen, Symlinks, Papierkorb), Rollen `notizen` und `rechner`.
- VM (`tests/vm/test_g2.py`, 5.12., 39 Prüfungen bestanden): Alle acht Web-Apps laden in cog 0.18.5 in eigener Kachel und sind gemalt (Screenshots `artifacts/g2-<name>.png`). Die Leiste zeigt den Hinweis und ist 10 s später wieder schmal (`artifacts/g2-hinweis-leiste.png`). Seit 9.12. prüft der Test den Hinweis in der Suche (`artifacts/g2-hinweis-suche.png`). Notizen: Getipptes landet als Datei (`0600`, Besitzer `one`) in `~/Dateien/Notizen`. Rechner: `12*3` + Enter ergibt 36 (nur im Bild geprüft: `artifacts/g2-rechner.png`).
- Nicht geprüft: Bedienung innerhalb der fremden Web-Apps, Anmeldung mit CryptPad-Konto, Speichern bei den Diensten.
