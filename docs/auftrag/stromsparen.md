# Auftrag: One Humanity OS – Ergänzung Stromsparen (Einstellung, Standard nur bei Laptops an)

Voraussetzung: Erweiterung 2 ist fertig (Einstellungs-Kachel und Energie-Profile existieren). Wenn Erweiterung 3 schon fertig ist, beziehe die Anzeigen und den Ruhebildschirm mit ein. Prüfe zuerst mit `make test` und `make vm-test`, dass alles grün ist.

Alle Regeln aus `CLAUDE.md` und `docs/security.md` gelten weiter: Schlank-Regel, Architekturregel, Sicherheitsregeln, Befehlsmodell. Arbeite in kleinen, prüfbaren Schritten. Rate nicht. Wenn etwas unklar ist oder nicht geht: halte an, beschreibe das Problem und frag mich.

## 1. Einstellung "Stromsparen"
- Neuer Punkt in der Einstellungs-Kachel unter "Energie": Stromsparen mit drei Modi: Aus, An, Automatisch.
- Standard ist "Automatisch". Automatisch bedeutet: Stromsparen ist an, wenn das Gerät einen Systemakku hat. Ohne Systemakku (Desktop, Mini-PC, Raspberry Pi, VM) ist es aus.
- Im Modus "Automatisch" gelten bei Akkubetrieb zusätzlich die stärkeren Maßnahmen (siehe Punkt 3). Am Netzteil gelten nur die leichten Maßnahmen.
- Neuer Befehl in der Registry: `energie.stromsparen_setzen(modus)`. Die zentrale Suche findet ihn.
- Neue Variablen auf der Whitelist (nur lesbar): `stromsparen` (an/aus), `netzteil` (ja/nein).

## 2. Laptop-Erkennung
- Ein Gerät hat einen Systemakku, wenn unter `/sys/class/power_supply/` ein Eintrag mit `type` = `Battery` existiert, der kein Peripheriegerät ist. Akkus von Mäusen, Tastaturen oder Headsets (z. B. `scope` = `Device`) zählen nicht.
- Prüfe zusätzlich, wenn vorhanden, `/sys/class/dmi/id/chassis_type` als zweites Merkmal. Dokumentiere, welche Werte als mobiles Gerät gelten.
- Die Erkennung läuft beim Start und wenn sich Stromquellen ändern (Akku eingesteckt oder entfernt).
- Nur Standardbibliothek, keine neuen Abhängigkeiten.

## 3. Maßnahmen
Leichte Maßnahmen (wenn Stromsparen an ist):
- Kacheln in nicht sichtbaren Arbeitsräumen werden nach 30 Sekunden eingefroren. Beim Zurückwechseln laufen sie sofort weiter, ohne Datenverlust.
- Sichtbare Kacheln ohne Fokus bekommen weniger CPU-Zeit (z. B. über cgroup `cpu.max` der Kachel-Slice). Die Kachel mit Fokus wird nie gedrosselt.
- Ruhebildschirm und Anzeigen: Uhr ohne Sekunden, alle Aktualisierungsintervalle verdoppelt.

Stärkere Maßnahmen (zusätzlich, nur im Akkubetrieb):
- Energieprofil "Sparen" aus Erweiterung 2.
- Bildschirm dimmt früher und schaltet früher aus (Werte festlegen und begründen).
- Helligkeit um einen festen Wert reduziert, wenn das Gerät die Helligkeit steuern kann.

Ausnahmen (immer, ohne Einstellung):
- Kacheln, die gerade Ton oder Video abspielen oder Kamera oder Mikrofon nutzen, werden nie eingefroren und nie gedrosselt.
- Die Suche, die Einstellungen und alle Dialoge laufen immer ungedrosselt.

Einfrieren: Prüfe zuerst, ob die gewählte Webview eine eigene Funktion zum Einfrieren von Seiten hat. Wenn ja: diese nutzen. Wenn nein: Prozesse der Kachel über die cgroup einfrieren (`cgroup.freeze`). Dokumentiere die Entscheidung und ihre Grenzen.

Hardware-Videodekodierung: Prüfe, ob die gewählte Webview sie auf der Zielhardware nutzt. Aktiviere sie dauerhaft, wenn sie stabil läuft. Das ist keine Einstellung, sondern Standard.

## 4. Anzeige für den Nutzer
- Die Einstellungs-Kachel zeigt, ob Stromsparen gerade aktiv ist und warum (z. B. "Automatisch: Akkubetrieb").
- Eingefrorene Kacheln zeigen keinen Fehler. Sie laufen beim Sichtbarwerden einfach weiter.

## 5. Tests
- Die VM hat keinen Akku: Test, dass "Automatisch" dort aus ist.
- Test-Backend für Stromquellen: Systemakku, Peripherie-Akku (zählt nicht), Wechsel zwischen Akku und Netzteil.
- Kachel in anderem Arbeitsraum wird nach 30 Sekunden eingefroren und läuft nach dem Zurückwechseln weiter (Zustand der Seite bleibt erhalten).
- Kachel mit laufendem Ton wird nicht eingefroren.
- CPU-Messung in der VM: eine Testseite mit Dauer-Animation in einer Kachel ohne Fokus, vorher und nachher.
- Markiere klar, was nur auf einem echten Laptop testbar ist (Akku, Helligkeit, Tiefschlaf).

## Nicht in diesem Auftrag
Tiefschlaf (Suspend) und Aufwachen, eigene Hardware-Treiber, Messung des echten Stromverbrauchs in Watt.

## Arbeitsweise
1. Schreibe zuerst einen kurzen Plan in `PLAN.md` (eigener Abschnitt). Nenne offene Fragen an mich. Warte auf mein OK.
2. Kleine Commits mit klarer Nachricht.
3. Nach jedem Schritt: alle Tests ausführen (alte und neue). Melde kurz, was funktioniert und was nicht.
4. Behaupte nie, dass etwas funktioniert, wenn du es nicht getestet hast. Kennzeichne Ungetestetes klar.
5. Aktualisiere am Ende `CLAUDE.md`, `docs/api.md` und `docs/security.md`.
