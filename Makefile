# One Humanity OS MVP
# Host: macOS arm64 (QEMU + HVF). Voraussetzung: brew install qemu

DEBIAN_BUILD ?= 20261130-2678
SSH_PORT     ?= 2222
export DEBIAN_BUILD SSH_PORT

.PHONY: help test test-js release vm-test-user vm-image vm-seed vm-up vm-show vm-session vm-ssh vm-test vm-trailer vm-deploy vm-down vm-destroy

# OS-Paket (Updater U4): signiert nur auf dem Mac; der geheime Schlüssel liegt nie im Repo und nie in der VM.
KANAL      ?= stabil
SCHLUESSEL ?= $(HOME)/.minisign/onehumanity-os.key

help:
	@echo "make test        Unit-Tests auf dem Host (ohne VM)"
	@echo "make release     OS-Paket bauen und mit minisign signieren (KANAL=stabil|vorschau), lädt nichts hoch"
	@echo "make vm-up       Image laden+prüfen, Seed bauen, VM starten, Oberfläche installieren (ohne Fenster)"
	@echo "make vm-show     wie vm-up, aber mit sichtbarem QEMU-Fenster (Oberfläche auf tty1)"
	@echo "make vm-test     Tests in der VM"
	@echo "make vm-test-user  frische VM im Profil user (ohne SSH) bauen und von außen prüfen"
	@echo "make vm-ssh      SSH in die VM (admin)"
	@echo "make vm-trailer  Trailer in Full HD aufnehmen und schneiden (VM mit VM_XRES=1920 VM_YRES=1080 gestartet)"
	@echo "make vm-down     VM anhalten (Disk bleibt)"
	@echo "make vm-destroy  VM anhalten und Disk, Seed, known_hosts löschen (Image + Schlüssel bleiben)"

test: test-js
	python3 -m unittest discover -s tests/unit -t . -v

# Syntax der Shell-Skripte und der Demo (Befund vom 6.12.: ein doppelt vergebener Name legte die ganze Suche lahm,
# kein Unit-Test sah es). Nutzt node, wenn es auf dem Host da ist; ohne node nur ein Hinweis.
test-js:
	@if command -v node >/dev/null 2>&1; then \
	  for f in shell/*.js site/demo/*.js site/demo/apps/*.js; do node --check "$$f" || exit 1; done; echo "JS-Syntax ok"; \
	else echo "node fehlt: JS-Syntax der Shell nicht geprüft"; fi

vm-image:
	./vm/fetch-image.sh

vm-seed:
	./vm/make-seed.sh

vm-up: vm-image vm-seed
	./vm/qemu-up.sh
	./vm/wait-ready.sh
	$(MAKE) vm-session

# Sichtbarer Start: läuft die VM schon ohne Fenster, wird sie erst angehalten.
vm-show: vm-image vm-seed
	./vm/qemu-down.sh
	DISPLAY_MODE=cocoa ./vm/qemu-up.sh
	./vm/wait-ready.sh
	$(MAKE) vm-session

# Daemon, Shell und Units installieren; Oberfläche auf tty1 starten und für den Autostart aktivieren.
vm-session:
	./vm/deploy.sh
	./vm/ssh.sh 'sudo systemctl enable --now onehumanity-os-session.service' </dev/null

vm-ssh:
	./vm/ssh.sh

# Trailer in Full HD (PLAN.md 3q). Die VM vorher so starten:
#   make vm-down && VM_XRES=1920 VM_YRES=1080 VM_CPUS=8 VM_MEM=6144 make vm-up
vm-trailer:
	./vm/deploy.sh
	./vm/trailer.sh

vm-test:
	./tests/vm/test_m1_base.sh
	./tests/vm/test_m1_reboot.sh
	./vm/deploy.sh
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_cog_paket.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_neue_fenster.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_teilen.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_startgroesse.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_bereit.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_fenster.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_m4.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_m5.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_m6.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_design.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_skalierung.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_suche.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_verlauf.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_medien.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_speicher.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_leer.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_ziehen.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_oben_unten.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_klick.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_schriften.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_markieren.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_zwischenablage.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_kontextmenue.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_dateiwahl.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_kopfleiste.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_rechner_klein.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_leiste_ebene.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_leiste_geraete.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_leiste_farben.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_fokus.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_f3.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_f6.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_ansicht.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_dateien_ziehen.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_dateien_neu.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_dateien_kopieren.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_ablegen.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_ziehen_seiten.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_f5.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_e1.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_e2.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_e3.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_e4.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_e5.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_g1.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_leiste_ansicht.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_leiste_halten.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_ausblenden.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_g2.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_werbeblocker.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_sperre.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_neuladen.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_absturz.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_ladefehler.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_adresse.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_schrumpfen.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_s0.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_s1.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_s2.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_s3.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_s4.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_s5.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_cache.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_aufteilung.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_einrichtung.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_h2.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_h3.py
	./tests/vm/test_h3_neustart.sh
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_h6.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_programme1.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_programme2.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_programme3.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_programme4.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_a2.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_a3.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_a4.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_a5.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_a6.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_oeffnen.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_u1.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_u2.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_u3.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_u4.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_u5.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_u6.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_u6b.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_hinweis.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_sprung.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_u7b.py
	./vm/ssh.sh sudo python3 /usr/local/lib/onehumanity-os-tests/test_beenden.py
	./tests/vm/test_m7.sh
	./vm/ssh.sh "sudo tar -C /var/tmp/onehumanity-os-artifacts -cf - ." | tar -C artifacts -xf -

# Profil user: eigene VM (build/vm-user, Port 2223), wird für jeden Lauf frisch gebaut.
vm-test-user: vm-image
	./tests/vm/test_user_profil.sh

vm-down:
	./vm/qemu-down.sh

vm-destroy: vm-down
	rm -f build/vm/disk.qcow2 build/vm/efivars.fd build/vm/seed.iso build/vm/known_hosts build/vm/serial.log build/vm/qemu.log build/vm/instance-id
	rm -rf build/vm/seed

vm-deploy:
	./vm/deploy.sh

# Baut build/release/onehumanity-os-<VERSION>.zip aus VERSION, CHANGELOG.json, onehumanity_os/ und shell/, prüft es wie
# das Gerät und signiert mit dem signierten Kommentar "version=<VERSION> kanal=<KANAL>" (minisign fragt nach dem
# Passwort des Schlüssels). Danach prüft minisign die Signatur mit schluessel/onehumanity-os.pub: dem Schlüssel,
# dem die Geräte vertrauen (install.sh legt ihn ab). Nur Ed25519: Die Geräte haben minisign 0.12 aus Debian.
# minisign 2.0 auf dem Mac erzeugt ohne -E SLH-DSA-Schlüssel und Signaturen in <datei>.minisig2; deshalb prüft
# ospaket den öffentlichen Schlüssel wie das Gerät, und -x legt den Namen der Signatur fest.
release:
	@command -v minisign >/dev/null 2>&1 || { echo "minisign fehlt (Host-Installation: brew install minisign)" >&2; exit 1; }
	@test -f "$(SCHLUESSEL)" || { echo "Signaturschlüssel fehlt: $(SCHLUESSEL) (erzeugen: mkdir -p schluessel && minisign -G -E -s $(SCHLUESSEL) -p schluessel/onehumanity-os.pub)" >&2; exit 1; }
	@test -f schluessel/onehumanity-os.pub || { echo "öffentlicher Schlüssel fehlt: schluessel/onehumanity-os.pub (dem vertrauen die Geräte)" >&2; exit 1; }
	@python3 -m onehumanity_os.ospaket schluessel schluessel/onehumanity-os.pub
	@V=$$(tr -d '\n' < VERSION) && K=$$(python3 -m onehumanity_os.ospaket kommentar "$$V" "$(KANAL)") \
	  && P=$$(python3 -m onehumanity_os.ospaket bauen . build/release) \
	  && minisign -S -s "$(SCHLUESSEL)" -m "$$P" -x "$$P.minisig" -t "$$K" \
	  && minisign -V -H -p schluessel/onehumanity-os.pub -m "$$P" -x "$$P.minisig" \
	  && echo "fertig: $$P und $$P.minisig ($$K)"
