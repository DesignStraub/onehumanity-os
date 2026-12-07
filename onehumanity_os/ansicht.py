"""Ansicht (7.12.): eine Datei aus ~/Dateien in einer eigenen System-Kachel zeigen – Bilder, Text und PDF.

Die Kachel ist eine Seite des Daemons (Rolle "ansicht", eigenes Token) und liegt wie alle System-Kacheln in `kern`.
Sie liest nur die Datei, die man geöffnet hat: Der Daemon gibt jeder Ansicht eine zufällige Kennung (128 Bit) und
merkt sich dazu Ordner und Name; die Seite fragt mit dieser Kennung (GET /api/ansicht/<kennung>/inhalt).

PDF zeigt WebKit selbst (eingebauter Betrachter): Die Seite lädt die Bytes und navigiert sich auf eine blob:-Adresse.
Damit ein Link in einer PDF die Kachel nie auf eine fremde Website führt (sie liegt nicht in der Web-cgroup und
erreicht den Daemon), sperrt ein Inhaltsfilter von WebKit jedes Laden über http(s) und ws(s) außer zum Daemon.
"""
from __future__ import annotations

import json

# Nur diese Typen (dateien.typ) öffnet die Ansicht. Audio und Video bräuchten GStreamer-Pakete (offen, Frage 5),
# Dokumente (odt, docx …) einen Betrachter, den es auf dem Gerät nicht gibt.
TYPEN = ("bild", "text", "pdf")
MAX_TEXT = 1024 * 1024            # Text: höchstens 1 MB, der Rest wird abgeschnitten (und so gemeldet)
MAX_PDF = 32 * 1024 * 1024        # PDF: wird ganz in den Speicher gelesen; größere lehnt der Daemon ab (413)


def inhaltsfilter(port):
    """Regeln für den Inhaltsfilter (cog --content-filter) der Ansicht-Kachel als JSON-Text: jedes Laden über
    http(s) und ws(s) gesperrt, außer zum Daemon auf 127.0.0.1:<port>. blob: (die PDF) und die eingebauten Seiten
    des PDF-Betrachters betrifft er nicht."""
    if not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536:
        raise ValueError("ungültiger Port")
    return json.dumps([
        {"trigger": {"url-filter": "^https?:"}, "action": {"type": "block"}},
        {"trigger": {"url-filter": "^wss?:"}, "action": {"type": "block"}},
        {"trigger": {"url-filter": "^http://127\\.0\\.0\\.1:%d/" % port}, "action": {"type": "ignore-previous-rules"}},
    ])
