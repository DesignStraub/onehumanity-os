#!/usr/bin/env python3
"""K3 (PLAN.md 3k): Probe für das eigene cog mit Dateiauswahl (Patch cog/patches). Als root in der Dev-VM.

Ohne Daemon: eine eigene Sway-Instanz (headless) als one, darin cog mit --file-chooser-fd und --file-chooser-dir,
so wie der Daemon es später startet, und die Testseite /upload.html (Dateifeld mit Fokus, Leertaste öffnet die
Auswahl). Die tty1-Sitzung läuft dabei weiter.

Geprüft:
  - Falsche Optionen: cog bricht sofort mit klarer Meldung ab.
  - Die Anfrage der Seite kommt über den eigenen Kanal (Kennung, Mehrfachauswahl, Dateitypen).
  - Antwort mit einer Kopie im Upload-Ordner: Die Seite liest sie (FileReader) und schickt sie als Formular.
  - Pfade außerhalb des Upload-Ordners (auch über einen Symlink darin), zwei Pfade bei Einzelauswahl und Abbrechen:
    Die Seite bekommt nichts. Unsinnige Zeilen stören den Kanal nicht. Ist der Kanal zu, läuft cog weiter.
  - Die Sandbox des WebProcess sieht den Upload-Ordner nur lesend und sonst nichts aus dem Profil oder von one;
    den Kanal erbt kein WebKit-Prozess.
"""
import json
import os
import pwd
import select
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import TEST, check, finish, info, reports, start_probe_server, wait_until  # noqa: E402

RT = "/run/k3"
PROFIL = RT + "/profil"
UPLOAD = PROFIL + "/upload"
ONE = pwd.getpwnam("one")


def als_one():
    os.setgid(ONE.pw_gid)
    os.setgroups([])
    os.setuid(ONE.pw_uid)


def ordner(pfad, modus=0o700):
    os.makedirs(pfad, mode=modus, exist_ok=True)
    os.chown(pfad, ONE.pw_uid, ONE.pw_gid)
    os.chmod(pfad, modus)


def datei(pfad, inhalt):
    with open(pfad, "w") as f:
        f.write(inhalt)
    os.chown(pfad, ONE.pw_uid, ONE.pw_gid)
    os.chmod(pfad, 0o600)


class Sway:
    def __init__(self):
        if os.path.isdir(RT):
            shutil.rmtree(RT)
        ordner(RT)
        cfg = RT + "/sway.conf"
        datei(cfg, "output HEADLESS-1 resolution 1280x800 position 0 0\ndefault_border none\n")
        self.env = {"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": RT, "WLR_BACKENDS": "headless",
                    "WLR_RENDERER": "pixman", "WLR_LIBINPUT_NO_DEVICES": "1", "HOME": RT}
        self.log = open(RT + "/sway.log", "wb")
        self.proc = subprocess.Popen(["sway", "-c", cfg], env=self.env, preexec_fn=als_one, cwd=RT,
                                     stdin=subprocess.DEVNULL, stdout=self.log, stderr=subprocess.STDOUT)
        self.display = wait_until(lambda: next((RT + "/" + n for n in os.listdir(RT)
                                                if n.startswith("wayland-") and not n.endswith(".lock")), None), 15)
        if not self.display:
            raise RuntimeError("eigene Sway-Instanz startet nicht (%s)" % open(RT + "/sway.log").read()[-500:])

    def taste(self, *args):
        """wtype wie lib.tasten: vorweg eine harmlose Umschalttaste und 150 ms Pause, denn die erste Taste einer
        neuen virtuellen Tastatur geht in der VM gelegentlich verloren."""
        env = {"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": RT, "WAYLAND_DISPLAY": self.display}
        subprocess.run(["wtype", "-P", "Shift_L", "-p", "Shift_L", "-s", "150"] + list(args), env=env,
                       preexec_fn=als_one, check=True, timeout=10)

    def ende(self):
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


class Cog:
    """cog wie eine Kachel: eigenes Profil, Kanal als geerbter Socket, Upload-Ordner."""

    def __init__(self, sway, url, nr):
        if os.path.isdir(PROFIL):
            shutil.rmtree(PROFIL)
        ordner(PROFIL)
        for sub in ("data", "cache", "config", "run", "tmp", "upload"):
            ordner(os.path.join(PROFIL, sub))
        self.kanal, kind = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        self.inode = os.fstat(kind.fileno()).st_ino
        self.fd_nr = kind.fileno()
        env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": PROFIL, "XDG_DATA_HOME": PROFIL + "/data",
               "XDG_CACHE_HOME": PROFIL + "/cache", "XDG_CONFIG_HOME": PROFIL + "/config",
               "XDG_RUNTIME_DIR": PROFIL + "/run", "TMPDIR": PROFIL + "/tmp", "WAYLAND_DISPLAY": sway.display}
        self.log = open(RT + "/cog-%d.log" % nr, "wb")
        args = ["cog", "-P", "wl", "--set-permissions=none", "--file-chooser-fd=%d" % kind.fileno(),
                "--file-chooser-dir=" + UPLOAD, url]
        self.proc = subprocess.Popen(args, env=env, preexec_fn=als_one, cwd=PROFIL, pass_fds=(kind.fileno(),),
                                     stdin=subprocess.DEVNULL, stdout=self.log, stderr=subprocess.STDOUT,
                                     start_new_session=True)
        kind.close()
        self.puffer = b""

    def zeile(self, timeout=10.0):
        """Nächste Zeile von cog über den Kanal (ohne Zeilenende) oder None."""
        ende = time.monotonic() + timeout
        while b"\n" not in self.puffer:
            rest = ende - time.monotonic()
            if rest <= 0 or not select.select([self.kanal], [], [], rest)[0]:
                return None
            teil = self.kanal.recv(65536)
            if not teil:
                return None
            self.puffer += teil
        z, self.puffer = self.puffer.split(b"\n", 1)
        return z.decode("utf-8", "replace")

    def senden(self, text):
        self.kanal.sendall(text.encode("utf-8") + b"\n")

    def nachkommen(self):
        """(PID, Name) aller Prozesse unter cog, über den Prozessbaum (bwrap startet eine eigene Sitzung)."""
        out = subprocess.run(["ps", "-eo", "pid=,ppid=,comm="], capture_output=True, text=True).stdout
        kinder, namen = {}, {}
        for z in out.splitlines():
            teile = z.split(None, 2)
            if len(teile) == 3:
                kinder.setdefault(int(teile[1]), []).append(int(teile[0]))
                namen[int(teile[0])] = teile[2]
        gefunden, offen = [], [self.proc.pid]
        while offen:
            for k in kinder.get(offen.pop(), []):
                offen.append(k)
                gefunden.append((k, namen[k]))
        return sorted(gefunden)

    def webprocesse(self):
        """WebKit-Prozesse unter cog; in WPE heißen sie WPEWebProcess und WPENetworkProcess (comm: 15 Zeichen)."""
        return [(pid, comm) for pid, comm in self.nachkommen() if comm.startswith(("WPE", "WebKit"))]

    def hat_kanal(self, pid):
        """Hat der Prozess pid den Kanal (das Ende von cog) offen?"""
        try:
            fds = os.listdir("/proc/%d/fd" % pid)
        except OSError:
            return False
        for fd in fds:
            try:
                if os.readlink("/proc/%d/fd/%s" % (pid, fd)) == "socket:[%d]" % self.inode:
                    return True
            except OSError:
                pass
        return False

    def kanal_flags(self):
        """Flags des Kanals in cog laut /proc (O_CLOEXEC = 02000000 oktal)."""
        try:
            for z in open("/proc/%d/fdinfo/%d" % (self.proc.pid, self.fd_nr)):
                if z.startswith("flags:"):
                    flags = int(z.split()[1], 8)
                    return "%o (CLOEXEC %s)" % (flags, "ja" if flags & 0o2000000 else "nein")
        except OSError as e:
            return str(e)
        return "?"

    def ende(self):
        try:
            os.killpg(self.proc.pid, 15)
        except ProcessLookupError:
            pass
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            os.killpg(self.proc.pid, 9)
        self.kanal.close()


def bericht(nach, **gleich):
    for r in reports()[nach:]:
        if r.get("seite", "").startswith("upload") and all(r.get(k) == v for k, v in gleich.items()):
            return r
    return None


def abbrueche(nach):
    return [r for r in reports()[nach:] if r.get("seite") == "upload" and r.get("ereignis") == "abbruch"]


def anfrage_ausloesen(c, sway, versuche=3):
    """Leertaste im Dateifeld, bis cog eine Anfrage über den Kanal meldet; höchstens drei Versuche, falls eine Taste
    verloren geht."""
    for _ in range(versuche):
        sway.taste("-k", "space")
        z = c.zeile(4)
        if z:
            return z
    return None


def oeffnen(sway, nr, frage=""):
    """cog mit der Testseite starten, warten bis sie geladen ist und das Feld den Fokus hat; Leertaste öffnet
    die Auswahl. Rückgabe: (cog, Anfrage-Zeile, Berichtsnummer vor dem Start)."""
    n = len(reports())
    c = Cog(sway, TEST + "/upload.html" + frage, nr)
    geladen = wait_until(lambda: bericht(n, ereignis="geladen"), 20)
    check("Lauf %d: Testseite geladen, Dateifeld hat den Fokus" % nr, geladen and geladen.get("fokus") == "true",
          geladen)
    time.sleep(0.5)
    anfrage = anfrage_ausloesen(c, sway)
    check("Lauf %d: Anfrage kommt über den Kanal" % nr, bool(anfrage), anfrage)
    return c, anfrage, n


def abgelehnt(c, n, titel):
    """cog hat die Antwort abgelehnt: Die Seite bekommt einen Abbruch und keine Datei."""
    a = wait_until(lambda: abbrueche(n), 5)
    check(titel, a and bericht(n, ereignis="gelesen") is None, reports()[n:])


def kennung_von(anfrage):
    teile = (anfrage or "").split(" ")
    return teile[1] if len(teile) > 1 else "0"


def optionen_pruefen():
    """Falsche Optionen: cog bricht vor jedem Fenster mit klarer Meldung ab."""
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": RT, "XDG_RUNTIME_DIR": RT}
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    datei_fd = os.open("/etc/hostname", os.O_RDONLY)
    faelle = [
        ("nur der Ordner", ["--file-chooser-dir=" + RT], (), "must be used together"),
        ("fd 2", ["--file-chooser-fd=2", "--file-chooser-dir=" + RT], (), "must be used together"),
        ("fd ist kein Socket", ["--file-chooser-fd=%d" % datei_fd, "--file-chooser-dir=" + RT], (datei_fd,),
         "is not an open socket"),
        ("Ordner fehlt", ["--file-chooser-fd=%d" % b.fileno(), "--file-chooser-dir=/nicht/da"], (b.fileno(),),
         "is not a directory"),
    ]
    try:
        for name, extra, fds, text in faelle:
            titel = "Option falsch (%s): cog bricht mit Meldung ab" % name
            try:
                r = subprocess.run(["cog", "-P", "wl"] + extra + ["about:blank"], env=env, preexec_fn=als_one,
                                   pass_fds=fds, cwd=RT, capture_output=True, text=True, timeout=15)
                check(titel, r.returncode != 0 and text in r.stderr, (r.returncode, r.stderr[-300:]))
            except subprocess.TimeoutExpired:
                check(titel, False, "cog läuft weiter")
    finally:
        os.close(datei_fd)
        a.close()
        b.close()


def main():
    print("K3 – Probe: eigenes cog mit Dateiauswahl")
    rc = subprocess.run(["dpkg-query", "-W", "-f=${Version}", "cog"], capture_output=True, text=True).stdout
    info("cog %s" % rc)
    start_probe_server()
    sway = Sway()
    try:
        optionen_pruefen()

        # Lauf 1: gültige Kopie im Upload-Ordner
        c, anfrage, n = oeffnen(sway, 1)
        teile = (anfrage or "").split(" ")
        check("Anfrage über den Kanal: choose <kennung> 0 -", len(teile) == 4 and teile[0] == "choose"
              and teile[1].isdigit() and teile[2] == "0" and teile[3] == "-", anfrage)
        ordner(UPLOAD + "/1")
        inhalt = "Hallo aus dem Upload-Ordner – äöü\n"
        datei(UPLOAD + "/1/hallo.txt", inhalt)
        if anfrage:
            c.senden("select %s %s" % (teile[1], UPLOAD + "/1/hallo.txt"))
        r = wait_until(lambda: bericht(n, ereignis="gelesen"), 10)
        check("Seite liest die Datei (FileReader)", r and r.get("inhalt") == inhalt and r.get("name") == "hallo.txt",
              r or reports()[n:])
        p = wait_until(lambda: bericht(n, seite="upload-post"), 10)
        check("Seite schickt die Datei als Formular", p and p.get("inhalt") == inhalt and p.get("name") == "hallo.txt",
              p)
        info("Prozesse unter cog: %s" % c.nachkommen())
        web = c.webprocesse()
        check("Kanal: cog hat ihn offen", c.hat_kanal(c.proc.pid))
        halter = [(pid, comm) for pid, comm in web if c.hat_kanal(pid)]
        check("Kanal: kein WebKit-Prozess erbt ihn", web and not halter, halter or web)
        info("Kanal in cog: Flags %s" % c.kanal_flags())
        wp = [pid for pid, comm in web if comm.startswith(("WPEWebProcess", "WebKitWebProces"))]
        if wp:
            wurzel = "/proc/%d/root" % wp[0]
            check("Sandbox: WebProcess sieht die Kopie", os.path.isfile(wurzel + UPLOAD + "/1/hallo.txt"))
            mounts = open("/proc/%d/mountinfo" % wp[0]).read().splitlines()
            upl = [m for m in mounts if m.split()[4] == UPLOAD]
            check("Sandbox: Upload-Ordner nur lesend eingebunden", upl and "ro" in upl[0].split()[5].split(","), upl)
            # Vom Profil sieht die Sandbox nur, was eingehängt ist: neu der Upload-Ordner (nur lesend), dazu WebKits
            # eigene Freigaben, die es auch ohne den Patch gibt (Cache-Ordner der Kachel, mediakeys).
            eingehaengt = {m.split()[4]: m.split()[5] for m in mounts if m.split()[4].startswith(RT)}
            info("Sandbox: eingehängt unter %s: %s" % (RT, eingehaengt))
            check("Sandbox: vom Profil nur der Upload-Ordner (neu) und WebKits eigene Freigaben (Cache, mediakeys)",
                  set(eingehaengt) == {UPLOAD, PROFIL + "/cache", PROFIL + "/data/wpe/mediakeys/v1"}, eingehaengt)
            # XDG_RUNTIME_DIR legt bwrap in der Sandbox leer neu an; vom Ordner draußen ist dort nichts.
            for pfad in (PROFIL + "/config", PROFIL + "/run", PROFIL + "/tmp", "/home/one", RT + "/sway.conf"):
                innen = wurzel + pfad
                check("Sandbox: nichts aus %s sichtbar" % pfad,
                      not os.path.exists(innen) or (os.path.isdir(innen) and not os.listdir(innen)),
                      os.listdir(innen) if os.path.isdir(innen) else innen)
            info("Sandbox: im Cache-Ordner der Kachel (oberste Ebene): %s"
                 % sorted(os.listdir(wurzel + PROFIL + "/cache")))
        else:
            check("WebProcess gefunden", False, web)
        for pid, comm in web:
            if comm.startswith(("WPENetworkProce", "WebKitNetworkPr")):
                eigen = os.readlink("/proc/%d/ns/mnt" % pid) != os.readlink("/proc/%d/ns/mnt" % c.proc.pid)
                info("NetworkProcess: eigener Mount-Namensraum=%s, sieht die Kopie=%s, sieht /home/one=%s"
                     % (eigen, os.path.isfile("/proc/%d/root%s/1/hallo.txt" % (pid, UPLOAD)),
                        os.path.exists("/proc/%d/root/home/one" % pid)))
        c.ende()

        # Lauf 2: Pfad außerhalb des Upload-Ordners -> cog lehnt ab, die Seite bekommt nichts
        c, anfrage, n = oeffnen(sway, 2)
        c.senden("select %s /etc/hostname" % kennung_von(anfrage))
        abgelehnt(c, n, "Pfad außerhalb: abgelehnt, die Seite bekommt einen Abbruch und keine Datei")
        c.ende()

        # Lauf 3: Symlink im Upload-Ordner, der hinaus zeigt -> abgelehnt
        c, anfrage, n = oeffnen(sway, 3)
        ordner(UPLOAD + "/3")
        os.symlink("/etc/hostname", UPLOAD + "/3/hostname")
        c.senden("select %s %s" % (kennung_von(anfrage), UPLOAD + "/3/hostname"))
        abgelehnt(c, n, "Symlink nach außen: abgelehnt, die Seite bekommt einen Abbruch und keine Datei")
        c.ende()

        # Lauf 4: unsinnige Zeilen, dann Abbrechen -> keine Datei; danach geht eine neue Auswahl wieder
        c, anfrage, n = oeffnen(sway, 4)
        kennung = kennung_von(anfrage)
        c.senden("unsinn")
        c.senden("select 999999 %s/x" % UPLOAD)
        c.senden("cancel %s" % kennung)
        abgelehnt(c, n, "Unsinnige Zeilen stören nicht, Abbrechen kommt als Abbruch an, keine Datei")
        time.sleep(0.5)
        zweite = anfrage_ausloesen(c, sway)
        check("Nach unsinnigen Zeilen und Abbrechen: neue Anfrage mit neuer Kennung",
              zweite and kennung_von(zweite) != kennung, zweite)
        c.ende()

        # Lauf 5: Mehrfachauswahl mit Dateitypen -> beide Dateien kommen an
        c, anfrage, n = oeffnen(sway, 5, "?mehrfach")
        teile = (anfrage or "").split(" ")
        check("Mehrfach: Anfrage mit 1 und den MIME-Typen", len(teile) == 4 and teile[2] == "1"
              and set(teile[3].split(",")) == {"image/png", "text/plain"}, anfrage)
        ordner(UPLOAD + "/5")
        datei(UPLOAD + "/5/a.txt", "A\n")
        datei(UPLOAD + "/5/b.txt", "B\n")
        c.senden("select %s %s/5/a.txt\t%s/5/b.txt" % (kennung_von(anfrage), UPLOAD, UPLOAD))
        r = wait_until(lambda: bericht(n, ereignis="gelesen"), 10)
        check("Mehrfach: Seite bekommt beide Dateien", r and r.get("anzahl") == "2" and r.get("namen") == "a.txt,b.txt",
              r or reports()[n:])
        c.ende()

        # Lauf 6: zwei Pfade bei Einzelauswahl -> abgelehnt
        c, anfrage, n = oeffnen(sway, 6)
        ordner(UPLOAD + "/6")
        datei(UPLOAD + "/6/a.txt", "A\n")
        datei(UPLOAD + "/6/b.txt", "B\n")
        c.senden("select %s %s/6/a.txt\t%s/6/b.txt" % (kennung_von(anfrage), UPLOAD, UPLOAD))
        abgelehnt(c, n, "Zwei Pfade bei Einzelauswahl: abgelehnt, die Seite bekommt einen Abbruch und keine Datei")
        c.ende()

        # Lauf 7: Kanal zu -> offene Anfrage endet, cog läuft weiter, neue Auswahl wird abgebrochen
        c, anfrage, n = oeffnen(sway, 7)
        c.kanal.close()
        a = wait_until(lambda: abbrueche(n), 5)
        check("Kanal zu: offene Anfrage endet mit Abbruch, cog läuft weiter", a and c.proc.poll() is None,
              reports()[n:])
        time.sleep(0.5)
        for _ in range(3):
            sway.taste("-k", "space")
            if wait_until(lambda: len(abbrueche(n)) >= 2, 4):
                break
        check("Kanal zu: cog bricht eine neue Auswahl sofort ab und läuft weiter",
              len(abbrueche(n)) >= 2 and c.proc.poll() is None and bericht(n, ereignis="gelesen") is None,
              reports()[n:])
        info("Berichte nach Kanal zu: %s" % json.dumps(reports()[n:], ensure_ascii=False))
        c.ende()
    finally:
        sway.ende()
        for nr in range(1, 8):
            pfad = "%s/cog-%d.log" % (RT, nr)
            if os.path.exists(pfad):
                zeilen = [z.strip() for z in open(pfad, errors="replace") if "File chooser" in z]
                if zeilen:
                    info("cog-%d.log: %s" % (nr, " | ".join(zeilen)))
        info("Logs: %s/sway.log, %s/cog-*.log" % (RT, RT))
    finish()


if __name__ == "__main__":
    main()
