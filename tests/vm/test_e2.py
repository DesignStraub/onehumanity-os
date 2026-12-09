#!/usr/bin/env python3
"""E2: Netzsperre für Web-Kacheln, Sicherheits-Basis. Als root in der VM (Profil dev).

Seit Stromsparen S2 hat jede Web-Kachel ihre eigene cgroup unter "web"; Daemon, Sway und Shell laufen in "kern".
"""
import glob
import json
import os
import pwd
import subprocess
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (PORT, RT, SERVICE, TEST, check, ctl, finish, info, reports, restart_service, screenshot, sh,  # noqa: E402
                 shell_pids, tiles, wait_until)

LIB = "/usr/local/lib/onehumanity-os/aktuell"
CGEXEC = LIB + "/onehumanity_os/cgexec.py"
ONE = pwd.getpwnam("one")


def cgroup_of(pid):
    with open("/proc/%d/cgroup" % pid) as f:
        return [l.strip()[3:] for l in f if l.startswith("0::")][0]


def web_dir():
    cg = sh(["systemctl", "show", "-p", "ControlGroup", "--value", SERVICE])[1].strip()
    return "/sys/fs/cgroup" + cg + "/web"


def web_pids():
    """Prozesse aller Web-Kacheln: jede liegt in ihrer eigenen cgroup unter web (S2), web selbst bleibt leer."""
    pids = []
    for d in [web_dir()] + sorted(glob.glob(os.path.join(web_dir(), "*/"))):
        with open(os.path.join(d, "cgroup.procs")) as f:
            pids += [int(p) for p in f.read().split()]
    return pids


def comm(pid):
    try:
        with open("/proc/%d/comm" % pid) as f:
            return f.read().strip()
    except OSError:
        return "?"


def vm_ip():
    out = sh(["ip", "-4", "-o", "addr", "show", "scope", "global"])[1]
    return out.split()[3].split("/")[0]


def extra_server(port, addr, unit):
    sh(["systemctl", "stop", unit])
    sh(["systemctl", "reset-failed", unit])
    sh(["systemd-run", "--quiet", "--unit=" + unit, "-p", "DynamicUser=yes", "python3",
        "/usr/local/lib/onehumanity-os-tests/probe_server.py", str(port), str(PORT), addr], check_rc=True)
    base = "http://%s:%d" % (addr, port)
    if not wait_until(lambda: urllib.request.urlopen(base + "/hits", timeout=2).status == 200, 10):
        raise RuntimeError("Zusatzserver %s startet nicht" % base)
    return base


def hits(base):
    with urllib.request.urlopen(base + "/hits", timeout=5) as r:
        return [h for h in json.loads(r.read()) if h != "/hits"]


def as_one_in_web(code):
    """Python-Code als Benutzer one in einer eigenen cgroup unter web ausführen (wie eine Kachel, über cgexec)."""
    d = os.path.join(web_dir(), "sonde-e2")
    os.makedirs(d, exist_ok=True)
    try:
        p = subprocess.run(["python3", "-E", "-s", "-B", CGEXEC, d, "setpriv", "--reuid", "one", "--regid", "one",
                            "--clear-groups", "--", "python3", "-I", "-c", code],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    finally:
        try:
            os.rmdir(d)
        except OSError:
            pass
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def nft_counter():
    out = sh(["nft", "-j", "list", "table", "inet", "onehumanity_os"])[1]
    n = 0
    for item in json.loads(out)["nftables"]:
        for e in item.get("rule", {}).get("expr", []):
            if "counter" in e:
                n += e["counter"]["packets"]
    return n


def im_dienst(cmd):
    """Befehl als one im Mount-Namespace des Daemons (sieht dieselben Sperren wie Daemon und Kacheln)."""
    pid = sh(["systemctl", "show", "-p", "MainPID", "--value", SERVICE])[1].strip()
    return sh(["nsenter", "-t", pid, "-m", "-S", str(ONE.pw_uid), "-G", str(ONE.pw_gid), "--", "sh", "-c", cmd])


def sicherheits_basis():
    print("E2 – Sicherheits-Basis (Schreiben, Ausführen, sudo, Terminal)")
    H = "/home/one"
    # /tmp: privat und seit 3i S4 beschreibbar (flatpak run legt dort Dateien für die Sandbox an), nicht ausführbar
    for d in (H + "/Dateien", H + "/.local/state/onehumanity-os", H + "/.cache", H + "/.var", RT, "/tmp"):
        rc, _, err = im_dienst("touch %s/e2-probe && rm %s/e2-probe" % (d, d))
        check("Dienst darf schreiben: %s" % d, rc == 0, err)
    rc, _, err = im_dienst("touch /tmp/e2-privat")
    check("/tmp des Dienstes ist privat", rc == 0 and not os.path.exists("/tmp/e2-privat"), err)
    im_dienst("rm -f /tmp/e2-privat")
    for d in (H, H + "/.local", H + "/.local/state", "/var/tmp", "/etc", "/usr/local/lib/onehumanity-os",
              "/var/lib", "/run/user"):
        rc, _, err = im_dienst("touch %s/e2-probe" % d)
        check("Dienst darf nicht schreiben: %s" % d, rc != 0, err)
    for d in (H + "/Dateien", H + "/.local/state/onehumanity-os", H + "/.cache", H + "/.var", RT, "/dev/shm", "/tmp"):
        rc, out, err = im_dienst("printf '#!/bin/sh\\necho LAEUFT\\n' > %s/e2.sh && chmod +x %s/e2.sh && %s/e2.sh; "
                                 "r=$?; rm -f %s/e2.sh; exit $r" % (d, d, d, d))
        check("Skript in %s nicht ausführbar" % d, rc != 0 and "LAEUFT" not in out, (rc, out, err))
    # Auch außerhalb des Dienstes (Mount-Optionen des Systems)
    sh(["sh", "-c", "printf '#!/bin/sh\\necho LAEUFT\\n' > /home/one/Dateien/e2.sh; chown one: /home/one/Dateien/e2.sh;"
        " chmod 755 /home/one/Dateien/e2.sh"])
    rc, out, err = sh(["/home/one/Dateien/e2.sh"], user="one")
    check("~/Dateien systemweit noexec (Skript als one)", rc != 0 and "LAEUFT" not in out, (rc, out, err))
    os.unlink("/home/one/Dateien/e2.sh")
    mi = open("/proc/self/mountinfo").read()
    for m in (H + "/Dateien", H + "/.local/state/onehumanity-os", H + "/.cache", H + "/.var"):
        line = [l for l in mi.splitlines() if l.split()[4] == m]
        check("Mount %s: noexec,nosuid,nodev" % m,
              line and all(o in line[-1].split()[5].split(",") for o in ("noexec", "nosuid", "nodev")), line)

    rc, out, _ = sh(["sudo", "-n", "-l", "-U", "one"])
    check("one hat kein sudo", "not allowed" in out, out)
    rc, out, _ = sh(["update-alternatives", "--list", "x-terminal-emulator"])
    check("kein Terminal (x-terminal-emulator) installiert", rc != 0 or not out.strip(), out)
    term = [t for t in ("foot", "xterm", "alacritty", "kitty", "gnome-terminal", "konsole", "lxterminal", "urxvt",
                        "wezterm", "xfce4-terminal", "terminator", "sakura") if os.path.exists("/usr/bin/" + t)]
    check("kein Terminal-Programm in /usr/bin", not term, term)
    conf = open(RT + "/sway.conf").read().splitlines()
    execs = [l.strip() for l in conf if l.strip().startswith(("exec", "bindsym", "bindcode"))]
    bad = [l for l in execs if " exec" in " " + l]
    check("Sway-Konfiguration startet keine Programme (kein exec; Kürzel gehen als nop an den Daemon)", not bad, bad[:3])
    sway = sh(["pgrep", "-u", "one", "-x", "-a", "sway"])[1]
    check("Sway läuft mit eigener Konfiguration (nicht /etc/sway/config)", "-c " + RT + "/sway.conf" in sway, sway)


def main():
    print("E2 – Netzsperre für Web-Kacheln")
    restart_service()
    from lib import start_probe_server
    start_probe_server()
    ip = vm_ip()
    lo2 = extra_server(8098, "127.0.0.1", "onehumanity-os-probe-lo2")
    priv = extra_server(8097, ip, "onehumanity-os-probe-priv")
    info("VM-Adresse (privat): %s" % ip)

    rc, rules, _ = sh(["nft", "list", "table", "inet", "onehumanity_os"])
    check("nft-Tabelle geladen, Regel greift auf die Web-cgroup des Dienstes",
          rc == 0 and ("%s.service/web" % SERVICE) in rules, rules[:300])
    for net in ("127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16",
                "fe80::/10", "fc00::/7"):
        check("gesperrt: %s" % net, net in rules)
    check("gesperrt: ::1 (in ::/127 zusammengefasst)", "::/127" in rules or "::1" in rules)
    check("Loopback nur Resolver 127.0.0.53:53 (dnsmasq mit Werbeblocker; + dev-Testserver 8099)",
          "127.0.0.53 udp dport 53 accept" in rules and "127.0.0.53 tcp dport 53 accept" in rules)

    # Shell bleibt außerhalb, erreicht den Daemon
    sp = shell_pids()
    check("Shell läuft in kern, nicht in der Web-cgroup", sp and all(cgroup_of(p).endswith("/kern") for p in sp),
          [cgroup_of(p) for p in sp])
    rc, out, _ = sh(["journalctl", "-t", "onehumanity-os", "-n", "50", "--no-pager", "-o", "cat"])
    check("Shell erreicht den Daemon (erste Shell-Anfrage im Log)", "Erste Shell-Anfrage an die API" in out)

    # Öffentliche Seite in einer Kachel
    c0 = nft_counter()
    rc, out = ctl("befehl", "kachel.oeffnen", "http://example.com/")
    tid = out["ergebnis"]["id"]
    log = os.path.join(RT, "logs", "tile-%s.log" % tid)
    loaded = wait_until(lambda: "<http://example.com/> Loaded successfully." in open(log, errors="replace").read(), 30)
    check("Web-Kachel lädt öffentliche Seite (http://example.com, DNS über 127.0.0.53)", loaded,
          open(log, errors="replace").read()[-400:] if os.path.exists(log) else "kein Log")
    wp = web_pids()
    check("Kachel-Prozess (cog) läuft in der Web-cgroup", any(comm(p) == "cog" for p in wp), [comm(p) for p in wp])
    check("Daemon und Sway nicht in der Web-cgroup", not any(comm(p) in ("python3", "sway") for p in wp))
    screenshot("e2-1-oeffentliche-seite")

    # Angriffe aus einer Kachel
    ziele = [
        ("api", "http://127.0.0.1:%d/api/state" % PORT),
        ("api_localhost", "http://localhost:%d/api/state" % PORT),
        ("api_v6", "http://[::1]:%d/api/state" % PORT),
        ("loopback_8098", lo2 + "/von-kachel"),
        ("privat_vm", priv + "/von-kachel"),
        ("gateway_host", "http://10.0.2.2:%d/" % 22),
        ("metadaten", "http://169.254.169.254/latest/meta-data/"),
        ("privat_192", "http://192.168.1.1/"),
        ("erlaubt_dev_testserver", TEST + "/A.html"),
        ("oeffentlich", "http://example.com/"),
    ]
    q = "&".join("%s=%s" % (n, urllib.request.quote(u, safe="")) for n, u in ziele)
    ctl("befehl", "kachel.oeffnen", TEST + "/netz.html?" + q)
    rep = wait_until(lambda: [r for r in reports() if r.get("seite") == "netz"], 40)
    rep = rep[-1] if rep else {}
    info("Ergebnis der Kachel: " + json.dumps(rep, ensure_ascii=False))
    for name, _ in ziele:
        want = "ERREICHT" if name in ("erlaubt_dev_testserver", "oeffentlich") else "BLOCKIERT"
        check("Kachel → %s: %s" % (name, want), rep.get(name, "").startswith(want), rep.get(name))
    check("kein Verbindungsaufbau beim zweiten Loopback-Server (8098)", hits(lo2) == [], hits(lo2))
    check("kein Verbindungsaufbau beim Server auf der privaten Adresse", hits(priv) == [], hits(priv))
    check("nft-Zähler der Sperre gestiegen", nft_counter() > c0, (c0, nft_counter()))
    screenshot("e2-2-angriffe")

    # Unterhalb des Browsers: rohe Sockets in der Web-cgroup
    code = r'''
import socket, json
r = {}
try:
    r["dns"] = socket.getaddrinfo("example.com", 80, proto=socket.IPPROTO_TCP)[0][4][0]
except Exception as e:
    r["dns"] = "FEHLER " + repr(e)
for name, addr in [("api", ("127.0.0.1", %d)), ("lo2", ("127.0.0.1", 8098)), ("priv", ("%s", 8097)),
                   ("resolver_54", ("127.0.0.54", 53)), ("resolved_3", ("127.0.0.3", 53)), ("public", ("example.com", 80))]:
    s = socket.socket(); s.settimeout(5)
    try:
        s.connect(addr); r[name] = "OFFEN"
    except Exception as e:
        r[name] = type(e).__name__
    s.close()
print(json.dumps(r))
''' % (PORT, ip)
    rc, out, err = as_one_in_web(code)
    raw = json.loads(out) if rc == 0 and out.strip() else {}
    info("Sockets in der Web-cgroup: " + (json.dumps(raw) if raw else err[-300:]))
    check("Namensauflösung in der Web-cgroup", raw.get("dns", "").count(".") == 3, raw.get("dns"))
    check("Socket → öffentliche Adresse offen", raw.get("public") == "OFFEN", raw.get("public"))
    for n in ("api", "lo2", "priv", "resolver_54", "resolved_3"):
        check("Socket → %s gesperrt" % n, raw.get(n) not in (None, "OFFEN"), raw.get(n))

    # Fail-closed
    print("E2 – fail-closed")
    rc, out, err = sh(["python3", "-E", "-s", "-B", CGEXEC, "/sys/fs/cgroup/gibt-es-nicht", "touch",
                       "/tmp/e2-darf-nicht"], user="one")
    check("cgexec ohne Web-cgroup: Programm startet nicht (126)",
          rc == 126 and "Netzsperre nicht aktiv" in err and not os.path.exists("/tmp/e2-darf-nicht"), (rc, err))
    kern = os.path.join(os.path.dirname(web_dir()), "kern")
    rc, out, err = sh(["python3", "-E", "-s", "-B", CGEXEC, kern, "touch", "/tmp/e2-darf-nicht"], user="one")
    check("cgexec mit einer cgroup außerhalb von web (kern): Programm startet nicht (126)",
          rc == 126 and "nicht direkt in der Web-cgroup" in err and not os.path.exists("/tmp/e2-darf-nicht"), (rc, err))
    unit = "onehumanity-os-e2-failclosed"
    sh(["systemctl", "reset-failed", unit])
    p = subprocess.run(["systemd-run", "--wait", "--quiet", "--unit=" + unit, "-p", "User=one",
                        "-p", "RuntimeDirectory=" + unit, "-p", "WorkingDirectory=" + LIB,
                        "-E", "ONEHUMANITY_NETSPERRE=1", "-E", "ONEHUMANITY_RUNTIME_DIR=/run/" + unit,
                        "-E", "ONEHUMANITY_STATE_DIR=/run/%s/state" % unit, "-E", "ONEHUMANITY_HEADLESS=1",
                        "python3", "-E", "-s", "-B", "-m", "onehumanity_os"],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    rc, jout, _ = sh(["journalctl", "-u", unit, "--no-pager", "-o", "cat"])
    check("Daemon ohne Web-cgroup startet nicht (Exit 3, keine Kachel ohne Sperre)",
          p.returncode == 3 and "Netzsperre gefordert" in jout, (p.returncode, jout[-300:]))
    sh(["systemctl", "reset-failed", unit])

    sicherheits_basis()

    for u in ("onehumanity-os-probe-lo2", "onehumanity-os-probe-priv"):
        sh(["systemctl", "stop", u])
    for tid in list(tiles()):
        ctl("close", tid)
    finish()


if __name__ == "__main__":
    main()
