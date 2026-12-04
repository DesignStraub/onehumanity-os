#!/usr/bin/env bash
# Wartet, bis SSH antwortet und cloud-init fertig ist.
set -euo pipefail
TIMEOUT="${TIMEOUT:-600}"
start=$(date +%s)
until ./vm/ssh.sh true 2>/dev/null; do
  if [ $(( $(date +%s) - start )) -gt "$TIMEOUT" ]; then
    echo "FEHLER: SSH nach ${TIMEOUT}s nicht erreichbar. Siehe build/vm/serial.log" >&2
    exit 1
  fi
  sleep 3
done
echo "SSH erreichbar nach $(( $(date +%s) - start ))s. Warte auf cloud-init ..."
./vm/ssh.sh cloud-init status --wait >/dev/null || {
  ./vm/ssh.sh cloud-init status --long >&2 || true
  echo "FEHLER: cloud-init nicht sauber beendet." >&2
  exit 1
}
echo "VM bereit nach $(( $(date +%s) - start ))s."
