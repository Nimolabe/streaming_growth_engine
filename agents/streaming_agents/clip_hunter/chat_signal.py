"""Findet Momente, in denen der Chat deutlich stärker reagiert als üblich.

Gemessen wird die Zahl *verschiedener* Chatter in einem kurzen Fenster (Spam einzelner
Nutzer zählt also nicht mehrfach) im Vergleich zum normalen Tempo der vorherigen Minuten.
Bots, Befehle (``!``) und Nachrichten des Streamers werden ignoriert, ebenso typische
Fehlalarme (Begrüßungen, „bless“, Technik wie „we can hear you now“, Dank für Abos und Raids).
Ausschläge, die offensichtlich auf Subs, Raids oder Spenden reagieren, werden aussortiert oder
markiert.

Kleine Chats (unter 10 Chattern pro Minute) werden anders ausgewertet: Dort zählt, *wie*
deutlich reagiert wird, nicht wie viele gleichzeitig schreiben. Clip-Signale („clip it“,
``!clip``, gepostete Clip-Links des Kanals) sind in jeder Chat-Größe ein starkes Zeichen.
"""
from bisect import bisect_left, insort
from collections import Counter
from dataclasses import dataclass
from math import ceil, sqrt
from statistics import median

from .models import ChatLog, ChatMoment, ChatStats, HuntSettings
from .reactions import (
    REACTION_CATEGORIES,
    classify_message,
    classify_with_channel_emotes,
    clip_signal,
    is_alert_reaction,
    noise_kind,
    reaction_intensity,
)

_EVENT_PRIORITY = ("raid", "gift", "sub", "cheer", "announcement", "event")
_MAX_STREAM_SECONDS = 48 * 3600


class _Bin:
    __slots__ = ("users",)

    def __init__(self):
        # Nutzer -> (Reaktionsarten, Alert-Reaktion?, Text)
        self.users: dict[str, tuple[frozenset[str], bool, str]] = {}


def _spread(baseline: float) -> float:
    """Erwartbare Schwankung um den Normalwert (robust auch für sehr kleine Chats)."""
    return max(1.0, 1.5 * sqrt(baseline), 0.3 * baseline)


def _chat_level(minutes: list[int], used: int) -> tuple[str, float]:
    if not minutes:
        return "none", 0.0
    per_minute = float(median(minutes))
    # Sehr ruhige Chats (im Median 0 Chatter pro Minute) sind trotzdem auswertbar, solange
    # im Schnitt mindestens alle fünf Minuten jemand schreibt.
    if used < 20 or (per_minute < 0.5 and sum(minutes) / len(minutes) < 0.2):
        return "none", per_minute
    if per_minute < 10:
        return "low", per_minute
    return "active", per_minute


def analyze_chat(log: ChatLog, settings: HuntSettings, vod_start: float,
                 duration_seconds: float | None = None) -> tuple[list[ChatMoment], ChatStats]:
    """Gibt Chat-Momente (Sekunden ab VOD-Beginn) und Kennzahlen zum Chat zurück."""
    limit = min(duration_seconds + 60 if duration_seconds else _MAX_STREAM_SECONDS,
                _MAX_STREAM_SECONDS)
    shift = settings.chat_offset_seconds - vod_start
    channel = log.header.channel
    used: list[tuple[float, str, str]] = []
    # Begrüßungen und Dank für Abos/Raids bleiben für aktive Chats drin: Dort erkennt der
    # Anteil solcher Nachrichten eine Alert-Welle (alert_share) und sortiert sie aus.
    alert_context: list[tuple[float, str, str]] = []
    events: dict[str, list[float]] = {}
    marks: list[_ClipMark] = []
    noise: Counter[str] = Counter()
    ignored = 0
    for message in log.messages:
        second = message.ts + shift
        if second < 0 or second > limit:
            ignored += 1
            continue
        if message.kind != "message":
            events.setdefault(message.kind, []).append(second)
            continue
        text = message.text.strip()
        clip = clip_signal(text, channel) if settings.chat_clip_signals and text else None
        if clip == "link":
            # Auch vom Clip-Bot oder Streamer („Clip Created: …/clip/…“): Hier wurde geclippt.
            immediate = message.bot or message.broadcaster or "created" in text.casefold()
            marks.append(_ClipMark(second, "link", message.user, immediate))
            ignored += 1
            continue
        if message.bot or message.broadcaster or not text:
            ignored += 1
            continue
        if text.startswith("!"):
            if clip == "call":
                marks.append(_ClipMark(second, "call", message.user, True))
            ignored += 1
            continue
        kind = noise_kind(text)
        if kind is not None:
            noise[kind] += 1
            ignored += 1
            if kind in {"alert_thanks", "greeting"}:
                alert_context.append((second, message.user, text))
            continue
        if clip == "call":
            marks.append(_ClipMark(second, "call", message.user, True))
        used.append((second, message.user, text))

    event_counts = {kind: len(times) for kind, times in events.items()}
    stats_extra = {"noise": dict(noise), "clip_signals": len(marks)}
    if not used and not marks:
        return [], ChatStats(level="none", messages_used=0, messages_ignored=ignored,
                             events=event_counts, median_chatters_per_minute=0, **stats_extra)

    per_minute: dict[int, set[str]] = {}
    for second, user, _ in used:
        per_minute.setdefault(int(second) // 60, set()).add(user)
    if per_minute:
        first_minute, last_minute = min(per_minute), max(per_minute)
        minute_counts = [len(per_minute.get(m, ())) for m in range(first_minute,
                                                                    last_minute + 1)]
    else:
        minute_counts = []
    level, cpm = _chat_level(minute_counts, len(used))
    stats = ChatStats(level=level, messages_used=len(used), messages_ignored=ignored,
                      events=event_counts, median_chatters_per_minute=round(cpm, 2),
                      **stats_extra)
    if level == "active":
        moments = _burst_moments(sorted(used + alert_context), events, settings)
    elif level == "low":
        moments = _content_moments(used, events, settings)
    else:
        moments = []
    moments = _attach_clip_marks(moments, marks, used, settings)
    # Stream-Start nur bei ganzen Streams ausblenden (mindestens viermal so lang wie die
    # ausgeblendete Zeit), nicht bei kurzen Ausschnitten oder Tests.
    length = duration_seconds or max([item[0] for item in used] + [0.0])
    start_cut = settings.chat_ignore_start_seconds
    if length < 4 * start_cut:
        start_cut = 0.0
    moments = [m for m in moments
               if m.event_seconds >= start_cut or m.clip_calls or m.clip_links]
    moments.sort(key=lambda item: item.event_seconds)
    return moments, stats


@dataclass(frozen=True, slots=True)
class _ClipMark:
    second: float
    kind: str  # "link" oder "call"
    user: str
    immediate: bool  # Link sofort nach dem Erstellen gepostet (Clip-Bot) bzw. Aufruf


def _burst_moments(used: list[tuple[float, str, str]], events: dict[str, list[float]],
                   settings: HuntSettings) -> list[ChatMoment]:
    """Aktive Chats: viele *verschiedene* Chatter in wenigen Sekunden (an LIGHTOR eingestellt)."""
    last_second = max(item[0] for item in used)
    size = ceil(last_second) + 1
    bins = [_Bin() for _ in range(size)]
    for second, user, text in used:
        index = int(second)
        cats = classify_message(text)
        alert = is_alert_reaction(text)
        previous = bins[index].users.get(user)
        if previous:
            cats = cats | previous[0]
            alert = alert or previous[1]
            text = previous[2]
        bins[index].users[user] = (cats, alert, text)

    window = settings.chat_window_seconds
    activity = _window_unique(bins, window)
    baseline = _rolling_baseline(activity, window, settings.chat_baseline_seconds)
    per_second = [len(item.users) for item in bins]
    reaction_per_second = [sum(1 for cats, _, _ in item.users.values() if cats) for item in bins]

    peaks: list[tuple[float, int]] = []
    for start, value in enumerate(activity):
        if value < settings.chat_min_chatters:
            continue
        z = (value - baseline[start]) / _spread(baseline[start])
        if z >= settings.chat_min_z:
            peaks.append((z, start))
    chosen: list[tuple[float, int]] = []
    for z, start in sorted(peaks, key=lambda item: (-item[0], item[1])):
        if all(abs(start - other) >= settings.chat_min_gap_seconds for _, other in chosen):
            chosen.append((z, start))

    moments = []
    for z, start in chosen:
        moment = _describe(bins, per_second, reaction_per_second, events, start, z,
                           activity[start], baseline[start], settings)
        if moment is not None:
            moments.append(moment)
    return moments


# So lange reagiert der Chat erfahrungsgemäß auf einen Alert: Raids bringen neue Leute in den
# Chat, Geschenk-Abos laufen als Liste durch (bei 50 Geschenken fast eine Minute).
_ALERT_REACH = {"raid": 120, "gift": 60, "sub": 30, "cheer": 30}


def _alert_kind(events: dict[str, list[float]], onset: float, end: float) -> str | None:
    for kind in _EVENT_PRIORITY:
        before = _ALERT_REACH.get(kind, 20)
        if any(onset - before <= second <= end for second in events.get(kind, ())):
            return kind
    return None


def _content_moments(used: list[tuple[float, str, str]], events: dict[str, list[float]],
                     settings: HuntSettings) -> list[ChatMoment]:
    """Kleine Chats: Bei 1–5 Chattern pro Minute reagieren selten viele gleichzeitig.

    Gezählt wird darum, *wie* reagiert wird: Jeder Chatter trägt höchstens einmal pro Fenster
    bei, mit dem Gewicht seiner stärksten Nachricht (Reaktion 1, heftige Reaktion wie
    „LMFAOOOO“ oder „LUL LUL LUL“ bis 2, „clip it“ 3). Jeder weitere reagierende Chatter
    gibt einen Bonus. Davon wird der Normalwert des Streams abgezogen, damit Chats, in denen
    ständig „KEKW“ fällt, nicht überall Momente liefern.
    """
    window = settings.chat_content_window_seconds
    reactions: list[tuple[float, str, float, frozenset[str], str]] = []
    for second, user, text in used:
        cats = classify_with_channel_emotes(text)
        call = settings.chat_clip_signals and clip_signal(text) == "call"
        if not cats and not call:
            continue
        weight = 3.0 if call else 1.0 + reaction_intensity(text)
        reactions.append((second, user, weight, cats, text))
    if not reactions:
        return []
    first = min(item[0] for item in used)
    last = max(item[0] for item in used)
    span = max(window, last - first)
    # Normalwert: erwartete Reaktionsstärke in einem beliebigen Fenster dieses Streams.
    background = sum(item[2] for item in reactions) * window / span

    def score_at(index: int) -> tuple[float, dict[str, float]]:
        start = reactions[index][0]
        best: dict[str, float] = {}
        for second, user, weight, _, _ in reactions[index:]:
            if second >= start + window:
                break
            best[user] = max(best.get(user, 0.0), weight)
        return sum(best.values()) + 0.5 * (len(best) - 1), best

    scored = []
    for index in range(len(reactions)):
        value, _ = score_at(index)
        net = value - background
        if net >= settings.chat_content_min_score:
            scored.append((net, index))
    chosen: list[tuple[float, int]] = []
    for net, index in sorted(scored, key=lambda item: (-item[0], reactions[item[1]][0])):
        second = reactions[index][0]
        if all(abs(second - reactions[other][0]) >= settings.chat_min_gap_seconds
               for _, other in chosen):
            chosen.append((net, index))

    messages_per_window = len(used) * window / span
    moments = []
    for net, index in chosen:
        onset = reactions[index][0]
        end = onset + window
        _, best = score_at(index)
        window_users = {user for second, user, _ in used if onset <= second < end}
        categories: Counter[str] = Counter()
        samples: Counter[str] = Counter()
        calls = 0
        for second, user, weight, cats, text in reactions[index:]:
            if second >= end:
                break
            categories.update(cats)
            if weight >= 3.0:
                calls += 1
            samples[" ".join(text.split())[:80]] += 1
        total = max(1, len(window_users))
        dominant = (max(categories.items(), key=lambda item: (item[1], item[0]))[0]
                    if categories else "reaction")
        alert_kind = _alert_kind(events, onset, end)
        spread = max(1.0, sqrt(background))
        moments.append(ChatMoment(
            event_seconds=round(max(0.0, onset - settings.chat_reaction_lag_seconds), 1),
            onset_seconds=round(onset, 1),
            peak_seconds=round(onset + window / 2, 1),
            z_score=round(net / spread, 2),
            chatters=len(window_users),
            baseline_chatters=round(messages_per_window, 2),
            reaction_share=round(min(1.0, len(best) / total), 3),
            categories=dict(categories),
            dominant_category=dominant,
            alert_nearby=alert_kind,
            alert_share=0.0,
            sample_messages=[text for text, _ in samples.most_common(3)],
            detector="content",
            content_score=round(net, 2),
            clip_calls=calls,
        ))
    return moments


def _attach_clip_marks(moments: list[ChatMoment], marks: list[_ClipMark],
                       used: list[tuple[float, str, str]],
                       settings: HuntSettings) -> list[ChatMoment]:
    """Clip-Signale an passende Momente hängen oder als eigene Momente anlegen.

    Ein Clip-Link wird erst gepostet, nachdem der Clip erstellt wurde: Der Moment liegt davor
    (sofort gepostet vom Clip-Bot: etwa 15 s, von Zuschauern kopiert: ``chat_clip_link_lag``).
    """
    result = [m.model_copy() for m in moments]
    groups: list[list[float | int]] = []  # [Moment-Sekunde, Aufrufe, Links]
    for mark in sorted(marks, key=lambda item: item.second):
        if mark.kind == "link":
            moment_second = mark.second - (15 if mark.immediate
                                           else settings.chat_clip_link_lag_seconds)
        else:
            moment_second = mark.second - settings.chat_reaction_lag_seconds
        moment_second = max(0.0, moment_second)
        target = None
        for index, moment in enumerate(result):
            if moment.event_seconds - 30 <= moment_second <= moment.peak_seconds + 15:
                target = index
                break
        if target is not None:
            moment = result[target]
            if mark.kind == "link":
                result[target] = moment.model_copy(update={"clip_links": moment.clip_links + 1})
            elif moment.detector != "content":  # kleine Chats zählen Aufrufe schon selbst
                result[target] = moment.model_copy(update={"clip_calls": moment.clip_calls + 1})
            continue
        for group in groups:
            if abs(group[0] - moment_second) <= 30:
                group[1] += mark.kind == "call"
                group[2] += mark.kind == "link"
                break
        else:
            groups.append([moment_second, int(mark.kind == "call"), int(mark.kind == "link")])
    for second, calls, links in groups:
        nearby = [text for at, _, text in used if second - 15 <= at <= second + 30]
        result.append(ChatMoment(
            event_seconds=round(second, 1), onset_seconds=round(second, 1),
            peak_seconds=round(second + 5, 1), z_score=0, chatters=0, baseline_chatters=0,
            reaction_share=0, detector="clip", clip_calls=int(calls), clip_links=int(links),
            sample_messages=[" ".join(text.split())[:80] for text in nearby[:3]],
        ))
    return result


def _window_unique(bins: list[_Bin], window: int) -> list[int]:
    """Anzahl verschiedener Chatter in [t, t + window) für jedes t."""
    counter: Counter[str] = Counter()
    result = []
    for index in range(min(window, len(bins))):
        counter.update(bins[index].users.keys())
    for start in range(len(bins)):
        result.append(len(counter))
        counter.subtract(bins[start].users.keys())
        for user in list(bins[start].users):
            if counter[user] <= 0:
                del counter[user]
        incoming = start + window
        if incoming < len(bins):
            counter.update(bins[incoming].users.keys())
    return result


def _rolling_baseline(activity: list[int], window: int, span: int) -> list[float]:
    """Median der Aktivität im Zeitraum *vor* dem jeweiligen Fenster (ohne Überlappung).

    Der Wert fällt nie unter die Hälfte des typischen Tempos des ganzen Streams, damit z. B.
    der Chat-Beginn nach einem leeren Stream-Anfang nicht als Ausschlag zählt.
    """
    nonzero = [value for value in activity if value > 0]
    typical = float(median(nonzero)) if nonzero else 0.0
    floor = 0.5 * typical
    fallback = typical
    history: list[int] = []
    result = []
    for start in range(len(activity)):
        entering = start - window
        if entering >= 0:
            insort(history, activity[entering])
            leaving = entering - (span - window)
            if leaving >= 0:
                history.pop(_index(history, activity[leaving]))
        if len(history) >= 30:
            result.append(max(floor, float(_median_sorted(history))))
        else:
            result.append(fallback)
    return result


def _index(values: list[int], value: int) -> int:
    return bisect_left(values, value)


def _median_sorted(values: list[int]) -> float:
    middle = len(values) // 2
    if len(values) % 2:
        return values[middle]
    return (values[middle - 1] + values[middle]) / 2


def _describe(bins: list[_Bin], per_second: list[int], reaction_per_second: list[int],
              events: dict[str, list[float]],
              start: int, z: float, value: int, base: float,
              settings: HuntSettings) -> ChatMoment | None:
    window = settings.chat_window_seconds
    window_users: dict[str, tuple[frozenset[str], bool, str]] = {}
    for index in range(start, min(start + window, len(bins))):
        for user, info in bins[index].users.items():
            window_users.setdefault(user, info)
    total = len(window_users) or 1

    # Beginn des Ausschlags: erste Sekunde, ab der zwei Sekunden zusammen die halbe Höhe
    # der Spitze erreichen. Gezählt werden bevorzugt reagierende Chatter (Emotes usw.),
    # weil normales Geplauder sonst Zufallsspitzen erzeugt.
    reacting_users = sum(1 for cats, _, _ in window_users.values() if cats)
    use_reactions = reacting_users / total >= 0.25
    series = reaction_per_second if use_reactions else per_second
    base_two = 0.0 if use_reactions else 2 * base / window
    lo = max(0, start - 3)
    hi = min(start + window, len(series) - 1)
    sums = [series[index] + series[index + 1] for index in range(lo, hi)]
    onset = float(start)
    if sums:
        peak_two = max(sums)
        threshold = max(base_two + 2, base_two + 0.5 * (peak_two - base_two))
        for offset, value_two in enumerate(sums):
            if value_two >= threshold:
                onset = float(lo + offset)
                break
    event_second = max(0.0, onset - settings.chat_reaction_lag_seconds)

    categories = {name: 0 for name in REACTION_CATEGORIES}
    reacting = 0
    alerting = 0
    texts: Counter[str] = Counter()
    reaction_texts: Counter[str] = Counter()
    for cats, alert, text in window_users.values():
        if cats:
            reacting += 1
        if alert:
            alerting += 1
        for cat in cats:
            categories[cat] += 1
        short = " ".join(text.split())[:80]
        texts[short] += 1
        if cats:
            reaction_texts[short] += 1
    categories = {name: count for name, count in categories.items() if count}
    dominant = "reaction"
    if categories:
        name, count = max(categories.items(), key=lambda item: item[1])
        if count >= max(2, 0.15 * total):
            dominant = name

    # Ohne erkennbare Reaktions-Emotes kann ein Ausschlag auch zufälliges Geplauder sein:
    # dann muss er deutlich stärker sein.
    if reacting / total < 0.25 and z < settings.chat_min_z + 1.5:
        return None

    alert_kind = _alert_kind(events, onset, start + window)
    alert_share = alerting / total
    copypasta_share = (texts.most_common(1)[0][1] / total) if texts else 0.0
    if alert_kind and alert_share >= 0.3:
        return None
    if alert_kind == "raid" and (alert_share >= 0.2 or copypasta_share >= 0.4):
        return None

    samples = [text for text, _ in (reaction_texts or texts).most_common(3)]
    return ChatMoment(
        event_seconds=round(event_second, 1),
        onset_seconds=round(onset, 1),
        peak_seconds=round(start + window / 2, 1),
        z_score=round(z, 2),
        chatters=value,
        baseline_chatters=round(base, 2),
        reaction_share=round(reacting / total, 3),
        categories=categories,
        dominant_category=dominant,
        alert_nearby=alert_kind,
        alert_share=round(alert_share, 3),
        sample_messages=samples,
    )
