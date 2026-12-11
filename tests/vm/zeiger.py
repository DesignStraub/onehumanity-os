#!/usr/bin/env python3
"""Nur Tests: virtueller Mauszeiger über wlr-virtual-pointer (ohne Zusatzpaket).

  zeiger.py ziehen X1 Y1 X2 Y2 BREITE HOEHE [HALTEN_MS]
                                  linke Taste bei (X1,Y1) drücken, nach (X2,Y2) ziehen, (warten,) loslassen
  zeiger.py klick X Y BREITE HOEHE
  zeiger.py doppelklick X Y BREITE HOEHE
                                  zwei Klicks an derselben Stelle, 150 ms auseinander
  zeiger.py rechtsklick X Y BREITE HOEHE
  zeiger.py mittelklick X Y BREITE HOEHE
                                  mittlere Taste (Mausrad drücken), z. B. schließt sie ein Fenster in der Leiste
  zeiger.py zurueck X Y BREITE HOEHE
  zeiger.py vor X Y BREITE HOEHE
                                  Maustaste Zurück (BTN_SIDE) bzw. Vor (BTN_EXTRA), wie die Daumentasten einer Maus
  zeiger.py bewegen X Y BREITE HOEHE [HALTEN_MS]
                                  nur hinbewegen (z. B. damit kein Element mehr "hover" hat); mit HALTEN_MS
                                  bleibt das Gerät so lange da – ohne Zeigegerät gilt der Zeiger als weg
                                  (Sway meldet "leave"; ob WebKit davon erfährt, hängt vom cog ab, siehe pfad)
  zeiger.py pfad BREITE HOEHE X1 Y1 HALTEN1_MS [X2 Y2 HALTEN2_MS ...]
                                  ein Gerät für den ganzen Weg: zu jedem Punkt in 10 Schritten (150 ms), dort
                                  halten; gibt je Punkt "an X Y ZEIT" aus (time.monotonic). So verlässt der Zeiger
                                  eine Fläche wie eine echte Maus, nicht weil das Gerät endet. HALTEN negativ: dort
                                  erst klicken (linke Taste), dann so lange halten; HALTEN mit r davor (r600):
                                  dort erst rechts klicken; mit d davor: die linke Taste dort drücken und gedrückt
                                  lassen, mit u davor: dort loslassen (Ziehen an der Kopfleiste, 11.12.)
  zeiger.py pfad BREITE HOEHE -
                                  wie pfad, die Punkte aber nach und nach von stdin (je Zeile "X Y HALTEN", Ende
                                  mit EOF; dazwischen bleibt der Zeiger am letzten Punkt): So misst der Test
                                  unterwegs und wählt das nächste Ziel danach (10.12., test_leiste_halten)

BREITE/HOEHE = Ausdehnung für absolute Koordinaten. Gemessen (Sway 1.10): sie beziehen sich auf die
erste Ausgabe, also 1280 800 im headless-Test.
Läuft als one mit WAYLAND_DISPLAY der Sitzung. Modifikator (Alt) hält der Test parallel mit wtype.
"""
import os
import sys
import time

sys.path.insert(0, os.environ.get("ONEHUMANITY_LIB", "/usr/local/lib/onehumanity-os/aktuell"))
from onehumanity_os import wayland as W  # noqa: E402

BTN_RIGHT = 0x111               # linux/input-event-codes.h
BTN_MIDDLE = 0x112
BTN_SIDE = 0x113                # Daumentasten einer Maus (libinput): Zurück
BTN_EXTRA = 0x114               # und Vor


def main(argv):
    c = W.Connection()
    mgr = c.bind("zwlr_virtual_pointer_manager_v1", 1)
    vp = c.new_id()
    c.send(mgr, W.VPM_CREATE_VIRTUAL_POINTER, W.enc_uint(0) + W.enc_uint(vp))  # seat: Standard
    def ms():
        # Wie echte Eingabegeräte (libinput): Millisekunden der Monotonic-Uhr. Mit Zeiten ab 0
        # erzeugt WebKit aus Drücken+Loslassen kein click (Klickzählung über die Zeit).
        return int(time.monotonic() * 1000) & 0xFFFFFFFF

    def move(x, y, w, h):
        c.send(vp, W.VP_MOTION_ABSOLUTE, W.enc_uint(ms()) + W.enc_uint(x) + W.enc_uint(y) + W.enc_uint(w) + W.enc_uint(h))
        c.send(vp, W.VP_FRAME)

    taste = {"rechtsklick": BTN_RIGHT, "mittelklick": BTN_MIDDLE, "zurueck": BTN_SIDE,
             "vor": BTN_EXTRA}.get(argv[0] if argv else "", W.BTN_LEFT)

    def button(pressed, code=None):
        c.send(vp, W.VP_BUTTON, W.enc_uint(ms()) + W.enc_uint(taste if code is None else code) +
               W.enc_uint(1 if pressed else 0))
        c.send(vp, W.VP_FRAME)

    cmd = argv[0]
    if cmd == "ziehen":
        x1, y1, x2, y2, w, h = map(int, argv[1:7])
        # Erst knapp daneben, dann aufs Ziel: wie eine echte Maus kommt eine Bewegung *über* der Fläche an
        # (WPE wertet einen Druck sonst an der letzten Position vor dem Eintreten aus).
        move(x1 - 4, y1 - 4, w, h)
        c.roundtrip()
        time.sleep(0.05)
        move(x1, y1, w, h)
        c.roundtrip()
        time.sleep(0.1)
        button(True)
        c.roundtrip()
        steps = 12
        for i in range(1, steps + 1):
            time.sleep(0.03)
            move(x1 + (x2 - x1) * i // steps, y1 + (y2 - y1) * i // steps, w, h)
            c.roundtrip()
        time.sleep(0.1 + (int(argv[7]) / 1000.0 if len(argv) > 7 else 0))
        button(False)
        c.roundtrip()
    elif cmd in ("klick", "rechtsklick", "mittelklick", "doppelklick", "zurueck", "vor"):
        x, y, w, h = map(int, argv[1:5])
        move(x - 4, y - 4, w, h)      # Bewegung über der Fläche vor dem Druck (siehe "ziehen")
        c.roundtrip()
        time.sleep(0.05)
        move(x, y, w, h)
        c.roundtrip()
        time.sleep(0.05)
        for i in range(2 if cmd == "doppelklick" else 1):
            if i:
                time.sleep(0.15)
            button(True)
            c.roundtrip()
            time.sleep(0.06)          # wie ein echter Klick: Drücken und Loslassen nicht im selben Augenblick
            button(False)
            c.roundtrip()
    elif cmd == "bewegen":
        x, y, w, h = map(int, argv[1:5])
        move(x - 4, y - 4, w, h)
        c.roundtrip()
        time.sleep(0.05)
        move(x, y, w, h)
        c.roundtrip()
        if len(argv) > 5:
            time.sleep(int(argv[5]) / 1000.0)
    elif cmd == "pfad":
        w, h = int(argv[1]), int(argv[2])
        if argv[3:] == ["-"]:
            punkte = (z.split() for z in iter(sys.stdin.readline, ""))
        else:
            punkte = (argv[i:i + 3] for i in range(3, len(argv) - 2, 3))
        x0 = y0 = None
        for p in punkte:
            if len(p) != 3:
                continue
            x, y, halten = int(p[0]), int(p[1]), p[2]
            if x0 is None:
                x0, y0 = x - 4, y - 4
                move(x0, y0, w, h)
                c.roundtrip()
            art = halten[0] if halten[:1] in ("r", "d", "u") else ""
            rechts = art == "r"
            halten = int(halten[1:] if art else halten)
            for i in range(1, 11):
                time.sleep(0.015)
                move(x0 + (x - x0) * i // 10, y0 + (y - y0) * i // 10, w, h)
                c.roundtrip()
            print("an %d %d %.3f" % (x, y, time.monotonic()), flush=True)
            if art in ("d", "u"):
                button(art == "d")
                c.roundtrip()
            elif halten < 0 or rechts:
                code = BTN_RIGHT if rechts else W.BTN_LEFT
                button(True, code)
                c.roundtrip()
                time.sleep(0.06)
                button(False, code)
                c.roundtrip()
                halten = abs(halten)
            time.sleep(halten / 1000.0)
            x0, y0 = x, y
    else:
        print(__doc__)
        return 2
    time.sleep(0.1)
    c.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
