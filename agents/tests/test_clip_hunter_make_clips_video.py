"""Fertige Clips mit echtem FFmpeg/libass – ohne FFmpeg übersprungen (in der CI nur mit
``enable_video_tests``). Synthetisches Video: Testbild mit „Facecam“-Feld und Sinuston."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from streaming_agents.clip_hunter import make_clips as mc
from streaming_agents.clip_hunter.cli import main
from streaming_agents.clip_hunter.vertical import (
    TEMPLATES,
    facecam_from_layout,
    probe_video,
)
from streaming_agents.clip_hunter.voice import SpeechSegment, Transcript, Word

pytestmark = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg nicht installiert")


def _has_filter(name: str) -> bool:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True,
                         check=False)
    return f" {name} " in out.stdout


needs_libass = pytest.mark.skipif(not (shutil.which("ffmpeg") and _has_filter("ass")),
                                  reason="FFmpeg ohne libass")


@pytest.fixture(scope="module")
def vod(tmp_path_factory):
    """12 s, 640 × 360, 30 fps; „Facecam“ (Farbbalken) unten links wie im Layout-Baukasten."""
    folder = tmp_path_factory.mktemp("vod")
    video = folder / "vod.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=12",
        "-f", "lavfi", "-i", "smptebars=size=160x90:rate=30:duration=12",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=12:sample_rate=48000",
        "-filter_complex", "[0:v][1:v]overlay=20:212[v]", "-map", "[v]", "-map", "2:a",
        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(video),
    ], check=True, timeout=120)
    return video


def speech() -> Transcript:
    words, at = [], 2.0
    for token in ("no", "way", "das", "war", "der", "beste", "moment", "heute"):
        words.append(Word(start=round(at, 2), end=round(at + 0.3, 2), text=" " + token))
        at += 0.4
    return Transcript(model="fake", segments=[SpeechSegment(start=2.0, end=at, text=" ".join(
        w.text.strip() for w in words), words=words)])


def stream_info(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          ("stream=codec_type,codec_name,width,height,avg_frame_rate:"
                           "format=duration"), "-of", "json", str(path)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@needs_libass
@pytest.mark.parametrize("template", TEMPLATES)
def test_every_template_gives_vertical_clip_with_audio(vod, tmp_path, template):
    probe = probe_video(vod)
    facecam = facecam_from_layout("cam=bl", probe.width, probe.height)
    clips = mc.plan_clips([mc.parse_at("0:00:08/6")], mc.HuntSettings(mark_after_seconds=2, min_clip_seconds=5),
                          probe.duration)
    assert (clips[0].start, clips[0].end) == (2.0, 10.0)
    opts = mc.MakeOptions(video=vod, out_dir=tmp_path, template=template, facecam=facecam,
                          hook_overlay=True, game="Minecraft")
    results, _ = mc.make_clips(clips, probe, opts, transcript=speech(),
                               progress=lambda text: None)
    clip = tmp_path / f"{results[0].name}.mp4"
    info = stream_info(clip)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    audio = [s for s in info["streams"] if s["codec_type"] == "audio"]
    assert (video["width"], video["height"]) == (1080, 1920)
    assert video["codec_name"] == "h264" and video["avg_frame_rate"] == "30/1"
    assert audio and audio[0]["codec_name"] == "aac"
    assert abs(float(info["format"]["duration"]) - 8.0) < 0.25
    assert (tmp_path / f"{results[0].name}.jpg").stat().st_size > 1000
    assert results[0].subtitles


@needs_libass
def test_cli_and_rerender_with_real_ffmpeg(vod, tmp_path, capsys):
    transcript = tmp_path / "t.json"
    transcript.write_text(speech().model_dump_json(), encoding="utf-8")
    out = tmp_path / "clips"
    code = main(["make-clips", "--video", str(vod), "--at", "0:00:08/6", "--mark-after", "2",
                 "--transcript", str(transcript), "--out-dir", str(out), "--game", "CS2",
                 "--lang", "en"])
    assert code == 0
    printed = capsys.readouterr().out
    assert "clip_01_hand: fertig in" in printed
    assert (out / "bericht.html").exists()
    text = (out / "clip_01_hand.txt").read_text(encoding="utf-8")
    assert "#counterstrike" in text and "#cs2" in text and "#english" in text
    before = (out / "clip_01_hand.mp4").stat().st_mtime_ns
    srt = out / "clip_01_hand.srt"
    srt.write_text(srt.read_text(encoding="utf-8").replace("beste", "allerbeste"), "utf-8")
    assert main(["make-clips", "--rerender", "clip_01", "--out-dir", str(out)]) == 0
    assert (out / "clip_01_hand.mp4").stat().st_mtime_ns != before
    assert "ALLERBESTE" in (out / "clip_01_hand.ass").read_text(encoding="utf-8")
    info = stream_info(out / "clip_01_hand.mp4")
    # Kürzester Clip laut Standard 12 s → hier das ganze 12-s-Video
    assert abs(float(info["format"]["duration"]) - 12.0) < 0.25


def test_source_with_60_fps_stays_60(tmp_path):
    video = tmp_path / "v60.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=60:duration=3",
                    "-c:v", "libx264", "-preset", "ultrafast", str(video)], check=True)
    probe = probe_video(video)
    assert probe.fps == 60 and not probe.has_audio
    clips = mc.plan_clips([mc.parse_at("0:00:02/5")], mc.HuntSettings(mark_after_seconds=1, min_clip_seconds=5),
                          probe.duration)
    results, _ = mc.make_clips(clips, probe, mc.MakeOptions(video=video, out_dir=tmp_path / "o",
                                                            template="zoom", subtitles=False),
                               transcript=None, progress=lambda text: None)
    info = stream_info(tmp_path / "o" / f"{results[0].name}.mp4")
    assert info["streams"][0]["avg_frame_rate"] == "60/1"
    assert len(info["streams"]) == 1  # Quelle ohne Ton → Clip ohne Ton, kein Absturz
