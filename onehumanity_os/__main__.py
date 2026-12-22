"""Startpunkt: python3 -m onehumanity_os

Umgebung:
  ONEHUMANITY_RUNTIME_DIR   Laufzeitverzeichnis (tmpfs); sonst XDG_RUNTIME_DIR
  ONEHUMANITY_API_PORT      TCP-Port der Shell-API auf 127.0.0.1 (Standard 7777)
  ONEHUMANITY_HEADLESS      1 = Sway ohne Bildschirm (Tests)
  ONEHUMANITY_SHELL_DIR     Verzeichnis mit index.html, shell.js, shell.css
  ONEHUMANITY_STATE_DIR     Zustandsverzeichnis (~/.local/state/onehumanity-os)
  ONEHUMANITY_OLD_STATE_DIR altes Arbeitsraum-Verzeichnis, wird einmalig migriert
  ONEHUMANITY_LAYOUT        Layout neuer, leerer Ausgaben (Standard full: ein Plus, 21.12.; bis dahin halves)
  ONEHUMANITY_NETSPERRE     1 = Web-Kacheln nur in der gesperrten cgroup starten (sonst Abbruch)
  ONEHUMANITY_STABIL_NACH   Sekunden nach der ersten Shell-Anfrage, ab denen ein Start als stabil gilt (Standard 30)
  ONEHUMANITY_TESTSCHALTER_ABSTURZ_URL
                            nur Tests (Profil dev, Drop-in des headless-Dienstes): der Daemon beendet sich
                            hart, wenn er beim Wiederherstellen eine Kachel mit dieser URL öffnet
  ONEHUMANITY_TESTSCHALTER_DEBIAN
                            nur Tests (Profil dev, Drop-in): http://127.0.0.1:<port> statt deb.debian.org für die
                            Release-Datei von Debian stable (großer Sprung, Updater U7a)
  ONEHUMANITY_TESTSCHALTER_STROM
                            nur Tests (Profil dev, Drop-in): absoluter Ordner, der /sys/class/power_supply ersetzt
                            (dazu die Datei chassis_type); so spielt der VM-Test einen Laptop am Akku (Stromsparen S5)
  ONEHUMANITY_TESTSCHALTER_NEUSTART
                            nur Tests (Profil dev, Drop-in): absoluter Ordner mit reboot-required, dpkg.log, lists/
                            und stat statt der Dateien des Systems (Neustart nötig oder empfohlen, Updater U6a)
  ONEHUMANITY_TESTSCHALTER_OHNE_LAN
                            nur Tests (Profil dev, Drop-in): 1 = die Einrichtung tut so, als hinge kein
                            Kabel und gäbe es WLAN (der WLAN-Schritt erscheint auch in der VM; die
                            Netzsuche meldet dort „kein WLAN-Gerät“)
"""
from __future__ import annotations

import logging
import os
import secrets
import signal
import sys
import threading
import time
from urllib.parse import quote

from . import layout as L
from .compositor_sway import SwayCompositor
from .core import Core
from .state import ensure_dir, migrate
from .server import Api, TcpServer, UnixServer
from .sway_ipc import IpcError
from .tiles import WebviewProcess
from .tiles import laufende as webviews_laufende

log = logging.getLogger("onehumanity_os")


def bindings():
    """Tastenkürzel -> Befehl wie bei onectl befehl … (keine Logik in der Sway-Konfiguration: Sway meldet das Kürzel,
    der Daemon führt den Befehl aus, compositor_sway.KUERZEL_NOP, commands.Tastenkuerzel).

    Super (Mod4) ist die Hauptbelegung. Ctrl+Alt ist der Ersatz für Umgebungen,
    in denen Super nicht ankommt (z. B. QEMU-Fenster auf macOS).
    Super+1..9 ist für Arbeitsräume reserviert und deshalb hier nicht belegt.
    Übersicht: docs/shortcuts.md
    """
    out = []

    def b(keys, *args):
        out.append((keys, ["befehl"] + list(args)))

    for i, name in enumerate(L.LAYOUT_NAMES, 1):
        b("Mod4+Ctrl+%d" % i, "layout.setzen", name)
        b("Ctrl+Alt+%d" % i, "layout.setzen", name)
    # Zentrale Suche: Super antippen (Sway löst --release nur aus, wenn keine andere Taste dazwischen kam),
    # Super+Leertaste wie Cmd+Leertaste, Ctrl+Alt+Leertaste als Ersatz. Tab allein bleibt frei (Formulare).
    b("--release Super_L", "suche.umschalten")
    b("--release Super_R", "suche.umschalten")
    b("Mod4+space", "suche.umschalten")
    b("Ctrl+Alt+space", "suche.umschalten")
    for mod in ("Mod4", "Ctrl+Alt"):
        for n in range(1, 10):
            b("%s+Shift+%d" % (mod, n), "favorit.oeffnen", str(n))
        b("%s+m" % mod, "favorit.hinzufuegen")
        b("%s+Right" % mod, "kachel.verschieben", "weiter")
        b("%s+Left" % mod, "kachel.verschieben", "zurueck")
        b("%s+Up" % mod, "kachel.verschieben", "oben")          # ins Feld darüber bzw. darunter (10.12.)
        b("%s+Down" % mod, "kachel.verschieben", "unten")
        b("%s+Shift+Right" % mod, "kachel.verschieben", "andere-ausgabe")
        b("%s+Shift+Left" % mod, "kachel.verschieben", "andere-ausgabe")
        # Desktops (mehr Kacheln als Felder): nächster / voriger, jeweils ringsum
        b("%s+Tab" % mod, "seite.weiter")
        b("%s+Shift+Tab" % mod, "seite.zurueck")
        b("%s+q" % mod, "kachel.schliessen")
        b("%s+Return" % mod, "leiste.fokus")
        b("%s+l" % mod, "sperre.sperren")
        b("%s+r" % mod, "aufteilung.anpassen")       # Ränder der Aufteilung ziehen (Speichern/Abbrechen in der Leiste)
        # Fenster der Ansicht (6.12.): ein weiteres dazu, die aktive allein zeigen, Dateien und Einstellungen
        b("%s+n" % mod, "suche.neues_fenster")
        b("%s+f" % mod, "kachel.allein")
        b("%s+e" % mod, "dateien.oeffnen")
        b("%s+i" % mod, "einstellungen.oeffnen")
    # Fokus von Fenster zu Fenster wie gewohnt. Kein Strg+Alt-Ersatz: Strg+Alt+Tab wechselt schon den Desktop
    # (ob Alt+Tab im QEMU-Fenster auf macOS ankommt, ist nicht eigens geprüft; docs/shortcuts.md)
    b("Mod1+Tab", "kachel.fokus", "weiter")
    b("Mod1+Shift+Tab", "kachel.fokus", "zurueck")
    # Zurück und Vor wie in einem Browser-Tab (PLAN.md 3n): drei Finger auf dem Touchpad nach rechts bzw. links (zwei
    # Finger scrollen die Seite). Alt+Pfeil und die Maustasten Zurück und Vor fängt cog selbst (Patch 0016).
    b("swipe:3:right", "kachel.zurueck")
    b("swipe:3:left", "kachel.vor")
    return out


def startbild_beenden_einmal(einstellungen, core, spaetestens=10.0):
    """Plymouth beenden, sobald Sway zeichnet: nach der ersten Anfrage der Leiste, spätestens nach `spaetestens`
    Sekunden. Vorher hat die Sitzung Plymouth nur abgeschaltet (systemd-Unit: "plymouth deactivate"); erst
    beenden, wenn Sway den Bildschirm hat, sonst blitzt dazwischen die Konsole auf. Der Einstellungs-Dienst
    startet parallel zur Sitzung – darum einige Versuche."""
    from .core import ApiError
    erledigt = threading.Event()

    def beenden():
        for _ in range(40):
            try:
                erg = einstellungen.dienst("startbild.ende") or {}
                if erg.get("beendet"):
                    log.info("Startbild beendet")
                return
            except ApiError as e:
                if e.code != "service_unavailable":
                    log.warning("Startbild nicht beendet: %s", e.message)
                    return
            time.sleep(0.5)
        log.warning("Startbild nicht beendet: Einstellungs-Dienst nicht erreichbar")

    def einmal():
        if not erledigt.is_set():
            erledigt.set()
            threading.Thread(target=beenden, name="startbild", daemon=True).start()

    core.bei_erster_shell.append(einmal)
    t = threading.Timer(spaetestens, einmal)
    t.daemon = True
    t.start()


def eigene_version(paket=None):
    """Updater U3: die OS-Version, aus der dieser Daemon läuft, also der Versionsordner über dem Paket
    (.../versionen/<version>/onehumanity_os). Wird beim Start bestimmt, denn der Verweis 'aktuell' kann sich
    danach ändern. None, wenn der Code nicht in einem Versionsordner liegt (Entwicklung, Unit-Tests)."""
    paket = paket or os.path.dirname(os.path.realpath(__file__))
    kopf, name = os.path.split(os.path.dirname(paket))
    return name if os.path.basename(kopf) == "versionen" else None


def _an_starter_melden(einstellungen, befehl, version, was, versuche, pause, timeout=None):
    """Updater U3: eine Meldung an den Starter über den Einstellungs-Dienst (er schreibt die Marke), mit der
    OS-Version, aus der dieser Daemon läuft. Der Dienst nimmt sie nur für die aktive Version an."""
    from .core import ApiError
    if version is None:
        log.info("Meldung „%s“ entfällt: der Daemon läuft nicht aus einem Versionsordner", was)
        return False
    for i in range(versuche):
        try:
            einstellungen.dienst(befehl, {"version": version}, timeout=timeout)
            log.info("OS-Version %s: „%s“ gemeldet", version, was)
            return True
        except ApiError as e:
            # Nur ein Dienst, der gerade nicht antwortet (z. B. Neustart), ist einen neuen Versuch wert
            if e.code not in ("service_unavailable", "bad_service_reply"):
                log.warning("Meldung „%s“ für %s abgelehnt: %s", was, version, e.message)
                return False
            if i + 1 < versuche:
                time.sleep(pause)
    log.error("OS-Version %s: „%s“ nicht gemeldet, Einstellungs-Dienst nicht erreichbar", version, was)
    return False


def stabil_melden(einstellungen, version, versuche=6, pause=5.0):
    """Updater U3: Der Starter zählt die Starts einer neuen OS-Version (Probe); die Marke „stabil“ beendet die
    Probe. Der Daemon meldet sie, sobald der Start nach der Regel des sicheren Starts stabil ist (zuletzt.py)."""
    return _an_starter_melden(einstellungen, "update.stabil", version, "stabil", versuche, pause)


def sauber_melden(einstellungen, version, versuche=2, pause=0.5, timeout=1.0):
    """Updater U3: Der Daemon wurde sauber beendet (Neustart, Ausschalten, Neustart der Sitzung), nachdem die Shell
    ihn erreicht hatte. Die Marke „sauber“ sagt dem Starter: Dieser Start einer Version in Probe zählt nicht. Kurz
    gehalten, damit das Herunterfahren nicht wartet: höchstens 2 × 1 s + 0,5 s (der Dienst antwortet sonst in
    Millisekunden). Er läuft dann noch: Die Sitzung startet nach ihm (After=) und wird deshalb vor ihm angehalten."""
    return _an_starter_melden(einstellungen, "update.sauber", version, "sauber beendet", versuche, pause, timeout)


class Beenden(BaseException):
    """Erstes SIGTERM/SIGINT: bricht im Haupt-Thread das Warten auf Sway ab; geordnet_beenden übernimmt.
    BaseException wie KeyboardInterrupt: kein `except Exception` fängt es ab."""


class Signale:
    """SIGTERM und SIGINT. Der Handler merkt sich nur das Signal (keine Locks, kein Warten). Solange der Haupt-Thread
    auf Sway wartet (abbrechen), wirft das erste Signal Beenden; danach bricht keins mehr etwas ab."""

    def __init__(self):
        self.empfangen = []
        self.abbrechen = True

    def einrichten(self):
        signal.signal(signal.SIGTERM, self._handler)
        signal.signal(signal.SIGINT, self._handler)

    def _handler(self, sig, _frm):
        self.empfangen.append(sig)
        if self.abbrechen:
            self.abbrechen = False
            raise Beenden()


def _schritt(name, fn, *args):
    """Ein Schritt des Beendens: ein Fehler darf die folgenden Schritte nicht verhindern."""
    try:
        return fn(*args)
    except Exception:
        log.exception("Beenden: %s fehlgeschlagen", name)
        return None


def alle_webviews(prozesse, laufende):
    """Die Webviews, die der Kern eben beendet hat, und alle übrigen, deren Ende noch aussteht (z. B. eine gerade
    geschlossene Kachel, die der Kern schon vergessen hat). Wer noch gar nicht beendet wird, bekommt jetzt SIGTERM."""
    alle = list(prozesse)
    bekannt = {id(p) for p in alle}
    for p in laufende():
        if id(p) in bekannt:
            continue
        if not p.stopping:
            p.stop()
        alle.append(p)
    return alle


def webviews_abwarten(prozesse, frist):
    """Wartet höchstens frist Sekunden (zusammen), bis alle Webviews samt Kindern beendet und ihre Profile gelöscht
    sind (tiles.WebviewProcess.warten). Gibt die Zahl der nicht beendeten zurück."""
    ende = time.monotonic() + frist
    return len([p for p in prozesse if not p.warten(max(0.0, ende - time.monotonic()))])


# Höchstdauer der Schritte von geordnet_beenden in Sekunden. TimeoutStopSec der Units liegt darüber (Unit-Test).
BEENDEN_SAUBER_S = 2.5          # Meldung „sauber“ an den Starter (sauber_melden: 2 Versuche à 1 s, 0,5 s Pause)
BEENDEN_WEBVIEWS_S = 8.0
BEENDEN_EBENE_S = 1.0           # je Stufe: stdin zu, SIGTERM, SIGKILL
BEENDEN_SWAY_S = 5.0
BEENDEN_HOECHSTENS_S = BEENDEN_SAUBER_S + BEENDEN_WEBVIEWS_S + 3 * BEENDEN_EBENE_S + BEENDEN_SWAY_S


def geordnet_beenden(zuletzt, core, ebene, comp, profile=None, laufende=lambda: [], webviews_s=BEENDEN_WEBVIEWS_S,
                     ebene_s=BEENDEN_EBENE_S, sway_s=BEENDEN_SWAY_S):
    """Beenden auf SIGTERM (Neustart, Herunterfahren, systemctl stop). Die Units setzen KillMode=mixed: systemd
    schickt SIGTERM nur dem Daemon und beendet erst nach dessen Ende, was noch übrig ist (SIGKILL). Reihenfolge:
      1. letzten Stand sichern, solange Sway und alle Kacheln laufen (bisher bekamen alle das Signal zugleich; war
         Sway schneller, fehlte die Änderung der letzten Sekunde), dann dem Starter das saubere Ende melden
         (Updater U3, beides in zuletzt.sauber_beenden; die Meldung höchstens BEENDEN_SAUBER_S);
      2. alle Webviews schließen (höflich, dann SIGTERM) und warten, bis ihre Prozesse weg und die Profile gelöscht
         sind, auch die, die gerade schon enden (laufende: tiles.laufende) – ab hier startet der Kern nichts mehr neu;
      3. die System-Ebene (endet selbst, kein Rückfall, kein Neustart);
      4. Sway (SIGTERM, siehe SwayCompositor.stop).
    Gibt den Exit-Code von Sway zurück (None, wenn es nach sway_s noch läuft; dann beendet es systemd)."""
    _schritt("Stand sichern", zuletzt.sauber_beenden)
    prozesse = _schritt("Webviews schließen", core.shutdown, True) or []
    prozesse = _schritt("übrige Webviews beenden", alle_webviews, prozesse, laufende) or prozesse
    offen = _schritt("Webviews abwarten", webviews_abwarten, prozesse, webviews_s)
    if offen:
        log.warning("Beenden: %d von %d Webviews nach %.0f s nicht beendet", offen, len(prozesse), webviews_s)
    _schritt("System-Ebene beenden", ebene.stop, ebene_s)
    _schritt("Sway beenden", comp.stop)
    code = _schritt("auf Sway warten", comp.wait, sway_s)
    if code is None:
        log.warning("Beenden: Sway läuft nach %.0f s noch – systemd beendet es", sway_s)
    try:
        reste = sorted(os.listdir(profile)) if profile else []
    except OSError:
        reste = []
    if reste:
        log.warning("Beenden: Profile nicht gelöscht: %s", ", ".join(reste[:20]))
    log.info("Beendet: %d Webviews, %s, Sway Code %s", len(prozesse),
             "Profile gelöscht" if not reste else "%d Profile übrig" % len(reste), code)
    return code


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s: %(message)s", stream=sys.stderr)
    meine_version = eigene_version()        # Updater U3: gleich beim Start, bevor sich 'aktuell' ändern kann
    meine_ordner = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))   # dort liegt CHANGELOG.json (U6b)
    # Eigene Variable: in der tty-Sitzung setzt PAM XDG_RUNTIME_DIR auf /run/user/UID.
    rt = os.environ.get("ONEHUMANITY_RUNTIME_DIR") or os.environ.get("XDG_RUNTIME_DIR")
    if not rt or not os.path.isdir(rt):
        log.error("ONEHUMANITY_RUNTIME_DIR/XDG_RUNTIME_DIR fehlt")
        return 2
    os.chmod(rt, 0o700)
    port = int(os.environ.get("ONEHUMANITY_API_PORT", "7777"))
    here = os.path.dirname(os.path.abspath(__file__))
    shell_dir = os.environ.get("ONEHUMANITY_SHELL_DIR", os.path.join(os.path.dirname(here), "shell"))
    state_dir = ensure_dir(os.environ.get("ONEHUMANITY_STATE_DIR", os.path.join(rt, "state")))
    ws_dir = os.path.join(state_dir, "workspaces")
    try:
        migrate(os.environ.get("ONEHUMANITY_OLD_STATE_DIR", ""), ws_dir)
    except OSError as e:  # Migration darf den Start nie verhindern
        log.error("Migration des alten Zustands fehlgeschlagen: %s", e)
    headless = os.environ.get("ONEHUMANITY_HEADLESS") == "1"
    profiles = os.path.join(rt, "profiles")
    os.makedirs(profiles, mode=0o700, exist_ok=True)

    # Netzsperre (E2): Web-Kacheln laufen in <eigene cgroup>/web, jede in ihrer eigenen cgroup darunter (S2); die
    # nft-Regeln hat ExecStartPre (root) geladen. Gefordert, aber nicht vorhanden -> nicht starten.
    web_cgroup = None
    regler = False                  # cpu-Regler für die Kachel-cgroups (Stromsparen S4: Drosseln)
    grenz_regler = False            # dazu Speicher und Prozesse: Grenzen der Desktop-Programme (3i S5)
    if os.environ.get("ONEHUMANITY_NETSPERRE") == "1":
        from .cgroups import einrichten
        from .netguard import CGROOT, WEB, own_cgroup
        dienst_cgroup = os.path.join(CGROOT, own_cgroup())
        web_cgroup = os.path.join(dienst_cgroup, WEB)
        if not (os.access(web_cgroup, os.W_OK) and os.access(os.path.join(web_cgroup, "cgroup.procs"), os.W_OK)):
            log.error("Netzsperre gefordert, aber %s fehlt oder ist nicht beschreibbar – Abbruch", web_cgroup)
            return 3
        # Vor jedem Kindprozess: Daemon nach kern, dann die Regler für die Kacheln (cgroups.py): cpu, dazu memory
        # und pids für die Grenzen der Desktop-Programme (3i S5)
        aufbau = einrichten(dienst_cgroup, web_cgroup)
        regler = aufbau["regler"]
        grenz_regler = aufbau["regler"] and aufbau["grenzen"]
        log.info("Netzsperre: Web-Kacheln je in einer eigenen cgroup unter %s; Daemon in kern: %s, cpu-Regler: %s, "
                 "Regler für Speicher und Prozesse: %s", web_cgroup, "ja" if aufbau["kern"] else "nein",
                 "ja" if aufbau["regler"] else "nein", "ja" if aufbau["grenzen"] else "nein")

    # Token je Sitzung: 256 Bit aus dem Betriebssystem-Zufall.
    token = secrets.token_urlsafe(32)
    # Eigenes Token für die Such-Seite: darf nur Vorschläge holen und die Befehle aus suche.BEFEHLE.
    suche_token = secrets.token_urlsafe(32)
    # Eigenes Token für die Vorlagen-Kachel: darf nur GET /api/variablen (lesen).
    vorlage_token = secrets.token_urlsafe(32)
    # Eigenes Token für die Dateien-Kachel: Liste, Vorschau und nur die Datei-Befehle (server.DATEIEN_BEFEHLE).
    dateien_token = secrets.token_urlsafe(32)
    # Eigenes Token für die Einstellungs-Kachel: Zustand lesen und nur server.EINSTELLUNGEN_BEFEHLE.
    einstellungen_token = secrets.token_urlsafe(32)
    # Mitgelieferte Apps (G): Notizen (nur notiz.* und Lesen in ~/Dateien/Notizen), Rechner (gar keine API).
    notizen_token = secrets.token_urlsafe(32)
    rechner_token = secrets.token_urlsafe(32)
    # Eigenes Token für die Sperr-Seite: nur ihr Zustand, ihr Bild und sperre.entsperren.
    sperre_token = secrets.token_urlsafe(32)
    # Eigenes Token für die Einrichtung (erster Start): ihr Zustand, WLAN-Liste, Zeitzonen, server.EINRICHTUNG_BEFEHLE.
    einrichtung_token = secrets.token_urlsafe(32)
    # Eigenes Token für die Store-Kachel (A5): installierte Apps, Anfrage, nur server.STORE_BEFEHLE.
    store_token = secrets.token_urlsafe(32)
    # Eigenes Token für die Inbox (Updater U6b): nur server.INBOX_BEFEHLE.
    inbox_token = secrets.token_urlsafe(32)
    hinweis_token = secrets.token_urlsafe(32)      # Hinweis „Was ist neu?“: darf nur inbox.oeffnen
    # Ansicht (7.12.): nur die Datei einer offenen Ansicht lesen (über deren Kennung im Fragment), keine Befehle.
    ansicht_token = secrets.token_urlsafe(32)
    # Dateiauswahl (K4): die Dateien-Seite zum Wählen für eine Kachel, nur lesen und server.DATEIWAHL_BEFEHLE.
    dateiwahl_token = secrets.token_urlsafe(32)

    from .core import AKZENT, DESKTOP_BG
    from .einstellungen import gespeicherte_farben
    bg, akzent = gespeicherte_farben(state_dir, DESKTOP_BG, AKZENT)
    comp = SwayCompositor(rt, bindings(), headless=headless, log_path=os.path.join(rt, "sway.log"),
                          bg=bg, akzent=akzent)
    comp.start()
    log.info("Sway läuft (Wayland: %s)", comp.wayland_display)

    # Browser-Cache der Web-Kacheln auf der Platte (ein Ordner je Website, Größe begrenzt). Ohne Ordner
    # (Entwicklung auf dem Host) bleibt der Cache wie alles andere im Profil auf tmpfs.
    webcache = None
    cache_root = os.environ.get("ONEHUMANITY_CACHE_DIR")
    if cache_root:
        from .einstellungen import browser_cache_an
        from .webcache import WebCache
        webcache = WebCache(os.path.join(cache_root, "web"), an=browser_cache_an(state_dir))
        webcache.aufraeumen_spaeter()

    # Account-Manager H3: Cookies und Website-Daten je Website im verschlüsselten Speicher, solange er offen ist
    # (Stand vom Einstellungs-Dienst über die Sperre; die entsteht erst weiter unten). Sonst tmpfs wie bisher.
    from .webprofil import WebProfil, weg_leeren
    sperre_da = []
    webprofil = WebProfil(offen=lambda: bool(sperre_da) and sperre_da[0].speicher_offen())

    def weg_leeren_spaeter():
        """Inhalt beiseitegelegter Speicher löschen (nach „Passwort entfernen“, nur dev; Reste beim Start)."""
        threading.Thread(target=weg_leeren, name="speicher-weg", daemon=True).start()
    weg_leeren_spaeter()

    def make_process(key, url, bg, on_exit, on_url=None, app=None, inhaltsfilter=None):
        # Web-Kacheln in die gesperrte cgroup; die Shell (System-Kachel) bleibt draußen.
        # Installierte Apps (app = meine_apps.start) sind Web-Kacheln: gleiche cgroup und Sandbox, dazu der
        # Ordner ihrer Version (--dir-handler) und ihr Datenordner; der Website-Cache gilt für sie nicht.
        # WebAssembly nur mit "wasm": true im Manifest; laden nur von den Domains aus dem Manifest (Inhaltsfilter).
        web = key.startswith("tile-")
        return WebviewProcess(key, url, os.path.join(profiles, key), comp.client_env(), bg=bg,
                              on_exit=on_exit, on_url=on_url, cgroup_dir=web_cgroup if web else None,
                              cache=webcache if web and app is None else None,
                              webprofil=webprofil if web and app is None else None,
                              app_ordner=app["ordner"] if app else None, daten_dir=app["daten"] if app else None,
                              wasm_aus=bool(app) and not app["wasm"],
                              inhaltsfilter=app["inhaltsfilter"] if app else inhaltsfilter,
                              eingang=app.get("eingang") if app else None, sprache=sprache_jetzt[0]())

    # Sprache der Oberfläche fürs Fragment jeder Seite (texte.js zeigt so gleich die richtige Sprache);
    # die Einstellungen entstehen erst nach dem Core, bis dahin gilt der Standard.
    sprache_jetzt = [lambda: "de"]

    def seite(pfad, tok, extra=""):
        # Token im URL-Fragment: wird nie an einen Server gesendet und taucht in keinem Log auf.
        return "http://127.0.0.1:%d%s#token=%s%s&sprache=%s" % (port, pfad, tok, extra, sprache_jetzt[0]())

    def shell_url(output):
        return seite("/", token, "&output=" + quote(output, safe=""))

    try:
        gap = int(os.environ.get("ONEHUMANITY_GAP", "12"))
    except ValueError:
        gap = -1
    if gap < 0 or gap > 64 or gap % 2:
        log.error("ONEHUMANITY_GAP muss eine gerade Zahl 0..64 sein")
        return 2
    def suche_url():
        return seite("/suche", suche_token)

    def vorlage_url():
        return seite("/vorlage", vorlage_token)

    def dateien_url():
        return seite("/dateien", dateien_token)

    def einstellungen_url():
        return seite("/einstellungen", einstellungen_token)

    def sperre_url():
        return seite("/sperre", sperre_token)

    def einrichtung_url():
        return seite("/einrichtung", einrichtung_token)

    core = Core(comp, make_process, port, shell_url, gap=gap, suche_url=suche_url, vorlage_url=vorlage_url,
                dateien_url=dateien_url, einstellungen_url=einstellungen_url, sperre_url=sperre_url,
                einrichtung_url=einrichtung_url,
                default_layout=os.environ.get("ONEHUMANITY_LAYOUT", "full"),   # leer: höchstens ein Plus (3zj)
                system_urls={
                    "notizen": lambda: seite("/notizen", notizen_token),
                    "rechner": lambda: seite("/rechner", rechner_token),
                    "store": lambda: seite("/store", store_token),
                    "inbox": lambda: seite("/inbox", inbox_token),
                    "ansicht": lambda kennung: seite("/ansicht", ansicht_token,
                                                     "&ansicht=" + quote(kennung, safe="")),
                })
    core.webcache = webcache          # Einstellungen: Größe, leeren, an/aus
    # Leiste als Ebene (PLAN 3l, Vorschlag 8): nur mit unserem cog ab Patch 0008 (LEISTE_EBENE_AB), sonst Fenster.
    # Raum für Tipps und Ausblenden ab Patch 0009 (LEISTE_PLUS_AB).
    from .selbsttest import cog_stufe
    from .tiles import (KOPF_AB, LEISTE_EBENE_AB, LEISTE_PLUS_AB, LEISTE_RAND_AB, LEISTE_SEITE_AB, VERLAUF_AB,
                        cog_version)
    cog = cog_version()
    core.leiste_ebene = cog_stufe(cog) >= LEISTE_EBENE_AB
    core.leiste_plus = core.leiste_ebene and cog_stufe(cog) >= LEISTE_PLUS_AB
    # Leiste am oberen Rand als Ebene ab Patch 0020 (LEISTE_RAND_AB, PLAN.md 3y); als Fenster geht es immer
    core.leiste_oben_cog = core.leiste_ebene and cog_stufe(cog) >= LEISTE_RAND_AB
    # Links und rechts als Ebene mit Raum für Menüs daneben ab Patch 0021 (LEISTE_SEITE_AB, PLAN.md 3zd)
    core.leiste_seite_cog = core.leiste_plus and cog_stufe(cog) >= LEISTE_SEITE_AB
    log.info("cog %s: Leiste als %s", cog or "unbekannt",
             "Ebene mit Tipps und Ausblenden" if core.leiste_plus else "Ebene" if core.leiste_ebene else "Fenster")
    # Verlauf (PLAN.md 3n): Zurück erst in der Seite, dann im Feld, nur mit unserem cog ab Patch 0016 (VERLAUF_AB)
    core.verlauf_cog = cog_stufe(cog) >= VERLAUF_AB
    log.info("Zurück und Vor: %s", "in der Seite, dann im Feld" if core.verlauf_cog else "nur im Feld (älteres cog)")
    # Kopfleiste am Fenster (PLAN.md 3u): nur mit unserem cog ab Patch 0018 (KOPF_AB), braucht den Verlauf
    core.kopf_cog = core.verlauf_cog and cog_stufe(cog) >= KOPF_AB
    log.info("Kopfleiste am Fenster: %s", "an" if core.kopf_cog else "aus (älteres cog)")
    # Dateiauswahl (PLAN.md 3k, K4): nur mit unserem cog (Patch 0001, DATEIWAHL_AB); Debians cog kennt die Optionen
    # nicht. Ohne bricht ein Klick auf ein Dateifeld gleich ab.
    from .tiles import DATEIWAHL_AB, KLICK_DOWNLOADS_AB
    core.dateiwahl_cog = cog_stufe(cog) >= DATEIWAHL_AB
    log.info("Dateiauswahl in Kacheln: %s", "an" if core.dateiwahl_cog else "aus (älteres cog)")
    # Ziehen und Ablegen (PLAN.md 3zk): in Seiten, über Kacheln hinweg und aus Dateien nur mit unserem cog ab Patch 0025
    from .tiles import ZIEHEN_AB
    core.ziehen_cog = cog_stufe(cog) >= ZIEHEN_AB
    log.info("Ziehen und Ablegen: %s", "an" if core.ziehen_cog else "aus (älteres cog)")
    # Downloads der Seite nach einem Klick (PLAN.md 3v): unser cog ab Patch 0019; erst dann auch in Apps (blob:, data:)
    core.klick_downloads_cog = cog_stufe(cog) >= KLICK_DOWNLOADS_AB
    log.info("Downloads der Seite nach einem Klick: %s", "an, auch in Apps" if core.klick_downloads_cog
             else "aus (älteres cog)")
    # Installierte Apps (App-Store, PLAN.md 3c): vor dem Wiederherstellen, zuletzt.json kann App-Kacheln enthalten
    from .meine_apps import InstallierteApps
    core.apps = InstallierteApps(state_dir)
    if core.apps.fehler:
        log.error("%s", core.apps.fehler)
    # Standard-Öffner (PLAN 3l, Vorschlag 4): womit sich welcher Typ öffnet, und der Eingang der Apps – im Mount von
    # ~/Dateien (dort reicht ein harter Link), als versteckter Ordner wie der Papierkorb. Vor dem Wiederherstellen:
    # App-Kacheln mit "oeffnet" bekommen beim Start einen Eingang.
    from .app_eingang import AppEingang
    from .oeffnen import OeffnenMit
    dateien_wurzel = os.environ.get("ONEHUMANITY_DATEIEN") or os.path.join(os.path.expanduser("~"), "Dateien")
    core.eingang = AppEingang(os.path.join(dateien_wurzel, ".app-eingang"))
    try:
        core.eingang.aufraeumen()
    except OSError as e:
        log.error("Eingang der Apps nicht aufgeräumt: %s", e)
    core.oeffnen = OeffnenMit(state_dir, core.apps)
    # Dateiauswahl (K4): Upload-Ordner der Kacheln im selben Mount (harte Links, dateiwahl.py), versteckt wie der
    # Eingang. Die Seite zum Wählen bekommt Nummer, Einzel- oder Mehrfachauswahl, Endungen für den Filter und wer
    # fragt (nur Text) im Fragment.
    from .dateiwahl import ORDNER as HOCHLADEN_ORDNER, Hochladen
    core.hochladen = Hochladen(os.path.join(dateien_wurzel, HOCHLADEN_ORDNER))
    try:
        core.hochladen.aufraeumen()
    except OSError as e:
        log.error("Upload-Ordner nicht aufgeräumt: %s", e)
    core.dateiwahl_url = lambda nr, mehrfach, endungen, fuer: seite(
        "/dateiwahl", dateiwahl_token, "&anfrage=%d&mehrfach=%d&endungen=%s&fuer=%s"
        % (nr, 1 if mehrfach else 0, quote(",".join(endungen or ()), safe=""), quote(fuer, safe="")))
    # App-Store: nur der Daemon spricht mit GitHub (im Profil dev wahlweise mit einem Testserver)
    from .github import GitHub, testbasis
    from .store import Store
    github_basis = testbasis(os.environ)
    if github_basis:
        log.warning("App-Store und OS-Updates: Testserver %s statt GitHub (Testschalter, Profil dev)", github_basis)
    gh = GitHub(github_basis)                  # gemeinsam: ohne Anmeldung zählt GitHub die Abfragen je Gerät
    store = Store(gh, core.apps, os.path.join(state_dir, "laden"), core=core,
                  stand_pfad=os.path.join(state_dir, "store.json"))
    store.waechter_starten()                   # Updates: einmal täglich nachsehen (A6)
    # Verlauf (PLAN.md 3n): Wer den Store ersetzt, merkt sich dessen Suche; Zurück öffnet ihn wieder damit
    core.store_suche = lambda: getattr(store, "letzte_suche", None)
    core.store_anfrage = lambda text: store.anfrage_zeigen(text=text)

    # Sperrbildschirm: mit gesetztem Passwort beginnt die Sitzung gesperrt (vor dem ersten Fenster). Das Passwort prüft
    # seit H2 der Einstellungs-Dienst (root); er startet kurz vor der Sitzung, darum bis zu 5 s auf ihn warten. Antwortet
    # er nicht, beginnt die Sitzung gesperrt (lieber zu als offen) und entsperrt, sobald er da ist.
    from .einstellungen import DIENST_SOCKET, dienst_befehl
    from .sperre import Sperre
    sperre = Sperre(state_dir, dienst=lambda befehl, args=None: dienst_befehl(DIENST_SOCKET, befehl, args, timeout=10.0),
                    pflicht=os.environ.get("ONEHUMANITY_PROFIL", "user") != "dev")
    if sperre.fehler:
        log.error("%s", sperre.fehler)
    sperre.nach_entfernen = weg_leeren_spaeter
    sperre.websites = webprofil.anzahl          # H6: Einstellungen › Konto zeigt, für wie viele Websites
    sperre_da.append(sperre)
    sperre.abgleichen(versuche=10, pause=0.5)
    if sperre.hat_passwort:
        core.start_gesperrt()
    core.auto_sperre_setzen(sperre.auto * 60)

    from . import commands
    from .favorites import Favorites
    from .workspace import Workspaces

    from .eigene_layouts import EigeneLayouts
    eigene_layouts = EigeneLayouts(core, state_dir)   # vor dem Wiederherstellen: zuletzt.json kann sie nutzen
    if eigene_layouts.fehler:
        log.error("%s", eigene_layouts.fehler)
    workspaces = Workspaces(core, ws_dir)
    favorites = Favorites(state_dir, blocked_ports=(port,), on_change=core.notify)
    core.extra_state["favoriten"] = favorites.state
    from .zuletzt import Zuletzt
    # Testschalter nur im Profil dev (der Wert kommt aus einem root-eigenen Drop-in des Dienstes).
    absturz_url = os.environ.get("ONEHUMANITY_TESTSCHALTER_ABSTURZ_URL") or None
    if absturz_url and os.environ.get("ONEHUMANITY_PROFIL") != "dev":
        log.warning("Testschalter ignoriert (nur Profil dev)")
        absturz_url = None
    try:
        stabil_nach = float(os.environ.get("ONEHUMANITY_STABIL_NACH", "30"))
    except ValueError:
        stabil_nach = 30.0
    zuletzt = Zuletzt(core, workspaces, state_dir, stabil_nach=max(1.0, stabil_nach),
                      absturz_url=absturz_url,
                      aktiv=comp.running)
    zuletzt.beim_start()
    core.extra_state["zuletzt"] = zuletzt.state
    from .vorlage import Vorlage
    vorlage = Vorlage(core, state_dir)
    if vorlage.fehler:
        log.error("%s", vorlage.fehler)
    from .dateien import Dateien
    # Papierkorb im selben Mount wie ~/Dateien (rename über Mount-Grenzen geht nicht), als versteckter Ordner:
    # erscheint nie in der Liste und ist über die API nicht erreichbar (Namen mit Punkt sind ungültig).
    dateien = Dateien(dateien_wurzel, os.path.join(dateien_wurzel, ".papierkorb"))
    # Downloads der Web-Kacheln (PLAN.md 3t, cog ab Patch 0017) landen im Eingang; vor dem Wiederherstellen der Kacheln
    try:
        core.downloads_ordner = dateien.eingang_pfad()
    except OSError as e:
        log.error("Eingang für Downloads: %s", e)
    if core.downloads_ordner is None:
        log.error("Eingang ist kein Ordner: Web-Kacheln laden nichts herunter")
    core.downloads_geaendert = dateien.extern_geaendert

    def aufraeumen():
        while True:
            try:
                n = dateien.aufraeumen()
                if n:
                    log.info("Papierkorb: %d Datei(en) nach 30 Tagen endgültig gelöscht", n)
            except OSError as e:
                log.error("Papierkorb aufräumen: %s", e)
            time.sleep(6 * 3600)
    threading.Thread(target=aufraeumen, name="papierkorb", daemon=True).start()
    from .einstellungen import Einstellungen
    # Testschalter nur im Profil dev: Stromquellen und Gehäuse aus einem Ordner der Tests (S5)
    strom_test = os.environ.get("ONEHUMANITY_TESTSCHALTER_STROM") or None
    if strom_test and (os.environ.get("ONEHUMANITY_PROFIL") != "dev" or not os.path.isabs(strom_test)
                       or os.path.normpath(strom_test) != strom_test):
        log.warning("Testschalter ONEHUMANITY_TESTSCHALTER_STROM ignoriert (nur Profil dev, absoluter Pfad)")
        strom_test = None
    einstellungen = Einstellungen(core, state_dir, strom_pfade=strom_test and {
        "strom": strom_test, "gehaeuse_pfad": os.path.join(strom_test, "chassis_type")})
    zuletzt.bei_stabil = lambda: stabil_melden(einstellungen, meine_version)
    zuletzt.bei_sauber = lambda: sauber_melden(einstellungen, meine_version)
    # Updater U5: Releases prüfen, laden, dem Einstellungs-Dienst geben; im Akkubetrieb unter 30 % nichts laden
    from . import apt_bedingung
    from .neustart import Neustart, testbasis as neustart_testbasis
    from .osupdate import ZUSTAND_DATEI, OsUpdate
    neustart = Neustart(neustart_testbasis(os.environ))                        # U6a: Neustart nötig/empfohlen
    osupdate = OsUpdate(gh, einstellungen, zustand_pfad=os.path.join(state_dir, ZUSTAND_DATEI),
                        neustart=neustart,
                        profil=os.environ.get("ONEHUMANITY_PROFIL", "user"),
                        darf_laden=lambda: apt_bedingung.darf_laden(einstellungen.geraete.wert()["akku"],
                                                                    einstellungen.geraete.gehaeuse))
    osupdate.waechter_starten()                # erste Prüfung nach 5 min, dann alle 6 h
    # Updater U6b: Inbox – neue OS-Version (mit Changelog aus dem eigenen Versionsordner), Debian-Punkt-Update,
    # „Neustart empfohlen“; die Leiste zeigt ihr Symbol mit Punkt, solange etwas ungelesen ist
    from .inbox import ZUSTAND_DATEI as INBOX_DATEI, Inbox
    inbox = Inbox(os.path.join(state_dir, INBOX_DATEI), os_version=meine_version,
                  changelog_pfad=os.path.join(meine_ordner, "CHANGELOG.json") if meine_version else None,
                  neustart=neustart, bei_aenderung=core.notify)
    inbox.beim_start()
    # Updater U7a: großer Sprung – neue Debian-Hauptversion? Angebot einmal in der Inbox, mit der Bereitschaft des
    # Geräts (freier Platz auf /, Netzteil), bei jeder Abfrage neu gerechnet; erste Prüfung nach 5 min, dann alle 6 h
    from . import sprung as sprung_mod
    sprung = sprung_mod.Sprung(inbox, basis=sprung_mod.testbasis(os.environ))
    inbox.bereitschaft = lambda: sprung_mod.bereitschaft(sprung_mod.freier_platz("/"),
                                                         einstellungen.geraete.wert()["strom"]["netzteil"])
    sprung.waechter_starten()
    core.extra_state["inbox"] = inbox.ungelesen
    inbox.waechter_starten()
    # Updater U7b: gesammelte App-Updates. Nach jeder vollständigen Prüfung des Stores die Automatik (Option, Standard
    # aus; nie mit neuen Rechten, nie im Akkubetrieb unter 30 %, nie bei offener App), dann die Inbox (höchstens
    # einmal je Woche eine neue Nachricht). Jedes Update einer App steht im Verlauf der Updates.
    from .appupdates import ZUSTAND_DATEI as APP_UPDATES_DATEI, AppUpdates
    appupdates = AppUpdates(store, core.apps, inbox=inbox, darf_laden=osupdate.darf_laden,
                            offen=lambda: {t["app"] for t in core.tile_list() if t.get("art") == "app"},
                            zustand_pfad=os.path.join(state_dir, APP_UPDATES_DATEI))
    inbox.apps_liste = core.apps.liste
    store.bei_update = osupdate.app_eintragen
    store.nach_pruefung = appupdates.nach_pruefung
    # Hinweis „Was ist neu?“: einmal je OS-Version, wartet auf einen ruhigen Moment (hinweis.py)
    from .hinweis import Hinweis
    core.hinweis_url = lambda version: seite("/hinweis", hinweis_token, "&version=" + quote(version, safe=""))
    Hinweis(core, inbox).starten()
    if einstellungen.fehler:
        log.error("%s", einstellungen.fehler)
    sprache_jetzt[0] = lambda: einstellungen.sprache
    core.skala = einstellungen.skala_fuer       # Größe der Anzeige: vor dem ersten sync_outputs (Leiste, Fenster)
    try:
        einstellungen.anwenden()
    except (ValueError, OSError, IpcError) as e:
        log.error("Gespeicherte Einstellungen nicht angewendet: %s", e)
    # Die Leiste (Shell) liest ihre Einstellung und die Zeitzone für die Uhr aus GET /api/state.
    core.extra_state["leiste"] = einstellungen.leiste
    core.extra_state["uhr"] = einstellungen.uhr
    core.extra_state["sprache"] = einstellungen.sprache_zustand
    core.extra_state["geraete"] = einstellungen.geraete.wert      # Akku, Netz, Bluetooth, Ton für die Leiste
    core.extra_state["stromsparen"] = einstellungen.stromsparen_zustand   # auch Quelle der Variablen (vorlage.py)
    einstellungen.geraete.starten()
    # Stromsparen S3/S4: unsichtbare Web-Kacheln nach 30 s einfrieren, Kacheln ohne Fokus drosseln, solange
    # Stromsparen wirkt
    from .einfrieren import Einfrierer
    Einfrierer(core, lambda: einstellungen.stromsparen_zustand()["wirksam"], drosseln=regler).starten()
    startbild_beenden_einmal(einstellungen, core)
    from .notizen import Notizen
    notizen = Notizen(dateien, sprache=lambda: sprache_jetzt[0]())     # automatischer Name: "Notiz …" oder "Note …"
    # Text aus Seiten auf Notizen ziehen (PLAN.md 3zk): an die Schreibmarke wie eine abgelegte Textdatei
    from .notizen import einfuegbar
    core.notiz_einfuegen = lambda text: notizen.einfuegen(einfuegbar(text.encode("utf-8")))
    # Einrichtung beim ersten Start: ohne Merker beginnt die Sitzung mit ihr (vor dem ersten Fenster).
    from .einrichtung import Einrichtung
    ohne_lan = os.environ.get("ONEHUMANITY_TESTSCHALTER_OHNE_LAN") == "1"
    if ohne_lan and os.environ.get("ONEHUMANITY_PROFIL") != "dev":
        log.warning("Testschalter ignoriert (nur Profil dev)")
        ohne_lan = False
    einrichtung = Einrichtung(core, state_dir, einstellungen, sperre, ohne_lan=ohne_lan)
    if einrichtung.fehler:
        log.error("%s", einrichtung.fehler)
    if einrichtung.noetig:
        core.einrichtung_beginnen()
        log.info("%s: Einrichtung%s", "Erster Start" if not einrichtung.fertig else "Profil user ohne Passwort",
                 " (Testschalter: ohne Kabel)" if ohne_lan else "")
    # Account-Manager H6: Abmelden (Kacheln zu, Speicher zu, Sperrbildschirm) und alle Anmeldungen entfernen
    from .konto import Konto
    konto = Konto(core, sperre, zuletzt, webprofil)
    # Desktop-Programme (3i): spricht nur bei Bedarf mit dem Programm-Dienst (root, Socket-Aktivierung). S3: Ist die
    # Option an, startet er nach der ersten Anfrage der Leiste die Portale; ihre Dialoge zeigt der Kern im Teilbereich
    # der Kachel (erkannt an der cgroup der Bus-Einheit).
    from . import portale
    from .programme import Programme
    programme = Programme(wayland=lambda: comp.wayland_display)
    core.ist_dialog = portale.ist_dialog
    core.bei_erster_shell.append(programme.beim_start)
    # S4: Programme als Kachel, nur mit Netzsperre (eigene cgroup unter "web" je Kachel, wie eine Web-Kachel)
    core.programme = programme
    programm_grenzen = None
    if web_cgroup is not None:
        # 3i S5: Programme nur mit Grenzen für Speicher, CPU und Prozesse (Regler weitergegeben, Gerät bekannt)
        from .programmkachel import geraet, grenzen
        try:
            if not grenz_regler:
                raise ValueError("Regler für CPU, Speicher und Prozesse nicht weitergegeben")
            programm_grenzen = grenzen(*geraet())
        except (OSError, ValueError) as e:
            log.error("Desktop-Programme nicht verfügbar: keine Grenzen (%s)", e)
    if programm_grenzen is not None:
        from .programmkachel import ProgrammProzess
        programm_logs = os.path.join(rt, "logs")

        def make_programm(key, start, on_exit):
            return ProgrammProzess(key, start, web_cgroup, on_exit,
                                   wayland=lambda: comp.client_env()["WAYLAND_DISPLAY"], log_ordner=programm_logs,
                                   grenzen=programm_grenzen, sprache=sprache_jetzt[0]())
        core.make_programm = make_programm
    registry = commands.build(core, workspaces, favorites, zuletzt, vorlage, eigene_layouts, dateien, einstellungen,
                              notizen, sperre, einrichtung, store, osupdate=osupdate, inbox=inbox,
                              sprung=sprung, appupdates=appupdates, konto=konto, programme=programme)
    api = Api(core, workspaces, registry, vorlage, eigene_layouts, dateien, einstellungen, notizen, sperre,
              einrichtung, store)
    # Tastenkürzel: wie über den Unix-Socket (Rolle admin), also auch gesperrt und während der Einrichtung 423
    kuerzel = commands.Tastenkuerzel(registry, api.handle)
    kuerzel.starten()
    core.tastenkuerzel = kuerzel.melden
    tcp = TcpServer(port, {"shell": token, "suche": suche_token, "vorlage": vorlage_token, "dateien": dateien_token,
                           "einstellungen": einstellungen_token, "notizen": notizen_token,
                           "rechner": rechner_token, "sperre": sperre_token,
                           "einrichtung": einrichtung_token, "store": store_token, "inbox": inbox_token,
                           "hinweis": hinweis_token, "ansicht": ansicht_token, "dateiwahl": dateiwahl_token}, api,
                    shell_dir)
    unix = UnixServer(os.path.join(rt, "onehumanity-os.sock"), api)
    for srv in (tcp, unix):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    log.info("API: http://127.0.0.1:%d und %s", port, os.path.join(rt, "onehumanity-os.sock"))

    threading.Thread(target=comp.run_events, args=(core,), daemon=True).start()
    # Nach jedem Umlegen kurz nachsehen, ob die Fenster wirklich so liegen (Core.nachpruefen)
    threading.Thread(target=core.nachkontrolle, name="nachkontrolle", daemon=True).start()
    core.sync_outputs()
    # System-Ebene: runde Ecken, Fokusrahmen, Alt+Ziehen (eigener Wayland-Client)
    from .ebene_dienst import EbeneDienst, cwd_of_package
    ebene = EbeneDienst(core, comp, comp.client_env(), cwd_of_package())
    try:
        ebene.start()
    except OSError as e:
        log.error("System-Ebene nicht gestartet (eckige Rahmen): %s", e)
    if core.gesperrt:
        zuletzt.aufschieben()        # H3: erst nach dem Entsperren, dann mit offenem Speicher (sperre.entsperren)
    else:
        zuletzt.wiederherstellen()
    zuletzt.starten()

    signale = Signale()
    try:
        signale.einrichten()
        code = comp.wait()
        signale.abbrechen = False
    except Beenden:
        # Sauberes Ende (SIGTERM von systemd, KillMode=mixed): Sway und alle Kacheln laufen noch.
        log.info("Signal %d: Sitzung wird geordnet beendet", signale.empfangen[0])
        code = geordnet_beenden(zuletzt, core, ebene, comp, profiles, webviews_laufende)
    else:
        # Sway endete von selbst (Absturz oder exit): nichts mehr sichern – die Kacheln enden gerade mit, der
        # gespeicherte Stand bliebe sonst leer. Was noch läuft, ohne Neustart beenden.
        log.info("Sway beendet (Code %s)", code)
        zuletzt.halt()
        prozesse = _schritt("Webviews beenden", core.shutdown) or []
        prozesse = _schritt("übrige Webviews beenden", alle_webviews, prozesse, webviews_laufende) or prozesse
        _schritt("System-Ebene beenden", ebene.stop)
        _schritt("Webviews abwarten", webviews_abwarten, prozesse, 5.0)
    tcp.shutdown()
    unix.shutdown()
    # Wird Sway von außen mit SIGTERM beendet, ist das kein Absturz.
    return 0 if code == 0 or signale.empfangen or code == -signal.SIGTERM else 1


if __name__ == "__main__":
    sys.exit(main())
