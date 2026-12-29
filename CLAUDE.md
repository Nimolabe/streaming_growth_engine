# Streaming Growth Engine – Projektübergabe für Claude Code

## Pflege dieser Datei

- Nach jedem gemergten PR werden **Abschnitt 4** (gemergt) und **Abschnitt 5** (offen)
  aktualisiert.
- Neue Erkenntnisse und Stolperfallen kommen in **Abschnitt 10** (Bekannte Fallstricke).

Stand: 29.12.2026 (nach dem Merge von #68; PR #69 „Setups und Guides ohne Layout-Verschiebung“ offen) · Repo: `Nimolabe/streaming_growth_engine` (öffentlich, Standard-Branch `main`)
Website (GitHub Pages): https://nimolabe.github.io/streaming_growth_engine/

> **Für Claude Code:** Lies dieses Dokument vollständig, bevor du etwas änderst. Kommuniziere
> mit dem Nutzer auf **Deutsch**. Abschnitt 2 enthält verbindliche Regeln.

---

## 1. Worum es geht

Die **Streaming Growth Engine** ist eine Plattform für wachsende und etablierte Streamer.
Sie wird von zwei Personen entwickelt: dem Nutzer und seinem Kumpel (GitHub: `Nkllasbus`).
Beide arbeiten mit KI-Assistenten.

Das Produkt besteht aus zwei Teilen:

1. **Website** (statisch, GitHub Pages): Startseite, Setups/Hardware-Finder, Guides,
   Layout-Baukasten, Community mit Profilen. Firebase dient für Login und Datenbank.
   Beide Entwickler haben Zugang zur Firebase-Konsole.
2. **KI-Agenten** (`agents/`, Python): Clip Hunter, Content Strategist (inkl. Kategorie-Check),
   Creator Intelligence u. a. Lokal per Kommandozeile und als FastAPI-Prototyp.

Leitidee: **erst kostenlos und lokal**, später optional mit Kosten (gehostete KI, Backend).
Bewusst **einfach** halten, also kein StreamElements-Klon.

Hintergrund: Die Agenten entstanden ursprünglich mit ChatGPT im falschen Repo
(`langemojo-byte/AI-agents` bzw. `streaming_ai_agents`). Sie wurden bereinigt übernommen
(PR #9). Das alte Repo `streaming_ai_agents` soll archiviert werden; das macht der Nutzer manuell.

---

## 2. Verbindliche Arbeitsregeln

Diese Regeln kommen aus `CONTRIBUTING.md` und aus Absprachen mit dem Nutzer.

- **Nie auf `main` entwickeln.** Pro Aufgabe ein neuer Branch von aktuellem `main`
  (`feature/...`, `fix/...`), danach ein Pull Request.
- **Niemals selbst mergen**, außer der Nutzer verlangt es ausdrücklich für bestimmte PRs.
  Der jeweils andere Entwickler prüft den PR.
- **Kein Force-Push auf `main`**, keine fremden Änderungen zurücksetzen.
- **Keine Geheimnisse committen:** keine API-Schlüssel, Tokens oder `.env`-Dateien.
  Twitch-Zugang nur über Umgebungsvariablen (`TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`),
  KI-Anbieter über `SGE_CLIP_AI_*` bzw. `SGE_LLM_*`.
- **Änderungen an gemeinsam genutzten Dateien** (`index.html`, globale CSS/JS, Auth,
  `database.rules.json`, Konfiguration) im PR klar benennen. Dort ist das Konfliktrisiko hoch.
- **Firebase-Regeln:** Änderungen an `database.rules.json` werden erst wirksam, wenn sie in der
  Firebase-Konsole veröffentlicht sind. Das können der Nutzer und der Kumpel (beide haben
  Konsolenzugang). Jede Funktion muss ohne veröffentlichte Regeln verständlich reagieren
  (freundliche Meldung statt Absturz).
- **Jeder neue Datenbank-Bereich braucht eine erneute Veröffentlichung der Regeln.** Im PR
  muss darauf deutlich hingewiesen werden (z. B. als Hinweis ganz oben im PR-Text).
- **Neue Ideen nicht sofort bauen**, sondern auf eine Ideenliste setzen. Für jeden Schritt
  vorher festlegen, was „fertig genug“ heißt.
- **Qualität vor Tempo:** testen (Python-Tests, Browser), Desktop **und** Handy prüfen,
  Deutsch **und** Englisch prüfen, ehrlich sagen, was nicht getestet werden konnte.
- **Datensätze Dritter nicht committen**, z. B. LIGHTOR (Lizenz unklar).
- **Commit-Nachrichten und PR-Texte auf Deutsch**, mit Abschnitten „Was“, „Geprüft“ und
  „Nicht getestet“. PR-Texte als JSON-Datei mit Heredoc `<<'EOF'` bauen. Backticks in einem
  Bash-String in doppelten Anführungszeichen zerstören sonst den Text (das ist schon passiert).

---

## 3. Technik und Struktur

### Website (Repo-Wurzel)
```
index.html        Startseite (Features, Loadout-Karten, Quests, Clip-Hunter-Kachel)
setups.html       Setup-/Hardware-Finder (js/setups.js, js/setups-data.js)
community.html    Profilsuche / Community (js/community.js)
profil.html       Profilseite (js/profil.js)
css/style.css     globales Design (CSS-Variablen in :root), css/setups.css, css/social.css
css/fonts.css     @font-face der Website (Inter, Space Grotesk), Dateien unter fonts/
js/main.js        allgemeines Verhalten, js/motion.js Animationen (GSAP, ScrollTrigger, Lenis)
js/i18n.js        Deutsch/Englisch-Umschaltung
js/auth.js        Firebase Auth (Login-Modal, #login-btn mit data-open-auth)
js/social.js      Datenbank-Zugriff (getDb), Profile, Folgen
js/firebase-config.js  öffentliche Firebase-Konfiguration (Projekt "streaminggrowthengine")
database.rules.json    Realtime-Database-Regeln
```
Außerdem (seit #14–#20): `guides.html`, `layouts.html`, `overlay.html`,
`js/guides.js`, `js/layout-core.js`, `js/layouts.js`, `js/layouts-share.js`,
`js/layout-profile.js`, `js/waitlist.js`, `js/setups-i18n.js`, `css/guides.css`,
`css/layouts.css`, `css/overlay.css`. Seit dem PR „Quests und Community“: `js/quests.js`
(Erste Quests der Startseite, nur per Klick abhakbar, Stand im `localStorage` unter `sge-quests`).
Seit #35 („Strategist Web-Kern“): `js/strategist-core.js` (Planer des Content Strategist als
ES-Modul ohne DOM/Netzwerk/Zufall, `buildPlan(request, data)`), `data/content-strategist.json`
(Inhalte als Export aus Python, committet), `tests/fixtures/strategist-parity.json`
(Paritäts-Fixtures), `tests/web/strategist_parity.mjs` und `tests/web/test_strategist_parity.py`.
Seit dem PR „Wochenplan-Seite“: `wochenplan.html` + `js/wochenplan.js` + `css/wochenplan.css`
(Formular → `buildPlan()`, Karten pro Stream, Kopieren, Kalender `.ics`, Drucken, Link teilen
`#p=…` mit deflate-raw + base64url, letzte Eingaben in `localStorage` unter `sge-wochenplan`),
Tests in `tests/web/test_wochenplan.py`. „Wochenplan“ steht in der Navigation aller Seiten direkt
nach „Guides“; die Kachel „Wachstum“ der Startseite verlinkt darauf.
Seit dem PR „Twitch verknüpfen“: `js/twitch-config.js` (öffentliche Client-ID),
`js/twitch-link.js` (Implicit Grant Flow, `twitchLinks`, ISO-Woche Europe/Berlin in JS),
`js/twitch-profile.js` (Bereich „Twitch“ und Karte „Deine Woche auf Twitch“ im eigenen Profil),
`.github/workflows/twitch-stats.yml` (Stichprobe alle 15 Min., montags Wochenauswertung),
Tests in `tests/web/test_twitch_link.py`. Doku: `agents/docs/community.md`.
Seit dem PR „Streamer der Woche“: `admin.html` (nicht in der Navigation, `noindex`) + `js/admin.js`
(Vorauswahl, Auswahl speichern), `js/sotw-config.js` (**Gewichte der Punktzahl, hier einstellen**),
`js/sotw-core.js` (Punktzahl ohne DOM), `js/sotw-profile.js` (Vorschlag auf fremden Profilen,
Abzeichen „Streamer der Woche (KW xx)“), `js/sotw-home.js` (Bereich `#streamer-der-woche` der
Startseite, sonst ausgeblendet), `css/sotw.css`, Tests in `tests/web/test_streamer_der_woche.py`.
Seit #52 („Impressum und Datenschutz“): `impressum.html`, `datenschutz.html` (beide Sprachen als
Abschnitte mit `data-legal-lang="de"/"en"` und `translate="no"`, umgeschaltet von `js/legal.js`),
`js/legal-config.js` (**Namen, Anschrift, E-Mail der Betreiber – hier eintragen**; Platzhalter
beginnen mit `BITTE_EINTRAGEN`, solange einer drin ist, zeigen beide Seiten „Angaben werden noch
ergänzt“), `css/legal.css`, `js/sotw-optin.js` (Schalter „Streamer der Woche“ im eigenen Profil,
`sotwOptIn/<uid>`), `js/account-delete.js` („Konto löschen“ im eigenen Profil). Footer aller Seiten
(außer `overlay.html`, das ist eine OBS-Quelle) mit Links „Impressum“ und „Datenschutz“. Tests in
`tests/web/test_legal.py`.
Seit dem PR „Streamer der Woche als Event“: Der Bereich `#streamer-der-woche` der Startseite ist
**immer sichtbar** (`js/sotw-home.js`): Gewinner groß (wenn vorhanden), darunter die Event-Karte
„Werde Streamer der Woche“ (Preise, Countdown, 3 Schritte mit eigenem Stand: Konto/Profil, Twitch
verknüpft, Zustimmung) und „Bisherige Streamer der Woche“ (bis zu 4, nur Name, Nutzername, KW).
Der Auswahl-Zeitpunkt steht in `SOTW_SELECTION` in `js/sotw-config.js` (Montag 06:00
Europe/Berlin), berechnet von `nextSelection()` in `js/sotw-core.js`. Hinweis-Link im Hero
(`.sotw-hero-link`), Banner auf `community.html` (`.sotw-banner`), im eigenen Profil die Karte
`#sotw-optin` direkt unter der Kopfzeile. Sprungmarken `profil.html#twitch-block` und
`profil.html#sotw-optin` (`js/profil.js`, scrollt erst nach dem Laden der Bereiche). Tests in
`tests/web/test_streamer_der_woche.py`.
Seit dem PR „Marker per Tastenkürzel“: `marker.html` (nicht in der Navigation; verlinkt aus dem
Guide `guides.html#marker`) + `js/marker.js` (Oberfläche, Twitch Implicit Grant mit Scope
`channel:manage:broadcast`, Rückkehr auf `marker.html`, Token nur im Browser unter
`sge-marker-twitch`, Prüfung per `/oauth2/validate` beim Laden und stündlich, Get Streams jede
Minute, Create Stream Marker mit Beschreibung „SGE“, Kurzsperre 10 s auch über Tabs per Web Locks),
`js/marker-core.js` (reine Logik), `js/obs-client.js` (obs-websocket v5: Hello/Identify mit
Anmeldung, `GetStreamStatus`, Ereignisse `ScreenshotSaved` und `StreamStateChanged`),
`css/marker.css`. Auslöser in OBS ist das eingebaute Tastenkürzel „Screenshot von Ausgabe
erstellen“ – kein Skript, kein Zusatzprogramm. Tests in `tests/web/test_marker.py` (nachgebautes
obs-websocket per `route_web_socket`, nachgebaute Twitch-API).
Seit #63 („Marker: Clip-Länge wählen“): Auswahl „Clip-Länge“ (`#mk-length`, 30 s · 1 min ·
1:30 · 2 min · 5 min, Standard 1 min, nur im Browser unter `sge-marker-length`) auf
`marker.html`; Marker-Beschreibung „SGE <Sekunden>“ (`markerDescription()` in
`js/marker-core.js`), die Liste „Heute gesetzt“ zeigt die Länge. Der Clip Hunter liest sie
(`website_clip_seconds()` in `agents/…/clip_hunter/markers.py`) und schneidet so weit zurück.
Seit dem PR „Fertige Clips“: Knopf „Als Datei speichern“ (`#mk-export`) unter „Heute gesetzt“ auf
`marker.html` – lädt eine JSON-Datei herunter (Format `sge-marker-datei`, Version 1,
`exportData()` in `js/marker-core.js`): Kanalname, Datum, je Stream `started_at` und `game` (aus
Get Streams) und pro Marker `position_seconds`, `clip_seconds`, Uhrzeit. Nie ein Token. Gelesen
von `make-clips --marks-file`. Das Protokoll `sge-marker-log` speichert dafür zusätzlich Streamstart
und Spiel. Guide „Marker setzen“ mit Abschnitt „Und danach: fertige Clips“.

**Wichtige Mechanismen der Website:**
- **i18n (`js/i18n.js`):** Eine Map Deutsch→Englisch. Übersetzt werden **nur Textknoten mit
  exakt passendem, getrimmtem Text**. `<option>`-Elemente werden **nicht** übersetzt; das
  muss die jeweilige Seite selbst tun. Ein MutationObserver übersetzt neu eingefügte Knoten.
  API: `window.SGE_I18N` mit `t(text)`, `setLanguage(lang)`, `getLanguage()`; `add(entries)`
  gibt es seit PR #14. Beim Umschalten feuert das Event `sge:language`.
  → Dynamische Texte immer mit `SGE_I18N.t()` setzen und bei `sge:language` neu rendern.
  → **Neue Übersetzungen am Ende der Map anhängen**, nicht mittendrin. Sonst gibt es
  Merge-Konflikte zwischen parallelen PRs.
  → Keys gelten global: Ein Eintrag wie `"Pause"` übersetzt **jeden** Textknoten „Pause“.
  → Seit der Wochenplan-Seite: Textknoten innerhalb von `translate="no"` übersetzt die Map
  **nicht**. Für Bereiche mit Inhalten aus Daten (Spielnamen, Plantexte) nutzen; die Seite setzt
  dort jeden Text selbst in der richtigen Sprache (`SGE_I18N.t()` für Beschriftungen).
- **Auth/Events:** `sge:auth` (detail `{user, app}`) und `window.sgeAuth` für den aktuellen
  Stand; `sge:profile` nach dem Laden des Profils. Login-Fenster programmatisch über
  `document.getElementById("login-btn").click()`.
- **Datenbank:** `getDb(app)` aus `js/social.js` liefert `{db, database}` (dynamischer Import
  des Firebase-SDK). Texte aus Daten **immer per `textContent`** einsetzen, nie per `innerHTML`.
- **Animationen:** GSAP blendet Elemente beim Scrollen ein. CSS-`transition` auf `transform`
  kollidiert mit GSAP (das war der Bug mit den versetzten Karten, PR #13). Bei
  Browser-Tests liefert `inner_text()` für noch unsichtbare Elemente einen leeren Text
  → `text_content()` nutzen. Mit `text-transform: uppercase` liefert `inner_text()`
  Großbuchstaben.

### KI-Agenten (`agents/`)
- Python ≥ 3.11, Paket `streaming_agents`, pydantic v2, FastAPI unter `/api/v1`, ruff
  (Zeilenlänge 100, py311), pytest.
- Installation: `cd agents && python -m pip install -e ".[dev]"` (optional `.[llm]`; auch
  `.[whisper]`).
- CI: `.github/workflows/agents-tests.yml` (bei Änderungen unter `agents/`); manuell mit
  Eingabe `enable_video_tests` auch die ffmpeg-Video-Tests.
- Module: `clip_hunter/` (Clip Hunter v4; seit dem PR „Clip Hunter für kleine Streams“ mit
  `twitchdownloader.py` für Chat-Dateien aus TwitchDownloader, inhaltsbasierter Erkennung für
  kleine Chats, Fehlalarm-Filter `noise_kind()` und Clip-Signalen in `reactions.py`, Messung
  `evaluate --twitch-video` mit Treffern ±30 s und Zufallsvergleich in `evaluation.py`; seit dem
  PR „Markierungen als Hauptsignal“ Strategie **„Hybrid“**: `markers.py` (Markierungen,
  Rangfolge, Zusammenfassen, Schnittfenster), `hybrid.py` (markierte Stellen zuerst, Chat/Audio
  danach), `twitch_auth.py` (Device Code Flow, Get Stream Markers, Anmeldung optional im
  Nutzerordner), CLI `twitch-login`, `twitch-logout`, `markers`, `cut-marks`; seit dem PR
  „Stimme des Streamers“ `voice.py` (Whisper mit Wortzeiten, Lachen/Ausrufe/Flüche/
  Wiederholungen/Sprechtempo/Lautstärke nur in Sprache, Quelle `voice`), CLI `transcribe`,
  `--voice`, `--transcript`, `evaluate --voice-variants`; seit dem PR „Geräusche des
  Streamers“ `sound_events.py` (AudioSet-Klassifikator CNN8-RNN, Apache-2.0, nur Gewichte von
  huggingface.co in fester Revision, Architektur nachgebaut; Lachen/Schreien/Jubeln/Keuchen
  gegen den eigenen Normalwert des VODs, Quelle `sound`), CLI `sounds`, `--sounds`,
  `--sounds-file`, `--sounds-out`, `evaluate --sound-variants`, Extra `.[sounds]`; seit dem PR
  „Fertige Clips“ CLI `make-clips`: `make_clips.py` (Marker-Datei, `--at`, Plan nach Hybrid-Rangfolge,
  Rendern, `bericht.html`, `--rerender`), `vertical.py` (Vorlagen `unscharf`/`zoom`/`facecam-oben`/
  `facecam-kreis`, `camRect()` aus `js/layout-core.js` nachgebaut, Paritätstest per Node),
  `subtitles.py` (2–4 Wörter, ASS mit farbigem Wort, SRT, sichere Fläche als Konstanten),
  `clip_texts.py` (Titel/Hook/Hashtags nach Regeln, optional `--ai`, Glücksspiel nie)),
  `category_check/`, `content_strategist/`
  (Content Strategist Variante A seit #30, ersetzt v2/v3: `genres.py` mit 9 Genres,
  `formats.py` mit Formaten pro Genre, `planner.py` für den Wochenplan mit Zeitbudget und
  Kategorie-Check-Uhrzeiten, `titles.py` für Titel im Stil echter Twitch-Titel,
  `twitch_limits.py`, `report.py`, `cli.py`, `web_export.py`; CLI `python -m
  streaming_agents.content_strategist plan` und `export-web`, API `POST /api/v1/content/strategy`),
  `category_check/aliases.py` (Kurzformen → Twitch-Name) und `category_check/gambling.py`
  (Glücksspiel-Liste; Glücksspiel wird nicht unterstützt, auch im Content Strategist),
  `community/` (Twitch-Zahlen verknüpfter Mitglieder: `collect`, `weekly`, `check`; Firebase per
  REST mit Dienstkonto, Extra `.[community]` mit google-auth; keine Follower-Zahlen),
  `agents/` (Growth Analyst = Creator Intelligence + `creator_strategy*`, geparkt),
  `llm/` (OpenAI-Provider, opt-in mit `--live`, Kostenbremse; soll später mit
  `clip_hunter/ai_stage.py` zusammengelegt werden), `api.py`, `registry.py`. Entfernt:
  die älteren Clip-Intelligence-Module (v1/v2, Prüfliste, `clip_evaluation`, `clip_cli`),
  Content Strategist v2/v3 und der separate Wochenplaner (`/content/weekly-plan`).
- Doku: `agents/README.md`, `agents/docs/clip-hunter.md`, `agents/docs/category-check.md`,
  `agents/docs/content-strategist.md` (+ `content-strategist-beispiele.md`),
  `agents/docs/architecture.md`, `agents/docs/bestandsaufnahme-2026-11.md`.

---

## 4. Was auf `main` ist (alles gemergt)

| PR | Inhalt |
| --- | --- |
| #1 | Doku: sicherer Workflow für parallele KI-Entwicklung (CONTRIBUTING) |
| #2 | Setups-Seite: Budget-Planer, Streamer-Setups, Hardware |
| #3 | Länderwahl und Sprachumschaltung DE/EN |
| #4 | Setups: neue Kategorien, „Brauche ich / Habe ich / Nicht nötig“ |
| #6 | Redesign der Startseite mit Animationen |
| #7 | Social: Profile mit Nutzernamen, Profilsuche, Folgen |
| #8 | Datenbankregeln: von Firebase abgelehnte Muster ersetzt |
| #9 | KI-Agenten bereinigt aus `streaming_ai_agents` übernommen |
| #10 | Clip Hunter v4 (Chat-Reaktionen und Audio-Spitzen) |
| #11, #12 | Clip-Hunter-Kachel auf der Startseite |
| #13 | Fix: Loadout-Karten blieben versetzt (CSS-Transition vs. GSAP) |
| #14 | Setups-Seite vollständig auf Englisch |
| #15 | Clip Hunter an echten Streams kalibriert |
| #16 | Clip Hunter: KI-Stufe |
| #17 | Beta-Warteliste an der Clip-Hunter-Kachel |
| #18 | Guides-Seite |
| #19 | Layout-Baukasten |
| #20 | Content Strategist: Kategorie-Check auf echten Twitch-Daten |
| #21 | Doku: `CLAUDE.md` mit Projektstand und Arbeitsregeln |
| #22 | Browser-Tests (`tests/web/`, eigene CI) und Handy-Fixes für Guides und Layout-Baukasten |
| #23 | Aufräum-Paket: `CLAUDE.md` nach #21/#22, Setups-Reiter bei 320 px, Guides-Link zur Clip-Hunter-Kachel |
| #24 | Layouts v2: Facecam-Positionen und -Größen, schlichter Rahmen, Socials am Rahmen, eigener Logo-Upload, neue Overlay-Hintergründe und selbst gehostete Schriften |
| #25 | Doku: `CLAUDE.md` auf Stand 22.11.2026 |
| #26 | Schriften der Website selbst hosten statt Google Fonts (`css/fonts.css`, `fonts/`) |
| #27 | Bilder der Startseite selbst hosten (`images/`, WebP mit 600-px-Variante), Test gegen fremde Hosts |
| #28 | Doku: Bestandsaufnahme der KI-Agenten (`agents/docs/bestandsaufnahme-2026-11.md`) |
| #29 | KI-Agenten: Altlasten aus der ChatGPT-Zeit entfernt (Clip Intelligence v1/v2, Prüfliste, `clip_evaluation`, Content-Strategist-Empfehler v2) |
| #30 | Content Strategist Variante A: neues Paket `content_strategist/` (ersetzt v3 und `/content/weekly-plan`), 9 Genres, Wochenplan in den eigenen Zeitfenstern mit Zeitbudget, Anbindung an den Kategorie-Check (Uhrzeiten nach Publikum pro Platz), Titel im Stil echter Twitch-Titel (Bausteine mit „ \| “, Emoji vorn, drei Titel pro Stream) und Tags nach Twitch-Grenzen; optionale Eingaben `rank_goal`/`current_rank`/`mood`/`first_time`/`commands` |
| #31 | Content Strategist: Fehler aus einer Simulation mit 100 Test-Streamern behoben (Formate für vertraute Spiele ohne Genre, Kürzen bei knappen Stunden, TimeWindow als Uhrzeit, Wochen-Formate nur am Wochenende, Regressionstest) |
| #32 | Website: Quests nur per Klick abhakbar, ehrlicher Leer-Zustand der Community, Hinweis „im Aufbau“; `CLAUDE.md` nach #30 |
| #33 | Doku: Kategorie-Check am 26.11.2026 echt gegen die Twitch-API getestet (Fallstrick 8: Groß-/Kleinschreibung bei Get Games egal) |
| #34 | Kategorie-Check: Kurzformen (`category_check/aliases.py`, z. B. CS2 → Counter-Strike, jedes Ziel per API geprüft); Glücksspiel wird nirgends unterstützt (`category_check/gambling.py`, auch im Content Strategist, keine Option) |
| #35 | Content Strategist für die Website, Teil 1: JSON-Export `data/content-strategist.json`, `js/strategist-core.js`, Paritätstest Python ↔ JavaScript |
| #36 | Wochenplan-Seite `wochenplan.html` (Content Strategist im Browser, Teil 2): Formular → `buildPlan()`, Karten pro Stream, Kopieren, Kalender (.ics), Drucken, Link teilen; „Wochenplan“ in der Navigation aller Seiten, `translate="no"` in `js/i18n.js` |
| #41 | Prüfwerkzeuge: axe-core in den Browser-Tests, Lighthouse CI (nur Warnungen), Dependabot, Pflicht-Checks „Python-Tests fertig“ und „Browser-Tests fertig“ |
| #46 | Community Teil A: Twitch verknüpfen, Workflow `twitch-stats.yml`, Modul `community/`, Karte „Deine Woche auf Twitch“ |
| #47 | Community Teil B: Streamer der Woche (Vorschläge, Admin-Seite, Startseite, Abzeichen) |
| #48–#51 | Kleine Fixes: pycache entfernt, Twitch-Workflow-Ordner, „Stream-Layout“ doppelt im Profil, CodeQL-Meldungen |
| #52 | Impressum und Datenschutz: `impressum.html`, `datenschutz.html`, `js/legal-config.js` (Angaben noch Platzhalter), Footer-Links, Schalter „Streamer der Woche“ (`sotwOptIn`), Admin-Seite nur mit Zustimmung, „Konto löschen“ |
| #53 | Dependabot: `actions/checkout` 4 → 7 |
| #54 | Startseite: „Kostenlos registrieren“ nur für Abgemeldete |
| #56 | Clip Hunter für kleine Streams: TwitchDownloader-Import, Fehlalarm-Filter, Bewertung ohne Gleichstände, Inhalt statt Menge bei kleinen Chats, Clip-Signale, `evaluate --twitch-video` |
| #57 | Clip Hunter „Hybrid“, Teil 1: Markierungen als Hauptsignal (Stream-Marker, Markierungen im Chat, `cut-marks`) |
| #58 | Clip Hunter „Hybrid“, Teil 2: Stimme des Streamers (Whisper mit Wortzeiten, `transcribe`, `--voice`, `--voice-variants`) |
| #59 | Clip Hunter: Stimme an 8 echten VODs gemessen (kaum besser als Zufall), unbestätigte Stimme hinter dem Chat, PyAV `<17` für Whisper |
| #60 | Clip Hunter: Geräusche des Streamers (AudioSet-Klassifikator, `--sounds`), an 8 VODs gemessen (kaum besser als Zufall, Rang hinter dem Chat) |
| #61 | Doku: Kandidaten-Abdeckung breiter Listen an 7 VODs (Vorprüfung Bild-KI: lohnt sich als zweite Stufe nicht) |
| #62 | Marker per Tastenkürzel: `marker.html`, OBS-Tastenkürzel „Screenshot von Ausgabe erstellen“ → Twitch-Stream-Marker „SGE“, Guide „Marker setzen“ |
| #67 | Fertige Clips: `make-clips` (Hochformat-Vorlagen, Untertitel, Titel/Hook/Hashtags, `bericht.html`, `--rerender`), `marker.html` „Als Datei speichern“ |
| #68 | Kleinkram Dezember: Clip-Titel ohne doppelte Emojis und nie gleich dem Hook, „Tag N“ pro Spiel, `UNFIT_MOODS`, Community mit „Erneut versuchen“, Startseite schneller (Einstieg als CSS-Animation, GSAP nach `load`) |
| #63 | Marker: Clip-Länge wählen (30 s bis 5 min, Beschreibung „SGE <Sekunden>“), Clip Hunter schneidet danach. Am 23.12.2026 vom Nutzer echt getestet: funktioniert |
| #65, #66 | Dependabot: huggingface-hub-Bereich; PyAV (`av`) nicht mehr vorschlagen (Fallstrick 37) |
| #55 | Streamer der Woche als Event: Bereich der Startseite immer sichtbar, Event-Karte mit Countdown und 3 Schritten, frühere Gewinner, Hero-Link, Community-Banner, Profil-Karte |
| #37–#39 | Redesign im iOS-Stil (hell, matt) – am 29.11.2026 auf Wunsch des Nutzers, mit dem Kumpel abgesprochen, vollständig zurückgenommen (#40). Die Website hat wieder das vorherige dunkle Design. Ein neues Redesign nur nach gemeinsamer Entscheidung beider Entwickler. |

#1–#20 gemergt bis 17.11.2026, #21–#27 bis 22.11.2026, #28–#29 am 23.11.2026, #30–#32 am
25.11.2026, #33–#35 am 26.11.2026, #40 am 29.11.2026, #36 am 30.11.2026. Stand nach #29: CI grün (Website 218 Browser-Tests, Agenten 341 Python-Tests),
alle Seiten DE/EN ohne JS-Fehler. Nach #30: Agenten 877 Python-Tests grün; nach #31/#32: 965;
nach #34: 1003; nach #36: 1011 Python-Tests, 321 Browser-Tests.

## 5. Offene Pull Requests

- **#5** Setup Intelligence Agent: bewusst geparkt.
- **#69 Setups und Guides ohne Layout-Verschiebung** (Branch `fix/cls-setups-guides`): `main.main-js`
  mit `min-height: 100vh` (`css/setups.css`), Guides sofort aufbauen, Schriften vorladen; Lighthouse-CLS
  0,17–0,21 → 0–0,02. Test `tests/web/test_page_layout_shift.py`. Kein neuer Datenbank-Bereich, kein
  neuer Speicher-Schlüssel.
- Nach #62 (falls noch nicht geschehen): Redirect-URL `…/marker.html` in der
  Twitch-Entwicklerkonsole eintragen (Abschnitt 7).
- Nach #52 (falls noch nicht geschehen): **Regeln neu veröffentlichen** (`sotwOptIn`, geänderte
  `streamerOfWeek`); vor dem Livegang Angaben in `js/legal-config.js` eintragen und Texte
  rechtlich prüfen lassen.
- Offen nach #41: die zwei Checks „Python-Tests fertig“ und „Browser-Tests fertig“ im Ruleset
  „Main schützen“ als Pflicht eintragen (falls noch nicht geschehen).

### Details zu den zuletzt gemergten PRs (#14–#20)

**#14 Setups auf Englisch:** `js/setups-i18n.js` (`SETUPS_EN`, 161 Einträge, Platzhalter
wie „Dein {kategorie}-Setup“), `SGE_I18N.add()`, Helfer `t`/`tf`/`translateOptions` in
`js/setups.js`, Neu-Rendern bei `sge:language`.

**#15 Clip-Hunter-Kalibrierung:** Messung am LIGHTOR-Datensatz (100 Test-Streams, nur Chat).
Neue Standardwerte: `chat_window_seconds=12`, `chat_baseline_seconds=120`, `chat_min_z=2.0`,
`chat_reaction_lag_seconds=8` (`chat_min_gap_seconds` bleibt 25). Erweitertes Emote-Lexikon.
Neu: `benchmark.py` und der CLI-Befehl `benchmark`. Ergebnisse (Top 10):

| Daten | Clip enthält Highlight | Treffer ±5 s | Abdeckung (Top 15) | Zufall | nur Nachrichten zählen |
| --- | --- | --- | --- | --- | --- |
| Dota | 63 % | 52 % | 56 % | 13 % | 47 % |
| LoL | 72 % | 64 % | 48 % | 19 % | 67 % |
| Gesamt | 67 % | 58 % | 52 % | 17 % | 57 % |

Nur mit Chat ist bei etwa 62–72 % Schluss (die Labels sind unvollständig). Weitere Merkmale
(Nachrichtenlänge, Ähnlichkeit) brachten nichts Messbares. Eine Großbuchstaben-Heuristik
wurde getestet und wieder entfernt.

**#16 KI-Stufe:** `clip_hunter/ai_stage.py`, CLI `analyze --ai [--ai-max N] [--ai-model M]
[--transcribe] [--whisper-model small]`.
- Ein Sprachmodell prüft nur die besten 8 Kandidaten (höchstens 10). Es bekommt Chat-Auszug
  ±15 s (ohne Namen, Bots und Befehle) und optional ein lokales Whisper-Transkript.
- Antwort als JSON: clipwürdig, Sicherheit, Schnitt, Titel, Hook, Caption, Hashtags, Begründung.
  Die Antwort wird streng geprüft: Schnitt im Fenster, 12–60 s; Texte gekürzt.
- Clipwürdige Kandidaten rücken nach vorn. Der Export nutzt den KI-Schnitt, der Bericht zeigt
  die Texte.
- Standard: **Ollama lokal**, `http://localhost:11434/v1`, Modell `qwen2.5:7b`, kostenlos.
  Andere Anbieter über `SGE_CLIP_AI_BASE_URL`, `SGE_CLIP_AI_MODEL`, `SGE_CLIP_AI_API_KEY`,
  `SGE_CLIP_AI_TIMEOUT`. Entfernte Server nur per https, mit Datenschutzhinweis.
  **Nicht** `SGE_LLM_*` verwenden, die gehören zum Content-Strategist-Modul.
- Kennt ein Server den JSON-Modus nicht, wird automatisch ohne ihn wiederholt.
  Ist der Server weg, läuft die Analyse ohne KI weiter.
- Extra `whisper = ["faster-whisper>=1.0,<2"]`.

**#17 Warteliste:** `js/waitlist.js`. Daten: `waitlist/clipHunter/<uid>` =
`{createdAt (Serverzeit), platform?}`, keine zusätzliche E-Mail. Wer abgemeldet ist, sieht
das Login und wird danach automatisch vorgemerkt. Die Plattform wird beim Vormerken aus dem
öffentlichen Profil gelesen (Timing-Bug behoben).

**#18 Guides:** `guides.html` + `js/guides.js` (Inhalte als Daten DE/EN, nur `textContent`).
Sechs Guides: Plattform, OBS, erster Stream, Zeitplan, erste Zuschauer, Twitch Affiliate.
Fakten mit „Stand: November 2026“ und offizieller Quelle. Affiliate seit Juni 2026:
**25 Follower, 4 Stunden, 4 Tage, Ø 3 Zuschauer an 4 Tagen (in 30 Tagen)**.
„Guides“ steht in der Navigation aller Seiten.

**#19 Layout-Baukasten:** `layouts.html` (Editor), `overlay.html` (OBS-Browser-Quelle
1920×1080), `js/layout-core.js` (Prüfen/Kodieren; die Gestaltung steckt komplett in der URL).
- 4 Szenen (Startet gleich mit Countdown, Live mit Webcam-Rahmen bei x=60, y=640, 480×270,
  Pause, Ende). 3 Stile: Neon, Minimal, Kräftig.
- **OBS-Szenensammlung (.json):** Der Import prüft die Schlüssel `sources`, `name` und
  `current_scene`. Unter Windows sind Spielaufnahme, Webcam und Audio enthalten
  (wasapi_*), unter macOS/Linux Overlays und Mikrofon.
- Teilen per Link oder im Profil: `layouts/<uid>` = `{params ≤ 2000 Zeichen, updatedAt}`,
  wird beim Anzeigen immer neu geprüft. Die Profilseite zeigt Vorschau und
  „Design übernehmen“.

**#20 Kategorie-Check (Content Strategist auf echten Daten):** `agents/streaming_agents/category_check/`.
- Misst über die Twitch-API (Get Games → sonst Search Categories mit Vorschlägen,
  Get Streams nach Spiel-ID und Sprache, seitenweise je 100; Get Top Games für `suggest`).
  Gespeichert werden **nur Zuschauerzahlen** (JSONL).
- Berechnet: Live-Kanäle, Publikum, **Platz mit eigenen Zuschauern** (vorsichtig: hinter
  Gleichstand; bei Seitenlimit nur Untergrenze) und eine Einschätzung (Faustregeln:
  bis Platz 15 gut, bis 40 machbar, unter 25 Zuschauern gesamt wenig Publikum).
- **Beste Zeiten** sind 2-Stunden-Blöcke in Ortszeit, sortiert nach Publikum pro Platz.
  Nicht die leerste Uhrzeit, das war ein gefundener und behobener Denkfehler.
  `--window 16-24` funktioniert auch über Mitternacht.
- CLI: `measure`, `suggest`, `watch` (mindestens alle 10 Min.), `report` (+ `--html`/`--json`).
  API: `POST /api/v1/content/category-check` (nur Auswertung, kein Twitch-Zugriff).

**#23/#24 Layouts v2:** `js/layout-core.js` (Prüfen/Kodieren, Geometrie), `js/overlay.js`,
`js/layouts.js`, `js/layout-icons.js` (Logo-Upload), `css/overlay.css`, `css/layouts.css`.
- **URL-Parameter** (unbekannte Werte → Standard; Standardwerte stehen nicht in der URL, alte
  Links bleiben unverändert):
  - `cam`: Facecam-Ecke `tl`/`tr`/`bl`/`br` (Standard `bl`).
  - `cs`: Facecam-Größe `s`/`m`/`l` = 480×270 / 640×360 / 800×450 (Standard `s`).
  - `frame`: Rahmen `color` (farbig, Standard) oder `plain` (schlicht).
  - `fs`: Socials am Rahmen (`1` = an, nur bei `plain`).
  - `fi`: Logos anzeigen (`1` = an).
  - `u`: uid des angemeldeten Nutzers für die eigenen Logos. Steht **nur in den Overlay-Links**
    (Editor-Vorschau, Link-Liste, OBS-Export), **nie** im Teilen-Link und nie im Profil
    („Design übernehmen“ bekommt keine fremden Logos). Nur Buchstaben/Ziffern, 10–128 Zeichen.
- **Geometrie** an einer Stelle: `frameRect(config)`, `camRect(config)`, `plainBorders(config)`.
  Seitlich 60 px, oben ab y=112, unten bis y=968. Klein + farbig + unten links bleibt
  x=60, y=640, 480×270. `sceneCollection` setzt die Webcam-Quelle passend zu Position und Größe.
- **Logos:** Das Projekt liefert **keine** Plattform-Logos mit (Markenrecht). Angemeldete Nutzer
  laden eigene Bilder hoch (`js/layout-icons.js`, höchstens 300 KB, PNG/SVG/WebP). Im Browser
  werden sie über ein Canvas zu einer weißen 128×128-PNG-Maske umgerechnet (SVG nur als Bild
  geladen, nie ins DOM) und gespeichert unter `socialIcons/<uid>/<tw|yt|tt|ig|x>` (Data-URL,
  ≤ 40.000 Zeichen). Das Overlay lädt sie per REST-GET (`<databaseURL>/socialIcons/<uid>.json`,
  ohne Firebase-SDK) und zeigt sie per CSS `mask-image`, immer weiß. Fehlt ein Logo, steht Text.
- **Socials am Rahmen:** mit Logos höchstens 3, als Text höchstens 2 gleichzeitig; Handles bis
  15 Zeichen werden nie gekürzt; der Rest wechselt alle 8 s.
- **Schriften** selbst gehostet unter `fonts/` (SIL OFL, je `OFL.txt`): Oxanium (Neon),
  Sora (Minimal), Anton (Kräftig), Manrope (Fließtext). Kein Google Fonts im Overlay.

---

## 6. Roadmap und Status

**Hauptspur**
1. ✅ **Fundament:** PR #8 und #4 gemergt, PR #5 geparkt. Die Firebase-Regeln sind
   veröffentlicht, inklusive `layouts`, `waitlist` und `socialIcons` (zuletzt am 22.11.2026).
   Warteliste und „Layout im Profil“ wurden live getestet.
2. ✅ **Clip Hunter echt testen und kalibrieren** (PR #15). Zielkriterium war: mindestens die
   Hälfte der Top 10 clipwürdig. Erreicht mit 67 % „Clip enthält Highlight“, nur mit Chat.
   Offen: Audio an echten VODs mit Ton.
3. ✅ **KI-Stufe** (PR #16): Whisper lokal, Sprachmodell nur für die Top 5–10.
   Offen: Modell- und Budget-Entscheidung für einen gehosteten Anbieter, echter Test mit Ollama.
4. ⏸ **Backend und Beta-Bereich** (Firebase-Login, Limits pro Nutzer, Chat-Mitschnitt auf
   dem Server). Wartet auf die **Hosting-Entscheidung**.
5. ✅ **Content Strategist auf echten Daten** (PR #20, Kategorie-Check).
   ✅ Am 26.11.2026 echt gegen die Twitch-API getestet (`measure`, `suggest`, `report
   --html/--json`, Content Strategist mit `--measurements`): alles funktionierte, keine
   Fehler, kein Anfragelimit. Ergebnis zu Fallstrick 8 siehe Abschnitt 10.
   ✅ **Variante A** (PR #30): lokaler, regelbasierter Wochenplan für
   0–20 Zuschauer – echte Wochentage und Uhrzeiten in den eigenen Zeitfenstern, 9 Genres mit
   eigenen Formaten, Chat-Bedarf als Merkmal pro Format, Titel/Tags nach Twitch-Grenzen,
   Uhrzeiten nach Kategorie-Check-Messungen. CLI `python -m streaming_agents.content_strategist
   plan`, API `POST /api/v1/content/strategy`. Website „Weg A“: Planer als JavaScript
   (`js/strategist-core.js`), Inhalte als Export aus Python, Paritätstest (#35).
   ✅ **Website-Version** `wochenplan.html` (Teil 2, #36): kostenlos, ohne Anmeldung, alles
   im Browser; Formular in unter 2 Minuten, Plan mit Karten pro Stream, Kopieren, Kalender
   (.ics), Drucken, Link teilen. Ohne Messungen: Uhrzeiten aus den eigenen Zeitfenstern, die
   Messung nach Publikum kommt später (kein Kategorie-Check im Browser).
6. ⏳ Später: **Growth Analyst** und **Trend Scout**. Der Trend Scout kann auf den Messungen
   des Kategorie-Checks aufbauen (Wachstum von Kategorien über Tage).

**Nebenspur**
- a) ✅ Einfacher Layout-Baukasten (PR #19). Am 23.11.2026 vom Nutzer erfolgreich getestet:
  Import der Szenensammlung in OBS und Logo-Upload mit echtem Konto.
- b) ✅ Guides-Seite (PR #18)
- c) ✅ Beta-Warteliste an der Clip-Hunter-Kachel (PR #17)

---

## 7. Offene Punkte, die nur Menschen erledigen können

- **Firebase-Regeln neu veröffentlichen**, sobald ein PR einen neuen Datenbank-Bereich
  hinzufügt (Nutzer oder Kumpel): Realtime Database → Regeln → Inhalt von
  `database.rules.json` einfügen → Veröffentlichen. Zuletzt am 22.11.2026.
- **Twitch-Verknüpfung einrichten** (Anleitung `agents/docs/community.md`, Abschnitt
  „Einrichten“): Redirect-URL in der Twitch-Entwicklerkonsole, Firebase-Dienstkonto als
  Secret `FIREBASE_SERVICE_ACCOUNT`, `TWITCH_CLIENT_ID`/`TWITCH_CLIENT_SECRET` als Repo-Secrets,
  Regeln veröffentlichen, sich selbst unter `admins/<uid> = true` eintragen.
- **Redirect-URL für „Marker setzen“** in der Twitch-Entwicklerkonsole eintragen (dieselbe App
  wie die Twitch-Verknüpfung): `https://nimolabe.github.io/streaming_growth_engine/marker.html`.
  Ohne sie lehnt Twitch die Anmeldung auf `marker.html` ab. Danach einmal echt testen: OBS mit
  WebSocket-Server, Tastenkürzel „Screenshot von Ausgabe erstellen“, eigener Stream mit VODs.
- **Impressum und Datenschutzerklärung:** Seiten sind gebaut (#52).
  Offen: echte Angaben in `js/legal-config.js` eintragen (ladungsfähige Anschrift, ggf. c/o oder
  Impressums-Service), Texte von einer fachkundigen Person prüfen lassen, in der Firebase-Konsole
  die Datenverarbeitungsbedingungen von Google bestätigen.
- ✅ **Twitch-Entwickler-App** angelegt; Client-ID und Secret liegen als Umgebungsvariablen
  vor. Der Kategorie-Check wurde am 26.11.2026 echt getestet, der Clip-Hunter-Abgleich
  (Get Videos, Get Clips mit `vod_offset`) am 09.12.2026. Offen: `watch` über mehrere
  Tage laufen lassen, damit „beste Zeiten“ echte Daten bekommen.
- **Clip Hunter mit Ton nachmessen** (nach dem PR „Clip Hunter für kleine Streams“): die
  beiden Test-VODs lokal mit Audio (`.m4a` aus TwitchDownloader) und Chat-JSON auswerten,
  `evaluate --twitch-video … --chat … --video …` laufen lassen und die 5 bewerteten
  Audio-Stellen prüfen. In der Cloud-Umgebung ließ sich der Ton nicht laden.
- **Eigene Stream-Marker testen** (nach dem PR „Markierungen als Hauptsignal“): in der
  Twitch-Entwicklerkonsole eine App vom Typ **„Öffentlich“** anlegen (Device Code Flow ohne
  Secret), Client-ID als `SGE_TWITCH_DEVICE_CLIENT_ID` setzen, `twitch-login --save`, in einem
  eigenen Stream ein paar Marker setzen (`/marker` oder „Add Stream Marker“) und
  `analyze --twitch-video …` bzw. `cut-marks` laufen lassen. Ging in der Cloud nicht (keine
  eigene Anmeldung).
- **Fertige Clips echt testen** (nach dem PR „Fertige Clips“): nach einem eigenen Stream auf
  `marker.html` „Als Datei speichern“, VOD mit TwitchDownloader in 720p laden, unter Windows nach
  `agents/docs/clip-hunter.md` → „Fertige Clips“ `make-clips` laufen lassen, Clips auf dem Handy
  ansehen (Untertitel nicht unter den App-Knöpfen?), eine `.srt` korrigieren und `--rerender`.
- **Entscheidung Bild-KI** (#61): Raster-Test mit Bild-KI ja oder nein, Modell und Budget
  (Schätzung: Sonnet 5.5 etwa 0,16 $ pro VOD-Stunde, Haiku 5.5 etwa 0,01 $).
- **Geräusch-Stellen von Hand bewerten** (#60): die Top 8
  „nur Geräusche“ von VOD 2950868188 ansehen (Links im PR) und gut/mittel/schlecht notieren.
- **Stimm-Stellen von Hand bewerten** (#59): die Top 8
  „nur Stimme“ von VOD 2950868188 ansehen (Links im PR) und gut/mittel/schlecht notieren.
  Zuschauer-Clips sind eine unvollständige Messlatte; erst die Handbewertung zeigt, ob die
  Stimme gute, aber ungeclippte Momente findet.
- **KI-Stufe testen:** Ollama installieren, `ollama pull qwen2.5:7b`, dann
  `python -m streaming_agents.clip_hunter analyze --video vod.mp4 --chat chat.jsonl --ai --transcribe --report bericht.html`.
- **Entscheidungen:** Hosting für Schritt 4; Modell und Budget für einen gehosteten KI-Anbieter.
- **Aufräumen:** die alten Branches `feature/ki-agenten` und `feature/clip-hunter-chat`
  löschen, Repo `streaming_ai_agents` archivieren. Beides ist durch die Rechte der KI
  blockiert und muss manuell passieren.

## 8. Nicht getestet (ehrlich)

- Twitch-Verknüpfung mit echter Twitch-Anmeldung im Browser und der Workflow mit echtem
  Firebase-Dienstkonto (getestet: Get Users/Streams/Videos echt per `community check`, alles
  andere nachgebaut).

- „Marker setzen“ (`marker.html`): nur mit nachgebautem obs-websocket und nachgebauter
  Twitch-API getestet. Nicht getestet: echtes OBS (Windows/macOS/Linux), echte Twitch-Anmeldung
  mit dem Scope `channel:manage:broadcast`, echter Stream, andere Browser als Chromium (Firefox,
  Safari: `ws://localhost` von einer https-Seite), Abfragen des Browsers zum Zugriff aufs lokale
  Netzwerk, schlafende Hintergrund-Tabs.
- Fertige Clips (`make-clips`): nur synthetisch getestet (Testbild + Sinuston bzw. Sprachsynthese
  flite, Whisper `tiny`, Linux, 4 Kerne, ohne GPU). Nicht getestet: echtes VOD, echte Stimme,
  Whisper `small` und größer, Windows/macOS (Anleitung für Windows ungeprüft), Upload auf
  TikTok/Shorts/Reels (sichere Fläche sind Erfahrungswerte), KI-Texte mit echtem Ollama,
  „Als Datei speichern“ mit echtem Twitch (nur nachgebaute API) und in Firefox/Safari.
- Clip-Länge („SGE <Sekunden>“): nur mit nachgebauter Twitch-API und Clip Hunter mit
  nachgebauten Markern getestet; kein echter Marker mit Beschreibung „SGE 90“ in einem echten VOD
  gelesen und geschnitten. Die Grenze von YouTube Shorts (3 Minuten) ist an der YouTube-Hilfe
  geprüft (16.12.2026); die von TikTok nicht (Seite in der Cloud-Umgebung nicht erreichbar).
- KI-Stufe mit einem echten Modell und echtem Whisper (getestet nur mit nachgebautem Server).
- Kategorie-Check: `watch` über längere Zeit und damit „beste Zeiten“ aus echten Messungen
  (am 26.11.2026 nur einzelne Messungen um etwa 12 Uhr Ortszeit). `measure`, `suggest`,
  `report` und der Content Strategist mit echten Messungen sind seit dem 26.11.2026 echt
  getestet.
- Audio-Spitzen des Clip Hunters an echten VODs, also auch die neue Audio-Bewertung (stetig,
  Schwelle pro VOD, gedämpft bei kleinem Chat) – nur mit nachgebauten Daten getestet. Die
  Messung vom 09.12.2026 an 9 kleinen VODs war **nur Chat**.
- Stimme des Streamers: am 10.12.2026 an 8 echten VODs mit Ton und Whisper `small` gemessen
  (6 englisch, 2 deutsch; nur CPU, ohne GPU). Nicht gemessen: andere Whisper-Modelle
  (`base`/`medium`/`large-v3`), eigene Streams mit Stream-Markern, die Handbewertung der
  Stimm-Stellen (offen). Die neue Rangfolge betrifft nur die Stimme; LIGHTOR (ohne Ton) ist
  davon nicht berührt und wurde nicht neu gemessen.
- Geräusche des Streamers: am 14.12.2026 an denselben 8 VODs gemessen (CPU, 4 Kerne, ohne GPU,
  Linux). Nicht getestet: Windows/macOS, GPU, AST oder andere Modelle im Vergleich (AST nur auf
  Geschwindigkeit geprüft), Vergleich mit dem Original-Code des Hubs (bewusst nicht ausgeführt;
  geprüft: Gewichte passen strikt, Mel-Filter wie torchaudio), Handbewertung (offen).
- Kandidaten-Abdeckung (#61): am 16.12.2026 an 7 VODs gemessen (Linux, CPU, 4 Kerne). Nicht
  getestet: eine Bild-KI selbst (nur Kosten gerechnet, Preise und Bild-Token-Formel nicht live
  geprüft), andere Toleranzen als ±30 s, das Video (nur Ton und Chat geladen).
- Stream-Marker und Device Code Flow nur mit nachgebauter Twitch-API getestet (keine echte
  Anmeldung, Marker fremder Kanäle sind nicht abrufbar). Echt getestet: Get Videos/Get Clips
  und die Chat-Markierungen an 9 kleinen VODs (nur Chat).
- TwitchDownloader: Import mit echten Dateien (CLI 1.56.6, Linux, aus dem Quelltext gebaut)
  geprüft; die Windows-App selbst nicht. Systemtexte (Abos, Raids) nur auf Englisch gesehen.

---

## 9. Prüfen und Testen

```bash
cd agents
python -m pip install -e ".[dev]"
ruff check .
python -m pytest -q
# Clip Hunter gegen LIGHTOR (Datensatz separat klonen, NICHT committen):
#   git clone https://github.com/sfu-db/Lightor_Exp
#   python -m streaming_agents.clip_hunter benchmark --lightor <Pfad>/Lightor_Exp --game all --split test
# Clip Hunter an kleinen VODs mit Zuschauer-Clips (TWITCH_CLIENT_ID/-SECRET nötig, Chat per
# TwitchDownloader, Dateien NICHT committen):
#   python -m streaming_agents.clip_hunter evaluate --twitch-video <ID> --chat chat.json [--video audio.m4a]
#   … dasselbe mit --without-clip-signals (ehrlicher Vergleich)
```

Content Strategist für die Website (nach jeder Änderung an Inhalten oder Planer, aus `agents/`):

```bash
python -m streaming_agents.content_strategist export-web --out ../data/content-strategist.json
python tests/strategist_parity.py      # Paritäts-Fixtures neu erzeugen
node ../tests/web/strategist_parity.mjs  # JavaScript gegen Python prüfen (ohne Browser)
```

Website lokal: `python -m http.server` in der Repo-Wurzel, dann im Browser öffnen.

Browser-Tests: `tests/web/` (Playwright, Chromium headless), Aufruf aus der Repo-Wurzel mit
`python -m pytest tests/web -q`. Die Tests starten selbst einen lokalen Server, beantworten
Anfragen nach außen mit 204 und bauen Firebase über Stub-Module nach
(`gstatic.com/firebasejs/...` → `tests/web/stubs/`). Anleitung: `tests/web/README.md`.
Die CI (`.github/workflows/web-tests.yml`) führt sie bei Änderungen an `*.html`, `js/**`,
`css/**`, `database.rules.json`, `tests/web/**`, `tests/fixtures/**`, `data/**` und `agents/**`
aus. Lokal ohne passende Playwright-Browser: `SGE_CHROMIUM=/pfad/zu/chrome`.

**Twitch-Verknüpfung:** `tests/web/test_twitch_link.py` fängt `id.twitch.tv` und `api.twitch.tv`
im Browser ab. `window.__denyPaths = ["twitchLinks"]` im Datenbank-Stub simuliert fehlende Regeln
nur für einen Bereich.

**Barrierefreiheit (axe-core):** `tests/web/test_accessibility.py` führt axe-core 4.14.1 auf allen
Hauptseiten aus (DE/EN, 1280 und 390 px, außerdem Wochenplan mit Plan und Fehlern sowie das
Anmelde-Fenster). Verstöße „critical“/„serious“ lassen den Test scheitern; Ausnahmen nur mit
Begründung in `EXCEPTIONS` (derzeit: dekoratives Laufband der Startseite). axe-core liegt fest
unter `tests/web/vendor/` (Version, Lizenz MPL-2.0, Prüfsumme in `vendor/README.md`), wird per
`add_script_tag(path=…)` eingespielt, nie aus dem Internet. Mittlere und kleine Hinweise ansehen:
`SGE_AXE_REPORT=1 python -m pytest tests/web/test_accessibility.py -q -s`.

**Lighthouse CI:** `.github/workflows/lighthouse.yml` mit `lighthouserc.json` (`@lhci/cli@0.16.1`,
lokaler `python -m http.server`, 7 Seiten, je 3 Läufe). Vorerst nur Warnungen; Ziele
Performance ≥ 80, Barrierefreiheit ≥ 90, Best Practices ≥ 90, SEO ≥ 90. Ergebnisse als Artefakt
„lighthouse-ergebnisse“ und als Tabelle in der Zusammenfassung des Laufs. Lokal:
`CHROME_PATH=/pfad/zu/chrome npx @lhci/cli@0.16.1 autorun --config=./lighthouserc.json`.

**Pflicht-Checks:** `agents-tests.yml` und `web-tests.yml` laufen bei **jedem** PR. Der erste Job
prüft per `dorny/paths-filter` (per SHA gepinnt), ob relevante Dateien geändert wurden; nur dann
laufen die Tests. Die Abschluss-Jobs **„Python-Tests fertig“** und **„Browser-Tests fertig“**
laufen immer: grün bei grünen oder übersprungenen Tests, rot bei Fehlern. Genau diese zwei Namen
stehen im Ruleset „Main schützen“ als Pflicht. Einen Job nie umbenennen, ohne das Ruleset
anzupassen. **Dependabot** (`.github/dependabot.yml`) schlägt wöchentlich Updates für GitHub
Actions und die Python-Pakete in `agents/` vor (Beschriftung „abhängigkeiten“, je höchstens 5).

Prüfliste für Website-Änderungen:
- **Neue Datenverarbeitung → Datenschutzerklärung anpassen** (`datenschutz.html`, Deutsch und
  Englisch, Datum „Stand“ ändern). Gilt für neue Datenbank-Bereiche, neue `localStorage`-/
  `sessionStorage`-Schlüssel, neue externe Dienste oder Hosts und neue öffentliche Angaben.
  `tests/web/test_legal.py` prüft Speicher-Schlüssel und Datenbank-Bereiche gegen die Erklärung.
- Deutsch und Englisch, auch beim Umschalten; keine deutschen Reste im Englischen.
- Desktop und Handy (390 und 360 px, Setups auch 320 px, kein seitliches Scrollen); keine
  JS-Fehler in der Konsole.
- Angemeldet und abgemeldet; Verhalten ohne veröffentlichte Firebase-Regeln.
- Eingaben aus URL oder Datenbank: XSS-Versuche (`<img onerror>`, `<script>`) bleiben Text.
- Barrierefreiheit: `tests/web/test_accessibility.py` grün (axe-core); neue Zustände (Fenster,
  Fehler, Ergebnisse) dort mit aufnehmen.

---

## 10. Bekannte Fallstricke

1. i18n übersetzt nur exakte Textknoten. Sätze mit `<strong>` mittendrin zerfallen in
   Teile, die sich nicht übersetzen lassen. Solche Texte ohne Inline-Tags schreiben oder per
   JS rendern.
2. Neue i18n-Einträge ans Ende der Map, nicht neben bestehende Einträge. Sonst kollidieren
   parallele PRs.
3. GSAP und CSS-`transition: transform` vertragen sich nicht.
4. `SGE_LLM_*` gehört dem Content-Strategist-LLM-Modul, `SGE_CLIP_AI_*` der KI-Stufe des
   Clip Hunters.
5. Zeitzonen: Unter Windows fehlt oft die IANA-Datenbank (`zoneinfo`). Für Ortszeit
   `datetime.astimezone()` ohne Argument verwenden.
6. Firebase-Regeln: Manche Regex-/Validate-Muster lehnt Firebase ab (siehe PR #8).
   Funktionen müssen auch ohne veröffentlichte Regeln sauber reagieren
   (`PERMISSION_DENIED` → freundliche Meldung).
7. Seiten mit neuer Navigation: Wer eine Seite aus einer älteren kopiert, übernimmt deren
   Navigation. Prüfen, dass alle Nav-Links (inklusive „Guides“) vorhanden sind.
8. Twitch-API: Bei Get Games ist der Name ein exakter Treffer, die Groß-/Kleinschreibung ist
   aber **egal** (echt getestet am 26.11.2026: „valorant“, „Valorant“ → VALORANT,
   „MINECRAFT“ → Minecraft, „just chatting“ → Just Chatting). Der Rückfall über Search
   Categories greift damit nur bei echten Abweichungen und liefert dort brauchbare
   Vorschläge („Phasmo“ → Phasmophobia, „Fortnight“ → Fortnite). Achtung: Counter-Strike 2
   heißt auf Twitch „Counter-Strike“ (ID 32399); „Counter Strike 2“ und „Counter-Strike 2“
   werden nicht gefunden. Abkürzungen können exakt auf ein anderes Spiel passen („CS2“ →
   „Carrot Slime 2“). **Seit PR #34** übersetzt
   `category_check/aliases.py` gängige Kurzformen VOR Get Games in den offiziellen Namen
   (CS2 → Counter-Strike, LoL, GTA/GTA 5, WoW, Apex, R6 → Rainbow Six Siege, EA FC → EA Sports
   FC 27, TFT, DbD u. a.; jedes Ziel per API geprüft). Ausgabe, Bericht und Messdatei zeigen
   „CS2 → Counter-Strike (Alias)“. Neue Aliasse nur aufnehmen, wenn Get Games den Zielnamen
   exakt kennt; „EA FC“ bei der nächsten FC-Ausgabe anpassen. Die Genre-Aliasse in
   `content_strategist/genres.py` sind etwas anderes (Wort-Treffer → Genre) und bleiben getrennt.
9. Nichts mergen ohne ausdrücklichen Auftrag. Branches löschen oder Repos archivieren
   wird für die KI blockiert.
10. Neue Datenbank-Bereiche → Regeln in der Firebase-Konsole neu veröffentlichen, sonst
    antwortet die Datenbank mit `PERMISSION_DENIED`. Im PR deutlich darauf hinweisen.
11. Grids am Handy: `minmax(0, 1fr)` statt `1fr` verwenden, sonst wird die Spalte so breit wie
    ihr Inhalt und die Seite scrollt seitlich (PR #22, #23).
12. Keine Marken-Logos ins Repo. Plattform-Logos nur als eigene Uploads der Nutzer (#24).
13. Keine externen Schriften/CDNs mit Personenbezug (z. B. Google Fonts überträgt die IP-Adresse).
    Schriften liegen selbst gehostet unter `fonts/` (je Familie ein Ordner mit `OFL.txt`),
    eingebunden über `css/fonts.css` (Website) bzw. `css/overlay.css` (Overlay). Bilder liegen
    selbst gehostet unter `images/` (WebP mit `-600`-Variante per `srcset`, Herkunft und Lizenz
    in `images/README.md`). Der Test `test_no_requests_to_foreign_hosts` erlaubt fremde Hosts
    nur aus der Firebase-Liste `ALLOWED_FOREIGN` in `tests/web/test_pages.py`;
    `test_no_requests_to_google_fonts` prüft zusätzlich Google Fonts für jede Seite.
14. Dekorative Fortschrittsanzeigen nie automatisch füllen – nur echte Nutzeraktionen zählen.
    Die „Ersten Quests“ der Startseite haben sich früher beim Scrollen selbst abgehakt und die
    XP-Leiste gefüllt; das wirkte unehrlich. Seit dem PR „Quests und Community“ zählt nur ein
    Klick auf die Checkbox (`js/quests.js`). Dasselbe gilt für Zähler, Badges und
    Community-Angaben: nichts versprechen oder anzeigen, was nicht wirklich passiert ist.
15. Glücksspiel wird nicht unterstützt (Entscheidung des Nutzers vom 26.11.2026): nie
    vorschlagen, nie messen, nie planen; keine Option zum Einschalten. Die eine Liste steht in
    `category_check/gambling.py` (IDs und Namen, Stand November 2026); Kategorie-Check und
    Content Strategist nutzen sie gemeinsam, ein späterer Website-Export muss sie übernehmen.
    `suggest` nennt nur die Zahl, `measure`/`watch` lehnen freundlich ab (nur Glücksspiel →
    Exit-Code 2), `report`/API ignorieren alte Einträge, der Planer entfernt das Spiel (allein →
    Fehler). Die Website-Version bekommt die Liste über `data/content-strategist.json`.
16. Inhalte des Content Strategist nur in Python ändern (`content_strategist/formats.py`,
    `titles.py`, `genres.py` usw.), dann `export-web` ausführen und die Paritäts-Fixtures neu
    erzeugen (`python tests/strategist_parity.py` in `agents/`). Nie `data/content-strategist.json`
    von Hand bearbeiten. Die Planer-Logik (Hinweise, Fehlermeldungen, Reihenfolge) steht zweimal:
    in `planner.py` und in `js/strategist-core.js`. Eine Änderung dort muss in beiden
    Dateien passieren, sonst schlägt der Paritätstest fehl. Nicht den Test lockern, sondern die
    Ursache beheben. Typische Stolperfallen JS ↔ Python: Codepoints statt `.length`, `casefold`
    statt `toLowerCase`, Unicode-`\w`, Python-Whitespace, `//` und `%` bei negativen Zahlen.
17. Inhalte aus Daten (Spielnamen, Plantexte, Profile) gehören in einen Bereich mit
    `translate="no"`, sonst übersetzt `js/i18n.js` zufällig passende Textknoten (ein Spiel namens
    „Pause“ würde zu „Be right back“). Beschriftungen dort per `SGE_I18N.t()` setzen und bei
    `sge:language` neu zeichnen.
18. Navigation und mittlere Breiten: Jeder neue Navigationseintrag muss bei 768–1180 px in eine
    Zeile passen (`test_desktop_navigation_fits_in_one_row`). `html` scrollt weich
    (`scroll-behavior: smooth`) und die Navigation klebt oben: Beim Scrollen zu Meldungen
    `scroll-margin-top` setzen, in Tests auf das Ende der Animation warten.
19. Weißer Text auf Lila: Knöpfe und Plaketten mit weißer Schrift nutzen `--accent-btn`
    (`#715ef1`, 4,6:1) bzw. `--accent-btn-hover` (`#6a57e8`, 5,1:1) – **nicht** `--accent`
    (`#8b7cf6`, nur 3,3:1 mit Weiß). `--accent` bleibt für lila Text und Linien auf dunklem Grund
    (5,8:1). axe-core prüft das bei jedem Lauf.
20. axe-core und Bewegung: Die Barrierefreiheits-Tests laufen mit `reduced_motion="reduce"`, sonst
    misst axe halb eingeblendete GSAP-Elemente und meldet schwankende Kontraste. Scrollbare
    Bereiche (z. B. Tabellen am Handy) brauchen `tabindex="0"`, `role="region"` und eine
    Beschriftung (axe: `scrollable-region-focusable`).
21. Twitch-Follower: „Get Channel Followers“ verlangt laut offizieller Doku (geprüft 30.11.2026)
    ein **Nutzer-Token** mit `moderator:read:followers`; ein App-Token ist nicht vorgesehen.
    Darum sammelt `community/` keine Follower. Nicht „mal eben“ einbauen – vorher Doku prüfen.
    Die Doku liegt unter dev.twitch.tv (in der Cloud-Umgebung freigeschaltet).
22. Twitch-Token im Browser: `js/twitch-link.js` nimmt `access_token`/`state` beim Laden sofort
    aus der Adresse, nutzt das Token nur für Get Users und widerruft es dann. Nie speichern,
    nie loggen. Die Verknüpfung ist ohne eigenen Server **nicht fälschungssicher** – Admins
    entscheiden selbst.
23. `twitchStats` schreibt nur der Workflow (Dienstkonto, umgeht die Regeln). Nutzer dürfen dort
    nur löschen. Neue Felder dort zuerst in `community/stats.py` (Python) anlegen.
24. axe: In `<dl>` dürfen in `<div>`-Gruppen nur `<dt>`/`<dd>` stehen – Notizen als zweites `<dd>`.
25. Streamer der Woche: Die Punktzahl ist nur eine Sortierhilfe; die Gewichte stehen allein in
    `js/sotw-config.js` (Startseite und Admin-Seite lesen sie von dort). Glücksspiel-Kanäle
    (`summary.gambling`) kommen nie in die Vorauswahl. `streamerOfWeek` ist öffentlich lesbar –
    dort nur speichern, was auf die Startseite darf (keine Kennzahlen).
26. Startseite am Handy: Direkt nach dem Laden ist die Seite wegen der Hero-Animation kurz breiter
    als 360 px. Breiten-Tests erst nach dem Scrollen messen (wie `test_pages.py`).
27. Impressum/Datenschutz: Persönliche Angaben stehen **nur** in `js/legal-config.js`, nie in den
    HTML-Seiten, und werden per `textContent` eingesetzt. Keine Angaben erfinden oder raten.
    `datenschutz.html` beschreibt den echten Code – bei jeder neuen Datenverarbeitung mitändern
    (siehe Prüfliste in Abschnitt 9). Rechtsgrundlagen: § 5 DDG (nicht mehr § 5 TMG), § 18 Abs. 2
    MStV, § 25 TDDDG (früher TTDSG).
28. „Streamer der Woche“ nur mit Zustimmung (`sotwOptIn/<uid>/optIn === true`): `shortlist()` in
    `js/sotw-core.js` filtert, die Regel für `streamerOfWeek` prüft es zusätzlich serverseitig.
    Wer die Zustimmung abschaltet oder das Konto löscht, löscht auch eigene `streamerOfWeek`-Einträge.
30. Streamer-der-Woche-Event: Zeitpunkt der Auswahl nur in `SOTW_SELECTION` (`js/sotw-config.js`)
    ändern, nie im Text hart codieren; er muss nach der Wochenauswertung in
    `.github/workflows/twitch-stats.yml` liegen (montags 03:17 UTC). Zeitzonen per `Intl`, nicht
    per fester Verschiebung (Sommer-/Winterzeit). Der eigene Stand auf der Startseite liest nur
    eigene Daten (`profiles`, `twitchLinks`, `sotwOptIn` der eigenen uid) und meldet Fehler per
    `console.warn` (Tests verlangen null `console.error`).
31. Event `sge:twitch-link` (detail `{linked}`) feuert `js/twitch-profile.js` nach dem Laden und
    nach dem Trennen; die Profil-Karte `#sotw-optin` hört darauf. Sprungmarken auf `profil.html`
    stehen in `JUMP_TARGETS` in `js/profil.js` – neue Bereiche dort eintragen und
    `scroll-margin-top` setzen.
32. CSS-Reihenfolge: Eine Handy-Regel in `@media` muss **nach** der Grundregel gleicher
    Spezifität stehen, sonst gewinnt die Grundregel (passiert bei den Schritten der Profil-Karte).
    Daten-Attribute nicht doppelt belegen: `data-sotw-past` ist der Container der früheren
    Gewinner, die Links tragen `data-sotw-week`.
33. Clip Hunter bei kleinen Chats (1–5 Chatter pro Minute, Messung 09.12.2026): Der Chat
    reagiert dort vor allem auf Abos/Geschenke, Stream-Start, Begrüßungen, Niesen („bless“)
    und Befehle – das sind Fehlalarme (`noise_kind()` in `reactions.py`, Alarm-Nähe in
    `chat_signal.py`). Viele verschiedene Chatter gleichzeitig gibt es kaum; darum zählt bei
    unter 10 Chattern/Min. der *Inhalt* (`_content_moments`), nicht die Menge. Lautstärke ist
    in Shootern ständig hoch: nie bei einem festen dB-Wert kappen (sonst Gleichstände und
    Sortierung nach Uhrzeit), Spitzen pro VOD begrenzen (`audio_max_spikes_per_hour`).
    Änderungen immer zweifach prüfen: `benchmark` (LIGHTOR, große Chats, darf nicht schlechter
    werden) und `evaluate --twitch-video` an kleinen VODs **mit und ohne**
    `--without-clip-signals` – gepostete Clip-Links *sind* oft die Zuschauer-Clips, an denen
    gemessen wird (zirkulär). Nicht an einzelne bewertete Stellen anpassen.
34. TwitchDownloader-JSON (Format 1.4): Abos, Geschenk-Abos, Raids und Watch-Streaks stehen als
    **Text** im Kommentar („… subscribed with Prime“, „… is gifting 5 Tier 1 Subs“,
    „22 raiders from … have joined!“), nicht als Feld; Bits in `bits_spent`. Erkennung nur,
    wenn der Absender in den ersten Wörtern steht. Die Dateien enthalten Klarnamen: nur
    pseudonymisiert weiterverarbeiten, nie committen (auch keine Chat-, Ton- oder Clipdaten
    Dritter); im Repo nur `agents/tests/data/twitchdownloader_beispiel.json` (synthetisch).
35. Clip Hunter „Hybrid“: Zuschauer-Clips sind Messlatte **und** mögliche Quelle. `evaluate`
    und `analyze --compare` nutzen sie deshalb nie als Markierung (nur mit
    `--marks-from-viewer-clips`, Ergebnis dann „zirkulär“). Stream-Marker lesen braucht ein
    **Nutzer-Token** (`user:read:broadcast`, nur eigener Kanal oder Editor) – nie ein App-Token
    versuchen. Device Code Flow nur mit einer Twitch-App vom Typ „Öffentlich“; Fehler beim
    Abholen stehen in `message` (`authorization_pending`, `invalid device code`), nicht in
    `error`. Erneuerungs-Tokens öffentlicher Clients gelten nur **einmal** – nach jedem Erneuern
    sofort das neue speichern. `/marker` steht nicht im Chat-Mitschnitt (Befehl an Twitch).
    Die Twitch-Hilfe (help.twitch.tv) ist eine JavaScript-Seite: nur im Browser lesbar.
36. Clip Hunter Stimme: Lautstärke nur **innerhalb von Sprachabschnitten** werten (sonst zählen
    Explosionen im Spiel). Whisper erfindet in Stille Sätze („Thanks for watching“, „Untertitel
    im Auftrag …“) – stehen in `_HALLUCINATIONS` in `voice.py`. Alltagswörter („was“, „ja“,
    „oh“) nie als Ausruf zählen. Neue Ausrufe nur als Mehrwort-Phrasen in `_PHRASES`. Ein
    Transkript enthält gesprochene Sätze: nie committen.
37. Whisper/PyAV: faster-whisper 1.2 übergibt PyAV `metadata_errors`, das PyAV ab 17 nicht mehr
    kennt – jede echte Transkription scheiterte („Die Transkription ist fehlgeschlagen“), die
    Tests mit nachgebautem Modell merkten nichts. Darum `av>=11,<17` im Extra `whisper`. Erst
    lockern, wenn faster-whisper das behoben hat, und dann einmal echt transkribieren.
38. Messen mit Zuschauer-Clips: Get Clips mit Zeitfenster liefert nicht immer dieselbe Menge
    (ein VOD: 23–28 Clips je Abfrage). Für Vergleiche die Clips einmal einfrieren (mehrfach
    abfragen, nach ID vereinigen, als Datei speichern) und alle Varianten mit `--viewer-clips`
    gegen dieselbe Datei messen. Die Datei enthält Clip-Titel Dritter: nie committen. Alte VODs
    können nachträglich „nur für Abonnenten“ werden (Ton gesperrt) – nicht umgehen, ausweisen.
39. Clip Hunter Stimme im Rang (#59): Unbestätigte Stimme steht **hinter** den Chat-Reaktionen,
    nur vom Chat bestätigte davor (`UNCONFIRMED_VOICE_RANK` in `hybrid.py`). Grund: Allein war
    sie an 8 echten VODs kaum besser als Zufall (6,3 % zu 4,5 %), die Wertung sagte nichts voraus,
    und mit 10–54 Stellen pro Stunde verdrängte sie den Chat. Nicht an Schwellen drehen, um
    einzelne Treffer zu holen; ein neues Stimm-Merkmal erst einbauen, wenn es an diesen VODs
    messbar über Zufall liegt (Transkripte lokal behalten, `evaluate --transcript`).
40. Clip Hunter Geräusche (#60): Unbestätigte Geräusche stehen **hinter**
    den Chat-Reaktionen (`UNCONFIRMED_SOUND_RANK` in `hybrid.py`, gemessen: davor schlechter).
    Allein kaum besser als Zufall (7,1 % zu 5,2 %), die Wertung sagt nichts voraus. Das Modell
    wird ohne `trust_remote_code` geladen (Hub-Code läuft mit transformers 5 nicht und wäre
    fremder Code): Architektur in `build_model()` nachgebaut, Gewichte strikt geladen, Revision
    in `MODEL_REVISION` fest. Mel-Spektrogramm ohne torchaudio (wird eingestellt), Test gegen
    torchaudio nur, wenn installiert. Ein neues Geräusch-Merkmal oder eine andere Sortierung
    (z. B. nach Wahrscheinlichkeit) erst übernehmen, wenn es an **neuen** VODs vorher festgelegt
    messbar über Zufall liegt. Geräusch-Dateien (`--sounds-out`) nicht committen.
41. Abdeckung langer Kandidatenlisten (#61): Ab etwa 30 Kandidaten pro Stunde trifft schon der
    Zufall die meisten Clip-Momente (±30 s macht jeden Moment etwa 90 s breit). Abdeckung nie
    ohne Zufall **und** ein gleichmäßiges Raster daneben berichten – das Raster war dort besser
    als jede Signal-Vereinigung. VODs können verschwinden (2946071240 am 16.12.2026 gelöscht):
    für Vergleiche Ton/Chat lokal behalten, nie committen.
42. Marker per Tastenkürzel: Eine Webseite bekommt keine Tasten, während das Spiel vorn ist –
    darum der Weg über OBS. Ein OBS-Lua-Skript kann obs-websocket-Clients **kein** eigenes
    Ereignis schicken (`CustomEvent` nur per `BroadcastCustomEvent` eines Clients, Vendor-Events
    nur über die C-Schnittstelle). Das eingebaute Kürzel „Screenshot von Ausgabe erstellen“ meldet
    `ScreenshotSaved` (ab obs-websocket 5.1.0) – Nebenwirkung: ein Bild pro Druck im
    Aufnahme-Ordner. Twitch hat keinen Scope nur für Marker (`channel:manage:broadcast` erlaubt
    auch Titel/Kategorie): Das Token liegt anders als bei der Verknüpfung (Fallstrick 22) bewusst
    im `localStorage`, wird nie geloggt und muss laut Twitch beim Start und stündlich per
    `/oauth2/validate` geprüft werden. `js/twitch-link.js` nicht auf `marker.html` importieren: Es
    nimmt beim Laden jedes `#access_token` aus der Adresse. In Tests: Rückkehr von Twitch erst
    nach einer anderen Seite laden (`page.goto` nur mit neuem Hash lädt nicht neu); Chrome meldet
    HTTP-Fehler (401/404) selbst als `console.error` („Failed to load resource“).
43. Clip-Länge der Marker: Die erlaubten Längen stehen zweimal – `CLIP_LENGTHS` in
    `js/marker-core.js` und `WEBSITE_CLIP_SECONDS` in `agents/…/clip_hunter/markers.py`. Nur beide
    zusammen ändern. Ob Markierungen derselbe Moment sind, entscheidet das Standardfenster (sonst
    verschluckt ein 5-Minuten-Clip alle Markierungen davor); für den Schnitt gilt die gewählte
    Länge plus `mark_after`, nicht `mark_max_seconds` (90 s). Plattform-Grenzen (Shorts, TikTok)
    nur mit offizieller Quelle nennen und mit Stand versehen.
44. Fertige Clips (`make-clips`): Nie geratene Stellen als „fertige Clips“ ausgeben – ohne
    Markierung kein Clip. Untertitel/Hook-Ränder stehen nur in `subtitles.py`/`vertical.py`
    (Erfahrungswerte, keine offizielle Pixelangabe). Pfade nie in den FFmpeg-Filtergraph schreiben
    (Windows: `C:` und `\` zerlegen ihn) – gerendert wird in einem Arbeitsordner mit `sub.ass` und
    `fonts/`. `geq` pro Bild ist langsam (Kreis: 44 s statt 12 s): Masken einmal als Bild
    berechnen. faster-whisper kennt `hotwords` erst ab 1.0.2, darum per Signatur prüfen. Die
    Marker-Datei von `marker.html` und `load_marks_file()` gehören zusammen (Test per Node);
    Glücksspiel-Begriffe werden auch aus KI-Texten gefiltert. `.ass`/`.srt`/`.txt` enthalten
    gesprochene Sätze: nie committen.
45. Startseite und Lighthouse (Kleinkram Dezember 2026): Der Einstieg (Navigation, Überschrift,
    Hero-Text, Stream-Fenster) ist eine **CSS-Keyframe-Animation** in `css/style.css`, GSAP/
    ScrollTrigger/Lenis lädt `index.html` erst nach `load` (nur für Effekte beim Scrollen). Keyframes
    nur mit `backwards`, damit danach wieder die normalen Werte und GSAP gelten; nie eine
    CSS-Transition auf transform (Fallstrick 3). Startwert der Deckkraft **0,01, nicht 0**: Chrome
    zählt Elemente mit einer Opacity-Animation ab 0 erst am Ende der Animation als sichtbar (LCP 5 s
    statt 1,5 s). Der Einstieg wartet auf `intro-ready` (Hero-Schriften per `document.fonts.load`
    und `window.__sgeI18nDone` aus `js/i18n.js`, spätestens 1,5 s) – sonst springt der Text beim
    Schriftwechsel oder beim Wechsel Deutsch → Englisch (CLS). `i18n.js` übersetzt deshalb sofort
    beim Ausführen (steht am Ende von `<body>`), nicht erst bei `DOMContentLoaded`. `motion.js` kommt
    nach `load`: Sprungmarken (`index.html#…`) und `ScrollTrigger.refresh()` dort selbst behandeln.
    Lighthouse lokal messen: `@lhci/cli@0.16.1` mit `CHROME_PATH` (Abschnitt 9); die Artefakte der CI
    liegen auf einem Host, den die Cloud-Umgebung nicht erreicht.
46. Seiten ohne erreichbares Firebase (Werbeblocker, Firmen-Netz): `js/auth.js` meldet das per
    `console.warn` und Event `sge:auth-error` (`window.sgeAuthError`), nicht per `console.error`.
    Ladevorgänge mit Zeitgrenze (Community: 8 s) und Knopf „Erneut versuchen“, der die Seite neu lädt
    – ein hängender Modul-Import lässt sich im selben Seitenaufruf nicht wiederholen. Chrome meldet
    blockierte Anfragen selbst als `console.error` („Failed to load resource“); Tests filtern nur das.
47. Content Strategist: „Tag {n}“/„Tag {k}“ zählt den wievielten Stream **dieses Spiels** (nicht des
    Formats), auch über die Wochen. Stimmungen, die zu einem Format nicht passen, stehen in
    `UNFIT_MOODS` (`titles.py`, exportiert als `unfit`); die Genre-Stimmungstitel nennen kein „Ranked“
    (das gibt es nur über `RANKED_MOOD` bei Ranked-Formaten). Clip-Titel (`clip_texts.py`): höchstens
    ein Emoji, am Ende (`finish_title`), nie gleich dem Hook.
48. Setups/Guides und Lighthouse-CLS (Dezember 2026): Seiten, deren Inhalt per JavaScript entsteht,
    zeichnet Chrome bei langsamem Netz zuerst **ohne** Inhalt – der Footer stand dann mitten im Bild und
    wurde weggeschoben (CLS 0,17–0,21; Lighthouse nennt als Ursache fälschlich „Web font loaded“).
    Abhilfe ohne Designänderung: `<main class="main-js">` (`min-height: 100vh` in `css/setups.css`;
    der fertige Inhalt ist überall höher, `test_reserved_height_changes_nothing_visible` prüft das) und
    klassische Seiten-Skripte am Ende von `<body>` sofort rendern lassen, nicht bei `DOMContentLoaded`
    (wartet auf alle Module, auch `auth.js`/Firebase). Neue Seiten mit JS-Inhalt genauso bauen. Ursachen
    findet man im Lighthouse-Trace (`-GA`, Ereignis `LayoutShift` mit `impacted_nodes` und
    Bildschirmfotos), lokal per `PerformanceObserver` erst mit **über 0,5 s** verzögertem Skript – darunter
    wartet Chrome mit dem ersten Zeichnen. Rest: Selten (etwa 1 von 4 Läufen) wird beim ersten Bild noch
    die Ersatzschrift genutzt (≈ 0,02, „gut“ liegt unter 0,1); deshalb laden beide Seiten Space Grotesk 700
    und Inter 400/500 vor.
29. „Konto löschen“ (`js/account-delete.js`) löscht erst alle Daten, dann das Auth-Konto. Neue
    Datenbank-Bereiche unter der eigenen uid dort mit aufnehmen. Nicht löschbar laut Regeln:
    wer DIR folgt (`followers/<uid>/*`, `following/*/<uid>`) und Vorschläge anderer über dich.

---

## 11. Ideenliste (nicht ohne Auftrag bauen)

**Hohe Priorität (vom Nutzer beschlossen, 26.11.2026): direkt nach der Wochenplan-Seite und den
Prüfwerkzeugen umsetzen.**

- **Community-Paket:**
  - ✅ (#46, #47; Zustimmungs-Schalter in #52; Event-Karte im PR „Streamer der Woche als Event“) „Streamer der Woche“ auf der Startseite: nur mit
    Zustimmung im Profil (eigener Schalter plus Twitch-Verknüpfung), keine Glücksspiel-Streamer (Fallstrick 15), von
    Admins ausgewählt. Vollständigkeit des Profils zeigt die Admin-Seite an, schließt aber nicht aus.
  - Abzeichen „Gründungsmitglied“ für Profile aus der Aufbauphase.
  - Vollständiges Profil → Vorrang auf der Clip-Hunter-Beta-Warteliste.
  - Später (wenn der Clip Hunter online und kostenpflichtig ist): einige kostenlose Analysen
    pro Monat für Gründungsmitglieder; Guthaben nur serverseitig.
  - „Streamer mit gleichem Spiel / ähnlicher Zeit finden“.
  - Quest „Profil anlegen“.
  - Keine Geld- oder Sachgeschenke.
- ✅ (PR „Fertige Clips“, 23.12.2026: vier Vorlagen, Facecam aus dem Layout-Baukasten,
  `.srt` zum Weiterbearbeiten; offen: Start/Ende pro Clip nur über `--at …/Länge`)
  **Clip-Stile und Feinschnitt** (nach dem echten Clip-Hunter-Test):
  - 3–4 Hochformat-Vorlagen: Facecam oben/Gameplay unten, unscharfer Hintergrund, Zoom,
    Facecam-Kreis.
  - Facecam-Position automatisch aus dem Layout-Baukasten übernehmen.
  - Start und Ende pro Clip anpassen.
  - Keine Effekte, Musik oder Übergänge – stattdessen ein sauberer Clip plus Untertitel-Datei
    zum Weiterbearbeiten in CapCut.

- **Clip der Woche** (vom Nutzer beschlossen, 30.11.2026; erst **nach der Hosting-Entscheidung**):
  - Bewertung aus der Clip-Hunter-Wertung plus Stimmen der Community.
  - Der Clip wird nur als Link gezeigt (TikTok, YouTube oder Twitch), kein eigenes Hosting.
  - Vorteil für Mitglieder: den Clip Hunter gratis testen.

- ✅ (gebaut in #58; gemessen in #59 am 10.12.2026: allein kaum besser als Zufall, Rang jetzt hinter dem Chat, siehe `agents/docs/clip-hunter.md`) **Clip Hunter Schritt B: Stimme des Streamers (Whisper) als Hauptsignal** (Anlass: Messung
  vom 09.12.2026 – bei kleinen Chats ist der Chat ohne Clip-Signale nur etwa doppelt so gut wie
  Zufall, Lautstärke in Shootern fast wertlos). Ideen: lokal transkribieren (faster-whisper),
  Lachen, Schreie, Ausrufe („no way“, „what“, Flüche) und Sprechtempo/Tonhöhe des Streamers
  bewerten, Stimme vom Spielton trennen; messen mit `evaluate --twitch-video` an denselben
  9 VODs (IDs im PR „Clip Hunter für kleine Streams“), Ziel deutlich über 13 % Momente in den
  Top 15 ohne Clip-Signale.

- ✅ (gebaut und gemessen in #60 am 14.12.2026: kaum besser als Zufall,
  Rang hinter dem Chat) **Test A: Geräusche des Streamers** (Lachen, Schreien, Jubeln per
  AudioSet-Klassifikator statt Whisper).

- ✅ (#62, erweitert im PR „Fertige Clips“) **Kleine Hilfe auf der Website: „Marker setzen“** (Guide-Abschnitt; nur notiert am
  10.12.2026, nicht bauen ohne Auftrag): kurz erklären, wie man während des Streams einen
  Stream-Marker setzt (Stream Manager „Add Stream Marker“, `/marker`), warum das dem Clip Hunter
  am meisten hilft, und „Taste drücken, wenn was passiert“. Quelle: offizielle Twitch-Hilfe.

**Weitere Ideen:**

- Trend Scout auf Basis der Kategorie-Messungen (welche Kategorien wachsen?).
- Import von Twitch-Analytics-Exporten für den Growth Analyst. Braucht eine echte
  Beispieldatei, weil das Format nicht verifiziert ist.
- ✅ (PR „Fertige Clips“, 23.12.2026: `make-clips`, nur synthetisch getestet)
  **TikTok-Untertitel für Clip-Exporte** (vom Nutzer beschlossen; umsetzen erst nach dem
  echten Test des Clip Hunters):
  - Wort-für-Wort-Untertitel per Whisper, lokal und mit Zeitstempel pro Wort.
  - Beim Hochformat-Export mit FFmpeg eingebrannt: große fette Schrift (z. B. Anton aus
    `fonts/`), 2–4 Wörter gleichzeitig, das aktive Wort farbig hervorgehoben.
  - Zusätzlich als Textdatei (z. B. `.srt`/`.ass`), um sie zu korrigieren und mit einem
    Befehl neu zu rendern.
  - Eigene Wortliste (Kanalname, Spielbegriffe) für bessere Erkennung.
