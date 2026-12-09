#!/usr/bin/env python3
"""Absturz des Seitenprozesses (9.12., PLAN.md 3m, Befund 3). Als root (Profil dev).

Stirbt der WebKit-Prozess einer Seite (im Gerät meist, weil der Kernel bei Speichermangel den größten Prozess
beendet; hier beendet ihn der Test mit SIGKILL), zeigte cog bisher seine englische Seite „Crash!“ und blieb so stehen.
Geprüft:
- Web-Kachel: Die Kachel bleibt offen. Unser cog (ab +onehumanity14, Patch 0014) zeigt eine eigene Seite „Seite
  beendet“ mit dem Knopf „Neu laden“ (dunkle Fläche im Bild, Zeile im Log); Enter auf dem Knopf lädt die Seite neu
  wie F5 (neuer Seitenprozess, die Testseite ist wieder zu sehen). Dasselbe auf Englisch (nur Bild, zum Ansehen).
  Mit älterem cog nur, dass die Kachel offen bleibt.
- Leiste und Suche: cog endet (--webprocess-failure=exit), der Daemon startet sie neu (neue PID, Leiste wieder da).
- Sperre: cog endet und startet neu; das Gerät bleibt die ganze Zeit gesperrt, kein anderes Fenster wird sichtbar.

Nicht geprüft: echter Speichermangel (der Kernel schickt dasselbe SIGKILL), mehrere Abstürze in Folge.
"""
import os
import re
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, TEST, _pixels, check, cog_pids_mit_url, ctl, finish, info, leisten, restart_service,  # noqa: E402
                 screenshot, sh, shell_pids, sperre_pid, start_probe_server, state, suche_pid, suche_window,
                 tasten, tiles, wait_painted, wait_until, windows)

SEITE = (0x0c, 0x0c, 0x0d)       # Fläche der Absturz-Seite (Patch 0014, wie shell/basis.css)
TESTSEITE = (0xf6, 0xc5, 0x60)   # A.html (probe_server.COLORS)


def cog_nr():
    """Nummer unseres cog-Pakets (+onehumanityN), 0 für Debians cog."""
    _rc, out, _ = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity(\d+)$", out.strip())
    return int(m.group(1)) if m else 0


def eltern():
    """{pid: ppid} aller Prozesse (aus /proc/<pid>/stat)."""
    out = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name, "rb") as f:
                rest = f.read().rsplit(b")", 1)[1].split()
            out[int(name)] = int(rest[1])
        except (OSError, IndexError, ValueError):
            continue
    return out


def name_von(pid):
    try:
        with open("/proc/%d/comm" % pid) as f:
            return f.read().strip()
    except OSError:
        return None


def webprozesse(cog_pid):
    """Die WebKit-Prozesse der Seiten unter cog (über die Sandbox bubblewrap hinweg Nachfahren); meist einer, ein
    vorbereiteter oder zurückgelegter kann dazukommen. Leere Menge, wenn keiner da ist."""
    p = eltern()
    nachfahren, neu = set(), {cog_pid}
    while neu:
        nachfahren |= neu
        neu = {k for k, v in p.items() if v in neu and k not in nachfahren}
    return {k for k in nachfahren if k != cog_pid and name_von(k) == "WPEWebProcess"}


def lebt(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def beenden(pids):
    """SIGKILL an alle pids, wie der Kernel bei Speichermangel. True, wenn mindestens einer lief."""
    getroffen = False
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
            getroffen = True
        except ProcessLookupError:
            pass
    return getroffen


def log_von(key):
    try:
        with open(os.path.join(RT, "logs", key + ".log"), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def farbe_ist(rect, farbe):
    """Hat das Feld rect (x, y, w, h) am rechten Rand, auf halber Höhe, die Farbe farbe? Dort steht weder Text noch
    Knopf, nur die Fläche der Seite."""
    w, _h, raw = _pixels()
    x, y = rect[0] + rect[2] - 6, rect[1] + rect[3] // 2
    i = (y * w + x) * 3
    return all(abs(raw[i + k] - farbe[k]) <= 6 for k in range(3))


def kachel(sprache="de"):
    print("Absturz – Web-Kachel (%s)" % sprache)
    url = TEST + "/A.html"
    rc, t = ctl("open", url)
    check("Kachel geöffnet", rc == 0 and t, t)
    if rc != 0 or not t:
        return
    tid = t["id"]
    pids = wait_until(lambda: cog_pids_mit_url(url), 15)
    check("cog der Kachel läuft", pids and len(pids) == 1, pids)
    if not pids:
        return
    cog = next(iter(pids))
    check("Testseite gezeichnet", wait_painted(timeout=15))
    wp = wait_until(lambda: webprozesse(cog), 10)
    check("Seitenprozess (WPEWebProcess) unter cog gefunden", wp, wp)
    if not wp:
        return
    fenster = next((w for w in windows() if w["pid"] == cog), None)
    check("Fenster der Kachel gefunden, Testseite zu sehen",
          fenster is not None and wait_until(lambda: farbe_ist(fenster["rect"], TESTSEITE), 10), fenster)
    if fenster is None:
        return
    key = "tile-" + tid
    vorher = log_von(key).count("Loaded successfully")
    check("Seitenprozess beendet (SIGKILL)", beenden(wp), wp)
    check("cog läuft weiter, die Kachel bleibt offen",
          not wait_until(lambda: not lebt(cog) or tid not in tiles(), 3) and lebt(cog) and tid in tiles())
    if cog_nr() < 14:
        info("cog %d: zeigt seine Seite „Crash!“ (eigene Seite erst ab +onehumanity14)" % cog_nr())
        time.sleep(1.5)
        screenshot("absturz-kachel-alt")
        ctl("close", tid)
        return
    check("Log: eigene Seite statt „Crash!“ (Patch 0014)",
          wait_until(lambda: "Seite beendet (Grund" in log_von(key), 10), log_von(key)[-600:])
    check("Absturz-Seite gezeichnet (ihre dunkle Fläche statt der Testseite)",
          wait_until(lambda: farbe_ist(fenster["rect"], SEITE), 10))
    check("kein „Crash!“ von cog", "Crash!" not in log_von(key), log_von(key)[-600:])
    time.sleep(0.5)
    screenshot("absturz-kachel" if sprache == "de" else "absturz-kachel-" + sprache)
    check("Kachel hat den Fokus", wait_until(lambda: state()["focused_tile"] == tid, 5), state()["focused_tile"])
    tasten("-k", "Return")                           # der Knopf hat den Fokus
    check("Log: Neu laden (Patch 0014)",
          wait_until(lambda: "Neu laden nach Seite beendet" in log_von(key), 10), log_von(key)[-600:])
    wp2 = wait_until(lambda: webprozesse(cog), 10)
    check("Neu laden: neuer Seitenprozess", wp2 and not (wp2 & wp), (wp, wp2))
    check("Neu laden: Testseite wieder geladen (wie F5)", wait_until(
        lambda: log_von(key).count("Loaded successfully") >= vorher + 2, 10), log_von(key)[-600:])
    check("Neu laden: Testseite wieder zu sehen", wait_until(lambda: farbe_ist(fenster["rect"], TESTSEITE), 10))
    check("Neu laden: dieselbe Adresse", tiles().get(tid, {}).get("url") == url, tiles().get(tid))
    if sprache == "de":
        screenshot("absturz-kachel-neu")
    ctl("close", tid)
    wait_until(lambda: tid not in tiles(), 10)


def leiste_und_suche():
    print("Absturz – Leiste und Suche starten neu")
    alt = shell_pids()
    check("Leiste läuft", len(alt) == 1, alt)
    if len(alt) == 1:
        wp = wait_until(lambda: webprozesse(alt[0]), 10)
        check("Seitenprozess der Leiste gefunden", wp, wp)
        if wp:
            beenden(wp)
            check("Leiste: cog endet", wait_until(lambda: not lebt(alt[0]), 10))
            neu = wait_until(lambda: [p for p in shell_pids() if p != alt[0]], 15)
            check("Leiste: neu gestartet (neue PID)", neu, neu)
            check("Leiste: wieder da", wait_until(lambda: [l for l in leisten() if l["pid"] in (neu or [])], 15),
                  leisten())
    alt = suche_pid()
    check("Suche läuft", alt, alt)
    if alt:
        wp = wait_until(lambda: webprozesse(alt), 10)
        check("Seitenprozess der Suche gefunden", wp, wp)
        if wp:
            beenden(wp)
            check("Suche: cog endet", wait_until(lambda: not lebt(alt), 10))
            check("Suche: neu gestartet (neue PID, Fenster versteckt bereit)",
                  wait_until(lambda: suche_pid() not in (None, alt) and (suche_window() or {}).get("scratch"), 15),
                  (suche_pid(), suche_window()))


def sperre():
    print("Absturz – Sperre startet neu und bleibt zu")
    rc, t = ctl("open", TEST + "/B.html")
    check("Kachel geöffnet", rc == 0 and t, t)
    ctl("befehl", "sperre.sperren")
    check("gesperrt", wait_until(lambda: state().get("gesperrt"), 5))
    alt = sperre_pid()
    wp = wait_until(lambda: webprozesse(alt), 10) if alt else None
    check("Seitenprozess der Sperre gefunden", wp, (alt, wp))
    if not wp:
        return
    beenden(wp)
    sichtbar, ende = set(), time.monotonic() + 6
    while time.monotonic() < ende:                   # während des Neustarts: nur die Sperre, sonst nichts
        sichtbar |= {w["pid"] for w in windows() if not w["scratch"]}
        if not state().get("gesperrt"):
            break
        time.sleep(0.1)
    neu = sperre_pid()
    check("Sperre: cog endet und startet neu (neue PID)", neu not in (None, alt) and not lebt(alt), (alt, neu))
    check("Sperre: die ganze Zeit gesperrt", state().get("gesperrt"))
    check("Sperre: kein anderes Fenster sichtbar geworden", sichtbar <= {alt, neu}, sichtbar)
    time.sleep(1.0)                                  # die Seite nimmt Tasten erst 0,8 s nach dem Start an
    screenshot("absturz-sperre")
    tasten("a")                                      # ohne Passwort (Profil dev) entsperrt eine Taste
    check("Sperre: neue Seite entsperrt mit einer Taste", wait_until(lambda: not state().get("gesperrt"), 5))
    if t:
        ctl("close", t["id"])


def main():
    restart_service()
    start_probe_server()
    info("cog +onehumanity%d" % cog_nr())
    try:
        kachel()
        if cog_nr() >= 14:
            rc, r = ctl("befehl", "sprache.setzen", "sprache=en")
            check("Sprache Englisch", rc == 0, r)
            kachel("en")
            rc, r = ctl("befehl", "sprache.setzen", "sprache=de")
            check("Sprache wieder Deutsch", rc == 0, r)
        leiste_und_suche()
        sperre()
    finally:
        for tid in list(tiles()):
            ctl("close", tid)
        ctl("befehl", "sprache.setzen", "sprache=de")
    finish()


if __name__ == "__main__":
    main()
