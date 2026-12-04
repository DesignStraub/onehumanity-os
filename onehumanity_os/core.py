"""Kern des Daemons: Zustand von Ausgaben, Layouts und Kacheln.

Kennt nur die Compositor-Schnittstelle (compositor.py), nie Sway direkt.
Alle öffentlichen Methoden sind thread-sicher (ein Lock für alles).
"""
from __future__ import annotations

import logging
import threading
import time

from . import layout as L
from .compositor import EventHandler
from .layout import Rect
from .urlcheck import UrlError, check_url

log = logging.getLogger("onehumanity_os.core")

BAR_HEIGHT = 52                 # Leiste (Dock) am unteren Rand: Layouts, Favoriten, Suche
# Design: heller, ruhiger Hintergrund hinter den Kacheln (auch Shell-Hintergrund)
DESKTOP_BG = "#e8e8ed"
AKZENT = "#0071e3"
ECKEN_RADIUS = 10               # runde Kachelecken (zeichnet die System-Ebene, ebene.py)
MAX_TILES = 16
VORLAGE_URL = "vorlage:"        # interne Kennung der Vorlagen-Kachel (keine Web-Adresse, nie an cog)
DATEIEN_URL = "dateien:"        # interne Kennung der Dateien-Kachel (F6)
EINSTELLUNGEN_URL = "einstellungen:"   # interne Kennung der Einstellungs-Kachel (F5)
# System-Kacheln: Seite vom Daemon, eigenes Token, nicht in der Web-cgroup
SYSTEM_ARTEN = {"vorlage": VORLAGE_URL, "dateien": DATEIEN_URL, "einstellungen": EINSTELLUNGEN_URL}
SYSTEM_TITEL = {"vorlage": "Vorlage", "dateien": "Dateien", "einstellungen": "Einstellungen"}
DIRECTIONS = ("next", "prev", "other-output")


class ApiError(Exception):
    def __init__(self, status, code, message):
        Exception.__init__(self, message)
        self.status = status
        self.code = code
        self.message = message


def bad_request(code, msg):
    return ApiError(400, code, msg)


def not_found(msg):
    return ApiError(404, "not_found", msg)


class Tile:
    def __init__(self, tid, url, output, slot):
        self.id = tid
        self.url = url              # Start-URL
        self.current_url = url      # zuletzt festgeschriebene Navigation (von cog gemeldet, geprüft)
        self.output = output        # aktuelle Ausgabe
        self.home_output = output   # Ausgabe, auf die die Kachel zurückkehrt
        self.slot = slot            # gespeichertes Feld
        self.proc = None
        self.win = None
        self.applied = None         # (rect, visible) zuletzt an den Compositor gegeben
        self.art = "web"            # "web" oder eine System-Kachel des Daemons (SYSTEM_ARTEN: vorlage E4, dateien F6)


class Shell:
    def __init__(self, output):
        self.output = output
        self.proc = None
        self.win = None
        self.applied = None
        self.restarts = []


class SystemView:
    """System-Webview ohne festen Platz (die Suche): liegt versteckt bereit, erscheint auf Befehl."""

    def __init__(self, key):
        self.key = key
        self.proc = None
        self.win = None
        self.offen = False
        self.restarts = []


class Core(EventHandler):
    def __init__(self, comp, make_process, api_port, shell_url, default_layout="halves", gap=0, suche_url=None,
                 vorlage_url=None, dateien_url=None, einstellungen_url=None):
        """make_process(key, url, bg, on_exit) -> Prozessobjekt mit start(), stop(), pid.
        suche_url: Funktion -> URL der Such-Seite (mit eigenem Token); None = ohne Suche."""
        self.comp = comp
        self.make_process = make_process
        self.api_port = api_port
        self.shell_url = shell_url
        self.default_layout = default_layout
        self.gap = gap               # Abstand zwischen Kacheln und zum Rand (gerade Pixelzahl)
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.version = 0
        self.outputs = []            # [compositor.Output]
        self.layouts = {}            # Ausgabe -> Layout-Name
        self.active = {}             # Ausgabe -> {feld: tile_id}
        self.tiles = {}              # tile_id -> Tile (Einfügereihenfolge = Öffnungsreihenfolge)
        self.shells = {}             # Ausgabe -> Shell
        self.focused_tile = None
        self.focus_pending = None
        self.shutting_down = False
        self.first_shell_request = None
        self._seq = 0
        # Zusätzliche Zustandsteile (z. B. Favoriten): Name -> Funktion. Werden
        # außerhalb des Locks abgefragt (keine Lock-Verschachtelung).
        self.extra_state = {}
        self.suche_url = suche_url
        self.vorlage_url = vorlage_url  # Funktion -> URL der Vorlagen-Seite (mit eigenem Token); None = ohne
        self.dateien_url = dateien_url  # Funktion -> URL der Dateien-Seite (mit eigenem Token); None = ohne
        self.einstellungen_url = einstellungen_url  # ebenso für die Einstellungs-Seite (F5)
        self.raum = None             # zuletzt geladener oder gespeicherter Arbeitsraum (Variable {arbeitsraum})
        self.suche = None            # SystemView, sobald gestartet
        self.suche_seq = 0           # zählt jedes Öffnen und Schließen (die Such-Seite wartet darauf)
        # System-Ebene (runde Ecken, Fokusrahmen, Ziehen): Objekt mit bild(dict) und fangen().
        # Ohne Ebene zeichnet Sway einen eckigen Rahmen um die Kacheln (rahmen=True).
        self.ebene = None
        self._neue_fenster = {}      # Fenster -> Zeit des Erscheinens (Sways eigener Fokus auf neue Fenster)
        self._auto_fokus_bis = 0.0   # kurz nach dem Schließen eines Fensters: Fokuswechsel kommt von Sway
        self.eigene_layouts = None   # E5: Speicher eigener Layouts (setzt EigeneLayouts selbst)
        self.rahmen = True
        self._ebene_last = None

    # ------------------------------------------------------------------
    # Hilfen (Aufrufer hält das Lock)
    # ------------------------------------------------------------------
    def _bump(self):
        self.version += 1
        self.cond.notify_all()
        self._ebene_senden()

    def _ebene_bild(self):
        """Was die System-Ebene zeichnet, je Ausgabe in Ausgabe-Koordinaten (reine Ableitung)."""
        sichtbar = [t for t in self.tiles.values() if t.win is not None and t.applied and t.applied[1]]
        ausgaben = {}
        for o in self.outputs:
            def lokal(r):
                return [r[0] - o.x, r[1] - o.y, r[2], r[3]]
            mine = [t for t in sichtbar if t.output == o.name]
            fokus = None
            # Fokusrahmen nur, wenn es mehr als eine sichtbare Kachel gibt (sonst ist klar, wo der Fokus ist)
            if len(sichtbar) > 1:
                for t in mine:
                    if t.id == self.focused_tile:
                        fokus = lokal(t.applied[0])
            ausgaben[o.name] = {
                "kacheln": [lokal(t.applied[0]) for t in mine],
                "fokus": fokus,
                "felder": [lokal(r) for r in L.slot_rects(self.layouts[o.name], self._area(o), self.gap)],
            }
        return {"bg": DESKTOP_BG, "akzent": AKZENT, "radius": ECKEN_RADIUS, "ausgaben": ausgaben}

    def _ebene_senden(self):
        if self.ebene is None or self.shutting_down:
            return
        bild = self._ebene_bild()
        if bild != self._ebene_last:
            self._ebene_last = bild
            self.ebene.bild(bild)

    def set_ebene(self, ebene):
        """Ebene an (Objekt) oder aus (None). Mit Ebene entfällt Sways eckiger Rahmen."""
        with self.lock:
            if self.shutting_down:
                return
            self.ebene = ebene
            self._ebene_last = None
            rahmen = ebene is None
            if rahmen != self.rahmen:
                self.rahmen = rahmen
                for t in self.tiles.values():
                    t.applied = None
                self._apply_all()
            self._ebene_senden()

    def _output_names(self):
        return [o.name for o in self.outputs]

    def _get_output(self, name):
        for o in self.outputs:
            if o.name == name:
                return o
        raise not_found("Ausgabe %r gibt es nicht" % (name,))

    def _focused_output_name(self):
        try:
            for o in self.comp.outputs():
                if o.focused:
                    return o.name
        except Exception:  # Compositor-Abfrage fehlgeschlagen: erste Ausgabe nehmen
            log.exception("Fokus-Abfrage fehlgeschlagen")
        if self.focused_tile in self.tiles:
            return self.tiles[self.focused_tile].output
        return self.outputs[0].name if self.outputs else None

    def _resolve_output(self, name):
        if name in (None, "", "focused"):
            name = self._focused_output_name()
            if name is None:
                raise ApiError(409, "no_output", "keine Ausgabe vorhanden")
        if not isinstance(name, str):
            raise bad_request("bad_output", "Ausgabe muss ein Name sein")
        self._get_output(name)
        return name

    def _get_tile(self, tid):
        if tid == "focused":
            tid = self.focused_tile
            if tid not in self.tiles:
                raise not_found("keine Kachel hat den Fokus")
        if tid not in self.tiles:
            raise not_found("Kachel %r gibt es nicht" % (tid,))
        return self.tiles[tid]

    def _tiles_on(self, name):
        return [t for t in self.tiles.values() if t.output == name]

    def _area(self, o):
        return Rect(o.x, o.y, o.w, o.h - BAR_HEIGHT)

    def _bar_rect(self, o):
        return Rect(o.x, o.y + o.h - BAR_HEIGHT, o.w, BAR_HEIGHT)

    def _eff(self, t):
        return L.effective_slot(self.layouts[t.output], t.slot)

    def _apply(self, name):
        """Legt alle Kacheln einer Ausgabe gemäß Layout an den Compositor."""
        try:
            o = self._get_output(name)
        except ApiError:
            return
        tiles = self._tiles_on(name)
        place = L.arrange(self.layouts[name], self._area(o), [(t.id, t.slot) for t in tiles], self.active.get(name),
                          self.gap)
        # Erst verstecken, dann zeigen: so liegen nie zwei sichtbare Fenster übereinander.
        for t in tiles:
            p = place[t.id]
            if t.win is not None and not p.visible and t.applied != (None, False):
                self.comp.hide(t.win)
                t.applied = (None, False)
        for t in tiles:
            p = place[t.id]
            want = (tuple(p.rect), True)
            if t.win is not None and p.visible and t.applied != want:
                self.comp.show(t.win, p.rect, frame=self.rahmen)
                t.applied = want

    def _apply_all(self):
        for name in self._output_names():
            self._apply(name)

    def _place_shell(self, s):
        try:
            o = self._get_output(s.output)
        except ApiError:
            return
        want = tuple(self._bar_rect(o))
        if s.win is not None and s.applied != want:
            self.comp.show(s.win, Rect(*want))
            s.applied = want

    def _suche_offen(self):
        return self.suche is not None and self.suche.offen and self.suche.win is not None

    def _fenster_fokus(self, win):
        """Tastaturfokus setzen – außer die Suche ist offen: dann behält sie ihn (und liegt oben).
        Die Kachel bekommt den Fokus beim Schließen der Suche (focused_tile)."""
        self.comp.focus(self.suche.win if self._suche_offen() else win)

    def _focus(self, t):
        self.active.setdefault(t.output, {})[self._eff(t)] = t.id
        self._apply(t.output)
        self.focused_tile = t.id
        if t.win is not None:
            self._fenster_fokus(t.win)
            self.focus_pending = None
        else:
            self.focus_pending = t.id

    def _new_id(self):
        self._seq += 1
        return "t%d" % self._seq

    # ------------------------------------------------------------------
    # Prozesse
    # ------------------------------------------------------------------
    def _system_url(self, art):
        return {"vorlage": self.vorlage_url, "dateien": self.dateien_url,
                "einstellungen": self.einstellungen_url}.get(art)

    def _start_tile(self, t):
        if t.art in SYSTEM_ARTEN:
            # System-Kachel: eigene Seite vom Daemon, eigenes Token; Schlüssel ohne "tile-" -> nicht in der Web-cgroup
            t.proc = self.make_process("sys-%s-%s" % (t.art, t.id), self._system_url(t.art)(), DESKTOP_BG,
                                       self._on_process_exit)
            t.proc.start()
            log.info("System-Kachel %s (%s) gestartet (PID %s)", t.id, t.art, t.proc.pid)
            return
        t.proc = self.make_process("tile-" + t.id, t.url, None, self._on_process_exit, self._on_url)
        t.proc.start()
        log.info("Kachel %s gestartet (PID %s): %s", t.id, t.proc.pid, t.url)

    def _start_shell(self, name):
        s = self.shells.get(name) or Shell(name)
        self.shells[name] = s
        s.win = None
        s.applied = None
        s.proc = self.make_process("shell-" + name, self.shell_url(name), DESKTOP_BG, self._on_process_exit)
        s.proc.start()
        log.info("Shell für %s gestartet (PID %s)", name, s.proc.pid)

    def _start_suche(self):
        v = self.suche or SystemView("suche")
        self.suche = v
        v.win = None
        v.offen = False
        # Transparenter Hintergrund: die Seite zeichnet abgedunkelte Fläche und runde Karte selbst.
        v.proc = self.make_process("suche", self.suche_url(), "#00000000", self._on_process_exit)
        v.proc.start()
        log.info("Suche gestartet (PID %s)", v.proc.pid)

    def _suche_rect(self):
        """Über der aktiven Kachel; ohne Kachel über der Fläche der aktiven Ausgabe."""
        t = self.tiles.get(self.focused_tile)
        if t is not None and t.win is not None and t.applied and t.applied[1]:
            return Rect(*t.applied[0])
        name = self._focused_output_name()
        return self._area(self._get_output(name)) if name else None

    def _close_suche(self, refocus=True):
        v = self.suche
        if v is None or not v.offen:
            return False
        v.offen = False
        self.suche_seq += 1  # auch Schließen weckt die Such-Seite (sie leert sich dann)
        if v.win is not None:
            self.comp.hide(v.win)
        if refocus and self.focused_tile in self.tiles and self.tiles[self.focused_tile].win is not None:
            self.comp.focus(self.tiles[self.focused_tile].win)
        self._bump()
        return True

    def _on_url(self, proc, url):
        """Navigation in einer Kachel. Nur gültige http(s)-URLs übernehmen."""
        try:
            url = check_url(url, blocked_ports=(self.api_port,))
        except UrlError:
            return
        with self.lock:
            for t in self.tiles.values():
                if t.proc is proc and t.current_url != url:
                    t.current_url = url
                    self._bump()
                    return

    def _on_process_exit(self, proc):
        with self.lock:
            if self.shutting_down:
                return
            for t in list(self.tiles.values()):
                if t.proc is proc:
                    log.info("Kachel %s beendet (Code %s)", t.id, proc.proc.returncode)
                    self._remove_tile(t)
                    self._bump()
                    return
            v = self.suche
            if v is not None and v.proc is proc and not proc.stopping:
                now = time.monotonic()
                v.restarts = [r for r in v.restarts if now - r < 60] + [now]
                if len(v.restarts) > 3:
                    log.error("Suche stürzt wiederholt ab – kein Neustart")
                    return
                log.warning("Suche beendet (Code %s) – Neustart", proc.proc.returncode)
                self._start_suche()
                return
            for name, s in list(self.shells.items()):
                if s.proc is proc and not proc.stopping and name in self._output_names():
                    now = time.monotonic()
                    s.restarts = [r for r in s.restarts if now - r < 60] + [now]
                    if len(s.restarts) > 3:
                        log.error("Shell für %s stürzt wiederholt ab – kein Neustart", name)
                        return
                    log.warning("Shell für %s beendet (Code %s) – Neustart", name, proc.proc.returncode)
                    self._start_shell(name)
                    return

    def _remove_tile(self, t, refocus=True):
        self.tiles.pop(t.id, None)
        for slots in self.active.values():
            for k in [k for k, v in slots.items() if v == t.id]:
                del slots[k]
        if self.focused_tile == t.id:
            self.focused_tile = None
        self._apply(t.output)
        # Fokus auf den neuen obersten Reiter im selben Feld, sonst irgendeine Kachel der Ausgabe.
        rest = self._tiles_on(t.output)
        if refocus and rest and self.focused_tile is None and not self.shutting_down:
            same = [x for x in rest if self._eff(x) == L.effective_slot(self.layouts[t.output], t.slot)]
            self._focus((same or rest)[-1])

    # ------------------------------------------------------------------
    # Compositor-Ereignisse
    # ------------------------------------------------------------------
    def on_window_new(self, win, pid):
        with self.lock:
            # Sway fokussiert jedes neue Fenster selbst; dieser Fokus ist kein Klick des Nutzers
            # und darf die offene Suche nicht schließen (siehe on_window_focus).
            now = time.monotonic()
            self._neue_fenster = {w: t for w, t in self._neue_fenster.items() if now - t < 2.0}
            self._neue_fenster[win] = now
            for t in self.tiles.values():
                if t.proc and t.proc.pid == pid:
                    if t.win is not None and t.win != win:
                        # Zweites Fenster derselben Kachel = Popup. cog (0.18.5) öffnet window.open und
                        # target=_blank im selben Fenster; kommt doch eines, überlagert es nie etwas.
                        log.warning("Popup-Fenster %s der Kachel %s wird geschlossen (siehe docs/webview.md)",
                                    win, t.id)
                        self.comp.close(win)
                        return
                    t.win = win
                    t.applied = None
                    self._apply(t.output)
                    if self.focus_pending == t.id:
                        self._focus(t)
                    elif self.focused_tile in self.tiles and self.tiles[self.focused_tile].win is not None:
                        # Sway fokussiert jedes neue Fenster. Erscheint eine früher geöffnete Kachel
                        # erst nach einer späteren, bleibt der Fokus bei der zuletzt gewählten.
                        self._fenster_fokus(self.tiles[self.focused_tile].win)
                    elif self._suche_offen():
                        self.comp.focus(self.suche.win)
                    self._bump()
                    return
            for s in self.shells.values():
                if s.proc and s.proc.pid == pid:
                    s.win = win
                    self._place_shell(s)
                    # Fokus zurück auf die Kachel, die ihn hatte (oder die offene Suche)
                    if self.focused_tile in self.tiles and self.tiles[self.focused_tile].win is not None:
                        self._fenster_fokus(self.tiles[self.focused_tile].win)
                    elif self._suche_offen():
                        self.comp.focus(self.suche.win)
                    return
            v = self.suche
            if v is not None and v.proc and v.proc.pid == pid:
                v.win = win
                self.comp.hide(win)  # liegt versteckt bereit
                v.offen = False
                if self.focused_tile in self.tiles and self.tiles[self.focused_tile].win is not None:
                    self.comp.focus(self.tiles[self.focused_tile].win)
                return
        log.warning("Unbekanntes Fenster %s (PID %s) wird geschlossen", win, pid)
        self.comp.close(win)

    def on_window_close(self, win):
        with self.lock:
            # Danach fokussiert Sway selbst ein anderes Fenster – auch das ist kein Klick (on_window_focus).
            self._auto_fokus_bis = time.monotonic() + 0.5
            for t in self.tiles.values():
                if t.win == win:
                    t.win = None
                    t.applied = None
            for s in self.shells.values():
                if s.win == win:
                    s.win = None
                    s.applied = None
            if self.suche is not None and self.suche.win == win:
                self.suche.win = None
                self.suche.offen = False

    def on_window_focus(self, win):
        with self.lock:
            # Fokusverlust schließt die Suche sofort (Klick auf eine andere Kachel oder die Leiste) –
            # außer Sway hat nur ein eben erschienenes Fenster fokussiert: dann bleibt die Suche vorn.
            if self._suche_offen() and win != self.suche.win:
                now = time.monotonic()
                if now - self._neue_fenster.get(win, -1e9) < 2.0 or now < self._auto_fokus_bis:
                    self.comp.focus(self.suche.win)
                else:
                    self._close_suche(refocus=False)
            for t in self.tiles.values():
                if t.win == win:
                    if self.focused_tile != t.id:
                        self.focused_tile = t.id
                        self._bump()
                    return

    def on_outputs_changed(self):
        with self.lock:
            self.sync_outputs()

    def on_shutdown(self):
        log.info("Compositor meldet Ende")
        # Ab jetzt endet alles: Kachel- und Ebenen-Ende nicht mehr neu anordnen (Sway ist weg)
        with self.lock:
            self.shutting_down = True

    def sync_outputs(self):
        """Gleicht Ausgaben mit dem Compositor ab (Start, Anstecken, Trennen)."""
        with self.lock:
            new = self.comp.outputs()
            old_names = set(self._output_names())
            new_names = [o.name for o in new]
            same_geometry = [tuple(o[:5]) for o in new] == [tuple(o[:5]) for o in self.outputs]
            if set(new_names) == old_names and same_geometry:
                self.outputs = new
                return
            self.outputs = new
            removed = old_names - set(new_names)
            added = [n for n in new_names if n not in old_names]
            for name in new_names:
                self.layouts.setdefault(name, self.default_layout)
                self.active.setdefault(name, {})
            # Getrennte Ausgaben: Shell beenden, Kacheln als Reiter auf die erste verbleibende Ausgabe.
            for name in removed:
                s = self.shells.pop(name, None)
                if s and s.proc:
                    s.proc.stop()
                if new_names:
                    target = new_names[0]
                    for t in self._tiles_on(name):
                        t.output = target
                        t.slot = min(t.slot, L.slot_count(self.layouts[target]) - 1)
                        t.applied = None
                    log.info("Ausgabe %s getrennt – Kacheln auf %s gestapelt", name, target)
                self.active.pop(name, None)
            # Neue Ausgaben: Shell starten, heimatliche Kacheln zurückholen.
            if self.suche is None and self.suche_url is not None and new_names:
                self._start_suche()
            for name in added:
                self._start_shell(name)
                for t in self.tiles.values():
                    if t.home_output == name and t.output != name:
                        t.output = name
                        t.applied = None
                        log.info("Kachel %s kehrt auf %s zurück", t.id, name)
            for t in self.tiles.values():
                t.applied = None
            for s in self.shells.values():
                s.applied = None
                self._place_shell(s)
            self._apply_all()
            if self.ebene is not None and (added or removed):
                self.ebene.ausgaben_geaendert()
            self._bump()

    # ------------------------------------------------------------------
    # System-API (von server.py aufgerufen)
    # ------------------------------------------------------------------
    def snapshot(self):
        snap = self._snapshot()
        for name, fn in self.extra_state.items():
            snap[name] = fn()
        return snap

    def notify(self):
        """Von außen (z. B. Favoriten geändert): Shells über Long-Poll informieren."""
        with self.lock:
            self._bump()

    def _snapshot(self):
        with self.lock:
            outs = []
            for o in self.outputs:
                lay = self.layouts[o.name]
                tiles = self._tiles_on(o.name)
                place = L.arrange(lay, self._area(o), [(t.id, t.slot) for t in tiles],
                                  self.active.get(o.name), self.gap)
                outs.append({
                    "name": o.name,
                    "rect": {"x": o.x, "y": o.y, "w": o.w, "h": o.h},
                    "layout": lay,
                    "slots": L.slot_count(lay),
                    "tiles": [{
                        "id": t.id,
                        "art": t.art,
                        "url": t.url,
                        "current_url": t.current_url,
                        "slot": place[t.id].slot,
                        "stored_slot": t.slot,
                        "visible": place[t.id].visible,
                        "home_output": t.home_output,
                        "ready": t.win is not None,
                        "rect": dict(zip("xywh", place[t.id].rect)),
                    } for t in tiles],
                })
            return {
                "version": self.version,
                "layouts": L.namen(),
                "layouts_standard": list(L.LAYOUT_NAMES),
                # Felder je Layout als Bruchteile (x0, y0, x1, y1): daraus zeichnet die Leiste ihre Symbole
                "layout_felder": {n: L.bruchteile(n) for n in L.namen()},
                "slot_counts": {n: L.slot_count(n) for n in L.namen()},
                "focused_tile": self.focused_tile,
                "arbeitsraum": self.raum,
                "suche_offen": bool(self.suche and self.suche.offen),
                "outputs": outs,
            }

    def wait_for_change(self, since, timeout=25.0):
        deadline = time.monotonic() + timeout
        with self.cond:
            while self.version <= since:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self.cond.wait(left)
        return self.snapshot()

    def note_shell_request(self):
        """Misst die Startzeit: wann die erste Shell die API erreicht."""
        if self.first_shell_request is not None:
            return
        try:
            with open("/proc/uptime") as f:
                up = f.read().split()[0]
        except OSError:
            up = "?"
        self.first_shell_request = up
        log.info("Erste Shell-Anfrage an die API: %s s nach Systemstart", up)

    def open_tile(self, url, output=None, slot=None, focus=True, home_output=None, art="web"):
        with self.lock:
            if art in SYSTEM_ARTEN:
                if self._system_url(art) is None:
                    raise ApiError(501, "not_available", "%s-Kachel nicht verfügbar" % SYSTEM_TITEL[art])
                url = SYSTEM_ARTEN[art]
            elif art != "web":
                raise bad_request("bad_art", "unbekannte Kachel-Art")
            else:
                try:
                    url = check_url(url, blocked_ports=(self.api_port,))
                except UrlError as e:
                    raise bad_request("bad_url", str(e))
            if len(self.tiles) >= MAX_TILES:
                raise ApiError(409, "too_many_tiles", "höchstens %d Kacheln" % MAX_TILES)
            name = self._resolve_output(output)
            lay = self.layouts[name]
            if slot is None:
                slot = L.next_free_slot(lay, [t.slot for t in self._tiles_on(name)])
                if slot is None:  # alles belegt: als Reiter zum Feld der fokussierten Kachel
                    ft = self.tiles.get(self.focused_tile)
                    slot = self._eff(ft) if ft and ft.output == name else L.slot_count(lay) - 1
            else:
                self._check_slot(lay, slot)
            t = Tile(self._new_id(), url, name, slot)
            t.art = art
            if home_output:
                t.home_output = home_output
            self.tiles[t.id] = t
            self._start_tile(t)
            if focus:
                self._focus(t)
            else:
                self.active.setdefault(name, {})[self._eff(t)] = t.id
            self._bump()
            return {"id": t.id, "output": name, "slot": self._eff(t), "url": url}

    def _check_slot(self, lay, slot):
        if not isinstance(slot, int) or isinstance(slot, bool) or not 0 <= slot < L.slot_count(lay):
            raise bad_request("bad_slot", "Feld muss 0..%d sein" % (L.slot_count(lay) - 1))

    def active_tile(self):
        """Die fokussierte Kachel (für Befehle ohne Kachel-Parameter)."""
        with self.lock:
            t = self.tiles.get(self.focused_tile)
            if t is None:
                raise ApiError(409, "no_tile", "Keine aktive Kachel")
            return {"id": t.id, "art": t.art, "url": t.url, "current_url": t.current_url,
                    "output": t.output, "slot": self._eff(t)}

    def slot_count_on(self, output=None):
        with self.lock:
            return L.slot_count(self.layouts[self._resolve_output(output)])

    def close_tile(self, tid):
        with self.lock:
            t = self._get_tile(tid)
            if t.win is not None:
                self.comp.close(t.win)
            t.proc.stop(polite=2.0)
            self._remove_tile(t)
            self._bump()
            return {"closed": t.id}

    def focus_tile(self, tid):
        with self.lock:
            t = self._get_tile(tid)
            self._focus(t)
            self._bump()
            return {"focused": t.id}

    def cycle_tab(self, tid):
        with self.lock:
            t = self._get_tile(tid)
            same = [x for x in self._tiles_on(t.output) if self._eff(x) == self._eff(t)]
            nxt = same[(same.index(t) + 1) % len(same)]
            self._focus(nxt)
            self._bump()
            return {"focused": nxt.id}

    def set_layout(self, output, layout):
        with self.lock:
            name = self._resolve_output(output)
            if not L.bekannt(layout):
                raise bad_request("bad_layout", "Layout muss eines von %s sein" % ", ".join(L.namen()))
            self.layouts[name] = layout
            self._apply(name)
            if self.focused_tile in self.tiles:
                self._focus(self.tiles[self.focused_tile])
            self._bump()
            return {"output": name, "layout": layout}

    def layouts_geaendert(self):
        """Ein eigenes Layout wurde angelegt oder geändert: alle Ausgaben neu anordnen."""
        with self.lock:
            if self.shutting_down:
                return
            self._apply_all()
            self._bump()

    def layout_entfernen(self, name):
        """Eigenes Layout löschen; Ausgaben, die es nutzen, wechseln auf "halves". Rückgabe: diese Ausgaben."""
        with self.lock:
            betroffen = sorted(o for o, lay in self.layouts.items() if lay == name)
            for o in betroffen:
                self.layouts[o] = "halves"
            L.entfernen(name)
            if not self.shutting_down:
                self._apply_all()
                self._bump()
            return betroffen

    def move_tile(self, tid, output=None, slot=None, direction=None):
        with self.lock:
            t = self._get_tile(tid)
            old = t.output
            if direction is not None:
                if direction not in DIRECTIONS:
                    raise bad_request("bad_direction", "Richtung muss eines von %s sein" % ", ".join(DIRECTIONS))
                target, tslot = self._neighbour(t, direction)
            else:
                target = self._resolve_output(output if output is not None else t.output)
                lay = self.layouts[target]
                if slot is None:
                    others = [x.slot for x in self._tiles_on(target) if x is not t]
                    tslot = L.next_free_slot(lay, others)
                    if tslot is None:
                        tslot = L.slot_count(lay) - 1
                else:
                    self._check_slot(lay, slot)
                    tslot = slot
            t.output = target
            t.home_output = target
            t.slot = tslot
            t.applied = None
            self._apply(old)
            self._focus(t)
            self._bump()
            return {"id": t.id, "output": target, "slot": self._eff(t)}

    def on_drag_start(self):
        """Alt + linke Taste über einer Kachel: die Ebene fängt den Zeiger bis zum Loslassen."""
        with self.lock:
            if self.ebene is not None and not self.shutting_down:
                self.ebene.fangen()

    def _feld_bei(self, name, x, y):
        o = self._get_output(name)
        felder = L.slot_rects(self.layouts[name], self._area(o), self.gap)
        best, bd = None, None
        for i, r in enumerate(felder):
            dx = max(r.x - x, 0, x - (r.x + r.w - 1))
            dy = max(r.y - y, 0, y - (r.y + r.h - 1))
            if bd is None or dx * dx + dy * dy < bd:
                best, bd = i, dx * dx + dy * dy
        return best

    def drop_tile(self, von_output, vx, vy, nach_output, nx, ny):
        """Ablegen nach Alt+Ziehen (Ausgabe-Koordinaten). Die Kachel unter dem Startpunkt kommt ins
        Feld unter dem Zielpunkt; die dort sichtbare Kachel tauscht den Platz mit ihr."""
        with self.lock:
            src_o = self._get_output(von_output)
            dst_o = self._get_output(nach_output)
            gx, gy = vx + src_o.x, vy + src_o.y
            t = None
            for k in self.tiles.values():
                if k.output == von_output and k.applied and k.applied[1]:
                    x, y, w, h = k.applied[0]
                    if x <= gx < x + w and y <= gy < y + h:
                        t = k
            if t is None:
                return {"moved": False, "grund": "keine Kachel am Startpunkt"}
            ziel = self._feld_bei(nach_output, nx + dst_o.x, ny + dst_o.y)
            alt_out, alt_feld = t.output, self._eff(t)
            if (nach_output, ziel) == (alt_out, alt_feld):
                self._focus(t)
                self._bump()
                return {"moved": False, "grund": "gleiches Feld", "id": t.id}
            u_id = self.active.get(nach_output, {}).get(ziel)
            u = self.tiles.get(u_id) if u_id else None
            if u is not None and u.output == nach_output and self._eff(u) == ziel and u is not t:
                # Tausch: die sichtbare Kachel im Zielfeld geht auf den alten Platz
                u.output = u.home_output = alt_out
                u.slot = alt_feld
                u.applied = None
                self.active.setdefault(alt_out, {})[alt_feld] = u.id
            else:
                u = None
                # alter Platz: nächster Reiter im Feld wird sichtbar (arrange wählt ihn)
                self.active.get(alt_out, {}).pop(alt_feld, None)
            t.output = t.home_output = nach_output
            t.slot = ziel
            t.applied = None
            self._apply(alt_out)
            self._focus(t)
            self._bump()
            log.info("Kachel %s gezogen: %s/%d -> %s/%d%s", t.id, alt_out, alt_feld, nach_output, ziel,
                     (" (Tausch mit %s)" % u.id) if u else "")
            return {"moved": True, "id": t.id, "output": nach_output, "slot": ziel,
                    "getauscht": u.id if u else None}

    def _neighbour(self, t, direction):
        names = self._output_names()
        if direction == "other-output":
            if len(names) < 2:
                return t.output, t.slot
            target = names[(names.index(t.output) + 1) % len(names)]
            lay = self.layouts[target]
            free = L.next_free_slot(lay, [x.slot for x in self._tiles_on(target)])
            return target, free if free is not None else min(self._eff(t), L.slot_count(lay) - 1)
        fields = [(n, s) for n in names for s in range(L.slot_count(self.layouts[n]))]
        i = fields.index((t.output, self._eff(t)))
        return fields[(i + (1 if direction == "next" else -1)) % len(fields)]

    def focus_shell(self, output):
        with self.lock:
            name = self._resolve_output(output)
            s = self.shells.get(name)
            if not s or s.win is None:
                raise ApiError(409, "shell_not_ready", "Shell noch nicht bereit")
            self.comp.focus(s.win)
            return {"output": name}

    # --- Suche ------------------------------------------------------------
    def open_search(self):
        with self.lock:
            v = self.suche
            if v is None or v.win is None:
                raise ApiError(409, "suche_not_ready", "Suche noch nicht bereit")
            rect = self._suche_rect()
            if rect is None:
                raise ApiError(409, "no_output", "keine Ausgabe vorhanden")
            self.comp.show(v.win, rect)
            self.comp.focus(v.win)
            v.offen = True
            self.suche_seq += 1
            self._bump()
            return {"offen": True, "rect": list(rect)}

    def close_search(self):
        with self.lock:
            return {"offen": False, "geschlossen": self._close_suche()}

    def toggle_search(self):
        with self.lock:
            if self.suche is not None and self.suche.offen:
                return self.close_search()
            return self.open_search()

    def wait_search(self, since, timeout=25.0):
        """Long-Poll für die Such-Seite: kehrt zurück, sobald die Suche geöffnet oder geschlossen wurde."""
        deadline = time.monotonic() + timeout
        with self.cond:
            while self.suche_seq <= since:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self.cond.wait(left)
            return {"seq": self.suche_seq, "offen": bool(self.suche and self.suche.offen)}

    def tile_list(self):
        with self.lock:
            return [{"id": t.id, "url": t.current_url, "art": t.art, "aktiv": t.id == self.focused_tile}
                    for t in self.tiles.values()]

    def load_workspace(self, ws):
        """Ersetzt alle Kacheln durch die eines (bereits geprüften) Arbeitsraums.

        Fehlt eine gespeicherte Ausgabe, landen ihre Kacheln als Reiter auf der
        ersten vorhandenen Ausgabe und kehren zurück, sobald sie erscheint.
        """
        with self.lock:
            if not self.outputs:
                raise ApiError(409, "no_output", "keine Ausgabe vorhanden")
            # Eigene Layouts, die der Arbeitsraum mitbringt und die hier fehlen, übernehmen (E5)
            neu = [(n, r) for n, r in ws.get("layouts", {}).items() if not L.bekannt(n)]
            if len(L.eigene()) + len(neu) > L.MAX_EIGENE:
                raise ApiError(409, "too_many_layouts", "zu viele eigene Layouts (höchstens %d)" % L.MAX_EIGENE)
            for n, r in neu:
                L.registrieren(n, r)
            for t in list(self.tiles.values()):
                if t.win is not None:
                    self.comp.close(t.win)
                t.proc.stop(polite=2.0)
                self._remove_tile(t, refocus=False)
            self.focused_tile = None
            names = self._output_names()
            opened = 0
            for o in ws["outputs"]:
                self.layouts[o["name"]] = o["layout"]
                target = o["name"] if o["name"] in names else names[0]
                for t in o["tiles"]:
                    art = t.get("art")
                    if art in SYSTEM_ARTEN and self._system_url(art) is not None:
                        tile = Tile(self._new_id(), SYSTEM_ARTEN[art], target, t["slot"])
                        tile.art = art
                    elif art is not None:
                        continue  # ohne passende System-Seite (Tests): weglassen
                    else:
                        tile = Tile(self._new_id(), t["url"], target, t["slot"])
                    tile.home_output = o["name"]
                    self.tiles[tile.id] = tile
                    self._start_tile(tile)
                    opened += 1
            first = next(iter(self.tiles.values()), None)
            if first is not None:
                self._focus(first)
            self._apply_all()
            self._bump()
        if neu and self.eigene_layouts is not None:
            self.eigene_layouts.schreiben()
        return {"loaded": True, "tiles": opened}

    def shutdown(self):
        with self.lock:
            self.shutting_down = True
            for t in self.tiles.values():
                t.proc.stop()
            for s in self.shells.values():
                if s.proc:
                    s.proc.stop()
            if self.suche is not None and self.suche.proc:
                self.suche.proc.stop()
            self._bump()
