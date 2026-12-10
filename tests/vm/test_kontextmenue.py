#!/usr/bin/env python3
"""Einfaches Kontextmenü (PLAN.md 3t, cog-Patch 0017, Paket ab +onehumanity17). Als root in der VM (Profil dev),
headless, eine Kachel im Layout „full“. Testseite /kontext.html (Bild, Link, markierter Absatz, Feld) und der
virtuelle Zeiger (zeiger.py rechtsklick/klick). Geprüft:
- die rechte Taste behält cog: Die Seite bekommt keinen Rechtsklick, Linksklicks danach kommen an (WPE 2.48 nahm nach
  einem Rechtsklick keinen Mausklick mehr an; Leiste und Dateien behalten ihre eigenen Menüs, siehe test_dateien_neu,
  test_dateien_kopieren und die Tests der Leiste)
- leere Stelle ohne Markierung (nur der Cursor nach einem Klick ins Leere): kein Menü; markierter Text: „Kopieren“,
  eingefügt kommt der Text an (Umlaute, €, CJK); „Kopieren“ auch auf dem Bild, solange Text markiert ist
- Bild: „Bild herunterladen“ legt die Datei im Eingang ab (gleiche Bytes), ein zweites Mal als „kontext (2).png“;
  liegt dort schon „kontext (3).png.wkdownload“ (WebKits Zwischendatei), wird es „kontext (4).png“, die Datei bleibt
- Link: „Link herunterladen“; der Name der Website ("../", U+202E, Punkt am Anfang) kommt bereinigt an, nichts
  außerhalb des Eingangs
- Esc schließt; Pfeil und Enter wählen; ein Klick daneben schließt, die Seite bekommt ihn nicht (der nächste schon)
- neue Seite (F5, F4) unter dem stehenden Zeiger: kein Bild der Seite davor; nach einer Bewegung wieder „Bild
  herunterladen“, auch wenn WebKit dasselbe Bild nicht noch einmal meldet
- Downloads, die eine Seite selbst anstößt, lehnt cog ab: keine Datei, nirgends; die Seite bleibt
- der Daemon meldet jeden Download (Journal), keine Kachel endet
"""
import os
import pwd
import re
import subprocess
import sys
import time
import unicodedata
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, TEST, _pixels, check, cog_nr, ctl, finish, info, log_von, reports,  # noqa: E402
                 restart_service, screenshot, sh, start_probe_server, state, tasten, tiles, wait_until,
                 wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
EINGANG = "/home/one/Dateien/Eingang"
TEXT = "Markiert: Grüße, 5 € – 漢字"            # wie KONTEXT_TEXT in probe_server.py
MENUE = (0x2c, 0x2c, 0x2e)                       # Hintergrund des Menüs (Patch 0017)
SEITE = (0x33, 0x44, 0x55)                       # Hintergrund von /kontext.html
ZEILE, RAND, VERSATZ = 30, 5, 2                  # Patch 0017: Höhe eines Eintrags, Rand oben, Abstand zum Zeiger
BILD, LINK, ABSATZ, FELD, LEER = (120, 100), (70, 215), (60, 295), (200, 400), (900, 600)


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args + (W, H)], check_rc=True)


def kachel():
    return next((t for t in state()["outputs"][0]["tiles"] if "/kontext.html" in t["url"]), None)


def bildschirm(stelle):
    r = kachel()["rect"]
    return r["x"] + stelle[0], r["y"] + stelle[1]


def berichte(art):
    return [r for r in reports() if r.get("seite") == "kontext" and r.get("art") == art]


def log():
    t = kachel()
    return log_von("tile-" + t["id"]) if t else ""


def zeilen(marke):
    """Zeilen mit „(Patch 0017)“ und marke aus dem Log der Kachel (ohne Vorspann und Zeit)."""
    out = []
    for z in log().splitlines():
        if "(Patch 0017)" in z and marke in z:
            out.append(re.sub(r"^Cog-Wayland-Message: (?:[0-9:.]+: )?", "", z))
    return out


def warte_zeile(marke, vorher, timeout=10):
    neu = wait_until(lambda: zeilen(marke)[vorher:], timeout)
    return neu[0] if neu else None


def menue_offen(x, y):
    """Liegt das Menü rechts unter dem Zeiger (x, y)? Fläche oben im Menü, neben dem ersten Eintrag."""
    w, _h, raw = _pixels()
    px, py = x + VERSATZ + 120, y + VERSATZ + 3
    i = (py * w + px) * 3
    return all(abs(raw[i + k] - MENUE[k]) <= 3 for k in range(3))


def eintrag(x, y, i):
    """Bildschirmstelle des Eintrags i im Menü, das sich beim Rechtsklick auf (x, y) öffnete."""
    return x + VERSATZ + 40, y + VERSATZ + RAND + i * ZEILE + ZEILE // 2


def rechtsklick(stelle, erwartet):
    """Rechtsklick; prüft die Einträge laut Log; gibt die Bildschirmstelle zurück (oder None ohne Menü)."""
    x, y = bildschirm(stelle)
    vorher = len(zeilen("Kontextmenue: "))
    zeiger("rechtsklick", x, y)
    z = warte_zeile("Kontextmenue: ", vorher)
    check("Rechtsklick: Menü „%s“" % erwartet, z == "Kontextmenue: %s (Patch 0017)" % erwartet, z)
    if erwartet == "leer":
        return None
    check("Menü zu sehen (%s)" % erwartet, wait_until(lambda: menue_offen(x, y), 5))
    return x, y


def eingang():
    try:
        return set(os.listdir(EINGANG))
    except OSError:
        return set()


def lesen(name):
    with open(os.path.join(EINGANG, name), "rb") as f:
        return f.read()


def holen(pfad):
    with urllib.request.urlopen(TEST + pfad, timeout=5) as r:
        return r.read()


def name_ok(name):
    return (name and not name.startswith(".") and name == name.strip() and "/" not in name and "\\" not in name
            and not any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") for c in name)
            and len(name.encode()) <= 255)


def herunterladen(stelle, art, i=0):
    """Rechtsklick und Eintrag i wählen; wartet auf „Download fertig“. -> neuer Name im Eingang oder None."""
    vor = eingang()
    p = rechtsklick(stelle, art)
    if p is None:
        return None
    n = len(zeilen("Download fertig: "))
    zeiger("klick", *eintrag(p[0], p[1], i))
    fertig = warte_zeile("Download fertig: ", n, 20)
    check("Download fertig (%s)" % art, fertig, zeilen("Download")[-3:])
    neu = wait_until(lambda: eingang() - vor, 5) or set()
    check("genau eine neue Datei im Eingang (%s)" % art, len(neu) == 1, neu)
    name = sorted(neu)[0] if neu else None
    if fertig and name:
        check("Log nennt dieselbe Datei", fertig.startswith("Download fertig: %s (" % name), (fertig, name))
    return name


def auswahl():
    """Was die Seite markiert hat (F3: typ None/Caret/Range, text, fokus)."""
    vorher = len(berichte("auswahl"))
    tasten("-k", "F3")
    neu = wait_until(lambda: berichte("auswahl")[vorher:], 5)
    return neu[-1] if neu else {}


def knoepfe(maus):
    return [m.get("knopf") for m in berichte("maus")[maus:]]


def kopieren():
    print("Kopieren")
    zeiger("klick", *bildschirm(LEER))                  # hebt die Markierung vom Laden auf
    time.sleep(0.3)
    a = auswahl()
    check("nach dem Klick ins Leere: Cursor, nichts markiert", a.get("typ") == "Caret", a)
    maus = len(berichte("maus"))
    rechtsklick(LEER, "leer")                           # Copy allein ginge mit dem Cursor (Editor::canCopy)
    check("ohne Einträge kein Menü", not menue_offen(*bildschirm(LEER)))
    zeiger("klick", *bildschirm(LEER))
    wait_until(lambda: "0" in knoepfe(maus), 5)
    time.sleep(0.3)
    check("die Seite bekommt den Rechtsklick nicht, den Linksklick danach schon", knoepfe(maus) == ["0"],
          knoepfe(maus))
    tasten("-k", "F2")                                  # Absatz wieder markieren
    time.sleep(0.3)
    p = rechtsklick(ABSATZ, "kopieren")
    if p is None:
        return
    time.sleep(0.3)
    screenshot("kontextmenue-kopieren")
    n = len(zeilen("ausgefuehrt"))
    zeiger("klick", *eintrag(p[0], p[1], 0))
    z = warte_zeile("ausgefuehrt", n)
    check("„Kopieren“ ausgeführt", z == "Kontextmenue ausgefuehrt: kopieren (Patch 0017)", z)
    check("Menü danach zu", wait_until(lambda: not menue_offen(*p), 5))
    zeiger("klick", *bildschirm(FELD))
    time.sleep(0.3)
    vorher = len(berichte("eingefuegt"))
    tasten("-M", "ctrl", "-k", "v", "-m", "ctrl")
    neu = wait_until(lambda: berichte("eingefuegt")[vorher:], 10)
    check("eingefügt kommt der markierte Text an", neu and neu[-1].get("text") == TEXT, neu)


def bild():
    print("Bild herunterladen")
    png = holen("/kontext.png")
    a = herunterladen(BILD, "bild")
    check("Name aus der Adresse: kontext.png", a == "kontext.png", a)
    if a:
        check("gleiche Bytes wie auf dem Server", lesen(a) == png)
        st = os.stat(os.path.join(EINGANG, a))
        _rc, besitzer, _e = sh(["stat", "-c", "%U", os.path.join(EINGANG, a)])
        check("gehört one", besitzer.strip() == "one", besitzer)
        info("kontext.png: %d Byte, Rechte %o" % (st.st_size, st.st_mode & 0o777))
        try:
            info("erweiterte Attribute: %s" % os.listxattr(os.path.join(EINGANG, a)))
        except OSError as e:
            info("erweiterte Attribute: %s" % e)
    b = herunterladen(BILD, "bild")
    check("zweites Mal: „kontext (2).png“, nichts überschrieben", b == "kontext (2).png", b)
    if b:
        check("auch gleiche Bytes", lesen(b) == png)
    # WebKit lädt in „Name.wkdownload“ und ersetzt eine Datei dieses Namens (mit Sicherung „~“; in der Test-VM mit cog
    # ohne diese Prüfung gesehen, 10.12.): Sie zählt als vergeben
    zwischen = os.path.join(EINGANG, "kontext (3).png.wkdownload")
    with open(zwischen, "wb") as f:
        f.write(b"NICHT ANFASSEN\n")
    os.chmod(zwischen, 0o600)
    one = pwd.getpwnam("one")
    os.chown(zwischen, one.pw_uid, one.pw_gid)
    try:
        c = herunterladen(BILD, "bild")
        check("„kontext (3).png.wkdownload“ gab es schon: „kontext (4).png“", c == "kontext (4).png", c)
        try:
            with open(zwischen, "rb") as f:
                inhalt = f.read()
        except OSError as e:
            inhalt = e
        check("die Datei daneben bleibt, wie sie war", inhalt == b"NICHT ANFASSEN\n", inhalt)
        check("keine Sicherung von WebKit („~“)", not os.path.lexists(zwischen + "~"))
    finally:
        for p in (zwischen, zwischen + "~"):
            if os.path.lexists(p):
                os.unlink(p)


def link():
    print("Link herunterladen (bösartiger Name)")
    name = herunterladen(LINK, "link")
    info("Name im Eingang: %r" % name)
    check("Name bereinigt (kein Pfad, kein Punkt vorn, keine Steuer- oder Richtungszeichen)", name_ok(name), name)
    if name:
        check("Inhalt wie auf dem Server", lesen(name) == holen("/kontext-datei.bin"))
    _rc, out, _e = sh(["find", "/home/one", "/run/onehumanity-os", "/tmp", "/var/tmp", "-xdev",
                       "-name", "*nib.exe*", "-not", "-path", EINGANG + "/*"])
    check("nichts außerhalb des Eingangs", not out.strip(), out)


def tasten_und_daneben():
    print("Esc, Pfeiltasten, Klick daneben")
    p = rechtsklick(BILD, "bild")
    if p:
        time.sleep(0.3)
        screenshot("kontextmenue-bild")
        n = len(zeilen("Kontextmenue zu"))
        tasten("-k", "Escape")
        z = warte_zeile("Kontextmenue zu", n)
        check("Esc schließt", z == "Kontextmenue zu: esc (Patch 0017)", z)
        check("Menü weg", wait_until(lambda: not menue_offen(*p), 5))
    vor = eingang()
    p = rechtsklick(BILD, "bild")
    if p:
        n = len(zeilen("ausgefuehrt"))
        tasten("-k", "Down", "-k", "Return")
        z = warte_zeile("ausgefuehrt", n)
        check("Pfeil und Enter wählen den Eintrag", z == "Kontextmenue ausgefuehrt: bild (Patch 0017)", z)
        neu = wait_until(lambda: eingang() - vor, 20) or set()
        check("dritte Datei: „kontext (3).png“", neu == {"kontext (3).png"}, neu)
    p = rechtsklick(BILD, "bild")
    if p:
        n = len(zeilen("Kontextmenue zu"))
        maus = len(berichte("maus"))
        x, y = bildschirm(LEER)
        zeiger("klick", x, y)
        z = warte_zeile("Kontextmenue zu", n)
        check("Klick daneben schließt", z == "Kontextmenue zu: daneben (Patch 0017)", z)
        time.sleep(0.8)
        links = [m for m in berichte("maus")[maus:] if m.get("knopf") == "0"]
        check("die Seite bekommt diesen Klick nicht", not links, links)
        zeiger("klick", x, y)
        check("den nächsten Klick schon",
              wait_until(lambda: [m for m in berichte("maus")[maus:] if m.get("knopf") == "0"], 5))
    print("Markierter Text und Bild")
    tasten("-k", "F2")                                  # Absatz markieren
    time.sleep(0.3)
    p = rechtsklick(BILD, "kopieren,bild")
    if p:
        tasten("-k", "Escape")
        check("Menü wieder zu", wait_until(lambda: not menue_offen(*p), 5))


def seite_laedt_herunter():
    print("Download, den die Seite selbst anstößt")
    vor = eingang()
    rc, t = ctl("open", TEST + "/zum-download.html")
    check("Kachel geöffnet", rc == 0 and t, t)
    if rc != 0 or not t:
        return
    key = "tile-" + t["id"]
    check("cog lehnt ab: „Download der Seite abgelehnt“",
          wait_until(lambda: "Download der Seite abgelehnt (Patch 0017)" in log_von(key), 15), log_von(key)[-600:])
    check("die Seite bleibt (Patch 0015)", wait_until(lambda: "Seite bleibt (Patch 0015)" in log_von(key), 10),
          log_von(key)[-400:])
    time.sleep(1.0)
    check("nichts Neues im Eingang", eingang() == vor, eingang() - vor)
    _rc, out, _e = sh(["find", "/home/one", "/run/onehumanity-os", "/tmp", "/var/tmp", "-xdev",
                       "-name", "bericht*.bin"])
    check("bericht.bin nirgends (auch nicht im Profil)", not out.strip(), out)
    ctl("close", t["id"])
    wait_until(lambda: t["id"] not in tiles(), 10)


def zeiger_laufend():
    """Ein Gerät für den ganzen Weg (zeiger.py pfad … -): Zwischen zwei Punkten steht der Zeiger still."""
    return subprocess.Popen(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
                             os.path.join(HERE, "zeiger.py"), "pfad", str(W), str(H), "-"],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, universal_newlines=True)


def hin(z, stelle, rechts=False):
    """Zeiger zur Stelle der Seite, dort auf Wunsch rechts klicken. Dieselbe Stelle noch einmal: keine Bewegung."""
    x, y = bildschirm(stelle)
    z.stdin.write("%d %d %s\n" % (x, y, "r0" if rechts else "0"))
    z.stdin.flush()
    return z.stdout.readline().startswith("an ")


def menue_ohne_bewegung(z, stelle, wort, erwartet):
    vorher = len(zeilen("Kontextmenue: "))
    hin(z, stelle, rechts=True)
    m = warte_zeile("Kontextmenue: ", vorher)
    check("%s: Menü „%s“" % (wort, erwartet), m == "Kontextmenue: %s (Patch 0017)" % erwartet, m)
    if m and "leer" not in m:
        tasten("-k", "Escape")
        wait_until(lambda: zeilen("Kontextmenue zu: ")[-1:] == ["Kontextmenue zu: esc (Patch 0017)"], 5)
    time.sleep(0.3)


def alte_seite():
    """Was unter dem Zeiger liegt, meldet WebKit nur nach einer Bewegung und nur, wenn es sich ändert. Nach einer
    neuen Seite gilt es erst wieder, wenn sich der Zeiger bewegt hat: kein Bild der Seite davor."""
    print("Neue Seite unter dem stehenden Zeiger")
    z = zeiger_laufend()
    try:
        check("Zeiger über dem Bild", hin(z, BILD))
        time.sleep(0.5)
        bereit = len(berichte("bereit"))
        tasten("-k", "F5")                              # cog lädt neu, im selben Prozess
        check("neu geladen (F5)", wait_until(lambda: len(berichte("bereit")) > bereit, 10))
        time.sleep(0.8)
        menue_ohne_bewegung(z, BILD, "nach F5, Zeiger still", "kopieren")
        weiter = (BILD[0] + 6, BILD[1] + 6)             # noch auf dem Bild: WebKit meldet nichts Neues
        hin(z, weiter)
        time.sleep(0.3)
        menue_ohne_bewegung(z, weiter, "bewegt, dasselbe Bild", "kopieren,bild")
        bereit = len(berichte("bereit"))
        tasten("-k", "F4")                              # dieselbe Seite ohne Bild
        check("Seite ohne Bild geladen", wait_until(
            lambda: [b for b in berichte("bereit")[bereit:] if b.get("ohne") == "1"], 10))
        time.sleep(0.8)
        menue_ohne_bewegung(z, weiter, "Seite ohne Bild, Zeiger still", "kopieren")
        hin(z, BILD)
        time.sleep(0.3)
        menue_ohne_bewegung(z, BILD, "Seite ohne Bild, bewegt", "kopieren")
    finally:
        try:
            z.stdin.close()
        except OSError:
            pass
        z.wait(10)


def main():
    print("Kontextmenü (Patch 0017)")
    nr = cog_nr()
    info("cog +onehumanity%d" % nr)
    if not check("unser cog ab +onehumanity17 (Patch 0017)", nr >= 17, nr):
        finish()
    start_probe_server()
    restart_service()
    start = time.time()
    vorher = eingang()
    try:
        ctl("layout", "full", "--output", "HEADLESS-1")
        ctl("open", TEST + "/kontext.html?name=k1")
        check("Testseite offen", wait_until(lambda: kachel() and kachel().get("visible"), 15))
        check("Testseite bereit", wait_until(lambda: berichte("bereit"), 15), berichte("bereit"))
        tid = kachel()["id"]
        time.sleep(1.5)
        kopieren()
        bild()
        link()
        tasten_und_daneben()
        alte_seite()
        _rc, journal, _e = sh(["journalctl", "-u", SERVICE, "--since", "@%d" % int(start), "-o", "cat",
                               "--no-pager"])
        gemeldet = journal.count("Download in den Eingang: tile-%s," % tid)
        check("Daemon: jeder Download gemeldet (Dateien laden neu)", gemeldet == 5, gemeldet)
        check("Kachel läuft noch", tid in tiles())
        rechts = [m for m in berichte("maus") if m.get("knopf") == "2"]
        check("die Seite bekam keinen einzigen Rechtsklick (cog behält die Taste)", not rechts, rechts)
        ctl("close", tid)                            # im Layout „full“ gibt es nur ein Feld
        wait_until(lambda: tid not in tiles(), 10)
        seite_laedt_herunter()
    finally:
        for tid in list(tiles()):
            ctl("close", tid)
        for name in eingang() - vorher:              # nur, was dieser Test angelegt hat
            try:
                os.unlink(os.path.join(EINGANG, name))
            except OSError as e:
                info("aufräumen: %s" % e)
    finish()


if __name__ == "__main__":
    main()
