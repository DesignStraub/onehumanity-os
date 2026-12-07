#!/usr/bin/env python3
"""F6: Dateien-Kachel. Als root in der VM (Profil dev)."""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (_pixels, check, ctl, finish, http, png, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, state, tastatur_halten, tasten, tiles, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
D = "/home/one/Dateien"
KORB = D + "/.papierkorb"


def key(*args):
    tasten(*args)


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.5)


def dateien_pid():
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/dateien#token="])
    p = out.split()
    return int(p[0]) if p else None


def dateien_token():
    p = dateien_pid()
    if p is None:
        return None
    with open("/proc/%d/cmdline" % p, "rb") as f:
        for a in f.read().split(b"\0"):
            if b"/dateien#token=" in a:
                return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()


def api(method, path, token, body=None):
    h = {"X-OneHumanity-Token": token}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    st, _, raw = http(method, path, h, data)
    try:
        return st, json.loads(raw)
    except ValueError:
        return st, raw


def tile_rect(art):
    for t in tiles().values():
        if t.get("art") == art and t["visible"]:
            r = t["rect"]
            return r["x"], r["y"], r["w"], r["h"]


def vorbereiten():
    for e in os.listdir(D) if os.path.isdir(D) else []:
        p = os.path.join(D, e)
        shutil.rmtree(p) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
    os.makedirs(D + "/Eingang")
    os.makedirs(D + "/Projekt Sonne")
    with open(D + "/Eingang/Brief an Anna.txt", "w") as f:
        f.write("Liebe Anna,\n\nhier der Entwurf.\n")
    with open(D + "/Eingang/Urlaub.png", "wb") as f:
        f.write(png(320, 200, (98, 182, 240)))
    with open(D + "/Eingang/Liste.zip", "wb") as f:      # lässt sich nicht öffnen: die Suche zeigt sie in Dateien
        f.write(b"PK\x05\x06" + b"\0" * 18)
    with open(D + "/Eingang/.versteckt", "w") as f:
        f.write("x")
    os.symlink("/etc/shadow", D + "/Eingang/shadow.txt")
    os.symlink("/etc", D + "/etc")
    os.utime(D + "/Eingang/Urlaub.png", (time.time() - 60, time.time() - 60))   # Brief ist neuer (oben)
    os.utime(D + "/Eingang/Liste.zip", (time.time() - 120, time.time() - 120))
    sh(["chown", "-hR", "one:one", D])


def main():
    print("F6 – Dateien-Kachel")
    vorbereiten()
    start_probe_server()
    restart_service()
    tastatur_halten()     # wie ein echtes Gerät: mit Tastatur, sonst hat die Kachel nie den Fokus
    ctl("befehl", "layout.setzen", "full")
    rc, r = ctl("befehl", "dateien.oeffnen")
    check("dateien.oeffnen öffnet eine Kachel", rc == 0 and r, r)
    check("Dateien-Kachel erscheint", wait_until(lambda: tile_rect("dateien"), 15), tiles())
    p = wait_until(dateien_pid, 10)
    if p:
        with open("/proc/%d/cgroup" % p) as f:
            cg = f.read().strip()
        check("Dateien-Kachel nicht in der Web-cgroup", not cg.endswith("/web"), cg)
    tok = dateien_token()
    check("eigenes Token (≥ 43 Zeichen)", tok is not None and len(tok) >= 43)

    st, out = api("GET", "/api/dateien", tok)
    namen = sorted(d["name"] for d in out.get("dateien", [])) if st == 200 else None
    check("Liste: nur echte Dateien (kein Symlink, nichts Verstecktes)",
          namen == ["Brief an Anna.txt", "Liste.zip", "Urlaub.png"], (st, namen))
    check("Ordner: Eingang zuerst, kein Symlink-Ordner, kein Papierkorb-Ordner",
          out.get("ordner") == ["Eingang", "Projekt Sonne"], out.get("ordner"))
    check("keine Systempfade in der Antwort", "/home/one" not in json.dumps(out))
    for q, was in (("ordner=Eingang&name=shadow.txt", "Symlink"), ("ordner=etc&name=shadow", "Symlink-Ordner"),
                   ("ordner=..&name=etc", ".."), ("ordner=Eingang&name=..%2F..%2F.bashrc", "../"),
                   ("ordner=.papierkorb&name=x.txt", "Papierkorb direkt")):
        st, o = api("GET", "/api/dateien/inhalt?" + q, tok)
        check("Vorschau verweigert: %s (%s)" % (was, st), st in (400, 404) and b"root:" not in json.dumps(o).encode())
    st, o = api("GET", "/api/dateien/inhalt?ordner=Eingang&name=Urlaub.png", tok)
    check("Bildvorschau liefert das PNG", st == 200 and isinstance(o, bytes) and o[:4] == b"\x89PNG", st)
    for method, path, body in (("GET", "/api/state", None), ("POST", "/api/befehle/kachel.oeffnen",
                               {"url": "https://example.org/"}), ("GET", "/api/suche?q=a", None)):
        st, o = api(method, path, tok, body)
        check("Dateien-Token: %s %s verboten (403)" % (method, path), st == 403, st)

    # Echte Klicks und Tasten: Eingang links öffnen, Zeile anklicken -> gewählt; Entf -> Papierkorb.
    # Lage (dateien.css): Seitenleiste 210 px, Baum ab 128 px (Eingang zuerst, Mitte 142), Zeilen ab 130 px, je 34 px
    time.sleep(1.5)
    x, y, w, h = tile_rect("dateien")
    klick(x + 90, y + 142)              # Eingang
    klick(x + 210 + 200, y + 147)       # erste Zeile (nach Namen: Brief an Anna)
    time.sleep(0.8)
    ww, hh, raw = _pixels()
    i = ((y + 147) * ww + x + 210 + 400) * 3
    px = tuple(raw[i:i + 3])
    check("Klick wählt die Zeile (blau hinterlegt)", px[2] > 180 and px[0] < 80, px)
    st, o = api("GET", "/api/dateien/inhalt?ordner=Eingang&name=Brief%20an%20Anna.txt", tok)
    check("Textvorschau liefert den Text", st == 200 and o.get("text", "").startswith("Liebe Anna"), st)
    screenshot("f6-1-vorschau")
    key("-k", "Delete")
    check("Entf legt die Datei in den Papierkorb",
          wait_until(lambda: not os.path.exists(D + "/Eingang/Brief an Anna.txt"), 5))
    im_korb = [e for e in os.listdir(KORB) if not e.endswith(".json")] if os.path.isdir(KORB) else []
    check("Datei liegt in ~/Dateien/.papierkorb", len(im_korb) == 1, im_korb)
    st, out = api("GET", "/api/dateien", tok)
    korb = out.get("papierkorb", [])
    check("Papierkorb-Liste zeigt sie", [e["name"] for e in korb] == ["Brief an Anna.txt"], korb)
    if korb:
        st, o = api("POST", "/api/befehle/datei.wiederherstellen", tok, {"kennung": korb[0]["kennung"]})
        check("Wiederherstellen", st == 200 and os.path.isfile(D + "/Eingang/Brief an Anna.txt"), (st, o))

    # Umbenennen und Verschieben (Befehle der Kachel)
    st, o = api("POST", "/api/befehle/datei.umbenennen", tok, {"ordner": "Eingang", "name": "Brief an Anna.txt",
                                                                  "neu": "../../ausbruch"})
    check("Umbenennen mit ../ abgelehnt", st == 400 and not os.path.exists("/home/one/ausbruch.txt"), st)
    st, o = api("POST", "/api/befehle/datei.verschieben", tok, {"ordner": "Eingang", "name": "Brief an Anna.txt",
                                                                   "ziel": "etc"})
    check("Verschieben in Symlink-Ordner abgelehnt", st == 400 and not os.path.exists("/etc/Brief an Anna.txt"), st)
    st, o = api("POST", "/api/befehle/datei.verschieben", tok, {"ordner": "Eingang", "name": "Brief an Anna.txt",
                                                                   "ziel": "Projekt Sonne"})
    check("Verschieben in ein Projekt", st == 200 and os.path.isfile(D + "/Projekt Sonne/Brief an Anna.txt"), st)

    # Suche findet Dateien: "liste" tippen, Enter -> Kachel zeigt die Datei. Seit 7.12. öffnet Enter Bilder, Text
    # und PDF gleich in einer Ansicht (tests/vm/test_ansicht.py); ein ZIP zeigt weiter die Dateien-Kachel.
    key("-P", "Super_L", "-p", "Super_L")
    check("Suche offen", wait_until(lambda: state().get("suche_offen"), 5))
    time.sleep(0.6)
    key("liste")
    time.sleep(0.8)
    key("-k", "Return")
    check("Suche wählt die Datei in der Kachel aus",
          wait_until(lambda: api("GET", "/api/dateien", tok)[1].get("auswahl") ==
                     {"ordner": "Eingang", "name": "Liste.zip"}, 5))
    check("weiterhin genau eine Dateien-Kachel", len([t for t in tiles().values() if t.get("art") == "dateien"]) == 1)
    time.sleep(1.2)
    screenshot("f6-2-aus-der-suche")

    # Schmale Kachel (Viertel): ohne Seitenleiste (Knopf oben links)
    ctl("befehl", "layout.setzen", "quarters")
    time.sleep(1.5)
    screenshot("f6-3-viertel")

    # Neustart: Dateien-Kachel kommt wieder (ohne Token im Zustand)
    time.sleep(1.5)
    with open("/home/one/.local/state/onehumanity-os/zuletzt.json") as f:
        z = f.read()
    check("zuletzt.json enthält die Dateien-Kachel ohne Token", '"art": "dateien"' in z and tok not in z)
    restart_service(keep_state=True)
    check("nach Neustart wieder eine Dateien-Kachel",
          wait_until(lambda: [t for t in tiles().values() if t.get("art") == "dateien"], 15), tiles())
    restart_service()
    for p in (D + "/Eingang/shadow.txt", D + "/etc", D + "/Eingang/.versteckt"):
        if os.path.lexists(p):
            os.unlink(p)
    finish()


if __name__ == "__main__":
    main()
