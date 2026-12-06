#!/usr/bin/env python3
"""Updater U5 (PLAN.md 3g): OS-Update im Daemon suchen, laden und prüfen lassen. Als root in der VM (Profil dev).

Der Daemon spricht über den Testschalter ONEHUMANITY_TESTSCHALTER_GITHUB (Drop-in, wirkt nur im Profil dev) mit
tests/vm/github_server.py. Dort liegen Releases von DesignStraub/onehumanity-os, deren Pakete der Test wie make release
baut und mit einem Wegwerf-Schlüssel signiert (test_u4.Werkstatt; test.pub zählt nur im Profil dev). Geprüft über
onectl als Benutzer one, wie später Einstellungen › Updates:
- Ohne Release und mit nur einer älteren Version: aktuell, nichts geladen.
- Falsche Prüfsumme (GitHubs digest passt nicht zum Paket): abgelehnt, bevor der Dienst etwas sieht.
- Signatur eines fremden Schlüssels: geladen, aber der Einstellungs-Dienst lehnt ab; nichts entpackt.
- Gültig, daneben eine höhere Vorabversion: die Vorabversion bleibt im Kanal stabil liegen. Die gültige Version wird
  geladen, vom Dienst geprüft (er liest die Downloads: Rechte 0644) und nach eingang/ entpackt, Marke wartend.
  Danach ist der Download-Ordner leer. Ein zweites update.pruefen meldet „wartet“ und lädt nichts.
- Nächster Gerätestart: die Version ist aktiv; update.pruefen meldet danach „aktuell“.
Aufräumen (immer): wie U4, dazu Testserver, Drop-in und freigegebene Pakete weg.
"""
import json
import os
import shutil
import sys
from urllib.parse import urlencode

sys.dont_write_bytecode = True     # ospaket wird aus dem Versionsordner geladen: dort entsteht kein __pycache__
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import SERVICE, check, finish, info, restart_service, sh, shell_windows  # noqa: E402
from test_a3 import UNIT, befehl, dropin, server_starten, steuer  # noqa: E402
from test_u3 import (DATEIEN, EINST, LIB, SESSION, ZUSTAND, aktuell, cwd, geraetestart, lies, schreibe,  # noqa: E402
                     setze_aktuell)
from test_u4 import (DOWNLOAD, TEST_PUB, Werkstatt, aufraeumen_download, dienst, eingang, einst_neu,  # noqa: E402
                     versionen)

FREIGABE = "/run/onehumanity-os-test/u5"      # hier liest der Testserver (DynamicUser) die Pakete
OS_WEB = "/web/DesignStraub/onehumanity-os/"


def testversionen(v, ospaket):
    """Um die aktive Version herum: neuer (Patch + 1), älter, und eine noch höhere Vorabversion."""
    kern = [int(x) for x in v.split("-")[0].split(".")]
    neu = "%d.%d.%d-u5" % (kern[0], kern[1], kern[2] + 1)
    vorab = "%d.%d.%d-u5vorab" % (kern[0], kern[1], kern[2] + 2)
    alt = "%d.%d.%d-u5alt" % tuple(kern) if "-" not in v else "0.0.0-u5alt"
    assert ospaket.ordnung(alt) < ospaket.ordnung(v) < ospaket.ordnung(neu) < ospaket.ordnung(vorab), (alt, v, neu)
    return neu, alt, vorab


def veroeffentlichen(w, version, name, kanal="stabil", schluessel="test", prerelease=False, digest=None):
    """Paket bauen, signieren und als Release auf den Testserver legen."""
    pfad = w.paket(version, name)
    w.signieren(pfad, version, kanal, schluessel)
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


def downloads():
    return len([p for p in steuer("abfragen") if p.startswith(OS_WEB)])


def nichts_da(vorher):
    return (versionen() == vorher and eingang() == [] and lies("wartend") is None and os.listdir(DOWNLOAD) == []
            and not os.path.exists(os.path.join(ZUSTAND, "pruefung")))


def zustand(vorher):
    return {"versionen": versionen(), "vorher": vorher, "eingang": eingang(), "wartend": lies("wartend"),
            "download": os.listdir(DOWNLOAD)}


def ohne_neues(w, v, alt, vorher):
    ok, erg = befehl("update.pruefen")
    check("ohne Release: aktuell (%s), nichts geladen" % v,
          ok and erg.get("ergebnis") == "aktuell" and erg.get("version") == v and erg.get("neu") is False
          and downloads() == 0, erg)
    veroeffentlichen(w, alt, "alt")
    ok, erg = befehl("update.pruefen")
    check("nur die ältere Version %s: aktuell, nichts geladen" % alt,
          ok and erg.get("ergebnis") == "aktuell" and downloads() == 0 and nichts_da(vorher), (erg, zustand(vorher)))


def ablehnungen(w, t, vorher):
    steuer("os_leeren")
    veroeffentlichen(w, t, "summe", digest="ab" * 32)
    ok, erg = befehl("update.pruefen")
    check("falsche Prüfsumme: abgelehnt (bad_package), nichts entpackt, Download-Ordner leer",
          not ok and erg.get("code") == "bad_package" and "Prüfsumme" in erg.get("message", "") and nichts_da(vorher),
          (erg, zustand(vorher)))

    steuer("os_leeren")
    vorher_dl = downloads()
    veroeffentlichen(w, t, "fremd", schluessel="fremd")
    ok, erg = befehl("update.pruefen")
    check("Signatur eines fremden Schlüssels: geladen, vom Dienst abgelehnt (bad_package), nichts entpackt",
          not ok and erg.get("code") == "bad_package" and "keinem vertrauten Schlüssel" in erg.get("message", "")
          and downloads() == vorher_dl + 2 and nichts_da(vorher), (erg, zustand(vorher)))


def gueltig(w, t, v, vorab, vorher):
    steuer("os_leeren")
    veroeffentlichen(w, t, "gut")
    veroeffentlichen(w, vorab, "vorab", kanal="vorschau", prerelease=True)
    ok, erg = befehl("update.pruefen")
    check("gültig: %s geladen, geprüft und nach eingang/ entpackt (Marke wartend), versionen/ unverändert" % t,
          ok and erg.get("ergebnis") == "wartet" and erg.get("version") == t and erg.get("neu") is True
          and eingang() == [t] and lies("wartend") == t + "\n" and versionen() == vorher, (erg, zustand(vorher)))
    check("Changelog aus dem Paket", (erg.get("changelog") or {}).get("punkte") == ["Test U4: signiertes Paket %s" % t],
          erg.get("changelog"))
    check("Vorabversion %s im Kanal stabil übergangen" % vorab,
          any(("v%s ist eine Vorabversion" % vorab) in g for g in erg.get("uebergangen") or []), erg.get("uebergangen"))
    check("Download-Ordner danach leer, Prüfordner weg",
          os.listdir(DOWNLOAD) == [] and not os.path.exists(os.path.join(ZUSTAND, "pruefung")), os.listdir(DOWNLOAD))
    vorher_dl = downloads()
    ok, erg = befehl("update.pruefen")
    check("noch einmal: wartet (%s), kein zweiter Download" % t,
          ok and erg.get("ergebnis") == "wartet" and erg.get("version") == t and erg.get("neu") is False
          and downloads() == vorher_dl, erg)

    rc, log = geraetestart()
    check("nächster Gerätestart: %s aktiv (Probe), eingang/ leer" % t,
          rc == 0 and aktuell() == "versionen/" + t and lies("wartend") is None and eingang() == [],
          (aktuell(), eingang(), log[-300:]))
    restart_service()
    ziel = os.path.join(LIB, "versionen", t)
    check("Sitzung und Einstellungs-Dienst laufen aus %s" % t,
          cwd(SERVICE) == ziel and cwd(EINST) == ziel and shell_windows(), (cwd(SERVICE), cwd(EINST)))
    ok, erg = befehl("update.pruefen")
    check("danach: aktuell (%s), nichts geladen" % t,
          ok and erg.get("ergebnis") == "aktuell" and erg.get("version") == t and downloads() == vorher_dl, erg)
    st = dienst("update.stand").get("ergebnis") or {}
    check("update.stand: aktiv %s, vorherige %s" % (t, v), st.get("aktiv") == t and st.get("vorherige") == v, st)


def main():
    print("U5 – Updater: OS-Update im Daemon suchen, laden und prüfen lassen")
    v = (aktuell() or "/").split("/")[-1]
    vorher = versionen()
    sicherung = {n: lies(n) for n in DATEIEN}
    w = Werkstatt(v)
    t, alt, vorab = testversionen(v, w.ospaket)
    info("aktive Version %s, Testversionen %s (neu), %s (alt), %s (Vorabversion)" % (v, t, alt, vorab))
    try:
        w.test_pub_ablegen()
        server_starten()
        dropin(True)
        restart_service()
        einst_neu()
        check("Download-Ordner leer zu Beginn", os.listdir(DOWNLOAD) == [], os.listdir(DOWNLOAD))
        ohne_neues(w, v, alt, vorher)
        ablehnungen(w, t, vorher)
        gueltig(w, t, v, vorab, vorher)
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
        if os.path.lexists(TEST_PUB):
            os.unlink(TEST_PUB)
        shutil.rmtree(FREIGABE, ignore_errors=True)
        shutil.rmtree(w.dir, ignore_errors=True)
        sh(["systemctl", "stop", UNIT])
        dropin(False)
        sh(["systemctl", "stop", SESSION])
        sh(["systemctl", "reset-failed", EINST])
        sh(["systemctl", "restart", EINST])
        restart_service()
    check("aufgeräumt: nur noch %s, kein Testschlüssel, Eingang und Download-Ordner leer, Dateien des Starters wie "
          "vorher" % v,
          versionen() == vorher and eingang() == [] and aktuell() == "versionen/" + v and not os.path.exists(TEST_PUB)
          and os.listdir(DOWNLOAD) == []
          and all(lies(n) == sicherung[n] for n in DATEIEN if n != "stabil"), (versionen(), os.listdir(DOWNLOAD)))
    info("Verlauf: %s" % json.dumps((dienst("update.stand").get("ergebnis") or {}).get("verlauf", [])[-3:]))
    finish()


if __name__ == "__main__":
    main()
