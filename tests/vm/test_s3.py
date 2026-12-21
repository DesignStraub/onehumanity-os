#!/usr/bin/env python3
"""S3 (Stromsparen): unsichtbare Web-Kacheln nach 30 s einfrieren, vor dem Zeigen auftauen. Als root in der VM (dev).

- Stromsparen aus: auch nach mehr als 30 s auf Desktop 1 wird nichts eingefroren, ebenso mit „Automatisch“ (wirkt
  seit PLAN.md 3zj nur im Akkubetrieb, die VM hat keinen). Stromsparen an: Kacheln, die schon so lange unsichtbar
  sind, frieren gleich ein; die sichtbare nie
- Zähler-Seite mit Eingabe: Zurück auf Desktop 1 ist sie sofort aufgetaut, läuft ohne Neuladen weiter, Stand und
  Eingabe sind erhalten, das Fenster liegt gleich richtig
- Wieder unsichtbar: nach 20 s läuft sie noch, nach 30 s ist die cgroup eingefroren (cgroup.events frozen 1) und der
  Zähler steht
- Stromsparen aus, während sie eingefroren ist: taut auf; wieder an: gleich wieder eingefroren
- Eine eingefrorene Kachel schließen: cgroup, Profil und alle Prozesse sind schnell weg
- S3b, Stand ohne Ton-Pakete: Eine Seite bekommt das Mikrofon nicht (getUserMedia scheitert), und cog läuft mit
  --set-permissions=none (lehnt jede Berechtigung ab, auch wenn später ein Aufnahmegerät da ist). Die Ausnahme
  „Kachel mit Ton wird nicht eingefroren“ prüft die VM erst mit Ton (PLAN 3f, Frage 5); bis dahin Unit-Tests.
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, SERVICE, STATE_DIR, TEST, check, ctl, finish, info, reports, restart_service,  # noqa: E402
                 screenshot, sh, start_probe_server, tasten, tiles, wait_painted, wait_tile_rect, wait_until)

HALF_L = (12, 12, 622, 724)
WARTEZEIT = 30


def json_datei(name):
    try:
        with open(os.path.join(STATE_DIR, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def dienst_dir():
    return "/sys/fs/cgroup" + sh(["systemctl", "show", "-p", "ControlGroup", "--value", SERVICE])[1].strip()


def gruppe(tid):
    g = glob.glob(os.path.join(dienst_dir(), "web", "tile-%s.*" % tid))
    return g[0] if len(g) == 1 else None


def gefroren(tid):
    """cgroup.events: frozen 1, sobald alle Prozesse der Kachel stehen. None ohne cgroup."""
    g = gruppe(tid)
    try:
        with open(os.path.join(g, "cgroup.events")) as f:
            return dict(z.split() for z in f if z.strip()).get("frozen") == "1"
    except (OSError, TypeError):
        return None


def oeffnen(url):
    rc, out = ctl("open", url)
    return out.get("id") if rc == 0 and isinstance(out, dict) else None


def zaehler(lade=None):
    """Berichte der Zähler-Seite (eines Ladens)."""
    return [r for r in reports() if r.get("seite") == "zaehler" and (lade is None or r.get("lade") == lade)]


def journal_seit(t):
    return sh(["journalctl", "-u", SERVICE, "-o", "cat", "--since", "@%d" % int(t)])[1]


def stromsparen(modus):
    rc, out = ctl("befehl", "stromsparen.setzen", modus)
    return rc == 0 and out["ergebnis"]["wirksam"]


def ablauf():
    t_start = time.time() - 1
    check("Stromsparen aus: wirkt nicht", stromsparen("aus") is False)

    # --- Zähler-Seite mit Eingabe, dann zwei Kacheln: Desktop 2 sichtbar ---------------------------------------
    z = oeffnen(TEST + "/zaehler.html")
    check("Zähler-Seite geöffnet", z, z)
    erste = wait_until(lambda: zaehler(), 30)
    lade = erste[-1]["lade"] if erste else None
    check("Zähler-Seite meldet sich", bool(lade), erste)
    tasten("hallo")
    check("Eingabe „hallo“ in der Seite", wait_until(lambda: any(r.get("eingabe") == "hallo"
                                                                for r in zaehler(lade)), 10), zaehler(lade)[-1:])
    a = oeffnen(TEST + "/A.html")
    b = oeffnen(TEST + "/B.html")
    # Seit 21.12. (PLAN.md 3zj) wächst die Ansicht mit jedem Fenster: drei in Spalten, B in der Mitte. Zwei Desktops
    # gibt es, wenn man selbst kleiner wählt: B ans Ende, dann Hälften: [Zähler A] [B], B aktiv
    ctl("move", "next", b)
    ctl("layout", "halves")
    check("Desktop 2 mit B sichtbar, Zähler und A auf Desktop 1", a and b and wait_until(
        lambda: tiles()[b]["slot"] == 0 and gruppe(b) and gruppe(a), 20), tiles())
    unsichtbar_seit = time.time()

    # --- Stromsparen wirkt nicht: nichts einfrieren -------------------------------------------------------------
    time.sleep(WARTEZEIT + 3)
    check("ohne Stromsparen nach %d s nichts eingefroren" % (WARTEZEIT + 3),
          gefroren(z) is False and gefroren(a) is False and gefroren(b) is False, (gefroren(z), gefroren(a)))

    # --- Stromsparen automatisch: in der VM ohne Akku seit 3zj ohne Wirkung (Standard: alle laufen frei) --------
    check("Stromsparen automatisch: wirkt in der VM nicht (3zj)", stromsparen("automatisch") is False)
    time.sleep(6)                                    # länger als ein Takt ohne Stromsparen (5 s)
    check("automatisch: nach %d s unsichtbar weiter nichts eingefroren" % (time.time() - unsichtbar_seit),
          gefroren(z) is False and gefroren(a) is False, (gefroren(z), gefroren(a)))

    # --- Stromsparen an: was schon lange unsichtbar ist, friert gleich ein ---------------------------------------
    check("Stromsparen an: wirkt", stromsparen("an") is True)
    t_an = time.time()
    beide = wait_until(lambda: gefroren(z) and gefroren(a), 10)
    check("Zähler und A (seit %d s unsichtbar) nach %.1f s eingefroren" % (time.time() - unsichtbar_seit,
                                                                            time.time() - t_an), beide,
          (gefroren(z), gefroren(a)))
    check("die sichtbare Kachel B nicht", gefroren(b) is False)
    j = journal_seit(t_start)
    check("Journal: Einfrieren an, tile-%s eingefroren" % z,
          "Einfrieren unsichtbarer Kacheln: an" in j and "tile-%s eingefroren" % z in j, j[-400:])
    n_vorher = len(zaehler(lade))
    time.sleep(4)
    check("eingefroren: keine Meldung der Zähler-Seite mehr (4 s)", len(zaehler(lade)) <= n_vorher + 1,
          zaehler(lade)[n_vorher:])                     # eine Meldung kann beim Einfrieren noch unterwegs sein
    letzter = zaehler(lade)[-1]

    # --- Zurück auf Desktop 1: sofort aufgetaut, läuft weiter ----------------------------------------------------
    t_zurueck = time.time()
    ctl("focus", z)
    check("Desktop 1 gewählt: Zähler sofort aufgetaut (cgroup.events frozen 0)", gefroren(z) is False, gefroren(z))
    lage = wait_tile_rect(z, HALF_L, 5)
    check("Fenster gleich am richtigen Platz (%.1f s)" % (time.time() - t_zurueck), lage)
    weiter = wait_until(lambda: len(zaehler(lade)) > n_vorher, 5)
    neu = zaehler(lade)[n_vorher:]
    check("Zähler läuft weiter, ohne neu zu laden (dieselbe Ladekennung)", weiter and not [
        r for r in zaehler() if r["lade"] != lade], (len(neu), sorted(set(r["lade"] for r in zaehler()))))
    check("Stand erhalten: weiter ab %s" % letzter["n"], neu and int(neu[0]["n"]) >= int(letzter["n"]),
          (letzter["n"], [r["n"] for r in neu[:3]]))
    check("Eingabe erhalten („hallo“)", neu and neu[-1].get("eingabe") == "hallo", neu[-1:])
    check("A (auch Desktop 1) ebenfalls aufgetaut", gefroren(a) is False)
    check("Inhalt gezeichnet", wait_painted(), "")
    screenshot("s3-1-aufgetaut")
    check("Journal: tile-%s aufgetaut (sichtbar)" % z, "tile-%s aufgetaut (sichtbar)" % z in journal_seit(t_zurueck))

    # --- Wieder unsichtbar: nach 20 s läuft sie noch, nach 30 s eingefroren --------------------------------------
    # Absichtlich gleich wieder weg: Desktop 1 war oft kürzer sichtbar als ein Takt (1 s). Die Wartezeit muss trotzdem
    # neu beginnen (VM-Befund 6.12.: ohne den Zeitpunkt vom Kern fror der Takt die Kachel sofort wieder ein).
    ctl("focus", b)
    weg = time.time()
    time.sleep(20)
    n20 = len(zaehler(lade))
    time.sleep(2)
    check("nach 20 s unsichtbar: noch nicht eingefroren, der Zähler meldet sich weiter",
          gefroren(z) is False and len(zaehler(lade)) > n20, (gefroren(z), n20, len(zaehler(lade))))
    eingefroren = wait_until(lambda: gefroren(z), 20, step=0.2)
    dauer = time.time() - weg
    check("nach %.1f s eingefroren (Regel: 30 s, Takt 1 s)" % dauer,
          eingefroren and WARTEZEIT - 0.5 <= dauer <= WARTEZEIT + 4, dauer)
    n_frost = len(zaehler(lade))
    time.sleep(3)
    check("der Zähler steht", len(zaehler(lade)) <= n_frost + 1, (n_frost, len(zaehler(lade))))

    # --- Stromsparen aus: auftauen; wieder an: gleich wieder einfrieren -------------------------------------------
    stromsparen("aus")
    t_aus = time.time()
    auf = wait_until(lambda: gefroren(z) is False, 4, step=0.1)
    check("Stromsparen aus: aufgetaut nach %.1f s" % (time.time() - t_aus), auf)
    check("Journal: aufgetaut (Stromsparen wirkt nicht mehr)",
          wait_until(lambda: "tile-%s aufgetaut (Stromsparen wirkt nicht mehr)" % z in journal_seit(t_aus), 3))
    stromsparen("an")
    t_an = time.time()
    wieder = wait_until(lambda: gefroren(z), 8, step=0.2)
    check("wieder an: gleich wieder eingefroren (nach %.1f s)" % (time.time() - t_an), wieder)

    # --- Eine eingefrorene Kachel schließen ------------------------------------------------------------------------
    g = gruppe(z)
    alt = [int(p) for p in open(os.path.join(g, "cgroup.procs")).read().split()]
    profil = os.path.join(RT, "profiles", "tile-%s" % z)
    t_zu = time.time()
    ctl("close", z)
    zu = wait_until(lambda: not os.path.exists(g), 15, step=0.1)
    check("eingefrorene Kachel geschlossen: cgroup nach %.1f s weg" % (time.time() - t_zu), zu, g)
    check("… Profil weg", wait_until(lambda: not os.path.exists(profil), 5), profil)
    check("… kein Prozess übrig", not [p for p in alt if os.path.exists("/proc/%d" % p)],
          [p for p in alt if os.path.exists("/proc/%d" % p)])
    info("Schließen dauerte %.1f s" % (time.time() - t_zu))


def ton_und_berechtigungen():
    """S3b: Was eine Seite heute mit Ton und Mikrofon erreicht (ohne Ton-Pakete)."""
    t = oeffnen(TEST + "/ton.html")
    check("Ton-Seite geöffnet", t, t)
    r = wait_until(lambda: [x for x in reports() if x.get("seite") == "ton" and x.get("gum") != "ungeprüft"], 20)
    letzter = r[-1] if r else {}
    check("Mikrofon: getUserMedia scheitert (%s)" % letzter.get("gum"),
          str(letzter.get("gum", "")).startswith("abgelehnt:"), letzter)
    cogs = []
    for pid in [int(p) for p in open(os.path.join(gruppe(t), "cgroup.procs")).read().split()]:
        try:
            with open("/proc/%d/comm" % pid) as f:
                if f.read().strip() != "cog":
                    continue
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                cogs.append(f.read().split(b"\0"))
        except OSError:
            pass
    check("cog der Kachel lehnt jede Berechtigung ab (--set-permissions=none)",
          len(cogs) == 1 and b"--set-permissions=none" in cogs[0], cogs)
    info("AudioContext der Ton-Seite: %s (ohne gstreamer1.0-plugins-good fehlt autoaudiosink)" % letzter.get("zustand"))
    ctl("close", t)


def main():
    print("S3 – unsichtbare Kacheln einfrieren, vor dem Zeigen auftauen")
    alt = json_datei("einstellungen.json").get("stromsparen")
    restart_service()
    start_probe_server()
    try:
        ablauf()
        ton_und_berechtigungen()
    finally:
        ctl("befehl", "stromsparen.setzen", alt or "automatisch")
        for tid in list(tiles()):
            ctl("close", tid)
    check("aufgeräumt: Stromsparen wie vorher (%s)" % (alt or "automatisch"),
          json_datei("einstellungen.json").get("stromsparen", "automatisch") == (alt or "automatisch"))
    finish()


if __name__ == "__main__":
    main()
