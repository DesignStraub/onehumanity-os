#!/usr/bin/env python3
"""A6 (App-Store): Updates, mit dem Testserver aus A3 statt GitHub. Als root in der VM (Profil dev).

- Beim Öffnen der Store-Kachel sieht der Daemon nach: genau eine API-Abfrage je installierter App, das Manifest des
  neuen Releases über raw, kein Download; noch einmal (Reiter „Installiert“) kommt aus dem Zwischenspeicher
- Hinweis über der Suche, Punkt am Reiter, Zeile „Update verfügbar“; Bedienung per Tastatur bis zur Bestätigung
  (Standard „Abbrechen“), die geänderte Domains hervorhebt; erst Tab + Enter installiert
- die bisherige Version bleibt (Ordner und „vorher“); Zurück (von außen, onectl) bietet das Update wieder an, ohne
  neue Abfrage, und die offene Seite zeigt es (Long-Poll weckt sie); wieder vor über die Seite tauscht nur (kein
  zweiter Download). Die App öffnet dafür mit Shift+Enter daneben, der Store bleibt (Enter allein öffnet sie im Feld
  des Stores, PLAN.md 3n; das prüft test_a5.py)
- ein älteres Release wird nie angeboten; store.json hält fest, wann zuletzt geprüft wurde (tägliche Prüfung:
  Zeitsteuerung nur im Unit-Test, hier nicht abgewartet)
"""
import json
import os
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, STATE_DIR, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 stop_service, tasten, tiles, wait_until)
from test_a3 import (RECHNER, TESTSERVER, UNIT, angezeigt, aufraeumen, befehl, downloads, dropin,  # noqa: E402
                     gemeldet, kachel, server_starten, steuer)

REPO = "a3-test/rechner"
LATEST = "/api/repos/%s/releases/latest" % REPO
SHIFT_TAB = ["-M", "shift", "-k", "Tab", "-m", "shift"]
STAND = os.path.join(STATE_DIR, "store.json")


def anzahl(anfang):
    return len([p for p in steuer("abfragen") if p.startswith(anfang)])


def apps():
    rc, out = ctl("apps")
    return {a["name"]: a for a in out.get("apps", [])} if rc == 0 and isinstance(out, dict) else {}


def version():
    return apps().get(RECHNER, {}).get("version")


def updates():
    ok, r = befehl("store.updates")
    return r.get("updates") if ok else None


def store_oeffnen():
    rc, out = ctl("befehl", "store.oeffnen")
    time.sleep(3.0)                       # Seite lädt, sieht nach Updates (Daemon fragt den Testserver), zeichnet
    return rc == 0, out


def stand_weg():
    for p in (STAND, STAND + ".tmp"):
        try:
            os.unlink(p)
        except FileNotFoundError:
            pass


def pruefen():
    # --- Ausgangslage: 1.0.0 installiert, danach 1.1.0 mit einer neuen Domain veröffentlicht ------------------
    ok, d = befehl("store.details", REPO)
    ok2, r = befehl("app.installieren", REPO, d.get("release", {}).get("tag", "") if ok else "", angezeigt(d))
    check("Ausgangslage: %s 1.0.0 installiert" % RECHNER, ok and ok2 and r.get("version") == "1.0.0", r)
    steuer("neu?repo=%s&version=1.1.0&domains=api.example.org" % REPO)
    restart_service(keep_state=True)      # wie am nächsten Tag: Zwischenspeicher leer
    check("Nach dem Neustart: noch keine Prüfung (erst beim Öffnen oder nach 5 Minuten)",
          not os.path.exists(STAND) and updates() == [], updates())

    # --- Öffnen der Store-Kachel: eine Abfrage je App ----------------------------------------------------------
    api0, raw0 = anzahl(LATEST), anzahl("/raw/%s/refs/tags/v1.1.0/" % REPO)
    start = time.time()
    ok, out = store_oeffnen()
    check("Store geöffnet: genau eine API-Abfrage für die App", ok and wait_until(
        lambda: anzahl(LATEST) - api0 == 1, 10) and anzahl(LATEST) - api0 == 1, (out, anzahl(LATEST) - api0))
    # Der Daemon holt das Manifest erst nach der Antwort der API (im selben Hintergrund-Thread): darauf warten
    raw = "/raw/%s/refs/tags/v1.1.0/" % REPO
    check("… Manifest von 1.1.0 über raw, nichts geladen", wait_until(lambda: anzahl(raw) - raw0 >= 1, 10)
          and anzahl(raw) - raw0 == 1 and downloads(REPO) == 1, (anzahl(raw) - raw0, anzahl("/raw/"), downloads(REPO)))
    u = updates() or []
    check("store.updates: 1.1.0 installierbar, mit der neuen Domain", len(u) == 1 and u[0]["installierbar"]
          and u[0]["manifest"]["version"] == "1.1.0" and u[0]["manifest"]["domains"] == ["api.example.org"]
          and u[0]["installiert"]["version"] == "1.0.0", u)
    try:
        st = os.stat(STAND)
        with open(STAND) as f:
            inhalt = json.load(f)
    except (OSError, ValueError) as e:
        st, inhalt = None, repr(e)
    check("store.json: Zeitpunkt der Prüfung, nur für one lesbar (0600)", st is not None
          and stat.S_IMODE(st.st_mode) == 0o600 and isinstance(inhalt, dict)
          and abs(inhalt.get("updates_geprueft", 0) - start) < 60, inhalt)
    screenshot("a6-1-hinweis")
    info("Hinweis über der Suche, Punkt am Reiter: Screenshot a6-1-hinweis.png")

    # --- Tastatur: Hinweis -> Reiter „Installiert“ -> Bestätigung ---------------------------------------------
    tasten(*SHIFT_TAB)                    # vom Suchfeld zurück auf „Ansehen“ im Hinweis
    tasten("-k", "Return")                # Reiter „Installiert“, Fokus auf „Auf 1.1.0 aktualisieren“
    time.sleep(1.5)
    screenshot("a6-2-installiert")
    check("Reiter „Installiert“ sieht noch einmal nach: aus dem Zwischenspeicher (keine neue Abfrage)",
          anzahl(LATEST) - api0 == 1, anzahl(LATEST) - api0)
    tasten("-k", "Return")                # Bestätigung öffnen
    time.sleep(1.0)
    screenshot("a6-3-bestaetigen")
    info("Bestätigung mit hervorgehobener Domain: Screenshot a6-3-bestaetigen.png")
    tasten("-k", "Return")                # Standard „Abbrechen“
    time.sleep(1.0)
    check("Enter in der Bestätigung bricht ab", version() == "1.0.0" and downloads(REPO) == 1, apps())
    tasten("-k", "Return")                # Fokus wieder auf dem Update-Knopf: Bestätigung erneut
    time.sleep(1.0)
    tasten("-k", "Tab", "-k", "Return")   # „Aktualisieren“
    check("Tab + Enter aktualisiert auf 1.1.0, vorher 1.0.0", wait_until(lambda: version() == "1.1.0", 20)
          and apps().get(RECHNER, {}).get("vorher") == "1.0.0", apps())
    check("Ein Download (1.1.0), die bisherige Version bleibt auf der Platte", downloads(REPO) == 2
          and os.path.isdir(os.path.join(STATE_DIR, "apps", RECHNER, "1.0.0"))
          and os.path.isdir(os.path.join(STATE_DIR, "apps", RECHNER, "1.1.0")), downloads(REPO))
    check("Kein Update mehr angeboten", updates() == [], updates())
    time.sleep(1.5)
    screenshot("a6-4-aktualisiert")
    tasten("-M", "shift", "-k", "Return", "-m", "shift")   # Fokus auf „Öffnen“; mit Shift daneben (PLAN.md 3n)
    check("Shift+Enter auf „Öffnen“: die App läuft als 1.1.0, daneben", gemeldet(RECHNER, "1.1.0"), kachel(RECHNER))
    check("  die Store-Kachel bleibt offen (die Seite unten braucht sie)",
          any(t.get("art") == "store" for t in tiles().values()), tiles())

    # --- Zurück (von außen) und wieder vor (über die Seite) --------------------------------------------------------
    api1 = anzahl(LATEST)
    ok, r = befehl("app.zuruecksetzen", RECHNER, "version=1.1.0")
    check("Zurück nur auf die angezeigte Version: 1.1.0 ist nicht die vorherige (409 stale)",
          not ok and r.get("code") == "stale" and version() == "1.1.0", r)
    ok, r = befehl("app.zuruecksetzen", RECHNER, "version=1.0.0")
    u = updates() or []
    check("Zurück auf 1.0.0 (onectl): Update auf 1.1.0 wieder angeboten, ohne neue Abfrage",
          ok and [x["release"]["tag"] for x in u] == ["v1.1.0"] and anzahl(LATEST) == api1, (r, u))
    store_oeffnen()                       # Kachel nach vorn (die Liste hat die Seite schon neu: Long-Poll)
    screenshot("a6-5-zurueck")
    info("Liste nach dem Zurück von außen: Screenshot a6-5-zurueck.png")
    n = downloads(REPO)
    tasten(*SHIFT_TAB)                    # Fokus war auf „Öffnen“; davor steht wieder „Auf 1.1.0 aktualisieren“
    tasten("-k", "Return")                # Bestätigung
    time.sleep(1.0)
    tasten("-k", "Tab", "-k", "Return")   # „Aktualisieren“
    check("Die Seite zeigt das Update wieder: Shift+Tab, Enter, Tab, Enter – 1.1.0, vorher 1.0.0",
          wait_until(lambda: version() == "1.1.0", 20) and apps().get(RECHNER, {}).get("vorher") == "1.0.0", apps())
    check("Wieder vor: nur getauscht, kein zweiter Download", downloads(REPO) == n, downloads(REPO))

    # --- Älteres Release wird nicht angeboten ----------------------------------------------------------------------
    steuer("neu?repo=%s&version=1.0.5" % REPO)
    restart_service(keep_state=True)
    ok, r = befehl("store.updates", "pruefen=ja")
    check("Neuestes Release 1.0.5 < 1.1.0: kein Update", ok and r["updates"] == [] and r["geprueft"], r)
    ok, d = befehl("store.details", REPO)
    check("Details: Release v1.0.5, kein Update-Knopf (update: false)", ok and d["release"]["tag"] == "v1.0.5"
          and d["update"] is False and d["installiert"]["version"] == "1.1.0", d)
    ok, r = befehl("app.aktualisieren", RECHNER)
    check("app.aktualisieren lehnt das ältere Release ab", not ok and r.get("code") == "up_to_date", r)
    ok, r = befehl("app.entfernen", RECHNER)
    check("Aufräumen: App entfernt", ok, r)


def main():
    print("A6 – Updates (Testserver statt GitHub, %s)" % TESTSERVER)
    stop_service()
    aufraeumen()
    stand_weg()
    server_starten()
    dropin(True)
    try:
        restart_service()
        _rc, journal, _e = sh(["journalctl", "-u", SERVICE, "-n", "300", "--no-pager"])
        check("Daemon nutzt den Testserver (Testschalter, Profil dev)", "Testserver %s statt GitHub" % TESTSERVER
              in journal)
        pruefen()
    finally:
        dropin(False)
        sh(["systemctl", "stop", UNIT])
        stop_service()
        aufraeumen()
        stand_weg()
    finish()


if __name__ == "__main__":
    main()
