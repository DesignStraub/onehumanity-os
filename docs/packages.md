# Pakete

Regel: Nur Pakete aus den Debian-Repos, nur was das MVP wirklich braucht. Jedes hinzugefügte Paket hat hier eine Zeile Begründung.

## Host (macOS, Homebrew)

| Paket | Version | Grund |
|---|---|---|
| `qemu` | 11.1.4 | VM mit HVF starten (`qemu-system-aarch64`), Overlay-Disk anlegen (`qemu-img`), UEFI-Firmware (`edk2-aarch64-code.fd`) |

Die cloud-init-Seed-ISO entsteht mit dem macOS-eigenen `hdiutil makehybrid`. Es ist kein weiteres Werkzeug nötig.

## Basis-Image

- Quelle: `https://cloud.debian.org/images/cloud/trixie/20261130-2678/debian-13-generic-arm64-20261130-2678.qcow2`
  (cloud.debian.org leitet per HTTPS auf einen Debian-Spiegel um; die SHA512-Summe kommt direkt von cloud.debian.org).
- SHA512: `cb7b8eeebba4ba932fbae212e4753d01ea6df1886d896ce8aee90200744bae7ef9b737de117ac9c3fd89b65a1c282f0fbaf3143769d00c619390c9c3117c052f`
- Fest auf diesen Build gepinnt (`DEBIAN_BUILD` im Makefile), damit `make vm-up` reproduzierbar bleibt.
- **Variante `generic` statt `genericcloud`:** `genericcloud` nutzt den Kernel `linux-image-cloud-arm64`. `generic` nutzt `linux-image-arm64`, der `virtio-gpu.ko` enthält (in der VM geprüft: `/lib/modules/6.12.118+deb13-arm64/kernel/drivers/gpu/drm/virtio/virtio-gpu.ko.xz`). Den brauchen wir für den sichtbaren Start.
- Das Image bringt **321 Pakete** mit (laut Manifest `debian-13-generic-arm64.json`).

## Von uns hinzugefügt (VM)

| Paket | Meilenstein | Grund |
|---|---|---|
| `nftables` | M1 | Firewall mit Standard "eingehend verwerfen" |
| `libnftables1` | M1 | Abhängigkeit von `nftables` |
| `libjansson4` | M1 | Abhängigkeit von `libnftables1` |

**Stand M1: 324 Pakete installiert** (321 aus dem Image + 3).

Ab M2 (alle ohne Empfehlungen: cloud-init schreibt vor der Installation `/etc/apt/apt.conf.d/90-onehumanity-os-schlank` mit `APT::Install-Recommends "false"`):

| Paket | Meilenstein | Grund |
|---|---|---|
| `sway` | M2 | Wayland-Compositor (wlroots), läuft headless für Tests und auf tty1 |
| `grim` | M2 | Screenshots für die automatischen Tests |
| `cog` | M2 | Webview je Kachel und für die Shell (WPE WebKit), siehe `docs/webview.md` |
| `cog` 0.18.5-1+onehumanity25 **(unser Paket, seit 7.12.)** | K5 | Debians Quelle `cog 0.18.5-1` plus unsere Patches (Dateiauswahl, Bildpuffer per memfd, Startgröße, Zeiger, Zwischenablage, Leiste als Ebene, Tastaturfokus, Leiste mit Skalierung, Leiste mit Raum für Tipps und Ausblenden, Zeiger und Tastatur der Leiste ab dem Start, Text mit der Maus markieren, Zusatztasten bei Mausklicks, Fenster mit Skalierung, eigene Seite, wenn der Seitenprozess endet, eigene Seiten bei Ladefehlern, Zurück und Vor über den Anfang der Seite hinaus, einfaches Kontextmenü (Kopieren, Bild und Link herunterladen), Kopfleiste am Fenster, Downloads der Seite nach einem Klick, Leiste am oberen Rand, Leiste links und rechts, Lage des Zeigers beim Eintreten, Sprache der Seiten, Adressen ohne Ladevorgang an den Daemon; `docs/webview.md`), gebaut in einer Wegwerf-VM (`cog/bauen.sh`). Kommt mit dem Programm aufs Gerät (Seed bzw. Deploy, `vm/pakete.sh`), die Prüfsumme steht im Repo (`cog/paket.sha256`). `vm/install.sh` prüft Prüfsumme, Paketname, Version und Architektur und installiert es über apt; alle Abhängigkeiten (WPE 2.48.3 usw.) kommen aus trixie, genau wie bei Debians cog. Pin `/etc/apt/preferences.d/onehumanity-os-cog`: jedes cog aus Debian-Quellen hat Priorität −1, apt ersetzt unseres also nie. Kein zusätzliches Paket: Es ersetzt `cog`. Davor kam `cog 0.18.5-1+b1` aus forky (trixie hat 0.18.4 mit dem Klickfehler: jeder Linksklick kam als `auxclick` an). Die forky-Quelle samt Pin ist weg; ihre Paketliste belegte in der VM 92 MB unter `/var/lib/apt/lists`, `install.sh` räumt sie auf bestehenden Geräten weg. Geprüft: `tests/vm/test_cog_paket.py`, Selbsttest „Webview: unser cog“, `test_klick.py`. |
| `wtype` | M4 | Nur Tests: tippt Tastenkürzel über Wayland, um die Sway-Bindungen zu prüfen |
| `dnsmasq-base` | Werbeblocker | Nur das Programm `dnsmasq` (ohne Dienst-Paket und ohne Konfiguration aus Debian). Sperrt die Domains der uBlock-Origin-Standardlisten per DNS für das ganze System, mit Subdomains, ohne Kosten je Kachel. Die Unit `onehumanity-os-dns.service` kommt von uns. Seit A4 (App-Store) läuft dasselbe Programm ein zweites Mal nur für die GitHub-Hosts (`onehumanity-os-dns-github.service`, trägt deren Adressen per `nftset` in die Netzsperre des Daemons ein); kein weiteres Paket. |
| `fonts-inter-variable` | Design | Schrift Inter (eine variable TTF-Datei, 1,7 MB, keine Abhängigkeiten) für eine klare, ruhige Oberfläche. Die Shell nutzt sie per CSS. Seit 3zf auch für Websites, wo ihre Schrift fehlt: `sans-serif` und die Systemschriften von Mac und Windows (`system-ui`, `-apple-system`, `BlinkMacSystemFont`, `Segoe UI`), Regeln in `systemd/fontconfig-onehumanity.conf`. Websites mit eigenen Schriften behalten sie. |
| `fonts-liberation` | 3zf | Maßgleiche Ersatzschriften für Arial, Helvetica, Times New Roman und Courier New (fontconfig ordnet sie selbst zu). Vorher bekamen solche Websites DejaVu Sans: breiter, Überschriften brachen um, es sah alt aus. Ein Paket ohne Abhängigkeiten, 4,2 MB; ohne Empfehlungen (die schmale Variante `fonts-liberation-sans-narrow` bleibt weg). |
| `fonts-noto-color-emoji` | 3zf | Farbige Emoji auf Websites und in Web-Apps (vorher schwarz-weiß aus DejaVu oder leere Kästchen). Ein Paket ohne Abhängigkeiten, 11 MB auf der Platte. Speicher mit debian.org und einer Seite voller Emoji: PSS-Summe 933–935 MiB statt 933–941 MiB vorher, kein messbarer Unterschied (PLAN.md 3zf). |
| `plymouth` (+ `libplymouth5`) | Startbild | Zeigt beim Start das One-Humanity-Weltherz und einen runden Fortschrittsbalken statt Kernel-Meldungen (eigenes Script-Thema in `startbild/`, ohne `plymouth-themes`). Ohne Empfehlungen installiert, 2 Pakete, ca. 1,3 MB. |
| `alsa-utils` | F5 | `amixer` für Lautstärke und Stumm im Einstellungs-Dienst. Zieht 4 Bibliotheken mit (`libatopology2t64`, `libfftw3-single3`, `libsamplerate0`, `libgomp1`, zusammen ca. 3 MB). Alternative ohne Paket wäre ALSA-ioctl direkt aus Python – fehleranfälliger. In der VM mit einer stummen QEMU-HDA-Karte geprüft. |
| `iwd` | F5 | WLAN (`iwctl`; Passwörter als Netz-Datei statt Argument). Zieht `libell0` mit. Debian aktiviert den Dienst nicht; wir aktivieren ihn mit Drop-in `ConditionPathExistsGlob=/sys/class/ieee80211/*` – er startet nur auf Geräten mit WLAN (in der VM nicht). **Auf echter Hardware ungetestet.** |
| `bluez` (+ `libdw1t64`) | Bluetooth | `bluetoothd` und `bluetoothctl` für Ein/Aus, Suchen, Koppeln und Verbinden (Einstellungen, Bereich Bluetooth) und das Symbol in der Leiste. Debians `bluetooth.service` hat `ConditionPathIsDirectory=/sys/class/bluetooth`: ohne Adapter startet nichts (in der VM geprüft: Dienst inaktiv). Ohne Empfehlungen 2 Pakete, 5.82-1.1 aus trixie. **Auf echter Hardware ungetestet** – die VM hat keinen Adapter (Debians Kernel ohne `hci_vhci`), getestet sind nur Parser und Befehle mit Attrappen. |
| `seatd` | E2 | Vergibt Grafik- und Eingabegeräte an Sway ohne PAM/logind-Sitzung. Nötig, weil die Netzsperre die eigene cgroup des Dienstes braucht (eine PAM-Sitzung verschiebt den Prozess in `session-N.scope`). Ein Paket, keine weiteren Abhängigkeiten (`libseat1` ist schon da). |
| (147 Abhängigkeiten) | M2 | von apt aufgelöst, u. a. `libwpewebkit-2.0-1`, `libwlroots-0.18`, `bubblewrap` (Browser-Sandbox), `xdg-dbus-proxy`, Mesa, Schriften `fonts-dejavu-core` |

**Stand M7 (frisch aus `make vm-up`): 475 Pakete installiert; Stand E2 (Profil dev): 476 (+ `seatd`).** Das sind 324 aus M1 und 151 für Sway, cog, grim und wtype samt Abhängigkeiten. Ohne die Test-Werkzeuge `grim` und `wtype` wären es weniger. Nachzählen: `dpkg-query -W -f '${db:Status-Abbrev}\n' | grep -c '^ii'`.

Seit E2 startet Sway auf tty1 über **seatd** (`LIBSEAT_BACKEND=seatd`, `one` in Gruppe `video`), nicht mehr über eine logind-Sitzung.

**Sperrbildschirm (S5): kein neues Paket.** Die Sperr-Seite ist eine Webview wie die Leiste, das Passwort prüft `hashlib` aus der Standardbibliothek, und den Leerlauf für das automatische Sperren meldet Sway über `ext-idle-notify-v1` an die eigene System-Ebene (`ebene.py`) – kein `swayidle`, kein `swaylock`.

**Account-Manager H2 (Passwort beim Einstellungs-Dienst, Pflicht im Profil user, Konto): kein neues Paket.** Hash und Prüfung mit `hashlib`, `secrets` und `hmac` aus der Standardbibliothek im vorhandenen Einstellungs-Dienst; den Ordner legt systemd an (`StateDirectory`). Kein PAM, kein `swaylock`.

**Account-Manager H3 (verschlüsselter Speicher für Anmeldungen): 1 neues Paket.**

| Paket | Meilenstein | Grund |
|---|---|---|
| `fscrypt` 0.3.5-1+b5 | H3 | Verschlüsselt den Ordner mit den Anmeldungen (Cookies und Website-Daten je Website) mit dem Passwort des Geräts: ext4-eigene Verschlüsselung im Kernel (`CONFIG_FS_ENCRYPTION`), Policy v2, AES-256-XTS/CTS, Argon2id. Nur der Einstellungs-Dienst ruft es auf, mit festen Befehlen und dem Passwort auf stdin. Kein eigener Krypto-Code. 5,8 MiB, braucht nur `libc6` und `libpam0g` (beide schon da); das vorgeschlagene `libpam-fscrypt` nicht (`--no-install-recommends`). Gewählt statt `gocryptfs` (FUSE: ein Prozess im Userspace, jeder Zugriff geht durch ihn) und LUKS mit `cryptsetup` (Container fester Größe, Gerätezuordnung als root): siehe `docs/security.md`. `install.sh` installiert es, setzt einmal das Merkmal `encrypt` auf `/` (`tune2fs` aus `e2fsprogs`, im Image) und richtet es ein (`fscrypt setup`); neue VMs bekommen es über cloud-init. |

**Browser-Cache (Schritt 6): kein neues Paket.** Der Daemon gibt einer Web-Kachel nur ein anderes `XDG_CACHE_HOME` (Ordner je Website auf der Platte); Zählen und Aufräumen mit `os`/`shutil`. `~/.cache` ist dafür statt tmpfs ein Bind-Mount auf der Platte (`noexec,nosuid,nodev`).

**Einrichtung beim ersten Start (Schritt 10): kein neues Paket.** Die Seite ist eine Webview wie die Sperr-Seite. Die Uhrzeit holt das schon installierte `systemd-timesyncd` (im Image), die Zeitzonen kommen aus `tzdata`, das WLAN aus `iwd` (seit F5). `install.sh` schreibt den Merker im Profil dev mit `runuser` aus `util-linux` (essenziell, im Image). In der VM geprüft: `systemd-timesyncd` 257.13-1~deb13u1, `tzdata` 2026f-0+deb13u1, `util-linux` 2.41.5-0+deb13u1.

**Plus in freien Feldern: kein neues Paket.** Rand, Kreis, Plus und den Hand-Zeiger zeichnet die System-Ebene selbst (`ebene.py`, `wl_pointer.set_cursor` mit eigenem Bild); in der VM ist kein Cursor-Thema installiert, und es braucht keins.

**Aufteilung anpassen (Schritt 9): kein neues Paket.** Griffe, Umrisse und den Doppelpfeil-Zeiger zeichnet die eigene System-Ebene (`ebene.py`, Standardbibliothek); den Zeiger setzt sie über `wl_pointer.set_cursor` mit einem eigenen kleinen Bild – kein Cursor-Thema, kein Zusatzprogramm.

**Eigenes cog-Paket (3k, K1–K5): ersetzt Debians cog, kein zusätzliches Paket im System.** `cog 0.18.5-1+onehumanity25` (Debians Quelle 0.18.5-1 plus Patches für die Dateiauswahl, für Bildpuffer per memfd, für die Startgröße, für den Zeiger, für die gemeinsame Zwischenablage, für die Leiste als Ebene, für den Tastaturfokus, für die Skalierung der Leiste, für ihren Raum für Tipps und das Ausblenden, für Zeiger und Tastatur der Leiste ab dem Start, fürs Markieren mit der Maus, für Zusatztasten bei Mausklicks, für die Skalierung jedes Fensters von Anfang an, für eine eigene Seite, wenn der Seitenprozess endet, für eigene Seiten bei Ladefehlern, für Zurück und Vor über den Anfang der Seite hinaus für ein einfaches Kontextmenü (Kopieren, Bild und Link herunterladen), für die Kopfleiste am Fenster, für Downloads der Seite nach einem Klick, für die Leiste am oberen Rand, für die Leiste links und rechts, für die Lage des Zeigers beim Eintreten, für die Sprache der Seiten und für Adressen ohne Ladevorgang, siehe `docs/webview.md`) entsteht in einer Wegwerf-VM (`cog/bauen.sh`, `build/vm-bau`, nicht im Produkt). Dort, und nur dort: `build-essential`, `dpkg-dev`, `devscripts` (`dch`, `dscverify`), `debian-keyring` (Schlüssel der Debian-Hochlader für `dscverify`), `gpgv`, `fakeroot`, `quilt` und die Bauabhängigkeiten von cog, alle aus trixie. Gleiche Abhängigkeiten und dieselben Dateien wie Debians `0.18.5-1+b1` (in der Dev-VM verglichen; nur dessen Changelog des Binär-Neubaus fehlt). Wie es aufs Gerät kommt (K5, 7.12.): siehe die Zeile `cog` in der Tabelle oben. Über OS-Updates kommt noch kein neues cog: Das OS-Paket nimmt keinen nativen Code an (`ospaket.py`), offen als K5b.

**App-Store (A1–A7): kein neues Paket.** Laden von GitHub mit `http.client` und `ssl` aus der Standardbibliothek (`github.py`), Prüfen und Entpacken mit `zipfile`, `zlib`, `hashlib` und `xml.parsers.expat` (`apppaket.py`). Installierte Apps laufen in `cog` über dessen eigenes URL-Schema (`--dir-handler`) – kein App-Server; den Inhaltsfilter (`--content-filter`) übersetzt WPE WebKit selbst. Die Netzsperre des Daemons (A4) nutzt ein zweites Mal `dnsmasq-base` (siehe oben). In der VM geprüft: `cog` 0.18.5-1+b1, `libwpewebkit-2.0-1` 2.48.3-1.

**Stromsparen S0 (Energieprofil, Bildschirm dimmen und aus): kein neues Paket.** Profile schreibt der Einstellungs-Dienst direkt in sysfs (`platform_profile`, sonst cpufreq) – kein `power-profiles-daemon` (eigener Dienst mit D-Bus), kein `cpupower`. Den Leerlauf meldet Sway über `ext-idle-notify-v1` an die eigene System-Ebene, die auch die dunkle Fläche zeichnet; ausgeschaltet wird über Sway-IPC (`output * power off`) – kein `swayidle`, kein `brightnessctl`.

**Stromsparen S1 (Erkennung, Einstellung, Variablen): kein neues Paket.** Akku, Netzteil und Gehäusetyp liest der Daemon ohne root aus sysfs (`/sys/class/power_supply`, `/sys/class/dmi/id/chassis_type`), mit der Standardbibliothek.

**Stromsparen S2–S5 (cgroup je Kachel, Einfrieren, Drosseln, stärkere Maßnahmen): kein neues Paket.** cgroup v2 (`cgroup.freeze`, `cpu.max`, `cgroup.kill`) bringt der Kernel mit; die Ton-Erkennung liest `/proc`; Profil und Helligkeit setzt der vorhandene Einstellungs-Dienst. Alles mit der Standardbibliothek. Ton in Kacheln bräuchte `gstreamer1.0-plugins-good` (mit base und alsa 40 Pakete, rund 31 MB). Das ist Frage 5 in `PLAN.md` 3f und **nicht installiert**.

**Updater U1 (Debian-Updates, Timer, Sitzung schützen): kein neues Paket.** `unattended-upgrades` kommt schon mit dem Debian-Cloud-Image; dazu nur eine apt-Datei, systemd-Drop-ins, ein kleines `policy-rc.d` (sh) und `onehumanity_os/apt_bedingung.py` (Standardbibliothek).

**Updater U2 (Netz von apt und Daemon): kein neues Paket.** nftables und dnsmasq (mit `nftset`) sind seit A4 da; dazu nur eine weitere Kette je apt-Dienst und zwei Sets.

**Updater U3 (Versionen und Starter): kein neues Paket.** Der Starter ist eine Python-Datei (Standardbibliothek); `mv -T` für den atomaren Verweis kommt aus coreutils.

**Updater U4 (OS-Pakete mit Signatur): 1 neues Paket.**

| Paket | Meilenstein | Grund |
|---|---|---|
| `minisign` 0.12-1 | U4 | Der Einstellungs-Dienst prüft damit die Signatur der OS-Pakete (Ed25519) und den signierten Kommentar `version=… kanal=…`. Die Python-Standardbibliothek kann Ed25519 nicht prüfen. 82 KB, braucht nur das schon installierte `libsodium23`. Gewählt statt `signify-openbsd` (222 KB, braucht zusätzlich `libbsd0`): kleiner, und nur minisign signiert einen Kommentar mit, der Version und Kanal an die Signatur bindet. In der Dev-VM am 6.12. von Hand nachinstalliert, neue VMs bekommen es über cloud-init. |

Auf dem Mac braucht nur `make release` minisign. **Installiert am 6.12.** nach deinem OK (Host-Installation, ohne sudo): `brew install minisign` brachte minisign 2.0.0 und als Abhängigkeit `libsodium` 1.0.22. minisign 2.0 erzeugt ohne `-E` Schlüssel mit SLH-DSA und schreibt deren Signaturen nach `<datei>.minisig2`. Die Geräte prüfen mit minisign 0.12 und kennen nur Ed25519. Deshalb wird der Schlüssel mit `minisign -G -E` erzeugt; `make release` prüft den öffentlichen Schlüssel wie das Gerät und legt den Namen der Signatur mit `-x` fest.

**Updater U5–U7a (OS-Update laden, Neustart nötig, Inbox, großer Sprung): kein neues Paket.** Laden über `github.py` bzw. `http.client` und `ssl` (`sprung.py`), Lesen von `dpkg.log` und Paketlisten, Inbox und Hinweis als Seiten des Daemons – alles mit der Standardbibliothek; das Prüfen übernimmt `minisign` (U4).

**Updater U7b (gesammelte App-Updates): kein neues Paket.** Die Runde nutzt die Update-Prüfung und den Installer des App-Stores; Inbox-Karte und Einstellungen sind Seiten des Daemons. Alles mit der Standardbibliothek.

**Sauberes Beenden: kein neues Paket.** systemd (`KillMode=mixed`, `TimeoutStopSec=22`), Sway-IPC und Signale mit der Standardbibliothek.

**Stabile Kacheln (3o, 10.12.): 1 neues Paket.**

| Paket | Meilenstein | Grund |
|---|---|---|
| `systemd-zram-generator` 1.2.1-2 (741 kB; hängt nur an `libc6`, `libgcc-s1`, `systemd`) | 3o | Auslagerung in komprimierten Arbeitsspeicher. Ohne Auslagerung beendete der Kernel bei vollem Speicher Seitenprozesse („Seite beendet“, Anzeige-VM 7.–9.12.). Legt bei jedem Start `/dev/zram0` als Swap an (zstd, höchstens so groß wie der Arbeitsspeicher: `systemd/zram-generator.conf`), nie auf der Platte; dort lägen Seiten der Kacheln unverschlüsselt (`docs/security.md`, Punkt 33 c). Debian bringt es fertig mit; eine eigene Unit mit `zramctl` wäre eigener Code für dasselbe. |

Ton und Video in Kacheln bringt das nicht: Dafür fehlt weiter `gstreamer1.0-plugins-good` (Frage 5 in PLAN.md). Bis dahin startet cog ohne Medien-Elemente (`tiles.medien_argumente`), ohne neues Paket.

**Profile (E2):** `grim` und `wtype` installiert nur das Profil dev. Das Profil user hat außerdem keinen Benutzer `admin`; `openssh-server` bleibt aus dem Image installiert, ist aber maskiert (Dienst und Socket).

**Trailer (3q, 10.12.): kein Paket im Image, keins bleibt in der VM.** `wf-recorder` 0.5.0-2 (trixie) nimmt den Bildschirm der Dev-VM über wlr-screencopy auf. Es bringt 102 Pakete mit (122 MB, vor allem FFmpeg), deshalb nur vorübergehend: `vm/trailer.sh` (`make vm-trailer`) installiert es für die Aufnahme (`--no-install-recommends`) und entfernt danach genau die Pakete, die dabei dazukamen (vorher ein Probelauf, der dieselbe Zahl ergeben muss). Geschnitten wird auf dem Host mit `ffmpeg` (Homebrew, war schon installiert), Titel und Schluss zeichnet `swift` aus Xcode.

## Nur bei eingeschalteter Option: Desktop-Programme (3i)

Nicht im Image und nicht von `install.sh`: Diese drei Pakete installiert der Programm-Dienst erst, wenn man in Einstellungen › Desktop-Programme einschaltet (`apt-get install --no-install-recommends`, die Kandidaten aus trixie zu dem Zeitpunkt, also mit Sicherheitsupdates), und entfernt sie beim Ausschalten wieder samt allem, was sie mitbrachten (`programme_dienst.py`).

| Paket | Meilenstein | Grund |
|---|---|---|
| `flatpak` 1.16.6-1~deb13u4 | 3i S1 | Sandbox für Desktop-Programme (bubblewrap, OSTree) mit Flathub als Quelle; systemweite Installation, nur der Programm-Dienst ruft es auf. |
| `xdg-desktop-portal` 1.20.3+ds-1 | 3i S1 | Portals: der Weg eines Programms zu Dateien (Dateidialog, S3), sonst sieht es keine. |
| `xdg-desktop-portal-gtk` 1.15.3-1 | 3i S1 | Das Backend mit Dateidialog unter Sway; `xdg-desktop-portal-wlr` hat keinen und wird nicht installiert (PLAN 3i). Bringt GTK 3 mit. |

Zusammen 92 Pakete, auf der Platte 134 MiB mehr (8.12. in der VM, `df`): vor allem GTK 3, GnuPG, FUSE 3, OSTree, AppStream, Avahi- und GStreamer-Bibliotheken. Dazu kommt der Systemnutzer `_flatpak`. Nach dem Ausschalten ist die Paketliste in der VM genau wie vorher (`tests/vm/test_programme1.py`); `apt autoremove` zählt dabei nur harte Abhängigkeiten, sonst blieben 22 Pakete stehen, die ein anderes nur empfiehlt (gnupg, fuse3, GStreamer-Plugins …).

Der Dateidialog (S3) braucht kein weiteres Paket. Die deutsche Locale dafür erzeugt der Programm-Dienst einmal mit `localedef` aus `locales` (im Image schon da); fehlt es, bleibt der Dialog englisch.

## Abgeschaltet

| Was | Grund |
|---|---|
| LLMNR und mDNS in `systemd-resolved` | Lauschten auf UDP 5355, werden nicht gebraucht |

## Kandidaten zum Entfernen (später, nicht im MVP)

Das Cloud-Image enthält Dinge, die ein Endgerät nicht braucht. Sie bleiben vorerst drin, weil cloud-init die VM-Einrichtung trägt und das MVP kein eigenes Image baut (siehe Auftrag: "Nicht im MVP: eigenes Image").

- `cloud-init`, `cloud-guest-utils`, `cloud-image-utils`, `cloud-utils`, `cloud-initramfs-growroot`: nur für die VM-Einrichtung
- `qemu-utils`: nicht zur Laufzeit nötig
- `openssh-server`: nur für Tests/Verwaltung, auf einem Endgerät abschaltbar
