# Auftrag: One Humanity OS – Sandbox-Runner für Desktop-Programme (Flatpak)

Voraussetzung: Erweiterung 2 inklusive App-Store ist fertig. Der Updater sollte fertig sein. Prüfe zuerst mit `make test` und `make vm-test`, dass alles grün ist.

Alle Regeln aus `CLAUDE.md` und `docs/security.md` gelten weiter: Schlank-Regel, Architekturregel, Sicherheitsregeln, Befehlsmodell. Arbeite in kleinen, prüfbaren Schritten. Rate nicht. Wenn etwas unklar ist oder nicht geht: halte an, beschreibe das Problem und frag mich.

## Ziel
Programme, die es nicht als Web-App gibt (z. B. GIMP, Inkscape, LibreOffice), laufen in einer Sandbox. Ihr Fenster ist eine Kachel im Raster. Grundlage ist Flatpak mit sehr strengen Rechten. Die Funktion ist eine Option, die der Nutzer bewusst einschaltet.

## Bewusste Ausnahme vom Konzept
Bisher zeigt das System nur Webviews. Flatpak-Programme zeigen ihr eigenes Wayland-Fenster. Grund: Streaming über eine Webview kostet viel CPU und ist träge. Der Compositor behandelt das Fenster genau wie eine Kachel: festes Feld, keine Überlagerung, Popups und Dialoge im Teilbereich. Dokumentiere diese Ausnahme in `docs/security.md` und im README.

## 1. Einschalten
- Neuer Punkt in den Einstellungen: "Desktop-Programme (Sandbox)". Standard: aus.
- Beim Einschalten erklärt die Kachel kurz: mehr Speicherplatz, mehr RAM, etwas mehr Angriffsfläche. Der Nutzer bestätigt.
- Solange die Option aus ist, ist Flatpak nicht aktiv und kein Programm installierbar.

## 2. Installation und Verwaltung
- Flatpak aus den Debian-Paketen. Quelle für Programme: Flathub (arm64 und amd64).
- Installation systemweit, verwaltet nur über einen kleinen privilegierten Helfer, den der Daemon aufruft. Der Nutzer hat weiterhin kein Terminal und keinen direkten Zugriff auf das Flatpak-Werkzeug.
- Prüfe, dass Flatpak mit den `noexec`-Mounts der Nutzerbereiche funktioniert. Programme liegen in Systempfaden, nicht in Nutzerbereichen.
- Neue Befehle in der Registry: `programm.installieren(id)`, `programm.entfernen(id)`, `programm.oeffnen(id)`, `programm.rechte(id)`, `programm.netz_erlauben(id, an_aus)`.
- Updates laufen über den Updater als App-Updates (gebündelt, Nutzer bestätigt).

## 3. Strenge Rechte (verbindlich)
Globale Überschreibungen für alle Flatpak-Programme, unabhängig davon, was das Programm anfordert:
- Kein Zugriff auf Home, Host-Dateisystem oder andere Ordner. Dateien nur über den Dateiauswahl-Dialog (Portal).
- Kein Netz. Netz nur pro Programm nach Zustimmung des Nutzers.
- Kein X11 und kein X11-Fallback. Nur Wayland. Programme, die nur X11 können, werden nicht unterstützt. Die Kachel erklärt das.
- Keine Geräte, außer GPU-Zugriff für flüssige Darstellung. Prüfe, welche Geräte für die GPU nötig sind, und erlaube nur diese.
- Kein Zugriff auf den Session-Bus außer den nötigen Portals. Prüfe und dokumentiere die genaue Liste.
- Prüfe die genaue Syntax der Flatpak-Überschreibungen in der installierten Version. Rate sie nicht.
- Vor der Installation zeigt die Kachel: angeforderte Rechte des Programms und was das System davon überschreibt.

## 4. Dateien
- Portals: xdg-desktop-portal mit einem Backend, das unter Sway einen Dateiauswahl-Dialog anbietet (prüfen, welches Backend dafür nötig ist; nur das Nötigste installieren).
- Der Dateiauswahl-Dialog zeigt standardmäßig auf `~/Dateien/` und "Eingang".
- Der Dialog ist ein Popup und folgt der Teilbereich-Regel aus Erweiterung 2.
- Programm-eigene Daten (Einstellungen der Programme) liegen im vorgesehenen Flatpak-Datenordner. Dokumentiere, dass das Nutzerdaten auf dem Gerät sind (offener Punkt, später Datendienst).

## 5. Darstellung als Kachel
- Der Daemon erkennt Fenster von Flatpak-Programmen (über App-ID) und setzt sie wie jede Kachel in ein Feld des Rasters.
- Das Programm kann sein Fenster nicht frei verschieben, nicht vergrößern und nicht über andere Kacheln legen.
- Weitere Fenster des Programms (Dialoge, Werkzeugpaletten) liegen im Teilbereich der Kachel oder als Reiter (Regel aus Erweiterung 2).
- Favoriten, Arbeitsräume, Suche und letzter Zustand funktionieren auch mit Programm-Kacheln.

## 6. Ressourcen-Grenzen
- Jedes Programm läuft in einem eigenen systemd-Scope mit Grenzen für RAM und CPU (Werte für einen Pi 5 mit 8 GB festlegen und begründen).
- Stromsparen: Programme in nicht sichtbaren Arbeitsräumen werden eingefroren wie Web-Kacheln (gleiche Ausnahmen für Ton und Video).

## 7. Programme finden
- Die Store-Kachel bekommt einen zweiten Bereich "Desktop-Programme", sichtbar nur, wenn die Option an ist.
- Suche über die offizielle Flathub-API. Prüfe den aktuellen Endpunkt und seine Limits. Nur der Daemon spricht mit Flathub.
- Anzeige pro Treffer: Name, Kurzbeschreibung, Größe, ob arm64 unterstützt wird, ob Wayland unterstützt wird, angeforderte Rechte. Daten von Flathub nur mit `textContent` anzeigen.
- Die zentrale Suche findet installierte Programme.

## 8. Tests
- Installation eines kleinen Flathub-Programms in der VM (Profil `dev`).
- Sandbox-Tests: Das Programm kann `~/Dateien/` ohne Dialog nicht lesen. Ohne Zustimmung hat es kein Netz. Es gibt keinen X11-Socket im Programm.
- Fenster liegt im zugewiesenen Feld und lässt sich nicht verschieben. Ein Dialog des Programms liegt im Teilbereich.
- Option aus: Installation wird abgelehnt.
- Markiere klar, was in der VM nicht realistisch testbar ist (z. B. GPU-Leistung).

## Nicht in diesem Auftrag
Server-Apps in WASI oder Podman, X11-Programme, Streaming von Programmen über eine Webview, eigene Programm-Pakete.

## Arbeitsweise
1. Schreibe zuerst einen kurzen Plan in `PLAN.md` (eigener Abschnitt). Nenne offene Fragen an mich. Warte auf mein OK.
2. Kleine Commits mit klarer Nachricht.
3. Nach jedem Schritt: alle Tests ausführen (alte und neue). Melde kurz, was funktioniert und was nicht.
4. Behaupte nie, dass etwas funktioniert, wenn du es nicht getestet hast. Kennzeichne Ungetestetes klar.
5. Aktualisiere am Ende `CLAUDE.md`, `docs/api.md` und `docs/security.md`.

## Meilensteine
- S1 Option in den Einstellungen, Flatpak über privilegierten Helfer, Befehle.
- S2 Globale strenge Rechte mit Sandbox-Tests.
- S3 Portals und Dateiauswahl im Teilbereich.
- S4 Programmfenster als Kachel, Dialoge im Teilbereich, Favoriten und Arbeitsräume.
- S5 Ressourcen-Grenzen und Einfrieren.
- S6 Bereich "Desktop-Programme" in der Store-Kachel. Doku aktualisiert.
