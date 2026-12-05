# Auftrag: One Humanity OS – Erweiterung 3: Anzeige-Baukasten (Vorlagen, eigene Ansichten, Systemwerte, Stile)

Voraussetzung: Erweiterung 2 inklusive App-Store ist fertig und alle Tests sind grün. Prüfe das zuerst mit `make test` und `make vm-test`. Wenn etwas rot ist: halte an und melde es mir.

Lies zuerst `CLAUDE.md`, `PLAN.md`, `docs/api.md`, `docs/shortcuts.md` und `docs/security.md`. Alle Regeln dort gelten weiter: Schlank-Regel, Architekturregel, Sicherheitsregeln, Befehlsmodell, Netzsperre. Arbeite in kleinen, prüfbaren Schritten. Rate nicht. Wenn etwas unklar ist oder nicht geht: halte an, beschreibe das Problem und frag mich.

## Ziel
Der Nutzer stellt sich Anzeigen zusammen, z. B. Uhr, Akku, Auslastung. Er wählt eine Vorlage oder baut selbst auf einem Raster. Die Anzeigen sehen minimalistisch und stilvoll aus. Die Vorlagen-Kachel aus Erweiterung 1 bleibt bestehen. Der Baukasten nutzt ihren Variablen-Endpunkt und ihre Platzhalter-Logik.

## Grundregel Sicherheit: Ansichten sind Daten, kein Code
- Eine Ansicht ist eine JSON-Beschreibung: Name, Stil, Bausteine mit Typ, Position und Parametern. Der Nutzer schreibt kein JavaScript und kein CSS.
- Der Daemon prüft jede Ansicht gegen ein Schema, bevor er sie speichert oder lädt. Unbekannte Baustein-Typen, unbekannte Parameter und zu lange Texte lehnt er ab.
- Alle Texte setzt die Anzeige mit `textContent`, nie als HTML.
- Die Anzeige-Kachel hat nur lesenden Zugriff auf den Variablen-Endpunkt. Kein Zugriff auf die Befehls-API.
- Wer eigene Logik braucht, baut eine App für den App-Store. Das gehört nicht in diesen Auftrag.

## 1. Datenmodell
- Jede Ansicht hat ein Raster von 12 × 12 Einheiten (wie der Layout-Editor).
- Baustein: `typ`, `x`, `y`, `breite`, `hoehe` (ganze Einheiten), `parameter` (je nach Typ).
- Prüfregeln: Bausteine liegen im Raster, überlappen nie, sind mindestens 1 × 1 Einheit groß, höchstens 24 Bausteine pro Ansicht, Texte höchstens 200 Zeichen.
- Speicherung im Zustandsverzeichnis als JSON. Export und Import einer Ansicht als Datei über die Dateien-Kachel, mit derselben Schema-Prüfung.
- Unit-Tests für alle Prüfregeln.

## 2. Bausteine (nicht mehr als diese)
- `text`: Text mit Platzhaltern (Logik aus Erweiterung 1).
- `uhr`: digital oder analog, Sekunden an/aus.
- `datum`: Format wählbar aus einer festen Liste.
- `wert`: eine Variable als Zahl, mit Beschriftung und Einheit.
- `balken`: eine Variable als waagerechter Balken (0 bis 100 %).
- `ring`: eine Variable als Ring (0 bis 100 %).
Ist ein Wert nicht verfügbar, zeigt der Baustein "–" und keinen falschen Wert.

## 3. Variablen erweitern
- Neue Variablen auf der Whitelist (nur lesbar): `cpu_last` (%), `ram_last` (%), `temperatur` (°C, wenn verfügbar), `laufzeit` (seit Start), `speicher_frei` (freier Platz für Dateien, %).
- Bestehende Variablen bleiben: `zeit`, `datum`, `akku`, `netz`, `arbeitsraum`, `layout`, `kacheln_anzahl`.
- Werte nur aus `/proc` und `/sys` mit der Python-Standardbibliothek. Keine neuen Abhängigkeiten.
- Aktualisierung je Variable sinnvoll festlegen (z. B. Zeit jede Sekunde, Auslastung alle 2 Sekunden, Speicher alle 60 Sekunden) und dokumentieren.
- Die Anzeige pausiert ihre Aktualisierung, wenn sie nicht sichtbar ist (`document.visibilityState`). Das spart CPU auf schwacher Hardware.

## 4. Stile
- Ein Stil ist ein Satz CSS-Variablen: Farben, Schrift, Schriftgrößen, Abstände, Ecken, Linienstärke. Kein Stil enthält JavaScript.
- Startstile: "Minimal hell", "Minimal dunkel", "Mono", "Warm".
- Zusätzlich ein Stil "One Humanity". Frag mich im Plan nach den Farben. Bis zur Antwort: Platzhalter-Farben, klar als solche markiert.
- Schriften: nur Systemschriften oder eine lokal mitgelieferte Schrift mit freier Lizenz. Kein Nachladen von fremden Quellen.
- Automatischer Test: Jeder Stil erfüllt für Text mindestens das Kontrastverhältnis 4,5:1 (WCAG AA).
- Stile aus dem App-Store sind nicht Teil dieses Auftrags. Bereite das Format aber so vor, dass ein Stil später als reine CSS-Datei mit Schema-Prüfung installierbar ist.

## 5. Technik der Anzeige
- Bausteine als schlanke Web Components ohne Framework und ohne Build-Schritt.
- Dieselben Komponenten nutzen die Anzeige-Kachel und die Vorschau im Editor.
- Eine einzige Aktualisierungsschleife pro Anzeige, keine eigenen Timer pro Baustein.
- Miss den CPU- und RAM-Verbrauch einer Anzeige mit allen Bausteinen in der VM und dokumentiere ihn.

## 6. Vorlagen
- Mitgelieferte Vorlagen als JSON-Dateien: "Uhr groß", "Systemstatus" (Auslastung, RAM, Temperatur, Akku), "Uhr + Status", "Ruhebildschirm".
- Jede Vorlage funktioniert mit jedem Stil. Mache für jede Kombination aus Vorlage und Stil einen Screenshot nach `artifacts/`.

## 7. Baukasten-Kachel (System-Kachel)
- Start: Vorlage wählen oder leere Ansicht.
- Bauen: Rechteck auf dem 12 × 12-Raster aufziehen, Baustein-Typ wählen, Parameter in einem kleinen Formular setzen (z. B. Variable, Beschriftung). Verschieben und Löschen. Stil wählen.
- Live-Vorschau während der Bearbeitung.
- Speichern unter einem Namen. Ungültige Ansichten lassen sich nicht speichern, die Kachel zeigt den Grund.
- Bedienbar mit Maus und Tastatur.

## 8. Ruhebildschirm
- Ist auf einer Ausgabe keine Kachel offen, zeigt das System dort eine gewählte Ansicht.
- Die Wahl der Ansicht liegt in den Einstellungen (neuer Punkt "Ruhebildschirm").

## 9. Befehle und Suche
- Neue Befehle in der Registry: `anzeige.oeffnen(name)`, `anzeige.speichern(name)`, `anzeige.entfernen(name)`, `anzeige.stil_setzen(name, stil)`, `ruhebildschirm.setzen(name)`.
- Die zentrale Suche findet gespeicherte Ansichten und Vorlagen.
- Ansichten können Favoriten sein.

## Tests (zusätzlich zu den genannten)
- Ansicht mit überlappenden Bausteinen, unbekanntem Typ und zu langem Text wird abgelehnt.
- Text mit Script-Code wird nur als Text angezeigt.
- Nicht verfügbare Variable zeigt "–".
- Anzeige pausiert, wenn unsichtbar (CPU-Messung vorher/nachher).
- Import einer manipulierten JSON-Datei wird abgelehnt.

## Nicht in diesem Auftrag
Eigenes JavaScript oder CSS durch Nutzer, Stile aus dem App-Store, Bausteine mit Netzdaten (z. B. Wetter), Sprachsteuerung.

## Arbeitsweise
1. Schreibe zuerst einen kurzen Plan in `PLAN.md` (eigener Abschnitt). Nenne offene Fragen an mich (mindestens: Farben für den Stil "One Humanity"). Warte auf mein OK.
2. Kleine Commits mit klarer Nachricht.
3. Nach jedem Meilenstein: alle Tests ausführen (alte und neue). Melde kurz, was funktioniert, was nicht, und wo die Screenshots liegen.
4. Behaupte nie, dass etwas funktioniert, wenn du es nicht getestet hast. Kennzeichne Ungetestetes klar, besonders Werte, die echte Hardware brauchen (Akku, Temperatur).
5. Aktualisiere am Ende `CLAUDE.md`, `docs/api.md`, `docs/shortcuts.md` und `docs/security.md`.

## Meilensteine
- G1 Datenmodell mit Schema-Prüfung und Unit-Tests. Neue Variablen im Endpunkt.
- G2 Bausteine als Web Components mit einer Aktualisierungsschleife. Pause bei Unsichtbarkeit.
- G3 Stile mit Kontrast-Test. Stil "One Humanity" vorbereitet.
- G4 Vorlagen mit Screenshots aller Kombinationen.
- G5 Baukasten-Kachel mit Live-Vorschau, Export und Import.
- G6 Ruhebildschirm, Befehle, Suche, Favoriten.
- G7 Doku aktualisiert. Verbrauch der Anzeige gemessen. Offene Punkte in `docs/security.md` aktualisiert.
