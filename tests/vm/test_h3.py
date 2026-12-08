#!/usr/bin/env python3
"""Account-Manager H3: verschlüsselter Speicher für Anmeldungen. Als root in der VM (Profil dev), Headless-Sitzung.

Geprüft von außen (fscrypt, Dateien, /proc, CLI, Zugriffe auf den Testserver, Protokolle):
- Eingerichtet: Paket fscrypt, Merkmal encrypt auf /, /etc/fscrypt.conf (Policy v2, AES-256, Argon2id), Metadaten in
  /.fscrypt nur für root; der Ordner speicher ist root:one 0750 mit eigenem Mount noexec,nosuid,nodev.
- Das erste Passwort legt den Speicher an (fscrypt, Schutz „onehumanity-os“, root:one 0770, offen).
- Anmelden auf einer Testseite (HttpOnly-Cookie und localStorage): die Kachel hat XDG_DATA_HOME und --cookie-jar im
  Ordner der Website; Kachel zu und wieder auf: angemeldet, Daten da. Eine zweite Kachel derselben Website zugleich
  beginnt frisch (nicht angemeldet). Aus der Suche dieselbe Website (ersetzt die aktive Kachel) und einen
  Arbeitsraum mit ihr laden (schließt und öffnet in einem Schritt): angemeldet, die neue wartet kurz auf den Ordner.
- Wie ein Neustart (Sitzung aus, fscrypt lock, Sitzung an): ohne Entsperren keine Datei lesbar (Namen
  verschlüsselt, Öffnen scheitert); die Sitzung beginnt gesperrt, der letzte Zustand wartet; ein falsches Passwort
  öffnet nichts; das richtige öffnet den Speicher, die Kachel kommt zurück und ist weiter angemeldet.
  Schließt fscrypt lock nur teilweise (siehe wie_neustart), leert der Test den Kernel-Cache wie ein Neustart.
- Passwort ändern: danach öffnet nur das neue Passwort, die Anmeldung bleibt.
- Teilweise zu (fscrypt lock, während eine Datei offen ist): gilt als zu, Entsperren öffnet ihn wieder ganz.
- Einstellungen › Konto: Stand des Speichers, Hinweis im Text (Bild).
- Passwort entfernen (Profil dev): Speicher beiseite, Schlüssel-Metadaten vernichtet, der Daemon leert ihn, der Dienst
  entfernt ihn leer; neue Kacheln wieder nur auf tmpfs.
- Kein Passwort im Journal.

Echter Neustart (tests/vm/test_h3_neustart.sh vom Host): "test_h3.py neustart-vorher" meldet an und lässt die
Kachel offen, dann startet die VM neu, "test_h3.py neustart-nachher" prüft: Speicher zu, nicht lesbar, Sitzung
gesperrt; nach dem Entsperren ist die Testseite weiter angemeldet.
Aufräumen (immer): kein Passwort, kein Speicher, Sitzung leer.
"""
import hashlib
import json
import os
import pwd
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (DIENST, DIENST_SOCKET, STATE_DIR, TEST, check, ctl, finish, http, info, konto,  # noqa: E402
                 reports, restart_service, screenshot, sh, start_probe_server, state, stop_service, tiles,
                 wait_until)

BASIS = "/var/lib/onehumanity-os/speicher"
PROFIL = BASIS + "/profil"
ORDNER = PROFIL + "/web/" + hashlib.sha256(b"127.0.0.1").hexdigest()[:32]
PW, PW2, FALSCH = "h3speicher-test", "h3wechsel-test", "falsch-h3"
NAME = "h3probe%d" % (int(time.time()) % 100000)           # nur Buchstaben und Ziffern (Testserver)
ANMELDEN = TEST + "/anmelden.html?name=" + NAME
SEITE = TEST + "/konto.html"
ONE = pwd.getpwnam("one")
ZUSTAND_DATEI = os.path.join(STATE_DIR, "zuletzt.json")
RAUM = "h3raum"
RAUM_DATEI = "/home/one/.local/state/onehumanity-os/workspaces/%s.json" % RAUM
SEIT = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())


# --- Hilfen ------------------------------------------------------------------------------------------------
def befehl(*args):
    return ctl("befehl", *args)


def h3_stand(sp):
    """Die Felder des Speichers aus H3 (H6 kam websites dazu, test_h6.py)."""
    return {k: (sp or {}).get(k) for k in ("verfuegbar", "da", "offen")}


def fehlercode(r):
    return ((r or {}).get("error") or {}).get("code")


def gesperrt():
    return bool((state() or {}).get("gesperrt"))


def entsperren(pw):
    rc, r = befehl("sperre.entsperren", "passwort=" + pw)
    return rc == 0 and wait_until(lambda: not gesperrt(), 10)


def fscrypt(*args):
    rc, out, err = sh(["fscrypt"] + list(args), env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"})
    return rc, " ".join((out + err).split())


def status():
    """(verschlüsselt, offen, policy, schutz) des Speichers laut fscrypt status."""
    if not os.path.isdir(PROFIL):
        return False, False, None, []
    rc, out, err = sh(["fscrypt", "status", PROFIL], env={"PATH": "/usr/bin:/bin", "LANG": "C"})
    if "is encrypted with fscrypt" not in out:
        return False, False, None, []
    pol = [z.split()[1] for z in out.splitlines() if z.startswith("Policy:")]
    schutz = [z.split()[0] for z in out.splitlines() if 'custom protector "onehumanity-os"' in z]
    return True, "Unlocked: Yes" in out, (pol or [None])[0], schutz


def offen():
    return status()[1]


def entsperrt():
    """Wert der Zeile „Unlocked:“ von fscrypt status: "Yes", "No", "Partially (incompletely locked)" oder None."""
    rc, out, err = sh(["fscrypt", "status", PROFIL], env={"PATH": "/usr/bin:/bin", "LANG": "C"})
    for z in out.splitlines():
        if z.startswith("Unlocked:"):
            return z.split(":", 1)[1].strip()
    return None


def weg_ordner():
    try:
        return [os.path.join(BASIS, n) for n in os.listdir(BASIS) if n.startswith("weg-")]
    except OSError:
        return []


def cog_pids(fragment):
    rc, out, _ = sh(["pgrep", "-u", "one", "-f", "^cog .*%s" % fragment])
    return [int(p) for p in out.split()]


def proc(pid, was):
    try:
        with open("/proc/%d/%s" % (pid, was), "rb") as f:
            return f.read().split(b"\0")
    except OSError:
        return []


def umgebung(pid):
    return dict(e.decode().split("=", 1) for e in proc(pid, "environ") if b"=" in e)


def argumente(pid):
    return [a.decode() for a in proc(pid, "cmdline") if a]


def berichte(ab, seite, **gleich):
    return [r for r in reports()[ab:] if r.get("seite") == seite and all(r.get(k) == v for k, v in gleich.items())]


def angemeldet(ab, query=""):
    """Kam seit Bericht ab eine Anfrage an /konto.html (mit dieser Query) mit unserem Cookie an?"""
    return [r for r in berichte(ab, "konto-kopf", pfad="/konto.html", query=query)
            if "h3anmeldung=" + NAME in r.get("cookie", "")]


def oeffnen(url, fragment):
    vorher = set(cog_pids(fragment))
    rc, t = ctl("open", url)
    pid = wait_until(lambda: (set(cog_pids(fragment)) - vorher or {None}).pop(), 15)
    return (t or {}).get("id"), pid


def schliessen(tid, pid):
    ctl("close", tid)
    return wait_until(lambda: pid not in cog_pids("konto.html") + cog_pids("anmelden.html"), 15)


def journal():
    return sh(["journalctl", "--since", SEIT, "-o", "cat", "--no-pager"], timeout=60)[1]


def mount_optionen(pfad):
    for z in open("/proc/self/mountinfo").read().splitlines():
        teile = z.split()
        if teile[4] == pfad:
            return set(teile[5].split(","))
    return set()


def zustand_gesichert(url):
    try:
        with open(ZUSTAND_DATEI) as f:
            return url in f.read()
    except OSError:
        return False


def wie_neustart():
    """Wie ein Neustart: Sitzung aus (alle Kacheln enden), Speicher zu (beim Herunterfahren verliert der Kernel den
    Schlüssel), Sitzung wieder an. Der letzte Zustand bleibt (keep_state).

    Befund 8.12.: fscrypt lock schließt nach dem Ende der Sitzung nicht immer ganz („Partially (incompletely
    locked)“), obwohl kein Prozess mehr eine Datei im Speicher offen hat oder eingeblendet; weitere lock-Aufrufe
    ändern daran nichts, erst drop_caches (der Kernel hält noch Verzeichnis-Einträge im Cache). Ein Neustart
    verwirft den Cache ohnehin; hier tut es drop_caches. Danach muss der Speicher ganz zu sein."""
    stop_service()
    rc, out = fscrypt("lock", PROFIL, "--quiet")
    if entsperrt() != "No":
        info("fscrypt lock nach dem Ende der Sitzung: „%s“ – Kernel-Cache leeren wie beim Neustart" % entsperrt())
        sh(["sync"])
        with open("/proc/sys/vm/drop_caches", "w") as f:
            f.write("2\n")
    check("Speicher ganz zu (wie nach dem Herunterfahren)", wait_until(lambda: entsperrt() == "No", 5),
          (entsperrt(), out))
    unlesbar()
    restart_service(keep_state=True)


def unlesbar():
    """Ohne Schlüssel: Namen verschlüsselt, keine Datei lässt sich öffnen (auch nicht von root)."""
    namen = []
    gelesen = []
    for d, ordner, dateien in os.walk(PROFIL):
        namen += ordner + dateien
        for n in dateien:
            try:
                with open(os.path.join(d, n), "rb") as f:
                    gelesen.append((n, len(f.read(64))))
            except OSError:
                pass
    check("ohne Entsperren: Namen verschlüsselt (kein „web“, kein „cookies.sqlite“)",
          namen and not [n for n in namen if n in ("web", "daten", "cookies.sqlite")], namen[:4])
    check("ohne Entsperren: keine Datei im Speicher lesbar, auch nicht für root", namen and not gelesen, gelesen[:3])
    check("ohne Entsperren: die Cookie-Datei gibt es unter ihrem Namen nicht",
          not os.path.exists(ORDNER + "/cookies.sqlite"))


def einstellungen_token():
    for pid in cog_pids("/einstellungen#token="):
        for a in proc(pid, "cmdline"):
            if b"/einstellungen#token=" in a:
                return a.split(b"#token=", 1)[1].split(b"&", 1)[0].decode()
    return None


# --- Teile -------------------------------------------------------------------------------------------------
def eingerichtet():
    rc, ver, _ = sh(["dpkg-query", "-W", "-f", "${Version}", "fscrypt"])
    check("Paket fscrypt aus Debian installiert", rc == 0 and ver.startswith("0.3.5"), ver)
    wurzel = sh(["findmnt", "-n", "-o", "SOURCE", "/"])[1].strip()
    merkmale = sh(["tune2fs", "-l", wurzel], env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})[1]
    check("Merkmal encrypt auf / (%s)" % wurzel,
          [z for z in merkmale.splitlines() if z.startswith("Filesystem features:") and " encrypt" in z])
    try:
        konf = json.load(open("/etc/fscrypt.conf"))
    except (OSError, ValueError):
        konf = {}
    o, h = konf.get("options") or {}, konf.get("hash_costs") or {}
    check("/etc/fscrypt.conf: Policy v2, AES-256-XTS/CTS, Argon2id mit mindestens 64 MiB",
          str(o.get("policy_version")) == "2" and o.get("contents") == "AES_256_XTS"
          and o.get("filenames") == "AES_256_CTS" and int(h.get("memory") or 0) >= 65536, (o, h))
    st = os.lstat("/.fscrypt/protectors")
    check("/.fscrypt/protectors: root, nur root schreibt",
          st.st_uid == 0 and not st.st_mode & 0o022, oct(st.st_mode))
    rc, _, _ = sh(["touch", "/.fscrypt/protectors/x"], user="one")
    check("one kann in /.fscrypt nichts anlegen", rc != 0)
    st = os.lstat(BASIS)
    check("Ordner speicher: root:one 0750", stat.S_ISDIR(st.st_mode) and st.st_uid == 0 and st.st_gid == ONE.pw_gid
          and stat.S_IMODE(st.st_mode) == 0o750, (st.st_uid, st.st_gid, oct(st.st_mode)))
    check("Ordner speicher: eigener Mount mit noexec,nosuid,nodev",
          {"noexec", "nosuid", "nodev"} <= mount_optionen(BASIS), mount_optionen(BASIS))
    rc, _, _ = sh(["touch", BASIS + "/x"], user="one")
    check("one kann in speicher selbst nichts anlegen", rc != 0)


def anlegen():
    check("am Anfang kein Passwort", not (konto() or {}).get("hash"))
    rc, r = befehl("passwort.setzen", "neu=" + PW)
    sp = ((r or {}).get("ergebnis") or {}).get("speicher")
    check("erstes Passwort legt den Speicher an (Stand im Daemon: da und offen)",
          rc == 0 and h3_stand(sp) == {"verfuegbar": True, "da": True, "offen": True}, r)
    versch, auf, policy, schutz = status()
    check("fscrypt: Ordner verschlüsselt und offen, ein Schutz „onehumanity-os“",
          versch and auf and policy and len(schutz) == 1, (versch, auf, policy, schutz))
    st = os.lstat(PROFIL)
    check("profil: root:one 0770", st.st_uid == 0 and st.st_gid == ONE.pw_gid and stat.S_IMODE(st.st_mode) == 0o770,
          (st.st_uid, st.st_gid, oct(st.st_mode)))
    f = "/.fscrypt/protectors/" + (schutz or ["?"])[0]
    st = os.lstat(f) if os.path.exists(f) else None
    check("Datei des Schutzes: root 0600", st is not None and st.st_uid == 0 and stat.S_IMODE(st.st_mode) == 0o600)
    rc, out, _ = sh(["cat", f], user="one")
    check("one kann den Schutz nicht lesen", rc != 0 and not out)
    return policy, schutz


def anmelden():
    n = len(reports())
    tid, pid = oeffnen(ANMELDEN, "anmelden.html")
    check("Anmelde-Seite geladen, Website-Daten gesetzt",
          wait_until(lambda: berichte(n, "konto", pfad="/anmelden.html", daten=NAME), 20))
    env, args = umgebung(pid), argumente(pid)
    check("Kachel: Website-Daten im Speicher (XDG_DATA_HOME)", env.get("XDG_DATA_HOME") == ORDNER + "/daten",
          env.get("XDG_DATA_HOME"))
    check("Kachel: Cookies im Speicher (--cookie-jar=sqlite:…)",
          "--cookie-jar=sqlite:" + ORDNER + "/cookies.sqlite" in args, args)
    check("Kachel: Cache, Einstellungen und Rest nicht im Speicher",
          not env.get("XDG_CONFIG_HOME", "").startswith(BASIS) and not env.get("HOME", "").startswith(BASIS))
    check("cookies.sqlite im Speicher, gehört one",
          wait_until(lambda: os.path.exists(ORDNER + "/cookies.sqlite"), 10)
          and os.stat(ORDNER + "/cookies.sqlite").st_uid == ONE.pw_uid)
    check("Anmelde-Kachel geschlossen", schliessen(tid, pid))

    n = len(reports())
    tid, pid = oeffnen(SEITE, "konto.html")
    check("Kachel zu und wieder auf: angemeldet (Cookie kommt beim Server an)", wait_until(lambda: angemeldet(n), 20),
          berichte(n, "konto-kopf"))
    check("… und die Website-Daten sind da (localStorage)",
          wait_until(lambda: berichte(n, "konto", pfad="/konto.html", daten=NAME), 20))
    n = len(reports())
    tid2, pid2 = oeffnen(SEITE + "?zweite=1", "konto.html\\?zweite")
    erste = wait_until(lambda: berichte(n, "konto-kopf", pfad="/konto.html", query="zweite=1"), 20)
    check("zweite Kachel derselben Website zugleich: frisch, nicht angemeldet (nur tmpfs)",
          erste and not [r for r in erste if r.get("cookie")]
          and umgebung(pid2).get("XDG_DATA_HOME", "").startswith("/run/onehumanity-os/profiles/"), erste)
    schliessen(tid2, pid2)

    # Aus der Suche dieselbe Website (Enter ersetzt die aktive Kachel): Die alte hält den Ordner und geht darum zuerst,
    # die neue wartet beim Start, bis er frei ist (webcache.frei_warten).
    n = len(reports())
    rc, r = ctl("befehl", "suche.oeffnen")
    check("Suche offen", rc == 0 and wait_until(lambda: state().get("suche_offen"), 5), r)
    rc, r = ctl("open", SEITE + "?ersetzt=1")
    check("aus der Suche dieselbe Website: ersetzt die aktive Kachel", rc == 0 and (r or {}).get("ersetzt") == tid, r)
    check("… und ist angemeldet", wait_until(lambda: angemeldet(n, "ersetzt=1"), 20), berichte(n, "konto-kopf"))
    tid = (r or {}).get("id")

    # Arbeitsraum laden: schließt die Kacheln und öffnet die gespeicherten in einem Schritt, ohne auf das Ende von cog
    # zu warten. Die neue Kachel derselben Website wartet kurz, bis die alte den Ordner freigibt.
    rc, r = ctl("workspace", "save", RAUM)
    check("Arbeitsraum mit der Kachel gespeichert", rc == 0, r)
    n = len(reports())
    rc, r = ctl("workspace", "load", RAUM)
    try:
        os.unlink(RAUM_DATEI)
    except OSError:
        pass
    check("Arbeitsraum mit derselben Website geladen: angemeldet",
          rc == 0 and wait_until(lambda: angemeldet(n, "ersetzt=1"), 20), (r, berichte(n, "konto-kopf")))

    # Für die Prüfungen danach: wieder die Testseite ohne Query
    t = [t for t in tiles().values() if "/konto.html" in t.get("url", "")]
    alt = cog_pids("konto.html\\?ersetzt")
    if t and alt:
        schliessen(t[0]["id"], alt[0])
    n = len(reports())
    tid, pid = oeffnen(SEITE, "konto.html")
    check("Kachel wieder auf: angemeldet", wait_until(lambda: angemeldet(n), 20), berichte(n, "konto-kopf"))
    check("letzter Zustand mit der Kachel gesichert", wait_until(lambda: zustand_gesichert(SEITE), 10))
    return tid, pid


def neu_und_entsperren(pw, alt=None):
    wie_neustart()
    check("Start gesperrt", wait_until(gesperrt, 15))
    check("gesperrt: letzter Zustand wartet (keine Kachel, keine Seite)", not tiles() and not cog_pids("konto.html"),
          list(tiles().values()))
    check("gesperrt: Speicher bleibt zu", not offen())
    rc, r = befehl("sperre.entsperren", "passwort=" + (alt or FALSCH))
    check("falsches%s Passwort: bleibt gesperrt, Speicher zu" % (" (altes)" if alt else ""),
          rc != 0 and fehlercode(r) == "wrong_password" and gesperrt() and not offen(), r)
    n = len(reports())
    check("richtiges Passwort entsperrt", entsperren(pw))
    check("Speicher offen", offen())
    check("Kachel aus dem letzten Zustand wieder da",
          wait_until(lambda: [t for t in tiles().values() if t.get("url") == SEITE], 15), list(tiles().values()))
    check("… und weiter angemeldet (Cookie kommt beim Server an)", wait_until(lambda: angemeldet(n), 20),
          berichte(n, "konto-kopf"))
    check("… mit ihren Website-Daten", wait_until(lambda: berichte(n, "konto", pfad="/konto.html", daten=NAME), 20))


def teilweise_zu(pw):
    """fscrypt lock, während noch eine Datei im Speicher offen ist: „Partially (incompletely locked)“. Das gilt als zu
    (Neues lässt sich darin nicht anlegen); das richtige Passwort öffnet den Speicher wieder ganz."""
    stop_service()
    with open(ORDNER + "/cookies.sqlite", "rb"):
        rc, out = fscrypt("lock", PROFIL, "--quiet")
        wert = entsperrt()
    check("fscrypt lock, während eine Datei offen ist: teilweise zu", rc != 0 and wert == "Partially (incompletely "
          "locked)", (wert, out))
    restart_service(keep_state=True)
    check("Start gesperrt, keine Kachel", wait_until(gesperrt, 15) and not tiles())
    n = len(reports())
    check("entsperren", entsperren(pw))
    check("teilweise zu galt als zu: Entsperren öffnet den Speicher wieder ganz", entsperrt() == "Yes", entsperrt())
    check("… die Kachel ist weiter angemeldet", wait_until(lambda: angemeldet(n), 20), berichte(n, "konto-kopf"))


def konto_seite():
    befehl("einstellungen.oeffnen", "bereich=konto")
    tok = wait_until(einstellungen_token, 15)
    st, _kopf, raw = http("GET", "/api/einstellungen", {"X-OneHumanity-Token": tok}) if tok else (None, None, b"")
    try:
        sp = json.loads(raw).get("sperre") or {}
    except ValueError:
        sp = {}
    check("Einstellungen › Konto: Speicher da und offen, keine Meldung",
          st == 200 and h3_stand(sp.get("speicher")) == {"verfuegbar": True, "da": True, "offen": True}
          and sp.get("konto_fehler") is None, sp)
    time.sleep(2.0)
    screenshot("h3-1-konto")
    info("Sichtprüfung: artifacts/h3-1-konto.png (Einstellungen › Konto: „Es schützt auch die gespeicherten "
         "Anmeldungen bei Websites“)")


def entfernen(pw):
    for t in list(tiles().values()):
        ctl("close", t["id"])
    wait_until(lambda: not cog_pids("konto.html"), 15)
    versch, auf, policy, schutz = status()
    rc, r = befehl("passwort.entfernen", "alt=" + pw)
    sp = ((r or {}).get("ergebnis") or {}).get("speicher") or {}
    check("Passwort entfernen (Profil dev): Speicher beiseite", rc == 0 and sp.get("da") is False
          and not os.path.exists(PROFIL) and weg_ordner(), (r, weg_ordner()))
    check("Schlüssel-Metadaten vernichtet (Policy und Schutz)",
          policy and not os.path.exists("/.fscrypt/policies/" + policy)
          and not [s for s in schutz if os.path.exists("/.fscrypt/protectors/" + s)])
    check("der Daemon leert den beiseitegelegten Speicher",
          wait_until(lambda: weg_ordner() and not [w for w in weg_ordner() if os.listdir(w)], 20),
          [(w, os.listdir(w)) for w in weg_ordner()])
    sh(["systemctl", "restart", DIENST], check_rc=True)
    wait_until(lambda: os.path.exists(DIENST_SOCKET), 10)
    check("der Dienst entfernt ihn leer (beim Start)", wait_until(lambda: not weg_ordner(), 10), weg_ordner())
    n = len(reports())
    tid, pid = oeffnen(SEITE + "?ohne=1", "konto.html\\?ohne")
    k = wait_until(lambda: berichte(n, "konto-kopf", pfad="/konto.html", query="ohne=1"), 20)
    check("ohne Passwort: neue Kachel nur auf tmpfs, nicht angemeldet",
          k and not [r for r in k if r.get("cookie")]
          and umgebung(pid).get("XDG_DATA_HOME", "").startswith("/run/onehumanity-os/profiles/")
          and not [a for a in argumente(pid) if a.startswith("--cookie-jar")], k)
    schliessen(tid, pid)


def protokoll():
    j = journal()
    check("Journal: keins der Passwörter", not [p for p in (PW, PW2, FALSCH) if p in j])
    for satz in ("Verschlüsselter Speicher angelegt und offen", "Verschlüsselter Speicher geöffnet",
                 "Passwort des verschlüsselten Speichers geändert", "Letzter Zustand kommt nach dem Entsperren",
                 "Verschlüsselter Speicher beiseitegelegt (Passwort entfernt)"):
        check("Journal: „%s“" % satz, satz in j)


def aufraeumen():
    try:
        if os.path.exists(RAUM_DATEI):
            os.unlink(RAUM_DATEI)
        for pw in (PW, PW2):
            if gesperrt():
                entsperren(pw)
        for pw in (PW, PW2):
            if (konto() or {}).get("hash"):
                befehl("passwort.entfernen", "alt=" + pw)
    except Exception as e:      # noqa: BLE001 – Aufräumen soll nie den Bericht verdecken
        info("Aufräumen über die CLI: %s" % e)
    restart_service()           # löscht den letzten Zustand und ein liegen gebliebenes Passwort
    check("aufgeräumt: kein Passwort, nicht gesperrt, kein Speicher mehr offen",
          not (konto() or {}).get("hash") and not gesperrt() and not os.path.exists(PROFIL), (konto(), status()))


# --- Abläufe -----------------------------------------------------------------------------------------------
def ablauf():
    eingerichtet()
    anlegen()
    anmelden()
    neu_und_entsperren(PW)
    rc, r = befehl("passwort.setzen", "neu=" + PW2, "alt=" + PW)
    check("Passwort ändern", rc == 0 and ((r or {}).get("ergebnis") or {}).get("passwort") is True, r)
    neu_und_entsperren(PW2, alt=PW)
    teilweise_zu(PW2)
    konto_seite()
    entfernen(PW2)
    protokoll()


def neustart_vorher():
    print("H3 – echter Neustart, vorher")
    start_probe_server()
    restart_service()
    try:
        anlegen()
        n = len(reports())
        tid, pid = oeffnen(ANMELDEN, "anmelden.html")
        check("angemeldet", wait_until(lambda: berichte(n, "konto", pfad="/anmelden.html", daten=NAME), 20))
        schliessen(tid, pid)
        oeffnen(SEITE, "konto.html")
        check("letzter Zustand mit der Kachel gesichert", wait_until(lambda: zustand_gesichert(SEITE), 10))
        with open("/var/tmp/h3-neustart-name", "w") as f:
            f.write(NAME)
    except Exception:
        aufraeumen()
        raise
    finish()


def neustart_nachher():
    global NAME
    print("H3 – echter Neustart, nachher")
    with open("/var/tmp/h3-neustart-name") as f:
        NAME = f.read().strip()
    os.unlink("/var/tmp/h3-neustart-name")
    try:
        check("nach dem Neustart: Speicher zu", status()[0] and not offen(), status())
        unlesbar()
        def selbsttest():
            rc, aus, _ = sh(["journalctl", "-b", "-u", "onehumanity-os-selbsttest.service", "-o", "cat", "--no-pager"])
            return aus if "ONEHUMANITY-SELBSTTEST ENDE" in aus else None
        out = wait_until(selbsttest, 90, step=1.0) or ""     # läuft nach dem Start im Hintergrund (Type=exec)
        check("Selbsttest beim Start: fscrypt eingerichtet und speicher noexec,nosuid,nodev",
              "OK    Verschlüsselung für Anmeldungen eingerichtet (fscrypt)" in out
              and "OK    %s noexec,nosuid,nodev" % BASIS in out,
              [z for z in out.splitlines() if "fscrypt" in z or BASIS in z])
        start_probe_server()
        restart_service(keep_state=True)
        check("Start gesperrt", wait_until(gesperrt, 15))
        check("gesperrt: keine Kachel, Speicher zu", not tiles() and not offen())
        n = len(reports())
        check("entsperren", entsperren(PW))
        check("Speicher offen", offen())
        check("nach dem Neustart weiter angemeldet (Cookie kommt beim Server an)",
              wait_until(lambda: angemeldet(n), 25), berichte(n, "konto-kopf"))
        check("… mit den Website-Daten", wait_until(lambda: berichte(n, "konto", pfad="/konto.html", daten=NAME), 20))
        screenshot("h3-2-nach-neustart")
    finally:
        aufraeumen()
    finish()


def main():
    if sys.argv[1:] == ["neustart-vorher"]:
        return neustart_vorher()
    if sys.argv[1:] == ["neustart-nachher"]:
        return neustart_nachher()
    print("H3 – verschlüsselter Speicher für Anmeldungen")
    start_probe_server()
    restart_service()
    try:
        ablauf()
    finally:
        aufraeumen()
    finish()


if __name__ == "__main__":
    main()
