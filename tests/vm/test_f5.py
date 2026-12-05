#!/usr/bin/env python3
"""F5: Einstellungs-Dienst und Einstellungs-Kachel. Als root in der VM (Profil dev).

Geprüft: Dienst als root, Socket nur für one (Rechte + Peer-UID), Ton über die QEMU-HDA-Karte,
Suchmaschine, Kachel mit eigenem Token. Nicht geprüft (keine Hardware in der VM): Helligkeit, WLAN;
Energie wird nicht ausgelöst (würde die VM neu starten) – nur per Unit-Test.
"""
import json
import os
import re
import socket
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (check, ctl, finish, http, info, restart_service, screenshot, sh,  # noqa: E402
                 start_probe_server, tiles, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
SOCK = "/run/onehumanity-os-einstellungen/dienst.sock"


def lautstaerke():
    rc, out, _ = sh(["amixer", "-M", "sget", "Master"])
    m = re.search(r"\[(\d+)%\](?:.*\[(on|off)\])?", out)
    return (int(m.group(1)), m.group(2)) if m else (None, None)


def als(uid_name, anfrage):
    """Verbindet sich als Benutzer mit dem Dienst-Socket. Rückgabe: Antwort oder Fehlertext."""
    code = ("import socket,sys\ns=socket.socket(socket.AF_UNIX)\n"
            "try:\n s.connect(%r)\nexcept OSError as e:\n print('FEHLER', e.errno); sys.exit()\n"
            "s.sendall(%r)\nprint(s.makefile().readline().strip())" % (SOCK, anfrage))
    args = ["python3", "-c", code]
    if uid_name != "root":
        args = ["runuser", "-u", uid_name, "--"] + args
    rc, out, _ = sh(args)
    return out.strip()


def token():
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*/einstellungen#token="])
    for p in out.split()[:1]:
        with open("/proc/%s/cmdline" % p, "rb") as f:
            for a in f.read().split(b"\0"):
                if b"/einstellungen#token=" in a:
                    return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()


def api(method, path, tok, body=None):
    h = {"X-OneHumanity-Token": tok}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    st, _, raw = http(method, path, h, data)
    return st, json.loads(raw)


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.6)


def main():
    print("F5 – Einstellungen")
    rc, out, _ = sh(["systemctl", "show", "-p", "MainPID,ActiveState", "onehumanity-os-einstellungen"])
    pid = int(re.search(r"MainPID=(\d+)", out).group(1))
    check("Einstellungs-Dienst läuft", "ActiveState=active" in out and pid > 0, out)
    if pid:
        with open("/proc/%d/status" % pid) as f:
            uid = re.search(r"^Uid:\s+(\d+)", f.read(), re.M).group(1)
        check("Dienst läuft als root", uid == "0", uid)
    st = os.stat(SOCK)
    d = os.stat(os.path.dirname(SOCK))
    check("Socket root:one 0660", stat.S_IMODE(st.st_mode) == 0o660 and st.st_uid == 0
          and st.st_gid == int(sh(["id", "-g", "one"])[1]), oct(st.st_mode))
    check("Verzeichnis 0750 (andere kommen nicht hinein)", stat.S_IMODE(d.st_mode) == 0o750, oct(d.st_mode))
    anfrage = b'{"befehl": "status"}\n'
    check("admin erreicht den Socket nicht (Rechte)", als("admin", anfrage).startswith("FEHLER 13"), als("admin", anfrage))
    check("root wird abgelehnt (Peer-UID)", "bad_peer" in als("root", anfrage))
    a = als("one", anfrage)
    check("one (Daemon) bekommt Antwort", a.startswith('{"ok": true'), a)
    check("unbekannter Befehl abgelehnt", "unknown_command" in als("one", b'{"befehl": "shell", "args": {}}\n'))
    check("Steuerzeichen/Unsinn abgelehnt", '"ok": false' in als("one", b'{"befehl": "ton.setzen", "args": {"prozent": "1; reboot"}}\n'))

    start_probe_server()
    restart_service()
    ctl("befehl", "layout.setzen", "full")
    rc, r = ctl("befehl", "einstellungen.oeffnen")
    check("einstellungen.oeffnen öffnet eine Kachel", rc == 0 and r, r)
    check("Kachel erscheint", wait_until(lambda: [t for t in tiles().values() if t.get("art") == "einstellungen"
                                                   and t["visible"]], 15))
    tok = wait_until(token, 10)
    check("eigenes Token", tok is not None and len(tok) >= 43)
    st, z = api("GET", "/api/einstellungen", tok)
    check("Zustand: Dienst erreichbar, Ton verfügbar (QEMU-HDA)", st == 200 and z["dienst"]
          and z["geraete"]["ton"]["verfuegbar"], z)
    check("Helligkeit und WLAN in der VM: nicht verfügbar (klar gemeldet)",
          not z["geraete"]["helligkeit"]["verfuegbar"] and not z["geraete"]["wlan"]["verfuegbar"], z["geraete"])
    st, o = api("POST", "/api/befehle/ton.setzen", tok, {"prozent": 70})
    check("ton.setzen 70 % kommt in ALSA an", st == 200 and abs((lautstaerke()[0] or 0) - 70) <= 1, (st, lautstaerke()))
    for method, path, body in (("GET", "/api/state", None), ("POST", "/api/befehle/kachel.oeffnen",
                               {"url": "https://example.org/"}), ("GET", "/api/dateien", None)):
        st, o = api(method, path, tok, body)
        check("Einstellungs-Token: %s %s verboten (403)" % (method, path), st == 403, st)
    st, o = api("POST", "/api/befehle/suchmaschine.setzen", tok, {"name": "startpage"})
    check("Suchmaschine wählbar", st == 200 and api("GET", "/api/einstellungen", tok)[1]["suchmaschine"] == "startpage")
    api("POST", "/api/befehle/suchmaschine.setzen", tok, {"name": "duckduckgo"})

    # Echter Klick auf den Ton-Schalter (oben rechts in der ersten Karte)
    time.sleep(1.5)
    screenshot("f5-1-einstellungen")
    t = [t for t in tiles().values() if t.get("art") == "einstellungen"][0]["rect"]
    breite = min(640, t["w"])
    x_schalter = t["x"] + (t["w"] - breite) // 2 + breite - 18 - 16 - 22
    vorher = lautstaerke()[1]
    klick(x_schalter, t["y"] + 106)
    nachher = wait_until(lambda: lautstaerke()[1] != vorher and lautstaerke()[1], 5)
    check("Klick auf den Schalter schaltet stumm", vorher == "on" and nachher == "off", (vorher, lautstaerke()))
    screenshot("f5-2-stumm")
    klick(x_schalter, t["y"] + 106)
    check("zweiter Klick: Ton wieder an", wait_until(lambda: lautstaerke()[1] == "on", 5), lautstaerke())
    rc, out, _ = sh(["journalctl", "-u", "onehumanity-os-einstellungen", "-n", "50", "-o", "cat", "--no-pager"])
    check("Journal des Dienstes ohne Werte (nur Befehl und Ergebnis)", "prozent" not in out and "70" not in out)
    info("Helligkeit/WLAN/Energie: in der VM nicht prüfbar (keine Hardware bzw. würde neu starten)")
    restart_service()
    finish()


if __name__ == "__main__":
    main()
