#!/usr/bin/env python3
"""Updater U5 (PLAN.md 3g): OS-Update im Daemon suchen, laden und prüfen lassen. Als root in der VM (Profil dev).

Der Daemon spricht über den Testschalter ONEHUMANITY_TESTSCHALTER_GITHUB (Drop-in, wirkt nur im Profil dev) mit
tests/vm/github_server.py. Dort liegen Releases von DesignStraub/onehumanity-os, deren Pakete der Test wie make release
baut und mit einem Wegwerf-Schlüssel signiert (test_u4.Werkstatt; test.pub zählt nur im Profil dev). Geprüft über
onectl als Benutzer one, wie später Einstellungen › Updates:
- Zeitplan: Der Daemon nennt beim Start die erste Prüfung nach 300 s (die Wartezeit selbst prüfen die Unit-Tests).
- Ohne Release und mit nur einer älteren Version: aktuell, nichts geladen.
- Falsche Prüfsumme (GitHubs digest passt nicht zum Paket): abgelehnt, bevor der Dienst etwas sieht; Eintrag
  „fehler“ im Verlauf.
- Signatur eines fremden Schlüssels: geladen, aber der Einstellungs-Dienst lehnt ab; nichts entpackt, Eintrag
  „abgelehnt“. Dasselbe Paar aus Paket und Signatur lädt der Daemon danach nicht noch einmal; dasselbe Paket mit
  der richtigen Signatur schon (die Pakete sind Byte für Byte gleich, nur die Signatur unterscheidet sich).
- Gültig signiert, aber der signierte Kommentar passt nicht zum Release (alte Version unter neuem Tag; Vorschau
  ohne Markierung als Vorabversion): Der Daemon lädt nur die Signatur, das Paket nicht, und lehnt ab.
- Akkubetrieb unter 30 % (Testschalter ONEHUMANITY_TESTSCHALTER_STROM): verschoben, nichts geladen. Am Netzteil:
- Gültig, daneben eine höhere Vorabversion: Die Vorabversion bleibt im Kanal stabil liegen. Die gültige Version wird
  geladen, vom Dienst geprüft (er liest die Downloads: Rechte 0644) und nach eingang/ entpackt, Marke wartend,
  Eintrag „geladen“ mit Changelog. Danach ist der Download-Ordner leer. Ein zweites update.pruefen lädt nichts.
- Nächster Gerätestart: die Version ist aktiv; update.pruefen meldet danach „aktuell“.
- Kanal Vorschau (nur Profil dev): update.kanal vorschau, dann holt update.pruefen die Vorabversion.
- update.verlauf: Wechsel des Starters und Einträge des Daemons zusammen, nach Zeit; Kanal und letzte Prüfung.
Aufräumen (immer): wie U4, dazu Testserver, Drop-ins, freigegebene Pakete und os-update.json wie vorher.
"""
import json
import os
import shutil
import sys
import time
from urllib.parse import urlencode

sys.dont_write_bytecode = True     # ospaket wird aus dem Versionsordner geladen: dort entsteht kein __pycache__
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, STATE_DIR, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 shell_windows, tiles, wait_until)
from test_s1 import api, token  # noqa: E402
from test_a3 import DROPIN_DIR, UNIT, befehl, dropin, server_starten, steuer  # noqa: E402
from test_u3 import (DATEIEN, EINST, LIB, SESSION, ZUSTAND, aktuell, cwd, geraetestart, lies, schreibe,  # noqa: E402
                     setze_aktuell)
from test_u4 import (DOWNLOAD, TEST_PUB, Werkstatt, aufraeumen_download, dienst, eingang, einst_neu,  # noqa: E402
                     versionen)

FREIGABE = "/run/onehumanity-os-test/u5"      # hier liest der Testserver (DynamicUser) die Pakete
STROM = "/run/onehumanity-os-test/u5-strom"   # Akku und Netzteil für den Daemon (Testschalter)
STROM_DROPIN = os.path.join(DROPIN_DIR, "u5-strom.conf")
OS_WEB = "/web/DesignStraub/onehumanity-os/"
OSU = os.path.join(STATE_DIR, "os-update.json")


def testversionen(v, ospaket):
    """Um die aktive Version herum: neuer (Patch + 1), älter, und eine noch höhere Vorabversion."""
    kern = [int(x) for x in v.split("-")[0].split(".")]
    neu = "%d.%d.%d-u5" % (kern[0], kern[1], kern[2] + 1)
    vorab = "%d.%d.%d-u5vorab" % (kern[0], kern[1], kern[2] + 2)
    alt = "%d.%d.%d-u5alt" % tuple(kern) if "-" not in v else "0.0.0-u5alt"
    assert ospaket.ordnung(alt) < ospaket.ordnung(v) < ospaket.ordnung(neu) < ospaket.ordnung(vorab), (alt, v, neu)
    return neu, alt, vorab


def veroeffentlichen(w, version, name, kanal="stabil", schluessel="test", prerelease=False, digest=None,
                     signiert_als=None):
    """Paket bauen, signieren und als Release auf den Testserver legen (signiert_als: andere Version im Kommentar)."""
    pfad = w.paket(version, name)
    w.signieren(pfad, signiert_als or version, kanal, schluessel)
    ziel = os.path.join(FREIGABE, name)
    shutil.rmtree(ziel, ignore_errors=True)
    os.makedirs(ziel)
    for d in (os.path.dirname(FREIGABE), FREIGABE, ziel):
        os.chmod(d, 0o755)
    for n in (os.path.basename(pfad), os.path.basename(pfad) + ".minisig"):
        shutil.copyfile(os.path.join(os.path.dirname(pfad), n), os.path.join(ziel, n))
        os.chmod(os.path.join(ziel, n), 0o644)
    q = {"version": version, "ordner": ziel}
    if prerelease:
        q["prerelease"] = "1"
    if digest:
        q["digest"] = digest
    steuer("os?" + urlencode(q))


def strom(prozent, netzteil):
    """Laptop mit Akku und Netzteil, aufgebaut wie /sys/class/power_supply (wie test_s5)."""
    for name, werte in (("BAT0", {"type": "Battery", "capacity": prozent,
                                  "status": "Charging" if netzteil else "Discharging"}),
                        ("AC", {"type": "Mains", "online": int(netzteil)})):
        d = os.path.join(STROM, name)
        os.makedirs(d, mode=0o755, exist_ok=True)
        for k, wert in werte.items():
            with open(os.path.join(d, k), "w") as f:
                f.write("%s\n" % wert)
    with open(os.path.join(STROM, "chassis_type"), "w") as f:
        f.write("10\n")
    os.chmod(os.path.dirname(STROM), 0o755)


def downloads():
    return len([p for p in steuer("abfragen") if p.startswith(OS_WEB)])


def nichts_da(vorher):
    return (versionen() == vorher and eingang() == [] and lies("wartend") is None and os.listdir(DOWNLOAD) == []
            and not os.path.exists(os.path.join(ZUSTAND, "pruefung")))


def zustand(vorher):
    return {"versionen": versionen(), "vorher": vorher, "eingang": eingang(), "wartend": lies("wartend"),
            "download": os.listdir(DOWNLOAD)}


def verlauf():
    ok, erg = befehl("update.verlauf")
    return erg if ok else {}


def eigene(art=None):
    """Einträge des Daemons im Verlauf (geladen, abgelehnt, fehler)."""
    return [e for e in verlauf().get("verlauf") or [] if e.get("art") in ((art,) if art else
                                                                          ("geladen", "abgelehnt", "fehler"))]


def ohne_neues(w, v, alt, vorher):
    ok, erg = befehl("update.pruefen")
    check("ohne Release: aktuell (%s), nichts geladen" % v,
          ok and erg.get("ergebnis") == "aktuell" and erg.get("version") == v and erg.get("neu") is False
          and downloads() == 0, erg)
    veroeffentlichen(w, alt, "alt")
    ok, erg = befehl("update.pruefen")
    check("nur die ältere Version %s: aktuell, nichts geladen" % alt,
          ok and erg.get("ergebnis") == "aktuell" and downloads() == 0 and nichts_da(vorher), (erg, zustand(vorher)))
    vl = verlauf()
    check("update.verlauf: letzte Prüfung, Ergebnis aktuell, Kanal stabil (vorschau wählbar im Profil dev), „aktuell“ "
          "nicht im Verlauf", vl.get("letzte_pruefung") and (vl.get("ergebnis") or {}).get("art") == "aktuell"
          and vl.get("kanal") == "stabil" and vl.get("kanaele") == ["stabil", "vorschau"] and eigene() == [],
          {k: vl.get(k) for k in ("letzte_pruefung", "ergebnis", "kanal", "kanaele")})


def ablehnungen(w, t, vorher):
    steuer("os_leeren")
    veroeffentlichen(w, t, "summe", digest="ab" * 32)
    ok, erg = befehl("update.pruefen")
    check("falsche Prüfsumme: abgelehnt (bad_package), nichts entpackt, Download-Ordner leer",
          not ok and erg.get("code") == "bad_package" and "Prüfsumme" in erg.get("message", "") and nichts_da(vorher),
          (erg, zustand(vorher)))
    e = eigene()
    check("Verlauf: Eintrag „fehler“ (bad_package, Prüfsumme)",
          len(e) == 1 and e[0]["art"] == "fehler" and e[0].get("code") == "bad_package"
          and "Prüfsumme" in e[0].get("meldung", ""), e)

    steuer("os_leeren")
    vorher_dl = downloads()
    veroeffentlichen(w, t, "fremd", schluessel="fremd")
    ok, erg = befehl("update.pruefen")
    check("Signatur eines fremden Schlüssels: geladen, vom Dienst abgelehnt (bad_package), nichts entpackt",
          not ok and erg.get("code") == "bad_package" and "keinem vertrauten Schlüssel" in erg.get("message", "")
          and downloads() == vorher_dl + 2 and nichts_da(vorher), (erg, zustand(vorher)))
    e = eigene()
    check("Verlauf: Eintrag „abgelehnt“ für %s (kein zusätzlicher Fehler)" % t,
          [x["art"] for x in e] == ["fehler", "abgelehnt"] and e[1].get("version") == t
          and e[1].get("code") == "bad_package", e)
    ok, erg = befehl("update.pruefen")
    check("dasselbe abgelehnte Paket mit derselben Signatur: nicht noch einmal geladen",
          ok and erg.get("ergebnis") == "aktuell" and downloads() == vorher_dl + 2
          and any("schon einmal abgelehnt" in g for g in erg.get("uebergangen") or []), erg)

    for name, mehr, text in (("alt-unter-neuem-tag", {"signiert_als": "0.0.1"}, "Die Signatur nennt Version 0.0.1"),
                             ("vorschau-als-stabil", {"kanal": "vorschau"}, "für den Kanal vorschau signiert")):
        steuer("os_leeren")
        vorher_dl = downloads()
        veroeffentlichen(w, t, name, **mehr)
        ok, erg = befehl("update.pruefen")
        check("gültig signiert, Kommentar passt nicht (%s): nur die Signatur geladen, abgelehnt, nichts entpackt" % name,
              not ok and erg.get("code") == "bad_package" and text in erg.get("message", "")
              and downloads() == vorher_dl + 1 and nichts_da(vorher), (erg, downloads() - vorher_dl, zustand(vorher)))
    check("Verlauf: zwei weitere Einträge „abgelehnt“", [x["art"] for x in eigene()][2:] == ["abgelehnt"] * 2, eigene())


def pakete(name):
    """Inhalt der Pakete einer Freigabe (zum Vergleich zweier Freigaben)."""
    ordner = os.path.join(FREIGABE, name)
    inhalt = []
    for n in sorted(os.listdir(ordner)):
        if n.endswith(".zip"):
            with open(os.path.join(ordner, n), "rb") as f:
                inhalt.append(f.read())
    return inhalt


def akku(w, t, vorab):
    steuer("os_leeren")
    veroeffentlichen(w, t, "gut")
    if pakete("gut") == pakete("fremd"):
        info("Paket „gut“ ist Byte für Byte gleich wie „fremd“, nur die Signatur unterscheidet sich")
    veroeffentlichen(w, vorab, "vorab", kanal="vorschau", prerelease=True)
    strom(20, False)
    os.makedirs(DROPIN_DIR, exist_ok=True)
    with open(STROM_DROPIN, "w") as f:
        f.write("[Service]\nEnvironment=ONEHUMANITY_TESTSCHALTER_STROM=%s\n" % STROM)
    sh(["systemctl", "daemon-reload"], check_rc=True)
    restart_service(keep_state=True)
    vorher_dl = downloads()
    ok, erg = befehl("update.pruefen")
    check("Akkubetrieb mit 20 %%: %s gefunden, aber verschoben, nichts geladen" % t,
          ok and erg.get("ergebnis") == "verschoben" and erg.get("version") == t and "30 %" in erg.get("grund", "")
          and downloads() == vorher_dl and eingang() == [], erg)
    strom(20, True)                     # Netzteil: der Daemon liest den Akku alle 3 s neu
    for _ in range(15):
        ok, erg = befehl("update.pruefen")
        if not ok or erg.get("ergebnis") != "verschoben":
            break
        time.sleep(1)
    return ok, erg


def einstellungen_zu():
    for tid, t in tiles().items():
        if t.get("art") == "einstellungen":
            ctl("close", tid)


def einstellungen_bild(name):
    """Einstellungen › Updates öffnen (oder neu zeigen: lädt den Stand frisch), dann ein Screenshot."""
    rc, _r = ctl("befehl", "einstellungen.oeffnen", "bereich=updates")
    tok = wait_until(lambda: token("einstellungen"), 15)
    time.sleep(3)                                   # Seite lädt update.verlauf und zeichnet
    screenshot(name)
    return rc, tok


def einstellungen_pruefen(t):
    """U5c: Die Einstellungs-Kachel (Rolle einstellungen) startet „Jetzt prüfen“ im Hintergrund und liest den
    Stand mit update.verlauf, bis die Prüfung fertig ist."""
    rc, tok = einstellungen_bild("u5c-0-updates-offen")
    vorher_dl = downloads()
    st, r = api("POST", "/api/befehle/update.pruefen", tok, {"hintergrund": "ja"}) if tok else (None, None)
    check("Einstellungen › Updates: „Jetzt prüfen“ mit der Rolle einstellungen startet im Hintergrund",
          rc == 0 and st == 200 and ((r or {}).get("ergebnis") or {}).get("gestartet") is True, (rc, st, r))

    def fertig():
        s, v = api("POST", "/api/befehle/update.verlauf", tok, {})
        e = (v or {}).get("ergebnis") or {}
        return e if s == 200 and e.get("prueft") is False else None
    erg = wait_until(fertig, 30) if st == 200 else None
    check("update.verlauf (Rolle einstellungen): Prüfung fertig, %s wartet, kein Download" % t,
          erg and (erg.get("ergebnis") or {}).get("art") == "wartet" and erg.get("wartend") == t
          and downloads() == vorher_dl, erg)
    einstellungen_bild("u5c-1-updates-wartet")


def gueltig(t, v, vorab, vorher, ok, erg):
    check("am Netzteil: %s geladen, geprüft und nach eingang/ entpackt (Marke wartend), versionen/ unverändert" % t,
          ok and erg.get("ergebnis") == "wartet" and erg.get("version") == t and erg.get("neu") is True
          and eingang() == [t] and lies("wartend") == t + "\n" and versionen() == vorher, (erg, zustand(vorher)))
    punkte = ["Test U4: signiertes Paket %s" % t]
    check("Changelog aus dem Paket", (erg.get("changelog") or {}).get("punkte") == punkte, erg.get("changelog"))
    check("Vorabversion %s im Kanal stabil übergangen" % vorab,
          any(("v%s ist eine Vorabversion" % vorab) in g for g in erg.get("uebergangen") or []), erg.get("uebergangen"))
    check("Download-Ordner danach leer, Prüfordner weg",
          os.listdir(DOWNLOAD) == [] and not os.path.exists(os.path.join(ZUSTAND, "pruefung")), os.listdir(DOWNLOAD))
    e = eigene("geladen")
    check("Verlauf: Eintrag „geladen“ für %s mit Changelog" % t,
          len(e) == 1 and e[0].get("version") == t and (e[0].get("changelog") or {}).get("punkte") == punkte, e)
    einstellungen_pruefen(t)
    einstellungen_zu()
    vorher_dl = downloads()
    ok, erg = befehl("update.pruefen")
    check("noch einmal: wartet (%s), kein zweiter Download" % t,
          ok and erg.get("ergebnis") == "wartet" and erg.get("version") == t and erg.get("neu") is False
          and downloads() == vorher_dl, erg)

    rc, log = geraetestart()
    check("nächster Gerätestart: %s aktiv (Probe), eingang/ leer" % t,
          rc == 0 and aktuell() == "versionen/" + t and lies("wartend") is None and eingang() == [],
          (aktuell(), eingang(), log[-300:]))
    restart_service(keep_state=True)
    ziel = os.path.join(LIB, "versionen", t)
    check("Sitzung und Einstellungs-Dienst laufen aus %s" % t,
          cwd(SERVICE) == ziel and cwd(EINST) == ziel and shell_windows(), (cwd(SERVICE), cwd(EINST)))
    ok, erg = befehl("update.pruefen")
    check("danach: aktuell (%s), nichts geladen" % t,
          ok and erg.get("ergebnis") == "aktuell" and erg.get("version") == t and downloads() == vorher_dl, erg)


def vorschau(t, vorab):
    ok, erg = befehl("update.kanal", "vorschau")
    check("update.kanal vorschau (Profil dev)", ok and erg == {"kanal": "vorschau"}, erg)
    ok, erg = befehl("update.pruefen")
    check("Kanal Vorschau: Vorabversion %s geladen und geprüft (für vorschau signiert)" % vorab,
          ok and erg.get("ergebnis") == "wartet" and erg.get("version") == vorab and erg.get("kanal") == "vorschau"
          and erg.get("neu") is True and eingang() == [vorab], (erg, eingang()))
    ok2, erg2 = befehl("update.kanal", "stabil")
    vl = verlauf()
    arten = [(x.get("art"), x.get("version") or x.get("nach")) for x in vl.get("verlauf") or []]
    zeiten = [x.get("zeit") or "" for x in vl.get("verlauf") or []]
    check("update.verlauf: Wechsel des Starters und Einträge des Daemons zusammen, nach Zeit; zurück auf stabil",
          ok2 and vl.get("kanal") == "stabil" and ("wechsel", t) in arten and ("geladen", t) in arten
          and ("geladen", vorab) in arten and zeiten == sorted(zeiten) and vl.get("aktiv") == t
          and vl.get("wartend") == vorab, arten)
    einstellungen_bild("u5c-2-updates-verlauf")
    einstellungen_zu()


def main():
    print("U5 – Updater: OS-Update im Daemon suchen, laden und prüfen lassen")
    v = (aktuell() or "/").split("/")[-1]
    vorher = versionen()
    sicherung = {n: lies(n) for n in DATEIEN}
    osu_vorher = open(OSU, "rb").read() if os.path.exists(OSU) else None
    w = Werkstatt(v)
    t, alt, vorab = testversionen(v, w.ospaket)
    info("aktive Version %s, Testversionen %s (neu), %s (alt), %s (Vorabversion)" % (v, t, alt, vorab))
    try:
        if os.path.exists(OSU):
            os.unlink(OSU)
        w.test_pub_ablegen()
        server_starten()
        dropin(True)
        seit = time.strftime("%Y-%m-%d %H:%M:%S")
        restart_service()
        einst_neu()
        journal = sh(["journalctl", "-u", SERVICE, "--since", seit, "--no-pager", "-o", "cat"])[1]
        check("Zeitplan: erste Prüfung 300 s nach dem Start, dann alle 6 h (Journal)",
              "OS-Updates: erste Prüfung in 300 s, danach alle 6 h" in journal, journal[-500:])
        check("Download-Ordner leer zu Beginn", os.listdir(DOWNLOAD) == [], os.listdir(DOWNLOAD))
        ohne_neues(w, v, alt, vorher)
        ablehnungen(w, t, vorher)
        ok, erg = akku(w, t, vorab)
        gueltig(t, v, vorab, vorher, ok, erg)
        vorschau(t, vorab)
    finally:
        aufraeumen_download()
        for name in (t, alt, vorab):
            shutil.rmtree(os.path.join(LIB, "versionen", name), ignore_errors=True)
        for name in eingang() or []:
            shutil.rmtree(os.path.join(LIB, "eingang", name), ignore_errors=True)
        if v and aktuell() != "versionen/" + v:
            setze_aktuell(v)
        for n, inhalt in sicherung.items():
            pfad = os.path.join(ZUSTAND, n)
            if inhalt is None:
                if os.path.lexists(pfad):
                    os.unlink(pfad)
            else:
                schreibe(n, inhalt)
        shutil.rmtree(os.path.join(ZUSTAND, "pruefung"), ignore_errors=True)
        for pfad in (TEST_PUB, STROM_DROPIN):
            if os.path.lexists(pfad):
                os.unlink(pfad)
        shutil.rmtree(FREIGABE, ignore_errors=True)
        shutil.rmtree(STROM, ignore_errors=True)
        shutil.rmtree(w.dir, ignore_errors=True)
        sh(["systemctl", "stop", UNIT])
        dropin(False)
        sh(["systemctl", "stop", SESSION])
        sh(["systemctl", "stop", SERVICE])
        if osu_vorher is None:
            if os.path.lexists(OSU):
                os.unlink(OSU)
        else:
            with open(OSU, "wb") as f:
                f.write(osu_vorher)
            st = os.stat(STATE_DIR)
            os.chown(OSU, st.st_uid, st.st_gid)
            os.chmod(OSU, 0o600)
        sh(["systemctl", "reset-failed", EINST])
        sh(["systemctl", "restart", EINST])
        restart_service()
    check("aufgeräumt: nur noch %s, kein Testschlüssel, Eingang und Download-Ordner leer, Dateien des Starters und "
          "os-update.json wie vorher" % v,
          versionen() == vorher and eingang() == [] and aktuell() == "versionen/" + v and not os.path.exists(TEST_PUB)
          and os.listdir(DOWNLOAD) == [] and not os.path.exists(STROM_DROPIN)
          and (open(OSU, "rb").read() if os.path.exists(OSU) else None) == osu_vorher
          and all(lies(n) == sicherung[n] for n in DATEIEN if n != "stabil"), (versionen(), os.listdir(DOWNLOAD)))
    info("Verlauf (letzte 3): %s" % json.dumps((verlauf().get("verlauf") or [])[-3:], ensure_ascii=False))
    finish()


if __name__ == "__main__":
    main()
