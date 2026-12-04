#!/usr/bin/env bash
# M1: Grundsystem der VM prüfen. Läuft auf dem Host, prüft per SSH.
set -uo pipefail
OUT="${OUT:-build/vm}"
SSH_PORT="${SSH_PORT:-2222}"
fail=0
ok()   { echo "  OK    $1"; }
bad()  { echo "  FEHLT $1"; fail=1; }
check() { local name="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$name"; else bad "$name"; fi; }
v() { ./vm/ssh.sh "$@"; }

echo "M1 – Grundsystem"

check "SSH mit Schlüssel als admin" v true

# Passwort-Login muss abgelehnt werden (Server bietet nur publickey an).
methods="$(ssh -p "$SSH_PORT" -o UserKnownHostsFile="${OUT}/known_hosts" -o StrictHostKeyChecking=yes \
  -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive \
  -o BatchMode=yes -o ConnectTimeout=5 admin@127.0.0.1 true 2>&1 || true)"
if echo "$methods" | grep -q 'Permission denied (publickey)'; then ok "Passwort-Login abgelehnt (nur publickey)"; else bad "Passwort-Login abgelehnt: $methods"; fi

root="$(ssh -i "${OUT}/id_ed25519" -p "$SSH_PORT" -o IdentitiesOnly=yes -o UserKnownHostsFile="${OUT}/known_hosts" \
  -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=5 root@127.0.0.1 true 2>&1 || true)"
if echo "$root" | grep -q 'Permission denied'; then ok "Root-Login abgelehnt"; else bad "Root-Login abgelehnt: $root"; fi

eff="$(v sudo sshd -T 2>/dev/null)"
for kv in "passwordauthentication no" "kbdinteractiveauthentication no" "permitrootlogin no"; do
  if echo "$eff" | grep -qx "$kv"; then ok "sshd: $kv"; else bad "sshd: $kv"; fi
done

check "nftables-Dienst aktiv" v systemctl is-active --quiet nftables
check "nftables-Dienst beim Start aktiviert" v systemctl is-enabled --quiet nftables
rules="$(v sudo nft list chain inet filter input 2>/dev/null)"
if echo "$rules" | grep -q 'policy drop'; then ok "Eingang: policy drop"; else bad "Eingang: policy drop"; fi

# Einzige eingehende Freigabe neben loopback/established: TCP 22.
if echo "$rules" | grep -qE 'tcp dport (22|ssh) accept' && ! echo "$rules" | grep -qE 'dport (8080|80|443)'; then
  ok "Nur SSH als eingehender Dienst freigegeben"
else
  bad "Nur SSH als eingehender Dienst freigegeben"
fi

# Lauschende Sockets außerhalb von loopback: nur sshd (22) und der DHCP-Client (UDP 68).
listen="$(v sudo ss -Hltnu 2>/dev/null | awk '{print $5}' | grep -vE '^(127\.|\[::1\]|::1)' | sort -u | tr '\n' ' ')"
extra="$(echo "$listen" | tr ' ' '\n' | grep -vE '(:22|%[a-z0-9]+:68)$' | grep -v '^$' || true)"
if [ -z "$extra" ]; then ok "Nur sshd und DHCP lauschen nach außen"; else bad "Unerwartete lauschende Sockets: $extra"; fi

# Benutzer der Oberfläche: existiert, ohne sudo, gesperrtes Passwort.
check "Benutzer raster existiert" v id raster
if v sudo -l -U raster 2>/dev/null | grep -q 'not allowed'; then ok "raster hat kein sudo"; else bad "raster hat kein sudo"; fi
if v sudo passwd -S raster 2>/dev/null | awk '{print $2}' | grep -qx L; then ok "raster: Passwort gesperrt"; else bad "raster: Passwort gesperrt"; fi

# QEMU lauscht auf dem Host nur auf 127.0.0.1.
hostl="$(lsof -nP -iTCP:"$SSH_PORT" -sTCP:LISTEN 2>/dev/null | awk 'NR>1{print $9}' | sort -u | tr '\n' ' ')"
if [ "$hostl" = "127.0.0.1:${SSH_PORT} " ]; then ok "Host: Weiterleitung nur auf 127.0.0.1"; else bad "Host: Weiterleitung nur auf 127.0.0.1 ($hostl)"; fi

echo "  INFO  Pakete installiert: $(v "dpkg -l | grep -c '^ii'")"
echo "  INFO  RAM belegt (MiB): $(v "free -m | awk '/^Mem:/{print \$3}'")"
echo "  INFO  Kernel: $(v uname -r)"

exit $fail
