#!/usr/bin/env python3
"""Updater U7a (PLAN.md 3g): großer Sprung – neue Debian-Hauptversion. Als root in der VM (Profil dev).

Der Daemon liest die Release-Datei über den Testschalter ONEHUMANITY_TESTSCHALTER_DEBIAN vom Testserver
(tests/vm/github_server.py, Kopf wie bei deb.debian.org, dahinter Prüfsummen). Damit update.pruefen nichts ins Netz
schickt, zeigt auch ONEHUMANITY_TESTSCHALTER_GITHUB auf ihn (dort keine OS-Releases). Geprüft:
- Testschalter steht im Journal; der Zeitplan nennt die erste Prüfung nach 300 s.
- stable = trixie wie das Gerät: kein Angebot. Die Anfrage ist eine Range-Anfrage auf die ersten 8 KB.
- stable = forky 14.0: genau ein Angebot in der Inbox, ungelesen, Symbol in der Leiste; die Bereitschaft (freier Platz
  wie statvfs, nötig 5 GB, Netzteil) steht nicht in inbox.json, sondern wird bei jeder Abfrage gerechnet. Die Inbox
  zeigt es (Screenshot u7-1-sprung).
- Zweite Prüfung: kein zweites Angebot, gelesen bleibt gelesen.
- Laptop im Akkubetrieb (Testschalter STROM wie test_u5): Die Bereitschaft sagt sofort „nein“ (u7-2-sprung-akku).
- Entfernt: kommt nicht wieder. Ungültige Release-Datei (HTML eines WLAN-Portals): nur ein Eintrag im Journal.
Aufräumen (immer): Drop-in und Testordner weg, inbox.json und os-update.json wie vorher, Testserver aus.
"""
import json
import os
import shutil
import sys
import time
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import STATE_DIR, check, finish, info, restart_service, screenshot, sh, stop_service  # noqa: E402
from lib import wait_until  # noqa: E402
from test_a3 import DROPIN_DIR, TESTSERVER, UNIT, befehl, server_starten, steuer  # noqa: E402
from test_s3 import journal_seit  # noqa: E402
from test_u5 import STROM, strom  # noqa: E402
from test_u6b import INBOX, inbox_zu, lies_json, oeffnen_und_lesen, ungelesen  # noqa: E402

DROPIN = os.path.join(DROPIN_DIR, "u7-sprung.conf")
OS_ZUSTAND = os.path.join(STATE_DIR, "os-update.json")
GB = 1000 ** 3


def dropin(akku=False):
    zeilen = ["[Service]", "Environment=ONEHUMANITY_TESTSCHALTER_DEBIAN=%s" % TESTSERVER,
              "Environment=ONEHUMANITY_TESTSCHALTER_GITHUB=%s" % TESTSERVER]
    if akku:
        zeilen.append("Environment=ONEHUMANITY_TESTSCHALTER_STROM=%s" % STROM)
    os.makedirs(DROPIN_DIR, exist_ok=True)
    with open(DROPIN, "w") as f:
        f.write("\n".join(zeilen) + "\n")
    sh(["systemctl", "daemon-reload"], check_rc=True)


def sprung_liste():
    ok, erg = befehl("inbox.liste")
    return [n for n in (erg.get("nachrichten") or [])] if ok and isinstance(erg, dict) else None


def nur_sprung():
    alle = sprung_liste()
    return None if alle is None else [n for n in alle if n.get("art") == "sprung"]


def pruefen_lassen(text):
    """update.pruefen (im Hintergrund), dann warten, bis das Journal seitdem text enthält."""
    t = time.time()
    befehl("update.pruefen", "hintergrund=ja")
    return bool(wait_until(lambda: text in journal_seit(t), 30)), t


def frei():
    st = os.statvfs("/")
    return st.f_bavail * st.f_frsize


def sichern(pfad):
    return open(pfad, "rb").read() if os.path.exists(pfad) else None


def zurueck(pfad, daten):
    if daten is None:
        if os.path.lexists(pfad):
            os.unlink(pfad)
        return
    with open(pfad, "wb") as f:
        f.write(daten)
    st = os.stat(STATE_DIR)
    os.chown(pfad, st.st_uid, st.st_gid)
    os.chmod(pfad, 0o600)


def main():
    print("U7a – großer Sprung (neue Debian-Hauptversion)")
    pruefen()
    finish()


def pruefen():
    vorher_inbox, vorher_os = sichern(INBOX), sichern(OS_ZUSTAND)
    info("Gerät: %s" % [z for z in open("/etc/os-release").read().splitlines() if z.startswith("VERSION")])
    try:
        inbox_zu()
        server_starten()
        steuer("debian?codename=trixie&version=13.8")
        dropin()
        t0 = time.time()
        restart_service()
        j = journal_seit(t0)
        check("Testschalter im Journal, erste Prüfung nach 300 s",
              "Testschalter ONEHUMANITY_TESTSCHALTER_DEBIAN: Release-Datei vom Testserver" in j
              and "Großer Sprung: erste Prüfung in 300 s, danach alle 6 h" in j, j[-600:])

        ok, t = pruefen_lassen("Großer Sprung: Debian stable ist trixie wie dieses Gerät")
        check("stable = trixie wie das Gerät: kein Angebot", ok and nur_sprung() == [], journal_seit(t)[-300:])
        check("Range-Anfrage: nur die ersten 8 KB", steuer("debian_abfragen")[-1:] == ["bytes=0-8191"],
              steuer("debian_abfragen"))

        steuer("debian?codename=forky&version=14.0")
        ok, t = pruefen_lassen("Großer Sprung: Debian stable ist jetzt forky (14.0) – Angebot in der Inbox")
        n = nur_sprung() or []
        check("stable = forky 14.0: genau ein Angebot, ungelesen",
              ok and len(n) == 1 and {k: n[0].get(k) for k in ("id", "codename", "version", "von", "gelesen")}
              == {"id": "sprung-forky", "codename": "forky", "version": "14.0", "von": "trixie", "gelesen": False},
              (n, journal_seit(t)[-300:]))
        b, f = (n[0].get("bereit") or {}) if n else {}, frei()
        check("Bereitschaft: frei %.1f GB (statvfs %.1f GB), nötig 5 GB, Netzteil ja (VM ohne Akku)"
              % ((b.get("platz_frei") or 0) / GB, f / GB),
              abs((b.get("platz_frei") or 0) - f) < 0.2 * GB and b.get("platz_noetig") == 5 * GB
              and b.get("netzteil") is True and b.get("bereit") == (f >= 5 * GB), b)
        check("Leiste: Symbol mit einem ungelesenen", wait_until(lambda: ungelesen() == 1, 10), ungelesen())
        z = lies_json(INBOX)
        gespeichert = [m for m in z.get("nachrichten", []) if m.get("art") == "sprung"]
        check("inbox.json: sprung_angeboten forky, die Bereitschaft ist nicht gespeichert",
              z.get("sprung_angeboten") == "forky" and len(gespeichert) == 1 and "bereit" not in gespeichert[0], z)
        ok, tok, gelesen = oeffnen_und_lesen("u7-1-sprung")
        check("Inbox zeigt das Angebot und markiert es als gelesen (Screenshot u7-1-sprung)", ok and bool(tok) and gelesen)
        inbox_zu()

        ok, t = pruefen_lassen("Großer Sprung: forky schon angeboten")
        check("zweite Prüfung: kein zweites Angebot, gelesen bleibt gelesen",
              ok and [m.get("gelesen") for m in nur_sprung() or []] == [True], nur_sprung())

        strom(80, False)
        dropin(akku=True)
        restart_service()
        akku = wait_until(lambda: [m for m in nur_sprung() or [] if (m.get("bereit") or {}).get("netzteil") is False],
                          15)
        check("Laptop im Akkubetrieb: Bereitschaft sofort „Netzteil nein, nicht bereit“ (ohne neue Prüfung)",
              bool(akku) and akku[0]["bereit"]["bereit"] is False, nur_sprung())
        befehl("inbox.oeffnen")
        time.sleep(3)
        screenshot("u7-2-sprung-akku")
        inbox_zu()
        dropin()
        restart_service()

        ok_weg, _ = befehl("inbox.entfernen", "kennung=sprung-forky")
        ok, t = pruefen_lassen("Großer Sprung: forky schon angeboten")
        check("entfernt: kommt nicht wieder", ok_weg and ok and nur_sprung() == [], nur_sprung())

        steuer("debian?roh=" + quote("<html><body>Bitte im WLAN anmelden</body></html>"))
        ok, t = pruefen_lassen("Großer Sprung: Release-Datei von Debian stable nicht lesbar")
        check("ungültige Release-Datei: nur ein Eintrag im Journal, keine Nachricht",
              ok and nur_sprung() == [] and "Angebot in der Inbox" not in journal_seit(t), journal_seit(t)[-300:])
    finally:
        inbox_zu()
        if os.path.lexists(DROPIN):
            os.unlink(DROPIN)
        shutil.rmtree(STROM, ignore_errors=True)
        sh(["systemctl", "daemon-reload"], check_rc=True)
        stop_service()                                    # erst anhalten: der Daemon schreibt nichts mehr
        zurueck(INBOX, vorher_inbox)
        zurueck(OS_ZUSTAND, vorher_os)
        sh(["systemctl", "stop", UNIT])
        restart_service()
    check("aufgeräumt: Drop-in und Testordner weg, inbox.json und os-update.json wie vorher",
          not os.path.exists(DROPIN) and not os.path.exists(STROM) and sichern(OS_ZUSTAND) == vorher_os
          and (sichern(INBOX) == vorher_inbox if vorher_inbox is not None
               else json.loads(sichern(INBOX) or b"{}").get("nachrichten", []) == []))


if __name__ == "__main__":
    main()
