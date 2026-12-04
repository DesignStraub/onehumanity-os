#!/usr/bin/env bash
# Kopiert Daemon, Shell, CLI, systemd-Units und VM-Tests in die VM.
#   /usr/local/lib/onehumanity-os/{onehumanity_os,shell}   (root:root, nur lesbar)
#   /usr/local/bin/onectl
#   /etc/systemd/system/onehumanity-os-*.service
#   /usr/local/lib/onehumanity-os-tests/            (nur für Tests)
set -euo pipefail
COPYFILE_DISABLE=1 tar --no-xattrs --exclude '__pycache__' --exclude '*.pyc' -czf - onehumanity_os shell bin/onectl systemd tests/vm | ./vm/ssh.sh '
set -e
D=$(mktemp -d)
tar -xzf - -C "$D"
sudo install -d -o root -g root -m 0755 /usr/local/lib/onehumanity-os /usr/local/lib/onehumanity-os-tests
sudo rm -rf /usr/local/lib/onehumanity-os/onehumanity_os /usr/local/lib/onehumanity-os/shell
sudo cp -r "$D/onehumanity_os" "$D/shell" /usr/local/lib/onehumanity-os/
sudo install -o root -g root -m 0755 "$D/bin/onectl" /usr/local/bin/onectl
sudo install -o root -g root -m 0644 "$D"/systemd/*.service /etc/systemd/system/
sudo rm -rf /usr/local/lib/onehumanity-os-tests/*
sudo cp -r "$D"/tests/vm/. /usr/local/lib/onehumanity-os-tests/
sudo chown -R root:root /usr/local/lib/onehumanity-os /usr/local/lib/onehumanity-os-tests
sudo chmod -R a+rX,go-w /usr/local/lib/onehumanity-os /usr/local/lib/onehumanity-os-tests
sudo systemctl daemon-reload
rm -rf "$D"
echo "Deploy OK"
'
