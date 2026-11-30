"""Sparsame Twitch-Abfragen für die Community-Zahlen (nur öffentliche Daten, App-Token).

Laut offizieller Twitch-Doku (geprüft am 30.11.2026, dev.twitch.tv/docs/api/reference):
- Get Streams und Get Videos erlauben ein App-Token. Get Streams nimmt bis zu 100 ``user_id``.
- Get Channel Followers verlangt ein Nutzer-Token mit ``moderator:read:followers`` (der Nutzer
  muss Broadcaster oder Moderator sein). Ein App-Token ist dort NICHT vorgesehen – darum
  sammelt dieses Modul keine Follower-Zahlen.
- Bei HTTP 429 sagt ``Ratelimit-Reset`` (Unix-Zeit), wann wieder angefragt werden darf.
"""
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

from ..clip_hunter.twitch_api import (
    HelixClient,
    TwitchApiError,
    TwitchRateLimited,
    _parse_time,
    parse_twitch_duration,
)

MAX_IDS = 100
MAX_RETRIES = 3
MAX_WAIT = 60.0


class RetryingClient:
    """Wiederholt Anfragen bei 429 (höchstens 3-mal) und macht kleine Pausen zwischen Anfragen."""

    def __init__(self, client: HelixClient, *, pause: float = 0.2,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.time):
        self._client = client
        self._pause = pause
        self._sleep = sleep
        self._clock = clock
        self.requests = 0

    def get(self, path: str, params: list[tuple[str, str]]) -> dict:
        for attempt in range(MAX_RETRIES + 1):
            if self.requests:
                self._sleep(self._pause)
            self.requests += 1
            try:
                return self._client.get(path, params)
            except TwitchRateLimited as exc:
                if attempt == MAX_RETRIES:
                    raise
                wait = 2.0 ** (attempt + 1)
                if exc.reset_at:
                    wait = max(1.0, exc.reset_at - self._clock())
                self._sleep(min(wait, MAX_WAIT))
        raise TwitchApiError("Twitch-Anfragelimit erreicht.")  # pragma: no cover


@dataclass(frozen=True)
class LiveStream:
    user_id: str
    viewers: int
    game_id: str
    game_name: str


def _chunks(items: list[str], size: int) -> Iterable[list[str]]:
    for start in range(0, len(items), size):
        yield items[start:start + size]


def live_streams(client, twitch_ids: Iterable[str]) -> dict[str, LiveStream]:
    """Get Streams für alle IDs (je Anfrage bis 100). Ergebnis: nur Kanäle, die live sind."""
    ids = sorted({str(i) for i in twitch_ids if str(i).isdigit()})
    found: dict[str, LiveStream] = {}
    for chunk in _chunks(ids, MAX_IDS):
        params = [("user_id", i) for i in chunk] + [("type", "live"), ("first", str(MAX_IDS))]
        for item in client.get("streams", params).get("data") or []:
            user_id = str(item.get("user_id") or "")
            if user_id not in chunk:
                continue
            try:
                viewers = max(0, int(item.get("viewer_count") or 0))
            except (TypeError, ValueError):
                viewers = 0
            found[user_id] = LiveStream(user_id, viewers, str(item.get("game_id") or ""),
                                        str(item.get("game_name") or "")[:120])
    return found


@dataclass(frozen=True)
class PastBroadcast:
    created_at: datetime
    duration_seconds: int


def past_broadcasts(client, twitch_id: str, since: datetime, until: datetime, *,
                    max_pages: int = 3) -> list[PastBroadcast]:
    """Get Videos (type=archive = VODs vergangener Streams), die in [since, until) starten.

    Ohne gespeicherte VODs (Einstellung des Streamers) ist die Liste leer; dann zählen nur die
    Stichproben.
    """
    params = [("user_id", str(twitch_id)), ("type", "archive"), ("sort", "time"),
              ("first", "100")]
    result: list[PastBroadcast] = []
    cursor = None
    for _ in range(max_pages):
        page = client.get("videos", params + ([("after", cursor)] if cursor else []))
        data = page.get("data") or []
        oldest = None
        for item in data:
            try:
                created = _parse_time(str(item["created_at"]))
                duration = parse_twitch_duration(str(item.get("duration") or ""))
            except (KeyError, ValueError, TwitchApiError):
                continue
            oldest = created if oldest is None else min(oldest, created)
            if since <= created < until:
                result.append(PastBroadcast(created, duration))
        cursor = (page.get("pagination") or {}).get("cursor")
        if not data or not cursor or (oldest is not None and oldest < since):
            break
    return sorted(result, key=lambda b: b.created_at)
