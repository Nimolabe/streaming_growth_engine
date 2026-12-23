# Clip Hunter v4 – Hybrid: Markierungen, Chat und Audio

Der Clip Hunter findet in einem Stream die Stellen, die sich als Clip für TikTok,
YouTube Shorts oder Reels lohnen könnten. Er arbeitet **komplett lokal und kostenlos**.
Optional prüft eine [KI-Stufe](#ki-stufe-optional) die besten Kandidaten, legt den Schnitt
fest und schreibt Titel und Hook – standardmäßig ebenfalls lokal und kostenlos.

## Strategie „Hybrid“: Menschen markieren, der Clip Hunter erledigt den Rest

Die Messung an kleinen Streams (Dezember 2026, siehe unten) war eindeutig: Bei 1–5 Chattern
pro Minute findet weder die Chat-Menge noch die Lautstärke verlässlich gute Stellen. Von 21
vorgeschlagenen Stellen war keine gut. Verlässlich waren nur Stellen, die **Menschen markiert**
haben. Darum gilt seit Dezember 2026 (Standard, abschaltbar mit `--no-marks`):

| Rang | Quelle | Woher | Anmeldung nötig? | Schnitt |
| --- | --- | --- | --- | --- |
| 1 | **Stream-Marker** („von dir markiert“) | Twitch: Get Stream Markers | ja, als Streamer (einmal `twitch-login --save`) | 45 s davor bis 10 s danach; mit Beschreibung „SGE <Sekunden>“ von `marker.html` die gewählte Länge (30–300 s) davor |
| 2 | **Zuschauer-Clips** („von Zuschauern geclippt“) | Twitch: Get Clips mit `vod_offset` | nein (App-Zugang `TWITCH_CLIENT_ID`/`-SECRET`) | Zeitraum der Clips |
| 3 | **Markierungen im Chat** („im Chat markiert“) | Chat-Mitschnitt oder TwitchDownloader-Datei: `!mark`, `!marker`, `!highlight`, `!clip`, „clip it/clip that“, Clip-Links *dieses* Kanals | nein | 45 s davor bis 10 s danach |
| 4 | **Stimme des Streamers** („deine Stimme“) | Lachen, Ausrufe, Flüche, Wiederholungen, schnelles/lautes Sprechen im eigenen Ton (Whisper, lokal) – siehe [Stimme des Streamers](#stimme-des-streamers-strategie-hybrid-teil-2). Nur **vom Chat bestätigt** auf diesem Rang, sonst hinter den Chat-Reaktionen | nein | 20 s davor bis 10 s danach |
| 4 | **Geräusche des Streamers** („Geräusche“, optional) | Lachen, Schreien/Rufen, Jubeln, Keuchen im eigenen Ton (Klassifikator für Audio-Events, lokal) – siehe [Geräusche des Streamers](#geräusche-des-streamers-test-a-14122026). Wie die Stimme nur **vom Chat bestätigt** auf diesem Rang, sonst hinter den Chat-Reaktionen | nein | 20 s davor bis 10 s danach |
| 5 | Chat-Reaktionen und Lautstärke | wie bisher, siehe [Wie er entscheidet](#wie-er-entscheidet) | – | wie bisher |

- **Rangfolge:** Markierte Stellen kommen immer zuerst – ein Stream-Marker hat mindestens 90
  Punkte, ein Zuschauer-Clip 80–89, eine Markierung im Chat 45–79. Danach folgen die
  automatisch gefundenen Stellen; sobald es Markierungen gibt, zählen sie nur noch halb.
- **Markier-Befehle im Chat:** Vom Streamer oder von Mods zählen sie stark. Ein einzelner
  Zuschauer zählt schwach, ab 2 verschiedenen Zuschauern stärker. Bot-Befehle zählen nicht,
  Clip-Links des Clip-Bots schon (sie zeigen, dass gerade jemand geclippt hat).
- **Zusammenfassen:** Markierungen, die höchstens 20 s auseinanderliegen oder deren Fenster
  sich zur Hälfte überdecken, sind ein Moment. Der Schnitt folgt der stärksten Quelle; andere
  Quellen dürfen ihn verlängern, solange der Clip höchstens 90 s lang wird (`mark_max_seconds`).
  Ausnahme: Stream-Marker mit gewählter Clip-Länge („SGE <Sekunden>“, siehe unten) – dort gilt
  die gewählte Länge plus `mark_after`, andere Quellen verlängern nicht. Mehrere Quellen
  am selben Moment heben die Wertung.
- **Schnittfenster:** Ein Marker wird meist *nach* dem Moment gesetzt. Darum reicht das
  Fenster 45 s zurück und 10 s nach vorn (`--mark-before`, `--mark-after`). Mit Ton werden
  Start und Ende um bis zu 3 s in die leiseste Stelle verschoben (Sprechpause), damit ein Clip
  nicht mitten im Satz beginnt.
- **Chat und Lautstärke** bestätigen eine Markierung („Chat-Reaktion“, „Audio-Spitze“) oder
  ergänzen die Liste, wenn niemand markiert hat.
- **Ohne Anmeldung** werden die Stream-Marker freundlich übersprungen; Ausgabe und Bericht
  nennen jede übersprungene Quelle mit Grund.

### Anleitung für Streamer: Marker während des Streams setzen

Laut offizieller Twitch-Hilfe („Creating Highlights and Stream Markers“, geprüft am
10.12.2026) gibt es zwei Wege. Beide funktionieren für dich und deine **Editoren**
(Moderatoren nur, wenn sie zusätzlich Editor sind):

1. **Stream Manager:** Im Dashboard unter *Stream Manager* die Schnellaktion
   **„Add Stream Marker“** klicken. Fehlt sie, im Bereich *Quick Actions* auf **+** klicken
   und unter *Manage Your Stream* „Add Stream Marker“ hinzufügen.
2. **Chat-Befehl:** `/marker` in den Chat schreiben, optional mit Beschreibung, z. B.
   `/marker ace in runde 12`.

Voraussetzungen laut Twitch-API-Doku (Create Stream Marker): Der Stream muss **live** sein,
**VODs („Vergangene Übertragungen speichern“) müssen eingeschaltet** sein, keine Wiederholung
und keine Premiere; in den ersten Sekunden eines Streams geht es noch nicht. Die Beschreibung
hat höchstens 140 Zeichen. Danach stehen die Marker in der Zeitleiste des Highlighters.

**Empfehlung:** Mach es dir so einfach wie möglich – *Taste drücken, wenn was passiert*.
Lege die Schnellaktion „Add Stream Marker“ gut sichtbar in den Stream Manager oder halte den
Chat mit `/marker` offen, und markiere sofort nach einem guten Moment. Eine Beschreibung ist
nicht nötig; der Clip Hunter schneidet ohnehin 45 s zurück. Lieber einmal zu viel markieren:
Schlechte Stellen sortierst du beim Ansehen in Sekunden aus, eine nicht markierte gute Stelle
findet niemand mehr. Ob ein Stream Deck oder ein anderes Werkzeug Marker per Taste setzen
kann, hängt vom Werkzeug ab (nicht von Twitch dokumentiert, nicht geprüft).

3. **Tastenkürzel in OBS über unsere Website** (`marker.html`, seit Dezember 2026): Die Seite
   wird einmal mit Twitch (Scope `channel:manage:broadcast`, Implicit Grant) und mit OBS
   (obs-websocket v5, in OBS ab 28 eingebaut, Port 4455) verbunden. Das in OBS eingebaute
   Tastenkürzel **„Screenshot von Ausgabe erstellen“** (engl. „Screenshot Output“) löst das
   obs-websocket-Ereignis `ScreenshotSaved` aus (ab obs-websocket 5.1.0, also OBS 29); die Seite
   setzt dann per „Create Stream Marker“ einen Marker mit der Beschreibung **„SGE <Sekunden>“**,
   z. B. „SGE 90“ (gewählte Clip-Länge, siehe unten; ältere Marker: nur „SGE“). OBS-
   Tastenkürzel gelten global, also auch mit dem Spiel im Vordergrund. Ein Stream Deck kann
   einfach dasselbe Tastenkürzel drücken. Nebenwirkung: OBS speichert pro Druck ein Bild im
   Aufnahme-Ordner. Warum kein OBS-Lua-Skript: Ein Skript kann über obs-websocket kein eigenes
   Ereignis an Webseiten schicken (`CustomEvent` entsteht nur durch `BroadcastCustomEvent` eines
   WebSocket-Clients, Vendor-Ereignisse brauchen die C-Schnittstelle) – es müsste selbst wieder
   einen Screenshot auslösen oder die Szene verändern.

**Clip-Länge von der Website („SGE <Sekunden>“, seit Dezember 2026):** Auf `marker.html`
wählt der Streamer, wie viel *vor* dem Tastendruck in den Clip soll: 30 s, 1 min, 1:30, 2 min
oder 5 min (Standard 1 min; gespeichert nur im Browser unter `sge-marker-length`). Die Wahl
gilt für jeden folgenden Marker und steht in der Marker-Beschreibung als Zahl in Sekunden
(„SGE 30“, „SGE 60“, „SGE 90“, „SGE 120“, „SGE 300“; Twitch erlaubt höchstens 140 Zeichen).

- `website_clip_seconds()` in `markers.py` liest genau „SGE“, ein Leerzeichen und einen der
  Werte 30/60/90/120/300 (Leerzeichen am Rand egal). Alles andere – „SGE“ ohne Zahl (ältere
  Marker), „SGE 45“, „sge 90“, „SGE 090“, eigene Beschreibungen wie „Clutch“ – nutzt das
  Standardfenster (45 s zurück, 10 s vor). Die Liste steht zweimal: `WEBSITE_CLIP_SECONDS` in
  `markers.py` und `CLIP_LENGTHS` in `js/marker-core.js`.
- **Fenster:** gewählte Sekunden vor dem Marker bis `mark_after_seconds` danach (Standard
  10 s), am Anfang des VODs ab 0, am Ende höchstens bis zum Ende des VODs.
- **Zusammenfassen:** Ob zwei Markierungen derselbe Moment sind, entscheidet weiterhin das
  *Standardfenster* – sonst würde ein 5-Minuten-Clip alle Markierungen der letzten 5 Minuten
  verschlucken. Für den Schnitt gilt aber die gewählte Länge: Die bisherige Höchstlänge
  `mark_max_seconds` (90 s) würde einen 2- oder 5-Minuten-Clip abschneiden. Darum ist die
  Höchstlänge für solche Marker die gewählte Länge plus `mark_after` (mehrere Drücke desselben
  Moments bis zu `mark_merge_seconds` mehr, nie über 300 s + `mark_after`). Andere Quellen
  (Chat, Zuschauer-Clips) verlängern einen Clip mit gewählter Länge nicht – der Streamer hat
  die Länge bewusst gewählt.
- **KI-Stufe:** Die gewählte Länge gewinnt gegen den KI-Schnitt (der höchstens
  `max_clip_seconds` lang ist); der Bericht zeigt den KI-Vorschlag trotzdem an.
- **Anzeige:** `markers` zeigt „(Clip-Länge 1:30 min)“, `analyze`/`cut-marks` eine Spalte
  „Länge“ und „gewählt 1:30 min“, der Bericht „Länge: 1:40 min (gewählt: 1:30 min)“ und die
  Begründung „Schnitt: gewählte Clip-Länge (1:30 min) vor bis 10 s nach dem Marker“.
- Sonst sind SGE-Marker ganz normale Stream-Marker (Quelle `streamer_marker`, gleicher Rang).
  Zum Lesen braucht der Clip Hunter weiterhin seine eigene Anmeldung (`twitch-login`, unten);
  das Token der Website bleibt im Browser.

Hinweis: `/marker` ist ein Befehl an Twitch, keine Chat-Nachricht – er steht nicht im
Chat-Mitschnitt. Diese Marker liest der Clip Hunter nur über die Anmeldung (unten). `!mark`
oder `!highlight` von einem Chat-Bot dagegen stehen im Mitschnitt und zählen ohne Anmeldung.

### Eigene Stream-Marker abrufen (Anmeldung)

Twitch gibt Stream-Marker nur mit einem **Nutzer-Token** des Streamers heraus (Scope
`user:read:broadcast`; nur der Streamer selbst oder seine Editoren). Der Clip Hunter meldet
sich dafür mit dem **Device Code Flow** an – wie beim Fernseher: Code im Browser bestätigen,
kein Passwort im Programm, kein Client-Secret.

Einmalig: In der [Twitch-Entwicklerkonsole](https://dev.twitch.tv/console) eine App vom Typ
**„Öffentlich“ (Public)** anlegen (Pflicht für den Device Code Flow ohne Secret) und ihre
Client-ID als `SGE_TWITCH_DEVICE_CLIENT_ID` setzen. Ohne diese Variable wird
`TWITCH_CLIENT_ID` versucht – das klappt nur, wenn diese App ebenfalls öffentlich ist.

```bash
python -m streaming_agents.clip_hunter twitch-login --save   # Code im Browser bestätigen
python -m streaming_agents.clip_hunter markers --twitch-video 2345678901
python -m streaming_agents.clip_hunter analyze --video vod.mp4 --chat chat.json \
    --twitch-video 2345678901 --report bericht.html
python -m streaming_agents.clip_hunter twitch-logout
```

- Ohne `--save` gilt die Anmeldung nur für diesen Aufruf (`--login` bei `analyze`, `evaluate`,
  `markers`, `cut-marks`); danach wird das Token widerrufen.
- Mit `--save` wird **nur das Erneuerungs-Token** gespeichert, in
  `~/.config/streaming-growth-engine/twitch-login.json` (Windows: `%APPDATA%\…`), nur für dich
  lesbar, nie im Projektordner (anderer Ort: `SGE_TWITCH_LOGIN_FILE`). Twitch erlaubt jedes
  Erneuerungs-Token nur einmal; der Clip Hunter speichert das neue sofort. Nach 30 Tagen ohne
  Nutzung läuft es ab.
- Tokens werden nie ausgegeben oder geloggt. Ganz trennen: `twitch-logout` und auf twitch.tv
  unter *Einstellungen → Verbindungen* die App entfernen.

### Alle Markierungen direkt schneiden

```bash
python -m streaming_agents.clip_hunter cut-marks --video vod.mp4 --chat chat.json \
    --twitch-video 2345678901 --out-dir clips --vertical --report clips/bericht.html
```

Schneidet nur die markierten Stellen (alle Quellen, höchstens 100) als MP4, mit `--vertical`
im Hochformat 9:16. Der Dateiname nennt die Herkunft (`clip_01_marker_…`,
`clip_02_zuschauerclip_…`, `clip_03_chatmarke_…`). Vorhandene Dateien werden nie überschrieben.

## Fertige Clips

Ein Befehl macht aus VOD-Video und Markierungen **fertige Clips** für TikTok, YouTube Shorts und
Reels: Hochformat 1080 × 1920, Untertitel im TikTok-Stil (das gesprochene Wort farbig), dazu
Titel, Hook und Hashtags zum Kopieren. Es bleibt bei „Hybrid“: Menschen markieren, der Clip
Hunter erledigt den Rest. **Ohne Markierungen gibt es keine Clips** – geratene Stellen werden
nie als „fertige Clips“ ausgegeben (dafür gibt es `analyze`).

```bash
python -m streaming_agents.clip_hunter make-clips --video vod.mp4 \
    --marks-file sge-marker-2026-12-23.json --out-dir clips --game CS2 --hook-overlay
```

### Schritt für Schritt unter Windows

Läuft komplett auf deinem Rechner, kostenlos; nichts wird hochgeladen.

1. **Einmal einrichten** (PowerShell):
   - Python 3.11 oder neuer: `winget install Python.Python.3.12`
   - FFmpeg mit libass: `winget install Gyan.FFmpeg`, danach ein neues Fenster öffnen.
     Prüfen: `ffmpeg -hide_banner -filters | findstr " ass "` muss eine Zeile zeigen.
   - Im Ordner `agents` dieses Repos: `py -m pip install -e ".[whisper]"`
     (faster-whisper für die Untertitel; das Modell lädt beim ersten Mal, „small“ etwa 0,5 GB).
2. **Während des Streams markieren**: auf [marker.html](https://nimolabe.github.io/streaming_growth_engine/marker.html)
   Twitch und OBS verbinden, Clip-Länge wählen, im Spiel das OBS-Tastenkürzel drücken.
3. **Nach dem Stream**: auf derselben Seite unter „Heute gesetzt“ auf **„Als Datei speichern“**
   klicken. Im Download-Ordner liegt jetzt `sge-marker-JJJJ-MM-TT.json` (Stellen, Clip-Längen,
   Uhrzeiten, Spiel, Kanalname – kein Token).
4. **VOD herunterladen**: in der App **TwitchDownloader** den Reiter „VOD Download“ öffnen, den
   Link des VODs einfügen, Qualität **720p** (oder 720p60) wählen und herunterladen, z. B. nach
   `Videos\vod.mp4`. 720p reicht für Hochformat und rechnet deutlich schneller als 1080p.
5. **Clips machen** (eine Zeile, im Ordner `agents`):

   ```powershell
   py -m streaming_agents.clip_hunter make-clips --video "$HOME\Videos\vod.mp4" --marks-file "$HOME\Downloads\sge-marker-2026-12-23.json" --out-dir "$HOME\Videos\clips" --hook-overlay
   ```

   Mit Facecam: `--template facecam-oben --layout-url "<Link aus dem Layout-Baukasten>"`.
   Mehrere Streams an einem Tag stehen in derselben Datei: dann `--stream 1` oder `--stream 2`.
6. **Ansehen**: `Videos\clips\bericht.html` im Browser öffnen – Vorschau, Länge, Herkunft,
   Titel/Hook/Hashtags mit Kopier-Knopf, Rechenzeit pro Clip.
7. **Untertitel korrigieren**: `clip_01_marker.srt` im Editor öffnen, Wörter verbessern
   (Zeiten nicht ändern müssen), speichern, dann neu rendern:

   ```powershell
   py -m streaming_agents.clip_hunter make-clips --rerender clip_01 --out-dir "$HOME\Videos\clips"
   ```

   Geänderte `.srt` → neue `.ass` (Wortzeiten werden gleichmäßig auf die Einblendung verteilt).
   Wer die Farbe oder einzelne Zeiten genauer will, ändert direkt die `.ass`; sie gilt dann so.
   Mit `--template zoom` beim Neu-Rendern lässt sich auch die Vorlage wechseln.

Ehrlich: Unter Windows ist das **nicht getestet** (gebaut und geprüft unter Linux, siehe
„Grenzen“ unten). Pfade mit Leerzeichen und Laufwerksbuchstaben stehen nie im Filtergraph von
FFmpeg – gerendert wird in einem Arbeitsordner, in dem nur `sub.ass` und `fonts` liegen.

### Woher die Markierungen kommen

Alle Wege zählen, mit derselben Rangfolge wie beim Hybrid (eigene Marker zuerst):

| Weg | Option | Anmeldung |
| --- | --- | --- |
| Datei von marker.html („Als Datei speichern“) | `--marks-file datei.json [--stream N]` | nein |
| Von Hand | `--at 0:03:12` oder `--at 0:03:12/90` (mehrfach möglich) | nein |
| Eigene Stream-Marker bei Twitch | `--twitch-video ID [--login]` | ja (Device Code) |
| Chat-Markierungen (`!mark`, „clip it“, Clip-Links) | `--chat chat.json` | nein |
| Zuschauer-Clips | mit `--twitch-video` (aus mit `--no-viewer-clips`) | App-Zugang |

`--at` funktioniert wie ein Marker: Die Zeit ist der Moment des Markierens, der Clip endet kurz
danach (`--mark-after`, Standard 10 s). `/90` heißt: 90 Sekunden davor mitnehmen.
Die Clip-Länge aus der Datei („SGE 90“) gilt genauso. Clips heißen `clip_01_marker`,
`clip_02_hand`, `clip_03_zuschauerclip`, `clip_04_chatmarke`.

### Vorlagen

| Vorlage | Bild | Facecam nötig |
| --- | --- | --- |
| `unscharf` (Standard) | Gameplay mittig in voller Breite, darüber/darunter dieselbe Szene vergrößert und unscharf | nein |
| `zoom` | Ausschnitt aus der Bildmitte, füllt das Hochformat | nein |
| `facecam-oben` | Facecam oben (640 px, ein Drittel), Gameplay darunter (zwei Drittel), beides zugeschnitten | ja |
| `facecam-kreis` | Gameplay füllt das Bild, Facecam als Kreis mit weißem Rand oben links | ja |

Die Facecam kommt aus dem **Layout-Baukasten** (`--layout-url`, ein Teilen- oder Overlay-Link
oder nur `cam=tr&cs=m`; Geometrie wie `camRect()` in `js/layout-core.js`, auf die Videogröße
umgerechnet, ein Paritätstest prüft beide) oder **von Hand** (`--facecam x,y,Breite,Höhe` in
Pixeln des Videos). Ohne Facecam lehnt `make-clips` die Facecam-Vorlagen freundlich ab und
empfiehlt `unscharf`. Ausgabe: H.264 + AAC, `-preset veryfast`, 30 oder 60 fps wie die Quelle,
Lautheit auf −14 LUFS normalisiert (`loudnorm`, Spitze −1,5 dBTP).

### Untertitel

- Wortzeiten mit faster-whisper, **nur für die Clip-Abschnitte** (nicht das ganze VOD).
  Modell `--whisper-model` (Standard `small`), Sprache `--voice-language auto|de|en`.
- Eigene Wortliste `--words woerter.txt` (eine Zeile oder Komma pro Begriff: Kanalname,
  Spielbegriffe). faster-whisper ab 1.0.2 bekommt sie als `hotwords` (geprüft: 1.2.1 kennt
  `hotwords` und `initial_prompt`), ältere Versionen als `initial_prompt`.
- 2–4 Wörter gleichzeitig, Schrift **Anton** aus `fonts/anton` (SIL Open Font License 1.1,
  unverändert, Lizenz in `fonts/anton/OFL.txt`) per `fontsdir`, weiß mit dunklem Rand, das
  gesprochene Wort farbig (`--highlight gelb|grün|pink|cyan|orange|rot|lila|#RRGGBB`,
  Standard gelb).
- **Sichere Fläche** (Konstanten in `subtitles.py`): Unterkante der Untertitel bei y = 1280
  (unten liegen Beschreibung, Musikzeile und Shorts-Titel), rechts 190 px Abstand (Like-/
  Kommentar-Knöpfe), links 90 px, oben ab 260 px (Reiter der Apps). Das sind Erfahrungswerte,
  keine offizielle Pixelangabe der Plattformen.
- Von Whisper in Stille erfundene Sätze („Thanks for watching“, „Untertitel im Auftrag …“)
  und Abschnitte mit hoher Wahrscheinlichkeit für „keine Sprache“ werden verworfen
  (`is_hallucination()` in `voice.py`). Keine Sprache im Clip → keine Untertitel, mit Hinweis.
- Ist faster-whisper nicht installiert, entstehen die Clips ohne Untertitel, mit Hinweis.
  Ohne Untertitel absichtlich: `--no-subtitles`. Fertiges Transkript: `--transcript t.json`.
- Neben jedem Clip liegen `.ass` (zum Einbrennen) und `.srt` (zum Korrigieren oder für CapCut).

### Titel, Hook und Hashtags

Pro Clip `clip_XX_….txt` und gesammelt im Bericht. Ohne KI nach Regeln:

- **Hook** (höchstens 60 Zeichen): die auffälligste Aussage im Clip (Ausrufe wie „no way“,
  „oh mein Gott“, Ausrufezeichen, Lachen; nah am Marker bevorzugt). Ohne Sprache die eigene
  Marker-Beschreibung, sonst ein allgemeiner Vorschlag (mit Hinweis).
- **3 Titel** (höchstens 100 Zeichen), mit Spiel/Kategorie aus `--game` oder der Marker-Datei
  (Get Streams liefert sie während des Streams; Get Videos kennt keine Kategorie).
  Kurzformen über die Aliasse des Kategorie-Checks: `--game CS2` → „Counter-Strike“,
  Hashtags `#counterstrike #cs2`.
- **5–8 Hashtags**: Spiel, `#twitch #streamer #gaming`, Sprache (`#deutsch`/`#english`),
  dann `#clips #highlights #fyp`.
- **Glücksspiel wird nie unterstützt**: Eine Glücksspiel-Kategorie bricht freundlich ab,
  Glücksspiel-Begriffe kommen in keinen Titel, Hook oder Hashtag (auch nicht von der KI).
- `--ai`: dieselbe KI-Stufe wie bei `analyze` (`SGE_CLIP_AI_*`, Standard Ollama lokal) schlägt
  Titel, Hook, Beschreibung und Hashtags vor; Antworten werden geprüft und gekürzt, Lücken
  füllen die Regeln. Ist der Server weg, laufen die Regeln weiter.
- `--hook-overlay`: Hook in den ersten 2,6 Sekunden oben einblenden (nie über der Facecam).

### Ausgabe pro Clip

`clip_XX_<herkunft>.mp4` (fertig), `.ass`, `.srt`, `.txt`, `.jpg` (Vorschaubild kurz vor dem
Marker) und `.json` (Einstellungen für `--rerender`), dazu `bericht.html` (Deutsch/Englisch
umschaltbar). Die Rechenzeit pro Clip wird ausgegeben. Vorhandene Dateien werden nur mit
`--overwrite` ersetzt. Clips über 3 Minuten bekommen den Hinweis „zu lang für YouTube Shorts“.

**Datenschutz:** `.ass`, `.srt` und `.txt` enthalten gesprochene Sätze – nur eigene Streams
verarbeiten und diese Dateien nicht ins Repo legen.

**Gemessen (synthetisch, 23.12.2026, Linux, 4 Kerne, ohne GPU):** ein 24-s-Clip aus einem
720p60-Testvideo rendert in etwa 10–14 s (`facecam-kreis` etwa 12 s), Whisper `tiny` für die
Abschnitte dazu wenige Sekunden. Ein echtes VOD und Whisper `small` sind langsamer – die
Ausgabe zeigt die Zeit pro Clip.

### Messung: Zuschauer-Clips sind Quelle *und* Messlatte

`evaluate` zeigt die Treffer jetzt auch **nach Herkunft**. Vorsicht beim Lesen:

- Zuschauer-Clips sind die Messlatte. Als Quelle treffen sie sich selbst – das ist keine
  Leistung. Darum nutzt `evaluate` sie **nicht** als Markierung (nur mit
  `--marks-from-viewer-clips`, dann mit Warnung „zirkulär“). Auch `analyze --compare` nutzt
  sie dann nicht als Markierung.
- Gepostete Clip-Links im Chat sind oft genau diese Zuschauer-Clips (teilweise zirkulär).
  Ehrlicher Vergleich: `--without-clip-signals` (dann zählen nur `!mark`/`!highlight`).
- Stream-Marker fremder Kanäle lassen sich nicht abrufen (nur mit Token des Streamers).

## Wie er entscheidet

| Signal | Was gemessen wird | Wofür es gut ist |
| --- | --- | --- |
| **Chat (aktiv, ab 10 Chattern/Min.)** | Wie viele *verschiedene* Chatter in wenigen Sekunden schreiben, verglichen mit dem normalen Tempo der letzten 2 Minuten. Dazu kommt die Art der Reaktion: lustig (KEKW, LUL, „hahaha“), Hype (Pog, W, „LETS GO“), Schock (WHAT, „??“), Fail (L, Sadge, F) oder Spannung (monkaS) | *Dass* etwas passiert ist und *was* |
| **Chat (klein, unter 10 Chattern/Min.)** | *Wie* deutlich reagiert wird statt wie viele: Jeder Chatter zählt pro 20 s einmal mit seiner stärksten Nachricht (Reaktion 1, heftige Reaktion wie „LMFAOOOO“, „LUL LUL LUL“ bis 2, „clip it“ 3), jeder weitere reagierende Chatter gibt einen Bonus. Abgezogen wird der Normalwert des Streams. Kanal-Emotes wie `kanalHAHA` oder `kanalLUL` zählen wie die bekannten Emotes | Echte Reaktionen in Chats mit 1–5 Chattern pro Minute |
| **Clip-Signale** (seit „Hybrid“ als [Markierung im Chat](#strategie-hybrid-menschen-markieren-der-clip-hunter-erledigt-den-rest), mit `--no-marks` wie früher als Bonus) | „clip it“, „clip that“, `!clip`, und Clip-Links *dieses* Kanals im Chat (z. B. „Clip Created: …/clip/…“ vom Clip-Bot). Ein Link liegt 15 s (Bot) bzw. etwa 45 s (Zuschauer kopiert den Link) hinter dem Moment | Starkes Zeichen in jeder Chat-Größe: Jemand hält die Stelle selbst für clipwürdig |
| **Audio** | Plötzlicher Anstieg der Lautstärke gegenüber den Sekunden davor, also nicht einfach die lautesten Stellen. Pro VOD höchstens 12 Spitzen pro Stunde (die stärksten) | Den *genauen Zeitpunkt* |

Aussortiert oder abgewertet werden:

- Nachrichten von Bots und Befehle mit `!`, etwa Gewinnspiele
- Nachrichten des Streamers selbst
- ein einzelner Nutzer, der spammt (er zählt nur einmal)
- Chat-Wellen, die nur auf Subs, Geschenk-Subs, Bits oder Raids reagieren. Momente kurz nach
  einem solchen Alarm (Raid 120 s, Geschenk-Abos 60 s, Abo/Bits 30 s) zählen nur noch ein
  Drittel, auch Emote-Spam danach
- Wiederholungen beim Raid („KANAL RAID 💜“)
- typische Fehlalarme: Begrüßungen und Abschiede („hi“, „yoooo“, „moin“, „@name“),
  Niesen („bless“, „Gesundheit“), Technik („we can hear you now“, „you're muted“, „lagging“),
  Dank für Abos/Raids („thanks for the gift sub“, „W raid“) und Bot-Antworten
  („… followed kanal on …“)
- die ersten 5 Minuten eines ganzen Streams (Begrüßungsrunde, Technik). Clip-Signale zählen
  dort trotzdem; bei kurzen Aufnahmen (unter 20 Minuten) bleibt der Anfang drin

So werden Chat und Audio zusammengeführt:

| Fall | Bewertung |
| --- | --- |
| Chat-Ausschlag **und** Audio-Spitze kurz davor | hoch. Der Zeitpunkt kommt vom Audio, die Art der Reaktion vom Chat |
| Nur Chat-Ausschlag | mittel bis hoch, je nach Stärke. Die Chat-Verzögerung (gemessen etwa 8 s) wird herausgerechnet |
| Clip-Signal dabei | deutlich höher (+0,25 für „clip it“/`!clip`, +0,3 für einen Clip-Link) |
| Nur Audio-Spitze bei aktivem Chat | niedrig (30 %): vermutlich Alert-Ton, Musik oder Lärm |
| Nur Audio-Spitze bei kleinem Chat | gedämpft (40 %): Deutliche Chat-Reaktionen werden nicht pauschal verdrängt |
| Nur Audio-Spitze ganz ohne Chat | Hauptsignal, aber mit mehr Fehlalarmen |

Die Lautstärke wird **stetig** bewertet: zur Hälfte nach dem Anstieg in dB (ohne Obergrenze),
zur Hälfte danach, wie selten so ein Anstieg in *diesem* VOD ist. Früher war bei 24 dB
Schluss; in Shootern bekamen dadurch Hunderte Spitzen genau 60 Punkte, und die Reihenfolge
ergab sich nur aus der Uhrzeit. Gleich starke Kandidaten werden jetzt nach Anstieg bzw.
Chat-Stärke sortiert.

Jeder Kandidat ist standardmäßig ein Fenster von 20 s vor bis 10 s nach dem Höhepunkt,
damit der Aufbau eines Witzes oder Spielzugs mit drin ist.

## Einrichtung (einmalig)

1. **Python 3.11 oder neuer** und die Agenten installieren (siehe [README](../README.md)).
2. **FFmpeg** installieren. Unter Windows in PowerShell: `winget install Gyan.FFmpeg`.
   Danach ein neues Konsolenfenster öffnen und mit `ffmpeg -version` prüfen.
3. Optional die **Twitch-Entwickler-App** anlegen. Damit holt der Clip Hunter die
   VOD-Startzeit und die Zuschauer-Clips automatisch:
   - Auf <https://dev.twitch.tv/console> anmelden und unter *Applications* eine App registrieren.
     Twitch verlangt dafür eine aktivierte Zwei-Faktor-Anmeldung.
     Als OAuth-Redirect `http://localhost` eintragen, als Kategorie z. B. *Analytics Tool*.
   - Die **Client-ID** kopieren und ein **Client-Secret** erzeugen.
   - Beides vor jeder Nutzung in der Konsole setzen, niemals in Dateien im Repo:
     ```powershell
     $env:TWITCH_CLIENT_ID = "deine-client-id"
     $env:TWITCH_CLIENT_SECRET = "dein-secret"
     ```

## Erster echter Test: Schritt für Schritt

Am besten mit einem eigenen Stream, zu dem ihr das VOD habt.

**1. Vor dem Stream** ein zweites PowerShell-Fenster öffnen, in den Ordner `agents` wechseln
und den Mitschnitt starten:

```powershell
python -m streaming_agents.clip_hunter record-chat deinkanal --out streams\2026-11-14_chat.jsonl
```

Der Mitschnitt liest den öffentlichen Chat anonym mit und schreibt nichts in den Chat.
Er speichert laufend und verbindet sich bei Abbrüchen selbst neu. Nach dem Stream beendet
ihr ihn mit **Strg+C**.

**2. Das VOD besorgen.** Entweder ladet ihr es im Twitch-Creator-Dashboard im
*Video-Produzenten* über das Menü (⋮) des Videos herunter, oder ihr nehmt eine lokale
OBS-Aufnahme.

**3. Die Startzeit festlegen.** Chat und Video müssen auf dieselbe Uhr gebracht werden:

- Mit Twitch-App: `--twitch-video <VOD-ID oder Link>`. Die Startzeit kommt dann direkt von Twitch.
- Ohne App: `--vod-start 2026-11-14T18:00:05+01:00`, also die Uhrzeit, zu der das Video beginnt.
  Bei OBS-Aufnahmen steht sie meist im Dateinamen.
- Ohne Angabe nimmt der Clip Hunter den Beginn des Chat-Mitschnitts und weist im
  Ergebnis darauf hin.

**4. Auswerten:**

```powershell
python -m streaming_agents.clip_hunter analyze `
  --video streams\2026-11-14.mp4 --chat streams\2026-11-14_chat.jsonl `
  --twitch-video 2345678901 --report streams\bericht.html `
  --export-dir streams\clips --vertical --out streams\ergebnis.json
```

Danach `bericht.html` im Browser öffnen. Ihr seht eine Zeitleiste, alle Kandidaten mit
Begründung und Chat-Auszug, Links an die richtige Stelle im VOD und die exportierten
Hochformat-Clips. Ein vierstündiges VOD braucht je nach Rechner einige Minuten.

**5. Mit den Zuschauer-Clips vergleichen** (Twitch-App nötig): An Schritt 4 hängt ihr
`--compare` an. Der Clip Hunter lädt dann alle Clips, die Zuschauer aus diesem VOD
erstellt haben, und zeigt:

- **Abdeckung:** wie viele der Momente, die die Community geclippt hat, gefunden wurden.
  Sie wird auch nach Aufrufen gewichtet.
- **Trefferquote:** wie viele der Top-10-Kandidaten einen solchen Moment treffen.

Ein guter Moment, den niemand geclippt hat, zählt dabei als Fehlalarm. Die Trefferquote
ist also eher zu streng.

Ohne Video geht es auch: `--chat` allein findet die Momente nur aus dem Chat.
`--video` allein nutzt nur das Audio.

## Chat eines alten VODs: TwitchDownloader

Wer den Chat nicht live mitgeschnitten hat, kann ihn nachträglich mit **TwitchDownloader**
(kostenlos, quelloffen, <https://github.com/lay295/TwitchDownloader>) holen. Das Programm nutzt
eine inoffizielle Schnittstelle von Twitch; es funktioniert für öffentliche VODs, solange sie
noch auf Twitch liegen. Nur eigene VODs oder VODs von Streamern auswerten, die einverstanden sind.

**Windows-App (TwitchDownloaderWPF):**

1. Reiter **VOD Download** (deutsch: *VOD-Download*): Link oder ID des VODs einfügen,
   **Get Info** (*Informationen abrufen*) klicken, bei **Quality** (*Qualität*) **Audio**
   (bzw. *Audio Only*) wählen und herunterladen. Das ergibt eine `.m4a`-Datei – viel kleiner
   als das Video und für den Clip Hunter genau richtig.
2. Reiter **Chat Download** (*Chat-Download*): denselben Link einfügen, *Get Info*, als Format
   **JSON** wählen (Kompression „None“ oder „GZip“, beides geht) und herunterladen.
3. Auswerten – die JSON-Datei geht direkt, ohne Umwandeln:

```powershell
python -m streaming_agents.clip_hunter analyze `
  --video streams\vod.m4a --chat streams\vod_chat.json `
  --twitch-video 2345678901 --report streams\bericht.html --out streams\ergebnis.json
```

Die Datei enthält die echte VOD-Startzeit (`video.created_at`); `--vod-start` ist nicht nötig.
Jede Nachricht liegt bei *VOD-Start + `content_offset_seconds`*.

Wer lieber einen Mitschnitt im eigenen Format aufheben will (ohne Klarnamen):

```powershell
python -m streaming_agents.clip_hunter import-twitchdownloader streams\vod_chat.json --out streams\vod_chat.jsonl
```

Was beim Import passiert:

- **Nutzernamen werden pseudonymisiert** (wie beim Live-Mitschnitt). Die Original-Datei von
  TwitchDownloader enthält Namen und Profilangaben – nach dem Import löschen und nie ins Repo legen.
- **Bots** werden am Namen (Nightbot, StreamElements, …) und am Abzeichen `bot-badge` erkannt;
  weitere mit `--bots name1,name2`. Der Streamer am Abzeichen `broadcaster`.
- **Alarme:** In aktuellen Dateien (Format 1.4, geprüft am 09.12.2026 mit TwitchDownloaderCLI
  1.56.6 an echten VODs) stehen Abos, Geschenk-Abos und Raids **nicht** als eigenes Feld drin,
  sondern als Text der Systemmeldung: „name subscribed with Prime/at Tier 1 …“,
  „name is gifting 5 Tier 1 Subs to …“, „name gifted a Tier 1 sub to …“,
  „22 raiders from name have joined!“, „name watched 10 consecutive streams …“ (Watch-Streak).
  Der Import erkennt diese Texte nur, wenn der Absender selbst in den ersten Wörtern steht
  („lol gifted a sub to me“ eines Zuschauers bleibt eine normale Nachricht). Bits stehen in
  `bits_spent`. Ältere Dateien mit `user_notice_params`/`msg-id` werden ebenfalls verstanden.
  Die Systemtexte sind englisch; ob Twitch sie je nach Sprache anders liefert, ist nicht geprüft.

## Messung mit Zuschauer-Clips

`evaluate` holt über die Twitch-API alle Clips, die Zuschauer aus einem VOD erstellt haben
(Get Clips mit `broadcaster_id`, Zeitraum und `vod_offset`), und misst, wie viele der besten
10 bzw. 15 Kandidaten höchstens **30 s** neben einem solchen Clip liegen. Dazu die Erwartung
für **zufällig** gewählte Zeitpunkte (ohne Zufallszahlen berechnet, also immer gleich):

```powershell
python -m streaming_agents.clip_hunter evaluate --twitch-video 2345678901 `
  --chat streams\vod_chat.json --video streams\vod.m4a
python -m streaming_agents.clip_hunter evaluate --twitch-video 2345678901 `
  --chat streams\vod_chat.json --video streams\vod.m4a --without-clip-signals
```

- **Treffer/Quote:** Anteil der besten N Kandidaten, die neben einem Zuschauer-Clip liegen.
- **Momente gefunden:** Anteil der Community-Momente (überlappende Clips zusammengefasst),
  die einer der besten N Kandidaten trifft.
- `--without-clip-signals` misst ohne Clip-Links, `!clip` und „clip it“. Das ist der ehrliche
  Vergleich: Gepostete Clip-Links *sind* oft genau die Zuschauer-Clips, an denen gemessen wird.
- Statt `--twitch-video` geht auch `--viewer-clips clips.json` (von `viewer-clips`), statt
  `--chat/--video` ein gespeichertes Ergebnis mit `--result`.

## Messung an echten Streams

Die Chat-Erkennung ist an **111 echten Twitch-Streams** gemessen und eingestellt. Grundlage
ist der öffentliche Forschungsdatensatz **LIGHTOR** der Simon Fraser University: Chats von
Dota-2- und League-of-Legends-Streams, in denen Menschen die Highlights als Zeitintervalle
markiert haben.

**Vorgehen:**
- 61 Streams dienten zum Einstellen der Schwellen.
- 50 weitere wurden vorher beiseitegelegt und nur zum Prüfen verwendet.
- Die folgenden Zahlen gelten für alle 100 Test-Streams und nur für den Chat, ohne Audio.

| Test-Streams | Clip enthält ein Highlight (Top 10) | Treffer ±5 s (Top 10) | Abdeckung (Top 15) | Zufall | Nachrichten zählen |
| --- | --- | --- | --- | --- | --- |
| Dota 2 (50, ca. 42 Nachr./min) | **63 %** | 52 % | 56 % | 13 % | 47 % |
| LoL-E-Sport (50, ca. 126 Nachr./min) | **72 %** | 64 % | 48 % | 19 % | 67 % |
| zusammen | **67 %** | 58 % | 52 % | 17 % | 57 % |

So sind die Zahlen zu lesen:

- **Etwa zwei von drei vorgeschlagenen Clips enthalten ein markiertes Highlight.** Der Zufall
  schafft 13–19 %.
- Die Markierungen sind unvollständig. Echte, aber nicht markierte Momente zählen hier als
  Fehltreffer, die tatsächliche Quote liegt also eher höher.
- **Gegenüber den früheren Startwerten** gab es Verbesserungen bei mittelgroßen Chats wie
  bei Dota 2: Treffer von 46 % auf 52 %, Abdeckung von 45 % auf 56 %. In sehr großen
  E-Sport-Chats kostet die Einstellung ein paar Prozentpunkte. Weil die Zielgruppe wachsende
  Streamer mit kleineren Chats sind, gilt die Einstellung für mittelgroße Chats.
- Die echte Chat-Verzögerung liegt bei etwa **8 Sekunden**. Sie ist jetzt der Standardwert.
- Die Zahlen gelten **nur für den Chat**. Für die Audio-Spitzen gibt es noch keine echten
  Messdaten, weil der Datensatz keine Videos enthält.

**Selbst nachmessen** (Datensatz liegt nicht im Repository):

```bash
git clone https://github.com/sfu-db/Lightor_Exp
python -m streaming_agents.clip_hunter benchmark --lightor Lightor_Exp --game all --split test
```

Jede Änderung an Schwellen oder Emote-Listen sollte so geprüft werden, bevor sie übernommen wird.

## Messung an kleinen Streams (Dezember 2026)

Der erste echte Test am 09.12.2026 mit zwei eigenen Test-VODs (Valorant und Deadlock, je etwa
**2 aktive Chatter pro Minute**) war schlecht: Von 16 vorgeschlagenen und von Hand
angesehenen Stellen war **keine gut**. Gründe:

- **Lautstärke** ist in Shootern ständig hoch: 456 Spitzen in 4 Stunden, viele mit genau
  60 Punkten (Kappung bei 24 dB) und damit nach Uhrzeit sortiert. Die Chat-Momente landeten
  nicht einmal in den Top 50.
- In kleinen Chats reagiert der Chat vor allem auf **Abos und Geschenke, den Stream-Start,
  Begrüßungen, Niesen („bless“) und Befehle** – nicht auf den Stream-Inhalt.

Danach wurde nachgemessen: an 9 öffentlichen VODs kleiner Kanäle (5–50 Zuschauer, kein
Glücksspiel) mit insgesamt **76 Community-Momenten** (Zuschauer-Clips), Chat per
TwitchDownloader, **nur Chat, ohne Ton** (der Ton der VODs ließ sich in der Testumgebung nicht
laden). Treffer = Kandidat höchstens 30 s neben einem Zuschauer-Clip. 6 VODs dienten zum
Einstellen, 3 weitere wurden erst danach angesehen (Kontrollgruppe; VOD-IDs im PR).

| Top 15, alle 9 VODs | Momente gefunden |
| --- | --- |
| Zufall | 5,5 von 76 (7 %) |
| vorher (alte Bewertung) | 5 von 76 (7 %) |
| nachher, nur Reaktionen (`--without-clip-signals`) | 10 von 76 (13 %) |
| nachher, mit Clip-Signalen | **41 von 76 (54 %)** |

So sind die Zahlen zu lesen:

- **Ohne Clip-Signale ist der Chat kleiner Kanäle nur ein schwaches Signal** – etwa doppelt so
  gut wie Zufall. Viele Zuschauer-Clips entstehen an Stellen, an denen kaum jemand schreibt.
  Hier soll die Stimme des Streamers helfen (Schritt B: Whisper, siehe Ideenliste in `CLAUDE.md`).
- **Mit Clip-Signalen** ist die Quote hoch, aber zum Teil zirkulär: Ein gepostetes
  „Clip Created: …“ *ist* ein Zuschauer-Clip. Nützlich ist es trotzdem, weil der Streamer so
  geclippte Momente gesammelt und sortiert bekommt.
- Von den 11 von Hand als schlecht/mittel bewerteten **Chat**-Stellen der beiden Test-VODs
  lagen vorher 10 in den Top 15 (nur Chat), nachher 4 (2:29:13 „mittel“, 2:47:29, 1:03:41
  „KEKW/LUL“, 0:16:49). Abo-Jubel, Stream-Start, Niesen, Emote-Spam nach Abo und die
  Abo-Meldung mit `!rank` fallen heraus. Die 5 **Audio**-Stellen konnten ohne Ton nicht
  nachgemessen werden.
- Bei großen Chats (LIGHTOR, oben) ändert sich nichts: 58 % / 67 % / 52 % wie vorher.

### Nachmessung mit der Strategie „Hybrid“ (10.12.2026)

Dieselben 9 VODs, dieselben 76 Community-Momente, wieder **nur Chat** (kein Ton; eigene
Stream-Marker dieser fremden Kanäle sind ohne deren Anmeldung nicht abrufbar). Zuschauer-Clips
sind hier **nicht** als Markierung benutzt, weil sie die Messlatte sind.

| Top 15, alle 9 VODs | Treffer | Momente gefunden |
| --- | --- | --- |
| Zufall | – | 5,5 von 76 |
| alt, ohne Clip-Signale | 10 / 107 | 10 von 76 |
| alt, mit Clip-Signalen (Stand #56) | 42 / 127 | 41 von 76 |
| **Hybrid** (Markierungen im Chat zuerst) | 42 / 127 | **40 von 76** (Top 10: 32 statt 30) |
| Hybrid ohne Clip-Signale (nur `!mark`/`!highlight`) | 10 / 107 | 10 von 76 |
| Hybrid + Zuschauer-Clips als Quelle (**zirkulär**, nur zur Kontrolle) | 71 / 135 | 66 von 76 |

Nach Herkunft (Hybrid, Top 15): **Markierungen im Chat 39 von 58 Treffern (67 %)**,
Chat-Reaktionen **3 von 69 (4 %)** – Zufall wäre etwa 4 %. Alle 62 Chat-Markierungen
einzeln: Streamer/Mod mit `!clip` und Clip-Link 17 von 21, Clip-Link eines Zuschauers 15 von 21,
nur Clip-Link von Streamer/Mod 9 von 17, „clip it“ eines Zuschauers 0 von 3.

So sind die Zahlen zu lesen:

- Die Hybrid-Rangfolge ändert an diesen VODs wenig gegenüber #56, weil die Clip-Signale dort
  schon stark gewichtet waren. Sie macht es aber **ehrlich sichtbar**: Fast alle Treffer
  kommen von Menschen, die markiert haben; Chat-Reaktionen kleiner Kanäle sind so gut wie
  Zufall.
- `!mark` oder `!highlight` kamen in keinem der 9 Streams vor – kleine Kanäle nutzen das
  bisher nicht. Der größte Hebel ist deshalb, dass Streamer selbst **Stream-Marker setzen**
  (Anleitung oben). Das ließ sich hier nicht messen (nur mit eigenem Token).
- Clip-Links im Chat sind teilweise zirkulär (oft genau die Zuschauer-Clips). Ohne sie bleibt
  es bei 10 von 76.
- Große Chats (LIGHTOR, 100 Streams) bleiben praktisch gleich: 57,7 % / 66,8 % / 51,4 %
  (ohne Hybrid 57,9 % / 66,9 % / 51,5 %).

## Kalibrieren für den eigenen Kanal

Die Standardwerte sind an echten Streams eingestellt (siehe oben). Für einen bestimmten Kanal
lassen sie sich mit 2–3 eigenen Streams weiter verfeinern:

| Beobachtung | Stellschraube |
| --- | --- |
| Clips beginnen durchweg zu früh oder zu spät | `--chat-offset` (Sekunden, positiv = Chat später) |
| Der Aufbau fehlt oder es ist zu viel Vorlauf | `--pre-roll` (Standard 20) |
| Die Reaktion wird abgeschnitten | `--post-roll` (Standard 10) |
| Zu viele oder zu wenige Kandidaten | `--max` (Standard 15) |

Weitere Schwellen stehen in `HuntSettings`
([`clip_hunter/models.py`](../streaming_agents/clip_hunter/models.py)), zum Beispiel
`chat_min_z` (Stärke eines Chat-Ausschlags), `audio_min_rise_db` (Mindestanstieg in dB) und
`chat_reaction_lag_seconds`; für kleine Chats `chat_content_min_score` (ab welcher
Reaktionsstärke ein Moment zählt), `chat_ignore_start_seconds` (Stream-Start, Standard 300),
`chat_clip_link_lag_seconds` und `audio_max_spikes_per_hour` (Standard 12). Am meisten hilft es, mir `ergebnis.json` mit dem Abgleich zu
schicken. Daran lässt sich sehen, welche Schwelle verschoben werden muss.

Die Emote-Listen in [`reactions.py`](../streaming_agents/clip_hunter/reactions.py) sind ein
Startpunkt. Kanal-eigene Emotes wie `kanalLOL`, `kanalHAHA` oder `kanalPog` werden an der
Endung erkannt; andere (z. B. `kanalBonk`) kann man dort ergänzen. Die Fehlalarm-Listen
(Begrüßungen, Technik, „bless“) stehen in `noise_kind()`.

## Datenschutz

- Der Mitschnitt speichert **keine Nutzernamen**. Jede Person bekommt ein Pseudonym,
  dessen Schlüssel zufällig erzeugt und nie gespeichert wird, ist also nicht umkehrbar.
- Gespeichert werden Zeit, Nachrichtentext (öffentlicher Chat) sowie Flags
  (Bot, Mod, Sub, Streamer) und Ereignisarten (Sub, Raid, Bits).
- Nur den eigenen Kanal mitschneiden oder einen, dessen Streamer einverstanden ist.
  Mitschnitte nach der Auswertung löschen, wenn sie nicht mehr gebraucht werden.
- Zugangsdaten für die Twitch-API nur als Umgebungsvariablen setzen. Sie werden nie
  ausgegeben oder gespeichert.

## Dateiformat des Chat-Mitschnitts

JSON Lines. Die erste Zeile ist der Kopf, danach folgt eine Nachricht pro Zeile:

```json
{"format":"sge-chat-log","version":1,"channel":"deinkanal","started_at":1794679205.0,"source":"twitch-irc"}
{"ts":1794679261.512,"user":"3f9a1c0b7d2e","text":"KEKW","subscriber":true}
{"ts":1794679302.004,"user":"a81d44e09c13","kind":"raid"}
```

Ein abgebrochener Mitschnitt bleibt lesbar, denn eine halbe letzte Zeile wird übersprungen.

## Grenzen

- Ohne KI-Stufe versteht er keine Inhalte. Leise Komik ohne Chat-Reaktion und rein
  visuelle Momente können fehlen – auch die KI-Stufe findet keine *neuen* Momente, sie
  prüft nur die gefundenen.
- Bei kleinem Chat (1–5 Chatter pro Minute) ist der Chat nur ein schwaches Signal, solange
  niemand „clip it“ schreibt oder Clips postet (siehe Messung oben). Ohne Chat beruht die
  Auswahl fast nur auf Lautstärke; dann gibt es mehr Fehlalarme, etwa durch Alert-Töne,
  Schüsse oder Musik.
- Lachen wie „KEKW/LUL“ über einen Witz im Chat (nicht über den Stream) lässt sich am Text
  nicht unterscheiden.
- `cut-marks --vertical` ist ein einfacher Mittenausschnitt. Facecam-Vorlagen, Untertitel und
  Texte macht `make-clips` (Abschnitt „Fertige Clips“). Dort nur synthetisch getestet: Testbild
  mit Sinuston bzw. Sprachsynthese (flite), Whisper `tiny`, Linux – kein echtes VOD, keine echte
  Stimme, kein Windows/macOS, kein Upload auf TikTok/Shorts/Reels (sichere Fläche geschätzt).
- Den Chat vergangener VODs gibt Twitch nicht offiziell heraus. Entweder **live**
  mitschneiden oder nachträglich mit TwitchDownloader holen (inoffiziell, siehe oben).

## Stimme des Streamers (Strategie „Hybrid“, Teil 2)

Was niemand markiert hat, verrät oft die **Stimme des Streamers**. Der Clip Hunter
transkribiert den Ton lokal mit [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
(kostenlos, Extra `whisper`) mit **Wortzeiten** und sucht darin:

| Hinweis | Beispiele | Gewicht |
| --- | --- | --- |
| Lachen | „hahaha“, „hehe“, Whisper-Markierungen wie `[laughter]`, `(lacht)` | 2 |
| Ausrufe | „oh mein Gott“, „no way“, „what the“, „let's go“, „nein nein nein“, „wie bitte“, „ach komm“ (DE/EN) | 1,5 |
| Wiederholungen | dasselbe Wort dreimal hintereinander („go go go“) | 1,5 |
| Lautes Sprechen | Lautstärke **nur innerhalb der Sprachabschnitte** mindestens 6 dB über dem eigenen Normalwert – Explosionen und Musik ohne Sprache zählen nicht | 1,5–3 |
| Flüche | „fuck“, „shit“, „Scheiße“, „verdammt“ … | 1 |
| Langgezogen | „neeeein“, „nooo“ | 1 |
| Schnelles Sprechen | Sprechtempo mindestens 1,6× so hoch wie das eigene übliche Tempo | 1–2 |
| Kurzer Ausruf | „what“, „wow“, „boah“, „digga“ (allein zu schwach) | 0,6 |

- **Bewertung:** Innerhalb von 8 s werden die Gewichte addiert. Mehrere verschiedene Arten
  verstärken sich (+15 % je weiterer Art). Ab 2 Punkten ist es ein Moment, mindestens 20 s
  Abstand zum nächsten.
- **Fehlalarme:** Typische Whisper-Halluzinationen in Stille („Thanks for watching“,
  „Untertitel im Auftrag …“) und Abschnitte, die laut Whisper wahrscheinlich keine Sprache
  sind, werden ignoriert. Alltagswörter wie „was“, „ja“, „oh“ zählen nicht.
- **Rang:** Bestätigt eine Chat-Reaktion die Stelle, kommt die Stimme **nach** den Markierungen
  von Menschen und **vor** den übrigen Chat-Reaktionen (Wertung 30–59). Ohne Bestätigung kommt
  sie **hinter** die Chat-Reaktionen und vor die Lautstärke (Wertung halbiert, Sicherheit
  „niedrig“) – die Stimme allein war an echten VODs kaum besser als Zufall (siehe
  [Messung](#messung-an-echten-vods-10122026)). Schnitt wie bei Chat-Momenten: 20 s davor bis
  10 s danach.
- **Abschalten:** Die Stimme läuft nur mit `--voice` oder `--transcript`. Mit `--no-marks` ist
  sie aus.

```bash
python -m pip install -e ".[whisper]"     # einmalig; das Modell lädt beim ersten Mal
# Ganzes VOD transkribieren und auswerten (Transkript für später speichern)
python -m streaming_agents.clip_hunter analyze --video vod.m4a --chat vod_chat.json \
    --twitch-video 2345678901 --voice --transcript-out transkript.json --report bericht.html
# Später ohne erneutes Transkribieren
python -m streaming_agents.clip_hunter analyze --video vod.m4a --chat vod_chat.json \
    --transcript transkript.json --report bericht.html
# Nur transkribieren (z. B. Minute 30 bis 90)
python -m streaming_agents.clip_hunter transcribe --video vod.m4a --out transkript.json \
    --start 30 --end 90 --whisper-model small
```

- **Laufzeit:** Mit dem Modell `small` dauert die Transkription auf einer CPU mit 4 Kernen etwa
  6–17 Minuten pro Stunde VOD, im Mittel gut 10 (gemessen, siehe unten); auf langsameren
  Rechnern länger. Darum:
  - Es wird in Stücken von 10 Minuten transkribiert, mit Fortschrittsanzeige.
  - `--voice-scope focus` transkribiert nur ±60 s um die schon gefundenen Stellen
    (Markierungen, Chat, Lautstärke). Das ist viel schneller, findet aber nichts völlig
    Unmarkiertes.
  - `--whisper-model base` oder `tiny` ist schneller, aber ungenauer.
  - `--voice-language de` spart die Spracherkennung.
- **KI-Stufe:** Mit `--ai` nutzt die KI-Stufe das fertige Transkript automatisch für Titel und
  Hook, ohne erneutes Transkribieren (bleibt opt-in).
- **Datenschutz:** Alles bleibt auf dem Rechner. Das Transkript enthält gesprochene Sätze: nur
  für eigene Streams verwenden und nicht ins Repo legen.

### Stimme messen (lokal)

```bash
python -m streaming_agents.clip_hunter evaluate --twitch-video 2345678901 \
    --chat vod_chat.json --video vod.m4a --voice --transcript-out transkript.json \
    --voice-variants
```

`--voice-variants` misst gegen die Zuschauer-Clips getrennt:

- **nur Stimme:** nur die Stellen aus der Stimme,
- **Stimme + Chat:** ohne Markierungen von Menschen (ohne Clip-Signale),
- **Hybrid gesamt:** alles zusammen.

Zum Vergleich steht der Zufallswert daneben. Ton für alte VODs: in TwitchDownloader bei
*Quality* **Audio** wählen (siehe [TwitchDownloader](#chat-eines-alten-vods-twitchdownloader)).

### Messung an echten VODs (10.12.2026)

Gemessen an denselben VODs wie bei der [Nachmessung mit „Hybrid“](#nachmessung-mit-der-strategie-hybrid-10122026)
(IDs im PR #57), mit Ton (TwitchDownloader, *Quality* Audio) und Whisper `small`, Sprache
automatisch, **ganzes VOD** (`--voice-scope all`). Treffer = Kandidat höchstens 30 s neben einem
Zuschauer-Clip; Zuschauer-Clips sind nur Messlatte, nie Quelle. Die Zuschauer-Clips wurden pro
VOD **eingefroren** (fünf Abfragen, Vereinigung nach Clip-ID), weil Get Clips mit Zeitfenster
nicht immer dieselbe Menge liefert (bei einem VOD 23–28 Clips je Abfrage). Seit #57 sind neue
Clips dazugekommen, deshalb weichen die Zahlen leicht von 76 ab.

<!-- MESSUNG-TABELLE -->
Mit Stimme gemessen: **8 VODs, 74 Momente** (ohne 2947095336, Ton nur für Abonnenten).

| Variante | Top 10 | Top 15 |
| --- | --- | --- |
| Zufall | 3,6 von 74 | 5,3 von 74 |
| nur Chat-Reaktionen | 8 von 74 (11 %) | 10 von 74 (14 %) |
| nur Stimme | 2 von 74 (3 %) | 3 von 74 (4 %) |
| Stimme + Chat (vorher: Stimme vor dem Chat) | 2 von 74 (3 %) | 3 von 74 (4 %) |
| **Stimme + Chat (nachher)** | 8 von 74 (11 %) | 11 von 74 (15 %) |
| Hybrid ohne Stimme | 32 von 74 (43 %) | 40 von 74 (54 %) |
| Hybrid gesamt (vorher) | 31 von 74 (42 %) | 37 von 74 (50 %) |
| **Hybrid gesamt (nachher)** | 33 von 74 (45 %) | 40 von 74 (54 %) |

Ohne Stimme, alle 9 VODs mit 2947095336 (79 Momente):

| Variante | Top 10 | Top 15 |
| --- | --- | --- |
| Zufall | 3,8 von 79 | 5,6 von 79 |
| nur Chat-Reaktionen | 8 von 79 (10 %) | 10 von 79 (13 %) |
| Hybrid ohne Stimme | 34 von 79 (43 %) | 42 von 79 (53 %) |

Pro VOD (Top 15, Momente gefunden; „nachher“ = mit der neuen Rangfolge):

| VOD | Sprache | Momente | Zufall | nur Chat | nur Stimme | Stimme + Chat vorher → nachher | Hybrid ohne Stimme | Hybrid gesamt vorher → nachher |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2947095336 | – | 5 | 0,4 | 0 | – | – | 2 | – |
| 2950315771 | en | 8 | 0,5 | 0 | 0 | 0 → 0 | 8 | 8 → 8 |
| 2952813419 | en | 16 | 1,1 | 2 | 0 | 0 → 2 | 2 | 0 → 2 |
| 2949826630 | en | 5 | 0,3 | 2 | 0 | 0 → 3 | 5 | 4 → 5 |
| 2945032961 | en | 1 | 0,1 | 0 | 0 | 0 → 0 | 0 | 0 → 0 |
| 2952912774 | de | 9 | 0,7 | 1 | 2 | 2 → 1 | 6 | 6 → 6 |
| 2950868188 | en | 4 | 0,3 | 3 | 0 | 0 → 3 | 4 | 4 → 4 |
| 2946071240 | en | 28 | 2,1 | 2 | 1 | 1 → 2 | 13 | 13 → 13 |
| 2952009641 | de | 3 | 0,2 | 0 | 0 | 0 → 0 | 2 | 2 → 2 |
<!-- /MESSUNG-TABELLE -->

So sind die Zahlen zu lesen:

<!-- MESSUNG-BEWERTUNG -->
- **Die Stimme allein ist kaum besser als Zufall.** Top 15: 3 von 74 Momenten, Zufall 5,3.
  Über alle 1088 Stimm-Momente der 8 VODs liegen 6,3 % neben einem Zuschauer-Clip, eine
  zufällige Stelle zu 4,5 %. Englische und deutsche VODs verhalten sich gleich.
- **Die Wertung sagt nichts voraus:** Trefferquote je Moment bei Wertung < 3: 6 %, 3–5: 8 %,
  5–8: 3 %, ≥ 8: 9 %. Nach Art: kurzer Ausruf 8 %, Fluch 8 %, Wiederholung 7 %, Ausruf 5 %,
  schnelles Sprechen 5 %. Mehrere Arten zusammen helfen nicht (eine 8 %, zwei 4 %, drei 8 %).
  Schwellen oder Gewichte zu verschieben würde deshalb nur an diese VODs anpassen – sie
  bleiben unverändert.
- **Lachen fehlt:** Whisper `small` schreibt Lachen fast nie mit (6 Lacher in 39 Stunden Ton).
  Das stärkste Gewicht der Erkennung greift damit praktisch nie.
- **Zu viele Stellen:** 10–54 Stimm-Momente pro Stunde (Mittel etwa 28). Streamer reden viel
  und reagieren ständig hörbar; ohne weitere Signale lässt sich daraus kein Höhepunkt ablesen.
- **Geändert (allgemein begründet): unbestätigte Stimme steht hinter dem Chat.** Vorher stand
  jede Stimm-Stelle vor allen Chat-Reaktionen und verdrängte sie aus den Top 15 („Stimme +
  Chat“ 3 statt 10 von 74, Hybrid 37 statt 40). Jetzt steht eine Stimm-Stelle nur vor dem Chat,
  wenn eine Chat-Reaktion sie bestätigt; sonst hinter den Chat-Reaktionen und vor der
  Lautstärke. Danach: „Stimme + Chat“ 11 von 74, Hybrid 40 von 74 – so gut wie ohne Stimme,
  aber nicht besser. Begründung unabhängig von einzelnen Treffern: Ein Signal, das sich nicht
  besser als Zufall gezeigt hat, darf ein anderes nicht verdrängen.
- **Fazit:** Für kleine Kanäle bleibt der größte Hebel, dass Menschen markieren (Stream-Marker,
  `!clip`, Clip-Links). Die Stimme schadet mit der neuen Rangfolge nicht mehr, hilft an diesen
  VODs aber messbar nicht. `--voice` bleibt opt-in. Ideen für später (nicht gebaut): Lachen
  direkt im Ton erkennen statt im Transkript (inzwischen gemessen, siehe
  [Geräusche des Streamers](#geräusche-des-streamers-test-a-14122026): hilft auch nicht messbar), wiederholte *Sätze* erkennen („Who's your
  man?“ viermal), Stimme nur als Bestätigung für Chat und Markierungen nutzen.
- **Grenze der Messung:** Zuschauer-Clips sind eine unvollständige Messlatte. Ob die
  Stimm-Stellen trotzdem gute, nur ungeclippte Momente sind, zeigt die Handbewertung der Top 8
  von VOD 2950868188 (Links im PR #59) – sie steht noch aus.
<!-- /MESSUNG-BEWERTUNG -->

**Laufzeit von Whisper `small`** (int8, 4 CPU-Kerne, ohne GPU):
<!-- MESSUNG-LAUFZEIT -->
| VOD | Ton | Whisper | pro VOD-Stunde |
| --- | --- | --- | --- |
| 2950315771 | 4,6 h | 44 min | 9,7 min |
| 2952813419 | 5,0 h | 43 min | 8,6 min |
| 2949826630 | 6,0 h | 69 min | 11,6 min |
| 2945032961 | 5,2 h | 29 min | 5,6 min |
| 2952912774 | 4,4 h | 74 min | 16,9 min |
| 2950868188 | 4,1 h | 42 min | 10,3 min |
| 2946071240 | 5,2 h | 68 min | 13,0 min |
| 2952009641 | 4,9 h | 44 min | 9,0 min |
| **gesamt** | **39,4 h** | **415 min** | **10,5 min** |

Die Laufzeit hängt vor allem davon ab, wie viel gesprochen wird (Stille überspringt Whisper): von 5,6 bis 16,9 Minuten pro VOD-Stunde. Die letzten drei VODs liefen teils parallel zu Nachmessungen (mit niedriger Priorität). Dazu kommen der Download des Tons (etwa 4 Minuten pro VOD) und die Auswertung selbst (unter 3 Minuten).
<!-- /MESSUNG-LAUFZEIT -->

## Geräusche des Streamers (Test A, 14.12.2026)

Whisper schreibt Sprache auf und erkennt Lachen fast nie (6 Lacher in 39 Stunden Ton, siehe
[Messung der Stimme](#messung-an-echten-vods-10122026)). Die Idee von Test A: Ein
**Klassifikator für Geräusche** (Audio-Events) hört direkt auf den Ton und erkennt Lachen,
Schreien, Rufen und Jubeln des Streamers besser. Das Signal ist **optional** (`--sounds`) und
läuft lokal auf der CPU.

**Modell:** [CNN8-RNN](https://huggingface.co/wsntxxn/cnn8rnn-audioset-sed) von Xuenan Xu –
8 Faltungsschichten und ein GRU, etwa 6,4 Millionen Parameter, auf AudioSet vortrainiert und auf
AudioSet-strong (Labels mit genauen Zeiten) nachtrainiert, 447 Klassen, Zeitauflösung 40 ms,
**Apache-Lizenz 2.0**. Geladen werden nur die Gewichte (`model.safetensors`, etwa 26 MB) in
einer festen Revision von huggingface.co; die kleine Architektur ist in
`clip_hunter/sound_events.py` nachgebaut, es wird **kein fremder Code** aus dem Hub ausgeführt.
Warum nicht AST (`MIT/ast-finetuned-audioset-…`, BSD-3)? AST braucht auf einer CPU mit 4 Kernen
etwa 1 s pro 10-s-Fenster, also 9–12 Minuten pro VOD-Stunde (gemessen) – so lange wie Whisper.
CNN8-RNN braucht gut 1 Minute und liefert dazu eine Zeitreihe statt eines Werts pro Fenster.

| Gruppe | AudioSet-Klassen | Bewusst nicht dabei |
| --- | --- | --- |
| Lachen | Laughter, Giggle, Chuckle/chortle, Belly laugh, Snicker | Baby laughter (andere Stimme) |
| Schreien/Rufen | Screaming, Yell, Shout, Battle cry | Children shouting (andere Stimme) |
| Jubeln | Cheering, Whoop | Applause, Crowd (Publikum – meist Spiel- oder Videoton) |
| Keuchen | Gasp | Groan, Sigh, Crying (leise, selten ein Clip-Moment) |

So entscheidet er (alle Werte vorab allgemein festgelegt, nicht an den Mess-VODs eingestellt):

- **Ton:** 32 kHz mono (so wurde das Modell trainiert), in Stücken von 60 s mit 2 s Rand
  links und rechts. Gespeichert wird pro Sekunde der höchste Wert von 27 Klassen
  (Reaktionen, Sprache, Schüsse/Explosionen, Publikum, Musik) – als Datei wiederverwendbar.
- **Fenster:** Mittelwert über 3 s mit 1 s Schritt (Überlappung). Ein einzelner Ausschlag
  von 40 ms ist oft ein Irrtum des Modells.
- **Eigener Normalwert:** Pro VOD und Gruppe zählt nur, was über dem **obersten Prozent** der
  eigenen Fenster liegt und mindestens 20 % erreicht. Jeder Kanal ist anders laut und anders
  lustig; ein fester Wert für alle würde bei manchen VODs nichts, bei anderen alles finden.
- **Spiel-Sound:** Eine Sekunde zählt nicht, wenn Schüsse oder Explosionen wahrscheinlicher
  sind als die Reaktion (beim Jubeln auch Publikum/Applaus), und nur, wenn bis 3 s daneben
  jemand spricht. Musik schließt nichts aus (viele Streams haben ständig Hintergrundmusik).
- **Moment:** mindestens 20 s Abstand zum nächsten; Wertung = Abstand zum Normalwert, mehrere
  Gruppen gleichzeitig verstärken leicht. Schnitt wie bei der Stimme (20 s davor, 10 s danach).
- **Rang:** wie die Stimme. Bestätigt eine Chat-Reaktion die Stelle, steht sie vor den übrigen
  Chat-Reaktionen; sonst **hinter** den Chat-Reaktionen (und hinter unbestätigter Stimme), vor
  der Lautstärke (`UNCONFIRMED_SOUND_RANK` in `hybrid.py`). Die Messung unten hat das
  entschieden.

```bash
python -m pip install -e ".[sounds]"     # einmalig: torch, numpy, safetensors, huggingface_hub
# Ganzes VOD klassifizieren und speichern (das Modell lädt beim ersten Mal)
python -m streaming_agents.clip_hunter sounds --video vod.m4a --out geraeusche.json
# Auswerten mit den gespeicherten Geräuschen
python -m streaming_agents.clip_hunter analyze --video vod.m4a --chat vod_chat.json \
    --sounds-file geraeusche.json --report bericht.html
# Oder in einem Schritt (klassifiziert jetzt und speichert)
python -m streaming_agents.clip_hunter analyze --video vod.m4a --chat vod_chat.json \
    --sounds --sounds-out geraeusche.json
# Messen gegen Zuschauer-Clips: nur Geräusche, Geräusche + Chat, Hybrid gesamt
python -m streaming_agents.clip_hunter evaluate --twitch-video 2345678901 \
    --chat vod_chat.json --video vod.m4a --sounds-file geraeusche.json --sound-variants
```

- **Datenschutz:** Alles bleibt auf dem Rechner; nur das Modell wird einmal von
  huggingface.co geladen. Die Geräusch-Datei enthält keine Wörter, nur Wahrscheinlichkeiten pro
  Sekunde – trotzdem nur für eigene Streams verwenden und nicht ins Repo legen.

### Messung an echten VODs (14.12.2026)

Dieselben 8 VODs mit Ton wie bei der [Stimme](#messung-an-echten-vods-10122026), Ton und Chat
per TwitchDownloader (nur lokal), ganzes VOD. Die Zuschauer-Clips wurden wieder eingefroren
(fünf Abfragen, Vereinigung nach Clip-ID): Es sind exakt dieselben **74 Momente** wie am
10.12.2026 (kein neuer Clip). Darum gelten die Zahlen für „nur Stimme“ aus der Messung vom
10.12.2026 unverändert (Transkripte wurden nicht neu erzeugt). Treffer = Kandidat höchstens
30 s neben einem Zuschauer-Clip; Zuschauer-Clips sind nur Messlatte, nie Quelle.

<!-- GERAEUSCHE-TABELLE -->
| Variante | Top 10 | Top 15 |
| --- | --- | --- |
| Zufall | 3,6 von 74 | 5,3 von 74 |
| nur Chat-Reaktionen | 8 von 74 (11 %) | 10 von 74 (14 %) |
| nur Stimme (Messung 10.12.2026) | 2 von 74 (3 %) | 3 von 74 (4 %) |
| **nur Geräusche** | 4 von 74 (5 %) | 6 von 74 (8 %) |
| **Geräusche + Chat** (Geräusche hinter dem Chat) | 11 von 74 (15 %) | 11 von 74 (15 %) |
| Geräusche + Chat, Gegenprobe: Geräusche **vor** dem Chat | 9 von 74 (12 %) | 9 von 74 (12 %) |
| Hybrid ohne Geräusche | 32 von 74 (43 %) | 40 von 74 (54 %) |
| **Hybrid mit Geräuschen** | 34 von 74 (46 %) | 40 von 74 (54 %) |
| Hybrid mit Geräuschen, Gegenprobe: Geräusche **vor** dem Chat | 33 von 74 (45 %) | 39 von 74 (53 %) |

Alle Geräusch-Momente einzeln (715 Stellen, 18 pro Stunde), Treffer neben einem Zuschauer-Clip:

| Art | Stellen | Treffer | Zufall |
| --- | --- | --- | --- |
| **alle** | 715 | 51 (7,1 %) | 5,2 % (erwartet 37) |
| Lachen (alles „Laughter“) | 327 | 22 (6,7 %) | 4,6 % |
| Keuchen („Gasp“) | 233 | 20 (8,6 %) | 6,1 % |
| Schreien/Rufen | 151 | 9 (6,0 %) | 5,2 % |
| – davon „Screaming“ | 43 | 5 (11,6 %) | 3,9 % |
| – davon „Shout“ | 107 | 4 (3,7 %) | 5,8 % |
| Jubeln | 4 | 0 | 5,7 % |
| Wertung < 1,5 / 1,5–2 / 2–3 / ≥ 3 | 354 / 140 / 124 / 97 | 5,4 % / 13,6 % / 8,1 % / 3,1 % | 5,4 % / 6,1 % / 5,3 % / 3,2 % |
| eine Gruppe / zwei Gruppen gleichzeitig | 634 / 80 | 6,9 % / 7,5 % | 5,1 % / 5,9 % |

Pro VOD (Top 15, Momente gefunden):

| VOD | Sprache | Momente | Zufall | nur Chat | nur Geräusche | Geräusche + Chat | Hybrid ohne → mit Geräuschen | Geräusch-Stellen (Treffer, Zufall) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2950315771 | en | 8 | 0,5 | 0 | 1 | 1 | 8 → 8 | 140 (5, 3,5 %) |
| 2952813419 | en | 16 | 1,1 | 2 | 0 | 2 | 2 → 2 | 96 (8, 7,8 %) |
| 2949826630 | en | 5 | 0,3 | 2 | 1 | 3 | 5 → 5 | 96 (4, 2,2 %) |
| 2945032961 | en | 1 | 0,1 | 0 | 0 | 0 | 0 → 0 | 53 (0, 0,4 %) |
| 2952912774 | de | 9 | 0,7 | 1 | 0 | 1 | 6 → 6 | 94 (3, 4,7 %) |
| 2950868188 | en | 4 | 0,3 | 3 | 1 | 3 | 4 → 4 | 82 (4, 1,9 %) |
| 2946071240 | en | 28 | 2,1 | 2 | 2 | 1 | 13 → 13 | 117 (25, 13,7 %) |
| 2952009641 | de | 3 | 0,2 | 0 | 1 | 0 | 2 → 2 | 37 (2, 1,6 %) |
<!-- /GERAEUSCHE-TABELLE -->

Gegenproben (nur angesehen, **nicht** übernommen):

| Abweichung von der Standard-Einstellung | Stellen | Treffer | Zufall |
| --- | --- | --- | --- |
| ohne Sprach-Filter | 719 | 7,1 % | 5,2 % |
| Mindestwert 30 % statt 20 % | 547 | 8,2 % | 5,3 % |
| oberstes halbes Prozent statt oberstes Prozent | 520 | 7,7 % | 5,0 % |
| „nur Geräusche“ nach Wahrscheinlichkeit des Modells statt nach Wertung sortiert | – | Top 10: 9, Top 15: 10 von 74 | 3,6 / 5,3 |

So sind die Zahlen zu lesen:

<!-- GERAEUSCHE-BEWERTUNG -->
- **Die Hypothese hat sich nicht bestätigt.** Der Klassifikator erkennt Lachen tatsächlich viel
  öfter als Whisper (327 Lach-Stellen statt 6 Lacher in 39 Stunden), aber Lachen, Schreien und
  Keuchen sagen bei diesen Kanälen kaum voraus, was Zuschauer clippen: 7,1 % aller
  Geräusch-Stellen liegen neben einem Zuschauer-Clip, eine zufällige Stelle zu 5,2 % – fast
  genauso schwach wie die Stimme (6,3 % zu 4,5 %). Zwei Drittel des Vorsprungs stammen aus
  einem VOD (2946071240: 25 Treffer, erwartet 16); ohne dieses VOD 26 Treffer bei 21 erwarteten.
- **„Nur Geräusche“ liegt auf Zufallsniveau:** Top 15: 6 von 74 (Zufall 5,3), Top 10: 4
  (Zufall 3,6). Etwas besser als „nur Stimme“ (3 von 74), aber weit unter „nur Chat“ (10).
- **Die Wertung sagt nichts voraus:** Die Quote steigt nicht mit der Wertung; die stärksten
  Stellen (Wertung ≥ 3) treffen zu 3,1 %, genau wie Zufall (3,2 %). Mehrere Gruppen gleichzeitig helfen nicht (7,5 % zu 6,9 %).
  Ein Grund: Seltene Klassen (z. B. „Screaming“ bei loupatty) haben einen Normalwert nahe 0,
  dadurch werden ihre Stellen sehr hoch gewertet – im VOD 2950868188 sind 7 der Top 8
  „Screaming“. Ob das echte Schreie oder Spiel-Ton sind, zeigt nur die Handbewertung.
- **Je Klasse:** „Screaming“ 11,6 % (Zufall 3,9 %) sieht am besten aus, beruht aber auf nur
  5 Treffern; „Shout“ liegt unter Zufall (3,7 %), Lachen knapp darüber (6,7 % zu 4,6 %),
  Keuchen 8,6 % zu 6,1 %. Jubeln kommt in diesen Streams praktisch nicht vor (4 Stellen).
  Keine Klasse ist mit diesen Mengen verlässlich besser als Zufall.
- **Rang (entschieden durch die Messung):** Unbestätigte Geräusche **hinter** den
  Chat-Reaktionen. Davor verdrängen sie Chat-Treffer (Geräusche + Chat 9 statt 11, Hybrid 39
  statt 40). Dahinter schaden sie nicht: Hybrid Top 15 bleibt bei 40 von 74, Top 10 steigt von
  32 auf 34 (2 Treffer durch Geräusche) – das ist zu wenig, um es als Gewinn zu werten.
- **Gegenproben:** Ohne Sprach-Filter ändert sich fast nichts (in Streams spricht fast immer
  jemand). Strengere Schwellen heben die Quote nur um 1 Prozentpunkt. Nach der Wahrscheinlichkeit
  des Modells sortiert wäre „nur Geräusche“ in den Top 10 so gut wie „nur Chat“ (9 statt 4),
  aber die Trefferquote steigt **nicht** mit der Wahrscheinlichkeit (0,6–0,7: 0 %,
  0,8–0,9: 11 %, 0,9–1,0: 8 %). Das sieht nach Zufall in kleinen Zahlen aus; es wurde erst
  nach der Messung ausprobiert und deshalb **nicht** übernommen. Wer es prüfen will: an
  *neuen* VODs, vorher festgelegt.
- **Laufzeit:** 53 Minuten für 39,4 Stunden Ton, im Mittel **1,3 Minuten pro VOD-Stunde**
  (CPU mit 4 Kernen, 1,2–1,5 je VOD) – etwa achtmal schneller als Whisper `small`.
- **Fazit:** Geräusche bleiben **optional** (`--sounds`) und stehen hinter dem Chat. Sie
  schaden dort nicht, helfen an diesen VODs aber nicht messbar. Für kleine Kanäle bleibt der
  größte Hebel, dass Menschen markieren (Stream-Marker, `!clip`, Clip-Links). Ob die
  Geräusch-Stellen gute, aber ungeclippte Momente sind, zeigt nur die Handbewertung der Top 8
  von VOD 2950868188 (Links im PR).
<!-- /GERAEUSCHE-BEWERTUNG -->

**Laufzeit des Klassifikators** (4 CPU-Kerne, ohne GPU, ganzes VOD, inklusive Dekodieren):
<!-- GERAEUSCHE-LAUFZEIT -->
| VOD | Ton | Geräusche | pro VOD-Stunde |
| --- | --- | --- | --- |
| 2950315771 | 4,6 h | 5,8 min | 1,3 min |
| 2952813419 | 5,0 h | 6,3 min | 1,2 min |
| 2949826630 | 6,0 h | 9,0 min | 1,5 min |
| 2945032961 | 5,2 h | 7,3 min | 1,4 min |
| 2952912774 | 4,4 h | 5,5 min | 1,3 min |
| 2950868188 | 4,1 h | 5,5 min | 1,4 min |
| 2946071240 | 5,2 h | 7,9 min | 1,5 min |
| 2952009641 | 4,9 h | 5,7 min | 1,2 min |
| **gesamt** | **39,4 h** | **53,1 min** | **1,3 min** |

Die ersten drei VODs liefen teils parallel zum Download weiterer VODs. Dazu kommen der Download
des Tons (2–3 Minuten pro VOD) und die Auswertung (wenige Sekunden mit gespeicherter Spur).
<!-- /GERAEUSCHE-LAUFZEIT -->

## Abdeckung breiter Kandidatenlisten (Vorprüfung für Bild-KI, Dezember 2026)

**Frage:** Landen echte Highlights überhaupt in einer *breiten* Kandidatenliste? Wenn ja, könnte
eine zweite Stufe (z. B. eine Bild-KI, die wenige Standbilder pro Kandidat ansieht) die Liste
später sortieren. Wenn nein, lohnt sich so eine Stufe nicht, weil die Highlights schon vorher
fehlen. Gemessen wird kostenlos und lokal, **ohne Whisper** (die Stimme war in #59 kaum besser
als Zufall und ist mit 10,5 min pro VOD-Stunde langsam).

- **Signale:** Chat-Reaktionen, Lautstärke, Geräusche (`--sounds`). Zuschauer-Clips und
  Clip-Links sind **nie** Quelle (zirkulär), Markier-Befehle im Chat (`!clip`, „clip it“)
  werden getrennt ausgewiesen.
- **Listenlänge:** N = 20, 30, 50, 75 und 100 Kandidaten pro VOD-Stunde, je Signal einzeln und
  als **Vereinigung** (reihum der beste noch freie Kandidat jedes Signals, Stellen höchstens
  20 s auseinander zählen einmal).
- **Abdeckung:** Anteil der Clip-Momente (zusammengefasste Zuschauer-Clips, ±30 s), neben denen
  mindestens ein Kandidat liegt. Zufall ist berechnet (gleich viele zufällige Zeitpunkte).
  Zusätzlich ein **Raster**: Kandidaten in festem Abstand über das ganze VOD, ganz ohne Signal.
  Es zeigt, was eine Liste dieser Länge schon allein durch ihre Dichte schafft.
- **VODs:** dieselben wie bei der [Stimme](#messung-an-echten-vods-10122026) und den
  [Geräuschen](#messung-an-echten-vods-14122026), ohne 2946071240: Dieses VOD gibt es auf Twitch
  nicht mehr (Get Videos findet es nicht, TwitchDownloader: „Invalid VOD“). Damit fehlen dessen
  28 Momente. Zuschauer-Clips wieder eingefroren (fünf Abfragen, Vereinigung nach Clip-ID):
  dieselben 46 Momente wie in #59/#60.
- **Breite Listen (nur für diese Messung, Produkt-Einstellungen unverändert):**
  - Chat: Schwellen auf 0 (`chat_min_z`, `chat_content_min_score`), also jede Reaktion ein
    Kandidat, sortiert nach Stärke (Alerts gedämpft wie im Produkt); Clip-Signale aus.
  - Lautstärke: Anstieg ab 3 dB statt 9 dB, ohne Mindestpegel, bis 120 Spitzen pro Stunde,
    sortiert nach Anstieg.
  - Geräusche: oberste 10 % statt oberstes Prozent, Mindestwert 5 % statt 20 %, sortiert nach
    Wertung.
- **Kosten der Messung:** 0 € – alles lokal (CPU mit 4 Kernen), kein KI-Anbieter aufgerufen.

<!-- ABDECKUNG-ERGEBNISSE -->
Stand: **7 von 7 VODs**, 34,2 Stunden Ton, **46 Momente**. Zelle = gefundene Momente (Anteil); in Klammern die Zahl der Kandidaten, wenn ein Signal weniger Stellen liefert, als N verlangt.

| N pro Stunde | Chat-Reaktionen | Lautstärke | Geräusche | **Vereinigung** | Raster (ohne Signal) | Zufall |
| --- | --- | --- | --- | --- | --- | --- |
| 10 (zusätzlich) | 19 (41 %) (323 statt 344) | 14 (30 %) | 14 (30 %) | 17 (37 %) | 14 (30 %) | 9,7 (21 %) |
| 20 | 21 (46 %) (511 statt 686) | 19 (41 %) | 23 (50 %) | 28 (61 %) | 18 (39 %) | 17,3 (38 %) |
| 30 | 22 (48 %) (576 statt 1028) | 25 (54 %) | 28 (61 %) (1014 statt 1028) | 34 (74 %) | 36 (78 %) | 23,2 (50 %) |
| 50 | 23 (50 %) (606 statt 1712) | 34 (74 %) | 36 (78 %) (1496 statt 1712) | 36 (78 %) | 46 (100 %) | 31,6 (69 %) |
| 75 | 23 (50 %) (606 statt 2566) | 44 (96 %) | 42 (91 %) (1924 statt 2566) | 44 (96 %) | 46 (100 %) | 37,9 (82 %) |
| 100 | 23 (50 %) (606 statt 3420) | 46 (100 %) | 43 (93 %) (2035 statt 3420) | 46 (100 %) (3408 statt 3420) | 46 (100 %) | 41,4 (90 %) |

Markier-Befehle im Chat (`!clip`, `!mark`, „clip it“, getrennt, nicht in der Vereinigung): 5 Stellen, 4 von 46 Momenten.

Pro VOD (N = 50 pro Stunde; Chat = alle Chat-Stellen):

| VOD | Dauer | Momente | Chatter/Min. | Chat-Stellen | Chat | Lautstärke | Geräusche | Vereinigung | Raster | Zufall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2952813419 | 5,0 h | 16 | 2,0 | 50 | 10 | 14 | 11 | 12 | 16 | 11,3 |
| 2952912774 | 4,4 h | 9 | 3,0 | 112 | 4 | 6 | 6 | 7 | 9 | 6,3 |
| 2950315771 | 4,6 h | 8 | 0,0 | 26 | 0 | 6 | 7 | 5 | 8 | 5,1 |
| 2949826630 | 6,0 h | 5 | 1,0 | 79 | 2 | 2 | 5 | 4 | 5 | 3,6 |
| 2950868188 | 4,1 h | 4 | 2,0 | 153 | 4 | 2 | 4 | 4 | 4 | 2,5 |
| 2952009641 | 4,9 h | 3 | 2,0 | 89 | 2 | 3 | 2 | 3 | 3 | 2,2 |
| 2945032961 | 5,2 h | 1 | 2,0 | 97 | 1 | 1 | 1 | 1 | 1 | 0,7 |
<!-- /ABDECKUNG-ERGEBNISSE -->

So sind die Zahlen zu lesen:

<!-- ABDECKUNG-BEWERTUNG -->
- **Bei N ≈ 50 pro Stunde ist die Hälfte erreicht, aber kaum mehr als Zufall.** Die Vereinigung
  findet 36 von 46 Momenten (78 %), gleich viele zufällige Stellen 31,6 (69 %). Der Grund: Bei
  50 Kandidaten pro Stunde liegt im Schnitt alle 72 s einer, und ein Clip-Moment ist mit ±30 s
  etwa 90 s breit. Da trifft fast jede Liste.
- **Ein Raster ohne jedes Signal ist besser als die Vereinigung:** ab 30 pro Stunde 36 statt 34,
  ab 50 pro Stunde alle 46 Momente. Die Signale verteilen ihre Kandidaten ungleichmäßig (Stellen
  ballen sich), das Raster lässt keine Lücke. Pro Kandidat sind die Signale kaum besser als
  Zufall: 63 von 1712 Kandidaten der Vereinigung (3,7 %) liegen neben einem Clip-Moment, eine
  zufällige Stelle zu 3,1 %.
- **Nur bei kurzen Listen helfen die Signale etwas:** N = 10 pro Stunde: Vereinigung 17, Zufall
  9,7, Raster 14; N = 20 pro Stunde: 28, Zufall 17,3, Raster 18. Das ist das 1,6- bis 1,8-Fache
  des Zufalls, findet aber höchstens 61 % der Momente.
- **Chat:** Selbst ohne jede Schwelle gibt es in diesen kleinen Chats nur 606 Chat-Reaktionen in
  34 Stunden (etwa 18 pro Stunde, ein VOD ohne aktiven Chat nur 26). Sie treffen 23 von 46
  Momenten, Zufall für gleich viele Stellen 13,5. Der Chat ist pro Stelle das stärkste Signal,
  aber er ist schnell aufgebraucht.
- **Lautstärke und Geräusche** füllen die langen Listen. Sie liegen nur wenige Momente über dem
  Zufall (N = 50: 34 bzw. 36 zu 31,6). Geräusche liefern bei manchen VODs nicht genug Stellen
  (1496 statt 1712 bei N = 50).
- **Markier-Befehle** (`!clip`, `!mark`, „clip it“): nur 5 Stellen in 7 VODs, 4 davon an einem
  Clip-Moment. Wo sie vorkommen, treffen sie fast immer, aber sie sind selten. Sie sind getrennt
  gezählt, weil `!clip` oft selbst einen Zuschauer-Clip erzeugt (teilweise zirkulär).
- **Grenze der Messung:** 46 Momente aus 7 VODs, davon 16 aus einem VOD. Zuschauer-Clips
  decken nicht alle guten Momente ab. Das gelöschte VOD 2946071240 (28 Momente) fehlt.

**Lohnt sich ein Test mit Bild-KI als zweite Stufe nach dieser Vorauswahl? Nein, nicht in
dieser Form.** Die Faustregel verlangt bei N ≈ 50 pro Stunde *deutlich* über Zufall und
mindestens etwa die Hälfte. Die Hälfte ist erreicht (78 %), deutlich über Zufall nicht (69 %),
und ein Raster ohne Signal schafft 100 %. Die Vorauswahl aus Chat, Lautstärke und Geräuschen
grenzt bei dieser Breite also nichts Nützliches ein. Eine Bild-KI dahinter wäre in Wahrheit der
eigentliche Detektor, und dann kann sie das VOD auch gleich im Raster ansehen.

Was daraus folgt (Entscheidung beider Entwickler, nicht gebaut):

- Wenn Bild-KI getestet werden soll, dann **als Raster-Test**: z. B. alle 60–72 s ein Kandidat
  mit 4 Standbildern, die KI wählt die besten 15 pro VOD aus. Gemessen wie bisher (Top 15 gegen
  Zuschauer-Clips, Zufall daneben). Ob eine Bild-KI auf 4 Standbildern Highlights erkennt, sagt
  diese Messung **nicht**; das wäre die eigentliche Frage des Tests.
- Die Vorauswahl selbst bringt nur bei kurzen Listen (10–20 pro Stunde) etwas. Dafür verliert sie
  40–60 % der Momente, bevor eine zweite Stufe sie sehen kann.
- Für kleine Kanäle bleibt der größte Hebel, dass Menschen markieren (Stream-Marker, `!clip`).

**Grobe Kostenschätzung für Stufe 2** (nur gerechnet, kein Anbieter aufgerufen): 50 Kandidaten
pro VOD-Stunde, je 4 Standbilder plus etwa 300 Token Text (Anweisung, Chat-Auszug) und etwa
100 Token Antwort. Bild-Token nach der Faustformel der Anthropic-Doku (Breite × Höhe / 750):
512 × 288 px ≈ 200 Token, 512 × 512 px ≈ 350 Token. Damit pro Kandidat etwa 1100 bzw. 1700 Token
Eingabe.

| Modell (Preis pro 1 Mio. Token Eingabe/Ausgabe) | pro VOD-Stunde, 512 × 288 | pro VOD-Stunde, 512 × 512 | Test an diesen 34 Stunden (512 × 288) |
| --- | --- | --- | --- |
| Claude Haiku 5.5 (0,10 $ / 0,50 $) | etwa 0,01 $ | etwa 0,01 $ | etwa 0,30 $ |
| Claude Sonnet 5.5 (2 $ / 10 $) | etwa 0,16 $ | etwa 0,22 $ | etwa 5,50 $ |
| Claude Opus 5.5 (4 $ / 20 $) | etwa 0,32 $ | etwa 0,44 $ | etwa 11 $ |

Über die Batch-API kostet alles die Hälfte (Ergebnis dauert dann bis zu 24 Stunden). Preise laut
Preisliste vom November 2026; Preise und Bild-Token-Formel vor einem echten Test auf der
Anbieterseite prüfen. Andere Anbieter wurden nicht verglichen. Kostenlos wäre ein lokales
Bildmodell über Ollama, ungetestet und auf einer CPU vermutlich langsam. Dazu kommt: Für
Standbilder braucht es das Video, nicht nur den Ton (bei 480p grob 0,5–1 GB pro Stunde Download).
<!-- /ABDECKUNG-BEWERTUNG -->

**Laufzeit** (4 CPU-Kerne, ohne GPU): Download von Chat und Ton mit TwitchDownloaderCLI 1.56.7
etwa 1–2 Minuten pro VOD. Geräusche 314–714 s pro VOD (1,2–2,4 min pro VOD-Stunde; das erste VOD
lief parallel zu den Downloads). Lautstärke unter 2 Minuten pro VOD. Die Auswertung selbst dauert
unter 1 Sekunde.

## KI-Stufe (optional)

Mit `--ai` sieht sich ein Sprachmodell **nur die besten Kandidaten** an (Standard 8,
höchstens 10). Pro Kandidat bekommt es das Fenster ±15 s um den Clip:

- den **Chat-Auszug** (ohne Pseudonyme, ohne Bots und Befehle, höchstens 40 Zeilen),
- mit `--transcribe` zusätzlich das **Transkript** des Streamers, lokal mit Whisper erstellt.

Es antwortet mit: clipwürdig ja/nein, Sicherheit, genauer Schnitt, **Titel**, **Hook**
(erste Texteinblendung), **Caption** und bis zu 5 Hashtags. Clipwürdige Kandidaten
rücken nach vorn, der Export schneidet nach dem KI-Vorschlag, der Bericht zeigt alle Texte.

Die Antwort wird streng geprüft: Der Schnitt bleibt im Fenster und zwischen 12 und 60 s,
Texte werden gekürzt und bereinigt. Chat und Transkript gelten als fremde Daten – das
Modell soll Anweisungen darin ignorieren, und seine Antwort wird nur als Daten verwendet.
Scheitert ein Kandidat (keine gültige Antwort), bleibt er unverändert; ist der Server nicht
erreichbar, läuft die Analyse ohne KI weiter.

### Kostenlos auf dem eigenen Rechner (Standard)

1. **Ollama** installieren: <https://ollama.com> → Download, danach läuft es im Hintergrund.
2. Ein Modell laden (einmalig, etwa 4,7 GB):
   ```powershell
   ollama pull qwen2.5:7b
   ```
   Für schwächere Rechner: `qwen2.5:3b` und `--ai-model qwen2.5:3b`.
3. Optional für Transkripte: `python -m pip install -e ".[whisper]"`. Das Whisper-Modell
   (Standard `small`) wird beim ersten Mal automatisch geladen.
4. Auswerten:
   ```powershell
   python -m streaming_agents.clip_hunter analyze --video vod.mp4 --chat chat.jsonl `
       --twitch-video 2345678901 --ai --transcribe --report bericht.html `
       --export-dir clips --vertical
   ```

Ohne Grafikkarte braucht ein 7B-Modell je Kandidat grob eine halbe bis zwei Minuten.

### Anderer Anbieter (kostet Geld)

Jede OpenAI-kompatible Schnittstelle funktioniert (LM Studio, OpenRouter, OpenAI …).
Einstellung nur über Umgebungsvariablen, nie in Dateien im Repo:

| Variable | Bedeutung | Standard |
| --- | --- | --- |
| `SGE_CLIP_AI_BASE_URL` | Adresse der Schnittstelle (entfernt nur mit `https://`) | `http://localhost:11434/v1` |
| `SGE_CLIP_AI_MODEL` | Modellname (oder `--ai-model`) | `qwen2.5:7b` |
| `SGE_CLIP_AI_API_KEY` | Schlüssel, falls der Anbieter einen verlangt | – |
| `SGE_CLIP_AI_TIMEOUT` | Wartezeit je Anfrage in Sekunden | 180 |

Pro VOD gehen höchstens 10 Anfragen mit je grob 1.500 Eingabe- und bis zu 700
Ausgabe-Token raus. Bei kleinen Modellen ist das meist ein Bruchteil eines Cents bis
wenige Cent pro VOD – die aktuellen Preise des Anbieters vorher prüfen.
**Datenschutz:** Bei einem entfernten Anbieter verlassen Chat-Auszüge (und Transkripte)
den Rechner. Der Clip Hunter weist vor dem Start darauf hin.

### Was die KI-Stufe (noch) nicht kann

- Sie sieht **kein Bild**. Rein visuelle Momente beurteilt sie nur über Chat und Sprache.
- Ihr Nutzen ist noch nicht an echten Streams gemessen, weil dafür VODs mit Ton nötig sind
  (der LIGHTOR-Datensatz enthält nur Chat). Erst echte Tests zeigen, ob sie die Auswahl
  wirklich verbessert. Bis dahin: Titel und Schnitt als Vorschlag sehen.
