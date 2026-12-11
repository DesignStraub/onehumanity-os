"""Daemon-Seite der System-Ebene (ebene.py): Prozess starten, Bild senden, Ablegen und Teilungen ausführen.

Die Ebene ist ein eigener Prozess (Wayland-Client), außerhalb der Web-cgroup, ohne Netz-
oder API-Zugang: sie spricht nur über ihre Standard-Ein- und -Ausgabe mit dem Daemon.
Fällt sie aus, zeichnet Sway wieder den eckigen Rahmen (core.set_ebene(None)); höchstens
3 Neustarts in 60 s. Sie meldet auch den Leerlauf fürs automatische Sperren (core.on_leerlauf).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time

from .core import ApiError

log = logging.getLogger("onehumanity_os.ebene")


class EbeneDienst:
    # So lange wartet der Lese-Thread nach einem Fehler beim Rückfall, ob die Sitzung gerade endet
    ENDE_WARTEN_S = 2.0

    def __init__(self, core, comp, env, cwd):
        self.core = core
        self.comp = comp
        self.env = env
        self.cwd = cwd
        self.proc = None
        self._lock = threading.Lock()
        self._stopping = False
        self._restarts = []
        self._last_bild = None

    # --- Lebenszyklus --------------------------------------------------
    def start(self):
        env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
        env.update(self.env)
        if os.environ.get("ONEHUMANITY_EBENE_DEBUG") == "1":
            env["ONEHUMANITY_EBENE_DEBUG"] = "1"
        # Ausdrücklich ohne Shell, Argumente als Liste; -E -s -B wie der Daemon selbst
        self.proc = subprocess.Popen([sys.executable, "-E", "-s", "-B", "-m", "onehumanity_os.ebene"],
                                     cwd=self.cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     close_fds=True)
        log.info("System-Ebene gestartet (PID %s)", self.proc.pid)
        threading.Thread(target=self._lesen, args=(self.proc,), name="ebene-lesen", daemon=True).start()
        self.core.set_ebene(self)

    def stop(self, frist=2.0):
        """Beenden ohne Rückfall und ohne Neustart. Zuerst stdin schließen: die Ebene endet dann selbst (Code 0);
        nach `frist` Sekunden SIGTERM, nach einer weiteren SIGKILL."""
        self._stopping = True
        p = self.proc
        if not p or p.poll() is not None:
            return
        with self._lock:
            try:
                if p.stdin:
                    p.stdin.close()
            except OSError:
                pass
        for schritt in (None, p.terminate, p.kill):
            if schritt is not None:
                schritt()
            try:
                p.wait(frist)
                return
            except subprocess.TimeoutExpired:
                pass

    def ausgaben_geaendert(self):
        """Bildschirme an/ab: die Ebene legt ihre Flächen beim Start an -> neu starten."""
        p = self.proc
        if p and p.poll() is None:
            p.terminate()  # _lesen startet neu

    # --- Senden (vom Kern, unter dessen Lock) ---------------------------
    def _send(self, obj):
        p = self.proc
        if p is None or p.poll() is not None:
            return
        data = (json.dumps(obj, separators=(",", ":")) + "\n").encode()
        with self._lock:
            try:
                p.stdin.write(data)
                p.stdin.flush()
            except (OSError, ValueError):    # Ebene weg oder stdin schon geschlossen (stop)
                pass

    def bild(self, bild):
        self._last_bild = bild
        self._send({"bild": bild})

    def fangen(self):
        self._send({"fangen": True})

    # --- Empfangen -----------------------------------------------------
    def _lesen(self, p):
        for raw in p.stdout:
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("bereit"):
                self.comp.rebase_pointer()
            elif isinstance(msg.get("abgelegt"), dict):
                self._ablegen(msg["abgelegt"])
            elif isinstance(msg.get("teilung"), dict):
                self._teilung(msg["teilung"])
            elif isinstance(msg.get("plus"), dict):
                self._plus(msg["plus"])
            elif isinstance(msg.get("kopf"), dict):
                self._kopf(msg["kopf"])
            elif "abbruch" in msg:
                log.info("Ziehen abgebrochen: %s", str(msg["abbruch"])[:80])
            elif msg.get("leerlauf") is True:
                self.core.on_leerlauf()
            elif msg.get("dimmen") is True:
                self.core.on_dimmen()
            elif msg.get("aus") is True:
                self.core.on_aus()
            elif msg.get("wach") is True:
                self.core.on_wach()
            elif msg.get("leerlauf_fehlt"):
                log.warning("Automatisch sperren geht nicht: Sway bietet ext-idle-notify-v1 nicht an")
        code = p.wait()
        # Sway beendet (Sitzungsende): die Ebene endet mit, kein Rückfall, kein Neustart
        if self._sitzung_endet(0):
            return
        log.warning("System-Ebene beendet (Code %s)", code)
        try:
            self.core.set_ebene(None)
        except Exception as e:  # der Thread darf nicht mit Traceback sterben
            # Beim Sitzungsende beendet systemd Ebene und Sway zugleich: Sway ist oft schon weg, bevor der Daemon
            # es merkt, und der Rückfall auf Sways Rahmen scheitert. Endet die Sitzung, ist nichts mehr zu tun.
            if self._sitzung_endet(self.ENDE_WARTEN_S):
                return
            log.error("Rahmen nach dem Ende der System-Ebene nicht gesetzt: %s", e)
        now = time.monotonic()
        self._restarts = [r for r in self._restarts if now - r < 60] + [now]
        if len(self._restarts) > 3:
            log.error("System-Ebene stürzt wiederholt ab – eckige Rahmen bleiben")
            return
        time.sleep(0.2)
        try:
            self.start()
        except OSError as e:
            log.error("System-Ebene nicht gestartet: %s", e)

    def _sitzung_endet(self, warten, takt=0.05):
        """Endet die Sitzung (gestoppt, Herunterfahren gemeldet oder Sway weg)? Wartet höchstens warten Sekunden."""
        ende = time.monotonic() + warten
        while not (self._stopping or self.core.shutting_down or not self.comp.running()):
            if time.monotonic() >= ende:
                return False
            time.sleep(takt)
        return True

    def _ablegen(self, a):
        try:
            von, nach = a.get("von"), a.get("nach")
            if not (isinstance(von, list) and isinstance(nach, list) and len(von) == 3 and len(nach) == 3):
                return
            if not all(isinstance(v, int) and not isinstance(v, bool) for v in von[1:] + nach[1:]):
                return
            if not (isinstance(von[0], str) and isinstance(nach[0], str)):
                return
            r = self.core.drop_tile(von[0], von[1], von[2], nach[0], nach[1], nach[2])
            log.info("Abgelegt %s -> %s: %s", von, nach, r)
        except ApiError as e:
            log.info("Ablegen nicht möglich: %s", e.message)


    def _teilung(self, t):
        """Griff losgelassen (Aufteilung anpassen): Teilung nr auf Lage pos. Der Kern prüft und begrenzt."""
        try:
            nr, pos, stand, ausgabe = t.get("nr"), t.get("pos"), t.get("stand"), t.get("ausgabe")
            if not all(isinstance(v, int) and not isinstance(v, bool) for v in (nr, pos, stand)):
                return
            if not isinstance(ausgabe, str):
                return
            r = self.core.aufteilung_verschieben(nr, pos, stand=stand, ausgabe=ausgabe)
            log.info("Teilung %d auf %d: %s", nr, pos, "veraltet" if r.get("veraltet") else r.get("lage"))
        except ApiError as e:
            log.info("Teilung nicht verschoben: %s", e.message)

    def _kopf(self, k):
        """Zeiger ruht auf dem Griff über einer Kachel oder klickt ihn an (Punkt in Ausgabe-Koordinaten): Die
        Kopfleiste der Kachel kommt, ein Klick gibt ihr dazu den Fokus. Welche Kachel, prüft der Kern."""
        try:
            ausgabe, x, y, klick = k.get("ausgabe"), k.get("x"), k.get("y"), k.get("klick", False)
            if not isinstance(ausgabe, str) or not all(isinstance(v, int) and not isinstance(v, bool) for v in (x, y)):
                return
            if not isinstance(klick, bool):
                return
            r = self.core.kopf_griff(ausgabe, x, y, klick=klick)
            if klick:
                log.info("Griff %s %d,%d angeklickt: Kachel %s", ausgabe, x, y, r.get("id"))
        except ApiError as e:
            log.info("Griff: %s", e.message)

    def _plus(self, p):
        """Klick auf ein Plus (freies Feld, Punkt in Ausgabe-Koordinaten): Suche über dem Feld öffnen. Ob dort noch
        ein Plus liegt, prüft der Kern."""
        try:
            ausgabe, x, y = p.get("ausgabe"), p.get("x"), p.get("y")
            if not isinstance(ausgabe, str) or not all(isinstance(v, int) and not isinstance(v, bool) for v in (x, y)):
                return
            r = self.core.plus_klick(ausgabe, x, y)
            log.info("Plus %s %d,%d: Feld %s", ausgabe, x, y, r.get("feld"))
        except ApiError as e:
            log.info("Plus: Suche nicht geöffnet: %s", e.message)


def cwd_of_package():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
