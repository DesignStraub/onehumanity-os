"""Startpunkt: python3 -m onehumanity_os

Umgebung:
  ONEHUMANITY_RUNTIME_DIR   Laufzeitverzeichnis (tmpfs); sonst XDG_RUNTIME_DIR
  ONEHUMANITY_API_PORT      TCP-Port der Shell-API auf 127.0.0.1 (Standard 7777)
  ONEHUMANITY_HEADLESS      1 = Sway ohne Bildschirm (Tests)
  ONEHUMANITY_SHELL_DIR     Verzeichnis mit index.html, shell.js, shell.css
  ONEHUMANITY_STATE_DIR     Zustandsverzeichnis (~/.local/state/onehumanity-os)
  ONEHUMANITY_OLD_STATE_DIR altes Arbeitsraum-Verzeichnis, wird einmalig migriert
  ONEHUMANITY_CTL           Pfad zu onectl (für Tastenkürzel)
  ONEHUMANITY_LAYOUT        Standard-Layout neuer Ausgaben (Standard halves)
"""
from __future__ import annotations

import logging
import os
import secrets
import signal
import sys
import threading
from urllib.parse import quote

from . import layout as L
from .compositor_sway import SwayCompositor
from .core import Core
from .state import ensure_dir, migrate
from .server import Api, TcpServer, UnixServer
from .tiles import WebviewProcess

log = logging.getLogger("onehumanity_os")


def bindings():
    out = []
    for i, name in enumerate(L.LAYOUT_NAMES, 1):
        for mod in ("Mod4", "Ctrl+Alt"):
            out.append(("%s+%d" % (mod, i), ["layout", name]))
    for mod in ("Mod4", "Ctrl+Alt"):
        out += [
            ("%s+Right" % mod, ["move", "next"]),
            ("%s+Left" % mod, ["move", "prev"]),
            ("%s+Shift+Right" % mod, ["move", "other-output"]),
            ("%s+Shift+Left" % mod, ["move", "other-output"]),
            ("%s+Tab" % mod, ["tab"]),
            ("%s+q" % mod, ["close"]),
            ("%s+Return" % mod, ["shell"]),
        ]
    return out


def main():
    logging.basicConfig(level=logging.INFO, format="%(name)s %(levelname)s: %(message)s", stream=sys.stderr)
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
    ctl = os.environ.get("ONEHUMANITY_CTL", "/usr/local/bin/onectl")
    headless = os.environ.get("ONEHUMANITY_HEADLESS") == "1"
    profiles = os.path.join(rt, "profiles")
    os.makedirs(profiles, mode=0o700, exist_ok=True)

    # Token je Sitzung: 256 Bit aus dem Betriebssystem-Zufall.
    token = secrets.token_urlsafe(32)

    comp = SwayCompositor(rt, bindings(), ctl, headless=headless, log_path=os.path.join(rt, "sway.log"))
    comp.start()
    log.info("Sway läuft (Wayland: %s)", comp.wayland_display)

    def make_process(key, url, bg, on_exit):
        return WebviewProcess(key, url, os.path.join(profiles, key), comp.client_env(), bg=bg, on_exit=on_exit)

    def shell_url(output):
        # Token im URL-Fragment: wird nie an einen Server gesendet und taucht in keinem Log auf.
        return "http://127.0.0.1:%d/#token=%s&output=%s" % (port, token, quote(output, safe=""))

    core = Core(comp, make_process, port, shell_url, default_layout=os.environ.get("ONEHUMANITY_LAYOUT", "halves"))

    from .workspace import Workspaces  # M6

    api = Api(core, Workspaces(core, ws_dir))
    tcp = TcpServer(port, token, api, shell_dir)
    unix = UnixServer(os.path.join(rt, "onehumanity-os.sock"), api)
    for srv in (tcp, unix):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    log.info("API: http://127.0.0.1:%d und %s", port, os.path.join(rt, "onehumanity-os.sock"))

    threading.Thread(target=comp.run_events, args=(core,), daemon=True).start()
    core.sync_outputs()

    def _term(_sig, _frm):
        comp.stop()

    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGINT, _term)
    code = comp.wait()
    log.info("Sway beendet (Code %s)", code)
    core.shutdown()
    tcp.shutdown()
    unix.shutdown()
    return 0 if code == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
