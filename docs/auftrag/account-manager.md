# Auftrag: One Humanity OS – Account-Manager (einmal entsperren, überall angemeldet bleiben)

Voraussetzung: Erweiterung 2 ist fertig. Der Updater sollte fertig sein (Sicherheitsupdates für die Webview-Engine sind hier besonders wichtig). Prüfe zuerst mit `make test` und `make vm-test`, dass alles grün ist.

Alle Regeln aus `CLAUDE.md` und `docs/security.md` gelten weiter: Schlank-Regel, Architekturregel, Sicherheitsregeln, Befehlsmodell, Netzsperre. Arbeite in kleinen, prüfbaren Schritten. Rate nicht. Wenn etwas unklar ist oder nicht geht: halte an, beschreibe das Problem und frag mich.

## Ziel
Der Nutzer entsperrt das Gerät einmal beim Start. Danach ist er in seinen Web-Apps angemeldet, auch nach einem Neustart. Er muss sich nicht in jeder Web-App neu anmelden.

## Grundregeln Sicherheit (nicht verhandelbar)
- Kein eigener Krypto-Code. Nur bewährte Verschlüsselung aus dem Kernel oder aus Debian-Paketen.
- Alle Anmeldedaten liegen nur verschlüsselt auf dem Datenträger. Ohne Entsperren sind sie unlesbar.
- Passwörter werden nur auf Klick ausgefüllt (Verhalten des eingebauten Chromium-Passwort-Managers prüfen und so einstellen). Kein stilles Ausfüllen beim Laden einer Seite, wenn sich das abschalten lässt.
- Kein System-Teil und keine Kachel bekommt Passwörter über die Daemon-API. Der Daemon kennt keine Passwörter von Webseiten.

## 1. Entscheidung Webview (zuerst prüfen)
- Dieser Auftrag braucht Chromium: eingebauter Passwort-Manager, dauerhafte Profile, Unterstützung für Passkeys (WebAuthn).
- Wenn das System schon Chromium nutzt: weiter mit Punkt 2.
- Wenn das System cog (WPE) nutzt: halte an. Beschreibe mir Aufwand, RAM-Unterschied (Messwerte) und Folgen eines Wechsels auf Chromium. Warte auf meine Entscheidung.

## 2. Geräte-Anmeldung und Sperrbildschirm
- Beim Start erscheint vor der Shell ein Sperrbildschirm (System-Seite, strenge Content-Security-Policy). Der Nutzer gibt sein Passwort ein.
- Die Passwortprüfung läuft über einen kleinen privilegierten Helfer (z. B. über PAM). Die Sperrbildschirm-Seite sieht nie gespeicherte Passwort-Hashes.
- Das Passwort entsperrt den verschlüsselten Speicher (Punkt 3). Danach startet die Shell mit dem letzten Zustand.
- Bildschirmsperre: Befehl `system.sperren()`, Tastenkürzel (selbst wählen, Konflikte prüfen) und automatisch nach einer einstellbaren Zeit ohne Eingabe. Beim Sperren bleiben die Kacheln geladen, aber unsichtbar. Entsperren mit demselben Passwort.
- Schutz gegen Durchprobieren: wachsende Wartezeit nach falschen Versuchen.
- Passwort ändern in den Einstellungen unter "Konto". Die Verschlüsselung des Speichers muss das Ändern ohne Datenverlust unterstützen.
- Der automatische Login ohne Passwort aus dem MVP bleibt nur im Profil `dev` erlaubt. Im Profil `user` ist der Sperrbildschirm Pflicht.

## 3. Verschlüsselter Speicher für Profile
- Ein verschlüsselter Ordner für Browser-Daten (z. B. `~/.local/state/onehumanity-os/profile/`).
- Prüfe und vergleiche schlanke, bewährte Wege: fscrypt (ext4-eigene Verschlüsselung), gocryptfs, LUKS-Container-Datei. Kriterien: in Debian verfügbar, Entsperren mit dem Login-Passwort, Passwortwechsel möglich, Verhalten bei Stromausfall, RAM- und CPU-Kosten auf dem Pi. Wähle und begründe in `docs/security.md`.
- Gesperrtes oder nicht entsperrtes Gerät: Profile sind nicht lesbar. Teste das.
- Der Ordner bekommt `noexec`, `nosuid`, `nodev` wie die anderen beschreibbaren Bereiche.

## 4. Neues Profil-Modell für Kacheln
Das ändert eine frühere Entscheidung bewusst. Dokumentiere das in `docs/security.md`.
- Bisher: jede Kachel eigenes Profil auf tmpfs. Neu: Alle normalen Web-Kacheln teilen sich ein dauerhaftes Profil im verschlüsselten Speicher. Cookies, Anmeldungen und gespeicherte Passwörter gelten damit in allen Web-Kacheln.
- Prüfe, ob Chromium dafür als ein Browser-Prozess mit mehreren App-Fenstern laufen kann (ein Profil kann nicht von mehreren Chromium-Instanzen gleichzeitig genutzt werden). Passe die Zuordnung von Fenstern zu Kacheln im Daemon an (z. B. über App-ID oder Fenster-ID). Miss den RAM vorher und nachher.
- Site Isolation von Chromium bleibt an. Prüfe das per Einstellung oder Test.
- Getrennt bleiben: System-Kacheln (Shell, Suche, Einstellungen, Dateien, Anzeigen) und Apps aus dem App-Store (eigener Origin wie bisher). Prüfe, dass App-Store-Apps keinen Zugriff auf Cookies des gemeinsamen Web-Profils haben.
- Netzsperre, Popup-Regel, Einfrieren und Drosseln müssen mit dem neuen Modell weiter funktionieren. Alle bisherigen Tests müssen grün bleiben.
- Cache darf weiter auf tmpfs liegen, wenn das sauber trennbar ist. Nur Anmeldedaten und Einstellungen müssen dauerhaft sein.

## 5. Passwörter und Passkeys
- Der eingebaute Passwort-Manager von Chromium ist an. Er bietet beim Anmelden das Speichern an.
- Eine Übersicht "Gespeicherte Zugänge" in den Einstellungen unter "Konto": Liste der Webseiten mit Benutzername, Löschen, Passwort nur nach erneuter Eingabe des Geräte-Passworts anzeigen. Prüfe, ob das über eine offizielle Chromium-Funktion sauber geht. Wenn nicht: nur einen Verweis auf die eingebaute Chromium-Seite für Passwörter in einer Kachel, und dokumentiere die Grenze.
- Passkeys (WebAuthn) müssen in Web-Kacheln funktionieren, wo Webseiten sie anbieten. Prüfe, was Chromium unter Linux ohne zusätzliche Dienste unterstützt (z. B. Hardware-Sicherheitsschlüssel über USB). Dokumentiere das Ergebnis.
- 2FA-Codes (TOTP) werden in diesem Auftrag nicht im System gespeichert.

## 6. Abmelden und Zurücksetzen
- "Abmelden" in den Einstellungen: sperrt den Speicher, schließt alle Kacheln, zeigt den Sperrbildschirm.
- "Alle Anmeldungen entfernen": löscht Cookies und Sitzungen im gemeinsamen Profil nach Bestätigung. Gespeicherte Passwörter bleiben, außer der Nutzer wählt "auch Passwörter löschen".
- Neue Befehle in der Registry: `system.sperren()`, `konto.abmelden()`, `konto.sitzungen_entfernen(auch_passwoerter)`.

## 7. Tests
- Neustart der VM: Nach dem Entsperren ist eine Test-Webseite mit Cookie-Login weiter angemeldet.
- Ohne Entsperren: Profil-Dateien sind nicht lesbar.
- Falsches Passwort: Wartezeit wächst.
- App-Store-App und System-Kachel können keine Cookies des Web-Profils lesen.
- Site Isolation ist aktiv.
- Alle bisherigen Tests bleiben grün.
- Markiere klar, was nur auf echter Hardware testbar ist (z. B. Hardware-Sicherheitsschlüssel).

## Nicht in diesem Auftrag
Externer Passwort-Tresor (Bitwarden, KeePass), Sync von Profilen über den Datendienst, Speichern von 2FA-Codes, Entsperren per Fingerabdruck.

## Arbeitsweise
1. Schreibe zuerst einen kurzen Plan in `PLAN.md` (eigener Abschnitt). Nenne offene Fragen an mich. Warte auf mein OK.
2. Kleine Commits mit klarer Nachricht.
3. Nach jedem Schritt: alle Tests ausführen (alte und neue). Melde kurz, was funktioniert und was nicht.
4. Behaupte nie, dass etwas funktioniert, wenn du es nicht getestet hast. Kennzeichne Ungetestetes klar.
5. Aktualisiere am Ende `CLAUDE.md`, `docs/api.md`, `docs/shortcuts.md` und `docs/security.md`.

## Meilensteine
- H1 Webview-Entscheidung geprüft (bei cog: Halt und Rückfrage).
- H2 Sperrbildschirm mit Passwortprüfung, Bildschirmsperre, Schutz gegen Durchprobieren.
- H3 Verschlüsselter Speicher, Wahl begründet, Tests ohne Entsperren.
- H4 Gemeinsames Web-Profil, ein Browser-Prozess, Zuordnung Fenster zu Kachel, RAM gemessen, alle alten Tests grün.
- H5 Passwort-Manager, Übersicht "Gespeicherte Zugänge", Passkey-Ergebnis dokumentiert.
- H6 Abmelden und Zurücksetzen. Doku aktualisiert.
