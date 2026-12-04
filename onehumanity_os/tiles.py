"""Webview-Prozesse (Kacheln und Shell): je ein eigener Prozess mit eigenem
Profil im RAM (tmpfs unter XDG_RUNTIME_DIR). Argumente immer als Liste."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import threading

WEBVIEW = ["cog", "-P", "wl"]


class WebviewProcess:
    def __init__(self, key, url, profile_dir, client_env, bg=None, on_exit=None):
        self.key = key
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
        for sub in ("data", "cache", "config", "run"):
            os.mkdir(os.path.join(self.profile, sub), 0o700)
        env = {
            "PATH": "/usr/bin:/bin",
            "LANG": os.environ.get("LANG", "C.UTF-8"),
            "HOME": self.profile,
            "XDG_DATA_HOME": os.path.join(self.profile, "data"),
            "XDG_CACHE_HOME": os.path.join(self.profile, "cache"),
            "XDG_CONFIG_HOME": os.path.join(self.profile, "config"),
            # Eigenes Laufzeitverzeichnis: kein Zugriff auf die Sockets von Sway und Daemon nötig.
            "XDG_RUNTIME_DIR": os.path.join(self.profile, "run"),
        }
        env.update(self.client_env)
        args = list(WEBVIEW)
        if self.bg:
            args += ["--bg-color=" + self.bg]
        args.append(self.url)
        # Ausgaben der Webview landen auf tmpfs (Fehlersuche), nie im Profil.
        logdir = os.path.join(os.path.dirname(self.profile), "..", "logs")
        os.makedirs(logdir, mode=0o700, exist_ok=True)
        with open(os.path.join(logdir, self.key + ".log"), "ab") as log:
            self.proc = subprocess.Popen(
                args, env=env, cwd=self.profile, stdin=subprocess.DEVNULL,
                stdout=log, stderr=log, close_fds=True, start_new_session=True,
            )
        threading.Thread(target=self._reap, name="reap-%s" % self.key, daemon=True).start()

    def _reap(self):
        self.proc.wait()
        shutil.rmtree(self.profile, ignore_errors=True)
        if self.on_exit:
            self.on_exit(self)

    def stop(self, polite=0.0, grace=3.0):
        """Beendet den Prozess samt Kindern. Nicht blockierend.

        polite: so lange auf selbstständiges Beenden warten (nach einer
        Schließ-Anfrage über den Compositor), dann SIGTERM, dann SIGKILL.
        """
        self.stopping = True

        def _kill():
            # start_new_session=True: Prozessgruppe = PID des Webview-Prozesses.
            pgid = self.proc.pid
            steps = [(None, polite)] if polite else []
            steps += [(signal.SIGTERM, grace), (signal.SIGKILL, 5.0)]
            for sig, wait in steps:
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

        threading.Thread(target=_kill, daemon=True).start()
