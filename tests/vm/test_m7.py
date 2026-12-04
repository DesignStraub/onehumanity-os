#!/usr/bin/env python3
"""M7: Autostart auf tty1 nach einem Neustart, Messwerte. Als root in der VM.

Erwartet einen frischen Systemstart (make vm-test startet die VM vorher neu).
Schreibt Messwerte nach /var/tmp/onehumanity-os-artifacts/m7-messwerte.txt.
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (ARTIFACTS, TEST, check, ctl, finish, info, screenshot, sh,  # noqa: E402
                 shell_windows, start_probe_server, tiles, wait_painted, wait_until)

OUT = "Virtual-1"
PSS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pss.py")
lines = []


def note(text):
    lines.append(text)
    info(text)


def run(args):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True).stdout.strip()


def meminfo():
    vals = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":")
            vals[k] = int(v.split()[0])
    return (vals["MemTotal"] - vals["MemAvailable"]) / 1024.0


def measure(label):
    # Seiten zur Ruhe kommen lassen, Seitencache leeren, dann messen.
    sh(["sync"])
    with open("/proc/sys/vm/drop_caches", "w") as f:
        f.write("3\n")
    wait_until(lambda: False, 3)
    pss = float(run(["python3", PSS, "--user", "one"]))
    note("RAM %-10s System belegt %6.0f MiB | Oberfläche (PSS Benutzer one) %6.0f MiB" % (label, meminfo(), pss))


def main():
    print("M7 – Autostart auf tty1")
    check("onehumanity-os-session ist aktiviert (enabled)", run(["systemctl", "is-enabled", "onehumanity-os-session"]) == "enabled")
    check("onehumanity-os-session läuft nach dem Neustart",
          wait_until(lambda: run(["systemctl", "is-active", "onehumanity-os-session"]) == "active", 30))
    check("keine Anmeldeaufforderung auf tty1 (getty@tty1 inaktiv)",
          run(["systemctl", "is-active", "getty@tty1"]) != "active")
    check("kein Display-Manager installiert",
          not any(os.path.exists("/usr/sbin/" + d) for d in ("gdm3", "lightdm", "sddm", "greetd")))
    check("Headless-Testdienst läuft nicht", run(["systemctl", "is-active", "onehumanity-os-headless"]) != "active")
    # E2: Sitzung ohne PAM/logind, Grafik und Eingabe über seatd (eigene cgroup für die Netzsperre).
    check("seatd läuft", run(["systemctl", "is-active", "seatd"]) == "active")
    sway = run(["pgrep", "-u", "one", "-x", "sway"]).split()
    with open("/proc/%s/environ" % (sway[0] if sway else "self"), "rb") as f:
        env = f.read().split(b"\0")
    check("Sway nutzt seatd (LIBSEAT_BACKEND=seatd)", sway and b"LIBSEAT_BACKEND=seatd" in env)
    check("Sway auf dem echten Bildschirm über DRM (kein headless)",
          sway and b"WLR_BACKENDS=headless" not in env)
    rc, out, _ = sh(["sudo", "-n", "true"], user="one")
    check("Benutzer one hat kein sudo", rc != 0)
    daemon = run(["pgrep", "-u", "one", "-f", "python3 -E -s -B -m onehumanity_os"])
    check("Daemon läuft als one", daemon != "", daemon)
    wins = wait_until(lambda: shell_windows(), 30) or []
    check("Shell sichtbar auf dem echten Bildschirm (%s, 1280x40)" % OUT,
          any(w["output"] == OUT and w["rect"] == (0, 748, 1280, 52) for w in wins), wins)

    # Startzeit
    log = run(["journalctl", "-b", "-t", "onehumanity-os", "-o", "cat", "--no-pager"])
    m = re.search(r"Erste Shell-Anfrage an die API: ([0-9.]+) s nach Systemstart", log)
    check("Startzeit bis zur Shell im Log", m is not None)
    if m:
        note("Start bis zur Shell (erste API-Anfrage der Shell, ab Kernelstart): %s s" % m.group(1))
    note("systemd-analyze: " + run(["systemd-analyze", "time"]).replace("\n", " "))
    note("Pakete installiert: %s" % run(["sh", "-c", "dpkg-query -W -f '${db:Status-Abbrev}\\n' | grep -c '^ii'"]))
    screenshot("m7-1-nach-start", OUT)

    # RAM bei 0, 1 und 4 Kacheln (lokale Testseiten, damit die Zahlen vergleichbar bleiben)
    start_probe_server()
    for tid in list(tiles()):
        ctl("close", tid)
    wait_until(lambda: not tiles(), 10)
    ctl("layout", "halves")
    measure("0 Kacheln")
    ctl("open", TEST + "/A.html")
    wait_until(lambda: all(t["ready"] for t in tiles().values()) and len(tiles()) == 1, 15)
    check("Kachel A sichtbar und gezeichnet", wait_painted(OUT))
    measure("1 Kachel")
    screenshot("m7-2-eine-kachel", OUT)
    ctl("layout", "quarters")
    for c in "BCD":
        ctl("open", TEST + "/%s.html" % c)
    check("vier Kacheln bereit", wait_until(lambda: len(tiles()) == 4 and all(t["ready"] for t in tiles().values()), 20))
    check("vier Kacheln gezeichnet", wait_painted(OUT))
    measure("4 Kacheln")
    screenshot("m7-3-vier-kacheln", OUT)

    for tid in list(tiles()):
        ctl("close", tid)
    ctl("layout", "halves")
    sh(["systemctl", "stop", "onehumanity-os-probe"])
    os.makedirs(ARTIFACTS, exist_ok=True)
    with open(os.path.join(ARTIFACTS, "m7-messwerte.txt"), "w") as f:
        f.write("\n".join(lines) + "\n")
    info("Messwerte: artifacts/m7-messwerte.txt")
    finish()


if __name__ == "__main__":
    main()
