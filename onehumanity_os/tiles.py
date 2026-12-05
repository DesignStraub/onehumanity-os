"""Webview-Prozesse (Kacheln und Shell): je ein eigener Prozess mit eigenem
Profil im RAM (tmpfs unter XDG_RUNTIME_DIR). Argumente immer als Liste.
Nur der Cache einer Web-Kachel darf auf die Platte (webcache.WebCache: ein Ordner je Website), und eine
installierte App hat ihren Datenordner auf der Platte (meine_apps: XDG_DATA_HOME = app-daten/<kennung>)."""
from __future__ import annotations

import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import threading

from .cgroups import KachelGruppe
from .urlcheck import APP_SCHEMA

log = logging.getLogger("onehumanity_os.tiles")

# cog lehnt jede Berechtigungsanfrage einer Seite ab: Kamera, Mikrofon, Standort, Benachrichtigungen usw. Das ist
# auch cogs Standard (0.18.5); hier steht es ausdrücklich, damit die Sperre nicht an einem Standard hängt. In der VM
# geprüft (Stromsparen S3b, 6.12.): Mit Aufnahmegerät und Ton-Paketen bekommt getUserMedia NotAllowedError, nur mit
# "all" bekäme die Seite das Mikrofon (docs/security.md).
WEBVIEW = ["cog", "-P", "wl", "--set-permissions=none"]
CGEXEC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cgexec.py")
MAX_LINE = 8192

# cog meldet jeden Ladeschritt auf stderr (core/cog-webkit-utils.c,
# cog_handle_web_view_load_changed): "<URI> Loading..." beim Festschreiben der
# Navigation. Die URI stammt aus webkit_web_view_get_uri() im UI-Prozess, nicht
# aus dem Seiteninhalt. Der Daemon prüft sie trotzdem erneut (urlcheck).
_LOAD_RE = re.compile(r"^Cog-Core-Message: (?:[0-9:.]+: )?<(.+)> (Loading\.\.\.|Loaded successfully\.)$")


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


class WebviewProcess:
    def __init__(self, key, url, profile_dir, client_env, bg=None, on_exit=None, on_url=None, cgroup_dir=None,
                 cache=None, app_ordner=None, daten_dir=None, wasm_aus=False, inhaltsfilter=None):
        self.key = key
        # Installierte App: cog liefert oneapp://… aus diesem Ordner (nur dieser Version) und speichert die Daten
        # der App (localStorage, IndexedDB) dauerhaft in daten_dir statt im Profil auf tmpfs.
        self.app_ordner = app_ordner
        self.daten_dir = daten_dir
        # App ohne "wasm": true: WebAssembly in JavaScriptCore ganz aus. Die CSP allein reicht nicht: WebKit 2.48
        # lässt WebAssembly auch ohne 'wasm-unsafe-eval' zu (in der VM geprüft, tests/vm/test_a2.py).
        self.wasm_aus = wasm_aus
        # Installierte App: Regeln für den Inhaltsfilter von WebKit (JSON, apppaket.inhaltsfilter). Liegt als Datei
        # im Profil; cog --content-filter sperrt damit jedes Laden außer zu den Domains der App, auch die Navigation.
        self.inhaltsfilter = inhaltsfilter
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

    @property
    def pid(self):
        return self.proc.pid if self.proc else None

    def start(self):
        if os.path.exists(self.profile):
            shutil.rmtree(self.profile)
        os.makedirs(self.profile, mode=0o700)
        for sub in ("data", "cache", "config", "run", "tmp"):
            os.mkdir(os.path.join(self.profile, sub), 0o700)
        self.cache_dir = self.cache.belegen(self, self.url) if self.cache is not None else None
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
            "XDG_DATA_HOME": self.daten_dir or os.path.join(self.profile, "data"),
            # HTTP-Cache, HSTS, CacheStorage und Shader: auf der Platte, wenn der Ordner der Website frei ist
            "XDG_CACHE_HOME": self.cache_dir or os.path.join(self.profile, "cache"),
            "XDG_CONFIG_HOME": os.path.join(self.profile, "config"),
            # Eigenes Laufzeitverzeichnis: kein Zugriff auf die Sockets von Sway und Daemon nötig.
            "XDG_RUNTIME_DIR": os.path.join(self.profile, "run"),
            # /tmp ist im Dienst nur lesbar; WebKit braucht Zwischendateien (u. a. Werbeblocker).
            "TMPDIR": os.path.join(self.profile, "tmp"),
        }
        env.update(self.client_env)
        if self.wasm_aus:
            env["JSC_useWasm"] = "false"    # Option von JavaScriptCore: kein WebAssembly-Objekt
        args = list(WEBVIEW)
        if self.bg:
            args += ["--bg-color=" + self.bg]
        if self.app_ordner:
            args.append("--dir-handler=%s:%s" % (APP_SCHEMA, self.app_ordner))
        if filter_pfad:
            args.append("--content-filter=" + filter_pfad)
        args.append(self.url)
        # Ausgaben der Webview landen auf tmpfs (Fehlersuche), nie im Profil.
        logdir = os.path.join(os.path.dirname(self.profile), "..", "logs")
        os.makedirs(logdir, mode=0o700, exist_ok=True)
        log = open(os.path.join(logdir, self.key + ".log"), "ab")
        try:
            if self.cgroup_dir:
                # Eigene cgroup je Kachel (S2): cgexec.py tritt ein, erst dann startet cog (fail-closed)
                self.gruppe = KachelGruppe(self.cgroup_dir, self.key)
                self.gruppe.anlegen()
                args = [sys.executable, "-E", "-s", "-B", CGEXEC, self.gruppe.pfad] + args
            self.proc = subprocess.Popen(
                args, env=env, cwd=self.profile, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.PIPE, close_fds=True, start_new_session=True,
            )
        except BaseException:
            log.close()
            self._cache_frei()
            if self.gruppe is not None:
                self.gruppe.entfernen(warten=0.0)
            raise
        threading.Thread(target=self._read_stderr, args=(log,), name="err-%s" % self.key, daemon=True).start()
        threading.Thread(target=self._reap, name="reap-%s" % self.key, daemon=True).start()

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
                if self.on_url and whole:
                    url = parse_load_line(raw.decode("utf-8", "replace"))
                    if url:
                        try:
                            self.on_url(self, url)
                        except Exception:  # Meldung darf den Leser nie beenden
                            pass
            self.proc.stderr.close()

    def _reap(self):
        self.proc.wait()
        if self.gruppe is not None:
            # Erst wenn kein Prozess der Kachel mehr lebt (auch WebKit-Kinder in eigener Sitzung), ist das Profil frei
            self.gruppe.entfernen()
        shutil.rmtree(self.profile, ignore_errors=True)
        self._cache_frei()
        if self.on_exit:
            self.on_exit(self)

    def warten(self, timeout):
        """Wartet höchstens timeout Sekunden auf das Ende des Prozesses. True = beendet."""
        if self.proc is None:
            return True
        try:
            self.proc.wait(timeout)
            return True
        except subprocess.TimeoutExpired:
            return False

    def _cache_frei(self):
        if self.cache is not None and self.cache_dir:
            self.cache_dir = None
            try:
                self.cache.freigeben(self)
            except Exception:  # Aufräumen darf das Beenden nie stören
                pass

    def _auftauen(self):
        """Stromsparen S3: Eine eingefrorene Kachel kann weder auf die Schließ-Anfrage noch auf SIGTERM antworten.
        S4: Eine gedrosselte soll sich zügig beenden."""
        if self.gruppe is not None and self.gruppe.gefroren:
            self.gruppe.einfrieren(False)
        if self.gruppe is not None and self.gruppe.gedrosselt:
            self.gruppe.drosseln(False)

    def stop(self, polite=0.0, grace=3.0):
        """Beendet den Prozess samt Kindern. Nicht blockierend.

        polite: so lange auf selbstständiges Beenden warten (nach einer
        Schließ-Anfrage über den Compositor), dann SIGTERM, dann SIGKILL.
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
                    break
                except subprocess.TimeoutExpired:
                    pass
            # Übrig gebliebene Kindprozesse der Gruppe (falls vorhanden) beenden.
            try:
                os.killpg(pgid, signal.SIGKILL)
            except OSError:
                pass
            if self.gruppe is not None:
                self.gruppe.toeten()        # auch, was außerhalb der Prozessgruppe läuft (WebKit über bwrap)

        threading.Thread(target=_kill, daemon=True).start()
