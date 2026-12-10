#!/usr/bin/env python3
"""Neu laden mit F5 und Strg+R (8.12., PLAN 3l). Als root in der VM (Profil dev), echte Tasten über wtype.

Jede Seite des Daemons nimmt ihr Token beim Start aus der Adresse (history.replaceState). cog lädt mit F5 und Strg+R
die Adresse ohne Fragment neu. Bis 8.12. lehnte der Daemon danach jede Abfrage der Seite ab (401): Die Sperr-Seite
verlor ihr Passwortfeld (mit der Tastatur nicht mehr zu entsperren), die Leiste zeigte nur „Kein Token“, die Suche
blieb schwarz, System-Kacheln leer. Seitdem merkt sich neuladen.js (erstes Skript jeder Seite) das Fragment im
sessionStorage und setzt es nach dem Neuladen wieder ein.

Jede Prüfung besteht nur, wenn die Taste die Seite wirklich neu geladen hat UND die Seite danach ihr Token hat:
- Leiste (Hälften, eine Kachel): Super+Enter, Tab, Tab (auf das freie Feld in den Desktops im Kleinen), F5, dann
  Enter: nichts geschieht (der Fokus ist wieder vorn). Ohne Neuladen öffnete Enter auf dem freien Feld die Suche.
  Dann Tab über die Felder auf „+“ und Enter: Die Suche ist offen, die Leiste hat also ihr Token.
- Suche: eine Adresse des Testservers anfangen, F5, dann „viertel“ und Enter: Aufteilung Viertel. Ohne Neuladen
  stünde die Adresse noch im Feld (Enter öffnete eine Kachel beim Testserver).
- Notizen (System-Kachel): Notiz A anlegen, Strg+N (leere neue Notiz), F5: Die Seite holt die Liste neu und öffnet
  wieder A, Getipptes landet in A. Ohne Neuladen landete es in der neuen Notiz. Ebenso mit Strg+R.
- Sperre: „x“ ins Passwortfeld, F5, dann Passwort und Enter: entsperrt. Ohne Neuladen stünde „x“ davor.
- Kein 401 im Journal; das gemerkte Fragment steht in keiner Datei unter /home/one und /var/tmp.
Aufräumen (immer): Passwort, neue Notizen.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (SERVICE, TEST, check, ctl, finish, freie_felder, info, passwort_weg, restart_service,  # noqa: E402
                 screenshot, sh, start_probe_server, state, suche_window, tastatur_halten, tasten,
                 tasten_neues_fenster, tiles, wait_until, windows)

PW = "neuladen-test"            # nur für diesen Test; wird am Ende wieder entfernt
NOTIZEN = "/home/one/Dateien/Notizen"
SCHLUESSEL = "onehumanity-fragment"     # wie in shell/neuladen.js
STRG_N = ("-M", "ctrl", "-k", "n", "-m", "ctrl")


def ausgabe():
    return (state().get("outputs") or [{}])[0]


def gesperrt():
    return bool(state().get("gesperrt"))


def abgelehnt_401(start):
    _rc, out, _e = sh(["journalctl", "-u", SERVICE, "--since", "@%d" % int(start), "-o", "cat", "-a", "--no-pager"])
    return [z for z in out.splitlines() if "abgelehnt" in z and " 401" in z]


def fenster_system(t):
    """Fenster einer System-Kachel: über ihre Seite /ART#token= (wie test_g2)."""
    _rc, out, _e = sh(["pgrep", "-u", "one", "-f", "^cog .*/%s#token=" % t["art"]])
    pids = {int(p) for p in out.split()}
    return next((w for w in windows() if w["pid"] in pids), None)


def notizen_dateien():
    try:
        return set(os.listdir(NOTIZEN))
    except OSError:
        return set()


def notiz_mit(text):
    """Inhalt der Notiz, die text enthält (der Name kann sich beim Speichern ändern), sonst None."""
    for n in notizen_dateien():
        try:
            with open(os.path.join(NOTIZEN, n), encoding="utf-8") as f:
                inhalt = f.read()
        except (OSError, UnicodeDecodeError):
            continue
        if text in inhalt:
            return inhalt
    return None


def dateien_mit_schluessel(wurzeln):
    """Dateien, in denen der Schlüssel von neuladen.js steht (UTF-8 oder UTF-16, wie WebKit Speicher ablegt)."""
    muster = (SCHLUESSEL.encode("utf-8"), SCHLUESSEL.encode("utf-16-le"))
    treffer = []
    for wurzel in wurzeln:
        for ordner, _dirs, namen in os.walk(wurzel):
            for n in namen:
                p = os.path.join(ordner, n)
                try:
                    if not os.path.isfile(p) or os.path.islink(p) or os.path.getsize(p) > 64 << 20:
                        continue
                    with open(p, "rb") as f:
                        daten = f.read()
                except OSError:
                    continue
                if any(m in daten for m in muster):
                    treffer.append(p)
    return treffer


def leiste():
    print("Leiste: F5 mit Tastaturfokus")
    ctl("layout", "halves", "--output", "HEADLESS-1")
    check("vorher Hälften", wait_until(lambda: ausgabe().get("layout") == "halves", 5), ausgabe().get("layout"))
    frei = freie_felder()
    check("  ein freies Feld (Hälften, eine Kachel)", frei == 1, frei)
    tasten("-M", "logo", "-k", "Return", "-m", "logo")      # Super+Enter: Tastatur an die Leiste
    time.sleep(0.8)
    tasten("-k", "Tab", "-k", "Tab")                        # Fokus auf das freie Feld (nach dem Feld der Kachel)
    time.sleep(0.3)
    screenshot("neuladen-0-leiste-vorher")
    tasten("-k", "F5")
    time.sleep(3.0)
    screenshot("neuladen-1-leiste")
    tasten("-k", "Return")                                  # ohne Neuladen: Suche über dem freien Feld
    time.sleep(1.5)
    check("F5: Leiste neu geladen (Fokus wieder vorn): Enter trifft kein Feld, die Suche bleibt zu",
          state().get("suche_offen") is not True, state().get("suche_offen"))
    tasten(*tasten_neues_fenster(1, frei))
    check("  und mit Token: Tab über die Felder auf „+“, Enter öffnet die Suche",
          wait_until(lambda: state().get("suche_offen") is True, 5), state().get("suche_offen"))
    tasten("-k", "Escape")
    wait_until(lambda: not state().get("suche_offen"), 5)
    time.sleep(0.5)


def suche():
    print("Suche: F5 bei offener Suche")
    n = len(tiles())
    tasten("-M", "logo", "-k", "space", "-m", "logo")
    offen = lambda: state().get("suche_offen") and (suche_window() or {}).get("focused")  # noqa: E731
    check("Suche offen, mit Tastaturfokus", wait_until(offen, 5))
    time.sleep(0.5)
    tasten(TEST + "/A.html?")
    time.sleep(0.8)
    tasten("-k", "F5")
    time.sleep(3.0)
    check("nach F5 weiter offen, mit Tastaturfokus", wait_until(offen, 5))
    screenshot("neuladen-2-suche")
    tasten("viertel")
    time.sleep(0.8)                                         # Vorschläge laden
    tasten("-k", "Return")
    check("F5: Suche neu geladen (Feld leer) und mit Token: „viertel“, Enter teilt in Viertel",
          wait_until(lambda: ausgabe().get("layout") == "quarters", 5), ausgabe().get("layout"))
    check("  keine Kachel geöffnet oder geschlossen", len(tiles()) == n, sorted(t["url"] for t in tiles().values()))
    check("  Suche danach zu", wait_until(lambda: not state().get("suche_offen"), 5))


def notizen():
    print("Notizen (System-Kachel): F5 und Strg+R")
    vorher = set(tiles())
    ctl("befehl", "app.oeffnen", "notizen")
    t = wait_until(lambda: next((t for t in tiles().values() if t["id"] not in vorher), None), 15)
    check("Notizen-Kachel offen", t is not None and t.get("art") == "notizen", t)
    if not t:
        return
    check("Notizen hat den Tastaturfokus", wait_until(lambda: (fenster_system(t) or {}).get("focused"), 10))
    time.sleep(1.5)                                         # Seite geladen, Liste geholt
    basis = "neuladen-%d" % int(time.time())
    tasten(*STRG_N)
    time.sleep(0.5)
    tasten(basis)
    check("vorher: Notiz A gespeichert", wait_until(lambda: notiz_mit(basis), 8), sorted(notizen_dateien()))
    # Zusätze ohne „-“ am Anfang: wtype hielte sie für Optionen
    for name, taste, zusatz in (("F5", ("-k", "F5"), "nachf5"), ("Strg+R", ("-M", "ctrl", "-k", "r", "-m", "ctrl"),
                                                                 "nachstrgr")):
        tasten(*STRG_N)                                     # leere neue Notiz: ohne Neuladen ginge Getipptes dorthin
        time.sleep(0.8)
        tasten(*taste)
        time.sleep(3.0)
        tasten(zusatz)
        inhalt = wait_until(lambda: zusatz in (notiz_mit(basis) or ""), 8)
        check("%s: Seite neu geladen, Liste mit Token geholt, wieder Notiz A offen; Getipptes landet in A" % name,
              inhalt, notiz_mit(basis))
    screenshot("neuladen-3-notizen")
    ctl("close", t["id"])
    wait_until(lambda: t["id"] not in tiles(), 10)


def sperre():
    print("Sperrbildschirm: F5")
    rc, r = ctl("befehl", "passwort.setzen", "neu=" + PW)
    check("Passwort gesetzt (nur für diesen Test)", rc == 0, r)
    ctl("befehl", "sperre.sperren")
    check("gesperrt", wait_until(gesperrt, 10))
    time.sleep(1.5)                                         # Sperr-Seite hat ihren Zustand
    tasten("x")
    time.sleep(0.3)
    tasten("-k", "F5")
    time.sleep(3.0)
    screenshot("neuladen-4-sperre")
    tasten(PW, "-k", "Return")
    check("F5: Sperr-Seite neu geladen (Feld leer) und mit Token: Passwort getippt entsperrt",
          wait_until(lambda: not gesperrt(), 8))


def main():
    print("Neu laden mit F5 und Strg+R (neuladen.js)")
    start_probe_server()
    passwort_weg()
    restart_service()
    tastatur_halten()
    ctl("open", TEST + "/A.html")
    wait_until(lambda: any(t["url"].endswith("/A.html") for t in tiles().values()), 15)
    time.sleep(1.0)
    start = time.time() - 1
    alte_notizen = notizen_dateien()
    try:
        leiste()
        suche()
        notizen()
        sperre()
        zeilen = abgelehnt_401(start)
        check("kein 401 im Journal seit Beginn", not zeilen, zeilen[:5])
        treffer = dateien_mit_schluessel(["/home/one", "/var/tmp"])
        check("das gemerkte Fragment steht in keiner Datei unter /home/one und /var/tmp", not treffer, treffer[:5])
        info("im Profil auf tmpfs: %d Datei(en) mit dem Schlüssel"
             % len(dateien_mit_schluessel(["/run/onehumanity-os/profiles"])))
    finally:
        if gesperrt():
            ctl("befehl", "sperre.entsperren", "passwort=" + PW)
        ctl("befehl", "passwort.entfernen", "alt=" + PW)
        passwort_weg()
        for n in notizen_dateien() - alte_notizen:
            os.remove(os.path.join(NOTIZEN, n))
    finish()


if __name__ == "__main__":
    main()
