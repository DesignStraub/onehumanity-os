#!/usr/bin/env bash
# M2: RAM (PSS, inkl. aller Kindprozesse) je Kachel für cog und Chromium.
# Läuft als root in der VM, braucht eine laufende Sway-Sitzung von "raster".
#   measure_webview.sh RUNTIME_DIR URL [URL ...]
set -uo pipefail
RT="$1"; shift
WAIT="${WAIT:-12}"
R=(sudo -u raster env -i HOME=/home/raster XDG_RUNTIME_DIR="$RT" WAYLAND_DISPLAY=wayland-1 PATH=/usr/bin:/bin)

run() {  # name, cmd...
  local name="$1"; shift
  "${R[@]}" "$@" >/dev/null 2>&1 </dev/null &
  local sudo_pid=$!
  sleep "$WAIT"
  local pid; pid="$(pgrep -P "$sudo_pid" | head -1)"
  local res; res="$(python3 /tmp/pss.py "$pid")"
  echo "$name PSS_MiB=$(echo "$res" | awk '{print $2}') Prozesse=$(echo "$res" | awk '{print $3}')"
  pkill -TERM -P "$sudo_pid" ; kill "$sudo_pid" 2>/dev/null
  sleep 3
  pkill -KILL -u raster -f 'cog -P|chromium' 2>/dev/null
  sleep 1
}

for url in "$@"; do
  echo "== $url"
  for i in 1 2; do
    run "cog      #$i" cog -P wl "$url"
    rm -rf "$RT/chr-measure"
    run "chromium #$i" chromium --app="$url" --user-data-dir="$RT/chr-measure" --ozone-platform=wayland
  done
done
rm -rf "$RT/chr-measure"
