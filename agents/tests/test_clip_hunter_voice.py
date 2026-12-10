"""Stimme des Streamers (Strategie „Hybrid“, Teil 2) – nur synthetische Transkripte und Töne."""
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_clip_hunter_ai import FakeModel
from test_clip_hunter_markers import EXAMPLE, FakeHelixClips

from streaming_agents.clip_hunter import cli, voice
from streaming_agents.clip_hunter.ai_stage import review_candidates
from streaming_agents.clip_hunter.audio_signal import MediaInfo, audio_levels
from streaming_agents.clip_hunter.hunter import hunt
from streaming_agents.clip_hunter.markers import Mark, group_marks, mark_window
from streaming_agents.clip_hunter.models import HuntSettings
from streaming_agents.clip_hunter.twitch_api import HelixClient
from streaming_agents.clip_hunter.voice import (
    SpeechSegment,
    StoredTranscript,
    Transcript,
    VoiceError,
    WhisperWords,
    Word,
    load_transcript,
    plan_sections,
    save_transcript,
    segment_cues,
    voice_marks,
    voice_moments,
)

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                  reason="ffmpeg/ffprobe nicht installiert")


def seg(start, text, length=None, words=True, **extra):
    parts = text.split()
    length = length or max(1.0, 0.4 * len(parts))
    step = length / max(1, len(parts))
    word_list = [Word(start=round(start + i * step, 2), end=round(start + (i + 1) * step, 2),
                      text=part) for i, part in enumerate(parts)] if words else []
    return SpeechSegment(start=start, end=start + length, text=text, words=word_list, **extra)


CALM = ["also ich geh jetzt hier rüber", "mal schauen was der gegner macht",
        "ich glaube wir sollten links gehen", "okay das ist eine gute position",
        "hat jemand gefragt welche maus ich habe", "die runde lief ganz normal",
        "jetzt kaufen wir mal neue waffen", "wir spielen heute noch ein paar runden"]


def calm_transcript(until=1200, every=30):
    return [seg(t, CALM[(t // every) % len(CALM)], length=4) for t in range(0, until, every)]


def kinds(segment):
    return sorted({cue for _, cue in segment_cues(segment)})


# ---------- einzelne Reaktionen ----------
@pytest.mark.parametrize("text, expected", [
    ("[laughter]", ["laugh"]),
    ("(lacht) das gibt es doch nicht", ["laugh"]),
    ("hahaha what", ["exclaim", "laugh"]),
    ("Oh mein Gott!", ["phrase"]),
    ("LET'S GOOOO", ["elongated", "phrase"]),
    ("nein nein nein nein", ["exclaim", "phrase", "repeat"]),
    ("what the fuck", ["exclaim", "phrase", "swear"]),
    ("Scheiße, verdammt", ["swear"]),
    ("no way bro", ["phrase"]),
    ("ich geh mal kurz was trinken", []),
])
def test_segment_cues(text, expected):
    assert kinds(seg(10, text)) == expected


def test_segment_cues_without_word_times_use_segment():
    cues = segment_cues(seg(100, "oh mein gott hahaha", length=2, words=False))
    assert {cue for _, cue in cues} == {"laugh", "phrase"}
    assert all(100 <= second <= 102 for second, _ in cues)


def test_whisper_hallucinations_and_silence_are_ignored():
    assert segment_cues(seg(10, "Thanks for watching! hahaha")) == []
    assert segment_cues(seg(10, "Untertitel im Auftrag des ZDF")) == []
    assert segment_cues(seg(10, "oh mein gott", no_speech_prob=0.9)) == []


# ---------- Momente ----------
def test_voice_moment_found_at_reaction_and_not_in_calm_talk():
    segments = calm_transcript() + [seg(605, "nein nein nein oh mein gott"),
                                    seg(608, "hahaha [laughter]")]
    moments = voice_moments(Transcript(segments=sorted(segments, key=lambda s: s.start)))
    assert len(moments) == 1
    moment = moments[0]
    assert 604 <= moment.second <= 610
    assert {"laugh", "phrase", "repeat"} <= set(moment.cues)
    assert 0 < moment.strength < 1 and "oh mein gott" in moment.excerpt
    assert voice_moments(Transcript(segments=calm_transcript())) == []


def test_single_short_exclamation_is_not_a_moment():
    segments = calm_transcript() + [seg(305, "what")]
    assert voice_moments(Transcript(segments=segments)) == []


def test_stronger_reactions_score_higher_and_min_gap():
    segments = calm_transcript() + [
        seg(200, "oh mein gott"), seg(210, "hahaha"),  # ein Moment (10 s auseinander)
        seg(700, "no way no way no way what the fuck hahaha [laughter]")]
    moments = voice_moments(Transcript(segments=segments))
    assert len(moments) == 2
    weak, strong = moments
    assert strong.score > weak.score and strong.second >= 700


def test_fast_speech_counts_against_own_normal_rate():
    segments = calm_transcript(until=600)
    burst = "warte warte der ist doch da hinten links oben schnell schnell rüber jetzt"
    segments.append(seg(400, burst, length=2.0))  # ca. 7 Wörter/s statt ca. 1,7
    moments = voice_moments(Transcript(segments=sorted(segments, key=lambda s: s.start)))
    assert moments and "fast" in moments[0].cues and 399 <= moments[0].second <= 402


def test_loudness_only_counts_inside_speech():
    segments = calm_transcript(until=600)
    levels = [(t / 2, -30.0) for t in range(1200)]
    # Explosion im Spiel ohne Sprache (310–315 s): zählt nicht.
    levels = [(s, -5.0 if 310 <= s <= 315 else level) for s, level in levels]
    # Der Streamer schreit in einem Sprachabschnitt (240–244 s): zählt.
    levels = [(s, -12.0 if 240 <= s <= 244 else level) for s, level in levels]
    moments = voice_moments(Transcript(segments=segments), levels)
    assert [m.second for m in moments if "loud" in m.cues] == [242.0]


def test_voice_marks_and_window_and_rank():
    moments = voice_moments(Transcript(segments=calm_transcript() + [
        seg(605, "oh mein gott hahaha nein nein nein")]))
    marks = voice_marks(moments)
    assert marks[0].source == "voice" and marks[0].description.startswith("Lachen")
    assert "oh mein gott" in marks[0].description
    window = mark_window(marks[0], HuntSettings())
    assert window == (marks[0].at_seconds - 20, marks[0].at_seconds + 10)
    english = voice_marks(moments, "en")[0].description
    assert english.startswith("laughter")
    chat = Mark(source="chat_command", kind="call", at_seconds=2000, role="viewer", user="a")
    groups = group_marks([*marks, chat], HuntSettings())
    assert [g.source for g in groups] == ["chat_command", "voice"]
    assert 0.30 <= groups[1].score <= 0.59


def test_hunt_with_transcript_ranks_voice_between_chat_marks_and_chat():
    transcript = Transcript(segments=calm_transcript(until=3600) + [
        seg(1205, "oh mein gott hahaha nein nein nein [laughter]")])
    from test_clip_hunter_markers import _log, _msg
    log = _log([_msg(100 + i * 20, f"u{i % 7}", "lol was geht") for i in range(150)]
               + [_msg(2500, "s", "!mark", broadcaster=True)])
    result = hunt(chat_log=log, transcript=transcript)
    origins = [c.origin for c in result.candidates]
    assert origins[0] == "chat_command" and origins[1] == "voice"
    assert result.marks.counts == {"chat_command": 1, "voice": 1}
    voice_candidate = result.candidates[1]
    assert any("Stimme" in reason for reason in voice_candidate.reasons)
    assert voice_candidate.start_seconds <= 1205 <= voice_candidate.end_seconds
    # Ohne Markierungen (alter Modus) bleibt die Stimme aus.
    assert all(c.origin != "voice" for c in hunt(
        chat_log=log, transcript=transcript, settings=HuntSettings(marks=False)).candidates)


def test_unconfirmed_voice_ranks_after_chat_reactions_and_before_audio():
    # Messung 10.12.2026: Stimme allein war nicht besser als Zufall und verdrängte im Rang vor
    # dem Chat dessen Stellen. Nur vom Chat bestätigte Stimme bleibt vor den Chat-Reaktionen.
    from streaming_agents.clip_hunter.hybrid import combine
    from streaming_agents.clip_hunter.models import ClipCandidate

    def auto(rank, at, origin):
        return ClipCandidate(rank=rank, start_seconds=at - 20, end_seconds=at + 10,
                             anchor_seconds=at, score=70, confidence="medium",
                             category="reaction", signals=[origin], origin=origin,
                             reasons=["x"])

    settings = HuntSettings()
    voice_at = [1000.0, 3000.0]  # 1000 s bestätigt der Chat, 3000 s nicht
    marks = [Mark(source="voice", kind="voice", at_seconds=at, strength=0.9, role="streamer")
             for at in voice_at]
    # Die Lautstärke-Spitze bei 3005 s zeigt dieselbe Stelle wie die Stimme: sie weicht.
    candidates = [auto(1, 1005, "chat"), auto(2, 2000, "chat"), auto(3, 5000, "audio"),
                  auto(4, 3005, "audio")]
    result = combine(candidates, group_marks(marks, settings, 6000), settings)
    order = [(c.origin, round(c.anchor_seconds)) for c in result]
    assert order[0] == ("voice", 1000)
    assert order[1:] == [("chat", 2000), ("voice", 3000), ("audio", 5000)]
    assert result[2].confidence == "low" and result[2].reasons
    assert [c.rank for c in result] == [1, 2, 3, 4]


# ---------- Abschnitte und Transkription ----------
def test_plan_sections_all_and_focus():
    assert plan_sections(1500) == [(0, 600), (600, 1200), (1200, 1500)]
    assert plan_sections(3600, [100, 130, 2000], margin=60) == [(40, 190), (1940, 2060)]
    assert plan_sections(100, [10], margin=60) == [(0, 70)]
    long = plan_sections(5000, [1000, 1500, 2000], margin=600)
    assert all(end - start <= 600 for start, end in long)
    assert long[0][0] == 400 and long[-1][1] == 2600


class FakeWhisper:
    def __init__(self):
        self.calls = []

    def transcribe(self, path, **options):
        self.calls.append(options)
        words = [SimpleNamespace(start=1.0, end=1.4, word=" oh"),
                 SimpleNamespace(start=1.4, end=1.8, word=" mein"),
                 SimpleNamespace(start=1.8, end=2.2, word=" Gott")]
        parts = [SimpleNamespace(start=1.0, end=2.2, text=" oh mein Gott", words=words,
                                 no_speech_prob=0.01),
                 SimpleNamespace(start=3.0, end=3.5, text="  ", words=[], no_speech_prob=0.0)]
        return iter(parts), SimpleNamespace(language="de")


def test_whisper_words_offsets_and_options(tmp_path, monkeypatch):
    monkeypatch.setattr(voice, "require_ffmpeg", lambda: None)
    recording = tmp_path / "vod.m4a"
    recording.write_bytes(b"x")
    commands = []
    model = FakeWhisper()
    transcriber = WhisperWords("small", runner=lambda cmd, **_: commands.append(cmd),
                               model=model)
    transcript = transcriber.transcribe(recording, [(0, 600), (1200, 1300)])
    assert [seg.start for seg in transcript.segments] == [1.0, 1201.0]
    assert transcript.segments[1].words[2].text == "Gott"
    assert transcript.segments[1].words[0].start == 1201.0
    assert transcript.language == "de" and transcript.covered == [(0, 600), (1200, 1300)]
    assert model.calls[0]["word_timestamps"] is True and model.calls[0]["vad_filter"] is True
    assert "-ss" in commands[1] and commands[1][commands[1].index("-ss") + 1] == "1200.00"
    assert model.calls[1]["language"] == "de"  # erkannte Sprache wird beibehalten


def test_whisper_words_without_library_is_friendly(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "faster_whisper":
            raise ImportError("fehlt")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(VoiceError, match="faster-whisper"):
        WhisperWords("small")


def test_transcript_roundtrip_and_invalid(tmp_path):
    transcript = Transcript(model="small", segments=[seg(5, "hahaha")], covered=[(0, 60)])
    path = save_transcript(transcript, tmp_path / "t.json")
    assert load_transcript(path) == transcript
    (tmp_path / "bad.json").write_text('{"format": "anders"}', encoding="utf-8")
    with pytest.raises(VoiceError):
        load_transcript(tmp_path / "bad.json")
    with pytest.raises(VoiceError):
        load_transcript(tmp_path / "fehlt.json")


def test_stored_transcript_feeds_ai_stage_without_recording():
    transcript = Transcript(segments=[seg(1210, "oh mein gott hahaha"), seg(5000, "später")])
    stored = StoredTranscript(transcript)
    window = stored.transcribe(None, 1200, 1240)
    assert [(item.start, item.text) for item in window] == [(10.0, "oh mein gott hahaha")]
    result = hunt(transcript=Transcript(segments=calm_transcript(until=3600) + [
        seg(1210, "oh mein gott hahaha nein nein nein")]), marks=[])
    model = FakeModel()
    outcome = review_candidates(result, model, settings=HuntSettings(), transcriber=stored,
                                max_candidates=1)
    assert outcome.reviewed == 1 and "oh mein gott" in model.calls[0][1]


# ---------- echter Ton (synthetisch, mit ffmpeg) ----------
@needs_ffmpeg
def test_loud_speech_in_real_audio_file(tmp_path):
    """Kleine synthetische Testdatei: leiser „Sprecher“ (Ton 220 Hz, alle 30 s für 4 s), eine
    laute Stelle im Sprachabschnitt und eine laute Explosion ohne Sprache (310–315 s)."""
    path = tmp_path / "stimme.wav"
    expr = ("0.05*sin(2*PI*220*t)*lt(mod(t\\,30)\\,4)"
            "+0.6*sin(2*PI*220*t)*between(t\\,240\\,244)"
            "+0.9*sin(2*PI*80*t)*between(t\\,310\\,315)")
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"aevalsrc={expr}:s=16000:d=600", "-ac", "1", str(path)], check=True)
    levels = audio_levels(path, 0.5)
    moments = voice_moments(Transcript(segments=calm_transcript(until=600)), levels)
    loud = [m.second for m in moments if "loud" in m.cues]
    assert loud == [242.0]


# ---------- Kommandozeile ----------
def _transcript_file(tmp_path, reaction_at=3000):
    transcript = Transcript(model="small", segments=sorted(
        calm_transcript(until=3600) + [seg(reaction_at, "oh mein gott hahaha nein nein nein")],
        key=lambda s: s.start))
    return save_transcript(transcript, tmp_path / "transkript.json")


def test_cli_analyze_with_transcript(tmp_path, capsys):
    path = _transcript_file(tmp_path, reaction_at=1800)
    out = tmp_path / "ergebnis.json"
    assert cli.main(["analyze", "--chat", EXAMPLE, "--transcript", str(path),
                     "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Transkript geladen" in printed and "deine Stimme" in printed
    result = json.loads(out.read_text(encoding="utf-8"))["result"]
    assert result["marks"]["counts"]["voice"] == 1
    assert cli.main(["analyze", "--chat", EXAMPLE, "--voice"]) == 2
    assert cli.main(["analyze", "--chat", EXAMPLE, "--transcript", str(path),
                     "--no-marks"]) == 2
    assert cli.main(["analyze", "--chat", EXAMPLE, "--transcript-out", "x.json"]) == 2


def test_cli_evaluate_voice_variants(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(HelixClient, "from_env",
                        classmethod(lambda cls: cls("cid", "geheim", opener=FakeHelixClips())))
    path = _transcript_file(tmp_path, reaction_at=2410)  # Zuschauer-Clip bei 2400–2430
    assert cli.main(["evaluate", "--twitch-video", "1234567890", "--chat", EXAMPLE,
                     "--transcript", str(path), "--voice-variants"]) == 0
    printed = capsys.readouterr().out
    assert "nur Stimme" in printed and "Stimme + Chat" in printed and "Hybrid gesamt" in printed
    line = next(row for row in printed.splitlines() if "nur Stimme" in row)
    assert "1 Stellen" in line and "Top 10: 1/" in line
    assert cli.main(["evaluate", "--twitch-video", "1234567890", "--chat", EXAMPLE,
                     "--voice-variants"]) == 2


def test_cli_evaluate_voice_focus_transcribes_only_around_found_places(tmp_path, monkeypatch):
    # Früher wurde --voice-scope focus bei evaluate ignoriert und immer das ganze VOD
    # transkribiert (gefunden bei der Messung am 10.12.2026).
    monkeypatch.setattr(HelixClient, "from_env",
                        classmethod(lambda cls: cls("cid", "geheim", opener=FakeHelixClips())))
    monkeypatch.setattr(cli, "probe_media", lambda path: MediaInfo(3600, True, False))
    import streaming_agents.clip_hunter.hunter as hunter_module
    monkeypatch.setattr(hunter_module, "probe_media",
                        lambda path: MediaInfo(3600, False, False))
    seen = {}

    class FakeWords:
        def __init__(self, model, language):
            pass

        def transcribe(self, video, sections, progress=None):
            seen["sections"] = sections
            return Transcript(segments=[])

    monkeypatch.setattr(cli, "WhisperWords", FakeWords)
    video = tmp_path / "vod.m4a"
    video.write_bytes(b"")
    assert cli.main(["evaluate", "--twitch-video", "1234567890", "--chat", EXAMPLE,
                     "--video", str(video), "--voice", "--voice-scope", "focus"]) == 0
    total = sum(end - start for start, end in seen["sections"])
    assert 0 < total < 3600


def test_cli_transcribe_command(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "probe_media", lambda path: MediaInfo(1500, True, False))
    seen = {}

    class FakeWords:
        def __init__(self, model, language):
            seen["model"], seen["language"] = model, language

        def transcribe(self, video, sections, progress=None):
            seen["sections"] = sections
            return Transcript(model=seen["model"], segments=[seg(700, "hahaha")],
                              covered=sections)

    monkeypatch.setattr(cli, "WhisperWords", FakeWords)
    out = tmp_path / "t.json"
    assert cli.main(["transcribe", "--video", "vod.m4a", "--out", str(out), "--start", "10",
                     "--whisper-model", "base", "--voice-language", "de"]) == 0
    assert seen == {"model": "base", "language": "de",
                    "sections": [(600.0, 1200.0), (1200.0, 1500.0)]}
    assert load_transcript(out).segments[0].text == "hahaha"
    assert "1 Sprachabschnitte" in capsys.readouterr().out
    assert cli.main(["transcribe", "--video", "vod.m4a", "--out", str(out), "--overwrite",
                     "--start", "30", "--end", "20"]) == 2


def test_cli_analyze_voice_focus_transcribes_only_around_found_places(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "probe_media", lambda path: MediaInfo(3600, True, False))
    import streaming_agents.clip_hunter.hunter as hunter_module
    monkeypatch.setattr(hunter_module, "probe_media",
                        lambda path: MediaInfo(3600, False, False))
    seen = {}

    class FakeWords:
        def __init__(self, model, language):
            pass

        def transcribe(self, video, sections, progress=None):
            seen["sections"] = sections
            return Transcript(segments=[])

    monkeypatch.setattr(cli, "WhisperWords", FakeWords)
    video = tmp_path / "vod.mp4"
    video.write_bytes(b"")
    out = tmp_path / "t.json"
    assert cli.main(["analyze", "--video", str(video), "--chat", EXAMPLE, "--voice",
                     "--voice-scope", "focus", "--transcript-out", str(out),
                     "--out", str(tmp_path / "e.json")]) == 0
    total = sum(end - start for start, end in seen["sections"])
    assert 0 < total < 3600 and Path(out).exists()
