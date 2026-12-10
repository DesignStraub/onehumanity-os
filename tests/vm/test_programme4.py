#!/usr/bin/env python3
"""3i S4: Desktop-Programme als Kachel. Als root in der VM (Profil dev), Headless-Sitzung.

Braucht die Option und mpv (io.mpv.Mpv); fehlt eins, schaltet der Test es selbst ein (wie test_programme3) und räumt
es am Ende wieder ab (KEEP=1: behalten).

Geprüft:
- Öffnen wie aus dem Menü (programm.oeffnen): eine Kachel der Art programm mit dem Namen aus der Desktop-Datei. mpv
  zeigt ein Fenster (--player-operation-mode=pseudo-gui aus der Exec-Zeile), und das wird die Kachel: im ganzen Feld
  (Aufteilung „Voll“) und mit der Tastatur.
- Der Prozess des Fensters: in der cgroup der Kachel (web/tile-<id>.<n>), als one, mit NoNewPrivs, in eigener Sandbox
  (eigener Mount-Namespace), deutsch (LANG), ohne Netz-Recht nur mit lo. Seine Instanz liegt unter
  /run/user/1001/.flatpak (dort findet das Dokument-Portal sie, S3).
- Wayland (10.12., PLAN.md 3s): Das Programm sieht einen eigenen Socket, nicht den der Sitzung (flatpak legt ihn mit
  Sicherheitskontext an, wp_security_context_v1). Darüber bekommt es Fenster, aber keins der privilegierten
  Protokolle (SONDERRECHTE: Bildschirm aufnehmen, Tastatur und Maus vortäuschen, Ebenen über Leiste und Sperre,
  Zwischenablage mitlesen, fremde Fenster, Sperre, Bildschirme einstellen …). Gegenprobe: Auf dem Socket der Sitzung
  sieht die Sonde (wayland_globale.py) sie alle.
- Noch einmal öffnen: dieselbe Kachel kommt nach vorn, keine zweite.
- Solange es offen ist: programm.entfernen und programme.ausschalten 409 program_open.
- Suche (Token der Such-Seite): „mpv“ findet das Programm (programm.oeffnen) und die offene Kachel.
- Favorit: Der Stern merkt das Programm, favorit.oeffnen holt die Kachel nach vorn.
- Weiteres Fenster des Programms (eine zweite Instanz von mpv in der cgroup der Kachel, als Ersatz für ein Programm mit
  zwei Fenstern; ohne die Skripte von mpv, siehe unten): liegt im Teilbereich der Kachel (layout.popup_teilung); zu:
  Die Kachel hat wieder ihr ganzes Feld.
- Letzter Zustand: Nach einem Neustart der Sitzung ist mpv wieder in einer Kachel.
- Schließen bittet über den Compositor. mpv bleibt danach offen: Sein MPRIS-Plugin hängt am gesperrten Bus-Namen
  (PLAN 3i S4, Befund). Die Kachel bleibt also, und ein zweites Schließen gleich danach beendet es. Ohne seine Skripte
  (mpv.conf mit load-scripts=no, nur für diesen Schritt) endet mpv auf die erste Bitte. In beiden Fällen geht die
  Kachel, ihre cgroup ist weg, und keine Instanz bleibt.
- Netz erlaubt (programm.netz_erlauben): im Netz-Namespace des Systems, die cgroup unter web (dort gelten die Regeln
  der Web-Kacheln, test_e2/test_netz).
Aufräumen (immer): Programme zu, Favorit weg, Netz wieder gesperrt; Option und mpv nur, wenn der Test sie eingeschaltet
bzw. installiert hat. Screenshots: artifacts/programme4-*.png.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lib import (TEST, check, ctl, finish, http, info, restart_service, screenshot, sh, start_probe_server,  # noqa: E402
                 state, suche_token, swaymsg, tiles, wait_until, wayland_display, windows)
import test_programme3 as P3  # noqa: E402
import wayland_globale as WG  # noqa: E402

sys.path.insert(0, "/usr/local/lib/onehumanity-os/aktuell")
from onehumanity_os import layout as L  # noqa: E402
from onehumanity_os import programmkachel as PK  # noqa: E402
from onehumanity_os.core import PROGRAMM_SCHLIESSEN_S as PK_SCHLIESSEN_S  # noqa: E402

K = P3.K
LZ = P3.LZ
AUSGABE = P3.AUSGABE
GAP = P3.GAP
VOLL = P3.VOLL
SERVICE = "onehumanity-os-headless.service"
# Einstellungen von mpv in seinem Ordner (~/.var/app); der Test legt die Datei nur für einen Schritt an
MPV_CONF = os.path.join(P3.ONE.pw_dir, ".var/app", K, "config/mpv/mpv.conf")
# Wayland-Protokolle, die ein Programm nie bekommen soll (Sway 1.10.1 verbirgt sie vor Clients mit Sicherheitskontext;
# dazu noch zxdg_output_manager_v1, harmlos und hier nicht geprüft)
SONDERRECHTE = {
    "zwlr_screencopy_manager_v1": "Bildschirm aufnehmen",
    "zwlr_export_dmabuf_manager_v1": "Bildschirm aufnehmen (dmabuf)",
    "zwp_virtual_keyboard_manager_v1": "Tastatur vortäuschen",
    "zwlr_virtual_pointer_manager_v1": "Maus vortäuschen",
    "zwp_input_method_manager_v2": "Eingabemethode (liest Tasten mit)",
    "zwp_keyboard_shortcuts_inhibit_manager_v1": "Tastenkürzel abfangen",
    "zwlr_layer_shell_v1": "Ebenen über Leiste und Sperre",
    "zwlr_data_control_manager_v1": "Zwischenablage mitlesen",
    "zwlr_foreign_toplevel_manager_v1": "fremde Fenster sehen und steuern",
    "ext_foreign_toplevel_list_v1": "fremde Fenster sehen",
    "ext_session_lock_manager_v1": "Bildschirm sperren",
    "zwlr_gamma_control_manager_v1": "Farben des Bildschirms",
    "zwlr_output_manager_v1": "Bildschirme einstellen",
    "zwlr_output_power_manager_v1": "Bildschirm abschalten",
    "ext_transient_seat_manager_v1": "eigene Eingabegeräte",
    "wp_security_context_manager_v1": "eigene Sicherheitskontexte",
}


# --- Hilfen ------------------------------------------------------------------------------------------------
def code(r):
    return ((r or {}).get("error") or {}).get("code")


def programm_kacheln():
    return [t for t in tiles().values() if t.get("art") == "programm"]


def cgroup(pid):
    return PK.cgroup_von(pid) or ""


def in_kachel(pid, tid):
    return re.search(r"/web/tile-%s\.[0-9]+$" % re.escape(tid), cgroup(pid)) is not None


def fenster_der_kachel(tid):
    return [w for w in windows() if in_kachel(w["pid"], tid)]


def hauptfenster(tid, rect=None, timeout=40):
    """Das Fenster der Kachel, sobald es im Feld liegt (rect) bzw. zu sehen ist."""
    def f():
        fs = [w for w in fenster_der_kachel(tid) if not w["scratch"]]
        if rect is not None:
            fs = [w for w in fs if w["rect"] == tuple(rect)]
        return fs[0] if fs else None
    return wait_until(f, timeout)


def ns(pid, art):
    try:
        return os.readlink("/proc/%d/ns/%s" % (pid, art))
    except OSError:
        return None


def netz_geraete(pid):
    try:
        with open("/proc/%d/net/dev" % pid) as f:
            return sorted(z.split(":", 1)[0].strip() for z in f.read().splitlines()[2:] if ":" in z)
    except OSError:
        return None


def daemon_pid():
    return int(sh(["systemctl", "show", "-p", "MainPID", "--value", SERVICE])[1].strip() or 0)


def im_dienst(cmd):
    """Befehl als one im Mount-Namespace des Daemons (wie test_e2)."""
    return sh(["nsenter", "-t", str(daemon_pid()), "-m", "-S", str(P3.UID), "-G", str(P3.ONE.pw_gid), "--",
               "sh", "-c", cmd])


def instanzen():
    """Laufende Instanzen von flatpak (als one, mit dem Laufzeit-Ordner der Programme)."""
    rc, out, _ = sh(["flatpak", "ps", "--columns=application"], user="one", env={"XDG_RUNTIME_DIR": LZ})
    return [z.strip() for z in out.splitlines() if z.strip()] if rc == 0 else None


def oeffnen():
    rc, r = ctl("befehl", "programm.oeffnen", "kennung=" + K)
    return rc, (r or {}).get("ergebnis") or {}, r


def schliessen(tid):
    return ctl("close", tid)


def zu_und_weg(tid, wie, zweimal=False):
    """Schließt die Kachel: eine Bitte über den Compositor, mit zweimal gleich danach ein zweites Schließen (das beendet
    das Programm). Danach: Kachel und cgroup weg, keine Instanz."""
    vorher = [cgroup(w["pid"]) for w in fenster_der_kachel(tid)]
    rc, r = schliessen(tid)
    if zweimal and not wait_until(lambda: tid not in tiles(), 1):
        rc, r = schliessen(tid)
    ok = wait_until(lambda: tid not in tiles(), 15)
    check("%s: Kachel geht (%s)" % (wie, "zweites Schließen beendet mpv" if zweimal else "mpv endet auf die Bitte"),
          rc == 0 and ok, (r, tiles().get(tid)))
    weg = wait_until(lambda: not any(os.path.exists(c) for c in vorher), 10)
    check("%s: cgroup der Kachel weg" % wie, weg, vorher)
    check("%s: keine Instanz mehr" % wie, wait_until(lambda: instanzen() == [], 10), instanzen())


def aufteilung_voll():
    rc, r = ctl("layout", "full", "--output", AUSGABE)
    check("Aufteilung „Voll“", rc == 0, r)


# --- Schritte ----------------------------------------------------------------------------------------------
def kachel():
    print("Öffnen wie aus dem Menü")
    aufteilung_voll()
    rc, e, r = oeffnen()
    tid = e.get("id")
    check("programm.oeffnen gibt eine Kachel", rc == 0 and tid, r)
    if not tid:
        return None
    t = tiles().get(tid) or {}
    check("Art programm, Kennung %s" % K, t.get("art") == "programm" and t.get("programm") == K, t)
    info("Name aus der Desktop-Datei: %r" % t.get("titel"))
    check("Name aus der Desktop-Datei (nicht die Kennung)", t.get("titel") and t.get("titel") != K, t.get("titel"))
    w = hauptfenster(tid, VOLL)
    check("mpv zeigt ein Fenster, und das ist die Kachel: im ganzen Feld %s" % (VOLL,), w,
          [(x["rect"], cgroup(x["pid"])) for x in windows()])
    if not w:
        sh(["journalctl", "-t", "onehumanity-os", "-n", "30", "--no-pager"])
        return tid
    check("das Fenster hat die Tastatur", wait_until(lambda: (hauptfenster(tid, VOLL, 1) or {}).get("focused"), 5), w)
    check("Kachel bereit (ready)", wait_until(lambda: (tiles().get(tid) or {}).get("ready"), 5), tiles().get(tid))
    time.sleep(1.0)
    screenshot("programme4-kachel")
    prozess(w["pid"], tid)
    return tid


def prozess(pid, tid):
    print("Prozess des Fensters")
    check("in der cgroup der Kachel (web/tile-%s.<n>)" % tid, in_kachel(pid, tid), cgroup(pid))
    st = P3.proc_status(pid)
    check("läuft als one", st.get("Uid", "").split()[:1] == [str(P3.UID)], st.get("Uid"))
    check("NoNewPrivs", st.get("NoNewPrivs", "").strip() == "1", st.get("NoNewPrivs"))
    d = daemon_pid()
    check("eigene Sandbox (anderer Mount-Namespace als der Daemon)", ns(pid, "mnt") not in (None, ns(d, "mnt")),
          (ns(pid, "mnt"), ns(d, "mnt")))
    check("ohne Netz-Recht nur lo", netz_geraete(pid) == ["lo"] and ns(pid, "net") != ns(1, "net"),
          (netz_geraete(pid), ns(pid, "net")))
    env = P3.proc_env(pid)
    check("deutsch (LANG de_DE.UTF-8)", env.get("LANG") == "de_DE.UTF-8", env.get("LANG"))
    check("Instanz unter %s/.flatpak" % LZ, instanzen() == [K], instanzen())
    wayland(pid, env)


def wayland(pid, env):
    """Was das Programm über Wayland bekommt (10.12., PLAN.md 3s). Die Sonde verbindet sich als root über
    /proc/<pid>/root mit dem Socket, den das Programm in seiner Sandbox sieht: Sway sieht dann denselben Socket und
    damit denselben Sicherheitskontext wie bei mpv selbst."""
    d = env.get("WAYLAND_DISPLAY") or "wayland-0"
    innen = "/proc/%d/root%s" % (pid, d if d.startswith("/") else os.path.join(env.get("XDG_RUNTIME_DIR") or "/", d))
    sitzung = wayland_display()

    def stat(p):
        try:
            s = os.stat(p)
            return (s.st_dev, s.st_ino)
        except OSError as e:
            return str(e)

    def frage(p):
        try:
            return WG.globale(p)
        except OSError as e:
            info("Wayland-Sonde %s: %s" % (p, e))
            return {}

    si, ss = stat(innen), stat(sitzung)
    check("Wayland: eigener Socket in der Sandbox, nicht der der Sitzung", isinstance(si, tuple) and si != ss,
          (innen, si, ss))
    g, s = frage(innen), frage(sitzung)
    check("… darüber Fenster (wl_compositor, xdg_wm_base, wl_seat)",
          {"wl_compositor", "xdg_wm_base", "wl_seat"} <= set(g), sorted(g))
    zu_viel = sorted(set(g) & set(SONDERRECHTE))
    check("… aber keine Sonderrechte (%d Protokolle: Bildschirm aufnehmen, Tastatur und Maus vortäuschen, Ebenen über "
          "der Leiste, Zwischenablage mitlesen …)" % len(SONDERRECHTE), g and not zu_viel,
          ["%s (%s)" % (n, SONDERRECHTE[n]) for n in zu_viel] or sorted(g))
    check("Gegenprobe: Auf dem Socket der Sitzung sieht die Sonde sie alle", set(SONDERRECHTE) <= set(s),
          sorted(set(SONDERRECHTE) - set(s)))


def sitzung():
    """Was flatpak run in der Sitzung braucht (3i S4): /run/user/<uid> und /tmp beschreibbar, nicht ausführbar."""
    print("Sitzung")
    for d in (LZ, "/tmp"):
        rc, _, err = im_dienst("touch %s/p4-probe && rm %s/p4-probe" % (d, d))
        check("Sitzung darf in %s schreiben" % d, rc == 0, err)
        rc, out, err = im_dienst("printf '#!/bin/sh\\necho LAEUFT\\n' > %s/p4.sh && chmod +x %s/p4.sh && %s/p4.sh; "
                                 "r=$?; rm -f %s/p4.sh; exit $r" % (d, d, d, d))
        check("… aber dort nichts ausführen", rc != 0 and "LAEUFT" not in out, (rc, out, err))
    for d in ("/run/user", "/home/one", "/var/tmp"):
        rc, _, err = im_dienst("touch %s/p4-probe" % d)
        check("Sitzung darf nicht schreiben: %s" % d, rc != 0 and not os.path.exists(d + "/p4-probe"), err)
    rc, out, _ = sh(["nsenter", "-t", str(daemon_pid()), "-m", "--", "findmnt", "-n", "-o", "OPTIONS", "--mountpoint",
                     LZ + "/doc"])
    info("Dokument-Portal im Namespace der Sitzung: %s" % (out.strip() or "nicht eingehängt"))


def nochmal(tid):
    print("Noch einmal öffnen")
    rc, r = ctl("befehl", "kachel.oeffnen", "url=" + TEST + "/A.html")
    a = ((r or {}).get("ergebnis") or {}).get("id")
    check("Web-Kachel daneben hat den Fokus", rc == 0 and wait_until(lambda: state().get("focused_tile") == a, 10), r)
    rc, e, r = oeffnen()
    check("dieselbe Kachel kommt nach vorn (schon_offen), keine zweite",
          rc == 0 and e.get("id") == tid and e.get("schon_offen") and len(programm_kacheln()) == 1, r)
    check("sie hat den Fokus", wait_until(lambda: state().get("focused_tile") == tid, 5), state().get("focused_tile"))
    schliessen(a)
    wait_until(lambda: a not in tiles(), 10)
    aufteilung_voll()


def offen_gesperrt():
    print("Entfernen und Ausschalten, solange es offen ist")
    rc, r = ctl("befehl", "programm.entfernen", "kennung=" + K)
    check("programm.entfernen: 409 program_open", rc != 0 and code(r) == "program_open", r)
    rc, r = ctl("befehl", "programme.ausschalten", "auch_programme=nein")
    check("programme.ausschalten: 409 program_open", rc != 0 and code(r) == "program_open", r)
    check("Option bleibt an, mpv installiert", P3.status().get("zustand") == "an" and K in (P3.status().get("liste") or []),
          P3.status())


def suche(tid):
    print("Suche")
    ctl("befehl", "suche.oeffnen")
    tok = wait_until(suche_token, 15)
    if not check("Token der Such-Seite", tok):
        return
    st, _h, body = http("GET", "/api/suche?q=mpv", headers={"X-OneHumanity-Token": tok})
    v = json.loads(body).get("vorschlaege", []) if st == 200 else []
    check("„mpv“ findet das Programm (programm.oeffnen)",
          any(x.get("art") == "programm" and x.get("befehl") == "programm.oeffnen" and x.get("args") == {"kennung": K}
              for x in v), v[:5])
    check("… und die offene Kachel (kachel.zeigen)",
          any(x.get("art") == "kachel" and x.get("args") == {"id": tid} for x in v), v[:5])
    ctl("befehl", "suche.schliessen")


def favorit(tid):
    print("Favorit")
    rc, r = ctl("befehl", "favorit.umschalten")
    f = ((r or {}).get("ergebnis") or {}).get("favorit") or {}
    check("Stern merkt das Programm", rc == 0 and f.get("typ") == "programm" and f.get("kennung") == K, r)
    nr = ((r or {}).get("ergebnis") or {}).get("nummer")
    rc, r = ctl("befehl", "kachel.oeffnen", "url=" + TEST + "/A.html")
    a = ((r or {}).get("ergebnis") or {}).get("id")
    wait_until(lambda: state().get("focused_tile") == a, 10)
    rc, r = ctl("befehl", "favorit.oeffnen", "nummer=%s" % nr)
    check("favorit.oeffnen holt die Kachel nach vorn",
          rc == 0 and wait_until(lambda: state().get("focused_tile") == tid, 5) and len(programm_kacheln()) == 1, r)
    if nr:
        ctl("befehl", "favorit.entfernen", "nummer=%s" % nr)
    schliessen(a)
    wait_until(lambda: a not in tiles(), 10)
    aufteilung_voll()


def zweites_fenster(tid):
    """Eine zweite Instanz von mpv in der cgroup der Kachel: für den Kern ein weiteres Fenster des Programms."""
    print("Weiteres Fenster des Programms")
    haupt = hauptfenster(tid, VOLL, 10)
    if not check("Kachel im ganzen Feld", haupt):
        return
    cg = cgroup(haupt["pid"])
    env = PK.umgebung(P3.UID, P3.ONE.pw_dir, wayland_display())
    skript = 'echo $$ > "$1/cgroup.procs" && shift && exec "$@"'
    # setpriv statt runuser: ohne PAM (pam_systemd verschöbe den Prozess in eine eigene cgroup)
    cmd = (["sh", "-c", skript, "sh", cg, "setpriv", "--reuid=%d" % P3.UID, "--regid=%d" % P3.ONE.pw_gid,
            "--init-groups", "env", "-i"]
           + ["%s=%s" % kv for kv in sorted(env.items())]
           + PK.befehl({"kennung": K, "kommando": "mpv",
                        "args": ["--player-operation-mode=pseudo-gui", "--load-scripts=no", "--"]}))
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        zweit = wait_until(lambda: [w for w in fenster_der_kachel(tid) if w["id"] != haupt["id"] and not w["scratch"]],
                           40)
        inhalt, popup = L.popup_teilung(VOLL, GAP)
        ok = zweit and wait_until(lambda: (lambda z, h: z and h and z["rect"] == tuple(popup)
                                           and h["rect"] == tuple(inhalt))(
            next((w for w in windows() if w["id"] == zweit[0]["id"]), None),
            next((w for w in windows() if w["id"] == haupt["id"]), None)), 10)
        check("liegt im Teilbereich der Kachel: Kachel %s, Fenster %s" % (tuple(inhalt), tuple(popup)), ok,
              [(w["id"], w["rect"]) for w in fenster_der_kachel(tid)])
        if zweit:
            screenshot("programme4-zweites-fenster")
            swaymsg("[con_id=%d] kill" % zweit[0]["id"])
            check("zu: Kachel wieder im ganzen Feld", hauptfenster(tid, VOLL, 10), fenster_der_kachel(tid))
            check("die Kachel bleibt (ihr Prozess läuft)", tid in tiles(), tiles())
    finally:
        try:
            p.wait(15)
        except subprocess.TimeoutExpired:
            p.kill()


def letzter_zustand():
    print("Letzter Zustand")
    restart_service(keep_state=True)
    t = wait_until(programm_kacheln, 30)
    tid = t[0]["id"] if t else None
    check("nach dem Neustart der Sitzung wieder eine Kachel mit mpv", tid and t[0].get("programm") == K, t)
    if tid:
        check("mit seinem Fenster", hauptfenster(tid, timeout=60), fenster_der_kachel(tid))
    return tid


def bleibt_offen(tid):
    """mpv mit seinen Skripten: Es bekommt die Bitte, beendet sich aber nicht (Befund 3i S4). Der Kern lässt die
    Kachel offen (es könnte nachfragen); ein zweites Schließen gleich danach beendet es."""
    print("Schließen: mpv bleibt offen")
    seit = time.time() - 1
    rc, r = schliessen(tid)
    check("Schließen bittet (Kachel bleibt zunächst)", rc == 0 and tid in tiles(), r)
    time.sleep(PK_SCHLIESSEN_S + 3)
    check("nach %.0f s: Kachel und Fenster noch da (mpv beendet sich nicht)" % (PK_SCHLIESSEN_S + 3),
          tid in tiles() and fenster_der_kachel(tid), (tiles().get(tid), fenster_der_kachel(tid)))
    _, log_, _ = sh(["journalctl", "-t", "onehumanity-os", "--since", "@%d" % int(seit), "--no-pager", "-o", "cat"])
    check("Protokoll: bleibt offen", "Programm-Kachel %s (%s) bleibt offen" % (tid, K) in log_, log_[-600:])
    zu_und_weg(tid, "zweimal Schließen", zweimal=True)


def schliesst_auf_bitte():
    """mpv ohne seine Skripte endet auf die erste Bitte: Die Kachel geht ohne zweites Schließen."""
    print("Schließen: mpv ohne Skripte endet auf die Bitte")
    if os.path.exists(MPV_CONF):
        info("%s gibt es schon: Schritt übersprungen" % MPV_CONF)
        return
    rc, _, err = sh(["sh", "-c", 'mkdir -p "${1%/*}" && printf "load-scripts=no\\n" > "$1"', "sh", MPV_CONF],
                    user="one")
    if not check("mpv.conf mit load-scripts=no", rc == 0, err):
        return
    try:
        rc, e, r = oeffnen()
        tid = e.get("id")
        if check("mpv ohne Skripte: Fenster da", tid and hauptfenster(tid, timeout=40), r):
            zu_und_weg(tid, "Schließen")
    finally:
        os.remove(MPV_CONF)


def netz():
    print("Netz erlaubt")
    rc, r = ctl("befehl", "programm.netz_erlauben", "kennung=" + K, "an=an")
    check("programm.netz_erlauben an", rc == 0, r)
    rc, e, r = oeffnen()
    tid = e.get("id")
    w = hauptfenster(tid, timeout=40) if tid else None
    if check("mpv mit Netz: Fenster da", w, r):
        check("im Netz-Namespace des Systems", ns(w["pid"], "net") == ns(1, "net"), (ns(w["pid"], "net"), ns(1, "net")))
        check("cgroup unter web (Regeln der Web-Kacheln)", in_kachel(w["pid"], tid), cgroup(w["pid"]))
    if tid:
        zu_und_weg(tid, "mit Netz", zweimal=True)
    rc, r = ctl("befehl", "programm.netz_erlauben", "kennung=" + K, "an=aus")
    check("Netz wieder gesperrt", rc == 0, r)


def ablauf():
    if P3.status().get("zustand") != "an" or K not in (P3.status().get("liste") or []):
        return
    tid = kachel()
    sitzung()
    if tid and tid in tiles():
        nochmal(tid)
        offen_gesperrt()
        suche(tid)
        favorit(tid)
        zweites_fenster(tid)
    tid = letzter_zustand()
    if tid:
        bleibt_offen(tid)
    schliesst_auf_bitte()
    netz()


def aufraeumen():
    for t in programm_kacheln():
        schliessen(t["id"])
    wait_until(lambda: not programm_kacheln(), 15)
    sh(["flatpak", "kill", K], user="one", env={"XDG_RUNTIME_DIR": LZ})
    for i, f in reversed(list(enumerate(((state() or {}).get("favoriten") or {}).get("liste") or [], 1))):
        if f.get("typ") == "programm":
            ctl("befehl", "favorit.entfernen", "nummer=%d" % i)
    if K in (P3.status().get("liste") or []):
        ctl("befehl", "programm.netz_erlauben", "kennung=" + K, "an=aus")


def main():
    print("3i S4 – Desktop-Programme als Kachel")
    behalten = os.environ.get("KEEP") == "1"
    restart_service()
    start_probe_server()
    selbst_an = selbst_installiert = False
    try:
        selbst_an, selbst_installiert = P3.voraussetzung()
        ablauf()
    finally:
        aufraeumen()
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
