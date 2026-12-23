"""Fertige Clips: aus VOD-Video und Markierungen Hochformat-Clips mit Untertiteln und Texten.

Ablauf (``python -m streaming_agents.clip_hunter make-clips``):

1. Markierungen sammeln – Stream-Marker (Twitch oder Datei von ``marker.html``), von Hand
   (``--at``), Chat-Markierungen und Zuschauer-Clips. Rangfolge und Zusammenfassen wie beim
   Hybrid (``markers.group_marks``). Ohne Markierungen gibt es keine Clips – geratene Stellen
   werden nie als „fertige Clips“ ausgegeben.
2. Pro Clip: Wortzeiten mit faster-whisper (nur für die Clip-Abschnitte), Untertitel als
   ASS/SRT, Titel/Hook/Hashtags (Regeln, optional KI), Hochformat-Vorlage, Lautheit, Vorschaubild.
3. ``bericht.html`` mit Vorschau und Kopier-Knöpfen. ``--rerender clip_01`` rechnet einen Clip
   nach Korrektur der .ass/.srt neu.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from subprocess import CalledProcessError, TimeoutExpired, run

from .ai_stage import AiError, AiUnavailableError, extract_json
from .audio_signal import MediaError, require_ffmpeg
from .clip_texts import (
    AI_PROMPTS,
    ClipTexts,
    ai_user_prompt,
    merge_ai,
    rule_texts,
)
from .markers import ORIGIN_LABELS, Mark, MarkGroup, format_clip_length, group_marks
from .models import HuntSettings
from .subtitles import (
    Cue,
    clip_words,
    group_words,
    parse_srt,
    render_ass,
    render_srt,
    write_text,
)
from .vertical import (
    AUDIO_FILTER,
    CIRCLE_MASK,
    CIRCLE_RING_IMAGE,
    FACECAM_TEMPLATES,
    LayoutError,
    Rect,
    VideoProbe,
    circle_images,
    hook_top,
    missing_facecam_message,
    output_fps,
    video_filter,
)
from .voice import Transcript, is_hallucination

MARKS_FORMAT = "sge-marker-datei"
JOB_FORMAT = "sge-make-clips"
MAX_MANUAL_SECONDS = 300
SHORTS_LIMIT_SECONDS = 180   # YouTube Shorts: bis 3 Minuten (YouTube-Hilfe, geprüft 16.12.2026)
FONT_DIR = Path(__file__).resolve().parents[3] / "fonts" / "anton"
_ORIGIN_SLUGS = {"streamer_marker": "marker", "viewer_clip": "zuschauerclip",
                 "chat_command": "chatmarke"}


class MakeClipsError(ValueError):
    """Freundliche Fehlermeldung für die Kommandozeile."""


# ---------------------------------------------------------------- Eingaben: Marker-Datei
@dataclass
class MarksFile:
    channel: str | None
    game: str | None
    started_at: str | None
    marks: list[Mark]
    streams: int = 1


_LOGIN = re.compile(r"^[a-z0-9_]{1,25}$")


def _iso(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return None
    return value


def load_marks_file(path: str | Path, stream: int | None = None) -> MarksFile:
    """Liest die Datei von „Als Datei speichern“ auf marker.html (Format ``sge-marker-datei``,
    Version 1). Mehrere Streams an einem Tag: ``stream`` wählt einen (1 = der erste)."""
    source = Path(path).expanduser()
    try:
        raw = json.loads(source.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as exc:
        raise MakeClipsError(f"Marker-Datei {source} nicht gefunden.") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MakeClipsError(f"{source} ist keine gültige Marker-Datei (kein JSON).") from exc
    if not isinstance(raw, dict) or raw.get("format") != MARKS_FORMAT:
        raise MakeClipsError(f"{source} ist keine Marker-Datei von marker.html "
                             "(„Als Datei speichern“).")
    if raw.get("version") != 1:
        raise MakeClipsError(f"{source}: Diese Version der Marker-Datei wird nicht unterstützt.")
    streams = raw.get("streams")
    if not isinstance(streams, list) or not all(isinstance(item, dict) for item in streams):
        raise MakeClipsError(f"{source}: Die Liste der Streams fehlt oder ist beschädigt.")
    streams = [item for item in streams if isinstance(item.get("markers"), list)
               and item["markers"]]
    if not streams:
        return MarksFile(channel=None, game=None, started_at=None, marks=[], streams=0)
    if len(streams) > 1 and stream is None:
        listing = "; ".join(f"{index}: Start {item.get('started_at') or 'unbekannt'}, "
                            f"{len(item['markers'])} Marker"
                            for index, item in enumerate(streams, start=1))
        raise MakeClipsError(f"Die Datei enthält {len(streams)} Streams – bitte mit --stream "
                             f"einen wählen ({listing}).")
    index = (stream or 1) - 1
    if not 0 <= index < len(streams):
        raise MakeClipsError(f"--stream {stream} gibt es nicht (1 bis {len(streams)}).")
    chosen = streams[index]
    marks: list[Mark] = []
    for item in chosen["markers"]:
        if not isinstance(item, dict):
            continue
        position = item.get("position_seconds")
        if isinstance(position, bool) or not isinstance(position, int | float) or position < 0:
            continue
        length = item.get("clip_seconds")
        length = int(length) if isinstance(length, int) and not isinstance(length, bool) \
            and 5 <= length <= MAX_MANUAL_SECONDS else None
        marks.append(Mark(source="streamer_marker", kind="marker", at_seconds=float(position),
                          role="streamer", description=f"SGE {length}" if length else "SGE",
                          clip_seconds=length))
    channel = raw.get("channel")
    game = chosen.get("game")
    return MarksFile(
        channel=channel if isinstance(channel, str) and _LOGIN.match(channel) else None,
        game=" ".join(game.split())[:80] if isinstance(game, str) and game.strip() else None,
        started_at=_iso(chosen.get("started_at")), marks=marks, streams=len(streams))


# ---------------------------------------------------------------- Eingaben: von Hand
_AT = re.compile(r"^\s*(?:(\d{1,2}):)?(?:(\d{1,3}):)?(\d{1,5}(?:[.,]\d+)?)\s*(?:/\s*(\d{1,3}))?\s*$")


def parse_at(value: str) -> Mark:
    """``0:03:12``, ``3:12``, ``192`` oder mit Länge ``0:03:12/90``. Wie ein Stream-Marker:
    Der Zeitpunkt ist der Moment des Markierens, der Clip endet kurz danach."""
    match = _AT.match(value or "")
    if not match:
        raise MakeClipsError(f"--at „{value}“ verstehe ich nicht. Beispiele: 0:03:12, 3:12, "
                             "0:03:12/90 (90 = Clip-Länge in Sekunden).")
    first, second, last, length = match.groups()
    if second is None and first is not None:
        hours, minutes = 0, int(first)
    else:
        hours, minutes = int(first or 0), int(second or 0)
    seconds = float(last.replace(",", "."))
    if (first is not None and seconds >= 60) or (second is not None and minutes >= 60):
        raise MakeClipsError(f"--at „{value}“: Minuten und Sekunden müssen unter 60 liegen.")
    clip_seconds = int(length) if length else None
    if clip_seconds is not None and not 5 <= clip_seconds <= MAX_MANUAL_SECONDS:
        raise MakeClipsError(f"--at „{value}“: Die Clip-Länge muss zwischen 5 und "
                             f"{MAX_MANUAL_SECONDS} Sekunden liegen.")
    at = hours * 3600 + minutes * 60 + seconds
    return Mark(source="streamer_marker", kind="manual", at_seconds=at, role="streamer",
                description="von Hand", clip_seconds=clip_seconds)


# ---------------------------------------------------------------- Plan
@dataclass
class PlannedClip:
    number: int
    start: float
    end: float
    anchor: float
    source: str
    slug: str
    group: MarkGroup

    @property
    def name(self) -> str:
        return f"clip_{self.number:02d}_{self.slug}"

    @property
    def duration(self) -> float:
        return round(self.end - self.start, 2)


def origin_slug(group: MarkGroup) -> str:
    if group.source == "streamer_marker":
        kinds = {mark.kind for mark in group.marks if mark.source == "streamer_marker"}
        return "hand" if kinds == {"manual"} else "marker"
    return _ORIGIN_SLUGS.get(group.source, group.source)


def plan_clips(marks: list[Mark], settings: HuntSettings, duration: float,
               max_clips: int | None = None) -> list[PlannedClip]:
    """Markierungen → Clips in der Rangfolge des Hybrids (eigene Marker zuerst)."""
    inside = [mark for mark in marks if mark.at_seconds <= duration + 5]
    groups = [group for group in group_marks(inside, settings, duration)
              if group.end - group.start >= 1]
    if max_clips:
        groups = groups[:max_clips]
    return [PlannedClip(number=index, start=group.start, end=group.end, anchor=group.anchor,
                        source=group.source, slug=origin_slug(group), group=group)
            for index, group in enumerate(groups, start=1)]


def transcript_sections(clips: list[PlannedClip]) -> list[tuple[float, float]]:
    """Nur die Clip-Abschnitte (überlappende zusammengefasst) – nicht das ganze VOD."""
    merged: list[tuple[float, float]] = []
    for start, end in sorted((clip.start, clip.end) for clip in clips):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def read_word_list(path: str | Path | None) -> list[str]:
    if not path:
        return []
    try:
        text = Path(path).expanduser().read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise MakeClipsError(f"Wortliste {path} konnte nicht gelesen werden.") from exc
    words = []
    for line in text.splitlines():
        for part in line.split(","):
            word = " ".join(part.split()).strip()
            if word and not word.startswith("#") and word not in words:
                words.append(word[:40])
    return words[:100]


# ---------------------------------------------------------------- Rendern
@dataclass
class RenderJob:
    """Alles, was zum (erneuten) Rendern eines Clips nötig ist – als .json neben dem Clip."""

    video: str
    start: float
    end: float
    template: str
    facecam: dict | None
    fps: int
    has_audio: bool
    color: str
    hook_overlay: str | None
    anchor: float
    subtitles: bool
    ass_sha256: str | None = None
    srt_sha256: str | None = None
    format: str = JOB_FORMAT
    version: int = 1

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=1) + "\n"


def _sha(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def ffmpeg_command(job: RenderJob, output: Path, *, ass_name: str | None,
                   fonts_dir: str | None) -> list[str]:
    facecam = Rect(**job.facecam) if job.facecam else None
    graph = video_filter(job.template, facecam, fps=job.fps)
    label = "[base]"
    if ass_name:
        fonts = f":fontsdir={fonts_dir}" if fonts_dir else ""
        graph += f";[base]ass={ass_name}{fonts}[v]"
        label = "[v]"
    maps = ["-map", label]
    if job.has_audio:
        graph += f";[0:a:0]{AUDIO_FILTER}[a]"
        maps += ["-map", "[a]"]
    duration = f"{max(0.5, job.end - job.start):.3f}"
    extra: list[str] = []
    if job.template == "facecam-kreis":
        extra = ["-loop", "1", "-i", CIRCLE_MASK, "-loop", "1", "-i", CIRCLE_RING_IMAGE]
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
               "-ss", f"{job.start:.3f}", "-t", duration,
               "-protocol_whitelist", "file,pipe", "-i", job.video, *extra,
               "-filter_complex", graph, *maps, "-t", duration,
               "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]
    if job.has_audio:
        command += ["-c:a", "aac", "-b:a", "160k", "-ar", "48000"]
    command += ["-movflags", "+faststart", str(output)]
    return command


def render_clip(job: RenderJob, output: Path, ass_path: Path | None, *,
                runner: Callable[..., object] = run) -> None:
    """Rendert in einem Arbeitsordner, damit Pfade (Windows: Laufwerksbuchstaben, Leerzeichen)
    nie im Filtergraph stehen: Dort stehen nur „sub.ass“ und „fonts“."""
    require_ffmpeg()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sge-clip-") as folder:
        work = Path(folder)
        ass_name = fonts_dir = None
        if ass_path is not None:
            shutil.copyfile(ass_path, work / "sub.ass")
            ass_name = "sub.ass"
            if FONT_DIR.is_dir():
                shutil.copytree(FONT_DIR, work / "fonts")
                fonts_dir = "fonts"
        if job.template == "facecam-kreis":
            for _, image_command in circle_images():
                try:
                    runner(image_command, check=True, capture_output=True, timeout=60, cwd=work)
                except (CalledProcessError, TimeoutExpired) as exc:
                    raise MediaError("Die Maske für den Facecam-Kreis ließ sich nicht "
                                     "berechnen.") from exc
        command = ffmpeg_command(job, output.resolve(), ass_name=ass_name, fonts_dir=fonts_dir)
        command[command.index("-i") + 1] = str(Path(job.video).resolve())
        try:
            runner(command, check=True, capture_output=True, timeout=3600, cwd=work)
        except (CalledProcessError, TimeoutExpired) as exc:
            output.unlink(missing_ok=True)
            detail = ""
            stderr = getattr(exc, "stderr", None)
            if stderr:
                text = stderr.decode("utf-8", "replace") if isinstance(stderr, bytes) else stderr
                detail = " FFmpeg meldet: " + " ".join(text.strip().splitlines()[-2:])[:300]
            raise MediaError(f"Der Clip {output.name} konnte nicht gerendert werden.{detail}"
                             ) from exc


def thumbnail(clip: Path, second: float, target: Path, *,
              runner: Callable[..., object] = run) -> None:
    command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
               "-ss", f"{max(0.0, second):.2f}", "-i", str(clip), "-frames:v", "1",
               "-q:v", "3", str(target)]
    try:
        runner(command, check=True, capture_output=True, timeout=120)
    except (CalledProcessError, TimeoutExpired) as exc:
        target.unlink(missing_ok=True)
        raise MediaError(f"Vorschaubild für {clip.name} fehlgeschlagen.") from exc


# ---------------------------------------------------------------- Ergebnis und Bericht
@dataclass
class ClipResult:
    number: int
    name: str
    start: float
    end: float
    source: str
    template: str
    texts: ClipTexts
    seconds: float
    subtitles: bool
    notes: list[str] = field(default_factory=list)
    clip_seconds: int | None = None


def format_hms(seconds: float) -> str:
    total = max(0, round(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}"


_REPORT_TEXT = {
    "title": ("Fertige Clips", "Finished clips"),
    "intro": (("Hochformat 1080 × 1920 mit Untertiteln – fertig für TikTok, YouTube Shorts "
               "und Reels. Texte sind Vorschläge: vor dem Hochladen kurz prüfen."),
              ("Vertical 1080 × 1920 with subtitles – ready for TikTok, YouTube Shorts and "
               "Reels. Texts are suggestions: check them before uploading.")),
    "length": ("Länge", "Length"),
    "origin": ("Herkunft", "Origin"),
    "vod": ("Stelle im VOD", "Position in the VOD"),
    "template": ("Vorlage", "Template"),
    "runtime": ("Rechenzeit", "Render time"),
    "titles": ("Titel-Vorschläge", "Title suggestions"),
    "hook": ("Hook (erste Sekunden)", "Hook (first seconds)"),
    "caption": ("Beschreibung", "Caption"),
    "copy": ("Kopieren", "Copy"),
    "copied": ("Kopiert ✓", "Copied ✓"),
    "nosubs": ("Ohne Untertitel", "No subtitles"),
    "rerender": ("Nach einer Korrektur der .ass oder .srt neu rendern:",
                 "Re-render after correcting the .ass or .srt:"),
    "notes": ("Hinweise", "Notes"),
    "none": ("Keine Clips.", "No clips."),
    "longer": ("Länger als 3 Minuten – zu lang für YouTube Shorts.",
               "Longer than 3 minutes – too long for YouTube Shorts."),
}


def _both(key: str) -> str:
    de, en = _REPORT_TEXT[key]
    return (f'<span lang="de">{html.escape(de)}</span>'
            f'<span lang="en">{html.escape(en)}</span>')


def _copy_button(text: str) -> str:
    return (f'<button type="button" class="copy" data-copy="{html.escape(text, quote=True)}">'
            f'{_both("copy")}</button>')


def render_report(results: list[ClipResult], *, out_dir: Path, notes: list[str],
                  language: str) -> str:
    cards = []
    for result in results:
        texts = result.texts
        origin_de = ORIGIN_LABELS["de"].get(result.source, result.source)
        origin_en = ORIGIN_LABELS["en"].get(result.source, result.source)
        if result.name.endswith("_hand"):
            origin_de, origin_en = "von Hand angegeben", "entered by hand"
        title_items = "".join(f"<li><span>{html.escape(title)}</span>{_copy_button(title)}</li>"
                              for title in texts.titles)
        tags = " ".join("#" + tag for tag in texts.hashtags)
        caption = (f"<h4>{_both('caption')}</h4><p class='line'><span>"
                   f"{html.escape(texts.caption)}</span>{_copy_button(texts.caption)}</p>"
                   if texts.caption else "")
        clip_notes = "".join(f"<li>{html.escape(note)}</li>" for note in result.notes)
        length = result.end - result.start
        longer = (f"<p class='warn'>{_both('longer')}</p>"
                  if length > SHORTS_LIMIT_SECONDS else "")
        cards.append(f"""
<article class="clip" id="{html.escape(result.name)}">
  <video controls preload="metadata" src="{html.escape(result.name)}.mp4"
         poster="{html.escape(result.name)}.jpg"></video>
  <div class="info">
    <h3>{html.escape(result.name)}</h3>
    <dl>
      <div><dt>{_both('length')}</dt><dd>{html.escape(format_clip_length(length))}</dd></div>
      <div><dt>{_both('origin')}</dt><dd><span lang="de">{html.escape(origin_de)}</span><span
        lang="en">{html.escape(origin_en)}</span></dd></div>
      <div><dt>{_both('vod')}</dt><dd>{format_hms(result.start)}–{format_hms(result.end)}</dd></div>
      <div><dt>{_both('template')}</dt><dd>{html.escape(result.template)}</dd></div>
      <div><dt>{_both('runtime')}</dt><dd>{result.seconds:.1f} s</dd></div>
    </dl>
    {longer}
    {'' if result.subtitles else f"<p class='warn'>{_both('nosubs')}</p>"}
    <h4>{_both('titles')}</h4><ol class="titles">{title_items}</ol>
    <h4>{_both('hook')}</h4>
    <p class="line"><span>{html.escape(texts.hook)}</span>{_copy_button(texts.hook)}</p>
    {caption}
    <h4>Hashtags</h4>
    <p class="line"><span>{html.escape(tags)}</span>{_copy_button(tags)}</p>
    {f'<ul class="notes">{clip_notes}</ul>' if clip_notes else ''}
    <p class="small">{_both('rerender')}<br><code>python -m streaming_agents.clip_hunter
      make-clips --rerender {html.escape(result.name)} --out-dir
      {html.escape(str(out_dir))}</code></p>
  </div>
</article>""")
    note_items = "".join(f"<li>{html.escape(note)}</li>" for note in notes)
    body = "".join(cards) or f"<p>{_both('none')}</p>"
    lang = "en" if language == "en" else "de"
    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fertige Clips / Finished clips – Clip Hunter</title>
<style>
  :root {{ color-scheme: dark; --bg:#0f0f17; --card:#1a1a26; --text:#ececf4; --muted:#a6a6bd;
          --accent:#8b7cf6; --btn:#715ef1; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font:16px/1.5 system-ui, sans-serif; background:var(--bg); color:var(--text); }}
  main {{ max-width:1100px; margin:0 auto; padding:24px 16px 64px; }}
  header {{ display:flex; flex-wrap:wrap; gap:12px; align-items:center;
           justify-content:space-between; }}
  h1 {{ margin:0; font-size:1.8rem; }}
  .lang button, .copy {{ background:var(--btn); color:#fff; border:0; border-radius:8px;
                        padding:6px 12px; font:inherit; cursor:pointer; }}
  .lang button[aria-pressed="true"] {{ outline:2px solid #fff; }}
  .clip {{ display:grid; grid-template-columns:minmax(0, 300px) minmax(0, 1fr); gap:20px;
          background:var(--card); border-radius:14px; padding:16px; margin-top:20px; }}
  video {{ width:100%; aspect-ratio:9/16; background:#000; border-radius:10px; }}
  dl {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(150px, 1fr)); gap:8px;
       margin:8px 0; }}
  dt {{ color:var(--muted); font-size:.85rem; }} dd {{ margin:0; }}
  h3 {{ margin:0; }} h4 {{ margin:14px 0 6px; color:var(--accent); }}
  .titles {{ margin:0; padding-left:1.4em; }}
  .titles li, .line {{ display:flex; gap:10px; align-items:center; justify-content:space-between;
                     margin:4px 0; }}
  .warn {{ color:#ffb86b; }} .small {{ color:var(--muted); font-size:.85rem; }}
  code {{ word-break:break-all; }}
  html[data-lang="de"] [lang="en"], html[data-lang="en"] [lang="de"] {{ display:none; }}
  @media (max-width: 640px) {{ .clip {{ grid-template-columns:minmax(0, 1fr); }} }}
</style>
</head>
<body>
<main>
<header>
  <h1>{_both('title')}</h1>
  <div class="lang" role="group" aria-label="Sprache / Language">
    <button type="button" data-set-lang="de">Deutsch</button>
    <button type="button" data-set-lang="en">English</button>
  </div>
</header>
<p>{_both('intro')}</p>
{f'<h2>{_both("notes")}</h2><ul>{note_items}</ul>' if note_items else ''}
{body}
</main>
<script>
  const root = document.documentElement;
  function setLang(lang) {{
    root.dataset.lang = lang; root.lang = lang;
    document.querySelectorAll("[data-set-lang]").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.setLang === lang)));
  }}
  document.querySelectorAll("[data-set-lang]").forEach((b) =>
    b.addEventListener("click", () => setLang(b.dataset.setLang)));
  document.querySelectorAll(".copy").forEach((b) => b.addEventListener("click", async () => {{
    try {{ await navigator.clipboard.writeText(b.dataset.copy); }} catch (e) {{ return; }}
    const old = b.innerHTML;
    b.textContent = root.dataset.lang === "en" ? "Copied ✓" : "Kopiert ✓";
    setTimeout(() => {{ b.innerHTML = old; }}, 1500);
  }}));
  setLang("{lang}");
</script>
</body>
</html>
"""


# ---------------------------------------------------------------- Hauptablauf
@dataclass
class MakeOptions:
    video: Path
    out_dir: Path
    template: str = "unscharf"
    facecam: Rect | None = None
    color: str = "#FFD700"
    language: str = "de"
    game: str | None = None
    alias: str | None = None
    hook_overlay: bool = False
    overwrite: bool = False
    subtitles: bool = True


def _check_targets(out_dir: Path, clips: list[PlannedClip], overwrite: bool) -> None:
    if overwrite:
        return
    for clip in clips:
        for suffix in (".mp4", ".ass", ".srt", ".txt", ".jpg", ".json"):
            target = out_dir / f"{clip.name}{suffix}"
            if target.exists():
                raise MakeClipsError(f"{target} existiert bereits (mit --overwrite ersetzen).")
    if (out_dir / "bericht.html").exists():
        raise MakeClipsError(f"{out_dir / 'bericht.html'} existiert bereits "
                             "(mit --overwrite ersetzen).")


def _clip_cues(transcript: Transcript | None, clip: PlannedClip) -> list[Cue]:
    return group_words(clip_words(transcript, clip.start, clip.end))


def _transcript_text(transcript: Transcript | None, start: float, end: float) -> str:
    if transcript is None:
        return ""
    return " ".join(seg.text.strip() for seg in transcript.window(start, end)
                    if not is_hallucination(seg))


def make_clips(clips: list[PlannedClip], probe: VideoProbe, options: MakeOptions, *,
               transcript: Transcript | None, ai_model=None,
               progress: Callable[[str], None] = print,
               runner: Callable[..., object] = run) -> tuple[list[ClipResult], list[str]]:
    """Rendert alle geplanten Clips. Gibt Ergebnisse und allgemeine Hinweise zurück."""
    if options.template in FACECAM_TEMPLATES and options.facecam is None:
        raise LayoutError(missing_facecam_message(options.template))
    options.out_dir.mkdir(parents=True, exist_ok=True)
    _check_targets(options.out_dir, clips, options.overwrite)
    notes: list[str] = []
    results: list[ClipResult] = []
    de = options.language == "de"
    use_ai = ai_model is not None
    for clip in clips:
        began = time.perf_counter()
        clip_notes: list[str] = []
        base = options.out_dir / clip.name
        cues = _clip_cues(transcript, clip) if options.subtitles else []
        description = next((mark.description for mark in clip.group.marks
                            if mark.description and mark.kind != "manual"), None)
        texts = rule_texts(language=options.language, number=clip.number,
                           transcript=transcript, start=clip.start, end=clip.end,
                           anchor=clip.anchor, game=options.game, alias=options.alias,
                           description=description)
        if use_ai:
            try:
                raw = ai_model.complete(AI_PROMPTS["de" if de else "en"], ai_user_prompt(
                    transcript_text=_transcript_text(transcript, clip.start, clip.end),
                    game=options.game, description=description, length=clip.duration,
                    language=options.language))
                texts = merge_ai(texts, extract_json(raw), game=options.game,
                                 alias=options.alias, language=options.language)
            except AiUnavailableError as exc:
                use_ai = False
                notes.append(f"KI-Stufe nicht erreichbar ({exc}) – Texte nach Regeln."
                             if de else f"AI stage unreachable ({exc}) – rule-based texts.")
            except AiError as exc:
                clip_notes.append(f"KI-Antwort unbrauchbar ({exc}) – Texte nach Regeln."
                                  if de else f"AI answer unusable ({exc}) – rule-based texts.")
        clip_notes += texts.notes
        if options.subtitles and transcript is not None and not cues:
            clip_notes.append("Keine Sprache im Clip erkannt – ohne Untertitel."
                              if de else "No speech detected in the clip – no subtitles.")
        hook = texts.hook if options.hook_overlay else None
        ass_path = srt_path = None
        if cues or hook:
            ass_path = base.with_suffix(".ass")
            write_text(ass_path, render_ass(cues, options.color, hook=hook,
                                            duration=clip.duration,
                                            hook_top=hook_top(options.template)))
        if cues:
            srt_path = base.with_suffix(".srt")
            write_text(srt_path, render_srt(cues))
        job = RenderJob(video=str(options.video.resolve()), start=clip.start, end=clip.end,
                        template=options.template,
                        facecam=asdict(options.facecam) if options.facecam else None,
                        fps=output_fps(probe.fps), has_audio=probe.has_audio,
                        color=options.color, hook_overlay=hook, anchor=clip.anchor,
                        subtitles=bool(cues))
        progress(f"{clip.name}: {format_clip_length(clip.duration)} ab "
                 f"{format_hms(clip.start)} wird gerendert …")
        render_clip(job, base.with_suffix(".mp4"), ass_path, runner=runner)
        thumbnail(base.with_suffix(".mp4"), max(0.0, clip.anchor - clip.start - 2.0),
                  base.with_suffix(".jpg"), runner=runner)
        job.ass_sha256 = _sha(ass_path) if ass_path else None
        job.srt_sha256 = _sha(srt_path) if srt_path else None
        write_text(base.with_suffix(".json"), job.to_json())
        write_text(base.with_suffix(".txt"), texts.as_text(options.language))
        if clip.duration > SHORTS_LIMIT_SECONDS:
            clip_notes.append("Länger als 3 Minuten – zu lang für YouTube Shorts."
                              if de else "Longer than 3 minutes – too long for YouTube Shorts.")
        seconds = time.perf_counter() - began
        progress(f"{clip.name}: fertig in {seconds:.1f} s")
        chosen = next((mark.clip_seconds for mark in clip.group.marks if mark.clip_seconds),
                      None)
        results.append(ClipResult(number=clip.number, name=clip.name, start=clip.start,
                                  end=clip.end, source=clip.source, template=options.template,
                                  texts=texts, seconds=round(seconds, 1), subtitles=bool(cues),
                                  notes=clip_notes, clip_seconds=chosen))
    return results, notes


def write_report(results: list[ClipResult], out_dir: Path, notes: list[str],
                 language: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / "bericht.html"
    write_text(target, render_report(results, out_dir=out_dir, notes=notes, language=language))
    return target


# ---------------------------------------------------------------- Neu rendern
def find_job(out_dir: Path, name: str) -> Path:
    stem = Path(name).name
    for suffix in (".mp4", ".json", ".ass", ".srt", ".txt", ".jpg"):
        stem = stem.removesuffix(suffix)
    exact = out_dir / f"{stem}.json"
    if exact.exists():
        return exact
    matches = sorted(out_dir.glob(f"{stem}_*.json"))
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise MakeClipsError(f"Zu „{name}“ gibt es in {out_dir} keinen Clip von make-clips.")
    raise MakeClipsError(f"„{name}“ ist nicht eindeutig: "
                         + ", ".join(path.stem for path in matches))


def load_job(path: Path) -> RenderJob:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") != JOB_FORMAT or data.get("version") != 1:
            raise ValueError
        return RenderJob(**data)
    except (OSError, ValueError, TypeError) as exc:
        raise MakeClipsError(f"{path.name} ist keine gültige Clip-Datei von make-clips.") from exc


def rerender(out_dir: Path, name: str, *, template: str | None = None,
             facecam: Rect | None = None, progress: Callable[[str], None] = print,
             runner: Callable[..., object] = run) -> tuple[Path, str]:
    """Rendert einen Clip neu. Geänderte .srt → neue .ass (Wortzeiten gleichmäßig verteilt);
    geänderte .ass → wird direkt genutzt. Gibt (Clip, was benutzt wurde) zurück."""
    job_path = find_job(out_dir, name)
    job = load_job(job_path)
    base = job_path.with_suffix("")
    ass_path, srt_path = base.with_suffix(".ass"), base.with_suffix(".srt")
    ass_changed = ass_path.exists() and _sha(ass_path) != job.ass_sha256
    srt_changed = srt_path.exists() and _sha(srt_path) != job.srt_sha256
    used = "unverändert"
    if srt_changed and not ass_changed:
        cues = parse_srt(srt_path.read_text(encoding="utf-8-sig"))
        write_text(ass_path, render_ass(cues, job.color, hook=job.hook_overlay,
                                        duration=job.end - job.start,
                                        hook_top=hook_top(template or job.template)))
        used = ".srt (korrigiert)"
    elif ass_changed:
        used = ".ass (korrigiert)" + (" – die .srt wurde auch geändert, die .ass gilt"
                                      if srt_changed else "")
    if template:
        job.template = template
    if facecam is not None:
        job.facecam = asdict(facecam)
    if job.template in FACECAM_TEMPLATES and not job.facecam:
        raise LayoutError(missing_facecam_message(job.template))
    began = time.perf_counter()
    output = base.with_suffix(".mp4")
    render_clip(job, output, ass_path if ass_path.exists() else None, runner=runner)
    thumbnail(output, max(0.0, job.anchor - job.start - 2.0), base.with_suffix(".jpg"),
              runner=runner)
    job.ass_sha256 = _sha(ass_path)
    job.srt_sha256 = _sha(srt_path)
    write_text(job_path, job.to_json())
    progress(f"{output.name}: neu gerendert in {time.perf_counter() - began:.1f} s "
             f"(Untertitel: {used})")
    return output, used


def unique(items: Iterable[str]) -> list[str]:
    seen: list[str] = []
    for item in items:
        if item not in seen:
            seen.append(item)
    return seen
