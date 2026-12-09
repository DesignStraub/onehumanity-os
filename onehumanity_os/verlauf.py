"""Verlauf je Kachel (PLAN.md 3n): Zurück und Vor wie in einem Browser-Tab, auch über den Anfang der Seite hinaus.

Was eine Kachel ersetzt (die Suche, „Öffnen“ im Store, eine Datei auf eine Ansicht gezogen), ist wie ein Link im
selben Tab: Das Neue kommt ins Feld, das Alte als Schritt in den Verlauf der neuen Kachel. Die alte Kachel schließt
weiter (entschieden am 6.12.); ein Schritt ist nur, was der Kern braucht, um sie wieder zu öffnen (Art, Adresse oder
App, Datei einer Ansicht, Suchtext des Stores). Ihr Verlauf innerhalb der Seite geht dabei verloren, wie bei einem
wieder geöffneten Tab.

Zurück geht erst in der Seite zurück (cog ab Patch 0016 entscheidet das selbst und meldet sich am Anfang der Seite),
dann zum vorigen Schritt des Feldes. Vor entsprechend. Reine Funktionen: kein Kern, kein Compositor, kein cog.
"""

MAX_SCHRITTE = 20          # je Richtung; ältere Schritte fallen weg (wie in einem Browser-Tab mit langem Verlauf)
ZURUECK, VOR = "zurueck", "vor"
SEITE, FELD = "seite", "feld"


def ersetzt(zurueck, alt):
    """Eine Kachel ersetzt eine andere. zurueck: deren Verlauf zurück, alt: deren Schritt (None: nicht wieder zu
    öffnen, etwa ein Programm). -> (zurück, vor) der neuen Kachel. Vor ist leer, wie nach einem Link im Browser."""
    neu = list(zurueck) + ([alt] if alt is not None else [])
    return neu[-MAX_SCHRITTE:], []


def im_feld(richtung, zurueck, vor, jetzt):
    """Zurück (richtung ZURUECK) oder Vor (VOR) am Anfang bzw. Ende der Seite: zum vorigen bzw. nächsten Schritt.
    jetzt: Schritt der Kachel, die dafür geht (None: nicht wieder zu öffnen). -> (Ziel, (zurück, vor) für die Kachel
    des Ziels) oder None, wenn es in diese Richtung keinen Schritt gibt."""
    if richtung == ZURUECK:
        if not zurueck:
            return None
        neu_vor = list(vor) + ([jetzt] if jetzt is not None else [])
        return zurueck[-1], (list(zurueck[:-1]), neu_vor[-MAX_SCHRITTE:])
    if richtung == VOR:
        if not vor:
            return None
        neu_zurueck = list(zurueck) + ([jetzt] if jetzt is not None else [])
        return vor[-1], (neu_zurueck[-MAX_SCHRITTE:], list(vor[:-1]))
    raise ValueError("Richtung %r" % (richtung,))


def ohne(richtung, zurueck, vor):
    """Der nächste Schritt in diese Richtung lässt sich nicht mehr öffnen (Adresse gesperrt, App entfernt, …): ihn
    weglassen. -> (zurück, vor)."""
    if richtung == ZURUECK:
        return list(zurueck[:-1]), list(vor)
    if richtung == VOR:
        return list(zurueck), list(vor[:-1])
    raise ValueError("Richtung %r" % (richtung,))


def wohin(steuerbar, feld_hat):
    """Wohin geht ein Zurück oder Vor von außen (Leiste, Wischen, API)?

    steuerbar: Die Kachel läuft in unserem cog ab Patch 0016 (er hat seinen Verlauf schon gemeldet und nimmt Befehle
    an). Dann entscheidet cog: in der Seite, oder er meldet sich am Anfang bzw. Ende, und erst dann kommt das Feld
    dran. Das gilt auch, wenn er zuletzt „geht nicht“ gemeldet hat; seine Meldung könnte einen Augenblick alt sein.
    feld_hat: Der Verlauf der Kachel hat einen Schritt in diese Richtung.
    -> SEITE (an cog geben), FELD (gleich den Schritt öffnen) oder None (nichts zu tun)."""
    if steuerbar:
        return SEITE
    return FELD if feld_hat else None


def moeglich(seite_kann, feld_hat):
    """Zeigt die Leiste den Knopf? Ja, wenn die Seite in diese Richtung kann oder das Feld einen Schritt hat."""
    return bool(seite_kann or feld_hat)
