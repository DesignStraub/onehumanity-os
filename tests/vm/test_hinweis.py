#!/usr/bin/env python3
"""Updater U6b Teil 2 (PLAN.md 3g): Hinweis „Was ist neu?“. Als root in der VM (Profil dev).

Fällig machen wie nach einem Update: inbox.json mit älterer OS-Version, dann den Daemon neu starten (die Zähler-Seite
vom Testserver kommt wieder). Geprüft von außen (Sway-Baum, Journal, inbox.json, Testserver):
- Der Hinweis erscheint frühestens 10 s nach dem Start, unten mittig über der Leiste (Screenshot u6b-4-hinweis).
  Sway gibt ihm keinen Fokus: Die Zähler-Seite behält ihn, Tippen kommt dort an, während er zu sehen ist.
  Nach 8 s ist er weg; inbox.json merkt sich die Version.
- Nach einem weiteren Neustart: kein Hinweis mehr (einmal je Version).
- Klick auf den Hinweis (über dem freien Feld rechts, also über der Eingabe-Region der Ebene): Die Inbox öffnet sich,
  der Hinweis geht weg. Geklickt wird erst, wenn die Karte zu sehen ist: Sway zeigt das Fenster schon 0,2 s nach dem
  Start von cog, die Karte bleibt durchsichtig, bis das Skript der Seite läuft (Befund 8.12.).
- Ton in einer Kachel: aplay spielt Stille im cgroup der Zähler-Seite (wie ein Tab mit Ton; die Erkennung liest
  /proc/asound). Der Hinweis wartet (Journal) und erscheint erst, wenn der Ton aus ist.
Aufräumen (immer): aplay beendet, Kacheln zu, inbox.json wie vorher, Daemon neu gestartet.
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (PORT, STATE_DIR, TEST, _pixels, check, ctl, finish, info, restart_service, screenshot,  # noqa: E402
                 sh, start_probe_server, state, stop_service, tasten, tiles, wait_until, windows)
from test_klick import klick  # noqa: E402
from test_s3 import gruppe, journal_seit, oeffnen, zaehler  # noqa: E402
from test_u3 import aktuell  # noqa: E402
from test_u6b import INBOX, inbox_zu, lies_json, schreibe_inbox  # noqa: E402

BREITE, HOEHE, ABSTAND, LEISTE = 400, 72, 4, 52
ERWARTET = ((1280 - BREITE) // 2, 800 - LEISTE - ABSTAND - HOEHE, BREITE, HOEHE)
MERKMAL = b"127.0.0.1:%d/hinweis#token=" % PORT


def cmdline(pid):
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            return f.read()
    except (OSError, TypeError):
        return b""


def hinweis_fenster():
    return [w for w in windows() if MERKMAL in cmdline(w["pid"]) and not w["scratch"]]


def karte_zu_sehen(win, x, y):
    """Ist die Karte an (x, y) eingeblendet? Der Punkt liegt über dem schwarzen freien Feld: ohne Karte schwarz (das
    Fenster ist durchsichtig), mit ihr grau (28, 28, 30 bei 96 %). Erst dann nimmt sie Klicks an – vorher lädt die Seite
    noch, und ein Mensch sieht nichts, was er anklicken könnte."""
    w, _h, raw = _pixels(win["output"])
    i = (y * w + x - (1280 if win["output"] == "HEADLESS-2" else 0)) * 3
    return min(raw[i:i + 3]) >= 20


def fokus_cmdline():
    f = [w for w in windows() if w.get("focused")]
    return cmdline(f[0]["pid"]) if f else b""


def zaehler_kachel():
    k = [tid for tid, t in tiles().items() if "/zaehler.html" in (t.get("url") or "")]
    return k[0] if k else None


def faellig_neu_starten(debian):
    """inbox.json wie nach einem Update (ältere OS-Version, Hinweis nie gezeigt), Daemon neu, Zähler-Seite zurück.
    -> (Startzeit, Kachel-ID, Ladekennung)"""
    schreibe_inbox({"nachrichten": [], "os_version": "0.0.0", "debian_version": debian})
    t0 = time.time()
    restart_service(keep_state=True)
    z = wait_until(zaehler_kachel, 20)
    neu = wait_until(lambda: [r for r in zaehler() if float(r.get("t") or 0) / 1000.0 > t0], 30)
    return t0, z, (neu[-1]["lade"] if neu else None)


def main():
    print("U6b – Hinweis „Was ist neu?“")
    pruefen()
    finish()


def pruefen():
    v = (aktuell() or "/").split("/")[-1]
    with open("/etc/debian_version") as f:
        debian = f.read().strip()
    vorher = open(INBOX, "rb").read() if os.path.exists(INBOX) else None
    start_probe_server()
    aplay = None
    try:
        inbox_zu()
        restart_service()
        z = oeffnen(TEST + "/zaehler.html")
        check("Zähler-Seite offen (Version %s)" % v, z and wait_until(lambda: zaehler(), 30), z)

        # --- Fällig: erscheint einmal, ohne Fokus, 8 s -------------------------------------------------------------
        t0, z, lade = faellig_neu_starten(debian)
        check("nach dem Neustart: Zähler-Seite wieder da", bool(z and lade), (z, lade))
        if z:
            ctl("focus", z)
        hw = wait_until(hinweis_fenster, 40, step=0.1)
        t_da = time.time()
        rect = hw[0]["rect"] if hw else None
        ausgabe = hw[0]["output"] if hw else None
        lokal = (rect[0] - (1280 if ausgabe == "HEADLESS-2" else 0),) + tuple(rect[1:]) if rect else None
        check("Hinweis erscheint %.1f s nach dem Neustart (frühestens 10 s nach der Leiste), unten mittig über der "
              "Leiste %s auf %s, der Ausgabe der Kachel" % (t_da - t0, ERWARTET, ausgabe),
              bool(hw) and lokal == ERWARTET and t_da - t0 >= 10 and ausgabe == (tiles().get(z) or {}).get("output"),
              (hw, tiles().get(z)))
        time.sleep(0.6)                                   # Karte blendet ein
        screenshot("u6b-4-hinweis", output=ausgabe or "HEADLESS-1")
        check("Sway gibt ihm keinen Fokus: die Zähler-Seite hat ihn", b"/zaehler.html" in fokus_cmdline(),
              fokus_cmdline()[:120])
        # Er liegt trotzdem über ihr (er überdeckt ihren unteren Rand): in Sways Baum kommt er später (6.12.)
        sichtbar = [w for w in windows() if not w["scratch"]]
        ids = [w["id"] for w in sichtbar]
        zw = [w["id"] for w in sichtbar if b"/zaehler.html" in cmdline(w["pid"])]
        check("  und liegt über ihr", bool(hw and zw) and hw[0]["id"] in ids and
              ids.index(hw[0]["id"]) > ids.index(zw[0]), (ids, zw))
        tasten("neu")
        getippt = wait_until(lambda: any(r.get("eingabe") == "neu" for r in zaehler(lade)), 5, step=0.2)
        check("Tippen kommt in der Seite an, während der Hinweis zu sehen ist",
              getippt and bool(hinweis_fenster()), zaehler(lade)[-1:])
        weg = wait_until(lambda: not hinweis_fenster(), 15, step=0.1)
        dauer = time.time() - t_da
        check("nach %.1f s wieder weg (8 s)" % dauer, weg and 7.0 <= dauer <= 10.0, dauer)
        z_json = lies_json(INBOX)
        check("inbox.json merkt sich Version %s" % v, z_json.get("hinweis_gezeigt") == v, z_json)
        j = journal_seit(t0)
        check("Journal: einmal gestartet, gezeigt, ausgeblendet",
              j.count("Hinweis „Was ist neu?“ für %s gestartet" % v) == 1 and "Hinweis „Was ist neu?“ gezeigt" in j
              and "Hinweis „Was ist neu?“ ausgeblendet" in j, j[-600:])

        # --- Einmal je Version ------------------------------------------------------------------------------------
        t1 = time.time()
        restart_service(keep_state=True)
        nie = not wait_until(hinweis_fenster, 25, step=0.5)
        check("nach einem weiteren Neustart: kein Hinweis (25 s gewartet)",
              nie and "Hinweis „Was ist neu?“ für" not in journal_seit(t1), journal_seit(t1)[-400:])

        # --- Klick öffnet die Inbox -------------------------------------------------------------------------------
        t2, z, lade = faellig_neu_starten(debian)
        hw = wait_until(hinweis_fenster, 40, step=0.1)
        check("wieder fällig: Hinweis da", bool(hw), hw)
        if hw:
            x, y, w, h = hw[0]["rect"]
            kx, ky = x + w - 60, y + h // 2               # rechts: über dem freien Feld (Plus der Ebene)
            # Befund 8.12.: Ein Klick 0,25 s nach dem Erscheinen des Fensters ging verloren (Karte wohl noch nicht da)
            t_fenster = time.time()
            zu_sehen = wait_until(lambda: karte_zu_sehen(hw[0], kx, ky), 5, step=0.1)
            check("Karte eingeblendet (%.1f s nach dem Fenster), dann geklickt" % (time.time() - t_fenster),
                  bool(zu_sehen), hw[0])
            klick(kx, ky)
            inbox = wait_until(lambda: [t for t in tiles().values() if t.get("art") == "inbox"], 10)
            check("Klick auf den Hinweis: Inbox offen, Hinweis weg", bool(inbox) and not hinweis_fenster(),
                  (inbox, hinweis_fenster()))
            check("… und die Ebene hat den Klick nicht genommen (keine Suche über dem Plus)",
                  not (state() or {}).get("suche_offen"), (state() or {}).get("suche_offen"))
        inbox_zu()

        # --- Ton in einer Kachel: wartet ------------------------------------------------------------------------
        t3, z, lade = faellig_neu_starten(debian)
        g = wait_until(lambda: gruppe(z), 10) if z else None
        check("cgroup der Zähler-Seite: %s" % g, bool(g), z)
        if not g:
            return
        aplay = subprocess.Popen(["aplay", "-q", "-D", "plughw:0,0", "-f", "cd", "-t", "raw", "/dev/zero"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        with open(os.path.join(g, "cgroup.procs"), "w") as f:
            f.write(str(aplay.pid))
        with open("/proc/%d/cgroup" % aplay.pid) as f:
            cg = f.read()
        status = sh(["sh", "-c", "grep -h owner_pid /proc/asound/card*/pcm*p/sub*/status"])[1]
        check("aplay spielt im cgroup der Kachel (owner_pid in /proc/asound)",
              aplay.poll() is None and os.path.basename(g) in cg and str(aplay.pid) in status, (cg, status))
        nicht = not wait_until(hinweis_fenster, 25, step=0.5)
        check("solange Ton läuft: kein Hinweis (25 s), Journal „wartet: Ton, Mikrofon oder Kamera“",
              nicht and "wartet: Ton, Mikrofon oder Kamera" in journal_seit(t3), journal_seit(t3)[-500:])
        aplay.terminate()
        aplay.wait(5)
        aplay = None
        t_aus = time.time()
        hw = wait_until(hinweis_fenster, 20, step=0.2)
        check("Ton aus: Hinweis erscheint nach %.1f s" % (time.time() - t_aus), bool(hw), hw)
        check("… und geht wieder", wait_until(lambda: not hinweis_fenster(), 15, step=0.2))
        check("inbox.json merkt sich die Version", lies_json(INBOX).get("hinweis_gezeigt") == v, lies_json(INBOX))
    finally:
        if aplay is not None and aplay.poll() is None:
            aplay.kill()
        inbox_zu()
        for tid in list(tiles()):
            ctl("close", tid)
        stop_service()                                    # erst anhalten: der Daemon schreibt inbox.json nicht mehr
        if vorher is None:
            if os.path.lexists(INBOX):
                os.unlink(INBOX)
        else:
            with open(INBOX, "wb") as f:
                f.write(vorher)
            st = os.stat(STATE_DIR)
            os.chown(INBOX, st.st_uid, st.st_gid)
            os.chmod(INBOX, 0o600)
        restart_service()
    jetzt = open(INBOX, "rb").read() if os.path.exists(INBOX) else None
    info("aufgeräumt: inbox.json %s" % ("wie vorher" if jetzt == vorher else "neu angelegt"))


if __name__ == "__main__":
    main()
