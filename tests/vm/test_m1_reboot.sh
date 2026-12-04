#!/usr/bin/env bash
# M1: Nach einem Neustart müssen Firewall und SSH-Härtung weiter gelten.
set -uo pipefail
echo "M1 – Neustart"
./vm/ssh.sh sudo systemctl reboot 2>/dev/null || true
sleep 5
TIMEOUT=300 ./vm/wait-ready.sh >/dev/null || { echo "  FEHLT VM nach Neustart erreichbar"; exit 1; }
echo "  OK    VM nach Neustart erreichbar"
exec ./tests/vm/test_m1_base.sh
