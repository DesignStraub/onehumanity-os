#!/usr/bin/env python3
"""Voller Speicher (PLAN.md 3o): Der Kernel lagert in komprimierten Arbeitsspeicher aus (zram), statt Seitenprozesse
zu beenden. Als root in der VM (Profil dev, 4 GB), Testserver auf 8099.

Befund vom 7.–9.12. (Journal der Anzeige-VM): Ohne Auslagerung beendete der Kernel bei vollem Speicher Seitenprozesse
(je 230–900 MB belegt, einmal 20 in zehn Minuten); die Fenster zeigten „Seite beendet“. In der Test-VM nachgestellt mit den
Fenstern vom 9.12. bei 4K und 150 %: ohne zram ein Abbruch beim siebten Fenster, mit zram keiner.

Geprüft:
- /proc/swaps: zram aktiv (systemd-zram-generator, install.sh), keine Auslagerung auf die Platte (dort lägen Seiten
  der Kacheln unverschlüsselt). zstd, höchstens so groß wie der Arbeitsspeicher.
- Sechs Kacheln belegen je 450 MiB (/speicher.html, gut komprimierbar), zusammen mehr, als frei ist: kein OOM-Kill,
  alle sechs melden sich weiter und haben ihre 450 MiB, zram ist belegt.
Gegenprobe (von Hand, 10.12.): mit swapoff beendet der Kernel dabei Seitenprozesse.
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, info, reports, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, tiles, wait_until)

KACHELN, MIB = 6, 450


def oom_kills():
    rc, out, _ = sh(["journalctl", "-k", "-b", "--no-pager", "-o", "cat"])
    return re.findall(r"Out of memory: Killed process \d+ \((\S+)\)", out)


def meminfo():
    m = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            m[k] = int(v.split()[0]) // 1024
    return m


def main():
    print("Voller Speicher: Auslagerung in zram statt Abbruch (PLAN.md 3o)")
    with open("/proc/swaps") as f:
        zeilen = f.read().splitlines()[1:]
    zram = [z.split() for z in zeilen if z.startswith("/dev/zram")]
    check("zram als Auslagerung aktiv", zram, zeilen)
    check("keine Auslagerung auf die Platte", len(zram) == len(zeilen), zeilen)
    try:
        with open("/sys/block/zram0/comp_algorithm") as f:
            algo = f.read()
    except OSError:
        algo = ""
    check("  zstd", "[zstd]" in algo, algo)
    m = meminfo()
    check("  höchstens so groß wie der Arbeitsspeicher", 0 < m["SwapTotal"] <= m["MemTotal"],
          "%d MiB Swap, %d MiB RAM" % (m["SwapTotal"], m["MemTotal"]))

    restart_service()
    start_probe_server()
    vorher = len(oom_kills())
    m = meminfo()
    info("Frei vor dem Test: %d MiB, %d Kacheln zu je %d MiB" % (m["MemAvailable"], KACHELN, MIB))
    for _i in range(KACHELN):
        rc, t = ctl("open", TEST + "/speicher.html?mb=%d" % MIB)
        check("Kachel geöffnet", rc == 0 and isinstance(t, dict) and t.get("id"), t)
        time.sleep(1.0)

    def voll():
        letzte = {}
        for x in reports():
            if x.get("seite") == "speicher":
                letzte[x.get("lade")] = x
        return [x for x in letzte.values() if x.get("fertig") == "1" and int(x.get("mb", 0)) == MIB]
    fertig = wait_until(lambda: len(voll()) >= KACHELN, 180, step=1.0)
    check("alle %d Kacheln haben ihre %d MiB" % (KACHELN, MIB), fertig, len(voll()))
    time.sleep(5)
    m = meminfo()
    belegt = m["SwapTotal"] - m["SwapFree"]
    info("Danach: frei %d MiB, zram belegt %d MiB" % (m["MemAvailable"], belegt))
    neu = oom_kills()[vorher:]
    check("kein Seitenprozess vom Kernel beendet (OOM)", not neu, neu)
    check("zram ist belegt (der Kernel hat ausgelagert)", belegt > 0, belegt)
    stand = {x.get("lade"): int(x.get("n", 0)) for x in reports() if x.get("seite") == "speicher"}
    time.sleep(4)
    weiter = {x.get("lade"): int(x.get("n", 0)) for x in reports() if x.get("seite") == "speicher"}
    lebend = [k for k in weiter if weiter[k] > stand.get(k, 0)]
    check("alle %d Seiten melden sich weiter" % KACHELN, len(lebend) >= KACHELN, (stand, weiter))
    screenshot("speicher-voll")
    for tid in list(tiles()):
        ctl("close", tid)
    finish()


if __name__ == "__main__":
    main()
