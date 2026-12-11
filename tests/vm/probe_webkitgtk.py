#!/usr/bin/env python3
"""Probe: WebKitGTK statt cog (PLAN.md 3v, 11.12.). Als root in der Test-VM, nachdem die Probe-Pakete installiert sind
(python3-gi, gir1.2-webkit-6.0, gir1.2-gtk4layershell-1.0, libgtk4-layer-shell0; danach wieder entfernen).

Ohne Daemon: eine eigene Sway-Instanz (headless, pixman, 1920 × 1080) als one mit seinen Gruppen, wie
probe_dateiauswahl.py; die Sitzung hält die Probe an (weniger Last neben der Messung). Jede Kachel ist ein eigener
Prozess mit eigenem Profil: für WebKitGTK probe_gtk_kachel.py, für cog `cog -P wl --set-permissions=none` wie in H1.

Geprüft:
  1. Kachel: eigenes Fenster mit eigener app_id, eigener Web- und Netzwerk-Prozess, Web-Prozess in bwrap; aus der
     Sandbox weder /home/one noch ein fremder Ordner neben dem Profil, dieselben Pfade wie bei cog.
  2. Hochladen: Leertaste im Dateifeld, dann run-file-chooser; die Datei aus dem freigegebenen Ordner liest die Seite
     und schickt sie als Formular. Abbrechen. Gegenprobe (nur gemeldet): eine Datei außerhalb der Freigabe.
  3. Speichern: Leertaste auf „Export“ lädt export.txt herunter; ohne Klick (?selbst, /zum-download.html) nicht.
  4. Leiste als Ebene (gtk4-layer-shell, 52 px unten): die Kachel bekommt den Rest, die Leiste ist im Bild.
  5. Kopfleiste aus GTK-Knöpfen (Bild).
Gemessen, WebKitGTK gegen cog, in derselben Sway-Instanz (Ausgabe: Zeilen „MESSUNG …“):
  - RAM: Summe der PSS aller Prozesse, 25 s nach dem letzten Fenster; 1, 3 und 6 Kacheln mit Testseiten und sechs
    echte Websites wie in H1; dazu je Prozessart. Variante gtk-cairo: GTK zeichnet ohne OpenGL (GSK_RENDERER=cairo).
  - Start: vom Start des Prozesses bis zum load-Ereignis (/start.html meldet Date.now()), nach einem Vorlauf 3 Mal.
  - Bilder pro Sekunde: /last.html (Animation mit 10 ms Rechenarbeit je Bild), Median über 8 s; dazu die CPU-Zeit
    der Kachel und von Sway in dieser Zeit.
Mit --mini nur die Messungen mit MiniBrowser (C, aus libwebkitgtk-6.0-4) statt des Probe-Starters: zeigt, was ein
Starter in C statt Python bräuchte. --ohne-messung: nur die Prüfungen; --ohne-web: ohne die sechs Websites.
"""
import json
import os
import pwd
import shutil
import signal
import statistics
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (ARTIFACTS, TEST, check, finish, info, reports, start_probe_server, stop_service,  # noqa: E402
                 wait_until)
from probe_server import COLORS  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RT = "/run/gtkprobe"
ONE = pwd.getpwnam("one")
BREITE, HOEHE = 1920, 1080
LAYER_SO = next((os.path.join(d, "libgtk4-layer-shell.so.0") for d in ("/usr/lib/aarch64-linux-gnu",
                                                                      "/usr/lib/x86_64-linux-gnu")
                 if os.path.exists(os.path.join(d, "libgtk4-layer-shell.so.0"))), None)
# MiniBrowser aus libwebkitgtk-6.0-4 (C, GTK 4): zeigt, was ein Starter in C statt Python bräuchte (--mini).
MINI = next((os.path.join(d, "webkitgtk-6.0/MiniBrowser") for d in ("/usr/lib/aarch64-linux-gnu",
                                                                    "/usr/lib/x86_64-linux-gnu")
             if os.path.exists(os.path.join(d, "webkitgtk-6.0/MiniBrowser"))), None)
LOKAL = [TEST + "/A.html?r", TEST + "/last.html?r", TEST + "/upload.html?r"]
WEB6 = ["https://de.wikipedia.org/wiki/Linux", "https://www.debian.org/", "https://github.com/torvalds/linux",
        "https://www.tagesschau.de/", "https://www.openstreetmap.org/", "https://developer.mozilla.org/de/"]


def als_one():
    """Als one mit seinen Gruppen (video) wie in der echten Sitzung."""
    os.setgid(ONE.pw_gid)
    os.initgroups("one", ONE.pw_gid)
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


def farbe(name):
    return tuple(int(COLORS[name][i:i + 2], 16) for i in (1, 3, 5))


def nahe(p, f, toleranz=6):
    return all(abs(a - b) <= toleranz for a, b in zip(p, f))


def neue_berichte(ab, **filter_):
    return [r for r in reports()[ab:] if all(r.get(k) == v for k, v in filter_.items())]


class Sway:
    def __init__(self):
        if os.path.isdir(RT):
            shutil.rmtree(RT)
        ordner(RT)
        cfg = RT + "/sway.conf"
        datei(cfg, "output HEADLESS-1 resolution %dx%d position 0 0\ndefault_border none\n" % (BREITE, HOEHE))
        self.env = {"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": RT, "WLR_BACKENDS": "headless",
                    "WLR_RENDERER": "pixman", "WLR_LIBINPUT_NO_DEVICES": "1", "HOME": RT}
        self.log = open(RT + "/sway.log", "wb")
        self.proc = subprocess.Popen(["sway", "-c", cfg], env=self.env, preexec_fn=als_one, cwd=RT,
                                     stdin=subprocess.DEVNULL, stdout=self.log, stderr=subprocess.STDOUT)
        self.display = wait_until(lambda: next((RT + "/" + n for n in os.listdir(RT)
                                                if n.startswith("wayland-") and not n.endswith(".lock")), None), 15)
        self.ipc = wait_until(lambda: next((RT + "/" + n for n in os.listdir(RT) if n.startswith("sway-ipc.")),
                                           None), 15)
        if not self.display or not self.ipc:
            raise RuntimeError("eigene Sway-Instanz startet nicht (%s)" % open(RT + "/sway.log").read()[-500:])

    def _env(self):
        return {"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": RT, "WAYLAND_DISPLAY": self.display}

    def fenster(self):
        out = subprocess.run(["swaymsg", "-s", self.ipc, "-t", "get_tree"], env=self._env(), preexec_fn=als_one,
                             capture_output=True, timeout=10).stdout
        gefunden = []

        def gehen(n):
            if n.get("pid"):
                gefunden.append({"pid": n["pid"], "app_id": n.get("app_id"), "name": n.get("name"),
                                 "rect": n.get("rect")})
            for k in n.get("nodes", []) + n.get("floating_nodes", []):
                gehen(k)
        gehen(json.loads(out))
        return gefunden

    def fenster_von(self, pid, timeout=20):
        return wait_until(lambda: next((f for f in self.fenster() if f["pid"] == pid), None), timeout)

    def taste(self, *args):
        """wtype wie lib.tasten: vorweg eine harmlose Umschalttaste und 150 ms Pause."""
        subprocess.run(["wtype", "-P", "Shift_L", "-p", "Shift_L", "-s", "150"] + list(args), env=self._env(),
                       preexec_fn=als_one, check=True, timeout=10)

    def pixel(self):
        tmp = RT + "/px.ppm"
        subprocess.run(["grim", "-t", "ppm", "-o", "HEADLESS-1", tmp], env=self._env(), preexec_fn=als_one,
                       check=True, timeout=20)
        with open(tmp, "rb") as f:
            data = f.read()
        os.unlink(tmp)
        _magic, dims, _mx, raw = data.split(b"\n", 3)
        w, _h = map(int, dims.split())
        return lambda x, y: tuple(raw[(y * w + x) * 3:(y * w + x) * 3 + 3])

    def bild(self, name):
        os.makedirs(ARTIFACTS, exist_ok=True)
        tmp = RT + "/bild.png"
        subprocess.run(["grim", "-o", "HEADLESS-1", tmp], env=self._env(), preexec_fn=als_one, check=True, timeout=20)
        shutil.copy(tmp, os.path.join(ARTIFACTS, name + ".png"))
        os.unlink(tmp)
        info("Screenshot: artifacts/%s.png" % name)

    def ende(self):
        self.proc.terminate()
        try:
            self.proc.wait(5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def nachfahren(pid):
    kinder = {}
    for n in os.listdir("/proc"):
        if n.isdigit():
            try:
                with open("/proc/%s/stat" % n) as f:
                    teile = f.read().rsplit(")", 1)[1].split()
                kinder.setdefault(int(teile[1]), []).append(int(n))
            except OSError:
                continue
    alle, offen = [], [pid]
    while offen:
        p = offen.pop()
        alle.append(p)
        offen.extend(kinder.get(p, []))
    return alle


def comm(pid):
    try:
        with open("/proc/%d/comm" % pid) as f:
            return f.read().strip()
    except OSError:
        return ""


def pss(pids):
    summe = n = 0
    for p in pids:
        try:
            with open("/proc/%d/smaps_rollup" % p) as f:
                for zeile in f:
                    if zeile.startswith("Pss:"):
                        summe += int(zeile.split()[1])
                        n += 1
                        break
        except OSError:
            continue
    return summe, n


class Kachel:
    nr = 0

    def __init__(self, sway, engine, url, extra=(), env_extra=None):
        Kachel.nr += 1
        self.nr, self.engine = Kachel.nr, engine
        self.profil = "%s/%s-%d" % (RT, engine, self.nr)
        ordner(self.profil)
        for sub in ("data", "cache", "config", "run", "tmp"):
            ordner(os.path.join(self.profil, sub))
        env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": self.profil,
               "XDG_DATA_HOME": self.profil + "/data", "XDG_CACHE_HOME": self.profil + "/cache",
               "XDG_CONFIG_HOME": self.profil + "/config", "XDG_RUNTIME_DIR": self.profil + "/run",
               "TMPDIR": self.profil + "/tmp", "WAYLAND_DISPLAY": sway.display, "GTK_A11Y": "none",
               "NO_AT_BRIDGE": "1"}
        env.update(env_extra or {})
        if engine.endswith("-cairo"):
            env["GSK_RENDERER"] = "cairo"      # GTK zeichnet ohne OpenGL (Variante für die Messung)
        if engine == "cog":
            args = ["cog", "-P", "wl", "--set-permissions=none", url]
        elif engine.startswith("mini"):
            args = [MINI, url]
        else:
            self.app_id = "org.onehumanity.probe.k%d" % self.nr
            args = ["python3", HERE + "/probe_gtk_kachel.py", url, "--app-id", self.app_id,
                    "--profil", self.profil] + list(extra)
        self.logpfad = "%s/%s-%d.log" % (RT, engine, self.nr)
        self.t_start = time.time()
        self.proc = subprocess.Popen(args, env=env, preexec_fn=als_one, cwd=self.profil, stdin=subprocess.DEVNULL,
                                     stdout=open(self.logpfad, "wb"), stderr=subprocess.STDOUT,
                                     start_new_session=True)

    def log(self):
        with open(self.logpfad, errors="replace") as f:
            return f.read()

    def warte_log(self, text, timeout=15):
        return wait_until(lambda: text in self.log(), timeout)

    def pids(self):
        return nachfahren(self.proc.pid)

    def prozess(self, name):
        return next((p for p in self.pids() if comm(p).startswith(name)), None)

    def ende(self):
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(self.proc.pid, sig)
            except ProcessLookupError:
                break
            try:
                self.proc.wait(3)
                break
            except subprocess.TimeoutExpired:
                continue
        for p in self.pids():       # Reste ausserhalb der Prozessgruppe (bwrap)
            try:
                os.kill(p, signal.SIGKILL)
            except ProcessLookupError:
                pass


def sicht_aus_sandbox(pid):
    """Was der Prozess unter seinem Wurzelverzeichnis sieht (bwrap: eigener Namensraum)."""
    wurzel = "/proc/%d/root" % pid
    return {p: os.path.exists(wurzel + p) for p in ("/home/one", RT + "/fremd", "/etc/shadow", "/usr/lib")}


def eltern(pid):
    try:
        with open("/proc/%d/stat" % pid) as f:
            return int(f.read().rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return 0


def teil_kachel(sway):
    ordner(RT + "/fremd")
    datei(RT + "/fremd/geheim.txt", "FREMD")
    k = Kachel(sway, "gtk", TEST + "/A.html?gtk-kachel")
    f = sway.fenster_von(k.proc.pid)
    check("GTK: Kachel hat ein eigenes Fenster mit eigener app_id", f and f["app_id"] == k.app_id, str(f))
    check("GTK: Seite geladen", k.warte_log("laden finished"), k.log()[-400:])
    time.sleep(1.5)
    namen = sorted(comm(p) for p in k.pids())
    info("Prozesse der GTK-Kachel: %s" % ", ".join(namen))
    check("GTK: eigener Web- und Netzwerk-Prozess je Kachel",
          "WebKitWebProces" in namen and "WebKitNetworkPr" in namen, str(namen))
    check("GTK: Web-Prozess läuft in bwrap", "bwrap" in namen, str(namen))
    web = k.prozess("WebKitWebProces")
    sicht = sicht_aus_sandbox(web) if web else {}
    info("Sicht des Web-Prozesses (GTK): %s" % sicht)
    check("GTK: aus der Sandbox weder /home/one noch ein fremder Ordner neben dem Profil",
          sicht and not sicht["/home/one"] and not sicht[RT + "/fremd"] and sicht["/usr/lib"], str(sicht))
    netz = k.prozess("WebKitNetworkPr")
    info("Netzwerk-Prozess (GTK) läuft %s bwrap (Eltern: %s)"
         % ("in" if netz and comm(eltern(netz)) == "bwrap" else "ohne", comm(eltern(netz)) if netz else "-"))
    info("/etc binden beide Sandboxen nur lesend ein (WebKit-Vorgabe); /etc/shadow hat %s root:shadow"
         % oct(os.stat("/etc/shadow").st_mode & 0o777))
    log = k.log()
    info("GTK zeichnet mit: %s" % next((z.split("fenster da", 1)[1].strip() for z in log.splitlines()
                                        if "fenster da" in z), "?"))
    px = sway.pixel()
    check("GTK: Seite im Bild (Farbe A), ohne Titelleiste von GTK", nahe(px(400, 600), farbe("A"))
          and nahe(px(960, 3), farbe("A")), "Mitte %s, oben %s" % (px(400, 600), px(960, 3)))
    sway.bild("gtk-probe-1-kachel")
    k.ende()
    c = Kachel(sway, "cog", TEST + "/A.html?cog-kachel")
    sway.fenster_von(c.proc.pid)
    time.sleep(3)
    namen = sorted(comm(p) for p in c.pids())
    web = c.prozess("WPEWebProcess")
    sicht_cog = sicht_aus_sandbox(web) if web else {}
    info("Prozesse der cog-Kachel: %s; Sicht des Web-Prozesses (cog): %s" % (", ".join(namen), sicht_cog))
    check("GTK-Sandbox zeigt dieselben Pfade wie die von cog", sicht == sicht_cog, "%s / %s" % (sicht, sicht_cog))
    c.ende()


def teil_hochladen(sway):
    frei = RT + "/freigabe"
    ordner(frei)
    datei(frei + "/bild.txt", "PROBE-UPLOAD-INHALT")
    ab = len(reports())
    k = Kachel(sway, "gtk", TEST + "/upload.html?gtk", ["--upload-datei", frei + "/bild.txt", "--sandbox-pfad", frei])
    sway.fenster_von(k.proc.pid)
    geladen = wait_until(lambda: neue_berichte(ab, seite="upload", ereignis="geladen"), 20)
    check("Hochladen: Testseite geladen, Feld hat den Fokus", geladen and geladen[0].get("fokus") == "true", str(geladen))
    time.sleep(0.5)
    sway.taste("-k", "space")
    check("Hochladen: run-file-chooser kommt beim Starter an", k.warte_log("dateiauswahl gewaehlt"), k.log()[-600:])
    gelesen = wait_until(lambda: neue_berichte(ab, seite="upload", ereignis="gelesen"), 10)
    check("Hochladen: Seite liest die Datei (FileReader)",
          gelesen and gelesen[0].get("name") == "bild.txt" and gelesen[0].get("inhalt", "").startswith(
              "PROBE-UPLOAD-INHALT"), str(gelesen))
    post = wait_until(lambda: neue_berichte(ab, seite="upload-post"), 10)
    check("Hochladen: Formular kommt mit Name und Inhalt beim Server an",
          post and post[0].get("name") == "bild.txt" and "PROBE-UPLOAD-INHALT" in post[0].get("inhalt", ""), str(post))
    k.ende()
    # Abbrechen
    ab = len(reports())
    k = Kachel(sway, "gtk", TEST + "/upload.html?abbruch")
    sway.fenster_von(k.proc.pid)
    wait_until(lambda: neue_berichte(ab, seite="upload", ereignis="geladen"), 20)
    time.sleep(0.5)
    sway.taste("-k", "space")
    check("Abbrechen: Starter bricht ab", k.warte_log("dateiauswahl abgebrochen"), k.log()[-400:])
    time.sleep(1.5)
    check("Abbrechen: Seite bekommt keine Datei", not neue_berichte(ab, seite="upload", ereignis="gelesen"),
          str(neue_berichte(ab, seite="upload")))
    info("Abbrechen: Seite meldet %s" % [r.get("ereignis") for r in neue_berichte(ab, seite="upload")])
    k.ende()
    # Gegenprobe: Datei außerhalb der Freigabe (nur gemeldet: liest WebKitGTK sie trotzdem?)
    anderswo = RT + "/anderswo"
    ordner(anderswo)
    datei(anderswo + "/geheim.txt", "AUSSERHALB-DER-FREIGABE")
    ab = len(reports())
    k = Kachel(sway, "gtk", TEST + "/upload.html?ausserhalb", ["--upload-datei", anderswo + "/geheim.txt"])
    sway.fenster_von(k.proc.pid)
    wait_until(lambda: neue_berichte(ab, seite="upload", ereignis="geladen"), 20)
    time.sleep(0.5)
    sway.taste("-k", "space")
    k.warte_log("dateiauswahl gewaehlt")
    time.sleep(3)
    info("Gegenprobe Datei ohne Freigabe: Seite meldet %s" % [(r.get("ereignis"), r.get("inhalt", "")[:30])
                                                            for r in neue_berichte(ab, seite="upload")])
    k.ende()


def teil_speichern(sway):
    eingang = RT + "/eingang"
    ordner(eingang)
    ab = len(reports())
    k = Kachel(sway, "gtk", TEST + "/export.html?klick", ["--download-ordner", eingang])
    sway.fenster_von(k.proc.pid)
    geladen = wait_until(lambda: neue_berichte(ab, seite="export", ereignis="geladen"), 20)
    check("Speichern: Exportseite geladen, Knopf hat den Fokus", geladen and geladen[0].get("fokus") == "true",
          str(geladen))
    time.sleep(0.5)
    sway.taste("-k", "space")
    ziel = eingang + "/export.txt"
    da = wait_until(lambda: os.path.exists(ziel) and open(ziel).read() == "EXPORT-INHALT\n", 10)
    check("Speichern: Export nach einer Taste landet im Eingang", da, k.log()[-600:])
    check("Speichern: WebKitGTK meldet dabei eine Geste des Nutzers", "download gestartet geste=True" in k.log(),
          k.log()[-600:])
    k.ende()
    for url, name in ((TEST + "/export.html?selbst", "Export ohne Klick"),
                      (TEST + "/zum-download.html", "Anhang ohne Klick (/zum-download.html)")):
        leer = RT + "/eingang-%d" % (Kachel.nr + 1)
        ordner(leer)
        k = Kachel(sway, "gtk", url, ["--download-ordner", leer])
        sway.fenster_von(k.proc.pid)
        time.sleep(5)
        check("Speichern: %s wird abgelehnt, nichts im Eingang" % name,
              not os.listdir(leer) and "download abgelehnt" in k.log(), "%s | %s" % (os.listdir(leer), k.log()[-500:]))
        k.ende()


def teil_leiste(sway):
    if not LAYER_SO:
        check("Leiste: libgtk4-layer-shell.so.0 vorhanden", False)
        return
    leiste = Kachel(sway, "gtk", TEST + "/B.html?leiste", ["--leiste", "52"], {"LD_PRELOAD": LAYER_SO})
    check("Leiste: gtk4-layer-shell wird unterstützt", leiste.warte_log("layer-shell unterstützt=True"),
          leiste.log()[-600:])
    k = Kachel(sway, "gtk", TEST + "/A.html?unter-leiste")
    sway.fenster_von(k.proc.pid)

    def flaeche():
        g = next((x for x in sway.fenster() if x["pid"] == k.proc.pid), None)
        return g["rect"] if g and g["rect"]["height"] == HOEHE - 52 else None
    rect = wait_until(flaeche, 10)
    check("Leiste: Kachel bekommt die Fläche ohne die 52 px der Leiste", rect is not None,
          str(next((x for x in sway.fenster() if x["pid"] == k.proc.pid), None)))
    time.sleep(2)
    px = sway.pixel()
    check("Leiste: unten 52 px die Leisten-Seite (Farbe B), darüber die Kachel (Farbe A)",
          nahe(px(960, HOEHE - 26), farbe("B")) and nahe(px(960, HOEHE - 80), farbe("A")),
          "unten %s, darüber %s" % (px(960, HOEHE - 26), px(960, HOEHE - 80)))
    sway.bild("gtk-probe-2-leiste")
    k.ende()
    leiste.ende()


def teil_kopf(sway):
    k = Kachel(sway, "gtk", TEST + "/C.html?kopf", ["--kopf=immer"])
    sway.fenster_von(k.proc.pid)
    k.warte_log("laden finished")
    time.sleep(2)
    px = sway.pixel()
    c = farbe("C")
    check("Kopfleiste aus GTK-Knöpfen oben über der Seite", not nahe(px(960, 4), c) and nahe(px(960, 200), c),
          "oben %s, Mitte %s" % (px(960, 4), px(960, 200)))
    sway.bild("gtk-probe-3-kopfleiste")
    k.ende()


def ram(sway, engine, name, urls, warten=25):
    ks = []
    for u in urls:
        ks.append(Kachel(sway, engine, u))
        time.sleep(1)
    time.sleep(warten)
    alle = [p for k in ks for p in k.pids()]
    summe, n = pss(alle)
    starter = pss([k.proc.pid for k in ks])[0]
    fenster = len(sway.fenster())
    teile = {}
    for p in alle:
        teile[comm(p)] = teile.get(comm(p), 0) + pss([p])[0]
    print("MESSUNG ram,%s,%s,%d,%d,%d,%d,%d" % (engine, name, len(urls), fenster, summe, n, starter), flush=True)
    print("MESSUNG ram-teile,%s,%s,%s" % (engine, name, ";".join("%s=%d" % kv for kv in sorted(teile.items()))),
          flush=True)
    for k in ks:
        k.ende()
    time.sleep(2)
    return summe


def startzeit(sway, engine, laeufe=3):
    werte = []
    for i in range(laeufe + 1):
        name = "%s-%d-%d" % (engine, i, int(time.time() * 1000) % 100000)
        ab = len(reports())
        k = Kachel(sway, engine, TEST + "/start.html?name=" + name)
        r = wait_until(lambda: neue_berichte(ab, seite="start", name=name), 30)
        if r and i > 0:     # der erste Lauf ist der Vorlauf (Platte, Caches)
            werte.append(int(r[0]["t"]) - int(k.t_start * 1000))
        k.ende()
        time.sleep(1.5)
    print("MESSUNG start,%s,%s" % (engine, ",".join(str(w) for w in werte)), flush=True)
    return statistics.median(werte) if werte else None


def cpu_ticks(pids):
    summe = 0
    for p in pids:
        try:
            with open("/proc/%d/stat" % p) as f:
                teile = f.read().rsplit(")", 1)[1].split()
            summe += int(teile[11]) + int(teile[12])      # utime, stime (Felder 14 und 15)
        except (OSError, IndexError, ValueError):
            continue
    return summe


def bildrate(sway, engine):
    ab = len(reports())
    k = Kachel(sway, engine, TEST + "/last.html?" + engine)
    time.sleep(3)
    k0, s0, t0 = cpu_ticks(k.pids()), cpu_ticks([sway.proc.pid]), time.monotonic()
    time.sleep(8)
    k1, s1, t1 = cpu_ticks(k.pids()), cpu_ticks([sway.proc.pid]), time.monotonic()
    rs = [r for r in neue_berichte(ab, seite="last")]
    k.ende()
    hz = os.sysconf("SC_CLK_TCK")
    print("MESSUNG cpu,%s,kachel=%.2f,sway=%.2f" % (engine, (k1 - k0) / hz / (t1 - t0), (s1 - s0) / hz / (t1 - t0)),
          flush=True)
    raten = []
    for a, b in zip(rs, rs[1:]):
        dt = int(b["t"]) - int(a["t"])
        if a.get("lade") == b.get("lade") and dt > 0:
            raten.append((int(b["bilder"]) - int(a["bilder"])) * 1000.0 / dt)
    raten = raten[2:]    # Anlauf
    wert = statistics.median(raten) if raten else 0
    print("MESSUNG fps,%s,%.1f,%s" % (engine, wert, ",".join("%.0f" % r for r in raten)), flush=True)
    return wert


def mini_messung():
    """Nur MiniBrowser (C) statt des Probe-Starters (Python): RAM, Start und Bildrate."""
    if not MINI:
        check("MiniBrowser vorhanden", False)
        return finish()
    start_probe_server()
    stop_service()
    sway = Sway()
    try:
        for engine in ("mini", "mini-cairo"):
            ram(sway, engine, "lokal1", LOKAL[:1])
            ram(sway, engine, "lokal6", LOKAL + [u + "2" for u in LOKAL])
        info("Start mini (Median, ms): %s" % startzeit(sway, "mini"))
        info("Bilder pro Sekunde mini (Median): %.1f" % bildrate(sway, "mini"))
    finally:
        sway.ende()
        subprocess.run(["pkill", "-u", "one", "-f", "MiniBrowser"], check=False)
        time.sleep(1)
        shutil.rmtree(RT, ignore_errors=True)
    return finish()


def main():
    pakete = subprocess.run(["dpkg-query", "-W", "-f", "${Package} ${Version}\n", "libwebkitgtk-6.0-4", "python3-gi",
                             "libgtk-4-1", "libgtk4-layer-shell0", "libwpewebkit-2.0-1", "cog"],
                            capture_output=True, text=True).stdout.strip().replace("\n", "; ")
    info("Pakete: %s" % pakete)
    if "libwebkitgtk-6.0-4" not in pakete:
        check("Probe-Pakete installiert", False, pakete)
        return finish()
    if "--mini" in sys.argv:
        return mini_messung()
    start_probe_server()
    stop_service()      # tty1-Sitzung und Headless-Dienst anhalten: weniger Last und Speicher neben der Messung (wie H1)
    netz = subprocess.run(["python3", "-c", "import urllib.request; urllib.request.urlopen('https://www.debian.org/', "
                           "timeout=8)"], preexec_fn=als_one, capture_output=True, timeout=20).returncode == 0
    info("Netz für one ins Internet: %s" % ("ja" if netz else "nein (web6 entfällt)"))
    sway = Sway()
    try:
        teil_kachel(sway)
        teil_hochladen(sway)
        teil_speichern(sway)
        teil_leiste(sway)
        teil_kopf(sway)
        if "--ohne-messung" not in sys.argv:
            lokal = LOKAL
            for engine in ("cog", "gtk"):
                ram(sway, engine, "lokal1", lokal[:1])
                ram(sway, engine, "lokal3", lokal)
                ram(sway, engine, "lokal6", lokal + [u + "2" for u in lokal])
                if netz and "--ohne-web" not in sys.argv:
                    ram(sway, engine, "web6", WEB6, warten=30)
            ram(sway, "gtk-cairo", "lokal1", lokal[:1])
            ram(sway, "gtk-cairo", "lokal6", lokal + [u + "2" for u in lokal])
            for engine in ("cog", "gtk"):
                info("Start %s (Median, ms): %s" % (engine, startzeit(sway, engine)))
            for engine in ("cog", "gtk", "gtk-cairo"):
                info("Bilder pro Sekunde %s (Median): %.1f" % (engine, bildrate(sway, engine)))
    finally:
        sway.ende()
        subprocess.run(["pkill", "-u", "one", "-f", "probe_gtk_kachel.py"], check=False)
        subprocess.run(["pkill", "-u", "one", "-x", "cog"], check=False)
        time.sleep(1)
        shutil.rmtree(RT, ignore_errors=True)
    return finish()


if __name__ == "__main__":
    sys.exit(main())
