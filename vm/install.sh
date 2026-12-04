#!/bin/sh
# Installiert One Humanity OS in der VM (als root). Idempotent.
#   install.sh QUELLE PROFIL
# QUELLE: entpacktes Paket (onehumanity_os/, shell/, bin/onectl, systemd/, optional tests/vm/)
# PROFIL: dev  – SSH für Verwaltung und automatische Tests, Konsolen-Logins auf tty2..6
#         user – kein SSH-Dienst, keine Konsolen-Logins, nur die Oberfläche
# Startet nichts; das machen cloud-init (runcmd) bzw. make vm-session.
set -eu
SRC="$1"
PROFIL="$2"
case "$PROFIL" in dev|user) ;; *) echo "install.sh: Profil muss dev oder user sein" >&2; exit 2 ;; esac
[ "$(id -u)" = 0 ] || { echo "install.sh: nur als root" >&2; exit 2; }

LIB=/usr/local/lib/onehumanity-os
TESTS=/usr/local/lib/onehumanity-os-tests

# --- Programm ---------------------------------------------------------------
install -d -o root -g root -m 0755 "$LIB"
rm -rf "$LIB/onehumanity_os" "$LIB/shell"
cp -r "$SRC/onehumanity_os" "$SRC/shell" "$LIB/"
install -o root -g root -m 0755 "$SRC/bin/onectl" /usr/local/bin/onectl
install -o root -g root -m 0644 "$SRC"/systemd/*.service /etc/systemd/system/
chown -R root:root "$LIB"
chmod -R a+rX,go-w "$LIB"
if [ "$PROFIL" = dev ] && [ -d "$SRC/tests/vm" ]; then
  install -d -o root -g root -m 0755 "$TESTS"
  rm -rf "${TESTS:?}"/*
  cp -r "$SRC"/tests/vm/. "$TESTS"/
  chown -R root:root "$TESTS"
  chmod -R a+rX,go-w "$TESTS"
fi

# --- Profil -----------------------------------------------------------------
install -d -o root -g root -m 0755 /etc/onehumanity-os
{
  echo "ONEHUMANITY_PROFIL=$PROFIL"
  # Nur dev: Web-Kacheln dürfen den Testserver der automatischen Tests (127.0.0.1:8099) erreichen.
  if [ "$PROFIL" = dev ]; then echo "NETZSPERRE_ARGS=--erlaube-loopback-port 8099"; else echo "NETZSPERRE_ARGS="; fi
} > /etc/onehumanity-os/profil.neu
chmod 0644 /etc/onehumanity-os/profil.neu
mv /etc/onehumanity-os/profil.neu /etc/onehumanity-os/profil

# --- Benutzer one: Grafik über seatd, Home nur lesbar ----------------------
usermod -aG video one
H=/home/one
# Home und alles darin gehört root: one kann dort nichts anlegen.
chown root:root "$H"
chmod 0755 "$H"
find "$H" -mindepth 1 -maxdepth 1 -not -name Dateien -not -name .local -not -name .cache -exec chown -hR root:root {} +
install -d -o root -g root -m 0755 "$H/.local" "$H/.local/state"
# Die drei beschreibbaren Bereiche
install -d -o one -g one -m 0700 "$H/Dateien" "$H/.local/state/onehumanity-os" "$H/.cache"

# Beschreibbar heißt nie ausführbar: noexec,nosuid,nodev (eigene Mounts, siehe docs/security.md)
FSTAB_MARK="# onehumanity-os (nicht von Hand ändern)"
if ! grep -qF "$FSTAB_MARK" /etc/fstab; then
  cat >> /etc/fstab <<EOF
$FSTAB_MARK
$H/Dateien $H/Dateien none bind,noexec,nosuid,nodev 0 0
$H/.local/state/onehumanity-os $H/.local/state/onehumanity-os none bind,noexec,nosuid,nodev 0 0
tmpfs $H/.cache tmpfs noexec,nosuid,nodev,uid=one,gid=one,mode=0700,size=256m 0 0
EOF
fi
systemctl daemon-reload
for m in "$H/Dateien" "$H/.local/state/onehumanity-os" "$H/.cache"; do
  mountpoint -q "$m" || mount "$m"
done

# --- Profil user: kein SSH, keine Konsolen-Logins --------------------------
if [ "$PROFIL" = user ]; then
  systemctl mask ssh.service ssh.socket
  systemctl stop ssh.service ssh.socket 2>/dev/null || true
  # Keine Anmeldung auf tty2..6 und auf der seriellen Konsole
  systemctl mask getty@.service autovt@.service serial-getty@.service
  # Maskieren beendet schon laufende Instanzen nicht (erster Start: getty läuft parallel zu cloud-init).
  systemctl stop 'getty@*.service' 'autovt@*.service' 'serial-getty@*.service' 2>/dev/null || true
  install -d -m 0755 /etc/systemd/logind.conf.d
  printf '[Login]\nNAutoVTs=0\nReserveVT=0\n' > /etc/systemd/logind.conf.d/10-onehumanity-os.conf
else
  systemctl unmask getty@.service autovt@.service serial-getty@.service >/dev/null 2>&1 || true
  rm -f /etc/systemd/logind.conf.d/10-onehumanity-os.conf
fi

systemctl daemon-reload
systemctl enable seatd.service onehumanity-os-selbsttest.service >/dev/null
echo "Installiert (Profil $PROFIL)"
