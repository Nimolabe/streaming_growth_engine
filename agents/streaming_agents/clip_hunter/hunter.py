"""Gesamtablauf: Aufnahme und/oder Chat-Mitschnitt rein, sortierte Clip-Kandidaten raus."""
from pathlib import Path

from .audio_signal import MediaError, audio_levels, detect_spikes, probe_media
from .chat_signal import analyze_chat
from .fusion import build_candidates, limitations
from .hybrid import combine
from .markers import Mark, chat_marks, group_marks
from .models import (
    AudioSpike,
    ChatLog,
    ChatMoment,
    ChatStats,
    HuntResult,
    HuntSettings,
    MarkSummary,
)
from .sound_events import SoundTrack, sound_marks, sound_moments
from .voice import Transcript, voice_marks, voice_moments


def _alignment_note(language: str, used_recording_start: bool, offset: float) -> str | None:
    if not used_recording_start and not offset:
        return None
    if language == "de":
        note = ("Chat-Zeiten wurden ab Beginn des Mitschnitts gerechnet, weil keine VOD-Startzeit "
                "angegeben war. Wurde der Mitschnitt nicht genau beim Stream-Start begonnen, "
                "mit --vod-start oder --twitch-video ausrichten."
                if used_recording_start else "")
        if offset:
            note = (note + " " if note else "") + f"Manuelle Chat-Verschiebung: {offset:+.1f} s."
        return note
    note = ("Chat times were measured from the start of the recording because no VOD start "
            "was given. If recording did not start with the stream, align with --vod-start "
            "or --twitch-video." if used_recording_start else "")
    if offset:
        note = (note + " " if note else "") + f"Manual chat offset: {offset:+.1f} s."
    return note


def hunt(*, recording: str | Path | None = None, chat_log: ChatLog | None = None,
         vod_start: float | None = None, settings: HuntSettings | None = None,
         twitch_video_id: str | None = None, marks: list[Mark] | None = None,
         skipped_sources: list[str] | None = None, transcript: Transcript | None = None,
         levels: list[tuple[float, float]] | None = None,
         sounds: SoundTrack | None = None) -> HuntResult:
    """Analysiert eine Aufnahme (Audio) und/oder einen Chat-Mitschnitt.

    Mit ``settings.marks`` (Standard) gilt die Strategie „Hybrid“: ``marks`` (Stream-Marker,
    Zuschauer-Clips) und Markier-Befehle aus dem Chat kommen zuerst, Chat-Reaktionen und
    Lautstärke danach. ``skipped_sources`` nennt übersprungene Quellen (z. B. ohne Anmeldung).
    ``transcript`` (Whisper mit Wortzeiten) liefert Reaktionen in der Stimme des Streamers;
    ``levels`` sind bereits gemessene Lautstärken der Aufnahme (spart eine zweite Messung).
    ``sounds`` (Klassifikator für Geräusche) liefert Lachen, Schreien und Jubeln des Streamers.
    """
    settings = settings or HuntSettings()
    if (recording is None and chat_log is None and not marks and transcript is None
            and sounds is None):
        raise ValueError("Es wird eine Aufnahme, ein Chat-Mitschnitt oder beides benötigt.")

    duration: float | None = None
    spikes: list[AudioSpike] = []
    audio_frames: list[tuple[float, float]] = []
    audio_used = False
    if recording is not None:
        info = probe_media(recording)
        duration = info.duration_seconds
        if info.has_audio:
            if levels is None:
                levels = audio_levels(recording, settings.audio_frame_seconds,
                                      duration_hint=duration)
            audio_frames = levels
            spikes = detect_spikes(levels, settings)
            audio_used = True
        elif chat_log is None:
            raise MediaError("Die Aufnahme hat keine Tonspur.")

    moments: list[ChatMoment] = []
    chat_stats: ChatStats | None = None
    used_recording_start = False
    if chat_log is not None:
        if vod_start is None:
            vod_start = chat_log.header.started_at
            # TwitchDownloader-Dateien enthalten die echte VOD-Startzeit.
            used_recording_start = chat_log.header.source != "twitchdownloader"
        # Im Hybrid-Modus werden „clip it“, !clip und Clip-Links zu Markierungen und zählen
        # nicht zusätzlich als Chat-Reaktion.
        chat_settings = (settings.model_copy(update={"chat_clip_signals": False})
                         if settings.marks else settings)
        moments, chat_stats = analyze_chat(chat_log, chat_settings, vod_start, duration)
        if duration is None and chat_log.messages:
            duration = max(0.0, chat_log.messages[-1].ts - vod_start
                           + settings.chat_offset_seconds)

    mode = ("chat+audio" if audio_used and chat_log is not None
            else "audio" if audio_used else "chat")
    candidates = build_candidates(moments, chat_stats, spikes, duration, settings,
                                  twitch_video_id=twitch_video_id)
    summary: MarkSummary | None = None
    if settings.marks:
        all_marks = list(marks or [])
        if chat_log is not None and vod_start is not None:
            from_chat = chat_marks(chat_log, settings, vod_start, duration)
            all_marks += from_chat
            if chat_stats is not None:
                chat_stats = chat_stats.model_copy(update={"clip_signals": sum(
                    1 for mark in from_chat if mark.kind in {"call", "link", "clip_command"})})
        if transcript is not None:
            all_marks += voice_marks(voice_moments(transcript, audio_frames,
                                                   language=settings.language),
                                     settings.language)
        if sounds is not None:
            all_marks += sound_marks(sound_moments(sounds), settings.language)
        if duration is None and all_marks:
            duration = max(mark.end_seconds or mark.at_seconds + settings.mark_after_seconds
                           for mark in all_marks)
        counts: dict[str, int] = {}
        for mark in all_marks:
            counts[mark.source] = counts.get(mark.source, 0) + 1
        summary = MarkSummary(counts=counts, skipped=list(skipped_sources or []))
        groups = group_marks(all_marks, settings, duration)
        candidates = combine(candidates, groups, settings, levels=audio_frames,
                             twitch_video_id=twitch_video_id)
    return HuntResult(
        language=settings.language,
        duration_seconds=round(duration, 1) if duration is not None else None,
        mode=mode,
        chat=chat_stats,
        audio_spikes_found=len(spikes),
        chat_moments_found=len(moments),
        alignment_note=_alignment_note(settings.language, used_recording_start,
                                       settings.chat_offset_seconds) if chat_log else None,
        marks=summary,
        candidates=candidates,
        limitations=limitations(settings.language, mode, chat_stats, summary),
    )
