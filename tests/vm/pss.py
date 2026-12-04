#!/usr/bin/env python3
"""Summiert PSS (Proportional Set Size) über Prozessbäume.

Aufruf (als root in der VM):
  pss.py PID [PID ...]   -> PSS je Wurzel-PID inkl. aller Nachfahren, in MiB
  pss.py --user NAME     -> PSS aller Prozesse eines Benutzers, in MiB
Nur Standardbibliothek.
"""
import os
import pwd
import sys


def _procs():
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % d) as f:
                stat = f.read()
            ppid = int(stat.rsplit(")", 1)[1].split()[1])
            uid = os.stat("/proc/" + d).st_uid
            out[int(d)] = (ppid, uid)
        except (OSError, ValueError, IndexError):
            pass
    return out


def _pss_kib(pid):
    try:
        with open("/proc/%d/smaps_rollup" % pid) as f:
            for line in f:
                if line.startswith("Pss:"):
                    return int(line.split()[1])
    except OSError:
        pass
    return 0


def tree(root, procs):
    pids, todo = {root}, [root]
    while todo:
        p = todo.pop()
        for c, (pp, _) in procs.items():
            if pp == p and c not in pids:
                pids.add(c)
                todo.append(c)
    return pids


def main(argv):
    procs = _procs()
    if argv[:1] == ["--user"]:
        uid = pwd.getpwnam(argv[1]).pw_uid
        pids = [p for p, (_, u) in procs.items() if u == uid]
        print("%.1f" % (sum(_pss_kib(p) for p in pids) / 1024.0))
        return 0
    for a in argv:
        pids = tree(int(a), procs)
        print("%s %.1f %d" % (a, sum(_pss_kib(p) for p in pids) / 1024.0, len(pids)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
