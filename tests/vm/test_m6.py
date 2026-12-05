#!/usr/bin/env python3
"""M6: Arbeitsräume speichern und laden, mit Schema-Prüfung. Als root in der VM."""
import json
import os
import pwd
import stat
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (PORT, TEST, check, ctl, finish, http, info, restart_service, screenshot,  # noqa: E402
                 shell_token, start_probe_server, state, tiles, unpainted_tiles, wait_painted,
                 wait_tile_rect, wait_until)

WSDIR = "/home/one/.local/state/onehumanity-os/workspaces"
ONE = pwd.getpwnam("one")


def layout_of(output="HEADLESS-1"):
    return [o["layout"] for o in state()["outputs"] if o["name"] == output][0]


def summary():
    return sorted((t["url"], t["output"], t["stored_slot"]) for t in tiles().values())


def put_file(name, content):
    os.makedirs(WSDIR, mode=0o700, exist_ok=True)
    path = os.path.join(WSDIR, name + ".json")
    with open(path, "wb") as f:
        f.write(content if isinstance(content, bytes) else content.encode())
    os.chown(path, ONE.pw_uid, ONE.pw_gid)
    os.chmod(path, 0o600)


def close_all():
    for tid in list(tiles()):
        ctl("close", tid)
    wait_until(lambda: not tiles(), 10)


def main():
    print("M6 – Arbeitsräume")
    start_probe_server()
    for f in os.listdir(WSDIR) if os.path.isdir(WSDIR) else []:
        os.unlink(os.path.join(WSDIR, f))
    # Altes Verzeichnis aus dem Arbeitstitel "Raster-OS": wird beim Start einmalig übernommen.
    old = "/var/lib/raster/workspaces"
    os.makedirs(old, mode=0o700, exist_ok=True)
    os.chown("/var/lib/raster", ONE.pw_uid, ONE.pw_gid)
    os.chown(old, ONE.pw_uid, ONE.pw_gid)
    with open(os.path.join(old, "altraum.json"), "w") as f:
        json.dump({"version": 1, "outputs": [{"name": "HEADLESS-1", "layout": "full",
                                              "tiles": [{"url": TEST + "/E.html", "slot": 0}]}]}, f)
    os.chown(os.path.join(old, "altraum.json"), ONE.pw_uid, ONE.pw_gid)
    restart_service()
    check("alter Zustand migriert (Datei im neuen Verzeichnis, altes Verzeichnis leer und entfernt)",
          os.path.exists(os.path.join(WSDIR, "altraum.json")) and not os.path.exists(old))
    rc, out = ctl("workspace", "load", "altraum")
    check("migrierter Arbeitsraum lädt", rc == 0 and out.get("tiles") == 1, out)
    os.unlink(os.path.join(WSDIR, "altraum.json"))
    close_all()

    ctl("layout", "quarters")
    ids = [ctl("open", TEST + "/%s.html" % c)[1]["id"] for c in "ABC"]
    wait_until(lambda: all(t["ready"] for t in tiles().values()), 15)
    want = summary()
    rc, out = ctl("workspace", "save", "arbeit")
    check("Arbeitsraum per onectl gespeichert", rc == 0 and out == {"saved": "arbeit"}, out)
    path = os.path.join(WSDIR, "arbeit.json")
    st = os.stat(path)
    check("Datei arbeit.json: Rechte 0600, Eigentümer one",
          stat.S_IMODE(st.st_mode) == 0o600 and st.st_uid == ONE.pw_uid, oct(st.st_mode))
    check("Verzeichnis: Rechte 0700", stat.S_IMODE(os.stat(WSDIR).st_mode) == 0o700)
    with open(path) as f:
        saved = json.load(f)
    rc, exported = ctl("workspace", "export")
    check("Datei entspricht dem Export", saved == exported, (saved, exported))
    check("Datei enthält Layout und Felder",
          saved["outputs"][0]["layout"] == "quarters" and [t["slot"] for t in saved["outputs"][0]["tiles"]] == [0, 1, 2])
    rc, out = ctl("workspace", "list")
    check("Liste enthält arbeit", out == {"workspaces": ["arbeit"]}, out)

    close_all()
    ctl("layout", "full")
    rc, out = ctl("workspace", "load", "arbeit")
    check("Arbeitsraum geladen", rc == 0 and out.get("tiles") == 3, out)
    check("gleiche Kacheln, Ausgaben und Felder wie gespeichert", wait_until(lambda: summary() == want, 10), summary())
    check("Layout wiederhergestellt (quarters)", layout_of() == "quarters")
    new = {t["url"]: t["id"] for t in tiles().values()}
    check("Kacheln sitzen wieder in ihren Feldern (get_tree)",
          wait_tile_rect(new[TEST + "/A.html"], (12, 12, 622, 356)) and wait_tile_rect(new[TEST + "/C.html"], (12, 380, 622, 356)))
    check("Inhalt füllt die Felder", wait_painted(), unpainted_tiles())
    screenshot("m6-1-geladen")

    # Über die Shell-API (Token)
    token = shell_token()
    h = {"Host": "127.0.0.1:%d" % PORT, "X-OneHumanity-Token": token}
    st_, _, body = http("POST", "/api/workspaces/shellraum", h)
    check("Speichern über die Shell-API", st_ == 200 and os.path.exists(os.path.join(WSDIR, "shellraum.json")), body)
    st_, _, body = http("POST", "/api/workspaces/shellraum/load", h)
    check("Laden über die Shell-API", st_ == 200, body)
    st_, _, _ = http("POST", "/api/workspaces/shellraum/load", {"Host": "127.0.0.1:%d" % PORT})
    check("Laden ohne Token -> 401", st_ == 401)
    st_, _, _ = http("POST", "/api/workspaces/x", dict(h, Origin="http://127.0.0.1:8099"))
    check("Speichern von fremdem Origin -> 403", st_ == 403 and not os.path.exists(os.path.join(WSDIR, "x.json")))

    # Ungültige Dateien
    print("M6 – ungültige Arbeitsräume")
    before = summary()
    bad = dict(json.loads(json.dumps(saved)))
    cases = {
        "schema-file": json.dumps({"version": 1, "outputs": [{"name": "HEADLESS-1", "layout": "full",
                                   "tiles": [{"url": "file:///etc/shadow", "slot": 0}]}]}),
        "schema-js": json.dumps({"version": 1, "outputs": [{"name": "HEADLESS-1", "layout": "full",
                                 "tiles": [{"url": "javascript:alert(1)", "slot": 0}]}]}),
        "api-selbst": json.dumps({"version": 1, "outputs": [{"name": "HEADLESS-1", "layout": "full",
                                  "tiles": [{"url": "http://127.0.0.1:%d/" % PORT, "slot": 0}]}]}),
        "kein-json": "{ das ist kein json",
        "version-2": json.dumps(dict(bad, version=2)),
        "fremder-schluessel": json.dumps(dict(bad, befehl="rm -rf /")),
        "doppelt": '{"version": 1, "version": 1, "outputs": []}',
        "position-zu-gross": json.dumps({"version": 1, "outputs": [{"name": "HEADLESS-1", "layout": "halves",
                                         "tiles": [{"url": "https://a.example/", "slot": 16}]}]}),
        "zu-gross": b"{" + b" " * (70 * 1024) + b"}",
        "kein-utf8": b"\xff\xfe\x00",
        "ausgabe-pfad": json.dumps({"version": 1, "outputs": [{"name": "../../etc", "layout": "full", "tiles": []}]}),
    }
    for name, content in cases.items():
        put_file(name, content)
        rc, out = ctl("workspace", "load", name)
        err = (out or {}).get("error", {})
        check("abgelehnt: %s" % name, rc != 0 and err.get("code") == "bad_workspace", out)
        if name == "schema-file":
            info("Meldung: " + err.get("message", ""))
            check("Meldung nennt die Stelle (outputs[0].tiles[0].url)", "outputs[0].tiles[0].url" in err.get("message", ""))
    check("Zustand nach abgelehnten Dateien unverändert", summary() == before, summary())

    # Import per CLI (Datei außerhalb des Zustandsverzeichnisses) und PUT über HTTP
    imp = "/var/tmp/import-boese.json"
    with open(imp, "w") as f:
        f.write(cases["schema-file"])
    os.chmod(imp, 0o644)
    rc, out = ctl("workspace", "import", imp)
    check("Import mit file:-URL abgelehnt", rc != 0 and (out or {}).get("error", {}).get("code") == "bad_workspace", out)
    st_, _, body = http("PUT", "/api/workspace", dict(h, **{"Content-Type": "application/json"}), cases["schema-js"].encode())
    check("PUT über Shell-API mit javascript:-URL abgelehnt", st_ == 400 and b"bad_workspace" in body, body)
    for n in ("../etc/passwd", "a%2Fb", ".versteckt"):
        rc, out = ctl("workspace", "load", n)
        check("ungültiger Name abgelehnt: %r" % n, rc != 0, out)

    # Überlebt Neustart des Dienstes
    restart_service()
    rc, out = ctl("workspace", "list")
    check("gespeicherte Arbeitsräume überleben den Neustart", "arbeit" in out.get("workspaces", []), out)
    rc, out = ctl("workspace", "load", "arbeit")
    check("nach Neustart geladen", rc == 0 and wait_until(lambda: summary() == want, 10), summary())
    # Aufräumen: absichtlich ungültige Testdateien nicht liegen lassen
    for name in list(cases) + ["shellraum"]:
        path = os.path.join(WSDIR, name + ".json")
        if os.path.exists(path):
            os.unlink(path)
    finish()


if __name__ == "__main__":
    main()
