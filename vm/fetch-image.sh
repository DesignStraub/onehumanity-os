#!/usr/bin/env bash
# Lädt das Debian-13-arm64-"generic"-Image von cloud.debian.org und prüft SHA512.
# Bricht ab (und löscht die Datei), wenn die Prüfsumme nicht passt.
set -euo pipefail

DEBIAN_BUILD="${DEBIAN_BUILD:?DEBIAN_BUILD fehlt}"
VARIANT="${VARIANT:-generic}"
ARCH="${ARCH:-arm64}"
OUT="${OUT:-build/vm}"

BASE="https://cloud.debian.org/images/cloud/trixie/${DEBIAN_BUILD}"
IMG="debian-13-${VARIANT}-${ARCH}-${DEBIAN_BUILD}.qcow2"
SUMS="${OUT}/SHA512SUMS-${DEBIAN_BUILD}"

# Nur HTTPS, auch bei Weiterleitungen (cloud.debian.org leitet auf Debian-Spiegel um).
CURL=(curl --proto '=https' --proto-redir '=https' --tlsv1.2 -fSL --retry 3)

mkdir -p "$OUT"

echo "Lade Prüfsummen: ${BASE}/SHA512SUMS"
"${CURL[@]}" -s -o "$SUMS" "${BASE}/SHA512SUMS"

expected="$(awk -v f="$IMG" '$2 == f { print $1 }' "$SUMS")"
if [ "${#expected}" -ne 128 ]; then
  echo "FEHLER: keine SHA512-Summe für $IMG in SHA512SUMS gefunden." >&2
  exit 1
fi

if [ ! -f "${OUT}/${IMG}" ]; then
  echo "Lade Image: ${BASE}/${IMG}"
  "${CURL[@]}" -o "${OUT}/${IMG}.part" "${BASE}/${IMG}"
  mv "${OUT}/${IMG}.part" "${OUT}/${IMG}"
fi

actual="$(shasum -a 512 "${OUT}/${IMG}" | awk '{ print $1 }')"
if [ "$actual" != "$expected" ]; then
  echo "FEHLER: SHA512 passt nicht für $IMG" >&2
  echo "  erwartet: $expected" >&2
  echo "  erhalten: $actual" >&2
  rm -f "${OUT}/${IMG}"
  exit 1
fi

ln -sf "$IMG" "${OUT}/base.qcow2"
echo "OK: SHA512 geprüft für $IMG"
