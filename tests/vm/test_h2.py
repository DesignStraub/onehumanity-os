#!/usr/bin/env python3
"""Account-Manager H2: Passwort des Geräts beim Einstellungs-Dienst. Als root in der VM (Profil dev), Headless-Sitzung.

Geprüft von außen (Dateien, CLI, HTTP, Protokolle):
- Hash und Fehlversuche liegen nur in /var/lib/onehumanity-os/konto/passwort.json (root, Ordner 0700, Datei 0600,
  PBKDF2-SHA256); one kann weder die Datei lesen noch in den Ordner sehen; sperre.json des Daemons hat keinen Hash.
  Salz, Hash und Passwort stehen in keiner Antwort der API, in keiner Datei des Daemons und im Journal nirgends.
- Einstellungen › Konto zeigt den Zustand (Bild zur Sichtprüfung).
- system.sperren sperrt wie Super+L. Ein falsches Passwort zählt in der root-Datei; nach 5 Fehlversuchen 30 s
  Wartezeit (auch das richtige → 429), und die übersteht einen Neustart des Dienstes.
- Umzug: Ein Passwort aus sperre.json (aus der Zeit vor H2) übergibt der Daemon beim Start an den Dienst und löscht
  es bei sich; es gilt weiter (Start gesperrt, entsperren mit dem alten Passwort).
- Profil user (Drop-in für die Sitzung): ohne Passwort beginnt die Sitzung mit der Einrichtung; Abschließen ohne
  Passwort → 409 password_required; der Passwort-Schritt hat kein „Überspringen“ (Bild); das Passwort setzt die
  Einrichtungs-Seite mit ihrem Token (die CLI bekommt während der Einrichtung 423); Entfernen → 409.
Aufräumen (immer): Drop-in weg, kein Passwort, keine Sperr-Dateien, Sprache, Tastatur und Zone wie vorher.
"""
import hashlib
import json
import os
import pwd
import secrets
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (DIENST, DIENST_SOCKET, KONTO, SERVICE, STATE_DIR, check, ctl, finish, http, info,  # noqa: E402
                 konto, restart_service, screenshot, sh, shell_token, sperre_pid, start_probe_server, state,
                 stop_service, swaymsg, tasten, wait_until, windows)

PW = "h2konto-test"             # nur für diesen Test; wird am Ende wieder entfernt
PW_ALT = "h2vorher-test"        # Passwort „aus der Zeit vor H2“ (in sperre.json)
FALSCH = "falsch-h2"
KONTO_ORDNER = os.path.dirname(KONTO)
SPERRE = os.path.join(STATE_DIR, "sperre.json")
DROPIN_DIR = "/run/systemd/system/%s.service.d" % SERVICE
DROPIN = os.path.join(DROPIN_DIR, "h2-profil-user.conf")
EINST = os.path.join(STATE_DIR, "einstellungen.json")
ONE = pwd.getpwnam("one")
# In UTC: Teil 6 geht durch die Einrichtung, und deren „Weiter“ setzt die Zeitzone. Eine Zeit ohne Zone läse
# journalctl danach in der neuen Zone (Befund 7.12.: 5 Stunden in der Zukunft, das Protokoll war leer).
SEIT = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())


# --- Hilfen ------------------------------------------------------------------------------------------------
def befehl(*args):
    return ctl("befehl", *args)


def fehlercode(r):
    return ((r or {}).get("error") or {}).get("code")


def gesperrt():
    return bool((state() or {}).get("gesperrt"))


def einrichtung():
    return bool((state() or {}).get("einrichtung"))


def lesen(pfad):
    try:
        with open(pfad) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def entsperren(pw):
    rc, r = befehl("sperre.entsperren", "passwort=" + pw)
    return rc == 0 and wait_until(lambda: not gesperrt(), 5)


def seite_pid(pfad):
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*%s#token=" % pfad])
    pids = [int(p) for p in out.split()]
    return pids[0] if pids else None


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
    st, _kopf, raw = http(method, path, h, data)
    return st, raw


def ausgabe():
    r = [o for o in swaymsg("-t", "get_outputs") if o["name"] == "HEADLESS-1"][0]["rect"]
    return (r["x"], r["y"], r["width"], r["height"])


def nur(pid):
    """Nur dieses Fenster sichtbar, über die ganze Ausgabe."""
    sichtbar = [w for w in windows() if not w["scratch"]]
    return pid is not None and len(sichtbar) == 1 and sichtbar[0]["pid"] == pid and sichtbar[0]["rect"] == ausgabe()


def dateien_mit(texte, wurzel):
    """Dateien unter wurzel, die einen der Texte enthalten."""
    treffer = []
    for d, _dirs, namen in os.walk(wurzel):
        for n in namen:
            p = os.path.join(d, n)
            try:
                with open(p, "rb") as f:
                    b = f.read(8 << 20)
            except OSError:
                continue
            if any(t.encode() in b for t in texte):
                treffer.append(p)
    return treffer


def journal():
    return sh(["journalctl", "--since", SEIT, "-o", "cat", "--no-pager"], timeout=60)[1]


def profil_user(an):
    """Drop-in für die Sitzung: das Profil aus /etc/onehumanity-os/profil verwerfen, dafür user (nur der Daemon)."""
    if an:
        os.makedirs(DROPIN_DIR, exist_ok=True)
        with open(DROPIN, "w") as f:
            f.write("[Service]\nEnvironmentFile=\nEnvironment=ONEHUMANITY_PROFIL=user\n")
    elif os.path.exists(DROPIN):
        os.unlink(DROPIN)
    sh(["systemctl", "daemon-reload"], check_rc=True)


def zone():
    return sh(["timedatectl", "show", "-p", "Timezone", "--value"])[1].strip()


def vorher():
    """Sprache, Tastatur und Zone vor dem Test. Das „Weiter“ der Einrichtung in Teil 6 setzt Tastatur und Zone wie
    auf einem neuen Gerät; das Aufräumen stellt sie zurück (wie test_einrichtung)."""
    e = lesen(EINST) or {}
    z = zone()
    return {"sprache": e.get("sprache", "de"), "tastatur": e.get("tastatur"),
            "zone": "UTC" if z in ("Etc/UTC", "UTC") else z}


def tastatur_weg():
    """Wie vor dem Test: keine Tastatur gewählt. Dienst anhalten; die Datei schreibt one selbst (wie
    test_einrichtung)."""
    stop_service()
    e = lesen(EINST)
    if not e or "tastatur" not in e:
        return
    sh(["runuser", "-u", "one", "--", "python3", "-c",
        "import json, os, sys; p = sys.argv[1]; e = json.load(open(p)); e.pop('tastatur', None); os.umask(0o077); "
        "f = open(p + '.neu', 'w'); json.dump(e, f); f.close(); os.replace(p + '.neu', p)", EINST], check_rc=True)


def eintrag_vor_h2(pw):
    """Passwort-Eintrag, wie ihn der Daemon vor H2 in sperre.json schrieb (PBKDF2-SHA256 aus hashlib)."""
    salz = secrets.token_bytes(16)
    return {"verfahren": "pbkdf2_sha256", "iterationen": 200000, "salz": salz.hex(),
            "wert": hashlib.pbkdf2_hmac("sha256", pw.encode(), salz, 200000).hex()}


def als_one_schreiben(pfad, obj):
    tmp = pfad + ".h2"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f)
    os.chown(tmp, ONE.pw_uid, ONE.pw_gid)
    os.replace(tmp, pfad)


# --- Ablauf ------------------------------------------------------------------------------------------------
def ablauf():
    # 1. Ordner und Datei: nur root
    st = os.lstat(KONTO_ORDNER)
    check("Passwort-Ordner: root, 0700 (StateDirectory des Dienstes)",
          stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and stat.S_IMODE(st.st_mode) == 0o700, oct(st.st_mode))
    check("am Anfang kein Passwort", not (konto() or {}).get("hash") and not gesperrt(), konto())
    rc, r = befehl("passwort.setzen", "neu=" + PW)
    check("Passwort setzen (CLI)", rc == 0 and r["ergebnis"]["passwort"] is True, r)
    h = (konto() or {}).get("hash") or {}
    st = os.lstat(KONTO)
    check("Hash in der Datei des Dienstes: root, 0600, PBKDF2-SHA256 mit 200 000 Runden",
          stat.S_ISREG(st.st_mode) and st.st_uid == 0 and stat.S_IMODE(st.st_mode) == 0o600
          and h.get("verfahren") == "pbkdf2_sha256" and h.get("iterationen") == 200000,
          (oct(st.st_mode), st.st_uid, h.get("verfahren"), h.get("iterationen")))
    check("der Hash passt zum Passwort (nachgerechnet mit hashlib)", bool(h) and hashlib.pbkdf2_hmac(
        "sha256", PW.encode(), bytes.fromhex(h["salz"]), h["iterationen"]).hex() == h["wert"])
    check("sperre.json des Daemons ohne Hash", "hash" not in (lesen(SPERRE) or {}), lesen(SPERRE))
    rc, out, err = sh(["cat", KONTO], user="one")
    check("one kann die Passwort-Datei nicht lesen", rc != 0 and not out, err.strip())
    rc, out, err = sh(["ls", KONTO_ORDNER], user="one")
    check("one sieht nicht in den Passwort-Ordner", rc != 0 and not out, err.strip())

    # 2. Einstellungen › Konto: Zustand ja, Hash nie
    geheim = [h["salz"], h["wert"], PW]
    befehl("einstellungen.oeffnen", "bereich=konto")
    est = wait_until(lambda: token_von(seite_pid("/einstellungen"), "/einstellungen"), 15)
    st_, raw = api("GET", "/api/einstellungen", est) if est else (None, b"")
    try:
        sp = json.loads(raw).get("sperre") or {}
    except ValueError:
        sp = {}
    check("Einstellungen: Passwort gesetzt, kein Profil-Zwang (dev), keine Meldung",
          st_ == 200 and (sp.get("passwort"), sp.get("pflicht"), sp.get("konto_fehler")) == (True, False, None), sp)
    time.sleep(2.0)
    screenshot("h2-1-konto")
    info("Sichtprüfung: artifacts/h2-1-konto.png (Einstellungen › Konto, Passwort gesetzt)")
    antworten = [raw]
    stok = shell_token()
    for pfad in ("/api/state", "/api/befehle"):
        antworten.append(api("GET", pfad, stok)[1])
    rc, r = befehl("sperre.sperren")
    tok = wait_until(lambda: token_von(sperre_pid(), "/sperre"), 10)
    antworten.append(api("GET", "/api/sperre", tok)[1] if tok else b"")
    check("Salz, Hash und Passwort in keiner Antwort der API (Einstellungen, Leiste, Sperr-Seite)",
          tok and not [g for g in geheim for a in antworten if g.encode() in a])
    check("Salz, Hash und Passwort in keiner Datei des Daemons", not dateien_mit(geheim, STATE_DIR),
          dateien_mit(geheim, STATE_DIR))
    check("entsperren mit dem Passwort", entsperren(PW))

    # 3. system.sperren; ein Fehlversuch zählt in der root-Datei
    rc, r = befehl("system.sperren")
    check("system.sperren sperrt (wie Super+L)", rc == 0 and wait_until(gesperrt, 5)
          and wait_until(lambda: nur(sperre_pid()), 10), r)
    rc, r = befehl("sperre.entsperren", "passwort=" + FALSCH)
    check("falsches Passwort: bleibt gesperrt (403)", rc != 0 and fehlercode(r) == "wrong_password" and gesperrt(), r)
    check("der Fehlversuch steht in der root-Datei", (konto() or {}).get("fehlversuche") == 1, konto())
    check("richtiges Passwort entsperrt", entsperren(PW))
    check("danach kein Zähler mehr", "fehlversuche" not in (konto() or {}), konto())

    # 4. Wartezeit nach 5 Fehlversuchen – übersteht einen Neustart des Dienstes
    befehl("system.sperren")
    wait_until(gesperrt, 5)
    for _ in range(5):
        befehl("sperre.entsperren", "passwort=" + FALSCH)
    k = konto() or {}
    check("nach 5 Fehlversuchen: 30 s Wartezeit in der root-Datei",
          k.get("fehlversuche") == 5 and 20 < k.get("warten_bis", 0) - time.time() <= 31, k)
    rc, r = befehl("sperre.entsperren", "passwort=" + PW)
    check("in der Wartezeit hilft auch das richtige nicht (429)",
          rc != 0 and fehlercode(r) == "too_many_attempts" and gesperrt(), r)
    sh(["systemctl", "restart", DIENST], check_rc=True)
    wait_until(lambda: os.path.exists(DIENST_SOCKET), 10)
    erg = wait_until(lambda: fehlercode(befehl("sperre.entsperren", "passwort=" + PW)[1]) == "too_many_attempts", 10)
    check("nach einem Neustart des Dienstes gilt die Wartezeit weiter (429)", erg and gesperrt())
    rest = (konto() or {}).get("warten_bis", 0) - time.time()
    info("warte %.0f s bis zum Ende der Wartezeit" % max(0, rest))
    time.sleep(max(0, rest) + 1.5)
    check("nach der Wartezeit: richtiges Passwort entsperrt", entsperren(PW))
    check("Zähler wieder null", "fehlversuche" not in (konto() or {}), konto())

    # 5. Umzug: Passwort aus sperre.json (vor H2) geht beim Start an den Dienst
    rc, r = befehl("passwort.entfernen", "alt=" + PW)
    check("Passwort entfernen (Profil dev)", rc == 0 and not (konto() or {}).get("hash"), r)
    stop_service()
    alt = eintrag_vor_h2(PW_ALT)
    als_one_schreiben(SPERRE, {"hash": alt, "auto": 0})
    restart_service(keep_state=True)
    check("Umzug: Start gesperrt (das alte Passwort gilt)", wait_until(gesperrt, 15))
    check("Umzug: sperre.json ohne Hash", wait_until(lambda: "hash" not in (lesen(SPERRE) or {}), 10), lesen(SPERRE))
    check("Umzug: derselbe Eintrag liegt jetzt beim Dienst", ((konto() or {}).get("hash") or {}) == alt,
          (konto() or {}).get("hash"))
    check("Umzug: Protokoll nennt die Übergabe", "Passwort aus sperre.json an den Einstellungs-Dienst übergeben"
          in journal())
    check("Umzug: entsperren mit dem alten Passwort", entsperren(PW_ALT))
    rc, r = befehl("passwort.entfernen", "alt=" + PW_ALT)
    check("Umzug: altes Passwort entfernen", rc == 0 and not (konto() or {}).get("hash"), r)

    # 6. Profil user: ohne Passwort zuerst die Einrichtung, Abschließen erst mit Passwort, Entfernen nie
    profil_user(True)
    restart_service(keep_state=True)
    check("Profil user ohne Passwort: die Sitzung beginnt mit der Einrichtung", wait_until(einrichtung, 20), state())
    check("Protokoll nennt den Grund", "Profil user ohne Passwort: Einrichtung" in journal())
    epid = wait_until(lambda: seite_pid("/einrichtung"), 15)
    etok = token_von(epid, "/einrichtung")
    st_, raw = api("GET", "/api/einrichtung", etok) if etok else (None, b"{}")
    z = json.loads(raw or b"{}") if st_ == 200 else {}
    check("Einrichtung: Passwort Pflicht, Schritt Passwort dabei",
          z.get("passwort_pflicht") is True and "passwort" in z.get("schritte", []), z.get("schritte"))
    rc, r = befehl("einrichtung.abschliessen")
    check("Abschließen ohne Passwort → 409 password_required", rc != 0 and fehlercode(r) == "password_required", r)
    check("nur die Einrichtung sichtbar", wait_until(lambda: nur(epid), 15))
    time.sleep(1.5)
    tasten("-k", "Return")                              # Sprache → Weiter (Kabel steckt: kein WLAN-Schritt)
    time.sleep(1.5)
    screenshot("h2-2-pflicht-passwort")
    info("Sichtprüfung: artifacts/h2-2-pflicht-passwort.png (Passwort-Schritt ohne „Überspringen“)")
    # Während der Einrichtung nimmt der Socket (CLI) nur Sperren und Abschließen an (423 setup_running); das
    # Passwort setzt die Einrichtungs-Seite mit ihrem Token, wie beim Tippen.
    rc, r = befehl("passwort.setzen", "neu=" + PW)
    check("CLI während der Einrichtung: Passwort setzen → 423 setup_running",
          rc != 0 and fehlercode(r) == "setup_running", r)
    st_, raw = api("POST", "/api/befehle/passwort.setzen", etok, {"neu": PW}) if etok else (None, b"{}")
    z = json.loads(raw or b"{}") if st_ == 200 else {}
    check("Profil user: Passwort setzen (über die Einrichtungs-Seite)",
          st_ == 200 and (z.get("ergebnis") or z).get("passwort") is True and (konto() or {}).get("hash"),
          (st_, raw[:200]))
    rc, r = befehl("einrichtung.abschliessen")
    check("mit Passwort: Abschließen geht", rc == 0 and wait_until(lambda: not einrichtung(), 10), r)
    rc, r = befehl("passwort.entfernen", "alt=" + PW)
    check("Profil user: Passwort entfernen → 409", rc != 0 and fehlercode(r) == "not_possible"
          and (konto() or {}).get("hash"), r)
    profil_user(False)
    restart_service(keep_state=True)
    check("wieder Profil dev: Start gesperrt (Passwort aus Profil user)", wait_until(gesperrt, 15))
    check("entsperren", entsperren(PW))

    # 7. Protokolle: nie Salz, Hash oder Passwort
    j = journal()
    check("Journal: weder Salz noch Hash noch eines der Passwörter",
          not [g for g in geheim + [alt["salz"], alt["wert"], PW_ALT] if g in j])
    check("Journal: Fehlversuche ohne Passwort protokolliert", "Falsches Passwort (1. Fehlversuch in Folge)" in j)


def aufraeumen(alt):
    profil_user(False)
    try:
        for pw in (PW, PW_ALT):
            if gesperrt():
                entsperren(pw)
        if einrichtung():
            befehl("einrichtung.abschliessen")
        for pw in (PW, PW_ALT):
            if (konto() or {}).get("hash"):
                befehl("passwort.entfernen", "alt=" + pw)
        befehl("sprache.setzen", "sprache=" + alt["sprache"])
        if alt["tastatur"]:
            befehl("tastatur.setzen", "layout=" + alt["tastatur"])
        if alt["zone"] and zone() not in (alt["zone"], "Etc/" + alt["zone"]):
            befehl("zeitzone.setzen", "zone=" + alt["zone"])
    except Exception as e:      # noqa: BLE001 – Aufräumen soll nie den Bericht verdecken
        info("Aufräumen über die CLI: %s" % e)
    if not alt["tastatur"]:
        tastatur_weg()
    restart_service()           # löscht sperre.json und ein liegen gebliebenes Passwort (lib.clear_zuletzt)
    e = lesen(EINST) or {}
    check("aufgeräumt: kein Passwort, nicht gesperrt, keine Einrichtung, kein Drop-in, keine sperre.json, "
          "Sprache/Tastatur/Zone wie vorher",
          not (konto() or {}).get("hash") and not gesperrt() and not einrichtung() and not os.path.exists(DROPIN)
          and not os.path.exists(SPERRE) and e.get("sprache", "de") == alt["sprache"]
          and e.get("tastatur") == alt["tastatur"] and zone() in (alt["zone"], "Etc/" + alt["zone"]),
          (konto(), state(), e.get("sprache"), e.get("tastatur"), zone()))


def main():
    print("H2 – Passwort des Geräts beim Einstellungs-Dienst")
    start_probe_server()
    restart_service()
    alt = vorher()
    info("vorher: %s" % json.dumps(alt, sort_keys=True))
    try:
        ablauf()
    finally:
        aufraeumen(alt)
    finish()


if __name__ == "__main__":
    main()
