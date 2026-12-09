"""Portale für Desktop-Programme (3i S3): eigener Session-Bus, Dateidialog, Dokument-Portal.

Ein Programm (Flatpak) sieht keine Dateien von one. Will es eine öffnen oder speichern, fragt es über den Session-Bus
das Portal; das zeigt den Dateidialog (xdg-desktop-portal-gtk), und nur die gewählte Datei erscheint im Programm
(über das Dokument-Portal unter /run/user/<uid>/doc). Hier stehen nur Konstanten und reine Funktionen; der
Programm-Dienst (root) schreibt die Konfiguration nach ORDNER und startet die beiden Einheiten mit systemd-run, der
Daemon erkennt die Fenster des Dialogs (ist_dialog) und zeigt sie im Teilbereich ihrer Kachel.

- EINHEIT_BUS (onehumanity-os-portale.service): dbus-daemon mit eigener Konfiguration (bus.conf). Er kennt nur drei
  Dienste (Portal, Portal-GTK, Rechte-Speicher) und startet sie bei Bedarf in seiner Einheit. Schutz enger als die
  Sitzung: von /home nur ~/Dateien, kein Netz, keine Geräte, keine Fähigkeiten; die Laufzeit-Ordner von Sitzung,
  Programm- und Einstellungs-Dienst sind unsichtbar (beide Dienste vertrauen der UID one), von
  /var/lib/onehumanity-os nur ORDNER (lesend). Den Wayland-Socket der Sitzung bekommt sie einzeln. Der Dialog kann
  einem Programm also nur Dateien aus ~/Dateien geben.
- EINHEIT_DOK (onehumanity-os-dokumente.service): xdg-document-portal. Es hängt sich per FUSE unter
  /run/user/<uid>/doc ein. Dafür braucht fusermount3 (setuid root) CAP_SYS_ADMIN und CAP_DAC_READ_SEARCH, also kein
  NoNewPrivileges und keinen eigenen Mount-Namespace (sonst sähe niemand den Mount). Beim Stoppen hängt es aus.
- Beide enden mit der Sitzung (BindsTo); den Ordner /run/user/<uid> legt systemd für die Bus-Einheit an. Portale und
  Programme brauchen dasselbe XDG_RUNTIME_DIR: Das Portal sucht dort die Instanz des Programms
  (.flatpak/<instanz>/bwrapinfo.json) und meldet Pfade unter seinem eigenen Dokument-Mount (Versuch 5, 9.12.).
- Nur der Dateidialog: portals.conf mit default=none (ohne eigene Datei böte das Portal 18 Schnittstellen, darunter
  Kamera, Standort und Drucken).
- Deutsch: Das Gerät hat nur C.UTF-8, dort übersetzt glibc nicht. Der Programm-Dienst erzeugt einmal eine eigene
  Locale (localedef, Quellen aus dem Paket locales, das mit cloud-init im Image ist) in ORDNER/locale; fehlt sie,
  bleibt der Dialog englisch.
"""
from __future__ import annotations

import os
import re

EINHEIT_BUS = "onehumanity-os-portale.service"
EINHEIT_DOK = "onehumanity-os-dokumente.service"
SITZUNGEN = ("onehumanity-os-session.service", "onehumanity-os-headless.service")
ORDNER = "/var/lib/onehumanity-os/programme/portale"   # root 0755; der Programm-Dienst schreibt ihn bei jedem Start
LAUFZEIT = "/run/onehumanity-os-portale"               # RuntimeDirectory der Bus-Einheit (one 0700): Bus, Daten
BUS_PFAD = LAUFZEIT + "/bus"
BUS = "unix:path=" + BUS_PFAD
SITZUNG_LAUFZEIT = "/run/onehumanity-os"               # XDG_RUNTIME_DIR der Sitzung, dort liegt Sways Socket
UNSICHTBAR = (SITZUNG_LAUFZEIT, "/run/onehumanity-os-programme", "/run/onehumanity-os-einstellungen")
ZUSTAND_WURZEL = "/var/lib/onehumanity-os"
DATEIEN = "/home/one/Dateien"
EINGANG = DATEIEN + "/Eingang"
LOCALE = "de_DE.UTF-8"
DIENSTE = (("org.freedesktop.portal.Desktop", "/usr/libexec/xdg-desktop-portal"),
           ("org.freedesktop.impl.portal.PermissionStore", "/usr/libexec/xdg-permission-store"),
           ("org.freedesktop.impl.portal.desktop.gtk", "/usr/libexec/xdg-desktop-portal-gtk"))
DBUS_DAEMON = "/usr/bin/dbus-daemon"
DOK_PORTAL = "/usr/libexec/xdg-document-portal"
FUSERMOUNT = "/usr/bin/fusermount3"
SYSTEMD_RUN = "/usr/bin/systemd-run"
SYSTEMCTL = "/usr/bin/systemctl"
LOCALEDEF = "/usr/bin/localedef"
SPEICHER_BUS = "256M"        # gemessen 18 MB, Spitze 29 MB (Dialog offen)
SPEICHER_DOK = "128M"        # gemessen 8,5 MB
_WAYLAND = re.compile(r"wayland-[0-9]{1,4}\Z")


def laufzeit_ordner(uid):
    """XDG_RUNTIME_DIR der Portale und (ab S4) der Programme."""
    return "/run/user/%d" % uid


def dok_pfad(uid):
    """Mount des Dokument-Portals; so sieht ihn auch die Sandbox eines Programms."""
    return laufzeit_ordner(uid) + "/doc"


def gueltiger_wayland_name(name):
    """Name des Wayland-Sockets der Sitzung, wie Sway ihn wählt (wayland-1); nie ein Pfad."""
    return isinstance(name, str) and _WAYLAND.match(name) is not None


def bus_conf(ordner=ORDNER):
    """Konfiguration des Busses: nur der Socket in LAUFZEIT, nur die eigenen Dienste (keine Standard-Ordner), Anmeldung
    nur per UID (EXTERNAL; verbinden darf nur der Nutzer des Busses). Richtlinie wie der Session-Bus von Debian."""
    return ("<!DOCTYPE busconfig PUBLIC \"-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN\"\n"
            " \"http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd\">\n"
            "<busconfig>\n"
            "  <type>session</type>\n"
            "  <keep_umask/>\n"
            "  <listen>unix:path=%s</listen>\n"
            "  <auth>EXTERNAL</auth>\n"
            "  <servicedir>%s/dienste</servicedir>\n"
            "  <policy context=\"default\">\n"
            "    <allow send_destination=\"*\" eavesdrop=\"true\"/>\n"
            "    <allow eavesdrop=\"true\"/>\n"
            "    <allow own=\"*\"/>\n"
            "  </policy>\n"
            "</busconfig>\n") % (BUS_PFAD, ordner)


def dateien(ordner=ORDNER):
    """Alle Dateien der Konfiguration: relativer Pfad -> Text. konfig/ ist XDG_CONFIG_HOME der Bus-Einheit und dort nur
    lesbar: Der Dialog merkt sich nichts (keine zuletzt benutzten Dateien, keine neuen Lesezeichen). "wayland" ist leer:
    das Ziel, auf das systemd den Wayland-Socket der Sitzung legt."""
    d = {"bus.conf": bus_conf(ordner), "wayland": ""}
    for name, exe in DIENSTE:
        d["dienste/%s.service" % name] = "[D-BUS Service]\nName=%s\nExec=%s\n" % (name, exe)
    d["konfig/xdg-desktop-portal/onehumanity-portals.conf"] = (
        "[preferred]\ndefault=none\norg.freedesktop.impl.portal.FileChooser=gtk\n")
    d["konfig/gtk-3.0/settings.ini"] = "[Settings]\ngtk-recent-files-enabled=false\n"
    d["konfig/gtk-3.0/bookmarks"] = "file://%s Eingang\n" % EINGANG
    # GSettings ohne dconf (GSETTINGS_BACKEND=keyfile): Start im Arbeitsordner (~/Dateien) statt "Zuletzt verwendet"
    d["konfig/glib-2.0/settings/keyfile"] = (
        "[org/gtk/settings/file-chooser]\nstartup-mode='cwd'\nsort-directories-first=true\n\n"
        "[org/gnome/desktop/privacy]\nremember-recent-files=false\n")
    return d


def locale_ordner(ordner=ORDNER):
    return os.path.join(ordner, "locale")


def locale_befehl(ordner=ORDNER):
    """localedef schreibt die Locale in einen Ordner (Pfad mit "/"), nicht nach /usr/lib/locale."""
    return [LOCALEDEF, "-i", "de_DE", "-f", "UTF-8", os.path.join(locale_ordner(ordner), LOCALE)]


def locale_dateien(ordner=ORDNER):
    """Dateien, an denen man eine fertige Locale erkennt (localedef schreibt LC_MESSAGES zuletzt)."""
    basis = os.path.join(locale_ordner(ordner), LOCALE)
    return (os.path.join(basis, "LC_CTYPE"), os.path.join(basis, "LC_MESSAGES", "SYS_LC_MESSAGES"))


def umgebung(uid, ordner=ORDNER, deutsch=True):
    """Umgebung der Bus-Einheit; Bus und Portale geben sie an die Dienste weiter, die sie starten."""
    env = {
        "XDG_RUNTIME_DIR": laufzeit_ordner(uid),
        "DBUS_SESSION_BUS_ADDRESS": BUS,
        "WAYLAND_DISPLAY": os.path.join(ordner, "wayland"),
        "XDG_CONFIG_HOME": os.path.join(ordner, "konfig"),
        "XDG_CONFIG_DIRS": os.path.join(ordner, "konfig"),
        "XDG_DATA_HOME": LAUFZEIT + "/daten",
        "XDG_CACHE_HOME": LAUFZEIT + "/cache",
        "HOME": DATEIEN,                     # "Persönlicher Ordner" im Dialog = ~/Dateien
        "XDG_CURRENT_DESKTOP": "onehumanity",
        "XDG_SESSION_TYPE": "wayland",
        "GSETTINGS_BACKEND": "keyfile",
        "GDK_BACKEND": "wayland",
        "GTK_A11Y": "none",
        "NO_AT_BRIDGE": "1",
        "LANG": "C.UTF-8",
    }
    if deutsch:
        env.update({"LANG": LOCALE, "LOCPATH": locale_ordner(ordner)})
    return env


def _systemd_run(einheit, props, env, befehl, arbeitsordner=None):
    args = [SYSTEMD_RUN, "--unit=" + einheit, "--collect", "--quiet", "--uid=one", "--gid=one"]
    if arbeitsordner:
        args.append("--working-directory=" + arbeitsordner)
    for p in props:
        args += ["-p", p]
    args += ["--setenv=%s=%s" % (k, env[k]) for k in sorted(env)]
    return args + ["--"] + list(befehl)


def bus_befehl(uid, sitzung, wayland, ordner=ORDNER, deutsch=True):
    """systemd-run für den Bus. sitzung: Einheit der laufenden Sitzung (SITZUNGEN); wayland: Name ihres Sockets.
    Type=notify: dbus-daemon meldet sich bereit, sobald er hört (wie dbus.service von Debian); systemd-run kehrt erst
    dann zurück."""
    if sitzung not in SITZUNGEN or not gueltiger_wayland_name(wayland):
        raise ValueError("sitzung oder wayland ungültig")
    lz = laufzeit_ordner(uid)
    props = [
        "Description=One Humanity OS Portale (Session-Bus und Dateidialog der Desktop-Programme)",
        "Type=notify", "NotifyAccess=main", "TimeoutStartSec=15",
        "RuntimeDirectory=%s user/%d" % (LAUFZEIT[len("/run/"):], uid), "RuntimeDirectoryMode=0700",
        "NoNewPrivileges=yes", "CapabilityBoundingSet=",
        "ProtectSystem=strict", "ProtectHome=tmpfs",
        "BindPaths=%s %s" % (DATEIEN, lz),               # ProtectHome=tmpfs verdeckt auch /run/user
        "TemporaryFileSystem=%s:ro" % ZUSTAND_WURZEL,
        "BindReadOnlyPaths=%s %s/%s:%s/wayland" % (ordner, SITZUNG_LAUFZEIT, wayland, ordner),
        "InaccessiblePaths=" + " ".join("-" + p for p in UNSICHTBAR),
        "PrivateTmp=yes", "PrivateDevices=yes", "PrivateNetwork=yes",
        "ProtectKernelTunables=yes", "ProtectKernelModules=yes", "ProtectKernelLogs=yes", "ProtectControlGroups=yes",
        "ProtectClock=yes", "ProtectHostname=yes",
        "RestrictAddressFamilies=AF_UNIX", "RestrictNamespaces=yes", "LockPersonality=yes", "RestrictRealtime=yes",
        "RestrictSUIDSGID=yes", "SystemCallArchitectures=native", "UMask=0077", "MemoryMax=" + SPEICHER_BUS,
        "BindsTo=" + sitzung, "After=" + sitzung,
    ]
    return _systemd_run(EINHEIT_BUS, props, umgebung(uid, ordner, deutsch),
                        [DBUS_DAEMON, "--nofork", "--nopidfile", "--config-file=" + os.path.join(ordner, "bus.conf")],
                        arbeitsordner=DATEIEN)


def dok_befehl(uid):
    """systemd-run für das Dokument-Portal (an den Bus gebunden). Ohne Namespace-Schalter und ohne weitere
    seccomp-Schalter (Versuch 1/2: so hängt fusermount3 ein; NoNewPrivileges verhindert es)."""
    lz = laufzeit_ordner(uid)
    props = [
        "Description=One Humanity OS Dokument-Portal (Dateien aus dem Dialog für Desktop-Programme)",
        "Type=exec",
        "CapabilityBoundingSet=CAP_SYS_ADMIN CAP_DAC_READ_SEARCH",
        "RestrictAddressFamilies=AF_UNIX", "MemoryMax=" + SPEICHER_DOK,
        "ExecStopPost=-%s -u -z %s" % (FUSERMOUNT, dok_pfad(uid)),
        "BindsTo=" + EINHEIT_BUS, "After=" + EINHEIT_BUS,
    ]
    env = {"XDG_RUNTIME_DIR": lz, "DBUS_SESSION_BUS_ADDRESS": BUS, "LANG": "C.UTF-8"}
    return _systemd_run(EINHEIT_DOK, props, env, [DOK_PORTAL])


def stopp_befehl():
    return [SYSTEMCTL, "stop", EINHEIT_DOK, EINHEIT_BUS]


def aktiv_befehl(einheiten):
    return [SYSTEMCTL, "is-active"] + list(einheiten)


def aktiv(ausgabe, einheiten):
    """Ausgabe von systemctl is-active (eine Zeile je Einheit) -> {Einheit: aktiv?}."""
    zeilen = (ausgabe or "").splitlines()
    return {e: i < len(zeilen) and zeilen[i].strip() == "active" for i, e in enumerate(einheiten)}


def eingehaengt(mountinfo, pfad):
    """Ist unter pfad ein FUSE-Dateisystem eingehängt? mountinfo: Text von /proc/1/mountinfo (der Mount-Namespace des
    Systems; der Programm-Dienst hat einen eigenen)."""
    for zeile in (mountinfo or "").splitlines():
        teile = zeile.split(" - ", 1)
        vorn = teile[0].split()
        if len(teile) == 2 and len(vorn) >= 5 and vorn[4] == pfad and teile[1].split(" ", 1)[0].startswith("fuse"):
            return True
    return False


def ist_dialog_cgroup(text):
    """Inhalt von /proc/<pid>/cgroup -> liegt der Prozess in der Bus-Einheit? Dort laufen nur der Bus und die Dienste,
    die er startet; ein Fenster kommt nur vom Dateidialog."""
    return any(z.strip() == "0::/system.slice/" + EINHEIT_BUS for z in (text or "").splitlines())


def ist_dialog(pid, proc="/proc"):
    """Gehört das Fenster des Prozesses pid zum Dateidialog? Fehler (Prozess schon weg): nein."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        with open(os.path.join(proc, str(pid), "cgroup"), encoding="utf-8") as f:
            return ist_dialog_cgroup(f.read(4096))
    except (OSError, UnicodeDecodeError):
        return False
