# Technisches Konzept: One Humanity OS

**Stand 22.12.2026: Die Arbeit ist beendet.** Dieses Dokument hält fest, was gebaut ist, wie es aufgebaut ist, was es gekostet hat und was als Nächstes gekommen wäre: Websites mit Chromium statt mit WebKit anzeigen (Abschnitt 8). Die Belege stehen im Tagebuch `PLAN.md` und in den Dokumenten unter `docs/`.

## 1. Die Idee

- Ein Betriebssystem, in dem jede App eine Webseite in einer **Kachel** ist. Kacheln liegen in einem festen Raster, überlappen nie und lassen sich nicht minimieren.
- **Alles ist Web:** Leiste, Suche, Einstellungen, Dateien und Notizen sind selbst Webseiten, und jede Website ist eine App. Die These dahinter: Webbasiert bleibt flexibel und kommt mit neuen Techniken mit, ohne dass das System sie einzeln kennen muss.
- **Schlank:** Debian 13 minimal, keine Desktop-Umgebung, kein Display-Manager. Der Daemon nutzt nur die Standardbibliothek von Python, die Oberfläche kein Framework und keinen Build-Schritt.
- **Sicher, ohne dass man etwas einstellen muss:** Netzsperre für Websites, keine Berechtigungen, verschlüsselte Anmeldungen, signierte Updates (Abschnitt 4).
- **Jede Aktion ist ein Befehl** (`kachel.oeffnen`, `layout.setzen` …), gleich für Leiste, Tastatur und die Kommandozeile `onectl` (`docs/api.md`).

## 2. Wo der Stand liegt

- **`main`:** letzter vollständig geprüfter Stand. `make test` mit 2 729 Tests grün (Python 3.9). Letzter Gesamtlauf in der Test-VM am 21.12.: 92 VM-Tests mit 2 857 Prüfungen, 85 grün. Die 7 roten waren alte Tests mit Annahmen von vor dem Umbau der Ansicht; angepasst liefen sie danach grün (`PLAN.md` 3zj).
- **Branch `ziehen`** (baut auf `rund`): die letzte, unfertige Arbeit vom 22.12. Darin: Die Ansicht hat genau so viele Felder wie Fenster, das Plus gibt es nur noch in der Leiste, und Ziehen und Ablegen ist begonnen (cog-Patch 0025, Daemon `ziehen.py`, eigene VM-Tests). Nicht auf `main`, nicht vollständig geprüft, die Runde aus Nutzersicht nicht abgeschlossen.
- **Ausprobieren:** README, Abschnitt „Schnellstart (macOS, Apple Silicon)“: eine VM in QEMU auf dem Mac. Ein Nachbau der Oberfläche läuft im Browser (`site/demo`). Er zeigt die Bedienung, nicht das System.

## 3. Aufbau

```
tty1 ─ systemd (onehumanity-os-session.service, Benutzer one, ohne Display-Manager, seatd)
        ├─ ExecStartPre (root): cgroup "web" + nft-Netzsperre laden
        └─ onehumanity_os (Python 3, nur Standardbibliothek)
             ├─ Sway (Compositor; nur compositor_sway.py spricht mit Sway)
             ├─ System-Ebene (ebene.py: runde Ecken, Fokusrahmen, Alt+Ziehen, Plus)
             ├─ Leiste, Suche, System-Seiten (cog/WPE, eigenes Token je Seite)
             ├─ Kachel-Webviews (cog/WPE, je eigener Prozess + Profil,
             │   in cgroup web/tile-<id>.<n>: kein Loopback, kein privates Netz)
             └─ System-API (HTTP 127.0.0.1:7777 mit Token; Unix-Socket 0600 für onectl und Tests)
root: einstellungen_dienst.py (feste Befehle) · programme_dienst.py (nur bei Bedarf, Flatpak)
```

- **Daemon** (`onehumanity_os/`, 66 Dateien, 28 863 Zeilen): Kern, System-API, Kacheln, Arbeitsräume mit Schema-Prüfung. Läuft auf Python 3.9 und 3.13.
- **Layout als reine Funktion** (`layout.py`): Layout, Bildschirmgröße und Kacheln ergeben Rechtecke. Sie kennt Sway nicht und hat eigene Unit-Tests. Acht Aufteilungen von Voll bis Neuntel. Die Ansicht wächst mit jedem neuen Fenster und schrumpft beim Schließen; mehr Fenster, als auf den Bildschirm passen, kommen auf weitere Desktops.
- **Sway** nur hinter einer kleinen Schnittstelle in `compositor_sway.py`.
- **Kacheln:** Jede Kachel ist ein eigener cog-Prozess mit WPE WebKit 2.48.3 und eigenem Profil auf tmpfs, in ihrer eigenen cgroup. Die Sandbox der Engine (bubblewrap) bleibt an, Seiten bekommen keine Berechtigungen (`--set-permissions=none`).
- **System-Seiten** (Vorlage, Dateien, Einstellungen, Notizen, Rechner, App-Store, Inbox): Seiten des Daemons mit eigenem Token und eigener Rolle, nicht in der Web-cgroup.
- **root nur über zwei Dienste mit festen Befehlen** und einem Unix-Socket, den nur der Daemon (UID `one`) erreicht:
  - Einstellungs-Dienst: Ton, Helligkeit, WLAN, Energie, Passwort des Geräts, verschlüsselter Speicher, Prüfen und Entpacken von OS-Updates.
  - Programm-Dienst: Desktop-Programme über Flatpak (Option, Standard aus). Er startet nur bei Bedarf und endet nach 5 Minuten ohne Anfrage.
- **Unser cog:** Debians Quelle `cog 0.18.5-1` plus 24 eigene Patches (`cog/patches/`, rund 4 300 neue Zeilen C), Paket `0.18.5-1+onehumanity25`, gebaut in einer Wegwerf-VM (`cog/bauen.sh`). Die Patches bringen, was cog fehlte, unter anderem: Dateiauswahl, Downloads nach einem Klick, die Leiste als Ebene, die Kopfleiste am Fenster, Zwischenablage, Markieren, eigene Seiten bei Absturz und Ladefehler, Zurück und Vor, Rechtsklickmenü, Sprache der Seiten und Adressen, die sich ohne Laden ändern (`docs/webview.md`).
- **Updates:** OS-Pakete nur mit Signatur (minisign, Ed25519). Laden im Daemon (`osupdate.py`), Prüfen und Entpacken im Einstellungs-Dienst an einer root-eigenen Kopie (`ospaket.py`); der Starter holt die neue Version beim Gerätestart. Updates enthalten keinen nativen Code. Debian-Pakete kommen über apt.

## 4. Sicherheit in Kürze

Ausführlich in `docs/security.md`, dort auch die offenen Punkte.

- **Netzsperre:** Web-Kacheln erreichen weder Loopback noch private Netze (nftables je cgroup). Sie erreichen also weder die Daemon-API noch Geräte im Heimnetz.
- **API:** nur auf 127.0.0.1, Token je Sitzung (mindestens 128 Bit), Prüfung von Host und Origin, Vergleich mit `secrets.compare_digest`. Strenge CSP für alle eigenen Seiten, kein Inline-Script.
- **Adressen:** Kacheln nur mit `http:` und `https:`, einzige Ausnahme `oneapp:` für installierte Apps.
- **Profile:** auf tmpfs. Mit Passwort liegen Cookies und Website-Daten je Website in einem verschlüsselten Speicher (fscrypt), offen vom Entsperren bis zum Abmelden.
- **Passwort des Geräts:** Hash und Fehlversuche nur beim Einstellungs-Dienst (PBKDF2 aus `hashlib`). Daemon und Seiten sehen nie Hash oder Salz.
- **Auslagerung** nur in komprimierten Arbeitsspeicher (zram), nie auf die Platte.
- **Werbeblocker:** die Standard-Filterlisten von uBlock Origin als DNS-Sperre für das ganze System, täglich aktualisiert.
- **App-Store:** nur das angezeigte Release (Tag und SHA-256), nur nach Bestätigung, sicher entpackt, CSP und Inhaltsfilter je App aus ihrem Manifest.
- **Offen und am schwersten:** Punkt 29, die Engine bekommt keine Sicherheitsupdates (Abschnitt 8).

## 5. Was gebaut ist

- Raster mit acht Aufteilungen, Desktops, zwei Bildschirme mit je eigenem Layout und eigener Leiste.
- Leiste unten, oben, links oder rechts, mit Desktops im Kleinen, Plus, Favoriten, Ton, Uhr, Einstellungen und Ein/Aus. Aussehen und Reihenfolge sind einstellbar.
- Zentrale Suche als Dialog (Super antippen): Apps, Adressen, offene Fenster, Favoriten, Arbeitsräume, Befehle, sonst Websuche.
- Kopfleiste am Fenster (Zurück, Vor, Neu laden, Name der Website, Schließen), Fenster tauschen, Felder teilen („+“ aus der Leiste auf ein Fenster ziehen), Zurück im selben Feld.
- Einrichtung beim ersten Start (Sprache, WLAN, Passwort), Sperre, Abmelden, Startbild.
- Mitgelieferte Apps (`docs/apps.md`): Notizen, Rechner und Dateien auf dem Gerät; CryptPad, Excalidraw, diagrams.net, OpenStreetMap und Wikipedia als Web-Kacheln.
- Hochladen in Websites über die Dateien-Seite und Downloads nach einem Klick in den Eingang von Dateien.
- App-Store für Web-Apps aus GitHub-Releases (`docs/app-paket.md`) und, als Option, Desktop-Programme über Flatpak mit festen Sperren.
- Stromsparen: Im Akkubetrieb (Standard „Automatisch“; „An“ wirkt immer) ruhen verdeckte Fenster (`cgroup.freeze`), und die ohne Fokus laufen langsamer (`cpu.max`). Das Fenster mit Fokus und Fenster mit Ton sind nie betroffen.
- Signierte OS-Updates, Werbeblocker, verschlüsselter Speicher, Englisch als zweite Sprache.

## 6. Messwerte

VM auf dem Mac mit 4 vCPU und 4 GiB RAM, ohne 3D-Grafik (Sway mit pixman). Die Werte stammen aus `README.md`, `docs/webview.md` und `PLAN.md`.

| Messung | Wert |
|---|---|
| Start bis zur Leiste (erste Anfrage der Leiste an den Daemon; 5.12., 1280 × 800) | 4,5–5,0 s ab dem Kernelstart |
| RAM belegt im System ohne Kachel, mit einer, mit vier (5.12., 1280 × 800) | 619, 742 und 1 219 MiB |
| je weitere Kachel | etwa 130–140 MiB, vor allem der eigene WebKit-Prozess |
| eine WebKit-Instanz (Leiste, Suche, Kachel; 20.12.) | 155–175 MiB bei 1280 × 800, 210–265 MiB in 4K mit 200 % |
| Bildrate einer animierten Testseite (6.12.) | 47,9 Bilder/s in Full HD, 12,9 Bilder/s in 4K |

Die Bildrate liegt an der VM: QEMU aus Homebrew gibt dem Gast keine 3D-Grafik, Seiten und Sway rechnet die CPU. Auf echter Hardware ist nichts gemessen.

## 7. Grenzen

- **Ton und Video** spielen in Websites nicht ab: WebKit braucht dafür `gstreamer1.0-plugins-good`, das nie eingebaut wurde (Frage 5 in `PLAN.md`).
- **Drucken** gibt es nicht.
- **Passkeys und ein Passwort-Manager** gehen mit WPE nicht (in `libWPEWebKit-2.0.so` fehlt WebAuthn, geprüft am 5.12.).
- **Ziehen und Ablegen** zwischen Fenstern fehlt auf `main` (begonnen im Branch `ziehen`).
- **Ein neues cog** kommt nur mit einem Neubau und einer Neuinstallation, weil OS-Updates keinen nativen Code annehmen (K5b offen).
- **Kein Installer, kein eigenes Image:** Das System baut in der VM auf dem Debian-Cloud-Image auf (`vm/install.sh`). Auf echter Hardware lief es nie. Als erstes Gerät war ein Raspberry Pi überlegt: Debian 13 unterstützt Pi 3 und Pi 4, den Pi 5 erst Debian 14.
- Kacheln teilen sich die UID mit Sway und dem Daemon (`docs/security.md`).

## 8. Die Basis und die Idee mit Chromium

### Warum die Basis die Schwachstelle ist

- **Keine Sicherheitsupdates für die Engine:** Alle Kacheln und System-Seiten laufen in WPE WebKit 2.48.3 aus trixie. Debian versorgt `wpewebkit` seit bookworm nicht mehr mit Sicherheitsupdates (`debian-security-support`: „non-supported“). Im Security Tracker standen am 11.12. grob 176 Einträge mit „vulnerable (no DSA, ignored)“. Dieselbe Engine als WebKitGTK war in trixie-security schon bei 2.54.3. Gefunden am 6.12., bewusst in Kauf genommen und am 11.12. noch einmal so entschieden (`docs/security.md`, Punkt 29). Für ein System, das fast nur Websites zeigt, wiegt das am schwersten.
- **cog bewegt sich kaum:** trixie hat 0.18.4-1, testing und unstable 0.18.5-1. Der letzte Upload war am 30.05.2025 (tracker.debian.org, gelesen am 22.12.2026).
- **Unsere Patches wachsen:** Aus einem Patch für die Dateiauswahl (6.12.) wurden bis zum 22.12. 24 auf `main` und ein 25. im Branch `ziehen`. Jede neue Version von cog oder WPE hieße, alle neu einzupassen.

### Drei Wege, verglichen am 5. und 11.12.

| | A: bei cog bleiben | B: WebKitGTK statt cog | C: Chromium für Websites |
|---|---|---|---|
| Sicherheitsupdates | nein | ja (dieselbe Engine, trixie-security) | ja (trixie-security) |
| RAM der Web-Kacheln | Maßstab | +29 bis +61 % (Probe vom 11.12.) | mit einem Profil je Fenster etwa gleich (6 Testseiten +1 %, 6 Websites −10 %), mit einem gemeinsamen Profil bei 6 Websites rund 46 % weniger (H1 vom 5.12.) |
| Web-Apps | ohne Passkeys und File System Access | ohne File System Access; Passkeys nicht geprüft | Passkeys, File System Access, echte Popups |
| Engines | eine | eine | zwei (System-Seiten und Apps bleiben bei WebKit) |
| Aufwand (Schätzung) | – | 1½–2 Wochen | 3–4 Wochen |

Entschieden am 11.12.: A. B und C sollten erst wieder auf den Tisch, wenn sich an den Fakten etwas ändert.

### Die Idee mit Chromium im Einzelnen

Grundlage: Messung H1 vom 5.12. und Abwägung 3v vom 11.12. in `PLAN.md`.

- **Was es bringt:** Sicherheitsupdates über trixie-security (am 11.12. `chromium 156.0.8078.149-1~deb13u1`). Passkeys: In einer Testseite war `PublicKeyCredential` in Chromium vorhanden, in cog nicht. Dazu File System Access (`showOpenFilePicker`) und echte Popups, etwa Anmeldungen mit `window.opener`.
- **Was es kostet:** 57 neue Pakete ohne Empfehlungen, 480 MB Platte (geprüft am 5.12. mit 156.0.8078.129), zusätzlich zu cog.
- **RAM** (5.12., VM mit 4 vCPU und 4 GiB, Sway headless mit pixman, beide Engines ohne GPU, 1920 × 1080; PSS aller Prozesse der Engine, 25 s nach dem letzten Fenster; Aufbau in `PLAN.md`, H1):

| Fenster | cog, je Kachel ein Prozess | Chromium, ein Profil | Chromium, je Kachel ein Profil |
|---|---|---|---|
| 1 Testseite | 331 MiB | 408 MiB | 406 MiB |
| 3 Testseiten | 821 MiB | 604 MiB | 822 MiB |
| 6 Testseiten | 1 520 MiB | 963 MiB | 1 529 MiB |
| 6 echte Websites | 1 552 MiB | 833 MiB | 1 390 MiB |

  Es spart das gemeinsame Profil, nicht die Engine.
- **Was sich ändern müsste:**
  - Zwei Engines: System-Seiten und installierte Apps bleiben bei cog, weil es `oneapp://` über `--dir-handler` und den Inhaltsfilter `--content-filter` in Chromium so nicht gibt.
  - Fenster und Kachel: Alle Fenster eines Profils gehören zu einem Prozess, und Chromium bildet die Wayland-`app_id` aus der Adresse. Die Zuordnung und die Adresse der Kachel bräuchten das DevTools-Protokoll über `--remote-debugging-pipe` (eine Pipe zum Daemon, kein Netz-Port; ungeprüft).
  - Stromsparen: Mit einem gemeinsamen Profil lässt sich keine Kachel mehr einzeln einfrieren. Mit einem Profil je Kachel bliebe jede ein eigener Prozessbaum wie heute (ungeprüft).
  - Popups, Downloads und der Passwort-Manager über feste Richtlinien in `/etc/chromium/policies/managed/`. Die Popup-Regel (Teilbereich der Kachel) müsste wirklich gebaut werden.
  - Dateiauswahl, Downloads und die Kopfleiste bräuchten je einen neuen Weg; ohne Layer-Shell müsste die System-Ebene die Kopfleiste zeichnen.
  - Alle VM-Tests mit Web-Kacheln setzen heute cog-Verhalten voraus.
- **Was bleibt:** Netzsperre (der Netzwerk-Dienst von Chromium läge in der Web-cgroup) und Werbeblocker (DNS).
- **Nächster Schritt wäre gewesen:** eine Probe von etwa einem Tag in der Test-VM, mit Chromium nur vorübergehend installiert: RAM mit sechs echten Websites, Hochladen aus Dateien, Ton und Video. Geplant am 22.12., mit dem Ende der Arbeit nicht mehr gemacht.

## 9. Was wir gelernt haben

- **Die Idee trägt, die Basis nicht.** Ein System, das fast nur Websites zeigt, steht und fällt mit den Sicherheitsupdates seiner Engine. Diese Frage gehört an den Anfang. Bei uns fiel die Wahl am 4.12. nach einer RAM-Messung auf cog (M2); dass die Engine keine Sicherheitsupdates bekommt, fiel erst am 6.12. auf.
- **Eine eigene Webview wächst schnell.** Fast jede Bitte aus Nutzersicht (Hochladen, Speichern, Leiste, Kopfleiste, Markieren) wurde zu einem Patch in C.
- **Je Kachel ein Prozess** schottet gut ab und macht das Einfrieren je Kachel einfach. Dafür ist jede Fläche ein ganzer Browser, und RAM kostet jede Kachel einzeln.
- **In einer VM auf dem Mac ohne GPU** rechnet die CPU jedes Bild. Flüssig sieht es dort nur bis Full HD aus, in 4K ruckelt es.
- **Tests im laufenden System** (VM-Tests per SSH, mit Bildschirmfotos) fanden immer wieder Fehler, die Unit-Tests nicht sahen.

## 10. Wo was steht

- `README.md`: Funktionen, Aufbau, Schnellstart, Bedienung, Messwerte
- `PLAN.md`: Tagebuch aller Schritte mit Entscheidungen, Prüfungen und Befunden
- `docs/api.md`: System-API, Rollen und Befehle
- `docs/security.md`: Bedrohungsmodell, Schutz und offene Punkte
- `docs/webview.md`: cog und WPE, alle Patches, Messwerte
- `docs/packages.md`: jedes Paket mit Begründung
- `docs/apps.md`, `docs/app-paket.md`: mitgelieferte Apps, Regeln für App-Pakete
- `docs/shortcuts.md`: Tastenkürzel
- `docs/auftrag/`: die Aufträge der einzelnen Erweiterungen
- Projektseite: <https://designstraub.github.io/onehumanity-os/>
