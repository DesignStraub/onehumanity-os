#!/usr/bin/env python3
"""Schritt 6: Browser-Cache der Web-Kacheln auf der Platte. Als root in der VM (Profil dev).

Geprüft von außen (Mounts, /proc, Dateien, Zugriffe auf den Testserver, HTTP mit dem Token der Einstellungen):
- ~/.cache ist ein eigener Mount auf der Platte (nicht mehr tmpfs), weiter mit noexec,nosuid,nodev.
- Die erste Kachel einer Website bekommt XDG_CACHE_HOME = ~/.cache/onehumanity-os/web/<sha256(Host)>; Cookies,
  localStorage & Co. (XDG_DATA_HOME) bleiben im Profil auf tmpfs. System-Seiten haben nur den Cache im Profil.
- Kachel zu, Daemon neu gestartet, dieselbe Website wieder auf: das einen Tag cachebare Bild holt WebKit nicht mehr
  vom Server – es kommt aus dem Cache auf der Platte (neuer Prozess, leerer Speicher-Cache).
- Eine zweite Kachel derselben Website gleichzeitig: Cache flüchtig im Profil (holt das Bild selbst).
- Einstellungen (Rolle einstellungen): Zustand mit Größe; leeren (offene Kachel: beim Schließen); aus = neue Kacheln
  nur im Profil und gespeichert in einstellungen.json; wieder an.
"""
import hashlib
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (STATE_DIR, TEST, check, ctl, finish, http, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, wait_until)

H = "/home/one"
WEB = H + "/.cache/onehumanity-os/web"
ORDNER = os.path.join(WEB, hashlib.sha256(b"127.0.0.1").hexdigest()[:32])
SEITE = TEST + "/cache.html"
PROFILE = "/run/onehumanity-os/profiles/"


def hits(pfad):
    with urllib.request.urlopen(TEST + "/hits", timeout=5) as r:
        return sum(1 for h in json.loads(r.read()) if h == pfad)


def cog_pids(fragment):
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*%s" % fragment])
    return [int(p) for p in out.split()]


def umgebung(pid):
    try:
        with open("/proc/%d/environ" % pid, "rb") as f:
            return dict(e.split(b"=", 1) for e in f.read().split(b"\0") if b"=" in e)
    except OSError:
        return {}


def cache_von(pid):
    return umgebung(pid).get(b"XDG_CACHE_HOME", b"").decode()


def eintraege():
    """Gespeicherte Antworten im HTTP-Cache von WebKit (Records), ohne salt."""
    n = 0
    for wurzel, _ordner, dateien in os.walk(os.path.join(ORDNER, "wpe", "WebKitCache")):
        if "Records" in wurzel:
            n += len(dateien)
    return n


def oeffnen():
    vorher = set(cog_pids("cache.html"))
    rc, t = ctl("open", SEITE)
    pid = wait_until(lambda: (set(cog_pids("cache.html")) - vorher or {None}).pop(), 15)
    return t["id"], pid


def schliessen(tid, pid):
    ctl("close", tid)
    return wait_until(lambda: pid not in cog_pids("cache.html"), 15)


def einstellungen_token():
    for pid in cog_pids("/einstellungen#token="):
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            for a in f.read().split(b"\0"):
                if b"/einstellungen#token=" in a:
                    return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()
    return None


def api(method, path, tok, body=None):
    h = {"X-OneHumanity-Token": tok}
    data = None
    if body is not None:
        h["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    st, _, raw = http(method, path, h, data)
    try:
        return st, json.loads(raw or b"{}")
    except ValueError:
        return st, raw


def main():
    print("Schritt 6 – Browser-Cache auf der Platte")
    start_probe_server()
    restart_service()
    ctl("befehl", "cache.schalten", "an=an")

    mi = [l.split() for l in open("/proc/self/mountinfo")]
    m = [l for l in mi if l[4] == H + "/.cache"]
    fstyp = m[-1][m[-1].index("-") + 1] if m else None
    check("~/.cache eigener Mount auf der Platte (nicht tmpfs: %s)" % fstyp, m and fstyp != "tmpfs", m)
    check("~/.cache noexec,nosuid,nodev", m and all(o in m[-1][5].split(",") for o in ("noexec", "nosuid", "nodev")))
    rc, out, _ = sh(["grep", "-c", "^tmpfs /home/one/.cache", "/etc/fstab"])
    check("fstab ohne alte tmpfs-Zeile", out.strip() == "0", out)

    # Sauber beginnen: Cache der Testseite leeren
    ctl("befehl", "cache.leeren")
    wait_until(lambda: not os.path.exists(ORDNER), 10)
    check("Ausgangslage: kein Cache für 127.0.0.1", not os.path.exists(ORDNER))

    # 1) Erste Kachel: Cache auf der Platte, Rest im Profil
    bild0 = hits("/cache.png")
    t1, p1 = oeffnen()
    check("Kachel läuft (cog)", p1 is not None)
    check("XDG_CACHE_HOME = Ordner der Website auf der Platte", cache_von(p1) == ORDNER, cache_von(p1))
    env = umgebung(p1)
    check("XDG_DATA_HOME (Cookies, localStorage) bleibt im Profil auf tmpfs",
          env.get(b"XDG_DATA_HOME", b"").decode().startswith(PROFILE), env.get(b"XDG_DATA_HOME"))
    check("Bild vom Server geholt", wait_until(lambda: hits("/cache.png") > bild0, 20))
    check("WebKit legt die Antwort im Cache auf der Platte ab", wait_until(lambda: eintraege() > 0, 20), eintraege())
    st = os.stat(ORDNER)
    check("Ordner gehört one, 0700", st.st_uid == int(sh(["id", "-u", "one"])[1]) and oct(st.st_mode & 0o777) == "0o700",
          oct(st.st_mode))
    rc, out, _ = sh(["ls", WEB])
    check("Ordnername ohne Klartext (nur Hash)", "127.0.0.1" not in out, out)
    check("Kachel geschlossen", schliessen(t1, p1))
    check("Cache bleibt nach dem Schließen", eintraege() > 0)

    # 2) Daemon neu, dieselbe Website: Bild kommt aus dem Cache
    restart_service()
    bild1, seite1 = hits("/cache.png"), hits("/cache.html")
    t2, p2 = oeffnen()
    check("Seite neu geladen (HTML ohne Cache)", wait_until(lambda: hits("/cache.html") > seite1, 20))
    wait_until(lambda: hits("/cache.png") > bild1, 4)      # Zeit, das Bild zu holen – darf nicht passieren
    check("Bild NICHT erneut vom Server – aus dem Cache auf der Platte", hits("/cache.png") == bild1,
          hits("/cache.png") - bild1)
    screenshot("c6-1-aus-dem-cache")

    # 3) Zweite Kachel derselben Website gleichzeitig: flüchtig
    bild2 = hits("/cache.png")
    t3, p3 = oeffnen()
    check("Zweite Kachel: Cache im eigenen Profil (tmpfs)", cache_von(p3).startswith(PROFILE), cache_von(p3))
    check("Zweite Kachel holt das Bild selbst", wait_until(lambda: hits("/cache.png") > bild2, 20))

    # System-Seite: Cache nur im Profil
    ctl("befehl", "einstellungen.oeffnen", "bereich=suche")
    tok = wait_until(einstellungen_token, 15)
    check("Einstellungen offen (Token)", tok is not None)
    ep = cog_pids("/einstellungen#token=")
    check("System-Seite: Cache nur im Profil", ep and cache_von(ep[0]).startswith(PROFILE), ep and cache_von(ep[0]))

    # 4) Einstellungen: Zustand, leeren
    z = wait_until(lambda: (lambda c: c if c.get("bytes") is not None else None)(
        api("GET", "/api/einstellungen", tok)[1].get("cache", {})), 15)
    check("Zustand: verfügbar, an, Größe gezählt", z and z["verfuegbar"] and z["an"] and z["bytes"] > 0, z)
    check("Zustand: 1 Website, 1 in Benutzung", z and z["websites"] == 1 and z["in_benutzung"] == 1, z)
    wait_until(lambda: False, 2)                            # Seite zeichnet den Zustand
    screenshot("c6-2-einstellungen")
    st_, r = api("POST", "/api/befehle/cache.leeren", tok, {})
    check("cache.leeren mit der Rolle einstellungen", st_ == 200, (st_, r))
    erg = (r or {}).get("result") or (r or {}).get("ergebnis") or r
    check("Offene Kachel: Ordner erst beim Schließen weg", os.path.exists(ORDNER) and
          (erg or {}).get("beim_schliessen") == 1, erg)
    check("Kachel 2 zu", schliessen(t2, p2))
    check("Danach ist der Ordner weg", wait_until(lambda: not os.path.exists(ORDNER), 10))
    check("Kachel 3 zu", schliessen(t3, p3))

    # 5) Aus: nur im Profil, gespeichert; wieder an
    st_, r = api("POST", "/api/befehle/cache.schalten", tok, {"an": "aus"})
    check("cache.schalten aus", st_ == 200, (st_, r))
    with open(os.path.join(STATE_DIR, "einstellungen.json")) as f:
        check("einstellungen.json: browser_cache false", json.load(f).get("browser_cache") is False)
    t4, p4 = oeffnen()
    check("Aus: neue Kachel nur im Profil", cache_von(p4).startswith(PROFILE), cache_von(p4))
    check("Aus: kein Ordner auf der Platte", not os.path.exists(ORDNER))
    schliessen(t4, p4)
    st_, r = api("POST", "/api/befehle/cache.schalten", tok, {"an": "an"})
    check("cache.schalten an", st_ == 200, (st_, r))
    t5, p5 = oeffnen()
    check("Wieder an: Ordner auf der Platte", cache_von(p5) == ORDNER and os.path.isdir(ORDNER), cache_von(p5))
    schliessen(t5, p5)
    st_, r = api("POST", "/api/befehle/cache.schalten", tok, {"an": "vielleicht"})
    check("Ungültiger Wert: 400", st_ == 400, (st_, r))
    info("Cache der Testseite nach dem Test: %d Einträge" % eintraege())
    finish()


if __name__ == "__main__":
    main()
