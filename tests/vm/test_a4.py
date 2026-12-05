#!/usr/bin/env python3
"""A4: Netz des Daemons – außer Loopback nur die GitHub-Hosts des App-Stores, Port 443. Als root in der VM
(Profil dev). Braucht Internet in der VM (GitHub, example.com).

Rohe Sockets in der cgroup des Dienstes (seit Stromsparen S2 in ihrer Unter-cgroup kern: dort laufen Daemon, Sway,
Shell und System-Kacheln) und in einer eigenen cgroup unter web (wie eine Kachel). Dazu: die beiden dnsmasq-Instanzen und ihre Rechte, Sets bleiben beim Neustart
des Dienstes, Weiterleitung nach dem Neuladen der Sperrliste und eine echte Suche des Daemons bei GitHub.
"""
import json
import os
import subprocess
import sys
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import PORT, SERVICE, check, ctl, finish, info, restart_service, sh, wait_until  # noqa: E402

CGEXEC = "/usr/local/lib/onehumanity-os/aktuell/onehumanity_os/cgexec.py"
TABELLE = "onehumanity_os_dienst"
GH_DNS = "onehumanity-os-dns-github.service"
DNS = "onehumanity-os-dns.service"
DROPIN = "/etc/systemd/system/%s.service.d/a3-github.conf" % SERVICE
GITHUB = (("api", "api.github.com"), ("web", "github.com"), ("raw", "raw.githubusercontent.com"),
          ("assets", "release-assets.githubusercontent.com"))
NET_ADMIN = 1 << 12
FEHLER_DNS = ("SERVFAIL", "REFUSED", "timed out", "no servers")

# Läuft als one in der Ziel-cgroup: je Ziel alle Adressen aus dem DNS, je Adresse ein Verbindungsversuch.
SONDE = r'''
import json, socket, ssl, sys
r = {}
for name, host, port, tls in json.loads(sys.argv[1]):
    try:
        addrs = sorted({a[4][0] for a in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)})
    except OSError as e:
        r[name] = {"dns": "FEHLER %s" % e}
        continue
    r[name] = {}
    for a in addrs:
        s = socket.socket(socket.AF_INET6 if ":" in a else socket.AF_INET)
        s.settimeout(8)
        try:
            s.connect((a, port))
            if tls:
                s = ssl.create_default_context().wrap_socket(s, server_hostname=host)
            r[name][a] = "TLS" if tls else "OFFEN"
        except socket.timeout:
            r[name][a] = "Zeitüberschreitung"
        except ssl.SSLError as e:
            r[name][a] = "TLS-Fehler %s" % e.reason
        except OSError as e:
            r[name][a] = "errno %s" % e.errno
        finally:
            s.close()
print(json.dumps(r))
'''


def cgroup_dir(sub=""):
    cg = sh(["systemctl", "show", "-p", "ControlGroup", "--value", SERVICE])[1].strip()
    return "/sys/fs/cgroup" + cg + sub


# Eintritt wie cgexec.py, aber in eine beliebige cgroup (cgexec.py nimmt seit S2 nur cgroups direkt unter web)
BETRETEN = ("import os, sys; open(os.path.join(sys.argv[1], 'cgroup.procs'), 'w').write(str(os.getpid())); "
            "os.execvp(sys.argv[2], sys.argv[2:])")


def sonde(cgdir, ziele):
    """Verbindungsversuche als one in der cgroup cgdir. Ziele: (Name, Host, Port, TLS?).

    cgdir = web: wie eine Kachel über cgexec.py, in einer eigenen cgroup darunter (S2); sonst direkt in cgdir."""
    unter = None
    if os.path.basename(cgdir) == "web":
        unter = os.path.join(cgdir, "sonde-" + uuid.uuid4().hex[:8])
        os.mkdir(unter)
        eintritt = ["python3", "-E", "-s", "-B", CGEXEC, unter]
    else:
        eintritt = ["python3", "-I", "-c", BETRETEN, cgdir]
    try:
        p = subprocess.run(eintritt + ["setpriv", "--reuid", "one", "--regid", "one", "--clear-groups", "--",
                                       "python3", "-I", "-c", SONDE, json.dumps(ziele)],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
    finally:
        if unter:
            try:
                os.rmdir(unter)
            except OSError:
                pass
    try:
        return json.loads(p.stdout.decode())
    except ValueError:
        info("Sonde: rc=%d %s" % (p.returncode, (p.stdout + p.stderr).decode()[-400:]))
        return {}


def offen(erg):
    """Mindestens eine Adresse erreichbar."""
    return isinstance(erg, dict) and any(v in ("OFFEN", "TLS") for v in erg.values())


def gesperrt(erg):
    """Jede Adresse sofort abgelehnt, IPv4 mit EHOSTUNREACH (reject admin-prohibited), keine erreichbar."""
    if not isinstance(erg, dict) or not erg or "dns" in erg:
        return False
    return all(v == "errno 113" if ":" not in a else v.startswith("errno") for a, v in erg.items())


def github_ok(erg):
    """Jede IPv4-Adresse mit TLS erreichbar (IPv6 hängt vom Netz des Hosts ab und wird nur gemeldet)."""
    if not isinstance(erg, dict) or "dns" in erg:
        return False
    v4 = [v for a, v in erg.items() if ":" not in a]
    return bool(v4) and all(v == "TLS" for v in v4)


def zaehler():
    rc, out, _ = sh(["nft", "-j", "list", "chain", "inet", TABELLE, "dienst"])
    n = 0
    for item in (json.loads(out)["nftables"] if rc == 0 else []):
        for e in item.get("rule", {}).get("expr", []):
            if "counter" in e:
                n += e["counter"]["packets"]
    return n


def set_elemente(name):
    rc, out, _ = sh(["nft", "-j", "list", "set", "inet", TABELLE, name])
    if rc != 0:
        return None
    for item in json.loads(out)["nftables"]:
        if "set" in item:
            return sorted(str(e) for e in item["set"].get("elem", []))
    return []


def frage(name, server):
    rc, out, err = sh(["host", "-W", "3", "-t", "A", name, server])
    text = (out + err).strip()
    return text.splitlines()[-1] if text else ""


def cap_eff(unit):
    pid = sh(["systemctl", "show", "-p", "MainPID", "--value", unit])[1].strip()
    try:
        with open("/proc/%s/status" % pid) as f:
            return next(int(l.split()[1], 16) for l in f if l.startswith("CapEff:"))
    except (OSError, StopIteration, ValueError):
        return None


def gateway():
    teile = sh(["ip", "-4", "route", "show", "default"])[1].split()
    return teile[teile.index("via") + 1] if "via" in teile else "10.0.2.2"


def befehl(name, *werte):
    rc, out = ctl("befehl", name, *werte)
    if rc == 0 and isinstance(out, dict) and "ergebnis" in out:
        return True, out["ergebnis"]
    return False, (out.get("error", out) if isinstance(out, dict) else out)


def main():
    print("A4 – Netz des Daemons: außer Loopback nur GitHub (Port 443)")
    check("Kein Testschalter für GitHub gesetzt (A3-Drop-in fehlt)", not os.path.exists(DROPIN), DROPIN)
    restart_service()
    dienst = cgroup_dir()
    pfad = dienst[len("/sys/fs/cgroup/"):]

    rc, out, _ = sh(["nft", "list", "table", "inet", TABELLE])
    check("Tabelle %s geladen" % TABELLE, rc == 0, out[-300:])
    check("Regel für die cgroup des Dienstes, Web-cgroup ausgenommen",
          ('socket cgroupv2 level 3 "%s/web" accept' % pfad) in out
          and ('socket cgroupv2 level 2 "%s" jump dienst' % pfad) in out, out[-700:])
    rc, out, _ = sh(["nft", "list", "table", "inet", "onehumanity_os"])
    check("Regeln der Web-cgroup weiter geladen", rc == 0 and ('"%s/web" jump web' % pfad) in out, out[-300:])

    check("DNS für die GitHub-Hosts aktiv", sh(["systemctl", "is-active", GH_DNS])[1].strip() == "active")
    ce_gh, ce_dns = cap_eff(GH_DNS), cap_eff(DNS)
    check("Nur die GitHub-Instanz von dnsmasq hat CAP_NET_ADMIN",
          ce_gh is not None and ce_dns is not None and ce_gh & NET_ADMIN and not ce_dns & NET_ADMIN,
          (hex(ce_gh or 0), hex(ce_dns or 0)))
    a = frage("example.com", "127.0.0.4")
    check("GitHub-Instanz: andere Namen bekommen NXDOMAIN", "NXDOMAIN" in a, a)
    a = frage("api.github.com", "127.0.0.4")
    check("GitHub-Instanz: GitHub-Namen werden aufgelöst", "has address" in a, a)

    gw = gateway()
    vorher = zaehler()
    ziele = [("example", "example.com", 443, False), ("ip", "1.1.1.1", 443, False), ("gateway", gw, 80, False),
             ("github_http", "github.com", 80, False), ("api_daemon", "127.0.0.1", PORT, False),
             ("dns_tcp", "127.0.0.53", 53, False)] + [(n, h, 443, True) for n, h in GITHUB]
    r = sonde(cgroup_dir("/kern"), ziele)
    info("Dienst-cgroup: " + json.dumps(r, ensure_ascii=False))
    check("Dienst-cgroup: example.com gesperrt", gesperrt(r.get("example")), r.get("example"))
    check("Dienst-cgroup: 1.1.1.1 gesperrt (Adresse ohne Namen)", gesperrt(r.get("ip")), r.get("ip"))
    check("Dienst-cgroup: Gateway/Host %s gesperrt (lokales Netz)" % gw, gesperrt(r.get("gateway")), r.get("gateway"))
    check("Dienst-cgroup: github.com auf Port 80 gesperrt (nur 443)", gesperrt(r.get("github_http")),
          r.get("github_http"))
    check("Dienst-cgroup: Daemon-API auf Loopback erreichbar", offen(r.get("api_daemon")), r.get("api_daemon"))
    check("Dienst-cgroup: DNS 127.0.0.53 erreichbar", offen(r.get("dns_tcp")), r.get("dns_tcp"))
    for n, h in GITHUB:
        check("Dienst-cgroup: %s:443 erreichbar (TLS)" % h, github_ok(r.get(n)), r.get(n))
    nachher = zaehler()
    check("nft-Zähler der Sperre gestiegen", nachher > vorher, (vorher, nachher))

    g4, g6 = set_elemente("github4"), set_elemente("github6")
    v4 = sorted({a for n, _ in GITHUB for a in (r.get(n) or {}) if a != "dns" and ":" not in a})
    check("Set github4 enthält alle aufgelösten IPv4-Adressen der GitHub-Hosts",
          v4 and g4 is not None and set(v4) <= set(g4), (v4, g4))
    info("github4: %s; github6: %s" % (g4, g6))
    beispiel = set(r.get("example") or {})
    check("Adressen von example.com nicht in den Sets", beispiel and not beispiel & set((g4 or []) + (g6 or [])),
          sorted(beispiel))

    w = sonde(cgroup_dir("/web"), [("example", "example.com", 443, False), ("github_dns", "127.0.0.4", 53, False),
                                   ("api_daemon", "127.0.0.1", PORT, False)])
    info("Web-cgroup: " + json.dumps(w, ensure_ascii=False))
    check("Web-cgroup: example.com erreichbar (Regeln der Kacheln unverändert)", offen(w.get("example")),
          w.get("example"))
    check("Web-cgroup: DNS der GitHub-Instanz (127.0.0.4) gesperrt", gesperrt(w.get("github_dns")), w.get("github_dns"))
    check("Web-cgroup: Daemon-API gesperrt", gesperrt(w.get("api_daemon")), w.get("api_daemon"))

    # Neustart des Dienstes lädt die Ketten neu; die Sets bleiben (dnsmasq trägt aus dem Cache nichts nach).
    restart_service()
    g4b = set_elemente("github4")
    check("Nach dem Neustart des Dienstes: Set github4 nicht geleert",
          g4b is not None and set(g4 or []) <= set(g4b), (len(g4 or []), len(g4b or [])))
    r2 = sonde(cgroup_dir("/kern"), [("api", "api.github.com", 443, True), ("example", "example.com", 443, False)])
    info("Nach dem Neustart: " + json.dumps(r2, ensure_ascii=False))
    check("Nach dem Neustart: api.github.com erreichbar, example.com gesperrt",
          github_ok(r2.get("api")) and gesperrt(r2.get("example")), r2)

    # Wie der Werbeblocker täglich: Sperrliste neu laden (SIGHUP). GitHub-Namen müssen weiter an 127.0.0.4 gehen.
    sh(["systemctl", "reload", DNS], check_rc=True)
    sh(["systemctl", "stop", GH_DNS])
    ohne = frage("a4-%s.github.com" % uuid.uuid4().hex[:12], "127.0.0.53")
    sh(["systemctl", "start", GH_DNS], check_rc=True)
    wait_until(lambda: frage("api.github.com", "127.0.0.4").endswith(tuple("0123456789")), 10)
    mit = frage("a4-%s.github.com" % uuid.uuid4().hex[:12], "127.0.0.53")
    check("Nach dem Neuladen der Sperrliste: GitHub-Namen gehen nur an die GitHub-Instanz",
          any(x in ohne for x in FEHLER_DNS) and not any(x in mit for x in FEHLER_DNS), (ohne, mit))

    # Der Daemon selbst (Profil dev ohne Testschalter): eine echte Suchanfrage an GitHub.
    ok, erg = befehl("store.suchen", "rechner")
    if ok:
        check("Daemon erreicht GitHub: store.suchen (echte API) antwortet", isinstance(erg, dict) and "treffer" in erg,
              erg)
        info("Echte Suche: %d Treffer, gesamt %s" % (len(erg.get("treffer", [])), erg.get("gesamt")))
    else:
        check("Daemon erreicht GitHub: store.suchen (echte API) antwortet (Limit zählt als erreicht)",
              isinstance(erg, dict) and erg.get("code") == "rate_limited", erg)
    finish()


if __name__ == "__main__":
    main()
