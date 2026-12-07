#!/usr/bin/env bash
# Erzeugt die cloud-init-Seed-ISO für ein Profil.
#   PROFIL=dev  (Standard) – mit admin + SSH-Schlüssel (lokal erzeugt) für Verwaltung und Tests
#   PROFIL=user            – ohne SSH, ohne admin; das Programm kommt als Paket im Seed mit
set -euo pipefail

PROFIL="${PROFIL:-dev}"
case "$PROFIL" in dev|user) ;; *) echo "PROFIL muss dev oder user sein" >&2; exit 2 ;; esac
OUT="${OUT:-build/vm}"
KEY="${OUT}/id_ed25519"
SEED_DIR="${OUT}/seed"

mkdir -p "$OUT"
chmod 700 "$OUT"

if [ "$PROFIL" = dev ] && [ ! -f "$KEY" ]; then
  ssh-keygen -q -t ed25519 -N '' -C 'onehumanity-os-vm-admin' -f "$KEY"
fi

rm -rf "$SEED_DIR"
mkdir -p "$SEED_DIR"

# Programmpaket (wie vm/deploy.sh, mit unserem cog aus vm/pakete.sh); VM-Tests nur im Profil dev.
PAK="$(./vm/pakete.sh)"
trap 'rm -rf "$PAK"' EXIT
EXTRA=()
[ "$PROFIL" = dev ] && EXTRA=(tests/vm)
[ ! -d schluessel ] || EXTRA+=(schluessel)       # öffentlicher Schlüssel für OS-Updates, sobald es ihn gibt (U4)
COPYFILE_DISABLE=1 tar --no-xattrs --exclude '__pycache__' --exclude '*.pyc' -czf "$SEED_DIR/paket.tar.gz" \
  VERSION starter onehumanity_os shell bin/onectl systemd startbild CHANGELOG.json vm/install.sh ${EXTRA[@]+"${EXTRA[@]}"} \
  -C "$PAK" pakete

# Vorlage füllen (nur Python, kein sed mit Sonderzeichen).
python3 -I - "$PROFIL" "$KEY.pub" "$SEED_DIR/paket.tar.gz" vm/cloud-init/user-data.in "$SEED_DIR/user-data" <<'PY'
import base64, sys
profil, pub, paket, src, dst = sys.argv[1:6]
out, keep = [], True
for line in open(src).read().splitlines():
    s = line.strip()
    if s.startswith("# >>> nur "):
        keep = s == "# >>> nur " + profil
        continue
    if s.startswith("# <<< nur "):
        keep = True
        continue
    if keep:
        out.append(line)
text = "\n".join(out) + "\n"
if profil == "dev":
    key = open(pub).read().strip()
    if not key.startswith("ssh-ed25519 ") or "\n" in key:
        sys.exit("unerwartetes Schlüsselformat")
    assert text.count("      - @SSH_PUBKEY@") == 1
    text = text.replace("      - @SSH_PUBKEY@", "      - " + key)
text = text.replace("@PAKET_B64@", base64.b64encode(open(paket, "rb").read()).decode())
text = text.replace('"@PROFIL@"', profil)
body = [l for l in text.splitlines() if not l.startswith("#")]
for marker in ("@PAKET_B64@", "@PROFIL@", "@SSH_PUBKEY@"):
    assert not any(marker in l for l in body), marker
open(dst, "w").write(text)
PY
rm -f "$SEED_DIR/paket.tar.gz"

# instance-id bleibt für eine Disk gleich. Eine neue ID ließe cloud-init beim nächsten
# Start alles erneut ausführen (u. a. neue SSH-Host-Schlüssel). vm-destroy löscht die Datei.
[ -f "${OUT}/instance-id" ] || printf 'onehumanity-os-%s\n' "$(date +%s)" > "${OUT}/instance-id"
printf 'instance-id: %s\nlocal-hostname: onehumanity\n' "$(cat "${OUT}/instance-id")" > "$SEED_DIR/meta-data"

rm -f "${OUT}/seed.iso"
hdiutil makehybrid -quiet -iso -joliet -default-volume-name cidata -o "${OUT}/seed.iso" "$SEED_DIR"
echo "OK: ${OUT}/seed.iso (Profil ${PROFIL}, user-data $(wc -c < "$SEED_DIR/user-data") Bytes)"
