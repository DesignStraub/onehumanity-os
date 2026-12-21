#!/usr/bin/env python3
"""S5 (Stromsparen): stärkere Maßnahmen im Akkubetrieb. Als root in der VM (Profil dev), Headless-Sitzung, echte
Eingaben über den virtuellen Zeiger.

Die VM hat keinen Akku. Der Testschalter ONEHUMANITY_TESTSCHALTER_STROM (Drop-in, wirkt nur im Profil dev) lässt den
Daemon die Stromquellen aus einem Ordner lesen: ein Laptop (Gehäuse 10 = Notebook) mit Akku und Netzteil.
- Am Akku, Stromsparen automatisch: Es wirkt, die stärkeren Maßnahmen sind an (Zustand, Journal).
- Eigene Einstellung „Bildschirm aus“ 10 min, am Akku gelten 2 min: gedimmt nach etwa 60 s, aus nach etwa 120 s.
- Netzteil eingesteckt: Stromsparen wirkt nicht mehr (seit PLAN.md 3zj: „Automatisch“ nur im Akkubetrieb), die
  stärkeren Maßnahmen sind aus, wieder 10 min (nach 70 s noch hell und an).
- Profil und Helligkeit: Die VM hat beides nicht, also nichts zu tun und keine Warnung (auf echter Hardware
  ungetestet; Unit-Tests mit einem falschen Dienst).
Aufräumen (immer): Drop-in und Ordner weg, alte Einstellungen, Ausgabe an, Daemon neu ohne Testschalter.
"""
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, TEST, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, wait_tile_rect, wait_until)
from test_s0 import VOLL, an, befehl, dunkel, hell, journal, json_datei, mitte, pixel, zeiger  # noqa: E402

STROM = "/run/onehumanity-os-test/strom"
DROPIN_DIR = "/etc/systemd/system/%s.service.d" % SERVICE
DROPIN = os.path.join(DROPIN_DIR, "test-strom.conf")


def strom(akku_status, netz_online):
    """Laptop mit Akku und Netzteil, aufgebaut wie /sys/class/power_supply (dazu chassis_type)."""
    for name, werte in (("BAT0", {"type": "Battery", "capacity": 60, "status": akku_status}),
                        ("AC", {"type": "Mains", "online": int(netz_online)})):
        d = os.path.join(STROM, name)
        os.makedirs(d, mode=0o755, exist_ok=True)
        for k, v in werte.items():
            with open(os.path.join(d, k), "w") as f:
                f.write("%s\n" % v)
    with open(os.path.join(STROM, "chassis_type"), "w") as f:
        f.write("10\n")


def dropin(an_):
    if an_:
        os.makedirs(DROPIN_DIR, exist_ok=True)
        with open(DROPIN, "w") as f:
            f.write("[Service]\nEnvironment=ONEHUMANITY_TESTSCHALTER_STROM=%s\n" % STROM)
    elif os.path.exists(DROPIN):
        os.unlink(DROPIN)
    sh(["systemctl", "daemon-reload"], check_rc=True)


def stromsparen():
    return state().get("stromsparen") or {}


def ablauf(seit):
    check("Laptop am Akku (Testschalter): Stromsparen wirkt, stärkere Maßnahmen an",
          wait_until(lambda: stromsparen().get("stark") is True, 15), stromsparen())
    sp = stromsparen()
    check("Grund: Akkubetrieb, Modus automatisch", sp.get("modus") == "automatisch" and sp.get("grund") == "akkubetrieb",
          sp)
    check("Journal: stärkere Maßnahmen an",
          wait_until(lambda: "Stärkere Maßnahmen (Stromsparen im Akkubetrieb): an" in journal(seit), 5))

    befehl("layout.setzen", "full")
    rc, a = ctl("open", TEST + "/A.html")
    check("Kachel A geöffnet (ganze Fläche)", rc == 0 and wait_tile_rect(a["id"], VOLL), a)
    check("Kachel A ist gezeichnet (gelb)", wait_until(hell, 10), pixel(*mitte()))

    # --- am Akku: 2 min statt der eigenen 10 min ------------------------------------------------------------------
    zeiger(300, 300)                                     # letzte Eingabe: ab hier zählt die Zeit
    t0 = time.monotonic()
    gedimmt = wait_until(dunkel, 90, step=1.0)
    dt = time.monotonic() - t0
    check("eigene Einstellung 10 min, am Akku gedimmt nach %.0f s (soll etwa 60 s)" % dt,
          gedimmt and 50 <= dt <= 75, "Pixel %s" % (pixel(*mitte()),))
    if gedimmt:
        screenshot("s5-strom-1-akku-gedimmt")
    check("noch an, solange nur gedimmt", an() is True, an())
    aus = wait_until(lambda: an() is False, 90, step=1.0)
    dt = time.monotonic() - t0
    check("Ausgabe aus nach %.0f s (soll etwa 120 s)" % dt, aus and 110 <= dt <= 140)
    check("Journal: Bildschirme aus (keine Eingabe seit 2 min)",
          "Bildschirme aus (keine Eingabe seit 2 min)" in journal(seit), journal(seit)[-500:])
    time.sleep(2)
    zeiger(200, 200)
    check("Mausbewegung weckt: Ausgabe an, hell", wait_until(lambda: an() is True, 5) and wait_until(hell, 5),
          (an(), pixel(*mitte())))

    # --- Netzteil: leichte Maßnahmen, wieder die eigene Einstellung ----------------------------------------------
    seit2 = time.strftime("%Y-%m-%d %H:%M:%S")
    strom("Charging", True)
    check("Netzteil eingesteckt: stärkere Maßnahmen aus", wait_until(lambda: stromsparen().get("stark") is False, 10),
          stromsparen())
    sp = stromsparen()
    check("Stromsparen wirkt am Netzteil nicht mehr (Grund: Netzteil, 3zj)",
          sp.get("wirksam") is False and sp.get("grund") == "netzteil", sp)
    check("Journal: stärkere Maßnahmen aus",
          wait_until(lambda: "Stärkere Maßnahmen (Stromsparen im Akkubetrieb): aus" in journal(seit2), 5))
    zeiger(250, 250)
    time.sleep(70)
    check("am Netzteil wieder 10 min: nach 70 s ohne Eingabe noch hell und an", hell() and an() is True,
          (pixel(*mitte()), an()))
    screenshot("s5-strom-2-netzteil-hell")
    j = journal(seit)
    check("keine Warnung zu Profil oder Helligkeit (die VM hat beides nicht)",
          "Stärkere Maßnahmen, " not in j and "Stärkere Maßnahmen: Einstellungs-Dienst" not in j, j[-500:])


def main():
    print("S5 – stärkere Maßnahmen im Akkubetrieb (Testschalter: Laptop mit Akku)")
    start_probe_server()
    alt = json_datei("einstellungen.json")
    alt_aus, alt_sp = alt.get("bildschirm_aus", 10), alt.get("stromsparen", "automatisch")
    shutil.rmtree(STROM, ignore_errors=True)
    strom("Discharging", False)                          # vor dem Start: das Gehäuse liest der Daemon nur einmal
    dropin(True)
    try:
        seit = time.strftime("%Y-%m-%d %H:%M:%S")        # vor dem Start: "an" meldet der Daemon gleich beim ersten Lesen
        restart_service()                                # löscht auch sperre.json: kein automatisches Sperren
        befehl("bildschirm.automatisch", "10")
        befehl("stromsparen.setzen", "automatisch")
        ablauf(seit)
    finally:
        try:
            if an() is False:
                zeiger(100, 100)
            befehl("bildschirm.automatisch", str(alt_aus))
            befehl("stromsparen.setzen", alt_sp)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError) as e:
            info("Aufräumen: %s" % e)
        dropin(False)
        shutil.rmtree(os.path.dirname(STROM), ignore_errors=True)
        restart_service()                                # ohne Testschalter
        e = json_datei("einstellungen.json")
        check("aufgeräumt: alte Einstellungen (%s min, %s), Ausgabe an, kein Testschalter" % (alt_aus, alt_sp),
              e.get("bildschirm_aus", 10) == alt_aus and e.get("stromsparen", "automatisch") == alt_sp
              and an() is True and not os.path.exists(DROPIN) and stromsparen().get("laptop") is False,
              (e, an(), stromsparen()))
    finish()


if __name__ == "__main__":
    main()
