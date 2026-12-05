#!/usr/bin/env bash
# Kopiert Daemon, Shell, CLI, systemd-Units und VM-Tests in die Dev-VM und installiert
# sie mit vm/install.sh (dasselbe Skript nutzt cloud-init im Profil user).
#   /usr/local/lib/onehumanity-os/versionen/<VERSION>/{onehumanity_os,shell}, Verweis aktuell (root:root, nur lesbar)
#   /usr/local/lib/onehumanity-os/starter.py   (Updater U3)
#   /usr/local/bin/onectl
#   /etc/systemd/system/onehumanity-os-*.service
#   /usr/local/lib/onehumanity-os-tests/            (nur Profil dev)
set -euo pipefail
COPYFILE_DISABLE=1 tar --no-xattrs --exclude '__pycache__' --exclude '*.pyc' -czf - VERSION starter onehumanity_os shell bin/onectl systemd startbild tests/vm vm/install.sh | ./vm/ssh.sh '
set -e
D=$(mktemp -d)
tar -xzf - -C "$D"
sudo sh "$D/vm/install.sh" "$D" dev
rm -rf "$D"
echo "Deploy OK"
'
