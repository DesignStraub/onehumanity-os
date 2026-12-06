#!/usr/bin/env python3
"""Updater U4 (PLAN.md 3g): OS-Pakete mit Signatur. Als root in der VM (Profil dev).

Wegwerf-Schlüssel nur für diesen Test (minisign -G -W). Sein öffentlicher Teil liegt als schluessel/test.pub; dem
vertraut der Einstellungs-Dienst nur im Profil dev. Die Pakete baut ospaket.bauen (wie make release) aus einer Kopie
der aktiven Version, signiert wird mit minisign -S -t "version=… kanal=…". Den Befehl update.installieren schickt der
Test als Benutzer one an den Socket des Dienstes, wie es der Daemon in U5 tun wird.

Geprüft:
- Abgelehnt, nichts entpackt (kein neuer Versionsordner, keine Marke wartend): ohne Signatur, Signatur eines anderen
  Schlüssels, nach dem Signieren verändert, ältere Version, falscher Kanal (vorschau signiert, stabil eingestellt),
  Verweis statt Datei im Download-Ordner, Profil user (dort zählt test.pub nicht).
- Gültig: geprüft und entpackt nach eingang/<T> (root, 0755/0644), Marke wartend; versionen/ bleibt unverändert. Der
  nächste Gerätestart holt T nach versionen/ und macht T aktiv; Sitzung und Einstellungs-Dienst laufen danach aus T.
- Sandbox des Dienstes (Mounts in seinem Namensraum): eingang/ schreibbar; versionen/, aktuell, Starter und
  Schlüssel nur lesbar.
Aufräumen (immer): Testversion, Schlüssel und Downloads weg, 'aktuell' auf V, Dateien des Starters wie vorher,
Drop-in weg, Dienste neu.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True     # ospaket wird aus dem Versionsordner geladen: dort entsteht kein __pycache__
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import SERVICE, check, finish, info, restart_service, sh, shell_windows, wait_until  # noqa: E402
from test_u3 import (DATEIEN, EINST, LIB, SESSION, ZUSTAND, aktuell, cwd, geraetestart, lies, schreibe,  # noqa: E402
                     setze_aktuell)

DOWNLOAD = "/var/lib/onehumanity-os/download"
SCHLUESSEL = os.path.join(LIB, "schluessel")
TEST_PUB = os.path.join(SCHLUESSEL, "test.pub")
SOCKET = "/run/onehumanity-os-einstellungen/dienst.sock"
DROPIN_DIR = "/run/systemd/system/%s.d" % EINST
DROPIN = os.path.join(DROPIN_DIR, "u4-profil.conf")
PROFIL_USER = "/run/onehumanity-os-test/u4-profil"
PAKET, SIGNATUR = "onehumanity-os.zip", "onehumanity-os.zip.minisig"

# Antwort des Dienstes als Benutzer one (nur dessen UID darf an den Socket), wie Einstellungen.dienst im Daemon
CLIENT = r"""
import json, socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(120)
s.connect(sys.argv[1])
s.sendall(sys.argv[2].encode() + b"\n")
buf = b""
while not buf.endswith(b"\n"):
    t = s.recv(65536)
    if not t:
        break
    buf += t
sys.stdout.write(buf.decode())
"""


def dienst(befehl, args=None):
    rc, out, err = sh(["/usr/bin/python3", "-I", "-c", CLIENT, SOCKET, json.dumps({"befehl": befehl, "args": args or {}})],
                      user="one", timeout=150)
    try:
        return json.loads(out)
    except ValueError:
        return {"ok": False, "code": "kein_json", "meldung": (out + err)[-300:]}


def installieren(kanal="stabil"):
    return dienst("update.installieren", {"kanal": kanal})


def minisign(*args):
    p = subprocess.run(["minisign"] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=60)
    return p.returncode, p.stdout.decode("utf-8", "replace")


class Werkstatt:
    """Schlüssel und Pakete in einem Ordner nur für root."""

    def __init__(self, v):
        self.dir = tempfile.mkdtemp(prefix="u4-")
        os.chmod(self.dir, 0o700)
        self.v = v
        sys.path.insert(0, os.path.join(LIB, "versionen", v))
        from onehumanity_os import ospaket
        self.ospaket = ospaket
        self.schluessel = {}
        for name in ("test", "fremd"):
            pub, key = (os.path.join(self.dir, name + e) for e in (".pub", ".key"))
            rc, out = minisign("-G", "-W", "-p", pub, "-s", key)
            if rc != 0:
                raise RuntimeError("minisign -G: " + out)
            self.schluessel[name] = (pub, key)

    def paket(self, version, name):
        """Paket aus einer Kopie der aktiven Version, mit eigener VERSION und eigenem Changelog. name: eigener
        Ordner je Paket (die Signatur liegt daneben)."""
        quelle = os.path.join(self.dir, "quelle-" + name)
        shutil.rmtree(quelle, ignore_errors=True)
        os.makedirs(quelle)
        for teil in ("onehumanity_os", "shell"):
            shutil.copytree(os.path.join(LIB, "versionen", self.v, teil), os.path.join(quelle, teil),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        with open(os.path.join(quelle, "VERSION"), "w") as f:
            f.write(version + "\n")
        with open(os.path.join(quelle, "CHANGELOG.json"), "w") as f:
            json.dump({"version": version, "punkte": ["Test U4: signiertes Paket %s" % version]}, f)
        pfad, _ = self.ospaket.bauen(quelle, os.path.join(self.dir, "aus-" + name))
        return pfad

    def signieren(self, pfad, version, kanal="stabil", schluessel="test"):
        rc, out = minisign("-S", "-s", self.schluessel[schluessel][1], "-m", pfad, "-x", pfad + ".minisig",
                           "-t", "version=%s kanal=%s" % (version, kanal))
        if rc != 0:
            raise RuntimeError("minisign -S: " + out)
        return pfad + ".minisig"

    def test_pub_ablegen(self):
        os.makedirs(SCHLUESSEL, mode=0o755, exist_ok=True)
        shutil.copyfile(self.schluessel["test"][0], TEST_PUB)
        os.chown(TEST_PUB, 0, 0)
        os.chmod(TEST_PUB, 0o644)


def ablegen(paket=None, signatur=None, verweis=False):
    """Legt Paket und Signatur in den Download-Ordner, wie der Daemon (Besitzer one)."""
    aufraeumen_download()
    st = os.stat(DOWNLOAD)
    for quelle, name in ((paket, PAKET), (signatur, SIGNATUR)):
        if not quelle:
            continue
        ziel = os.path.join(DOWNLOAD, name)
        if verweis and name == PAKET:
            os.symlink(quelle, ziel)
            continue
        shutil.copyfile(quelle, ziel)
        os.chown(ziel, st.st_uid, st.st_gid)
        os.chmod(ziel, 0o644)


def aufraeumen_download():
    for name in (PAKET, SIGNATUR):
        pfad = os.path.join(DOWNLOAD, name)
        if os.path.lexists(pfad):
            os.unlink(pfad)


def versionen():
    return sorted(os.listdir(os.path.join(LIB, "versionen")))


def eingang():
    try:
        return sorted(os.listdir(os.path.join(LIB, "eingang")))
    except FileNotFoundError:
        return None


def einst_neu():
    """Einstellungs-Dienst neu starten. reset-failed zuerst: In der ganzen Testreihe startet er oft kurz
    hintereinander, und systemd sperrte ihn sonst (StartLimitBurst; so geschehen im vollen vm-test am 6.12.)."""
    sh(["systemctl", "daemon-reload"], check_rc=True)
    sh(["systemctl", "reset-failed", EINST])
    sh(["systemctl", "restart", EINST], check_rc=True)
    wait_until(lambda: os.path.exists(SOCKET), 10)


def mount_optionen(pid, pfad):
    """(Mount-Stelle, Optionen), unter der pfad im Namensraum von pid liegt: die längste passende, bei gleicher
    die letzte (sie liegt obenauf)."""
    best = ("", [])
    with open("/proc/%d/mountinfo" % pid) as f:
        for z in f:
            teile = z.split()
            punkt = teile[4]
            if (pfad == punkt or pfad.startswith(punkt.rstrip("/") + "/")) and len(punkt) >= len(best[0]):
                best = (punkt, teile[5].split(","))
    return best


def sandbox(v):
    pid = int(sh(["systemctl", "show", "-p", "MainPID", "--value", EINST])[1].strip() or 0)
    pfade = {"eingang/": os.path.join(LIB, "eingang"), "versionen/": os.path.join(LIB, "versionen"),
             "versionen/" + v: os.path.join(LIB, "versionen", v), "aktuell": os.path.join(LIB, "aktuell"),
             "starter.py": os.path.join(LIB, "starter.py"), "schluessel/": SCHLUESSEL}
    rw = {name: "rw" in mount_optionen(pid, p)[1] for name, p in pfade.items()} if pid else {}
    check("Einstellungs-Dienst: nur eingang/ schreibbar; versionen/, aktuell, Starter und Schlüssel nur lesbar",
          rw == {name: name == "eingang/" for name in pfade}, rw)


def abgelehnt(name, antwort, code, teil, vorher):
    check("%s: abgelehnt (%s), nichts entpackt" % (name, code),
          antwort.get("ok") is False and antwort.get("code") == code and teil in antwort.get("meldung", "")
          and versionen() == vorher and eingang() == [] and lies("wartend") is None
          and not os.path.exists(os.path.join(ZUSTAND, "pruefung")),
          (antwort, versionen(), eingang(), lies("wartend")))


def naechste(v, ospaket):
    """Testversionen um die aktive herum: neuer (Patch + 1) und älter."""
    kern = [int(x) for x in v.split("-")[0].split(".")]
    neu = "%d.%d.%d-u4" % (kern[0], kern[1], kern[2] + 1)
    alt = "%d.%d.%d-u4alt" % tuple(kern) if "-" not in v else "0.0.0-u4alt"
    assert ospaket.ordnung(alt) < ospaket.ordnung(v) < ospaket.ordnung(neu), (alt, v, neu)
    return neu, alt


def ablehnungen(w, t, alt, vorher):
    gut = w.paket(t, "gut")
    gut_sig = w.signieren(gut, t)

    ablegen(gut)
    abgelehnt("ohne Signatur", installieren(), "not_possible", "minisig fehlt", vorher)

    fremd = w.signieren(w.paket(t, "fremd"), t, schluessel="fremd")
    ablegen(gut, fremd)
    abgelehnt("Signatur eines anderen Schlüssels", installieren(), "bad_package", "keinem vertrauten Schlüssel", vorher)

    veraendert = os.path.join(w.dir, "veraendert.zip")
    shutil.copyfile(gut, veraendert)
    with open(veraendert, "r+b") as f:                 # ein Byte mitten im Paket: Signatur passt nicht mehr
        f.seek(os.path.getsize(veraendert) // 2)
        b = f.read(1)
        f.seek(-1, 1)
        f.write(bytes([b[0] ^ 0xFF]))
    ablegen(veraendert, gut_sig)
    abgelehnt("nach dem Signieren verändert", installieren(), "bad_package", "Signatur fehlt, ist ungültig", vorher)

    alt_paket = w.paket(alt, "alt")
    ablegen(alt_paket, w.signieren(alt_paket, alt))
    abgelehnt("ältere Version %s" % alt, installieren(), "not_possible", "nicht neuer als die aktive", vorher)

    vorschau = w.paket(t, "vorschau")
    ablegen(vorschau, w.signieren(vorschau, t, kanal="vorschau"))
    abgelehnt("Kanal vorschau signiert, stabil eingestellt", installieren("stabil"), "not_possible",
              "für den Kanal vorschau signiert", vorher)

    ablegen(gut, gut_sig, verweis=True)
    abgelehnt("Verweis statt Datei im Download-Ordner", installieren(), "bad_package", "Verweis", vorher)

    # Profil user: nur der eingebaute Schlüssel zählt, test.pub nicht
    os.makedirs(os.path.dirname(PROFIL_USER), exist_ok=True)
    with open(PROFIL_USER, "w") as f:
        f.write("ONEHUMANITY_PROFIL=user\n")
    os.makedirs(DROPIN_DIR, exist_ok=True)
    with open(DROPIN, "w") as f:
        f.write("[Service]\nEnvironmentFile=%s\n" % PROFIL_USER)     # später gelesen: gewinnt gegen das echte Profil
    einst_neu()
    ablegen(gut, gut_sig)
    if os.path.exists(os.path.join(SCHLUESSEL, "onehumanity-os.pub")):     # sobald der echte Schlüssel eingebaut ist
        code, teil = "bad_package", "von keinem vertrauten Schlüssel"
    else:
        code, teil = "not_available", "kein öffentlicher Schlüssel"
    abgelehnt("Profil user: Wegwerf-Schlüssel zählt nicht", installieren(), code, teil, vorher)
    os.unlink(DROPIN)
    einst_neu()
    return gut, gut_sig


def gueltig(w, t, v, gut, gut_sig, vorher):
    ablegen(gut, gut_sig)
    t0 = time.monotonic()
    antwort = installieren()
    dauer = time.monotonic() - t0
    erg = antwort.get("ergebnis") or {}
    ziel = os.path.join(LIB, "eingang", t)
    check("gültiges Paket: geprüft und entpackt nach eingang/%s in %.1f s, versionen/ unverändert" % (t, dauer),
          antwort.get("ok") is True and erg.get("version") == t and erg.get("kanal") == "stabil"
          and eingang() == [t] and versionen() == vorher, (antwort, eingang(), versionen()))
    check("Changelog aus dem Paket", (erg.get("changelog") or {}).get("punkte") == ["Test U4: signiertes Paket %s" % t],
          erg.get("changelog"))
    rechte = set()
    besitzer = set()
    for wurzel, ordner, dateien in os.walk(ziel):
        for n in [wurzel] + [os.path.join(wurzel, d) for d in dateien]:
            st = os.lstat(n)
            rechte.add((stat.S_IFMT(st.st_mode), stat.S_IMODE(st.st_mode)))
            besitzer.add((st.st_uid, st.st_gid))
    check("Eingang: root, Ordner 0755, Dateien 0644, keine Links",
          besitzer == {(0, 0)} and rechte == {(stat.S_IFDIR, 0o755), (stat.S_IFREG, 0o644)}, (besitzer, rechte))
    check("Marke wartend = %s, update.stand zeigt sie" % t,
          lies("wartend") == t + "\n" and (dienst("update.stand").get("ergebnis") or {}).get("wartend") == t,
          lies("wartend"))
    check("Prüfordner weg, Kopie nur dort (Download-Ordner unverändert)",
          not os.path.exists(os.path.join(ZUSTAND, "pruefung"))
          and sorted(os.listdir(DOWNLOAD)) == [PAKET, SIGNATUR], os.listdir(DOWNLOAD))
    nochmal = installieren()
    check("dasselbe Paket noch einmal: wartet schon", nochmal.get("code") == "not_possible"
          and "wartet schon auf den Neustart" in nochmal.get("meldung", ""), nochmal)

    rc, log = geraetestart()
    z = json.loads(lies("zustand.json") or "{}")
    check("nächster Gerätestart: %s aus eingang/ nach versionen/ geholt und aktiv (Probe), %s die vorherige" % (t, v),
          rc == 0 and aktuell() == "versionen/" + t and lies("wartend") is None and eingang() == []
          and versionen() == sorted(vorher + [t])
          and z.get("probe") == {"version": t, "starts": 0} and z.get("vorherige") == v,
          (aktuell(), eingang(), z, log[-300:]))
    restart_service()
    ziel = os.path.join(LIB, "versionen", t)
    check("Sitzung und Einstellungs-Dienst laufen aus %s" % t,
          cwd(SERVICE) == ziel and cwd(EINST) == ziel and shell_windows(), (cwd(SERVICE), cwd(EINST)))
    st = dienst("update.stand").get("ergebnis") or {}
    check("update.stand: aktiv %s, vorherige %s" % (t, v), st.get("aktiv") == t and st.get("vorherige") == v, st)


def main():
    print("U4 – Updater: OS-Pakete mit Signatur")
    v = (aktuell() or "/").split("/")[-1]
    vorher = versionen()
    sicherung = {n: lies(n) for n in DATEIEN}
    check("minisign installiert, Download-Ordner gehört one (0755)",
          shutil.which("minisign") is not None and os.path.isdir(DOWNLOAD)
          and stat.S_IMODE(os.stat(DOWNLOAD).st_mode) == 0o755
          and os.stat(DOWNLOAD).st_uid == int(sh(["id", "-u", "one"])[1].strip()), DOWNLOAD)
    w = Werkstatt(v)
    t, alt = naechste(v, w.ospaket)
    info("aktive Version %s, Testversionen %s (neu) und %s (alt)" % (v, t, alt))
    try:
        restart_service()
        einst_neu()
        sandbox(v)
        w.test_pub_ablegen()
        gut, gut_sig = ablehnungen(w, t, alt, vorher)
        gueltig(w, t, v, gut, gut_sig, vorher)
    finally:
        aufraeumen_download()
        for name in (t, alt):
            shutil.rmtree(os.path.join(LIB, "versionen", name), ignore_errors=True)
        for name in eingang() or []:
            shutil.rmtree(os.path.join(LIB, "eingang", name), ignore_errors=True)
        if v and aktuell() != "versionen/" + v:
            setze_aktuell(v)
        for n, inhalt in sicherung.items():
            pfad = os.path.join(ZUSTAND, n)
            if inhalt is None:
                if os.path.lexists(pfad):
                    os.unlink(pfad)
            else:
                schreibe(n, inhalt)
        shutil.rmtree(os.path.join(ZUSTAND, "pruefung"), ignore_errors=True)
        for pfad in (TEST_PUB, DROPIN, PROFIL_USER):
            if os.path.lexists(pfad):
                os.unlink(pfad)
        shutil.rmtree(w.dir, ignore_errors=True)
        sh(["systemctl", "daemon-reload"])
        sh(["systemctl", "stop", SESSION])
        sh(["systemctl", "reset-failed", EINST])
        sh(["systemctl", "restart", EINST])
        restart_service()
    check("aufgeräumt: nur noch %s, kein Testschlüssel, Eingang und Download-Ordner leer, Dateien des Starters wie "
          "vorher" % v,
          versionen() == vorher and eingang() == [] and aktuell() == "versionen/" + v and not os.path.exists(TEST_PUB)
          and os.listdir(DOWNLOAD) == []
          and all(lies(n) == sicherung[n] for n in DATEIEN if n != "stabil"), (versionen(), os.listdir(DOWNLOAD)))
    finish()


if __name__ == "__main__":
    main()
