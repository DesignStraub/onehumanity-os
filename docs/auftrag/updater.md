# Auftrag: One Humanity OS – Ergänzung Updater (System, Webview, Debian, Apps) mit Changelog

Voraussetzung: Erweiterung 2 inklusive App-Store ist fertig (Einstellungs-Kachel, App-Updates, Befehlsmodell). Prüfe zuerst mit `make test` und `make vm-test`, dass alles grün ist.

Alle Regeln aus `CLAUDE.md` und `docs/security.md` gelten weiter: Schlank-Regel, Architekturregel, Sicherheitsregeln, Befehlsmodell. Arbeite in kleinen, prüfbaren Schritten. Rate nicht. Wenn etwas unklar ist oder nicht geht: halte an, beschreibe das Problem und frag mich.

## Grundsatz
Sicherheit läuft still und automatisch. Neue Funktionen bekommen genau einen kurzen Hinweis. Große Sprünge entscheidet der Nutzer. Das System zwingt nie zu einem Neustart.

## 1. Vier Update-Arten
1. Sicherheit (Debian-Sicherheitsupdates inklusive Webview-Engine): automatisch im Hintergrund mit Debians eigenem Werkzeug (unattended-upgrades oder schlanker gleichwertiger Weg, begründen). Nur Sicherheits- und Stabil-Quellen. Aktiv nach dem nächsten Neustart. Kein Hinweis, nur ein Eintrag im Verlauf.
2. System (eigener OS-Code und Debian-Punkt-Updates): automatisch laden und vorbereiten. Aktiv nach dem nächsten Neustart. Danach einmal der Hinweis "Was ist neu?".
3. Apps (App-Store): Logik aus Erweiterung 2 bleibt (Nutzer bestätigt). Neu: Updates werden gesammelt und höchstens einmal pro Woche gebündelt angeboten.
4. Großer Sprung (neue Debian-Hauptversion): nie automatisch. Nur ein einmaliges Angebot in der Inbox, der Nutzer wählt den Zeitpunkt. In diesem Auftrag nur das Angebot und die Prüfung bauen, nicht das Upgrade selbst.

## 2. Updates für den eigenen OS-Code (kleines A/B für unsere Schicht)
- Jede Version liegt in einem eigenen Ordner (z. B. `/opt/onehumanity-os/versionen/<version>/`). Ein Verweis (`aktuell`) zeigt auf die aktive Version. Der Wechsel passiert atomar beim Start.
- Die vorherige Version bleibt erhalten. Startet die neue Version nicht stabil (Logik des sicheren Starts aus Erweiterung 1), schaltet das System automatisch auf die vorherige Version zurück und notiert das im Verlauf.
- Update-Pakete sind signiert. Das System prüft die Signatur mit einem fest eingebauten öffentlichen Schlüssel, bevor es irgendetwas entpackt. Wähle ein schlankes, in Debian verfügbares Werkzeug (z. B. minisign oder signify) und begründe die Wahl. Ohne gültige Signatur keine Installation.
- Der private Schlüssel kommt nie ins Repo. Dokumentiere in `docs/security.md`, wie Releases signiert werden und wo der Schlüssel liegen soll.
- Quelle: Releases eines festgelegten GitHub-Repos. Frag mich im Plan nach dem Repo.
- Ein Paket enthält ein Changelog in einfacher Sprache: höchstens drei kurze Punkte für Nutzer, darunter optional Details.

## 3. Hinweise ohne Spam
- Nach einem aktiven System-Update erscheint beim ersten Start einmal ein kleiner Hinweis am unteren Rand: "One Humanity OS wurde aktualisiert. Was ist neu?" Er verschwindet nach 8 Sekunden. Klick öffnet den Changelog. Für diese Version erscheint er nie wieder.
- Der Hinweis ist eine System-Ebene, keine Kachel, und belegt kein Feld im Raster. Er ist neben der Suche die einzige weitere erlaubte Überlagerung. Er nimmt nie den Fokus.
- Der Changelog liegt dauerhaft in der Inbox und in den Einstellungen unter "Updates".
- Ruhige Momente: Kein Hinweis, solange eine Kachel Video abspielt oder Kamera oder Mikrofon nutzt. Der Hinweis wartet, bis das vorbei ist.
- Sicherheitsupdates, die länger als 7 Tage auf einen Neustart warten: ein ruhiger Dauerhinweis in der Inbox ("Neustart empfohlen"), keine Meldung über Kacheln.
- Große Downloads warten im Akkubetrieb unter 30 % Akku.

## 4. Einstellungen: Bereich "Updates"
- Anzeige: aktuelle Version, letzte Prüfung, ausstehende Updates je Art, Neustart nötig ja/nein.
- Verlauf: alle installierten Updates mit Datum und Changelog, inklusive automatischer Rücksprünge.
- Knöpfe: "Jetzt prüfen", "Alle App-Updates installieren", "Zur vorherigen Version zurück" (nur eigener OS-Code).
- Option "App-Updates automatisch installieren": Standard aus.
- Kanal: im Profil `user` nur "Stabil". Im Profil `dev` zusätzlich "Vorschau".
- Neue Befehle in der Registry: `update.pruefen()`, `update.verlauf()`, `update.zuruecksetzen()`, `update.apps_installieren()`.

## 5. Prüfintervall und Netz
- Prüfung nach dem Start (mit Verzögerung, z. B. 5 Minuten) und danach alle 6 Stunden.
- Der Updater darf nur die nötigen Hosts erreichen (Debian-Spiegel, GitHub-API und Release-Downloads). Ermittle sie, dokumentiere sie, erlaube nur diese.
- Fehler beim Prüfen oder Laden (kein Netz, Limit) erzeugen keinen Hinweis für den Nutzer, nur einen Eintrag im Verlauf und einen neuen Versuch später.

## 6. Tests
- Update des eigenen Codes mit gültiger Signatur: installiert, nach Neustart aktiv, Hinweis erscheint genau einmal.
- Paket mit ungültiger oder fehlender Signatur: abgelehnt, nichts entpackt.
- Neue Version mit absichtlichem Startfehler: automatischer Rücksprung auf die vorherige Version.
- Hinweis wird zurückgehalten, solange eine Testkachel Ton abspielt.
- App-Updates werden gebündelt und höchstens einmal pro Woche angeboten (Zeit im Test simulieren).
- Sicherheitsupdate-Konfiguration: nur erlaubte Quellen aktiv.
- Markiere klar, was in der VM nicht realistisch testbar ist.

## Nicht in diesem Auftrag
Upgrade auf eine neue Debian-Hauptversion (nur Angebot und Prüfung), A/B-Partitionen für das ganze System (kommt mit dem eigenen Image), eigener Update-Server.

## Arbeitsweise
1. Schreibe zuerst einen kurzen Plan in `PLAN.md` (eigener Abschnitt). Nenne offene Fragen an mich (mindestens: Repo für System-Releases, Ort des Signaturschlüssels). Warte auf mein OK.
2. Kleine Commits mit klarer Nachricht.
3. Nach jedem Schritt: alle Tests ausführen (alte und neue). Melde kurz, was funktioniert und was nicht.
4. Behaupte nie, dass etwas funktioniert, wenn du es nicht getestet hast. Kennzeichne Ungetestetes klar.
5. Aktualisiere am Ende `CLAUDE.md`, `docs/api.md` und `docs/security.md`.
