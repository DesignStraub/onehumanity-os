"""Portale für Desktop-Programme (3i S3): Konfiguration, Argumente für systemd-run, Erkennung des Dialogs."""
import os
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from onehumanity_os import portale as P

UID = 1001
ORDNER = "/var/lib/onehumanity-os/programme/portale"


def props(args):
    """-p-Werte eines systemd-run-Aufrufs (bis "--")."""
    vor = args[:args.index("--")]
    return [vor[i + 1] for i, a in enumerate(vor) if a == "-p"]


def setenv(args):
    vor = args[:args.index("--")]
    return dict(a[len("--setenv="):].split("=", 1) for a in vor if a.startswith("--setenv="))


def befehl(args):
    return args[args.index("--") + 1:]


class WaylandName(unittest.TestCase):
    def test_gueltig(self):
        for n in ("wayland-0", "wayland-1", "wayland-1234"):
            self.assertTrue(P.gueltiger_wayland_name(n), n)

    def test_ungueltig(self):
        for n in ("wayland-", "wayland-12345", "../wayland-1", "wayland-1/x", "wayland-1\n", "Wayland-1",
                  "wayland-1 /etc:/x", "/run/onehumanity-os/wayland-1", "", None, 1, b"wayland-1"):
            self.assertFalse(P.gueltiger_wayland_name(n), repr(n))


class Konfiguration(unittest.TestCase):
    def test_bus_conf_nur_eigene_dienste(self):
        text = P.bus_conf(ORDNER)
        wurzel = ET.fromstring(text)
        self.assertEqual(wurzel.findtext("type"), "session")
        self.assertEqual([e.text for e in wurzel.findall("listen")], ["unix:path=/run/onehumanity-os-portale/bus"])
        self.assertEqual([e.text for e in wurzel.findall("servicedir")], [ORDNER + "/dienste"])
        self.assertEqual([e.text for e in wurzel.findall("auth")], ["EXTERNAL"])
        for verboten in ("standard_session_servicedirs", "includedir", "include", "allow_anonymous", "user"):
            self.assertIsNone(wurzel.find(verboten), verboten)
        self.assertNotIn("tcp:", text)

    def test_dateien(self):
        d = P.dateien(ORDNER)
        self.assertEqual(set(d), {
            "bus.conf", "wayland",
            "dienste/org.freedesktop.portal.Desktop.service",
            "dienste/org.freedesktop.impl.portal.PermissionStore.service",
            "dienste/org.freedesktop.impl.portal.desktop.gtk.service",
            "konfig/xdg-desktop-portal/onehumanity-portals.conf",
            "konfig/gtk-3.0/settings.ini", "konfig/gtk-3.0/bookmarks", "konfig/glib-2.0/settings/keyfile"})
        self.assertEqual(d["wayland"], "")
        for pfad, text in d.items():
            self.assertFalse(pfad.startswith("/") or ".." in pfad.split("/"), pfad)
            if pfad.startswith("dienste/"):
                name = pfad[len("dienste/"):-len(".service")]
                self.assertEqual(text, "[D-BUS Service]\nName=%s\nExec=%s\n" % (name, dict(P.DIENSTE)[name]))
                self.assertTrue(dict(P.DIENSTE)[name].startswith("/usr/libexec/"))
        # Das Dokument-Portal startet nie im Bus (dort gälte NoNewPrivileges: kein FUSE)
        self.assertNotIn("Documents", " ".join(d))

    def test_nur_der_dateidialog(self):
        conf = P.dateien(ORDNER)["konfig/xdg-desktop-portal/onehumanity-portals.conf"]
        self.assertEqual(conf.splitlines(), ["[preferred]", "default=none",
                                             "org.freedesktop.impl.portal.FileChooser=gtk"])

    def test_dialog_merkt_sich_nichts(self):
        d = P.dateien(ORDNER)
        self.assertIn("gtk-recent-files-enabled=false", d["konfig/gtk-3.0/settings.ini"])
        self.assertIn("remember-recent-files=false", d["konfig/glib-2.0/settings/keyfile"])
        self.assertIn("startup-mode='cwd'", d["konfig/glib-2.0/settings/keyfile"])
        self.assertEqual(d["konfig/gtk-3.0/bookmarks"], "file:///home/one/Dateien/Eingang Eingang\n")

    def test_umgebung(self):
        env = P.umgebung(UID, ORDNER)
        self.assertEqual(env["XDG_RUNTIME_DIR"], "/run/user/1001")
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/run/onehumanity-os-portale/bus")
        self.assertEqual(env["WAYLAND_DISPLAY"], ORDNER + "/wayland")
        self.assertEqual(env["XDG_CONFIG_HOME"], ORDNER + "/konfig")
        self.assertEqual(env["HOME"], "/home/one/Dateien")
        self.assertEqual((env["LANG"], env["LOCPATH"]), ("de_DE.UTF-8", ORDNER + "/locale"))
        self.assertTrue(env["XDG_DATA_HOME"].startswith(P.LAUFZEIT + "/"))
        englisch = P.umgebung(UID, ORDNER, deutsch=False)
        self.assertEqual(englisch["LANG"], "C.UTF-8")
        self.assertNotIn("LOCPATH", englisch)

    def test_locale(self):
        self.assertEqual(P.locale_befehl(ORDNER),
                         ["/usr/bin/localedef", "-i", "de_DE", "-f", "UTF-8", ORDNER + "/locale/de_DE.UTF-8"])
        self.assertEqual(P.locale_dateien(ORDNER), (ORDNER + "/locale/de_DE.UTF-8/LC_CTYPE",
                                                    ORDNER + "/locale/de_DE.UTF-8/LC_MESSAGES/SYS_LC_MESSAGES"))


class Einheiten(unittest.TestCase):
    def test_bus(self):
        args = P.bus_befehl(UID, "onehumanity-os-headless.service", "wayland-1", ORDNER)
        self.assertEqual(args[0], "/usr/bin/systemd-run")
        self.assertIn("--unit=onehumanity-os-portale.service", args)
        self.assertIn("--uid=one", args)
        self.assertIn("--working-directory=/home/one/Dateien", args)
        p = props(args)
        for muss in ("Type=notify", "NoNewPrivileges=yes", "CapabilityBoundingSet=", "ProtectSystem=strict",
                     "ProtectHome=tmpfs", "PrivateNetwork=yes", "PrivateDevices=yes", "PrivateTmp=yes",
                     "RestrictAddressFamilies=AF_UNIX", "RestrictNamespaces=yes", "RestrictSUIDSGID=yes",
                     "BindPaths=/home/one/Dateien /run/user/1001",
                     "TemporaryFileSystem=/var/lib/onehumanity-os:ro",
                     "BindReadOnlyPaths=%s /run/onehumanity-os/wayland-1:%s/wayland" % (ORDNER, ORDNER),
                     "RuntimeDirectory=onehumanity-os-portale user/1001", "RuntimeDirectoryMode=0700",
                     "BindsTo=onehumanity-os-headless.service", "After=onehumanity-os-headless.service"):
            self.assertIn(muss, p)
        unsichtbar = [x for x in p if x.startswith("InaccessiblePaths=")]
        self.assertEqual(unsichtbar, ["InaccessiblePaths=-/run/onehumanity-os -/run/onehumanity-os-programme "
                                      "-/run/onehumanity-os-einstellungen"])
        self.assertEqual(befehl(args), ["/usr/bin/dbus-daemon", "--nofork", "--nopidfile",
                                        "--config-file=" + ORDNER + "/bus.conf"])
        self.assertEqual(setenv(args), P.umgebung(UID, ORDNER))
        for a in args:
            self.assertNotIn("\n", a)

    def test_bus_lehnt_fremde_werte_ab(self):
        with self.assertRaises(ValueError):
            P.bus_befehl(UID, "sshd.service", "wayland-1")
        for w in ("wayland-1 /etc/shadow:/x", "../x", None):
            with self.assertRaises(ValueError):
                P.bus_befehl(UID, "onehumanity-os-session.service", w)

    def test_dokument_portal_ohne_namespace(self):
        args = P.dok_befehl(UID)
        self.assertIn("--unit=onehumanity-os-dokumente.service", args)
        self.assertIn("--uid=one", args)
        p = props(args)
        self.assertIn("CapabilityBoundingSet=CAP_SYS_ADMIN CAP_DAC_READ_SEARCH", p)
        self.assertIn("ExecStopPost=-/usr/bin/fusermount3 -u -z /run/user/1001/doc", p)
        self.assertIn("BindsTo=onehumanity-os-portale.service", p)
        # NoNewPrivileges oder ein Namespace verhindern den Mount bzw. verstecken ihn
        for x in p:
            self.assertFalse(x.startswith(("NoNewPrivileges", "Protect", "Private", "Inaccessible", "BindPaths", "BindReadOnly",
                                           "TemporaryFileSystem", "ReadOnly", "ReadWrite", "RestrictNamespaces",
                                           "SystemCallFilter", "RootDirectory", "MountAPIVFS")), x)
        self.assertEqual(setenv(args), {"XDG_RUNTIME_DIR": "/run/user/1001",
                                        "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/onehumanity-os-portale/bus",
                                        "LANG": "C.UTF-8"})
        self.assertEqual(befehl(args), ["/usr/libexec/xdg-document-portal"])

    def test_stoppen_und_status(self):
        self.assertEqual(P.stopp_befehl(), ["/usr/bin/systemctl", "stop", "onehumanity-os-dokumente.service",
                                            "onehumanity-os-portale.service"])
        e = (P.EINHEIT_BUS, P.EINHEIT_DOK)
        self.assertEqual(P.aktiv_befehl(e), ["/usr/bin/systemctl", "is-active"] + list(e))
        self.assertEqual(P.aktiv("active\nactive\n", e), {P.EINHEIT_BUS: True, P.EINHEIT_DOK: True})
        self.assertEqual(P.aktiv("active\ninactive\n", e), {P.EINHEIT_BUS: True, P.EINHEIT_DOK: False})
        self.assertEqual(P.aktiv("active\n", e), {P.EINHEIT_BUS: True, P.EINHEIT_DOK: False})
        self.assertEqual(P.aktiv("", e), {P.EINHEIT_BUS: False, P.EINHEIT_DOK: False})


class Mount(unittest.TestCase):
    DOC = ("412 30 0:71 / /run/user/1001/doc rw,nosuid,nodev,relatime shared:225 - fuse.portal portal "
           "rw,user_id=1001,group_id=1001")

    def test_eingehaengt(self):
        andere = "30 1 0:25 / /run rw,nosuid,nodev shared:12 - tmpfs tmpfs rw,size=400000k,mode=755"
        self.assertTrue(P.eingehaengt(andere + "\n" + self.DOC + "\n", "/run/user/1001/doc"))
        self.assertFalse(P.eingehaengt(andere, "/run/user/1001/doc"))
        self.assertFalse(P.eingehaengt(self.DOC, "/run/user/1002/doc"))
        tmpfs = "413 30 0:72 / /run/user/1001/doc rw - tmpfs tmpfs rw"
        self.assertFalse(P.eingehaengt(tmpfs, "/run/user/1001/doc"))
        self.assertFalse(P.eingehaengt("", "/run/user/1001/doc"))
        self.assertFalse(P.eingehaengt("kaputt", "/run/user/1001/doc"))


class Dialog(unittest.TestCase):
    def test_cgroup(self):
        self.assertTrue(P.ist_dialog_cgroup("0::/system.slice/onehumanity-os-portale.service\n"))
        for nein in ("0::/system.slice/onehumanity-os-session.service/kern\n",
                     "0::/system.slice/onehumanity-os-portale.service/x\n",
                     "0::/system.slice/onehumanity-os-portale.service.x\n",
                     "0::/system.slice/web/tile-1.1\n", "", "kaputt"):
            self.assertFalse(P.ist_dialog_cgroup(nein), nein)

    def test_ist_dialog(self):
        proc = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, proc)
        for pid, text in ((10, "0::/system.slice/onehumanity-os-portale.service\n"),
                          (11, "0::/system.slice/onehumanity-os-session.service/kern\n")):
            os.mkdir(os.path.join(proc, str(pid)))
            with open(os.path.join(proc, str(pid), "cgroup"), "w") as f:
                f.write(text)
        self.assertTrue(P.ist_dialog(10, proc))
        self.assertFalse(P.ist_dialog(11, proc))
        self.assertFalse(P.ist_dialog(12, proc))           # Prozess schon weg
        for pid in (None, 0, -1, True, "10", 10.0):
            self.assertFalse(P.ist_dialog(pid, proc), repr(pid))


if __name__ == "__main__":
    unittest.main()
