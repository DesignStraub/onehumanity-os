"""Webview-Prozesse (Kacheln und Shell): je ein eigener Prozess mit eigenem
Profil im RAM (tmpfs unter XDG_RUNTIME_DIR). Argumente immer als Liste.
Nur der Cache einer Web-Kachel darf auf die Platte (webcache.WebCache: ein Ordner je Website), und eine
installierte App hat ihren Datenordner auf der Platte (meine_apps: XDG_DATA_HOME = app-daten/<kennung>).
Account-Manager H3: Ist der verschlüsselte Speicher offen, legt eine Web-Kachel Cookies und Website-Daten dort ab
(webprofil.WebProfil: ein Ordner je Website) und bleibt so angemeldet.

Ende einer Kachel: cog startet eine eigene Prozessgruppe (start_new_session), in der auch die Kinder von WebKit
laufen (Netz-Prozess, bwrap, Web-Prozess; in der VM geprüft). Sie enden erst einige Millisekunden nach cog und
können so lange noch ins Profil schreiben. Deshalb wird das Profil erst gelöscht, wenn die ganze Gruppe weg ist,
bei Web-Kacheln auch ihre cgroup (S2: erfasst auch Prozesse außerhalb der Gruppe); was dann noch bleibt, meldet
das Log."""
from __future__ import annotations

import glob
import logging
import os
import queue
import re
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

from . import app_eingang, webprofil as webprofil_mod, ziehen as Z
from .dateiwahl import antwort as wahl_antwort, parse_choose
from .cgroups import KachelGruppe
from .urlcheck import APP_SCHEMA, MAX_URL_LEN
from .webcache import ordner_name

log = logging.getLogger("onehumanity_os.tiles")

# cog lehnt jede Berechtigungsanfrage einer Seite ab: Kamera, Mikrofon, Standort, Benachrichtigungen usw. Das ist
# auch cogs Standard (0.18.5); hier steht es ausdrücklich, damit die Sperre nicht an einem Standard hängt. In der VM
# geprüft (Stromsparen S3b, 6.12.): Mit Aufnahmegerät und Ton-Paketen bekommt getUserMedia NotAllowedError, nur mit
# "all" bekäme die Seite das Mikrofon (docs/security.md).
WEBVIEW = ["cog", "-P", "wl", "--set-permissions=none"]
# Leiste als Ebene von wlr-layer-shell (PLAN 3l, Vorschlag 8): kann unser cog ab Paket +onehumanity6 (Patch 0006),
# bei Skalierung 2 (150 und 200 %) aber erst ab +onehumanity8 (Patch 0008, vorher blieb sie dort unsichtbar). Darum
# erst ab 8; mit älterem cog bleibt sie ein Fenster.
LEISTE_EBENE_AB = 8
# Raum für Tipps über der Leiste und Ausblenden (Patch 0009: Eingabe nur unten, Befehle o/u und z/v): ab +onehumanity9.
LEISTE_PLUS_AB = 9
# Leiste am oberen Rand (PLAN.md 3y, Patch 0020: ONEHUMANITY_COG_LEISTE_RAND=oben verankert die Ebene oben, die Eingabe
# zählt von oben): ab +onehumanity20. Mit älterem cog bleibt die Leiste als Ebene unten.
LEISTE_RAND_AB = 20
# Leiste links oder rechts (PLAN.md 3zd, Patch 0021: ONEHUMANITY_COG_LEISTE_RAND=links|rechts, eine Spalte am Rand mit
# Raum für Menüs daneben; Befehl r…; für ein Rechteck der Eingabe daneben): ab +onehumanity22. Älteres cog läse die
# Ziffern des Befehls als Befehle für die Tastatur.
LEISTE_SEITE_AB = 22
# Verlauf über den Anfang der Seite hinaus (PLAN.md 3n, Patch 0016: Pipe ONEHUMANITY_COG_NAV_FD, Meldungen auf stderr):
# ab +onehumanity16. Älteres cog bekäme die Pipe vererbt, ohne sie zu kennen; dann geht Zurück nur im Feld.
VERLAUF_AB = 16
# Kontextmenü mit Downloads (PLAN.md 3t, Patch 0017): Web-Kacheln laden Bilder und Links in den Ordner aus
# ONEHUMANITY_COG_DOWNLOADS (core.downloads_ordner, der Eingang von ~/Dateien) und melden jede fertige Datei auf stderr.
# Ab +onehumanity17; älteres cog kennt die Variable nicht und bietet kein Menü. Die rechte Maustaste behält dieses cog
# (sonst nähme WPE 2.48 nach einem Rechtsklick keinen Mausklick mehr an); nur Leiste und Dateien mit eigenem
# Rechtsklickmenü bekommen sie (ONEHUMANITY_COG_RECHTSKLICK=seite, WebviewProcess.rechtsklick_seite).
DOWNLOADS_AB = 17
# Downloads der Seite nach einem Klick (PLAN.md 3v, Patch 0019): Export-Knöpfe, <a download>, Anhänge, je Eingabe in die
# Seite einer, innerhalb von 5 s. Web-Kacheln: http(s), blob:, data:. Apps bekommen den Ordner nur mit diesem cog und
# ONEHUMANITY_COG_DOWNLOADS_APP=1 (nur blob: und data:, kein Download im Menü): Älteres cog kennt die Variable nicht und
# böte der App im Menü Downloads am Inhaltsfilter vorbei an.
KLICK_DOWNLOADS_AB = 19
# Kopfleiste am Fenster (PLAN.md 3u, Patch 0018): Über dem oberen Rand einer Kachel zeichnet cog Zurück, Vor, Neu
# laden, die Domain (oder einen Namen) und Schließen; Ziehen an ihr verschiebt die Kachel. Ab +onehumanity18 (braucht
# die Pipe aus Patch 0016); älteres cog kennt die Variablen nicht und zeigt keine Leiste.
KOPF_AB = 18
# Dateiauswahl (PLAN.md 3k, K4, Patch 0001): Ein Klick auf ein Dateifeld fragt den Daemon über ein Socket-Paar
# (--file-chooser-fd), die gewählten Dateien liegen im Upload-Ordner der Kachel (--file-chooser-dir, nur lesend in der
# Sandbox). Ab +onehumanity1; Debians cog kennt die Optionen nicht und startete mit ihnen gar nicht.
DATEIWAHL_AB = 1
WAHL_ZEILE = 8192        # Zeilen von cog auf dem Kanal: längere fallen ganz weg (cog schreibt höchstens rund 4 KB)
# Ziehen und Ablegen (PLAN.md 3zk, Patch 0025): Mit ONEHUMANITY_COG_ZIEHEN=1 bildet cog Ziehen und Ablegen in der Seite
# nach (WPE ist ohne DRAG_SUPPORT gebaut). Über ein eigenes Socket-Paar (ONEHUMANITY_COG_ZIEHEN_FD) geht es über die
# Kachel hinaus (ziehen.py, Kern: _on_ziehen), Dateien nur aus dem Upload-Ordner der Kachel (ONEHUMANITY_COG_ZIEHEN_DIR,
# derselbe wie für die Dateiauswahl: nur er ist in der Sandbox lesbar). Ab +onehumanity26; älteres cog kennt die
# Variablen nicht.
ZIEHEN_AB = 26
ZIEHEN_FRIST_S = 2.0     # so lange darf cog eine Zeile nicht annehmen, dann ist der Kanal zu (wie cog umgekehrt)
ZIEHEN_SCHLANGE = 512    # Zeilen höchstens in der Schlange an cog; mehr: cog hängt, der Kanal ist zu

# Absturz des Seitenprozesses (9.12., PLAN.md 3m, Befund 3): Stirbt der WebKit-Prozess einer Seite (meist beendet ihn
# der Kernel bei Speichermangel), zeigt cog sonst seine englische Seite „Crash!“ und bleibt so stehen. In Leiste,
# Suche, Sperre, Einrichtung und Hinweis hilft keine Seite: Dort endet cog (--webprocess-failure=exit, kann jedes cog
# 0.18), und der Kern startet sie neu (core._on_process_exit; die Sperre bleibt dabei zu). Kacheln zeigen eine eigene
# Seite mit „Neu laden“ in der Sprache aus ONEHUMANITY_COG_SPRACHE (unser cog ab Patch 0014; älteres zeigt „Crash!“).
ENDET_BEI_ABSTURZ = ("suche", "sperre", "einrichtung", "hinweis")
SPRACHEN = ("de", "en")

# Ton und Video (10.12., PLAN.md 3o): Ohne GStreamer-Plugins (Debian liefert WPE ohne, Frage 5 in PLAN.md 3f) stürzt
# der Seitenprozess ab, sobald eine Seite ein <video>- oder <audio>-Element abspielen will: WebKit sucht appsink und
# den Tonausgang autoaudiosink, findet sie nicht und arbeitet mit dem leeren Zeiger weiter („Seite beendet“; in der
# Test-VM nachgestellt mit yalantis.com und /medien.html). Fehlt autoaudiosink (gstreamer1.0-plugins-good, bringt base
# mit), startet cog darum ohne Medien-Elemente: Seiten spielen nichts ab, wie bisher, stürzen aber nicht mehr ab. Web
# Audio und Sprachausgabe bleiben an: Sie bleiben ohne Plugins nur stumm (ebenda geprüft).
OHNE_MEDIEN = ["--enable-media=false", "--enable-mediasource=false"]
GST_TONAUSGANG = "/usr/lib/*/gstreamer-1.0/libgstautodetect.so"


def medien_argumente(muster=None):
    """Argumente für cog: [] mit Tonausgang autoaudiosink, sonst OHNE_MEDIEN."""
    return [] if glob.glob(muster or GST_TONAUSGANG) else list(OHNE_MEDIEN)


def endet_bei_absturz(key):
    """Soll cog enden, wenn der Seitenprozess stirbt? Ja für die Seiten ohne Kachel (Leiste je Ausgabe "shell-…",
    Suche, Sperre, Einrichtung, Hinweis), die der Kern neu startet; nein für Kacheln ("tile-…", "sys-…")."""
    return key.startswith("shell-") or key in ENDET_BEI_ABSTURZ


def cog_version():
    """Version des installierten cog-Pakets, "" wenn unbekannt (feste Argumente, kein Shell)."""
    try:
        p = subprocess.run(["/usr/bin/dpkg-query", "-W", "-f", "${Version}", "cog"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return p.stdout.decode("ascii", "replace").strip() if p.returncode == 0 else ""
CGEXEC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cgexec.py")
MAX_LINE = 8192
# Prozessgruppen nur für echte Kindprozesse: beim Import festgehalten, damit ein Ersatz für Popen (Unit-Tests) nie
# dazu führt, dass eine fremde Prozessgruppe mit derselben Nummer ein Signal bekommt.
_POPEN = subprocess.Popen

# Alle gestarteten Webviews, deren Ende (Prozessgruppe, Profil) noch aussteht – auch die, die der Kern schon vergessen
# hat (eben geschlossene Kacheln). Das geordnete Beenden wartet auf sie (__main__.geordnet_beenden).
_laufend = set()
_laufend_lock = threading.Lock()


def laufende():
    with _laufend_lock:
        return list(_laufend)


# cog meldet jeden Ladeschritt auf stderr (core/cog-webkit-utils.c,
# cog_handle_web_view_load_changed): "<URI> Loading..." beim Festschreiben der
# Navigation. Die URI stammt aus webkit_web_view_get_uri() im UI-Prozess, nicht
# aus dem Seiteninhalt. Der Daemon prüft sie trotzdem erneut (urlcheck).
_LOAD_RE = re.compile(r"^Cog-Core-Message: (?:[0-9:.]+: )?<(.+)> (Loading\.\.\.|Loaded successfully\.)$")

# Unser cog ab Patch 0015 (9.12.): Will WebKit ein Ziel nicht zeigen (Download, Inhaltsfilter, fremdes Schema), bleibt
# die Seite stehen, und cog nennt das Ziel in dieser Zeile. Davor (und bei Debians cog) schrieb cog seine Fehlerseite
# unter dem Ziel fest; der Kern sah das Ziel so in der Zeile "<Ziel> Loading...". Ausgewertet nur für Ansichten
# (meldet_nicht_gezeigte): Dort öffnet der Kern einen gesperrten Link daneben.
_BLEIBT_RE = re.compile(r"^Cog-Message: (?:[0-9:.]+: )?<(.+)> Seite bleibt \(Patch 0015\)$")


_TOKEN_RE = re.compile(rb"token=[A-Za-z0-9_-]+")

# Kann WebKit den Inhaltsfilter nicht übersetzen, warnt cog nur ("Cog-WARNING **: … Cannot compile filter: …") und
# lädt ohne Filter weiter (in der VM geprüft). Eine App-Kachel beendet der Daemon dann sofort.
FILTER_FEHLER = b"Cannot compile filter"


def redact(raw):
    """Sitzungs-Token nie ins Log schreiben (steht in der Start-URL der Shell)."""
    return _TOKEN_RE.sub(b"token=***", raw)


def parse_load_line(line):
    """Gibt die URL einer festgeschriebenen Navigation zurück, sonst None."""
    if len(line) > MAX_LINE:
        return None
    m = _LOAD_RE.match(line.rstrip("\r\n"))
    return m.group(1) if m else None


# Unser cog ab Patch 0016 (PLAN.md 3n, im Wayland-Teil von cog, daher "Cog-Wayland-Message"): Verlauf der Seite.
# "Verlauf zurueck=<0|1> vor=<0|1>" bei jeder Änderung (und
# einmal beim Start: daran erkennt der Daemon, dass dieser cog Befehle über ONEHUMANITY_COG_NAV_FD annimmt);
# "Anfang des Verlaufs" / "Ende des Verlaufs": Zurück bzw. Vor (Alt+Pfeil, Maustaste, Befehl) ging in der Seite nicht
# weiter, jetzt ist das Feld dran. Nur Kacheln werten das aus (on_nav); die Leiste und die Suche nicht.
_NAV_RE = re.compile(r"^Cog-Wayland-Message: (?:[0-9:.]+: )?"
                     r"(?:Verlauf zurueck=([01]) vor=([01])|(Anfang|Ende) des Verlaufs) \(Patch 0016\)$")


def parse_nav_line(line):
    """("verlauf", kann_zurück, kann_vor), ("anfang",) oder ("ende",) aus einer Zeile von cog (Patch 0016), sonst
    None."""
    if len(line) > MAX_LINE:
        return None
    m = _NAV_RE.match(line.rstrip("\r\n"))
    if m is None:
        return None
    if m.group(3):
        return (m.group(3).lower(),)
    return ("verlauf", m.group(1) == "1", m.group(2) == "1")


# Unser cog ab Patch 0017 (PLAN.md 3t): Ein Download aus dem Kontextmenü ist fertig, die Datei liegt im Ordner aus
# ONEHUMANITY_COG_DOWNLOADS. Den Namen hat cog bereinigt (wie dateien.pruefe_name); der Daemon zeigt ihn nirgends,
# er braucht nur die Meldung (die Dateien-Kachel lädt neu).
_DOWNLOAD_RE = re.compile(r"^Cog-Wayland-Message: (?:[0-9:.]+: )?Download fertig: .+ \((\d{1,20}) Byte\) "
                          r"\(Patch 0017\)$")


def parse_download_line(line):
    """Byte des fertigen Downloads (Patch 0017) aus einer Zeile von cog, sonst None."""
    if len(line) > MAX_LINE:
        return None
    m = _DOWNLOAD_RE.match(line.rstrip("\r\n"))
    return int(m.group(1)) if m else None


# Unser cog ab Patch 0018 (PLAN.md 3u): Meldungen der Kopfleiste, je Zeile in ASCII über eine eigene Pipe
# (ONEHUMANITY_COG_KOPF_FD), nicht über stderr: Das erben auch die Prozesse von WebKit, eine Seite könnte dort Zeilen
# fälschen. Längste Zeile: „zug ende -2147483648 -2147483648“.
KOPF_ZEILE = 64
_KOPF_RE = re.compile(r"(schliessen|voll|zug start|zug abbruch)|zug (ende )?(-?[0-9]{1,10}) (-?[0-9]{1,10})")


# Unser cog ab Patch 0024 (PLAN.md 3zj): Adressen ohne Ladevorgang (history.pushState und replaceState, ein neuer
# #-Teil, Zurück und Vor darin) über dieselbe Pipe, je Zeile „adresse <URI>“: nur druckbares ASCII, die Adresse höchstens
# so lang, wie urlcheck sie nimmt. Ohne sie kannte der Daemon nur die Adresse beim Laden, und eine CryptPad-Präsentation
# kam nach dem Neustart leer zurück (ihr Dokument steht im #-Teil). Längste Zeile der Pipe damit ADRESSE_ZEILE.
ADRESSE_ZEILE = len(b"adresse ") + MAX_URL_LEN
_ADRESSE_RE = re.compile(rb"adresse ([\x21-\x7e]{1,%d})" % MAX_URL_LEN)


def parse_adresse_line(zeile):
    """Adresse aus einer Zeile der Pipe der Kopfleiste (cog ab Patch 0024, ohne Zeilenende), sonst None. Prüfen muss sie
    der Kern wie jede gemeldete Adresse (urlcheck)."""
    if not isinstance(zeile, (bytes, bytearray)) or len(zeile) > ADRESSE_ZEILE:
        return None
    m = _ADRESSE_RE.fullmatch(bytes(zeile))
    return m.group(1).decode("ascii") if m else None


def parse_kopf_line(zeile):
    """Ereignis aus einer Zeile der Kopfleiste (cog ab Patch 0018, ohne Zeilenende), sonst None: ("schliessen",),
    ("voll",), ("zug", "start"), ("zug", "lage", x, y), ("zug", "ende", x, y) oder ("zug", "abbruch"). x und y sind
    logische Pixel im Fenster der Kachel, beim Ziehen auch außerhalb."""
    if isinstance(zeile, (bytes, bytearray)):
        if len(zeile) > KOPF_ZEILE:
            return None
        try:
            zeile = bytes(zeile).decode("ascii")
        except UnicodeDecodeError:
            return None
    if not isinstance(zeile, str) or len(zeile) > KOPF_ZEILE:
        return None
    m = _KOPF_RE.fullmatch(zeile)
    if m is None:
        return None
    if m.group(1):
        return tuple(m.group(1).split(" "))
    return ("zug", "ende" if m.group(2) else "lage", int(m.group(3)), int(m.group(4)))


def parse_bleibt_line(line):
    """Ziel einer Navigation, die cog nicht gezeigt hat (die Seite blieb stehen, Patch 0015), sonst None."""
    if len(line) > MAX_LINE:
        return None
    m = _BLEIBT_RE.match(line.rstrip("\r\n"))
    return m.group(1) if m else None


def meldet_nicht_gezeigte(key):
    """Ansicht (sys-ansicht-…): Ihr Inhaltsfilter sperrt jeden Link aus der Datei, und der Kern öffnet das Ziel daneben
    (core._on_ansicht_url). Dafür braucht er auch Ziele, die cog nicht gezeigt hat. In allen anderen Kacheln meldet
    on_url die Adresse der Seite; ein Ziel, bei dem die Seite stehen blieb, ist das nicht."""
    return key.startswith("sys-ansicht-")


def gruppe_lebt(pgid):
    """Gibt es in der Prozessgruppe noch einen Prozess (auch einen noch nicht abgeholten Zombie)?"""
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:      # es gibt sie, nur nicht mit unseren Rechten: zählt als belegt
        return True


def gruppe_warten(pgid, timeout, takt=0.01):
    """Wartet höchstens timeout Sekunden, bis die Prozessgruppe leer ist. True = leer."""
    ende = time.monotonic() + timeout
    while gruppe_lebt(pgid):
        if time.monotonic() >= ende:
            return False
        time.sleep(takt)
    return True


def ordner_loeschen(pfad, versuche=5, pause=0.05):
    """Löscht einen Ordner samt Inhalt. Legt ein Prozess gerade noch etwas darin an (rmdir scheitert dann mit
    ENOTEMPTY, rmtree übergeht das), wird es mit wachsender Pause wiederholt. True = der Ordner ist weg."""
    for i in range(versuche):
        shutil.rmtree(pfad, ignore_errors=True)
        if not os.path.lexists(pfad):
            return True
        if i + 1 < versuche:
            time.sleep(pause * (i + 1))
    return False


def _reste(pfad, grenze=1000):
    """Was von einem nicht gelöschten Ordner übrig ist: Zahl der Einträge (höchstens grenze) und die Namen der ersten
    Ebene. Im Profil sind das feste Namen (data, cache, tmp, …), also keine Website-Namen im Log."""
    try:
        oben = sorted(os.listdir(pfad))
    except OSError:
        return 0, []
    n = 0
    for _wurzel, ordner, dateien in os.walk(pfad):
        n += len(ordner) + len(dateien)
        if n >= grenze:
            break
    return n, oben


START_MAX = 16384   # wie Patch 0003: größere oder ungültige Werte ignoriert auch cog


def senden_bis(sock, daten, frist):
    """Sendet daten ganz über sock (nicht blockierend: setblocking(False)), ohne länger als frist Sekunden zu warten;
    dazwischen poll. True = gesendet. (Nicht MSG_DONTWAIT an einem blockierenden Socket: macOS hält sich an
    Unix-Sockets nicht daran, und dort laufen die Unit-Tests.)"""
    rest = memoryview(daten)
    ende = time.monotonic() + frist
    p = select.poll()
    p.register(sock.fileno(), select.POLLOUT)
    while rest:
        try:
            rest = rest[sock.send(rest):]
            continue
        except (BlockingIOError, InterruptedError):
            pass
        except OSError:
            return False
        bleibt = ende - time.monotonic()
        if bleibt <= 0:
            return False
        for _fd, ereignis in p.poll(bleibt * 1000):
            if ereignis & (select.POLLERR | select.POLLHUP | select.POLLNVAL):
                return False
    return True


def startgroesse_env(groesse):
    """Umgebung für unser cog (Patch 0003) aus (Breite, Höhe); leer, wenn keine gültige Größe vorliegt."""
    if not groesse:
        return {}
    try:
        w, h = groesse
    except (TypeError, ValueError):
        return {}
    if not all(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= START_MAX for v in (w, h)):
        return {}
    return {"ONEHUMANITY_COG_START_WIDTH": str(w), "ONEHUMANITY_COG_START_HEIGHT": str(h)}


class WebviewProcess:
    # Nach dem Ende von cog: so lange dürfen seine Kinder (WebKit) von selbst enden (gemessen: 5–25 ms), dann
    # SIGKILL an die Gruppe und noch einmal so lange warten. Erst danach wird das Profil gelöscht.
    GRUPPE_FREI_S = 2.0
    GRUPPE_KILL_S = 3.0

    def __init__(self, key, url, profile_dir, client_env, bg=None, on_exit=None, on_url=None, cgroup_dir=None,
                 cache=None, app_ordner=None, daten_dir=None, wasm_aus=False, inhaltsfilter=None, eingang=None,
                 webprofil=None, sprache=None):
        self.key = key
        # Sprache der Oberfläche ("de", "en"): für die Absturz-Seite unseres cog (Patch 0014); andere Werte: keine
        self.sprache = sprache if sprache in SPRACHEN else None
        # Web-Kachel (H3): Ordner der Website im verschlüsselten Speicher für Cookies und Website-Daten, wenn er offen
        # und für diese Website frei ist (webprofil.WebProfil); sonst bleibt beides im Profil auf tmpfs.
        self.webprofil = webprofil
        self.profil_dir = None
        # Installierte App: cog liefert oneapp://… aus diesem Ordner (nur dieser Version) und speichert die Daten
        # der App (localStorage, IndexedDB) dauerhaft in daten_dir statt im Profil auf tmpfs.
        self.app_ordner = app_ordner
        self.daten_dir = daten_dir
        # App mit "oeffnet" (Standard-Öffner, PLAN 3l Vorschlag 4): ihr Eingang (app_eingang). cog liefert dann
        # einen Ordner im Profil aus: Symlinks auf die Einträge der Version und .eingang auf den Eingang.
        self.eingang = eingang
        # App ohne "wasm": true: WebAssembly in JavaScriptCore ganz aus. Die CSP allein reicht nicht: WebKit 2.48
        # lässt WebAssembly auch ohne 'wasm-unsafe-eval' zu (in der VM geprüft, tests/vm/test_a2.py).
        self.wasm_aus = wasm_aus
        # Installierte App: Regeln für den Inhaltsfilter von WebKit (JSON, apppaket.inhaltsfilter). Liegt als Datei
        # im Profil; cog --content-filter sperrt damit jedes Laden außer zu den Domains der App, auch die Navigation.
        self.inhaltsfilter = inhaltsfilter
        # Startgröße (7.12., PLAN 3l): (Breite, Höhe) des Fensterinhalts in logischen Pixeln, setzt der Kern vor
        # start(). Unser cog (Patch 0003) legt Fenster und WebKit gleich so groß an. Sonst beginnt cog mit
        # 1024 x 768: Sway zeigt dann bis zum ersten Bild in voller Größe das kleine mittig im Feld und wartet beim
        # Zeigen bis zu 200 ms darauf. Debians cog kennt die Variablen nicht und ignoriert sie.
        self.startgroesse = None
        # Leiste als Ebene (7.12., PLAN 3l, Vorschlag 8): Name der Ausgabe, setzt der Kern vor start(). Unser cog
        # (Patch 0006) legt die Leiste dann als Fläche von wlr-layer-shell an statt als Fenster und liest Befehle
        # aus einer Pipe (leiste_befehl). Keine Signale: WebKit nutzt SIGUSR1 und SIGUSR2 selbst.
        self.leiste = None
        self.leiste_eingabe = None      # "<Leiste>,<Streifen>" (px, Patch 0009): nur dieser Teil nimmt Eingaben
        # "oben" (Patch 0020): Ebene am oberen Rand, Eingabe von oben; "links", "rechts" (Patch 0021): eine Spalte an
        # diesem Rand, Eingabe dort; sonst unten
        self.leiste_rand = None
        self._leiste_w = None           # Schreib-Ende der Pipe zu cog
        self._leiste_lock = threading.Lock()
        # Verlauf (PLAN.md 3n, cog ab Patch 0016): on_nav(proc, "verlauf" | "anfang" | "ende") setzt der Kern vor
        # start() (nur Kacheln). Dann bekommt cog eine Pipe für Befehle (navigieren) und meldet seinen Verlauf auf
        # stderr: steuerbar, sobald er das einmal getan hat (Debians cog nie), kann_zurueck/kann_vor zuletzt gemeldet.
        self.on_nav = None
        self.steuerbar = False
        self.kann_zurueck = False
        self.kann_vor = False
        self._nav_w = None
        # Downloads (PLAN.md 3t, cog ab Patch 0017): absoluter Ordner (der Eingang) und on_download(proc, byte); setzt
        # der Kern vor start(), nur für Web-Kacheln. Ohne Ordner bietet cog im Kontextmenü nur „Kopieren“.
        self.downloads = None
        self.on_download = None
        # App-Kachel (Patch 0019): Downloads nur von blob: und data: nach einem Klick, keiner im Menü
        self.downloads_app = False
        # Rechte Maustaste (PLAN.md 3t, cog ab Patch 0017): Sonst behält cog sie und zeigt sein Menü (WPE 2.48 nähme
        # nach einem Rechtsklick keinen Mausklick mehr an). True für Seiten des Daemons mit eigenem Rechtsklickmenü
        # (Leiste, Dateien), setzt der Kern vor start(): ONEHUMANITY_COG_RECHTSKLICK=seite, die Seite bekommt sie.
        self.rechtsklick_seite = False
        # Dateiauswahl (PLAN.md 3k, K4, cog ab Patch 0001): on_dateiwahl(proc, kennung, mehrfach, typen) und die
        # Upload-Ordner (dateiwahl.Hochladen); setzt der Kern vor start(), nur für Web- und App-Kacheln. Dann legt
        # start() den Upload-Ordner dieses Prozesses an (dateiwahl_ordner, geht mit ihm) und gibt cog ein Socket-Paar.
        # Ohne beides bricht cog jeden Klick auf ein Dateifeld gleich ab.
        self.on_dateiwahl = None
        self.hochladen = None
        self.dateiwahl_ordner = None
        self._wahl = None               # unser Ende des Socket-Paars
        self._wahl_lock = threading.Lock()
        # Kopfleiste (PLAN.md 3u, cog ab Patch 0018): kopf = True (die Domain der Seite) oder ein fester Name (Apps,
        # System-Kacheln, Ansichten), on_kopf(proc, ereignis) mit Ereignissen aus parse_kopf_line; setzt der Kern vor
        # start(), nur mit on_nav (die Pipe aus Patch 0016 trägt die Befehle B/b, F/f und K). cog bekommt dann das
        # Schreib-Ende einer eigenen Pipe, das Lese-Ende liest hier ein eigener Thread.
        self.kopf = None
        self.on_kopf = None
        # Adressen ohne Ladevorgang (cog ab Patch 0024) über dieselbe Pipe: on_adresse(proc, url), setzt der Kern nur
        # für Web- und App-Kacheln (Ansichten melden Ziele an on_url, System-Kacheln nichts)
        self.on_adresse = None
        self._feld_bits = None      # zuletzt an cog gesendet: (Feld kann zurück, Feld kann vor)
        # Ziehen und Ablegen (PLAN.md 3zk, cog ab Patch 0025): on_ziehen(proc, ereignis) mit Ereignissen aus
        # ziehen.parse_zeile und ziehen_basis() -> Adresse der Seite (für relative Adressen in gezogenem HTML); setzt der
        # Kern vor start(), nur für Web- und App-Kacheln. Dann bildet cog Ziehen und Ablegen nach und bekommt ein
        # Socket-Paar (unser Ende: _zz). ziehen_senden() stellt Zeilen in eine Schlange, die ein eigener Thread der Reihe
        # nach sendet (_send_ziehen); nur er schließt das Socket, nachdem der Leser (_read_ziehen) fertig ist.
        self.on_ziehen = None
        self.ziehen_basis = None
        self._zz = None
        self._zz_schlange = None
        self._zz_lock = threading.Lock()
        self.cache = cache          # WebCache (nur Web-Kacheln); None: Cache flüchtig im Profil
        self.cache_dir = None
        self.cgroup_dir = cgroup_dir  # Web-cgroup (Netzsperre): darin bekommt die Kachel ihre eigene cgroup (S2)
        self.gruppe = None            # KachelGruppe, nur bei Web-Kacheln
        self.on_url = on_url
        self.url = url
        self.profile = profile_dir
        self.client_env = dict(client_env)
        self.bg = bg
        self.on_exit = on_exit
        self.proc = None
        self.stopping = False
        self._profil_id = None      # (Gerät, Inode) des eigenen Profils: ein neuerer Prozess legt es neu an
        self.fertig = threading.Event()   # Prozess samt Gruppe beendet, Profil gelöscht (oder gemeldet)

    @property
    def pid(self):
        return self.proc.pid if self.proc else None

    def endet(self):
        """Wird der Prozess gerade beendet (stop) oder ist er schon zu Ende? Dann gibt _reap seine Ordner bald frei;
        eine neue Kachel derselben Website wartet kurz darauf (webcache.frei_warten)."""
        return self.stopping or getattr(self.proc, "returncode", None) is not None

    def haelt_ordner_fuer(self, url):
        """Hält der Prozess Ordner der Website von url (Browser-Cache, Anmeldungen H3)? Die gibt er erst frei, wenn
        er beendet ist."""
        name = ordner_name(url)
        return name is not None and name == ordner_name(self.url) and bool(self.cache_dir or self.profil_dir)

    def start(self):
        if os.path.exists(self.profile):
            shutil.rmtree(self.profile)
        os.makedirs(self.profile, mode=0o700)
        for sub in ("data", "cache", "config", "run", "tmp"):
            os.mkdir(os.path.join(self.profile, sub), 0o700)
        self.cache_dir = self.cache.belegen(self, self.url) if self.cache is not None else None
        self.profil_dir = self.webprofil.belegen(self, self.url) if self.webprofil is not None else None
        daten, cookies = webprofil_mod.umgebung(self.profil_dir) if self.profil_dir else (None, None)
        if self.daten_dir:
            os.makedirs(self.daten_dir, mode=0o700, exist_ok=True)
        filter_pfad = None
        if self.inhaltsfilter is not None:
            filter_pfad = os.path.join(self.profile, "inhaltsfilter.json")
            fd = os.open(filter_pfad, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(self.inhaltsfilter)
        env = {
            "PATH": "/usr/bin:/bin",
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "HOME": self.profile,
            "XDG_DATA_HOME": self.daten_dir or daten or os.path.join(self.profile, "data"),
            # HTTP-Cache, HSTS, CacheStorage und Shader: auf der Platte, wenn der Ordner der Website frei ist
            "XDG_CACHE_HOME": self.cache_dir or os.path.join(self.profile, "cache"),
            "XDG_CONFIG_HOME": os.path.join(self.profile, "config"),
            # Eigenes Laufzeitverzeichnis: kein Zugriff auf die Sockets von Sway und Daemon nötig.
            "XDG_RUNTIME_DIR": os.path.join(self.profile, "run"),
            # /tmp ist im Dienst nur lesbar; WebKit braucht Zwischendateien (u. a. Werbeblocker).
            "TMPDIR": os.path.join(self.profile, "tmp"),
        }
        env.update(self.client_env)
        groesse = startgroesse_env(self.startgroesse)
        env.update(groesse)
        if self.wasm_aus:
            env["JSC_useWasm"] = "false"    # Option von JavaScriptCore: kein WebAssembly-Objekt
        if self.sprache:
            env["ONEHUMANITY_COG_SPRACHE"] = self.sprache
        if self.downloads:
            env["ONEHUMANITY_COG_DOWNLOADS"] = self.downloads
            if self.downloads_app:
                env["ONEHUMANITY_COG_DOWNLOADS_APP"] = "1"
        if self.rechtsklick_seite:
            env["ONEHUMANITY_COG_RECHTSKLICK"] = "seite"
        args = list(WEBVIEW) + medien_argumente()
        if endet_bei_absturz(self.key):
            args.append("--webprocess-failure=exit")
        if self.bg:
            args += ["--bg-color=" + self.bg]
        if self.app_ordner:
            ordner = self.app_ordner
            if self.eingang:
                ordner = app_eingang.verbinden(self.app_ordner, self.eingang, self.profile)
            args.append("--dir-handler=%s:%s" % (APP_SCHEMA, ordner))
        if filter_pfad:
            args.append("--content-filter=" + filter_pfad)
        if cookies:
            args.append(cookies)            # --cookie-jar=sqlite:<Ordner der Website>/cookies.sqlite
        args.append(self.url)
        # Ausgaben der Webview landen auf tmpfs (Fehlersuche), nie im Profil.
        logdir = os.path.join(os.path.dirname(self.profile), "..", "logs")
        os.makedirs(logdir, mode=0o700, exist_ok=True)
        log = open(os.path.join(logdir, self.key + ".log"), "ab")
        leiste_r = nav_r = kopf_r = kopf_w = wahl_cog = zz_cog = None
        self.steuerbar = self.kann_zurueck = self.kann_vor = False     # neuer Prozess: meldet sich neu
        self._feld_bits = None
        try:
            if self.on_nav is not None:
                # Befehle für Zurück und Vor (Patch 0016): Lese-Ende für cog, Schreib-Ende hier, nicht blockierend
                nav_r, nav_w = os.pipe()
                with self._leiste_lock:
                    self._nav_w = nav_w
                os.set_blocking(nav_w, False)
                env["ONEHUMANITY_COG_NAV_FD"] = str(nav_r)
                if self.kopf and self.on_kopf is not None:
                    # Kopfleiste (Patch 0018): Schreib-Ende für cog (er setzt close-on-exec, WebKit erbt es nicht),
                    # Lese-Ende hier
                    kopf_r, kopf_w = os.pipe()
                    env["ONEHUMANITY_COG_KOPF_FD"] = str(kopf_w)
                    if isinstance(self.kopf, str):
                        env["ONEHUMANITY_COG_KOPF_NAME"] = self.kopf
            if self.leiste:
                # Lese-Ende für cog (nur dieses fd erbt es, gleiche Nummer), Schreib-Ende bleibt hier, nicht blockierend
                leiste_r, leiste_w = os.pipe()
                with self._leiste_lock:
                    self._leiste_w = leiste_w
                os.set_blocking(leiste_w, False)
                env["ONEHUMANITY_COG_LEISTE"] = self.leiste
                env["ONEHUMANITY_COG_LEISTE_FD"] = str(leiste_r)
                if self.leiste_eingabe:
                    env["ONEHUMANITY_COG_LEISTE_EINGABE"] = self.leiste_eingabe
                if self.leiste_rand:
                    env["ONEHUMANITY_COG_LEISTE_RAND"] = self.leiste_rand
            if self.on_dateiwahl is not None and self.hochladen is not None:
                # Dateiauswahl (Patch 0001): ein Ende des Socket-Paars für cog (er setzt close-on-exec, kein
                # WebKit-Prozess erbt es), unseres liest _read_wahl. Die Optionen vor der Adresse (letztes Argument).
                self.dateiwahl_ordner = self.hochladen.neu()
                hier, wahl_cog = socket.socketpair()
                with self._wahl_lock:
                    self._wahl = hier
                args[-1:-1] = ["--file-chooser-fd=%d" % wahl_cog.fileno(),
                               "--file-chooser-dir=" + self.dateiwahl_ordner]
            if self.on_ziehen is not None:
                # Ziehen und Ablegen (Patch 0025): die Skripte in der Seite und ein Ende des Socket-Paars für cog (er
                # setzt close-on-exec, kein WebKit-Prozess erbt es). Dateien legt der Kern nur in den Upload-Ordner.
                hier_zz, zz_cog = socket.socketpair()
                hier_zz.setblocking(False)              # Leser und Sender warten mit poll (senden_bis)
                with self._zz_lock:
                    self._zz = hier_zz
                    self._zz_schlange = queue.Queue()
                env["ONEHUMANITY_COG_ZIEHEN"] = "1"
                env["ONEHUMANITY_COG_ZIEHEN_FD"] = str(zz_cog.fileno())
                if self.dateiwahl_ordner:
                    env["ONEHUMANITY_COG_ZIEHEN_DIR"] = self.dateiwahl_ordner
            if self.cgroup_dir:
                # Eigene cgroup je Kachel (S2): cgexec.py tritt ein, erst dann startet cog (fail-closed)
                self.gruppe = KachelGruppe(self.cgroup_dir, self.key)
                self.gruppe.anlegen()
                args = [sys.executable, "-E", "-s", "-B", CGEXEC, self.gruppe.pfad] + args
            self.proc = subprocess.Popen(
                args, env=env, cwd=self.profile, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.PIPE, close_fds=True, start_new_session=True,
                pass_fds=tuple(fd for fd in (leiste_r, nav_r, kopf_w) if fd is not None) +
                tuple(s.fileno() for s in (wahl_cog, zz_cog) if s is not None),
            )
        except BaseException:
            log.close()
            self._cache_frei()
            self._leiste_schliessen()
            if kopf_r is not None:
                os.close(kopf_r)
            self._wahl_schliessen()
            self._zz_schliessen()
            if self.dateiwahl_ordner:
                self.hochladen.entfernen(self.dateiwahl_ordner)
            if self.gruppe is not None:
                self.gruppe.entfernen(warten=0.0)
            raise
        finally:
            for fd in (leiste_r, nav_r, kopf_w):
                if fd is not None:
                    os.close(fd)
            for s in (wahl_cog, zz_cog):
                if s is not None:
                    s.close()
        threading.Thread(target=self._read_stderr, args=(log,), name="err-%s" % self.key, daemon=True).start()
        if kopf_r is not None:
            threading.Thread(target=self._read_kopf, args=(kopf_r,), name="kopf-%s" % self.key, daemon=True).start()
        if self._wahl is not None:
            threading.Thread(target=self._read_wahl, args=(self._wahl,), name="wahl-%s" % self.key,
                             daemon=True).start()
        if self._zz is not None:
            threading.Thread(target=self._read_ziehen, args=(self._zz, self._zz_schlange), name="zz-%s" % self.key,
                             daemon=True).start()
            threading.Thread(target=self._send_ziehen, args=(self._zz, self._zz_schlange),
                             name="zz-raus-%s" % self.key, daemon=True).start()
        threading.Thread(target=self._reap, name="reap-%s" % self.key, daemon=True).start()

    def leiste_befehl(self, holen):
        """Leiste als Ebene: Tastatur holen (True: Ebene „top“, Tastatur exklusiv) oder abgeben (False), je ein Byte
        in die Pipe zu cog (Patch 0006). False, wenn das nicht geht (keine Leiste als Ebene, cog beendet, Pipe voll)."""
        return self.leiste_senden(b"1" if holen else b"2")

    def leiste_senden(self, befehle):
        """Befehlsbytes an das cog der Leiste (Patch 0006: 1/2, Patch 0009: o/u, z/v; cog wendet je Art das letzte
        an). False, wenn das nicht geht (keine Leiste als Ebene, cog beendet, Pipe voll)."""
        with self._leiste_lock:
            if self._leiste_w is None or self.stopping:
                return False
            try:
                os.write(self._leiste_w, befehle)
            except OSError:         # BlockingIOError: Pipe voll (cog hängt), BrokenPipeError: cog beendet
                return False
            return True

    def navigieren(self, richtung):
        """Zurück ("zurueck") oder Vor ("vor") an cog (Patch 0016, je ein Byte): Er geht in der Seite oder meldet sich
        am Anfang bzw. Ende (on_nav). False, wenn das nicht geht (Debians cog, beendet, Pipe voll)."""
        with self._leiste_lock:
            if self._nav_w is None or not self.steuerbar or self.stopping:
                return False
            try:
                os.write(self._nav_w, b"z" if richtung == "zurueck" else b"v")
            except OSError:         # BlockingIOError: Pipe voll (cog hängt), BrokenPipeError: cog beendet
                return False
            return True

    def feld_verlauf(self, zurueck, vor):
        """Hat das Feld einen Schritt zurück bzw. vor (Kern)? Für die Pfeile der Kopfleiste (Patch 0018: B/b, F/f über
        die Pipe aus Patch 0016); geschrieben wird nur eine Änderung. False, wenn das nicht geht."""
        bits = (bool(zurueck), bool(vor))
        with self._leiste_lock:
            if self._nav_w is None or not self.kopf or self.stopping:
                return False
            if bits == self._feld_bits:
                return True
            try:
                os.write(self._nav_w, (b"B" if bits[0] else b"b") + (b"F" if bits[1] else b"f"))
            except OSError:         # BlockingIOError: Pipe voll (cog hängt), BrokenPipeError: cog beendet
                return False
            self._feld_bits = bits
            return True

    def kopf_zeigen(self):
        """Kopfleiste zeigen (Patch 0018: K über die Pipe aus Patch 0016): Der Zeiger ruht auf dem Griff über der
        Kachel. cog lässt sie gut eine Sekunde stehen, länger nur mit dem Zeiger darauf. False, wenn das nicht geht."""
        with self._leiste_lock:
            if self._nav_w is None or not self.kopf or self.stopping:
                return False
            try:
                os.write(self._nav_w, b"K")
            except OSError:
                return False
            return True

    def _read_kopf(self, fd):
        """Meldungen der Kopfleiste (Patch 0018) und Adressen ohne Ladevorgang (Patch 0024) lesen, bis cog endet (eigener
        Thread), und dem Kern melden. Zu lange Zeilen fallen ganz weg."""
        rest, verwerfen = b"", False
        try:
            while True:
                try:
                    daten = os.read(fd, 4096)
                except OSError:
                    return
                if not daten:
                    return
                zeilen = (rest + daten).split(b"\n")
                rest = zeilen.pop()
                for z in zeilen:
                    if verwerfen:
                        verwerfen = False           # Ende einer zu langen Zeile
                        continue
                    self._kopf_melden(z)
                if len(rest) > ADRESSE_ZEILE:
                    rest, verwerfen = b"", True
        finally:
            os.close(fd)

    def _read_wahl(self, sock):
        """Anfragen der Dateiauswahl (Patch 0001) lesen, bis cog endet (eigener Thread), und dem Kern melden. Zu lange
        Zeilen fallen ganz weg. Danach ist der Kanal zu: cog bricht dann selbst jede Anfrage ab."""
        rest, verwerfen = b"", False
        try:
            while True:
                try:
                    daten = sock.recv(4096)
                except OSError:
                    return
                if not daten:
                    return
                zeilen = (rest + daten).split(b"\n")
                rest = zeilen.pop()
                for z in zeilen:
                    if verwerfen:
                        verwerfen = False           # Ende einer zu langen Zeile
                        continue
                    self._wahl_melden(z)
                if len(rest) > WAHL_ZEILE:
                    rest, verwerfen = b"", True
        finally:
            with self._wahl_lock:
                if self._wahl is sock:
                    self._wahl = None
            sock.close()

    def _wahl_melden(self, zeile):
        anfrage = parse_choose(zeile)
        if anfrage is None:
            log.warning("Kachel %s: unverständliche Zeile auf dem Kanal der Dateiauswahl", self.key)
            return
        kennung, mehrfach, typen = anfrage
        if self.stopping or self.on_dateiwahl is None:
            self.dateiwahl_antwort(kennung, None)
            return
        try:
            self.on_dateiwahl(self, kennung, mehrfach, typen)
        except Exception:  # Meldung darf den Leser nie beenden; die Seite bekommt dann einen Abbruch
            log.exception("Kachel %s: Dateiauswahl", self.key)
            self.dateiwahl_antwort(kennung, None)

    def dateiwahl_antwort(self, kennung, pfade=None):
        """Antwort an cog (Patch 0001): pfade (absolut, im Upload-Ordner dieses Prozesses) oder None = Abbruch, die
        Seite bekommt keine Datei. Nie blockierend: Geht die Zeile nicht ganz hinaus, ist der Kanal zu (cog bricht dann
        selbst ab). -> True, wenn gesendet."""
        zeile = wahl_antwort(kennung, pfade)
        with self._wahl_lock:
            s = self._wahl
            if s is None:
                return False
            try:
                rest = memoryview(zeile)
                while rest:
                    rest = rest[s.send(rest, socket.MSG_DONTWAIT):]
                return True
            except OSError as e:
                log.warning("Kachel %s: Antwort der Dateiauswahl nicht gesendet (%s), Kanal zu", self.key, e)
                try:
                    s.shutdown(socket.SHUT_RDWR)      # weckt _read_wahl, das ihn schließt
                except OSError:
                    pass
                return False

    def _wahl_schliessen(self):
        """Nur wenn start() scheitert: unser Ende des Socket-Paars schließen (sonst tut es _read_wahl)."""
        with self._wahl_lock:
            s, self._wahl = self._wahl, None
        if s is not None:
            s.close()

    # --- Ziehen und Ablegen (Patch 0025, ziehen.py) -----------------------------------------------------------------
    def _read_ziehen(self, sock, schlange):
        """Zeilen von cog zum Ziehen und Ablegen lesen, bis cog endet (eigener Thread), und dem Kern melden. Zu lange
        Zeilen fallen ganz weg. Am Ende bekommt der Sender das Zeichen zum Schließen (None)."""
        puffer, verwerfen = bytearray(), False
        p = select.poll()
        p.register(sock.fileno(), select.POLLIN)
        try:
            while True:
                try:
                    p.poll()
                    daten = sock.recv(65536)
                except (BlockingIOError, InterruptedError):
                    continue
                except OSError:
                    return
                if not daten:
                    return
                such_ab = len(puffer)
                puffer += daten
                anfang = 0
                while True:
                    ende = puffer.find(b"\n", max(anfang, such_ab))
                    if ende < 0:
                        break
                    if verwerfen:
                        verwerfen = False           # Ende einer zu langen Zeile
                    else:
                        self._ziehen_melden(bytes(puffer[anfang:ende]))
                    anfang = ende + 1
                del puffer[:anfang]
                if len(puffer) > Z.ZEILE_MAX:
                    log.warning("Kachel %s: zu lange Zeile auf dem Kanal zum Ziehen", self.key)
                    puffer, verwerfen = bytearray(), True
        finally:
            with self._zz_lock:
                if self._zz is sock:
                    self._zz = None
                    self._zz_schlange = None
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            schlange.put(None)
            if self.on_ziehen is not None:
                try:
                    self.on_ziehen(self, ("zu",))   # der Kern räumt auf: was dieses cog zog oder als Ziel bekam
                except Exception:  # Aufräumen darf das Ende des Lesers nie verhindern
                    log.exception("Kachel %s: Ziehen (Kanal zu)", self.key)

    def _ziehen_melden(self, zeile):
        basis = None
        if zeile.startswith(b"start ") and self.ziehen_basis is not None:
            try:
                basis = self.ziehen_basis()
            except Exception:  # ohne Adresse fallen nur relative Adressen weg
                basis = None
        ereignis = Z.parse_zeile(zeile, basis)
        if ereignis is None:
            log.warning("Kachel %s: unverständliche Zeile auf dem Kanal zum Ziehen", self.key)
            return
        if self.stopping or self.on_ziehen is None:
            return
        try:
            self.on_ziehen(self, ereignis)
        except Exception:  # Meldung darf den Leser nie beenden
            log.exception("Kachel %s: Ziehen", self.key)

    def ziehen_senden(self, zeile):
        """Zeile an cog (ziehen.zeile_…, ziehen.ZEILE_WEG): in die Schlange, die _send_ziehen der Reihe nach sendet. Nie
        blockierend. False, wenn das nicht geht (kein Kanal, beendet; hängt cog, ist der Kanal zu)."""
        with self._zz_lock:
            s, schlange = self._zz, self._zz_schlange
            if s is None or schlange is None or self.stopping:
                return False
            if schlange.qsize() >= ZIEHEN_SCHLANGE:
                log.warning("Kachel %s: cog nimmt beim Ziehen nichts an, Kanal zu", self.key)
                self._zz = self._zz_schlange = None
                try:
                    s.shutdown(socket.SHUT_RDWR)        # weckt _read_ziehen, das den Sender beendet
                except OSError:
                    pass
                return False
            schlange.put(zeile)
            return True

    def _send_ziehen(self, sock, schlange):
        """Sendet die Zeilen aus der Schlange (eigener Thread), jede höchstens ZIEHEN_FRIST_S lang. Geht eine nicht,
        ist der Kanal zu (cog bricht dann selbst ab). Schließt das Socket, sobald der Leser fertig ist (None)."""
        offen = True
        try:
            while True:
                zeile = schlange.get()
                if zeile is None:
                    return
                if offen and not senden_bis(sock, zeile, ZIEHEN_FRIST_S):
                    log.warning("Kachel %s: Zeile zum Ziehen nicht gesendet, Kanal zu", self.key)
                    offen = False
                    with self._zz_lock:
                        if self._zz is sock:
                            self._zz = self._zz_schlange = None
                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
        finally:
            sock.close()

    def _zz_schliessen(self):
        """Nur wenn start() scheitert: unser Ende des Socket-Paars schließen (sonst tut es _send_ziehen)."""
        with self._zz_lock:
            s, self._zz, self._zz_schlange = self._zz, None, None
        if s is not None:
            s.close()

    def _kopf_melden(self, zeile):
        if zeile.startswith(b"adresse "):
            url = parse_adresse_line(zeile)
            if url is None or self.stopping or self.on_adresse is None:
                return
            try:
                self.on_adresse(self, url)
            except Exception:  # Meldung darf den Leser nie beenden
                log.exception("Kachel %s: Adresse", self.key)
            return
        ereignis = parse_kopf_line(zeile)
        if ereignis is None or self.stopping or self.on_kopf is None:
            return
        try:
            self.on_kopf(self, ereignis)
        except Exception:  # Meldung darf den Leser nie beenden
            log.exception("Kachel %s: Kopfleiste", self.key)

    def _leiste_schliessen(self):
        with self._leiste_lock:
            for name in ("_leiste_w", "_nav_w"):
                fd = getattr(self, name)
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
                    setattr(self, name, None)

    def _read_stderr(self, log_datei):
        """stderr ins Log schreiben und Navigationen melden (aktuelle URL)."""
        fresh = True  # nur Zeilen auswerten, die am Zeilenanfang beginnen
        with log_datei:
            for raw in iter(lambda: self.proc.stderr.readline(MAX_LINE + 1), b""):
                log_datei.write(redact(raw))
                log_datei.flush()
                if self.inhaltsfilter is not None and FILTER_FEHLER in raw and not self.stopping:
                    log.error("Kachel %s: Inhaltsfilter nicht übersetzt – beendet (ohne ihn darf keine App laufen)",
                              self.key)
                    self.stop()
                whole = fresh and raw.endswith(b"\n")
                fresh = raw.endswith(b"\n")
                if self.on_nav is not None and whole and b"(Patch 0016)" in raw:
                    self._nav_melden(raw.decode("utf-8", "replace"))
                if self.on_download is not None and whole and b"(Patch 0017)" in raw:
                    self._download_melden(raw.decode("utf-8", "replace"))
                if self.on_url and whole:
                    text = raw.decode("utf-8", "replace")
                    url = parse_load_line(text)
                    if url is None and meldet_nicht_gezeigte(self.key):
                        url = parse_bleibt_line(text)
                    if url:
                        try:
                            self.on_url(self, url)
                        except Exception:  # Meldung darf den Leser nie beenden
                            pass
            self.proc.stderr.close()

    def _nav_melden(self, text):
        """Zeile von cog ab Patch 0016 auswerten (Thread des Lesers) und dem Kern melden."""
        nav = parse_nav_line(text)
        if nav is None:
            return
        if nav[0] == "verlauf":
            neu = (nav[1], nav[2])
            war = (self.steuerbar, self.kann_zurueck, self.kann_vor)
            self.kann_zurueck, self.kann_vor = neu
            self.steuerbar = self._nav_w is not None
            if war == (self.steuerbar,) + neu:
                return
        try:
            self.on_nav(self, nav[0])
        except Exception:  # Meldung darf den Leser nie beenden
            log.exception("Kachel %s: Verlauf", self.key)

    def _download_melden(self, text):
        """Zeile von cog ab Patch 0017 (Thread des Lesers): ein fertiger Download, dem Kern melden."""
        byte = parse_download_line(text)
        if byte is None:
            return
        try:
            self.on_download(self, byte)
        except Exception:  # Meldung darf den Leser nie beenden
            log.exception("Kachel %s: Download", self.key)

    def _reap(self):
        # Gleich nach dem Start (eigener Thread): das eigene Profil merken – ein neuerer Prozess mit demselben
        # Schlüssel legt es neu an – und bis zum Ende des Aufräumens in laufende() stehen.
        try:
            st = os.lstat(self.profile)
            self._profil_id = (st.st_dev, st.st_ino)
        except OSError:
            pass
        with _laufend_lock:
            _laufend.add(self)
        self.proc.wait()
        self._leiste_schliessen()
        try:
            # Erst wenn kein Prozess der Kachel mehr lebt, schreibt niemand mehr ins Profil oder in den Cache-Ordner:
            # die Prozessgruppe von cog und bei Web-Kacheln ihre cgroup (S2; auch WebKit-Kinder in eigener Sitzung).
            self._gruppe_beenden()
            if self.gruppe is not None:
                self.gruppe.entfernen()
            self._profil_loeschen()
            self._cache_frei()
            if self.dateiwahl_ordner and self.hochladen is not None:
                self.hochladen.entfernen(self.dateiwahl_ordner)    # Upload-Ordner (K4): die Originale bleiben
        except Exception:  # Aufräumen darf das Melden des Endes nie verhindern
            log.exception("Kachel %s: Aufräumen nach dem Ende fehlgeschlagen", self.key)
        finally:
            with _laufend_lock:
                _laufend.discard(self)
            self.fertig.set()
        if self.on_exit:
            self.on_exit(self)

    def _gruppe_beenden(self):
        """Nach dem Ende von cog: warten, bis auch seine Kinder weg sind; Reste mit SIGKILL beenden. True = leer.
        start_new_session: cog führt eine eigene Prozessgruppe (Nummer = seine PID), seine Kinder erben sie."""
        pgid = self.proc.pid if isinstance(self.proc, _POPEN) else None
        if pgid is None or gruppe_warten(pgid, self.GRUPPE_FREI_S):
            return True
        log.warning("Kachel %s: Prozesse leben %.1f s nach dem Ende von cog weiter – SIGKILL an die Gruppe",
                    self.key, self.GRUPPE_FREI_S)
        try:
            os.killpg(pgid, signal.SIGKILL)
        except OSError:
            pass
        if gruppe_warten(pgid, self.GRUPPE_KILL_S):
            return True
        log.warning("Kachel %s: Prozessgruppe %d auch nach SIGKILL nicht leer", self.key, pgid)
        return False

    def _profil_loeschen(self):
        """Profil löschen, solange es noch das eigene ist: Ein neuer Prozess mit demselben Schlüssel legt es neu an,
        dessen Profil bleibt. Was sich nicht löschen lässt, steht im Log. True = gelöscht (oder nicht mehr unseres)."""
        try:
            st = os.lstat(self.profile)
        except FileNotFoundError:
            return True
        if self._profil_id is None or (st.st_dev, st.st_ino) != self._profil_id:
            return True
        if ordner_loeschen(self.profile):
            return True
        n, oben = _reste(self.profile)
        log.warning("Kachel %s: Profil %s nicht gelöscht – %d Einträge übrig (in: %s)", self.key, self.profile, n,
                    ", ".join(oben) or "-")
        return False

    def warten(self, timeout):
        """Wartet höchstens timeout Sekunden, bis der Prozess samt seinen Kindern beendet und das Profil aufgeräumt
        ist. True = fertig."""
        if self.proc is None:
            return True
        return self.fertig.wait(timeout)

    def _cache_frei(self):
        if self.cache is not None and self.cache_dir:
            self.cache_dir = None
            try:
                self.cache.freigeben(self)
            except Exception:  # Aufräumen darf das Beenden nie stören
                pass
        if self.webprofil is not None and self.profil_dir:
            self.profil_dir = None
            try:
                self.webprofil.freigeben(self)
            except Exception:  # dito
                pass

    def _auftauen(self):
        """Stromsparen S3: Eine eingefrorene Kachel kann weder auf die Schließ-Anfrage noch auf SIGTERM antworten.
        S4: Eine gedrosselte soll sich zügig beenden."""
        if self.gruppe is not None and self.gruppe.gefroren:
            self.gruppe.einfrieren(False)
        if self.gruppe is not None and self.gruppe.gedrosselt:
            self.gruppe.drosseln(False)

    def stop(self, polite=0.0, grace=3.0):
        """Beendet den Prozess samt Kindern. Nicht blockierend (warten() wartet auf das Ende).

        polite: so lange auf selbstständiges Beenden warten (nach einer
        Schließ-Anfrage über den Compositor), dann SIGTERM, dann SIGKILL.
        Kinder, die cog überleben, beendet _reap (erst nach einer Frist, damit WebKit fertig schreiben kann).
        """
        self.stopping = True
        self._auftauen()

        def _kill():
            # start_new_session=True: Prozessgruppe = PID des Webview-Prozesses.
            pgid = self.proc.pid
            steps = [(None, polite)] if polite else []
            steps += [(signal.SIGTERM, grace), (signal.SIGKILL, 5.0)]
            for sig, wait in steps:
                self._auftauen()            # falls der Takt gerade noch eingefroren hat
                if sig is not None:
                    try:
                        os.killpg(pgid, sig)
                    except OSError:
                        return
                try:
                    self.proc.wait(wait)
                    return
                except subprocess.TimeoutExpired:
                    pass
            # cog lebt auch nach SIGKILL noch (hängt im Kernel): wenigstens die übrigen Prozesse der Kachel beenden.
            # Nach einem normalen Ende macht das _reap, erst nach einer Frist (WebKit schreibt noch fertig).
            if self.gruppe is not None:
                self.gruppe.toeten()        # auch, was außerhalb der Prozessgruppe läuft (WebKit über bwrap)

        threading.Thread(target=_kill, daemon=True).start()
