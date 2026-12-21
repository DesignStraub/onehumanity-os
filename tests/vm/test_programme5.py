#!/usr/bin/env python3
"""3i S5: Grenzen und Einfrieren der Desktop-Programme. Als root in der VM (Profil dev), Headless-Sitzung.

Braucht die Option und mpv (io.mpv.Mpv); fehlt eins, schaltet der Test es selbst ein (wie test_programme3) und räumt
es am Ende wieder ab (KEEP=1: behalten). mpv läuft hier ohne seine Skripte (mpv.conf mit load-scripts=no, nur für
diesen Test): Dann endet es auf die erste Bitte (PLAN 3i S4, Befund MPRIS), und das Schließen zeigt, ob die Bitte
ein eingefrorenes Programm erreicht.

Geprüft:
- Der Daemon gibt neben cpu auch memory und pids an die Kacheln weiter (cgroup.subtree_control von Dienst und web).
- Die cgroup der Kachel hat die Grenzen aus programmkachel.grenzen für dieses Gerät (memory.max, pids.max, cpu.max;
  memory.high bleibt "max"), bevor mpv läuft, und das Journal nennt sie. In seiner Sandbox gibt es /sys/fs nicht:
  mpv kann seine Grenzen nicht sehen und nicht ändern.
- Die Grenzen wirken (Hilfsprozesse als root in der cgroup der Kachel, über das Trampolin cgexec.py):
  - CPU: vier Prozesse rechnen 3 s; zusammen bekommen sie höchstens die Kerne aus cpu.max.
  - Speicher: Ein Prozess belegt immer mehr. An memory.max beendet ihn der Kernel (SIGKILL, memory.events oom_kill);
    mpv läuft weiter. (Mit memory.high darunter stand er ohne Swap fast still, statt zu enden: Befund 9.12.)
  - Prozesse: Ein Prozess startet Threads, bis keiner mehr geht: bei pids.max (pids.events max); mpv läuft weiter.
- Einfrieren wie bei Web-Kacheln (Stromsparen an): Unsichtbar ist mpv gleich gedrosselt (cpu.max 25 ms je 100 ms),
  nach 30 s eingefroren (cgroup.events frozen 1). Wieder vorn: sofort aufgetaut, die eigene CPU-Grenze gilt wieder
  (nicht "max"), dasselbe Fenster liegt am Platz.
- Eine eingefrorene Programm-Kachel schließen: Der Kern taut sie auf und bittet; mpv endet auf die Bitte, Kachel,
  cgroup und Instanz sind weg. Beim Ende steht im Journal, dass mpv an seine Grenzen stieß (die Hilfsprozesse).
Aufräumen (immer): Stromsparen automatisch, Kacheln zu, mpv.conf weg; Option und mpv nur, wenn der Test sie
eingeschaltet bzw. installiert hat. Screenshot: artifacts/programme5-aufgetaut.png.
"""
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lib import TEST, check, ctl, finish, info, restart_service, screenshot, sh, start_probe_server, tiles, wait_until  # noqa: E402,E501
import test_programme3 as P3  # noqa: E402
import test_programme4 as P4  # noqa: E402

sys.path.insert(0, "/usr/local/lib/onehumanity-os/aktuell")
from onehumanity_os import programmkachel as PK  # noqa: E402
from onehumanity_os.cgroups import DROSSEL, FREI  # noqa: E402
from onehumanity_os.einfrieren import LADEFRIST, WARTEZEIT  # noqa: E402

K = P3.K
SERVICE = P4.SERVICE
VOLL = P4.VOLL
MIB = PK.MIB

# Hilfsprozesse in der cgroup der Kachel (python3 -c, ohne Eingaben von außen)
RECHNEN = "import time\nende = time.monotonic() + %f\nwhile time.monotonic() < ende:\n    pass\n"
BELEGEN = ("import sys\nteile = []\nmb = 0\nwhile mb < 8192:\n    teile.append(b'\\x01' * (32 << 20))\n"
           "    mb += 32\n    sys.stdout.write('%d\\n' % mb)\n    sys.stdout.flush()\n")
FAEDEN = ("import threading\nhalt = threading.Event()\nn = 0\ntry:\n    while n < 4096:\n"
          "        threading.Thread(target=halt.wait, daemon=True).start()\n        n += 1\nexcept RuntimeError:\n"
          "    pass\nprint(n, flush=True)\nhalt.set()\n")


# --- Hilfen ------------------------------------------------------------------------------------------------
def dienst_dir():
    return "/sys/fs/cgroup" + sh(["systemctl", "show", "-p", "ControlGroup", "--value", SERVICE])[1].strip()


def lesen(cg, datei):
    try:
        with open(os.path.join(cg, datei)) as f:
            return f.read().strip()
    except OSError:
        return None


def werte(cg, datei):
    """Zeilen "name wert" (cgroup.events, memory.events, cpu.stat ...) -> {name: int}."""
    erg = {}
    for z in (lesen(cg, datei) or "").splitlines():
        teile = z.split()
        if len(teile) == 2 and teile[1].lstrip("-").isdigit():
            erg[teile[0]] = int(teile[1])
    return erg


def gefroren(cg):
    e = werte(cg, "cgroup.events")
    return e.get("frozen") == 1 if e else None


def journal_seit(t):
    return sh(["journalctl", "-u", SERVICE, "-o", "cat", "--since", "@%d" % int(t), "--no-pager"])[1]


def in_der_gruppe(cg, code, **kw):
    """python3 -c code als root in der cgroup der Kachel, über das Trampolin der Kacheln (cgexec.py)."""
    return subprocess.Popen([sys.executable, "-E", "-s", "-B", PK.CGEXEC, cg, sys.executable, "-c", code],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, **kw)


def mpv_lebt(tid, pid):
    w = P4.hauptfenster(tid, timeout=3)
    return tid in tiles() and w is not None and w["pid"] == pid


def stromsparen(modus):
    rc, out = ctl("befehl", "stromsparen.setzen", modus)
    return rc == 0 and out["ergebnis"]["wirksam"]


# --- Schritte ----------------------------------------------------------------------------------------------
def regler(t_start):
    print("Regler für die Kacheln")
    d = dienst_dir()
    for pfad in (d, os.path.join(d, "web")):
        an = set((lesen(pfad, "cgroup.subtree_control") or "").split())
        check("%s: cpu, memory und pids weitergegeben" % os.path.relpath(pfad, "/sys/fs/cgroup"),
              {"cpu", "memory", "pids"} <= an, sorted(an))
    j = journal_seit(t_start)
    check("Journal: Regler für Speicher und Prozesse: ja", "Regler für Speicher und Prozesse: ja" in j,
          [z for z in j.splitlines() if "Regler" in z][-2:])
    check("Journal: keine Meldung „Desktop-Programme nicht verfügbar“", "Desktop-Programme nicht verfügbar" not in j)


def oeffnen(t_start):
    print("mpv öffnen")
    P4.aufteilung_voll()
    rc, e, r = P4.oeffnen()
    tid = e.get("id")
    check("programm.oeffnen gibt eine Kachel", rc == 0 and tid, r)
    w = P4.hauptfenster(tid, VOLL) if tid else None
    if not check("mpv zeigt sein Fenster in der Kachel", w, P4.fenster_der_kachel(tid) if tid else r):
        return None, None, None
    cg = P4.cgroup(w["pid"])
    check("das Fenster liegt in der cgroup der Kachel", P4.in_kachel(w["pid"], tid), cg)
    soll = PK.grenzen(*PK.geraet())
    info("Grenzen auf diesem Gerät: %s" % ", ".join("%s %s" % g for g in soll))
    for datei, wert in soll:
        check("%s = %s" % (datei, wert), lesen(cg, datei) == wert, lesen(cg, datei))
    check("memory.high nicht gesetzt (max)", lesen(cg, "memory.high") == "max", lesen(cg, "memory.high"))
    regler_da = set((lesen(cg, "cgroup.controllers") or "").split())
    check("cgroup der Kachel mit den Reglern cpu, memory, pids", {"cpu", "memory", "pids"} <= regler_da,
          sorted(regler_da))
    sys_fs = [f.split()[4] for f in open("/proc/%d/mountinfo" % w["pid"]) if f.split()[4].startswith("/sys/fs")]
    check("in der Sandbox kein /sys/fs (Grenzen nicht sichtbar, nicht änderbar)",
          not sys_fs and not os.path.exists("/proc/%d/root/sys/fs/cgroup" % w["pid"]), sys_fs)
    zeile = [z for z in journal_seit(t_start).splitlines() if "Programm %s gestartet" % K in z]
    check("Journal nennt die Grenzen beim Start",
          zeile and "Grenzen %s)" % ", ".join("%s %s" % g for g in soll) in zeile[-1], zeile)
    info("mpv nach dem Start: memory.current %s MiB, pids.current %s" % (
        int(lesen(cg, "memory.current") or 0) // MIB, lesen(cg, "pids.current")))
    return tid, w["pid"], cg


def cpu(cg, tid, pid):
    print("CPU: vier Prozesse rechnen 3 s")
    quote, periode = (int(x) for x in lesen(cg, "cpu.max").split())
    kerne = quote / periode
    vorher, t0 = werte(cg, "cpu.stat"), time.monotonic()
    ps = [in_der_gruppe(cg, RECHNEN % 3.0) for _ in range(4)]
    fehler = [p.communicate(timeout=30)[1][-200:] for p in ps]
    dauer = time.monotonic() - t0
    nachher = werte(cg, "cpu.stat")
    genutzt = (nachher["usage_usec"] - vorher["usage_usec"]) / 1e6
    gebremst = nachher.get("nr_throttled", 0) - vorher.get("nr_throttled", 0)
    info("in %.1f s: %.1f s CPU (%.2f Kerne), %d-mal gebremst" % (dauer, genutzt, genutzt / dauer, gebremst))
    check("alle vier liefen in der cgroup (Code 0)", [p.returncode for p in ps] == [0, 0, 0, 0],
          list(zip([p.returncode for p in ps], fehler)))
    check("zusammen höchstens %.0f Kerne (cpu.max)" % kerne, genutzt <= kerne * dauer * 1.05 + 0.2,
          "%.2f Kerne" % (genutzt / dauer))
    check("die Grenze griff (gebremst) oder das Gerät gab ohnehin nicht mehr her",
          gebremst > 0 or genutzt / dauer < kerne * 0.93, (gebremst, "%.2f Kerne" % (genutzt / dauer)))
    check("mpv läuft weiter", mpv_lebt(tid, pid))


def speicher(cg, tid, pid):
    print("Speicher: ein Prozess belegt immer mehr")
    hart = int(lesen(cg, "memory.max"))
    vorher, t0 = werte(cg, "memory.events"), time.monotonic()
    p = in_der_gruppe(cg, BELEGEN)
    abbruch = []
    wache = threading.Timer(120, lambda: (abbruch.append(True), p.kill()))
    wache.start()
    zuletzt = 0
    try:
        for zeile in p.stdout:
            zuletzt = int(zeile)
        p.wait()
    finally:
        wache.cancel()
    dauer = time.monotonic() - t0
    check("endet von selbst (nicht nach 120 s abgebrochen)", not abbruch, "%d MiB" % zuletzt)
    nachher = werte(cg, "memory.events")
    info("belegt bis %d MiB in %.1f s (memory.max %d MiB); memory.events vorher %s, nachher %s" % (
        zuletzt, dauer, hart // MIB, vorher, nachher))
    check("an memory.max beendet (SIGKILL)", p.returncode == -9, (p.returncode, p.stderr.read()[-300:]))
    check("bis knapp an memory.max, nie darüber (%d MiB)" % zuletzt, hart - 300 * MIB <= zuletzt * MIB <= hart,
          (zuletzt, hart // MIB))
    check("memory.events: oom_kill +1", nachher.get("oom_kill", 0) - vorher.get("oom_kill", 0) == 1, nachher)
    check("mpv läuft weiter (dasselbe Fenster)", mpv_lebt(tid, pid))
    info("mpv danach: memory.current %d MiB" % (int(lesen(cg, "memory.current") or 0) // MIB))


def prozesse(cg, tid, pid):
    print("Prozesse: Threads bis zur Grenze")
    grenze = int(lesen(cg, "pids.max"))
    vorher, schon = werte(cg, "pids.events"), int(lesen(cg, "pids.current"))
    p = in_der_gruppe(cg, FAEDEN)
    out, err = p.communicate(timeout=60)
    n = int(out.strip() or -1) if out.strip().lstrip("-").isdigit() else -1
    nachher = werte(cg, "pids.events")
    info("vorher %d Prozesse und Threads in der cgroup, der Hilfsprozess startete %d Threads (pids.max %d)" % (
        schon, n, grenze))
    check("Threads bis zur Grenze, nicht darüber", 0 < n and grenze - 8 <= schon + 1 + n <= grenze,
          (schon, n, grenze, err[-200:]))
    check("pids.events: max gezählt", nachher.get("max", 0) > vorher.get("max", 0), nachher)
    check("mpv läuft weiter (dasselbe Fenster)", mpv_lebt(tid, pid))


def einfrieren(cg, tid, pid, cpu_max, t_offen):
    print("Einfrieren und Drosseln (Stromsparen an)")
    check("Stromsparen an", stromsparen("an") is True)
    # Ladefrist (3zj): gedrosselt erst LADEFRIST s, nachdem der Takt mpv zuerst sah (ohne Stromsparen alle 5 s)
    rest = t_offen + LADEFRIST + 6 - time.time()
    if rest > 0:
        info("warte %.0f s, bis die Ladefrist von mpv vorbei ist" % rest)
        time.sleep(rest)
    check("mpv vorn (Fokus): nicht gedrosselt", lesen(cg, "cpu.max") == cpu_max and gefroren(cg) is False,
          (lesen(cg, "cpu.max"), gefroren(cg)))
    rc, r = ctl("open", TEST + "/A.html")
    weg = time.time()                        # der Kern legt mpv beim Öffnen weg (zuletzt_sichtbar)
    w = (r or {}).get("id") if rc == 0 else None
    check("Web-Kachel A geöffnet: mpv dahinter, unsichtbar", w and wait_until(
        lambda: P4.hauptfenster(tid, timeout=1) is None, 10), r)
    check("unsichtbar: gleich gedrosselt (cpu.max %s)" % DROSSEL,
          wait_until(lambda: lesen(cg, "cpu.max") == DROSSEL, 5, step=0.2), lesen(cg, "cpu.max"))
    time.sleep(max(0, weg + 20 - time.time()))
    check("nach 20 s noch nicht eingefroren", gefroren(cg) is False, gefroren(cg))
    eingefroren = wait_until(lambda: gefroren(cg), 20, step=0.2)
    dauer = time.time() - weg
    check("nach %.1f s eingefroren (Regel: %d s, Takt 1 s)" % (dauer, WARTEZEIT),
          eingefroren and WARTEZEIT - 0.5 <= dauer <= WARTEZEIT + 4, dauer)
    j = journal_seit(weg - 1)
    check("Journal: tile-%s eingefroren" % tid, "tile-%s eingefroren" % tid in j, j[-400:])

    t_vorn = time.time()
    ctl("focus", tid)
    check("wieder vorn: sofort aufgetaut", gefroren(cg) is False, gefroren(cg))
    check("die eigene CPU-Grenze gilt wieder (%s, nicht %s)" % (cpu_max, FREI),
          wait_until(lambda: lesen(cg, "cpu.max") == cpu_max, 3, step=0.1), lesen(cg, "cpu.max"))
    w2 = P4.hauptfenster(tid, VOLL, 5)
    check("dasselbe Fenster am Platz (%.1f s)" % (time.time() - t_vorn), w2 and w2["pid"] == pid, w2)
    time.sleep(1.0)
    screenshot("programme5-aufgetaut")
    j = journal_seit(t_vorn - 1)
    check("Journal: aufgetaut (sichtbar)", "tile-%s aufgetaut (sichtbar)" % tid in j, j[-400:])

    print("Eine eingefrorene Programm-Kachel schließen")
    ctl("focus", w)
    weg = time.time()
    check("wieder unsichtbar: nach %d s eingefroren" % WARTEZEIT, wait_until(lambda: gefroren(cg), WARTEZEIT + 6,
                                                                               step=0.2), time.time() - weg)
    t_zu = time.time()
    rc, r = ctl("close", tid)
    check("Schließen angenommen", rc == 0, r)
    ok = wait_until(lambda: tid not in tiles(), P4.PK_SCHLIESSEN_S + 5, step=0.2)
    check("mpv endet auf die Bitte: Kachel weg nach %.1f s" % (time.time() - t_zu), ok, tiles().get(tid))
    check("cgroup weg", wait_until(lambda: not os.path.exists(cg), 10), cg)
    check("keine Instanz mehr", wait_until(lambda: P4.instanzen() == [], 10), P4.instanzen())
    j = journal_seit(t_zu - 1)
    auf, bitte = "tile-%s aufgetaut (schließen)" % tid, "Programm-Kachel %s (%s): gebeten zu schließen" % (tid, K)
    check("Journal: erst aufgetaut (schließen), dann gebeten", auf in j and bitte in j and j.index(auf) < j.index(bitte),
          j[-600:])
    check("Journal: nicht vom Kern beendet (kein SIGTERM nötig)", "ohne Fenster: wird beendet" not in j and
          "endet nicht nach SIGTERM" not in j, j[-600:])
    check("Journal beim Ende: an der Speichergrenze", "Programm %s an der Speichergrenze" % K in j, j[-600:])
    check("Journal beim Ende: an der Prozessgrenze", "Programm %s an der Prozessgrenze" % K in j, j[-600:])
    return w


def ablauf(t_start):
    if P3.status().get("zustand") != "an" or K not in (P3.status().get("liste") or []):
        return
    regler(t_start)
    t_offen = time.time()
    tid, pid, cg = oeffnen(t_start)
    if not tid:
        return
    cpu_max = lesen(cg, "cpu.max")
    cpu(cg, tid, pid)
    speicher(cg, tid, pid)
    prozesse(cg, tid, pid)
    einfrieren(cg, tid, pid, cpu_max, t_offen)


def aufraeumen(conf_selbst):
    stromsparen("automatisch")
    for t in list(tiles()):
        ctl("close", t)
    wait_until(lambda: not P4.programm_kacheln(), 15)
    if P4.programm_kacheln():
        for t in P4.programm_kacheln():
            ctl("close", t["id"])            # zweites Schließen beendet
    sh(["flatpak", "kill", K], user="one", env={"XDG_RUNTIME_DIR": P3.LZ})
    if conf_selbst and os.path.exists(P4.MPV_CONF):
        os.remove(P4.MPV_CONF)


def main():
    print("3i S5 – Grenzen und Einfrieren der Desktop-Programme")
    behalten = os.environ.get("KEEP") == "1"
    t_start = time.time() - 1
    restart_service()
    start_probe_server()
    selbst_an = selbst_installiert = conf_selbst = False
    try:
        selbst_an, selbst_installiert = P3.voraussetzung()
        if not os.path.exists(P4.MPV_CONF):
            rc, _, err = sh(["sh", "-c", 'mkdir -p "${1%/*}" && printf "load-scripts=no\\n" > "$1"', "sh",
                             P4.MPV_CONF], user="one")
            conf_selbst = check("mpv.conf mit load-scripts=no (nur für diesen Test)", rc == 0, err)
        else:
            info("%s gibt es schon (KEEP)" % P4.MPV_CONF)
        ablauf(t_start)
    finally:
        aufraeumen(conf_selbst)
        if not behalten:
            if selbst_installiert and K in (P3.status().get("liste") or []):
                ctl("befehl", "programm.entfernen", "kennung=" + K)
                P3.fertig(900)
            if selbst_an:
                ctl("befehl", "programme.ausschalten", "auch_programme=ja")
                s = P3.fertig(600) or {}
                check("Aufräumen: Option wieder aus", s.get("zustand") == "aus", s)
    finish()


if __name__ == "__main__":
    main()
