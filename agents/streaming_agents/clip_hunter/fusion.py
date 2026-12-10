"""Führt Chat-Momente und Audio-Spitzen zu bewerteten Clip-Kandidaten zusammen.

Grundidee: Reagiert der Chat *und* gibt es eine Audio-Spitze kurz davor, ist es mit hoher
Wahrscheinlichkeit ein echter Moment. Audio legt dabei den genauen Zeitpunkt fest, der Chat
liefert die Art der Reaktion. Eine Audio-Spitze ohne Chat-Reaktion zählt bei aktivem Chat
nur wenig (vermutlich Alert, Musik oder Lärm), bei kleinem oder fehlendem Chat dagegen voll.
"""
from math import exp

from .models import (
    AudioEvidence,
    AudioSpike,
    ChatEvidence,
    ChatMoment,
    ChatStats,
    ClipCandidate,
    HuntSettings,
    Language,
    MarkSummary,
)

CATEGORY_LABELS = {
    "de": {"funny": "lustig", "hype": "Hype", "shock": "Schock", "fail": "Fail",
           "tension": "Spannung", "loud": "laut", "reaction": "Reaktion"},
    "en": {"funny": "funny", "hype": "hype", "shock": "shock", "fail": "fail",
           "tension": "tension", "loud": "loud", "reaction": "reaction"},
}
ALERT_LABELS = {
    "de": {"raid": "Raid", "gift": "Sub-Geschenk", "sub": "Sub", "cheer": "Bits",
           "announcement": "Ankündigung", "event": "Ereignis"},
    "en": {"raid": "raid", "gift": "gifted sub", "sub": "sub", "cheer": "bits",
           "announcement": "announcement", "event": "event"},
}


def format_hms(seconds: float) -> str:
    total = max(0, round(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}"


def twitch_vod_link(video_id: str, seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"https://www.twitch.tv/videos/{video_id}?t={hours}h{minutes}m{secs}s"


def _chat_strength(moment: ChatMoment) -> float:
    """0 bis 1. Aktive Chats: Höhe des Ausschlags; kleine Chats: Stärke der Reaktionen.

    Clip-Signale heben jeden Moment deutlich an: Wer „clip it“ schreibt oder einen Clip
    erstellt, hält die Stelle selbst für clipwürdig.
    """
    if moment.detector == "content":
        # stetig steigend, ohne Kappung: 1,5 → 0,39 · 3 → 0,63 · 6 → 0,86
        strength = 1 - exp(-moment.content_score / 3)
    elif moment.detector == "clip":
        strength = 0.35
    else:
        strength = min(1.0, moment.z_score / 12) * (0.7 + 0.3 * moment.reaction_share)
    if moment.clip_calls:
        strength += 0.25
    if moment.clip_links:
        strength += 0.3
    return min(1.0, strength)


def _audio_strength(spike: AudioSpike, rank_share: float = 0.5) -> float:
    """0 bis 1, stetig: keine Kappung bei einem festen dB-Wert (sonst Gleichstände).

    Zur Hälfte zählt der Anstieg selbst, zur Hälfte, wie selten so ein Anstieg *in diesem
    VOD* ist (``rank_share`` 1 = stärkste Spitze). In Shootern ist es ständig laut; dort
    heben sich nur die wirklich ungewöhnlichen Spitzen ab.
    """
    absolute = 1 - exp(-max(0.0, spike.rise_db - 6) / 10)
    return 0.5 * absolute + 0.5 * rank_share


def _rank_shares(spikes: list[AudioSpike]) -> list[float]:
    if len(spikes) <= 1:
        return [1.0] * len(spikes)
    order = sorted(range(len(spikes)),
                   key=lambda index: (spikes[index].rise_db, spikes[index].level_db))
    shares = [0.0] * len(spikes)
    for position, index in enumerate(order):
        shares[index] = position / (len(spikes) - 1)
    return shares


def _chat_reason(moment: ChatMoment, language: Language) -> str:
    if moment.detector == "clip":
        return ("Kein Chat-Ausschlag, aber ein Clip-Signal." if language == "de"
                else "No chat spike, but a clip signal.")
    if moment.detector == "content":
        label = CATEGORY_LABELS[language][moment.dominant_category]
        if language == "de":
            text = (f"Deutliche Reaktion im kleinen Chat: {moment.chatters} Chatter, "
                    f"Reaktionsstärke {moment.content_score:.1f} über dem Normalwert")
            return text + (f", überwiegend {label}." if moment.dominant_category != "reaction"
                           else ".")
        text = (f"Clear reaction in a small chat: {moment.chatters} chatters, reaction "
                f"strength {moment.content_score:.1f} above normal")
        return text + (f", mostly {label}." if moment.dominant_category != "reaction" else ".")
    ratio = moment.chatters / max(moment.baseline_chatters, 1)
    label = CATEGORY_LABELS[language][moment.dominant_category]
    share = round(moment.reaction_share * 100)
    if language == "de":
        text = (f"Chat-Ausschlag: {moment.chatters} verschiedene Chatter in wenigen Sekunden "
                f"(etwa {ratio:.1f}× so viele wie normal), {share} % mit Reaktions-Emotes")
        if moment.dominant_category != "reaction":
            text += f", überwiegend {label}"
    else:
        text = (f"Chat spike: {moment.chatters} different chatters within seconds "
                f"(about {ratio:.1f}× the usual rate), {share}% with reaction emotes")
        if moment.dominant_category != "reaction":
            text += f", mostly {label}"
    return text + "."


def _clip_reason(moment: ChatMoment, language: Language) -> str:
    if language == "de":
        parts = []
        if moment.clip_calls:
            parts.append("jemand fordert einen Clip („clip it“, !clip)")
        if moment.clip_links:
            parts.append("ein Clip dieser Stelle wurde im Chat gepostet")
        return "Clip-Signal: " + " und ".join(parts) + "."
    parts = []
    if moment.clip_calls:
        parts.append("someone asks for a clip (“clip it”, !clip)")
    if moment.clip_links:
        parts.append("a clip of this moment was posted in chat")
    return "Clip signal: " + " and ".join(parts) + "."


def _audio_reason(spike: AudioSpike, language: Language) -> str:
    if language == "de":
        return f"Plötzlicher Lautstärke-Anstieg um {spike.rise_db:.0f} dB."
    return f"Sudden loudness increase of {spike.rise_db:.0f} dB."


def _alert_reason(kind: str, language: Language) -> str:
    label = ALERT_LABELS[language].get(kind, kind)
    if language == "de":
        return f"Achtung: kurz davor gab es ein {label}-Ereignis – evtl. nur eine Alert-Reaktion."
    return f"Note: a {label} event happened just before – this may only be an alert reaction."


def _quiet_chat_reason(language: Language) -> str:
    if language == "de":
        return "Der Chat hat hier nicht auffällig reagiert."
    return "The chat did not react noticeably here."


def _window(anchor: float, duration: float | None, settings: HuntSettings) -> tuple[float, float]:
    start = anchor - settings.pre_roll_seconds
    end = anchor + settings.post_roll_seconds
    length = min(max(end - start, settings.min_clip_seconds), settings.max_clip_seconds)
    start = max(0.0, start)
    end = start + length
    if duration is not None and end > duration:
        end = duration
        start = max(0.0, end - length)
    return round(start, 1), round(end, 1)


def build_candidates(moments: list[ChatMoment], chat: ChatStats | None,
                     spikes: list[AudioSpike], duration: float | None,
                     settings: HuntSettings, *,
                     twitch_video_id: str | None = None) -> list[ClipCandidate]:
    language = settings.language
    chat_level = chat.level if chat else None
    raw: list[dict] = []
    used_spikes: set[int] = set()
    shares = _rank_shares(spikes)

    for moment in sorted(moments, key=lambda item: -item.z_score):
        low = moment.event_seconds - settings.match_tolerance_seconds
        high = moment.peak_seconds + 2
        options = [(index, spike) for index, spike in enumerate(spikes)
                   if index not in used_spikes and low <= spike.peak_seconds <= high]
        match = max(options, key=lambda item: item[1].rise_db) if options else None
        chat_s = _chat_strength(moment)
        reasons = [_chat_reason(moment, language)]
        if moment.clip_calls or moment.clip_links:
            reasons.append(_clip_reason(moment, language))
        if match:
            used_spikes.add(match[0])
            spike = match[1]
            score = 0.6 * chat_s + 0.4 * _audio_strength(spike, shares[match[0]]) + 0.2
            anchor = spike.peak_seconds
            reasons.append(_audio_reason(spike, language))
            signals = ["chat", "audio"]
        else:
            spike = None
            score = 0.85 * chat_s
            anchor = moment.event_seconds
            signals = ["chat"]
        if moment.alert_nearby and not moment.clip_links:
            # Kurz nach Abo, Geschenk, Raid oder Bits reagiert der Chat auf den Alert, nicht
            # auf den Stream (auch Emote-Spam). Nur ein Clip-Link widerlegt das.
            score *= 0.35
            reasons.append(_alert_reason(moment.alert_nearby, language))
        raw.append({"anchor": anchor, "score": min(1.0, score), "moment": moment,
                    "spike": spike, "signals": signals, "reasons": reasons,
                    "tiebreak": moment.z_score + moment.content_score})

    for index, spike in enumerate(spikes):
        if index in used_spikes:
            continue
        # Lautstärke allein ist ein schwaches Signal, sobald es einen Chat gibt: Sie darf
        # Chat-Reaktionen nicht pauschal verdrängen.
        weight = {"active": 0.3, "low": 0.4}.get(chat_level or "", 0.9)
        reasons = [_audio_reason(spike, language)]
        if chat_level in {"active", "low"}:
            reasons.append(_quiet_chat_reason(language))
        raw.append({"anchor": spike.peak_seconds,
                    "score": weight * _audio_strength(spike, shares[index]),
                    "moment": None, "spike": spike, "signals": ["audio"], "reasons": reasons,
                    "tiebreak": spike.rise_db + spike.level_db / 100})

    chosen: list[dict] = []
    for item in sorted(raw, key=lambda entry: (-entry["score"], -entry["tiebreak"],
                                               entry["anchor"])):
        start, end = _window(item["anchor"], duration, settings)
        if end - start < 3:
            continue
        overlapping = any(
            min(end, other["end"]) - max(start, other["start"])
            > 0.5 * min(end - start, other["end"] - other["start"])
            for other in chosen
        )
        if overlapping:
            continue
        item["start"], item["end"] = start, end
        chosen.append(item)
        if len(chosen) >= settings.max_candidates:
            break

    candidates = []
    for rank, item in enumerate(chosen, start=1):
        moment: ChatMoment | None = item["moment"]
        spike: AudioSpike | None = item["spike"]
        score = round(item["score"] * 100)
        both = moment is not None and spike is not None
        if both and score >= 45:
            confidence = "high"
        elif both or score >= 40:
            confidence = "medium"
        else:
            confidence = "low"
        candidates.append(ClipCandidate(
            rank=rank,
            start_seconds=item["start"],
            end_seconds=item["end"],
            anchor_seconds=round(item["anchor"], 1),
            score=score,
            confidence=confidence,
            category=moment.dominant_category if moment else "loud",
            signals=item["signals"],
            origin="chat" if moment else "audio",
            chat=ChatEvidence(
                z_score=moment.z_score, chatters=moment.chatters,
                baseline_chatters=moment.baseline_chatters,
                reaction_share=moment.reaction_share, categories=moment.categories,
                alert_nearby=moment.alert_nearby, sample_messages=moment.sample_messages,
                detector=moment.detector, content_score=moment.content_score,
                clip_calls=moment.clip_calls, clip_links=moment.clip_links,
            ) if moment else None,
            audio=AudioEvidence(rise_db=spike.rise_db, level_db=spike.level_db) if spike else None,
            reasons=item["reasons"],
            vod_link=twitch_vod_link(twitch_video_id, item["start"]) if twitch_video_id else None,
        ))
    return candidates


def limitations(language: Language, mode: str, chat: ChatStats | None,
                marks: MarkSummary | None = None) -> list[str]:
    de = language == "de"
    items = [
        "Kandidaten sind Stellen zum Ansehen, keine Vorhersage, ob ein Clip gut ankommt."
        if de else "Candidates are moments to review, not a prediction of clip performance.",
        "Leise Komik ohne Chat-Reaktion und rein visuelle Momente können fehlen."
        if de else "Quiet humour without chat reaction and purely visual moments can be missed.",
        "Schwellenwerte sind an echten Twitch-Streams eingestellt; für den eigenen Kanal "
        "lassen sie sich weiter verfeinern."
        if de else "Thresholds are tuned on real Twitch streams and can be refined for your "
        "own channel.",
    ]
    if marks is not None and not marks.counts:
        items.append(
            "Keine Markierungen gefunden. Am zuverlässigsten: Während des Streams einen "
            "Stream-Marker setzen, wenn etwas passiert (siehe Anleitung)."
            if de else "No marks found. Most reliable: add a stream marker during the stream "
            "whenever something happens (see guide).")
    if mode == "audio" or (chat and chat.level != "active"):
        items.append(
            "Ohne aktiven Chat beruht die Auswahl fast nur auf Lautstärke – mehr Fehlalarme."
            if de else "Without an active chat the selection relies on loudness – more false hits."
        )
    if "chat" in mode:
        items.append(
            "Die Chat-Verzögerung ist geschätzt; Clip-Grenzen vor dem Export prüfen."
            if de else "Chat delay is estimated; check clip boundaries before exporting."
        )
    return items
