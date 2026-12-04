#!/usr/bin/env bash
# SSH in die VM als "admin" mit dem lokal erzeugten Schlüssel. Argumente gehen an ssh.
set -euo pipefail
OUT="${OUT:-build/vm}"
SSH_PORT="${SSH_PORT:-2222}"
exec ssh -i "${OUT}/id_ed25519" -p "$SSH_PORT" \
  -o IdentitiesOnly=yes \
  -o UserKnownHostsFile="${OUT}/known_hosts" \
  -o StrictHostKeyChecking=accept-new \
  -o ConnectTimeout=5 -o BatchMode=yes -o LogLevel=ERROR \
  admin@127.0.0.1 "$@"
