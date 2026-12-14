#!/usr/bin/env python3
"""Kopfleiste am Fenster (PLAN.md 3u, cog-Patch 0018, Paket ab +onehumanity18). Als root in der VM (Profil dev),
headless 1280 x 800, Aufteilung Hälften, Abstand 12 px. Virtueller Zeiger (zeiger.py pfad: ein Gerät für den ganzen
Weg, mit Klicken, Drücken und Loslassen) und echte Tasten (wtype). Geprüft:
- Griff: Über jeder Kachel steht im Abstand ein schmaler Griff (Ebene). Ruht der Zeiger darauf, zeigt cog die
  Kopfleiste (Daemon → 'K'); ein Klick darauf gibt der Kachel den Fokus.
- Kante: Ruht der Zeiger an der Oberkante der Seite, erscheint die Kopfleiste (dunkel, 32 px hoch), auch wenn er
  gleich nach dem Eintreten dort stehen bleibt; weiter unten verschwindet sie wieder, noch während er da ist.
- Verlassen: Springt der Zeiger von der Oberkante direkt aus der Kachel (in den Abstand, auf die andere Kachel), geht
  die Kopfleiste nach 450 ms (bis +onehumanity20 blieb sie stehen, PLAN.md 3zc).
- ←, → und ↻ in der Kopfleiste: erst die Seite (link.html → C, zurück, vor; neu geladen: der Testserver sieht C noch
  einmal). Die Seite bekommt die Klicks nicht (sonst folgte link.html wieder dem Link).
- ← und → im Feld: Hat die Suche eine Kachel ersetzt, holt ← in der Kopfleiste die alte an ihren Platz zurück, →
  wieder die neue.
- Ziehen an der Kopfleiste auf das andere Feld: Die Kacheln tauschen; mit Esc unterwegs bleibt alles, wie es war.
- Doppelklick: die Kachel allein, noch einmal: die Aufteilung wie vorher.
- Ziehen am Griff (Ebene, wie Alt+Ziehen): tauschen.
- ×: Die Kachel schließt.
- In der Mitte steht bei Web-Kacheln die Domain; System-Kacheln tragen ihren Namen (Notizen). cog schreibt ins Log,
  welches von beiden („Kopfleiste an: domain|name|leer“). Apps: test_a2.
Screenshots: kopfleiste-*.png.
"""
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (KOPF_H, TEST, _pixels, check, cog_nr, ctl, finish, info, kopf_knopf, kopf_zeigen,  # noqa: E402
                 log_von, restart_service, screenshot, sh, start_probe_server, state, suche_window, tastatur_halten,
                 tasten, tiles, wait_painted, wait_until, wayland_display, zeiger_pfad)

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1280, 800
DUNKEL = 70                   # Kopfleiste: #1c1c1e zu 92 % über der Seite, jeder Kanal darunter
pfad, zeigen, knopf = zeiger_pfad, kopf_zeigen, kopf_knopf


def zeiger(*args):
    sh(["runuser", "-u", "one", "--", "env", "WAYLAND_DISPLAY=" + wayland_display(), "python3",
        os.path.join(HERE, "zeiger.py")] + [str(a) for a in args + (W, H)], check_rc=True)


def kopf(key):
    return [z for z in log_von(key).splitlines() if "(Patch 0018)" in z]


def neu_im_log(key, text, vorher, timeout=6):
    """Kam nach den ersten vorher Zeilen von Patch 0018 eine mit text?"""
    return wait_until(lambda: any(text in z for z in kopf(key)[vorher:]), timeout)


def px(x, y):
    w, _h, raw = _pixels()
    i = (y * w + x) * 3
    return tuple(raw[i:i + 3])


def dunkel(x, y):
    return all(k < DUNKEL for k in px(x, y))


def rect(tid):
    t = tiles().get(tid)
    return t and (t["rect"]["x"], t["rect"]["y"], t["rect"]["w"], t["rect"]["h"])


def url(tid):
    t = tiles().get(tid) or {}
    return t.get("current_url") or t.get("url") or ""


def kachel_mit(url_ende, ausser=()):
    for i, t in tiles().items():
        if i not in ausser and (t.get("current_url") or t.get("url") or "").endswith(url_ende):
            return i
    return None


def hits(pfad_):
    with urllib.request.urlopen(TEST + "/hits", timeout=5) as r:
        return json.loads(r.read()).count(pfad_)


def layout():
    return state()["outputs"][0]["layout"]


def fokus():
    return state().get("focused_tile")


def aus_der_suche(adresse):
    """Super+Leertaste, Adresse, Enter: Die Suche liegt über der aktiven Kachel, das Neue ersetzt sie (wie
    test_verlauf)."""
    tasten("-M", "logo", "-k", "space", "-m", "logo")
    if not wait_until(lambda: state().get("suche_offen") and (suche_window() or {}).get("focused"), 5):
        return False
    time.sleep(0.5)
    tasten(adresse)
    time.sleep(0.8)
    tasten("-k", "Return")
    return True


def anfang(links, rechts):
    """Frische Sitzung, Hälften, links und rechts je eine Seite des Testservers. Rückgabe: beide Kennungen."""
    restart_service()
    tastatur_halten()
    ctl("layout", "halves", "--output", "HEADLESS-1")
    ctl("open", TEST + links)
    ctl("open", TEST + rechts)
    wait_until(lambda: len(tiles()) == 2, 15)
    wait_painted()
    time.sleep(1.0)
    ts = sorted(tiles().values(), key=lambda t: t["rect"]["x"])
    return ts[0]["id"], ts[1]["id"]


def kopf_namen():
    """ONEHUMANITY_COG_KOPF_NAME aller laufenden cog (nur System- und App-Kacheln haben einen)."""
    namen = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open("/proc/%s/comm" % pid) as f:
                if f.read().strip() != "cog":
                    continue
            with open("/proc/%s/environ" % pid, "rb") as f:
                env = f.read().split(b"\0")
        except OSError:
            continue
        namen += [e.split(b"=", 1)[1].decode("utf-8", "replace") for e in env
                  if e.startswith(b"ONEHUMANITY_COG_KOPF_NAME=")]
    return namen


def griff_und_kante(links, rechts):
    lr, rr = rect(links), rect(rechts)
    for name, (x, _y, w, _h) in (("links", lr), ("rechts", rr)):
        pille, daneben = px(x + w // 2, 5), px(x + 30, 5)
        check("Griff über der Kachel %s (Ebene, im Abstand)" % name, sum(pille) - sum(daneben) >= 90,
              (pille, daneben))
    key = "tile-" + links
    v = len(kopf(key))
    x, y, w, _h = lr
    p = pfad(x + w // 2, y + 200, 150, x + w // 2, y + 3, 2500, x + w // 2, y + 300, 3000, warten=False)
    an = neu_im_log(key, "Kopfleiste an", v, 6)
    time.sleep(0.3)
    farbe = px(x + 200, y + 16)
    screenshot("kopfleiste-1-kante")
    check("Kante: Ruht der Zeiger an der Oberkante, zeigt cog die Kopfleiste", an and all(k < DUNKEL for k in farbe),
          (kopf(key)[v:], farbe))
    check("Kante: In der Mitte steht die Domain", any("Kopfleiste an: domain" in z for z in kopf(key)[v:]),
          kopf(key)[v:])
    check("Kante: unter der Kopfleiste ist die Seite (32 px)", not dunkel(x + 200, y + KOPF_H + 6),
          px(x + 200, y + KOPF_H + 6))
    weg = neu_im_log(key, "Kopfleiste aus", v, 6)
    check("Kante: weiter unten verschwindet sie wieder (der Zeiger ist noch da)", weg and p.poll() is None,
          (kopf(key)[v:], p.poll()))
    p.wait(30)

    key = "tile-" + rechts
    x, _y, w, _h = rr
    v = len(kopf(key))
    p = pfad(x + w // 2, 5, 2000, warten=False)
    an = neu_im_log(key, "Kopfleiste an", v, 5)
    screenshot("kopfleiste-2-griff")
    p.wait(30)
    check("Griff: Ruht der Zeiger darauf, zeigt cog die Kopfleiste der Kachel darunter", an, kopf(key)[v:])


def verlassen(links, rechts):
    """Springt der Zeiger von der Oberkante direkt aus der Kachel, geht die Kopfleiste trotzdem nach 450 ms. Bis
    +onehumanity20 blieb sie dann stehen (PLAN.md 3zc): Erschien sie unter dem ruhenden Zeiger, galt er weiter als auf
    der Seite, und deren Verlassen plante kein Verstecken. Erst Ruhe in der linken Kachel (die Kopfleiste vom Griff
    geht dann), dann je einmal von der Oberkante in den Abstand neben der Kachel und auf die andere Kachel."""
    lr, rr = rect(links), rect(rechts)
    key = "tile-" + rechts
    x, y, _w, h = rr
    ruhe = (lr[0] + lr[2] // 2, lr[1] + 400, 200)
    pfad(*ruhe)
    time.sleep(2)
    for name, ziel in (("in den Abstand daneben", (x - 6, y + h // 2, 200)), ("auf die andere Kachel", ruhe)):
        v = len(kopf(key))
        pfad(*zeigen(rr, halten=900))
        an = neu_im_log(key, "Kopfleiste an", v, 5)
        v2 = len(kopf(key))
        pfad(*ziel)
        weg = neu_im_log(key, "Kopfleiste aus", v2, 3)
        time.sleep(0.3)
        if name.startswith("auf"):
            screenshot("kopfleiste-6-verlassen")
        check("Verlassen %s: Die Kopfleiste geht" % name, an and weg and not dunkel(x + 200, y + 16),
              (kopf(key)[v:], px(x + 200, y + 16)))
        pfad(*ruhe)
        time.sleep(1)


def seite_zurueck_vor(links):
    """links zeigt link.html (ganz ein Link auf C)."""
    key = "tile-" + links
    r = rect(links)
    zeiger("klick", r[0] + r[2] // 2, r[1] + r[3] // 2)
    check("Link: C in derselben Kachel", wait_until(lambda: url(links).endswith("/C.html?von=link"), 10), url(links))
    time.sleep(0.5)
    v = len(kopf(key))
    pfad(*zeigen(r) + knopf(r, "zurueck") + (-800,))
    wait_until(lambda: url(links).endswith("/link.html"), 10)
    time.sleep(1.0)                                   # bekäme die Seite den Klick, folgte sie jetzt dem Link
    check("← in der Kopfleiste: zurück auf der Seite, die Seite bekommt den Klick nicht",
          url(links).endswith("/link.html") and neu_im_log(key, "Kopfleiste: zurueck", v, 1),
          (url(links), kopf(key)[v:]))
    pfad(*zeigen(r) + knopf(r, "vor") + (-800,))
    check("→ in der Kopfleiste: wieder C", wait_until(lambda: url(links).endswith("/C.html?von=link"), 10)
          and neu_im_log(key, "Kopfleiste: vor", v, 1), (url(links), kopf(key)[v:]))
    time.sleep(0.5)
    n = hits("/C.html")
    pfad(*zeigen(r) + knopf(r, "neu") + (-800,))
    check("↻ in der Kopfleiste: Die Seite lädt neu (der Testserver sieht C noch einmal)",
          wait_until(lambda: hits("/C.html") > n, 10) and url(links).endswith("/C.html?von=link"),
          (n, hits("/C.html"), url(links)))


def feld_zurueck_vor(rechts):
    """rechts zeigt B; die Suche ersetzt B durch D. ← in Ds Kopfleiste holt B zurück, → in Bs wieder D."""
    r = rect(rechts)
    zeiger("klick", r[0] + r[2] // 2, r[1] + r[3] // 2)
    wait_until(lambda: fokus() == rechts, 5)
    check("Suche über B offen", aus_der_suche(TEST + "/D.html"))
    d = wait_until(lambda: kachel_mit("/D.html"), 10)
    check("Suche: D ersetzt B im selben Feld", d and rect(d) == r and rechts not in tiles(), tiles())
    if not d:
        return
    wait_until(lambda: (tiles().get(d) or {}).get("zurueck"), 5)
    wait_painted()
    time.sleep(1.0)
    v = len(kopf("tile-" + d))
    pfad(*zeigen(r) + knopf(r, "zurueck") + (-800,))
    b = wait_until(lambda: kachel_mit("/B.html"), 10)
    check("← in der Kopfleiste im Feld: B kommt an ihrem Platz wieder, D ist zu",
          b and rect(b) == r and wait_until(lambda: d not in tiles(), 5) and neu_im_log("tile-" + d, "zurueck", v, 1),
          (tiles(), kopf("tile-" + d)[v:]))
    if not b:
        return
    wait_until(lambda: (tiles().get(b) or {}).get("vor"), 5)
    wait_painted()
    time.sleep(1.0)
    pfad(*zeigen(r) + knopf(r, "vor") + (-800,))
    d2 = wait_until(lambda: kachel_mit("/D.html"), 10)
    check("→ in der Kopfleiste im Feld: wieder D an derselben Stelle", d2 and rect(d2) == r, tiles())


def ziehen_und_esc(links, rechts):
    lr, rr = rect(links), rect(rechts)
    key = "tile-" + links
    v = len(kopf(key))
    x, y, _w, _h = lr
    p = pfad(*zeigen(lr) + (x + 300, y + 16, "d150", x + 360, y + 120, 150, rr[0] + 300, rr[1] + 300, 1500,
                            rr[0] + 300, rr[1] + 300, "u500"), warten=False)
    neu_im_log(key, "Kopfleiste: zug", v, 6)
    time.sleep(0.6)
    screenshot("kopfleiste-3-ziehen")
    p.wait(30)
    check("Ziehen an der Kopfleiste aufs andere Feld: Die Kacheln tauschen",
          wait_until(lambda: rect(links) == rr and rect(rechts) == lr, 5), (rect(links), rect(rechts), kopf(key)[v:]))

    # jetzt rechts die erste, links die zweite: die linke (rechts) ein Stück ziehen, Esc
    lr, rr = rect(rechts), rect(links)
    key = "tile-" + rechts
    v = len(kopf(key))
    x, y, _w, _h = lr
    p = pfad(*zeigen(lr) + (x + 300, y + 16, "d150", rr[0] + 300, rr[1] + 300, 2500, rr[0] + 300, rr[1] + 300, "u300"),
             warten=False)
    neu_im_log(key, "Kopfleiste: zug", v, 6)
    time.sleep(0.5)
    tasten("-k", "Escape")
    p.wait(30)
    time.sleep(1.0)
    check("Esc beim Ziehen: Nichts tauscht", rect(rechts) == lr and rect(links) == rr
          and neu_im_log(key, "Kopfleiste: abbruch", v, 1), (rect(rechts), rect(links), kopf(key)[v:]))


def doppelklick(tid):
    vorher, r = layout(), rect(tid)
    x, y, _w, _h = r
    pfad(*zeigen(r) + (x + 300, y + 16, -20, x + 300, y + 16, -600))
    allein = wait_until(lambda: layout() == "full", 5)
    screenshot("kopfleiste-4-allein")
    voll = rect(tid)
    check("Doppelklick auf die Kopfleiste: die Kachel allein", allein and voll and voll[2] > r[2], (layout(), voll))
    if not voll:
        return
    x, y, _w, _h = voll
    pfad(*zeigen(voll) + (x + 300, y + 16, -20, x + 300, y + 16, -600))
    check("Noch ein Doppelklick: die Aufteilung wie vorher", wait_until(lambda: layout() == vorher, 5)
          and wait_until(lambda: rect(tid) == r, 5), (layout(), rect(tid)))


def griff(links, rechts):
    lr, rr = rect(links), rect(rechts)
    zeiger("klick", lr[0] + lr[2] // 2, lr[1] + lr[3] // 2)
    wait_until(lambda: fokus() == links, 5)
    v = len(kopf("tile-" + rechts))
    zeiger("klick", rr[0] + rr[2] // 2, 5)
    check("Klick auf den Griff: Die Kachel darunter bekommt den Fokus und zeigt ihre Kopfleiste",
          wait_until(lambda: fokus() == rechts, 5) and neu_im_log("tile-" + rechts, "Kopfleiste an", v, 3),
          (fokus(), kopf("tile-" + rechts)[v:]))
    time.sleep(1.5)
    zeiger("ziehen", lr[0] + lr[2] // 2, 5, rr[0] + 300, rr[1] + 300)
    check("Ziehen am Griff: Die Kacheln tauschen", wait_until(lambda: rect(links) == rr and rect(rechts) == lr, 5),
          (rect(links), rect(rechts)))


def schliessen(tid):
    r = rect(tid)
    key = "tile-" + tid
    v = len(kopf(key))
    pfad(*zeigen(r) + knopf(r, "schliessen") + (-800,))
    check("× in der Kopfleiste: Die Kachel schließt", wait_until(lambda: tid not in tiles(), 5)
          and neu_im_log(key, "Kopfleiste: schliessen", v, 1), (tiles(), kopf(key)[v:]))


def notizen():
    ctl("befehl", "app.oeffnen", "notizen")
    n = wait_until(lambda: next((i for i, t in tiles().items() if t.get("art") == "notizen" and t.get("visible")),
                                None), 10)
    check("Notizen offen", n, tiles())
    if not n:
        return
    check("Notizen: cog bekommt den Namen statt einer Adresse", wait_until(lambda: "Notizen" in kopf_namen(), 5),
          kopf_namen())
    wait_painted()
    time.sleep(1.5)
    r = rect(n)
    key = "sys-notizen-" + n
    v = len(kopf(key))
    p = pfad(r[0] + r[2] // 2, r[1] - 6, 2000, warten=False)
    an = neu_im_log(key, "Kopfleiste an", v, 5)
    screenshot("kopfleiste-5-notizen")
    p.wait(30)
    check("Notizen: Kopfleiste über den Griff, mit dem Namen", an and any("Kopfleiste an: name" in z
                                                                       for z in kopf(key)[v:]), kopf(key)[v:])


def main():
    if cog_nr() < 18:
        check("cog ab +onehumanity18 (Patch 0018)", False, cog_nr())
        finish()
    start_probe_server()
    links, rechts = anfang("/link.html", "/B.html")
    info("Kacheln: %s" % {i: (t["url"], t["rect"]) for i, t in tiles().items()})
    griff_und_kante(links, rechts)
    verlassen(links, rechts)
    seite_zurueck_vor(links)
    feld_zurueck_vor(rechts)

    links, rechts = anfang("/A.html", "/B.html")
    ziehen_und_esc(links, rechts)
    doppelklick(rechts)                     # steht jetzt links
    griff(rechts, links)
    schliessen(rechts)
    notizen()
    finish()


if __name__ == "__main__":
    main()
