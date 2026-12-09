"""Desktop-Programme im Daemon (3i S1, S2, S3): Befehle, Rollen, Stand mit Gedächtnis, Weitergabe an den Programm-Dienst,
Prüfung seiner Antworten, Daten der Programme in ~/.var/app; Portale beim Start der Sitzung und nach dem Einschalten."""
import json
import os
import re
import tempfile
import unittest

from onehumanity_os import commands, server
from onehumanity_os import programme as PR
from onehumanity_os.core import ApiError
from onehumanity_os.einstellungen import _CODES, dienst_befehl
from tests.unit.test_core import Base

AUS = {"zustand": "aus", "vorgang": None, "schritt": None, "fehler": None, "programme": 0, "liste": [], "kennung": None}
AN = {"zustand": "an", "vorgang": None, "schritt": None, "fehler": None, "programme": 0, "liste": [], "kennung": None}
K = "org.gnome.Calculator"
LEER = {"netz": False, "geteilt": [], "sockets": [], "geraete": [], "features": [], "dateien": [], "session_bus": [],
        "system_bus": []}
RECHTE = {"kennung": K,
          "angefordert": dict(LEER, netz=True, geteilt=["ipc", "network"], sockets=["wayland", "x11"],
                              geraete=["all"], dateien=["host:ro"], session_bus=["org.example.Foo"]),
          "wirksam": dict(LEER, sockets=["wayland"], geraete=["dri"])}


class FalscherDienst:
    """Antwortet wie der Programm-Dienst (nur das, was der Daemon davon sieht)."""

    def __init__(self, stand=None):
        self.stand = dict(stand or AUS)
        self.aufrufe = []
        self.bei_status = None       # läuft während einer Status-Anfrage (Wettlauf mit einem Befehl)
        self.installiert = set()
        self.rechte = RECHTE

    def __call__(self, befehl, args=None):
        self.aufrufe.append((befehl, args))
        if befehl == "status":
            antwort = dict(self.stand)
            if self.bei_status is not None:
                f, self.bei_status = self.bei_status, None
                f()
            return antwort
        if befehl == "einschalten":
            self.stand = dict(AUS, vorgang="einschalten", schritt="paketlisten", programme=None, liste=None)
            return {"gestartet": "einschalten"}
        if befehl == "ausschalten":
            self.stand = dict(AN, vorgang="ausschalten", schritt="pakete_entfernen", programme=None, liste=None)
            return {"gestartet": "ausschalten"}
        if self.stand["zustand"] != "an":
            raise ApiError(409, "disabled", "Desktop-Programme sind ausgeschaltet")
        if befehl == "portale":
            return {"laeuft": True, "gestartet": True}
        k = (args or {}).get("kennung")
        if befehl == "installieren":
            self.stand = dict(AN, vorgang="installieren", schritt="pruefen", programme=None, liste=None, kennung=k)
            return {"gestartet": "installieren"}
        if k not in self.installiert:
            raise ApiError(404, "not_found", "Programm nicht installiert")
        if befehl == "entfernen":
            self.stand = dict(AN, vorgang="entfernen", schritt="programm_entfernen", programme=None, liste=None,
                              kennung=k)
            return {"gestartet": "entfernen"}
        if befehl == "rechte":
            return self.rechte
        if befehl == "netz":
            return {"kennung": k, "netz": args["an"]}
        raise AssertionError(befehl)

    def anzahl(self, befehl):
        return sum(1 for b, _a in self.aufrufe if b == befehl)


class Stand(unittest.TestCase):
    def setUp(self):
        self.dienst = FalscherDienst()
        self.p = PR.Programme(dienst=self.dienst)

    def test_gemerkt_ohne_vorgang(self):
        self.assertEqual(self.p.status(), AUS)
        self.assertEqual(self.p.status(), AUS)
        self.assertEqual(self.dienst.anzahl("status"), 1)      # die Seite fragt alle 10 s: der Dienst schläft weiter

    def test_waehrend_eines_vorgangs_jedes_mal(self):
        self.assertEqual(self.p.einschalten(), {"gestartet": "einschalten"})
        for _ in range(3):
            self.assertEqual(self.p.status()["vorgang"], "einschalten")
        self.assertEqual(self.dienst.anzahl("status"), 3)
        self.dienst.stand = dict(AN)                           # fertig
        self.assertEqual(self.p.status(), AN)
        self.assertEqual(self.p.status(), AN)
        self.assertEqual(self.dienst.anzahl("status"), 4)

    def test_jeder_befehl_vergisst(self):
        self.p.status()
        self.p.ausschalten(True)
        self.p.status()
        self.assertEqual(self.dienst.anzahl("status"), 2)
        self.dienst.stand = dict(AN)
        with self.assertRaises(ApiError):
            self.p.entfernen("org.gnome.Calculator")          # auch ein abgelehnter Befehl (nicht installiert)
        self.p.status()
        self.assertEqual(self.dienst.anzahl("status"), 3)

    def test_alter_stand_nach_befehl_nicht_gemerkt(self):
        # Status-Anfrage läuft, währenddessen schaltet jemand ein: die alte Antwort darf nicht hängen bleiben
        self.dienst.bei_status = self.p.einschalten
        self.assertEqual(self.p.status(), AUS)
        self.assertEqual(self.p.status()["vorgang"], "einschalten")
        self.assertEqual(self.dienst.anzahl("status"), 2)

    def test_dienst_fehlt(self):
        def weg(befehl, args=None):
            raise ApiError(503, "service_unavailable", "Programm-Dienst nicht erreichbar")
        p = PR.Programme(dienst=weg)
        with self.assertRaises(ApiError) as e:
            p.status()
        self.assertEqual(e.exception.status, 503)

    def test_antwort_geprueft(self):
        gut = dict(AN, programme=2, schritt=None, fehler="x" * 900)
        self.assertEqual(len(PR._stand_pruefen(gut)["fehler"]), PR.MAX_TEXT)
        self.assertEqual(PR._stand_pruefen(dict(AUS, extra="<b>")), AUS)        # nur bekannte Felder
        self.assertEqual(PR._stand_pruefen(dict(AN, vorgang="installieren", kennung=K, liste=None, programme=None)),
                         dict(AN, vorgang="installieren", kennung=K, liste=None, programme=None))
        alt = {k: v for k, v in AN.items() if k not in ("liste", "kennung")}           # Dienst von S1
        self.assertEqual(PR._stand_pruefen(alt), dict(AN, liste=None))
        for schlecht in (None, [], dict(AUS, zustand="kaputt"), dict(AUS, vorgang="rm"), dict(AUS, programme=True),
                         dict(AUS, programme=-1), dict(AUS, programme="3"), dict(AUS, fehler=5),
                         dict(AUS, schritt="x" * 41), dict(AUS, schritt="päckchen"), dict(AUS, kennung="org.foo"),
                         dict(AUS, kennung=["x"]), dict(AUS, liste="org.a.B"), dict(AUS, liste=["org.a.B", "../x.y.z"]),
                         dict(AUS, liste=["a.b.c%d" % i for i in range(PR.MAX_PROGRAMME + 1)])):
            with self.assertRaises(ApiError, msg=schlecht) as e:
                PR._stand_pruefen(schlecht)
            self.assertEqual(e.exception.code, "bad_service_reply")

    def test_ausschalten_reicht_bool_weiter(self):
        self.p.ausschalten(False)
        self.assertIn(("ausschalten", {"auch_programme": False}), self.dienst.aufrufe)


class ProgrammBefehle(unittest.TestCase):
    def setUp(self):
        self.dienst = FalscherDienst()
        self.p = PR.Programme(dienst=self.dienst)

    def test_option_aus_lehnt_alles_ab(self):
        for f in (self.p.installieren, self.p.entfernen, self.p.start, self.p.rechte,
                  lambda k: self.p.netz_erlauben(k, True)):
            with self.assertRaises(ApiError) as e:
                f("org.gnome.Calculator")
            self.assertEqual((e.exception.status, e.exception.code), (409, "disabled"))

    def test_nicht_installiert(self):
        self.dienst.stand = dict(AN)
        for f in (self.p.entfernen, self.p.rechte, lambda k: self.p.netz_erlauben(k, True)):
            with self.assertRaises(ApiError) as e:
                f(K)
            self.assertEqual((e.exception.status, e.exception.code), (404, "not_found"))

    def test_kennung_vor_dem_dienst(self):
        for f in (self.p.installieren, self.p.entfernen, self.p.start, self.p.rechte,
                  lambda k: self.p.netz_erlauben(k, True)):
            for kennung in ("gimp", "../org.x.Y", "org.gnome.Calculator --system", "org..x", "org.x.Y\n"):
                with self.assertRaises(ApiError) as e:
                    f(kennung)
                self.assertEqual(e.exception.code, "bad_params")
        self.assertEqual(self.dienst.aufrufe, [])

    def test_installieren_geht_an_den_dienst(self):
        with self.assertRaises(ApiError):
            self.p.installieren(K)
        self.assertEqual(self.dienst.aufrufe, [("installieren", {"kennung": K})])
        self.dienst.stand = dict(AN)
        self.assertEqual(self.p.installieren(K), {"gestartet": "installieren"})
        st = self.p.status()
        self.assertEqual((st["vorgang"], st["kennung"], st["liste"]), ("installieren", K, None))

    def test_rechte_geprueft(self):
        self.dienst.stand = dict(AN)
        self.dienst.installiert.add(K)
        self.assertEqual(self.p.rechte(K), RECHTE)
        for schlecht in (None, [], dict(RECHTE, kennung="org.anders.App"), dict(RECHTE, wirksam=None),
                         dict(RECHTE, wirksam=dict(LEER, netz="ja")), dict(RECHTE, wirksam=dict(LEER, extra=[])),
                         dict(RECHTE, wirksam={k: v for k, v in LEER.items() if k != "dateien"}),
                         dict(RECHTE, angefordert=dict(LEER, dateien="host")),
                         dict(RECHTE, angefordert=dict(LEER, dateien=["<b>\n"])),
                         dict(RECHTE, angefordert=dict(LEER, dateien=["xdg-music/\u202eevil"])),
                         dict(RECHTE, angefordert=dict(LEER, dateien=[""])),
                         dict(RECHTE, angefordert=dict(LEER, dateien=["x"] * (PR.MAX_RECHTE + 1)))):
            self.dienst.rechte = schlecht
            with self.assertRaises(ApiError, msg=schlecht) as e:
                self.p.rechte(K)
            self.assertEqual(e.exception.code, "bad_service_reply")
        self.dienst.rechte = dict(RECHTE, extra="<script>")
        self.assertEqual(self.p.rechte(K), RECHTE)                   # nur bekannte Felder
        mit_umlaut = dict(RECHTE, angefordert=dict(LEER, dateien=["xdg-music/Música:ro"]))
        self.dienst.rechte = mit_umlaut
        self.assertEqual(self.p.rechte(K)["angefordert"]["dateien"], ["xdg-music/Música:ro"])

    def test_netz(self):
        self.dienst.stand = dict(AN)
        self.dienst.installiert.add(K)
        self.assertEqual(self.p.netz_erlauben(K, True), {"kennung": K, "netz": True})
        self.assertEqual(self.p.netz_erlauben(K, False), {"kennung": K, "netz": False})
        self.assertEqual(self.dienst.aufrufe[-1], ("netz", {"kennung": K, "an": False}))


class Daten(unittest.TestCase):
    """~/.var/app/<kennung>: gehört one, der Dienst sieht es nicht; der Daemon löscht es beim Entfernen."""

    def test_ordner_im_system(self):
        """~/.var ist ein eigener beschreibbarer Bereich wie ~/Dateien (flatpak legt dort ~/.var/app/<id> an; das
        Home gehört root): one:one 0700, eigener Mount noexec,nosuid,nodev, für den Daemon beschreibbar (er löscht
        dort, S4 startet flatpak aus ihm), install.sh gibt ihn nie root."""
        repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

        def lies(*teile):
            with open(os.path.join(repo, *teile), encoding="utf-8") as f:
                return f.read()
        install = lies("vm", "install.sh")
        self.assertIn('install -d -o one -g one -m 0700 "$H/Dateien" "$H/.local/state/onehumanity-os" "$H/.cache" '
                      '"$H/.var"\n', install)
        self.assertIn('echo "$H/.var $H/.var none bind,noexec,nosuid,nodev 0 0" >> /etc/fstab', install)
        self.assertIn("-not -name .var", install)
        self.assertIn('"$H/.cache" "$H/.var"; do\n  mountpoint -q "$m" || mount "$m"', install)
        for unit in ("onehumanity-os-session.service", "onehumanity-os-headless.service"):
            zeilen = lies("systemd", unit).splitlines()
            rw = [w for z in zeilen if z.startswith("ReadWritePaths=") for w in z.split("=", 1)[1].split()]
            self.assertIn("-/home/one/.var", rw, unit)
            self.assertTrue(any(z.startswith("NoExecPaths=/home ") for z in zeilen), unit)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.daten = os.path.join(self.tmp.name, "home", ".var", "app")
        self.fremd = os.path.join(self.tmp.name, "fremd")
        for k in (K, "org.other.App"):
            os.makedirs(os.path.join(self.daten, k, "config"))
            with open(os.path.join(self.daten, k, "config", "x"), "w") as f:
                f.write("x")
        os.makedirs(self.fremd)
        open(os.path.join(self.fremd, "bleibt"), "w").close()
        os.symlink(self.fremd, os.path.join(self.daten, "org.evil.Link"))
        os.makedirs(os.path.join(self.daten, "kein-programm"))
        self.dienst = FalscherDienst(AN)
        self.p = PR.Programme(dienst=self.dienst, daten_ordner=self.daten)

    def test_entfernen_loescht_nur_seine_daten(self):
        self.dienst.installiert.add(K)
        self.assertEqual(self.p.entfernen(K), {"gestartet": "entfernen"})
        self.assertEqual(sorted(os.listdir(self.daten)), ["kein-programm", "org.evil.Link", "org.other.App"])

    def test_abgelehnt_bleiben_die_daten(self):
        with self.assertRaises(ApiError):
            self.p.entfernen(K)                                    # nicht installiert
        self.dienst.stand = dict(AUS)
        self.dienst.installiert.add(K)
        with self.assertRaises(ApiError):
            self.p.entfernen(K)                                    # aus
        self.assertIn(K, os.listdir(self.daten))

    def test_link_wird_nicht_verfolgt(self):
        self.dienst.installiert.add("org.evil.Link")
        self.p.entfernen("org.evil.Link")
        self.assertNotIn("org.evil.Link", os.listdir(self.daten))
        self.assertEqual(os.listdir(self.fremd), ["bleibt"])

    def test_ausschalten_mit_programmen(self):
        self.p.ausschalten(False)
        self.assertEqual(len(os.listdir(self.daten)), 4)
        self.dienst.stand = dict(AN)
        self.p.ausschalten(True)
        self.assertEqual(os.listdir(self.daten), ["kein-programm"])
        self.assertEqual(os.listdir(self.fremd), ["bleibt"])

    def test_ohne_ordner(self):
        p = PR.Programme(dienst=FalscherDienst(AN), daten_ordner=os.path.join(self.tmp.name, "gibts-nicht"))
        self.assertEqual(p.ausschalten(True), {"gestartet": "ausschalten"})


class Registry(Base):
    def setUp(self):
        super().setUp()
        self.dienst = FalscherDienst()
        self.reg = commands.build(self.core, None, None, programme=PR.Programme(dienst=self.dienst))

    def test_befehle(self):
        namen = set(self.reg.names())
        self.assertTrue({"programme.status", "programme.einschalten", "programme.ausschalten", "programm.installieren",
                         "programm.entfernen", "programm.oeffnen", "programm.rechte",
                         "programm.netz_erlauben"} <= namen)

    def test_aufrufe(self):
        self.assertEqual(self.reg.call("programme.status")["ergebnis"], AUS)
        self.assertEqual(self.reg.call("programme.einschalten")["ergebnis"], {"gestartet": "einschalten"})
        self.reg.call("programme.ausschalten", {"auch_programme": "ja"})
        self.assertIn(("ausschalten", {"auch_programme": True}), self.dienst.aufrufe)
        self.reg.call("programme.ausschalten", {"auch_programme": "nein"})
        self.assertIn(("ausschalten", {"auch_programme": False}), self.dienst.aufrufe)
        for falsch in ({}, {"auch_programme": True}, {"auch_programme": "an"}):
            with self.assertRaises(ApiError):
                self.reg.call("programme.ausschalten", falsch)

    def test_option_aus_installieren_abgelehnt(self):
        with self.assertRaises(ApiError) as e:
            self.reg.call("programm.installieren", {"kennung": "org.gnome.Calculator"})
        self.assertEqual((e.exception.status, e.exception.code), (409, "disabled"))
        with self.assertRaises(ApiError) as e:
            self.reg.call("programm.netz_erlauben", {"kennung": "org.gnome.Calculator", "an": "an"})
        self.assertEqual(e.exception.code, "disabled")

    def test_ohne_programme(self):
        reg = commands.build(self.core, None, None)
        with self.assertRaises(ApiError) as e:
            reg.call("programme.status")
        self.assertEqual(e.exception.status, 501)


class Rollen(unittest.TestCase):
    def test_einstellungen_nur_die_option(self):
        self.assertTrue({"programme.status", "programme.einschalten", "programme.ausschalten"}
                        <= server.EINSTELLUNGEN_BEFEHLE)
        # Programme installiert und öffnet später der Store (3j), nicht die Einstellungs-Kachel
        for rolle, befehle in (("einstellungen", server.EINSTELLUNGEN_BEFEHLE), ("store", server.STORE_BEFEHLE),
                               ("dateien", server.DATEIEN_BEFEHLE), ("inbox", server.INBOX_BEFEHLE),
                               ("notizen", server.NOTIZEN_BEFEHLE)):
            self.assertEqual([b for b in befehle if b.startswith("programm.")], [], rolle)
        for rolle, befehle in (("store", server.STORE_BEFEHLE), ("dateien", server.DATEIEN_BEFEHLE),
                               ("inbox", server.INBOX_BEFEHLE), ("notizen", server.NOTIZEN_BEFEHLE)):
            self.assertEqual([b for b in befehle if b.startswith("programme.")], [], rolle)

    def test_codes_des_dienstes(self):
        self.assertEqual(_CODES["disabled"], 409)
        self.assertEqual(_CODES["busy"], 409)
        self.assertEqual(_CODES["not_found"], 404)
        self.assertEqual(_CODES["not_supported"], 422)


class Portale(unittest.TestCase):
    """S3: Der Daemon bittet den Dienst um die Portale, wenn die Option an ist: beim Start der Sitzung und nach dem
    Einschalten."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.tmp)
        self.zustand = os.path.join(self.tmp, "zustand.json")
        self.d = FalscherDienst()
        self.nebenher = []           # (Name, Funktion), die Programme nebenher starten würde
        self.schlaf = []
        self.p = PR.Programme(dienst=self.d, daten_ordner=self.tmp, wayland=lambda: "wayland-1",
                              zustand_datei=self.zustand, hintergrund=lambda fn, name: self.nebenher.append((name, fn)),
                              schlafen=self.schlaf.append)

    def datei(self, inhalt):
        with open(self.zustand, "w") as f:
            f.write(inhalt if isinstance(inhalt, str) else json.dumps(inhalt))

    def nebenher_laufen(self):
        while self.nebenher:
            self.nebenher.pop(0)[1]()

    def portale_aufrufe(self):
        return [a for b, a in self.d.aufrufe if b == "portale"]

    def test_option_aus_der_datei(self):
        self.assertFalse(self.p.option_an())                  # keine Datei: aus
        for inhalt, an in (({"an": True, "vorher": []}, True), ({"an": False}, False), ("kaputt", False),
                           ([True], False), ({"an": "ja"}, False)):
            self.datei(inhalt)
            self.assertIs(self.p.option_an(), an, inhalt)
        self.assertEqual(self.d.aufrufe, [])                  # der Dienst schläft weiter

    def test_beim_start(self):
        self.d.stand = dict(AN)
        self.datei({"an": True})
        self.p.beim_start()
        self.assertEqual([n for n, _f in self.nebenher], ["portale"])
        self.nebenher_laufen()
        self.assertEqual(self.portale_aufrufe(), [{"an": True, "wayland": "wayland-1"}])

    def test_beim_start_option_aus(self):
        self.datei({"an": False})
        self.p.beim_start()
        self.assertEqual(self.nebenher, [])
        self.assertEqual(self.d.aufrufe, [])

    def test_ohne_wayland_keine_portale(self):
        self.datei({"an": True})
        p = PR.Programme(dienst=self.d, daten_ordner=self.tmp, zustand_datei=self.zustand,
                         hintergrund=lambda fn, name: self.nebenher.append((name, fn)))
        p.beim_start()
        p.einschalten()
        self.assertEqual(self.nebenher, [])
        self.assertFalse(p.portale_starten())

    def test_nach_dem_einschalten(self):
        self.p.einschalten()
        self.assertEqual([n for n, _f in self.nebenher], ["portale-nach-einschalten"])
        fertig = [dict(AN)]

        def status_fertig():                                  # beim zweiten Blick ist das Einschalten durch
            self.d.stand = fertig.pop() if fertig else self.d.stand
        self.d.bei_status = lambda: self.d.__setattr__("bei_status", status_fertig)
        self.nebenher_laufen()
        self.assertEqual(self.portale_aufrufe(), [{"an": True, "wayland": "wayland-1"}])
        self.assertGreaterEqual(self.d.anzahl("status"), 2)
        self.assertTrue(all(t == PR.TAKT_EINSCHALTEN_S for t in self.schlaf))

    def test_einschalten_gescheitert_keine_portale(self):
        self.p.einschalten()
        self.d.stand = dict(AUS, fehler="Paketlisten nicht geladen")
        self.nebenher_laufen()
        self.assertEqual(self.portale_aufrufe(), [])

    def test_schon_an(self):
        aufrufe = []

        def dienst(befehl, args=None):
            aufrufe.append(befehl)
            return {"gestartet": None} if befehl == "einschalten" else {"laeuft": True, "gestartet": False}
        p = PR.Programme(dienst=dienst, daten_ordner=self.tmp, wayland=lambda: "wayland-1",
                         hintergrund=lambda fn, name: fn())
        p.einschalten()
        self.assertEqual(aufrufe, ["einschalten", "portale"])

    def test_fehler_und_falsche_antworten_still(self):
        for antwort in (ApiError(409, "disabled", "aus"), ApiError(503, "service_unavailable", "weg"),
                        {"laeuft": "ja"}, None, ["laeuft"]):
            def dienst(befehl, args=None, a=antwort):
                if isinstance(a, Exception):
                    raise a
                return a
            p = PR.Programme(dienst=dienst, daten_ordner=self.tmp, wayland=lambda: "wayland-1")
            self.assertFalse(p.portale_starten(), antwort)

    def test_zeitgrenze_des_dienstes(self):
        self.assertGreaterEqual(PR.TIMEOUT_PORTALE_S, 30)     # Locale beim ersten Mal, Bus, Mount


MPV = """[Desktop Entry]
Type=Application
Name=mpv Media Player
Name[de]=mpv-Medienwiedergabe
Exec=mpv --player-operation-mode=pseudo-gui -- %U

[Desktop Action neu]
Name[de_DE]=Falsche Gruppe
"""


FLATPAK_EXEC = ("Exec=/usr/bin/flatpak run --branch=stable --arch=x86_64 --command=mpv --file-forwarding io.mpv.Mpv "
                "--player-operation-mode=pseudo-gui -- @@u %U @@")


class DesktopStart(unittest.TestCase):
    """S4: aus der Exec-Zeile, die flatpak beim Installieren schreibt, nur Befehl und Argumente für das Programm."""

    def start(self, exec_zeile, kennung="io.mpv.Mpv"):
        return PR.desktop_start("[Desktop Entry]\nName=x\n" + exec_zeile + "\n", kennung)

    def test_mpv(self):
        self.assertEqual(self.start(FLATPAK_EXEC), {"kommando": "mpv",
                                                    "args": ["--player-operation-mode=pseudo-gui", "--"]})

    def test_standard(self):
        standard = {"kommando": None, "args": []}
        for z in ("Exec=mpv --player-operation-mode=pseudo-gui -- %U",           # nicht umgeschrieben
                  "Exec=/usr/bin/flatpak run io.mpv.Mpv.Andere --x",                # andere Kennung
                  "Exec=/usr/bin/flatpak run --filesystem=host io.mpv.Mpv",         # fremde Option
                  "Exec=/usr/bin/flatpak run --command=sh --socket=x11 io.mpv.Mpv",
                  "Exec=/usr/bin/flatpak info io.mpv.Mpv",
                  "Exec=/usr/bin/flatpak run --command=../../bin/sh io.mpv.Mpv",    # Befehl
                  "Exec=/usr/bin/flatpak run --command=a;b io.mpv.Mpv",
                  'Exec=/usr/bin/flatpak run io.mpv.Mpv "offen',                    # Anführungszeichen offen
                  "Exec=/usr/bin/flatpak run io.mpv.Mpv a\\nb",                     # Steuerzeichen
                  "Exec=/usr/bin/flatpak run io.mpv.Mpv --x=%z",                     # unbekannter Feldcode
                  "Exec=/usr/bin/flatpak run io.mpv.Mpv " + "x" * 257,
                  "Exec=/usr/bin/flatpak run io.mpv.Mpv " + " ".join(["a"] * 17),
                  "Exec=", "Name=ohne"):
            self.assertEqual(self.start(z), standard, z)
        self.assertEqual(PR.desktop_start(None, "io.mpv.Mpv"), standard)

    def test_ohne_feldcodes_und_weiterleitung(self):
        self.assertEqual(self.start("Exec=/usr/bin/flatpak run --file-forwarding io.mpv.Mpv %F a @@f %f @@ b %i %%x"),
                         {"kommando": None, "args": ["a", "b", "%x"]})

    def test_anfuehrungszeichen(self):
        self.assertEqual(self.start('Exec=flatpak run --command=/app/bin/mpv io.mpv.Mpv "a b" "c\\\\\\\\d" x\\sy'),
                         {"kommando": "/app/bin/mpv", "args": ["a b", "c\\d", "x", "y"]})

    def test_erste_exec_der_gruppe(self):
        text = ("[Desktop Action neu]\nExec=/usr/bin/flatpak run io.mpv.Mpv --falsch\n[Desktop Entry]\n"
                + FLATPAK_EXEC + "\nExec=/usr/bin/flatpak run io.mpv.Mpv --zweite\n")
        self.assertEqual(PR.desktop_start(text, "io.mpv.Mpv")["args"], ["--player-operation-mode=pseudo-gui", "--"])


class SperrenVerletzt(unittest.TestCase):
    def test_gesperrt(self):
        self.assertEqual(PR.sperren_verletzt(RECHTE["wirksam"]), [])
        self.assertEqual(PR.sperren_verletzt(LEER), [])

    def test_verstoesse(self):
        alles = dict(LEER, netz=True, geteilt=["ipc", "network"], sockets=["wayland", "x11"], geraete=["dri", "kvm"],
                     features=["bluetooth"], dateien=["xdg-download"], session_bus=["org.freedesktop.portal.X", "a.b"],
                     system_bus=["org.freedesktop.login1"])
        self.assertEqual(PR.sperren_verletzt(alles), ["dateien", "sockets", "geraete", "geteilt", "features",
                                                       "session_bus", "system_bus"])


class DesktopName(unittest.TestCase):
    """S4: Name eines Programms aus seiner Desktop-Datei (von Flathub, nicht vertrauenswürdig)."""

    def test_deutsch_zuerst(self):
        self.assertEqual(PR.desktop_name(MPV), "mpv-Medienwiedergabe")
        self.assertEqual(PR.desktop_name("[Desktop Entry]\nName=A\nName[de]=B\nName[de_DE]=C\n"), "C")
        self.assertEqual(PR.desktop_name("[Desktop Entry]\nName[fr]=Lecteur\nName=Player\n"), "Player")

    def test_nur_die_gruppe_desktop_entry(self):
        self.assertEqual(PR.desktop_name("Name=Davor\n[Desktop Entry]\nName=Drin\n[Andere]\nName[de]=Danach\n"),
                         "Drin")
        self.assertIsNone(PR.desktop_name("[Desktop Action x]\nName=Aktion\n"))
        self.assertIsNone(PR.desktop_name("Name=ohne Gruppe\n"))

    def test_der_erste_gilt(self):
        self.assertEqual(PR.desktop_name("[Desktop Entry]\nName=Erst\nName=Zweit\n"), "Erst")

    def test_escapes_und_steuerzeichen(self):
        self.assertEqual(PR.desktop_name("[Desktop Entry]\nName=a\\sb\\nc\\td\\\\se\n"), "a b c d\\se")
        self.assertEqual(PR.desktop_name("[Desktop Entry]\nName=Bild‮betrachter\u0007   neu\n"),
                         "Bild betrachter neu")
        self.assertEqual(PR.desktop_name("[Desktop Entry]\nName=x\\"), "x\\")   # Escape am Ende bleibt

    def test_laenge_und_leer(self):
        self.assertEqual(len(PR.desktop_name("[Desktop Entry]\nName=" + "w" * 500 + "\n")), PR.MAX_NAME)
        self.assertIsNone(PR.desktop_name("[Desktop Entry]\nName=  ​ \n"))
        self.assertEqual(PR.desktop_name("[Desktop Entry]\nName[de]=\nName=Ersatz\n"), "Ersatz")
        for kaputt in (None, b"[Desktop Entry]\nName=x", 5, ""):
            self.assertIsNone(PR.desktop_name(kaputt))


class DesktopLesen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.tmp)

    def pfad(self, name, inhalt=None):
        p = os.path.join(self.tmp, name)
        if inhalt is not None:
            with open(p, "wb") as f:
                f.write(inhalt)
        return p

    def test_datei(self):
        self.assertEqual(PR.desktop_lesen(self.pfad("a.desktop", MPV.encode())), MPV)
        self.assertEqual(PR.desktop_lesen(self.pfad("b.desktop", b"Name=\xff\n")), "Name=�\n")

    def test_zu_gross(self):
        self.assertIsNotNone(PR.desktop_lesen(self.pfad("genau", b"x" * PR.MAX_DESKTOP)))
        self.assertIsNone(PR.desktop_lesen(self.pfad("gross", b"x" * (PR.MAX_DESKTOP + 1))))

    def test_nur_regulaere_dateien(self):
        self.assertIsNone(PR.desktop_lesen(self.pfad("fehlt")))
        self.assertIsNone(PR.desktop_lesen(self.tmp))                          # Ordner
        fifo = self.pfad("pipe")
        os.mkfifo(fifo)
        self.assertIsNone(PR.desktop_lesen(fifo))                              # hält nicht fest
        os.symlink(fifo, self.pfad("link-auf-pipe"))
        self.assertIsNone(PR.desktop_lesen(self.pfad("link-auf-pipe")))
        os.symlink(self.pfad("echt", b"Name=x\n"), self.pfad("link"))
        self.assertEqual(PR.desktop_lesen(self.pfad("link")), "Name=x\n")     # flatpak verlinkt current/active


class ProgrammListe(unittest.TestCase):
    """S4: installierte Programme mit Namen (Suche, Leiste) und die Prüfung vor dem Öffnen."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.tmp)
        self.apps = os.path.join(self.tmp, "app")
        self.zustand = os.path.join(self.tmp, "zustand.json")
        self.d = FalscherDienst()
        self.neu()

    def neu(self):
        """Neuer Daemon (vergisst den Stand; im Betrieb ändert ihn nur ein Befehl über den Daemon)."""
        self.p = PR.Programme(dienst=self.d, daten_ordner=self.tmp, zustand_datei=self.zustand, apps_ordner=self.apps,
                              wayland=lambda: "wayland-1", hintergrund=lambda fn, name: None)

    def an(self, *installiert):
        with open(self.zustand, "w") as f:
            json.dump({"an": True}, f)
        self.d.stand = dict(AN, programme=len(installiert), liste=sorted(installiert))
        self.d.installiert = set(installiert)
        self.neu()

    def desktop(self, kennung, inhalt):
        ordner = os.path.join(self.apps, kennung, "current", "active", "export", "share", "applications")
        os.makedirs(ordner)
        with open(os.path.join(ordner, kennung + ".desktop"), "w") as f:
            f.write(inhalt)

    def test_option_aus_weckt_den_dienst_nicht(self):
        self.assertEqual(self.p.liste(), [])
        self.assertEqual(self.d.aufrufe, [])

    def test_liste_mit_namen(self):
        self.an("io.mpv.Mpv", K)
        self.desktop("io.mpv.Mpv", MPV)
        self.assertEqual(self.p.liste(), [{"kennung": "io.mpv.Mpv", "titel": "mpv-Medienwiedergabe"},
                                          {"kennung": K, "titel": K}])                 # ohne Desktop-Datei
        self.p.liste()
        self.assertEqual(self.d.anzahl("status"), 1)                                   # Stand und Namen gemerkt

    def test_name_bis_zum_naechsten_befehl_gemerkt(self):
        self.an("io.mpv.Mpv")
        self.assertIsNone(self.p.titel("io.mpv.Mpv"))
        self.desktop("io.mpv.Mpv", MPV)
        self.assertIsNone(self.p.titel("io.mpv.Mpv"))                                  # gemerkt
        self.p.netz_erlauben("io.mpv.Mpv", True)                                       # ein Befehl vergisst
        self.assertEqual(self.p.titel("io.mpv.Mpv"), "mpv-Medienwiedergabe")

    def test_ungueltige_kennung_liest_nichts(self):
        self.an()
        for k in ("../etc", "io.mpv.Mpv/../../x", "", None, "a" * 300):
            self.assertIsNone(self.p.titel(k))

    def test_start(self):
        with self.assertRaises(ApiError) as e:
            self.p.start("io.mpv.Mpv")
        self.assertEqual((e.exception.status, e.exception.code), (409, "disabled"))
        self.an(K)
        with self.assertRaises(ApiError) as e:
            self.p.start("io.mpv.Mpv")
        self.assertEqual((e.exception.status, e.exception.code), (404, "not_found"))
        with self.assertRaises(ApiError) as e:
            self.p.start("kein programm")
        self.assertEqual((e.exception.status, e.exception.code), (400, "bad_params"))
        self.assertEqual(self.p.start(K), {"kennung": K, "titel": K, "kommando": None, "args": []})
        self.assertEqual((self.d.anzahl("rechte"), self.d.anzahl("portale")), (1, 1))      # vor jedem Öffnen

    def test_start_ohne_portale(self):
        self.an(K)
        self.p.wayland = lambda: None
        with self.assertRaises(ApiError) as e:
            self.p.start(K)
        self.assertEqual((e.exception.status, e.exception.code), (503, "service_unavailable"))

    def test_start_wie_aus_dem_menue(self):
        self.an(K)
        self.desktop(K, "[Desktop Entry]\nName=Rechner\nExec=/usr/bin/flatpak run --branch=stable --arch=x86_64 "
                        "--command=gnome-calculator --file-forwarding %s --neu @@u %%U @@\n" % K)
        self.assertEqual(self.p.start(K), {"kennung": K, "titel": "Rechner", "kommando": "gnome-calculator",
                                           "args": ["--neu"]})

    def test_start_nur_mit_wirksamen_sperren(self):
        self.an(K)
        for feld, wert in (("sockets", ["wayland", "x11"]), ("dateien", ["home"]), ("geraete", ["all", "dri"]),
                           ("geteilt", ["ipc"]), ("features", ["devel"]), ("session_bus", ["org.example.Foo"]),
                           ("system_bus", ["org.freedesktop.NetworkManager"])):
            self.d.rechte = dict(RECHTE, wirksam=dict(RECHTE["wirksam"], **{feld: wert}))
            with self.assertRaises(ApiError) as e:
                self.p.start(K)
            self.assertEqual((e.exception.status, e.exception.code), (409, "not_sandboxed"), feld)
            self.assertIn(feld, e.exception.message)
        self.d.rechte = dict(RECHTE, wirksam=dict(RECHTE["wirksam"], netz=True, geteilt=["network"],
                                                  session_bus=["org.freedesktop.portal.Desktop"]))
        self.assertEqual(self.p.start(K)["kennung"], K)                # Netz erlaubt, Portale: erlaubt

    def test_dienst_antwortet_nicht(self):
        self.an("io.mpv.Mpv")

        def kaputt(befehl, args=None):
            raise ApiError(503, "service_unavailable", "Programm-Dienst antwortet nicht")
        self.p = PR.Programme(dienst=kaputt, zustand_datei=self.zustand, apps_ordner=self.apps)
        self.assertEqual(self.p.liste(), [])


class Socket(unittest.TestCase):
    def test_nicht_erreichbar_mit_namen(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ApiError) as e:
                dienst_befehl(os.path.join(d, "fehlt.sock"), "status", timeout=1.0, name=PR.NAME)
        self.assertEqual((e.exception.status, e.exception.code), (503, "service_unavailable"))
        self.assertEqual(e.exception.message, "Programm-Dienst nicht erreichbar")

    def test_einstellungs_dienst_wie_bisher(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ApiError) as e:
                dienst_befehl(os.path.join(d, "fehlt.sock"), "status", timeout=1.0)
        self.assertEqual(e.exception.message, "Einstellungs-Dienst nicht erreichbar")

    def test_socket_wie_die_unit(self):
        unit = os.path.join(os.path.dirname(__file__), "..", "..", "systemd", "onehumanity-os-programme.socket")
        with open(unit, encoding="utf-8") as f:
            self.assertIn("ListenStream=%s\n" % PR.SOCKET, f.read())


class Seite(unittest.TestCase):
    """Einstellungs-Kachel: jeder Schritt des Dienstes hat einen Text in beiden Sprachen."""

    def test_schritte_uebersetzt(self):
        from onehumanity_os.programme_dienst import SCHRITTE
        pfad = os.path.join(os.path.dirname(__file__), "..", "..", "shell", "einstellungen.js")
        with open(pfad, encoding="utf-8") as f:
            js = f.read()
        for schritt in SCHRITTE:
            self.assertEqual(len(re.findall(r'"programme\.s\.%s":' % schritt, js)), 2, schritt)


if __name__ == "__main__":
    unittest.main()
