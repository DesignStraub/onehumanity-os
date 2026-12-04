#!/usr/bin/env bash
# E2: Profil user – frische VM ohne SSH. Läuft auf dem Host.
# Prüft von außen: kein SSH-Banner, keine Login-Aufforderung auf der seriellen Konsole,
# Selbsttest-Zeilen der VM (serielle Konsole), Bildschirmfoto per QMP.
set -uo pipefail
export OUT=build/vm-user SSH_PORT=2223 PROFIL=user VM_MEM="${VM_MEM:-2048}"
TIMEOUT="${TIMEOUT:-900}"
fails=0
ok()  { echo "  OK    $1"; }
bad() { echo "  FEHLT $1"; fails=$((fails+1)); }

echo "E2 – Profil user (frische VM, ohne SSH)"
# Immer frisch: alte Disk/Seed weg. Basis-Image und dessen Prüfung teilt sich das Profil mit dev.
[ -f build/vm/base.qcow2 ] || ./vm/fetch-image.sh >/dev/null
if [ -f "$OUT/qemu.pid" ] && kill -0 "$(cat "$OUT/qemu.pid")" 2>/dev/null; then kill "$(cat "$OUT/qemu.pid")"; sleep 2; fi
rm -rf "$OUT"; mkdir -p "$OUT"; chmod 700 "$OUT"
ln -s "../vm/$(readlink build/vm/base.qcow2)" "$OUT/base.qcow2"
./vm/make-seed.sh >/dev/null || { echo "  FEHLT Seed bauen"; exit 1; }
./vm/qemu-up.sh >/dev/null
wait_selftest() {  # $1 = Bezeichnung des Starts
  local start; start=$(date +%s)
  until grep -aq "ONEHUMANITY-SELBSTTEST ENDE" "$OUT/serial.log" 2>/dev/null; do
    if [ $(( $(date +%s) - start )) -gt "$TIMEOUT" ]; then bad "$1: Selbsttest nach ${TIMEOUT}s nicht fertig (siehe $OUT/serial.log)"; return 1; fi
    sleep 5
  done
  echo "  INFO  $1: Selbsttest fertig nach $(( $(date +%s) - start ))s"
}

check_boot() {  # $1 = Bezeichnung des Starts
  tr -d '\r' < "$OUT/serial.log" | grep -a "ONEHUMANITY-SELBSTTEST" | sed 's/^.*ONEHUMANITY-SELBSTTEST/  VM    /'
  grep -aq "ONEHUMANITY-SELBSTTEST ENDE profil=user ok=[0-9]* fehlt=0" "$OUT/serial.log" \
    && ok "$1: Selbsttest in der VM, alle Punkte OK (Profil user)" || bad "$1: Selbsttest in der VM"
  # SSH von außen: Weiterleitung existiert (wie dev), aber niemand antwortet.
  local banner
  banner=$(python3 -I - "$SSH_PORT" <<'PY'
import socket, sys
try:
    s = socket.create_connection(("127.0.0.1", int(sys.argv[1])), timeout=5)
    s.settimeout(8)
    print(s.recv(64).decode(errors="replace").strip() or "-")
except Exception as e:
    print("-" + type(e).__name__)
PY
)
  case "$banner" in SSH-*) bad "$1: kein SSH-Banner (bekam: $banner)";; *) ok "$1: kein SSH-Dienst von außen erreichbar (Antwort: '$banner')";; esac
}

# 1. Start: cloud-init installiert alles
wait_selftest "1. Start"
grep -aq "Cloud-init v.* finished" "$OUT/serial.log" && ok "cloud-init fertig" || bad "cloud-init fertig"
check_boot "1. Start"

# 2. Start: so sieht das Gerät im Alltag aus (QEMU beginnt serial.log neu)
python3 -I vm/qmp.py "$OUT/qmp.sock" powerdown || true
for _ in $(seq 1 90); do kill -0 "$(cat "$OUT/qemu.pid" 2>/dev/null)" 2>/dev/null || break; sleep 1; done
kill "$(cat "$OUT/qemu.pid" 2>/dev/null)" 2>/dev/null || true
sleep 2
./vm/qemu-up.sh >/dev/null
wait_selftest "2. Start"
check_boot "2. Start"
sleep 15
if tr -d '\r' < "$OUT/serial.log" | grep -aq "login: "; then bad "2. Start: keine Login-Aufforderung auf der seriellen Konsole"; else ok "2. Start: keine Login-Aufforderung auf der seriellen Konsole"; fi
mkdir -p artifacts
python3 -I vm/qmp.py "$OUT/qmp.sock" screendump "$PWD/artifacts/e2-user-profil.png" && ok "Bildschirmfoto artifacts/e2-user-profil.png" || bad "Bildschirmfoto per QMP"

python3 -I vm/qmp.py "$OUT/qmp.sock" powerdown || true
for _ in $(seq 1 60); do kill -0 "$(cat "$OUT/qemu.pid" 2>/dev/null)" 2>/dev/null || break; sleep 1; done
kill "$(cat "$OUT/qemu.pid" 2>/dev/null)" 2>/dev/null || true
echo "$fails Fehler"
exit $(( fails > 0 ))
