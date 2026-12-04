# Umbenennung: Raster-OS → One Humanity OS (E0)

| Was | Alt | Neu |
|---|---|---|
| Produktname | Raster-OS | One Humanity OS |
| Technischer Name | raster | `onehumanity-os` |
| Python-Paket | `rasterd` | `onehumanity_os` (Python erlaubt keinen Bindestrich in Modulnamen) |
| CLI | `rasterctl` | `onectl` |
| Dienste | `raster-session`, `raster-headless` | `onehumanity-os-session`, `onehumanity-os-headless` |
| Journal-Name | `rasterd` | `onehumanity-os` (`journalctl -t onehumanity-os`) |
| Installationsort | `/usr/local/lib/raster` | `/usr/local/lib/onehumanity-os` |
| Laufzeit (tmpfs) | `/run/raster`, `rasterd.sock` | `/run/onehumanity-os`, `onehumanity-os.sock` |
| Zustand | `/var/lib/raster/workspaces` | `~/.local/state/onehumanity-os/workspaces` |
| Umgebungsvariablen | `RASTER_*` | `ONEHUMANITY_*` |
| Token-Header | `X-Raster-Token` | `X-OneHumanity-Token` |
| Benutzer der Oberfläche | `raster` | `one` |
| Hostname der VM | `raster` | `onehumanity` |

Die Migration läuft einmalig beim Start des Daemons (`onehumanity_os/state.py`). Sie verschiebt `*.json` aus `/var/lib/raster/workspaces` ins neue Verzeichnis, überschreibt nichts, übergeht Symlinks und entfernt das leere alte Verzeichnis. Getestet in `tests/unit/test_state.py` und `tests/vm/test_m6.py`.

Nicht geändert (wie vereinbart): Name des Repo-Ordners. Es gibt keinen Git-Remote.

## Verbleibende Treffer für "raster"/"Raster" und warum

| Stelle | Grund |
|---|---|
| `CLAUDE.md`, `README.md`, `PLAN.md`, `docs/api.md`, `tests/vm/test_m4.py` ("festen Raster", "Raster voll") | Das deutsche Wort "Raster" (Gitter der Felder), kein Name |
| `systemd/*.service`: `ONEHUMANITY_OLD_STATE_DIR=/var/lib/raster/workspaces`, `ReadWritePaths=-/var/lib/raster` | Quelle der einmaligen Migration. Kann entfallen, sobald kein Gerät mehr alten Zustand hat |
| `tests/vm/test_m6.py` (`/var/lib/raster/workspaces`) | Test der Migration |
| `docs/umbenennung.md` | Diese Tabelle |
