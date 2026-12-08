#!/usr/bin/env python3
"""A3 (App-Store): GitHub-Anbindung des Daemons, mit einem Testserver statt GitHub. Als root in der VM (Profil dev).

Der Daemon spricht über den Testschalter ONEHUMANITY_TESTSCHALTER_GITHUB (Drop-in, wirkt nur im Profil dev) mit
tests/vm/github_server.py. Geprüft wird über onectl, wie später die Store-Kachel über die API:
- store.suchen: ganz GitHub (nicht archiviert), die Apps (Topic) zuerst, die ersten fünf mit Release und Manifest
  geprüft, ein Repo ohne Topic als Projekt (ungeprüft); ohne Suchwörter nur die Apps. Ein Repo ohne Manifest ist
  nicht installierbar (Grund als Text); Script in der Beschreibung bleibt Text, Steuerzeichen fallen weg
- Webseiten (8.12.): homepage (nur https mit Namen) und GitHub Pages als Webseite, sonst Projekt; store.web_oeffnen
  öffnet nur gezeigte Treffer als Web-Kachel, ziel=github die Seite des Repos (beim Testserver /web/…)
- store.details: Repo ohne Topic = unbekannte Quelle; GitHub-Limit: 429 mit Wartezeit
- app.installieren nur mit der angezeigten Prüfsumme; falsche Prüfsumme und Weiterleitung auf einen fremden Host
  brechen ab und hinterlassen nichts; die installierte App läuft in ihrer Kachel
- Zwischenspeicher (10 Minuten); app.aktualisieren nach einem neuen Release: neue Version in derselben Kachel;
  zurück und wieder vor tauscht nur (kein zweiter Download)
"""
import json
import os
import shutil
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, STATE_DIR, check, ctl, finish, info, restart_service, screenshot, sh,  # noqa: E402
                 stop_service, tiles, wait_until)

PORT = 8097
TESTSERVER = "http://127.0.0.1:%d" % PORT
UNIT = "onehumanity-os-github-test"
DROPIN_DIR = "/etc/systemd/system/%s.service.d" % SERVICE
DROPIN = os.path.join(DROPIN_DIR, "a3-github.conf")
RECHNER = "a3-test-rechner"
TEST_APPS = ("a3-test-", "u7b-test-")      # Kennungen der Test-Apps (A3–A6, U7b)


def steuer(pfad):
    with urllib.request.urlopen(TESTSERVER + "/_steuer/" + pfad, timeout=5) as r:
        return json.loads(r.read())


def server_starten():
    sh(["systemctl", "stop", UNIT])
    sh(["systemctl", "reset-failed", UNIT])
    sh(["systemd-run", "--quiet", "--unit=" + UNIT, "-p", "DynamicUser=yes", "python3",
        "/usr/local/lib/onehumanity-os-tests/github_server.py", str(PORT)], check_rc=True)
    if not wait_until(lambda: steuer("abfragen") == [], 10):
        raise RuntimeError("Testserver auf %d startet nicht (Port belegt?)" % PORT)


def dropin(an):
    if an:
        os.makedirs(DROPIN_DIR, exist_ok=True)
        with open(DROPIN, "w") as f:
            f.write("[Service]\nEnvironment=ONEHUMANITY_TESTSCHALTER_GITHUB=%s\n" % TESTSERVER)
    elif os.path.exists(DROPIN):
        os.unlink(DROPIN)
    sh(["systemctl", "daemon-reload"], check_rc=True)


def aufraeumen():
    for n in ("apps", "app-daten", "laden"):
        shutil.rmtree(os.path.join(STATE_DIR, n), ignore_errors=True)
    for n in ("apps.json", "apps-ungueltig.json", "apps.json.tmp"):
        try:
            os.unlink(os.path.join(STATE_DIR, n))
        except FileNotFoundError:
            pass
    verlauf_ohne_testapps()


def verlauf_ohne_testapps():
    """Seit U7b schreibt jedes App-Update einen Eintrag "app" in den Verlauf (os-update.json). Die Einträge der
    Test-Apps wieder entfernen, damit Einstellungen › Updates und spätere Tests nur echte Einträge sehen. Nur bei
    angehaltenem Daemon aufrufen (wie aufraeumen)."""
    pfad = os.path.join(STATE_DIR, "os-update.json")
    try:
        with open(pfad, encoding="utf-8") as f:
            z = json.load(f)
    except (FileNotFoundError, ValueError):
        return
    v = z.get("verlauf") if isinstance(z, dict) else None
    if not isinstance(v, list):
        return
    rest = [e for e in v if not (isinstance(e, dict) and e.get("art") == "app"
                                 and str(e.get("name", "")).startswith(TEST_APPS))]
    if len(rest) == len(v):
        return
    z["verlauf"] = rest
    st = os.stat(STATE_DIR)
    tmp = pfad + ".test-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(z, f, ensure_ascii=False)
    os.chown(tmp, st.st_uid, st.st_gid)
    os.chmod(tmp, 0o600)
    os.replace(tmp, pfad)


def befehl(name, *werte):
    """(ok, Ergebnis) oder (False, Fehlerobjekt mit code, message, …)."""
    rc, out = ctl("befehl", name, *werte)
    if rc == 0 and isinstance(out, dict) and "ergebnis" in out:
        return True, out["ergebnis"]
    return False, (out.get("error", out) if isinstance(out, dict) else out)


def kachel(app):
    return next((dict(t, id=i) for i, t in tiles().items() if t.get("app") == app), None)


def gemeldet(app, version):
    """Wartet, bis die App ihre Seite ok.html?version=… erreicht (läuft aus dem Paket)."""
    def f():
        t = kachel(app)
        u = t and t.get("current_url")
        return u if u and u.startswith("oneapp://%s/ok.html?version=%s" % (app, version)) else None
    return wait_until(f, 30)


def pid_von(app):
    _rc, out, _e = sh(["pgrep", "-u", "one", "-f", "^cog -P wl (--[^ ]+ )*--dir-handler=oneapp:.*/apps/%s/" % app])
    pids = [int(p) for p in out.split()]
    return pids[0] if len(pids) == 1 else None


def dir_handler(pid):
    with open("/proc/%d/cmdline" % pid, "rb") as f:
        return [a.decode() for a in f.read().split(b"\0") if a.startswith(b"--dir-handler=")]


def downloads(repo):
    return len([p for p in steuer("abfragen") if p.startswith("/web/%s/releases/download/" % repo)])


def angezeigt(d):
    """Die angezeigte Prüfsumme aus store.details (fehlt sie, eine, die nie passt)."""
    return ((d.get("release") or {}).get("paket") or {}).get("sha256") or "0" * 64 if isinstance(d, dict) else "0" * 64


def laden_leer():
    d = os.path.join(STATE_DIR, "laden")
    return os.path.isdir(d) and os.listdir(d) == []


def neue_kacheln(vorher):
    return {i: t for i, t in tiles().items() if i not in vorher}


def webseiten():
    """Webseiten und Projekte aus ganz GitHub: als Web-Kachel nur, was die Suche gezeigt hat."""
    ok, r = befehl("store.suchen", "notiz")
    w = {t["repo"]: (t["art"], t["webseite"]) for t in r.get("treffer", [])} if ok else {}
    check("Webseite aus homepage (https) und aus GitHub Pages; ohne beides oder homepage mit IP-Adresse: Projekt",
          w == {"web-test/notizseite": ("web", "https://notizen.web-test.invalid/start"),
                "web-test/pages-notiz": ("web", "https://web-test.github.io/pages-notiz/"),
                "web-test/notiz-lib": ("projekt", None), "web-test/notiz-boese": ("projekt", None)},
          r if not ok else w)
    check("Webseiten und Projekte: keine Release- oder Manifest-Abfrage",
          not [p for p in steuer("abfragen") if "/web-test/" in p and not p.startswith("/api/search/")])
    vorher = set(tiles())
    ok, r = befehl("store.web_oeffnen", "web-test/notizseite")
    neu = neue_kacheln(vorher)
    check("store.web_oeffnen: die gezeigte Webseite als Web-Kachel", ok and [(t.get("art"), t.get("url")) for t in
          neu.values()] == [("web", "https://notizen.web-test.invalid/start")], (r, neu))
    for tid in neu:
        ctl("close", tid)
    vorher = set(tiles())
    ok, r = befehl("store.web_oeffnen", "web-test/notiz-lib", "ziel=github")
    neu = neue_kacheln(vorher)
    check("ziel=github: die Seite des Repos (Testserver /web/…)", ok and [t.get("url") for t in neu.values()]
          == [TESTSERVER + "/web/web-test/notiz-lib"], (r, neu))
    for tid in neu:
        ctl("close", tid)
    vorher = set(tiles())
    ok1, r1 = befehl("store.web_oeffnen", "web-test/notiz-boese")
    ok2, r2 = befehl("store.web_oeffnen", "web-test/nie-gezeigt")
    ok3, r3 = befehl("store.web_oeffnen", "web-test/notizseite", "ziel=https://example.org/")
    check("Keine Webseite (homepage mit IP), nie gezeigt, fremdes Ziel: abgelehnt, keine Kachel",
          not ok1 and r1.get("code") == "not_shown" and not ok2 and r2.get("code") == "not_shown"
          and not ok3 and r3.get("code") == "bad_params" and neue_kacheln(vorher) == {}, (r1, r2, r3))


def pruefen():
    _rc, journal, _e = sh(["journalctl", "-u", SERVICE, "-n", "300", "--no-pager"])
    check("Daemon meldet den Testserver (Testschalter, Profil dev)",
          "Testserver %s statt GitHub" % TESTSERVER in journal)

    # --- Suchen (ganz GitHub, 8.12.) ---------------------------------------------------------------------------
    ok, r = befehl("store.suchen", "A3")
    liste = [t["repo"] for t in r.get("treffer", [])] if ok else []
    treffer = {t["repo"]: t for t in r.get("treffer", [])} if ok else {}
    apps = ["a3-test/beschreibung", "a3-test/falsche-summe", "a3-test/fremder-host", "a3-test/ohne-manifest",
            "a3-test/rechner"]
    check("store.suchen: ganz GitHub, die Apps (Topic) zuerst", liste == apps + ["fremd/ohne-topic"],
          r if not ok else liste)
    fremd = treffer.get("fremd/ohne-topic", {})
    check("Suche: die fünf Apps geprüft, das Repo ohne Topic nicht (Projekt)", ok and r["geprueft"] == 5
          and [treffer[x]["art"] for x in apps] == ["app"] * 5 and fremd.get("art") == "projekt"
          and fremd.get("installierbar") is None, ok and (r["geprueft"], fremd))
    abfragen = steuer("abfragen")
    check("Suche fragt die API ohne Topic, nur nicht archivierte Repos",
          any(p.startswith("/api/search/repositories?q=a3+archived%3Afalse") for p in abfragen), abfragen[:2])
    check("Das Repo ohne Topic: keine Release-Abfrage", not [p for p in abfragen if "/fremd/ohne-topic" in p],
          [p for p in abfragen if "/fremd/" in p])
    ok, r2 = befehl("store.suchen")
    check("Ohne Suchwörter: nur die Apps (Topic)", ok and [t["repo"] for t in r2["treffer"]] == apps
          and any(p.startswith("/api/search/repositories?q=topic%3Aonehumanity-app") for p in steuer("abfragen")),
          r2 if not ok else [t["repo"] for t in r2["treffer"]])
    t = treffer.get("a3-test/rechner", {})
    check("Rechner installierbar (Release, Prüfsumme, Manifest)", t.get("installierbar") is True
          and t["release"]["tag"] == "v1.0.0" and len(t["release"]["paket"]["sha256"]) == 64, t)
    t = treffer.get("a3-test/ohne-manifest", {})
    check("Repo ohne Manifest: nicht installierbar, Grund als Text",
          t.get("installierbar") is False and "Kein onehumanity.json" in (t.get("grund") or ""), t.get("grund"))
    b = treffer.get("a3-test/beschreibung", {}).get("beschreibung") or ""
    check("Script in der Beschreibung bleibt Text, Steuerzeichen fallen weg",
          b.startswith('<script>alert("a3")</script><b>fett</b>') and chr(0x202E) not in b, b)
    info("Beschreibung (Text): %s" % b)

    ok, d = befehl("store.details", "https://github.com/fremd/ohne-topic")
    check("Repo ohne Topic: unbekannte Quelle (bekannt: false), trotzdem installierbar",
          ok and d["bekannt"] is False and d["installierbar"] is True, d)
    webseiten()
    ok, r = befehl("store.suchen", "limit")
    check("GitHub-Limit: 429 mit Wartezeit", not ok and r.get("code") == "rate_limited"
          and 100 <= r.get("warten", 0) <= 121, r)
    info("Meldung: %s" % r.get("message"))

    # --- Installieren: nur Angezeigtes, nichts Halbes --------------------------------------------------------
    ok, r = befehl("app.installieren", "a3-test/rechner", "v1.0.0", "0" * 64)
    check("Andere Prüfsumme als angezeigt: abgelehnt", not ok and r.get("code") == "changed", r)
    ok, d = befehl("store.details", "a3-test/falsche-summe")
    ok, r = befehl("app.installieren", "a3-test/falsche-summe", "v1.0.0", angezeigt(d))
    check("Falsche Prüfsumme (digest passt nicht zum Paket): Abbruch", not ok and r.get("code") == "bad_package"
          and "Prüfsumme stimmt nicht" in r.get("message", ""), r)
    ok, d = befehl("store.details", "a3-test/fremder-host")
    ok, r = befehl("app.installieren", "a3-test/fremder-host", "v1.0.0", angezeigt(d))
    check("Weiterleitung auf einen fremden Host: Abbruch vor der Verbindung", not ok and r.get("code") == "github_error"
          and "nicht erlaubtem Host 127.0.0.1:8096" in r.get("message", ""), r)
    rc, liste = ctl("apps")
    check("Danach nichts installiert, Download-Ordner leer", rc == 0 and liste["apps"] == [] and laden_leer()
          and not os.path.exists(os.path.join(STATE_DIR, "apps", "a3-test-falsche-summe")), liste)

    ok, r = befehl("app.installieren", "a3-test/rechner", "v1.0.0", angezeigt(treffer.get("a3-test/rechner")))
    check("app.installieren a3-test/rechner v1.0.0", ok and (r["name"], r["version"]) == (RECHNER, "1.0.0"), r)
    rc, liste = ctl("apps")
    check("onectl apps: Rechner aus a3-test/rechner, Download-Ordner leer", rc == 0 and laden_leer() and
          [(a["name"], a["repo"], a["tag"]) for a in liste["apps"]] == [(RECHNER, "a3-test/rechner", "v1.0.0")], liste)
    befehl("app.oeffnen", RECHNER)
    check("Die App aus dem Paket läuft in ihrer Kachel (oneapp://%s)" % RECHNER, gemeldet(RECHNER, "1.0.0"),
          kachel(RECHNER))
    screenshot("a3-1-app-aus-dem-store")

    # --- Neues Release: Zwischenspeicher, Aktualisieren, Tauschen ---------------------------------------------
    steuer("neu?repo=a3-test/rechner&version=1.1.0")
    ok, d = befehl("store.details", "a3-test/rechner")
    check("Zwischengespeichert (10 Minuten): Details zeigen noch v1.0.0", ok and d["release"]["tag"] == "v1.0.0",
          d.get("release") if ok else d)
    ok, r = befehl("app.aktualisieren", RECHNER)
    check("Ohne angezeigtes neues Release: schon aktuell", not ok and r.get("code") == "up_to_date", r)
    restart_service(keep_state=True)                       # Zwischenspeicher leer (liegt nur im Speicher)
    gemeldet(RECHNER, "1.0.0")
    ok, d = befehl("store.details", "a3-test/rechner")
    check("Nach dem Neustart: Release v1.1.0, installiert 1.0.0", ok and d["release"]["tag"] == "v1.1.0"
          and d["installiert"] == {"version": "1.0.0", "tag": "v1.0.0"}, d)
    tid = (kachel(RECHNER) or {}).get("id")
    ok, r = befehl("app.aktualisieren", RECHNER)
    check("app.aktualisieren: 1.1.0, vorher 1.0.0, offene Kachel neu gestartet",
          ok and (r["version"], r["vorher"], r["neu_gestartet"]) == ("1.1.0", "1.0.0", 1), r)
    check("Neue Version läuft in derselben Kachel", gemeldet(RECHNER, "1.1.0") and kachel(RECHNER)["id"] == tid,
          kachel(RECHNER))
    pid = pid_von(RECHNER)
    check("Prozess auf dem Ordner von 1.1.0", pid and dir_handler(pid) == [
        "--dir-handler=oneapp:%s/apps/%s/1.1.0" % (STATE_DIR, RECHNER)], pid and dir_handler(pid))
    n = downloads("a3-test/rechner")
    befehl("app.zuruecksetzen", RECHNER)
    check("Zurückgesetzt: 1.0.0 läuft", gemeldet(RECHNER, "1.0.0"), kachel(RECHNER))
    ok, r = befehl("app.aktualisieren", RECHNER)
    check("Wieder vor: nur getauscht, kein zweiter Download", ok and r.get("getauscht") is True
          and r["version"] == "1.1.0" and downloads("a3-test/rechner") == n, (r, n, downloads("a3-test/rechner")))
    check("Danach läuft wieder 1.1.0", gemeldet(RECHNER, "1.1.0"), kachel(RECHNER))
    ok, r = befehl("app.entfernen", RECHNER)
    check("app.entfernen", ok and r["entfernt"] == RECHNER, r)


def main():
    print("A3 – GitHub-Anbindung (Testserver statt GitHub)")
    stop_service()
    aufraeumen()
    server_starten()
    dropin(True)
    try:
        restart_service()
        pruefen()
    finally:
        dropin(False)
        sh(["systemctl", "stop", UNIT])
        stop_service()
        aufraeumen()
    finish()


if __name__ == "__main__":
    main()
