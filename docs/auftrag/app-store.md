# Ergänzung: Freier App-Store – installierbare Web-Apps aus GitHub

Voraussetzung: Erweiterung 2 ist bekannt. Wenn du Erweiterung 2 noch bearbeitest: baue diesen Punkt als Meilenstein F7 nach F6 ein und verschiebe die Doku auf F8. Wenn Erweiterung 2 fertig ist: prüfe zuerst mit `make test` und `make vm-test`, dass alles grün ist.

Alle Regeln aus `CLAUDE.md` und `docs/security.md` gelten weiter: Schlank-Regel, Architekturregel, Sicherheitsregeln, Befehlsmodell, Netzsperre für Web-Kacheln. Arbeite in kleinen, prüfbaren Schritten. Rate nicht. Wenn etwas unklar ist oder nicht geht: halte an, beschreibe das Problem und frag mich.

## A. Regeln für die Installation (verbindlich)
- Installierbar sind nur statische Web-Apps (HTML, CSS, JavaScript, Assets). Apps, die einen eigenen Server-Prozess auf dem Gerät brauchen (Node.js, Python usw.), werden abgelehnt. Die Shell erklärt das kurz.
- Quelle: fertige Release-Pakete aus GitHub Releases. Kein `npm install`, kein Build und kein Ausführen von Skripten auf dem Gerät.
- Jede Installation ist an ein Release (Tag) und eine Prüfsumme (SHA-256) gebunden. Der Daemon prüft die Prüfsumme vor dem Entpacken.
- Sicheres Entpacken: keine absoluten Pfade, kein `..`, keine Symlinks, Größenlimit pro Paket (Wert festlegen und begründen). Tests für bösartige Archive sind Pflicht.
- Manifest: Jede App braucht eine Datei `onehumanity.json` mit Name, Symbol, Version und der Liste erlaubter Domains. Daraus setzt das System eine strenge Content-Security-Policy (`connect-src` usw.). Ohne gültiges Manifest keine Installation.
- Vor der Installation zeigt die Shell: Quelle (Repo, Release), erlaubte Domains, Warnung bei unbekannter Quelle. Der Nutzer bestätigt.
- Jede App hat einen eigenen Origin. Apps können gegenseitig keine gespeicherten Daten lesen. Teste das.
- Installierte Apps sind Web-Kacheln: gleiche Sandbox, gleiche Netzsperre, kein Zugriff auf die Daemon-API.
- Auslieferung: Prüfe zuerst, ob die gewählte Webview ein eigenes URL-Schema für lokale App-Dateien unterstützt. Wenn ja: diesen Weg nehmen. Wenn nein: eigener, rein statischer App-Server auf festem Port. Die Netzsperre für Web-Kacheln erlaubt genau diesen Port, nie die Daemon-API. Dokumentiere die Entscheidung.
- Updates: Das System prüft neue Releases und bietet sie an. Der Nutzer bestätigt. Die vorherige Version bleibt für ein Zurück erhalten.
- Neue Befehle in der Registry: `app.installieren(repo, release)`, `app.aktualisieren(name)`, `app.zuruecksetzen(name)`, `app.entfernen(name)`. Installierte Apps erscheinen in der zentralen Suche.
- App-Daten (z. B. localStorage) liegen auf dem Gerät. Trage das in `docs/security.md` als offenen Punkt ein (später: Datendienst).

## B. Store-Kachel (System-Kachel)
- Eine eigene System-Kachel "App-Store" sucht passende Repos über die GitHub-REST-API (Endpunkt `search/repositories`). Keine eigene Suchmaschine, kein Crawler.
- Standard-Suche: nur Repos mit dem Topic `onehumanity-app`. Prüfe, dass der Qualifier `topic:` in der API funktioniert. Wenn nicht: melde es mir mit einem Alternativvorschlag.
- Zusätzlich ein Feld "Repo-Adresse direkt eingeben" (Format `besitzer/repo` oder GitHub-URL) für Repos ohne Topic. Diese bekommen die Warnung "unbekannte Quelle".
- Nur der Daemon spricht mit GitHub. Die Store-Seite spricht nur mit dem Daemon. So bleibt die Content-Security-Policy der System-Seiten streng (keine fremden Quellen).
- Netz: Der Daemon darf nur die nötigen GitHub-Hosts erreichen (API und Release-Downloads; Downloads leiten oft auf einen anderen Host um). Ermittle die Hosts, dokumentiere sie, erlaube nur diese.
- Anzeige pro Treffer: Name, Kurzbeschreibung, Sterne, letzte Aktualisierung, Lizenz, ob ein Release vorhanden ist, ob ein gültiges Manifest vorhanden ist. Ein Knopf "Installieren" erscheint nur, wenn Release und Manifest gültig sind.
- Alle Daten von GitHub sind nicht vertrauenswürdig. Die Kachel setzt sie nur mit `textContent`, nie als HTML. READMEs werden in diesem Auftrag nicht dargestellt (Risiko durch HTML in Markdown).
- Abfrage-Limits: GitHub erlaubt ohne Anmeldung nur wenige Suchanfragen pro Minute. Suche erst bei Enter oder nach einer Pause beim Tippen (z. B. 500 ms). Der Daemon speichert Ergebnisse zwischen (z. B. 10 Minuten). Bei Limit-Fehlern (403/429) zeigt die Kachel eine klare Meldung mit Wartezeit. Keine GitHub-Anmeldung in diesem Auftrag.
- Neue Befehle in der Registry: `store.suchen(text)`, `store.details(repo)`. Die zentrale Suche bietet "Im App-Store suchen" an.
- Tests: Suche mit Test-Antworten der API (ohne echtes Netz), Limit-Fehler, Repo ohne Manifest (kein Installieren-Knopf), Repo mit Script-Code in der Beschreibung (wird als Text gezeigt).

## Arbeitsweise
1. Schreibe zuerst einen kurzen Plan in `PLAN.md` (eigener Abschnitt). Nenne offene Fragen an mich (mindestens: Größenlimit für App-Pakete). Warte auf mein OK.
2. Kleine Commits mit klarer Nachricht.
3. Nach jedem Schritt: alle Tests ausführen (alte und neue). Melde kurz, was funktioniert und was nicht.
4. Behaupte nie, dass etwas funktioniert, wenn du es nicht getestet hast. Kennzeichne Ungetestetes klar.
5. Aktualisiere am Ende `CLAUDE.md`, `docs/api.md` und `docs/security.md`.
