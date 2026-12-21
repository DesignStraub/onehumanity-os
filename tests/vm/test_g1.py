#!/usr/bin/env python3
"""G1: Desktops und die Leiste unten (selbst eine Webview). Als root in der VM (Profil dev).

Desktops: mehr Kacheln als Felder ergibt weitere Desktops, ein Rest, der nicht aufgeht, je einen
Einzel-Desktop (seit 21.12., PLAN.md 3zj, wächst die Ansicht mit jedem neuen Fenster; mehr Kacheln als Felder gibt es,
wenn man selbst eine kleinere Aufteilung wählt oder sie nicht mehr wachsen kann); sichtbar ist immer der Desktop der aktiven Kachel, nie liegen zwei sichtbare Fenster
übereinander; Super+Tab / Super+Shift+Tab (und Strg+Alt) wechseln den Desktop.
Einstellungen (Rolle einstellungen): Hintergrund zwischen den Kacheln, Abstand, Akzent (Fokusrahmen), Tastatur,
Zeitzone über den root-Dienst; danach wieder wie vorher.
Leiste: Einstellung und Zeitzone im Zustand; leiste.setzen nur mit der Einstellungs-Rolle (nicht der Suche);
Form "breit" färbt die volle Breite in der gewählten Farbe; Ein/Aus öffnet sein Menü als eigene Pille neben dem
Dock (das Dock bleibt stehen: der Zeiger liegt beim Öffnen auf der Leiste, PLAN.md 3s; passt die Pille nicht daneben,
liegt das Menü über der Leiste, das prüft test_leiste_halten) bzw. in Form "breit" in der freien Fläche (die Mitte
rückt dafür höchstens zur Seite) – es verdeckt nichts – und schließt nach 8 s von selbst; Rechtsklick auf die Leiste
öffnet die Einstellungen.
"Neu starten" und "Ausschalten" werden nie gedrückt.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, _pixels, check, ctl, finish, http, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, suche_token, tasten, tiles, visible_overlaps, wait_until, wayland_display,
                 window_of_tile, windows)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
MITTE_Y = H - 26                # Mitte der Leiste (Fenster 52 px hoch) = Mitte der Form "breit"
DOCK_Y = H - 52 + 4 + 19        # Mitte der Form "schwebend" (4 px Luft oben, 38 px hoch)
WEISS = (255, 255, 255)
GRAU_BG = "#e8e8ed"              # Hintergrund, falls eingestellt Weiß ist (die Leiste wird weiß gefunden)
# Standard der Leiste ist Schwarz auf schwarzem Grund. Für die Pixelprüfungen färbt der Test sie weiß.
# seit Updater U6b mit der Inbox, seit 6.12. mit „+“ (neues Fenster), seit 7.12. Adresse statt Suchfeld und Anheften
ELEMENTE = 15                    # seit 10.12. ohne die Fensterliste (kacheln): die Desktops zeigen die Fenster
EINGESCHALTET = 11               # Standard ohne Aufteilungen, Anpassen, Anheften und (seit 11.12., PLAN.md 3u) das
#                                  aktive Fenster (leiste.STANDARD_ORTE)


def zeiger(art, x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), art, str(x), str(y), str(W), str(H)], check_rc=True)


def taste(*args):
    tasten(*args)


def desktops():
    o = state()["outputs"][0]
    return o["seite"], [s["kacheln"] for s in o["seiten"]], [s["layout"] for s in o["seiten"]]


def sichtbar():
    return sorted(t for t, v in tiles().items() if v["visible"] and v["output"] == "HEADLESS-1")


def fenster(tid, t):
    """Fenster einer Kachel; System-Kacheln (URL im Zustand nur "art:") über ihre Seite /ART#token=."""
    if t["art"] == "web":
        return window_of_tile(tid)
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/%s#token=" % t["art"]])
    pids = {int(p) for p in out.split()}
    return next((w for w in windows() if w["pid"] in pids), None)


def fenster_wie_zustand():
    """Jede sichtbare Kachel liegt genau dort, wo der Zustand sagt; jede andere im Scratchpad."""
    for tid, t in tiles().items():
        w = fenster(tid, t)
        if w is None or t["visible"] == w["scratch"]:
            return False
        if t["visible"] and w["rect"] != tuple(t["rect"][k] for k in "xywh"):
            return False
    return True


def bild():
    w, _h, raw = _pixels()
    return lambda x, y: tuple(raw[(y * w + x) * 3:(y * w + x) * 3 + 3])


def hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def nah(a, b, tol):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def rote_pixel(p, x0, x1, y0=DOCK_Y, hell=True):
    """Rote Schrift ("Ausschalten") in einem Streifen der Leiste: #d70015 auf heller, #ff6961 auf dunkler Leiste."""
    n = 0
    for x in range(max(0, x0), min(W, x1)):
        for y in range(y0 - 8, y0 + 8):
            r, g, b = p(x, y)
            if (r > 170 and g < 90 and b < 90) if hell else (r > 200 and r - g > 100 and r - b > 100):
                n += 1
    return n


def erstes_weiss(p, y=DOCK_Y):
    return next((x for x in range(0, W // 2) if p(x, y) == WEISS), None)


def minute_abwarten():
    """Nicht kurz vor einem Minutenwechsel vergleichen: sonst ändert sich die Uhr der Leiste zwischen zwei Bildern."""
    rest = 60 - time.time() % 60
    if rest < 6:
        time.sleep(rest + 0.5)


def einstellungen_token():
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/einstellungen#token="])
    for pid in out.split()[:1]:
        with open("/proc/%s/cmdline" % pid, "rb") as f:
            for a in f.read().split(b"\0"):
                if b"/einstellungen#token=" in a:
                    return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()
    return None


def befehl_mit(token, name, body):
    st, _, raw = http("POST", "/api/befehle/" + name,
                      {"X-OneHumanity-Token": token, "Content-Type": "application/json"}, json.dumps(body).encode())
    try:
        return st, json.loads(raw or b"{}")
    except ValueError:
        return st, raw


def einstellungs_kacheln():
    return [t for t, v in tiles().items() if v["art"] == "einstellungen"]


def main():
    print("G1 – Desktops und Leiste")
    start_probe_server()
    restart_service()
    ctl("befehl", "leiste.zuruecksetzen")
    bg_alt = state()["darstellung"]["bg"]
    if hex_rgb(bg_alt) == WEISS:                  # die Leiste wird über ihre weiße Fläche gefunden
        ctl("befehl", "darstellung.setzen", "hintergrund=" + GRAU_BG)
    try:
        pruefen()
    finally:
        ctl("befehl", "leiste.zuruecksetzen")
        if hex_rgb(bg_alt) == WEISS:
            ctl("befehl", "darstellung.setzen", "hintergrund=" + bg_alt)
    finish()


def weisse_leiste():
    rc, r = ctl("befehl", "leiste.setzen", "farbe=#ffffff")
    check("Leiste für die Pixelprüfung weiß", rc == 0 and wait_until(
        lambda: (state().get("leiste") or {}).get("farbe") == "#ffffff", 5), r)
    time.sleep(0.6)


def pruefen():
    s = state()
    lei = s.get("leiste") or {}
    check("Zustand: Leiste mit Standard (schwarz, schwebend, %d Elemente)" % ELEMENTE,
          lei.get("farbe") == "#000000" and lei.get("form") == "schwebend"
          and len(lei.get("elemente", [])) == ELEMENTE, lei)
    weisse_leiste()
    check("Zustand: Zeitzone für die Uhr", isinstance((s.get("uhr") or {}).get("zeitzone"), str), s.get("uhr"))

    # --- Desktops -------------------------------------------------------------
    a, b, c = [ctl("open", TEST + "/%s.html" % n)[1]["id"] for n in "ABC"]
    check("drei Fenster: Die Ansicht wächst bis Spalten, ein Desktop [A C B] (das dritte kam in die Mitte)",
          wait_until(lambda: desktops()[1:] == ([[a, c, b]], ["columns"]), 10), desktops())
    ctl("layout", "halves")
    ctl("focus", b)
    check("Hälften selbst gewählt: Desktops [A C] [B], der Rest als Einzel-Desktop",
          wait_until(lambda: desktops()[1:] == ([[a, c], [b]], ["halves", "full"]), 10), desktops())
    check("sichtbar: Desktop 2 mit der aktiven Kachel B",
          wait_until(lambda: desktops()[0] == 1 and sichtbar() == [b], 10), (desktops(), sichtbar()))
    check("Fenster wie der Zustand (A und C im Scratchpad)", wait_until(fenster_wie_zustand, 15), tiles())
    check("keine sichtbaren Fenster übereinander", not visible_overlaps(), visible_overlaps())
    time.sleep(1.0)
    screenshot("g1-desktop-2")

    taste("-M", "logo", "-k", "Tab", "-m", "logo")
    check("Super+Tab: nächster Desktop (nach dem letzten der erste)",
          wait_until(lambda: desktops()[0] == 0 and sichtbar() == sorted([a, c]), 5), desktops())
    check("  Fokus auf der ersten Kachel des Desktops", state()["focused_tile"] == a, state()["focused_tile"])
    check("  Fenster wie der Zustand", wait_until(fenster_wie_zustand, 10), tiles())
    taste("-M", "logo", "-M", "shift", "-k", "Tab", "-m", "shift", "-m", "logo")
    check("Super+Shift+Tab: voriger Desktop (vor dem ersten der letzte)",
          wait_until(lambda: desktops()[0] == 1 and sichtbar() == [b], 5), desktops())
    taste("-M", "ctrl", "-M", "alt", "-k", "Tab", "-m", "alt", "-m", "ctrl")
    check("Strg+Alt+Tab: nächster Desktop", wait_until(lambda: desktops()[0] == 0, 5), desktops())
    taste("-M", "ctrl", "-M", "alt", "-M", "shift", "-k", "Tab", "-m", "shift", "-m", "alt", "-m", "ctrl")
    check("Strg+Alt+Shift+Tab: voriger Desktop", wait_until(lambda: desktops()[0] == 1, 5), desktops())
    rc, r = ctl("befehl", "seite.zeigen", "nummer=1")
    check("seite.zeigen nummer=1", rc == 0 and wait_until(lambda: desktops()[0] == 0, 5), r)
    rc, r = ctl("befehl", "seite.zeigen", "nummer=3")
    check("seite.zeigen mit einer Nummer, die es nicht gibt, wird abgelehnt", rc != 0, r)

    # Beispiel aus dem Auftrag: 4 Kacheln, Layout mit 3 Feldern -> [A C B] [D] (bei zwei Desktops wächst nichts)
    d = ctl("open", TEST + "/D.html")[1]["id"]
    ctl("layout", "columns")
    check("Spalten mit 4 Kacheln: [A C B] [D]",
          wait_until(lambda: desktops()[1:] == ([[a, c, b], [d]], ["columns", "full"]), 10), desktops())
    check("  die aktive Kachel D bleibt sichtbar", wait_until(lambda: sichtbar() == [d], 10), sichtbar())
    check("  Fenster wie der Zustand", wait_until(fenster_wie_zustand, 15), tiles())
    ctl("close", d)
    check("aktive Kachel schließen: ein Desktop [A C B], Fokus auf B (jetzt die letzte), alle drei sichtbar",
          wait_until(lambda: desktops()[1] == [[a, c, b]] and state()["focused_tile"] == b
                     and sichtbar() == sorted([a, b, c]), 10), (desktops(), state()["focused_tile"], sichtbar()))
    check("  keine sichtbaren Fenster übereinander", not visible_overlaps(), visible_overlaps())
    ctl("layout", "halves")                       # [A C] [B]: Desktops erscheinen in der Leiste
    wait_until(lambda: len(desktops()[1]) == 2, 5)
    time.sleep(1.0)
    screenshot("g1-leiste")

    # --- Leiste: Ein/Aus (Form schwebend) --------------------------------------
    # Seit 3t (10.12.) steht „←“ immer in der Leiste: Das Dock wurde hier 30 px breiter (320–960 → 305–975), und der
    # Pille rechts daneben fehlten 7 px; das Menü lag dann neben dem Knopf über der Leiste (so gewollt seit 3s, das
    # prüft test_leiste_halten, Fall 4). Ohne Datum hat die Pille wieder Platz: Hier geht es um sie.
    rc, r = ctl("befehl", "leiste.setzen", "datum=aus")
    check("ohne Datum (Platz für die Pille neben dem Dock)", rc == 0 and wait_until(
        lambda: (state().get("leiste") or {}).get("datum") is False, 5), r)
    time.sleep(0.6)
    bg = hex_rgb(state()["darstellung"]["bg"])
    p = bild()
    check("Form schwebend: Leiste nicht über die volle Breite", p(3, DOCK_Y) == bg, p(3, DOCK_Y))
    rechts = next((x for x in range(W - 1, W // 2, -1) if p(x, DOCK_Y) == WEISS), None)
    links = erstes_weiss(p)
    check("Leiste gefunden (weiße Fläche)", rechts is not None and links is not None, (links, rechts))
    if rechts is not None and links is not None:
        knopf = rechts - 6 - 18                   # Ein/Aus: letzter Knopf, 36 px breit (seit 7.12. spät), 6 px Rand
        # Zeiger auf eine leere Stelle neben der Leiste: kein Element hat Hover, und es steht keine Tipp-Blase über der
        # Leiste (ruht der Zeiger auf Ein/Aus, käme sie nach 0,6 s; der Klick nimmt sie weg, 7.12.)
        zeiger("bewegen", max(4, links - 60), DOCK_Y)
        minute_abwarten()
        time.sleep(0.3)
        p = bild()
        dock = [p(x, DOCK_Y) for x in range(links, knopf - 20)]     # alles links vom Ein/Aus-Knopf
        check("vorher kein rotes „Ausschalten“ neben der Leiste", rote_pixel(p, rechts + 1, W) == 0,
              rote_pixel(p, rechts + 1, W))
        zeiger("klick", knopf, DOCK_Y)
        time.sleep(0.7)
        p2 = bild()
        links2 = erstes_weiss(p2)
        v = links2 - links if links2 is not None else None
        # Bis 10.12. rückte das Dock zur Seite, wenn rechts der Platz nicht reichte (7.12.: rund 90 px). Seitdem rückt
        # es nicht, wenn der Zeiger beim Öffnen auf der Leiste liegt (PLAN.md 3s); hier reicht der Platz (seit 3p)
        check("Ein/Aus: Dock bleibt stehen (der Zeiger liegt auf der Leiste)", v is not None and abs(v) <= 1, v)
        if v is not None:
            rechts2 = rechts + v
            check("Ein/Aus: Menü mit „Ausschalten“ (rot) rechts neben dem Dock", rote_pixel(p2, rechts2 + 1, W) > 15,
                  rote_pixel(p2, rechts2 + 1, W))
            check("  als eigene Pille (Lücke zum Dock)", p2(rechts2 + 4, DOCK_Y) != WEISS, p2(rechts2 + 4, DOCK_Y))
            # Toleranz 8: WebKit glättet Kanten nach einem Umbau mitunter um 1–4 Stufen anders
            check("Ein/Aus: verdeckt nichts – das Dock ist unverändert (höchstens verschoben)",
                  all(nah(p2(x + v, DOCK_Y), dock[x - links], 8) for x in range(links, knopf - 20)))
        screenshot("g1-ein-aus")
        time.sleep(8.6)
        p3 = bild()
        check("Ein/Aus: Menü schließt nach 8 s von selbst, das Dock kehrt an seinen Platz zurück",
              rote_pixel(p3, rechts + 1, W) == 0 and erstes_weiss(p3) == links, (erstes_weiss(p3), links))
        check("  (nichts ausgelöst: Daemon läuft, Kacheln da)", len(tiles()) == 3, tiles())

    ctl("befehl", "leiste.setzen", "datum=an")          # der Rest wie vor 3t
    wait_until(lambda: (state().get("leiste") or {}).get("datum") is True, 5)

    # --- Leiste: Form, Farbe, Elemente ---------------------------------------------
    # Ohne Ungelesenes zeigt die Leiste kein Inbox-Symbol (U6b); sonst fehlte rechts der Platz für das Ein/Aus-Menü
    ctl("befehl", "inbox.gelesen")
    dunkel = (0x1c, 0x1c, 0x1e)
    rc, r = ctl("befehl", "leiste.setzen", "form=breit", "farbe=#1c1c1e")
    check("leiste.setzen form=breit farbe=#1c1c1e", rc == 0, r)
    check("Form breit: volle Breite in der gewählten Farbe",
          wait_until(lambda: (lambda q: q(3, MITTE_Y) == dunkel and q(W - 3, MITTE_Y) == dunkel)(bild()), 5),
          bild()(3, MITTE_Y))
    time.sleep(0.5)
    screenshot("g1-leiste-breit")
    # Ein/Aus in Form "breit": Menü in der freien Fläche neben der rechten Gruppe; reicht sie nicht, rückt die Mitte
    # (Adresse, Favoriten) zur Seite (7.12.: bei 1280 px mit Adresse und Anheften nötig). Jede Spalte, in der das Menü
    # erscheint, war vorher leere Leiste (verdeckt nichts); sonst ändert sich nichts außer dem Knopf selbst
    knopf_b = W - 10 - 18                         # letzter Knopf rechts (Leiste 10 px Rand), 36 px breit
    zeiger("bewegen", 6, MITTE_Y)                 # leerer Rand der Leiste: kein Hover, keine Tipp-Blase
    minute_abwarten()
    time.sleep(0.3)

    def band(q):
        return [tuple(q(x, y) for y in range(MITTE_Y - 12, MITTE_Y + 13)) for x in range(W)]

    def gleich(a, b):
        """Zwei Spalten gleich. Toleranz 8 wie oben; Kanten runder Knöpfe glättet WebKit nach einem Umbau mitunter
        anders (bis 32 Stufen an wenigen Pixeln, 7.12. an den runden Desktop-Knöpfen gesehen). Das Menü weicht in
        jeder Zeile um 13 und mehr ab."""
        d = [max(abs(u - v) for u, v in zip(p1, p2)) for p1, p2 in zip(a, b)]
        return all(x <= 8 for x in d) or (max(d) <= 40 and len([x for x in d if x > 8]) <= 4)
    vorher = band(bild())
    leer = tuple([dunkel] * 25)
    mitte = [x for x in range(W // 2 - 250, W // 2 + 250) if vorher[x] != leer]     # Adresse und Favoriten
    zeiger("klick", knopf_b, MITTE_Y)
    time.sleep(0.7)
    q2 = bild()
    nachher = band(q2)
    ruck = next((s for s in sorted(range(-200, 201), key=abs)
                 if all(0 <= x + s < W and gleich(vorher[x], nachher[x + s]) for x in mitte)), None)
    check("Ein/Aus (breit): die Mitte bleibt ganz (höchstens zur Seite gerückt)", mitte and ruck is not None,
          (len(mitte), ruck))
    erwartet = list(vorher)                       # vorher, mit der Mitte an ihrem neuen Platz
    for x in mitte:
        erwartet[x] = leer
    for x in mitte:
        erwartet[x + (ruck or 0)] = vorher[x]
    neu = [x for x in range(knopf_b - 20) if not gleich(erwartet[x], nachher[x])]
    check("Ein/Aus (breit): Menü erscheint", len(neu) > 150 and rote_pixel(q2, min(neu or [0]), knopf_b - 20,
                                                                           MITTE_Y, hell=False) > 15,
          (len(neu), neu[:1], neu[-1:], ruck))
    check("Ein/Aus (breit): verdeckt nichts (darunter nur leere Leiste)", all(erwartet[x] == leer for x in neu),
          [x for x in neu if erwartet[x] != leer][:10])
    check("  sonst ändert sich nichts in der Leiste (nur der Knopf); das Menü liegt rechts der Mitte",
          mitte and min(neu or [0]) > max(mitte) + (ruck or 0), (neu[:5], max(mitte or [0]) + (ruck or 0)))
    screenshot("g1-ein-aus-breit")
    rc, r = ctl("befehl", "leiste.setzen",
                "elemente=netz:aus,bluetooth:aus,ton:aus,akku:aus,uhr:aus,inbox:aus,anheften:aus,einstellungen:aus,"
                "energie:aus")
    check("Elemente ausblenden: rechts bleibt die Leiste leer", rc == 0 and wait_until(
        lambda: (lambda q: all(q(x, MITTE_Y) == dunkel for x in range(W - 240, W - 3)))(bild()), 5), r)
    rc, r = ctl("befehl", "leiste.setzen", "elemente=uhr:oben")
    check("ungültiger Ort wird abgelehnt", rc != 0, r)

    # --- Rollen -------------------------------------------------------------------
    ctl("befehl", "einstellungen.oeffnen")
    tok = wait_until(einstellungen_token, 15)
    st, r = befehl_mit(tok, "leiste.setzen", {"form": "schwebend"})
    check("Einstellungs-Kachel darf leiste.setzen", st == 200 and r["ergebnis"]["form"] == "schwebend", (st, r))
    st, r = befehl_mit(tok, "leiste.setzen", {"farbe": "rot"})
    check("ungültige Farbe: 400", st == 400, (st, r))
    st, r = befehl_mit(suche_token(), "leiste.setzen", {"form": "breit"})
    check("Such-Seite darf leiste.setzen nicht (403)", st == 403, (st, r))
    st, r = befehl_mit(tok, "leiste.zuruecksetzen", {})
    check("leiste.zuruecksetzen", st == 200 and r["ergebnis"]["form"] == "schwebend"
          and len([e for e in r["ergebnis"]["elemente"] if e["ort"] != "aus"]) == EINGESCHALTET, (st, r))
    time.sleep(1.5)
    screenshot("g1-einstellungen-leiste")

    # --- Rechtsklick auf die Leiste: Einstellungen ------------------------------------
    for t in einstellungs_kacheln():
        ctl("close", t)
    wait_until(lambda: not einstellungs_kacheln(), 10)
    weisse_leiste()
    p = bild()
    links = next((x for x in range(0, W // 2) if p(x, DOCK_Y) == WEISS), None)
    check("linker Rand der Leiste gefunden", links is not None)
    if links is not None:
        zeiger("rechtsklick", links + 2, DOCK_Y)
        check("Rechtsklick auf die Leiste öffnet die Einstellungen", wait_until(einstellungs_kacheln, 10), tiles())
    einstellungen_pruefen()


def einstellungen_pruefen():
    """Darstellung, Tastatur und Zeitzone über die Einstellungs-Rolle; danach wieder wie vorher."""
    if not einstellungs_kacheln():
        ctl("befehl", "einstellungen.oeffnen")
    tok = wait_until(einstellungen_token, 15)
    vorher = state()
    d_alt, zone_alt = vorher["darstellung"], vorher["uhr"]["zeitzone"]
    nacht = (0x1c, 0x1c, 0x1e)
    try:
        st, r = befehl_mit(suche_token(), "darstellung.setzen", {"abstand": 4})
        check("Such-Seite darf die Darstellung nicht ändern (403)", st == 403, (st, r))
        st, r = befehl_mit(tok, "darstellung.setzen", {"hintergrund": "#1c1c1e"})
        check("Einstellungen: Hintergrund zwischen den Kacheln setzen", st == 200, (st, r))
        check("  dunkel im Abstand zwischen den Kacheln und um die schwebende Leiste",
              wait_until(lambda: (lambda q: q(5, 400) == nacht and q(3, DOCK_Y) == nacht)(bild()), 5),
              (bild()(5, 400), bild()(3, DOCK_Y)))
        time.sleep(0.5)
        screenshot("g1-hintergrund-dunkel")
        st, r = befehl_mit(tok, "darstellung.setzen", {"abstand": 0})
        check("Abstand 0: Kacheln liegen ohne Rand nebeneinander", st == 200 and wait_until(
            lambda: sorted(t["rect"]["x"] for t in tiles().values() if t["visible"]) == [0, 640]
            and fenster_wie_zustand(), 10), tiles())
        befehl_mit(tok, "darstellung.setzen", {"abstand": 12})
        st, r = befehl_mit(tok, "darstellung.setzen", {"akzent": "#e0457b"})

        def ring():
            t = tiles()[state()["focused_tile"]]["rect"]
            return bild()(t["x"] - 3, t["y"] + 300)
        check("Akzent: Fokusrahmen in der neuen Farbe (Rosa)", st == 200 and wait_until(
            lambda: fenster_wie_zustand() and nah(ring(), (0xe0, 0x45, 0x7b), 40), 10), ring())
        st, r = befehl_mit(tok, "tastatur.setzen", {"layout": "us"})
        check("Tastatur: Sway nimmt die Belegung an (headless ohne echte Tastatur: nur der Befehl)",
              st == 200, (st, r))
        neu = "America/New_York" if zone_alt != "America/New_York" else "Europe/Berlin"
        st, r = befehl_mit(tok, "zeitzone.setzen", {"zone": neu})
        check("Zeitzone über den Einstellungs-Dienst gesetzt (%s)" % neu,
              st == 200 and os.readlink("/etc/localtime").endswith("/" + neu), (st, r))
        check("  die Leiste bekommt die neue Zone (state.uhr)",
              wait_until(lambda: state()["uhr"]["zeitzone"] == neu, 5), state().get("uhr"))
        st, r = befehl_mit(tok, "zeitzone.setzen", {"zone": "Mars/Olympus"})
        check("  unbekannte Zone abgelehnt (400)", st == 400, (st, r))
        time.sleep(1.0)
        screenshot("g1-zeitzone")
    finally:
        befehl_mit(tok, "darstellung.setzen", {"hintergrund": d_alt["bg"], "akzent": d_alt["akzent"],
                                              "abstand": d_alt["abstand"]})
        if zone_alt:
            befehl_mit(tok, "zeitzone.setzen", {"zone": zone_alt})
    check("Darstellung und Zeitzone wieder wie vorher",
          state()["darstellung"] == d_alt and os.readlink("/etc/localtime").endswith("/" + zone_alt),
          (state()["darstellung"], d_alt))


if __name__ == "__main__":
    main()
