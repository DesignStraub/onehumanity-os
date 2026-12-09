"""Selbsttest beim Start (als root, Ausgabe auf die Konsole).

Im Profil user gibt es weder SSH noch Konsolen-Login. Damit der Zustand trotzdem
von außen prüfbar ist, schreibt dieser Dienst einmal nach dem Start je Prüfung
eine Zeile auf die Konsole (in der VM: serielle Konsole -> build/vm-user/serial.log):

  ONEHUMANITY-SELBSTTEST OK|FEHLT <name> (<detail>)
  ONEHUMANITY-SELBSTTEST ENDE profil=<p> ok=<n> fehlt=<m>

Er liest nur, ändert nichts und nimmt keine Eingaben entgegen.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time

TAG = "ONEHUMANITY-SELBSTTEST"
HOME = "/home/one"
LIB = "/usr/local/lib/onehumanity-os"
SPEICHER = "/var/lib/onehumanity-os/speicher"       # verschlüsselter Speicher für Anmeldungen (H3)
WRITABLE = (HOME + "/Dateien", HOME + "/.local/state/onehumanity-os", HOME + "/.cache", SPEICHER)
# Daten der Desktop-Programme (3i S2): kommt mit install.sh; fehlt er, kann auch flatpak ihn nicht anlegen (Home: root)
WRITABLE_WENN_DA = (HOME + "/.var",)
TERMINALS = ("x-terminal-emulator", "foot", "xterm", "alacritty", "kitty", "gnome-terminal", "konsole",
             "lxterminal", "urxvt", "rxvt", "st", "terminator", "sakura", "wezterm", "xfce4-terminal", "uxterm")


def mount_options(mountinfo_text):
    """Mountpunkt -> Menge der Optionen (pro Mount und Superblock). Reine Funktion."""
    out = {}
    for line in mountinfo_text.splitlines():
        parts = line.split()
        if " - " not in line or len(parts) < 6:
            continue
        left, right = line.split(" - ", 1)
        lp, rp = left.split(), right.split()
        opts = set(lp[5].split(","))
        if len(rp) >= 3:
            opts |= set(rp[2].split(","))
        out[lp[4].replace("\\040", " ")] = opts  # spätere Mounts überdecken frühere
    return out


RUN_ANTEIL = 0.4       # /run mindestens so viel vom RAM (install.sh setzt 50 %; Debians initramfs nur 10 %)


def mem_total(meminfo_text):
    """MemTotal aus /proc/meminfo in Bytes, sonst 0. Reine Funktion."""
    for line in meminfo_text.splitlines():
        f = line.split()
        if len(f) >= 3 and f[0] == "MemTotal:" and f[1].isdigit() and f[2] == "kB":
            return int(f[1]) * 1024
    return 0


def run_gross_genug(run_bytes, ram_bytes):
    """Ist /run groß genug für die Bildpuffer von cog (sie liegen im Profil der Kachel unter /run)? Reine Funktion."""
    return ram_bytes > 0 and run_bytes >= RUN_ANTEIL * ram_bytes


def swaps(proc_swaps_text):
    """Aktive Auslagerungen aus /proc/swaps: [(Gerät oder Datei, Größe in KiB)]. Reine Funktion."""
    out = []
    for line in proc_swaps_text.splitlines()[1:]:
        f = line.split()
        if len(f) >= 3 and f[2].isdigit():
            out.append((f[0], int(f[2])))
    return out


def listening_ports(proc_net_text):
    """Ports im Zustand LISTEN aus /proc/net/tcp bzw. tcp6. Reine Funktion."""
    ports = set()
    for line in proc_net_text.splitlines()[1:]:
        f = line.split()
        if len(f) > 3 and f[3] == "0A":
            ports.add(int(f[1].rsplit(":", 1)[1], 16))
    return ports


def cog_stufe(version):
    """Stufe unseres cog-Pakets aus seiner Version ("0.18.5-1+onehumanity4" -> 4); 0 für jedes andere cog.
    Reine Funktion."""
    m = re.search(r"\+onehumanity([0-9]{1,4})\Z", version or "")
    return int(m.group(1)) if m else 0


def apt_policy(text):
    """(installiert, Kandidat) aus der Ausgabe von "apt-cache policy <paket>" (LC_ALL=C); fehlt etwas: "".
    Reine Funktion."""
    werte = {}
    for line in text.splitlines()[1:4]:
        teil = line.strip().split(": ", 1)
        if len(teil) == 2 and teil[0] in ("Installed", "Candidate"):
            werte[teil[0]] = teil[1].strip()
    return werte.get("Installed", ""), werte.get("Candidate", "")


def run(args, env=None):
    p = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=30, env=env)
    return p.returncode, p.stdout.decode(errors="replace").strip()


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def fs_merkmale(tune2fs_text):
    """Merkmale des Dateisystems aus "tune2fs -l" (LC_ALL=C). Reine Funktion."""
    for line in tune2fs_text.splitlines():
        if line.startswith("Filesystem features:"):
            return set(line.split(":", 1)[1].split())
    return set()


def profil():
    for line in read("/etc/onehumanity-os/profil").splitlines():
        if line.startswith("ONEHUMANITY_PROFIL="):
            return line.split("=", 1)[1].strip()
    return "?"


def checks(p):
    res = []

    def check(name, ok, detail=""):
        res.append((name, bool(ok), str(detail)))

    active = lambda u: run(["systemctl", "is-active", u])[1] == "active"  # noqa: E731
    ports = listening_ports(read("/proc/net/tcp")) | listening_ports(read("/proc/net/tcp6"))
    if p == "user":
        check("kein SSH-Dienst aktiv", not active("ssh.service") and not active("ssh.socket"))
        check("kein Port 22 offen", 22 not in ports, sorted(ports))
        rc, out = run(["systemctl", "list-units", "--no-legend", "--plain", "--state=active",
                       "getty@*", "autovt@*", "serial-getty@*"])
        check("keine Konsolen-Anmeldung (getty)", out == "", out)
    else:
        check("Profil dev: SSH aktiv", active("ssh.service") or active("ssh.socket"))

    check("Sitzung aktiv", active("onehumanity-os-session.service"))
    # Updater U3: Code liegt in versionen/<version>, alle Units starten über den Verweis aktuell; der Starter lief.
    try:
        ziel = os.readlink(LIB + "/aktuell")
    except OSError:
        ziel = ""
    check("OS-Version über den Verweis aktuell", ziel.startswith("versionen/") and os.path.isdir(LIB + "/" + ziel)
          and os.path.realpath(os.getcwd()) == os.path.realpath(LIB + "/aktuell")
          and run(["systemctl", "show", "-p", "Result", "--value", "onehumanity-os-starter.service"])[1] == "success",
          ziel)
    check("seatd aktiv", active("seatd.service"))
    check("Netzsperre geladen", run(["nft", "list", "table", "inet", "onehumanity_os"])[0] == 0)
    check("Netz des Daemons: nur Loopback und GitHub",
          run(["nft", "list", "chain", "inet", "onehumanity_os_dienst", "dienst"])[0] == 0)
    check("DNS für die GitHub-Hosts aktiv", active("onehumanity-os-dns-github.service"))
    n = sum(1 for l in read("/var/lib/onehumanity-os-werbeblocker/sperrliste.conf").splitlines()
            if l.startswith("server=/"))
    check("Werbeblocker aktiv (DNS)", active("onehumanity-os-dns.service") and n > 0, "%d Domains" % n)
    cmd = read("/proc/cmdline").split()
    thema = [l for l in read("/etc/plymouth/plymouthd.conf").splitlines() if l.startswith("Theme=")]
    aktiv = "splash" in cmd and "quiet" in cmd
    # Erster Start: install.sh schreibt die GRUB-Zeile erst während dieses Starts – sie wirkt ab dem nächsten.
    vorbereitet = "quiet splash" in read("/etc/default/grub.d/90-onehumanity-os.cfg")
    check("Startbild statt Kernel-Meldungen", (aktiv or vorbereitet) and thema == ["Theme=onehumanity"],
          ("aktiv" if aktiv else "eingerichtet, wirkt ab dem nächsten Start" if vorbereitet else "fehlt")
          + " " + ",".join(thema))
    end = time.monotonic() + 120
    ok = False
    while time.monotonic() < end and not ok:
        rc, out = run(["journalctl", "-b", "-t", "onehumanity-os", "-o", "cat", "--no-pager"])
        ok = "Erste Shell-Anfrage an die API" in out
        if not ok:
            time.sleep(2)
    check("Shell erreicht den Daemon", ok)

    # Webview: unser cog (PLAN.md 3k, K5), und apt behält es (Pin aus install.sh): Debians cog hat weder die
    # Dateiauswahl noch die anderen Patches.
    version = run(["dpkg-query", "-W", "-f", "${Version}", "cog"])[1]
    installiert, kandidat = apt_policy(run(["apt-cache", "policy", "cog"], env=dict(os.environ, LC_ALL="C"))[1])
    check("Webview: unser cog, apt behält es", cog_stufe(version) > 0 and installiert == kandidat == version,
          "%s, Kandidat %s" % (version or "-", kandidat or "-"))

    # Account-Manager H3: fscrypt eingerichtet (Paket, Merkmal encrypt auf /, /etc/fscrypt.conf, Metadaten in /.fscrypt)
    wurzel = run(["findmnt", "-n", "-o", "SOURCE", "/"])[1]
    merkmale = fs_merkmale(run(["tune2fs", "-l", wurzel], env=dict(os.environ, LC_ALL="C"))[1]) if wurzel else set()
    rc, fscrypt = run(["dpkg-query", "-W", "-f", "${Version}", "fscrypt"])
    fscrypt = fscrypt if rc == 0 else ""          # sonst steht dort die Meldung von dpkg-query
    eingerichtet = os.path.isfile("/etc/fscrypt.conf") and os.path.isdir("/.fscrypt/protectors")
    check("Verschlüsselung für Anmeldungen eingerichtet (fscrypt)",
          fscrypt and "encrypt" in merkmale and eingerichtet,
          "fscrypt %s, encrypt auf %s: %s, Metadaten: %s" % (fscrypt or "-", wurzel or "/",
                                                             "ja" if "encrypt" in merkmale else "nein",
                                                             "ja" if eingerichtet else "nein"))
    mi = mount_options(read("/proc/self/mountinfo"))
    for m in WRITABLE + tuple(m for m in WRITABLE_WENN_DA if os.path.lexists(m)):
        o = mi.get(m, set())
        check("%s noexec,nosuid,nodev" % m, {"noexec", "nosuid", "nodev"} <= o, ",".join(sorted(o)))
    sv, ram = os.statvfs("/run"), mem_total(read("/proc/meminfo"))
    groesse = sv.f_blocks * sv.f_frsize
    check("/run mindestens 40 % des RAM (Bildpuffer von cog)", run_gross_genug(groesse, ram),
          "%d MiB von %d MiB" % (groesse >> 20, ram >> 20))
    # PLAN.md 3o: Auslagerung nur in komprimierten Arbeitsspeicher (zram, install.sh); ohne sie beendete der Kernel bei
    # vollem Speicher Seitenprozesse. Auf die Platte nie: Dort lägen Seiten der Kacheln unverschlüsselt.
    sw = swaps(read("/proc/swaps"))
    zram = sum(k for n, k in sw if n.startswith("/dev/zram"))
    check("Auslagerung in komprimierten RAM aktiv (zram)", zram > 0, "%d MiB" % (zram >> 10))
    platte = [n for n, _k in sw if not n.startswith("/dev/zram")]
    check("keine Auslagerung auf die Platte", not platte, platte)
    # Desktop-Programme (3i): Der Programm-Dienst ist root; nur der Daemon (one) erreicht seinen Socket.
    try:
        so = os.stat("/run/onehumanity-os-programme/dienst.sock")
        rechte = "%d:%s %o" % (so.st_uid, so.st_gid, so.st_mode & 0o777)
        so_ok = so.st_uid == 0 and so.st_mode & 0o777 == 0o660
    except OSError:
        rechte, so_ok = "fehlt", False
    check("Programm-Dienst: Socket aktiv, nur für one", active("onehumanity-os-programme.socket") and so_ok, rechte)
    st = os.stat(HOME)
    check("Home gehört root (one kann dort nichts anlegen)", st.st_uid == 0 and not st.st_mode & 0o022)
    rc, out = run(["sudo", "-n", "-l", "-U", "one"])
    check("one hat kein sudo", "not allowed" in out or "nicht erlaubt" in out, out[-80:])
    found = [t for t in TERMINALS for d in ("/usr/bin", "/usr/local/bin", "/bin") if os.path.exists(os.path.join(d, t))]
    check("kein Terminal-Programm installiert", not found, found)
    return res


def main():
    p = profil()
    res = checks(p)
    for name, ok, detail in res:
        print("%s %s %s%s" % (TAG, "OK   " if ok else "FEHLT", name, (" (%s)" % detail) if detail else ""), flush=True)
    bad = sum(1 for _, ok, _ in res if not ok)
    print("%s ENDE profil=%s ok=%d fehlt=%d" % (TAG, p, len(res) - bad, bad), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
