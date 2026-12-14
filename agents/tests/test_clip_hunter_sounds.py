"""Geräusche des Streamers (Klassifikator für Audio-Events) – mit nachgebautem Modell und
synthetischen Tönen. Das echte Modell wird hier nie geladen (kein Netz in den Tests)."""
import builtins
import io
import json
import shutil
import subprocess
import sys

import pytest
from test_clip_hunter_markers import EXAMPLE, FakeHelixClips

from streaming_agents.clip_hunter import cli, hybrid, sound_events
from streaming_agents.clip_hunter.hunter import hunt
from streaming_agents.clip_hunter.markers import Mark, group_marks, mark_window
from streaming_agents.clip_hunter.models import ClipCandidate, HuntSettings
from streaming_agents.clip_hunter.sound_events import (
    REACTION_GROUPS,
    STORED_CLASSES,
    SoundError,
    SoundMoment,
    SoundTrack,
    load_sounds,
    mel_filterbank,
    save_sounds,
    sound_marks,
    sound_moments,
)
from streaming_agents.clip_hunter.twitch_api import HelixClient

needs_ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                  reason="ffmpeg/ffprobe nicht installiert")


def track(seconds=3600, speech=80, **spans):
    """Spur mit Sprache überall; ``spans``: Klasse → [(von, bis, Prozent), …]."""
    classes = {name: [0] * seconds for name in STORED_CLASSES}
    classes["Male speech, man speaking"] = [speech] * seconds
    for key, items in spans.items():
        name = {"laughter": "Laughter", "screaming": "Screaming", "shout": "Shout",
                "cheering": "Cheering", "gasp": "Gasp", "gunshot": "Gunshot, gunfire",
                "crowd": "Crowd", "talk": "Male speech, man speaking"}[key]
        for start, end, value in items:
            for second in range(start, end):
                classes[name][second] = value
    return SoundTrack(duration_seconds=seconds, classes=classes)


# ---------- Auswertung ----------
def test_laughter_spike_is_a_moment_against_own_normal():
    moments = sound_moments(track(laughter=[(1000, 1004, 90)]))
    assert [round(m.second) for m in moments] == [1001]
    moment = moments[0]
    assert moment.groups == ["laugh"] and moment.top_class == "Laughter"
    assert moment.probability == 0.9 and 0 < moment.strength <= 1


def test_constant_level_is_normal_not_a_moment():
    # Ein Kanal, in dem das Modell ständig ein wenig Lachen hört: nur die Spitze zählt.
    busy = track(laughter=[(0, 3600, 30), (2000, 2004, 95)])
    assert [round(m.second) for m in sound_moments(busy)] == [2001]
    assert sound_moments(track(laughter=[(0, 3600, 40)])) == []


def test_floor_ignores_weak_detections():
    assert sound_moments(track(laughter=[(1000, 1004, 15)])) == []


def test_no_moment_without_speech_nearby():
    quiet = track(speech=0, laughter=[(1000, 1004, 90)])
    assert sound_moments(quiet) == []
    # Sprache bis 3 s daneben reicht (Lachen folgt oft auf einen Satz).
    nearby = track(speech=0, laughter=[(1000, 1004, 90)], talk=[(1005, 1007, 60)])
    assert len(sound_moments(nearby)) == 1


def test_game_sound_louder_than_reaction_does_not_count():
    shooter = track(screaming=[(500, 504, 70)], gunshot=[(500, 504, 90)])
    assert sound_moments(shooter) == []
    real = track(screaming=[(500, 504, 90)], gunshot=[(500, 504, 40)])
    assert [m.groups for m in sound_moments(real)] == [["scream"]]
    crowd = track(cheering=[(800, 804, 70)], crowd=[(800, 804, 80)])
    assert sound_moments(crowd) == []


def test_min_gap_and_several_groups_strengthen():
    both = track(laughter=[(1000, 1004, 90)], cheering=[(1000, 1004, 90)],
                 gasp=[(1010, 1013, 90)], screaming=[(3000, 3004, 90)])
    moments = sound_moments(both)
    assert [round(m.second) for m in moments] == [1001, 3001]
    assert set(moments[0].groups) >= {"laugh", "cheer"}
    assert moments[0].score > moments[1].score


def test_groups_filter_and_class_selection():
    data = track(laughter=[(1000, 1004, 90)], shout=[(2000, 2004, 90)])
    assert [m.top_class for m in sound_moments(data, groups=["scream"])] == ["Shout"]
    # Babylachen und Kinderrufe zählen bewusst nicht.
    names = {name for names in REACTION_GROUPS.values() for name in names}
    assert "Baby laughter" not in names and "Children shouting" not in names


def test_sound_marks_window_and_labels():
    moments = sound_moments(track(laughter=[(1000, 1004, 90)]))
    mark = sound_marks(moments)[0]
    assert mark.source == "sound" and mark.description.startswith("Lachen (Laughter, 90 %)")
    assert sound_marks(moments, "en")[0].description.startswith("laughter")
    assert mark_window(mark, HuntSettings()) == (mark.at_seconds - 20, mark.at_seconds + 10)
    chat = Mark(source="chat_command", kind="call", at_seconds=2500, role="viewer", user="a")
    groups = group_marks([mark, chat], HuntSettings())
    assert [g.source for g in groups] == ["chat_command", "sound"]
    assert 0.30 <= groups[1].score <= 0.59


def test_unconfirmed_sound_after_chat_reactions_confirmed_before():
    # Messung 14.12.2026: Geräusche vor dem Chat verdrängten dessen Stellen (Top 15: 9 statt 11
    # von 74). Nur vom Chat bestätigte Geräusche stehen vor den Chat-Reaktionen.
    def auto(rank, at, origin):
        return ClipCandidate(rank=rank, start_seconds=at - 20, end_seconds=at + 10,
                             anchor_seconds=at, score=70, confidence="medium",
                             category="reaction", signals=[origin], origin=origin,
                             reasons=["x"])

    settings = HuntSettings()
    marks = [Mark(source="sound", kind="sound", at_seconds=at, strength=0.9, role="streamer",
                  description="Lachen")
             for at in (1000.0, 3000.0)]
    candidates = [auto(1, 1005, "chat"), auto(2, 2000, "chat"), auto(3, 5000, "audio"),
                  auto(4, 3005, "audio")]
    result = hybrid.combine(candidates, group_marks(marks, settings, 6000), settings)
    order = [(c.origin, round(c.anchor_seconds)) for c in result]
    assert order == [("sound", 1000), ("chat", 2000), ("sound", 3000), ("audio", 5000)]
    assert result[2].confidence == "low"
    assert any("Geräusch in deinem Ton: Lachen" in reason for reason in result[0].reasons)
    assert hybrid.UNCONFIRMED_RANK["voice"] < hybrid.UNCONFIRMED_RANK["sound"] < 5


def test_hunt_with_sounds_and_without_marks():
    from test_clip_hunter_markers import _log, _msg

    log = _log([_msg(100 + i * 20, f"u{i % 7}", "lol was geht") for i in range(150)]
               + [_msg(2500, "s", "!mark", broadcaster=True)])
    data = track(seconds=3600, laughter=[(1200, 1204, 90)])
    result = hunt(chat_log=log, sounds=data)
    assert result.marks.counts == {"chat_command": 1, "sound": 1}
    sound = next(c for c in result.candidates if c.origin == "sound")
    assert sound.start_seconds <= 1201 <= sound.end_seconds
    assert all(c.origin != "sound" for c in hunt(
        chat_log=log, sounds=data, settings=HuntSettings(marks=False)).candidates)
    only = hunt(sounds=data)
    assert [c.origin for c in only.candidates] == ["sound"]


def test_save_and_load_sounds(tmp_path):
    data = track(seconds=10, laughter=[(2, 4, 55)])
    path = save_sounds(data, tmp_path / "x" / "geraeusche.json")
    loaded = load_sounds(path)
    assert loaded.classes["Laughter"][:5] == [0, 0, 55, 55, 0] and loaded.length == 10
    assert loaded.series("Laughter")[2] == 0.55
    bad = tmp_path / "kaputt.json"
    bad.write_text(json.dumps({"format": "etwas anderes"}), encoding="utf-8")
    with pytest.raises(SoundError):
        load_sounds(bad)
    with pytest.raises(SoundError):
        load_sounds(tmp_path / "fehlt.json")


def test_empty_track_has_no_moments():
    assert sound_moments(SoundTrack()) == []
    assert sound_marks([SoundMoment(second=5, score=1, strength=0.4)])[0].description == ""


# ---------- Modell und Ton ----------
def test_mel_filterbank_slaney():
    bank = mel_filterbank()
    assert len(bank) == 513 and len(bank[0]) == 64
    assert all(value >= 0 for row in bank for value in row)
    # Unter f_min (50 Hz) und über f_max (14 kHz) ist alles 0; jedes Band hat Gewicht.
    assert all(value == 0 for value in bank[0]) and all(value == 0 for value in bank[-1])
    assert all(any(row[mel] > 0 for row in bank) for mel in range(64))


def test_mel_filterbank_matches_torchaudio():
    torch = pytest.importorskip("torch")
    functional = pytest.importorskip("torchaudio.functional")
    reference = functional.melscale_fbanks(513, 50.0, 14000.0, 64, 32000, "slaney", "slaney")
    ours = torch.tensor(mel_filterbank(), dtype=reference.dtype)
    assert float((ours - reference).abs().max()) < 1e-6


def test_without_torch_is_friendly(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "torch":
            raise ImportError("kein torch")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(SoundError, match="sounds"):
        sound_events.SoundClassifier()


class EnergyModel:
    """Nachgebautes Modell: laut = „Laughter“, Sprache immer 90 %, sonst 0."""

    def __init__(self, torch, class_names):
        self.torch = torch
        self.laugh = class_names.index("Laughter")
        self.speech = class_names.index("Speech")
        self.count = len(class_names)
        self.calls = 0

    def __call__(self, logmel):
        self.calls += 1
        torch = self.torch
        steps = logmel.shape[1] // 4
        loudest = logmel[:, :steps * 4].amax(dim=2).reshape(logmel.shape[0], steps, 4)
        out = torch.zeros(logmel.shape[0], steps, self.count)
        out[:, :, self.laugh] = (loudest.mean(dim=2) > 10).float() * 0.95
        out[:, :, self.speech] = 0.9
        return out


def _classifier(torch):
    names = list(STORED_CLASSES) + ["Dog"]
    model = EnergyModel(torch, names)
    return sound_events.SoundClassifier(model=model, class_names=names), model


@needs_ffmpeg
def test_classifier_finds_loud_bursts_in_synthetic_audio(tmp_path):
    torch = pytest.importorskip("torch")
    pytest.importorskip("numpy")
    path = tmp_path / "ton.wav"
    # Leises Rauschen, laute Töne bei 40–43 s und über der Stückgrenze bei 118–122 s.
    expr = ("0.001*sin(2*PI*300*t)+0.6*sin(2*PI*1000*t)*between(t\\,40\\,43)"
            "+0.6*sin(2*PI*700*t)*between(t\\,118\\,122)")
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"aevalsrc={expr}:s=32000:d=150", "-ac", "1", str(path)], check=True)
    classifier, model = _classifier(torch)
    messages = []
    data = classifier.classify(sound_events.decode_chunks(path), 150, progress=messages.append)
    laughter = data.classes["Laughter"]
    assert len(laughter) == 150 and model.calls == 3 and messages
    loud = [second for second, value in enumerate(laughter) if value >= 50]
    assert loud[0] in (39, 40) and 42 <= max(s for s in loud if s < 100) <= 43
    assert all(second in loud for second in range(119, 121))  # über die Stückgrenze hinweg
    assert data.classes["Speech"][75] == 90 and data.classes["Gasp"][75] == 0
    moments = sound_moments(data, quantile=0.9)
    assert [m.groups for m in moments] == [["laugh"], ["laugh"]]


def test_classifier_rejects_model_without_needed_classes():
    torch = pytest.importorskip("torch")
    with pytest.raises(SoundError, match="Klassen"):
        sound_events.SoundClassifier(model=EnergyModel(torch, ["Laughter", "Speech"]),
                                     class_names=["Laughter", "Speech"])


def test_pretrained_loading_with_local_files(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    safetensors = pytest.importorskip("safetensors.torch")
    hub = pytest.importorskip("huggingface_hub")
    names = list(STORED_CLASSES) + ["Dog"]
    model = sound_events.build_model(torch, len(names))
    state = dict(model.state_dict())
    state["melspec_extractor.mel_scale.fb"] = torch.zeros(1)  # wie auf dem Hub, wird ignoriert
    safetensors.save_file(state, str(tmp_path / "model.safetensors"))
    (tmp_path / "classes.txt").write_text("\n".join(names) + "\n", encoding="utf-8")
    calls = []

    def fake_download(repo, filename, revision):
        calls.append((repo, filename, revision))
        return str(tmp_path / filename)

    monkeypatch.setattr(hub, "hf_hub_download", fake_download)
    classifier = sound_events.SoundClassifier()
    assert classifier.class_names[-1] == "Dog"
    assert {revision for _, _, revision in calls} == {sound_events.MODEL_REVISION}
    rows = classifier.probabilities(torch.zeros(32000 * 3))
    assert len(rows) == 75 and len(rows[0]) == len(STORED_CLASSES)
    assert all(0 < value <= 1 for value in rows[0])


def test_decode_chunks_cover_audio_once(tmp_path, monkeypatch):
    np = pytest.importorskip("numpy")
    source = tmp_path / "ton.m4a"
    source.write_bytes(b"x")
    samples = np.arange(150 * sound_events.SAMPLE_RATE, dtype=np.int64) % 30000
    raw = samples.astype("<i2").tobytes()

    class FakeProcess:
        def __init__(self, command, **kwargs):
            self.command = command
            self.stdout = io.BytesIO(raw)

        def wait(self):
            return 0

    monkeypatch.setattr(sound_events, "require_ffmpeg", lambda: None)
    chunks = list(sound_events.decode_chunks(source, popen=FakeProcess))
    cores = [(round(core_start), round(core_end)) for _, core_start, core_end, _ in chunks]
    assert cores == [(0, 60), (60, 120), (120, 150)]
    starts = [round(start) for start, _, _, _ in chunks]
    assert starts == [0, 58, 118]
    lengths = [round(len(audio) / sound_events.SAMPLE_RATE) for _, _, _, audio in chunks]
    assert lengths == [62, 64, 32]
    first = chunks[1][3][0] * 32768
    assert round(first) == int(samples[58 * sound_events.SAMPLE_RATE])


# ---------- Kommandozeile ----------
def _sounds_file(tmp_path, at=1800):
    return save_sounds(track(seconds=3600, laughter=[(at, at + 4, 90)]),
                       tmp_path / "geraeusche.json")


def test_cli_analyze_with_sounds_file(tmp_path, capsys):
    path = _sounds_file(tmp_path)
    out = tmp_path / "ergebnis.json"
    assert cli.main(["analyze", "--chat", EXAMPLE, "--sounds-file", str(path),
                     "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Geräusche geladen" in printed and "Geräusche" in printed
    result = json.loads(out.read_text(encoding="utf-8"))["result"]
    assert result["marks"]["counts"]["sound"] == 1
    assert cli.main(["analyze", "--chat", EXAMPLE, "--sounds"]) == 2
    assert cli.main(["analyze", "--chat", EXAMPLE, "--sounds-file", str(path),
                     "--no-marks"]) == 2
    assert cli.main(["analyze", "--chat", EXAMPLE, "--sounds-out", "x.json"]) == 2
    assert cli.main(["analyze", "--video", "a.m4a", "--sounds", "--sounds-file",
                     str(path)]) == 2


def test_cli_evaluate_sound_variants(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(HelixClient, "from_env",
                        classmethod(lambda cls: cls("cid", "geheim", opener=FakeHelixClips())))
    path = _sounds_file(tmp_path, at=2410)  # Zuschauer-Clip bei 2400–2430
    assert cli.main(["evaluate", "--twitch-video", "1234567890", "--chat", EXAMPLE,
                     "--sounds-file", str(path), "--sound-variants"]) == 0
    printed = capsys.readouterr().out
    assert "nur Geräusche" in printed and "Geräusche + Chat" in printed
    line = next(row for row in printed.splitlines() if "nur Geräusche" in row)
    assert "1 Stellen" in line and "Top 10: 1/" in line
    assert cli.main(["evaluate", "--twitch-video", "1234567890", "--chat", EXAMPLE,
                     "--sound-variants"]) == 2


def test_cli_sounds_command(tmp_path, monkeypatch, capsys):
    calls = {}

    def fake_classify(recording, overwrite, out, *, start=0.0, end=None):
        calls.update(recording=recording, out=out, start=start, end=end)
        data = track(seconds=60, laughter=[(5, 8, 70)])
        save_sounds(data, out)
        return data

    monkeypatch.setattr(cli, "_classify_sounds", fake_classify)
    out = tmp_path / "g.json"
    assert cli.main(["sounds", "--video", "vod.m4a", "--out", str(out), "--start", "1",
                     "--end", "2"]) == 0
    assert calls == {"recording": "vod.m4a", "out": str(out), "start": 60.0, "end": 120.0}
    assert "klassifiziert" in capsys.readouterr().out
    assert cli.main(["sounds", "--video", "vod.m4a", "--out", str(out), "--start", "5",
                     "--end", "2"]) == 2


def test_no_module_level_torch_import():
    # Ohne das Extra „sounds“ muss der Clip Hunter weiter funktionieren.
    assert "torch" not in sound_events.__dict__
    assert sys.modules.get("streaming_agents.clip_hunter.sound_events") is sound_events
