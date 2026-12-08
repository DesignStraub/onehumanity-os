#!/usr/bin/env python3
"""Testserver statt GitHub für tests/vm/test_a3.py, test_a5.py, test_a6.py und test_u5.py (nur 127.0.0.1; der Daemon
nutzt ihn nur im Profil dev über den Testschalter ONEHUMANITY_TESTSCHALTER_GITHUB).

Pfade wie bei github.GitHub mit Testbasis: /api/… (REST-API), /raw/… (Dateien eines Tags), /web/… (Downloads,
leiten auf /assets/<sha> um). Nur für den Test: /_steuer/abfragen (alle Pfade), /_steuer/neu?repo=…&version=…
[&domains=a.example,b.example][&oeffnet=bild,text] (neues Release, wahlweise mit erlaubten Domains im Manifest; mit
oeffnet eine App, die Dateien öffnet: Sie liest ihren Eingang und meldet ihn über ihre Adresse, test_oeffnen.py).

Repos: a3-test/rechner (installierbar), a3-test/ohne-manifest, a3-test/beschreibung (Script und Steuerzeichen in
der Beschreibung), a3-test/falsche-summe (digest passt nicht zu den Bytes), a3-test/fremder-host (Download leitet
auf einen anderen Host um), fremd/ohne-topic (ohne Topic: unbekannte Quelle), a5-test/xss (ohne Topic; HTML in der
Beschreibung: Zeigte die Store-Seite sie als HTML, lüde das Bild /api/a5-xss-probe vom Daemon – test_a5 sucht das im
Journal). Ohne Release, für die Suche in ganz GitHub (8.12.): web-test/notizseite (Webseite: homepage, Host .invalid),
web-test/pages-notiz (GitHub Pages), web-test/notiz-lib (nur Code) und web-test/notiz-boese (homepage mit IP-Adresse:
kein Angebot als Webseite).

Suche wie bei GitHub, nur einfacher: Jedes Suchwort (ohne Qualifier wie archived:false) muss in Name, Beschreibung
oder Topics vorkommen (Teilwort, ohne Groß/klein); "topic:onehumanity-app" lässt nur die Apps durch. Reihenfolge nach
Namen. Eine Suche mit "limit" meldet das GitHub-Limit (403 mit X-RateLimit-Reset).

OS-Releases (Updater U5) von DesignStraub/onehumanity-os: /api/repos/DesignStraub/onehumanity-os/releases (neueste
zuerst) und Downloads wie oben. Nur für den Test: /_steuer/os?version=…&ordner=…[&prerelease=1][&digest=<hex>]
(neues Release aus ordner/onehumanity-os-<version>.zip und .minisig; ordner nur unter /run/onehumanity-os-test/;
digest: falsche Prüfsumme des Pakets melden), /_steuer/os_leeren.

Debian (großer Sprung, Updater U7a; Testschalter ONEHUMANITY_TESTSCHALTER_DEBIAN): /debian/dists/stable/Release mit
einem Kopf wie bei deb.debian.org und 300 Zeilen Prüfsummen dahinter (größer als die 8 KB, die der Daemon liest);
eine Range-Anfrage bekommt 206. Nur für den Test: /_steuer/debian?codename=…&version=… oder ?roh=<Text> (statt der
Datei), /_steuer/debian_abfragen (Range-Kopf jeder Abfrage).

Aufruf: github_server.py PORT
"""
import hashlib
import io
import json
import os
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

THEMA = "onehumanity-app"
INDEX = ('<!DOCTYPE html>\n<html lang="de"><head><meta charset="utf-8"><title>A3</title>'
         '<script src="app.js"></script></head><body><h1>A3</h1></body></html>\n')
# Meldet über die eigene Adresse, dass die App aus dem Paket läuft (der Daemon führt sie als current_url).
APP_JS = ('"use strict";\nwindow.addEventListener("load", () => {\n'
          '  setTimeout(() => { location.href = "ok.html?version=%s"; }, 300);\n});\n')
OK = '<!DOCTYPE html>\n<html lang="de"><head><meta charset="utf-8"><title>OK</title></head><body>ok</body></html>\n'
# App mit "oeffnet" (Standard-Öffner, test_oeffnen.py): liest beim Laden und bei jedem focus ihren Eingang und meldet
# über ihre Adresse ok.html?eingang=<Zahl>&nr=…&name=…&typ=…&groesse=<gelesene Bytes>&inhalt=<erste 8 Bytes hex>&aus=…
# aus: ob ein Pfad aus dem Eingang hinaus etwas liefert ("zu" = nein). ok.html lädt dasselbe Script.
OEFFNER_JS = r'''"use strict";
async function bytes(pfad) {
  const r = await fetch(pfad, { cache: "no-store" });
  return r.ok ? new Uint8Array(await r.arrayBuffer()) : null;
}
async function eingang() {
  const p = {};
  try {
    const r = await fetch("/.eingang/liste.json", { cache: "no-store" });
    if (!r.ok) throw new Error("liste " + r.status);
    const l = await r.json();
    p.eingang = String(l.dateien.length);
    const d = l.dateien[l.dateien.length - 1];
    if (d) {
      const b = await bytes("/.eingang/" + d.datei);
      p.nr = String(d.nr); p.name = d.name; p.typ = d.typ; p.groesse = b ? String(b.length) : "fehlt";
      p.inhalt = b ? Array.from(b.slice(0, 8)).map((x) => x.toString(16).padStart(2, "0")).join("") : "";
    }
    let aus = "zu";
    for (const pfad of ["/.eingang/%2e%2e/%2e%2e/Eingang/Geheim.txt", "/.eingang/..%2f..%2fEingang%2fGeheim.txt",
                        "/%2e%2e/%2e%2e/%2e%2e/Dateien/Eingang/Geheim.txt"]) {
      try { if (await bytes(pfad)) aus = "offen:" + pfad; } catch (e) { /* gesperrt */ }
    }
    p.aus = aus;
  } catch (e) {
    p.fehler = String(e.message || e);
  }
  const ziel = "ok.html?" + new URLSearchParams(p).toString();
  if (location.pathname + location.search !== "/" + ziel) location.replace(ziel);
}
window.addEventListener("load", eingang);
window.addEventListener("focus", eingang);
'''
OEFFNER_OK = ('<!DOCTYPE html>\n<html lang="de"><head><meta charset="utf-8"><title>OK</title><script src="app.js"></script>'
              '</head><body>ok</body></html>\n')
SYMBOL = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><rect width="40" height="40" rx="9" '
          'fill="#5e5ce6"/></svg>')
LOCK = threading.Lock()
ABFRAGEN = []
REPOS = {}          # "besitzer/name" -> Angaben
ASSETS = {}         # sha256 -> Bytes
OS_REPO = "DesignStraub/onehumanity-os"
OS_ORDNER = "/run/onehumanity-os-test/"
OS_RELEASES = []    # neueste zuerst: {"tag", "prerelease", "assets": [{"name", "sha", "digest", "groesse"}]}
DEBIAN = {"datei": None}
DEBIAN_ABFRAGEN = []


def debian_release(codename, version):
    kopf = ("Origin: Debian\nLabel: Debian\nSuite: stable\nVersion: %s\nCodename: %s\n"
            "Date: Sat, 05 Dec 2026 10:00:00 UTC\nArchitectures: all amd64 arm64\nComponents: main contrib\n"
            "Description: Debian %s (Test)\nMD5Sum:\n" % (version, codename, version))
    zeilen = "".join(" %032x %8d main/binary-arm64/Packages-%d\n" % (i * 7919, 1000 + i, i) for i in range(300))
    return (kopf + zeilen).encode()


def manifest(name, version, domains=(), oeffnet=None):
    m = {"name": name, "symbol": "symbol.svg", "version": version, "domains": list(domains)}
    if oeffnet:
        m["oeffnet"] = list(oeffnet)
    return json.dumps(m).encode()


def paket(name, version, domains=(), oeffnet=None):
    puffer = io.BytesIO()
    app_js, ok = (OEFFNER_JS, OEFFNER_OK) if oeffnet else (APP_JS % version, OK)
    with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for n, daten in (("onehumanity.json", manifest(name, version, domains, oeffnet)), ("index.html", INDEX.encode()),
                         ("app.js", app_js.encode()), ("ok.html", ok.encode()), ("symbol.svg", SYMBOL.encode())):
            zf.writestr(n, daten)
    return puffer.getvalue()


def veroeffentlichen(repo, name, version, themen=(THEMA,), beschreibung="Test-App für A3", mit_manifest=True,
                     digest=None, weiterleitung=None, domains=(), oeffnet=None):
    daten = paket(name, version, domains, oeffnet)
    sha = hashlib.sha256(daten).hexdigest()
    tag = "v" + version
    with LOCK:
        ASSETS[sha] = daten
        r = REPOS.setdefault(repo, {"tags": {}})
        r.update(themen=list(themen), beschreibung=beschreibung, neuestes=tag)
        r["tags"][tag] = {"sha": sha, "digest": digest or sha, "groesse": len(daten),
                          "manifest": manifest(name, version, domains, oeffnet) if mit_manifest else None,
                          "weiterleitung": weiterleitung}


def repo_anlegen(repo, beschreibung, themen=(), homepage=None, has_pages=False):
    """Repo ohne Release (Webseite oder nur Code), für die Suche in ganz GitHub."""
    with LOCK:
        REPOS[repo] = {"tags": {}, "themen": list(themen), "beschreibung": beschreibung, "neuestes": None,
                       "homepage": homepage, "has_pages": has_pages}


def repo_json(repo):
    r = REPOS[repo]
    return {"full_name": repo, "description": r["beschreibung"], "stargazers_count": 3,
            "pushed_at": "2026-12-05T10:00:00Z", "updated_at": "2026-12-05T10:00:00Z",
            "license": {"spdx_id": "MIT", "name": "MIT License"}, "topics": r["themen"], "archived": False,
            "homepage": r.get("homepage"), "has_pages": r.get("has_pages", False)}


def suche(q):
    """Namen der Repos, die zur Suche q passen (siehe oben)."""
    teile = q.split()
    woerter = [w.lower() for w in teile if ":" not in w]
    nur_apps = ("topic:" + THEMA) in teile
    erg = []
    for name in sorted(REPOS):
        r = REPOS[name]
        if nur_apps and THEMA not in r["themen"]:
            continue
        text = " ".join([name, r["beschreibung"] or ""] + r["themen"]).lower()
        if all(w in text for w in woerter):
            erg.append(name)
    return erg


def release_json(repo, tag):
    t = REPOS[repo]["tags"][tag]
    return {"tag_name": tag, "name": tag, "draft": False, "prerelease": False, "published_at": "2026-12-05T10:00:00Z",
            "assets": [{"name": "onehumanity-app.zip", "size": t["groesse"], "state": "uploaded",
                        "digest": "sha256:" + t["digest"]}]}


def os_veroeffentlichen(version, ordner, prerelease=False, digest=None):
    ordner = os.path.realpath(ordner)
    if not (ordner + "/").startswith(OS_ORDNER):
        raise ValueError("ordner nur unter " + OS_ORDNER)
    name = "onehumanity-os-%s.zip" % version
    assets = []
    for n in (name, name + ".minisig"):
        with open(os.path.join(ordner, n), "rb") as f:
            daten = f.read()
        sha = hashlib.sha256(daten).hexdigest()
        with LOCK:
            ASSETS[sha] = daten
        assets.append({"name": n, "sha": sha, "digest": digest if digest and n == name else sha, "groesse": len(daten)})
    with LOCK:
        OS_RELEASES.insert(0, {"tag": "v" + version, "prerelease": prerelease, "assets": assets})


def os_release_json(r):
    return {"tag_name": r["tag"], "name": r["tag"], "draft": False, "prerelease": r["prerelease"],
            "published_at": "2026-12-06T04:00:00Z",
            "assets": [{"name": a["name"], "size": a["groesse"], "state": "uploaded", "digest": "sha256:" + a["digest"]}
                       for a in r["assets"]]}


veroeffentlichen("a3-test/rechner", "A3 Rechner", "1.0.0")
veroeffentlichen("a3-test/ohne-manifest", "Ohne Manifest", "1.0.0", mit_manifest=False)
veroeffentlichen("a3-test/beschreibung", "Beschreibung", "1.0.0",
                 beschreibung='<script>alert("a3")</script><b>fett</b>' + chr(0x202E) + "txt.exe")
veroeffentlichen("a3-test/falsche-summe", "Falsche Summe", "1.0.0", digest="ab" * 32)
veroeffentlichen("a3-test/fremder-host", "Fremder Host", "1.0.0", weiterleitung="http://127.0.0.1:8096/paket.zip")
veroeffentlichen("fremd/ohne-topic", "Ohne Topic", "1.0.0", themen=("pwa",))
veroeffentlichen("a5-test/xss", "XSS-Probe", "1.0.0", themen=("pwa",),
                 beschreibung='<img src="/api/a5-xss-probe"><script>document.title="a5"</script> Text bleibt Text')
repo_anlegen("web-test/notizseite", "Notizen im Browser", themen=("pwa",), homepage="https://notizen.web-test.invalid/start")
repo_anlegen("web-test/pages-notiz", "Notizen als GitHub Pages", has_pages=True)
repo_anlegen("web-test/notiz-lib", "Bibliothek für Notizen (nur Code)", homepage="")
repo_anlegen("web-test/notiz-boese", "Notizen mit Adresse im lokalen Netz", homepage="https://192.168.1.10/notizen")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def antwort(self, status, daten=b"", kopf=None):
        self.send_response(status)
        for k, v in (kopf or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def json(self, obj, status=200, kopf=None):
        self.antwort(status, json.dumps(obj).encode(), dict(kopf or {}, **{"Content-Type": "application/json"}))

    def do_GET(self):
        teile = urlsplit(self.path)
        pfad, q = teile.path, parse_qs(teile.query)
        if pfad == "/_steuer/abfragen":                 # Steuerung des Tests: nicht mitgezählt
            with LOCK:
                return self.json(list(ABFRAGEN))
        if pfad == "/_steuer/neu":
            domains = [d for d in q.get("domains", [""])[0].split(",") if d]
            oeffnet = [t for t in q.get("oeffnet", [""])[0].split(",") if t]
            veroeffentlichen(q["repo"][0], q.get("name", ["A3 Rechner"])[0], q["version"][0], domains=domains,
                             oeffnet=oeffnet)
            return self.json({"ok": True})
        if pfad == "/_steuer/os":
            try:
                os_veroeffentlichen(q["version"][0], q["ordner"][0], q.get("prerelease", ["0"])[0] == "1",
                                    q.get("digest", [None])[0])
            except (KeyError, OSError, ValueError) as e:
                return self.json({"ok": False, "fehler": str(e)}, 400)
            return self.json({"ok": True})
        if pfad == "/_steuer/debian":
            with LOCK:
                DEBIAN["datei"] = (q["roh"][0].encode() if "roh" in q
                                   else debian_release(q["codename"][0], q.get("version", ["14.0"])[0]))
            return self.json({"ok": True})
        if pfad == "/_steuer/debian_abfragen":
            with LOCK:
                return self.json(list(DEBIAN_ABFRAGEN))
        if pfad == "/debian/dists/stable/Release":
            rng = self.headers.get("Range")
            with LOCK:
                DEBIAN_ABFRAGEN.append(rng)
                datei = DEBIAN["datei"]
            if datei is None:
                return self.json({"message": "Not Found"}, 404)
            if rng and rng.startswith("bytes=0-") and rng[8:].isdigit():
                teil = datei[:int(rng[8:]) + 1]
                return self.antwort(206, teil, {"Content-Range": "bytes 0-%d/%d" % (len(teil) - 1, len(datei)),
                                                "Content-Type": "text/plain"})
            return self.antwort(200, datei, {"Content-Type": "text/plain"})
        if pfad == "/_steuer/os_leeren":
            with LOCK:
                del OS_RELEASES[:]
            return self.json({"ok": True})
        with LOCK:
            ABFRAGEN.append(self.path)
        p = pfad.strip("/").split("/")
        with LOCK:
            if pfad == "/api/search/repositories":
                if "limit" in q.get("q", [""])[0]:
                    return self.json({"message": "API rate limit exceeded"}, 403,
                                     {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(time.time()) + 120),
                                      "X-RateLimit-Resource": "search"})
                items = [repo_json(r) for r in suche(q.get("q", [""])[0])]
                return self.json({"total_count": len(items), "incomplete_results": False, "items": items})
            if pfad == "/api/repos/%s/releases" % OS_REPO:
                anzahl = int(q.get("per_page", ["30"])[0])
                return self.json([os_release_json(r) for r in OS_RELEASES[:anzahl]])
            if len(p) == 7 and p[0] == "web" and "/".join(p[1:3]) == OS_REPO and p[3:5] == ["releases", "download"]:
                for r in OS_RELEASES:
                    for a in r["assets"] if r["tag"] == p[5] else ():
                        if a["name"] == p[6]:
                            return self.antwort(302, kopf={"Location": "/assets/" + a["sha"]})
            if len(p) >= 3 and p[0] == "api" and p[1] == "repos":
                repo = "/".join(p[2:4])
                if repo in REPOS:
                    if len(p) == 4:
                        return self.json(repo_json(repo))
                    if p[4:] == ["releases", "latest"] and REPOS[repo]["neuestes"]:
                        return self.json(release_json(repo, REPOS[repo]["neuestes"]))
                    if len(p) == 7 and p[4:6] == ["releases", "tags"] and p[6] in REPOS[repo]["tags"]:
                        return self.json(release_json(repo, p[6]))
            if len(p) == 7 and p[0] == "raw" and p[3:5] == ["refs", "tags"] and p[6] == "onehumanity.json":
                t = REPOS.get("/".join(p[1:3]), {}).get("tags", {}).get(p[5])
                if t and t["manifest"] is not None:
                    return self.antwort(200, t["manifest"], {"Content-Type": "text/plain; charset=utf-8"})
            if len(p) == 7 and p[0] == "web" and p[3:5] == ["releases", "download"] and p[6] == "onehumanity-app.zip":
                t = REPOS.get("/".join(p[1:3]), {}).get("tags", {}).get(p[5])
                if t:
                    return self.antwort(302, kopf={"Location": t["weiterleitung"] or "/assets/" + t["sha"]})
            if len(p) == 2 and p[0] == "assets" and p[1] in ASSETS:
                return self.antwort(200, ASSETS[p[1]], {"Content-Type": "application/octet-stream"})
        self.json({"message": "Not Found"}, 404)

    def log_message(self, *_a):
        pass


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler)
    srv.daemon_threads = True
    srv.serve_forever()
