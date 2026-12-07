#!/usr/bin/env python3
"""Gemeinsame Zwischenablage (PLAN.md 3l, Vorschlag 2; cog-Patch 0005, Paket ab +onehumanity5). Als root in der VM
(Profil dev), headless.

Vorher: Jede Kachel ist ein eigener cog-Prozess, WPE hält die Zwischenablage im Prozess; in A kopiert, kam in B
nichts an. Und Text mit Umlauten kam auch in derselben Kachel falsch an: WebKit liest das Pasteboard als Latin-1
(aus „ü“ wurde „Ã¼“). Geprüft mit der Testseite /zwa.html (F2 markiert die Quelle, F4 springt ins leere Feld):
- A -> B mit Strg+C / Strg+V, auch Umlaute, € und CJK; B -> A; in derselben Kachel
- Text über ASCII hinaus fügt WebKit auf Anweisung von cog mit InsertText ein (input-Ereignis „insertText“, das
  paste-Ereignis bleibt), reiner ASCII-Text nimmt den gewohnten Weg („insertFromPaste“)
- 1 MB ASCII-Text (mehr als der Puffer einer Pipe) und viele Zeilen mit Umlauten kommen vollständig an
- Kopieren per Knopf in der Seite (Auswahl und execCommand("copy") beim Klick) und eigener Text einer Seite
  (clipboardData.setData("text/plain") im copy-Ereignis), auch in derselben Kachel
- schließt die Kachel, die zuletzt kopiert hat, behält eine andere den übernommenen Text
- Strg+C auf der Seite außerhalb von Feldern (WPE kann das allein nicht; cog-Skript): HTML in derselben Kachel
  (Absatz mit fett in ein Feld mit contenteditable), Umlaute, € und CJK richtig, fett bleibt; Strg+A und Strg+C,
  eingefügt in einer anderen Kachel
- über 4 MiB: die Auswahl hat keinen Text, andere Kacheln fügen nichts ein; in der Kachel selbst geht es, auch wenn
  sie beim Kopieren noch beschäftigt ist (cog entscheidet erst, wenn WebKit liest)
- Seiten lesen die Zwischenablage nicht selbst (execCommand("paste") und readText, beim Laden und beim Klick)
- keine Kachel endet von selbst (kein Absturz)
"""
import os
import re
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (TEST, check, ctl, finish, info, reports, restart_service, sh, start_probe_server,  # noqa: E402
                 state, suche_window, tasten, tiles, wait_until, wayland_display)

HERE = os.path.dirname(os.path.abspath(__file__))
T1 = "Zwischenablage A: Grüße aus Köln, 5 € – 漢字 – Ende A"
T2 = "Zwischenablage B: Straße, Œuvre, 東京 – Ende B"
EIGEN = "Eigener Text: Grüße – € – 漢字 (setData)"          # wie EIGEN in /zwa.js
REICH = "Reich: Grüße fett – 5 € – 漢字"                    # Text des Absatzes #r
GROSS = 1000000
ZU_GROSS = 5 * 1024 * 1024
ZEILEN = 2000


def zeilen_text(n):
    """Wie ?zeilen=n in /zwa.js."""
    return "".join("Zeile %d: Grüße – € – 漢字\n" % i for i in range(n))


def summe(text):
    """Wie summe() in /zwa.js: über UTF-16-Einheiten, s = s * 31 + c (32 Bit)."""
    s = 0
    roh = text.encode("utf-16-le")
    for i in range(0, len(roh), 2):
        s = (s * 31 + (roh[i] | roh[i + 1] << 8)) & 0xffffffff
    return str(s)


def cog_stufe():
    _rc, v, _e = sh(["dpkg-query", "-W", "-f", "${Version}", "cog"])
    m = re.search(r"\+onehumanity([0-9]+)\Z", v.strip())
    return int(m.group(1)) if m else 0


def berichte(name, art):
    return [r for r in reports() if r.get("seite") == "zwa" and r.get("name") == name and r.get("art") == art]


def oeffnen(name, **params):
    alt = set(tiles())
    vorher = len(berichte(name, "bereit"))
    ctl("open", TEST + "/zwa.html?" + urllib.parse.urlencode(dict(name=name, **params)), "--output", "HEADLESS-1")
    neu = wait_until(lambda: set(tiles()) - alt, 10) or set()
    wait_until(lambda: len(berichte(name, "bereit")) > vorher, 15)
    time.sleep(0.5)
    return sorted(neu)[0] if neu else None


def zeiger(art, x, y):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py"), art, str(x), str(y), "1280", "800"], check_rc=True)


def fokus(tid):
    ctl("focus", tid)
    wait_until(lambda: state().get("focused_tile") == tid, 5)
    time.sleep(0.4)


def kopieren(tid, name, markieren="F2"):
    """Markieren (F2: Feld #q, F6: Absatz #r) und Strg+C, oder F8 (eigener Text der Seite); wartet auf das
    copy-Ereignis, dann hat WebKit die Taste verarbeitet."""
    fokus(tid)
    vorher = len(berichte(name, "copy"))
    tasten("-k", markieren)
    if markieren != "F8":
        time.sleep(0.2)
        tasten("-M", "ctrl", "-k", "c", "-m", "ctrl")
    kopiert = wait_until(lambda: len(berichte(name, "copy")) > vorher, 30)
    time.sleep(0.5)
    return bool(kopiert)


def einfuegen(tid, name, warten=5, reich=False):
    """Strg+V ins leere Feld der Kachel (reich: in #k); gibt (Bericht über den Inhalt danach oder None, Sekunden)."""
    fokus(tid)
    art = "eingefuegt-reich" if reich else "eingefuegt"
    vorher = len(berichte(name, art))
    tasten("-k", "F7" if reich else "F4")
    time.sleep(0.2)
    start = time.time()
    tasten("-M", "ctrl", "-k", "v", "-m", "ctrl")
    neu = wait_until(lambda: berichte(name, art)[vorher:], warten)
    return (neu[-1] if neu else None), time.time() - start


def ist(bericht, text):
    return bool(bericht) and bericht.get("n") == str(len(text)) and bericht.get("summe") == summe(text)


def von_cog(bericht):
    return bool(bericht) and bericht.get("typ") == "insertText" and bericht.get("paste") == "1"


def von_webkit(bericht):
    return bool(bericht) and bericht.get("typ") == "insertFromPaste" and bericht.get("paste") == "1"


def zeigen(bericht):
    if not bericht:
        return "nichts eingefügt"
    return "n=%s typ=%s paste=%s fett=%s Anfang %r Ende %r" % (
        bericht.get("n"), bericht.get("typ"), bericht.get("paste"), bericht.get("fett"),
        bericht.get("anfang", "")[:50], bericht.get("ende"))


def lesen_geht_nicht(bericht):
    t = bericht.get("anfang", "") if bericht else ""
    return t.startswith("paste:false:0 ") and "readText:OK" not in t


def main():
    print("Gemeinsame Zwischenablage (Vorschlag 2)")
    seit = int(time.time())
    stufe = cog_stufe()
    check("unser cog mit Patch 0005 (+onehumanity5 oder neuer)", stufe >= 5, stufe)
    start_probe_server()
    restart_service()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    wait_until(lambda: suche_window(), 15)

    a = oeffnen("A", text=T1)
    b = oeffnen("B", text=T2)
    check("Kacheln A und B offen", a and b, tiles())
    bereit = berichte("A", "bereit")
    if bereit:
        info("navigator.clipboard: %s, isSecureContext: %s" % (bereit[-1].get("api"), bereit[-1].get("sicher")))

    check("Strg+C in A kommt bei der Seite an (copy-Ereignis)", kopieren(a, "A"))
    r, _s = einfuegen(b, "B")
    check("A -> B: Strg+C in A, Strg+V in B (Umlaute, €, CJK)", ist(r, T1), zeigen(r))
    check("  mit InsertText (input „insertText“, das paste-Ereignis bleibt)", von_cog(r), zeigen(r))

    kopieren(b, "B")
    r, _s = einfuegen(a, "A")
    check("B -> A", ist(r, T2), zeigen(r))

    kopieren(a, "A")
    r, _s = einfuegen(a, "A")
    check("in derselben Kachel (vorher wurde dort aus „ü“ „Ã¼“)", ist(r, T1), zeigen(r))
    r, _s = einfuegen(b, "B")
    check("... und danach in B", ist(r, T1), zeigen(r))

    # Reiner ASCII-Text: gewohnter Weg von WebKit; 1 MB ist mehr als der Puffer einer Pipe
    c = oeffnen("C", gross=GROSS, text="Ende C")
    kopieren(c, "C")
    r, dauer = einfuegen(b, "B", warten=20)
    check("1 MB ASCII-Text vollständig in B (Länge und Prüfsumme)", ist(r, "x" * GROSS + "Ende C"), zeigen(r))
    check("  auf dem gewohnten Weg von WebKit (insertFromPaste, paste-Ereignis)", von_webkit(r), zeigen(r))
    info("1 MB ASCII: %.2f s von Strg+V bis zum Bericht" % dauer)

    # Viele Zeilen mit Umlauten: mit InsertText, die Zeilenumbrüche bleiben
    f = oeffnen("F", zeilen=ZEILEN, text="Ende F")
    kopieren(f, "F")
    r, dauer = einfuegen(a, "A", warten=30)
    erwartet = zeilen_text(ZEILEN) + "Ende F"
    check("%d Zeilen mit Umlauten, € und CJK vollständig in A (%d Zeichen)" % (ZEILEN, len(erwartet)),
          ist(r, erwartet) and von_cog(r), zeigen(r))
    info("%d Zeilen: %.2f s von Strg+V bis zum Bericht" % (ZEILEN, dauer))

    # Knopf „Kopieren“ in B: Auswahl und execCommand("copy") beim Klick (der Knopf liegt oben links im Feld von B)
    k = tiles()[b]["rect"]
    vorher = len(berichte("B", "kopiert"))
    fokus(b)
    zeiger("klick", k["x"] + 80, k["y"] + 98)
    kopiert = wait_until(lambda: berichte("B", "kopiert")[vorher:], 5)
    check("Knopf in B: execCommand(\"copy\") beim Klick", kopiert and kopiert[0].get("anfang") == "OK", kopiert)
    time.sleep(0.6)
    r, _s = einfuegen(a, "A")
    check("kopiert per Knopf in B, eingefügt in A", ist(r, T2), zeigen(r))

    # Eigener Text der Seite (copy-Ereignis, setData("text/plain")): WebKit schreibt nur den Typ „text/plain“
    kopieren(b, "B", markieren="F8")
    r, _s = einfuegen(a, "A")
    check("eigener Text einer Seite (setData im copy-Ereignis) in A", ist(r, EIGEN), zeigen(r))
    r, _s = einfuegen(b, "B")
    check("  und in B selbst", ist(r, EIGEN), zeigen(r))

    # B hat zuletzt angeboten: B zu, A behält den übernommenen Text
    ctl("close", b)
    wait_until(lambda: b not in tiles(), 5)
    time.sleep(0.5)
    r, _s = einfuegen(a, "A")
    check("Kachel B (Quelle) zu: A behält den übernommenen Text", ist(r, EIGEN), zeigen(r))

    # HTML in derselben Kachel: Absatz #r (fett, Umlaute, €, CJK) ins Feld #k (contenteditable)
    kopieren(a, "A", markieren="F6")
    r, _s = einfuegen(a, "A", reich=True)
    check("HTML in derselben Kachel: Umlaute, € und CJK richtig", ist(r, REICH), zeigen(r))
    check("  „fett“ bleibt fett (HTML, nicht nur Text)", r and r.get("fett") == "1", zeigen(r))

    # Strg+A und Strg+C auf der Seite (nicht in einem Feld), eingefügt in C
    fokus(a)
    tasten("-k", "F9")
    time.sleep(0.2)
    vorher = len(berichte("A", "copy"))
    tasten("-M", "ctrl", "-k", "a", "-m", "ctrl")
    time.sleep(0.2)
    tasten("-M", "ctrl", "-k", "c", "-m", "ctrl")
    check("Strg+A und Strg+C auf der Seite (nicht in einem Feld) kopieren",
          wait_until(lambda: len(berichte("A", "copy")) > vorher, 5))
    time.sleep(0.5)
    r, _s = einfuegen(c, "C", warten=10)
    check("  in C eingefügt: die ganze Seite bis „Ende der Seite“, mit dem Absatz (Umlaute, €, CJK)",
          r and r.get("hat_r") == "1" and "Ende der Seite" in (r.get("ende") or ""), zeigen(r))

    # Über 4 MiB: die Auswahl hat keinen Text; D selbst ist beim Kopieren und Einfügen beschäftigt (5 MiB im Feld)
    d = oeffnen("D", gross=ZU_GROSS, text="Ende D")
    kopieren(d, "D")
    r, _s = einfuegen(a, "A", warten=3)
    check("über 4 MiB: A fügt nichts ein (statt eines älteren Textes)", not r or r.get("n") == "0", zeigen(r))
    r, dauer = einfuegen(d, "D", warten=60)
    check("  in D selbst geht es (wie bisher)", ist(r, "x" * ZU_GROSS + "Ende D"), zeigen(r))
    info("5 MiB in D: %.2f s" % dauer)

    e = oeffnen("E", lesen="1")
    lesen = wait_until(lambda: berichte("E", "lesen-laden"), 5)
    check("Seite liest die Zwischenablage nicht selbst: beim Laden (execCommand(\"paste\"), readText)",
          lesen and lesen_geht_nicht(lesen[0]), lesen and lesen[0].get("anfang"))
    k = tiles()[e]["rect"]
    fokus(e)
    zeiger("klick", k["x"] + 80, k["y"] + 190)              # Knopf „Lesen“
    lesen = wait_until(lambda: berichte("E", "lesen-klick"), 5)
    check("  und beim Klick", lesen and lesen_geht_nicht(lesen[0]), lesen and lesen[0].get("anfang"))

    offen = tiles()
    check("A, C, D, E und F laufen noch", all(t in offen for t in (a, c, d, e, f)), sorted(offen))
    _rc, log, _e = sh(["journalctl", "-t", "onehumanity-os", "--since", "@%d" % seit, "-o", "cat", "--no-pager"])
    von_selbst = [z for z in log.splitlines() if re.search(r"Kachel \S+ beendet \(Code", z)]
    check("keine Kachel ist von selbst beendet (kein Absturz)", not von_selbst, von_selbst[-3:])
    finish()


if __name__ == "__main__":
    main()
