# KI-Agenten der Streaming Growth Engine

Python-Backend für die Agenten, die später als Leistungen in der Plattform landen sollen.
Ehrlicher Stand: **Prototypen, offline und regelbasiert.** Es ist noch kein Sprachmodell aktiv,
es gibt keine Verbindung zur Website und keine öffentliche Bereitstellung.

| Agent | Status | Was er heute kann |
| --- | --- | --- |
| Content Strategist | Prototyp | **Wochenplan für kleine Streamer:** echte Wochentage und Uhrzeiten in den eigenen Zeitfenstern, genretypische Formate für 9 Genres, Titel und Tags nach den Twitch-Grenzen, Vorbereitung und Clip pro Stream. Dazu der **Kategorie-Check auf echten Twitch-Daten** – in welcher Kategorie man mit seinen Zuschauern gesehen wird und zu welchen Zeiten; mit Messungen wählt der Wochenplan die Uhrzeiten danach |
| Growth Analyst | Prototyp | Vergleicht selbst eingegebene Wochenwerte, wählt ein passendes Experiment und wertet es aus, ohne Wachstum zu versprechen |
| Clip Hunter | Prototyp (v4) | Findet Clip-Momente über **Chat-Reaktionen** (Live-Mitschnitt, Emote-Arten, Filter für Subs/Raids/Bots) und **plötzliche Audio-Spitzen**, schneidet sie im Hochformat 9:16 und misst sich an den Clips der Zuschauer. Optional prüft eine **KI-Stufe** (lokal per Ollama, Whisper-Transkript) die besten Kandidaten und schreibt Schnitt, Titel und Hook |
| Trend Scout | geplant | soll auf den Messungen des Kategorie-Checks aufbauen (welche Kategorien wachsen?) |
| Setup Advisor | geplant | heute deckt der Setup-Finder der Website (`setups.html`) das ab; ein eigener Setup Intelligence Agent ist im PR #5 geparkt |

Herkunft: zusammengeführt aus `langemojo-byte/streaming_ai_agents`
(Stand `806476a`, alle Feature-Branches; siehe [Bereinigung](#bereinigung)).

## Lokal starten

Voraussetzung: Python 3.11 oder neuer. Für Videos zusätzlich FFmpeg im `PATH`.

```bash
cd agents
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux:        source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
python -m ruff check streaming_agents tests
python -m uvicorn streaming_agents.api:app --reload --host 127.0.0.1 --port 8000
```

Danach im Browser: <http://127.0.0.1:8000/api/v1/docs> (zum Ausprobieren aller Endpunkte).

**Nur lokal betreiben.** Die API hat noch keine Anmeldung und keine Limits.

## Endpunkte

| Methode | Pfad | Agent | Beispiel |
| --- | --- | --- | --- |
| GET | `/health` | – | |
| GET | `/api/v1/agents` | Übersicht mit Status | |
| POST | `/api/v1/content/strategy` | Content Strategist: Wochenplan | [`content_strategy_request.json`](examples/content_strategy_request.json) |
| POST | `/api/v1/content/category-check` | Content Strategist: gespeicherte Twitch-Messungen auswerten | [docs/category-check.md](docs/category-check.md) |
| POST | `/api/v1/growth/analysis` | Growth Analyst | [`creator_intelligence_v1_request.json`](examples/creator_intelligence_v1_request.json) |
| POST | `/api/v1/growth/strategy` | Growth Analyst | [`creator_intelligence_v2_strategy.json`](examples/creator_intelligence_v2_strategy.json) |
| POST | `/api/v1/growth/review` | Growth Analyst | [`creator_intelligence_v2_review.json`](examples/creator_intelligence_v2_review.json) |
| POST | `/api/v1/clips/chat-moments` | Clip Hunter: Momente aus einem Chat-Mitschnitt | |

### Content Strategist (Wochenplan)

```bash
python -m streaming_agents.content_strategist plan --game "Stardew Valley" \
    --window "Mo 18-22" --window "Mi 18-22" --window "Sa 14-20" \
    --hours 8 --streams 3 --viewers 3 --chatters 1 --html plan.html
# optional: --measurements messungen.jsonl (aus dem Kategorie-Check) für Uhrzeiten nach Publikum
```

Lokal und regelbasiert, ohne Sprachmodell und ohne Kosten. Anleitung:
[docs/content-strategist.md](docs/content-strategist.md), 27 Beispielpläne:
[docs/content-strategist-beispiele.md](docs/content-strategist-beispiele.md).

### Kategorie-Check (echte Twitch-Daten)

```bash
# Braucht TWITCH_CLIENT_ID und TWITCH_CLIENT_SECRET (kostenlose App, siehe Doku)
python -m streaming_agents.category_check measure "Minecraft" "Stardew Valley" --out messungen.jsonl
python -m streaming_agents.category_check watch "Minecraft" "Stardew Valley" --every 60 --hours 168 --out messungen.jsonl
python -m streaming_agents.category_check report messungen.jsonl --viewers 2 --window 16-24 --html bericht.html
```

Zeigt je Kategorie: Live-Kanäle, Publikum, deinen Platz in der Liste und die besten Zeiten.
Gespeichert werden nur Zuschauerzahlen. Anleitung und Lesehilfe:
[docs/category-check.md](docs/category-check.md).

### Community: Twitch-Zahlen verknüpfter Mitglieder

```bash
python -m pip install -e ".[community]"
python -m streaming_agents.community check papaplatte trymacs   # echter Test, nur Ausgabe
python -m streaming_agents.community collect                     # Stichprobe (Workflow alle 15 Min.)
python -m streaming_agents.community weekly                      # Wochenauswertung (montags)
```

Mitglieder verknüpfen ihren Twitch-Kanal im Profil; ein GitHub-Workflow sammelt öffentliche
Zahlen (live, Zuschauer, Kategorie, VODs) und schreibt Wochenzahlen nach Firebase. Keine
Follower-Zahlen (laut Twitch-Doku nur mit Nutzer-Token). Doku: [docs/community.md](docs/community.md).

### Clip Hunter (Hybrid: Markierungen, Chat und Audio)

Strategie „Hybrid“: **Menschen markieren, der Clip Hunter erledigt den Rest.** Zuerst kommen
deine Stream-Marker (`/marker` oder „Add Stream Marker“ während des Streams), dann
Zuschauer-Clips, dann Markierungen im Chat (`!mark`, `!clip`, „clip it“, Clip-Links), dann
die Stimme des Streamers (Lachen, Ausrufe, Whisper lokal, mit `--voice`) und optional
Geräusche (Lachen, Schreien, Jubeln per AudioSet-Klassifikator, mit `--sounds`); Chat-
Reaktionen und Lautstärke sind nur noch schwache Zusatzsignale. Stimme und Geräusche waren an
kleinen Kanälen allein kaum besser als Zufall (Messungen in `docs/clip-hunter.md`).

```bash
# 1. Während des Streams: Chat mitschneiden (anonym, nur lesen, Strg+C beendet)
python -m streaming_agents.clip_hunter record-chat meinkanal --out chat.jsonl

# 2. Nach dem Stream: VOD + Chat auswerten, Bericht und Hochformat-Clips erzeugen
python -m streaming_agents.clip_hunter analyze --video vod.mp4 --chat chat.jsonl \
    --vod-start 2026-11-14T18:00:05+01:00 --report bericht.html --export-dir clips --vertical

# Alternativ: Chat eines alten VODs aus TwitchDownloader (JSON) direkt verwenden
python -m streaming_agents.clip_hunter analyze --video vod.m4a --chat vod_chat.json

# Messen: Treffer mit den Zuschauer-Clips des VODs (±30 s, mit Zufallsvergleich)
python -m streaming_agents.clip_hunter evaluate --twitch-video 2345678901 --chat vod_chat.json

# Eigene Stream-Marker nutzen: einmal anmelden (Device Code, öffentliche Twitch-App nötig)
python -m streaming_agents.clip_hunter twitch-login --save
# Stimme des Streamers dazunehmen (lokal mit Whisper, Extra .[whisper])
python -m streaming_agents.clip_hunter analyze --video vod.m4a --chat vod_chat.json --voice
# Geräusche des Streamers dazunehmen (lokal, etwa 1–2 min pro VOD-Stunde, Extra .[sounds])
python -m streaming_agents.clip_hunter analyze --video vod.m4a --chat vod_chat.json --sounds
# Alle markierten Stellen direkt als Clips schneiden (auch Hochformat)
python -m streaming_agents.clip_hunter cut-marks --video vod.mp4 --chat vod_chat.json \
    --twitch-video 2345678901 --out-dir clips --vertical# Fertige Clips: Hochformat mit Untertiteln, Titel, Hook und Hashtags (Datei von marker.html)
python -m streaming_agents.clip_hunter make-clips --video vod.mp4 \
    --marks-file sge-marker-2026-12-23.json --out-dir clips --hook-overlay
```

An 100 echten Twitch-Streams gemessen enthalten etwa **zwei von drei** vorgeschlagenen
Clips ein von Menschen markiertes Highlight (nur Chat; Zufall: 17 %). Bei **kleinen** Chats
(1–5 Chatter pro Minute) ist der Chat ohne Clip-Signale nur etwa doppelt so gut wie Zufall;
mit „clip it“, `!clip` und geposteten Clip-Links fand er 41 von 76 Zuschauer-Clip-Momenten
in den Top 15 (Messung vom 09.12.2026 in der Doku).
Schritt-für-Schritt-Anleitung, Messung, Kalibrierung und Abgleich mit Zuschauer-Clips:
[docs/clip-hunter.md](docs/clip-hunter.md). Nur für eigene Aufnahmen; die Kandidaten
sind Stellen zum Ansehen, keine Vorhersage, ob ein Clip gut ankommt.

Optional mit KI-Stufe (Standard: lokales Ollama-Modell, kostenlos; Transkript per Whisper):
`... analyze ... --ai --transcribe`. Einrichtung: [docs/clip-hunter.md → KI-Stufe](docs/clip-hunter.md#ki-stufe-optional).

### Optional: Sprachmodell (aus, kostet Geld)

`streaming_agents/llm/` enthält eine austauschbare Modell-Schnittstelle mit einem
OpenAI-Adapter. Er wird nur über die Kommandozeile und nur mit `--live` aufgerufen:

```bash
python -m pip install -e ".[llm,dev]"
# OPENAI_API_KEY, SGE_LLM_MODEL und Preisangaben lokal setzen (siehe .env.example)
python -m streaming_agents.llm.cli --live --platform Twitch --category Minecraft --audience Anfänger
```

Ohne `--live` wird keine Anfrage gesendet. Schlüssel niemals committen.
Die automatischen Tests rufen kein echtes Modell auf.

## Bereinigung

Im alten Repository lagen 13 Feature-Branches, die alle aufeinander aufbauten, und
`main` enthielt davon nichts. Übernommen wurde der vollständige Stand, danach:

- **Entfernt (überholt):** V1-Content-Plan mit drei festen Vorlagen, eigener V2-Endpunkt
  des Content Strategist, V1-Upload-Endpunkt des Clip Hunter.
  Die V2-Logik blieb zunächst intern, weil V3 darauf aufbaut.
- **Entfernt (kein Produktnutzen):** Referenz-Benchmark mit Streamer-Liste, Quellen-Audit,
  Open-Media-Rechteprüfung, lokales Video-Pilot-Gate samt Daten und Tests.
  Bei Bedarf sind sie im alten Repository nachlesbar.
- **Vereinheitlicht:** alle Endpunkte unter `/api/v1/<bereich>/...` statt
  `/v1/demo`, `/v2/demo`, `/v3/demo`.
- **Dokumentation:** [Architektur](docs/architecture.md) und
  [Entwicklungsnotizen](docs/entwicklung/README.md) der einzelnen Versionen.

Zweiter Schritt (November 2026, nach der
[Bestandsaufnahme](docs/bestandsaufnahme-2026-11.md)): Die älteren Clip-Werkzeuge
(Audio-Scanner v1 mit eigener Kommandozeile, Upload-Scan v2, verblindete Prüfliste,
Treffer-Auswertung gegen Markierungen) und der Content-Strategist-Empfehler v2 wurden
entfernt. Der Clip Hunter v4 deckt die Clip-Suche ab und misst sich selbst an
Zuschauer-Clips und am LIGHTOR-Datensatz.

Dritter Schritt (November 2026): Der Content Strategist v3 mit Formatkatalog und der separate
Wochenplaner (Endpunkt `/content/weekly-plan`) sind im neuen Paket
`streaming_agents/content_strategist/` aufgegangen (Variante A der Bestandsaufnahme).
Der alte Code ist in der Git-Historie nachlesbar.
