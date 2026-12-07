#!/usr/bin/env bash
# Pakete, die mit dem Programm aufs Gerät kommen (bisher nur unser cog, PLAN.md 3k K5), für vm/deploy.sh und
# vm/make-seed.sh: legt sie mit ihrer Prüfsumme in einen neuen Ordner und gibt dessen Pfad aus.
#   <Ordner>/pakete/cog_<Version>_<Arch>.deb
#   <Ordner>/pakete/paket.sha256          = cog/paket.sha256 (eine Zeile: Prüfsumme, zwei Leerzeichen, Dateiname)
# Das Paket kommt aus build/cog/ des Haupt-Checkouts (cog/bauen.sh bauen, holen, summe), die Prüfsumme aus dem Repo.
# Fehlt das Paket oder passt die Prüfsumme nicht: Abbruch. vm/install.sh prüft im Gerät noch einmal.
set -euo pipefail
HIER="$(cd "$(dirname "$0")/.." && pwd)"
HAUPT="$(git -C "$HIER" worktree list --porcelain | sed -n '1s/^worktree //p')"
SUMME="$HIER/cog/paket.sha256"
muster='^[0-9a-f]{64}  (cog_[0-9A-Za-z.+~-]+_[a-z0-9]+\.deb)$'
[ "$(wc -l < "$SUMME")" -eq 1 ] && [[ "$(cat "$SUMME")" =~ $muster ]] \
  || { echo "pakete.sh: cog/paket.sha256 muss genau eine Zeile '<sha256>  cog_<Version>_<Arch>.deb' sein" >&2; exit 1; }
NAME="${BASH_REMATCH[1]}"
DEB="$HAUPT/build/cog/$NAME"
[ -f "$DEB" ] || { echo "pakete.sh: $NAME fehlt in build/cog/ (cog/bauen.sh vm, quelle, bauen, holen)" >&2; exit 1; }
ZIEL="$(mktemp -d "${TMPDIR:-/tmp}/onehumanity-pakete.XXXXXX")"
mkdir "$ZIEL/pakete"
cp "$DEB" "$SUMME" "$ZIEL/pakete/"
if ! (cd "$ZIEL/pakete" && shasum -a 256 --check --strict --status paket.sha256); then
  rm -rf "$ZIEL"
  echo "pakete.sh: build/cog/$NAME passt nicht zu cog/paket.sha256 (neu gebaut? dann cog/bauen.sh summe)" >&2
  exit 1
fi
echo "$ZIEL"
