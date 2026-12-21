#!/usr/bin/env python3
"""S4 (Stromsparen): Kacheln ohne Fokus drosseln (cpu.max), die Kachel mit Fokus nie. Als root in der VM (dev).

- Zwei Kacheln nebeneinander: links eine Dauer-Animation (last.html) ohne Fokus, rechts die Zähler-Seite mit Fokus
- CPU-Messung (cpu.stat der Kachel-cgroup, je 10 s): ohne Stromsparen („Aus“; „Automatisch“ wirkt seit PLAN.md 3zj
  in der VM ebenso nicht), dann mit „An“: gedrosselt erst nach der Ladefrist (30 s nach dem Start der Kachel, 3zj).
  Ohne Fokus höchstens ein Viertel eines Kerns; die Animation läuft weiter, nur mit weniger Bildern
- Fokus auf die Animation: Ihre Grenze fällt sofort, die Zähler-Seite wird gedrosselt und läuft trotzdem normal weiter
  (Meldung jede Sekunde, Zähler alle 250 ms)
- Stromsparen aus: keine Grenze mehr. Daemon, Leiste und System-Kacheln (cgroup kern) haben nie eine
- Messwerte: artifacts/s4-cpu.json (für docs/webview.md)
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (ARTIFACTS, SERVICE, STATE_DIR, TEST, check, ctl, finish, info, reports,  # noqa: E402
                 restart_service, screenshot, sh, start_probe_server, tiles, wait_painted, wait_until)

DROSSEL = "25000 100000"
FREI = "max 100000"
MESSZEIT = 10.0
LADEFRIST = 30         # einfrieren.LADEFRIST: so lange nach dem Start nie drosseln (3zj)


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


def cpu_max(tid):
    try:
        with open(os.path.join(gruppe(tid), "cpu.max")) as f:
            return f.read().strip()
    except (OSError, TypeError):
        return None


def cpu_stat(pfad):
    with open(os.path.join(pfad, "cpu.stat")) as f:
        return dict((k, int(v)) for k, v in (z.split() for z in f if z.strip()))


def oeffnen(url):
    rc, out = ctl("open", url)
    return out.get("id") if rc == 0 and isinstance(out, dict) else None


def berichte(seite):
    return [r for r in reports() if r.get("seite") == seite]


def messen(tid, dauer=MESSZEIT):
    """CPU der ganzen Kachel (alle Prozesse) über dauer Sekunden, in Prozent eines Kerns, dazu Bilder je Sekunde."""
    g = gruppe(tid)
    a, t0, b0 = cpu_stat(g), time.monotonic(), berichte("last")
    time.sleep(dauer)
    b, t1, b1 = cpu_stat(g), time.monotonic(), berichte("last")
    wand = (t1 - t0) * 1e6
    bilder = None
    if b0 and b1 and b1[-1]["lade"] == b0[-1]["lade"]:
        dt = (int(b1[-1]["t"]) - int(b0[-1]["t"])) / 1000.0
        bilder = round((int(b1[-1]["bilder"]) - int(b0[-1]["bilder"])) / dt, 1) if dt > 0 else None
    return {"cpu_prozent": round(100.0 * (b["usage_usec"] - a["usage_usec"]) / wand, 1),
            "gedrosselt_perioden": b.get("nr_throttled", 0) - a.get("nr_throttled", 0),
            "bilder_je_s": bilder}


def stromsparen(modus):
    rc, out = ctl("befehl", "stromsparen.setzen", modus)
    return rc == 0 and out["ergebnis"]["wirksam"]


def journal_seit(t):
    return sh(["journalctl", "-u", SERVICE, "-o", "cat", "--since", "@%d" % int(t)])[1]


def ablauf():
    t_start = time.time() - 1
    info("VM: %d CPU-Kerne" % os.cpu_count())
    check("Stromsparen aus: wirkt nicht (Messung ohne Grenze)", stromsparen("aus") is False)

    # --- zwei Kacheln nebeneinander: links die Animation, rechts die Zähler-Seite mit Fokus ----------------------
    t_offen = time.time()
    last = oeffnen(TEST + "/last.html")
    zaehler = oeffnen(TEST + "/zaehler.html")
    check("zwei Kacheln offen, die Zähler-Seite hat den Fokus", last and zaehler and wait_until(
        lambda: gruppe(last) and gruppe(zaehler) and tiles()[zaehler]["visible"] and tiles()[last]["visible"]
        and berichte("last") and berichte("zaehler"), 30), tiles())
    ctl("focus", zaehler)
    check("cpu-Regler: cpu.max der Kachel lesbar, ohne Grenze (%s)" % cpu_max(last), cpu_max(last) == FREI)
    time.sleep(2)

    # --- vorher: ohne Stromsparen -------------------------------------------------------------------------------
    vorher = messen(last)
    info("ohne Stromsparen, ohne Fokus: %s" % vorher)
    check("Messung sinnvoll: die Animation braucht ohne Grenze deutlich mehr als ein Viertel eines Kerns (%.0f %%)"
          % vorher["cpu_prozent"], vorher["cpu_prozent"] > 40, vorher)
    check("ohne Stromsparen: nichts gedrosselt", cpu_max(last) == FREI and cpu_max(zaehler) == FREI)

    # --- Stromsparen automatisch: in der VM seit 3zj ohne Wirkung (Standard: alle laufen frei) ------------------
    check("Stromsparen automatisch: wirkt in der VM nicht (3zj)", stromsparen("automatisch") is False)
    time.sleep(6)                                    # länger als ein Takt ohne Stromsparen (5 s)
    check("automatisch: die Animation ohne Fokus bleibt frei", cpu_max(last) == FREI, cpu_max(last))

    # --- nachher: Stromsparen an, gedrosselt erst nach der Ladefrist ---------------------------------------------
    check("Stromsparen an: wirkt", stromsparen("an") is True)
    time.sleep(2)                                    # zwei Takte
    alter = time.time() - t_offen
    if alter < LADEFRIST - 1:
        check("Ladefrist: %.0f s nach dem Öffnen noch nicht gedrosselt (3zj)" % alter, cpu_max(last) == FREI,
              cpu_max(last))
    else:
        info("Ladefrist nicht geprüft: Öffnen dauerte %.0f s" % alter)
    gedrosselt = wait_until(lambda: cpu_max(last) == DROSSEL, LADEFRIST + 10, step=0.1)
    alter = time.time() - t_offen
    check("Animation (ohne Fokus) gedrosselt %.1f s nach dem Öffnen (Ladefrist %d s, Takt bis 5 s)" % (alter, LADEFRIST),
          gedrosselt and LADEFRIST - 1 <= alter <= LADEFRIST + 12, cpu_max(last))
    check("Zähler-Seite (Fokus) nicht gedrosselt", cpu_max(zaehler) == FREI, cpu_max(zaehler))
    time.sleep(1)
    nachher = messen(last)
    info("Stromsparen an, ohne Fokus: %s" % nachher)
    check("gedrosselt: höchstens ein Viertel eines Kerns (%.1f %%)" % nachher["cpu_prozent"],
          nachher["cpu_prozent"] <= 27.0, nachher)
    check("der Kernel hat wirklich gedrosselt (%d Perioden)" % nachher["gedrosselt_perioden"],
          nachher["gedrosselt_perioden"] > 0, nachher)
    check("die Animation läuft weiter (%s Bilder/s)" % nachher["bilder_je_s"], (nachher["bilder_je_s"] or 0) > 1,
          nachher)
    check("Inhalt gezeichnet", wait_painted(), "")
    screenshot("s4-1-gedrosselt")

    # --- Fokus auf die Animation: Grenze sofort weg, die Zähler-Seite gedrosselt ---------------------------------
    ctl("focus", last)
    check("Fokus auf die Animation: Grenze sofort weg (%s)" % cpu_max(last), cpu_max(last) == FREI, cpu_max(last))
    t_f = time.time()
    gedrosselt = wait_until(lambda: cpu_max(zaehler) == DROSSEL, 5, step=0.1)
    check("die Zähler-Seite ist jetzt gedrosselt (nach %.1f s)" % (time.time() - t_f), gedrosselt, cpu_max(zaehler))
    z0 = berichte("zaehler")[-1]
    time.sleep(5)
    z1 = berichte("zaehler")
    neu = [r for r in z1 if int(r["t"]) > int(z0["t"]) and r["lade"] == z0["lade"]]
    schritte = int(neu[-1]["n"]) - int(z0["n"]) if neu else 0
    check("gedrosselte Zähler-Seite läuft normal weiter: %d Meldungen, Zähler +%d in 5 s" % (len(neu), schritte),
          len(neu) >= 4 and schritte >= 16, (len(neu), schritte))
    mit_fokus = messen(last)
    info("Stromsparen an, mit Fokus: %s" % mit_fokus)
    check("mit Fokus wieder ohne Grenze (%.0f %%, vorher %.0f %%)" % (mit_fokus["cpu_prozent"], vorher["cpu_prozent"]),
          mit_fokus["cpu_prozent"] > 40 and mit_fokus["gedrosselt_perioden"] == 0, mit_fokus)

    # --- Stromsparen aus: keine Grenze mehr; kern nie ------------------------------------------------------------
    stromsparen("aus")
    t_aus = time.time()
    frei = wait_until(lambda: cpu_max(zaehler) == FREI, 4, step=0.1)
    check("Stromsparen aus: Grenze weg nach %.1f s" % (time.time() - t_aus), frei, cpu_max(zaehler))
    with open(os.path.join(dienst_dir(), "kern", "cpu.max")) as f:
        kern = f.read().strip()
    check("kern (Daemon, Leiste, System-Kacheln) nie begrenzt (%s)" % kern, kern == FREI)
    j = journal_seit(t_start)
    check("Journal: gedrosselt und wieder frei (Fokus, Stromsparen wirkt nicht mehr)",
          "tile-%s gedrosselt (cpu.max 25000 100000)" % last in j
          and "tile-%s nicht mehr gedrosselt (Fokus)" % last in j
          and "tile-%s nicht mehr gedrosselt (Stromsparen wirkt nicht mehr)" % zaehler in j, j[-600:])

    os.makedirs(ARTIFACTS, exist_ok=True)
    with open(os.path.join(ARTIFACTS, "s4-cpu.json"), "w") as f:
        json.dump({"cpu_kerne": os.cpu_count(), "messzeit_s": MESSZEIT, "ohne_stromsparen": vorher,
                   "stromsparen_ohne_fokus": nachher, "stromsparen_mit_fokus": mit_fokus}, f, indent=1)
    info("Messwerte: artifacts/s4-cpu.json")


def main():
    print("S4 – Kacheln ohne Fokus drosseln, die Kachel mit Fokus nie")
    alt = json_datei("einstellungen.json").get("stromsparen")
    restart_service()
    start_probe_server()
    try:
        ablauf()
    finally:
        ctl("befehl", "stromsparen.setzen", alt or "automatisch")
        for tid in list(tiles()):
            ctl("close", tid)
    check("aufgeräumt: Stromsparen wie vorher (%s)" % (alt or "automatisch"),
          json_datei("einstellungen.json").get("stromsparen", "automatisch") == (alt or "automatisch"))
    finish()


if __name__ == "__main__":
    main()
