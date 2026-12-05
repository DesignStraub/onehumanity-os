#!/bin/sh
# One Humanity OS (Updater U1): Paket-Updates dürfen die Dienste der laufenden Sitzung nicht anhalten oder neu
# starten – seatd (Sway bekommt Bildschirm und Eingabe darüber) und die eigenen onehumanity-os-*-Dienste.
# Das Paket wird trotzdem installiert; die neue Version wirkt nach dem nächsten Neustart.
# Aufruf durch invoke-rc.d und deb-systemd-invoke: policy-rc.d [--quiet] <Dienst> <Aktionen> [<Runlevel>]
# Antwort: 0 = erlaubt, 101 = verboten. systemctl selbst fragt hier nicht nach.
[ "${1:-}" = "--quiet" ] && shift
[ "${1:-}" = "--list" ] && exit 0
dienst="${1%.service}"
case "$dienst" in
  seatd|onehumanity-os-*) ;;
  *) exit 0 ;;
esac
for aktion in ${2:-}; do
  case "$aktion" in
    stop|restart|reload|force-reload|try-restart|force-stop|restart-if-running) exit 101 ;;
  esac
done
exit 0
