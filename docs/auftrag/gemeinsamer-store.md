# Ergänzung: Gemeinsamer App-Store für Web-Apps und Desktop-Programme

Voraussetzung: App-Store (Erweiterung 2) und Sandbox-Runner (S1 bis S6) sind fertig. Prüfe zuerst mit `make test` und `make vm-test`, dass alles grün ist. Alle Regeln aus `CLAUDE.md` und `docs/security.md` gelten weiter. Rate nicht. Wenn etwas unklar ist: halte an und frag mich.

## 1. Gemeinsame Suche
- Die Store-Kachel hat ein Suchfeld für beide Quellen (GitHub-Web-Apps und Flathub-Programme). Der Daemon fragt beide Quellen ab und führt die Ergebnisse zu einer Liste zusammen.
- Ist die Option "Desktop-Programme (Sandbox)" aus, erscheinen nur Web-Apps. Ein dezenter Hinweis zeigt, dass es weitere Treffer als Desktop-Programm gibt und wo man die Option einschaltet.
- Fällt eine Quelle aus (kein Netz, Limit), zeigt die Liste die Treffer der anderen Quelle und einen kurzen Hinweis.

## 2. Kennzeichnung
- Jeder Treffer zeigt ein Etikett: "Web-App" oder "Desktop-Programm (Sandbox)".
- Dazu in einfacher Sprache: Quelle (GitHub-Repo oder Flathub), Netzzugriff ja/nein, Dateizugriff nur über Auswahl-Dialog, unbekannte Quelle ja/nein.
- Die Detailansicht nutzt für beide Arten dasselbe Layout, damit der Nutzer nur eine Ansicht lernen muss.

## 3. Reihenfolge
- Bei ähnlicher Relevanz stehen Web-Apps vor Desktop-Programmen.
- Lege die Regel für "ähnliche Relevanz" einfach und nachvollziehbar fest und dokumentiere sie.

## 4. Installierte Programme
- Eine gemeinsame Liste "Installiert" für beide Arten, mit Etikett, Version, Update verfügbar ja/nein, Entfernen.
- Die zentrale Suche findet beide Arten wie bisher.

## 5. Befehle
- `store.suchen(text)` liefert ab jetzt beide Quellen. Bestehende Befehle bleiben kompatibel.
- Neuer Befehl: `store.installiert()`.

## 6. Tests
- Zusammenführen mit Test-Antworten beider Quellen (ohne echtes Netz).
- Ausfall einer Quelle.
- Option aus: keine Desktop-Programme in der Liste, Hinweis sichtbar.
- Reihenfolge Web-App vor Desktop-Programm bei gleicher Relevanz.
- Daten beider Quellen werden nur mit `textContent` angezeigt.

## Arbeitsweise
Plan zuerst in `PLAN.md`, warte auf mein OK. Kleine Commits. Nach jedem Schritt alle Tests. Ungetestetes klar kennzeichnen. Am Ende `CLAUDE.md`, `docs/api.md` und `docs/security.md` aktualisieren.
