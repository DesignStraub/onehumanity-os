"""Verschlüsselter Speicher für Anmeldungen (Account-Manager H3). Nur der Einstellungs-Dienst (root) nutzt diese
Klasse; der Daemon kennt nur den Pfad (PROFIL) und den Stand aus konto.stand.

fscrypt (ext4, im Kernel) über das Debian-Paket fscrypt: Policy v2, Inhalte AES-256-XTS, Namen AES-256-CTS, Schutz
"custom_passphrase" mit dem Passwort des Geräts (Argon2id mit 128 MiB, eingemessen von "fscrypt setup" in
/etc/fscrypt.conf). Kein eigener Krypto-Code: Hier laufen nur feste fscrypt-Befehle mit Argumentlisten. Das Passwort
geht nur über stdin an fscrypt (eine Zeile je Passwort), nie als Argument und nie ins Protokoll.

Ordner (install.sh legt BASIS an):
  BASIS = /var/lib/onehumanity-os/speicher   root:one 0750, eigener Mount mit noexec,nosuid,nodev
  BASIS/profil                               der verschlüsselte Ordner, root:one 0770; darin legt nur der Daemon
                                             (one) an. fscrypt setzt ihn beim Anlegen auf 0700, danach wieder 0770.
  BASIS/weg-<policy>                         ein Speicher nach „Passwort entfernen“ (nur Profil dev) oder ein alter,
                                             der sich nicht mehr öffnen lässt: Schlüssel-Metadaten vernichtet, der
                                             Daemon leert ihn (die Dateien gehören one), der Dienst entfernt ihn leer.
Kein Teil dieser Pfade gehört one: Der Dienst folgt nie einem Link, den one gelegt haben könnte. In profil selbst
arbeitet er nie, nur an dem Ordner (anlegen, öffnen, Passwort wechseln, beiseitelegen, leer entfernen). Root ohne
CAP_DAC_OVERRIDE könnte darin auch nichts löschen, was one gehört (in der VM geprüft).

Offen bleibt der Speicher bis zum Abmelden (H6, schliessen) oder Herunterfahren: Die Bildschirmsperre schließt ihn
nicht (die Kacheln laufen weiter). Geöffnet wird er beim ersten Entsperren nach dem Start oder nach dem Abmelden.
"""
from __future__ import annotations

import logging
import os
import re
import stat
import subprocess
import time

log = logging.getLogger("onehumanity_os.speicher")

BASIS = "/var/lib/onehumanity-os/speicher"
NAME = "profil"
PROFIL = os.path.join(BASIS, NAME)       # für den Daemon
WEG = "weg-"
FSCRYPT = "/usr/bin/fscrypt"
KONFIG = "/etc/fscrypt.conf"
# Schutz und Policy legt fscrypt in .fscrypt auf dem Dateisystem des Ordners ab. BASIS liegt auf / (install.sh
# prüft das), also /.fscrypt; Befehle mit --protector brauchen diesen Mountpunkt.
MOUNT = "/"
SCHUTZ_NAME = "onehumanity-os"
ZEIT = 60                # Sekunden je Aufruf: Argon2id dauert etwa 1 s, ein Passwortwechsel zwei davon
# Abmelden (H6): Bleibt der Speicher nach "fscrypt lock" nur teilweise zu, hält der Kernel noch Einträge im Cache
# (Befund 8.12., docs/security.md Punkt 33 j). 2 = Verzeichnis-Einträge und Inodes verwerfen (nicht den Seiten-Cache).
DROP_CACHES = "/proc/sys/vm/drop_caches"

_POLICY = re.compile(r"^Policy:\s+([0-9a-f]{16,64})\s*$", re.M)
# "Unlocked:" kann auch "Partially (incompletely locked)" oder "Unknown" sagen (siehe status_lesen).
_OFFEN = re.compile(r"^Unlocked:[ \t]*(\S[^\n]*?)[ \t]*$", re.M)
_SCHUTZ = re.compile(r'^([0-9a-f]{16})\s+(?:Yes|No)\s+custom protector "' + re.escape(SCHUTZ_NAME) + r'"\s*$', re.M)


class SpeicherFehler(Exception):
    def __init__(self, code, meldung):
        Exception.__init__(self, meldung)
        self.code, self.meldung = code, meldung


def flach(text):
    """Text mit einfachen Leerzeichen: fscrypt bricht Meldungen mit langen Pfaden um („is not\n   encrypted“)."""
    return " ".join((text or "").split())


def status_lesen(text):
    """Ausgabe von "fscrypt status ORDNER" (LANG=C) -> {"offen": bool, "policy": hex, "schutz": [hex, …]} oder None,
    wenn der Ordner nicht verschlüsselt ist. Unbekannter Aufbau: ValueError. Reine Funktion."""
    f = flach(text)
    if "is not encrypted" in f:
        return None
    if "is encrypted with fscrypt" not in f:
        raise ValueError("unbekannte Ausgabe von fscrypt status")
    p, o = _POLICY.search(text), _OFFEN.search(text)
    if not p or not o:
        raise ValueError("Policy oder Unlocked fehlt")
    # Offen heißt nur "Yes". "Partially (incompletely locked)" steht da, wenn beim Schließen noch Dateien in Benutzung
    # waren (in der VM: Verzeichnisse, die der Kernel nach dem Ende der Sitzung noch im Cache hielt): Neues lässt sich
    # darin nicht anlegen, also zu wie "No" und "Unknown". Öffnen mit dem Passwort stellt den Schlüssel wieder bereit.
    # Ganz zu ("zu") ist er aber nur bei "No": Sonst sind Dateien, die der Kernel noch hält, weiter lesbar.
    return {"offen": o.group(1) == "Yes", "zu": o.group(1) == "No", "policy": p.group(1),
            "schutz": _SCHUTZ.findall(text)}


def erste_zeile(text, laenge=200):
    """Kurze Fehlermeldung aus der Ausgabe von fscrypt (ohne „[ERROR] fscrypt …:“, eine Zeile)."""
    t = flach(text)
    t = re.sub(r"^\[ERROR\]\s+fscrypt\s+[a-z -]+:\s*", "", t)
    return t[:laenge] or "ohne Meldung"


def _ausfuehren(args, eingabe):
    """fscrypt als Prozess mit Argumentliste (nie Shell); eingabe (Bytes) auf stdin. -> (Code, Ausgabe)."""
    p = subprocess.run(args, input=eingabe, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=ZEIT,
                       env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C"}, close_fds=True)
    aus = p.stdout.decode("utf-8", "replace")
    if p.returncode < 0 and not aus.strip():
        aus = "fscrypt durch Signal %d beendet" % -p.returncode         # etwa der OOM-Killer: sonst „ohne Meldung“
    return p.returncode, aus


def _cache_leeren(pfad=DROP_CACHES):
    """Verzeichnis-Einträge und Inodes aus dem Kernel-Cache verwerfen (vorher alles schreiben). Nur root."""
    os.sync()
    with open(pfad, "w") as f:
        f.write("2\n")


class Speicher:
    def __init__(self, basis=BASIS, run=_ausfuehren, fscrypt=FSCRYPT, konfig=KONFIG, cache_leeren=_cache_leeren,
                 schlafen=time.sleep):
        self.basis = basis
        self.pfad = os.path.join(basis, NAME)
        self.run = run
        self.fscrypt = fscrypt
        self.konfig = konfig
        self.cache_leeren = cache_leeren
        self.schlafen = schlafen

    def verfuegbar(self):
        """Ist fscrypt eingerichtet (Paket, /etc/fscrypt.conf, BASIS von install.sh)?"""
        return os.path.isfile(self.fscrypt) and os.path.isfile(self.konfig) and os.path.isdir(self.basis)

    def _befehl(self, args, passwoerter=()):
        for pw in passwoerter:
            if not isinstance(pw, str) or not pw or any(c in pw for c in "\r\n\0"):
                raise SpeicherFehler("bad_password", "Passwort für fscrypt ungeeignet")
        eingabe = "".join(pw + "\n" for pw in passwoerter).encode("utf-8")
        try:
            return self.run([self.fscrypt] + list(args), eingabe)
        except (OSError, subprocess.SubprocessError) as e:
            raise SpeicherFehler("failed", "fscrypt nicht ausgeführt: %s" % type(e).__name__)

    def _status(self):
        """None: kein verschlüsselter Speicher da (auch: ein Ordner ohne Verschlüsselung, Rest eines Fehlers)."""
        try:
            st = os.lstat(self.pfad)
        except FileNotFoundError:
            return None
        if not stat.S_ISDIR(st.st_mode):
            raise SpeicherFehler("failed", "%s ist kein Ordner" % self.pfad)
        code, aus = self._befehl(["status", self.pfad])
        try:
            s = status_lesen(aus)
        except ValueError as e:
            raise SpeicherFehler("failed", "fscrypt status (%s): %s" % (e, erste_zeile(aus, 300)))
        if code != 0 and s is not None:
            raise SpeicherFehler("failed", "fscrypt status: %s" % erste_zeile(aus))
        return s

    def stand(self):
        """{"verfuegbar", "da", "offen"}. Fragt fscrypt jedes Mal: Abmelden oder ein Test kann ihn von außen schließen."""
        if not self.verfuegbar():
            return {"verfuegbar": False, "da": False, "offen": False}
        s = self._status()
        return {"verfuegbar": True, "da": s is not None, "offen": bool(s and s["offen"])}

    def _beiseite(self, s, grund):
        """Speicher (Status s) nach weg-<policy> umbenennen und Schutz und Policy vernichten: Danach lässt er sich auch
        mit dem Passwort nie mehr öffnen. Der Inhalt gehört one; den löscht der Daemon, den leeren Ordner aufraeumen."""
        ziel = os.path.join(self.basis, WEG + s["policy"][:16])
        n = 1
        while os.path.lexists(ziel):
            n += 1
            ziel = os.path.join(self.basis, "%s%s-%d" % (WEG, s["policy"][:16], n))
        os.rename(self.pfad, ziel)
        for wahl in ["--policy=%s:%s" % (MOUNT, s["policy"])] + ["--protector=%s:%s" % (MOUNT, x) for x in s["schutz"]]:
            code, aus = self._befehl(["metadata", "destroy", wahl, "--force", "--quiet"])
            if code != 0:
                log.error("fscrypt metadata destroy %s: %s", wahl.split("=")[0], erste_zeile(aus))
        log.warning("Verschlüsselter Speicher beiseitegelegt (%s): %s", grund, os.path.basename(ziel))
        return os.path.basename(ziel)

    def anlegen(self, pw):
        """Neuen verschlüsselten Ordner mit dem Passwort anlegen. Ein alter, dessen Passwort niemand mehr kennt (etwa
        nach einer kaputten Passwort-Datei), kommt vorher beiseite."""
        if not self.verfuegbar():
            raise SpeicherFehler("not_available", "Verschlüsselung (fscrypt) ist auf diesem Gerät nicht eingerichtet")
        s = self._status()
        if s is not None:
            self._beiseite(s, "neues Passwort ohne das alte")
        elif os.path.lexists(self.pfad):
            try:
                os.rmdir(self.pfad)                 # Rest eines gescheiterten Anlegens: leer, gehört root
            except OSError as e:
                raise SpeicherFehler("failed", "%s nicht leer oder nicht entfernbar: %s" % (self.pfad, e.strerror))
        os.mkdir(self.pfad, 0o700)
        code, aus = self._befehl(["encrypt", self.pfad, "--source=custom_passphrase", "--name=" + SCHUTZ_NAME,
                                  "--quiet"], [pw])
        if code != 0:
            try:
                os.rmdir(self.pfad)
            except OSError:
                pass
            raise SpeicherFehler("failed", "Verschlüsselter Speicher nicht angelegt: %s" % erste_zeile(aus))
        # fscrypt setzt den Ordner auf 0700; darin legt aber der Daemon (Gruppe one) an. Besitzer bleibt root.
        os.chown(self.pfad, 0, os.stat(self.basis).st_gid)
        os.chmod(self.pfad, 0o770)
        log.info("Verschlüsselter Speicher angelegt und offen")
        return True

    def oeffnen(self, pw):
        """-> True, wenn jetzt geöffnet; False, wenn er schon offen war. Kein Speicher: SpeicherFehler not_found."""
        s = self._status()
        if s is None:
            raise SpeicherFehler("not_found", "Kein verschlüsselter Speicher angelegt")
        if s["offen"]:
            return False
        code, aus = self._befehl(["unlock", self.pfad, "--quiet"], [pw])
        if code != 0:
            if "already unlocked" in flach(aus):
                return False
            if "incorrect key" in flach(aus):
                raise SpeicherFehler("wrong_key", "Gespeicherte Anmeldungen lassen sich mit dem Passwort des Geräts "
                                     "nicht öffnen. Ein neues Passwort legt einen neuen Speicher an (die alten "
                                     "Anmeldungen gehen dabei verloren).")
            raise SpeicherFehler("failed", "Speicher nicht geöffnet: %s" % erste_zeile(aus))
        log.info("Verschlüsselter Speicher geöffnet")
        return True

    def oeffnen_oder_anlegen(self, pw):
        """Nach dem richtigen Passwort: öffnen (erstes Entsperren nach dem Start) oder anlegen (Passwort von vor H3).
        -> "offen", "geoeffnet" oder "angelegt"."""
        if not self.verfuegbar():
            return "nicht_verfuegbar"
        s = self._status()
        if s is None:
            self.anlegen(pw)
            return "angelegt"
        if s["offen"]:
            return "offen"
        return "geoeffnet" if self.oeffnen(pw) else "offen"

    def _zu_warten(self, versuche=5, pause=0.2):
        """Nach dem Leeren des Caches: Der Kernel gibt den Schlüssel frei, sobald die letzte Inode weg ist."""
        s = self._status()
        for _ in range(versuche):
            if s is None or s["zu"]:
                break
            self.schlafen(pause)
            s = self._status()
        return s

    def schliessen(self):
        """Abmelden (H6): Schlüssel aus dem Kernel nehmen. Der Daemon hat vorher alle Kacheln beendet; Dateien, die noch
        jemand offen hat, bleiben lesbar, bis sie zu sind („teilweise zu“). -> "zu" (auch: war es schon), "teilweise"
        oder None (kein Speicher). Lässt er sich gar nicht schließen: SpeicherFehler.

        Bleibt er nach "fscrypt lock" teilweise zu, obwohl nichts mehr offen ist, hält der Kernel noch Einträge im Cache
        (Befund 8.12.); ein zweites lock ändert daran nichts. Dann verwirft der Dienst Verzeichnis-Einträge und Inodes
        (drop_caches 2, kostet danach etwas Lesezeit) und versucht es noch einmal."""
        if not self.verfuegbar():
            return None
        s = self._status()
        if s is None:
            return None
        if s["zu"]:
            return "zu"
        code, aus = self._befehl(["lock", self.pfad, "--quiet"])
        s = self._status()
        if s is not None and s["offen"]:
            raise SpeicherFehler("failed", "Speicher nicht geschlossen: %s" % erste_zeile(aus))
        if s is not None and not s["zu"]:
            log.warning("Speicher nach fscrypt lock nur teilweise zu – Kernel-Cache wird geleert")
            try:
                self.cache_leeren()
            except OSError as e:
                log.error("Kernel-Cache nicht geleert: %s", e.strerror or type(e).__name__)
            s = self._zu_warten()
            if s is not None and not s["zu"]:
                code, aus = self._befehl(["lock", self.pfad, "--quiet"])
                s = self._status()
        if s is None:                   # inzwischen kein Speicher mehr da: nichts, was offen sein könnte
            return None
        if not s["zu"]:
            log.warning("Speicher nur teilweise geschlossen (Dateien noch in Benutzung): %s", erste_zeile(aus))
            return "teilweise"
        log.info("Verschlüsselter Speicher geschlossen")
        return "zu"

    def passwort_aendern(self, alt, neu):
        """Neues Passwort für den Schutz (der Schlüssel des Ordners bleibt, kein Umschlüsseln). -> False ohne Speicher."""
        s = self._status() if self.verfuegbar() else None
        if s is None:
            return False
        if len(s["schutz"]) != 1:
            raise SpeicherFehler("failed", "Schutz des Speichers nicht eindeutig (%d gefunden)" % len(s["schutz"]))
        code, aus = self._befehl(["metadata", "change-passphrase", "--protector=%s:%s" % (MOUNT, s["schutz"][0]),
                                  "--quiet"], [alt, neu])
        if code != 0:
            if "incorrect key" in flach(aus):
                raise SpeicherFehler("wrong_key", "Gespeicherte Anmeldungen passen nicht zum bisherigen Passwort")
            raise SpeicherFehler("failed", "Passwort des Speichers nicht geändert: %s" % erste_zeile(aus))
        log.info("Passwort des verschlüsselten Speichers geändert")
        return True

    def entfernen(self):
        """Nach „Passwort entfernen“ (nur Profil dev): Speicher beiseite, Schlüssel-Metadaten weg. -> Name oder None."""
        s = self._status() if self.verfuegbar() else None
        if s is None:
            return None
        return self._beiseite(s, "Passwort entfernt")

    def aufraeumen(self):
        """Leere weg-* entfernen (der Daemon hat sie geleert). Volle bleiben, bis er fertig ist."""
        try:
            namen = os.listdir(self.basis)
        except OSError:
            return
        for n in namen:
            if n.startswith(WEG):
                try:
                    os.rmdir(os.path.join(self.basis, n))
                    log.info("Alter Speicher %s entfernt", n)
                except OSError:
                    pass
