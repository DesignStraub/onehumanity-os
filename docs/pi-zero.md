# M8 – Raspberry Pi Zero W: Machbarkeit

Status: **nur recherchiert, nicht getestet.** Es gibt hier keine Hardware, und ARMv6 lässt sich unter QEMU/HVF nicht nachbilden. Es wurde nichts kompiliert.

## Ergebnis in einem Satz
Ein Vollbild mit einer Kachel ist wahrscheinlich machbar, aber knapp. Das volle One Humanity OS (Shell + mehrere Kacheln) passt nicht in 512 MB RAM.

## Geprüfte Fakten (Stand 2026-12-04)

| Frage | Ergebnis | Quelle |
|---|---|---|
| Läuft Debian 13 armhf auf dem Zero W? | **Nein.** Debian armhf setzt ARMv7 + VFPv3 voraus. Der Zero W hat ARMv6 (BCM2835). | Debian Installationshandbuch trixie/armhf, Kap. 2.1 |
| Gibt es ein passendes System? | Raspberry Pi OS (Raspbian) 32-bit ist für ARMv6 gebaut. Es gibt ein Trixie-basiertes 32-bit-Image. Damit verletzt der Zero W die Regel "Basis Debian 13" (es ist ein Debian-Derivat). | raspberrypi.com/software/operating-systems |
| `cog` für ARMv6? | Ja, als fertiges Paket: `cog_0.18.5-1_armhf.deb` im Raspbian-Pool. | `archive.raspbian.org/raspbian/pool/main/c/cog/` (am 2026-12-04 abgerufen) |
| WPE WebKit für ARMv6? | Ja: `wpewebkit 2.48.1-2+rpi1` im Raspbian-Pool (mit Raspbian-Anpassungen `+rpi1`). | `…/pool/main/w/wpewebkit/` |
| Sway für ARMv6? | Ja: `sway_1.10.1-2_armhf.deb` (dieselbe Version wie in der VM). | `…/pool/main/s/sway/` |
| Chromium für ARMv6? | Nicht als Ziel verfolgt. Raspberry Pi unterstützt Chromium auf dem Zero W/Pi 1 seit Jahren nicht mehr (unabhängig nicht erneut geprüft). Für dieses Projekt egal, weil wir `cog` nutzen. | – |

## Abschätzung RAM (aus den VM-Messwerten, arm64)

Gemessen in der VM (`artifacts/m7-messwerte.txt`, PSS des Benutzers `one`): beim MVP etwa 284 MiB nur mit Shell, etwa 429 MiB mit Shell und einer Kachel; heute (Stand G, mit Such-Webview und System-Ebene) etwa 440 MiB bzw. 578 MiB. Auf 32-bit ist der Bedarf etwas kleiner (kleinere Zeiger), aber nicht halb so groß. Der Zero W hat 512 MB, davon gehen GPU-Speicher und System ab.

Folgerung: Auf dem Zero W **keine eigene Shell-Webview**. Stattdessen genau eine Vollbild-Kachel (`cog` direkt unter Sway oder `cog -P drm` ohne Sway). Die Steuerung käme dann nur über Tasten (`onectl`) statt über die Shell.

## Weitere Risiken (ungetestet)
- **JavaScript langsam:** Der JIT von JavaScriptCore braucht ARMv7/Thumb-2. Auf ARMv6 läuft vermutlich nur der Interpreter (CLoop). Moderne Webseiten dürften sehr träge sein. Einfache Seiten (Uhr, Status, Dashboard) sind realistischer.
- **Grafik:** Sway mit `pixman` (Software) auf einem 1-GHz-Einkern-Prozessor. Bewegte Inhalte ruckeln vermutlich.
- **Sandbox:** `bubblewrap` braucht User-Namespaces im Raspberry-Pi-Kernel. Ob das aktiv ist, muss auf dem Gerät geprüft werden. Die Regel "nie `--no-sandbox`" bleibt bestehen. Fehlt die Sandbox, ist das ein Abbruchgrund.
- **Daemon:** Der Python-Code läuft auf Python 3.9+, also auch dort.

## Nächster Schritt (nur mit Hardware und deiner Zustimmung)
1. Raspberry Pi OS Lite 32-bit (Trixie) flashen, SSH-Schlüssel per Imager setzen.
2. Prüfen: `apt-cache policy cog sway libwpewebkit-2.0-1`, `unshare -U true` (User-Namespaces).
3. Pakete aus dem Repo installieren (kein Kompilieren). `cog -P wl` mit einer Kachel unter Sway starten, RAM mit `tests/vm/pss.py --user one` messen.
4. Bei mehr als ~350 MiB belegtem RAM oder fehlender Sandbox: abbrechen und dokumentieren.
