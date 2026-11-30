"""Die zwei Aufgaben des Workflows: Stichprobe (``collect``) und Wochenauswertung (``weekly``).

Datenbank:
    twitchLinks/<uid> = {twitchId, login, displayName, linkedAt}     (schreibt der Nutzer)
    twitchStats/<uid>/<woche> = {laufende Summen …, summary}          (schreibt nur der Workflow)

Datensparsam: Zahlen von Nutzern ohne Verknüpfung werden bei jedem Lauf gelöscht (falls ein
Lauf gerade schrieb, während jemand die Verknüpfung gelöst hat), Wochen älter als
``KEEP_WEEKS`` ebenfalls.
"""
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from ..clip_hunter.twitch_api import TwitchApiError
from .stats import REGULARITY_WEEKS, apply_sample, summarize_week
from .store import Store
from .twitch import live_streams, past_broadcasts
from .weeks import WEEK_RE, previous_weeks, shift_week, week_bounds, week_key, weekday

KEEP_WEEKS = 8
UID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


@dataclass
class JobResult:
    week: str
    linked: int = 0
    live: int = 0
    written: int = 0
    removed_users: int = 0
    removed_weeks: int = 0
    errors: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = [(f"Woche {self.week}: {self.linked} verknüpfte Kanäle, {self.live} live, "
                f"{self.written} geschrieben.")]
        if self.removed_users or self.removed_weeks:
            out.append(f"Aufgeräumt: {self.removed_users} ohne Verknüpfung, "
                       f"{self.removed_weeks} alte Wochen.")
        out.extend(f"Fehler: {e}" for e in self.errors)
        return out


def linked_channels(store: Store) -> dict[str, str]:
    """uid → Twitch-ID aller gültigen Verknüpfungen."""
    raw = store.get("twitchLinks") or {}
    result = {}
    if isinstance(raw, dict):
        for uid, link in raw.items():
            if not UID_RE.fullmatch(str(uid)) or not isinstance(link, dict):
                continue
            twitch_id = str(link.get("twitchId") or "")
            if twitch_id.isdigit() and len(twitch_id) <= 20:
                result[str(uid)] = twitch_id
    return result


def _now(clock: Callable[[], float] | None) -> datetime:
    return datetime.fromtimestamp((clock or time.time)(), UTC)


def collect(store: Store, client, *, clock: Callable[[], float] | None = None) -> JobResult:
    """Eine Stichprobe: wer ist gerade live, mit wie vielen Zuschauern, in welcher Kategorie."""
    now = _now(clock)
    week = week_key(now)
    result = JobResult(week)
    links = linked_channels(store)
    result.linked = len(links)
    if links:
        streams = live_streams(client, links.values())
        result.live = sum(1 for twitch_id in links.values() if twitch_id in streams)
        now_ms = int(now.timestamp() * 1000)
        day = weekday(now)
        for uid, twitch_id in links.items():
            path = f"twitchStats/{uid}/{week}"
            update = apply_sample(store.get(path), streams.get(twitch_id), day, now_ms)
            store.update(path, update)
            result.written += 1
    cleanup(store, links, week, result, old_weeks=False)
    return result


def weekly(store: Store, client, *, week: str | None = None,
           clock: Callable[[], float] | None = None) -> JobResult:
    """Wochenauswertung, standardmäßig für die gerade beendete Woche."""
    now = _now(clock)
    week = week or shift_week(week_key(now), -1)
    if not WEEK_RE.fullmatch(week):
        raise ValueError(f"Ungültige Woche „{week}“ (Format: 2026-W49).")
    start, end = week_bounds(week)
    if end > now:
        raise ValueError(f"Die Woche {week} ist noch nicht vorbei.")
    result = JobResult(week)
    links = linked_channels(store)
    result.linked = len(links)
    now_ms = int(now.timestamp() * 1000)
    earlier = previous_weeks(week, REGULARITY_WEEKS - 1)
    for uid, twitch_id in links.items():
        base = f"twitchStats/{uid}"
        try:
            broadcasts = past_broadcasts(client, twitch_id, start, end)
        except TwitchApiError as exc:
            result.errors.append(f"{uid}: {exc}")
            if "Anmeldung" in str(exc) or "Anfragelimit" in str(exc):
                break
            continue
        node = store.get(f"{base}/{week}")
        previous = [store.get(f"{base}/{w}") for w in earlier]
        summary = summarize_week(week, node, broadcasts, previous, now_ms)
        if (node or {}).get("liveSamples") or broadcasts:
            result.live += 1
        store.update(f"{base}/{week}", {"summary": summary})
        result.written += 1
    cleanup(store, links, week_key(now), result, old_weeks=True)
    return result


def cleanup(store: Store, links: dict[str, str], current_week: str, result: JobResult, *,
            old_weeks: bool) -> None:
    """Zahlen ohne Verknüpfung löschen; mit ``old_weeks`` auch Wochen vor ``KEEP_WEEKS``."""
    oldest_kept = shift_week(current_week, -KEEP_WEEKS)
    for uid in store.keys("twitchStats"):
        if uid not in links:
            store.delete(f"twitchStats/{uid}")
            result.removed_users += 1
            continue
        if not old_weeks:
            continue
        for week in store.keys(f"twitchStats/{uid}"):
            # ISO-Schlüssel lassen sich als Text vergleichen (gleiche Länge, Jahr zuerst)
            if not WEEK_RE.fullmatch(week) or week < oldest_kept:
                store.delete(f"twitchStats/{uid}/{week}")
                result.removed_weeks += 1
