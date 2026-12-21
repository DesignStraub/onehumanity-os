#!/usr/bin/env bash
# Eigenes cog-Paket bauen (PLAN.md 3k, K1–K3). Alles in einer Wegwerf-VM (build/vm-bau, SSH 127.0.0.1:2225),
# nicht im Produkt und nicht in der Dev-VM:
#   - Quelle cog 0.18.5-1 aus forky (nur deb-src; trixie hat die Quelle nicht), apt prüft sie gegen den signierten
#     Index, dscverify die Signatur des Hochladers gegen den Debian-Schlüsselring.
#   - Bauabhängigkeiten nur aus trixie (Binärpakete aus forky sind in der Bau-VM gar nicht eingetragen).
#   - Patches aus cog/patches, Version siehe VERSION.
#
#   cog/bauen.sh vm                  Bau-VM anlegen bzw. starten (cloud-init: cog/bau-user-data.in)
#   cog/bauen.sh quelle              Quelle frisch holen, prüfen, entpacken
#   cog/bauen.sh bauen [ohne-patch]  Bauabhängigkeiten, Patches, Version, dpkg-buildpackage
#   cog/bauen.sh holen               gebaute Pakete nach build/cog/
#   cog/bauen.sh summe               Prüfsumme des gebauten Pakets nach cog/paket.sha256: genau dieses Paket
#                                    kommt dann aufs Gerät (vm/pakete.sh, vm/install.sh; PLAN.md 3k K5)
#   cog/bauen.sh aus                 Bau-VM anhalten
#   cog/bauen.sh weg                 Bau-VM anhalten und löschen (Image und Schlüssel der Dev-VM bleiben)
# Aufruf aus einem Checkout oder Worktree; die VM-Dateien liegen immer in build/ des Haupt-Checkouts.
set -euo pipefail

QUELLE="0.18.5-1"
VERSION="0.18.5-1+onehumanity25"
HIER="$(cd "$(dirname "$0")" && pwd)"            # cog/ dieses Checkouts: Vorlage und Patches
HAUPT="$(cd "$HIER" && git worktree list --porcelain | sed -n '1s/^worktree //p')"
[ -d "$HAUPT/build/vm" ] || { echo "Haupt-Checkout mit build/vm nicht gefunden" >&2; exit 1; }
cd "$HAUPT"                                       # kurze relative Pfade: der QMP-Socket darf 104 Zeichen haben
export OUT="${OUT:-build/vm-bau}" SSH_PORT="${SSH_PORT:-2225}"
ZIEL="build/cog"

vm() {
  mkdir -p "$OUT" && chmod 700 "$OUT"
  # Dasselbe geprüfte Basis-Image wie die Dev-VM (vm/fetch-image.sh: cloud.debian.org, SHA512)
  [ -e "$OUT/base.qcow2" ] || ln -s "../vm/$(readlink build/vm/base.qcow2)" "$OUT/base.qcow2"
  if [ ! -f "$OUT/seed.iso" ]; then
    [ -f "$OUT/id_ed25519" ] || ssh-keygen -q -t ed25519 -N '' -C 'onehumanity-os-bau-admin' -f "$OUT/id_ed25519"
    rm -rf "$OUT/seed" && mkdir -p "$OUT/seed"
    python3 -I - "$OUT/id_ed25519.pub" "$HIER/bau-user-data.in" "$OUT/seed/user-data" <<'PY'
import sys
pub, src, dst = sys.argv[1:4]
key = open(pub).read().strip()
if not key.startswith("ssh-ed25519 ") or "\n" in key:
    sys.exit("unerwartetes Schlüsselformat")
text = open(src).read()
assert text.count("      - @SSH_PUBKEY@") == 1
open(dst, "w").write(text.replace("      - @SSH_PUBKEY@", "      - " + key))
PY
    printf 'instance-id: onehumanity-bau-%s\nlocal-hostname: onehumanity-bau\n' "$(date +%s)" > "$OUT/seed/meta-data"
    hdiutil makehybrid -quiet -iso -joliet -default-volume-name cidata -o "$OUT/seed.iso" "$OUT/seed"
  fi
  DISK_SIZE=16G VM_MEM=3072 ./vm/qemu-up.sh
  TIMEOUT=1200 ./vm/wait-ready.sh
}

quelle() {
  ./vm/ssh.sh "set -e
    sudo apt-get update -qq
    rm -rf ~/cog-bau && mkdir ~/cog-bau && cd ~/cog-bau
    apt-cache showsrc cog | grep -E '^(Package|Version|Binary):'
    apt-get source --download-only cog=$QUELLE
    echo '--- dscverify'
    dscverify cog_$QUELLE.dsc
    echo '--- entpacken'
    dpkg-source -x cog_$QUELLE.dsc cog-src
  " </dev/null
}

bauen() {
  local patch=1
  [ "${1:-}" = ohne-patch ] && patch=0
  COPYFILE_DISABLE=1 tar --no-xattrs -czf - -C "$HIER" patches | \
    ./vm/ssh.sh "rm -rf ~/cog-bau/patches && tar -xzf - -C ~/cog-bau"
  ./vm/ssh.sh "set -e
    cd ~/cog-bau
    rm -rf bau ./*.deb ./*.buildinfo ./*.changes
    cp -a cog-src bau && cd bau
    sudo apt-get build-dep -y -qq ./
    if [ $patch = 1 ]; then
      mkdir -p debian/patches
      for p in ../patches/*.patch; do cp \"\$p\" debian/patches/; basename \"\$p\" >> debian/patches/series; done
      QUILT_PATCHES=debian/patches quilt push -a
      DEBFULLNAME='One Humanity OS' DEBEMAIL='bau@onehumanity.invalid' \
        dch --newversion $VERSION --distribution trixie --force-distribution 'Dateiauswahl an den Daemon (PLAN.md 3k, K2); Bildpuffer per memfd (Absturz bei vollem /run); Startgröße vom Daemon (PLAN.md 3l); Zeiger: Verlassen und gedrückte Taste an WebKit (PLAN.md 3l); gemeinsame Zwischenablage über Wayland (PLAN.md 3l, Vorschlag 2); Leiste als Ebene von wlr-layer-shell (PLAN.md 3l, Vorschlag 8); Tastaturfokus an WebKit melden (PLAN.md 3l); Leiste mit Skalierung (PLAN.md 3l); Leiste: Raum für Tipps und Ausblenden (PLAN.md 3l); Leiste: Zeiger und Tastatur auch mit Geräten beim Start (PLAN.md 3l); Text mit der Maus markieren (PLAN.md 3l); Strg, Umschalt und Alt bei Mausklicks (PLAN.md 3l); Fenster mit Skalierung von Anfang an (PLAN.md 3m); eigene Seite mit Neu laden, wenn der Seitenprozess endet (PLAN.md 3m); eigene Seiten bei Ladefehlern (PLAN.md 3m); Zurück und Vor über den Anfang der Seite hinaus (PLAN.md 3n); einfaches Kontextmenü: Kopieren, Bild und Link herunterladen (PLAN.md 3t); Kopfleiste am Fenster mit Zurück, Vor, Neu laden, Domain, Schließen und Ziehen (PLAN.md 3u); Downloads der Seite nach einem Klick (PLAN.md 3v); Leiste am oberen Rand (PLAN.md 3y); Kopfleiste geht auch, wenn der Zeiger die Seite verlässt (PLAN.md 3zc); Leiste links und rechts (PLAN.md 3zd); Zeiger: Lage beim Eintreten an WebKit (PLAN.md 3zd); Sprache der Seiten aus der Sprache des Systems (PLAN.md 3zh); Adressen ohne Ladevorgang an den Daemon (PLAN.md 3zj).'
    fi
    dpkg-buildpackage -us -uc -b -j4
    ls -la ..
  " </dev/null
}

holen() {
  mkdir -p "$ZIEL"
  ./vm/ssh.sh "cd ~/cog-bau && tar -cf - ./*.deb ./*.buildinfo" </dev/null | tar -xf - -C "$ZIEL"
  ls -la "$ZIEL"
}

summe() {
  local name="cog_${VERSION}_arm64.deb"
  [ -f "$ZIEL/$name" ] || { echo "$ZIEL/$name fehlt (bauen, holen)" >&2; exit 1; }
  (cd "$ZIEL" && shasum -a 256 "$name") > "$HIER/paket.sha256"
  cat "$HIER/paket.sha256"
}

case "${1:-}" in
  vm) vm ;;
  quelle) quelle ;;
  bauen) bauen "${2:-}" ;;
  holen) holen ;;
  summe) summe ;;
  aus) ./vm/qemu-down.sh ;;
  weg) ./vm/qemu-down.sh; rm -rf "$OUT" ;;
  *) sed -n '2,17p' "$HIER/bauen.sh"; exit 2 ;;
esac
