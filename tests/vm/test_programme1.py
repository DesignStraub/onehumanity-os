#!/usr/bin/env python3
"""3i S1: Desktop-Programme ein- und ausschalten (Programm-Dienst, Option in den Einstellungen). Als root in der VM
(Profil dev), Headless-Sitzung. Braucht Netz zu deb.debian.org (apt lädt gut 90 Pakete).

Geprüft von außen (dpkg, flatpak, Dateien, Socket, CLI, API mit dem Token der Einstellungs-Kachel, Journal):
- Der Programm-Dienst läuft nur bei Bedarf: nach dem Start der Sitzung nur der Socket, die erste Anfrage startet ihn.
- Option aus: programm.installieren 409 disabled (Daemon), auch der Programm-Dienst selbst lehnt ab; falsche Kennung 400.
- Socket root:one 0660: admin kommt nicht hin (EACCES), root weist der Dienst ab (bad_peer).
- Rolle einstellungen: programme.status ja, programm.* nein (403).
- Echter Klick auf „Einschalten“ (zweimal, der erste fragt nur; Bild programme1-1-wirklich): Vorgang läuft (Bild
  programme1-2-laeuft), ein zweiter Vorgang 409 busy. Danach an (Bild programme1-3-an): Pakete da, Flathub mit fester
  Adresse und Signaturprüfung, globale Sperren genau wie erwartet, Nutzer _flatpak, initramfs mit allen Modulen, keine
  .deb im Cache, Netzsperre des Dienstes (nur DNS, deb.debian.org und dl.flathub.org). programm.rechte eines nicht
  installierten Programms 404, programm.oeffnen ebenso (seit S4). Installieren: test_programme2 (S2).
- Echter Klick auf „Ausschalten“ (zweimal; Bild programme1-4-aus): Paketliste genau wie vorher, kein _flatpak, kein
  /var/lib/flatpak, kein Zustand, initramfs unverändert.
Aufräumen (immer): ausschalten (CLI), falls noch etwas da ist.
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_h3 as H  # noqa: E402
from lib import (_pixels, check, ctl, finish, http, info, restart_service, screenshot, sh, tiles,  # noqa: E402
                 wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
SOCKET = "/run/onehumanity-os-programme/dienst.sock"
ZUSTAND = "/var/lib/onehumanity-os/programme"
KENNUNG = "org.gnome.Calculator"
# Globale Sperren (flatpak 1.16.6, in der VM geprüft am 5. und 8.12.; PLAN 3i „Override-Syntax“)
SPERREN = {
    "shared": {"!network", "!ipc"},
    "sockets": {"!x11", "!pulseaudio", "!session-bus", "!system-bus", "!fallback-x11", "!ssh-auth", "!pcsc", "!cups",
                "!gpg-agent", "!inherit-wayland-socket"},
    "devices": {"dri", "!all", "!kvm", "!shm", "!input", "!usb"},
    "features": {"!devel", "!multiarch", "!bluetooth", "!canbus"},
    "filesystems": {"!host:reset", "!host-etc", "!host-os", "!home", "!host"},
}
# Seit 3i S2 darf der Dienst zusätzlich dl.flathub.org (Programme laden; test_programme2)
NETZ = ("Netzsperre für system.slice/onehumanity-os-programme.service: nur DNS, deb.debian.org und "
        "dl.flathub.org (Port 443)")
# Lage des Knopfs (1280×800, Einstellungen links, 622×724; Bild programme1-1-wirklich): rechts in der ersten Zeile der
# Karte, 32 px vom rechten Rand der Kachel. Geklickt wird 20 px links von seinem rechten Rand: Das trifft auch die
# breitere Frage „Wirklich …?“ (rechtsbündig) und „Ausschalten“. Die Höhe liest knopf_mitte vor jedem Klick aus dem
# Bild: Die Zeile ist je nach Zustand und Text ein- bis dreizeilig, und der Knopf steht mittig darin. Bis 3zh lag er
# fest 116 px unter der Oberkante; seit die Seitenleiste in der Hälfte Namen zeigt (3zi), bricht die Beschreibung der
# Seite um, und der Klick traf über den Knopf.
KNOPF_RECHTS = 32 + 20
KARTE = (0x1c, 0x1c, 0x1e)      # --flaeche: Karte um den Knopf (Knopf --flaeche-2, als Frage --gefahr)


# --- Hilfen ------------------------------------------------------------------------------------------------
def pakete():
    rc, out, _ = sh(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}\t${Package}\n"])
    return {z.split("\t")[1] for z in out.splitlines() if "\t" in z and z[1] not in "nc"}


def module():
    rc, ver, _ = sh(["uname", "-r"])
    rc, out, _ = sh(["lsinitramfs", "/boot/initrd.img-" + ver.strip()], timeout=120)
    return sum(1 for z in out.splitlines() if z.endswith(".ko") or ".ko." in z)


def status():
    rc, r = ctl("befehl", "programme.status")
    return (r or {}).get("ergebnis") or {}


def fertig(timeout=600):
    return wait_until(lambda: (lambda s: s if s and s.get("vorgang") is None else None)(status()), timeout, step=1.0)


def dienst(befehl, args=None, user="one"):
    """Eine Anfrage direkt an den Programm-Dienst (wie der Daemon), als user. -> (rc, Antwort oder stderr)."""
    code = ("import json, socket, sys; s = socket.socket(socket.AF_UNIX); s.settimeout(20); s.connect(%r); "
            "s.sendall(json.dumps({'befehl': %r, 'args': %r}).encode() + b'\\n'); b = b''\n"
            "while not b.endswith(b'\\n'):\n    t = s.recv(65536)\n    if not t: break\n    b += t\n"
            "print(b.decode())" % (SOCKET, befehl, args or {}))
    rc, out, err = sh(["python3", "-c", code], user=None if user == "root" else user)
    try:
        return rc, json.loads(out)
    except ValueError:
        return rc, err


def post(befehl, tok, args=None):
    st, _kopf, raw = http("POST", "/api/befehle/" + befehl, {"X-OneHumanity-Token": tok,
                                                              "Content-Type": "application/json"},
                          json.dumps(args or {}).encode())
    try:
        return st, json.loads(raw or b"null")
    except ValueError:
        return st, raw


def code(r):
    return ((r or {}).get("error") or {}).get("code")


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.6)


def sperren():
    werte, im_context = {}, False
    try:
        text = open("/var/lib/flatpak/overrides/global").read()
    except OSError:
        return None
    for z in text.splitlines():
        z = z.strip()
        if z.startswith("["):
            im_context = z == "[Context]"
        elif im_context and "=" in z:
            k, v = z.split("=", 1)
            werte[k] = {t for t in v.split(";") if t}
    return werte


def aktiv(unit):
    return sh(["systemctl", "is-active", unit])[1].strip()


def nutzer_da():
    return sh(["getent", "passwd", "_flatpak"])[0] == 0


def aufraeumen():
    s = status()
    if s.get("vorgang"):
        fertig()
    if status().get("zustand") != "aus" or os.path.exists("/var/lib/flatpak"):
        ctl("befehl", "programme.ausschalten", "auch_programme=ja")
        fertig()


# --- Teile -------------------------------------------------------------------------------------------------
def aus():
    s = status()
    check("Ausgangslage: Desktop-Programme aus, kein flatpak", s.get("zustand") == "aus" and "flatpak" not in pakete(),
          s)
    check("die erste Anfrage startet den Programm-Dienst (Socket-Aktivierung)",
          aktiv("onehumanity-os-programme.service") == "active")
    rc, r = ctl("befehl", "programm.installieren", "kennung=" + KENNUNG)
    check("Option aus: programm.installieren abgelehnt (409 disabled)", rc != 0 and code(r) == "disabled", r)
    for befehl in ("programm.oeffnen", "programm.rechte", "programm.entfernen"):
        rc, r = ctl("befehl", befehl, "kennung=" + KENNUNG)
        check("Option aus: %s abgelehnt (disabled)" % befehl, rc != 0 and code(r) == "disabled", r)
    rc, r = ctl("befehl", "programm.installieren", "kennung=gimp; rm -rf /")
    check("falsche Kennung: 400 bad_params", rc != 0 and code(r) == "bad_params", r)
    rc, r = dienst("installieren", {"kennung": KENNUNG})
    check("Option aus: auch der Programm-Dienst lehnt ab (disabled)", (r or {}).get("code") == "disabled", r)


def zugang():
    st = os.stat(SOCKET)
    check("Socket root:one 0660", st.st_uid == 0 and oct(st.st_mode & 0o777) == "0o660"
          and st.st_gid == int(sh(["getent", "group", "one"])[1].split(":")[2]), (st.st_uid, st.st_gid,
                                                                                    oct(st.st_mode)))
    rc, r = dienst("status", user="admin")
    check("admin erreicht den Programm-Dienst nicht (EACCES)", rc != 0 and "PermissionError" in str(r), r)
    rc, r = dienst("status", user="root")
    check("root weist der Programm-Dienst ab (bad_peer)", (r or {}).get("code") == "bad_peer", r)


def rolle():
    # Die Klicks sind für die Einstellungen in der linken Hälfte gemessen. Seit 21.12. (PLAN.md 3zj) beginnt ein leerer
    # Bildschirm mit Voll; Hälften selbst gewählt bleiben, bis ein Fenster zugeht.
    ctl("layout", "halves")
    ctl("befehl", "einstellungen.oeffnen", "bereich=programme")
    tok = wait_until(H.einstellungen_token, 15)
    if not tok:
        check("Token der Einstellungs-Kachel", False)
        return None
    st, r = post("programme.status", tok)
    check("Rolle einstellungen: programme.status erlaubt", st == 200 and (r.get("ergebnis") or {}).get("zustand") == "aus",
          (st, r))
    for befehl in ("programm.installieren", "programm.oeffnen"):
        st, r = post(befehl, tok, {"kennung": KENNUNG})
        check("Rolle einstellungen: %s verboten (403)" % befehl, st == 403, (st, r))
    return tok


def knopf_lage():
    """Rechteck der Einstellungs-Kachel (der Klickpunkt folgt vor jedem Klick aus knopf_mitte)."""
    e = wait_until(lambda: [t for t in tiles().values() if t.get("art") == "einstellungen"], 10)
    check("Einstellungen allein links (622×724)", e and e[0]["rect"] == {"x": 12, "y": 12, "w": 622, "h": 724},
          list(tiles().values()))
    return e[0]["rect"] if e else None


def knopf_mitte(r):
    """Klickpunkt des Knopfs in der ersten Zeile der Karte. In der Spalte des Klicks liegen unter dem Kopf der Seite
    erst mindestens 6 Zeilen in der Farbe der Karte (ihr Rand oben), dann der Knopf: mindestens 16 Zeilen in einer
    anderen Farbe (Text im Knopf ist heller als die Karte). Geklickt wird in seiner Mitte."""
    w, _h, raw = _pixels()
    x = r["x"] + r["w"] - KNOPF_RECHTS

    def karte(y):
        i = (y * w + x) * 3
        return all(abs(raw[i + k] - KARTE[k]) <= 4 for k in range(3))

    laeufe, y, ende = [], r["y"] + 60, r["y"] + 320        # [farbe der Karte?, erste Zeile, Länge]
    while y < ende:
        k = karte(y)
        if laeufe and laeufe[-1][0] == k:
            laeufe[-1][2] += 1
        else:
            laeufe.append([k, y, 1])
        y += 1
    for (k1, _y1, n1), (k2, y2, n2) in zip(laeufe, laeufe[1:]):
        if k1 and n1 >= 6 and not k2 and n2 >= 16:
            return x, y2 + n2 // 2
    info("Knopf nicht im Bild gefunden: %s" % [(k, y0, n) for k, y0, n in laeufe][:12])
    return x, r["y"] + 116


def einschalten(rect, vorher, module_vorher):
    time.sleep(1.5)
    klick(*knopf_mitte(rect))
    screenshot("programme1-1-wirklich")
    time.sleep(0.5)
    s = status()
    check("erster Klick auf „Einschalten“: fragt nur (aus, kein Vorgang)", s.get("zustand") == "aus"
          and s.get("vorgang") is None, s)
    t0 = time.time()
    klick(*knopf_mitte(rect))
    check("zweiter Klick: Einschalten läuft", wait_until(lambda: status().get("vorgang") == "einschalten", 10),
          status())
    rc, r = ctl("befehl", "programme.ausschalten", "auch_programme=ja")
    check("während des Einschaltens: Ausschalten 409 busy", rc != 0 and code(r) == "busy", r)
    rc, r = ctl("befehl", "programme.einschalten")
    check("… und noch einmal Einschalten 409 busy", rc != 0 and code(r) == "busy", r)
    wait_until(lambda: status().get("schritt") in ("pakete", "flathub", "rechte"), 120, step=0.5)
    time.sleep(1.2)
    screenshot("programme1-2-laeuft")
    s = fertig()
    info("Einschalten dauerte %.0f s" % (time.time() - t0))
    check("danach an, ohne Fehler, 0 Programme", s and s.get("zustand") == "an" and s.get("fehler") is None
          and s.get("programme") == 0, s)
    time.sleep(1.5)
    screenshot("programme1-3-an")
    neu = pakete() - vorher
    check("Pakete da: flatpak, xdg-desktop-portal, xdg-desktop-portal-gtk",
          {"flatpak", "xdg-desktop-portal", "xdg-desktop-portal-gtk"} <= neu, sorted(neu)[:10])
    info("%d Pakete neu" % len(neu))
    check("kein xdg-desktop-portal-wlr", "xdg-desktop-portal-wlr" not in neu)
    rc, out, _ = sh(["flatpak", "remotes", "--system", "--columns=name,url"])
    check("Flathub mit fester Adresse", out.split() == ["flathub", "https://dl.flathub.org/repo/"], out)
    cfg = open("/var/lib/flatpak/repo/config").read()
    check("Flathub mit Signaturprüfung", '[remote "flathub"]' in cfg and "gpg-verify=true" in cfg
          and "gpg-verify-summary=true" in cfg, cfg)
    check("globale Sperren genau wie erwartet", sperren() == SPERREN, sperren())
    check("Nutzer _flatpak angelegt", nutzer_da())
    m = module()
    check("initramfs mit allen Modulen (%d wie vorher)" % module_vorher, m == module_vorher and m > 100, m)
    debs = [p for p in glob.glob("/var/cache/apt/archives/*.deb")
            if os.path.basename(p).startswith(("flatpak_", "xdg-desktop-portal"))]
    check("keine .deb des Einschaltens im Cache", not debs, debs)
    check("Netzsperre des Programm-Diensts: nur DNS, deb.debian.org und dl.flathub.org", NETZ in H.journal())
    # Installieren gibt es seit S2 (lädt von Flathub): test_programme2. Hier nur, was ohne Laden geht.
    rc, r = ctl("befehl", "programm.rechte", "kennung=" + KENNUNG)
    check("Option an: programm.rechte eines nicht installierten Programms 404 not_found",
          rc != 0 and code(r) == "not_found", r)
    rc, r = ctl("befehl", "programm.oeffnen", "kennung=" + KENNUNG)
    check("Option an: programm.oeffnen eines nicht installierten Programms 404 not_found (S4)",
          rc != 0 and code(r) == "not_found", r)


def ausschalten(rect, vorher, module_vorher):
    klick(*knopf_mitte(rect))
    s = status()
    check("erster Klick auf „Ausschalten“: fragt nur (an)", s.get("zustand") == "an" and s.get("vorgang") is None, s)
    t0 = time.time()
    klick(*knopf_mitte(rect))
    s = fertig()
    info("Ausschalten dauerte %.0f s" % (time.time() - t0))
    check("danach aus, ohne Fehler", s and s.get("zustand") == "aus" and s.get("fehler") is None, s)
    time.sleep(1.5)
    screenshot("programme1-4-aus")
    jetzt = pakete()
    check("Paketliste genau wie vorher", jetzt == vorher, (sorted(jetzt - vorher), sorted(vorher - jetzt)))
    check("kein Nutzer _flatpak", not nutzer_da())
    check("kein /var/lib/flatpak", not os.path.exists("/var/lib/flatpak"))
    check("kein Zustand im Programm-Dienst", os.listdir(ZUSTAND) == [], os.listdir(ZUSTAND))
    check("initramfs unverändert (%d Module)" % module_vorher, module() == module_vorher)


def protokoll():
    j = H.journal()
    for satz in ("Einschalten fertig", "Ausschalten fertig", "Nutzer _flatpak löschen"):
        check("Journal: „%s“" % satz, satz in j)
    check("Journal: kein Paket blieb stehen", "der neuen Pakete bleiben" not in j)


def main():
    print("3i S1 – Desktop-Programme ein- und ausschalten")
    sh(["systemctl", "stop", "onehumanity-os-programme.service"])     # frisch: Netzsperre steht dann im Journal
    restart_service()
    check("nach dem Start der Sitzung: nur der Socket des Programm-Diensts, der Dienst schläft",
          aktiv("onehumanity-os-programme.socket") == "active"
          and aktiv("onehumanity-os-programme.service") == "inactive",
          (aktiv("onehumanity-os-programme.socket"), aktiv("onehumanity-os-programme.service")))
    vorher, module_vorher = pakete(), module()
    info("Ausgangslage: %d Pakete, initramfs mit %d Modulen" % (len(vorher), module_vorher))
    try:
        aus()
        zugang()
        if rolle():
            rect = knopf_lage()
            if rect:
                einschalten(rect, vorher, module_vorher)
                ausschalten(rect, vorher, module_vorher)
        protokoll()
    finally:
        aufraeumen()
    finish()


if __name__ == "__main__":
    main()
