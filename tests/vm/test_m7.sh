#!/usr/bin/env bash
# M7: Sitzung auf tty1 aktivieren, VM neu starten, dann Autostart und Messwerte prüfen.
set -uo pipefail
# Letzten Zustand der Headless-Tests löschen (E3): die Sitzung soll leer starten (Startzeit-Messung), ohne Sperre (S5).
./vm/ssh.sh 'sudo systemctl stop onehumanity-os-headless; sudo rm -f /home/one/.local/state/onehumanity-os/zuletzt.json /home/one/.local/state/onehumanity-os/zuletzt-gescheitert.json /home/one/.local/state/onehumanity-os/start.json /home/one/.local/state/onehumanity-os/sperre.json /home/one/.local/state/onehumanity-os/sperre-bild; sudo systemctl enable onehumanity-os-session.service' </dev/null
./vm/ssh.sh sudo systemctl reboot </dev/null 2>/dev/null || true
sleep 5
TIMEOUT=300 ./vm/wait-ready.sh >/dev/null || { echo "  FEHLT VM nach Neustart erreichbar"; exit 1; }
exec ./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_m7.py </dev/null
