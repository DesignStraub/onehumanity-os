# One Humanity OS MVP – Projektregeln

Desktop-Konzept auf Debian 13: jede App ist eine Webview-Kachel in einem festen Raster. Plan und Meilensteine: `PLAN.md`.

**Status: Die Arbeit ist am 22.12.2026 beendet.** Der Stand bleibt als technisches Konzept (`docs/konzept.md`). Nichts weiterbauen, ohne dass der Nutzer es ausdrücklich wieder aufnimmt.

## Arbeitsweise
- Kleine, prüfbare Schritte. Kleine Commits mit klarer Nachricht.
- Nicht raten: Paketnamen, Versionen und Befehle auf dem echten System prüfen (in der VM: `apt-cache policy <paket>`).
- Bei Unklarheit oder Fehlschlag: anhalten, Problem beschreiben, nachfragen.
- Nach jedem Meilenstein Tests ausführen und kurz melden: was geht, was nicht, wo die Screenshots liegen.
- Nie behaupten, dass etwas funktioniert, ohne es getestet zu haben. Ungetestetes klar kennzeichnen.

## Schlank-Regel
- Basis Debian 13 (Trixie) minimal. Keine Desktop-Umgebung, kein Display-Manager, keine unnötigen Dienste.
- Jedes zusätzliche Paket mit einer Zeile Begründung in `docs/packages.md`.
- Daemon: Python 3, **nur Standardbibliothek**, keine pip-Abhängigkeiten. Sway-IPC und Schema-Prüfung selbst geschrieben.
- Code muss auf **Python 3.9** (Host) und 3.13 (VM) laufen: kein `match`, keine `X | Y`-Typannotationen zur Laufzeit.
- Shell: reines HTML/CSS/JS, kein Framework, kein Build-Schritt, keine externen Quellen.

## Architekturregel (verbindlich)
- Shell und Apps sprechen nur mit der System-API des Daemons. Nur der Daemon spricht mit Sway oder Linux.
- Was root braucht (Ton, Helligkeit, WLAN, Energie, Passwort des Geräts, verschlüsselter Speicher), macht nur der Einstellungs-Dienst (`einstellungen_dienst.py`): feste Befehle, Unix-Socket, nur der Daemon (UID `one`) darf verbinden.
- Ausnahme Desktop-Programme (3i, Flatpak; Option, Standard aus): Was root dafür braucht (Pakete, Flathub, globale Sperren, ab S2 Installieren), macht nur der Programm-Dienst (`programme_dienst.py`): startet nur bei Bedarf (Socket-Aktivierung), endet nach 5 min ohne Anfrage, feste Befehle, Socket nur für den Daemon (UID `one`), Netz wie apt und dazu `dl.flathub.org` (nur er). Im Daemon: `programme.py`. Portale (S3): Session-Bus und Dokument-Portal startet nur er (`portale.py`, `systemd-run`, an die Sitzung gebunden); Dateidialoge erkennt der Kern an ihrer cgroup und zeigt sie im Teilbereich der Kachel (`layout.popup_teilung`). Programme laufen nur als Kachel (S4, `programmkachel.py`): `flatpak run` als `one` in der cgroup der Kachel unter `web` (mit Netz die Regeln der Web-Kacheln), nur nach Prüfung der wirksamen Sperren vor jedem Öffnen; ihre Fenster erkennt der Kern an derselben cgroup. Grenzen je Programm in dieser cgroup, gesetzt vor dem Start (S5, `programmkachel.grenzen`, reine Funktion: `memory.max` 2 GiB, höchstens der halbe Speicher, `memory.swap.max` 0, `pids.max` 512, `cpu.max` alle Kerne bis auf einen; kein `memory.high`, ohne Swap bremst es nur); ohne die Regler `memory` und `pids` gibt es keine Programme.
- System-Kacheln (Vorlage, Dateien, Einstellungen, Notizen, Rechner, App-Store, Inbox) sind Seiten des Daemons mit eigenem Token und eigener Rolle; sie liegen nicht in der Web-cgroup.
- Stromsparen: Jede Web-, App- und Programm-Kachel hat ihre eigene cgroup `web/tile-<id>.<n>` (`cgroups.py`), alles andere liegt in `kern`. Nur der Daemon friert ein (`cgroup.freeze`) und drosselt (`cpu.max`, `einfrieren.py`). Nie betroffen: die Kachel mit Fokus (nie gedrosselt), Kacheln mit Ton, Mikrofon oder Kamera und alles in `kern` (Leiste, Suche, Einstellungen, Dialoge, Hinweise, System-Kacheln). Desktop-Programme wie Web-Kacheln (seit 3i S5); nach dem Drosseln gilt wieder ihre eigene CPU-Grenze, und bevor der Kern ein Programm bittet zu schließen, taut er es auf. Die Entscheidungen sind reine Funktionen mit Unit-Tests.
- Sämtlicher Sway-Code liegt in `compositor_sway.py` hinter einer kleinen Schnittstelle.
- App-Store: Nur der Daemon spricht mit GitHub (`github.py`: nur HTTPS zu festen Hosts, keine Anmeldung). Installierte Apps sind Web-Kacheln (Web-cgroup) unter `oneapp://<kennung>/` über `cog --dir-handler`, eigener Origin je App. Regeln für Pakete: `docs/app-paket.md`.
- Die Layout-Logik ist eine reine Funktion (Layout, Bildschirmgröße, Kacheln → Rechtecke), kennt Sway nicht, hat Unit-Tests.
- System-API dokumentiert in `docs/api.md`.

## Sicherheitsregeln (verbindlich)
- Kein `sudo` auf dem Host ohne Bestätigung. Jede Host-Installation vorher nennen.
- Keine Geheimnisse im Repo. SSH-Schlüssel und alle VM-Dateien liegen in `build/` (gitignored).
- VM-Netz nur NAT; SSH-Weiterleitung nur auf 127.0.0.1. In der VM: nftables mit policy drop eingehend, SSH nur mit Schlüssel, kein Root-Login, kein Passwort-Login.
- Benutzer `one` (Oberfläche) hat kein sudo und keinen SSH-Zugang. `admin` ist nur für Verwaltung und Tests da.
- Daemon-HTTP nur auf 127.0.0.1. Token pro Sitzung (≥128 Bit, `secrets`), Übergabe im URL-Fragment, Rückgabe im eigenen Header, Vergleich mit `secrets.compare_digest`. Host- und Origin-Header prüfen.
- Unix-Socket mit Rechten 0600 für CLI und Tests.
- Kacheln erreichen die Daemon-API nicht (dafür gibt es einen Test).
- Shell mit strenger CSP: kein Inline-Script, keine fremden Quellen.
- Kacheln nur `http:`/`https:`. Alle anderen Schemas lehnt der Daemon ab (dafür gibt es einen Test). Einzige Ausnahme: `oneapp:` als Adresse der eigenen App-Kachel (`urlcheck.check_app_url`).
- Kein `shell=True`. Prozess-Argumente immer als Liste. Eingaben nie in Shell-Befehle einsetzen.
- Jede Kachel ist ein eigener Prozess mit eigenem Profil auf tmpfs (Ausnahmen: der Browser-Cache einer Web-Kachel, je Website ein Ordner auf der Platte, die Daten einer installierten App, je App ein Ordner, und mit Passwort Cookies und Website-Daten einer Web-Kachel, je Website ein Ordner im verschlüsselten Speicher; siehe `docs/security.md`). Browser-Sandbox bleibt an (nie `--no-sandbox`).
- Seiten bekommen keine Berechtigungen (Kamera, Mikrofon, Standort, Benachrichtigungen): cog startet immer mit `--set-permissions=none` (dafür gibt es einen Test).
- Auslagerung nur in komprimierten Arbeitsspeicher (zram, `systemd-zram-generator`), nie auf die Platte: Dort lägen Seiten der Kacheln unverschlüsselt (der Selbsttest prüft es).
- Passwort des Geräts (Account-Manager H2): Hash und Fehlversuche nur beim Einstellungs-Dienst (`/var/lib/onehumanity-os/konto/`, root `0700`/`0600`, `passwort.py`: PBKDF2 aus `hashlib`, kein eigener Krypto-Code). Daemon, Seiten und Kacheln sehen nie Hash oder Salz; der Daemon reicht Passwörter nur durch. Im Profil user Pflicht (Einrichtung, kein Entfernen); antwortet der Dienst nicht, bleibt das Gerät gesperrt.
- Verschlüsselter Speicher für Anmeldungen (Account-Manager H3, `speicher.py`): fscrypt (Debian-Paket, kein eigener Krypto-Code) unter `/var/lib/onehumanity-os/speicher/profil` (root, eigener Mount `noexec,nosuid,nodev`, Metadaten in `/.fscrypt`). Anlegen, Öffnen, Schutz ändern und Beiseitelegen nur im Einstellungs-Dienst, das Passwort nur über stdin an fscrypt; der Dienst arbeitet nie in den Dateien von `one`. Web-Kacheln bekommen Cookies und Website-Daten je Website darin nur, solange er offen ist, und nur die erste Kachel einer Website (`webprofil.py`); sonst tmpfs. Offen vom Entsperren bis zum Abmelden (H6, `konto.py`: erst alle Kacheln zu, dann schließt ihn der Dienst) oder Herunterfahren; die Bildschirmsperre schließt ihn nicht. „Alle Anmeldungen entfernen“ löscht Cookies und Website-Daten aller Websites darin und startet die Web-Kacheln abgemeldet neu.
- Arbeitsraum-JSON vor dem Laden gegen das Schema prüfen; ungültige Dateien mit klarer Meldung ablehnen.
- App-Pakete: nur das angezeigte Release (Tag und SHA-256 aus GitHubs `digest`), nur nach Bestätigung; sicher entpacken (`apppaket.py`, Tests für bösartige Archive sind Pflicht). CSP und Inhaltsfilter aus dem Manifest. Daten von GitHub sind nicht vertrauenswürdig: prüfen, nur als Text zeigen, keine READMEs. Testschalter nur im Profil dev.
- Gesammelte App-Updates (`appupdates.py`): ohne Einzelbestätigung nur Updates ohne neue Rechte (gleiche Domains, kein neues WebAssembly, `apppaket.rechte_geaendert`); der Store prüft das beim Installieren noch einmal. Automatik (Standard aus) nie im Akkubetrieb unter 30 % und nie, solange die App eine offene Kachel hat.
- OS-Updates: nur signierte Pakete (minisign mit Ed25519-Schlüssel, signierter Kommentar `version=… kanal=…`; minisign 2.0 auf dem Mac braucht dafür `-E`, das Gerät hat 0.12). Laden nur im Daemon (`osupdate.py`: GitHub-Releases prüfen, Download-Ordner, Dateien `0644`). Prüfen und Entpacken nur im Einstellungs-Dienst und nur an einer root-eigenen Kopie (`ospaket.py`, Tests für bösartige Archive sind Pflicht). Er schreibt nur nach `eingang/`, nie nach `versionen/`; dorthin holt der Starter die Version beim Gerätestart. Dem Wegwerf-Schlüssel der VM-Tests vertraut er nur im Profil dev. Der geheime Schlüssel liegt nie im Repo und nie in der VM (Ablauf: `docs/security.md`, „Releases signieren“).
- Jeder Host, den das System erreicht, steht mit der Stelle, die ihn durchsetzt, in `docs/security.md` („Hosts, die das System erreicht“).
- Desktop-Programme (3i): Pakete nur beim Einschalten, feste Liste, `--no-install-recommends`; Ausschalten entfernt genau, was das Einschalten brachte (vor jedem Entfernen ein Probelauf, beim Aufräumen zählen nur harte Abhängigkeiten). Flathub nur aus der Datei im Code (`flathub.py`, Schlüssel fest, Prüfsumme im Test). Globale Sperren für jedes Programm (kein Netz, kein Home und Host, kein X11, Geräte nur `dri`), nach dem Setzen nachgelesen. Je Programm jeden angeforderten Bus-Namen auf `none` (nur Portale bleiben), nachgelesen; geht das nicht, kommt das Programm wieder weg. Nur Programme mit Wayland-Fenster, ohne „Extra Data“. Die Unit des Programm-Diensts bekommt keine Kernel-Schutzschalter: Mit `ProtectKernelModules` schrieb `update-initramfs` still eine initramfs ohne Module (der VM-Test zählt sie).
- Neue Debian-Hauptversion (`sprung.py`): Der Daemon liest nur den Kopf der Release-Datei von `deb.debian.org` (HTTPS, höchstens 8 KB, keine Weiterleitung) und prüft ihn als nicht vertrauenswürdig. Das Angebot steht nur als Text in der Inbox; ein Upgrade gibt es nicht.
- Testschalter (`ONEHUMANITY_TESTSCHALTER_*`, nur per Drop-in von root) wirken nur im Profil dev; sonst ignoriert sie der Daemon. Jeder neue Schalter prüft das selbst und steht in `docs/api.md`.
- Nur Debian-Pakete, keine `curl | bash`-Installationen. Images nur von cloud.debian.org mit SHA512-Prüfung.

## Befehle
```
make test         # Unit-Tests auf dem Host (ohne VM)
make release      # OS-Paket bauen und mit minisign signieren (nur auf dem Mac, KANAL=stabil|vorschau)
make vm-up        # Image laden+prüfen, Seed bauen, VM starten, warten bis bereit
make vm-test      # Tests in der VM (per SSH vom Host)
make vm-test-user # frische VM im Profil user (ohne SSH) bauen und von außen prüfen
make vm-ssh       # SSH als admin
make vm-trailer   # Trailer in Full HD aufnehmen und schneiden (VM vorher mit VM_XRES=1920 VM_YRES=1080 starten)
make vm-down      # VM anhalten
make vm-destroy   # VM anhalten, Disk/Seed/known_hosts löschen (Image + Schlüssel bleiben)
```
VM-Dateien: `build/vm/` (Image, Overlay `disk.qcow2`, `seed.iso`, `id_ed25519`, `serial.log`).
Screenshots und Messwerte: `artifacts/`.
