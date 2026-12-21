#!/usr/bin/env python3
"""Schriften für Websites (PLAN.md 3zf). Als root in der VM (Profil dev).

Vorher bekam jede Website DejaVu Sans, wo eine Schrift fehlte: für sans-serif, Arial, Helvetica, system-ui und die
Systemschriften von Mac und Windows. Seitdem:
- Pakete fonts-inter-variable, fonts-liberation, fonts-noto-color-emoji; die Regeln aus systemd/fontconfig-onehumanity.conf
  liegen in /etc/fonts/conf.d/52-onehumanity.conf (root, 0644).
- fontconfig (fc-match als one): sans-serif und system-ui → Inter Variable, serif → Liberation Serif, Arial und
  Helvetica → Liberation Sans, Times New Roman → Liberation Serif, Courier New → Liberation Mono, monospace bleibt
  DejaVu Sans Mono, emoji → Noto Color Emoji.
- WebKit in einer Kachel (Testseite /schriften.html misst je Familie die Breite desselben Textes): gleiche Breite heißt
  gleiche Schrift. Gegenproben: Inter, Liberation und DejaVu sind verschieden breit (sonst sagte der Vergleich nichts).
  Dazu ein gezeichnetes 😀 mit gelben Pixeln (nur eine Farbschrift hat welche).
- Seit 21.12.: Jedes Zeichen in den Symbolen der mitgelieferten Apps (apps.APPS) hat eine installierte Schrift
  (fc-list :charset). „⌖“ für Karten hatte keine und erschien in Suche und Store als Kästchen mit „2316“.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, "/usr/local/lib/onehumanity-os/aktuell")
from onehumanity_os import apps  # noqa: E402
from lib import (TEST, check, ctl, finish, info, reports, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, tiles, wait_painted, wait_until)

CONF = "/etc/fonts/conf.d/52-onehumanity.conf"
PAKETE = ("fonts-inter-variable", "fonts-liberation", "fonts-noto-color-emoji")
FC = (("sans-serif", "Inter Variable"), ("system-ui", "Inter Variable"), ("Segoe UI", "Inter Variable"),
      ("serif", "Liberation Serif"), ("Arial", "Liberation Sans"), ("Helvetica", "Liberation Sans"),
      ("Times New Roman", "Liberation Serif"), ("Courier New", "Liberation Mono"), ("monospace", "DejaVu Sans Mono"),
      ("emoji", "Noto Color Emoji"))
# Familie in der Kachel -> Schrift, deren Breite sie haben muss
WEBKIT = (("sans-serif", "Inter Variable"), ("system-ui", "Inter Variable"), ("-apple-system", "Inter Variable"),
          ("BlinkMacSystemFont", "Inter Variable"), ("Segoe UI", "Inter Variable"), ("serif", "Liberation Serif"),
          ("Arial", "Liberation Sans"), ("Helvetica", "Liberation Sans"), ("Times New Roman", "Liberation Serif"),
          ("Courier New", "Liberation Mono"), ("monospace", "DejaVu Sans Mono"))


def fc_match(familie):
    rc, out, _ = sh(["fc-match", "-f", "%{family[0]}", familie], user="one")
    return out.strip() if rc == 0 else ""


def hat_schrift(zeichen):
    rc, out, _ = sh(["fc-list", ":charset=%x" % ord(zeichen), "family"], user="one")
    return rc == 0 and out.strip() != ""


def main():
    print("Schriften für Websites")
    for p in PAKETE:
        rc, out, _ = sh(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}", p])
        check("Paket %s installiert" % p, rc == 0 and out.startswith("ii"), out.strip())
    st = os.stat(CONF) if os.path.exists(CONF) else None
    check("Regeln in %s (root, 0644)" % CONF, st is not None and st.st_uid == 0 and (st.st_mode & 0o7777) == 0o644,
          st and oct(st.st_mode))
    for familie, soll in FC:
        ist = fc_match(familie)
        check("fc-match %s → %s" % (familie, soll), ist == soll, ist)
    fehlen = [(a["name"], z, "U+%04X" % ord(z)) for a in apps.APPS for z in a.get("zeichen", "") if not hat_schrift(z)]
    check("Symbole der mitgelieferten Apps: jedes Zeichen hat eine Schrift (%d Apps)" % len(apps.APPS), not fehlen,
          fehlen)

    start_probe_server()
    restart_service()
    ctl("befehl", "layout.setzen", "full")
    vorher = len(reports())
    ctl("open", TEST + "/schriften.html")
    check("Testseite offen", wait_until(lambda: [t for t in tiles().values() if t["visible"]], 10), tiles())
    neu = []
    wait_until(lambda: neu.extend(x for x in reports()[vorher:] if x.get("seite") == "schriften" and x not in neu)
               or neu, 20)
    check("Testseite meldet Breiten", bool(neu), reports()[vorher:])
    if neu:
        r = neu[-1]
        b = json.loads(r["breiten"])
        info("Breiten (40 px): %s" % b)
        info("Emoji: %s gelbe, %s schwarze Pixel" % (r.get("farbig"), r.get("schwarz")))
        check("Gegenprobe: Inter, Liberation Sans und DejaVu Sans verschieden breit",
              len({b["Inter Variable"], b["Liberation Sans"], b["DejaVu Sans"]}) == 3, b)
        check("Gegenprobe: Liberation Serif und DejaVu Serif verschieden breit",
              b["Liberation Serif"] != b["DejaVu Serif"], b)
        check("Gegenprobe: Liberation Mono und DejaVu Sans Mono verschieden breit",
              b["Liberation Mono"] != b["DejaVu Sans Mono"], b)
        for familie, soll in WEBKIT:
            check("Kachel: %s in %s" % (familie, soll), b[familie] == b[soll], "%s: %s, %s: %s" % (
                familie, b[familie], soll, b[soll]))
        check("Kachel: farbiges Emoji (😀 mit gelben Pixeln)", int(r.get("farbig", 0)) > 300, r.get("farbig"))
    wait_painted()
    time.sleep(1)
    screenshot("schriften-1")
    restart_service()
    finish()


if __name__ == "__main__":
    main()
