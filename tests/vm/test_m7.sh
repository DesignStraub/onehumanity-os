#!/usr/bin/env bash
# M7: Sitzung auf tty1 aktivieren, VM neu starten, dann Autostart und Messwerte prüfen.
set -uo pipefail
./vm/ssh.sh 'sudo systemctl stop raster-headless; sudo systemctl enable raster-session.service' </dev/null
./vm/ssh.sh sudo systemctl reboot </dev/null 2>/dev/null || true
sleep 5
TIMEOUT=300 ./vm/wait-ready.sh >/dev/null || { echo "  FEHLT VM nach Neustart erreichbar"; exit 1; }
exec ./vm/ssh.sh sudo python3 /usr/local/lib/raster-tests/test_m7.py </dev/null
