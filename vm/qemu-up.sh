#!/usr/bin/env bash
# Startet die VM mit QEMU + HVF. Netz: nur User-NAT, SSH-Weiterleitung nur auf 127.0.0.1.
#   DISPLAY_MODE=none  (Standard) – im Hintergrund, serielle Konsole in build/vm/serial.log
#   DISPLAY_MODE=cocoa – sichtbar, als Vollbild (VM_VOLLBILD=off: im Fenster; der Gast übernimmt die Größe des
#                        Bildschirms, auf einem 4K-Bildschirm also 3840 × 2160, siehe PLAN.md 3k;
#                        VM_XRES/VM_YRES für einen anderen Bildschirm; VM_EDID=off siehe unten)
#   VM_XRES/VM_YRES ohne Fenster (Standard 1280 × 800, darauf beruhen die VM-Tests): etwa 1920 × 1080 für
#                        Aufnahmen in Full HD (make vm-trailer, PLAN.md 3q); mit VM_CPUS/VM_MEM mehr Kerne und Speicher
set -euo pipefail

OUT="${OUT:-build/vm}"
SSH_PORT="${SSH_PORT:-2222}"
VM_MEM="${VM_MEM:-4096}"
VM_CPUS="${VM_CPUS:-4}"
DISK_SIZE="${DISK_SIZE:-8G}"
DISPLAY_MODE="${DISPLAY_MODE:-none}"
VM_VOLLBILD="${VM_VOLLBILD:-on}"
VM_EDID="${VM_EDID:-on}"

# Auflösung: Ohne Fenster (alle Tests) 1280 × 800 – darauf beruhen Koordinaten und Bildschirmfotos der
# VM-Tests. Sichtbar Full HD. Im Fenster übernimmt QEMU die Fenstergröße als Auflösung (auf Retina-Bildschirmen
# in Punkten, siehe PLAN.md 3e); im Vollbild ist das der ganze Bildschirm, bei 1920 × 1080 also Full HD.
# VM_EDID=off (nur sichtbar): ohne EDID kennt der Gast die Bildgröße in mm nicht, die Größe „Automatisch“ nimmt 100 %.
# Für die Anzeige-VM in Full HD auf dem 4K-Bildschirm (PLAN.md 3k): Sonst rechnet die Automatik beim Start mit 4K
# (150 %) und behält das nach dem Umschalten auf 1920 × 1080 (logisch nur 1280 × 720).
if [ "$DISPLAY_MODE" = "cocoa" ]; then
  GPU="virtio-gpu-pci,xres=${VM_XRES:-1920},yres=${VM_YRES:-1080}"
  if [ "$VM_EDID" = "off" ]; then
    GPU="${GPU},edid=off"
  fi
else
  GPU="virtio-gpu-pci,xres=${VM_XRES:-1280},yres=${VM_YRES:-800}"
fi

QEMU_SHARE="$(brew --prefix qemu)/share/qemu"
CODE_FD="${QEMU_SHARE}/edk2-aarch64-code.fd"
VARS_TEMPLATE="${QEMU_SHARE}/edk2-arm-vars.fd"

[ -f "${OUT}/base.qcow2" ] || { echo "Kein Image. Erst 'make vm-image'." >&2; exit 1; }
[ -f "${OUT}/seed.iso" ]   || { echo "Keine Seed-ISO. Erst 'make vm-seed'." >&2; exit 1; }

if [ -f "${OUT}/qemu.pid" ] && kill -0 "$(cat "${OUT}/qemu.pid")" 2>/dev/null; then
  echo "VM läuft bereits (PID $(cat "${OUT}/qemu.pid"))."
  exit 0
fi

# Overlay über dem geprüften Basis-Image: das Basis-Image bleibt unverändert.
if [ ! -f "${OUT}/disk.qcow2" ]; then
  qemu-img create -q -f qcow2 -F qcow2 -b "$(readlink "${OUT}/base.qcow2")" "${OUT}/disk.qcow2" "$DISK_SIZE"
fi
# Immer frische EFI-Variablen: die Firmware sucht den Bootloader selbst (robust gegen geänderte PCI-Geräte).
cp "$VARS_TEMPLATE" "${OUT}/efivars.fd"

ARGS=(
  -name onehumanity-os
  -machine virt -accel hvf -cpu host
  -smp "$VM_CPUS" -m "$VM_MEM"
  -drive "if=pflash,format=raw,readonly=on,file=${CODE_FD}"
  -drive "if=pflash,format=raw,file=${OUT}/efivars.fd"
  -drive "if=virtio,format=qcow2,file=${OUT}/disk.qcow2"
  -drive "if=virtio,format=raw,readonly=on,file=${OUT}/seed.iso"
  -netdev "user,id=n0,hostfwd=tcp:127.0.0.1:${SSH_PORT}-:22"
  -device virtio-net-pci,netdev=n0
  -device virtio-rng-pci
  # Grafik und Eingabe auch ohne Fenster: so läuft die echte tty1-Sitzung (DRM) auch im Test.
  -device "$GPU"
  -device qemu-xhci -device usb-kbd -device usb-tablet
  # F5: stumme Soundkarte (kein Ton auf dem Host), damit der Einstellungs-Dienst ALSA in der VM prüfen kann
  -audiodev none,id=snd0 -device intel-hda -device hda-output,audiodev=snd0
  -pidfile "${OUT}/qemu.pid"
  # Steuerung vom Host (Bildschirmfoto, Ausschalten) – Unix-Socket im Build-Ordner (0700)
  -qmp "unix:${OUT}/qmp.sock,server=on,wait=off"
)

if [ "$DISPLAY_MODE" = "cocoa" ]; then
  ARGS+=(-display "cocoa,zoom-to-fit=on,full-screen=${VM_VOLLBILD}" -serial "file:${OUT}/serial.log" -monitor none)
  # Ausgabe in eine Datei: sonst hält QEMU die Pipe des Aufrufers (make, tail) offen.
  qemu-system-aarch64 "${ARGS[@]}" </dev/null >"${OUT}/qemu.log" 2>&1 &
  disown
else
  ARGS+=(-display none -serial "file:${OUT}/serial.log" -monitor none -daemonize)
  qemu-system-aarch64 "${ARGS[@]}"
fi
echo "VM gestartet (SSH: 127.0.0.1:${SSH_PORT})."
