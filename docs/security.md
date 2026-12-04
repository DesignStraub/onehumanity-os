# Sicherheit – Angriffsflächen, Schutz, offene Punkte

Stand: MVP (M1–M7). "Getestet" heißt: Es gibt einen automatischen Test in `make test` oder `make vm-test`, der grün läuft.

## 1. Bedrohungsmodell (kurz)

- **Kacheln sind nicht vertrauenswürdig.** Jede Webseite kann bösartig sein. Sie darf das System nicht steuern, keine anderen Kacheln lesen und nicht dauerhaft Daten ablegen.
- **Die Shell ist vertrauenswürdig**, aber eine Webseite. Sie hat nur die Rechte, die ihr die System-API gibt.
- **Der Benutzer `one`** bedient die Oberfläche. Er hat kein sudo, keinen SSH-Zugang und kein Passwort.
- **Der Host** (macOS) ist vertrauenswürdig. Die VM ist ein Testgerät.

## 2. Angriffsflächen und Schutz

| Fläche | Schutz | Test |
|---|---|---|
| Daemon-HTTP (`127.0.0.1:7777`) | Bindet nur an Loopback. Token je Sitzung (256 Bit, `secrets`) im Header `X-OneHumanity-Token`, Vergleich mit `secrets.compare_digest`. `Host` muss exakt stimmen (DNS-Rebinding). Fremder `Origin` oder `Sec-Fetch-Site` → 403. `OPTIONS` immer 403, keine CORS-Header. Nur `application/json`, höchstens 64 KiB, keine doppelten JSON-Schlüssel. | `test_m4.py` (78 Prüfungen) |
| Kachel greift die API an | Eine echte Kachel (`probe.html`) versucht `fetch` mit und ohne Token, `no-cors`-POST, DELETE, Formular-POST. Alles scheitert, der Zustand bleibt gleich. Zusätzlich lehnt `urlcheck` Kachel-URLs auf den API-Port ab (alle Loopback-Schreibweisen: `127.1`, `0x7f.1`, `[::1]`, `*.localhost`, `0.0.0.0`). | `test_m4.py`, `test_urlcheck.py` |
| Kachel-URLs | Nur `http:` und `https:`. `file:`, `javascript:`, `data:`, `about:`, Backslashes, Steuerzeichen, Benutzerdaten (`user@host`), ungültige IDNA und URLs über 2048 Zeichen werden abgelehnt. | `test_urlcheck.py`, `test_m4.py` |
| Unix-Socket (`/run/onehumanity-os/onehumanity-os.sock`) | Rechte `0600`, Verzeichnis `0700`, zusätzlich Peer-UID-Prüfung per `SO_PEERCRED`. Nur für `onectl`, Tastenkürzel und Tests. | `test_m4.py` |
| Shell (Webview) | Strenge CSP ohne Inline-Script und ohne fremde Quellen. Kein `innerHTML`. Das Token steht im URL-Fragment und wird sofort aus der Adresse entfernt. | `test_m4.py` (Header), Code-Durchsicht |
| Arbeitsraum-Dateien | Vor dem Laden gegen das Schema geprüft (Version, Schlüssel, Layouts, Felder, URLs, Größen, doppelte Schlüssel, UTF-8). Namen nur `[A-Za-z0-9_.-]`, kein Pfad. Schreiben atomar, `O_NOFOLLOW`, Datei `0600`, Verzeichnis `0700`. | `test_schema.py`, `test_m6.py` (11 ungültige Dateien) |
| Prozessstart | Kein `shell=True`. Argumente immer als Liste. Die URL ist ein einzelnes Argument für `cog`. Sway-Tastenkürzel rufen nur `onectl` mit festen Argumenten auf. | Code-Durchsicht (`grep shell=True` leer) |
| Kachel-Prozesse | Jede Kachel ist ein eigener `cog`-Prozess mit eigenem Profil (`HOME`, `XDG_*`) unter `/run/onehumanity-os/profiles/<id>` (tmpfs). Das Profil wird beim Schließen gelöscht. Der WebKit-WebProcess läuft in der `bubblewrap`-Sandbox (nie `--no-sandbox`). | `test_m4.py` (Profil auf tmpfs, nach Schließen weg) |
| Fremde Fenster | Fenster, die keiner Kachel und keiner Shell gehören (PID-Zuordnung), schließt der Daemon sofort. | `test_m4.py` |
| Netz der VM | QEMU User-NAT. Nur SSH ist weitergeleitet, nur auf `127.0.0.1:2222` des Hosts. In der VM: nftables mit `policy drop` eingehend. LLMNR und mDNS sind aus. | `test_m1_base.sh` (nach Neustart erneut) |
| SSH | Nur Schlüssel (`AuthenticationMethods publickey`). Kein Passwort, kein Root, `AllowUsers admin`. Der Schlüssel wird lokal erzeugt und liegt in `build/` (gitignored). | `test_m1_base.sh` |
| Sitzung auf tty1 | systemd-Unit mit `PAMName=login`, ohne Display-Manager, ohne getty auf tty1. Läuft als `one`. | `test_m7.py` |
| Pakete und Images | Nur Debian-Pakete. `Install-Recommends` aus. Das Image kommt von cloud.debian.org per HTTPS (auch bei Umleitungen) mit SHA512-Prüfung. Bei falscher Summe wird die Datei gelöscht. | `vm/fetch-image.sh` |

### systemd-Härtung des Daemons
Aktiv: `NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`, `ProtectKernelModules`, `ProtectControlGroups`, `ProtectClock`, `LockPersonality`, `RestrictRealtime`, `RestrictAddressFamilies`, `UMask=0077`.

**Bewusst nicht aktiv** (in der VM geprüft, sie brechen die bwrap-Sandbox von WebKit, und dann stürzt jede Kachel ab):
- `ProtectKernelTunables`, `ProtectKernelLogs`, `ProtectHostname`: maskieren Teile von `/proc`. Fehler: "bwrap: Can't mount proc on /proc".
- `RestrictSUIDSGID`: verbietet Aufrufe, die bwrap braucht. Fehler: "bwrap: Can't open source /etc: Function not implemented".

Die Browser-Sandbox ist wichtiger als diese vier Optionen. Deshalb bleiben sie aus.

## 3. Offene Punkte und bekannte Schwächen

1. **Gleiche UID für Kacheln, Shell, Sway und Daemon.** Alle laufen als `one`. Die Seite in einer Kachel ist durch bwrap abgeschottet. Wird aber der `cog`-Hauptprozess (UI-Prozess) übernommen, kann er
   - den Sway-IPC-Socket und den Daemon-Socket öffnen (gleiche UID, `0600` schützt hier nicht),
   - das Token aus `/proc/<shell-pid>/cmdline` lesen.

   Das `XDG_RUNTIME_DIR` jeder Kachel zeigt zwar auf ihr eigenes Profil, aber das ist keine Grenze. Abhilfe (Erweiterung 2): Kacheln unter eigener UID oder in eigenem Mount-Namensraum ohne `/run/onehumanity-os`.
2. **Kacheln erreichen das lokale Netz und Loopback.** Gesperrt ist nur der API-Port. Andere Dienste auf `127.0.0.1` oder im LAN sind aus einer Webseite erreichbar (klassisches CSRF auf Router usw.). Abhilfe (Erweiterung 2): eigener systemd-Slice plus nftables `socket cgroupv2`.
3. **Token im Prozess-Argument.** Das Shell-Token steht in der Kommandozeile von `cog`. `/proc/*/cmdline` ist in Debian standardmäßig für **alle** lokalen Benutzer lesbar (`hidepid` ist aus). Wer in der VM einen Prozess hat (heute nur `admin` und Systemdienste), kann das Token lesen und die Shell-API benutzen. Aus Webseiten ist es nicht erreichbar. Abhilfe: `/proc` mit `hidepid=invisible` einhängen oder das Token über eine Datei/FD übergeben.
4. **`cog` stürzt bei SIGTERM ab** (Segfault in WPE). Der Daemon beendet Kacheln deshalb mit SIGTERM und danach SIGKILL auf die Prozessgruppe. Folge: nur Absturzmeldungen im Journal, kein Datenverlust (Profile sind ohnehin flüchtig).
5. **Seltene alte Fenstergröße.** Einmal wurde eine Kachel in alter Größe gezeichnet (426 px breit in einem 640-px-Feld). Das ließ sich nicht wiederholen. Die Tests prüfen deshalb per Pixelprobe, dass jede Kachel ihr Feld füllt (mit 5 s Wartezeit).
6. **Gespeicherte Arbeitsräume sind Benutzerdaten auf der Platte** (`/home/one/.local/state/onehumanity-os/workspaces`, `0600`). Sie enthalten nur URLs und Felder, keine Cookies. Das ist bewusst akzeptiert.
7. **Test-Pakete im Gerät.** `grim` (Screenshots) und `wtype` (Tastatur-Tests) werden nur für die automatischen Tests gebraucht. Ein Endgerät-Image sollte sie weglassen.
8. **Updates.** `package_upgrade: false`, damit `make vm-up` reproduzierbar bleibt. Das Image bringt `unattended-upgrades` mit (Sicherheitsupdates täglich). Das bleibt im MVP an. Für ein Endgerät ist das die richtige Wahl, für reproduzierbare Tests nicht. Deshalb ist das Image auf einen Build gepinnt.
9. **Verwaltungszugang.** `admin` hat NOPASSWD-sudo und SSH. Das ist nur für Tests gedacht. Ein Endgerät braucht ein Profil ohne SSH (Erweiterung 2: `PROFILE=user`).
10. **Shell neu starten.** Stürzt die Shell ab, startet der Daemon sie neu, höchstens 3-mal in 60 s. Danach bleibt sie weg, bis die Sitzung neu startet (`Restart=always` der Unit greift nur, wenn Sway oder der Daemon enden).
11. **Keine Eingabe-Sperre zwischen Kacheln.** Eine Kachel mit Fokus bekommt alle Tasten außer den Sway-Kürzeln. Mehr ist im MVP nicht vorgesehen.
