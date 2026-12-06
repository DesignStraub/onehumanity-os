#!/usr/bin/env python3
"""Starter der OS-Versionen (Updater U3, PLAN.md 3g).

Liegt fest außerhalb der Versionen (/usr/local/lib/onehumanity-os/starter.py); ein OS-Update ersetzt ihn nie, nur
install.sh. Eine Datei, nur Standardbibliothek, läuft mit `python3 -I` (also ohne Importe aus dem eigenen Ordner)
auf Python 3.9 bis 3.13.

Ordner:
  BASIS/versionen/<version>/            Code einer Version (onehumanity_os/, shell/): echter Ordner, gehört root,
                                        für Gruppe und andere nicht schreibbar – sonst benutzt ihn der Starter nicht.
  BASIS/eingang/<version>/              geprüfte, entpackte Version vom Einstellungs-Dienst (Updater U4): nur hier
                                        darf er schreiben, nie in versionen/. Beim Gerätestart holt der Starter die
                                        wartende Version nach versionen/ und räumt den Rest weg.
  BASIS/aktuell -> versionen/<version>  relativer Verweis; alle Units starten von hier.
  ZUSTAND/zustand.json                  gehört dem Starter: aktiv, vorherige, probe, abgelehnt.
  ZUSTAND/verlauf.json                  gehört dem Starter: Wechsel und Rücksprünge (die letzten 50).
  ZUSTAND/wartend, zurueck, stabil      schreibt der Einstellungs-Dienst (versionierter Code), der Starter liest sie:
                                        wartend = Version, die beim nächsten Start aktiv werden soll;
                                        zurueck = „zur vorherigen Version zurück“ ist vorgemerkt;
                                        stabil  = Version, die die Regel des sicheren Starts erfüllt hat.
  Der versionierte Code schreibt nie zustand.json oder verlauf.json; er liest sie nur (unbekannte Felder übergehen).

Aufrufe:
  boot     einmal je Gerätestart, vor Einstellungs-Dienst und Sitzung: die wartende Version aus eingang/ holen,
           dann ein vorgemerktes „zurück“ oder die wartende Version übernehmen; danach alte Versionen und
           abgebrochene Entpack-Ordner (.neu-*) wegräumen.
  sitzung  vor jedem Start der Sitzung (ExecStartPre=+): zählt die Starts einer neuen Version (Probe). Ist sie nach
           2 Starts nicht stabil: zurück zur vorherigen, Einstellungs-Dienst neu starten, Eintrag im Verlauf.

Die Entscheidungen sind reine Funktionen (boot_schritt, sitzung_schritt, aufzuraeumen, aus_eingang) mit Unit-Tests. Der Starter
hält die Sitzung nie auf: Fehler stehen im Journal, der Rückgabewert ist immer 0.
"""
import datetime
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys

BASIS = "/usr/local/lib/onehumanity-os"
ZUSTAND = "/var/lib/onehumanity-os/update"
EINSTELLUNGS_DIENST = "onehumanity-os-einstellungen.service"
MAX_STARTS = 2          # so viele Starts bekommt eine neue Version, um stabil zu werden
MAX_VERLAUF = 50
MAX_ABGELEHNT = 10
_VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}(?:-[a-z0-9]{1,24}(?:\.[a-z0-9]{1,24}){0,3})?")


def gueltige_version(v):
    """Versionsname, der auch als Ordnername sicher ist: 1.2.3 oder 1.2.3-dev.4 (fullmatch: kein Zeilenende davor)."""
    return isinstance(v, str) and _VERSION.fullmatch(v) is not None


def ordnung(v):
    """Sortierschlüssel einer gültigen Version wie bei SemVer: 1.2.3-dev.2 < 1.2.3-dev.10 < 1.2.3 < 1.2.10."""
    kern, _, vor = v.partition("-")
    teile = tuple((0, int(x), "") if x.isdigit() else (1, 0, x) for x in vor.split(".")) if vor else ()
    return tuple(int(x) for x in kern.split(".")), (0, teile) if vor else (1, ())


def leer():
    return {"aktiv": None, "vorherige": None, "probe": None, "abgelehnt": []}


def _kopie(z):
    k = dict(z)
    k["probe"] = dict(z["probe"]) if z["probe"] else None
    k["abgelehnt"] = list(z["abgelehnt"])
    return k


def pruefe_zustand(d):
    """Geprüfte Kopie von zustand.json. Ungültige Teile fallen weg; der Starter rät nicht."""
    z = leer()
    if not isinstance(d, dict):
        return z
    for k in ("aktiv", "vorherige"):
        if gueltige_version(d.get(k)):
            z[k] = d[k]
    p = d.get("probe")
    if (isinstance(p, dict) and gueltige_version(p.get("version")) and type(p.get("starts")) is int
            and 0 <= p["starts"] <= 100):
        z["probe"] = {"version": p["version"], "starts": p["starts"]}
    a = d.get("abgelehnt")
    if isinstance(a, list):
        z["abgelehnt"] = [v for v in a if gueltige_version(v)][-MAX_ABGELEHNT:]
    return z


def _ablehnen(z, version):
    if version and version not in z["abgelehnt"]:
        z["abgelehnt"] = (z["abgelehnt"] + [version])[-MAX_ABGELEHNT:]


def _abgleich(z, ist, vorhanden, wartend):
    """Zeigt 'aktuell' woandershin, als zustand.json sagt, gilt der Verweis. Das passiert nach install.sh/deploy.sh
    und wenn der Strom zwischen Umsetzen und Speichern ausfiel; dann steht die Version noch in 'wartend'."""
    meldungen = []
    if ist is None:
        # Ohne Verweis startet nichts. Lieber die bekannte, sonst die höchste benutzbare Version als gar keine.
        for v in [z["aktiv"], z["vorherige"]] + sorted(vorhanden, key=ordnung, reverse=True):
            if v and v in vorhanden:
                meldungen.append("Verweis 'aktuell' fehlt oder ist ungültig – repariert: %s" % v)
                return v, meldungen
        meldungen.append("Verweis 'aktuell' fehlt oder ist ungültig, keine benutzbare Version vorhanden")
        return None, meldungen
    if z["aktiv"] != ist:
        if wartend == ist and z["aktiv"]:
            # Wechsel war schon umgesetzt, aber nicht gespeichert: jetzt nachholen (mit Probe). Wie beim Wechsel
            # selbst: war die bisherige noch in Probe, bleibt die vorherige die letzte bewährte.
            if not (z["probe"] and z["vorherige"]):
                z["vorherige"] = z["aktiv"]
            z["aktiv"] = ist
            z["probe"] = {"version": ist, "starts": 0}
            meldungen.append("Wechsel auf %s nachgetragen" % ist)
        else:
            z["aktiv"] = ist
            if z["probe"] and z["probe"]["version"] != ist:
                z["probe"] = None
            if z["vorherige"] == ist:
                z["vorherige"] = None
            meldungen.append("Version %s von außen gesetzt (install.sh/deploy.sh)" % ist)
    return None, meldungen


def boot_schritt(zustand, ist, vorhanden, wartend, zurueck, stabil=None):
    """Entscheidung beim Gerätestart (rein).

    zustand: geprüft (pruefe_zustand); ist: Version hinter 'aktuell' (None = Verweis fehlt/ungültig oder sein Ziel
    fehlt);
    vorhanden: benutzbare Versionen unter versionen/; wartend: gültige Version aus ZUSTAND/wartend oder None;
    zurueck: ZUSTAND/zurueck existiert; stabil: Version aus ZUSTAND/stabil oder None.
    Ergebnis: (neuer Zustand, Ziel für 'aktuell' oder None, Verlaufseinträge, Meldungen fürs Journal).
    'zurück' hat Vorrang vor einer wartenden Version und verwirft sie: Wer zurückgeht, soll beim nächsten Start
    nicht wieder nach vorn springen. Die verlassene Version kommt auf die Liste 'abgelehnt' (der Updater
    installiert sie nicht noch einmal von selbst). Kommt eine neue Version, während die aktive noch in Probe ist,
    bleibt die vorherige die letzte bewährte."""
    z = _kopie(zustand)
    eintraege = []
    if z["probe"] and stabil == z["probe"]["version"]:
        z["probe"] = None                               # in der letzten Sitzung stabil geworden
    reparatur, meldungen = _abgleich(z, ist, vorhanden, wartend)
    if reparatur:
        z["aktiv"] = reparatur
        if z["vorherige"] == reparatur:
            z["vorherige"] = None
        if z["probe"] and z["probe"]["version"] != reparatur:
            z["probe"] = None                           # eine Version in Probe bleibt in Probe
        return z, reparatur, eintraege, meldungen
    if ist is None:
        return z, None, eintraege, meldungen

    if zurueck:
        v = z["vorherige"]
        if v and v in vorhanden and v != ist:
            _ablehnen(z, ist)
            z["aktiv"], z["vorherige"], z["probe"] = v, None, None
            eintraege.append({"art": "zurueck", "von": ist, "nach": v})
            if wartend and wartend != ist:
                eintraege.append({"art": "verworfen", "version": wartend})
            return z, v, eintraege, meldungen
        meldungen.append("'zurück' vorgemerkt, aber keine vorherige Version vorhanden – nichts geändert")

    if wartend and wartend != ist:
        if wartend in z["abgelehnt"]:
            meldungen.append("wartende Version %s ist abgelehnt – verworfen" % wartend)
        elif wartend not in vorhanden:
            meldungen.append("wartende Version %s fehlt oder ist nicht sicher abgelegt – verworfen" % wartend)
        else:
            if not (z["probe"] and z["vorherige"]):
                z["vorherige"] = ist
            z["aktiv"] = wartend
            z["probe"] = {"version": wartend, "starts": 0}
            eintraege.append({"art": "wechsel", "von": ist, "nach": wartend})
            return z, wartend, eintraege, meldungen
    return z, None, eintraege, meldungen


def sitzung_schritt(zustand, ist, vorhanden, stabil):
    """Entscheidung vor jedem Start der Sitzung (rein). stabil: Version aus ZUSTAND/stabil oder None.
    Ergebnis wie boot_schritt; ein Ziel heißt hier Rücksprung."""
    z = _kopie(zustand)
    p = z["probe"]
    if p is None:
        return z, None, [], []
    if p["version"] != ist or z["aktiv"] != ist:
        z["probe"] = None
        return z, None, [], ["Probe für %s passt nicht zu 'aktuell' (%s) – beendet" % (p["version"], ist)]
    if stabil == ist:
        z["probe"] = None
        return z, None, [], ["Version %s ist stabil" % ist]
    if p["starts"] < MAX_STARTS:
        p["starts"] += 1
        return z, None, [], ["Version %s in Probe: Start %d von %d" % (ist, p["starts"], MAX_STARTS)]
    v = z["vorherige"]
    if v and v in vorhanden and v != ist:
        _ablehnen(z, ist)
        z["aktiv"], z["vorherige"], z["probe"] = v, None, None
        return (z, v, [{"art": "ruecksprung", "von": ist, "nach": v, "starts": p["starts"]}],
                ["Version %s nach %d Starts nicht stabil – zurück zu %s" % (ist, p["starts"], v)])
    z["probe"] = None
    return (z, None, [{"art": "ruecksprung_unmoeglich", "version": ist}],
            ["Version %s nach %d Starts nicht stabil, aber keine vorherige Version vorhanden" % (ist, p["starts"])])


def aufzuraeumen(namen, aktiv, vorherige):
    """Einträge unter versionen/, die weg dürfen (rein): alte Versionen außer aktiv und vorherige, dazu
    abgebrochene Entpack-Ordner (.neu-*). Unbekannte Namen bleiben (der Starter löscht nur, was er kennt).
    Ohne gültige aktive Version wird nichts gelöscht."""
    if not gueltige_version(aktiv):
        return []
    behalten = {aktiv, vorherige}
    return sorted(n for n in namen
                  if (gueltige_version(n) and n not in behalten) or n.startswith(".neu-"))


def aus_eingang(namen, wartend):
    """Was beim Gerätestart mit BASIS/eingang geschieht (rein) -> (zu übernehmende Version oder None, wegzuräumende
    Namen). Übernommen wird nur die wartende Version. Alles andere (eine ersetzte ältere Version, abgebrochene
    Entpack-Ordner .neu-*, fremde Namen) kommt weg: eingang/ gehört allein dem Updater."""
    nehmen = wartend if gueltige_version(wartend) and wartend in namen else None
    return nehmen, sorted(n for n in namen if n != nehmen)


# --- Dateien ---------------------------------------------------------------------------------------------------

def ist_version(basis):
    """Version hinter BASIS/aktuell oder None (fehlt, kein Verweis, falsches Ziel)."""
    try:
        ziel = os.readlink(os.path.join(basis, "aktuell"))
    except OSError:
        return None
    teile = ziel.split("/")
    if len(teile) == 2 and teile[0] == "versionen" and gueltige_version(teile[1]):
        return teile[1]
    return None


def versionen_auf_platte(basis, uid=0):
    """(benutzbare Versionen, alle Namen) unter BASIS/versionen. Benutzbar: gültiger Name, echter Ordner (kein
    Verweis), gehört uid (root), für Gruppe und andere nicht schreibbar."""
    ordner = os.path.join(basis, "versionen")
    try:
        st = os.lstat(ordner)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != uid or st.st_mode & 0o022:
            return set(), []                    # versionen/ selbst nicht sicher: nichts benutzen, nichts löschen
        namen = os.listdir(ordner)
    except OSError:
        return set(), []
    gut = set()
    for n in namen:
        if not gueltige_version(n):
            continue
        try:
            st = os.lstat(os.path.join(ordner, n))
        except OSError:
            continue
        if stat.S_ISDIR(st.st_mode) and st.st_uid == uid and not st.st_mode & 0o022:
            gut.add(n)
    return gut, namen


def setze_aktuell(basis, version):
    """'aktuell' atomar auf versionen/<version> setzen: neuen Verweis anlegen, dann rename."""
    if not gueltige_version(version):
        raise ValueError("ungültige Version: %r" % (version,))
    ziel = "versionen/" + version
    if not stat.S_ISDIR(os.lstat(os.path.join(basis, ziel)).st_mode):
        raise NotADirectoryError(os.path.join(basis, ziel))
    tmp = os.path.join(basis, ".aktuell-" + secrets.token_hex(6))
    os.symlink(ziel, tmp)
    try:
        os.replace(tmp, os.path.join(basis, "aktuell"))
    except OSError:
        os.unlink(tmp)
        raise
    _ordner_sync(basis)


def _ordner_sync(pfad):
    fd = os.open(pfad, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _lies(pfad, limit=64 * 1024):
    try:
        fd = os.open(pfad, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as f:
        return f.read(limit).decode("utf-8", "replace")


def _schreibe(pfad, daten):
    tmp = pfad + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(daten)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, pfad)
    _ordner_sync(os.path.dirname(pfad))


def _weg(pfad):
    try:
        os.unlink(pfad)
    except FileNotFoundError:
        pass


def _wegraeumen(pfad):
    if os.path.islink(pfad) or not os.path.isdir(pfad):
        _weg(pfad)
    else:
        shutil.rmtree(pfad)


def _sicherer_ordner(pfad, uid):
    """Echter Ordner (kein Verweis), gehört uid, für Gruppe und andere nicht schreibbar."""
    try:
        st = os.lstat(pfad)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and st.st_uid == uid and not st.st_mode & 0o022


def eingang_uebernehmen(basis, wartend, uid=0):
    """Beim Gerätestart, vor allem anderen: die wartende Version aus eingang/ nach versionen/ holen (umbenennen im
    selben Dateisystem) und eingang/ leeren. Der Einstellungs-Dienst darf nur in eingang/ schreiben, nie in
    versionen/: Code von dort läuft auch als root ohne Sandbox (ExecStartPre=+). Übernommen wird nur ein sicherer
    Ordner, nie über einen vorhandenen versionen/<version>, und nur, wenn eingang/ und versionen/ selbst sicher
    sind. -> Meldungen fürs Journal."""
    eingang, versionen = os.path.join(basis, "eingang"), os.path.join(basis, "versionen")
    try:
        namen = os.listdir(eingang)
    except FileNotFoundError:
        return []
    if not namen:
        return []
    if not _sicherer_ordner(eingang, uid) or not _sicherer_ordner(versionen, uid):
        return ["eingang/ nicht angefasst: eingang/ oder versionen/ ist nicht sicher"]
    meldungen = []
    nehmen, weg = aus_eingang(namen, wartend)
    if nehmen is not None:
        quelle, ziel = os.path.join(eingang, nehmen), os.path.join(versionen, nehmen)
        if not _sicherer_ordner(quelle, uid):
            meldungen.append("eingang/%s ist kein sicherer Ordner: nicht übernommen" % nehmen)
            weg.append(nehmen)
        elif os.path.lexists(ziel):
            meldungen.append("versionen/%s gibt es schon: eingang/%s nicht übernommen" % (nehmen, nehmen))
            weg.append(nehmen)
        else:
            os.rename(quelle, ziel)
            _ordner_sync(versionen)
            meldungen.append("übernommen: eingang/%s -> versionen/%s" % (nehmen, nehmen))
    for n in sorted(weg):
        _wegraeumen(os.path.join(eingang, n))
        meldungen.append("weggeräumt: eingang/%s" % n)
    _ordner_sync(eingang)
    return meldungen


def lies_version(pfad):
    """Inhalt von ZUSTAND/wartend oder ZUSTAND/stabil: gültige Version oder None."""
    text = _lies(pfad, 256)
    if text is None:
        return None
    v = text.strip()
    return v if gueltige_version(v) else None


def lies_zustand(ordner):
    text = _lies(os.path.join(ordner, "zustand.json"))
    if text is None:
        return leer(), []
    try:
        return pruefe_zustand(json.loads(text)), []
    except ValueError:
        return leer(), ["zustand.json ist kein gültiges JSON – neu angelegt"]


def verlauf_anhaengen(ordner, eintraege, jetzt):
    if not eintraege:
        return
    text = _lies(os.path.join(ordner, "verlauf.json"))
    try:
        alt = json.loads(text) if text else []
    except ValueError:
        alt = []
    if not isinstance(alt, list):
        alt = []
    zeit = jetzt.strftime("%Y-%m-%dT%H:%M:%SZ")
    neu = [dict(e, zeit=zeit, quelle="starter") for e in eintraege]
    _schreibe(os.path.join(ordner, "verlauf.json"),
              json.dumps((alt + neu)[-MAX_VERLAUF:], ensure_ascii=False, indent=1) + "\n")


def _systemctl(args):
    return subprocess.run(["systemctl"] + args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, timeout=30).returncode


def lauf(modus, basis=BASIS, ordner=ZUSTAND, uid=0, jetzt=None, systemctl=_systemctl, log=None):
    """Ein Lauf (boot oder sitzung) mit Dateien. Gibt die Meldungen zurück; Ausnahmen gehen an den Aufrufer."""
    log = log if log is not None else []
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    os.makedirs(ordner, mode=0o755, exist_ok=True)
    zustand, meldungen = lies_zustand(ordner)
    log.extend(meldungen)
    if modus == "boot":
        try:
            log.extend(eingang_uebernehmen(basis, lies_version(os.path.join(ordner, "wartend")), uid))
        except OSError as e:        # der Rest des Gerätestarts (etwa ein vorgemerktes „zurück“) läuft trotzdem
            log.append("eingang/: %s" % e)
    ist = ist_version(basis)
    vorhanden, namen = versionen_auf_platte(basis, uid)
    if modus == "boot":
        if ist is not None and not os.path.lexists(os.path.join(basis, "versionen", ist)):
            # Verweis ins Leere: jede Unit scheitert an ihrem Arbeitsordner, auch der Starter vor der Sitzung. Wie
            # ein fehlender Verweis behandeln (reparieren). Ein vorhandener, aber unsicherer Ordner bleibt, wie er ist.
            log.append("Verweis 'aktuell' zeigt auf versionen/%s, den es nicht gibt" % ist)
            ist = None
        wartend = lies_version(os.path.join(ordner, "wartend"))
        zurueck = os.path.lexists(os.path.join(ordner, "zurueck"))
        stabil = lies_version(os.path.join(ordner, "stabil"))
        neu, ziel, eintraege, meldungen = boot_schritt(zustand, ist, vorhanden, wartend, zurueck, stabil)
    elif modus == "sitzung":
        stabil = lies_version(os.path.join(ordner, "stabil"))
        neu, ziel, eintraege, meldungen = sitzung_schritt(zustand, ist, vorhanden, stabil)
    else:
        raise ValueError("unbekannter Aufruf: %r" % (modus,))
    log.extend(meldungen)
    if ziel:
        setze_aktuell(basis, ziel)
        log.append("'aktuell' zeigt jetzt auf %s" % ziel)
    if neu != zustand or not os.path.exists(os.path.join(ordner, "zustand.json")):
        _schreibe(os.path.join(ordner, "zustand.json"), json.dumps(neu, ensure_ascii=False, indent=1) + "\n")
    if modus == "boot":
        if neu["probe"] and neu["probe"]["starts"] == 0 and ziel:
            _weg(os.path.join(ordner, "stabil"))      # eine alte Marke darf die neue Probe nicht bestehen
        _weg(os.path.join(ordner, "wartend"))
        _weg(os.path.join(ordner, "zurueck"))
    verlauf_anhaengen(ordner, eintraege, jetzt)
    if modus == "boot":
        aktiv = ist_version(basis)
        if aktiv not in vorhanden:                      # nur aufräumen, wenn 'aktuell' sicher auf etwas zeigt
            aktiv = None
            log.append("nichts weggeräumt: 'aktuell' zeigt auf keine benutzbare Version")
        for n in aufzuraeumen(namen, aktiv, neu["vorherige"]):
            _wegraeumen(os.path.join(basis, "versionen", n))
            log.append("weggeräumt: versionen/%s" % n)
    if modus == "sitzung" and ziel:
        # Nicht blockierend: der Starter läuft selbst als Teil eines Startauftrags.
        rc = systemctl(["--no-block", "restart", EINSTELLUNGS_DIENST])
        log.append("Einstellungs-Dienst neu gestartet (rc %s)" % rc)
    return log


def main(argv=None, aus=None):
    argv = sys.argv[1:] if argv is None else argv
    aus = aus or sys.stderr
    if len(argv) != 1 or argv[0] not in ("boot", "sitzung"):
        print("Aufruf: starter.py boot|sitzung", file=aus)
        return 0
    log = []
    try:
        lauf(argv[0], log=log)
    except Exception as e:      # nie die Sitzung aufhalten
        log.append("Fehler (%s): %s" % (type(e).__name__, e))
    for zeile in log:
        print("starter %s: %s" % (argv[0], zeile), file=aus)
    return 0


if __name__ == "__main__":
    sys.exit(main())
