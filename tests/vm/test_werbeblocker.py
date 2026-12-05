#!/usr/bin/env python3
"""Werbeblocker: DNS-Sperre mit den uBlock-Standardlisten. Als root in der VM (Profil dev)."""
import json
import os
import socket
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, info, reports, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, tiles, wait_until)

LISTE = "/var/lib/onehumanity-os-werbeblocker/sperrliste.conf"
GESPERRT = ("doubleclick.net", "securepubads.g.doubleclick.net", "googlesyndication.com",
            "pagead2.googlesyndication.com", "google-analytics.com")
ERLAUBT = ("example.com", "deb.debian.org", "ublockorigin.github.io")


def resolves(name):
    try:
        return bool(socket.getaddrinfo(name, 443, socket.AF_INET))
    except socket.gaierror:
        return False


def main():
    print("Werbeblocker – DNS-Sperre")
    rc, out, _ = sh(["systemctl", "is-active", "onehumanity-os-dns.service"])
    check("dnsmasq-Dienst läuft", out.strip() == "active", out)
    rc, out, _ = sh(["systemctl", "is-enabled", "onehumanity-os-werbeblocker.timer"])
    check("Timer für tägliche Aktualisierung aktiv", out.strip() == "enabled", out)
    rc, out, _ = sh(["systemctl", "show", "-p", "User", "--value", "onehumanity-os-werbeblocker.service"])
    check("Aktualisierung läuft als eigener Benutzer ohne Rechte", out.strip() == "onehumanity-filter", out)
    rc, out, _ = sh(["systemctl", "show", "-p", "User", "-p", "DynamicUser", "onehumanity-os-dns.service"])
    check("dnsmasq läuft nicht als root", "DynamicUser=yes" in out, out)

    # Aktualisierung jetzt ausführen (lädt die Listen aus dem Netz)
    before = os.stat(LISTE).st_mtime if os.path.exists(LISTE) else 0
    rc, _, err = sh(["systemctl", "start", "onehumanity-os-werbeblocker.service"], timeout=600)
    n = sum(1 for l in open(LISTE) if l.startswith("server=/"))
    check("Aktualisierung erfolgreich, Liste neu geschrieben", rc == 0 and os.stat(LISTE).st_mtime >= before, err)
    check("Sperrliste plausibel (> 50 000 Domains)", n > 50000, n)
    info("Gesperrte Domains: %d" % n)
    st = os.stat(LISTE)
    check("Sperrliste: Eigentümer onehumanity-filter, 0644", oct(st.st_mode & 0o777) == "0o644")

    # Auflösung im System
    rc, out, _ = sh(["resolvectl", "status"])
    check("resolv.conf im Modus static (127.0.0.53 = dnsmasq)", "resolv.conf mode: static" in out)
    hosts = [l for l in open("/etc/nsswitch.conf") if l.startswith("hosts:")][0]
    check("nsswitch fragt resolved nicht direkt (kein 'resolve')", " resolve" not in hosts, hosts.strip())
    for d in GESPERRT:
        check("gesperrt: %s" % d, not resolves(d))
    for d in ERLAUBT:
        check("erreichbar: %s" % d, resolves(d))

    # Kaputte Liste: Aktualisierung behält die alte (Prüfung im Code: MIN_DOMAINS)
    rc, out, err = sh(["sudo", "-u", "onehumanity-filter", "python3", "-E", "-s", "-B", "-c",
                       "import sys; sys.path.insert(0, '/usr/local/lib/onehumanity-os/aktuell');"
                       "from onehumanity_os import adblock; adblock.schreiben(%r, ['a.example'])" % LISTE])
    check("unplausible Liste wird abgelehnt, alte bleibt",
          rc != 0 and "unplausible" in err and sum(1 for l in open(LISTE) if l.startswith("server=/")) == n, err[-200:])

    # In einer Web-Kachel
    restart_service()
    start_probe_server()
    ziele = [("werbung_doubleclick", "https://securepubads.g.doubleclick.net/tag/js/gpt.js"),
             ("werbung_adsense", "https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js"),
             ("tracker_analytics", "https://www.google-analytics.com/analytics.js"),
             ("normal_example", "https://example.com/")]
    q = "&".join("%s=%s" % (k, urllib.request.quote(u, safe="")) for k, u in ziele)
    ctl("befehl", "kachel.oeffnen", TEST + "/netz.html?" + q)
    rep = wait_until(lambda: [r for r in reports() if r.get("seite") == "netz" and "werbung_doubleclick" in r], 40)
    rep = rep[-1] if rep else {}
    info("Kachel: " + json.dumps(rep))
    for k, _ in ziele:
        want = "ERREICHT" if k.startswith("normal") else "BLOCKIERT"
        check("Kachel → %s: %s" % (k, want), rep.get(k, "").startswith(want), rep.get(k))
    screenshot("werbeblocker-1-kachel")
    for tid in list(tiles()):
        ctl("close", tid)
    finish()


if __name__ == "__main__":
    main()
