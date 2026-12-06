#!/usr/bin/env python3
"""Updater U3 (PLAN.md 3g): OS-Versionen und Starter in der VM. Als root (Profil dev).

Geprüft:
- Ort: 'aktuell' -> versionen/<V>, starter.py fest daneben; Sitzung und Einstellungs-Dienst laufen aus dem
  Versionsordner.
- Wechsel beim Start: Testversion T1 (Kopie von V) wartet. Die Starter-Unit (wie beim Gerätestart) setzt 'aktuell'
  um, die Probe beginnt. Die Sitzung startet aus T1, der Daemon meldet „stabil“ (Frist per Drop-in verkürzt), beim
  nächsten Start endet die Probe.
- Zurück per Befehl: update.zuruecksetzen merkt nur vor; erst der nächste Gerätestart geht auf V zurück. Verlauf
  „zurueck“, T1 ist abgelehnt und weggeräumt.
- Absichtlicher Startfehler: T2 (Kopie von V, __main__ bricht sofort ab) wartet. Die echte Sitzung (Restart=always)
  startet zweimal ohne Erfolg; beim dritten Start springt der Starter auf V zurück und startet den
  Einstellungs-Dienst neu. Verlauf „ruecksprung“, die Sitzung läuft danach wieder, update.verlauf zeigt es.
- Verweis ins Leere ('aktuell' zeigt auf einen fehlenden Ordner): der nächste Gerätestart repariert ihn.
- Strom weg mitten im Wechsel: Der Vermerk „Wechsel läuft“ steht in zustand.json, 'aktuell' zeigt noch auf V. Der
  nächste Gerätestart holt den Wechsel auf T3 nach (Verlauf mit der Zeit der Entscheidung). Danach setzt ein
  Einspielen von Hand wie install.sh (Marke 'extern', dann der Verweis) wieder V; der Starter übernimmt es.
- Saubere Enden zählen nicht: T4 in Probe, „stabil“ per Drop-in außer Reichweite. Neustart der Sitzung nach der
  ersten Shell-Anfrage und Anhalten zusammen mit dem Einstellungs-Dienst (wie beim Herunterfahren): Der Daemon
  meldet „sauber“, die Probe bleibt bei Start 1. Zwei Abstürze (SIGKILL) zählen und führen zum Rücksprung auf V.
Aufräumen (immer): Testversionen weg, 'aktuell' auf V, Dateien des Starters wie vorher, Drop-in weg, Dienste neu.
"""
import json
import os
import shutil
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import SERVICE, check, ctl, finish, info, restart_service, sh, shell_windows, stop_service, wait_until  # noqa: E402
from lib import RT  # noqa: E402

LIB = "/usr/local/lib/onehumanity-os"
ZUSTAND = "/var/lib/onehumanity-os/update"
STARTER = "onehumanity-os-starter.service"
EINST = "onehumanity-os-einstellungen.service"
SESSION = "onehumanity-os-session.service"
T1, T2, T3, T4 = "0.1.1-test1", "0.1.2-test2", "0.1.3-test3", "0.1.4-test4"
DROPIN_DIR = "/run/systemd/system/%s.service.d" % SERVICE
DROPIN = os.path.join(DROPIN_DIR, "u3-test.conf")
DATEIEN = ("zustand.json", "verlauf.json", "stabil", "wartend", "zurueck", "sauber", "extern")


def aktuell():
    try:
        return os.readlink(LIB + "/aktuell")
    except OSError:
        return None


def lies(name):
    try:
        with open(os.path.join(ZUSTAND, name)) as f:
            return f.read()
    except OSError:
        return None


def lies_json(name):
    try:
        return json.loads(lies(name) or "null")
    except ValueError:
        return None


def schreibe(name, text):
    with open(os.path.join(ZUSTAND, name), "w") as f:
        f.write(text)


def wert(einheit, eigenschaft):
    return sh(["systemctl", "show", einheit, "-p", eigenschaft, "--value"])[1].strip()


def cwd(einheit):
    pid = wert(einheit, "MainPID")
    try:
        return os.readlink("/proc/%s/cwd" % pid) if pid and pid != "0" else None
    except OSError:
        return None


def journal(einheit, seit, ident=None):
    args = ["journalctl", "--no-pager", "-o", "cat", "--since", seit]
    args += ["-t", ident] if ident else ["-u", einheit]
    return sh(args)[1]


def geraetestart():
    """Wie beim Gerätestart: zuerst der Starter, danach der Einstellungs-Dienst (aus der dann aktiven Version)."""
    seit = time.strftime("%Y-%m-%d %H:%M:%S")
    rc = sh(["systemctl", "restart", STARTER])[0]
    sh(["systemctl", "reset-failed", EINST])        # viele Neustarts kurz hintereinander: sonst Startsperre
    sh(["systemctl", "restart", EINST])
    return rc, journal(STARTER, seit)


def neue_version(name, kaputt=False, wartend=True):
    quelle = os.path.join(LIB, aktuell())
    ziel = os.path.join(LIB, "versionen", name)
    shutil.rmtree(ziel, ignore_errors=True)
    sh(["cp", "-a", quelle, ziel], check_rc=True)
    if kaputt:
        with open(os.path.join(ziel, "onehumanity_os", "__main__.py"), "w") as f:
            f.write('raise SystemExit("Test U3: absichtlicher Startfehler")\n')
    if wartend:
        schreibe("wartend", name + "\n")


def setze_aktuell(version):
    tmp = LIB + "/.aktuell-u3test"
    if os.path.lexists(tmp):
        os.unlink(tmp)
    os.symlink("versionen/" + version, tmp)
    os.replace(tmp, LIB + "/aktuell")


def ort(v):
    check("'aktuell' zeigt auf versionen/%s, starter.py fest daneben" % v,
          aktuell() == "versionen/" + v and os.path.isfile(LIB + "/starter.py"), aktuell())
    st = os.lstat(os.path.join(LIB, "versionen", v))
    check("Versionsordner gehört root, für andere nicht schreibbar", st.st_uid == 0 and not st.st_mode & 0o022,
          oct(st.st_mode))
    check("Sitzung und Einstellungs-Dienst laufen aus dem Versionsordner",
          cwd(SERVICE) == os.path.join(LIB, "versionen", v) and cwd(EINST) == os.path.join(LIB, "versionen", v),
          (cwd(SERVICE), cwd(EINST)))
    check("Starter-Unit lief beim Start erfolgreich", wert(STARTER, "Result") == "success"
          and wert(STARTER, "ActiveState") == "active", wert(STARTER, "Result"))


def wechsel_und_stabil(v):
    neue_version(T1)
    rc, log = geraetestart()
    z = lies_json("zustand.json") or {}
    check("Gerätestart: wartende Version %s wird aktiv (Probe beginnt)" % T1,
          rc == 0 and aktuell() == "versionen/" + T1 and z.get("probe") == {"version": T1, "starts": 0}
          and z.get("vorherige") == v and lies("wartend") is None, (aktuell(), z, log[-300:]))
    v1 = (lies_json("verlauf.json") or [{}])[-1]
    check("Verlauf: Wechsel %s -> %s mit Zeit" % (v, T1),
          v1.get("art") == "wechsel" and v1.get("von") == v and v1.get("nach") == T1 and "zeit" in v1, v1)
    os.makedirs(DROPIN_DIR, exist_ok=True)
    with open(DROPIN, "w") as f:
        f.write("[Service]\nEnvironment=ONEHUMANITY_STABIL_NACH=3\n")
    sh(["systemctl", "daemon-reload"], check_rc=True)
    restart_service()
    check("Sitzung startet aus %s (Probe: Start 1)" % T1,
          cwd(SERVICE) == os.path.join(LIB, "versionen", T1)
          and (lies_json("zustand.json") or {}).get("probe") == {"version": T1, "starts": 1},
          (cwd(SERVICE), lies("zustand.json")))
    check("Daemon meldet „stabil“ über den Einstellungs-Dienst", wait_until(lambda: lies("stabil") == T1 + "\n", 40),
          lies("stabil"))
    restart_service()
    z = lies_json("zustand.json") or {}
    check("nächster Start: Probe beendet, %s bleibt aktiv" % T1,
          z.get("probe") is None and aktuell() == "versionen/" + T1, z)


def zurueck_per_befehl(v):
    rc, r = ctl("befehl", "update.zuruecksetzen")
    erg = (r or {}).get("ergebnis") or {}
    check("update.zuruecksetzen merkt die Rückkehr zu %s vor" % v,
          rc == 0 and erg.get("vorherige") == v and lies("zurueck") is not None, (rc, r))
    restart_service()
    check("... wirkt nicht sofort (nach Neustart der Sitzung noch %s)" % T1, aktuell() == "versionen/" + T1, aktuell())
    rc, log = geraetestart()
    z = lies_json("zustand.json") or {}
    check("nächster Gerätestart: zurück auf %s" % v, aktuell() == "versionen/" + v and lies("zurueck") is None
          and z.get("vorherige") is None and T1 in z.get("abgelehnt", []), (aktuell(), z, log[-300:]))
    v1 = (lies_json("verlauf.json") or [{}])[-1]
    check("Verlauf: zurück %s -> %s" % (T1, v), v1.get("art") == "zurueck" and v1.get("von") == T1
          and v1.get("nach") == v, v1)
    check("verlassene Version weggeräumt", not os.path.exists(os.path.join(LIB, "versionen", T1)),
          os.listdir(LIB + "/versionen"))


def startfehler_ruecksprung(v):
    neue_version(T2, kaputt=True)
    geraetestart()
    check("Version mit Startfehler %s ist aktiv (Probe)" % T2, aktuell() == "versionen/" + T2
          and (lies_json("zustand.json") or {}).get("probe") == {"version": T2, "starts": 0}, lies("zustand.json"))
    pid_einst = wert(EINST, "MainPID")
    seit = time.strftime("%Y-%m-%d %H:%M:%S")
    stop_service()
    shutil.rmtree(RT, ignore_errors=True)
    sh(["systemctl", "reset-failed", SESSION])
    sh(["systemctl", "start", "--no-block", SESSION])
    zurueck = wait_until(lambda: aktuell() == "versionen/" + v, 60, step=0.5)
    # Der Starter schreibt seine Zeilen erst nach dem Umsetzen ins Journal
    wait_until(lambda: "nicht stabil" in journal(SESSION, seit, ident="onehumanity-os"), 15)
    log = journal(SESSION, seit, ident="onehumanity-os")
    fehlstarts = log.count("absichtlicher Startfehler")
    info("Journal der Sitzung: %d Fehlstarts, %s" % (fehlstarts, [z for z in log.splitlines() if "starter" in z][:4]))
    check("nach 2 Starts ohne Erfolg zurück auf %s" % v, zurueck and fehlstarts == 2
          and "nach 2 Starts nicht stabil" in log, (aktuell(), fehlstarts, log[-600:]))
    check("Sitzung läuft danach wieder (aus %s)" % v,
          wait_until(lambda: wert(SESSION, "ActiveState") == "active" and shell_windows(), 60)
          and cwd(SESSION) == os.path.join(LIB, "versionen", v), (wert(SESSION, "ActiveState"), cwd(SESSION)))
    check("Einstellungs-Dienst neu gestartet, läuft aus %s" % v,
          wait_until(lambda: wert(EINST, "MainPID") not in ("0", pid_einst)
                     and cwd(EINST) == os.path.join(LIB, "versionen", v), 20), (pid_einst, cwd(EINST)))
    z = lies_json("zustand.json") or {}
    v1 = (lies_json("verlauf.json") or [{}])[-1]
    check("Verlauf: Rücksprung %s -> %s nach 2 Starts" % (T2, v), v1.get("art") == "ruecksprung"
          and v1.get("von") == T2 and v1.get("nach") == v and v1.get("starts") == 2 and T2 in z.get("abgelehnt", []),
          (v1, z))
    rc, r = ctl("befehl", "update.verlauf")
    erg = (r or {}).get("ergebnis") or {}
    arten = [e.get("art") for e in erg.get("verlauf", [])]
    check("update.verlauf zeigt aktive Version und Rücksprung", rc == 0 and erg.get("aktiv") == v
          and arten[-3:] == ["zurueck", "wechsel", "ruecksprung"], (rc, r))
    geraetestart()
    check("nächster Gerätestart räumt die gescheiterte Version weg",
          not os.path.exists(os.path.join(LIB, "versionen", T2)) and aktuell() == "versionen/" + v,
          os.listdir(LIB + "/versionen"))


def verweis_ins_leere(v):
    tmp = LIB + "/.aktuell-u3leer"
    if os.path.lexists(tmp):
        os.unlink(tmp)
    os.symlink("versionen/9.9.9", tmp)                  # Ordner gibt es nicht: alle Units scheiterten
    os.replace(tmp, LIB + "/aktuell")
    rc, log = geraetestart()
    check("Verweis ins Leere: der Gerätestart repariert ihn (wieder %s)" % v,
          rc == 0 and aktuell() == "versionen/" + v and "den es nicht gibt" in log, (aktuell(), log[-300:]))


def unterbrochener_wechsel(v):
    # Strom weg nach dem Speichern der Entscheidung, vor dem Umsetzen des Verweises
    neue_version(T3, wartend=False)
    zeit = "2026-12-06T10:00:00Z"
    z = dict(lies_json("zustand.json") or {}, aktiv=T3, vorherige=v, probe={"version": T3, "starts": 0},
             wechsel={"von": v, "nach": T3, "lauf": "boot", "zeit": zeit,
                      "eintraege": [{"art": "wechsel", "von": v, "nach": T3}]})
    schreibe("zustand.json", json.dumps(z))
    rc, log = geraetestart()
    z = lies_json("zustand.json") or {}
    check("Wechsel unterbrochen: der nächste Gerätestart holt ihn nach (%s aktiv, Probe, Vermerk weg)" % T3,
          rc == 0 and aktuell() == "versionen/" + T3 and "wechsel" not in z
          and z.get("probe") == {"version": T3, "starts": 0} and "nachgeholt" in log, (aktuell(), z, log[-300:]))
    v1 = (lies_json("verlauf.json") or [{}])[-1]
    check("Verlauf: Wechsel %s -> %s mit der Zeit der Entscheidung" % (v, T3),
          v1 == {"art": "wechsel", "von": v, "nach": T3, "zeit": zeit, "quelle": "starter"}, v1)
    # Einspielen von Hand wie install.sh: erst die Marke 'extern', dann der Verweis
    schreibe("extern", v + "\n")
    setze_aktuell(v)
    rc, log = geraetestart()
    z = lies_json("zustand.json") or {}
    check("Einspielen von Hand (Marke 'extern'): %s aktiv, Probe beendet, Marke weg, %s weggeräumt" % (v, T3),
          rc == 0 and aktuell() == "versionen/" + v and z.get("aktiv") == v and z.get("probe") is None
          and lies("extern") is None and "von Hand installiert" in log
          and not os.path.exists(os.path.join(LIB, "versionen", T3)), (aktuell(), z, log[-300:]))


def shell_anfragen(seit):
    return journal(SERVICE, seit, ident="onehumanity-os").count("Erste Shell-Anfrage an die API")


def sauberes_ende(v):
    neue_version(T4)
    geraetestart()
    with open(DROPIN, "w") as f:
        f.write("[Service]\nEnvironment=ONEHUMANITY_STABIL_NACH=600\n")      # in dieser Prüfung nie „stabil“
    sh(["systemctl", "daemon-reload"], check_rc=True)
    seit = time.strftime("%Y-%m-%d %H:%M:%S")
    restart_service()
    check("%s in Probe: Start 1" % T4, aktuell() == "versionen/" + T4
          and (lies_json("zustand.json") or {}).get("probe") == {"version": T4, "starts": 1}, lies("zustand.json"))
    # Nur ein Ende nach der ersten Shell-Anfrage wird gemeldet
    wait_until(lambda: shell_anfragen(seit) >= 1, 30)
    restart_service()
    z = lies_json("zustand.json") or {}
    check("Neustart der Sitzung: Daemon meldet „sauber“, der Start zählt nicht (weiter Start 1, Marke verbraucht)",
          z.get("probe") == {"version": T4, "starts": 1} and lies("sauber") is None
          and "update.sauber: ok" in journal(EINST, seit), (z, journal(EINST, seit)[-300:]))
    # Herunterfahren: systemd hält die Sitzung vor dem Einstellungs-Dienst an (After=), der Daemon erreicht ihn noch.
    # systemctl stellt je Unit einen eigenen Auftrag ein, und die Reihenfolge gilt nur zwischen Aufträgen, die zugleich
    # anstehen (beim Herunterfahren alle, über shutdown.target). Deshalb die Sitzung zuerst: Der Auftrag für den Dienst
    # wartet dann auf ihr Ende. Umgekehrt lief er schon, bevor es den zweiten gab (in der VM gesehen).
    wait_until(lambda: shell_anfragen(seit) >= 2, 30)
    sh(["systemctl", "stop", SERVICE + ".service", EINST])
    check("Anhalten zusammen mit dem Einstellungs-Dienst (wie beim Herunterfahren): Marke „sauber“ für %s" % T4,
          lies("sauber") == T4 + "\n", (lies("sauber"), journal(EINST, seit)[-300:]))
    sh(["systemctl", "reset-failed", EINST])        # wie in geraetestart: keine Startsperre
    sh(["systemctl", "start", EINST])
    restart_service()
    check("... und der nächste Start zählt nicht",
          (lies_json("zustand.json") or {}).get("probe") == {"version": T4, "starts": 1}, lies("zustand.json"))
    # Abstürze zählen weiter: nach zwei Abstürzen zurück zu V
    for n in (1, 2):
        wait_until(lambda: shell_anfragen(seit) >= 3 + n - 1, 30)
        pid = int(wert(SERVICE, "MainPID") or 0)
        if pid <= 1:                                    # os.kill(0, …) träfe die eigene Prozessgruppe
            raise RuntimeError("Daemon läuft nicht (MainPID %s)" % pid)
        os.kill(pid, signal.SIGKILL)
        wait_until(lambda: wert(SERVICE, "ActiveState") in ("failed", "inactive"), 20)
        restart_service()
    z = lies_json("zustand.json") or {}
    v1 = (lies_json("verlauf.json") or [{}])[-1]
    check("zwei Abstürze: Rücksprung %s -> %s nach 2 Starts" % (T4, v),
          aktuell() == "versionen/" + v and v1.get("art") == "ruecksprung" and v1.get("von") == T4
          and v1.get("starts") == 2 and T4 in z.get("abgelehnt", []), (aktuell(), v1, z))


def main():
    print("U3 – Updater: OS-Versionen und Starter")
    v = (aktuell() or "/").split("/")[-1]
    # Der erste Start verbraucht Marken von vorher ('extern' vom Einspielen, 'sauber' vom letzten Ende)
    restart_service()
    sicherung = {n: lies(n) for n in DATEIEN}
    try:
        ort(v)
        wechsel_und_stabil(v)
        zurueck_per_befehl(v)
        startfehler_ruecksprung(v)
        verweis_ins_leere(v)
        unterbrochener_wechsel(v)
        sauberes_ende(v)
    finally:
        for t in (T1, T2, T3, T4):
            shutil.rmtree(os.path.join(LIB, "versionen", t), ignore_errors=True)
        if v and aktuell() != "versionen/" + v:
            setze_aktuell(v)
        for n, inhalt in sicherung.items():
            pfad = os.path.join(ZUSTAND, n)
            if inhalt is None:
                if os.path.lexists(pfad):
                    os.unlink(pfad)
            else:
                schreibe(n, inhalt)
        if os.path.exists(DROPIN):
            os.unlink(DROPIN)
        sh(["systemctl", "daemon-reload"])
        sh(["systemctl", "stop", SESSION])
        sh(["systemctl", "reset-failed", EINST])
        sh(["systemctl", "restart", EINST])
        restart_service()
    check("aufgeräumt: nur noch %s, Dateien des Starters wie vorher" % v,
          os.listdir(LIB + "/versionen") == [v] and aktuell() == "versionen/" + v
          # 'stabil' schreibt der Daemon nach jedem stabilen Start neu (dann mit der Version V)
          and all(lies(n) == sicherung[n] for n in DATEIEN if n != "stabil"), os.listdir(LIB + "/versionen"))
    finish()


if __name__ == "__main__":
    main()
