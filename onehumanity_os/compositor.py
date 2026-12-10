"""Schnittstelle zum Compositor.

Der Rest des Daemons kennt nur diese Schnittstelle. Heute implementiert sie
compositor_sway.SwayCompositor; später ersetzt sie ein eigener wlroots-Compositor.
"""
from __future__ import annotations

import contextlib
from collections import namedtuple

# Ausgabe in Layout-Koordinaten (Pixel). focused: hat den Tastaturfokus.
Output = namedtuple("Output", "name x y w h focused")


class EventHandler:
    """Wird vom Compositor aus seinem Ereignis-Thread aufgerufen."""

    def on_window_new(self, win, pid):
        pass

    def on_window_close(self, win):
        pass

    def on_window_focus(self, win):
        pass

    def on_outputs_changed(self):
        pass

    def on_drag_start(self):
        """Alt + linke Maustaste über dem Raster (Beginn des Ziehens)."""
        pass

    def on_shortcut(self, args):
        """Ein Tastenkürzel wurde gedrückt: args wie in der Liste der Kürzel, z. B. ["befehl", "seite.weiter"]."""
        pass

    def on_shutdown(self):
        pass


class Compositor:
    """Tastenkürzel bekommt der Compositor beim Erzeugen als Liste
    (Tasten, [Argumente wie für onectl]). Drückt man eines, meldet er es
    dem EventHandler (on_shortcut), ohne einen Prozess zu starten."""

    def start(self):
        """Startet den Compositor und wartet, bis er bereit ist."""
        raise NotImplementedError

    def wait(self, timeout=None):
        """Blockiert, bis der Compositor beendet ist (mit timeout höchstens so viele Sekunden).
        Rückgabe: Exit-Code; None, wenn er nach timeout noch läuft."""
        raise NotImplementedError

    def stop(self):
        raise NotImplementedError

    def rebase_pointer(self):
        """Zeiger-Ziel neu bestimmen (nachdem die Ebene ihre Eingabe-Region geändert hat)."""
        pass

    def set_appearance(self, bg, akzent):
        """Hintergrund hinter den Kacheln und Farbe des Fokusrahmens (#rrggbb, geprüft)."""
        pass

    def set_keyboard(self, layout):
        """Tastaturbelegung (xkb-Name aus einer festen Liste, geprüft)."""
        pass

    def bildschirme_an(self, an):
        """Alle Ausgaben ein- oder ausschalten (Leerlauf, S0); die Anordnung bleibt."""
        pass

    def running(self):
        """Läuft der Compositor noch?"""
        return True

    def client_env(self):
        """Umgebungsvariablen, mit denen Clients (Webviews) sich verbinden."""
        raise NotImplementedError

    def outputs(self):
        """Aktive Ausgaben als Liste von Output, links nach rechts sortiert."""
        raise NotImplementedError

    def inhalt(self, rect, frame=False):
        """(Breite, Höhe) des Fensterinhalts, wenn show(win, rect, frame) ein Fenster zeigt. So groß beginnt eine
        Kachel (Startgröße): Passt ihr erstes Bild schon, muss der Compositor beim Zeigen nicht darauf warten."""
        return (max(1, int(rect[2])), max(1, int(rect[3])))

    def modi(self):
        """{Name: (Breite, Höhe)} der aktiven Ausgaben in echten Pixeln (Modus vor der Skalierung).
        Leer = kann der Compositor nicht (dann keine Automatik der Größe)."""
        return {}

    def set_scale(self, name, faktor):
        """Skalierung einer Ausgabe (Faktor aus anzeige.STUFEN). Danach meldet outputs() logische Pixel."""
        pass

    def windows(self):
        """{win: pid} aller Client-Fenster."""
        raise NotImplementedError

    def geometrien(self):
        """{win: (x, y, w, h)} wo die Fenster gerade wirklich liegen, None für versteckte. Für die Nachkontrolle
        des Daemons (Core.nachpruefen). None = kann der Compositor nicht (dann keine Nachkontrolle)."""
        return None

    def show(self, win, rect, frame=False, unsichtbar=False):
        """Fenster sichtbar exakt auf rect (x, y, w, h) legen. frame: schmaler Rahmen (Kacheln; aktiv = Akzentfarbe).
        unsichtbar: dort liegen, für den Compositor sichtbar (es zeichnet weiter), aber nicht zu sehen (Deckkraft 0;
        Vorschlag 10). Ohne: Deckkraft wieder 1."""
        raise NotImplementedError

    def hide(self, win):
        """Fenster unsichtbar machen (Kachel auf einem anderen Desktop). Nicht minimieren."""
        raise NotImplementedError

    def gemeinsam(self):
        """Kontext für ein ganzes Umlegen: show() und hide() darin wendet der Compositor gemeinsam in einem Schritt an,
        am Ende des Blocks (ohne Zwischenstände). Ohne diese Fähigkeit wirken sie sofort, wie sonst."""
        return contextlib.nullcontext()

    def focus(self, win):
        raise NotImplementedError

    def kein_fokus(self, pid):
        """Fenster des Prozesses pid bekommen beim Erscheinen keinen Fokus (Hinweis „Was ist neu?“). Vor dem ersten
        Fenster aufrufen. Kann der Compositor das nicht: NotImplementedError (dann gibt es keinen Hinweis)."""
        raise NotImplementedError

    def close(self, win):
        """Fenster höflich schließen lassen."""
        raise NotImplementedError

    def run_events(self, handler):
        """Blockiert und ruft handler-Methoden für Ereignisse auf."""
        raise NotImplementedError
