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
- **Tastenkürzel**: Sway-`bindsym` startet nichts (`nop`), Sway meldet die Belegung über IPC, der Daemon führt den Befehl aus (seit 7.12.; vorher rief jedes Kürzel `onectl` auf). So spricht auch hier nur der Daemon mit Sway.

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
- `make vm-show`: QEMU sichtbar (cocoa) zum selbst Bedienen; seit 5.12. als Vollbild in Full HD (`VM_VOLLBILD=off`: im Fenster).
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
- **Leiste:** Uhr (Zone vom System), Ein/Aus (Menü als eigene Pille neben dem Dock, verdeckt nichts), Einstellungen; Farbe, Form (schwebend/breit), Datum, Sekunden, Animationen, Ort und Reihenfolge jedes Elements einstellbar (`leiste.py`, `leiste.setzen`). Rechtsklick öffnet die Einstellungen. Eigene Animations-Hilfe `shell/bewegung.js` (FLIP, Web Animations API).
- **Plus in freien Feldern** (Wunsch vom 5.12.): Jedes freie Feld – ohne Kachel jedes Feld des Layouts – zeigt ein Plus mit Hover wie eine Kachel; ein Klick öffnet die Suche über dem Feld, und was sie öffnet, kommt dorthin. Zeichnet die vorhandene System-Ebene (eigener Hand-Zeiger, kein Cursor-Thema). Eine erste Fassung als eigene Webview je Bildschirm wurde verworfen: rund 140 MiB mehr und nur für den ganz leeren Bildschirm.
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

Stand 5.12.: Erweiterung 2 (F1–F7) ist fertig. Vor dem ersten Schritt laufen `make test` und `make vm-test` komplett (Voraussetzung laut Auftrag). **Freigegeben am 5.12. („Ja, App-Store zuerst“): Umsetzung mit meinen Vorschlägen zu allen 8 Fragen (jede Antwort lässt sich noch ändern).**

**Stand 5.12. abends: A1–A7 erledigt** (1559927, f67b22b + 7658dd2, b6b6983, 397efed, 5fc285a, 4f209c4, 8836f60). Geprüft: `make test` 809 grün (Python 3.9 auf dem Host, 3.13 in der VM); `make vm-test` komplett grün (950 Prüfungen plus M1/M7, darin `test_a2`–`test_a6` mit 70, 26, 28, 23 und 21 Prüfungen; Lauf vor cb1e0c3). Screenshots `a2-*`, `a3-1`, `a5-*`, `a6-*`. Nichts gepusht.
- **Lücke gefunden und geschlossen (A7):** Die CSP hält eine Navigation der ganzen Seite nicht auf. Ohne Filter lud eine App eine fremde Website und hätte Daten in der Adresse mitschicken können (in der VM geprüft). Jetzt bekommt jede App-Kachel einen Inhaltsfilter von WebKit (`cog --content-filter`): `http(s):` und `ws(s):` gesperrt, nur die Domains aus dem Manifest frei; eine gesperrte Seite zeigt die (englische) Fehlerseite von cog. Kann cog den Filter nicht übersetzen, läuft es ohne ihn weiter: Der Daemon beendet die Kachel, sobald cog das meldet (kurzes Zeitfenster, in der VM etwa 80 ms).
- **Beispiel-App** (Frage 8): `beispiele/zaehler/` mit Anleitung zum Veröffentlichen; ob das Paket die Prüfung besteht, prüft `make test`.
- **Ungetestet:** echtes GitHub (alle VM-Tests laufen gegen den Testserver); die tägliche Update-Prüfung in Echtzeit (nur Unit-Test); die Beispiel-App als installierte App in der VM; WebSocket-Freigaben aus dem Manifest in der VM; ein Popup per echtem Mausklick.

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

**Schritte** (jeder mit Unit- und VM-Tests, eigener Commit; alle erledigt, Commits siehe Stand oben)
- **A1 Paket prüfen und entpacken** (reine Funktionen): Manifest-Schema, CSP-Bau, sicheres Entpacken (absolute Pfade, `..`, `\`, Symlinks, doppelte Namen, verschlüsselte Einträge, Steuerzeichen, Typen-Liste, SVG-Prüfung, Grenzen beim Schreiben gezählt statt den Zip-Angaben geglaubt), Ziel erst in einem Zwischenordner, dann atomar umbenannt. Tests mit bösartigen Archiven (Pflicht).
- **A2 App-Kacheln**: Start mit `--dir-handler`, Ausnahme in `urlcheck` nur für installierte Kennungen; Navigation aus der App heraus: Der Daemon übernimmt in einer App-Kachel nur Adressen der eigenen App, seit A7 sperrt ein Inhaltsfilter alles außer den Domains aus dem Manifest; installierte Apps in Suche und App-Raster; `app.entfernen`, `app.zuruecksetzen`. VM-Test mit zwei lokalen Test-Apps: eigener Origin, keine gegenseitigen Daten, CSP blockiert fremde Domains, Daemon-API unerreichbar.
- **A3 GitHub-Anbindung**: `store.suchen(text)`, `store.details(repo)`, `app.installieren(repo, release)`, `app.aktualisieren(name)`; Limit-Fehler (403/429) mit Wartezeit aus `Retry-After` bzw. `X-RateLimit-Reset`. Basis-Adresse nur im Profil dev auf den Testserver umstellbar (Test-Antworten ohne echtes Netz: Suche, Limit, Repo ohne Manifest, Script in der Beschreibung, falsche Prüfsumme, Weiterleitung auf fremden Host).
- **A4 Netz des Daemons**: nur `api.github.com`, `github.com`, `release-assets.githubusercontent.com` (+ `raw.githubusercontent.com`, siehe Frage 6) über dnsmasq-`nftset` und eine Regel für die cgroup des Dienstes; die Regeln der Web-cgroup bleiben unverändert. VM-Test: Daemon erreicht `example.com` nicht.
- **A5 Store-Kachel** (System-Kachel, eigenes Token, Rolle `store`): Suche bei Enter oder nach 500 ms Pause, Treffer (Name, Beschreibung, Sterne, Aktualisierung, Lizenz, Release ja/nein, Manifest gültig ja/nein), Feld „Repo-Adresse direkt eingeben“ mit Warnung „unbekannte Quelle“, Bestätigung mit Quelle, Release, Prüfsumme und Domains; „Im App-Store suchen“ in der zentralen Suche. Nicht-statische Repos: kurze Erklärung statt Knopf.
- **A6 Updates**: Prüfung beim Öffnen des Stores und einmal täglich (eine API-Abfrage je App), Angebot im Store; geänderte Domains werden vor der Bestätigung hervorgehoben; die vorherige Version bleibt.
- **A7 Doku**: `CLAUDE.md`, `docs/api.md`, `docs/security.md` (offene Punkte 23–26, darunter: App-Daten liegen auf dem Gerät, später Datendienst), `docs/packages.md` (kein neues Paket), `docs/app-paket.md`. Dazu der Inhaltsfilter für App-Kacheln und die Beispiel-App (siehe Stand oben).

**Offene Fragen an dich** (seit 5.12. gelten die Vorschläge als angenommen, siehe oben)
1. **Größenlimit**: Vorschlag 50 MB Download, 200 MB entpackt, höchstens 5 000 Dateien, 50 MB je Datei, Pfadtiefe 16. Begründung: typische statische Web-Apps haben 1–20 MB (mit Schriften und Bildern); genug Luft, aber 10 Apps brauchen selbst im schlimmsten Fall nur 2 GB (VM: 5,5 GB frei). Gezählt wird beim Entpacken, damit Zip-Bomben früh abbrechen.
2. **Paket-Regel**: genau eine Datei `onehumanity-app.zip` je Release; Prüfsumme nur aus GitHubs `digest` (gibt es für Uploads seit Mitte 2025; ältere Releases würden abgelehnt). Einverstanden – oder zusätzlich eine Datei `onehumanity-app.zip.sha256` erlauben?
3. **CSP-Strenge**: `script-src 'self'` (kein Inline-Script, kein `eval`), `style-src 'self' 'unsafe-inline'`, WebAssembly nur mit `"wasm": true` im Manifest, keine Frames, keine Plugins. Ältere „einfache“ Apps mit Inline-Script laufen dann nicht. OK?
4. **App-Daten**: Ich lese „liegen auf dem Gerät“ als dauerhaft: je App ein eigener Ordner auf der Platte (wie der Browser-Cache, ein Prozess je App – ein zweites Öffnen holt die offene Kachel nach vorn), gelöscht mit `app.entfernen`. Oder wie Web-Kacheln heute: weg beim Schließen?
5. **Limit 60 Abfragen pro Stunde**: Release und Manifest automatisch nur für die ersten 5 Treffer prüfen, die übrigen erst in den Details. OK?
6. **Manifest vor der Installation** über `raw.githubusercontent.com` lesen (kostet keine API-Abfrage, ein vierter Host) oder über die Contents-API (nur drei Hosts, kostet Abfragen)? Vorschlag: `raw`.
7. **Version** im Manifest muss zum Release-Tag passen (ohne führendes `v`)? Vorschlag: ja.
8. **Echter Test**: Es gibt noch kein Repo mit `topic:onehumanity-app`. Die VM-Tests laufen mit Test-Antworten. Für eine echte Vorführung braucht es ein öffentliches Repo mit Topic und Release – soll ich eine kleine Beispiel-App samt Paket vorbereiten, die du unter deinem Konto veröffentlichst? (Ich veröffentliche nichts selbst.) → **Vorbereitet:** `beispiele/zaehler/`, Schritte in der README dort.

## 3d. Erweiterung 3 – Anzeige-Baukasten (Auftrag: `docs/auftrag/erweiterung-3.md`)

**Voraussetzung nicht erfüllt (Stand 5.12.) – Umsetzung erst nach deinem OK.**
- `make test`: 528 Tests grün (Stand `ba933c6`, mit Schritt 9).
- `make vm-test`: Der letzte Gesamtlauf vor Schritt 9 war grün (21 Suiten); Schritt 9 einzeln 30/30. Ich habe die Suite jetzt nicht neu gestartet, weil die VM gerade für den Einrichtungs-Assistenten (Schritt 10) läuft. Dessen Sitzung lässt die Suite am Ende komplett laufen.
- **Der App-Store ist noch nicht gebaut.** Sein Plan (3c) wartet auf dein OK und Antworten auf 8 Fragen. Laut Auftrag halte ich deshalb an. Dieser Plan liegt nur bereit, damit du beide zusammen freigeben kannst (Frage 1).

**Geprüft (nicht geraten)**
- Vorlagen-Kachel (E4): `vorlage.py` kennt 7 Variablen (Whitelist) und zerlegt Text in Teile (`zerlegen`). Werte speichert sie zwischen: die Zeit immer frisch, den Rest höchstens alle 5 s. `GET /api/variablen` (Rolle `vorlage`) liefert nur Teile und Werte des einen Vorlagentexts. Der Baukasten erweitert diese Liste und diesen Endpunkt, er ersetzt sie nicht.
- Webview: cog 0.18.5 mit WPE WebKit 2.48.3 (`docs/webview.md`).
- Schriften sind schon installiert: Inter (`fonts-inter-variable`) und DejaVu (`fonts-dejavu-core`, kommt mit cog). Es braucht kein neues Paket. Ob DejaVu Sans Mono dabei ist, bestätige ich in G3 mit `fc-list`.
- CSP der System-Seiten: `style-src 'self'`, also keine `<style>`-Blöcke und keine Inline-Styles. Der Layout-Editor setzt Positionen deshalb per CSSOM.
- `tests/vm/test_g1.py` und `test_g2.py` gibt es schon (Meilenstein G „Vollständigkeit“).

**Entscheidungen**
- **Ansicht = Daten, kein Code.** Beispiel:
  ```json
  {"version": 1, "name": "Küche", "stil": "minimal-dunkel",
   "bausteine": [{"typ": "uhr", "x": 0, "y": 0, "breite": 12, "hoehe": 7,
                  "parameter": {"art": "digital", "sekunden": false}}]}
  ```
  - Prüfung im neuen Modul `onehumanity_os/anzeige.py` (nur Standardbibliothek, wie `schema.py`).
  - Raster 12 × 12, keine Überlappung, jeder Baustein mindestens 1 × 1, höchstens 24 Bausteine.
  - Texte höchstens 200 Zeichen, ohne Steuer- und Richtungszeichen.
  - Unbekannte oder doppelte Schlüssel, Typen und Parameter sind Fehler. Die Meldung nennt die Stelle, z. B. `bausteine[3].parameter.variable: unbekannt`.
  - Eine Datei hat höchstens 64 KiB.
  - Name: 1–64 Zeichen; erlaubt sind Buchstaben (auch Umlaute), Ziffern, Leerzeichen und `. + - _`.
  - Gespeichert in `anzeigen.json` im Zustandsverzeichnis (`0600`, atomar, `O_NOFOLLOW`), höchstens 50 Ansichten. Beim Laden wird alles geprüft; eine ungültige Datei wird beiseitegelegt und gemeldet (wie `layouts.json`).
- **Bausteine**: nur die 6 aus dem Auftrag, mit festen Parametern.

  | Baustein | Parameter |
  |---|---|
  | `text` | `text` mit Platzhaltern `{name}` wie in E4 (unbekannte bleiben Text, der Baukasten markiert sie); `groesse` klein/mittel/groß; `ausrichtung` links/mitte/rechts |
  | `uhr` | `art` digital oder analog; `sekunden` an/aus |
  | `datum` | `format`: `lang` („Samstag, 5. Dezember 2026“), `mittel` („Sa., 5. Dez.“), `kurz` („05.12.2026“), `iso` („2026-12-05“) oder `wochentag` |
  | `wert` | `variable` (nur Variablen mit Zahl), `beschriftung`, `einheit` |
  | `balken`, `ring` | `variable` (nur Prozentwerte: `cpu_last`, `ram_last`, `speicher_frei`, `akku`), `beschriftung` |

  Fehlt ein Wert, zeigt der Baustein „–“; Balken und Ring bleiben leer.
- **Variablen**: eine gemeinsame Whitelist für die Vorlagen-Kachel und die Anzeige, jeweils mit Text und Zahl (`{"text": "85 %", "zahl": 85}`, sonst `null`). Der Daemon speichert die Werte im angegebenen Takt zwischen; Quellen und Takt kommen in `docs/api.md`.

  | Variable | Quelle | Takt |
  |---|---|---|
  | `zeit`, `datum` | Uhr der Seite (Zeitzone vom Daemon) | Sekunde bzw. Minute |
  | `cpu_last` | `/proc/stat` (Differenz zweier Messungen) | 2 s |
  | `ram_last` | `/proc/meminfo` (`MemAvailable`) | 2 s |
  | `temperatur` | `/sys/class/thermal/thermal_zone*/temp`, höchster Wert; ohne Sensor `null` | 5 s |
  | `netz`, `arbeitsraum`, `layout`, `kacheln_anzahl` | wie bisher | 5 s |
  | `akku` | `/sys/class/power_supply` (wie bisher, jetzt auch als Zahl) | 30 s |
  | `laufzeit` | `/proc/uptime` | 60 s |
  | `speicher_frei` | `os.statvfs(~/Dateien)` | 60 s |
- **Stil = reine CSS-Datei mit Schema-Prüfung.** So lässt sich ein Stil später ebenso installieren.
  - Genau eine Regel `.stil-<name> { --a-…: Wert; }`.
  - Nur Variablen aus einer festen Liste: Farben für Hintergrund, Fläche, Text, leisen Text, Akzent und Spur; Schrift; Schriftgrößen; Abstand; Ecken; Linie.
  - Erlaubte Werte: `#rrggbb`, `Npx` und Schriften aus einer Liste (Inter, DejaVu Sans, DejaVu Sans Mono, DejaVu Serif).
  - Verboten: `url(`, `@`-Regeln und andere Selektoren. Eine Datei hat höchstens 4 KiB.
  - Der Daemon prüft die Datei, bevor er sie ausliefert.
  - Startstile: `minimal-hell`, `minimal-dunkel`, `mono`, `warm` und `one-humanity`. Bei `one-humanity` sind die Farben als **PLATZHALTER** markiert, auch im Baukasten.
  - Kontrast-Test (Unit-Test): Jede Textfarbe erreicht auf jeder Fläche, auf der sie vorkommt, mindestens 4,5:1 nach WCAG.
- **Web Components ohne Shadow DOM** (Light DOM), damit die strenge CSP bleibt.
  - `oh-text`, `oh-uhr`, `oh-datum`, `oh-wert`, `oh-balken` und `oh-ring` liegen in einer Datei `shell/anzeige-bausteine.js`. Anzeige-Kachel und Vorschau im Baukasten nutzen sie gemeinsam.
  - Jede Komponente hat `setzen(parameter)` und `aktualisieren(werte, jetzt)`, aber keinen eigenen Timer.
  - Analoge Uhr und Ring sind SVG über `createElementNS`. Texte setzt die Seite nur per `textContent`, Größen per CSSOM.
- **Eine Schleife je Anzeige**:
  - Ein `setTimeout` im kleinsten Takt der benutzten Bausteine (1 s nur bei einer Uhr mit Sekunden). Werte holt sie nur, wenn ihr Takt fällig ist.
  - Pause bei `visibilityState === "hidden"`. Ob WPE das für Fenster im Scratchpad meldet, prüfe ich in G2 in der VM.
  - Falls nicht, meldet der Daemon die Sichtbarkeit: Die pausierte Seite wartet mit einer einzigen Long-Poll-Anfrage, bis sie wieder sichtbar ist.
- **Anzeige-Kachel**:
  - System-Kachel `{"art": "anzeige", "name": …}` mit eigenem Token und Rolle `anzeige`.
  - Sie darf **nur** `GET /api/variablen?ansicht=NAME` lesen. Die Antwort enthält die Ansicht, den Stilnamen, die Werte der benutzten Variablen und die Zeitzone.
  - Kein Zugriff auf Befehle; sie läuft nicht in der Web-cgroup.
  - Im Arbeitsraum steht sie wie die Vorlagen-Kachel, ohne Token (Schema-Erweiterung).
- **Baukasten-Kachel**:
  - System-Kachel `{"art": "baukasten"}`, Rolle `baukasten`.
  - Sie liest Vorlagen, Ansichten, Stile und den Baustein-Katalog (`GET /api/anzeigen`) und holt Werte für die Vorschau.
  - Ihr Entwurf liegt im Daemon (`PUT /api/anzeigen/entwurf`, geprüft). `anzeige.speichern(name)` speichert diesen Entwurf, wie `aufteilung.speichern`. So passt die Befehlsform aus dem Auftrag, und die Fehlermeldung kommt immer vom Schema.
  - Bedienung: Rechteck aufziehen mit Maus oder Tastatur (Pfeile, Umschalt+Pfeile, Entf), Formular je Typ, Stilwahl, Live-Vorschau mit denselben Komponenten.
- **Export und Import**:
  - `anzeige.exportieren(name)` schreibt `~/Dateien/Eingang/<name>.anzeige.json` (Namensregeln der Dateien-Kachel).
  - `anzeige.importieren(ordner, datei)` liest über `dir_fd` und `O_NOFOLLOW` höchstens 64 KiB und prüft mit demselben Schema.
  - Der Baukasten listet passende Dateien aus „Dateien“, wie die Bildwahl des Sperrbildschirms.
- **Ruhebildschirm**:
  - Hat eine Ausgabe keine Kachel, zeigt sie die gewählte Ansicht über der Fläche und unter der Leiste. Die Ansicht ist keine Kachel und zählt nicht mit.
  - Je Ausgabe eine eigene Webview, erst bei Bedarf gestartet. Ist sie 60 s versteckt, wird sie beendet (spart je etwa 130 MiB).
  - Sperre und Einrichtung verdecken sie wie alles andere.
  - Die Wahl liegt in den Einstellungen (neuer Bereich „Ruhebildschirm“), Befehl `ruhebildschirm.setzen(name | aus)`.
- **Befehle, Suche, Favoriten**:
  - Befehle aus dem Auftrag: `anzeige.oeffnen`, `anzeige.speichern`, `anzeige.entfernen`, `anzeige.stil_setzen`, `ruhebildschirm.setzen`.
  - Zusätzlich: `baukasten.oeffnen [name]`, `anzeige.exportieren`, `anzeige.importieren`.
  - Die Suche findet Ansichten und Vorlagen („Anzeige: Uhr groß“, „Neue Anzeige bauen“, „Anzeige bearbeiten: …“).
  - Favoriten bekommen den Typ `anzeige` (Schema-Erweiterung in `favorites.py`).

**Meilensteine** (Namen wie im Auftrag; die Testdateien heißen `test_anzeige_*.py`, weil `test_g1/g2.py` schon belegt sind)
- **G1** – Datenmodell und Variablen:
  - `anzeige.py` mit Schema und Speicher, Variablen mit Text und Zahl, `GET /api/variablen?ansicht=`.
  - Unit-Tests für jede Regel: Überlappung, unbekannter Typ oder Parameter, zu langer Text, doppelte Schlüssel, manipulierte Datei.
  - Variablen-Tests mit nachgebautem `/proc` und `/sys`.
- **G2** – Komponenten und Schleife:
  - VM: Custom Elements und `visibilityState` im Scratchpad prüfen.
  - Fehlender Wert zeigt „–“, Script-Text erscheint als Text.
  - CPU messen, bevor und nachdem die Anzeige versteckt wird.
- **G3** – Stile: Format mit Prüfung, die 5 Stile, Kontrast-Test, `fc-list`.
- **G4** – Vorlagen: die 4 Vorlagen und 20 Screenshots (`artifacts/g4-<vorlage>-<stil>.png`), die ich selbst ansehe.
- **G5** – Baukasten:
  - VM: Bauen mit echter Maus und Tastatur. Ungültiges Speichern zeigt den Grund.
  - Export und Import; eine manipulierte Datei wird abgelehnt.
- **G6** – Ruhebildschirm, Befehle, Suche, Favoriten, mit VM-Test.
- **G7** – Messung und Doku:
  - Messung mit allen 6 Bausteinen, sichtbar und pausiert: Speicher (PSS) mit `pss.py`, CPU aus `/proc/<pid>/stat`. Ergebnis in `docs/webview.md`.
  - Doku: `CLAUDE.md`, `docs/api.md`, `docs/shortcuts.md`, `docs/security.md` und `docs/packages.md` (erwartet: kein neues Paket).

**Offene Fragen an dich** (1 beantwortet am 5.12.: erst der App-Store; 2 und 3 offen)
1. **Reihenfolge**: Laut Auftrag kommt der App-Store zuerst; er wartet noch auf dein OK zu 3c. Technisch hängt der Baukasten nicht vom App-Store ab, ich bereite nur das Stil-Format für später vor. Soll ich nach deinem OK erst den App-Store (A1–A7) und dann G1–G7 bauen? Oder den Baukasten vorziehen?
2. **Farben „One Humanity“**: Ich brauche fünf Farben als #rrggbb: Hintergrund, Fläche, Text, leiser Text und Akzent. Alternativ eine Vorlage, aus der ich sie ableite. Im Repo gibt es nur das Weltherz-Logo (hell auf Schwarz), aber keine Palette. Bis zur Antwort nehme ich markierte Platzhalter.
3. **Ruhebildschirm ab Werk**: aus (mein Vorschlag, damit nichts ungefragt läuft) oder gleich die Vorlage „Ruhebildschirm“?

## 3e. Wünsche vom 5.12. – Stand

Stand 5.12. abends: alles aus den Nachrichten vom 5.12. ist umgesetzt, außer Upload-Ansicht (wartet auf deine Entscheidung); der App-Store ist inzwischen auch fertig (Abschnitt 3c). Geprüft: `make test` 577 grün, `make vm-test` komplett grün (747 Prüfungen plus M1/M7, kein Traceback im Journal), `make vm-test-user` grün (frische VM im Profil user). Nichts gepusht.

| Wunsch | Stand | Geprüft |
|---|---|---|
| Kein Flackern beim Start | ✅ erledigt (cc74c3a): Plymouth wird vor Sway nur abgeschaltet (`deactivate`) und erst nach der ersten Seite mit `--retain-splash` beendet (fester root-Befehl `startbild.ende`). | Start Bild für Bild aufgenommen (QMP): Herz, ein schwarzes Bild, dann die Oberfläche. Unit-Tests für den Befehl. Am Abend erneut beim ersten Start mit Einrichtung aufgenommen: Firmware, Herz mit Balken, ein schwarzes Bild, dann die Einrichtung – kein Desktop dazwischen (`artifacts/s12-start-ablauf.png`). Kein automatischer VM-Test. |
| Standardfarben Schwarz/Weiß | ✅ erledigt (204406c): Hintergrund Schwarz, Akzent Weiß, Leiste Schwarz mit feinem Rand. | `test_design.py`, `test_g1.py` |
| Akku und Bluetooth in der Leiste | ✅ umgesetzt (204406c): Symbol nur, wenn es das Gerät gibt; ein Klick öffnet den passenden Bereich der Einstellungen. | Unit-Tests mit Attrappen (`test_geraete.py`, Bluetooth in `test_einstellungen.py`). **Auf echter Hardware ungetestet:** Die VM hat weder Akku noch Bluetooth-Adapter. |
| Jedes Symbol optional, alles per Webview erreichbar | ✅ erledigt (204406c, ec98bc7): Jedes Element der Leiste lässt sich ausblenden und verschieben; die Suche findet jeden Bereich der Einstellungen. Symbole überarbeitet (Lupe, Zahnrad, Netzwerk). | `test_leiste.py`, `test_g1.py` |
| Einstellungen als moderne Webview | ✅ erledigt (ec98bc7): Seitenleiste mit Filter, zehn Bereiche, drei Breiten, Deutsch/Englisch ohne Neuladen. | `test_f5.py`, Screenshots `s4-einstellungen-*.png` |
| Sperrbildschirm: schlicht, runde Ecken, keine Nutzernamen, eigenes Hintergrundbild, im Ein/Aus-Menü | ✅ erledigt (42fcb81, a9f5184, 557aafa, 9489a7f, 3befaea, 421b115) | `test_sperre.py`, `test_sperrmodus.py`, VM `test_sperre.py`, Screenshots `s5-*.png` |
| Browser darf Cache schreiben | ✅ erledigt (864fbb8, 56c3a4f): je Website ein Ordner auf der Platte, zusammen höchstens 512 MiB; leeren und abschalten in den Einstellungen. | `test_webcache.py`, VM `test_cache.py`, Screenshots `c6-*.png` |
| Aufteilung per Ziehen ändern und als eigene Ansicht speichern | ✅ erledigt (a8765cd, edf54fe, 834dc75, ba933c6): Knopf in der Leiste und Super+R, Ränder ziehen mit Einrasten, Speichern unter einem Namen. | `test_teilungen.py`, `test_aufteilung.py`, VM `test_aufteilung.py`, Screenshots `s9-*.png` |
| Einrichtung beim ersten Start | ✅ erledigt (df4fc4c, 0dbb519, d7eb7db, d4a4628), am 6.12. verschlankt (0072eb7, aea93ea, c5f634a, 1578181): Seite 1 „Willkommen“ = Sprache, darunter Tastatur und Zeitzone schon passend vorbelegt (je „Ändern“, nötig ist das nicht). WLAN nur ohne Kabel. Passwort freiwillig und nur, solange keins gesetzt ist. „Alles bereit“ zeigt nur Super+Leertaste. Die Uhrzeit holt die Seite still aus dem Netz (kein Schritt, keine Meldung). Dunkel/Hell ist raus, Schwarz/Weiß bleibt Standard. Mit Kabel 3 Seiten statt 5, mit WLAN 4 statt 6. In den Einstellungen erneut startbar. | `test_einrichtung.py` (45 Unit-Tests), `make test` 935 OK; Vorschau im Browser von 640 × 400 bis 1920 × 1080 ohne Rollen (`s13-einrichtung-einfach.png`). VM `test_einrichtung.py` 44/44 in WPE (nur mit Tasten durchgeklickt, beginnt wie ein echter erster Start ohne gewählte Tastatur; Screenshots `s10-neu/`, Bogen `s13-einrichtung-vm.png`). `make vm-test-user`: Die frische VM im Profil user zeigt beim Start die Einrichtung (`e2-user-profil.png`, alter Ablauf). **WLAN-Schritt auf echter Hardware ungetestet** (die VM hat kein WLAN). |
| Upload über das eigene Dateisystem (Upload-Ansicht) | ⏸ wartet auf deine Entscheidung: A = WebKitGTK-Starter, B = cog bleibt | – |
| Web-Apps aus GitHub lokal installieren (App-Store) | ✅ erledigt (A1–A7, 1559927 bis 8836f60): Store-Kachel mit Suche, Installation nur des gezeigten Releases nach Bestätigung, Updates, Zurück, Entfernen; jede App mit eigenem Origin, CSP und Inhaltsfilter. Details in Abschnitt 3c. | `make test`, VM `test_a2`–`test_a6`, Screenshots `a2-*`, `a3-1`, `a5-*`, `a6-*`. **Mit echtem GitHub ungetestet** (nur Testserver). |
| Nebenbei: Traceback beim Herunterfahren (System-Ebene und Sway enden zugleich) | ✅ behoben (cbb6a80) | 4 Unit-Tests |
| Nebenbei (6.12.): zwei Wettläufe beim Beenden – das Profil einer Kachel blieb liegen; bei Neustart oder Ausschalten ging die letzte Änderung verloren, die System-Ebene starb mitten im Herunterfahren und wurde neu gestartet | ✅ behoben (de883d1 bis 8dca2dc, auf main 541f598 rebased): Das Profil einer Kachel löscht der Daemon erst, wenn kein Prozess der Kachel mehr lebt: die ganze Prozessgruppe von cog (Netz-Prozess, bwrap, Web-Prozess) und bei Web-Kacheln auch ihre cgroup (S2). Lebt nach der Frist noch etwas, SIGKILL an die Gruppe bzw. `cgroup.kill`; was übrig bleibt, steht im Log. Beide Units: `KillMode=mixed`, `TimeoutStopSec=22`. SIGTERM geht nur an den Daemon, und der beendet der Reihe nach: letzten Stand sichern, dem Starter „sauber“ melden (U3), Fenster höflich schließen (auch den Hinweis „Was ist neu?“) und alle Webviews abwarten, System-Ebene, Sway. Zusammen höchstens 18,5 s, ohne etwas neu zu starten. Sway endet per SIGTERM, denn IPC `exit` ließ Sway 1.10.1 nach dem geordneten Beenden jedes Mal abstürzen (Code -11, nicht weiter untersucht). `test_aufteilung` wartet vor dem Neustart nicht mehr. | Vor dem Rebase (Basis 96aabe9): `make test` 960 grün (Python 3.9 und 3.12), neue Tests in `test_beenden.py`, `test_tiles.py`, `test_ebene.py`, `test_zuletzt.py`. VM `test_beenden.py` 42/42: viermal ändern und sofort anhalten. Danach war der neue Stand da, es gab keine Warnung der System-Ebene, alle Profile hatte der Daemon gelöscht, und systemd musste nichts beenden; ein Stopp dauert 0,5–1 s (`artifacts/beenden-nach-neustart.png`). `make vm-test` auf dem Endstand komplett grün (1103 Prüfungen, mit `test_u3` und `test_m7`). Neustart der tty1-Sitzung: „Beendet: 3 Webviews, Profile gelöscht, Sway Code 0“, kein automatischer Neustart. Nach dem Rebase: 1400 Unit-Tests grün (Python 3.9 und 3.12, dazu Reihenfolge Sichern → „sauber“ → Webviews, Budget mit der Meldung, Reste in der cgroup), VM-Tests kompilieren; **in der VM noch nicht gelaufen** (`make vm-test` in U8). **Nicht abgesichert:** Eine Kachel, die während des Beendens noch über die API geöffnet wird, beendet erst systemd (SIGKILL). **Nebenbefund:** `test_suche` scheiterte am 6.12. vormittags mehrmals („hhhhhttp://…“). Ursache gefunden und behoben, siehe nächste Zeile. |
| Nebenbei (6.12.): `test_suche` zeitweise rot bei „Adresse + Enter“ – nach Escape oder Enter hing die Taste in der versteckten Suche | ✅ behoben (a941a2c, a1bc7dd): Die Suche schloss beim Drücken (Escape, Enter) und gab den Tastaturfokus sofort an die Kachel. Das Loslassen ging dann an die Kachel, und cog 0.18.5 wiederholte die Taste in der versteckten Suche ohne Ende (cog hört bei Fokusverlust nicht damit auf). Nachgestellt wie mit einer echten Tastatur (ein wtype-Aufruf, Taste 100–150 ms gehalten) geschah das jedes Mal: Nach Escape schloss die nächste Suche sofort wieder, nach Enter führte sie den ersten Vorschlag von selbst aus. Mit wtype (lässt nach etwa 2 ms los) war es ein Wettlauf; jeder wtype-Aufruf hat eine eigene Belegung, und so wurde aus der hängenden Taste erst „ “, dann „h“. Jetzt merkt sich die Such-Seite gedrückte Tasten und gibt den Fokus erst nach dem Loslassen ab (höchstens 1 s); unsichtbar wird sie sofort wie bisher. `test_suche` prüft zusätzlich gehaltenes Escape und Enter (ein wtype-Aufruf wie eine echte Tastatur, Taste 150 ms gehalten). | Nachgestellt ohne Zusatzlast: 2 von 28 Runden falsch, mit der Korrektur 0 von 20. Gehaltenes Escape: 1 Anfrage `suche.schliessen` statt 36–89. Gegenprobe mit der alten Such-Seite: beide neuen Prüfungen rot. `test_suche` 29/29 in 10 von 10 Läufen, unter Last je 5 von 5 (Host mit 8 Dauerschleifen, Last bis 10,8; VM mit 2 Dauerschleifen). Gegenprobe der anderen Sitzung in ihrer VM mit 3840 × 2160: mit main c911a97 lief nach gehaltenem Enter der erste Vorschlag von selbst, mit der Korrektur nicht. `make vm-test` auf a1bc7dd: 1244 Prüfungen bis zum Abbruch in `test_hinweis`, davon 1 rot (siehe Nebenbefund); den Rest ab dort einzeln: `test_sprung` 13/13, `test_u7b` 26/26, `test_beenden` 42/42, M7 15/15. Zusammen 1340 Prüfungen (U8: 1336, dazu 4 neue in `test_suche`), danach tty1-Sitzung aktiv. `make test` 1400 grün (Python 3.9 und 3.12). **Ungetestet:** Tippen auf einer echten Tastatur (etwa im Fenster von `make vm-show`). **Nicht abgesichert:** Schließt der Daemon die Suche selbst, während eine Taste gedrückt ist (Klick auf eine Kachel bei gedrückter Taste), hängt die Taste weiter; der eigentliche Fehler liegt in cog. **Nebenbefund:** Die Prüfung „Favorit über die Suche gefunden und geöffnet“ öffnet in Wahrheit `https://A.html` (die Adresse steht vor dem Favoriten), und `endswith("/A.html")` merkt das nicht; so seit F4. `test_hinweis` „Klick auf den Hinweis: Inbox offen“ wackelt: rot zweimal mit dieser `suche.js` und einmal mit der von c911a97, grün einmal mit dieser. Der Test klickt 0,2–0,4 s nach „gezeigt“; vermutlich hat `hinweis.js` (verzögertes Skript) den Klick-Handler da noch nicht angehängt, der Klick verpufft, und nach genau 8 s geht der Hinweis von selbst (Journal). Nicht behoben. |

**Seit 5.12.:** `make vm-show` startet als Vollbild mit 1920 × 1080. Geprüft auf einem Full-HD-Bildschirm: bevorzugter Modus in der VM 1920x1080, Bildschirmfoto 1920 × 1080, Sitzung läuft. **6.12.:** Mit `VM_XRES=3840 VM_YRES=2160` läuft die VM im Vollbild wirklich mit 3840 × 2160 (144 Hz, Sway-Skalierung 1). Weil das System keine Skalierung hat, ist dann alles etwa halb so groß wie unter macOS (`artifacts/zeigen-4k.png`). Auf einem Retina-Bildschirm bekäme die VM im Vollbild vermutlich die Bildschirmgröße in Punkten (ungetestet). Ohne Fenster (Tests) bleibt es bei 1280 × 800. **Bekannt (nur im sichtbaren QEMU-Fenster, vor dem 5.12.):** Auf einem Retina-Mac meldet QEMU die Fenstergröße in Punkten statt in Pixeln. Die VM läuft im Fenster deshalb mit 640 × 400 statt 1280 × 800 (`/sys/class/drm/card0-Virtual-1/modes`: 640x400 bevorzugt). Ein Neustart im Fenster bleibt dann in der UEFI-Firmware hängen (edk2: `ASSERT GraphicsConsoleDxe … MaxColumns >= 80 && MaxRows >= 25`); Abhilfe: Fenster schließen und `make vm-show` neu. Ohne Fenster (alle Tests) läuft die VM mit 1280 × 800. Kein Fehler des Systems; Abhilfe in `vm/qemu-up.sh` offen.

## 3f. Ergänzung Stromsparen (Auftrag: `docs/auftrag/stromsparen.md`)

Stand 5.12.: **Freigegeben am 5.12. („Ja, freigeben“), mit meinen Vorschlägen zu allen Fragen:** S0 wird mitgebaut; Ton (10 Pakete) kommt mit S3, Video und FFmpeg nur auf deinen Wunsch; die Zielhardware bleibt offen, bis du ein Gerät nennst (bis dahin bleibt alles Hardware-Abhängige als ungetestet markiert). **Umsetzung nach dem App-Store** (fertig seit 5.12. abends), danach Erweiterung 3. Vor dem ersten Schritt laufen `make test` und `make vm-test` komplett (Voraussetzung laut Auftrag). „Arbeitsraum“ im Auftrag heißt hier: Desktop in der Leiste (`core.seite`).

**Stand 5.12. abends: S0 fertig.** Einstellungen › Energie › „Bildschirm aus“: nie, 1, 2, 5, 10, 15 oder 30 min, Standard 10. Gedimmt wird nach der halben Zeit: mit Hintergrundbeleuchtung auf 30 % der Helligkeit, ohne sie (VM, externer Monitor) mit einer schwarzen Fläche der System-Ebene (60 % Deckung), durch die Eingaben gehen. Jede Eingabe weckt. Befehle `bildschirm.automatisch` und `energieprofil.setzen`; Dienst-Befehl `energie.profil` (platform_profile → EPP → Governor). Geprüft: `make test` 842 grün (Python 3.9 und 3.12); VM `test_s0.py` 24/24 (dimmt nach 30 s, Ausgabe nach 60 s aus, die Maus weckt, die Einstellung bleibt nach einem Neustart); `make vm-test` komplett grün (970 Prüfungen, 0 fehlgeschlagen). Screenshots: `artifacts/s0-1-gedimmt.png`, `artifacts/s0-2-wach.png`. **Auf echter Hardware ungetestet:** Energie-Profile und Dimmen über die Hintergrundbeleuchtung (die VM hat beides nicht; die Profil-Zeile bleibt dort ausgeblendet). Weiter mit S1.

**Stand 5.12. abends: S1 fertig.** Erkennung im 3-s-Takt des Gerätestatus (`geraete.stromlage`, Feld `geraete.strom` im Zustand): Systemakku, Gehäuse und Netzteil nach den Regeln oben. Ein Akku, der lädt, zählt immer als Netzteil (Widerspruch in der Firmware). Dieselbe Netzteil-Regel gilt jetzt auch für die Akku-Anzeige der Leiste: USB-C und Ladepad zählen mit, Zubehör nicht. Einstellung `stromsparen` (Standard automatisch), Befehl `stromsparen.setzen`, Variablen `stromsparen` und `netzteil`. Stand im Zustand und in `GET /api/einstellungen`: `{"modus", "wirksam", "stark", "grund", …}`. Einstellungen › Energie: Auswahl Aus/An/Automatisch und die Zeile mit Stand und Grund. **S1 schaltet noch keine Maßnahme** – „Aktiv“ heißt bis S3–S5 nur: die Regel greift. Geprüft: `make test` 863 grün (Python 3.9 und 3.12), Test-Backend mit Systemakku, Peripherie-Akku, Wechsel Akku/Netzteil, Mini-PC mit falsch gemeldetem Akku, USB-C, Ladepad. VM `test_s1.py` 17/17: „Automatisch“ ist aus („kein Systemakku“), echter Klick auf „An“, Variablen, Rollen, Suche, Neustart. `test_e4.py` kennt die zwei neuen Variablen. Screenshots: `artifacts/s1-1-automatisch-aus.png`, `artifacts/s1-2-an.png`. **Auf einem echten Laptop ungetestet:** Akku, Netzteil-Wechsel und Gehäusetyp. Weiter mit S2.

**Stand 6.12. kurz nach Mitternacht: S2 fertig.** Jede Web-Kachel (auch App-Kacheln) läuft in ihrer eigenen cgroup `web/tile-<id>.<n>`, alles andere in `kern` (`cgroups.py`).
- **Aufbau:** Der Daemon zieht beim Start selbst nach `<Dienst>/kern`, vor dem ersten Kindprozess. Sway, Leiste, Suche, System-Ebene und System-Kacheln erben das. Danach gibt er den cpu-Regler an die Kinder weiter (`cgroup.subtree_control` des Dienstes und von `web`); darauf baut das Drosseln in S4. Jeder Start einer Kachel bekommt eine neue cgroup.
- **Warum kein `DelegateSubgroup=` in der Unit:** Die Units gehören zu keiner Version. Eine ältere Version nach einem Rücksprung (U3) erwartet den Daemon direkt in der cgroup des Dienstes. systemd legt diese cgroup bei jedem Start neu an, auch beim Neustart nach einem Absturz (in der VM mit einer Test-Unit geprüft). Was der Daemon einrichtet, bleibt also nicht für eine ältere Version stehen.
- **Netzsperre:** `cgexec.py` tritt nur in eine cgroup direkt unter `web` ein, sonst Exit 126 (fail-closed), und prüft danach wie bisher den eigenen Pfad. Die nft-Regeln bleiben gleich: Sie prüfen den Vorfahren auf Ebene 3 und greifen damit in jeder Kachel-cgroup.
- **Aufräumen:** Nach dem Ende von cog wartet der Daemon höchstens 3 s, bis die cgroup leer ist (`cgroup.events`), sonst `cgroup.kill`. Erst dann löscht er cgroup und Profil. Beim Schließen tötet er nach der Frist die ganze cgroup, auch WebKit-Prozesse in eigener Sitzung (bwrap).
- **Nebenbei gefunden:** dnsmasq (DNS-Ziel der VM-Tests, E2) hält für unbeantwortete Anfragen UDP-Sockets auf zufälligen Ports offen. Nach meinen Einzeltests meldete M1 einen davon als „lauschend“ und brach den Gesamtlauf ab. M1 nimmt jetzt genau diese aus: UDP, Prozess dnsmasq, Port aus `ip_local_port_range`. Fremde UDP-Ports meldet M1 weiter (gegengeprüft mit zwei Test-Sockets).

Geprüft:
- `make test`: 956 grün (Python 3.9 und 3.12).
- VM `test_s2.py` 27/27: Aufbau nach Start und nach Neustart; zwei Kacheln in zwei cgroups, jede mit allen ihren WebKit-Prozessen; Einstellungen (System-Kachel) in `kern`; Schließen und SIGKILL auf cog räumen cgroup, Profil und Prozesse ab; nach dem Neustart keine alte Kachel-cgroup.
- Alle Netzsperre-Proben auf die neuen cgroups umgestellt und grün: `test_e2` 64/64 (rohe Sockets aus einer Kachel-cgroup; ein Ziel außerhalb von `web` ergibt Exit 126), `test_a4` 28/28, `test_a2` 70/70, `test_u2`.
- `make vm-test` komplett grün: 1090 Prüfungen, 0 fehlgeschlagen.

**Noch offen:** Das Profil user (`make vm-test-user`) habe ich mit S2 noch nicht neu gebaut; das hole ich nach, sobald die VM frei ist (erledigt am 6.12. früh, siehe S6). Ohne cpu-Regler im Kernel läuft alles weiter, nur ohne Drosseln – das ist nur im Unit-Test geprüft.

**Stand 6.12. nachts: S3a fertig (Einfrieren), S3b (Ton) wartet auf Frage 5.**
- **Einfrieren** (`einfrieren.py`, Takt in eigenem Thread): jede Sekunde, solange Stromsparen wirkt, sonst alle 5 s. Eine Web- oder App-Kachel, die seit 30 s nicht sichtbar ist, bekommt `cgroup.freeze = 1`; im Journal steht „tile-… eingefroren (seit N s nicht sichtbar)“. Nicht sichtbar: anderer Desktop, gesperrt, unter der Einrichtung, Bildschirm aus. Leiste, Suche und System-Kacheln liegen in `kern` und frieren nie ein.
- **Auftauen** vor dem Zeigen (`core._apply`, bevor Sway das Fenster umlegt), beim Einschalten des Bildschirms (nur die dann sichtbaren Kacheln), vor dem Beenden (`tiles.stop`, vor jedem Signal) und im Takt, sobald Stromsparen nicht mehr wirkt. Auf dem Bildschirm erscheint nie eine Meldung.
- **Ausnahme Ton, Mikrofon, Kamera:** geprüft alle 5 s und noch einmal direkt vor dem Einfrieren. Quellen: `owner_pid` in `/proc/asound/…/status` und offene Geräte der Kachel-Prozesse (`/dev/snd/pcmC*D*[pc]`, `/dev/video*`); über dmix nennt `/proc/asound` nur das erste Programm. Solange ein Gerät offen ist, beginnt die Wartezeit immer neu.
- **Fehler, den die VM gefunden hat:** War eine Kachel kürzer als ein Takt sichtbar, fror der Takt sie gleich wieder ein („seit 40 s“). Jetzt setzt der Kern beim Verstecken den Zeitpunkt „zuletzt sichtbar“. Vor dem Einfrieren prüft der Takt unter dem Lock des Kerns noch einmal Sichtbarkeit und diesen Zeitpunkt.
- **Ton (S3b), Korrektur meiner Annahme vom 5.12.:** Die 10 Ton-Pakete reichen nicht. WebKit spielt jeden Ton über `autoaudiosink`, und das steckt in `gstreamer1.0-plugins-good`. Mit base + alsa bleibt der AudioContext „suspended“; im Log steht „GStreamer element autoaudiosink not found“. Ton gibt es also nur mit dem Paket, das du für Video zurückgestellt hast → Frage 5. Bis dahin installiere ich nichts, und `one` bekommt die Gruppe `audio` nicht. Die Dev-VM ist wieder im ausgelieferten Stand.
- **Kamera und Mikrofon (nebenbei geprüft):** WebKit bietet Seiten `getUserMedia` an. Testaufbau in der VM: ein Aufnahmegerät (ALSA-Loopback `snd-aloop`, nur für den Test geladen), base + alsa und `one` in der Gruppe `audio`. Damit lehnt cog die Anfrage ab (`NotAllowedError`); mit `--set-permissions=all` bekam die Seite das Mikrofon. Deshalb steht `--set-permissions=none` jetzt ausdrücklich in `tiles.WEBVIEW`. Das war schon cogs Standard und gilt auch für Standort und Benachrichtigungen. Dazu gibt es einen Unit-Test, eine VM-Prüfung, eine Regel in `CLAUDE.md` und eine Zeile in `docs/security.md`. Drei Test-Muster haben die Befehlszeile von cog genau verglichen; sie erlauben jetzt weitere Optionen.

Geprüft:
- `make test`: 1001 grün (Python 3.9 und 3.12), davon 44 in `test_einfrieren.py`:
  - reine Entscheidung;
  - Ton-Erkennung mit nachgebautem `/proc`;
  - Takt mit falscher Uhr;
  - Kern: Sichtbarkeit, System-Kacheln nie, Auftauen vor dem Zeigen, Bildschirm an und aus, Vorhang;
  - Stop taut auf.
- VM `test_s3.py` 32/32:
  - Ohne Stromsparen friert in 33 s nichts ein.
  - Bei „An“ frieren Zähler und A in etwa 4 s ein, die sichtbare Kachel B nicht.
  - Zurück auf Desktop 1: sofort aufgetaut, Fenster in 0,1 s am Platz. Die Seite lädt nicht neu; Zählerstand und Eingabe „hallo“ bleiben.
  - Wieder unsichtbar: nach 20 s läuft sie noch, nach 30,7 s ist sie eingefroren und der Zähler steht.
  - Stromsparen aus: aufgetaut in 0,9 s. Wieder an: nach 5 s wieder eingefroren.
  - Eine eingefrorene Kachel schließen: cgroup in 0,1 s weg, Profil und Prozesse ebenso.
  - Das Mikrofon bleibt zu, cog läuft mit `--set-permissions=none`.
  - Screenshot: `artifacts/s3-1-aufgetaut.png`.

**Noch offen:**
- Der VM-Test „Kachel mit Ton wird nicht eingefroren“ braucht Ton (Frage 5). Bis dahin decken Unit-Tests mit nachgebautem `/proc` die Ausnahme ab.
- Kamera: ungetestet, die VM hat keine.
- `make vm-test-user` mit S2 und S3 folgt (erledigt am 6.12. früh, siehe S6).

`make vm-test` komplett grün mit S2, S3 und den neuen Einrichtungs-Änderungen aus main zusammen: 1155 Prüfungen, 0 fehlgeschlagen.

**Stand 6.12. nachts: S4 fertig (Drosseln).**
- **Regel:** Derselbe Takt wie das Einfrieren (`einfrieren.py`). Solange Stromsparen wirkt, bekommt jede Web- oder App-Kachel ohne Fokus `cpu.max = 25000 100000`: Alle Prozesse der Kachel zusammen bekommen höchstens ein Viertel eines Kerns.
- **Fokus:** Die Kachel mit Fokus (`core.focused_tile`, auch während die Suche offen ist) hat nie eine Grenze. Der Kern hebt sie beim Fokuswechsel sofort auf, bei Wahl wie bei Klick. Die vorige Kachel drosselt der Takt nach höchstens 1 s. Vorher prüft er unter dem Lock des Kerns den Fokus neu.
- **Ausnahmen:** Ton, Mikrofon oder Kamera schützen. Es ist dieselbe Prüfung wie beim Einfrieren, jetzt auch für sichtbare Kacheln ohne Fokus.
- **Weiteres:** Beenden hebt die Grenze auf. Ohne cpu-Regler (`cgroups.einrichten`) wird nie gedrosselt, `kern` nie.
- **Abweichung vom Plan:** Auch unsichtbare Kacheln ohne Fokus werden gedrosselt, bis sie nach 30 s einfrieren. Sonst bekäme eine Kachel beim Verstecken 30 s lang wieder volle CPU.
- **CPU-Messung** (VM, Tabelle in `docs/webview.md`): Die Dauer-Animation ohne Fokus braucht ohne Stromsparen 144 % eines Kerns, mit Stromsparen 24 % (57,8 statt 3,8 Bilder/s). Eine gedrosselte leichte Seite läuft normal. **Der Wert 25 % bleibt.**

Geprüft:
- `make test`: 1020 grün (Python 3.9 und 3.12). Davon 19 neu für S4:
  - Regel und Schreiben von `cpu.max`;
  - Takt: Fokuswechsel, nur solange Stromsparen wirkt, Ton schützt, Ton eben erst begonnen, inzwischen Fokus oder beim Beenden, unsichtbar erst gedrosselt und dann eingefroren, ohne cpu-Regler nie;
  - Kern: Fokus in den Kandidaten, Wahl und Klick heben die Grenze sofort auf;
  - Beenden hebt sie auf.
- VM `test_s4.py` 20/20:
  - Zwei Kacheln: die Animation ohne Fokus, die Zähler-Seite mit Fokus.
  - Ohne Stromsparen 144 %. Mit „An“ nach 1,1 s gedrosselt, dann 24 %. Der Kernel hat in jeder Periode gedrosselt, die Animation läuft weiter.
  - Fokus auf die Animation: Ihre Grenze ist sofort weg, die Zähler-Seite ist nach 1,0 s gedrosselt und läuft normal weiter (5 Meldungen, Zähler +20 in 5 s). Mit Fokus wieder 145 %.
  - Stromsparen aus: Grenze weg nach 1,0 s.
  - `kern` nie begrenzt. Das Journal nennt beide Richtungen.
  - Screenshot: `artifacts/s4-1-gedrosselt.png`.
- S4 kam nach dem vollen VM-Lauf dazu. Der nächste volle Lauf prüft es mit.

**Stand 6.12. früh: S5 fertig (stärkere Maßnahmen im Akkubetrieb).**
- **Regel:** Solange Stromsparen wirkt und das Gerät am Akku läuft (`stark`), gilt „Bildschirm aus“ nach höchstens 2 min, gedimmt nach 1 min, auch statt „nie“; eine kürzere eigene Einstellung bleibt. Dazu Profil „Sparen“ und Helligkeit −20 Prozentpunkte (mindestens 5 %), beides nur, wenn das Gerät es hat. Am Netzteil kommt zurück: das gespeicherte Profil (sonst das von vorher) und die Helligkeit von vorher. Was der Nutzer inzwischen selbst geändert hat, bleibt. `einstellungen.json` ändert sich dabei nicht.
- **Umschalten:** im 3-s-Takt des Gerätestatus und sofort nach `stromsparen.setzen`. Profil und Helligkeit setzt ein eigener Thread über den Einstellungs-Dienst; beim Start wartet er bis zu 30 s auf den Dienst.
- **Neustart mitten im Akkubetrieb** (beim Schreiben der Doku selbst gefunden, eigener Commit): Was umgestellt ist, merkt sich der Daemon jetzt in `stromsparen-stark.json` (`0600`, geprüft). Vorher hätte jeder Neustart am Akku die Helligkeit noch einmal um 20 Punkte gesenkt, und am Netzteil wäre der eigene Wert nicht zurückgekommen. Außerdem konnte beim Start das gespeicherte Profil das „Sparen“ gleich wieder überschreiben.
- **Testschalter** `ONEHUMANITY_TESTSCHALTER_STROM` (nur Profil dev, absoluter Pfad): Akku, Netzteil und Gehäusetyp aus einem Ordner. So spielt die VM einen Laptop am Akku.

Geprüft:
- `make test`: 1041 grün (Python 3.9 und 3.12), davon 16 neu für S5:
  - Regeln;
  - Umschalten am Akku und zurück, nur solange Stromsparen wirkt;
  - Profil und Helligkeit mit einem falschen Dienst: selbst geändert bleibt, gedimmt ändert nur den Wert fürs Wecken;
  - Dienst fehlt, kommt später, neuer Stand beim Warten;
  - Neustart am Akku (nicht doppelt) und am Netzteil (nimmt zurück), Startreihenfolge des Profils, kaputte Merk-Datei.
  - Sieben davon scheitern am Code vor der Korrektur.
- VM `test_s5.py` 16/16 (Laptop am Akku über den Testschalter):
  - Stromsparen wirkt, die stärkeren Maßnahmen sind an (Zustand und Journal).
  - Eigene Einstellung 10 min: gedimmt nach 61 s, aus nach 121 s; die Maus weckt.
  - Netzteil eingesteckt: stärkere Maßnahmen aus, Stromsparen wirkt weiter; nach 70 s ohne Eingabe noch hell und an.
  - Keine Warnung zu Profil oder Helligkeit; aufgeräumt.
  - Screenshots: `artifacts/s5-strom-1-akku-gedimmt.png`, `artifacts/s5-strom-2-netzteil-hell.png` (die Leiste zeigt den gespielten Akku mit 60 %).
- **Nur auf einem echten Laptop testbar:** Profil, Helligkeit und Akku. Die VM hat nichts davon; geprüft ist das nur mit dem falschen Dienst.

**Stand 6.12. früh: S6 fertig – Stromsparen ist komplett, soweit es ohne Ton und ohne Zielgerät geht.**
- **Doku (989a90f):**
  - `CLAUDE.md`: Regel zum Stromsparen bei der Architektur, Testschalter nur im Profil dev.
  - `docs/api.md`: was Stromsparen tut, dazu eine Tabelle aller Testschalter.
  - `docs/security.md`: Einfrieren und Drosseln sind keine Sicherheitsgrenze.
  - `docs/packages.md`: kein neues Paket; Ton bräuchte `gstreamer1.0-plugins-good`.
- **Alle Tests:**
  - `make test`: 1041 grün (Python 3.9 und 3.12).
  - `make vm-test` komplett mit S0–S5: 38 Testskripte, 1160 Prüfungen, 0 fehlgeschlagen, kein Traceback im Journal. Davon S0 24, S1 17, S2 27, S3 32, S4 20, S5 16.
  - `make vm-test-user` (frische VM im Profil user, ohne SSH) mit S2–S5: 0 Fehler, 18/18 in beiden Starts. Der offene Punkt aus S2 und S3 ist damit erledigt.
- **Bleibt offen:**
  - **Ton in Kacheln (Frage 5, `gstreamer1.0-plugins-good`):** Erst damit lässt sich in der VM zeigen, dass eine Kachel mit Ton weder einfriert noch gedrosselt wird. Bis dahin prüfen das Unit-Tests mit nachgebautem `/proc`.
  - **Anzeigen und Ruhebildschirm** (Uhr ohne Sekunden, Intervalle × 2) kommen mit Erweiterung 3. Die Uhr der Leiste zeigt schon heute keine Sekunden.
  - **Zielgerät (Frage 3):** Hardware-Videodekodierung, Akku, Helligkeit, Energie-Profile und Kamera sind nur in Unit-Tests oder über den Testschalter geprüft.

**Geprüft (nicht geraten), 5.12.**
- **Lücke aus Erweiterung 2:** Energie-Profile (Sparen, Ausgeglichen, Leistung) und „Bildschirm aus nach X Minuten“ standen im Auftrag zu Erweiterung 2 (Abschnitt 5), gebaut wurden sie nicht. Der Bereich Energie hat nur Akku-Anzeige, Sperren, Neu starten und Ausschalten; der Einstellungs-Dienst kennt nur `energie.neustart` und `energie.ausschalten`. Dimmen gibt es auch nicht. Die stärkeren Maßnahmen bauen auf beidem auf (Frage 1).
- **Akku:** `geraete.akku()` liest `/sys/class/power_supply` schon alle 3 s und zählt nur `type=Battery` ohne `scope=Device` (Funkmaus usw.) – genau die Regel des Auftrags. Es fehlen `chassis_type` und das Netzteil als eigener Wert. VM: `/sys/class/power_supply` ist leer, `chassis_type` = 1 („Other“), keine Hintergrundbeleuchtung, kein cpufreq, kein `platform_profile`.
- **cog hat keine eigene Funktion zum Einfrieren:** `cog --help-all` (0.18.5, WPE WebKit 2.48.3) bietet nichts zum Pausieren, Verstecken oder Einfrieren; einzig `--web-extensions-dir` – eine Web-Extension wäre kompilierter C-Code im WebProcess. → **`cgroup.freeze`**, wie im Auftrag vorgesehen.
- **Unsichtbare Desktops:** Deren Kacheln liegen im Sway-Scratchpad (`core._verdeckt`). Sway schickt ihnen keine Frame-Callbacks; Animationen über `requestAnimationFrame` stehen dort also schon heute. Timer, Worker und Netz laufen weiter – das spart erst das Einfrieren.
- **cgroups:** Alle Web-Kacheln liegen heute **zusammen** in `<Dienst>/web` (Unit mit `Delegate=yes`; nft: `socket cgroupv2 level 3 "system.slice/onehumanity-os-session.service/web"`). In der VM bietet die Dienst-cgroup `cpuset cpu io memory pids` an, `subtree_control` ist leer, `web` hat `cgroup.freeze`. Einzeln einfrieren und drosseln geht nur mit einer Unter-cgroup je Kachel (`web/<kachel>`); die nft-Regel prüft den Vorfahren auf Ebene 3 und sollte dort weiter greifen (nachweisen mit allen Netzsperre-Proben). Für `cpu.max` je Kachel muss der cpu-Controller nach unten freigegeben werden, und cgroup v2 erlaubt das nur in cgroups ohne eigene Prozesse: Daemon, Sway, Leiste und System-Seiten (in der VM gerade 19 Prozesse direkt in der Dienst-cgroup) ziehen in eine Unter-cgroup `kern` (systemd 257 kann das mit `DelegateSubgroup=`), Kacheln gibt es nur noch in `web/<kachel>`.
- **Ton und Video gehen in Kacheln heute gar nicht:** In der VM sind nur die GStreamer-Bibliotheken installiert, kein Plugin außer `coreelements`/`coretracers` – also weder Wiedergabe noch Decoder noch Tonausgabe. Das steht bisher nirgends (auch nicht in `docs/webview.md`). Kosten laut `apt-get -s` ohne Empfehlungen (GStreamer 1.26.2): Ton (`gstreamer1.0-plugins-base` + `gstreamer1.0-alsa`) 10 neue Pakete; dazu `gstreamer1.0-plugins-good` (u. a. VP8/VP9, MP4/WebM, V4L2-Hardware-Decoder) 40; dazu `gstreamer1.0-libav` (FFmpeg: H.264/AAC in Software) 99 (Frage 2).
- **Ton erkennen ohne neue Abhängigkeit:** `/proc/asound/card*/pcm*p/sub*/status` nennt beim Abspielen `owner_pid` (für alle lesbar; in der VM gibt es eine HDA-Karte, Stand `closed`), `pcm*c` dasselbe fürs Mikrofon; zu welcher Kachel der Prozess gehört, steht in `/proc/<pid>/cgroup`. Kamera: offene `/dev/video*` (die VM hat keine).
- **Hardware-Videodekodierung** hängt am Gerät (Intel/AMD: VA-API, Raspberry Pi: V4L2) und braucht zuerst die Video-Pakete. In der VM (virtio-gpu) nicht prüfbar (Frage 3).

**Entscheidungen** (Vorschläge, freigegeben am 5.12.)
- **Einstellung** `stromsparen` in `einstellungen.json`: `aus | an | automatisch`, Standard `automatisch`. Wirksam = `an`, oder `automatisch` auf einem Laptop (seit 20.12. auch in einer virtuellen Maschine, 3ze). Die stärkeren Maßnahmen kommen dazu, solange Stromsparen wirkt und das Gerät am Akku läuft – bei `an` wie bei `automatisch`; ohne Akku also nie.
- **Laptop** = Systemakku (Regel wie heute) und ein passendes Gehäuse. Als mobil gelten die SMBIOS-Werte 8 Portable, 9 Laptop, 10 Notebook, 11 Hand Held, 14 Sub Notebook, 30 Tablet, 31 Convertible, 32 Detachable. Nennt das Gehäuse keinen Typ (Datei fehlt wie bei vielen ARM-Geräten, 1 Other, 2 Unknown), entscheidet der Akku allein. Meldet es einen anderen, festen Typ (z. B. 3 Desktop, 7 Tower, 35 Mini PC), gilt ein gemeldeter Akku als Fehlmeldung der Firmware. Mobil ohne Akku (z. B. ausgebaut) ist kein Laptop – laut Auftrag gilt ohne Systemakku „aus“. Die Einstellungen nennen den Grund.
- **Netzteil** = ein `power_supply` vom Typ `Mains`, `USB` (auch die alten `USB_*`) oder `Wireless`, nicht `scope=Device`, mit `online=1`. Gibt es keinen solchen Eintrag, entscheidet der Akku-Status (`Discharging` = Akkubetrieb). Ohne Systemakku: Netzteil = ja.
- **Erkennung** im vorhandenen 3-s-Takt von `geraete.py`: beim Start und bei jedem Wechsel, ohne zusätzlichen Thread. Ein Wechsel schaltet die Maßnahmen sofort um.
- **Kachel-cgroups:** `cgexec.py` tritt in `web/<kachel>` ein und prüft danach wie bisher den eigenen Pfad (fail-closed, Exit 126). Der Daemon legt die cgroup an und räumt sie nach dem Ende der Kachel weg. Leiste, Suche, Einstellungen, Dialoge und alle System-Seiten liegen in `kern` und werden nie eingefroren oder gedrosselt – die Ausnahme des Auftrags gilt damit baulich.
- **Einfrieren:** Eine Web-Kachel (auch App-Kacheln aus dem App-Store), die seit 30 s nicht sichtbar ist, bekommt `cgroup.freeze = 1`. Nicht sichtbar heißt: anderer Desktop, gesperrt, unter der Einrichtung oder Bildschirm aus. Ausgenommen sind Kacheln, die Ton abspielen oder Mikrofon oder Kamera nutzen; das wird alle 5 s neu geprüft. Wird eine Kachel sichtbar, taut der Daemon sie **vor** dem Zeigen auf (Sway wartet beim Umlegen auf die Antwort des Fensters). Vor Schließen, Neuladen und Navigieren taut er sie ebenfalls auf (SIGKILL wirkt ohnehin auch auf eingefrorene Prozesse). Das System zeigt dabei nie eine Meldung. **Grenzen:** Timer holen nach, `Date.now()` springt. Offene Verbindungen (WebSocket, lange Abfragen) kann der Server inzwischen geschlossen haben; fängt die Seite das nicht ab, zeigt sie eine eigene Meldung. Ein stummes Video zählt nicht als Wiedergabe (kein ALSA-Strom) – eingefroren wird es aber nur, solange es unsichtbar ist.
- **Drosseln:** Sichtbare Web-Kacheln ohne Fokus bekommen `cpu.max = 25000 100000` (höchstens 25 % eines Kerns). Die Kachel mit Fokus hat `max`, Kacheln mit Ton, Mikrofon oder Kamera auch. Ein Fokuswechsel schaltet sofort um. Warum 25 %: Seiten im Hintergrund bleiben lauffähig (Uhr, Chat, Ladebalken), Daueranimationen werden gedeckelt. Die CPU-Messung in der VM entscheidet über den endgültigen Wert.
- **Anzeigen und Ruhebildschirm** kommen erst mit Erweiterung 3 (3d). Dort wird die Regel gleich eingebaut: Uhr ohne Sekunden und alle Intervalle × 2, solange `stromsparen` = an; die Anzeige liest die Variable aus ihrem Endpunkt. Zusätzlicher Vorschlag: auch die Uhr in der Leiste ohne Sekunden, solange Stromsparen wirkt.
- **Stärkere Maßnahmen (nur Akkubetrieb):**
  - Profil „Sparen“.
  - Bildschirm aus nach 2 min statt der eigenen Einstellung (Standard 10 min); gedimmt wird immer nach der halben Zeit, hier also nach 1 min. Begründung: Der Bildschirm ist bei Laptops einer der größten Verbraucher. 2 min reichen zum Lesen ohne Eingabe, denn jede Eingabe setzt die Zeit zurück, und das Dimmen warnt vorher. Ein vergessener Laptop verliert so kaum Akku.
  - Helligkeit −20 Prozentpunkte (mindestens 5 %, wie bei `helligkeit.setzen`), am Netzteil wieder der eingestellte Wert; nur mit `/sys/class/backlight`.
- **Befehl und Variablen:** `stromsparen.setzen aus|an|automatisch` (Registry, Rollen `einstellungen` und `suche`; die zentrale Suche bietet „Stromsparen: An/Aus/Automatisch“ an). Den Namen `energie.stromsparen_setzen` aus dem Auftrag lehnt die Registry ab (Befehlsnamen nur `bereich.verb` aus Kleinbuchstaben, ohne Unterstrich). Variablen `stromsparen` (`an`/`aus`) und `netzteil` (`ja`/`nein`) im Variablen-Endpunkt, nur lesbar.
- **Einstellungen › Energie:** Auswahl Aus/An/Automatisch und eine Zeile mit Stand und Grund, z. B. „Aktiv – Automatisch: Akkubetrieb“, „Aus – Automatisch: kein Systemakku“, „Aktiv – An: am Netzteil nur leichte Maßnahmen“.
- **Pakete:** Das Stromsparen selbst braucht kein neues Paket (Standardbibliothek, sysfs, cgroupfs, Sway-IPC). Pakete kommen nur für Ton und Video dazu: Ton (`gstreamer1.0-plugins-base` + `gstreamer1.0-alsa`, 10 Pakete) mit S3, Video und FFmpeg nur auf deinen Wunsch (Frage 2). Hardware-Videodekodierung erst mit den Video-Paketen und einem echten Gerät (Frage 3); bis dahin bleibt sie als ungetestet markiert. **Korrektur 6.12.:** Für Ton reichen die 10 Pakete nicht (Stand S3, Frage 5).

**Schritte** (jeder mit Unit- und VM-Tests, eigenem Commit und Meldung)
- **S0** – die Lücke aus Erweiterung 2 (Frage 1 = ja).
  - Energie-Profile im Einstellungs-Dienst: root, feste Werte, sysfs; kein `power-profiles-daemon` (eigener Dienst mit D-Bus). Reihenfolge: `/sys/firmware/acpi/platform_profile` (`low-power`/`balanced`/`performance`), wo vorhanden; sonst `energy_performance_preference` der CPU (`power`/`balance_performance`/`performance`); sonst `scaling_governor` (`powersave`/`schedutil`/`performance`). In der VM gibt es nichts davon: „nicht verfügbar“, Test-Backend, auf Hardware ungetestet.
  - „Bildschirm aus nach X Minuten“: nie, 1, 2, 5, 10, 15 oder 30; Standard 10; Dimmen nach der halben Zeit. Den Leerlauf misst die vorhandene System-Ebene (ext-idle-notify-v1, weitere Meldungen neben dem automatischen Sperren). Ausschalten über Sway (`output * power off`, bei der ersten Eingabe wieder an). Dimmen über die Hintergrundbeleuchtung; ohne sie (VM, externer Monitor) als halbdurchsichtige schwarze Fläche der System-Ebene, durch die Eingaben gehen.
- **S1** – Erkennung, Einstellung, Befehl, Variablen, Anzeige in den Einstellungen.
  - Erkennung von Akku, Gehäuse und Netzteil.
  - Test-Backend: Systemakku, Peripherie-Akku, Wechsel Akku/Netzteil, Mini-PC mit falsch gemeldetem Akku.
  - VM-Test: „Automatisch“ ist aus („kein Systemakku“).
- **S2** – eine cgroup je Kachel, `kern` für den Rest. Alle bisherigen Netzsperre-Proben in der VM wieder grün; fail-closed bleibt.
- **S3** – Einfrieren und Auftauen.
  - VM-Test: Testseite mit Zähler und Eingabefeld auf einem anderen Desktop; nach 30 s `cgroup.events` = `frozen 1`, der Zähler steht. Zurückwechseln: Sie läuft weiter, Zählerstand und Eingabe sind erhalten.
  - Ton-Ausnahme: Unit-Test mit einer Attrappe von `/proc/asound`. Dazu kommt Ton in Kacheln (Frage 2: die 10 Ton-Pakete, mit Begründung in `docs/packages.md`), danach der VM-Test „Kachel mit Ton wird nicht eingefroren“. **Stand 6.12.:** Der VM-Teil wartet auf Frage 5.
- **S4** – Drosseln, mit CPU-Messung in der VM: Testseite mit Daueranimation in einer Kachel ohne Fokus, `cpu.stat usage_usec` über 30 s ohne und mit Stromsparen. Ergebnis in `docs/webview.md`.
- **S5** – stärkere Maßnahmen mit Test-Backend (Profil, früher dimmen und ausschalten, Helligkeit). Dimmen und Ausschalten prüfe ich in der VM per Screenshot. Profil, Helligkeit und Akku sind **nur auf einem echten Laptop testbar**.
- **S6** – Doku (`CLAUDE.md`, `docs/api.md`, `docs/security.md`, `docs/packages.md`), alle Tests, Bericht.

**Offene Fragen an dich** (beantwortet am 5.12.: alle Vorschläge angenommen; Frage 3 bleibt offen, bis du ein Gerät nennst; Frage 5 ist neu vom 6.12.)
1. **Lücke aus Erweiterung 2:** Energie-Profile und „Bildschirm aus nach X Minuten“ fehlen. Soll ich sie als S0 mitbauen (Vorschlag)? Ohne sie entfallen von den stärkeren Maßnahmen das Profil „Sparen“ und das frühere Dimmen und Ausschalten; es bliebe nur die Helligkeit.
2. **Ton und Video in Kacheln** gehen heute gar nicht (keine GStreamer-Plugins). Soll ich sie einbauen? Vorschlag in zwei Stufen:
   - Ton (10 Pakete) gleich mit S3, weil der Test „Kachel mit Ton wird nicht eingefroren“ ihn braucht.
   - Video mit `gstreamer1.0-plugins-good` (40 Pakete, VP8/VP9 und V4L2-Hardware-Decoder) erst, wenn du es willst.
   - FFmpeg (`gstreamer1.0-libav`, 99 Pakete) nur auf ausdrücklichen Wunsch.
3. **Zielhardware:** Auf welchem echten Gerät soll ich später Hardware-Videodekodierung, Akku, Helligkeit und Profile prüfen (Intel- oder AMD-Laptop → VA-API; Raspberry Pi → V4L2)? Bis dahin bleibt das als ungetestet markiert.
4. **Reihenfolge:** Der App-Store läuft gerade in einer eigenen Sitzung. Danach Stromsparen, dann Erweiterung 3 (Vorschlag)? Erweiterung 3 wartet ohnehin noch auf die Farben und baut die Sparregeln für Anzeigen dann gleich ein. Stromsparen parallel zum App-Store geht schlecht: Es ändert Kern, Kachelstart und Netzsperre, und beide brauchen dieselbe VM.
5. **Ton in Kacheln (neu, 6.12., offen):** Ton geht nur mit `gstreamer1.0-plugins-good` (siehe Stand S3). Seit 10.12. stürzen Seiten mit Video oder Ton ohne die Pakete nicht mehr ab; sie spielen nur nichts ab (3o).
   - Umfang: Zusammen mit base + alsa sind das 40 Pakete, rund 31 MB installiert.
   - Darin stecken auch die Video-Bausteine (VP8/VP9 über libvpx, WebM- und MP4-Container), V4L2 für Kameras und Bibliotheken wie libpulse, libdv, libraw1394 und libcaca.
   - Dazu käme `one` in die Gruppe `audio`.
   - Das Mikrofon bleibt auch dann zu (geprüft). Die Kamera hat dieselbe Sperre, ist aber ohne Gerät ungetestet.
   - **A (Vorschlag): jetzt einbauen.** Dann geht Ton in Kacheln; Video-Wiedergabe habe ich nicht geprüft. Ich mache S3b fertig: VM-Test „Kachel mit Ton wird nicht eingefroren“, dieselbe Ausnahme beim Drosseln (S4) und beim Hinweis des Updaters (U6).
   - **B: Ton bleibt vorerst aus.** S3b ruht. Die Ton-Ausnahme ist dann nur mit Unit-Tests geprüft.

## 3g. Ergänzung Updater (Auftrag: `docs/auftrag/updater.md`)

Stand 5.12.: **Freigegeben am 5.12. („ja freigeben“), mit meinen Vorschlägen zu allen 4 Fragen:** Releases aus `DesignStraub/onehumanity-os` (muss dafür öffentlich sein); Schlüssel mit minisign auf deinem Mac (die Host-Installation `brew install minisign` nenne ich in U4 noch einmal, bevor ich sie ausführe); eine schlanke Inbox wird mitgebaut; Reihenfolge App-Store → Stromsparen → Updater → Erweiterung 3. Die Voraussetzung „Erweiterung 2 inklusive App-Store fertig“ ist seit 5.12. abends erfüllt (Abschnitt 3c). Vor dem ersten Schritt laufen `make test` und `make vm-test` komplett.

**Stand 5.12. abends: U1 fertig.** Eigene Datei `/etc/apt/apt.conf.d/52onehumanity-os` (kommt nach Debians `50unattended-upgrades` und ersetzt deren Liste mit `#clear`): nur `trixie`, `trixie-updates` und `trixie-security`, kein automatischer Neustart. Dazu `OnlyOnACPower "false"`, damit die Akku-Regel nur an einer Stelle steht: unattended-upgrades bräche sonst im Akkubetrieb immer ab, sobald `powermgmt-base` installiert ist. Timer-Drop-ins: `apt-daily` 5 min nach dem Start, `apt-daily-upgrade` nach 10 min (also nach frischen Paketlisten; der Plan nannte für beide 5 min), dann alle 6 h, ohne Zufallsverzögerung. **Akku:** Debians `ConditionACPower=true` (nie im Akkubetrieb) ist durch die Regel des Plans ersetzt. Die `ExecCondition` `onehumanity_os.apt_bedingung` überspringt den Lauf im Akkubetrieb unter 30 %, sonst lädt apt, im Zweifel auch. Ein Laptop holt Sicherheitsupdates also auch im Akkubetrieb, ab 30 %. **`/usr/sbin/policy-rc.d`** verbietet Paketen, `seatd` und die `onehumanity-os-*`-Dienste anzuhalten oder neu zu starten. Starten bleibt erlaubt, andere Dienste starten weiter neu. Geprüft: `make test` 873 grün (Python 3.9 und 3.12). VM `test_u1.py` 27/27:
- `unattended-upgrade --dry-run --debug` nennt genau die drei Quellen.
- `deb-systemd-invoke restart seatd` (wie im postinst) endet mit 101; seatd und Sway laufen mit denselben PIDs weiter. Eine echte Neuinstallation von seatd ebenso.
- **Gefahr nachgewiesen:** `systemctl restart seatd` beendet die Sitzung (Sway weg, wegen `Requires=`); danach startet sie wieder.
- Der neue Zeitplan gilt schon nach `daemon-reload`, ohne Neustart der Timer.
- Timer → Dienst → Akku-Bedingung → apt ist einmal echt durchgelaufen. Laut Journal: `apt-daily` nach 305 s, `apt-daily-upgrade` nach 607 s, beide erfolgreich; unattended-upgrades nennt die drei Quellen und findet nichts zu aktualisieren.

**Grenzen:** Ein echtes seatd-Update mit neuer Version gab es nicht; die Neuinstallation läuft durch dieselben Paket-Skripte. Akku unter 30 % ist nur mit dem Test-Backend geprüft, auf echter Hardware ungetestet. Weiter mit U2.

**Stand 5.12. abends: U2 fertig.** `apt-daily.service` und `apt-daily-upgrade.service` erreichen außer dem DNS-Resolver (`127.0.0.53`, Port 53) nur `deb.debian.org` auf Port 443. Ihre cgroup gibt es nur, solange sie laufen. Deshalb lädt jeder Lauf seine eigene Kette (`ExecStartPre`: `netguard apt`, nur für genau diese zwei cgroups); scheitert das, läuft apt nicht. Die Adressen trägt die nftset-Instanz von dnsmasq ein (Sets `debian4`/`debian6`), auch über den CNAME zu Fastly. **Gefunden und behoben:** apt folgt sonst dem SRV-Eintrag `_https._tcp.deb.debian.org` zu `debian.map.fastly.net` und verbindet sich teils mit diesem Namen. In der VM scheiterten so 5 von 7 Quellen mit „Unable to connect“. Deshalb `Acquire::EnableSrvRecords "false"`. Der Daemon darf `deb.debian.org` ebenfalls (Port 443, Release-Datei für U7). Geprüft: `make test` 879 grün (Python 3.9 und 3.12). VM `test_u2.py` 23/23, im echten `apt-daily.service`:
- `apt-get update` holt alle 7 Quellen.
- `apt-helper` lädt die InRelease-Datei, von example.com nichts („No route to host“).
- Rohe Sockets: Port 80, example.com, GitHub, 1.1.1.1 und die Daemon-API sind gesperrt, DNS ist offen; der Zähler steht auf 18 Pakete.
- Ein unveränderter Lauf gelingt.
- „netguard apt“ scheitert in einer fremden cgroup.
- Der Daemon erreicht `deb.debian.org:443`, Port 80 nicht.

`test_a4.py` (28/28) und `test_u1.py` (27/27) bleiben grün.

**Grenzen:** `deb.debian.org` liegt bei Fastly; die Adressen teilen sich viele Websites. Die Sperre gilt nur für die zwei apt-Dienste, nicht für ein `apt-get` von Hand. Lässt sich die Kette nicht laden, kommen keine Updates; das steht bis U5 nur im Journal. Weiter mit U3.

**Stand 5.12. spät: U3 Teil 1 fertig, noch nicht eingebaut.** Der Starter `starter/starter.py` ist eine Datei, nur Standardbibliothek; er läuft mit `python3 -I` und liegt später fest außerhalb der Versionen. Seine Entscheidungen sind reine Funktionen:
- **Gerätestart (`boot`):** Er übernimmt ein vorgemerktes „zurück“ oder eine wartende Version; die wartende kommt in die Probe. Danach räumt er auf: Es bleiben nur die aktive und die vorherige Version, abgebrochene `.neu-*`-Ordner kommen weg.
- **Vor jedem Start der Sitzung (`sitzung`):** Er zählt die Starts einer Version in Probe. Ist sie nach 2 Starts ohne Stabil-Marke, setzt er `aktuell` zurück. Er startet den Einstellungs-Dienst neu (nicht blockierend) und schreibt den Rücksprung in `verlauf.json`.
- **Schnittstelle zum versionierten Code:** nur die Dateien `wartend`, `zurueck` und `stabil` in `/var/lib/onehumanity-os/update/`. `zustand.json` und `verlauf.json` schreibt nur der Starter.

Meine Entscheidungen:
- „Zurück“ hat Vorrang vor einer wartenden Version und verwirft sie.
- Verlassene und gescheiterte Versionen kommen auf die Liste „abgelehnt“; der Updater installiert sie nicht noch einmal von selbst.
- Kommt eine neue Version, während die aktive noch in Probe ist, bleibt die vorherige die letzte bewährte.
- Der Starter benutzt nur Versionsordner, die root gehören und für andere nicht schreibbar sind.
- Er löscht nichts, solange `aktuell` nicht sicher auf eine benutzbare Version zeigt.
- Fehlt der Verweis, repariert er ihn: zuerst mit einer bekannten Version, sonst mit der höchsten.
- Er hält die Sitzung nie auf: Er gibt immer 0 zurück, Fehler stehen im Journal.

Geprüft: `make test` 912 grün (Python 3.9 und 3.12), davon 33 Tests für den Starter. **Teil 2 fehlt noch:** `install.sh` und `deploy.sh` auf `versionen/` + `aktuell`, die Units, die Stabil-Marke aus dem Daemon über den Einstellungs-Dienst, der Befehl „zurück“ und die VM-Tests.

**Stand 5.12. spät: U3 Teil 2a fertig** (9cac6e4, dazu cdbbb9f). Der Code liegt jetzt in `/usr/local/lib/onehumanity-os/versionen/<version>/`. Die Version steht in der neuen Datei `VERSION` (zurzeit `0.1.0`). Alle Units starten über den Verweis `aktuell`.
- **`install.sh`:** Er entpackt nach `versionen/.neu-*` und schiebt eine gleichnamige alte Version beiseite. Dann setzt er den Verweis atomar (`mv -T`) und räumt den alten, flachen Ort weg. So ist auch die Dev-VM umgezogen.
- **Starter:** Er liegt fest unter `starter.py`. Er läuft als eigene Unit `onehumanity-os-starter.service`, einmal je Gerätestart: vor allen Diensten, die Code aus `aktuell` starten, ohne Netz und ohne Capabilities. Außerdem ist er das erste `ExecStartPre=+` von Sitzung und Headless-Sitzung.
- **Selbsttest:** neuer Punkt „OS-Version über den Verweis aktuell“.

Geprüft:
- `make test`: 918 grün (Python 3.9 und 3.12, auch aus einem sauberen Arbeitsbaum von cdbbb9f).
- In der VM: Umzug und Neustart; der Starter meldet „Version 0.1.0 von außen gesetzt“; Sitzung und Einstellungs-Dienst laufen aus `versionen/0.1.0`; Selbsttest 16/16.
- `make vm-test` (zweiter voller Lauf): 30 Skripte mit 973 Prüfungen, eine davon rot in `test_a6`. Danach aus einem sauberen Arbeitsbaum von cdbbb9f: Deploy, dann `test_a6`, `test_u1`, `test_u2` und `test_m7` (mit Neustart) grün, 86 Prüfungen.

Zwei Fehler, beide nicht von U3:
- **`test_a6`, „Manifest von 1.1.0 über raw“:** Die Prüfung wartete nicht auf die raw-Abfrage. Der Daemon macht sie erst nach der Antwort der API, im selben Hintergrund-Thread. Behoben in cdbbb9f (warten wie bei der API-Abfrage).
- **`test_m4`, „Profil der Kachel ist gelöscht“:** Das scheiterte im ersten vollen Lauf einmal, in rund 30 Läufen davor nie. Fünf Wiederholungen waren grün, der zweite volle Lauf auch. Vermutlich ist es ein seltener Wettlauf: `tiles._reap` löscht das Profil mit `rmtree(ignore_errors=True)` direkt nach dem Ende von cog, während WebKit-Kindprozesse dort vielleicht noch schreiben. Nicht behoben. **Behoben am 6.12.** (Abschnitt 3e, „zwei Wettläufe beim Beenden“).

**Stand 5.12. spät: U3 Teil 2b fertig.** Die Stabil-Marke kommt jetzt vom Daemon, „zurück“ ist ein Befehl.
- **Stabil:** Sobald ein Start nach der Regel des sicheren Starts stabil ist (`zuletzt.py`), meldet der Daemon das über den Einstellungs-Dienst (`update.stabil`). Startet der Dienst gerade neu, versucht er es bis zu sechsmal. Er nennt dabei die Version, aus der er läuft, also den Versionsordner seines Pakets, beim Start bestimmt. Der Dienst schreibt die Marke nur, wenn das die aktive Version ist.
- **Warum die Version vom Daemon kommt:** Das habe ich beim Durchsehen des VM-Tests gefunden. Vorher bestimmte der Dienst die Version selbst aus `aktuell`. Eine verspätete Meldung eines Daemons aus einem älteren Ordner hätte so eine neue, kaputte Version für stabil erklären können.
- **Zurück:** Der Befehl `update.zuruecksetzen` (Rolle `einstellungen`, `onectl`) merkt die Rückkehr zur vorherigen Version vor; sie wirkt beim nächsten Neustart. Ohne vorherige Version kommt 409 `not_possible`. `update.verlauf` zeigt die aktive und die vorherige Version, die Probe und die letzten 50 Wechsel, nur mit geprüften Feldern.
- **Einstellungs-Dienst:** Er darf zusätzlich in `/var/lib/onehumanity-os/update` schreiben, aber nur die Marken `stabil` und `zurueck`. `zustand.json` und `verlauf.json` liest er nur.

**Unabhängige Durchsicht** des Starters und der Update-Teile (ein zweiter Agent, ohne meine Schlüsse) mit fünf Punkten:
- **Stimmte nicht:** „Die Sitzung startet nach einem Fehlstart nie neu“ (wegen `OnFailure=plymouth-quit` und `Conflicts=`). Laut Journal der VM startet `OnFailure=` zwar `plymouth-quit`, der Neustart-Auftrag der Sitzung beendet es aber wieder, und die Sitzung startet neu.
- **Behoben:**
  - Zeigt `aktuell` auf einen Ordner, den es nicht gibt, repariert der Gerätestart den Verweis jetzt. Vorher scheiterte jede Unit am Arbeitsordner, auch der Starter vor der Sitzung. Ein vorhandener, aber unsicherer Ordner bleibt wie bisher unangetastet.
  - Die Reparatur lässt eine Version in Probe in der Probe.
  - Ein nachgetragener Wechsel (Strom weg zwischen Umsetzen und Speichern) behält wie der Wechsel selbst die letzte bewährte Version als `vorherige`.
  - `install.sh` löscht vorgemerktes `wartend` und `zurueck`, bevor er den Verweis umsetzt.
- **Bleibt als Grenze** (siehe unten): Der Wechsel ist nicht vorab protokolliert, und ein sauberes Herunterfahren zählt als Start.

Geprüft:
- `make test`: 935 grün (Python 3.9 und 3.12).
- VM `test_u3.py` 23/23:
  - Beim Gerätestart wird eine wartende Testversion aktiv. Die Sitzung läuft aus ihrem Ordner, und die Stabil-Meldung beendet die Probe.
  - „Zurück“ wirkt erst beim nächsten Gerätestart; die verlassene Version kommt weg.
  - Eine Testversion mit absichtlichem Startfehler: Die echte tty1-Sitzung scheitert zweimal. Beim dritten Start springt der Starter zurück und startet den Einstellungs-Dienst neu; die Sitzung läuft wieder, und `update.verlauf` zeigt den Rücksprung.
  - Ein Verweis ins Leere wird beim nächsten Gerätestart repariert.
- `make vm-test`: komplett grün, 1062 Prüfungen.
- Unterwegs zwei Tests robuster gemacht, beide Timing, beide schon vor U3 einmal rot: `test_suche` tippte, bevor die Suche den Tastaturfokus hatte (b373da0). `test_aufteilung` startete neu, bevor der Daemon den Stand gesichert hatte, und zählte das SIGTERM beim Neustart als Absturz der System-Ebene (e1bf881). Seit dem geordneten Beenden (6.12., Abschnitt 3e) ist diese Entschärfung wieder weg.

**Grenzen:**
- Eine Einstellungen-Seite für Updates gibt es erst mit U5, bis dahin nur `onectl`.
- **Wechsel nicht vorab protokolliert:** Der Starter setzt erst `aktuell` um und speichert dann seinen Zustand. Fällt der Strom genau dazwischen (nur beim Wechsel, Millisekunden), muss der nächste Start raten. Nach „zurück“ oder einem Rücksprung fehlen dann der Verlaufseintrag und der Eintrag auf „abgelehnt“. Nach `install.sh` bleibt außerdem `vorherige`, was sie war (nur Entwicklung). Vorschlag: die Entscheidung mit dem Vermerk „Wechsel läuft“ vor dem Umsetzen speichern. **Geschlossen 6.12., siehe unten.**
- **Sauberes Herunterfahren zählt als Start:** Wer eine neue Version zweimal kurz nach dem Start, innerhalb von etwa 30 s, neu startet oder ausschaltet, löst beim dritten Start den Rücksprung aus, und die Version kommt auf „abgelehnt“. Die Regel des sicheren Starts zählt saubere Enden nicht. Vorschlag: Der Daemon meldet ein sauberes Ende, und der Starter zählt diesen Start dann nicht. **Geschlossen 6.12., siehe unten.**
- Der Rücksprung ist nur mit einer Version geprüft, die beim Start abbricht. Eine Version, die startet und dann hängt, ohne abzustürzen, zählt erst beim nächsten Start der Sitzung, also nach einem Neustart des Geräts: Nach zwei solchen Neustarts geht es zurück.

Weiter mit U4. Dafür brauche ich `brew install minisign` auf dem Host, erst nach deinem OK.

**Stand 6.12.: U3 – die zwei Grenzen des Starters geschlossen, in der VM geprüft** (Branch `updater-u3-starter-luecken` auf `main` c60240d, nicht gepusht).
- **Wechsel vorab gespeichert:** Bevor der Starter `aktuell` umsetzt, speichert er die Entscheidung mit dem Vermerk „Wechsel läuft“ in `zustand.json` (von, nach, Lauf, Zeit, Verlaufseinträge). Danach setzt er den Verweis, löscht die Marken, schreibt den Verlauf und entfernt zuletzt den Vermerk. Fällt der Strom dazwischen aus, schließt der nächste Lauf den Wechsel ab (der Verweis steht schon) oder holt ihn nach (er zeigt noch auf die alte Version). Zeigt er auf etwas Drittes, verwirft der Starter den Vermerk. Einen Verlaufseintrag schreibt er nie doppelt. Geraten wird nicht mehr: Einen Verweis, den nichts erklärt, nimmt er nur als „von außen gesetzt“ hin.
- **Einspielen von Hand:** `install.sh` schreibt vor dem Umsetzen die Marke `extern` mit der Version. Passt sie zum Verweis, wird die bisher aktive Version `vorherige`; während einer Probe bleibt die bewährte. Vorher blieb die alte `vorherige`, und die zuletzt laufende Version wurde weggeräumt.
- **Saubere Enden zählen nicht:** Endet der Daemon sauber (SIGTERM: Neustart, Ausschalten, Neustart der Sitzung), nachdem die Shell die API erreicht hat und bevor „stabil“ gemeldet ist, meldet er das über den Einstellungs-Dienst (`update.sauber` mit seiner Version; der Dienst nimmt nur die aktive). Der Starter zählt diesen Start dann nicht; die Marke gilt nur für den Start davor. Endet der Daemon vor der ersten Shell-Anfrage, zählt der Start: Eine Version, deren Shell nie lädt, springt auch bei sauberen Neustarts zurück. Die Meldung wartet höchstens 2,5 s.
- **Reihenfolge beim Herunterfahren:** Sitzung und headless starten jetzt nach dem Einstellungs-Dienst (`After=`). Beim Herunterfahren hält systemd sie deshalb vor ihm an, und die Meldung kommt noch an. Vorher endeten beide zugleich.
- **Nebenbei gefunden** (Gegenprobe: die neuen Tests gegen den alten Starter): Fiel der Strom bei „zurück“ aus, während noch eine Version wartete, hätte der nächste Gerätestart die verworfene wartende Version aktiviert statt der vorherigen.
- **Auf `main` gebracht** (Rebase über U4–U7b und minisign): Beim Gerätestart holt der Starter zuerst die wartende Version aus `eingang/` (U4), dann entscheidet er; der Vermerk gilt wie bisher erst für das Umsetzen von `aktuell`. `update.stabil` und `update.sauber` laufen ohne beide Sperren des Dienstes, warten also auch nicht hinter `update.installieren`.

**Unabhängige Durchsicht** (ein zweiter Agent ohne meine Schlüsse). Er hat in 12 Abläufen nach jedem Dateischritt von `lauf()` den Strom ausfallen lassen, auch zweimal hintereinander. Nichts Schweres: kein doppelter Eintrag, keine verworfene oder abgelehnte Version aktiviert, keine nötige Version gelöscht. Behoben:
- `install.sh` spielt die Version in Probe noch einmal ein (Deploy in dev): Die Probe endet jetzt. Vorher zählten die Starts des alten Codes weiter, der nächste Start sprang zurück, und die frische Installation kam weg.
- „Rücksprung unmöglich“ setzt nichts um, schreibt aber einen Verlaufseintrag. Der hängt jetzt ebenfalls am Vermerk (von = nach); vorher ging er bei einem Stromausfall zwischen Zustand und Verlauf verloren.
- Die Marke `extern` fällt weg, sobald die Übernahme mit dem Vermerk gespeichert ist. Vorher verwarf der nächste Lauf einen unterbrochenen Wechsel desselben Laufs mit falscher Begründung (Ergebnis richtig, Zeit im Verlauf falsch).
- `install.sh` ruft vor dem Umbenennen von Marke und Verweis `sync` auf. Sonst konnten nach einem Stromausfall die Marke leer sein und die Dateien der neuen Version auch.
- `update.stabil` und `update.sauber` laufen im Dienst ohne dessen Sperre. Hielt `wlan.verbinden` sie (bis 30 s), konnte eine aufgegebene Sauber-Meldung verspätet geschrieben werden und für den nächsten Start gelten.

Geprüft:
- `make test`: 1370 grün auf `main` c60240d (Python 3.9.6 und 3.12.15; 1318 auf 4c8d215, 963 auf der alten Basis). Die neuen Starter-Tests scheitern am jeweils vorherigen Starter (Gegenprobe).
- VM `test_u3.py` 31/31: unterbrochener Wechsel, Einspielen von Hand, sauberes Ende (Neustart der Sitzung; Anhalten zusammen mit dem Dienst wie beim Herunterfahren), zwei Abstürze bis zum Rücksprung. Gegenprobe: Ohne `After=` in der headless-Unit scheitern die zwei Prüfungen zum Anhalten.
- Im ersten Lauf gefunden (Fehler im Test, nicht im Starter): `systemctl stop A B` stellt je Unit einen eigenen Auftrag ein, und `After=` ordnet nur Aufträge, die zugleich anstehen. Mit dem Dienst zuerst hielt systemd ihn an, bevor es den Auftrag für die Sitzung gab. Der Test nennt die Sitzung jetzt zuerst; beim Herunterfahren stehen alle Aufträge zugleich an.
- Echter Neustart der VM (von Hand, kein automatischer Test): 0.1.5-test5 in Probe (Start 1) auf der tty1-Sitzung, dann `systemctl reboot`. Der Daemon meldete „sauber“ 10 ms, nachdem systemd die Sitzung anzuhalten begann. Den Dienst hielt systemd erst an, als die Sitzung weg war (0,7 s später). Im neuen Boot: „letzter Start sauber beendet – zählt nicht“, weiter Start 1, Marke weg. Startreihenfolge Starter → Dienst → Sitzung; der Dienst startete 3 ms nach dem Ende des Starters, kostet also keine messbare Zeit. Erste Shell-Anfrage 4,88 s nach Systemstart.
- `make vm-test` vor dem Rebase auf c60240d (Basis 4c8d215, also ohne minisign und U7b): EXIT 0, 1269 Prüfungen in 44 Tests, 0 fehlgeschlagen (15:37–16:00). M7 „Start bis zur Shell“ 5,39 s (andere Läufe 5,29–5,52 s): keine messbare Verzögerung durch `After=`.
- Nach dem Rebase auf c60240d: Unit-Tests wie oben, alle VM-Tests kompilieren (Python 3.9 und 3.12). Die VM-Prüfungen oben liefen auf der Basis 4c8d215; `make vm-test` über alles kommt mit U8.

**Grenzen:**
- Fällt der Strom aus, nachdem der Starter vor der Sitzung seinen Zustand geschrieben, aber die Marke `sauber` noch nicht gelöscht hat (Millisekunden), zieht der nächste Start der Sitzung noch einmal einen Start ab.
- Ein übernommener Daemon kann mit `sauber` wie schon mit `stabil` den Rücksprung verhindern.
- Eine Version, deren Shell die API erreicht, die aber sonst unbenutzbar ist, springt durch saubere Neustarts nicht mehr zurück (vorher nach zwei schnellen). Es zählen nur Abstürze und hartes Ausschalten; „zurück“ geht dann nur noch über `onectl`.

**Stand 6.12. früh: U4 gebaut und in der VM geprüft. Nur das Signieren auf dem Mac fehlt: Es wartet auf dein OK für `brew install minisign`.** Wie geplant läuft der VM-Test mit einem Wegwerf-Schlüssel; dieser Teil brauchte deshalb kein minisign auf dem Mac.
- **Paket** (`ospaket.py`): `onehumanity-os-<version>.zip` mit `VERSION`, `CHANGELOG.json`, `onehumanity_os/` und `shell/`. Je Ordner nur feste Dateitypen, keine Links, Rechte immer 0755/0644. `VERSION` und Changelog müssen zur signierten Version passen. Entpackt wird mit den Prüfungen des App-Store-Entpackers. Aus demselben Repo entsteht dasselbe Paket (feste Zeit im Archiv).
- **Changelog:** 1–3 Punkte mit je höchstens 120 Zeichen, Details höchstens 2000 Zeichen, ohne Steuer- und Formatzeichen. Im Repo liegt jetzt `CHANGELOG.json` für 0.1.0; `install.sh` legt ihn auch in den Versionsordner.
- **Prüfung im Einstellungs-Dienst** (`update.installieren {"kanal"}`), Ablauf wie geplant:
  - Kopie nur von normalen Dateien von `one` mit einem einzigen Namen, ohne Verweise, ohne Blockieren (FIFO).
  - Dann `minisign -V -H` (nur das heutige Signaturformat), der signierte Kommentar `version=… kanal=…`, der Kanal, „neuer als aktiv“, nicht abgelehnt, noch nicht vorhanden.
  - Erst dann wird nach `eingang/` entpackt und die Marke `wartend` geschrieben; beim nächsten Gerätestart holt der Starter die Version nach `versionen/`. Eine ältere, noch nicht aktive wartende Version fällt dabei weg. So bleiben höchstens aktiv, vorherige und eine wartende.
  - Prüfen und Entpacken hat ein eigenes Lock und hält Ton, WLAN und die anderen Befehle nicht auf. Neuer Fehlercode `bad_package` (422).
- **Unit:** Das Profil kommt per `EnvironmentFile` (`test.pub` zählt nur in dev). Schreibrecht nur für `eingang/` (seit der Durchsicht, siehe unten): `versionen/`, `aktuell`, Starter und Schlüssel bleiben für den Dienst nur lesbar.
- **install.sh:** Download-Ordner `/var/lib/onehumanity-os/download` (`one`, 0755) und Schlüsselordner `schluessel/` (root). Den öffentlichen Schlüssel installiert es aus `schluessel/onehumanity-os.pub` im Repo, sobald es ihn gibt.
- **Paket `minisign` 0.12-1** in cloud-init (Begründung in `docs/packages.md`); in der Dev-VM von Hand nachinstalliert.
- **`make release`** (`KANAL=stabil|vorschau`, `SCHLUESSEL=~/.minisign/onehumanity-os.key`): bauen, wie das Gerät prüfen, signieren, gegenprüfen. **Ungetestet:** Auf dem Mac fehlt minisign, dort bricht es mit „minisign fehlt“ ab. Dieselben minisign-Befehle laufen aber im VM-Test. (Seit 6.12. vormittags auf dem Mac geprüft, siehe „minisign auf dem Mac“ weiter unten.)
- **Selbst entschieden:** Einen Befehl im Daemon gibt es erst mit U5; dann lädt der Daemon und ruft den Dienst. Bis dahin spricht nur der VM-Test als `one` mit dem Dienst.

Geprüft:
- `make test`: 1089 grün (Python 3.9 und 3.12), davon 48 neu:
  - `test_ospaket.py` (33): Changelog, Kommentar, Reihenfolge wie im Starter, Bauen (auch aus diesem Repo, zweimal gleich), Unit, `install.sh`, Pakete. Dazu bösartige Archive: Pfade, Links, Sonderdateien, fremde Orte und Dateitypen, doppelte Einträge, verschlüsselt, Packverfahren, Überlappung, Zip-Bombe, kaputtes Archiv; ein Fehler mittendrin hinterlässt nichts.
  - `test_einstellungen_update.py`, Klasse `Installieren` (15), mit falschem minisign: gültig; ohne oder mit falscher Signatur; verändert; ältere oder gleiche Version; die signierte Version gilt; Kanal; Wegwerf-Schlüssel nur in dev; unsicher abgelegte Schlüssel; minisign fehlt; abgelehnte oder vorhandene Version; kaputter Inhalt trotz Signatur; Verweis, FIFO, harter Link, fremder Besitzer, zu groß; ältere wartende Version; der Dienst wartet nicht auf andere Befehle.
- minisign 0.12 in der VM von Hand: `-V -Q` gibt nur den signierten Kommentar aus. Geänderter Kommentar, geänderte Datei, fremder Schlüssel, leere oder fehlende Signatur ergeben einen Fehler; ältere Signaturen ohne Vorab-Hash lehnt `-H` ab.
- VM `test_u4.py` 18/18 (echtes minisign, Wegwerf-Schlüssel):
  - Abgelehnt, nichts entpackt, keine Marke: ohne Signatur, fremder Schlüssel, nach dem Signieren verändert, ältere Version, „vorschau“ signiert bei Kanal „stabil“, Verweis im Download-Ordner, Profil user (dort zählt der Wegwerf-Schlüssel nicht).
  - Gültig: geprüft und entpackt in 0,1 s, root, 0755/0644, Marke `wartend`, `update.stand` zeigt sie. Noch einmal dasselbe Paket: „wartet schon“.
  - Nächster Gerätestart: die neue Version ist aktiv (Probe), Sitzung und Dienst laufen aus ihr. Danach aufgeräumt.

**Durchsicht (6.12. früh, unabhängiger Subagent): alles behoben.** Einen Weg zu unsigniertem Code fand sie nicht. Gefunden und geändert:
- **Mittel – Schreibrecht für `versionen/`:** Der Dienst durfte in alle Versionsordner schreiben, auch in den aktiven. Code von dort läuft aber auch als root ohne Sandbox (`ExecStartPre=+… netguard` in Sitzung, Headless und DNS-Dienst). Jetzt entpackt der Dienst nach `eingang/<version>` (neuer Ordner, root, 0755, legt `install.sh` an), und nur dort darf er schreiben. Der Starter holt die wartende Version beim Gerätestart nach `versionen/` und räumt `eingang/` leer. Dabei nimmt er nur einen sicheren Ordner und schreibt nie über eine vorhandene Version; ein Fehler dabei hält den Start nicht auf. Der VM-Test prüft die Mounts im Namensraum des Dienstes.
- Eine Version, die älter ist als eine schon wartende, lehnt der Dienst ab. Vorher hätte sie die wartende ersetzt.
- Scheitert die Marke `wartend`, nimmt der Dienst das Entpackte wieder weg.
- Platte voll oder E/A-Fehler beim Entpacken ergibt jetzt `failed` statt `bad_package`: Das Paket ist ja in Ordnung.
- Klarere Meldungen: „ist ein Verweis“, und eine nicht lesbare Datei heißt „der Daemon muss Downloads mit 0644 ablegen“ (root hat im Dienst kein `CAP_DAC_OVERRIDE`).
- Versionsnummern im signierten Kommentar und in `make release` ohne führende Nullen. Sonst hätten `1.2.3` und `1.02.3` dieselbe Reihenfolge, aber verschiedene Namen; die Liste `abgelehnt` vergleicht Namen.
- `make release` prüft gegen `schluessel/onehumanity-os.pub`, den Schlüssel der Geräte, und bricht ab, wenn er im Repo fehlt. Im Profil user erwartet der VM-Test `bad_package`, sobald der echte Schlüssel eingebaut ist.
- **Merkposten für U5 (erledigt in U5a):**
  - Der Daemon legt Downloads mit 0644 ab. Sitzung und Headless brauchen dafür `ReadWritePaths=/var/lib/onehumanity-os/download`.
  - Prüfen und Entpacken kann länger dauern als die 35 s, die der Daemon heute auf den Dienst wartet. `update.installieren` braucht eine eigene, längere Wartezeit, und „wartet schon“ für dieselbe Version gilt als Erfolg.
- **Offen (Grenze, in `docs/security.md`):** Ein übernommener Einstellungs-Dienst könnte eine eigene Version nach `eingang/` legen; aktiv würde sie erst beim nächsten Gerätestart, sichtbar im Verlauf. Dagegen hilft nur eine zweite Signaturprüfung im Starter. Der Dienst steuert systemd ohnehin (Neustart, Ausschalten, Zeit). Seine Sandbox schützt deshalb vor Fehlern, nicht vor einem Angreifer im Dienst; der Schutz ist, dass nur der Daemon ihn erreicht und er nur feste Befehle annimmt.

Geprüft nach der Durchsicht:
- `make test`: 1102 grün (Python 3.9 und 3.12), 13 neu (Starter: `eingang/`; Dienst: älter als die wartende, Marke scheitert, Platte voll, nicht lesbar; ospaket: führende Nullen, Platte voll, `make release`).
- Voller `make vm-test` mit U4 vor den Fixes: alle Reihen bis einschließlich U3 ohne Fehler. U4 brach nach 9 Prüfungen ab: systemd sperrte den Einstellungs-Dienst nach vielen schnellen Neustarts (Startsperre `start-limit-hit`, kein Fehler im Code). U3 und U4 setzen die Sperre jetzt vor jedem Neustart zurück (`systemctl reset-failed`).
- VM mit den Fixes: `test_u3.py` 23/23, `test_u4.py` 19/19 (neu: Sandbox des Dienstes; entpackt nach `eingang/`, `versionen/` unverändert; beim Gerätestart geholt), `test_m7.sh` 15/15. Die Reihen vor U3 liefen im vollen Lauf davor grün; die Fixes berühren sie nicht.

**Stand 6.12. früh: U5a fertig (OS-Update suchen und laden im Daemon).** Neues Modul `osupdate.py`, neuer Befehl `update.pruefen` (Rolle `einstellungen`):
- Der Daemon fragt die letzten 10 Releases von `DesignStraub/onehumanity-os` ab (eine API-Abfrage, nie aus dem Zwischenspeicher) und prüft jedes streng (reine Funktion `pruefe_release`): kein Entwurf; Tag `v<Version>` ohne führende Nullen; beide Dateien fertig hochgeladen, Größe in den Grenzen, SHA-256 aus `digest`. Vorabversionen zählen nur im Kanal Vorschau. Er wählt die höchste Version, die neuer ist als die aktive und nicht abgelehnt (`waehle`).
- Er lädt Paket und Signatur in den Download-Ordner (Rechte `0644`, SHA-256 verglichen) und ruft `update.installieren` mit 300 s Wartezeit. Danach räumt er immer auf. Wartet die Version schon, lädt er nichts.
- Dafür: `github.py` lädt die Release-Liste (`releases`, wahlweise `frisch`) und beliebige Dateien eines Releases (`datei_laden`). `Einstellungen.dienst` nimmt eine eigene Wartezeit. Sitzung und Headless dürfen in den Download-Ordner schreiben. App-Store und OS-Updates teilen sich einen GitHub-Client (ein Limit je Gerät). Der Testserver der VM kennt jetzt OS-Releases.
- **Selbst entschieden:** Die Merkposten aus der Durchsicht sind damit erledigt. „Wartet schon“ und eine verlorene Antwort des Dienstes zählen als Erfolg, wenn der Dienst die Version danach als wartend nennt. Der Befehl wartet, bis alles fertig ist (wie `app.installieren`).
- **Merkposten:** Ein Paket, das der Dienst ablehnt (Signatur, Kanal), lädt der Daemon sonst bei jeder Prüfung neu: SHA-256 merken (erledigt in U5b, als Paar mit der Signatur). Ein echtes Paket über ein langsames Netz kann länger brauchen als die 30 s von `onectl`; die Einstellungs-Kachel muss das abwarten können (U5c).

Geprüft: `make test` 1141 grün (Python 3.9 und 3.12), davon 39 neu in `test_osupdate.py`. VM: `test_u5.py` 15/15 gegen den Testserver:
- Ohne Release und mit nur einer älteren Version: aktuell, nichts geladen.
- Falsche Prüfsumme: abgelehnt, bevor der Dienst etwas sieht. Fremder Schlüssel: geladen, vom Dienst abgelehnt. Beide Male nichts entpackt, Download-Ordner leer.
- Gültig, daneben eine höhere Vorabversion, die im Kanal Stabil liegen bleibt: geladen, geprüft, nach `eingang/` entpackt, Download-Ordner leer. Ein zweites `update.pruefen` lädt nichts. Nach dem Gerätestart ist die Version aktiv, danach meldet `update.pruefen` „aktuell“.

Weiter grün: `test_a3.py` 26/26 und `test_a6.py` 21/21 (geänderter GitHub-Client), `test_u3.py` 23/23, `test_u4.py` 19/19, `test_m7.sh` 15/15.

**Stand 6.12. früh: U5b fertig (Zeitplan, Kanal, Verlauf, Akku-Regel).** Neuer Befehl `update.kanal`; `update.verlauf` beantwortet jetzt der Daemon:
- **Zeitplan:** erste Prüfung 5 Minuten nach dem Start, dann alle 6 Stunden; nach einem GitHub-Limit dessen Wartezeit (60 s bis 6 h). Fehler zeigen keinen Hinweis, sie stehen nur im Verlauf (derselbe Fehler hintereinander: ein Eintrag mit Zähler) und im Journal.
- **Akku:** Im Akkubetrieb unter 30 % meldet die Prüfung „verschoben“ und lädt nichts (Regel aus U1, `apt_bedingung.darf_laden`). Die Abfrage selbst läuft (wenige KB).
- **Kanal:** `update.kanal` stabil oder vorschau, Vorschau nur im Profil dev.
- **Verlauf:** `update.verlauf` mischt die Wechsel des Starters mit den Einträgen des Daemons (geladen mit Changelog, abgelehnt, Fehler), nach Zeit sortiert. Dazu kommen Kanal, letzte Prüfung und Ergebnis. Antwortet der Einstellungs-Dienst nicht, kommt der Teil des Daemons trotzdem, mit `dienst_fehler`.
- **Zustand** in `os-update.json` (`0600`, atomar, beim Laden geprüft). Ist sie kaputt, ein Verweis oder ein Ordner, beginnt der Daemon leer und startet trotzdem.
- **Abgelehnte Pakete** (die letzten 10) lädt der Daemon nicht noch einmal. Nach einem Wechsel des Kanals zählt alles neu.
- **Signatur zuerst:** Der Daemon lädt zuerst die kleine Signatur und liest ihren signierten Kommentar (ungeprüft, nur ein Vorfilter). Nennt er eine andere Version als das Release (altes Paket unter neuem Tag) oder im Kanal Stabil eine Vorschau, lädt er das Paket gar nicht und merkt sich das Paar. Sonst hätte ein falsch veröffentlichtes Release jedes Gerät alle 6 Stunden bis zu 16 MB laden lassen, und nach 12 Tagen hätten die Einträge „abgelehnt“ den ganzen Verlauf verdrängt.
- **Im VM-Test gefunden:** Zuerst merkte sich der Daemon nur die SHA-256 des Pakets. `ospaket.bauen` baut reproduzierbar, also war das richtig signierte Paket Byte für Byte dasselbe wie das abgelehnte mit der fremden Signatur. Der Daemon hätte es nie geladen (9 von 24 Prüfungen rot). Jetzt zählt das Paar aus Paket und Signatur. Das gilt auch für echte Releases: Wer nach einer falschen Signatur nur die Signatur ersetzt, baut kein neues Paket.
- **Selbst entschieden:** Nach „verschoben“ schaut der Daemon nach 30 Minuten wieder, nicht erst nach 6 Stunden; sonst lädt ein eingestecktes Gerät erst Stunden später. Die Merkliste speichert Paare. Die Signatur kommt zuerst und wird vorgeprüft. Scheitert das Speichern des Zustands, läuft die Prüfung trotzdem (nur ein Eintrag im Log).
- **Merkposten für U5c:** `update.pruefen` kann über ein langsames Netz länger als 30 s brauchen; die Einstellungs-Kachel muss das abwarten können.

Geprüft: `make test` 1186 grün (Python 3.9 und 3.12). VM: `test_u5.py` 27/27 gegen den Testserver (mit echtem minisign):
- Zeitplan im Journal. Ohne Neues „aktuell“; `update.verlauf` nennt Kanal und letzte Prüfung.
- Falsche Prüfsumme: Eintrag „fehler“. Fremder Schlüssel: Eintrag „abgelehnt“; beim nächsten Mal nicht noch einmal geladen.
- Gültig signiert, aber der Kommentar passt nicht (alte Version unter neuem Tag; Vorschau ohne Markierung als Vorabversion): nur die Signatur geladen, abgelehnt, nichts entpackt.
- Akku bei 20 %: verschoben, nichts geladen. Am Netzteil geladen (dasselbe Paket wie das abgelehnte, jetzt mit der richtigen Signatur), Eintrag „geladen“ mit Changelog, kein zweiter Download, nach dem Gerätestart aktiv.
- Kanal Vorschau lädt die Vorabversion; der Verlauf zeigt den Wechsel und die Einträge nach Zeit.

Weiter grün: `test_u3.py` 23/23, `test_u4.py` 19/19, `test_m7.sh` 15/15. Nur mit Unit-Tests geprüft: 30 Minuten nach „verschoben“ (der VM-Test ruft `update.pruefen` direkt auf) und ein Ordner statt `os-update.json`.

**Stand 6.12. früh: U5c fertig (Einstellungen › Updates).** Neuer Bereich „Updates“ in der Einstellungs-Kachel, vor „Über dieses Gerät“:
- Version (mit Kanal, wenn Vorschau), letzte Prüfung mit Ergebnis und „Jetzt prüfen“. „Neustart nötig“ erscheint nur, wenn eine Version wartet oder die Rückkehr vorgemerkt ist, mit „Jetzt neu starten“ (fragt einmal nach). Dazu Debian-Pakete (wie unter „Über dieses Gerät“), der Kanal (nur im Profil dev), die vorherige Version mit „Zurück“ (fragt nach) und der Verlauf, neueste zuerst. Alles nur als Text, Deutsch und Englisch.
- **Prüfen im Hintergrund:** `update.pruefen hintergrund=ja` antwortet sofort; `update.verlauf` meldet `prueft`, die Kachel fragt dann alle 1,5 s nach. So hängt die Kachel nicht an einer langen Antwort (Merkposten aus U5a erledigt). Ein unerwarteter Fehler steht jetzt auch im Verlauf.
- Die Suche findet „Einstellungen: Updates“; der Bereich hat Stichworte in beiden Sprachen.
- **Nebenbei behoben:** Nach „Zwischenspeicher leeren“ zeigte die Kachel nie, wie viele offene Kacheln erst beim Schließen geleert werden (Ergebnis steht unter `ergebnis`).
- **Selbst entschieden:** „Neustart nötig“ zeigt vorerst nur OS-Versionen. Für Debian-Pakete (`/run/reboot-required`, `dpkg.log`) kommt es mit U6, zusammen mit „Neustart empfohlen“. Eine Zeile „Neustart nötig: nein“ gibt es nicht, damit sie nichts Falsches behauptet. „Jetzt prüfen“ zeigt keine Erfolgsmeldung; das Ergebnis steht in der Zeile „Letzte Prüfung“.

Geprüft: `make test` 1192 grün (Python 3.9 und 3.12), neu: `test_einstellungen_seite.py` (Bereiche in Leiste, Inhalt und Stichworten gleich wie `einstellungen.BEREICHE`; alle neuen Texte deutsch und englisch; nur Text). VM: `test_u5.py` 29/29 (neu: Die Einstellungs-Kachel startet „Jetzt prüfen“ mit ihrer Rolle im Hintergrund und liest den Stand, bis die Prüfung fertig ist; Screenshots `artifacts/u5c-0-updates-offen.png`, `u5c-1-updates-wartet.png`, `u5c-2-updates-verlauf.png`). Weiter grün, weil sie Einstellungs-Kachel oder Suche berühren: `test_m1_base.sh`, `test_suche.py` 25/25, `test_f5.py` 27/27, `test_g1.py` 53/53, `test_s1.py` 17/17, `test_s2.py` 27/27, `test_cache.py` 33/33, `test_einrichtung.py` 44/44, `test_m7.sh` 15/15.

**Stand 6.12. früh: U6a fertig („Neustart nötig“ und „Neustart empfohlen“ für Debian-Pakete).** U6 habe ich geteilt: U6a hier, U6b (Inbox und Hinweis „Was ist neu?“) folgt.
- Neues Modul `neustart.py`. Der Daemon liest nur Dateien, ohne root und ohne Prozesse: `/run/reboot-required`, die Startzeit aus `/proc/stat`, `dpkg.log` und die Paketlisten von `trixie-security`. `update.verlauf` hat dafür das Feld `neustart`.
- **Nötig:** `/run/reboot-required` existiert, oder ein Debian-Paket wurde seit dem Start aktualisiert. **Empfohlen:** Eines davon ist ein Sicherheitsupdate und wartet seit mindestens 7 Tagen.
- Einstellungen › Updates: Die Zeile „Neustart nötig“ nennt jetzt alle Gründe (OS-Version, System, Zahl der Pakete, davon Sicherheitsupdates). Ist er empfohlen, heißt sie „Neustart empfohlen“, mit einem Punkt in Warnfarbe und der Zahl der Tage. Der Dauerhinweis in der Inbox kommt mit U6b.
- **Geprüft (nicht geraten), in der VM:** dpkg schreibt Zeilen wie `upgrade libssl3t64:arm64 3.5.9-1~deb13u1 3.5.10-1~deb13u1` in Ortszeit. Die Paketliste heißt `_etc_apt_mirrors_debian-security.list_dists_trixie-security_main_binary-arm64_Packages` (2,3 MB, für alle lesbar). An den echten Daten der VM erkennt der Code die drei openssl-Updates vom 5.12. als Sicherheitsupdates. Das erneute Installieren von seatd durch die VM-Tests zählt als Paket, aber nicht als Sicherheitsupdate.
- **Selbst entschieden:**
  - Sicherheitsupdates erkennt der Daemon an den Paketlisten, nicht wie geplant der Einstellungs-Dienst mit `apt-cache policy`: kein Code als root, kein Prozess. Grenze: Eine Liste kennt nur die neueste Version. Steht dort schon eine neuere als die installierte, zählt die installierte bis zum nächsten Update nicht als Sicherheitsupdate.
  - Nur aktualisierte Pakete zählen (Zeilen `upgrade`), neu installierte nicht. Sie ändern nichts an laufenden Programmen; sonst stünde nach jeder Installation „Neustart nötig“ da.
  - Bekommt ein Paket nach dem Start mehrere Updates, zählt die Zeit des ersten. So schiebt ein zweites Sicherheitsupdate desselben Pakets die Empfehlung nicht hinaus.
  - Kein Hinweis und keine Meldung: Der Stand steht nur in Einstellungen › Updates (mit U6b auch in der Inbox).

Geprüft: `make test` 1204 grün (Python 3.9 und 3.12), neu: `test_neustart.py` (12 Tests: Startzeit, Zeilen von `dpkg.log`, Paketlisten, 7 Tage, Rotation, nur nach Änderung neu lesen, Testschalter nur im Profil dev, Feld in `update.verlauf`). VM: `test_u6.py` 8/8 (echtes System: `dpkg.log` für den Daemon lesbar; Testordner mit einer Kopie der echten Liste von trixie-security: nötig, 2 Pakete, 1 Sicherheitsupdate, empfohlen; `reboot-required` wirkt ohne Neustart des Daemons; Screenshot `artifacts/u6a-1-neustart-empfohlen.png`). Weiter grün: `test_suche.py` 25/25, `test_s1.py` 17/17, `test_u5.py` 29/29, `test_m7.sh` 15/15.

**Stand 6.12. früh: U6b Teil 1 fertig (Inbox).** Teil 2, der Hinweis „Was ist neu?“, folgt.
- Neue System-Kachel „Inbox“ (Modul `inbox.py`, Seite des Daemons mit eigenem Token und Rolle `inbox`, nicht in der Web-cgroup). Sie zeigt nur Nachrichten des Systems; hinein schreibt nur der Daemon:
  - **Neue OS-Version:** beim Start erkannt (höher als beim letzten Start), mit den Punkten aus `CHANGELOG.json` des eigenen Versionsordners, geprüft wie im Einstellungs-Dienst.
  - **Debian-Punkt-Update:** `/etc/debian_version` ist höher als beim letzten Start (etwa 13.7 → 13.8).
  - **Neustart empfohlen** (aus U6a): steht oben, solange er empfohlen ist, mit „Jetzt neu starten“ (fragt einmal nach) und „Updates“ (öffnet Einstellungen › Updates). Lässt sich nicht entfernen.
- Leiste: neues Element `inbox` (Briefumschlag, Standard rechts vor den Einstellungen). Es erscheint nur, solange etwas ungelesen ist, mit einem Punkt in der Akzentfarbe. Ein Klick öffnet die Inbox; die Suche findet sie auch.
- Befehle `inbox.oeffnen`, `inbox.liste`, `inbox.gelesen`, `inbox.entfernen`. Zustand `inbox.json` (`0600`, atomar, beim Laden geprüft, höchstens 50 Nachrichten). Beschrieben in `docs/api.md` und `docs/security.md`.
- **Selbst entschieden:**
  - Das Symbol in der Leiste gibt es nur, solange etwas ungelesen ist. Ein Symbol, hinter dem nichts Neues steht, wäre Ballast.
  - Gezeigt heißt gelesen: Sobald die Kachel die Nachrichten zeigt, sind sie gelesen. Einen Knopf „Gelesen“ gibt es nicht.
  - Beim allerersten Start und nach einem Rücksprung auf eine ältere Version gibt es keine Nachricht. Nach der Installation ist nichts „neu“, und ein Rücksprung steht im Verlauf unter Einstellungen › Updates.
  - Debian-Punkt-Updates bekommen einen festen Text („Fehlerbehebungen und Sicherheitsupdates“). Debian liefert keine kurze Zusammenfassung, die wir prüfen und zeigen könnten.
  - „Neustart empfohlen“ gilt als gelesen bis zum nächsten Sicherheitsupdate; dann erscheint das Symbol wieder. Der Daemon schaut alle 5 Minuten nach.
  - Nachrichten von Apps gibt es nicht. Seiten bekommen keine Berechtigungen, auch keine Benachrichtigungen.

Geprüft: `make test` 1230 grün (Python 3.9 und 3.12), neu: `test_inbox.py` (26 Tests: Versionen und Changelog beim Start, erster Start, Rücksprung, Debian, gelesen, entfernen, „Neustart empfohlen“, höchstens 50, kaputter Zustand, Verweise, Rolle, Kachel nur einmal, Seite ohne HTML aus Daten, Texte in beiden Sprachen). VM: `test_u6b.py` 14/14:
- Erster Start: nur Versionen gemerkt, keine Nachricht, kein Symbol.
- Nach einem Update: je eine Nachricht für die OS-Version (mit dem echten Changelog) und für Debian 13.7 → 13.8; Symbol in der Leiste.
- Die Kachel markiert gelesen, das Symbol verschwindet. Ihr Token darf nur ihre Befehle.
- „Neustart empfohlen“ steht oben und lässt sich nicht entfernen.
- Screenshots `artifacts/u6b-1-leiste-inbox.png`, `u6b-2-inbox.png`, `u6b-3-neustart-empfohlen.png`.

Weiter grün: `test_u6.py` 8/8, `test_g1.py` 53/53 (die Leiste hat jetzt 13 Elemente), `test_g2.py` 39/39, `test_suche.py` 25/25, `test_s1.py` 17/17, `test_f5.py` 27/27, `test_m7.sh` 15/15.

**Stand 6.12. früh: U6b fertig (Teil 2: Hinweis „Was ist neu?“).** Damit ist U6 komplett.
- Neues Modul `hinweis.py`. Nach einem OS-Update erscheint einmal eine kleine Karte unten mittig über der Leiste: „Was ist neu? – Version X ist da – ansehen“. Sie bleibt 8 s; ein Klick öffnet die Inbox mit dem Changelog.
- **Ohne Fokus:** Vor dem Start setzt der Daemon in Sway `no_focus [pid=…]`. Tippen geht in der Kachel weiter. Kann der Compositor das nicht, gibt es keinen Hinweis.
- **Wartet auf einen ruhigen Moment** (reine Funktion `darf_zeigen`): gesperrt, Einrichtung, eine Kachel mit Ton, Mikrofon oder Kamera (wie freigegeben), dazu: frühestens 10 s nach dem Start der Leiste, alle Kacheln geladen, Bildschirm an und nicht gedimmt, Suche und Anpassen zu.
- Die System-Ebene spart sein Rechteck aus. Sonst zeichnete sie Fokusrahmen und Plus darüber, und ein Plus-Feld darunter nähme seine Klicks.
- Die Inbox merkt sich die Version (`hinweis_gezeigt` in `inbox.json`).
- **Selbst entschieden:**
  - Er geht früher weg, wenn ein anderes Fenster nach vorn kommt (Klick in eine Kachel, Suche, Sperren). Sway hebt das fokussierte Fenster über ihn; lieber weg als halb verdeckt. Die Nachricht bleibt in der Inbox, das Symbol in der Leiste auch.
  - „Gezeigt“ heißt: Sein Fenster ist erschienen. Erscheint es nicht in 15 s, versucht es der Daemon später noch einmal, höchstens dreimal je Start.
  - Hat jemand die Nachricht schon in der Inbox gelesen, kommt kein Hinweis mehr.
  - Klick öffnet die Inbox, keine eigene Changelog-Seite: Dort steht der Changelog schon.
  - Grenze: Die `no_focus`-Regeln bleiben bis zum Ende der Sitzung (Sway kann sie nicht entfernen), eine je Hinweis.

Geprüft: `make test` 1259 grün (Python 3.9 und 3.12), neu: `test_hinweis.py` (29 Tests: Regel des ruhigen Moments, Wächter mit Gründen und Versuchen, einmal je Version, gelesen oder Rücksprung ohne Hinweis, ohne Fokus-Sperre kein Hinweis, Platz, Aussparung der Ebene, 8 s, Fenster erscheint nicht, Fokuswechsel, Sperren, Klick über `inbox.oeffnen`, Rolle nur `inbox.oeffnen`, Seite ohne HTML aus Daten). VM: `test_hinweis.py` 18/18:
- Erscheint 15,9 s nach dem Neustart unten mittig über der Leiste (440, 672, 400, 72), auf der Ausgabe der Kachel. Der Fokus bleibt in der Zähler-Seite, Tippen kommt dort an. Nach 8,1 s ist er weg; `inbox.json` merkt sich die Version; Journal: einmal gestartet, gezeigt, ausgeblendet. Screenshot: `artifacts/u6b-4-hinweis.png`.
- Nach einem weiteren Neustart kein Hinweis (25 s gewartet).
- Klick auf die Karte (über dem Plus-Feld): Die Inbox öffnet sich, der Hinweis geht weg. Die Ebene nimmt den Klick nicht (keine Suche).
- Ton in der Kachel (`aplay` im cgroup der Zähler-Seite): kein Hinweis, solange er läuft (Journal „wartet: Ton, Mikrofon oder Kamera“). 3,8 s nach dem Ende erscheint er.

Weiter grün: `test_u6b.py` 14/14, `test_leer.py` 24/24, `test_ziehen.py` 22/22, `test_aufteilung.py` 31/31, `test_suche.py` 25/25, `test_sperre.py` 56/56, `test_m7.sh` 15/15.

**Stand 6.12. früh: U7a fertig (großer Sprung).** Offen bleibt U7b (gebündelte App-Updates).
- Neues Modul `sprung.py`. Alle 6 h (erste Prüfung 5 min nach dem Start) und bei jedem `update.pruefen` liest der Daemon den Kopf von `https://deb.debian.org/debian/dists/stable/Release`: eine Range-Anfrage auf 8 KB, keine Weiterleitung. Der Inhalt gilt als nicht vertrauenswürdig und wird streng geprüft (Origin, Suite, Codename, Version).
- Nennt er einen anderen Codename als `/etc/os-release` und eine höhere Hauptversion, kommt einmal je Codename eine Nachricht `sprung` in die Inbox: „Debian 14 „Forky“ ist erschienen“, dazu „Wäre dieses Gerät bereit?“ mit freiem Speicher und Netzteil.
- Die Bereitschaft rechnet der Daemon bei jeder Abfrage neu; sie steht nicht in `inbox.json`. Wird das Netzteil abgesteckt, zeigt die Inbox das sofort.
- **Selbst entschieden:**
  - Nötig sind 5 GB freier Platz auf `/`, großzügig geschätzt.
  - Gleiche oder niedrigere Hauptversion (etwa ein Gerät mit testing): kein Angebot, auch bei anderem Codename.
  - Entfernt oder gelesen, kommt das Angebot für diesen Codename nicht wieder. Erst ein noch neuerer Codename bringt ein neues.
  - `update.pruefen` prüft den Sprung im Hintergrund mit; die Antwort des Befehls bleibt gleich.
  - Ohne Upgrade gibt es keinen Knopf. Der Text sagt: Das Gerät bleibt bei Trixie und bekommt dort weiter Sicherheitsupdates; der Umstieg ist hier noch nicht möglich.
- Neuer Testschalter `ONEHUMANITY_TESTSCHALTER_DEBIAN` (nur Profil dev, nur `http://127.0.0.1:<port>`). Die Release-Datei für die Tests liefert der Testserver `github_server.py`.

Geprüft: `make test` 1288 grün (Python 3.9 und 3.12), neu: `test_sprung.py` (29 Tests: Kopf lesen mit echter Datei, abgeschnitten nach 8 KB, HTML eines WLAN-Portals, falsche Felder und Steuerzeichen; Range und 8 KB gegen einen Testserver; Status und Weiterleitung sind Fehler; einmal je Codename, auch nach dem Entfernen und nach einem Neustart; noch neuerer Codename; Gerät mit testing; Bereitschaft jedes Mal neu, kaputt oder ohne; Fehler nur im Journal; Wächter; `update.pruefen` startet den Sprung mit; Seite nur Text, alle Texte Deutsch und Englisch). VM: `test_sprung.py` 13/13:
- Testschalter im Journal; der Zeitplan nennt die erste Prüfung nach 300 s.
- stable = trixie wie das Gerät: kein Angebot. Die Anfrage ist eine Range-Anfrage auf die ersten 8 KB.
- stable = forky 14.0: genau ein Angebot, ungelesen, Symbol in der Leiste. Bereitschaft: 5,4 GB frei (wie `statvfs`), nötig 5 GB, Netzteil ja; nichts davon in `inbox.json`. Screenshot: `artifacts/u7-1-sprung.png`.
- Zweite Prüfung: kein zweites Angebot, gelesen bleibt gelesen.
- Laptop im Akkubetrieb (Testschalter STROM): sofort „Netzteil nein, nicht bereit“, ohne neue Prüfung. Screenshot: `artifacts/u7-2-sprung-akku.png`.
- Entfernt: kommt nicht wieder. HTML eines WLAN-Portals statt der Datei: nur „nicht lesbar“ im Journal, keine Nachricht.
- Echte Datei: Während `test_u5` (ohne Testschalter) las der Daemon den Kopf von `deb.debian.org` durch die Netzregel aus U2: „Debian stable ist trixie wie dieses Gerät“, kein Lesefehler.

Weiter grün: `test_u6b.py` 14/14, `test_hinweis.py` 18/18, `test_u5.py` 29/29, `test_a3.py` 26/26, `test_m7.sh` 15/15.

**Stand 6.12. früh: kompletter VM-Lauf über alles von heute Nacht (S2 bis U7a).**
- Erster Lauf: `make vm-test` brach bei `test_g1` ab (2 Fehler). Ursache: Nach dem Rücksprung am Ende von `test_u5` blieb „Neu in Version 0.1.1-u5“ ungelesen in der Inbox. Die Leiste zeigte deshalb das Inbox-Symbol, und bei 1280 px fehlte rechts der Platz für das Ein/Aus-Menü neben der Gruppe; es legt sich dann wie vorgesehen über die Leiste.
- **Behoben:** Nach einem Rücksprung entfernt die Inbox beim Start Nachrichten `os` zu höheren Versionen; sie beschrieben eine Version, die nicht mehr läuft. `test_g1` markiert die Inbox vorher als gelesen und blendet beim Leeren der rechten Gruppe auch `inbox` aus. In der VM geprüft: „Inbox: os-0.1.1-u5 entfernt (läuft nicht mehr, aktiv ist 0.1.0)“.
- Zweiter Lauf: alle 48 Schritte von `make vm-test`, 44 Testskripte, 1261 Prüfungen, 0 fehlgeschlagen, keine Tracebacks im Journal (22 min). `make vm-test-user` (frische VM im Profil user, ohne SSH): 0 Fehler in beiden Starts; er lief vor der Korrektur, die nur die Inbox und einen VM-Test betrifft. `make test` 1289 grün (Python 3.9 und 3.12).
- Beobachtung, nicht geändert: Mit Inbox-Symbol, Favoriten in der Mitte und 1280 px Breite passt das Ein/Aus-Menü in Form „breit“ nicht mehr neben die rechte Gruppe und legt sich über sie. Das ist der vorgesehene Ausweg.

**Stand 6.12. vormittags: minisign auf dem Mac (nach deinem OK), Gegenprüfung in der VM am Nachmittag.**
- Homebrew brachte minisign **2.0.0** (Debian: 0.12), dazu `libsodium` 1.0.22; sudo war nicht nötig. **Gefunden:** 2.0 erzeugt ohne `-E` Schlüssel mit SLH-DSA (Post-Quanten-Verfahren) und schreibt deren Signaturen nach `<datei>.minisig2`. Die Geräte prüfen mit 0.12 und kennen nur Ed25519. Das alte `make release` hätte trotzdem „fertig“ gemeldet, weil die Gegenprüfung auf dem Mac grün war; erst das Gerät hätte jedes Update abgelehnt.
- **Behoben** (04d995f, Doku c7d80d4): `make release` prüft den öffentlichen Schlüssel nach derselben Regel wie der Einstellungs-Dienst (`ospaket.schluessel_zeile`: nur Ed25519) und legt den Namen der Signatur mit `-x` fest (immer `<paket>.minisig`). Fehlt der Schlüssel, nennt es `minisign -G -E`.
- **Auf dem Mac geprüft** (Wegwerf-Schlüssel, Kopie des Repos): Ed25519 → Paket und Signatur, Gegenprüfung grün; SLH-DSA → abgelehnt, nichts gebaut; geheimer und öffentlicher Schlüssel passen nicht zusammen → Gegenprüfung scheitert; kein Schlüssel → Meldung mit dem Befehl. Die Signaturen von 2.0 haben dasselbe Format wie die von 0.12. `make test` 1292 grün (Python 3.9 und 3.12).
- **Dein Schlüssel** (685daa6): von dir auf dem Mac mit `minisign -G -E` erzeugt, Ed25519, ID 58B3B5840E7F82B0. Der geheime liegt passwortgeschützt in `~/.minisign/` (nie im Repo, nie in der VM), der öffentliche als `schluessel/onehumanity-os.pub` im Repo; `install.sh` legt ihn auf dem Gerät ab. Neuer Unit-Test: Der Schlüssel im Repo ist Ed25519, daneben liegt kein geheimer.
- **In der VM gegengeprüft** (minisign 0.12, Python 3.13, aufgerufen wie im Einstellungs-Dienst mit `-V -H -Q -P … -m … -x …`): Paket vom Mac mit dem passenden Schlüssel → gültig, Kommentar `version=0.1.0 kanal=stabil`; fremder Schlüssel → abgelehnt; Paket nach dem Signieren verändert → abgelehnt; Inhalt mit `ospaket` der eingespielten Version → ok (Version 0.1.0, Kanal stabil, Changelog). Im ersten Versuch hatte mein Prüfskript gültigen und fremden Schlüssel vertauscht; die Prüfung lief danach mit der richtigen Zuordnung noch einmal, da schon mit dem Stand von `u7b` (`ospaket.py` dort unverändert). Dazu mit dem Stand von `updater`: `test_u4` 19/19, M7 15/15.
- Damit ist das Signieren fertig. **Noch nie gemacht:** ein echtes Release mit deinem Schlüssel; das Passwort fragt `make release` erst dann ab. Laden kann das Gerät es nur aus einem öffentlichen Repo (Frage 1 unten).

**Stand 6.12. nachmittags: U7b fertig (gesammelte App-Updates). Damit ist U7 komplett.**
- **Inbox, Art `apps`** (`appupdates.py`): Nach jeder Prüfung des Stores (beim Öffnen und täglich) steht in der Inbox eine Nachricht „App-Updates“ mit den neueren Releases der installierten Apps. Neu und ungelesen wird sie höchstens einmal pro Woche und nur, wenn etwas dabei ist, das die letzte Nachricht noch nicht nannte (`apps_angeboten`: Zeit und `kennung@version`). Dazwischen ändert sich still nur die Liste. Geht die Uhr zurück, gilt die Woche als vorbei.
- **Rechte-Regel:** Ohne Einzelbestätigung nur Updates ohne neue Rechte, also gleiche Domains und kein neues WebAssembly (`apppaket.rechte_geaendert`). Der Store prüft das beim Installieren noch einmal (sonst 409 `new_permissions`). Updates mit neuen Rechten zeigt die Nachricht mit „neue Rechte“; „Ansehen“ öffnet den Store, bestätigt wird einzeln wie in A6.
- **„Alle installieren“** (Knopf in der Inbox, Befehl `update.apps_installieren`): prüft vorher neu und installiert alle Updates ohne neue Rechte, auch bei offener Kachel und im Akkubetrieb, weil du es selbst auslöst.
- **Automatik** (Einstellungen › Updates, `update.apps_automatisch an|aus`, Standard aus): nach jeder Prüfung; nie mit neuen Rechten, nie im Akkubetrieb unter 30 %, nie, solange die App eine offene Kachel hat, und nie, wenn sich die Kacheln nicht lesen lassen.
- **Verlauf:** Jedes Update einer installierten App (einzeln, gesammelt oder automatisch) bekommt einen Eintrag `app` mit „vorher“ und „automatisch“. Erfolgsmeldungen gibt es keine. `update.verlauf` liefert dazu `apps` (Option, wartende Updates, davon mit neuen Rechten, `bekannt`).
- **Rollen:** Die Inbox darf `update.apps_installieren` und `store.oeffnen`, nicht die Automatik; die Einstellungen dürfen beides. Die Suche findet die Befehle.
- **Selbst entschieden:** Die Befehle heißen wie im Plan mit Unterstrich; dafür erlaubt `commands.NAME_RE` jetzt Unterstriche im zweiten Teil des Namens.
- **Grenzen:** Nach einem Neustart des Daemons kennt der Store die Liste erst nach der nächsten Prüfung (Einstellungen: „Noch nicht geprüft“). Antworten von GitHub gelten 10 min (wie im App-Store); ein Release aus diesen 10 min sieht erst die nächste Prüfung.

Geprüft: `make test` 1341 grün (Python 3.9 und 3.12). In der VM drei Läufe; die ersten beiden fanden nur Fehler in Tests:
- `test_u7b` 26/26: eine ungelesene Nachricht mit beiden Test-Apps (die Uhr mit neuer Domain als „neue Rechte“), am nächsten Tag still die neue Liste, nach einer simulierten Woche wieder eine neue Nachricht; „Alle installieren“ per Tastatur installiert nur den Rechner; das Token der Inbox darf die Automatik nicht (403); die Automatik installiert nicht bei offener App und nicht im Akkubetrieb unter 30 %, danach von selbst; Verlauf mit beiden Einträgen; aufgeräumt.
- Gegenproben: `test_a3` 26/26, `test_a5` 23/23, `test_a6` 21/21, `test_u6b` 14/14, `test_s1` 17/17, `test_u5` 29/29, `test_hinweis` 18/18, `test_sprung` 13/13, M7 15/15.
- **Gefunden und behoben (nur Tests):** (1) Die erste Prüfung fand 1.1.0 nicht, weil das Installieren das neueste Release für 10 min zwischengespeichert hatte; der Test startet jetzt vorher neu. (2) `test_u6b` erwartete `inbox.json` ohne das neue Feld `apps_angeboten`. (3) Seit U7b schreibt jedes App-Update einen Verlauf-Eintrag; `test_a3`, `test_a5` und `test_a6` ließen ihre liegen, Einstellungen › Updates zeigte sie, und `test_u7b` zählte sie mit. Das gemeinsame Aufräumen entfernt sie jetzt; nach dem dritten Lauf steht kein Eintrag der Test-Apps mehr im Verlauf.
- Screenshots: `artifacts/u7b-1-inbox.png`, `artifacts/u7b-2-nach-alle.png`, `artifacts/u7b-3-einstellungen.png`, `artifacts/u7b-4-verlauf.png`.

**Stand 6.12. abends: U8 fertig. Damit ist der Updater (U1–U8) komplett.**
- **Doku:** `docs/security.md` mit dem Ablauf zum Signieren von Releases (Schlüsselort, Sicherung, Verlust) und der Liste der Hosts, die das System erreicht, einschließlich resolved, timesyncd, networkd und iwd. Dazu Verweise in `docs/api.md` und `CLAUDE.md`. `docs/packages.md`: U5–U7a und das saubere Beenden brauchen kein neues Paket.
- **Geprüft:** `make test` 1400 grün (Python 3.9 und 3.12). `make vm-test` über alles auf main 67e4e23 plus Doku: EXIT 0, 1336 Prüfungen in 46 Tests, 0 fehlgeschlagen (17:44–18:07). `make vm-test-user` (frische VM ohne SSH, zwei Starts): je 18 von 18, 0 Fehler. Screenshots aller Tests liegen in `artifacts/`.
- **Befunde für später:**
  - Die Netz-Konfiguration echter Geräte ist offen. In der VM richtet cloud-init DHCP ein (netplan, nur die Ethernet-Karte). Für WLAN legt das Repo nichts an: weder iwd mit `EnableNetworkConfiguration` noch eine networkd-Datei. Ungetestet, die VM hat kein WLAN. Das gehört zur Frage nach dem Zielgerät.
  - NTP-Server, die das Netz per DHCP meldet, sind ungetestet: Das VM-Netz meldet keine.

Weiter (deine Priorität vom 6.12. abends): zuerst die zwei Punkte zur Suche aus deinem Test in 4K. Die Suche öffnet nie ins aktuelle Fenster, und Symbole überdecken Text. Danach Account-Manager H2 (VM-Lauf), H3 und H6.

**Geprüft (nicht geraten), 5.12.**
- **Debian-Updates laufen schon:** `unattended-upgrades` 2.12 kommt mit dem Image und ist aktiv: Paketlisten und Installation einmal am Tag (`apt-daily` 6 und 18 Uhr ± 12 h, `apt-daily-upgrade` 6 Uhr ± 60 min), letzter Lauf heute 7:20. Erlaubt sind `trixie` (Punkt-Updates) und `trixie-security`, nicht `trixie-updates`, `trixie-backports` oder forky. Spiegel: nur `https://deb.debian.org/debian` und `…/debian-security`. Stand Debian 13.8. Bei Kernel-Updates legt ein Hook von unattended-upgrades `/run/reboot-required` an.
- **Gefahr für die laufende Sitzung:** Das Paket `seatd` startet seinen Dienst bei jedem Update neu (`deb-systemd-invoke restart` im postinst). Sway bekommt Bildschirm und Eingabe über seatd. Ein seatd-Update im Hintergrund beendet deshalb vermutlich die Sitzung (noch nicht ausprobiert, Test in U1).
- **Signatur-Werkzeuge in trixie:** `minisign` 0.12 (82 KB, nutzt das schon installierte `libsodium23`) und `signify-openbsd` 32 (222 KB, nutzt `libbsd0`), je 1 neues Paket. Die Python-Standardbibliothek kann Ed25519 nicht prüfen.
- **Eigener Code** liegt flach in `/usr/local/lib/onehumanity-os/{onehumanity_os,shell}` (root, nur lesbar); Sitzung und Einstellungs-Dienst starten dort. Keine Versionen, kein Verweis.
- **Sicherer Start** steckt in `zuletzt.py` (Startzähler; stabil = Shell erreicht die API, danach 30 s ohne Absturz; nach 2 gescheiterten Starts leeres Raster). Er läuft im Daemon selbst und hilft nicht, wenn eine neue Version gar nicht startet.
- **Eine Inbox gibt es nicht** – weder im Code noch in den Aufträgen zu Erweiterung 1, 2 und App-Store. Dieser Auftrag setzt sie dreimal voraus (Frage 3).
- **Netz:** Der App-Store-Plan (A4) sperrt den Daemon per dnsmasq-`nftset` auf die GitHub-Hosts; das dnsmasq der VM kann `nftset`. apt läuft als root in `apt-daily*.service` und darf heute überallhin.
- **Überlagerung:** Alle Fenster sind schwebend, die Suche ist eine System-Seite als Ebene. Sway 1.10 kennt `no_focus <Kriterien>` und das Kriterium `pid` (Handbuch in der VM).
- **App-Updates** (A6 im App-Store-Plan): Prüfung beim Öffnen des Stores und täglich, Angebot im Store.

**Entscheidungen** (Vorschläge, freigegeben am 5.12.)
- **Sicherheit und Debian-Punkt-Updates: `unattended-upgrades` bleibt** – Debians Werkzeug, schon installiert, kein neues Paket. Eine eigene Datei `/etc/apt/apt.conf.d/52onehumanity-os` (Debians Datei bleibt unverändert) erlaubt nur `trixie-security`, `trixie` und `trixie-updates` (stabile Korrekturen, z. B. Zeitzonen); forky und backports nie. Kein automatischer Neustart. Timer-Drop-ins: 5 min nach dem Start, danach alle 6 h (`APT::Periodic::* "always"` kann `apt.systemd.daily`). Die Webview-Engine (WPE WebKit) kommt aus trixie und bekommt so ihre Sicherheitsupdates (**Korrektur 6.12.: stimmt nicht – `wpewebkit` hat in Debian 13 keine Sicherheitsunterstützung, siehe 3k**); cog selbst bleibt fest auf 0.18.5 aus forky (Pin wegen des Klickfehlers) und bekommt keine (Grenze).
- **Sitzung schützen:** Eine kleine `/usr/sbin/policy-rc.d` verbietet im laufenden Betrieb Neustarts von `seatd.service` und unseren `onehumanity-os-*`-Diensten. Das Paket wird trotzdem installiert; die neue Version wirkt nach dem nächsten Neustart, wie im Auftrag. Andere Dienste (z. B. `iwd`) starten weiter neu, das ist nur eine kurze Unterbrechung.
- **„Neustart nötig“** = `/run/reboot-required` existiert, oder `dpkg.log` zeigt seit dem Start installierte Pakete, oder eine OS-Version wartet. Ob ein Paket aus `trixie-security` kam, sieht der Einstellungs-Dienst an der Herkunft der installierten Version (`apt-cache policy`). Wartet ein Sicherheitsupdate länger als 7 Tage: Dauerhinweis „Neustart empfohlen“ in der Inbox.
- **Eigener OS-Code als A/B:** `/usr/local/lib/onehumanity-os/versionen/<version>/` und der Verweis `aktuell` – dieser Ort statt `/opt`, damit Units, Pfade und Tests bleiben. Es bleiben höchstens die aktive, die vorherige und eine wartende Version.
  - Paket: `onehumanity-os-<version>.zip` mit `onehumanity_os/`, `shell/` und `CHANGELOG.json` (Schema: höchstens 3 Punkte zu je höchstens 120 Zeichen, optional Details; Anzeige nur mit `textContent`).
  - Signatur mit **minisign**: Der signierte „trusted comment“ bindet Version und Kanal an die Signatur. So lässt sich kein altes, gültig signiertes Paket unterschieben (Downgrade). Der öffentliche Schlüssel liegt fest in `/usr/local/lib/onehumanity-os/schluessel/`, außerhalb der Versionen, und wird nie durch ein Update ersetzt. Schlüsselwechsel nur mit Neuinstallation (Grenze).
  - Ablauf: Der Daemon prüft die Releases des Repos (Kanal Stabil = ohne `prerelease`; Vorschau zusätzlich, nur im Profil dev) und lädt Paket und `.minisig`. Der Einstellungs-Dienst (fester Befehl, kein Netz) kopiert beides, ohne Verweisen zu folgen, in einen root-eigenen Ordner und prüft nur die Kopie: Größe, Signatur, Version größer als die aktive, Kanal. **Erst danach** entpackt er – mit dem geprüften Entpacker aus `apppaket` (Rechte für Systemcode: root, 0644/0755) – nach `versionen/.neu-*` und benennt um. Die Version wartet.
  - Starter (fest, außerhalb der Versionen), läuft vor Einstellungs-Dienst und Sitzung: Wartet eine Version, setzt er `aktuell` atomar um (neuer Verweis, dann `rename`). Er zählt die Starts der neuen Version; ist sie nach 2 Starts nicht stabil, setzt er `aktuell` zurück, startet den Einstellungs-Dienst neu und schreibt den Rücksprung in den Verlauf. Stabil = Regel des sicheren Starts, und der Einstellungs-Dienst antwortet. Units und Dateien außerhalb der Versionen ändert ein OS-Update nicht; das bleibt Sache von `install.sh` bzw. dem späteren Image (Grenze).
  - „Zur vorherigen Version zurück“ merkt den Wechsel nur vor; er wirkt beim nächsten Start. Die Einstellungen bieten „Jetzt neu starten“ an, zwingen aber nie.
  - Debian-Punkt-Update erkennen: `/etc/debian_version` ändert sich zwischen zwei Starts (z. B. 13.8 → 13.9); dazu ein fester kurzer Changelog.
- **Signieren:** `make release` auf deinem Mac baut das Paket, prüft den Changelog, signiert mit `minisign -S -t "version=… kanal=…"` und lädt nichts hoch. Der geheime Schlüssel liegt nie im Repo, nie in der VM, nie in CI (Ort: Frage 2). Für die Tests erzeugt das Profil dev in der VM einen Wegwerf-Schlüssel; dem vertraut der Einstellungs-Dienst nur im Profil dev.
- **Hinweis „Was ist neu?“:** kleine System-Seite (eigenes Token, Rolle `hinweis`), schwebend unten mittig über der Leiste, 8 s, Klick öffnet den Changelog. Sie erscheint ohne Fokus: Der Daemon setzt `no_focus [pid=…]`, bevor das Fenster erscheint. „Gezeigt für Version X“ steht im Zustandsverzeichnis → nie wieder. Der Hinweis wartet, solange gesperrt ist, die Einrichtung läuft oder eine Kachel Ton spielt oder Mikrofon oder Kamera nutzt (Erkennung aus Stromsparen S3). Grenze: Video ohne Ton ist so nicht erkennbar.
- **Inbox** (Frage 3 = ja): System-Kachel (Seite des Daemons, eigenes Token, Rolle `inbox`), nur Nachrichten des Systems: Changelogs, „Neustart empfohlen“ (bleibt bis zum Neustart), das einmalige Angebot einer neuen Debian-Hauptversion, gebündelte App-Updates. JSON im Zustandsverzeichnis, Schema-geprüft, Anzeige nur mit `textContent`. Erreichbar über die Suche und ein optionales Symbol in der Leiste (Punkt bei Ungelesenem).
- **App-Updates:** A6 prüft weiter täglich, bietet aber gesammelt an: höchstens einmal pro Woche eine Nachricht mit „Alle App-Updates installieren“. Option „automatisch installieren“, Standard aus; auch wenn sie an ist, wird ein Update mit geänderten Domains nie automatisch installiert (Bestätigung wie in A6). Tests mit austauschbarer Uhr.
- **Großer Sprung:** Alle 6 h liest der Daemon `https://deb.debian.org/debian/dists/stable/Release`. Steht dort nicht mehr `trixie`, kommt das Angebot einmal in die Inbox, dazu die Prüfung, ob das Gerät bereit wäre (freier Platz, Netzteil). Das Upgrade selbst baue ich nicht.
- **Netz** – nur diese Hosts, Umsetzung wie A4 (dnsmasq-`nftset`, Regel je cgroup, nur TCP 443, sonst verwerfen): Daemon `api.github.com`, `github.com`, `release-assets.githubusercontent.com`, neu `deb.debian.org` (nur für die Release-Datei); apt (`apt-daily*.service`) nur `deb.debian.org`. Die Liste kommt in `docs/security.md`.
- **Zeitplan und Fehler:** erste Prüfung 5 min nach dem Start, dann alle 6 h. Fehler (kein Netz, Limit 403/429): kein Hinweis, nur ein Eintrag im Verlauf; neuer Versuch im nächsten Takt, bei Limit nach der Wartezeit von GitHub.
- **Akku:** Im Akkubetrieb unter 30 % lädt der Updater nichts außer der Prüfung selbst (wenige KB); für apt über eine `ExecCondition` an den Timer-Diensten. Jedes Update gilt damit als „groß“, weil sich die Größe vorher nicht verlässlich schätzen lässt.
- **Einstellungen › Updates:** Version, letzte Prüfung, ausstehend je Art, Neustart nötig ja/nein; Verlauf mit Datum, Art, Version, Changelog und Rücksprüngen (im Zustandsverzeichnis; Einträge des root-Teils über den Einstellungs-Dienst); Knöpfe, Option, Kanal (Vorschau nur im Profil dev). Befehle `update.pruefen`, `update.verlauf`, `update.zuruecksetzen`, `update.apps_installieren`; die Suche findet sie.

**Schritte** (jeder mit Unit- und VM-Tests, eigenem Commit und Meldung)
- **U1** – Debian-Teil: eigene apt-Datei, Timer, `policy-rc.d`, Akku-Bedingung. Tests: nur erlaubte Quellen aktiv (`unattended-upgrade --dry-run --debug` nennt genau diese); seatd-Neustart beendet die Sitzung (nachweisen), mit `policy-rc.d` passiert nichts.
- **U2** – Netz: Host-Listen und Regeln für Daemon und apt. VM-Test: apt erreicht `deb.debian.org`, aber nicht `example.com`; alle bisherigen Netzsperre-Proben grün.
- **U3** – Versionen und Starter; `install.sh` und `deploy.sh` auf `versionen/` + `aktuell`. VM-Tests: Wechsel beim Start; Version mit absichtlichem Startfehler → nach 2 Starts Rücksprung mit Eintrag im Verlauf; zurück per Befehl.
- **U4** – Paket und Signatur: `minisign` (Begründung in `docs/packages.md`), Changelog-Schema, `make release`, Prüfung im Einstellungs-Dienst. Tests: gültig → installiert und nach Neustart aktiv; fehlende oder falsche Signatur, ältere Version, falscher Kanal → abgelehnt, nichts entpackt.
- **U5** – Prüfen und Laden im Daemon (GitHub-Releases gegen einen lokalen Test-Server im Profil dev, wie im App-Store-Plan), Zeitplan, Fehler nur im Verlauf, Befehle, Einstellungen › Updates.
- **U6** – Inbox, Hinweis, „Neustart empfohlen“. VM-Tests: Hinweis genau einmal; der Fokus bleibt in der Kachel (Tippen geht weiter); zurückgehalten, solange eine Testkachel Ton spielt (braucht Ton in Kacheln aus Stromsparen S3).
- **U7** – App-Updates gebündelt (simulierte Woche); großer Sprung (Angebot und Prüfung mit simulierter Release-Datei).
- **U8** – Doku (`CLAUDE.md`, `docs/api.md`, `docs/security.md` mit Signier-Ablauf, Schlüsselort und Host-Liste, `docs/packages.md`), alle Tests, Bericht.

**In der VM nicht realistisch testbar:** echte Sicherheitsupdates (nur Konfiguration und `--dry-run`), ein echter Sprung auf Debian 14 (nur simuliert), Akku unter 30 % (nur Test-Backend), Kamera und Video ohne Ton, echte GitHub-Releases (bis es ein signiertes Release gibt), Dauer und Datenmenge echter Updates.

**Offene Fragen an dich** (beantwortet am 5.12.: alle Vorschläge angenommen)
1. **Repo für System-Releases:** `DesignStraub/onehumanity-os`, das Repo dieses Projekts (Vorschlag)? Das Gerät lädt ohne GitHub-Anmeldung, das Repo muss also öffentlich sein. Soll es privat bleiben, brauchen wir ein eigenes, öffentliches Release-Repo.
2. **Ort des Signaturschlüssels:** Vorschlag: Schlüsselpaar mit minisign auf deinem Mac erzeugen. Der geheime Schlüssel ist mit Passwort geschützt (Standard bei minisign) und liegt außerhalb des Repos (z. B. `~/.minisign/onehumanity-os.key`), eine Sicherung offline (Passwort-Manager oder USB-Stick). Signiert wird nur auf deinem Mac. Dafür braucht der Mac `brew install minisign` – eine Host-Installation, nur mit deinem OK.
3. **Inbox:** Soll ich eine schlanke Inbox (System-Kachel, nur Nachrichten des Systems) als Teil des Updaters bauen (Vorschlag)? Ohne sie stehen Changelog, Angebote und „Neustart empfohlen“ nur in Einstellungen › Updates.
4. **Reihenfolge:** App-Store → Stromsparen → Updater → Erweiterung 3 (Vorschlag)? Der Updater braucht vom App-Store die App-Updates (A6) und die Host-Sperre (A4), vom Stromsparen die Ton-Erkennung, den Ton in Kacheln und das Netzteil. Erweiterung 3 wartet ohnehin noch auf die Farben.

## 3h. Account-Manager – einmal entsperren, überall angemeldet (Auftrag: `docs/auftrag/account-manager.md`)

Stand 5.12. abends: **H1 erreicht – Halt, wie der Auftrag es verlangt.** Das System nutzt cog (WPE WebKit). Unten stehen Aufwand, Messwerte und Folgen eines Wechsels auf Chromium, dazu eine Variante ohne Wechsel. **Gebaut ist nichts davon; ich warte auf deine Entscheidung (Frage 1).** Voraussetzung laut Auftrag ist außerdem der Updater (3g, freigegeben, noch nicht begonnen).

**Stand 5.12. spät: entschieden – Variante B, wir bleiben bei cog.** Frage 1 hast du mit B beantwortet. Die Fragen 2 und 3 lässt du mich selbst entscheiden, also gelten meine Vorschläge:
- Reihenfolge: Stromsparen, Updater, Account-Manager, Sandbox-Runner, dann Erweiterung 3, sobald die Farben da sind.
- Das Passwort wird im Profil user Pflicht, im Profil dev bleibt es freiwillig.
- H4 und H5 (nur Variante A) entfallen. Passwort-Manager und Passkeys bleiben eine spätere, eigene Entscheidung.
- Damit ist Stromsparen S2 frei (eine cgroup je Kachel).

**Stand 6.12. abends: H2 gebaut, in der VM noch nicht geprüft** (Branch `h2`, noch nicht auf main; die VM war belegt).
- **Passwort beim Einstellungs-Dienst (root):** Hash und Fehlversuche liegen in `/var/lib/onehumanity-os/konto/passwort.json` (Ordner `0700` über `StateDirectory`, Datei `0600`). Neue feste Befehle: `konto.stand`, `konto.pruefen`, `konto.setzen`, `konto.entfernen` (nur dev), `konto.uebernehmen`. Der Daemon reicht Passwörter nur durch und speichert nichts. Ein Passwort aus `sperre.json` zieht beim Start um. Antwortet der Dienst nicht, bleibt das Gerät gesperrt.
- **Profil user:** Das Passwort ist Pflicht. Die Einrichtung zeigt kein „Überspringen“, Abschließen geht erst mit Passwort (409 `password_required`), Entfernen gibt 409. Auch mit Merker beginnt die Sitzung mit der Einrichtung, solange kein Passwort gesetzt ist.
- **Einstellungen › Konto:** Passwort setzen, ändern und (nur dev) entfernen. Der Sperrbildschirm behält Jetzt sperren, automatisch sperren und den Hintergrund. Fehler stehen jeweils im passenden Bereich.
- **`system.sperren`:** wirkt wie `sperre.sperren` (Super+L) und geht auch gesperrt und während der Einrichtung.
- **Entschieden:**
  - Kein `ext-session-lock`: cog kann keine Sperrfläche sein (`docs/security.md` Punkte 19 und 32).
  - Kein PAM: Das Passwort gehört zum Gerät, nicht zu einem Linux-Konto. Das ist eine Abweichung vom „z. B. über PAM“ des Auftrags; der privilegierte Helfer ist der vorhandene Einstellungs-Dienst.
  - Kein neues Paket.
- **Bekannte Grenze:** Nach einer Rückkehr zu einer Version vor H2 gibt es kein Passwort (`docs/security.md` Punkt 32 a). Heute läuft kein Gerät im Feld; vor der ersten Auslieferung braucht der Rücksprung eine Sperre für solche Ziele.
- **Tests:**
  - Unit-Tests: 1438 grün auf Python 3.9 und 3.12.
  - VM: `tests/vm/test_h2.py` ist neu (root-Datei, `one` liest nichts, kein Hash in API, Dateien oder Journal, Wartezeit nach Neustart des Dienstes, Umzug, Profil user per Drop-in, zwei Bilder). S5 und S10 prüfen jetzt die root-Datei. **Noch nicht gelaufen** (am 7.12. nachgeholt, siehe unten).

**Stand 7.12. abends: H2 auf dem Stand von main und in der Test-VM geprüft** (Branch `h2-main`, seit 7.12. abends auf main, in deiner Anzeige-VM noch nicht; der alte Branch `h2` bleibt unverändert).
- Auf main gesetzt (Rebase). Konflikte gab es nur, wo beide Seiten etwas ergänzt hatten: der Bereich „Konto“ neben dem neuen „Dateien“, die Befehle, die gesperrt und während der Einrichtung gehen (`system.sperren` neben `POST /api/bereit`), die Importe zweier VM-Tests und die Doku. Der Punkt zu den Grenzen in `docs/security.md` heißt jetzt 32 (main hat 29 bis 31 dazubekommen).
- Beim ersten VM-Lauf gefunden, beides Fehler im neuen Test, nicht im Code:
  - Der Test setzte das Passwort in der Einrichtung über die CLI. Die bekommt während der Einrichtung 423 (so gewollt). Jetzt setzt es die Einrichtungs-Seite mit ihrem Token, wie beim Tippen; dass die CLI 423 bekommt, prüft der Test mit.
  - Das „Weiter“ der Einrichtung setzt Tastatur und Zeitzone (hier New York, weil die Test-VM noch die Tastatur `us` hatte). Der Test stellte beides nicht zurück, und seine Startzeit für `journalctl` stand ohne Zone. Danach lag sie 5 Stunden in der Zukunft: Das Protokoll war leer, „kein Hash im Journal“ war nur leer bestanden, und `test_einrichtung` schlug danach fehl, weil die Zone noch auf New York stand. Jetzt steht die Startzeit in UTC, und Sprache, Tastatur und Zone werden gesichert und zurückgestellt.
- Geprüft (7.12., Test-VM, cog `+onehumanity9`): `make test` mit 1761 Tests grün (Python 3.9 und 3.12). `test_h2` 43 von 43, zweimal hintereinander (wiederholbar). Dazu 15 VM-Tests, die Sperre, Einrichtung, Einstellungs-Dienst, Einstellungen und Leiste berühren, alle grün: `sperre`, `einrichtung`, `s5`, `f5`, `s0`, `fokus`, `leiste_ebene`, `ausblenden`, `oeffnen`, `s1`, `u5`, `u6`, `u7b`, `cache`, `skalierung` (`u2` nicht, er erreicht echte Hosts). `make vm-test-user` (frische VM im Profil user, ohne SSH): grün, beide Starts 20 von 20; die Sitzung beginnt mit der Einrichtung. Danach ein Gesamtlauf auf `h2-main` (19:34 bis 20:03): 57 VM-Tests und `m7`, alle grün, 1645 Prüfungen; ohne `m1` (Grundsystem mit Neustart) und ohne die Tests, die echte Hosts erreichen (`u2`, `a4`, `werbeblocker`, `sprung`). Bilder: `artifacts/h2-1-konto.png` (Einstellungen › Konto), `artifacts/h2-2-pflicht-passwort.png` (Passwort-Schritt ohne „Überspringen“), `artifacts/e2-user-profil.png`. Nebenbefund dabei: die Uhrzeit der Einrichtung (3l, „Befunde, noch offen“).
- Offen bleibt die bekannte Grenze oben (Rücksprung auf eine Version vor H2).

**Stand 7.12. abends: H3 vorgeprüft, gebaut ist nichts** (Test-VM, an einem Probe-Dateisystem in einer Datei; die Platte der VM blieb unberührt, fscrypt ist danach wieder entfernt, Paketliste wie vorher).
- Paket `fscrypt` 0.3.5-1+b5 (trixie), 5,8 MiB, hängt nur an `libc6` und `libpam0g` (beide schon da). `libpam-fscrypt` ist nur vorgeschlagen; wir brauchen es nicht.
- Kernel: `CONFIG_FS_ENCRYPTION=y`, die Verfahren als Module (`AES_ARM64_CE`, `XTS`, `ADIANTUM`). Die CPU der VM meldet `aes` und `pmull`, der Pi 5 (Cortex-A76) hat sie auch; Adiantum steht für Geräte ohne AES-Befehle bereit.
- Dem Wurzel-Dateisystem fehlt `encrypt` weiterhin (bestätigt). Der Ordner des Zustands ist ein Bind-Mount davon (`/dev/vda1[/home/one/.local/state/onehumanity-os]`, `nosuid,nodev,noexec`). fscrypt braucht also `encrypt` auf `/` und legt seine Metadaten in `/.fscrypt` ab. Ob `tune2fs -O encrypt` im laufenden Betrieb geht, prüfe ich beim Bau.
- Ohne Terminal geprüft:
  - `fscrypt setup` schreibt `/etc/fscrypt.conf`: Policy v2, AES-256-XTS für Inhalte, AES-256-CTS für Namen, Argon2id mit 128 MiB und 4 Threads, auf das Gerät eingemessen.
  - `fscrypt encrypt --source=custom_passphrase` und `fscrypt unlock` nehmen das Passwort von stdin, nie als Argument.
  - Gesperrt zeigt der Ordner nur verschlüsselte Namen, und Lesen schlägt fehl. Ein falsches Passwort lehnt `unlock` ab („incorrect key provided“); mit dem richtigen ist der Inhalt wieder lesbar.
  - Die Datei des Schutzes liegt root `0600` in `.fscrypt/protectors`.
- Für den Bau folgt daraus:
  - Der Einstellungs-Dienst entsperrt beim ersten Entsperren nach dem Start; er prüft das Passwort ohnehin (H2).
  - Ein neues Passwort (`konto.setzen`) ändert auch die Passphrase des Schutzes (`fscrypt metadata change-passphrase`; ohne Terminal noch ungeprüft).
  - `encrypt` und `fscrypt setup` einmal bei der Installation.
- Offen: Profil dev ohne Passwort (dann ohne Verschlüsselung?) und Daten, die vor H3 unverschlüsselt im Ordner liegen.

**Stand 8.12.: H3 gebaut und in der Test-VM geprüft** (auf main seit 8.12. per Fast-Forward, `make test` 1921 grün; in deiner Anzeige-VM noch nicht).
- **Was jetzt geht:** Mit Passwort bleiben Anmeldungen bei Websites erhalten, auch über einen Neustart. Cookies (`cog --cookie-jar`) und Website-Daten (`XDG_DATA_HOME`: localStorage, IndexedDB) liegen je Website verschlüsselt im Speicher (Variante B vom 5.12.). Ohne Passwort bleibt alles wie bisher auf tmpfs; Einstellungen › Konto sagt in beiden Fällen dazu, was gilt.
- **Gebaut:**
  - Einstellungs-Dienst (`speicher.py`): fscrypt mit festen Befehlen, das Passwort nur über stdin. Das erste Passwort legt den Speicher an, das richtige öffnet ihn beim ersten Entsperren nach dem Start. Ein neues Passwort ändert nur den Schutz, die Daten bleiben. „Passwort entfernen“ (nur dev) legt ihn beiseite und vernichtet die Schlüssel-Metadaten.
  - Daemon (`webprofil.py`): ein Ordner je Website (SHA-256 des Hosts) für die erste Kachel dieser Website, nur solange der Speicher offen ist. Beginnt die Sitzung gesperrt, wartet der letzte Zustand bis zum Entsperren, damit seine Kacheln angemeldet starten.
  - `install.sh`: Paket `fscrypt` (`docs/packages.md`), Merkmal `encrypt` auf `/` (geht im laufenden Betrieb), `fscrypt setup`, Ordner `speicher` als eigener Mount mit `noexec,nosuid,nodev`. Der Selbsttest prüft beides.
- **Selbst entschieden:**
  - Ort `/var/lib/onehumanity-os/speicher/profil` statt `~/.local/state/onehumanity-os/profile/` (so stand es in den Schritten). Grund: Der Dienst ist root und soll in keinem Pfad arbeiten, der `one` gehört (kein Link-Trick), und `ProtectHome` bleibt für ihn an.
  - Verfahren fscrypt; die Begründung steht in `docs/security.md` Punkt 33.
  - Ein verschlüsselter Ordner für alle Websites, darin je Website ein Ordner: ein Schutz, ein Passwortwechsel.
  - Die Bildschirmsperre schließt den Speicher nicht, weil die Kacheln weiterlaufen; er ist offen bis zum Herunterfahren.
  - Profil dev ohne Passwort: kein Speicher, Anmeldungen bleiben wie bisher nicht erhalten. Daten von vor H3 gibt es nicht, bis H3 lag nichts davon auf der Platte.
  - Passt der Speicher nicht zum Passwort (etwa nach einem Absturz mitten im Wechsel), geht Entsperren trotzdem, und das nächste neue Passwort ersetzt ihn (Anmeldungen weg). Sonst ließe sich das Passwort nie mehr ändern.
- **Beim VM-Lauf gefunden und behoben:**
  - Passwort ändern: Der OOM-Killer beendete fscrypt (zweimal Argon2id, gemessen 262 MiB; die Unit hatte 256M), und systemd stoppte darauf den ganzen Dienst. Jetzt `MemoryMax=512M` und `OOMPolicy=continue`; ein so beendetes fscrypt meldet das Signal statt „ohne Meldung“.
  - `fscrypt status` kann „Partially (incompletely locked)“ melden, das galt als unverständliche Antwort. Jetzt gilt es als zu, und das Passwort öffnet den Speicher wieder ganz.
  - Der nachgestellte Neustart im Test schloss den Speicher nicht immer ganz (Befund für H6, `docs/security.md` Punkt 33 j). Der Test leert dann den Kernel-Cache wie ein Neustart; der echte Neustart (`test_h3_neustart.sh`) braucht das nicht.
  - Gesamtlauf aller VM-Tests (12:25–12:59): alles grün außer `test_h3` (3 FEHLT). Ursache: Eine Kachel gibt den Ordner ihrer Website erst frei, wenn ihr cog samt Kindern beendet ist (50–80 ms nach dem Schließen). Öffnete der Test die Testseite in diesem Fenster wieder, begann sie nicht angemeldet. Dasselbe beim Laden eines Arbeitsraums und beim Ersetzen aus der Suche, wenn die neue Kachel dieselbe Website hat (die alte ging erst nach dem Start der neuen). Jetzt wartet die neue Kachel auf den Ordner, höchstens 2 s (gemessen 12–33 ms), und beim Ersetzen aus der Suche geht die alte zuerst. Das gilt auch für den Browser-Cache. Gewartet wird unter dem Lock des Kerns: Hängt die alte Kachel, steht die Oberfläche bis zu 2 s (`docs/security.md` Punkt 33 e).
- **Geprüft (8.12., Test-VM, cog `+onehumanity12`):**
  - `make test` mit 1921 Tests grün (Python 3.9 und 3.12).
  - `test_h3` nach dem Fix in sieben Läufen hintereinander grün, zuletzt 75 von 75: Testseite mit HttpOnly-Cookie und localStorage, Kachel zu und wieder auf, zweite Kachel frisch, dieselbe Website aus der Suche und ein Arbeitsraum mit ihr (beide angemeldet), wie ein Neustart (ohne Entsperren keine Datei lesbar, auch nicht für root; danach weiter angemeldet), Passwort ändern (danach öffnet nur das neue), teilweise zu, Einstellungen, Entfernen, kein Passwort im Journal.
  - `test_h3_neustart.sh` mit echtem Neustart der VM, 21 von 21: danach zu und unlesbar, Sitzung gesperrt, nach dem Entsperren weiter angemeldet, mit den Website-Daten.
  - Gesamtlauf aller VM-Tests aus `make vm-test` (12:25–12:59): alle grün außer `test_h3` (behoben, siehe oben). Nach dem Fix zusätzlich `test_cache` 33, `test_suche` 33, `test_m6` 37 und `test_e5` 29 von 29 grün.
  - `make vm-test-user` (frische VM im Profil user): in beiden Starts 21 von 22 Punkten des Selbsttests, die von H3 grün (fscrypt eingerichtet, Ordner `speicher` mit noexec,nosuid,nodev), kein SSH, keine Login-Aufforderung. Es fehlt nur „Werbeblocker aktiv“ (0 Domains), unabhängig von H3: Die Liste `urlhaus-filter-ag-online.txt` von malware-filter.gitlab.io hat seit 8.12. gegen 0:15 UTC mehr als 16 MiB (jetzt 19,1 MB), die Grenze je Liste in `adblock.py`. Scheitert eine Liste, lädt `aktualisieren` gar keine. Eine frische Installation hat so keinen Werbeblocker, bestehende behalten ihre alte Liste (Journal der Test-VM: zuletzt aktualisiert 8.12. 0:11 UTC). Betrifft auch main.
  - Bilder: `artifacts/h3-1-konto.png` (Einstellungen › Konto), `artifacts/h3-2-nach-neustart.png` (Testseite nach Neustart und Entsperren).
- **Offen:**
  - Ordner je Start-Host (`docs/security.md` Punkt 33 d): Nach einer Weiterleitung auf einen anderen Host (etwa gmail.com → mail.google.com) ist eine Kachel nach dem Neustart beim ersten Mal nicht angemeldet. Vorschlag: den Ordner je Kachel im letzten Zustand merken, nie aus einem Arbeitsraum. Mit echten Websites ungetestet.
  - Die Mindestlänge des Passworts (4 Zeichen) ist für einen Speicher, den man mit der Platte offline raten kann, knapp. Vorschlag: im Profil user mindestens 8 Zeichen. Das entscheidest du.
  - App-Daten (`docs/security.md` Punkt 23) bleiben unverschlüsselt; das gehört zum späteren Datendienst.
  - H6 (Abmelden) muss den Speicher schließen und dabei „teilweise zu“ beachten. – erledigt in H6, siehe unten.
  - Auf echter Hardware nicht geprüft (Pi 5: AES-Befehle, Dauer von Argon2id beim Entsperren).

**Stand 8.12. abends: H6 gebaut und in der Test-VM geprüft** (auf main seit 8.12. per Fast-Forward, `make test` 1992 grün; in deiner Anzeige-VM noch nicht).
- **Was jetzt geht:** In Einstellungen › Konto gibt es die Gruppe „Anmeldungen bei Websites“ mit zwei Knöpfen, beide mit zweitem Klick zur Bestätigung:
  - **Abmelden** (nur mit Passwort): Der Bildschirm sperrt, alle Kacheln schließen, dann schließt der Einstellungs-Dienst den verschlüsselten Speicher. Danach liest auch root die Anmeldungen nicht mehr. Das nächste richtige Passwort öffnet ihn wieder, und die Kacheln kommen angemeldet zurück, wie nach einem Neustart.
  - **Alle Anmeldungen entfernen:** löscht Cookies und Website-Daten aller Websites und lädt die offenen Web-Kacheln abgemeldet neu. Darüber steht, für wie viele Websites etwas gespeichert ist.
  - Befehle aus dem Auftrag: `konto.abmelden`, `konto.sitzungen_entfernen`; `system.sperren` gab es schon (H2). Die Suche findet Konto auch mit „abmelden“, „logout“, „cookies“.
- **Gebaut:**
  - Einstellungs-Dienst (`speicher.py`, Befehl `konto.abmelden`): `fscrypt lock`. Bleibt der Speicher dabei nur teilweise zu, obwohl nichts mehr offen ist (Befund aus H3), verwirft er Verzeichnis-Einträge und Inodes des Kernels (`drop_caches` 2) und schließt noch einmal. Hat ein Prozess wirklich noch eine Datei offen, meldet er „teilweise“, und Einstellungen › Konto zeigt es.
  - Daemon (`konto.py`): Ablauf des Abmeldens; letzter Zustand vorher gesichert (`zuletzt.vor_abmelden`); alle Kacheln zu (`core.abmelden`); höchstens 12 s warten, bis ihre Prozesse samt Kindern beendet sind und kein Ordner im Speicher mehr belegt ist; dann der Dienst. Entsperren wartet, solange abgemeldet wird.
  - Anmeldungen entfernen (`webprofil.alle_verwerfen`, `core.web_neu_starten`): Ordner sofort umbenannt (`web/.weg-…`) und im Hintergrund gelöscht; ein Ordner, den eine Kachel hält, erst nach ihrem Ende. Die Web-Kacheln starten mit ihrer aktuellen Adresse am selben Platz neu und bekommen einen leeren Ordner.
- **Selbst entschieden:**
  - Abmelden schließt alle Kacheln, auch App- und System-Kacheln, und lässt Leisten und Suche stehen. „Abmelden“ heißt hier: niemand ohne Passwort kommt an Anmeldungen und offene Seiten.
  - Abmelden nur mit Passwort (409 `no_password`): Ohne Passwort gibt es keinen Speicher und nichts, was es schützen könnte; der Knopf ist dann ausgeblendet.
  - Nach dem Entsperren kommen die Kacheln zurück (letzter Zustand), auch im sicheren Start, weil diese Sitzung den Stand selbst gesichert hat.
  - Kann der Dienst den Speicher nicht schließen, ist trotzdem abgemeldet (gesperrt, Kacheln zu). Das Ergebnis sagt `"speicher": "offen"`, Einstellungen › Konto nennt den Grund.
  - Abweichung vom Auftrag: `konto.sitzungen_entfernen` hat keinen Parameter `auch_passwoerter`. cog hat keinen Passwort-Manager, gespeicherte Passwörter gibt es also nicht (Variante B).
  - „Alle Anmeldungen entfernen“ lässt Browser-Cache und App-Daten stehen; für den Cache gibt es „Zwischenspeicher leeren“.
  - Kein eigenes Tastenkürzel und kein direkter Suchbefehl fürs Abmelden: Es schließt alles, ein Fehlgriff wäre teuer. Die Suche führt zu Einstellungen › Konto.
- **Geprüft (8.12., Test-VM, cog `+onehumanity12`):**
  - `make test`: 1992 Tests grün mit Python 3.9 und 3.12 (71 mehr als auf main), darunter die neue Datei `test_abmelden.py` mit 25 Tests.
  - Neuer VM-Test `test_h6` in der Test-VM, fünf Einzelläufe: Im ersten hielt die neu gestartete Testseite noch den Ordner ihrer Website, die neue Anmeldung landete deshalb auf tmpfs (Fehler im Test, behoben). Danach dreimal 51 von 51, dann mit echtem Klick auf den Knopf 60 von 60.
  - Abmelden dauert 0,0–0,1 s. Laut Journal ist der Speicher 47–57 ms nach dem Schließen der Kacheln zu, und zwar ganz.
  - Teilweise zu (der Test hält absichtlich eine Datei im Speicher offen): Ergebnis „teilweise“ nach gut 1 s (zweiter Versuch nach `drop_caches`). Einstellungen › Konto zeigt den Hinweis, nach dem Entsperren ist er weg.
  - Gesamtlauf am 8.12. (16:32–17:05, Test-VM frisch gestartet): alle 67 VM-Tests grün, 1906 Prüfungen, darunter h2, h3, h6, der echte Neustart (`h3_neustart`) und m7. Nicht dabei wie immer m1 (Grundsystem mit Neustart) und die Tests, die echte Hosts erreichen (u2, a4, werbeblocker, sprung).
  - Bilder: `artifacts/h6-1-konto.png` (Einstellungen › Konto mit der neuen Gruppe), `artifacts/h6-2-wirklich.png` (nach dem ersten Klick fragt der Knopf nach).
  - Profil user nicht eigens gebaut: H6 unterscheidet nicht nach Profil (gleiche Unit des Dienstes, kein Testschalter). Dort ist das Passwort Pflicht, der Knopf „Abmelden“ also immer da.
  - Nicht geprüft: echte Hardware.

**Geprüft (nicht geraten), 5.12.**
- **Webview heute:** cog 0.18.5 mit WPE WebKit 2.48.3 (Debian 13). Chromium 156.0.8078.129 steht in trixie bereit: 57 neue Pakete ohne Empfehlungen, 480 MB Plattenplatz.
- **Was cog für diesen Auftrag fehlt:**
  - WPE hat keinen Passwort-Manager.
  - WebAuthn ist nicht eingebaut: In `libWPEWebKit-2.0.so` kommen weder `PublicKeyCredential` noch `WebAuthn` vor. Eine Testseite in der VM (sicherer Kontext) meldet in cog `PublicKeyCredential` und `navigator.credentials` als `undefined`, in Chromium `PublicKeyCredential` als `function`. Passkeys gehen mit cog also nicht.
  - Dauerhafte Anmeldung ginge teilweise: `cog --cookie-jar=FORMAT:PATH` speichert Cookies auf der Platte. localStorage und IndexedDB liegen in `XDG_DATA_HOME`. Ein Profil darf aber nur ein Prozess zugleich nutzen, und heute hat jede Kachel ihren eigenen.
- **Sperrbildschirm (H2) gibt es schon weitgehend** (`sperre.py`, S5):
  - Geräte-Passwort mit PBKDF2-SHA256 (200 000 Runden) in `sperre.json` (0600).
  - Wartezeit ab dem 6. Fehlversuch: 30 s, wachsend bis höchstens 5 min.
  - Sperren über `sperre.sperren`, Super+L, automatisch nach 1–30 min und beim Start, wenn ein Passwort gesetzt ist.
  - Passwort ändern in den Einstellungen. Die Sperr-Seite sieht den Hash nie.
  - Abweichungen vom Auftrag:
    - Der Daemon (Benutzer `one`) prüft selbst, kein privilegierter Helfer, kein PAM.
    - Das Passwort ist in der Einrichtung freiwillig, auch im Profil user.
    - Es ist eine Sperre der Oberfläche, kein `ext-session-lock` des Compositors.
- **Verschlüsselung (H3):**
  - Kernel 6.12 mit `CONFIG_FS_ENCRYPTION=y` (fscrypt). `dm_crypt` ist ein Modul, FUSE ist eingebaut.
  - Dem Wurzel-Dateisystem (ext4) fehlt noch das Merkmal `encrypt`; nötig wäre `tune2fs -O encrypt`, einmal beim Einrichten des Images.
  - Pakete in trixie: `fscrypt` 0.3.5, `gocryptfs` 2.5.1, `cryptsetup-bin` 2.7.5. Keins ist installiert.
- **RAM-Messung** (5.12., VM mit 4 vCPU und 4 GiB):
  - Aufbau: eigener Sway headless mit pixman wie die echte Sitzung, beide Engines ohne GPU, 1920×1080.
  - Gemessen: PSS aller Prozesse der Engine, 25 s nach dem letzten Fenster; je Zeile die Zahl der Fenster im Sway-Baum mitgezählt.
  - Seiten: drei eigene Testseiten (Text, Tabelle, Canvas-Animation) und sechs echte Websites (Wikipedia, debian.org, GitHub, tagesschau.de, OpenStreetMap, MDN).
  - Ohne Session-Bus wie die echte Sitzung. Ein erster Lauf mit dem Bus der SSH-Sitzung war für cog ungültig: Jeder weitere cog gab dort an den ersten ab, es lief nur einer.
  - Skript und Rohdaten: `artifacts/h1-ram.txt`. Chromium ist danach wieder entfernt (Paketliste wie vorher).

| Fenster | cog, je Kachel ein Prozess (heute) | Chromium, ein Profil (Variante A) | Chromium, je Kachel ein Profil |
|---|---|---|---|
| 1 Testseite | 331 MiB (5 Prozesse) | 408 MiB (9) | 406 MiB (9) |
| 3 Testseiten | 821 MiB (15) | 604 MiB (11) | 822 MiB (27) |
| 6 Testseiten | 1520 MiB (30) | 963 MiB (14) | 1529 MiB (54) |
| 6 echte Websites | 1552 MiB (33) | 833 MiB (15) | 1390 MiB (55) |

- **Eine Kachel:** Chromium braucht etwa ein Viertel mehr (408 statt 331 MiB).
- **Mehrere Kacheln:** Mit einem gemeinsamen Profil kostet jedes weitere Fenster etwa 85–110 MiB, bei cog etwa 240 MiB (je Kachel ein eigener WebKit mit eigenem Netzwerk-Prozess). Bei sechs echten Websites: 833 statt 1552 MiB, rund 720 MiB (46 %) weniger.
- **Es spart das gemeinsame Profil, nicht die Engine:** Chromium mit je einem Profil pro Kachel liegt etwa gleichauf mit cog.
- Die Absolutwerte liegen über denen aus F7 (dort 130–140 MiB je weiterer Kachel mit einfachen Testseiten). Aufbau und Seiten sind andere; zu vergleichen sind hier die Spalten untereinander.
- **Schätzung fürs echte System (nicht gemessen):** Die System-Seiten bleiben auf cog, Chromium kommt mit seinem Grundbedarf dazu (erstes Fenster etwa 400 MiB). Mit echten Websites spart Variante A dann ab etwa drei Web-Kacheln RAM, bei sechs etwa 0,5 GB; mit einer oder zwei Web-Kacheln kostet sie mehr. Nachgemessen wird in H4.
- **Fenster ↔ Kachel bei Chromium:** Alle Fenster eines Profils gehören zu einem Prozess (in der Messung drei Fenster, eine PID). Die Wayland-`app_id` bildet Chromium aus der Adresse (`chrome-127.0.0.1__text.html-Default`). Zwei Kacheln mit derselben Adresse sind für Sway also nicht zu unterscheiden. Der Daemon bräuchte dafür das DevTools-Protokoll (ungeprüft).

**Was ein Wechsel auf Chromium bedeutet (Variante A)**
- **Zwei Engines:** System-Kacheln und App-Store-Apps sollen laut Auftrag getrennt bleiben. Am einfachsten bleiben sie auf cog: `oneapp://` über `--dir-handler` und Inhaltsfilter über `--content-filter` gibt es in Chromium so nicht. Nur Web-Kacheln laufen dann in Chromium. Das kostet Platte und Pakete zusätzlich zu cog.
- **Ein Browser-Prozess für alle Web-Kacheln:**
  - Die Zuordnung Fenster → Kachel geht nicht mehr über die PID.
  - Die heutige Adress-Quelle fällt weg: cog meldet Ladeschritte auf stderr, Chromium nicht. Nötig wäre das DevTools-Protokoll über `--remote-debugging-pipe` (eine Pipe zum Daemon, kein Netz-Port). Dann kann der Daemon technisch alles im Browser sehen. Er bleibt trotzdem ohne Passwort-API, wie der Auftrag es verlangt.
- **Stromsparen (3f):** Einfrieren je Kachel mit `cgroup.freeze` geht mit einem gemeinsamen Browser nicht. Die Renderer-Prozesse lassen sich von außen keiner Kachel zuordnen. Es bliebe:
  - Chromium drosselt verdeckte Fenster selbst.
  - Einfrieren geht nur für alle Web-Kacheln zusammen, wenn keine sichtbar ist.
  - S2–S4 aus 3f müssten dafür umgeplant werden.
- **Popups:** Chromium öffnet echte neue Fenster, cog nicht. Die Popup-Regel aus Erweiterung 2 (Teilbereich 60/40, Reiter) müsste jetzt wirklich gebaut werden; heute schließt der Daemon zweite Fenster einer Kachel. Dafür werden möglich, was cog nicht kann (`docs/webview.md`):
  - Anmelde-Popups mit `window.opener`
  - Downloads nach „Eingang“
  - Datei-Uploads
- **Unverändert:** Netzsperre (der Netzwerk-Dienst von Chromium liegt in der web-cgroup) und Werbeblocker (DNS). Popups, Downloads und Passwort-Manager werden über feste Chromium-Richtlinien in `/etc/chromium/policies/managed/` eingestellt (root).
- **Tests:** Alle VM-Tests mit Web-Kacheln setzen heute cog-Verhalten voraus und müssen angepasst werden.
- **Aufwand:** H4 ist der größte Umbau seit der Webview-Wahl (M2): neue Kachel-Art, Zuordnung, Adress-Quelle, Popups, Richtlinien, Tests. Grob mehrere Tage Arbeit. Danach kommen H2, H3, H5 und H6 dazu, die viel kleiner sind.

**Variante B: bei cog bleiben**
- Dauerhafte Anmeldung je Website: Cookies (`--cookie-jar`) und Website-Daten je Website liegen im verschlüsselten Speicher. Das ist dasselbe Muster wie der Browser-Cache je Website heute.
- Jede Kachel bleibt ein eigener Prozess: Abschottung, Einfrieren je Kachel und Zuordnung bleiben, wie sie sind.
- Wie beim Browser-Cache: Ist dieselbe Website in zwei Kacheln offen, nutzt nur die erste das gespeicherte Profil; die zweite beginnt frisch (nicht angemeldet).
- Es gibt keinen Passwort-Manager und keine Passkeys (Abschnitt 5 des Auftrags fällt weg). Man meldet sich je Website einmal an und bleibt angemeldet, solange die Website das Cookie gelten lässt.
- RAM unverändert. Neu ist nur das Verschlüsselungs-Werkzeug. Aufwand: etwa H2, H3 und H6 ohne H4/H5.

**Entscheidungen, die ich treffe, wenn du nichts anderes sagst**
- **Verschlüsselung: fscrypt** (ext4-eigen, im Kernel).
  - Keine feste Größe wie bei einem LUKS-Container.
  - Kein FUSE: gocryptfs läuft als eigener Prozess im Userspace, und jeder Zugriff geht durch ihn (mehr CPU auf dem Pi).
  - Passwort ändern packt nur den Schlüssel neu ein, ohne die Daten neu zu verschlüsseln.
  - Bei Stromausfall gilt das Journal von ext4.
  - Kaum RAM. AES nutzt die Krypto-Befehle des Pi 5 (Cortex-A76); für Geräte ohne sie kennt fscrypt Adiantum (die Kernel-Option prüfe ich in H3).
  - Werkzeug: das Debian-Paket `fscrypt`. Kein eigener Krypto-Code, und `libpam-fscrypt` braucht es nicht.
  - Entsperrt wird einmal beim Start mit dem Geräte-Passwort. Die Bildschirmsperre lässt den Speicher offen (die Kacheln laufen weiter), erst „Abmelden“ schließt ihn.
- **H2-Lücken:**
  - Im Profil user wird das Passwort in der Einrichtung Pflicht.
  - Die Prüfung wandert in einen kleinen Root-Helfer (fester Befehl, Unix-Socket nur für `one`), damit der Hash nicht mehr im Daemon liegt.
  - Ob `ext-session-lock` nötig ist, prüfe ich in H2.

**Schritte** (wie im Auftrag; jeder mit Unit- und VM-Tests, eigenem Commit und Meldung)
- H1 ✅ (dieser Abschnitt) – entschieden am 5.12.: Variante B.
- H2: Lücken des Sperrbildschirms (siehe oben) – gebaut am 6.12., am 7.12. auf dem Stand von main in der Test-VM geprüft, seit 7.12. abends auf main (in deiner Anzeige-VM noch nicht).
- H3: verschlüsselter Speicher (fscrypt) unter `/var/lib/onehumanity-os/speicher/profil` mit `noexec,nosuid,nodev` (statt `~/.local/state/…`, Grund oben) – gebaut am 8.12., in der Test-VM geprüft, auch mit echtem Neustart (auf main seit 8.12.).
- H4: nur Variante A – gemeinsames Web-Profil in Chromium. RAM vorher und nachher, alle alten Tests grün.
- H5: nur Variante A – Passwort-Manager mit Füllen nur auf Klick (Richtlinie prüfen), Übersicht „Gespeicherte Zugänge“, Passkeys.
- H6: Abmelden und Zurücksetzen, Doku – gebaut am 8.12., in der Test-VM geprüft (auf main seit 8.12.).

**Offene Fragen an dich** (beantwortet am 5.12.: 1 = B; 2 und 3 nach meinen Vorschlägen)
1. **Variante A (Chromium für Web-Kacheln) oder B (bei cog bleiben)?** Meine Empfehlung: **B jetzt, A später als eigene Entscheidung.** H2, H3 und H6 braucht A genauso, es geht also nichts verloren. A bringt Passwort-Manager und Passkeys und spart ab etwa drei Web-Kacheln RAM. Es ist aber der größte Umbau seit M2 und nimmt dem Stromsparen das Einfrieren je Kachel (3f, S2–S4). Wenn du A willst, entscheide bitte vor Stromsparen S2: Dort baue ich die cgroups je Kachel.
2. **Reihenfolge:** Vorschlag: Stromsparen → Updater → Account-Manager → Sandbox-Runner → Erweiterung 3, sobald die Farben da sind. Account-Manager vor dem Sandbox-Runner, weil er das Kachel-Modell ändert.
3. **Passwort im Profil user Pflicht:** Heute ist es in der Einrichtung freiwillig. Der Auftrag macht es zur Pflicht. Einverstanden? Mein Vorschlag: ja, im Profil dev bleibt es freiwillig.

## 3i. Sandbox-Runner für Desktop-Programme (Flatpak) (Auftrag: `docs/auftrag/sandbox-runner.md`)

Stand 9.12. spät: S5 gebaut (unten „S5 gebaut“) und auf main per Fast-Forward („Ja, nur auf main“, `make test` 2321 grün, 3 übersprungen); in deiner Anzeige-VM noch nicht, wie S2 bis S4. Damit ist 3i fertig; S6 entfällt, es folgt 3j. Stand 9.12. abends: S2 bis S4 gebaut (unten „S2 gebaut“, „S3 gebaut“, „S4 gebaut“) und auf main per Fast-Forward („Nur auf main“, `make test` 2292 grün, 3 übersprungen); in deiner Anzeige-VM noch nicht. Stand 8.12. abends: S1 gebaut und in der VM geprüft (unten „S1 gebaut“; auf main seit 8.12. per Fast-Forward, `make test` 2063 grün; in deiner Anzeige-VM noch nicht). Stand 5.12. abends: Plan, gebaut war nichts. Die Voraussetzung laut Auftrag (Updater, 3g) fehlte noch, umgesetzt wurde also danach (Reihenfolge: 3h Frage 2). Du hast mich die offenen Punkte selbst entscheiden lassen. Meine Entscheidungen stehen unten und gelten, wenn du nichts anderes sagst. Die Prüfungen habe ich in der VM gemacht; Flatpak und die Portals sind danach wieder entfernt.

**Geprüft (nicht geraten), 5.12.**
- **Pakete in trixie:**
  - `flatpak` 1.16.6: 26 neue Pakete ohne Empfehlungen (u. a. GnuPG, FUSE 3, OSTree, AppStream, Avahi-Bibliotheken).
  - `xdg-desktop-portal` 1.20.3 und `xdg-desktop-portal-gtk` 1.15.3: zusammen mit `flatpak` 92 neue Pakete (vor allem GTK 3). In der VM installiert habe ich alle drei plus `xdg-desktop-portal-wlr` 0.7.1: 105 Pakete, 150 MB.
  - Beim Entfernen bleiben Systemnutzer und -gruppe `_flatpak` übrig (in der VM gesehen, danach von Hand entfernt). Der Helfer muss sie beim Ausschalten mit entfernen.
  - `bubblewrap` 0.12.0 und `xdg-dbus-proxy` 0.1.6 sind schon installiert (kommen mit der WebKit-Sandbox).
  - Xwayland ist nicht installiert, X11-Programme laufen also ohnehin nicht.
- **Dateidialog unter Sway:** Den Dateidialog (`org.freedesktop.impl.portal.FileChooser`) liefert nur `xdg-desktop-portal-gtk`. `xdg-desktop-portal-wlr` bietet nur Screenshot und ScreenCast und wird nicht gebraucht. Sway bringt `sway-portals.conf` mit (`default=wlr;gtk;`); für den Dateidialog greift damit GTK.
- **Sitzung:** Die Oberfläche läuft als Systemdienst (`User=one`, ohne PAM-Sitzung). Es gibt also kein `systemd --user` und keinen Session-Bus für `one`. Portals brauchen einen Session-Bus. Den müsste der Daemon für die Sitzung starten (`dbus-daemon --session`, Paket schon da), und zwar nur, solange die Option an ist.
- **Netz:**
  - Der Einstellungs-Dienst hat bewusst kein IP-Netz (`RestrictAddressFamilies=AF_UNIX AF_NETLINK`). Downloads von Flathub brauchen daher einen eigenen kleinen Root-Helfer, mit Netz nur zu den Flathub-Hosts (nft-Set wie bei A4).
  - Der Daemon erreicht heute nur GitHub (A4). Für die Suche kommt `flathub.org` dazu.
- **Flathub-API (abgefragt 5.12.):**
  - `POST https://flathub.org/api/v2/search` mit `{"query", "filters", "hits_per_page", "page"}` liefert eine Meilisearch-Antwort. Je Treffer u. a. `app_id`, `name`, `summary`, `arches` (`aarch64`, `x86_64`), `runtime`, `verification_verified`.
  - `GET /api/v2/summary/{app_id}` liefert `download_size`, `installed_size`, `arches` und `metadata.permissions` (`sockets`, `devices`, `filesystems`, `shared`, `session-bus`). Das sind genau die Angaben für „angeforderte Rechte“ und „Wayland ja/nein“.
  - Limits sind nicht dokumentiert, und die Antworten tragen keine Rate-Limit-Header. Der Daemon bekommt deshalb eine eigene Grenze wie bei GitHub und einen Zwischenspeicher.
  - Beispiel Inkscape:
    - aarch64 ✓, 99 MB Download, 310 MB installiert, dazu die GNOME-Laufzeit
    - fordert `wayland` und `x11`, das ganze Host-Dateisystem und Netz
- **Mounts:**
  - noexec sind nur `~/.cache`, `~/Dateien` und `~/.local/state/onehumanity-os`. `/` (ext4) und `/tmp` (tmpfs) erlauben Ausführen.
  - Flatpak systemweit liegt in `/var/lib/flatpak`, App-Daten liegen in `~/.var/app/<id>`. Beides ist nicht noexec.
  - Vor dem Ausführen schützt bei Flatpak also die Sandbox (bubblewrap mit eigener Sicht auf die Dateisysteme), nicht `noexec`.
  - Dateien aus dem Dialog reicht das Dokument-Portal über FUSE durch (`fuse3` kommt mit `flatpak`).
- **Override-Syntax (flatpak 1.16.6, in der VM ausprobiert):**
  - `flatpak override --system …` nimmt alle globalen Verbote an und schreibt sie nach `/var/lib/flatpak/overrides/global`:
    - `shared=!network;!ipc;`
    - `sockets=!x11;!pulseaudio;!session-bus;!system-bus;!fallback-x11;!ssh-auth;!pcsc;!cups;!gpg-agent;`
    - `devices=dri;!all;`
    - `filesystems=!home;!host-etc;!host-os;!host;`
  - `--no-talk-name=org.freedesktop.*` nimmt flatpak an, `*` nicht („Invalid dbus name *“). Einen Riegel für alle D-Bus-Namen gibt es also nicht.
- **Platz:** Die VM-Platte hat 7,7 GB, davon etwa 5,3 GB frei. Eine Laufzeit (Freedesktop oder GNOME) kostet nach meiner Schätzung 0,3–1 GB (nicht geprüft).

**Entscheidungen** (gelten, wenn du nichts anderes sagst)
- **Pakete erst beim Einschalten:** Das Image bleibt schlank. Beim Einschalten installiert der Helfer eine feste Paketliste mit apt (`flatpak`, `xdg-desktop-portal`, `xdg-desktop-portal-gtk`; nicht `-wlr`). Beim Ausschalten entfernt er sie wieder, samt Nutzer `_flatpak`, nachdem er nachgefragt hat, ob auch die Programme weg sollen. Die Begründung kommt in `docs/packages.md`.
- **Helfer:** ein neuer Root-Dienst `onehumanity-os-programme.service`. Er kennt feste Befehle: installieren, entfernen, aktualisieren, Rechte setzen. Unix-Socket nur für `one`, Netz nur Flathub. Der Einstellungs-Dienst wird nicht erweitert, er bleibt ohne Netz. Solange die Option aus ist, startet der Dienst nicht (Unit maskiert), und der Daemon lehnt `programm.*` ab. **In S1 anders gelöst:** Socket-Aktivierung statt Maske, Netz zuerst nur `deb.debian.org` (siehe „S1 gebaut“).
- **Strenge Rechte:**
  - Global: kein Host-Dateisystem, kein Home, kein Netz, kein X11, keine Geräte außer `dri`, kein voller Session- oder System-Bus. Die genaue Liste steht oben unter „Override-Syntax“.
  - Je Programm: Beim Installieren entzieht der Helfer jede angeforderte `talk-name` einzeln, denn global geht das nicht ohne den Namen. Es bleiben nur die Portals.
- **Netz je Programm:** `programm.netz_erlauben(id, an)` setzt ein Override je Programm, das globale Verbot bleibt.
- **Ton:** Es gibt keinen Ton-Server, nur ALSA. Programme bleiben stumm, bis jemand PipeWire will (eigener Auftrag).
- **Fenster:** Die Wayland-`app_id` ist die Flatpak-ID. Dialoge (Fenster mit Elternfenster) liegen im Teilbereich der Kachel. Die 60/40-Regel aus Erweiterung 2 ist heute nicht gebaut, weil cog nie zweite Fenster öffnet. Hier wird sie wirklich gebaut (S3/S4), und ein Account-Manager mit Chromium bräuchte sie auch.
- **Grenzen je Programm:** eine eigene cgroup `programme/<id>` unter der Dienst-cgroup, wie bei den Kacheln (`Delegate=yes`, kein `systemd-run` nötig).
  - Werte: `memory.high` 1,5 GiB, `memory.max` 2 GiB, `cpu.max` 3 von 4 Kernen, `pids.max` 512.
  - Begründung für einen Pi 5 mit 8 GB: System mit 4 Kacheln etwa 1,2 GB. Zwei große Programme bleiben darunter, und ein Kern bleibt immer für Oberfläche und Eingabe frei.
- **Einfrieren:** wie die Web-Kacheln in Stromsparen S3, also `cgroup.freeze` nach 30 s unsichtbar, mit denselben Ausnahmen.
- **Updates:** über den Updater (3g) als App-Updates (`flatpak update --noninteractive` im Helfer, gebündelt, nach Bestätigung).
- **Dateidialog auf „Eingang“:** Der Helfer legt für `one` GTK-Lesezeichen auf `~/Dateien` und `~/Dateien/Eingang` an. Ob sich der Startordner des Portal-Dialogs festlegen lässt, prüfe ich in S3.

**Schritte** (wie im Auftrag; jeder mit Unit- und VM-Tests, eigenem Commit und Meldung)
- S1: Option in den Einstellungen (Standard aus, Erklärung, Bestätigung), Helfer, Befehle. Test: Option aus → Installation abgelehnt.
- S2: globale Rechte. Sandbox-Tests mit einem kleinen Flathub-Programm im Profil dev:
  - Es kann `~/Dateien` ohne Dialog nicht lesen.
  - Ohne Zustimmung hat es kein Netz.
  - Es gibt keinen X11-Socket.
- S3: Session-Bus, Portals, Dateidialog im Teilbereich.
- S4: Programmfenster als Kachel, Dialoge im Teilbereich, Favoriten, Arbeitsräume, Suche.
- S5: Grenzen und Einfrieren.
- S6: Bereich „Desktop-Programme“ in der Store-Kachel (nur bei Option an), Doku. **Entfällt** (freigegeben am 6.12.): An seine Stelle tritt der gemeinsame Store, 3j G1–G5; die Doku zu S1–S5 kommt mit S5.
- In der VM nicht realistisch testbar: GPU-Leistung (die VM hat keinen Render-Knoten, nur `card0`) und das Verhalten großer Programme auf dem Pi.

**S1 gebaut (8.12.)**
- **Was:**
  - Programm-Dienst `programme_dienst.py` (root) mit `onehumanity-os-programme.socket`/`.service`; Flathub fest im Code (`flathub.py`).
  - Im Daemon `programme.py`: Befehle `programme.status`, `programme.einschalten`, `programme.ausschalten` (Rolle `einstellungen`) und die fünf `programm.*` aus dem Auftrag.
  - Einstellungen › Desktop-Programme: Option mit Erklärung, Bestätigung mit zweitem Klick, Fortschritt während des Einrichtens.
  - Doku: `docs/api.md`, `docs/security.md` (Zeile Programm-Dienst, Hosts, Punkt 34), `docs/packages.md`, `CLAUDE.md`.
- **Selbst entschieden:**
  - **Socket-Aktivierung statt „Unit maskiert“:** Beim Gerätestart läuft nur der Socket (`root:one 0660`). Der Dienst startet bei der ersten Anfrage und endet 5 min nach der letzten. Ein maskierter Dienst bräuchte zum Einschalten einen zweiten root-Weg, der ihn entmaskiert; so gibt es nur einen. Solange die Option aus ist, lehnen Daemon und Dienst `programm.*` trotzdem ab.
  - **Netz:** dieselbe Kette wie apt (nur `deb.debian.org`). Flathub bekommt der Dienst erst mit S2, wenn er wirklich lädt; die Quelle richtet er ohne Netz aus der Datei im Code ein.
  - **Flathub-Datei als Python-Konstanten:** Das OS-Paket nimmt nur `.py`, `.json` und `.txt`. Ein Test prüft, dass `repo_datei()` Byte für Byte der Datei von Flathub (8.12.) gleicht.
  - **Stand im Daemon gemerkt:** Die Einstellungs-Seite fragt alle 10 s, solange der Bereich offen ist. Der Daemon merkt sich den Stand, solange kein Vorgang läuft, sonst bliebe der root-Dienst wach. Jeder Befehl vergisst ihn.
  - **`programm.*` registriert, wie im Auftrag:** aus → 409 `disabled`; an → 409 `not_available`, bis S2 (Installieren, Entfernen, Rechte, Netz) und S4 (Öffnen) sie bauen. Keine Kachel-Rolle darf sie; der Store bekommt sie mit 3j.
  - **Ausschalten in der Seite:** Sie schickt `auch_programme=ja` nur, wenn keine Programme installiert sind. Die Wahl „behalten oder löschen“ kommt mit S2, erst dann gibt es Programme.
  - **Ablauf schlank:** Erklärung in der Zeile und als Hilfe darunter, Bestätigung mit zweitem Klick wie überall, keine eigene Seite, keine Erfolgsmeldung. Die Schritte meldet der Dienst als feste Wörter, die Seite übersetzt sie.
  - **Leichte Härtung der Unit:** siehe Befund 1.
- **Befunde:**
  1. Mit `ProtectKernelModules` in der Unit schrieb `update-initramfs` (ausgelöst von `fuse3`) still eine initramfs ohne Module, apt meldete 0. Das Gerät wäre nicht mehr gestartet. Jetzt keine Kernel-Schutzschalter; die VM-initramfs ist repariert (1404 Module), der VM-Test zählt sie vor und nach.
  2. `apt autoremove` hält, was ein anderes Paket nur empfiehlt oder vorschlägt: 22 der 92 Pakete blieben stehen. Beim Aufräumen zählen jetzt nur harte Abhängigkeiten; danach ist die Paketliste genau wie vorher.
  3. `fuse3` macht `fusermount3` im postinst setuid root. Die Sitzung läuft mit `NoNewPrivileges`, dort wirkt setuid nicht. Das Dokument-Portal mountet über FUSE; ob der Dateidialog so geht, ist **in S3 zu klären** (ungeprüft).
  4. `flatpak` bringt `flatpak-system-helper` (root, System-Bus) mit Regeln für polkit, und `polkitd` ist im Image. `one` ist nicht in `sudo` und hat keine logind-Sitzung. Dass polkit `one` damit nichts erlaubt, prüft S2.
  5. Nebenbei: Im Apt-Cache der VM liegen 126 MB alte `.deb` aus der Einrichtung (nicht von 3i). Das wäre auf einem Gerät verschenkter Platz; Kandidat für den Image-Bau.
- **Geprüft:**
  - Unit-Tests: `make test` 2063 grün mit Python 3.9.6, ebenso mit 3.12 (71 neu für 3i; 3 übersprungen, die nur unter Linux gehen, darunter die Peer-Prüfung des Programm-Diensts, die der VM-Test abdeckt).
  - VM (`vm-fehler`): `tests/vm/test_programme1.py` grün, 42 Prüfungen, mit echten Klicks. Einschalten 51 s (92 Pakete, 134 MiB), Ausschalten 9 s, danach Paketliste genau wie vorher, initramfs 1404 Module vorher und nachher. Bilder `artifacts/programme1-1-wirklich.png` bis `-4-aus.png`.
  - Gesamtlauf (8.12., 18:35–19:10, `vm-fehler`, Stand 4bebfca): 67 von 68 VM-Tests grün, 1947 Prüfungen, darunter `programme1` und der echte Neustart; ohne m1 und die Netz-Tests (u2, a4, werbeblocker, sprung). `m7` im üblichen Bereich (Start bis zur Shell 6,6 s, frühere Läufe 5,8–7,9 s).
  - Rot war `test_hinweis` mit einer Prüfung, ein Wettlauf im Test (nicht aus 3i; in 19 Läufen davor nie): Sway zeigt das Fenster des Hinweises „Was ist neu?“ schon 0,2 s nach dem Start von cog, die Karte bleibt durchsichtig, bis das Skript der Seite läuft. Der Test klickte 0,25 s nach dem Fenster; der Klick kam nie als Befehl an, die Inbox blieb zu. Jetzt klickt er erst, wenn die Karte zu sehen ist (eigene Prüfung).
  - Endstand (183df10 und der Test-Fix) noch einmal in `vm-fehler`: `test_hinweis` 3 von 3 grün (Karte jeweils 0,1 s nach dem Fenster da), `test_programme1` wieder 42 von 42.
  - Von Hand: Ausschalten mit „Programme behalten“, wieder ein, dann mit Löschen (Marke für `/var/lib/flatpak` hält).
- **Nicht geprüft:** echte Hardware, ein Abbruch mitten in dpkg (nur Unit-Test), was flatpak bei abgelaufenem Flathub-Schlüssel tut (gültig bis 2027-06-14).

**S2 gebaut (9.12.)** (Branch `programme-s2` auf `ladefehler`)
- **Was:**
  - Programm-Dienst: `installieren`, `entfernen`, `rechte`, `netz` je Programm (Flatpak-ID), im Hintergrund mit Schritten wie beim Einschalten. Im Daemon `programm.installieren`, `programm.entfernen`, `programm.rechte`, `programm.netz_erlauben`; `programm.oeffnen` bleibt 409 bis S4.
  - Netz: Der Programm-Dienst erreicht jetzt auch `dl.flathub.org` (Port 443), nur er: eigene Regeln in seiner Kette, Sets `flathub4`/`flathub6`, gefüllt von der dnsmasq-Instanz der Hosts (wie `deb.debian.org`).
  - Einstellungen › Desktop-Programme: übersetzte Schritte für Installieren und Entfernen.
  - VM-Test `tests/vm/test_programme2.py` mit einem echten Programm von Flathub (mpv), `test_programme1.py` angepasst.
- **Selbst entschieden:**
  - **Auf `ladefehler` gestapelt:** Beides war da noch nicht auf main; so prüft der Gesamtlauf den Stand, der zusammen kommt.
  - **Prüfling mpv (`io.mpv.Mpv`):** fordert fast alles an, was gesperrt wird (ganzes Dateisystem lesend, `/tmp`, Bilder, Videos, Netz, X11, Ton, alle Geräte, Namen auf dem Session-Bus), läuft mit der kleinsten Laufzeit (Freedesktop) und hat ein Wayland-Fenster. Ein „kleines“ Programm gibt es nicht: Jedes braucht eine Laufzeit.
  - **Nur der Programm-Dienst lädt von Flathub.** Der Daemon bekommt `flathub.org` erst mit der Suche im Store (3j G2). Vor dem Laden sieht der Dienst die Metadaten an (`flatpak remote-info`, ohne zu laden).
  - **Nicht unterstützt** (Fehler, nichts geladen): Programme ohne Wayland-Fenster (nur X11 oder gar keins; Xwayland ist nicht da), mit „Extra Data“ (lädt Teile von anderen Servern, die Netzsperre lässt nur Flathub zu) und mit ungültigen Bus-Namen.
  - **Bus-Namen je Programm auf `none`:** Jeder Name, den ein Programm auf Session- oder System-Bus anfordert, kommt ins Override des Programms auf `none` (global geht das nicht, siehe „Override-Syntax“). Nur `org.freedesktop.portal.*` bleibt; die Portale erlaubt flatpak ohnehin immer.
  - **Installiert heißt immer gesperrt:** Vor jedem Installieren setzt der Dienst die globalen Sperren neu und liest sie nach. Gehen die Sperren des Programms nicht (oder liest er etwas anderes nach), kommt das Programm wieder weg, samt Override und unbenutzter Laufzeit.
  - **Daten beim Entfernen:** Der Daemon löscht `~/.var/app/<kennung>`, sobald der Dienst das Entfernen annimmt (der Dienst arbeitet nie in den Dateien von `one`). Scheitert danach das Deinstallieren, bleibt das Programm ohne seine Daten. Die Wahl „Programme behalten oder löschen“ beim Ausschalten kommt mit dem gemeinsamen Store (3j G4); bis dahin löscht die Seite nur, wenn keine Programme da sind.
  - **`programm.rechte` zeigt angefordert und wirksam:** wirksam so zusammengeführt wie `flatpak run` (Metadaten, globale Sperren, Override des Programms); der VM-Test vergleicht das mit `/.flatpak-info` des laufenden Programms.
  - **`~/.var` als vierter beschreibbarer Bereich** (gefunden im ersten VM-Lauf: `flatpak run` als `one` scheiterte mit `mkdirat(.var): Permission denied`, das Home gehört root): eigener Mount mit `noexec,nosuid,nodev` wie die anderen drei, `one:one 0700`, für den Daemon beschreibbar (er löscht dort, S4 startet flatpak aus ihm). Das weicht von „nur drei Bereiche“ aus Erweiterung 2 ab; der Auftrag 3i verlangt aber den „vorgesehenen Flatpak-Datenordner“, und flatpak legt ihn fest unter `~/.var/app/<id>` an. Ein Link in einen der drei Bereiche wäre möglich gewesen, hätte die Daten der Programme aber mit dem Zustand des Daemons oder dem Cache vermischt. Programme, die aus ihrem Datenordner etwas starten wollen (selten, z. B. Spiele-Launcher), gehen damit nicht.
  - **Übersetzungen nur deutsch und englisch** (`flatpak config --system languages de;en`, nachgelesen, beim Einschalten und vor jedem Installieren): Ohne Einstellung lud flatpak alle Sprachen, in der VM 819 MB nur für die Übersetzungen der Laufzeit; jetzt 91 MB.
  - **Netz je Programm** (`programm.netz_erlauben`): Override `--share=network`/`--unshare=network`, nachgelesen. Wohin ein Programm mit Netz dann darf, regelt S4: Es braucht eine eigene cgroup und Kette, sonst gälten die Regeln der cgroup, aus der es startet.
- **Für spätere Schritte notiert:**
  - S4 prüft vor jedem Öffnen die Sperren (global und je Programm) und startet mit festem `FLATPAK_USER_DIR` (leer, root): Overrides der Nutzer-Installation (`~/.local/share/flatpak/overrides`) gelten sonst zusätzlich. Heute kann `one` sie nicht anlegen (`~/.local` gehört root), Programme kommen ohnehin nicht hin (kein Home); so hängt es aber nicht am Home.
  - Updates (3j G4) müssen nach jedem Update die Bus-Namen neu sperren: Ein Update kann neue Namen anfordern.
  - Die Units (dnsmasq mit `dl.flathub.org`, `~/.var` beschreibbar für den Daemon) und der Mount `~/.var` kommen nur mit `install.sh`, nicht mit einem OS-Update. Ein Gerät, das S2 nur per OS-Update bekommt, kann nicht laden (der Dienst meldet „Flathub nicht erreichbar“), und Programme könnten dort ohne `~/.var` nicht laufen.
- **Befunde** (in der VM, `vm-fehler`, 9.12.):
  1. `flatpak run` als `one` scheiterte: `mkdirat(.var): Permission denied`. Das Home gehört root, flatpak legt die Daten fest unter `~/.var/app/<id>` an. Jetzt `~/.var` als vierter Bereich (siehe oben).
  2. Ohne Einstellung lud flatpak die Übersetzungen aller Sprachen: 819 MB allein für die Laufzeit, `/var/lib/flatpak` 2,3 GB. Mit `de;en` 91 MB und 1,55 GB.
  3. Unbekannte Programme meldet flatpak 1.16.6 mit „No such ref … in remote flathub“; der Dienst hätte das als „Flathub nicht erreichbar“ gemeldet. Behoben, Wortlaut im Unit-Test.
  4. **Fehler aus S1:** `flatpak list --columns=ref` schreibt Refs ohne Art (`io.mpv.Mpv/aarch64/stable`); der Dienst erwartete `app/…` und fand nie etwas. Folge: Beim Ausschalten mit „auch Programme“ lief `flatpak uninstall --all` nie; `/var/lib/flatpak` wurde trotzdem gelöscht, weggekommen ist also alles. Behoben, Unit-Test mit dem echten Format.
  5. Der Test sprach im ersten Lauf mit dem alten Daemon (kein Neustart nach dem Einspielen) und brach nach dem Installieren ab. Jetzt startet er ihn neu wie `test_programme1`.
  6. Mit dem Gerät `dri` gibt flatpak 1.16 auch `/dev/udmabuf` frei (Puffer für die GPU), in der Sandbox gesehen. Hinzunehmen, solange `dri` erlaubt ist.
  7. `flatpak update --system --appstream` als `one` endet mit 0, obwohl polkit ablehnt („DeployAppstream not allowed for user“). Der Test prüft darum den Grund, nicht den Rückgabewert.
  8. Kein Laden an der Netzsperre vorbei: Die Laufzeit 26.08 bringt `codecs-extra` (von Flathub gebaut) statt `openh264` (lädt bei Cisco nach); der Zähler der Sperre blieb beim Installieren auf 0.
- **Geprüft:**
  - Unit-Tests: `make test` 2148 grün mit Python 3.9.6 (35 neu für S2; 3 übersprungen, die nur unter Linux gehen).
  - VM (`vm-fehler`): `tests/vm/test_programme2.py` 50 von 50 mit mpv (`io.mpv.Mpv`, aarch64) von Flathub. Einschalten, Installieren 49 s (geladen laut Journal: Laufzeit 211 MB, GL-Treiber 138 und 20 MB, Codecs 16 MB, mpv 88 MB, dazu die Übersetzungen; mit allen Sprachen waren das 181 MB), keine Abweisung an der Netzsperre, Sprachen `de;en`. Angefordert: Netz, IPC, X11, Wayland, Ton, alle Geräte, `host:ro`, `/tmp`, Bilder, Videos, zwei Namen auf dem Session-Bus. Wirksam und in `/.flatpak-info` des laufenden Programms gleich: nur Wayland, nur `dri`, keine Ordner, kein Netz, beide Namen auf `none`.
  - In der Sandbox, jeweils mit Gegenprobe über die Befehlszeile: keine Probe-Datei aus `~/Dateien`, dem Home oder `/tmp` zu finden (mit `--filesystem=home` bzw. `/tmp` schon); nur `lo`, keine Verbindung nach außen (mit `programm.netz_erlauben an`: Karte der VM und Verbindung; danach wieder nur `lo`); kein `DISPLAY` und kein X11-Socket trotz `DISPLAY=:99` und Socket beim Start (mit `--socket=x11` beide da); kein `vda`, `kvm`, `input`, `snd` (mit `--device=all` schon).
  - polkit (Befund 4 aus S1): Als `one` allein scheitern systemweites Installieren, Entfernen, Quelle hinzufügen und Appstream aktualisieren mit „not allowed for user“, Overrides schreiben mit „Permission denied“; danach ist alles wie vorher.
  - Entfernen: Programm, Laufzeiten, Override des Programms und `~/.var/app/io.mpv.Mpv` weg, globale Sperren bleiben; Ausschalten danach räumt flatpak ganz weg.
  - `test_programme1` 43 von 43 (angepasst: Installieren gibt es jetzt), `test_e2` 67 von 67 (mit `~/.var`).
  - Gesamtlauf (9.12., 10:52–11:29, `vm-fehler`, Stand 6d78756, cog `+onehumanity15`): 71 von 71 VM-Tests grün, 2165 Prüfungen, darunter `programme2` (50), `programme1` (43), `e2` (67), `ladefehler`, `absturz`, der echte Neustart (`h3_neustart`) und `m7` (Start bis zur Shell 6,7 s); ohne m1 und die Netz-Tests (u2, a4, werbeblocker, sprung).
  - Bilder: keine neuen. Programme haben bis S4 kein Fenster, und die Einstellungs-Seite zeigt nichts Neues außer den übersetzten Schritten.
- **Nicht geprüft:** echte Hardware und GPU, ein Programm im Fenster (S4), Updates (3j G4), Programme mit „Extra Data“ oder ohne Wayland (nur Unit-Tests: abgelehnt, ohne zu laden), Abbruch mitten im Laden (Netz weg).

**S3 (9.12.): Session-Bus, Portale, Dateidialog im Teilbereich** (Branch `programme-s3` auf `programme-s2`)
- **Versuche vorher** (fünf Läufe in `vm-fehler`, Skripte und Bilder nur im Scratchpad, Ergebnisse hier):
  1. `fusermount3` (setuid root) scheitert unter `NoNewPrivileges` („Operation not permitted“), mit der Grenze nur `CAP_SYS_ADMIN` ebenso („Permission denied“: root ohne DAC-Fähigkeit kommt nicht in den Laufzeit-Ordner von one). Mit `CAP_SYS_ADMIN CAP_DAC_READ_SEARCH` hängt das Dokument-Portal ein. Ein späterer Mount kommt in einer schon laufenden Einheit mit den Schutzschaltern der Sitzung an (`shared,slave`).
  2. Ohne eigene Konfiguration bietet das Portal den Programmen 18 Schnittstellen, darunter OpenURI, Email, Kamera, Standort, Drucken. Mit `default=none` und nur `FileChooser=gtk` bleiben der Dateidialog und 7 eingebaute ohne Backend (GameMode, MemoryMonitor, NetworkMonitor, PowerProfileMonitor, ProxyResolver, Realtime, Trash).
  3. Der Dialog (GTK 3, `xdg-desktop-portal-gtk`) braucht mindestens 607 × 362 Punkte; Sway klemmt kleinere Größen darauf. (So nur englisch und nur beim ersten Zeigen: Deutsch braucht er mehr, und später schneidet Sway ab, siehe „S3 gebaut“, Befund 1.) Er erscheint 0,3 s nach der Anfrage, sein Prozess liegt in der cgroup der Bus-Einheit.
  4. Bestätigen per Klick geht; Enter per `wtype` löst ihn nie aus (auch nicht mit Nachlauf). Echte Tastatur nicht geprüft.
  5. Das Portal meldet Pfade unter **seinem** `XDG_RUNTIME_DIR` und sucht dort auch die Instanz des Programms (`.flatpak/<id>/bwrapinfo.json`). Die Sandbox sieht das Dokument-Portal immer unter `/run/user/<uid>/doc`. Erst mit `/run/user/1001` für Portale und Programm stimmte beides: Öffnen gab genau die gewählte Datei (lesen und schreiben), die andere blieb unsichtbar; Speichern legte eine neue Datei in `~/Dateien` an.
  6. `flatpak run` scheitert unter den Schutzschaltern der Sitzung an `ReadOnlyPaths=/tmp` („open(O_TMPFILE): Read-only file system“), nicht an `/var/tmp`. Für S4.
  7. Deutsch: Das Gerät hat nur `C.UTF-8`, dort wirkt `LANGUAGE=de` nicht (geprüft). Eine eigene Locale (`localedef` aus dem Paket `locales`, das im Image schon ist) in einem Ordner mit `LOCPATH` gibt „Abbrechen“, „Andere Orte“, „Persönlicher Ordner“; 2,9 MB.
  8. Schließt der Compositor den Dialog (`kill`), bekommt das Programm Antwort 2 (abgebrochen).
- **Entscheidungen** (selbst getroffen, du warst weg):
  - **Zwei Einheiten, gestartet vom Programm-Dienst** (`systemd-run`, feste Argumente, nur mit Option an und nur für die laufende Sitzung): `onehumanity-os-portale.service` (eigener `dbus-daemon`, der nur drei Dienste kennt: Portal, Portal-GTK, Rechte-Speicher) und `onehumanity-os-dokumente.service` (Dokument-Portal). Beide enden mit der Sitzung (`BindsTo`). Units kommen sonst nur über `install.sh`; diese beiden sind ganz im Code beschrieben und kommen deshalb auch mit einem OS-Update.
  - **Bus-Einheit enger als die Sitzung:** `/home` nur mit `~/Dateien`, kein Netz, eigene Geräte, keine Fähigkeiten, die Laufzeit-Ordner von Sitzung, Programm- und Einstellungs-Dienst unsichtbar, von `/var/lib/onehumanity-os` nur ihr eigener Ordner (lesend). Den Wayland-Socket bekommt sie einzeln. Der Dialog kann also nur Dateien aus `~/Dateien` an ein Programm geben.
  - **Dokument-Portal ohne `NoNewPrivileges`**, Grenze `CAP_SYS_ADMIN CAP_DAC_READ_SEARCH`, ohne eigenen Mount-Namespace (sonst sähe niemand den Mount); beim Stoppen hängt es aus.
  - **`XDG_RUNTIME_DIR=/run/user/<uid>`** für Portale und (ab S4) Programme; den Ordner legt systemd für die Bus-Einheit an. Den Socket des Busses legt sie unter `/run/onehumanity-os-portale/bus`.
  - **Nur der Dateidialog** (`portals.conf` mit `default=none`).
  - **Deutsch** über eine eigene Locale im Ordner der Portale (der Programm-Dienst erzeugt sie einmal); fehlen die Quellen, bleibt der Dialog englisch.
  - **Startordner `~/Dateien`**, keine „Zuletzt verwendet“, Lesezeichen „Eingang“ (statt beider Lesezeichen aus der ersten Planung: „Persönlicher Ordner“ ist schon `~/Dateien`).
  - **Wann:** Ist die Option an, startet der Daemon die Portale beim Start der Sitzung und nach dem Einschalten. Ohne Dialog belegen sie wenig (Bus, Rechte-Speicher, Dokument-Portal); der Dialog-Prozess startet erst bei der ersten Anfrage (zusammen 18–29 MB gemessen).
  - **Teilbereich:** Ein Dialog gehört zur Kachel, die beim Erscheinen gewählt ist. Teilung entlang der längeren Seite: der Dialog bekommt 40 %, **mindestens aber, was er braucht** (geplant 608 × 368, nach dem VM-Test 800 × 380: „S3 gebaut“, Befund 1); der Kachel bleibt mindestens ein Drittel. Passt das nicht, deckt der Dialog die Kachel (Reiter-Fallback, ohne eigene Reiterleiste: Der Dialog ist kurz offen, danach ist die Kachel wieder da). Ohne gewählte Kachel liegt er mittig. Geht die Kachel zu, schließt der Daemon ihren Dialog (das Programm bekommt „abgebrochen“). Erkannt wird ein Dialog an der cgroup seines Prozesses (die Bus-Einheit), nicht am Programmnamen.
- **Schritte:**
  1. `portale.py`: Konfiguration als Python-Konstanten, Argumente für `systemd-run`, Erkennung (cgroup), alles reine Funktionen mit Unit-Tests.
  2. Programm-Dienst: Befehl `portale` (an/aus), Sitzung aus der cgroup des Aufrufers, Locale, Warten auf Bus und Mount; Ausschalten stoppt die Portale zuerst.
  3. Daemon: Portale beim Start und nach dem Einschalten; Dialog-Fenster erkennen und im Teilbereich der Kachel zeigen (`layout.popup_teilung`).
  4. VM-Test `test_programme3`: Portale laufen, Dialog liegt im Teilbereich, Klick wählt die Datei, das Programm liest genau diese; Speichern; Kachel zu schließt den Dialog; Option aus stoppt die Portale.

**S3 gebaut (9.12.)** (Branch `programme-s3` auf `programme-s2`, d13b80d … ba2e880)
- **Was:**
  - `portale.py`: Konfiguration der Portale, Argumente für `systemd-run`, Erkennung der Dialoge an der cgroup, alles reine Funktionen.
  - Programm-Dienst: Befehl `portale` (an/aus). Er findet die Sitzung, erzeugt einmal die deutsche Locale, startet Bus-Einheit und Dokument-Portal und wartet auf Bus und Mount. Ausschalten stoppt die Portale zuerst.
  - Daemon (`programme.py`): Portale beim Start der Sitzung (nach der ersten Anfrage der Leiste; ob die Option an ist, liest er aus `zustand.json`, ohne den Dienst zu wecken) und nach einem Einschalten (Stand alle 3 s).
  - Kern: Dialog-Fenster (`core.Dialog`) im Teilbereich der gewählten Kachel (`layout.popup_teilung`), sonst als Reiter (`popup_reiter`), ohne Kachel mittig (`popup_mitte`). Er hat die Tastatur, ein Klick wählt seine Kachel, er geht mit ihr zu und versteckt sich mit ihrem Desktop und hinter der Sperre. Unter ihm zeichnet die Ebene kein Plus.
  - VM-Test `tests/vm/test_programme3.py` mit der Sonde `portal_sonde.py` (fragt in der Sandbox von mpv über D-Bus nach dem Dialog).
- **Selbst entschieden:**
  - **Sitzung** (Abweichung von Schritt 2): nicht aus der cgroup des Aufrufers (das ist immer der Daemon), sondern die eine laufende Einheit aus `portale.SITZUNGEN` (`systemctl is-active`). Laufen keine oder zwei: 409 `not_possible`. Nur eine, die schon läuft: `BindsTo=` startete eine stehende Sitzung sonst mit.
  - **Mindestmaß 800 × 380** statt 608 × 368 (Befund 1). Bei 1280 × 800: „Voll“ teilt (Kachel 444, Dialog 800), eine Hälfte (622 breit) wird Reiter. Bei Full HD: „Voll“ nebeneinander, Hälften untereinander (Dialog 960 × 411), Viertel als Reiter.
  - **Größeres Maß lernen, als Netz:** Übernimmt Sway eine größere Größe des Dialogs (das tut es, wenn der Dialog seine Geometrie ändert), merkt sich der Kern sie in der Nachkontrolle als sein Mindestmaß und legt ihn neu an. Schneidet Sway dagegen ab, sieht der Kern das nicht (Sways Baum zeigt es nicht, Befund 1). Darum trägt das feste Maß mit Reserve die Last; das Lernen ist nur in Unit-Tests geprüft.
  - **Reiter mit Abstand zum Rand** wie die Kacheln (12 px), wenn der Platz dafür reicht.
  - **Fokusrahmen** am Dialog der gewählten Kachel; ein Dialog ohne Kachel hat keinen (nur er ist zu sehen).
- **Befunde** (in der VM, `vm-fehler`, 9.12.):
  1. **Deutsch ist der Dialog größer:** Speichern braucht 786 × 368, Öffnen 635 × 368 (gemessen war nur englisch, 607 × 362). GTK zeichnet ihn nie kleiner. Sway übernimmt die Größe eines schwebenden Fensters nur, wenn sich dessen Geometrie ändert, sonst schneidet es ab: Im ersten VM-Lauf fehlte der Knopf „Speichern“ (Dialog 622 breit). Das Feld `geometry` in Sways Baum zeigt die natürliche Größe (1203 × 949) und hilft nicht. Behoben mit Mindestmaß und Lernen (oben).
  2. **Plus der Ebene:** Die Plus-Felder nehmen Klicks an. Lag ein Dialog über einem freien Feld, hätte ein Klick dort das Plus getroffen statt den Dialog. Jetzt kein Plus unter einem Dialog (48f9119); der VM-Test klickt ohne Kachel auf „Abbrechen“, wo vorher das Plus lag, und es öffnet sich nichts.
  3. **Ohne Kachel ist die Suche offen:** Nach dem Schließen der letzten Kachel öffnet sich die Suche und behält die Tastatur; ein Dialog ohne Kachel bekommt sie dann nicht. Der Test schließt die Suche vorher. Für S4 notiert.
  4. **Testablauf:** Im ersten Lauf zog ein Fehler weitere nach sich (ein übriger Dialog galt als der nächste). Jetzt nimmt der Test nur neue Dialoge und räumt nach jedem Schritt Dialoge und Sandbox weg.
  5. **Reiter am Rand:** Als Reiter lag der Dialog bei x = 0, die Kacheln halten 12 px Abstand. Behoben (7fae07b).
  6. **Ordner der Portale blieb nach dem Ausschalten** (Gesamtlauf): `test_programme1` fand danach noch `/var/lib/onehumanity-os/programme/portale` (Konfiguration und Locale aus S3). Ausschalten soll genau wegräumen, was das Einschalten brachte. Behoben (ba2e880): Der Dienst löscht den Ordner, sobald die Portale gestoppt sind (folgt keinem Link; scheitert das Stoppen, bleibt er). Danach `test_programme1` einzeln: 43 von 43.
- **Für S4 notiert:**
  - Die Sitzung braucht für `flatpak run` ein beschreibbares `/tmp` (Versuch 6) und `ReadWritePaths=/run/user/<uid>`.
  - Programme starten mit `XDG_RUNTIME_DIR=/run/user/<uid>`, `WAYLAND_DISPLAY` als absolutem Pfad und `DBUS_SESSION_BUS_ADDRESS=unix:path=/run/onehumanity-os-portale/bus` (so startet der VM-Test die Sonde).
  - Zusagen des Dokument-Portals gelten bis zum Ende der Sitzung (tmpfs). Ob ein Programm eine gewählte Datei nach einem Neustart noch öffnen darf, entscheidet S4.
  - Ein Dialog ohne Kachel bekommt die Tastatur nicht, solange die Suche offen ist (Befund 3).
- **Geprüft:**
  - Unit-Tests: `make test` 2223 grün mit Python 3.9.6 (75 neu für S3; 3 übersprungen, die nur unter Linux gehen).
  - VM (`vm-fehler`): `tests/vm/test_programme3.py` 73 von 73 im Gesamtlauf, mit mpv (`io.mpv.Mpv`):
    - Portale laufen ab dem Start der Sitzung und sind an sie gebunden. Der Bus-Prozess läuft als `one`, ohne Fähigkeiten, mit `NoNewPrivs`, deutsch.
    - Sicht der Bus-Einheit: von `/var/lib/onehumanity-os` nur ihr Ordner (nur lesbar), von `/home` nur `~/Dateien`, die Laufzeit-Ordner von Sitzung und root-Diensten leer, der Wayland-Socket einzeln.
    - Öffnen („Voll“): Kachel 444 breit, Dialog 800 daneben, mit der Tastatur; nach 2 s liegt er noch so. Ein Klick wählt die Datei. Die Sandbox liest und schreibt genau sie; die andere Datei im selben Ordner sieht sie nicht.
    - Speichern: neue Datei in `~/Dateien` mit dem Inhalt aus der Sandbox, gehört `one`.
    - „Hälften“: Dialog als Reiter (12, 12, 800, 724). Kachel zu schließt ihn, das Programm bekommt Antwort 2.
    - Ohne Kachel: mittig (1000 × 700) mit der Tastatur; „Abbrechen“ gibt Antwort 1 und öffnet nichts.
    - Neustart der Sitzung: neue Einheiten, wieder gebunden. Befehl `portale`: aus, an, zweites an, falscher und fehlender Socket.
  - Gesamtlauf (9.12., 13:05–13:43, `vm-fehler`, Anzeige-VM aus; Stand df51e1d mit den Änderungen von 9aed216, nur Kommentar und Doku; cog `0.18.5-1+onehumanity15`): 71 von 72 VM-Tests grün, 2228 von 2229 Prüfungen; ohne m1 und die Netz-Tests (u2, a4, werbeblocker, sprung). Der eine Fehler war Befund 6 (`test_programme1`), behoben in ba2e880; danach `test_programme1` einzeln 43 von 43.
  - Bilder: `artifacts/programme3-oeffnen.png`, `programme3-oeffnen-gewaehlt.png`, `programme3-speichern.png`, `programme3-reiter.png`, `programme3-ohne-kachel.png`.
- **Nicht geprüft:** echte Tastatur im Dialog (Enter löste per `wtype` nie aus, Versuch 4), echte Hardware, andere Sprachen als deutsch und englisch (ein Dialog breiter als 800 würde abgeschnitten, wenn Sway ihn nicht wachsen lässt), das Lernen eines größeren Maßes in der VM (nur Unit-Tests), ein Programm mit eigenem Fenster neben dem Dialog (S4), Dialoge anderer Toolkits (nur GTK 3 über `xdg-desktop-portal-gtk`).

**S4 gebaut (9.12.)** (Branch `programme-s4` auf `programme-s3`, 7cc4022 … d54edf3)
- **Was:**
  - `programme.py`: Name und Start „wie aus dem Menü“ aus der Desktop-Datei, die flatpak exportiert (`desktop_name`, `desktop_start`). Vor jedem Öffnen prüft `start()` Option, Installation, die wirksamen Sperren (`sperren_verletzt`) und die Portale.
  - `programmkachel.py`: feste Argumentliste (`befehl`), feste Umgebung (`umgebung`), `ProgrammProzess` (`flatpak run` über `cgexec.py` in `web/tile-<id>.<n>`, Ende über die cgroup) und `cgroup_von`.
  - Kern: Art `programm`, eine Kachel je Programm. Fenster gehören über die cgroup ihres Prozesses zur Kachel, weitere Fenster liegen als Dialog im Teilbereich (wie in S3). Schließen ist höflich, mit Frist. Die Suche ersetzt eine Programm-Kachel nie, eine neue Skalierung startet sie nie neu, Stromsparen lässt sie in Ruhe. Arbeitsräume und letzter Zustand kennen `{"programm": …}`.
  - Befehle: `programm.oeffnen [ausgabe]`; `programm.entfernen` und `programme.ausschalten` 409 `program_open`, solange ein Programm offen ist; Favoriten `{"typ": "programm"}` (Stern der Leiste, `favorit.oeffnen`); die Suche findet installierte Programme (nur mit Text).
  - Sitzung (beide Units): `/tmp` beschreibbar (privat, `noexec`), `/run/user` beschreibbar (`noexec`).
  - VM-Test `tests/vm/test_programme4.py` mit mpv.
- **Selbst entschieden:**
  1. **cgroup der Kachel unter `web`** statt `programme/<id>` (Plan oben, „Grenzen je Programm“), **ohne eigene Kette** (S2: „eigene cgroup und Kette“). Ein Programm mit Netz bekommt so genau die Regeln der Web-Kacheln: öffentliche Adressen, keine privaten, Loopback nur zum Resolver, nicht die Daemon-API. Eine zweite Kette hätte dieselben Regeln doppelt. Unter `web` greifen außerdem Einfrieren und Drosseln, wenn S5 sie für Programme einschaltet. Ohne Zustimmung hat ein Programm ohnehin kein Netz (eigener Netz-Namespace von flatpak, nur `lo`).
  2. **Fenster über die cgroup, nicht über die `app_id`** (Plan oben: „Die Wayland-`app_id` ist die Flatpak-ID“): Die `app_id` setzt das Programm selbst. Die cgroup der Kachel kann es nicht verlassen: flatpak zeigt `/sys/fs/cgroup` nicht in der Sandbox, und für `one` gibt es keine Nutzer-Instanz von systemd, die es in einen eigenen Scope verschieben würde.
  3. **Jedes weitere Fenster ist ein Dialog im Teilbereich**, nicht nur Fenster mit Elternfenster: Ein zweites Hauptfenster bräuchte eine zweite Kachel je Programm. Geht das Hauptfenster zu, wird das neueste weitere Fenster die Kachel.
  4. **Schließen ist eine Bitte:** Der Compositor bittet jedes Fenster zu schließen. Hat das Programm nach 5 s kein Fenster mehr, beendet der Daemon es über die cgroup (SIGTERM, nach 3 s SIGKILL). Bleibt ein Fenster, bleibt auch die Kachel. Ein zweites Schließen in diesen 5 s beendet das Programm. Hat es inzwischen ein weiteres Fenster geöffnet (die Frage nach dem Speichern), ist die Bitte beantwortet, und auch das zweite Schließen bittet nur. Nach den 5 s bittet Schließen wieder.
     Warum so: Von außen sieht der Daemon nicht, ob ein Programm in seinem eigenen Fenster nachfragt (libadwaita zeigt Dialoge im Fenster) oder nach der Bitte hängt (Befund 3). Ein automatisches Beenden könnte also Arbeit vernichten. Andere Systeme beenden nur auf ausdrücklichen Wunsch („Beenden erzwingen“); hier ist das der zweite Druck. Abmelden und Herunterfahren warten nur 2 s, wie bei Web-Kacheln; ungespeicherte Arbeit kann dabei verloren gehen.
  5. **Start wie aus dem Menü:** Aus der Exec-Zeile der Desktop-Datei nimmt der Daemon nur `--command` und die Argumente des Programms; `--file-forwarding`, `--branch` und `--arch` setzt er nicht. mpv startet so mit `--player-operation-mode=pseudo-gui` und zeigt ein Fenster.
  6. **Laden eines Arbeitsraums lässt Programme offen** (sie könnten ungespeicherte Arbeit haben). Steht ein Programm im Arbeitsraum, kommt seine Kachel an dessen Platz, sonst hinter die Kacheln des Arbeitsraums.
  7. **Entfernen und Ausschalten nur bei geschlossenen Programmen** (409 `program_open`), statt sie dabei zu beenden: aus demselben Grund.
  8. **Suche:** Programme nur mit Text, nicht im App-Raster. Das Raster zeigt Apps mit Symbol; für Programme gibt es keins (der Daemon zeigt nichts aus der Desktop-Datei außer dem Namen als Text).
  9. **Zusagen des Dokument-Portals** (in S3 notiert) gelten weiter nur bis zum Ende der Sitzung. Nach einem Neustart fragt ein Programm über den Dialog neu; „zuletzt geöffnete Dateien“ eines Programms gehen dann nicht direkt auf.
  10. **Der MPRIS-Name von mpv bleibt gesperrt** (Befund 3), obwohl mpv dann erst auf das zweite Schließen endet. Den Namen zu besitzen wäre auf dem eigenen Bus der Portale zwar harmlos, denn niemand dort spricht mit MPRIS. Die Sperre bleibt aber einfach und prüfbar (nur Portale, `sperren_verletzt`), und hängen kann jedes Programm; den Ausweg (zweites Schließen) braucht es also ohnehin. Frage 3 unten.
- **Befunde** (in der VM, `vm-fehler`, 9.12.):
  1. **`/run/user` blieb nur lesbar:** `flatpak run` scheiterte mit „Unable to allocate instance id“. `ProtectHome=read-only` deckt auch `/run/user` ab. Ein `ReadWritePaths=` auf genau diesen Pfad verschmilzt systemd mit dem Eintrag von ProtectHome, und nur lesbar gewinnt (nachgestellt). Behoben mit `ReadOnlyPaths=/home -/root` statt ProtectHome (8c31d1e); `ProtectSystem=strict` hält den Rest nur lesbar. Dazu braucht flatpak ein beschreibbares `/tmp` (S3, Versuch 6). Beide sind `noexec`.
  2. **Der Kern hielt Sway für beendet:** mpv mit zwei Fenstern endete. Der Kern wollte das zweite Fenster noch verstecken („No matching node“), und der Thread zum Aufräumen brach ab. Dasselbe in der Schleife der Sway-Meldungen beendete die Schleife: „Compositor meldet Ende“, danach keine Fenster-Meldungen mehr, und beim Neustart blieb der letzte Zustand ungesichert. Behoben in f93f9cc: Fenster eines beendeten Programms fasst der Kern nicht mehr an, und ein Fehler des Kerns beendet die Schleife nicht mehr (Unit-Tests für beides).
  3. **mpv von Flathub endet nicht auf die Bitte:** Es nimmt sie an („Exiting… (Quit)“), aber sein Fenster bleibt. Der Thread des MPRIS-Plugins (`cplugin/mpris`) endet nicht, und mpv wartet auf ihn. Ursache ist der gesperrte Bus-Name `org.mpris.MediaPlayer2.mpv.*` (unsere Sperre: nur Portale). Gemessen ab dem Schließen:
     - Name gesperrt: Instanz läuft nach 30 s noch.
     - Name nur zum Versuch erlaubt (Override danach zurück): endet in 0,5 s.
     - ohne Session-Bus: endet in 0,5 s.
     - ohne Skripte (`load-scripts=no`): nach 5 s beendet (nicht genauer gemessen).

     Beim Hängen braucht mpv 0,1 % CPU. Nebenbei: Solange der Name erlaubt war, lehnte die Prüfung vor dem Öffnen den Start ab („Sperren nicht wirksam (session_bus)“). Folge: Entscheidung 4 (zweites Schließen) und 10.
  4. **Die `app_id` von mpv ist `mpv`, nicht `io.mpv.Mpv`.** Das bestätigt Entscheidung 2.
  5. **mpv passt sein Fenster dem Video an** (1256×706 statt 1256×724). Der Kern legt es einmal neu an und lässt es dann so.
  6. **Der D-Bus-Proxy des Programms** (`xdg-dbus-proxy`, eigenes bwrap mit Elternprozess 1) liegt in der cgroup der Kachel. Das Beenden über die cgroup erfasst ihn mit.
  7. **Grenzen:**
     - Das Dokument-Portal ist im Namespace der Sitzung nicht `noexec` (`rw,nosuid,nodev`). Es hängt sein FUSE erst ein, wenn die Sitzung schon läuft (`docs/security.md`, Zeile Programm-Kacheln).
     - `NoExecPaths=/home` legt auf `/home` selbst keinen Mount an: Dort ist nichts beschreibbar. Die beschreibbaren Bereiche darunter sind eigene `noexec`-Mounts. Das war schon vor S4 so.
     - Abstrakte Unix-Sockets bietet das System keine an (`ss -xl`). Ein Programm mit Netz teilt den Netz-Namespace des Systems.
  8. **Nicht geändert:** Scheitert ein Befehl der API unerwartet (hier: Fokus auf ein eben verschwundenes Fenster, während die Schleife aus Befund 2 tot war), bricht der Daemon die Verbindung ohne Antwort ab, statt 500 zu senden. Das war schon vorher so und ist nicht Teil von S4.
- **Geprüft:**
  - Unit-Tests: `make test` 2292 grün mit Python 3.9.6 (69 neu für S4; 3 übersprungen, die nur unter Linux gehen).
  - VM: `tests/vm/test_programme4.py` 59 von 59 (einzeln, nach den Korrekturen, Stand f93f9cc).
  - **Gesamtlauf** (9.12., 14:21–15:03, `vm-fehler`, Anzeige-VM aus; Stand d54edf3; cog `0.18.5-1+onehumanity15`): **73 von 73 VM-Tests grün, 2290 von 2290 Prüfungen**; ohne m1 und die Netz-Tests (u2, a4, werbeblocker, sprung). Darunter e2 (Sitzung, 70 Prüfungen), programme1 bis programme4 (43, 50, 73, 64; programme4 schaltet die Option selbst ein, installiert mpv und räumt am Ende alles ab), der echte Neustart (h3_neustart) und der Gerätestart (m7).
  - Bilder: `artifacts/programme4-kachel.png` (mpv als Kachel im ganzen Feld), `artifacts/programme4-zweites-fenster.png` (weiteres Fenster im Teilbereich, die Kachel daneben).
- **Nicht geprüft:**
  - ein echtes Programm mit mehreren Fenstern (der VM-Test nimmt dafür eine zweite Instanz von mpv in der cgroup der Kachel);
  - ein Programm, das beim Schließen nachfragt (nur Unit-Tests). Fragt es in seinem eigenen Fenster nach, beendet ein zweites Schließen in den 5 s es trotzdem (Entscheidung 4);
  - echte Hardware und GPU, Ton (Programme bleiben stumm).
  - Ein Hinweis „schließt nicht, noch einmal schließen beendet es“ fehlt noch. Man sieht nur, dass das Fenster bleibt.

**S5 gebaut (9.12.)** (Branch `programme-s5` auf main b613d85, a25bc82 … 94b8e1d)
- **Was:**
  - `cgroups.py`: Nach `cpu` gibt der Daemon in einem eigenen Schritt auch `memory` und `pids` an `kern`, `web` und die Kacheln weiter. `KachelGruppe.grenzen_setzen` schreibt die Grenzen eines Programms; nach dem Drosseln gilt wieder seine eigene CPU-Grenze (`cpu_frei`), nicht `max`.
  - `programmkachel.py`: `grenzen(kerne, speicher)` (reine Funktion) und `geraet()`. `ProgrammProzess` setzt die Grenzen vor dem Start (ohne sie kein Start). `stop()` taut auf und hebt das Drosseln auf. Beim Ende steht im Journal, ob das Programm an eine Grenze stieß (`an_grenzen`: `memory.events` `oom_kill`, `pids.events` `max`).
  - Kern: Programme frieren ein und werden gedrosselt wie Web-Kacheln. Bevor der Kern ein Programm bittet zu schließen, taut er es auf und lässt es bis zur Antwort aus. Fragt ein verdecktes Programm nach, kommt seine Kachel nach vorn. Scheitert der Start, bleibt keine Kachel (503; beim Laden eines Arbeitsraums fehlt das Programm).
  - `__main__`: Programme gibt es nur mit allen drei Reglern und lesbarem Gerät, sonst 501 und im Journal „Desktop-Programme nicht verfügbar: keine Grenzen …“.
  - VM-Test `tests/vm/test_programme5.py`. Doku in `CLAUDE.md`, `docs/api.md` und `docs/security.md`; damit ist die Doku zu S1–S5 auf dem Stand (Auftrag, Arbeitsweise Punkt 5).
- **Werte** (für einen Pi 5 mit 8 GB und 4 Kernen; Begründung wie im Plan oben):
  - `memory.max` 2 GiB, höchstens die Hälfte des Arbeitsspeichers (VM mit 3,8 GiB: 1956 MiB);
  - `pids.max` 512, Prozesse und Threads zusammen (mpv braucht 22);
  - `cpu.max` für alle Kerne bis auf einen, mindestens einer (Pi 5 und VM: `300000 100000`, also 3 von 4).
- **Selbst entschieden:**
  1. **Kein `memory.high`** (Plan: 1,5 GiB). Ohne Swap bremst es ein wachsendes Programm nur, bis es fast steht, statt es zu beenden (Befund 1). Für dich sähe das aus wie ein Programm, das hängt, und so bliebe es. Laut Kernel-Doku ist `memory.high` für Systeme mit einem Wächter gedacht (etwa systemd-oomd), der dann eingreift; den gibt es hier nicht. Mit `memory.max` allein endet ein gieriger Prozess sofort an der Grenze, und die Oberfläche bleibt frei.
  2. **Höchstens die Hälfte des Speichers:** Auf Geräten mit weniger als 4 GiB (und in der VM) wären 2 GiB sonst ein zu großer Teil.
  3. **Die cgroup der Kachel statt eines systemd-Scopes** (Auftrag, Abschnitt 6): Die cgroup hat das Programm seit S4 ohnehin (Netzsperre, Fenster). Ein Scope bräuchte `systemd --user`, das es für `one` nicht gibt, oder root.
  4. **Ohne Grenzen kein Programm:** Fehlen die Regler oder lassen sich die Grenzen nicht schreiben, startet keins (fail-closed wie bei der Netzsperre).
  5. **Einfrieren und Drosseln wie bei Web-Kacheln,** mit denselben Ausnahmen. Ton, Mikrofon und Kamera haben Programme heute nicht (Geräte nur `dri`, kein Ton-Server), die Ausnahme greift für sie also nie. Ein Video ohne Ton in einer verdeckten Kachel friert nach 30 s ein, wie bei einer Web-Kachel.
  6. **Schließen taut auf:** Vor der Bitte zu schließen taut der Kern das Programm auf und lässt es aus, bis es antwortet (höchstens 5 s). Sonst fröre der Takt es gleich wieder ein, und die Bitte bliebe liegen.
  7. **Fragt ein verdecktes Programm nach** (etwa über die Leiste geschlossen), kommt seine Kachel nach vorn, denn die Frage soll man sehen. Hinter der Sperre bleibt alles, wie es ist.
  8. **Keine Meldung an dich**, wenn der Kernel ein Programm an der Speichergrenze beendet; das steht nur im Journal. Vorschlag für später unten.
- **Befunde** (in der VM, `vm-fehler`, 9.12.; Hilfsprozesse als root in der cgroup von mpv):
  1. **`memory.high` ohne Swap:** Ein Prozess belegte Speicher in Stücken von 32 MiB. Über `memory.high` (1467 MiB) kam er in 240 s nur bis 1504 MiB (`memory.events` high 7361) und wurde nie beendet. Ohne `memory.high` endete er nach 0,6 s bei 1824 MiB (`oom_kill` 1). mpv lief in beiden Fällen weiter.
  2. **CPU:** Vier rechnende Prozesse bekamen zusammen 3,0 Kerne (9,1 s Rechenzeit in 3 s, dabei 29-mal gebremst).
  3. **Prozesse:** 22 Prozesse und Threads von mpv, dazu der Hilfsprozess mit seinem Haupt-Thread und 489 weiteren, ergibt 512. Der nächste Thread scheiterte (`pids.events` max 1), mpv lief weiter.
  4. **In der Sandbox gibt es `/sys/fs` nicht** (nur `/sys/block`, `bus`, `class`, `dev` und `devices`, je nur lesbar). Ein Programm kann seine Grenzen also weder lesen noch ändern.
  5. **Einfrieren:** Verdeckt war mpv sofort gedrosselt und nach 30 s eingefroren. Vorn war es nach 0,1 s wieder da, mit demselben Fenster und derselben PID; Sway hat es in der Zeit nicht getrennt. Eingefroren geschlossen: aufgetaut, mpv endete auf die Bitte nach 0,3 s (mit `load-scripts=no` wie in S4, Befund 3).
- **Geprüft:**
  - Unit-Tests: `make test` 2321 grün mit Python 3.9.6 (29 mehr als nach S4; 3 übersprungen, die nur unter Linux gehen).
  - VM: `tests/vm/test_programme5.py` 48 von 48 (einzeln, Stand 9f53504).
  - **Gesamtlauf** (9.12., 16:35–17:18, `vm-fehler`, Anzeige-VM aus; Stand 9f53504, danach nur Doku; cog `0.18.5-1+onehumanity15`): **74 von 74 VM-Tests grün, 2343 von 2343 Prüfungen**; ohne m1 und die Netz-Tests (u2, a4, werbeblocker, sprung). Darunter programme1 bis programme5 (43, 50, 73, 64, 53; programme5 schaltet die Option selbst ein, installiert mpv und räumt am Ende alles ab), das Stromsparen der Web-Kacheln (s3 bis s5: 32, 20, 16, unverändert), der echte Neustart (h3_neustart) und der Gerätestart (m7). `make test` auf 94b8e1d noch einmal: 2321 grün.
  - Bild: `artifacts/programme5-aufgetaut.png` (mpv nach dem Auftauen, wieder im ganzen Feld).
- **Nicht geprüft:**
  - auf einem Pi: Die Werte sind für ihn gerechnet, geprüft nur in der VM (4 Kerne, 3,8 GiB, kein Swap);
  - Speicher der GPU (die VM hat keine);
  - ein Programm, das beim Schließen nachfragt (nur Unit-Tests, wie in S4), und damit auch „kommt nach vorn“;
  - mehrere große Programme zusammen (die Grenzen gelten je Programm);
  - ein Gerät mit Swap (dann wäre auch `memory.swap.max` zu bedenken).
- **Vorschlag für später:** Hat der Kernel ein Programm an der Speichergrenze beendet, eine kurze Meldung in der Inbox, etwa „mpv wurde beendet: Es brauchte mehr als 2 GB Speicher.“ Heute steht das nur im Journal.

**Offene Fragen an dich** (meine Entscheidungen stehen oben; nur wenn du etwas anders willst)
1. **Session-Bus und GTK:** Für Dateidialoge kommen ein Session-Bus und GTK 3 dazu (mit `flatpak` zusammen 92 Pakete). Beides gibt es nur bei eingeschalteter Option, installiert erst beim Einschalten. Einverstanden?
2. **Ton:** Programme bleiben vorerst stumm. Einverstanden?
3. **mpv und MPRIS (S4):** mpv endet erst auf das zweite Schließen, weil sein MPRIS-Name gesperrt ist (Befund 3, Entscheidung 10). Sollen Programme ihren MPRIS-Namen auf dem Bus der Portale besitzen dürfen? Dann endet mpv auf die erste Bitte; die Sperre bekäme diese eine Ausnahme. Mein Vorschlag: nein, so lassen.

## 3j. Gemeinsamer App-Store für Web-Apps und Desktop-Programme (Auftrag: `docs/auftrag/gemeinsamer-store.md`)

Stand 9.12. spät: Die Voraussetzung steht (3i S1 bis S5 gebaut und auf main); von 3j ist noch nichts gebaut, als Nächstes käme G1. Stand 6.12. nachmittags: **Plan freigegeben am 6.12. („Ja, freigeben“), mit meinen Vorschlägen zu beiden Fragen** (Frage 1: Variante a; Frage 2: S6 wird durch G1–G5 ersetzt). Gebaut ist nichts. **Die Voraussetzung fehlt noch:** Der Sandbox-Runner (3i, S1–S6) ist erst geplant. Umgesetzt wird dieser Teil also nach ihm, in der Reihenfolge U8 → Account-Manager (3h) → Sandbox-Runner (3i) → gemeinsamer Store → Erweiterung 3 (sobald die Farben da sind). Vor dem ersten Schritt laufen `make test` und `make vm-test`, wie im Auftrag.

**Geprüft (nicht geraten), 6.12.**
- **Heute:** `store.suchen(text)` fragt GitHub nach `<Wörter> topic:onehumanity-app` (20 Treffer; die ersten 5 prüft es gleich mit Release und Manifest) und liefert `{suche, treffer, gesamt, geprueft, limit_warten?}`. Die Store-Kachel hat die Reiter „Entdecken“ (Suchfeld, Treffer, ein Dialog für die Details) und „Installiert“ (Web-Apps mit Update, Zurücksetzen und Entfernen). Angezeigt wird schon heute nur mit `textContent`; `test_a5` prüft das mit Beschreibungen voller Markup (`<img src=…>`, `<script>`) und einer Sonde, die nie aufgerufen werden darf.
- **„Unbekannte Quelle“** gibt es heute nur über eine Repo-Adresse ohne das Topic (`store.details`, `bekannt: false`). Suchtreffer tragen das Topic immer.
- **Flathub** (abgefragt am 5.12., siehe 3i): `POST /api/v2/search` liefert je Treffer `app_id`, `name`, `summary`, `arches`, `verification_verified`, aber keine Rechte. Die Rechte (`metadata.permissions`) und Größen kommen erst mit `GET /api/v2/summary/{app_id}`, also mit einer Abfrage je Programm. Limits sind nicht dokumentiert.
- **Relevanz:** GitHub liefert je Treffer einen `score`, Flathub (Meilisearch) nur eine Reihenfolge. Die Zahlen beider Quellen lassen sich nicht vergleichen.
- `einstellungen.oeffnen(bereich)` gibt es schon; der Hinweis kann die Einstellungen also gleich an der richtigen Stelle öffnen.
- **Dateien in Web-Apps:** cog zeigt für `<input type="file">` keinen Dialog („kein Dialog“, `docs/webview.md`, F3). Web-Apps haben also gar keinen Dateizugriff, auch nicht über einen Auswahl-Dialog.

**Entscheidungen** (freigegeben am 6.12.)
- **Der Daemon führt zusammen:** `store.suchen` fragt beide Quellen gleichzeitig (je ein Thread) und gibt eine Liste zurück. Das Sortieren und Zusammenführen ist eine reine Funktion (`zusammenfuehren`) mit Unit-Tests. Mit Flathub spricht nur der Daemon (`flathub.py` aus 3i: nur HTTPS zu `flathub.org`, keine Anmeldung, Zwischenspeicher 10 min, eigene Grenze wie bei GitHub).
- **Regel für „ähnliche Relevanz“:** Der Daemon bewertet jeden Treffer selbst und für beide Quellen gleich, nur nach dem Namen (Groß- und Kleinschreibung egal):
  - Stufe 3: Der Name ist genau der Suchtext.
  - Stufe 2: Der Name beginnt mit dem Suchtext.
  - Stufe 1: Der Suchtext steht irgendwo im Namen.
  - Stufe 0: sonst (Treffer nur über die Beschreibung).
  - Gleiche Stufe heißt „ähnliche Relevanz“. Sortiert wird nach Stufe; in derselben Stufe stehen Web-Apps vor Desktop-Programmen; innerhalb von Stufe und Art bleibt die Reihenfolge der Quelle. Ohne Suchtext gibt es keine Stufen, nur „Web-Apps zuerst“. Die Regel kommt so in `docs/api.md`.
- **Kennzeichnung, gleiche Felder für beide Arten:** `art` (`web` oder `programm`) und in einfacher Sprache:
  - **Etikett:** „Web-App“ oder „Desktop-Programm (Sandbox)“.
  - **Quelle:** „GitHub: besitzer/repo“ oder „Flathub: org.example.App“.
  - **Netz:** Web-App: ja, wenn das Manifest Domains nennt. Desktop-Programm: Es zeigt, ob das Programm Netz anfordert, mit dem Zusatz „erst, wenn du es erlaubst“ (das globale Verbot aus 3i bleibt, freigeschaltet wird je Programm).
  - **Dateien:** Web-App: „kein Dateizugriff“, weil cog keinen Auswahl-Dialog hat (siehe oben). Desktop-Programm: „nur, was du im Auswahl-Dialog öffnest“, denn Flatpak bekommt kein Home und kein Host-Dateisystem (3i). Der Auftrag nennt für beide den Auswahl-Dialog; für Web-Apps wäre das falsch.
  - **Unbekannte Quelle:** Web-App ohne das Topic (wie heute). Desktop-Programm: ja, wenn Flathub den Herausgeber nicht bestätigt hat (`verification_verified` nicht `true`).
  - Netz und Rechte kennt der Daemon erst nach der Prüfung. Wie heute prüft er je Quelle die ersten 5 Treffer gleich; bei den übrigen steht „wird beim Ansehen geprüft“.
- **Was von Flathub angezeigt wird:** nur `name` und `summary` (Klartext, gekürzt wie bei GitHub). Die lange `description` (AppStream-Markup) wird nie gezeigt, ebenso keine Symbole und Screenshots (fremde Quelle, die CSP bleibt streng). Es erscheinen nur Programme für die Architektur des Geräts (`arches`), und `app_id` wird streng geprüft (umgekehrter Domainname).
- **Option aus:** keine Desktop-Programme in der Liste, darunter ein dezenter Hinweis „N weitere Treffer als Desktop-Programm“ mit Knopf „Einstellungen“ (öffnet den Bereich mit der Option aus 3i S1). Dafür siehe Frage 1.
- **Ausfall einer Quelle** (kein Netz, Limit, Fehler): Die Liste zeigt die Treffer der anderen Quelle und eine kurze Zeile, z. B. „Flathub ist gerade nicht erreichbar“ oder „GitHub: Limit erreicht, wieder in 12 min“. Fallen beide aus, kommt die Meldung wie heute.
- **Detailansicht:** ein Dialog für beide Arten mit denselben Zeilen in derselben Reihenfolge: Etikett, Quelle, Version, Größe, Netz, Dateien, unbekannte Quelle, angeforderte Rechte in einfacher Sprache. Verschieden sind nur der Text und die Wirkung des Knopfs „Installieren“: Bei einer Web-App installiert er mit Prüfsumme wie in A3. Bei einem Desktop-Programm geht er über den Helfer, mit der Rechte-Bestätigung aus 3i.
- **Installiert:** Der Reiter zeigt beide Arten in einer Liste: Etikett, Name, Version, „Update verfügbar“ (ja, nein oder „noch nicht geprüft“) und Entfernen. Entfernen ruft wie bisher `app.entfernen` bzw. `programm.entfernen` (3i). Die zentrale Suche findet beide Arten wie bisher (Programme ab 3i S4).
- **Befehle:**
  - `store.suchen(text)` bleibt kompatibel: Die alten Felder und Web-Treffer bleiben unverändert. Neu sind die Felder `art`, `etikett`, `quelle`, `netz`, `dateien`, `unbekannt` und `stufe` je Treffer sowie `hinweise` und `quellen` (Stand je Quelle) in der Antwort.
  - Neu: `store.installiert()` → `{"installiert": [{art, kennung, name, version, update, etikett, quelle}]}`; Rolle der Store-Kachel; die Suche kennt ihn.
  - Alle anderen Befehle bleiben, wie sie sind.
- **Tests ohne echtes Netz:** Für GitHub gibt es schon den Testserver mit Testschalter. Flathub bekommt dasselbe: Testschalter `ONEHUMANITY_TESTSCHALTER_FLATHUB`, wirkt nur im Profil dev, steht in `docs/api.md`. Der Testserver liefert Antworten im Format von Flathub.

**Schritte** (jeder mit Unit- und VM-Tests, eigenem Commit und Meldung)
- **G1 – Zusammenführen:** die reine Funktion mit Stufen, Kennzeichnung und Hinweisen. Unit-Tests mit Test-Antworten beider Quellen:
  - Reihenfolge, auch Web-App vor Desktop-Programm bei gleicher Stufe
  - Ausfall jeder Quelle, Limit
  - Option aus
  - falsche Architektur, ungültige `app_id`
- **G2 – `store.suchen` im Daemon:** beide Quellen gleichzeitig, Prüfung der ersten Treffer, Hinweise, alte Felder unverändert; Testschalter für Flathub. VM-Test gegen beide Testserver, mit Ausfall einer Quelle.
- **G3 – Store-Kachel:** Etiketten, Angaben in einfacher Sprache, der gemeinsame Detail-Dialog, die Hinweise. VM-Tests:
  - Option aus: keine Programme, Hinweis sichtbar, der Knopf öffnet die Einstellungen.
  - Markup in Namen und Texten beider Quellen bleibt Text, die Sonde wird nie aufgerufen.
  - Screenshots.
- **G4 – Installiert:** `store.installiert()` und die gemeinsame Liste mit Update und Entfernen für beide Arten.
- **G5 – Abschluss:** Doku (`CLAUDE.md`, `docs/api.md` mit der Relevanz-Regel, `docs/security.md` mit Flathub als Quelle), alle Tests, Bericht.

**Verhältnis zu 3i S6:** S6 plante einen eigenen Bereich „Desktop-Programme“ in der Store-Kachel. Den baue ich nicht erst getrennt und danach um, sondern gleich als gemeinsamen Store: 3i endet mit S5, danach folgen G1–G5 (Frage 2).

**Fragen an dich** (beantwortet am 6.12.: beide Vorschläge angenommen)
1. **Option aus – darf der Daemon Flathub trotzdem fragen?** Der Hinweis „weitere Treffer als Desktop-Programm“ setzt voraus, dass der Daemon Flathub auch bei ausgeschalteter Option fragt; Flathub sähe dann jeden Suchtext. Vorschlag (a): so wie im Auftrag. Nur der Suchtext geht an Flathub, wie heute an GitHub, und der Hinweis erscheint nur, wenn es wirklich Treffer gibt. Alternative (b): Bei ausgeschalteter Option fragt der Daemon Flathub nie. Der Hinweis zeigt dann nur, dass es Desktop-Programme gibt, ohne Zahl, und zwar nur, wenn GitHub nichts findet.
2. **S6 ersetzen?** Statt des eigenen Bereichs aus 3i S6 kommt gleich der gemeinsame Store (G1–G5). Einverstanden?

## 3k. Befunde aus deinem Test in 4K und Datei-Upload (6.12. abends)

Du hast in der Anzeige-VM (3840 × 2160) vier Dinge gefunden und sie vor alle größeren Themen gestellt. **Deine Entscheidungen vom 6.12.:** Suche „Ersetzen und schließen“, Upload „C: cog patchen“, Anzeige-VM „Full HD im Vollbild“.

**1. Symbole überdecken in der Suche den Text – behoben** (6fba4e4, auf main). Ursache: Die Knöpfe im Apps-Raster hatten die Klasse `app`, und jede Trefferzeile trägt ihre Art als Klasse. Treffer der Art App (z. B. Wikipedia) erbten deshalb die Spalten-Stile der Knöpfe: Symbol oben, Text darunter. Die Knöpfe heißen jetzt `rasterapp`. Ein Unit-Test prüft, dass keine Trefferart ohne `.v` als Klasse in `suche.css` vorkommt; ohne den Fix schlägt er fehl. In der 4K-VM vorher und nachher fotografiert.

**2. Die Suche führte nach Enter beim nächsten Öffnen von selbst etwas aus.** Das behebt die Sitzung „test_suche“ auf `claude/changes`. Ursache: Mit echter Tastatur geht das Loslassen von Enter an die Kachel, und cog wiederholt die Taste in der versteckten Suche. In meiner 4K-VM mit main nachgestellt: Nach einem gehaltenen Enter sprang das nächste Öffnen von selbst auf einen anderen Desktop. Mit ihrem Stand passiert das nicht mehr. **Auf main seit 6.12.** (Merge 37d9137, mit deiner Freigabe); ihre Prüfung „Enter gehalten“ ist an Punkt 3 angepasst. Nebenbefund der Sitzung: `test_hinweis` wackelt auch ohne die Änderung (siehe 3e).

**3. Was die Suche öffnet, ersetzt jetzt die aktive Kachel – umgesetzt** (Branch `suche-ersetzen`). Bis zum 6.12. galt die Regel vom 5.12.: Das Neue nahm das Feld der aktiven Kachel, die alte rückte ans Ende. In der Aufteilung „Voll“ entstand dabei jedes Mal ein neuer Desktop (in der VM nachgestellt: Rechner öffnen, Excalidraw rückt auf Desktop 3). Zusammen mit Punkt 2 sah das aus, als öffneten sich ständig Fenster von selbst.
- Jetzt kommt das Neue ins Feld der aktiven Kachel, und die alte wird geschlossen wie ein Browser-Tab, erst wenn die neue gestartet ist.
- **Shift+Enter** oder Shift+Klick öffnet im nächsten freien Feld, ohne freies Feld auf einem weiteren Desktop; die aktive Kachel bleibt. Das stand schon in deinem Auftrag zu Erweiterung 2.
- Über einem Plus und für einen Favoriten mit eigenem Feld wird nichts geschlossen.
- Was eine Web-Kachel nur im Browser-Speicher hatte, ist mit dem Schließen weg (Profil auf tmpfs). Installierte Apps behalten ihre Daten in ihrem Ordner.
- Geprüft: 1413 Unit-Tests grün (Python 3.9 und 3.12). Der VM-Test `test_suche` ist mit den Punkten 1 bis 3 zusammen grün (33 von 33, in meiner Anzeige-VM in Full HD).

**4. Ruckeln (gefühlt 10 Bilder pro Sekunde).** Gemessen mit einer Testseite, die jedes Bild neu zeichnet, während die Test-VM daneben lief: **3840 × 2160: 12,9 Bilder/s, 1920 × 1080: 47,9 Bilder/s.** Die Seite belegte 3,2 bzw. 2,9 der 4 Kerne der VM. Ursache: Das QEMU aus Homebrew kann der VM keine 3D-Grafik geben (es gibt nur `virtio-gpu-pci`, kein `virtio-gpu-gl`). Webseiten rechnet deshalb die CPU, und Sway setzt mit pixman ebenfalls in Software zusammen. 4K hat viermal so viele Pixel wie Full HD.
- Zum Testen am 4K-Bildschirm nehme ich deshalb Full HD im Vollbild (deine Wahl vom 6.12.). macOS zieht das Bild auf die doppelte Größe; Leiste und Texte haben dann die richtige Größe, sind aber etwas weicher.
- **Nachtrag 6.12., 19:07:** Im Vollbild gibt QEMU die Größe des Bildschirms an den Gast weiter (samt 144 Hz). Auf dem 4K-Bildschirm läuft der Gast deshalb auch mit `xres=1920,yres=1080` in 3840 × 2160. Ich stelle ihn nach dem Start in der Anzeige-VM mit `swaymsg output Virtual-1 mode 1920x1080@60Hz` um (nur dort, kein Code des Systems). Im Vollbild gemessen: **51,9 Bilder/s**. Nach einem Neustart der Sitzung springt der Gast wieder auf 4K.
- **Nachtrag 7.12. abends (Anzeige-VM, Full HD):** Gestartet in 4K mit Größe 150 % beendete der Kernel die Suche in zwei Minuten rund 130-mal (Speicher voll: 4 GB, kein Swap; cog zeichnet bei 150 % doppelt so groß); nach dem Umschalten auf Full HD war Ruhe. Die Größe bleibt beim Umschalten (die Automatik rechnet nur beim Start), mit 150 % waren es logisch nur 1280 × 720. Jetzt: neu `VM_EDID=off` in `vm/qemu-up.sh` (ohne EDID ergibt „Automatisch“ 100 %), in deiner Anzeige-VM die Größe von 150 auf 100 % gestellt, Umschalten auf 1920 × 1080 vier Sekunden nach dem Start der Sitzung. Ergebnis: 1920 × 1080, 60 Hz, Skalierung 1, kein Prozess beendet, etwa 1,8 GB frei. Nach einem Neustart der Sitzung startet der Gast wieder in 4K (bei 100 %), bis ich umschalte.
- **Befund für echte Geräte:** `WLR_RENDERER=pixman` steht fest in `onehumanity-os-session.service`. Auf einem Gerät mit GPU sollte Sway den GPU-Renderer nehmen; sonst bleibt auch dort alles in Software. Ungetestet, weil die VM keine GPU hat. Das gehört zur Frage nach dem Zielgerät.

### Datei-Upload über die Dateien-Kachel – entschieden: C, cog patchen

**Wunsch** (deine Nachricht vom 6.12.): Datei-Upload in allen Web-Kacheln über unsere Dateien-Kachel. Die Auswahl liegt ganz über der Kachel; nach dem Bestätigen ist die Kachel wieder normal da, und die Seite hat die Dateien.

**Geprüft am 6.12. in der VM, nicht geraten**
- cog 0.18.5 behandelt die Dateiauswahl gar nicht: Weder cog noch seine Module kennen `run-file-chooser`. WPE WebKit 2.48.3 öffnet dann nichts und nutzt auch keinen System-Dialog (kein FileChooser-Portal in der Bibliothek). Die Schnittstelle selbst gibt es (`webkit_file_chooser_request_select_files`), ebenso `webkit_web_context_add_path_to_sandbox`.
- **Sicherheitslücke, wichtiger als der Upload:** WPE WebKit bekommt in Debian 13 keine Sicherheitsupdates. `debian-security-support` (Stand 2026-01-04) führt `wpewebkit` als „non-supported … generally unsupported from bookworm onwards“.
  - In trixie liegt weiter 2.48.3. WebKitGTK (dieselbe Engine) ist über trixie-security schon bei 2.54.3.
  - Die Annahme in 3g, die Engine bekomme über trixie ihre Sicherheitsupdates, stimmt also nicht.
  - Ein neueres WPE aus forky zöge glibc 2.43 und 37 weitere Pakete aus Testing nach. Das scheidet aus.
- WebKitGTK 6.0 mit Python (`python3-gi`, `gir1.2-webkit-6.0`, `gir1.2-gtk-4.0`): 86 neue Pakete, alle aus trixie bzw. trixie-security. Nichts zu kompilieren.
- cog selbst bauen: Die Quelle von 0.18.5 gibt es nur in forky (deb-src ist nur für trixie eingetragen). Möglich wäre es, aber dann ist cog ein eigenes Paket statt eines Debian-Pakets, und die Engine bliebe ohne Sicherheitsupdates.

**Deine Entscheidung (6.12.): C.** cog bleibt. Ein Patch von etwa 100 Zeilen C reicht die Dateiauswahl an den Daemon weiter, dazu kommt ein eigenes cog-Paket. Bewusst in Kauf genommen: Die Engine bleibt ohne Sicherheitsupdates (`docs/security.md`, Punkt 29). Vorschlag A (eigener Starter mit WebKitGTK) ist damit vom Tisch.

**Ablauf beim Upload**
- Die Seite fordert Dateien an, der Patch in cog meldet das dem Daemon.
- Der Daemon legt die Dateien-Seite im Modus „Auswählen“ genau über die Kachel, wie die Suche.
- Beim Bestätigen kopiert er die gewählten Dateien in einen Upload-Ordner der Kachel und gibt cog die Pfade. Der Ordner liegt auf tmpfs, und nur er ist für die Sandbox lesbar. Abbrechen bricht auch die Anfrage der Seite ab.
- Nur Dateien aus `~/Dateien`, Pfad-Prüfung wie in F6.

**Schritte für C** (jeder mit Tests, eigenem Commit und Meldung)
- **K1 – Quelle und Bau:** Quellpaket cog 0.18.5-1 aus forky in einer eigenen Wegwerf-VM (`build/vm-bau`, nicht im Produkt), Signatur mit `dscverify` gegen den Debian-Schlüsselring prüfen. Bauabhängigkeiten nur aus trixie; reicht das nicht, halte ich an. Zuerst ungepatcht bauen und prüfen, dass es sich wie das Debian-Paket verhält.
- **K2 – Patch:** cog behandelt `run-file-chooser`. Es meldet die Anfrage dem Daemon (Zeile in seiner Ausgabe, wie heute die Adresse, mit Kennung, Dateitypen und Mehrfachauswahl) und wartet auf die Antwort über einen eigenen Kanal vom Daemon: Pfade oder Abbruch. Pfade nimmt cog nur aus dem Upload-Ordner der Kachel. Den Ordner gibt cog beim Start mit `webkit_web_context_add_path_to_sandbox` nur lesend für die Sandbox frei. Der Patch liegt im Repo.
- **K3 – Probe:** Paket bauen (Version `0.18.5-1+onehumanity1`), in der Dev-VM installieren. Eine Upload-Testseite (Formular und FileReader) bekommt eine Datei. Prüfen: Die Sandbox liest die Kopie und sonst nichts außerhalb. **Danach halte ich an und berichte.**
- **K4 – Daemon und Dateien-Kachel:** Modus „Auswählen“, Überlagerung über die Kachel, Kopie in den Upload-Ordner, Abbrechen. Unit-Tests auch mit bösartigen Pfaden und Namen, VM-Test. **Erledigt am 11.12.** mit zwei Abweichungen (Teilbereich statt Überlagerung, harter Link statt Kopie), siehe 3w.
- **K5 – Paket ins System:** Wie das Gerät unser cog bekommt (im signierten OS-Paket statt aus Debian), Pin, `vm/install.sh`, `docs/packages.md`, `docs/security.md`. Für echte Geräte braucht es später auch amd64 (hängt am Zielgerät).
- **K6 – Abschluss:** Doku, alle Tests (Unit, VM, Profil user).

**Stand 6.12., 21:30: K1 bis K3 erledigt** (Branch `cog-dateiauswahl`, nicht auf main; danach halte ich wie geplant an)
- **K1:** Quelle `cog 0.18.5-1` aus forky in der Bau-VM (`cog/bauen.sh`), von apt gegen den signierten Index und mit `dscverify` gegen den Debian-Schlüsselring geprüft. Alle Bauabhängigkeiten kamen aus trixie (u. a. `libwpewebkit-2.0-dev` 2.48.3-1, `meson` 1.7.0-1). Ungepatcht gebaut: dieselben Abhängigkeiten und Dateien wie Debians `0.18.5-1+b1` (nur dessen Changelog des Binär-Neubaus fehlt). In der Dev-VM: Klicks 7 von 7, M4 77 von 78 (der eine Fehler: siehe unten, nicht cog).
- **K2:** `cog/patches/0001-dateiauswahl.patch`, nur `launcher/cog-launcher.c`, rund 300 Zeilen statt der geschätzten 100. **Abweichung vom Plan:** Anfrage und Antwort laufen beide über einen eigenen Socket (`--file-chooser-fd`, dazu `--file-chooser-dir`), nicht als Zeile auf stderr. Auf stderr schreibt auch der Web-Prozess mit der fremden Seite und könnte Anfragen vortäuschen, und lange Zeilen zerreißen dort. Protokoll und Regeln: `docs/webview.md`, „Dateiauswahl im eigenen cog“.
- **K3:** Paket `0.18.5-1+onehumanity1` in der Dev-VM, Probe `tests/vm/probe_dateiauswahl.py`: **40 von 40.** Die Upload-Seite liest die Kopie (FileReader) und schickt sie als Formular. Pfade außerhalb, Symlinks nach außen und zwei Pfade bei Einzelauswahl lehnt cog ab; die Seite bekommt dann einen Abbruch. Abbrechen, Mehrfachauswahl mit Dateitypen und ein geschlossener Kanal laufen richtig. Die Sandbox des Web-Prozesses sieht den Upload-Ordner nur lesend; `/home/one` und der Rest des Profils bleiben draußen, bis auf WebKits eigene Freigaben (nächster Punkt). Mit dem Paket ohne die neuen Optionen: Klicks 7 von 7, M4 78 von 78. Danach wieder Debians cog in der Dev-VM, Sitzung auf tty1 läuft.
- **Befund beim Testen, behoben:** WPE startet den Netzwerk-Prozess schon, bevor cog seine Optionen liest, und der erbte zuerst den Kanal (der Web-Prozess nie). cog setzt jetzt gleich beim Start close-on-exec für alle geerbten Deskriptoren ab 3. Danach hat nur cog den Kanal.
- **Nebenbefund, nicht vom Patch:** WebKit hängt den Cache-Ordner der Kachel (`XDG_CACHE_HOME`) les- und schreibbar in die Sandbox des Web-Prozesses, dazu `mediakeys`. Bei Web-Kacheln liegt dieser Ordner seit Schritt 6 je Website auf der Platte, darin auch WebKits Ordner `wpe`. Was die fremde Seite damit anfangen kann (z. B. am HTTP-Cache ihrer Website), habe ich nicht geprüft.
- **Nebenbefund:** `test_m4` erwartete noch die alte Regel der Suche (eine neue Kachel statt Ersetzen) und war deshalb rot, unabhängig von cog. Angepasst an die Regel vom 6.12.
- Noch offen aus K2: der Fix für den Stufenwechsel bei der Skalierung (siehe „Skalierung“ unten). Nicht angefangen.

**Stand 7.12.: K5 erledigt** (Branch `k5`, nicht auf main; K4 bleibt pausiert, K5 kam wegen der Vorschläge 2, 3 und 9 davor)
- **Wie das Gerät unser cog bekommt:** Das Paket kommt mit dem Programm, nicht aus einer Paketquelle. Im Repo steht nur seine Prüfsumme (`cog/paket.sha256`, `cog/bauen.sh summe` schreibt sie nach einem Neubau). `vm/pakete.sh` legt das Paket aus `build/cog/` mit der Prüfsumme bei, `vm/deploy.sh` und `vm/make-seed.sh` nehmen es mit. `vm/install.sh` prüft Prüfsumme, Paketname, Version und Architektur und installiert es über apt; die Abhängigkeiten (WPE WebKit usw.) kommen aus trixie. Schlägt das fehl, läuft der Rest von `install.sh` weiter, und es endet mit Fehler.
- **Pin:** Jedes cog aus Debian-Quellen hat Priorität -1 (`Pin: release o=Debian`, nach Herkunft statt nach Version), apt ersetzt unser cog also nie, auch nicht durch ein neueres aus einem trixie-Update (dann bauen wir neu).
- **forky ist weg:** keine Quelle, kein Pin, keine Paketliste mehr (92 MB). `install.sh` räumt das auf bestehenden Geräten auf.
- **Selbsttest** (Einstellungen): neue Zeile „Webview: unser cog, apt behält es“.
- **Tests:** `test_cog_paket` (Unit) 19 von 19. VM-Test `test_cog_paket` 19 von 19, mit Gegenprobe: Eine eigene Testquelle mit Herkunft Debian bietet cog 0.19.0-1 an; mit dem Pin bleibt unser cog, ohne ihn nähme apt das neuere. Die Testquelle liegt nur in einem Ordner unter `/tmp`, das System bleibt unberührt. Alle 50 VM-Tests mit `+onehumanity4` in der eigenen Test-VM: **50 von 50 grün, 1388 Prüfungen.**
- **Profil user (7.12. mittags):** `make vm-test-user` fand einen Fehler, den nur frische Geräte haben: Dort fehlte cog ganz, die Leiste erreichte den Daemon nie. `install.sh` stellte die Namensauflösung schon auf den Werbeblocker (dnsmasq) um, startete ihn aber erst am Ende; dazwischen lag die Installation von cog, und apt fand die Abhängigkeiten (WPE WebKit) nicht. Meine Test-VM hatte sie schon, deshalb fiel es dort nicht auf. Jetzt kommt cog vor der Umstellung. Danach grün: Selbsttest 20 von 20 bei beiden Starts, kein SSH, keine Anmeldung, die Einrichtung erscheint.
- **Noch offen:** Für echte Geräte braucht es amd64 (hängt am Zielgerät, Frage 3). Updates von cog über das signierte OS-Paket (K5b) sind nicht gebaut; bis dahin kommt ein neues cog nur mit einer neuen Installation oder `vm/deploy.sh`.

### Skalierung – damit es auf gängigen Bildschirmen gut aussieht (Wunsch vom 6.12., 19:25)

**Geprüft am 6.12. in der Dev-VM (3840 × 2160, Testseite zeigt `devicePixelRatio`), nicht geraten**
- Sways Skalierung (`output … scale`) wirkt, wenn sie gesetzt ist, bevor Leiste und Kacheln starten. Bei 2 und bei 1,5 sind Leiste und Kacheln scharf und haben die richtige Größe. cog zeichnet dann mit `devicePixelRatio` 2, bei 1,5 verkleinert Sway das Bild. Die Ebene zieht Sway hoch; sie ist dadurch etwas weicher.
- Umschalten im laufenden Betrieb: Von 1,5 auf 2 klappt es mit offener Kachel. Zwischen 1 und 2 nicht. Laufende cogs zeichnen dann doppelt so groß, oder Sway trennt sie mit dem Protokollfehler „Buffer size (951x1042) is not divisible by scale (2)“. Leiste und Kachel verschwinden. Neu gestartete cogs sind in Ordnung. Der Vermerk in `einstellungen.py` („cog/WPE, Shell und Ebene folgen einem Sway-scale nicht“) galt also nur für das Umschalten zur Laufzeit.
- `cog --device-scale` habe ich nicht weiter verfolgt: Sways Skalierung reicht, und dafür müssten Leiste, Abstände, Ebene und Zeiger alle selbst umrechnen.
- Sway meldet die Größe des Bildschirms in Millimetern nicht über IPC. Sie steht im EDID unter `/sys/class/drm/card*-<Ausgabe>/edid`. QEMU trägt dort eine Größe für 100 dpi ein.

**Umsetzung (Branch `skalierung`)**
- Einstellung „Größe“ im Bereich Darstellung: Automatisch (Standard), 100, 125, 150, 200 %.
- Automatisch: dpi aus Auflösung und EDID-Größe, geteilt durch 110, auf die nächste Stufe; ohne Größe 100 %. Beispiele: 24" Full HD 100 %, 27" 1440p 100 %, 27" 4K 150 %, 13" Full HD 150 %, 13" 2560 × 1600 200 %. In der VM bleibt es bei 100 %.
- Der Daemon setzt die Skalierung je Ausgabe, bevor er dort Leiste und Fenster startet (beim Start und beim Anstecken). Leiste, Abstände und Ebene rechnen weiter in Sways logischen Pixeln; daran ändert sich nichts.
- Ändern zur Laufzeit: sofort, wenn jede Ausgabe auf ihrer ganzen Stufe bleibt (100 % bleibt 100 %, über 100 % bleibt über 100 %). Sonst gilt es ab dem nächsten Start, und die Einstellungen bieten „Jetzt neu starten“ an.
- Später, im cog-Patch (K2): den Wechsel der Stufe in cog beheben (erst die Pufferskala setzen, dann den neuen Puffer). Danach geht jedes Umschalten sofort, auch wenn eine Kachel auf einen Bildschirm mit anderer Stufe wandert.
- Tests: EDID, Automatik und Stufen als reine Funktionen; Daemon mit Fake-Compositor; VM-Test mit 200 % nach Neustart der Sitzung und Wechsel auf 150 % im laufenden Betrieb.

**Stand 6.12., 20:50: umgesetzt und getestet (Branch `skalierung`, auf `main` zusammengeführt)**
- Wie geplant, dazu eine Regel für mehrere Bildschirme: Alle Ausgaben haben dieselbe ganze Stufe, weil Suche, Sperre und Ebene der aktiven Ausgabe folgen und Kacheln beim Trennen auf eine andere wandern. Beim Start gewinnt die größere Stufe: Laptop mit 200 % und ein Full-HD-Monitor ergeben für den Monitor 125 % statt 100 %. Ein angesteckter Bildschirm übernimmt die Stufe der laufenden (neben einem 100-%-Bildschirm also 100 %); die Einstellungen zeigen dann „Gilt nach dem Neustart“.
- Unit-Tests: 1455 grün auf Python 3.9 und 3.12, davon 42 neu (`tests/unit/test_anzeige.py`, `tests/unit/test_skalierung.py`).
- VM headless (`tests/vm/test_skalierung.py`, neu in `make vm-test`): 19 von 19. 200 % gilt erst nach dem Neustart; danach ist die Ausgabe 640 × 400 logisch, die Leiste liegt unten über die ganze Breite, die Kachel zeichnet mit `devicePixelRatio` 2. 150 % gilt sofort, die Kachel läuft weiter und folgt der neuen Größe. Zurück auf Automatik gilt wieder erst nach dem Neustart. M5 (zwei Ausgaben, Anstecken, Trennen): 26 von 26.
- VM tty1 (DRM): Der Daemon liest das EDID von `Virtual-1` (325 × 203 mm), die Automatik ergibt 100 %, Sway meldet 1,0.
- Screenshots: `artifacts/skalierung-200.png`, `artifacts/skalierung-150.png`, `artifacts/skalierung-einstellungen-neustart.png`, `artifacts/skalierung-einstellungen-150.png`.
- Grenzen: Wechselt die Auflösung im laufenden Betrieb (QEMU-Vollbild), bleibt die Größe bis zum nächsten Start. QEMU meldet im EDID immer etwa 100 dpi; für den 4K-Test in der VM also 200 % wählen. „Jetzt neu starten“ startet das Gerät neu (`energie.neustart`), nicht nur die Sitzung.
- **Ungetestet auf echter Hardware:** echte HiDPI-Bildschirme und EDIDs echter Monitore (die Tests nutzen nachgebaute EDIDs).

### Fehler aus deinem Test am 6.12. abends – behoben (Branch `fehler-anzeige`, Patch 0002 auf `cog-dateiauswahl`)

**Deine Meldung (6.12., 22 Uhr):** Webviews öffnen sich in der Mitte und fliegen auf ihr Feld. Neue Kacheln beenden sich nach zwei Sekunden selbst. Einmal stand nach einem Absturz etwas im Browser. Dazu Fragen zu Chromium, App-Store und Dateien. Ausgelöst hatte die Abstürze mein Neustart deiner Sitzung mit dem neuen Stand. Seitdem teste ich nur in einer eigenen VM (`build/vm-fehler`, ohne Fenster, mit niedriger Priorität) und fasse deine Anzeige-VM nicht an.

**1. Kacheln flogen von der Mitte an ihr Feld – behoben.**
- Ursache: Sway legt jedes neue Fenster schwebend in die Mitte (`for_window [all] floating enable`). Der Daemon verschob es erst danach. Dazwischen zeichnete Sway Bilder; bei 4K mit Software-Grafik sieht man das.
- Jetzt legt die Regel neue Fenster sofort unsichtbar in den Scratchpad. Der Daemon zeigt sie mit einem einzigen Befehl an ihrem Platz (`scratchpad show, floating enable, resize …, move …`). Sway wendet eine Befehlsliste als eine Transaktion an.
- Tests: 13 Unit-Tests (`tests/unit/test_compositor_sway.py`). Neuer VM-Test `tests/vm/test_neue_fenster.py`: Er liest beim Öffnen den Baum von Sway, so oft er kann. Auf main 2 Fehler (Kachel kurz bei −512, −448 in 2048 × 1536 sichtbar), mit der Änderung 6 von 6.

**2. Neue Kacheln beendeten sich nach zwei Sekunden – behoben.**
- Ursache: „Kachel beendet (Code -7)“ heißt SIGBUS. cog aus Debian legt seine Bildpuffer als Dateien in `/run` ab, im Profil der Kachel, weil es ohne `memfd_create` gebaut ist. Debian begrenzt `/run` auf 10 % des RAM (391 MB in der VM).
- Bei 4K und 125 % zeichnet cog doppelt so groß, und Sway verkleinert: 6144 × 3456 Pixel, drei Puffer, rund 250 MB je Kachel im Vollbild. Beim Öffnen der 4. Kachel war `/run` voll, und cog starb beim Schreiben in den Puffer.
- Abhilfe 1 (`fehler-anzeige`): `/run` bekommt 50 % des RAM (Zeile in `/etc/fstab`, sofort per remount). Der Selbsttest verlangt mindestens 40 %.
- Abhilfe 2 (`cog-dateiauswahl`, Patch 0002): Unser cog legt die Puffer per `memfd` im RAM an, nicht mehr in `/run`. Kommt mit K5 ins System.
- Geprüft in der 4K-VM mit 125 %: Debians cog und 10 %: zwei Kacheln mit SIGBUS beim Öffnen der 4. Debians cog und 50 %: kein SIGBUS bei 6 Kacheln. Unser cog und 10 %: `/run` bei 9 bis 14 MB, kein SIGBUS. Nach einem Neustart der VM: `/run` 1957 MB, Selbsttest 17 von 17.

**3. Bei Speichermangel beendete der Kernel Sway – behoben.**
- Mit 4 GB ging der RAM bei 4K und 125 % nach sechs bis acht Web-Kacheln aus. Dann wählte der OOM-Killer Sway (574 MB eingeblendete Puffer), und die ganze Sitzung startete neu.
- Jetzt bekommen Web-Kacheln `oom_score_adj` 500 (`cgexec.py`), alles andere bleibt bei 0. Geprüft mit 6 Web-Kacheln und Einstellungen: zwei Web-Kacheln beendet (Code -9), Sway und Daemon liefen weiter. `test_s2` prüft die Werte.
- Eine so beendete Kachel verschwindet ohne Meldung, wie jede abgestürzte Web-Kachel.

**4. Nebenbefund: Wechsel zwischen Test-Dienst und Sitzung – behoben.** Beide nutzen `RuntimeDirectory=onehumanity-os`. systemd löschte den Ordner, als der eine endete, während der andere schon startete („sway.conf: No such file or directory“, Neustart nach 2 s). Die Sitzung startet jetzt erst nach dem Ende des Test-Dienstes (`After=`). Geprüft: je dreimal hin und her, kein Fehlstart. Betrifft nur Tests.

**5. Die Absturzseite im Browser:** Wahrscheinlich dieselbe Ursache: Ein Prozess der Kachel starb, und WebKit zeigte seine Fehlerseite. Nicht nachgestellt.

**6. Nebenbefund aus dem Regressionslauf: Der Hinweis „Was ist neu?“ nahm der Kachel das Tippen weg – behoben.**
- Ursache: Seit Punkt 1 erscheint jedes Fenster erst im Scratchpad, auch der Hinweis. Sways `scratchpad show` gibt dem gezeigten Fenster immer den Fokus (`root_scratchpad_show` in Sway 1.10.1); die Regel `no_focus` gilt nur beim Erscheinen.
- Jetzt zeigt der Sway-Adapter Fenster ohne Fokus mit `move container to workspace current`: Sie liegen genauso oben, und Sway gibt den Fokus im selben Befehl an das vorher fokussierte Fenster zurück, ohne dieses anzuheben (anheben tut nur der Befehl `focus`). Die zwei Fokus-Ereignisse dazwischen sieht der Daemon nicht. Nachgelesen im Quelltext von Sway 1.10.1, geprüft in der VM.
- Tests: 11 Unit-Tests (`test_compositor_sway.py`). `test_hinweis` prüft zusätzlich, dass der Hinweis über der Kachel liegt.

**Regressionstests:** 44 VM-Tests in der eigenen VM, ohne die vier reinen Netz-Tests (u2, a4, Werbeblocker, Sprung) und m1. 42 grün. `e1` scheiterte an einem Fehler im Test selbst: Er suchte das Fenster einer Kachel mit einem regulären Ausdruck aus ihrer Adresse, und `?` und `.` darin passten nicht. `hinweis` scheiterte an Punkt 6. Beides behoben, danach grün.

**Offen, deine Entscheidung**
- **Größe „Automatisch“ auf 4K:** Auf deinem Bildschirm ergibt sie 125 %. cog kann keine Zwischenstufen; es zeichnet doppelt so groß, und Sway verkleinert. Bei 125 % sind das 2,56-mal so viele Pixel wie bei 100 % oder 200 %, also 2,56-mal so viel Puffer-Speicher (bei 150 %: 1,78-mal). Vorschlag: Automatisch wählt nur 100 % oder 200 %; 125 und 150 % gibt es nur von Hand.
- **Anzeige-VM mit 8 GB statt 4 GB:** Mehr Kacheln bei 4K, bevor der Kernel welche beendet. Dafür muss die VM neu starten.
- **Korrekturen in deine Anzeige-VM:** erst nach deinem OK (Merge nach main, Sitzung startet dabei neu).

## 3l. Wünsche vom 6.12. nachts – solide Basis, Leiste, Fenster, Dateien (Branch `fehler-anzeige`)

**Dein Auftrag (6.12., 22:50):** Erst die Basis: Alles soll flüssig laufen, ohne Ruckler und ohne komische Animationen. Die Leiste soll Sinn ergeben. Weitere Fenster in die bestehende Ansicht holen und verändern, am besten per Tastenkürzel. Dateien öffnen und zwischen Fenstern schieben; ein Standard-Öffner in den Einstellungen. Was ohne dich ging, habe ich entschieden und gebaut. Was eine Regel berührt oder viel umbaut, steht unten als Vorschlag.

### Erledigt (Unit-Tests grün, VM-Tests in der eigenen VM `build/vm-fehler`)

**Ruckler beim Öffnen einer Kachel**
- Befund aus Bildfolgen (grim, rund 20 Bilder/s, ganzer Bildschirm): Öffnete sich eine Kachel auf einem neuen Desktop, war der Bildschirm 0,3 bis 0,45 s schwarz. Der Daemon versteckte die alten Fenster sofort, das neue Fenster kam erst später.
- Jetzt bleibt der alte Desktop sichtbar, bis das Fenster der neuen Kachel da ist (höchstens 1,5 s). Dazu zeigt der Daemon erst die neuen Fenster und versteckt danach die alten: Sway führt die Befehle der Reihe nach aus und wartet beim Zeigen in neuer Größe auf das neu gezeichnete Fenster.
- Ein freies Feld, in dem eine Kachel lädt, behält seinen feinen Rand (ohne Plus), bis das Fenster erscheint. Vorher war dort ein schwarzes Loch.

**Leiste**
- Stern: zeigt, ob die Seite schon ein Favorit ist; ein zweiter Klick entfernt ihn (`favorit.umschalten`).
- Adressfeld mit fester Breite: Die Knöpfe rücken beim Wechsel der aktiven Kachel nicht mehr zur Seite. Zu lange Domains werden vorne gekürzt; das Ende bleibt sichtbar.
- Hover bleibt nicht mehr stehen, wenn die Maus die Leiste verlässt (Debians cog meldet das Verlassen nicht): Er endet nach einem Klick, beim Fokuswechsel und nach 4 s ohne Bewegung über der Leiste (7.12.). Mit unserem cog ab Patch 0004 endet er sofort beim Verlassen (Vorschlag 9).
- Tipps beim Zeigen (7.12.): cog zeigt keine Tooltips. Ruht der Zeiger 0,6 s auf einem Element, stehen Bedeutung und Kürzel im Suchfeld an Stelle der Adresse, etwa „Fenster · Super+N“, „Hälften · Super+Strg+2“, „Öffnen · Super+Shift+3“, „Sperren, Neustart, Aus“; bei Netz, Ton, Akku und Uhr der Zustand („LAN verbunden“, „Lautstärke 69 %“, „7. Dezember 2026“). Das Feld hat eine feste Breite, nichts rückt. Jeder Tipp passt hinein: Breiten in der VM gemessen (vorher endeten sieben mit „…“), ein Unit-Test schätzt die Breite aus den Breiten der Zeichen. Zum nächsten Element wechselt der Tipp sofort, auch über die Lücke zwischen zwei Knöpfen (vorher verschwand er dort und kam erst nach 0,6 s wieder; 7.12. nachts); mit der Tastatur (Super+Enter, Tab) erscheint er gleich. Ein Unit-Test prüft, dass jedes genannte Kürzel wirklich so belegt ist.
- Animation wie bei einem Dock: erst blendet aus, was wegfällt, dann gleiten die übrigen, dann blendet das Neue in die offene Lücke. Ein Feld, das breiter wird, zieht dabei auf und liegt nicht mehr unter dem Nachbarn.
- Neuer Knopf „+“: ein weiteres Fenster in dieser Ansicht.
- Die fünf Standard-Aufteilungen (Voll, Hälften, Drittel, Spalten, Viertel) stehen immer da. Vorher hingen sie von der Zahl der Kacheln ab, und die Leiste änderte bei jedem Öffnen und Schließen ihre Breite. Freie Felder zeigen ein Plus für ein weiteres Fenster.
- „Anpassen“ steht ebenso immer da (7.12.). Mit nur einem Feld ist der Knopf blass; sein Tipp sagt „Erst ab zwei Feldern“.
- Viele Desktops (7.12.): Mit 16 Desktops lief die Leiste über den Bildschirm hinaus (Aufteilungen, „+“ und Uhr übereinander, Ein/Aus nicht zu sehen). Jetzt bis 5 Desktops Symbol und Nummer, bis 9 nur die Nummer, darüber ‹ 4 / 16 › zum Blättern. In der VM mit 2, 6, 8 und 16 Desktops angesehen.

**Fenster per Tastatur**
- Super+N: neues Fenster in dieser Ansicht (ins freie Feld; ist keins frei, wächst die Aufteilung: Voll → Hälften → Spalten → Viertel, danach ein weiterer Desktop). Shift+Enter in der Suche ebenso.
- Super+F: aktives Fenster allein, noch einmal: vorige Aufteilung. Alt+Tab: Fokus reihum. Super+E: Dateien. Super+I: Einstellungen. Super+Strg+1 bis 5: die Standard-Aufteilungen (wie bisher).

**Dateien öffnen: die Ansicht (7.12.)**
- Bilder, Text und PDF öffnen sich in einer eigenen Kachel daneben, der „Ansicht“. Ist kein Feld frei, wächst die Aufteilung wie bei Super+N. Ist dieselbe Datei schon offen, kommt sie nur nach vorn.
- In Dateien: Knopf „Öffnen“, Enter oder Doppelklick. Eine schmale Dateien-Kachel zeigt danach wieder die Liste.
- In der Suche: Enter auf einem Bild, Text oder PDF öffnet die Ansicht gleich, nach der Regel vom 6.12. im Feld der aktiven Kachel (Shift+Enter: daneben). Andere Dateien zeigt weiter Dateien.
- Bild: eingepasst, ein Klick zeigt die Originalgröße. Text bis 1 MB in Schrift fester Breite. PDF bis 32 MB im eingebauten Betrachter von WebKit (Seiten, Zoom, Suche).
- Die Leiste zeigt „Datei · Name“. Die Ansicht kommt nicht in den Arbeitsraum und nicht in `zuletzt.json`; nach einem Neustart ist sie weg.
- Sicherheit: System-Kachel mit eigener Rolle `ansicht`. Sie liest nur die eine Datei ihrer zufälligen Kennung und darf keine Befehle. Ein Inhaltsfilter von WebKit lässt nur den Daemon zu: Ein Link in einer PDF führt nicht hinaus. Wie jede Kachel ohne Rechte (`--set-permissions=none`). Grenzen: `docs/security.md`, offener Punkt 30.
- Link in einer PDF (7.12. nachts): Sein Ziel öffnet sich in einer Web-Kachel daneben (geprüft wie jede Adresse) und hat den Fokus. Die Ansicht startet dafür neu und zeigt wieder ihre Datei, von der ersten Seite an. Vorher stand dort die englische Fehlerseite von cog („blocked by a content blocker“). Höchstens 4 Links je Minute und Ansicht, gegen eine Datei, die selbst immer wieder hinaus will.
- Tests: 30 Unit-Tests (`tests/unit/test_ansicht.py`), VM-Test `tests/vm/test_ansicht.py`, auch mit Gegenprobe für den Link (eine Web-Kachel folgt ihm; aus der Ansicht genau eine Anfrage, von der neuen Web-Kachel). Screenshots `artifacts/ansicht-*.png`.

**Dateien ziehen (7.12. nachts)**
- Eine Datei aus der Liste auf einen Ordner links ziehen: Sie liegt danach dort. Auf den Papierkorb: gelöscht, wie mit dem Knopf (wiederherstellbar). Keine Meldung; die Zeile verschwindet, die Zahl am Ordner wächst.
- Erst ab 6 px Weg wird aus dem Druck ein Zug: Ein Klick wählt weiter, ein Doppelklick öffnet. Beim Ziehen hängen Symbol und Name am Zeiger, das Ziel ist umrandet. Der eigene Ordner ist kein Ziel. Esc bricht ab.
- WPE kennt kein Ziehen und Ablegen von HTML; die Kachel zieht selbst mit Zeiger-Ereignissen und nutzt nur Befehle, die ihre Rolle schon hat (`datei.verschieben`, `datei.loeschen`).
- Tests: 6 Unit-Tests (`tests/unit/test_dateien_ziehen.py`), VM-Test `tests/vm/test_dateien_ziehen.py` (10 Prüfungen, mit Debians und mit unserem cog). Screenshots `artifacts/dateien-ziehen-*.png`.

**Startgröße (7.12. nachts)**
- Jede Kachel beginnt in der Größe ihres Feldes: Der Daemon gibt sie cog beim Start mit (`ONEHUMANITY_COG_START_WIDTH`/`…_HEIGHT`, mit Rahmen rundum 2 px weniger). Unser cog liest sie mit Patch 0003 (Paket `0.18.5-1+onehumanity3`, Branch `cog-dateiauswahl`), bevor er die Webview anlegt.
- In der eigenen VM mit unserem cog geprüft: Das erste Bild hat schon die Größe des Feldes, Sway muss beim Zeigen nicht warten, und eine Seite, die noch lädt, füllt ihr Feld weiß. Mit Debians cog stand dort 3 s lang ein Kasten von 1024 × 768 mittig im Feld (Seite, die langsam antwortet). Debians cog ignoriert die Variablen; alles andere bleibt gleich (VM-Tests grün mit beiden).
- Kommt ins System mit K5 (unser cog-Paket), deine Entscheidung.

**Erst zeigen, wenn die Seite gezeichnet hat (Vorschlag 10, 7.12., Branch `v10`, seit 7.12. mittags auf main)**
- Vorher geprüft, ob der Haken aus dem Vorschlag stimmt: Ein Fenster mit `opacity 0` bekommt von Sway weiter Bild-Takte (in der VM rund 58 Bilder/s, wie sichtbar); ein verstecktes (Scratchpad) bekommt keine. Unsichtbar im Feld zeichnet die Seite also weiter.
- Jede System-Kachel (Vorlage, Dateien, Einstellungen, Notizen, Rechner, App-Store, Inbox, Ansicht) meldet nach dem ersten Zeichnen mit Inhalt `POST /api/bereit` (`shell/bereit.js`, nach zwei `requestAnimationFrame`). Bis dahin liegt ihr Fenster unsichtbar in seinem Feld, auf einem neuen Desktop über dem alten; der alte bleibt so lange sichtbar. Meldet eine Seite nichts, wird ihr Fenster nach spätestens 1,5 s trotzdem sichtbar, mit einer Zeile im Log. Die Meldung ändert nur diesen Zeitpunkt; sie geht auch gesperrt und während der Einrichtung (`docs/api.md`).
- Web-Kacheln und Apps bleiben, wie sie sind: Sie können nicht melden, dort hilft die Startgröße (Patch 0003).
- Gemessen in der eigenen VM, Bildfolge mit rund 20 Bildern/s, neun Fälle über einer gelben Web-Kachel (alle System-Kacheln außer dem App-Store, der beim Öffnen GitHub fragt; die Ansicht mit Bild, Text und PDF): kein schwarzes Bild mehr; erst die alte Kachel, dann gleich die fertige Seite (das erste neue Bild gleicht dem 1,5 s späteren). Sichtbar nach 0,37 bis 0,41 s, Einstellungen nach 0,53 s. Bei der Ansicht teilt sich die Fläche sofort; bis zu ihrer Meldung (nach rund 0,4 s) zeigt ihr Feld die dunkle Fläche eines freien Feldes.
- Grenze: Bei einer PDF meldet die Ansicht, bevor WebKits Betrachter übernimmt; der baut die PDF danach selbst auf (erst dunkle Fläche, dann die Seite). Kein schwarzes Bild.
- Tests: `tests/unit/test_bereit.py` (15), VM-Test `tests/vm/test_bereit.py` (42 von 42). Alle VM-Tests mit Vorschlag 10 und unserem cog `+onehumanity4` in der eigenen VM (7.12. vormittags): **50 von 50 grün, 1430 Prüfungen**, dazu der Starttest m7 (15 von 15). Wie immer ohne m1 und die Tests, die echte Hosts erreichen. `make test` 1610 Unit-Tests.

**Datei aus Dateien auf eine andere Kachel ziehen (Vorschlag 5, 7.12., Branch `ablegen` auf `v10`, seit 7.12. mittags auf main)**
- Zieht man eine Datei aus der Dateien-Kachel hinaus, meldet die Seite dem Daemon die Lage des Zeigers. Er bestimmt das Ziel (`ablegen.py`), und die System-Ebene zieht einen Ring wie den Fokusrahmen um das Ziel, ein freies Feld wird zudem getönt. So lange fehlt der Fokusrahmen, der Ring zeigt also nur, wo die Datei hinfällt.
- Ziele: eine **Ansicht** (Bilder, Text, PDF: eine neue Ansicht zeigt die Datei an ihrer Stelle), ein **freies Feld** mit Plus (Ansicht dort) und **Notizen** (Textdatei bis 100000 Byte: ihr Text kommt an die Schreibmarke, als eigener Absatz, und wird gespeichert wie beim Tippen). Danach hat das Ziel den Fokus. Web-Kacheln, Apps und die übrigen System-Kacheln nehmen nichts an; Web-Seiten bekämen Dateien nur über K4.
- Dateien zieht jetzt auch in einer schmalen Kachel (ohne Seitenleiste); dort gibt es nur die Ziele außerhalb. Esc bricht ab. Meldet die Seite 3 s nichts (hängt, geschlossen), endet der Ring von selbst.
- Tests: `tests/unit/test_ablegen.py` (25), VM-Test `tests/vm/test_ablegen.py` mit dem virtuellen Zeiger (14 von 14), dazu 13 verwandte VM-Tests grün (Dateien, Ansicht, bereit, Notizen, Ebene, Suche, Klicks). `make test` 1635.

**Gemeinsame Zwischenablage (Vorschlag 2, 7.12., Branch `zwischenablage` auf `ablegen`, seit 7.12. mittags auf main)**
- Was man in einer Kachel kopiert, lässt sich in jeder anderen einfügen, auch in Leiste und System-Kacheln. cog-Patch 0005 (Paket `+onehumanity5`) verbindet das Pasteboard jeder Kachel mit der Auswahl von Sway: Kopieren wird sofort die Auswahl, die Kachel mit Fokus übernimmt sie. Nur reiner Text (UTF-8, höchstens 4 MiB); über 4 MiB fügt eine andere Kachel nichts ein statt eines älteren Textes. Seiten sehen die Zwischenablage weiter nur, wenn man einfügt.
- Dabei behoben, auch innerhalb einer Kachel: Umlaute, € und andere Zeichen über ASCII kamen falsch an (aus „ü“ wurde „Ã¼“, WebKit liest das Pasteboard als Latin-1); Strg+C und Strg+A gingen auf Seitentext außerhalb von Feldern nicht; eigener Text einer Seite beim Kopieren (`setData`) kam nicht an.
- Grenzen (`docs/webview.md`): Zwischen Kacheln nur Text, keine Formatierung. `clipboardData.getData()` einer Seite bleibt beim Einfügen leer (wie vorher in WPE): Editoren, die das Einfügen selbst übernehmen, bekommen keinen Text. Schließt man die Kachel, aus der der Text kam, bekommen neue Kacheln ihn nicht mehr.
- Tests: VM-Test `tests/vm/test_zwischenablage.py` (26 von 26): zwischen Kacheln und in derselben, HTML, Strg+A/Strg+C, 1 MB Text (2,7 s), 2000 Zeilen mit Umlauten, € und CJK (3,9 s), über 4 MiB, Lesen beim Laden und Klick abgelehnt, kein Absturz. Alle VM-Tests des ganzen Zweigs (K5, Vorschlag 10, Dateien ziehen, Zwischenablage) mit unserem cog `+onehumanity5` in der eigenen VM (7.12. mittags): **52 von 52 grün, 1470 Prüfungen**, dazu der Starttest m7. Wie immer ohne m1 und die Tests, die echte Hosts erreichen.

**Leiste als Ebene und Tastaturfokus (Vorschlag 8, 7.12., Branch `leiste-ebene` auf `zwischenablage`, seit 7.12. mittags auf main)**
- Die Leiste ist kein Fenster mehr, sondern eine Fläche von wlr-layer-shell (cog-Patch 0006, Paket `+onehumanity7`). Solche Flächen hält Sway nicht in seinen Transaktionen fest: Wartet Sway auf ein Fenster, das seine Größe ändert, zeichnet die Leiste weiter. Der Daemon startet sie als Ebene, sobald unser cog ab `+onehumanity6` installiert ist, sonst wie bisher als Fenster. Super+Enter gibt ihr die Tastatur; Esc, ein Klick auf eine Kachel und ein neues Fenster geben sie wieder ab (`docs/webview.md`, „Leiste als Ebene“).
- Gemessen mit derselben Bildfolge wie in der Nacht (als Fenster drei Läufe, `artifacts/leiste-fenster-*.png` und `leiste-ebene-*.png`): Wo Sway wartet, ändert sich die Leiste früher und spielt ihre Animation ganz ab. Aufteilung auf Hälften nach 0,10 statt 0,22 s, mit 20 statt 8 verschiedenen Bildern (als Fenster sprang sie mitten in die Animation); Super+Rechts nach 0,25 statt 0,38 s. Unverändert: Super+Tab und Super+Q, dort wartet Sway nicht. Korrigiert am 7.12.: Bei Tastenkürzeln stecken in diesen Zeiten rund 0,16 s Messaufbau vor dem Tastendruck (siehe „Tastenkürzel direkt“); die Unterschiede gelten. „Zurück zum ersten Desktop nach 0,04 s“ war die Uhr, die genau dann auf die nächste Minute sprang; der Desktop wechselte auch dort erst nach 0,26 s.
- Tastaturfokus (cog-Patch 0007): cog sagt WebKit jetzt, welche Kachel die Tastatur hat. Vorher hielt sich jede Seite für fokussiert: Schreibmarken in allen Fenstern zugleich, `focus` und `blur` kamen nie, der Fokusrahmen der Leiste blieb stehen. Jetzt hat höchstens eine Seite den Fokus; ohne Fokus bleibt eine Kachel sichtbar und zeichnet weiter.
- Folge, im Gesamtlauf gefunden und behoben: Zwei Handler, die bis dahin nie liefen, taten das Falsche. Die Suche nahm bei jedem `focus` dem Vorlagen- und dem Layout-Editor die Schreibmarke; der Store fragte bei jedem `focus` GitHub nach Updates (ohne Anmeldung gibt GitHub 60 Abfragen je Stunde). Jetzt setzt die Suche die Marke nur ohne offenen Editor, und der Store holt beim Fokus nur die bekannte Liste.
- Grenze: Ohne Tastatur-Gerät (nur Touch) meldet Wayland keiner Fläche die Tastatur; dann hat keine Seite den Fokus.
- Tests: VM-Tests `tests/vm/test_leiste_ebene.py` (27 von 27) und `tests/vm/test_fokus.py` (21 von 21). Gesamtlauf aller VM-Tests mit unserem cog `+onehumanity7` in der eigenen VM (7.12.): 55 Tests mit 1509 Prüfungen; e4, e5 und a6 fielen zuerst wegen der Folge oben, nach der Korrektur grün (a5, suche und fokus dazu noch einmal). Wie immer ohne m1 und die Tests, die echte Hosts erreichen. `make test` 1655.

**Standard-Öffner (Vorschlag 4, 7.12., Branch `oeffnen-mit` auf `leiste-ebene`, seit 7.12. mittags auf main)**
- Einstellungen → Dateien → „Öffnen mit“: je Typ (Bilder, PDF, Text, Audio, Video, Dokumente, Archive) die Ansicht (Standard für Bilder, PDF und Text) oder eine installierte App, die den Typ in ihrem Manifest nennt (`"oeffnet"`). Ohne passende App steht dort „Keine App installiert, die das öffnet“. Der Store sagt vor dem Installieren, welche Typen eine App öffnet.
- Deine offene Frage („dürfen Apps aus dem Store überhaupt Dateien bekommen?“) habe ich so entschieden: ja, aber nur, wenn du die App für den Typ selbst wählst, nie von selbst, auch nicht als einzige App für einen Typ (sie darf Daten an ihre Domains schicken). Und nur die Datei, die du dann öffnest.
- Öffnen aus Dateien oder der Suche: Die gewählte App startet daneben wie eine Ansicht, mit der Datei schon in ihrem Eingang (gemessen: nach 0,4 s gelesen). Ist sie offen, kommt ihre Kachel nach vorn und liest die neue Datei. Gibt es eine App für den Typ, aber keine gewählte, nennt die Meldung Einstellungen → Dateien.
- Statt einer Kopie ein harter Link auf die geöffnete Datei: sofort da, kein zusätzlicher Platz. Die App kann nur lesen, der Eingang geht mit ihrer Kachel. Für App-Autoren: `docs/app-paket.md`, „Dateien öffnen“; Schutz: `docs/security.md`. Dabei gehärtet: cog prüft Pfade nur als Text und folgt Symlinks; der ausgelieferte Ordner und jeder Eingang haben deshalb zufällige Namen, auch wenn ein Pfad mit „..“ cog gar nicht erreicht.
- Dabei behoben: Ein Ordner, der wie eine Datei heißt (z. B. `Ordner.png`), ließ das Lesen in Dateien abstürzen (500 statt 400).
- Grenzen: Eine offene App erfährt von einer neuen Datei über den Fokus. Ohne Tastatur (nur Touch) meldet Wayland keinen Fokus; dann sieht sie die Datei erst beim nächsten Start (hängt an Frage 3, Zielgerät). Löscht man das Original endgültig, solange die App offen ist, bleiben die Daten bis zum Schließen im Eingang.
- Tests: `tests/unit/test_oeffnen.py` (35), VM-Test `tests/vm/test_oeffnen.py` mit einer Test-App vom Testserver statt GitHub (32 von 32): ohne Wahl nichts an die App, mit Wahl Name, Größe und Bytes, harter Link, zufällige Namen, kein Pfad aus dem Eingang hinaus, zweite Datei beim Fokus, Eingang weg beim Schließen und beim Neustart, App entfernt: wieder die Ansicht. Screenshots `artifacts/oeffnen-*.png`. `make test` 1690.

**Tastenkürzel direkt (7.12., Branch `tasten-direkt` auf `oeffnen-mit`, seit 7.12. mittags auf main)**
- Kein Tastenkürzel startet mehr ein Programm. Bisher startete Sway für jedes per `exec` über `/bin/sh` einen eigenen `onectl` (Python), der erst die Befehlsliste holte und dann den Befehl über den Unix-Socket schickte. Jetzt ist jede Belegung ein `nop`, das Sway dem Daemon als IPC-Ereignis meldet, wie schon das Ziehen mit Alt. Der Daemon führt die Befehle der Reihe nach in einem eigenen Thread aus (höchstens 32 wartend), Fehler stehen im Journal. In der Sway-Konfiguration steht kein `exec` mehr. Ein `nop` als IPC-Befehl löst nichts aus, nur ein Tastendruck.
- Gemessen (7.12., eigene Test-VM): Von der Belegung in Sway bis zum neuen Zustand im Daemon Super+Tab 33 → 13 ms, Super+Q 44 → 12 ms (Median aus 12 bzw. 6 Tastendrücken). Vom Tastendruck bis zum ersten neuen Bild der Leiste (Bildfolge, je ein Lauf, ein Bild alle 16 ms): Super+Tab 82 bis 94 → 63 bis 68 ms, Super+Rechts 94 → 60 ms, Super+Q 98 → 69 ms.
- Im eigenen Gesamtlauf gefunden, bevor es auf main kam: Der erste Entwurf rief die Befehle direkt auf und ging dabei an den Prüfungen für Sperre und Einrichtung vorbei, die bis dahin `onectl` über den Socket durchlief. Super+Q hätte bei gesperrtem Gerät eine Kachel geschlossen. Jetzt nehmen Kürzel genau den Weg des Unix-Sockets (`Api.handle`). `test_sperre.py` und `test_einrichtung.py` drücken dazu echte Tasten; vorher prüften sie Kürzel nur über die CLI.
- Dabei korrigiert: der Befund „Super+Tab und Super+Q erst nach 0,26 s“ (Messaufbau, siehe Befunde) und eine Zeit bei Vorschlag 8, in die der Minutenwechsel der Uhr fiel. Die Auswertung lässt Uhr und Datum jetzt aus.
- Tests: Unit-Tests für die Sway-Konfiguration, das Ereignis und die Ausführung (Reihenfolge, Grenze, Fehler nur ins Journal, gesperrt und Einrichtung 423), `make test` 1699. VM-Tests `test_e1.py` (nur `nop`, keins per IPC), `test_e2.py` (kein `exec`), `test_sperre.py` und `test_einrichtung.py` (echte Tasten, 423). Gesamtlauf der ganzen Kette (K5 bis Tastenkürzel direkt, cog `+onehumanity7`) in der eigenen VM am 7.12. mittags: **55 von 55 VM-Tests grün, 1551 Prüfungen**, dazu der Starttest m7 (wie immer ohne m1 und die Tests, die echte Hosts erreichen). Mit dem Fix für Sperre und Einrichtung noch einmal sperre, einrichtung, e1, e2, fokus, e4, aufteilung und suche: 8 von 8, 332 Prüfungen; beide Messungen oben mit diesem Stand.

**Leiste mit Skalierung (7.12. nachmittags, auf main und in deiner Anzeige-VM)**
- Nach dem Merge fehlte in deiner Anzeige-VM (4K, Größe 150 %) die Leiste; Tastenkürzel gingen. Ursache in unserem cog-Patch 0006: Bei 150 und 200 % (für Wayland-Programme Stufe 2) erfuhr WebKit die Skalierung der Leiste nie, zeichnete mit 1x, und cog verwarf jedes Bild als falsch groß. Ohne Bild zeigte Sway die Fläche nie. Bei 100 % passten die Größen, deshalb waren alle Tests grün: `test_skalierung.py` prüfte nur die Lage der Leiste, und die rechnet der Test bei einer Ebene aus der Ausgabe.
- cog-Patch 0008, Paket `+onehumanity8`: Die Leiste meldet WebKit Größe und Skalierung ihrer Ausgabe, sobald die Ansicht steht (`docs/webview.md`, „Leiste mit Skalierung“). Der Daemon nimmt die Ebene erst ab `+onehumanity8`; mit älterem cog bleibt die Leiste ein Fenster.
- Tests: `test_skalierung.py` prüft die Leiste jetzt im Bild, bei 100, 200 und 150 % (Farben im Streifen der Leiste: ohne Bild 1, mit Leiste 400 bis 700; mit dem alten cog wäre die Prüfung gefallen, an den Bildern vom Mittag nachgerechnet). In der eigenen Test-VM mit `+onehumanity8` 19 VM-Tests rund um Leiste, Skalierung, Fokus, Sperre und Einrichtung, 545 Prüfungen, alle grün; `test_leiste_ebene.py` fiel zuerst an der eigenen Warnungsprüfung (die neue Meldung „Leiste: Skalierung“ sah aus wie eine Warnung), jetzt zählen nur Zeilen mit WARNING. Kein ganzer Gesamtlauf. `make test` 1699. Bilder: `artifacts/skalierung-200.png`, `artifacts/skalierung-150.png`.
- In deiner Anzeige-VM (3840 × 2160, 150 %) nach dem Merge angesehen, dort nicht getestet: Die Leiste ist da und scharf, ihr Log meldet „Leiste: Skalierung 2, 2560 x 52“ (`leiste-skalierung-150-anzeige.png`, Ausschnitt `leiste-skalierung-150-anzeige-leiste.png`).
- Dabei gesehen: Bei 200 % auf 1280 × 800 (640 Punkte breit) passt die Leiste nicht, siehe Befunde.

**Leiste neu: Adresse statt Suchfeld, Gruppen, schmale Bildschirme, Tipps als Blase, Ausblenden (7.12., Branch `leiste-neu`, seit 7.12. abends auf main; in deiner Anzeige-VM noch nicht, dort braucht es cog `+onehumanity9`)**
- Dein Wunsch: das Suchfeld vorne in der Leiste raus, Desktops und Aufteilungen klar trennen, ein Knopf, mit dem die Leiste verschwindet und erst wiederkommt, wenn der Zeiger länger am unteren Rand ruht, und die Leiste auf schmale Bildschirme anpassen.
- Suchfeld weg. Es tat zweierlei: Es zeigte die Domain der aktiven Seite (gegen Phishing) und die Tipps. Die Domain steht jetzt als schlichtes Element „Adresse“ in der Mitte, nur für Web-Kacheln und Apps, schreibgeschützt, `http` davor in Warnfarbe. Die Tipps stehen in einer Blase über der Leiste. Die Suche öffnen weiter Super allein, Super+Leertaste und „+“. Gespeicherte Einstellungen mit dem Element `suche` bleiben gültig, der Eintrag fällt weg.
- Gruppen: Desktops sind runde Nummern-Knöpfe (der aktive gefüllt), die Aufteilungen bleiben ein Block mit Symbolen. Ein feiner Strich trennt Desktops | Aufteilungen, „+“ und Anpassen | Adresse und Favoriten | System.
- Anheften (Stecknadel, rechts vor den Einstellungen; ein Schloss hätte man mit „Sperren“ verwechselt): Aus, so blendet sich die Leiste aus. Die Kacheln haben dann die ganze Höhe, die Leiste liegt über ihnen und gleitet weg, sobald der Zeiger sie verlässt. Sie kommt, wenn der Zeiger 0,6 s am unteren Rand ruht (am Rand entlangfahren holt sie nicht), mit Super+Enter und mit einer Meldung. Auch in Einstellungen → Leiste („Leiste automatisch ausblenden“). Standard: angeheftet.
- Dafür cog-Patch 0009, Paket `+onehumanity9`: Die Fläche der Leiste ist 40 px höher (Raum für die Blase, durchsichtig, lässt Klicks durch) und kann über die Fenster kommen, ohne die Tastatur zu nehmen; verborgen nimmt nur ein Streifen von 2 px am unteren Rand den Zeiger an (`docs/webview.md`, „Leiste: Raum für Tipps und Ausblenden“). Gesperrt und in der Einrichtung liegt sie immer unter dem Vorhang. Mit älterem cog gibt es weder Blase noch Ausblenden, sonst ändert sich nichts.
- Schmale Bildschirme: Passt die Leiste nicht, fallen in Stufen weg: Datum, Namen der Favoriten (nur Nummern), die übrigen Aufteilungen (die aktive öffnet eine Auswahl), die Nummern der Desktops (blättern ‹ 2/5 ›), „Aufteilung anpassen“, die Favoriten; die Adresse wird schmaler. Bei 640 Punkten (1280 × 800 bei 200 %) passt sie mit allem Wichtigen.
- Ein/Aus in der Form „breit“: Mit Adresse und Anheften reichte bei 1280 Punkten der freie Platz neben der rechten Gruppe nicht mehr, das Menü lag über der Gruppe. Jetzt gleitet die Mitte so weit wie nötig zur Seite, wie das Dock in der Form „schwebend“.
- Beim Testen gefunden: Nach einem Klick auf Anheften blieb die Leiste stehen, bis der Zeiger wiederkam. Die Leiste hängte bei jeder Änderung ihrer Einstellungen alle Elemente neu ein; WebKit vergisst dabei das Element unter dem Zeiger und meldet das Verlassen nicht, wenn der Zeiger gleich mit dem ersten Schritt draußen ist. Jetzt hängt sie nur um, was sich ändert, und sieht als Rückfallebene jede Sekunde nach, ob der Zeiger noch über ihr ist (für Knöpfe, die neu gezeichnet werden; `docs/webview.md`, „Befund“).
- Geprüft (7.12., Test-VM, cog `+onehumanity9`): 36 VM-Tests, die die Leiste berühren, alle grün, darunter neu `test_ausblenden`; `make test` mit 1723 Tests grün. Die Leiste bei 640 Punkten (200 % auf 1280 × 800) angesehen. Screenshots: `artifacts/leiste-neu-*.png`. Nach dem Merge auf main `make test` noch einmal: 1723 grün.

**Weitere Korrekturen:** Der Hinweis „Was ist neu?“ nimmt der Kachel nicht mehr die Tastatur. Kein Fokusrahmen über der offenen Suche. `make test` prüft auch die Syntax der Shell-Skripte.

**Leiste mit Maus und Tastatur ab dem Start (7.12. abends, cog-Patch 0010, Paket `+onehumanity10`, Branch `leiste-eingabe`, seit 8.12. auf main)**
- Behebt den Befund „Leiste reagiert in der echten Sitzung nicht“ (unten): cog meldet sich jetzt für den Sitz an, bevor es die Leiste anlegt (`docs/webview.md`, „Leiste: Zeiger und Tastatur ab dem Start“). Der Behelf (USB-Tablet ab- und wieder anmelden) ist damit nicht mehr nötig.
- Neuer VM-Test `test_leiste_geraete.py`: Zeiger und Tastatur sind da, bevor die Leiste startet; Klick und Tasten kommen an. Mit `+onehumanity9` fallen beide Prüfungen, mit `+10` und `+11` sind alle 9 grün. Dazu in der echten tty1-Sitzung der Test-VM geprüft, mit dem USB-Tablet und der USB-Tastatur von QEMU (Eingaben über QMP).

**Text mit der Maus markieren (7.12. abends, cog-Patch 0011, Paket `+onehumanity11`, Branch `leiste-eingabe`, seit 8.12. auf main)**
- Dein Befund: Text ließ sich nur mit Doppelklick markieren. Ursache: WPE WebKit ist ohne `ENABLE_DRAG_SUPPORT` gebaut, Debians cog verhält sich genauso. Jetzt markiert ein kleines Skript in cogs eigener Welt beim Ziehen, auch in Eingabefeldern und `textarea` (`docs/webview.md`, „Text mit der Maus markieren“; Abwägung in `docs/security.md`).
- Neuer VM-Test `test_markieren.py`: 14 von 14 grün. Dazu in der tty1-Sitzung mit dem USB-Tablet geprüft. Grenzen: Markierten Text ziehen und ablegen geht weiter nicht; Text von rechts nach links in Feldern ist ungeprüft.

**Farben der Apps in der Leiste (7.12. spät, dein Wunsch vom Abend, Branch `leiste-farben` auf `leiste-eingabe`, seit 8.12. auf main)**
- Unter jeder Desktop-Nummer ein Punkt je Fenster (höchstens vier) in der Farbe seiner App, Fenster ohne mitgelieferte App grau. Im gedrückten Symbol der Aufteilung hat jedes Feld die Farbe der App darin, solange der sichtbare Desktop diese Aufteilung hat und sie nicht gerade angepasst wird. Der Titel eines Desktops nennt die Apps.
- Buchstaben zeige ich nicht: In Punkten von 4 px und Feldern von 4 bis 9 px sind sie nicht lesbar; die Namen stehen im Titel.
- Welche App: System-Kacheln nach ihrer Art, Web-Apps über die Adresse (nur `https`, derselbe Host, ein Pfad unter dem der App, z. B. `cryptpad.fr/sheet/…` ist Tabelle). Wechselt eine Kachel die Seite, wechselt die Farbe mit. Installierte Apps aus dem Store haben ein eigenes Bild statt einer Farbe; ihre Punkte sind grau.
- Kontrast: Manche Farben aus dem Katalog sind dunkel (Dokument #2b579a) und auf der schwarzen Leiste kaum zu sehen. Für die Leiste mischt der Daemon sie in 5-%-Schritten mit Weiß (dunkle Leiste) bzw. Schwarz (helle Leiste), bis sie sich mit mindestens 3:1 (WCAG, Grafik) von jedem Grund abheben, auch vom gedrückten Knopf. Gelb bleibt Gelb, Dokument wird #7592bd (`apps.auf_der_leiste`, `docs/api.md`).
- Sicherheit: Die Farben kommen nur aus dem mitgelieferten Katalog. Die Leiste setzt sie nur über `style.setProperty` und nur, wenn sie wie `#rrggbb` aussehen; die CSP bleibt, wie sie ist.
- Tests: Unit-Tests für Zuordnung, Kontrast, die Gründe der Leiste und den Zustand, `make test` 1771. Neuer VM-Test `test_leiste_farben.py` (16 von 16): gelbes Feld neben einem weißen, Punkte unter 1 und 2, keine Farben im Symbol, solange ein anderer Desktop zu sehen ist, helle Leiste. Bilder `artifacts/leiste-farben-*.png`. In deiner Anzeige-VM (Full HD) am 7.12. um 23:14 angesehen, dort nicht getestet.
- Grenzen: Web-Apps nur in den Unit-Tests geprüft (die VM-Tests erreichen keine echten Hosts). Wikipedia, Rechner und Einstellungen haben im Katalog ein Grau; ihre Punkte sind nur etwas heller als die von Fenstern ohne App.

**Geprüft, alle drei zusammen (Branch `leiste-farben`, cog `+onehumanity11`):** Gesamtlauf in der Test-VM am 7.12. ab 23:20, ohne deine Anzeige-VM: alle VM-Tests außer m1 und den Netz-Tests (u2, a4, werbeblocker, sprung), dazu m7. 59 von 61 grün; rot waren g2 und u3, beide danach einzeln grün:
- g2 suchte den linken Rand der Leiste über das erste weiße Pixel. Das war das Feld der aktiven Aufteilung, und das hat seit den Farben die Farbe der App. Jetzt nimmt der Test die erste Stelle, die sich vom Grund abhebt: 39 von 39.
- u3: Einmal fehlte die Marke „sauber“, als Sitzung und Einstellungs-Dienst zusammen angehalten wurden (Zeitfrage; die geteilte VM lief daneben). Einzeln wiederholt: 31 von 31. Eine zweite Wiederholung direkt danach scheiterte an der Startsperre von systemd für den Starter („Start request repeated too quickly“), nicht am Code.
- aufteilung „Griff an der neuen Stelle“ fiel unter Last schon vorher ab und zu (1 von 3, auch ohne die Farben). Der Test schaut jetzt während des Ziehens mehrmals nach: 3 von 3.

**Leiste klarer (8.12. nachts, dein Feedback vom 7.12. spät, Branch `leiste-klar` auf `leiste-farben`, seit 8.12. auf main)**
- Dein Feedback: Manche Anzeigen unten ergeben keinen Sinn, die Knöpfe dürfen breiter sein, die Farben schon vor der Wahl zeigen, das Aktive deutlicher markieren und ein anderer Effekt beim Zeigen. Du warst weg und wolltest, dass ich selbst entscheide; das habe ich so entschieden:
- Weg aus der Leiste im Standard (in Einstellungen › Leiste lässt sich alles wieder einschalten; gespeicherte eigene Einstellungen bleiben, wie sie sind):
  - „Aufteilung anpassen“: selten gebraucht und ohne Erklärung kaum zu verstehen. Geht weiter mit Super+R und über die Suche.
  - „Anheften“: eine Einstellung, kein Werkzeug. Der Schalter steht in Einstellungen › Leiste.
  - Das Netz-Symbol bei Kabel mit Verbindung: Der Normalfall braucht kein Symbol. Es erscheint bei WLAN (mit Empfang) und ohne Verbindung.
  - Der Stern (Favorit merken) nur noch bei einer Web-Seite; vorher stand er blass auch bei Notizen oder Dateien und sagte nichts.
- Vor der Adresse steht ein Schloss wie im Browser; bei `http` bleibt es bei der Warnfarbe ohne Schloss.
- Breiter: Aufteilungen 42 statt 30 px, ihre Symbole 24 × 14 statt 18 × 12; Desktop-Nummern mindestens 30 px; Systemknöpfe 36 statt 32 px; 6 statt 4 px Abstand.
- Aktiv: Die gewählte Aufteilung trägt einen Ring in der Akzentfarbe (2 px; vorher war sie nur etwas heller). Zeigen: ein feiner Ring um den Knopf, und seine Felder werden kräftig; bei den Desktop-Nummern ein Ring.
- Vorschau: Jede Aufteilung zeigt schon vor dem Klick, welche App in welches Feld käme (Farbe der App, Fenster ohne App grau, freie Felder blass). Der Daemon rechnet das mit derselben Regel wie der Wechsel (`layout.felder_vorschau`, `outputs[].vorschau` in `docs/api.md`). Zeigt der sichtbare Desktop nur ein Fenster (Rest der Aufteilung), zeigt das Symbol der aktiven Aufteilung, was auf ihrem Desktop liegt.
- Tests: `make test` 1775 grün (neu: Vorschau je Aufteilung, Standard der Leiste). `test_leiste_farben` neu geschrieben: Es misst die Mitte jedes Feldes in allen Symbolen und vergleicht mit dem Zustand, dazu Ring, Zeigen, Punkte und helle Leiste (24 Prüfungen). Die Tests mit Maßen der Leiste angepasst (tipps, ausblenden, leiste_geraete, g1). In der Test-VM grün: leiste_farben, tipps, ausblenden, leiste_geraete, g1, leiste_ebene, skalierung, design, leer, fokus, e1, s1, aufteilung, m4, klick, suche, hinweis, g2 und u3. Bilder: `artifacts/leiste-klar-*.png`.
- Nicht in deiner Anzeige-VM (dafür frage ich dich).

**Datei-Manager neu (8.12. nachts, dein Feedback vom 7.12. spät, Branch `dateien-neu` auf `leiste-klar`, seit 8.12. auf main)**
- Dein Feedback: Der Datei-Manager fühlt sich komisch an und kann nicht, was wir brauchen. Selbst entschieden, mit Gründen:
- Ordner in Ordnern (bis 8 Ebenen) statt einer Ebene unter „Dateien“: Ohne Unterordner lässt sich nichts ordnen. Eingang bleibt fest wie bisher und steht im Baum oben.
- Aufbau wie bei bekannten Datei-Managern (Finder, GNOME Dateien, Explorer), damit man nichts neu lernen muss: links Orte (Zuletzt, Dateien, Papierkorb) und der Ordnerbaum; oben Zurück und Vor, der Pfad zum Anklicken, die Suche über alle Dateien und Liste oder Symbole; darunter die Aktionen zur Auswahl als Knöpfe mit Wort (unter 760 px nur Symbole); rechts die Vorschau (ab 900 px, darunter Schnellansicht mit der Leertaste); unter 640 px klappt die Seitenleiste ein. Start bei „Dateien“, Ordner zuerst, dann nach Namen; Spalten zum Sortieren.
- Bedienen wie gewohnt: Mehrfachauswahl mit Strg und Umschalt (Klick und Pfeiltasten), Strg+A; Kontextmenü (rechte Taste) für Zeilen, freie Fläche und Ordner im Baum; Umbenennen in der Zeile (F2, die Endung bleibt); neuer Ordner (Strg+Umschalt+N); Ausschneiden, Kopieren, Einfügen, Duplizieren (Strg+X, C, V, D); „Kopieren nach …“ und „Verschieben nach …“ mit Ordnerauswahl; Ziehen auf Ordner, Pfad und Papierkorb (mit Strg: kopieren); Papierkorb mit Wiederherstellen, endgültig löschen und leeren, beides nur nach Rückfrage, in der „Abbrechen“ den Fokus hat.
- Keine Erfolgsmeldungen (wie besprochen): Der Zielordner leuchtet kurz auf, wenn etwas dort ankommt. Meldungen nur bei Fehlern, die man beheben kann (Name vergeben, Ordner zu tief, zu viele Dateien, kein Platz).
- Daemon: Befehle für Ordner (anlegen, umbenennen, verschieben, kopieren, in den Papierkorb) und zum Kopieren von Dateien; Kopien erst unter verstecktem Namen, höchstens 2000 Dateien und 64 MB Reserve; der Papierkorb nimmt auch Ordner (`docs/api.md`, `docs/security.md`).
- Zwei Befunde in cog beim VM-Test:
  - cog gab Strg, Umschalt und Alt nie mit Mausklicks weiter, nur die Maustasten: Strg+Klick und Umschalt+Klick kamen in keiner Seite an, auch nicht in Web-Seiten. Neuer Patch 0012, Paket `+onehumanity12` (`docs/webview.md`, „Zusatztasten bei Mausklicks“; Bau in der Bau-VM, 3 Minuten).
  - cog fängt Alt+Pfeil links und rechts ab und geht im Verlauf der Seite; die Seite sieht die Tasten nie. Der Datei-Manager führt Zurück und Vor deshalb im Verlauf der Seite, dann wirken die Tasten (ohne Patch).
- Grenzen: Aus der Kachel hinaus zieht man nur eine Datei (wie bisher). Bildchen in der Symbolansicht nur für Bilder bis 2 MB, höchstens 48 je Ordner (sonst wird der Ordner langsam). Ausschneiden und Einfügen nur innerhalb der Kachel. Nur Deutsch, wie die Kachel bisher.
- Tests: `make test` 1800 grün (neu: Ordnerpfade und Tiefe, die neuen Befehle, Kopien und ihre Grenzen, die Seite ruft nur Befehle ihrer Rolle, endgültig löschen und leeren nur nach Rückfrage). In der Test-VM mit `+onehumanity12`: neu `test_dateien_neu` (21 Prüfungen: Ordner öffnen, Alt+Pfeil zurück, Umschalt+Klick, Strg+Klick, Entf, Strg+C und Strg+V, F2, neuer Ordner, Ordner ziehen, Kontextmenü, Wiederherstellen, Leeren mit Rückfrage, Suche, schmal), angepasst `dateien_ziehen` (10), `f6` (30); dazu fokus, markieren, klick und ziehen grün. `ablegen` (14), `ansicht` (44) und `oeffnen` (32) waren noch mit `+onehumanity11` und vor dem Umbau von Zurück und Vor grün; sie laufen im Gesamtlauf wieder mit. Bilder: `artifacts/dateien-neu-*.png`.
- Die Test-Sitzung (headless) hat ohne virtuelle Tastatur keine, dann hat keine Kachel den Fokus und die Auswahl bleibt blass. Die Dateien-Tests halten jetzt eine wie `test_fokus` (`lib.tastatur_halten`).
- Die Ordnerauswahl von „Kopieren nach …“ und Ziehen mit gedrückter Strg-Taste waren hier nur in der Vorschau am Mac angesehen; seit dem Abschluss-Gesamtlauf in der VM geprüft (`test_dateien_kopieren`, unten), dabei einen Fehler behoben.
- Nicht in deiner Anzeige-VM.

**App-Store sucht in ganz GitHub (8.12. nachts, dein Feedback vom 7.12. spät, Branch `store-github` auf `dateien-neu`, seit 8.12. auf main)**
- Dein Feedback: Der Store sollte allgemein auf GitHub suchen; er fand nur Repos mit dem Topic. Selbst entschieden, mit Gründen:
- Mit Suchwörtern sucht der Store jetzt in allen öffentlichen Repos (ohne archivierte). Ohne Suchwörter zeigt er weiter die Apps für One Humanity (Topic `onehumanity-app`): Eine Startseite mit beliebigen Repos hilft niemandem.
- Jeder Treffer ist eins von drei Dingen, und die Karte zeigt, was man damit tun kann:
  - **App** (Topic): installieren wie bisher. Apps stehen vorn (auch installierte ohne Topic); in einer gemischten Liste tragen sie die Marke „App für One Humanity“.
  - **Webseite** (das Repo nennt eine Homepage oder hat GitHub Pages): „Öffnen“ startet sie als Web-Kachel daneben, der Store bleibt offen. Die Karte zeigt die Adresse.
  - **Projekt** (nur Code): nur „Auf GitHub“. Den Knopf haben alle Karten: Er öffnet die Seite des Repos als Web-Kachel, so lässt sich vor dem Installieren auch der Code ansehen.
- Installieren lässt sich weiter nur, was die Regeln für App-Pakete erfüllt (Release mit `onehumanity-app.zip`, Prüfsumme, Manifest). Ein beliebiges Repo ist Quellcode. Daraus etwas zu bauen oder zu starten hieße, fremden Code ungeprüft auszuführen. Ein Repo ohne Topic lässt sich wie bisher über die Repo-Adresse prüfen und installieren („unbekannte Quelle“).
- Release und Manifest prüft die Suche nur bei Apps, den ersten fünf. Jeden Treffer zu prüfen kostete bis zu 40 Abfragen je Suche, und ohne Anmeldung erlaubt GitHub 60 je Stunde. Für die Suche selbst gilt ein eigenes Limit (10 je Minute); die Seite wartet beim Tippen jetzt 0,8 statt 0,5 s.
- Webseiten öffnet nur der Daemon (`store.web_oeffnen`), und nur eine Adresse, die er selbst zu diesem Repo gezeigt hat (höchstens eine Stunde her). Als Webseite gilt nur `https` mit einem Namen im Netz: keine IP-Adressen, keine lokalen Namen (`.local`, `.lan`, `.test` und ähnliche), nur Port 443. Sonst ist das Repo ein Projekt. Eine `http`-Homepage biete ich nicht an: Die Leiste zeigt `http` als unsicher, und ein Knopf im Store soll nichts Unsicheres öffnen. Die Webseite läuft wie jede Web-Kachel (Netzsperre, Sandbox, keine Berechtigungen); der Daemon erreicht keinen neuen Host (`docs/security.md`).
- Grenzen: Homepages mit Umlauten im Namen (z. B. `bücher.de`) gelten als Projekt. Höchstens 20 Treffer, ohne Blättern. Repos ohne Topic, die doch ein App-Paket haben, erkennt die Suche nicht als App, erst die Repo-Adresse.
- Tests: `make test` 1807 grün auf Python 3.9 und 3.12 (neu: Suche in ganz GitHub, Art und Webseite der Treffer, abgelehnte Homepages, Webseite nur wie gezeigt und nur die letzte, höchstens 200 gemerkt, Rolle der Store-Kachel). Der Testserver der VM-Tests sucht jetzt nach Wörtern und kennt Webseiten und Projekte. In der Test-VM mit `+onehumanity12` grün: `test_a3` (33: Suche, Apps zuerst, ohne Suchwörter nur Apps, Webseite aus Homepage und Pages, IP-Adresse als Projekt, `store.web_oeffnen` nur für Gezeigtes), `test_a5` (26, neu: „notiz“ suchen, mit Tab zu „Öffnen“, Enter öffnet die Webseite als Web-Kachel, der Store bleibt), `test_a6` (21). Bilder: `artifacts/store-github-*.png`.
- Am Mac in einer Vorschau angesehen (echte Store-Klasse gegen den Testserver), breit und mit Repo-Adresse. Nicht gegen das echte GitHub geprüft, um dein Kontingent zu schonen. Nicht in deiner Anzeige-VM.

**Mitgelieferte Apps im App-Store (8.12. vormittags, dein Feedback „ich finde im App-Store noch nichts“, Branch `store-mitgeliefert`, seit 8.12. auf main)**
- Befund: Ohne Suchwörter zeigt der Store nur Repos mit dem Topic `onehumanity-app`. Davon gibt es auf GitHub noch keins, also blieb die Startseite leer.
- Jetzt steht über den Treffern von GitHub der Abschnitt „Mitgeliefert“ mit den Apps aus dem eigenen Katalog (`apps.py`): Notizen, Dokument, Tabelle, Präsentation, Aufgaben, Whiteboard, Diagramm, Karten, Wikipedia, Rechner und Dateien. Einstellungen, App-Store und Inbox fehlen: Sie sind Teile des Systems, keine Apps zum Aussuchen.
- Mit Suchwörtern zeigt der Abschnitt nur Apps, zu denen jedes Wort passt (Titel, Stichwörter, Beschreibung; Wertung wie in der zentralen Suche, „excel“ findet Tabelle). Passt keine, fallen beide Überschriften weg und die Liste sieht aus wie vorher. Eine einzelne Repo-Adresse zeigt weiter nur dieses Repo.
- Jede Karte sagt, ob die App auf dem Gerät läuft (ohne Netz) oder eine Web-App ist (mit Host, z. B. `cryptpad.fr`), dazu den Hinweis aus dem Katalog. „Öffnen“ startet sie wie die Startseite (`app.oeffnen`). Installieren gibt es hier nicht: Die Apps sind schon da.
- Neuer Befehl `store.mitgeliefert`: liest nur den festen Katalog, fragt nicht GitHub, kostet also kein Kontingent und geht auch ohne Netz. Die Store-Kachel darf ihn, die Such-Seite nicht (`docs/api.md`, `docs/security.md`, `docs/apps.md`).
- Grenze: Titel und Beschreibungen des Katalogs gibt es nur auf Deutsch (wie im Raster der zentralen Suche). Überschriften und Knöpfe sind übersetzt.
- Tests: `make test` 1817 grün auf Python 3.9 und 3.12 (neu: Liste ohne Systemteile, Felder, Suchwörter, Befehl ohne GitHub, Rolle der Store-Kachel). In der gemeinsamen Dev-VM (2222) mit `+onehumanity12` grün: `test_a5` (27, neu: Startseite mit „Mitgeliefert“, „Öffnen“ auf „Notizen“ startet die eigene App ohne neue Suche bei GitHub), `test_a3` (33), `test_a6` (21), `test_u7b` (26). Bilder: `artifacts/store-mitgeliefert-*.png`.
- Am Mac in einer Vorschau angesehen (echter Daemon-Code gegen den Testserver): Startseite, Suche, Tastatur, englische Texte. Nicht gegen das echte GitHub geprüft. Nicht in deiner Anzeige-VM.

**Neu laden mit F5 oder Strg+R (8.12. nachts, beim Testen des Stores gefunden, Branch `neu-laden` auf `store-github`, seit 8.12. auf main)**
- Befund: cog lädt eine Seite mit F5 oder Strg+R neu, und zwar ohne das Fragment der Adresse. Darin stand das Token, und jede Seite des Daemons nimmt es beim Start aus der Adresse. Danach lehnte der Daemon jede Abfrage der Seite ab (401). In der Test-VM nachgestellt:
  - Die Einstellungen blieben leer („Verbindung: Token fehlt oder ist falsch“).
  - Der Sperrbildschirm verlor sein Passwortfeld. Mit der Tastatur ließ er sich nicht mehr entsperren, nur über die CLI, am Gerät also gar nicht mehr.
  - Die Leiste zeigte nur noch „Kein Token – Leiste nur vom Daemon aus startbar“.
  - Die Suche blieb schwarz.

  Es reichte ein versehentlicher Druck auf F5, während die Seite die Tastatur hatte.
- Behoben: `shell/neuladen.js` steht als erstes Skript in jeder Seite des Daemons (13 Seiten). Es merkt sich das Fragment im `sessionStorage` der Seite und setzt es nach dem Neuladen wieder in die Adresse, bevor die anderen Skripte es lesen. Neu laden geht damit auf jeder Seite wie in einem Browser.
- Selbst entschieden, mit Gründen:
  - F5 und Strg+R in cog abzuschalten hätte das Neuladen auch in Web-Kacheln genommen und einen weiteren Patch gebraucht.
  - Das Token in der Adresse zu lassen hieße, es überall zu zeigen, wo die Adresse erscheint.
  - `sessionStorage` gehört nur zu dieser Seite in diesem Prozess und ist mit dem Prozess weg. Lesen können es nur Skripte des Daemon-Origins, also eigener Code (`docs/security.md`, `docs/webview.md`).
- Tests:
  - `make test` 1810 grün auf Python 3.9 und 3.12. Neu: Jede Seite lädt `neuladen.js` als erstes, vor `bereit.js`; das Skript tut nichts anderes.
  - In der Test-VM neu `test_neuladen`, 17 von 17. Jede Prüfung besteht nur, wenn die Seite wirklich neu geladen hat und danach ihr Token hat:
    - Leiste: Der Fokus steht wieder vorn.
    - Suche: Das Feld ist leer.
    - Notizen mit F5 und mit Strg+R: Die letzte Notiz ist wieder offen.
    - Sperrbildschirm: Das Feld ist leer, das Passwort entsperrt.
    - Kein 401 im Journal; das gemerkte Fragment steht in keiner Datei.
  - Gegenprobe ohne Wirkung von `neuladen.js`: 10 von 17 scheitern, darunter alle vier.
  - Dazu grün: bereit (42), sperre (62), suche (33), leiste_geraete (9), g2 (39). In `bereit` lag ein Bildvergleich der Einstellungen einmal knapp unter der Schwelle (86 statt 90 %); in den Läufen davor und danach lag er bei 95 bis 100 %.
  - Bilder: `artifacts/neuladen-*.png`, die Gegenprobe in `artifacts/neuladen-gegenprobe-*.png`.
- Nicht in deiner Anzeige-VM.

**Abschluss-Gesamtlauf der Kette (8.12. nachts, Branch `neu-laden`, cog `+onehumanity12`, seit 8.12. auf main)**
- Alle VM-Tests außer m1 und den Netz-Tests (u2, a4, werbeblocker, sprung), dazu m7; deine Anzeige-VM war aus. 61 von 63 ganz grün; 1754 Prüfungen bestanden, 2 rot. Beide sind jetzt behoben:
  - `neuladen` (16 von 17): Nach F5 blieb die Leiste in der engsten Stufe (nur Sterne, ohne Uhr). Ursache: Sie maß ihre Breite, bevor WebKit ihr Stylesheet angewendet hatte, und das Stylesheet allein löste kein neues Einpassen aus (`docs/webview.md`, „Zweiter Befund“). Jetzt misst sie erst mit Stylesheet und passt sich neu ein, sobald es ankommt. Probe: nach `test_sperre` zehnmal F5, vorher 1 und 3 von 10 falsch, jetzt 0 von 30 (drei Runden). Danach `test_neuladen` 17 von 17 und die Tests der Leiste grün (leiste_farben, leiste_geraete, leiste_ebene, tipps, ausblenden, skalierung, g1).
  - `bereit` (41 von 42): Das erste Bild der Einstellungen glich dem Bild 1,5 s später nur zu 86 % (Schwelle 90). Eine Probe (15-mal die Einstellungen öffnen wie im Test, Bilder festgehalten) zeigte zwei Ursachen:
    - Die Seite meldete „bereit“, sobald ihre Werte gezeichnet waren, auch wenn noch kein Bereich zu sehen war. Werte und Bereich kommen mit eigenen Abfragen, in keiner festen Reihenfolge. Das erste Bild zeigte dann nur die Liste links.
    - In den übrigen Fällen stand der Bereich schon da, aber mit hellen Knöpfen, blassem Text und einer Meldung, die gerade ausblendete. Das passt zu Übergängen (`transition`) vom Grundstil des Browsers zum eigenen Stil, wie wenn die Seite vor ihren Stylesheets schon einmal ohne sie berechnet wurde (wie bei der Leiste oben).

    Behoben: Die Einstellungen melden erst mit Werten und Bereich. `bereit.js` meldet für alle System-Seiten erst, wenn ihre Stylesheets gelten, und beendet Übergänge, die dann noch laufen. Probe vorher 3 von 15 unter 90 % (83 bis 86 %), mit der ersten Korrektur allein 2 von 15, mit beiden 0 von 20 (96 bis 100 %). `test_bereit` danach zweimal 42 von 42, alle System-Seiten nach 0,36 bis 0,41 s sichtbar. Dazu grün: a3 (Store), u6b (Inbox), s0, s1, s2, ansicht, f6, g2. u6b brach zuerst ab, weil es in meiner Liste direkt nach a3 lief, und a3 hält den Dienst am Ende an; einzeln 14 von 14.
- Neu geprüft, was bisher nur in der Vorschau am Mac lief: `test_dateien_kopieren` (Ordnerauswahl von „Kopieren nach …“ mit Esc und Enter, Ziehen mit und ohne Strg). Der erste Lauf fand einen Fehler: Enter in der Ordnerauswahl kopierte und öffnete die Datei zusätzlich in einer Ansicht daneben, denn dasselbe Enter ging nach dem Schließen des Dialogs an die Liste. „Verschieben nach …“ nutzt denselben Dialog und hatte denselben Fehler (nur im Code gesehen, in der VM geprüft ist „Kopieren nach …“). Behoben, der Test prüft jetzt auch „nichts geöffnet“: 8 von 8, dazu dateien_neu, dateien_ziehen, f6 und ablegen grün.
- `make test` 1813 grün auf Python 3.9 und 3.12 (neu: Leiste misst erst mit Stylesheet, „bereit“ erst mit Stylesheets und ohne laufende Übergänge, Einstellungen erst mit Bereich, Enter in der Ordnerauswahl).
- Zweiter Gesamtlauf mit allen Korrekturen (8.12., 03:17 bis 03:49, Test-VM vorher neu gestartet, dieselbe Auswahl und neu `dateien_kopieren`): **63 von 63 VM-Tests und m7 grün, 1764 Prüfungen, keine rot.**
- Bilder: `artifacts/neuladen-0-leiste-vorher.png` und `neuladen-1-leiste.png` (Leiste nach F5 wieder ganz), `artifacts/dateien-kopieren-*.png`, die Probe der Einstellungen vierfach vergrößert in `artifacts/bereit-einstellungen-*.png` (1: ohne Bereich, 2: Übergänge, 3: fertig).
- Seit 8.12. morgens auf main: die ganze Kette von `leiste-eingabe` bis `neu-laden` (22 Commits, Fast-Forward). Danach `make test` auf main noch einmal: 1813 grün (Python 3.9). In deiner Anzeige-VM noch nicht, dort braucht es cog `+onehumanity12`.

### Befunde, noch offen
- **Leiste reagiert in der echten Sitzung nicht auf Klicks (gemeldet 7.12. abends in der Anzeige-VM).** Ursache in unserem cog-Patch 0006: `oh_leiste_anlegen()` wartet zweimal auf den Compositor (`wl_display_roundtrip`), bevor cog sich für die Meldungen des Seats anmeldet (`init_input`). Sway meldet „Zeiger und Tastatur da“ genau dazwischen; cog verwirft die Meldung (`WAYLAND_DEBUG`: „discarded wl_seat.capabilities(3)“) und holt nie Zeiger oder Tastatur. In den VM-Tests (headless, beim Start ohne Eingabegeräte) kommt die Meldung noch einmal, sobald der Test sein virtuelles Gerät anlegt; deshalb waren sie grün. Betrifft jedes echte Gerät (Maus und Tastatur sind beim Start da) und beide Pakete (`+onehumanity8` und `+9`). Nachgestellt in der Test-VM: Klick über das USB-Tablet (QMP) auf die Leiste ohne Wirkung, auf ein Plus-Feld der Ebene geht er. Behelf bis zum neuen Paket: das USB-Tablet in der VM kurz ab- und wieder anmelden (`authorized` 0/1), dann bekommt die Leiste Zeiger und Tastatur (Test-VM: Klicks wirken; in deiner Anzeige-VM um 20:40 angewendet; gilt bis zum nächsten Neustart der Sitzung). Lösung: den Seat vor den Roundtrips anmelden (neuer Patch, Paket `+onehumanity10`) und ein VM-Test in der tty1-Sitzung mit Gerät beim Start. **Mit Patch 0010 behoben** (Branch `leiste-eingabe`, seit 8.12. auf main, siehe oben).
- **Uhrzeit in der Einrichtung einmal falsch (gesehen 7.12. abends, frische VM im Profil user).** Auf dem Bild von `make vm-test-user` (zweiter Start, `artifacts/e2-user-profil.png`) stand neben „Zeitzone Berlin“ 05:47, richtig war 19:27. Beim ersten Start ging die Uhr der VM richtig (cloud-init: 18:27 UTC); bei einem dritten Start mit derselben Platte zeigte die Einrichtung 19:29, auch richtig (`artifacts/e2-user-profil-3-start.png`). Die Seite rechnet nur `new Date()` in die Zone um; die Zeit selbst setzt beim Start die RTC der UEFI-Firmware (`rtc-efi`), danach NTP. Ursache unbekannt, einmal gesehen, nicht nachgestellt. Mit H2 hat es nichts zu tun (H2 ändert an der Uhrzeit nichts). Nächster Schritt: im Profil user die Systemzeit beim Start auf der seriellen Konsole ausgeben und mehrere Starts vergleichen.
- **Leiste auf schmalen Bildschirmen zu voll (gesehen 7.12.).** Seit den Änderungen der Nacht zum 7.12. (alle fünf Aufteilungen, Adressfeld mit fester Breite, Knopf „+“) braucht die Leiste rund 780 Punkte. Darunter überlappen ihre Knöpfe, rechts ist Ein/Aus abgeschnitten; gesehen bei 200 % auf 1280 × 800 (640 Punkte). Bei 150 % (853 Punkte) passt sie knapp, in deiner Anzeige-VM (2560 Punkte) reichlich. Vorschlag: unter etwa 800 Punkten zuerst das Datum weglassen, dann die Aufteilungen auf die aktive mit Menü zusammenlegen. **Mit „Leiste neu“ behoben** (seit 7.12. abends auf main, siehe oben): Stufen bis 640 Punkte.
- **Die Leiste steht bis zu 200 ms still, wenn sich die Größe eines Fensters ändert.** Sway wendet Befehle als Transaktion an. Ändert eine die Größe eines Fensters, wartet Sway bis zu 200 ms auf dessen neues Bild. So lange zeigt es von allen schwebenden Fenstern des Desktops das alte Bild, auch von der Leiste. Mehr CPU-Anteil für Leiste und Sway (`cpu.weight`) half nicht. Beim Öffnen behebt das die Startgröße (Patch 0003, mit K5). Beim Wechsel der Aufteilung, beim Schließen und Verschieben: **mit Vorschlag 8 behoben** (Leiste als Ebene, Branch `leiste-ebene`, gemessen 7.12., siehe oben).
- **Super+Tab und Super+Q „erst nach 0,26 s“: zum größten Teil Messaufbau (korrigiert 7.12.).** Die Bildfolge setzt ihre Marke vor dem Aufruf von wtype, und der Test-Helfer `tasten()` tippt vorweg eine Umschalttaste und wartet 150 ms (gegen verlorene erste Tasten in der VM). Von der Marke bis zum Tastendruck vergehen so 156 bis 176 ms. Vom Tastendruck bis zum neuen Bild der Leiste waren es 82 bis 98 ms, davon 20 bis 30 ms für den Start von `onectl`. **Mit „Tastenkürzel direkt“ behoben** (Branch `tasten-direkt`, siehe oben): 60 bis 69 ms.
- **Schwarzes Fenster beim Öffnen in ein freies Feld: mit Patch 0003 behoben (gemessen 7.12. nachts).** Bildfolge mit rund 20 Bildern/s, beide cog-Versionen: Mit Debians cog steht das neue Fenster etwa 0,15 s schwarz mit Fokusrahmen im Feld, bevor die Seite kommt; mit unserem cog erscheint es gleich mit der Seite. Kommt mit K5.
- **Einstellungen auf einem neuen Desktop: 0,1 bis 0,15 s alles schwarz** (gemessen 7.12. nachts mit beiden cog-Versionen, Super+I). Der Daemon wechselte den Desktop, sobald das Fenster da war; die Seite zeichnet aber erst, wenn ihre Daten da sind. **Mit Vorschlag 10 behoben** (Branch `v10`, siehe oben): Gemessen für alle System-Kacheln außer dem App-Store: kein schwarzes Bild mehr.
- **Zwischenablage nur innerhalb einer Kachel: mit Patch 0005 behoben (Vorschlag 2, Branch `zwischenablage`).** Geprüft: In Kachel A kopiert, in A eingefügt geht; in B kommt nichts an. Jede Kachel ist ein eigenes cog, und WPE hält die Zwischenablage im Prozess. Für Fenster, die miteinander arbeiten, ist das die größte Lücke.
- **cog meldet keine gedrückte Taste:** `e.buttons` ist in jeder Seite immer 0, auch beim Drücken und Ziehen (`button_modifier` vergleicht die schon umgerechnete Tastennummer mit `BTN_LEFT`). Seiten, die beim Ziehen darauf achten (Malen, Regler, Karten), reagieren nicht; das Ziehen in Dateien prüft es deshalb nicht. Behoben mit Patch 0004 (Vorschlag 9, mit K5).
- **PDF in WPE:** Den Betrachter gibt es nur, wenn die PDF die ganze Seite ist; in einem iframe oder embed bleibt sie leer. Deshalb lädt die Ansicht die PDF als ganze Seite (blob).

### Ungetestet
- Alt+Tab auf dem Mac (QEMU fängt die Tastenkombination womöglich ab; in der VM per wtype geprüft).
- Tipps (Blase) und Ausblenden der Leiste mit einer echten Maus und auf einem Touch-Bildschirm (in der VM mit einem virtuellen Zeiger geprüft, `tests/vm/test_tipps.py`, `tests/vm/test_ausblenden.py`; ohne ruhenden Zeiger kommt die ausgeblendete Leiste nur mit Super+Enter). Der Klick auf „+“ ist inzwischen per Mausklick geprüft: Er öffnet die Suche für ein neues Fenster.
- Patch 0004 mit einer echten Maus und mit Skalierung über 100 % (geprüft mit virtuellem Zeiger, 1280 × 800, 100 %).
- Leiste als Ebene und Tastaturfokus (Patches 0006 bis 0008) mit echter Tastatur und Maus am Gerät (geprüft in der Test-Sitzung, headless, mit virtueller Tastatur und virtuellem Zeiger; die Skalierung dort bei 100, 150 und 200 %; in deiner Anzeige-VM bei 150 % nur angesehen). Seit 7.12. abends auch in der tty1-Sitzung der Test-VM mit USB-Tablet und USB-Tastatur von QEMU geprüft (Patch 0010).
- Tastenkürzel direkt mit echter Tastatur und in der tty1-Sitzung (geprüft in der Test-Sitzung, headless, mit virtueller Tastatur).
- Die Tipps für Bluetooth, Akku und Inbox: nur die Breite per Unit-Test geprüft, nicht angesehen (die VM hat weder Bluetooth noch Akku). Die englischen Tipps sind in der VM angesehen (7.12. nachts): alle passen.
- Die Ansicht in 4K und mit großen Dateien (erlaubt: Bilder bis 16 MB, PDF bis 32 MB; geprüft mit kleinen Dateien).

### Vorschläge, deine Entscheidung
1. **Merge nach main und in deine Anzeige-VM: erledigt (7.12. morgens).** Branch `fehler-anzeige`, alle Tests grün: Abschlusslauf am 7.12. gegen 4 Uhr in der eigenen VM mit Debians cog, 49 VM-Tests mit 1381 Prüfungen (ohne m1 und die Tests, die echte Hosts erreichen; F3 nach einem Testfix wiederholt), `make test` 1587 Unit-Tests. Deine Sitzung startet dabei einmal neu.
2. **Gemeinsame Zwischenablage: auf main und in deiner Anzeige-VM (7.12. mittags).** Du hast zugestimmt. cog-Patch 0005 im Paket `+onehumanity5`; Ergebnis und Grenzen siehe „Erledigt“.
3. **Startgröße: mit K5 im System, auf main und in deiner Anzeige-VM (7.12. mittags).** Patch 0003 im cog-Paket (seit 7.12. nachmittags `+onehumanity8` mit den Patches 0001 bis 0008), Daemon-Seite auf `fehler-anzeige` (siehe oben). Behebt den Kasten beim Laden und den Stillstand der Leiste beim Öffnen.
4. **Standard-Öffner: auf main und in deiner Anzeige-VM (7.12. mittags).** Du hast zugestimmt. Einstellungen → Dateien → „Öffnen mit“ je Typ; eine App bekommt eine Datei nur, wenn du sie dafür wählst. Statt einer Kopie ein harter Link, den die App nur lesen kann. Ergebnis und Grenzen siehe „Erledigt“.
5. **Dateien zwischen Fenstern schieben.** Ziehen von einem Fenster ins andere kann WPE nicht: Jede Kachel ist ein eigener Prozess, und WPE kennt kein Ziehen über Prozessgrenzen. Wege:
   - Upload in Web-Seiten über die Dateien-Kachel: K4 (pausiert).
   - Ziehen innerhalb von Dateien auf einen Ordner: gebaut (7.12., siehe oben), ohne Patch.
   - Ziehen aus Dateien auf eine andere Kachel, die der Daemon auswertet: **auf main und in deiner Anzeige-VM (7.12. mittags)**, siehe „Erledigt“. Ziele: Ansicht, Notizen, freies Feld.
6. **Ansicht als Web-Kachel** (`onedatei:` über den Verzeichnis-Handler wie bei Apps): stärker getrennt (Web-cgroup, keine Seite des Daemons), und Links in PDFs öffneten wie im Browser. Braucht eine zweite Ausnahme in der Regel „Kacheln nur http:/https:“. Vorschlag: so lassen, wie es ist.
7. **Leisten-Entwurf** (Canvas vom 6.12.): wartet auf deine Rückmeldung; ich habe ihn nicht umgesetzt.
8. **Leiste als Ebene (wlr-layer-shell): auf main und in deiner Anzeige-VM (7.12. mittags); dort fehlte sie bei 150 % bis zum Fix mit Patch 0008 (7.12. nachmittags, auf main, dort jetzt zu sehen).** Du hast zugestimmt. cog-Patch 0006 (Leiste als Ebene) und 0007 (Tastaturfokus) im Paket `+onehumanity7`, 0008 (Skalierung) in `+onehumanity8`. Die Leiste läuft weiter, während Sway auf ein Fenster wartet; Messung, Folgen des Tastaturfokus und Tests siehe „Erledigt“.
9. **cog-Patch „Zeiger“: mit K5 im System, auf main und in deiner Anzeige-VM (7.12. mittags).** Patch 0004 im cog-Paket (`docs/webview.md`). Das Verlassen geht an WebKit: Hover endet sofort, in Seiten wie in der Leiste (dort nach 0,06 s statt nach 4 s Ruhe). Dazu der Befund oben: Beim Ziehen stimmt `e.buttons` jetzt (1 statt 0). In der eigenen VM mit beiden cog-Versionen geprüft: Probe-Seite, 7 VM-Tests mit unserem cog (132 Prüfungen); `test_tipps` prüft je nach installiertem cog die Ruhezeit oder das sofortige Ende. Mit Debians cog ändert sich nichts.
10. **Erst wechseln, wenn die Seite gezeichnet hat: auf main und in deiner Anzeige-VM (7.12. mittags).** Du hast zugestimmt. Der vermutete Haken trifft nicht zu: Unsichtbare Fenster (`opacity 0`) bekommen weiter Bild-Takte. Ergebnis siehe „Erledigt“.
11. **Tastenkürzel direkt: auf main und in deiner Anzeige-VM (7.12. mittags).** Aus dem Befund zu Super+Tab, selbst entschieden. Sway meldet Kürzel dem Daemon, statt je einen `onectl` zu starten: 20 bis 30 ms schneller, kein Prozess je Tastendruck. Ergebnis siehe „Erledigt“.

## 3m. Deine Rückmeldung vom 8.12. abends – Leiste mit Fenstern, Suche in der Kachel, Größe ohne Neustart (Branch `wuensche-8-12`)

Stand 9.12.: auf main per Fast-Forward („nur mergen“, `make test` 2101 grün, 3 übersprungen); in deiner Anzeige-VM noch nicht. **Gesamtlauf aller VM-Tests auf main** (9.12., 8:15–8:50, Test-VM ohne Bildschirm, cog `+onehumanity13`, Anzeige-VM aus): **68 von 68 grün, 1977 Prüfungen**, darunter der echte Neustart (h3_neustart) und der Gerätestart (m7). Wie immer ohne m1 und ohne die Tests, die echte Hosts erreichen (u2, a4, werbeblocker, sprung). Der Mac lagerte dabei 3,4 bis 4,4 GB aus (die geteilte Dev-VM lief mit).

**Deine Punkte (8.12., 21:45):** App-Store zeigt nichts; Größe der Fenster ändern braucht einen Neustart; Fenster lassen sich nicht umsortieren; die Leiste ergibt keinen Sinn; die Texte, die unten auftauchen, verwirren; ab dem vierten Fenster erscheint die Suche (Super) in der Mitte statt im Fenster.

**Befund aus dem Journal deiner Anzeige-VM (alter Stand 0.1.0, ohne H6 und 3i):** Du hast die Größe auf 150 % gestellt, die Einstellungen boten „Neu starten“ an, das Gerät startete neu (20:35). Danach beendete der Kernel 5 bis 15 s nach dem Start drei Seitenprozesse (`WPEWebProcess`, 730, 570 und 230 MB) wegen Speichermangel: 4 GB für drei CryptPad-Kacheln, Google, Dateien und Einstellungen bei 150 % (cog zeichnet dann doppelt so fein, also viermal so viele Bildpunkte, und die VM rechnet ohne Grafikkarte). Eine Kachel ohne Seitenprozess zeigt die englische Seite „Crash!“ von cog. Den App-Store hast du um 20:36:53 geöffnet; bis zum Ende 50 s später steht im Journal nichts Weiteres von ihm. Mit main zeigt er bei 150 % sofort die mitgelieferten Apps (in der Test-VM fotografiert); dein alter Stand hatte sie noch nicht und fragte nur GitHub.

**Entscheidungen (selbst getroffen, wie besprochen):**
1. **Die Leiste zeigt deine Fenster.** Jede Kachel des Bildschirms steht als Knopf mit Farbe und Namen darin (App-Name, bei Webseiten die Domain, bei Dateien der Dateiname), in der Reihenfolge der Felder; Desktops sind Gruppen. Klick: nach vorn. Ziehen auf ein anderes Fenster: beide tauschen die Plätze (auch über Desktops). × schließt. Damit fallen die Desktop-Nummern und das Adressfeld weg; die Domain der aktiven Web-Kachel steht in ihrem Knopf (Schutz vor Täuschung bleibt: nur die Domain, als Text). Beides lässt sich in Einstellungen › Leiste wieder einschalten.
2. **Aufteilungen in einem Knopf.** Statt fünf Symbolen nur die aktive mit kleinem Pfeil; ein Klick zeigt alle darüber, dazu „Anpassen“.
3. **Keine Texte mehr in der Leiste:** keine Tipps beim Zeigen, keine Hinweise beim Öffnen einer App, keine Bestätigungen. Nur noch Fehler, die du beheben kannst.
4. **Suche immer im aktiven Fenster,** auch in kleinen Feldern; die Suche passt sich an (kleinere Abstände, weniger Zeilen, kein Fuß). Nur unter 260 × 200 Punkten nimmt sie den ganzen Bildschirm.
5. **Größe sofort, ohne Gerätestart:** Wechselt die ganze Stufe (100 % ↔ über 100 %), startet der Daemon alle Webviews neu (Leiste, Suche, Kacheln) statt des Geräts. Seiten laden dabei neu, wie nach F5; die Einstellungen bleiben bei „Darstellung“. Später besser per cog-Patch (ohne Neuladen), siehe 3k.

**Umgesetzt:** alle fünf Entscheidungen. Die Leiste hat jetzt standardmäßig links die Fensterliste, „+“ und den Knopf der Aufteilungen; Desktops, Anpassen, Adresse und Anheften sind aus (Einstellungen › Leiste schaltet sie wieder ein). „Anpassen“ steht im Menü der Aufteilungen. Dazu vier Fehler, die beim Prüfen auffielen (Befunde 1, 2, 6 und 7; 6 mit cog-Patch 0013, Paket `+onehumanity13`).

**Geprüft (9.12., Test-VM ohne Bildschirm, 1280 × 800 mit 100 % und Full HD mit 150 %):** `make test` 2101 Tests grün (3 übersprungen). Mit cog `+onehumanity13` 26 VM-Tests mit 685 Prüfungen, alle grün: skalierung, cog_paket, suche, leiste_ebene, bereit, hinweis, fenster, neue_fenster, klick, fokus, leiste_farben, leiste_fenster, ausblenden, g1, g2, sperre, markieren, startgroesse, aufteilung, oeffnen, m5, ziehen, leer, neuladen, leiste_geraete, zwischenablage. Nach dem Raster (Befund 7) noch einmal suche, oeffnen, neue_fenster, aufteilung, skalierung und e4: 170 Prüfungen grün. Kein ganzer Gesamtlauf. Den ganzen Gesamtlauf gab es danach auf main (Stand oben). Bilder in `artifacts/812-*.png` (Haupt-Checkout), u. a. `812-zeigen-fullhd-150-suche-viertel.png` (Suche im vierten Viertel bei 150 %), `812-leiste-fenster-liste.png`, `-menue.png`, `-getauscht.png` (Leiste), `812-skalierung-einstellungen-150.png` (Größe ohne Gerätestart). Nicht geprüft: die Anzeige-VM mit diesem Stand, echte Hardware, mehrere Bildschirme mit verschiedener Stufe.

**Befunde:**
1. **Fokus nach einem Klick in die Leiste (behoben):** Öffnete man danach eine System-Kachel, die auf einen neuen Desktop kam (z. B. Dateien bei zwei vollen Hälften), blieb der alte Desktop vorn. Die Leiste hält nach einem Klick als Ebene die Tastatur; legt Sway das neue Fenster in den Scratchpad, gibt es sie ab und fokussiert das vorige Fenster. Der Daemon nahm das als Wahl. Jetzt ändert Sways Fokus die Wahl nicht, solange der Wechsel zum Desktop der neuen Kachel auf ihre Seite wartet (höchstens 1,5 s), und die Tastatur geht an sie zurück. In der Test-VM mit Sways Ereignissen nachgestellt, vorher und nachher.
2. **Ausgeblendete Leiste blieb nach einer Wahl im Menü stehen (behoben):** Die Leiste baute Knopf und Einträge neu; WebKit vergaß das Element unter dem Zeiger, und `:hover` blieb hängen (siehe `docs/webview.md`, Nachtrag 8.12.). Jetzt bleiben die Knöpfe dieselben Elemente, Symbole nehmen keinen Zeiger an.
3. **Speicher:** 4 GB reichen für drei CryptPad-Kacheln bei 150 % nicht (der Kernel beendet Seitenprozesse). Vorschlag: Anzeige-VM mit 6 GB (deine Entscheidung, offen). Eine Kachel ohne Seitenprozess zeigte cogs englische Seite „Crash!“. **Umgesetzt (9.12., Branch `offen-3m`, selbst entschieden, cog `+onehumanity14`):** Fenster zeigen jetzt eine eigene Seite „Seite beendet“ in den Farben der System-Seiten und in der Sprache der Oberfläche; ihr Knopf „Neu laden“ ist vorausgewählt (Enter genügt) und lädt wie F5. Leiste, Suche, Sperre, Einrichtung und Hinweis beenden dabei ihr cog, und der Daemon startet sie neu; gesperrt bleibt gesperrt. Vorher hätten auch sie „Crash!“ gezeigt, statt neu zu starten (aus dem Code, nicht nachgestellt). Einzelheiten: `docs/webview.md`, „Absturz des Seitenprozesses“. `test_absturz` beendet die Seitenprozesse mit SIGKILL wie der Kernel: 60 von 60 (Fenster deutsch und englisch, eine Adresse mit Fragment; Notizen speichern nach dem Neuladen wieder, ihr Token ist also da; Leiste, Suche und Sperre starten neu). Bilder: `artifacts/absturz-kachel.png`, `absturz-kachel-en.png`, `absturz-kachel-neu.png`, `absturz-notizen-neu.png`, `absturz-sperre.png`. Im Bild fehlt der Fokusrahmen um den Knopf (Enter wirkt trotzdem). Nicht geprüft: echter Speichermangel, App-Kacheln (`oneapp:`), die Ansicht mit ihrem Inhaltsfilter, mehrere Abstürze hintereinander. **Nebenbei gesehen:** cogs Seite bei Ladefehlern (englisch, „Page load error“, auch „TLS Error“) setzt die Adresse ungeprüft in den Knopf „Try again“ ein. Bei einer präparierten Adresse kann ein Klick darauf Skript ausführen, aber nur in der leeren Fehlerseite ohne Daten einer Website. **Umgesetzt (9.12., Branch `ladefehler` auf `offen-3m`, selbst entschieden, cog `+onehumanity15`):** eigene Seiten wie bei „Seite beendet“, ohne Adresse: „Seite nicht erreichbar“ und „Keine sichere Verbindung“ (TLS), beide mit „Erneut versuchen“. Will WebKit ein Ziel nur nicht zeigen (Download, `mailto:`, vom Inhaltsfilter gesperrter Link einer App), bleibt die Seite jetzt stehen, samt Zustand; vorher ersetzte cog sie durch seine Fehlerseite. Öffnet eine Kachel direkt einen Download: „Lässt sich hier nicht öffnen“. Die Ansicht sah das Ziel eines PDF-Links bisher nur an cogs Fehlerseite; jetzt nennt cog es in einer eigenen Zeile, die der Daemon nur bei Ansichten liest (aufgefallen an `test_ansicht`, behoben). Einzelheiten: `docs/webview.md`, „Ladefehler“. `test_ladefehler` 57 von 57 (nicht erreichbar deutsch und englisch mit „Erneut versuchen“, TLS mit Wegwerf-Zertifikat, Download, `mailto:`), `test_a2` 72, `test_ansicht` 44, `test_absturz` 60, `make test` 2113 grün. Bilder: `artifacts/ladefehler-nicht-erreichbar.png`, `-en.png`, `ladefehler-tls.png`, `ladefehler-download.png`. Grenze: Ein Klick auf einen Download tut jetzt sichtbar nichts (Downloads gibt es mit cog nicht). Nicht geprüft: echtes Netz (DNS, Zeitüberschreitung), Ladefehler von Seiten des Daemons. Möglich später: Nach einem PDF-Link müsste die Ansicht mit unserem cog nicht mehr neu starten (sie zeigt ihre Datei ja noch); so gelassen, weil es mit beiden cog-Versionen gleich bleibt.
4. **Hinweise der Apps** (`state.meldung`, z. B. „Ohne CryptPad-Konto nach dem Schließen nicht mehr auffindbar“) zeigte nach 3m niemand mehr. **Umgesetzt (9.12., Branch `offen-3m`, selbst entschieden):** Der Hinweis steht jetzt dort, wo man die App wählt: als eigene Zeile unter ihrem Treffer in der Suche (warnfarben, Kontrast 5,6 : 1; in der ausgewählten Zeile weiß) und wie bisher in ihrer Karte im App-Store. Nicht im App-Raster: Dort zeigt cog keine Tooltips, und eine Zeile, die beim Zeigen erscheint, wäre wieder ein Text, der unten auftaucht. `state.meldung` las niemand mehr und fällt weg (`docs/api.md`). Im Browser mit der echten Seite und den echten Vorschlägen des Daemons angesehen (groß und im Viertel); `test_g2` prüft den Treffer über die API der Such-Seite und macht ein Bild.
5. Der durchsichtige Raum über der Leiste (40 px, `core.TIPP_RAUM`, nur mit `leiste_plus`): **entschieden (9.12.): bleibt.** Am Code geprüft: Fehler und Menüs liegen in der Leiste selbst (Fehler in ihrer Mitte, die Auswahl der Aufteilungen und Ein/Aus auf ihrer Höhe). Der Raum nimmt keine Klicks an (cog nimmt Eingaben nur im Streifen der Leiste, Patch 0009), und der weiche Schatten der schwebenden Leiste (18 px) reicht hinein; ohne ihn wäre der Schatten oben abgeschnitten. Kleiner machen spart nur einen kleinen Puffer und hieße, Leiste, Ausblenden und Tests umzubauen, ohne dass man etwas sieht.
6. **Suche bei 150 % beim ersten Öffnen doppelt so groß (behoben, cog-Patch 0013):** Im Bild mit Full HD und 150 % lag die Suche über dem vierten Viertel doppelt so groß (1244 × 632 statt 622 × 316), begann in der Mitte des Viertels und ragte aus dem Bildschirm; ab dem zweiten Öffnen stimmte es. Das passt zu deinem Eindruck „ab dem vierten Fenster in der Mitte“ (die andere Ursache war, dass die Suche kleine Felder mied, Entscheidung 4). Ursache in cog: Ein versteckt gestartetes Fenster bekam die Pufferskalierung erst, wenn es auf dem Bildschirm erschien, und zeichnete bis dahin doppelt so groß; ob Sway das übernahm, hing vom Timing ab (Einzelheiten in `docs/webview.md`). Jetzt gilt sie vom ersten Bild an. Der erste Versuch wirkte nicht (das Fenster kannte seine Ausgaben noch nicht), die Messung stimmte trotzdem zufällig; aufgefallen an der fehlenden Zeile im Log. `test_skalierung` prüft jetzt Log, Startgröße und erstes Öffnen.
7. **Apps-Raster der Suche in kleinen Feldern (behoben, 9.12.):** Im Viertel bei 150 % (622 × 316) waren die Namen der zweiten Reihe abgeschnitten: Raster und Liste teilten sich die Höhe, das Raster schrumpfte mitten in eine Reihe. Jetzt hat jede Reihe eine feste Höhe, das Raster zeigt nur ganze Reihen (groß drei, in kleinen Feldern zwei, ganz flach eine Reihe Symbole ohne Namen; mehr per Scrollen) und die Liste nimmt den Rest. Bei leerer Eingabe steht das Raster also vorn; sobald man tippt, verschwindet es und die Liste hat die ganze Höhe. Im Browser mit der echten Seite nachgemessen (sieben Größen von 622 × 200 bis 1256 × 730: kein Symbol und kein Name angeschnitten), dazu ein Unit-Test, der die Reihenhöhen aus der CSS nachrechnet.

**Branch `offen-3m` (9.12., selbst entschieden; seit 9.12. abends auf main, in deiner Anzeige-VM noch nicht):** Befunde 3 und 4 umgesetzt, 5 entschieden (siehe oben). `make test` 2108 grün (3 übersprungen). **Gesamtlauf aller VM-Tests mit cog `+onehumanity14`** (9.12., 8:56–9:31, Test-VM ohne Bildschirm): **69 von 69 grün, 2037 Prüfungen**, darunter `absturz` (60) und `g2` mit dem Hinweis in der Suche (Bild `artifacts/g2-hinweis-suche.png`), dazu h3_neustart und m7. Wartet auf dein OK für main; in deiner Anzeige-VM noch nicht.

**Branch `ladefehler` (9.12., auf `offen-3m`, selbst entschieden; seit 9.12. abends auf main, in deiner Anzeige-VM noch nicht):** Befund 3, „Nebenbei gesehen“, umgesetzt (cog `+onehumanity15`, siehe oben). `make test` 2113 grün. **Gesamtlauf aller VM-Tests mit cog `+onehumanity15`** (9.12., 9:58–10:33, Test-VM ohne Bildschirm, Stand 67a86ed): **70 von 70 grün, 2096 Prüfungen**, darunter `ladefehler` (57), `absturz` (60), `ansicht` (44), `a2` (72) und `programme1` (42), dazu h3_neustart und m7 (Start bis zur Shell 6,8 s, frühere Läufe 5,8–7,9 s). Wie immer ohne m1 und die Netz-Tests (u2, a4, werbeblocker, sprung). Wartet zusammen mit `offen-3m` auf dein OK für main; in deiner Anzeige-VM noch nicht.

## 3n. Zurück in Kacheln und Öffnen im selben Feld (deine Rückmeldung vom 9.12. abends)

Stand 10.12.: **auf main** per Fast-Forward, zusammen mit 3o („Nur auf main“, `make test` 2374 grün, 3 übersprungen); in deiner Anzeige-VM noch nicht. Stand 9.12. spät: **gebaut auf Branch `zurueck`** (Z1–Z4). Der Vorschlag unten ist so umgesetzt; was ich dabei selbst entschieden habe, steht unter „Gebaut“ am Ende des Abschnitts. Deine Worte: „zurück navigieren in Tabs … eine smarte Lösung“; Apps aus dem Store „sollte in derselben Ansicht bleiben … wenn es nicht gefällt, navigiert man wieder zurück“.

**Geprüft (nicht geraten), 9.12.**
- Deine Anzeige-VM lief mit dem Stand vom 7.12. (0.1.0). Dort hatte der Store noch kein „Öffnen“ für Webseiten und mitgelieferte Apps; das kam am 8.12. (3m). Auf main öffnet „Öffnen“ beides, aber **im Feld daneben**, der Store bleibt (`tests/vm/test_a5.py`, im Gesamtlauf vom 9.12. grün). „Auf GitHub“ öffnet die Seite des Repos ebenso daneben.
- Zurück gibt es heute nur versteckt: **Alt+← und Alt+→** fängt cog selbst ab und geht im Verlauf der Seite (`docs/webview.md`); der Datei-Manager macht dabei mit (`history.pushState`). Einen Knopf gibt es nicht, und was ein Feld vorher zeigte (etwa die Kachel, die die Suche ersetzt hat), ist weg.
- Der Daemon startet cog mit `stdin` = `/dev/null` und liest nur `stderr`: Ob eine Seite zurück kann, weiß er nicht, und auslösen kann er Zurück nicht. Tastenkürzel über Sway (`nop`, IPC-Ereignis `binding`) gibt es schon.

**Vorschlag: ein Zurück für alles, wie in einem Browser-Tab**
1. **Jede Kachel hat einen Verlauf wie ein Tab.** Was eine Kachel ersetzt (die Suche, „Öffnen“ und „Auf GitHub“ im Store), ist wie ein Klick auf einen Link im selben Tab: Das Neue kommt ins Feld, das Alte in den Verlauf. Die alte Kachel schließt weiter (deine Regel vom 6.12. bleibt), gemerkt werden nur Art, Adresse und Titel, beim Store auch der Suchtext.
2. **Zurück geht erst in der Seite zurück, am Anfang der Seite zum vorigen Inhalt des Feldes.** Vor entsprechend. Beispiel: Store → App öffnen → in der App blättern → Zurück, Zurück … → der Store, mit derselben Suche.
3. **Überall gleich auszulösen:** Alt+← und Alt+→ (wie heute, jetzt auch über den Seitenanfang hinaus), die Zurück- und Vor-Taste der Maus, Wischen mit drei Fingern auf dem Touchpad und ein **← in der Leiste** an der aktiven Kachel, nur sichtbar, wenn es zurückgeht.
4. **Store:** „Öffnen“ (Webseiten, mitgelieferte und installierte Apps) und „Auf GitHub“ öffnen im Feld des Stores; Zurück holt den Store mit derselben Suche. Umschalt+Klick öffnet im Feld daneben, wie Umschalt+Enter in der Suche.
5. **Grenzen:** Zurück zu einer Web-Kachel lädt ihre letzte Adresse neu, wie ein wieder geöffneter Tab (ersetzte Kacheln laufen nicht verdeckt weiter: In der VM mit 4 GB beendete der Kernel schon bei drei CryptPad-Kacheln Seitenprozesse, 3m). Desktop-Programme bleiben außen vor: Sie ersetzen nie und werden nie ersetzt (3i S4); Alt+← bleibt beim Programm.

**Technik**
- cog-Patch 0016 (Paket `+onehumanity16`): meldet auf `stderr`, ob die Seite zurück oder vor kann; Alt+← am Anfang der Seite meldet er dem Daemon, statt nichts zu tun; Befehle „zurück“ und „vor“ vom Daemon über eine Pipe; Maustasten 8 und 9.
- Verlauf und Entscheidung (Seite oder Feld) als reine Funktion mit Unit-Tests; Befehle `kachel.zurueck` und `kachel.vor` (aktive Kachel); Wischen über Sway (`bindgesture`, `nop` wie die Tastenkürzel).

**Schritte** (jeder mit Unit- und VM-Tests, eigenem Commit und Meldung)
- **Z1:** Verlauf je Kachel im Kern, Ersetzen durch die Suche schreibt ihn, `kachel.zurueck`/`kachel.vor` mit Neu-Öffnen.
- **Z2:** cog-Patch und Paket, Zurück in der Seite über den Daemon, Alt+← am Seitenanfang, Maustasten.
- **Z3:** Store öffnet im selben Feld, Zurück mit derselben Suche; ← in der Leiste, Wischen.
- **Z4:** Doku (`docs/api.md`, `docs/webview.md`), Gesamtlauf, Bericht.

**Gebaut (9.12., Branch `zurueck`, auf main b9a781f):** Z1 a40ca9f, Z2 1b98368, Z3 61a985c, Tests bdff0d0 und a60176d, Doku 15a0695.
- **Selbst entschieden** (mit Grund):
  1. **Programme haben keinen Verlauf**, auch wenn die Suche sie über einer Web-Kachel öffnet. Zurück schlösse sonst das Programm, ungespeicherte Arbeit wäre weg.
  2. **Zurück öffnet neu, im selben Feld, mit denselben Prüfungen wie beim ersten Mal.** Geht ein Schritt nicht mehr (Adresse gesperrt, App entfernt, Datei weg), fällt er still weg, und der nächste kommt dran. Eine Fehlermeldung zu einem Schritt, den man gar nicht sehen wollte, wäre Spam.
  3. **Ist das Ziel schon offen** (eine App, eine System-Kachel wie der Store, dieselbe Datei), bekommt jene Kachel den Fokus, statt ein zweites Mal aufzugehen; der Verlauf bleibt.
  4. **Höchstens 20 Schritte zurück** je Feld; ein neues Ersetzen löscht die Schritte vor, wie im Browser.
  5. **Den Kanal zu cog bekommt nur cog ab `+onehumanity16`.** Ein älteres cog erbte sonst ein Pipe-Ende, das es nicht kennt. Mit älterem cog geht `kachel.zurueck` gleich zum Schritt des Feldes; Alt+← bleibt dort in der Seite.
  6. **Die Maustasten Zurück und Vor fängt cog ab**, die Seite bekommt den Klick nicht (wie in Browsern; sonst wirkte er doppelt).
  7. **Wischen mit drei Fingern**, nicht mit zwei: Zwei Finger scrollen in der Seite, das bekäme Sway gar nicht als Geste. Nach rechts zurück, nach links vor, wie in Browsern auf dem Mac.
  8. **„←“ nur am aktiven Fenster** in der Leiste: An allen Fenstern wäre die Leiste unruhig, und Zurück wirkt ohnehin auf das aktive.
  9. **Der Store merkt sich nur den Suchtext**, nicht Reiter und Detailansicht. Ins Journal kommt nur „Store kommt wieder, mit seiner Suche“, nie der Text.
  10. **Installierte Apps** öffnet „Öffnen“ im Store ebenso im Feld des Stores wie mitgelieferte Apps und Webseiten.
- **Geprüft:**
  - Unit-Tests: `make test` 2365 grün mit Python 3.9.6 (44 mehr als nach S5; 3 übersprungen, die nur unter Linux gehen).
  - cog `0.18.5-1+onehumanity16` in der Bau-VM gebaut, ohne Warnungen aus dem Patch; Prüfsumme in `cog/paket.sha256`.
  - VM (`vm-fehler`, einzeln): `test_verlauf.py` 37 von 37 (die Suche ersetzt A durch B; Alt+← am Anfang der Seite bringt A ins selbe Feld, Alt+→ wieder B; nach einem Link geht Alt+← erst in der Seite zurück, das nächste ins Feld; Maustasten Zurück und Vor; `kachel.zurueck`/`kachel.vor`; eine Kachel ohne Verlauf bleibt; unbekannte Kachel ergibt einen Fehler; Sways Konfiguration hat beide Gesten, ohne Fehler im Log). `test_a5.py` 36 von 36 (Notizen und eine Webseite öffnen im Feld des Stores; „←“ in der Leiste geklickt bringt den Store mit derselben Suche; `kachel.zurueck` bringt den Store; Shift+Enter öffnet daneben, der Store bleibt; die installierte App öffnet im Feld des Stores).
  - Teillauf der verwandten Tests (`vm-fehler`, gleicher Stand): `cog_paket`, `suche`, `leiste_fenster`, `ablegen`, `oeffnen`, `ansicht`, `ladefehler`, `absturz`, `neuladen` und `a3` grün, `a6` zuerst 4 von 21 rot (nächster Punkt).
  - `test_a6.py` brauchte eine Anpassung: Er öffnete die App aus dem Reiter „Installiert“ mit Enter und nutzte danach die Store-Seite weiter. Jetzt öffnet er sie mit Shift+Enter daneben (22 von 22); Enter allein prüft `test_a5.py`.
  - **Gesamtlauf** (9.12., 21:19–22:04, `vm-fehler`, Anzeige-VM aus; Stand a60176d; cog `0.18.5-1+onehumanity16`): **75 von 75 VM-Tests grün, 2390 von 2390 Prüfungen**; ohne m1 und die Netz-Tests (u2, a4, werbeblocker, sprung). Neu darin `verlauf` (37); `a5` 36, `a6` 22.
  - Bilder: `artifacts/verlauf-1-b-kann-zurueck.png` („←“ am aktiven Fenster), `a5-1b2-notizen-im-feld-des-stores.png`, `a5-1b3-store-wieder-da.png` (mit der Suche „notiz“), `a5-1c-webseite-offen.png`, `a5-1d-webseite-daneben.png`.
- **Nicht geprüft:** echtes Wischen (die Test-VM hat kein Touchpad; geprüft ist nur die Bindung in Sway), eine echte Maus mit Seitentasten (in der VM über den virtuellen Zeiger der Tests), „Auf GitHub“ im Feld des Stores nur im Unit-Test (derselbe Befehl wie „Öffnen“ einer Webseite, mit `ziel=github`; die Test-VM soll github.com nicht laden), Zurück zu einer Website mit Anmeldung im verschlüsselten Speicher.
- **Grenzen:** wie im Vorschlag (Web-Kacheln laden neu, Programme bleiben außen vor). Dazu: Bei 16 offenen Kacheln lehnt die Suche weiter ab (409), statt zu ersetzen; das war schon vorher so.

## 3o. Abstürze der Fenster (deine Rückmeldung vom 9.12. spät)

Stand 10.12.: **gebaut auf Branch `stabil`** (auf `zurueck`) und **auf main** per Fast-Forward („Nur auf main“, `make test` 2374 grün, 3 übersprungen); in deiner Anzeige-VM noch nicht, dort fehlen zram und das Abschalten der Medien also noch. Deine Worte: „mehrmals Fehler, dass irgendwie die Views komplett abgestürzt sind, vor allem im Zusammenhang mit den installierten Apps oder auch allein nur den geöffneten Links“.

**Befund (geprüft, nicht geraten)**
- **Speicher voll.** Journal deiner Anzeige-VM (7.–9.12., nur gelesen: eine Kopie mit `snapshot=on`, die VM selbst blieb unverändert): 29-mal beendete der Kernel einen Seitenprozess, weil der Speicher voll war (OOM, je 230–900 MB), am 7.12. 20-mal in zehn Minuten. Grund: 4 GB, keine Auslagerung, und bei 4K mit 150 % rendert WebKit in Software, jede Kachel braucht dann ein Vielfaches. In der Test-VM mit deinen acht Fenstern vom 9.12. nachgestellt (4K, 150 %): Abbruch beim siebten Fenster (`artifacts/speicher-vorher.png`).
- **Video oder Ton.** Unabhängig vom Speicher stürzte jede Seite ab, die ein `<video>`- oder `<audio>`-Element abspielen will (yalantis.com aus dem Store, jedes Mal). Debian liefert WPE ohne GStreamer-Plugins; WebKit sucht `appsink` und den Tonausgang `autoaudiosink`, findet sie nicht und arbeitet mit dem leeren Zeiger weiter. Web Audio und Sprachausgabe stürzen nicht ab, sie bleiben nur stumm.

**Gebaut**
1. **Auslagerung in komprimierten Arbeitsspeicher (zram):** `systemd-zram-generator` aus Debian (1 Paket, 741 kB), zstd, höchstens so groß wie der Arbeitsspeicher. Nie auf die Platte. install.sh richtet es ein, cloud-init bringt das Paket mit, der Selbsttest prüft beides.
2. **Medien aus, solange der Tonausgang fehlt:** Ohne `gstreamer1.0-plugins-good` startet cog mit `--enable-media=false` und `--enable-mediasource=false` (`tiles.medien_argumente`). Seiten mit Video oder Ton laufen dann, spielen aber nichts ab (wie bisher).
3. **Desktop-Programme lagern nicht aus** (`memory.swap.max` 0): Sonst überschritte ein Programm mit zram seine 2 GiB, statt an der Grenze zu enden (3i S5).

**Selbst entschieden** (mit Grund)
1. **zram statt Swap-Datei:** Auf der Platte lägen Seiten der Kacheln unverschlüsselt (`docs/security.md`, Punkt 33 c). zram kostet etwas CPU, packte die Seiten der Webviews aber etwa 10 : 1 (zramctl: 640 MiB auf 61 MiB).
2. **Größe wie bei Fedora:** so groß wie der Arbeitsspeicher, höchstens 8 GiB, unkomprimiert gezählt.
3. **Medien aus statt Pakete zu installieren:** Pakete sind deine Entscheidung (Frage 5 in 3f); so stürzt bis dahin wenigstens nichts mehr ab. Mit den Paketen schaltet cog die Medien von selbst wieder ein.
4. **Die Anzeige-VM bleibt bei 4 GB:** Mit zram liefen in der Test-VM alle acht Fenster bei 4K und 150 %.

**Geprüft**
- Unit-Tests: `make test` grün mit Python 3.9.6.
- Test-VM (`vm-fehler`), einzeln: `test_medien.py` 17 von 17 (Video, Audio, Web Audio, Sprache: Die Seite läuft nach 8 s noch, kein „Seite beendet“); yalantis.com, vorher jedes Mal abgestürzt, läuft. `test_speicher.py` 14 von 14 (sechs Kacheln mit je 450 MiB, 945 MiB in zram, kein Seitenprozess beendet), zweimal. Gegenprobe mit gesperrtem zram: Der Kernel beendete einen Seitenprozess, eine Seite meldete sich nicht mehr.
- Programme ohne Auslagerung, im Kernel nachgestellt (eigene cgroup, 300 MiB Grenze, 600 MiB belegt): mit `memory.swap.max` 0 beendet, ohne Grenze 305 MiB in zram ausgelagert. Der Daemon (`one`) darf den Wert in den cgroups seiner Kacheln setzen.
- Nachstellung deiner Anzeige-VM (acht Fenster, 4K, 150 %): ohne zram Abbruch beim siebten Fenster, mit zram keiner (718 MiB ausgelagert). `artifacts/speicher-zram.png` ist von vor dem Medien-Fix: Links läuft die Seite, die vorher beendet wurde; rechts zeigt yalantis.com noch „Seite beendet“, das war der zweite Grund (Video). `artifacts/speicher-beide.png` (10.12., beide Fixes, dieselben acht Fenster): Alle laufen, auch yalantis.com; 1745 MiB in zram, kein Seitenprozess beendet.
- Teillauf in der Test-VM (30 Tests, Stand 30cecba, nach einem Neustart): zram kommt nach dem Neustart allein (Generator, zstd, Selbsttest 24 von 24). 16 Tests grün, darunter `medien`, `speicher`, `absturz`, `ladefehler`, `neuladen`, `sperre` und `verlauf`. 14 scheiterten an Rechtecken, die 1,5-mal zu klein waren: Meine 4K-Nachstellung hatte in der Test-VM die Größe 150 % stehen lassen (meine Schuld, nicht die der Änderung). Größe zurück auf auto, die 14 und `programme2` noch einmal: alle grün (`oeffnen`, `ansicht`, `f5`, `f6`, `e4`, `g1`, `s1`, `s3`, `hinweis`, `a5`, `programme1` bis `programme5`). `programme5` liest `memory.swap.max` 0 aus der cgroup eines echten Programms zurück, und das Programm endete bei laufendem zram an seiner Grenze (SIGKILL bei 1856 von 1956 MiB).
- Medien, wenn die Plugins da sind: Desktop-Programme einschalten bringt `gstreamer1.0-plugins-base` und `-good` mit (3i), dann startet cog mit Medien. In der Test-VM eingeschaltet: Video, Audio, Web Audio, Sprache und yalantis.com laufen, keine Seite beendet (`artifacts/medien-mit-plugins-yalantis.png`; Audio ohne Klick abgelehnt, wie in jedem Browser). Danach wieder ausgeschaltet.

**Nicht geprüft:** echter Ton und echtes Video (dafür fehlen die Pakete), ein Pi 5, eine frische Installation im Profil user (cloud-init-Weg; geprüft ist install.sh in der Test-VM).

**Nebenbei gefunden:** Der Werbeblocker lädt seine Listen seit einiger Zeit nicht mehr: Die Liste von urlhaus ist auf 19,6 MiB gewachsen, erlaubt sind 16 MiB je Liste (`adblock.MAX_LISTE`), und schlägt eine fehl, bleibt die alte. Eine frische Installation hätte gar keine Sperrliste. Nicht hier behoben (eigene Aufgabe).

## 3p. Leiste: Ansicht im Kleinen (Vorschlag vom 10.12., freigegeben am 10.12.: „Ja, bauen“)

Deine Worte (9.12. spät): „dass wirklich auch der Footer, also diese Leiste unten Sinn macht … keine Logos, sondern … mit den Farben … easy neue Fenster hinzufügen … nie Überlappungen“. Stand 10.12.: **gebaut auf Branch `ansicht`** (von main 2ae580f), in der Test-VM geprüft und **auf main** per Fast-Forward, zusammen mit 3q („Ja, auf main“, `make test` 2442 grün, 3 übersprungen); in deiner Anzeige-VM noch nicht. Schritte, Entscheidungen und Ergebnis unten unter „Bauen“ und „Gebaut“.

**Befund (geprüft):** Die Leiste listet jedes Fenster mit Buchstaben-Symbol und Namen, bei Websites abgeschnitten („…plemobiletools.com“, `artifacts/speicher-vorher.png`). Wo welches Fenster liegt, sieht man nicht. Farben haben nur die mitgelieferten Apps (`apps.py`); Websites und installierte Apps sind grau mit Buchstaben. Hinzufügen gibt es schon: „+“ in der Leiste, Super+N und Umschalt+Enter in der Suche; ist kein Feld frei, wächst das Raster (Voll → Hälften → Spalten → Viertel, danach ein neuer Desktop, `core._wachsen`), Überlappung gibt es nie. Aber was „+“ tut, sieht man erst hinterher.

**Wie andere es machen:**
- Windows 11, Snap Layouts: Beim Zeigen auf den Maximieren-Knopf erscheinen kleine Raster; man wählt das Feld, bevor das Fenster dort landet (thurrott.com/windows/windows-11/252475, windowscentral.com/how-use-snap-assist-windows-11).
- GNOME 45: Statt „Aktivitäten“ zeigt die Leiste die Desktops als Pillen ohne Namen, der aktive ist länger (release.gnome.org/45).
- niri und PaperWM: Ein neues Fenster kommt immer in eine neue Spalte, nie über ein anderes (osnews.com/story/138514).
- COSMIC: Fenster ordnen sich beim Öffnen selbst an (Auto-Tiling, phoronix.com, Forum 1392669).
- iPadOS 26: Fenster ordnen über ein Menü mit kleinen Rastern (macrumors.com/2025/06/17/ipados-26-multitasking).
- Material Shell: Desktops mit ihren Fenstern und ihrem Raster in der Leiste (linux-magazine.com, Ausgabe 244).

**Vorschlag:**
1. **Jeder Desktop ist in der Leiste eine kleine Ansicht seines Rasters**, die Felder in den Farben der Fenster. Keine Buchstaben, keine Namen. Der aktive Desktop hat einen hellen Rand, das aktive Fenster einen weißen Ring wie auf dem Bildschirm.
2. **Klick auf ein Feld** holt dieses Fenster nach vorn, auch von einem anderen Desktop. Ziehen tauscht Fenster wie heute.
3. **„+“ zeigt vorher, wo das Neue hinkommt:** Beim Zeigen darauf bekommen die kleine Ansicht und der Bildschirm ein gestricheltes Feld; ein Klick öffnet dort die Suche. Das Raster wächst bis vier, danach kommt ein neuer Desktop dazu. Nie Überlappung.
4. **Jedes Fenster hat eine Farbe:** Apps ihre Farbe wie heute, Websites und installierte Apps eine feste Farbe aus ihrer Domain bzw. ihrem Namen (immer dieselbe).
5. **Text nur, wo er schützt:** Uhrzeit und Datum, und beim aktiven Fenster, wenn es eine Website ist, ihre Domain mit Zurück und Schließen daneben. Daran erkennt man, wo man ist, und die Leiste kann keine Seite fälschen. Namen der anderen Fenster stehen nur beim Zeigen mit der Maus da.
6. **Aufteilung:** Der eigene Knopf entfällt, das Raster folgt der Zahl der Fenster. Eine andere Anordnung (etwa übereinander statt nebeneinander) und die eigenen Layouts gibt es per Rechtsklick auf die kleine Ansicht und weiter mit Super+R.

**Zum Ausprobieren:** Prototyp „Leiste: Ansicht im Kleinen (Vorschlag)“ (claude.ai, privat): „+“ zeigt die Vorschau und fügt Fenster hinzu, Klick auf ein Feld holt das Fenster nach vorn, × schließt.

**Bauen (10.12., Branch `ansicht`):**
- **A1 Farben für jedes Fenster:** Apps behalten ihre Farbe. Websites, installierte Apps, Desktop-Programme, Dateien in der Ansicht und die Vorlage bekommen eine aus zwölf festen Farben, gewählt über SHA-256 ihrer Domain bzw. Kennung bzw. ihres Namens (immer dieselbe). Reine Funktion in `apps.py`; jede Kachel trägt sie im Zustand (`farbe`), jeder Favorit auch.
- **A2 Wohin das Nächste kommt:** reine Funktion `layout.naechstes` mit denselben Regeln wie der Kern (erstes freies Feld, sonst wächst das Raster, sonst ein weiterer Desktop); der Zustand trägt das Ergebnis je Bildschirm (`neu`). Zeigt man auf „+“, meldet die Leiste das (`leiste.vorschau`), und die Ebene hebt das Feld auf dem Bildschirm hervor. Ein Klick auf „+“ öffnet die Suche genau über diesem Feld. Ein Klick auf ein freies Feld der kleinen Ansicht öffnet die Suche dort (`suche.feld`).
- **A3 Leiste:** „Desktops“ wird die kleine Ansicht (immer zu sehen, auch mit einem Desktop), „Adresse“ das aktive Fenster (Zurück, Domain nur bei Websites, Schließen). Die Fensterliste mit Namen entfällt; Favoriten als Farbfelder mit Nummer. Standard neu (Fassung 3).
- **A4 Tests:** Unit-Tests für A1 bis A3, VM-Tests der Leiste neu (`leiste_ansicht` statt `leiste_fenster`, `leiste_farben`), die übrigen angepasst, Lauf in der Test-VM mit Screenshots.
- **A5 Doku:** `docs/api.md`, Doku der Leiste, hier.

**Selbst entschieden (Bauen):**
1. **Namen der Elemente bleiben** (`desktops`, `fenster`, `adresse` …), damit gespeicherte Einstellungen gültig bleiben; `kacheln` (die Fensterliste) wird ein alter Name und fällt weg. Mit Fassung 3 gilt eine gespeicherte Anordnung einmal nicht mehr (wie am 8.12.); Farbe, Form und Schalter bleiben.
2. **Aufteilungen:** per Rechtsklick auf die kleine Ansicht, dasselbe Menü wie bisher (mit „Anpassen“); Super+R bleibt. Der Knopf „Aufteilung“ bleibt als Element in Einstellungen › Leiste, im Standard aus.
3. **Vorschau auf dem Bildschirm** nur, wenn das neue Feld auf dem sichtbaren Desktop liegt; kommt ein neuer Desktop, zeigt ihn nur die Leiste (gestrichelt). Die Ebene zeichnet das Feld wie ein Ziel beim Ziehen (getönt, Ring, Plus), nicht gestrichelt: Striche kann sie bisher nicht, und das Ziel kennt man schon vom Ziehen.
4. **Farben aus einer festen Liste** statt aus einem Farbkreis: zwölf, die sich auf der dunklen Leiste voneinander abheben; zwei Websites können dieselbe haben (welche es ist, zeigt die Lage auf dem Bildschirm, beim aktiven Fenster die Domain).
5. **„+“ so groß wie ein Bild.** Kommt mit dem nächsten Fenster ein Desktop dazu, wird „+“ selbst zu dessen Bild, gestrichelt. Während der Vorschau bleibt die Zahl der Bilder gleich. Befund beim Bauen: Ein zusätzliches Bild verschob die mittig stehende Leiste, „+“ rückte unter dem Zeiger weg, die Vorschau endete und begann von vorn.
6. **Namen nur für Vorleser (Abweichung von Vorschlag 5):** cog zeigt `title` nicht als Tooltip, und eine eigene Blase beim Zeigen wäre wieder Text über der Leiste. Die Namen stehen deshalb nur in `aria-label` und `title`; sehen kann man Farbe und Lage, beim aktiven Fenster die Domain.
7. **Schließen in der kleinen Ansicht:** mittlere Maustaste oder Entf auf einem Feld, wie bei Browser-Tabs; dazu „ד beim aktiven Fenster. Kein „ד an jedem Feld, dafür sind die Felder zu klein.
8. **Ziehen** auf ein anderes Fenster tauscht (auch über Desktops), auf ein freies Feld verschiebt es dorthin (`POST /api/tiles/{id}/move`); Esc bricht ab.
9. **Mehr als 9 Desktops:** nur der sichtbare mit ‹ 4 / 16 ›, auf schmalen Bildschirmen schon ab 4, ganz schmal ab 2. So wächst die Leiste nie über den Rand.
10. **Rechtsklick** öffnet das Menü der Aufteilungen nur auf den Bildern; anderswo auf der Leiste öffnet er wie seit 8.12. die Einstellungen der Leiste.
11. **Suche nach einem Mausklick in die Leiste (VM-Befund):** „+“ und freie Felder öffneten die Suche mit der Maus nur für einen Augenblick. Der Klick gab der Leiste die Tastatur; Sway gab den Fokus danach dem vorigen Fenster zurück, und ein Fokuswechsel schließt die Suche. Mit der Tastatur ging es. Öffnet die Leiste die Suche, zählt ein Fokuswechsel in den ersten 0,5 s nicht als Klick; Super+Leertaste und Super+N bleiben wie bisher (erst zu weit gefasst, das fand `test_suche`).
12. **Menü der Aufteilungen (VM-Befund):** Es öffnet jetzt über den Bildern und liegt nicht mehr im Knopf „Aufteilung“. Dadurch galten seine Regeln nicht mehr: blass, ohne Ring für die aktive. Sie gelten jetzt für beide; ein Unit-Test prüft, dass keine fehlt.

**Gebaut (10.12., Branch `ansicht`, nicht auf main):** 88cc4dd (A1), 1c0dfdb (A2), 20fdd71 (A3), 93d48d5 und f0e633f (Suche nach Klick in die Leiste, Entscheidung 11), f9e8817 (Menü, Entscheidung 12), a36c435 (A4), dazu diese Doku (A5). `make test`: 2428 OK. Test-VM (`build/vm-fehler`, 1280 × 800) mit dem letzten Stand: 17 VM-Tests, 480 Prüfungen, alle grün – `leiste_ansicht` 26, `leiste_farben` 13, `suche` 33, `ausblenden` 35, `a5` 36, `g1` 54, `ansicht` 44, `bereit` 42, `verlauf` 37, `leiste_ebene` 30, `aufteilung` 30, `leer` 24, `fokus` 21, `fenster` 20, `neuladen` 19, `leiste_geraete` 9, `klick` 7. Screenshots: `artifacts/leiste-ansicht-1-felder.png` bis `-7-am-ende.png` (Felder, Tauschen, Vorschau, Suche über dem kommenden Feld, Menü, freies Feld, Ende) und `artifacts/leiste-farben-1-dunkel.png` bis `-4-hell.png`.

**Nur am Quelltext geprüft (Unit-Tests), nicht in der VM:** Blättern ab 10 Desktops, die schmalen Stufen (eng-4, eng-8), Entf zum Schließen, Ziehen auf ein freies Feld, Farben der Desktop-Programme. Der ganze VM-Lauf (`make vm-test`) lief nicht, nur die 17 Tests, die die Leiste, die Suche und die Fenster betreffen.

## 3q. Trailer in Full HD und Umlegen in einem Schritt (Wunsch vom 10.12.)

Deine Worte: „einen kurzen Trailer zu dem OS … in HD, dass man einfach mal flüssig sieht, wie alles passiert … wenn du es noch optimieren kannst, dass es noch flüssiger läuft für HD, dann bitte noch weiter optimieren … gerne eine andere VM-Grundlage … oder der VM mehr Ressourcen zuweisen“. Stand 10.12.: auf Branch `ansicht` (zusammen mit der Leiste aus 3p) und **auf main** per Fast-Forward („Ja, auf main“, `make test` 2442 grün, 3 übersprungen); in deiner Anzeige-VM noch nicht.

**Ergebnis:** `artifacts/trailer/one-humanity-os-trailer.mp4`: 69,8 s, 1920 × 1080, 60 Bilder/s, H.264, 8,2 MB. Titel, eine ungeschnittene Echtzeit-Aufnahme (64 s), Schluss. Zu sehen: eine Notiz schreiben, Karte (OpenStreetMap), Dateien, Rechner (12 × 7 = 84), zwei Fenster per Ziehen in der Leiste tauschen, ein fünftes Fenster (Einstellungen) bekommt einen neuen Desktop, Desktop wechseln, Hälften und Viertel per Rechtsklick, Schließen mit der mittleren Taste. Neu aufgenommen am 10.12. mit der Leiste, die ihre Lage hält: Nach „Hälften“ wächst sie nur nach rechts, nach „Viertel“ und dem Schließen schrumpft sie auf der Seite fern vom Zeiger und gleitet in die Mitte zurück, sobald der Zeiger sie verlässt. Zwischen einer Website und einer App wechselt der Trailer nicht über die Leiste; den Sprung, den es dabei gab, prüft `test_leiste_halten`. Neu aufnehmen: `make vm-trailer` (`vm/trailer.sh`, Ablauf in `tests/vm/trailer.py`). Bilder: `artifacts/trailer/kontaktbogen.png` (alle 2–3 s ein Bild), `umlegen-vorher.png` und `umlegen-ein-schritt.png` (jedes Bild beim Wechsel auf Viertel).

**Selbst entschieden:**
1. **Aufgenommen wird die echte Sitzung in der VM** (tty1, DRM über virtio-gpu, wie auf einem Gerät), nicht der Test-Modus ohne Bildschirm. Full HD über `VM_XRES`/`VM_YRES` in `vm/qemu-up.sh`; der Standard bleibt 1280 × 800, darauf beruhen die VM-Tests. Dazu 8 Kerne und 6 GB statt 4 und 4.
2. **Keine andere VM-Grundlage:** QEMU aus Homebrew kann kein virgl, der Gast hat also keine Grafikkarte. WebKit malt ohnehin schon mit Skia auf der CPU (4 Threads) und setzt mit llvmpipe zusammen (8 Threads); mehr Kerne helfen, eine GPU gibt es so nicht. Über die ganze Aufnahme war die VM zu mindestens 70 % untätig; am meisten CPU brauchte der Rekorder selbst (bis 152 %), WebKit bis 99 %, Sway wenig.
3. **wf-recorder** nimmt auf (wlr-screencopy, ein Bild je gezeichnetem Bild, H.264 fast verlustfrei), nur für die Aufnahme in der VM (`docs/packages.md`). Geschnitten wird auf dem Host mit ffmpeg: Bildrate fest 60, Titel und Schluss, Überblendungen.
4. **Zeiger und Tippen per Skript** (wlr-virtual-pointer mit 120 Schritten je Sekunde auf weicher Bahn, sonst fehlen bei 60 Bildern/s einzelne Schritte oder kommen doppelt; wtype): gleichmäßig und wiederholbar. Jeder Klick in der Leiste misst ihre Lage neu und prüft danach, ob er gewirkt hat; sonst bricht die Aufnahme ab, statt an alten Stellen weiterzuklicken (Befund 2).
5. **Fünftes Fenster: Einstellungen.** Wikipedia zeigte ein großes Spendenbanner und tagesaktuelle Schlagzeilen; der App-Store bleibt draußen (GitHub-Kontingent).
6. **Ungeschnitten und in Echtzeit**, nichts beschleunigt. Der Schluss sagt „Ungeschnittene Echtzeit-Aufnahme · Debian 13“, nicht „60 Bilder/s“: Das ist nur das Format des Videos, nicht die Bildrate des Systems.

**Optimiert: Umlegen in einem Schritt** (`Compositor.gemeinsam()`, `compositor_sway.py`, `core._apply`):
- **Befund** (Aufnahme Bild für Bild): Beim Wechsel von drei Spalten auf Viertel, als der Rechner dazukam, gab es vier Zwischenstände in 0,3 s; die Fenster rückten nacheinander, dazwischen schwarze Lücken (`umlegen-vorher.png`). Der Daemon schickte jedes Fenster als eigenen Befehl, und Sway wendet jeden Befehl als eigene Transaktion an.
- **Jetzt** gehen alle Zeigen- und Verstecken-Befehle eines Umlegens als ein Befehl hinaus (mit „;“ getrennt, jeder mit `[con_id=…]`). Sway wartet, bis alle Fenster in neuer Größe gezeichnet haben (höchstens 200 ms), und zeigt dann alles in einem Schritt (`umlegen-ein-schritt.png`). Fokus, Schließen und Fenster ohne Fokus (Hinweis) senden das Gesammelte vorher, die Reihenfolge bleibt also wie bisher. Geht der gemeinsame Befehl nicht ganz durch, liest der Daemon den Baum und legt jedes Fenster einzeln an.
- **Gemessen** in der neuen Aufnahme (Bild für Bild): Der Wechsel auf Viertel kommt in einem Bild, vorher waren es vier Zwischenstände über 0,3 s. Neue Fenster sind kurz schwarz, bis sie das erste Mal gezeichnet haben: Rechner 60 ms, Einstellungen ein Bild, Karte 190 ms (danach weiß, bis die Kartenbilder geladen sind).
- **Tests:** Unit-Tests `test_compositor_sway.Gemeinsam` (9) und `test_umlegen_gemeinsam` (4), `make test` 2441 OK. VM-Tests in `build/vm-fehler` mit dem neuen Stand: 21 Tests, 538 Prüfungen, alle grün – `aufteilung` 30, `neue_fenster` 6, `fenster` 20, `leiste_ansicht` 26, `leiste_ebene` 30, `ziehen` 22, `suche` 33, `dateien_ziehen` 10, `hinweis` 20, `bereit` 42, `ausblenden` 35, `a5` 36, `g1` 54, `ansicht` 44, `verlauf` 37, `leer` 24, `fokus` 21, `neuladen` 19, `klick` 7, `leiste_farben` 13, `leiste_geraete` 9.

**Gebaut: Die Leiste hält ihre Lage, solange der Zeiger auf ihr ist** (Befund 2, deine Antwort „Ja, erst beheben“; `shell.js`: `haltAnker`, `haltNachziehen`, `haltLoesen`):
- **Jetzt** bleibt bei jeder Änderung der Leiste das Element unter dem Zeiger stehen, das Übrige gleitet wie bisher; die Leiste wird auf der anderen Seite breiter oder schmaler. Verlässt der Zeiger die Leiste, gleitet sie zurück in die Mitte, wie Tabs im Browser nach dem Schließen.
- **Selbst entschieden:** (1) Anker ist das Element unter dem Zeiger, in einer Lücke oder neben der Leiste das nächste daneben. So bleibt auch „+“ stehen, wenn links davon ein Desktop dazukommt, und man kann es mehrmals hintereinander klicken. (2) Zurück in die Mitte erst, wenn der Zeiger weg ist, kein Menü offen ist (Ein/Aus, Aufteilungen) und nichts gezogen wird. (3) Die Leiste bleibt dabei 12 px vom Rand, wie beim Einpassen, auch wenn sie gehalten wächst. (4) Nur in der Form „schwebend“: In der Form „breit“ stehen die Orte ohnehin an den Rändern. (5) Das Rücken für das Ein/Aus-Menü bleibt eine eigene Verschiebung; beide zählen zusammen.
- **Gefunden dabei:** Nach einem Klick auf ein Feld meldete WebKit selbst ein `mouseleave` mit einer Lage innerhalb der Leiste. Die Leiste hielt sich für verlassen und ließ sofort wieder los; im Modus Ausblenden hätte sie sich nach 0,9 s unter dem ruhenden Zeiger versteckt (so der Code, nicht nachgestellt). Gemessen in der VM mit einer Probe: Die Felder rückten 0,25 s nach dem Klick, ohne Klick (Fokus über `onectl`) hielten sie; ein Farbschalter nur in der VM-Kopie von `shell.js` zeigte, welcher Weg zum Loslassen führte. Unser cog (Patch 0004) meldet ein echtes Verlassen immer als Bewegung knapp außerhalb der Fläche; jetzt zählt nur das (`draussen()`, `docs/webview.md`). Zweitens: Kam mit dem Zeiger auf „+“ ein Desktop dazu, folgte der ersten Änderung gleich eine zweite, während die erste noch glitt. Die gerade breiter gewordenen Bilder ragten da unsichtbar über „+“ (das Gleiten schneidet sie nur ab, `clip-path`, gemessen wird das ganze Rechteck), galten als unter dem Zeiger, und „+“ rückte 54 px weg. Jetzt sucht die Leiste den Anker erst, wenn `B.flip` die laufenden Bewegungen beendet hat: Es zählt, wo die Elemente am Ende stehen.
- **Nebenbei behoben:** Mit einer App vorn und ohne Favoriten standen zwei Striche nebeneinander (der Strich vor der leeren Gruppe Favoriten und der Trennstrich). Der leere Ort ist jetzt weg. Das war schon auf main so, seit der Stern nur noch bei Websites steht (7.12.).
- **Tests:** Unit-Test `test_leiste_desktops.test_lage_halten`, dazu angepasst `test_leiste_ausblenden` (nur ein Verlassen nach außen zählt) und `WenigerElemente` (Favoriten); `make test` 2442 OK. Neuer VM-Test `test_leiste_halten` (12 Prüfungen): Klick auf das Feld einer Website und zurück auf eine App, jeweils mit dem Zeiger auf der Leiste und danach ohne; dann ruht der Zeiger auf „+“, und ein Fenster kommt auf einen neuen Desktop. Vor den beiden Korrekturen schlug er fehl (die Felder rückten 58 px, „+“ 54 px). VM-Tests in `build/vm-fehler`: mit dem ersten Stand des Haltens alle 22 Tests von oben und `leiste_halten` (damals 9 Prüfungen), 547 Prüfungen, alle grün; mit dem endgültigen Stand die 13 Tests zu Leiste, Fenstern und Suche noch einmal, 264 Prüfungen, alle grün (`leiste_halten` 12, `leiste_ansicht` 26, `leiste_ebene` 30, `leiste_farben` 13, `leiste_geraete` 9, `aufteilung` 30, `neue_fenster` 6, `fenster` 20, `ziehen` 22, `suche` 33, `ausblenden` 35, `fokus` 21, `klick` 7).

**Befunde:**
1. **Sway stürzte ab (SIGABRT), als eine Aufnahme bei ausgeschalteten Bildschirmen begann** (nach 10 min ohne Eingabe schaltet der Daemon sie aus). Die Sitzung startete von selbst neu. Der Trailer bewegt deshalb zuerst den Zeiger. Nur einmal in der VM gesehen, Ursache in Sway bzw. wlroots nicht weiter verfolgt.
2. **Die Leiste sprang beim Wechsel des Desktops** (gebaut, siehe „Die Leiste hält ihre Lage“ oben). Sie steht mittig, und rechts ist sie bei einer Website breiter (Domain und Stern) als bei einer App, mit Wikipedia gegen eine App 74 px. Wechselte man per Klick zwischen solchen Desktops, glitten die Bilder unter dem Zeiger weg, und ein zweiter Klick an derselben Stelle traf daneben (geprüft: ein Rechtsklick direkt nach dem Wechsel öffnete kein Menü). So begann es im Trailer mit Wikipedia: Ein Klick verfehlte die Leiste, die nächsten trafen an alten Stellen nichts Sinnvolles.
3. **Zeiger in der Aufnahme:** 53 von gut 1200 Bildern mit Zeigerbewegung kamen mehr als 34 ms nach dem vorigen (bis 250 ms), fast alle, während gerade ein Fenster neu zeichnete. Einen Teil davon verursacht der Rekorder selbst.

**Ungetestet:** echte Hardware mit Grafikkarte (der Trailer zeigt die VM ohne). Die zwei Striche nebeneinander sind nur auf Bildern der VM-Tests geprüft. Seit 3s geprüft: der ganze VM-Lauf mit dem Umlegen in einem Schritt (78 von 78 grün) und das Halten der Leiste bei offenem Ein/Aus-Menü und am Bildschirmrand.

## 3r. Werbeblocker lädt seine Listen wieder (Befund vom 10.12.)

Deine Antwort: „Ja, reparieren“. Stand 10.12.: gebaut auf Branch `werbeblocker` (von main 526ad85), in der Test-VM geprüft und **auf main** per Fast-Forward („Ja, auf main“, `make test` 2444 grün, 3 übersprungen); in deiner Anzeige-VM noch nicht.

- **Befund** (beim Zurücksetzen der Test-VM gesehen): Seit 8.12., 00:26 UTC schlug jede Aktualisierung fehl, in `vm-fehler` 92-mal. Die URLhaus-Liste in der Fassung für uBlock/AdGuard (`urlhaus-filter-ag-online.txt`) war auf 21 MB gewachsen, über die Grenze von 16 MiB je Liste. Weil eine Liste fehlte, lud der Werbeblocker keine neu (so gewollt: lieber die bisherige, vollständige Sperrliste); in Kraft blieb die vom 8.12. Auf einem echten Gerät wäre es genauso. Der VM-Test `test_werbeblocker` hätte es gezeigt, er lief als Netz-Test in den letzten Gesamtläufen aber nicht mit.
- **Gemessen** (in der VM): 200 068 Zeilen, davon 197 906 Regeln mit Pfad (`||host/pfad`), 1 529 IP-Adressen und nur 627 Regeln `||domain^`. Nur die übernimmt der Werbeblocker im DNS (624 Domains). Die übrigen Listen haben höchstens 2,2 MB (EasyList).
- **Jetzt** lädt er URLhaus in der Fassung für AdGuard Home (`urlhaus-filter-agh-online.txt`, gleicher Host): 41 KB, dieselben Regeln `||domain^`, daraus dieselben 624 Domains (in der VM verglichen). Grenze, Regeln und Ablauf bleiben (`adblock.py`, `docs/security.md`).
- **Tests:** Unit-Tests `test_adblock.ListenTest` (2), `make test` 2444 OK. In der Test-VM: Aktualisierung in 2 s, 98 550 Domains aus 9 Listen, darunter die aus URLhaus; `test_werbeblocker` 22 von 22 grün.
- **Bleibt:** Fällt eine Liste aus (zu groß, verschoben, Server weg), lädt er weiterhin keine neu. Das zeigt nur das Journal; der Selbsttest prüft nur, dass die Sperrliste nicht leer ist.

## 3s. Leiste bei Ein/Aus und am Rand, Gesamtlauf, Wayland der Programme (10.12. abends)

Deine Worte: „weiter“; entschieden habe ich selbst, die Gründe stehen hier. Stand 10.12. abends: gebaut auf Branch `leiste-rand` (von main ede2f2a) und in der Test-VM geprüft; seit 21.12. auf main (Fast-Forward mit 3zh). In deiner Anzeige-VM seit 10.12., 19:49 (frisch aufgebaut, siehe unten).

**Gesamtlauf aller VM-Tests auf main** (10.12., 15:59–16:45, Stand ede2f2a mit 3p, 3q und 3r, Test-VM ohne Bildschirm, cog `+onehumanity16`, Anzeige-VM aus): **78 von 78 grün, 2437 Prüfungen**, darunter der echte Neustart (h3_neustart) und der Gerätestart (m7). Wie immer ohne m1, user_profil und die Tests, die echte Hosts erreichen (u2, a4, werbeblocker, sprung). m7 brauchte bis zur Shell 8,48 s (zuletzt 5,8 bis 7,9 s); der Mac lagerte dabei 2,9 GB aus, die geteilte Dev-VM lief mit.

**Neu geprüft: Die Leiste hält ihre Lage auch bei Ein/Aus und am Rand** (`test_leiste_halten`, jetzt 23 Prüfungen statt 12):
- **Ein/Aus:** Klick auf das Feld einer Website; das Dock wird breiter und steht neben der Mitte. Dann Klick auf Ein/Aus: Das Dock rückt nicht, das Menü liegt links neben dem Knopf. Ein zweiter Klick an derselben Stelle schließt es und löst nichts aus. Noch einmal auf, dann geht der Zeiger: Die Leiste bleibt stehen, solange das Menü offen ist, und gleitet in die Mitte, wenn es nach 8 s schließt.
- **Rand:** Mit 16 Favoriten (vom Test geschrieben, danach wiederhergestellt) ragte das gehaltene Dock 141 px über den Rand. Es endet 12 px davor, die Felder rücken genau um den Überstand, ohne Zeiger steht es wieder mittig.
- `zeiger.py pfad` nimmt dafür die Punkte nach und nach von stdin; der Test misst zwischen den Schritten.

**Gefunden und behoben: Ein zweiter Klick auf Ein/Aus konnte „Neu starten“ treffen** (auf dem ersten Bild des neuen Tests gesehen; `shell.js`: `energieFest`, `energiePlatz`):
- **Befund:** Passte die Pille nicht neben das Dock, rückte das Dock dafür zur Seite (so seit 7.12.). Danach lag ein Eintrag des Menüs unter dem Zeiger statt des Knopfs, in der VM „Sperren“. Der Zeiger liegt dann 32 px plus das Rücken links vom Knopf; ab 133 px Rücken liegt „Neu starten“ darunter. Gerechnet: Bei 1280 Punkten Breite (Full HD mit 150 %) und acht Favoriten rückt das Dock 135 px. Ein zweiter Klick zum Schließen hätte das Gerät ohne Rückfrage neu gestartet. Nachgestellt ist nur der Fall mit „Sperren“; „Neu starten“ ist gerechnet, die Tests drücken es nie.
- **Jetzt:** Liegt der Zeiger beim Öffnen auf der Leiste, rückt das Dock nicht. Passt die Pille nicht daneben, liegt das Menü wie auf sehr schmalen Bildschirmen neben dem Knopf über der Leiste, mit einem weichen Rand zur Seite hin. „Sperren“ steht immer direkt am Knopf, „Ausschalten“ am weitesten weg. Ein Doppelklick auf den Knopf schließt das Menü nicht gleich wieder: Die Sperre von 450 ms gilt jetzt auch für den Knopf selbst.
- **Selbst entschieden:** (1) Nicht rücken statt einer Rückfrage vor „Neu starten“: Die Gefahr kam allein vom Rücken, und eine Rückfrage wäre ein Schritt mehr (Abläufe schlank). (2) Ohne Zeiger auf der Leiste (etwa mit der Tastatur geöffnet) rückt das Dock wie bisher; dann liegt nichts unter dem Zeiger. (3) Der weiche Rand, weil über der Leiste neben „Ausschalten“ ein Streifen des halb verdeckten Elements stehen blieb (das „ד der Adresse).
- **Tests:** Unit-Test `test_leiste_desktops.test_ein_aus_rueckt_nicht_unter_dem_zeiger`, `make test` 2445 OK. `test_g1` prüft jetzt, dass das Dock stehen bleibt (vorher „höchstens etwas zur Seite“). VM-Tests in `build/vm-fehler` mit dem neuen Stand: `leiste_halten` 23, `g1` 54, `ausblenden` 35, `leiste_ansicht` 26, `leiste_farben` 13, `leiste_ebene` 30, `skalierung` 35, `leiste_geraete` 9, zusammen 225 Prüfungen, alle grün. Bilder: `artifacts/leiste-halten-4-menue.png` (Menü neben dem Knopf, der Zeiger darauf), `leiste-halten-4-menue-zeiger-weg.png`, `leiste-halten-4-mitte.png`, `leiste-halten-5-rand.png`, `leiste-halten-5-mitte.png`.

**Geprüft: Was Desktop-Programme über Wayland bekommen** (offen seit 3i: Legt flatpak einen Sicherheitskontext an, und hält Sway sich daran?):
- **Ergebnis:** Ja. `flatpak run` (1.16.6) gibt jeder Instanz einen eigenen Wayland-Socket mit Sicherheitskontext (`wp_security_context_v1`); Sway nimmt die Verbindung von mpv über `/run/user/1001/.flatpak/wl/…` an (gesehen mit `ss` im Netz-Namespace von mpv). Vor solchen Clients verbirgt Sway 1.10.1 17 Protokolle: Bildschirm aufnehmen, Tastatur und Maus vortäuschen, Eingabemethode, Tastenkürzel abfangen, Ebenen über Leiste und Sperre, Zwischenablage mitlesen, fremde Fenster sehen und steuern, Sperre, Gamma, Bildschirme einstellen und abschalten, eigene Eingabegeräte und Sicherheitskontexte, dazu das harmlose `xdg-output`. In der Sandbox von mpv sieht ein Client 30 Protokolle, auf dem Socket der Sitzung 47. Das eigene Fenster mit Tastatur und Maus geht normal.
- **Web-Kacheln:** Die Seitenprozesse (WPEWebProcess) erreichen Sway gar nicht: In ihrer Sicht liegt kein Socket der Sitzung, und in ihrem eigenen Netz-Namespace hat Sway keine Verbindung (die Sockets einer Verbindung liegen im Namespace des Clients, auch der von Sway; so bei mpv gesehen). cog selbst spricht über den Socket der Sitzung und sieht alle Protokolle.
- **Selbst entschieden:** cog bleibt so. Ein eigener Socket mit Sicherheitskontext ginge auch für cog (der Daemon müsste ihn wie flatpak über Wayland anlegen), brächte aber wenig, solange ein übernommener cog den Sway-IPC-Socket öffnen kann (`docs/security.md`, offener Punkt 1).
- **Nebenbei:** Sway 1.10.1 zeigt den Sicherheitskontext nicht in `get_tree`; die Felder `sandbox_*` kennt diese Fassung noch nicht (nicht im Programm enthalten). Geprüft wird deshalb mit einer eigenen Sonde.
- **Tests:** Sonde `tests/vm/wayland_globale.py` (nur Standardbibliothek). `test_programme4` fragt über den Socket, den mpv in seiner Sandbox sieht (als root über `/proc/<pid>/root`), mit Gegenprobe über den der Sitzung: 4 neue Prüfungen, 63 grün. `test_m4` prüft die Seitenprozesse: 1 neue Prüfung, 79 grün. Danach in der Test-VM die Desktop-Programme wieder aus, mpv und flatpak entfernt. `docs/security.md`: Zeile „Programm-Kacheln“, offene Punkte 1 und 19.

**Anzeige-VM frisch aufgebaut** (10.12., 19:49; deine Worte: „das war nicht der neuste stand und resette den speicher mal von der vm“). Darin lief noch der Stand vom 8.12. mit cog `+onehumanity12` und Größe 150 %. Selbst entschieden:
1. **Neu aufgebaut, nicht nur die Daten gelöscht:** neuer Seed aus `leiste-rand` (Profil dev, also 3p bis 3s mit cog `+onehumanity16`), leere Platte. Die alte Platte samt Seed liegt unbenutzt in `build/vm-zeigen/alt-2026-12-10/` (2,7 GB); gelöscht ist nichts.
2. **Wie beim Trailer 8 Kerne und 6 GB** statt 4 und 4, im Vollbild ohne EDID, nach dem Start der Sitzung 1920 × 1080 @ 60 Hz. Die Test-VM ist dafür aus (Speicher des Macs).
- **Geprüft:** 1920 × 1080, Skalierung 1, 4,9 GB frei, Selbsttest 24 von 24, kein Prozess vom Kernel beendet.
- **Bemerkt:** Im Profil dev startet der Seed die Oberfläche nicht (das macht sonst `make vm-session`) und es gibt keine Einrichtung. Die Uhr steht deshalb auf UTC, bis man die Zeitzone in den Einstellungen wählt.

**Ungetestet:** echte Hardware; das Ein/Aus-Menü mit der Tastatur geöffnet (dann rückt das Dock wie bisher); ob der weiche Rand Klicks abfängt (nach CSS ja, nicht eigens geprüft). In der Form „breit“ ändert sich nichts: Dort rückt nur die Mitte, und die liegt nicht unter dem Zeiger (`test_g1`).

## 3t. Bedienung: Fenster nach oben und unten, Websuche zuerst, Zurück immer da, Rechtsklickmenü (Wunsch vom 10.12. abends)

Deine Worte: „Pfeiltastenfenster bewegen schon sehr gute Idee, aber es geht aktuell nur mit links und rechts. Mit oben und unten wäre noch nicht verkehrt“, „wenn man Text eingibt, den es nirgendwo findet, soll es eine Websuche machen und nicht im App Store“, „Wir brauchen noch eine Zurücktaste“, „ein Rechtsklickmenü, damit wir Bilder und Dateien eventuell runterladen können oder Text kopieren können, reicht da. Aber es soll auch sehr simpel gehalten sein.“ Entschieden habe ich selbst, die Gründe stehen hier. Stand: Branch `bedienung` (von `leiste-rand`, enthält also 3s), in der Test-VM geprüft; nicht auf main. In deiner Anzeige-VM seit 10.12., 22:38 (siehe unten).

**Oben und unten** (Super+↑/↓, Ersatz Strg+Alt+↑/↓; `kachel.verschieben oben|unten`, `layout.nachbar`):
- Die aktive Kachel geht ins Feld direkt darüber bzw. darunter: das nächste in dieser Richtung, das sich waagrecht mit ihrem überschneidet; bei mehreren das mit der größten Überschneidung, dann das linke. Liegt dort eine Kachel, tauschen beide den Platz, wie bei ←/→.
- **Selbst entschieden:** Gibt es in der Richtung kein Feld (Hälften, Spalten, obere Reihe nach oben), passiert nichts. Anders als ←/→ läuft es nicht ringsum: Oben und unten sind Stellen auf dem Bildschirm, keine Reihenfolge. Eine Kachel springt also nie überraschend von ganz unten nach ganz oben.
- **Tests:** `tests/unit/test_oben_unten.py` (reine Funktion für alle Layouts, Befehl, Bindungen); neu `tests/vm/test_oben_unten.py` mit den echten Tasten über Sway.

**Websuche zuerst** (`suche.py`): Mit Eingabe stehen am Ende der Vorschläge „Im Web suchen“ und dann „Im App-Store suchen“ (vorher umgekehrt). Findet die Suche sonst nichts, sucht Enter also im Web. Der Store bleibt einen Pfeil darunter. Tests: `test_suche.py`, `test_store_kachel.py`; VM: `test_suche`, `test_a5`.

**Zurück immer da** (`shell.js`): Der Knopf „←“ am aktiven Fenster in der Leiste erschien bisher nur, wenn Zurück ging, und war darum meist unsichtbar; man fand ihn nicht, wenn man ihn brauchte. Jetzt steht er immer da, blass, solange es nichts davor gibt (Titel „Zurück: noch nichts davor“, `aria-disabled`, ein Klick tut nichts). Nur bei Desktop-Programmen nicht: Dort gehört Zurück dem Programm. Alt+←, die Maustaste Zurück und Wischen gab es schon (3n). VM: `test_a5` prüft den blassen Knopf. **Der Preis:** Das Dock wird um den Knopf breiter (in `test_g1` 30 px). Bei 1280 Punkten Breite, einer Kachel und dem Datum passt die Ein/Aus-Pille nicht mehr rechts daneben (7 px fehlen); das Menü liegt dann neben dem Knopf über der Leiste, wie 3s es für diesen Fall vorsieht. Gefunden im Gesamtlauf (`test_g1`, 2 Prüfungen); der Test schaltet für die Pille jetzt das Datum aus.

**Rechtsklickmenü** (cog-Patch 0017, Paket `+onehumanity17`; Einzelheiten in `docs/webview.md`, „Kontextmenü“, Sicherheit in `docs/security.md`):
- **Inhalt, sehr simpel:** höchstens drei Einträge, nur wo sie passen: „Kopieren“, wenn Text markiert ist; „Bild herunterladen“ auf einem Bild; „Link herunterladen“ auf einem Link. Passt keiner, kommt kein Menü. Bedienung mit Maus, Pfeiltasten und Enter, Esc.
- **Wohin:** in Dateien › Eingang, ohne Frage nach dem Ort (ein Schritt weniger, Abläufe schlank). Gleiche Namen bekommen „(2)“ usw., nichts wird überschrieben. Keine Erfolgsmeldung: Die Dateien-Kachel zeigt die Datei, sobald sie da ist.
- **Selbst entschieden:** (1) Nur Web-Kacheln laden herunter. Bei Apps ginge der Download am Inhaltsfilter der App vorbei. (2) Downloads, die eine Seite selbst anstößt, lehnt cog ab: kein Download ohne Klick des Nutzers. (3) Kein Herunterladen per Linksklick auf einen Download-Link; nur über das Menü. (4) Kein „Einfügen“, kein „Link öffnen“: Strg+V und der Klick gibt es schon.
- **Gefunden (WPE 2.48, betrifft auch main und deine Anzeige-VM):** WPE zeigt zu einem Rechtsklick nie ein Menü, wartet danach aber für immer darauf und verwirft bis dahin jeden Mausklick der Kachel. Nach einem Rechtsklick auf eine Website nahm die Kachel also nur noch die Tastatur an. In der Test-VM nachgestellt (Linksklick kommt an, Rechtsklick kommt an, Linksklicks danach nicht mehr) und in der WebKit-Quelle gefunden (`WebContextMenuProxyWPE::show` ist leer, `m_waitingForContextMenuToShow` setzt nichts zurück). In WebKit main ist das behoben.
- **Darum:** cog behält die rechte Taste über der Seite und zeichnet das Menü selbst. Die Seite bekommt keinen Rechtsklick. Ausnahme Leiste und Dateien, die eigene Rechtsklickmenüs haben (`ONEHUMANITY_COG_RECHTSKLICK=seite`, nur vom Daemon gesetzt): Dort bekommt die Seite die Taste, und ein Skript von cog in eigener Welt verhindert bei jedem `contextmenu` das Menü von WebKit. **Verworfen:** dieses Skript für alle Seiten. In das leere erste Dokument einer Webview kommen keine Skripte, ein Rechtsklick dorthin hängte die Maus wieder.
- **Der Preis:** Websites mit eigenem Rechtsklickmenü (Web-Office, Karten) und Spiele mit der rechten Taste bekommen ihn nicht mehr. Vorher bekamen ihn zwar alle Seiten, aber auf jeder, die ihn nicht selbst abfing, war danach die Maus weg.
- **Beim Testen gefunden und behoben:** (a) WebKit hält Copy auch dann für möglich, wenn nach einem Klick ins Leere nur der unsichtbare Cursor im Text steht. „Kopieren“ stand deshalb fast immer im Menü. Jetzt muss auch Unselect gehen, also eine echte Markierung da sein. (b) Was unter dem Zeiger liegt, meldet WebKit nur bei einer Bewegung. Nach einer neuen Seite unter dem stehenden Zeiger hätte das Menü Bild oder Link der Seite davor angeboten. Jetzt gilt das erst wieder nach einer Bewegung. (c) WebKit lädt in `Name.wkdownload` und ersetzt eine vorhandene Datei dieses Namens (in der Quelle gefunden, in der Test-VM mit dem cog davor nachgestellt: Die Datei lag danach als `Name.wkdownload~` daneben). Ein Name zählt jetzt auch dann als vergeben.
- **Tests:** `tests/unit/test_downloads.py` (17: Zeile von cog, Ordner nur für Web-Kacheln, rechte Taste nur für Leiste und Dateien), `make test` grün. Test-VM mit dem fertigen Paket: `test_kontextmenue` 74/74, `test_oben_unten` 9/9, `test_g1` 55/55, dazu grün `test_cog_paket`, `test_dateien_neu`, `test_dateien_kopieren`, `test_a5`, `test_suche`. Gesamtlauf aller 78 VM-Tests davor (cog noch ohne (c), ohne `test_oben_unten`): 2457 Prüfungen, 2 rot in `test_g1` (siehe „Zurück immer da“). Bilder: `artifacts/kontextmenue-kopieren.png`, `kontextmenue-bild.png`.

**In deiner Anzeige-VM** (10.12., 22:38; deine Worte: „Ja, einspielen“): Stand von `bedienung` mit `vm/deploy.sh` eingespielt (cog `+onehumanity16` → `+onehumanity17`); Daten und Einstellungen bleiben dabei. Danach wie bei 3s sichtbar neu gestartet: Vollbild ohne EDID, 8 Kerne, 6 GB, 1920 × 1080 @ 60 Hz.
- **Geprüft** (nur nachgesehen, dort keine Tests): `shell.js` gleich dem Branch, Skalierung 1, 4 GB frei, Selbsttest 24 von 24, kein Prozess vom Kernel beendet.
- **Bemerkt:** Das erste Einspielen brach ab, bevor etwas übertragen war: ssh meldete einen geänderten Host-Schlüssel. Ursache ist `vm/ssh.sh`: ssh trennt den Wert von `UserKnownHostsFile` an Leerzeichen (die Option nimmt mehrere Dateien), und der Pfad des Haupt-Checkouts enthält „Application Support“. Mit absolutem `OUT` (nötig beim Einspielen aus einem Worktree) las und schrieb ssh deshalb `~/Library/Application`, und darin stand noch der Schlüssel der alten Platte (Fingerabdruck verglichen mit `build/vm-zeigen/alt-2026-12-10/known_hosts`; die VM zeigte genau den Schlüssel aus ihrer eigenen `known_hosts`). Eingespielt habe ich über einen Pfad ohne Leerzeichen (Symlink auf `build/vm-zeigen`), ssh prüfte dann gegen die richtige Datei.
- **Behoben** (deine Worte: „Ja, beheben“): `vm/ssh.sh` und `tests/vm/test_m1_base.sh` setzen den Pfad für ssh selbst in Anführungszeichen (`ssh_config(5)`: so dürfen Werte Leerzeichen enthalten). Mit `ssh -vvv` gegen die Test-VM geprüft: vorher las ssh `~/Library/Application`, nachher `build/vm-fehler/known_hosts`, auch bei strenger Prüfung. Grün: relativer und absoluter Pfad, `test_m1_base.sh` mit absolutem Pfad (15/15), Einspielen aus dem Worktree. `~/Library/Application` (vier Schlüssel lokaler VMs) liegt im Papierkorb und entstand seitdem nicht wieder. Andere Checkouts haben die Korrektur erst nach dem Merge; bis dahin legen dort Aufrufe mit absolutem Pfad die Datei wieder an.

**Ungetestet:** echte Hardware und echtes Netz; ein Rechtsklick in Leiste oder Dateien, bevor ihre Seite geladen ist (dann könnte die Maus dieser Webview wie vorher hängen; die Seiten laden in Bruchteilen einer Sekunde); Super+↑/↓ in der VM (gedrückt habe ich den Ersatz Strg+Alt+↑/↓; dass beide an denselben Befehl gebunden sind, prüft `test_oben_unten.test_befehl_und_tasten`).

## 3u. Fenster greifen und verschieben, „+“ sofort, bis neun Felder, Leiste ohne Adresse (Wunsch vom 11.12.)

Deine Worte: „dieses Grau, was du da drüber legst, wenn man auf das Plus geht, das finde ich auch nicht so gut. Vielleicht dann doch gleich die View anpassen“, „man sollte auch Views machen können mit mehr als 4 Fenstern“, „sowas wie eine Kopfleiste an den Fenstern. Oder irgendwas Greifbares, damit man die einfach so verschieben kann“, „Navigationsbuttons und vielleicht auch eine kleine URL-Ansicht. Aber vielleicht auch erst, wenn man oben an der Kante hovert“, „die URL unten in der Fußzeile … finde ich so überflüssig. Genauso auch das mit dem Zurück-Button da unten drin“, „manche Fenster, wenn sie zu klein sind, skalieren dann nicht mehr richtig … Das müsste man nochmal testen.“ Entschieden habe ich selbst, die Gründe stehen hier. Stand: Branch `kopfleiste` (von `bedienung`, enthält also 3s und 3t), in der Test-VM geprüft; nicht auf main. In deiner Anzeige-VM seit 11.12., 10:08 (deine Worte: „In Anzeige-VM einspielen“; cog `+onehumanity18`).

**„+“ legt die Ansicht gleich um** (`core.neues_fenster`, `suche.neues_fenster`): Ist kein Feld frei, wächst die Aufteilung bei Super+N und „+“ in der Leiste sofort, etwa von drei Spalten zu Vierteln. Die Fenster rücken, die Suche liegt im neuen Feld, als wäre das Fenster schon da. Die graue Vorschau über dem Bildschirm (Ebene, `leiste.vorschau`) gibt es nicht mehr. Im Bild der Leiste (Desktops im Kleinen) zeigt „+“ unter dem Zeiger weiter, wohin es geht; das verdeckt nichts.
- **Selbst entschieden:** Kommt nichts in das neue Feld (Esc, Klick daneben), wird die Ansicht wieder wie vorher, mit denselben Feldern. Sonst bliebe nach jedem abgebrochenen „+“ ein leeres Feld stehen. Hat sich inzwischen etwas geändert (anderes Layout, ein Fenster mehr oder weniger), bleibt sie, wie sie ist. Ein zweites „+“ bei offener Suche wächst nicht noch einmal.

**Mehr als vier Fenster** (`layout.py`): Nach den Vierteln kommen Sechstel (3 × 2) und Neuntel (3 × 3), auch über `layout.setzen sixths|ninths` und Super+Strg+6/7.
- **Selbst entschieden:** (1) Sechstel und Neuntel nur, solange jedes Feld mindestens 320 × 200 Punkte groß bleibt (`layout.MIN_FELD`), sonst wie bisher ein weiterer Desktop. Bei 1280 × 800 ist ein Neuntel 410 × 233 groß. (2) Beim Wachsen ziehen die Fenster in die Felder, die ihre bisherigen am meisten überdecken (`layout.umziehen`), das Neue kommt in die Lücke: bei Hälften → Spalten in die Mitte, bei Vierteln → Sechsteln oben in die Mitte. So springt kein Fenster quer über den Bildschirm. (3) Nicht mehr als neun Felder. Kleiner als ein Neuntel lässt sich eine Website kaum noch lesen; ein weiterer Desktop ist dann besser.

**Kopfleiste am Fenster** (cog-Patch 0018, Paket `+onehumanity18`; Einzelheiten in `docs/webview.md`, „Kopfleiste“, Sicherheit in `docs/security.md`, Punkt 38):
- **Erscheinen:** Zeiger an die Oberkante eines Fensters (er ruht 0,18 s in den obersten 6 px) oder auf den kleinen Griff im Abstand darüber. Für Fenster oben am Bildschirm reicht es so, den Zeiger nach oben zu werfen. Sie geht 0,45 s, nachdem der Zeiger sie verlassen hat.
- **Inhalt:** links ←, → und ↻, in der Mitte die Domain (bei http blass „· unverschlüsselt“), rechts ×. System-Kacheln und Apps zeigen ihren Namen. ← und → sind blass, wenn es nicht weitergeht.
- **Greifen:** Ziehen an der Leiste (nicht an einem Knopf) oder am Griff legt das Fenster in ein anderes Feld; liegt dort eins, tauschen sie wie beim Alt+Ziehen. Esc bricht ab, Doppelklick zeigt das Fenster allein.
- **Selbst entschieden:** (1) cog zeichnet die Leiste, als eigene Fläche über der Seite. Die Seite sieht sie nicht und kann sie nicht verdecken, und die Domain kommt aus WebKit, nicht aus dem Titel. Eine Leiste in der Ebene müsste der Daemon über jedes Fenster legen und bei jedem Zug mitbewegen, und die Domain käme nur über ihn. (2) Nur beim Zeigen, nicht immer: dein Wunsch, und jedes Fenster behält seine ganze Fläche. Der Preis: Eine Seite kann eine Leiste mit falscher Domain nachmalen, die immer steht; die echte erscheint beim Zeigen darüber. (3) Den Namen statt der Domain zeigt cog nur, solange die Seite nicht aus dem Netz kommt. Navigiert eine App zu einer Domain aus ihrem Manifest, steht dort die Domain. (4) Meldungen an den Daemon gehen über eine eigene Pipe, nicht über stderr: Dorthin kann auch ein Prozess von WebKit schreiben. (5) Der Griff: Die Oberkante ist nur 6 px hoch und liegt bei Fenstern oben am Bildschirm an dessen Rand. Der Griff im Abstand ist ein zweites Ziel, das man leichter trifft. (6) Keine Leiste in Fenstern unter 96 px Höhe oder 80 px Breite; schmaler als 170 px nur ← und ×.
- **Beim Testen gefunden und behoben:** (a) Hielt der Zeiger gleich nach dem Eintreten an der Kante an, kam keine Leiste, weil cog nur Bewegungen auswertete. (b) Eine App, die zu einer Domain ihres Manifests navigiert hatte, zeigte noch ihren Namen (daher (3)).

**Leiste ohne Adresse und Zurück** (`leiste.py`, `shell.js`): Das aktive Fenster unten in der Leiste (Farbfeld, Domain, „←“, „×“) ist standardmäßig aus. Das alles hat jetzt jedes Fenster in seiner Kopfleiste, dort, wo man hinschaut. Gespeicherte Anordnungen bleiben (Fassung 3 → 4), nur dieses Element geht einmal aus; in Einstellungen › Leiste lässt es sich wieder einschalten.

**Kleine Fenster** (dein Befund), nachgemessen mit Testseiten in der Test-VM:
- **Die Breite stimmt:** In jeder Aufteilung bis zum Neuntel melden Seiten genau die Breite ihres Fensters (`innerWidth`), und Media Queries greifen (bei 622 px die Regeln für höchstens 800 px).
- **Rechner (unser Fehler, behoben):** Seine Breite war 62 % der Höhe. Im Neuntel fehlten oben die Anzeige und unten „0 , =“, im Viertel stieß „=“ an den Rand. Jetzt folgt die Breite der Höhe so, dass alles passt; unter 340 px Höhe werden die runden Tasten Pillen. Die anderen System-Seiten passten schon ins Neuntel.
- **Websites mit fester Mindestbreite** (etwa `min-width: 1100px` oder `<meta name="viewport" content="width=1024">`): Sie werden nicht verkleinert, sondern rechts abgeschnitten, mit einem dünnen Scrollbalken unten. WPE verhält sich wie ein Desktop-Browser und beachtet `viewport` nicht. Das ist vermutlich, was du gesehen hast. **Nicht gebaut:** automatisch verkleinern, wenn eine Seite breiter ist als ihr Fenster (Zoom in cog). Das ginge, macht in kleinen Feldern aber die Schrift winzig; das entscheidest du.

**Tests:** Unit: `test_kopfleiste` (29), `test_layout`, `test_leiste`; `make test` 2511 grün. Test-VM: `test_kopfleiste` 25/25, `test_a2` 75/75, `test_rechner_klein` 8/8 (neu; mit dem alten CSS 3 rot), `test_leiste_ansicht` 24/24, `test_a5` 37/37, `test_leiste_farben` 13/13. **Gesamtlauf** (Test-VM frisch gestartet, Anzeige-VM aus): 80 VM-Tests mit echtem Neustart, 2474 Prüfungen; wie am 10.12. ohne `m1`, das Profil user und die vier Tests, die echte Hosts erreichen. 11 rot in 7 Tests, alle mit Erwartungen von vor 3u: das Neue in der Mitte statt am Ende (`fenster`, `suche`), sieben statt fünf Aufteilungen (`e5`), das aktive Fenster unten aus (`g1`, `f3`, `leiste_halten`), der Griff am oberen Rand (`design`). Angepasst, danach alle sieben grün; dazu `test_kontextmenue` 74/74 und `test_oben_unten` 9/9 (3t, fehlten in der Liste des Gesamtlaufs). Bilder: `artifacts/kopfleiste-1-kante.png` bis `kopfleiste-5-notizen.png`, `rechner-klein-1-neuntel.png` bis `rechner-klein-3-voll.png`, `leiste-ansicht-4-plus.png`.

**Ungetestet:** echte Hardware; Berührung (die Test-VM hat keinen Touchscreen, und die Kopfleiste reagiert nur auf den Zeiger); Skalierung über 1 (cog zeichnet die Leiste mit der Skalierung der Ausgabe, geprüft nur bei 1). Desktop-Programme haben keine Kopfleiste, sie laufen ohne cog.

## 3v. Basis, Dateien in Web-Apps, Leiste-Ort, Felder teilen, Demo im Browser (Wünsche vom 11.12. mittags)

**Deine Worte (gekürzt):** Die VM im Browser testen, als GitHub-Page mit dem Projekt verlinkt? Worauf basiert das Projekt, in welcher Sprache (Frage eines Kollegen)? Die Fußleiste hat immer weniger Funktion: Ort in den Einstellungen wählbar (links, rechts, oben, unten). Den Desktop dynamisch erweitern: irgendwo hinklicken, und das neue Fenster kommt dorthin; eigene Ansichten aus Koordinaten, vielleicht nicht rechteckig. Alles responsive. Am meisten schmerzt: In Web-Apps (z. B. einem Bildeditor) lassen sich keine lokalen Dateien öffnen. „Und wenn unsere Basis dafür nicht sich eignet, dann müssen wir die Basis neu machen. Das müssen wir frühzeitig jetzt entscheiden, bevor wir groß weiterbauen.“

**Befund Hochladen** (aus Code und Doku; in der VM nicht neu nachgestellt, weil die Anzeige-VM in Gebrauch war)
- Der Teil in cog ist fertig: Patch 0001 (6.12., K2 und K3, Probe 40 von 40), in jedem unserer Pakete, also auch in `+onehumanity18`.
- Der Teil im Daemon (K4: Dateien-Seite im Modus „Auswählen“ über der Kachel, Kopie in den Upload-Ordner, Antwort an cog) ist seit dem 7.12. pausiert und nie gebaut. Der Daemon gibt cog `--file-chooser-fd` und `--file-chooser-dir` nicht mit; cog bricht jede Auswahl deshalb sofort ab.
- Speichern: nur „Bild herunterladen“ und „Link herunterladen“ per Rechtsklick (3s). Was die Seite selbst herunterlädt (Export-Knopf, `<a download>`), lehnt cog ab, auch nach einem Klick des Nutzers.
- „File System Access“ (`showOpenFilePicker` usw.) gibt es nur in Chromium, nicht in WebKit (auch nicht in Safari). Web-Apps fallen dann auf `<input type=file>` und Downloads zurück.
- **Ergebnis:** Für Öffnen und Speichern eignet sich die Basis. Es fehlen unser Teil K4 und eine Änderung an cog für Downloads nach einem Klick.

**Der eigentliche Schwachpunkt der Basis: Sicherheitsupdates** (Debian Security Tracker und packages.debian.org, gelesen am 11.12.)
- `wpewebkit`: trixie 2.48.3-1, keine Zeile für trixie-security; viele Lücken mit „vulnerable (no DSA, ignored)“, grob 176 (aus der Seite gezählt, nicht genau). Bekannt seit dem 6.12. (`docs/security.md`, Punkt 29), damals bewusst in Kauf genommen.
- `webkit2gtk` (dieselbe Engine): trixie-security 2.54.3-1~deb13u1. `chromium`: trixie-security 156.0.8078.149-1~deb13u1.
- `gtk4-layer-shell` 1.0.4-2 gibt es in trixie (`libgtk4-layer-shell0`, `gir1.2-gtk4layershell-1.0`); in der Probe unten in der VM installiert und geprüft.

**Möglichkeiten**
- **A – bei cog bleiben:** K4 und Downloads nach einem Klick bauen, geschätzt etwa 2 Tage. Die Engine bleibt ohne Sicherheitsupdates.
- **B – eigener Starter mit WebKitGTK statt cog:** dieselbe Engine, mit Updates von Debian. GTK bringt Dateiauswahl, Downloads, Popups, Zwischenablage und Skalierung mit; viele der 18 Patches (rund 4000 Zeilen C) fallen weg. Leiste, Ebene und Suche über gtk4-layer-shell, die Kopfleiste als GTK-Leiste über der Seite. Geschätzt 1½–2 Wochen samt K4 und Tests. RAM und Tempo ohne GPU: in der Probe unten gemessen.
- **C – Chromium für Web-Kacheln:** Updates und die beste Verträglichkeit mit Web-Apps, aber zwei Engines (System-Seiten und Apps bleiben auf WebKit), kein Layer-Shell, die Kopfleiste müsste die Ebene zeichnen. Je Kachel ein Profil kostet laut H1 etwa so viel RAM wie cog. Der größte Umbau.
- **Probe für B:** von dir gewählt („Erst WebKitGTK-Probe“), am Nachmittag gemacht, Ergebnis gleich unten. Bis zur Entscheidung keine neuen cog-Patches.

**Probe B: WebKitGTK statt cog** (11.12. nachmittags, Test-VM; Skript `tests/vm/probe_webkitgtk.py`, Probe-Starter `tests/vm/probe_gtk_kachel.py`; Rohdaten `artifacts/webkitgtk-probe.txt`; Bilder `artifacts/gtk-probe-1-kachel.png`, `-2-leiste.png`, `-3-kopfleiste.png`)
- **Aufbau:** Test-VM mit Debian 13, 4 Kernen und 3,9 GB, ohne GPU (Sway mit pixman wie in der Anzeige-VM). Eine eigene Sway-Instanz mit 1920 × 1080 läuft als `one`, die Sitzung ist dafür angehalten. Jede Kachel ist wie heute ein eigener Prozess mit eigenem Profil.
  - Verglichen: cog `0.18.5-1+onehumanity18` (WPE 2.48.3) mit WebKitGTK 2.54.3-1~deb13u1 aus trixie-security und GTK 4.18.6.
  - WebKitGTK startet ein Probe-Starter in Python (PyGObject, 246 Zeilen).
  - Dafür kamen vorübergehend 88 Pakete mit 225 MB dazu: `python3-gi`, `gir1.2-webkit-6.0`, `gir1.2-gtk4layershell-1.0`, `libgtk4-layer-shell0` und Abhängigkeiten. Genau diese 88 sind wieder entfernt: Liste aus der apt-Historie, Probelauf deckungsgleich, danach wieder 493 Pakete ohne Reste.
- **Geprüft, 22 von 22 grün:**
  - Kachel: eigenes Fenster mit eigener app_id; eigener Web- und Netzwerk-Prozess; Web-Prozess in bwrap. Die Sandbox zeigt dieselben Pfade wie die von cog, also weder `/home/one` noch einen fremden Ordner neben dem Profil.
  - Hochladen: Die Seite fragt nach einer Datei, und der Starter bekommt die Anfrage (`run-file-chooser`). Er antwortet mit einem Pfad, die Seite liest die Datei und schickt sie ab; Abbrechen geht auch. Bei cog leistet das Patch 0001. In beiden Fällen fehlt nur unser Teil im Daemon (K4).
  - Speichern: Ein Export nach Taste oder Klick landet im Ordner. WebKitGTK sagt dazu, ob der Nutzer geklickt hat (`is_user_gesture`). Ohne Klick lehnt der Starter ab, beim Blob-Download nach 1,5 s ebenso wie beim Anhang nach einer Weiterleitung. cog kann das heute nicht.
  - Leiste als Ebene über gtk4-layer-shell: 52 px unten, die Kachel bekommt den Rest. Bei cog stecken dafür rund 680 Zeilen in den Patches 0006, 0008, 0009 und 0010.
  - Kopfleiste aus GTK-Knöpfen über der Seite (←, →, ↻, Domain, ×): im Starter 62 Zeilen. Bei cog ist es Patch 0018 mit rund 730 Zeilen, selbst gezeichnet.
  - Gegenprobe: Auch eine Datei außerhalb des freigegebenen Ordners kam bei der Seite an. Der Netzwerk-Prozess läuft ohne bwrap und liest sie wohl. Die Grenze ist also nicht die Sandbox, sondern allein die Antwort des Starters: nur Dateien, die der Nutzer in Dateien gewählt hat, und nur als Kopie im Upload-Ordner (so ist K4 geplant). Bei cog nicht nachgeprüft.
- **RAM** (PSS aller Prozesse der Kacheln, 25 s nach dem letzten Fenster; Testseiten vom Probe-Server, Websites wie in H1):

| Kacheln | cog | WebKitGTK, Starter in Python | dasselbe, GTK zeichnet mit cairo | Starter in C (MiniBrowser), cairo |
|---|---|---|---|---|
| 1 Testseite | 306 MiB | 460 MiB (+50 %) | 415 MiB (+36 %) | 394 MiB (+29 %) |
| 3 Testseiten | 625 MiB | 943 MiB (+51 %) | – | – |
| 6 Testseiten | 1056 MiB | 1697 MiB (+61 %) | 1497 MiB (+42 %) | 1451 MiB (+37 %) |
| 6 Websites | 1786 MiB | 2653 MiB (+49 %) | – | – |

- **Woher der Mehrbedarf kommt** (je Kachel bei sechs Kacheln):
  - Der Prozess um die Seite (cog bzw. der Starter) braucht bei cog 35 MiB. Mit GTK sind es 121 MiB (Python, OpenGL), 88 MiB (Python, cairo) und 78 MiB (C, cairo). Python kostet also rund 10 MiB, GTK selbst gut 40 MiB. MiniBrowser hat mehr Oberfläche als unser Starter; ein eigener Starter in C läge eher etwas darunter.
  - Der Web-Prozess ist in WebKit 2.54 größer als in WPE 2.48: 135 statt 114 MiB je Testseite (+19 %), 284 statt 224 MiB je Website (+27 %). Das ist der Preis der neueren Engine und fiele mit jeder aktuellen WebKit an.
  - Der Netzwerk-Prozess ist gleich groß (26–37 MiB).
- **Start bis zum Laden der Seite** (Median aus 3): cog 156 ms, WebKitGTK mit Python-Starter 239 ms. MiniBrowser braucht 929 ms, er baut eine ganze Browser-Oberfläche.
- **Zeichnen ohne GPU** (Canvas-Animation mit 10 ms Rechenarbeit je Bild, Kachel 1920 × 1080): cog schafft 57 Bilder pro Sekunde bei 2,4 von 4 Kernen. WebKitGTK schafft 60, bei 1,6 Kernen mit OpenGL über Mesa und bei 1,2 Kernen mit cairo. Es zeichnet also flüssiger und braucht ein Drittel bis die Hälfte weniger CPU. Sway brauchte headless keine Rechenzeit; das Zusammensetzen auf einem echten Bildschirm ist nicht gemessen.
- **Pakete:** B bringt 88 Pakete (225 MB, mit `python3-gi`). Ohne cog fielen 17 weg (149 MB). Unter dem Strich sind es rund 75 MB mehr.
- **Nicht geprüft:** Zwischenablage, Markieren mit der Maus, Skalierung, Rechtsklickmenü, `oneapp://` (`register_uri_scheme`, dieselbe API wie in WPE), Inhaltsfilter, Medien aus, Abwehr von Berechtigungen (der Starter lehnt jede ab, die Testseiten fragen keine an). Für all das hat WebKitGTK eine API oder GTK bringt es mit; geprüft wird es erst mit dem echten Starter.
- **Zum Vergleich H1** (5.12., anderer Tag, aber ebenfalls gegen cog im selben Lauf): Chromium mit einem Profil je Kachel lag etwa gleichauf mit cog (6 Testseiten +1 %, 6 Websites −10 %). Beim RAM der Web-Kacheln wäre C also günstiger als B.

**Was mit B von den 18 cog-Patches bleibt**
- Entfällt, weil GTK es selbst kann (nicht einzeln geprüft): 0002, 0004, 0005 (Zwischenablage), 0007, 0008, 0010, 0011 (Markieren), 0012 und 0013, zusammen rund 900 Zeilen.
- Wird zu kurzem Code im Starter: 0001 (Dateiauswahl), 0003 (Startgröße), 0006 und 0009 (Leiste als Ebene), 0014 und 0015 (eigene Seiten bei Absturz und Ladefehler), 0016 (Verlauf), 0017 (Rechtsklickmenü) und 0018 (Kopfleiste).
- Dazu kommt, was wir von cog selbst nutzen: `--dir-handler` für `oneapp://`, `--content-filter`, Medien aus, Hintergrundfarbe und Ende beim Absturz. Außerdem die Schnittstellen `ONEHUMANITY_COG_*` (11 Variablen und Pipes).

**Bewertung und Empfehlung**
- **A** spart RAM, aber die Engine bleibt ohne Sicherheitsupdates. Für ein System, das fast nur Websites zeigt, wiegt das am schwersten. WebKit selbst zu bauen scheidet aus: Die Regel verbietet es, und jede Sicherheitsversion wäre ein langer Bau.
- **B** löst Updates, Hochladen, Speichern, Leiste und Kopfleiste mit derselben Engine und wenig Code; ohne GPU zeichnet es sogar besser. Der Preis ist mehr RAM: gemessen +50 bis +61 % mit OpenGL, +36 bis +42 % mit cairo.
  - cairo statt OpenGL spart messbar rund 33 MiB je Kachel, wenn keine GPU da ist; ein Starter in C noch einmal rund 10 MiB.
  - Nicht gemessen: Leiste, Ebene und Suche zeigen nur unsere eigenen Seiten und könnten sich einen GTK-Prozess teilen.
- **C** braucht für Web-Kacheln weniger RAM als B (laut H1 etwa wie cog) und versteht sich am besten mit Web-Apps (etwa File System Access, laut H1 auch Passkeys).
  - Dafür gäbe es zwei Engines: System-Seiten und Leiste blieben bei WebKit.
  - Dateiauswahl, Downloads, Kopfleiste, installierte Apps (`oneapp://`) und Inhaltsfilter bräuchten je einen neuen Weg. Grob geschätzt 3–4 Wochen.
- **Empfehlung: B** mit einem Starter in Python, cairo ohne GPU und K4 gleich dazu.
  - Der Starter wäre kein Teil des Daemons und bräuchte `python3-gi` (Debian-Paket); der Daemon bleibt bei „nur Standardbibliothek“.
  - Geschätzt 1½–2 Wochen: Starter mit den heutigen Schnittstellen (3–4 Tage), Umbau im Daemon samt K4 (2–3 Tage), Unit- und VM-Tests anpassen (2–3 Tage), Pakete, Selbsttest und Doku (1 Tag).
  - Bis zur Entscheidung keine neuen cog-Patches.
- **Deine Entscheidung (11.12. nachmittags): A, bei cog bleiben.** Die Engine bleibt damit wie am 6.12. bewusst ohne Sicherheitsupdates (`docs/security.md`, Punkt 29). B und C sind vom Tisch, bis sich an den Fakten etwas ändert (etwa: Debian versorgt WPE wieder, oder der RAM-Bedarf von WebKitGTK sinkt). Als Nächstes Punkt 1 unten: Dateien öffnen und speichern in Web-Apps (K4 und Downloads nach einem Klick).

**Die anderen Wünsche** (Reihenfolge als Vorschlag, nach der Entscheidung)
1. Dateien öffnen und speichern in Web-Apps. Den Teil des Daemons (K4) braucht es mit A und mit B.
2. Alles responsive: jede System-Seite im kleinsten Feld (320 × 200), im Neuntel und im Viertel prüfen, mit Bildern; zu breite Websites einpassen (offen aus 3u).
3. Ort der Leiste in Einstellungen › Leiste: unten und oben zuerst; links und rechts brauchen eine eigene senkrechte Leiste. Hängt an der Basis (Eingabebereich der Leiste in cog bzw. im Starter).
4. Felder teilen per Klick: Mit „+“ zeigt das Raster über einem Fenster, an welche Kante das Neue käme (halb so groß); ein Klick teilt das Feld dort. So entstehen eigene Ansichten aus Rechtecken, ohne Vorlagen. Nicht rechteckig nicht: Fenster und Webseiten sind Rechtecke, eine L-Form würde Teile der Seite verdecken.
5. Demo im Browser: Eine echte VM im Browser geht nicht sinnvoll (Emulatoren im Browser schaffen 32-Bit-x86 ohne Grafik; unser System braucht 64 Bit, Wayland und je Fenster eine Browser-Engine). Machbar: (a) Projektseite auf GitHub Pages (das Repo ist öffentlich, Pages noch aus) mit Trailer, Bildern und Basis, wenige Stunden; (b) ein Nachbau der Oberfläche im Browser (Leiste, Raster, „+“, Kopfleiste, Suche; Fenster als eingebettete Seiten, viele Websites lassen sich nicht einbetten), 2–4 Tage; er zeigt das Bedienkonzept, nicht das System. Veröffentlichen nur mit deinem OK.

**Basis und Sprachen** (für den Kollegen; gezählt mit `git ls-files` und `wc -l` am 11.12.): Debian 13 (trixie) minimal, ohne Desktop-Umgebung. Sway ordnet die Fenster (Wayland). Jede Kachel ist ein eigener Prozess mit cog und WPE WebKit (die Engine von Safari und GNOME Web). Der Daemon in Python 3, nur Standardbibliothek: 27 848 Zeilen in 68 Dateien, dazu 55 837 Zeilen Tests. Oberfläche in HTML, CSS und JavaScript ohne Framework: 848, 1 801 und 8 003 Zeilen. 18 Patches an cog in C, rund 4 000 neue Zeilen. Skripte für VM und Bau: 1 423 Zeilen Shell.

## 3w. Dateien öffnen und speichern in Web-Apps (11.12. nachmittags)

**Auftrag:** Punkt 1 aus 3v, nach deiner Entscheidung A (bei cog bleiben): Hochladen über die Dateien-Kachel (K4) und Downloads nach einem Klick.

**Gebaut** (Branch `kopfleiste`, seit 21.12. auf main)
- **Hochladen (K4):** Ein Klick in ein Dateifeld einer Web- oder App-Kachel öffnet die Dateien-Seite zum Wählen. Doppelklick auf eine Datei oder „Öffnen“ gibt sie der Seite, Esc oder „Abbrechen“ bricht ab. Mehrfachauswahl wie in Dateien. Aus `accept` der Seite wird ein Filter („Nur passende“, umschaltbar auf „Alle Dateien“). Oben steht, für wen man wählt („Datei für example.org“ bzw. den Namen der App). Die Auswahl ist eine Seite des Daemons mit eigenem Token und eigener Rolle `dateiwahl` (nur lesen, wählen, abbrechen; kein Löschen, Umbenennen, Ziehen, kein Papierkorb), nicht in der Web-cgroup. Immer nur eine Auswahl zugleich; eine weitere Anfrage bricht cog gleich ab.
- **Ort (nach deiner Rückmeldung am 11.12. geändert):** Die Auswahl liegt genau auf dem Feld ihrer Kachel, wie die Suche; die Kachel ist so lange versteckt und danach wieder da. Zuerst stand sie im Teilbereich der Kachel wie die Dateidialoge der Desktop-Programme (S3), mit deren Mindestgröße 800 × 380. Damit war sie anders groß als das Fenster: in Full HD im ganzen Feld 800 px breit rechts neben der verkleinerten Kachel, im halben Feld ein niedriger Streifen unter ihr, mit Größe 150 % ragte sie über das Nachbarfeld. Dazu startete ihr cog ohne Startgröße mit 1024 × 768. Jetzt: genau das Feld (`layout.WAHL_MIN` 320 × 200; nur ein noch kleineres Feld überragt sie um dessen Mitte), Startgröße wie bei Kacheln, und `nachpruefen` gibt ihr kein größeres Mindestmaß mehr (das bleibt bei GTK-Dialogen, die nicht kleiner zeichnen können).
- **Abweichung, harter Link statt Kopie:** Geplant war eine Kopie im Profil der Kachel auf tmpfs. tmpfs ist Arbeitsspeicher: Ein Video von 500 MB hätte so lange 500 MB RAM belegt, wie die Kachel offen ist, und das Kopieren hätte gedauert. Jetzt legt der Daemon einen harten Link nach `~/Dateien/.hochladen/<zufall>/<zufall>/<Name>`, wie beim Eingang der Apps (Vorschlag 4); nur wo das nicht geht, eine Kopie bis 64 MB. Für die Seite ändert sich nichts: Ihre Sandbox sieht nur diesen Ordner, nur lesend, und cog nimmt nur Pfade darin an. Grenze: Eine endgültig gelöschte Datei belegt Platz, bis die Kachel zu ist.
- **Speichern (cog-Patch 0019, Paket `+onehumanity19`):** Downloads, die die Seite selbst anstößt (Export-Knopf mit `<a download>`, Anhang), gehen jetzt nach einem Klick oder einer Taste in die Seite: 5 s lang (wie die „transiente Aktivierung“ in Chromium und Firefox) und je Klick einer. Web-Kacheln: http(s), `blob:`, `data:`. Apps jetzt auch, aber nur `blob:` und `data:`: Ein Download übers Netz ginge am Inhaltsfilter der App vorbei. Das Menü bietet Apps weiterhin keinen Download an. Ziel wie beim Menü: der Eingang von Dateien. Ohne Erfolgsmeldung (Regel „Abläufe schlank“).

**Geprüft**
- Unit: `make test` 2556 grün (Python 3.9). Neu: `test_dateiwahl.py` (41 Tests: Zeilen von cog, Antwort, Filter, bösartige Pfade und Namen, Symlink, Pipe und Ordner statt Datei, Upload-Ordner, echter Kanal mit Fake-cog, Kern, Rolle) und 4 in `test_downloads.py` (Ordner für Apps erst mit cog 19 und nur mit `ONEHUMANITY_COG_DOWNLOADS_APP`).
- VM (Test-VM, Paket `+onehumanity19`): `test_dateiwahl` **107/107** (neu: Hochladen mit hartem Link, Esc, Mehrfachauswahl mit `accept`, Downloads nach Klick und Taste samt den Ablehnungen, App-Kachel mit Export und Dateifeld). Danach grün: `test_kontextmenue` 74/74, `test_ladefehler` 57/57, `test_a2` 75/75, `test_cog_paket` 19/19, `test_dateien_neu` 21/21, `test_dateien_kopieren` 8/8, `test_dateien_ziehen` 10/10, `test_klick` 7/7. Zwei Fehler im neuen Test selbst behoben: Er erwartete die Kachel ohne Abstand neben der Auswahl, und er ließ `bericht.bin` im Eingang liegen, woran danach `test_kontextmenue` scheiterte. Jetzt leert er `~/Dateien` am Ende.
- **Rot, aber nicht durch K4:** `test_bereit` 23 bis 24 von 42 rot. Die System-Seiten waren erst nach 1,7 bis 2,1 s sichtbar statt nach höchstens 1,2 s, davor kamen schwarze Bilder, und es gab nur etwa 4 Bildschirmfotos je Sekunde. `test_kopfleiste` 1 von 25 rot: Ein Doppelklick auf die Kopfleiste zeigte die Kachel nicht allein. Gegenprobe direkt davor, mit dem Stand vor K4 (6eccf81, cog `+onehumanity18`): dieselben Fehler. Bei 3u waren beide Tests mit diesem Code grün (frische Test-VM, Anzeige-VM aus). Heute lief daneben die VM einer anderen Sitzung, der Mac hatte 3,5 von 4 GB Swap belegt, und zwei fremde Prozesse liefen mit 100 % CPU. Die Last ist also wahrscheinlich die Ursache, bewiesen ist das nicht. Beim nächsten Gesamtlauf auf ruhigem Mac nachprüfen.
- Bilder: `artifacts/dateiwahl-1-auswahl.png` (Auswahl auf dem Feld der Kachel, seit dem Nachtrag), `dateiwahl-2-angekommen.png`, `dateiwahl-3-mehrfach.png` (nur passende Dateien), `dateiwahl-4-mehrfach-angekommen.png`, `dateiwahl-5-export.png`, `dateiwahl-6-app.png`, `dateiwahl-7-app-auswahl.png`.

**Nachtrag am Abend: Auswahl so groß wie ihr Feld** (deine Rückmeldung: Die Auswahl war anders groß als das Fenster der Kachel)
- Geändert wie oben unter „Ort“. Dazu bleibt in der Auswahl der Hinweis „für wen“ auch in schmalen Feldern sichtbar, gekürzt; Dateien selbst blendet ihn unter 759 px aus.
- Geprüft: `make test` 2559 grün (neu: Auswahl auf dem ganzen Feld, im halben Feld und im sehr kleinen Feld, Startgröße, kein neues Mindestmaß aus einem alten Bild). VM `test_dateiwahl` **151/151** (neu: halbes, Viertel-, Sechstel- und Neuntel-Feld; überall genau auf dem Feld, die Kachel so lange versteckt, cog startet in der Größe seines Inhalts). Full HD in der Test-VM mit einer Probe (kein fester Test): Größe auto mit ganzem, halbem und Sechstel-Feld, 125 % mit ganzem, 150 % mit halbem Feld und Neuntel. Überall lag die Auswahl genau auf dem Feld, und cog startete in dieser Größe.
- Befund: Das Fenster der Auswahl ist jetzt schneller da, oft bevor die Seite ihre Liste hat. Der Test klickte doppelt auf „Bilder“, sobald das Fenster erschien: Danach war „Bilder“ gewählt, aber nicht offen, wohl weil der erste Klick noch keine Zeile traf. Mit 1,5 s Wartezeit davor ist er grün. Ein Mensch klickt nicht im selben Augenblick, in dem das Fenster erscheint.
- Bilder: `artifacts/dateiwahl-1-auswahl.png` (ganzes Feld), `dateiwahl-8-halb.png`, `dateiwahl-9-neuntel.png`, `dateiwahl-fullhd-halb.png`, `dateiwahl-fullhd-150-neuntel.png`.

**In deiner Anzeige-VM** seit 11.12., 15:09 („Ja, einspielen“; cog `+onehumanity19`), in der ersten Fassung mit der Auswahl im Teilbereich der Kachel. Den Nachtrag (Auswahl so groß wie ihr Feld) und 3x bis 3z hat sie seit 13.12., 12:22 (3zb).

**Befunde beim Testen**
- Zwei Klicks auf `<a download>` im selben Ereignis macht WebKit selbst zu einem; nur der letzte kommt an.
- `accept="image/png,text/plain,.txt"` meldet WebKit als `image/png,text/plain`.
- Dateifelder zeigen WebKits englische Beschriftung („Choose File“, „no file selected“), auch wenn Deutsch eingestellt ist.
- Das Suchfeld der Dateien-Seite schneidet seinen Platzhalter ab, sobald sie schmaler ist („Alle Dateien durchsuche“): in schmalen Feldern, in der Auswahl wie in Dateien. Das gehört in Punkt 2.

**Ungetestet:** echte Hardware; Berührung (die Test-VM hat keinen Touchscreen); Profil user (`make vm-test-user`) und ein Gesamtlauf aller VM-Tests; Felder unter 320 × 200 (die Auswahl überragt sie dann um ihre Mitte) nur im Unit-Test.

**Als Nächstes** (Reihenfolge aus 3v): 2. alles responsive prüfen (dabei das Suchfeld von Dateien), 3. Ort der Leiste, 4. Felder teilen per Klick, 5. Demo im Browser (Projektseite wartet auf dein OK).

## 3x. Alles responsive: System-Seiten in kleinen Feldern (Punkt 2, 11.12. abends)

**Auftrag:** Punkt 2 aus 3v („Erst Punkt 2“): jede System-Seite im kleinsten Feld (320 × 200), im Neuntel und im Viertel prüfen, mit Bildern; zu breite Websites einpassen.

**Geprüft wie:** Probe `tests/vm/probe_responsiv.py` in der Test-VM, 25 Ansichten:
- Vorlage, Dateien, Notizen, Rechner, Store und Inbox.
- Die Einstellungen mit Start und allen 14 Bereichen.
- Die Ansicht (Text, Bild) und die Suche: über einer Kachel und mit Super+N über dem nächsten freien Feld.

Aufgenommen wird nur das Feld, in drei Größen: Viertel (622 × 356), Neuntel (410 × 233) und kleinstes Feld (320 × 200; Ausgabe 1008 × 700 im Neuntel). Dazu kommt einmal ein schmales, hohes Feld (320 × 624). Daran sieht man, ob weiter unten etwas seitlich übersteht. Die Aufnahmen liegen als Übersichtsblätter in `artifacts/responsiv-*.png`: Viertel 7 Blätter, Neuntel 5, kleinstes Feld 5, Spalte 5. Die Reihenfolge der Ansichten gibt die Probe aus.

**Befunde, behoben**
- **Dateien:**
  - Vorher: Im kleinsten Feld blieb vom Ordnernamen nur „D“, im Neuntel „Datei…“. Der Platzhalter der Suche war bis 639 px Breite abgeschnitten („Alle Dateien du“).
  - Jetzt: Der Platzhalter heißt dort „Suchen“. Bis 399 px fällt der Umschalter Liste/Symbole weg, und die Suche wird schmaler.
  - Ein einzelner Pfadteil darf die ganze Breite nehmen. Eine alte Regel kappte ihn auf 60 %.
- **Notizen:** In schmalen, niedrigen Feldern war das Suchfeld flach gedrückt. Jetzt stehen Kopf und Suche in einer Zeile, und das Feld schrumpft nie.
- **Einstellungen:** Im Neuntel und im kleinsten Feld nahmen die Reihen der Bereiche und der Kopf fast das ganze Feld ein; keine Einstellung war zu sehen. Jetzt sind die Bereiche dort kleiner, und der Satz unter der Überschrift fällt weg. Die erste Einstellung ist zu sehen.
- **Suche:** Im kleinsten Feld war der Platzhalter abgeschnitten („… oder B“). Bis 399 px Breite heißt er jetzt „Suchen oder Adresse …“; im Neuntel (410 px) passt der lange noch. Mit Super+N heißt er bis 479 px „Neues Fenster: suchen …“: Der lange braucht rund 460 px und passt erst im Viertel.

**In Ordnung ohne Änderung:** Vorlage, Rechner (seit 3u), Store, Inbox und Ansicht (Text bricht um, Bild passt sich ein). Alle Einstellungs-Bereiche brechen auch bei 320 px Breite sauber um; nichts steht seitlich über.

**Befunde ohne Änderung**
- Die Inbox zeigt im kleinsten Feld einen Scrollbalken, weil ihr Inhalt dort etwas höher als 200 px ist. Das ist richtig so.
- Store und Bild-Ansicht waren in je einem Lauf noch nicht gezeichnet, als die Probe aufnahm (schwarzes Feld). Im nächsten Lauf waren sie da. Jetzt wartet die Probe auf das Fenster.

**Geprüft:** `make test` 2559 grün; geändert sind nur CSS und JS, die JS-Syntax ist geprüft. Nach den Änderungen lief die Probe noch einmal in allen vier Größen. Die Blätter der geänderten Seiten habe ich alle angesehen.

**Ungetestet:**
- Echte Hardware und Berührung.
- Felder unter 320 × 200: Ein Neuntel bei Größe 200 % in Full HD wäre 304 × 146.
- In deiner Anzeige-VM seit 13.12., 12:22 (3zb).

**Zu breite Websites einpassen: nein** (der zweite Teil von Punkt 2; deine Entscheidung am 11.12. abends: „Nein, so lassen“)
- Websites mit fester Mindestbreite (etwa 1100 px) schneidet cog weiter rechts ab, mit Scrollbalken (3u). Laut 3u entscheidest du das, weil die Schrift beim Einpassen kleiner wird.
- **Vorschlag, abgelehnt:** cog verkleinert eine Seite, die breiter ist als ihr Fenster, nach dem Laden und bei jeder neuen Größe so weit, dass sie hineinpasst. Untergrenze sind 50 %; darunter bleibt der Scrollbalken wie heute.
  - Eine Seite mit 1100 px erscheint im Viertel (622 px) mit 57 % und passt. Im Neuntel (410 px) bleibt es bei 50 %, und rechts fehlt noch ein Viertel der Seite.
  - Seiten, die sich selbst anpassen, bleiben bei 100 %.
  - Ein Schalter in Einstellungen › Browser & Suche (Standard an) schaltet das Einpassen ab.
- **Aufwand:** ein neuer cog-Patch (0020) und ein neues Paket (Bau in der Bau-VM), geschätzt einige Stunden samt Test.

**Als Nächstes:** 3. Ort der Leiste, 4. Felder teilen per Klick, 5. Demo im Browser.

## 3y. Ort der Leiste: unten oder oben (Punkt 3, 11.12. abends)

**Auftrag:** Punkt 3 aus 3v. Deine Worte: „Die Fußleiste hat immer weniger Funktion: Ort in den Einstellungen wählbar (links, rechts, oben, unten).“ Unten und oben zuerst; links und rechts brauchen eine eigene, senkrechte Leiste.

**Gebaut**
- **Einstellungen › Leiste › Position: Unten | Oben** (Standard unten; Befehl `leiste.setzen rand=oben`). Die Vorschau in Einstellungen › Darstellung zeigt die Leiste oben.
- **Oben:** Die Kacheln beginnen unter der Leiste, mit demselben Abstand wie unten. Der Hinweis „Was ist neu?“ steht unter ihr. Die Leiste ist gespiegelt: schwebend 10 px unter dem Rand, „Volle Breite“ mit dem feinen Strich unten.
- **Ausblenden oben:** Die Leiste gleitet nach oben weg. Ruht der Zeiger am oberen Rand, kommt sie; Super+Enter holt sie wie unten.
- **Wechsel:** Die Kacheln rücken sofort, die Leiste startet neu (in der Test-VM nach 0,3 s wieder zu sehen, grob gemessen). Nach einem Neustart kommt sie gleich oben.
- **Suche:** „Leiste oben“ und „Position“ führen zu Einstellungen › Leiste.
- **cog-Patch 0020, Paket `+onehumanity20`:** cog verankert die Leiste oben und zählt ihre Eingabe von oben (Einzelheiten in `docs/webview.md`, „Leiste am oberen Rand“). Mit älterem cog bleibt sie unten, und die Wahl fehlt in den Einstellungen.

**Befund in der VM, behoben:** Ausgeblendet lag oben der Griff der Kopfleiste über dem oberen Fenster auf derselben Ebene wie die Leiste; über der geholten Leiste stand ein Griff. Jetzt lassen die Griffe ihr den Streifen am Rand frei und fallen weg, solange sie geholt ist.

**Warum nicht links und rechts:** Eine senkrechte Leiste ist eine eigene Seite: Elemente untereinander, Bilder der Desktops hochkant, Menüs zur Seite, dazu Breite statt Höhe in cog und im Kern. Das ist ein eigener Schritt; ich gehe ihn nur auf deinen Wunsch an.

**Abwägung oben:** Die Leiste liegt dort, wo man den Zeiger hinwirft, um die Kopfleiste eines Fensters der oberen Reihe zu holen. Der Griff liegt dann zwischen Leiste und Fenster (12 px); die Oberkante des Fensters zeigt die Kopfleiste wie bisher.

**Geprüft**
- `make test` 2578 grün (Endstand), neu `tests/unit/test_leiste_rand.py` (19 Tests), in `test_suche` zwei Anfragen mehr.
- Test-VM mit `+onehumanity20`, neuer `tests/vm/test_leiste_oben.py` 38/38: Wechsel mit Neustart der Leiste, Kachel darunter, Klicks in die Leiste oben (Menü der Aufteilungen), Klick in den Raum unter ihr trifft die Kachel, Griff der Kopfleiste unter der Leiste, Ausblenden und Holen am oberen Rand (nicht beim Vorbeifahren), kein Griff über der geholten Leiste, Super+Enter und Esc, „Volle Breite“, Neustart des Daemons, zurück nach unten.
- Die bestehenden VM-Tests der Leiste mit dem neuen cog, alle grün: `test_leiste_ebene` 30/30, `test_ausblenden` 35/35, `test_leiste_halten` 23/23, `test_leiste_ansicht` 24/24, `test_leiste_farben` 13/13, `test_kopfleiste` 25/25, `test_hinweis` 20/20.
- Bilder: `artifacts/leiste-oben-1.png` (oben, schwebend), `leiste-oben-1b-breit.png`, `leiste-oben-2-verborgen.png`, `leiste-oben-3-geholt.png`, `leiste-oben-4-einstellungen.png` (Wahl „Position“), `leiste-oben-4b-darstellung.png` (Vorschau; beide nur im Bild geprüft), `leiste-oben-5-wieder-unten.png`.

**Ungetestet**
- Der Hinweis „Was ist neu?“ unter der oberen Leiste: nur im Unit-Test.
- Zwei Bildschirme, echte Hardware, Berührung.
- In deiner Anzeige-VM seit 13.12., 12:22 (3zb).

**Als Nächstes:** 4. Felder teilen per Klick (3z), 5. Demo im Browser.

## 3z. Felder teilen: „+“ auf ein Fenster ziehen (Punkt 4, 12.12.)

**Auftrag:** Punkt 4 aus 3v („Ja, Punkt 4“). Deine Worte vom 11.12.: „Den Desktop dynamisch erweitern: irgendwo hinklicken, und das neue Fenster kommt dorthin; eigene Ansichten aus Koordinaten, vielleicht nicht rechteckig.“

**Gebaut**
- **„+“ aus der Leiste ziehen:** Über einem Fenster zeigt die System-Ebene die Hälfte seines Feldes, in die das Neue käme. Es ist die Hälfte an der Kante, die dem Zeiger am nächsten liegt. Loslassen teilt das Feld dort: Das Fenster behält die andere Hälfte, die Suche liegt in der neuen („Neues Fenster“). Über einem freien Feld kommt die Suche dorthin, über der Leiste passiert nichts.
- **Zurück wie bei „+“ (3u):** Esc, oder die Suche schließen, ohne etwas zu öffnen: Die Ansicht ist wieder wie vorher.
- **Eigene Ansichten ohne Namen:** Gleicht das Ergebnis einem Standard-Layout, ist es dieses (Voll rechts geteilt = Hälften). Sonst entsteht eine eigene Ansicht, die Leiste nennt sie „Eigene Ansicht“. Sie steht nicht in der Auswahl der Aufteilungen und verschwindet, wenn kein Bildschirm sie mehr nutzt. Wer sie behalten will: „Anpassen“ und Speichern macht ein eigenes Layout daraus (`Eigene-N`).
- **Klick auf „+“ in einer eigenen Ansicht:** Es gibt dort kein „nächstgrößeres Layout“. Deshalb wird ihr größtes Feld an der längeren Seite geteilt.
- **Arbeitsraum und Neustart:** In Dateien (Arbeitsraum, `zuletzt.json`) steht die Ansicht als eigenes Layout `Ansicht-N`. Nach einem Neustart ist sie wieder da, ohne Namen.
- **Grenzen:** Beide Hälften bleiben mindestens 320 × 200 groß (`layout.MIN_FELD`), höchstens 9 Felder. Nur mit einem Desktop (wie das Wachsen in 3u), nicht beim Anpassen, nicht unter einem Dateidialog, nicht gesperrt.
- **Reine Funktionen mit Unit-Tests** in `layout.py`: `geteilt`, `teilen`, `kante_bei`, `teil_ziel`, `groesser_geteilt`, `ansicht`.
- **Befehle:** `suche.plus_ziehen` und `suche.plus_ablegen` (`docs/api.md`). Die Leiste zieht wie die Dateien-Seite (3l): Wayland gibt ihr die Bewegungen bis zum Loslassen, auch außerhalb ihrer Fläche.

**Warum ziehen statt klicken:** Ein Klick auf „+“ legt die Ansicht seit 3u gleich um. Das war deine Rückmeldung: kein Grau darüber, „gleich die View anpassen“. Ein Klick kann aber nicht beides, gleich umlegen und vorher eine Kante wählen lassen. Deshalb wählt man die Kante beim Ziehen, und der Klick bleibt, wie er ist. Zum Zug wird es erst ab 6 px Weg.

**Warum nur Rechtecke:** Fenster und Webseiten sind Rechtecke. Eine L-Form würde Teile der Seite verdecken (wie in 3v vorgeschlagen).

**Warum `Ansicht-N` in Dateien:** So lesen ältere Versionen Arbeitsraum und `zuletzt.json` als eigenes Layout, und nach einem Zurück auf eine ältere Version bleibt die Aufteilung erhalten. Ein Name, den im Arbeitsraum schon ein eigenes Layout trägt, wird übersprungen. Ein eigenes Layout, das von Hand so heißt und dieselben Felder hat, bleibt beim Laden das eigene Layout.

**Befunde in der VM, behoben**
- Die Akzentfarbe ist im Standard weiß. Über einer hellen Seite (Notizen) waren Tönung und Rand des neuen Feldes nicht zu sehen. Jetzt hat das Feld innen eine Kontur in der Farbe des Hintergrunds und in der Mitte einen Kreis mit Plus; über dunklen Seiten (Rechner) wirkt die Tönung wie gehabt.
- Nach dem Teilen zeigte die Suche „Suchen, Adresse eingeben …“. Jetzt zeigt sie „Neues Fenster: …“, wie nach einem Klick auf „+“.

**Geprüft**
- `make test` 2626 grün (Endstand), neu `tests/unit/test_teilen.py` mit 48 Tests: reine Funktionen, Kern, Befehle, Arbeitsraum, Ebene, Leiste. Der erste Commit (nur `layout.py`) für sich: 2601 grün.
- Test-VM, neuer `tests/vm/test_teilen.py` 32/32:
  - rechts, unten und links gezogen und losgelassen; über der hellen Seite Kontur und Plus, über der dunklen die Tönung;
  - Esc danach und Esc beim Ziehen;
  - Klick auf „+“ in der eigenen Ansicht;
  - über der Leiste losgelassen;
  - dasselbe mit der Leiste oben;
  - Neustart des Daemons mit `Ansicht-1` in `zuletzt.json`.
- Die bestehenden VM-Tests, alle grün: `test_neue_fenster` 6/6, `test_leiste_ansicht` 24/24, `test_ablegen` 14/14, `test_aufteilung` 30/30, `test_e5` 29/29, `test_ausblenden` 35/35, `test_leiste_halten` 23/23.
- Bilder:
  - `artifacts/teilen-1-rechts-gehalten.png`: Kontur und Plus über Notizen.
  - `teilen-2-rechts-suche.png`: „Neues Fenster: …“, nur im Bild geprüft.
  - `teilen-3-eigene-ansicht.png`.
  - `teilen-4-links-gehalten.png`: Tönung über Rechner.
  - `teilen-5-links-suche.png`, `teilen-6-plus-klick.png`, `teilen-7-nach-neustart.png`.
  - `teilen-8-oben-gehalten.png`: Leiste oben.

**Ungetestet**
- Zwei Bildschirme, Berührung, echte Hardware.
- Ziehen bei ausgeblendeter Leiste (`test_ausblenden` prüft nur das Ausblenden selbst).
- In deiner Anzeige-VM seit 13.12., 12:22 (3zb).

**Als Nächstes:** 5. Demo im Browser. Veröffentlicht wird nur mit deinem OK.

## 3za. Demo im Browser (Punkt 5, 12.12.)

**Auftrag:** Punkt 5 aus 3v („Ja, Punkt 5“). Deine Worte vom 11.12.: „Die VM im Browser testen, als GitHub-Page mit dem Projekt verlinkt?“ Eine echte VM im Browser geht nicht (3v). Die Projektseite (5a) ist in der Sitzung „Projektseite für GitHub Pages bauen, nicht veröffentlichen“ fertig (`site/`, Branch `claude/blissful-austin-f58737`) und wartet auf deine Entscheidung zum Hochladen. Hier entsteht 5b: der Nachbau der Oberfläche zum Ausprobieren.

**Entwurf**
- **Was es ist:** eine Seite in `site/demo/`, die die Bedienung nachbaut: Kacheln im Raster, Leiste mit den Desktops im Kleinen und „+“, Suche, Kopfleiste am Fenster, Aufteilungen, Felder teilen. Sie zeigt das Bedienkonzept, nicht das System (kein Debian, kein Sway, kein cog). Die Seite sagt das selbst.
- **Nur eigene Dateien, keine fremden Quellen:** Websites und Web-Apps (CryptPad, Excalidraw, diagrams.net, OpenStreetMap, Wikipedia) erscheinen als Platzhalter mit Name, Farbe und Adresse. Viele Websites lassen sich ohnehin nicht einbetten, und jede eingebettete Seite schickte die Adresse der Besucher an Dritte. Notizen und Rechner laufen wirklich: Der Rechner ist eine Kopie von `shell/rechner.*`, die Notizen speichern im Browser, nur für diesen Tab (`sessionStorage`: Auf `github.io` teilen sich viele Seiten eine Herkunft, und die Demo braucht nichts Bleibendes).
- **Jede Kachel ein eigenes Dokument** (iframe), wie im System ein eigener Prozess. Die Seiten der Apps passen sich so ihrem Feld an wie dort.
- **Raster-Logik als Nachbau in JavaScript** (`site/demo/raster.js`), mit denselben Regeln wie `layout.py`: Standard-Layouts, Wachsen, Umziehen, Desktops, Teilen, Kante am Zeiger. Ein Unit-Test lässt beide mit denselben Fällen rechnen (über node; fehlt node, wird er übersprungen).
- **Wie die Oberfläche:** reines HTML, CSS und JavaScript, kein Framework, kein Build-Schritt, strenge CSP ohne Inline-Script.
- **Größe:** Die Demo nimmt das Browserfenster als Bildschirm. Unter 960 × 600 wird ein Bildschirm dieser Größe verkleinert gezeigt.
- **Tastatur:** Die Windows-Taste kommt im Browser oft nicht an (das Betriebssystem nimmt sie). Deshalb öffnet auch Strg+K die Suche; Esc schließt wie im System.
- **Veröffentlichen:** Der Pages-Workflow der Projektseite veröffentlicht `site/` bei jedem Push auf main, die Demo käme also mit. Nichts davon ohne dein OK.

**Gebaut (12.12., Branch `kopfleiste`)**
- `site/demo/index.html`, `demo.css`, `demo.js`: Fenster im Raster; Leiste mit Desktops im Kleinen, „+“, Ton, Uhr, Zahnrad und „Demo“ (sagt, was die Demo ist, mit Anleitung und Link zur Projektseite). „+“ klicken: Die Aufteilung wächst, die Suche liegt im neuen Feld, Esc nimmt es zurück. „+“ ziehen: Das Feld unter dem Zeiger wird geteilt. Freie Felder, Suche (Apps, offene Fenster, Befehle, Adresse, Websuche; ⇧↵ als neues Fenster), Kopfleiste am Griff mit Zurück und Vor, am Griff ziehen (tauschen), Doppelklick (allein), Aufteilungen per Rechtsklick, mehrere Desktops.
- `raster.js`: `layout.py` als JavaScript. `apps.js`: die Apps aus `apps.py` (Name, Farbe, Adresse, Farbe in der Leiste).
- `apps/rechner.*`: Kopie aus `shell/`, nur ohne Token-Adresse und Bereit-Meldung. `apps/notizen.*`: dieselbe Oberfläche (CSS gleich), dazu eine Willkommens-Notiz als Anleitung.
- `tests/unit/test_demo.py`: raster.js rechnet wie layout.py (21 554 Fälle). Probe mit neun absichtlich eingebauten Fehlern in raster.js: Sieben fielen auf, die zwei übrigen ändern kein Ergebnis (Halbieren ungerader Breiten, die es im Raster nicht gibt; ein Sonderfall, der dasselbe liefert). Die Python-Seite rechnet in einem eigenen Prozess: Im Gesamtlauf räumte ein Kern aus einem anderen Test eigene Ansichten im Hintergrund weg. Dazu: Apps wie `apps.py`, Kopien wie im System, strenge CSP, keine fremden Adressen, kein innerHTML. `make test-js` prüft auch die Skripte der Demo.

**Geprüft im eingebauten Browser der App (Chromium), 1280 × 800, 960 × 600, 800 × 500 (verkleinert), 1920 × 1080, Telefon 375 × 812:** „+“ klicken mit Suche im neuen Feld und Esc zurück; Strg+K, auch aus Notizen heraus, ersetzt das aktive Fenster, Zurück und Vor in der Kopfleiste; ⇧↵ als neues Fenster; freies Feld anklicken; Aufteilungs-Menü, aus sechs Fenstern in Hälften werden drei Desktops; Desktop wechseln; „+“ ziehen teilt ein Feld (bei 1280 Breite unten, weil eine halbe Breite unter `MIN_FELD` läge, wie im System), Esc nimmt es zurück; am Griff ziehen tauscht; Doppelklick allein und zurück; Fenster schließen; Rechner (7 × 6 = 42); Notizen anlegen und weiterschreiben; Anleitung, Zahnrad (Platzhalter), Ton. Keine Meldungen in der Konsole. Bilder: `artifacts/demo-1-start.jpg` bis `demo-7-telefon.jpg`.
- Beim Prüfen gefunden und behoben: Die Klasse `.kachel` gab es für Fenster und für Suchtreffer, die Trefferliste war zusammengedrückt (Fenster heißen jetzt `.kachelbox`). Die Kopfleiste blieb stehen, wenn ihr Fenster umzog (Doppelklick, neue Aufteilung); jetzt geht sie dabei und bei einem Druck daneben weg.

**Nicht in der Demo:** eigene Aufteilungen ziehen und speichern (Griffe, „Anpassen“), Ein/Aus-Menü, Bildschirmsperre, Einstellungen, Dateien, App-Store und Inbox (nur als Platzhalter), Tastenkürzel mit der Windows-Taste (dafür Strg+K).

**Ungetestet:** Firefox und Safari; Ziehen mit dem Finger; Animationen nur angehalten gesehen (der Browser lief im Hintergrund). Auf Telefonen ist alles sehr klein (der Bildschirm ist mindestens 960 breit und wird verkleinert).

**Veröffentlicht (12.12. abends):** https://oneplanetonehumanity.com/os-demo/, verlinkt von der Doku-Unterseite `os-doku.html` („Open the demo“). Eingebaut hat sie die Seiten-Sitzung im Website-Repo (main 3890a72); das OS-Repo ist nicht gepusht. Live geprüft am 13.12.: Alle 11 Dateien sind gleich wie hier (Stand 8befa09), nur der Link „Zur Projektseite“ zeigt auf `../os-doku.html`. Alle Anfragen gehen an die eigene Domain, ohne Fehler; Notizen und Rechner laufen, „+“ und Suche gehen. **Ändert sich die Demo hier, muss die Kopie auf der Website nachgezogen werden.**
- **Entscheidung 12.12.:** Auf die Frage „Soll die Demo mit der Projektseite online gehen?“ kam „Yes, with the page“. Die Projektdoku kommt inzwischen als Unterseite auf die Website (Sitzung „Projektseite“, dort deine Vorgabe: Unterseite unter der Sektion mit dem OS). Die Demo geht deshalb mit auf die Website; den Einbau macht die Seiten-Sitzung, weil sie dort gerade schreibt. Die Demo braucht dafür nur ihren Ordner (statisch, eigene CSP, relative Links); nur der Link „Zur Projektseite“ zeigt dort auf die Doku-Unterseite statt auf `../`.

## 3zb. Anzeige-VM in 4K mit 200 % (13.12.)

Deine Worte (13.12.): „die demo sieht besser aus als das orginal und laesst sich einfacher bedienen lol“. Auf die Frage „Soll der neue Stand nach grünem Gesamtlauf in deine Anzeige-VM?“ kam „Ja, in 4K“.

**Warum die Demo besser wirkte** (Vergleich mit den Bildern in `artifacts/`)
- **Schärfe:** Der Mac zeigt die Demo auf deinem 4K-Bildschirm mit doppelter Auflösung. Die Anzeige-VM lief in 1920 × 1080, ihr Bild wurde hochgerechnet.
- **Tempo:** Die Demo ist eine Seite im Browser des Mac, mit Grafikkarte. Im System ist jedes Fenster ein eigener cog-Prozess, und die VM hat keine Grafikkarte.
- **Ruhe:** Websites sind in der Demo Platzhalter.
- **Stand:** Der Anzeige-VM fehlten der Nachtrag zu 3w, 3x, 3y und 3z.
- Aussehen und Bedienung sind sonst gleich.

**Gesamtlauf** (13.12., 11:25–12:17, `vm-fehler`, Anzeige-VM aus; Stand c80711c, danach nur zwei Tests und PLAN; cog `0.18.5-1+onehumanity20`): 85 VM-Tests, die Liste vom 11.12. und dazu teilen, oben_unten, kontextmenue, leiste_oben, dateiwahl, h3_neustart und m7. **83 grün, 2775 Prüfungen bestanden, 3 rot in zwei Tests.** Beide Tests waren seit K4 (3w) veraltet, das System verhielt sich richtig:
- `test_m4` „nichts im Home geschrieben“ fand die leeren Upload-Ordner `~/Dateien/.hochladen/<zufall>`. Die legt der Daemon seit 3w für jeden Prozess einer Web- oder App-Kachel an (`docs/security.md`). Jetzt sind sie erlaubt, und eine neue Prüfung verlangt, dass sie leer bleiben (f1c5c95).
- `test_f3` erwartete, dass cog jede Dateiauswahl sofort abbricht. Seit 3w öffnet ein Klick die Auswahl aus Dateien. Jetzt prüft er: Die Auswahl erscheint, Esc meldet der Seite „cancel“, danach ist kein Fenster mehr offen als vorher (ecd8945).
- Nach dem Einspielen beide noch einmal: `test_m4` 80 OK, `test_f3` 12 OK.
- `test_bereit` war diesmal grün (42 OK); am 11.12. fiel er unter Speicherdruck.

**4K-Probe in der Test-VM** (vor dem Einspielen): Ausgabe von 1280 × 800 auf 3840 × 2160, Größe 200 %, also logisch 1920 × 1080 mit Faktor 2. Zwei Kacheln in Hälften (Notizen und eine Testseite), Rechtecke wie erwartet (942 × 1004 logisch). Kopfleiste, Leiste unten und oben und die Suche sind scharf und an ihrem Platz. Speicher der Oberfläche (Summe RSS der Prozesse von `one`, grob): 2169 MiB bei 1280 × 800 mit 100 %, 2666 MiB in 4K mit 200 %. Bilder: `artifacts/4k-1-haelften.png` bis `4k-5-leiste-oben-kopfleiste.png`. Danach wieder 1280 × 800, Größe auto, Leiste unten (nachgelesen).

**Befund: Die Kopfleiste bleibt stehen, wenn der Zeiger die Kachel direkt verlässt** (seit 3u, also auch in deiner Anzeige-VM seit 11.12.; behoben in 3zc mit cog `+onehumanity21`)
- Gesehen in der 4K-Probe: Die Kopfleiste der rechten Kachel stand noch über Suche und Leistenwechsel hinweg (Bild 4 und 5 sind deshalb gleich).
- Nachgestellt bei 100 % (1280 × 800, eigene Probe): Zeiger an die Oberkante, die Kopfleiste kommt. Fährt er danach über die Seite nach unten, geht sie (das prüft `test_kopfleiste`). Springt er von der Oberkante direkt in den Abstand neben der Kachel oder in die andere Kachel, steht sie nach 2,5 s noch. Bilder: `artifacts/kopf-weg-a-weiter-unten.png`, `kopf-weg-b-luecke.png`, `kopf-weg-c-andere-kachel.png`.
- Ursache laut Code (Patch 0018): cog plant das Verstecken nur, wenn sich der Zeiger über der Seite bewegt oder die Kopfleiste selbst verlässt. Erscheint sie unter dem ruhenden Zeiger, gilt er weiter als auf der Seite. Verlässt er die Seite dann ohne Bewegung dazwischen, kommt nur `pointer_on_leave` für die Seite, und `oh_kopf_raus` plant dafür nichts. Mit einer echten Maus vermutlich bei einer schnellen Bewegung aus der Kachel oder einem Schritt nach oben in den Abstand (nicht nachgestellt).
- Vorschlag: Verlässt der Zeiger die Seite, während die Kopfleiste steht, geht sie nach 450 ms wie beim Verlassen der Kopfleiste; kommt er dabei auf die Kopfleiste, bleibt sie. Dazu die beiden Fälle in `test_kopfleiste`. Das braucht ein neues cog-Paket (`+onehumanity21`) und die Test-VM; deine Anzeige-VM muss dafür aus sein.

**In deiner Anzeige-VM seit 13.12., 12:22** („Ja, in 4K“): Stand ecd8945 mit `vm/deploy.sh` eingespielt (cog `+onehumanity19` → `+onehumanity20`; Daten und Einstellungen bleiben dabei), Größe 200 % gesetzt (vorher auto). Dann sichtbar im Vollbild neu gestartet mit 3840 × 2160 bei 60 Hz (`VM_EDID=off VM_XRES=3840 VM_YRES=2160`, 8 Kerne, 6 GB; die 60 Hz setze ich nach dem Start, weil QEMU im Vollbild 144 Hz weitergibt): logisch 1920 × 1080, Faktor 2. Geprüft, ohne die Oberfläche anzufassen: Die vier zuletzt geänderten Dateien sind gleich wie im Branch, die Sitzung läuft ohne Neustart und ohne Fehler im Journal, 9 cog-Prozesse, 2,6 von 5,9 GB frei. Der Mac hatte danach 6 GB ausgelagert (wie schon beim Gesamtlauf). **Nicht gemessen:** wie flüssig 4K ohne Grafikkarte läuft (in deiner VM teste ich nicht). Zurück auf Full HD: Größe auf auto und die VM mit 1920 × 1080 starten; das mache ich, wenn du es sagst.

## 3zc. Kopfleiste geht beim Verlassen der Seite (14.12.)

Deine Antwort „Ja, reparieren“ auf „Soll deine Anzeige-VM jetzt die reparierte Kopfleiste bekommen?“ (Befund aus 3zb).

**Gebaut (Branch `kopfleiste`, e909f86)**
- **cog-Patch 0018, Paket `+onehumanity21`:** Verlässt der Zeiger die Seite, während die Kopfleiste steht, geht sie nach 450 ms, wie wenn er die Kopfleiste selbst verlässt (`oh_kopf_raus`). Kommt er dabei auf die Kopfleiste, bleibt sie. Beim Ziehen und bei gedrückter Taste bleibt alles wie bisher.
- **Patch 0019:** nur die Zeilennummern seiner Hunks; sie lagen nach der Änderung 7 Zeilen daneben. Alle 20 Patches gehen ohne Versatz und ohne Fuzz auf, keine Warnung beim Übersetzen.
- **`test_kopfleiste`:** zwei neue Fälle. Der Zeiger geht an die Oberkante, die Kopfleiste kommt; dann springt er direkt in den Abstand neben der Kachel bzw. auf die andere Kachel. Mit `+onehumanity20` blieb sie in genau diesen Fällen stehen (Probe aus 3zb).
- **Doku:** `docs/webview.md` (Kopfleiste, Paket), `docs/packages.md`.

**Geprüft (14.12., Test-VM, cog `+onehumanity21`):** `make test` 2633 grün (3 übersprungen). Die 20 VM-Tests, die Zeiger, Kopfleiste, Leiste, Popups oder Ziehen berühren, sind alle grün, 736 Prüfungen: cog_paket, kopfleiste (27, darunter die zwei neuen), leiste_oben, a2, a5, design, f3, leiste_ansicht, programme3, kontextmenue, teilen, dateiwahl, bereit, klick, markieren, ziehen, skalierung, leiste_ebene, oben_unten, neue_fenster. Bild: `artifacts/kopfleiste-6-verlassen.png` (nach dem Sprung auf die linke Kachel, beide ohne Kopfleiste). Kein Gesamtlauf: Geändert hat sich nur, was cog beim Verlassen der Seite tut.

**In deiner Anzeige-VM seit 14.12., 08:44** (Stand e909f86 mit `vm/deploy.sh`, cog `+onehumanity20` → `+onehumanity21`; Daten und Einstellungen bleiben dabei). Die Sitzung läuft, kein Neustart, keine Fehler im Journal.
- **Sie war schon aus:** am 13.12. um 12:28 sauber heruntergefahren, gut 6 Minuten nach dem Start in 4K (im Log „Power down“, kein Absturz). Warum, habe ich nicht nachgesehen.
- **Heute kein 4K:** Dein Mac hängt an einem Bildschirm mit 1920 × 1080 (Full HD, keine doppelte Auflösung). QEMU gibt im Vollbild diese Größe weiter, 3840 × 2160 bietet die VM dann nicht an (das Umschalten lief ins Leere, obwohl swaymsg Erfolg meldete). Mit Größe 200 % war alles doppelt so groß (logisch 960 × 540). Deshalb steht die Größe wieder auf auto: 1920 × 1080 mit 100 %, wie bis zum 13.12. 4K brächte auf diesem Bildschirm nichts, der Mac müsste das Bild wieder verkleinern.
- **Am 4K-Bildschirm:** Größe 200 % und die VM in 4K neu starten, wenn du es sagst. Vor jedem sichtbaren Start sehe ich jetzt nach, an welchem Bildschirm der Mac hängt.

## 3zd. Leiste links und rechts (14.12.)

Deine Antwort „Leiste links/rechts“ auf „Was soll als Nächstes kommen?“. Das ist der offene Teil von Punkt 3 aus 3v: „Die Fußleiste hat immer weniger Funktion: Ort in den Einstellungen wählbar (links, rechts, oben, unten).“ Unten und oben gibt es seit 3y.

**Gebaut (Branch `leiste-seite`, von `kopfleiste`)**
- **Einstellungen › Leiste › Position: Unten | Oben | Links | Rechts** (Befehl `leiste.setzen rand=links`). Links und rechts steht die Leiste als Spalte am Rand. Die Kacheln liegen daneben, mit demselben Abstand, und haben die ganze Höhe. Ein Wechsel startet die Leiste neu, nach einem Neustart kommt sie gleich an ihren Rand.
- **Senkrecht:**
  - Die Elemente stehen untereinander, die Gruppen „links, Mitte, rechts“ heißen dort oben, Mitte, unten. Eine Anordnung gilt so für alle vier Ränder.
  - Die Bilder der Desktops sind hochkant (40 px breit, so hoch wie das Seitenverhältnis sagt), die Domain des aktiven Fensters steht senkrecht, Uhr und Datum stehen in zwei Zeilen.
  - „Volle Breite“ heißt „Volle Höhe“.
  - Ausgeblendet gleitet die Leiste zur Seite weg; ruht der Zeiger am Rand, kommt sie, Super+Enter holt sie.
- **Menüs und Texte daneben:** Die Auswahl der Aufteilungen, das Ein/Aus-Menü, „Aufteilung anpassen“ und Fehler stehen neben der Leiste, zur Mitte hin. Das Ein/Aus-Menü steht auf der Höhe seines Knopfs, „Ausschalten“ am weitesten weg (rechts gespiegelt).
- **Wie das geht:** Die Seite der Leiste ist 504 px breit: 64 px Leiste und 440 px durchsichtiger Raum. Klicks gehen dort an die Fenster, außer auf ein offenes Menü: Dessen Rechteck meldet die Seite dem Daemon (neuer Befehl `leiste.raum`), der gibt es an cog. Solange ein Menü offen ist, liegt die Leiste über den Fenstern.
- **Einstellungen:** Senkrecht zeigen die Pfeile der Elemente hoch und runter, und der Schalter heißt „Datum unter der Uhr“. Die Vorschau in Einstellungen › Darstellung zeigt die Leiste an der Seite. Die Suche findet „Leiste links“ und „Leiste rechts“.
- **cog-Patch 0021 (`+onehumanity22`):** Leiste als Spalte am linken oder rechten Rand, dazu ein Rechteck der Eingabe neben ihr (Befehl `r…;`). Einzelheiten in `docs/webview.md`, „Leiste links und rechts“.
- **cog-Patch 0022 (`+onehumanity23`), Befund aus dem Test:** Ein Klick gleich an der Stelle, an der der Zeiger in eine Seite kam, ging an die Stelle, an der er zuletzt in ihr war. cog gab WebKit die Lage nur mit Bewegungen, beim Eintreten nicht.
  - Gesehen: Zeiger aus der Kachel zurück ins offene Menü, Klick auf „Hälften“, gewählt wurde nichts. In einer Kachel kam ein Klick oben gleich beim Eintreten unten an (dreimal von drei).
  - Das betraf jede Kachel, nicht nur die Leiste. Mit einer echten Maus folgt dem Eintreten meist noch eine Bewegung, dann traf der Klick. Kam der Klick genau beim Eintreten, traf er daneben.
  - Jetzt bekommt WebKit beim Eintreten eine Bewegung an diese Stelle.
- **Doku:** `docs/webview.md` (neuer Abschnitt, Nachtrag bei „Zeiger“, Paket), `docs/api.md` (`leiste.raum`, `rand`, `outputs[].leiste_rand`), `docs/packages.md`, `README.md`.

**Warum so**
- **Eine breite Seite statt eigener Fenster für Menüs:**
  - Unten stehen Menüs und Texte schon im durchsichtigen Raum über der Leiste (Patch 0009). Senkrecht liegt dieser Raum daneben.
  - Eigene Fenster (Popups) wären ein zweiter Weg mit eigener Ebene, eigenem Fokus und eigener Lebensdauer. Die breite Seite braucht in cog nur ein Rechteck mehr für Klicks.
- **Rechteck bis an die Leiste:** Zwischen Leiste und Menü liegen 8 px. Ohne sie im Rechteck verließ der Zeiger auf dem Weg ins Menü kurz die Seite, und die Kachel darunter bekam ihn.
- **Nur mit Raum und cog ab +22:** Mit älterem cog oder als Fenster bleibt die Leiste unten; die Wahl bleibt gespeichert, und die Einstellungen bieten links und rechts dann nicht an. Ein älteres cog läse die Ziffern von `r…;` als Befehle für die Tastatur, deshalb bekommt nur cog ab +22 den Befehl.

**Geprüft**
- `make test` 2657 grün (3 übersprungen).
- Neuer VM-Test `tests/vm/test_leiste_seite.py` auf dem jetzigen Stand: 58 von 58. Er prüft:
  - beide Ränder mit der Kachel daneben, Klicks neben der Leiste und den Klick gleich beim Eintreten;
  - die Auswahl der Aufteilungen, Anpassen, Ein/Aus (ohne einen Eintrag zu drücken), „+“ ziehen und „Volle Höhe“;
  - Ausblenden mit Rand, Super+Enter und Esc, den Neustart des Daemons und den Weg zurück nach unten.

  Einzelheiten in `docs/webview.md`, „Leiste links und rechts“.
- 25 weitere VM-Tests mit `+onehumanity23` grün, zusammen 871 Prüfungen: Zeiger, Klicks, Kopfleiste, Kontextmenü, die Leiste unten und oben, Dateiauswahl, Programme, Felder teilen. Sie liefen vor den neuen Texten der Einstellungen. Danach liefen `leiste_oben` und `g1`, die Einstellungen › Leiste öffnen, mit `ausblenden`, `leiste_farben` und `aufteilung` auf dem jetzigen Stand noch einmal: 171 von 171.
- Mit `+onehumanity22` scheiterte nur der Klick auf „Hälften“ (47 von 48); daraus wurde Patch 0022.
- Bilder: `artifacts/leiste-seite-*.png`, 13 Stück, alle angesehen. Zum Beispiel:
  - `leiste-seite-1-links.png`: Leiste links, Kachel daneben;
  - `leiste-seite-energie-rechts.png`: Ein/Aus gespiegelt, „Ausschalten“ am weitesten weg;
  - `leiste-seite-6-geholt.png`: ausgeblendet, am Rand geholt;
  - `leiste-seite-7-einstellungen.png`: Position mit Links und Rechts, „Datum unter der Uhr“.

**Ungetestet**
- Nur im Bild: Einstellungen › Leiste und › Darstellung bei senkrechter Leiste (Position, Orte, Pfeile, Texte, Vorschau).
- Nur im Unit-Test: der Hinweis „Was ist neu?“ und die Griffe der Kopfleiste neben der Leiste.
- Nur an einem Rand: Auswahl der Aufteilungen, „+“ ziehen und „Volle Höhe“ nur links; Ausblenden, Super+Enter und Neustart des Daemons nur rechts.
- Gar nicht:
  - Bilder der Desktops senkrecht ziehen und ablegen, Fehlertexte neben der Leiste.
  - Größe 125 % bis 200 %, niedrige Bildschirme (dort müsste die Leiste Stufe für Stufe kleiner werden), viele Desktops.
  - Zwei Bildschirme, echte Hardware, Berührung.
- Nicht in deiner Anzeige-VM (dort läuft `+onehumanity21` aus 3zc). Seit 21.12. auf main (Fast-Forward mit 3zh), nichts gepusht.

**Grenzen**
- Der Raum neben der Leiste ist 440 px breit; breitere Menüs brechen um (die Auswahl der Aufteilungen höchstens 420 px).
- Ausgeblendet nimmt der Streifen von 2 px am Rand den Kacheln dort den Zeiger, wie unten und oben.
- Ein Wechsel des Randes startet die Leiste neu; sie ist dabei kurz weg.

## 3ze. Schlank und flüssig, auch in der VM (20.12.)

Deine Worte (20.12.): „Wir müssen das ganze System noch rund bekommen. Ich glaube, wir haben hier noch ein bisschen Grundsatzproblem. […] Ich will hier ein System aufbauen, was im Gegensatz zu Windows lange nicht so viel Arbeitsspeicher frisst, möglichst schlank ist und auch in meiner VM flüssig läuft, hier auf macOS.“

**Befund: drei Grundsatzprobleme** (alle Messwerte in `docs/webview.md`, „Speicher und Bildrate in der VM“)
1. **Jede Fläche ist ein ganzer Browser.**
   - Leiste, Suche, Sperr-Seite und jede Kachel sind je eine WebKit-Instanz mit fünf Prozessen: 155–175 MiB bei 1280 × 800, 210–265 MiB in 4K mit 200 %.
   - Drei davon liefen immer, auch die unsichtbare Sperr-Seite.
   - Die eigene Instanz je Kachel bleibt (Abschottung, gewollt). Sparen lässt sich nur an dem, was ständig läuft.
2. **In der VM zeichnet die CPU alles, und das ohne Takt.**
   - Die VM hat keine Grafikkarte: QEMU aus Homebrew kann keine 3D-Beschleunigung, es gibt nur `virtio-gpu-pci`.
   - virtio-gpu meldet jeden Bildwechsel sofort als fertig. Sway zeichnete deshalb so oft es konnte, und die Seiten zeichneten mit.
   - Eine einzige animierte Seite, das Spendenbanner auf Wikipedia, brauchte rund 4 Kerne, in Full HD wie in 4K.
   - Stromsparen greift in der VM nicht, also weder das Drosseln ohne Fokus noch das Einfrieren unsichtbarer Kacheln. „Automatisch“ zählt nur auf einem Laptop mit Akku, und die VM hat keinen.
3. **macOS bekommt Speicher der VM nicht zurück.**
   - Was der Gast einmal belegt hat, bleibt beim Mac. Das gilt auch mit Ballon und „free page reporting“ (gemessen).
   - Auf Dauer zahlt der Mac also die eingestellte Größe; deine Anzeige-VM hat 6 GB.
   - Dein Mac hatte beim Messen 9,7 von 10 GB ausgelagert.

Dazu kommt 4K mit 200 %: Mit vier Fenstern kostet es ein Drittel mehr Speicher als Full HD (1868 statt 1407 MiB PSS), und die animierte Seite braucht 392 statt 150 % CPU.

**Umgesetzt (Branch `schlank`, von `leiste-seite`)**
- **Sperr-Seite nur, solange gesperrt (e465f06):**
  - Sie startet beim Sperren und endet nach dem Entsperren.
  - Gesperrt ist trotzdem sofort: Der Daemon versteckt alles schon vor ihrem Start. Bis ihr erstes Bild da ist (in der Test-VM 0,4 s), sieht man nur den Hintergrund, und kein Fenster hat den Fokus.
  - Das spart ständig eine ganze Instanz. In 4K ohne Fenster sinkt PSS von 902 auf 697–703 MiB (gut ein Fünftel weniger), mit vier Fenstern von 2080 auf 1866–1870 MiB.
- **Takt in der VM (01698a5):**
  - Auf virtio-gpu zeichnet Sway höchstens einmal je Bildwechsel (`max_render_time 1`), und die Ausgabe läuft mit höchstens 60 Hz. QEMU bot 75 Hz an, im Vollbild die Rate deines Bildschirms (3zb: 144 Hz).
  - Die animierte Seite in Full HD braucht jetzt 150 statt 404 % CPU, Sway 9 statt 23 %.
  - In 4K bringt es wenig, 392 statt 401–413 %: Dort ist schon ein einzelnes Bild so teuer.
  - Echte Grafik gibt den Takt selbst vor; dort ändert sich nichts.
- **Messwerkzeug `tests/vm/probe_bedarf.py` (dcf9c72):** Speicher (PSS, USS) und CPU je Webview, Daemon und Sway.
- **Doku:** `docs/webview.md` (neuer Abschnitt), `docs/api.md` und `docs/security.md` (Sperr-Seite).

**Ausprobiert, ohne nennenswerte Wirkung (nicht übernommen)**
- WebKit-Schalter für Teil-Neuzeichnen, `--doc-viewer`, `--web-mem-limit`.
- Weniger llvmpipe-Threads: Das spart CPU nur, weil weniger Bilder entstehen.
- JIT aus für System-Seiten: zusammen etwa 30 MiB.
- Der Ballon: macOS gibt nichts frei.

**Nicht gemacht:** Die Suche erst beim ersten Öffnen starten. Das spart 160–260 MiB, aber Super öffnet sie dann erst nach etwa einer Sekunde. Die Suche soll sofort da sein, so steht es seit den Messwerten zu F7 und G in `docs/webview.md`.

**Geprüft (20.12., Test-VM `vm-fehler`, 1280 × 800, 4 GB, 4 Kerne)**
- `make test`: 2667 grün (3 übersprungen).
- VM-Tests: 23 betroffene Tests grün, 873 Prüfungen:
  - `m7`, `sperre`, `absturz`, `einrichtung`, `leer`, `skalierung`, `h2`, `h6`, `h3`, `neuladen`, `ausblenden`, `leiste_ebene`;
  - `bereit`, `m5`, `s5`, `fokus`, `a2`, `a4`, `s0`, `cog_paket`, `leiste_halten`, `e2`, `u2`.
- `test_sperre` mit der neuen Prüfung für die Lücke noch einmal: 64 von 64.
  - Die Prüfung lief, bevor die Sperr-Seite da war: Kein Fenster hatte den Fokus.
  - Die Seite stand nach 0,42 s.
- `test_speicher` auf dem neuen Stand: 14 von 14. Sechs Kacheln mit je 450 MiB liefen, kein Seitenprozess wurde beendet; danach lagen 714 MiB in zram (10.12.: 945 MiB).
- `test_m7` (echter Start auf tty1), Oberfläche (PSS von `one`):
  - ohne Kachel 457 MiB (6.12.: 564 MiB);
  - mit vier Kacheln 928 MiB (6.12.: 1078 MiB).
- Messungen in der Test-VM in 4K (3840 × 2160, 200 %, 8 Kerne, 6 GB) und in Full HD.
- Bilder in `artifacts/`:
  - `schlank-4k-zwei-kacheln.png` und `schlank-fullhd-zwei-kacheln.png`: Testseite A und Wikipedia mit dem Spendenbanner als Hälften (angesehen);
  - `s5-1-gesperrt.png`: die Sperr-Seite mit Uhr und „Entsperren“, eine Sekunde nach dem Sperren (angesehen);
  - dazu `m7-*.png` und `speicher-voll.png` aus den Tests.

**Nebenbefund: Der Start in der VM ist 3 s langsamer als am 6.12.**
- Bis zur Shell vergehen 8,55 statt 5,49 s.
- Die Sitzung wartet auf `systemd-user-sessions`. Davor ordnet sich cloud-init ein: `cloud-init-network` braucht 3,0 s, nach `systemd-networkd-wait-online` mit 2,1 s.
- cloud-init dient nur der VM-Einrichtung (`docs/packages.md`). Was am 6.12. schneller war, habe ich nicht untersucht. Nicht geändert.

**Stromsparen auch in VMs (20.12., umgesetzt)**

Deine Antwort „Ja, auch in VMs“ auf „Soll Stromsparen „automatisch“ auch in VMs greifen?“.
- **Gebaut (9f60b6f):**
  - Der Gerätestatus fragt beim Start einmal `systemd-detect-virt --vm` (feste Argumentliste, keine Shell). `geraete.strom.vm` nennt die Art (`qemu`) oder `null`.
  - „Automatisch“ wirkt dann mit Grund `vm`, aber nur mit den leichten Maßnahmen: Kacheln ohne Fokus höchstens ¼ Kern, unsichtbare nach 30 s eingefroren. Die stärkeren (früher dimmen, Profil) brauchen Akkubetrieb.
  - Meldet eine VM einen Akku vom Wirt, gilt die Laptop-Regel.
  - Die Einstellungen zeigen „Aktiv – Automatisch: virtuelle Maschine, nur leichte Maßnahmen“.
- **Tests:**
  - Unit-Tests für Erkennung und Regel.
  - `test_s1`, `test_s3`, `test_s4` und `test_e4` sind umgestellt: `s3` und `s4` messen ohne Stromsparen mit „Aus“ und prüfen Einfrieren und Drosseln jetzt mit „Automatisch“.
  - **Gesamtlauf aller VM-Tests** (20.12., 14:03–14:52, `vm-fehler`, 1280 × 800, 4 GB, 4 Kerne; Stromsparen dabei immer wirksam): 91 von 91 Schritten grün, 87 Tests mit 2784 Prüfungen, 0 fehlgeschlagen.
    - Während des Laufs startete der Daemon 196-mal mit „Einfrieren unsichtbarer Kacheln: an“. Im Journal stehen 290 Zeilen zum Drosseln und 6 eingefrorene Kacheln.
    - `test_s4`: Die Animation ohne Fokus braucht ohne Stromsparen 152 % CPU (58 Bilder/s), mit „Automatisch“ 24 % (3,6 Bilder/s).
    - `test_s1`: `systemd-detect-virt` meldet `qemu`; die Abfrage dauert in der VM 2,5–3 ms.
    - `test_m7`: Oberfläche ohne Kachel 430 MiB PSS, mit vier Kacheln 862 MiB. Bis zur Shell 9,00 s, am Morgen 8,55 s. Der Unterschied liegt schon vor der Sitzung: `graphical.target` kam nach 8,52 statt 8,15 s.
- **Deine Anzeige-VM** bekommt das erst mit dem nächsten Einspielen (nicht gemacht).

**Bleibt, wie entschieden:** 4K mit 200 % nur am 4K-Bildschirm, sonst Full HD (deine Regel vom 13.12.). Was 4K kostet, steht oben: ein Drittel mehr Speicher, und eine animierte Seite braucht 392 statt 150 % CPU.

**Speicher der Anzeige-VM: 4 GB ab dem nächsten Start (entschieden 20.12.)**

Deine Antwort „Ja, 4 GB“ auf „Soll deine Anzeige-VM ab dem nächsten Start 4 statt 6 GB bekommen?“.
- Gestartet wird sie dann mit `VM_MEM=4096`, sonst wie bisher (4K-Bildschirm: 8 Kerne, 3840 × 2160, Größe 200 %).
- Sie läuft gerade nicht, alle VMs sind aus. Den Stand hat sie weiterhin aus 3zc; die Neuerungen von 3ze bekommt sie erst mit dem nächsten Einspielen.
- zram wächst mit (`min(ram, 8192)`, `systemd/zram-generator.conf`): Mit 4 GB passen bis zu 4 GB Daten komprimiert in den Arbeitsspeicher.

Die Gründe:
- 6 statt 4 GB kosten den Mac auf Dauer 2 GB mehr.
- Mit vier Fenstern sind 1,6 GB (Full HD) bis 2,3 GB (4K) benutzt.
- In der Test-VM mit 4 GB und zram laufen sechs Kacheln mit je 450 MiB, ohne dass der Kernel einen Seitenprozess beendet (`test_speicher`, heute 714 MiB in zram, am 10.12. 945 MiB).
- Die 6 GB stammen vom 9.12. (3o, drei CryptPad-Kacheln mit 150 %), noch ohne zram und mit Sperr-Seite. Ob 4 GB in 4K mit echten CryptPad-Kacheln jetzt reichen, habe ich nicht gemessen.

**Ungetestet**
- Kein `make vm-test-user` (frische VM im Profil user).
- Echte Hardware: Dort setzt der Kern keinen Takt, die Grafik gibt ihn vor (gewollt).
- Der Takt im Vollbild von QEMU (144 Hz an deinem 4K-Bildschirm): nicht ausprobiert, nur ohne Fenster (75 Hz, Full HD und 4K).
- Wie flüssig es sich anfühlt: Gemessen habe ich CPU und Speicher, nicht das Bild auf deinem Bildschirm.
- In deiner Anzeige-VM ist nichts geändert. Seit 21.12. auf main (Fast-Forward mit 3zh), nichts gepusht.

## 3zf. Rundgang aus Nutzersicht (20.12.)

Deine Worte (20.12.): „baue weiter und schau wirklich mal aus consumer sicht drauf was wir noch verbessern muessen damit es ne runde sache ist das os es muss ueberall schick aussehen und sinn ergeben und auf ersten blick klar sein was man machen kann. bitte mach keine fehler“

**Wie ich geschaut habe**
- Neue Probe `tests/vm/probe_rundgang.py` (c918f3d): geht jede Oberfläche durch wie jemand, der das System zum ersten Mal sieht, und macht von jeder ein Bild (31 Bilder, Full HD, Größe auto).
  - Leere Felder, Plus, Suche leer und mit Text, Adresse, Website, Kopfleiste, Rechtsklick, zwei und vier Fenster, Leiste mit Menüs und Aufteilungen, Sperrbildschirm.
  - Alle Bereiche der Einstellungen, Dateien, Store, Inbox, Vorlage, Rechner, Notizen, Ladefehler.
- Jedes Bild angesehen: Was versteht man nicht? Was sieht unfertig aus? Was sagt etwas Falsches?

**Befunde und was daraus wurde** (Branch `rund`, von `schlank`)
1. **Websites sahen alt aus (61cc324).**
   - Wo einer Website ihre Schrift fehlte, bekam sie DejaVu Sans: bei `sans-serif`, Arial, Helvetica, `system-ui`, Segoe UI. Fast jede Seite war breit, Überschriften brachen um (debian.org: „THE OPERATING SYSTEM“ in zwei Zeilen). Emoji waren schwarz-weiß.
   - Jetzt bekommen `sans-serif` und die Systemschriften von Mac und Windows Inter wie die Oberfläche. Arial, Helvetica, Times New Roman und Courier New bekommen die maßgleichen Liberation-Schriften, damit nichts umbricht. Emoji sind farbig.
   - Zwei Pakete, `fonts-liberation` (4,2 MB) und `fonts-noto-color-emoji` (11 MB), beide ohne Abhängigkeiten (`docs/packages.md`). Dazu Regeln für fontconfig in `systemd/fontconfig-onehumanity.conf`, im Gerät `/etc/fonts/conf.d/52-onehumanity.conf`.
   - Speicher mit debian.org und einer Seite voller Emoji, je zwei Läufe: PSS-Summe 933–935 MiB statt 933–941 MiB. Kein messbarer Unterschied; nur der Datei-Cache wächst um 35 MiB (gibt der Kernel bei Bedarf frei).
   - Nicht gelöst: ❤️ mit Variationszeichen bleibt schwarz. WebKit nimmt dafür das Textzeichen aus DejaVu. 😀 👍 🎉 🌍 🇩🇪 sind farbig.
2. **Verschiedene Wörter für dasselbe (c50329c, 7ca9d6d, 700b8c1, 253e041, 991fa4f).**
   - Leiste und Suche sagten „Fenster“; Einstellungen, Store, Katalog und Inbox sagten „Kachel“, an einer Stelle „Web-Kachel“.
   - Jetzt überall „Fenster“ (englisch „window“); wo Anmeldungen gemeint sind, „Webseiten“. Intern heißt es weiter Kachel.
   - Das Changelog von 0.1.0 sagt jetzt auch „Fenster“, die Demo (`site/demo/`) zieht mit.
   - Dasselbe bei den Aufteilungen (700b8c1): Leiste und Einstellungen sagten „Aufteilung“, die Suche „Layout: Viertel“, „Neues Layout entwerfen“. Jetzt überall „Aufteilung“. Wer „layout“ tippt, findet weiter alles.
   - Auch die Meldungen, die die Suche als „Nicht möglich – …“ und die Leiste als Hinweis zeigen (253e041): „Keine aktive Kachel“ → „Kein Fenster aktiv“, „höchstens 16 Kacheln“ → „Höchstens 16 Fenster gleichzeitig“, „System-Kacheln … lassen sich nicht als Favorit merken“ → „Als Favorit merken geht nur bei Webseiten und Programmen“.
   - Beim Prüfen in der Test-VM fiel der Rest auf (991fa4f): „Aktives Fenster schließen“ ohne Fenster meldete „keine Kachel hat den Fokus“, jetzt „Kein Fenster aktiv“. Ebenso „Fenster … gibt es nicht“, „Das Fenster hat keinen Upload-Ordner“, „Zum Tauschen zwei verschiedene Fenster angeben“ und „Diese Adresse ist gesperrt“. Die Fehlercodes bleiben.
3. **Die leere Suche zeigte eine Zeile, die wie ein Treffer aussah (7ca9d6d, 0e1ae2b).**
   - Ohne Eingabe stand blau markiert „Adresse, Favorit, Arbeitsraum oder Befehl eintippen – z. B. debian.org · viertel · speichern arbeit“. Enter tat nichts, und „viertel“ versteht niemand.
   - Jetzt zeigt die leere Suche nur die Apps. Das Eingabefeld sagt selbst „Suchen, Adresse eingeben oder Befehl …“.
   - Die Demo im Browser (`site/demo/`) zieht mit (0e1ae2b), in einer Vorschau am Mac geprüft. Die Website zeigt das erst nach dem nächsten Veröffentlichen.
4. **Einstellungen sagten Dinge, die man nicht verstehen kann (b58a937, 53ce73b).**
   - Netzwerk: „Über Kabel verbunden (enp0s1)“ → „Über Kabel verbunden“. Ohne Verbindung steht in der Seitenleiste „Offline“ statt „Aus“. Ohne WLAN im Gerät ist der graue Knopf „Netze suchen“ weg, der nichts tat.
   - Konto: In der Seitenleiste stand „Aus“ oder „An“. Jetzt steht dort nichts, wenn ein Passwort gesetzt ist, sonst „Kein Passwort“.
   - Passwort-Hilfe: Sie verwies auf eine „Geräteverwaltung“, die es nicht gibt. Jetzt ehrlich: „Gut merken: Ein vergessenes Passwort lässt sich nicht zurücksetzen.“
   - Zwischenspeicher: Die Hilfe sagte, Anmeldungen würden beim Schließen gelöscht. Mit Passwort bleiben sie seit H3. Jetzt: „Anmeldungen bei Websites gehören nicht dazu (siehe Konto).“
   - Über dieses Gerät: unter „One Humanity OS“ die Version („Version 0.1.0“) statt ein zweites Mal Debian, das in der Zeile System steht.
   - Sperrbildschirm: „Dämmerung“ war abgeschnitten („Dämmer…“); die Hintergründe stehen jetzt in breiteren Spalten. Der Hinweis zum eigenen Bild passt in eine Zeile.
5. **Store (b58a937, c50329c).**
   - Die Knöpfe „Öffnen“ standen in einer Reihe auf verschiedenen Höhen. Jetzt stehen sie unten an der Karte auf einer Linie.
   - „Repo-Adresse direkt eingeben“ → „GitHub-Adresse direkt eingeben“.
6. **Test-VM zeigte „{quatsch}“ in der Vorlage.** `test_e4` ließ seinen Testtext stehen; jetzt stellt er die Vorlage am Ende wieder her. Das betraf nur Test-VMs.

**Offen, deine Entscheidung**
- **Hell und dunkel gemischt.** Einstellungen, Store, Inbox und Rechner sind dunkel; Dateien, Notizen, Vorlage und Suche sind hell. Mit vier Fenstern sieht man beides nebeneinander. Vorschlag: alle System-Seiten in einem Aussehen (dunkel wie die Leiste), später eine Einstellung Hell/Dunkel. → Entschieden (20.12.): „Ja, alle dunkel“, umgesetzt in 3zg.
- **Rechtsklick ins Leere tut nichts.** Das Menü kommt nur, wo es etwas anzubieten gibt (Kopieren, Bild oder Link herunterladen; so gewollt seit 3t). Wer ein Menü wie im Browser erwartet, sieht nichts. Auch auf dem Foto der Konferenz auf debian.org kommt nichts: Für WebKit ist es kein Bild. Möglich wären „Zurück“ und „Neu laden“ im Menü; das ginge nur mit einem geänderten cog-Patch 0017.
- **Leeres Feld zeigt nur ein Plus.** Wer das System zum ersten Mal sieht, weiß nicht sicher, was der Klick tut. Eine Beschriftung („Fenster öffnen“) kann die Ebene heute nicht zeichnen (`ebene.py` malt Formen, keinen Text); das wäre eigene Arbeit.
- **Die Suche spricht nur Deutsch.** Mit Sprache English bleiben Platzhalter, Fußzeile, Editor und Treffer deutsch: `suche.html` und `suche.js` haben keine englischen Texte, die Titel kommen deutsch aus `suche.py` (im Code gesehen, nicht im Bild). Übersetzen wäre eigene Arbeit: Seite, Treffer im Daemon, VM-Tests.

**Geprüft** (20.12., Test-VM `vm-fehler`, 1280 × 800 und für den Rundgang 1920 × 1080, 4 GB, 4 Kerne)
- `make test`: 2677 grün (3 übersprungen), zuletzt auf dem Endstand; neu `tests/unit/test_schriften.py`.
- Neuer VM-Test `test_schriften`: fc-match und eine Kachel, die je Schriftfamilie die Breite desselben Textes misst und ein 😀 auf gelbe Pixel prüft. Vor der Änderung 20 von 31 Prüfungen rot, danach 31 von 31 grün.
- Rundgang noch dreimal: nach den Textänderungen, mit dem Endstand samt Schriften und „Aufteilung“, zuletzt mit allen Meldungen und dem neuen Rechtsklick (`artifacts/rundgang-nachher/`). Die ersten beiden Male alle 31 Bilder angesehen, beim letzten Mal mit dem Lauf davor verglichen: Außer Bild 08 unterscheiden sich nur Uhrzeit, Zeit einer Testnotiz, Zwischenspeicher, freier Platz und Laufzeit.
  - Bild 08 (Rechtsklick) zeigte kein Menü: Der Klick ging ins Leere, und dort bietet das Menü nichts an (so gewollt seit 3t). Jetzt klickt der Rundgang auf das Bild „People“, das Menü zeigt „Bild herunterladen“ und „Link herunterladen“ (c3c8769).
  - Die Uhr der Test-VM geht nach UTC (Zeitzone nie gewählt); auf dem Gerät wählt man sie bei der Einrichtung.
- VM-Tests der betroffenen Bereiche, einzeln: alle grün.
  - `test_suche` 33, `test_e4` 35, `test_schriften` 31, `test_g2` 40, `test_f5` 27, `test_a5` 37 Prüfungen.
  - `test_a6` 22, `test_h2` 43, `test_h3` 75, `test_s1` 17, `test_sperre` 64, `test_cache` 33 Prüfungen.
  - `test_h6` war zuerst bei 4 von 60 Prüfungen rot. Er klickte „Abmelden“ an einer festen Stelle, und der kürzere Passwort-Hinweis hatte den Knopf um 15 px gehoben. Jetzt sucht der Test den Knopf im Bild (f812adf); danach 61 von 61 grün.
- Gesamtlauf: alle 90 VM-Tests aus `make vm-test`, jeder einzeln in `vm-fehler` (Stand f812adf, 17:46–18:36). Alle grün, keine Zeile „FEHLT“; die 88 Tests mit Summenzeile zusammen 2817 Prüfungen, 0 fehlgeschlagen.
  - Danach geändert: nur Meldungstexte (253e041, 991fa4f), die Demo und die Probe des Rundgangs. Die Meldungen in `vm-fehler` nach Neustart des Daemons mit `onectl` geprüft: `kachel.schliessen` und `kachel.allein` ohne Fenster sagen „Kein Fenster aktiv“, `favorit.hinzufuegen` und `favorit.umschalten` auf der Vorlage „Als Favorit merken geht nur bei Webseiten und Programmen“.
- Frische VM im Profil user (`tests/vm/test_user_profil.sh`, wie `make vm-test-user`, nur ohne den Schritt `vm-image`: Das Image lag schon geprüft vor): Beide Starts zeigen alle 26 Punkte des Selbsttests OK, kein SSH, keine Anmeldung auf der Konsole, 0 Fehler. Das erste Bild ist die Einrichtung (`artifacts/e2-user-profil.png`).
- Bilder: `artifacts/rundgang-vorher/` und `artifacts/rundgang-nachher/` (je 31), `artifacts/schriften-vorher.png` und `artifacts/schriften-nachher.png` (debian.org und die Schriften-Testseite nebeneinander).

**Ungetestet**
- Geräte, die nur OS-Updates bekommen, erhalten die neuen Schriften nicht: Ein OS-Update bringt Code, keine Debian-Pakete (wie bei zram). Auf ihnen sieht es aus wie bisher.
- Ob die frische VM im Profil user die beiden Schriftpakete wirklich hat, prüft ihr Selbsttest nicht, und ohne SSH kann ich nicht nachsehen. cloud-init installiert sie, install.sh holt sie sonst nach. Die Paketnamen sind dieselben, mit denen install.sh sie in `vm-fehler` installiert hat (`test_schriften` 31 von 31).
- Echte Hardware, deine Anzeige-VM: nichts geändert. Seit 21.12. auf main (Fast-Forward mit 3zh), nichts gepusht.

## 3zg. Alle System-Seiten dunkel (20.12.)

Deine Antwort (20.12.) auf meine Frage aus 3zf („Sollen alle System-Seiten dunkel werden wie die Leiste?“): „Ja, alle dunkel“

**Vorher**
- Dunkel: Einstellungen, Store, Inbox, Rechner, Ansicht, Sperre, Einrichtung, Hinweise, Fehlerseiten und die Leiste (Standard).
- Hell: Dateien, Notizen, Vorlage und die Suche mit ihren Editoren („Vorlage bearbeiten“, „Aufteilung entwerfen“). Mit vier Fenstern sah man beides nebeneinander.

**Jetzt** (Farben wie `basis.css` der Einstellungen; Branch `rund`)
- Grund #0c0c0d, Seitenleisten #141415, Felder, Vorschau und Dialoge #1c1c1e, Menüs #2c2c2e, Schrift #f5f5f7, leise Schrift #98989d (6,8 : 1).
- Blau als Fläche mit weißer Schrift weiter #0071e3 (4,7 : 1), so auch die gewählte Zeile der Suche. Als Schrift, Symbol oder Ring auf dem dunklen Grund heller: #0a84ff in Dateien (5,1 : 1), #409cff in Suche und Vorlage (6,9 : 1).
- Rot ebenso: als Schrift #ff6961 (6,9 : 1), als Fläche #d70015 (weiße Schrift 5,4 : 1).
- Notizen behalten ihr Gelb. Das Plus darauf ist jetzt dunkel (9,7 : 1; ein weißes hätte 1,7 : 1).
- Meldungen unten in Notizen und Dateien: hell auf dunkel wie in den Einstellungen.
- Fokusringe deutlicher als vorher: in Dateien 3,4 : 1, in der Suche 3,6 bis 3,9 : 1, in Notizen 3,0 : 1 (hell waren es 1,2 bis 1,5 : 1).
- Rechner: Grund #0c0c0d statt #1c1c1e, damit er neben den anderen nicht heller aussieht.
- Die Suche dunkelt die Kachel darunter etwas stärker ab (30 % statt 18 %), damit sich die dunkle Karte auch von hellen Websites abhebt.
- Websites bleiben, wie sie sind.
- Demo im Browser (`site/demo/`) zieht mit: Suche, Notizen, Rechner, die Platzhalter der Apps (Websites bleiben hell). Am Mac in einer Vorschau angesehen; die Website zeigt das erst nach dem nächsten Veröffentlichen.
- README: „Design: dunkel und ruhig …“

**Beim Ansehen gefunden und behoben**
- Umbenennen in Dateien: Vom blauen Ring um das Namensfeld waren nur die Ecken zu sehen. Er lag außen am Feld, und das Element darum schneidet ab (`overflow: hidden`); jetzt liegt er innen. Das lag am CSS, nicht an den Farben.
- Notizen: Das Datum der gewählten Notiz hätte auf dem Gelb nur 4,0 : 1 gehabt, jetzt 5,1 : 1.
- Dateien in der Symbolansicht: Ohne Fokus war die Auswahl unsichtbar („1 von 4 ausgewählt“, nichts hervorgehoben), ebenso der Hintergrund des Ziels beim Ziehen. Eine Regel der Symbolansicht setzte den Hintergrund zurück und gewann, weil sie gleich stark ist und später steht. Der Fehler war seit 8.12. da, hell wie dunkel; kein VM-Test nutzt die Symbolansicht.

**VM-Tests angepasst**: Fünf hingen an den hellen Seiten. Ein Agent hat alle VM-Tests danach durchsucht; jede Stelle habe ich selbst nachgesehen.
- `test_e5` fand das Raster des Editors an seiner hellen Farbe (#e8e8ed). Jetzt #2c2c2e auf einer großen Fläche um die Mitte, weil Namensfeld und Knöpfe dieselbe Farbe haben.
- `test_teilen` sah über der weißen Seite von Notizen nach der dunklen Kontur. Auf der dunklen Seite war das schon vor dem Ziehen erfüllt: Der Test drückte Esc zu früh, und 3 von 32 Prüfungen wurden rot. Jetzt prüft er wie beim Rechner die Tönung, dazu Ring und Kreis in der Akzentfarbe, nur an Punkten, die vorher nicht schon so aussahen (etwa weiße Schrift bei weißem Akzent), und vorher, dass nichts davon zu sehen ist; mit der Leiste oben ist das eine Prüfung mehr (33).
- `test_dateien_neu`: „leere Zeile“ hieß weiß, und „Menü zu“ hieß „nicht dunkel“. Jetzt der Grund der Liste und „nicht blau“.
- `test_leiste_ansicht`: „nichts tritt zurück“ zählte nur Stichproben, die sich deutlich vom schwarzen Desktop abheben; auf den dunklen Seiten waren es zu wenige. Jetzt: Die Stichproben sehen aus wie vorher.
- `test_bereit` blieb grün, prüfte aber weniger: Schwarz (noch nicht gezeichnet) liegt nur 37 neben dem dunklen Grund und galt als „gleich“. Jetzt strengere Grenzen (unter 24 statt 48; „fast schwarz“ höchstens 6 statt 10).

**Geprüft** (20.12., Test-VM `vm-fehler`, 1280 × 800, für den Rundgang 1920 × 1080, 4 GB, 4 Kerne)
- `make test`: 2677 grün, 3 übersprungen (mit dem Endstand).
- Rundgang mit dem Endstand (31 Bilder, Full HD) angesehen, dazu Bilder der Teile, die der Rundgang nicht zeigt (1280 × 800): Suche mit Hinweis, beide Editoren (mit drei Feldern), Dateien mit Auswahl, Menü, neuem Ordner, Symbolansicht, Schnellansicht und Dialog „Kopieren nach …“, Notizen schmal im Sechstel, vier Fenster mit und ohne Suche.
- Gesamtlauf, alle 90 VM-Tests einzeln wie `make vm-test`, zweimal:
  - Mit dem Stand vor den letzten Änderungen (ohne die stärkere Abdunkelung hinter der Suche und ohne vier der angepassten Tests): 86 grün, 2810 von 2817 Prüfungen. Rot die drei Tests in alter Fassung (siehe oben) und `test_u2`: deb.debian.org lief über IPv4 in eine Zeitüberschreitung, über IPv6 war es erreichbar; einzeln danach 23 von 23.
  - Mit dem Endstand: 89 grün, 2817 von 2818 Prüfungen. Rot nur `test_ansicht`: Nach dem Neustart der PDF-Ansicht stand nach den festen 4 s erst ihre Werkzeugleiste, die Seite noch nicht; einzeln danach 44 von 44. Die PDF-Ansicht nutzt keine der geänderten Dateien.
  - Danach den Fix der Symbolansicht eingespielt: `test_ansicht` 44 von 44, `test_dateien_neu` 21 von 21, `test_dateien_ziehen` 10 von 10, `test_dateien_kopieren` 8 von 8, die Bilder der Teile neu.
- Bilder: `artifacts/rundgang-dunkel/` (31) und `artifacts/dunkel-teile/` (15).

**Offen**
- Neuer Ordner (Strg+Umschalt+N): Solange der Name noch nicht steht, bleibt die vorige Auswahl blau; im Finder ist dann schon der neue Ordner gewählt. Nur das Aussehen, nicht geändert.

**Ungetestet**
- Echte Hardware und deine Anzeige-VM: nicht angesehen.
- Eine Einstellung Hell/Dunkel gibt es nicht; das wäre eigene Arbeit.
- Seit 21.12. auf main (Fast-Forward mit 3zh), nichts gepusht.

## 3zh. Runde aus Nutzersicht: Befunde aus den Bildern, Englisch (21.12. nachts)

Dein Auftrag (20.12.): „baue weiter und schau wirklich mal aus consumer sicht drauf was wir noch verbessern muessen damit es ne runde sache ist …“, in der Nacht: „arbeite bitte bis das kontinget aufgebraucht ist“. Gebaut auf dem Branch `rund` (Worktree `build/wt-schlank`), am 21.12. **auf main** per Fast-Forward („Ja, auf main“): main ede2f2a → 5e87d27, 150 Commits mit 3s bis 3zh, `make test` 2693 grün, 3 übersprungen. Nichts gepusht.

**Vorgehen:** Vier Agents haben die Bilder in `artifacts/` nach Bereichen durchgesehen, mit den Augen eines Erstnutzers: Einrichtung und Konto; Store, Apps, Updates und Inbox; Dateien, Ansicht und Programme; Desktop, Leiste und Fehlerseiten. Jeden Befund habe ich im Code oder in der Test-VM nachgesehen, bevor ich etwas geändert habe. Einige waren Testartefakte oder sind bewusst so (siehe unten). Zum Schluss hat ein weiterer Agent die Änderungen dieser Nacht unabhängig durchgesehen, ohne selbst etwas zu ändern. Seine drei Befunde waren echt (Notizen zweimal, Suche); jeden habe ich zuerst mit einem Test nachgestellt, der am alten Code scheitert, und dann behoben.

**Behoben**
- Einrichtung und Konto:
  - Unter den Passwortfeldern steht die Regel wie in Einstellungen › Konto („4 bis 128 Zeichen. Gut merken …“).
  - Ein Punkt je Schritt, den es gab; auf der letzten Seite fehlt keiner mehr.
  - „Die Passwörter stimmen nicht überein“.
  - „Abmelden“ steht in einer eigenen Gruppe; vorher stand es unter „Anmeldungen bei Websites“.
  - „Alle Anmeldungen entfernen“ ist aus, wenn nichts gespeichert ist; „Für eine Website gespeichert“.
  - „Ändern“ ist ein Knopf.
- Zeitzonen: deutsche Namen bekannter Städte und Regionen, rechts das Land. Die Suche findet Stadt oder Land, deutsch und englisch, ohne Akzente, auch Länder ohne eigene Zone („Niederlande“). Einstellungen: „Wien – Österreich“.
- Websites in der Sprache des Systems: cog Patch 0023 (`+onehumanity24`), Accept-Language, `navigator.language` und Intl; CryptPad und PDF-Ansicht kommen deutsch.
- Store und Inbox:
  - Knöpfe sagen, was sie tun („1 Update installieren“, „Ausblenden“ für eine Nachricht).
  - Ohne Fachwörter: „Version 1.0.0“, „Geprüft“, „Lizenz MIT“, „Darf Daten laden von“, die Prüfsumme zuletzt. Tag und SHA-256 gehen unverändert an `app.installieren`.
  - Keine Erfolgsmeldungen mehr.
  - Karten ohne „Öffnen“ sagen, warum: „Die Webseite dieses Projekts lässt sich hier nicht öffnen: Die Adresse ist unsicher oder ungewöhnlich.“ bzw. „Keine Webseite zum Öffnen, nur das Projekt auf GitHub“. Dazu meldet `store.suchen` `webseite_abgelehnt`, die Adresse selbst nicht.
  - Inbox, Debian-Sprung: „Für einen späteren Umstieg“ über Speicher und Netzteil statt der Frage „Wäre dieses Gerät bereit?“.
- Einstellungen:
  - Keine Meldung nach einer Wahl, die die Seite selbst zeigt.
  - Leiste: ein verständlicher Satz statt „Ort wählen; ‹ › verschiebt …“.
  - In schmalen Fenstern haben die Bereiche ihren Namen als Tooltip und für Vorleser.
  - Updates: „Zurück auf 0.1.0“ statt „Zurück“. „Wartet auf Neustart“ statt „Neustart nötig“, das dringender klang als „Neustart empfohlen“. Dazu „Systempakete“, „seit einem Tag“ und „seit heute“.
  - Desktop-Programme: „abgeschirmt vom System“ statt „strenge Sandbox“, die Hilfe ohne „Dateidialog“ und „Angriffsfläche“, „An – noch keine Programme installiert“.
  - Sprache: „Andere offene Fenster wechseln, wenn du sie neu öffnest“.
  - Dateien › Öffnen mit: „Keine App“ statt „Nicht öffnen“.
  - Energie: „Aktiv: am Netzteil nur leichte Maßnahmen“; die Wahl steht nicht mehr ein zweites Mal in der Zeile.
  - Updates: „Nur Updates mit neuen Rechten“ statt „Keine ohne neue Rechte“. Tage wie in Inbox, Store und Notizen: „zuletzt 21. Dez. 2026“, die letzte Prüfung und der Verlauf „21. Dez. 2026, 01:36“. Nur die Spalte „Geändert“ in Dateien bleibt kurz („21.12.2026, 01:36“).
  - Zahl und Einheit stehen mit geschütztem Leerzeichen („135 MB“, „30 %“) und brechen nicht mehr auseinander, auf allen Seiten.
- Leiste:
  - Ladefehler als kurzer Satz, das Genaue im Tooltip.
  - Hinweise passen in ihren Raum (etwa 60 Zeichen).
  - Unverschlüsselte Seiten: durchgestrichenes Schloss in Warnfarbe statt „http · “. Ein offenes Schloss sah in 13 px aus wie ein geschlossenes; im Bild gesehen.
- Suche:
  - „Einstellungen“ passt ins kleinste App-Raster.
  - Fenster mitgelieferter Apps und die Apps tragen Farbe und Zeichen ihrer App (vorher alle dasselbe grüne Symbol).
  - Kurze Anfragen finden nichts mehr mitten in Stichwörtern: „no“ zeigt Notizen, nicht mehr die sieben Aufteilungen darunter (über „anordnung“). Im Titel zählt es weiter.
  - „speichern abend“ oder „save abend“ mit Tab oder geschütztem Leerzeichen vor dem Namen brachte die Suche zum Absturz (ihre Fehlerzeile); gefunden in der Durchsicht.
- Notizen: Eine Notiz heißt wie ihre erste Zeile und folgt ihr, bis man sie selbst umbenennt. Ohne brauchbare erste Zeile heißt sie wie bisher nach dem Datum. Nach der Durchsicht: Der Name folgt auch, wenn die Zeile selbst auf „(2)“ endet; eine geleerte Notiz heißt wieder nach dem Datum, bis eine neue erste Zeile kommt (vorher blieb der alte Name für immer); das Titelfeld zeigt den neuen Namen auch, wenn ein Speichern endet, während es den Fokus hat. Ein langer Titel endet mit „…“ statt mitten im Wort.
- Dateien:
  - Beim neuen Ordner ist gleich er gewählt (offen aus 3zg).
  - „Papierkorb leeren?“ mit einem Eintrag nennt ihn.
  - In schmalen Fenstern (bis 639 px) zeigt der Pfad nur den Ort, an dem man ist, statt „D… › Eing…“.
- Hinweise der Apps als ganze Sätze („Deine Arbeit ist weg, sobald du das Fenster schließt“).
- Englisch:
  - Notizen; Rechner mit Punkt als Dezimaltrennzeichen.
  - Suche mit beiden Editoren; mitgelieferte Apps mit Titel, Beschreibung, Hinweis und Stichwörtern; Wikipedia öffnet en.wikipedia.org.
  - Dateien, auch als Dateiauswahl.
  - Vorlage: Werte, Beschreibungen und Standardtext, solange kein eigener Text gespeichert ist.
  - Store: Lässt sich eine App nicht installieren, steht „Can’t be installed“; den Grund schreibt der Daemon deutsch, er steht im Tooltip.
  - Die Suche bleibt offen, solange das System läuft, und folgt der Sprache mit jeder Antwort (Feld `sprache` in `GET /api/suche`).

**Geprüft** (21.12. nachts, Test-VM `vm-fehler`, 1280 × 800)
- `make test`: 2693 grün, 3 übersprungen (Stand 6f624b6).
- Gesamtlauf aller VM-Tests (Stand 8cf7c40, 02:37–03:27): 91 von 92 Schritten grün, 2820 Prüfungen. Rot war nur `test_programme1`, durch meinen Text: Der längere Satz unter „Desktop-Programme“ brach um und schob den Knopf unter die feste Klickstelle des Tests. Satz gekürzt („… abgeschirmt vom System“), danach 43 von 43.
- Nachlauf mit dem neuen Stand, alle grün: `test_programme1` 43, `test_suche` 33, `test_a5` 37, `test_a3` 33, `test_a6` 22, `test_oeffnen` 32, `test_sprung` 13, `test_ablegen` 14. Zwei Schritte fielen dabei zuerst nur durch meine Reihenfolge (eine Probe direkt nach dem Einspielen, `test_sprung` direkt nach `test_oeffnen`, das den Daemon anhält); einzeln grün.
- Gesamtlauf auf dem Endstand (Stand df8f3cb, 03:44–04:33): 92 von 92 Schritten grün, 2820 Prüfungen, keine fehlgeschlagen. Die Bilder der zuletzt geänderten Stellen angesehen (Inbox, Updates mit Verlauf, Öffnen mit, Energie, Desktop-Programme).
- VM-Tests nach den Änderungen, je Bereich, alle grün:
  - Dateien: `test_dateien_neu` 23, `test_f6` 30, `test_dateien_kopieren` 8, `test_dateien_ziehen` 10, `test_dateiwahl` 151.
  - Einrichtung und Konto: `test_einrichtung` 47, `test_h2` 43, `test_h3` 75, `test_h6` 61.
  - cog: `test_cog_paket` 19, `test_ansicht` 44, `test_g2` 40, `test_absturz` 60, `test_ladefehler` 57, `test_kopfleiste` 27, `test_klick` 7.
  - Store, Inbox, Updates: `test_a3` 33, `test_a5` 37, `test_a6` 22, `test_u6` 8, `test_u6b` 14, `test_u7b` 26, `test_sprung` 13.
  - Leiste, Suche, Fenster: `test_suche` 33, `test_ablegen` 14, `test_leiste_farben` 13, `test_leiste_ansicht` 24, `test_leiste_halten` 23, `test_leiste_oben` 38, `test_fenster` 20, `test_design` 9, `test_e5` 29.
  - Weitere: `test_g1` 55, `test_cache` 33.
- Proben mit Bildern, angesehen:
  - Englisch: Suche, Notizen, Rechner, Store, Dateien.
  - Diese Runde: Schloss in der Leiste, Symbole in der Suche, schmaler Pfad, Desktop-Programme, Updates, Store-Karten mit Grund.
  - Nach der Durchsicht: Notizname nach dem Leeren und Titelfeld (7 Prüfungen), langer Titel mit „…“, Updates deutsch und englisch, Store auf Englisch (4), der ganze Rundgang auf Englisch (31 Bilder). Deutsch steht dort nur noch, wo es unter „Offen“ steht, und in den Daten der Testserver.

**Geprüft und so gelassen**
- Testartefakt: WLAN-Schritt trotz Kabel (nur mit Testschalter).
- Kein Fehler: Nach einem falschen Passwort geht Tippen auf der Sperre immer ins Feld. Das fehlende Lautstärke-Symbol nach einem Neustart war in den Bildern dieser Nacht da.
- Bewusst so:
  - Das Ein/Aus-Menü ersetzt den rechten Teil der Leiste oder steht daneben.
  - Favoriten sind Farbfelder mit Nummer (Entscheidung vom 10.12.).
  - Die Vorschau eines neuen Felds ist durchscheinend, damit man sieht, was darunter liegt.

**Offen**
- Kopfleiste (cog, Patch 0018), nur mit einer neuen cog-Version zu ändern:
  - Sie schimmert über den Kopf einer Seite (Notizen).
  - „unverschlüsselt“ steht auch auf Englisch deutsch da.
- Weitere Stellen, die nur cog-Patches ändern können: die Fehlerseite eines Downloads nennt keinen Dateinamen, bei einem TLS-Fehler gibt es nur „Erneut versuchen“, die Absturzseite spricht von Prozess und Speicher.
- Englisch:
  - Die Ordner auf der Platte („Eingang“, „Notizen“) bleiben deutsch.
  - Notizen, Dateien, Rechner, Store, Inbox und Websites wechseln die Sprache erst beim nächsten Öffnen; die Einstellungen sagen das jetzt.
  - „Choose File“ (WPE), Tipps in OnlyOffice und Fehlermeldungen des Daemons bleiben, wie sie sind.
- Namen eigener Aufteilungen („Eigene-1“, ohne Leerzeichen und Umlaute).
- Klein, nicht geändert: Der Dateidialog der Programme ist hell (Portal, GTK).
- Deine Entscheidung:
  - Die Taste heißt überall „Super“.
  - Schrift für chinesische und japanische Zeichen (ein Paket mehr).

**Ungetestet**
- Echte Hardware und deine Anzeige-VM: nicht angesehen.
- Nichts gepusht.

## 3zi. Zweite Runde aus Nutzersicht: Einstellungen in der Hälfte, eine Form für Zeit und Größe, Suche (21.12. vormittags)

Dein Auftrag: „mach dannach weiter“, nach dem Fast-Forward von `rund` auf `main` (543e3ed). Gebaut auf `rund`, Test-VM `vm-fehler`.

**Vorgehen:** Drei Agents haben die Bilder aus 3zh noch einmal mit den Augen eines Erstnutzers durchgesehen: System-Seiten, Store und Apps, Desktop und Leiste. Jeden Befund habe ich im Code oder im Bild nachgesehen, bevor ich etwas geändert habe. Was ich nicht geändert habe, steht unten mit Grund.

**Behoben**
- Karten: Symbol „◎“ statt „⌖“, für das keine Schrift ein Zeichen hatte (in der Suche ein Kästchen mit „2316“). `test_schriften` prüft jetzt jedes Zeichen in den Symbolen der mitgelieferten Apps gegen die installierten Schriften (`fc-list :charset`).
- Store:
  - Kein grünes „Geprüft“ mehr neben „Unbekannte Quelle“, „Version 1.0.0“ ohne Haken, dazu „★ 3 auf GitHub“ und „Lizenz: MIT“.
  - Im Update-Dialog stehen „neu“ und „entfällt“ nur, wenn es das gibt.
  - Nach „Zurück auf 1.0.0“ kein Punkt am Reiter und keine Zeile für das Update auf die Version, von der man kam; „Öffnen“ bleibt der Hauptknopf.
  - „Installiert“ ohne Apps: Knopf „Apps entdecken“.
  - Hinweis der CryptPad-Apps: „Ohne CryptPad-Konto findest du deine Arbeit später nicht wieder“; Aufgaben „in Spalten planen“.
- Einstellungen:
  - In der Hälfte (bis 760 px breit) Suchfeld und Namen statt 14 Symbolen; nur unter 600 px bleiben es Symbole. Die Wahl der Größe und von „Bildschirm aus“ passt dort in eine Reihe.
  - Texte deutsch und englisch klarer, etwa „Wiederholen“, „Keine neue Version“, „Nach so vielen Minuten ohne Eingabe; kurz vorher wird er dunkler“, „This device has no Wi-Fi“.
  - Neustart empfohlen: ein Satz („Ein Sicherheitsupdate wartet seit 8 Tagen“) statt drei aneinandergereihter.
  - Die Passwortregel steht in der Karte unter den Feldern.
- Eine Form für Zeitpunkte und Größen auf allen Seiten (`Texte.wann`, `Texte.groesse` in `texte.js`): „Heute, 08:32“, „Gestern, 23:59“, sonst „30. Sept. 2026“, mit Uhrzeit, wo Platz ist; „27 Byte“, „12,6 MB“, nie „1.000 KB“. Ordner ohne Inhalt: „Leer“ statt „0 Objekte“. Vorher hatte jede Seite ihre eigene Form, und der Zwischenspeicher hieß bei kleinen Mengen „0 MB“. Das ersetzt die Ausnahme aus 3zh: Auch die Spalte „Geändert“ in Dateien zeigt „Heute, 08:33“, ältere Tage ohne Uhrzeit (passt in die schmale Spalte); die Uhrzeit steht rechts in den Angaben.
- Lesbarkeit: Hilfe-, Leer- und Platzhaltertexte in `--dim` (mindestens 4,5 : 1) statt `--leise` (2,8 bis 3,3 : 1). Leise Knöpfe mit dünnem Rand; „Löschen“ in Notizen ist ein Knopf.
- Suche:
  - Neues Fenster („+“, freies Feld, Super+N) ohne Text: nichts vorgewählt. Vorher war es das offene Fenster in der ersten Zeile, und Enter holte es nur nach vorn, obwohl unten „als neues Fenster öffnen“ stand.
  - Die Fußzeile folgt der gewählten Zeile: bei einem offenen Fenster „↵ zum Fenster wechseln“.
  - Editor „Neue Aufteilung“: Knopf „Abbrechen“ (vorher nur Esc), oben keine Lupe mehr, Hinweise ohne Technik („3 Felder · alles belegt“ statt „Raster voll“, „Kästchen“ statt „Einheiten“, die Namensregel als Satz).
- Leiste:
  - Das Menü der Aufteilungen blendet aus, was es nur halb verdeckt; vorher stand neben „Anpassen“ die letzte Ziffer der Uhr.
  - Startmeldungen ohne Fachwort: „Der Desktop startete 2-mal nicht richtig und beginnt diesmal leer.“, „Eigene Aufteilungen ließen sich nicht laden; die anderen gehen weiter.“
- Griffe über den Fenstern heller: #626262 statt #454545 auf Schwarz (3,4 : 1).
- Dateiauswahl: „Datei für 127.0.0.1 wählen“ in normaler Schrift statt klein und grau.
- Tests:
  - `test_programme1` liest die Höhe des Knopfs vor jedem Klick aus dem Bild. Der feste Abstand fiel in 3zh und jetzt wieder um, sobald ein Text der Seite umbrach.
  - `test_programme2` räumt weg, was flatpak bei den Versuchen als `one` in `/var/tmp` liegen lässt (je Lauf bis 100 MB). Nach 20 Läufen seit 9.12. war die Platte der Test-VM fast voll.

**Geprüft** (21.12. vormittags, Test-VM `vm-fehler`, 1280 × 800)
- `make test`: 2693 grün, 3 übersprungen (Stand aa1e94b).
- VM-Tests mit Bildern nach den Änderungen, alle grün: `probe_einst_schmal` 20 (alle Bereiche in der Hälfte, deutsch und englisch), `probe_seiten21` 17, `test_u6` 8, `test_dateien_neu` 23, `test_a5` 37, `test_a6` 22, `test_einrichtung` 47, `test_leiste_farben` 13, `test_teilen` 33, `test_fenster` 20, `test_leer` 24, `test_leiste_ansicht` 24, `test_kopfleiste` 27, `test_e3` 24, `test_e5` 29, `test_f3` 12, `test_dateiwahl` 151, `test_suche` 33.
- Angesehen: Einstellungen in der Hälfte (Darstellung, Energie, Updates, Konto, Sprache, Browser, Info), Notizen, Inbox, Dateien mit älterem Tag und im Viertel, Papierkorb, Store-Dialog, Suche im Modus „Neues Fenster“, Editor, Menü der Aufteilungen, beide Startmeldungen, Dateiauswahl, Desktop-Programme mit „Wirklich einschalten?“.
- Gesamtlauf aller VM-Tests (Stand b9467b6, 09:53–10:42): 90 von 92 Schritten grün, 2821 Prüfungen, 11 fehlgeschlagen, alle in den zwei Tests oben unter „Tests“. Danach auf dem Stand 5e00de5 grün: `test_programme1` 43, `test_programme2` 50, `test_leiste_farben` 13 (für die letzte Änderung an der Leiste).

**Nicht geändert, mit Grund**
- Fehlerseite ohne Adresse und das fast leere Kontextmenü: nur mit einer neuen cog-Version.
- Ein Ladezeichen, solange eine Seite lädt, und ein Satz unter dem „+“ auf dem leeren Desktop: Beides malt die Ebene (`ebene.py`), die keine Schrift zeichnet; ein größerer Umbau.
- Symbole im Ein/Aus-Menü (nur „Sperren“ hat eins): Das Menü würde breiter und stünde öfter neben der Leiste statt darin.
- Namen eigener Aufteilungen mit Umlauten: Die Prüfung gilt auch für Schema, Favoriten und Arbeitsräume (`layout._NAME_RE`). Der Editor sagt die Regel jetzt als Satz.

**Offen**
- Das Feld „#000000“ unter den Hintergrundfarben (Fachsprache, aber nützlich für eine eigene Farbe).
- Ein kurzes Schwarz beim Öffnen eines Fensters (aus der Durchsicht): nicht nachgesehen.
- Deine Entscheidung:
  - „Inbox“ auf Deutsch „Mitteilungen“ nennen? Daneben steht der Ordner „Eingang“, und beides klingt nach demselben.
  - Dokument, Tabelle und Präsentation tragen „W“, „X“ und „P“ in fast den Farben von Word, Excel und PowerPoint, sind aber CryptPad. Mein Vorschlag: eigene Zeichen und Farben, damit sie nicht wie Programme von Microsoft aussehen.
  - Weiter aus 3zh: Schrift für chinesische und japanische Zeichen (ein Paket mehr); die Taste heißt überall „Super“.

**Ungetestet**
- Echte Hardware und deine Anzeige-VM: nicht angesehen.
- Der englische Satz zur Namensregel im Editor (aa1e94b): nur `make test`, nicht im Bild.
- Seit 21.12. auf main (Fast-Forward mit 3zj), nichts gepusht.

## 3zj. Die Ansicht wächst und schrumpft, Stromsparen nur auf Wunsch, CryptPad behält das Dokument (21.12. mittags)

Dein Auftrag: „man muss die Fenster auch wieder reduzieren können, dass wir immer maximal nur ein Pluszeichen … auf unseren leeren Karten sichtbar haben … dass sich die Ansicht automatisch reduziert und erweitert“, dazu: Fenster ohne Fokus sollen nur im Energiesparmodus heruntergefahren werden, nicht standardmäßig. Und die beiden Fehler aus der Durchsicht beheben. Deine Antworten: „Alle laufen frei“ und „Aufteilung 4 × 2 dazu“. Gebaut auf `rund`, Test-VM `vm-fehler`.

**Stromsparen: Standardmäßig laufen alle Fenster frei**
- „Automatisch“ (Standard) wirkt nur noch im Akkubetrieb. Am Netzteil, auf Rechnern ohne Akku und in einer VM wird kein Fenster angehalten oder gebremst, wie im Browser. Von 3ze bis jetzt hielt „Automatisch“ auf jedem Laptop und in jeder VM verdeckte Fenster an und bremste die ohne Fokus.
- „An“ wirkt immer, „Aus“ nie. Die Zeile in den Einstellungen sagt, was gilt: „Aus: virtuelle Maschine ohne Akku“, „Aus: am Netzteil – wirkt erst im Akkubetrieb“, „Aktiv: verdeckte Fenster ruhen, andere ohne Fokus laufen langsamer“.
- Befund aus der Durchsicht: Ein eben geöffnetes Fenster ohne Fokus wurde schon gebremst, während es noch lud. Jetzt frühestens nach 30 s (`einfrieren.LADEFRIST`).

**CryptPad behält das Dokument**
- Befund (Anzeige-VM): Nach einem Neustart kamen zwei Präsentationen leer zurück, und CryptPad legte neue an. Das Dokument steht im `#`-Teil der Adresse. Den setzt CryptPad ohne neu zu laden, und cog meldete das nicht; in `zuletzt.json` stand nur `https://cryptpad.fr/presentation/`.
- cog-Patch 0024 (`cog 0.18.5-1+onehumanity25`): cog meldet solche Adressen (`pushState`, `replaceState`, neuer `#`-Teil) über die Pipe der Kopfleiste, höchstens eine je 300 ms. Der Daemon prüft sie wie jede Navigation. Das hilft auch Excalidraw (`#room=…`), Videos, die YouTube in der Seite wechselt, und Favoriten solcher Seiten. Einzelheiten: `docs/webview.md`, „Adressen ohne Ladevorgang“.

**Die Ansicht wächst und schrumpft von selbst: höchstens ein Plus**
- Schrumpfen: Geht ein Fenster zu (×, Super+Q, sein Prozess endet, die App wird entfernt) oder auf einen anderen Bildschirm und bleiben dadurch zwei oder mehr Felder frei, wird die Aufteilung das kleinste Layout, in das alle passen. Die Fenster ziehen in die Felder, die ihre bisherigen am meisten überdecken. Den Fokus bekommt das Fenster, das an der Stelle des geschlossenen steht. Nicht beim Ersetzen, Abmelden und Laden eines Arbeitsraums, nicht in eigenen Layouts und nicht während „Anpassen“.
- Wachsen: Jedes neue Fenster ohne eigenes Feld lässt die Ansicht wachsen, nicht mehr nur „+“, Super+N und Shift+Enter. Das gilt auch für Super+I, Super+E, das Zahnrad, Apps, Programme, `kachel.oeffnen` und ein Fenster, das auf einen anderen Bildschirm geht. Vorher kam so ein Fenster bei vollem Raster auf einen weiteren Desktop. Den gibt es jetzt erst, wenn die Ansicht nicht weiter wachsen kann: Neuntel voll, eigenes Layout oder Bildschirm zu klein.
- Neue Aufteilung „Achtel“ (4 × 2) zwischen Sechsteln und Neunteln, auch im Menü der Leiste und unter Super+Strg+7; Neuntel liegen jetzt auf Super+Strg+8. Achtel brauchen rund 1340 Punkte Breite (Felder ab 320 × 200). Auf deinem Bildschirm (3840 × 2160 mit 200 %, also 1920 × 1080 Punkte) gibt es sie. Auf 1280 × 800 folgen auf Sechstel weiter Neuntel, dort bleiben bei sieben Fenstern zwei Felder frei.
- Ein leerer Bildschirm beginnt mit „Voll“ (ein Plus) statt mit Hälften (zwei).
- Fehler unterwegs: Ersetzte ein Fenster eines, das nicht auf dem sichtbaren Desktop lag (etwa den Store im Hintergrund), kam das Neue an den Platz eines anderen Fensters, und das ersetzte blieb offen, eins mehr als erlaubt. Jetzt kommt es genau an dessen Platz.
- Die Demo (`site/demo`) macht es wie das System.

**Geprüft**
- `make test`: 2729 Tests grün (3 übersprungen). Neu darin: Entfernt der Store eine App mit offenem Fenster, schrumpft die Ansicht wie beim Schließen (mit der Gegenprobe ohne Schrumpfen rot).
- Gesamtlauf in der Test-VM (Profil dev, 1280 × 800) auf dem Stand ce126b3, alle Schritte aus `make vm-test` einzeln: 92 VM-Tests mit 2857 Prüfungen, 85 Tests grün. Rot waren 7 alte Tests mit zusammen 43 Prüfungen, alle mit Annahmen von vor 3zj:
  - M4, M5, G1, „Leiste halten“ und S3 (Stromsparen) bauten ihren zweiten Desktop durch einfaches Öffnen oder erwarteten einen leeren Bildschirm mit Hälften. Jetzt wählen M4, G1 und S3 selbst eine kleinere Aufteilung, „Leiste halten“ nutzt ein eigenes Layout, das nicht wächst, und M5 prüft die neue Folge über zwei Bildschirme: Drüben wächst die Ansicht, der leer gewordene zeigt Voll mit einem Plus.
  - Programme 1 klickte in den Einstellungen an Stellen, die für die linke Hälfte gemessen sind; die Einstellungen öffneten jetzt über die volle Breite. Die Klicks gingen daneben, und die Option blieb an, bis das Aufräumen des Tests sie ausschaltete. Danach nachgesehen: aus, 495 Pakete wie vor dem Einschalten, kein Nutzer `_flatpak`; Programme 2 bis 4 liefen danach grün. Der Test wählt jetzt selbst Hälften.
  - „Geordnetes Beenden“ erwartete nach dem Schließen weiter Viertel. Gesichert und nach dem Neustart wiederhergestellt wurden richtig die geschrumpften Hälften.
  - Nachlauf mit den angepassten Tests: M4 82/82, M5 30/30, G1 56/56, „Leiste halten“ 24/24, S3 34/34, „Beenden“ 42/42, Programme 1 43/43 (Ein- und Ausschalten per Klick, danach genau die Pakete von vorher). Zwei Erwartungen meiner neuen Fassungen waren dabei erst falsch, nicht das System: Nach Super+I und dem Schließen der Einstellungen bleiben die Hälften mit einem Plus, und in M4 ersetzte die Suche B statt C, weil B zuletzt den Fokus bekam.
- Neu `test_schrumpfen` (VM) 61/61: Auf 1280 × 800 wächst die Ansicht mit jedem Fenster von Voll über Hälften, Spalten, Viertel und Sechstel bis Neuntel (bei sieben Fenstern zwei Plus, Achtel wären zu schmal) und schrumpft beim Schließen wieder bis Voll, dabei mit höchstens einem Plus. Nach jedem Schritt liegen die Fenster in Sway in ihren Feldern, keins überlappt. Eine selbst gewählte Aufteilung bleibt bis zum nächsten Schließen. Super+I neben einem Fenster: Hälften, die Einstellungen erscheinen in ihrem Feld; zu: Die Hälften bleiben mit einem Plus. Super+Strg+7 gibt Achtel, Super+Strg+8 Neuntel. Auf einem zweiten, virtuellen Bildschirm mit 1920 × 1080 Punkten (so groß wie deiner) kommen sieben Fenster in Achtel mit einem Plus; jeder Schritt hin und zurück zeigt dort höchstens ein Plus. Bilder: `artifacts/schrumpfen-1-sieben.png` bis `artifacts/schrumpfen-5-breit-sieben.png`.
- Im Gesamtlauf auch grün: Stromsparen `test_e4` 35/35, `test_s0` 24/24, `test_s1` 17/17, `test_s2` 29/29, `test_s4` 23/23, `test_s5` 16/16 (S3 im Nachlauf). CryptPad: `test_adresse` 13/13 (`#`-Teil wie bei CryptPad, `pushState`, Zurück in der Seite; 50 Änderungen in einer halben Sekunde kommen gesammelt an; nach einem Neustart des Daemons öffnet die Kachel genau die ganze Adresse), `test_cog_paket` 19/19, `test_kopfleiste` 27/27, `test_ladefehler` 57/57. Ansicht: `test_leer` 25/25 (alle zu: Voll, ein Plus in der Mitte), `test_e5` 29/29, `test_leiste_ansicht` 24/24, `test_suche` 33/33, `test_teilen` 33/33.
- Demo im Browser: Das Zahnrad öffnet die Einstellungen zwischen zwei Fenstern (Spalten). Schließen lässt ein Plus, das nächste Schließen geht zurück auf Voll. Im Menü der Aufteilungen steht Achtel vor Neuntel.

**Ungetestet**
- Akkubetrieb und Netzteil-Wechsel auf echter Hardware (nur Attrappen und die VM ohne Akku).
- Zwei echte Bildschirme: Wachsen und Schrumpfen beim Verschieben nur mit virtuellen Ausgaben in der VM (`test_m5`) und in Unit-Tests.
- Schrumpfen, wenn ein Fenster von selbst endet oder seine App entfernt wird: nur in Unit-Tests. In der VM geprüft sind Schließen und Verschieben.
- Deine Anzeige-VM (3840 × 2160, 200 %) hat den neuen Stand: cog `+onehumanity25` statt `+onehumanity24`, die Dateien gleich dem Branch, Größe weiter 200 %. Ohne Fenster eingespielt und wieder angehalten, dort selbst angesehen habe ich ihn nicht (Tests laufen nur in der Test-VM).
- Am 21.12. auf main per Fast-Forward („Ja, auf main“): 543e3ed → 5f1d50b, 25 Commits mit 3zi, `make test` auf main 2729 grün. Nichts gepusht.

## 3zk. Plus nur in der Leiste, die Ansicht passt genau, Ziehen und Ablegen (22.12.)

Dein Auftrag: „Drag and Drop zwischen Fenstern muss noch funktionieren. Also entweder im Browser selber Bilder oder so, dass der Content verschoben werden kann und auch aus dem File Explorer natürlich heraus.“ Dazu: „ich will jetzt doch nicht, dass immer ein Plus sichtbar ist, sondern … wir machen das Plus unten in die Leiste mit rein“, und noch einmal aus Nutzersicht schauen, was zu 100 % fehlt. Deine Antwort auf meine Frage zu 5 und 7 Fenstern: „Ein Fenster doppelt“. Gebaut auf `rund`, Test-VM `vm-fehler`.

**Kein Plus in den Feldern, die Ansicht passt genau**
- So viele Felder wie Fenster: Beim Öffnen wächst die Ansicht auf genau die Zahl der Fenster, beim Schließen schrumpft sie schon bei einem freien Feld (bis 21.12. erst bei zwei). Folge auf deinem Bildschirm (1920 × 1080 Punkte): Voll, Hälften, Spalten, Viertel, 5 Felder, Sechstel, 7 Felder, Achtel, Neuntel. Auf 1280 × 800 (Achtel zu schmal): … Sechstel, 7 Felder, 8 Felder, Neuntel.
- „Ein Fenster doppelt“: Geht kein Raster auf, nimmt das Fenster links die obersten Felder seiner Spalte zusammen. Bei 5 Fenstern ist es links doppelt hoch, bei 7 über die ganze Höhe. Mit dem nächsten Fenster wird es wieder normal groß; nur dieses Fenster ändert sich dabei.
- Beim Schließen rückt in derselben Aufteilung höchstens ein Fenster (`layout.umziehen` verteilt jetzt alle Fenster zusammen: größte Überdeckung, dann kürzeste Wege). Vorher konnte das Schließen eines Fensters in Sechsteln drei andere verschieben.
- Ein Plus im Feld gibt es nur noch auf dem leeren Bildschirm und in einer Aufteilung, die man selbst mit freien Feldern wählt (bis zum nächsten Schließen).
- Das „+“ der Leiste steht jetzt direkt neben den Desktops, gefüllt und so groß wie ein Desktop im Kleinen. Gespeicherte Leisten bekommen es einmal an diese Stelle (`leiste.FASSUNG` 5). In deiner Anzeige-VM stand es allein ganz links, die Desktops in der Mitte. Ausgeschaltet bleibt es aus.
- Die Leiste nennt die neuen Aufteilungen „5 Felder, links groß“ usw., nicht „Eigene Ansicht“. Selbst hat sie niemand geteilt.
- Die Demo (`site/demo`) macht es wie das System.

**Geprüft (Ansicht und Plus)**
- Unit-Tests: Auf und zu in zufälliger Folge (300 Schritte auf vier Bildschirmgrößen) nie ein freies Feld. Beim Schließen rückt höchstens ein Fenster. Ungültige Felder lehnt `umziehen` ab. Die neuen Aufteilungen werden auch aus einer Arbeitsraum-Datei erkannt. Die Leiste von Fassung 3 und 4 wird umgestellt.
- Test-VM (1280 × 800 und ein zweiter Bildschirm mit 1920 × 1080 Punkten), 10 Tests, 334 Prüfungen, alle grün: `test_schrumpfen` 67/67, `test_m5` 31/31, `test_e5` 29/29, `test_neue_fenster` 6/6, `test_teilen` 33/33, `test_ansicht` 44/44, `test_leiste_ansicht` 24/24, `test_aufteilung` 30/30, `test_ablegen` 14/14, `test_g1` 56/56. Bei jedem Schritt hin und zurück: kein freies Feld, jedes Fenster in Sway in seinem Feld, keins überlappt. Bilder: `artifacts/schrumpfen-1-sieben.png` (7 Fenster, links über die ganze Höhe), `artifacts/schrumpfen-2-fuenf.png` (5, links doppelt), `artifacts/schrumpfen-5-breit-sieben.png` (7 in Achteln).

**Ziehen und Ablegen (cog-Patch 0025, Paket `+onehumanity26`)**
- Bis 22.12. ging Ziehen und Ablegen in keiner Seite: WPE ist ohne `ENABLE_DRAG_SUPPORT` gebaut, Ziehen auf einem Bild, Verweis, ziehbaren Element oder markierten Text löste nur Maus-Ereignisse aus. Jetzt bildet cog es nach wie ein Browser (Skript in seiner eigenen Welt, für die Seite unsichtbar): In einer Seite gehen Elemente, Bilder, Verweise und markierter Text, Text landet in Feldern an der Stelle unter dem Zeiger, Esc bricht ab.
- Über Kacheln: Zieht man aus einer Seite hinaus, meldet cog es dem Daemon über ein eigenes Socket-Paar (`ziehen.py`, `tiles.py`, Kern `_on_ziehen`). Ziel ist die sichtbare Web- oder App-Kachel unter dem Zeiger (nie die Quelle, nichts unter der Suche, nichts gesperrt) oder Notizen (Text). Die Ebene hebt das Ziel hervor, sobald es nimmt, was gezogen wird; am Zeiger erscheint ein „+“. Nach dem Ablegen hat das Ziel den Fokus. Daten aus Seiten bereinigt der Daemon: Text ohne NUL, Adressen nur http/https, HTML ohne Skripte, Stile und Ereignis-Attribute.
- Aus Dateien in eine Website: Über einer Seite fragt der Daemon sie (sie sieht nur den Typ der Datei) und hebt sie hervor, wenn sie die Datei nimmt. Beim Loslassen kommt genau diese Datei über den Upload-Ordner der Kachel (wie die Dateiauswahl, K4) in die Seite, wie beim Ablegen im Browser.
- Doku: `docs/webview.md` („Ziehen und Ablegen“, Protokoll), `docs/api.md`, `docs/security.md`.

**Geprüft (Ziehen und Ablegen)**
- Unit-Tests: `test_ziehen.py` (27: Zeilen, bösartige Zeilen und Daten, Adressen, HTML, Grenzen wie im Patch), `test_ziehen_kern.py` (33: Ablauf über Kacheln, Notizen, Dateien in Seiten über den Upload-Ordner, eine Seite, die nein sagt, bekommt nichts, alte Antworten, Ende von cog, Fristen, Kanal mit echtem Socket-Paar und Fake-cog). `make test` auf dem Mac: 2798 grün (3 übersprungen).
- Test-VM (`vm-fehler`, 1280 × 800, `+onehumanity26`): `tests/vm/test_ziehen_seiten.py` 32/32. Bilder: `artifacts/ziehen-1-ueber-der-anderen-seite.png`, `artifacts/ziehen-2-notizen.png`, `artifacts/ziehen-3-datei-ueber-website.png`.
- Markieren ändert sich (wie im Browser): Ein Druck in einer Auswahl oder auf einem Verweis zieht sie; ein Klick in die Auswahl hebt sie auf. `test_markieren` daran angepasst, 15/15. Unverändert grün: `test_klick`, `test_ablegen`, `test_dateien_ziehen`, `test_dateiwahl`, `test_zwischenablage`, `test_ziehen` (Alt+Ziehen), `test_kontextmenue`, `test_kopfleiste`.
- Leiste, Tooltip „5 Felder, links groß“: In der Test-VM ist bei 5 Fenstern die Aufteilung eine zusammengelegte Ansicht mit 5 Feldern (daraus macht `shell.js` den Text). Den Text selbst zeigt die Leiste nur als `title` und `aria-label`; gelesen im Code, nicht in der VM geprüft.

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
