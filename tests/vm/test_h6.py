#!/usr/bin/env python3
"""Account-Manager H6: Abmelden und alle Anmeldungen entfernen. Als root in der VM (Profil dev), Headless-Sitzung.

Geprüft von außen (fscrypt, Dateien, /proc, CLI, API mit dem Token der Einstellungs-Kachel, Testserver, Journal):
- Ohne Passwort: konto.abmelden 409 no_password, nichts geschlossen, nicht gesperrt.
- Einstellungen › Konto zeigt „Abmelden“ und „Alle Anmeldungen entfernen“ (Bild h6-1-konto), Stand: 1 Website.
- Abmelden über die Rolle der Einstellungs-Kachel (wie der Knopf): gesperrt, keine Kachel und kein cog einer Kachel
  mehr (auch die Einstellungs-Kachel), Speicher ganz zu („Unlocked: No“), ohne Entsperren keine Datei lesbar, auch
  nicht für root; gesperrt: 423. Falsches Passwort: bleibt gesperrt und zu. Richtiges: Speicher offen, die Kachel aus
  dem letzten Zustand ist wieder da, angemeldet, mit ihren Website-Daten.
- Abmelden, während eine Datei im Speicher noch offen ist: „teilweise“, der Dienst hat den Kernel-Cache geleert
  (drop_caches im Dienst erlaubt), Einstellungen › Konto meldet es; Entsperren öffnet den Speicher wieder ganz.
- Alle Anmeldungen entfernen: dieselbe Kachel startet neu (neuer cog), nicht angemeldet, ohne Website-Daten; im
  Speicher keine alte Anmeldung und keine Reste (web/.weg-*); neu anmelden geht.
- Echter Klick auf „Abmelden“ (zweimal, der erste fragt nur; Bild h6-2-wirklich): Die Einstellungs-Kachel, von der
  der Befehl kommt, schließt mit, und das Abmelden läuft trotzdem durch (gesperrt, Speicher zu); danach entsperren.
- Kein Passwort im Journal.
Aufräumen (immer): kein Passwort, kein Speicher, Sitzung leer.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_h3 as H  # noqa: E402
from lib import (PORT, _pixels, check, ctl, finish, http, info, nahe, reports, restart_service,  # noqa: E402
                 screenshot, sh, start_probe_server, tiles, wait_until, wayland_display)

PW, FALSCH = H.PW, H.FALSCH
WEB = H.PROFIL + "/web"
HERE = os.path.dirname(os.path.abspath(__file__))


# --- Hilfen ------------------------------------------------------------------------------------------------
def post(befehl, tok, args=None, timeout=40):
    """Befehl mit dem Token einer Rolle (Abmelden wartet bis zu 12 s auf die Kacheln: längere Frist als lib.http)."""
    req = urllib.request.Request("http://127.0.0.1:%d/api/befehle/%s" % (PORT, befehl), method="POST",
                                 data=json.dumps(args or {}).encode(),
                                 headers={"X-OneHumanity-Token": tok, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def einstellungen(tok):
    st, _kopf, raw = http("GET", "/api/einstellungen", {"X-OneHumanity-Token": tok})
    try:
        return (json.loads(raw).get("sperre") or {}) if st == 200 else {}
    except ValueError:
        return {}


def kachel_cogs():
    """PIDs aller cog-Prozesse von Kacheln (Web- und System-Kacheln; nicht Leiste, Suche, Sperr-Seite)."""
    return H.cog_pids("127.0.0.1:8099/") + H.cog_pids("/einstellungen#token=")


def testseiten_zu():
    """Alle Kacheln der Testseite schließen: Nur die erste Kachel einer Website bekommt ihren Ordner im Speicher."""
    for t in list(tiles().values()):
        if t.get("url", "").startswith(H.TEST):
            ctl("close", t["id"])
    return wait_until(lambda: not H.cog_pids("127.0.0.1:8099/"), 15)


def klick(x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(),
        "python3", os.path.join(HERE, "zeiger.py"), "klick", str(x), str(y), "1280", "800"], check_rc=True)
    time.sleep(0.6)


def knopf_mitte(x, erwartet):
    """Senkrechte Mitte des Knopfs in Spalte x, der erwartet am nächsten liegt (höchstens 40 px daneben), oder None.
    In den Einstellungen ist alles, was weder Seite (#0c0c0d) noch Gruppe (#1c1c1e) ist, ein Knopf, ein Feld oder eine
    Trennlinie; ein Knopf ist 22–36 px hoch (seine Schrift liegt darin). Seit 3zf statt einer festen Lage: Kürzere
    Texte darüber (eine Zeile weniger im Passwort-Hinweis) hoben den Knopf um 15 px, der Klick ging darunter."""
    w, h, raw = _pixels()
    laeufe, anfang = [], None
    for y in range(h + 1):
        p = tuple(raw[(y * w + x) * 3:(y * w + x) * 3 + 3]) if y < h else (12, 12, 13)
        drin = not (nahe(p, (28, 28, 30), 3) or nahe(p, (12, 12, 13), 3))
        if drin and anfang is None:
            anfang = y
        elif not drin and anfang is not None:
            laeufe.append((anfang, y - 1))
            anfang = None
    mitten = [(a + b) // 2 for a, b in laeufe if 22 <= b - a + 1 <= 36 and abs((a + b) // 2 - erwartet) <= 40]
    return min(mitten, key=lambda m: abs(m - erwartet)) if mitten else None


def anmelden(was="angemeldet"):
    testseiten_zu()
    n = len(reports())
    tid, pid = H.oeffnen(H.ANMELDEN, "anmelden.html")
    check("%s: Anmelde-Seite setzt ein HttpOnly-Cookie und Website-Daten" % was,
          wait_until(lambda: H.berichte(n, "konto", pfad="/anmelden.html", daten=H.NAME), 20))
    H.schliessen(tid, pid)
    n = len(reports())
    tid, pid = H.oeffnen(H.SEITE, "konto.html")
    check("%s: Testseite angemeldet (Cookie kommt beim Server an)" % was, wait_until(lambda: H.angemeldet(n), 20),
          H.berichte(n, "konto-kopf"))
    return tid, pid


def zurueck_und_angemeldet(n, was):
    check("%s: Kachel aus dem letzten Zustand wieder da" % was,
          wait_until(lambda: [t for t in tiles().values() if t.get("url") == H.SEITE], 15), list(tiles().values()))
    check("%s: weiter angemeldet (Cookie kommt beim Server an)" % was, wait_until(lambda: H.angemeldet(n), 20),
          H.berichte(n, "konto-kopf"))
    check("%s: mit ihren Website-Daten" % was,
          wait_until(lambda: H.berichte(n, "konto", pfad="/konto.html", daten=H.NAME), 20))


# --- Teile -------------------------------------------------------------------------------------------------
def ohne_passwort():
    a = H.oeffnen(H.SEITE + "?ohne=1", "konto.html\\?ohne")
    rc, r = H.befehl("konto.abmelden")
    check("ohne Passwort: Abmelden 409 no_password, nicht gesperrt, Kachel bleibt",
          rc != 0 and H.fehlercode(r) == "no_password" and not H.gesperrt() and a[1] in H.cog_pids("konto.html"), r)
    H.schliessen(*a)


def konto_seite():
    H.befehl("einstellungen.oeffnen", "bereich=konto")
    tok = wait_until(H.einstellungen_token, 15)
    sp = einstellungen(tok) if tok else {}
    check("Einstellungen › Konto: Speicher offen, gespeichert für 1 Website, keine Meldung",
          (sp.get("speicher") or {}).get("offen") is True and (sp.get("speicher") or {}).get("websites") == 1
          and sp.get("konto_fehler") is None, sp)
    time.sleep(2.0)
    screenshot("h6-1-konto")
    info("Sichtprüfung: artifacts/h6-1-konto.png (Einstellungen › Konto: „Abmelden“, „Alle Anmeldungen entfernen“ "
         "mit „Für 1 Website gespeichert“)")
    return tok


def abmelden(tok):
    vorher = kachel_cogs()
    check("vor dem Abmelden: Testseite und Einstellungs-Kachel laufen", len(vorher) >= 2, vorher)
    st, r = post("konto.abmelden", "x" * 43)
    check("fremdes Token: kein Abmelden (401/403)", st in (401, 403) and not H.gesperrt(), (st, r))
    t0 = time.monotonic()
    st, r = post("konto.abmelden", tok)
    dauer = time.monotonic() - t0
    info("Abmelden dauerte %.1f s" % dauer)
    erg = (r or {}).get("ergebnis") or {}
    check("Abmelden über die Einstellungs-Kachel: abgemeldet, 2 Kacheln, Speicher zu",
          st == 200 and erg == {"abgemeldet": True, "kacheln": 2, "speicher": "zu"}, (st, r))
    check("gesperrt", H.gesperrt())
    check("keine Kachel mehr, kein cog einer Kachel (auch nicht der Einstellungen)",
          not tiles() and wait_until(lambda: not kachel_cogs(), 5), (list(tiles().values()), kachel_cogs()))
    check("Speicher ganz zu („Unlocked: No“)", H.entsperrt() == "No", H.entsperrt())
    H.unlesbar()
    rc, r = ctl("open", H.SEITE + "?gesperrt=1")
    check("abgemeldet: Kachel öffnen 423 locked", rc != 0 and H.fehlercode(r) == "locked", r)
    rc, r = H.befehl("sperre.entsperren", "passwort=" + FALSCH)
    check("falsches Passwort: bleibt gesperrt, Speicher zu",
          rc != 0 and H.fehlercode(r) == "wrong_password" and H.gesperrt() and H.entsperrt() == "No", r)
    n = len(reports())
    check("richtiges Passwort entsperrt", H.entsperren(PW))
    check("Speicher wieder offen", H.entsperrt() == "Yes", H.entsperrt())
    zurueck_und_angemeldet(n, "nach dem Abmelden")


def teilweise(tok):
    datei = H.ORDNER + "/cookies.sqlite"
    with open(datei, "rb"):                                   # wie ein Prozess, der nicht endet
        rc, r = H.befehl("konto.abmelden")
        erg = (r or {}).get("ergebnis") or {}
        wert = H.entsperrt()
        check("Abmelden, während eine Datei im Speicher offen ist: „teilweise“",
              rc == 0 and erg.get("speicher") == "teilweise" and wert == "Partially (incompletely locked)",
              (r, wert))
        sp = einstellungen(tok)
        check("Einstellungen › Konto meldet es (gesperrt lesbar)", "nur teilweise zu" in (sp.get("konto_fehler") or ""),
              sp.get("konto_fehler"))
    j = H.journal()
    check("Dienst: Kernel-Cache geleert (drop_caches im Dienst erlaubt)",
          "Kernel-Cache wird geleert" in j and "Kernel-Cache nicht geleert" not in j,
          [z for z in j.splitlines() if "Kernel-Cache" in z][-3:])
    n = len(reports())
    check("entsperren", H.entsperren(PW))
    check("teilweise zu: Entsperren öffnet den Speicher wieder ganz", H.entsperrt() == "Yes", H.entsperrt())
    zurueck_und_angemeldet(n, "nach „teilweise“")
    check("… und die Meldung ist weg", einstellungen(tok).get("konto_fehler") is None, einstellungen(tok))


def entfernen(tok):
    alt = H.cog_pids("konto.html")
    ids = sorted(tiles())
    n = len(reports())
    st, r = post("konto.sitzungen_entfernen", tok)
    erg = (r or {}).get("ergebnis") or {}
    check("Alle Anmeldungen entfernen: 1 Website, Web-Kacheln neu gestartet",
          st == 200 and erg.get("websites") == 1 and erg.get("kacheln", 0) >= 1, (st, r))
    neu = wait_until(lambda: [p for p in H.cog_pids("konto.html") if p not in alt], 20)
    check("dieselbe Kachel mit neuem cog", neu and not set(alt) & set(H.cog_pids("konto.html"))
          and sorted(tiles()) == ids, (alt, H.cog_pids("konto.html"), ids, sorted(tiles())))
    k = wait_until(lambda: H.berichte(n, "konto-kopf", pfad="/konto.html"), 20) or []
    check("danach nicht angemeldet (kein Cookie beim Server)", k and not H.angemeldet(n), k)
    d = wait_until(lambda: H.berichte(n, "konto", pfad="/konto.html"), 20) or []
    check("… und ohne Website-Daten (localStorage leer)", d and not [x for x in d if x.get("daten") == H.NAME], d)
    check("im Speicher keine Reste (web/.weg-*)",
          wait_until(lambda: not [x for x in os.listdir(WEB) if x.startswith(".weg-")], 10), os.listdir(WEB))

    def alte_anmeldung():
        try:
            with open(H.ORDNER + "/cookies.sqlite", "rb") as f:
                return H.NAME.encode() in f.read()
        except OSError:
            return False
    check("die Cookie-Datei der Website enthält die alte Anmeldung nicht mehr", not alte_anmeldung())
    sp = einstellungen(tok)
    check("Einstellungen › Konto: keine Meldung", sp.get("konto_fehler") is None, sp)
    anmelden("danach neu angemeldet")


def knopf():
    """Echter Klick auf „Abmelden“ in Einstellungen › Konto. Lage bei zwei Kacheln nebeneinander (1280×800, die
    Einstellungen rechts, 622×724; Bild h6-1-konto): der Knopf rechts in seiner eigenen Gruppe unter dem Passwort,
    32 px vom rechten Rand der Kachel und etwa 417 px unter ihrer Oberkante (bis 20.12. 469 px, bis 3zh 453 px in der
    Gruppe „Anmeldungen bei Websites“; die Höhe sucht knopf_mitte im Bild). Geklickt wird 20 px links von seinem
    rechten Rand: Das trifft auch die breitere Frage „Wirklich abmelden?“ (rechtsbündig)."""
    for t in list(tiles().values()):                          # Lage wie im Bild: erst die Testseite, dann rechts
        ctl("close", t["id"])                                   # die Einstellungen
    wait_until(lambda: not tiles() and not kachel_cogs(), 15)
    n = len(reports())
    H.oeffnen(H.SEITE, "konto.html")
    check("Testseite allein wieder auf: angemeldet", wait_until(lambda: H.angemeldet(n), 20), H.berichte(n, "konto-kopf"))
    H.befehl("einstellungen.oeffnen", "bereich=konto")
    e = wait_until(lambda: [t for t in tiles().values() if t.get("art") == "einstellungen"], 10)
    web = [t for t in tiles().values() if t.get("url") == H.SEITE]
    check("vor dem Klick: Testseite und Einstellungen nebeneinander",
          e and web and e[0]["rect"] == {"x": 646, "y": 12, "w": 622, "h": 724}, list(tiles().values()))
    if not e:
        return
    r = e[0]["rect"]
    x = r["x"] + r["w"] - 32 - 20
    time.sleep(1.5)
    y = knopf_mitte(x, r["y"] + 417)
    check("Knopf „Abmelden“ im Bild gefunden", y is not None, x)
    if y is None:
        screenshot("h6-2-wirklich")
        return
    info("Knopf „Abmelden“: %d px unter der Oberkante der Kachel" % (y - r["y"]))
    klick(x, y)
    screenshot("h6-2-wirklich")
    check("erster Klick auf „Abmelden“: fragt nur (nicht gesperrt, Speicher offen)",
          not H.gesperrt() and H.entsperrt() == "Yes")
    klick(x, y)
    check("zweiter Klick: abgemeldet, obwohl die Einstellungs-Kachel selbst schließt (gesperrt, Speicher zu)",
          wait_until(H.gesperrt, 10) and wait_until(lambda: H.entsperrt() == "No", 15), H.entsperrt())
    check("… keine Kachel und kein cog einer Kachel mehr",
          wait_until(lambda: not tiles() and not kachel_cogs(), 10), (list(tiles().values()), kachel_cogs()))
    n = len(reports())
    check("entsperren", H.entsperren(PW))
    zurueck_und_angemeldet(n, "nach dem Knopf")


def protokoll():
    j = H.journal()
    check("Journal: kein Passwort", PW not in j and FALSCH not in j)
    for satz in ("Abmelden: der letzte Zustand kommt nach dem Entsperren", "Abgemeldet: 2 Kacheln geschlossen",
                 "Verschlüsselter Speicher geschlossen", "Speicher nur teilweise geschlossen",
                 "Alle Anmeldungen entfernt"):
        check("Journal: „%s“" % satz, satz in j)


def main():
    print("H6 – Abmelden und alle Anmeldungen entfernen")
    start_probe_server()
    restart_service()
    try:
        ohne_passwort()
        H.anlegen()
        anmelden()
        tok = konto_seite()
        abmelden(tok)
        teilweise(tok)
        entfernen(tok)
        knopf()
        protokoll()
    finally:
        H.aufraeumen()
    finish()


if __name__ == "__main__":
    main()
