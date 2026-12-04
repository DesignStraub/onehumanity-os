# Auftrag: Umbenennung in "One Humanity OS" und Erweiterung 1 – Befehle, Favoriten, letzter Zustand, Vorlagen-Kachel, Layout-Editor

Voraussetzung: Das MVP (Meilensteine M1 bis M7) ist fertig und alle Tests sind grün. Prüfe das zuerst mit `make test` und `make vm-test`. Wenn etwas rot ist: halte an und melde es mir.

Lies zuerst `CLAUDE.md`, `PLAN.md`, `docs/api.md` und `docs/security.md`. Alle Regeln dort gelten weiter: Schlank-Regel, Architekturregel, Sicherheitsregeln. Arbeite in kleinen, prüfbaren Schritten. Rate nicht. Wenn etwas unklar ist oder nicht geht: halte an, beschreibe das Problem und frag mich.

## 0. Umbenennung (zuerst, eigener Commit)
Das Projekt heißt ab jetzt "One Humanity OS". "Raster-OS" war nur der Arbeitstitel.
- Produktname in Texten, Shell-Oberfläche, README und Doku: "One Humanity OS".
- Technischer Name (Pakete, Dienste, Verzeichnisse, Module): `onehumanity-os`.
- CLI-Werkzeug: `onectl`. Nicht die Abkürzung "ohos" verwenden (wird schon von OpenHarmony genutzt).
- Zustandsverzeichnis: `~/.local/state/onehumanity-os/`. Verschiebe vorhandene Zustandsdateien aus dem alten Verzeichnis einmalig dorthin.
- Benenne systemd-Dienste, Sway-Konfiguration, Makefile-Ziele und Skripte konsistent um. Suche danach im ganzen Repo nach alten Namen (`raster`, `Raster-OS`) und liste jeden verbleibenden Treffer mit Begründung auf.
- Den Namen des Repo-Ordners und eines Git-Remotes änderst du nicht ohne meine Bestätigung.
- Danach: `make test` und `make vm-test` müssen grün sein. Erst dann weiter.

## 1. Befehlsmodell (Basis für alles andere)
Jede Aktion im System ist ein Befehl mit Namen und Parametern. Tastatur, Shell und später Sprache lösen alle dieselben Befehle aus.
- Der Daemon hat eine Befehlsliste (Registry): Name, Beschreibung, Parameter-Schema, Funktion.
- Erste Befehle: `kachel.oeffnen(url)`, `kachel.schliessen()`, `kachel.verschieben(richtung)`, `layout.setzen(name, ausgabe)`, `raum.speichern(name)`, `raum.laden(name)`, `favorit.hinzufuegen()`, `favorit.oeffnen(nummer)`, `favorit.entfernen(nummer)`.
- Der Daemon prüft jeden Aufruf gegen das Schema. Unbekannte Befehle und ungültige Parameter lehnt er mit klarer Fehlermeldung ab.
- Zugriff: über die bestehende Shell-API (Token, Host- und Origin-Prüfung) und über den Unix-Socket. Das CLI-Werkzeug `onectl befehl <name> [parameter]` nutzt den Unix-Socket.
- Die Sway-Tastenkürzel rufen nur `onectl` auf. Keine Logik in der Sway-Konfiguration.
- Ein Endpunkt liefert die Liste aller Befehle mit Beschreibung. Die Namen sind kurz und gut sprechbar, damit später eine Sprachsteuerung sie nutzen kann. Sprachsteuerung baust du jetzt nicht.
- Dokumentiere alle Befehle in `docs/api.md` und alle Tastenkürzel in `docs/shortcuts.md`.

## 2. Favoriten und Tastenkürzel
- Ein Favorit ist entweder eine Kachel (URL + optional Feld im Raster) oder ein ganzer Arbeitsraum.
- Speicherung in `favoriten.json` im Zustandsverzeichnis. Der Daemon prüft die Datei gegen ein Schema beim Laden.
- Bedienung: Die Shell zeigt die Favoriten-Liste. Ein Knopf "Aktive Kachel merken" legt einen Favoriten an. Ein Stern im Kachelrahmen kommt erst mit dem eigenen Compositor, nicht jetzt.
- Tastenkürzel: Super + Shift + 1 bis 9 öffnet Favorit 1 bis 9. Ein Kürzel für "Aktive Kachel merken" wählst du selbst. Prüfe vorher alle Konflikte mit bestehenden Kürzeln (Super + Zahl = Arbeitsraum).
- Aktuelle URL: Der Nutzer navigiert in einer Kachel. Dann weicht die aktuelle URL von der Start-URL ab. Finde heraus, wie der Daemon die aktuelle URL einer Kachel sicher erfährt (z. B. lokale Steuerschnittstelle der Webview). Verboten ist ein Remote-Debugging-Port auf TCP. Gibt es keinen sicheren Weg: speichere die Start-URL und dokumentiere diese Grenze.

## 3. Letzten Zustand beim Start laden
- Der Daemon speichert den aktuellen Zustand bei jeder Änderung als Arbeitsraum "Zuletzt": Layouts, Kacheln, URLs, Ausgaben.
- Schreiben atomar (temporäre Datei, dann umbenennen). Mehrere Änderungen kurz hintereinander fasst der Daemon zusammen (höchstens einmal pro Sekunde schreiben).
- Beim Start lädt der Daemon "Zuletzt". Fehlt eine Ausgabe, gilt die bestehende Stapel-Regel.
- Sicherer Start: Ein Zähler zählt Starts. Läuft das System nach dem Start stabil (Shell geladen und z. B. 30 Sekunden ohne Absturz), setzt der Daemon den Zähler zurück. Scheitern zwei Starts nacheinander: Start mit leerem Raster und einem Hinweis in der Shell mit dem Knopf "Letzten Zustand trotzdem laden". Teste diesen Fall mit einer absichtlich fehlerhaften Kachel.
- Alle Zustandsdateien liegen nur in `~/.local/state/onehumanity-os/`. Das ist im MVP eine bewusste Ausnahme von "keine Nutzerdaten auf dem Gerät". Trage das in `docs/security.md` als offenen Punkt ein (später: Datendienst).

## 4. Vorlagen-Kachel mit Systemvariablen
Der Nutzer schreibt Text mit Platzhaltern. Das System ersetzt sie und aktualisiert sie automatisch. Beispiel:
`Es ist {zeit}. Akku: {akku}. Netz: {netz}. Raum: {arbeitsraum}`
- Feste Liste der Variablen (Whitelist, nur lesbar): `zeit`, `datum`, `akku`, `netz`, `arbeitsraum`, `layout`, `kacheln_anzahl`. Ist ein Wert nicht verfügbar (z. B. kein Akku in der VM), zeigt die Kachel "–". Geheime Werte (z. B. Token) kommen nie auf die Liste.
- Unbekannte Platzhalter bleiben als Text sichtbar und werden in der Shell als Fehler markiert.
- Die Kachel zeigt nur Text. Werte und Vorlagentext setzt sie mit `textContent`, nie als HTML. Kein Platz für Script-Injektion.
- Sicherheit: Die Vorlagen-Kachel bekommt keinen Zugriff auf die Befehls-API. Sie bekommt nur einen eigenen, rein lesenden Endpunkt für die Variablen. Dieser Endpunkt hat ein eigenes Token und dieselbe Host- und Origin-Prüfung. Teste: Eine normale Web-Kachel kann weder die Variablen noch die Befehls-API lesen.
- Bearbeiten in der Shell: ein Textfeld und die Liste der Variablen zum Anklicken. Mehr nicht.
- Aktualisierung: `zeit` jede Sekunde, alle anderen Werte alle 5 Sekunden.

## 5. Layout-Editor (nur Rechtecke)
- Jede Ausgabe hat ein Raster von 12 × 12 Einheiten. Ein Layout ist eine Liste von Rechtecken in ganzen Einheiten (x, y, Breite, Höhe).
- Die fünf Standard-Layouts beschreibst du im selben Format (z. B. Voll = 0, 0, 12, 12). Die Layout-Engine kennt dann nur noch ein Format.
- Regeln, die der Daemon prüft: Rechtecke liegen im Raster, überlappen nie, sind mindestens 2 × 2 Einheiten groß, höchstens 9 Felder pro Layout. Lücken sind erlaubt, die Shell zeigt dazu einen Hinweis.
- Editor in der Shell: Rechtecke auf dem 12 × 12-Raster aufziehen, löschen, Layout unter einem Namen speichern. Keine freien Pixelwerte, keine Formen außer Rechtecken.
- Wichtig: Sways Tiling kann nur Layouts abbilden, die durch fortlaufendes Teilen entstehen. Manche Rechteck-Anordnungen gehen damit nicht. Prüfe das. Wenn nötig: Kacheln als Floating-Fenster mit exakter Position, die nur der Daemon setzt. Der Nutzer kann sie dann nicht frei ziehen oder in der Größe ändern. Dokumentiere die gewählte Lösung.
- Eigene Layouts speichert der Daemon als JSON mit Schema-Prüfung. Unit-Tests für alle Prüfregeln.

## Nicht in diesem Auftrag
Sprachsteuerung und Diktat, Formen wie Stern (Masken), verschachtelte Arbeitsräume, Datendienst.

## Arbeitsweise
1. Schreibe zuerst einen kurzen Plan für diesen Auftrag in `PLAN.md` (eigener Abschnitt). Warte auf mein OK.
2. Kleine Commits mit klarer Nachricht.
3. Nach jedem Meilenstein: alle Tests ausführen (alte und neue). Melde kurz, was funktioniert, was nicht, und wo die Screenshots liegen.
4. Behaupte nie, dass etwas funktioniert, wenn du es nicht getestet hast. Kennzeichne Ungetestetes klar.
5. Aktualisiere am Ende `CLAUDE.md`, `docs/api.md`, `docs/shortcuts.md` und `docs/security.md`.

## Meilensteine
- E0 Umbenennung in "One Humanity OS" abgeschlossen. Keine alten Namen mehr (außer begründete Treffer). Tests grün.
- E1 Befehlsmodell mit Registry, Schema-Prüfung, `onectl`. Bestehende Funktionen laufen über Befehle. Tests grün.
- E2 Favoriten mit Shell-Liste und Tastenkürzeln. Ergebnis zur aktuellen URL dokumentiert.
- E3 Letzter Zustand beim Start, inklusive sicherem Start. Test mit fehlerhafter Kachel.
- E4 Vorlagen-Kachel mit Whitelist und Sicherheitstests.
- E5 Einheitliches Layout-Format (12 × 12) und Layout-Editor in der Shell. Entscheidung Tiling oder Floating dokumentiert.
- E6 Doku aktualisiert, Messwerte (RAM, Startzeit) erneut gemessen und mit dem MVP verglichen.
