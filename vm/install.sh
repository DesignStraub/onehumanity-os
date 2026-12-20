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

# --- Programm (Updater U3: Versionen) ---------------------------------------
#   $LIB/versionen/<version>/{onehumanity_os,shell}  Code einer Version (root, nur lesbar)
#   $LIB/aktuell -> versionen/<version>               von hier starten alle Units
#   $LIB/eingang/<version>/                           geprüftes OS-Paket (U4); der Starter holt es beim Gerätestart
#   $LIB/starter.py                                   fest außerhalb der Versionen; ein OS-Update ersetzt ihn nie
VERSION=$(cat "$SRC/VERSION")
case "$VERSION" in ""|*[!0-9a-z.-]*) echo "install.sh: ungültige Version in VERSION" >&2; exit 2 ;; esac
printf '%s\n' "$VERSION" | grep -Eqx '[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(-[a-z0-9]{1,24}(\.[a-z0-9]{1,24}){0,3})?' \
  || { echo "install.sh: ungültige Version in VERSION: $VERSION" >&2; exit 2; }
install -d -o root -g root -m 0755 "$LIB" "$LIB/versionen" "$LIB/eingang"
NEU=$(mktemp -d "$LIB/versionen/.neu-XXXXXX")
cp -r "$SRC/onehumanity_os" "$SRC/shell" "$NEU/"
# Wie in einem OS-Paket (Updater U4): Version und Changelog liegen im Versionsordner
printf '%s\n' "$VERSION" > "$NEU/VERSION"
[ ! -f "$SRC/CHANGELOG.json" ] || cp "$SRC/CHANGELOG.json" "$NEU/CHANGELOG.json"
# Weltherz auch für die Seiten des Daemons (Über dieses Gerät, Sperrbildschirm, Einrichtung)
install -o root -g root -m 0644 "$SRC/startbild/herz.svg" "$NEU/shell/herz.svg"
chown -R root:root "$NEU"
chmod -R a+rX,go-w "$NEU"
# Dieselbe Version noch einmal (Deploy in dev): alten Ordner beiseite, neuen an seinen Platz, Verweis atomar umsetzen.
ALT=""
if [ -e "$LIB/versionen/$VERSION" ]; then
  ALT="$LIB/versionen/.alt-$$"
  mv "$LIB/versionen/$VERSION" "$ALT"
fi
mv "$NEU" "$LIB/versionen/$VERSION"
# Eine Installation von Hand ersetzt, was für den Starter vorgemerkt war (wartende Version, „zurück“); sonst
# spränge er beim nächsten Gerätestart von der frisch installierten Version weg.
install -d -o root -g root -m 0755 /var/lib/onehumanity-os /var/lib/onehumanity-os/update
rm -f /var/lib/onehumanity-os/update/wartend /var/lib/onehumanity-os/update/zurueck
# Marke 'extern': install.sh setzt den Verweis auf diese Version. Der Starter übernimmt ihn, und die bisher aktive
# Version wird die vorherige. Die Marke kommt vor dem Verweis, damit der Starter ihn nie ohne sie sieht.
printf '%s\n' "$VERSION" > "/var/lib/onehumanity-os/update/.extern-$$"
# Erst alles auf die Platte (die neue Version und die Marke), dann umbenennen: Nach einem Stromausfall ist die Marke
# nie leer, und der Verweis zeigt nie auf leere Dateien.
sync
mv -f "/var/lib/onehumanity-os/update/.extern-$$" /var/lib/onehumanity-os/update/extern
ln -s "versionen/$VERSION" "$LIB/.aktuell-$$"
mv -T "$LIB/.aktuell-$$" "$LIB/aktuell"
[ -z "$ALT" ] || rm -rf "$ALT"
# Bis U3 lag der Code flach in $LIB.
rm -rf "$LIB/onehumanity_os" "$LIB/shell"
install -o root -g root -m 0644 "$SRC/starter/starter.py" "$LIB/starter.py"
# Updater U4: Paket und Signatur lädt der Daemon (one) hierher; der Einstellungs-Dienst liest nur und prüft eine Kopie
install -d -o one -g one -m 0755 /var/lib/onehumanity-os/download
# Öffentlicher Schlüssel für OS-Updates: fest eingebaut, nie Teil einer Version (test.pub legt nur der VM-Test ab)
install -d -o root -g root -m 0755 "$LIB/schluessel"
[ ! -f "$SRC/schluessel/onehumanity-os.pub" ] \
  || install -o root -g root -m 0644 "$SRC/schluessel/onehumanity-os.pub" "$LIB/schluessel/onehumanity-os.pub"
install -o root -g root -m 0755 "$SRC/bin/onectl" /usr/local/bin/onectl
install -o root -g root -m 0644 "$SRC"/systemd/*.service "$SRC"/systemd/*.timer "$SRC"/systemd/*.socket \
  /etc/systemd/system/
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
find "$H" -mindepth 1 -maxdepth 1 -not -name Dateien -not -name .local -not -name .cache -not -name .var \
  -exec chown -hR root:root {} +
install -d -o root -g root -m 0755 "$H/.local" "$H/.local/state"
# Die beschreibbaren Bereiche. ~/.var (3i S2): Daten der Desktop-Programme, flatpak legt dort ~/.var/app/<id> an
# (fest in flatpak, „vorgesehener Flatpak-Datenordner“ im Auftrag); leer, solange keins installiert ist.
install -d -o one -g one -m 0700 "$H/Dateien" "$H/.local/state/onehumanity-os" "$H/.cache" "$H/.var"

# Beschreibbar heißt nie ausführbar: noexec,nosuid,nodev (eigene Mounts, siehe docs/security.md)
FSTAB_MARK="# onehumanity-os (nicht von Hand ändern)"
if ! grep -qF "$FSTAB_MARK" /etc/fstab; then
  cat >> /etc/fstab <<EOF
$FSTAB_MARK
$H/Dateien $H/Dateien none bind,noexec,nosuid,nodev 0 0
$H/.local/state/onehumanity-os $H/.local/state/onehumanity-os none bind,noexec,nosuid,nodev 0 0
$H/.cache $H/.cache none bind,noexec,nosuid,nodev 0 0
EOF
fi
# ~/.var kam mit 3i S2 dazu (Geräte mit dem Block von vorher bekommen nur diese Zeile)
if ! grep -q "^$H/.var $H/.var " /etc/fstab; then
  echo "$H/.var $H/.var none bind,noexec,nosuid,nodev 0 0" >> /etc/fstab
fi
# ~/.cache lag bis Schritt 6 auf tmpfs (256 MiB); jetzt auf der Platte: Browser-Cache je Website,
# die Größe begrenzt der Daemon (webcache.py). Alte Zeile ersetzen, tmpfs aushängen.
if grep -q "^tmpfs $H/.cache tmpfs " /etc/fstab; then
  sed -i "s|^tmpfs $H/.cache tmpfs .*\$|$H/.cache $H/.cache none bind,noexec,nosuid,nodev 0 0|" /etc/fstab
  if [ "$(findmnt -n -o FSTYPE "$H/.cache" || true)" = tmpfs ]; then
    umount "$H/.cache" || umount -l "$H/.cache"
  fi
fi
systemctl daemon-reload
for m in "$H/Dateien" "$H/.local/state/onehumanity-os" "$H/.cache" "$H/.var"; do
  mountpoint -q "$m" || mount "$m"
done
chown one:one "$H/.cache"
chmod 0700 "$H/.cache"

# /run auf 50 % des RAM wie /dev/shm und /tmp (Befund vom 6.12.): Debians cog legt seine Bildpuffer als Datei in
# XDG_RUNTIME_DIR an, also im Profil der Kachel unter /run/onehumanity-os (cog ist ohne HAVE_MEMFD_CREATE gebaut).
# Debians initramfs macht /run nur 10 % groß. Bei 4K und 125 % (cog zeichnet doppelt so groß) war es nach drei Kacheln
# zu 83 % voll, und beim Öffnen der vierten starben Kacheln mit SIGBUS. Belegt wird nur, was wirklich darin liegt.
# systemd-remount-fs übernimmt die Zeile bei jedem Start (/run ist ein API-Dateisystem); jetzt gleich auch.
RUN_MARK="# onehumanity-os: /run 50 % (Bildpuffer von cog, docs/security.md)"
if ! grep -qF "$RUN_MARK" /etc/fstab; then
  printf '%s\ntmpfs /run tmpfs rw,nosuid,nodev,noexec,relatime,size=50%%,mode=0755,inode64 0 0\n' "$RUN_MARK" >> /etc/fstab
fi
mount -o remount,size=50% /run

# Einrichtung beim ersten Start (Schritt 10): Ohne Merker beginnt die Sitzung mit ihr. Im Profil dev setzt
# install.sh den Merker, damit die automatischen Tests den Desktop vorfinden (test_einrichtung.py löscht ihn
# gezielt). Im Profil user bleibt er aus: Der erste Start zeigt die Einrichtung. Geschrieben als one (kein root
# im Ordner von one: ein Symlink dort könnte sonst eine fremde Datei treffen).
if [ "$PROFIL" = dev ]; then
  runuser -u one -- sh -c 'umask 077; f="$1"; [ -e "$f" ] || [ -L "$f" ] || \
    { printf "%s" "{\"version\": 1, \"fertig\": true}" > "$f.neu" && mv -f "$f.neu" "$f"; }' \
    sh "$H/.local/state/onehumanity-os/einrichtung.json"
fi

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

# --- Webview: unser cog (PLAN.md 3k, K5) ------------------------------------
# cog kommt nicht aus Debian, sondern als unser Paket (Debians Quelle plus cog/patches, gebaut mit cog/bauen.sh) mit
# dem Programm: pakete/cog_<Version>_<Arch>.deb und pakete/paket.sha256 (= cog/paket.sha256 im Repo). Geprüft werden
# Prüfsumme, Paketname, Version und Architektur; installiert wird nur, wenn eine andere Version da ist. Die
# Abhängigkeiten (WPE WebKit usw.) holt apt aus trixie. Der Pin sperrt jedes cog aus Debian-Quellen (-1): apt ersetzt
# unser cog nie, auch nicht durch ein neueres aus einem trixie-Update (dann bauen wir neu). Geht hier etwas schief,
# läuft der Rest von install.sh trotzdem (Profil, Dienste), und install.sh endet mit Fehler.
# Vor dem Werbeblocker (Befund 7.12., frische VM im Profil user): Der stellt die Namensauflösung auf dnsmasq um, das
# erst am Ende von install.sh startet. Auf einem frischen Gerät fand apt die Abhängigkeiten von cog dann nicht.
COG_FEHLER=""
P="$SRC/pakete"
COG=$(sed -n 's/^[0-9a-f]\{64\}  \(cog_[0-9A-Za-z.+~-]*_[a-z0-9]*\.deb\)$/\1/p' "$P/paket.sha256" 2>/dev/null || true)
if [ -z "$COG" ] || [ "$(wc -l < "$P/paket.sha256")" != 1 ]; then
  COG_FEHLER="pakete/paket.sha256 fehlt oder ist ungültig"
elif ! (cd "$P" && sha256sum --check --strict --status paket.sha256); then
  COG_FEHLER="Prüfsumme von $COG passt nicht"
else
  COG_VER=$(dpkg-deb -f "$P/$COG" Version || true)
  COG_ARCH=$(dpkg-deb -f "$P/$COG" Architecture || true)
  if [ "$(dpkg-deb -f "$P/$COG" Package || true)" != cog ] || [ "$COG" != "cog_${COG_VER}_${COG_ARCH}.deb" ]; then
    COG_FEHLER="$COG: Name passt nicht zum Inhalt"
  elif [ "$COG_ARCH" != "$(dpkg --print-architecture)" ]; then
    COG_FEHLER="$COG passt nicht zu diesem Gerät ($(dpkg --print-architecture))"
  fi
fi
if [ -z "$COG_FEHLER" ]; then
  printf '%s\n' 'Explanation: One Humanity OS (vm/install.sh, PLAN.md 3k K5): nur unser cog, nie eines aus Debian' \
    'Package: cog' 'Pin: release o=Debian' 'Pin-Priority: -1' > /etc/apt/preferences.d/onehumanity-os-cog
  chmod 0644 /etc/apt/preferences.d/onehumanity-os-cog
  if [ "$(dpkg-query -W -f '${db:Status-Abbrev}${Version}' cog 2>/dev/null || true)" != "ii $COG_VER" ]; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q -o DPkg::Lock::Timeout=300 "$P/$COG" \
      || COG_FEHLER="apt-get install $COG fehlgeschlagen"
  fi
fi
# Bis K5 kam cog 0.18.5-1+b1 aus forky (Quelle und Pin von cloud-init). Ohne forky lädt apt dessen Paketliste nicht
# mehr (in der VM 92 MB unter /var/lib/apt/lists); apt-get update räumt sie weg.
FORKY_WEG=""
for f in /etc/apt/sources.list.d/onehumanity-os-forky.sources /etc/apt/preferences.d/onehumanity-os-forky; do
  if [ -z "$COG_FEHLER" ] && [ -e "$f" ]; then rm -f "$f"; FORKY_WEG=1; fi
done
if [ -n "$FORKY_WEG" ]; then
  apt-get update -qq -o DPkg::Lock::Timeout=300 \
    || echo "install.sh: apt-get update fehlgeschlagen; die alte forky-Liste räumt der apt-Timer später weg" >&2
fi

# --- Verschlüsselter Speicher für Anmeldungen (Account-Manager H3) ----------
# fscrypt aus Debian (ext4-eigene Verschlüsselung im Kernel) mit dem Passwort des Geräts; nur der Einstellungs-Dienst
# ruft es auf (onehumanity_os/speicher.py). Hier einmal: das Paket, das Merkmal encrypt auf dem Dateisystem von /
# (geht im laufenden Betrieb, in der VM geprüft), fscrypt setup (/etc/fscrypt.conf mit eingemessenem Argon2id,
# Metadaten in /.fscrypt, nur root darf dort anlegen) und der Ordner speicher: root, Gruppe one, eigener Mount mit
# noexec,nosuid,nodev wie die drei Bereiche des Nutzers. Vor dem Werbeblocker (apt braucht die Namensauflösung).
# Geht etwas schief, läuft der Rest weiter: Das Gerät speichert dann keine Anmeldungen (wie vor H3), install.sh
# endet mit Fehler.
SPEICHER_FEHLER=""
SP=/var/lib/onehumanity-os/speicher
if ! dpkg-query -W -f '${db:Status-Abbrev}' fscrypt 2>/dev/null | grep -q '^ii'; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends -o DPkg::Lock::Timeout=300 fscrypt \
    >/dev/null || SPEICHER_FEHLER="apt-get install fscrypt fehlgeschlagen"
fi
WURZEL=$(findmnt -n -o SOURCE /)
if [ -n "$SPEICHER_FEHLER" ]; then
  :
elif [ "$(findmnt -n -o FSTYPE /)" != ext4 ]; then
  SPEICHER_FEHLER="/ ist kein ext4 ($(findmnt -n -o FSTYPE /))"
elif ! tune2fs -l "$WURZEL" | grep -q '^Filesystem features:.* encrypt'; then
  tune2fs -O encrypt "$WURZEL" >/dev/null || SPEICHER_FEHLER="tune2fs -O encrypt $WURZEL fehlgeschlagen"
fi
if [ -z "$SPEICHER_FEHLER" ] && [ ! -f /etc/fscrypt.conf ]; then
  fscrypt setup --quiet </dev/null >/dev/null || SPEICHER_FEHLER="fscrypt setup fehlgeschlagen"
fi
if [ -z "$SPEICHER_FEHLER" ] && [ ! -d /.fscrypt/protectors ]; then
  fscrypt setup / --quiet </dev/null >/dev/null || SPEICHER_FEHLER="fscrypt setup / fehlgeschlagen"
fi
install -d -o root -g one -m 0750 "$SP"
SP_MARK="# onehumanity-os: Speicher für Anmeldungen (H3), wie die Bereiche des Nutzers nie ausführbar"
if ! grep -qF "$SP_MARK" /etc/fstab; then
  printf '%s\n%s %s none bind,noexec,nosuid,nodev 0 0\n' "$SP_MARK" "$SP" "$SP" >> /etc/fstab
  systemctl daemon-reload
fi
mountpoint -q "$SP" || mount "$SP" || SPEICHER_FEHLER="${SPEICHER_FEHLER:-$SP nicht eingehängt}"
# fscrypt hält Schutz und Policy in .fscrypt auf dem Dateisystem des Ordners; speicher.py nimmt dafür / an.
[ "$(stat -c %d "$SP")" = "$(stat -c %d /)" ] || SPEICHER_FEHLER="${SPEICHER_FEHLER:-$SP liegt nicht auf /}"

# --- Auslagerung in komprimierten Arbeitsspeicher (zram, PLAN.md 3o) ---------
# Ohne Auslagerung beendete der Kernel bei vollem Speicher Seitenprozesse („Seite beendet“, Anzeige-VM 7.–9.12.: 4 GB,
# 4K mit 150 %, sieben bis acht Fenster). systemd-zram-generator legt bei jedem Start /dev/zram0 als Swap an (zstd,
# Größe in systemd/zram-generator.conf), nie auf der Platte; hier zusätzlich sofort, ohne Neustart. Vor dem
# Werbeblocker (apt braucht die Namensauflösung). Geht etwas schief, läuft der Rest weiter, install.sh endet mit Fehler.
ZRAM_FEHLER=""
if ! dpkg-query -W -f '${db:Status-Abbrev}' systemd-zram-generator 2>/dev/null | grep -q '^ii'; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends -o DPkg::Lock::Timeout=300 \
    systemd-zram-generator >/dev/null || ZRAM_FEHLER="apt-get install systemd-zram-generator fehlgeschlagen"
fi
install -o root -g root -m 0644 "$SRC/systemd/zram-generator.conf" /etc/systemd/zram-generator.conf
if [ -z "$ZRAM_FEHLER" ]; then
  systemctl daemon-reload
  systemctl start dev-zram0.swap || ZRAM_FEHLER="dev-zram0.swap startet nicht"
fi

# --- Schriften für Websites (PLAN.md 3zf) ------------------------------------
# Bis 20.12. bekam jede Website DejaVu Sans, wo ihre Schrift fehlte (Arial, Helvetica, system-ui, sans-serif …), und
# Emoji schwarz-weiß. fonts-liberation: maßgleiche Ersatzschriften für Arial, Helvetica, Times New Roman, Courier New;
# fonts-noto-color-emoji: farbige Emoji; die Regeln (Inter für sans-serif und die Systemschriften von Mac und Windows)
# in systemd/fontconfig-onehumanity.conf. Vor dem Werbeblocker (apt braucht die Namensauflösung). Geht apt schief,
# läuft der Rest weiter und install.sh meldet es; Websites sehen dann aus wie bisher.
SCHRIFT_FEHLER=""
for PAKET in fonts-liberation fonts-noto-color-emoji; do
  if ! dpkg-query -W -f '${db:Status-Abbrev}' "$PAKET" 2>/dev/null | grep -q '^ii'; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends -o DPkg::Lock::Timeout=300 "$PAKET" \
      >/dev/null || SCHRIFT_FEHLER="${SCHRIFT_FEHLER}apt-get install $PAKET fehlgeschlagen; "
  fi
done
install -o root -g root -m 0644 "$SRC/systemd/fontconfig-onehumanity.conf" /etc/fonts/conf.d/52-onehumanity.conf

# --- Werbeblocker: DNS-Sperre mit den uBlock-Standardlisten -----------------
# Programme -> dnsmasq 127.0.0.53:53 (Sperrliste) -> systemd-resolved 127.0.0.3:53 -> Internet
# Ausnahme (A4): die GitHub-Hosts des App-Stores -> dnsmasq 127.0.0.4:53 (onehumanity-os-dns-github.service,
# trägt ihre Adressen in die nft-Sets der Netzsperre des Daemons ein) -> resolved -> Internet
command -v dnsmasq >/dev/null || { echo "install.sh: Paket dnsmasq-base fehlt" >&2; exit 1; }
getent passwd onehumanity-filter >/dev/null || \
  useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin onehumanity-filter
WB=/var/lib/onehumanity-os-werbeblocker
install -d -o onehumanity-filter -g onehumanity-filter -m 0755 "$WB"
[ -f "$WB/sperrliste.conf" ] || install -o onehumanity-filter -g onehumanity-filter -m 0644 /dev/null "$WB/sperrliste.conf"
# resolved gibt 127.0.0.53 an dnsmasq ab und lauscht selbst nur noch auf 127.0.0.3.
# /etc/resolv.conf zeigt auf resolveds feste Datei /usr/lib/systemd/resolv.conf (Modus "static":
# nameserver 127.0.0.53). Eine eigene Datei übernähme resolved als Upstream ("foreign"-Modus,
# Schleife); stub-resolv.conf enthält ohne Stub die echten Upstream-Server (Modus "uplink", umgeht die Sperre).
install -d -m 0755 /etc/systemd/resolved.conf.d
printf '[Resolve]\nDNSStubListener=no\nDNSStubListenerExtra=127.0.0.3\n' > /etc/systemd/resolved.conf.d/20-onehumanity-os-werbeblocker.conf
ln -sfn ../usr/lib/systemd/resolv.conf /etc/resolv.conf
# Nur noch über DNS (dnsmasq) auflösen, nicht direkt über resolved (nss-resolve):
# sonst ginge jede Anfrage an der Sperrliste vorbei.
sed -i -E 's/^hosts:.*/hosts:          files myhostname dns/' /etc/nsswitch.conf
systemctl restart systemd-resolved.service

# --- Startbild: Herz + runder Fortschrittsbalken statt Kernel-Meldungen -----
if command -v plymouth >/dev/null && [ -d "$SRC/startbild" ]; then
  T=/usr/share/plymouth/themes/onehumanity
  install -d -o root -g root -m 0755 "$T"
  install -o root -g root -m 0644 "$SRC/startbild/onehumanity.plymouth" "$SRC/startbild/onehumanity.script" "$T/"
  python3 -I "$SRC/startbild/bilder.py" "$T"
  chmod 0644 "$T"/*.png
  printf '[Daemon]\nTheme=onehumanity\nShowDelay=0\nDeviceTimeout=8\n' > /etc/plymouth/plymouthd.conf
  # Kernel-Zeile: still, mit Startbild; GRUB-Menü nicht zeigen
  install -d -m 0755 /etc/default/grub.d
  printf '%s\n' '# onehumanity-os: Startbild statt Kernel-Meldungen' \
    'GRUB_CMDLINE_LINUX_DEFAULT="quiet splash loglevel=3 rd.udev.log_level=3 vt.global_cursor_default=0 plymouth.ignore-serial-consoles"' \
    'GRUB_TIMEOUT=0' 'GRUB_TIMEOUT_STYLE=hidden' 'GRUB_RECORDFAIL_TIMEOUT=0' > /etc/default/grub.d/90-onehumanity-os.cfg
  # GRUB schreibt sonst "Loading Linux …" / "Loading initial ramdisk …" auf den Bildschirm.
  # Debian setzt quiet_boot fest auf 0; 10_linux ist eine Conffile (lokale Änderung bleibt bei
  # Updates erhalten, dpkg fragt bzw. unattended-upgrades behält sie). Ein GRUB-"function echo"
  # überdeckt den eingebauten Befehl nicht (in der VM getestet).
  sed -i 's/^quiet_boot="0"$/quiet_boot="1"/' /etc/grub.d/10_linux
  update-initramfs -u >/dev/null 2>&1 || echo "install.sh: update-initramfs fehlgeschlagen" >&2
  update-grub >/dev/null 2>&1 || echo "install.sh: update-grub fehlgeschlagen" >&2
else
  echo "install.sh: plymouth fehlt – kein Startbild" >&2
fi

# --- F5: WLAN-Dienst iwd nur auf Geräten mit WLAN starten ------------------
if [ -f /usr/lib/systemd/system/iwd.service ]; then
  install -d -m 0755 /etc/systemd/system/iwd.service.d
  printf '[Unit]\nConditionPathExistsGlob=/sys/class/ieee80211/*\n' > /etc/systemd/system/iwd.service.d/10-onehumanity-os.conf
  systemctl enable iwd.service >/dev/null 2>&1 || true
fi

# --- Updater U1: Debian-Updates (PLAN.md 3g) --------------------------------
# unattended-upgrades bleibt; die eigene apt-Datei kommt nach Debians 50unattended-upgrades und erlaubt nur
# trixie, trixie-updates und trixie-security. Timer: 5 bzw. 10 min nach dem Start, dann alle 6 h; im Akkubetrieb
# erst ab 30 %. policy-rc.d: Updates starten seatd und unsere Dienste nicht neu (die Sitzung bleibt).
install -o root -g root -m 0644 "$SRC/systemd/apt/52onehumanity-os" /etc/apt/apt.conf.d/52onehumanity-os
for t in apt-daily apt-daily-upgrade; do
  install -d -m 0755 "/etc/systemd/system/$t.timer.d" "/etc/systemd/system/$t.service.d"
  install -o root -g root -m 0644 "$SRC/systemd/apt/$t.timer.conf" "/etc/systemd/system/$t.timer.d/10-onehumanity-os.conf"
  install -o root -g root -m 0644 "$SRC/systemd/apt/apt-dienst.conf" "/etc/systemd/system/$t.service.d/10-onehumanity-os.conf"
done
install -o root -g root -m 0755 "$SRC/systemd/apt/policy-rc.d" /usr/sbin/policy-rc.d

systemctl daemon-reload
systemctl enable seatd.service onehumanity-os-starter.service onehumanity-os-selbsttest.service onehumanity-os-dns-github.service \
  onehumanity-os-dns.service onehumanity-os-werbeblocker.timer onehumanity-os-einstellungen.service \
  onehumanity-os-programme.socket >/dev/null
systemctl restart onehumanity-os-einstellungen.service
# Programm-Dienst (3i): nur der Socket läuft; den Dienst startet systemd bei Bedarf. Einen laufenden alten Dienst
# anhalten, damit die nächste Anfrage den neuen Code trifft: Läuft gerade apt, beendet er sich erst danach (SIGTERM,
# KillMode=process, höchstens TimeoutStopSec); der Socket bleibt und nimmt Anfragen weiter an.
systemctl start onehumanity-os-programme.socket
systemctl stop onehumanity-os-programme.service 2>/dev/null
systemctl restart onehumanity-os-dns-github.service
systemctl restart onehumanity-os-dns.service
systemctl start onehumanity-os-werbeblocker.timer
# Erste Liste gleich laden (braucht Netz; schlägt es fehl, holt der Timer es nach)
systemctl start onehumanity-os-werbeblocker.service || echo "install.sh: Filterlisten noch nicht geladen, Timer versucht es erneut" >&2
# Schriften fehlen: nur melden, das Gerät läuft wie bisher
[ -z "$SCHRIFT_FEHLER" ] || echo "install.sh: Schriften: $SCHRIFT_FEHLER" >&2
[ -z "$ZRAM_FEHLER" ] || { echo "install.sh: zram: $ZRAM_FEHLER" >&2
  [ -z "$SPEICHER_FEHLER" ] || echo "install.sh: Speicher für Anmeldungen: $SPEICHER_FEHLER" >&2
  [ -z "$COG_FEHLER" ] || echo "install.sh: cog: $COG_FEHLER" >&2; exit 1; }
[ -z "$SPEICHER_FEHLER" ] || { echo "install.sh: Speicher für Anmeldungen: $SPEICHER_FEHLER" >&2
  [ -z "$COG_FEHLER" ] || echo "install.sh: cog: $COG_FEHLER" >&2; exit 1; }
[ -z "$COG_FEHLER" ] || { echo "install.sh: cog: $COG_FEHLER" >&2; exit 1; }
echo "Installiert (Profil $PROFIL)"
