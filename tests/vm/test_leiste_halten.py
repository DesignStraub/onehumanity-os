#!/usr/bin/env python3
"""Leiste: Lage halten, solange der Zeiger auf ihr ist (10.12., PLAN.md 3q; Befund beim Trailer). Das Dock steht
mittig und ist mit einer Website als aktivem Fenster breiter (Domain) als mit einer App. Holte ein Klick in der Leiste
ein anderes Fenster nach vorn, rückten die Bilder unter dem Zeiger weg (Wikipedia gegen eine App: 74 px), und ein
zweiter Klick an derselben Stelle traf daneben. Jetzt bleibt das Element unter dem Zeiger stehen; erst wenn er die
Leiste verlässt, gleitet das Dock zurück in die Mitte.

Geprüft mit einem virtuellen Zeiger, ein Gerät für den ganzen Weg (zeiger.py pfad; endet ein Gerät, meldet Sway
„leave“, und das Dock ginge sofort zurück): Hälften mit der Testseite (Website) und Notizen (App), Notizen aktiv.
Klick auf das Feld der Website im Bild: sie ist aktiv, die Felder stehen still; Zeiger auf die Kacheln: die Felder
rücken nach links (das breitere Dock steht wieder mittig). Klick auf das Feld von Notizen: wieder still; Zeiger weg:
zurück an der Anfangsstelle. Dann ruht der Zeiger auf „+“, und der Rechner kommt dazu (onectl): Er bekommt einen
neuen Desktop (seit 21.12., PLAN.md 3zj, wächst sonst die Ansicht; der Test nutzt deshalb ein eigenes Layout mit den
Feldern der Hälften, das nicht wächst, und löscht es am Ende), links von „+“ erscheint ein Bild mehr, „+“ bleibt unter dem Zeiger (so klickt man es mehrmals
hintereinander); Zeiger weg: das breitere Dock steht wieder mittig. Das neue Bild liegt dann genau dort, wo vorher das
erste lag; gemessen am Feld des Rechners (das erste Bild ist jetzt blasser, .mini ohne .sichtbar). Solange der Zeiger
auf „+“ liegt, zeigen die Bilder, wohin ein weiteres Fenster käme ("neu" der Ausgabe): das Feld des Rechners dann in
dieser Aufteilung.

Gemessen wird die Mitte der Felder: Ring (aktiv) und Hover liegen innen und ringsum gleich breit, die Mitte bleibt.
Der Mauszeiger ist im Bildschirmfoto zu sehen; geklickt wird deshalb unter den Zeilen, in denen der Test die Felder
liest (die Spitze des Pfeils ist seine linke obere Ecke).

Gefunden damit (10.12.): Nach dem Klick auf ein Feld meldete WebKit ein mouseleave mit einer Lage innerhalb der
Fläche; die Leiste hielt sich für verlassen und glitt unter dem Zeiger zurück. Jetzt zählt nur ein Verlassen nach außen.

Dazu (10.12. abends, PLAN.md 3s) Ein/Aus und der Rand, mit einem Gerät, das seine Punkte nach und nach bekommt
(zeiger.py pfad … -: der Test misst unterwegs). Ein/Aus: Klick auf die Website (der Rechner war aktiv), das Dock wird
breiter und steht neben der Mitte; rechts daneben fehlt jetzt der Platz für das Menü. Klick auf Ein/Aus: Das Dock rückt
nicht (bis 10.12. rückte es nach links, und unter dem Zeiger lag „Sperren“, bei mehr Rücken „Neu starten“), das Menü
liegt links neben dem Knopf über der Leiste, „Ausschalten“ am weitesten weg. Ein zweiter Klick an derselben Stelle
schließt es und löst nichts aus. Noch einmal auf, der Zeiger geht auf die Kacheln: Solange das Menü offen ist, bleibt
die Leiste stehen; schließt es nach 8 s von selbst, gleitet sie in die Mitte. Geklickt wird nur auf Ein/Aus, und nur,
wenn feststeht, dass er unter dem Zeiger liegt. Rand (shell.js HALT_RAND): Der Zeiger
ruht auf dem Feld der Website, 16 Favoriten kommen dazu (15 in favoriten.json, die Website per
favorit.hinzufuegen). Bliebe das Feld stehen, ragte das Dock über den rechten Rand hinaus; es endet 12 px davor und
rückt nur so weit wie nötig. Zeiger weg: mittig. Die Favoriten stellt der Test danach wieder her (restart_service
lässt sie stehen).

Als root in der VM (Profil dev), 1280 x 800, Form der Leiste: schwebend (Standard)."""
import json
import os
import pwd
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (BILD_UNTEN_Y, DOCK_Y, MINI_ABSTAND, MINI_B, STATE_DIR, TEST, _pixels, check, ctl,  # noqa: E402
                 felder_im_bild, fenster_rgb, finish, info, nahe, plus_x, restart_service, screenshot, sh,
                 start_probe_server, state, tiles, wait_painted, wait_until, wayland_display, zeile)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
WEG = (640, 200)                        # Zeiger über den Kacheln, nicht auf der Leiste
STILL = 2                               # px: so genau liest der Test die Mitte eines Feldes aus dem Bild
KLICK_Y = BILD_UNTEN_Y + 3              # noch im Feld (Bild 28 px hoch), unter beiden Zeilen von felder_im_bild
FELDER = {"full": [(0, 12)], "halves": [(0, 6), (6, 6)], "columns": [(0, 4), (4, 4), (8, 4)],
          "quarters": [(0, 6), (6, 6), (0, 6), (6, 6)]}    # (x, w) je Feld in Zwölfteln (layout.STANDARD)
# Eigenes Layout mit den Feldern der Hälften: Es wächst nicht, ein drittes Fenster bekommt einen neuen Desktop (3zj)
EIGENES = "Test-Halten"
FELDER[EIGENES] = FELDER["halves"]
DOCK_RAND_Y = DOCK_Y - 20               # oberer Rand des Docks (1 px hell); ein offenes Menü ist dort eine eigene Pille
ECKE = 9                                # so weit innen beginnt der Rand in dieser Zeile (Rundung)
RAND = 12                               # shell.js HALT_RAND: so weit bleibt das gehaltene Dock vom Bildschirmrand
FAVORITEN = os.path.join(STATE_DIR, "favoriten.json")


def mitte_im_bild(layout, feld):
    """Wo die Mitte eines Feldes im Bild liegt, ab dessen linker Kante (px)."""
    x, w = FELDER[layout][feld]
    return (x + w / 2.0) / 12 * MINI_B


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args], check_rc=True)


def pfad(*punkte):
    """Ein Gerät für den ganzen Weg (läuft nebenher): (x, y, halten_ms), halten < 0: dort erst klicken."""
    args = [str(v) for p in punkte for v in p]
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "pfad", str(W), str(H)] + args,
                            stdout=subprocess.PIPE, universal_newlines=True)


def angekommen(z):
    t = z.stdout.readline().split()
    return float(t[3]) if len(t) == 4 and t[0] == "an" else None


def zeiger_laufend():
    """Ein Gerät, das seine Punkte nach und nach bekommt (zeiger.py pfad … -); hin() schickt den nächsten."""
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "pfad", str(W), str(H), "-"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, universal_newlines=True)


def hin(z, x, y, klick=False):
    """Zeiger nach (x, y), dort auf Wunsch klicken; wartet, bis er da ist. Zeit der Ankunft oder None."""
    z.stdin.write("%d %d %s\n" % (int(round(x)), int(round(y)), "-1" if klick else "0"))
    z.stdin.flush()
    return angekommen(z)


def ende(z):
    """Gerät beenden (EOF); der Zeiger sollte dann nicht auf der Leiste liegen (Sway meldet „leave“)."""
    try:
        z.stdin.close()
    except OSError:
        pass
    z.wait(10)


def dock_kanten(raw, x):
    """(links, rechts) des Docks, rechts ausschließlich: der helle Lauf im oberen Rand (DOCK_RAND_Y), der x enthält,
    um die Rundung (ECKE) verlängert. Gemessen am Bild leiste-halten-0-anfang: Rand 420–859, in Höhe DOCK_Y 411–868.
    None: nicht gefunden."""
    laeufe, von = [], None
    for i, p in enumerate(zeile(DOCK_RAND_Y, raw) + [(0, 0, 0)]):
        if max(p) > 6 and von is None:
            von = i
        elif max(p) <= 6 and von is not None:
            laeufe.append((von, i - 1))
            von = None
    for a, b in laeufe:
        if b - a > 40 and a - ECKE <= x <= b + ECKE:
            return a - ECKE, b + ECKE + 1
    return None


def mitte(k):
    return (k[0] + k[1]) / 2.0


def rote_pixel(raw, x0, x1, hell=200):
    """[(x, y)] in Rot (#ff6961 auf dunkler Leiste, wie test_g1) zwischen x0 und x1 in Höhe des Docks. hell 240: nur
    die Schrift „Ausschalten“, nicht die Farbe der Testseite (#e85a5f)."""
    w, _h, b = raw
    out = []
    for y in range(DOCK_Y - 8, DOCK_Y + 8):
        for x in range(max(0, int(x0)), min(w, int(x1))):
            r, g, bl = b[(y * w + x) * 3:(y * w + x) * 3 + 3]
            if r > hell and r - g > 100 and r - bl > 100:
                out.append((x, y))
    return out


def rot(raw, x0, x1):
    """Wie viele rote Pixel: im Knopf Ein/Aus heißt das „offen“ (.energie.offen .ein-aus)."""
    return len(rote_pixel(raw, x0, x1))


def rot_rechts(raw, x0):
    """Rote Pixel rechts von x0: „Ausschalten“ in einer Pille rechts neben dem Dock."""
    return rot(raw, x0, raw[0])


def rote_spalten(raw, x0, x1):
    """Sortierte x der Spalten mit hellroter Schrift („Ausschalten“) zwischen x0 und x1."""
    return sorted(set(x for x, _y in rote_pixel(raw, x0, x1, hell=240)))


def minute_abwarten(noetig=15):
    """Nicht über einen Minutenwechsel messen: Die Uhr der Leiste ändert dabei ihre Breite (wie test_g1)."""
    rest = 60 - time.time() % 60
    if rest < noetig:
        time.sleep(rest + 0.5)


def favoriten_schreiben(inhalt):
    """favoriten.json, wie der Daemon sie hält (one, 0600); None: löschen."""
    if inhalt is None:
        if os.path.lexists(FAVORITEN):
            os.unlink(FAVORITEN)
        return
    tmp = FAVORITEN + ".test"
    with open(tmp, "w") as f:
        f.write(inhalt)
    one = pwd.getpwnam("one")
    os.chown(tmp, one.pw_uid, one.pw_gid)
    os.chmod(tmp, 0o600)
    os.replace(tmp, FAVORITEN)


def gleich(a, b):
    """Beide Felder an derselben Stelle (Mitte, auf STILL genau)."""
    return sorted(a) == sorted(b) and all(abs(a[k][0] - b[k][0]) <= STILL for k in a)


def wechsel(ids, farben, ziel, pos, schritt):
    """Klick auf das Feld von ziel, der Zeiger bleibt dort; dann auf die Kacheln. Lage der Felder danach."""
    z = pfad((pos[ziel][0], KLICK_Y, -2600), (WEG[0], WEG[1], 1600))
    t = angekommen(z)
    ok = wait_until(lambda: state()["focused_tile"] == ids[ziel], 2, 0.05)
    check("%s: Klick auf das Feld von %s holt es nach vorn" % (schritt, ziel), ok, state()["focused_tile"])
    time.sleep(max(0.0, t + 1.0 - time.monotonic()) if t else 1.0)     # Umbau und Gleiten sind vorbei
    gehalten = felder_im_bild(farben)
    screenshot("leiste-halten-%s-gehalten" % schritt)
    check("%s: Zeiger auf der Leiste: die Felder stehen still, das Feld bleibt unter dem Zeiger" % schritt,
          gleich(gehalten, pos), (pos, gehalten))
    angekommen(z)                                                   # Zeiger auf den Kacheln
    time.sleep(1.0)
    mitte = felder_im_bild(farben)
    screenshot("leiste-halten-%s-mitte" % schritt)
    z.wait()
    return mitte


def main():
    print("Leiste: Lage halten, solange der Zeiger auf ihr ist (10.12.)")
    try:
        return pruefen()
    finally:
        ctl("befehl", "leiste.zuruecksetzen")
        ctl("befehl", "layout.loeschen", "name=" + EIGENES)


def pruefen():
    restart_service()
    # Das aktive Fenster unten in der Leiste ist seit 11.12. standardmäßig aus (PLAN.md 3u). Hier geprüft wird, wie die
    # Leiste ihre Lage hält, wenn sie breiter und schmaler wird; mit der Domain der Website (wie bis 3u) wird sie so
    # breit, dass rechts neben ihr kein Platz für das Menü von Ein/Aus bleibt (Teil 4). Darum für den Test an.
    ctl("befehl", "leiste.setzen", "elemente=adresse:mitte")
    start_probe_server()
    rc, r = ctl("befehl", "layout.speichern", "name=" + EIGENES, "felder=0,0,6,12;6,0,6,12")
    rc2, r2 = ctl("layout", EIGENES, "--output", "HEADLESS-1")
    check("eigenes Layout mit den Feldern der Hälften gesetzt", rc == 0 and rc2 == 0, (r, r2))
    ctl("open", TEST + "/A.html", "--output", "HEADLESS-1")
    ok = wait_until(lambda: len(tiles()) == 1 and all(t["ready"] for t in tiles().values()), 30)
    ctl("befehl", "app.oeffnen", "notizen")
    ok = ok and wait_until(lambda: len(tiles()) == 2 and all(t["ready"] for t in tiles().values()), 30)
    check("zwei Felder: die Testseite (Website) und Notizen (App)", ok, tiles())
    if not ok:
        return finish()
    ids = {("web" if t["art"] == "web" else "app"): k for k, t in tiles().items()}
    ctl("focus", ids["app"])
    wait_painted()
    time.sleep(1.5)
    zeiger("bewegen", WEG[0], WEG[1], W, H)
    farben = {a: fenster_rgb(k) for a, k in ids.items()}
    info("Farben auf der Leiste: %s" % {a: "#%02x%02x%02x" % c for a, c in farben.items()})
    check("Website und App haben verschiedene Farben", not nahe(farben["web"], farben["app"], 40), farben)
    time.sleep(0.8)
    pos0 = felder_im_bild(farben)
    check("Bild: zwei Felder, Notizen aktiv", len(pos0) == 2 and state()["focused_tile"] == ids["app"], pos0)
    screenshot("leiste-halten-0-anfang")
    if len(pos0) != 2:
        return finish()

    # Website nach vorn: Das Dock wird breiter (Domain)
    pos1 = wechsel(ids, farben, "web", pos0, "1")
    check("1: Zeiger weg: das breitere Dock steht wieder mittig, die Felder weiter links",
          len(pos1) == 2 and all(pos1[k][0] <= pos0[k][0] - 8 for k in pos0), (pos0, pos1))
    if len(pos1) != 2:
        return finish()
    # Notizen nach vorn: Das Dock wird wieder schmaler
    pos2 = wechsel(ids, farben, "app", pos1, "2")
    check("2: Zeiger weg: die Felder wieder an der Anfangsstelle", gleich(pos2, pos0), (pos0, pos2))

    # „+“: Der Zeiger ruht darauf, ein drittes Fenster kommt auf einen neuen Desktop (ein Bild mehr links von „+“;
    # im eigenen Layout wächst die Ansicht nicht)
    links = pos2["web"][0] - mitte_im_bild("halves", 0)              # linke Kante des Bildes (Website: Feld 0)
    # unten auf „+“ (gleich groß wie ein Bild): Der Pfeil verdeckt keine der beiden Zeilen von felder_im_bild
    z = pfad((int(round(plus_x(links, 1))), KLICK_Y, 6000), (WEG[0], WEG[1], 1600))   # zeiger.py: ganze Zahlen
    t = angekommen(z)
    if t is None:
        check("3: Zeiger liegt auf „+“", False, z.communicate())
        return finish()
    time.sleep(0.6)                                                 # Vorschau zu „+“ steht
    ctl("befehl", "app.oeffnen", "rechner")
    ok = wait_until(lambda: len(tiles()) == 3 and all(x["ready"] for x in tiles().values()) and
                    len((state().get("outputs") or [{}])[0].get("seiten") or []) == 2, 10, 0.05)
    check("3: Rechner offen, auf einem zweiten Desktop", ok, [(x["art"], x.get("slot")) for x in tiles().values()])
    if not ok:
        z.wait()
        return finish()
    rid = next(k for k, x in tiles().items() if x["art"] == "rechner")
    o = state()["outputs"][0]
    seite = o["seiten"][1]
    vor = ((o.get("neu") or {}).get("seiten") or [None, None])[1:2]
    vor = vor[0] if vor else None                                   # derselbe Desktop in der Vorschau zu „+“
    if not all(x and x.get("layout") in FELDER and rid in (x.get("kacheln") or []) for x in (seite, vor)):
        check("3: Aufteilung des neuen Desktops bekannt, jetzt und in der Vorschau", False, (seite, vor))
        z.wait()
        return finish()
    versatz = mitte_im_bild(vor["layout"], vor["kacheln"].index(rid))           # Zeiger auf „+“: mit Vorschau
    versatz4 = mitte_im_bild(seite["layout"], seite["kacheln"].index(rid))      # Zeiger weg
    rechner = {"rechner": fenster_rgb(rid)}
    info("Rechner auf der Leiste: #%02x%02x%02x, neuer Desktop: %s, in der Vorschau: %s" %
         (rechner["rechner"] + (seite, vor)))
    time.sleep(0.8)                                                 # Umbau und Gleiten sind vorbei
    r3 = felder_im_bild(rechner).get("rechner")
    rechtzeitig = t is not None and time.monotonic() < t + 5.5      # der Zeiger lag dabei noch auf „+“
    screenshot("leiste-halten-3-plus")
    check("3: Zeiger auf „+“: es bleibt unter ihm, das neue Bild liegt, wo das erste lag",
          rechtzeitig and r3 is not None and abs(r3[0] - (links + versatz)) <= STILL,
          (links, versatz, r3, "gemessen nach %.1f s" % (time.monotonic() - t) if t else None))
    angekommen(z)
    time.sleep(1.0)
    r4 = felder_im_bild(rechner).get("rechner")
    screenshot("leiste-halten-3-mitte")
    z.wait()
    # mittig: ein Bild mehr (MINI_B + MINI_ABSTAND), sonst gleich breit (Notizen und Rechner: Farbe und „ד)
    halb = (MINI_B + MINI_ABSTAND) / 2.0
    check("3: Zeiger weg: das breitere Dock steht wieder mittig",
          r4 is not None and abs(r4[0] - (links + versatz4 + halb)) <= STILL + 1, (links, versatz4, r4))
    if r4 is None:
        return finish()
    # Das erste Bild ist jetzt blass (sein Desktop ist nicht sichtbar), seine Farben findet felder_im_bild nicht: Das
    # Feld der Website liegt ein Bild links vom Bild des Rechners, dort an derselben Stelle wie zu Anfang
    ein_aus(ids, farben, r4[0] - versatz4 - (MINI_B + MINI_ABSTAND) + mitte_im_bild("halves", 0))
    rand(farben)
    restart_service()                                               # die Leiste ohne die Favoriten des Tests
    return finish()


def ein_aus(ids, farben, web_x):
    """4: Ein/Aus bei gehaltener Leiste. Vorher: der Rechner aktiv, das Dock mittig, der Zeiger auf den Kacheln;
    web_x: Mitte des (blassen) Feldes der Website."""
    minute_abwarten()
    z = zeiger_laufend()
    try:
        hin(z, web_x, KLICK_Y, klick=True)
        ok = wait_until(lambda: state()["focused_tile"] == ids["web"], 2, 0.05)
        time.sleep(1.0)                                             # Umbau und Gleiten sind vorbei
        raw = _pixels()
        f, k = felder_im_bild(farben, raw), dock_kanten(raw, web_x)
        check("4: Klick auf die Website: ihr Feld bleibt unter dem Zeiger, das breitere Dock steht neben der Mitte",
              ok and "web" in f and abs(f["web"][0] - web_x) <= STILL + 1 and k and mitte(k) - W / 2.0 > 20,
              (web_x, f, k))
        if not k or "web" not in f:
            return
        # Rechts neben dem gehaltenen Dock fehlt der Platz für das Menü (1280 px). Bis 10.12. rückte das Dock dafür
        # nach links, und unter dem Zeiger lag „Sperren“ (bei mehr Rücken „Neu starten“, PLAN.md 3s)
        knopf = k[1] - 25                               # Ein/Aus: der letzte Knopf, 36 px breit, 6 px Rand (test_g1)
        hin(z, knopf, DOCK_Y, klick=True)
        time.sleep(0.9)
        raw = _pixels()
        f1, aus = felder_im_bild(farben, raw), rote_spalten(raw, 0, k[1] - 44)
        knopf_rot = rot(raw, k[1] - 42, k[1] - 6)
        screenshot("leiste-halten-4-menue")
        fest = gleich(f1, f) and knopf_rot > 15
        check("4: Ein/Aus: Das Dock rückt nicht, der Knopf (offen: rot) bleibt unter dem Zeiger", fest,
              (f, f1, knopf_rot))
        check("4: Das Menü liegt links neben dem Knopf über der Leiste, „Ausschalten“ am weitesten weg",
              aus and max(aus) < knopf - 150 and rot_rechts(raw, k[1]) == 0,
              (aus[:1], aus[-1:], knopf, rot_rechts(raw, k[1])))
        if not fest:
            return                                      # kein Klick mehr: unter dem Zeiger könnte ein Eintrag liegen
        hin(z, knopf, DOCK_Y, klick=True)               # nach den 450 ms der Sperre
        time.sleep(0.6)
        raw = _pixels()
        f2 = felder_im_bild(farben, raw)
        check("4: Ein zweiter Klick auf Ein/Aus schließt das Menü, nichts ausgelöst, das Dock steht",
              rot(raw, k[1] - 42, k[1] - 6) == 0 and not rote_spalten(raw, 0, k[1] - 44) and gleich(f2, f)
              and not state().get("gesperrt") and len(tiles()) == 3,
              (rot(raw, k[1] - 42, k[1] - 6), rote_spalten(raw, 0, k[1] - 44)[:3], f2, state().get("gesperrt")))
        # Noch einmal auf, dann geht der Zeiger: Solange das Menü offen ist, bleibt die Leiste stehen
        t = hin(z, knopf, DOCK_Y, klick=True)
        time.sleep(0.9)
        offen = rot(_pixels(), k[1] - 42, k[1] - 6) > 15
        hin(z, WEG[0], WEG[1])
        time.sleep(1.5)
        raw = _pixels()
        f3 = felder_im_bild(farben, raw)
        screenshot("leiste-halten-4-menue-zeiger-weg")
        check("4: Wieder offen, Zeiger weg: die Leiste bleibt stehen, das Menü offen",
              offen and gleich(f3, f) and rot(raw, k[1] - 42, k[1] - 6) > 15, (offen, f, f3))
        if t is not None:
            time.sleep(max(0.0, t + 8.0 + 1.2 - time.monotonic()))     # das Menü schließt nach 8 s von selbst
        raw = _pixels()
        k4 = dock_kanten(raw, W // 2)
        screenshot("leiste-halten-4-mitte")
        check("4: Menü zu (nach 8 s): die Leiste steht wieder mittig, nichts ausgelöst",
              k4 and abs(mitte(k4) - W / 2.0) <= 1.5 and rot(raw, k4[1] - 42, k4[1] - 6) == 0
              and not state().get("gesperrt") and len(tiles()) == 3, (k4, state().get("gesperrt"), len(tiles())))
    finally:
        ende(z)


def rand(farben):
    """5: Rand (HALT_RAND). Vorher: die Website aktiv, das Dock mittig, der Zeiger auf den Kacheln."""
    alt = None
    if os.path.isfile(FAVORITEN):
        with open(FAVORITEN) as f:
            alt = f.read()
    minute_abwarten()
    p = felder_im_bild(farben)
    if "web" not in p:
        check("5: Feld der Website im Bild", False, p)
        return
    z = zeiger_laufend()
    try:
        hin(z, p["web"][0], KLICK_Y)                                # ruht dort, ohne Klick (sie ist schon aktiv)
        time.sleep(0.8)
        raw = _pixels()
        f0, k0 = felder_im_bild(farben, raw), dock_kanten(raw, p["web"][0])
        favoriten_schreiben(json.dumps({"version": 1, "favoriten": [
            {"typ": "kachel", "url": TEST + "/A.html?favorit=%d" % i} for i in range(1, 16)]}))
        rc, r = ctl("befehl", "favorit.hinzufuegen")                # die Website als 16.; der Daemon meldet den Zustand
        ok = rc == 0 and wait_until(lambda: len((state().get("favoriten") or {}).get("liste") or []) == 16, 5)
        check("5: 16 Favoriten (15 aus der Datei, die Website per favorit.hinzufuegen)", ok, r)
        time.sleep(1.2)
        raw = _pixels()
        f1 = felder_im_bild(farben, raw)
        k1 = dock_kanten(raw, f1["web"][0]) if "web" in f1 else None
        screenshot("leiste-halten-5-rand")
        if not (k0 and k1 and "web" in f0):
            check("5: Dock und Feld der Website im Bild", False, (k0, k1, f0, f1))
            return
        breite = k1[1] - k1[0]
        ueber = k0[0] + breite - (W - RAND)                         # so weit ragte es hinaus, bliebe das Feld stehen
        info("Dock vorher %s, mit 16 Favoriten %s (%d px breit), ohne Grenze %d px über dem Rand" %
             (k0, k1, breite, ueber))
        check("5: Ohne Grenze ragte das breitere Dock über den rechten Rand", ueber > 20, ueber)
        check("5: Es endet 12 px vor dem rechten Rand", abs(k1[1] - (W - RAND)) <= 1.5, k1)
        check("5: Es rückt nur so weit wie nötig: das Feld unter dem Zeiger um ebenso viel nach links",
              abs((f0["web"][0] - f1["web"][0]) - ueber) <= STILL + 1, (f0, f1, ueber))
        hin(z, WEG[0], WEG[1])
        time.sleep(1.2)
        raw = _pixels()
        k2 = dock_kanten(raw, W // 2)
        screenshot("leiste-halten-5-mitte")
        check("5: Zeiger weg: das breite Dock steht wieder mittig",
              k2 is not None and abs(mitte(k2) - W / 2.0) <= 1.5 and abs((k2[1] - k2[0]) - breite) <= 2,
              (k2, breite))
    finally:
        ende(z)
        favoriten_schreiben(alt)
        info("Favoriten wiederhergestellt (%s)" % ("die vorige Datei" if alt is not None else "keine Datei"))


if __name__ == "__main__":
    sys.exit(main())
