"""Community-Zahlen (Twitch-Verknüpfung): Wochen, Stichproben, Wochenauswertung, Workflow-Befehle.

Twitch und Firebase sind nachgebaut; es gibt keine Netzanfragen.
"""
import io
import json
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError

import pytest

from streaming_agents.clip_hunter.twitch_api import HelixClient, TwitchApiError, TwitchRateLimited
from streaming_agents.community import cli
from streaming_agents.community.jobs import KEEP_WEEKS, collect, linked_channels, weekly
from streaming_agents.community.stats import apply_sample, days_streamed, summarize_week
from streaming_agents.community.store import (
    FirebaseRestStore,
    MemoryStore,
    StoreError,
    service_account_token_provider,
)
from streaming_agents.community.twitch import (
    LiveStream,
    PastBroadcast,
    RetryingClient,
    live_streams,
    past_broadcasts,
)
from streaming_agents.community.weeks import (
    parse_week,
    previous_weeks,
    shift_week,
    week_bounds,
    week_key,
    weekday,
)

SECRET = "geheim-1234567890"


def ts(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


# ---------- Wochen (Europe/Berlin) ----------

def test_week_key_uses_berlin_time():
    # Sonntag 23:30 UTC = Montag 00:30 Berlin (Winterzeit) → schon die neue Woche
    assert week_key(ts("2026-11-29T23:30:00+00:00")) == "2026-W49"
    assert week_key(ts("2026-11-29T22:59:00+00:00")) == "2026-W48"
    assert weekday(ts("2026-11-29T23:30:00+00:00")) == 1


def test_week_bounds_and_daylight_saving():
    start, end = week_bounds("2026-W13")  # 23.–29.03.2026, Umstellung auf Sommerzeit
    assert start == ts("2026-03-23T00:00:00+01:00")
    assert end == ts("2026-03-30T00:00:00+02:00")
    assert end - start == timedelta(days=7, hours=-1)


def test_week_shift_across_years():
    assert previous_weeks("2026-W01", 2) == ["2025-W52", "2025-W51"]
    assert shift_week("2026-W53", 1) == "2027-W01"


@pytest.mark.parametrize("key", ["2026-49", "2026-W54", "2025-W53", "x", "2026-W00"])
def test_invalid_week(key):
    with pytest.raises(ValueError):
        parse_week(key)


# ---------- Twitch-Abfragen ----------

class FakeTwitch:
    def __init__(self, streams=None, videos=None):
        self.streams = streams or {}
        self.videos = videos or {}
        self.calls: list[tuple[str, list]] = []

    def get(self, path, params):
        self.calls.append((path, params))
        if path == "streams":
            ids = [v for k, v in params if k == "user_id"]
            return {"data": [s for uid, s in self.streams.items() if uid in ids]}
        if path == "videos":
            user = dict(params)["user_id"]
            return {"data": self.videos.get(user, []), "pagination": {}}
        if path == "users":
            return {"data": []}
        raise AssertionError(path)


def stream(uid, viewers, game_id="27471", game="Minecraft"):
    return {"user_id": uid, "viewer_count": viewers, "game_id": game_id, "game_name": game}


def test_live_streams_batches_100_ids_per_request():
    ids = [str(1000 + i) for i in range(150)] + ["kein-id", "1000"]
    twitch = FakeTwitch({"1001": stream("1001", 5), "1149": stream("1149", 0)})
    found = live_streams(twitch, ids)
    assert set(found) == {"1001", "1149"}
    assert found["1001"] == LiveStream("1001", 5, "27471", "Minecraft")
    assert len(twitch.calls) == 2
    for _, params in twitch.calls:
        assert sum(1 for k, _ in params if k == "user_id") <= 100
        assert ("type", "live") in params


def test_live_streams_ignores_foreign_ids():
    twitch = FakeTwitch({"999": stream("999", 50)})
    assert live_streams(twitch, ["1"]) == {}


def test_past_broadcasts_filters_week():
    since, until = week_bounds("2026-W48")
    videos = [
        {"created_at": "2026-11-29T20:00:00Z", "duration": "2h30m"},
        {"created_at": "2026-11-23T18:00:00Z", "duration": "1h"},
        {"created_at": "2026-11-21T18:00:00Z", "duration": "3h"},  # Vorwoche
        {"created_at": "kaputt", "duration": "1h"},
    ]
    twitch = FakeTwitch(videos={"42": videos})
    found = past_broadcasts(twitch, "42", since, until)
    assert [b.duration_seconds for b in found] == [3600, 9000]
    assert dict(twitch.calls[0][1])["type"] == "archive"


class FlakyClient:
    def __init__(self, failures, reset_at=None):
        self.failures = failures
        self.reset_at = reset_at
        self.calls = 0

    def get(self, path, params):
        self.calls += 1
        if self.calls <= self.failures:
            raise TwitchRateLimited("Twitch-Anfragelimit erreicht.", self.reset_at)
        return {"data": ["ok"]}


def test_retry_waits_until_ratelimit_reset():
    waits = []
    client = RetryingClient(FlakyClient(2, reset_at=1_000_010), sleep=waits.append,
                            clock=lambda: 1_000_000, pause=0.5)
    assert client.get("streams", []) == {"data": ["ok"]}
    assert waits == [10.0, 0.5, 10.0, 0.5]


def test_retry_gives_up_after_three_retries():
    waits = []
    flaky = FlakyClient(10)
    client = RetryingClient(flaky, sleep=waits.append, pause=0)
    with pytest.raises(TwitchRateLimited):
        client.get("streams", [])
    assert flaky.calls == 4
    assert [w for w in waits if w] == [2.0, 4.0, 8.0]


def test_helix_429_carries_reset_header():
    class Headers(dict):
        def get(self, key, default=None):
            return super().get(key, default)

    def opener(request, timeout):
        if "oauth2/token" in request.full_url:
            return io.BytesIO(json.dumps({"access_token": "t"}).encode())
        raise HTTPError(request.full_url, 429, "Too Many", Headers({"Ratelimit-Reset": "1234"}),
                        None)

    client = HelixClient("id", SECRET, opener=opener)
    with pytest.raises(TwitchRateLimited) as error:
        client.get("streams", [])
    assert error.value.reset_at == 1234.0
    assert "Anfragelimit" in str(error.value)
    assert SECRET not in str(error.value)


# ---------- Stichproben ----------

def run_samples(states):
    node: dict = {}
    for i, state in enumerate(states):
        live = None if state is None else LiveStream("1", state[0], state[1], state[2])
        update = apply_sample(node, live, weekday=(i % 7) + 1, now_ms=i)
        store = MemoryStore({"n": node})
        store.update("n", update)
        node = store.get("n")
    return node


def test_samples_count_sessions_viewers_days_and_categories():
    node = run_samples([None, (3, "27471", "Minecraft"), (7, "27471", "Minecraft"), None,
                        (2, "498566", "Slots")])
    assert node["samples"] == 5
    assert node["liveSamples"] == 3
    assert node["viewerSum"] == 12
    assert node["viewerMax"] == 7
    assert node["sessions"] == 2
    assert node["wasLive"] is True
    assert node["days"] == {"2": 1, "3": 1, "5": 1}
    assert node["categories"]["27471"] == {"name": "Minecraft", "samples": 2}
    assert days_streamed(node) == 3


def test_offline_sample_stores_no_viewers():
    node = run_samples([None, None])
    assert node == {"samples": 2, "updatedAt": 1, "wasLive": False}


# ---------- Wochenauswertung ----------

def week_node(live, viewer_sum, days, categories, sessions=1):
    return {"samples": 672, "liveSamples": live, "viewerSum": viewer_sum, "viewerMax": 9,
            "sessions": sessions, "days": {str(d): 4 for d in days},
            "categories": {k: {"name": n, "samples": s} for k, (n, s) in categories.items()}}


def test_summary_with_videos_and_growth():
    node = week_node(16, 80, [1, 3], {"27471": ("Minecraft", 12), "21779": ("LoL", 4)})
    broadcasts = [PastBroadcast(ts("2026-11-23T18:00:00+00:00"), 7200),
                  PastBroadcast(ts("2026-11-28T18:00:00+00:00"), 5400)]
    previous = [{"summary": {"avgViewers": 4.0, "daysStreamed": 2}},
                None,
                {"summary": {"avgViewers": 2.0, "daysStreamed": 1}}]
    summary = summarize_week("2026-W48", node, broadcasts, previous, now_ms=5)
    assert summary["avgViewers"] == 5.0
    assert summary["growthPct"] == 66.7       # 5 gegenüber Ø 3
    assert summary["growthBaseWeeks"] == 2
    assert summary["streams"] == 2
    assert summary["hours"] == 3.5
    assert summary["daysStreamed"] == 3          # Mo, Sa aus VODs + Mi aus Stichproben
    assert summary["regularity"] == 6            # 3 + 2 + 0 + 1
    assert summary["regularityWeeks"] == 3
    assert summary["topCategory"] == {"id": "27471", "name": "Minecraft"}
    assert summary["gambling"] is False
    assert summary["source"] == "videos+samples"


def test_summary_without_videos_uses_samples():
    node = week_node(8, 8, [2], {"27471": ("Minecraft", 8)}, sessions=2)
    summary = summarize_week("2026-W48", node, [], [], now_ms=5)
    assert summary["streams"] == 2
    assert summary["hours"] == 2.0
    assert summary["source"] == "samples"
    assert "growthPct" not in summary


def test_summary_without_any_stream():
    summary = summarize_week("2026-W48", {"samples": 600}, [], [], now_ms=5)
    assert summary["daysStreamed"] == 0
    assert "avgViewers" not in summary and "maxViewers" not in summary
    assert summary["source"] == "none"


def test_gambling_channels_are_marked():
    node = week_node(10, 50, [1], {"498566": ("Slots", 7), "27471": ("Minecraft", 3)})
    assert summarize_week("2026-W48", node, [], [], 1)["gambling"] is True
    # Kategorie über den Namen erkannt, auch wenn die ID unbekannt ist
    node = week_node(10, 50, [1], {"1": ("Virtual Casino", 6), "27471": ("Minecraft", 4)})
    assert summarize_week("2026-W48", node, [], [], 1)["gambling"] is True
    node = week_node(10, 50, [1], {"498566": ("Slots", 4), "27471": ("Minecraft", 6)})
    assert summarize_week("2026-W48", node, [], [], 1)["gambling"] is False


# ---------- Aufgaben mit nachgebauter Datenbank ----------

NOW = ts("2026-12-01T10:00:00+00:00").timestamp()  # Dienstag, 2026-W49


def links(**extra):
    data = {
        "uidAnna": {"twitchId": "111", "login": "anna", "displayName": "Anna", "linkedAt": 1},
        "uidBen": {"twitchId": "222", "login": "ben", "displayName": "Ben", "linkedAt": 1},
        "kaputt": {"twitchId": "abc"},
    }
    data.update(extra)
    return data


def test_linked_channels_ignores_invalid_entries():
    store = MemoryStore({"twitchLinks": links(**{"bad.key": {"twitchId": "1"}})})
    assert linked_channels(store) == {"uidAnna": "111", "uidBen": "222"}


def test_collect_writes_only_numbers_for_linked_users():
    store = MemoryStore({"twitchLinks": links(), "twitchStats": {"weg": {"2026-W49": {"x": 1}}}})
    twitch = FakeTwitch({"111": stream("111", 4)})
    result = collect(store, twitch, clock=lambda: NOW)
    assert (result.linked, result.live, result.written, result.removed_users) == (2, 1, 2, 1)
    anna = store.get("twitchStats/uidAnna/2026-W49")
    assert anna["liveSamples"] == 1 and anna["viewerSum"] == 4 and anna["days"] == {"2": 1}
    assert store.get("twitchStats/uidBen/2026-W49")["samples"] == 1
    assert store.get("twitchStats/weg") is None
    assert len(twitch.calls) == 1  # eine Anfrage für alle Kanäle


def test_collect_without_links_makes_no_twitch_request():
    twitch = FakeTwitch()
    result = collect(MemoryStore(), twitch, clock=lambda: NOW)
    assert result.linked == 0 and twitch.calls == []


def test_weekly_summarizes_last_week_and_removes_old_weeks():
    old = shift_week("2026-W49", -KEEP_WEEKS - 1)
    store = MemoryStore({
        "twitchLinks": links(),
        "twitchStats": {"uidAnna": {
            "2026-W48": week_node(8, 24, [1], {"27471": ("Minecraft", 8)}),
            "2026-W47": {"summary": {"avgViewers": 2.0, "daysStreamed": 3}},
            old: {"samples": 1},
        }},
    })
    twitch = FakeTwitch(videos={"111": [{"created_at": "2026-11-23T18:00:00Z",
                                         "duration": "2h"}]})
    result = weekly(store, twitch, clock=lambda: NOW)
    assert result.week == "2026-W48" and result.written == 2 and result.removed_weeks == 1
    summary = store.get("twitchStats/uidAnna/2026-W48/summary")
    assert summary["avgViewers"] == 3.0 and summary["growthPct"] == 50.0
    assert summary["regularity"] == 4
    assert store.get(f"twitchStats/uidAnna/{old}") is None
    assert store.get("twitchStats/uidBen/2026-W48/summary")["daysStreamed"] == 0


def test_weekly_refuses_running_week_and_bad_keys():
    with pytest.raises(ValueError, match="noch nicht vorbei"):
        weekly(MemoryStore(), FakeTwitch(), week="2026-W49", clock=lambda: NOW)
    with pytest.raises(ValueError):
        weekly(MemoryStore(), FakeTwitch(), week="letzte", clock=lambda: NOW)


def test_weekly_stops_on_rate_limit_without_losing_others():
    class Limited(FakeTwitch):
        def get(self, path, params):
            raise TwitchApiError("Twitch-Anfragelimit erreicht; später erneut versuchen.")

    store = MemoryStore({"twitchLinks": links()})
    result = weekly(store, Limited(), clock=lambda: NOW)
    assert result.written == 0 and len(result.errors) == 1


# ---------- Datenbank-Zugriff ----------

def test_memory_store_behaves_like_firebase():
    store = MemoryStore()
    store.update("a/b", {"c": 1, "d/e": 2})
    assert store.get("a") == {"b": {"c": 1, "d": {"e": 2}}}
    store.update("a/b", {"c": None, "d": None})
    assert store.get("a") is None
    with pytest.raises(StoreError):
        store.get("a.b")


class Recorder:
    def __init__(self, status=200, body="null"):
        self.status = status
        self.body = body
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append(request)
        if self.status != 200:
            raise HTTPError(request.full_url, self.status, "x", {}, None)
        return io.BytesIO(self.body.encode())


def test_firebase_rest_requests():
    opener = Recorder(body='{"u1": true, "u2": true}')
    store = FirebaseRestStore("https://db.example/", lambda: "tok", opener=opener)
    assert store.keys("twitchStats") == ["u1", "u2"]
    store.update("twitchStats/u1/2026-W48", {"summary": {"streams": 2}})
    store.delete("twitchStats/u1")
    urls = [(r.get_method(), r.full_url) for r in opener.requests]
    assert urls == [("GET", "https://db.example/twitchStats.json?shallow=true"),
                    ("PATCH", "https://db.example/twitchStats/u1/2026-W48.json"),
                    ("DELETE", "https://db.example/twitchStats/u1.json")]
    assert opener.requests[0].get_header("Authorization") == "Bearer tok"
    assert json.loads(opener.requests[1].data) == {"summary": {"streams": 2}}


def test_firebase_errors_hide_credentials():
    store = FirebaseRestStore("https://db.example", lambda: SECRET, opener=Recorder(401))
    with pytest.raises(StoreError) as error:
        store.get("twitchLinks")
    assert SECRET not in str(error.value) and "Dienstkonto" in str(error.value)
    with pytest.raises(StoreError):
        FirebaseRestStore("http://db.example", lambda: "x")


def test_service_account_json_is_checked_without_echo():
    with pytest.raises(StoreError) as error:
        service_account_token_provider(SECRET)
    assert SECRET not in str(error.value)
    with pytest.raises(StoreError, match="kein Dienstkonto"):
        service_account_token_provider(json.dumps({"type": "user", "key": SECRET}))


# ---------- Kommandozeile ----------

@pytest.fixture
def no_secrets(monkeypatch):
    for name in cli.SECRETS:
        monkeypatch.delenv(name, raising=False)


def test_cli_skips_friendly_without_secrets(no_secrets, capsys):
    assert cli.main(["collect", "--skip-without-secrets"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Übersprungen") and "TWITCH_CLIENT_ID" in out


def test_cli_fails_without_secrets_when_not_skipping(no_secrets, capsys):
    assert cli.main(["weekly"]) == 2
    assert "FIREBASE_SERVICE_ACCOUNT" in capsys.readouterr().err


def test_cli_never_prints_secrets(monkeypatch, capsys):
    monkeypatch.setenv("TWITCH_CLIENT_ID", "id")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", SECRET)
    monkeypatch.setenv("FIREBASE_SERVICE_ACCOUNT", "{kein json " + SECRET)
    assert cli.main(["collect"]) == 1
    captured = capsys.readouterr()
    assert SECRET not in captured.out + captured.err
    assert "kein gültiges JSON" in captured.err
