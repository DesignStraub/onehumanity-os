# Auftrag: One Humanity OS – Erweiterung 2: Sicherheits-Basis, Popups, zentrale Suche, Einstellungen, Dateien

Voraussetzung: Erweiterung 1 (E0 bis E6) ist fertig und alle Tests sind grün. Prüfe das zuerst mit `make test` und `make vm-test`. Wenn etwas rot ist: halte an und melde es mir.

Lies zuerst `CLAUDE.md`, `PLAN.md`, `docs/api.md`, `docs/shortcuts.md` und `docs/security.md`. Alle Regeln dort gelten weiter: Schlank-Regel, Architekturregel, Sicherheitsregeln, Befehlsmodell. Jede neue Aktion ist ein Befehl in der Registry. Arbeite in kleinen, prüfbaren Schritten. Rate nicht. Wenn etwas unklar ist oder nicht geht: halte an, beschreibe das Problem und frag mich.

## 1. Sicherheits-Basis: keine Befehlszeile für Nutzer
- Zwei Profile in der VM-Einrichtung: `PROFILE=dev` (mit SSH, für Tests) und `PROFILE=user` (ohne SSH). Alle automatischen Tests laufen mit `dev`. Ein eigener Test prüft, dass im Profil `user` kein SSH-Dienst aktiv ist.
- Der Benutzer der Oberfläche hat kein sudo, kein Terminal und keinen Sway-Befehl, der ein Terminal oder beliebige Programme startet.
- Im Profil `user` gibt es keinen Konsolen-Login auf weiteren TTYs (getty deaktivieren). Im Profil `dev` bleibt er.
- Beschreibbar für den Nutzer sind nur drei Bereiche: Dateien (`~/Dateien/`), Zustand (`~/.local/state/onehumanity-os/`) und Cache. Diese Bereiche bekommen die Mount-Optionen `noexec`, `nosuid`, `nodev` (z. B. als eigene Mounts oder tmpfs). Teste: Ein Skript in `~/Dateien/` lässt sich nicht ausführen.
- Prüfe und dokumentiere in `docs/security.md`: Kacheln laufen als derselbe Unix-Benutzer wie Sway und der Daemon. Damit könnten sie theoretisch den Sway-IPC-Socket erreichen. Bewerte, ob Kacheln als eigener Benutzer laufen können, und was das kostet. Setze es nur um, wenn es mit vertretbarem Aufwand geht. Sonst: als offenen Punkt dokumentieren.

## 2. Netzsperre für Web-Kacheln
- Web-Kacheln dürfen nicht erreichen: 127.0.0.0/8, ::1, private Netze (10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16), Link-Local (169.254.0.0/16, fe80::/10), IPv6-ULA (fc00::/7).
- System-Kacheln (Shell, Suche, Einstellungen, Dateien, Vorlagen-Kachel) dürfen den Daemon auf 127.0.0.1 erreichen.
- Umsetzungsrichtung (prüfen): Web-Kacheln laufen in einer eigenen systemd-Slice. nftables filtert nach cgroup (`socket cgroupv2`). Wähle die schlankste Lösung, die zuverlässig funktioniert, und begründe sie.
- Achtung DNS: Der lokale DNS-Resolver läuft oft auf 127.0.0.53. Erlaube den Kacheln genau diesen Resolver-Port, sonst nichts auf Loopback. Teste die Namensauflösung in einer Kachel.
- Tests: Eine Web-Kachel lädt eine öffentliche Seite (geht). Eine Web-Kachel ruft die Daemon-API und eine private IP auf (scheitert). Die Shell erreicht den Daemon (geht).

## 3. Popups: Teilbereich der eigenen Kachel
Fenster überlagern sich nie. Auch Popups nicht.
- Öffnet eine Kachel ein Popup (z. B. `window.open`, Anmeldung, Zahlung) oder einen Dateiauswahl-Dialog, teilt der Daemon die Fläche der Kachel: Die Ansicht der Kachel wird kleiner, das Popup bekommt den Rest.
- Teilung entlang der längeren Seite: Kachel-Inhalt 60 %, Popup 40 %. Ist die Kachel zu klein für eine sinnvolle Teilung (Grenzwert festlegen und begründen, z. B. unter 640 × 480 Pixel), liegt das Popup als Reiter in der Kachel. Der Nutzer wechselt zwischen Inhalt und Popup.
- Höchstens ein Popup-Bereich pro Kachel. Weitere Popups dieser Kachel liegen als Reiter in diesem Bereich.
- Schließt das Popup, bekommt die Kachel ihre volle Fläche zurück.
- Zuordnung: Ermittle, wie der Daemon ein neues Fenster sicher seiner Kachel zuordnet (z. B. über Prozess-ID oder App-ID). Ist keine Zuordnung möglich: Zuordnung zur aktiven Kachel.
- Ein Popup wird nie eine eigene Kachel und belegt nie ein Feld im Raster.
- Anti-Phishing: Der Rahmen des Popup-Bereichs zeigt die Domain des Popups, sofern der Daemon sie sicher ermitteln kann. Wenn nicht: dokumentiere die Grenze.
- Prüfe zuerst, wie die gewählte Webview (cog oder Chromium) neue Fenster öffnet. Manche Webviews öffnen Popups im selben Fenster oder blockieren sie. Dokumentiere das Verhalten und passe die Lösung an.
- Tests: Testseite mit `window.open` und mit Datei-Upload. Prüfe Positionen mit `swaymsg -t get_tree` und mit Screenshot.

## 4. Zentrale Suche (keine sichtbare Suchleiste)
- Antippen der Super-Taste (ohne weitere Taste) öffnet die Suche. Prüfe, ob Sway das zuverlässig kann (z. B. `bindsym --release Super_L`). Wenn nicht: Super + Leertaste. Die Tab-Taste wird nicht belegt, weil Formulare und Barrierefreiheit Tab brauchen.
- Der Compositor fängt die Taste ab, nicht die Webseite. Keine Webseite kann die Suche öffnen oder vortäuschen.
- Die Suche ist eine System-Seite und erscheint als Ebene mittig über der aktiven Kachel. Escape oder Fokusverlust schließt sie sofort. Sie ist die einzige erlaubte Überlagerung.
- Quellen (alle lokal): Favoriten, offene Kacheln, Arbeitsräume, Befehle aus der Registry, Dateien (sobald Punkt 6 fertig ist). Reihenfolge: zuerst Treffer am Wortanfang, dann zuletzt Benutzte.
- Eine Eingabe, die eine URL ist, bietet "Öffnen" an. Erlaubt sind nur http und https, wie bisher.
- Websuche: ein Eintrag "Im Web suchen". Die Suchmaschine ist in den Einstellungen wählbar. Frag mich im Plan nach der Standard-Suchmaschine.
- Ziel: Enter ersetzt den Inhalt der aktiven Kachel. Shift + Enter öffnet im nächsten freien Feld.
- Tests: Suche öffnen, Favorit finden, in neuem Feld öffnen; Befehl über die Suche ausführen; ungültiges URL-Schema wird abgelehnt.

## 5. Einstellungen als System-Kachel
- Ein eigener, kleiner Einstellungs-Dienst führt Systemänderungen aus. Er läuft mit den nötigen Rechten, kennt nur feste Befehle und ist nur über einen Unix-Socket erreichbar. Nur der Daemon spricht mit ihm. Die Einstellungs-Kachel spricht nur mit dem Daemon.
- Bereiche und Befehle (nicht mehr):
  - WLAN: Netze auflisten, verbinden (SSID, Passwort), Netz vergessen.
  - Anzeige: Skalierung (100, 125, 150, 200 %), Anordnung der Monitore (links/rechts), Helligkeit wenn verfügbar. Auflösung und Bildwiederholrate wählt das System automatisch.
  - Energie: Profil (Sparen, Ausgeglichen, Leistung), Bildschirm aus nach X Minuten, Neustart, Ausschalten.
  - Ton: Lautstärke, Ausgabegerät.
  - Websuche: Wahl der Suchmaschine.
- Backends: Wähle jeweils die schlankste verbreitete Lösung und begründe sie (z. B. iwd statt NetworkManager, wenn passend).
- WLAN-Passwort: nie in Logs, nie im Zustand des Daemons, nie als Programm-Argument (Argumente sind für andere Prozesse lesbar). Übergabe nur über stdin oder eine API des Backends.
- Nicht verfügbare Funktionen (z. B. WLAN oder Helligkeit in der VM) zeigt die Kachel als "nicht verfügbar". Teste die Logik dafür mit einem Test-Backend. Markiere klar, was auf echter Hardware ungetestet ist.
- Web-Kacheln können die Einstellungen nie öffnen oder steuern.

## 6. Dateien als System-Kachel
- Wurzel: `~/Dateien/`. Darin nur eine Ebene von Ordnern (Projekte) und der feste Ordner "Eingang".
- Downloads aller Kacheln und Dateiauswahl-Dialoge zeigen standardmäßig auf "Eingang".
- Anzeige: Name ohne Endung, Typ als Symbol, Datum. Keine Systempfade, keine versteckten Dateien.
- Aktionen: suchen, sortieren nach Datum, umbenennen, in Projekt verschieben, löschen in einen Papierkorb (endgültig löschen nach 30 Tagen), "Öffnen mit" in einer Kachel. Vorschau für Bilder, PDF und Text.
- Sicherheit: Der Daemon prüft jeden Namen und Pfad. Keine `/`, kein `..`, keine Steuerzeichen. Jeder aufgelöste Pfad muss innerhalb von `~/Dateien/` liegen (Schutz gegen Path Traversal und Symlinks). Tests dafür sind Pflicht.
- Web-Kacheln greifen nie direkt auf Dateien zu. Sie bekommen eine Datei nur über den Dateiauswahl-Dialog, den der Nutzer bedient.
- Die Suche (Punkt 4) findet ab jetzt auch Dateien.

## Nicht in diesem Auftrag
Sprachsteuerung und Diktat, Formen wie Stern, Datendienst, eigenes Image (Yocto/Buildroot), eigener Compositor.

## Arbeitsweise
1. Schreibe zuerst einen kurzen Plan für diesen Auftrag in `PLAN.md` (eigener Abschnitt). Nenne darin offene Fragen an mich (mindestens: Standard-Suchmaschine). Warte auf mein OK.
2. Kleine Commits mit klarer Nachricht.
3. Nach jedem Meilenstein: alle Tests ausführen (alte und neue). Melde kurz, was funktioniert, was nicht, und wo die Screenshots liegen.
4. Behaupte nie, dass etwas funktioniert, wenn du es nicht getestet hast. Kennzeichne Ungetestetes klar, besonders alles, was echte Hardware braucht.
5. Aktualisiere am Ende `CLAUDE.md`, `docs/api.md`, `docs/shortcuts.md` und `docs/security.md`.

## Meilensteine
- F1 Profile dev/user, kein Terminal, kein getty im user-Profil, noexec-Mounts. Tests grün.
- F2 Netzsperre für Web-Kacheln inklusive DNS-Ausnahme. Sicherheitstests grün.
- F3 Popup-Regel mit Teilbereich und Reiter-Fallback. Verhalten der Webview dokumentiert.
- F4 Zentrale Suche mit Super-Taste.
- F5 Einstellungs-Dienst und Einstellungs-Kachel.
- F6 Dateien-Kachel mit Pfad-Sicherheitstests. Suche findet Dateien.
- F7 Doku aktualisiert. Messwerte (RAM, Startzeit) erneut gemessen und mit Erweiterung 1 verglichen. Offene Sicherheitspunkte aktualisiert.
