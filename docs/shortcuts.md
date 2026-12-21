# Tastenkürzel

Jedes Kürzel löst genau einen Befehl aus (siehe `docs/api.md`, Abschnitt "Befehle"). In der Sway-Konfiguration steht keine Logik und kein Programmstart, nur `bindsym <tasten> nop onehumanity-befehl befehl <name> [werte]`. Sway führt dabei nichts aus und meldet die Belegung über IPC (Ereignis `binding`); der Daemon führt die Befehle der Reihe nach aus, auf demselben Weg wie `onectl befehl <name> [werte]`: Gesperrt geht nur Super+L, während der Einrichtung nur Sperren (sonst 423). Fehler stehen in seinem Journal. Bis 7.12. startete jedes Kürzel per `exec` einen eigenen `onectl`; direkt ist es 20 bis 30 ms schneller (`PLAN.md` 3l). Erzeugt werden sie in `onehumanity_os/__main__.py` (`bindings()`); ein Unit-Test (`tests/unit/test_bindings.py`) prüft, dass kein Kürzel doppelt belegt ist und jedes einen gültigen Befehl mit gültigen Parametern aufruft.

**Super** ist die Windows-/Cmd-Taste. **Strg+Alt** ist der Ersatz für Umgebungen, in denen Super nicht ankommt (z. B. das QEMU-Fenster auf macOS).

| Kürzel | Ersatz | Befehl |
|---|---|---|
| Super+Strg+1 … 8 | Strg+Alt+1 … 8 | `layout.setzen` full, halves, thirds, columns, quarters, sixths, eighths, ninths (Achtel seit 21.12.: Neuntel liegt jetzt auf 8) |
| Super+Shift+1 … 9 | Strg+Alt+Shift+1 … 9 | `favorit.oeffnen` 1 … 9 |
| Super+M | Strg+Alt+M | `favorit.hinzufuegen` (aktive Kachel merken) |
| Super+→ / Super+← | Strg+Alt+→ / ← | `kachel.verschieben` weiter / zurueck |
| Super+↑ / Super+↓ | Strg+Alt+↑ / ↓ | `kachel.verschieben` oben / unten (ins Feld direkt darüber bzw. darunter, etwa in den Vierteln; eine Kachel dort tauscht den Platz; ohne Feld in der Richtung passiert nichts; 10.12.) |
| Super+Shift+→ / ← | Strg+Alt+Shift+→ / ← | `kachel.verschieben` andere-ausgabe |
| Alt+Tab / Alt+Shift+Tab | – | `kachel.fokus` weiter / zurueck (Fokus auf das nächste / vorige Fenster: Felder der Reihe nach, über Desktops und Bildschirme, ringsum) |
| Super+N | Strg+Alt+N | `suche.neues_fenster` (weiteres Fenster in diese Ansicht: Suche öffnen; was sie öffnet, kommt ins freie Feld, sonst bekommt die Ansicht ein Feld mehr) |
| Super+F | Strg+Alt+F | `kachel.allein` (aktives Fenster allein zeigen; noch einmal: vorige Aufteilung) |
| Super+E | Strg+Alt+E | `dateien.oeffnen` |
| Super+I | Strg+Alt+I | `einstellungen.oeffnen` |
| Super+Tab | Strg+Alt+Tab | `seite.weiter` (nächster Desktop, nach dem letzten der erste) |
| Super+Shift+Tab | Strg+Alt+Shift+Tab | `seite.zurueck` (voriger Desktop) |
| Super antippen (allein) | Strg+Alt+Leertaste | `suche.umschalten` (zentrale Suche) |
| Super+Leertaste | Strg+Alt+Leertaste | `suche.umschalten` |
| Suche (offen) | – | ↑/↓ wählen. **Enter** führt den Vorschlag aus: Was er öffnet, ersetzt die aktive Kachel (die alte schließt wie ein Browser-Tab). **Shift+Enter** oder Shift+Klick: als neues Fenster in die Ansicht, die aktive Kachel bleibt (`suche.ins_freie_feld`): ins nächste freie Feld, ist keins frei, wächst das Layout um ein Feld (Voll → Hälften → Spalten → Viertel), danach ein weiterer Desktop. Escape schließt. |
| Super+Q | Strg+Alt+Q | `kachel.schliessen` |
| Super+Enter | Strg+Alt+Enter | `leiste.fokus` (Tastaturfokus auf die Leiste). In der Leiste: Tab und Enter bedienen die Knöpfe, **Escape** gibt die Tastatur zurück an die gewählte Kachel (`leiste.fokus_ende`); ein Klick auf eine Kachel tut das auch |
| Super+L | Strg+Alt+L | `sperre.sperren` (Bildschirm sperren; gleich: `system.sperren`). Der verschlüsselte Speicher für Anmeldungen bleibt dabei offen (H3): Die Kacheln laufen weiter. Zu geht er beim Abmelden (Einstellungen › Konto, H6, ohne eigenes Kürzel). |
| Super+R | Strg+Alt+R | `aufteilung.anpassen` (Ränder der Aufteilung ziehen; Speichern/Abbrechen in der Leiste) |
| Sperrbildschirm | – | Passwort tippen (der Fokus liegt immer im Feld), **Enter** entsperrt, **Escape** leert das Feld. Ohne Passwort entsperrt jede Taste außer Umschalt-/Steuertasten (erst 0,8 s nach dem Sperren). Gesperrt wirken nur Super+L und das Entsperren – alle anderen Kürzel bekommen 423. |
| Einrichtung (erster Start) | – | **Enter** = Weiter (in einer Liste: Eintrag wählen; im ersten Passwortfeld: weiter zum zweiten). **Pfeiltasten** wählen in Gruppen (Sprache, Tastatur) und Listen (WLAN, Zeitzone). **Escape** klappt die Tastaturliste und die Zeitzonen-Suche zu, Tab wie überall. Während der Einrichtung wirkt nur Super+L, also Sperren; danach geht es an derselben Stelle weiter. Alle anderen Kürzel bekommen 423 `setup_running`. |
| Editor für Aufteilungen (in der Suche) | – | Raster aufziehen; Entf/× löscht ein Feld, Strg+Z das letzte, **Strg+Enter** speichert und wendet an, Escape zurück. Eigene Layouts haben keine Zifferntaste; sie liegen im Dock und in der Suche. |
| Dateien-Kachel | – | ↑/↓ Datei wählen (Vorschau), **Entf** in den Papierkorb (im Papierkorb: wiederherstellen), **F2** umbenennen, **/** suchen, **Escape** Vorschau schließen |
| Einstellungs-Kachel | – | Tab/Pfeiltasten wie in jeder Webseite; Neu starten und Ausschalten brauchen einen zweiten Klick innerhalb von 4 s |
| Notizen | – | **Strg+N** neue Notiz, **Strg+S** sofort speichern (sonst von selbst 700 ms nach der letzten Eingabe); im Titelfeld Enter übernimmt den Namen, Escape verwirft |
| Rechner | – | Ziffern, `+ - * / %`, Komma oder Punkt, **Enter** oder `=` rechnet, **Escape**/Entf löscht alles, Rücktaste die letzte Ziffer |
| Alt+← / Alt+→ | – | Zurück / Vor wie in einem Browser-Tab (seit 9.12., PLAN.md 3n): erst in der Seite, an ihrem Anfang zu dem, was das Feld davor zeigte (etwa der Store vor „Öffnen“ oder die Kachel, die die Suche ersetzt hat), mit Vor wieder hin. Fängt unser cog ab (Patch 0016) und meldet den Anfang dem Daemon (`kachel.zurueck` / `kachel.vor`). Programme haben keinen Verlauf. In der Kopfleiste jedes Fensters (seit 11.12.: Zeiger an die Oberkante) zeigen ← und →, ob es geht; ein Klick wirkt wie Alt+← bzw. Alt+→ |
| Maustasten Zurück / Vor (seitliche Tasten) | – | dasselbe in der Kachel unter dem Zeiger (Patch 0016; die Seite bekommt den Klick nicht) |
| Rechte Maustaste in einer Kachel | – | kleines Menü von cog (seit 10.12., Patch 0017): **Kopieren**, wenn Text markiert ist, **Bild herunterladen** auf einem Bild und **Link herunterladen** auf einem Link (nur Web-Kacheln, nach Dateien › Eingang). Pfeiltasten oder Tab und **Enter** wählen, **Escape** schließt. Die Seite bekommt den Rechtsklick nicht; Leiste und Dateien haben ihre eigenen Menüs |
| Wischen mit drei Fingern nach rechts / links (Touchpad) | – | `kachel.zurueck` / `kachel.vor` in der aktiven Kachel (Sway, `bindgesture`). In der VM nur die Bindung geprüft, kein echtes Wischen (kein Touchpad) |
| Alt + Ziehen mit linker Maustaste | – | Kachel in ein anderes Feld ziehen; liegt dort eine Kachel, tauschen beide den Platz. Das Zielfeld wird beim Ziehen markiert. Alt+Klick erreicht Webseiten deshalb nicht. |

## Konfliktprüfung (E1)

- **Super+1 … 9 ist für Arbeitsräume reserviert** und deshalb nicht belegt. Bis zum MVP lagen dort die Layouts (Super+1 … 5). Die Layouts liegen jetzt auf **Super+Strg+1 … 8** (bis 11.12. 1 … 5, bis 21.12. 1 … 7). Wie Super+Zahl einen Arbeitsraum wählt (nummerierte Arbeitsräume), ist noch nicht festgelegt.
- **Super+Shift+1 … 9** (Favoriten): vorher frei. Sway wertet `Shift+1` als Taste `1` mit Shift aus (wie in der Sway-Standardkonfiguration). Das ist in der VM mit `wtype` geprüft.
- **Super+M** für "Aktives Fenster merken" (bis 20.12. „Aktive Kachel merken“): vorher frei, gut zu merken ("merken"). Super+D/S/F wären ebenfalls frei. M ist gewählt, weil es nichts mit Fenstersteuerung in anderen Systemen kollidiert, die Nutzer gewohnt sind (Super+D = Desktop zeigen, Super+L = Sperren).
- **Super+L** sperrt (S5), wie in Windows und GNOME. Ersatz Strg+Alt+L (in GNOME früher ebenfalls Sperren). Beide waren frei.
- **Super+R** passt die Aufteilung an ("Ränder", "resize"; Schritt 9). Ersatz Strg+Alt+R. Beide waren frei; in Sway-Standardkonfigurationen ist Mod+R der Größen-Modus – hier dasselbe Bild.
- **Strg+Alt+1 … 8** bleibt das Layout. Damit weicht der Ersatz an dieser Stelle vom Muster "Strg+Alt statt Super" ab: Strg+Alt+Zahl entspricht Super+Strg+Zahl, nicht Super+Zahl. Kommen nummerierte Arbeitsräume, braucht der Ersatz eine Entscheidung.
- **Strg+Alt+F1 … F12** wird nicht belegt: Das ist der Wechsel der virtuellen Konsole.
- **Fenster der Ansicht (6.12.):** Super+N (neues Fenster), Super+F (allein), Super+E (Dateien, wie unter Windows), Super+I (Einstellungen, wie unter Windows) und ihre Strg+Alt-Ersatzkürzel waren frei. **Alt+Tab** wechselt den Fokus wie gewohnt; Webseiten bekommen Alt+Tab damit nicht mehr (Browser nutzen es nicht). Einen Strg+Alt-Ersatz gibt es nicht, denn Strg+Alt+Tab wechselt schon den Desktop. Ob Alt+Tab im QEMU-Fenster auf macOS ankommt (Wahltaste), ist nicht eigens geprüft; in der VM-Prüfung kommt es über wtype.
- Kein Kürzel startet ein Terminal oder ein beliebiges Programm.
- **Suche (F4):** `bindsym --release Super_L` löst in Sway 1.10 nur aus, wenn zwischen Drücken und Loslassen keine andere Taste kam – in der VM mit `wtype` geprüft (Super allein: ja; Super gehalten + 1: nein). Dazu Super+Leertaste (wie Cmd+Leertaste) und Strg+Alt+Leertaste. **Tab allein wird nicht belegt** (Formulare und Barrierefreiheit brauchen Tab); Super+Tab wechselt den Desktop. Da Sway die Taste abfängt, kann keine Webseite die Suche öffnen oder vortäuschen.

## Desktops

Sind mehr Kacheln offen, als das Layout Felder hat, liegen die übrigen auf weiteren Desktops: volle Desktops im gewählten Layout, ein Rest, der nicht aufgeht, je Kachel als Einzel-Desktop (Beispiel: 4 Kacheln, Layout Spalten mit 3 Feldern → Desktop 1 mit drei Spalten, Desktop 2 mit einer Kachel voll). Sichtbar ist je Bildschirm ein Desktop – immer der mit der aktiven Kachel.

- **Super+Tab / Super+Shift+Tab** (Ersatz Strg+Alt+Tab / Strg+Alt+Shift+Tab): nächster / voriger Desktop. Die erste Kachel des Desktops bekommt den Fokus.
- **Leiste (seit 10.12., PLAN.md 3p):** Jeder Desktop ist ein kleines Bild seiner Aufteilung, jedes Fenster ein Feld in seiner Farbe, auch mit nur einem Desktop. Ein Klick auf ein Feld holt dieses Fenster nach vorn und zeigt seinen Desktop; „+“ zeigt vorher, wo das nächste Fenster hinkommt. „+“ auf ein Fenster gezogen (seit 12.12., PLAN.md 3z) teilt dessen Feld: Die Hälfte an der nächsten Kante leuchtet auf, Loslassen legt die Suche dorthin, Esc nimmt es zurück. Ab 10 Desktops steht nur der sichtbare da, mit ‹ 4 / 16 › zum Blättern.
- **Befehle:** `seite.weiter`, `seite.zurueck`, `seite.zeigen nummer=N` (je mit optionaler `ausgabe`). `kachel.wechseln` ist der ältere Name für `seite.weiter`.
- **Vorher (bis F7):** Mehrere Kacheln im selben Feld waren "Reiter"; Super+Tab wechselte den Reiter. Arbeitsräume mit doppelten Feldern laden weiter: die Reihenfolge in der Datei bestimmt die Desktops.
