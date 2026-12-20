"""Sway-Adapter: der EINZIGE Ort im Daemon, der Sway kennt.

- startet Sway mit einer erzeugten Konfiguration,
- legt Fenster per IPC exakt auf Rechtecke (schwebend, ohne Rahmen),
- versteckt Kacheln anderer Desktops im Scratchpad (keine Überlappung),
- schickt ein ganzes Umlegen als einen Befehl (gemeinsam(): Sway zeigt es in einem Schritt),
- liefert Fenster-, Fokus- und Ausgabe-Ereignisse.

Sway-Befehle enthalten nur Zahlen (con_id, Pixel) und Konstanten – nie Eingaben
von Nutzern oder Webseiten.
"""
from __future__ import annotations

import contextlib
import logging
import os
import re
import subprocess
import threading
import time

from .compositor import Compositor, Output
from . import anzeige
from .sway_ipc import IpcError, SwayIPC, walk

log = logging.getLogger("onehumanity_os.compositor_sway")

_KEYS_RE = re.compile(r"^(--release )?[A-Za-z0-9_+]+$")
# Gesten auf dem Touchpad (bindgesture, Sway ab 1.8; Debian 13: 1.10.1): Wischen mit 3 oder 4 Fingern
_GESTE_RE = re.compile(r"^swipe:[34]:(left|right|up|down)$")
_ARG_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_FARBE_RE = re.compile(r"^#[0-9a-f]{6}$")
_XKB_RE = re.compile(r"^[a-z]{2,3}$")

DRAG_NOP = "onehumanity-ziehen"
# Tastenkürzel: "nop" startet keinen Prozess; Sway meldet die Belegung samt Text als IPC-Ereignis, der Daemon führt
# den Befehl aus. Vorher startete jedes Kürzel per exec (über /bin/sh) einen eigenen onectl (Python), bevor der
# Daemon davon erfuhr (Befund vom 7.12., PLAN 3l).
KUERZEL_NOP = "onehumanity-befehl"
FRAME = 2  # Rahmenbreite der Kacheln in Pixeln (liegt innerhalb des Rechtecks)
SCHLUCKEN_S = 2.0  # so lange gelten die Fokus-Ereignisse, die show() eines Fensters ohne Fokus erwartet

HEADLESS_OUTPUTS = [
    ("HEADLESS-1", 1280, 800, 0, 0),
    ("HEADLESS-2", 1280, 800, 1280, 0),
]

# Virtuelle Grafik ohne Bildtakt (PLAN.md 3ze): virtio-gpu (PCI 1af4:1050, QEMU) meldet jeden Bildwechsel sofort als
# fertig. Ohne Takt zeichnet Sway so oft es kann, und die Seiten zeichnen mit (Test-VM 20.12., Full HD, animiertes
# Spendenbanner auf Wikipedia: 404 % CPU für diese eine Kachel, Sway 23 %). Gegenmittel nur dort: Sway zeichnet
# höchstens einmal je Bildwechsel der Ausgabe (max_render_time 1; gemessen 176 % und 10 %), und die Ausgabe läuft mit
# höchstens 60 Hz; QEMU bot 1920 × 1080 und 3840 × 2160 mit 75 Hz an (gemessen 150 % und 9 %), im Vollbild die Rate
# des Mac-Bildschirms (144 Hz, PLAN.md 3zb). Echte Grafik gibt den Takt selbst vor; dort bleibt beides wie üblich.
VIRTIO_GPU = ("0x1af4", "0x1050")
BILDRATE_HOECHSTENS = 60500      # mHz: 60 und 59,94 Hz bleiben, 75 und 144 Hz nicht
_AUSGABE_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def virtuelle_grafik(drm="/sys/class/drm"):
    """True, wenn eine Grafikkarte virtio-gpu ist (VM ohne Bildtakt). Liest nur sysfs."""
    try:
        namen = os.listdir(drm)
    except OSError:
        return False
    for n in sorted(namen):
        if not re.match(r"^card[0-9]+$", n):
            continue
        try:
            with open(os.path.join(drm, n, "device", "vendor")) as f:
                hersteller = f.read().strip()
            with open(os.path.join(drm, n, "device", "device")) as f:
                geraet = f.read().strip()
        except OSError:
            continue
        if (hersteller, geraet) == VIRTIO_GPU:
            return True
    return False


def modus_hoechstens(aktuell, modi, hoechstens=BILDRATE_HOECHSTENS):
    """Reine Funktion: aktueller Modus (Breite, Höhe, mHz) und alle angebotenen -> derselbe Bildpunkt-Umfang mit der
    höchsten Bildrate bis hoechstens, wenn der aktuelle darüber liegt; sonst None (auch ohne passenden Modus)."""
    w, h, r = aktuell
    if r <= hoechstens:
        return None
    passend = [m for m in modi if m[0] == w and m[1] == h and 0 < m[2] <= hoechstens]
    return max(passend, key=lambda m: m[2]) if passend else None


class SwayCompositor(Compositor):
    def __init__(self, runtime_dir, bindings, headless=False, log_path=None, bg="#000000", akzent="#ffffff",
                 drm="/sys/class/drm"):
        """bg/akzent: Farben schon in der ersten Sway-Konfiguration (gespeicherte Darstellung), damit beim Start
        nicht erst die Standardfarbe erscheint. drm: sysfs der Grafikkarten (virtuelle_grafik)."""
        if not (_FARBE_RE.match(bg) and _FARBE_RE.match(akzent)):
            raise ValueError("ungültige Farbe")
        self.rt = runtime_dir
        self.bindings = list(bindings)
        self.headless = headless
        # Ohne Bildschirm taktet das Headless-Backend selbst (60 Hz); nur echte Sitzungen auf virtio-gpu brauchen es
        self.ohne_bildtakt = not headless and virtuelle_grafik(drm)
        self._bildrate_versucht = set()  # (Ausgabe, Modus, Ziel): je Fall nur ein Versuch, auch wenn Sway ihn nicht übernimmt
        self.log_path = log_path
        self.proc = None
        self.ipc = None
        self.socket_path = None
        self.wayland_display = None
        self._hidden = set()
        self._ohne_fokus_pids = set()   # kein_fokus(pid): Fenster dieser Prozesse zeigt show() ohne Fokus
        self._ohne_fokus = set()        # ... ihre Fenster (con_id)
        self._schlucken = []            # Fokus-Ereignisse, die show() dabei selbst auslöst (Fenster in Reihenfolge)
        self._schlucken_erst = False    # noch keins davon gesehen: ältere Ereignisse davor gehen durch
        self._schlucken_bis = 0.0
        # gemeinsam(): je Thread die gesammelten Befehle [(win, Text, (Art, Argumente…))], None außerhalb
        self._stapel = threading.local()
        self.bg = bg                 # Hintergrund zwischen den Kacheln (set_appearance)
        self.akzent = akzent
        self._lock = threading.Lock()

    # --- Konfiguration -------------------------------------------------
    def config_text(self):
        lines = [
            "# erzeugt von onehumanity_os (compositor_sway.py) – nicht von Hand ändern",
            "xwayland disable",
            "default_border none",
            "default_floating_border none",
            "floating_minimum_size 1 x 1",
            "floating_maximum_size -1 x -1",
            "focus_follows_mouse no",
            "focus_on_window_activation none",
            "mouse_warping none",
            # Neue Fenster legt Sway schwebend in die Mitte der Ausgabe. Erst danach setzt der Daemon sie an ihren Platz;
            # bei langsamem Zeichnen (4K) sah man sie von der Mitte dorthin "fliegen" (Befund vom 6.12.). Deshalb geht
            # jedes neue Fenster schon beim Erscheinen unsichtbar in den Scratchpad, und show() zeigt es in einem
            # Schritt an seinem Platz.
            "for_window [all] floating enable, border none, move scratchpad",
            # Hintergrund zwischen den Kacheln (Abstände). Ecken runden kann Debians Sway nicht.
            "output * bg %s solid_color" % self.bg,
            # Rahmen nur für Kacheln (show(..., frame=True), ohne System-Ebene): aktive Kachel in Akzentfarbe,
            # andere dunkle Haarlinie. Spalten: Rand, Hintergrund, Text, Indikator, Kind-Rand
            "client.focused {0} {0} #000000 {0} {0}".format(self.akzent),
            "client.focused_inactive #3a3a3c #3a3a3c #ffffff #3a3a3c #3a3a3c",
            "client.unfocused #3a3a3c #3a3a3c #ffffff #3a3a3c #3a3a3c",
        ]
        # Alt + linke Maustaste: Ziehen zwischen Feldern. "nop" startet keinen Prozess; der Daemon
        # sieht die Belegung als IPC-Ereignis und lässt die System-Ebene den Zeiger fangen.
        lines.append("bindsym --whole-window Mod1+button1 nop %s" % DRAG_NOP)
        if self.headless:
            for name, w, h, x, y in HEADLESS_OUTPUTS:
                lines.append("output %s resolution %dx%d position %d %d" % (name, w, h, x, y))
        if self.ohne_bildtakt:
            lines.append("output * max_render_time 1")        # höchstens ein Bild je Bildwechsel (VIRTIO_GPU)
        for keys, args in self.bindings:
            geste = bool(_GESTE_RE.match(keys))
            if not (geste or _KEYS_RE.match(keys)) or not all(_ARG_RE.match(a) for a in args):
                raise ValueError("ungültiges Tastenkürzel: %r %r" % (keys, args))
            # Eine Geste meldet Sway wie ein Tastenkürzel (IPC-Ereignis "binding" mit dem nop-Befehl)
            lines.append("%s %s nop %s %s" % ("bindgesture" if geste else "bindsym", keys, KUERZEL_NOP, " ".join(args)))
        return "\n".join(lines) + "\n"

    # --- Lebenszyklus --------------------------------------------------
    def start(self, timeout=30.0):
        cfg = os.path.join(self.rt, "sway.conf")
        fd = os.open(cfg, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(self.config_text())

        env = {k: v for k, v in os.environ.items() if k not in ("WAYLAND_DISPLAY", "SWAYSOCK", "DISPLAY")}
        env["XDG_RUNTIME_DIR"] = self.rt
        if self.headless:
            env.update(WLR_BACKENDS="headless", WLR_RENDERER="pixman", WLR_LIBINPUT_NO_DEVICES="1")
        before = set(os.listdir(self.rt))
        log = open(self.log_path, "ab") if self.log_path else subprocess.DEVNULL
        self.proc = subprocess.Popen(
            ["sway", "-c", cfg], env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, close_fds=True
        )
        self.socket_path = os.path.join(self.rt, "sway-ipc.%d.%d.sock" % (os.getuid(), self.proc.pid))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError("Sway ist beim Start beendet worden (Code %s)" % self.proc.returncode)
            if os.path.exists(self.socket_path):
                try:
                    self.ipc = SwayIPC(self.socket_path)
                    self.ipc.get_version()
                    break
                except (OSError, IpcError):
                    self.ipc = None
            time.sleep(0.1)
        if self.ipc is None:
            raise RuntimeError("Sway-IPC nicht erreichbar")
        new = sorted(n for n in set(os.listdir(self.rt)) - before if n.startswith("wayland-") and not n.endswith(".lock"))
        if not new:
            raise RuntimeError("kein Wayland-Socket gefunden")
        self.wayland_display = new[0]

    def wait(self, timeout=None):
        try:
            return self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            return None

    def rebase_pointer(self):
        try:
            self.ipc.command("seat - cursor move 0 0")
        except (OSError, IpcError):
            pass

    def set_appearance(self, bg, akzent):
        if not (_FARBE_RE.match(bg) and _FARBE_RE.match(akzent)):
            raise ValueError("ungültige Farbe")
        self.bg, self.akzent = bg, akzent
        self.ipc.command("output * bg %s solid_color" % bg)
        self.ipc.command("client.focused {0} {0} #000000 {0} {0}".format(akzent))

    def set_keyboard(self, layout):
        if not _XKB_RE.match(layout):
            raise ValueError("ungültige Tastaturbelegung")
        self.ipc.command("input type:keyboard xkb_layout %s" % layout)

    def set_scale(self, name, faktor):
        if not anzeige.ausgabe_gueltig(name) or faktor not in anzeige.STUFEN:
            raise ValueError("ungültige Ausgabe oder Skalierung")
        self.ipc.command('output "%s" scale %s' % (name, ("%.2f" % faktor).rstrip("0").rstrip(".")))

    def bildschirme_an(self, an):
        self.ipc.command("output * power %s" % ("on" if an else "off"))

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        # SIGTERM statt IPC "exit": Sway beendet sich darauf genauso selbst (in der VM Code 0). Nach dem geordneten
        # Beenden (alle Fenster zu, Ebene weg) stürzte Sway 1.10.1 bei "exit" jedes Mal ab (Code -11, 6 von 6).
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def client_env(self):
        # Absoluter Pfad: Clients brauchen keinen Zugriff auf unser XDG_RUNTIME_DIR.
        return {"WAYLAND_DISPLAY": os.path.join(self.rt, self.wayland_display)}

    # --- Abfragen ------------------------------------------------------
    def outputs(self):
        outs = []
        for o in self.ipc.get_outputs():
            if not o.get("active"):
                continue
            if self.ohne_bildtakt:
                self._bildrate_begrenzen(o)
            r = o["rect"]
            outs.append(Output(o["name"], r["x"], r["y"], r["width"], r["height"], bool(o.get("focused"))))
        outs.sort(key=lambda o: (o.x, o.y, o.name))
        return outs

    def _bildrate_begrenzen(self, o):
        """VM ohne Bildtakt (VIRTIO_GPU): dieselbe Auflösung mit höchstens 60 Hz. Die Ausgabe meldet sich danach neu
        (sync_outputs); dann liegt sie im Rahmen, und es geschieht nichts mehr."""
        m = o.get("current_mode") or {}
        try:
            aktuell = (int(m["width"]), int(m["height"]), int(m["refresh"]))
            modi = [(int(x["width"]), int(x["height"]), int(x["refresh"])) for x in o.get("modes") or []]
        except (KeyError, TypeError, ValueError):
            return
        ziel = modus_hoechstens(aktuell, modi)
        name = o.get("name") or ""
        if ziel is None or not _AUSGABE_RE.match(name) or (name, aktuell, ziel) in self._bildrate_versucht:
            return
        # Nur einmal je Fall: Übernähme Sway den Modus nicht, meldete sich die Ausgabe neu, und outputs() versuchte es
        # sonst immer wieder (Schleife über sync_outputs).
        self._bildrate_versucht.add((name, aktuell, ziel))
        try:
            self.ipc.command("output %s mode %dx%d@%.3fHz" % (name, ziel[0], ziel[1], ziel[2] / 1000.0))
            log.info("Ausgabe %s: %d × %d mit %.3f Hz statt %.3f Hz (VM ohne Bildtakt)", name, ziel[0], ziel[1],
                     ziel[2] / 1000.0, aktuell[2] / 1000.0)
        except IpcError as e:
            log.warning("Ausgabe %s: Bildrate nicht begrenzt: %s", name, e)

    def modi(self):
        out = {}
        for o in self.ipc.get_outputs():
            m = o.get("current_mode") or {}
            if o.get("active") and m.get("width") and m.get("height"):
                out[o["name"]] = (int(m["width"]), int(m["height"]))
        return out

    def windows(self):
        return {n["id"]: n["pid"] for n in walk(self.ipc.get_tree()) if n.get("pid") and n.get("type") in ("con", "floating_con")}

    def geometrien(self):
        # rect = äußere Box des Containers (so wie show() sie mit "resize set" und "move position" setzt);
        # Fenster im Scratchpad (Arbeitsbereich __i3_scratch) gelten als versteckt.
        out = {}

        def gehe(node, versteckt):
            if node.get("type") == "workspace":
                versteckt = node.get("name") == "__i3_scratch"
            if node.get("pid") and node.get("type") in ("con", "floating_con"):
                r = node.get("rect") or {}
                out[node["id"]] = None if versteckt else (r.get("x"), r.get("y"), r.get("width"), r.get("height"))
            for c in node.get("nodes", []) + node.get("floating_nodes", []):
                gehe(c, versteckt)

        gehe(self.ipc.get_tree(), False)
        return out

    # --- Befehle -------------------------------------------------------
    def _cmd(self, win, text):
        self.ipc.command("[con_id=%d] %s" % (int(win), text))

    def inhalt(self, rect, frame=False):
        """Mit Rahmen (border pixel FRAME) ist der Inhalt rundum FRAME Pixel kleiner als das Rechteck."""
        w, h = int(rect[2]), int(rect[3])
        if frame:
            w, h = w - 2 * FRAME, h - 2 * FRAME
        return (max(1, w), max(1, h))

    @staticmethod
    def _platz(rect, frame, unsichtbar):
        x, y, w, h = (int(v) for v in rect)
        border = "border pixel %d" % FRAME if frame else "border none"
        # Reihenfolge wichtig: erst Größe, dann Position (sonst skaliert Sway um die Mitte).
        return "floating enable, %s, opacity %d, resize set %d px %d px, move absolute position %d px %d px" % (
            border, 0 if unsichtbar else 1, w, h, x, y)

    @contextlib.contextmanager
    def gemeinsam(self):
        """show() und hide() in diesem Block gehen erst am Ende hinaus, alle in EINEM Sway-Befehl (mit ";" getrennt).
        Sway wendet einen Befehl als eine Transaktion an: Es wartet auf alle Fenster mit neuer Größe (höchstens
        200 ms) und zeigt dann alles in einem Schritt. Einzeln war jedes Fenster eine eigene Transaktion nach der
        vorigen, dazwischen sah man Zwischenstände mit Lücken (Aufnahme in Full HD am 10.12.: vier Zwischenbilder in
        0,3 s beim Wechsel von drei Spalten auf Viertel, PLAN.md 3q). Verschachtelt sendet erst der äußerste Block.
        Gilt je Thread: Aufrufe anderer Threads gehen wie bisher sofort hinaus."""
        if getattr(self._stapel, "liste", None) is not None:
            yield
            return
        self._stapel.liste = []
        try:
            yield
        except BaseException:
            try:
                self._stapel_senden()
            except Exception as e:  # noqa: BLE001 – der ursprüngliche Fehler zählt
                log.warning("Sway: gesammelte Befehle nach einem Fehler: %s", e)
            raise
        else:
            self._stapel_senden()
        finally:
            self._stapel.liste = None

    def _stapel_senden(self):
        """Gesammelte Befehle dieses Threads als einen Befehl senden (gemeinsam() bleibt offen). Geht er nicht ganz
        durch (bei manchen Fehlern bricht Sway den Rest ab), jedes Fenster einzeln wie ohne gemeinsam() nachholen."""
        liste = getattr(self._stapel, "liste", None)
        if not liste:
            return
        self._stapel.liste = []
        befehl = "; ".join("[con_id=%d] %s" % (int(win), text) for win, text, _art in liste)
        with self._lock:
            try:
                self.ipc.command(befehl)
                return
            except IpcError as e:
                log.info("Sway: gemeinsamer Befehl nicht ganz ausgeführt (%s), einzeln nachholen", "; ".join(e.fehler))
        self._einzeln_nachholen(liste)

    def _einzeln_nachholen(self, liste):
        """Stand aus dem Baum (was ist versteckt, was gibt es noch), dann jedes Fenster einzeln anlegen. Geschlossene
        überspringen. Ein Fehler dabei wird wie ohne gemeinsam() gemeldet, aber erst nach den übrigen Fenstern."""
        geo = self.geometrien()
        with self._lock:
            for win, _text, _art in liste:
                if win in geo:
                    if geo[win] is None:
                        self._hidden.add(win)
                    else:
                        self._hidden.discard(win)
        erster = None
        for win, _text, art in liste:
            if win not in geo:
                continue
            try:
                if art[0] == "zeigen":
                    self._show_jetzt(win, *art[1:])
                else:
                    self._hide_jetzt(win)
            except IpcError as e:
                erster = erster or e
        if erster is not None:
            raise erster

    def show(self, win, rect, frame=False, unsichtbar=False):
        """Zeigt das Fenster im Rechteck. unsichtbar: opacity 0 (Vorschlag 10, core.UNSICHTBAR): Für Sway ist es
        sichtbar und bekommt Bild-Takte, es zeichnet also weiter; zu sehen ist es nicht. Jeder Aufruf setzt die
        Deckkraft, auch zurück auf 1. In gemeinsam() erst am Ende des Blocks, mit den übrigen in einem Befehl."""
        stapel = getattr(self._stapel, "liste", None)
        if stapel is not None:
            with self._lock:
                if win not in self._ohne_fokus:
                    text = self._platz(rect, frame, unsichtbar)
                    if win in self._hidden:
                        text = "scratchpad show, " + text
                    stapel.append((win, text, ("zeigen", tuple(rect), frame, unsichtbar)))
                    self._hidden.discard(win)
                    return
            # Fenster ohne Fokus (Hinweis): Das bisher Gesammelte geht zuerst hinaus, damit die Fokus-Ereignisse, die
            # _zeigen erwartet, direkt auf seinen eigenen Befehl folgen.
            self._stapel_senden()
        self._show_jetzt(win, rect, frame, unsichtbar)

    def _show_jetzt(self, win, rect, frame=False, unsichtbar=False):
        place = self._platz(rect, frame, unsichtbar)
        # Ein verstecktes Fenster zeigen und platzieren in EINEM Befehl: Sway wendet die ganze Liste in einem Schritt an,
        # das Fenster erscheint nie an seiner alten Stelle (ein neues nie in der Mitte der Ausgabe).
        with self._lock:
            ohne_fokus = win in self._ohne_fokus
            # scratchpad show gibt dem Fenster immer den Fokus (Sway 1.10, root_scratchpad_show). Ein Fenster ohne Fokus
            # (Hinweis „Was ist neu?“) zeigt "move container to workspace current": genauso oben auf, aber Sway gibt den
            # Fokus im selben Befehl an das vorher fokussierte Fenster zurück, ohne dieses anzuheben (cmd_move_container;
            # anheben tut nur der Befehl focus). Die zwei Fokus-Ereignisse dazwischen sieht der Daemon nicht.
            zeigen = ("move container to workspace current, " if ohne_fokus else "scratchpad show, ") + place
            versteckt = win in self._hidden
            try:
                if versteckt:
                    self._zeigen(win, zeigen, ohne_fokus)
                else:
                    self._cmd(win, place)
            except IpcError as e:
                # Sway hat das Fenster selbst gezeigt oder versteckt (scratchpad show schaltet um): Die Annahme stimmte
                # nicht. Einmal umschalten und erneut platzieren, wieder in einem Befehl.
                if not any("scratchpad" in f for f in e.fehler):
                    raise
                self._zeigen(win, zeigen, ohne_fokus)
            self._hidden.discard(win)

    def _zeigen(self, win, befehl, ohne_fokus):
        """Befehl, der ein verstecktes Fenster zeigt (unter self._lock). Ohne Fokus: vorher merken, welche
        Fokus-Ereignisse er auslöst (erst das Fenster selbst, dann das bisher fokussierte), damit
        _fenster_ereignis sie schluckt."""
        if ohne_fokus:
            vorher = self._fokussiert()
            self._schlucken = [win] + ([vorher] if vorher is not None and vorher != win else [])
            self._schlucken_erst = True
            self._schlucken_bis = time.monotonic() + SCHLUCKEN_S
        try:
            self._cmd(win, befehl)
        except IpcError:
            self._schlucken = []
            raise

    def _fokussiert(self):
        """con_id des Fensters mit Tastaturfokus, sonst None (Fokus auf einem leeren Arbeitsbereich)."""
        for n in walk(self.ipc.get_tree()):
            if n.get("focused"):
                return n["id"] if n.get("pid") and n.get("type") in ("con", "floating_con") else None
        return None

    def _eigenes_fokus_ereignis(self, win):
        """True für ein Fokus-Ereignis, das _zeigen() erwartet: der Daemon sieht es nicht, für ihn hat sich der Fokus
        nie bewegt. Ältere Ereignisse vor dem ersten erwarteten gehen durch. Kommt danach ein anderes (Klick genau in
        diesem Moment), gilt die Erwartung nicht mehr; nach SCHLUCKEN_S ebenso."""
        with self._lock:
            if not self._schlucken:
                return False
            if time.monotonic() > self._schlucken_bis:
                self._schlucken = []
                return False
            if win == self._schlucken[0]:
                self._schlucken.pop(0)
                self._schlucken_erst = False
                return True
            if not self._schlucken_erst:
                self._schlucken = []
            return False

    def hide(self, win):
        stapel = getattr(self._stapel, "liste", None)
        if stapel is None:
            self._hide_jetzt(win)
            return
        with self._lock:
            if win not in self._hidden:
                stapel.append((win, "move scratchpad", ("verstecken",)))
                self._hidden.add(win)

    def _hide_jetzt(self, win):
        with self._lock:
            if win not in self._hidden:
                self._cmd(win, "move scratchpad")
                self._hidden.add(win)

    def focus(self, win):
        self._stapel_senden()       # in gemeinsam(): erst das Umlegen, dann der Fokus (wie ohne)
        with self._lock:
            # "focus" auf ein verstecktes Fenster würde es in Sway einblenden (an seiner alten Stelle,
            # über den Kacheln) – und der Daemon hielte es weiter für versteckt. Daher nie.
            if win in self._hidden:
                return
        self._cmd(win, "focus")

    def kein_fokus(self, pid):
        # Sway 1.10: no_focus gilt für Fenster, die danach erscheinen (nur nicht für das erste eines Arbeitsbereichs;
        # die Leiste ist immer schon da). Die Regel bleibt bis zum Ende der Sitzung, PIDs kehren so bald nicht wieder.
        # Neue Fenster erscheinen unsichtbar im Scratchpad: Den Fokus gäbe ihnen erst show(), das zeigt sie deshalb
        # ohne (Befund vom 6.12.: der Hinweis nahm der Kachel das Tippen weg).
        pid = int(pid)
        self._stapel_senden()
        self.ipc.command("no_focus [pid=%d]" % pid)
        with self._lock:
            self._ohne_fokus_pids.add(pid)

    def close(self, win):
        self._stapel_senden()
        try:
            self._cmd(win, "kill")
        except IpcError:
            pass

    # --- Ereignisse ----------------------------------------------------
    def _fenster_ereignis(self, obj, handler):
        con = obj.get("container") or {}
        change = obj.get("change")
        if change == "new" and con.get("pid"):
            with self._lock:
                # for_window hat es schon in den Scratchpad gelegt (Sway führt die Regel beim Erscheinen aus, bevor ein
                # Befehl des Daemons ankommt): show() zeigt es von dort aus
                self._hidden.add(con["id"])
                if con["pid"] in self._ohne_fokus_pids:
                    self._ohne_fokus.add(con["id"])
            handler.on_window_new(con["id"], con["pid"])
        elif change == "close":
            with self._lock:
                self._hidden.discard(con.get("id"))
                self._ohne_fokus.discard(con.get("id"))
            handler.on_window_close(con.get("id"))
        elif change == "focus":
            if self._eigenes_fokus_ereignis(con.get("id")):
                return
            handler.on_window_focus(con.get("id"))

    @staticmethod
    def _belegung(obj, handler):
        """IPC-Ereignis "binding": Ziehen mit Alt oder ein Tastenkürzel (nop mit den Argumenten, config_text)."""
        teile = ((obj.get("binding") or {}).get("command") or "").split()
        if teile == ["nop", DRAG_NOP]:
            handler.on_drag_start()
        elif len(teile) > 2 and teile[:2] == ["nop", KUERZEL_NOP]:
            handler.on_shortcut(teile[2:])

    def run_events(self, handler):
        """Meldungen von Sway an den Kern, bis Sway endet. Scheitert der Kern an einer Meldung, geht es mit der nächsten
        weiter: Meist ist ein Fenster schon weg, das er noch anfassen wollte ("No matching node"). Vorher endete hier
        die Schleife, der Kern hielt Sway für beendet und sah keine Fenster mehr (9.12. in der VM: ein Programm mit
        zwei Fenstern endete). Nur ein Fehler der Verbindung selbst heißt: Sway ist weg."""
        ev = SwayIPC(self.socket_path)
        try:
            for name, obj in ev.subscribe(["window", "output", "shutdown", "binding"]):
                if name == "shutdown":
                    handler.on_shutdown()
                    return
                try:
                    self._ereignis(name, obj, handler)
                except Exception:                            # noqa: BLE001 – die Verbindung zu Sway steht noch
                    log.exception("Sway-Meldung %s: Kern scheiterte", name)
        except (OSError, IpcError):
            handler.on_shutdown()
        finally:
            ev.close()

    def _ereignis(self, name, obj, handler):
        if name == "binding":
            self._belegung(obj, handler)
        elif name == "window":
            self._fenster_ereignis(obj, handler)
        elif name == "output":
            handler.on_outputs_changed()
