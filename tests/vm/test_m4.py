#!/usr/bin/env python3
"""M4: Daemon, Sway-Adapter, System-API, Shell, Sicherheit. Läuft als root in der VM.

Seit 21.12. (PLAN.md 3zj: „höchstens ein Plus“) beginnt ein leerer Bildschirm mit Voll, und jedes neue Fenster ohne
freies Feld lässt die Ansicht wachsen (Voll, Hälften, Spalten …). Einen weiteren Desktop gibt es, wenn sie nicht
wachsen kann oder wenn man selbst eine kleinere Aufteilung wählt; hier: Hälften mit drei Fenstern."""
import os
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (PORT, RT, SERVICE, TEST, bad, check, ctl, finish, http, info, ok, reports,  # noqa: E402
                 restart_service, screenshot, sh, unpainted_tiles, wait_painted, shell_token, leisten, start_probe_server,
                 state, suche_pid, tiles, visible_overlaps, wait_tile_rect, wait_until, window_of_tile, windows)

H = 52  # Höhe der Leiste (Dock) am unteren Rand
SHELL = (0, 800 - H, 1280, H)
# Fläche darüber: (0, 0, 1280, 748), Abstand 12 px rundum und zwischen Kacheln
HALF_L = (12, 12, 622, 724)
HALF_R = (646, 12, 622, 724)
QUARTERS = [(12, 12, 622, 356), (646, 12, 622, 356), (12, 380, 622, 356), (646, 380, 622, 356)]
COLUMNS = [(12, 12, 410, 724), (434, 12, 411, 724), (857, 12, 411, 724)]
FULL = (12, 12, 1256, 724)
WL = {"WAYLAND_DISPLAY": RT + "/wayland-1"}


def key(*args):
    # Wie in test_e4: Die erste Taste einer neuen wtype-Tastatur ging gelegentlich verloren (5.12.: "ttp://…"
    # statt "http://…"). Vorweg eine harmlose Umschalttaste und eine kurze Pause.
    sh(["wtype", "-P", "Shift_L", "-p", "Shift_L", "-s", "150"] + list(args), user="one", env=WL, check_rc=True)


def layout_of(output="HEADLESS-1"):
    return [o["layout"] for o in state()["outputs"] if o["name"] == output][0]


def journal_since(t0):
    return sh(["journalctl", "-u", SERVICE, "-o", "cat", "--since", "@%d" % int(t0)])[1]


def wayland_der_seiten():
    """Erreichen die Seitenprozesse Sway (10.12., PLAN.md 3s)? Sucht in ihrer Sicht von /run und /tmp den Socket der
    Sitzung (gleiches Inode, also auch unter anderem Namen) und in ihrem Netz-Namespace eine Verbindung zu Sway: Die
    Sockets einer Verbindung liegen im Namespace des Clients, auch der von Sway (gesehen bei mpv). Gibt die PIDs, die
    Funde und die PIDs mit Verbindung zurück."""
    sitzung = os.stat(WL["WAYLAND_DISPLAY"])
    seiten, gefunden, verbunden = [], [], []
    for p in sorted(int(x) for x in os.listdir("/proc") if x.isdigit()):
        try:
            with open("/proc/%d/comm" % p) as f:
                if f.read().strip() != "WPEWebProcess":
                    continue
        except OSError:
            continue
        seiten.append(p)
        for wurzel in ("/run", "/tmp"):
            for ordner, _unter, dateien in os.walk("/proc/%d/root%s" % (p, wurzel)):
                for n in dateien:
                    try:
                        s = os.lstat(os.path.join(ordner, n))
                    except OSError:
                        continue
                    if stat.S_ISSOCK(s.st_mode) and (s.st_dev, s.st_ino) == (sitzung.st_dev, sitzung.st_ino):
                        gefunden.append((p, os.path.join(ordner, n)))
        if os.readlink("/proc/%d/ns/net" % p) == os.readlink("/proc/1/ns/net"):
            gefunden.append((p, "Netz-Namespace des Systems"))     # dann trüge die Suche unten nicht
        elif '"sway"' in sh(["nsenter", "-t", str(p), "-n", "--", "ss", "-xpn"])[1]:
            verbunden.append(p)
    return seiten, gefunden, verbunden


def main():
    t0 = time.time() - 1
    print("M4 – Daemon, API, Shell")
    # Zeitmarke für "nichts im Home geschrieben" (vorher /etc/hostname – zu früh bei frischer VM).
    marker = "/var/tmp/onehumanity-os-m4-start"
    open(marker, "w").close()
    start_probe_server()
    restart_service()

    # --- Shell --------------------------------------------------------------
    sw = leisten()
    check("Leiste unten auf HEADLESS-1 %s" % (SHELL,),
          len(sw) == 1 and sw[0]["rect"] == SHELL and sw[0]["output"] == "HEADLESS-1", sw)
    check("Shell hat die API mit Token erreicht",
          wait_until(lambda: "Erste Shell-Anfrage" in journal_since(t0), 15))

    # --- Kacheln öffnen: ins freie Feld, sonst wächst die Ansicht ---------------
    check("leerer Bildschirm: Voll", layout_of() == "full", layout_of())
    rc, a = ctl("open", TEST + "/A.html")
    check("Kachel A geöffnet", rc == 0 and a.get("slot") == 0, a)
    check("A füllt die Fläche %s" % (FULL,), wait_tile_rect(a["id"], FULL))
    rc, b = ctl("open", TEST + "/B.html")
    check("Kachel B: Die Ansicht wächst auf Hälften, A links %s, B rechts %s" % (HALF_L, HALF_R),
          rc == 0 and wait_tile_rect(a["id"], HALF_L) and wait_tile_rect(b["id"], HALF_R), b)
    check("Inhalt füllt die Felder (Pixelprüfung)", wait_painted(), unpainted_tiles())
    screenshot("m4-1-haelften")

    rc, c = ctl("open", TEST + "/C.html")
    check("Kachel C (Hälften voll): Die Ansicht wächst auf Spalten, A links, C in der Mitte, B rechts",
          rc == 0 and wait_until(lambda: layout_of() == "columns", 5) and wait_tile_rect(a["id"], COLUMNS[0])
          and wait_tile_rect(c["id"], COLUMNS[1]) and wait_tile_rect(b["id"], COLUMNS[2]), (c, layout_of()))

    # Selbst gewählt kleiner: Hälften mit drei Fenstern, B (zuletzt rechts) auf einem eigenen Desktop
    ctl("layout", "halves")
    ctl("focus", b["id"])
    check("Hälften selbst gewählt: B auf einem eigenen Desktop, über die ganze Fläche",
          wait_until(lambda: layout_of() == "halves", 5) and wait_tile_rect(b["id"], FULL), tiles().get(b["id"]))
    wa, wc = window_of_tile(a["id"]), window_of_tile(c["id"])
    check("Desktop 1 (A, C) liegt im Scratchpad (nicht sichtbar)", wa and wa["scratch"] and wc and wc["scratch"],
          (wa, wc))
    check("keine zwei sichtbaren Fenster überlappen", not visible_overlaps(), visible_overlaps())
    check("jede Kachel ist ein eigener Prozess",
          len({w["pid"] for w in windows()}) == len(windows()))
    # Aktiv wieder C (zuletzt geöffnet): Die Suche unten ersetzt die aktive Kachel, und B (t2) muss bleiben, die Probe
    # der API versucht später, t2 zu schließen
    ctl("focus", c["id"])

    # --- Layout per CLI, Tastenkürzel, Shell-API ------------------------------
    ctl("layout", "quarters")
    check("Layout quarters per onectl: ein Desktop, A C B in der Reihenfolge", layout_of() == "quarters"
          and wait_tile_rect(a["id"], QUARTERS[0]) and wait_tile_rect(c["id"], QUARTERS[1])
          and wait_tile_rect(b["id"], QUARTERS[2]))
    check("nach Layoutwechsel keine Überlappung", not visible_overlaps(), visible_overlaps())
    check("Viertel: Inhalt füllt die Felder (Pixelprüfung)", wait_painted(), unpainted_tiles())
    screenshot("m4-2-viertel")

    key("-M", "logo", "-M", "ctrl", "4", "-m", "ctrl", "-m", "logo")
    check("Tastenkürzel Super+Strg+4 -> columns", wait_until(lambda: layout_of() == "columns", 5)
          and wait_tile_rect(a["id"], COLUMNS[0]))
    key("-M", "ctrl", "-M", "alt", "1", "-m", "alt", "-m", "ctrl")
    check("Tastenkürzel Strg+Alt+1 -> full", wait_until(lambda: layout_of() == "full", 5))
    def visible():
        return [w for w in windows() if not w["scratch"] and w["rect"] != SHELL and w["pid"] != suche_pid()]
    wait_until(lambda: [w["rect"] for w in visible()] == [FULL], 5)  # Layout-Wechsel braucht einen Moment in Sway
    vis = visible()
    check("full: genau eine Kachel sichtbar, Vollfläche", len(vis) == 1 and vis[0]["rect"] == FULL, vis)

    token = shell_token()
    hdr = {"X-OneHumanity-Token": token, "Content-Type": "application/json", "Host": "127.0.0.1:%d" % PORT}
    st, _, body = http("POST", "/api/outputs/HEADLESS-1/layout", hdr, b'{"layout": "halves"}')
    check("Layout per Shell-API (Token) -> halves", st == 200 and wait_until(lambda: layout_of() == "halves", 5), body)
    check("nach Layoutfolge columns->full->halves: Inhalt füllt die Felder (Pixelprüfung)", wait_painted(), unpainted_tiles())

    # --- URL tippen (in der zentralen Suche; die Leiste hat kein Adressfeld mehr) ----
    n_before = len(tiles())
    key("-P", "Super_L", "-p", "Super_L")
    wait_until(lambda: state().get("suche_offen"), 5)
    time.sleep(0.5)
    key(TEST + "/D.html")
    time.sleep(0.8)
    key("-k", "Return")
    # Regel vom 6.12. (PLAN 3k, Punkt 3): Enter ersetzt die aktive Kachel; die alte schließt, sobald die neue läuft.
    def d_ersetzt():
        alle = tiles()
        d = [t for t in alle.values() if t["url"].endswith("/D.html")]
        return d if d and len(alle) == n_before else None
    d = wait_until(d_ersetzt, 10)
    check("URL in der Suche eingetippt -> Kachel D ersetzt die aktive Kachel", d and len(tiles()) == n_before, tiles())
    if d:
        check("Kachel D ist sichtbar platziert", wait_until(lambda: (window_of_tile(d[0]["id"]) or {}).get("scratch") is False, 10))
    check("nach Shell-Eingabe: Inhalt füllt die Felder (Pixelprüfung)", wait_painted(), unpainted_tiles())
    screenshot("m4-3-shell-eingabe")

    # --- Kachel schließen ----------------------------------------------------
    w = window_of_tile(a["id"])
    rc, _ = ctl("close", a["id"])
    gone = wait_until(lambda: not os.path.exists("/proc/%d" % w["pid"]), 10) if w else False
    check("Kachel schließen beendet den Prozess", rc == 0 and gone)
    check("Profil der Kachel ist gelöscht", wait_until(lambda: not os.path.exists(RT + "/profiles/tile-" + a["id"]), 5))

    # === Sicherheit ==========================================================
    print("M4 – Sicherheit")
    n = len(tiles())
    for url in ["file:///etc/passwd", "file://localhost/etc/passwd", "javascript:alert(1)",
                "data:text/html,<b>x</b>", "about:blank", "ftp://example.org/", "view-source:http://example.org/",
                "http://127.0.0.1:%d/" % PORT, "http://localhost:%d/api/state" % PORT, " http://example.org"]:
        rc, out = ctl("open", url)
        code = (out or {}).get("error", {}).get("code")
        check("onectl lehnt ab: %r" % url, rc != 0 and code == "bad_url", out)
        st, _, body = http("POST", "/api/tiles", hdr, ('{"url": "%s"}' % url.replace('"', '\\"')).encode())
        check("Shell-API lehnt ab: %r" % url, st == 400 and b"bad_url" in body, body)
    check("keine Kachel durch abgelehnte URLs entstanden", len(tiles()) == n)

    # Shell-Injektion: Sonderzeichen in der URL werden nie von einer Shell ausgewertet
    marker = "/tmp/onehumanity-os-pwned"
    rc, inj = ctl("open", TEST + "/E.html?x=$(touch${IFS}%s)&y=`id`;rm" % marker)
    time.sleep(3)
    found = sh(["sh", "-c", "ls /tmp/onehumanity-os-pwned /tmp/systemd-private-*/tmp/onehumanity-os-pwned 2>/dev/null"])[1]
    check("Sonderzeichen in URL lösen keine Shell-Befehle aus", rc == 0 and not found, (inj, found))
    if rc == 0:
        ctl("close", inj["id"])

    # TCP-API: Token, Host, Origin
    base = {"Host": "127.0.0.1:%d" % PORT}
    layout_vorher = layout_of()     # Spalten: Für E wuchs die Ansicht, und mit einem freien Feld bleibt sie so
    cases = [
        ("ohne Token -> 401", "GET", "/api/state", {}, 401),
        ("falsches Token -> 401", "GET", "/api/state", {"X-OneHumanity-Token": "A" * len(token)}, 401),
        ("Token mit Präfix -> 401", "GET", "/api/state", {"X-OneHumanity-Token": token[:-1]}, 401),
        ("richtiges Token -> 200", "GET", "/api/state", {"X-OneHumanity-Token": token}, 200),
        ("fremder Host (DNS-Rebinding) -> 403", "GET", "/api/state", {"X-OneHumanity-Token": token, "Host": "evil.example:%d" % PORT}, 403),
        ("Host localhost -> 403", "GET", "/api/state", {"X-OneHumanity-Token": token, "Host": "localhost:%d" % PORT}, 403),
        ("fremder Origin -> 403", "GET", "/api/state", {"X-OneHumanity-Token": token, "Origin": "http://127.0.0.1:8099"}, 403),
        ("Origin null -> 403", "GET", "/api/state", {"X-OneHumanity-Token": token, "Origin": "null"}, 403),
        ("Sec-Fetch-Site cross-site -> 403", "GET", "/api/state", {"X-OneHumanity-Token": token, "Sec-Fetch-Site": "cross-site"}, 403),
        ("eigener Origin -> 200", "GET", "/api/state", {"X-OneHumanity-Token": token, "Origin": "http://127.0.0.1:%d" % PORT}, 200),
        ("CORS-Preflight -> 403", "OPTIONS", "/api/tiles", {"Origin": "http://127.0.0.1:8099"}, 403),
        ("POST text/plain -> 415", "POST", "/api/outputs/HEADLESS-1/layout", {"X-OneHumanity-Token": token, "Content-Type": "text/plain"}, 415),
        ("Shell-Seite ohne Token -> 200", "GET", "/", {}, 200),
        ("Shell-Seite mit fremdem Host -> 403", "GET", "/", {"Host": "evil.example"}, 403),
    ]
    for name, method, path, h, want in cases:
        hh = dict(base)
        hh.update(h)
        body = b'{"layout": "full"}' if method == "POST" else None
        st, _, _ = http(method, path, hh, body)
        check("TCP: " + name, st == want, "Status %s" % st)
    check("Layout durch abgelehntes POST unverändert", layout_of() == layout_vorher, (layout_vorher, layout_of()))

    st, headers, page = http("GET", "/", base)
    csp = headers.get("Content-Security-Policy", "")
    check("Shell-Seite: CSP ohne 'unsafe-inline', nur 'self'",
          "script-src 'self'" in csp and "unsafe" not in csp and "default-src 'none'" in csp, csp)
    check("Shell-Seite enthält kein Inline-Script", b"<script>" not in page and b"<script src=" in page)
    check("Token >= 128 Bit (>= 22 Zeichen base64url; hier %d)" % len(token), len(token) >= 43)
    rc, out, _ = sh(["sh", "-c", "pgrep -u one -a -f '^cog .*token='"])
    check("Token steht im URL-Fragment, nicht im Query-String", "#token=" in out and "?token=" not in out)

    rc, out, _ = sh(["ss", "-Hltn"])
    api_listen = [l.split()[3] for l in out.splitlines() if l.split()[3].endswith(":%d" % PORT)]
    check("API lauscht nur auf 127.0.0.1:%d" % PORT, api_listen == ["127.0.0.1:%d" % PORT], api_listen)

    s = os.stat(RT + "/onehumanity-os.sock")
    check("Unix-Socket: Rechte 0600, Eigentümer one",
          stat.S_IMODE(s.st_mode) == 0o600 and s.st_uid == int(sh(["id", "-u", "one"])[1]), oct(s.st_mode))
    rc, out, err = sh(["env", "XDG_RUNTIME_DIR=" + RT, "/usr/local/bin/onectl", "state"], user="admin")
    check("anderer Benutzer (admin) erreicht den Unix-Socket nicht", rc != 0, out[:80])

    # Kachel versucht die API zu erreichen
    t_probe = time.time() - 1
    rc, probe = ctl("open", TEST + "/probe.html")
    rep = wait_until(lambda: reports(), 20)
    if not rep:
        bad("Probe-Kachel hat Ergebnisse gemeldet")
    else:
        r = rep[-1]
        info("Probe: " + ", ".join("%s=%s" % kv for kv in sorted(r.items())))
        leaked = {k: v for k, v in r.items() if v.startswith("ANTWORT:2")}
        check("Kachel bekommt keine erfolgreiche API-Antwort", not leaked, leaked)
        check("Kachel kann Zustand nicht lesen (kein Kachel-JSON in Antworten)",
              not any('"outputs"' in v or '"version"' in v for v in r.values()), r)
    time.sleep(1)
    check("Kachel konnte per API keine Kachel anlegen",
          not [t for t in tiles().values() if "pwned" in t["url"]], list(tiles()))
    check("Kachel konnte per API keine Kachel schließen (%s existiert noch)" % b["id"], b["id"] in tiles())
    j = journal_since(t_probe)
    check("Daemon hat Anfragen der Kachel selbst abgewiesen (bad_origin/no_cors im Log seit Probe)",
          "bad_origin" in j or "no_cors" in j, j[-300:])

    # Sandbox und Profile
    rc, out, _ = sh(["ps", "-u", "one", "-o", "args="])
    check("keine Webview mit --no-sandbox", "--no-sandbox" not in out)
    check("Web-Inhalte laufen in bwrap", "bwrap" in out and "WPEWebProcess" in out)
    seiten, gefunden, verbunden = wayland_der_seiten()
    check("Seitenprozesse (%d WPEWebProcess) ohne Weg zu Wayland: kein Socket der Sitzung in ihrer Sicht, keine "
          "Verbindung zu Sway" % len(seiten), seiten and not gefunden and not verbunden, (seiten, gefunden, verbunden))
    fstype = sh(["stat", "-f", "-c", "%T", RT + "/profiles"])[1].strip()
    check("Profile liegen auf tmpfs (%s)" % fstype, fstype == "tmpfs")
    # Seit Schritt 6 schreibt nur noch der Browser-Cache der Web-Kacheln nach ~/.cache/onehumanity-os/web
    # (je Website ein Ordner) und, seit 6.12., daneben in web-zuletzt die Marke der letzten Benutzung je Website
    # (webcache.py: außerhalb des Ordners, den die Sandbox der Seite beschreiben darf); alles andere im Home bleibt tabu.
    rc, out, _ = sh(["sh", "-c", "find /home/one -mindepth 1 -newer /var/tmp/onehumanity-os-m4-start"
                     " -not -path '/home/one/.local/state/onehumanity-os*' -not -path '/home/one/.cache/onehumanity-os/web/*'"
                     " -not -path '/home/one/.cache/onehumanity-os/web-zuletzt/*'"
                     " -not -path /home/one/.cache -not -path /home/one/.cache/onehumanity-os"
                     " -not -path /home/one/.cache/onehumanity-os/web"
                     " -not -path /home/one/.cache/onehumanity-os/web-zuletzt"
                     " -not -path /home/one/Dateien -not -path /home/one/Dateien/.hochladen"
                     " -not -path '/home/one/Dateien/.hochladen/*' 2>/dev/null | head -5"])
    check("nichts im Home geschrieben (außer Zustandsverzeichnis, Browser-Cache und Upload-Ordnern)", not out.strip(), out)
    # Seit K4 (11.12., dateiwahl.Hochladen) legt der Daemon je Prozess einer Web- oder App-Kachel einen leeren
    # Upload-Ordner ~/Dateien/.hochladen/<zufall> an (cog braucht ihn beim Start für die Sandbox) und löscht ihn mit
    # dem Prozess. Hinein kommt nur, was man in der Auswahl wählt; dieser Test wählt nichts, also bleiben sie leer.
    rc, out, _ = sh(["sh", "-c", "find /home/one/Dateien/.hochladen -mindepth 2 2>/dev/null | head -5"])
    check("Upload-Ordner der Kacheln leer (nichts gewählt)", not out.strip(), out)

    # Fremde Fenster werden nicht geduldet
    sh(["systemd-run", "--quiet", "--uid=one", "--unit=onehumanity-os-fremd", "-p", "PrivateTmp=yes",
        "-E", "HOME=/tmp", "-E", "XDG_RUNTIME_DIR=/tmp",
        "-E", "WAYLAND_DISPLAY=" + RT + "/wayland-1", "cog", "-P", "wl", TEST + "/E.html"])
    time.sleep(6)
    rc, out, _ = sh(["systemctl", "is-active", "onehumanity-os-fremd"])
    check("fremdes Fenster (nicht vom Daemon gestartet) wird geschlossen", out.strip() != "active", out)
    sh(["systemctl", "stop", "onehumanity-os-fremd"])
    sh(["systemctl", "reset-failed", "onehumanity-os-fremd"])
    check("Shell-Log ohne Fehler", "ERROR" not in journal_since(t0))
    finish()


if __name__ == "__main__":
    main()
