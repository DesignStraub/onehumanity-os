"""Werbeblocker: DNS-Sperre mit den Standard-Filterlisten von uBlock Origin.

uBlock Origin selbst läuft in WPE/cog nicht (keine Browser-Erweiterungen). WebKits
eigener Inhaltsfilter wäre möglich, aber cog übersetzt ihn bei jedem Kachelstart neu
(gemessen: +1,3 bis +5 s und 6 bis 71 MB je Kachel). Deshalb sperrt One Humanity OS
die Domains aus den uBlock-Listen im DNS – einmal für das ganze System, inklusive
aller Subdomains, ohne Kosten je Kachel:

  Programm -> dnsmasq 127.0.0.53:53 (Sperrliste) -> systemd-resolved 127.0.0.3:53 -> Internet

Übernommen werden aus den uBlock-Listen nur Regeln der Form `||domain^` (ohne
Optionen außer third-party/important/all). Domains, für die eine Ausnahme `@@||…`
existiert, werden nicht gesperrt (uBlocks "unbreak"-Listen). EasyList sperrt die großen
Werbenetze (doubleclick.net, googlesyndication.com …) nur über Pfad-Regeln mit
Ausnahmen je Website – das kann DNS nicht abbilden. Dafür kommt Peter Lowes Liste
dazu (im uBlock-Katalog, für Domain-Sperren gemacht); ihre Einträge gelten immer.
Pfad-Regeln und Element-Ausblenden entfallen (Grenze, siehe docs/security.md).

Aufrufe:
  python3 -m onehumanity_os.adblock aus-dateien AUSGABE LISTE.txt [...]   (Startstand aus dem Debian-Paket)
  python3 -m onehumanity_os.adblock aktualisieren AUSGABE                  (täglich, lädt die Listen neu)
"""
from __future__ import annotations

import os
import re
import sys
import urllib.request

# Die Standard-Auswahl von uBlock Origin 1.67 (assets.json im Debian-Paket), nur HTTPS. URLhaus in der Fassung für
# AdGuard Home (DNS): dieselben Regeln `||domain^`, ohne die Pfad-Regeln der Fassung für uBlock/AdGuard, die DNS nicht
# abbildet. Gemessen am 10.12.: jene 21 MB (200 068 Zeilen, über MAX_LISTE, die Aktualisierung lief seit 8.12. nicht
# mehr), diese 41 KB; aus beiden dieselben 624 Domains.
LISTEN = (
    "https://ublockorigin.github.io/uAssets/filters/filters.txt",
    "https://ublockorigin.github.io/uAssets/filters/badware.txt",
    "https://ublockorigin.github.io/uAssets/filters/privacy.txt",
    "https://ublockorigin.github.io/uAssets/filters/unbreak.txt",
    "https://ublockorigin.github.io/uAssets/filters/quick-fixes.txt",
    "https://ublockorigin.github.io/uAssets/thirdparties/easylist.txt",
    "https://ublockorigin.github.io/uAssets/thirdparties/easyprivacy.txt",
    "https://malware-filter.gitlab.io/urlhaus-filter/urlhaus-filter-agh-online.txt",
)
# Peter Lowes Liste (uBlock-Katalog "plowe-0"), Hosts-Format
HOSTS_LISTEN = (
    "https://pgl.yoyo.org/adservers/serverlist.php?hostformat=hosts&showintro=1&mimetype=plaintext",
)
MAX_LISTE = 16 * 1024 * 1024   # Byte je Liste
MIN_DOMAINS = 20000            # weniger: Download kaputt -> alte Liste behalten
MAX_DOMAINS = 500000
# Nie sperren, egal was eine Liste sagt (System-Updates, Listen-Quellen selbst).
NIE_SPERREN = ("debian.org", "debian.net", "ublockorigin.github.io", "github.io", "gitlab.io",
               "malware-filter.gitlab.io", "easylist.to", "pgl.yoyo.org", "yoyo.org")

_DOMAIN = r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]"
_BLOCK = re.compile(r"^\|\|(" + _DOMAIN + r")\^(?:\$(?:third-party|3p|important|all)(?:,(?:third-party|3p|important|all))*)?$")
_AUSNAHME = re.compile(r"^@@\|\|(" + _DOMAIN + r")[\^/$]")
_NUR_DOMAIN = re.compile(r"^" + _DOMAIN + r"$")
_HOSTS = re.compile(r"^(?:0\.0\.0\.0|127\.0\.0\.1)\s+(" + _DOMAIN + r")\s*$")


def _parents(d):
    t = d.split(".")
    return [".".join(t[i:]) for i in range(len(t) - 1)]  # d selbst und alle Eltern (ohne TLD)


def domains(lines, hosts_lines=()):
    """Filterzeilen (+ Hosts-Zeilen) -> sortierte Liste zu sperrender Domains. Reine Funktion."""
    immer = set()
    for raw in hosts_lines:
        m = _HOSTS.match(raw.strip().lower())
        if m and m.group(1) != "localhost":
            immer.add(m.group(1))
    block, ausnahmen = set(), set()
    for raw in lines:
        line = raw.strip().lower()
        if not line or line[0] in "![#":
            continue
        m = _BLOCK.match(line)
        if m:
            block.add(m.group(1))
            continue
        m = _AUSNAHME.match(line)
        if m:
            ausnahmen.add(m.group(1))
    geschuetzt = ausnahmen | set(NIE_SPERREN)
    # Alle Eltern-Domains geschützter Namen: deren Sperre träfe die Ausnahme mit.
    eltern = set()
    for a in geschuetzt:
        t = a.split(".")
        eltern.update(".".join(t[i:]) for i in range(1, len(t) - 1))

    def erlaubt(d):
        # Ausnahme für die Domain selbst, eine Eltern- oder eine Subdomain: nicht sperren
        if d in eltern:
            return False
        t = d.split(".")
        return not any(".".join(t[i:]) in geschuetzt for i in range(len(t) - 1))

    out = {d for d in block if len(d) <= 253 and _NUR_DOMAIN.match(d) and erlaubt(d)}
    nie = set(NIE_SPERREN)
    out |= {d for d in immer if len(d) <= 253 and not any(p in nie for p in _parents(d))
            and not any(n.endswith("." + d) for n in nie)}
    # Subdomains bereits gesperrter Domains sind überflüssig (dnsmasq sperrt rekursiv)
    return sorted(d for d in out if not any(".".join(d.split(".")[i:]) in out for i in range(1, d.count("."))))


def dnsmasq_conf(doms):
    """Sperrliste im Format von dnsmasq --servers-file: `server=/domain/` = nur lokal -> NXDOMAIN."""
    return "".join("server=/%s/\n" % d for d in doms)


def schreiben(pfad, doms):
    if not MIN_DOMAINS <= len(doms) <= MAX_DOMAINS:
        raise ValueError("unplausible Anzahl Domains: %d (erwartet %d–%d), alte Liste bleibt"
                         % (len(doms), MIN_DOMAINS, MAX_DOMAINS))
    tmp = pfad + ".neu"
    with open(tmp, "w", encoding="ascii") as f:
        f.write("# One Humanity OS Werbeblocker - erzeugt aus den uBlock-Origin-Standardlisten\n")
        f.write(dnsmasq_conf(doms))
    os.chmod(tmp, 0o644)
    os.replace(tmp, pfad)


def laden(url, timeout=60):
    if not url.startswith("https://"):
        raise ValueError("nur https: %s" % url)
    req = urllib.request.Request(url, headers={"User-Agent": "onehumanity-os-werbeblocker"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.geturl() and not r.geturl().startswith("https://"):
            raise ValueError("Umleitung auf nicht-https: %s" % r.geturl())
        data = r.read(MAX_LISTE + 1)
    if len(data) > MAX_LISTE:
        raise ValueError("Liste zu groß: %s" % url)
    return data.decode("utf-8", errors="replace").splitlines()


def main(argv):
    if len(argv) >= 2 and argv[0] == "aus-dateien":
        lines, hosts = [], []
        for p in argv[2:]:
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read().splitlines()
            (hosts if any(_HOSTS.match(l.strip().lower()) for l in text[:200]) else lines).extend(text)
        doms = domains(lines, hosts)
        schreiben(argv[1], doms)
        print("Werbeblocker: %d Domains aus %d Dateien -> %s" % (len(doms), len(argv) - 2, argv[1]))
        return 0
    if len(argv) == 2 and argv[0] == "aktualisieren":
        lines, hosts, fehler = [], [], []
        for url in LISTEN + HOSTS_LISTEN:
            try:
                (hosts if url in HOSTS_LISTEN else lines).extend(laden(url))
            except (OSError, ValueError) as e:
                fehler.append("%s: %s" % (url, e))
        for f in fehler:
            print("Werbeblocker: Liste nicht geladen – " + f, file=sys.stderr)
        if fehler:
            # Teilweise geladen: lieber die bisherige, vollständige Liste behalten.
            print("Werbeblocker: nicht aktualisiert, bisherige Liste bleibt", file=sys.stderr)
            return 1
        doms = domains(lines, hosts)
        schreiben(argv[1], doms)
        print("Werbeblocker: %d Domains aus %d Listen aktualisiert" % (len(doms), len(LISTEN) + len(HOSTS_LISTEN)))
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
