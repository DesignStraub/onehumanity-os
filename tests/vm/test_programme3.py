#!/usr/bin/env python3
"""3i S3: Portale und Dateidialog im Teilbereich der Kachel. Als root in der VM (Profil dev), Headless-Sitzung.

Braucht die Option und mpv (io.mpv.Mpv, wie test_programme2). Fehlt eins, schaltet der Test es selbst ein (Netz zu
deb.debian.org bzw. dl.flathub.org) und räumt es am Ende wieder ab. Die Sonde (portal_sonde.py) läuft in der Sandbox
von mpv (python3 der Laufzeit) als one und ruft den Dateidialog auf, wie es ein Programm tut
(org.freedesktop.portal.FileChooser). Bis S4 startet der Test die Sandbox selbst, mit XDG_RUNTIME_DIR /run/user/1001
und dem Bus der Portale.

Geprüft:
- Start der Sitzung: Der Daemon bittet den Programm-Dienst um die Portale. Beide Einheiten laufen als one, an die
  Sitzung gebunden, und das Dokument-Portal hängt unter /run/user/1001/doc ein. Der Bus läuft ohne Fähigkeiten, mit
  NoNewPrivs und deutsch.
- Was die Bus-Einheit sieht (nsenter in ihren Mount-Namespace): in /var/lib/onehumanity-os nur programme/portale, in
  /home nur one/Dateien, in /run/user nur 1001. Die Laufzeit-Ordner der Sitzung und der beiden Dienste sind leer; den
  Wayland-Socket der Sitzung gibt es nur unter portale/wayland.
- Öffnen (Aufteilung „Voll“): Der Dialog erscheint im Teilbereich der gewählten Kachel (layout.popup_teilung, deutsches
  Mindestmaß 800 × 380) und hat die Tastatur; er bleibt so (GTK braucht nicht mehr Platz).
  - Klick auf die erste Datei und „Öffnen“: Die Sonde bekommt genau diese. In der Sandbox ist sie lesbar und
    beschreibbar; die andere Datei im selben Ordner sieht die Sandbox nicht.
  - Danach hat die Kachel ihr ganzes Feld und die Tastatur wieder.
- Speichern: Die Sandbox schreibt eine neue Datei nach ~/Dateien (gehört one).
- Kachel zu (Aufteilung „Hälften“: 622 px sind zu schmal, der Dialog deckt die Kachel als Reiter), während der Dialog
  offen ist: Der Dialog geht mit zu, Antwort 2.
- Ohne Kachel (Suche zu): Der Dialog steht mittig (layout.popup_mitte) und hat die Tastatur. „Abbrechen“ (dort lag
  vorher das Plus der Ebene): Antwort 1, keine Suche.
- Neustart der Sitzung: Die Portale enden mit ihr, und der Daemon startet sie neu.
- Befehl portale am Dienst (als one, wie vom Daemon):
  - aus stoppt beide Einheiten: kein Mount mehr, /run/user/1001 weg.
  - an startet sie wieder; ein zweites an tut nichts.
  - Ein falscher Socket-Name gibt bad_params, ein fehlender not_found.
Nach jedem Schritt: übrige Dialoge, Sonden und Sandbox weg (ein Fehler zieht keine weiteren nach sich).
Aufräumen (immer): Proben, Sonden und Dialoge weg. Option und mpv nur, wenn der Test sie eingeschaltet bzw.
installiert hat; das Ausschalten stoppt dann auch die Portale (geprüft). Screenshots: artifacts/programme3-*.png.
"""
import json
import os
import pwd
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lib import (LEISTE_H, TEST, ausgaben_rects, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, swaymsg, tiles, wait_until, wayland_display, window_of_tile, windows)

sys.path.insert(0, "/usr/local/lib/onehumanity-os/aktuell")
from onehumanity_os import layout as L  # noqa: E402
from onehumanity_os import portale as P  # noqa: E402

K = "io.mpv.Mpv"
ONE = pwd.getpwnam("one")
UID = ONE.pw_uid
LZ = P.laufzeit_ordner(UID)                      # /run/user/1001
DOK = P.dok_pfad(UID)
SOCKET = "/run/onehumanity-os-programme/dienst.sock"
SONDE = os.path.join(HERE, "portal_sonde.py")
ORDNER = "/home/one/Dateien/onehumanity-probe-s3"
GEWAEHLT, ANDERE, NEU = "a-gewaehlt.txt", "b-andere.txt", "c-gespeichert.txt"
INHALT = {GEWAEHLT: "gewaehlt-s3\n", ANDERE: "andere-s3\n"}
GAP = 12                                         # ONEHUMANITY_GAP (Vorgabe)
AUSGABE = "HEADLESS-1"
W, H = 1280, 800                                 # zeiger.py: absolute Koordinaten der ersten Ausgabe
VOLL, HAELFTE = (12, 12, 1256, 724), (12, 12, 622, 724)    # Felder bei 1280 × 800, Abstand 12, Leiste 52
# Lage im Dialog (GTK 3.24, Adwaita, Kopfleiste; Versuch 5, deutsch im ersten Lauf am 9.12.): Knöpfe 22 px unter der
# Oberkante, „Abbrechen“ links, „Auswählen“/„Speichern“ rechts, je 6 px vom Rand und mindestens 70 px breit: 36 px vom
# Rand trifft beide. Die Seitenleiste ist deutsch 200 px breit („Persönlicher Ordner“), die erste Zeile der Liste liegt
# 131 px unter der Oberkante (24 px hoch).
KNOPF_Y, KNOPF_RAND = 22, 36
SEITENLEISTE, ZEILE1_Y = 200, 131


# --- Hilfen ------------------------------------------------------------------------------------------------
def status():
    rc, r = ctl("befehl", "programme.status")
    return (r or {}).get("ergebnis") or {}


def fertig(timeout):
    return wait_until(lambda: (lambda s: s if s and s.get("vorgang") is None else None)(status()), timeout, step=2.0)


def zustaende():
    rc, out, _ = sh(["systemctl", "is-active", P.EINHEIT_BUS, P.EINHEIT_DOK])
    return out.split()


def laufen():
    return zustaende() == ["active", "active"]


def gestoppt():
    return all(z in ("inactive", "failed") for z in zustaende())


def eingehaengt():
    with open("/proc/1/mountinfo") as f:
        return P.eingehaengt(f.read(), DOK)


def eigenschaft(einheit, name):
    rc, out, _ = sh(["systemctl", "show", "-p", name, "--value", einheit])
    return out.strip()


def proc_status(pid):
    with open("/proc/%d/status" % pid) as f:
        return dict(z.split(":", 1) for z in f.read().splitlines() if ":" in z)


def proc_env(pid):
    try:
        with open("/proc/%d/environ" % pid, "rb") as f:
            roh = f.read().decode("utf-8", "replace")
    except OSError:
        return {}
    return dict(e.split("=", 1) for e in roh.split("\0") if "=" in e)


def dialoge():
    return [w for w in windows() if P.ist_dialog(w["pid"])]


def dialog_ids():
    return {w["id"] for w in dialoge()}


def dialog_da(vorher, timeout=40):
    """Der neue Dialog (nicht einer von vorher), sobald er sichtbar ist."""
    d = wait_until(lambda: [w for w in dialoge() if not w["scratch"] and w["id"] not in vorher], timeout)
    return d[0] if d else None


def reste_weg(sonden):
    """Nach einem Schritt: übrige Dialoge zu, Sonden und Sandbox weg – ein Fehler zieht so keine weiteren nach sich."""
    for d in dialoge():
        try:
            swaymsg("[con_id=%d] kill" % d["id"])
        except RuntimeError:
            pass
    for s in sonden:
        if s.p.poll() is None:
            s.p.kill()
    sh(["flatpak", "kill", K], user="one")
    wait_until(lambda: not dialoge(), 5)


def aufteilung(tid, name, feld):
    rc, r = ctl("layout", name, "--output", AUSGABE)
    ok = rc == 0 and wait_until(lambda: (lambda w: w and not w["scratch"] and w["rect"] == feld)(window_of_tile(tid)),
                                10)
    check("Aufteilung „%s“: Kachel im Feld %s" % (name, feld), ok, (r, window_of_tile(tid)))
    time.sleep(0.5)
    return bool(ok)


def fenster(wid):
    return next((w for w in windows() if w["id"] == wid), None)


def klick(x, y):
    sh(["python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), str(W), str(H)], user="one",
       env={"WAYLAND_DISPLAY": wayland_display()}, check_rc=True)
    time.sleep(0.5)


def im_programm(skript, *args):
    """sh -c skript in der Sandbox von mpv, als one, mit dem Bus der Portale (wie später der Daemon in S4)."""
    env = {"HOME": ONE.pw_dir, "XDG_RUNTIME_DIR": LZ, "DBUS_SESSION_BUS_ADDRESS": P.BUS}
    return sh(["flatpak", "run", "--command=sh", K, "-c", skript, "sh"] + list(args), user="one", env=env,
              timeout=120)


class Sonde:
    """portal_sonde.py in der Sandbox von mpv, als one; ihre JSON-Zeilen liest ein Faden mit."""

    def __init__(self, auftrag):
        with open(SONDE) as f:
            code = f.read()
        env = {"HOME": ONE.pw_dir, "XDG_RUNTIME_DIR": LZ, "DBUS_SESSION_BUS_ADDRESS": P.BUS, "LANG": "C.UTF-8"}
        cmd = (["runuser", "-u", "one", "--", "env"] + ["%s=%s" % kv for kv in sorted(env.items())]
               + ["flatpak", "run", "--command=python3", K, "-c", code, json.dumps(auftrag)])
        self.zeilen = []
        self.p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        threading.Thread(target=self._lesen, daemon=True).start()

    def _lesen(self):
        for z in self.p.stdout:
            self.zeilen.append(z.decode("utf-8", "replace").rstrip())

    def antwort(self, timeout=15):
        def f():
            for z in list(self.zeilen):
                try:
                    d = json.loads(z)
                except ValueError:
                    continue
                if isinstance(d, dict) and ("antwort" in d or "fehler" in d):
                    return d
            return None
        return wait_until(f, timeout)

    def ende(self):
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait(5)


def pfad_von(a):
    return urllib.parse.unquote(urllib.parse.urlparse((a.get("uris") or [""])[0]).path)


def erwartet(vorher, ausgabe):
    """(Kachel, Dialog) nach layout.popup_teilung; Reiter: (None, Dialog über der versteckten Kachel)."""
    inhalt, popup = L.popup_teilung(vorher, GAP)
    if inhalt is not None:
        return tuple(inhalt), tuple(popup)
    o = ausgaben_rects()[ausgabe]
    return None, tuple(L.popup_reiter(vorher, (o[0], o[1], o[2], o[3] - LEISTE_H), gap=GAP))


def im_teilbereich(d, tid, vorher):
    """Wartet, bis Dialog und Kachel so liegen wie erwartet; prüft das und die Tastatur. -> Rechteck des Dialogs."""
    inhalt, popup = erwartet(vorher, AUSGABE)

    def liegt():
        dd, kw = fenster(d["id"]), window_of_tile(tid)
        if not dd or not kw or dd["scratch"] or dd["rect"] != popup:
            return False
        return kw["scratch"] if inhalt is None else (not kw["scratch"] and kw["rect"] == inhalt)
    ok = wait_until(liegt, 10)
    dd, kw = fenster(d["id"]), window_of_tile(tid)
    if inhalt is None:
        check("Dialog als Reiter über der Kachel %s: %s, die Kachel wartet versteckt" % (vorher, popup), ok,
              (dd and dd["rect"], kw and kw["scratch"]))
    else:
        check("Dialog im Teilbereich der Kachel: Kachel %s, Dialog %s" % (inhalt, popup), ok,
              (kw and kw["rect"], dd and dd["rect"]))
    check("Dialog hat die Tastatur", dd and dd.get("focused"), dd)
    time.sleep(2.0)                                  # Nachkontrolle: Bräuchte GTK mehr, legte der Kern neu an
    dd = fenster(d["id"])
    check("liegt nach 2 s noch so (GTK braucht nicht mehr Platz)", dd and dd["rect"] == popup, dd)
    return popup


def kachel_wieder_ganz(tid, vorher):
    ok = wait_until(lambda: (lambda kw: kw and not kw["scratch"] and kw["rect"] == vorher and kw.get("focused"))(
        window_of_tile(tid)), 10)
    check("Dialog zu: Kachel wieder im ganzen Feld %s und mit der Tastatur" % (vorher,), ok, window_of_tile(tid))


# --- Schritte ----------------------------------------------------------------------------------------------
def voraussetzung():
    """Option an und mpv installiert; -> (selbst eingeschaltet, selbst installiert)."""
    selbst_an = selbst_installiert = False
    s = status()
    if s.get("zustand") != "an":
        rc, r = ctl("befehl", "programme.einschalten")
        selbst_an = check("Option einschalten angenommen", rc == 0, r)
        s = fertig(900) or {}
        if not check("Option an", s.get("zustand") == "an" and s.get("fehler") is None, s):
            return selbst_an, False
    else:
        info("Desktop-Programme waren schon an")
    if K not in (s.get("liste") or []):
        rc, r = ctl("befehl", "programm.installieren", "kennung=" + K)
        selbst_installiert = check("mpv installieren angenommen", rc == 0, r)
        s = fertig(1800) or {}
        check("mpv installiert", K in (s.get("liste") or []) and s.get("fehler") is None, s)
    else:
        info("mpv war schon installiert")
    return selbst_an, selbst_installiert


def einheiten(wann):
    """Beide Einheiten laufen (der Daemon hat sie gestartet), gebunden und eingehängt. -> MainPID des Busses."""
    ok = wait_until(lambda: laufen() and eingehaengt(), 60, step=0.5)
    check("%s: Portale laufen (Bus und Dokument-Portal), %s eingehängt" % (wann, DOK), ok, zustaende())
    if not ok:
        return None
    sitzung = "onehumanity-os-headless.service"
    check("Bus an die Sitzung gebunden (BindsTo, After)",
          sitzung in eigenschaft(P.EINHEIT_BUS, "BindsTo").split()
          and sitzung in eigenschaft(P.EINHEIT_BUS, "After").split(), eigenschaft(P.EINHEIT_BUS, "BindsTo"))
    check("Dokument-Portal an den Bus gebunden", P.EINHEIT_BUS in eigenschaft(P.EINHEIT_DOK, "BindsTo").split(),
          eigenschaft(P.EINHEIT_DOK, "BindsTo"))
    pid = int(eigenschaft(P.EINHEIT_BUS, "MainPID") or 0)
    return pid or None


def prozess(pid):
    print("Bus-Prozess: Benutzer, Fähigkeiten, Sprache")
    st = proc_status(pid)
    check("läuft als one", st.get("Uid", "").split()[:1] == [str(UID)], st.get("Uid"))
    check("ohne Fähigkeiten (CapBnd 0)", int(st.get("CapBnd", "1").strip(), 16) == 0, st.get("CapBnd"))
    check("NoNewPrivs", st.get("NoNewPrivs", "").strip() == "1", st.get("NoNewPrivs"))
    env = proc_env(pid)
    loc = P.locale_ordner(P.ORDNER)
    check("deutsch: LANG %s, LOCPATH mit der Locale" % P.LOCALE,
          env.get("LANG") == P.LOCALE and env.get("LOCPATH") == loc and os.path.isdir(os.path.join(loc, P.LOCALE)),
          {k: env.get(k) for k in ("LANG", "LOCPATH")})
    check("XDG_RUNTIME_DIR %s, Bus %s" % (LZ, P.BUS),
          env.get("XDG_RUNTIME_DIR") == LZ and env.get("DBUS_SESSION_BUS_ADDRESS") == P.BUS,
          {k: env.get(k) for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")})


def sicht(pid):
    """Was die Bus-Einheit sieht: nsenter in ihren Mount-Namespace (als root: auch 0000-Ordner sind lesbar)."""
    print("Sicht der Bus-Einheit (Mount-Namespace)")

    def ls(pfad):
        rc, out, _ = sh(["nsenter", "-t", str(pid), "-m", "--", "ls", "-A", pfad])
        return sorted(out.split()) if rc == 0 else None

    for pfad, soll in (("/var/lib/onehumanity-os", ["programme"]), ("/var/lib/onehumanity-os/programme", ["portale"]),
                       ("/home", ["one"]), ("/home/one", ["Dateien"]), ("/run/user", [str(UID)])):
        ist = ls(pfad)
        check("%s: nur %s" % (pfad, ", ".join(soll)), ist == soll, ist)
    for pfad in P.UNSICHTBAR:
        ist = ls(pfad)
        check("%s: leer" % pfad, not ist, ist)
    rc, _, _ = sh(["nsenter", "-t", str(pid), "-m", "--", "test", "-S", os.path.join(P.ORDNER, "wayland")])
    check("Wayland-Socket der Sitzung unter portale/wayland", rc == 0)
    rc, out, _ = sh(["nsenter", "-t", str(pid), "-m", "--", "env", "LC_ALL=C", "sh", "-c",
                     "touch /var/lib/onehumanity-os/x 2>&1; "
                     "touch %s/x 2>&1; true" % P.ORDNER])
    check("Zustand und Konfiguration nur lesbar", out.count("Read-only file system") == 2, out)


def proben_anlegen():
    shutil.rmtree(ORDNER, ignore_errors=True)
    os.makedirs(ORDNER)
    for name, text in INHALT.items():
        with open(os.path.join(ORDNER, name), "w") as f:
            f.write(text)
    sh(["chown", "-R", "one:one", ORDNER], check_rc=True)


def kachel_oeffnen():
    rc, t = ctl("open", TEST + "/A.html", "--output", AUSGABE)
    if not check("Web-Kachel geöffnet", rc == 0 and t and t.get("id"), t):
        return None, None
    tid = t["id"]
    w = wait_until(lambda: (lambda w: w if w and not w["scratch"] and w.get("focused") else None)(
        window_of_tile(tid)), 20)
    if not check("Kachel sichtbar und gewählt", w, window_of_tile(tid)):
        return None, None
    time.sleep(1.0)                                  # Feld steht
    return tid, window_of_tile(tid)["rect"]


def oeffnen(tid, vorher, sonden):
    print("Öffnen: Dialog im Teilbereich, Datei wählen")
    vorher_d = dialog_ids()
    s = Sonde({"methode": "OpenFile", "titel": "S3 Öffnen", "ordner": ORDNER, "warten": 90})
    sonden.append(s)
    d = dialog_da(vorher_d)
    if not check("Dialog erscheint (Fenster aus der Bus-Einheit)", d, s.zeilen[-3:]):
        return
    info("Dialog: Fenster %s, PID %s" % (d["id"], d["pid"]))
    env = proc_env(d["pid"])
    check("Dialog deutsch (LANG %s)" % P.LOCALE, env.get("LANG") == P.LOCALE, env.get("LANG"))
    x, y, w, h = im_teilbereich(d, tid, vorher)
    time.sleep(1.0)                                  # GTK zeichnet in der neuen Größe
    screenshot("programme3-oeffnen")
    klick(x + SEITENLEISTE + 100, y + ZEILE1_Y)
    screenshot("programme3-oeffnen-gewaehlt")
    klick(x + w - KNOPF_RAND, y + KNOPF_Y)
    a = s.antwort() or {}
    check("Antwort 0 mit genau einer Datei: %s" % GEWAEHLT,
          a.get("antwort") == 0 and len(a.get("uris") or []) == 1 and pfad_von(a).endswith("/" + GEWAEHLT), a)
    s.ende()
    kachel_wieder_ganz(tid, vorher)
    if a.get("antwort") != 0:
        return
    pfad = pfad_von(a)
    check("Pfad im Dokument-Portal (%s/…)" % DOK, pfad.startswith(DOK + "/"), pfad)
    rc, out, err = im_programm('cat "$1"', pfad)
    check("Sandbox liest die gewählte Datei", rc == 0 and out == INHALT[GEWAEHLT], (rc, out, err[-200:]))
    rc, out, err = im_programm('echo von-mpv >> "$1"', pfad)
    with open(os.path.join(ORDNER, GEWAEHLT)) as f:
        check("Sandbox schreibt in die gewählte Datei", rc == 0 and f.read() == INHALT[GEWAEHLT] + "von-mpv\n",
              err[-200:])
    rc, out, err = im_programm('cat "$1"', os.path.join(ORDNER, ANDERE))
    check("die andere Datei im selben Ordner sieht die Sandbox nicht", rc != 0 and INHALT[ANDERE] not in out,
          (rc, out))
    rc, out, err = im_programm('ls -A "%s"' % DOK)
    check("im Dokument-Portal der Sandbox nur dieses Dokument", out.split() == [pfad.split("/")[-2]], out)


def speichern(tid, vorher, sonden):
    print("Speichern: neue Datei in ~/Dateien")
    vorher_d = dialog_ids()
    s = Sonde({"methode": "SaveFile", "titel": "S3 Speichern", "ordner": ORDNER, "name": NEU, "warten": 90})
    sonden.append(s)
    d = dialog_da(vorher_d)
    if not check("Dialog erscheint", d, s.zeilen[-3:]):
        return
    x, y, w, h = im_teilbereich(d, tid, vorher)
    time.sleep(1.0)
    screenshot("programme3-speichern")
    klick(x + w - KNOPF_RAND, y + KNOPF_Y)
    a = s.antwort() or {}
    check("Antwort 0 mit %s" % NEU, a.get("antwort") == 0 and pfad_von(a).endswith("/" + NEU), a)
    s.ende()
    kachel_wieder_ganz(tid, vorher)
    if a.get("antwort") != 0:
        return
    rc, out, err = im_programm('echo gespeichert-von-mpv > "$1"', pfad_von(a))
    ziel = os.path.join(ORDNER, NEU)
    try:
        with open(ziel) as f:
            inhalt = f.read()
        eigner = os.stat(ziel).st_uid
    except OSError as e:
        inhalt, eigner = str(e), None
    check("neue Datei %s mit dem Inhalt aus der Sandbox, gehört one" % ziel,
          rc == 0 and inhalt == "gespeichert-von-mpv\n" and eigner == UID, (rc, inhalt, eigner, err[-200:]))


def kachel_zu(tid, sonden):
    print("Hälften: Dialog als Reiter; Kachel zu, während er offen ist")
    if not aufteilung(tid, "halves", HAELFTE):
        return
    vorher_d = dialog_ids()
    s = Sonde({"methode": "OpenFile", "titel": "S3 Kachel zu", "ordner": ORDNER, "warten": 60})
    sonden.append(s)
    d = dialog_da(vorher_d)
    if not check("Dialog erscheint", d, s.zeilen[-3:]):
        return
    im_teilbereich(d, tid, HAELFTE)
    screenshot("programme3-reiter")
    rc, r = ctl("close", tid)
    check("Kachel geschlossen", rc == 0, r)
    check("Dialog geht mit zu", wait_until(lambda: not dialoge(), 10), dialoge())
    a = s.antwort() or {}
    check("Antwort 2 (vom Compositor geschlossen)", a.get("antwort") == 2, a)
    s.ende()


def ohne_kachel(sonden):
    print("Ohne Kachel: Dialog mittig")
    for tid in list(tiles()):
        ctl("close", tid)
    if not check("keine Kachel mehr", wait_until(lambda: not tiles(), 10), list(tiles())):
        return
    if (state() or {}).get("suche_offen"):          # nach der letzten Kachel öffnet sich die Suche
        ctl("befehl", "suche.schliessen")
    check("Suche zu", wait_until(lambda: not (state() or {}).get("suche_offen"), 10))
    vorher_d = dialog_ids()
    s = Sonde({"methode": "OpenFile", "titel": "S3 ohne Kachel", "ordner": ORDNER, "warten": 60})
    sonden.append(s)
    d = dialog_da(vorher_d)
    if not check("Dialog erscheint", d, s.zeilen[-3:]):
        return
    o = ausgaben_rects()[d["output"]]
    soll = tuple(L.popup_mitte((o[0], o[1], o[2], o[3] - LEISTE_H), mindest=L.POPUP_MIN))
    ok = wait_until(lambda: (lambda dd: dd and dd["rect"] == soll and dd.get("focused"))(fenster(d["id"])), 10)
    check("mittig auf %s: %s, mit der Tastatur" % (d["output"], soll), ok, fenster(d["id"]))
    time.sleep(1.0)
    screenshot("programme3-ohne-kachel")
    x, y, w, h = soll
    klick(x + KNOPF_RAND, y + KNOPF_Y)               # „Abbrechen“ (fing früher die Ebene mit ihrem Plus)
    a = s.antwort() or {}
    check("Abbrechen: Antwort 1", a.get("antwort") == 1, a)
    s.ende()
    check("kein Dialog mehr", wait_until(lambda: not dialoge(), 10), dialoge())
    check("Abbrechen öffnete keine Kachel und keine Suche", not tiles() and not (state() or {}).get("suche_offen"),
          (list(tiles()), (state() or {}).get("suche_offen")))


def neustart():
    print("Neustart der Sitzung")
    vorher = eigenschaft(P.EINHEIT_BUS, "InvocationID")
    restart_service()
    pid = einheiten("Nach dem Neustart der Sitzung")
    check("neue Einheit (InvocationID)", pid and eigenschaft(P.EINHEIT_BUS, "InvocationID") not in ("", vorher))


def dienst(befehl, args):
    """Befehl an den Programm-Dienst als one (wie der Daemon). -> {"ergebnis": …} oder {"fehler": code}."""
    code = ("import json, sys\n"
            "sys.path.insert(0, '/usr/local/lib/onehumanity-os/aktuell')\n"
            "from onehumanity_os.core import ApiError\n"
            "from onehumanity_os.einstellungen import dienst_befehl\n"
            "try:\n"
            "    r = {'ergebnis': dienst_befehl(sys.argv[1], sys.argv[2], json.loads(sys.argv[3]), 90.0,"
            " name='Programm-Dienst')}\n"
            "except ApiError as e:\n"
            "    r = {'fehler': e.code}\n"
            "print(json.dumps(r))\n")
    rc, out, err = sh(["python3", "-c", code, SOCKET, befehl, json.dumps(args)], user="one", timeout=120)
    try:
        return json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"raw": out[-300:], "err": err[-300:]}


def befehl_portale():
    print("Befehl portale am Programm-Dienst")
    wl = os.path.basename(wayland_display())
    r = dienst("portale", {"an": False})
    check("aus: angenommen", r == {"ergebnis": {"laeuft": False}}, r)
    check("aus: beide Einheiten gestoppt, kein Mount, %s und %s weg" % (LZ, P.LAUFZEIT),
          gestoppt() and not eingehaengt() and not os.path.exists(LZ) and not os.path.exists(P.LAUFZEIT),
          (zustaende(), eingehaengt(), os.path.exists(LZ), os.path.exists(P.LAUFZEIT)))
    r = dienst("portale", {"an": True, "wayland": wl})
    check("an: gestartet", r == {"ergebnis": {"laeuft": True, "gestartet": True}}, r)
    check("an: beide laufen, eingehängt", laufen() and eingehaengt(), zustaende())
    r = dienst("portale", {"an": True, "wayland": wl})
    check("zweites an: läuft schon, nichts gestartet", r == {"ergebnis": {"laeuft": True, "gestartet": False}}, r)
    r = dienst("portale", {"an": True, "wayland": "../wayland-1"})
    check("falscher Socket-Name: bad_params", r.get("fehler") == "bad_params", r)
    r = dienst("portale", {"an": True, "wayland": "wayland-77"})
    check("fehlender Socket: not_found", r.get("fehler") == "not_found", r)
    check("danach laufen sie weiter", laufen(), zustaende())


def aufraeumen(sonden):
    for s in sonden:
        if s.p.poll() is None:
            s.p.kill()
    sh(["flatpak", "kill", K], user="one")
    for d in dialoge():
        try:
            swaymsg("[con_id=%d] kill" % d["id"])
        except RuntimeError:
            pass
    shutil.rmtree(ORDNER, ignore_errors=True)


def ablauf(sonden):
    if status().get("zustand") != "an" or K not in (status().get("liste") or []):
        return
    pid = einheiten("Start der Sitzung")
    if pid:
        prozess(pid)
        sicht(pid)
    proben_anlegen()
    tid, _feld = kachel_oeffnen()
    if tid and aufteilung(tid, "full", VOLL):
        for schritt in (oeffnen, speichern):
            try:
                schritt(tid, VOLL, sonden)
            finally:
                reste_weg(sonden)
    if tid:
        try:
            kachel_zu(tid, sonden)
        finally:
            reste_weg(sonden)
    try:
        ohne_kachel(sonden)
    finally:
        reste_weg(sonden)
    neustart()
    befehl_portale()


def main():
    print("3i S3 – Portale und Dateidialog im Teilbereich der Kachel")
    behalten = os.environ.get("KEEP") == "1"
    sonden = []
    restart_service()                                # Daemon mit dem eingespielten Stand
    start_probe_server()
    selbst_an = selbst_installiert = False
    try:
        selbst_an, selbst_installiert = voraussetzung()
        ablauf(sonden)
    finally:
        aufraeumen(sonden)
        if not behalten:
            if selbst_installiert and K in (status().get("liste") or []):
                ctl("befehl", "programm.entfernen", "kennung=" + K)
                fertig(900)
            if selbst_an:
                ctl("befehl", "programme.ausschalten", "auch_programme=ja")
                s = fertig(600) or {}
                check("Aufräumen: Option wieder aus", s.get("zustand") == "aus", s)
                check("Ausschalten stoppte die Portale", gestoppt() and not eingehaengt(), zustaende())
    finish()


if __name__ == "__main__":
    main()
