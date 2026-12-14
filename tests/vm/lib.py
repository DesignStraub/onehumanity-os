"""Hilfen für VM-Tests. Laufen als root in der VM (python3 …)."""
import atexit
import glob
import itertools
import json
import os
import pwd
import re
import shutil
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib

RT = "/run/onehumanity-os"
PORT = 7777
SERVICE = "onehumanity-os-headless"
ARTIFACTS = "/var/tmp/onehumanity-os-artifacts"
TEST = "http://127.0.0.1:8099"

_results = []


def ok(name):
    _results.append((True, name))
    print("  OK    " + name, flush=True)


def bad(name, detail=""):
    _results.append((False, name))
    print("  FEHLT %s%s" % (name, (" – " + str(detail)) if detail else ""), flush=True)


def check(name, cond, detail=""):
    if cond:
        ok(name)
    else:
        bad(name, detail)
    return bool(cond)


def info(text):
    print("  INFO  " + text, flush=True)


def finish():
    failed = [n for good, n in _results if not good]
    print("%d Prüfungen, %d fehlgeschlagen" % (len(_results), len(failed)))
    sys.exit(1 if failed else 0)


def sh(args, user=None, env=None, check_rc=False, timeout=60):
    cmd = list(args)
    if user:
        e = ["env", "XDG_RUNTIME_DIR=" + RT] + ["%s=%s" % kv for kv in (env or {}).items()]
        cmd = ["runuser", "-u", user, "--"] + e + cmd
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if check_rc and p.returncode != 0:
        raise RuntimeError("%s: %s" % (cmd, p.stderr.decode()))
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def wait_until(fn, timeout=20.0, step=0.25):
    end = time.monotonic() + timeout
    while True:
        try:
            v = fn()
            if v:
                return v
        except Exception:
            v = None
        if time.monotonic() > end:
            return v
        time.sleep(step)


# --- Dienst ----------------------------------------------------------------
STATE_DIR = "/home/one/.local/state/onehumanity-os"
# Schritt 5: auch Automatik und Bild des Sperrbildschirms – sonst startet jeder folgende Test gesperrt.
ZUSTAND = ("zuletzt.json", "zuletzt-gescheitert.json", "start.json", "layouts.json", "layouts-ungueltig.json",
           "sperre.json", "sperre-bild")
# Account-Manager H2: Das Passwort des Geräts (Hash, Fehlversuche) liegt beim Einstellungs-Dienst, nur für root.
KONTO = "/var/lib/onehumanity-os/konto/passwort.json"
DIENST = "onehumanity-os-einstellungen"
DIENST_SOCKET = "/run/onehumanity-os-einstellungen/dienst.sock"


def konto():
    """Inhalt der Passwort-Datei des Einstellungs-Dienstes oder None (die Tests laufen als root)."""
    try:
        with open(KONTO) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def passwort_weg():
    """Ein liegen gebliebenes Passwort (abgebrochener Test) samt Fehlversuchen löschen. Der Dienst liest die Datei
    nur beim Start: danach neu starten (nur dann – sonst bleibt er unberührt)."""
    if os.path.lexists(KONTO) and konto() != {"version": 1}:
        os.unlink(KONTO)
        sh(["systemctl", "restart", DIENST])
        wait_until(lambda: os.path.exists(DIENST_SOCKET), 10)


def clear_zuletzt():
    """E3/E5/S5: letzten Zustand, Startzähler, eigene Layouts und Sperre löschen, damit jeder Test leer beginnt;
    seit H2 auch ein Passwort beim Einstellungs-Dienst."""
    for n in ZUSTAND:
        try:
            os.unlink(os.path.join(STATE_DIR, n))
        except FileNotFoundError:
            pass
    passwort_weg()


def stop_service():
    sh(["systemctl", "stop", "onehumanity-os-session", SERVICE])
    sh(["systemctl", "reset-failed", SERVICE])


def restart_service(keep_state=False, wait_shell=True):
    # Die echte tty1-Sitzung (M7) nutzt dasselbe Laufzeitverzeichnis: für die Headless-Tests anhalten.
    stop_service()
    if not keep_state:
        clear_zuletzt()
    shutil.rmtree(RT, ignore_errors=True)
    sh(["systemctl", "start", SERVICE], check_rc=True)
    if wait_shell and not wait_until(lambda: leisten(), 30):
        raise RuntimeError("Shell erscheint nicht")


def start_probe_server():
    sh(["systemctl", "stop", "onehumanity-os-probe"])
    sh(["systemctl", "reset-failed", "onehumanity-os-probe"])
    sh(["systemd-run", "--quiet", "--unit=onehumanity-os-probe", "-p", "DynamicUser=yes",
        "python3", "/usr/local/lib/onehumanity-os-tests/probe_server.py", "8099", str(PORT)], check_rc=True)
    up = wait_until(lambda: b"Kachel A" in urllib.request.urlopen(TEST + "/A.html", timeout=2).read(), 10)
    if not up:
        raise RuntimeError("Testserver auf 8099 startet nicht (Port belegt?)")


def reports():
    with urllib.request.urlopen(TEST + "/reports", timeout=5) as r:
        return json.loads(r.read())


# --- CLI -------------------------------------------------------------------
def ctl(*args):
    rc, out, err = sh(["/usr/local/bin/onectl"] + list(args), user="one")
    try:
        data = json.loads(out) if out.strip() else None
    except ValueError:
        data = {"raw": out, "stderr": err}
    return rc, data


def state():
    return ctl("state")[1]


def tiles():
    s = state()
    return {t["id"]: dict(t, output=o["name"]) for o in s["outputs"] for t in o["tiles"]}


# --- Sway (nur zur Prüfung von außen, wie im Auftrag: swaymsg -t get_tree) ----
def swaysock():
    return glob.glob(RT + "/sway-ipc.*.sock")[0]


def swaymsg(*args):
    rc, out, err = sh(["swaymsg", "-s", swaysock()] + list(args), user="one")
    if rc != 0:
        raise RuntimeError(err or out)
    return json.loads(out) if out.strip().startswith(("{", "[")) else out


def windows():
    """[{id, pid, output, rect, scratch, focused, inhalt}] aller Client-Fenster. inhalt: (Breite, Höhe) des Inhalts
    im Rahmen (window_rect), so groß zeichnet der Client."""
    out = []

    def walk(n, output, scratch):
        if n.get("type") == "output":
            output = n["name"]
            scratch = output == "__i3"
        if n.get("pid"):
            r = n["rect"]
            wr = n.get("window_rect") or r
            out.append({"id": n["id"], "pid": n["pid"], "output": output, "scratch": scratch,
                        "rect": (r["x"], r["y"], r["width"], r["height"]), "focused": n.get("focused"),
                        "inhalt": (wr["width"], wr["height"])})
        for c in n.get("nodes", []) + n.get("floating_nodes", []):
            walk(c, output, scratch)

    walk(swaymsg("-t", "get_tree"), None, False)
    return out


def shell_pids():
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/#token="])
    return [int(p) for p in out.split()]


def suche_pid():
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/suche#token="])
    pids = [int(p) for p in out.split()]
    return pids[0] if pids else None


def sperre_pid():
    """Sperr-Seite (S5): läuft von Anfang an und liegt versteckt im Scratchpad, solange nicht gesperrt ist."""
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/sperre#token="])
    pids = [int(p) for p in out.split()]
    return pids[0] if pids else None


def suche_token():
    pid = suche_pid()
    if pid is None:
        return None
    with open("/proc/%d/cmdline" % pid, "rb") as f:
        for a in f.read().split(b"\0"):
            if b"/suche#token=" in a:
                return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()
    return None


def suche_window():
    pid = suche_pid()
    for w in windows():
        if w["pid"] == pid:
            return w
    return None


def shell_windows():
    """Leisten, die Sway als Fenster kennt (ohne unser cog ab +onehumanity8). Für „die Leiste“: leisten()."""
    pids = set(shell_pids())
    return [w for w in windows() if w["pid"] in pids]


LEISTE_H = 52       # core.BAR_HEIGHT
LEISTE_B = 64       # core.LEISTE_BREITE (Leiste links oder rechts, PLAN.md 3zd)


def ausgaben_rects():
    return {o["name"]: (o["rect"]["x"], o["rect"]["y"], o["rect"]["width"], o["rect"]["height"])
            for o in swaymsg("-t", "get_outputs") if o.get("active")}


def leiste_ebene_von(pid):
    """Ausgabe, für die der Daemon diese Leiste als Ebene gestartet hat (ONEHUMANITY_COG_LEISTE), sonst None."""
    try:
        with open("/proc/%d/environ" % pid, "rb") as f:
            for teil in f.read().split(b"\0"):
                if teil.startswith(b"ONEHUMANITY_COG_LEISTE="):
                    return teil.split(b"=", 1)[1].decode()
    except (OSError, UnicodeDecodeError):
        pass
    return None


def leiste_rand_von(pid):
    """Rand der Leiste als Ebene: wie der Daemon sie mit ONEHUMANITY_COG_LEISTE_RAND gestartet hat, "oben" (unser cog
    ab +onehumanity20, Patch 0020, PLAN.md 3y), "links" oder "rechts" (ab +onehumanity22, Patch 0021, 3zd); sonst
    "unten"."""
    try:
        with open("/proc/%d/environ" % pid, "rb") as f:
            for z in f.read().split(b"\0"):
                if z in (b"ONEHUMANITY_COG_LEISTE_RAND=oben", b"ONEHUMANITY_COG_LEISTE_RAND=links",
                         b"ONEHUMANITY_COG_LEISTE_RAND=rechts"):
                    return z.split(b"=", 1)[1].decode("ascii")
    except OSError:
        pass
    return "unten"


def leiste_als_ebene_angelegt(name):
    """Hat cog die Leiste dieser Ausgabe als Ebene angelegt (Patch 0006 schreibt das ins Log der Leiste)?"""
    try:
        with open(os.path.join(RT, "logs", "shell-%s.log" % name), "rb") as f:
            return ("Leiste als Ebene auf %s," % name).encode() in f.read()
    except OSError:
        return False


def leisten():
    """Die Leisten je Ausgabe, wie windows(): {id, pid, output, rect, scratch, focused, ebene}. Als Fenster (Sway)
    oder als Ebene von wlr-layer-shell (unser cog ab +onehumanity8, Patch 0006 und 0008): Sway kennt kein Fenster; der
    Daemon hat sie mit ONEHUMANITY_COG_LEISTE gestartet, cog hat sie als Ebene angelegt. Ihr Rechteck ist der untere
    Rand der Ausgabe (unten verankert, volle Breite, 52 px; ab +onehumanity9 ist die Fläche höher, darüber liegt ein
    durchsichtiger Raum für die Tipp-Blase, das Rechteck bleibt die Leiste selbst), ab +onehumanity20 mit der
    Einstellung leiste.rand=oben der obere (leiste_rand_von), ab +onehumanity22 mit links oder rechts eine Spalte von
    LEISTE_B an diesem Rand (die Seite ist um den Raum für Menüs breiter). Eine Ebene ist nie im Scratchpad:
    Vorhang, Suche und alle Fenster liegen über ihr (ab +onehumanity9 außer, wenn sie ausgeblendet ist oder einen
    Tipp zeigt)."""
    fenster = {w["pid"]: w for w in windows()}
    rects = None
    res = []
    for pid in shell_pids():
        if pid in fenster:
            res.append(dict(fenster[pid], ebene=False))
            continue
        name = leiste_ebene_von(pid)
        if name is None or not leiste_als_ebene_angelegt(name):
            continue
        if rects is None:
            rects = ausgaben_rects()
        if name in rects:
            x, y, w, h = rects[name]
            rand = leiste_rand_von(pid)
            r = ((x, y, LEISTE_B, h) if rand == "links" else (x + w - LEISTE_B, y, LEISTE_B, h) if rand == "rechts"
                 else (x, y if rand == "oben" else y + h - LEISTE_H, w, LEISTE_H))
            res.append({"id": None, "pid": pid, "output": name, "scratch": False, "focused": False, "ebene": True,
                        "rect": r})
    return res


def visible_overlaps():
    # Die Suche ist die einzige erlaubte Überlagerung (F4) und zählt hier nicht.
    sp = suche_pid()
    vis = [w for w in windows() if not w["scratch"] and w["pid"] != sp]
    bad_pairs = []
    for a, b in itertools.combinations(vis, 2):
        ax, ay, aw, ah = a["rect"]
        bx, by, bw, bh = b["rect"]
        if ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah:
            bad_pairs.append((a["id"], b["id"]))
    return bad_pairs


def cog_pids_mit_url(url):
    """PIDs der cog-Prozesse von one, deren letztes Argument genau url ist. Ohne regulären Ausdruck: Adressen
    enthalten '.' und '?' (mit pgrep -f fand sich B.html?weiter=1 nie)."""
    rc, out, _ = sh(["pgrep", "-u", "one", "-x", "cog"])
    pids = set()
    for p in out.split():
        try:
            with open("/proc/%s/cmdline" % p, "rb") as f:
                args = f.read().split(b"\0")
        except OSError:
            continue                    # gerade beendet
        if args and args[-1] == b"":
            args = args[:-1]
        if args[:3] == [b"cog", b"-P", b"wl"] and args[-1] == url.encode("utf-8"):
            pids.add(int(p))
    return pids


def window_of_tile(tid):
    t = tiles().get(tid)
    if not t:
        return None
    pids = cog_pids_mit_url(t["url"])
    for w in windows():
        if w["pid"] in pids:
            return w
    return None


def wait_tile_rect(tid, rect, timeout=15):
    def f():
        w = window_of_tile(tid)
        return w and not w["scratch"] and w["rect"] == tuple(rect)
    return wait_until(f, timeout)


# --- HTTP (Shell-API über TCP) ---------------------------------------------
def shell_token():
    for pid in shell_pids():
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            args = f.read().split(b"\0")
        for a in args:
            if b"#token=" in a:
                frag = a.split(b"#", 1)[1].decode()
                return dict(p.split("=", 1) for p in frag.split("&"))["token"]
    return None


def http(method, path, headers=None, body=None, host=None):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (PORT, path), method=method, data=body)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    if host is not None:
        req.add_header("Host", host)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def png(w, h, rgb):
    """Einfarbiges PNG (für Bild-Tests)."""
    raw = b"".join(b"\0" + bytes(rgb) * w for _ in range(h))

    def ch(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b""))


def tastatur_halten():
    """Eine virtuelle Tastatur (wtype, das nur wartet) bis zum Ende des Tests oder der Sitzung (restart_service beendet
    sie mit Sway; danach neu aufrufen). Die Test-Sitzung (headless, ohne libinput) hat sonst keine, und ohne Tastatur
    meldet Sway keiner Fläche die Tastatur: Keine Seite hat dann den Fokus (test_fokus.py), was nur mit Fokus gilt
    (:focus, die kräftig blaue Auswahl der Dateien), sieht man nicht. Echte Geräte und die tty1-Sitzung (QEMU
    usb-kbd) haben immer eine Tastatur."""
    if not wait_until(lambda: glob.glob(RT + "/wayland-[0-9]"), 30):
        raise RuntimeError("keine Wayland-Sitzung")
    pw = pwd.getpwnam("one")
    t = subprocess.Popen(["/usr/bin/wtype", "-s", "600000"], user=pw.pw_uid, group=pw.pw_gid, extra_groups=[],
                         env={"XDG_RUNTIME_DIR": RT, "WAYLAND_DISPLAY": wayland_display()})

    def weg():
        if t.poll() is None:
            t.terminate()
            t.wait(10)
    atexit.register(weg)
    time.sleep(0.5)
    return t


def tasten(*args):
    """wtype mit Vorlauf. Jeder Aufruf legt eine neue virtuelle Tastatur an; deren erste Taste ging in der VM
    gelegentlich verloren (test_e4: 3 von 13 Läufen; F6 mit Entf am 5.12. bei jedem Lauf). Deshalb vorweg eine
    harmlose Umschalttaste und 150 ms Pause. Echte Tastaturen betrifft das nicht (eine Tastatur, eine Belegung).
    Jeder Aufruf hat seine eigene Belegung: Tastencode 1 ist Shift_L, dann folgen die Tasten in der Reihenfolge des
    Aufrufs. Wiederholt eine Webview noch eine Taste aus einem früheren Aufruf (Loslassen nicht bekommen), tippt sie
    mit der neuen Belegung andere Zeichen (test_suche am 6.12.: aus Escape wurden „ “ und „h“)."""
    sh(["wtype", "-P", "Shift_L", "-p", "Shift_L", "-s", "150"] + list(args), user="one",
       env={"WAYLAND_DISPLAY": wayland_display()}, check_rc=True)


def freie_felder(ausgabe=0):
    """Freie Felder, die die Leiste als Knöpfe zeigt: nur mit einem Desktop (shell.js renderDesktops)."""
    s = state()
    o = (s.get("outputs") or [{}])[ausgabe]
    if len(o.get("seiten") or [None]) > 1:
        return 0
    return max(0, len((s.get("layout_felder") or {}).get(o.get("layout"), [])) - len(o.get("tiles") or []))


def tasten_neues_fenster(kacheln, frei=0):
    """Tasten für die Leiste, nachdem Super+Enter ihr die Tastatur gab (noch kein Element im Fokus): Tab über die
    Felder der Desktops im Kleinen (eines je Kachel, dazu freie Felder) auf „+“, Enter öffnet die Suche
    (state.suche_offen). Seit 10.12. sind es die Felder (vorher die Einträge der Fensterliste, bis 8.12. „Voll“). Ein
    Tab zu wenig landet auf einem Feld (Enter holt das Fenster nach vorn), einer zu viel auf dem aktiven Fenster:
    beides ohne bleibende Folgen."""
    k = []
    for _ in range(kacheln + frei + 1):
        k += ["-k", "Tab", "-s", "60"]
    return k + ["-k", "Return"]


# --- Leiste: Desktops im Kleinen und das aktive Fenster (seit 10.12., PLAN.md 3p) ----------------------------------
# Form „schwebend“ bei 1280 x 800: Mitte der Leiste DOCK_Y. Links je Desktop ein Bild (28 px hoch, MINI_B breit: die
# Fläche 1280 x 748 im Kleinen), darin jedes Fenster als Feld in seiner Farbe (state tiles[].farbe, auf der dunklen
# Leiste „dunkel“) mit 1,5 px Rand, das aktive mit Ring (1,5 px Schrift, 1 px Leiste); freie Felder blass. 6 px
# rechts daneben „+“, so breit wie ein Bild. Ein Rechtsklick auf die Bilder öffnet darüber das Menü der Aufteilungen
# (.layout-wahl): der erste Eintrag an der linken Kante der Bilder, je 42 px breit mit 2 px Abstand, in der
# Reihenfolge von state.layouts. In der Mitte das aktive Fenster: [„←“ 28 px, nur wenn es zurück kann] 1 px [6 px,
# Farbfeld 12 px, 6 px] 1 px [Domain, nur bei Webseiten] 1 px [„×“ 28 px].
DOCK_Y = 800 - 10 - 19
BILD_OBEN_Y = DOCK_Y - 8        # obere Hälfte der Bilder (bei Vierteln liegt in der Mitte der Spalt)
BILD_UNTEN_Y = DOCK_Y + 8       # untere Hälfte
MINI_B = 48                     # round(28 * 1280 / 748), shell.js miniBreite
MINI_ABSTAND = 6


def rgb(farbe):
    return tuple(int(farbe[i:i + 2], 16) for i in (1, 3, 5))


def nahe(p, f, toleranz=14):
    return max(abs(a - b) for a, b in zip(p, f)) <= toleranz


def zeile(y, raw=None):
    w, _h, raw = _pixels() if raw is None else raw
    return [tuple(raw[(y * w + x) * 3:(y * w + x) * 3 + 3]) for x in range(w)]


def laeufe(px, farbe, toleranz=14):
    """[(von, bis)] zusammenhängender Pixel der Zeile px in dieser Farbe."""
    out = []
    for x, p in enumerate(px):
        if nahe(p, farbe, toleranz):
            if out and out[-1][1] == x - 1:
                out[-1][1] = x
            else:
                out.append([x, x])
    return [tuple(r) for r in out]


def fenster_rgb(tid, art="dunkel"):
    """Farbe einer Kachel auf der Leiste (state tiles[].farbe, dunkel oder hell)."""
    return rgb(((tiles().get(tid) or {}).get("farbe") or {}).get(art) or "#000000")


def felder_im_bild(farben, raw=None):
    """{Schlüssel: (x, y)}: Mitte des ersten (linken) Feldes je Farbe in den Bildern der Desktops, gesucht in der
    oberen und der unteren Hälfte (BILD_OBEN_Y, BILD_UNTEN_Y), Läufe von 5 bis 60 px. Das Farbfeld des aktiven
    Fensters (12 px, mittig) liegt zwischen diesen Zeilen."""
    raw = _pixels() if raw is None else raw
    oben, unten = zeile(BILD_OBEN_Y, raw), zeile(BILD_UNTEN_Y, raw)
    out = {}
    for k, f in farben.items():
        treffer = [(r[0], (r[0] + r[1]) // 2, y) for y, px in ((BILD_OBEN_Y, oben), (BILD_UNTEN_Y, unten))
                   for r in laeufe(px, f) if 5 <= r[1] - r[0] + 1 <= 60]
        if treffer:
            _von, x, y = min(treffer)
            out[k] = (x, y)
    return out


def bilder_links(farben, raw=None):
    """Linke Kante der Bilder (#desktops): Anfang des linken Laufs in einer der Farben, abzüglich Rand (1,5 px) und
    Ring (2,5 px, falls aktiv); auf 2 px genau, das reicht für Klicks (Menü: 42 px je Eintrag). None: nicht gefunden.
    Das linke Feld eines Bildes beginnt in jeder Aufteilung am linken Rand."""
    raw = _pixels() if raw is None else raw
    xs = [r[0] for y in (BILD_OBEN_Y, BILD_UNTEN_Y) for f in farben.values() for r in laeufe(zeile(y, raw), f)
          if 5 <= r[1] - r[0] + 1 <= 60]
    return min(xs) - 3 if xs else None


def plus_x(links, bilder=1):
    """Mitte von „+“ hinter so vielen Bildern (ohne Blättern)."""
    return links + bilder * (MINI_B + MINI_ABSTAND) + MINI_B // 2


def menue_eintrag_x(links, i):
    """Mitte des i-ten Eintrags im offenen Menü der Aufteilungen (0 „Voll“, 1 „Hälften“ …); links: Kante der Bilder
    (bilder_links), vor dem 10.12. die des Knopfs der Aufteilung."""
    return links + i * 44 + 21


def aktives_fenster(farbe, raw=None):
    """(von, bis) des Farbfelds des aktiven Fensters (.adr-farbe, 12 px, mittig in Höhe DOCK_Y). Felder der Bilder in
    derselben Farbe reichen höher (9 px über der Mitte noch Farbe) oder liegen nicht in der Mitte (Viertel). None:
    nicht gefunden."""
    raw = _pixels() if raw is None else raw
    ueber = zeile(DOCK_Y - 9, raw)
    for von, bis in laeufe(zeile(DOCK_Y, raw), farbe):
        if 10 <= bis - von + 1 <= 14 and not nahe(ueber[(von + bis) // 2], farbe):
            return von, bis
    return None


def zurueck_x(chip):
    """Mitte von „←“ beim aktiven Fenster, aus seinem Farbfeld (aktives_fenster)."""
    return chip[0] - 21


def zurueck_staerke(chip, raw=None):
    """Wie deutlich „←“ beim aktiven Fenster zu sehen ist (seit 10.12. abends steht er immer da, PLAN.md 3t): größter
    Abstand (0..255) eines Pixels um seine Mitte zum Grund der Fläche daneben. Blass (aria-disabled, 35 %) deutlich
    weniger als hell; 0: kein Pfeil. Der Zeiger darf nicht darauf liegen (Hover)."""
    w, _h, px = _pixels() if raw is None else raw
    x0 = zurueck_x(chip)

    def p(x, y):
        i = (y * w + x) * 3
        return tuple(px[i:i + 3])
    grund = p(x0 - 12, DOCK_Y - 12)
    return max(max(abs(a - b) for a, b in zip(p(x, y), grund))
               for x in range(x0 - 8, x0 + 9) for y in range(DOCK_Y - 8, DOCK_Y + 9))


def schliessen_x(chip):
    """Mitte von „×“ beim aktiven Fenster ohne Domain (System-Kachel), aus seinem Farbfeld."""
    return chip[1] + 22


# --- Kopfleiste am Fenster (cog-Patch 0018, PLAN.md 3u, 11.12.) ------------------------------------------------------
# Seit 3u ist das aktive Fenster unten in der Leiste (aktives_fenster, zurueck_x, schliessen_x) standardmäßig aus;
# Zurück, Vor, Neu laden und Schließen hat jedes Fenster in seiner Kopfleiste.
KOPF_H = 32


def zeiger_pfad(*punkte, warten=True, breite=1280, hoehe=800):
    """zeiger.py pfad als one, ein Gerät für den ganzen Weg. Punkte je (x, y, halten); halten negativ: dort klicken,
    "d…": linke Taste drücken, "u…": loslassen. warten=False: im Hintergrund (Popen), etwa für ein Bild unterwegs."""
    cmd = ["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
           os.path.join(os.path.dirname(os.path.abspath(__file__)), "zeiger.py"), "pfad", str(breite), str(hoehe)]
    cmd += [str(p) for p in punkte]
    if not warten:
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sh(cmd, check_rc=True)
    return None


def kopf_zeigen(rect, halten=800):
    """Punkte für zeiger_pfad: aus der Seite der Kachel rect (x, y, b, h) an ihre Oberkante und dort halten; nach
    180 ms zeigt cog die Kopfleiste."""
    x, y, w, _h = rect
    return (x + w // 2, y + 200, 150, x + w // 2, y + 3, halten)


def kopf_knopf(rect, welcher):
    """Mitte eines Knopfs der Kopfleiste der Kachel rect: zurueck, vor, neu (je 28 x 24 px, links ab 6 px) oder
    schliessen (rechts)."""
    x, y, w, _h = rect
    return {"zurueck": (x + 20, y + 16), "vor": (x + 50, y + 16), "neu": (x + 80, y + 16),
            "schliessen": (x + w - 20, y + 16)}[welcher]


def kopf_pfeil_staerke(rect, raw=None):
    """Wie deutlich „←“ in der stehenden Kopfleiste der Kachel rect zu sehen ist: größter Abstand (0..255) eines Pixels
    um seine Mitte zum Grund der Leiste rechts von „↻“. Blass (es geht nicht zurück, 30 %) deutlich weniger als hell;
    der Zeiger darf nicht darauf liegen (Hover)."""
    w, _h, px = _pixels() if raw is None else raw
    cx, cy = kopf_knopf(rect, "zurueck")

    def p(x, y):
        i = (y * w + x) * 3
        return tuple(px[i:i + 3])
    grund = p(rect[0] + 104, cy)
    return max(max(abs(a - b) for a, b in zip(p(x, y), grund))
               for x in range(cx - 8, cx + 9) for y in range(cy - 8, cy + 9))


# --- Screenshots -----------------------------------------------------------
def wayland_display():
    return sorted(glob.glob(RT + "/wayland-[0-9]"))[0]


def screenshot(name, output="HEADLESS-1"):
    os.makedirs(ARTIFACTS, exist_ok=True)
    tmp = RT + "/shot.png"
    sh(["grim", "-o", output, tmp], user="one", env={"WAYLAND_DISPLAY": wayland_display()}, check_rc=True)
    dst = os.path.join(ARTIFACTS, name + ".png")
    shutil.copy(tmp, dst)
    os.unlink(tmp)
    info("Screenshot: artifacts/%s.png" % name)


def _pixels(output="HEADLESS-1"):
    tmp = RT + "/px.ppm"
    sh(["grim", "-t", "ppm", "-o", output, tmp], user="one", env={"WAYLAND_DISPLAY": wayland_display()}, check_rc=True)
    with open(tmp, "rb") as f:
        data = f.read()
    os.unlink(tmp)
    magic, dims, maxval, raw = data.split(b"\n", 3)
    w, h = map(int, dims.split())
    return w, h, raw


def unpainted_tiles(output="HEADLESS-1", ox=0):
    """Sichtbare Kachel-Fenster, deren Feld am rechten/unteren Rand schwarz ist
    (Inhalt nicht auf die Feldgröße gezeichnet). Testseiten sind nie schwarz.
    Dazu Kacheln, die laut Daemon sichtbar sind, deren Fenster Sway aber noch nicht zeigt: Neue Fenster liegen bis
    dahin unsichtbar im Scratchpad (6.12.); auf einer langsamen VM kann das nach dem Start einer Kachel 1 bis 2 s
    dauern, und ohne diese Prüfung hielte die Wartefunktion eine noch fehlende Kachel für fertig gezeichnet."""
    out = []
    for tid, t in tiles().items():
        # nur Web-Kacheln: window_of_tile findet sie über die Adresse in cogs Befehlszeile (System-Kacheln haben
        # eine Pseudo-Adresse wie "einstellungen:", App-Kacheln weitere Optionen mit eigenem Wert)
        if t.get("visible") and t.get("output") == output and t.get("art") == "web":
            win = window_of_tile(tid)
            if win is None or win["scratch"]:
                out.append(tid)
    if out:
        return out
    w, h, raw = _pixels(output)
    for win in windows():
        if win["scratch"] or win["output"] != output or win["rect"][3] <= 52:
            continue
        x, y, ww, hh = win["rect"]
        for px, py in ((x + ww - 4, y + hh // 2), (x + ww // 2, y + hh - 4)):
            px -= ox
            i = (py * w + px) * 3
            if raw[i:i + 3] == b"\x00\x00\x00":
                out.append(win["id"])
                break
    return out


def wait_painted(output="HEADLESS-1", ox=0, timeout=5):
    return wait_until(lambda: not unpainted_tiles(output, ox), timeout) or not unpainted_tiles(output, ox)


def farbe_ist(rect, farbe, output="HEADLESS-1"):
    """Hat das Feld rect (x, y, w, h) am rechten Rand, auf halber Höhe, die Farbe farbe (je Kanal ±6)? Dort steht bei
    den Testseiten und den eigenen Seiten von cog (Patch 0014, 0015) weder Text noch Knopf, nur die Fläche der Seite."""
    w, _h, raw = _pixels(output)
    x, y = rect[0] + rect[2] - 6, rect[1] + rect[3] // 2
    i = (y * w + x) * 3
    return all(abs(raw[i + k] - farbe[k]) <= 6 for k in range(3))


def cog_nr():
    """Nummer unseres cog-Pakets (+onehumanityN), 0 für Debians cog."""
    _rc, out, _ = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity(\d+)$", out.strip())
    return int(m.group(1)) if m else 0


def log_von(key):
    """Log eines Prozesses des Daemons (Kachel "tile-<id>", System-Kachel "sys-<art>-<id>", …); leer, wenn es fehlt."""
    try:
        with open(os.path.join(RT, "logs", key + ".log"), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""
