#!/usr/bin/env python3
"""A2 (App-Store): installierte Apps als Kacheln. Als root in der VM (Profil dev), ohne GitHub.

Zwei Test-Apps installiert der Test mit dem Code des Daemons (meine_apps.installieren, als Benutzer one bei
angehaltenem Dienst). Ihre Seiten prüfen sich selbst und melden das Ergebnis über ihre Adresse
(oneapp://<kennung>/ergebnis.html?…); der Daemon führt sie als current_url der Kachel. Geprüft wird:
- eigener Origin oneapp://<kennung>, sicherer Kontext; UTF-8 durch das BOM (trotz <meta charset=windows-1252>)
- CSP aus dem Manifest: erlaubte Domain nicht blockiert, fremde Domain und die Daemon-API blockiert, kein
  Inline-Script, kein eval; fetch() im eigenen Paket geht; der Kommentar-Trick vor dem Doctype bringt kein Script
  durch
- WebAssembly nur mit "wasm": true: ohne gibt es im Prozess kein WebAssembly-Objekt (JSC_useWasm=false; die CSP
  ohne 'wasm-unsafe-eval' allein setzt WebKit 2.48 nicht durch)
- Inhaltsfilter (cog --content-filter): Die Seite einer App navigiert nicht zu einer fremden Website und nicht zur
  Daemon-API (die CSP hält das nicht auf), zu einer Domain aus ihrem Manifest schon; der Daemon behält die Adresse
  der App. Die Kopfleiste (cog ab +onehumanity18) zeigt dann die Domain, nicht den Namen der App; bleibt die Seite
  der App, ihren Namen
- getrennte Daten: B sieht den localStorage von A nicht; A behält seine Daten nach dem Schließen (Datenordner
  app-daten/<kennung> auf der Platte); unter der Kennung von B im Prozess von A ist nichts von B zu sehen, und
  der Daemon übernimmt diese fremde Adresse nicht
- Prozess: Web-cgroup (Netzsperre), --dir-handler auf den Ordner der Version, XDG_DATA_HOME = Datenordner
- app.zuruecksetzen startet am selben Platz mit der vorherigen Version (Daten bleiben); nach einem Neustart des
  Dienstes ist die App-Kachel wieder da
- app.entfernen schließt die Kachel und löscht Dateien und Daten; kachel.oeffnen nimmt oneapp: nie an
- Suche: installierte Apps im Raster, Symbol über die API (Screenshot)
"""
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import zipfile
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (RT, STATE_DIR, check, cog_nr, ctl, finish, http, info, restart_service, screenshot, sh,  # noqa: E402
                 state, stop_service, suche_token, tiles, wait_until, wayland_display)

PAKETE = "/var/tmp/a2-pakete"
A, B = "a2-test-app-a", "a2-test-app-b"
# Drei Apps, deren Startseite sofort die ganze Seite woandershin schickt (je App ein Ziel; die Seite ist danach weg):
# (Kennung, Ziel, vom Inhaltsfilter gesperrt). Die Nummer macht die Zeilen im Log der Kachel eindeutig.
NR = str(int(time.time()))
WEG = (("a2-test-app-c", "https://fremd.example/a2-weg?daten=" + NR, True),
       ("a2-test-app-d", "https://erlaubt.example/a2-weg?nr=" + NR, False),
       ("a2-test-app-e", "http://127.0.0.1:7777/api/state?nr=" + NR, True))
WEG_DOMAINS = ["erlaubt.example", "cdn-1.erlaubt.example", "xn--mnchen-3ya.example"]
WEG_HTML = ('<!DOCTYPE html>\n<html lang="de"><head><meta charset="utf-8"><title>Weg</title>\n'
            '<script src="weg.js"></script></head><body><p>weg</p></body></html>\n')
INSTALL = ("import sys; sys.path.insert(0, '/usr/local/lib/onehumanity-os/aktuell'); "
           "from onehumanity_os.meine_apps import InstallierteApps; "
           "print(InstallierteApps(sys.argv[1]).installieren(*sys.argv[2:6]))")

INDEX = ('<!DOCTYPE html>\n<html lang="de"><head><meta charset="windows-1252"><title>A2</title>\n'
         '<script>window.inline = 1;</script>\n<script src="test.js"></script>\n'
         '</head><body><p>\u00e4</p></body></html>\n')
# B: Kommentar-Trick vor dem Doctype. "<!-->" ist ein vollständiger Kommentar, das Script danach echtes Markup;
# es darf trotzdem nicht laufen (die CSP steht davor, ganz am Anfang).
TRICK = '<!--><script>window.trick = 1;</script>-->'
TEST_JS = r'''"use strict";
(async function () {
  const KENNUNG = "%(kennung)s", VERSION = "%(version)s";
  const blockiert = [];
  document.addEventListener("securitypolicyviolation", (e) => {
    blockiert.push(e.violatedDirective.split(" ")[0] + "=" + (e.blockedURI || ""));
  });
  // Läuft im <head>: erst auf das ganze Dokument warten, sonst gibt es <p> noch nicht.
  if (document.readyState === "loading") {
    await new Promise((ok) => document.addEventListener("DOMContentLoaded", ok, { once: true }));
  }
  const p = document.querySelector("p");
  const r = { kennung: KENNUNG, version: VERSION, origin: location.origin, host: location.host,
              sicher: String(window.isSecureContext), zeichensatz: document.characterSet,
              umlaut: String(!!p && p.textContent === "\u00e4"), inline: typeof window.inline,
              trick: typeof window.trick };
  try { r.vorher = localStorage.getItem("wert") || ""; localStorage.setItem("wert", KENNUNG); r.speicher = "ok"; }
  catch (e) { r.speicher = "fehler:" + e.name; }
  try { eval("1"); r.eval = "lief"; } catch (e) { r.eval = "blockiert"; }
  try { new Function("return 1")(); r.funktion = "lief"; } catch (e) { r.funktion = "blockiert"; }
  try { const d = await (await fetch("daten.json", { cache: "no-store" })).json(); r.eigen = d.ok === 1 ? "ok" : "falsch"; }
  catch (e) { r.eigen = "fehler:" + e.name; }
  async function versuch(url) {
    try { await fetch(url, { cache: "no-store" }); return "erreicht"; } catch (e) { return "fehler"; }
  }
  r.erlaubt = await versuch("https://erlaubt.example/a2");
  r.fremd = await versuch("https://fremd.example/a2");
  r.api = await versuch("http://127.0.0.1:7777/api/state");
  r.wasmobjekt = typeof WebAssembly;
  try { await WebAssembly.compile(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0])); r.wasm = "ok"; }
  catch (e) { r.wasm = "blockiert"; }
  await new Promise((ok) => setTimeout(ok, 400));      // Verstöße werden asynchron gemeldet
  r.blockiert = blockiert.join(" ");
  location.href = "ergebnis.html?" + new URLSearchParams(r).toString();
})();
'''
ERGEBNIS = ('<!DOCTYPE html>\n<html lang="de"><head><meta charset="utf-8"><title>Ergebnis</title>\n'
            '<script src="ergebnis.js"></script></head><body><h1>Ergebnis</h1><pre id="r"></pre></body></html>\n')
ERGEBNIS_JS = r'''"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const z = [];
  new URLSearchParams(location.search).forEach((v, k) => z.push(k + ": " + v));
  document.getElementById("r").textContent = location.origin + "\n" + z.join("\n");
});
// App A versucht einmal je Start, unter der Kennung von B zu laufen (eigener Prozess, eigener Datenordner).
if (location.host === "%(a)s" && !sessionStorage.getItem("gespooft")) {
  sessionStorage.setItem("gespooft", "1");
  setTimeout(() => { location.href = "oneapp://%(b)s/index.html"; }, 600);
}
'''
SYMBOL = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">'
          '<rect width="40" height="40" rx="9" fill="%s"/><circle cx="20" cy="20" r="10" fill="#fff"/></svg>')


def paket(kennung, version, wasm, farbe, trick=False, weg=None):
    m = {"name": "Test %s" % kennung[-1].upper(), "symbol": "symbol.svg", "version": version,
         "domains": WEG_DOMAINS if weg else ["erlaubt.example"], "wasm": wasm}
    dateien = {"onehumanity.json": json.dumps(m), "index.html": WEG_HTML, "symbol.svg": SYMBOL % farbe,
               "weg.js": '"use strict";\nlocation.href = %s;\n' % json.dumps(weg)} if weg else {
        "onehumanity.json": json.dumps(m),
        "index.html": (TRICK if trick else "") + INDEX,
        "test.js": TEST_JS % {"kennung": kennung, "version": version},
        "ergebnis.html": ERGEBNIS,
        "ergebnis.js": ERGEBNIS_JS % {"a": A, "b": B},
        "daten.json": '{"ok": 1}',
        "symbol.svg": SYMBOL % farbe,
    }
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in dateien.items():
            zf.writestr(name, text.encode("utf-8"))
    pfad = os.path.join(PAKETE, "%s-%s.zip" % (kennung, version))
    with open(pfad, "wb") as f:
        f.write(puffer.getvalue())
    os.chmod(pfad, 0o644)
    return pfad, hashlib.sha256(puffer.getvalue()).hexdigest()


def installieren(kennung, version, wasm=False, farbe="#0a84ff", trick=False, weg=None):
    pfad, sha = paket(kennung, version, wasm, farbe, trick, weg)
    repo = "a2-test/" + kennung[len("a2-test-"):]
    rc, out, err = sh(["python3", "-I", "-c", INSTALL, STATE_DIR, pfad, repo, "v" + version, sha], user="one")
    return rc == 0, (out + err).strip()[-300:]


def aufraeumen():
    for n in ("apps", "app-daten"):
        shutil.rmtree(os.path.join(STATE_DIR, n), ignore_errors=True)
    for n in ("apps.json", "apps-ungueltig.json", "apps.json.tmp"):
        try:
            os.unlink(os.path.join(STATE_DIR, n))
        except FileNotFoundError:
            pass


def kachel(app):
    return next((dict(t, id=i) for i, t in tiles().items() if t.get("app") == app), None)


def ergebnis(app, version=None, alt=None):
    """Wartet, bis die App-Kachel ihre Ergebnis-Seite meldet; gibt die Werte als dict zurück."""
    def f():
        t = kachel(app)
        u = t and t["current_url"]
        if not u or not u.startswith("oneapp://%s/ergebnis.html?" % app) or u == alt:
            return None
        r = {k: v[0] for k, v in parse_qs(urlsplit(u).query, keep_blank_values=True).items()}
        return dict(r, _url=u) if version is None or r.get("version") == version else None
    return wait_until(f, 30)


def pid_von(app):
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog -P wl (--[^ ]+ )*--dir-handler=oneapp:.*/apps/%s/" % app])
    pids = [int(p) for p in out.split()]
    return pids[0] if len(pids) == 1 else None


def prozess(pid):
    with open("/proc/%d/cmdline" % pid, "rb") as f:
        args = [a.decode() for a in f.read().split(b"\0") if a]
    with open("/proc/%d/environ" % pid, "rb") as f:
        env = dict(a.decode().split("=", 1) for a in f.read().split(b"\0") if b"=" in a)
    with open("/proc/%d/cgroup" % pid) as f:
        cg = f.read().strip()
    return args, env, cg


def csp_pruefen(name, r, wasm):
    check("%s: eigener Origin oneapp://%s" % (name, r["kennung"]), r.get("origin") == "oneapp://" + r["kennung"],
          r.get("origin"))
    check("%s: sicherer Kontext" % name, r.get("sicher") == "true", r.get("sicher"))
    check("%s: UTF-8 durch das BOM (trotz charset=windows-1252)" % name,
          r.get("zeichensatz") == "UTF-8" and r.get("umlaut") == "true", (r.get("zeichensatz"), r.get("umlaut")))
    check("%s: Script aus dem Paket läuft ('self' passt zu oneapp:)" % name, r.get("speicher") == "ok", r)
    check("%s: kein Inline-Script" % name, r.get("inline") == "undefined", r.get("inline"))
    check("%s: kein eval, kein new Function" % name, (r.get("eval"), r.get("funktion")) == ("blockiert", "blockiert"),
          (r.get("eval"), r.get("funktion")))
    check("%s: fetch() im eigenen Paket" % name, r.get("eigen") == "ok", r.get("eigen"))
    bl = r.get("blockiert", "")
    check("%s: fremde Domain von der CSP blockiert" % name, "fremd.example" in bl and r.get("fremd") == "fehler", bl)
    check("%s: Daemon-API von der CSP blockiert" % name, "127.0.0.1" in bl and r.get("api") == "fehler", bl)
    check("%s: erlaubte Domain nicht blockiert (Netzfehler ist hier egal)" % name, "erlaubt.example" not in bl, bl)
    if wasm:
        check("%s: WebAssembly erlaubt (wasm: true)" % name, r.get("wasm") == "ok", r.get("wasm"))
    else:
        # Die CSP ohne 'wasm-unsafe-eval' hält WebKit 2.48 nicht auf; deshalb ist WebAssembly im Prozess aus.
        check("%s: WebAssembly aus (ohne wasm: kein WebAssembly-Objekt)" % name,
              (r.get("wasmobjekt"), r.get("wasm")) == ("undefined", "blockiert"), (r.get("wasmobjekt"), r.get("wasm")))


def main():
    print("A2 – App-Kacheln (zwei lokale Test-Apps)")
    stop_service()
    aufraeumen()
    shutil.rmtree(PAKETE, ignore_errors=True)
    os.makedirs(PAKETE)
    os.chmod(PAKETE, 0o755)
    for args in ((A, "1.0.0", True, "#0a84ff"), (B, "1.0.0", False, "#30d158", True),
                 (B, "1.1.0", False, "#ff9f0a", True)):
        good, out = installieren(*args)
        check("Installiert (als one, Code des Daemons): %s %s" % (args[0], args[1]), good, out)
    for app, ziel, _gesperrt in WEG:
        good, out = installieren(app, "1.0.0", farbe="#bf5af2", weg=ziel)
        check("Installiert: %s (schickt die Seite beim Start nach %s)" % (app, ziel.split("?")[0]), good, out)
    restart_service()

    rc, liste = ctl("apps")
    check("onectl apps: alle Apps, B mit vorheriger Version",
          rc == 0 and [(a["name"], a["version"], a["vorher"]) for a in liste["apps"]]
          == [(A, "1.0.0", None), (B, "1.1.0", "1.0.0")] + [(w[0], "1.0.0", None) for w in WEG]
          and liste["fehler"] is None, liste)

    # --- App A -------------------------------------------------------------------------------------------
    rc, r = ctl("befehl", "app.oeffnen", A)
    ra = ergebnis(A)
    check("A öffnet und meldet ihr Ergebnis", ra, kachel(A))
    ra = ra or {}
    info("A: %s" % json.dumps({k: v for k, v in ra.items() if k != "_url"}, ensure_ascii=False))
    csp_pruefen("A", ra, wasm=True)
    check("A: localStorage am Anfang leer", ra.get("vorher") == "", ra.get("vorher"))
    pid = pid_von(A)
    check("A: ein cog-Prozess mit --dir-handler", pid, pid)
    if pid:
        args, env, cg = prozess(pid)
        check("A: --dir-handler zeigt auf den Ordner der Version",
              "--dir-handler=oneapp:%s/apps/%s/1.0.0" % (STATE_DIR, A) in args, args)
        check("A: XDG_DATA_HOME = eigener Datenordner auf der Platte",
              env.get("XDG_DATA_HOME") == "%s/app-daten/%s" % (STATE_DIR, A), env.get("XDG_DATA_HOME"))
        check("A: in einer eigenen cgroup unter web (Netzsperre wie jede Web-Kachel)", "/web/tile-" in cg, cg)
        check("A: WebAssembly nicht abgeschaltet (wasm: true)", "JSC_useWasm" not in env, env.get("JSC_useWasm"))
    time.sleep(2.5)                                    # A versucht inzwischen, unter der Kennung von B zu laufen
    screenshot("a2-1-app-a")
    t = kachel(A)
    check("Daemon übernimmt die Adresse einer fremden Kennung nicht",
          t and t["current_url"] == ra.get("_url"), t and t["current_url"])
    spoof_pruefen(t)

    # --- App B: eigene Daten, kein Kommentar-Trick ------------------------------------------------------
    rc, r = ctl("befehl", "app.oeffnen", B)
    rb = ergebnis(B, "1.1.0") or {}
    check("B öffnet (Version 1.1.0)", rb, kachel(B))
    csp_pruefen("B", rb, wasm=False)
    pid_b = pid_von(B)
    check("B: Prozess mit JSC_useWasm=false", pid_b and prozess(pid_b)[1].get("JSC_useWasm") == "false", pid_b)
    check("B: Kommentar-Trick vor dem Doctype bringt kein Script durch", rb.get("trick") == "undefined",
          rb.get("trick"))
    check("B sieht den localStorage von A nicht", rb.get("vorher") == "", rb.get("vorher"))
    rc, r2 = ctl("befehl", "app.oeffnen", B)
    check("Zweites Öffnen holt die offene Kachel nach vorn",
          rc == 0 and r2["ergebnis"].get("schon_offen") and len([1 for x in tiles().values() if x.get("app") == B]) == 1,
          r2)

    # --- A schließen und neu öffnen: Daten bleiben ---------------------------------------------------------
    ctl("befehl", "kachel.zeigen", "id=" + kachel(A)["id"])
    ctl("befehl", "kachel.schliessen")
    check("A geschlossen", wait_until(lambda: kachel(A) is None and pid_von(A) is None, 15), kachel(A))
    daten = os.path.join(STATE_DIR, "app-daten", A)
    dateien = [os.path.relpath(os.path.join(w, n), daten) for w, _d, ns in os.walk(daten) for n in ns]
    check("Daten von A liegen im Datenordner auf der Platte", dateien, dateien)
    info("Datenordner von A: %s" % ", ".join(sorted(dateien)[:8]))
    ctl("befehl", "app.oeffnen", A)
    ra2 = ergebnis(A) or {}
    check("A sieht nach dem Schließen ihre Daten wieder", ra2.get("vorher") == A, ra2.get("vorher"))
    time.sleep(2.5)
    spoof_pruefen(kachel(A), zweiter=True)

    # --- Zurücksetzen: am selben Platz, vorherige Version, Daten bleiben ----------------------------------
    tb = kachel(B)
    alt_pid = pid_von(B)
    rc, r = ctl("befehl", "app.zuruecksetzen", B)
    check("app.zuruecksetzen", rc == 0 and r["ergebnis"]["version"] == "1.0.0" and r["ergebnis"]["neu_gestartet"] == 1,
          r)
    rb2 = ergebnis(B, "1.0.0", alt=tb["current_url"]) or {}
    check("B läuft jetzt mit 1.0.0 in derselben Kachel", rb2 and kachel(B)["id"] == tb["id"], (rb2, kachel(B)))
    check("B behält seine Daten über die Versionen", rb2.get("vorher") == B, rb2.get("vorher"))
    neu_pid = pid_von(B)
    check("B: neuer Prozess auf dem Ordner von 1.0.0", neu_pid and neu_pid != alt_pid and
          "--dir-handler=oneapp:%s/apps/%s/1.0.0" % (STATE_DIR, B) in prozess(neu_pid)[0], neu_pid)

    # --- Inhaltsfilter: aus der App heraus nur zu den Domains aus dem Manifest -------------------------------
    navigation_pruefen()

    # --- Suche: installierte Apps im Raster ----------------------------------------------------------------
    tok = suche_token()
    st, _h, body = http("GET", "/api/suche?q=", headers={"X-OneHumanity-Token": tok})
    raster = [a["name"] for a in json.loads(body).get("apps", [])] if st == 200 else []
    check("Suche: installierte Apps im App-Raster", A in raster and B in raster, raster)
    st, h, body = http("GET", "/api/apps/%s/symbol" % B, headers={"X-OneHumanity-Token": tok})
    check("Suche: Symbol über die API (SVG, nosniff)", st == 200 and h.get("Content-Type") == "image/svg+xml"
          and h.get("X-Content-Type-Options") == "nosniff" and body.startswith(b"<svg"), (st, h.get("Content-Type")))
    st, _h, _b = http("GET", "/api/apps", headers={"X-OneHumanity-Token": tok})
    check("Suche darf die App-Liste nicht lesen (Rolle)", st == 403, st)
    ctl("befehl", "suche.oeffnen")
    wait_until(lambda: state().get("suche_offen"), 5)
    time.sleep(2)
    screenshot("a2-2-suche-mit-apps")
    ctl("befehl", "suche.schliessen")

    # --- kachel.oeffnen nimmt oneapp: nie an -------------------------------------------------------------------
    rc, r = ctl("befehl", "kachel.oeffnen", "oneapp://%s/index.html" % B)
    check("kachel.oeffnen lehnt oneapp: ab", rc != 0 and "Schema nicht erlaubt" in json.dumps(r, ensure_ascii=False), r)

    # --- Neustart: App-Kachel kommt wieder (zuletzt.json) ------------------------------------------------------
    restart_service(keep_state=True)
    rb3 = ergebnis(B, "1.0.0") or {}
    check("Nach dem Neustart des Dienstes ist die App-Kachel wieder da", rb3 and kachel(B), tiles())

    # --- Entfernen -------------------------------------------------------------------------------------------
    rc, r = ctl("befehl", "app.entfernen", A)
    check("app.entfernen", rc == 0 and r["ergebnis"]["entfernt"] == A, r)
    check("Kachel von A geschlossen", wait_until(lambda: kachel(A) is None and pid_von(A) is None, 15), kachel(A))
    check("Dateien und Daten von A gelöscht", not os.path.exists(os.path.join(STATE_DIR, "apps", A))
          and not os.path.exists(os.path.join(STATE_DIR, "app-daten", A)))
    rc, liste = ctl("apps")
    check("onectl apps: nur noch B", [a["name"] for a in liste["apps"]] == [B], liste)
    rc, r = ctl("befehl", "app.oeffnen", A)
    check("Entfernte App lässt sich nicht mehr öffnen", rc != 0, r)

    ctl("befehl", "app.entfernen", B)
    stop_service()
    aufraeumen()
    shutil.rmtree(PAKETE, ignore_errors=True)
    finish()


def navigation_pruefen():
    """Je App ein Versuch, die ganze Seite woandershin zu schicken; cog meldet den Ladefehler im Log der Kachel.
    Ohne Inhaltsfilter lädt cog dort jede Website (in der VM geprüft) – die CSP hält das nicht auf."""
    for app, ziel, gesperrt in WEG:
        ctl("befehl", "app.oeffnen", app)
        zeile = wait_until(lambda: ladefehler(app, ziel), 20)
        info("%s: %s" % (app, zeile.lstrip(": ").splitlines()[0] if zeile else "kein Ladefehler"))
        if gesperrt:
            check("%s: Navigation nach %s vom Inhaltsfilter gesperrt" % (app, ziel.split("?")[0]),
                  zeile and "content blocker" in zeile, zeile)
        else:
            check("%s: Navigation zur Domain aus dem Manifest nicht gesperrt (Netzfehler ist hier egal)" % app,
                  zeile and "content blocker" not in zeile, zeile)
        if gesperrt and cog_nr() >= 15:
            check("%s: Die Seite der App bleibt stehen (cog-Patch 0015)" % app,
                  wait_until(lambda: "Seite bleibt (Patch 0015)" in (log_text(app) or ""), 5),
                  (log_text(app) or "")[-600:])
        t = kachel(app)
        check("%s: Der Daemon behält die Adresse der App" % app,
              t and t["current_url"] == "oneapp://%s/index.html" % app, t and t["current_url"])
        if cog_nr() >= 18:
            art = kopf_art(app)
            check("%s: Die Kopfleiste zeigt %s" % (app, "den Namen der App" if gesperrt else
                                                     "die Domain, nicht den Namen der App"),
                  art == ("name" if gesperrt else "domain"), art)
        if gesperrt and app == WEG[0][0]:
            time.sleep(1.0)
            screenshot("a2-3-navigation-gesperrt")
            info("Gesperrte Navigation (bis cog 14 die Fehlerseite von cog, ab 15 die App): "
                 "Screenshot a2-3-navigation-gesperrt.png")
        rc, r = ctl("befehl", "app.entfernen", app)
        check("%s entfernt" % app, rc == 0 and wait_until(lambda: kachel(app) is None, 15), r)


def kopf_art(app):
    """Zeiger 1,5 s auf den Griff über der Kachel der App (PLAN.md 3u): Was zeigt ihre Kopfleiste in der Mitte
    (cog: „Kopfleiste an: name|domain|leer (Patch 0018)“)? None, wenn sie nicht kam."""
    t = kachel(app)
    if not t:
        return None
    vorher = len(re.findall(r"Kopfleiste an: \w+", log_text(app) or ""))
    r = t["rect"]
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "zeiger.py"), "bewegen",
        str(r["x"] + r["w"] // 2), str(max(r["y"] - 6, 0)), "1280", "800", "1500"], check_rc=True)
    wait_until(lambda: len(re.findall(r"Kopfleiste an: \w+", log_text(app) or "")) > vorher, 3)
    arten = re.findall(r"Kopfleiste an: (\w+)", log_text(app) or "")
    return arten[vorher] if len(arten) > vorher else None


def log_text(app):
    """Ganzes Log der Kachel der App (alle Starts), sonst None."""
    t = kachel(app)
    if not t:
        return None
    d = os.path.join(RT, "logs")
    text = ""
    for n in sorted(os.listdir(d)):
        if n == "tile-%s.log" % t["id"] or n.startswith("tile-%s-" % t["id"]):
            with open(os.path.join(d, n), errors="replace") as f:
                text += f.read()
    return text


def ladefehler(app, ziel):
    """Text nach „<ziel> Page load error“ im Log der Kachel der App (höchstens 600 Zeichen), sonst None.

    Nicht nur die Zeile: cog schreibt eine Meldung über glibc in Stücken zu höchstens 128 Byte (in der VM
    gemessen: fprintf auf das ungepufferte stderr), und die übrigen WebKit-Prozesse der Kachel schreiben in
    dieselbe Pipe. Kommt einer dazwischen, endet die Zeile mitten im Wort (zweimal gesehen: „The URL was bl“,
    Rest später im Log). Deshalb zählt der ganze Text danach, nachdem die übrigen Stücke Zeit hatten."""
    marke = "<%s> Page load error" % ziel
    text = log_text(app)
    if not text or marke not in text:
        return None
    time.sleep(1.0)
    text = log_text(app) or text
    return text[text.index(marke) + len(marke):][:600]


def spoof_pruefen(t, zweiter=False):
    """Log der Kachel von A: Ergebnis der Seite, die A unter der Kennung von B geladen hat (falls cog sie lädt)."""
    if not t:
        check("Kachel von A für die Gegenprobe", False)
        return
    logs = [os.path.join(RT, "logs", n) for n in os.listdir(os.path.join(RT, "logs")) if n.startswith("tile-" + t["id"])]
    zeilen = []
    for p in logs:
        with open(p, errors="replace") as f:
            zeilen += [z for z in f if "<oneapp://%s/ergebnis.html?" % B in z and "Loading..." in z]
    if not zeilen:
        check("Kennung von B im Prozess von A: keine Seite geladen", True)
        return
    u = zeilen[-1].split("<", 1)[1].rsplit(">", 1)[0]
    r = {k: v[0] for k, v in parse_qs(urlsplit(u).query, keep_blank_values=True).items()}
    info("A unter der Kennung von B: origin=%s vorher=%r" % (r.get("origin"), r.get("vorher")))
    check("Kennung von B im Prozess von A sieht keine Daten von B%s" % (" (2. Start)" if zweiter else ""),
          r.get("vorher") in ("", A), r.get("vorher"))


if __name__ == "__main__":
    main()
