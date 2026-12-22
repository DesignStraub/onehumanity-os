# Webview-Entscheidung (M2)

**Entscheidung: `cog` 0.18.4 (WPE WebKit 2.0) aus Debian 13.**

## Geprüft
- `apt-cache policy cog` in Trixie arm64: Version `0.18.4-1+b1` aus dem Hauptarchiv.
- Läuft unter Sway 1.10.1 headless (`WLR_BACKENDS=headless`, `WLR_RENDERER=pixman`), Plattform `-P wl`, ohne GPU. Screenshot: `artifacts/m2-erste-kachel.png`.
- Fenster reagiert auf `resize set` + `move absolute position` (Reihenfolge wichtig: erst Größe, dann Position, sonst skaliert Sway um den Mittelpunkt).
- Sway meldet die PID des cog-UI-Prozesses am Fenster. Darüber ordnet der Daemon Fenster ↔ Kachel zu.
- **Sandbox:** Der WebProcess läuft ohne weitere Optionen in `bwrap` (Paket `bubblewrap`, kommt als Abhängigkeit mit). Ein Abschalten ist nicht vorgesehen.
- **Profil:** cog/WebKit schreibt nach `$HOME/.local/share/wpe`, `$HOME/.cache/wpe`, `$HOME/.local/share/pki`. Der Daemon setzt daher pro Kachel `HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_CONFIG_HOME` auf ein eigenes Verzeichnis unter `$XDG_RUNTIME_DIR` (tmpfs). Ausnahme seit Schritt 6: `XDG_CACHE_HOME` einer Web-Kachel zeigt auf den Ordner ihrer Website unter `~/.cache/onehumanity-os/web` (Platte, siehe `webcache.py`). WebKit legt dort `wpe/WebKitCache`, `wpe/HSTS` und `wpe/CacheStorage` an, Mesa `mesa_shader_cache_db` (in der VM nachgesehen).
- **Auffällig:** cog stürzt beim Beenden per SIGTERM mit Segfault ab (reproduzierbar, 4 von 4). Für den Betrieb unkritisch – der Prozess ist danach weg –, aber unschön; offen in `docs/security.md`.

## Skalierung (Sway `output … scale`, 6.12.2026)
In der Dev-VM geprüft (cog 0.18.5, WPE WebKit 2.48.3, Sway 1.10.1 mit pixman; Testseite meldet `devicePixelRatio`):
- cog übernimmt die ganze Stufe aus `wl_output.scale`: bei 2 und bei 1,5 zeichnet es mit `devicePixelRatio` 2, bei 1,5 verkleinert Sway das Bild. Steht die Skalierung fest, bevor cog startet, sind Leiste und Kacheln scharf und richtig groß (Virtual-1 in 4K; headless: `tests/vm/test_skalierung.py`).
- Wechsel im laufenden Betrieb innerhalb derselben ganzen Stufe (1,25 ↔ 1,5 ↔ 2): laufende cogs folgen.
- Wechsel zwischen 1 und mehr als 1 im laufenden Betrieb: laufende cogs zeichnen doppelt so groß, oder Sway trennt sie mit dem Protokollfehler „Buffer size (951x1042) is not divisible by scale (2)“; das Fenster ist dann weg. Bis zum 8.12. wechselte der Daemon deshalb erst beim nächsten Start. Seitdem startet er bei so einem Wechsel alle Webviews neu (`core.skalen_neu`, `_alles_neu_starten`): Er beendet jede (Kacheln höflich über Sway, Leisten, Suche und Sperr-Seite sofort), setzt unter demselben Lock die neue Skalierung, und `_on_process_exit` startet jede wieder, sobald ihr alter Prozess samt Kindern beendet ist. Kacheln bleiben an ihrem Platz und laden ihre aktuelle Adresse wie nach F5; die Einstellungen kommen bei „Darstellung“ wieder. Allen Ausgaben gibt er weiter dieselbe ganze Stufe (`anzeige.py`). Ohne Neustart der Webviews ginge es nur mit einem cog-Patch (PLAN 3k, K2).
- Die Ebene rechnet Sway hoch; sie ist dadurch etwas weicher als Leiste und Kacheln.

## Messung: RAM je Kachel (PSS inkl. aller Kindprozesse)
VM: 4 vCPU, 4 GiB, Sway headless 1280×800, eine einzelne Kachel, 12 s nach Start gemessen, je zwei Läufe.
Rohdaten: `artifacts/m2-webview-ram.txt` (Skript `tests/vm/measure_webview.sh`).

| Seite | cog (WPE) | Chromium 156 `--app` | Prozesse cog / Chromium |
|---|---|---|---|
| lokale Testseite | 276 MiB | 395 MiB | 5 / 9 |
| de.wikipedia.org/wiki/Linux | 438 MiB | 488 MiB | 5 / 9 |

Zusätzliche Pakete: cog + sway + grim = 150 Pakete; Chromium allein bringt weitere 57 Pakete und ~600 MB Plattenplatz.

Hinweis: PSS einer **einzelnen** Kachel enthält die geteilten Bibliotheken fast vollständig. Weitere Kacheln teilen sie sich; den Zuwachs je Kachel misst M7 (0/1/4 Kacheln).

Chromium wurde nach der Messung wieder entfernt.

## Messwerte F7 und G (`test_m7.sh`, 5.12.2026)

F7: frische VM. G: dieselbe VM (Profil dev) nach einem Neustart, zwei Läufe – angegeben ist der letzte, in Klammern der Bereich.

| | MVP (M7) | nach E1–E6, F1–F6 | nach G |
|---|---|---|---|
| Oberfläche ohne Kachel (PSS `one`) | 284 MiB | 428 MiB | 440 MiB (430–440) |
| mit 1 Kachel | 429 MiB | 567 MiB | 578 MiB (578–579) |
| mit 4 Kacheln | – | 958 MiB (System belegt 1226 MiB) | 969 MiB (969–973; System belegt 1219–1251 MiB) |
| Start bis zur Shell (ab Kernelstart) | – | 5,0 s (`systemd-analyze`: 4,7 s) | 4,95 s (4,5–5,0; `systemd-analyze`: 4,2–4,7 s) |
| Pakete | 476 (E2) | 487 (+ `alsa-utils` mit 4 Bibliotheken, `iwd`, `libell0`) | 487 (G braucht kein neues Paket) |

Die +144 MiB ohne Kachel sind die zwei Prozesse, die seit F4 bzw. „System-Ebene“ immer laufen: die Such-Webview (liegt versteckt bereit, damit Super sofort öffnet) und die System-Ebene (runde Ecken, Fokusrahmen, Ziehen). Je weitere Kachel kommen etwa 130 MiB dazu (eigener WebKit-Prozess je Kachel – gewollt, Abschottung). Leerlauf: zusammen etwa 3,5 % eines Kerns mit vier Kacheln (davon die Vorlagen-Kachel mit Sekundenuhr den größten Teil). Mögliche Einsparung: die Such-Webview erst beim ersten Öffnen starten (kostet beim ersten Mal ca. 1 s) – nicht umgesetzt, weil die Suche sofort da sein soll.

G (Leiste mit Uhr und eigener Animations-Hilfe, Desktops, App-Katalog, weitere Einstellungen) kostet etwa 10 MiB mehr, je Kachel bleibt es bei etwa 130–140 MiB. Die Startzeit schwankt zwischen zwei Läufen um etwa 0,5 s (4,53 s und 4,95 s); eine Änderung durch G ist darin nicht erkennbar.

## Drosseln ohne Fokus (Stromsparen S4, `test_s4.py`, 6.12.2026)

VM: 4 vCPU, Sway headless mit pixman, also alles in Software.

Testseite `last.html`:
- Dauer-Animation mit `requestAnimationFrame`;
- in jedem Bild 10 ms Rechenarbeit und eine gedrehte Fläche auf einem Canvas 600×700.

Gemessen wurde `cpu.stat` der Kachel-cgroup (alle Prozesse der Kachel), je 10 s. Die Kachel war dabei sichtbar.

| | CPU (% eines Kerns) | Bilder/s | gedrosselte Perioden in 10 s |
|---|---|---|---|
| ohne Stromsparen, ohne Fokus | 144 % | 57,8 | 0 |
| Stromsparen an, ohne Fokus (`cpu.max 25000 100000`) | 24,0 % | 3,8 | 100 (jede) |
| Stromsparen an, mit Fokus | 145 % | 57,8 | 0 |

**Ergebnis:**
- Die Grenze hält: 24 % statt 144 %.
- Die Animation läuft gedrosselt weiter, aber nur mit knapp 4 Bildern je Sekunde.
- Eine leichte Seite läuft gedrosselt ganz normal. Geprüft mit einem Zähler alle 250 ms und einer Meldung jede Sekunde: In 5 s kamen 20 von 20 Zählerschritten und 5 von 5 Meldungen.
- Umschalten beim Fokuswechsel: Die Grenze der neuen Kachel fällt im selben Schritt. Die vorige Kachel wird nach einem Takt gedrosselt (1,0 s).
- Stromsparen an: gedrosselt nach 1,1 s. Stromsparen aus: Grenze weg nach 1,0 s.
- **Der Wert 25 % bleibt.**

Grenze: Ein Video ohne Ton in einer sichtbaren Kachel ohne Fokus würde gedrosselt ruckeln (ohne ALSA-Strom keine Ausnahme). Heute gibt es in Kacheln ohnehin keine Video-Wiedergabe (PLAN 3f, Frage 5).

Messwerte: `artifacts/s4-cpu.json`. Screenshot: `artifacts/s4-1-gedrosselt.png`.

## Popups, neue Fenster und Dateiauswahl (F3)

Geprüft in der VM mit cog 0.18.5 / WPE WebKit 2.48.3 (`tests/vm/test_f3.py`, echte Mausklicks):

| Auslöser | Verhalten von cog | Folge im System |
|---|---|---|
| `window.open(url, name, "width=…")` | **kein neues Fenster.** cog lädt `url` im selben Fenster; die aufrufende Seite ist weg (Rückgabewert und `window.opener` sind damit bedeutungslos). | Die Kachel zeigt die Popup-Seite. Der Daemon sieht die Navigation (`current_url`) und prüft sie wie jede andere. |
| Link mit `target="_blank"` | lädt im selben Fenster | wie oben |
| `<input type="file">` | **kein Dialog.** Das Feld bekommt `click` und sofort `cancel`. | Bis 11.12.: Hochladen ging nicht. Seitdem öffnet ein Klick die Dateien-Seite zum Wählen (K4, siehe „Dateiauswahl im eigenen cog“). |
| Alt+← / Alt+→ | in cog eingebaut: zurück / vor | Weg zurück zur Ausgangsseite nach einem „Popup“ |
| Download (`Content-Disposition: attachment`, unbekannter Typ) | **kein Download.** cog bricht ab („Frame load interrupted“), es wird nichts gespeichert (geprüft: keine neue Datei im System). Debians cog ersetzt die Seite dabei durch seine Fehlerseite; unser cog ab `+onehumanity15` lässt sie stehen (siehe „Ladefehler“). | Herunterladen über das Kontextmenü von cog (ab `+onehumanity17`, siehe „Kontextmenü“) in den Eingang von `~/Dateien`. Downloads, die eine Seite selbst anstößt, nimmt cog ab `+onehumanity19` nach einem Klick in die Seite an (siehe „Downloads der Seite nach einem Klick“), sonst lehnt es sie ab. |

**Anpassung der Popup-Regel:** Weil cog nie ein zweites Fenster öffnet, gibt es nichts zu teilen; ein Popup überlagert nie etwas und belegt nie ein Feld. Die Teilung 60/40 und der Reiter-Fallback aus dem Auftrag sind deshalb **nicht gebaut** (sie wären nicht testbar). Damit das so bleibt, auch wenn eine spätere cog-Version doch Fenster öffnet: Ein zweites Fenster aus dem Prozess einer Kachel wird vom Daemon sofort geschlossen und protokolliert (Zuordnung über die PID; `test_core.Popup`). Erst wenn das je auftritt, lohnt die Teilung – die Zuordnung über die PID ist dann schon da.

**Grenzen, die Nutzer merken:**
- Anmelde-Popups, die über `window.opener.postMessage` an die Ausgangsseite zurückmelden (manche „Mit X anmelden“-Knöpfe), funktionieren nicht. Anmeldungen per Weiterleitung (die meisten) funktionieren.
- Herunterladen: „Bild herunterladen“ bzw. „Link herunterladen“ im Menü von cog (ab `+onehumanity17`, siehe „Kontextmenü“), seit `+onehumanity19` auch ein Klick auf einen Download-Link oder Export-Knopf (siehe „Downloads der Seite nach einem Klick“). Davor tat der Klick sichtbar nichts.
- Datei-Uploads gingen bis zum 11.12. nicht; seitdem über die Dateien-Seite zum Wählen (K4, siehe „Dateiauswahl im eigenen cog“).
- Adressänderungen ohne Ladevorgang (`history.pushState`, nur der `#`-Teil) meldete cog bis `+onehumanity24` nicht: Es schreibt nur „Loading…“/„Loaded successfully.“ beim Laden auf stderr. Geprüft am 5.12. in der VM: CryptPad (`/doc/` → Dokument angelegt) und Excalidraw – der Daemon kannte 30 s lang nur die Start-Adresse. Seit `+onehumanity25` meldet cog sie über die Pipe der Kopfleiste (siehe „Adressen ohne Ladevorgang“ unten).
- Zerrissene Meldungen (gefunden am 5.12.): cog schreibt seine GLib-Meldungen über glibc in Stücken zu höchstens 128 Byte (in der VM gemessen: `fprintf` auf das ungepufferte stderr, glibc 2.41). Die übrigen WebKit-Prozesse der Kachel schreiben in dieselbe Pipe. Kommt einer zwischen zwei Stücke, zerreißt die Zeile, und der Daemon wertet sie nicht aus. Eine „Loading…“-Zeile ist ab etwa 80 Zeichen Adresse länger als 128 Byte. **Folge:** Selten verpasst der Daemon eine Navigation, und die Leiste zeigt weiter die alte Domain (siehe `docs/security.md`, Punkt 28). Die Erkennung „Inhaltsfilter nicht übersetzt“ ist nicht betroffen: Ihre Marke steht immer im ersten Stück. Möglicher Fix (offen): stderr von cog zeilengepuffert starten (`stdbuf -eL`, also `LD_PRELOAD` von `libstdbuf.so` aus coreutils); dann schreibt cog jede Zeile in einem Stück.
- Anti-Phishing: Da das „Popup“ die Kachel selbst ist, zeigt die Leiste im Suchknopf die Domain der aktiven Kachel (aus der von cog gemeldeten, vom Daemon geprüften URL, nicht aus dem Seiteninhalt; IDN als Punycode `xn--…`; `http` in Warnfarbe mit Vorsatz „http ·“). Eine eigene Anzeige im Popup-Rahmen entfällt.

## Dateiauswahl im eigenen cog (PLAN 3k, K1–K3, 6.12.2026)

Entscheidung C (6.12.): cog bleibt, ein eigener Patch reicht die Dateiauswahl an den Daemon weiter. Ohne die neuen Optionen verhält sich cog wie vorher (das Feld bekommt `click` und sofort `cancel`, siehe oben); neu ist nur, dass geerbte Deskriptoren nie an die WebKit-Prozesse gehen.

**Paket:** `cog 0.18.5-1+onehumanity26`, gebaut aus Debians Quellpaket `cog 0.18.5-1` (forky) plus `cog/patches/0001-dateiauswahl.patch`, `0002-bildpuffer-memfd.patch`, `0003-startgroesse.patch`, `0004-zeiger.patch`, `0005-zwischenablage.patch`, `0006-leiste-ebene.patch`, `0007-tastaturfokus.patch`, `0008-leiste-skalierung.patch`, `0009-leiste-tipps-ausblenden.patch`, `0010-leiste-sitz.patch`, `0011-markieren.patch`, `0012-zeiger-zusatztasten.patch`, `0013-fenster-skalierung.patch`, `0014-absturz-seite.patch`, `0015-ladefehler-seite.patch`, `0016-verlauf.patch`, `0017-kontextmenue.patch`, `0018-kopfleiste.patch`, `0019-downloads-nach-klick.patch`, `0020-leiste-rand.patch`, `0021-leiste-seite.patch`, `0022-zeiger-eintritt.patch`, `0023-sprache-der-seiten.patch`, `0024-adresse-ohne-laden.patch` und `0025-ziehen.patch` (siehe unten, „Bildpuffer per memfd“, „Startgröße“, „Zeiger“, „Gemeinsame Zwischenablage“, „Leiste als Ebene“, „Tastaturfokus“, „Leiste mit Skalierung“, „Leiste: Raum für Tipps und Ausblenden“, „Leiste: Zeiger und Tastatur ab dem Start“, „Text mit der Maus markieren“, „Zusatztasten bei Mausklicks“, „Fenster mit Skalierung“, „Absturz des Seitenprozesses“, „Ladefehler“, „Zurück und Vor“, „Kontextmenü“, „Kopfleiste“, „Downloads der Seite nach einem Klick“, „Leiste am oberen Rand“, „Leiste links und rechts“, dort auch Patch 0022, „Sprache der Seiten“, „Adressen ohne Ladevorgang“ und „Ziehen und Ablegen“). Bau in einer Wegwerf-VM (`cog/bauen.sh`, `build/vm-bau`, nicht im Produkt): Quelle aus forky (nur `deb-src`), von apt gegen den signierten Index und mit `dscverify` gegen den Debian-Schlüsselring geprüft; Bauabhängigkeiten nur aus trixie (u. a. `libwpewebkit-2.0-dev` 2.48.3-1).

**Aufs Gerät (K5, 7.12.):** Das Paket kommt mit dem Programm (Seed bzw. Deploy, `vm/pakete.sh`); seine Prüfsumme steht im Repo (`cog/paket.sha256`, nach einem Neubau `cog/bauen.sh summe`). `vm/install.sh` prüft Prüfsumme, Paketname, Version und Architektur und installiert es über apt (Abhängigkeiten aus trixie). Ein Pin sperrt jedes cog aus Debian-Quellen. OS-Updates bringen kein neues cog (K5b offen): Daemon und Shell müssen deshalb mit jedem cog laufen, das auf einem Gerät sein kann, und neue Optionen nur nutzen, wenn das cog sie kennt (für K4: die Stufe `+onehumanityN` prüfen).

**Optionen (vom Daemon gesetzt, K4):**
- `--file-chooser-fd=FD`: ein geerbter Socket (Socket-Paar des Daemons). Kein WebKit-Prozess darf ihn erben. WPE startet den Netzwerk-Prozess aber schon, bevor cog seine Optionen liest (in der VM gesehen: Er erbte den Kanal). Deshalb setzt cog gleich beim Start close-on-exec für alle geerbten Deskriptoren ab 3 (`g_fdwalk_set_cloexec`).
- `--file-chooser-dir=PATH`: der Upload-Ordner der Kachel. cog gibt ihn vor dem ersten Web-Prozess mit `webkit_web_context_add_path_to_sandbox` nur lesend für die Sandbox frei.
- Nur beide zusammen; sonst, oder wenn FD kein offener Socket bzw. PATH kein Ordner ist, bricht cog mit Meldung ab.

**Im Daemon (K4, 11.12.):** `tiles.WebviewProcess` setzt beide Optionen für Web- und App-Kacheln, wenn das cog sie kennt (`DATEIWAHL_AB`): ein Socket-Paar je Prozess und als Upload-Ordner `~/Dateien/.hochladen/<zufall>` (`dateiwahl.Hochladen`, kanonischer Pfad). Abweichung vom Plantext (Kopie im Profil auf tmpfs): Der Daemon legt harte Links auf die gewählten Dateien hinein, je Datei in einem eigenen Unterordner mit zufälligem Namen (gleiche Namen aus verschiedenen Ordnern stören sich nicht). Das kostet weder RAM noch Zeit, auch bei großen Dateien. Auswahl und Ablauf: `docs/api.md`, „Dateiauswahl in Kacheln“.

**Kanal (je eine Zeile, UTF-8, Ende `\n`):**

| Richtung | Zeile |
|---|---|
| cog → Daemon | `choose <kennung> <mehrfach: 0/1> <MIME-Typen, mit Komma getrennt, oder ->` |
| Daemon → cog | `select <kennung> <pfad>[<TAB><pfad>…]` oder `cancel <kennung>` |

- Die MIME-Typen kommen aus dem `accept`-Attribut der Seite. cog gibt nur Typen aus Token-Zeichen weiter (höchstens 32, je höchstens 127 Zeichen); Dateiendungen wie `.txt` reicht WebKit nicht durch.
- cog nimmt nur kanonische Pfade regulärer Dateien unter PATH an: kein Symlink im Pfad, kein `.`/`..`, keine Steuerzeichen, bei Einzelauswahl genau ein Pfad. Alles andere bricht die Anfrage ab (die Seite bekommt keine Datei). Unbekannte Kennungen und unsinnige Zeilen ignoriert cog mit Warnung, Zeilen über 64 KiB schließen den Kanal.
- Höchstens 16 offene Anfragen. Ist der Kanal zu, bricht cog alle offenen und jede neue Anfrage ab und läuft weiter.
- **Warum ein eigener Kanal statt einer Zeile auf stderr** (Abweichung vom Plantext K2): Auf cogs stderr schreiben auch die WebKit-Prozesse der Kachel, darunter der Web-Prozess mit der fremden Seite. Er könnte dort Anfragen vortäuschen, und lange Zeilen zerreißen (siehe oben, „Zerrissene Meldungen“). Den Socket hat nur cog.

**Geprüft am 6.12. in der Dev-VM** (`tests/vm/probe_dateiauswahl.py`, eigene Sway-Instanz, cog wie eine Kachel, 40 von 40):
- Die Upload-Seite (Formular und FileReader) bekommt die Kopie aus dem Upload-Ordner, liest sie und schickt sie als Formular. Der Server erhält Name und Inhalt. Mehrfachauswahl mit `accept`: Die Anfrage nennt `1` und `image/png,text/plain`, beide Dateien kommen an.
- Abgelehnt, die Seite bekommt einen Abbruch und keine Datei: Pfad außerhalb (`/etc/hostname`), Symlink im Upload-Ordner nach außen, zwei Pfade bei Einzelauswahl. Ebenso `cancel`. Unsinnige Zeilen und unbekannte Kennungen stören nicht; die nächste Anfrage hat eine neue Kennung.
- Kanal zu: Die offene Anfrage endet mit Abbruch, jede neue bricht cog sofort ab, cog läuft weiter.
- Falsche Optionen (nur eine der beiden, FD 2, FD kein Socket, Ordner fehlt): cog bricht mit Meldung ab.
- Kanal: nur cog hat ihn offen, kein WPE-Prozess (`WPEWebProcess`, `WPENetworkProcess`).
- Sandbox des Web-Prozesses: Der Upload-Ordner ist nur lesend eingehängt, die Kopie ist sichtbar. Vom Profil der Kachel sind sonst nur WebKits eigene Freigaben eingehängt, die es auch ohne den Patch gibt: der Cache-Ordner (`XDG_CACHE_HOME`, les- und schreibbar, darin `gstreamer-1.0`, Mesa-Shader-Cache und `wpe`) und `data/wpe/mediakeys/v1`. Nicht sichtbar: `config`, `run`, `tmp` des Profils, `/home/one`, die Sway-Konfiguration. Der Netzwerk-Prozess läuft ohne eigene Sandbox und liest die Kopie für das Formular selbst.
- Ohne die neuen Optionen, mit dem eigenen Paket: Klicks (`test_klick`) 7 von 7, M4 78 von 78.

**Geprüft am 11.12. mit dem Daemon (K4, Test-VM, `+onehumanity19`):** `tests/vm/test_dateiwahl.py`, echte Klicks mit dem virtuellen Zeiger:
- Klick in das Dateifeld einer Web-Kachel: Die Dateien-Seite zum Wählen erscheint genau auf dem Feld der Kachel (die Kachel ist so lange versteckt), ihr cog startet gleich in dieser Größe, und sie hat den Fokus. Doppelklick auf eine Datei: Die Seite liest genau sie (Name, Größe, Inhalt mit Umlauten und €) und schickt sie als Formular, der Server bekommt sie. Im Upload-Ordner liegt ein harter Link mit demselben Inode in einem eigenen Unterordner; sonst ist in `~/Dateien` nichts neu oder geändert. Danach ist die Auswahl zu, die Kachel wieder ganz da und hat den Fokus.
- Esc: Die Seite bekommt `cancel` und keine Datei, der Upload-Ordner bleibt leer.
- Mehrfachauswahl mit `accept="image/png,text/plain,.txt"`: WebKit meldet `image/png,text/plain`. In „Bilder“ zeigt die Auswahl nur die beiden PNG, nicht die PDF; Strg+A und Enter: beide kommen an.
- Schließen der Kachel nimmt ihren Upload-Ordner mit; das Original bleibt.
- Kleinere Felder (halbes, Viertel, Sechstel, Neuntel bei 1280 × 800): ebenso genau auf dem Feld. Die Seite passt sich an (schmal ohne Seitenleiste, der Hinweis „für wen“ bleibt). In Full HD (Größe auto, 125 % und 150 %; ganzes, halbes, Sechstel- und Neuntel-Feld) ebenso, geprüft mit einer Probe, nicht mit einem festen Test.
Bilder: `artifacts/dateiwahl-1-auswahl.png` (Auswahl auf dem Feld der Kachel), `dateiwahl-2-angekommen.png`, `dateiwahl-3-mehrfach.png` (nur passende Dateien), `dateiwahl-4-mehrfach-angekommen.png`, `dateiwahl-8-halb.png`, `dateiwahl-9-neuntel.png`.

## Bildpuffer per memfd (Patch 0002, 6.12.2026)

**Befund:** Neue Kacheln beendeten sich nach etwa zwei Sekunden selbst („Kachel beendet (Code -7)“, SIGBUS), in der Anzeige-VM bei 3840 × 2160 und 125 %. cog legt seine Bildpuffer mit `os_create_anonymous_file()` an (`platform/wayland/os-compatibility.c`, aus Weston). Die Funktion nimmt `memfd_create`, `posix_fallocate` und `mkostemp` nur, wenn `HAVE_MEMFD_CREATE`, `HAVE_POSIX_FALLOCATE` und `HAVE_MKOSTEMP` gesetzt sind. cogs meson setzt sie nie. Die Puffer werden deshalb Dateien `cog-shared-XXXXXX` in `XDG_RUNTIME_DIR` (bei uns das Profil der Kachel unter `/run/onehumanity-os`), gleich nach dem Anlegen gelöscht und ohne `posix_fallocate` nur dünn belegt. `du` sieht sie nicht, `df` schon; Sway hält sie offen, weil es die Puffer einblendet. Ist `/run` voll (Debian: 10 % des RAM), trifft der nächste Schreibzugriff auf eine fehlende Seite, und cog stirbt mit SIGBUS. Bei 125 % zeichnet cog doppelt so groß (6144 × 3456 Pixel bei 4K, drei Puffer, rund 250 MB je Kachel im Vollbild).

**Patch:** `platform/wayland/meson.build` prüft die drei Funktionen mit `has_function` und setzt die Makros. cog nimmt dann `memfd_create`: Die Puffer liegen anonym im RAM statt in `/run`, und `posix_fallocate` belegt sie beim Anlegen ganz statt erst beim ersten Schreiben. Sonst ändert sich nichts.

**Geprüft am 6.12.** in einer eigenen Test-VM (3840 × 2160, 125 %, 4 GB, `/run` 391 MB = 10 %): Mit Debians `0.18.5-1+b1` war `/run` nach drei Kacheln zu 83 % voll; beim Öffnen der 4. starben zwei Kacheln mit SIGBUS. Mit `0.18.5-1+onehumanity2` blieben bei fünf Kacheln 9 bis 14 MB in `/run` belegt, ohne SIGBUS. Danach ging der VM der Arbeitsspeicher aus, und der Kernel beendete Sway; das behebt die OOM-Priorität der Web-Kacheln (Branch `fehler-anzeige`, `docs/security.md`). Seit K5 (7.12.) ist das Paket im System. `vm/install.sh` setzt `/run` trotzdem weiter auf 50 % des RAM (`docs/security.md`): Belegt wird nur, was darin liegt, und es hilft, falls doch einmal Debians cog läuft.

## Startgröße (Patch 0003, 7.12.2026)

**Befund:** cog legt Fenster und WebKit-Ansicht mit 1024 × 768 an (`DEFAULT_WIDTH/HEIGHT` in `cog-platform-wl.c`) und übernimmt die Größe des Feldes erst mit dem ersten `configure` von Sway. Bis WebKit in der neuen Größe zeichnet, zeigt Sway das erste Bild mittig im Feld und schneidet es ab. Bei einer Seite, die noch lädt, ist das ein weißer Kasten von 1024 px Breite mit schwarzen Rändern, bis die Seite in voller Größe zeichnet; im Internet oft eine Sekunde oder länger. Außerdem wartet Sway beim Zeigen in neuer Größe bis zu 200 ms auf das neue Bild und zeigt so lange auch die Leiste unverändert. `COG_PLATFORM_WL_VIEW_WIDTH/HEIGHT` helfen nicht: cog liest sie erst beim ersten `configure`, also nach dem Anlegen der WebKit-Ansicht (Versuch vom 6.12.: ein ungemalter Streifen rechts von 1024 px).

**Patch:** Mit `ONEHUMANITY_COG_START_WIDTH` und `ONEHUMANITY_COG_START_HEIGHT` (logische Pixel, 1 bis 16384) legt cog Fenster und WebKit-Ansicht gleich in dieser Größe an; ein `configure` mit 0 behält sie. Ungültige oder fehlende Werte ändern nichts; `COG_PLATFORM_WL_VIEW_*` gelten weiter wie bisher. Der Daemon setzt die Variablen für jede Kachel auf die Größe ihres Feldes (Branch `fehler-anzeige`, `core._startgroesse`). Debians cog kennt sie nicht und ignoriert sie.

**Geprüft am 7.12.** in der eigenen Test-VM (1280 × 800, Seite mit 3 s Ladezeit): Mit Debians `0.18.5-1+b1` hat das Fenster beim ersten Zeigen 1024 × 768 im Feld 1256 × 724, beim Laden ist nur die Mitte weiß, links und rechts schwarz. Mit `0.18.5-1+onehumanity3` hat es gleich 1256 × 724 (in Hälften 622 × 724), das ganze Feld ist beim Laden weiß, nach dem Laden ganz gezeichnet (kein Streifen). VM-Tests mit diesem cog grün: neue_fenster, fenster, m4, ansicht, klick. Seit K5 (7.12.) im System.

## Zeiger: Verlassen und gedrückte Taste (Patch 0004, 7.12.2026)

**Befund 1:** cog gibt das Verlassen der Fläche nicht an WebKit weiter (`pointer_on_leave` setzt nur die Fläche zurück). `:hover`, `mouseover` und Tooltips bleiben auf dem Element unter der letzten Position, bis der Zeiger zurückkommt; die Leiste beendet Hover deshalb selbst nach einem Klick oder 4 s Ruhe (Branch `fehler-anzeige`, `shell.js`).

**Befund 2:** `button_modifier` vergleicht die schon umgerechnete Tastennummer (`pointer_on_button` macht aus `BTN_LEFT` eine 1) mit `BTN_LEFT`. Das passt nie: `MouseEvent.buttons` und `PointerEvent.buttons` sind in jeder Seite immer 0, auch beim Drücken und Ziehen. Seiten, die beim Ziehen `buttons` prüfen (Malen, Regler, Karten, Ziehen in Listen), brechen ab oder reagieren gar nicht. Die Dateien-Kachel prüft `buttons` deshalb nicht.

**Patch:** Beim Verlassen schickt cog wie WebKitGTK bei Crossing-Events eine Bewegung knapp außerhalb der Ansicht, am Rand, der der letzten Position am nächsten liegt (nur für die Ansicht, nicht für Popups). `button_modifier` vergleicht mit den umgerechneten Nummern (1 links, 2 rechts, 3 Mitte).

**Geprüft (7.12., Test-VM, headless 1280×800, virtueller Zeiger):** Paket `0.18.5-1+onehumanity4` baut ohne Warnungen. Eine Probe-Seite meldet, was WebKit bekommt; der Zeiger fährt mit *einem* Gerät von der Kachel auf die Leiste (endet ein Gerät, meldet Sway ebenfalls „leave“, das verfälscht sonst das Ergebnis):

| | Debians cog `0.18.5-1+b1` | unser cog `+onehumanity4` |
|---|---|---|
| `buttons` bei `pointerdown` | 0 | 1 |
| `buttons` bei `pointermove`/`mousemove` während des Ziehens | 0 | 1 |
| Zeiger wechselt von der Kachel auf die Leiste | kein Ereignis, `:hover` bleibt | sofort `mouseout`, `pointerleave`, `mouseleave` am Dokument; `:hover` nach 60 ms weg |

Mit unserem cog bestanden außerdem die VM-Tests `tipps`, `dateien_ziehen`, `ziehen`, `klick`, `g1`, `neue_fenster` und `fenster` (132 Prüfungen). Die Leiste nutzt das Verlassen, wenn es kommt (`mouseleave` am Dokument beendet Hover und Tipp sofort, Branch `fehler-anzeige`); mit Debians cog kommt das Ereignis nie, dort bleibt die Ruhezeit von 4 s. `test_tipps` prüft beides je nach installiertem cog.

**Nachtrag (10.12., Branch `ansicht`, PLAN.md 3q):** WebKit meldet selbst auch ein `mouseleave` am Dokument, das kein Verlassen ist: nach einem Klick auf ein Feld der Leiste, mit einer Lage innerhalb der Fläche (gemessen in der Test-VM, der Zeiger lag still auf dem Feld). Die Leiste zählt deshalb nur ein `mouseleave` mit einer Lage außerhalb (`draussen()` in `shell.js`); die Bewegung aus diesem Patch liegt immer knapp außerhalb. Geprüft mit `tests/vm/test_leiste_halten.py`.

**Nachtrag (14.12., Patch 0022, PLAN.md 3zd):** Auch das *Eintreten* gab cog nicht an WebKit weiter. Ein Klick gleich an der Stelle, an der der Zeiger in die Seite kam, ging an die Lage der letzten Bewegung, nach diesem Patch also knapp außerhalb. Seit `+onehumanity23` bekommt WebKit beim Eintreten eine Bewegung an diese Stelle; siehe „Leiste links und rechts“.

## Gemeinsame Zwischenablage (Patch 0005, 7.12.2026)

**Befund:** Jede Kachel ist ein eigener cog-Prozess, und WPE hält die Zwischenablage im Prozess (Pasteboard von libwpe; cog bindet `wl_data_device_manager` nicht). In Kachel A kopiert, kam in B nichts an. Dazu drei Fehler, die auch innerhalb einer Kachel störten:
- WebKit schreibt UTF-8 ins Pasteboard, liest es aber als Latin-1 (`PlatformPasteboardLibWPE.cpp`, `readString`; in 2.50 ebenso): Aus „ü“ wurde beim Einfügen „Ã¼“.
- Strg+C und Strg+A führt WPE nur aus, wenn die Auswahl in einem bearbeitbaren Element liegt (`WebEditorClientWPE.cpp`, `canEdit()`). Markierten Text einer Seite konnte man nicht mit der Tastatur kopieren.
- Setzt eine Seite beim Kopieren eigenen Text (`clipboardData.setData("text/plain", …)`), steht er unter „text/plain“; eingefügt wird aber nur „text/plain;charset=utf-8“. Es kam der vorige Text.

**Patch:** cog verbindet das Pasteboard mit der Auswahl (selection) von Sway, wie jedes Programm auf dem Desktop. Es setzt eigene Funktionen vor die des Pasteboards (`get_types`, `get_string`, `write` im privaten `struct wpe_pasteboard`, nur bei libwpe 1.16; sonst ändert sich nichts, cog schreibt eine Warnung ins Protokoll der Kachel) und sieht so, wann WebKit kopiert und wann es einfügt:
- Kopieren: Was WebKit schreibt, wird sofort die Auswahl (nur Text, UTF-8, höchstens 4 MiB; Typen `text/plain;charset=utf-8`, `UTF8_STRING`, `text/plain`). Ohne Text oder darüber bietet cog eine Auswahl ohne Text an: Andere Kacheln fügen dann nichts ein statt eines älteren Textes, die Kachel selbst behält ihren.
- Sway gibt die Auswahl nur dem Programm mit dem Tastatur-Fokus. cog liest ihren Text (nur gültiges UTF-8, höchstens 4 MiB) ohne zu blockieren und legt ihn ins Pasteboard; WebKit fügt ihn ein wie seinen eigenen. Liest WebKit, während der Text noch ankommt, wartet cog bis zu 250 ms. Seine eigene Auswahl erkennt cog an einer Marke (MIME-Typ mit Zufallszahl) und liest sie nicht. Schließt die Kachel, aus der der Text kam, behält die Kachel mit Fokus den übernommenen Text.
- Einfügen: Text über ASCII hinaus gibt cog WebKit nicht zum Lesen als Latin-1, sondern lässt ihn mit dem Bearbeitungsbefehl `InsertText` einfügen (die Seite sieht das input-Ereignis „insertText“ statt „insertFromPaste“; das paste-Ereignis bleibt). HTML: Zeichen über ASCII als Zeichenreferenz (`&#252;`). Reiner ASCII-Text geht den gewohnten Weg.
- Schreibt WebKit nur „text/plain“ (eigener Text einer Seite), ergänzt cog „text/plain;charset=utf-8“.
- Strg+C (auch Strg+Einfg) und Strg+A außerhalb von Feldern: Ein kleines Skript in einer eigenen Welt (`WebKitUserScript`, Welt `onehumanity-os`, alle Frames, für die Seite unsichtbar) führt beim Tastendruck `execCommand("copy")` aus, bei Strg+A markiert es den ganzen `body`. Hat die Seite die Taste schon verarbeitet (`preventDefault`), tut es nichts.

Seiten lesen die Zwischenablage weiter nur, wenn man einfügt: `navigator.clipboard` gibt es in WPE nicht, `execCommand("paste")` und Lesen beim Laden oder Klick lehnt WebKit für Seiten ab (geprüft). Schreiben dürfen Seiten wie in jedem Browser beim Kopieren und bei einem Klick (`execCommand("copy")`).

**Grenzen:**
- Zwischen Kacheln nur reiner Text. Formatierung (HTML) bleibt innerhalb einer Kachel.
- `clipboardData.getData()` einer Seite ist beim Einfügen leer, wie vorher in WPE: WebKit fragt dann nach „text/plain“ und „text/html“ und liest sie als Latin-1. Seiten, die das Einfügen selbst übernehmen (manche Editoren für Code und Text), bekommen keinen Text.
- Endet eine Seite mit einem bearbeitbaren Element (`contenteditable`), endet die Auswahl von Strg+A an dessen Grenze, und WebKit kopiert leeren Text.
- Setzt eine Seite beim Kopieren mehrere Typen, bleibt im Pasteboard nur der zuletzt geschriebene (libwpe ersetzt bei jedem `write` alles).
- Text mit vielen Zeilen über ASCII hinaus fügt `InsertText` langsamer ein als WebKits eigener Weg (siehe Messwerte).
- Ist die Kachel zu, aus der der Text kam, bekommen neue Kacheln ihn nicht mehr (kein Dienst, der die Zwischenablage hält).
- Ziehen und Ablegen aus anderen Programmen nimmt cog weiter nicht an (zwischen Kacheln seit Patch 0025, siehe „Ziehen und Ablegen“).

**Geprüft am 7.12.** in der eigenen Test-VM (`tests/vm/test_zwischenablage.py`, Probe-Seite `/zwa.html`, sechs Kacheln, Paket `0.18.5-1+onehumanity5`): Kopieren per Strg+C, per Knopf und per `setData`; A → B, B → A, in derselben Kachel; HTML mit Umlauten, € und CJK in derselben Kachel (fett bleibt fett); Strg+A und Strg+C auf der Seite; Quelle zu, Text bleibt; über 4 MiB fügt eine andere Kachel nichts ein; die Seite liest beim Laden und beim Klick nichts; keine Kachel stürzt ab. 26 von 26 Prüfungen. Messwerte (Strg+V bis zum Bericht der Seite, VM): 1 MB ASCII-Text von Kachel zu Kachel 2,7 s (WebKits eigener Weg); 2000 Zeilen mit Umlauten, € und CJK (52 896 Zeichen) 3,9 s (`InsertText`); 5 MiB ASCII in derselben Kachel 23,6 s.

## Leiste als Ebene (Patch 0006, 7.12.2026)

**Befund:** Die Leiste war ein schwebendes Fenster wie die Kacheln. Ändert sich die Aufteilung (Layout, neue Kachel, anderer Desktop), wartet Sway auf die neuen Bilder aller Fenster, die ihre Größe ändern (Transaktion, höchstens 200 ms), und zeigt so lange alle Fenster unverändert, auch die Leiste: Was sie dabei ändert (aktives Layout, Zeiger darüber, Uhr), kam erst mit den Kacheln. Flächen von wlr-layer-shell gehören nicht zu diesen Transaktionen (Sway 1.10.1, `desktop/layer_shell.c`).

**Patch:** Mit `ONEHUMANITY_COG_LEISTE=<Ausgabe>` legt cog statt eines Fensters eine Fläche von wlr-layer-shell an (Version 4; die Protokolldatei ist die aus Debians Sway 1.10.1): Ebene „bottom“, also unter allen Fenstern (Sperre, Einrichtung, Suche und Dialoge liegen darüber), unten an dieser Ausgabe verankert, volle Breite, Höhe aus `ONEHUMANITY_COG_START_HEIGHT` (Patch 0003), ohne exklusive Zone (die Kacheln legt der Daemon ohnehin über die Leiste), Tastatur „on demand“: Ein Klick gibt ihr die Tastatur. Befehle des Daemons kommen über eine Pipe, deren Lese-Ende cog in `ONEHUMANITY_COG_LEISTE_FD` findet, je ein Byte: „1“ holt die Tastatur (Ebene „top“, Tastatur exklusiv), „2“ gibt sie ab (wieder „bottom“ und „on demand“; Sway gibt sie dem Fenster, das sie vorher hatte). cog nimmt das fd nur, wenn es eine Pipe ist, setzt close-on-exec (WebKits Prozesse erben es nicht) und gibt die Tastatur ab, wenn die Pipe endet. Keine Signale: WebKit nutzt SIGUSR1 (WTF, Threads anhalten, `ThreadingPOSIX.cpp`) und SIGUSR2 (JavaScriptCore, `Signals.cpp`) in jedem Prozess selbst, auch in cog. Auswahllisten (Popups) hängen an der Fläche; Vollbild gibt es für die Leiste nicht. Ohne die Variable, ohne wlr-layer-shell 4 oder ohne gültige Höhe legt cog wie bisher ein Fenster an. In `cog/patches/0006-leiste-ebene.patch`, Paket ab `+onehumanity6`.

**Daemon:** Beim Start liest er die Version des installierten cog (`dpkg-query`, feste Argumente). Ab `+onehumanity8` startet er jede Leiste als Ebene (`core.leiste_ebene`, `tiles.WebviewProcess.leiste`, `tiles.LEISTE_EBENE_AB`), sonst wie bisher als Fenster. Bis zum 7.12. galt das schon ab `+onehumanity6`; mit 6 und 7 blieb die Leiste bei Skalierung 2 aber unsichtbar (siehe „Leiste mit Skalierung“). Super+Enter (`leiste.fokus`) schickt „1“, gesperrt lehnt er ab (423). „2“ schickt er, bevor er einem Fenster den Fokus gibt, wenn Sway einen Fokuswechsel meldet (Klick auf eine Kachel, neues Fenster), und mit Esc in der Leiste (`leiste.fokus_ende`, danach Fokus auf die gewählte Kachel). Kommt die Leiste trotzdem als Fenster (cog ohne wlr-layer-shell), platziert er sie wie bisher. Gesperrt und in der Einrichtung liegt die Leiste unter dem Vorhang und zeigt dazu nichts (`body.verdeckt`).

**Gemessen (7.12.):** Bildfolge der Leiste bei denselben Handgriffen wie in der Nacht, als Fenster (drei Läufe) und als Ebene (`artifacts/leiste-fenster-*.png`, `artifacts/leiste-ebene-*.png`). Wo Sway auf Fenster wartet, ändert sich die Leiste als Ebene früher und spielt ihre Animation ganz ab: Aufteilung auf Hälften nach 0,10 s statt 0,22 s, mit 20 statt 8 verschiedenen Bildern (als Fenster sprang sie mitten in die Animation); Kachel verschieben (Super+Rechts) nach 0,25 statt 0,38 s. Unverändert: Super+Tab und Super+Q, dort wartet Sway nicht. Korrigiert am 7.12.: Bei Tastenkürzeln stecken in diesen Zeiten rund 0,16 s Vorlauf des Test-Helfers vor dem Tastendruck; die Unterschiede gelten. Vom Tastendruck bis zum neuen Bild der Leiste sind es 60 bis 69 ms, seit Sway Kürzel dem Daemon direkt meldet (`docs/shortcuts.md`). „Zurück zum ersten Desktop nach 0,04 s“ war der Minutenwechsel der Uhr. Bei den übrigen Handgriffen (0,09 bis 0,15 s) wartete Sway schon vorher nicht.

**Grenzen:**
- Solange die Leiste die Tastatur hält (Super+Enter bis Esc, Klick auf ein Fenster oder neues Fenster), liegt sie über allen Fenstern.
- Ein Klick in die Leiste gibt ihr die Tastatur, ohne dass Sway den Fokus eines Fensters ändert: Der Daemon erfährt es nicht. Eine offene Suche schließt die Leiste deshalb selbst (`suche.schliessen`), wie es vorher der Fokuswechsel tat.
- Eine Leiste, die die Tastatur per Klick hat, verliert sie, sobald sich an einer Ebene dieser Ausgabe etwas ändert, das Sway neu anordnen lässt (z. B. eine neue Ausgabe).

**Geprüft am 7.12.** Unit-Tests (`make test`). In der Test-VM `tests/vm/test_leiste_ebene.py` (27 Prüfungen: Ebene statt Fenster, Pipe nur bei cog, Super+Enter, Esc, Klick, neues Fenster, Sperre) und die Messung oben. Gesamtlauf aller VM-Tests mit cog `+onehumanity7`: 55 Tests mit 1509 Prüfungen, davon fielen zuerst e4, e5 und a6 – wegen Patch 0007 (siehe „Tastaturfokus“, Folgen); nach der Korrektur sind sie grün, ebenso a5, suche und fokus noch einmal.

## Tastaturfokus (Patch 0007, 7.12.2026)

**Befund:** WebKit beginnt jede Ansicht als „sichtbar, im Fenster, fokussiert“. cogs X11-Plattform meldet danach FocusIn und FocusOut, die Wayland-Plattform meldet nichts (`keyboard_on_enter` und `keyboard_on_leave` merken sich nur die Seriennummer): Jede Seite hielt sich für immer fokussiert. Aufgefallen ist das an der Leiste: Nach Tab und Enter blieb der Fokusrahmen am Knopf stehen, obwohl die Tastatur schon bei der Suche war. Dazu blinkten Schreibmarken in allen Fenstern zugleich, und `focus` und `blur` von `window` kamen nie. Unsere Seiten, die darauf hören, taten deshalb nichts: Suche und Sperre springen beim Zurückkommen ins Feld, Notizen speichern beim Verlassen, Dateien bricht ein Ziehen ab, der Store lädt die installierten Apps neu.

**Patch:** `wl_keyboard.enter` setzt den Zustand „fokussiert“, `leave` nimmt ihn (`wpe_view_backend_add_activity_state`/`remove_activity_state`), wie die X11-Plattform es mit FocusIn und FocusOut tut. libwpe beginnt ohne Zustand, und die erste Meldung an WebKit ersetzt dessen ganzen Zustand. Ohne Vorkehrung wäre die Seite danach unsichtbar (WebKit zeichnet sie dann nicht mehr). Deshalb hält cog beim Anlegen der Ansicht „sichtbar“ und „im Fenster“ fest und setzt „fokussiert“ nur, wenn die Tastatur schon da ist. In `cog/patches/0007-tastaturfokus.patch`, Paket ab `+onehumanity7`. Daemon und Shell brauchen dafür nichts; mit einem älteren cog bleibt es wie vorher.

**Leiste:** Geht die Tastatur aus der Leiste (Suche öffnen, neues Fenster, Esc), nimmt `shell.js` zusätzlich den Fokus vom Knopf (`fokusWeg`). Super+Enter beginnt danach wieder vorn, und mit einem älteren cog bleibt der Rahmen auch nicht stehen.

**Folgen:** Seit dem Patch kommen `focus` und `blur` wirklich an, auch für Handler, die bis dahin nie liefen. Zwei taten dabei das Falsche (gefunden im Gesamtlauf, e4, e5, a6): Die Suche setzte bei jedem `focus` die Schreibmarke ins Suchfeld und nahm sie so dem Vorlagen- und dem Layout-Editor weg; jetzt nur, wenn kein Editor offen ist. Der Store fragte bei jedem `focus` GitHub nach Updates (eine Abfrage je App, bei 60 je Stunde ohne Anmeldung); jetzt holt er beim Fokus nur die bekannte Liste, nachgesehen wird beim Öffnen, beim Reiter „Installiert“ und mit „Jetzt prüfen“. Die übrigen Handler (Sperre, Einrichtung, Notizen, Dateien, Leiste) passen so.

**Grenze:** „Sichtbar“ setzt cog weiter immer, wie vorher, auch für Kacheln, die Sway gerade nicht zeigt. Strom sparen dort das Einfrieren und Drosseln des Daemons (siehe „Drosseln ohne Fokus“). Ohne Tastatur-Gerät (nur Touch) meldet Wayland keiner Fläche die Tastatur: Dann hat keine Seite den Fokus, und `focus` kommt nie.

**Geprüft am 7.12.** In der Test-VM `tests/vm/test_fokus.py` (21 Prüfungen): Die Kachel mit der Tastatur hat den Fokus, die anderen bekommen `blur`; neues Fenster, Klick, Super+Enter, Esc, Suche, Sperre und Entsperren geben ihn weiter, immer an höchstens eine Seite; ohne Fokus bleibt eine Kachel sichtbar und zeichnet weiter. Die Test-Sitzung hat kein Tastatur-Gerät; der Test hält dafür eine virtuelle Tastatur (wtype). Dazu der Gesamtlauf (siehe „Leiste als Ebene“).

## Leiste mit Skalierung (Patch 0008, 7.12.2026)

**Befund:** Nach dem Merge fehlte in der Anzeige-VM (3840 × 2160, Größe 150 %) die Leiste als Ebene; Tastenkürzel gingen. In der Test-VM nachgestellt: Bei 150 und 200 % fehlte sie, bei 100 % nicht. Sway meldet Wayland-Programmen nur ganze Stufen, 150 % und 200 % sind Stufe 2. Die Stufe meldet cog WebKit in `resize_window()`, das jedes configure aufruft, und bei `wl_surface.enter`. Das erste configure der Leiste kommt aber schon in `oh_leiste_anlegen()`, bevor es eine Ansicht gibt; `resize_window()` fiel dort aus. WebKit zeichnete deshalb mit 1x, und cogs Export-Funktionen verwarfen jedes Bild als falsch groß (sie erwarten Stufe mal Größe). Ohne Puffer zeigte Sway die Fläche nie und schickte nie `enter`, das die Stufe gesetzt hätte. Fenster trifft das nicht: Ihr configure kommt erst, wenn die Ansicht steht. Die Tests sahen es nicht, weil `leisten()` die Lage einer Ebene aus der Ausgabe rechnet und `test_skalierung.py` die Leiste nicht im Bild prüfte.

**Patch:** Die Leiste nimmt von Anfang an die Ausgabe, auf der sie liegt (`current_output`; sonst wäre es bis `enter` die erste Ausgabe). Sobald die Ansicht zuhört (`init_web_view()`), setzt cog die Pufferskalierung der Fläche und meldet WebKit Größe und Stufe (`oh_leiste_skalierung`, im Log der Leiste: „Leiste: Skalierung 2, 853 x 52“). Ein späteres configure (Wechsel in derselben Stufe, etwa 200 auf 150 %) ging schon vorher durch `resize_window()`; eine andere Stufe gilt ohnehin erst nach dem Neustart. In `cog/patches/0008-leiste-skalierung.patch`, Paket ab `+onehumanity8`.

**Daemon:** Er startet die Leiste erst ab `+onehumanity8` als Ebene (`tiles.LEISTE_EBENE_AB`). Mit einem älteren cog bleibt sie ein Fenster; das ist bei jeder Größe zu sehen.

**Geprüft am 7.12.** In der Test-VM (1280 × 800, Sitzung ohne Bildschirm): `tests/vm/test_skalierung.py` prüft die Leiste jetzt im Bild, bei 100, 200 und 150 % (Farben im Streifen der Leiste: ohne Bild eine, mit Leiste 400 bis 700; an den Bildern mit dem alten cog nachgerechnet: dort eine). `tests/vm/test_leiste_ebene.py` prüft die Meldung „Leiste: Skalierung“. Dazu 17 weitere VM-Tests rund um Leiste, Fokus, Sperre und Einrichtung; zusammen 19 Tests mit 545 Prüfungen, alle grün, kein ganzer Gesamtlauf. In der Anzeige-VM (3840 × 2160, 150 %) nach dem Merge angesehen: Die Leiste ist da und scharf, ihr Log meldet „Leiste: Skalierung 2, 2560 x 52“.

## Leiste: Raum für Tipps und Ausblenden (Patch 0009, 7.12.2026)

**Wunsch (7.12.):** Das Suchfeld der Leiste soll weg, Desktops und Aufteilungen klar getrennt sein, und ein Knopf soll die Leiste verschwinden lassen; sie kommt, wenn der Zeiger länger am unteren Rand ruht. Die Tipps standen bis dahin im Suchfeld und brauchen einen neuen Platz: eine Blase über der Leiste. Beides geht nur, wenn die Fläche der Leiste mehr ist als die Leiste und sie über die Fenster kommen kann, ohne die Tastatur zu nehmen.

**Patch:** Die Fläche wird höher als die Leiste (Höhe wie bisher aus `ONEHUMANITY_COG_START_HEIGHT`; der Daemon gibt 52 + 40 px). `ONEHUMANITY_COG_LEISTE_EINGABE="<Leiste>,<Streifen>"` setzt die Eingabe-Region der Fläche auf die unteren `<Leiste>` Pixel, nach jedem configure neu und von unten gezählt; darüber gehen Klicks an die Fenster. Neue Bytes auf der Pipe des Daemons (Patch 0006): „o“ legt die Fläche auf die Ebene „top“ ohne Tastatur, „u“ zurück auf „bottom“; „z“ setzt die Eingabe auf die Leiste, „v“ nur auf den Streifen am unteren Rand. „2“ (Tastatur abgeben) kehrt zur zuletzt gewünschten Ebene zurück statt immer zu „bottom“. Endet die Pipe: Tastatur abgeben, „bottom“, Eingabe auf die Leiste. Andere Bytes ignoriert cog. Ohne die Variable nimmt die ganze Fläche Eingaben an, „z“ und „v“ wirken nicht. Im Log der Leiste: „Leiste: Eingabe unten 52 px, versteckt 2 px“. In `cog/patches/0009-leiste-tipps-ausblenden.patch`, Paket ab `+onehumanity9`.

**Daemon:** Ab `+onehumanity9` (`tiles.LEISTE_PLUS_AB`, `core.leiste_plus`) startet er die Leiste 92 px hoch (`TIPP_RAUM`), mit der Eingabe `52,2` (`LEISTE_STREIFEN`) und durchsichtigem Hintergrund. Was cog sein soll, rechnet die reine Funktion `leiste.cog_lage(ausblenden, sichtbar, tipp, verdeckt)` → (Ebene, Eingabe): verdeckt (gesperrt, Einrichtung) immer „u“ und „z“; ausgeblendet „o“, dazu „z“, solange sie zu sehen ist, sonst „v“; angeheftet „u“, nur für einen Tipp „o“. Der Kern schickt nur Änderungen, nach einem Neustart der Leiste einmal neu. Mit der Einstellung „ausblenden“ legt er die Kacheln über die ganze Höhe. Wann die ausgeblendete Leiste kommt und geht, entscheidet ihre Seite (`leiste.zeigen`, `leiste.verbergen`); Super+Enter holt sie, Esc und ein Fokuswechsel verbergen sie wieder.

**Seite:** Ruht der Zeiger 0,6 s am unteren Rand, ruft sie `leiste.zeigen` (bewegt er sich dabei mehr als 24 px, beginnt die Wartezeit neu: am Rand entlangfahren holt sie nicht); verlässt er die Leiste, nach 0,9 s `leiste.verbergen`. Offene Menüs, die Auswahl der Aufteilungen, das Anpassen, Meldungen und die Tastatur halten sie; eine neue Meldung holt sie. Die Tipp-Blase steht 8 px über ihrem Element, nur wenn der Raum da ist; angeheftet bittet die Seite dafür um `leiste.tipp an` (und 150 ms nach dem letzten Tipp um `aus`).

**Befund (7.12., VM):** Nach einem Klick auf Anheften blieb die ausgeblendete Leiste stehen, bis der Zeiger wiederkam. cog bekam das Verlassen (`wl_pointer.leave`, mit `WAYLAND_DEBUG=client` an der Leiste gesehen) und gab WebKit die Bewegung nach draußen (Patch 0004), aber die Seite bekam weder `mouseout` noch `mouseleave`. Ursache: Die Leiste füllte bei jeder Änderung ihrer Einstellungen die Orte neu (`replaceChildren`, auch mit denselben Elementen). Kommt das Element unter dem Zeiger so aus dem DOM, vergisst WebKit es; verlässt der Zeiger die Fläche danach ohne weitere Bewegung in ihr (der erste Schritt ist schon draußen: schnelles Wegziehen, der grobe Zeiger der Tests), gibt es nichts mehr, das er verlässt. Mit einer Bewegung dazwischen oder ohne Umbau kam `mouseleave`, am oberen wie am unteren Rand. Abhilfe in der Seite: `kinderSetzen` hängt nur um, was sich ändert (dabei behält ein Knopf auch den Tastaturfokus; in der Attrappe im Browser geprüft, in WPE nicht eigens). Für Knöpfe, die ohnehin neu gezeichnet werden (Aufteilungen, Desktops), sieht die Seite als Rückfallebene jede Sekunde an `:hover` des Dokuments nach, solange der Zeiger in der Leiste sein soll: WebKit setzt `:hover` bei jeder Bewegung neu, auch bei der nach draußen. Fehlt es, gilt das wie `mouseleave` (die Leiste geht dann nach höchstens 1 s + 0,9 s). Seiten in Web-Kacheln trifft dasselbe Verhalten von WebKit; allgemein ließe es sich in cog beheben (vor der Bewegung nach draußen eine an der letzten Stelle), das ist nicht gemacht. **Nachtrag 8.12. spät:** Das Menü der Aufteilungen baute nach einer Wahl Knopf und Einträge neu. Dabei blieb `:hover` an `#layouts` hängen (am Elternteil des ersetzten Elements), und auch die Bewegung nach draußen nahm es nicht weg: Die Rückfallebene griff nicht, die ausgeblendete Leiste blieb stehen (`test_ausblenden`, mit Protokoll der Seite in der Test-VM gesehen). Seitdem bleiben die Knöpfe der Aufteilungen dieselben Elemente (nur Symbol und Titel wechseln), und Symbole in Knöpfen der Leiste nehmen keinen Zeiger an (`pointer-events: none`): Ziel ist immer der Knopf, der beim Neuzeichnen bleibt.

**Geprüft am 7.12. (Test-VM, cog `+onehumanity9`):** `test_ausblenden`: Klick auf Anheften gibt der Kachel die ganze Höhe, die Leiste geht 1,0 s nach dem Zeiger; verborgen trifft ein Klick unten die Kachel; ruht der Zeiger am Rand, kommt sie nach einer Pause, beim Vorbeifahren nicht; der Raum über ihr lässt Klicks durch; Klick auf „Hälften“ (neu gezeichneter Knopf) und gleich weg: sie geht nach 1,6 s (Rückfallebene; ohne sie scheitert dieser Schritt, gegengeprüft); Super+Enter holt sie, Esc lässt sie gehen; gesperrt kommt sie nicht über die Sperre; wieder angeheftet endet die Kachel über ihr. `test_tipps`: Blase über ihrem Element, angeheftet über den Fenstern. `test_leiste_ebene`: Höhe mit Raum, Eingabe-Region, Meldungen im Log. Dazu 33 weitere VM-Tests, die die Leiste berühren, alle grün.

**Grenzen:**
- Verborgen nimmt der Streifen von 2 px am unteren Rand den Kacheln Zeiger und Klicks weg (Inhalte ganz unten am Rand).
- Mit cog bis `+onehumanity8` gibt es weder Blase noch Ausblenden: Der Knopf Anheften fehlt, die Einstellung ist versteckt, die Leiste bleibt stehen.
- Touch ist ungetestet (die Test-Sitzung hat nur einen virtuellen Zeiger): Ohne ruhenden Zeiger kommt die ausgeblendete Leiste nur mit Super+Enter.

## Leiste: Zeiger und Tastatur ab dem Start (Patch 0010, 7.12.2026)

**Befund (gemeldet 7.12. abends in der Anzeige-VM):** In der echten Sitzung reagierte die Leiste weder auf Klicks noch auf Tasten. Patch 0006 legt die Leiste in `create_window()` als Ebene an und wartet dabei zweimal auf den Compositor (`wl_display_roundtrip`). Für die Meldungen des Sitzes (`wl_seat`) meldete cog sich erst danach an (`init_input()`). Sway schickt Name und Fähigkeiten des Sitzes genau in diesen Roundtrips; ohne Listener verwirft libwayland sie (mit `WAYLAND_DEBUG`: „discarded wl_seat.capabilities(3)“). Noch einmal schickt Sway die Fähigkeiten nur, wenn sie sich ändern. In der echten Sitzung sind Maus und Tastatur schon beim Start da, die Leiste holte also nie Zeiger oder Tastatur. In der Test-Sitzung (headless) gibt es beim Start keine Geräte; die virtuellen der Tests kommen später, Sway meldet die neuen Fähigkeiten, und die Leiste bekam sie. Deshalb waren alle VM-Tests grün.

**Patch:** cog meldet sich für den Sitz an, sobald die Verbindung steht (`oh_sitz_anmelden()` in `cog_wl_platform_setup()` direkt nach `init_wayland()`), also bevor es die Fläche anlegt. `init_input()` ruft dieselbe Funktion; sie wirkt nur einmal (`clear_input()` setzt das zurück). Das gilt für jeden cog-Prozess, nicht nur für die Leiste. In `cog/patches/0010-leiste-sitz.patch`, Paket ab `+onehumanity10`.

**Geprüft am 7.12. (Test-VM):** `tests/vm/test_leiste_geraete.py`: Ein virtueller Zeiger und eine virtuelle Tastatur bleiben die ganze Zeit da, die Leiste startet neu (der Test beendet sie, der Daemon startet sie wieder). Danach wechselt ein Klick auf „Hälften“ die Aufteilung, und Super+Enter, Tab und Enter wählen „Voll“. Mit `+onehumanity9` scheitern beide Prüfungen, mit `+10` und `+11` sind alle 9 grün. Dazu in der echten tty1-Sitzung der Test-VM mit dem USB-Tablet und der USB-Tastatur von QEMU, beide schon beim Start da (Eingaben über QMP): Klicks auf die Aufteilungen und Tasten wirken.

## Text mit der Maus markieren (Patch 0011, 7.12.2026)

**Befund (gemeldet 7.12. abends):** Text ließ sich nur mit Doppelklick markieren, nicht durch Ziehen. WPE WebKit ist ohne `ENABLE_DRAG_SUPPORT` gebaut: In `WebKitFeatures.cmake` ist die Option standardmäßig aus („including selection of text with mouse“), `OptionsWPE.cmake` schaltet sie nicht ein. Ohne sie ruft `EventHandler::handleMouseMoveEvent` beim Ziehen `handleMouseDraggedEvent` nicht auf, und die Auswahl wächst nie. Debians cog ohne unsere Patches verhält sich genauso (in der Test-VM geprüft). Die eigentliche Lösung wäre ein eigenes WebKit-Paket mit der Option (langer Bau).

**Patch:** Ein kleines Skript in der eigenen Welt `onehumanity-os` markiert beim Ziehen. Es läuft wie das Skript für Strg+C aus Patch 0005: `WebKitUserScript`, alle Frames, ab Beginn des Dokuments, für die Seite unsichtbar.
- Drücken mit der linken Taste (Einfachklick, ohne Umschalt, Strg, Alt oder Super) merkt sich die Stelle. Ab 3 px Bewegung mit gedrückter Taste setzt es die Auswahl vom Anfang bis zum Zeiger (`caretRangeFromPoint`, `Selection.setBaseAndExtent`). Steht der Zeiger über oder unter dem Fenster, rollt die Seite alle 50 ms nach.
- In Eingabefeldern und `textarea` kennt `caretRangeFromPoint` die Stelle nicht. Dort rechnet das Skript sie aus der Schrift des Feldes (Canvas, `measureText`), in einer `textarea` mit den Zeilen, wie WebKit sie umbricht (`Selection.modify`), und setzt `setSelectionRange`.
- Nichts markiert es auf Verweisen, Bildern, Knöpfen, Auswahllisten, Medien, iframes und Elementen mit `draggable`, in Text mit `user-select: none`, auf Rollbalken und wenn die Seite das Drücken oder den Beginn der Auswahl verhindert (`preventDefault` bei `mousedown` oder `selectstart`). Doppel- und Dreifachklick bleiben bei WebKit.
- Lag der Druck in einer bestehenden Auswahl, hebt WebKit sie beim Loslassen auf (für WebKit wurde nie gezogen). Das Skript stellt die neue Auswahl danach wieder her.

In `cog/patches/0011-markieren.patch`, Paket ab `+onehumanity11`.

**Geprüft am 7.12. (Test-VM, `+onehumanity11`):** `tests/vm/test_markieren.py` mit der Probe-Seite `/auswahl.html`: Text in einer Zeile, über zwei Absätze und neu in einer bestehenden Auswahl; einzeiliges Feld vorwärts und rückwärts; `textarea` über zwei Zeilen und bis in eine umbrochene Zeile; nichts markiert in Text mit `user-select: none`, wenn die Seite `mousedown` verhindert, auf einem Verweis und bei einem Klick ohne Ziehen; Doppelklick markiert ein Wort. 14 von 14. Dazu in der echten tty1-Sitzung mit dem USB-Tablet von QEMU: Ziehen markiert Text der Seite und zwei Zeilen einer `textarea`.

**Grenzen:**
- Markierten Text ziehen und woanders ablegen ging bis 22.12. nicht (dafür bräuchte es DRAG_SUPPORT). Seit Patch 0025 bildet cog es nach (siehe „Ziehen und Ablegen“).
- Ziehen mit gedrückter Umschalttaste verlängert die Auswahl nicht; Umschalt+Klick schon (das macht WebKit, seit Patch 0012).
- In Feldern rechnet das Skript die Stelle selbst. Text von rechts nach links (Arabisch, Hebräisch) und ungewöhnliche Schriften sind dort ungeprüft; die Stelle kann um ein Zeichen daneben liegen.
- Seiten mit eigener Auswahl (etwa Editoren, die `mousedown` selbst verarbeiten) behalten sie.

## Zusatztasten bei Mausklicks (Patch 0012, 8.12.2026)

**Befund (8.12. nachts, VM-Test des neuen Datei-Managers):** Strg+Klick und Umschalt+Klick wählten im Datei-Manager nichts dazu. cog gibt mit Zeiger- und Radereignissen nur die Maustasten an WebKit (`button_modifier()`), nie die Zusatztasten der Tastatur. In jeder Seite waren `ctrlKey`, `shiftKey` und `altKey` bei Klicks, Bewegungen und dem Rad immer `false`, auch in Web-Seiten (Strg+Klick auf einen Verweis, Umschalt+Klick zum Erweitern einer Auswahl, Strg+Rad in Karten). Tastenereignisse hatten sie schon immer.

**Patch:** Zeiger- und Radereignisse tragen jetzt zusätzlich den Stand von `wl_keyboard.modifiers` (Strg, Umschalt, Alt; wie bei Tastenereignissen). Er gilt nur, solange die Tastatur bei dieser Kachel ist: `wl_keyboard.leave` setzt ihn zurück, damit keine Taste „hängen“ bleibt; nach `wl_keyboard.enter` schickt Sway ihn neu. In `cog/patches/0012-zeiger-zusatztasten.patch`, Paket ab `+onehumanity12`.

**Ohne Patch, dazu gefunden:** cog fängt Alt+Pfeil links und rechts selbst ab und geht im Verlauf der Seite zurück oder vor (`capture_app_key_bindings`); die Seite sieht diese Tasten nie. Für Web-Seiten ist das richtig. Der Datei-Manager führt Zurück und Vor deshalb im Verlauf der Seite (`history.pushState`, `popstate`), dann wirken die Tasten dort genauso.

**Geprüft am 8.12. (Test-VM, `+onehumanity12`):** `tests/vm/test_dateien_neu.py` (Umschalt+Klick wählt drei Zeilen, Strg+Klick zwei, Alt+Pfeil links geht zurück; 21 von 21). Mit dem neuen Paket weiter grün: `test_fokus` (21), `test_markieren` (14), `test_klick` (7), `test_ziehen` (22), `test_dateien_ziehen` (10), `test_f6` (30). Ungeprüft: Strg+Rad (das Radereignis trägt die Tasten, keine Seite prüft es) und eine echte Tastatur und Maus am Gerät.

## Fenster mit Skalierung (Patch 0013, 8.12.2026)

**Befund (8.12. spät, Test-VM, Full HD mit 150 %):** Beim ersten Öffnen nach dem Start lag die Suche über dem vierten Fenster doppelt so groß wie das Viertel (1244 × 632 statt 622 × 316), ihre Karte begann in der Mitte des Viertels und ragte aus dem Bildschirm; ab dem zweiten Öffnen stimmte es, bei 100 % immer. Ursache: Ein Fenster erfährt die Pufferskalierung bisher erst aus `wl_surface.enter`, WebKit die Skalierung aber schon mit dem ersten `configure` (`resize_window()`). Die Suche startet versteckt (im Scratchpad, auf keiner Ausgabe, also ohne `enter`) und zeichnete bei Stufe 2 Bilder in doppelter Größe mit Pufferskalierung 1: Sways natürliche Größe des Fensters war 2048 × 1536 statt cogs 1024 × 768. Zeigte der Daemon sie zum ersten Mal in anderer Größe, kam das erste Bild in neuer Größe oft vor `enter`, wieder doppelt so groß; Sway übernahm das (schwebende Fenster folgen dem Client). Kam `enter` zuerst, stimmte es: Das Ergebnis hing vom Timing ab. Kacheln trifft das nur zufällig nicht: Sie starten in der Größe ihres Feldes (Patch 0003), die Fläche ändert ihre Größe beim ersten Zeigen also nicht. Eine Kachel, die auf einem verdeckten Desktop startet und zuerst in anderer Größe gezeigt wird, träfe es auch. Die Sperr-Seite begrenzt Sway auf die Größe der Ausgabe.

**Patch:** `init_web_view()` setzt die Pufferskalierung jetzt für jede Fläche, nicht nur für die Leiste (Funktion aus Patch 0008, im Log jedes Fensters „Fenster: Skalierung 2, 1024 x 768“). Ein Fenster kennt dort seine Ausgaben noch nicht: `init_wayland()` bindet sie mit einem Roundtrip, ihre Meldungen (Größe, Stufe) kommen erst danach. Die Leiste holt sie in `oh_leiste_anlegen()` mit einem zweiten Roundtrip, ein Fenster jetzt hier. WebKit hat bis dahin kein Bild gezeigt (die Hauptschleife läuft noch nicht), Skalierung von WebKit und Puffer stimmen also vom ersten Bild an überein; `enter` korrigiert wie bisher, wenn das Fenster auf einer Ausgabe mit anderer Stufe landet. In `cog/patches/0013-fenster-skalierung.patch`, Paket ab `+onehumanity13`.

**Erster Versuch (nicht wirksam):** Ohne den Roundtrip brach die Funktion für Fenster still ab (keine Ausgabe bekannt). Die erste Messung stimmte trotzdem, zufällig: Das Log der Suche hatte keine Zeile „Fenster: Skalierung“, Sways natürliche Größe war weiter 2048 × 1536. Darum prüft `tests/vm/test_skalierung.py` jetzt beides.

**Geprüft am 9.12.** In der Test-VM (ohne Bildschirm, Full HD mit 150 % und 1280 × 800 mit 100 %): Jedes Fenster meldet „Fenster: Skalierung …“ (Suche, Sperr-Seite, System- und Web-Kacheln), die Leiste wie bisher „Leiste: Skalierung …“. Sways natürliche Größe der Suche bei 150 %: 1024 × 768 (vorher 2048 × 1536). Erstes Öffnen über dem vierten Viertel: 622 × 316, das zweite ebenso. `tests/vm/test_skalierung.py` prüft das jetzt bei 200 % (Log, Startgröße, erstes Öffnen; 35 Prüfungen). Dazu 25 weitere VM-Tests rund um Leiste, Suche, Fokus, Sperre, Markieren und Zwischenablage: zusammen 26 Tests mit 685 Prüfungen, alle grün. Dass die neuen Prüfungen mit dem alten cog fehlschlagen, ist aus den Messungen abgeleitet (dort keine Zeile im Log, Startgröße doppelt), nicht mit dem alten Paket laufen lassen. Nicht geprüft: mehrere Bildschirme mit verschiedener Stufe, echte Hardware, die Anzeige-VM.

## Neu laden mit F5 und Strg+R (8.12.2026, ohne Patch)

**Befund (8.12. nachts, beim Testen des Stores):** cog lädt die Seite mit F5 und mit Strg+R neu (eigene Tastenkürzel von cog wie Alt+Pfeil; die Seite sieht die Tasten nicht). Geladen wird die aktuelle Adresse. Jede Seite des Daemons hat ihr Token aber schon beim Start per `history.replaceState` aus der Adresse genommen. Nach dem Neuladen fehlte es, und der Daemon lehnte jede Abfrage ab (401). In der Test-VM nachgestellt:
- System-Kacheln blieben leer.
- Der Sperrbildschirm verlor sein Passwortfeld und ließ sich mit der Tastatur nicht mehr entsperren.
- Die Leiste zeigte nur „Kein Token – Leiste nur vom Daemon aus startbar“.
- Die Suche blieb schwarz.

Es reichte ein Druck auf F5, während die Seite die Tastatur hatte.

**Behoben ohne Patch:** `shell/neuladen.js` steht als erstes Skript in jeder Seite des Daemons (`tests/unit/test_neuladen.py` prüft das für alle Seiten). Es merkt sich das Fragment im `sessionStorage` und setzt es nach dem Neuladen wieder in die Adresse, bevor die anderen Skripte es lesen (Sicherheit: `docs/security.md`, Zeile „Shell“). Web-Kacheln und Apps betrifft das nicht: Ihre Adresse trägt kein Token.

**Geprüft am 8.12. (Test-VM, `+onehumanity12`):** `tests/vm/test_neuladen.py`, 17 von 17. Jede Prüfung besteht nur, wenn die Taste die Seite wirklich neu geladen hat und die Seite danach ihr Token hat:
- Leiste: Der Fokus steht wieder vorn.
- Suche: Das Feld ist leer.
- Notizen (F5 und Strg+R): Die Seite holt die Liste neu und öffnet wieder die letzte Notiz.
- Sperrbildschirm: Das Feld ist leer, und das Passwort entsperrt.

Gegenprobe mit wirkungsloser `neuladen.js`: 10 von 17 scheitern, darunter alle vier.

**Zweiter Befund (Gesamtlauf 8.12.): Die Leiste maß vor ihrem Stylesheet.** Im Gesamtlauf blieb die Leiste nach F5 einmal in der engsten Stufe (`eng-6`, nur Sterne, ohne Uhr und Datum). Das kam nur nach `test_sperre` vor, dann in 1 bis 3 von 10 Versuchen. Mit Messpunkten in `shell.js` gefunden: `einpassen()` lief 60 bis 80 ms nach dem Laden, als WebKit `shell.css` noch nicht angewendet hatte (`document.styleSheets` leer, `body` mit den 8 px Rand des Browsers). Ohne Stil war die Leiste in jeder Stufe 1264 px breit (Platz: 1256), also landete sie in der engsten. Sie blieb dabei, bis sich etwas änderte, denn das Laden des Stylesheets allein löste kein neues Einpassen aus. Beobachtet nur beim Neuladen (vor `neuladen.js` kam die Leiste dort gar nicht bis zum Messen, ihr fehlte das Token); die Korrektur gilt für jedes Laden der Leiste.

**Behoben in `shell.js`:** `einpassen()` misst erst, wenn das Stylesheet gilt (`link.sheet`). Bis dahin versucht es jedes Bild neu, höchstens 5 s lang. Kommt das Stylesheet an (`load`), passt die Leiste sich neu ein. Unit-Test: `test_leiste_desktops.py` (`test_messen_erst_mit_stylesheet`). Geprüft am 8.12. in der Test-VM: dreimal `test_sperre`, danach je zehnmal F5 in der Leiste, 0 von 30 falsch (vorher 1 und 3 von 10). Dazu `test_neuladen` 17 von 17 und die Tests der Leiste grün (leiste_farben, leiste_geraete, leiste_ebene, tipps, ausblenden, skalierung, g1).

## Absturz des Seitenprozesses (Patch 0014, 9.12.2026)

**Befund (Journal der Anzeige-VM, 8.12.; PLAN.md 3m, Befund 3):** Bei Speichermangel beendet der Kernel den größten Prozess, meist einen `WPEWebProcess`. cog zeigte dann seine englische Seite „Crash!“ mit der Adresse. Wieder geladen hat sie nur F5, und das stand nirgends. Leiste, Suche und Sperre hätten dieselbe Seite gezeigt: Ihr cog lief weiter, also startete der Daemon nichts neu (aus dem Code, nicht nachgestellt).

**Seiten ohne Kachel (ohne Patch):** Leiste (`shell-<Ausgabe>`), Suche, Sperre, Einrichtung und Hinweis starten mit `--webprocess-failure=exit` (gibt es in jedem cog 0.18). Stirbt ihr Seitenprozess, endet cog, und der Kern startet sie wie nach jedem Ende neu (`core._on_process_exit`, mit den Grenzen für Absturzserien). Gesperrt bleibt gesperrt, die anderen Fenster bleiben dabei versteckt. Entscheidung: `tiles.endet_bei_absturz(key)`, Unit-Test `test_tiles.py` (`AbsturzDesSeitenprozesses`).

**Kacheln (Patch):** Web-, App- und System-Kacheln behalten cogs Standard (`error-page`). Dort zeigt cog jetzt eine eigene Seite:
- Farben der System-Seiten (`shell/basis.css`), Titel „Seite beendet“, ein Satz („…, meist weil der Speicher knapp war“) und der Knopf „Neu laden“, der den Fokus hat (Enter genügt).
- Sprache aus `ONEHUMANITY_COG_SPRACHE`: „en“ englisch, sonst deutsch. Der Daemon setzt die Variable beim Start jeder Webview auf die Sprache der Oberfläche (nur „de“ oder „en“). Eine Kachel, die vor einem Sprachwechsel gestartet ist, zeigt die Seite in der alten Sprache.
- Der Knopf ist ein Link auf `about:onehumanity-neu-laden`. cog fängt diese Navigation ab (`decide-policy`) und lädt neu wie F5: `webkit_web_view_reload()` lädt bei einer Ersatzseite die Adresse, die nicht erreichbar war. System-Kacheln holen ihr Token danach wie nach F5 aus `neuladen.js`. Ruft eine Website diese Adresse selbst auf, lädt sie sich damit nur neu.
- Die Seite hat keine Basis-Adresse (`about:blank`, wie cogs Seite): Ihr kleines Skript (nur der Fokus) sieht keine Daten der Website. Sie enthält nur feste Texte, keine Adresse, also nichts, was eine Website einschleusen könnte.
- Im Log der Kachel: „Seite beendet (Grund N): eigene Seite mit Neu laden (Patch 0014)“, nach dem Knopf „Neu laden nach Seite beendet (Patch 0014)“.

cog verbindet seine Seite „Crash!“ nur, wenn für das Signal noch kein Handler da ist (`cog_web_view_connect_default_error_handlers`, in der Quelle 0.18.5 nachgelesen); unserer kommt vorher, zur Sicherheit hält er außerdem die Ausgabe des Signals an. Debians cog und ältere Pakete ignorieren die Variable und zeigen weiter „Crash!“. Wie bei cog gibt es keine Grenze für wiederholte Abstürze: Stirbt auch der neue Prozess, kommt die Seite wieder. In `cog/patches/0014-absturz-seite.patch`, Paket ab `+onehumanity14`.

**Geprüft am 9.12. (Test-VM, `+onehumanity14`):** `tests/vm/test_absturz.py`, 60 von 60. Der Test beendet die Seitenprozesse (`WPEWebProcess` unter cog) mit SIGKILL, wie es der Kernel bei Speichermangel tut:
- Web-Kachel: Die Kachel bleibt offen, kein „Crash!“ im Log, die eigene Seite im Bild (deutsch, englisch mit Fragment in der Adresse). Enter auf dem Knopf lädt die Testseite wieder, dieselbe Adresse.
- System-Kachel Notizen: Nach „Neu laden“ speichert eine neue Notiz, kein 401 im Journal; das Token kam also über `neuladen.js` zurück.
- Leiste und Suche: cog endet, der Daemon startet sie neu (neue PID, Leiste wieder da, Suche versteckt bereit).
- Sperre: cog endet und startet neu, das Gerät bleibt die ganze Zeit gesperrt, kein anderes Fenster wird sichtbar, die neue Seite entsperrt mit einer Taste (Profil dev ohne Passwort).

Gesamtlauf mit diesem Stand (Branch `offen-3m`): 69 von 69 VM-Tests grün, 2037 Prüfungen. Bilder: `artifacts/absturz-kachel.png`, `absturz-kachel-en.png`, `absturz-kachel-neu.png`, `absturz-notizen-neu.png`, `absturz-sperre.png`. Im Bild fehlt der Fokusrahmen um den Knopf; Enter wirkt trotzdem. Nicht geprüft: echter Speichermangel, App-Kacheln (`oneapp:`), die Ansicht mit ihrem Inhaltsfilter, mehrere Abstürze hintereinander, Einrichtung und Hinweis (gleicher Weg wie Leiste und Suche).

## Ladefehler (Patch 0015, 9.12.2026)

**Befund (PLAN.md 3m, Nebenbefund zu Befund 3):** Lud eine Seite nicht, zeigte cog seine englische Seite „Page load error“ (bei TLS „TLS Error“). Sie setzte die Adresse ungeprüft in HTML und in ein `onclick`-Skript ein; eine Adresse mit Token stand damit auch sichtbar im Bild. Sie stand auch dort, wo WebKit ein Ziel nur nicht zeigen will: Ein Klick auf einen Download ersetzte die Seite durch „Frame load interrupted“, die Seite davor und ihr Zustand waren weg. Ebenso ein gesperrter Link in einer App.

**Patch:** cog verbindet in jeder Webview (Kacheln, Leiste, Suche, Sperre …) eigene Handler für `load-failed` und `load-failed-with-tls-errors`; seine Standard-Seiten verbindet es dann gar nicht (wie bei Patch 0014). Die Seiten sehen aus wie die aus Patch 0014: feste Texte in der Sprache aus `ONEHUMANITY_COG_SPRACHE`, keine Adresse (die zeigt die Leiste), keine Basis-Adresse.
- **Nicht erreichbar** (Netz, abgewiesene Verbindung, alles Übrige): „Seite nicht erreichbar · Prüfe die Verbindung und versuche es noch einmal.“ mit dem Knopf „Erneut versuchen“; er lädt neu wie „Neu laden“ in Patch 0014.
- **TLS:** „Keine sichere Verbindung · Das Zertifikat der Website ist nicht gültig. …“ mit „Erneut versuchen“. Eine Ausnahme für das Zertifikat gibt es nicht.
- **Was WebKit nicht zeigen will** (Bereich `WebKitPolicyError`: Download, Typ, der sich nicht zeigen lässt, gesperrter Port, Inhaltsfilter; dazu ein unbekanntes Schema): Die Seite davor bleibt stehen, mit ihrem Zustand. So verhält sich auch WebKit ohne cogs Handler. Gibt es noch keine Seite (eine Kachel öffnet direkt einen Download), steht dort „Lässt sich hier nicht öffnen · Downloads und Dateien dieser Art kann das System noch nicht öffnen.“ ohne Knopf; erneut versuchen hilft da nicht.
- **Abbruch** (die Adresse wechselt gerade) und Medien, die WebKit selbst zeigt: nichts, wie bei cog.
- **Log:** jeder Fehler wie bei cog als „<Adresse> Page load error (Bereich Code): Meldung“ (darauf prüft `test_a2.py`), bei TLS „<Adresse> TLS error (0xFlags)“. Danach, was cog daraus macht: „Ladefehler: eigene Seite mit Erneut versuchen“ bzw. „… ohne Knopf“, „Ladefehler TLS: eigene Seite …“, und wenn die Seite bleibt „<Ziel> Seite bleibt (Patch 0015)“. Nach dem Knopf „Neu laden nach Ladefehler (Patch 0014)“.

**Daemon:** Ein Link in einer PDF der Ansicht wird vom Inhaltsfilter gesperrt; das Ziel öffnet der Kern daneben (`core._on_ansicht_url`). Bisher sah er es erst an cogs Fehlerseite, die unter dem Ziel festgeschrieben wurde („<Ziel> Loading...“). Jetzt bleibt die PDF stehen, und der Kern liest das Ziel aus der Zeile „<Ziel> Seite bleibt (Patch 0015)“ (`tiles.parse_bleibt_line`), nur bei Ansichten (`tiles.meldet_nicht_gezeigte`); geprüft wie jede Adresse und mit derselben Grenze von 4 Links je Minute. In allen anderen Kacheln zählt die Zeile nicht: Die Seite hat sich nicht geändert. Mit Debians cog gilt weiter der alte Weg.

**Gemessen in der VM (Bereich und Code von WebKit 2.48.3):** abgewiesene Verbindung `g-io-error-quark 39` („Connection refused“, also nicht `WebKitNetworkError`), Download `WebKitPolicyError 102`, `mailto:` `WebKitPolicyError 101`, vom Inhaltsfilter gesperrt ebenfalls `WebKitPolicyError` (die App bleibt stehen), selbst signiertes Zertifikat TLS-Flags `0x3` (unbekannte Stelle, falscher Name).

**Geprüft am 9.12. (Test-VM, `+onehumanity15`):** `tests/vm/test_ladefehler.py`, 57 von 57: nicht erreichbar mit „Erneut versuchen“ (deutsch und englisch; der Testserver startet, Enter lädt die Testseite unter derselben Adresse), TLS mit einem Wegwerf-Zertifikat (keine Anfrage kommt beim Server an), Download als erste Seite („Lässt sich hier nicht öffnen“), Download und `mailto:` aus einer Seite heraus (die Seite bleibt). Dazu `test_a2.py` 72 von 72 (eine gesperrte Navigation lässt die App stehen), `test_ansicht.py` 44 von 44 (der Link einer PDF öffnet wieder eine Web-Kachel), `test_absturz.py` 60 von 60. Bilder: `artifacts/ladefehler-nicht-erreichbar.png`, `ladefehler-nicht-erreichbar-en.png`, `ladefehler-tls.png`, `ladefehler-download.png`. Wie bei Patch 0014 fehlt im Bild der Fokusrahmen um den Knopf; Enter wirkt. Nicht geprüft: echtes Netz (DNS-Fehler, Zeitüberschreitung), Ladefehler von System-Kacheln und Seiten des Daemons (dafür müsste der Daemon nicht erreichbar sein), eine App-Kachel mit einer erlaubten Domain, die nicht erreichbar ist (läuft in `test_a2.py` mit, ohne Bild).

Gesamtlauf aller VM-Tests mit `+onehumanity15` (9.12.): 70 von 70 grün, 2096 Prüfungen.

**Grenze (bis 11.12.):** Ein Klick auf einen Download tat sichtbar nichts. Herunterladen ging nur über das Kontextmenü (seit Patch 0017, siehe „Kontextmenü“). Seit Patch 0019 geht ein Download nach einem Klick in die Seite (siehe „Downloads der Seite nach einem Klick“).

## Zurück und Vor (Patch 0016, 9.12.2026)

**Problem:** Was die Suche öffnet oder der Store, ersetzt die Kachel davor; sie geht wie ein Browser-Tab (seit 6.12.). Zurück gab es nur in der Seite (Alt+← in cog), über ihren Anfang hinaus nicht: Wer im Store „Öffnen“ drückte und die App nicht mochte, musste den Store neu öffnen und neu suchen (PLAN.md 3n).

**Kern:** Jede Kachel hat den Verlauf ihres Feldes (`verlauf.py`, reine Funktionen, höchstens 20 Schritte zurück). Ersetzt eine neue Kachel eine alte (Suche, „Öffnen“ und „Auf GitHub“ im Store, Datei auf eine Ansicht), bekommt sie deren Verlauf und die alte als letzten Schritt. Ein Schritt ist, was sich wieder öffnen lässt: bei Web-Kacheln die letzte Adresse, bei Apps die Kennung, bei Ansichten Ordner, Name und Typ der Datei, beim Store sein Suchtext. Programme nie: Zurück schlösse sie, ungespeicherte Arbeit wäre weg. Zurück öffnet den Schritt neu, im selben Feld und mit denselben Prüfungen wie beim ersten Mal; die Kachel davor geht. Lässt sich ein Schritt nicht mehr öffnen (Adresse gesperrt, App entfernt, Datei weg), fällt er weg, und der nächste kommt dran. Ist das Ziel schon woanders offen (App, System-Kachel, dieselbe Datei), kommt jene Kachel nach vorn. Der Verlauf liegt nur im Speicher des Daemons und geht mit der Kachel.

**Patch:** Zurück soll zuerst in der Seite wirken, wie im Browser. Ob das geht, weiß nur cog. Der Patch ändert nur das Wayland-Modul (`platform/wayland/cog-platform-wl.c`):
- **Kanal:** Der Daemon gibt cog das Leseende einer Pipe (`ONEHUMANITY_COG_NAV_FD`, wie die Leiste in Patch 0006). cog nimmt es nur, wenn es ≥ 3 und eine FIFO ist, setzt `FD_CLOEXEC` (WebKits Prozesse erben es nicht) und liest nicht blockierend Befehle aus je einem Byte: `z` (zurück), `v` (vor); alles andere verwirft es. Bei EOF oder Fehler schließt es den Kanal.
- **Meldungen auf stderr**, nur mit Kanal: „Verlauf zurueck=0|1 vor=0|1 (Patch 0016)“ gleich nach dem Start und bei jeder Änderung (Signal `changed` der Back-Forward-Liste und `load-changed`, höchstens eine Zeile je Durchlauf der Hauptschleife). „Anfang des Verlaufs (Patch 0016)“ bzw. „Ende des Verlaufs (Patch 0016)“, wenn Zurück bzw. Vor in der Seite nicht geht; dann öffnet der Daemon den Schritt des Feldes (`tiles.parse_nav_line`, `core._on_nav`). Die Zeilen kommen vom Wayland-Modul, also mit dem Präfix `Cog-Wayland-Message:`.
- **Tasten:** Alt+← / Alt+→ (die hatte cog schon; neu ist die Meldung am Anfang bzw. Ende) und die Maustasten Zurück / Vor (`BTN_SIDE`/`BTN_BACK`, `BTN_EXTRA`/`BTN_FORWARD`) beim Drücken. Den Klick bekommt die Seite dann nicht; ein offenes Popup schließt cog vorher.
- Den Kanal bekommt nur cog ab `+onehumanity16` (`tiles.VERLAUF_AB`, `core.verlauf_cog`); ältere Pakete kennen ihn nicht. Ohne Kanal bleibt es bei cogs Verhalten: Alt+← nur in der Seite.

**Daemon und Oberfläche:** `kachel.zurueck` / `kachel.vor` (`docs/api.md`) schicken das Byte, wenn cog den Kanal hat und seinen Verlauf schon gemeldet hat; sonst (älteres cog, cog startet gerade) öffnen sie gleich den Schritt des Feldes. Die Leiste zeigt am aktiven Fenster „←“, wenn Zurück geht (`zurueck` im Zustand der Kachel); seit 11.12. nur, wenn man das Element `adresse` einschaltet (Standard aus, PLAN.md 3u). Sonst stehen ← und → in der Kopfleiste jedes Fensters (unten, „Kopfleiste“). Sway bindet Wischen mit drei Fingern nach rechts / links an `kachel.zurueck` / `kachel.vor` (`bindgesture`, ab Sway 1.8; Debian 13 hat 1.10.1, mit `apt-cache policy sway` in der Bau-VM nachgesehen). Store: „Öffnen“ und „Auf GitHub“ öffnen im Feld des Stores (`feld=store`), mit Shift daneben.

**Geprüft am 9.12. (Test-VM, `+onehumanity16`):** `tests/vm/test_verlauf.py`, 37 von 37: Die Suche ersetzt A durch B, Alt+← am Anfang der Seite bringt A ins selbe Feld (cog meldet „Anfang des Verlaufs“), Alt+→ wieder B; eine Seite mit Link ersetzt B (über die Suche), ein Klick führt in derselben Kachel weiter, Alt+← bleibt dann in der Seite (cog meldet „Verlauf zurueck=0 vor=1“), erst das nächste geht ins Feld zu B; Maustasten Zurück und Vor (`BTN_SIDE`, `BTN_EXTRA` über den virtuellen Zeiger der Tests); `kachel.zurueck`/`kachel.vor` über `onectl`; Sways Konfiguration hat beide Gesten, ohne Fehler im Log. Dazu `test_a5.py` 36 von 36 (Store) und der Gesamtlauf mit `+onehumanity16`: 75 von 75 VM-Tests grün, 2390 Prüfungen. Bilder: `artifacts/verlauf-1-b-kann-zurueck.png`, `verlauf-2-a-wieder-da.png`.

**Grenzen:** Zurück zu einer Web-Kachel lädt ihre letzte Adresse neu: Formulare, Scrollstand und der Verlauf in der Seite davor sind weg (die ersetzte Kachel läuft nicht weiter, das spart Speicher). Der Store kommt mit seinem Suchtext wieder, nicht mit dem Reiter „Installiert“ oder einer offenen Detailansicht. Echtes Wischen ist nicht geprüft (die Test-VM hat kein Touchpad), nur die Bindung in Sways Konfiguration.

## Kontextmenü (Patch 0017, 10.12.2026)

**Wunsch (10.12.):** ein Rechtsklickmenü, um Bilder und Dateien herunterzuladen oder Text zu kopieren, sehr einfach gehalten (PLAN.md 3t).

**Befund (WPE 2.48.3, Quelle und Test-VM):** WPE zeigt zu einem Rechtsklick nie ein Menü. `WebContextMenuProxyWPE::show` und `showContextMenuWithItems` sind leer, das Signal `context-menu` kommt nie. `WebPageProxy::showContextMenu` setzt aber `m_waitingForContextMenuToShow`, und zurück setzt es nur `useContextMenuItems`, das in WPE nie läuft. Solange es gesetzt ist, verwirft WebKit jeden Mausklick der Kachel (`processNextQueuedMouseEvent`). Folge, auch auf main und auf Geräten bis `+onehumanity16`: Nach einem Rechtsklick auf eine Seite, die `contextmenu` nicht selbst abfängt, nimmt die Kachel keinen Mausklick mehr an, nur noch die Tastatur. In der Test-VM nachgestellt: Linksklick kommt an, Rechtsklick kommt an, die Linksklicks danach nicht mehr. Leiste und Dateien rufen in ihren Rechtsklickmenüs `preventDefault` auf; dann fragt WebKit gar nicht nach einem Menü, und nichts hängt. In WebKit main ist das behoben (WPE hat dort ein echtes `showContextMenuWithItems`).

**Patch** (nur das Wayland-Modul, `0017-kontextmenue.patch`):
- **Rechte Taste:** cog behält sie über der Seite; Drücken und Loslassen gehen nie an WebKit. Stattdessen zeichnet cog am Zeiger ein kleines Menü (`xdg_popup` mit Grab, cairo in einen shm-Puffer, feste Texte, deutsch oder englisch nach `ONEHUMANITY_COG_SPRACHE`) mit höchstens drei Einträgen, nur wo sie passen. Passt keiner, kommt kein Menü.
- **„Kopieren“**, wenn Text markiert ist. Das fragt cog WebKit (`webkit_web_view_can_execute_editing_command`): Unselect (eine Auswahl oder ein Cursor in einem Feld) und Copy (eine Auswahl, nicht in Passwortfeldern) müssen beide gehen. Copy allein reicht nicht: WebKit 2.48 hält es auch für möglich, wenn nach einem Klick ins Leere nur der unsichtbare Cursor im Text steht (`Editor::canCopy`; in der Test-VM gesehen). Kopiert wird über Patch 0005 in die gemeinsame Zwischenablage.
- **„Bild herunterladen“** auf einem Bild, **„Link herunterladen“** auf einem Link: was zuletzt unter dem Zeiger lag (`mouse-target-changed`; WebKit meldet es nach einer Bewegung, wenn es sich ändert). Nach einer neuen Seite gilt es erst wieder, wenn sich der Zeiger bewegt hat; sonst böte das Menü Bild oder Link der Seite davor an. Nur mit http(s)-Adresse und nur, wenn der Daemon einen Ordner nennt (`ONEHUMANITY_COG_DOWNLOADS`, absolut, ein echter Ordner).
- **Bedienung:** Maus (Drücken und Loslassen auf demselben Eintrag), Pfeiltasten oder Tab und Enter, Esc. Ein Klick daneben schließt das Menü (die Seite bekommt ihn nicht, den nächsten schon), ebenso das Mausrad, ein Fokuswechsel (`popup_done`) und eine neue Seite. Kein Menü in einer Ebene (Leiste) und ohne xdg-shell.
- **`ONEHUMANITY_COG_RECHTSKLICK=seite`:** Die Seite bekommt die rechte Taste wie bisher, für eigene Rechtsklickmenüs. Damit WebKit dort nie nach einem Menü fragt, setzt cog ein Skript in eigener Welt („onehumanity-os“, alle Frames, `document-start`; die Seite sieht es nicht), das bei jedem `contextmenu` `preventDefault` aufruft. Für alle Seiten taugt dieser Weg nicht: In das leere erste Dokument einer Webview kommen keine Skripte (`shouldInjectUserScriptsInInitialEmptyDocument`), und ein Rechtsklick dorthin hängte die Maus wieder.
- **Downloads:** `webkit_web_view_download_uri`, Ziel im genannten Ordner. Den Namen schlägt die Website vor; er gilt als nicht vertrauenswürdig: gültiges UTF-8 in NFC, ohne `/` und `\`, ohne Steuer-, Format- und Trennzeichen (wie `dateien.pruefe_name`), ohne Punkt und Leerzeichen am Anfang, höchstens 200 Byte (die Endung bleibt), sonst „Download“. Gibt es den Namen schon, oder WebKits Zwischendatei `Name.wkdownload` (in die WebKit beim Laden schreibt; eine vorhandene Datei dieses Namens ersetzt es und legt sie als `Name.wkdownload~` daneben, mit dem cog davor in der Test-VM gesehen): „Name (2).png“ bis „(99)“. Nie überschreiben: Das Ziel legt WebKit mit `O_EXCL` an. Unter 64 MiB freiem Platz bricht cog ab (vorher mit der angekündigten Länge, beim Laden höchstens einmal je Sekunde gemessen).
- **Downloads der Seite:** Was eine Seite selbst anstößt (Anhang, `<a download>`), lehnt cog ab (`download-started` der Netzwerk-Sitzung). Ohne Ziel von cog legte WebKit solche Downloads laut seiner Quelle (`webkitDownloadDecideDestination`) unbemerkt in `HOME` ab, im Profil der Kachel auf tmpfs. Seit Patch 0019 nach einem Klick in die Seite erlaubt (siehe „Downloads der Seite nach einem Klick“).
- **Meldungen auf stderr** (Wayland-Modul, jeweils mit „(Patch 0017)“): „Kontextmenue: kopieren,bild,link“ bzw. „Kontextmenue: leer“, „Kontextmenue zu: <Grund>“, „Kontextmenue ausgefuehrt: <Eintrag>“, „Download gestartet: bild|link“, „Download fertig: <Name> (<n> Byte)“, „Download fehlgeschlagen: <Domäne> <Code>“, „Download abgebrochen: <Grund>“, „Download der Seite abgelehnt“.

**Daemon:** Den Ordner bekommt nur eine Web-Kachel und nur ein cog ab `+onehumanity17` (`tiles.DOWNLOADS_AB`): den Eingang von `~/Dateien` (`dateien.eingang_pfad`; ist er kein echter Ordner, gibt es keine Downloads). Apps nicht: Ein Download ginge am Inhaltsfilter der App vorbei (`docs/security.md`); seit Patch 0019 bekommen Apps den Ordner nur für Downloads der Seite aus `blob:` und `data:` (siehe „Downloads der Seite nach einem Klick“). `ONEHUMANITY_COG_RECHTSKLICK=seite` bekommen nur die Leiste (`core._start_shell`) und die Dateien-Kachel (`core._proc_starten`). Auf „Download fertig“ lädt die Dateien-Kachel neu (`dateien.extern_geaendert`); ins Journal kommt „Download in den Eingang: tile-<id>, <n> Byte“, ohne den Namen.

**Geprüft am 10.12. (Test-VM, `+onehumanity17`):** `tests/vm/test_kontextmenue.py` (74 Prüfungen, alle grün):
- Die Seite bekommt keinen Rechtsklick; ihre Linksklicks danach kommen an.
- Ohne Markierung (nur der Cursor nach einem Klick ins Leere) kein Menü. Markierter Text: „Kopieren“; eingefügt kommt er an (Umlaute, €, CJK). „Kopieren“ auch auf dem Bild, solange Text markiert ist.
- „Bild herunterladen“ legt die Datei mit denselben Bytes im Eingang ab (Rechte `600`, Besitzer `one`), beim zweiten Mal als „kontext (2).png“. Liegt dort schon „kontext (3).png.wkdownload“, wird es „kontext (4).png“, und jene Datei bleibt, wie sie war.
- „Link herunterladen“: Der Name der Website (`../`, U+202E, Punkt am Anfang) kommt bereinigt als `boese_nib.exe` an; nichts landet außerhalb des Eingangs.
- Esc, Pfeil und Enter, ein Klick daneben.
- Neue Seite (F5, F4) unter dem stehenden Zeiger: kein Bild der Seite davor; nach einer Bewegung wieder „Bild herunterladen“, auch wenn WebKit dasselbe Bild nicht noch einmal meldet.
- Ein Download, den die Seite selbst anstößt: abgelehnt, keine Datei, nirgends; die Seite bleibt. Der Daemon meldet jeden Download.

Bilder: `artifacts/kontextmenue-kopieren.png`, `kontextmenue-bild.png`. Gesamtlauf aller 78 VM-Tests mit `+onehumanity17` (noch ohne die Prüfung auf `Name.wkdownload`): 2457 Prüfungen, 2 rot in `test_g1`, und die kamen vom breiteren Dock (PLAN.md 3t, „Zurück immer da“), nicht von cog.

**Grenzen:**
- Seiten bekommen keinen Rechtsklick mehr (außer Leiste und Dateien): Eigene Rechtsklickmenüs von Web-Apps und Spiele mit der rechten Taste gehen nicht. Vorher ging das nur auf Seiten, die den Rechtsklick selbst abfingen; auf allen anderen hängte er die Maus der Kachel.
- Nur „Kopieren“ für markierten Text; kein „Einfügen“ (dafür Strg+V), kein „Link öffnen“, kein „Bild kopieren“.
- Was unter dem Zeiger liegt, kennt cog aus der letzten Mausbewegung. Ändert eine Seite ihren Inhalt unter dem stehenden Zeiger, ohne neue Seite, bietet das Menü an, was vorher dort lag. Nach einer neuen Seite fehlen Bild und Link, bis sich der Zeiger bewegt.
- Nur http(s): Bilder aus `data:` oder `blob:` lassen sich über das Menü nicht herunterladen (Downloads der Seite aus `blob:` und `data:` gehen seit Patch 0019 nach einem Klick).
- Keine Anzeige während des Ladens und keine Erfolgsmeldung; die Dateien-Kachel zeigt die Datei, sobald sie fertig ist. Laut WebKit-Quelle liegen während des Ladens eine leere Datei mit dem Namen und `Name.wkdownload` im Eingang.
- An der Datei steht, woher sie kam: WebKit setzt das erweiterte Attribut `user.xdg.origin.url` (in der Test-VM gesehen).
- Ein Rechtsklick in Leiste oder Dateien, bevor ihre Seite geladen ist (das leere erste Dokument), könnte die Maus dieser Webview hängen wie vorher: Dort wirkt das Skript noch nicht. Nicht nachgestellt; die Seiten laden in Bruchteilen einer Sekunde.

## Kopfleiste (Patch 0018, 11.12.2026)

**Wunsch (11.12.):** Fenster greifen und verschieben können, ohne Tastenkürzel; Zurück, Vor, Neu laden und die Adresse am Fenster selbst, aber erst, wenn man an die Oberkante zeigt. Adresse und „←“ unten in der Leiste waren auf einem 4K-Bildschirm zu weit weg, und man wusste nicht immer, zu welchem Fenster sie gehören (PLAN.md 3u).

**Patch** (nur das Wayland-Modul, `0018-kopfleiste.patch`):
- **Fläche:** eine Unterfläche (`wl_subsurface`, desynchron) oben auf dem Fenster der Kachel, 32 logische Pixel hoch, so breit wie das Fenster. cog zeichnet sie mit cairo in einen eigenen shm-Puffer (mit der Skalierung der Ausgabe). Sie ist kein Inhalt der Seite: Die Seite sieht sie nicht und kann sie weder zeichnen noch verdecken (eine Unterfläche liegt über der Fläche der Seite). Versteckt hängt kein Puffer daran; dann nimmt sie auch keine Eingaben an.
- **Erscheinen:** Ruht der Zeiger 180 ms in den obersten 6 px der Seite (auch gleich nach dem Eintreten), oder schickt der Daemon `K` (Griff der Ebene, siehe unten). Dann bleibt sie 1,3 s, solange der Zeiger nicht auf sie kommt, und geht 450 ms, nachdem er sie oder die Seite verlassen hat (bis `+onehumanity20` blieb sie stehen, wenn er von der Oberkante direkt aus der Kachel sprang, PLAN.md 3zc). Nicht in Fenstern unter 96 px Höhe oder 80 px Breite. Ändert sich die Größe des Fensters, geht sie. Beim Ziehen bleibt sie, bis das Fenster schmaler wird: cog setzt keine Fenstergeometrie, eine breitere Unterfläche zählte also zum Fenster.
- **Inhalt:** links ←, → und ↻ (je 28 × 24 px), rechts ×, in der Mitte die Domain der Seite (http und https, ohne „www.“, nur druckbares ASCII; WebKit gibt Hosts in Punycode), bei http blass „· unverschlüsselt“. System-Kacheln und Apps tragen statt einer Adresse ihren Namen (`ONEHUMANITY_COG_KOPF_NAME` vom Daemon; cog prüft ihn noch einmal: gültiges UTF-8, höchstens 80 Byte, keine Steuer-, Format- und Trennzeichen). Den Namen aber nur, solange die Seite nicht aus dem Netz kommt (nicht http(s), oder eine Seite des Daemons auf 127.0.0.1): Navigiert eine App zu einer Domain aus ihrem Manifest, steht dort deren Domain. Schmaler als 170 px nur ← und ×. ← und → sind blass, wenn es weder in der Seite noch im Feld weitergeht.
- **Knöpfe:** ← und → wie Alt+← und Alt+→ (Patch 0016: erst die Seite, dann das Feld), ↻ wie F5, × schließt die Kachel (über den Daemon). Die Seite bekommt keinen Klick auf die Leiste. Ein Druck auf die Leiste schließt ein offenes Kontextmenü (Patch 0017) und Auswahllisten.
- **Ziehen:** Druck auf die Fläche der Leiste (nicht auf einen Knopf) und 6 px Bewegung. cog meldet Beginn, Lage (höchstens alle 12 ms) und Ende in logischen Pixeln des Fensters, auch außerhalb (der Compositor schickt die Bewegungen bis zum Loslassen an die Fläche, auf der gedrückt wurde). Esc bricht ab. Doppelklick (innerhalb von 400 ms): die Kachel allein, wie Super+F.
- **Kanal:** Meldungen an den Daemon gehen über eine eigene Pipe (`ONEHUMANITY_COG_KOPF_FD`, das Schreibende). cog nimmt sie nur als FIFO, setzt `FD_CLOEXEC` und schreibt nicht blockierend und ohne SIGPIPE; ist der Daemon weg, schließt cog sie. Zeilen: „schliessen“, „voll“, „zug start“, „zug X Y“, „zug ende X Y“, „zug abbruch“. Kein Prozess von WebKit erbt die Pipe, eine Seite kann dort also nichts schreiben (anders als auf stderr). Vom Daemon kommen über die Pipe von Patch 0016 dazu `B`/`b` und `F`/`f` (Zurück bzw. Vor im Feld geht / geht nicht) und `K` (zeigen). Ohne gültige Pipe keine Leiste (Leiste der Shell, Suche, Debians Aufruf).
- **Meldungen auf stderr** (jeweils mit „(Patch 0018)“): „Kopfleiste an: name|domain|leer“ (was in der Mitte steht), „Kopfleiste aus“, „Kopfleiste: zurueck|vor|neu|schliessen|voll|zug|abbruch“.

**Daemon und Ebene:** Die Pipe bekommt jede Kachel mit dem Kanal von Patch 0016 (Web-Kacheln, Apps, System-Kacheln, Ansichten; keine Programme), nur von cog ab `+onehumanity18` (`tiles.KOPF_AB`, `core.kopf_cog`). Den Namen setzt `core._kopf_name` (`core.kopf_name`: ohne Steuer-, Format- und Trennzeichen, höchstens 80 Byte). `tiles.parse_kopf_line` nimmt nur diese Zeilen an (höchstens 64 Byte, ASCII). Beim Ziehen rechnet der Daemon die Lage in den Bildschirm um (Lage des Fensters plus Punkt), sucht das Feld darunter (`_feld_bei`, auch auf einem anderen Bildschirm) und lässt die Ebene Quelle und Ziel zeigen wie beim Alt+Ziehen (`"ziehen"` im Bild). Nach 30 s ohne Meldung vergisst er den Zug. Beim Loslassen legt er ab wie beim Alt+Ziehen (`_ablegen`: tauschen oder ins freie Feld). Gesperrt, hinter dem Vorhang und beim Beenden nimmt er nichts an. **Griff:** Die Ebene zeichnet im Abstand über jeder Kachel mit Kopfleiste eine kleine Pille (36 × 4 px, beim Zeigen 52 px) und nimmt dort den Zeiger an. Das gilt nur bei einem Abstand ab 8 px, nicht unter der offenen Suche, nicht beim Anpassen der Aufteilung und nicht beim Ablegen von Dateien. Ruht der Zeiger 0,15 s darauf, meldet sie das dem Daemon (alle 0,8 s wieder), und er schickt der Kachel `K`. Ein Klick gibt der Kachel dazu den Fokus; Ziehen am Griff verschiebt sie wie Alt+Ziehen. Für Kacheln oben am Bildschirm reicht es so, den Zeiger nach oben zu werfen.

**Geprüft am 11.12. (Test-VM, `+onehumanity18`):** `tests/vm/test_kopfleiste.py`, 25 von 25:
- Griff über beiden Kacheln.
- Die Kante zeigt die Leiste (dunkel, 32 px hoch, mit Domain); weiter unten geht sie, noch während der Zeiger da ist. Der Griff zeigt sie auch.
- ←, → und ↻ in der Seite (die Seite bekommt den Klick nicht), ← und → im Feld, nachdem die Suche die Kachel ersetzt hat.
- Ziehen tauscht die Kacheln, Esc lässt alles, wie es war. Doppelklick: allein und zurück.
- Ein Klick auf den Griff gibt der Kachel den Fokus, Ziehen am Griff tauscht. × schließt. Die Notizen zeigen ihren Namen.

Dazu `test_a2.py`, 75 von 75: Navigiert eine App zu einer Domain aus ihrem Manifest, zeigt die Leiste die Domain; bleibt die App (Navigation gesperrt), ihren Namen. Bilder: `artifacts/kopfleiste-1-kante.png` bis `kopfleiste-5-notizen.png`.

**Grenzen:**
- Solange sie steht, liegt die Leiste über den obersten 32 px der Seite; sie schiebt die Seite nicht weg. Was dort liegt, erreicht man, sobald sie weg ist.
- Eine Seite kann in ihrem Inhalt eine Leiste nachmalen, die immer steht, mit falscher Domain. Die echte erscheint nur beim Zeigen und liegt dann darüber. Ganz verhindern ließe sich das nur mit einer Leiste, die immer steht (32 px je Fenster).
- Nur mit Zeiger. Auf Berührung reagiert die Leiste nicht; eine Berührung dort geht an die Seite darunter. Nicht geprüft (die Test-VM hat keinen Touchscreen).
- Desktop-Programme (Flatpak) haben keine Kopfleiste: Sie laufen ohne cog.

## Downloads der Seite nach einem Klick (Patch 0019, 11.12.2026)

**Befund (PLAN.md 3v):** Seit Patch 0017 lehnte cog jeden Download ab, den eine Seite selbst anstößt. Speichern ging nur über das Kontextmenü, und das kennt nur Bilder und Links über http(s). Web-Apps speichern aber fast immer mit einem Export-Knopf: Sie bauen die Datei im Browser (`Blob`), setzen sie als `blob:`-Adresse in ein `<a download>` und klicken es selbst an. Das ging gar nicht.

**Patch** (nur das Wayland-Modul, `0019-downloads-nach-klick.patch`):
- **Nach einer Eingabe:** Ein Download der Seite geht weiter, wenn die letzte Eingabe in die Seite höchstens 5 s her ist: ein Klick (Drücken einer Maustaste), eine Berührung oder eine Taste, die WebKit bekommt. Nicht dazu zählen die Kopfleiste, das Kontextmenü, die Auswahlliste (`<select>`), Tasten, die cog selbst behält (etwa Alt+Pfeil), Zusatztasten (Umschalt, Strg, Alt, AltGr …) und Esc. 5 s sind die Dauer der „transienten Aktivierung“, nach der auch Chromium und Firefox Popups und Downloads erlauben. Ein Export, der erst rechnet (`await`, `toBlob`), geht damit noch.
- **Je Eingabe einer:** Der erste Download verbraucht die Eingabe; ein zweiter braucht einen neuen Klick. Zwei Klicks auf `<a download>` im selben Ereignis macht WebKit schon selbst zu einem (nur der letzte kommt an; in der Test-VM gesehen).
- **Nur `http(s)`, `blob:` und `data:`.** Mit `ONEHUMANITY_COG_DOWNLOADS_APP=1` (App-Kacheln) nur `blob:` und `data:`. Die gehen nicht übers Netz, also nicht am Inhaltsfilter der App vorbei. Das Menü bietet Apps weiterhin keinen Download an.
- Ziel, Name, Platz, nie überschreiben und die Meldung „Download fertig“ wie bei den Downloads aus dem Menü (siehe „Kontextmenü“).
- **Meldungen auf stderr:** „Download gestartet: seite http|https|blob|data (Patch 0019)“; abgelehnt erst der Grund „Download der Seite: ohne Klick|Schema|kein Ordner (Patch 0019)“, dann wie bisher „Download der Seite abgelehnt (Patch 0017)“.

**Daemon:** Web-Kacheln bekommen den Ordner wie seit Patch 0017. App-Kacheln bekommen ihn nur, wenn cog ab `+onehumanity19` läuft (`tiles.KLICK_DOWNLOADS_AB`, `core.klick_downloads_cog`), und immer mit `ONEHUMANITY_COG_DOWNLOADS_APP=1` (`WebviewProcess.downloads_app`). Älteres cog kennt die Variable nicht und böte der App im Menü Downloads am Inhaltsfilter vorbei an. Jeder Download landet im Journal wie bisher („Download in den Eingang: tile-<id>, <n> Byte“).

**Geprüft am 11.12. (Test-VM, `+onehumanity19`):** `tests/vm/test_dateiwahl.py` (Teil „Downloads“, echte Klicks und Tasten):
- Web-Kachel: Export-Knopf (`blob:`) nach Klick und nach der Leertaste auf dem Knopf: je eine Datei im Eingang mit denselben Bytes. Ohne Klick (die Seite lädt 1,5 s nach dem Laden herunter): abgelehnt, nichts Neues, die Zeile von Patch 0017 bleibt. Zwei Downloads nach einem Klick (der zweite 0,8 s später): nur der erste. Export 2 s nach dem Klick: geht; 7 s danach: abgelehnt. Anhang über http nach Klick: kommt mit dem Namen vom Server an. `data:` geht.
- App-Kachel: cog bekommt Ordner und `ONEHUMANITY_COG_DOWNLOADS_APP=1`. Export (`blob:`) nach Klick: geht. `<a download>` auf eine Datei im eigenen Paket (`oneapp:`): abgelehnt („Schema“). Rechtsklick auf einen https-Link: Menü leer, kein Download.
- Der Daemon meldet alle 7 Downloads.
Bilder: `artifacts/dateiwahl-5-export.png`, `dateiwahl-6-app.png`.

**Grenzen:**
- Ein Klick irgendwo in die Seite genügt, nicht nur auf einen Download-Link. Die Seite bestimmt Name und Inhalt der einen Datei, die sie dann bekommt (wie in jedem Browser).
- Keine Anzeige und keine Erfolgsmeldung (wie beim Menü): Die Datei steht im Eingang von Dateien.
- Ein Export, der länger als 5 s nach dem Klick rechnet, wird abgelehnt; die Seite erfährt das nur als abgebrochenen Download. Abhilfe für den Nutzer: noch einmal klicken, sobald die Seite fertig ist.
- Apps können nichts aus ihrem eigenen Paket (`oneapp:`) herunterladen lassen, nur, was sie selbst als `blob:` oder `data:` bauen.
- Berührung nicht geprüft (die Test-VM hat keinen Touchscreen).

## Leiste am oberen Rand (Patch 0020, 11.12.2026)

**Wunsch (PLAN.md 3v, Punkt 3):** Den Ort der Leiste in den Einstellungen wählen: links, rechts, oben, unten. Unten und oben zuerst; links und rechts brauchen eine eigene, senkrechte Leiste (siehe Grenzen).

**Patch** (nur das Wayland-Modul, `0020-leiste-rand.patch`): Mit `ONEHUMANITY_COG_LEISTE_RAND=oben` verankert cog die Ebene der Leiste (Patch 0006) oben statt unten, links und rechts wie bisher. Der Raum für Tipps (Patch 0009) liegt dann unter der Leiste, und die Eingabe-Region zählt von oben: die oberen 52 px, ausgeblendet der Streifen von 2 px am oberen Rand. Ohne die Variable oder mit „unten“ bleibt alles wie bisher; ein anderer Wert gilt als „unten“, mit Warnung im Log. Der Rand gilt ab dem Anlegen der Ebene, gewechselt wird mit einem Neustart der Leiste. Im Log der Leiste: „Leiste: Eingabe oben 52 px, versteckt 2 px“ (unten unverändert „Eingabe unten“).

**Daemon:** Einstellung `leiste.rand` (`unten`, `oben`; `leiste.RAENDER`, in `einstellungen.json`). Der Kern legt die Leiste nur oben hin, wenn sie es kann (`core._leiste_oben`): als Ebene nur mit cog ab `+onehumanity20` (`tiles.LEISTE_RAND_AB`, `core.leiste_oben_cog`), als Fenster (älteres cog ohne Ebene) immer, denn das Fenster legt er selbst hin. Oben beginnt die Fläche der Kacheln unter der Leiste (`_area`, `_griffe`), der Hinweis „Was ist neu?“ steht unter ihr (`_hinweis_platz`), und die Leiste startet mit `ONEHUMANITY_COG_LEISTE_RAND=oben` (`WebviewProcess.leiste_rand`). Ein Wechsel (`core.leiste_rand_setzen`) legt die Kacheln neu hin und startet die Leiste jeder Ausgabe neu. Ist die Leiste oben ausgeblendet, beginnen die Griffe der Kopfleiste (Ebene des Systems, im Abstand über den oberen Kacheln) erst unter ihrem Streifen, und solange sie geholt ist, fallen die Griffe der oberen Reihe weg: Beide liegen über den Fenstern am oberen Rand, und der Griff nähme der Leiste den Zeiger (in der VM gesehen: ein Griff stand über der geholten Leiste). `GET /api/state` meldet `outputs[].leiste_oben`.

**Seite:** `body.oben` (aus `outputs[].leiste_oben`) spiegelt die Leiste: die schwebende mit 10 px Luft zum oberen Rand, die breite mit dem feinen Strich unten, ausgeblendet gleitet sie nach oben weg. Einstellungen › Leiste zeigt die Zeile „Position“ (Unten, Oben) nur, wenn es geht (`leiste.rand_moeglich`); die Vorschau in Einstellungen › Darstellung zeigt die Leiste oben.

**Geprüft am 11.12. (Test-VM, `+onehumanity20`):** `tests/vm/test_leiste_oben.py` 38/38:
- Wechsel nach oben: Die Leiste startet neu, mit `ONEHUMANITY_COG_LEISTE_RAND=oben` in ihrer Umgebung und „Eingabe oben“ im Log; die Kachel liegt unter ihr und reicht bis unten. Ebenso „Volle Breite“ oben.
- Klicks in die Leiste oben (Rechtsklick auf das Bild des Desktops, „Hälften“ im Menü); ein Klick in den Raum unter ihr trifft die Kachel; ruht der Zeiger auf dem Griff zwischen Leiste und Kachel, zeigt cog die Kopfleiste.
- Ausgeblendet: Die Kachel hat die ganze Höhe; am oberen Rand entlang kommt die Leiste nicht, ruht der Zeiger dort, kommt sie; über der geholten Leiste liegt kein Griff; Super+Enter und Esc.
- Neustart des Daemons: Die Leiste startet gleich oben, eine neue Kachel liegt darunter. Zurück nach unten wie vorher.
- Mit diesem cog weiter grün: `test_leiste_ebene` 30/30, `test_ausblenden` 35/35, `test_leiste_halten` 23/23, `test_leiste_ansicht` 24/24, `test_leiste_farben` 13/13, `test_kopfleiste` 25/25, `test_hinweis` 20/20.

Bilder: `artifacts/leiste-oben-1.png` bis `leiste-oben-5-wieder-unten.png`.

**Grenzen:**
- Links und rechts kamen am 14.12. dazu (Patch 0021, siehe „Leiste links und rechts“).
- Oben liegt die Leiste dort, wo man den Zeiger hinwirft, um die Kopfleiste eines Fensters der oberen Reihe zu holen: Der Griff liegt dann zwischen Leiste und Fenster (12 px), nicht mehr am Rand.
- Ausgeblendet nimmt der Streifen von 2 px am oberen Rand den Kacheln dort Zeiger und Klicks weg, wie unten.
- Wechsel nur mit Neustart der Leiste: Sie ist dabei kurz weg (in der Test-VM nach 0,3 s wieder zu sehen, grob über Bildschirmfotos gemessen, in beide Richtungen).

## Leiste links und rechts (Patch 0021, 14.12.2026)

**Wunsch (PLAN.md 3v, Punkt 3):** Ort der Leiste wählbar: links, rechts, oben, unten. Oben kam am 11.12. (Patch 0020, oben); links und rechts brauchen eine senkrechte Leiste. Umgesetzt in PLAN.md 3zd.

**Patch** (nur das Wayland-Modul, `0021-leiste-seite.patch`): Mit `ONEHUMANITY_COG_LEISTE_RAND=links` oder `rechts` verankert cog die Ebene der Leiste (Patch 0006) an diesem Rand und oben und unten: eine Spalte, so hoch wie die Ausgabe und so breit wie `ONEHUMANITY_COG_START_WIDTH` (höchstens 1024 px). Die Eingabe-Region (Patch 0009) ist die Spalte der Leiste am Rand, ausgeblendet der Streifen von 2 px. Neuer Befehl auf der Pipe des Daemons: `r<x>,<y>,<b>,<h>;` nimmt ein Rechteck der Fläche zur Eingabe dazu, solange die Leiste Eingaben annimmt, `r;` nimmt es weg. Die Zeichen bis `;` sind keine Befehle (die Ziffern wären sonst Befehle für die Tastatur); ein ungültiges Rechteck oder mehr als 40 Zeichen bleiben mit Warnung unbeachtet; endet die Pipe, fällt das Rechteck weg. Im Log: „Leiste als Ebene auf HEADLESS-1, 504 px breit“ und „Leiste: Eingabe links 64 px, versteckt 2 px“. Unten und oben bleibt alles wie bisher.

**Warum eine breite Seite:** Menüs (Aufteilungen, Ein/Aus) und Texte (Fehler, Aufteilung anpassen) passen nicht in eine Spalte von 64 px. Unten stehen sie im Raum über der Leiste (Patch 0009), der Klicks durchlässt. Senkrecht ist dieser Raum 440 px breit und liegt neben der Leiste, zur Mitte hin. Ließe er nur Klicks durch, ginge auch der Klick auf ein Menü an die Kachel darunter. Deshalb nimmt er nur das Rechteck an, das die Seite meldet. So bleibt die Leiste eine Seite, ohne eigene Fenster für Menüs.

**Daemon:** Einstellung `leiste.rand` auch `links` und `rechts` (`leiste.RAENDER`, `leiste.SENKRECHT`). Der Kern legt die Leiste nur dorthin, wenn sie eine Ebene mit Raum ist (`leiste_plus`) und ihr cog mindestens `+onehumanity22` hat (`tiles.LEISTE_SEITE_AB`, `core.leiste_seite_cog`). Sonst bleibt sie unten, gespeichert wird die Wahl trotzdem (`core._leiste_rand`). Links beginnt die Fläche der Kacheln rechts neben der Leiste (`_area`, 64 px, `core.LEISTE_BREITE`), rechts endet sie davor; die Kacheln haben die ganze Höhe. Die Seite der Leiste ist 504 px breit (`_seiten_breite`: Leiste und `SEITEN_RAUM` 440) und so hoch wie die Ausgabe (Startgröße, Eingabe „64,2“). Die Griffe der Kopfleiste und der Hinweis „Was ist neu?“ richten sich nach der Fläche. `leiste.raum` (nur die Seite der Leiste und `onectl`) prüft das Rechteck (`leiste.pruefe_raum`), merkt es sich und schickt `r…;` an cog (`leiste.cog_raum`). Solange es da ist, liegt die Leiste über den Fenstern (Ebene „top“, wie für einen Tipp), sonst stünde das Menü unter den Kacheln. Gesperrt und in der Einrichtung schickt er `r;`. `GET /api/state` meldet `outputs[].leiste_rand`.

**Seite:** `body.seite` mit `links` oder `rechts` (aus `outputs[].leiste_rand`) stellt die Elemente untereinander. Die Bilder der Desktops sind 40 px breit und so hoch, wie das Seitenverhältnis der Fläche sagt (`miniMass`, 20 bis 40 px). Die Domain des aktiven Fensters steht senkrecht (`writing-mode`), Uhr und Datum stehen in zwei Zeilen, die Gruppen als Spalten. Menüs öffnen neben ihrem Knopf, zur Mitte hin: Aufteilungen mittig zum Bild des Desktops, Ein/Aus auf der Höhe des Knopfs mit „Ausschalten“ am weitesten weg. Texte stehen mittig neben der Leiste (`#seitenfeld`). Die Seite meldet ein Rechteck um alles Offene, bis an die Leiste. Ohne das nähme die Lücke von 8 px auf dem Weg ins Menü kurz der Kachel darunter den Zeiger. Sie meldet nach dem Zeichnen gebündelt und 350 ms später noch einmal (Animationen); gesperrt meldet sie nichts. Ausgeblendet gleitet sie zur Seite weg. Einstellungen › Leiste zeigt in „Position“ auch Links und Rechts, wenn es geht. Senkrecht heißen die Orte der Elemente dann Oben, Mitte, Unten, die Pfeile zeigen hoch und runter, und die Form „Volle Breite“ heißt „Volle Höhe“. Die Vorschau in Einstellungen › Darstellung zeigt die Leiste an der Seite.

**Patch 0022 (`0022-zeiger-eintritt.patch`, `+onehumanity23`): Lage des Zeigers beim Eintreten.** Gefunden mit dem Test dieser Leiste. cog gab WebKit die Lage des Zeigers nur mit Bewegungen, beim Eintreten (`wl_pointer.enter`) nicht. Ein Klick gleich an der Stelle, an der der Zeiger in die Seite kam, ging an die Stelle der letzten Bewegung. Das passiert ohne Bewegung dazwischen: beim letzten Schritt einer schnellen Bewegung oder beim Sprung eines Zeigegeräts mit absoluter Lage. In der Test-VM mit `+onehumanity22`:
- Der Zeiger kam aus einer Kachel zurück ins offene Menü der Aufteilungen, Klick auf „Hälften“: Gewählt wurde nichts, auch die Kachel bekam keinen Klick. WebKit kannte als letzte Lage die knapp außerhalb der Seite, so meldet Patch 0004 das Verlassen.
- Ein Klick oben in einer Kachel gleich beim Eintreten kam unten an, wo der Zeiger sie zuletzt verlassen hatte (dreimal von drei).

Das betrifft jede Seite, nicht nur die Leiste. Jetzt schickt cog beim Eintreten eine Bewegung an diese Stelle, wie danach bei jeder Bewegung. Das gilt nur für die Ansicht selbst, wie beim Verlassen; Kontextmenü (Patch 0017) und Kopfleiste (Patch 0018) behalten ihre eigene Behandlung.

**Geprüft am 14.12. (Test-VM, headless 1280 × 800, `+onehumanity23`):** `tests/vm/test_leiste_seite.py` 58 von 58:
- Wechsel nach links und rechts: Die Leiste startet neu, mit dem Rand in ihrer Umgebung und „Eingabe links“ bzw. „rechts“ im Log. Die Kachel liegt daneben und reicht über die ganze Höhe.
- Klicks in den Raum neben der Leiste treffen die Kachel, auch unterhalb der offenen Auswahl der Aufteilungen.
- Klick gleich beim Eintreten (Patch 0022): Aus der Leiste in die Kachel trifft er die Stelle (oben, nicht die letzte Lage unten). Aus der Kachel zurück in die Auswahl der Aufteilungen wählt er „Hälften“.
- Aufteilung anpassen links und rechts (Super+R): „Speichern“ steht im Raum neben der Leiste, „Abbrechen“ lässt sich klicken.
- Ein/Aus links und rechts: Das Menü steht daneben auf der Höhe des Knopfs, „Ausschalten“ am weitesten weg; ein zweiter Klick auf den Knopf schließt es (gedrückt wird kein Eintrag).
- „+“ aus der Leiste links auf die rechte Hälfte der Kachel gezogen: Hälften, die Kachel links, die Suche rechts; Esc: wieder Voll.
- Form „Volle Höhe“: die Leiste von oben bis unten, die Kachel bleibt daneben.
- Ausgeblendet rechts: Die Kachel hat die ganze Breite. Ruht der Zeiger am Rand, kommt die Leiste nach einer Pause (0,4 bis 2 s), geht er weg, geht sie wieder. Super+Enter holt sie, Esc schickt sie weg.
- Neustart des Daemons: Die Leiste startet gleich rechts. Zurück nach unten wie vorher.
- Nur im Bild: Einstellungen › Leiste und › Darstellung bei der Leiste rechts (Position, Orte Oben, Mitte, Unten, Pfeile hoch und runter, „Datum unter der Uhr“, Vorschau mit der Leiste an der Seite).

Mit `+onehumanity22` scheiterte genau der Klick auf „Hälften“ nach dem Weg über die Kachel (47 von 48); das führte zu Patch 0022. Mit `+onehumanity23` außerdem grün, zusammen 871 Prüfungen: `cog_paket`, `klick`, `kopfleiste`, `leiste_oben`, `leiste_ebene`, `ausblenden`, `leiste_halten`, `leiste_ansicht`, `leiste_farben`, `leiste_geraete`, `g1`, `a2`, `a5`, `design`, `f3`, `programme3`, `kontextmenue`, `teilen`, `dateiwahl`, `bereit`, `markieren`, `ziehen`, `skalierung`, `oben_unten`, `neue_fenster`. Sie liefen vor den neuen Texten der Einstellungen. Danach liefen auf dem jetzigen Stand noch einmal, 171 von 171: `leiste_oben` und `g1`, die Einstellungen › Leiste öffnen, dazu `ausblenden`, `leiste_farben` und `aufteilung`.

Bilder: `artifacts/leiste-seite-*.png` (13, von `1-links` bis `8-wieder-unten`, dazu `energie-links` und `energie-rechts`).

**Grenzen:**
- Nur als Ebene mit Raum und mit unserem cog ab `+onehumanity22`; sonst bleibt die Leiste unten.
- Der Raum neben der Leiste ist 440 px breit; breitere Menüs brechen um (die Auswahl der Aufteilungen höchstens 420 px).
- Ausgeblendet nimmt der Streifen von 2 px am Rand den Kacheln dort den Zeiger, wie unten und oben.
- Wechsel nur mit Neustart der Leiste; sie ist dabei kurz weg.

## Sprache der Seiten (Patch 0023, 21.12.2026)

**Befund (PLAN.md 3zh, Durchsicht der Bilder):** Auf einem deutschen System kamen Websites englisch, ebenso CryptPad (die mitgelieferten Apps Dokument, Tabelle, Präsentation und Aufgaben) und die Leiste der PDF-Ansicht („of 1“, „Page Width“). WebKit nimmt die Sprache für `Accept-Language`, `navigator.language` und die Vorgabe von `Intl` aus der Locale des Prozesses; das Gerät hat nur `C.UTF-8`. In der Test-VM mit `+onehumanity23` (Probe mit einer eigenen Seite des Testservers, `/sprache.html`): `Accept-Language: en-US`, `navigator.language` `en-US`, `Intl` `en-US`, obwohl die Oberfläche deutsch war.

**Patch:** cog setzt beim Start `webkit_web_context_set_preferred_languages` aus `ONEHUMANITY_COG_SPRACHE` (dieselbe Variable wie bei den eigenen Seiten aus Patch 0014 und 0015; der Daemon setzt nur „de“ oder „en“): „en“ ergibt `en-GB`, `en`, sonst `de-DE`, `de`, `en`. Ohne die Variable (cog ohne den Daemon) bleibt es, wie WebKit es macht. Eine Kachel behält die Sprache ihres Starts, neue Kacheln nehmen die neue (wie die Seiten aus Patch 0014).

**Geprüft am 21.12. (Test-VM, `+onehumanity24`):**
- Probe `/sprache.html`, Deutsch: `Accept-Language: de-DE,de;q=0.90,en;q=0.80`, `navigator.language` `de-DE`, `Intl` `de-DE`. Nach dem Wechsel auf Englisch in einer neuen Kachel: `en-GB,en;q=0.90`, `en-GB`, `en-GB`.
- Bilder: CryptPad deutsch („Teilen“, „Zugriff“, „Zu erledigen“, Titel „Dokument - Mo., 21. Dezember 2026“, Rechtschreibung „Deutsch – Deutschland“), die PDF-Ansicht „von 1“ und „Seitenbreite“. Nur Hinweise, die OnlyOffice in CryptPad selbst nicht übersetzt („Multipage view“), bleiben englisch.
- 8 VM-Tests grün, 405 Prüfungen: `cog_paket`, `ansicht`, `g2`, `absturz`, `ladefehler`, `kopfleiste`, `klick`, `dateiwahl`.

**Grenzen:** Texte, die WebKit selbst mitbringt (der Knopf eines Dateifelds, „Choose File“), bleiben englisch: WPE hat keine Übersetzungen. Websites erfahren die Sprache des Systems (siehe `docs/security.md`, Punkt 39).

## Adressen ohne Ladevorgang (Patch 0024, 21.12.2026)

**Befund (PLAN.md 3zj, Anzeige-VM):** Nach dem Neustart des Geräts kamen zwei CryptPad-Präsentationen leer zurück, CryptPad legte jedes Mal ein neues Dokument mit dem heutigen Datum an. In `zuletzt.json` stand nur `https://cryptpad.fr/presentation/`: Das Dokument steht im `#`-Teil, und den setzt CryptPad erst nach dem Laden, ohne neu zu laden. Solche Änderungen (`history.pushState` und `replaceState`, ein neuer `#`-Teil, Zurück und Vor darin) meldete cog nicht. Ebenso betroffen: Dokument, Tabelle, Aufgaben, Excalidraw (`#room=…`), Videos, die YouTube in der Seite wechselt, und jeder Favorit solcher Seiten.

**Patch:** cog hört auf `notify::uri` der Ansicht und meldet jede neue Adresse über die Pipe der Kopfleiste (Patch 0018, `ONEHUMANITY_COG_KOPF_FD`; nur cog schreibt dort, kein Prozess von WebKit erbt sie) als Zeile `adresse <URI>`. Gesammelt: höchstens eine je 300 ms, die letzte (eine Karte, die ihre Lage bei jedem Verschieben in den `#`-Teil schreibt, ergibt so höchstens drei Zeilen je Sekunde). Nur druckbares ASCII, höchstens 2048 Byte (`urlcheck.MAX_URL_LEN`), sonst nichts; eine Zeile bleibt unter `PIPE_BUF` und kommt in einem Stück an. Während eines Ladevorgangs bis zum Festschreiben meldet cog nichts: Die Adresse ist dort nur vorläufig (angefordertes Ziel, Weiterleitung, ein Download), und die festgeschriebene steht ohnehin in „Loading…“ auf stderr. Kehrt die Adresse nach einem Fehler vor dem Festschreiben zurück, prüft cog sie beim Ende des Ladevorgangs noch einmal. Ohne Pipe (keine Kopfleiste) meldet cog nichts.

**Daemon:** `tiles.parse_adresse_line` (genau `adresse ` und 1–2048 Zeichen von `!` bis `~`), der Leser der Pipe nimmt Zeilen bis `tiles.ADRESSE_ZEILE` (2056 Byte; Meldungen der Kopfleiste weiter höchstens 64). Der Kern nimmt sie nur von Web- und App-Kacheln (`on_adresse` = `core._on_url`, geprüft wie jede Navigation: `urlcheck`, in Apps nur Adressen dieser App). Ansichten melden ihre Ziele an `_on_ansicht_url`, ihr `#`-Teil (die Seite einer PDF) ist keins; System-Kacheln melden nichts.

## Ziehen und Ablegen (Patch 0025, 22.12.2026)

**Befund (gemeldet 22.12.):** Ziehen und Ablegen ging in keiner Seite. WPE WebKit ist ohne `ENABLE_DRAG_SUPPORT` gebaut (wie bei Patch 0011): Ziehen auf einem Bild, einem Verweis, einem Element mit `draggable` oder einer Auswahl löst nur Maus-Ereignisse aus, nie `dragstart` oder `drop`. Seiten, die es brauchen (Listen umsortieren, Dateien hochladen, Bilder und Text in Editoren ziehen), gingen nicht, ebenso Ziehen von einer Kachel in eine andere und aus Dateien in eine Website. Probe am 22.12. in der Test-VM: `DataTransfer` und `DragEvent` lassen sich bauen und mit Dateien darin abschicken, `caretRangeFromPoint` gibt es; ein echtes Ziehen mit der Maus ergab nur `mousedown`, `mousemove` und `mouseup`.

**Patch (cog):**
- In der Seite: Mit `ONEHUMANITY_COG_ZIEHEN=1` bildet ein Skript in der Welt `onehumanity-os` (alle Frames, für die Seite unsichtbar) die Ereignisse nach wie ein Browser. Es beginnt ab 3 px Bewegung bei Auswahl und Elementen, ab 5 px bei Bildern und Verweisen. `dragstart` trägt die Daten, die ein Browser mitgibt: Text und HTML der Auswahl, Adresse und HTML von Bild und Verweis. Dann folgen `drag`, `dragenter`, `dragover`, `dragleave`, `drop` und `dragend`. Esc bricht ab. Danach bekommt die Seite kein `mouseup` und keinen `click`, ein gezogener Verweis öffnet sich also nicht. Text legt es in Textfelder und bearbeitbaren Inhalt an der Stelle unter dem Zeiger (`execCommand("insertText")`, mit Rückgängig); eine Auswahl im selben Feld wird verschoben.
- Ein zweites Skript in der Welt der Seite gibt `DataTransfer` dabei `dropEffect`, `effectAllowed` und „Files“ in `types`, wie ein Browser sie setzt. `dragend` an der Quelle sagt mit `dropEffect`, ob abgelegt wurde.
- Patch 0011 gibt dafür die Stelle in Textfeldern her (`__ohFeldStelle`) und markiert nicht, wo gezogen wird.
- Zeiger: Beim Ziehen zeigt cog einen eigenen Zeiger mit einer Marke (Text, Link, Bild), weiß mit „+“, wenn das Ziel es nimmt (mit cairo gezeichnet, 150 × 44 logische Pixel).

**Über die Kachel hinaus:** Das Skript meldet sich über die Nachricht „ohZiehen“ (nur in seiner Welt; die Antwort ist ein Long-Poll „lausche“). cog spricht mit dem Daemon über ein eigenes Socket-Paar (`ONEHUMANITY_COG_ZIEHEN_FD`, geprüft mit `getsockopt(SO_TYPE)`, close-on-exec), Zeilen aus druckbarem ASCII:
- cog als Quelle: `start ART [TYP=BASE64 …]`, sobald der Zeiger die Ansicht zum ersten Mal verlässt, und nur, wenn die Seite Daten mitgab (ART: auswahl, bild, link, element; TYP: text/plain, text/uri-list, text/html; zusammen höchstens 1 MiB Base64). Dann `lage X Y` (höchstens alle 12 ms), `drinnen` (wieder über der eigenen Ansicht), `ende X Y` (losgelassen draußen; cog wartet bis 4 s auf `fertig`), `abbruch` (Esc) oder `vorbei` (in der eigenen Seite abgelegt).
- cog als Ziel: `ueber-antwort N 0|1` und `gefallen N 0|1`.
- Daemon an die Quelle: `ziel 0|1` (das Ziel darunter nimmt es: Zeiger mit „+“) und `fertig 0|1`.
- Daemon an das Ziel: `ueber N X Y TYPEN` (die Seite sieht `dragenter` und `dragover` mit leeren Daten, nur den Typen; `Files:<MIME>` für eine Datei), `weg` und `fallen N X Y [TYP=BASE64 …] [datei=BASE64 …]`.
- Koordinaten sind logische Pixel der Ansicht (die Größe des Systems ist eine Skalierung der Ausgabe, also CSS-Pixel). Zeilen vom Daemon höchstens 2 MiB, wartende Befehle für die Seite höchstens 2200 KiB, höchstens 100 Dateien je Ablegen.
- Dateien: Der Daemon legt eine Datei aus Dateien in den Upload-Ordner der Kachel (derselbe wie für die Dateiauswahl, `ONEHUMANITY_COG_ZIEHEN_DIR`, nur er ist in der Sandbox lesbar) und schickt ihren Pfad. cog nimmt nur Pfade darin (kanonisch, reguläre Datei) und gibt sie der Seite über ein Dateifeld der eigenen Welt, das es selbst mit genau diesen Dateien beantwortet (`webkit_web_view_call_async_javascript_function`, Patch 0001 lässt diese eine Auswahl dann aus). Die Seite bekommt `File`-Objekte in `dataTransfer.files`, wie beim Ablegen im Browser.

**Daemon:**
- `ziehen.py`: Zeilen prüfen und bauen, fremde Daten bereinigen. Text ohne NUL. Adressen nur `http:` und `https:` (relative gegen die Adresse der Quelle, ohne Steuerzeichen). HTML über eine Liste erlaubter Elemente und Attribute: Skripte, Stile, iframes, SVG, Medien und Eingabefelder fallen mit Inhalt weg, andere Elemente außerhalb der Liste nur als Hülle (ihr Text bleibt); Ereignis-Attribute, Stile und `javascript:` fallen immer weg.
- `tiles.py`: Kanal je Web- und App-Kachel mit unserem cog ab `+onehumanity26` (`ZIEHEN_AB`). Nicht blockierend; ein Leser, ein Sender mit Schlange (höchstens 512 Zeilen, jede höchstens 2 s, sonst ist der Kanal zu). Endet cog, erfährt es der Kern.
- Kern (`_on_ziehen`): Ziel ist die sichtbare Web- oder App-Kachel unter dem Zeiger; nie die Quelle, nichts unter der offenen Suche, nichts, solange gesperrt oder eingerichtet wird. Notizen nimmt Text (an der Schreibmarke, höchstens 100 000 Byte). Die Ebene hebt das Ziel hervor (Ring wie der Fokusrahmen), sobald die Seite es nimmt; nach dem Ablegen hat es den Fokus. Wie im Browser bekommt eine Seite, die zur letzten Lage schon nein gesagt hat, beim Loslassen kein `fallen` (nur `weg`) und sieht die Daten nie; steht ihre Antwort noch aus, entscheidet sie beim Loslassen selbst. Antwortet eine Seite nicht, gilt nach 3,5 s „nicht abgelegt“.
- Dateien aus Dateien (`datei.ziehen`, `datei.ablegen`, `ablegen.ziel` mit Seiten als Ziel): Über einer Website fragt der Kern ihre Seite (`ueber` mit dem Typ der Datei) und hebt sie erst hervor, wenn sie die Datei nimmt. Beim Loslassen kommt die Datei nur in ihren Upload-Ordner, wenn sie nicht schon nein gesagt hat.

**Geprüft am 22.12. (Test-VM, `+onehumanity26`):** `tests/vm/test_ziehen_seiten.py` mit der Probe-Seite `/ziehen.html`, 32 von 32:
- In der Seite: Element auf die Ablage (`dropEffect` copy im `dragend`), ein Bild bringt seine Adresse, markierter Text ins Feld.
- Über Kacheln: Element auf die Ablage der anderen Seite, beim Halten ein Ring um das Ziel, danach hat es den Fokus; markierter Text in ihr Feld; HTML kommt bereinigt an (keine Skripte, Stile, Ereignis-Attribute, kein `javascript:`, Adressen absolut); ein Verweis bringt seine Adresse und öffnet sich nicht; auf eine Stelle, die nichts nimmt, passiert nichts (`dropEffect` none), und die Seite sieht dort nur die Typen, nie die Daten; Esc beim Halten nimmt den Ring weg, nichts wird abgelegt, die Ablage bekommt `dragleave`.
- Markierter Text auf Notizen steht danach in der gespeicherten Notiz.
- Aus Dateien in die Ablage einer Website: eine Textdatei (Name, Größe, Typ und Inhalt) und ein Bild (Prüfsumme); beim Halten ein Ring um die Website, danach hat sie den Fokus; auf eine Stelle, die nichts nimmt, nichts: Die Website sieht die Datei nie, und sie kommt nicht in ihren Upload-Ordner.
- Bilder: `artifacts/ziehen-1-ueber-der-anderen-seite.png`, `artifacts/ziehen-2-notizen.png`, `artifacts/ziehen-3-datei-ueber-website.png`.
- Was sich für das Markieren ändert (Patch 0011, `tests/vm/test_markieren.py` angepasst, 15 von 15): Ein Druck in einer Auswahl oder auf einem Verweis zieht sie, wie im Browser (`dragstart` mit ihrem Text, kein `mouseup`, die Auswahl bleibt); ein Klick in die Auswahl hebt sie auf. Neu markieren kann man außerhalb der Auswahl.
- Unverändert grün: `test_klick` 7, `test_ablegen` 14, `test_dateien_ziehen` 10, `test_dateiwahl` 151, `test_zwischenablage` 26, `test_ziehen` 22 (Alt+Ziehen), `test_kontextmenue` 74, `test_kopfleiste` 27.

**Grenzen:**
- Ziehen aus Desktop-Programmen und in sie nicht, ebenso aus Dateien mehrere Dateien auf einmal und aus einer Seite in Dateien.
- Eingefügter Text kommt wie getippt: Seiten sehen `inputType` „insertText“, nicht „insertFromDrop“.
- Beim letzten `dragover` vor dem Ablegen sieht die Zielseite schon die echten Daten (beim Ziehen darüber nur die Typen), wenn sie vorher ja gesagt hat oder ihre Antwort noch aussteht. Nimmt sie dort doch nicht an, bekommt sie kein `drop`; eine Datei liegt dann schon in ihrem Upload-Ordner (bis die Kachel endet).
- Zwischen Kacheln HTML nur bereinigt (kein Stil, keine Klassen).
- Wie im Browser beginnt kein Ziehen, wenn die Seite `mousedown` oder `dragstart` verhindert.

## Seltener „Seite beendet“: Speicher und Medien (10.12.2026, ohne Patch)

**Befund (PLAN.md 3o):** Die eigene Seite „Seite beendet“ (Patch 0014) kam in der Anzeige-VM oft, aus zwei Gründen:
- **Speicher voll:** Ohne Auslagerung beendete der Kernel Seitenprozesse (4 GB, 4K mit 150 %, sieben bis acht Fenster; WebKit rendert dort in Software).
- **Video oder Ton:** Debian liefert WPE ohne GStreamer-Plugins. Wollte eine Seite ein `<video>`- oder `<audio>`-Element abspielen, fand WebKit `appsink` und den Tonausgang `autoaudiosink` nicht und stürzte ab (im Log der Kachel: „GStreamer element autoaudiosink not found“, danach `GLib-GObject-CRITICAL`).

**Behoben:**
- Auslagerung in komprimierten Arbeitsspeicher (zram, `systemd-zram-generator`, nie auf die Platte; `docs/security.md`, Punkt 36).
- Fehlt `libgstautodetect.so` (`gstreamer1.0-plugins-good`), startet jede Webview mit `--enable-media=false` und `--enable-mediasource=false` (`tiles.medien_argumente`). `<video>` und `<audio>` sind für Seiten dann unbekannte Elemente: Sie zeigen nichts, `play()` fehlt. Web Audio und Sprachausgabe bleiben an, ohne Plugins stumm. Kommen die Plugins dazu, gelten wieder die Medien von WebKit.

**Geprüft am 10.12. (Test-VM):** `tests/vm/test_medien.py` 17 von 17 (Video, Audio, Web Audio, Sprache: Die Seite läuft nach 8 s noch, kein „Seite beendet“); yalantis.com, das vorher jedes Mal abstürzte, läuft. `tests/vm/test_speicher.py` 14 von 14 (sechs Kacheln mit je 450 MiB, 945 MiB in zram, kein Seitenprozess beendet); Gegenprobe ohne zram: Der Kernel beendete einen Seitenprozess. Mit eingeschalteten Desktop-Programmen (sie bringen `gstreamer1.0-plugins-base` und `-good` mit, 105 Plugins, ohne Tonausgabe) startet cog mit Medien; dieselben Seiten und yalantis.com laufen, keine Seite beendet.


## Speicher und Bildrate in der VM (PLAN.md 3ze, 20.12.2026)

**Was Speicher kostet:** Jede Fläche ist eine eigene WebKit-Instanz: Leiste, Suche, Sperr-Seite und jede Kachel. Eine Instanz besteht aus cog, `WPEWebProcess`, `WPENetworkProcess` und zwei `bwrap`. Sie kostet 155–175 MiB PSS bei 1280 × 800 und 210–265 MiB in 4K mit 200 %. Ständig laufen nur noch Leiste und Suche; die Sperr-Seite läuft seit 3ze nur, solange gesperrt ist.

**Gemessen** mit `tests/vm/probe_bedarf.py`:
- Echte Sitzung auf tty1, VM mit 8 Kernen und 6 GB.
- Vier Fenster: Notizen, Einstellungen, Testseite A und Wikipedia „Debian“ mit animiertem Spendenbanner. Die letzten beiden sind als Hälften sichtbar.
- PSS ist die Summe über alle Prozesse.
- „Benutzt“ ist `MemTotal − MemAvailable`. Es schwankt zwischen zwei Läufen um bis zu 140 MiB, PSS um höchstens 6 MiB.

| | ohne Fenster | vier Fenster |
|---|---|---|
| 4K, 200 %, vorher | PSS 902 MiB (benutzt 1137) | PSS 2080 MiB (benutzt 2397) |
| 4K, 200 %, ohne Sperr-Seite | PSS 697–703 MiB (benutzt 917–1053) | PSS 1866–1870 MiB (benutzt 2168–2314) |
| Full HD, 100 %, ohne Sperr-Seite | PSS 630 MiB (benutzt 772) | PSS 1406–1408 MiB (benutzt 1631–1634) |

`test_m7` (1280 × 800, 4 GB, 4 Kerne, Größe auto), Oberfläche (PSS von `one`):

| Fenster | 6.12. | 20.12. |
|---|---|---|
| 0 | 564 MiB | 457 MiB |
| 1 | 710 MiB | 585 MiB |
| 4 | 1078 MiB | 928 MiB |

**CPU einer animierten Seite:** Das Spendenbanner auf Wikipedia, die Kachel hat den Fokus. Gemessen über 10–20 s mit `cpu.stat` der Kachel-cgroup; für Sway die Zeit aus `/proc`. 100 % ist ein Kern.

| VM (8 Kerne) | Kachel | Sway |
|---|---|---|
| Full HD, 75 Hz, vorher | 389–404 % | 23 % |
| Full HD, nur `max_render_time 1` | 176 % | 10 % |
| Full HD, `max_render_time 1` und 60 Hz (jetzt) | 150 % | 9 % |
| 4K, 200 %, 75 Hz, vorher | 401–413 % | 27–28 % |
| 4K, 200 %, jetzt | 392 % | 26 % |

- **Warum ohne Takt:** virtio-gpu meldet jeden Bildwechsel sofort als fertig. Sway zeichnete so oft es konnte, die Seiten zeichneten mit.
- **Was jetzt gilt:** Auf virtio-gpu setzt der Kern `max_render_time 1` (höchstens ein Bild je Bildwechsel) und wählt dieselbe Auflösung mit höchstens 60 Hz. QEMU bot 75 Hz an, im Vollbild die Rate des Mac-Bildschirms. Das steckt in `compositor_sway.py`, siehe `virtuelle_grafik` und `modus_hoechstens`.
- **4K:** Hier bringt es wenig, weil schon ein Bild so teuer ist. Die Kachel brauchte vorher nur 2–5 % mehr CPU, zeichnete also kaum mehr Bilder als jetzt.

**Wo die CPU hingeht:**
- Den größten Teil brauchen die Threads `llvmpipe-0` bis `-7` im `WPEWebProcess`: Mesa setzt dort die Ebenen der Seite auf der CPU zusammen. In 4K braucht jeder etwa 50 %.
- Dazu kommt der Compositor-Thread von WebKit mit 16 %.
- WPE 2.48 mit libwpe/fdo setzt in jedem Bild die ganze Fläche neu zusammen. Die Schalter `PropagateDamagingInformation` und `UnifyDamagedRegions` ändern daran nichts (gemessen).
- **Mehr oder weniger Threads** (`LP_NUM_THREADS`, Standard: so viele wie Kerne) ändern nur, wie viele Bilder entstehen. Eines kostet gleich viel. In 4K, Kachel/Sway:

| Threads | Kachel | Sway |
|---|---|---|
| 8 | 401 % | 27,8 % |
| 4 | 270 % | 21,9 % |
| 2 | 165 % | 13,7 % |
| 1 | 94 % | 7,8 % |

  Nimmt man für 8 Threads 60 Bilder/s an, sind das nach der Arbeit von Sway etwa 47, 30 und 17 Bilder/s. Ein Bild kostet dann 55–67 ms CPU.

**Ohne nennenswerte Wirkung:**
- `--doc-viewer`: PSS gleich.
- `LP_NUM_THREADS=0`: 47 Threads weniger, PSS gleich.
- `--web-mem-limit=150` für System-Seiten: 0–4 MiB weniger.
- `JSC_useJIT=false` für System-Seiten: 4–10 MiB weniger je Seite, zusammen etwa 30 MiB. Nicht übernommen.

**Mac als Wirt:** QEMU 11.1.4 mit HVF.
- **Speicher, den der Gast einmal benutzt hat, bekommt macOS nicht zurück.** Gast-Kernel und QEMU können einen Ballon mit „free page reporting“, doch er ändert nichts. In der Spalte MEM von `top` stand die VM nach dem Start bei 2890 MiB. Nachdem der Gast 1,5 GB belegt und freigegeben hatte, stand sie bei 4360 MiB, nach 45 s noch immer.
- Auf Dauer zahlt der Mac also die eingestellte Größe (`VM_MEM`) plus QEMU. Eine Test-VM mit 4 GB stand bei 5546 MiB, davon 5110 MiB komprimiert.
- **Keine 3D-Beschleunigung:** QEMU aus Homebrew kennt nur `virtio-gpu-pci`, kein `virtio-gpu-gl-pci`. Alles zeichnet die CPU: llvmpipe in WebKit, pixman in Sway.
