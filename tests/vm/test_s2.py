#!/usr/bin/env python3
"""S2 (Stromsparen): eine cgroup je Web-Kachel, alles andere in kern. Als root in der VM (Profil dev).

- Aufbau nach dem Start: Daemon, Sway, Shell, Suche und System-Ebene in <dienst>/kern; die cgroup des Dienstes und
  web ohne eigene Prozesse; der cpu-Regler an kern, web und die Kacheln weitergegeben (cpu.max je Kachel)
- jede Web-Kachel in ihrer eigenen cgroup web/tile-<id>.<n>, mit allen ihren WebKit-Prozessen; zwei Kacheln, zwei
  cgroups; jeder WebKit-Prozess liegt in derselben cgroup wie sein cog; System-Kacheln (Einstellungen) in kern
- OOM-Killer (Befund vom 6.12.): cog und WebKit jeder Web-Kachel mit oom_score_adj 500, alles in kern mit 0
  (sonst traf es bei Speichermangel Sway, und die ganze Sitzung startete neu)
- Schließen: cgroup und Profil der Kachel sind weg, kein Prozess bleibt übrig
- cog stirbt (SIGKILL): der Daemon räumt die cgroup samt WebKit-Kindern ab
- Neustart des Dienstes: derselbe Aufbau, keine alte Kachel-cgroup übrig (systemd legt die cgroup neu an)
Die Netzsperre aus jeder Kachel-cgroup prüfen test_e2 (echte Kachel, rohe Sockets) und test_a4.
"""
import glob
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, SERVICE, TEST, check, ctl, finish, info, restart_service, sh, shell_pids,  # noqa: E402
                 start_probe_server, suche_pid, tiles, wait_until)


def dienst_dir():
    cg = sh(["systemctl", "show", "-p", "ControlGroup", "--value", SERVICE])[1].strip()
    return "/sys/fs/cgroup" + cg


def lesen(pfad):
    try:
        with open(pfad) as f:
            return f.read()
    except OSError:
        return None


def procs(d):
    t = lesen(os.path.join(d, "cgroup.procs"))
    return [int(x) for x in t.split()] if t is not None else None


def cgroup_of(pid):
    for zeile in (lesen("/proc/%d/cgroup" % pid) or "").splitlines():
        if zeile.startswith("0::"):
            return "/sys/fs/cgroup" + zeile[3:]
    return None


def comm(pid):
    return (lesen("/proc/%d/comm" % pid) or "?").strip()


def ppid(pid):
    stat = lesen("/proc/%d/stat" % pid) or ""
    rest = stat[stat.rfind(")") + 2:].split()      # nach dem Namen: Zustand, PPID, ...
    return int(rest[1]) if len(rest) > 1 else 0


def pids_von_one():
    return [int(p) for p in sh(["pgrep", "-u", "one"])[1].split()]


# Hilfsprozesse von WPE WebKit: WPEWebProcess, WPENetworkProcess (comm auf 15 Zeichen gekürzt)
WEBKIT = ("WPE", "WebKit")


def webkit_pids():
    return [p for p in pids_von_one() if comm(p).startswith(WEBKIT)]


def cog_vorfahr(pid):
    p = ppid(pid)
    while p > 1:
        if comm(p) == "cog":
            return p
        p = ppid(p)
    return None


def gruppen(tid):
    """cgroups der Kachel tid (Name tile-<id>.<n>, ein Start je cgroup)."""
    return sorted(glob.glob(os.path.join(dienst_dir(), "web", "tile-%s.*" % tid)))


def oeffnen(url):
    rc, out = ctl("befehl", "kachel.oeffnen", url)
    return out["ergebnis"]["id"] if rc == 0 and out and "ergebnis" in out else None


def aufbau(nach):
    d = dienst_dir()
    kern, web = os.path.join(d, "kern"), os.path.join(d, "web")
    haupt = int(sh(["systemctl", "show", "-p", "MainPID", "--value", SERVICE])[1].strip() or 0)
    check("%s: Daemon (MainPID) in kern" % nach, haupt and cgroup_of(haupt) == kern, cgroup_of(haupt) if haupt else 0)
    check("%s: cgroup des Dienstes ohne eigene Prozesse" % nach, procs(d) == [], procs(d))
    check("%s: web ohne eigene Prozesse" % nach, procs(web) == [], procs(web))
    sc_d = (lesen(os.path.join(d, "cgroup.subtree_control")) or "").split()
    sc_w = (lesen(os.path.join(web, "cgroup.subtree_control")) or "").split()
    check("%s: cpu-Regler an kern/web und an die Kacheln weitergegeben" % nach, "cpu" in sc_d and "cpu" in sc_w,
          (sc_d, sc_w))
    return kern, web


def oom(p):
    """oom_score_adj eines Prozesses als Text, None wenn er inzwischen weg ist."""
    t = lesen("/proc/%d/oom_score_adj" % p)
    return t.strip() if t is not None else None


def main():
    print("S2 – eine cgroup je Web-Kachel, der Rest in kern")
    restart_service()
    start_probe_server()
    kern, web = aufbau("Start")
    _rc, journal, _ = sh(["journalctl", "-u", SERVICE, "-n", "200", "--no-pager", "-o", "cat"])
    check("Journal: Daemon in kern, cpu-Regler weitergegeben", "Daemon in kern: ja, cpu-Regler: ja" in journal)

    sway = [int(p) for p in sh(["pgrep", "-u", "one", "-x", "sway"])[1].split()]
    ebene = [int(p) for p in sh(["pgrep", "-u", "one", "-f", "onehumanity_os.ebene"])[1].split()]
    oberflaeche = {"Sway": sway, "Shell": shell_pids(), "Suche": [suche_pid()] if suche_pid() else [],
                   "System-Ebene": ebene}
    for name, pids in oberflaeche.items():
        check("%s läuft in kern" % name, pids and all(cgroup_of(p) == kern for p in pids),
              [cgroup_of(p) for p in pids])

    # --- zwei Web-Kacheln, zwei cgroups ------------------------------------------------------------------------
    t1, t2 = oeffnen(TEST + "/A.html"), oeffnen(TEST + "/B.html")
    check("Zwei Web-Kacheln geöffnet", t1 and t2, (t1, t2))

    def bereit(tid):
        g = gruppen(tid)
        return len(g) == 1 and any(comm(p) == "cog" for p in procs(g[0]) or []) \
            and any(comm(p).startswith(WEBKIT) for p in procs(g[0]) or [])

    check("Jede Kachel in ihrer eigenen cgroup unter web, darin cog und WebKit",
          wait_until(lambda: bereit(t1) and bereit(t2), 30), (gruppen(t1), gruppen(t2)))
    g1, g2 = (gruppen(t1) or [""])[0], (gruppen(t2) or [""])[0]
    info("cgroups: %s, %s" % (os.path.basename(g1), os.path.basename(g2)))
    check("Zwei Kacheln, zwei verschiedene cgroups", g1 and g2 and g1 != g2, (g1, g2))
    check("cpu.max je Kachel vorhanden (unbegrenzt bis S4)", (lesen(os.path.join(g1, "cpu.max")) or "").split()
          == ["max", "100000"], lesen(os.path.join(g1, "cpu.max")))
    info("Prozesse in %s: %s" % (os.path.basename(g1), sorted(comm(p) for p in procs(g1) or [])))

    falsch = []
    for p in webkit_pids():
        c = cog_vorfahr(p)
        if c is None or cgroup_of(p) != cgroup_of(c):
            falsch.append((p, comm(p), cgroup_of(p), c and cgroup_of(c)))
    check("Jeder WebKit-Prozess liegt in derselben cgroup wie sein cog (keiner außerhalb seiner Kachel)",
          webkit_pids() and not falsch, falsch)

    # --- System-Kachel bleibt in kern ---------------------------------------------------------------------------
    vorher = set(pids_von_one())
    ctl("befehl", "einstellungen.oeffnen")
    neu = lambda: [p for p in set(pids_von_one()) - vorher if comm(p) == "cog"]   # noqa: E731
    check("Einstellungen (System-Kachel) laufen in kern",
          wait_until(lambda: neu(), 15) and all(cgroup_of(p) == kern for p in neu()), [cgroup_of(p) for p in neu()])

    # --- OOM-Killer: zuerst Web-Kacheln, nie Sway, Daemon oder System-Seiten ----------------------------------------
    web_oom = sorted({(comm(p), oom(p)) for g in (g1, g2) for p in procs(g) or [] if oom(p) is not None})
    check("Web-Kacheln: cog und WebKit mit oom_score_adj 500 (gehen bei Speichermangel zuerst)",
          web_oom and all(o == "500" for _n, o in web_oom), web_oom)
    kern_oom = sorted({(comm(p), oom(p)) for p in procs(kern) or [] if oom(p) is not None})
    check("kern (Daemon, Sway, Shell, Suche, Einstellungen): oom_score_adj 0",
          kern_oom and all(o == "0" for _n, o in kern_oom), kern_oom)

    # --- Schließen: cgroup und Profil weg -----------------------------------------------------------------------
    alt = procs(g1) or []
    ctl("close", t1)
    profil = os.path.join(RT, "profiles", "tile-%s" % t1)
    check("Kachel geschlossen: ihre cgroup ist weg", wait_until(lambda: not os.path.exists(g1), 15), g1)
    check("… ihr Profil auch", wait_until(lambda: not os.path.exists(profil), 5), profil)
    check("… und kein Prozess von ihr übrig", not [p for p in alt if os.path.exists("/proc/%d" % p)],
          [(p, comm(p)) for p in alt if os.path.exists("/proc/%d" % p)])

    # --- cog stirbt: der Daemon räumt die ganze cgroup ab ------------------------------------------------------
    alt = procs(g2) or []
    cog = [p for p in alt if comm(p) == "cog"]
    check("Kachel 2: cog gefunden", cog, [(p, comm(p)) for p in alt])
    if cog:
        os.kill(cog[0], signal.SIGKILL)
        start = time.time()
        weg = wait_until(lambda: not os.path.exists(g2), 15)
        check("cog mit SIGKILL beendet: cgroup der Kachel abgeräumt (nach %.1f s)" % (time.time() - start), weg, g2)
        check("… alle WebKit-Prozesse der Kachel beendet",
              not [p for p in alt if os.path.exists("/proc/%d" % p)],
              [(p, comm(p)) for p in alt if os.path.exists("/proc/%d" % p)])

    # --- Neustart des Dienstes: derselbe Aufbau, nichts Altes übrig ---------------------------------------------
    t3 = oeffnen(TEST + "/C.html")
    wait_until(lambda: bereit(t3), 30)
    g3 = (gruppen(t3) or [""])[0]
    ino_dienst, ino_g3 = os.stat(dienst_dir()).st_ino, os.stat(g3).st_ino if g3 else None
    restart_service(keep_state=True)
    aufbau("Nach dem Neustart")
    check("Nach dem Neustart: cgroup des Dienstes neu angelegt (systemd)", os.stat(dienst_dir()).st_ino != ino_dienst)
    check("… keine Kachel-cgroup aus dem alten Lauf übrig",
          g3 and (not os.path.exists(g3) or os.stat(g3).st_ino != ino_g3), g3)

    for tid in list(tiles()):
        ctl("close", tid)
    finish()


if __name__ == "__main__":
    main()
