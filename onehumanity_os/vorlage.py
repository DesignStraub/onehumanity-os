"""Vorlagen-Kachel (E4): Text mit Platzhaltern wie {zeit}, die das System ersetzt.

- Feste Liste der Variablen (Whitelist, nur lesbar). Geheimes (Token, Pfade, URLs) steht nie darauf.
- Unbekannte Platzhalter bleiben Text; die Suche (Bearbeiten) markiert sie als Fehler.
- Die Kachel setzt alles mit textContent. Diese Datei liefert nur Daten, nie HTML.
- zeit: bei jeder Abfrage frisch; alle anderen höchstens alle 5 s neu ermittelt.
- Sprache des Systems (21.12., PLAN.md 3zh): Werte, Beschreibungen und der Standardtext (solange keiner gespeichert
  ist) auf Deutsch oder Englisch. Ein eigener Text bleibt, wie er ist.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

from .core import ApiError

VARIABLEN = (
    ("zeit", "Uhrzeit (HH:MM:SS)"),
    ("datum", "Datum (TT.MM.JJJJ)"),
    ("akku", "Ladestand des Akkus"),
    ("netz", "Netzverbindung"),
    ("arbeitsraum", "zuletzt geladener oder gespeicherter Arbeitsraum"),
    ("layout", "Aufteilung des aktiven Bildschirms"),
    ("kacheln_anzahl", "Zahl der offenen Fenster"),
    ("stromsparen", "Stromsparen wirkt gerade (an/aus)"),
    ("netzteil", "Gerät hängt am Netzteil (ja/nein; ohne Akku immer ja)"),
)
VARIABLEN_EN = {
    "zeit": "Time (HH:MM:SS)",
    "datum": "Date (DD/MM/YYYY)",
    "akku": "Battery level",
    "netz": "Network connection",
    "arbeitsraum": "Workspace last loaded or saved",
    "layout": "Layout of the active screen",
    "kacheln_anzahl": "Number of open windows",
    "stromsparen": "Power saving active right now (on/off)",
    "netzteil": "Device is on mains power (yes/no; always yes without a battery)",
}
NAMEN = tuple(n for n, _ in VARIABLEN)
FEHLT = "–"
MAX_TEXT = 2000
STANDARD_TEXT = "Es ist {zeit}. Akku: {akku}. Netz: {netz}. Raum: {arbeitsraum}"
STANDARD_TEXT_EN = "It’s {zeit}. Battery: {akku}. Network: {netz}. Workspace: {arbeitsraum}"
_PLATZHALTER = re.compile(r"\{([A-Za-z0-9_]{1,32})\}")
LAYOUT_TITEL = {"full": "Voll", "halves": "Hälften", "thirds": "Drittel", "columns": "Spalten", "quarters": "Viertel",
                "sixths": "Sechstel", "eighths": "Achtel", "ninths": "Neuntel"}
LAYOUT_TITEL_EN = {"full": "Full", "halves": "Halves", "thirds": "Thirds", "columns": "Columns", "quarters": "Quarters",
                   "sixths": "Sixths", "eighths": "Eighths", "ninths": "Ninths"}
WOERTER_EN = {"verbunden": "connected", "getrennt": "disconnected", "an": "on", "aus": "off", "ja": "yes", "nein": "no"}


def zerlegen(text):
    """Text -> [["text", s] | ["var", name] | ["unbekannt", "{name}"]]. Reine Funktion."""
    out = []
    pos = 0
    for m in _PLATZHALTER.finditer(text):
        if m.start() > pos:
            out.append(["text", text[pos:m.start()]])
        name = m.group(1)
        out.append(["var", name] if name in NAMEN else ["unbekannt", m.group(0)])
        pos = m.end()
    if pos < len(text):
        out.append(["text", text[pos:]])
    return out


def unbekannte(text):
    return sorted({s for k, s in zerlegen(text) if k == "unbekannt"})


def pruefe_text(text):
    """Vorlagentext: Text, höchstens MAX_TEXT Zeichen, keine Steuerzeichen außer Zeilenumbruch."""
    if not isinstance(text, str):
        raise ApiError(400, "bad_text", "Vorlage muss Text sein")
    if len(text) > MAX_TEXT:
        raise ApiError(400, "bad_text", "Vorlage zu lang (höchstens %d Zeichen)" % MAX_TEXT)
    if any((ord(c) < 32 and c not in "\n\t") or ord(c) == 127 for c in text):
        raise ApiError(400, "bad_text", "Steuerzeichen sind nicht erlaubt")
    return text.replace("\t", " ")


# --- Werte aus dem System (Wurzelpfad für Tests austauschbar) ------------------
def _lies(pfad, limit=256):
    try:
        with open(pfad) as f:
            return f.read(limit).strip()
    except (OSError, UnicodeDecodeError):
        return None


def akku(sys_root="/sys", sprache="de"):
    """Erster Akku aus /sys/class/power_supply: "85 %" oder "85 % (lädt)" (englisch "85%", "85% (charging)");
    ohne Akku None."""
    return _akku_text(_akku_roh(sys_root), sprache)


def _akku_text(roh, sprache):
    if roh is None:
        return None
    prozent, laedt = roh
    if sprache == "en":
        return "%d%%%s" % (prozent, " (charging)" if laedt else "")
    return "%d %%%s" % (prozent, " (lädt)" if laedt else "")


def _akku_roh(sys_root="/sys"):
    """(Prozent, lädt) des ersten Akkus; ohne Akku None."""
    base = os.path.join(sys_root, "class", "power_supply")
    try:
        namen = sorted(os.listdir(base))
    except OSError:
        return None
    for n in namen:
        d = os.path.join(base, n)
        if _lies(os.path.join(d, "type")) != "Battery":
            continue
        cap = _lies(os.path.join(d, "capacity"))
        if cap is None or not cap.isdigit() or int(cap) > 100:
            continue
        return int(cap), _lies(os.path.join(d, "status")) == "Charging"
    return None


def netz(proc_root="/proc", sys_root="/sys"):
    """"verbunden" bei Standardroute über ein Gerät im Zustand up, sonst "getrennt"."""
    route = _lies(os.path.join(proc_root, "net", "route"), 64 * 1024) or ""
    for line in route.splitlines()[1:]:
        f = line.split()
        if len(f) >= 4 and f[1] == "00000000" and re.match(r"^[A-Za-z0-9_.-]{1,15}$", f[0]):
            state = _lies(os.path.join(sys_root, "class", "net", f[0], "operstate"))
            if state in ("up", "unknown"):
                return "verbunden"
    return "getrennt"


class Vorlage:
    """Vorlagentext (Datei vorlage.json im Zustandsverzeichnis) und Variablenwerte."""

    def __init__(self, core, state_dir, sys_root="/sys", proc_root="/proc", uhr=time.time):
        self.core = core
        self.path = os.path.join(state_dir, "vorlage.json")
        self.sys_root, self.proc_root = sys_root, proc_root
        self.uhr = uhr
        self._lock = threading.Lock()
        self._cache = None
        self._cache_t = -1e9
        self.text = STANDARD_TEXT
        self.eigen = False          # ohne gespeicherten Text: Standardtext in der Sprache des Systems
        self.fehler = None
        self._laden()

    def _laden(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW)
        except FileNotFoundError:
            return
        except OSError as e:
            self.fehler = "vorlage.json nicht lesbar: %s" % e.strerror
            return
        with os.fdopen(fd, "rb") as f:
            raw = f.read(16 * 1024 + 1)
        try:
            obj = json.loads(raw.decode("utf-8"))
            if not isinstance(obj, dict) or set(obj) != {"text"}:
                raise ValueError("nur {\"text\": …} erlaubt")
            self.text = pruefe_text(obj["text"])
            self.eigen = True
        except (ValueError, UnicodeDecodeError, ApiError) as e:
            self.fehler = "vorlage.json ungültig – %s" % (getattr(e, "message", None) or e)

    def setzen(self, text):
        text = pruefe_text(text)
        data = json.dumps({"text": text}, ensure_ascii=False).encode("utf-8")
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, self.path)
        with self._lock:
            self.text = text
            self.eigen = True
            self.fehler = None
        self.core.notify()
        return {"gespeichert": True, "unbekannt": unbekannte(text)}

    def _sprache(self):
        f = getattr(self.core, "extra_state", {}).get("sprache")
        return f() if f is not None else "de"

    def _text(self, sprache):
        """Gespeicherter Text, sonst der Standardtext in dieser Sprache (Aufrufer hält das Lock)."""
        if self.eigen:
            return self.text
        return STANDARD_TEXT_EN if sprache == "en" else STANDARD_TEXT

    def _langsam(self):
        """Alles außer zeit/datum: höchstens alle 5 s neu, unabhängig von der Sprache (werte übersetzt)."""
        now = time.monotonic()
        with self._lock:
            if self._cache is not None and now - self._cache_t < 5.0:
                return self._cache
        snap = self.core.snapshot()
        aktiv = None
        for o in snap["outputs"]:
            if any(t["id"] == snap.get("focused_tile") for t in o["tiles"]):
                aktiv = o
        aktiv = aktiv or (snap["outputs"][0] if snap["outputs"] else None)
        werte = {
            "akku": _akku_roh(self.sys_root),
            "netz": netz(self.proc_root, self.sys_root),
            "arbeitsraum": snap.get("arbeitsraum"),
            "layout": aktiv["layout"] if aktiv else None,
            "kacheln_anzahl": str(sum(len(o["tiles"]) for o in snap["outputs"])),
        }
        strom = snap.get("stromsparen")         # einstellungen.stromsparen_zustand (fehlt nur in Tests ohne Daemon)
        if isinstance(strom, dict):
            werte["stromsparen"] = "an" if strom.get("wirksam") else "aus"
            werte["netzteil"] = "ja" if strom.get("netzteil") else "nein"
        with self._lock:
            self._cache, self._cache_t = werte, now
        return werte

    def werte(self, sprache=None):
        en = (self._sprache() if sprache is None else sprache) == "en"
        t = time.localtime(self.uhr())
        w = dict(self._langsam())
        w["akku"] = _akku_text(w["akku"], "en" if en else "de")
        if w["layout"]:
            w["layout"] = (LAYOUT_TITEL_EN if en else LAYOUT_TITEL).get(w["layout"], w["layout"])
        if en:
            for n in ("netz", "stromsparen", "netzteil"):
                if n in w:
                    w[n] = WOERTER_EN.get(w[n], w[n])
        w["zeit"] = time.strftime("%H:%M:%S", t)
        w["datum"] = time.strftime("%d/%m/%Y" if en else "%d.%m.%Y", t)
        return {n: (w.get(n) if w.get(n) not in (None, "") else FEHLT) for n in NAMEN}

    def fuer_kachel(self):
        """Antwort für die Vorlagen-Kachel (Rolle vorlage): nur Text-Teile und Werte."""
        s = self._sprache()
        with self._lock:
            text = self._text(s)
        return {"teile": zerlegen(text), "werte": self.werte(s)}

    def fuer_bearbeiten(self):
        """Antwort für die Suche (Bearbeiten): Text, Variablenliste, unbekannte Platzhalter."""
        s = self._sprache()
        with self._lock:
            text, fehler = self._text(s), self.fehler
        return {"text": text, "variablen": [{"name": n, "beschreibung": VARIABLEN_EN[n] if s == "en" else b}
                                            for n, b in VARIABLEN],
                "unbekannt": unbekannte(text), "fehler": fehler, "max": MAX_TEXT}
