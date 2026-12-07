#!/usr/bin/env python3
"""Tipps der Leiste (7.12., PLAN 3l): cog zeigt keine Tooltips (title). Ruht der Zeiger auf einem Element der Leiste,
stehen seine Bedeutung und sein Tastenkürzel in einer Blase darüber (seit 7.12. nachmittags; vorher im Suchfeld). Die
Blase steht im durchsichtigen Raum über der Leiste (unser cog ab Patch 0009, Paket ab +onehumanity9); angeheftet kommt
die Leiste dafür über die Fenster. Als root in der VM (Profil dev), Form der Leiste: schwebend (Standard).

Geprüft: Tipp erst nach einer Pause (nicht bei jedem Vorbeifahren), über dem Element und über der Kachel (die Leiste
liegt dafür über den Fenstern), Wechsel zum nächsten Element sofort (der Zeiger fährt über die Lücke zwischen den
Knöpfen), weg über einer leeren Stelle der Leiste und sofort, wenn der Zeiger die Leiste verlässt (unser cog meldet das
ab Patch 0004); mit der Tastatur (Super+Enter, Tab) sofort und solange das Element den Fokus hat; kein eigenes Fenster
und keine Bewegung der Leiste. Danach liegt die Leiste wieder unter der Kachel. Der Zeiger fährt seine Wege mit einem
Gerät (zeiger.py pfad): Endet ein Gerät, meldet Sway "leave", als hätte der Zeiger die Leiste verlassen.
"""
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, info, restart_service, screenshot, sh, start_probe_server,  # noqa: E402
                 state, swaymsg, tasten, tiles, wait_painted, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
LEISTE_H, RAUM = 52, 40         # core.BAR_HEIGHT, core.TIPP_RAUM
DOCK_Y = H - 10 - 19            # Mitte der Form "schwebend" (38 px hoch, 10 px Luft unten)
RAUM_Y = (H - LEISTE_H - RAUM + 2, H - LEISTE_H - 2)     # Zeilen der Blase: im Raum über der Leiste


def zeiger_halten(x, y, ms):
    """Zeiger hinbewegen und das Gerät ms lang behalten (läuft nebenher). Endet es, meldet Sway "leave"."""
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "bewegen", str(x), str(y), str(W), str(H), str(ms)])


def zeiger_pfad(*punkte):
    """Ein Gerät für den ganzen Weg (läuft nebenher): punkte = (x, y, halten_ms), ... angekommen(z) wartet auf den
    nächsten Punkt und gibt die Zeit der Ankunft (time.monotonic)."""
    args = [str(v) for p in punkte for v in p]
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "pfad", str(W), str(H)] + args,
                            stdout=subprocess.PIPE, universal_newlines=True)


def angekommen(z):
    t = z.stdout.readline().split()
    return float(t[3]) if len(t) == 4 and t[0] == "an" else None


def cog_stufe():
    _rc, out, _err = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity(\d+)\Z", out.strip())
    return int(m.group(1)) if m else 0, out.strip()


def hex_rgb(s):
    return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))


def aufnahme(bg):
    """(links, rechts, Raum über der Leiste, Knopf Ein/Aus) aus einem Bildschirmfoto; links/rechts: Ränder der Leiste
    in Höhe DOCK_Y."""
    w, _h, raw = _pixels()

    def p(x, y):
        i = (y * w + x) * 3
        return raw[i], raw[i + 1], raw[i + 2]

    def leiste(x):
        return max(abs(a - b) for a, b in zip(p(x, DOCK_Y), bg)) >= 6
    links = next((x for x in range(0, w // 2) if leiste(x)), None)
    rechts = next((x for x in range(w - 1, w // 2, -1) if leiste(x)), None)
    raum = raw[RAUM_Y[0] * w * 3:RAUM_Y[1] * w * 3]
    knopf = bytearray()
    if rechts is not None:
        for y in range(DOCK_Y - 12, DOCK_Y + 13):          # Ein/Aus: 36 px breit (seit 7.12. spät), Mitte rechts - 24
            i = (y * w + rechts - 24 - 12) * 3
            knopf += raw[i:i + 25 * 3]
    return links, rechts, bytes(raum), bytes(knopf)


def anders(a, b, schwelle=40):
    """Zahl der Pixel, die sich deutlich unterscheiden (Hover: schon um mehr als 8 Stufen)."""
    if len(a) != len(b):
        return 10 ** 6
    return sum(1 for i in range(0, len(a), 3) if max(abs(a[i] - b[i]), abs(a[i + 1] - b[i + 1]),
                                                       abs(a[i + 2] - b[i + 2])) > schwelle)


def blase(raum, ruhe):
    """Waagrechte Ausdehnung (von, bis) der Pixel im Raum, die anders sind als in Ruhe; None ohne Blase."""
    xs = [(i // 3) % W for i in range(0, min(len(raum), len(ruhe)), 3)
          if max(abs(raum[i] - ruhe[i]), abs(raum[i + 1] - ruhe[i + 1]), abs(raum[i + 2] - ruhe[i + 2])) > 40]
    return (min(xs), max(xs)) if len(xs) > 30 else None


def warte_auf(bg, bedingung, sekunden):
    """Nimmt Bilder auf, bis bedingung(aufnahme) gilt: (Sekunden seit Beginn, aufnahme) oder (None, letzte)."""
    t0 = time.monotonic()
    a = aufnahme(bg)
    while not bedingung(a):
        if time.monotonic() - t0 > sekunden:
            return None, a
        time.sleep(0.05)
        a = aufnahme(bg)
    return time.monotonic() - t0, a


def fenster():
    """Zahl der Fenster (Container mit Prozess) im Baum von Sway."""
    def zaehlen(n):
        return (1 if n.get("pid") else 0) + sum(zaehlen(c) for c in n.get("nodes", []) + n.get("floating_nodes", []))
    return zaehlen(swaymsg("-t", "get_tree"))


def main():
    print("Tipps der Leiste – Blase über dem Element (Patch 0009)")
    stufe, version = cog_stufe()
    info("cog %s" % version)
    check("unser cog mit Patch 0009 (+onehumanity9 oder neuer)", stufe >= 9, version)
    start_probe_server()
    restart_service()
    ctl("layout", "full", "--output", "HEADLESS-1")
    ctl("open", TEST + "/klick.html")                      # Kachel über dem Raum der Leiste (unten grün)
    check("Kachel offen", wait_until(lambda: any(t["visible"] for t in tiles().values()), 15))
    wait_painted()
    time.sleep(1.5)
    bg = hex_rgb(state()["darstellung"]["bg"])
    zeiger_halten(640, 200, 0).wait()                       # Zeiger über der Kachel, nicht über der Leiste
    time.sleep(0.5)
    links, rechts, ruhe, knopf_ruhe = aufnahme(bg)
    check("Leiste gefunden", links is not None and rechts is not None and rechts - links > 400, (links, rechts))
    if links is None or rechts is None:
        finish()
        return
    info("Leiste von x=%d bis x=%d" % (links, rechts))
    ein_aus = rechts - 6 - 18                               # letzter Knopf, 36 px breit, 6 px Rand
    einst = ein_aus - 42                                    # davor: Einstellungen (36 px, 6 px Abstand)
    n_fenster = fenster()

    def mit_tipp(a):
        return anders(a[2], ruhe) > 30

    # 1) Zeiger ruht auf Ein/Aus: Tipp nach einer Pause. Ein Gerät für 1) bis 3): Ein- und Ausstecken wäre "leave".
    z = zeiger_pfad((ein_aus, DOCK_Y, 3000), (einst, DOCK_Y, 1500), (max(4, links - 60), DOCK_Y, 1200))
    t_erst, a = warte_auf(bg, mit_tipp, 4.0)                # ab dem Start des Zeigers
    check("Tipp zu Ein/Aus erscheint in der Blase über der Kachel", t_erst is not None, anders(a[2], ruhe))
    check("  erst nach einer Pause (nicht bei jedem Vorbeifahren)", t_erst is not None and t_erst >= 0.6, t_erst)
    b = blase(a[2], ruhe)
    check("  über dem Knopf", b is not None and b[0] <= ein_aus <= b[1], (b, ein_aus))
    check("  die Leiste rückt nicht (gleiche Ränder)", (a[0], a[1]) == (links, rechts), (a[0], a[1], links, rechts))
    check("  kein eigenes Fenster (kein Tooltip von cog)", fenster() == n_fenster, (fenster(), n_fenster))
    check("  Ein/Aus zeigt Hover", anders(a[3], knopf_ruhe, 8) > 20, anders(a[3], knopf_ruhe, 8))
    screenshot("tipps-1-ein-aus")
    tipp_ein_aus = a[2]
    angekommen(z)                                           # Ein/Aus

    # 2) zum nächsten Element: sofort sein Tipp
    angekommen(z)                                           # Einstellungen
    t_wechsel, a = warte_auf(bg, lambda x: mit_tipp(x) and anders(x[2], tipp_ein_aus) > 30, 4.0)
    check("Zeiger auf Einstellungen: dessen Tipp", t_wechsel is not None, anders(a[2], tipp_ein_aus))
    check("  ohne Pause, auch über die Lücke zwischen den Knöpfen", t_wechsel is not None and t_wechsel <= 0.3,
          (t_wechsel, t_erst))
    b = blase(a[2], ruhe)
    check("  über dem Knopf", b is not None and b[0] <= einst <= b[1], (b, einst))
    screenshot("tipps-2-einstellungen")

    # 3) leere Stelle der Leiste: Tipp weg, der Raum zeigt wieder die Kachel (die Leiste liegt wieder darunter)
    angekommen(z)
    t, a = warte_auf(bg, lambda x: anders(x[2], ruhe) <= 5, 3.0)
    check("über einer leeren Stelle der Leiste ist der Tipp weg, darüber wieder die Kachel", t is not None,
          anders(a[2], ruhe))
    z.wait()

    # 4) Zeiger verlässt die Leiste (über die Kachel): unser cog meldet es WebKit (Patch 0004), Tipp und Hover sofort weg
    z = zeiger_pfad((ein_aus, DOCK_Y, 1500), (640, 200, 500))
    angekommen(z)
    t, a = warte_auf(bg, mit_tipp, 4.0)
    check("Tipp wieder da", t is not None)
    t_weg = angekommen(z)
    t, a = warte_auf(bg, lambda x: anders(x[2], ruhe) <= 5 and anders(x[3], knopf_ruhe, 8) <= 5, 9.0)
    dauer = time.monotonic() - t_weg
    z.wait()
    check("Zeiger verlässt die Leiste: Tipp und Hover sofort weg", t is not None and dauer <= 1.0,
          (round(dauer, 2), anders(a[2], ruhe), anders(a[3], knopf_ruhe, 8)))

    # 5) Tastatur: Super+Enter, Tab -> Tipp sofort
    tasten("-M", "logo", "-k", "Return", "-m", "logo")
    time.sleep(0.5)
    t = None
    for _ in range(3):
        tasten("-k", "Tab")
        t, a = warte_auf(bg, mit_tipp, 1.0)
        if t is not None:
            break
    check("mit der Tastatur (Super+Enter, Tab): Tipp zum Element mit Fokus", t is not None, anders(a[2], ruhe))
    time.sleep(0.4)                       # die Blase blendet 0,14 s lang ein: Vergleichsbild erst danach
    tipp_tastatur = aufnahme(bg)[2]
    screenshot("tipps-3-tastatur")
    time.sleep(4.5)
    a = aufnahme(bg)
    check("  er bleibt, solange das Element den Fokus hat (keine Ruhezeit)", anders(a[2], tipp_tastatur) <= 5,
          anders(a[2], tipp_tastatur))
    zeiger_halten(max(4, links - 60), DOCK_Y, 600).wait()
    t, a = warte_auf(bg, lambda x: anders(x[2], ruhe) <= 5, 3.0)
    check("  Zeiger auf eine leere Stelle: Tipp weg", t is not None, anders(a[2], ruhe))
    info("Zeiten: erster Tipp %.2f s (ab Start des Zeigers), Wechsel %.2f s (ab Ankunft)" % (t_erst or -1,
                                                                                     t_wechsel or -1))
    restart_service()
    finish()


if __name__ == "__main__":
    main()
