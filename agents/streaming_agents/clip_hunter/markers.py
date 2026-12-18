"""Markierungen: Stellen, die Menschen selbst als clipwürdig markiert haben (Strategie „Hybrid“).

Messungen an kleinen Streams (Dezember 2026) zeigten: Weder Chat-Menge noch Lautstärke finden
dort verlässlich gute Stellen – verlässlich waren nur Stellen, die Menschen markiert hatten.
Darum sind Markierungen das Hauptsignal. Die Rangfolge der Quellen:

1. ``streamer_marker`` – Stream-Marker, die der Streamer (oder ein Editor) gesetzt hat,
2. ``viewer_clip`` – Clips, die Zuschauer aus dem VOD erstellt haben,
3. ``chat_command`` – Markier-Befehle im Chat (``!mark``, ``!highlight``, ``!clip``),
   „clip it“ und gepostete Clip-Links dieses Kanals,
4. ``voice`` – Reaktionen in der Stimme des Streamers (Teil 2) und ``sound`` – Geräusche des
   Streamers wie Lachen und Schreien (Klassifikator für Audio-Events),
5. Chat-Reaktionen und Lautstärke (nur noch schwache Zusatzsignale).

Stimme und Geräusche stehen nur vor den Chat-Reaktionen, wenn der Chat sie bestätigt (siehe
``hybrid.py``); allein waren beide an echten VODs kaum besser als Zufall.

Ein Marker wird meist *nach* dem Moment gesetzt. Darum reicht das Schnittfenster eines Markers
standardmäßig 45 s zurück und 10 s nach vorn; Zuschauer-Clips behalten ihren eigenen Zeitraum.

Marker der Website „Marker setzen“ (``marker.html``) tragen die Beschreibung „SGE <Sekunden>“,
z. B. „SGE 90“: Der Streamer hat dort die Clip-Länge gewählt (30, 60, 90, 120 oder 300 s). Dann
reicht das Fenster genau so weit zurück (bis ``mark_after_seconds`` nach dem Marker), und die
Höchstlänge beim Zusammenfassen wächst mit. „SGE“ ohne Zahl (ältere Marker) und andere
Beschreibungen nutzen das Standardfenster.
"""
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from .models import ChatLog, HuntSettings, MarkEvidence, MarkSource
from .reactions import clip_signal

# Clip-Längen, die die Website „Marker setzen“ anbietet (muss zu js/marker-core.js passen).
WEBSITE_CLIP_SECONDS: tuple[int, ...] = (30, 60, 90, 120, 300)
_WEBSITE_DESCRIPTION = re.compile(r"SGE ([1-9][0-9]{0,2})")


def website_clip_seconds(description: str | None) -> int | None:
    """Gewählte Clip-Länge aus der Marker-Beschreibung „SGE <Sekunden>“ – sonst ``None``.

    Nur genau „SGE“, ein Leerzeichen und einer der erlaubten Werte zählt; alles andere
    (auch „SGE“ ohne Zahl, „SGE 45“ oder „sge 90“) nutzt das Standardfenster.
    """
    match = _WEBSITE_DESCRIPTION.fullmatch((description or "").strip())
    if not match:
        return None
    seconds = int(match.group(1))
    return seconds if seconds in WEBSITE_CLIP_SECONDS else None


def format_clip_length(seconds: float) -> str:
    """„30 s“, „1 min“, „1:30 min“, „2 min“, „5 min“ (gleich auf Deutsch und Englisch)."""
    total = max(0, round(seconds))
    if total < 60:
        return f"{total} s"
    minutes, rest = divmod(total, 60)
    return f"{minutes}:{rest:02d} min" if rest else f"{minutes} min"


# Kleinere Zahl = höherer Rang.
SOURCE_RANK: dict[str, int] = {"streamer_marker": 0, "viewer_clip": 1, "chat_command": 2,
                               "voice": 3, "sound": 3, "chat": 4, "audio": 5}
# Wertung (0–1) je Quelle: Untergrenze und Obergrenze. So bleibt die Rangfolge auch in den
# Zahlen sichtbar (ein Stream-Marker hat immer mindestens 90).
SCORE_RANGE: dict[str, tuple[float, float]] = {
    "streamer_marker": (0.90, 1.00),
    "viewer_clip": (0.80, 0.89),
    "chat_command": (0.45, 0.79),
    "voice": (0.30, 0.59),
    "sound": (0.30, 0.59),
}
_MARK_COMMAND = re.compile(
    r"^!(mark|marker|markieren|highlight|highlights|clip|clipit|clipthat|moment)\b",
    re.IGNORECASE)

Role = Literal["streamer", "mod", "viewer", "bot"]

ORIGIN_LABELS = {
    "de": {"streamer_marker": "von dir markiert", "viewer_clip": "von Zuschauern geclippt",
           "chat_command": "im Chat markiert", "voice": "deine Stimme",
           "sound": "Geräusche", "chat": "Chat-Reaktion", "audio": "Lautstärke"},
    "en": {"streamer_marker": "marked by you", "viewer_clip": "clipped by viewers",
           "chat_command": "marked in chat", "voice": "your voice",
           "sound": "sounds", "chat": "chat reaction", "audio": "loudness"},
}


class Mark(BaseModel):
    """Eine einzelne Markierung. Zeiten in Sekunden ab VOD-Beginn.

    ``at_seconds``: Wann markiert wurde (Marker-Position, Zeit der Chat-Nachricht, Ende eines
    Zuschauer-Clips). ``start_seconds``/``end_seconds`` nur, wenn der Zeitraum bekannt ist
    (Zuschauer-Clips); sonst gilt das Fenster aus den Einstellungen.
    """

    source: MarkSource
    kind: str = Field(max_length=20, description="marker, clip, command, call, link, voice …")
    at_seconds: float = Field(ge=0)
    start_seconds: float | None = Field(default=None, ge=0)
    end_seconds: float | None = Field(default=None, gt=0)
    role: Role | None = None
    user: str | None = Field(default=None, max_length=64, description="Pseudonym")
    description: str = Field(default="", max_length=140)
    views: int = Field(default=0, ge=0)
    strength: float = Field(default=0.5, ge=0, le=1,
                            description="Nur für Stimme: Stärke der Reaktion")
    clip_seconds: int | None = Field(
        default=None, description="Auf der Website gewählte Clip-Länge (nur Stream-Marker "
                                  "mit Beschreibung „SGE <Sekunden>“)")


def marks_from_stream_markers(markers: list[dict]) -> list[Mark]:
    """Stream-Marker aus Get Stream Markers (Felder ``position_seconds``, ``description``)."""
    marks = []
    for item in markers:
        try:
            position = float(item["position_seconds"])
        except (KeyError, TypeError, ValueError):
            continue
        if position < 0:
            continue
        description = str(item.get("description") or "")[:140]
        marks.append(Mark(source="streamer_marker", kind="marker", at_seconds=position,
                          role="streamer", description=description,
                          clip_seconds=website_clip_seconds(description)))
    return marks


def marks_from_viewer_clips(clips) -> list[Mark]:
    """Zuschauer-Clips (``ViewerClip``) als Markierungen mit eigenem Zeitraum."""
    return [Mark(source="viewer_clip", kind="clip", at_seconds=clip.vod_offset + clip.duration,
                 start_seconds=clip.vod_offset, end_seconds=clip.vod_offset + clip.duration,
                 role="viewer", description=clip.title[:140], views=clip.view_count)
            for clip in clips]


def _role(message) -> Role:
    if message.broadcaster:
        return "streamer"
    if message.mod:
        return "mod"
    if message.bot:
        return "bot"
    return "viewer"


def chat_marks(log: ChatLog, settings: HuntSettings, vod_start: float,
               duration_seconds: float | None = None) -> list[Mark]:
    """Markier-Befehle, „clip it“ und Clip-Links dieses Kanals aus einem Chat-Mitschnitt.

    Funktioniert ohne Anmeldung, auch mit TwitchDownloader-Dateien. Mit
    ``chat_clip_signals=False`` zählen nur reine Markier-Befehle (``!mark``, ``!highlight``),
    nicht ``!clip``, „clip it“ oder Clip-Links (ehrlicher Vergleich mit Zuschauer-Clips).
    """
    shift = settings.chat_offset_seconds - vod_start
    limit = duration_seconds + 60 if duration_seconds else float("inf")
    channel = log.header.channel
    marks: list[Mark] = []
    for message in log.messages:
        if message.kind != "message":
            continue
        second = message.ts + shift
        if second < 0 or second > limit:
            continue
        text = message.text.strip()
        if not text:
            continue
        role = _role(message)
        command = _MARK_COMMAND.match(text)
        if command:
            name = command.group(1).casefold()
            is_clip = name.startswith("clip")
            if role == "bot" or (is_clip and not settings.chat_clip_signals):
                continue
            marks.append(Mark(source="chat_command", kind="clip_command" if is_clip
                              else "command", at_seconds=second, role=role, user=message.user))
            continue
        if not settings.chat_clip_signals:
            continue
        signal = clip_signal(text, channel)
        if signal == "link":
            # Clip-Bot oder „Clip created“: gerade erst erstellt; sonst wurde der Clip einige
            # Zeit vor dem Posten erstellt.
            immediate = message.bot or message.broadcaster or "created" in text.casefold()
            delay = 5.0 if immediate else max(0.0, settings.chat_clip_link_lag_seconds - 25)
            marks.append(Mark(source="chat_command", kind="link",
                              at_seconds=max(0.0, second - delay), role=role, user=message.user))
        elif signal == "call" and role != "bot":
            marks.append(Mark(source="chat_command", kind="call", at_seconds=second, role=role,
                              user=message.user))
    return marks


def mark_window(mark: Mark, settings: HuntSettings, *,
                chosen: bool = True) -> tuple[float, float]:
    """Schnittfenster einer Markierung. ``chosen=False`` ignoriert eine auf der Website
    gewählte Clip-Länge (nur zum Erkennen desselben Moments)."""
    if mark.start_seconds is not None and mark.end_seconds is not None:
        return mark.start_seconds, mark.end_seconds
    if chosen and mark.clip_seconds:
        # Länge vom Streamer gewählt: so weit zurück, wie gewünscht.
        return (max(0.0, mark.at_seconds - mark.clip_seconds),
                mark.at_seconds + settings.mark_after_seconds)
    if mark.source in {"voice", "sound"}:
        # Stimme und Geräusche reagieren fast sofort – wie bei Chat und Lautstärke.
        return (max(0.0, mark.at_seconds - settings.pre_roll_seconds),
                mark.at_seconds + settings.post_roll_seconds)
    return (max(0.0, mark.at_seconds - settings.mark_before_seconds),
            mark.at_seconds + settings.mark_after_seconds)


@dataclass
class MarkGroup:
    """Mehrere Markierungen desselben Moments."""

    marks: list[Mark]
    start: float
    end: float
    anchor: float
    source: MarkSource
    score: float
    evidence: list[MarkEvidence] = field(default_factory=list)

    @property
    def rank_key(self) -> tuple[int, float, float]:
        return SOURCE_RANK[self.source], -self.score, self.anchor


def _same_moment(group: list[Mark], mark: Mark, settings: HuntSettings) -> bool:
    # Mit dem Standardfenster: Ein gewählter 5-Minuten-Clip soll nicht alle Markierungen der
    # letzten 5 Minuten zu einem Moment verschlucken.
    start, end = mark_window(mark, settings, chosen=False)
    for other in group:
        if abs(other.at_seconds - mark.at_seconds) <= settings.mark_merge_seconds:
            return True
        other_start, other_end = mark_window(other, settings, chosen=False)
        overlap = min(end, other_end) - max(start, other_start)
        if overlap > 0.5 * min(end - start, other_end - other_start):
            return True
    return False


def _chat_command_strength(marks: list[Mark]) -> float:
    """Streamer/Mods zählen stark, einzelne Zuschauer schwach, ab 2 Zuschauern stärker."""
    staff = sum(1 for mark in marks if mark.role in {"streamer", "mod"})
    viewers = {mark.user for mark in marks if mark.role == "viewer" and mark.user}
    links = sum(1 for mark in marks if mark.kind == "link")
    commands = sum(1 for mark in marks if mark.kind in {"command", "clip_command"}
                   and mark.role == "viewer")
    if staff:
        base = 0.85
    elif links:
        base = 0.70
    elif len(viewers) >= 2:
        base = 0.60
    elif commands:
        base = 0.35
    else:
        base = 0.20
    extra = 0.06 * max(0, len(viewers) - (2 if len(viewers) >= 2 else 1)) + 0.05 * max(
        0, links - 1) + 0.05 * max(0, staff - 1)
    return min(1.0, base + extra)


def _source_strength(source: str, marks: list[Mark]) -> float:
    if source == "streamer_marker":
        return min(1.0, 0.5 + 0.25 * len(marks))
    if source == "viewer_clip":
        views = sum(mark.views for mark in marks)
        return min(1.0, 0.3 * len(marks) + 0.1 * min(4, views / 25))
    if source == "chat_command":
        return _chat_command_strength(marks)
    return max((mark.strength for mark in marks), default=0.0)


def _evidence(source: str, marks: list[Mark]) -> MarkEvidence:
    roles = sorted({mark.role for mark in marks if mark.role})
    kinds = sorted({mark.kind for mark in marks})
    users = {mark.user for mark in marks if mark.user}
    description = next((mark.description for mark in marks if mark.description), "")
    chosen = max((mark.clip_seconds for mark in marks if mark.clip_seconds), default=None)
    return MarkEvidence(source=source, count=len(marks), people=len(users) or None,
                        roles=roles, kinds=kinds, description=description,
                        clip_seconds=chosen,
                        at_seconds=round(min(mark.at_seconds for mark in marks), 1),
                        views=sum(mark.views for mark in marks))


def chosen_clip_seconds(marks: list[Mark]) -> int | None:
    """Längste auf der Website gewählte Clip-Länge dieser Markierungen (oder ``None``)."""
    return max((mark.clip_seconds for mark in marks if mark.clip_seconds), default=None)


def max_mark_seconds(marks: list[Mark], settings: HuntSettings) -> float:
    """Höchstlänge eines Clips aus Markierungen.

    Ohne gewählte Länge gilt ``mark_max_seconds`` (Standard 90 s). Hat der Streamer auf der
    Website eine Länge gewählt, gilt sie plus ``mark_after_seconds`` – sonst würde ein gewählter
    5-Minuten-Clip auf 90 s gekürzt. Mehrere Tastendrücke desselben Moments dürfen bis zu
    ``mark_merge_seconds`` mehr ergeben, nie mehr als 300 s plus ``mark_after_seconds``.
    """
    chosen = chosen_clip_seconds(marks)
    if not chosen:
        return settings.mark_max_seconds
    return (min(chosen + settings.mark_merge_seconds, max(WEBSITE_CLIP_SECONDS))
            + settings.mark_after_seconds)


def group_marks(marks: list[Mark], settings: HuntSettings,
                duration: float | None = None) -> list[MarkGroup]:
    """Fasst Markierungen desselben Moments zusammen und sortiert nach Rangfolge."""
    clusters: list[list[Mark]] = []
    for mark in sorted(marks, key=lambda item: item.at_seconds):
        if clusters and _same_moment(clusters[-1], mark, settings):
            clusters[-1].append(mark)
        else:
            clusters.append([mark])

    groups = []
    for cluster in clusters:
        by_source: dict[str, list[Mark]] = {}
        for mark in cluster:
            by_source.setdefault(mark.source, []).append(mark)
        best = min(by_source, key=lambda source: SOURCE_RANK[source])
        primary = by_source[best]
        # Der Schnitt folgt der stärksten Quelle; andere Quellen dürfen ihn erweitern,
        # solange der Clip nicht zu lang wird.
        windows = [mark_window(mark, settings) for mark in primary]
        start, end = min(w[0] for w in windows), max(w[1] for w in windows)
        all_windows = [mark_window(mark, settings) for mark in cluster]
        wide_start = min(w[0] for w in all_windows)
        wide_end = max(w[1] for w in all_windows)
        longest = max_mark_seconds(primary, settings)
        # Eine gewählte Länge bleibt, wie der Streamer sie wollte: keine Erweiterung durch
        # andere Quellen.
        if not chosen_clip_seconds(primary) and wide_end - wide_start <= longest:
            start, end = wide_start, wide_end
        if end - start > longest:
            start = end - longest
        if end - start < settings.min_clip_seconds:
            end = start + settings.min_clip_seconds
        if duration is not None:
            end = min(end, duration)
            start = max(0.0, min(start, end - settings.min_clip_seconds))
        low, high = SCORE_RANGE.get(best, (0.3, 0.59))
        strength = _source_strength(best, primary)
        # Bestätigung durch weitere Quellen hebt die Wertung leicht an.
        strength = min(1.0, strength + 0.15 * (len(by_source) - 1))
        score = low + (high - low) * strength
        anchor = min(mark.at_seconds for mark in primary)
        if best == "viewer_clip":
            anchor = (start + end) / 2
        groups.append(MarkGroup(
            marks=cluster, start=round(max(0.0, start), 1), end=round(end, 1),
            anchor=round(min(max(anchor, start), end), 1), source=best, score=score,
            evidence=[_evidence(source, items) for source, items in
                      sorted(by_source.items(), key=lambda entry: SOURCE_RANK[entry[0]])]))
    groups.sort(key=lambda group: group.rank_key)
    return groups


def snap_to_pauses(start: float, end: float, levels: list[tuple[float, float]],
                   radius: float) -> tuple[float, float]:
    """Verschiebt Start und Ende um höchstens ``radius`` Sekunden in die leiseste Stelle
    (Sprechpause), damit ein Clip nicht mitten im Satz beginnt oder endet."""
    if radius <= 0 or not levels:
        return start, end

    def quietest(target: float) -> float:
        nearby = [(level, abs(second - target), second) for second, level in levels
                  if abs(second - target) <= radius]
        if not nearby:
            return target
        return min(nearby)[2]

    new_start, new_end = quietest(start), quietest(end)
    if new_end - new_start < 0.8 * (end - start):
        return start, end
    return round(max(0.0, new_start), 1), round(new_end, 1)

