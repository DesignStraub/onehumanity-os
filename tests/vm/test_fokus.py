#!/usr/bin/env python3
"""Tastaturfokus an WebKit (7.12., PLAN.md 3l; cog-Patch 0007, Paket ab +onehumanity7). Als root in der VM (Profil dev).

Debians cog sagt WebKit nie, welches Fenster die Tastatur hat: Jede Seite hielt sich immer für fokussiert (Schreibmarken
in allen Fenstern zugleich, focus und blur kamen nie, der Fokusrahmen der Leiste blieb stehen). Geprüft:
- Die Kachel mit der Tastatur hat den Fokus (focus, document.hasFocus()), die anderen nicht (blur).
- Neues Fenster, Klick, Super+Enter (Leiste), Esc, Suche, Sperre und Entsperren geben ihn weiter, immer an höchstens
  eine Seite.
- Ohne Fokus bleibt eine Kachel sichtbar und zeichnet weiter.

Fokus gibt es unter Wayland nur mit Tastatur: Ohne Tastatur-Gerät meldet Sway keiner Fläche die Tastatur. Echte Geräte
und die tty1-Sitzung der VM (QEMU usb-kbd) haben eine; die Test-Sitzung (headless, ohne libinput) hat nur die kurzen
virtuellen Tastaturen von wtype. Deshalb hält der Test eine virtuelle Tastatur, solange er läuft (wtype, das nur wartet).
"""
import os
import pwd
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, TEST, _pixels, check, ctl, finish, info, reports, restart_service, screenshot,  # noqa: E402
                 sh, start_probe_server, state, tasten, tiles, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
NAMEN = ("eins", "zwei")


def cog_stufe():
    _rc, v, _e = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity([0-9]+)\Z", v.strip())
    return int(m.group(1)) if m else 0


def meldungen(name):
    """Meldungen der Tasten-Probe dieser Kachel, in der Reihenfolge der Ereignisse (nr)."""
    return sorted((r for r in reports() if r.get("seite") == "tasten" and r.get("name") == name),
                  key=lambda r: int(r.get("nr") or 0))


def fokus(name):
    """Zuletzt gemeldeter Fokus der Seite: True, False oder None (noch nichts gemeldet)."""
    f = None
    for r in meldungen(name):
        if "fokus" in r:
            f = r["fokus"] == "1"
        elif "hat" in r:
            f = r["hat"] == "1"
    return f


def nur(name):
    """Genau diese Seite hat den Fokus, die anderen nicht (name None: keine)."""
    return all(fokus(n) is (n == name) for n in NAMEN)


def stand():
    return {n: fokus(n) for n in NAMEN}


def bereit(name):
    return any(r.get("bereit") for r in meldungen(name))


def tippen(*args):
    tasten(*args)
    time.sleep(0.8)


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.8)


def feld(name):
    for t in tiles().values():
        if "name=" + name in (t.get("url") or "") and t["visible"]:
            return t["rect"]
    return None


def ausschnitt(r):
    """Pixel (RGB) oben in einer Kachel, wo die Probe ihre Zahl zeigt (ohne Rand)."""
    w, _h, raw = _pixels()
    zeilen = []
    for y in range(r["y"] + 10, r["y"] + 200):
        a = (y * w + r["x"] + 10) * 3
        zeilen.append(raw[a:a + (min(r["w"], 500) - 20) * 3])
    return b"".join(zeilen)


def main():
    print("Tastaturfokus an WebKit (cog-Patch 0007)")
    stufe = cog_stufe()
    check("unser cog mit Patch 0007 (+onehumanity7 oder neuer)", stufe >= 7, stufe)
    start_probe_server()
    restart_service()
    ctl("befehl", "layout.setzen", "halves")
    pw = pwd.getpwnam("one")
    tastatur = subprocess.Popen(["/usr/bin/wtype", "-s", "600000"], user=pw.pw_uid, group=pw.pw_gid, extra_groups=[],
                                env={"XDG_RUNTIME_DIR": RT, "WAYLAND_DISPLAY": wayland_display()})
    try:
        ablauf(tastatur)
    finally:
        if tastatur.poll() is None:
            tastatur.terminate()
            tastatur.wait(10)
    finish()


def ablauf(tastatur):
    time.sleep(1.0)

    # --- Neue Fenster ---------------------------------------------------------------------------------------------
    ctl("open", TEST + "/tasten.html?name=eins&zaehler=1")
    check("Kachel eins bereit", wait_until(lambda: bereit("eins"), 15))
    check("neue Kachel hat den Fokus", wait_until(lambda: fokus("eins") is True, 5), stand())
    ctl("open", TEST + "/tasten.html?name=zwei&zaehler=1")
    check("Kachel zwei bereit", wait_until(lambda: bereit("zwei"), 15))
    check("zweite Kachel hat den Fokus, die erste meldet blur", wait_until(lambda: nur("zwei"), 5), stand())
    time.sleep(1.0)
    tippen("x")
    check("Taste und Fokus sind bei derselben Kachel",
          any(r.get("taste") == "x" for r in meldungen("zwei"))
          and not any(r.get("taste") == "x" for r in meldungen("eins")))

    # --- Ohne Fokus: sichtbar, zeichnet weiter ----------------------------------------------------------------------
    r1 = feld("eins")
    check("Kachel eins sichtbar (Daemon)", r1 is not None)
    if r1:
        a = ausschnitt(r1)
        time.sleep(1.0)
        b = ausschnitt(r1)
        check("Kachel ohne Fokus zeichnet weiter (Zähler der Probe läuft)", a != b)
    versteckt = [(n, r.get("sicht")) for n in NAMEN for r in meldungen(n) if r.get("sicht") not in (None, "visible")]
    check("keine Kachel hielt sich für unsichtbar (visibilityState)", not versteckt, versteckt)
    screenshot("fokus-1-zwei")

    # --- Klick, Leiste, Esc -----------------------------------------------------------------------------------------
    if r1:
        klick(r1["x"] + r1["w"] // 2, r1["y"] + r1["h"] // 2)
    check("Klick auf Kachel eins: sie hat den Fokus", wait_until(lambda: nur("eins"), 5), stand())
    tasten("-M", "logo", "-k", "Return", "-m", "logo")
    check("Super+Enter: die Leiste hat die Tastatur, keine Kachel den Fokus", wait_until(lambda: nur(None), 5),
          stand())
    tippen("-k", "Escape")
    check("Esc in der Leiste: Kachel eins hat den Fokus wieder", wait_until(lambda: nur("eins"), 5), stand())

    # --- Suche ------------------------------------------------------------------------------------------------------
    rc, r = ctl("befehl", "suche.oeffnen")
    check("Suche offen", rc == 0 and wait_until(lambda: state().get("suche_offen"), 5), r)
    check("Suche offen: keine Kachel hat den Fokus", wait_until(lambda: nur(None), 5), stand())
    tippen("-k", "Escape")
    check("Esc schließt die Suche", wait_until(lambda: not state().get("suche_offen"), 5))
    check("danach hat Kachel eins den Fokus wieder", wait_until(lambda: nur("eins"), 5), stand())

    # --- Sperre (ohne Passwort) -------------------------------------------------------------------------------------
    rc, r = ctl("befehl", "sperre.sperren")
    try:
        check("gesperrt", rc == 0 and wait_until(lambda: state().get("gesperrt"), 5), r)
        check("gesperrt: keine Kachel hat den Fokus", wait_until(lambda: nur(None), 5), stand())
    finally:
        rc, r = ctl("befehl", "sperre.entsperren")
    check("entsperrt", rc == 0 and wait_until(lambda: not state().get("gesperrt"), 5), r)
    check("nach dem Entsperren hat Kachel eins den Fokus wieder", wait_until(lambda: nur("eins"), 5), stand())

    # --- Ohne Tastatur-Gerät meldet Sway niemandem die Tastatur -----------------------------------------------------
    tastatur.terminate()
    tastatur.wait(10)
    check("ohne Tastatur-Gerät hat keine Seite den Fokus (so meldet es Wayland)", wait_until(lambda: nur(None), 5),
          stand())
    info("Meldungen eins: %s" % [{k: v for k, v in r.items() if k in ("nr", "fokus", "hat", "sicht", "taste")}
                                 for r in meldungen("eins")])


if __name__ == "__main__":
    main()
