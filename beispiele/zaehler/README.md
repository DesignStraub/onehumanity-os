# Zähler – Beispiel-App für den App-Store

Eine kleine statische Web-App (HTML, CSS, JavaScript) zum Ausprobieren des App-Stores von One Humanity OS:
ein Zähler mit Plus, Minus und Zurücksetzen. Sie braucht kein Netz (`"domains": []`), läuft ohne Inline-Script
(das System setzt eine strenge CSP in jede HTML-Datei) und hebt ihren Stand im `localStorage` auf – der bleibt auf dem
Gerät, je App getrennt. Die Regeln für Pakete stehen in `docs/app-paket.md`.

Ob das Paket die Prüfung des Systems besteht, prüft `tests/unit/test_apppaket.py` (`TestBeispielApp`) bei jedem
`make test`.

## Veröffentlichen (einmal)

Das machst du selbst; das System lädt nur herunter.

1. Neues **öffentliches** Repo auf GitHub anlegen, z. B. `zaehler`, und die Dateien **dieses Ordners** in die oberste
   Ebene des Repos legen (`onehumanity.json` muss dort liegen: Der Store liest es vor der Installation aus dem Repo).
2. Topic setzen, damit die Suche im Store das Repo findet:

   ```
   gh repo edit --add-topic onehumanity-app
   ```

3. Paket bauen (nur die Dateien der App, nicht diese README – `.md` ist im Paket nicht erlaubt):

   ```
   zip -X onehumanity-app.zip onehumanity.json index.html app.js style.css symbol.svg
   ```

4. Alles committen und pushen (ohne `onehumanity-app.zip`), dann das Release anlegen. Der Tag muss zur Version im
   Manifest passen (`"version": "1.0.0"` → Tag `v1.0.0`):

   ```
   gh release create v1.0.0 onehumanity-app.zip --title "1.0.0" --notes "Erste Version"
   ```

5. Auf dem Gerät: App-Store öffnen, nach `zaehler` suchen (oder die Repo-Adresse `<besitzer>/zaehler` eingeben),
   „Installieren“, bestätigen. GitHubs Suche findet ein neues Repo manchmal erst nach einigen Minuten, und der Store
   merkt sich Antworten 10 Minuten; die Repo-Adresse geht sofort.

## Neue Version

1. In `onehumanity.json` die Version erhöhen, z. B. `"version": "1.1.0"`, und die App ändern.
2. Paket neu bauen (Befehl wie oben), committen und pushen.
3. `gh release create v1.1.0 onehumanity-app.zip --title "1.1.0" --notes "…"`

Der Store bietet das Update beim nächsten Öffnen an (und prüft einmal am Tag). Der Stand des Zählers bleibt beim Update
erhalten.

## Was nicht geht

- Scripte oder Stile von fremden Servern (CDN): Alles gehört ins Paket.
- Inline-Script (`<script>…</script>`, `onclick="…"`), `eval`.
- Links auf andere Websites: Sie zeigen eine Fehlerseite statt der App. Wer Netz braucht, trägt die Domains in
  `"domains"` ein; der Store zeigt sie vor der Installation an.
