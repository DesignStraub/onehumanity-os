#!/usr/bin/env python3
"""3i S2: ein echtes Programm von Flathub installieren und seine Sandbox prüfen. Als root in der VM (Profil dev),
Headless-Sitzung. Braucht Netz zu deb.debian.org (Einschalten, gut 90 Pakete) und dl.flathub.org (Programm samt
Laufzeit, mehrere 100 MB).

Prüfling ist mpv (io.mpv.Mpv): Es fordert fast alles an, was das System sperrt – das ganze Dateisystem lesend, /tmp,
Bilder und Videos, Netz, X11, Ton, alle Geräte, Namen auf dem Session-Bus. Es läuft hier nie als Programm, nur seine
Sandbox mit einer Shell darin (flatpak run --command=sh, als one wie später der Daemon, mit der Umgebung der Sitzung).

Geprüft:
- Installieren über onectl: Vorgang, Schritt und Programm in programme.status; danach installiert, jeder angeforderte
  Name auf dem Session-Bus im Override des Programms auf none; programm.rechte wie erwartet.
- Netz des Programm-Diensts: dl.flathub.org in den Sets, die Regeln nur in seiner Kette; die Sperre wies beim Laden
  nichts ab (Zähler).
- /.flatpak-info des laufenden Programms: wirksame Rechte genau wie programm.rechte (zusammenfuehren rechnet wie flatpak).
- Dateien: Proben in ~/Dateien, im Home und in /tmp (mpv fordert /tmp an) sind in der Sandbox nirgends zu finden.
  Gegenprobe mit --filesystem=home bzw. /tmp auf der Befehlszeile: dann sind sie da.
- Netz: nur lo, eine Verbindung nach außen scheitert. programm.netz_erlauben an: die Karte der VM ist da; aus: wieder
  nur lo.
- X11: Mit DISPLAY=:99 und einem Socket /tmp/.X11-unix/X99 ist in der Sandbox weder Socket noch DISPLAY.
  Gegenprobe --socket=x11: beides da.
- Geräte: kein vda, kvm, input, snd; Gegenprobe --device=all: vda da.
- one selbst (ohne Daemon und Dienst) kann systemweit nichts installieren, entfernen oder ändern (flatpak --system;
  polkit, PLAN 3i Befund 4).
- Entfernen: Programm, Laufzeiten, Override und ~/.var/app/io.mpv.Mpv weg.
Aufräumen (immer): Proben weg; Programm und Option nur, wenn sie der Test angelegt hat (KEEP=1: alles bleiben lassen).
"""
import glob
import json
import os
import pwd
import re
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_h3 as H  # noqa: E402
from lib import check, ctl, finish, info, restart_service, sh, wait_until, wayland_display  # noqa: E402

K = "io.mpv.Mpv"
HOME = "/home/one"
DATEN = HOME + "/.var/app/" + K
OVERRIDE = "/var/lib/flatpak/overrides/" + K
PROBE = "onehumanity-probe-s2"
PROBEN = {"Dateien": HOME + "/Dateien/" + PROBE + "-dateien.txt", "Home": HOME + "/" + PROBE + "-home.txt",
          "tmp": "/tmp/" + PROBE + "-tmp.txt"}
X11_ORDNER = "/tmp/.X11-unix"
X11 = X11_ORDNER + "/X99"
TABELLE = "onehumanity_os_dienst"
ZEIT_INSTALL = 1800
SUCHE = "find / \\( -path /proc -o -path /sys -o -path /dev \\) -prune -o -name '%s*' -print 2>/dev/null; true" % PROBE


# --- Hilfen ------------------------------------------------------------------------------------------------
def status():
    rc, r = ctl("befehl", "programme.status")
    return (r or {}).get("ergebnis") or {}


def fertig(timeout=600):
    return wait_until(lambda: (lambda s: s if s and s.get("vorgang") is None else None)(status()), timeout, step=2.0)


def code(r):
    return ((r or {}).get("error") or {}).get("code")


def ergebnis(r):
    return (r or {}).get("ergebnis")


def im_programm(skript, *optionen, timeout=180):
    """sh -c skript in der Sandbox von mpv, als one, mit XDG_RUNTIME_DIR und WAYLAND_DISPLAY der Sitzung."""
    env = {"HOME": HOME, "WAYLAND_DISPLAY": os.path.basename(wayland_display()), "DISPLAY": ":99"}
    return sh(["flatpak", "run", "--command=sh"] + list(optionen) + [K, "-c", skript], user="one", env=env,
              timeout=timeout)


def schnittstellen(text):
    """/proc/net/dev -> Namen der Schnittstellen."""
    return sorted(z.split(":")[0].strip() for z in text.splitlines()[2:] if ":" in z)


def keyfile(text):
    gruppen, g = {}, None
    for z in text.splitlines():
        z = z.strip()
        if z.startswith("[") and z.endswith("]"):
            g = gruppen.setdefault(z[1:-1], {})
        elif g is not None and "=" in z and not z.startswith("#"):
            k, _, v = z.partition("=")
            g[k.strip()] = v.strip()
    return gruppen


def positiv(wert):
    return sorted(t for t in (wert or "").split(";") if t and not t.startswith("!"))


def programme_im_system():
    rc, out, _ = sh(["flatpak", "list", "--system", "--columns=ref"])
    return [z.strip() for z in out.splitlines() if z.strip()]


def zaehler_apt():
    """Zähler der Abweisungen in der gemeinsamen Kette apt (Programm-Dienst und apt-daily*)."""
    rc, out, _ = sh(["nft", "list", "chain", "inet", TABELLE, "apt"])
    m = re.search(r"counter packets (\d+)", out)
    return int(m.group(1)) if m else None


def x11_probe_anlegen():
    os.makedirs(X11_ORDNER, exist_ok=True)
    os.chmod(X11_ORDNER, 0o1777)
    if os.path.lexists(X11):
        os.unlink(X11)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(X11)
    s.close()
    os.chmod(X11, 0o777)


def proben_anlegen():
    pw = pwd.getpwnam("one")
    for pfad in PROBEN.values():
        with open(pfad, "w") as f:
            f.write("Probe 3i S2\n")
        os.chown(pfad, pw.pw_uid, pw.pw_gid)
    x11_probe_anlegen()


def proben_weg():
    for pfad in list(PROBEN.values()) + [X11]:
        if os.path.lexists(pfad):
            os.unlink(pfad)


# --- Schritte ----------------------------------------------------------------------------------------------
def einschalten():
    s = status()
    if s.get("zustand") == "an":
        info("Desktop-Programme waren schon an")
        return False
    rc, r = ctl("befehl", "programme.einschalten")
    check("Option einschalten (CLI) angenommen", rc == 0, r)
    s = fertig(600)
    check("Option an", s and s.get("zustand") == "an" and s.get("fehler") is None, s)
    return True


def installieren():
    if K in (status().get("liste") or []):
        info("%s war schon installiert (KEEP=1 beim letzten Lauf?)" % K)
        return False
    vorher = zaehler_apt()
    t0 = time.time()
    rc, r = ctl("befehl", "programm.installieren", "kennung=" + K)
    check("programm.installieren angenommen", rc == 0 and ergebnis(r) == {"gestartet": "installieren"}, r)
    s = status()
    check("Stand währenddessen: Vorgang installieren, Programm %s, Schritt als festes Wort" % K,
          s.get("vorgang") == "installieren" and s.get("kennung") == K and s.get("schritt") in (
              "pruefen", "laden", "rechte_programm"), s)
    rc, r = ctl("befehl", "programm.installieren", "kennung=org.gnome.Calculator")
    check("zweiter Vorgang währenddessen: 409 busy", rc != 0 and code(r) == "busy", r)
    s = fertig(ZEIT_INSTALL)
    info("Installieren dauerte %.0f s" % (time.time() - t0))
    check("danach installiert, ohne Fehler", s and s.get("fehler") is None and K in (s.get("liste") or []), s)
    nachher = zaehler_apt()
    check("Netzsperre wies beim Laden nichts ab (Zähler %s -> %s)" % (vorher, nachher),
          vorher is not None and vorher == nachher)
    rc, out, _ = sh(["flatpak", "config", "--system", "--get", "languages"])
    check("Übersetzungen nur deutsch und englisch (flatpak config)", out.strip() == "de;en", out)
    rc, out, _ = sh(["du", "-sm", "/var/lib/flatpak/runtime/org.freedesktop.Platform.Locale"])
    mb = int(out.split()[0]) if out.split() and out.split()[0].isdigit() else None
    check("Übersetzungen der Laufzeit klein (%s MB; mit allen Sprachen 819 MB)" % mb, mb is not None and mb < 100)
    rc, out, _ = sh(["du", "-sm", "/var/lib/flatpak"])
    info("/var/lib/flatpak: %s MB" % out.split()[0] if out.split() else "?")
    return True


def dienst_netz():
    rc, out, _ = sh(["nft", "list", "set", "inet", TABELLE, "flathub4"])
    check("Set flathub4: Adressen von dl.flathub.org eingetragen", re.search(r"elements = \{", out), out[-300:])
    rc, out, _ = sh(["nft", "list", "table", "inet", TABELLE])
    kette = out.split("chain programme {")[-1].split("}")[0]
    check("Flathub nur in der Kette des Programm-Diensts",
          "@flathub4" in kette and out.count("@flathub4") == 1 and out.count("@flathub6") == 1, kette)
    j = H.journal()
    check("Journal: Netzsperre mit dl.flathub.org",
          "Netzsperre für system.slice/onehumanity-os-programme.service: nur DNS, deb.debian.org und "
          "dl.flathub.org (Port 443)" in j)


def override():
    try:
        with open(OVERRIDE) as f:
            text = f.read()
    except OSError as e:
        text = ""
        info("kein Override: %s" % e)
    info("Override von %s: %s" % (K, text.replace("\n", " | ")))
    return keyfile(text)


def rechte():
    rc, r = ctl("befehl", "programm.rechte", "kennung=" + K)
    r = ergebnis(r) or {}
    a, w = r.get("angefordert") or {}, r.get("wirksam") or {}
    info("angefordert: %s" % json.dumps(a, ensure_ascii=False))
    info("wirksam: %s" % json.dumps(w, ensure_ascii=False))
    check("mpv fordert an: Netz, X11, Ton, alle Geräte, Dateisystem",
          a.get("netz") is True and {"x11", "wayland", "pulseaudio"} <= set(a.get("sockets") or [])
          and "all" in (a.get("geraete") or []) and any(d.startswith("host") for d in a.get("dateien") or []), a)
    check("wirksam: kein Netz, nur Wayland, nur dri, keine Dateien, kein Name auf den Bussen außer Portalen",
          w.get("netz") is False and w.get("sockets") == ["wayland"] and w.get("geraete") == ["dri"]
          and w.get("dateien") == [] and w.get("geteilt") == []
          and all(n.startswith("org.freedesktop.portal.") for n in w.get("session_bus") or [])
          and w.get("system_bus") == [], w)
    o = override()
    namen = [n for n in a.get("session_bus") or [] if not n.startswith("org.freedesktop.portal.")]
    check("Override: jeder angeforderte Name auf dem Session-Bus auf none (%d)" % len(namen),
          namen and all((o.get("Session Bus Policy") or {}).get(n) == "none" for n in namen), o)
    return w


def flatpak_info(wirksam):
    rc, out, err = im_programm("cat /.flatpak-info")
    check("flatpak run als one: Sandbox startet", rc == 0 and "[Application]" in out, (rc, err[-500:]))
    g = keyfile(out)
    c = g.get("Context") or {}
    info("/.flatpak-info [Context]: %s" % c)
    vergleich = {"geteilt": positiv(c.get("shared")), "sockets": positiv(c.get("sockets")),
                 "geraete": positiv(c.get("devices")), "dateien": positiv(c.get("filesystems"))}
    erwartet = {k: wirksam.get(k) for k in vergleich}
    check("/.flatpak-info: wirksame Rechte wie programm.rechte (geteilt, sockets, geraete, dateien)",
          vergleich == erwartet, (vergleich, erwartet))
    bus = sorted(n for n, v in (g.get("Session Bus Policy") or {}).items() if v != "none")
    check("/.flatpak-info: Session-Bus wie programm.rechte", bus == wirksam.get("session_bus"),
          (bus, wirksam.get("session_bus"), g.get("Session Bus Policy")))


def dateien():
    rc, out, err = im_programm(SUCHE)
    gefunden = sorted(z for z in out.splitlines() if PROBE in z)
    check("Dateien: keine der Proben (~/Dateien, Home, /tmp) in der Sandbox zu finden", rc == 0 and not gefunden,
          (rc, gefunden, err[-300:]))
    rc, out, _ = im_programm(SUCHE, "--filesystem=home")
    gefunden = [z for z in out.splitlines() if PROBE in z]
    check("Gegenprobe --filesystem=home: Proben aus ~/Dateien und Home zu sehen",
          any(z.endswith(PROBE + "-dateien.txt") for z in gefunden)
          and any(z.endswith(PROBE + "-home.txt") for z in gefunden), gefunden)
    rc, out, _ = im_programm(SUCHE, "--filesystem=/tmp")
    check("Gegenprobe --filesystem=/tmp: Probe aus /tmp zu sehen",
          any(z.endswith(PROBE + "-tmp.txt") for z in out.splitlines()), out[-300:])


VERBINDEN = ("cat /proc/net/dev; (exec 3<>/dev/tcp/9.9.9.9/443) 2>/dev/null && echo VERBUNDEN || echo KEINE_VERBINDUNG; "
             "readlink /bin/sh")


def netz(karte):
    skript = VERBINDEN
    rc, out, err = im_programm(skript)
    info("Netz in der Sandbox: %s" % out.replace("\n", " | ")[-400:])
    check("Netz: in der Sandbox nur lo", schnittstellen(out) == ["lo"], schnittstellen(out))
    check("Netz: Verbindung nach außen scheitert", "KEINE_VERBINDUNG" in out and "VERBUNDEN\n" not in out,
          out[-300:])
    rc, r = ctl("befehl", "programm.netz_erlauben", "kennung=" + K, "an=an")
    check("programm.netz_erlauben an", rc == 0 and ergebnis(r) == {"kennung": K, "netz": True}, r)
    rc, out, _ = im_programm(VERBINDEN)
    check("mit Erlaubnis: Karte der VM (%s) in der Sandbox" % karte, karte in schnittstellen(out),
          schnittstellen(out))
    check("mit Erlaubnis: Verbindung nach außen klappt (Gegenprobe für die Methode)", "VERBUNDEN\n" in out, out[-300:])
    rc, r = ctl("befehl", "programm.rechte", "kennung=" + K)
    check("programm.rechte: wirksam Netz an", ((ergebnis(r) or {}).get("wirksam") or {}).get("netz") is True, r)
    rc, r = ctl("befehl", "programm.netz_erlauben", "kennung=" + K, "an=aus")
    check("programm.netz_erlauben aus", rc == 0 and ergebnis(r) == {"kennung": K, "netz": False}, r)
    rc, out, _ = im_programm("cat /proc/net/dev")
    check("wieder ohne Netz: nur lo", schnittstellen(out) == ["lo"], schnittstellen(out))


def x11():
    skript = "echo DISPLAY=$DISPLAY; ls -a /tmp/.X11-unix 2>&1; true"
    rc, out, err = im_programm(skript)
    check("X11: kein DISPLAY und kein Socket in der Sandbox (DISPLAY=:99 und /tmp/.X11-unix/X99 beim Start)",
          "DISPLAY=\n" in out and "X99" not in out, out)
    rc, out, err = im_programm(skript, "--socket=x11")
    check("Gegenprobe --socket=x11: DISPLAY und Socket da", "DISPLAY=:" in out and "X99" in out, (out, err[-300:]))


def geraete():
    rc, out, _ = im_programm("ls /dev; ls /dev/dri 2>&1; true")
    namen = set(out.split())
    info("/dev in der Sandbox: %s" % " ".join(sorted(namen)))
    check("Geräte: kein vda, kvm, input, snd, mem", not ({"vda", "kvm", "input", "snd", "mem"} & namen), namen)
    rc, out, _ = im_programm("ls /dev", "--device=all")
    check("Gegenprobe --device=all: vda da", "vda" in out.split(), out[:300])


def one_allein():
    """polkit (PLAN 3i Befund 4): one darf flatpak systemweit nichts ändern; nur der Dienst (root) kann das.
    Danach weg, was flatpak dabei liegen ließ: Es lädt als one vor der Frage an polkit in ein eigenes Repo unter
    /var/tmp (flatpak-cache-*, beim Appstream bis 100 MB) und räumt es nach der Absage nicht weg. Nach 20 Läufen seit
    9.12. war die Platte der Test-VM so voll, dass flatpak schon vor polkit abbrach (min-free-space-size, 21.12.)."""
    reste = set(glob.glob("/var/tmp/flatpak-cache-*"))
    try:
        _one_allein()
    finally:
        neu = sorted(set(glob.glob("/var/tmp/flatpak-cache-*")) - reste)
        for pfad in neu:
            shutil.rmtree(pfad, ignore_errors=True)
        info("Reste von flatpak in /var/tmp weggeräumt: %d" % len(neu))


def _one_allein():
    vorher = programme_im_system()
    info("installiert: %s" % vorher)
    # installieren ohne Laufzeit (--no-deps): Lädt flatpak vor der Frage an polkit, dann nur das kleine Programm
    # Grund je Versuch: polkit lehnt den Systemhelfer ab („not allowed for user“), Overrides schreibt nur root
    for name, grund, args in (
            ("installieren", "not allowed for user", ["install", "--system", "--noninteractive", "-y", "--no-deps",
                                                      "--no-related", "flathub", "org.gnome.Calculator"]),
            ("entfernen", "not allowed for user", ["uninstall", "--system", "--noninteractive", "-y", K]),
            ("Rechte ändern", "Permission denied", ["override", "--system", "--filesystem=home", K]),
            # Adresse eines Repos, keine .flatpakrepo-Datei: flatpak lädt dafür nichts, die Frage geht an polkit
            ("Quelle hinzufügen", "not allowed for user", ["remote-add", "--system", "--no-gpg-verify", "fremd",
                                                           "https://example.invalid/repo/"])):
        try:
            rc, out, err = sh(["flatpak"] + args, user="one", env={"HOME": HOME}, timeout=300)
        except subprocess.TimeoutExpired:
            rc, out, err = None, "", "Zeitlimit"
        info("one: flatpak %s -> %s: %s" % (args[0], rc, (err or out).strip().splitlines()[-1:]))
        check("one allein: flatpak --system %s scheitert (%s)" % (name, grund), rc != 0 and grund in err + out,
              (rc, err[-300:]))
    check("danach: nichts dazu, nichts weg", vorher and programme_im_system() == vorher, programme_im_system())
    o = override()
    check("Override unverändert (kein home)", "home" not in json.dumps(o), o)
    rc, out, _ = sh(["flatpak", "remotes", "--system", "--columns=name"])
    check("keine fremde Quelle", out.split() == ["flathub"], out)
    try:
        rc, out, err = sh(["flatpak", "update", "--system", "--appstream"], user="one", env={"HOME": HOME}, timeout=300)
        info("one: flatpak update --system --appstream -> %d: %s" % (rc, (err or out).strip().splitlines()[-1:]))
        # flatpak meldet hier 0, auch wenn polkit ablehnt (9.12. gesehen): geprüft wird der Grund
        check("one allein: Appstream systemweit aktualisieren abgelehnt (not allowed for user)",
              "not allowed for user" in err + out, (rc, err[-300:]))
    except subprocess.TimeoutExpired:
        info("one: flatpak update --system --appstream: Zeitlimit")


def entfernen():
    rc, r = ctl("befehl", "programm.entfernen", "kennung=" + K)
    check("programm.entfernen angenommen", rc == 0 and ergebnis(r) == {"gestartet": "entfernen"}, r)
    check("Daten in ~/.var/app weg (der Daemon löscht sie)", not os.path.exists(DATEN))
    s = fertig(900)
    check("danach nicht mehr installiert, ohne Fehler", s and s.get("fehler") is None and s.get("liste") == [], s)
    check("auch keine Laufzeit mehr", programme_im_system() == [], programme_im_system())
    check("Override des Programms weg", not os.path.exists(OVERRIDE))
    check("globale Sperren bleiben", os.path.exists("/var/lib/flatpak/overrides/global"))
    rc, r = ctl("befehl", "programm.rechte", "kennung=" + K)
    check("programm.rechte danach: 404 not_found", rc != 0 and code(r) == "not_found", r)


def karte_der_vm():
    with open("/proc/net/dev") as f:
        namen = schnittstellen(f.read())
    return next((n for n in namen if n != "lo"), "?")


def main():
    print("3i S2 – ein Programm von Flathub, globale Sperren in der echten Sandbox (mpv)")
    behalten = os.environ.get("KEEP") == "1"
    selbst_an = selbst_installiert = False
    sh(["systemctl", "stop", "onehumanity-os-programme.service"])     # frisch: Netzsperre steht dann im Journal
    restart_service()                                                 # Daemon mit dem eingespielten Stand
    try:
        selbst_an = einschalten()
        if status().get("zustand") != "an":
            return
        selbst_installiert = installieren()
        if K not in (status().get("liste") or []):
            return
        dienst_netz()
        wirksam = rechte()
        proben_anlegen()
        flatpak_info(wirksam)
        check("Daten von mpv entstehen erst beim ersten Start, bei one", os.path.isdir(DATEN))
        dateien()
        netz(karte_der_vm())
        x11()
        geraete()
        one_allein()
        if not behalten:
            entfernen()
    finally:
        proben_weg()
        if not behalten:
            if K in (status().get("liste") or []) and selbst_installiert:
                ctl("befehl", "programm.entfernen", "kennung=" + K)
                fertig(900)
            if selbst_an:
                ctl("befehl", "programme.ausschalten", "auch_programme=ja")
                s = fertig(600)
                check("Aufräumen: Option wieder aus", s and s.get("zustand") == "aus", s)
    finish()


if __name__ == "__main__":
    main()
