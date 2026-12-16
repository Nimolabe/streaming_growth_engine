# Community: Twitch-Zahlen verknüpfter Mitglieder

Stand: 30.11.2026. Grundlage für den „Streamer der Woche“.

## Überblick

1. **Verknüpfen (Website, `profil.html`):** Ein angemeldetes Mitglied stimmt im eigenen Profil
   zu und meldet sich bei Twitch an (OAuth Implicit Grant Flow, keine Scopes, `state` gegen CSRF,
   `force_verify`). Mit dem Token wird **einmal** Get Users aufgerufen, danach wird das Token bei
   Twitch widerrufen. Gespeichert wird nur
   `twitchLinks/<uid> = {twitchId, login, displayName, linkedAt}`. Code: `js/twitch-link.js`,
   `js/twitch-profile.js`, Client-ID in `js/twitch-config.js` (öffentlich).
2. **Sammeln (GitHub-Workflow `.github/workflows/twitch-stats.yml`):**
   - alle 15 Minuten `collect`: Get Streams für alle verknüpften Twitch-IDs (bis 100 pro
     Anfrage) → live ja/nein, Zuschauer, Kategorie. Pro Woche werden nur Summen fortgeschrieben.
   - montags `weekly`: Get Videos (`type=archive`, VODs vergangener Streams) der beendeten
     Woche + Stichproben → Wochenauswertung `summary`.
3. **Anzeigen:** Karte „Deine Woche auf Twitch“ im eigenen Profil.

## Datenbank

| Pfad | Inhalt | Lesen | Schreiben |
| --- | --- | --- | --- |
| `admins/<uid>` | `true` | nur der Nutzer selbst | niemand (nur Firebase-Konsole) |
| `twitchLinks/<uid>` | `{twitchId, login, displayName, linkedAt}` | Nutzer selbst, Admins | Nutzer selbst |
| `twitchStats/<uid>/<JJJJ-Www>` | Summen + `summary` | Nutzer selbst, Admins | Workflow (Dienstkonto); Nutzer nur löschen |

Ein Wochen-Knoten (ISO-Woche in deutscher Zeit, Europe/Berlin):

```json
{
  "samples": 672, "liveSamples": 16, "viewerSum": 80, "viewerMax": 9,
  "sessions": 2, "wasLive": false, "days": {"1": 8, "3": 8},
  "categories": {"27471": {"name": "Minecraft", "samples": 16}},
  "updatedAt": 1764500000000,
  "summary": {
    "week": "2026-W48", "daysStreamed": 3, "streams": 2, "hours": 3.5,
    "avgViewers": 5.0, "maxViewers": 9, "regularity": 6, "regularityWeeks": 3,
    "growthPct": 66.7, "growthBaseWeeks": 2, "gambling": false, "gamblingShare": 0.0,
    "topCategory": {"id": "27471", "name": "Minecraft"}, "source": "videos+samples",
    "samples": 672, "liveSamples": 16, "computedAt": 1764560000000
  }
}
```

Keine Chats, keine Videos, keine Titel, kein Token. Zahlen ohne Verknüpfung löscht jeder Lauf,
Wochen älter als 8 Wochen löscht die Wochenauswertung. „Verknüpfung lösen“ löscht
`twitchLinks/<uid>` und `twitchStats/<uid>` in einem Schritt.

## Kennzahlen pro Woche

| Kennzahl | Berechnung |
| --- | --- |
| Tage mit Stream | Wochentage (Ortszeit) mit VOD-Start oder Live-Stichprobe |
| Streams | Anzahl VODs; ohne VODs: zusammenhängende Live-Stichproben |
| Stunden | Summe der VOD-Dauern; ohne VODs: Live-Stichproben × 15 Min. (Schätzung) |
| Ø / höchste Zuschauer | aus den Live-Stichproben |
| Wachstum in % | Ø Zuschauer gegenüber dem Schnitt der bis zu 3 Vorwochen (nur Wochen mit Ø > 0) |
| Regelmäßigkeit | Tage mit Stream in den letzten 4 Wochen (diese + 3 Vorwochen, 0–28) |
| Meistgestreamte Kategorie | Kategorie mit den meisten Live-Stichproben |
| Glücksspiel | `true`, wenn mehr als die Hälfte der Live-Stichproben der letzten 4 Wochen in einer Kategorie aus `category_check/gambling.py` liegt; solche Kanäle kommen nie in die Vorauswahl |

### Warum keine Follower-Zahlen?

Geprüft am 30.11.2026 in der offiziellen Twitch-Doku (API Reference → Channels →
„Get Channel Followers“, Abschnitt „Authorization“): *„Requires one of the following: A user
access token that includes the moderator:read:followers scope. The User ID in the access token
must … match the broadcaster_id … [or] be a moderator …“.* Ein App-Token ist dort nicht
aufgeführt. Unser Workflow hat nur ein App-Token (Client Credentials), und die Verknüpfung
speichert bewusst kein Nutzer-Token. Darum werden keine Follower gesammelt; „Wachstum“ misst
stattdessen die Ø Zuschauer.

Ebenfalls in der offiziellen Doku geprüft: Get Users, Get Streams und Get Videos erlauben ein
App-Token; Get Streams nimmt bis zu 100 `user_id`; `type=archive` sind „On-demand videos (VODs)
of past streams“; bei HTTP 429 nennt `Ratelimit-Reset` (Unix-Zeit) den Zeitpunkt, ab dem wieder
angefragt werden darf.

## Grenzen (ehrlich)

- **Nicht fälschungssicher:** Ohne eigenen Server kann ein Nutzer per Hand eine fremde
  Twitch-ID unter seiner uid speichern (die Regeln prüfen nur das Format). Admins prüfen vor
  jeder Auswahl selbst (z. B. Link zum Profil im Twitch-Kanal).
- **Stichproben:** GitHub startet geplante Läufe oft verspätet und lässt bei hoher Last einzelne
  aus. Stunden aus Stichproben sind deshalb Schätzungen; Ø Zuschauer bleibt aussagekräftig.
- **VODs:** Nur wenn der Streamer „Vergangene Übertragungen speichern“ eingeschaltet hat.
- **Geplante Workflows** laufen nur auf `main` und werden in öffentlichen Repos nach 60 Tagen
  ohne Commit von GitHub pausiert.
- Twitch empfiehlt inzwischen den Authorization Code Flow mit PKCE statt des Implicit Grant
  Flow. Wir nutzen bewusst den einfachen Implicit Grant (Token wird sofort widerrufen); ein
  Umstieg auf PKCE ist möglich, ohne das Datenmodell zu ändern.

## Befehle

```bash
cd agents
python -m pip install -e ".[community]"
python -m streaming_agents.community check papaplatte trymacs   # echter Test, nur Ausgabe
python -m streaming_agents.community collect                     # braucht alle drei Secrets
python -m streaming_agents.community weekly --week 2026-W48
```

Umgebungsvariablen: `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`, `FIREBASE_SERVICE_ACCOUNT`
(Inhalt der JSON-Schlüsseldatei), optional `FIREBASE_DATABASE_URL`. Mit
`--skip-without-secrets` endet `collect`/`weekly` ohne Fehler, wenn etwas fehlt.

## Einrichten (nur Menschen)

1. **Twitch-Entwicklerkonsole** (https://dev.twitch.tv/console/apps → App → „Verwalten“):
   unter „OAuth-Redirect-URLs“ `https://nimolabe.github.io/streaming_growth_engine/profil.html`
   hinzufügen (für lokale Tests zusätzlich `http://localhost:8000/profil.html`), speichern.
   Für die Seite „Marker setzen“ zusätzlich
   `https://nimolabe.github.io/streaming_growth_engine/marker.html` eintragen (gleiche App).
2. **Firebase-Dienstkonto:** Firebase-Konsole → Zahnrad → Projekteinstellungen →
   Dienstkonten → „Neuen privaten Schlüssel generieren“ → JSON-Datei herunterladen.
3. **GitHub-Secrets** (Repository → Settings → Secrets and variables → Actions → New
   repository secret): `FIREBASE_SERVICE_ACCOUNT` = kompletter Inhalt der JSON-Datei,
   `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`. Die JSON-Datei danach lokal löschen.
4. **Regeln veröffentlichen:** Realtime Database → Regeln → Inhalt von `database.rules.json`
   einfügen → Veröffentlichen.
5. **Admin eintragen:** Realtime Database → Daten → `+` an der Wurzel → Schlüssel `admins`,
   darin Schlüssel = eigene uid (Authentication → Nutzer → Spalte „Nutzer-UID“), Wert `true`
   (Typ boolean).

## Streamer der Woche (Teil B)

| Pfad | Inhalt | Lesen | Schreiben |
| --- | --- | --- | --- |
| `nominations/<woche>/<uid>` | `{profilUid, grund ≤ 200, createdAt}` | Nutzer selbst, Admins | Nutzer selbst; nicht sich selbst; Profil muss existieren |
| `sotwOptIn/<uid>` | `{optIn: true, updatedAt}` (Zustimmung; Ausschalten löscht den Eintrag) | Nutzer selbst, Admins | Nutzer selbst |
| `streamerOfWeek/<woche>` | `{profilUid, twitchLogin, grund, kategorie?, chosenAt}` | alle | nur Admins, nur mit Zustimmung von `profilUid`; die ausgewählte Person darf ihren Eintrag löschen |

- **Zustimmung (seit dem PR „Impressum und Datenschutz“):** Im eigenen Profil gibt es den
  Schalter „Ich möchte als Streamer der Woche infrage kommen …“, standardmäßig aus. Nur wer ihn
  einschaltet, erscheint auf der Admin-Seite; alle anderen nur als Zahl „Ohne Zustimmung“.
  Die Admin-Seite liest `twitchStats` nur für Mitglieder mit Zustimmung. Ausschalten entfernt
  auch die eigenen Einträge aus `streamerOfWeek` (Startseite, Abzeichen).

- **Vorschlagen:** Auf fremden Profilen (angemeldet) „Als Streamer der Woche vorschlagen“ mit
  Grund. Pro Woche zählt genau ein Vorschlag (Schlüssel = eigene uid), ändern und zurückziehen
  geht jederzeit. Die Woche ist die aktuelle ISO-Woche in deutscher Zeit.
- **Admin-Seite `admin.html`** (nicht verlinkt): Woche wählen (Standard: letzte Woche),
  Vorauswahl nach Punktzahl mit allen Kennzahlen, Vorschlägen und Gründen, Hinweis auf
  Profil-Vollständigkeit und Kanal-Link. Auswahl mit öffentlicher Begründung speichern.
- **Punktzahl** (`js/sotw-config.js`, einstellbar): Regelmäßigkeit 35 % (Tage in 4 Wochen ÷ 28),
  Wachstum 30 % (Ø Zuschauer in %, −50 … +100 % linear), Vorschläge 20 % (÷ meiste Vorschläge
  der Woche), Ø Zuschauer 15 % (logarithmisch). Ergebnis 0–100 Punkte, nur als Sortierhilfe.
- **Startseite:** Bereich „Streamer der Woche“ mit Name, Twitch-Link, Kategorie, Begründung,
  Profil-Link und einem Satz zur Auswahl. Sichtbar nur, wenn die Auswahl höchstens 2 Wochen alt
  ist. Im Profil des Gewinners steht das Abzeichen „Streamer der Woche (KW xx)“.
