#!/usr/bin/env bash
# SSH in die VM als "admin" mit dem lokal erzeugten Schlüssel. Argumente gehen an ssh.
set -euo pipefail
OUT="${OUT:-build/vm}"
SSH_PORT="${SSH_PORT:-2222}"
# UserKnownHostsFile nimmt mehrere Dateien, durch Leerzeichen getrennt; darum steht der Pfad für ssh selbst in
# Anführungszeichen. Sonst zerfiel ein absoluter OUT mit Leerzeichen („Application Support“) in zwei Dateien, und ssh
# las und schrieb die erste, ~/Library/Application, samt veraltetem Schlüssel (10.12.2026, PLAN.md 3t).
exec ssh -i "${OUT}/id_ed25519" -p "$SSH_PORT" \
  -o IdentitiesOnly=yes \
  -o "UserKnownHostsFile=\"${OUT}/known_hosts\"" \
  -o StrictHostKeyChecking=accept-new \
  -o ConnectTimeout=5 -o BatchMode=yes -o LogLevel=ERROR \
  admin@127.0.0.1 "$@"
