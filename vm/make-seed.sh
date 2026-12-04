#!/usr/bin/env bash
# Erzeugt (falls nötig) den SSH-Schlüssel und die cloud-init-Seed-ISO.
set -euo pipefail

OUT="${OUT:-build/vm}"
KEY="${OUT}/id_ed25519"
SEED_DIR="${OUT}/seed"

mkdir -p "$OUT"
chmod 700 "$OUT"

if [ ! -f "$KEY" ]; then
  ssh-keygen -q -t ed25519 -N '' -C 'onehumanity-os-vm-admin' -f "$KEY"
fi

rm -rf "$SEED_DIR"
mkdir -p "$SEED_DIR"

# Den öffentlichen Schlüssel einsetzen (nur Python-Ersetzung, kein sed mit Sonderzeichen).
python3 -I - "$KEY.pub" vm/cloud-init/user-data.in "$SEED_DIR/user-data" <<'PY'
import sys
pub, src, dst = sys.argv[1:4]
key = open(pub).read().strip()
if not key.startswith("ssh-ed25519 ") or "\n" in key:
    sys.exit("unerwartetes Schlüsselformat")
text = open(src).read()
assert text.count("@SSH_PUBKEY@") == 2  # Kommentar + Eintrag
text = text.replace("      - @SSH_PUBKEY@", "      - " + key)
open(dst, "w").write(text)
PY

# instance-id bleibt für eine Disk gleich. Eine neue ID ließe cloud-init beim nächsten
# Start alles erneut ausführen (u. a. neue SSH-Host-Schlüssel). vm-destroy löscht die Datei.
[ -f "${OUT}/instance-id" ] || printf 'onehumanity-os-%s\n' "$(date +%s)" > "${OUT}/instance-id"
printf 'instance-id: %s\nlocal-hostname: onehumanity\n' "$(cat "${OUT}/instance-id")" > "$SEED_DIR/meta-data"

rm -f "${OUT}/seed.iso"
hdiutil makehybrid -quiet -iso -joliet -default-volume-name cidata -o "${OUT}/seed.iso" "$SEED_DIR"
echo "OK: ${OUT}/seed.iso"
