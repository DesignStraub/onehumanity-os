# PLAN – One Humanity OS MVP

Stand: 2026-12-04 · Status: freigegeben · M1–M7 erledigt, M8 recherchiert (docs/pi-zero.md)

## 0. Ausgangslage (geprüft auf dem Host)

| Punkt | Befund |
|---|---|
| Host | macOS 27.0.1, Apple M2 Pro (arm64), 16 GB RAM, 10 Kerne |
| VM-Ziel | QEMU `virt` + HVF, Debian 13 **arm64** Cloud-Image |
| Vorhanden | `brew`, `git`, `make`, `python3` (3.9.6), `ssh-keygen`, `shasum`, `hdiutil` |
| Fehlt | `qemu-system-aarch64`, `qemu-img` |
| Freier Plattenplatz | **nur ca. 24 GB** (Platte 95 % voll) – VM-Disk als dünne qcow2 (Overlay), max. 8 GB |

**Nötige Host-Installation (vor M1, mit deiner Bestätigung):**
- `brew install qemu` – kein sudo. Bringt `qemu-system-aarch64`, `qemu-img` und die UEFI-Firmware (`edk2-aarch64-code.fd`).
- Mehr nicht. Die cloud-init-Seed-ISO baue ich mit dem vorhandenen `hdiutil makehybrid` (kein `xorriso` nötig).

Folge für die Unit-Tests: Der Host hat Python **3.9**, die VM Python **3.13**. Der Daemon-Code bleibt 3.9-kompatibel, damit `make test` auf dem Host läuft (kein `match`, keine `X | Y`-Typen zur Laufzeit).

## 1. Architektur (Kurzfassung)

```
┌──────────── VM: Debian 13 minimal ────────────────────────────┐
│ systemd ─► onehumanity_os (Python, nur stdlib)                        │
│              ├─ api_http.py   127.0.0.1:PORT  (Shell, Token)   │
│              ├─ api_unix.py   /run/onehumanity-os/api.sock 0600 (CLI)  │
│              ├─ layout.py     reine Funktion → Rechtecke       │
│              ├─ urlcheck.py   nur http/https                   │
│              ├─ schema.py     Arbeitsraum-Prüfung              │
│              ├─ tiles.py      Kachel-Prozesse, tmpfs-Profile   │
│              └─ compositor_sway.py  EINZIGER Sway-Code         │
│                    └─ sway_ipc.py (i3-IPC: Header + JSON)      │
│ sway (tty1 bzw. headless) ◄─ nur der Adapter spricht mit Sway  │
│   ├─ Shell-Webview (Leiste oben je Ausgabe)                     │
│   └─ Kachel-Webviews (je ein Prozess, eigenes Profil im RAM)    │
└────────────────────────────────────────────────────────────────┘
```

Entscheidungen:
- **Geometrie besitzt der Daemon, nicht Sway.** Alle Kacheln werden in Sway als floating gesetzt und per `move absolute position` / `resize set` auf die Rechtecke der Layout-Funktion gelegt. Damit bleibt der Adapter dünn (Fenster anlegen, Rechteck setzen, Ausgaben melden, Ereignisse liefern) und lässt sich später durch einen eigenen wlroots-Compositor ersetzen.
- **Adapter-Schnittstelle** (Entwurf): `outputs()`, `place(window_id, output, rect)`, `focus(window_id)`, `close(window_id)`, `raise(window_id)`, `events()` (neues Fenster mit PID, Ausgabe weg/neu).
- **Shell**: eine Webview je Ausgabe als schmale Leiste oben (z. B. 36 px). Die Kachelfläche = Ausgabe minus Leiste. Statisches HTML/CSS/JS, vom Daemon ausgeliefert, strenge CSP.
- **Reiter beim Trennen einer Ausgabe** (M5): Die Kacheln der weggefallenen Ausgabe bekommen auf der verbleibenden Ausgabe dasselbe Feld wie eine dort vorhandene Kachel (oder das nächste freie). Mehrere Kacheln pro Feld = Reiter; nur die aktive liegt oben, die Shell zeigt die Reiter an. (Kein Minimieren: verdeckte Reiter bleiben im Feld.)
- **Tastenkürzel**: Sway-`bindsym` ruft einen kleinen CLI-Client (`onectl`) auf, der über den Unix-Socket mit dem Daemon spricht. So spricht auch hier nur der Daemon mit Sway.

## 2. Offene Punkte, die ich in der VM prüfe (nicht geraten)

- `apt-cache policy cog` in Trixie arm64: Paket vorhanden? Startet es unter Sway (Wayland-Plattform `wl`)? Pro-Kachel-Profil steuerbar (`XDG_DATA_HOME`/`XDG_CACHE_HOME` auf tmpfs)?
- Falls cog nicht taugt: `chromium` aus Trixie mit `--app=URL --user-data-dir=/run/onehumanity-os/profiles/<id> --ozone-platform=wayland`.
- Bestimmen der Fenster-Zuordnung: Sway meldet `pid` je Fenster; der Daemon ordnet über die PID zu.
- Image-Variante: `generic` vs. `genericcloud` für arm64 – ob `virtio-gpu` (Modul `virtio_gpu`) enthalten ist, prüfe ich per `modinfo` in der VM. Ziel ist eine Variante für headless **und** sichtbaren Start.
- Für den sichtbaren Start auf macOS: QEMU-Anzeige `-display cocoa` mit `-device virtio-gpu-pci`. Ob Sway darauf ohne GPU-Beschleunigung startet (pixman-Renderer), teste ich in M7.

## 3. Meilensteine

Jeder Meilenstein endet mit: Tests laufen lassen, kurze Meldung (geht / geht nicht / ungetestet), Commit.

**M1 – VM reproduzierbar**
- `scripts/fetch-image.sh`: Image + `SHA512SUMS` von `cloud.debian.org/images/cloud/trixie/latest/`, Prüfsumme prüfen, bei Abweichung Abbruch.
- SSH-Schlüssel lokal erzeugen (`build/vm/`, in `.gitignore`).
- cloud-init (`vm/cloud-init/user-data`): Benutzer `admin` (SSH-Schlüssel, sudo) und `one` (Oberfläche, **kein** sudo, kein SSH), `PasswordAuthentication no`, `PermitRootLogin no`, nftables mit `policy drop` eingehend (nur SSH 22 erlaubt).
- QEMU: nur User-NAT, `hostfwd=tcp:127.0.0.1:2222-:22`.
- `make vm-up`, `make vm-ssh`, `make vm-destroy`.
- Test: SSH geht; Passwort-Login abgelehnt; `nft list ruleset` zeigt drop-Policy; Paketzahl gemessen.
- `docs/packages.md` mit Begründung je Paket.

**M2 – Sway headless + erste Kachel**
- Pakete prüfen und installieren: `sway`, `grim`, Webview (`cog` oder `chromium`), Schriften (so wenige wie möglich).
- Sway mit `WLR_BACKENDS=headless`, eine Kachel mit fester URL (lokale Testseite in der VM, kein Internet nötig), Screenshot per `grim` → `artifacts/`.
- RAM-Messung (PSS über `/proc/<pid>/smaps_rollup`) für cog und – zum Vergleich – Chromium. Entscheidung in `docs/webview.md`.

**M3 – Layout-Engine (Host, ohne VM)**
- `layout.py`: `compute(layout, output_rect, tiles) -> rects`, `next_free_slot(...)`. Fünf Layouts: `full`, `halves`, `thirds` (1/3 + 2/3), `columns` (3 × 1/3), `quarters` (2 × 2).
- Unit-Tests mit `unittest` (stdlib): keine Überlappung, lückenlose Abdeckung, ganzzahlige Pixel, Rundung, volles Raster, Layoutwechsel mit mehr Kacheln als Feldern (überzählige → Reiter).
- `urlcheck.py` + Tests (Schemas, Leer, Steuerzeichen, Länge).
- `make test`.

**M4 – Daemon, System-API, Shell**
- `sway_ipc.py` (eigene IPC-Implementierung), `compositor_sway.py`, `onehumanity_os`.
- HTTP auf 127.0.0.1, Token (`secrets.token_urlsafe(32)` = 256 Bit) im Fragment, Header `X-OneHumanity-Token`, Prüfung von Token (`compare_digest`), `Host` und `Origin`.
- Unix-Socket 0600 für `onectl` und Tests.
- Shell: HTML/CSS/JS, CSP `default-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'`.
- `docs/api.md`.
- VM-Tests: URL öffnen → Kachel im nächsten freien Feld (Position per `get_tree`), Layout per Kürzel und per Shell, `file:`/`javascript:`/`data:` abgelehnt, **eine Kachel ruft die API auf und scheitert**.

**M5 – Zwei Ausgaben**
- Headless: `swaymsg create_output` → zwei virtuelle Ausgaben. Kachel zwischen Ausgaben/Feldern verschieben. Ausgabe trennen (`output HEADLESS-2 disable` bzw. `unplug`) → Kacheln als Reiter auf der verbleibenden Ausgabe. Screenshots je Ausgabe.

**M6 – Arbeitsräume**
- `schema.py` (stdlib) + Tests: Version, Ausgaben, Layout-Namen, Felder, URLs (über `urlcheck`), Größen-/Anzahl-Grenzen, unbekannte Schlüssel ablehnen.
- Speichern/Laden über API; ungültige Dateien mit klarer Fehlermeldung abgelehnt (VM-Test).

**M7 – Autostart, sichtbarer Start, Doku**
- systemd-Unit startet Sway auf tty1 als `one` (mit `PAMName=login`, `TTYPath=/dev/tty1`) – ohne Display-Manager. Ergebnis M7: logind reichte (PAM-Sitzung). Seit E2 seatd ohne PAM, siehe `docs/packages.md`.
- `make vm-show`: QEMU mit Fenster (cocoa) zum selbst Bedienen.
- Messungen: RAM nach Start (0 / 1 / 4 Kacheln), Paketanzahl, Startzeit bis Shell (`systemd-analyze` + Zeitstempel des ersten Shell-Aufrufs an die API).
- `README.md`, `docs/security.md` (Angriffsflächen, offene Punkte).

**M8 – Pi Zero W (optional, zuletzt)**
- Erst recherchieren: welches Raspberry Pi OS Lite 32-bit (armhf) den Zero W noch unterstützt, ob `cog`/WPE für ARMv6 gebaut ist. Chromium für ARMv6 gilt als nicht mehr verfügbar – das prüfe ich, bevor ich es behaupte.
- Ziel nur eine Vollbild-Kachel. Kein Kompilieren ohne Rückfrage. Bei Misserfolg: dokumentieren und abbrechen.

**E0 – Umbenennung** (erledigt): One Humanity OS / `onehumanity-os` / `onectl`, Zustand in `~/.local/state/onehumanity-os/` mit einmaliger Migration. Details: `docs/umbenennung.md`.

**E1 – Befehle, Favoriten, aktuelle URL** (erledigt): Befehls-Register mit Schema-Prüfung, `onectl befehl`, Liste `/api/befehle`; Tastenkürzel rufen nur `onectl` auf; Favoriten in `favoriten.json`; aktuelle URL aus der `cog`-Ausgabe. Nicht umgesetzt, weil der Auftragstext fehlte: letzter Zustand, Vorlagen-Kachel, Layout-Editor.

**E2 – Sicherheits-Basis, Netzsperre** (Teil 1–2 erledigt): Profile dev/user, noexec-Mounts, kein Terminal/sudo, Sitzung über seatd, Netzsperre per cgroup + nftables. Bewertung eigener Kachel-Benutzer und Sway-IPC: `docs/security.md`. Nicht umgesetzt, weil der Auftragstext fehlte: Popups, zentrale Suche, Einstellungen, Dateien.

## 3b. Plan für den Rest von Erweiterung 1 und 2 (Auftragstexte: `docs/auftrag/`)

Stand: E0–E2 von Erweiterung 1 und F1–F2 von Erweiterung 2 sind fertig und grün (Commit d109ef5). E2 verlangt, dass E1 komplett ist – deshalb zuerst E3–E6, dann F3–F7.

**E3 – Letzter Zustand, sicherer Start** – ✅ erledigt (`zuletzt.py`, `test_zuletzt.py`, `test_e3.py` 24/24; Testschalter statt Absturz-URL, weil reproduzierbar)
- Arbeitsraum "Zuletzt" (gleiches Schema wie M6) bei jeder Zustandsänderung, gebündelt (höchstens 1 × pro Sekunde), atomar.
- Startzähler `start.json`: +1 beim Start, zurück auf 0 nach Shell geladen + 30 s ohne Absturz. Bei ≥ 2 gescheiterten Starts: leeres Raster, Hinweis in der Shell mit Knopf "Letzten Zustand trotzdem laden" (Befehl `zustand.laden`).
- Test: absichtlich fehlerhafte Kachel (Testseite, die den Daemon-Neustart auslöst – z. B. URL, die `cog` beim Laden abstürzen lässt, oder Testschalter, der den Daemon beim Wiederherstellen dieser Kachel beendet; ich prüfe, was echt reproduzierbar ist).

**Ziehen, runde Ecken, dynamische Aufteilungen (Wunsch während E3)** – ✅ erledigt
- Debians Sway kann keine runden Ecken (SwayFX ist nicht in Debian 13, geprüft mit `apt-cache policy swayfx`). Lösung: System-Ebene `ebene.py`, eigener Wayland-Client in reiner Standardbibliothek (`wayland.py`), wlr-layer-shell, durchklickbar; Ecken-Masken und runder Fokusrahmen.
- Alt+Ziehen: Sway meldet beim schwebenden Verschieben kein Ende (gemessen), deshalb Belegung `Mod1+button1 nop …` → Ebene fängt den Zeiger, zeigt Ziel- und Ausgangsfeld, meldet Start/Ziel → `core.drop_tile` (Tausch oder leeres Feld).
- Dock zeigt nur passende Aufteilungen (Feldzahl ≤ offene Kacheln), Symbole aus `layout_felder`.
- Tests: `test_ebene.py`, `tests/vm/test_ziehen.py` (22/22); virtueller Zeiger `tests/vm/zeiger.py` ohne Zusatzpaket (`wlrctl` kann nicht halten und wurde verworfen).

**E4 – Vorlagen-Kachel** – ✅ erledigt (`vorlage.py`, Seite `shell/vorlage.*`, Bearbeiten in der Suche statt in der Leiste – die Leiste ist seit dem Dock nur 52 px hoch; `test_vorlage.py`, `test_e4.py` 32/32)
- System-Kachel (eigene Seite vom Daemon, eigenes Token, nur lesender Endpunkt `GET /api/variablen`), läuft wie die Shell außerhalb der Web-cgroup.
- Whitelist: `zeit`, `datum`, `akku` (`/sys/class/power_supply`), `netz` (Standardroute/Link-Status), `arbeitsraum`, `layout`, `kacheln_anzahl`; fehlt ein Wert: "–". Nur `textContent`.
- Shell: Textfeld + klickbare Variablenliste; unbekannte Platzhalter als Fehler markiert.
- Tests: Web-Kachel liest weder Variablen noch Befehle; Vorlagen-Token öffnet keine Befehle; Script-Injektion im Vorlagentext bleibt Text.

**E5 – Layout-Format 12 × 12 und Editor** (erledigt)
- Layout = Liste von Rechtecken (x, y, b, h) in Einheiten; die fünf Standard-Layouts im selben Format (`thirds` = 0,0,4,12 + 4,0,8,12 usw.).
- Regeln (Unit-Tests): im Raster, keine Überlappung, ≥ 2 × 2, ≤ 9 Felder; Lücken erlaubt (Hinweis).
- Tiling oder Floating: Der Daemon setzt schon seit M4 jede Kachel als **Floating-Fenster mit exakter Position**. Damit geht jede Rechteck-Anordnung, auch solche, die Sways Tiling nicht abbilden kann. Ziehen/Größe ändern durch den Nutzer ist bereits unterbunden – bleibt so, wird dokumentiert.
- Editor in der Suche (Rechtecke aufziehen/löschen/speichern), eigene Layouts in einer Datei `layouts.json` mit Prüfung; Arbeitsräume bringen genutzte eigene Layouts mit.

**E6 – Doku und Messwerte** (RAM 0/1/4 Kacheln, Startzeit; Vergleich mit MVP).

**F3 – Popups** (erledigt, angepasst: cog öffnet keine Popup-Fenster, siehe `docs/webview.md`; `test_f3.py`) – zuerst prüfen, was `cog` 0.18 bei `window.open` und `<input type=file>` tut (eigenes Fenster? gleiches Fenster? blockiert?). Danach Teilung 60/40 entlang der längeren Seite, Reiter-Fallback unter 640 × 480, ein Popup-Bereich je Kachel, Zuordnung über PID. Domain im Rahmen nur, wenn sicher ermittelbar.

**F4 – Zentrale Suche als Dialog-Webview** (erledigt, Commit df4d511; Dock unten danach) (Wunsch vom 4.12., vorgezogen): Die Suchleiste der Shell wird eine eigene System-Webview (eigener Prozess, eigenes Token, außerhalb der Web-cgroup). Sie liegt unsichtbar bereit und wird per Taste in den Vordergrund geholt – zentriert über den Kacheln, wie ein Dialog (Escape oder Klick daneben schließt). Vorschläge aus Systemeinstellungen, Favoriten, offenen Kacheln und Webseiten (DuckDuckGo). Taste: Tab allein geht nicht – Webseiten brauchen Tab für Formulare; daher Super+Tab (und, wenn Sway 1.10 es zuverlässig kann, Super allein mit `--release`). Wird in der VM geprüft. Enter öffnet, Shift+Enter im aktiven Feld.

**F5 – Einstellungen** (erledigt: root-Dienst mit festen Befehlen, Einstellungs-Kachel, Suchmaschine wählbar; Ton in der VM geprüft, Helligkeit/WLAN/Energie auf Hardware ungetestet; `test_einstellungen.py`, `test_f5.py`) – eigener kleiner root-Dienst mit festen Befehlen nur über Unix-Socket (nur der Daemon darf verbinden). Backends nach Prüfung in der VM: WLAN `iwd` (D-Bus-API, Passwort nie als Argument), Ton ALSA oder PipeWire (schlankste, die funktioniert), Helligkeit `/sys/class/backlight`, Energie `systemctl`/sysfs. Test-Backend für "nicht verfügbar". Auf echter Hardware ungetestet – wird gekennzeichnet.

**F6 – Dateien** (erledigt, `test_dateien.py`, `test_dateien_api.py`, `test_f6.py`; Downloads und Uploads gehen mit cog nicht, PDF ohne Vorschau – siehe `docs/webview.md`) – System-Kachel, Wurzel `~/Dateien` mit "Eingang", Pfad-Prüfung (keine `/`, `..`, Steuerzeichen; aufgelöster Pfad innerhalb, `O_NOFOLLOW`/`openat`), Papierkorb 30 Tage, Vorschau Bild/PDF/Text. Downloads der Kacheln nach "Eingang" (prüfen, wie `cog` Downloads behandelt).

**F7 – Doku, Messwerte, offene Sicherheitspunkte** (erledigt: Messwerte in `docs/webview.md`, Doku in `api.md`, `security.md`, `shortcuts.md`, `packages.md`, `CLAUDE.md`).

**W – Werbeblocker** (erledigt): uBlock-Origin-Standardlisten (+ Peter Lowe) als DNS-Sperre mit dnsmasq vor resolved, täglich aktualisiert. Entscheidung und Messwerte (WebKit-Filter verworfen) in `onehumanity_os/adblock.py` und `docs/security.md`.

**D – Design** (erledigt): heller, ruhiger Look im Apple-Stil, 12 px Abstand zwischen den Kacheln und zum Rand (in der reinen Layout-Funktion, `ONEHUMANITY_GAP`), Schrift Inter, runde Bedienelemente in der Shell. Runde Fensterecken kann Debians Sway nicht (nur der Fork swayfx, nicht in Debian). Gelöst mit der eigenen System-Ebene (`ebene.py`, Layer-Shell): Sie zeichnet die runden Ecken und den Fokusrahmen über die Kacheln.

**D2 – Startbild** (erledigt): Weltherz (`startbild/herz.svg`) hell auf Schwarz, darunter ein runder Fortschrittsbalken; Plymouth-Script-Thema, Bilder erzeugt `startbild/bilder.py` bei der Installation (nur Standardbibliothek). Kernel-Zeile `quiet splash … plymouth.ignore-serial-consoles` (sonst zeigt Plymouth wegen der seriellen Konsole nur Text). Die Sitzung beendet Plymouth mit `--retain-splash`: kein Konsolen-Text zwischen Startbild und Oberfläche.

**Leiste → Dock** (erledigt, Wunsch vom 4.12.): Die Kopfleiste ist weg. Unten bleibt ein rundes Dock mit Suche-Knopf, Aufteilungen und Favoriten; Adresse, offene Kacheln, Arbeitsräume, Favoriten merken/entfernen liegen in der Suche. (Seit G wieder „Leiste“ genannt und erweitert, siehe G.)

**G – Vollständigkeit** (erledigt, Wunsch vom 4.12., selbstständig entschieden):
- **Desktops statt Reiter:** Mehr Kacheln als Felder → weitere Desktops im gewählten Layout, ein Rest je Kachel ein Einzel-Desktop (`layout.seiten`, reine Funktion). `Super+Tab` / `Super+Shift+Tab`, Befehle `seite.weiter`, `seite.zurueck`, `seite.zeigen`. Sichtbar ist immer der Desktop der aktiven Kachel. Sways eigene Fokus-Meldungen ändern die Wahl nicht (Kachel ohne Fenster wartet bis 10 s; Fokus auf verdeckter Kachel geht zurück) – Befund aus M5 (Ausgabe trennen).
- **Leiste:** Uhr (Zone vom System), Ein/Aus (Neu starten/Ausschalten neben dem Knopf), Einstellungen; Farbe, Form (schwebend/breit), Datum, Sekunden, Animationen, Ort und Reihenfolge jedes Elements einstellbar (`leiste.py`, `leiste.setzen`). Rechtsklick öffnet die Einstellungen. Eigene Animations-Hilfe `shell/bewegung.js` (FLIP, Web Animations API).
- **Einstellungen:** Hintergrund zwischen den Kacheln, Akzentfarbe, Abstand; Tastatur; Zeitzone (über den root-Dienst, `timedatectl`); Geräte-Infos. Reihenfolge der Karten: Ton, Helligkeit, WLAN zuerst (wie GNOME, Windows, macOS).
- **Apps** (`docs/apps.md`): Notizen und Rechner als eigene System-Kacheln (offline); CryptPad, Excalidraw, diagrams.net, OpenStreetMap, Wikipedia als Web-Kacheln. Hinweis in der Leiste, was nach dem Schließen bleibt. Keine Bildbearbeitung (cog: kein Öffnen, kein Download).
- **Sauberes Ende:** Ein angeforderter Stopp gilt als Erfolg (vorher stand die Sitzung nach jedem Stopp auf „failed“).
- **Start:** Keine GRUB-Zeilen („Loading Linux …“) mehr vor dem Startbild (`quiet_boot`). Die Suche blitzt beim Hochfahren nicht mehr auf: Sway zeigt ihr Fenster kurz, bevor der Daemon es versteckt, darum bleibt die Seite bis zur ersten Öffnung unsichtbar. Geprüft mit einer Bildschirmaufnahme beim Neustart (`artifacts/boot-*.png`). Offen: Beim Übergang Plymouth → Sway flackert es einmal kurz (Herz, schwarz, dasselbe Herz, schwarz – zusammen etwa 0,4 s, dann die Oberfläche). Abhilfe wäre `plymouth deactivate` vor Sway und `plymouth quit --retain-splash` erst nach Sways erstem Bild; das braucht einen festen root-Befehl und ändert, wann der Start als fertig gilt – nicht umgesetzt.
- Tests: `tests/unit/test_desktops.py`, `test_leiste.py`, `test_apps.py`; VM: `test_g1.py` (Desktops, Leiste, Einstellungen), `test_g2.py` (Apps).

**Entschieden:** Standard-Suchmaschine DuckDuckGo. Reihenfolge: W, D, D2, F4 (Suchdialog), dann E3–E6, dann F3, F5–F7.

**Offene Fragen an dich** (beantwortet: 1 = DuckDuckGo; 2 und 3 = OK)
1. Standard-Suchmaschine für "Im Web suchen" (Vorschlag: DuckDuckGo).
2. F5 braucht neue Pakete (`iwd`; für Ton ggf. `alsa-utils` oder `pipewire`/`wireplumber`) und einen Dienst, der als root läuft. Einverstanden, wenn jedes Paket in `docs/packages.md` begründet ist?
3. Reihenfolge wie oben: E3–E6 zuerst, dann F3–F7?

## 3c. Freier App-Store – Web-Apps aus GitHub (Auftrag: `docs/auftrag/app-store.md`)

Stand 5.12.: Erweiterung 2 (F1–F7) ist fertig. Vor dem ersten Schritt laufen `make test` und `make vm-test` komplett (Voraussetzung laut Auftrag). **Umsetzung erst nach deinem OK.**

**Geprüft (nicht geraten), 5.12.**
- `topic:` funktioniert in `search/repositories`: `topic:pwa topic:static-site` → 467 Treffer, alle mit beiden Topics. `topic:onehumanity-app` → **0 Treffer** – der Store ist leer, bis Repos das Topic tragen.
- Limits ohne Anmeldung (Antwort-Header): Suche 10 pro Minute (`x-ratelimit-resource: search`), alle anderen API-Abfragen 60 pro Stunde (`core`).
- Release-Dateien haben in der API ein Feld `digest: "sha256:…"` (geprüft an einem Release von `cli/cli`: stimmt mit der eigenen SHA-256 des Downloads überein). Quell-Archive (zipball) haben keins → nicht installierbar.
- Download: `github.com/<besitzer>/<repo>/releases/download/<tag>/<datei>` → 302 → `release-assets.githubusercontent.com` (signierte Adresse). Dateien eines Tags liefert die Contents-API (`api.github.com`, base64) oder `raw.githubusercontent.com`.
- **cog 0.18.5 hat `--dir-handler=SCHEMA:PFAD`** (eigenes URL-Schema für einen Ordner). In der VM in einem eigenen Headless-Sway geprüft: Origin `oneapp://a`, sicherer Kontext, localStorage geht; App B sieht im **selben** Profil die Daten von App A nicht; eine CSP als `<meta>` setzt WebKit durch (erlaubte Domain erreichbar, andere blockiert, Verstöße gemeldet); `..`, `%2e%2e` und `..%2f` kommen nicht aus dem Ordner. Grenze: Das Schema kann **keine eigenen Antwort-Header** setzen → CSP nur als `<meta>`.
- dnsmasq 2.91 in der VM ist mit `nftset` gebaut: Hosts für den Daemon lassen sich per DNS in ein nft-Set eintragen (GitHubs IP-Adressen wechseln, feste Listen veralten).
- Der Daemon braucht heute kein Internet (nur der Werbeblocker lädt Listen, eigener Dienst und Benutzer).

**Entscheidungen (laut Auftrag)**
- **Auslieferung über das cog-Schema `oneapp://<app-id>/`** – kein App-Server, keine Port-Ausnahme in der Netzsperre. Jede App-Kachel bekommt `--dir-handler=oneapp:<Ordner der aktuellen Version>`: Der Prozess kann nur Dateien seiner eigenen App lesen. App-Kacheln sind Web-Kacheln (cgroup `web`, Sandbox an, Profil auf tmpfs, keine Daemon-API). Der Daemon erlaubt `oneapp://` nur für installierte Apps, nur in ihrer eigenen Kachel; überall sonst bleibt es bei `http:`/`https:`.
- **CSP aus dem Manifest** als `<meta http-equiv="Content-Security-Policy">`, beim Installieren als erstes Element (nach dem Doctype) in jede HTML-Datei gesetzt. Weil `<meta>` nur HTML-Dokumente schützt: nur erlaubte Dateitypen (Liste), SVG mit Script, Event-Attributen oder `foreignObject` wird abgelehnt, kein XML/XSLT.
- **App-Kennung** = `<besitzer>-<repo>` klein (nur `a-z0-9-`, höchstens 63 Zeichen) → eigener Origin je App, gleich über alle Versionen.
- **Paket** = genau eine Release-Datei `onehumanity-app.zip`. Der Daemon lädt sie, prüft die SHA-256 gegen den `digest` von GitHub (und gegen die im Dialog bestätigte) **vor** dem Entpacken. Maßgeblich ist das Manifest im Paket; weicht es vom angezeigten ab (z. B. andere Domains), bricht die Installation ab.
- **Ablage**: `~/.local/state/onehumanity-os/apps/<app-id>/<version>/` (Mount `noexec`), dazu `apps.json` mit aktueller und vorheriger Version (Schema-Prüfung beim Laden). Zurück = vorherige Version wird wieder aktuell.
- **GitHub** nur im Daemon (Standardbibliothek: `urllib`, `ssl`, `json`), nur HTTPS, Weiterleitungen nur zu Hosts aus der Liste, feste Größen- und Zeitlimits, Ergebnisse 10 Minuten zwischengespeichert. Die Store-Seite spricht nur mit dem Daemon (strenge CSP, nur `textContent`, keine READMEs).

**Schritte** (jeder mit Unit- und VM-Tests, eigener Commit)
- **A1 Paket prüfen und entpacken** (reine Funktionen): Manifest-Schema, CSP-Bau, sicheres Entpacken (absolute Pfade, `..`, `\`, Symlinks, doppelte Namen, verschlüsselte Einträge, Steuerzeichen, Typen-Liste, SVG-Prüfung, Grenzen beim Schreiben gezählt statt den Zip-Angaben geglaubt), Ziel erst in einem Zwischenordner, dann atomar umbenannt. Tests mit bösartigen Archiven (Pflicht).
- **A2 App-Kacheln**: Start mit `--dir-handler`, Ausnahme in `urlcheck` nur für installierte Kennungen, Navigation aus der App heraus wird wie bisher geprüft; installierte Apps in Suche und App-Raster; `app.entfernen`, `app.zuruecksetzen`. VM-Test mit zwei lokalen Test-Apps: eigener Origin, keine gegenseitigen Daten, CSP blockiert fremde Domains, Daemon-API unerreichbar.
- **A3 GitHub-Anbindung**: `store.suchen(text)`, `store.details(repo)`, `app.installieren(repo, release)`, `app.aktualisieren(name)`; Limit-Fehler (403/429) mit Wartezeit aus `Retry-After` bzw. `X-RateLimit-Reset`. Basis-Adresse nur im Profil dev auf den Testserver umstellbar (Test-Antworten ohne echtes Netz: Suche, Limit, Repo ohne Manifest, Script in der Beschreibung, falsche Prüfsumme, Weiterleitung auf fremden Host).
- **A4 Netz des Daemons**: nur `api.github.com`, `github.com`, `release-assets.githubusercontent.com` (+ `raw.githubusercontent.com`, siehe Frage 6) über dnsmasq-`nftset` und eine Regel für die cgroup des Dienstes; die Regeln der Web-cgroup bleiben unverändert. VM-Test: Daemon erreicht `example.com` nicht.
- **A5 Store-Kachel** (System-Kachel, eigenes Token, Rolle `store`): Suche bei Enter oder nach 500 ms Pause, Treffer (Name, Beschreibung, Sterne, Aktualisierung, Lizenz, Release ja/nein, Manifest gültig ja/nein), Feld „Repo-Adresse direkt eingeben“ mit Warnung „unbekannte Quelle“, Bestätigung mit Quelle, Release, Prüfsumme und Domains; „Im App-Store suchen“ in der zentralen Suche. Nicht-statische Repos: kurze Erklärung statt Knopf.
- **A6 Updates**: Prüfung beim Öffnen des Stores und einmal täglich (eine API-Abfrage je App), Angebot im Store; geänderte Domains werden vor der Bestätigung hervorgehoben; die vorherige Version bleibt.
- **A7 Doku**: `CLAUDE.md`, `docs/api.md`, `docs/security.md` (offener Punkt: App-Daten liegen auf dem Gerät, später Datendienst), `docs/packages.md` (erwartet: kein neues Paket).

**Offene Fragen an dich**
1. **Größenlimit**: Vorschlag 50 MB Download, 200 MB entpackt, höchstens 5 000 Dateien, 50 MB je Datei, Pfadtiefe 16. Begründung: typische statische Web-Apps haben 1–20 MB (mit Schriften und Bildern); genug Luft, aber 10 Apps brauchen selbst im schlimmsten Fall nur 2 GB (VM: 5,5 GB frei). Gezählt wird beim Entpacken, damit Zip-Bomben früh abbrechen.
2. **Paket-Regel**: genau eine Datei `onehumanity-app.zip` je Release; Prüfsumme nur aus GitHubs `digest` (gibt es für Uploads seit Mitte 2025; ältere Releases würden abgelehnt). Einverstanden – oder zusätzlich eine Datei `onehumanity-app.zip.sha256` erlauben?
3. **CSP-Strenge**: `script-src 'self'` (kein Inline-Script, kein `eval`), `style-src 'self' 'unsafe-inline'`, WebAssembly nur mit `"wasm": true` im Manifest, keine Frames, keine Plugins. Ältere „einfache“ Apps mit Inline-Script laufen dann nicht. OK?
4. **App-Daten**: Ich lese „liegen auf dem Gerät“ als dauerhaft: je App ein eigener Ordner auf der Platte (wie der Browser-Cache, ein Prozess je App – ein zweites Öffnen holt die offene Kachel nach vorn), gelöscht mit `app.entfernen`. Oder wie Web-Kacheln heute: weg beim Schließen?
5. **Limit 60 Abfragen pro Stunde**: Release und Manifest automatisch nur für die ersten 5 Treffer prüfen, die übrigen erst in den Details. OK?
6. **Manifest vor der Installation** über `raw.githubusercontent.com` lesen (kostet keine API-Abfrage, ein vierter Host) oder über die Contents-API (nur drei Hosts, kostet Abfragen)? Vorschlag: `raw`.
7. **Version** im Manifest muss zum Release-Tag passen (ohne führendes `v`)? Vorschlag: ja.
8. **Echter Test**: Es gibt noch kein Repo mit `topic:onehumanity-app`. Die VM-Tests laufen mit Test-Antworten. Für eine echte Vorführung braucht es ein öffentliches Repo mit Topic und Release – soll ich eine kleine Beispiel-App samt Paket vorbereiten, die du unter deinem Konto veröffentlichst? (Ich veröffentliche nichts selbst.)

## 4. Repo-Struktur (geplant)

```
Makefile  PLAN.md  CLAUDE.md  README.md  .gitignore
daemon/      onehumanity_os, sway_ipc.py, compositor_sway.py, layout.py, urlcheck.py, schema.py, api_*.py, tiles.py, onectl
shell/       index.html, shell.css, shell.js
tests/unit/  test_layout.py, test_urlcheck.py, test_schema.py, test_api_auth.py
tests/vm/    Testskripte, die per SSH in der VM laufen
vm/          cloud-init/, qemu-Skripte (Image, Seed, Schlüssel → gitignored)
artifacts/   Screenshots, Messwerte (gitignored bis auf .gitkeep)
docs/        packages.md, api.md, webview.md, security.md
```

## 5. Was ich von dir brauche

1. OK für diesen Plan (oder Änderungen).
2. OK für `brew install qemu` auf dem Host (kein sudo).
