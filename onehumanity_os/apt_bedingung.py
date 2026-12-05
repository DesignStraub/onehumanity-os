"""Updater (3g, U1): Darf apt jetzt laden? ExecCondition von apt-daily.service und apt-daily-upgrade.service.

Regel: Im Akkubetrieb unter 30 % nicht – Exit 1, systemd überspringt den Lauf ohne Fehler; der nächste Takt
(6 h) fragt wieder. Sonst Exit 0. Akkubetrieb wie beim Stromsparen (geraete.stromlage): ein Laptop ohne
Netzteil. Ohne Systemakku (Desktop, Mini-PC, VM) also immer.
Im Zweifel laden: Ein unerwarteter Fehler hier darf Sicherheitsupdates nicht still abstellen.
Läuft als root aus den apt-Diensten (systemd/apt/apt-dienst.conf); liest nur sysfs, schreibt nichts, kein Netz.
"""
from __future__ import annotations

import sys

from . import geraete

MINDEST_PROZENT = 30


def darf_laden(akku_wert, gehaeuse_typ):
    """Reine Funktion: akku_wert wie geraete.akku(), gehaeuse_typ wie geraete.gehaeuse()."""
    lage = geraete.stromlage(akku_wert, gehaeuse_typ)
    if not lage["akkubetrieb"]:
        return True
    prozent = akku_wert.get("prozent")
    return not (isinstance(prozent, int) and prozent < MINDEST_PROZENT)


def main(strom=geraete.STROM, gehaeuse_pfad=geraete.GEHAEUSE, aus=sys.stdout):
    try:
        a = geraete.akku(strom)
        if darf_laden(a, geraete.gehaeuse(gehaeuse_pfad)):
            return 0
        aus.write("Akkubetrieb mit %d %%: apt lädt erst ab %d %% oder am Netzteil\n" % (a["prozent"], MINDEST_PROZENT))
        return 1
    except Exception as e:  # noqa: BLE001 – im Zweifel laden (siehe oben)
        aus.write("Akku nicht lesbar (%s): apt lädt trotzdem\n" % e.__class__.__name__)
        return 0


if __name__ == "__main__":
    sys.exit(main())
