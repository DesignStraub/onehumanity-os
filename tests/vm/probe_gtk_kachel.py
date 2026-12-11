#!/usr/bin/env python3
"""Probe (PLAN.md 3v, 11.12.): eine Kachel mit WebKitGTK 6.0 statt cog. Nur für die Probe in der Test-VM, nicht im
Produkt; braucht python3-gi, gir1.2-webkit-6.0 und für --leiste gir1.2-gtk4layershell-1.0 mit libgtk4-layer-shell0
(LD_PRELOAD, siehe probe_webkitgtk.py). probe_webkitgtk.py startet es als one in einer eigenen Sway-Instanz.

Aufruf: probe_gtk_kachel.py URL [--app-id ID] [--profil ORDNER] [--upload-datei PFAD] [--sandbox-pfad ORDNER]
        [--download-ordner ORDNER] [--leiste HOEHE] [--kopf]

Wie eine Kachel heute: eigener Prozess, eigener WebContext mit eigenem Netzwerk-Prozess, Profil im übergebenen Ordner,
keine Berechtigungen (Kamera, Mikrofon, Standort, Benachrichtigungen: immer abgelehnt). Die Sandbox der
Web-Prozesse lässt sich in WebKitGTK 6.0 nicht abschalten.
- Dateiauswahl: antwortet mit --upload-datei (sonst Abbruch); --sandbox-pfad gibt einen Ordner nur lesend frei.
- Downloads: nur, wenn ein Klick oder eine Taste des Nutzers sie ausgelöst hat (NavigationAction.is_user_gesture),
  dann nach --download-ordner; sonst abgebrochen.
- --leiste HOEHE: Fenster als Ebene am unteren Rand (gtk4-layer-shell), mit exklusiver Zone.
- --kopf: Kopfleiste aus GTK-Knöpfen (←, →, ↻, Domain, ×) über der Seite; erscheint, wenn der Zeiger 180 ms am
  oberen Rand ruht, und geht 450 ms nach dem Verlassen (wie Patch 0018). --kopf=immer: immer sichtbar (für Bilder).
Meldet auf stderr Zeilen „GTK <s seit Start> <Ereignis> …“.
"""
import os
import sys
import time
from urllib.parse import urlsplit

T0 = time.monotonic()


def log(*teile):
    sys.stderr.write("GTK %.3f %s\n" % (time.monotonic() - T0, " ".join(str(t) for t in teile)))
    sys.stderr.flush()


def argumente(argv):
    a = {"url": None, "app_id": "org.onehumanity.probe", "profil": None, "upload": None, "sandbox": None,
         "download": None, "leiste": 0, "kopf": ""}
    namen = {"--app-id": "app_id", "--profil": "profil", "--upload-datei": "upload", "--sandbox-pfad": "sandbox",
             "--download-ordner": "download", "--leiste": "leiste"}
    i = 0
    while i < len(argv):
        x = argv[i]
        if x in namen:
            a[namen[x]] = argv[i + 1]
            i += 2
            continue
        if x.startswith("--kopf"):
            a["kopf"] = x.partition("=")[2] or "zeigen"
        else:
            a["url"] = x
        i += 1
    a["leiste"] = int(a["leiste"])
    return a


A = argumente(sys.argv[1:])

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("WebKit", "6.0")
if A["leiste"]:
    gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import GLib, Gio, Gtk, WebKit  # noqa: E402

log("importiert")
# Ohne Session-Bus setzt GTK die app_id des Fensters aus dem Programmnamen (sonst „probe_gtk_kachel.py“).
GLib.set_prgname(A["app_id"])
GESTEN = {}          # URI -> Klick/Taste des Nutzers (aus der letzten Navigation dorthin)
LETZTE = {"geste": False}


def kontext():
    ctx = WebKit.WebContext()
    if A["sandbox"]:
        ctx.add_path_to_sandbox(A["sandbox"], True)
        log("sandbox-pfad", A["sandbox"])
    return ctx


def sitzung():
    if A["profil"]:
        s = WebKit.NetworkSession.new(os.path.join(A["profil"], "data"), os.path.join(A["profil"], "cache"))
    else:
        s = WebKit.NetworkSession.new_ephemeral()
    s.connect("download-started", download_gestartet)
    return s


def download_gestartet(_s, dl):
    uri = dl.get_request().get_uri()
    geste = GESTEN.get(uri, LETZTE["geste"])
    log("download gestartet", "geste=%s" % geste, uri[:80])
    if not geste or not A["download"]:
        dl.cancel()
        log("download abgelehnt", "ohne Klick" if not geste else "ohne Ordner")
        return

    def ziel(d, vorschlag):
        name = os.path.basename(vorschlag or "") or "download"
        pfad = os.path.join(A["download"], name)
        d.set_destination(pfad)
        log("download ziel", pfad)
        return True

    dl.connect("decide-destination", ziel)
    dl.connect("finished", lambda d: log("download fertig", d.get_destination()))
    dl.connect("failed", lambda d, e: log("download fehler", e.message))


def politik(_v, entscheidung, typ):
    if typ in (WebKit.PolicyDecisionType.NAVIGATION_ACTION, WebKit.PolicyDecisionType.NEW_WINDOW_ACTION):
        aktion = entscheidung.get_navigation_action()
        uri = aktion.get_request().get_uri()
        geste = bool(aktion.is_user_gesture())
        GESTEN[uri] = geste
        LETZTE["geste"] = geste
        log("navigation", "geste=%s" % geste, "neu" if typ == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION else "",
            uri[:80])
        if typ == WebKit.PolicyDecisionType.NEW_WINDOW_ACTION:
            entscheidung.ignore()      # wie cog heute: keine zweiten Fenster
            return True
    elif typ == WebKit.PolicyDecisionType.RESPONSE:
        if not entscheidung.is_mime_type_supported():
            log("antwort nicht darstellbar", "-> download")
            entscheidung.download()
            return True
    return False


def berechtigung(_v, anfrage):
    log("berechtigung abgelehnt", type(anfrage).__name__)
    anfrage.deny()
    return True


def dateiauswahl(_v, anfrage):
    typen = ",".join(anfrage.get_mime_types() or [])
    log("dateiauswahl", "mehrfach=%s" % anfrage.get_select_multiple(), "typen=%s" % typen)
    if A["upload"]:
        anfrage.select_files([A["upload"]])
        log("dateiauswahl gewaehlt", A["upload"])
    else:
        anfrage.cancel()
        log("dateiauswahl abgebrochen")
    return True


def kopfleiste(view, fenster):
    """Kopfleiste aus GTK-Knöpfen über der Seite (Overlay), wie Patch 0018, aber ohne eigenen Zeichen-Code."""
    leiste = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
    leiste.add_css_class("kopf")
    knoepfe = []
    for text, tun in (("←", view.go_back), ("→", view.go_forward), ("↻", view.reload)):
        k = Gtk.Button(label=text)
        k.connect("clicked", lambda _k, f=tun: f())
        leiste.append(k)
        knoepfe.append(k)
    domain = Gtk.Label(label="", hexpand=True)
    leiste.append(domain)
    zu = Gtk.Button(label="×")
    zu.connect("clicked", lambda _k: fenster.close())
    leiste.append(zu)

    def adresse(*_):
        uri = view.get_uri() or ""
        host = urlsplit(uri).hostname or ""
        domain.set_label(host + (" · unverschlüsselt" if uri.startswith("http:") else ""))
        knoepfe[0].set_sensitive(view.can_go_back())
        knoepfe[1].set_sensitive(view.can_go_forward())

    view.connect("notify::uri", adresse)
    view.connect("load-changed", adresse)
    css = Gtk.CssProvider()
    css.load_from_string(".kopf { background: rgba(28,28,30,0.92); color: #fff; padding: 2px 6px; min-height: 28px; }"
                         " .kopf button { min-height: 24px; min-width: 28px; padding: 0 6px; }")
    Gtk.StyleContext.add_provider_for_display(fenster.get_display(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    zeiger = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, transition_duration=120,
                          valign=Gtk.Align.START)
    zeiger.set_child(leiste)
    if A["kopf"] == "immer":
        zeiger.set_reveal_child(True)
    else:
        uhr = {"an": None, "aus": None}

        def setzen(an):
            zeiger.set_reveal_child(an)
            log("kopfleiste", "an" if an else "aus")
            uhr["an" if an else "aus"] = None
            return False

        def bewegt(_c, _x, y):
            oben = y < 6 or (zeiger.get_reveal_child() and y < 34)
            if oben and not zeiger.get_reveal_child() and uhr["an"] is None:
                uhr["an"] = GLib.timeout_add(180, setzen, True)
            if not oben and uhr["an"] is not None:
                GLib.source_remove(uhr["an"])
                uhr["an"] = None
            if not oben and zeiger.get_reveal_child() and uhr["aus"] is None:
                uhr["aus"] = GLib.timeout_add(450, setzen, False)
            if oben and uhr["aus"] is not None:
                GLib.source_remove(uhr["aus"])
                uhr["aus"] = None

        bewegung = Gtk.EventControllerMotion()
        bewegung.connect("motion", bewegt)
        fenster.add_controller(bewegung)
    return zeiger


def aktivieren(app):
    fenster = Gtk.ApplicationWindow(application=app)
    fenster.set_decorated(False)        # keine Titelleiste von GTK: Sway legt die Kachel, die Kopfleiste ist eigen
    if A["leiste"]:
        from gi.repository import Gtk4LayerShell as LS
        log("layer-shell", "unterstützt=%s" % LS.is_supported())
        LS.init_for_window(fenster)
        LS.set_layer(fenster, LS.Layer.TOP)
        for kante in (LS.Edge.BOTTOM, LS.Edge.LEFT, LS.Edge.RIGHT):
            LS.set_anchor(fenster, kante, True)
        LS.set_exclusive_zone(fenster, A["leiste"])
        LS.set_keyboard_mode(fenster, LS.KeyboardMode.ON_DEMAND)
        fenster.set_default_size(-1, A["leiste"])
    view = WebKit.WebView(web_context=kontext(), network_session=sitzung())
    view.connect("permission-request", berechtigung)
    view.connect("run-file-chooser", dateiauswahl)
    view.connect("decide-policy", politik)
    view.connect("notify::title", lambda v, _p: (fenster.set_title(v.get_title() or ""), log("titel", v.get_title())))
    view.connect("load-changed", lambda _v, e: log("laden", e.value_nick))
    view.connect("web-process-terminated", lambda _v, g: log("webprozess beendet", g.value_nick))
    if A["kopf"]:
        overlay = Gtk.Overlay()
        overlay.set_child(view)
        overlay.add_overlay(kopfleiste(view, fenster))
        fenster.set_child(overlay)
    else:
        fenster.set_child(view)
    view.load_uri(A["url"])
    fenster.present()
    GLib.idle_add(lambda: log("fenster da", "renderer=%s" % type(fenster.get_renderer()).__name__,
                              "beschleunigung=%s" % view.get_settings().get_hardware_acceleration_policy().value_nick)
                  and False)


app = Gtk.Application(application_id=A["app_id"], flags=Gio.ApplicationFlags.NON_UNIQUE)
app.connect("activate", aktivieren)
log("start", A["url"])
sys.exit(app.run([sys.argv[0]]))
