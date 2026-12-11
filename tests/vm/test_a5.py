#!/usr/bin/env python3
"""A5 (App-Store): Store-Kachel, mit dem Testserver aus A3 statt GitHub. Als root in der VM (Profil dev).

Bedient wird die echte Seite in ihrer Kachel – mit der Tastatur (wtype), geprüft über onectl, den Testserver
(welche Anfragen kamen an), das Journal und Screenshots:
- store.oeffnen öffnet die Store-Kachel (System-Kachel, eigene Seite, nicht in der Web-cgroup) und sucht
- ganz GitHub (8.12.): Webseiten und Projekte als Karten; „Öffnen“ (mit der Tastatur) öffnet die Webseite als
  Web-Kachel im Feld des Stores (9.12., PLAN.md 3n: wie ein Link im selben Tab), kachel.zurueck holt den Store wieder;
  mit Shift daneben, der Store bleibt
- Mitgeliefert (8.12.): passende mitgelieferte Apps stehen über den Treffern; „Öffnen“ startet sie (hier Notizen) im
  Feld des Stores; „←“ in der Kopfleiste der Notizen (seit 11.12., PLAN.md 3u; davor in der Leiste) holt den Store mit
  derselben Suche wieder, beim Store ist er dann blass
- Repo direkt (ohne Topic): unbekannte Quelle; HTML in der Beschreibung bleibt Text (kein Bild nachgeladen)
- Installieren: Enter öffnet die Bestätigung, deren Standard „Abbrechen“ ist; erst Tab + Enter installiert;
  danach öffnet Enter auf „Öffnen“ die App
- GitHub-Limit: Meldung mit Wartezeit
- zentrale Suche: Vorschlag „Im App-Store suchen“, die Such-Seite darf store.oeffnen
- Reiter „Installiert“: Entfernen mit Bestätigung
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (PORT, SERVICE, STATE_DIR, check, ctl, finish, http, info, kopf_knopf,  # noqa: E402
                 kopf_pfeil_staerke, kopf_zeigen, log_von, restart_service, screenshot, sh, stop_service, suche_token,
                 tasten, tiles, wait_until, zeiger_pfad)
from test_a3 import (RECHNER, TESTSERVER, UNIT, aufraeumen, dropin, gemeldet, kachel, server_starten,  # noqa: E402
                     steuer)

SHIFT_TAB = ["-M", "shift", "-k", "Tab", "-m", "shift"]


def store_pid():
    _rc, out, _e = sh(["pgrep", "-u", "one", "-f", "^cog .*/store#token="])
    pids = [int(p) for p in out.split()]
    return pids[0] if len(pids) == 1 else None


def store_kachel():
    return next((dict(t, id=i) for i, t in tiles().items() if t.get("art") == "store"), None)


def feld(tid):
    """Rechteck des Feldes einer Kachel (Plan des Daemons)."""
    t = tiles().get(tid)
    return t and (t["rect"]["x"], t["rect"]["y"], t["rect"]["w"], t["rect"]["h"])


def cog_hoert(tid, timeout=10):
    """Hat das cog der Kachel seinen Verlauf gemeldet (Patch 0016)? Erst dann nimmt es Zurück an."""
    return wait_until(lambda: "Verlauf zurueck=" in (log_von("tile-" + tid) + log_von("sys-store-" + tid)), timeout)


def pfeil_messen(rect, key, weiter=()):
    """Zeiger an die Oberkante der Kachel rect, bis ihre Kopfleiste steht (cog meldet es im Log key), dann die Stärke
    von „←“ (lib.kopf_pfeil_staerke), danach weiter auf dem Weg (etwa ein Klick). None: keine Kopfleiste."""
    vorher = log_von(key).count("Kopfleiste an")
    p = zeiger_pfad(*kopf_zeigen(rect, 1800) + tuple(weiter), warten=False)
    da = wait_until(lambda: log_von(key).count("Kopfleiste an") > vorher, 5)
    time.sleep(0.3)
    staerke = kopf_pfeil_staerke(rect) if da else None
    p.wait(30)
    return staerke


def abfragen(teil):
    return [p for p in steuer("abfragen") if teil in p]


def journal_seit(start):
    _rc, out, _e = sh(["journalctl", "-u", SERVICE, "--since", "@%d" % int(start), "-o", "cat", "--no-pager"])
    return out


def oeffnen(**args):
    """store.oeffnen über onectl; danach Zeit für Long-Poll, Abfrage beim Daemon und Zeichnen der Seite."""
    rc, out = ctl("befehl", "store.oeffnen", *["%s=%s" % kv for kv in args.items()])
    time.sleep(2.0)
    return rc == 0, out


def installiert():
    rc, out = ctl("apps")
    return [(a["name"], a["version"]) for a in out.get("apps", [])] if rc == 0 and isinstance(out, dict) else None


def pruefen():
    start = time.time()

    # --- Seite und Kachel ------------------------------------------------------------------------------------
    st, kopf, _ = http("GET", "/store")
    csp = kopf.get("Content-Security-Policy", "")
    check("Seite /store mit strenger CSP (eigene Scripte, Bilder nur eigene und blob:)",
          st == 200 and "script-src 'self'" in csp and "connect-src 'self'" in csp and "img-src 'self' blob:" in csp
          and "unsafe-inline" not in csp, (st, csp))
    oeffnen()                                          # ohne Suchwörter: Startseite
    time.sleep(1.0)
    screenshot("a5-0-start-mitgeliefert")
    info("Startseite: „Mitgeliefert“ über den Apps von GitHub (Screenshot a5-0-start-mitgeliefert.png)")
    ok, out = oeffnen(text="rechner")
    t = store_kachel()
    pid = store_pid()
    check("store.oeffnen: Store-Kachel offen", ok and t is not None and pid is not None, (out, t, pid))
    with open("/proc/%d/cgroup" % pid if pid else "/dev/null") as f:
        cg = f.read().strip()
    check("Store-Kachel ist System-Kachel: nicht in der Web-cgroup", pid and not cg.endswith("/web"), cg)
    such = wait_until(lambda: abfragen("/api/search/repositories?q=rechner"), 10)
    check("Seite sucht über den Daemon beim Testserver (Suchwörter aus store.oeffnen)", such, steuer("abfragen")[-5:])
    time.sleep(1.0)
    screenshot("a5-1-suche")

    # --- Ganz GitHub: Webseite mit der Tastatur öffnen (8.12.) --------------------------------------------------------
    vorher = set(tiles())
    oeffnen(text="notiz")                              # Fokus im Suchfeld
    check("Seite sucht in ganz GitHub (ohne Topic)", wait_until(
        lambda: abfragen("/api/search/repositories?q=notiz+archived%3Afalse"), 10), steuer("abfragen")[-3:])
    time.sleep(1.0)
    screenshot("a5-1b-ganz-github")
    # Mitgeliefert (8.12.): Über den Treffern von GitHub steht die passende mitgelieferte App „Notizen“.
    # Öffnen (9.12., PLAN.md 3n): im Feld des Stores wie ein Link im selben Tab; Zurück holt ihn mit derselben Suche.
    # Suchfeld, „Repo-Adresse“, Notizen „Öffnen“
    such_vorher = len(abfragen("/api/search/"))
    s_feld = feld(store_kachel()["id"])
    tasten("-k", "Tab", "-k", "Tab", "-k", "Return")
    neu = wait_until(lambda: [dict(t, id=i) for i, t in tiles().items() if i not in vorher], 10) or []
    check("Mitgeliefert: „Öffnen“ auf „Notizen“ öffnet die eigene App (System-Kachel), ohne neue Suche bei GitHub",
          [t.get("art") for t in neu] == ["notizen"] and len(abfragen("/api/search/")) == such_vorher, neu)
    if not neu:
        return
    n_id = neu[0]["id"]
    check("  im Feld des Stores: Notizen ersetzt ihn (wie ein Link im selben Tab)", wait_until(
        lambda: store_kachel() is None, 5) and feld(n_id) == s_feld, tiles())
    check("  Notizen kann zurück (state: zurueck)", (tiles().get(n_id) or {}).get("zurueck") is True, tiles().get(n_id))
    time.sleep(1.5)
    screenshot("a5-1b2-notizen-im-feld-des-stores")
    # „←“ in der Kopfleiste der Notizen (seit 11.12., PLAN.md 3u; davor in der Leiste beim aktiven Fenster): an die
    # Oberkante zeigen, den Pfeil messen (hell: Notizen kann zurück), dann klicken
    hell = pfeil_messen(feld(n_id), "sys-notizen-" + n_id, kopf_knopf(feld(n_id), "zurueck") + (-800,))
    check("Kopfleiste der Notizen: „←“ hell", hell is not None and hell >= 60, hell)
    s2 = wait_until(store_kachel, 10)
    check("„←“ in der Kopfleiste: der Store kommt im selben Feld wieder, Notizen ist zu",
          s2 and feld(s2["id"]) == s_feld and wait_until(lambda: n_id not in tiles(), 5), tiles())
    check("  … mit seiner Suche („notiz“)", wait_until(
        lambda: "Store kommt wieder, mit seiner Suche" in journal_seit(start), 5))
    # „←“ bleibt stehen (seit 10.12. abends, PLAN.md 3t): Vor dem Store gibt es nichts, der Pfeil ist blass statt weg
    time.sleep(1.0)
    blass = pfeil_messen(feld(s2["id"]), "sys-store-" + s2["id"]) if s2 else None
    check("„←“ steht beim Store, aber blass (nichts davor); bei Notizen war er hell",
          s2 is not None and (tiles().get(s2["id"]) or {}).get("zurueck") is False and blass is not None
          and hell is not None and 10 <= blass <= 0.7 * hell, (hell, blass))
    time.sleep(1.5)
    screenshot("a5-1b3-store-wieder-da")

    # Webseite: im Feld des Stores; kachel.zurueck (wie Alt+←, die Maustaste Zurück oder Wischen) holt ihn wieder
    oeffnen(text="notiz")                              # Store vorn, Fokus im Suchfeld
    s_id = (store_kachel() or {}).get("id")
    vorher = set(tiles())
    # Suchfeld, „Repo-Adresse“, Notizen „Öffnen“, notiz-boese „Auf GitHub“, notiz-lib „Auf GitHub“, notizseite „Öffnen“
    tasten("-k", "Tab", "-k", "Tab", "-k", "Tab", "-k", "Tab", "-k", "Tab", "-k", "Return")
    neu = wait_until(lambda: [dict(t, id=i) for i, t in tiles().items() if i not in vorher], 10) or []
    check("„Öffnen“ auf der Karte einer Webseite: Web-Kachel mit der Adresse aus GitHub",
          [(t.get("art"), t.get("url")) for t in neu] == [("web", "https://notizen.web-test.invalid/start")], neu)
    if not neu:
        return
    w_id = neu[0]["id"]
    check("  im Feld des Stores, er ist zu", wait_until(lambda: store_kachel() is None, 5) and feld(w_id) == s_feld,
          tiles())
    time.sleep(1.0)
    screenshot("a5-1c-webseite-offen")
    cog_hoert(w_id)
    rc, out = ctl("befehl", "kachel.zurueck")
    s3 = wait_until(store_kachel, 10)
    check("kachel.zurueck: der Store kommt im selben Feld wieder, die Webseite ist zu", rc == 0 and s3 and s3["id"]
          != s_id and feld(s3["id"]) == s_feld and wait_until(lambda: w_id not in tiles(), 5), (out, tiles()))

    # Mit Shift: daneben, der Store bleibt
    oeffnen(text="notiz")
    pid = store_pid()
    vorher = set(tiles())
    tasten("-k", "Tab", "-k", "Tab", "-k", "Tab", "-k", "Tab", "-k", "Tab", "-M", "shift", "-k", "Return", "-m", "shift")
    neu = wait_until(lambda: [dict(t, id=i) for i, t in tiles().items() if i not in vorher], 10) or []
    check("Shift+Enter auf „Öffnen“: die Webseite kommt daneben",
          [(t.get("art"), t.get("url")) for t in neu] == [("web", "https://notizen.web-test.invalid/start")], neu)
    check("  die Store-Kachel bleibt offen", store_kachel() is not None and store_pid() == pid, store_kachel())
    time.sleep(1.0)
    screenshot("a5-1d-webseite-daneben")
    for t in neu:
        ctl("close", t["id"])

    # --- Repo direkt, ohne Topic, HTML in der Beschreibung --------------------------------------------------------
    st, _k, _b = http("GET", "/api/a5-xss-kontrolle")         # Gegenprobe: so eine Abfrage stünde im Journal
    ok, out = oeffnen(repo="a5-test/xss")
    check("Repo direkt: Seite holt die Details (store.details)", ok and wait_until(
        lambda: abfragen("/api/repos/a5-test/xss"), 10), out)
    time.sleep(1.0)
    screenshot("a5-2-unbekannte-quelle")
    j = journal_seit(start)
    check("Gegenprobe: Abfrage ohne Token steht im Journal", "a5-xss-kontrolle" in j, st)
    check("HTML in der Beschreibung bleibt Text (Bild /api/a5-xss-probe nie angefragt)", "a5-xss-probe" not in j)

    # --- Installieren mit der Tastatur -----------------------------------------------------------------------------
    check("Vorher nichts installiert", installiert() == [], installiert())
    oeffnen(repo="a3-test/rechner")                    # Seite zeigt die Karte, Fokus auf „Installieren“
    tasten("-k", "Return")                             # öffnet die Bestätigung
    time.sleep(1.0)
    screenshot("a5-3-bestaetigen")
    check("Bestätigung offen: noch nichts installiert", installiert() == [], installiert())
    tasten("-k", "Return")                             # Standard ist „Abbrechen“
    time.sleep(1.0)
    check("Enter in der Bestätigung bricht ab (Standard „Abbrechen“)", installiert() == [] and not abfragen(
        "/web/a3-test/rechner/"), installiert())
    tasten("-k", "Return")                             # Fokus wieder auf „Installieren“: Bestätigung erneut
    time.sleep(1.0)
    tasten("-k", "Tab", "-k", "Return")                # Tab zu „Installieren“ im Dialog, Enter
    check("Tab + Enter installiert genau das gezeigte Release", wait_until(
        lambda: installiert() == [(RECHNER, "1.0.0")], 20), installiert())
    check("Paket vom Testserver geladen", len(abfragen("/web/a3-test/rechner/releases/download/v1.0.0/")) == 1,
          abfragen("/web/"))
    time.sleep(1.5)
    screenshot("a5-4-installiert")
    tasten("-k", "Return")                             # Fokus auf „Öffnen“
    check("Enter auf „Öffnen“ startet die App in ihrer Kachel", gemeldet(RECHNER, "1.0.0"), kachel(RECHNER))
    check("  im Feld des Stores (er ist zu, Zurück holt ihn wieder)", wait_until(lambda: store_kachel() is None, 5),
          tiles())

    # --- Zentrale Suche ------------------------------------------------------------------------------------------------
    tok = suche_token()
    st, _k, body = http("GET", "/api/suche?q=notizblock", headers={"X-OneHumanity-Token": tok})
    v = json.loads(body).get("vorschlaege", []) if st == 200 else []
    store = [x for x in v if x.get("befehl") == "store.oeffnen"]
    check("Zentrale Suche: „Im App-Store suchen“ nach der Websuche",
          len(store) == 1 and store[0]["args"] == {"text": "notizblock"} and v[-2]["art"] == "web"
          and v[-1] is store[0], v[-3:])
    st, _k, body = http("POST", "/api/befehle/store.oeffnen", headers={
        "X-OneHumanity-Token": tok, "Content-Type": "application/json"}, body=json.dumps({"text": "notizblock"}).encode())
    check("Such-Seite darf store.oeffnen (eigenes Token)", st == 200, body[:200])
    check("… und die Store-Seite sucht danach", wait_until(
        lambda: abfragen("/api/search/repositories?q=notizblock"), 10), steuer("abfragen")[-3:])
    st, _k, _b = http("POST", "/api/befehle/store.suchen", headers={
        "X-OneHumanity-Token": tok, "Content-Type": "application/json"}, body=json.dumps({"text": "x"}).encode())
    check("Such-Seite darf selbst nicht suchen (403)", st == 403, st)

    # --- GitHub-Limit (danach sperrt der Daemon die Suche 2 Minuten; deshalb zuletzt) ------------------------------------
    oeffnen(text="limit")
    check("Suche „limit“ erreicht den Testserver (403 mit Wartezeit)", abfragen("/api/search/repositories?q=limit"))
    screenshot("a5-5-limit")
    info("Meldung mit Wartezeit: Screenshot a5-5-limit.png")

    # --- Reiter „Installiert“: Entfernen mit Bestätigung -----------------------------------------------------------
    oeffnen(text="rechner")                            # Fokus im Suchfeld (Limit läuft: Meldung statt Abfrage)
    tasten(*SHIFT_TAB)                                 # zurück zum Reiter „Installiert“
    tasten("-k", "Return")
    time.sleep(1.0)
    screenshot("a5-6-meine-apps")
    tasten("-k", "Tab", "-k", "Tab", "-k", "Return")   # „Öffnen“, „Entfernen“ -> Bestätigung
    time.sleep(1.0)
    screenshot("a5-7-entfernen")
    check("Bestätigung zum Entfernen offen: App noch da", installiert() == [(RECHNER, "1.0.0")], installiert())
    tasten("-k", "Tab", "-k", "Return")
    check("Entfernen über den Reiter „Installiert“", wait_until(lambda: installiert() == [], 15), installiert())
    check("Dateien und Daten der App gelöscht",
          not os.path.exists(os.path.join(STATE_DIR, "apps", RECHNER))
          and not os.path.exists(os.path.join(STATE_DIR, "app-daten", RECHNER)))
    check("Kachel der App geschlossen", wait_until(lambda: kachel(RECHNER) is None, 10), kachel(RECHNER))
    time.sleep(1.0)
    screenshot("a5-8-entfernt")


def main():
    print("A5 – Store-Kachel (Testserver statt GitHub, Port %d)" % PORT)
    stop_service()
    aufraeumen()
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
    finish()


if __name__ == "__main__":
    main()
