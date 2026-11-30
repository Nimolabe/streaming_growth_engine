"""Kennzahlen pro Woche – reine Funktionen ohne Netz und Datenbank.

Gespeichert wird pro Nutzer und ISO-Woche (``twitchStats/<uid>/<woche>``) nur Zahlen:

- laufende Summen aus den 15-Minuten-Stichproben (``apply_sample``):
  ``samples``, ``liveSamples``, ``viewerSum``, ``viewerMax``, ``sessions``, ``wasLive``,
  ``days`` (ISO-Wochentag → Stichproben live), ``categories`` (Kategorie-ID → Name, Stichproben)
- montags die Wochenauswertung ``summary`` (``summarize_week``).

Keine Chats, keine Videos, keine Titel. Follower-Zahlen gibt es nicht (siehe ``twitch.py``).
"""
from collections.abc import Iterable
from typing import Any

from ..category_check.gambling import is_gambling
from .twitch import LiveStream, PastBroadcast
from .weeks import local

SAMPLE_MINUTES = 15
REGULARITY_WEEKS = 4      # Regelmäßigkeit: Tage mit Stream in den letzten 4 Wochen
GROWTH_BASE_WEEKS = 3     # Wachstum: Ø Zuschauer gegenüber dem Schnitt der 3 Vorwochen
GAMBLING_SHARE = 0.5      # „überwiegend“: mehr als die Hälfte der Live-Stichproben


def _int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return 0


def apply_sample(node: dict | None, stream: LiveStream | None, weekday: int,
                 now_ms: int) -> dict[str, Any]:
    """Neue Werte für eine Stichprobe (als Update für den Wochen-Knoten)."""
    node = node or {}
    update: dict[str, Any] = {"samples": _int(node.get("samples")) + 1, "updatedAt": now_ms}
    was_live = node.get("wasLive") is True
    if stream is None:
        update["wasLive"] = False
        return update
    update["wasLive"] = True
    update["liveSamples"] = _int(node.get("liveSamples")) + 1
    update["viewerSum"] = _int(node.get("viewerSum")) + stream.viewers
    update["viewerMax"] = max(_int(node.get("viewerMax")), stream.viewers)
    update["sessions"] = _int(node.get("sessions")) + (0 if was_live else 1)
    days = node.get("days") if isinstance(node.get("days"), dict) else {}
    update[f"days/{weekday}"] = _int(days.get(str(weekday))) + 1
    if stream.game_id.isdigit():
        categories = node.get("categories") if isinstance(node.get("categories"), dict) else {}
        old = categories.get(stream.game_id) if isinstance(categories.get(stream.game_id),
                                                           dict) else {}
        update[f"categories/{stream.game_id}"] = {
            "name": stream.game_name or str(old.get("name") or ""),
            "samples": _int(old.get("samples")) + 1,
        }
    return update


def _categories(node: dict) -> dict[str, dict]:
    raw = node.get("categories") if isinstance(node.get("categories"), dict) else {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def _sample_days(node: dict) -> set[int]:
    raw = node.get("days") if isinstance(node.get("days"), dict) else {}
    return {int(k) for k, v in raw.items() if str(k).isdigit() and 1 <= int(k) <= 7
            and _int(v) > 0}


def days_streamed(node: dict | None) -> int:
    """Tage mit Stream einer Woche: aus der Auswertung, sonst aus den Stichproben."""
    node = node or {}
    summary = node.get("summary")
    if isinstance(summary, dict) and "daysStreamed" in summary:
        return _int(summary["daysStreamed"])
    return len(_sample_days(node))


def gambling_share(nodes: Iterable[dict | None]) -> float:
    live = gambling = 0
    for node in nodes:
        for category_id, entry in _categories(node or {}).items():
            samples = _int(entry.get("samples"))
            live += samples
            if is_gambling(category_id, str(entry.get("name") or "")):
                gambling += samples
    return gambling / live if live else 0.0


def summarize_week(week: str, node: dict | None, broadcasts: list[PastBroadcast],
                   previous: list[dict | None], now_ms: int) -> dict[str, Any]:
    """Wochenauswertung. ``previous``: Knoten der Vorwochen, die jüngste zuerst."""
    node = node or {}
    live_samples = _int(node.get("liveSamples"))
    vod_days = {local(b.created_at).isoweekday() for b in broadcasts}
    days = vod_days | _sample_days(node)
    sample_hours = live_samples * SAMPLE_MINUTES / 60
    if broadcasts:
        streams = len(broadcasts)
        hours = sum(b.duration_seconds for b in broadcasts) / 3600
        source = "videos+samples" if live_samples else "videos"
    else:
        streams = _int(node.get("sessions"))
        hours = sample_hours
        source = "samples" if live_samples else "none"

    avg = round(_int(node.get("viewerSum")) / live_samples, 1) if live_samples else None
    peak = _int(node.get("viewerMax")) if live_samples else None

    categories = _categories(node)
    top = None
    if categories:
        top_id, entry = max(categories.items(),
                            key=lambda kv: (_int(kv[1].get("samples")), kv[0]))
        top = {"id": top_id, "name": str(entry.get("name") or "")}

    window = previous[:REGULARITY_WEEKS - 1]
    regularity = len(days) + sum(days_streamed(n) for n in window)
    base_values = []
    for prev in previous[:GROWTH_BASE_WEEKS]:
        summary = (prev or {}).get("summary")
        value = summary.get("avgViewers") if isinstance(summary, dict) else None
        if isinstance(value, (int, float)) and value > 0:
            base_values.append(float(value))
    growth = None
    if avg is not None and base_values:
        base = sum(base_values) / len(base_values)
        growth = round((avg - base) / base * 100, 1)

    share = gambling_share([node, *window])
    summary: dict[str, Any] = {
        "week": week,
        "daysStreamed": len(days),
        "streams": streams,
        "hours": round(hours, 1),
        "avgViewers": avg,
        "maxViewers": peak,
        "samples": _int(node.get("samples")),
        "liveSamples": live_samples,
        "regularity": regularity,
        "regularityWeeks": 1 + sum(1 for n in window if n),
        "growthPct": growth,
        "growthBaseWeeks": len(base_values),
        "gambling": share > GAMBLING_SHARE,
        "gamblingShare": round(share, 2),
        "source": source,
        "computedAt": now_ms,
    }
    if top:
        summary["topCategory"] = top
    return {k: v for k, v in summary.items() if v is not None}
