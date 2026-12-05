"""Prüfung von Kachel-URLs: nur http und https.

Lehnt ab: andere Schemas (file:, javascript:, data:, about:, ...), Steuer- und
Leerzeichen, Zugangsdaten in der URL, ungültige Ports, zu lange URLs und
Adressen, die auf die Daemon-API selbst zeigen.

Einzige Ausnahme (App-Store, PLAN.md 3c): installierte Apps laufen unter oneapp://<kennung>/ in ihrer eigenen
Kachel. Diese Adressen prüft check_app_url, und nur für die Kennung der Kachel; Arbeitsräume, Favoriten und
kachel.oeffnen nehmen weiter nur http und https an.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import unicodedata
from urllib.parse import quote, urlsplit, urlunsplit

MAX_URL_LEN = 2048
ALLOWED_SCHEMES = ("http", "https")
_DEFAULT_PORTS = {"http": 80, "https": 443}
APP_SCHEMA = "oneapp"
# Kennung einer installierten App (apppaket.kennung): klein, a-z 0-9, Bindestriche nur zwischen Zeichen, max. 63
KENNUNG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
MAX_KENNUNG = 63


class UrlError(ValueError):
    pass


def _bad_char(ch):
    if ch == "\\":
        return True
    cat = unicodedata.category(ch)
    # Cc: Steuerzeichen, Cf: Formatzeichen (z. B. Bidi-Overrides), Z*: Leerraum
    return cat in ("Cc", "Cf", "Zs", "Zl", "Zp")


def _is_loopback_host(host):
    h = host.lower().rstrip(".")
    if h == "localhost" or h.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(h.strip("[]"))
        return ip.is_loopback or ip.is_unspecified
    except ValueError:
        pass
    # Alte IPv4-Schreibweisen, die Browser ebenfalls akzeptieren: 127.1, 2130706433, 0x7f.0.0.1
    try:
        ip = ipaddress.ip_address(socket.inet_aton(h))
        return ip.is_loopback or ip.is_unspecified
    except (OSError, ValueError):
        return False


def check_url(url, blocked_ports=()):
    """Gibt die normalisierte URL zurück oder wirft UrlError.

    blocked_ports: Ports, die auf Loopback-Adressen nicht geöffnet werden dürfen
    (der Port der Daemon-API).
    """
    if not isinstance(url, str):
        raise UrlError("URL muss ein Text sein")
    if not url:
        raise UrlError("URL ist leer")
    if len(url) > MAX_URL_LEN:
        raise UrlError("URL ist zu lang (max. %d Zeichen)" % MAX_URL_LEN)
    if any(_bad_char(c) for c in url):
        raise UrlError("URL enthält Leer-, Steuer- oder unzulässige Zeichen")
    try:
        parts = urlsplit(url)
    except ValueError as e:
        raise UrlError("URL ist ungültig: %s" % e)
    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise UrlError("Schema nicht erlaubt: %r (nur http, https)" % (parts.scheme or url.split(":", 1)[0]))
    if not url.lower().startswith(scheme + "://"):
        raise UrlError("URL muss mit %s:// beginnen" % scheme)
    if "@" in parts.netloc:
        raise UrlError("Zugangsdaten in der URL sind nicht erlaubt")
    host = parts.hostname
    if not host:
        raise UrlError("URL hat keinen Host")
    try:
        port = parts.port
    except ValueError:
        raise UrlError("ungültiger Port")
    if port == 0:
        raise UrlError("ungültiger Port")
    if not host.startswith("["):
        try:
            host.encode("idna")
        except UnicodeError:
            raise UrlError("ungültiger Hostname")
    effective_port = port if port is not None else _DEFAULT_PORTS[scheme]
    if effective_port in blocked_ports and _is_loopback_host(host):
        raise UrlError("Diese Adresse ist für Kacheln gesperrt")
    return urlunsplit((scheme, parts.netloc, parts.path, parts.query, parts.fragment))


def gueltige_kennung(kennung):
    return isinstance(kennung, str) and len(kennung) <= MAX_KENNUNG and bool(KENNUNG_RE.fullmatch(kennung))


def app_url(kennung, pfad):
    """Start-Adresse einer App: oneapp://<kennung>/<pfad> (Pfad schon geprüft, hier nur kodiert)."""
    if not gueltige_kennung(kennung):
        raise UrlError("ungültige App-Kennung")
    return "%s://%s/%s" % (APP_SCHEMA, kennung, quote(pfad, safe="/"))


def check_app_url(url, kennung):
    """Adresse in einer App-Kachel: nur oneapp://<kennung>/… dieser App. Gibt die normalisierte URL zurück."""
    if not gueltige_kennung(kennung):
        raise UrlError("ungültige App-Kennung")
    if not isinstance(url, str) or not url:
        raise UrlError("URL ist leer")
    if len(url) > MAX_URL_LEN:
        raise UrlError("URL ist zu lang (max. %d Zeichen)" % MAX_URL_LEN)
    if any(_bad_char(c) for c in url):
        raise UrlError("URL enthält Leer-, Steuer- oder unzulässige Zeichen")
    try:
        parts = urlsplit(url)
    except ValueError as e:
        raise UrlError("URL ist ungültig: %s" % e)
    if parts.scheme.lower() != APP_SCHEMA or not url.lower().startswith(APP_SCHEMA + "://"):
        raise UrlError("keine App-Adresse")
    # Exakt die Kennung: keine Zugangsdaten, kein Port, keine andere App (auch nicht in anderer Schreibweise)
    if parts.netloc != kennung:
        raise UrlError("Adresse einer anderen App")
    return urlunsplit((APP_SCHEMA, kennung, parts.path or "/", parts.query, parts.fragment))
