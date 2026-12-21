#!/usr/bin/env python3
"""Schritt 10: Einrichtung beim ersten Start. Als root in der VM (Profil dev), Headless-Sitzung, echte Tasten über
wtype.

Ablauf: Merker und gewählte Tastatur löschen (wie beim ersten Start) und neu starten (Testschalter OHNE_LAN als
Drop-in: der WLAN-Schritt erscheint auch hier, die VM hat kein WLAN-Gerät). Geprüft von außen (Sway-Baum, CLI, HTTP,
Dateien, timedatectl):
- Nur die Einrichtungs-Seite ist sichtbar (ganze Ausgabe, Fokus); Leiste und eine wiederhergestellte Kachel liegen
  im Scratchpad. Ihre Rolle liest nur den eigenen Zustand; andere Befehle 403, alle anderen Seiten und die CLI 423.
- Uhrzeit ohne eigenen Schritt: Die Seite holt sie beim ersten Start einmal aus dem Netz (timesyncd).
- Durchklicken nur mit Tasten: erste Seite = Sprache (Pfeile, die Tastatur folgt), Tastaturliste auf und mit
  Escape zu, Zeitzone suchen und wählen; WLAN (kein Gerät → Überspringen); Passwort (verschieden → bleibt;
  gleich → gesetzt, der Schritt fällt weg); Super+L mitten drin und mit dem Passwort entsperren (es geht weiter);
  Fertig (Enter). Keine Darstellung: die Farben bleiben.
- Danach: Desktop mit Kachel und Leiste, Seite beendet, Merker 0600 von one. Neustart: keine Einrichtung.
  Erneut starten aus den Einstellungen (Rolle einstellungen) deckt wieder alles zu; ohne Schalter kein WLAN-Schritt,
  mit gesetztem Passwort kein Passwort-Schritt.
Aufräumen (immer): Schalter weg, Merker da, Passwort, Sprache, Tastatur und Zone zurück.
"""
import json
import os
import pwd
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, STATE_DIR, TEST, check, clear_zuletzt, ctl, finish, http, info, konto,  # noqa: E402
                 leisten, restart_service, screenshot, sh, shell_token, start_probe_server, state,
                 stop_service, swaymsg, tasten, tiles, wait_until, window_of_tile, windows)

MERKER = os.path.join(STATE_DIR, "einrichtung.json")
EINST = os.path.join(STATE_DIR, "einstellungen.json")
SPERRE = os.path.join(STATE_DIR, "sperre.json")
ZULETZT = os.path.join(STATE_DIR, "zuletzt.json")
SYNCHRON = "/run/systemd/timesync/synchronized"
DROPIN_DIR = "/run/systemd/system/%s.service.d" % SERVICE
DROPIN = os.path.join(DROPIN_DIR, "s10-einrichtung-test.conf")
PW = "einr10test"               # nur für diesen Test; wird am Ende wieder entfernt
ONE = pwd.getpwnam("one")
A = TEST + "/A.html"


# --- Hilfen ------------------------------------------------------------------------------------------------
def key(*args):
    tasten(*args)               # mit Vorlauf (Umschalttaste); die Seite übergeht Umschalttasten
    time.sleep(0.5)             # Übergang der Seite (Animation 0,3 s)


def befehl(*args):
    return ctl("befehl", *args)


def abgelehnt_im_journal(start, befehl, code):
    """Der Daemon hat ein Tastenkürzel abgelehnt (commands.Tastenkuerzel schreibt es ins Journal)."""
    _rc, out, _e = sh(["journalctl", "-u", SERVICE, "--since", "@%d" % int(start), "-o", "cat", "-a", "--no-pager"])
    return any(befehl + ":" in z and "(%s)" % code in z for z in out.splitlines())


def fehlercode(r):
    return ((r or {}).get("error") or {}).get("code")


def lesen(pfad):
    try:
        with open(pfad) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def seite_pid(pfad):
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*%s#token=" % pfad])
    pids = [int(p) for p in out.split()]
    return pids[0] if pids else None


def einr_pid():
    return seite_pid("/einrichtung")


def token_von(pid, pfad):
    if pid is None:
        return None
    with open("/proc/%d/cmdline" % pid, "rb") as f:
        for a in f.read().split(b"\0"):
            if (pfad + "#token=").encode() in a:
                return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()
    return None


def api(method, path, tok, body=None):
    h = {"X-OneHumanity-Token": tok}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    st, kopf, raw = http(method, path, h, data)
    try:
        return st, json.loads(raw)
    except ValueError:
        return st, None


def ausgabe():
    r = [o for o in swaymsg("-t", "get_outputs") if o["name"] == "HEADLESS-1"][0]["rect"]
    return (r["x"], r["y"], r["width"], r["height"])


def sichtbar():
    return {w["pid"]: w["rect"] for w in windows() if not w["scratch"]}


def nur(pid):
    """Nur dieses Fenster sichtbar, über die ganze Ausgabe, mit Fokus."""
    ws = [w for w in windows() if w["pid"] == pid]
    return (pid is not None and len(ws) == 1 and not ws[0]["scratch"] and ws[0]["rect"] == ausgabe()
            and ws[0]["focused"] and list(sichtbar()) == [pid])


def zustand(tok):
    st, z = api("GET", "/api/einrichtung", tok)
    return z if st == 200 else None


def zone():
    return sh(["timedatectl", "show", "-p", "Timezone", "--value"])[1].strip()


def dropin(an):
    if an:
        os.makedirs(DROPIN_DIR, exist_ok=True)
        with open(DROPIN, "w") as f:
            f.write("[Service]\nEnvironment=ONEHUMANITY_TESTSCHALTER_OHNE_LAN=1\n")
    elif os.path.exists(DROPIN):
        os.unlink(DROPIN)
    sh(["systemctl", "daemon-reload"], check_rc=True)


def merker_weg():
    try:
        os.unlink(MERKER)
    except FileNotFoundError:
        pass


def vorher():
    e = lesen(EINST) or {}
    z = zone()
    return {"sprache": e.get("sprache", "de"), "tastatur": e.get("tastatur"), "hintergrund": e.get("hintergrund"),
            "akzent": e.get("akzent"), "zone": "UTC" if z in ("Etc/UTC", "UTC") else z}


def sync_stand():
    return os.stat(SYNCHRON).st_mtime if os.path.exists(SYNCHRON) else None


def tastatur_weg():
    """Wie beim ersten Start: keine Tastatur gewählt (Sway nimmt dann us). Dafür den Dienst anhalten; die Datei
    schreibt one selbst (umask 077, atomar), root fasst sie nicht an."""
    stop_service()
    e = lesen(EINST)
    if not e or "tastatur" not in e:
        return
    sh(["runuser", "-u", "one", "--", "python3", "-c",
        "import json, os, sys; p = sys.argv[1]; e = json.load(open(p)); e.pop('tastatur', None); os.umask(0o077); "
        "f = open(p + '.neu', 'w'); json.dump(e, f); f.close(); os.replace(p + '.neu', p)", EINST], check_rc=True)


# --- Ablauf ------------------------------------------------------------------------------------------------
def ablauf(alt):
    # 1. Eine Kachel offen, dann Merker weg und neu starten (die Kachel kommt aus zuletzt.json zurück)
    restart_service()
    ctl("open", A)
    check("Kachel A offen und gespeichert",
          wait_until(lambda: [t["url"] for o in (lesen(ZULETZT) or {}).get("outputs", []) for t in o["tiles"]] == [A],
                     10))
    dropin(True)
    merker_weg()
    tastatur_weg()
    sync_vorher = sync_stand()
    restart_service(keep_state=True, wait_shell=False)
    pid = wait_until(einr_pid, 30)
    check("Erster Start: Einrichtungs-Seite läuft (eigener Prozess)", pid)
    check("nur die Einrichtung sichtbar (ganze Ausgabe, Fokus)", wait_until(lambda: nur(einr_pid()), 20),
          sichtbar())
    # Als Fenster liegt die Leiste im Scratchpad; als Ebene (cog ab +onehumanity8) unter dem Vorhang: Ebene „bottom“,
    # und die Einrichtung deckt die ganze Ausgabe (nur(): einziges sichtbares Fenster, ganze Ausgabe).
    check("Leiste läuft, liegt aber verdeckt", wait_until(lambda: any(
        w["scratch"] or (w["ebene"] and nur(einr_pid())) for w in leisten()), 10), leisten())
    check("Kachel A wiederhergestellt, aber verdeckt", wait_until(kachel_verdeckt, 15), tiles())
    rc, out, _ = sh(["journalctl", "-u", SERVICE, "-b", "-o", "cat", "--no-pager", "-n", "200"])
    check("Protokoll: Erster Start mit Einrichtung", "Erster Start: Einrichtung" in out)
    check("Uhrzeit ohne eigenen Schritt aus dem Netz (timesyncd abgeglichen)", wait_until(
        lambda: sync_stand() is not None and sync_stand() != sync_vorher, 25), "kein neuer Abgleich")
    time.sleep(1.0)                                         # Seite geladen und gezeichnet
    screenshot("s10-1-sprache")

    tok = token_von(einr_pid(), "/einrichtung")
    shell = shell_token()
    z = zustand(tok)
    check("GET /api/einrichtung (Rolle einrichtung)", z is not None and z["aktiv"] and not z["fertig"], z)
    check("Schritte: Sprache, WLAN (Testschalter: kein Kabel), Passwort, Fertig",
          z and z["schritte"] == ["sprache", "wlan", "passwort", "fertig"] and z["netz"]["lan"] is False,
          z and z["schritte"])
    check("gleich zu Beginn: Tastatur zur Sprache gesetzt (de)",
          wait_until(lambda: (zustand(tok) or {}).get("tastatur") == "de", 5), (zustand(tok) or {}).get("tastatur"))
    st, kopf, _ = http("GET", "/einrichtung")
    check("Seite mit strenger CSP", st == 200 and "script-src 'self'" in kopf.get("Content-Security-Policy", ""))

    # 2. Rechte während der Einrichtung
    rc, r = befehl("kachel.oeffnen", "url=" + TEST + "/B.html")
    check("CLI: 423 setup_running", rc != 0 and fehlercode(r) == "setup_running", r)
    start = time.time() - 1
    vorher = [o["layout"] for o in ctl("state")[1]["outputs"]]
    key("-M", "logo", "-M", "ctrl", "3", "-m", "ctrl", "-m", "logo")       # Layout Drittel
    check("Tastenkürzel (Super+Strg+3): kommt beim Daemon an und bekommt 423 setup_running",
          wait_until(lambda: abgelehnt_im_journal(start, "layout.setzen", "423 setup_running"), 5))
    check("Tastenkürzel: Layout bleibt", [o["layout"] for o in ctl("state")[1]["outputs"]] == vorher, vorher)
    st, r = api("POST", "/api/befehle/layout.setzen", shell, {"layout": "full"})
    check("Leiste: 423 setup_running", st == 423 and fehlercode(r) == "setup_running", (st, r))
    st, r = api("POST", "/api/befehle/kachel.oeffnen", tok, {"url": TEST + "/B.html"})
    check("Einrichtungs-Seite: fremder Befehl 403", st == 403, st)
    st, r = api("GET", "/api/state", tok)
    check("Einrichtungs-Seite: /api/state 403", st == 403, st)
    check("keine zweite Kachel", len(tiles()) == 1, tiles())

    # 3. Sprache: Pfeil rechts = English (Tastatur folgt: us), Pfeil links = Deutsch (de), Enter = Weiter
    key("-k", "Right")
    z = wait_until(lambda: (lambda x: x if x and x["sprache"] == "en" and x["tastatur"] == "us" else None)(
        zustand(tok)), 5)
    check("Pfeil rechts: English, Tastatur folgt (us)", z, zustand(tok))
    time.sleep(0.5)
    screenshot("s10-2-sprache-englisch")
    key("-k", "Left")
    z = wait_until(lambda: (lambda x: x if x and x["sprache"] == "de" and x["tastatur"] == "de" else None)(
        zustand(tok)), 5)
    check("Pfeil links: Deutsch, Tastatur de", z, zustand(tok))
    check("Zeitzone vorgeschlagen (zur Tastatur): Europe/Berlin", z and z["zeit"]["vorschlag"] == "Europe/Berlin",
          z and z["zeit"])

    # 4. Auf derselben Seite: Tastaturliste auf (Tab, Enter) und mit Escape zu; Zeitzone suchen ("zurich") und
    #    wählen (Tab, Enter, tippen, Enter); Enter = Weiter
    key("-k", "Tab", "-k", "Return")                        # Sprache → Tastatur „Ändern“
    time.sleep(0.3)
    screenshot("s10-3-tastatur")
    key("-k", "Escape")                                     # zu, Fokus wieder auf „Ändern“
    check("Tastaturliste zu, Tastatur unverändert (de)", (zustand(tok) or {}).get("tastatur") == "de")
    key("-k", "Tab", "-k", "Return")                        # Zeitzone „Ändern“: Suchfeld
    key("zurich")
    time.sleep(0.5)
    screenshot("s10-4-zone-suchen")
    key("-k", "Return")                                     # erster Treffer
    check("Zeitzone Europe/Zurich gesetzt (timedatectl)", wait_until(lambda: zone() == "Europe/Zurich", 10), zone())
    time.sleep(0.5)
    screenshot("s10-5-sprache-zone")
    key("-k", "Return")                                     # Weiter

    # 5. WLAN: kein Gerät in der VM → Hinweis, Überspringen (Fokus liegt auf dem Knopf)
    time.sleep(1.5)                                         # Suche fragt den root-Dienst
    screenshot("s10-6-wlan")
    key("-k", "Return")

    # 6. Passwort: verschieden → bleibt; gleich → gesetzt
    key(PW, "-k", "Return", "falsch10", "-k", "Return")
    time.sleep(1.0)
    check("verschiedene Passwörter: keins gesetzt", not os.path.exists(SPERRE) and not zustand(tok)["passwort"])
    screenshot("s10-7-passwort-verschieden")
    key(PW, "-k", "Return")                                 # zweites Feld (geleert, mit Fokus)
    check("Passwort gesetzt", wait_until(lambda: zustand(tok)["passwort"], 8))
    check("Passwort beim Einstellungs-Dienst, nicht in sperre.json",
          "hash" in (konto() or {}) and "hash" not in (lesen(SPERRE) or {}), lesen(SPERRE))
    check("gesetzt: der Passwort-Schritt fällt weg", zustand(tok)["schritte"] == ["sprache", "wlan", "fertig"],
          zustand(tok)["schritte"])

    # 7. Super+L mitten drin: nur die Sperr-Seite; mit dem Passwort entsperren → die Einrichtung geht weiter
    key("-M", "logo", "-k", "l", "-m", "logo")
    sp = wait_until(lambda: seite_pid("/sperre"), 5)
    check("Super+L sperrt auch während der Einrichtung", wait_until(lambda: nur(seite_pid("/sperre")), 10),
          sichtbar())
    time.sleep(1.0)
    key(PW, "-k", "Return")
    check("entsperrt: wieder nur die Einrichtung", wait_until(lambda: nur(einr_pid()), 10), sichtbar())
    check("Sperr-Seite endet nach dem Entsperren (3ze)", sp and wait_until(lambda: seite_pid("/sperre") is None, 10),
          (sp, seite_pid("/sperre")))
    check("Einrichtung läuft noch", (state() or {}).get("einrichtung") is True)

    # 8. Fertig (nach dem Passwort direkt): Enter → Desktop
    time.sleep(0.5)
    screenshot("s10-8-fertig")
    key("-k", "Return")
    check("Einrichtung beendet (state)", wait_until(lambda: (state() or {}).get("einrichtung") is False, 10))
    check("Seite beendet", wait_until(lambda: einr_pid() is None, 10), einr_pid())
    m = lesen(MERKER)
    st = os.lstat(MERKER) if os.path.exists(MERKER) else None
    check("Merker geschrieben: 0600, gehört one",
          m == {"version": 1, "fertig": True} and st and st.st_uid == ONE.pw_uid
          and stat.S_IMODE(st.st_mode) == 0o600 and not stat.S_ISLNK(st.st_mode), (m, st))
    e = lesen(EINST) or {}
    check("keine Darstellung in der Einrichtung: Farben wie vorher",
          (e.get("hintergrund"), e.get("akzent")) == (alt["hintergrund"], alt["akzent"]), e)
    check("Desktop: Kachel A und Leiste sichtbar", wait_until(lambda: any(
        t["visible"] and window_of_tile(i) and not window_of_tile(i)["scratch"] for i, t in tiles().items()) and any(
        not w["scratch"] for w in leisten()), 10), (sichtbar(), leisten()))
    rc, r = befehl("layout.setzen", "halves")
    check("Befehle gehen wieder", rc == 0, r)
    time.sleep(1.0)
    screenshot("s10-9-desktop")

    # 9. Neustart ohne Schalter: keine Einrichtung. Das Passwort aus der Einrichtung gilt: Start gesperrt
    dropin(False)
    restart_service(keep_state=True)
    time.sleep(2.0)
    check("Neustart mit Merker: keine Einrichtung", einr_pid() is None and not (state() or {}).get("einrichtung"))
    check("Passwort aus der Einrichtung: Start gesperrt", (state() or {}).get("gesperrt") is True, state())
    rc, r = befehl("sperre.entsperren", "passwort=" + PW)
    check("entsperrt mit dem Passwort aus der Einrichtung",
          rc == 0 and wait_until(lambda: not (state() or {}).get("gesperrt"), 5), r)

    # 10. Erneut starten aus den Einstellungen (Rolle einstellungen) – ohne Schalter: kein WLAN-Schritt, mit
    #     Passwort kein Passwort-Schritt
    befehl("einstellungen.oeffnen", "bereich=sprache")
    est = wait_until(lambda: token_von(seite_pid("/einstellungen"), "/einstellungen"), 15)
    st, _, raw = http("GET", "/einstellungen")
    check("Einstellungen: Knopf „Wiederholen“ (Einrichtung)", st == 200 and b'id="einrichtung-starten"' in raw)
    if est:
        st, r = api("POST", "/api/befehle/einrichtung.starten", est, {})
        check("einrichtung.starten (Rolle einstellungen)", st == 200 and r.get("ergebnis") == {"einrichtung": True},
              (st, r))
    else:
        rc, r = befehl("einrichtung.starten")
        check("einrichtung.starten (CLI)", rc == 0, r)
    check("erneut: nur die Einrichtung sichtbar", wait_until(lambda: nur(einr_pid()), 20), sichtbar())
    tok = token_von(einr_pid(), "/einrichtung")
    z = wait_until(lambda: zustand(tok), 5)
    check("ohne Schalter und mit Passwort: nur Sprache und Fertig (Kabel steckt)",
          z and z["schritte"] == ["sprache", "fertig"] and z["netz"]["lan"] is True, z and z["schritte"])
    check("erneut: Sprache, Tastatur und Passwort von vorhin",
          z and (z["sprache"], z["tastatur"], z["passwort"]) == ("de", "de", True), z)
    time.sleep(1.0)
    screenshot("s10-10-erneut")
    rc, r = befehl("einrichtung.abschliessen")
    check("abschließen über die CLI", rc == 0 and wait_until(lambda: einr_pid() is None, 10), r)


def kachel_verdeckt():
    ts = tiles()
    if len(ts) != 1:
        return False
    w = window_of_tile(list(ts)[0])
    return w is not None and w["scratch"]


def aufraeumen(alt):
    dropin(False)
    try:
        if (state() or {}).get("gesperrt"):
            befehl("sperre.entsperren", "passwort=" + PW)
        if (state() or {}).get("einrichtung"):
            befehl("einrichtung.abschliessen")
        befehl("passwort.entfernen", "alt=" + PW)
        befehl("sprache.setzen", "sprache=" + alt["sprache"])
        if alt["tastatur"]:
            befehl("tastatur.setzen", "layout=" + alt["tastatur"])
        if alt["zone"] and zone() not in (alt["zone"], "Etc/" + alt["zone"]):
            befehl("zeitzone.setzen", "zone=" + alt["zone"])
    except Exception as e:      # noqa: BLE001 – Aufräumen soll nie den Bericht verdecken
        info("Aufräumen über die CLI: %s" % e)
    if not os.path.exists(MERKER):
        sh(["runuser", "-u", "one", "--", "sh", "-c",
            'umask 077; printf "%s" \'{"version": 1, "fertig": true}\' > "$1.neu" && mv -f "$1.neu" "$1"',
            "sh", MERKER])
    if not alt["tastatur"]:
        tastatur_weg()                                      # wie vorher: keine Tastatur gewählt
    clear_zuletzt()
    restart_service()
    e = lesen(EINST) or {}
    check("aufgeräumt: Merker da, kein Passwort, keine Einrichtung, Sprache/Tastatur/Zone wie vorher",
          lesen(MERKER) == {"version": 1, "fertig": True} and not os.path.exists(SPERRE)
          and not (konto() or {}).get("hash")
          and not (state() or {}).get("einrichtung") and e.get("sprache") == alt["sprache"]
          and e.get("tastatur") == alt["tastatur"] and zone() in (alt["zone"], "Etc/" + alt["zone"]),
          (lesen(MERKER), e, zone()))


def main():
    print("S10 – Einrichtung beim ersten Start")
    start_probe_server()
    restart_service()
    alt = vorher()
    info("vorher: %s" % json.dumps(alt, sort_keys=True))
    try:
        ablauf(alt)
    finally:
        aufraeumen(alt)
    finish()


if __name__ == "__main__":
    main()
