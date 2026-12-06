#!/usr/bin/env python3
"""Updater U6b (PLAN.md 3g): Inbox – Nachrichten des Systems. Als root in der VM (Profil dev).

Geprüft über onectl als Benutzer one und mit dem Token der Seite:
- Ohne inbox.json (wie nach der Installation): Die Inbox merkt sich nur OS- und Debian-Version, keine Nachricht,
  kein Symbol in der Leiste (state.inbox.ungelesen 0).
- inbox.json mit älteren Versionen (wie nach einem Update): beim Start je eine Nachricht für die OS-Version (mit
  den Punkten aus CHANGELOG.json des Versionsordners) und für das Debian-Punkt-Update; die Leiste zeigt das Symbol
  (Screenshot u6b-1-leiste-inbox).
- inbox.oeffnen: genau eine Inbox-Kachel; die Seite markiert alles als gelesen, das Symbol verschwindet
  (Screenshot u6b-2-inbox). Ihr Token darf inbox.liste, aber nicht update.pruefen und nicht inbox.oeffnen.
- „Neustart empfohlen“ (Testordner wie test_u6): Nachricht ganz oben, lässt sich nicht entfernen; Symbol wieder da
  (Screenshot u6b-3-neustart-empfohlen).
Aufräumen (immer): inbox.json wie vorher, Drop-in und Testordner weg, Daemon neu gestartet.
"""
import glob
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, STATE_DIR, check, ctl, finish, info, restart_service, screenshot, sh, state,  # noqa: E402
                 tiles, wait_until)
from test_a3 import DROPIN_DIR, befehl  # noqa: E402
from test_s1 import api, token  # noqa: E402
from test_u3 import LIB, aktuell  # noqa: E402
from test_u6 import BASIS, DROPIN, LISTEN, erstes_paket, testordner  # noqa: E402

INBOX = os.path.join(STATE_DIR, "inbox.json")


def lies_json(pfad):
    with open(pfad) as f:
        return json.load(f)


def ungelesen():
    return ((state() or {}).get("inbox") or {}).get("ungelesen")


def liste():
    ok, erg = befehl("inbox.liste")
    return erg if ok else {"fehler": erg}


def aelter_debian(v):
    teile = [int(x) for x in v.split(".")]
    if teile[-1] > 0:
        teile[-1] -= 1
    else:
        teile = [teile[0] - 1, 9]
    return ".".join(str(x) for x in teile)


def inbox_zu():
    for tid, t in tiles().items():
        if t.get("art") == "inbox":
            ctl("close", tid)


def schreibe_inbox(obj):
    with open(INBOX, "w") as f:
        json.dump(obj, f)
    st = os.stat(STATE_DIR)
    os.chown(INBOX, st.st_uid, st.st_gid)
    os.chmod(INBOX, 0o600)


def oeffnen_und_lesen(bild):
    """inbox.oeffnen, warten bis die Seite alles als gelesen markiert hat, dann Screenshot."""
    ok, erg = befehl("inbox.oeffnen")
    tok = wait_until(lambda: token("inbox"), 15)
    gelesen = wait_until(lambda: ungelesen() == 0, 15)
    time.sleep(1.5)                                    # Leiste zeichnet ohne Symbol
    screenshot(bild)
    return ok, tok, gelesen


def main():
    print("U6b – Updater: Inbox (Nachrichten des Systems)")
    pruefen()
    finish()


def pruefen():
    v = (aktuell() or "/").split("/")[-1]
    with open("/etc/debian_version") as f:
        debian = f.read().strip()
    vorher = open(INBOX, "rb").read() if os.path.exists(INBOX) else None
    cl_pfad = os.path.join(LIB, "versionen", v, "CHANGELOG.json")
    punkte = lies_json(cl_pfad).get("punkte") if os.path.exists(cl_pfad) else []
    info("aktive Version %s, Debian %s, Changelog: %s" % (v, debian, punkte))
    try:
        inbox_zu()
        if os.path.exists(INBOX):
            os.unlink(INBOX)
        restart_service()
        z = lies_json(INBOX) if os.path.exists(INBOX) else None
        check("Erster Start: nur Versionen gemerkt (%s, Debian %s), keine Nachricht, kein Symbol" % (v, debian),
              z == {"nachrichten": [], "os_version": v, "debian_version": debian, "neustart_gelesen": None,
                    "hinweis_gezeigt": None, "sprung_angeboten": None, "apps_angeboten": None}
              and liste() == {"nachrichten": [], "ungelesen": 0} and ungelesen() == 0
              and oct(os.stat(INBOX).st_mode & 0o777) == "0o600", (z, liste()))

        alt = aelter_debian(debian)
        schreibe_inbox({"nachrichten": [], "os_version": "0.0.0", "debian_version": alt})
        restart_service()
        erg = liste()
        ids = [n.get("id") for n in erg.get("nachrichten", [])]
        os_n = [n for n in erg.get("nachrichten", []) if n.get("art") == "os"]
        check("Nach dem Update: Nachrichten für Version %s und Debian %s → %s, beide ungelesen" % (v, alt, debian),
              ids == ["debian-" + debian, "os-" + v] and erg.get("ungelesen") == 2, erg)
        check("Version %s mit den Punkten aus CHANGELOG.json des Versionsordners" % v,
              bool(os_n) and os_n[0].get("punkte") == punkte, os_n)
        check("Leiste: Symbol der Inbox mit 2 ungelesenen (state.inbox)", wait_until(lambda: ungelesen() == 2, 10),
              state().get("inbox"))
        time.sleep(1.5)
        screenshot("u6b-1-leiste-inbox")

        ok, tok, gelesen = oeffnen_und_lesen("u6b-2-inbox")
        kacheln = [t for t in tiles().values() if t.get("art") == "inbox"]
        check("inbox.oeffnen: eine Inbox-Kachel mit eigenem Token", ok and len(kacheln) == 1 and bool(tok), kacheln)
        check("Die Seite zeigt die Nachrichten und markiert sie als gelesen; das Symbol verschwindet",
              gelesen and liste().get("ungelesen") == 0, liste())
        befehl("inbox.oeffnen")
        check("Zweites Öffnen: dieselbe Kachel", len([t for t in tiles().values() if t.get("art") == "inbox"]) == 1)
        if tok:
            st1, _ = api("POST", "/api/befehle/inbox.liste", tok, {})
            st2, _ = api("POST", "/api/befehle/update.pruefen", tok, {})
            st3, _ = api("POST", "/api/befehle/inbox.oeffnen", tok, {})
            st4, _ = api("GET", "/api/state", tok)
            check("Token der Inbox: inbox.liste 200; update.pruefen, inbox.oeffnen, /api/state 403",
                  (st1, st2, st3, st4) == (200, 403, 403, 403), (st1, st2, st3, st4))
        ok, erg = befehl("inbox.entfernen", "kennung=debian-" + debian)
        check("inbox.entfernen: Debian-Nachricht weg, gespeichert", ok and [n["id"] for n in erg["nachrichten"]]
              == ["os-" + v] and [n["id"] for n in lies_json(INBOX)["nachrichten"]] == ["os-" + v], erg)
        inbox_zu()

        listen = sorted(glob.glob(os.path.join(LISTEN, "*security*_Packages")))
        erst = erstes_paket(listen[0]) if listen else None
        check("Paketliste von trixie-security für den Testordner", bool(erst), listen)
        if not erst:
            return
        testordner(listen[0], erst[0], erst[1], int(time.time()))
        os.makedirs(DROPIN_DIR, exist_ok=True)
        with open(DROPIN, "w") as f:
            f.write("[Service]\nEnvironment=ONEHUMANITY_TESTSCHALTER_NEUSTART=%s\n" % BASIS)
        sh(["systemctl", "daemon-reload"], check_rc=True)
        restart_service()
        erg = liste()
        erste = (erg.get("nachrichten") or [{}])[0]
        check("„Neustart empfohlen“ ganz oben, ungelesen, Symbol wieder da",
              erste.get("art") == "neustart" and erste.get("gelesen") is False and erste.get("sicherheit") == 1
              and wait_until(lambda: ungelesen() == 1, 10), erg)
        ok, fehler = befehl("inbox.entfernen", "kennung=neustart")
        check("„Neustart empfohlen“ lässt sich nicht entfernen (409 not_possible)",
              not ok and (fehler or {}).get("code") == "not_possible", fehler)
        ok, tok, gelesen = oeffnen_und_lesen("u6b-3-neustart-empfohlen")
        check("Inbox zeigt „Neustart empfohlen“; danach gelesen (gemerkt bis zum nächsten Sicherheitsupdate)",
              ok and gelesen and lies_json(INBOX).get("neustart_gelesen") == erste.get("zeit"), liste())
    finally:
        inbox_zu()
        if os.path.lexists(DROPIN):
            os.unlink(DROPIN)
        shutil.rmtree(BASIS, ignore_errors=True)
        sh(["systemctl", "daemon-reload"], check_rc=True)
        sh(["systemctl", "stop", SERVICE])          # erst anhalten: der Daemon schreibt inbox.json nicht mehr
        if vorher is None:
            if os.path.lexists(INBOX):
                os.unlink(INBOX)
        else:
            with open(INBOX, "wb") as f:
                f.write(vorher)
            st = os.stat(STATE_DIR)
            os.chown(INBOX, st.st_uid, st.st_gid)
            os.chmod(INBOX, 0o600)
        restart_service()
    jetzt = open(INBOX, "rb").read() if os.path.exists(INBOX) else None
    check("aufgeräumt: inbox.json wie vorher (gab es keine: nur die Versionen), Drop-in und Testordner weg",
          (jetzt == vorher if vorher is not None else json.loads(jetzt or b"{}").get("nachrichten") == [])
          and not os.path.exists(DROPIN) and not os.path.exists(BASIS), jetzt)


if __name__ == "__main__":
    main()
