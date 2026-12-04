#!/usr/bin/env bash
# Hält die VM an (erst sauber per SSH, sonst per Signal).
set -euo pipefail
OUT="${OUT:-build/vm}"
PIDFILE="${OUT}/qemu.pid"
[ -f "$PIDFILE" ] || { echo "VM läuft nicht."; exit 0; }
pid="$(cat "$PIDFILE")"
if kill -0 "$pid" 2>/dev/null; then
  ./vm/ssh.sh sudo systemctl poweroff 2>/dev/null || true
  for _ in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
  kill -0 "$pid" 2>/dev/null && kill "$pid" || true
fi
rm -f "$PIDFILE"
echo "VM angehalten."
