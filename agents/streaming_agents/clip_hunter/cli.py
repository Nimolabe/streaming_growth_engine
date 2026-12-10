"""Kommandozeile des Clip Hunter.

Beispiele:
  python -m streaming_agents.clip_hunter record-chat meinkanal --out chat.jsonl
  python -m streaming_agents.clip_hunter analyze --video vod.mp4 --chat chat.jsonl \
      --twitch-video 2345678901 --report bericht.html --export-dir clips --vertical
  python -m streaming_agents.clip_hunter analyze --video vod.mp4 --chat chat.jsonl \
      --ai --transcribe --report bericht.html   # KI-Stufe, Standard: lokales Ollama
  python -m streaming_agents.clip_hunter viewer-clips --twitch-video 2345678901 --out clips.json
  python -m streaming_agents.clip_hunter evaluate --result ergebnis.json --viewer-clips clips.json
  python -m streaming_agents.clip_hunter import-twitchdownloader chat.json --out chat.jsonl
  python -m streaming_agents.clip_hunter evaluate --twitch-video 2345678901 --chat chat.json \
      --video audio.m4a          # Zuschauer-Clips von Twitch holen und Treffer messen
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from .ai_stage import AiError, OpenAICompatibleModel, WhisperTranscriber, review_candidates
from .audio_signal import MediaError
from .benchmark import BenchmarkError, evaluate, load_lightor
from .chat_log import ChatLogError, ChatLogWriter
from .evaluation import (
    EvaluationReport,
    TimeHitReport,
    evaluate_against_viewer_clips,
    evaluate_time_hits,
)
from .export import clip_bounds, export_candidates
from .fusion import CATEGORY_LABELS, format_hms
from .hunter import hunt
from .models import ChatLogHeader, HuntResult, HuntSettings
from .report import render_report
from .twitch_api import HelixClient, TwitchApiError, VideoInfo, ViewerClip, parse_video_id
from .twitch_irc import ChannelNameError, TwitchChatRecorder, normalize_channel
from .twitchdownloader import load_chat_file, read_twitchdownloader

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
    return HuntSettings(**values)


def _load_clips(path: str) -> list[ViewerClip]:
    try:
        return _CLIPS.validate_json(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValidationError) as exc:
        raise CliError(f"Zuschauer-Clips aus {path} konnten nicht gelesen werden.") from exc


def _summary(result: HuntResult) -> None:
    labels = CATEGORY_LABELS[result.language]
    _print(f"\nModus: {result.mode} · Chat-Momente: {result.chat_moments_found} · "
           f"Audio-Spitzen: {result.audio_spikes_found}")
    if result.alignment_note:
        _print(f"Hinweis: {result.alignment_note}")
    if not result.candidates:
        _print("Keine Kandidaten gefunden.")
        return
    _print(f"{'#':>3}  {'von':>8}  {'bis':>8}  {'Art':<10} {'Wert':>4}  Sicherheit")
    for item in result.candidates:
        start, end = clip_bounds(item)
        ai = ""
        if item.ai is not None:
            ai = ("  KI ✓ " if item.ai.clipworthy else "  KI ✗ ") + item.ai.title
        _print(f"{item.rank:>3}  {format_hms(start):>8}  "
               f"{format_hms(end):>8}  {labels[item.category]:<10} "
               f"{item.score:>4}  {item.confidence}{ai}")


def cmd_analyze(args: argparse.Namespace) -> int:
    if not args.video and not args.chat:
        raise CliError("Bitte --video und/oder --chat angeben.")
    if args.vertical and not args.export_dir:
        raise CliError("--vertical gilt nur zusammen mit --export-dir.")
    if args.export_dir and not args.video:
        raise CliError("Für --export-dir wird --video benötigt.")
    if args.compare and not args.twitch_video:
        raise CliError("--compare braucht --twitch-video.")
    if args.compare and args.viewer_clips:
        raise CliError("Entweder --compare oder --viewer-clips angeben, nicht beides.")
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
    transcriber = WhisperTranscriber(args.whisper_model) if args.transcribe else None
    if ai_model is not None and not ai_model.is_local:
        _print("Hinweis: Das Sprachmodell läuft nicht auf diesem Rechner – Chat-Auszüge"
               + (" und Transkripte" if transcriber else "") + " werden an "
               + ai_model.base_url + " gesendet (dort können Kosten entstehen).")

    _print("Analysiere … (lange VODs brauchen einige Minuten)")
    result = hunt(recording=args.video, chat_log=chat_log, vod_start=vod_start,
                  settings=settings, twitch_video_id=video_id)
    if ai_model is not None and result.candidates:
        if not chat_log and not transcriber:
            _print("Hinweis: Ohne Chat braucht die KI-Stufe --transcribe; sie wird übersprungen.")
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
                                chat_clip_signals=not args.without_clip_signals)
        _print("Analysiere … (lange VODs brauchen einige Minuten)")
        result = hunt(recording=args.video, chat_log=chat_log, vod_start=vod_start,
                      settings=settings, twitch_video_id=video.id if video else None)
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
            BenchmarkError, AiError, ValidationError, ValueError) as exc:
        message = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        if isinstance(exc, ValidationError):
            message = "Ungültige Einstellung: " + "; ".join(
                f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in exc.errors())
        print(f"Clip Hunter: {message}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Abgebrochen.", file=sys.stderr)
        return 130
