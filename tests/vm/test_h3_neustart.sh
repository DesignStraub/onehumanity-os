#!/usr/bin/env bash
# H3: echter Neustart. Vorher anmelden (Kachel bleibt offen), VM neu starten, danach: Speicher zu und unlesbar,
# Sitzung gesperrt, nach dem Entsperren weiter angemeldet (tests/vm/test_h3.py).
set -uo pipefail
echo "H3 – Neustart der VM"
T=/usr/local/lib/onehumanity-os-tests/test_h3.py
./vm/ssh.sh sudo python3 "$T" neustart-vorher || exit 1
./vm/ssh.sh sudo systemctl reboot 2>/dev/null || true
sleep 5
TIMEOUT=300 ./vm/wait-ready.sh >/dev/null || { echo "  FEHLT VM nach Neustart erreichbar"; exit 1; }
echo "  OK    VM nach Neustart erreichbar"
exec ./vm/ssh.sh sudo python3 "$T" neustart-nachher
