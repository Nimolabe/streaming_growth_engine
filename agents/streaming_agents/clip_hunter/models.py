"""Datenmodelle des Clip Hunter (Chat + Audio).

Zeiten im Chat-Mitschnitt sind Unix-Sekunden (Server-Zeit von Twitch).
Alle Zeiten in Ergebnissen sind Sekunden ab VOD-Beginn.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CHAT_LOG_FORMAT = "sge-chat-log"
CHAT_LOG_VERSION = 1
MAX_CHAT_MESSAGES = 2_000_000

EventKind = Literal["message", "cheer", "sub", "gift", "raid", "announcement", "event"]
Category = Literal["funny", "hype", "shock", "fail", "tension", "loud", "reaction"]
ChatLevel = Literal["none", "low", "active"]
Language = Literal["de", "en"]


class ChatMessage(BaseModel):
    """Eine Chat-Zeile ohne Klarnamen: `user` ist ein Pseudonym, nur pro Mitschnitt gültig."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    ts: float = Field(gt=0, description="Unix-Zeit in Sekunden")
    user: str = Field(min_length=1, max_length=64)
    text: str = Field(default="", max_length=600)
    kind: EventKind = "message"
    bot: bool = False
    mod: bool = False
    broadcaster: bool = False
    subscriber: bool = False


class ChatLogHeader(BaseModel):
    model_config = ConfigDict(extra="ignore")

    format: Literal["sge-chat-log"] = CHAT_LOG_FORMAT
    version: Literal[1] = CHAT_LOG_VERSION
    channel: str = Field(min_length=1, max_length=40)
    started_at: float = Field(gt=0, description="Beginn des Mitschnitts, Unix-Sekunden")
    source: str = Field(default="twitch-irc", max_length=40)


class ChatLog(BaseModel):
    header: ChatLogHeader
    messages: list[ChatMessage] = Field(default_factory=list, max_length=MAX_CHAT_MESSAGES)
    skipped_lines: int = Field(default=0, ge=0)


class HuntSettings(BaseModel):
    """Einstellungen. Die Chat-Werte sind an 61 echten Twitch-Streams (LIGHTOR-Datensatz)
    eingestellt und an 50 weiteren geprüft, siehe docs/clip-hunter.md → „Messung“."""

    language: Language = "de"
    max_candidates: int = Field(default=15, ge=1, le=50)
    pre_roll_seconds: float = Field(default=20, ge=3, le=60)
    post_roll_seconds: float = Field(default=10, ge=2, le=30)
    min_clip_seconds: float = Field(default=12, ge=5, le=60)
    max_clip_seconds: float = Field(default=60, ge=10, le=180)
    # Chat
    chat_window_seconds: int = Field(default=12, ge=3, le=30)
    chat_baseline_seconds: int = Field(default=120, ge=60, le=1800)
    chat_min_z: float = Field(default=2.0, ge=1.0, le=20)
    chat_min_chatters: int = Field(default=4, ge=2, le=200)
    chat_reaction_lag_seconds: float = Field(default=8, ge=0, le=20)
    chat_offset_seconds: float = Field(default=0, ge=-600, le=600)
    chat_min_gap_seconds: int = Field(default=25, ge=5, le=300)
    # Kleine Chats (unter 10 Chattern pro Minute): Inhalt statt Menge, siehe docs/clip-hunter.md
    chat_ignore_start_seconds: float = Field(
        default=300, ge=0, le=1800,
        description="Chat-Momente in den ersten Sekunden des VODs ignorieren (Begrüßungen, "
                    "Technik); Clip-Signale zählen trotzdem")
    chat_content_window_seconds: int = Field(default=20, ge=5, le=60)
    chat_content_min_score: float = Field(default=1.5, ge=0.5, le=20)
    chat_clip_signals: bool = Field(
        default=True, description="Clip-Links des Kanals, !clip und „clip it“ als Signal nutzen")
    chat_clip_link_lag_seconds: float = Field(
        default=45, ge=0, le=180,
        description="So viele Sekunden vor einem von Zuschauern geposteten Clip-Link liegt "
                    "der Moment etwa (Clip erstellen, schneiden, Link kopieren)")
    # Audio
    audio_frame_seconds: float = Field(default=0.5, ge=0.1, le=2)
    audio_baseline_seconds: float = Field(default=30, ge=5, le=300)
    audio_min_rise_db: float = Field(default=9, ge=3, le=40)
    audio_min_level_db: float = Field(default=-35, ge=-80, le=0)
    audio_min_gap_seconds: float = Field(default=20, ge=2, le=300)
    audio_max_spikes_per_hour: float = Field(
        default=12, ge=1, le=120,
        description="Bei sehr vielen Spitzen (z. B. Shooter) nur die stärksten behalten; die "
                    "Schwelle passt sich so an jedes VOD an")
    # Zusammenführung
    match_tolerance_seconds: float = Field(default=12, ge=1, le=60)
    # Markierungen (Strategie „Hybrid“, siehe docs/clip-hunter.md)
    marks: bool = Field(
        default=True, description="Markierungen (Stream-Marker, Zuschauer-Clips, Markier-"
                                  "Befehle im Chat) als Hauptsignal nutzen")
    mark_before_seconds: float = Field(
        default=45, ge=5, le=180,
        description="Ein Marker wird meist NACH dem Moment gesetzt: so weit zurück schneiden")
    mark_after_seconds: float = Field(default=10, ge=0, le=60)
    mark_merge_seconds: float = Field(
        default=20, ge=0, le=120, description="Markierungen so nah beieinander = ein Moment")
    mark_max_seconds: float = Field(default=90, ge=15, le=180,
                                    description="Höchstlänge eines Clips aus Markierungen")
    mark_snap_seconds: float = Field(
        default=3, ge=0, le=10,
        description="Start/Ende bis zu so viele Sekunden in eine Sprechpause verschieben "
                    "(nur mit Ton; 0 = aus)")

    @model_validator(mode="after")
    def _check(self):
        if self.min_clip_seconds > self.max_clip_seconds:
            raise ValueError("min_clip_seconds must not exceed max_clip_seconds")
        return self


ChatDetector = Literal["burst", "content", "clip"]


class ChatMoment(BaseModel):
    """Ein Ausschlag im Chat. Zeiten in Sekunden ab VOD-Beginn.

    ``detector``: ``burst`` = viele verschiedene Chatter (aktive Chats), ``content`` =
    deutliche Reaktionen weniger Chatter (kleine Chats), ``clip`` = nur ein Clip-Signal.
    """

    event_seconds: float = Field(description="Geschätzter Zeitpunkt des Ereignisses")
    onset_seconds: float = Field(description="Beginn des Chat-Ausschlags")
    peak_seconds: float
    z_score: float = Field(ge=0)
    chatters: int = Field(ge=0, description="Verschiedene Chatter im Spitzenfenster")
    baseline_chatters: float = Field(ge=0)
    reaction_share: float = Field(ge=0, le=1)
    categories: dict[str, int] = Field(default_factory=dict)
    dominant_category: Category = "reaction"
    alert_nearby: str | None = None
    alert_share: float = Field(default=0, ge=0, le=1)
    sample_messages: list[str] = Field(default_factory=list, max_length=5)
    detector: ChatDetector = "burst"
    content_score: float = Field(default=0, ge=0,
                                 description="Reaktionsstärke über dem Normalwert (kleine Chats)")
    clip_calls: int = Field(default=0, ge=0, description="„clip it“, „clip that“, !clip …")
    clip_links: int = Field(default=0, ge=0, description="Gepostete Clip-Links dieses Kanals")


class AudioSpike(BaseModel):
    peak_seconds: float = Field(ge=0)
    onset_seconds: float = Field(ge=0)
    rise_db: float = Field(ge=0)
    level_db: float


class ChatStats(BaseModel):
    level: ChatLevel
    messages_used: int = Field(ge=0)
    messages_ignored: int = Field(ge=0)
    events: dict[str, int] = Field(default_factory=dict)
    median_chatters_per_minute: float = Field(ge=0)
    noise: dict[str, int] = Field(default_factory=dict,
                                  description="Als Fehlalarm aussortierte Nachrichten nach Art")
    clip_signals: int = Field(default=0, ge=0)


class ChatEvidence(BaseModel):
    z_score: float
    chatters: int
    baseline_chatters: float
    reaction_share: float
    categories: dict[str, int]
    alert_nearby: str | None = None
    sample_messages: list[str] = Field(default_factory=list)
    detector: ChatDetector = "burst"
    content_score: float = 0
    clip_calls: int = 0
    clip_links: int = 0


MarkSource = Literal["streamer_marker", "viewer_clip", "chat_command", "voice", "sound"]
Origin = Literal["streamer_marker", "viewer_clip", "chat_command", "voice", "sound", "chat",
                 "audio"]


class MarkEvidence(BaseModel):
    """Markierungen einer Quelle an einer Stelle (ohne Klarnamen)."""

    source: MarkSource
    count: int = Field(ge=1)
    people: int | None = Field(default=None, ge=1, description="Verschiedene Personen")
    roles: list[str] = Field(default_factory=list)
    kinds: list[str] = Field(default_factory=list)
    description: str = Field(default="", max_length=140)
    at_seconds: float = Field(ge=0)
    views: int = Field(default=0, ge=0)
    clip_seconds: int | None = Field(
        default=None, description="Auf der Website gewählte Clip-Länge in Sekunden "
                                  "(Stream-Marker „SGE <Sekunden>“)")


class MarkSummary(BaseModel):
    """Welche Quellen wie viele Markierungen geliefert haben – und welche übersprungen wurden."""

    counts: dict[str, int] = Field(default_factory=dict)
    skipped: list[str] = Field(default_factory=list,
                               description="Übersprungene Quellen mit Grund")


class AudioEvidence(BaseModel):
    rise_db: float
    level_db: float


class AiReview(BaseModel):
    """Urteil der KI-Stufe zu einem Kandidaten (Zeiten in Sekunden ab VOD-Beginn)."""

    clipworthy: bool
    confidence: float = Field(ge=0, le=1)
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    title: str = Field(default="", max_length=60)
    hook: str = Field(default="", max_length=100)
    caption: str = Field(default="", max_length=150)
    hashtags: list[str] = Field(default_factory=list, max_length=5)
    reason: str = Field(default="", max_length=200)
    model: str = Field(default="", max_length=80)
    transcript_used: bool = False

    @model_validator(mode="after")
    def _check(self):
        if self.end_seconds <= self.start_seconds:
            raise ValueError("end_seconds must be after start_seconds")
        return self


class ClipCandidate(BaseModel):
    rank: int = Field(ge=1)
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(gt=0)
    anchor_seconds: float = Field(ge=0, description="Geschätzter Höhepunkt")
    score: int = Field(ge=0, le=100)
    confidence: Literal["high", "medium", "low"]
    category: Category
    signals: list[Literal["mark", "voice", "chat", "audio"]]
    origin: Origin | None = Field(
        default=None, description="Stärkste Quelle (Rangfolge: Stream-Marker > Zuschauer-Clips "
                                  "> Markier-Befehle > Stimme > Chat/Lautstärke)")
    marks: list[MarkEvidence] = Field(default_factory=list)
    chat: ChatEvidence | None = None
    audio: AudioEvidence | None = None
    reasons: list[str]
    vod_link: str | None = None
    ai: AiReview | None = Field(default=None, description="Nur mit KI-Stufe (--ai)")
    needs_human_review: Literal[True] = True


class HuntResult(BaseModel):
    version: Literal["clip-hunter-v4"] = "clip-hunter-v4"
    language: Language
    duration_seconds: float | None = None
    mode: Literal["chat+audio", "chat", "audio"]
    chat: ChatStats | None = None
    audio_spikes_found: int = Field(default=0, ge=0)
    chat_moments_found: int = Field(default=0, ge=0)
    alignment_note: str | None = None
    marks: MarkSummary | None = Field(default=None, description="Nur mit Markierungen (Hybrid)")
    candidates: list[ClipCandidate]
    ai_model: str | None = Field(default=None, max_length=80)
    ai_reviewed: int = Field(default=0, ge=0)
    limitations: list[str]


class ChatHuntRequest(BaseModel):
    """API-Anfrage: Chat-Mitschnitt auswerten (ohne Video-Upload)."""

    chat_log: ChatLog
    vod_start: float | None = Field(default=None, gt=0,
                                    description="VOD-Start als Unix-Zeit; sonst Mitschnitt-Beginn")
    twitch_video_id: str | None = Field(default=None, pattern=r"^\d{5,15}$")
    settings: HuntSettings = Field(default_factory=HuntSettings)
