"""3i S1, S2, S3: Programm-Dienst (root) – Einschalten, Ausschalten, Kennungen, globale Sperren, Flathub fest im Code;
Programme installieren, entfernen, Netz und Rechte je Programm (S2); Portale für die Sitzung (S3).

Die Ausgaben von dpkg-query, apt-get -s und overrides/global hier sind die aus der Test-VM vom 8.12. (flatpak 1.16.6,
apt 3.0), gekürzt."""
import hashlib
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock

from onehumanity_os import flathub, portale
from onehumanity_os import programme_dienst as P

# overrides/global nach "flatpak override --system" mit GLOBAL (8.12. in der VM gelesen)
GLOBAL_AUS_DER_VM = """[Context]
shared=!network;!ipc;
sockets=!x11;!pulseaudio;!session-bus;!system-bus;!fallback-x11;!ssh-auth;!pcsc;!cups;!gpg-agent;!inherit-wayland-socket;
devices=dri;!all;!kvm;!shm;!input;!usb;
features=!devel;!multiarch;!bluetooth;!canbus;
filesystems=!host:reset;!host-etc;!host-os;!home;!host;
"""


# Metadaten von mpv (io.mpv.Mpv): Rechte wie in der Flathub-API (summary, 9.12.), im Format von flatpak. Fordert fast
# alles an, was das System sperrt: ganzes Dateisystem lesend, Netz, X11, Ton, alle Geräte, Namen auf dem Session-Bus.
MPV = """[Application]
name=io.mpv.Mpv
runtime=org.freedesktop.Platform/aarch64/26.08
sdk=org.freedesktop.Sdk/aarch64/26.08
command=mpv

[Context]
shared=network;ipc;
sockets=x11;wayland;pulseaudio;
devices=all;
filesystems=xdg-pictures;xdg-run/pipewire-0:ro;/tmp;host:ro;xdg-videos;~/.var/app/io.mpv.Mpv/config/mpv/scripts:create;

[Session Bus Policy]
org.mpris.MediaPlayer2.mpv.*=own
org.gnome.SessionManager=talk
org.freedesktop.portal.Desktop=talk

[Extension io.mpv.Mpv.Locale]
directory=share/runtime/locale
autodelete=true
"""
MPV_SESSION = ["org.gnome.SessionManager", "org.mpris.MediaPlayer2.mpv.*"]
# overrides/io.mpv.Mpv nach programm_sperren (Format wie overrides/global)
MPV_OVERRIDE = """[Session Bus Policy]
org.mpris.MediaPlayer2.mpv.*=none
org.gnome.SessionManager=none
"""


class Kennung(unittest.TestCase):
    # in der VM mit "flatpak build-init" geprüft: angenommen bzw. abgelehnt (8.12.)
    GUT = ["org.gimp.GIMP", "org.inkscape.Inkscape", "org.libreoffice.LibreOffice", "com.github.tchx84.Flatseal",
           "org.foo.Bar-Baz", "org.foo._Bar", "io.github.a_b.C-d", "org.Foo.bar_baz9", "org.foo.Bar-",
           "a." * 126 + "bcd"]
    SCHLECHT = ["org.foo-bar.App", "org.foo", "org.1foo.Bar", "org.foo.Bar.", ".org.foo.Bar", "org..foo.Bar",
                "org.foo.B ar", "org.föö.Bar", "a." * 127 + "bc"]
    # flatpak nähme sie, wir nicht (strenger), oder gar keine Zeichenkette
    STRENGER = ["org.foo.-Bar", "org.foo.Bar\n", "org.foo.Bar\x00", "", "ORG.FOO.Ｂar", "org/foo.Bar", None, 5,
                ["org.foo.Bar"]]

    def test_wie_flatpak(self):
        for k in self.GUT:
            self.assertTrue(flathub.gueltige_kennung(k), k)
        for k in self.SCHLECHT + self.STRENGER:
            self.assertFalse(flathub.gueltige_kennung(k), repr(k))

    def test_laenge(self):
        self.assertEqual(len("a." * 126 + "bcd"), 255)
        self.assertFalse(flathub.gueltige_kennung("a." * 127 + "bc"))      # 256 Zeichen


class FlathubFest(unittest.TestCase):
    def test_datei_wie_vom_server(self):
        d = flathub.repo_datei()
        self.assertEqual(hashlib.sha256(d).hexdigest(), flathub.SHA256)
        self.assertEqual(flathub.SHA256, "3371dd250e61d9e1633630073fefda153cd4426f72f4afa0c3373ae2e8fea03a")
        zeilen = d.decode("ascii").splitlines()
        self.assertEqual(zeilen[0], "[Flatpak Repo]")
        self.assertIn("Url=" + flathub.URL, zeilen)
        self.assertTrue(zeilen[-1].startswith("GPGKey=mQINBFlD2sAB"))
        self.assertTrue(d.endswith(b"\n"))
        self.assertEqual(flathub.URL, "https://dl.flathub.org/repo/")


class ReineFunktionen(unittest.TestCase):
    def test_kurz(self):
        aus = ("Reading package lists...\nE: Unable to locate package flatpakk\nE: Package 'x' has no installation "
               "candidate\n\n")
        self.assertEqual(P.kurz(aus), "E: Package 'x' has no installation candidate")
        self.assertEqual(P.kurz("error: Unknown socket type x\n"), "error: Unknown socket type x")
        self.assertEqual(P.kurz("eins\nzwei\n"), "zwei")
        self.assertEqual(P.kurz(""), "ohne Meldung")
        self.assertEqual(len(P.kurz("E: " + "x" * 500)), 200)

    def test_vorhandene_pakete(self):
        aus = ("ii \tflatpak\nii \tlibc6\nrc \taltes-paket\nun \tnie-da\niU \thalb-entpackt\nhi \tgehalten\n"
               "ii \tBÖSE NAME\n\nkaputt\n")
        self.assertEqual(P.vorhandene_pakete(aus), {"flatpak", "libc6", "halb-entpackt", "gehalten"})

    def test_entfernte_pakete(self):
        aus = ("NOTE: This is only a simulation!\nReading package lists...\n"
               "The following packages will be REMOVED:\n  flatpak* xdg-desktop-portal*\n"
               "Purg flatpak [1.16.6-1~deb13u4]\nPurg xdg-desktop-portal [1.20.3+ds-1]\n"
               "Remv libgtk-3-0t64:arm64 [3.24.49-3]\nInst etwas [1.0]\nConf etwas (1.0 Debian:13)\n")
        self.assertEqual(P.entfernte_pakete(aus), {"flatpak", "xdg-desktop-portal", "libgtk-3-0t64"})
        self.assertEqual(P.entfernte_pakete(""), set())

    def test_overrides_und_sperren(self):
        werte = P.overrides_lesen(GLOBAL_AUS_DER_VM)
        self.assertEqual(werte["devices"], "dri;!all;!kvm;!shm;!input;!usb;")
        self.assertTrue(P.sperren_wie_erwartet(werte))
        # andere Reihenfolge: gleich gut
        anders = dict(werte, sockets=";".join(reversed(werte["sockets"].split(";"))))
        self.assertTrue(P.sperren_wie_erwartet(anders))
        # etwas fehlt, etwas mehr, ein Schlüssel mehr, Netz erlaubt: nicht gut
        self.assertFalse(P.sperren_wie_erwartet(dict(werte, devices="dri;!all;")))
        self.assertFalse(P.sperren_wie_erwartet(dict(werte, filesystems=werte["filesystems"] + "xdg-download;")))
        self.assertFalse(P.sperren_wie_erwartet(dict(werte, environment="X=1")))
        self.assertFalse(P.sperren_wie_erwartet(dict(werte, shared="network;!ipc;")))
        self.assertFalse(P.sperren_wie_erwartet({}))
        # nur [Context] zählt
        self.assertEqual(P.overrides_lesen("[Environment]\nshared=network\n"), {})

    def test_keyfile(self):
        g = P.keyfile_lesen(MPV + "\nWarning: kaputte Zeile = mit Gleich\n# Kommentar\nohne gleich\n")
        self.assertEqual(g["Application"]["name"], "io.mpv.Mpv")
        self.assertEqual(g["Context"]["devices"], "all;")
        self.assertEqual(g["Session Bus Policy"]["org.mpris.MediaPlayer2.mpv.*"], "own")
        self.assertNotIn("Warning: kaputte Zeile", g["Extension io.mpv.Mpv.Locale"])
        self.assertEqual(P.keyfile_lesen("a=b\n[G]\nx = y \n"), {"G": {"x": "y"}})    # vor der ersten Gruppe: nichts
        self.assertEqual(P.keyfile_lesen(None), {})

    def test_programm_pruefen(self):
        m = P.keyfile_lesen(MPV)
        P.programm_pruefen(m, "io.mpv.Mpv")
        for k, meta, teil in (
                ("org.anders.App", m, "Kennung"),
                ("io.mpv.Mpv", {}, "Kennung"),
                ("io.mpv.Mpv", dict(m, **{"Extra Data": {"uri": "https://x"}}), "anderen Servern"),
                ("io.mpv.Mpv", dict(m, Context=dict(m["Context"], sockets="x11;fallback-x11;")), "Wayland"),
                ("io.mpv.Mpv", dict(m, Context={}), "Wayland"),
                ("io.mpv.Mpv", dict(m, **{"Session Bus Policy": {"org.a b.c": "talk"}}), "D-Bus"),
                ("io.mpv.Mpv", dict(m, **{"System Bus Policy": {"org": "talk"}}), "D-Bus")):
            with self.assertRaises(P.Fehler, msg=(k, teil)) as f:
                P.programm_pruefen(meta, k)
            self.assertEqual(f.exception.code, "not_supported")
            self.assertIn(teil, f.exception.meldung)

    def test_bus_namen(self):
        m = P.keyfile_lesen(MPV)
        self.assertEqual(P.bus_namen(m), (MPV_SESSION, []))
        m["System Bus Policy"] = {"org.freedesktop.NetworkManager": "talk", "org.freedesktop.portal.X": "talk"}
        m["Session Bus Policy"]["org.freedesktop.Flatpak"] = "talk"      # flatpak-spawn --host: muss weg
        self.assertEqual(P.bus_namen(m), (["org.freedesktop.Flatpak"] + MPV_SESSION,
                                          ["org.freedesktop.NetworkManager", "org.freedesktop.portal.X"]))
        for gut in ("org.kde.StatusNotifierWatcher", "org.mpris.MediaPlayer2.mpv.*", "a.b", "org.a-b.c_d"):
            self.assertTrue(P._BUSNAME.fullmatch(gut), gut)
        for schlecht in ("org", "org.", ".org.a", "org..a", "org.1a", "org.a.*.b", "org.a.**", "*", "org.a b",
                         "org.ä.b", "--system", "org.a\n", "a." * 127 + "bc"):
            self.assertFalse(P._BUSNAME.fullmatch(schlecht), schlecht)

    def test_override_argumente(self):
        self.assertEqual(P.override_argumente(MPV_SESSION, ["org.x.Y"]), [
            "--no-talk-name=org.gnome.SessionManager", "--no-talk-name=org.mpris.MediaPlayer2.mpv.*",
            "--system-no-talk-name=org.x.Y"])
        self.assertEqual(P.override_argumente([], [], True), ["--share=network"])
        self.assertEqual(P.override_argumente([], [], False), ["--unshare=network"])
        self.assertEqual(P.override_argumente([], []), [])

    def test_override_pruefen(self):
        self.assertTrue(P.programm_override_pruefen(MPV_OVERRIDE, MPV_SESSION, []))
        self.assertFalse(P.programm_override_pruefen(MPV_OVERRIDE, MPV_SESSION + ["org.a.B"], []))
        self.assertFalse(P.programm_override_pruefen(MPV_OVERRIDE.replace("none", "talk", 1), MPV_SESSION, []))
        self.assertFalse(P.programm_override_pruefen(MPV_OVERRIDE, [], ["org.x.Y"]))
        self.assertTrue(P.programm_override_pruefen("", [], []))
        mit = MPV_OVERRIDE + "[Context]\nshared=network;\n"
        ohne = MPV_OVERRIDE + "[Context]\nshared=!network;\n"
        self.assertTrue(P.programm_override_pruefen(mit, MPV_SESSION, [], True))
        self.assertFalse(P.programm_override_pruefen(mit, MPV_SESSION, [], False))
        self.assertTrue(P.programm_override_pruefen(ohne, MPV_SESSION, [], False))
        self.assertFalse(P.programm_override_pruefen(ohne, MPV_SESSION, [], True))
        self.assertFalse(P.programm_override_pruefen(MPV_OVERRIDE, MPV_SESSION, [], True))
        self.assertTrue(P.programm_override_pruefen(MPV_OVERRIDE, MPV_SESSION, [], False))   # nie erlaubt: auch zu

    def test_zusammenfuehren(self):
        meta, glob = P.keyfile_lesen(MPV), P.keyfile_lesen(GLOBAL_AUS_DER_VM)
        w = P.zusammenfuehren(meta, glob)
        self.assertEqual((w["shared"], w["sockets"], w["devices"], w["filesystems"]),
                         (set(), {"wayland"}, {"dri"}, {}))
        # host:reset verwirft nur, was davor kam; was danach kommt, gilt
        w = P.zusammenfuehren(meta, glob, {"Context": {"filesystems": "xdg-download:ro;"}})
        self.assertEqual(w["filesystems"], {"xdg-download": "xdg-download:ro"})
        w = P.zusammenfuehren({"Context": {"filesystems": "home;xdg-music:ro;"}},
                              {"Context": {"filesystems": "!xdg-music;/opt:create;"}})
        self.assertEqual(w["filesystems"], {"home": "home", "/opt": "/opt:create"})
        w = P.zusammenfuehren({"Context": {"filesystems": "/a:b;"}}, {"Context": {"filesystems": "!host:reset;/c;"}})
        self.assertEqual(w["filesystems"], {"/c": "/c"})                    # reset zuerst, auch in derselben Schicht
        w = P.zusammenfuehren(meta, glob, P.keyfile_lesen(MPV_OVERRIDE + "[Context]\nshared=network;\n"))
        self.assertEqual(w["shared"], {"network"})
        self.assertEqual(P.rechte_aus(w)["session_bus"], ["org.freedesktop.portal.Desktop"])

    def test_global_deckt_auftrag(self):
        g = " ".join(P.GLOBAL)
        for muss in ("--unshare=network", "--nosocket=x11", "--nosocket=fallback-x11", "--nosocket=session-bus",
                     "--nosocket=system-bus", "--nodevice=all", "--device=dri", "--nofilesystem=host:reset",
                     "--nofilesystem=home"):
            self.assertIn(muss, g)
        self.assertNotIn("wayland ", g + " ")             # Wayland bleibt (nur inherit-wayland-socket ist gesperrt)
        self.assertNotIn("--socket=", g)                  # nichts freigeben außer dri
        self.assertNotIn("--share=", g)
        self.assertNotIn("--filesystem=", g)


class FalschesSystem:
    """Paketverwaltung im Kleinen: PAKETE ziehen ABHAENGIG nach; was ein anderes Paket braucht, bleibt."""
    ABHAENGIG = ("libostree-1-1", "fuse3", "libgtk-3-0t64", "bubblewrap-extra")

    def __init__(self, basis=None):
        self.da = {"libc6", "python3", "sway"}
        self.auto = set()
        self.braucht = {}                # fremdes Paket -> Pakete, die es braucht
        self.nutzer = False
        self.flatpak_ordner = os.path.join(basis or tempfile.mkdtemp(), "flatpak")
        self.aufrufe = []
        self.fehler = {}                 # Methode -> Fehler
        self.programme_liste = []
        self.halt = None                 # threading.Event: apt_installieren und flatpak_installieren warten darauf
        self.flathub = {"io.mpv.Mpv": MPV}          # Metadaten auf Flathub
        self.meta = {}                   # Metadaten der installierten Programme
        self.overrides = {"global": GLOBAL_AUS_DER_VM}
        self.portale_an = False          # S3: laufen Bus und Dokument-Portal?
        self.sitzung_name = "onehumanity-os-session.service"
        self.wayland = {"wayland-1"}     # Sockets der Sitzung
        self.deutsch = True

    def _auf(self, name, *args):
        self.aufrufe.append((name,) + args)
        if name in self.fehler:
            raise self.fehler[name]

    def pakete(self):
        self._auf("pakete")
        return set(self.da)

    def apt_update(self):
        self._auf("apt_update")

    def apt_installieren(self, namen):
        if self.halt is not None:
            self.halt.wait(5)
        self.aufrufe.append(("apt_installieren", tuple(namen)))
        if "apt_installieren_teilweise" in self.fehler:
            self.da.add("fuse3")
            self.auto.add("fuse3")
            raise self.fehler["apt_installieren_teilweise"]
        self.da |= set(namen) | set(self.ABHAENGIG)
        self.auto |= set(self.ABHAENGIG)
        self.nutzer = True
        os.makedirs(self.flatpak_ordner, exist_ok=True)

    def _benoetigt(self):
        b = set()
        for p, deps in self.braucht.items():
            if p in self.da:
                b |= deps
        if any(p in self.da for p in P.PAKETE):
            b |= set(self.ABHAENGIG)
        return b

    def apt_probe_entfernen(self, namen):
        self._auf("apt_probe_entfernen", tuple(namen))
        weg = set(namen)
        for p, deps in self.braucht.items():          # wer ein entferntes Paket braucht, ginge mit
            if p in self.da and deps & weg:
                weg.add(p)
        return weg

    def apt_probe_autoremove(self):
        self._auf("apt_probe_autoremove")
        return {p for p in self.auto if p in self.da and p not in self._benoetigt()} | {"alter-kernel"}

    def apt_entfernen(self, namen):
        self._auf("apt_entfernen", tuple(namen))
        self.da -= set(namen)

    def nutzer_da(self):
        return self.nutzer

    def gruppe_da(self):
        return self.nutzer

    def nutzer_loeschen(self):
        self._auf("nutzer_loeschen")
        self.nutzer = False

    def flatpak_ordner_da(self):
        return os.path.isdir(self.flatpak_ordner)

    def flathub_einrichten(self):
        self._auf("flathub_einrichten")

    def sprachen_setzen(self):
        self._auf("sprachen_setzen")

    def sperren(self):
        self._auf("sperren")

    def programme(self):
        self._auf("programme")
        return list(self.programme_liste)

    def alle_programme_entfernen(self):
        self._auf("alle_programme_entfernen")
        self.programme_liste = []

    def flatpak_ordner_loeschen(self):
        self._auf("flatpak_ordner_loeschen")
        import shutil
        shutil.rmtree(self.flatpak_ordner, ignore_errors=True)

    # S2: ein Programm
    def arch(self):
        return "aarch64"

    def remote_metadaten(self, ref):
        self._auf("remote_metadaten", ref)
        return self.flathub.get(ref.split("/")[1], "")

    def flatpak_installieren(self, ref):
        if self.halt is not None:
            self.halt.wait(5)
        self._auf("flatpak_installieren", ref)
        k = ref.split("/")[1]
        self.programme_liste.append(k)
        self.meta[k] = self.flathub[k]

    def metadaten(self, kennung):
        self._auf("metadaten", kennung)
        if kennung not in self.meta:
            raise P.Fehler("not_found", "Programm nicht installiert")
        return self.meta[kennung]

    def override_text(self, kennung=None):
        return self.overrides.get(kennung or "global", "")

    def programm_sperren(self, kennung, session, system, netz=None):
        self._auf("programm_sperren", kennung, tuple(session), tuple(system), netz)
        o = P.keyfile_lesen(self.overrides.get(kennung, ""))
        zeilen = ["[Session Bus Policy]"] + ["%s=none" % n for n in session]
        zeilen += ["[System Bus Policy]"] + ["%s=none" % n for n in system]
        netz_alt = (o.get("Context") or {}).get("shared")
        if netz is not None or netz_alt:
            zeilen += ["[Context]", "shared=%s;" % (("network" if netz else "!network") if netz is not None
                                                    else netz_alt.rstrip(";"))]
        self.overrides[kennung] = "\n".join(zeilen) + "\n"

    def programm_override_weg(self, kennung):
        self._auf("programm_override_weg", kennung)
        self.overrides.pop(kennung, None)

    def flatpak_deinstallieren(self, ref):
        self._auf("flatpak_deinstallieren", ref)
        k = ref.split("/")[1]
        self.programme_liste.remove(k)
        self.meta.pop(k, None)

    def unbenutzte_entfernen(self):
        self._auf("unbenutzte_entfernen")

    # Portale (S3)
    def sitzung(self):
        self._auf("sitzung")
        return self.sitzung_name

    def wayland_pruefen(self, name, uid):
        self._auf("wayland_pruefen", name, uid)
        if name not in self.wayland:
            raise P.Fehler("not_found", "Wayland-Socket der Sitzung fehlt")

    def portale_laufen(self):
        self._auf("portale_laufen")
        return self.portale_an

    def portale_stoppen(self):
        self._auf("portale_stoppen")
        self.portale_an = False

    def portale_konfig(self):
        self._auf("portale_konfig")
        return self.deutsch

    def portale_konfig_loeschen(self):
        self._auf("portale_konfig_loeschen")

    def portale_starten(self, uid, sitzung, wayland, deutsch):
        self._auf("portale_starten", uid, sitzung, wayland, deutsch)
        self.portale_an = True


class MitDienst(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ordner = os.path.join(self.tmp.name, "programme")
        os.mkdir(self.ordner)
        self.sys = FalschesSystem(self.tmp.name)
        self.d = P.Dienst(system=self.sys, zustand_ordner=self.ordner, uid=1001)

    def befehl(self, name, **args):
        return self.d.ausfuehren({"befehl": name, "args": args})

    def fertig(self):
        self.d.warten(5)
        return self.befehl("status")["ergebnis"]

    def zustand_datei(self):
        p = os.path.join(self.ordner, P.ZUSTAND)
        if not os.path.exists(p):
            return None
        with open(p) as f:
            return json.load(f)

    def einschalten(self):
        a = self.befehl("einschalten")
        self.assertTrue(a["ok"], a)
        return self.fertig()


class Einschalten(MitDienst):
    def test_aus_am_anfang(self):
        st = self.befehl("status")["ergebnis"]
        self.assertEqual(st, {"zustand": "aus", "vorgang": None, "schritt": None, "fehler": None, "programme": 0,
                              "liste": [], "kennung": None})

    def test_ablauf(self):
        st = self.einschalten()
        self.assertEqual(st["zustand"], "an")
        self.assertIsNone(st["fehler"])
        namen = [a[0] for a in self.sys.aufrufe]
        # Reihenfolge: merken, Listen, Pakete, Flathub, Sperren
        for vorher, nachher in (("apt_update", "apt_installieren"), ("apt_installieren", "flathub_einrichten"),
                                ("flathub_einrichten", "sprachen_setzen"), ("sprachen_setzen", "sperren")):
            self.assertLess(namen.index(vorher), namen.index(nachher))
        self.assertIn(("apt_installieren", P.PAKETE), self.sys.aufrufe)
        z = self.zustand_datei()
        self.assertTrue(z["an"])
        self.assertEqual(set(z["pakete"]), set(P.PAKETE) | set(FalschesSystem.ABHAENGIG))
        self.assertEqual(set(z["vorher"]), {"libc6", "python3", "sway"})
        self.assertTrue(z["nutzer_neu"])
        self.assertTrue(os.path.exists(os.path.join(self.ordner, P.ORDNER_MARKE)))
        self.assertEqual(oct(os.stat(os.path.join(self.ordner, P.ZUSTAND)).st_mode & 0o777), "0o644")

    def test_schon_an(self):
        self.einschalten()
        n = len(self.sys.aufrufe)
        self.assertEqual(self.befehl("einschalten")["ergebnis"], {"gestartet": None})
        self.assertEqual([a for a in self.sys.aufrufe[n:] if a[0] == "apt_installieren"], [])

    def test_ohne_netz_bleibt_aus(self):
        self.sys.fehler["apt_update"] = P.Fehler("failed", "Paketlisten nicht geladen: E: kein Netz")
        st = self.einschalten()
        self.assertEqual(st["zustand"], "aus")
        self.assertEqual(st["fehler"], "Paketlisten nicht geladen: E: kein Netz")
        self.assertIsNone(self.zustand_datei())
        self.assertNotIn("flathub_einrichten", [a[0] for a in self.sys.aufrufe])

    def test_halb_installiert_bleibt_halb(self):
        self.sys.fehler["apt_installieren_teilweise"] = P.Fehler("failed", "Pakete nicht installiert: E: Abbruch")
        st = self.einschalten()
        self.assertEqual(st["zustand"], "halb")
        self.assertEqual(self.zustand_datei()["pakete"], ["fuse3"])
        # noch einmal einschalten: gleiche Ausgangsliste, jetzt fertig
        del self.sys.fehler["apt_installieren_teilweise"]
        st = self.einschalten()
        self.assertEqual(st["zustand"], "an")
        self.assertEqual(set(self.zustand_datei()["vorher"]), {"libc6", "python3", "sway"})
        self.assertIn("fuse3", self.zustand_datei()["pakete"])

    def test_sperren_scheitern_heisst_nicht_an(self):
        self.sys.fehler["sperren"] = P.Fehler("failed", "Sperren nicht wie erwartet gesetzt")
        st = self.einschalten()
        self.assertEqual(st["zustand"], "halb")
        self.assertFalse(self.d.an())
        self.assertEqual(self.befehl("installieren", kennung="org.gimp.GIMP")["code"], "disabled")

    def test_nur_ein_vorgang(self):
        self.sys.halt = threading.Event()
        self.addCleanup(self.d.warten, 5)
        self.addCleanup(self.sys.halt.set)
        self.assertTrue(self.befehl("einschalten")["ok"])
        st = self.befehl("status")["ergebnis"]
        self.assertEqual(st["vorgang"], "einschalten")
        self.assertIsNone(st["programme"])            # während apt läuft: flatpak nicht fragen
        self.assertEqual(self.befehl("einschalten")["code"], "busy")
        self.assertEqual(self.befehl("ausschalten", auch_programme=True)["code"], "busy")
        self.sys.halt.set()
        self.assertEqual(self.fertig()["zustand"], "an")

    def test_nutzer_war_schon_da(self):
        self.sys.nutzer = True
        self.einschalten()
        self.assertFalse(self.zustand_datei()["nutzer_neu"])

    def test_ordner_war_schon_da(self):
        os.makedirs(self.sys.flatpak_ordner)
        self.einschalten()
        self.assertFalse(os.path.exists(os.path.join(self.ordner, P.ORDNER_MARKE)))


class Ausschalten(MitDienst):
    def test_ablauf_mit_programmen(self):
        self.einschalten()
        self.sys.programme_liste = ["org.gimp.GIMP"]
        self.assertEqual(self.befehl("status")["ergebnis"]["programme"], 1)
        a = self.befehl("ausschalten", auch_programme=True)
        self.assertTrue(a["ok"], a)
        st = self.fertig()
        self.assertEqual(st, {"zustand": "aus", "vorgang": None, "schritt": None, "fehler": None, "programme": 0,
                              "liste": [], "kennung": None})
        self.assertEqual(self.sys.da, {"libc6", "python3", "sway"})
        self.assertFalse(self.sys.nutzer)
        self.assertFalse(os.path.exists(self.sys.flatpak_ordner))
        self.assertFalse(os.path.exists(os.path.join(self.ordner, P.ORDNER_MARKE)))
        self.assertIsNone(self.zustand_datei())
        namen = [a[0] for a in self.sys.aufrufe]
        self.assertLess(namen.index("alle_programme_entfernen"), namen.index("apt_entfernen"))
        # erst die drei Pakete, dann ihre Abhängigkeiten; nie "alter-kernel" (nicht von uns)
        entfernt = [a[1] for a in self.sys.aufrufe if a[0] == "apt_entfernen"]
        self.assertEqual(entfernt[0], P.PAKETE)
        self.assertEqual(set(entfernt[1]), set(FalschesSystem.ABHAENGIG))
        self.assertNotIn("alter-kernel", sum(entfernt, ()))

    def test_schritte_als_feste_woerter(self):
        gesehen = []
        setzen = self.d._schritt_setzen
        self.d._schritt_setzen = lambda schritt: (gesehen.append(schritt), setzen(schritt))
        self.einschalten()
        self.befehl("installieren", kennung="io.mpv.Mpv")
        self.fertig()
        self.befehl("entfernen", kennung="io.mpv.Mpv")
        self.fertig()
        self.befehl("ausschalten", auch_programme=True)
        self.fertig()
        self.assertEqual(gesehen, ["paketlisten", "pakete", "flathub", "rechte", "pruefen", "laden", "rechte_programm",
                                   "programm_entfernen", "laufzeiten", "programme_entfernen", "pakete_entfernen",
                                   "nutzer_entfernen"])
        self.assertEqual(set(gesehen), set(P.SCHRITTE))   # jedes Wort mit Text fürs Journal, keins übrig

    def test_programme_behalten(self):
        self.einschalten()
        self.sys.programme_liste = ["org.gimp.GIMP"]
        self.befehl("ausschalten", auch_programme=False)
        st = self.fertig()
        self.assertEqual(st["zustand"], "aus")
        self.assertNotIn("alle_programme_entfernen", [a[0] for a in self.sys.aufrufe])
        self.assertTrue(os.path.isdir(self.sys.flatpak_ordner))
        # die Marke bleibt: Wer später „auch Programme“ wählt, löscht den Ordner, den wir angelegt haben
        self.assertTrue(os.path.exists(os.path.join(self.ordner, P.ORDNER_MARKE)))
        self.einschalten()
        self.befehl("ausschalten", auch_programme=True)
        self.fertig()
        self.assertFalse(os.path.exists(self.sys.flatpak_ordner))

    def test_fremdes_paket_braucht_eins(self):
        self.einschalten()
        self.sys.da.add("anderes-programm")
        self.sys.braucht["anderes-programm"] = {"libgtk-3-0t64"}
        self.befehl("ausschalten", auch_programme=True)
        st = self.fertig()
        self.assertEqual(st["zustand"], "aus")
        self.assertIsNone(st["fehler"])
        self.assertIn("libgtk-3-0t64", self.sys.da)        # bleibt, ein anderes Paket braucht es
        self.assertIn("anderes-programm", self.sys.da)
        self.assertNotIn("flatpak", self.sys.da)

    def test_probe_will_mehr_entfernen(self):
        self.einschalten()
        # ein fremdes Paket hängt direkt an flatpak: purge flatpak nähme es mit -> abbrechen, nichts entfernen
        self.sys.da.add("flatpak-plugin")
        self.sys.braucht["flatpak-plugin"] = {"flatpak"}
        self.befehl("ausschalten", auch_programme=False)
        st = self.fertig()
        self.assertEqual(st["zustand"], "halb")
        self.assertIn("flatpak-plugin", st["fehler"])
        self.assertNotIn("apt_entfernen", [a[0] for a in self.sys.aufrufe])
        self.assertIn("flatpak", self.sys.da)
        self.assertFalse(self.d.an())                       # trotzdem aus: programm.* lehnt ab

    def test_nutzer_bleibt_wenn_er_schon_da_war(self):
        self.sys.nutzer = True
        self.einschalten()
        self.befehl("ausschalten", auch_programme=True)
        self.fertig()
        self.assertNotIn("nutzer_loeschen", [a[0] for a in self.sys.aufrufe])
        self.assertTrue(self.sys.nutzer)

    def test_abgebrochen_vor_der_liste(self):
        # zustand.json ohne "pakete" (Strom weg während apt): aus jetzt - vorher
        with open(os.path.join(self.ordner, P.ZUSTAND), "w") as f:
            json.dump({"an": False, "vorher": ["libc6", "python3", "sway"], "pakete": None, "nutzer_neu": True}, f)
        self.sys.da |= {"flatpak", "fuse3"}
        self.sys.auto.add("fuse3")
        self.assertEqual(self.befehl("status")["ergebnis"]["zustand"], "halb")
        self.befehl("ausschalten", auch_programme=True)
        st = self.fertig()
        self.assertEqual(st["zustand"], "aus", st)
        self.assertEqual(self.sys.da, {"libc6", "python3", "sway"})

    def test_ohne_ausgangsliste_nichts_entfernen(self):
        with open(os.path.join(self.ordner, P.ZUSTAND), "w") as f:
            f.write("kaputt")
        self.sys.da.add("flatpak")
        self.befehl("ausschalten", auch_programme=True)
        st = self.fertig()
        self.assertEqual(st["zustand"], "halb")
        self.assertIn("nichts entfernt", st["fehler"])
        self.assertIn("flatpak", self.sys.da)

    def test_schon_aus(self):
        self.assertEqual(self.befehl("ausschalten", auch_programme=True)["ergebnis"], {"gestartet": None})
        self.assertEqual(self.sys.aufrufe, [])

    def test_auch_programme_pflicht_und_bool(self):
        self.einschalten()
        for falsch in (None, "ja", 1, 0, []):
            a = self.befehl("ausschalten", auch_programme=falsch)
            self.assertEqual(a["code"], "bad_params", falsch)
        self.assertEqual(self.befehl("ausschalten")["code"], "bad_params")


class ProgrammBefehle(MitDienst):
    def test_aus_lehnt_ab(self):
        for b in ("installieren", "entfernen"):
            a = self.befehl(b, kennung="org.gimp.GIMP")
            self.assertEqual((a["ok"], a["code"]), (False, "disabled"), b)

    def test_kennung_zuerst(self):
        for b in ("installieren", "entfernen"):
            for k in ("org.foo", "../x.y.z", None, 3, "org.gimp.GIMP --system"):
                self.assertEqual(self.befehl(b, kennung=k)["code"], "bad_params", (b, k))

    def test_aus_nichts_am_system(self):
        for b, args in (("installieren", {}), ("entfernen", {}), ("netz", {"an": True}), ("rechte", {})):
            self.assertEqual(self.befehl(b, kennung="io.mpv.Mpv", **args)["code"], "disabled", b)
        self.assertEqual([a for a in self.sys.aufrufe if a[0] != "pakete"], [])


class Installieren(MitDienst):
    K = "io.mpv.Mpv"
    REF = "app/io.mpv.Mpv/aarch64/stable"

    def installieren(self, k=K):
        a = self.befehl("installieren", kennung=k)
        self.assertTrue(a["ok"], a)
        self.assertEqual(a["ergebnis"], {"gestartet": "installieren"})
        return self.fertig()

    def setUp(self):
        MitDienst.setUp(self)
        self.einschalten()
        self.n = len(self.sys.aufrufe)

    def neu(self):
        return [a for a in self.sys.aufrufe[self.n:] if a[0] not in ("pakete", "programme")]

    def test_ablauf(self):
        st = self.installieren()
        self.assertEqual((st["fehler"], st["liste"], st["programme"], st["vorgang"]), (None, [self.K], 1, None))
        self.assertEqual(self.neu(), [
            ("sprachen_setzen",), ("sperren",), ("remote_metadaten", self.REF), ("flatpak_installieren", self.REF),
            ("metadaten", self.K), ("programm_sperren", self.K, tuple(MPV_SESSION), (), None)])
        self.assertEqual(P.keyfile_lesen(self.sys.overrides[self.K])["Session Bus Policy"],
                         {n: "none" for n in MPV_SESSION})

    def test_status_waehrenddessen(self):
        self.sys.halt = threading.Event()
        self.addCleanup(self.d.warten, 5)
        self.addCleanup(self.sys.halt.set)
        self.befehl("installieren", kennung=self.K)
        st = self.befehl("status")["ergebnis"]
        self.assertEqual((st["vorgang"], st["kennung"], st["liste"], st["programme"]),
                         ("installieren", self.K, None, None))
        for b, args in (("installieren", {}), ("entfernen", {}), ("netz", {"an": True}), ("rechte", {})):
            self.assertEqual(self.befehl(b, kennung=self.K, **args)["code"], "busy", b)
        self.assertEqual(self.befehl("ausschalten", auch_programme=True)["code"], "busy")
        self.sys.halt.set()
        st = self.fertig()
        self.assertEqual((st["vorgang"], st["kennung"], st["liste"]), (None, None, [self.K]))

    def test_ohne_wayland_nicht(self):
        self.sys.flathub["org.x11.Alt"] = MPV.replace("io.mpv.Mpv", "org.x11.Alt").replace(
            "sockets=x11;wayland;pulseaudio;", "sockets=x11;pulseaudio;")
        st = self.installieren("org.x11.Alt")
        self.assertIn("Wayland", st["fehler"])
        self.assertEqual(st["liste"], [])
        self.assertNotIn("flatpak_installieren", [a[0] for a in self.neu()])

    def test_extra_data_nicht(self):
        self.sys.flathub["com.example.Fremd"] = (MPV.replace("io.mpv.Mpv", "com.example.Fremd")
                                                 + "\n[Extra Data]\nuri=https://example.com/x.deb\nsize=1\n")
        st = self.installieren("com.example.Fremd")
        self.assertIn("anderen Servern", st["fehler"])
        self.assertNotIn("flatpak_installieren", [a[0] for a in self.neu()])

    def test_nicht_auf_flathub(self):
        st = self.installieren("org.gibts.Nicht")              # leere Metadaten
        self.assertIsNotNone(st["fehler"])
        self.assertNotIn("flatpak_installieren", [a[0] for a in self.neu()])

    def test_sperren_scheitert_programm_kommt_weg(self):
        self.sys.fehler["programm_sperren"] = P.Fehler("failed", "Rechte des Programms nicht wie erwartet gesetzt")
        st = self.installieren()
        self.assertEqual(st["fehler"], "Rechte des Programms nicht wie erwartet gesetzt")
        self.assertEqual(st["liste"], [])
        namen = [a[0] for a in self.neu()]
        self.assertEqual(namen[-3:], ["flatpak_deinstallieren", "programm_override_weg", "unbenutzte_entfernen"])

    def test_installiert_anders_als_angekuendigt(self):
        # Flathub sagte Wayland, installiert ist (neuere Version) eins ohne: kommt wieder weg
        orig = self.sys.flatpak_installieren

        def anders(ref):
            orig(ref)
            self.sys.meta[self.K] = MPV.replace("sockets=x11;wayland;pulseaudio;", "sockets=x11;")
        self.sys.flatpak_installieren = anders
        st = self.installieren()
        self.assertIn("Wayland", st["fehler"])
        self.assertEqual(st["liste"], [])

    def test_schon_installiert_nur_sperren(self):
        self.installieren()
        self.n = len(self.sys.aufrufe)
        st = self.installieren()
        self.assertIsNone(st["fehler"])
        self.assertEqual([a[0] for a in self.neu()], ["sprachen_setzen", "sperren", "metadaten", "programm_sperren"])

    def test_globale_sperren_zuerst(self):
        self.sys.fehler["sperren"] = P.Fehler("failed", "Sperren nicht wie erwartet gesetzt")
        st = self.installieren()
        self.assertEqual(st["fehler"], "Sperren nicht wie erwartet gesetzt")
        self.assertEqual([a[0] for a in self.neu()], ["sprachen_setzen", "sperren"])

    def test_entfernen(self):
        self.installieren()
        self.n = len(self.sys.aufrufe)
        a = self.befehl("entfernen", kennung=self.K)
        self.assertEqual(a["ergebnis"], {"gestartet": "entfernen"})
        st = self.fertig()
        self.assertEqual((st["fehler"], st["liste"]), (None, []))
        self.assertEqual(self.neu(), [("flatpak_deinstallieren", self.REF), ("programm_override_weg", self.K),
                                      ("unbenutzte_entfernen",)])
        self.assertNotIn(self.K, self.sys.overrides)

    def test_entfernen_nicht_installiert(self):
        a = self.befehl("entfernen", kennung=self.K)
        self.assertEqual((a["ok"], a["code"]), (False, "not_found"))
        self.assertEqual(self.neu(), [])

    def test_netz(self):
        self.installieren()
        a = self.befehl("netz", kennung=self.K, an=True)
        self.assertEqual(a["ergebnis"], {"kennung": self.K, "netz": True})
        self.assertEqual(self.sys.aufrufe[-1], ("programm_sperren", self.K, tuple(MPV_SESSION), (), True))
        self.assertTrue(self.befehl("rechte", kennung=self.K)["ergebnis"]["wirksam"]["netz"])
        self.befehl("netz", kennung=self.K, an=False)
        self.assertFalse(self.befehl("rechte", kennung=self.K)["ergebnis"]["wirksam"]["netz"])
        for falsch in ("ja", 1, None, "true"):
            self.assertEqual(self.befehl("netz", kennung=self.K, an=falsch)["code"], "bad_params", falsch)
        self.assertEqual(self.befehl("netz", kennung="org.gibts.Nicht", an=True)["code"], "not_found")

    def test_rechte(self):
        self.installieren()
        r = self.befehl("rechte", kennung=self.K)["ergebnis"]
        self.assertEqual(r["kennung"], self.K)
        self.assertEqual(r["angefordert"], {
            "netz": True, "geteilt": ["ipc", "network"], "sockets": ["pulseaudio", "wayland", "x11"],
            "geraete": ["all"], "features": [],
            "dateien": sorted(["xdg-pictures", "xdg-run/pipewire-0:ro", "/tmp", "host:ro", "xdg-videos",
                               "~/.var/app/io.mpv.Mpv/config/mpv/scripts:create"]),
            "session_bus": ["org.freedesktop.portal.Desktop", "org.gnome.SessionManager",
                            "org.mpris.MediaPlayer2.mpv.*"],
            "system_bus": []})
        self.assertEqual(r["wirksam"], {"netz": False, "geteilt": [], "sockets": ["wayland"], "geraete": ["dri"],
                                        "features": [], "dateien": [],
                                        "session_bus": ["org.freedesktop.portal.Desktop"], "system_bus": []})


class Portale(MitDienst):
    """S3: Session-Bus mit Dateidialog und Dokument-Portal für die laufende Sitzung."""

    def portale(self, **args):
        return self.befehl("portale", **args)

    def namen(self):
        return [a[0] for a in self.sys.aufrufe]

    def test_aus_lehnt_ab(self):
        a = self.portale(an=True, wayland="wayland-1")
        self.assertEqual((a["ok"], a["code"]), (False, "disabled"))
        self.assertNotIn("portale_starten", self.namen())
        self.assertEqual(self.portale(an=False), {"ok": True, "ergebnis": {"laeuft": False}})   # Stoppen geht immer

    def test_starten(self):
        self.einschalten()
        self.sys.aufrufe = []
        a = self.portale(an=True, wayland="wayland-1")
        self.assertEqual(a, {"ok": True, "ergebnis": {"laeuft": True, "gestartet": True}})
        self.assertEqual(self.namen(), ["sitzung", "wayland_pruefen", "portale_laufen", "portale_stoppen",
                                        "portale_konfig", "portale_starten"])
        self.assertIn(("wayland_pruefen", "wayland-1", 1001), self.sys.aufrufe)
        self.assertIn(("portale_starten", 1001, "onehumanity-os-session.service", "wayland-1", True),
                      self.sys.aufrufe)
        # schon da: nichts neu starten
        self.sys.aufrufe = []
        self.assertEqual(self.portale(an=True, wayland="wayland-1")["ergebnis"], {"laeuft": True, "gestartet": False})
        self.assertNotIn("portale_starten", self.namen())
        self.assertEqual(self.portale(an=False)["ergebnis"], {"laeuft": False})
        self.assertFalse(self.sys.portale_an)

    def test_englisch_ohne_locale(self):
        self.einschalten()
        self.sys.deutsch = False
        self.assertTrue(self.portale(an=True, wayland="wayland-1")["ok"])
        self.assertIn(("portale_starten", 1001, "onehumanity-os-session.service", "wayland-1", False),
                      self.sys.aufrufe)

    def test_werte_geprueft(self):
        self.einschalten()
        for args, code in (({"an": True, "wayland": "../wayland-1"}, "bad_params"),
                           ({"an": True, "wayland": "wayland-1 /etc:/x"}, "bad_params"),
                           ({"an": True}, "bad_params"),
                           ({"an": True, "wayland": "wayland-2"}, "not_found"),          # nicht der Sitzung
                           ({"an": "ja", "wayland": "wayland-1"}, "bad_params"),
                           ({"an": True, "wayland": "wayland-1", "sitzung": "sshd.service"}, "bad_params")):
            a = self.portale(**args)
            self.assertEqual((a["ok"], a["code"]), (False, code), args)
        self.assertNotIn("portale_starten", self.namen())

    def test_ohne_sitzung(self):
        self.einschalten()
        self.sys.sitzung_name = None
        a = self.portale(an=True, wayland="wayland-1")
        self.assertEqual((a["ok"], a["code"]), (False, "not_possible"))
        self.assertNotIn("portale_starten", self.namen())

    def test_ohne_benutzer(self):
        d = P.Dienst(system=self.sys, zustand_ordner=self.ordner)
        self.einschalten()
        a = d.ausfuehren({"befehl": "portale", "args": {"an": True, "wayland": "wayland-1"}})
        self.assertEqual((a["ok"], a["code"]), (False, "failed"))

    def test_fehlstart_raeumt_auf(self):
        self.einschalten()
        self.sys.fehler["portale_starten"] = P.Fehler("failed", "Dokument-Portal nicht eingehängt")
        self.sys.aufrufe = []
        a = self.portale(an=True, wayland="wayland-1")
        self.assertEqual((a["ok"], a["code"], a["meldung"]), (False, "failed", "Dokument-Portal nicht eingehängt"))
        self.assertEqual(self.namen()[-2:], ["portale_starten", "portale_stoppen"])

    def test_ausschalten_stoppt_zuerst(self):
        self.einschalten()
        self.assertTrue(self.portale(an=True, wayland="wayland-1")["ok"])
        self.sys.programme_liste = ["org.gimp.GIMP"]
        self.assertTrue(self.befehl("ausschalten", auch_programme=True)["ok"])
        self.assertEqual(self.fertig()["zustand"], "aus")
        self.assertFalse(self.sys.portale_an)
        n = self.namen()
        stopp = len(n) - 1 - n[::-1].index("portale_stoppen")
        self.assertLess(stopp, n.index("alle_programme_entfernen"))
        self.assertLess(stopp, n.index("apt_entfernen"))
        self.assertEqual(n[stopp + 1], "portale_konfig_loeschen")      # danach ihr Ordner (Gesamtlauf 9.12.)
        # danach lehnt der Dienst ab
        self.assertEqual(self.portale(an=True, wayland="wayland-1")["code"], "disabled")

    def test_ausschalten_auch_wenn_stoppen_scheitert(self):
        self.einschalten()
        self.sys.fehler["portale_stoppen"] = P.Fehler("failed", "Portale nicht gestoppt")
        self.assertTrue(self.befehl("ausschalten", auch_programme=False)["ok"])
        self.assertEqual(self.fertig()["zustand"], "aus")
        self.assertNotIn("portale_konfig_loeschen", self.namen())      # laufen sie noch, bleibt ihr Ordner


class Protokoll(MitDienst):
    def test_anfragen(self):
        for anfrage, code in ((None, "bad_request"), ([], "bad_request"), ({"befehl": "status", "x": 1}, "bad_request"),
                              ({"befehl": "rm"}, "unknown_command"), ({"befehl": "status", "args": []}, "bad_params"),
                              ({"befehl": "einschalten", "args": {"pakete": ["vim"]}}, "bad_params"),
                              ({"befehl": "status", "args": {"x": 1}}, "bad_params")):
            a = self.d.ausfuehren(anfrage)
            self.assertEqual((a["ok"], a["code"]), (False, code), anfrage)

    def test_wirft_nie(self):
        self.sys.fehler["programme"] = OSError("weg")
        a = self.befehl("status")
        self.assertTrue(a["ok"])
        self.assertIsNone(a["ergebnis"]["programme"])
        self.sys.fehler["pakete"] = OSError("dpkg weg")
        self.d._lesen = lambda: (_ for _ in ()).throw(OSError("platte"))
        a = self.befehl("status")
        self.assertEqual((a["ok"], a["code"]), (False, "failed"))

    def test_status_ohne_flatpak_antwort(self):
        self.sys.fehler["programme"] = P.Fehler("failed", "x")
        self.assertIsNone(self.befehl("status")["ergebnis"]["programme"])

    def test_letzte_anfrage(self):
        self.d.letzte_anfrage = 0
        self.befehl("status")
        self.assertGreater(self.d.letzte_anfrage, 0)


class Lauf:
    """Nachgebautes subprocess für System: Antworten je Befehl, Aufrufe mitgeschrieben."""

    def __init__(self, antworten=None):
        self.antworten = antworten or {}       # Schlüssel: Tupel der ersten Argumente -> Liste von (Code, Ausgabe)
        self.aufrufe = []

    def __call__(self, args, timeout):
        self.aufrufe.append(list(args))
        for n in range(len(args), 0, -1):
            liste = self.antworten.get(tuple(args[:n]))
            if liste:
                r = liste.pop(0) if len(liste) > 1 else liste[0]
                return r(args) if callable(r) else r
        return 0, ""


class SystemKlasse(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fp = os.path.join(self.tmp.name, "flatpak")
        self.schlaf = []

    def system(self, lauf):
        return P.System(run=lauf, flatpak_ordner=self.fp, schlafen=self.schlaf.append)

    def test_update_wartet_auf_sperre(self):
        sperre = (100, "E: Could not get lock /var/lib/apt/lists/lock. It is held by process 9 (apt-get)")
        lauf = Lauf({(P.APT_GET, "update"): [sperre, sperre, (0, "Hit:1 https://deb.debian.org")]})
        self.system(lauf).apt_update()
        self.assertEqual(len(lauf.aufrufe), 3)
        self.assertEqual(self.schlaf, [P.APT_UPDATE_PAUSE] * 2)

    def test_update_ohne_netz(self):
        lauf = Lauf({(P.APT_GET, "update"): [(100, "W: Failed to fetch\nE: Some index files failed to download.")]})
        with self.assertRaises(P.Fehler) as f:
            self.system(lauf).apt_update()
        self.assertIn("Some index files", f.exception.meldung)
        self.assertEqual(len(lauf.aufrufe), 1)

    def test_installieren_argumente(self):
        lauf = Lauf()
        self.system(lauf).apt_installieren(P.PAKETE)
        args = lauf.aufrufe[0]
        self.assertEqual(args[:3], [P.APT_GET, "install", "--no-install-recommends"])
        self.assertEqual(args[-3:], list(P.PAKETE))
        self.assertIn("APT::Keep-Downloaded-Packages=false", args)
        self.assertIn("-y", args)

    def test_installieren_nach_unterbrochenem_dpkg(self):
        lauf = Lauf({(P.APT_GET, "install"): [(100, "E: dpkg was interrupted, you must manually run 'dpkg --configure "
                                                     "-a' to correct the problem."), (0, "")]})
        self.system(lauf).apt_installieren(P.PAKETE)
        self.assertEqual([a[0] for a in lauf.aufrufe], [P.APT_GET, P.DPKG, P.APT_GET])
        self.assertEqual(lauf.aufrufe[1][:3], [P.DPKG, "--configure", "-a"])

    def test_aufraeumen_nur_nach_harten_abhaengigkeiten(self):
        lauf = Lauf({(P.APT_GET, "-s", "autoremove"): [(0, "Purg gnupg [2.4.7]\nPurg fuse3 [3.17.2-3]\n")]})
        self.assertEqual(self.system(lauf).apt_probe_autoremove(), {"gnupg", "fuse3"})
        args = lauf.aufrufe[0]
        self.assertEqual(args[:4], [P.APT_GET, "-s", "autoremove", "--purge"])
        self.assertIn("APT::AutoRemove::RecommendsImportant=false", args)
        self.assertIn("APT::AutoRemove::SuggestsImportant=false", args)

    def test_pakete(self):
        lauf = Lauf({(P.DPKG_QUERY,): [(0, "ii \tflatpak\nrc \tweg\n")]})
        self.assertEqual(self.system(lauf).pakete(), {"flatpak"})
        self.assertEqual(lauf.aufrufe[0], [P.DPKG_QUERY, "-W", "-f", "${db:Status-Abbrev}\t${Package}\n"])

    def test_flathub_aus_fester_datei(self):
        gelesen = {}

        def remote_add(args):
            with open(args[-1], "rb") as f:
                gelesen["inhalt"] = f.read()
            gelesen["pfad"] = args[-1]
            return 0, "Warning: Could not update extra metadata for 'flathub'"
        lauf = Lauf({(P.FLATPAK, "remote-add"): [remote_add],
                     (P.FLATPAK, "remotes"): [(0, "flathub\thttps://dl.flathub.org/repo/\n")]})
        self.system(lauf).flathub_einrichten()
        self.assertEqual(lauf.aufrufe[0][:5], [P.FLATPAK, "remote-add", "--system", "--if-not-exists", "flathub"])
        self.assertEqual(hashlib.sha256(gelesen["inhalt"]).hexdigest(), flathub.SHA256)
        self.assertFalse(os.path.exists(gelesen["pfad"]))           # Hilfsdatei wieder weg

    def test_sprachen_nachgelesen(self):
        lauf = Lauf({(P.FLATPAK, "config", "--system", "--get"): [(0, "de;en\n")]})
        self.system(lauf).sprachen_setzen()
        self.assertEqual(lauf.aufrufe, [[P.FLATPAK, "config", "--system", "--set", "languages", "de;en"],
                                        [P.FLATPAK, "config", "--system", "--get", "languages"]])
        for aus in ((0, "*unset*\n"), (0, "de;en;fr\n"), (1, "de;en\n")):
            with self.assertRaises(P.Fehler):
                self.system(Lauf({(P.FLATPAK, "config", "--system", "--get"): [aus]})).sprachen_setzen()

    def test_flathub_fehlt_danach(self):
        lauf = Lauf({(P.FLATPAK, "remotes"): [(0, "flathub\thttps://evil.example/repo/\n")]})
        with self.assertRaises(P.Fehler):
            self.system(lauf).flathub_einrichten()

    def test_sperren_nachgelesen(self):
        def setzen(args):
            os.makedirs(os.path.join(self.fp, "overrides"), exist_ok=True)
            with open(os.path.join(self.fp, "overrides", "global"), "w") as f:
                f.write(GLOBAL_AUS_DER_VM)
            return 0, ""
        lauf = Lauf({(P.FLATPAK, "override", "--system", "--unshare=network"): [setzen]})
        self.system(lauf).sperren()
        self.assertEqual(lauf.aufrufe[0], [P.FLATPAK, "override", "--system", "--reset"])
        self.assertEqual(lauf.aufrufe[1], [P.FLATPAK, "override", "--system"] + list(P.GLOBAL))

    def test_sperren_nicht_wie_erwartet(self):
        lauf = Lauf()                       # flatpak "läuft", schreibt aber nichts
        with self.assertRaises(P.Fehler):
            self.system(lauf).sperren()

    def test_programme_und_entfernen(self):
        s = self.system(Lauf({(P.FLATPAK, "list", "--system", "--app"): [(0, "org.gimp.GIMP\nkaputt zeile\n")],
                              (P.FLATPAK, "list", "--system", "--columns=ref"): [(0, "")]}))
        s.flatpak_da = lambda: True
        self.assertEqual(s.programme(), ["org.gimp.GIMP"])
        s.alle_programme_entfernen()                     # nichts installiert: kein uninstall
        self.assertNotIn("uninstall", sum(s.run.aufrufe, []))
        s.run.antworten[(P.FLATPAK, "list", "--system", "--columns=ref")] = [
            (0, "org.gimp.GIMP/aarch64/stable\norg.gnome.Platform/aarch64/48\n")]       # so in der VM (1.16.6)
        s.alle_programme_entfernen()
        self.assertEqual(s.run.aufrufe[-1], [P.FLATPAK, "uninstall", "--system", "--all", "--noninteractive", "-y"])

    def test_programm_argumente(self):
        lauf = Lauf({(P.FLATPAK, "--default-arch"): [(0, "aarch64\n")]})
        s = self.system(lauf)
        self.assertEqual(s.arch(), "aarch64")
        s.remote_metadaten("app/io.mpv.Mpv/aarch64/stable")
        s.flatpak_installieren("app/io.mpv.Mpv/aarch64/stable")
        s.flatpak_deinstallieren("app/io.mpv.Mpv/aarch64/stable")
        s.unbenutzte_entfernen()
        s.programm_override_weg("io.mpv.Mpv")
        self.assertEqual(lauf.aufrufe[1:], [
            [P.FLATPAK, "remote-info", "--system", "--show-metadata", "flathub", "app/io.mpv.Mpv/aarch64/stable"],
            [P.FLATPAK, "install", "--system", "--noninteractive", "-y", "flathub", "app/io.mpv.Mpv/aarch64/stable"],
            [P.FLATPAK, "uninstall", "--system", "--noninteractive", "-y", "app/io.mpv.Mpv/aarch64/stable"],
            [P.FLATPAK, "uninstall", "--system", "--unused", "--noninteractive", "-y"],
            [P.FLATPAK, "override", "--system", "--reset", "io.mpv.Mpv"]])

    def test_arch_geprueft(self):
        for aus in ((0, ""), (0, "aarch64 --x\n"), (1, "aarch64\n"), (0, "../x\n")):
            with self.assertRaises(P.Fehler):
                self.system(Lauf({(P.FLATPAK, "--default-arch"): [aus]})).arch()

    def test_remote_fehler(self):
        s = self.system(Lauf({(P.FLATPAK, "remote-info"): [
            (1, "error: No such ref 'app/org.gibts.Nicht/aarch64/stable' in remote flathub\n")]}))   # Wortlaut 1.16.6
        with self.assertRaises(P.Fehler) as f:
            s.remote_metadaten("app/org.gibts.Nicht/aarch64/stable")
        self.assertEqual(f.exception.code, "not_found")
        s = self.system(Lauf({(P.FLATPAK, "remote-info"): [(1, "error: Unable to load summary: Could not resolve")]}))
        with self.assertRaises(P.Fehler) as f:
            s.remote_metadaten("app/io.mpv.Mpv/aarch64/stable")
        self.assertEqual(f.exception.code, "failed")

    def test_metadaten_und_overrides_lesen(self):
        s = self.system(Lauf())
        with self.assertRaises(P.Fehler) as f:
            s.metadaten("io.mpv.Mpv")
        self.assertEqual(f.exception.code, "not_found")
        aktiv = os.path.join(self.fp, "app", "io.mpv.Mpv", "current", "active")
        os.makedirs(aktiv)
        with open(os.path.join(aktiv, "metadata"), "w") as f:
            f.write(MPV)
        self.assertEqual(s.metadaten("io.mpv.Mpv"), MPV)
        self.assertEqual(s.override_text("io.mpv.Mpv"), "")
        os.makedirs(os.path.join(self.fp, "overrides"))
        with open(os.path.join(self.fp, "overrides", "global"), "w") as f:
            f.write(GLOBAL_AUS_DER_VM)
        self.assertEqual(s.override_text(), GLOBAL_AUS_DER_VM)

    def test_programm_sperren_nachgelesen(self):
        def setzen(args):
            os.makedirs(os.path.join(self.fp, "overrides"), exist_ok=True)
            with open(os.path.join(self.fp, "overrides", "io.mpv.Mpv"), "w") as f:
                f.write(MPV_OVERRIDE)
            return 0, ""
        lauf = Lauf({(P.FLATPAK, "override"): [setzen]})
        self.system(lauf).programm_sperren("io.mpv.Mpv", MPV_SESSION, [])
        self.assertEqual(lauf.aufrufe, [[P.FLATPAK, "override", "--system", "--no-talk-name=org.gnome.SessionManager",
                                         "--no-talk-name=org.mpris.MediaPlayer2.mpv.*", "io.mpv.Mpv"]])
        with self.assertRaises(P.Fehler):                              # Netz verlangt, steht aber nicht drin
            self.system(lauf).programm_sperren("io.mpv.Mpv", MPV_SESSION, [], netz=True)
        lauf = Lauf()                                                  # flatpak schreibt nichts
        with self.assertRaises(P.Fehler):
            self.system(lauf).programm_sperren("io.mpv.Mpv", ["org.a.B"], [])
        self.system(Lauf()).programm_sperren("io.mpv.Mpv", [], [])     # nichts zu tun: kein Aufruf, nichts zu prüfen

    def test_ordner_loeschen_folgt_keinem_link(self):
        ziel = os.path.join(self.tmp.name, "wichtig")
        os.mkdir(ziel)
        open(os.path.join(ziel, "datei"), "w").close()
        os.makedirs(self.fp)
        os.symlink(ziel, os.path.join(self.fp, "link"))
        self.system(Lauf()).flatpak_ordner_loeschen()
        self.assertFalse(os.path.exists(self.fp))
        self.assertTrue(os.path.exists(os.path.join(ziel, "datei")))


class SystemPortale(unittest.TestCase):
    """S3: was System für die Portale am echten System tut (systemctl, systemd-run, localedef nachgebaut)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir="/tmp")             # kurz: Unix-Sockets haben eine Längengrenze
        self.addCleanup(__import__("shutil").rmtree, self.tmp)
        self.ordner = os.path.join(self.tmp, "portale")
        self.proc = os.path.join(self.tmp, "proc")
        os.makedirs(os.path.join(self.proc, "1"))
        self.schlaf = []

    def system(self, lauf):
        return P.System(run=lauf, flatpak_ordner=os.path.join(self.tmp, "fp"), schlafen=self.schlaf.append,
                        portale_ordner=self.ordner, proc=self.proc)

    def mountinfo(self, text):
        with open(os.path.join(self.proc, "1", "mountinfo"), "w") as f:
            f.write(text)

    def test_sitzung(self):
        e = (P.portale.SYSTEMCTL, "is-active")
        for antwort, sitzung in (((3, "active\ninactive\n"), "onehumanity-os-session.service"),
                                 ((3, "inactive\nactive\n"), "onehumanity-os-headless.service"),
                                 ((3, "inactive\ninactive\n"), None),
                                 ((3, "deactivating\ninactive\n"), None),
                                 ((0, "active\nactive\n"), None)):
            lauf = Lauf({e: [antwort]})
            self.assertEqual(self.system(lauf).sitzung(), sitzung, antwort)
            self.assertEqual(lauf.aufrufe, [list(e) + list(portale.SITZUNGEN)])

    def test_laufen_und_stoppen(self):
        e = (P.portale.SYSTEMCTL, "is-active")
        self.assertTrue(self.system(Lauf({e: [(0, "active\nactive\n")]})).portale_laufen())
        self.assertFalse(self.system(Lauf({e: [(3, "active\ninactive\n")]})).portale_laufen())
        lauf = Lauf({e: [(3, "inactive\ninactive\n")],
                     (P.portale.SYSTEMCTL, "stop"): [(5, "Unit onehumanity-os-dokumente.service not loaded.")]})
        self.system(lauf).portale_stoppen()                  # nicht geladen zählt als gestoppt
        self.assertEqual(lauf.aufrufe[0], portale.stopp_befehl())
        lauf = Lauf({e: [(0, "active\ninactive\n")]})
        with self.assertRaises(P.Fehler):
            self.system(lauf).portale_stoppen()

    def test_konfig_mit_locale(self):
        def localedef(args):
            basis = args[-1]
            os.makedirs(os.path.join(basis, "LC_MESSAGES"))
            for n in ("LC_CTYPE", "LC_MESSAGES/SYS_LC_MESSAGES"):
                with open(os.path.join(basis, n), "w") as f:
                    f.write("x")
            os.chmod(os.path.join(basis, "LC_CTYPE"), 0o600)
            return 0, ""
        lauf = Lauf({(portale.LOCALEDEF,): [localedef]})
        os.makedirs(os.path.join(self.ordner, "alt"))
        with open(os.path.join(self.ordner, "alt", "x"), "w"):
            pass
        alt = os.umask(0o077)                                # wie eine Unit mit UMask=0077: trotzdem lesbar
        try:
            self.assertTrue(self.system(lauf).portale_konfig())
        finally:
            os.umask(alt)
        self.assertEqual(lauf.aufrufe, [portale.locale_befehl(self.ordner)])
        self.assertFalse(os.path.exists(os.path.join(self.ordner, "alt")))
        for rel, text in portale.dateien(self.ordner).items():
            with open(os.path.join(self.ordner, rel)) as f:
                self.assertEqual(f.read(), text)
        for wurzel, ordner, dateien in os.walk(self.ordner):
            self.assertEqual(os.stat(wurzel).st_mode & 0o777, 0o755, wurzel)
            for n in dateien:
                self.assertEqual(os.stat(os.path.join(wurzel, n)).st_mode & 0o777, 0o644, n)
        # beim nächsten Start: Konfiguration neu, Locale bleibt
        lauf = Lauf()
        self.assertTrue(self.system(lauf).portale_konfig())
        self.assertEqual(lauf.aufrufe, [])
        # Ausschalten: alles weg, auch die Locale; ohne Ordner kein Fehler
        self.system(lauf).portale_konfig_loeschen()
        self.assertFalse(os.path.exists(self.ordner))
        self.system(lauf).portale_konfig_loeschen()

    def test_konfig_ohne_locale(self):
        lauf = Lauf({(portale.LOCALEDEF,): [(4, "cannot open locale definition file `de_DE'")]})
        self.assertFalse(self.system(lauf).portale_konfig())
        self.assertTrue(os.path.isfile(os.path.join(self.ordner, "bus.conf")))

    def test_starten(self):
        self.mountinfo(Mount_DOC)
        lauf = Lauf()
        self.system(lauf).portale_starten(1001, "onehumanity-os-session.service", "wayland-1", True)
        self.assertEqual(lauf.aufrufe, [portale.bus_befehl(1001, "onehumanity-os-session.service", "wayland-1",
                                                           self.ordner, True), portale.dok_befehl(1001)])

    def test_starten_ohne_mount(self):
        self.mountinfo("")
        with mock.patch.object(P, "DOK_WARTEN_S", 0.05):
            with self.assertRaises(P.Fehler) as f:
                self.system(Lauf()).portale_starten(1001, "onehumanity-os-session.service", "wayland-1", True)
        self.assertEqual(f.exception.meldung, "Dokument-Portal nicht eingehängt")
        self.assertTrue(self.schlaf)

    def test_starten_scheitert(self):
        lauf = Lauf({(portale.SYSTEMD_RUN,): [(1, "Job for onehumanity-os-portale.service failed.")]})
        with self.assertRaises(P.Fehler) as f:
            self.system(lauf).portale_starten(1001, "onehumanity-os-session.service", "wayland-1", True)
        self.assertIn("Portale nicht gestartet", f.exception.meldung)
        self.assertEqual(len(lauf.aufrufe), 1)               # ohne Bus kein Dokument-Portal

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "Unix-Sockets")
    def test_wayland_pruefen(self):
        rt = os.path.join(self.tmp, "rt")
        os.mkdir(rt)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(s.close)
        s.bind(os.path.join(rt, "wayland-1"))
        with open(os.path.join(rt, "wayland-2"), "w"):
            pass
        os.symlink(os.path.join(rt, "wayland-1"), os.path.join(rt, "wayland-3"))
        sys_ = self.system(Lauf())
        with mock.patch.object(P.portale, "SITZUNG_LAUFZEIT", rt):
            sys_.wayland_pruefen("wayland-1", os.getuid())
            for name, uid, code in (("wayland-1", os.getuid() + 1, "bad_params"),     # gehört nicht one
                                    ("wayland-2", os.getuid(), "bad_params"),         # kein Socket
                                    ("wayland-3", os.getuid(), "bad_params"),         # Link
                                    ("wayland-4", os.getuid(), "not_found")):
                with self.assertRaises(P.Fehler) as f:
                    sys_.wayland_pruefen(name, uid)
                self.assertEqual(f.exception.code, code, name)


Mount_DOC = ("412 30 0:71 / /run/user/1001/doc rw,nosuid,nodev,relatime shared:225 - fuse.portal portal "
             "rw,user_id=1001,group_id=1001\n")


class Leerlauf(unittest.TestCase):
    def test_verbindung_zaehlt_schon_beim_annehmen(self):
        with tempfile.TemporaryDirectory() as d:
            dienst = P.Dienst(system=FalschesSystem(d), zustand_ordner=d)
            dienst.letzte_anfrage = time.monotonic() - P.LEERLAUF_S - 1
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.addCleanup(sock.close)
            srv = P.Server(sock, dienst, os.getuid())
            self.assertTrue(srv.verify_request(None, None))
            self.assertLess(time.monotonic() - dienst.letzte_anfrage, 1)


class Socket(unittest.TestCase):
    def test_geerbt_nur_fuer_uns(self):
        self.assertIsNone(P.geerbter_socket({}))
        self.assertIsNone(P.geerbter_socket({"LISTEN_PID": "1", "LISTEN_FDS": "1"}))
        self.assertIsNone(P.geerbter_socket({"LISTEN_PID": str(os.getpid()), "LISTEN_FDS": "2"}))

    @unittest.skipUnless(hasattr(socket, "SO_PEERCRED"), "SO_PEERCRED gibt es nur unter Linux")
    def test_fremde_uid_abgelehnt(self):
        tmp = tempfile.mkdtemp()
        pfad = os.path.join(tmp, "s")
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(pfad)
        s.listen(1)
        srv = P.Server(s, P.Dienst(system=FalschesSystem(tmp), zustand_ordner=tmp), os.getuid() + 1)
        t = threading.Thread(target=srv.handle_request, daemon=True)
        t.start()
        c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        c.connect(pfad)
        c.sendall(b'{"befehl": "status"}\n')
        antwort = json.loads(c.makefile().readline())
        self.assertEqual(antwort["code"], "bad_peer")
        t.join(2)
        srv.server_close()


if __name__ == "__main__":
    unittest.main()
