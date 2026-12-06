"""Trampolin für Web-Kacheln: erst in die cgroup der Kachel, dann das Programm starten.

Aufruf: python3 -E -s -B cgexec.py <cgroup-verzeichnis der kachel> <programm> [argumente ...]

Die cgroup der Kachel liegt direkt unter der Web-cgroup "web" (Stromsparen S2: eine je Kachel); dort greift die
Netzsperre. Liegt das Ziel woanders, schlägt der Eintritt fehl oder steht der Prozess danach nicht in der
Ziel-cgroup, endet das Trampolin mit Code 126, ohne das Programm zu starten (fail-closed: nie eine Web-Kachel ohne
Netzsperre).
"""
import os
import sys

WEB = "web"
# Vorrang beim OOM-Killer (Befund vom 6.12.): Wird der Speicher knapp, soll der Kernel eine Web-Kachel beenden, nie Sway
# oder den Daemon. Sway blendet alle Bildpuffer ein und hätte sonst die meisten Punkte (574 MB bei 4K und 125 %), dann
# endet die ganze Sitzung. Erhöhen darf jeder Prozess den eigenen Wert; cog und WebKit erben ihn.
WEB_OOM = 500


def oom_vorrang(pfad="/proc/self/oom_score_adj"):
    """Setzt WEB_OOM für diesen Prozess. Schlägt das fehl, startet die Kachel trotzdem (nur ohne Vorrang)."""
    try:
        with open(pfad, "w") as f:
            f.write(str(WEB_OOM))
        return True
    except OSError as e:
        sys.stderr.write("cgexec: oom_score_adj nicht gesetzt: %s\n" % e)
        return False


def main(argv):
    if len(argv) < 2:
        sys.stderr.write("cgexec: Aufruf: cgexec.py CGROUP-DIR PROGRAMM [ARG ...]\n")
        return 126
    cgdir, prog = os.path.normpath(argv[0]), argv[1:]
    try:
        if os.path.basename(os.path.dirname(cgdir)) != WEB:
            raise OSError("%r liegt nicht direkt in der Web-cgroup %r" % (cgdir, WEB))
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
    oom_vorrang()
    os.execvp(prog[0], prog)
    return 127


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
