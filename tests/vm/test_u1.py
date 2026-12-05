#!/usr/bin/env python3
"""Updater U1 (PLAN.md 3g): Debian-Teil. Als root in der VM (Profil dev).

Geprüft von außen:
- Eigene apt-Datei nach Debians 50unattended-upgrades: unattended-upgrades nennt genau trixie, trixie-updates und
  trixie-security als erlaubte Quellen (kein forky, keine backports); kein automatischer Neustart.
- Timer: apt-daily 5 min nach dem Start, apt-daily-upgrade nach 10 min, beide dann alle 6 h, kein Kalender.
- Akku-Bedingung statt ConditionACPower: In der VM (kein Akku) sagt sie „laden“. unattended-upgrades prüft den
  Akku nicht selbst (OnlyOnACPower aus), die Regel steht nur an einer Stelle.
- Die Timer können mitten in den Test fallen: Vor unattended-upgrade und apt-get wartet der Test, bis die
  apt-Dienste ruhen.
- policy-rc.d: Ein Paket-Update startet seatd nicht neu – deb-systemd-invoke (wie im postinst von seatd) und eine
  echte Neuinstallation von seatd lassen seatd und die laufende Sitzung (tty1) in Ruhe. Zum Nachweis der Gefahr:
  ein direkter Neustart von seatd (systemctl fragt policy-rc.d nicht) beendet die Sitzung.
Aufräumen: Sitzung auf tty1 läuft wieder.
"""
import os
import re
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import SERVICE, check, finish, info, sh, wait_until  # noqa: E402

LIB = "/usr/local/lib/onehumanity-os/aktuell"
SITZUNG = "onehumanity-os-session"


def wert(einheit, eigenschaft):
    return sh(["systemctl", "show", einheit, "-p", eigenschaft, "--value"])[1].strip()


def main_pid(einheit):
    try:
        return int(wert(einheit, "MainPID") or 0)
    except ValueError:
        return 0


def sway_pid():
    """sway der Sitzung auf tty1 (Benutzer one)."""
    rc, out, _ = sh(["pgrep", "-u", "one", "-x", "sway"])
    p = out.split()
    return int(p[0]) if len(p) == 1 else None


def lebt(pid):
    return pid is not None and os.path.exists("/proc/%d" % pid)


def sitzung_starten():
    sh(["systemctl", "stop", SERVICE])
    sh(["systemctl", "reset-failed", SITZUNG])
    sh(["systemctl", "start", SITZUNG])
    return wait_until(lambda: wert(SITZUNG, "ActiveState") == "active" and sway_pid(), 30)


def apt_ruhig(grenze=900):
    """Wartet, bis apt-daily und apt-daily-upgrade nicht laufen. Ihre Timer (5 und 10 min nach dem Start) fallen
    leicht in einen Testlauf; unattended-upgrade und apt-get brauchen dieselben Sperren."""
    t0 = time.monotonic()
    ruhig = wait_until(lambda: all(wert(d, "ActiveState") in ("inactive", "failed")
                                   for d in ("apt-daily.service", "apt-daily-upgrade.service")), grenze, step=2)
    check("apt-Dienste ruhen (gewartet %.0f s)" % (time.monotonic() - t0), ruhig)


def datei(pfad, modus):
    try:
        st = os.stat(pfad)
    except OSError:
        return False
    return st.st_uid == 0 and stat.S_IMODE(st.st_mode) == modus


def quellen_und_timer():
    for pfad, modus in (("/etc/apt/apt.conf.d/52onehumanity-os", 0o644), ("/usr/sbin/policy-rc.d", 0o755),
                        ("/etc/systemd/system/apt-daily.timer.d/10-onehumanity-os.conf", 0o644),
                        ("/etc/systemd/system/apt-daily-upgrade.timer.d/10-onehumanity-os.conf", 0o644),
                        ("/etc/systemd/system/apt-daily.service.d/10-onehumanity-os.conf", 0o644),
                        ("/etc/systemd/system/apt-daily-upgrade.service.d/10-onehumanity-os.conf", 0o644)):
        check("installiert: %s (root, %o)" % (pfad, modus), datei(pfad, modus))
    out = sh(["apt-config", "dump", "Unattended-Upgrade::Origins-Pattern"])[1]
    muster = re.findall(r'^Unattended-Upgrade::Origins-Pattern:: "([^"]+)";', out, re.M)
    check("apt-config: genau drei Muster (Debians Liste ersetzt)", muster == [
        "origin=Debian,codename=${distro_codename},label=Debian",
        "origin=Debian,codename=${distro_codename}-updates,label=Debian",
        "origin=Debian,codename=${distro_codename}-security,label=Debian-Security"], out)
    reboot = sh(["apt-config", "dump", "Unattended-Upgrade::Automatic-Reboot"])[1]
    check("kein automatischer Neustart", 'Automatic-Reboot "false";' in reboot, reboot)
    netz = sh(["apt-config", "dump", "Unattended-Upgrade::OnlyOnACPower"])[1]
    check("Akku-Regel nur in der ExecCondition (OnlyOnACPower aus)", 'OnlyOnACPower "false";' in netz, netz)
    apt_ruhig()
    t0 = time.monotonic()
    rc, out, err = sh(["env", "LC_ALL=C.UTF-8", "unattended-upgrade", "--dry-run", "--debug"], timeout=300)
    m = re.search(r"Allowed origins are: (.*)", out + err)
    erlaubt = m.group(1).strip().split(", ") if m else []
    info("unattended-upgrade --dry-run: rc %d, %.0f s" % (rc, time.monotonic() - t0))
    check("unattended-upgrade --dry-run nennt genau trixie, trixie-updates, trixie-security", erlaubt == [
        "origin=Debian,codename=trixie,label=Debian",
        "origin=Debian,codename=trixie-updates,label=Debian",
        "origin=Debian,codename=trixie-security,label=Debian-Security"], (rc, erlaubt, (out + err)[-800:]))
    for einheit, start in (("apt-daily.timer", "5min"), ("apt-daily-upgrade.timer", "10min")):
        mono, kal = wert(einheit, "TimersMonotonic"), wert(einheit, "TimersCalendar")
        check("%s: %s nach dem Start, dann alle 6 h, kein Kalender" % (einheit, start),
              ("OnBootUSec=%s ;" % start) in mono and "OnUnitActiveUSec=6h ;" in mono and kal == "",
              (mono, kal))
    for einheit in ("apt-daily.service", "apt-daily-upgrade.service"):
        cond = wert(einheit, "ExecCondition")
        check("%s: Akku-Bedingung als ExecCondition" % einheit, "onehumanity_os.apt_bedingung" in cond, cond)
        rc, inhalt, _ = sh(["systemctl", "cat", einheit])
        check("%s: Debians ConditionACPower=true zurückgesetzt" % einheit,
              re.search(r"^ConditionACPower=$", inhalt, re.M) is not None, inhalt[-400:])
    rc, out, _ = sh(["sh", "-c", "cd %s && exec /usr/bin/python3 -E -s -B -m onehumanity_os.apt_bedingung" % LIB])
    check("Akku-Bedingung in der VM (kein Akku): laden (Exit 0)", rc == 0, (rc, out))


def sitzung_bleibt():
    if not sitzung_starten():
        check("Sitzung auf tty1 läuft (sway)", False, wert(SITZUNG, "ActiveState"))
        return
    time.sleep(3)
    sway, seatd = sway_pid(), main_pid("seatd.service")
    check("Sitzung auf tty1 läuft (sway %s, seatd %s)" % (sway, seatd), lebt(sway) and seatd > 0)

    # wie im postinst von seatd bei einem Update: deb-systemd-invoke restart
    rc, out, err = sh(["deb-systemd-invoke", "restart", "seatd.service"])
    time.sleep(5)
    check("deb-systemd-invoke restart seatd: policy-rc.d verbietet es (101)", rc == 0 and "returned 101" in err,
          (rc, err))
    check("... seatd und sway laufen weiter (gleiche PIDs)",
          main_pid("seatd.service") == seatd and lebt(sway) and sway_pid() == sway,
          (main_pid("seatd.service"), sway_pid()))

    # echtes Update-Verhalten: seatd neu installieren (prerm, postinst mit alter Version -> restart)
    apt_ruhig()
    t0 = time.monotonic()
    rc, out, err = sh(["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "-o", "DPkg::Lock::Timeout=300",
                       "install", "--reinstall", "-y", "-q", "seatd"], timeout=400)
    info("apt-get install --reinstall seatd: rc %d, %.0f s" % (rc, time.monotonic() - t0))
    time.sleep(5)
    check("seatd neu installiert", rc == 0, (out + err)[-600:])
    check("... seatd und sway laufen weiter (gleiche PIDs)",
          main_pid("seatd.service") == seatd and lebt(sway) and sway_pid() == sway,
          (main_pid("seatd.service"), sway_pid()))

    # Nachweis der Gefahr ohne policy-rc.d: systemctl startet seatd neu (Requires= reißt die Sitzung mit)
    sh(["systemctl", "restart", "seatd.service"])
    weg = wait_until(lambda: not lebt(sway), 15)
    check("Nachweis: direkter Neustart von seatd beendet die Sitzung (sway %d weg)" % sway, weg, sway_pid())
    check("Sitzung startet danach wieder", sitzung_starten(), wert(SITZUNG, "ActiveState"))


def main():
    print("U1 – Updater: Debian-Updates, Timer, Sitzung schützen")
    try:
        quellen_und_timer()
        sitzung_bleibt()
    finally:
        if not (wert(SITZUNG, "ActiveState") == "active" and sway_pid()):
            sitzung_starten()
        check("aufgeräumt: Sitzung auf tty1 läuft", wert(SITZUNG, "ActiveState") == "active" and lebt(sway_pid()))
    finish()


if __name__ == "__main__":
    main()
