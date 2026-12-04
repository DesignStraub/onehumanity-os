# Raster-OS MVP
# Host: macOS arm64 (QEMU + HVF). Voraussetzung: brew install qemu

DEBIAN_BUILD ?= 20261130-2678
SSH_PORT     ?= 2222
export DEBIAN_BUILD SSH_PORT

.PHONY: help test vm-image vm-seed vm-up vm-ssh vm-test vm-deploy vm-down vm-destroy

help:
	@echo "make test        Unit-Tests auf dem Host (ohne VM)"
	@echo "make vm-up       Image laden+prüfen, Seed bauen, VM starten, warten bis bereit"
	@echo "make vm-test     Tests in der VM"
	@echo "make vm-ssh      SSH in die VM (admin)"
	@echo "make vm-down     VM anhalten (Disk bleibt)"
	@echo "make vm-destroy  VM anhalten und Disk, Seed, known_hosts löschen (Image + Schlüssel bleiben)"

test:
	python3 -m unittest discover -s tests/unit -t . -v

vm-image:
	./vm/fetch-image.sh

vm-seed:
	./vm/make-seed.sh

vm-up: vm-image vm-seed
	./vm/qemu-up.sh
	./vm/wait-ready.sh

vm-ssh:
	./vm/ssh.sh

vm-test:
	./tests/vm/test_m1_base.sh
	./tests/vm/test_m1_reboot.sh
	./vm/deploy.sh
	./vm/ssh.sh sudo python3 /usr/local/lib/raster-tests/test_m4.py
	./vm/ssh.sh sudo python3 /usr/local/lib/raster-tests/test_m5.py
	./vm/ssh.sh sudo python3 /usr/local/lib/raster-tests/test_m6.py
	./vm/ssh.sh "sudo tar -C /var/tmp/raster-artifacts -cf - ." | tar -C artifacts -xf -

vm-down:
	./vm/qemu-down.sh

vm-destroy: vm-down
	rm -f build/vm/disk.qcow2 build/vm/efivars.fd build/vm/seed.iso build/vm/known_hosts build/vm/serial.log
	rm -rf build/vm/seed

vm-deploy:
	./vm/deploy.sh
