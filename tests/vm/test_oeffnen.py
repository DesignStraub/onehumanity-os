#!/usr/bin/env python3
"""Standard-Öffner (Vorschlag 4, 7.12., PLAN.md 3l): Dateien mit einer installierten App öffnen. Als root in der VM
(Profil dev), mit dem Testserver statt GitHub (wie A3).

Die Test-App (tests/vm/github_server.py, "oeffnet": bild, text, audio) liest beim Laden und bei jedem focus
/.eingang/liste.json und die neueste Datei daraus und meldet beides über ihre Adresse (ok.html?eingang=…&nr=…).
Dazu fragt sie drei Pfade aus dem Eingang hinaus ab. Geprüft:
- Ohne Wahl öffnen Bilder weiter in der Ansicht, auch mit installierter App; Audio (nur die App) lehnt der Daemon
  mit Hinweis auf Einstellungen → Dateien ab.
- oeffnen.setzen bild app:<kennung>: datei.oeffnen startet die App neben Dateien, sie liest Name, Größe und Bytes der
  Datei aus ihrem Eingang. Der Eingang ist ein harter Link auf die Datei; cog liefert einen Ordner mit zufälligem
  Namen im Profil aus (Symlinks auf die Version, .eingang auf den Eingang). Kein Pfad führt aus dem Eingang hinaus.
- Ist die App offen, kommt ihre Kachel nach vorn, und sie liest die zweite Datei beim focus.
- Kachel zu: Eingang weg, Originale bleiben. Neustart des Daemons räumt Reste weg, die Wahl bleibt.
- App entfernt: Bilder öffnen wieder in der Ansicht.

focus gibt es unter Wayland nur mit Tastatur (siehe test_fokus.py): Der Test hält eine virtuelle Tastatur (wtype).
"""
import json
import os
import pwd
import shutil
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, STATE_DIR, TEST, check, ctl, finish, info, png, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, stop_service, tiles, wait_until, wayland_display)
from test_a3 import (UNIT, angezeigt, aufraeumen, befehl, dropin, kachel, server_starten, steuer)  # noqa: E402

REPO = "a3-test/oeffner"
APP = "a3-test-oeffner"
D = "/home/one/Dateien"
EINGANG = os.path.join(D, ".app-eingang")
WAHL = os.path.join(STATE_DIR, "oeffnen-mit.json")
GRUEN = (52, 199, 89)
DATEIEN = {"OH-Urlaub.png": png(320, 200, GRUEN), "OH-Strand.png": png(64, 48, (255, 159, 10)),
           "OH-Lied.mp3": b"ID3\x04\x00" + b"\0" * 64, "Geheim.txt": b"geheim\n"}


def dateien_anlegen():
    os.makedirs(os.path.join(D, "Eingang"), exist_ok=True)
    for name, inhalt in DATEIEN.items():
        pfad = os.path.join(D, "Eingang", name)
        with open(pfad, "wb") as f:
            f.write(inhalt)
        os.chmod(pfad, 0o600)
    sh(["chown", "-hR", "one:one", D])


def dateien_weg():
    for name in DATEIEN:
        try:
            os.unlink(os.path.join(D, "Eingang", name))
        except FileNotFoundError:
            pass
    shutil.rmtree(EINGANG, ignore_errors=True)
    for p in (WAHL, WAHL + ".tmp"):
        try:
            os.unlink(p)
        except FileNotFoundError:
            pass


def meldung():
    """Was die App zuletzt über ihre Adresse gemeldet hat (dict), None solange sie nichts gemeldet hat."""
    t = kachel(APP)
    u = (t or {}).get("current_url") or ""
    pref = "oneapp://%s/ok.html?" % APP
    if not u.startswith(pref):
        return None
    return {k: v[0] for k, v in urllib.parse.parse_qs(u[len(pref):], keep_blank_values=True).items()}


def gemeldet_nr(nr):
    return wait_until(lambda: (meldung() or {}).get("nr") == str(nr) and meldung(), 30)


def oeffnen(name):
    ok, r = befehl("datei.oeffnen", "ordner=Eingang", "name=" + name)
    return ok, r


def optionen():
    ok, r = befehl("oeffnen.optionen")
    return {t["typ"]: t for t in r["typen"]} if ok else {}


def cog_der_app():
    """(pid, Ordner aus --dir-handler) des cog der App oder (None, None)."""
    _rc, out, _e = sh(["pgrep", "-u", "one", "-f", "^cog .* oneapp://%s/" % APP])
    pids = [int(p) for p in out.split()]
    if len(pids) != 1:
        return None, None
    with open("/proc/%d/cmdline" % pids[0], "rb") as f:
        args = [a.decode() for a in f.read().split(b"\0")]
    d = [a[len("--dir-handler=oneapp:"):] for a in args if a.startswith("--dir-handler=oneapp:")]
    return pids[0], d[0] if len(d) == 1 else None


def eingaenge():
    return sorted(os.listdir(EINGANG)) if os.path.isdir(EINGANG) else []


def pruefen():
    # --- Installieren ------------------------------------------------------------------------------------------
    steuer("neu?" + urllib.parse.urlencode({"repo": REPO, "name": "Öffner", "version": "1.0.0",
                                            "oeffnet": "bild,text,audio"}))
    ok, d = befehl("store.details", REPO)
    check("Store zeigt, welche Typen die App öffnet (Manifest)", ok and (d.get("manifest") or {}).get("oeffnet")
          == ["bild", "text", "audio"], d if not ok else d.get("manifest"))
    ok, r = befehl("app.installieren", REPO, "v1.0.0", angezeigt(d))
    check("App installiert", ok and r.get("name") == APP, r)
    o = optionen()
    check("Zur Wahl für Bilder: Ansicht und die App (Name aus dem Manifest), gewählt: Ansicht",
          o.get("bild", {}).get("wahl") == "ansicht" and o["bild"]["optionen"]
          == [{"wert": "ansicht", "titel": None}, {"wert": "app:" + APP, "titel": "Öffner"}], o.get("bild"))
    check("PDF: nur die Ansicht; Audio: nur die App, nicht gewählt",
          [x["wert"] for x in o.get("pdf", {}).get("optionen", [])] == ["ansicht"]
          and o.get("audio", {}).get("wahl") is None
          and [x["wert"] for x in o["audio"]["optionen"]] == ["app:" + APP], (o.get("pdf"), o.get("audio")))

    # --- Ohne Wahl: Ansicht, nichts an die App -----------------------------------------------------------------
    ctl("befehl", "layout.setzen", "full")
    ctl("befehl", "dateien.oeffnen")
    check("Dateien-Kachel offen", wait_until(
        lambda: [t for t in tiles().values() if t.get("art") == "dateien" and t.get("ready")], 15), tiles())
    ok, r = oeffnen("OH-Urlaub.png")
    check("Ohne Wahl: Bild öffnet in der Ansicht", ok and (tiles().get(r.get("id")) or {}).get("art") == "ansicht",
          r)
    check("Die App bekommt nichts (kein Eingang, keine Kachel)", eingaenge() == [] and kachel(APP) is None,
          (eingaenge(), kachel(APP)))
    if ok:
        ctl("close", str(r["id"]))
    ok, r = oeffnen("OH-Lied.mp3")
    check("Audio ohne Wahl: 415 choose_opener mit Hinweis auf die Einstellungen",
          not ok and r.get("code") == "choose_opener" and "Einstellungen" in r.get("message", ""), r)
    info("Meldung: %s" % r.get("message"))

    # --- Gewählt: die App bekommt die Datei --------------------------------------------------------------------
    ok, r = befehl("oeffnen.setzen", "typ=bild", "mit=app:" + APP)
    check("oeffnen.setzen bild app:%s" % APP, ok and r == {"typ": "bild", "wahl": "app:" + APP}, r)
    with open(WAHL, encoding="utf-8") as f:
        gespeichert = json.load(f)
    check("Wahl gespeichert (oeffnen-mit.json, 0600)", gespeichert == {"version": 1, "wahl": {"bild": "app:" + APP}}
          and os.stat(WAHL).st_mode & 0o777 == 0o600, gespeichert)
    t0 = time.monotonic()
    ok, r = oeffnen("OH-Urlaub.png")
    check("datei.oeffnen startet die App", ok and r.get("app") == APP and r.get("nr") == 1
          and not r.get("schon_offen"), r)
    m = gemeldet_nr(1)
    info("App meldet nach %.1f s: %s" % (time.monotonic() - t0, m))
    check("App liest die Datei aus ihrem Eingang (Name, Typ, Größe, Bytes)", m and m.get("eingang") == "1"
          and m.get("name") == "OH-Urlaub.png" and m.get("typ") == "bild"
          and m.get("groesse") == str(len(DATEIEN["OH-Urlaub.png"])) and m.get("inhalt") == "89504e470d0a1a0a", m)
    check("Kein Pfad führt aus dem Eingang hinaus (%2e%2e, ..%2f)", m and m.get("aus") == "zu" and "fehler" not in m,
          m)
    t = kachel(APP) or {}
    check("App neben Dateien (Aufteilung wächst auf Hälften), mit Fokus",
          state()["outputs"][0]["layout"] == "halves" and t.get("rect", {}).get("x", 0) >= 600
          and state().get("focused_tile") == t.get("id"), (state()["outputs"][0]["layout"], t.get("rect")))
    e = eingaenge()
    check("Ein Eingang, zufälliger Name (nicht die Kennung)", len(e) == 1 and len(e[0]) == 32 and APP not in e[0], e)
    if len(e) == 1:
        pfad = os.path.join(EINGANG, e[0])
        st_e = os.stat(os.path.join(pfad, "1.png"))
        st_o = os.stat(os.path.join(D, "Eingang", "OH-Urlaub.png"))
        check("Im Eingang ein harter Link auf die Datei (kein Platz, keine Kopie)",
              st_e.st_ino == st_o.st_ino and st_o.st_nlink == 2, (st_e.st_ino, st_o.st_ino, st_o.st_nlink))
        check("Eingang und Wurzel nur für one (0700)", all(
            os.stat(p).st_mode & 0o777 == 0o700 and os.stat(p).st_uid == pwd.getpwnam("one").pw_uid
            for p in (EINGANG, pfad)))
        pid, ordner = cog_der_app()
        check("cog liefert einen Ordner mit zufälligem Namen im Profil aus", pid and ordner
              and ordner.startswith(RT + "/") and len(os.path.basename(ordner)) == 32, (pid, ordner))
        if ordner:
            version = os.path.join(STATE_DIR, "apps", APP, "1.0.0")
            check("Dort: .eingang -> Eingang, die übrigen Einträge -> Version 1.0.0",
                  os.readlink(os.path.join(ordner, ".eingang")) == pfad and sorted(
                      (n, os.readlink(os.path.join(ordner, n))) for n in os.listdir(ordner) if n != ".eingang")
                  == sorted((n, os.path.join(version, n)) for n in os.listdir(version)),
                  sorted(os.listdir(ordner)))
    screenshot("oeffnen-1-app")

    # --- App offen: kommt nach vorn, liest die zweite Datei beim focus -----------------------------------------
    ctl("open", TEST + "/A.html")
    wait_until(lambda: any(x.get("url", "").startswith(TEST + "/A.html") and x.get("ready")
                           for x in tiles().values()), 15)
    web = state().get("focused_tile")
    check("Web-Kachel hat den Fokus", web is not None and web != (kachel(APP) or {}).get("id"), web)
    ok, r = oeffnen("OH-Strand.png")
    check("Zweite Datei: dieselbe App-Kachel kommt nach vorn", ok and r.get("schon_offen") is True
          and r.get("nr") == 2 and r.get("id") == (kachel(APP) or {}).get("id")
          and wait_until(lambda: state().get("focused_tile") == r.get("id"), 5), r)
    m = gemeldet_nr(2)
    check("App liest beim focus die zweite Datei", m and m.get("eingang") == "2" and m.get("name") == "OH-Strand.png"
          and m.get("groesse") == str(len(DATEIEN["OH-Strand.png"])), m)
    check("Eine Kachel der App", len([x for x in tiles().values() if x.get("app") == APP]) == 1)
    screenshot("oeffnen-2-zweite-datei")

    # --- Einstellungen → Dateien -------------------------------------------------------------------------------
    ctl("befehl", "einstellungen.oeffnen", "bereich=dateien")
    check("Einstellungen offen", wait_until(
        lambda: [x for x in tiles().values() if x.get("art") == "einstellungen" and x.get("ready")], 15))
    time.sleep(1.5)
    screenshot("oeffnen-3-einstellungen-dateien")
    ctl("close")

    # --- Kachel zu: Eingang weg, Originale bleiben -------------------------------------------------------------
    ctl("close", str((kachel(APP) or {}).get("id")))
    check("App-Kachel zu: Eingang gelöscht", wait_until(lambda: kachel(APP) is None and eingaenge() == [], 10),
          eingaenge())
    check("Originale bleiben, wieder ohne zweiten Link",
          os.stat(os.path.join(D, "Eingang", "OH-Urlaub.png")).st_nlink == 1
          and os.path.isfile(os.path.join(D, "Eingang", "OH-Strand.png")))

    # --- Neustart: Reste weg, Wahl bleibt ----------------------------------------------------------------------
    os.makedirs(os.path.join(EINGANG, "rest"))
    with open(os.path.join(EINGANG, "rest", "1.png"), "wb") as f:
        f.write(b"alt")
    sh(["chown", "-hR", "one:one", EINGANG])
    restart_service(keep_state=True)
    check("Neustart des Daemons räumt Reste im Eingang weg", wait_until(lambda: not os.path.lexists(EINGANG), 10),
          eingaenge())
    check("Die Wahl bleibt", optionen().get("bild", {}).get("wahl") == "app:" + APP)

    # --- App entfernt: wieder die Ansicht ----------------------------------------------------------------------
    ok, r = befehl("app.entfernen", APP)
    check("app.entfernen", ok, r)
    o = optionen()
    check("Ohne die App gilt für Bilder die Ansicht, Audio lässt sich nicht öffnen",
          o.get("bild", {}).get("wahl") == "ansicht" and o.get("audio", {}).get("optionen") == []
          and o["audio"]["wahl"] is None, (o.get("bild"), o.get("audio")))
    ok, r = oeffnen("OH-Urlaub.png")
    check("Bild öffnet wieder in der Ansicht", ok and (tiles().get(r.get("id")) or {}).get("art") == "ansicht", r)
    ok, r = oeffnen("OH-Lied.mp3")
    check("Audio: 415 cannot_open", not ok and r.get("code") == "cannot_open", r)


def main():
    print("Standard-Öffner – Dateien mit einer installierten App öffnen")
    stop_service()
    aufraeumen()
    dateien_weg()
    dateien_anlegen()
    start_probe_server()
    server_starten()
    dropin(True)
    pw = pwd.getpwnam("one")
    tastatur = None
    try:
        restart_service()
        tastatur = subprocess.Popen(["/usr/bin/wtype", "-s", "600000"], user=pw.pw_uid, group=pw.pw_gid,
                                    extra_groups=[], env={"XDG_RUNTIME_DIR": RT, "WAYLAND_DISPLAY": wayland_display()})
        pruefen()
    finally:
        if tastatur and tastatur.poll() is None:
            tastatur.terminate()
            tastatur.wait(10)
        dropin(False)
        sh(["systemctl", "stop", UNIT])
        stop_service()
        aufraeumen()
        dateien_weg()
    finish()


if __name__ == "__main__":
    main()
