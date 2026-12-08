"""3i S1: Programm-Dienst (root) – Einschalten, Ausschalten, Kennungen, globale Sperren, Flathub fest im Code.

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

from onehumanity_os import flathub
from onehumanity_os import programme_dienst as P

# overrides/global nach "flatpak override --system" mit GLOBAL (8.12. in der VM gelesen)
GLOBAL_AUS_DER_VM = """[Context]
shared=!network;!ipc;
sockets=!x11;!pulseaudio;!session-bus;!system-bus;!fallback-x11;!ssh-auth;!pcsc;!cups;!gpg-agent;!inherit-wayland-socket;
devices=dri;!all;!kvm;!shm;!input;!usb;
features=!devel;!multiarch;!bluetooth;!canbus;
filesystems=!host:reset;!host-etc;!host-os;!home;!host;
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
        self.halt = None                 # threading.Event: apt_installieren wartet darauf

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


class MitDienst(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ordner = os.path.join(self.tmp.name, "programme")
        os.mkdir(self.ordner)
        self.sys = FalschesSystem(self.tmp.name)
        self.d = P.Dienst(system=self.sys, zustand_ordner=self.ordner)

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
        self.assertEqual(st, {"zustand": "aus", "vorgang": None, "schritt": None, "fehler": None, "programme": 0})

    def test_ablauf(self):
        st = self.einschalten()
        self.assertEqual(st["zustand"], "an")
        self.assertIsNone(st["fehler"])
        namen = [a[0] for a in self.sys.aufrufe]
        # Reihenfolge: merken, Listen, Pakete, Flathub, Sperren
        for vorher, nachher in (("apt_update", "apt_installieren"), ("apt_installieren", "flathub_einrichten"),
                                ("flathub_einrichten", "sperren")):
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
        self.assertEqual(st, {"zustand": "aus", "vorgang": None, "schritt": None, "fehler": None, "programme": 0})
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
        self.befehl("ausschalten", auch_programme=True)
        self.fertig()
        self.assertEqual(gesehen, ["paketlisten", "pakete", "flathub", "rechte", "programme_entfernen",
                                   "pakete_entfernen", "nutzer_entfernen"])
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

    def test_an_kommt_mit_s2(self):
        self.einschalten()
        a = self.befehl("installieren", kennung="org.gimp.GIMP")
        self.assertEqual(a["code"], "not_available")
        self.assertIn("S2", a["meldung"])

    def test_nichts_am_system(self):
        self.befehl("installieren", kennung="org.gimp.GIMP")
        self.assertEqual([a for a in self.sys.aufrufe if a[0] != "pakete"], [])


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
            (0, "org.gimp.GIMP/aarch64/stable\nruntime/org.gnome.Platform/aarch64/48\n")]
        s.alle_programme_entfernen()
        self.assertEqual(s.run.aufrufe[-1], [P.FLATPAK, "uninstall", "--system", "--all", "--noninteractive", "-y"])

    def test_ordner_loeschen_folgt_keinem_link(self):
        ziel = os.path.join(self.tmp.name, "wichtig")
        os.mkdir(ziel)
        open(os.path.join(ziel, "datei"), "w").close()
        os.makedirs(self.fp)
        os.symlink(ziel, os.path.join(self.fp, "link"))
        self.system(Lauf()).flatpak_ordner_loeschen()
        self.assertFalse(os.path.exists(self.fp))
        self.assertTrue(os.path.exists(os.path.join(ziel, "datei")))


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
