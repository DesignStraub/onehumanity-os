"""App-Store A3: GitHub-Client (nur erlaubte Hosts, Weiterleitungen, Grenzen, Zwischenspeicher, Limits) und Store
(Suche, Details, Angebote, Installieren, Aktualisieren) – gegen einen kleinen Testserver statt GitHub, ohne Netz."""
import hashlib
import json
import os
import shutil
import socket
import stat
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from onehumanity_os import apppaket as P
from onehumanity_os import commands
from onehumanity_os import github as G
from onehumanity_os import store as S
from onehumanity_os.core import ApiError
from onehumanity_os.meine_apps import InstallierteApps
from onehumanity_os.server import Api
from tests.unit.test_apppaket import dateien, mf, zip_aus
from tests.unit.test_core import Base


class Server(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False

    def handle_error(self, request, client_address):
        pass                                    # Client bricht absichtlich ab (zu groß, fremder Host …)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        fake = self.server.fake
        with fake.lock:
            fake.abfragen.append(self.path)
            fake.kopfzeilen.append({k.lower(): v for k, v in self.headers.items()})
        a = fake.antworten.get(self.path)
        if a is None:
            a = fake.antworten.get(self.path.split("?", 1)[0])
        if a is None:
            a = (404, {}, b'{"message": "Not Found"}')
        if callable(a):
            a = a(self)
            if a is None:                       # die Funktion hat selbst geantwortet
                return
        status, kopf, daten = a
        self.send_response(status)
        for k, v in kopf.items():
            self.send_header(k, v)
        if "Content-Length" not in kopf:
            self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def log_message(self, *_a):
        pass


class FakeGitHub:
    """Testserver statt GitHub: Antworten je Pfad (mit oder ohne Query); merkt sich jede Abfrage."""

    def __init__(self):
        self.antworten = {}
        self.abfragen = []
        self.kopfzeilen = []
        self.lock = threading.Lock()
        self.srv = Server(("127.0.0.1", 0), Handler)
        self.srv.fake = self
        threading.Thread(target=self.srv.serve_forever, args=(0.05,), daemon=True).start()
        self.basis = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()

    def json(self, pfad, obj, status=200, kopf=None):
        self.antworten[pfad] = (status, dict(kopf or {}, **{"Content-Type": "application/json"}),
                                json.dumps(obj).encode("utf-8"))

    def anzahl(self, anfang):
        with self.lock:
            return len([p for p in self.abfragen if p.startswith(anfang)])


def repo_json(repo, themen=("onehumanity-app",), beschreibung="Ein kleiner Rechner", **mehr):
    return dict({"full_name": repo, "description": beschreibung, "stargazers_count": 7,
                 "pushed_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-04T09:00:00Z",
                 "license": {"key": "mit", "name": "MIT License", "spdx_id": "MIT"},
                 "topics": list(themen), "archived": False}, **mehr)


def release_json(tag, sha, groesse):
    return {"tag_name": tag, "name": "Version " + tag, "draft": False, "prerelease": False,
            "published_at": "2026-12-03T10:00:00Z",
            "assets": [{"name": "notizen.txt", "size": 3, "state": "uploaded", "digest": "sha256:" + "b" * 64},
                       {"name": P.PAKET_DATEI, "size": groesse, "state": "uploaded", "digest": "sha256:" + sha}]}


class GitHubTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub()
        self.addCleanup(self.fake.stop)
        self.jetzt = [1000000.0]
        self.gh = G.GitHub(self.fake.basis, uhr=lambda: self.jetzt[0])
        leise = mock.patch.object(G.log, "warning")          # "GitHub-Limit …" gehört ins Log, nicht in die Ausgabe
        leise.start()
        self.addCleanup(leise.stop)

    def fremder_server(self):
        fremd = FakeGitHub()
        self.addCleanup(fremd.stop)
        fremd.antworten["/x"] = (200, {}, b"boese")
        return fremd


class TestGitHub(GitHubTest):
    def test_testbasis_nur_im_profil_dev(self):
        ok = "http://127.0.0.1:8097"
        self.assertEqual(G.testbasis({G.TESTSCHALTER: ok, "ONEHUMANITY_PROFIL": "dev"}), ok)
        with mock.patch.object(G.log, "warning") as warnung:
            for env in ({}, {G.TESTSCHALTER: ok}, {G.TESTSCHALTER: ok, "ONEHUMANITY_PROFIL": "user"},
                        {G.TESTSCHALTER: "http://example.org:8097", "ONEHUMANITY_PROFIL": "dev"},
                        {G.TESTSCHALTER: "https://127.0.0.1:8097", "ONEHUMANITY_PROFIL": "dev"},
                        {G.TESTSCHALTER: ok + "/x", "ONEHUMANITY_PROFIL": "dev"},
                        {G.TESTSCHALTER: "http://127.0.0.1:99999", "ONEHUMANITY_PROFIL": "dev"}):
                self.assertIsNone(G.testbasis(env), env)
        self.assertEqual(warnung.call_count, 6)
        with self.assertRaises(ValueError):
            G.GitHub("http://example.org:80")

    def test_nur_erlaubte_hosts_und_https(self):
        gh = G.GitHub()
        for url in ("https://api.github.com/repos/a/b", "https://github.com/a/b/releases/download/v1/x.zip",
                    "https://release-assets.githubusercontent.com/github-production-release-asset/1?sig=x%2By",
                    "https://raw.githubusercontent.com/a/b/refs/tags/v1/onehumanity.json"):
            gh._pruefen(url)
        for url in ("http://api.github.com/x", "https://api.github.com:8443/x", "https://api.github.com:443/x",
                    "https://u@api.github.com/x", "https://evil.example/x", "https://github.com.evil.example/x",
                    "https://objects.githubusercontent.com/x", "https://api.github.com/x y", "ftp://github.com/x",
                    "https://api.github.com./x", "https://[::1]/x", "https://api.github.com/" + "a" * 9000):
            with self.assertRaises(ApiError, msg=url) as cm:
                gh._pruefen(url)
            self.assertEqual((cm.exception.status, cm.exception.code), (502, "github_error"), url)

    def test_kopfzeilen_und_zwischenspeicher(self):
        self.fake.json("/api/search/repositories", {"total_count": 0, "items": []})
        self.assertEqual(self.gh.suche("rechner topic:onehumanity-app", 20), {"total_count": 0, "items": []})
        self.assertEqual(self.gh.suche("rechner topic:onehumanity-app", 20)["total_count"], 0)
        self.assertEqual(self.fake.abfragen, ["/api/search/repositories?q=rechner+topic%3Aonehumanity-app&per_page=20"])
        k = self.fake.kopfzeilen[0]
        self.assertEqual((k["user-agent"], k["accept"], k["x-github-api-version"]),
                         (G.AGENT, "application/vnd.github+json", G.API_VERSION))
        for weg in ("authorization", "cookie"):
            self.assertNotIn(weg, k)
        self.jetzt[0] += G.ZWISCHENSPEICHER + 1
        self.gh.suche("rechner topic:onehumanity-app", 20)
        self.assertEqual(len(self.fake.abfragen), 2)                    # nach 10 Minuten neu gefragt

    def test_404_ist_none_und_wird_gemerkt(self):
        self.assertIsNone(self.gh.release("max", "rechner"))
        self.assertIsNone(self.gh.release("max", "rechner"))
        self.assertIsNone(self.gh.manifest("max", "rechner", "v1.0.0"))
        self.assertEqual(self.fake.abfragen, ["/api/repos/max/rechner/releases/latest",
                                              "/raw/max/rechner/refs/tags/v1.0.0/onehumanity.json"])

    def test_limit_mit_wartezeit(self):
        kopf = {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(self.jetzt[0]) + 120),
                "x-ratelimit-resource": "search"}
        self.fake.antworten["/api/search/repositories"] = (403, kopf, b'{"message": "API rate limit exceeded"}')
        with self.assertRaises(ApiError) as cm:
            self.gh.suche("x", 20)
        e = cm.exception
        self.assertEqual((e.status, e.code, e.extra), (429, "rate_limited", {"warten": 120}))
        self.assertIn("2 Minuten", e.message)
        with self.assertRaises(ApiError) as cm:                         # gesperrt: fragt gar nicht erst
            self.gh.suche("y", 20)
        self.assertEqual(cm.exception.extra, {"warten": 120})
        self.assertEqual(len(self.fake.abfragen), 1)
        self.assertIsNone(self.gh.release("max", "rechner"))            # andere Gruppe (core) geht weiter
        self.jetzt[0] += 121
        self.fake.json("/api/search/repositories", {"total_count": 0, "items": []})
        self.assertEqual(self.gh.suche("y", 20)["total_count"], 0)

    def test_retry_after_und_403_ohne_limit(self):
        self.fake.antworten["/api/repos/a/b"] = (429, {"Retry-After": "30"}, b"")
        with self.assertRaises(ApiError) as cm:
            self.gh.repo("a", "b")
        self.assertEqual((cm.exception.code, cm.exception.extra), ("rate_limited", {"warten": 30}))
        self.assertIn("30 Sekunden", cm.exception.message)
        self.jetzt[0] += 31
        self.fake.antworten["/api/repos/a/b"] = (403, {}, b'{"message": "Repository access blocked"}')
        for _ in range(2):
            with self.assertRaises(ApiError) as cm:
                self.gh.repo("a", "b")
            self.assertEqual((cm.exception.status, cm.exception.code), (502, "github_error"))
        self.assertEqual(len(self.fake.abfragen), 3)                    # 403 ohne Limit sperrt nichts

    def test_weiterleitungen_nur_zu_erlaubten_hosts(self):
        fremd = self.fremder_server()
        self.fake.antworten["/raw/a/b/refs/tags/v1/onehumanity.json"] = (302, {"Location": "/raw/ziel"}, b"")
        self.fake.antworten["/raw/ziel"] = (200, {}, b"{}")
        self.assertEqual(self.gh.manifest("a", "b", "v1"), b"{}")           # relativ, gleicher Host
        pfad = "/raw/a/b/refs/tags/v2/onehumanity.json"
        for ort in (fremd.basis + "/x", "https://example.org/x", "//127.0.0.1:%d/x" % fremd.srv.server_address[1],
                    self.fake.basis + "@127.0.0.1:%d/x" % fremd.srv.server_address[1], "file:///etc/passwd"):
            self.fake.antworten[pfad] = (302, {"Location": ort}, b"")
            with self.assertRaises(ApiError, msg=ort) as cm:
                self.gh.manifest("a", "b", "v2")
            self.assertEqual(cm.exception.code, "github_error", ort)
        self.assertEqual(fremd.abfragen, [])
        self.fake.antworten[pfad] = (302, {}, b"")
        with self.assertRaises(ApiError) as cm:
            self.gh.manifest("a", "b", "v2")
        self.assertIn("ohne Ziel", cm.exception.message)
        self.fake.antworten[pfad] = (301, {"Location": pfad}, b"")             # Schleife
        with self.assertRaises(ApiError) as cm:
            self.gh.manifest("a", "b", "v2")
        self.assertIn("zu viele Weiterleitungen", cm.exception.message)

    def test_groesse_begrenzt(self):
        self.fake.antworten["/raw/a/b/refs/tags/v1/onehumanity.json"] = (200, {}, b"x" * (P.MAX_MANIFEST + 1))
        with self.assertRaises(ApiError) as cm:
            self.gh.manifest("a", "b", "v1")
        self.assertEqual(cm.exception.code, "github_too_large")

        def ohne_laenge(h):                     # bis zum Ende der Verbindung: wird beim Lesen mitgezählt
            h.send_response(200)
            h.send_header("Connection", "close")
            h.end_headers()
            h.wfile.write(b"y" * (P.MAX_MANIFEST + 10))
            h.close_connection = True
        self.fake.antworten["/raw/a/b/refs/tags/v2/onehumanity.json"] = ohne_laenge
        with self.assertRaises(ApiError) as cm:
            self.gh.manifest("a", "b", "v2")
        self.assertEqual(cm.exception.code, "github_too_large")

    def test_kein_gueltiges_json(self):
        for i, daten in enumerate((b"NaN", b"{", b"\xff\xfe{}", b"[" * 100000 + b"]" * 100000)):
            self.fake.antworten["/api/repos/a/b%d" % i] = (200, {}, daten)
            with self.assertRaises(ApiError) as cm:
                self.gh.repo("a", "b%d" % i)
            self.assertEqual(cm.exception.code, "github_error", i)

    def test_zeitlimit(self):
        def tropfen(h):                         # ein Byte je 0,1 s: jede einzelne Wartezeit ist kurz
            h.send_response(200)
            h.send_header("Content-Length", "1000")
            h.end_headers()
            for _ in range(30):
                try:
                    h.wfile.write(b"x")
                except OSError:
                    break
                time.sleep(0.1)
            h.close_connection = True
        self.fake.antworten["/api/repos/a/b"] = tropfen
        t0 = time.monotonic()
        with mock.patch.object(G, "ZEIT_API", 0.5):
            with self.assertRaises(ApiError) as cm:
                self.gh.repo("a", "b")
        self.assertEqual(cm.exception.code, "github_unreachable")
        self.assertLess(time.monotonic() - t0, 1.5)

    def test_nicht_erreichbar(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(ApiError) as cm:
            G.GitHub("http://127.0.0.1:%d" % port).repo("a", "b")
        self.assertEqual((cm.exception.status, cm.exception.code), (502, "github_unreachable"))

    def test_paket_laden(self):
        daten = b"paket" * 1000
        self.fake.antworten["/web/a/b/releases/download/v1.0.0/onehumanity-app.zip"] = (
            302, {"Location": "/assets/1?sig=x"}, b"")
        self.fake.antworten["/assets/1"] = (200, {}, daten)
        with tempfile.TemporaryFile() as f:
            sha = self.gh.paket_laden("a", "b", "v1.0.0", f, len(daten))
            f.seek(0)
            self.assertEqual(f.read(), daten)
        self.assertEqual(sha, hashlib.sha256(daten).hexdigest())
        self.assertEqual(self.fake.kopfzeilen[-1]["accept"], "application/octet-stream")
        with tempfile.TemporaryFile() as f:
            with self.assertRaises(ApiError) as cm:
                self.gh.paket_laden("a", "b", "v1.0.0", f, len(daten) - 1)
        self.assertEqual(cm.exception.code, "github_too_large")
        n = len(self.fake.abfragen)
        with tempfile.TemporaryFile() as f:
            self.gh.paket_laden("a", "b", "v1.0.0", f, len(daten))
        self.assertEqual(len(self.fake.abfragen), n + 2)                   # Downloads nie zwischengespeichert
        with tempfile.TemporaryFile() as f:
            with self.assertRaises(ApiError) as cm:
                self.gh.paket_laden("a", "b", "v9", f, 100)
        self.assertEqual(cm.exception.status, 404)


class StoreTest(GitHubTest):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.state = os.path.join(self.tmp, "state")
        self.apps = InstallierteApps(self.state)
        self.store = S.Store(self.gh, self.apps, os.path.join(self.state, "laden"), uhr=lambda: self.jetzt[0])

    def veroeffentlichen(self, repo, version, paket_manifest=None, repo_manifest=None, themen=("onehumanity-app",),
                         digest=None, download=None):
        """Repo mit dem neuesten Release v<version>: Paket, Manifest im Repo, Download über eine Weiterleitung."""
        tag = "v" + version
        daten = zip_aus(dateien(manifest=dict(paket_manifest or {}, version=version)))
        sha = hashlib.sha256(daten).hexdigest()
        self.fake.json("/api/repos/%s" % repo, repo_json(repo, themen))
        rel = release_json(tag, digest or sha, len(daten))
        self.fake.json("/api/repos/%s/releases/latest" % repo, rel)
        self.fake.antworten["/raw/%s/refs/tags/%s/onehumanity.json" % (repo, tag)] = (
            200, {}, mf(**dict(repo_manifest or paket_manifest or {}, version=version)))
        self.fake.antworten["/web/%s/releases/download/%s/onehumanity-app.zip" % (repo, tag)] = (
            302, {"Location": download or "/assets/%s" % sha}, b"")
        self.fake.antworten["/assets/%s" % sha] = (200, {"Content-Type": "application/octet-stream"}, daten)
        return tag, digest or sha

    def nichts_installiert(self):
        self.assertEqual(self.apps.liste(), [])
        self.assertEqual(os.listdir(self.store.laden_dir), [])


class TestSuche(StoreTest):
    def test_suchtext(self):
        self.assertEqual(S.suchtext('Rechner: topic:evil OR "x" NOT -foo (bar) user:max'),
                         "rechner topic evil or x not foo bar user max")
        for leer in (None, "", "   ", ":::", "---"):
            self.assertEqual(S.suchtext(leer), "")
        self.assertEqual(len(S.suchtext("a" * 500)), S.MAX_SUCHTEXT)
        self.assertEqual(len(S.suchtext(" ".join("w%d" % i for i in range(30))).split()), S.MAX_WOERTER)
        self.assertEqual(S.suchtext("Größe c++ c#"), "größe c++ c#")

    def test_die_ersten_fuenf_werden_geprueft(self):
        items = []
        for i in range(7):
            self.veroeffentlichen("max/app%d" % i, "1.0.%d" % i)
            items.append(repo_json("max/app%d" % i))
        items.insert(3, {"full_name": "../boese"})                          # ungültig: fällt weg
        self.fake.json("/api/search/repositories", {"total_count": 8, "incomplete_results": False, "items": items})
        erg = self.store.suchen("Rechner")
        self.assertEqual(self.fake.abfragen[0], "/api/search/repositories?q=rechner+archived%3Afalse&per_page=20")
        self.assertEqual((erg["suche"], erg["gesamt"], erg["geprueft"]), ("rechner", 8, 5))
        t = erg["treffer"]
        self.assertEqual([x["repo"] for x in t], ["max/app%d" % i for i in range(7)])
        self.assertEqual([x["installierbar"] for x in t], [True] * 5 + [None] * 2)
        self.assertEqual(self.fake.anzahl("/api/repos/"), 5)               # je eine API-Abfrage (Release)
        self.assertEqual(self.fake.anzahl("/raw/"), 5)                     # Manifeste über raw (kein API-Limit)
        x = t[0]
        self.assertEqual({k: x[k] for k in ("kennung", "beschreibung", "sterne", "aktualisiert", "lizenz", "bekannt",
                                            "archiviert", "installiert", "grund")},
                         {"kennung": "max-app0", "beschreibung": "Ein kleiner Rechner", "sterne": 7,
                          "aktualisiert": "2026-12-01T10:00:00Z", "lizenz": "MIT", "bekannt": True,
                          "archiviert": False, "installiert": None, "grund": None})
        self.assertEqual(x["release"]["tag"], "v1.0.0")
        self.assertEqual(x["release"]["paket"]["groesse"], len(zip_aus(dateien(manifest={"version": "1.0.0"}))))
        self.assertEqual(x["manifest"]["domains"], ["api.example.org"])
        self.assertIsNone(t[6]["release"])
        n = len(self.fake.abfragen)
        self.store.suchen("rechner")                                          # alles zwischengespeichert
        self.assertEqual(len(self.fake.abfragen), n)

    def test_beschreibung_bleibt_text(self):
        boese = ('<script>alert(1)</script><img src=x onerror="alert(2)">' + chr(0x202E) + "gpj.exe" + chr(0)
                 + "\n" + "x" * 400)
        self.fake.json("/api/repos/max/rechner", repo_json("max/rechner", beschreibung=boese,
                                                           license={"spdx_id": "NOASSERTION", "name": "Eigene"}))
        d = self.store.details("max/rechner")
        b = d["beschreibung"]
        self.assertTrue(b.startswith('<script>alert(1)</script><img src=x onerror="alert(2)"> gpj.exe xxx'), b)
        for weg in (chr(0x202E), chr(0), "\n"):
            self.assertNotIn(weg, b)
        self.assertEqual((len(b), b[-1]), (S.MAX_BESCHREIBUNG, "…"))
        self.assertEqual(d["lizenz"], "Eigene")
        self.assertEqual((d["installierbar"], d["grund"], d["release"]), (False, "Kein Release", None))

    def test_unbekannte_quelle_und_fehler(self):
        self.veroeffentlichen("eva/notiz", "2.0.0", themen=("pwa",))
        d = self.store.details("https://github.com/eva/notiz")
        self.assertEqual((d["repo"], d["kennung"], d["bekannt"], d["installierbar"]),
                         ("eva/notiz", "eva-notiz", False, True))
        with self.assertRaises(ApiError) as cm:
            self.store.details("max/gibt-es-nicht")
        self.assertEqual(cm.exception.status, 404)
        for falsch in ("max", "../x/y", "https://example.org/a/b", "a/b/c", "a b/c"):
            with self.assertRaises(ApiError, msg=falsch) as cm:
                self.store.details(falsch)
            self.assertEqual(cm.exception.status, 400, falsch)

    def grund(self, repo):
        self.gh.leeren()
        d = self.store.details(repo)
        self.assertFalse(d["installierbar"], d)
        return d["grund"]

    def test_nicht_installierbar_mit_grund(self):
        tag, sha = self.veroeffentlichen("max/a", "1.0.0")
        latest = "/api/repos/max/a/releases/latest"
        rel = json.loads(self.fake.antworten[latest][2])

        def setzen(**aenderung):
            r = json.loads(json.dumps(rel))
            r["assets"][1].update(aenderung)
            self.fake.json(latest, r)
        setzen(name="app.zip")
        self.assertEqual(self.grund("max/a"), "Im Release fehlt die Datei onehumanity-app.zip")
        for digest in (None, "sha512:" + "a" * 128, "sha256:xyz"):
            setzen(digest=digest)
            self.assertIn("keine Prüfsumme", self.grund("max/a"))
        setzen(size=50 * 1024 * 1024 + 1)
        self.assertEqual(self.grund("max/a"), "Paket zu groß (51 MB, höchstens 50 MB)")
        for falsch in ({"state": "starter"}, {"size": 0}, {"size": True}, {"size": "12"}):
            setzen(**falsch)
            self.assertIn("unvollständig", self.grund("max/a"))
        for tag_falsch in ("release/1.0", "v" + "1" * 40, "1.0 beta"):
            self.fake.json(latest, dict(rel, tag_name=tag_falsch))
            self.assertIn("keine Versionsnummer", self.grund("max/a"))
        self.fake.json(latest, dict(rel, draft=True))
        self.assertEqual(self.grund("max/a"), "Kein Release")
        self.fake.json(latest, rel)
        raw = "/raw/max/a/refs/tags/v1.0.0/onehumanity.json"
        self.fake.antworten[raw] = (200, {}, mf(version="1.0.1"))
        self.assertEqual(self.grund("max/a"), "Version im Manifest (1.0.1) passt nicht zum Release v1.0.0")
        self.fake.antworten[raw] = (200, {}, b'{"name": "Nur ein Name"}')
        self.assertIn("onehumanity.json", self.grund("max/a"))
        self.fake.antworten[raw] = (200, {}, b"x" * (P.MAX_MANIFEST + 1))
        self.assertEqual(self.grund("max/a"), "Manifest zu groß (höchstens 16 KB)")
        del self.fake.antworten[raw]
        self.assertIn("Kein onehumanity.json im Repo (Stand v1.0.0)", self.grund("max/a"))
        with self.assertRaises(ApiError) as cm:                             # nie gezeigt: nicht installierbar
            self.store.installieren("max/a", tag, sha)
        self.assertEqual(cm.exception.code, "not_shown")

    def test_limit_waehrend_der_pruefung(self):
        items = []
        for i in range(4):
            self.veroeffentlichen("max/app%d" % i, "1.0.0")
            items.append(repo_json("max/app%d" % i))
        self.fake.json("/api/search/repositories", {"total_count": 4, "items": items})
        self.fake.antworten["/api/repos/max/app2/releases/latest"] = (
            403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(self.jetzt[0]) + 600)}, b"{}")
        erg = self.store.suchen()
        self.assertEqual(self.fake.abfragen[0], "/api/search/repositories?q=topic%3Aonehumanity-app&per_page=20")
        self.assertEqual([t["installierbar"] for t in erg["treffer"]], [True, True, None, None])
        self.assertEqual((erg["geprueft"], erg["limit_warten"]), (2, 600))
        self.assertEqual(self.fake.anzahl("/api/repos/max/app3"), 0)
        with self.assertRaises(ApiError) as cm:
            self.store.details("max/app3")
        self.assertEqual((cm.exception.code, cm.exception.extra), ("rate_limited", {"warten": 600}))

    def test_ganz_github_apps_zuerst_webseiten_und_projekte(self):
        self.veroeffentlichen("max/notizen", "1.0.0")
        items = [repo_json("eva/notizblock", (), homepage="https://notizblock.example.org/app"),
                 repo_json("eva/notiz-lib", ()),
                 repo_json("max/notizen"),
                 repo_json("Eva/notiz-pages", (), has_pages=True),
                 repo_json("eva/eva.github.io", (), has_pages=True, homepage=""),
                 repo_json("eva/boese", (), homepage="javascript:alert(1)", has_pages="ja")]
        for i, h in enumerate(("http://alt.example.org/", "https://127.0.0.1/", "https://localhost:7777/",
                               "https://drucker.local/", "https://x.example.org:8443/", "https://user:pw@x.example.org/",
                               "https://" + "a" * 600 + ".org/", "https://bücher.de/", "https://x", 42,
                               "https://app.test/", "https://nas.home/", "https://wiki.corp/", "https://[::1]/")):
            items.append(repo_json("eva/falsch%d" % i, (), homepage=h))
        self.fake.json("/api/search/repositories", {"total_count": 1234, "items": items})
        erg = self.store.suchen("Notiz")
        self.assertEqual(self.fake.abfragen[0], "/api/search/repositories?q=notiz+archived%3Afalse&per_page=20")
        t = {x["repo"]: x for x in erg["treffer"]}
        self.assertEqual([x["repo"] for x in erg["treffer"]][:5],
                         ["max/notizen", "eva/notizblock", "eva/notiz-lib", "Eva/notiz-pages", "eva/eva.github.io"])
        self.assertEqual((erg["gesamt"], erg["geprueft"]), (1234, 1))
        self.assertEqual({r: (x["art"], x["webseite"]) for r, x in t.items() if not r.startswith("eva/falsch")},
                         {"max/notizen": ("app", None),
                          "eva/notizblock": ("web", "https://notizblock.example.org/app"),
                          "eva/notiz-lib": ("projekt", None),
                          "Eva/notiz-pages": ("web", "https://eva.github.io/notiz-pages/"),
                          "eva/eva.github.io": ("web", "https://eva.github.io/"),
                          "eva/boese": ("projekt", None)})
        falsch = {r: (x["art"], x["webseite"]) for r, x in t.items() if r.startswith("eva/falsch")}
        self.assertEqual(falsch, {"eva/falsch%d" % i: ("projekt", None) for i in range(14)})
        # Befund B10: abgelehnte Homepage (Text, nicht leer) gemeldet, damit die Karte sagt, warum kein „Öffnen“
        abgelehnt = {r for r, x in t.items() if x["webseite_abgelehnt"]}
        self.assertEqual(abgelehnt, {"eva/boese"} | {"eva/falsch%d" % i for i in range(14) if i != 9})   # 9: 42
        self.assertTrue(t["max/notizen"]["installierbar"])
        self.assertEqual({x["installierbar"] for r, x in t.items() if r != "max/notizen"}, {None})
        self.assertEqual(self.fake.anzahl("/api/repos/"), 1)               # geprüft wird nur die App

    def test_ohne_suchwoerter_nur_die_apps(self):
        self.fake.json("/api/search/repositories", {"total_count": 0, "items": []})
        for leer in (None, "", ":::"):
            self.gh.leeren()
            self.assertEqual(self.store.suchen(leer)["treffer"], [])
        self.assertEqual(set(self.fake.abfragen), {"/api/search/repositories?q=topic%3Aonehumanity-app&per_page=20"})

    def test_webseite_nur_wie_gezeigt(self):
        with self.assertRaises(ApiError) as cm:                             # noch nie gezeigt
            self.store.web_adresse("eva/notizblock")
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_shown"))
        self.fake.json("/api/search/repositories", {"total_count": 2, "items": [
            repo_json("eva/notizblock", (), homepage="https://notizblock.example.org/"),
            repo_json("eva/notiz-lib", ())]})
        self.store.suchen("notiz")
        self.assertEqual(self.store.web_adresse("Eva/NotizBlock"), "https://notizblock.example.org/")
        self.assertEqual(self.store.web_adresse("https://github.com/eva/notizblock", "webseite"),
                         "https://notizblock.example.org/")
        with self.assertRaises(ApiError) as cm:                             # Projekt ohne Webseite
            self.store.web_adresse("eva/notiz-lib")
        self.assertEqual(cm.exception.code, "not_shown")
        # Die Seite auf GitHub geht für jedes Repo (aus den geprüften Namen gebaut); hier der Testserver
        self.assertEqual(self.store.web_adresse("eva/notiz-lib", "github"), self.fake.basis + "/web/eva/notiz-lib")
        self.assertEqual(G.GitHub().repo_seite("eva", "notiz-lib"), "https://github.com/eva/notiz-lib")
        for falsch, ziel in (("eva/notizblock", "irgendwo"), ("../x", "webseite"), ("eva", "github"),
                             ("https://example.org/eva/notizblock", "webseite")):
            with self.assertRaises(ApiError, msg=(falsch, ziel)) as cm:
                self.store.web_adresse(falsch, ziel)
            self.assertEqual(cm.exception.status, 400, (falsch, ziel))
        # Zeigt eine neue Suche das Repo ohne Webseite (homepage entfernt), gilt auch die gemerkte nicht mehr
        self.gh.leeren()
        self.fake.json("/api/search/repositories", {"total_count": 1, "items": [
            repo_json("eva/notizblock", (), homepage="http://notizblock.example.org/")]})
        self.store.suchen("notizblock")
        with self.assertRaises(ApiError) as cm:
            self.store.web_adresse("eva/notizblock")
        self.assertEqual(cm.exception.code, "not_shown")
        self.gh.leeren()
        self.fake.json("/api/search/repositories", {"total_count": 1, "items": [
            repo_json("eva/notizblock", (), homepage="https://notizblock.example.org/")]})
        self.store.suchen("notizblock")
        self.assertEqual(self.store.web_adresse("eva/notizblock"), "https://notizblock.example.org/")
        self.jetzt[0] += S.WEB_ZEIT + 1                                     # über eine Stunde her
        with self.assertRaises(ApiError) as cm:
            self.store.web_adresse("eva/notizblock")
        self.assertEqual(cm.exception.code, "not_shown")
        self.jetzt[0] -= 2 * S.WEB_ZEIT                                     # Uhr zurückgestellt: auch nicht
        with self.assertRaises(ApiError) as cm:
            self.store.web_adresse("eva/notizblock")
        self.assertEqual(cm.exception.code, "not_shown")

    def test_gemerkte_webseiten_begrenzt(self):
        for i in range(S.MAX_WEB + 5):
            self.store._web_merken({"repo": "eva/r%d" % i, "webseite": "https://r%d.example.org/" % i})
        self.assertEqual(len(self.store._web), S.MAX_WEB)
        with self.assertRaises(ApiError):
            self.store.web_adresse("eva/r0")                                # das älteste fällt weg
        self.assertEqual(self.store.web_adresse("eva/r%d" % (S.MAX_WEB + 4)), "https://r%d.example.org/" % (S.MAX_WEB + 4))

    def test_details_webseite_und_installierbar_ohne_topic(self):
        self.fake.json("/api/repos/eva/rechner-web", repo_json("eva/rechner-web", (), homepage="https://rechner.example.org"))
        d = self.store.details("eva/rechner-web")
        self.assertEqual((d["art"], d["webseite"], d["installierbar"]), ("web", "https://rechner.example.org", False))
        self.assertEqual(self.store.web_adresse("eva/rechner-web"), "https://rechner.example.org")
        self.veroeffentlichen("eva/notiz", "2.0.0", themen=("pwa",))
        d = self.store.details("eva/notiz")
        self.assertEqual((d["art"], d["bekannt"], d["installierbar"]), ("app", False, True))

    def test_installierte_ohne_topic_zuerst(self):
        # Über die Repo-Adresse installiert (unbekannte Quelle): in der Suche ungeprüft, aber vorn und als installiert
        tag, sha = self.veroeffentlichen("eva/rechner", "1.0.0", themen=())
        self.store.details("eva/rechner")
        self.store.installieren("eva/rechner", tag, sha)
        self.gh.leeren()
        self.fake.json("/api/search/repositories", {"total_count": 2, "items": [
            repo_json("max/rechner-lib", ()), repo_json("eva/rechner", (), homepage="https://rechner.example.org/")]})
        erg = self.store.suchen("rechner")
        self.assertEqual([(t["repo"], t["art"], t["installiert"]) for t in erg["treffer"]],
                         [("eva/rechner", "web", {"version": "1.0.0", "tag": "v1.0.0"}),
                          ("max/rechner-lib", "projekt", None)])
        self.assertEqual(erg["geprueft"], 0)

    def test_suche_ohne_trefferliste(self):
        self.fake.json("/api/search/repositories", {"message": "Validation Failed"})
        with self.assertRaises(ApiError) as cm:
            self.store.suchen("x")
        self.assertEqual(cm.exception.code, "github_error")


class TestInstallieren(StoreTest):
    def test_installieren(self):
        tag, sha = self.veroeffentlichen("max/rechner", "1.0.0")
        self.store.details("max/rechner")
        erg = self.store.installieren("max/rechner", tag, sha.upper())
        self.assertEqual((erg["name"], erg["titel"], erg["version"], erg["vorher"], erg["neu_gestartet"]),
                         ("max-rechner", "Test-App", "1.0.0", None, 0))
        self.assertEqual([(a["name"], a["repo"], a["tag"]) for a in self.apps.liste()],
                         [("max-rechner", "max/rechner", "v1.0.0")])
        self.assertEqual(os.listdir(self.store.laden_dir), [])
        self.assertEqual((self.fake.anzahl("/web/"), self.fake.anzahl("/assets/")), (1, 1))
        self.gh.leeren()
        self.assertEqual(self.store.details("max/rechner")["installiert"], {"version": "1.0.0", "tag": "v1.0.0"})
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("max/rechner", tag, sha)
        self.assertEqual(cm.exception.code, "already_installed")

    def test_nur_was_angezeigt_wurde(self):
        tag, sha = self.veroeffentlichen("max/rechner", "1.0.0")
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("max/rechner", tag, sha)
        self.assertEqual((cm.exception.status, cm.exception.code), (409, "not_shown"))
        self.store.details("max/rechner")
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("max/rechner", tag, "0" * 64)
        self.assertEqual(cm.exception.code, "changed")
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("max/rechner", "v9.9.9", sha)
        self.assertEqual(cm.exception.code, "not_shown")
        for falsch in ("xyz", "g" * 64, "", None):
            with self.assertRaises(ApiError) as cm:
                self.store.installieren("max/rechner", tag, falsch)
            self.assertEqual(cm.exception.status, 400)
        self.jetzt[0] += S.ANGEBOT_ZEIT + 1                                  # nach einer Stunde verfallen
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("max/rechner", tag, sha)
        self.assertEqual(cm.exception.code, "not_shown")
        self.assertEqual(self.fake.anzahl("/web/"), 0)                     # nie etwas geladen
        self.nichts_installiert()

    def test_falsche_pruefsumme(self):
        tag, sha = self.veroeffentlichen("max/rechner", "1.0.0", digest="a" * 64)    # GitHub nennt eine andere
        self.assertTrue(self.store.details("max/rechner")["installierbar"])
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("max/rechner", tag, sha)
        self.assertEqual((cm.exception.status, cm.exception.code), (422, "bad_package"))
        self.assertIn("Prüfsumme stimmt nicht", cm.exception.message)
        self.nichts_installiert()
        self.assertFalse(os.path.exists(os.path.join(self.state, "apps", "max-rechner")))

    def test_download_auf_fremden_host(self):
        fremd = self.fremder_server()
        tag, sha = self.veroeffentlichen("max/rechner", "1.0.0", download=fremd.basis + "/x")
        self.store.details("max/rechner")
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("max/rechner", tag, sha)
        self.assertEqual((cm.exception.status, cm.exception.code), (502, "github_error"))
        self.assertIn("nicht erlaubtem Host", cm.exception.message)
        self.assertEqual(fremd.abfragen, [])
        self.nichts_installiert()

    def test_manifest_im_paket_weicht_ab(self):
        tag, sha = self.veroeffentlichen("max/rechner", "1.0.0", paket_manifest={"domains": ["evil.example"]},
                                         repo_manifest={"domains": ["api.example.org"]})
        self.assertEqual(self.store.details("max/rechner")["manifest"]["domains"], ["api.example.org"])
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("max/rechner", tag, sha)
        self.assertEqual(cm.exception.code, "bad_package")
        self.assertIn("weicht vom angezeigten Manifest ab (domains)", cm.exception.message)
        self.nichts_installiert()

    def test_aktualisieren_und_tauschen(self):
        alt_tag, alt_sha = self.veroeffentlichen("max/rechner", "1.0.0")
        self.store.details("max/rechner")
        self.store.installieren("max/rechner", alt_tag, alt_sha)
        with self.assertRaises(ApiError) as cm:
            self.store.aktualisieren("max-rechner")
        self.assertEqual(cm.exception.code, "up_to_date")
        self.veroeffentlichen("max/rechner", "1.1.0")                       # neues Release
        self.gh.leeren()
        d = self.store.details("max/rechner")
        self.assertEqual((d["release"]["tag"], d["installiert"]["version"]), ("v1.1.0", "1.0.0"))
        erg = self.store.aktualisieren("max-rechner")
        self.assertEqual((erg["version"], erg["vorher"]), ("1.1.0", "1.0.0"))
        # Zurück, dann wieder aktualisieren: das Paket liegt noch da -> tauschen statt laden
        self.apps.zuruecksetzen("max-rechner")
        n = self.fake.anzahl("/web/")
        erg = self.store.aktualisieren("max-rechner")
        self.assertEqual((erg["version"], erg["vorher"], erg["getauscht"]), ("1.1.0", "1.0.0", True))
        self.assertEqual(self.fake.anzahl("/web/"), n)
        with self.assertRaises(ApiError) as cm:
            self.store.aktualisieren("gibt-es-nicht")
        self.assertEqual(cm.exception.status, 404)

    def test_neustart_nur_bei_update(self):
        core = mock.Mock()
        core.app_neu_starten.return_value = 1
        store = S.Store(self.gh, self.apps, self.store.laden_dir, core=core, uhr=lambda: self.jetzt[0])
        tag, sha = self.veroeffentlichen("max/rechner", "1.0.0")
        store.details("max/rechner")
        self.assertEqual(store.installieren("max/rechner", tag, sha)["neu_gestartet"], 0)
        core.app_neu_starten.assert_not_called()
        self.assertEqual(core.notify.call_count, 1)
        self.veroeffentlichen("max/rechner", "1.1.0")
        self.gh.leeren()
        store.details("max/rechner")
        self.assertEqual(store.aktualisieren("max-rechner")["neu_gestartet"], 1)
        core.app_neu_starten.assert_called_once_with("max-rechner")

    def test_gleiche_version_anderer_inhalt(self):
        tag, sha = self.veroeffentlichen("max/rechner", "1.0.0")
        self.store.details("max/rechner")
        self.store.installieren("max/rechner", tag, sha)
        tag2, sha2 = self.veroeffentlichen("max/rechner", "1.0.0", paket_manifest={"name": "Anders"})
        self.gh.leeren()
        self.store.details("max/rechner")
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("max/rechner", tag2, sha2)
        self.assertEqual(cm.exception.code, "version_exists")
        self.assertEqual(self.fake.anzahl("/web/"), 1)

    def test_kennung_schon_vergeben(self):
        t1, s1 = self.veroeffentlichen("foo-bar/baz", "1.0.0")
        self.store.details("foo-bar/baz")
        self.store.installieren("foo-bar/baz", t1, s1)
        t2, s2 = self.veroeffentlichen("foo/bar-baz", "1.0.0")
        self.assertIsNone(self.store.details("foo/bar-baz")["installiert"])
        with self.assertRaises(ApiError) as cm:
            self.store.installieren("foo/bar-baz", t2, s2)
        self.assertEqual(cm.exception.code, "app_conflict")
        self.assertEqual(self.fake.anzahl("/web/foo/bar-baz"), 0)

    def test_eine_installation_zur_zeit(self):
        tag, sha = self.veroeffentlichen("max/rechner", "1.0.0")
        self.store.details("max/rechner")
        with self.store._laden:
            with self.assertRaises(ApiError) as cm:
                self.store.installieren("max/rechner", tag, sha)
        self.assertEqual(cm.exception.code, "busy")
        self.assertEqual(self.store.installieren("max/rechner", tag, sha)["version"], "1.0.0")

    def test_reste_beim_start(self):
        laden = self.store.laden_dir
        with open(os.path.join(laden, "paket-x.zip"), "wb") as f:
            f.write(b"halb")
        os.symlink("/etc/passwd", os.path.join(laden, "link"))
        os.mkdir(os.path.join(laden, "ordner"))
        os.chmod(laden, 0o755)
        S.Store(self.gh, self.apps, laden)
        self.assertEqual(sorted(os.listdir(laden)), ["ordner"])
        self.assertEqual(stat.S_IMODE(os.stat(laden).st_mode), 0o700)


class TestBefehle(Base):
    def test_befehle_und_fehlerfelder(self):
        reg = commands.build(self.core, None, None)
        with self.assertRaises(ApiError) as cm:
            reg.call("store.suchen", {})
        self.assertEqual(cm.exception.status, 501)
        aufrufe = []

        class Laden:
            def suchen(self, text):
                raise G.limit_fehler(42)

            def details(self, repo):
                return {"repo": repo}

            def installieren(self, repo, release, sha256):
                aufrufe.append((repo, release, sha256))
                return {"name": "a-b"}

            def aktualisieren(self, name):
                raise ApiError(409, "up_to_date", "aktuell", {"code": "nicht-ueberschreiben"})
        api = Api(self.core, None, commands.build(self.core, None, None, store=Laden()))
        st, out = api.handle("POST", "/api/befehle/store.suchen", {}, {"text": "rechner"}, role="shell")
        self.assertEqual((st, out["error"]["code"], out["error"]["warten"]), (429, "rate_limited", 42))
        st, out = api.handle("POST", "/api/befehle/app.aktualisieren", {}, {"name": "a-b"}, role="shell")
        self.assertEqual((st, out["error"]["code"]), (409, "up_to_date"))       # Zusatzfelder ersetzen nichts
        args = {"repo": "a/b", "release": "v1.0.0", "sha256": "0" * 64}
        self.assertEqual(api.handle("POST", "/api/befehle/app.installieren", {}, args, role="shell")[0], 200)
        self.assertEqual(aufrufe, [("a/b", "v1.0.0", "0" * 64)])
        for rolle in ("suche", "dateien", "einstellungen", "notizen", "sperre", "einrichtung", "vorlage", "rechner"):
            for befehl in ("store.suchen", "app.installieren"):
                self.assertEqual(api.handle("POST", "/api/befehle/" + befehl, {}, args, role=rolle)[0], 403,
                                 (rolle, befehl))
        for falsch in ({"text": "x" * (S.MAX_SUCHTEXT + 1)}, {"text": ""}, {"text": "a" + chr(0)}):
            self.assertEqual(api.handle("POST", "/api/befehle/store.suchen", {}, falsch, role="shell")[0], 400)
        for falsch in (dict(args, sha256="0" * 65), dict(args, release="v" * 41), {"repo": "a/b"}):
            self.assertEqual(api.handle("POST", "/api/befehle/app.installieren", {}, falsch, role="shell")[0], 400)
        self.assertEqual(len(aufrufe), 1)

    def test_web_oeffnen(self):
        gefragt = []

        class Laden:
            def web_adresse(self, repo, ziel):
                gefragt.append((repo, ziel))
                if repo == "a/fehlt":
                    raise ApiError(409, "not_shown", "nicht gezeigt")
                return "https://notiz.example.org/" if ziel == "webseite" else "https://github.com/" + repo
        api = Api(self.core, None, commands.build(self.core, None, None, store=Laden()))
        st, out = api.handle("POST", "/api/befehle/store.web_oeffnen", {}, {"repo": "a/b"}, role="store")
        self.assertEqual(st, 200, out)
        st, out = api.handle("POST", "/api/befehle/store.web_oeffnen", {}, {"repo": "a/b", "ziel": "github"},
                             role="store")
        self.assertEqual(st, 200, out)
        self.map_all()
        urls = sorted(t["url"] for t in self.core.tile_list())
        self.assertEqual(urls, ["https://github.com/a/b", "https://notiz.example.org/"])
        self.assertEqual(gefragt, [("a/b", "webseite"), ("a/b", "github")])
        st, out = api.handle("POST", "/api/befehle/store.web_oeffnen", {}, {"repo": "a/fehlt"}, role="store")
        self.assertEqual((st, out["error"]["code"]), (409, "not_shown"))
        st, out = api.handle("POST", "/api/befehle/store.web_oeffnen", {}, {"repo": "a/b", "ziel": "datei"},
                             role="store")
        self.assertEqual(st, 400)
        # Eine URL nimmt der Befehl nicht an: Die Seite kann nur öffnen, was der Daemon gezeigt hat
        st, out = api.handle("POST", "/api/befehle/store.web_oeffnen", {},
                             {"repo": "a/b", "url": "https://boese.example.org/"}, role="store")
        self.assertEqual(st, 400)
        for rolle in ("suche", "dateien", "einstellungen", "notizen", "inbox", "rechner"):
            st, _ = api.handle("POST", "/api/befehle/store.web_oeffnen", {}, {"repo": "a/b"}, role=rolle)
            self.assertEqual(st, 403, rolle)
        self.assertEqual(len(self.core.tile_list()), 2)


if __name__ == "__main__":
    unittest.main()
