# One Humanity OS (MVP)

> **Stand 22.12.2026: Die Arbeit ist beendet.** Der Stand bleibt als technisches Konzept: lauffähig in einer VM, mit Quellcode, Tests und Dokumentation. Aufbau, Entscheidungen, Messwerte, Grenzen und die Idee, Websites mit Chromium statt mit WebKit anzuzeigen: [`docs/konzept.md`](docs/konzept.md). Projektseite: <https://designstraub.github.io/onehumanity-os/>. `main` ist der letzte vollständig geprüfte Stand; die letzte, unfertige Arbeit (Ansicht passt genau, Plus nur in der Leiste, Ziehen und Ablegen) liegt im Branch `ziehen`.

Desktop-Konzept auf Debian 13: Jede App ist eine Webseite in einer **Kachel**. Kacheln liegen in einem festen Raster, überlappen nie und lassen sich nicht minimieren. Die Leiste am Bildschirmrand, wahlweise unten, oben, links oder rechts (die **Shell**: Suche, Desktops, Aufteilungen, Favoriten, Uhr, Einstellungen, Ein/Aus) und die **zentrale Suche** sind selbst Webseiten.

- Layouts: `full`, `halves`, `thirds` (1/3 + 2/3), `columns` (3 × 1/3), `quarters` (2 × 2), `sixths` (3 × 2), `eighths` (4 × 2), `ninths` (3 × 3)
- Die Ansicht wächst mit jedem Fenster und schrumpft, wenn eins zugeht: höchstens ein freies Feld mit „+“ (seit 21.12.).
- Mehr Kacheln als Felder: Sie liegen auf weiteren **Desktops** (je volle Gruppe ein Desktop im gewählten Layout, ein Rest je Kachel ein Einzel-Desktop). `Super+Tab` wechselt, die Leiste zeigt alle Desktops.
- Zwei Bildschirme: Jede Ausgabe hat ihr eigenes Layout und ihre eigene Shell.
- Arbeitsräume speichern URL und Feld jeder Kachel als JSON (mit Schema-Prüfung).
- Browser-Profile liegen nur im RAM (tmpfs) und sind nach dem Schließen weg.
- Jede Aktion ist ein Befehl (`kachel.oeffnen`, `layout.setzen`, `favorit.oeffnen` …) – für Shell, Tastatur und `onectl` gleich.
- Favoriten (Kachel oder Arbeitsraum), aktuelle URL jeder Kachel.
- Netzsperre: Web-Kacheln erreichen weder Loopback noch private Netze (nftables je cgroup).
- Zwei Profile: `dev` (SSH für Tests) und `user` (kein SSH, kein Konsolen-Login).
- Werbeblocker: die Standard-Filterlisten von uBlock Origin als DNS-Sperre für das ganze System, täglich aktualisiert.
- Design: dunkel und ruhig (Suche und alle System-Kacheln, die Leiste standardmäßig), 12 px Abstand zwischen den Kacheln, Schrift Inter. Runde Fensterecken und den Fokusrahmen zeichnet eine eigene System-Ebene (Debians Sway kann es nicht). Hintergrund zwischen den Kacheln, Akzentfarbe und Abstand stellt man in den Einstellungen ein.
- Leiste: Farbe, Form (schwebend oder volle Breite), Position (unten oder oben seit 11.12., links oder rechts seit 14.12.), Uhr mit Datum/Sekunden und Ort und Reihenfolge jedes Elements sind einstellbar; Rechtsklick auf die Leiste öffnet die Einstellungen.
- Einstellungen (eigene Kachel, root-Teil nur über einen Dienst mit festen Befehlen): Ton, Helligkeit, WLAN, Darstellung, Leiste, Tastatur, Zeitzone, Suchmaschine, Geräte-Infos, Neu starten/Ausschalten.
- Mitgelieferte Apps (`docs/apps.md`): Notizen und Rechner offline als eigene Kacheln; Dokument, Tabelle, Präsentation und Aufgaben (CryptPad, verschlüsselt), Whiteboard (Excalidraw), Diagramm (diagrams.net), Karten (OpenStreetMap), Wikipedia als Web-Kacheln.
- Zentrale Suche (Super antippen oder Super+Leertaste): eigene System-Webview, erscheint als Dialog über der aktiven Kachel. Findet Adressen, offene Kacheln, Favoriten, Arbeitsräume und Systembefehle, sonst "Im Web suchen" (DuckDuckGo).
- Startbild: das One-Humanity-Weltherz mit rundem Fortschrittsbalken (Plymouth) statt Kernel-Meldungen, ohne GRUB-Zeilen davor; danach direkt die Oberfläche. Beim Herunterfahren nur das Herz.

## Aufbau

```
tty1 ─ systemd (onehumanity-os-session.service, Benutzer one, ohne Display-Manager, seatd)
        ├─ ExecStartPre (root): cgroup "web" + nft-Netzsperre laden
        └─ onehumanity_os (Python 3, nur Standardbibliothek)
             ├─ Sway (Compositor; nur compositor_sway.py spricht mit Sway)
             ├─ System-Ebene (ebene.py, Wayland-Client: runde Ecken,
             │   Fokusrahmen, Alt+Ziehen, Plus; nur stdin/stdout zum Daemon)
             ├─ Shell-Webview (cog/WPE) ──HTTP 127.0.0.1:7777 + Token──┐
             ├─ Kachel-Webviews (cog/WPE, je eigener Prozess + Profil,  │
             │   in cgroup "web": kein Loopback, kein privates Netz)   │
             └─ System-API ◄────────────────────────────────────────────┘
                 └─ Unix-Socket 0600 ◄── onectl, Tests
```

| Verzeichnis | Inhalt |
|---|---|
| `onehumanity_os/` | Daemon: `layout.py` (reine Funktion, auch die Desktops), `core.py`, `server.py` (API), `commands.py` (Befehle), `favorites.py`, `compositor_sway.py`, `sway_ipc.py`, `ebene.py` + `ebene_dienst.py` + `wayland.py` (System-Ebene), `zuletzt.py` (letzter Zustand), `suche.py`, `vorlage.py`, `dateien.py`, `einstellungen.py` + `einstellungen_dienst.py` (root-Dienst), `leiste.py`, `apps.py`, `notizen.py`, `tiles.py`, `schema.py`, `urlcheck.py`, `workspace.py`, `state.py`; Netzsperre: `netguard.py`, `cgexec.py`; Werbeblocker: `adblock.py`; `selbsttest.py` |
| `shell/` | Leiste, Suche und System-Kacheln (Dateien, Einstellungen, Vorlage, Notizen, Rechner): HTML/CSS/JS ohne Framework; `bewegung.js` = eigene kleine Animations-Hilfe |
| `bin/onectl` | Kommandozeile für die API |
| `systemd/` | `onehumanity-os-session.service` (tty1), `onehumanity-os-headless.service` (Tests), `onehumanity-os-selbsttest.service` |
| `vm/` | QEMU/HVF, Image-Download mit SHA512, cloud-init mit Profilen, `install.sh` |
| `tests/unit/` | Host-Tests (`make test`) |
| `tests/vm/` | Tests in der VM (`make vm-test`) |
| `docs/` | `api.md`, `apps.md`, `shortcuts.md`, `security.md`, `packages.md`, `webview.md`, `umbenennung.md`, `pi-zero.md` |

## Schnellstart (macOS, Apple Silicon)

Voraussetzung: `brew install qemu` (die einzige Host-Installation).

```bash
make test        # Unit-Tests, ohne VM
make vm-show     # VM sichtbar als Vollbild in Full HD (VM_VOLLBILD=off: im Fenster), Oberfläche auf tty1
make vm-up       # dasselbe ohne Fenster
make vm-test     # alle VM-Tests im Profil dev (M1–M7, E1–E5, F3–F6, G1, G2 …), Screenshots nach artifacts/
make vm-test-user  # frische VM im Profil user (ohne SSH) bauen und von außen prüfen
make vm-down     # VM anhalten
make vm-destroy  # VM-Disk, Seed und known_hosts löschen
```

`make vm-up` lädt beim ersten Mal das Debian-13-Image (arm64, gepinnter Build) von cloud.debian.org und prüft es per SHA512. Danach baut es den cloud-init-Seed (mit einem lokal erzeugten SSH-Schlüssel in `build/vm/`), startet die VM, wartet auf cloud-init und installiert Daemon und Shell.

**Profile:** `PROFIL=dev` (Standard) hat den Benutzer `admin` mit SSH-Schlüssel – alle automatischen Tests laufen darüber. `PROFIL=user` hat weder `admin` noch SSH noch Konsolen-Login; das Programm kommt als Paket im cloud-init-Seed mit (`vm/install.sh`), und ein Selbsttest schreibt den Zustand nach jedem Start auf die serielle Konsole. `make vm-test-user` baut so eine VM in `build/vm-user/` (eigener Port 2223) und prüft sie von außen.

### Bedienen (im QEMU-Fenster)

- Super antippen (oder Super+Leertaste; im QEMU-Fenster auf macOS `Strg+Alt+Leertaste`), Adresse oder Suchbegriff tippen, Enter: Die Kachel ersetzt die aktive Kachel (die alte schließt wie ein Browser-Tab), ohne aktive Kachel öffnet sie im nächsten freien Feld. Shift+Enter öffnet im nächsten freien Feld, die aktive Kachel bleibt. Escape schließt die Suche.
- Freie Felder – ohne Kachel der ganze Bildschirm – zeigen ein Plus: Klick darauf öffnet die Suche, und was sie öffnet, kommt in dieses Feld.
- In der Leiste: Desktops im Kleinen (Rechtsklick: Aufteilungen) mit „+“ (auf ein Fenster gezogen, teilt es dessen Feld), Favoriten, Uhr, Einstellungen, Ein/Aus. Die Leiste bietet nur Aufteilungen an, die zur Zahl der offenen Kacheln passen (1 Kachel: Voll; 2: + Hälften, Drittel; 3: + Spalten; ab 4: + Viertel). Ein/Aus zeigt „Sperren“, „Neu starten“ und „Ausschalten“ als kleine Pille neben dem Dock (verdeckt nichts).
- Apps: Suche öffnen – ohne Suchtext zeigt sie alle Apps; oder z. B. „tabelle“ tippen.
- Vorlagen-Kachel: in der Suche „vorlage“ tippen. „Vorlage als Kachel öffnen“ zeigt Text mit Systemvariablen ({zeit}, {datum}, {akku}, {netz}, {arbeitsraum}, {layout}, {kacheln_anzahl}), „Vorlage bearbeiten“ ändert den Text.
- Alt halten und eine Kachel mit der Maus in ein anderes Feld ziehen: Die Kacheln tauschen den Platz.
- Kopfleiste am Fenster (seit 11.12.): Zeiger an die Oberkante eines Fensters oder auf den kleinen Griff darüber – es erscheint eine schmale Leiste mit Zurück, Vor, Neu laden, der Domain und Schließen. An ihr lässt sich das Fenster in ein anderes Feld ziehen (Esc bricht ab); ein Doppelklick zeigt es allein.
- Rechte Maustaste in einer Kachel: ein kleines Menü mit „Kopieren“ (wenn Text markiert ist), auf Websites „Bild herunterladen“ und „Link herunterladen“ (in Dateien › Eingang).
- „←“ in der Kopfleiste (oder Alt+←): zurück, erst in der Seite, dann zu dem, was das Feld davor zeigte; blass, solange es nichts davor gibt. Das aktive Fenster mit „←“ unten in der Leiste ist seit 11.12. standardmäßig aus (Einstellungen › Leiste › Aktives Fenster).
- Nach zwei gescheiterten Starts hintereinander beginnt das System mit leerem Raster; das Dock bietet „Letzten Zustand trotzdem laden“ an.
- Tastenkürzel (vollständig in `docs/shortcuts.md`):
  - `Super+Strg+1`–`8` (Ersatz `Strg+Alt+1`–`8`): Layout
  - `Super+Shift+1`–`9`: Favorit öffnen; `Super+M`: aktives Fenster als Favorit merken
  - `Super+→` / `←`: Kachel ins nächste/vorige Feld; `Super+↑` / `↓`: ins Feld darüber/darunter; `Super+Shift+→`: anderer Bildschirm
  - `Super+Tab` / `Super+Shift+Tab`: nächster / voriger Desktop; `Super+Q`: Kachel schließen; `Super+Enter`: zur Leiste
  - `Super+1`–`9` ist für Arbeitsräume reserviert

  In QEMU ist `Strg+Alt` meist bequemer, weil macOS `Super` (⌘) abfängt.
- Kommandozeile in der VM (`make vm-ssh`, dann `sudo -u one XDG_RUNTIME_DIR=/run/onehumanity-os onectl befehle`). Jede Aktion ist ein Befehl, z. B. `onectl befehl kachel.oeffnen https://example.org/`. Siehe `docs/api.md`.

## Messwerte (VM: 4 vCPU, 4 GiB RAM, virtio-gpu 1280×800, pixman-Renderer)

Die aktuellen Werte schreibt `make vm-test` nach `artifacts/m7-messwerte.txt`. Gemessen mit lokalen Testseiten nach einem Neustart (Stand G, 5.12.2026: Profil dev, Netzsperre aktiv). Zwischen zwei Läufen schwanken die Werte um einige MiB und etwa 0,5 s.

| Messung | Wert |
|---|---|
| Start bis zur Shell (erste API-Anfrage der Shell, ab Kernelstart) | **4,5–5,0 s** (zwei Läufe) |
| `systemd-analyze` | 0,4 s Kernel + 3,8–4,3 s Userspace = 4,2–4,7 s |
| Pakete installiert | **487** (Cloud-Image 321 + 166; seit F5 mit `alsa-utils` und `iwd`, Profil dev mit `grim`/`wtype`) |
| RAM belegt, 0 Kacheln (Leiste, Suche, System-Ebene) | System 619 MiB · Oberfläche 440 MiB |
| RAM belegt, 1 Kachel | System 742 MiB · Oberfläche 578 MiB |
| RAM belegt, 4 Kacheln | System 1219 MiB · Oberfläche 969 MiB |

"System belegt" = `MemTotal − MemAvailable` nach dem Leeren des Seitencaches. "Oberfläche" = PSS aller Prozesse des Benutzers `one` (Sway, Daemon, Shell, Kacheln). Eine Kachel kostet etwa 130–140 MiB, vor allem durch den eigenen WebKit-Prozess. Ohne Kachel laufen neben Sway, Daemon und Leiste auch die Such-Webview (liegt versteckt bereit) und die System-Ebene (runde Ecken, Fokusrahmen) – Vergleich mit dem MVP in `docs/webview.md`.

Screenshots: `artifacts/m7-1-nach-start.png`, `m7-2-eine-kachel.png`, `m7-3-vier-kacheln.png` (vom echten Bildschirm `Virtual-1` der tty1-Sitzung).

## Grenzen des MVP

Siehe `docs/security.md`, Abschnitt "Offene Punkte". Kurz:
- Kacheln teilen sich die UID mit Sway und dem Daemon.
- Kacheln erreichen weder Loopback noch private Netze (Netzsperre); siehe Grenzen der DNS-Sperre in `docs/security.md`.
- `cog` stürzt bei SIGTERM ab.
- `grim` und `wtype` sind nur Test-Werkzeuge.
- Hochladen geht nur über die Dateien-Seite und Herunterladen nur nach einem Klick in die Seite (eigene cog-Patches 0001 und 0019, `docs/webview.md`). Ton und Video spielen in Kacheln nicht ab (`gstreamer1.0-plugins-good` fehlt, Frage 5 in `PLAN.md`), Drucken gibt es nicht.
- Die Engine (WPE WebKit 2.48.3) bekommt in Debian 13 keine Sicherheitsupdates (`docs/security.md`, Punkt 29; Abwägung in `docs/konzept.md`).
- Beim Übergang vom Startbild zur Oberfläche flackert es einmal kurz (Plymouth → Sway, etwa 0,4 s; `PLAN.md`, G).
- Kein eigenes Image: Das MVP baut auf dem Debian-Cloud-Image auf.

## Lizenz

GNU General Public License v3.0 (GPL-3.0-only), siehe [LICENSE](LICENSE).
