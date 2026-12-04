"""Trampolin für Web-Kacheln: erst in die Web-cgroup, dann das Programm starten.

Aufruf: python3 -E -s -B cgexec.py <web-cgroup-verzeichnis> <programm> [argumente ...]

Schlägt der Eintritt fehl oder steht der Prozess danach nicht in der Ziel-cgroup,
endet das Trampolin mit Code 126, ohne das Programm zu starten (fail-closed:
nie eine Web-Kachel ohne Netzsperre).
"""
import os
import sys


def main(argv):
    if len(argv) < 2:
        sys.stderr.write("cgexec: Aufruf: cgexec.py CGROUP-DIR PROGRAMM [ARG ...]\n")
        return 126
    cgdir, prog = argv[0], argv[1:]
    try:
        with open(os.path.join(cgdir, "cgroup.procs"), "w") as f:
            f.write(str(os.getpid()))
        with open("/proc/self/cgroup") as f:
            mine = [l.strip()[3:] for l in f if l.startswith("0::")]
        want = "/" + os.path.relpath(cgdir, "/sys/fs/cgroup")
        if mine != [want]:
            raise OSError("cgroup ist %r statt %r" % (mine, want))
    except OSError as e:
        sys.stderr.write("cgexec: Netzsperre nicht aktiv, Kachel wird nicht gestartet: %s\n" % e)
        return 126
    os.execvp(prog[0], prog)
    return 127


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
