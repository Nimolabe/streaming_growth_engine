"""Misst Clip-Kandidaten an den Clips, die Zuschauer selbst erstellt haben.

Viele Zuschauer clippen denselben Moment. Deshalb werden überlappende Zuschauer-Clips zu
einem „Community-Moment“ zusammengefasst. Gemessen wird dann:

- Abdeckung: Anteil der Community-Momente, die ein Kandidat trifft (auch nach Aufrufen
  gewichtet, weil viel gesehene Clips wichtiger sind).
- Trefferquote: Anteil der besten N Kandidaten, die einen Community-Moment treffen.

Zuschauer-Clips sind ein guter, aber unvollständiger Maßstab: Gute Momente, die niemand
geclippt hat, zählen hier als „Fehlalarm“.
"""
from pydantic import BaseModel, Field

from .models import ClipCandidate
from .twitch_api import ViewerClip


class CommunityMoment(BaseModel):
    start_seconds: float
    end_seconds: float
    clips: int = Field(ge=1)
    views: int = Field(ge=0)
    titles: list[str] = Field(default_factory=list, max_length=3)
    matched_rank: int | None = None


class EvaluationReport(BaseModel):
    top_n: int
    community_moments: int
    viewer_clips: int
    covered_moments: int
    coverage: float | None = Field(description="Anteil getroffener Community-Momente")
    view_weighted_coverage: float | None
    precision_at_n: float | None = Field(description="Anteil der Top-N-Kandidaten mit Treffer")
    moments: list[CommunityMoment]
    note: str


def community_moments(clips: list[ViewerClip], merge_gap: float = 5.0) -> list[CommunityMoment]:
    moments: list[CommunityMoment] = []
    for clip in sorted(clips, key=lambda item: item.vod_offset):
        start, end = clip.vod_offset, clip.vod_offset + clip.duration
        if moments and start <= moments[-1].end_seconds + merge_gap:
            last = moments[-1]
            last.end_seconds = max(last.end_seconds, end)
            last.clips += 1
            last.views += clip.view_count
            if clip.title and len(last.titles) < 3 and clip.title not in last.titles:
                last.titles.append(clip.title)
        else:
            moments.append(CommunityMoment(start_seconds=start, end_seconds=end, clips=1,
                                           views=clip.view_count,
                                           titles=[clip.title] if clip.title else []))
    return moments


def _overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def evaluate_against_viewer_clips(candidates: list[ClipCandidate], clips: list[ViewerClip],
                                  top_n: int = 10, min_overlap: float = 3.0,
                                  language: str = "de") -> EvaluationReport:
    moments = community_moments(clips)
    ranked = sorted(candidates, key=lambda item: item.rank)[:top_n]
    hits = 0
    for candidate in ranked:
        matched = False
        for moment in moments:
            if _overlap(candidate.start_seconds, candidate.end_seconds,
                        moment.start_seconds, moment.end_seconds) >= min_overlap:
                matched = True
                if moment.matched_rank is None or candidate.rank < moment.matched_rank:
                    moment.matched_rank = candidate.rank
        hits += matched
    covered = [moment for moment in moments if moment.matched_rank is not None]
    total_views = sum(moment.views for moment in moments)
    de = language == "de"
    if not moments:
        note = ("Keine Zuschauer-Clips mit VOD-Position gefunden – keine Messung möglich."
                if de else "No viewer clips with a VOD position found – nothing to measure.")
    else:
        note = ("Zuschauer-Clips decken nicht alle guten Momente ab; niedrige Trefferquote "
                "heißt nicht automatisch schlechte Kandidaten." if de else
                "Viewer clips do not cover every good moment; a low precision does not "
                "automatically mean poor candidates.")
    return EvaluationReport(
        top_n=top_n,
        community_moments=len(moments),
        viewer_clips=len(clips),
        covered_moments=len(covered),
        coverage=round(len(covered) / len(moments), 3) if moments else None,
        view_weighted_coverage=(round(sum(m.views for m in covered) / total_views, 3)
                                if total_views else None),
        precision_at_n=round(hits / len(ranked), 3) if ranked and moments else None,
        moments=moments,
        note=note,
    )


class TopHits(BaseModel):
    """Treffer der besten N Kandidaten gegen Community-Momente (Zeitabstand ±Toleranz)."""

    top_n: int = Field(ge=1)
    candidates: int = Field(ge=0, description="Tatsächlich vorhandene Kandidaten (≤ N)")
    hits: int = Field(ge=0, description="Kandidaten nahe an einem Community-Moment")
    precision: float | None
    covered_moments: int = Field(ge=0)
    coverage: float | None
    random_precision: float | None = Field(description="Erwartung bei zufälligen Zeitpunkten")
    random_coverage: float | None


class OriginHits(BaseModel):
    """Treffer getrennt nach Herkunft (Stream-Marker, Markierungen im Chat, Chat, …)."""

    origin: str
    candidates: int = Field(ge=0)
    hits: int = Field(ge=0)
    precision: float | None
    top_candidates: int = Field(ge=0, description="Davon in den besten N")
    top_hits: int = Field(ge=0)


class TimeHitReport(BaseModel):
    tolerance_seconds: float
    duration_seconds: float
    viewer_clips: int
    community_moments: int
    tops: list[TopHits]
    by_origin: list[OriginHits] = Field(default_factory=list)
    random_precision: float | None = None
    note: str


def _merge(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def evaluate_time_hits(candidates: list[ClipCandidate], clips: list[ViewerClip],
                       duration_seconds: float, *, tops: tuple[int, ...] = (10, 15),
                       tolerance: float = 30.0, language: str = "de") -> TimeHitReport:
    """Wie viele der besten Kandidaten liegen höchstens ``tolerance`` Sekunden neben einem
    Zuschauer-Clip? Dazu die Erwartung für zufällig gewählte Zeitpunkte (ohne Zufallszahlen
    berechnet, damit das Ergebnis immer gleich ist)."""
    duration = max(1.0, float(duration_seconds))
    moments = community_moments(clips)
    zones = [(max(0.0, m.start_seconds - tolerance), min(duration, m.end_seconds + tolerance))
             for m in moments]
    zones = [(start, end) for start, end in zones if end > start]
    union = sum(end - start for start, end in _merge(zones))
    share = union / duration
    ranked = sorted(candidates, key=lambda item: item.rank)
    results = []
    for top_n in tops:
        chosen = ranked[:top_n]
        hits = sum(any(start <= c.anchor_seconds <= end for start, end in zones)
                   for c in chosen)
        covered = sum(any(start <= c.anchor_seconds <= end for c in chosen)
                      for start, end in zones)
        count = len(chosen)
        results.append(TopHits(
            top_n=top_n, candidates=count, hits=hits,
            precision=round(hits / count, 3) if count and zones else None,
            covered_moments=covered,
            coverage=round(covered / len(zones), 3) if zones else None,
            random_precision=round(share, 3) if zones else None,
            random_coverage=(round(sum(1 - (1 - (end - start) / duration) ** top_n
                                       for start, end in zones) / len(zones), 3)
                             if zones else None),
        ))
    de = language == "de"
    if not zones:
        note = ("Keine Zuschauer-Clips mit VOD-Position – keine Messung möglich." if de else
                "No viewer clips with a VOD position – nothing to measure.")
    elif len(zones) < 3:
        note = ("Weniger als 3 Community-Momente: Das Ergebnis ist nur ein grober Hinweis." if de
                else "Fewer than 3 community moments: treat the result as a rough hint only.")
    else:
        note = ("Zuschauer-Clips decken nicht alle guten Momente ab; ein Kandidat ohne Treffer "
                "kann trotzdem gut sein." if de else
                "Viewer clips do not cover every good moment; a candidate without a hit can "
                "still be good.")
    if any(c.origin == "viewer_clip" for c in ranked):
        note += (" Achtung: Zuschauer-Clips waren hier zugleich Quelle und Messlatte – Treffer "
                 "der Herkunft „Zuschauer-Clips“ sind zirkulär und keine echte Leistung."
                 if de else " Note: viewer clips were both a source and the yardstick here – "
                 "hits of origin “viewer clips” are circular, not a real achievement.")
    by_origin: dict[str, list[int]] = {}
    top_n = max(tops) if tops else 10
    for position, candidate in enumerate(ranked):
        origin = candidate.origin or ("chat" if "chat" in candidate.signals else "audio")
        hit = any(start <= candidate.anchor_seconds <= end for start, end in zones)
        entry = by_origin.setdefault(origin, [0, 0, 0, 0])
        entry[0] += 1
        entry[1] += hit
        if position < top_n:
            entry[2] += 1
            entry[3] += hit
    origin_hits = [OriginHits(origin=origin, candidates=v[0], hits=v[1],
                              precision=round(v[1] / v[0], 3) if v[0] and zones else None,
                              top_candidates=v[2], top_hits=v[3])
                   for origin, v in by_origin.items()]
    return TimeHitReport(tolerance_seconds=tolerance, duration_seconds=round(duration, 1),
                         viewer_clips=len(clips), community_moments=len(zones),
                         tops=results, by_origin=origin_hits,
                         random_precision=round(share, 3) if zones else None, note=note)
