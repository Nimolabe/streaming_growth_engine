# Fremde Dateien nur für die Browser-Tests

Diese Dateien werden **nur von den Tests** geladen (per Playwright `add_script_tag(path=…)`),
nie von der Website. Kein Laden aus dem Internet – die Tests blockieren fremde Hosts.

| Datei | Herkunft | Version | Lizenz |
| --- | --- | --- | --- |
| `axe-core-4.14.1.min.js` | npm-Paket `axe-core` (Deque Systems), Datei `axe.min.js` | 4.14.1 (16.11.2026) | MPL-2.0, siehe `axe-core-LICENSE.txt` und `axe-core-LICENSE-3RD-PARTY.txt` |

Prüfsumme `axe-core-4.14.1.min.js` (stimmt mit `sri-history.json` des npm-Pakets überein):
`sha256-KTSJmUUM3yhJqOcLeRL8LahahJ2jnA0NU5T1HUqe2Vw=`

Aktualisieren: `npm pack axe-core@<version>`, `package/axe.min.js` unter neuem Namen hierher
kopieren, Lizenzdateien ersetzen, Prüfsumme mit `package/sri-history.json` vergleichen,
`AXE_FILE` in `tests/web/test_accessibility.py` anpassen.
