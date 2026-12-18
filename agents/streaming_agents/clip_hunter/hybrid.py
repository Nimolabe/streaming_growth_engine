"""Strategie „Hybrid“: Menschen markieren, der Clip Hunter erledigt den Rest.

Markierte Stellen (Stream-Marker, Zuschauer-Clips, Markier-Befehle im Chat) kommen zuerst,
in der Rangfolge ihrer Quelle. Danach folgen die automatisch gefundenen Stellen (Stimme,
Chat, Lautstärke) als schwache Zusatzsignale. Findet die Automatik eine markierte Stelle
ebenfalls, wird sie nicht doppelt gezeigt, sondern stützt die Markierung.
"""
from .fusion import twitch_vod_link
from .markers import (
    ORIGIN_LABELS,
    SCORE_RANGE,
    SOURCE_RANK,
    MarkGroup,
    format_clip_length,
    snap_to_pauses,
)
from .models import ClipCandidate, HuntSettings, Language, MarkEvidence

# Ohne Markierung zählen Chat und Lautstärke nur noch halb (Messung Dezember 2026).
AUTO_WEIGHT_WITH_MARKS = 0.5
# Unbestätigte Stimme: hinter den Chat-Reaktionen, vor der Lautstärke (Rang 4,5). Die Stimme
# allein war an echten VODs nicht besser als Zufall (Messung 10.12.2026) und lieferte 25–55
# Stellen pro Stunde; im Rang vor dem Chat verdrängte sie dessen Stellen.
UNCONFIRMED_VOICE_RANK = 4.5
# Unbestätigte Geräusche (Lachen, Schreien …): Rang nach der Messung vom 14.12.2026, siehe
# ``agents/docs/clip-hunter.md`` („Geräusche des Streamers“).
UNCONFIRMED_SOUND_RANK = 4.6
UNCONFIRMED_RANK = {"voice": UNCONFIRMED_VOICE_RANK, "sound": UNCONFIRMED_SOUND_RANK}
MAX_MARKED_CANDIDATES = 100


def _role_text(roles: list[str], language: Language) -> str:
    names = {"de": {"streamer": "Streamer", "mod": "Mod", "viewer": "Zuschauer"},
             "en": {"streamer": "streamer", "mod": "mod", "viewer": "viewer"}}[language]
    return "/".join(names[role] for role in roles if role in names)


def mark_reason(evidence: MarkEvidence, language: Language) -> str:
    de = language == "de"
    if evidence.source == "streamer_marker":
        text = ((f"Von dir markiert ({evidence.count} Stream-Marker)" if evidence.count > 1
                 else "Von dir markiert (Stream-Marker)") if de
                else (f"Marked by you ({evidence.count} stream markers)" if evidence.count > 1
                      else "Marked by you (stream marker)"))
        if evidence.description:
            text += f": „{evidence.description}“" if de else f": “{evidence.description}”"
        if evidence.clip_seconds:
            length = format_clip_length(evidence.clip_seconds)
            text += (f" – Clip-Länge auf der Website gewählt: {length}" if de
                     else f" – clip length chosen on the website: {length}")
        return text + "."
    if evidence.source == "viewer_clip":
        if de:
            return (f"Von Zuschauern geclippt: {evidence.count} "
                    f"{'Clip' if evidence.count == 1 else 'Clips'}, {evidence.views} Aufrufe.")
        return (f"Clipped by viewers: {evidence.count} "
                f"{'clip' if evidence.count == 1 else 'clips'}, {evidence.views} views.")
    if evidence.source == "chat_command":
        parts = []
        if "command" in evidence.kinds or "clip_command" in evidence.kinds:
            parts.append("Markier-Befehl (!mark, !highlight, !clip)" if de
                         else "mark command (!mark, !highlight, !clip)")
        if "call" in evidence.kinds:
            parts.append("„clip it“" if de else "“clip it”")
        if "link" in evidence.kinds:
            parts.append("Clip-Link dieses Kanals" if de else "clip link of this channel")
        who = _role_text(evidence.roles, language)
        people = evidence.people or evidence.count
        if de:
            return (f"Im Chat markiert: {', '.join(parts)} – {people} "
                    f"{'Person' if people == 1 else 'Personen'} ({who}).")
        return (f"Marked in chat: {', '.join(parts)} – {people} "
                f"{'person' if people == 1 else 'people'} ({who}).")
    detail = f": {evidence.description}" if evidence.description else ""
    if evidence.source == "sound":
        return (f"Geräusch in deinem Ton{detail}." if de else f"Sound in your audio{detail}.")
    return (f"Reaktion in deiner Stimme{detail}." if de else f"Reaction in your voice{detail}.")


def _cut_reason(group: MarkGroup, settings: HuntSettings, snapped: bool,
                language: Language) -> str | None:
    if group.source == "viewer_clip":
        text = ("Schnitt nach dem Zeitraum der Zuschauer-Clips" if language == "de"
                else "Cut follows the viewer clips")
    elif group.source == "streamer_marker" and group.evidence[0].clip_seconds:
        before = format_clip_length(group.evidence[0].clip_seconds)
        after = round(settings.mark_after_seconds)
        text = (f"Schnitt: gewählte Clip-Länge ({before}) vor bis {after} s nach dem Marker"
                if language == "de"
                else f"Cut: chosen clip length ({before}) before to {after} s after the marker")
    elif group.source in {"streamer_marker", "chat_command"}:
        before, after = round(settings.mark_before_seconds), round(settings.mark_after_seconds)
        text = (f"Schnitt: {before} s vor bis {after} s nach der Markierung (Marker werden "
                "meist nach dem Moment gesetzt)" if language == "de"
                else f"Cut: {before} s before to {after} s after the mark (marks are usually "
                "set after the moment)")
    else:
        return None
    if snapped:
        text += (", an Sprechpausen ausgerichtet" if language == "de"
                 else ", aligned to pauses in speech")
    return text + "."


def _is_chat(candidate: ClipCandidate) -> bool:
    return candidate.origin == "chat" or (candidate.origin is None and "chat" in candidate.signals)


def _overlaps(start: float, end: float, other: ClipCandidate) -> bool:
    shared = min(end, other.end_seconds) - max(start, other.start_seconds)
    shorter = min(end - start, other.end_seconds - other.start_seconds)
    return shared > 0.5 * shorter or start <= other.anchor_seconds <= end


def combine(auto: list[ClipCandidate], groups: list[MarkGroup], settings: HuntSettings, *,
            levels: list[tuple[float, float]] | None = None,
            twitch_video_id: str | None = None) -> list[ClipCandidate]:
    """Markierte Stellen zuerst (nach Rangfolge), dann die übrigen automatischen Kandidaten."""
    if not groups:
        return auto
    language = settings.language
    remaining = list(auto)
    marked: list[ClipCandidate] = []
    unconfirmed: list[tuple[MarkGroup, float, float, bool]] = []
    for group in groups[:MAX_MARKED_CANDIDATES]:
        start, end = group.start, group.end
        snapped = False
        if levels and settings.mark_snap_seconds > 0:
            new_start, new_end = snap_to_pauses(start, end, levels, settings.mark_snap_seconds)
            snapped = (new_start, new_end) != (start, end)
            start, end = new_start, new_end
        support = [item for item in remaining if _overlaps(start, end, item)]
        if group.source in UNCONFIRMED_RANK and not any(_is_chat(item) for item in support):
            # Nur vom Chat bestätigte Stimme/Geräusche stehen vor den Chat-Reaktionen.
            unconfirmed.append((group, start, end, snapped))
            continue
        best = max(support, key=lambda item: item.score, default=None)
        remaining = [item for item in remaining if item not in support]
        reasons = [mark_reason(evidence, language) for evidence in group.evidence]
        cut = _cut_reason(group, settings, snapped, language)
        if cut:
            reasons.append(cut)
        signals: list[str] = ["mark"]
        if best is not None:
            reasons.extend(best.reasons)
            signals.extend(signal for signal in best.signals if signal not in signals)
        score = group.score
        if best is not None:
            # Chat oder Lautstärke bestätigen die Stelle: leicht höher, Rang bleibt.
            score = min(SCORE_RANGE.get(group.source, (0, 1))[1], score + 0.05)
        score = round(score * 100)
        if group.source in {"streamer_marker", "viewer_clip"} or score >= 60:
            confidence = "high"
        else:
            confidence = "medium"
        marked.append(ClipCandidate(
            rank=1, start_seconds=start, end_seconds=end,
            anchor_seconds=min(max(group.anchor, start), end), score=score,
            confidence=confidence, category=best.category if best else "reaction",
            signals=signals, origin=group.source, marks=group.evidence,
            chat=best.chat if best else None, audio=best.audio if best else None,
            reasons=reasons,
            vod_link=twitch_vod_link(twitch_video_id, start) if twitch_video_id else None,
        ))

    weak: list[tuple[float, int, ClipCandidate]] = []
    for item in remaining:
        weak.append((SOURCE_RANK.get(item.origin or "chat", 9), item.rank, item.model_copy(
            update={"score": round(item.score * AUTO_WEIGHT_WITH_MARKS),
                    "confidence": "low" if item.confidence != "high" else "medium"})))
    for order, (group, start, end, snapped) in enumerate(unconfirmed):
        # Unbestätigt heißt: kein Chat an dieser Stelle. Eine Lautstärke-Spitze dort wird von
        # Stimme oder Geräusch ersetzt (beide rangieren über der Lautstärke), nicht doppelt.
        weak = [entry for entry in weak
                if entry[2].origin != "audio" or not _overlaps(start, end, entry[2])]
        reasons = [mark_reason(evidence, language) for evidence in group.evidence]
        weak.append((UNCONFIRMED_RANK[group.source], order, ClipCandidate(
            rank=1, start_seconds=start, end_seconds=end,
            anchor_seconds=min(max(group.anchor, start), end),
            score=round(group.score * 100 * AUTO_WEIGHT_WITH_MARKS), confidence="low",
            category="reaction", signals=["mark"], origin=group.source, marks=group.evidence,
            reasons=reasons,
            vod_link=twitch_vod_link(twitch_video_id, start) if twitch_video_id else None,
        )))
    weak.sort(key=lambda entry: (entry[0], entry[1]))
    limit = max(settings.max_candidates, len(marked))
    combined = (marked + [item for _, _, item in weak])[:limit]
    return [item.model_copy(update={"rank": rank}) for rank, item in enumerate(combined, 1)]


def origin_label(candidate: ClipCandidate, language: Language) -> str:
    origin = candidate.origin or ("chat" if "chat" in candidate.signals else "audio")
    return ORIGIN_LABELS[language][origin]

