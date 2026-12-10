#!/usr/bin/env bash
# Trailer in Full HD (PLAN.md 3q): nimmt in der Dev-VM die echte Sitzung auf (tests/vm/trailer.py) und schneidet auf
# dem Host, ohne Schnitt in der Aufnahme selbst. Die VM vorher mit Full HD und mehr Kernen starten:
#   make vm-down && VM_XRES=1920 VM_YRES=1080 VM_CPUS=8 VM_MEM=6144 make vm-up
# wf-recorder (Debian-Paket) kommt nur für die Aufnahme in die VM; danach entfernt das Skript genau die Pakete, die
# dabei dazukamen (vorher ein Probelauf). Auf dem Host: ffmpeg; Titel und Schluss zeichnet swift (macOS), ohne swift
# gibt es sie nicht. Ergebnis in artifacts/trailer/: roh.mkv (variable Bildrate), szenen.json und
# one-humanity-os-trailer.mp4 (1920 × 1080, 60 Bilder/s, H.264, ohne Ton).
set -euo pipefail
cd "$(dirname "$0")/.."
ZIEL=artifacts/trailer
mkdir -p "$ZIEL"
command -v ffmpeg >/dev/null || { echo "ffmpeg fehlt auf dem Host"; exit 1; }

./vm/ssh.sh 'bash -s' <<'EOF'
set -e
dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' | awk '$1 == "ii" {print $2}' | sort > /var/tmp/trailer-pakete-vorher
sudo apt-get install -y --no-install-recommends wf-recorder >/dev/null
EOF

aufraeumen() {
  ./vm/ssh.sh 'bash -s' <<'EOF' || echo "wf-recorder ist noch in der VM: bitte von Hand entfernen"
set -e
neu=$(dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' | awk '$1 == "ii" {print $2}' | sort \
      | comm -13 /var/tmp/trailer-pakete-vorher -)
rm -f /var/tmp/trailer-pakete-vorher
[ -n "$neu" ] || exit 0
n=$(echo "$neu" | wc -l)
p=$(sudo apt-get -s purge $neu | grep -c '^Purg ')
if [ "$n" != "$p" ]; then echo "Probelauf entfernt $p statt $n Pakete: nichts entfernt"; exit 1; fi
sudo apt-get purge -y $neu >/dev/null
echo "Wieder entfernt: $n Pakete (wf-recorder und was es mitbrachte)"
EOF
}
trap aufraeumen EXIT

# Die VM-Tests laufen ohne Bildschirm (onehumanity-os-headless); aufgenommen wird die echte Sitzung auf tty1.
./vm/ssh.sh 'sudo systemctl stop onehumanity-os-headless; sudo systemctl restart onehumanity-os-session' </dev/null
sleep 25
./vm/ssh.sh 'sudo python3 /usr/local/lib/onehumanity-os-tests/trailer.py' </dev/null
./vm/ssh.sh 'sudo cat /var/tmp/onehumanity-os-trailer/roh.mkv' </dev/null > "$ZIEL/roh.mkv"
./vm/ssh.sh 'sudo cat /var/tmp/onehumanity-os-trailer/szenen.json' </dev/null > "$ZIEL/szenen.json"

KARTEN=0
if command -v swift >/dev/null && swift vm/trailer-karten.swift "$ZIEL" >/dev/null; then KARTEN=1; fi
python3 - "$ZIEL" "$KARTEN" <<'EOF'
"""Schnitt: Titel, die Aufnahme am Stück (ab 0,5 s bis kurz nach der letzten Szene), Schluss; dazwischen
Überblendungen. fps=60 vor trim: Die Aufnahme hat nur Bilder, wenn sich etwas ändert (das erste bei 0 s, das zweite
oft erst nach Sekunden); ein Suchen per -ss würfe das erste weg."""
import json
import os
import subprocess
import sys

ziel, karten = sys.argv[1], sys.argv[2] == "1"
roh = os.path.join(ziel, "roh.mkv")
with open(os.path.join(ziel, "szenen.json")) as f:
    szenen = json.load(f)
dauer = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", roh],
                             check=True, capture_output=True, text=True).stdout)
a = 0.5
e = min(dauer - 0.05, next(s["t"] for s in szenen if s["name"] == "ende") + 0.6)
lang = e - a
r = "fps=60,trim=start=%.3f:end=%.3f,setpts=PTS-STARTPTS,format=yuv420p,setsar=1" % (a, e)
args = ["ffmpeg", "-v", "error", "-y"]
if karten:
    tl, el, x1, x2 = 3.0, 4.0, 0.7, 0.9           # Titel, Schluss, Überblendungen (s)
    ges = tl + lang - x1 + el - x2
    args += ["-loop", "1", "-framerate", "60", "-t", str(tl), "-i", os.path.join(ziel, "titel.png"), "-i", roh,
             "-loop", "1", "-framerate", "60", "-t", str(el), "-i", os.path.join(ziel, "ende.png")]
    graph = ("[0:v]format=yuv420p,setsar=1,fps=60[t];[1:v]%s[r];[2:v]format=yuv420p,setsar=1,fps=60[e];"
             "[t][r]xfade=transition=fade:duration=%.2f:offset=%.3f[tr];"
             "[tr][e]xfade=transition=fade:duration=%.2f:offset=%.3f[v];"
             "[v]fade=t=in:st=0:d=0.8,fade=t=out:st=%.3f:d=0.9[out]"
             % (r, x1, tl - x1, x2, tl + lang - x1 - x2, ges - 0.9))
else:
    ges = lang
    args += ["-i", roh]
    graph = "[0:v]%s,fade=t=in:st=0:d=0.8,fade=t=out:st=%.3f:d=0.9[out]" % (r, ges - 0.9)
mp4 = os.path.join(ziel, "one-humanity-os-trailer.mp4")
args += ["-filter_complex", graph, "-map", "[out]", "-an", "-c:v", "libx264", "-preset", "slow", "-crf", "18",
         "-pix_fmt", "yuv420p", "-r", "60", "-movflags", "+faststart", mp4]
subprocess.run(args, check=True)
print("Trailer: %s (%.1f s, %.1f MB)" % (mp4, ges, os.path.getsize(mp4) / 1e6))
EOF
