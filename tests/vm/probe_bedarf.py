#!/usr/bin/env python3
"""Probe: Speicher und CPU des ganzen Systems (PLAN.md 3ze). Als root in der VM, ändert nichts.

  python3 probe_bedarf.py [--cpu SEK] [--json DATEI] [--name TEXT] [--einzeln]   Übersicht je Gruppe
  python3 probe_bedarf.py --karten PID                                 größte Speicherbereiche eines Prozesses

Speicher als PSS: Geteilte Seiten (Bibliotheken) zählen anteilig, die Summe ist also der echte Bedarf; RSS zählte
WebKit und Mesa in jedem Prozess ganz. Gruppen: jedes cog mit seinen Kindern (Web-, Netz-, Hilfsprozesse), benannt
nach der Adresse, Kacheln an ihrer cgroup erkannt; Daemon, Sway, Dienste; der Rest einzeln nach Namen.
"""
import json
import os
import sys
import time
import urllib.parse

HZ = os.sysconf("SC_CLK_TCK")


def lies(pfad):
    try:
        with open(pfad, "rb") as f:
            return f.read()
    except OSError:
        return b""


def meminfo():
    m = {}
    for z in lies("/proc/meminfo").decode().splitlines():
        k, _, v = z.partition(":")
        if v.split():
            m[k] = int(v.split()[0])                     # kB
    return m


def zram():
    """(Daten unkomprimiert, belegt) in kB über alle zram-Geräte."""
    roh = belegt = 0
    for d in sorted(os.listdir("/sys/block")):
        if d.startswith("zram"):
            f = lies("/sys/block/%s/mm_stat" % d).split()
            if len(f) >= 3:
                roh += int(f[0]) // 1024
                belegt += int(f[2]) // 1024
    return roh, belegt


def prozesse():
    ps = {}
    for n in os.listdir("/proc"):
        if not n.isdigit():
            continue
        pid = int(n)
        stat = lies("/proc/%d/stat" % pid).decode(errors="replace")
        cmd = [c.decode(errors="replace") for c in lies("/proc/%d/cmdline" % pid).split(b"\0") if c]
        if not stat or not cmd:
            continue                                     # beendet oder Kernel-Thread
        r = stat.rfind(")")
        f = stat[r + 2:].split()
        roll = {}
        for z in lies("/proc/%d/smaps_rollup" % pid).decode(errors="replace").splitlines()[1:]:
            k, _, v = z.partition(":")
            if v.split():
                roll[k.strip()] = int(v.split()[0])
        cg = lies("/proc/%d/cgroup" % pid).decode(errors="replace").strip().rpartition("::")[2]
        ps[pid] = {"pid": pid, "ppid": int(f[1]), "comm": stat[stat.find("(") + 1:r], "cmd": cmd,
                   "cpu": int(f[11]) + int(f[12]), "threads": int(f[17]), "cgroup": cg,
                   "pss": roll.get("Pss", 0), "rss": roll.get("Rss", 0), "swap": roll.get("SwapPss", 0),
                   "uss": roll.get("Private_Clean", 0) + roll.get("Private_Dirty", 0)}
    return ps


def cog_name(p):
    """Name eines cog nach seiner Adresse: System-Seiten nach der Datei, Websites nach dem Host."""
    for a in p["cmd"][1:]:
        if "://" in a and not a.startswith("-"):
            u = urllib.parse.urlsplit(a)
            if u.scheme in ("http", "https") and u.hostname in ("127.0.0.1", "localhost") and u.port == 7777:
                datei = u.path.rsplit("/", 1)[-1] or "index"
                return datei[:-5] if datei.endswith(".html") else datei
            if u.scheme == "oneapp":
                return "App " + (u.hostname or "?")
            return u.hostname or a[:40]
    return "cog ?"


def gruppe(ps, pid):
    """Gruppe eines Prozesses: das nächste cog unter den Vorfahren, sonst ein fester Name oder sein eigener."""
    p, q = ps[pid], ps[pid]
    for _ in range(12):
        if q["comm"] == "cog":
            art = "Kachel" if "/web/tile-" in q["cgroup"] else "System-Seite"
            return "%s: %s [%d]" % (art, cog_name(q), q["pid"])
        if q["ppid"] not in ps:
            break
        q = ps[q["ppid"]]
    c = " ".join(p["cmd"])
    if p["comm"] == "sway" or p["comm"].startswith("swaybg"):
        return "Sway"
    if "-m onehumanity_os" in c and "netguard" not in c:
        return "Daemon"
    if "einstellungen_dienst" in c:
        return "Einstellungs-Dienst"
    if "programme_dienst" in c:
        return "Programm-Dienst"
    if "probe_server" in c or "probe_bedarf" in c:
        return "(Test)"
    return "System: " + p["comm"]


def summen(ps):
    g = {}
    for pid in ps:
        n = gruppe(ps, pid)
        e = g.setdefault(n, {"pss": 0, "uss": 0, "swap": 0, "rss": 0, "threads": 0, "prozesse": 0, "pids": []})
        for k in ("pss", "uss", "swap", "rss", "threads"):
            e[k] += ps[pid][k]
        e["prozesse"] += 1
        e["pids"].append(pid)
    return g


def uebersicht(cpu_sek, name, json_pfad, einzeln=False):
    vorher = prozesse()
    t0 = time.monotonic()
    if cpu_sek:
        time.sleep(cpu_sek)
    ps = prozesse()
    dt = time.monotonic() - t0
    g = summen(ps)
    for n, e in g.items():
        ticks = sum(ps[p]["cpu"] - vorher[p]["cpu"] for p in e["pids"] if p in vorher)
        e["cpu_prozent"] = round(100.0 * ticks / HZ / dt, 1) if cpu_sek else None
    m = meminfo()
    roh, belegt = zram()
    gesamt = {"MemTotal": m["MemTotal"], "benutzt": m["MemTotal"] - m["MemAvailable"],
              "Cached": m.get("Cached", 0), "Shmem": m.get("Shmem", 0), "zram_daten": roh, "zram_belegt": belegt,
              "pss_summe": sum(e["pss"] for e in g.values()), "prozesse": len(ps),
              "threads": sum(e["threads"] for e in g.values())}
    print("== %s ==" % (name or time.strftime("%H:%M:%S")))
    print("RAM %d MiB, benutzt %d MiB (ohne Cache), Cache %d MiB, Shmem %d MiB, zram %d MiB Daten in %d MiB"
          % tuple(x // 1024 for x in (gesamt["MemTotal"], gesamt["benutzt"], gesamt["Cached"], gesamt["Shmem"],
                                      roh, belegt)))
    print("Prozesse %d, Threads %d, PSS-Summe %d MiB%s" % (
        gesamt["prozesse"], gesamt["threads"], gesamt["pss_summe"] // 1024,
        ", CPU über %.0f s" % dt if cpu_sek else ""))
    print("%-40s %8s %8s %8s %6s %5s %7s" % ("Gruppe", "PSS MiB", "USS MiB", "Swap MiB", "Proz.", "Thr.", "CPU %"))
    for n, e in sorted(g.items(), key=lambda kv: -kv[1]["pss"]):
        if e["pss"] < 1024 and not (e["cpu_prozent"] or 0) >= 0.5:
            continue
        print("%-40s %8.1f %8.1f %8.1f %6d %5d %7s" % (
            n[:40], e["pss"] / 1024, e["uss"] / 1024, e["swap"] / 1024, e["prozesse"], e["threads"],
            "" if e["cpu_prozent"] is None else "%.1f" % e["cpu_prozent"]))
        if einzeln and n.startswith(("Kachel", "System-Seite")):
            for pid in sorted(e["pids"], key=lambda q: -ps[q]["pss"]):
                q = ps[pid]
                print("    %-36s %8.1f %8.1f %8.1f %6s %5d" % (
                    ("%s %d" % (q["comm"], pid))[:36], q["pss"] / 1024, q["uss"] / 1024, q["swap"] / 1024, "",
                    q["threads"]))
    klein = [n for n, e in g.items() if e["pss"] < 1024 and not (e["cpu_prozent"] or 0) >= 0.5]
    if klein:
        print("(unter 1 MiB: %d Gruppen, zusammen %.1f MiB)" % (len(klein), sum(g[n]["pss"] for n in klein) / 1024))
    if json_pfad:
        with open(json_pfad, "w") as f:
            json.dump({"name": name, "zeit": time.time(), "gesamt": gesamt,
                       "gruppen": {n: {k: v for k, v in e.items() if k != "pids"} for n, e in g.items()},
                       "prozesse": list(ps.values())}, f)


def karten(pid, anzahl=25):
    """Größte Speicherbereiche eines Prozesses nach PSS (aus /proc/PID/smaps), gleiche Dateien zusammengefasst."""
    b, name = {}, None
    for z in lies("/proc/%d/smaps" % pid).decode(errors="replace").splitlines():
        teile = z.split()
        if teile and "-" in teile[0] and len(teile) >= 5 and ":" not in teile[0]:
            name = teile[5] if len(teile) > 5 else "[anonym]"
        elif teile and teile[0] in ("Pss:", "SwapPss:") and name:
            e = b.setdefault(name, [0, 0])
            e[0 if teile[0] == "Pss:" else 1] += int(teile[1])
    print("Prozess %d (%s): PSS %.1f MiB" % (pid, lies("/proc/%d/comm" % pid).decode().strip(),
                                           sum(v[0] for v in b.values()) / 1024))
    for n, (pss, swap) in sorted(b.items(), key=lambda kv: -kv[1][0])[:anzahl]:
        print("  %8.1f MiB  (Swap %6.1f)  %s" % (pss / 1024, swap / 1024, n))


def main(argv):
    if "--karten" in argv:
        karten(int(argv[argv.index("--karten") + 1]))
        return
    cpu = float(argv[argv.index("--cpu") + 1]) if "--cpu" in argv else 0.0
    name = argv[argv.index("--name") + 1] if "--name" in argv else ""
    pfad = argv[argv.index("--json") + 1] if "--json" in argv else None
    uebersicht(cpu, name, pfad, "--einzeln" in argv)


if __name__ == "__main__":
    main(sys.argv[1:])
