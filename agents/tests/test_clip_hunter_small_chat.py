"""Kleine Chats: TwitchDownloader-Import, Fehlalarm-Filter, Bewertung ohne Gleichstände,
Messung mit Zuschauer-Clips. Alle Daten sind synthetisch (keine echten Chats)."""
import gzip
import json
import random
import shutil
from pathlib import Path

import pytest
from chat_fixtures import START
from test_clip_hunter_audio import levels
from test_clip_hunter_fusion import FakeResponse

from streaming_agents.clip_hunter import cli
from streaming_agents.clip_hunter.audio_signal import detect_spikes
from streaming_agents.clip_hunter.chat_log import ChatLogError, read_chat_log
from streaming_agents.clip_hunter.chat_signal import analyze_chat
from streaming_agents.clip_hunter.evaluation import evaluate_time_hits
from streaming_agents.clip_hunter.fusion import build_candidates
from streaming_agents.clip_hunter.hunter import hunt
from streaming_agents.clip_hunter.models import (
    AudioSpike,
    ChatLog,
    ChatLogHeader,
    ChatMessage,
    ChatMoment,
    ChatStats,
    ClipCandidate,
    HuntSettings,
)
from streaming_agents.clip_hunter.reactions import (
    classify_with_channel_emotes,
    clip_signal,
    noise_kind,
    reaction_intensity,
)
from streaming_agents.clip_hunter.twitch_api import HelixClient, ViewerClip
from streaming_agents.clip_hunter.twitchdownloader import (
    convert,
    is_twitchdownloader_file,
    load_chat_file,
    notice_kind,
    read_twitchdownloader,
)

EXAMPLE = Path(__file__).parent / "data" / "twitchdownloader_beispiel.json"
EXAMPLE_START = 1796580000.0  # 2026-12-06T18:00:00Z


# ---------- Import aus TwitchDownloader ----------
def by_offset(log):
    return {round(m.ts - EXAMPLE_START, 1): m for m in log.messages}


def test_import_reads_times_alerts_bots_and_roles():
    log = read_twitchdownloader(EXAMPLE)
    assert log.header.channel == "testkanal" and log.header.source == "twitchdownloader"
    assert log.header.started_at == EXAMPLE_START
    messages = by_offset(log)
    assert messages[12].text == "hi" and messages[12].kind == "message"
    assert messages[1530.5].kind == "message"  # Dank für ein Geschenk ist kein Alarm
    assert messages[900].kind == "sub"
    assert messages[1500].kind == "gift"
    assert [m.kind for m in log.messages if round(m.ts - EXAMPLE_START) == 1501] == ["gift"] * 2
    assert messages[2100].kind == "raid"
    assert messages[2400].kind == "cheer"
    assert messages[2600].kind == "event"  # Watch-Streak
    assert messages[2700].kind == "message"  # „gifted“ mitten im Satz eines Zuschauers
    assert messages[3200].kind == "sub"  # ältere Dateien: user_notice_params mit msg-id
    assert messages[20].broadcaster and not messages[20].bot
    assert messages[3050].bot and messages[3060].bot  # Name „nightbot“ bzw. bot-badge
    assert messages[3004].mod and messages[3000].subscriber and messages[3002].subscriber


def test_import_pseudonymizes_and_keeps_no_names():
    log = read_twitchdownloader(EXAMPLE)
    users = {m.user for m in log.messages}
    assert len(users) == len({m.user for m in read_twitchdownloader(EXAMPLE).messages})
    dumped = log.model_dump_json()
    for name in ("zuschauer_a", "Zuschauer_A", "2001", "nightbot"):
        assert f'"user":"{name}"' not in dumped.replace(" ", "")
    assert all(len(user) == 12 for user in users)
    # gleicher Nutzer → gleiches Pseudonym innerhalb einer Datei
    messages = by_offset(log)
    assert messages[12].user == messages[3004].user != messages[3000].user


@pytest.mark.parametrize(("text", "kind"), [
    ("name subscribed at Tier 1. They've subscribed for 113 months!", "sub"),
    ("name subscribed with Prime.", "sub"),
    ("name converted from a Prime sub to a Tier 1 sub!", "sub"),
    ("name is gifting 50 Tier 1 Subs to kanal's community!", "gift"),
    ("name gifted a Tier 1 sub to other!", "gift"),
    ("An anonymous user gifted a Tier 1 sub to other!", "gift"),
    ("name is continuing the Gift Sub they got from other!", "gift"),
    ("22 raiders from name have joined!", "raid"),
    ("name watched 15 consecutive streams and sparked a watch streak!", "event"),
    ("Thanks for the gift sub!", None),
    ("we subscribed to the idea", None),
])
def test_notice_texts(text, kind):
    assert notice_kind(text) == kind


def test_analyze_accepts_twitchdownloader_json_directly(tmp_path, capsys):
    assert is_twitchdownloader_file(EXAMPLE)
    out = tmp_path / "ergebnis.json"
    assert cli.main(["analyze", "--chat", str(EXAMPLE), "--out", str(out)]) == 0
    result = json.loads(out.read_text(encoding="utf-8"))["result"]
    # Die Datei enthält die echte VOD-Startzeit: keine Warnung zur Ausrichtung.
    assert result["mode"] == "chat" and result["alignment_note"] is None
    assert result["chat"]["events"] == {"sub": 2, "gift": 3, "raid": 1, "cheer": 1, "event": 1}
    assert result["chat"]["noise"]["tech"] == 1
    assert result["chat"]["clip_signals"] == 2  # „clip it“ und der Clip-Link des Kanals
    # Zu wenige Nachrichten für eine Chat-Analyse – Markierungen im Chat zählen trotzdem
    # (Strategie „Hybrid“): Beide Momente liegen in den Schnittfenstern der ersten Kandidaten.
    assert result["chat"]["level"] == "none"
    assert result["marks"]["counts"] == {"chat_command": 2}
    top = sorted(result["candidates"][:2], key=lambda c: c["start_seconds"])
    assert all(c["origin"] == "chat_command" for c in top)
    assert top[0]["start_seconds"] <= 2996 <= top[0]["end_seconds"]
    assert top[1]["start_seconds"] <= 3055 <= top[1]["end_seconds"]


def test_import_command_writes_chat_log_and_gzip(tmp_path, capsys):
    target = tmp_path / "chat.jsonl"
    assert cli.main(["import-twitchdownloader", str(EXAMPLE), "--out", str(target)]) == 0
    printed = capsys.readouterr().out
    assert "Abos" in printed and "Raids" in printed and "pseudonymisiert" in printed
    log = read_chat_log(target)
    assert log.header.source == "twitchdownloader" and len(log.messages) == 20
    assert not is_twitchdownloader_file(target)
    assert load_chat_file(target).messages == log.messages
    packed = tmp_path / "chat.json.gz"
    with EXAMPLE.open("rb") as source, gzip.open(packed, "wb") as handle:
        shutil.copyfileobj(source, handle)
    assert len(load_chat_file(packed).messages) == 20
    # nie überschreiben ohne --overwrite
    assert cli.main(["import-twitchdownloader", str(EXAMPLE), "--out", str(target)]) == 2


def test_import_rejects_wrong_files(tmp_path):
    broken = tmp_path / "kaputt.json"
    broken.write_text('{"comments": [', encoding="utf-8")
    with pytest.raises(ChatLogError):
        read_twitchdownloader(broken)
    other = tmp_path / "anders.json"
    other.write_text('{"hallo": 1}', encoding="utf-8")
    with pytest.raises(ChatLogError):
        read_twitchdownloader(other)
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    payload["video"]["created_at"] = "gestern"
    with pytest.raises(ChatLogError):
        convert(payload)
    with pytest.raises(ChatLogError):
        read_twitchdownloader(tmp_path / "fehlt.json")
    assert cli.main(["import-twitchdownloader", str(other), "--out", str(tmp_path / "x")]) == 2


def test_import_skips_broken_comments_and_adds_extra_bots():
    payload = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    payload["comments"] += [{"content_offset_seconds": "?"}, "kaputt",
                            {"content_offset_seconds": 5, "commenter": None, "message": {}}]
    log = convert(payload, extra_bot_names=["Zuschauer_G"])
    assert log.skipped_lines == 3
    assert by_offset(log)[3200].bot


# ---------- Reaktionen, Clip-Signale, Fehlalarme ----------
@pytest.mark.parametrize(("text", "kind"), [
    ("hi", "greeting"), ("yoooo", "greeting"), ("hi @someone", "greeting"),
    ("good morning chat", "greeting"), ("moin KEKW", "greeting"), ("@Name", "greeting"),
    ("bless", "bless"), ("bless you", "bless"), ("Gesundheit!", "bless"),
    ("we can hear you now", "tech"), ("you're muted", "tech"), ("stream is lagging", "tech"),
    ("ich hör dich nicht", None), ("ich höre dich nicht", "tech"),
    ("@x Thanks for the gift sub!", "alert_thanks"), ("W raid", "alert_thanks"),
    ("danke für das abo <3", "alert_thanks"), ("welcome raiders", "alert_thanks"),
    ("viewer followed kanal on April 3, 2024", "bot_reply"),
    ("yo what was that KEKW", None), ("LMAO", None), ("no way", None),
    ("what game is this", None), ("hey that was insane", None),
])
def test_noise_kind(text, kind):
    assert noise_kind(text) == kind


@pytest.mark.parametrize(("text", "kind"), [
    ("clip it", "call"), ("CLIP THAT", "call"), ("!clip guter moment", "call"),
    ("someone clip this", "call"), ("clip", "call"), ("clipped", "call"),
    ("Clip Created: https://www.twitch.tv/testkanal/clip/AbcDef-123", "link"),
    ("https://clips.twitch.tv/AbcDef", "link"),
    ("https://www.twitch.tv/anderer/clip/AbcDef", None),  # fremder Kanal
    ("i like this video clip", None), ("eclipse", None),
])
def test_clip_signal(text, kind):
    assert clip_signal(text, "testkanal") == kind


def test_channel_emotes_elongation_and_intensity():
    assert classify_with_channel_emotes("loupatHAHAHA") == {"funny"}
    assert classify_with_channel_emotes("ceezLUL") == {"funny"}
    assert classify_with_channel_emotes("kanalPog") == {"hype"}
    assert classify_with_channel_emotes("p90grrGasm") == frozenset()
    assert classify_with_channel_emotes("LMFAOOOO") == {"funny"}
    assert classify_with_channel_emotes("wtfff") == {"shock"}
    assert classify_with_channel_emotes("noooo") == frozenset()
    assert reaction_intensity("LMFAOOOO") > reaction_intensity("lmfao")
    assert reaction_intensity("LUL LUL LUL") > reaction_intensity("LUL")
    assert reaction_intensity("hahahahaha") > reaction_intensity("haha")
    assert 0 <= reaction_intensity("WHAT?!?!") <= 1 and reaction_intensity("") == 0


# ---------- Kleiner Chat: Inhalt statt Menge ----------
def small_chat(seed=1, duration=3 * 3600, extra=()):
    """Etwa 2 Chatter pro Minute mit normalem Geplauder, dazu gezielte Ereignisse."""
    rng = random.Random(seed)
    users = [f"u{index:02}" for index in range(25)]
    chatter = ["what rank are you", "nice", "true", "ok", "lets see", "hmm", "LUL",
               "how long are you streaming today", "lol", "gg", "what game is this", "ja"]
    messages = []
    t = 0.0
    while t < duration:
        t += rng.expovariate(1 / 25)
        messages.append(ChatMessage(ts=START + t, user=rng.choice(users),
                                    text=rng.choice(chatter)))
    for offset, user, text, kind in extra:
        messages.append(ChatMessage(ts=START + offset, user=user, text=text, kind=kind))
    messages.sort(key=lambda m: m.ts)
    return ChatLog(header=ChatLogHeader(channel="testkanal", started_at=START),
                   messages=messages)


FALSE_ALARMS = [
    # Stream-Start: Begrüßungen und Technik
    *[(30 + i * 4, f"g{i}", text, "message") for i, text in
      enumerate(["hi", "hey", "yoooo", "hello", "we can hear you now", "LETS GOOO", "Pog"])],
    # mitten im Stream: Ton-Problem und Niesen
    *[(1800 + i * 3, f"t{i}", text, "message") for i, text in
      enumerate(["we can hear you now", "you're muted", "no sound", "can't hear you"])],
    *[(2400 + i * 2, f"b{i}", "bless", "message") for i in range(5)],
    # Geschenk-Abos mit Dank und Emote-Spam
    (4000, "giver", "", "gift"),
    *[(4005 + i * 2, f"s{i}", text, "message") for i, text in
      enumerate(["Thanks for the gift sub!", "W gifter", "Pog Pog Pog", "PogChamp", "LETS GOOO"])],
    # Befehle und Bot-Antworten
    *[(5000 + i, f"c{i}", "!rank", "message") for i in range(6)],
]
REAL = [
    (6000, "r1", "LMFAOOOO", "message"), (6002, "r2", "LUL LUL LUL", "message"),
    (6005, "r3", "kanalHAHAHA", "message"),
    (8000, "r4", "clip it", "message"), (8001, "r5", "NO WAY", "message"),
]


def test_small_chat_finds_real_reactions_and_ignores_false_alarms():
    log = small_chat(extra=FALSE_ALARMS + REAL)
    moments, stats = analyze_chat(log, HuntSettings(), START)
    assert stats.level == "low"
    assert stats.noise["greeting"] >= 4 and stats.noise["tech"] >= 4
    assert stats.noise["bless"] == 5 and stats.noise["alert_thanks"] >= 1
    candidates = build_candidates(moments, stats, [], 3 * 3600, HuntSettings())
    top = candidates[:3]
    anchors = [c.anchor_seconds for c in top]
    assert any(abs(a - 7994) <= 10 for a in anchors[:2])  # „clip it“ steht ganz oben
    assert any(abs(a - 5992) <= 10 for a in anchors[:2])  # heftiges Lachen
    for candidate in candidates:
        assert not 0 <= candidate.anchor_seconds <= 300  # Stream-Start
        assert not 1780 <= candidate.anchor_seconds <= 1830  # „we can hear you now“
        assert not 2380 <= candidate.anchor_seconds <= 2430  # bless
    gift = [c for c in candidates if 3980 <= c.anchor_seconds <= 4040]
    real_score = min(c.score for c in top[:2])
    assert all(c.score < 0.5 * real_score and c.chat.alert_nearby == "gift" for c in gift)


def test_clip_link_creates_moment_before_the_link():
    extra = [(5000, "x1", "https://www.twitch.tv/testkanal/clip/Name-abc", "message")]
    moments, _ = analyze_chat(small_chat(extra=extra), HuntSettings(), START)
    clip = [m for m in moments if m.clip_links]
    assert len(clip) == 1 and 5000 - 60 <= clip[0].event_seconds <= 5000 - 30
    off, _ = analyze_chat(small_chat(extra=extra), HuntSettings(chat_clip_signals=False),
                          START)
    assert not any(m.clip_links for m in off)


def test_constant_laughter_chat_does_not_flag_everything():
    # Ein Chat, in dem ständig „LUL“ fällt: Nur das deutlich Stärkere zählt.
    rng = random.Random(3)
    extra = [(t, f"l{rng.randrange(20)}", "LUL", "message") for t in range(400, 10000, 40)]
    log = small_chat(extra=extra + REAL)
    moments, _ = analyze_chat(log, HuntSettings(), START)
    best = sorted(moments, key=lambda m: -m.content_score)[:2]
    assert {round(m.onset_seconds / 1000) for m in best} == {6, 8}


def test_short_recordings_keep_the_start():
    extra = [(60, "r1", "LMFAOOOO", "message"), (62, "r2", "LUL LUL LUL", "message")]
    moments, _ = analyze_chat(small_chat(duration=900, extra=extra), HuntSettings(), START)
    assert any(abs(m.onset_seconds - 60) <= 3 for m in moments)


# ---------- Bewertung: keine Gleichstände, Audio verdrängt Chat nicht pauschal ----------
LOW = ChatStats(level="low", messages_used=600, messages_ignored=10,
                median_chatters_per_minute=2)


def test_loud_spikes_have_no_ties_and_are_not_sorted_by_time():
    # Früher: ab 24 dB Anstieg alle gleich (60 Punkte) → Reihenfolge nach Uhrzeit.
    spikes = [AudioSpike(peak_seconds=100 + i * 300, onset_seconds=99 + i * 300,
                         rise_db=rise, level_db=-10) for i, rise in
              enumerate([25, 31, 27, 40, 26, 35, 29, 24.5])]
    result = build_candidates([], LOW, spikes, 3 * 3600, HuntSettings())
    rises = [c.audio.rise_db for c in result]
    assert rises == sorted(rises, reverse=True)
    raw = [c.score for c in result]
    assert raw == sorted(raw, reverse=True) and raw[0] > raw[-1]


def test_audio_only_does_not_push_out_clear_chat_reactions():
    moments = [ChatMoment(event_seconds=1000 + i * 600, onset_seconds=1008 + i * 600,
                          peak_seconds=1018 + i * 600, z_score=2, chatters=3,
                          baseline_chatters=1, reaction_share=1, detector="content",
                          content_score=3.0, dominant_category="funny") for i in range(5)]
    spikes = [AudioSpike(peak_seconds=200 + i * 97, onset_seconds=199 + i * 97,
                         rise_db=30 + (i % 7), level_db=-8) for i in range(60)]
    result = build_candidates(moments, LOW, spikes, 3 * 3600, HuntSettings())
    assert all("chat" in c.signals for c in result[:5])
    assert sum(c.signals == ["audio"] for c in result) == len(result) - 5


def test_clip_signal_and_alert_change_the_score():
    def chat(**kw):
        return ChatMoment(event_seconds=1000, onset_seconds=1008, peak_seconds=1018,
                          z_score=2, chatters=3, baseline_chatters=1, reaction_share=1,
                          detector="content", content_score=2.0, **kw)

    plain = build_candidates([chat()], LOW, [], 3600, HuntSettings())[0]
    called = build_candidates([chat(clip_calls=1)], LOW, [], 3600, HuntSettings())[0]
    alert = build_candidates([chat(alert_nearby="sub")], LOW, [], 3600, HuntSettings())[0]
    assert called.score > plain.score > alert.score
    assert any("Clip-Signal" in reason for reason in called.reasons)


def test_per_vod_threshold_limits_spikes_in_noisy_shooters():
    # Ein „Shooter“: alle 30 s ein Knall mit 12–20 dB Anstieg, 2 Stunden lang.
    rng = random.Random(4)
    events = [(t, 0.5, -30 + 12 + rng.uniform(0, 8)) for t in range(60, 7200, 30)]
    data = levels(7200, events=events)
    settings = HuntSettings()
    spikes = detect_spikes(data, settings)
    assert len(spikes) <= 2 * settings.audio_max_spikes_per_hour
    many = detect_spikes(data, HuntSettings(audio_max_spikes_per_hour=120))
    assert len(many) > len(spikes)
    # die behaltenen sind die stärksten
    assert min(s.rise_db for s in spikes) >= sorted(s.rise_db for s in many)[-len(spikes)]


# ---------- Messung mit Zuschauer-Clips ----------
def candidate(rank, anchor):
    return ClipCandidate(rank=rank, start_seconds=max(0, anchor - 20), end_seconds=anchor + 10,
                         anchor_seconds=anchor, score=50, confidence="medium",
                         category="funny", signals=["chat"], reasons=["x"])


def test_time_hits_and_random_expectation():
    clips = [ViewerClip(id="a", vod_offset=1000, duration=30),
             ViewerClip(id="b", vod_offset=1010, duration=20),  # derselbe Moment
             ViewerClip(id="c", vod_offset=5000, duration=20)]
    candidates = [candidate(1, 1045), candidate(2, 3000), candidate(3, 4975),
                  candidate(4, 4960)]
    report = evaluate_time_hits(candidates, clips, 10_000, tops=(2, 4))
    assert report.community_moments == 2 and report.viewer_clips == 3
    two, four = report.tops
    assert (two.hits, two.covered_moments, two.precision) == (1, 1, 0.5)
    assert (four.hits, four.covered_moments, four.coverage) == (2, 2, 1.0)
    # Zufall: Zonen 970–1060 (90 s) und 4970–5050 (80 s) von 10 000 s
    assert four.random_precision == pytest.approx(0.017, abs=0.001)
    expected = (1 - (1 - 0.009) ** 4 + 1 - (1 - 0.008) ** 4) / 2
    assert four.random_coverage == pytest.approx(expected, abs=0.001)
    empty = evaluate_time_hits(candidates, [], 10_000)
    assert empty.tops[0].precision is None and "keine Messung" in empty.note


class FakeHelix:
    """Nachgebaute Twitch-API: VOD, Clips (seitenweise) und Token."""

    def __init__(self):
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request.full_url)
        url = request.full_url
        if "oauth2/token" in url:
            body = {"access_token": "tok"}
        elif "/videos" in url:
            body = {"data": [{"id": "1234567890", "user_id": "1000", "user_login": "testkanal",
                              "title": "Test", "created_at": "2026-12-06T18:00:00Z",
                              "duration": "1h0m0s", "url": ""}]}
        elif "after=" not in url:
            body = {"data": [{"id": "c1", "video_id": "1234567890", "vod_offset": 2985,
                              "duration": 20, "view_count": 4, "title": "lachen"},
                             {"id": "x", "video_id": "999", "vod_offset": 10, "duration": 30}],
                    "pagination": {"cursor": "weiter"}}
        else:
            body = {"data": [{"id": "c2", "video_id": "1234567890", "vod_offset": 900,
                              "duration": 25, "view_count": 1, "title": "abo"}],
                    "pagination": {}}
        return FakeResponse(json.dumps(body).encode())


def test_evaluate_command_with_fake_twitch_api(tmp_path, monkeypatch, capsys):
    fake = FakeHelix()
    monkeypatch.setattr(HelixClient, "from_env",
                        classmethod(lambda cls: cls("cid", "geheim", opener=fake)))
    out = tmp_path / "messung.json"
    assert cli.main(["evaluate", "--twitch-video", "1234567890", "--chat", str(EXAMPLE),
                     "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Top 10" in printed and "Top 15" in printed and "Zufall" in printed
    assert "geheim" not in printed
    payload = json.loads(out.read_text(encoding="utf-8"))
    hits = payload["time_hits"]
    assert hits["viewer_clips"] == 2 and hits["community_moments"] == 2
    assert hits["duration_seconds"] == 3600
    top10 = hits["tops"][0]
    assert top10["top_n"] == 10 and top10["covered_moments"] >= 1  # „clip it“/Lachen um 3000
    assert any("broadcaster_id=1000" in url for url in fake.requests)
    # ehrlicher Vergleich ohne Clip-Signale
    assert cli.main(["evaluate", "--twitch-video", "1234567890", "--chat", str(EXAMPLE),
                     "--without-clip-signals"]) == 0


def test_evaluate_with_saved_files_and_bad_arguments(tmp_path, capsys):
    result = hunt(chat_log=read_twitchdownloader(EXAMPLE))
    saved = tmp_path / "ergebnis.json"
    saved.write_text(json.dumps({"result": json.loads(result.model_dump_json())}),
                     encoding="utf-8")
    clips = tmp_path / "clips.json"
    clips.write_text(json.dumps([{"id": "c1", "vod_offset": 2985, "duration": 20}]),
                     encoding="utf-8")
    assert cli.main(["evaluate", "--result", str(saved), "--viewer-clips", str(clips)]) == 0
    assert "1 / 1" in capsys.readouterr().out
    assert cli.main(["evaluate", "--viewer-clips", str(clips)]) == 2
    assert cli.main(["evaluate", "--result", str(saved)]) == 2
    assert cli.main(["evaluate", "--result", str(saved), "--chat", str(EXAMPLE),
                     "--viewer-clips", str(clips)]) == 2
    assert cli.main(["evaluate", "--result", str(saved), "--viewer-clips", str(clips),
                     "--top", "0"]) == 2
    assert "Traceback" not in capsys.readouterr().err
