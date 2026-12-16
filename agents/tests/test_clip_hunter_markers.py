"""Strategie „Hybrid“: Markierungen als Hauptsignal (nur nachgebaute Daten und API)."""
import io
import json
import os
import stat
from urllib.error import HTTPError

import pytest
from chat_fixtures import START
from test_clip_hunter_fusion import FakeResponse

from streaming_agents.clip_hunter import cli
from streaming_agents.clip_hunter import hunter as hunter_module
from streaming_agents.clip_hunter.audio_signal import MediaInfo
from streaming_agents.clip_hunter.export import clip_bounds, clip_filename
from streaming_agents.clip_hunter.hunter import hunt
from streaming_agents.clip_hunter.hybrid import combine
from streaming_agents.clip_hunter.markers import (
    Mark,
    chat_marks,
    format_clip_length,
    group_marks,
    mark_window,
    marks_from_stream_markers,
    marks_from_viewer_clips,
    snap_to_pauses,
    website_clip_seconds,
)
from streaming_agents.clip_hunter.models import (
    AiReview,
    ChatLog,
    ChatLogHeader,
    ChatMessage,
    ClipCandidate,
    HuntResult,
    HuntSettings,
)
from streaming_agents.clip_hunter.report import render_report
from streaming_agents.clip_hunter.twitch_api import HelixClient, TwitchApiError, ViewerClip
from streaming_agents.clip_hunter.twitch_auth import (
    DEVICE_GRANT,
    DeviceCode,
    TwitchLoginRequired,
    TwitchUserAuth,
    UserToken,
    read_login,
    save_login,
    saved_token,
)

SETTINGS = HuntSettings()


@pytest.fixture(autouse=True)
def _isolated_login(tmp_path, monkeypatch):
    """Nie die echte Anmeldung des Rechners lesen oder schreiben."""
    monkeypatch.setenv("SGE_TWITCH_LOGIN_FILE", str(tmp_path / "login" / "twitch-login.json"))
    monkeypatch.setenv("SGE_TWITCH_DEVICE_CLIENT_ID", "oeffentlich")


def _msg(second, user, text, **flags):
    return ChatMessage(ts=START + second, user=user, text=text, **flags)


def _log(messages, channel="testkanal"):
    return ChatLog(header=ChatLogHeader(channel=channel, started_at=START,
                                        source="twitchdownloader"), messages=messages)


# ---------- Markier-Befehle im Chat ----------
def test_chat_marks_roles_commands_calls_and_links():
    log = _log([
        _msg(100, "s", "!mark", broadcaster=True),
        _msg(200, "m", "!highlight bester Moment", mod=True),
        _msg(300, "v1", "!clip"),
        _msg(400, "v2", "clip it"),
        _msg(500, "bot", "!mark", bot=True),
        _msg(600, "v3", "https://www.twitch.tv/testkanal/clip/AbcDef-123"),
        _msg(700, "bot", "Clip created: https://www.twitch.tv/testkanal/clip/Xyz", bot=True),
        _msg(800, "v4", "https://www.twitch.tv/anderer/clip/Fremd"),
        _msg(900, "v5", "!marker"),
        _msg(950, "v6", "!discord"),
    ])
    marks = chat_marks(log, SETTINGS, START)
    found = [(m.at_seconds, m.kind, m.role) for m in marks]
    assert (100, "command", "streamer") in found
    assert (200, "command", "mod") in found
    assert (300, "clip_command", "viewer") in found
    assert (400, "call", "viewer") in found
    assert (900, "command", "viewer") in found
    # Bots zählen nicht als Markierung, ihre Clip-Links schon (gerade erstellt: 5 s davor).
    assert not any(m.role == "bot" and m.kind != "link" for m in marks)
    assert (695, "link", "bot") in found
    # Link eines Zuschauers: einige Zeit nach dem Erstellen gepostet.
    assert any(m.kind == "link" and m.role == "viewer" and m.at_seconds < 600 for m in marks)
    # Clip-Links fremder Kanäle und andere Befehle zählen nicht.
    assert len(marks) == 7


def test_chat_marks_without_clip_signals_keeps_only_mark_commands():
    log = _log([_msg(100, "s", "!mark", broadcaster=True), _msg(300, "v1", "!clip"),
                _msg(400, "v2", "clip that"),
                _msg(600, "v3", "https://www.twitch.tv/testkanal/clip/AbcDef-123")])
    settings = HuntSettings(chat_clip_signals=False)
    assert [m.kind for m in chat_marks(log, settings, START)] == ["command"]


# ---------- Schnittfenster ----------
def test_mark_window_default_custom_and_viewer_clip():
    mark = Mark(source="streamer_marker", kind="marker", at_seconds=1000)
    assert mark_window(mark, SETTINGS) == (955, 1010)
    custom = HuntSettings(mark_before_seconds=30, mark_after_seconds=5)
    assert mark_window(mark, custom) == (970, 1005)
    clip = marks_from_viewer_clips([ViewerClip(vod_offset=500, duration=28, view_count=3)])[0]
    assert mark_window(clip, SETTINGS) == (500, 528)
    early = Mark(source="streamer_marker", kind="marker", at_seconds=10)
    assert mark_window(early, SETTINGS)[0] == 0


def test_stream_markers_are_parsed_and_invalid_entries_skipped():
    marks = marks_from_stream_markers([
        {"position_seconds": 244, "description": "Ace"},
        {"position_seconds": None}, {"description": "ohne Zeit"},
        {"position_seconds": "-3"}, {"position_seconds": "61", "description": None},
    ])
    assert [(m.at_seconds, m.description) for m in marks] == [(244, "Ace"), (61, "")]
    assert all(m.source == "streamer_marker" and m.role == "streamer" for m in marks)


def test_website_markers_with_description_sge_count_like_any_stream_marker():
    """„SGE“ ohne Zahl (ältere Marker von marker.html) – keine Sonderbehandlung."""
    sge, plain = marks_from_stream_markers([
        {"position_seconds": 3723, "description": "SGE"},
        {"position_seconds": 3723, "description": ""},
    ])
    assert sge.description == "SGE" and sge.clip_seconds is None
    assert (sge.source, sge.kind, sge.role) == (plain.source, plain.kind, plain.role)
    assert mark_window(sge, SETTINGS) == mark_window(plain, SETTINGS)
    (moment,) = group_marks([sge], SETTINGS)
    assert moment.source == "streamer_marker" and moment.evidence[0].description == "SGE"
    assert moment.evidence[0].clip_seconds is None


# ---------- Clip-Länge von der Website („SGE <Sekunden>“) ----------
@pytest.mark.parametrize("description, seconds", [
    ("SGE 30", 30), ("SGE 60", 60), ("SGE 90", 90), ("SGE 120", 120), ("SGE 300", 300),
    (" SGE 90 ", 90),
    ("SGE", None), ("", None), (None, None), ("SGE 45", None), ("SGE 0", None),
    ("SGE 600", None), ("SGE 3000", None), ("SGE -60", None), ("SGE 90s", None),
    ("sge 90", None), ("SGE  90", None), ("SGE90", None), ("Clutch SGE 90", None),
    ("SGE 090", None), ("SGE 1e2", None), ("SGE ９０", None),
])
def test_website_clip_seconds_only_for_allowed_values(description, seconds):
    assert website_clip_seconds(description) == seconds


def test_stream_marker_with_chosen_length_cuts_that_far_back():
    settings = HuntSettings()
    (mark,) = marks_from_stream_markers([{"position_seconds": 3723, "description": "SGE 90"}])
    assert mark.clip_seconds == 90
    assert mark_window(mark, settings) == (3723 - 90, 3723 + settings.mark_after_seconds)
    (moment,) = group_marks([mark], settings, duration=7200)
    assert (moment.start, moment.end) == (3633, 3733)
    assert moment.evidence[0].clip_seconds == 90 and moment.evidence[0].description == "SGE 90"
    # mark_after gilt auch für gewählte Längen
    after = HuntSettings(mark_after_seconds=4)
    (moment,) = group_marks([mark], after)
    assert (moment.start, moment.end) == (3633, 3727)


@pytest.mark.parametrize("seconds", [30, 60, 90, 120, 300])
def test_every_website_length_is_kept_in_full(seconds):
    (mark,) = marks_from_stream_markers([{"position_seconds": 5000,
                                          "description": f"SGE {seconds}"}])
    (moment,) = group_marks([mark], SETTINGS, duration=9000)
    assert moment.end - moment.start == seconds + SETTINGS.mark_after_seconds


def test_chosen_length_respects_start_and_end_of_the_vod():
    early, late = marks_from_stream_markers([
        {"position_seconds": 100, "description": "SGE 300"},
        {"position_seconds": 3595, "description": "SGE 60"},
    ])
    assert mark_window(early, SETTINGS) == (0.0, 110)
    groups = {round(group.anchor): group for group in group_marks([early, late], SETTINGS,
                                                                    duration=3600)}
    assert (groups[100].start, groups[100].end) == (0.0, 110)
    assert (groups[3595].start, groups[3595].end) == (3535, 3600)


def test_invalid_length_and_foreign_markers_keep_the_default_window():
    settings = HuntSettings()
    marks = marks_from_stream_markers([
        {"position_seconds": 1000, "description": "SGE 45"},
        {"position_seconds": 2000, "description": "Clutch"},
        {"position_seconds": 3000, "description": "SGE"},
    ])
    for mark in marks:
        assert mark.clip_seconds is None
        assert mark_window(mark, settings) == (mark.at_seconds - 45, mark.at_seconds + 10)


def test_long_chosen_clip_is_not_cut_to_mark_max_seconds_when_merging():
    """Früher kappte mark_max_seconds (90 s) jeden Markierungs-Clip – auch einen gewählten
    5-Minuten-Clip. Jetzt gilt die gewählte Länge plus Nachlauf."""
    settings = HuntSettings()
    assert settings.mark_max_seconds == 90
    sge, again = marks_from_stream_markers([
        {"position_seconds": 2000, "description": "SGE 300"},
        {"position_seconds": 2010, "description": "SGE 300"},
    ])
    chat = Mark(source="chat_command", kind="command", at_seconds=2005, role="viewer", user="a")
    (moment,) = group_marks([sge, again, chat], settings, duration=7200)
    assert moment.source == "streamer_marker"
    # Ende 10 s nach dem letzten Druck, Länge höchstens 300 s + Nachlauf
    assert (moment.start, moment.end) == (1710, 2020)


def test_merged_presses_never_exceed_300_seconds_plus_mark_after():
    settings = HuntSettings()
    presses = marks_from_stream_markers([
        {"position_seconds": 2000 + 15 * step, "description": "SGE 300"} for step in range(6)])
    (moment,) = group_marks(presses, settings, duration=7200)
    assert moment.end == 2075 + settings.mark_after_seconds
    assert moment.end - moment.start == 300 + settings.mark_after_seconds


def test_short_chosen_clip_is_not_widened_by_other_sources():
    settings = HuntSettings()
    (sge,) = marks_from_stream_markers([{"position_seconds": 2000, "description": "SGE 30"}])
    clip = Mark(source="viewer_clip", kind="clip", at_seconds=2000, start_seconds=1950,
                end_seconds=2000, role="viewer")
    (moment,) = group_marks([sge, clip], settings)
    assert (moment.start, moment.end) == (1970, 2010)


def test_long_chosen_clip_does_not_swallow_other_moments():
    """Zum Erkennen desselben Moments zählt das Standardfenster – ein 5-Minuten-Clip fasst
    nicht alle Markierungen der letzten 5 Minuten zusammen."""
    (sge,) = marks_from_stream_markers([{"position_seconds": 2000, "description": "SGE 300"}])
    other = Mark(source="chat_command", kind="command", at_seconds=1800, role="mod", user="m")
    groups = group_marks([sge, other], SETTINGS)
    assert sorted(group.source for group in groups) == ["chat_command", "streamer_marker"]


def test_reasons_and_report_show_the_chosen_length():
    (sge,) = marks_from_stream_markers([{"position_seconds": 2000, "description": "SGE 90"}])
    groups = group_marks([sge], SETTINGS, duration=7200)
    for language, length, cut in (("de", "Clip-Länge auf der Website gewählt: 1:30 min",
                                   "gewählte Clip-Länge (1:30 min) vor bis 10 s nach"),
                                  ("en", "clip length chosen on the website: 1:30 min",
                                   "chosen clip length (1:30 min) before to 10 s after")):
        settings = HuntSettings(language=language)
        (candidate,) = combine([], groups, settings)
        text = " ".join(candidate.reasons)
        assert length in text and cut in text
        assert (candidate.start_seconds, candidate.end_seconds) == (1910, 2010)
        result = HuntResult(language=language, mode="chat", candidates=[candidate],
                            limitations=[])
        html = render_report(result)
        assert ("Länge: 1:40 min (gewählt: 1:30 min)" if language == "de"
                else "Length: 1:40 min (chosen: 1:30 min)") in html


def test_chosen_length_wins_over_the_ai_cut():
    (sge,) = marks_from_stream_markers([{"position_seconds": 2000, "description": "SGE 300"}])
    (candidate,) = combine([], group_marks([sge], SETTINGS, duration=7200), SETTINGS)
    review = AiReview(clipworthy=True, confidence=0.9, start_seconds=1950, end_seconds=2000,
                      title="t", hook="", caption="", hashtags=[], reason="r", model="m",
                      transcript_used=False)
    with_ai = candidate.model_copy(update={"ai": review})
    assert clip_bounds(with_ai) == (1700, 2010)
    plain = candidate.model_copy(update={"marks": [], "ai": review})
    assert clip_bounds(plain) == (1950, 2000)


@pytest.mark.parametrize("seconds, text", [(30, "30 s"), (60, "1 min"), (90, "1:30 min"),
                                           (120, "2 min"), (300, "5 min"), (100, "1:40 min")])
def test_format_clip_length(seconds, text):
    assert format_clip_length(seconds) == text


# ---------- Zusammenfassen und Rangfolge ----------
def _mark(source, at, **extra):
    extra.setdefault("kind", {"streamer_marker": "marker", "viewer_clip": "clip"}.get(
        source, "command"))
    return Mark(source=source, at_seconds=at, **extra)


def test_nearby_marks_are_merged_and_far_ones_not():
    marks = [_mark("chat_command", 1000, role="viewer", user="a"),
             _mark("chat_command", 1012, role="viewer", user="b"),
             _mark("chat_command", 2000, role="viewer", user="c")]
    groups = group_marks(marks, SETTINGS)
    assert len(groups) == 2
    merged = next(g for g in groups if len(g.marks) == 2)
    assert merged.evidence[0].people == 2
    # Zwei verschiedene Zuschauer zählen mehr als einer.
    single = next(g for g in groups if len(g.marks) == 1)
    assert merged.score > single.score


def test_ranking_streamer_marker_over_viewer_clip_over_chat():
    marks = [_mark("chat_command", 3000, role="streamer", user="s"),
             Mark(source="viewer_clip", kind="clip", at_seconds=2030, start_seconds=2000,
                  end_seconds=2030, views=500),
             _mark("streamer_marker", 1000)]
    groups = group_marks(marks, SETTINGS)
    assert [g.source for g in groups] == ["streamer_marker", "viewer_clip", "chat_command"]
    assert groups[0].score >= 0.9 > groups[1].score >= 0.8 > groups[2].score


def test_merged_moment_takes_best_source_and_union_window():
    marks = [_mark("streamer_marker", 1000),
             Mark(source="viewer_clip", kind="clip", at_seconds=990, start_seconds=960,
                  end_seconds=990),
             _mark("chat_command", 995, role="viewer", user="a", kind="call")]
    groups = group_marks(marks, SETTINGS)
    assert len(groups) == 1
    group = groups[0]
    assert group.source == "streamer_marker"
    assert (group.start, group.end) == (950, 1010)  # andere Quellen erweitern bis 90 s
    assert [e.source for e in group.evidence] == ["streamer_marker", "viewer_clip",
                                                   "chat_command"]
    alone = group_marks([_mark("streamer_marker", 1000)], SETTINGS)[0]
    assert group.score > alone.score  # Bestätigung durch weitere Quellen


def test_group_window_respects_max_length_and_duration():
    settings = HuntSettings(mark_max_seconds=60)
    marks = [Mark(source="viewer_clip", kind="clip", at_seconds=1060, start_seconds=1000,
                  end_seconds=1060),
             Mark(source="viewer_clip", kind="clip", at_seconds=1075, start_seconds=1045,
                  end_seconds=1075)]
    group = group_marks(marks, settings)[0]
    assert group.end - group.start <= 60
    end_group = group_marks([_mark("streamer_marker", 3595)], SETTINGS, duration=3600)[0]
    assert end_group.end == 3600 and end_group.start == 3550


def test_snap_to_pauses_moves_to_quiet_frames_within_radius():
    levels = [(t / 2, -20.0) for t in range(400)]
    levels[2 * 98] = (98.0, -60.0)   # Pause kurz vor dem Start
    levels[2 * 152] = (152.0, -55.0)  # Pause kurz nach dem Ende
    levels[2 * 120] = (120.0, -70.0)  # zu weit weg
    assert snap_to_pauses(100, 150, levels, 3) == (98.0, 152.0)
    assert snap_to_pauses(100, 150, levels, 0) == (100, 150)
    assert snap_to_pauses(100, 150, [], 3) == (100, 150)


# ---------- Kombination mit Chat/Lautstärke ----------
def _auto(rank, anchor, score, origin="chat"):
    return ClipCandidate(rank=rank, start_seconds=anchor - 20, end_seconds=anchor + 10,
                         anchor_seconds=anchor, score=score, confidence="high",
                         category="funny", signals=[origin], origin=origin,
                         reasons=[f"auto {anchor}"])


def test_combine_puts_marks_first_absorbs_support_and_weakens_auto():
    groups = group_marks([_mark("chat_command", 1000, role="viewer", user="a", kind="call"),
                          _mark("streamer_marker", 2000)], SETTINGS)
    auto = [_auto(1, 1990, 90), _auto(2, 500, 80, "audio"), _auto(3, 700, 70)]
    combined = combine(auto, groups, SETTINGS, twitch_video_id="1234567890")
    assert [c.origin for c in combined] == ["streamer_marker", "chat_command", "chat", "audio"]
    assert [c.rank for c in combined] == [1, 2, 3, 4]
    first = combined[0]
    assert "chat" in first.signals and "mark" in first.signals  # Chat stützt den Marker
    assert first.category == "funny" and "auto 1990" in first.reasons
    assert first.vod_link and "1234567890" in first.vod_link
    assert combined[2].score == 35 and combined[2].confidence == "medium"
    assert combined[3].score == 40
    assert combine(auto, [], SETTINGS) == auto  # ohne Markierungen unverändert


def test_hunt_with_only_marks_and_skipped_sources():
    result = hunt(marks=[_mark("streamer_marker", 600, description="Clutch")],
                  skipped_sources=["Zuschauer-Clips (Test)"])
    assert result.marks.counts == {"streamer_marker": 1}
    assert result.marks.skipped == ["Zuschauer-Clips (Test)"]
    candidate = result.candidates[0]
    assert candidate.origin == "streamer_marker" and candidate.confidence == "high"
    assert any("Clutch" in reason for reason in candidate.reasons)
    assert any("45 s vor" in reason for reason in candidate.reasons)
    english = hunt(marks=[_mark("streamer_marker", 600)], settings=HuntSettings(language="en"))
    assert english.candidates[0].reasons[0].startswith("Marked by you")


def test_hunt_without_marks_setting_ignores_chat_commands():
    log = _log([_msg(100 + i, f"u{i}", "hallo") for i in range(30)]
               + [_msg(1000, "s", "!mark", broadcaster=True)])
    assert hunt(chat_log=log).marks.counts == {"chat_command": 1}
    plain = hunt(chat_log=log, settings=HuntSettings(marks=False))
    assert plain.marks is None
    assert all(c.origin in {"chat", "audio"} for c in plain.candidates)


def test_no_marks_found_adds_tip():
    log = _log([_msg(100 + i, f"u{i}", "hallo") for i in range(30)])
    assert any("Stream-Marker setzen" in text for text in hunt(chat_log=log).limitations)


def test_marked_clip_filenames_carry_origin():
    candidate = ClipCandidate(rank=3, start_seconds=955, end_seconds=1010, anchor_seconds=1000,
                              score=95, confidence="high", category="reaction",
                              signals=["mark"], origin="streamer_marker", reasons=["x"])
    assert clip_filename(candidate, vertical=True) == "clip_03_marker_0h15m55s_9x16.mp4"


# ---------- Device Code Flow (ohne echte Anmeldung) ----------
class FakeId:
    """Nachgebaute id.twitch.tv und Helix-Marker-API."""

    def __init__(self, token_replies=None, marker_pages=None, marker_status=200):
        self.calls = []
        self.token_replies = list(token_replies or [])
        self.marker_pages = list(marker_pages or [])
        self.marker_status = marker_status
        self.revoked = []

    def _error(self, url, status, body):
        return HTTPError(url, status, "err", {}, io.BytesIO(json.dumps(body).encode()))

    def __call__(self, request, timeout):
        url = request.full_url
        body = request.data.decode() if request.data else ""
        self.calls.append((url, body, dict(request.header_items())))
        if url.endswith("/oauth2/device"):
            return FakeResponse(json.dumps({
                "device_code": "geraet", "user_code": "ABCD-EFGH",
                "verification_uri": "https://www.twitch.tv/activate?device-code=ABCD-EFGH",
                "expires_in": 1800, "interval": 5}).encode())
        if url.endswith("/oauth2/token"):
            status, reply = self.token_replies.pop(0)
            if status != 200:
                raise self._error(url, status, reply)
            return FakeResponse(json.dumps(reply).encode())
        if url.endswith("/oauth2/validate"):
            if "OAuth gut" not in str(request.header_items()) and "OAuth neu" not in str(
                    request.header_items()):
                raise self._error(url, 401, {"status": 401, "message": "invalid access token"})
            return FakeResponse(json.dumps({"client_id": "oeffentlich", "login": "testkanal",
                                            "user_id": "1000",
                                            "scopes": ["user:read:broadcast"],
                                            "expires_in": 14000}).encode())
        if url.endswith("/oauth2/revoke"):
            self.revoked.append(body)
            return FakeResponse(b"")
        if "/streams/markers" in url:
            if self.marker_status != 200:
                raise self._error(url, self.marker_status, {"message": "nope"})
            return FakeResponse(json.dumps(self.marker_pages.pop(0)).encode())
        raise AssertionError(f"unerwartete Anfrage {url}")


GOOD_TOKEN = {"access_token": "gut", "refresh_token": "erneuern1", "expires_in": 14400,
              "scope": ["user:read:broadcast"], "token_type": "bearer"}


def _auth(fake, clock_start=0.0):
    now = [clock_start]
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    return TwitchUserAuth("oeffentlich", opener=fake, sleep=sleep, clock=lambda: now[0]), sleeps


def test_device_flow_waits_until_confirmed_and_never_sends_a_secret():
    fake = FakeId(token_replies=[
        (400, {"status": 400, "message": "authorization_pending"}),
        (400, {"status": 400, "message": "slow_down"}),
        (200, GOOD_TOKEN)])
    auth, sleeps = _auth(fake)
    code = auth.start()
    assert code.user_code == "ABCD-EFGH" and code.interval == 5
    token = auth.validate(auth.wait_for_token(code))
    assert token.login == "testkanal" and token.user_id == "1000"
    assert sleeps == [5, 5, 10]  # „slow_down“ verlängert den Abstand
    device_body = fake.calls[0][1]
    assert "client_id=oeffentlich" in device_body and "scopes=user%3Aread%3Abroadcast" in device_body
    token_bodies = [body for url, body, _ in fake.calls if url.endswith("/oauth2/token")]
    assert all("grant_type=" + DEVICE_GRANT.replace(":", "%3A") in body for body in token_bodies)
    assert not any("client_secret" in body for _, body, _ in fake.calls)
    assert "gut" not in repr(token) and "erneuern1" not in repr(token)


@pytest.mark.parametrize("message, text", [
    ("invalid device code", "abgelaufen"),
    ("authorization_denied", "abgelehnt"),
    ("something else", "fehlgeschlagen"),
])
def test_device_flow_errors(message, text):
    fake = FakeId(token_replies=[(400, {"status": 400, "message": message})])
    auth, _ = _auth(fake)
    with pytest.raises(TwitchApiError, match=text):
        auth.wait_for_token(DeviceCode("geraet", "X", "https://x", 1800, 5))


def test_device_flow_times_out_when_nobody_confirms():
    fake = FakeId(token_replies=[(400, {"message": "authorization_pending"})] * 10)
    auth, _ = _auth(fake)
    with pytest.raises(TwitchApiError, match="abgelaufen"):
        auth.wait_for_token(DeviceCode("geraet", "X", "https://x", 20, 5))


def test_device_start_rejected_hints_at_public_app():
    class Reject(FakeId):
        def __call__(self, request, timeout):
            raise self._error(request.full_url, 400, {"message": "invalid client"})

    auth, _ = _auth(Reject())
    with pytest.raises(TwitchApiError, match="Öffentlich"):
        auth.start()


# ---------- Stream-Marker abrufen ----------
def _token(scopes=("user:read:broadcast",)):
    return UserToken("gut", None, 9e9, list(scopes), "testkanal", "1000")


def test_get_stream_markers_with_pagination():
    page1 = {"data": [{"user_id": "1000", "videos": [
        {"video_id": "1234567890", "markers": [
            {"id": "m2", "created_at": "2026-12-06T19:00:00Z", "description": "Ace",
             "position_seconds": 3600, "URL": "https://x"}]},
        {"video_id": "999", "markers": [{"id": "fremd", "position_seconds": 5}]}]}],
        "pagination": {"cursor": "weiter"}}
    page2 = {"data": [{"user_id": "1000", "videos": [
        {"video_id": "1234567890", "markers": [
            {"id": "m1", "created_at": "", "description": "", "position_seconds": 244}]}]}],
        "pagination": {}}
    fake = FakeId(marker_pages=[page1, page2])
    auth, _ = _auth(fake)
    markers = auth.get_stream_markers(_token(), "https://www.twitch.tv/videos/1234567890")
    assert [m["id"] for m in markers] == ["m1", "m2"]
    urls = [url for url, _, _ in fake.calls]
    assert "video_id=1234567890" in urls[0] and "first=100" in urls[0]
    assert "after=weiter" in urls[1]
    headers = fake.calls[0][2]
    assert headers["Authorization"] == "Bearer gut" and headers["Client-id"] == "oeffentlich"


@pytest.mark.parametrize("status, error", [(401, TwitchLoginRequired), (403, TwitchApiError),
                                           (500, TwitchApiError)])
def test_get_stream_markers_errors(status, error):
    auth, _ = _auth(FakeId(marker_status=status))
    with pytest.raises(error):
        auth.get_stream_markers(_token(), "1234567890")


def test_get_stream_markers_not_found_and_missing_scope():
    auth, _ = _auth(FakeId(marker_status=404))
    assert auth.get_stream_markers(_token(), "1234567890") == []
    with pytest.raises(TwitchLoginRequired, match="user:read:broadcast"):
        auth.get_stream_markers(_token(scopes=("chat:read",)), "1234567890")


# ---------- gespeicherte Anmeldung ----------
def test_save_and_refresh_login_rotates_one_time_refresh_token(tmp_path):
    path = tmp_path / "konfig" / "twitch-login.json"
    token = UserToken("gut", "erneuern1", 9e9, ["user:read:broadcast"], "testkanal", "1000")
    save_login(token, "oeffentlich", path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["refresh_token"] == "erneuern1" and "access_token" not in saved
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    fake = FakeId(token_replies=[(200, {"access_token": "neu", "refresh_token": "erneuern2",
                                        "expires_in": 14400, "scope": ["user:read:broadcast"]})])
    auth, _ = _auth(fake)
    fresh = saved_token(auth, path)
    assert fresh.login == "testkanal"
    assert read_login(path)["refresh_token"] == "erneuern2"
    refresh_body = next(body for url, body, _ in fake.calls if url.endswith("/oauth2/token"))
    assert "grant_type=refresh_token" in refresh_body and "client_secret" not in refresh_body


def test_saved_login_missing_expired_or_other_app(tmp_path):
    path = tmp_path / "twitch-login.json"
    auth, _ = _auth(FakeId(token_replies=[(400, {"message": "Invalid refresh token"})]))
    with pytest.raises(TwitchLoginRequired, match="Nicht bei Twitch angemeldet"):
        saved_token(auth, path)
    path.write_text(json.dumps({"client_id": "oeffentlich", "refresh_token": "alt"}))
    with pytest.raises(TwitchLoginRequired, match="abgelaufen"):
        saved_token(auth, path)
    path.write_text(json.dumps({"client_id": "andere", "refresh_token": "alt"}))
    with pytest.raises(TwitchLoginRequired, match="anderen Twitch-App"):
        saved_token(auth, path)


# ---------- Kommandozeile ----------
@pytest.fixture
def fake_id(monkeypatch):
    fake = FakeId(token_replies=[(200, GOOD_TOKEN)], marker_pages=[{"data": [{"videos": [
        {"video_id": "1234567890", "markers": [
            {"id": "m1", "description": "Clutch", "position_seconds": 1500}]}]}],
        "pagination": {}}])
    original = TwitchUserAuth.__init__

    def init(self, client_id, **kwargs):
        original(self, client_id, opener=fake, sleep=lambda _: None)

    monkeypatch.setattr(TwitchUserAuth, "__init__", init)
    return fake


def test_cli_twitch_login_save_and_logout(fake_id, capsys):
    assert cli.main(["twitch-login", "--save"]) == 0
    printed = capsys.readouterr().out
    assert "ABCD-EFGH" in printed and "Angemeldet als testkanal" in printed
    assert "erneuern1" not in printed and "Bearer" not in printed
    path = cli.login_file()
    assert read_login(path)["refresh_token"] == "erneuern1"
    assert cli.main(["twitch-logout"]) == 0
    assert not path.exists()
    capsys.readouterr()
    assert cli.main(["twitch-logout"]) == 0
    assert "keine Anmeldung" in capsys.readouterr().out


def test_cli_twitch_login_without_save_revokes_token(fake_id, capsys):
    assert cli.main(["twitch-login"]) == 0
    assert fake_id.revoked and "token=gut" in fake_id.revoked[0]
    assert not cli.login_file().exists()


def test_cli_markers_without_login_is_friendly(capsys):
    # Ohne gespeicherte Anmeldung wird Twitch gar nicht erst gefragt.
    assert cli.main(["markers", "--twitch-video", "1234567890"]) == 2
    assert "twitch-login" in capsys.readouterr().err


def test_cli_markers_with_login(fake_id, tmp_path, capsys):
    out = tmp_path / "marker.json"
    assert cli.main(["markers", "--twitch-video", "1234567890", "--login",
                     "--out", str(out)]) == 0
    assert "Clutch" in capsys.readouterr().out
    assert json.loads(out.read_text(encoding="utf-8"))[0]["at_seconds"] == 1500


class FakeHelixClips:
    def __call__(self, request, timeout):
        url = request.full_url
        if "oauth2/token" in url:
            body = {"access_token": "app"}
        elif "/videos" in url:
            body = {"data": [{"id": "1234567890", "user_id": "1000", "user_login": "testkanal",
                              "title": "Test", "created_at": "2026-12-06T18:00:00Z",
                              "duration": "1h0m0s", "url": ""}]}
        else:
            body = {"data": [{"id": "c1", "video_id": "1234567890", "vod_offset": 2400,
                              "duration": 30, "view_count": 12, "title": "wow"}],
                    "pagination": {}}
        return FakeResponse(json.dumps(body).encode())


EXAMPLE = os.path.join(os.path.dirname(__file__), "data", "twitchdownloader_beispiel.json")


def test_cli_analyze_hybrid_skips_markers_without_login(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(HelixClient, "from_env",
                        classmethod(lambda cls: cls("cid", "geheim", opener=FakeHelixClips())))
    out = tmp_path / "ergebnis.json"
    assert cli.main(["analyze", "--chat", EXAMPLE, "--twitch-video", "1234567890",
                     "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Übersprungen: Stream-Marker" in printed and "geheim" not in printed
    result = json.loads(out.read_text(encoding="utf-8"))["result"]
    assert result["marks"]["counts"] == {"chat_command": 2, "viewer_clip": 1}
    origins = [c["origin"] for c in result["candidates"]]
    assert origins[0] == "viewer_clip" and origins[1:3] == ["chat_command", "chat_command"]
    assert "von Zuschauern geclippt" in printed


def test_cli_analyze_with_login_ranks_streamer_marker_first(fake_id, tmp_path, monkeypatch,
                                                            capsys):
    monkeypatch.setattr(HelixClient, "from_env",
                        classmethod(lambda cls: cls("cid", "geheim", opener=FakeHelixClips())))
    out = tmp_path / "ergebnis.json"
    assert cli.main(["analyze", "--chat", EXAMPLE, "--twitch-video", "1234567890", "--login",
                     "--out", str(out), "--report", str(tmp_path / "b.html")]) == 0
    result = json.loads(out.read_text(encoding="utf-8"))["result"]
    assert [c["origin"] for c in result["candidates"][:2]] == ["streamer_marker", "viewer_clip"]
    assert result["candidates"][0]["start_seconds"] == 1455
    html = (tmp_path / "b.html").read_text(encoding="utf-8")
    assert "von dir markiert" in html and "Clutch" in html


def test_cli_analyze_compare_does_not_use_viewer_clips_as_marks(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(HelixClient, "from_env",
                        classmethod(lambda cls: cls("cid", "geheim", opener=FakeHelixClips())))
    out = tmp_path / "ergebnis.json"
    assert cli.main(["analyze", "--chat", EXAMPLE, "--twitch-video", "1234567890",
                     "--compare", "--out", str(out)]) == 0
    assert "Messlatte" in capsys.readouterr().out
    result = json.loads(out.read_text(encoding="utf-8"))["result"]
    assert "viewer_clip" not in result["marks"]["counts"]


def test_cli_evaluate_reports_hits_by_origin(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(HelixClient, "from_env",
                        classmethod(lambda cls: cls("cid", "geheim", opener=FakeHelixClips())))
    out = tmp_path / "messung.json"
    assert cli.main(["evaluate", "--twitch-video", "1234567890", "--chat", EXAMPLE,
                     "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Nach Herkunft" in printed and "Markierungen im Chat" in printed
    by_origin = json.loads(out.read_text(encoding="utf-8"))["time_hits"]["by_origin"]
    assert {item["origin"] for item in by_origin} >= {"chat_command"}
    # Zuschauer-Clips als Quelle nur auf ausdrücklichen Wunsch – mit Warnung.
    assert cli.main(["evaluate", "--twitch-video", "1234567890", "--chat", EXAMPLE,
                     "--marks-from-viewer-clips", "--out", str(out), "--overwrite"]) == 0
    printed = capsys.readouterr().out
    assert "zirkulär" in printed
    payload = json.loads(out.read_text(encoding="utf-8"))["time_hits"]
    assert "zirkulär" in payload["note"]
    assert cli.main(["evaluate", "--viewer-clips", str(out), "--result", str(out),
                     "--no-marks"]) == 2


def test_cli_cut_marks_exports_only_marked_moments(tmp_path, monkeypatch, capsys):
    calls = {}

    def fake_export(video, candidates, out_dir, vertical=False, **_):
        calls["candidates"] = candidates
        calls["vertical"] = vertical
        return [tmp_path / f"clip{c.rank}.mp4" for c in candidates]

    monkeypatch.setattr(cli, "export_candidates", fake_export)
    monkeypatch.setattr(hunter_module, "probe_media", lambda path: MediaInfo(
        duration_seconds=3600, has_audio=False, has_video=True))
    video = tmp_path / "vod.mp4"
    video.write_bytes(b"")
    assert cli.main(["cut-marks", "--video", str(video), "--chat", EXAMPLE,
                     "--out-dir", str(tmp_path / "clips"), "--vertical"]) == 0
    assert calls["vertical"] is True
    assert [c.origin for c in calls["candidates"]] == ["chat_command", "chat_command"]
    assert "2 Clips gespeichert" in capsys.readouterr().out
    assert cli.main(["cut-marks", "--video", str(video), "--out-dir", "x"]) == 2


def test_hunt_requires_some_input():
    with pytest.raises(ValueError):
        hunt()


@pytest.fixture
def fake_id_website(monkeypatch):
    page = {"data": [{"videos": [{"video_id": "1234567890", "markers": [
        {"id": "m1", "description": "SGE 90", "position_seconds": 1500},
        {"id": "m2", "description": "SGE", "position_seconds": 3000}]}]}], "pagination": {}}
    # zwei Läufe (markers, cut-marks) mit je einer Anmeldung
    fake = FakeId(token_replies=[(200, GOOD_TOKEN)] * 2, marker_pages=[page, page])
    original = TwitchUserAuth.__init__

    def init(self, client_id, **kwargs):
        original(self, client_id, opener=fake, sleep=lambda _: None)

    monkeypatch.setattr(TwitchUserAuth, "__init__", init)
    return fake


def test_cli_markers_and_cut_marks_show_the_chosen_length(fake_id_website, tmp_path,
                                                          monkeypatch, capsys):
    assert cli.main(["markers", "--twitch-video", "1234567890", "--login"]) == 0
    printed = capsys.readouterr().out
    assert "SGE 90  (Clip-Länge 1:30 min)" in printed
    assert "SGE\n" in printed  # ohne Zahl: keine Länge

    calls = {}

    def fake_export(video, candidates, out_dir, vertical=False, **_):
        calls["candidates"] = candidates
        return [tmp_path / f"clip{c.rank}.mp4" for c in candidates]

    monkeypatch.setattr(cli, "export_candidates", fake_export)
    monkeypatch.setattr(hunter_module, "probe_media", lambda path: MediaInfo(
        duration_seconds=3600, has_audio=False, has_video=True))
    video = tmp_path / "vod.mp4"
    video.write_bytes(b"")
    report = tmp_path / "bericht.html"
    monkeypatch.setattr(HelixClient, "from_env",
                        classmethod(lambda cls: cls("cid", "geheim", opener=FakeHelixClips())))
    assert cli.main(["cut-marks", "--video", str(video), "--chat", EXAMPLE,
                     "--twitch-video", "1234567890", "--login", "--no-viewer-clips", "--out-dir", str(tmp_path / "clips"),
                     "--report", str(report)]) == 0
    printed = capsys.readouterr().out
    assert "Länge" in printed and "1:40 min" in printed and "gewählt 1:30 min" in printed
    cut = {round(c.anchor_seconds): (c.start_seconds, c.end_seconds)
           for c in calls["candidates"]}
    assert cut[1500] == (1410, 1510)
    # „SGE“ ohne Zahl: Standardfenster (45 s zurück; Chat-Markierungen dürfen erweitern)
    assert cut[3000][0] == 2955
    assert "Länge: 1:40 min (gewählt: 1:30 min)" in report.read_text(encoding="utf-8")
