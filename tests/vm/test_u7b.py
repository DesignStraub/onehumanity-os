#!/usr/bin/env python3
"""Updater U7b (PLAN.md 3g): gesammelte App-Updates, mit dem Testserver aus A3 statt GitHub. Als root in der VM
(Profil dev). Die Inbox beginnt ohne Nachrichten (Versionen bleiben, sonst käme „Neu in Version …“).

- Zwei Apps (A3 Rechner, U7b Uhr) mit 1.0.0, dann neue Releases: Rechner 1.1.0 (gleiche Rechte), Uhr 1.1.0 (neue
  Domain). Prüfung des Stores -> genau eine ungelesene Nachricht „App-Updates“ mit beiden, die Uhr mit neuen Rechten;
  Symbol in der Leiste; inbox.json mit apps_angeboten (0600). Screenshot u7b-1-inbox.
- „Nächster Tag“ (Daemon neu, Zwischenspeicher leer): Rechner 1.2.0 -> dieselbe Nachricht, still (bleibt gelesen).
- Simulierte Woche: apps_angeboten.zeit in inbox.json 8 Tage zurück (Daemon angehalten) -> neue, ungelesene Nachricht.
- „Alle installieren“ in der Inbox-Kachel (Tab, Tab, Enter): Rechner auf 1.2.0, die Uhr bleibt (neue Rechte); die
  Karte nennt nur noch die Uhr (Screenshot u7b-2-nach-alle); Verlauf mit Eintrag "app". Das Token der Inbox darf
  update.apps_installieren, aber nicht update.apps_automatisch.
- Einstellungen › Updates (Screenshot u7b-3-einstellungen): 1 wartet, 1 mit neuen Rechten.
- Automatik an (app-updates.json, 0600): Rechner 1.3.0 – mit offener Kachel nicht installiert; im Akkubetrieb unter
  30 % (Testschalter STROM wie test_u5) nicht; danach automatisch (Verlauf "app" automatisch, Screenshot
  u7b-4-verlauf). Die Uhr nie (neue Rechte).
Aufräumen (immer): Apps weg, inbox.json, os-update.json, app-updates.json und store.json wie vorher, Drop-in und
Testordner weg, Testserver aus.
"""
import json
import os
import shutil
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (STATE_DIR, check, ctl, finish, info, restart_service, screenshot, sh, state, stop_service,  # noqa: E402
                 tasten, tiles, wait_until, windows)
from test_a3 import (DROPIN_DIR, RECHNER, TESTSERVER, UNIT, angezeigt, aufraeumen, befehl, gemeldet,  # noqa: E402
                     kachel, server_starten, steuer)
from test_s1 import api, token  # noqa: E402
from test_s3 import journal_seit  # noqa: E402
from test_u5 import STROM, strom  # noqa: E402
from test_u6b import INBOX, inbox_zu, lies_json  # noqa: E402

REPO = "a3-test/rechner"
UHR_REPO, UHR = "u7b-test/uhr", "u7b-test-uhr"
DROPIN = os.path.join(DROPIN_DIR, "u7b-apps.conf")
OS_ZUSTAND = os.path.join(STATE_DIR, "os-update.json")
APP_UPDATES = os.path.join(STATE_DIR, "app-updates.json")
STAND = os.path.join(STATE_DIR, "store.json")
TAG = 24 * 3600


def dropin(akku=False):
    zeilen = ["[Service]", "Environment=ONEHUMANITY_TESTSCHALTER_GITHUB=%s" % TESTSERVER]
    if akku:
        zeilen.append("Environment=ONEHUMANITY_TESTSCHALTER_STROM=%s" % STROM)
    os.makedirs(DROPIN_DIR, exist_ok=True)
    with open(DROPIN, "w") as f:
        f.write("\n".join(zeilen) + "\n")
    sh(["systemctl", "daemon-reload"], check_rc=True)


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


def versionen():
    rc, out = ctl("apps")
    return {a["name"]: a for a in out.get("apps", [])} if rc == 0 and isinstance(out, dict) else {}


def version(k):
    return versionen().get(k, {}).get("version")


def inbox():
    ok, erg = befehl("inbox.liste")
    return erg if ok and isinstance(erg, dict) else {}


def apps_nachricht():
    return next((n for n in inbox().get("nachrichten", []) if n.get("art") == "apps"), None)


def kurz(n):
    """Nachricht "apps" -> [(Kennung, von, auf, neue Rechte)]."""
    return [(u["name"], u["von"], u["auf"], u["rechte"]) for u in (n or {}).get("updates", [])]


def ungelesen():
    return ((state() or {}).get("inbox") or {}).get("ungelesen")


def verlauf_apps():
    ok, erg = befehl("update.verlauf")
    return (erg or {}).get("apps") if ok else None


def app_eintraege():
    """Einträge "app" der beiden Test-Apps im Verlauf (älteste zuerst)."""
    ok, erg = befehl("update.verlauf")
    return [e for e in (erg or {}).get("verlauf", []) if e.get("art") == "app" and e.get("name") in (RECHNER, UHR)
            ] if ok else []


def kacheln_zu(*arten):
    """Schließt Kacheln dieser Arten; läuft der Daemon nicht, nichts (das Aufräumen geht weiter)."""
    try:
        for tid, t in tiles().items():
            if t.get("art") in arten:
                ctl("close", tid)
    except Exception as e:  # noqa: BLE001
        info("Kacheln nicht geschlossen: %r" % e)


def inbox_fokus():
    """Das Fenster der Inbox-Seite hat den Tastatur-Fokus (sonst gingen die Tasten in eine andere Kachel)."""
    _rc, out, _e = sh(["pgrep", "-u", "one", "-f", "^cog .*/inbox#token="])
    pids = {int(p) for p in out.split()}
    return any(w["focused"] and w["pid"] in pids for w in windows())


def alle_per_token(tok):
    """update.apps_installieren mit dem Token der Inbox; 409 (eine Runde läuft gerade): kurz warten."""
    r = wait_until(lambda: (lambda a: a if a[0] != 409 else None)(
        api("POST", "/api/befehle/update.apps_installieren", tok, {})), 15)
    return r or (409, None)


def wie_vorher(pfad, daten):
    jetzt = sichern(pfad)
    if daten is not None:
        return jetzt == daten
    if pfad == INBOX:                     # gab es keine: der Daemon legt sie mit den Versionen an
        return json.loads(jetzt or b"{}").get("nachrichten", []) == []
    return jetzt is None


def installieren(repo):
    ok, d = befehl("store.details", repo)
    ok2, r = befehl("app.installieren", repo, d.get("release", {}).get("tag", "") if ok else "", angezeigt(d))
    return ok and ok2, r


def pruefen_lassen():
    """Wie der Store beim Öffnen: store.updates pruefen=ja; die Runde der App-Updates folgt im Hintergrund."""
    ok, r = befehl("store.updates", "pruefen=ja")
    return ok, r


def frische_inbox(vorher):
    """inbox.json ohne Nachrichten, aber mit den Versionen von vorher (sonst hielte die Inbox ein Update fest)."""
    alt = json.loads(vorher) if vorher else {}
    neu = {k: alt[k] for k in ("os_version", "debian_version", "hinweis_gezeigt", "sprung_angeboten") if k in alt}
    zurueck(INBOX, json.dumps(neu).encode())


def main():
    print("U7b – gesammelte App-Updates (Testserver statt GitHub, %s)" % TESTSERVER)
    pruefen()
    finish()


def pruefen():
    vorher = {p: sichern(p) for p in (INBOX, OS_ZUSTAND, APP_UPDATES, STAND)}
    try:
        kacheln_zu("inbox")
        stop_service()
        aufraeumen()
        for p in (APP_UPDATES, STAND):
            zurueck(p, None)
        frische_inbox(vorher[INBOX])
        server_starten()
        dropin()
        restart_service()
        ablauf()
    finally:
        kacheln_zu("inbox", "einstellungen", "app")
        if os.path.lexists(DROPIN):
            os.unlink(DROPIN)
        shutil.rmtree(STROM, ignore_errors=True)
        sh(["systemctl", "daemon-reload"], check_rc=True)
        sh(["systemctl", "stop", UNIT])
        stop_service()                                    # erst anhalten: der Daemon schreibt nichts mehr
        aufraeumen()
        for p, daten in vorher.items():
            zurueck(p, daten)
        restart_service()
    check("aufgeräumt: Apps, Drop-in und Testordner weg; inbox.json, os-update.json, app-updates.json, store.json "
          "wie vorher", not os.path.exists(DROPIN) and not os.path.exists(STROM) and versionen() == {}
          and all(wie_vorher(p, d) for p, d in vorher.items()),
          {os.path.basename(p): wie_vorher(p, d) for p, d in vorher.items()})


def ablauf():
    # --- Ausgangslage: zwei Apps mit 1.0.0 -------------------------------------------------------------------------
    steuer("neu?repo=%s&version=1.0.0&name=U7b%%20Uhr" % UHR_REPO)
    ok1, r1 = installieren(REPO)
    ok2, r2 = installieren(UHR_REPO)
    check("Ausgangslage: %s und %s mit 1.0.0, Inbox leer, kein Verlauf der Test-Apps" % (RECHNER, UHR), ok1 and ok2
          and version(RECHNER) == "1.0.0" and version(UHR) == "1.0.0" and inbox().get("nachrichten") == []
          and app_eintraege() == [], (r1, r2, app_eintraege()))
    check("Option „automatisch installieren“: Standard aus", (verlauf_apps() or {}).get("automatisch") is False,
          verlauf_apps())

    # --- Prüfung: genau eine ungelesene Nachricht mit beiden ---------------------------------------------------------
    steuer("neu?repo=%s&version=1.1.0" % REPO)
    steuer("neu?repo=%s&version=1.1.0&name=U7b%%20Uhr&domains=api.example.org" % UHR_REPO)
    t0 = time.time()
    restart_service()                     # Zwischenspeicher leer: beim Installieren gemerkt (10 min): neuestes 1.0.0
    ok, r = pruefen_lassen()
    n = wait_until(apps_nachricht, 15)
    check("Prüfung: eine Nachricht „App-Updates“, ungelesen; die Uhr mit neuen Rechten (neue Domain)",
          ok and n is not None and not n["gelesen"] and kurz(n) == [(RECHNER, "1.0.0", "1.1.0", False),
                                                                    (UHR, "1.0.0", "1.1.0", True)], (r, n))
    check("Leiste: Symbol mit einem ungelesenen", wait_until(lambda: ungelesen() == 1, 10), ungelesen())
    z = lies_json(INBOX)
    st = os.stat(INBOX)
    check("inbox.json: apps_angeboten mit kennung@version, 0600",
          (z.get("apps_angeboten") or {}).get("updates") == ["%s@1.1.0" % RECHNER, "%s@1.1.0" % UHR]
          and stat.S_IMODE(st.st_mode) == 0o600, z.get("apps_angeboten"))
    check("Journal: „Inbox: App-Updates neu (2)“", "Inbox: App-Updates neu (2)" in journal_seit(t0),
          journal_seit(t0)[-400:])
    erste_id = n["id"] if n else None
    befehl("inbox.oeffnen")
    tok = wait_until(lambda: token("inbox"), 15)
    check("Inbox geöffnet: alles als gelesen markiert", bool(tok) and wait_until(lambda: ungelesen() == 0, 15),
          ungelesen())
    time.sleep(1.5)
    screenshot("u7b-1-inbox")
    info("Nachricht „App-Updates“ in der Inbox: Screenshot u7b-1-inbox.png")
    inbox_zu()

    # --- Nächster Tag: neuere Version, nur die Liste ändert sich ---------------------------------------------------
    steuer("neu?repo=%s&version=1.2.0" % REPO)
    restart_service()                     # Zwischenspeicher leer, wie am nächsten Tag
    t1 = time.time()
    pruefen_lassen()
    n = wait_until(lambda: (lambda m: m if m and kurz(m)[:1] == [(RECHNER, "1.0.0", "1.2.0", False)] else None)(
        apps_nachricht()), 15)
    check("Nächster Tag (1.2.0): dieselbe Nachricht, still – bleibt gelesen, kein Punkt in der Leiste",
          n is not None and n["id"] == erste_id and n["gelesen"] and ungelesen() == 0
          and "App-Updates aktualisiert" in journal_seit(t1), (n, ungelesen()))

    # --- Simulierte Woche: die letzte Nachricht 8 Tage alt ----------------------------------------------------------
    stop_service()
    z = lies_json(INBOX)
    z["apps_angeboten"]["zeit"] -= 8 * TAG
    zurueck(INBOX, json.dumps(z).encode())
    restart_service()
    t2 = time.time()
    pruefen_lassen()
    n = wait_until(lambda: (lambda m: m if m and m["id"] != erste_id else None)(apps_nachricht()), 15)
    check("Eine Woche später, mit Neuem (Rechner 1.2.0): neue Nachricht, ungelesen",
          n is not None and not n["gelesen"] and kurz(n) == [(RECHNER, "1.0.0", "1.2.0", False),
                                                             (UHR, "1.0.0", "1.1.0", True)]
          and "App-Updates neu (2)" in journal_seit(t2), n)
    check("Leiste: wieder ein ungelesenes", wait_until(lambda: ungelesen() == 1, 10), ungelesen())

    # --- „Alle installieren“ in der Inbox-Kachel ------------------------------------------------------------------
    befehl("inbox.oeffnen")
    tok = wait_until(lambda: token("inbox"), 15)
    wait_until(lambda: ungelesen() == 0, 15)
    time.sleep(1.5)
    st1, _ = api("POST", "/api/befehle/update.apps_automatisch", tok, {"an": "an"})
    check("Token der Inbox: update.apps_automatisch verboten (403)", st1 == 403, st1)
    # Nie auf andere Knöpfe tabben (etwa „Jetzt neu starten“): nur mit der App-Nachricht allein und Fokus auf der Inbox
    nur_apps = [m.get("art") for m in inbox().get("nachrichten", [])] == ["apps"]
    if nur_apps and wait_until(inbox_fokus, 5):
        tasten("-k", "Tab", "-k", "Tab", "-k", "Return")   # „Ansehen“ (Uhr), dann „Alle installieren“
        weg = "Tastatur"
    else:
        info("Weitere Nachrichten in der Inbox oder kein Fokus – „Alle installieren“ über das Token der Seite")
        alle_per_token(tok)
        weg = "Token der Inbox"
    check("„Alle installieren“ (%s): Rechner auf 1.2.0 (vorher 1.0.0), die Uhr bleibt bei 1.0.0" % weg,
          wait_until(lambda: version(RECHNER) == "1.2.0", 30) and versionen()[RECHNER].get("vorher") == "1.0.0"
          and version(UHR) == "1.0.0", versionen())
    n = wait_until(lambda: (lambda m: m if m and len(kurz(m)) == 1 else None)(apps_nachricht()), 10)
    check("Die Karte nennt nur noch die Uhr (neue Rechte)", kurz(n) == [(UHR, "1.0.0", "1.1.0", True)], n)
    time.sleep(2.0)
    screenshot("u7b-2-nach-alle")
    info("Inbox nach „Alle installieren“: Screenshot u7b-2-nach-alle.png")
    e = app_eintraege()
    check("Verlauf: Eintrag app – A3 Rechner 1.0.0 -> 1.2.0, nicht automatisch",
          [(x["name"], x["von"], x["nach"], x["automatisch"]) for x in e] == [(RECHNER, "1.0.0", "1.2.0", False)], e)
    st2, erg = alle_per_token(tok)
    uebrig = ((erg or {}).get("ergebnis") or {}).get("uebrig") or []
    check("Token der Inbox darf update.apps_installieren: nichts mehr ohne neue Rechte, die Uhr übrig",
          st2 == 200 and [(u["name"], u["rechte"]) for u in uebrig] == [(UHR, True)], (st2, erg))
    inbox_zu()

    # --- Einstellungen › Updates ---------------------------------------------------------------------------------
    a = verlauf_apps() or {}
    check("update.verlauf: 1 wartet, davon 1 mit neuen Rechten, Option aus",
          {k: a.get(k) for k in ("automatisch", "ausstehend", "rechte", "bekannt")}
          == {"automatisch": False, "ausstehend": 1, "rechte": 1, "bekannt": True}, a)
    befehl("einstellungen.oeffnen", "bereich=updates")
    time.sleep(3.0)
    screenshot("u7b-3-einstellungen")
    info("Einstellungen › Updates mit App-Updates: Screenshot u7b-3-einstellungen.png")

    # --- Automatik ------------------------------------------------------------------------------------------------
    ok, r = befehl("update.apps_automatisch", "an")
    try:
        gespeichert, st = lies_json(APP_UPDATES), os.stat(APP_UPDATES)
    except (OSError, ValueError) as ex:
        gespeichert, st = repr(ex), None
    check("Automatik an: app-updates.json {version 1, automatisch true}, 0600, gehört one",
          ok and r.get("automatisch") is True and gespeichert == {"version": 1, "automatisch": True}
          and st is not None and stat.S_IMODE(st.st_mode) == 0o600 and st.st_uid == os.stat(STATE_DIR).st_uid,
          (r, gespeichert))
    steuer("neu?repo=%s&version=1.3.0" % REPO)
    befehl("app.oeffnen", RECHNER)
    check("Rechner läuft (1.2.0) in einer Kachel", bool(gemeldet(RECHNER, "1.2.0")), kachel(RECHNER))
    restart_service(keep_state=True)      # Zwischenspeicher leer; die Kachel kommt zurück (zuletzt)
    check("nach dem Neustart: Kachel des Rechners wieder da", bool(gemeldet(RECHNER, "1.2.0")), kachel(RECHNER))
    t3 = time.time()
    pruefen_lassen()
    wait_until(lambda: (lambda m: m and kurz(m)[:1] == [(RECHNER, "1.2.0", "1.3.0", False)])(apps_nachricht()), 15)
    time.sleep(2.0)
    check("Automatik, App offen: 1.3.0 nicht installiert (kein Neustart mitten in der Arbeit), steht in der Inbox",
          version(RECHNER) == "1.2.0" and kurz(apps_nachricht())[:1] == [(RECHNER, "1.2.0", "1.3.0", False)]
          and "App-Update automatisch" not in journal_seit(t3), (versionen(), apps_nachricht()))
    kacheln_zu("app", "einstellungen")
    strom(20, False)
    dropin(akku=True)
    restart_service()                     # ohne den letzten Zustand: die Kachel kommt nicht zurück
    t4 = time.time()
    pruefen_lassen()
    check("Automatik im Akkubetrieb unter 30 %: nichts installiert",
          wait_until(lambda: "Akkubetrieb unter 30 %" in journal_seit(t4), 15) and version(RECHNER) == "1.2.0",
          journal_seit(t4)[-400:])
    dropin()
    shutil.rmtree(STROM, ignore_errors=True)
    restart_service()
    check("App zu (keine Kachel des Rechners)", kachel(RECHNER) is None, kachel(RECHNER))
    t5 = time.time()
    pruefen_lassen()
    check("Automatik: App zu, am Netz – 1.3.0 automatisch installiert",
          wait_until(lambda: version(RECHNER) == "1.3.0", 30)
          and "App-Update automatisch: %s 1.2.0 -> 1.3.0" % RECHNER in journal_seit(t5), journal_seit(t5)[-400:])
    e = app_eintraege()
    check("Verlauf: zweiter Eintrag app, automatisch; die Uhr nie (neue Rechte)",
          [(x["name"], x["nach"], x["automatisch"]) for x in e] == [(RECHNER, "1.2.0", False), (RECHNER, "1.3.0", True)]
          and version(UHR) == "1.0.0", e)
    check("Inbox: nur noch die Uhr", kurz(apps_nachricht()) == [(UHR, "1.0.0", "1.1.0", True)], apps_nachricht())
    befehl("einstellungen.oeffnen", "bereich=updates")
    time.sleep(3.0)
    screenshot("u7b-4-verlauf")
    info("Verlauf mit App-Updates (von Hand und automatisch): Screenshot u7b-4-verlauf.png")


if __name__ == "__main__":
    main()
