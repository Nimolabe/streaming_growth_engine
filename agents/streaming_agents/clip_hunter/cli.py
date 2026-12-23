"""Kommandozeile des Clip Hunter.

Beispiele:
  python -m streaming_agents.clip_hunter record-chat meinkanal --out chat.jsonl
  python -m streaming_agents.clip_hunter analyze --video vod.mp4 --chat chat.jsonl \
      --twitch-video 2345678901 --report bericht.html --export-dir clips --vertical
  python -m streaming_agents.clip_hunter analyze --video vod.mp4 --chat chat.jsonl \
      --ai --transcribe --report bericht.html   # KI-Stufe, Standard: lokales Ollama
  python -m streaming_agents.clip_hunter sounds --video vod.m4a --out geraeusche.json
  python -m streaming_agents.clip_hunter viewer-clips --twitch-video 2345678901 --out clips.json
  python -m streaming_agents.clip_hunter evaluate --result ergebnis.json --viewer-clips clips.json
  python -m streaming_agents.clip_hunter import-twitchdownloader chat.json --out chat.jsonl
  python -m streaming_agents.clip_hunter evaluate --twitch-video 2345678901 --chat chat.json \
      --video audio.m4a          # Zuschauer-Clips von Twitch holen und Treffer messen
  python -m streaming_agents.clip_hunter twitch-login --save   # für eigene Stream-Marker
  python -m streaming_agents.clip_hunter cut-marks --video vod.mp4 --twitch-video 2345678901 \
      --chat chat.json --out-dir clips --vertical   # alle Markierungen direkt schneiden
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from .ai_stage import AiError, OpenAICompatibleModel, WhisperTranscriber, review_candidates
from .audio_signal import MediaError, probe_media
from .benchmark import BenchmarkError, evaluate, load_lightor
from .chat_log import ChatLogError, ChatLogWriter
from .clip_texts import resolve_game
from .evaluation import (
    EvaluationReport,
    TimeHitReport,
    evaluate_against_viewer_clips,
    evaluate_time_hits,
)
from .export import chosen_length, clip_bounds, export_candidates
from .fusion import CATEGORY_LABELS, format_hms
from .hunter import hunt
from .hybrid import origin_label
from .make_clips import (
    MakeClipsError,
    MakeOptions,
    find_job,
    load_job,
    load_marks_file,
    make_clips,
    parse_at,
    plan_clips,
    read_word_list,
    rerender,
    transcript_sections,
    write_report,
)
from .markers import (
    Mark,
    chat_marks,
    format_clip_length,
    marks_from_stream_markers,
    marks_from_viewer_clips,
)
from .models import ChatLogHeader, HuntResult, HuntSettings
from .report import render_report
from .sound_events import (
    SoundClassifier,
    SoundError,
    SoundTrack,
    decode_chunks,
    load_sounds,
    save_sounds,
)
from .subtitles import SubtitleError, parse_color
from .twitch_api import HelixClient, TwitchApiError, VideoInfo, ViewerClip, parse_video_id
from .twitch_auth import (
    TwitchLoginRequired,
    TwitchUserAuth,
    UserToken,
    delete_login,
    device_client_id,
    login_file,
    read_login,
    save_login,
    saved_token,
)
from .twitch_irc import ChannelNameError, TwitchChatRecorder, normalize_channel
from .twitchdownloader import load_chat_file, read_twitchdownloader
from .vertical import (
    DEFAULT_TEMPLATE,
    FACECAM_TEMPLATES,
    TEMPLATES,
    LayoutError,
    facecam_from_layout,
    missing_facecam_message,
    parse_facecam,
    probe_video,
)
from .voice import (
    StoredTranscript,
    Transcript,
    VoiceError,
    WhisperWords,
    load_transcript,
    plan_sections,
    save_transcript,
)

_CLIPS = TypeAdapter(list[ViewerClip])


class CliError(Exception):
    pass


def _new_file(path: str, overwrite: bool) -> Path:
    target = Path(path).expanduser()
    if target.exists() and not overwrite:
        raise CliError(f"{target} existiert bereits (mit --overwrite ersetzen).")
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _parse_vod_start(value: str) -> float:
    try:
        moment = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise CliError("--vod-start erwartet z. B. 2026-11-14T18:00:05+01:00") from exc
    if moment.tzinfo is None:
        moment = moment.astimezone()  # ohne Zeitzone: lokale Zeit des Rechners
    return moment.timestamp()


def _print(text: str = "") -> None:
    print(text, flush=True)


def cmd_record_chat(args: argparse.Namespace) -> int:
    channel = normalize_channel(args.channel)
    target = _new_file(args.out, args.overwrite)
    bots = [name.strip() for name in (args.bots or "").split(",") if name.strip()]
    header = ChatLogHeader(channel=channel, started_at=time.time())
    with ChatLogWriter(target, header, overwrite=True) as writer:
        _print(f"Schneide den Chat von #{channel} mit → {target}")
        _print("Beenden mit Strg+C. Die Datei wird laufend gespeichert.")
        recorder = TwitchChatRecorder(
            channel, writer, extra_bot_names=bots,
            max_seconds=args.minutes * 60 if args.minutes else None, log=_print)
        stats = recorder.run()
    _print(f"Fertig ({stats.stopped_by or 'beendet'}): {stats.messages} Nachrichten, "
           f"{stats.events} Ereignisse (Subs, Raids, Bits), {stats.reconnects} Neuverbindungen.")
    return 0


def _settings(args: argparse.Namespace) -> HuntSettings:
    values = {"language": args.lang, "max_candidates": args.max,
              "chat_offset_seconds": args.chat_offset}
    if args.pre_roll is not None:
        values["pre_roll_seconds"] = args.pre_roll
    if args.post_roll is not None:
        values["post_roll_seconds"] = args.post_roll
    if getattr(args, "no_marks", False):
        values["marks"] = False
    if getattr(args, "mark_before", None) is not None:
        values["mark_before_seconds"] = args.mark_before
    if getattr(args, "mark_after", None) is not None:
        values["mark_after_seconds"] = args.mark_after
    return HuntSettings(**values)


def _load_clips(path: str) -> list[ViewerClip]:
    try:
        return _CLIPS.validate_json(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise CliError(f"Zuschauer-Clips aus {path} konnten nicht gelesen werden.") from exc


_ORIGIN_SHORT = {"streamer_marker": "Stream-Marker", "viewer_clip": "Zuschauer-Clips",
                 "chat_command": "Markierungen im Chat", "voice": "Stimme",
                 "sound": "Geräusche",
                 "chat": "Chat-Reaktionen", "audio": "Lautstärke"}


def _interactive_login(auth: TwitchUserAuth) -> UserToken:
    code = auth.start()
    _print(f"Twitch-Anmeldung: Öffne {code.verification_uri} im Browser und bestätige den "
           f"Code {code.user_code} (gültig {code.expires_in // 60} Minuten).")
    _print("Warte auf die Bestätigung … (Abbrechen mit Strg+C)")
    return auth.validate(auth.wait_for_token(code))


def _streamer_marks(video_id: str, *, login: bool) -> tuple[list[Mark], str | None]:
    """Stream-Marker des Streamers – ohne Anmeldung freundlich überspringen."""
    try:
        auth = TwitchUserAuth(device_client_id())
        token = _interactive_login(auth) if login else saved_token(auth)
        markers = auth.get_stream_markers(token, video_id)
    except TwitchLoginRequired as exc:
        return [], (f"Stream-Marker ({exc} Mit „twitch-login --save“ einmal anmelden oder "
                    "--login angeben.)")
    except TwitchApiError as exc:
        return [], f"Stream-Marker ({exc})"
    marks = marks_from_stream_markers(markers)
    _print(f"Stream-Marker von Twitch: {len(marks)}")
    return marks, None


def _viewer_clip_marks(video: VideoInfo | None, video_id: str,
                       client: HelixClient | None = None) -> tuple[list[Mark], str | None]:
    try:
        client = client or HelixClient.from_env()
        video = video or client.get_video(video_id)
        clips = client.get_viewer_clips(video)
    except TwitchApiError as exc:
        return [], f"Zuschauer-Clips ({exc})"
    _print(f"Zuschauer-Clips von Twitch: {len(clips)}")
    return marks_from_viewer_clips(clips), None


def _collect_marks(args: argparse.Namespace, video_id: str | None, video: VideoInfo | None, *,
                   viewer_clips: bool) -> tuple[list[Mark], list[str]]:
    marks: list[Mark] = []
    skipped: list[str] = []
    if not video_id:
        return marks, skipped
    found, reason = _streamer_marks(video_id, login=getattr(args, "login", False))
    marks += found
    if reason:
        skipped.append(reason)
    if viewer_clips:
        found, reason = _viewer_clip_marks(video, video_id)
        marks += found
        if reason:
            skipped.append(reason)
    return marks, skipped


def _voice_transcript(args: argparse.Namespace, focus: list[float] | None = None
                      ) -> Transcript | None:
    """Transkript für das Stimm-Signal: aus einer Datei oder jetzt lokal mit Whisper."""
    if getattr(args, "transcript", None):
        transcript = load_transcript(args.transcript)
        _print(f"Transkript geladen: {len(transcript.segments)} Sprachabschnitte.")
        return transcript
    if not getattr(args, "voice", False):
        return None
    if not args.video:
        raise CliError("Für --voice wird --video (Aufnahme oder Audiodatei) benötigt.")
    duration = probe_media(args.video).duration_seconds
    scope_focus = getattr(args, "voice_scope", "all") == "focus" and focus is not None
    sections = plan_sections(duration, focus if scope_focus else None)
    minutes = sum(end - start for start, end in sections) / 60
    _print(f"Stimme: {minutes:.0f} Minuten Ton werden lokal transkribiert (Whisper "
           f"„{args.whisper_model}“). Auf einer normalen CPU dauert das grob die halbe bis "
           "ganze Länge; schneller: --voice-scope focus oder ein kleineres Modell (base).")
    language = None if args.voice_language == "auto" else args.voice_language
    transcript = WhisperWords(args.whisper_model, language).transcribe(
        args.video, sections, progress=_print)
    if getattr(args, "transcript_out", None):
        target = save_transcript(transcript, _new_file(args.transcript_out, args.overwrite))
        _print(f"Transkript gespeichert: {target} (mit --transcript wiederverwenden)")
    return transcript


def _classify_sounds(recording: str, overwrite: bool, out: str | None = None, *,
                     start: float = 0.0, end: float | None = None) -> SoundTrack:
    duration = probe_media(recording).duration_seconds
    end = duration if end is None else min(end, duration)
    _print(f"Geräusche: {(end - start) / 60:.0f} Minuten Ton werden lokal klassifiziert "
           "(etwa 1–2 Minuten pro Stunde VOD auf einer normalen CPU).")
    track = SoundClassifier().classify(decode_chunks(recording, start=start, end=end), end,
                                       progress=_print)
    if out:
        target = save_sounds(track, _new_file(out, overwrite))
        _print(f"Geräusche gespeichert: {target} (mit --sounds-file wiederverwenden)")
    return track


def _sound_track(args: argparse.Namespace) -> SoundTrack | None:
    """Geräusch-Spur: aus einer Datei oder jetzt lokal mit dem Klassifikator."""
    if getattr(args, "sounds_file", None):
        track = load_sounds(args.sounds_file)
        _print(f"Geräusche geladen: {round(track.duration_seconds / 60)} Minuten.")
        return track
    if not getattr(args, "sounds", False):
        return None
    if not args.video:
        raise CliError("Für --sounds wird --video (Aufnahme oder Audiodatei) benötigt.")
    return _classify_sounds(args.video, args.overwrite, getattr(args, "sounds_out", None))


def _check_sound_args(args: argparse.Namespace, marks: bool) -> None:
    if args.sounds and args.sounds_file:
        raise CliError("Entweder --sounds (jetzt klassifizieren) oder --sounds-file (Datei).")
    if args.sounds_out and not args.sounds:
        raise CliError("--sounds-out gilt nur zusammen mit --sounds.")
    if (args.sounds or args.sounds_file) and not marks:
        raise CliError("--sounds/--sounds-file gelten nicht zusammen mit --no-marks.")


def _focus(result: HuntResult) -> list[float]:
    return [item.anchor_seconds for item in result.candidates]


def _summary(result: HuntResult) -> None:
    labels = CATEGORY_LABELS[result.language]
    _print(f"\nModus: {result.mode} · Chat-Momente: {result.chat_moments_found} · "
           f"Audio-Spitzen: {result.audio_spikes_found}")
    if result.alignment_note:
        _print(f"Hinweis: {result.alignment_note}")
    if not result.candidates:
        _print("Keine Kandidaten gefunden.")
        return
    if result.marks is not None:
        counts = ", ".join(f"{count} × {_ORIGIN_SHORT.get(source, source)}"
                           for source, count in result.marks.counts.items()) or "keine"
        _print(f"Markierungen: {counts}")
        for reason in result.marks.skipped:
            _print(f"Übersprungen: {reason}")
    _print(f"{'#':>3}  {'von':>8}  {'bis':>8}  {'Länge':>8}  {'Art':<10} {'Wert':>4}  "
           f"{'Sicherheit':<10}  Herkunft")
    for item in result.candidates:
        start, end = clip_bounds(item)
        ai = ""
        if item.ai is not None:
            ai = ("  KI ✓ " if item.ai.clipworthy else "  KI ✗ ") + item.ai.title
        chosen = chosen_length(item)
        chosen_text = f" · gewählt {format_clip_length(chosen)}" if chosen else ""
        _print(f"{item.rank:>3}  {format_hms(start):>8}  "
               f"{format_hms(end):>8}  {format_clip_length(end - start):>8}  "
               f"{labels[item.category]:<10} {item.score:>4}  {item.confidence:<10}  "
               f"{origin_label(item, result.language)}{chosen_text}{ai}")


def cmd_analyze(args: argparse.Namespace) -> int:
    if not args.video and not args.chat:
        raise CliError("Bitte --video und/oder --chat angeben.")
    if args.login and (args.no_marks or not args.twitch_video):
        raise CliError("--login gilt nur zusammen mit --twitch-video (und ohne --no-marks).")
    if args.vertical and not args.export_dir:
        raise CliError("--vertical gilt nur zusammen mit --export-dir.")
    if args.export_dir and not args.video:
        raise CliError("Für --export-dir wird --video benötigt.")
    if args.compare and not args.twitch_video:
        raise CliError("--compare braucht --twitch-video.")
    if args.compare and args.viewer_clips:
        raise CliError("Entweder --compare oder --viewer-clips angeben, nicht beides.")
    if args.voice and args.transcript:
        raise CliError("Entweder --voice (jetzt transkribieren) oder --transcript (Datei).")
    if args.transcript_out and not args.voice:
        raise CliError("--transcript-out gilt nur zusammen mit --voice.")
    _check_sound_args(args, not args.no_marks)
    if (args.transcribe or args.ai_model or args.ai_max is not None) and not args.ai:
        raise CliError("--transcribe, --ai-model und --ai-max gelten nur zusammen mit --ai.")
    if args.transcribe and not args.video:
        raise CliError("Für --transcribe wird --video benötigt.")
    if args.ai_max is not None and not 1 <= args.ai_max <= 10:
        raise CliError("--ai-max erlaubt 1 bis 10 Kandidaten.")
    out = _new_file(args.out, args.overwrite) if args.out else None
    report_path = _new_file(args.report, args.overwrite) if args.report else None
    settings = _settings(args)
    chat_log = _read_chat(args.chat, args.bots) if args.chat else None
    if chat_log and chat_log.skipped_lines:
        _print(f"Hinweis: {chat_log.skipped_lines} unlesbare Zeilen im Chat-Mitschnitt übersprungen.")

    video_id = None
    vod_start = _parse_vod_start(args.vod_start) if args.vod_start else None
    video: VideoInfo | None = None
    if args.twitch_video:
        video_id = parse_video_id(args.twitch_video)
        if vod_start is None and chat_log is not None and _has_vod_start(chat_log):
            vod_start = chat_log.header.started_at
        # Twitch nur fragen, wenn es nötig ist: Startzeit für den Chat oder Zuschauer-Clips.
        if (chat_log is not None and vod_start is None) or args.compare:
            video = HelixClient.from_env().get_video(video_id)
            if vod_start is None:
                vod_start = video.started_at
                _print(f"VOD-Start laut Twitch: {video.created_at.isoformat()}")

    # KI vor der Analyse vorbereiten, damit Einstellungsfehler sofort auffallen.
    ai_model = OpenAICompatibleModel.from_env(args.ai_model) if args.ai else None
    transcript = None
    if (args.voice or args.transcript) and not settings.marks:
        raise CliError("--voice/--transcript gelten nicht zusammen mit --no-marks.")
    if args.transcript or (args.voice and args.voice_scope == "all"):
        transcript = _voice_transcript(args)
    sounds = _sound_track(args)
    transcriber = WhisperTranscriber(args.whisper_model) if args.transcribe else None
    if ai_model is not None and not ai_model.is_local:
        _print("Hinweis: Das Sprachmodell läuft nicht auf diesem Rechner – Chat-Auszüge"
               + (" und Transkripte" if transcriber else "") + " werden an "
               + ai_model.base_url + " gesendet (dort können Kosten entstehen).")

    marks: list[Mark] = []
    skipped: list[str] = []
    if settings.marks and video_id:
        # Zuschauer-Clips sind entweder Markierung oder Messlatte – nie beides (zirkulär).
        measuring = bool(args.compare or args.viewer_clips)
        marks, skipped = _collect_marks(args, video_id, video,
                                        viewer_clips=not args.no_viewer_clips and not measuring)
        if measuring and not args.no_viewer_clips:
            _print("Hinweis: Zuschauer-Clips dienen hier als Messlatte und zählen deshalb nicht "
                   "als Markierung.")
    _print("Analysiere … (lange VODs brauchen einige Minuten)")
    result = hunt(recording=args.video, chat_log=chat_log, vod_start=vod_start,
                  settings=settings, twitch_video_id=video_id, marks=marks,
                  skipped_sources=skipped, transcript=transcript, sounds=sounds)
    if args.voice and transcript is None:
        # --voice-scope focus: nur rund um die bisher gefundenen Stellen transkribieren.
        transcript = _voice_transcript(args, _focus(result))
        result = hunt(recording=args.video, chat_log=chat_log, vod_start=vod_start,
                      settings=settings, twitch_video_id=video_id, marks=marks,
                      skipped_sources=skipped, transcript=transcript, sounds=sounds)
    if transcript is not None and ai_model is not None and transcriber is None:
        transcriber = StoredTranscript(transcript)  # KI nutzt das fertige Transkript
    if ai_model is not None and result.candidates:
        if not chat_log and not transcriber:
            _print("Hinweis: Ohne Chat braucht die KI-Stufe --transcribe oder --voice; sie wird "
                   "übersprungen.")
        else:
            outcome = review_candidates(
                result, ai_model, settings=settings, chat_log=chat_log, vod_start=vod_start,
                recording=args.video, transcriber=transcriber,
                max_candidates=min(args.ai_max or 8, len(result.candidates)), progress=_print)
            for warning in outcome.warnings:
                _print(f"KI-Hinweis: {warning}")
            result = outcome.result
            _print(f"KI-Stufe: {outcome.reviewed} Kandidaten geprüft mit {ai_model.model}.")
    _summary(result)

    evaluation: EvaluationReport | None = None
    clips: list[ViewerClip] | None = None
    if args.viewer_clips:
        clips = _load_clips(args.viewer_clips)
    elif args.compare and video is not None:
        clips = HelixClient.from_env().get_viewer_clips(video)
    if clips is not None:
        evaluation = evaluate_against_viewer_clips(result.candidates, clips,
                                                   top_n=min(10, settings.max_candidates),
                                                   language=settings.language)
        _print(f"\nAbgleich mit {evaluation.viewer_clips} Zuschauer-Clips "
               f"({evaluation.community_moments} Momente): Abdeckung "
               f"{_pct(evaluation.coverage)}, Trefferquote Top {evaluation.top_n} "
               f"{_pct(evaluation.precision_at_n)}")

    exported: dict[int, Path] = {}
    if args.export_dir:
        files = export_candidates(args.video, result.candidates, args.export_dir,
                                  vertical=args.vertical)
        exported = {item.rank: path for item, path in zip(result.candidates, files)}
        _print(f"{len(files)} Clips gespeichert in {Path(args.export_dir).resolve()}")

    payload = {"result": json.loads(result.model_dump_json())}
    if evaluation:
        payload["evaluation"] = json.loads(evaluation.model_dump_json())
    if out:
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _print(f"Ergebnis gespeichert: {out}")
    if report_path:
        report_path.write_text(render_report(result, evaluation=evaluation, exported=exported,
                                             report_path=report_path.resolve()),
                               encoding="utf-8")
        _print(f"Bericht gespeichert: {report_path} (im Browser öffnen)")
    if not out and not report_path:
        _print("\n" + json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _read_chat(path: str, bots: str | None = None):
    extra = [name.strip() for name in (bots or "").split(",") if name.strip()]
    return load_chat_file(path, extra_bot_names=extra)


def _has_vod_start(chat_log) -> bool:
    return chat_log.header.source == "twitchdownloader"


def _pct(value: float | None) -> str:
    return "–" if value is None else f"{round(value * 100)} %"


def cmd_viewer_clips(args: argparse.Namespace) -> int:
    target = _new_file(args.out, args.overwrite)
    client = HelixClient.from_env()
    video = client.get_video(args.twitch_video)
    clips = client.get_viewer_clips(video)
    target.write_text(_CLIPS.dump_json(clips, indent=2).decode() + "\n", encoding="utf-8")
    _print(f"{len(clips)} Zuschauer-Clips mit VOD-Position gespeichert: {target}")
    return 0


def _load_result(path: str) -> HuntResult:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        return HuntResult.model_validate(raw.get("result", raw))
    except (OSError, json.JSONDecodeError, ValidationError, AttributeError) as exc:
        raise CliError(f"{path} ist kein Clip-Hunter-Ergebnis.") from exc


def _print_time_hits(report: TimeHitReport) -> None:
    _print(f"\nZuschauer-Clips: {report.viewer_clips} ({report.community_moments} Momente) · "
           f"Treffer = Kandidat höchstens {report.tolerance_seconds:.0f} s neben einem Clip")
    _print(f"{'':>8}  {'Treffer':>9}  {'Quote':>6}  {'Momente gefunden':>17}  "
           f"{'Zufall: Quote':>13}  {'Zufall: Momente':>15}")
    for top in report.tops:
        _print(f"{'Top ' + str(top.top_n):>8}  {top.hits:>4} / {top.candidates:<3} "
               f"{_pct(top.precision):>6}  {top.covered_moments:>8} / {report.community_moments:<6}"
               f"  {_pct(top.random_precision):>13}  {_pct(top.random_coverage):>15}")
    if report.by_origin:
        _print(f"\nNach Herkunft (alle Kandidaten; Zufall {_pct(report.random_precision)}):")
        for item in report.by_origin:
            label = _ORIGIN_SHORT.get(item.origin, {"chat": "Chat", "audio": "Lautstärke"}.get(
                item.origin, item.origin))
            _print(f"  {label:<22} {item.hits:>3} / {item.candidates:<3} Treffer "
                   f"({_pct(item.precision)}) · davon in den Top {max(t.top_n for t in report.tops)}"
                   f": {item.top_hits} / {item.top_candidates}")
    _print(report.note)


def cmd_evaluate(args: argparse.Namespace) -> int:
    if not args.result and not args.chat and not args.video:
        raise CliError("Bitte --result oder --chat/--video angeben.")
    if args.result and (args.chat or args.video):
        raise CliError("Entweder --result oder --chat/--video angeben, nicht beides.")
    if not args.viewer_clips and not args.twitch_video:
        raise CliError("Bitte --twitch-video (Clips von Twitch) oder --viewer-clips angeben.")
    if args.top < 1 or args.top > 50:
        raise CliError("--top erlaubt 1 bis 50.")
    if args.result and (args.no_marks or args.marks_from_viewer_clips or args.login):
        raise CliError("--no-marks, --login und --marks-from-viewer-clips gelten nur beim "
                       "neuen Auswerten (--chat/--video).")
    if args.marks_from_viewer_clips and not args.twitch_video:
        raise CliError("--marks-from-viewer-clips braucht --twitch-video.")
    if args.result and (args.sounds or args.sounds_file or args.sound_variants):
        raise CliError("--sounds, --sounds-file und --sound-variants gelten nur beim neuen "
                       "Auswerten (--chat/--video).")
    _check_sound_args(args, not args.no_marks)
    if args.sound_variants and not (args.sounds or args.sounds_file):
        raise CliError("--sound-variants braucht --sounds oder --sounds-file.")
    if args.result and (args.voice or args.transcript or args.voice_variants):
        raise CliError("--voice, --transcript und --voice-variants gelten nur beim neuen "
                       "Auswerten (--chat/--video).")
    if args.voice and args.transcript:
        raise CliError("Entweder --voice (jetzt transkribieren) oder --transcript (Datei).")
    if args.voice_variants and not (args.voice or args.transcript):
        raise CliError("--voice-variants braucht --voice oder --transcript.")
    if (args.voice or args.transcript) and args.no_marks:
        raise CliError("--voice/--transcript gelten nicht zusammen mit --no-marks.")
    video: VideoInfo | None = None
    client: HelixClient | None = None
    if args.twitch_video:
        client = HelixClient.from_env()
        video = client.get_video(args.twitch_video)
        _print(f"VOD {video.id}: {video.duration_seconds // 60} Minuten")
    if args.result:
        result = _load_result(args.result)
    else:
        chat_log = _read_chat(args.chat, args.bots) if args.chat else None
        vod_start = None
        if chat_log is not None:
            vod_start = (chat_log.header.started_at if _has_vod_start(chat_log)
                         else video.started_at if video else None)
        settings = HuntSettings(language=args.lang, max_candidates=max(15, args.top),
                                chat_clip_signals=not args.without_clip_signals,
                                marks=not args.no_marks)
        marks: list[Mark] = []
        skipped: list[str] = []
        if settings.marks and video is not None:
            # Eigene Stream-Marker nur mit gespeicherter Anmeldung (oder --login).
            found, reason = _streamer_marks(video.id, login=args.login)
            marks += found
            skipped += [reason] if reason else []
            if args.marks_from_viewer_clips:
                _print("Achtung: Zuschauer-Clips sind hier Quelle UND Messlatte (zirkulär). "
                       "Nur zum Ansehen, nicht als Leistung werten.")
                found, reason = _viewer_clip_marks(video, video.id, client)
                marks += found
                skipped += [reason] if reason else []
        focus_scope = bool(args.voice) and args.voice_scope == "focus"
        transcript = None if focus_scope else _voice_transcript(args)
        sounds = _sound_track(args)
        _print("Analysiere … (lange VODs brauchen einige Minuten)")
        result = hunt(recording=args.video, chat_log=chat_log, vod_start=vod_start,
                      settings=settings, twitch_video_id=video.id if video else None,
                      marks=marks, skipped_sources=skipped, transcript=transcript,
                      sounds=sounds)
        if focus_scope:
            # --voice-scope focus: nur rund um die bisher gefundenen Stellen transkribieren.
            transcript = _voice_transcript(args, _focus(result))
            result = hunt(recording=args.video, chat_log=chat_log, vod_start=vod_start,
                          settings=settings, twitch_video_id=video.id if video else None,
                          marks=marks, skipped_sources=skipped, transcript=transcript,
                          sounds=sounds)
        if result.marks is not None:
            for reason in result.marks.skipped:
                _print(f"Übersprungen: {reason}")
        variants: dict[str, HuntResult] = {}
        if args.voice_variants:
            variants.update(_voice_variant_results(args, chat_log, vod_start, settings,
                                                   transcript, video))
        if args.sound_variants:
            variants.update(_sound_variant_results(args, chat_log, vod_start, settings, sounds,
                                                   video))
    if args.viewer_clips:
        clips = _load_clips(args.viewer_clips)
    else:
        clips = client.get_viewer_clips(video)
    duration = (video.duration_seconds if video else result.duration_seconds) or max(
        [clip.vod_offset + clip.duration for clip in clips] + [1.0])
    tops = tuple(sorted({args.top, 15} if args.top <= 15 else {10, args.top}))
    report = evaluate_time_hits(result.candidates, clips, duration, tops=tops,
                                tolerance=args.tolerance, language=result.language)
    _print_time_hits(report)
    if not args.result and (args.voice_variants or args.sound_variants):
        variants["Hybrid gesamt"] = result
        _print("\nGetrennt gemessen (Momente gefunden / Zufall):")
        for name, variant in variants.items():
            hits = evaluate_time_hits(variant.candidates, clips, duration, tops=tops,
                                      tolerance=args.tolerance, language=result.language)
            cells = " · ".join(f"Top {top.top_n}: {top.covered_moments}/{hits.community_moments}"
                               f" (Zufall {top.random_coverage * hits.community_moments:.1f})"
                               if top.random_coverage is not None else f"Top {top.top_n}: –"
                               for top in hits.tops)
            _print(f"  {name:<20} {len(variant.candidates):>3} Stellen · {cells}")
    evaluation = evaluate_against_viewer_clips(result.candidates, clips, top_n=args.top,
                                               language=result.language)
    _print(f"Überlappung der Clip-Fenster: Abdeckung {_pct(evaluation.coverage)} (nach Aufrufen "
           f"{_pct(evaluation.view_weighted_coverage)}) · Trefferquote Top {evaluation.top_n}: "
           f"{_pct(evaluation.precision_at_n)}")
    if args.out:
        target = _new_file(args.out, args.overwrite)
        payload = {"result": json.loads(result.model_dump_json()),
                   "time_hits": json.loads(report.model_dump_json()),
                   "evaluation": json.loads(evaluation.model_dump_json())}
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")
        _print(f"Ergebnis gespeichert: {target}")
    if args.report:
        target = _new_file(args.report, args.overwrite)
        target.write_text(render_report(result, evaluation=evaluation), encoding="utf-8")
        _print(f"Bericht gespeichert: {target}")
    return 0


def cmd_twitch_login(args: argparse.Namespace) -> int:
    auth = TwitchUserAuth(device_client_id())
    token = _interactive_login(auth)
    _print(f"Angemeldet als {token.login or 'unbekannt'} (Berechtigung: "
           f"{', '.join(token.scopes) or 'keine'}).")
    if args.save:
        target = save_login(token, auth.client_id)
        _print(f"Anmeldung gespeichert: {target} (nur für deinen Benutzer lesbar; nie in den "
               "Projektordner kopieren). Abmelden mit „twitch-logout“.")
    else:
        auth.revoke(token.access_token)
        _print("Nicht gespeichert (Token wieder widerrufen). Für spätere Läufe „twitch-login "
               "--save“ oder bei analyze „--login“ verwenden.")
    return 0


def cmd_twitch_logout(args: argparse.Namespace) -> int:
    target = login_file()
    data = read_login(target)
    if delete_login(target):
        _print(f"Gespeicherte Anmeldung gelöscht: {target}")
    else:
        _print("Es war keine Anmeldung gespeichert.")
    if data:
        _print("Zugriff ganz entziehen: auf twitch.tv unter Einstellungen → Verbindungen die "
               "App trennen.")
    return 0


def cmd_markers(args: argparse.Namespace) -> int:
    video_id = parse_video_id(args.twitch_video)
    marks, reason = _streamer_marks(video_id, login=args.login)
    if reason:
        raise CliError(reason)
    for mark in marks:
        length = (f"  (Clip-Länge {format_clip_length(mark.clip_seconds)})"
                  if mark.clip_seconds else "")
        _print(f"  {format_hms(mark.at_seconds):>8}  {mark.description}{length}")
    if args.out:
        target = _new_file(args.out, args.overwrite)
        target.write_text(json.dumps([json.loads(mark.model_dump_json()) for mark in marks],
                                     ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _print(f"Gespeichert: {target}")
    return 0


_MARK_ORIGINS = {"streamer_marker", "viewer_clip", "chat_command"}


def cmd_cut_marks(args: argparse.Namespace) -> int:
    if not args.chat and not args.twitch_video:
        raise CliError("Bitte --chat und/oder --twitch-video angeben (Quellen der Markierungen).")
    settings = HuntSettings(language=args.lang, max_candidates=50,
                            **({"mark_before_seconds": args.mark_before}
                               if args.mark_before is not None else {}),
                            **({"mark_after_seconds": args.mark_after}
                               if args.mark_after is not None else {}))
    chat_log = _read_chat(args.chat, args.bots) if args.chat else None
    video_id = parse_video_id(args.twitch_video) if args.twitch_video else None
    video: VideoInfo | None = None
    vod_start = chat_log.header.started_at if chat_log and _has_vod_start(chat_log) else None
    if video_id and chat_log is not None and vod_start is None:
        video = HelixClient.from_env().get_video(video_id)
        vod_start = video.started_at
    marks, skipped = _collect_marks(args, video_id, video,
                                    viewer_clips=not args.no_viewer_clips)
    _print("Suche Markierungen …")
    result = hunt(recording=args.video, chat_log=chat_log, vod_start=vod_start,
                  settings=settings, twitch_video_id=video_id, marks=marks,
                  skipped_sources=skipped)
    marked = [item for item in result.candidates if item.origin in _MARK_ORIGINS]
    result = result.model_copy(update={"candidates": marked})
    _summary(result)
    if not marked:
        _print("Keine Markierungen gefunden – nichts zu schneiden.")
        return 0
    files = export_candidates(args.video, marked, args.out_dir, vertical=args.vertical)
    _print(f"{len(files)} Clips gespeichert in {Path(args.out_dir).resolve()}")
    if args.report:
        target = _new_file(args.report, args.overwrite)
        exported = {item.rank: path for item, path in zip(marked, files)}
        target.write_text(render_report(result, exported=exported,
                                        report_path=target.resolve()), encoding="utf-8")
        _print(f"Bericht gespeichert: {target}")
    return 0


def _facecam(args: argparse.Namespace, width: int, height: int):
    if args.layout_url and args.facecam:
        raise CliError("Bitte entweder --layout-url oder --facecam angeben, nicht beides.")
    if args.layout_url:
        return facecam_from_layout(args.layout_url, width, height)
    if args.facecam:
        return parse_facecam(args.facecam, width, height)
    return None


def cmd_make_clips(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir).expanduser()
    if args.rerender:
        facecam = None
        if args.layout_url or args.facecam:
            job = load_job(find_job(out_dir, args.rerender))
            probe = probe_video(job.video)
            facecam = _facecam(args, probe.width, probe.height)
        output, _ = rerender(out_dir, args.rerender, template=args.template, facecam=facecam,
                             progress=_print)
        _print(f"Gespeichert: {output}")
        return 0
    if not args.video:
        raise CliError("Bitte --video angeben (die VOD-Datei, z. B. aus TwitchDownloader).")
    template = args.template or DEFAULT_TEMPLATE
    color = parse_color(args.highlight)
    game, alias = resolve_game(args.game)
    probe = probe_video(args.video)
    facecam = _facecam(args, probe.width, probe.height)
    if template in FACECAM_TEMPLATES and facecam is None:
        raise CliError(missing_facecam_message(template))
    settings = HuntSettings(language=args.lang, max_candidates=50,
                            **({"mark_before_seconds": args.mark_before}
                               if args.mark_before is not None else {}),
                            **({"mark_after_seconds": args.mark_after}
                               if args.mark_after is not None else {}))
    notes: list[str] = []
    marks: list[Mark] = []
    if args.marks_file:
        data = load_marks_file(args.marks_file, args.stream)
        marks += data.marks
        _print(f"Marker aus der Datei: {len(data.marks)}"
               + (f" (Kanal {data.channel}" + (f", Start {data.started_at})"
                                               if data.started_at else ")")
                  if data.channel else ""))
        if not game and data.game:
            game, alias = resolve_game(data.game)
    for value in args.at or []:
        marks.append(parse_at(value))
    if args.at:
        _print(f"Von Hand angegeben: {len(args.at)}")
    video_id = parse_video_id(args.twitch_video) if args.twitch_video else None
    if video_id:
        found, skipped = _collect_marks(args, video_id, None,
                                        viewer_clips=not args.no_viewer_clips)
        marks += found
        notes += [f"Übersprungen: {reason}" for reason in skipped]
    if args.chat:
        chat_log = _read_chat(args.chat, args.bots)
        if _has_vod_start(chat_log):
            vod_start = chat_log.header.started_at
        elif video_id:
            vod_start = HelixClient.from_env().get_video(video_id).started_at
        else:
            raise CliError("Für Markierungen aus einem eigenen Chat-Mitschnitt wird die "
                           "Startzeit des VODs gebraucht: --twitch-video angeben oder die "
                           "Chat-Datei aus TwitchDownloader nutzen.")
        found = chat_marks(chat_log, settings, vod_start, probe.duration)
        _print(f"Markierungen im Chat: {len(found)}")
        marks += found
    if not marks:
        _print("Keine Markierungen gefunden – darum keine Clips. Fertige Clips entstehen nur "
               "aus Stellen, die Menschen markiert haben: --marks-file (marker.html → „Als "
               "Datei speichern“), --twitch-video (eigene Stream-Marker) oder --at 0:03:12.")
        return 0
    late = sum(1 for mark in marks if mark.at_seconds > probe.duration + 5)
    if late:
        notes.append(f"{late} Markierung(en) liegen hinter dem Ende des Videos "
                     f"({format_hms(probe.duration)}) – passt das Video zu den Markern?")
        _print(notes[-1])
    clips = plan_clips(marks, settings, probe.duration, args.max_clips)
    if not clips:
        _print("Keine Markierung liegt im Video – darum keine Clips.")
        return 0
    _print(f"{len(clips)} Clips geplant (Vorlage „{template}“, {probe.width}×{probe.height}, "
           f"{probe.fps:.0f} fps).")
    if not game:
        notes.append("Spiel unbekannt – mit --game angeben, dann passen Titel und Hashtags "
                     "besser." if args.lang == "de" else
                     "Game unknown – pass --game for better titles and hashtags.")
    transcript = None
    if args.no_subtitles:
        pass
    elif args.transcript:
        transcript = load_transcript(args.transcript)
    else:
        language = None if args.voice_language == "auto" else args.voice_language
        sections = transcript_sections(clips)
        minutes = sum(end - start for start, end in sections) / 60
        try:
            whisper = WhisperWords(args.whisper_model, language)
            _print(f"Untertitel: {minutes:.1f} Minuten Ton werden lokal transkribiert "
                   f"(Whisper „{args.whisper_model}“, nur die Clip-Abschnitte) …")
            transcript = whisper.transcribe(args.video, sections, progress=_print,
                                            hint_words=read_word_list(args.words))
        except VoiceError as exc:
            notes.append(f"Ohne Untertitel: {exc}")
            _print(notes[-1])
    ai_model = OpenAICompatibleModel.from_env(args.ai_model) if args.ai else None
    if ai_model is not None and not ai_model.is_local:
        _print("Hinweis: Das Sprachmodell läuft nicht auf diesem Rechner – Transkript-Auszüge "
               f"werden an {ai_model.base_url} gesendet (dort können Kosten entstehen).")
    options = MakeOptions(video=Path(args.video).expanduser(), out_dir=out_dir,
                          template=template, facecam=facecam, color=color, language=args.lang,
                          game=game, alias=alias, hook_overlay=args.hook_overlay,
                          overwrite=args.overwrite, subtitles=not args.no_subtitles)
    began = time.perf_counter()
    results, more = make_clips(clips, probe, options, transcript=transcript,
                               ai_model=ai_model, progress=_print)
    notes += more
    report = write_report(results, out_dir, notes, args.lang)
    _print(f"{len(results)} fertige Clips in {out_dir.resolve()} "
           f"({time.perf_counter() - began:.1f} s). Bericht: {report}")
    return 0


def _voice_variant_results(args, chat_log, vod_start, settings: HuntSettings,
                           transcript: Transcript, video: VideoInfo | None
                           ) -> dict[str, HuntResult]:
    """„nur Stimme“ und „Stimme + Chat“ (ohne Markierungen von Menschen) zum Vergleich."""
    video_id = video.id if video else None
    voice_only = hunt(recording=args.video, settings=settings, twitch_video_id=video_id,
                      transcript=transcript)
    voice_only = voice_only.model_copy(update={"candidates": [
        item for item in voice_only.candidates if item.origin == "voice"]})
    with_chat = hunt(recording=args.video, chat_log=chat_log, vod_start=vod_start,
                     settings=settings.model_copy(update={"chat_clip_signals": False}),
                     twitch_video_id=video_id, transcript=transcript)
    return {"nur Stimme": voice_only, "Stimme + Chat": with_chat}


def _sound_variant_results(args, chat_log, vod_start, settings: HuntSettings,
                           sounds: SoundTrack, video: VideoInfo | None
                           ) -> dict[str, HuntResult]:
    """„nur Geräusche“ und „Geräusche + Chat“ (ohne Markierungen von Menschen)."""
    video_id = video.id if video else None
    only = hunt(recording=args.video, settings=settings, twitch_video_id=video_id,
                sounds=sounds)
    only = only.model_copy(update={"candidates": [
        item for item in only.candidates if item.origin == "sound"]})
    with_chat = hunt(recording=args.video, chat_log=chat_log, vod_start=vod_start,
                     settings=settings.model_copy(update={"chat_clip_signals": False}),
                     twitch_video_id=video_id, sounds=sounds)
    return {"nur Geräusche": only, "Geräusche + Chat": with_chat}


def cmd_sounds(args: argparse.Namespace) -> int:
    if not args.out:
        raise CliError("Bitte --out angeben.")
    start = max(0.0, (args.start or 0) * 60)
    end = args.end * 60 if args.end else None
    if end is not None and end <= start:
        raise CliError("--end muss nach --start liegen.")
    track = _classify_sounds(args.video, args.overwrite, args.out, start=start, end=end)
    found = sum(1 for values in track.classes.values() for value in values if value >= 50)
    _print(f"{round(track.duration_seconds / 60)} Minuten klassifiziert "
           f"({found} Sekunden-Werte ≥ 50 %).")
    return 0


def cmd_transcribe(args: argparse.Namespace) -> int:
    target = _new_file(args.out, args.overwrite)
    duration = probe_media(args.video).duration_seconds
    start = max(0.0, (args.start or 0) * 60)
    end = min(duration, args.end * 60) if args.end else duration
    if end <= start:
        raise CliError("--end muss nach --start liegen.")
    sections = [(a + start, b + start) for a, b in plan_sections(end - start)]
    _print(f"Transkribiere {(end - start) / 60:.0f} Minuten lokal mit Whisper "
           f"„{args.whisper_model}“ (auf einer normalen CPU grob die halbe bis ganze Länge) …")
    language = None if args.voice_language == "auto" else args.voice_language
    transcript = WhisperWords(args.whisper_model, language).transcribe(
        args.video, sections, progress=_print)
    save_transcript(transcript, target)
    _print(f"{len(transcript.segments)} Sprachabschnitte gespeichert: {target}")
    return 0


def cmd_import_twitchdownloader(args: argparse.Namespace) -> int:
    target = _new_file(args.out, args.overwrite)
    extra = [name.strip() for name in (args.bots or "").split(",") if name.strip()]
    log = read_twitchdownloader(args.source, extra_bot_names=extra)
    with ChatLogWriter(target, log.header, overwrite=True) as writer:
        for message in log.messages:
            writer.write(message)
    kinds: dict[str, int] = {}
    for message in log.messages:
        if message.kind != "message":
            kinds[message.kind] = kinds.get(message.kind, 0) + 1
    labels = {"sub": "Abos", "gift": "Geschenk-Abos", "raid": "Raids", "cheer": "Bits",
              "announcement": "Ankündigungen", "event": "sonstige Ereignisse"}
    alerts = ", ".join(f"{count} {labels.get(kind, kind)}" for kind, count in
                       sorted(kinds.items())) or "keine"
    _print(f"{len(log.messages)} Nachrichten von #{log.header.channel} übernommen → {target}")
    _print(f"Erkannte Alarme: {alerts} · Bot-Nachrichten: "
           f"{sum(message.bot for message in log.messages)} · Nutzernamen pseudonymisiert.")
    if log.skipped_lines:
        _print(f"Hinweis: {log.skipped_lines} unlesbare Einträge übersprungen.")
    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    streams = load_lightor(args.lightor, game=args.game, split=args.split)
    _print(f"Messe {len(streams)} Streams … (dauert je nach Rechner etwa eine Minute)")
    result = evaluate(streams)
    _print(f"Streams: {result.streams} · markierte Highlights: {result.highlights}")
    _print(f"Treffer in den Top 10 (±5 s):        {_pct(result.top10_hits)}")
    _print(f"Clip enthält ein Highlight (Top 10): {_pct(result.top10_clip_contains)}")
    _print(f"Abdeckung der Highlights (Top 15):   {_pct(result.coverage_top15)}")
    _print(f"Vergleich – Zufall: {_pct(result.random_top10_hits)} · "
           f"Nachrichten zählen: {_pct(result.count_top10_hits)} (Treffer Top 10)")
    if args.out:
        target = _new_file(args.out, args.overwrite)
        target.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
        _print(f"Gespeichert: {target}")
    return 0


def _mark_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--login", action="store_true",
                        help="Für eigene Stream-Marker jetzt bei Twitch anmelden (Device Code)")
    parser.add_argument("--no-viewer-clips", action="store_true",
                        help="Zuschauer-Clips nicht als Markierung nutzen")
    parser.add_argument("--mark-before", type=float,
                        help="Sekunden vor einer Markierung schneiden (Standard 45)")
    parser.add_argument("--mark-after", type=float,
                        help="Sekunden nach einer Markierung schneiden (Standard 10)")


def _voice_args(parser: argparse.ArgumentParser, *, scope: bool = True) -> None:
    parser.add_argument("--voice", action="store_true",
                        help="Stimme des Streamers auswerten (lokal mit Whisper, Wortzeiten)")
    parser.add_argument("--transcript", help="Fertiges Transkript (.json von transcribe oder "
                                             "--transcript-out) statt neu zu transkribieren")
    parser.add_argument("--transcript-out", help="Transkript von --voice speichern")
    parser.add_argument("--voice-language", choices=["de", "en", "auto"], default="auto",
                        help="Sprache des Streamers (Standard: automatisch)")
    if scope:
        parser.add_argument("--voice-scope", choices=["all", "focus"], default="all",
                            help="all = ganzes VOD in 10-Minuten-Stücken (findet auch "
                                 "Unmarkiertes), focus = nur rund um gefundene Stellen (schneller)")
    if not any(action.dest == "whisper_model" for action in parser._actions):
        parser.add_argument("--whisper-model", default="small",
                            help="Whisper-Modellgröße: tiny, base, small, medium, large-v3")


def _sound_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--sounds", action="store_true",
                        help="Geräusche des Streamers (Lachen, Schreien, Jubeln, Keuchen) lokal "
                             "mit einem AudioSet-Klassifikator erkennen (Extra „sounds“)")
    parser.add_argument("--sounds-file", help="Fertige Geräusch-Datei (.json von sounds oder "
                                              "--sounds-out) statt neu zu klassifizieren")
    parser.add_argument("--sounds-out", help="Geräusch-Spur von --sounds speichern")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m streaming_agents.clip_hunter",
        description="Clip Hunter: findet Clip-Momente über Chat-Reaktionen und Audio-Spitzen.")
    sub = parser.add_subparsers(dest="command", required=True)

    record = sub.add_parser("record-chat", help="Twitch-Chat live mitschneiden (anonym, nur lesen)")
    record.add_argument("channel", help="Kanalname oder Link, z. B. meinkanal")
    record.add_argument("--out", required=True, help="Zieldatei, z. B. chat.jsonl")
    record.add_argument("--minutes", type=float, help="Nach so vielen Minuten automatisch stoppen")
    record.add_argument("--bots", help="Weitere Bot-Namen, kommagetrennt")
    record.add_argument("--overwrite", action="store_true")
    record.set_defaults(handler=cmd_record_chat)

    analyze = sub.add_parser("analyze", help="VOD und/oder Chat auswerten")
    analyze.add_argument("--video", help="Eigene Aufnahme/VOD-Datei (mp4, mkv, …) oder Audiodatei")
    analyze.add_argument("--chat", help="Chat: Mitschnitt (.jsonl) von record-chat oder "
                                        "TwitchDownloader-Datei (.json)")
    analyze.add_argument("--bots", help="Weitere Bot-Namen (nur TwitchDownloader), kommagetrennt")
    analyze.add_argument("--twitch-video", help="Twitch-VOD-ID oder -Link (für Startzeit und Links)")
    analyze.add_argument("--vod-start", help="Startzeit des VODs, z. B. 2026-11-14T18:00:05+01:00")
    analyze.add_argument("--chat-offset", type=float, default=0.0,
                         help="Chat um so viele Sekunden verschieben (positiv = später)")
    analyze.add_argument("--max", type=int, default=15, help="Höchstzahl Kandidaten (1–50)")
    analyze.add_argument("--pre-roll", type=float, help="Sekunden vor dem Höhepunkt (Standard 20)")
    analyze.add_argument("--post-roll", type=float, help="Sekunden nach dem Höhepunkt (Standard 10)")
    analyze.add_argument("--lang", choices=["de", "en"], default="de")
    analyze.add_argument("--out", help="Ergebnis als JSON speichern")
    analyze.add_argument("--report", help="HTML-Bericht speichern")
    analyze.add_argument("--export-dir", help="Kandidaten als MP4 in diesen Ordner schneiden")
    analyze.add_argument("--vertical", action="store_true", help="Export im Hochformat 9:16")
    analyze.add_argument("--viewer-clips", help="Zuschauer-Clips (.json) zum Abgleich")
    analyze.add_argument("--compare", action="store_true",
                         help="Zuschauer-Clips direkt von Twitch holen und abgleichen")
    analyze.add_argument("--ai", action="store_true",
                         help="KI-Stufe: Sprachmodell prüft die besten Kandidaten, legt Schnitt, "
                              "Titel und Hook fest (Standard: lokales Ollama, kostenlos)")
    analyze.add_argument("--ai-max", type=int,
                         help="So viele Top-Kandidaten prüft die KI (1–10, Standard 8)")
    analyze.add_argument("--ai-model", help="Modellname (sonst SGE_CLIP_AI_MODEL oder qwen2.5:7b)")
    analyze.add_argument("--transcribe", action="store_true",
                         help="Sprache im Kandidaten-Fenster lokal mit Whisper transkribieren")
    analyze.add_argument("--whisper-model", default="small",
                         help="Whisper-Modellgröße: tiny, base, small, medium, large-v3")
    _mark_args(analyze)
    _voice_args(analyze)
    _sound_args(analyze)
    analyze.add_argument("--no-marks", action="store_true",
                         help="Markierungen nicht nutzen (nur Chat-Reaktionen und Lautstärke)")
    analyze.add_argument("--overwrite", action="store_true")
    analyze.set_defaults(handler=cmd_analyze)

    clips = sub.add_parser("viewer-clips", help="Zuschauer-Clips eines VODs von Twitch laden")
    clips.add_argument("--twitch-video", required=True, help="Twitch-VOD-ID oder -Link")
    clips.add_argument("--out", required=True)
    clips.add_argument("--overwrite", action="store_true")
    clips.set_defaults(handler=cmd_viewer_clips)

    evaluate = sub.add_parser(
        "evaluate", help="Kandidaten mit Zuschauer-Clips messen (Treffer ±30 s, Zufallsvergleich)")
    evaluate.add_argument("--twitch-video",
                          help="Twitch-VOD-ID oder -Link: Zuschauer-Clips von Twitch holen")
    evaluate.add_argument("--viewer-clips", help="… oder Zuschauer-Clips aus einer Datei (.json)")
    evaluate.add_argument("--result", help="Gespeichertes Ergebnis von analyze --out")
    evaluate.add_argument("--chat", help="… oder neu auswerten: Chat (.jsonl oder "
                                         "TwitchDownloader-.json)")
    evaluate.add_argument("--video", help="… und/oder Aufnahme/Audiodatei")
    evaluate.add_argument("--bots", help="Weitere Bot-Namen, kommagetrennt")
    evaluate.add_argument("--top", type=int, default=10)
    evaluate.add_argument("--tolerance", type=float, default=30.0,
                          help="Sekunden Abstand, die noch als Treffer zählen (Standard 30)")
    evaluate.add_argument("--without-clip-signals", action="store_true",
                          help="Clip-Links, !clip und „clip it“ nicht nutzen (ehrlicher Vergleich, "
                               "weil gepostete Clips oft genau die Zuschauer-Clips sind)")
    evaluate.add_argument("--no-marks", action="store_true",
                          help="Markierungen nicht nutzen (Vergleich mit dem alten Verfahren)")
    evaluate.add_argument("--login", action="store_true",
                          help="Für eigene Stream-Marker jetzt bei Twitch anmelden")
    evaluate.add_argument("--marks-from-viewer-clips", action="store_true",
                          help="Zuschauer-Clips auch als Markierung nutzen (zirkulär: sie sind "
                               "zugleich die Messlatte)")
    _voice_args(evaluate)
    evaluate.add_argument("--voice-variants", action="store_true",
                          help="Zusätzlich getrennt messen: nur Stimme, Stimme + Chat")
    _sound_args(evaluate)
    evaluate.add_argument("--sound-variants", action="store_true",
                          help="Zusätzlich getrennt messen: nur Geräusche, Geräusche + Chat")
    evaluate.add_argument("--lang", choices=["de", "en"], default="de")
    evaluate.add_argument("--out", help="Ergebnis und Messung als JSON speichern")
    evaluate.add_argument("--report")
    evaluate.add_argument("--overwrite", action="store_true")
    evaluate.set_defaults(handler=cmd_evaluate)

    tdl = sub.add_parser("import-twitchdownloader",
                         help="Chat-Datei (JSON) aus TwitchDownloader in einen Mitschnitt umwandeln")
    tdl.add_argument("source", help="Chat-Datei von TwitchDownloader (.json oder .json.gz)")
    tdl.add_argument("--out", required=True, help="Zieldatei, z. B. chat.jsonl")
    tdl.add_argument("--bots", help="Weitere Bot-Namen, kommagetrennt")
    tdl.add_argument("--overwrite", action="store_true")
    tdl.set_defaults(handler=cmd_import_twitchdownloader)

    trans = sub.add_parser("transcribe",
                           help="Ton lokal mit Whisper transkribieren (Wortzeiten, für --transcript)")
    trans.add_argument("--video", required=True, help="Aufnahme oder Audiodatei (.m4a, .mp4 …)")
    trans.add_argument("--out", required=True, help="Zieldatei, z. B. transkript.json")
    trans.add_argument("--start", type=float, help="Ab Minute (Standard 0)")
    trans.add_argument("--end", type=float, help="Bis Minute (Standard: Ende)")
    trans.add_argument("--whisper-model", default="small",
                       help="Whisper-Modellgröße: tiny, base, small, medium, large-v3")
    trans.add_argument("--voice-language", choices=["de", "en", "auto"], default="auto")
    trans.add_argument("--overwrite", action="store_true")
    trans.set_defaults(handler=cmd_transcribe)

    snd = sub.add_parser("sounds", help="Geräusche im Ton lokal klassifizieren (für "
                                        "--sounds-file; Lachen, Schreien, Jubeln, Keuchen)")
    snd.add_argument("--video", required=True, help="Aufnahme oder Audiodatei (.m4a, .mp4 …)")
    snd.add_argument("--out", required=True, help="Zieldatei, z. B. geraeusche.json")
    snd.add_argument("--start", type=float, help="Ab Minute (Standard 0)")
    snd.add_argument("--end", type=float, help="Bis Minute (Standard: Ende)")
    snd.add_argument("--overwrite", action="store_true")
    snd.set_defaults(handler=cmd_sounds)

    login = sub.add_parser("twitch-login",
                           help="Als Streamer bei Twitch anmelden (für eigene Stream-Marker)")
    login.add_argument("--save", action="store_true",
                       help="Anmeldung im eigenen Nutzerordner speichern (nur für dich lesbar)")
    login.set_defaults(handler=cmd_twitch_login)

    logout = sub.add_parser("twitch-logout", help="Gespeicherte Twitch-Anmeldung löschen")
    logout.set_defaults(handler=cmd_twitch_logout)

    markers = sub.add_parser("markers", help="Eigene Stream-Marker eines VODs anzeigen")
    markers.add_argument("--twitch-video", required=True, help="Twitch-VOD-ID oder -Link")
    markers.add_argument("--login", action="store_true", help="Jetzt bei Twitch anmelden")
    markers.add_argument("--out", help="Als JSON speichern")
    markers.add_argument("--overwrite", action="store_true")
    markers.set_defaults(handler=cmd_markers)

    cut = sub.add_parser("cut-marks",
                         help="Alle markierten Stellen direkt als MP4 schneiden (auch Hochformat)")
    cut.add_argument("--video", required=True, help="Eigene Aufnahme/VOD-Datei")
    cut.add_argument("--chat", help="Chat (.jsonl oder TwitchDownloader-.json) für Markierungen")
    cut.add_argument("--bots", help="Weitere Bot-Namen, kommagetrennt")
    cut.add_argument("--twitch-video", help="Twitch-VOD-ID: Stream-Marker und Zuschauer-Clips")
    cut.add_argument("--out-dir", required=True, help="Zielordner für die Clips")
    cut.add_argument("--vertical", action="store_true", help="Hochformat 9:16")
    cut.add_argument("--report", help="HTML-Bericht speichern")
    cut.add_argument("--lang", choices=["de", "en"], default="de")
    _mark_args(cut)
    cut.add_argument("--overwrite", action="store_true")
    cut.set_defaults(handler=cmd_cut_marks)

    make = sub.add_parser(
        "make-clips", help="Fertige Hochformat-Clips mit Untertiteln, Titel, Hook und Hashtags")
    make.add_argument("--video", help="VOD-Datei (z. B. 720p aus TwitchDownloader)")
    make.add_argument("--out-dir", required=True, help="Zielordner für Clips und bericht.html")
    make.add_argument("--marks-file", help="Datei von marker.html („Als Datei speichern“)")
    make.add_argument("--stream", type=int, help="Welcher Stream der Marker-Datei (1, 2, …)")
    make.add_argument("--at", action="append", metavar="ZEIT[/SEK]",
                      help="Stelle von Hand, z. B. 0:03:12 oder 0:03:12/90 (mehrfach möglich)")
    make.add_argument("--twitch-video", help="Twitch-VOD-ID: eigene Stream-Marker, Zuschauer-Clips")
    make.add_argument("--chat", help="Chat (.jsonl oder TwitchDownloader-.json) für Markierungen")
    make.add_argument("--bots", help="Weitere Bot-Namen, kommagetrennt")
    make.add_argument("--template", choices=TEMPLATES,
                      help="Vorlage (Standard: unscharf)")
    make.add_argument("--layout-url", help="Link aus dem Layout-Baukasten (Lage der Facecam)")
    make.add_argument("--facecam", help="Facecam von Hand: x,y,Breite,Höhe in Pixeln des Videos")
    make.add_argument("--highlight", default="gelb",
                      help="Farbe des gesprochenen Worts: gelb, grün, pink, cyan, orange … "
                           "oder #RRGGBB")
    make.add_argument("--words", help="Wortliste (Kanalname, Spielbegriffe) für Whisper")
    make.add_argument("--whisper-model", default="small",
                      help="Whisper-Modell: tiny, base, small (Standard), medium, large-v3")
    make.add_argument("--voice-language", choices=["auto", "de", "en"], default="auto",
                      help="Sprache im Stream für Whisper")
    make.add_argument("--transcript", help="Fertiges Transkript statt neu zu transkribieren")
    make.add_argument("--no-subtitles", action="store_true", help="Ohne Untertitel")
    make.add_argument("--game", help="Spiel/Kategorie für Titel und Hashtags (z. B. CS2)")
    make.add_argument("--lang", choices=["de", "en"], default="de",
                      help="Sprache für Titel, Hook, Hashtags und Hinweise")
    make.add_argument("--ai", action="store_true",
                      help="Texte zusätzlich von der KI-Stufe (Standard: Ollama lokal)")
    make.add_argument("--ai-model", help="Modellname (sonst SGE_CLIP_AI_MODEL bzw. qwen2.5:7b)")
    make.add_argument("--hook-overlay", action="store_true",
                      help="Hook in den ersten Sekunden oben einblenden")
    make.add_argument("--max-clips", type=int, help="Höchstens so viele Clips (beste zuerst)")
    make.add_argument("--rerender", metavar="CLIP",
                      help="Einen Clip nach Korrektur der .ass/.srt neu rendern (z. B. clip_01)")
    _mark_args(make)
    make.add_argument("--overwrite", action="store_true")
    make.set_defaults(handler=cmd_make_clips)

    bench = sub.add_parser("benchmark",
                           help="Chat-Erkennung an echten Streams messen (LIGHTOR-Datensatz)")
    bench.add_argument("--lightor", required=True,
                       help="Pfad zu Lightor_Exp (git clone https://github.com/sfu-db/Lightor_Exp)")
    bench.add_argument("--game", choices=["dota2", "lol", "all"], default="all")
    bench.add_argument("--split", choices=["train", "test", "all"], default="test")
    bench.add_argument("--out", help="Ergebnis als JSON speichern")
    bench.add_argument("--overwrite", action="store_true")
    bench.set_defaults(handler=cmd_benchmark)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (CliError, ChatLogError, MediaError, TwitchApiError, ChannelNameError,
            BenchmarkError, AiError, VoiceError, SoundError, ValidationError,
            MakeClipsError, LayoutError, SubtitleError, ValueError) as exc:
        message = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        if isinstance(exc, ValidationError):
            message = "Ungültige Einstellung: " + "; ".join(
                f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in exc.errors())
        print(f"Clip Hunter: {message}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Abgebrochen.", file=sys.stderr)
        return 130
