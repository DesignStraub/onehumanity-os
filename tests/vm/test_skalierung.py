#!/usr/bin/env python3
"""Skalierung (PLAN 3k, Einstellung „Größe“): Der Daemon setzt die Größe je Ausgabe, bevor Leiste und Kacheln
starten. Ein Wechsel in derselben ganzen Stufe (200 -> 150 %) gilt sofort, die Kacheln laufen weiter. Seit dem 8.12.
gilt auch einer über 100 % hinweg sofort: Laufende cogs überstehen ihn nicht, deshalb startet der Daemon alle
Webviews neu (Leiste, Suche, Sperr-Seite, jede Kachel am selben Platz), nicht das Gerät und nicht sich selbst.
Als root in der VM (Profil dev); headless mit zwei Ausgaben ohne EDID (Automatik: 100 %).
Die Leiste prüft er auch im Bild (7.12.): Als Ebene blieb sie mit cog +onehumanity6 und 7 bei 150 und 200 %
unsichtbar, ihre Lage stimmte trotzdem (leisten() rechnet sie aus der Ausgabe). Behoben mit cog-Patch 0008.
Die Suche (8.12., PLAN 3m, Befund 6): Sie startet versteckt und zeichnete bei 200 % doppelt so große Bilder mit
Pufferskalierung 1; beim ersten Öffnen übernahm Sway das manchmal (die Suche lag doppelt so groß über der Kachel). Seit
cog-Patch 0013 gilt die Pufferskalierung von Anfang an: Log „Fenster: Skalierung 2“, Startgröße nicht verdoppelt, erstes
Öffnen genau über der Kachel.
Am Ende immer wieder Automatik und Neustart, damit die folgenden Tests bei 100 % laufen."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (LEISTE_H, RT, SERVICE, TEST, _pixels, check, ctl, finish, info, reports,  # noqa: E402
                 restart_service, screenshot, leisten, sh, shell_pids, sperre_pid, start_probe_server, state,
                 suche_pid, suche_window, swaymsg, tiles, wait_until, window_of_tile)

AUSGABEN = []          # aktive Ausgaben beim Start (headless: HEADLESS-1)


def skalen():
    return {o["name"]: o.get("scale") for o in swaymsg("-t", "get_outputs") if o.get("active")}


def alle(faktor):
    return {n: faktor for n in AUSGABEN}


def groesse(wert):
    rc, out = ctl("befehl", "darstellung.groesse", wert)
    erg = out.get("ergebnis") if isinstance(out, dict) else None
    if rc != 0 or not isinstance(erg, dict):
        info("darstellung.groesse %s: rc=%s %s" % (wert, rc, out))
        return {}
    return erg


def rect(name="HEADLESS-1"):
    for o in state()["outputs"]:
        if o["name"] == name:
            return o["rect"]
    return None


def bericht(nach, passt):
    """Letzter Bericht der Seite skala.html ab Nummer nach, wenn er passt (cog meldet anfangs seine Startgröße)."""
    b = [r for r in reports()[nach:] if r.get("seite") == "skala"]
    return b[-1] if b and passt(b[-1]) else None


def leiste(name="HEADLESS-1"):
    return {w["output"]: w["rect"] for w in leisten()}.get(name)


def leiste_unten(breite, hoehe):
    """Leiste über die ganze (logische) Breite, unten; Sway braucht nach dem Start einen Moment."""
    r = wait_until(lambda: (lambda x: x if x and x[0] == 0 and x[2] == breite and x[1] + x[3] == hoehe else None)(leiste()),
                   10)
    return bool(r), r or leiste()


def farben_der_leiste(logisch_h):
    """Zahl der Farben im Streifen der Leiste (mittlere Hälfte ihrer Höhe) im Bildschirmfoto, das grim in Bildpunkten
    liefert. Ohne Bild der Leiste steht dort nur der Hintergrund: eine Farbe. Schrift, Symbole und Rand der Leiste
    ergeben Hunderte (7.12.: 400 bis 700)."""
    w, h, raw = _pixels()
    px = int(round(LEISTE_H * h / float(logisch_h)))
    farben = set()
    for y in range(h - px * 3 // 4, h - px // 4):
        zeile = raw[y * w * 3:(y + 1) * w * 3]
        farben.update(zeile[x:x + 3] for x in range(0, len(zeile), 3))
    return len(farben)


def leiste_zu_sehen(logisch_h):
    """Die Leiste ist im Bild (nicht nur ihre Lage): mindestens 20 Farben im Streifen; nach dem Start einen Moment."""
    n = wait_until(lambda: (lambda k: k if k >= 20 else 0)(farben_der_leiste(logisch_h)), 10)
    return bool(n), "%s Farben" % (n or farben_der_leiste(logisch_h))


def daemon_pid():
    rc, out, _ = sh(["systemctl", "show", "-p", "MainPID", "--value", SERVICE])
    return out.strip()


def webviews():
    """PIDs der Webviews, die nicht Kachel sind: Leisten, Suche, Sperr-Seite."""
    return {"leisten": set(shell_pids()), "suche": suche_pid(), "sperre": sperre_pid()}


def alle_neu(alt):
    """Leisten und Suche laufen wieder, jede mit neuem Prozess. Eine Sperr-Seite läuft nur, solange gesperrt ist
    (PLAN.md 3ze): Ungesperrt kommt auch nach dem Neustart keine."""
    n = webviews()
    return n["leisten"] and not (n["leisten"] & alt["leisten"]) and \
        n["suche"] not in (None, alt["suche"]) and n["sperre"] is None


def kachel_pid(tid):
    w = window_of_tile(tid)
    return w["pid"] if w else None


def log_von(name):
    """Log der Webview (Ausgaben von cog, auf tmpfs; beim Neustart des Daemons leer)."""
    try:
        with open(os.path.join(RT, "logs", name + ".log"), "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


def startgroesse(pid):
    """Sways natürliche Größe des Fensters (geometry: Größe des ersten Bildes, in logischen Punkten)."""
    def such(n):
        if n.get("pid") == pid:
            return n
        for k in n.get("nodes", []) + n.get("floating_nodes", []):
            r = such(k)
            if r:
                return r
        return None
    n = such(swaymsg("-t", "get_tree")) or {}
    g = n.get("geometry") or {}
    return (g.get("width"), g.get("height"))


def suche_ueber_der_kachel(stufe):
    """Erstes Öffnen der Suche nach dem Start ihrer Webview: Sway übernimmt genau die Lage des Daemons (Patch 0013)."""
    rc, out = ctl("befehl", "suche.oeffnen")
    erg = out.get("ergebnis") if isinstance(out, dict) else None
    soll = tuple(erg["rect"]) if isinstance(erg, dict) and erg.get("rect") else None
    check("%s: Suche offen" % stufe, rc == 0 and soll and wait_until(lambda: state().get("suche_offen"), 5), out)
    time.sleep(1.5)                     # das erste Bild in neuer Größe ist da (vorher übernahm Sway dann die doppelte)
    w = suche_window()
    check("%s: Suche beim ersten Öffnen genau über der Kachel (nicht doppelt so groß)" % stufe,
          w is not None and w["rect"] == soll, (soll, w and w["rect"]))
    ctl("befehl", "suche.schliessen")
    wait_until(lambda: not state().get("suche_offen"), 5)


def einstellungen():
    """Kennung der Einstellungs-Kachel oder None."""
    return next((k for k, x in tiles().items() if x.get("art") == "einstellungen"), None)


def lauf():
    restart_service()
    start_probe_server()
    AUSGABEN[:] = sorted(skalen())
    if skalen() != alle(1.0):
        info("Größe von einem früheren Lauf: %s – zurück auf Automatik" % skalen())
        groesse("auto")
        restart_service()
    check("Start: Automatik ohne EDID setzt 100 %% auf %s" % ", ".join(AUSGABEN), AUSGABEN and skalen() == alle(1.0),
          skalen())
    check("Start: Ausgabe 1280 x 800", rect() == {"x": 0, "y": 0, "w": 1280, "h": 800}, rect())
    check("Start: Leiste im Bild", *leiste_zu_sehen(800))
    check("Start: Suche meldet Skalierung 1 (cog-Patch 0013)",
          wait_until(lambda: "Fenster: Skalierung 1," in log_von("suche"), 10),
          [z for z in log_von("suche").splitlines() if "Skalierung" in z])
    daemon = daemon_pid()
    n0 = len(reports())
    rc, t = ctl("open", TEST + "/skala.html")
    tid = t.get("id") if isinstance(t, dict) else None
    b = wait_until(lambda: bericht(n0, lambda x: x.get("dpr") == "1" and int(x["w"]) <= 1280), 20)
    check("100 %: Kachel zeichnet mit devicePixelRatio 1", b, b or bericht(n0, bool))
    pid100 = wait_until(lambda: kachel_pid(tid), 10)
    alt = webviews()

    # 200 %: über 100 % hinweg -> sofort (8.12.); alle Webviews starten neu, Gerät und Daemon nicht
    n1 = len(reports())
    z = groesse("200")
    check("200 %: gilt sofort", z.get("neustart") is False and z.get("groesse") == 200, z)
    check("200 %: Sway hat 2", wait_until(lambda: skalen() == alle(2.0), 5), skalen())
    check("200 %: Ausgabe in logischen Pixeln (640 x 400)", rect() == {"x": 0, "y": 0, "w": 640, "h": 400}, rect())
    b = wait_until(lambda: bericht(n1, lambda x: x.get("dpr") == "2" and int(x["w"]) <= 640), 20)
    check("200 %: Kachel lädt neu und zeichnet mit devicePixelRatio 2 in logischer Größe", b, b or bericht(n1, bool))
    pid200 = wait_until(lambda: (lambda p: p if p and p != pid100 else None)(kachel_pid(tid)), 10)
    check("200 %: dieselbe Kachel, neuer Prozess", tid in tiles() and pid200, (pid100, kachel_pid(tid)))
    check("200 %: Leisten und Suche neu gestartet (ungesperrt keine Sperr-Seite)", wait_until(lambda: alle_neu(alt), 15),
          (alt, webviews()))
    gut, r = leiste_unten(640, 400)
    check("200 %: Leiste über die ganze logische Breite, unten", gut, r)
    check("200 %: Leiste im Bild (cog-Patch 0008)", *leiste_zu_sehen(400))
    check("200 %: Daemon lief weiter", daemon_pid() == daemon, (daemon, daemon_pid()))
    check("200 %: neue Suche meldet Skalierung 2 (cog-Patch 0013)",
          wait_until(lambda: "Fenster: Skalierung 2," in log_von("suche"), 10),
          [z for z in log_von("suche").splitlines() if "Skalierung" in z])
    g = startgroesse(suche_pid())
    check("200 %: Suche startet in logischer Größe (cogs 1024 x 768, nicht verdoppelt)",
          g[0] is not None and g[0] <= 1024 and g[1] <= 768, g)
    suche_ueber_der_kachel("200 %")
    w200 = int(b["w"]) if b else 0
    time.sleep(1)
    screenshot("skalierung-200")

    # 150 %: dieselbe ganze Stufe -> sofort, die Kachel läuft weiter
    alt = webviews()
    z = groesse("150")
    check("150 %: gilt sofort", z.get("neustart") is False and z.get("groesse") == 150, z)
    check("150 %: Sway hat 1,5", wait_until(lambda: skalen() == alle(1.5), 5), skalen())
    r = rect()
    check("150 %: Ausgabe neu angeordnet (853 x 533)", r is not None and (r["w"], r["h"]) == (853, 533), r)
    n2 = len(reports())
    b = wait_until(lambda: bericht(n2, lambda x: w200 < int(x["w"]) <= 853), 10)
    check("150 %: Kachel lebt, folgt der neuen Größe und zeichnet weiter mit dpr 2", b and b.get("dpr") == "2",
          b or bericht(n2, bool))
    check("150 %: derselbe Prozess der Kachel", kachel_pid(tid) == pid200, (pid200, kachel_pid(tid)))
    check("150 %: Leisten, Suche und Sperr-Seite laufen weiter", webviews() == alt, (alt, webviews()))
    gut, r = leiste_unten(853, 533)
    check("150 %: Leiste folgt (ganze Breite, unten)", gut, r)
    check("150 %: Leiste im Bild", *leiste_zu_sehen(533))
    time.sleep(1)
    screenshot("skalierung-150")

    # Zurück auf Automatik (100 %) aus den Einstellungen heraus: sofort; die Einstellungs-Kachel kommt am selben
    # Platz wieder und zeigt „Darstellung“ (Bildschirmfoto)
    ctl("befehl", "einstellungen.oeffnen", "bereich=darstellung")
    eid = wait_until(einstellungen, 10)
    check("Einstellungen offen", eid, tiles())
    time.sleep(3)
    screenshot("skalierung-einstellungen-150")
    n3 = len(reports())
    z = groesse("auto")
    check("Automatik: zurück auf 100 % gilt sofort", z.get("neustart") is False and z.get("groesse") == "auto", z)
    check("Automatik: auto 100, aktuell 100, passend 100",
          [(a.get("auto"), a.get("aktuell"), a.get("soll")) for a in z.get("ausgaben", [])]
          == [(100, 100, 100)] * len(AUSGABEN), z.get("ausgaben"))
    check("Automatik: Sway hat 1", wait_until(lambda: skalen() == alle(1.0), 5), skalen())
    b = wait_until(lambda: bericht(n3, lambda x: x.get("dpr") == "1"), 20)
    check("Automatik: Kachel lädt neu, devicePixelRatio 1", b, b or bericht(n3, bool))
    check("Automatik: Einstellungs-Kachel wieder da (dieselbe Kennung)", wait_until(lambda: einstellungen() == eid, 10),
          tiles())
    check("Automatik: Leiste im Bild", *leiste_zu_sehen(800))
    check("Automatik: Daemon lief weiter", daemon_pid() == daemon, (daemon, daemon_pid()))
    time.sleep(3)
    screenshot("skalierung-einstellungen-100")


def main():
    print("Skalierung – Größe der Anzeige")
    try:
        lauf()
    finally:
        groesse("auto")
        restart_service()
        check("Danach wieder 100 %", AUSGABEN and skalen() == alle(1.0), skalen())
    finish()


if __name__ == "__main__":
    main()
