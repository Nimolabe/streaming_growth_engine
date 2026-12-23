"""Seite „Marker setzen“ (marker.html): Tastendruck in OBS → Stream-Marker bei Twitch.

Alles ist nachgebaut, es gibt keine echten Anfragen:
- obs-websocket v5 per ``context.route_web_socket`` (Hello/Identify mit Anmeldung, Anfragen,
  Ereignisse ScreenshotSaved und StreamStateChanged, Close-Code 4009 bei falschem Passwort),
- Twitch: id.twitch.tv (authorize, validate, revoke) und api.twitch.tv (Get Streams,
  Create Stream Marker) per ``context.route``.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import socket
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from conftest import collect_errors, set_language, wait_for_auth
from test_accessibility import audit

ROOT = Path(__file__).resolve().parents[2]
CLIENT_ID = re.search(r'clientId:\s*"([a-z0-9]+)"', (ROOT / "js" / "twitch-config.js").read_text()).group(1)
TOKEN = "tok3n-marker-geheim"
PASSWORD = "obs-pass-123"
STATE = "b2" * 16
SCOPE = "channel:manage:broadcast"
XSS = "<img src=x onerror=window.__xss=1>"


def sha_b64(text: str) -> str:
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


# ---------- Nachbau obs-websocket ----------

class ObsFake:
    SALT = "lM1GncleQOaCu9lT1yeUZhFYnqhsLLP1G5lAGo3ixaI="
    CHALLENGE = "+IxH4CnCiqpX1rM9scsNynZzbOe4KhDeYcTNS3PDaeY="

    def __init__(self, context, password: str | None = PASSWORD, streaming: bool = True,
                 version: str = "5.5.2", port: int = 4455):
        self.password = password
        self.streaming = streaming
        self.version = version
        self.sockets = []
        self.received: list[dict] = []
        self.identified = 0
        context.route_web_socket(re.compile(rf"^ws://localhost:{port}/?$"), self._handle)

    def _handle(self, ws):
        self.sockets.append(ws)
        hello = {"obsStudioVersion": "31.0.0", "obsWebSocketVersion": self.version, "rpcVersion": 1}
        if self.password is not None:
            hello["authentication"] = {"challenge": self.CHALLENGE, "salt": self.SALT}
        ws.on_message(lambda message: self._message(ws, message))
        ws.send(json.dumps({"op": 0, "d": hello}))

    def _message(self, ws, message):
        data = json.loads(message)
        self.received.append(data)
        op, d = data["op"], data["d"]
        if op == 1:
            if self.password is not None:
                expected = sha_b64(sha_b64(self.password + self.SALT) + self.CHALLENGE)
                if d.get("authentication") != expected:
                    ws.close(code=4009, reason="Authentication failed.")
                    return
            self.identified += 1
            ws.send(json.dumps({"op": 2, "d": {"negotiatedRpcVersion": 1}}))
        elif op == 6:
            response = {"requestType": d["requestType"], "requestId": d["requestId"],
                        "requestStatus": {"result": True, "code": 100}}
            if d["requestType"] == "GetStreamStatus":
                response["responseData"] = {"outputActive": self.streaming, "outputReconnecting": False}
            ws.send(json.dumps({"op": 7, "d": response}))

    def event(self, event_type: str, data: dict | None = None):
        for ws in self.sockets:
            ws.send(json.dumps({"op": 5, "d": {"eventType": event_type, "eventIntent": 1024,
                                               "eventData": data or {}}}))

    def screenshot(self):
        self.event("ScreenshotSaved", {"savedScreenshotPath": "C:/Videos/Screenshot.png"})


# ---------- Nachbau Twitch ----------

CORS = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*",
        "Access-Control-Allow-Methods": "GET, POST, OPTIONS"}


class TwitchFake:
    def __init__(self, context, login="anna_tv", user_id="4711", scopes=(SCOPE,), validate_status=200,
                 live=True, marker_status=200, position=3723, game="VALORANT",
                 started_at="2026-12-23T17:00:00Z"):
        self.login, self.user_id, self.scopes = login, user_id, list(scopes)
        self.validate_status = validate_status
        self.live = live
        self.marker_status = marker_status
        self.position = position
        self.game, self.started_at = game, started_at
        self.authorize: list[str] = []
        self.validated: list[str] = []
        self.revoked: list[str] = []
        self.markers: list[dict] = []
        self.streams: list[str] = []
        self.marker_headers: list[dict] = []
        context.route("https://id.twitch.tv/**", self._id)
        context.route("https://api.twitch.tv/**", self._api)

    def _json(self, route, status, body):
        route.fulfill(status=status, content_type="application/json", headers=CORS, body=json.dumps(body))

    def _id(self, route):
        request = route.request
        if request.method == "OPTIONS":
            route.fulfill(status=204, headers=CORS)
        elif "/oauth2/authorize" in request.url:
            self.authorize.append(request.url)
            route.fulfill(status=204, body="")
        elif "/oauth2/validate" in request.url:
            self.validated.append(request.headers.get("authorization", ""))
            if self.validate_status != 200:
                self._json(route, self.validate_status, {"status": 401, "message": "invalid access token"})
            else:
                self._json(route, 200, {"client_id": CLIENT_ID, "login": self.login, "scopes": self.scopes,
                                        "user_id": self.user_id, "expires_in": 5_000_000})
        elif "/oauth2/revoke" in request.url:
            self.revoked.append(request.post_data or "")
            route.fulfill(status=200, body="", headers=CORS)
        else:
            route.fulfill(status=404, body="")

    def _api(self, route):
        request = route.request
        if request.method == "OPTIONS":
            route.fulfill(status=204, headers=CORS)
        elif "/helix/streams/markers" in request.url and request.method == "POST":
            self.markers.append(json.loads(request.post_data or "{}"))
            self.marker_headers.append(dict(request.headers))
            if self.marker_status == "abort":
                route.abort()
            elif self.marker_status != 200:
                self._json(route, self.marker_status, {"error": "x", "status": self.marker_status, "message": "x"})
            else:
                self._json(route, 200, {"data": [{"id": "m1", "created_at": "2026-12-16T20:10:03Z",
                                                  "description": "SGE", "position_seconds": self.position}]})
        elif "/helix/streams" in request.url:
            self.streams.append(request.url)
            data = [{"id": "1", "user_id": self.user_id, "type": "live", "game_name": self.game,
                     "started_at": self.started_at}] if self.live else []
            self._json(route, 200, {"data": data})
        else:
            route.fulfill(status=404, body="")


# ---------- Hilfen ----------

def seed_token(context, login="anna_tv", user_id="4711", token=TOKEN):
    value = json.dumps(json.dumps({"token": token, "userId": user_id, "login": login, "checkedAt": 1}))
    context.add_init_script(
        "if (!sessionStorage.getItem('__mkSeeded')) {"
        f"  localStorage.setItem('sge-marker-twitch', {value});"
        "  sessionStorage.setItem('__mkSeeded', '1');"
        "}")


def seed_obs(context, password=PASSWORD, port=4455):
    value = json.dumps(json.dumps({"host": "localhost", "port": port, "password": password}))
    context.add_init_script(
        "if (!sessionStorage.getItem('__mkObs')) {"
        f"  localStorage.setItem('sge-marker-obs', {value});"
        "  sessionStorage.setItem('__mkObs', '1');"
        "}")


def open_marker(context, base_url, language="de", path="marker.html"):
    set_language(context, language)
    page = context.new_page()
    errors = collect_errors(page)
    page.goto(f"{base_url}/{path}", wait_until="load")
    wait_for_auth(page)
    return page, errors


def status(page) -> dict:
    return page.evaluate("window.SGE_MARKER.status()")


def wait_status(page, **expected):
    page.wait_for_function(
        "exp => { const s = window.SGE_MARKER && window.SGE_MARKER.status();"
        " return s && Object.entries(exp).every(([k, v]) => s[k] === v); }", arg=expected)


def connect_obs(page, password=PASSWORD, remember=True, port="4455"):
    page.fill("#mk-port", port)
    page.fill("#mk-password", password)
    if not remember:
        page.uncheck("#mk-remember")
    page.click("#mk-obs-connect")


def feedback(page, code: str) -> str:
    page.wait_for_function("c => document.getElementById('mk-feedback').dataset.code === c", arg=code)
    return page.locator("#mk-feedback").text_content()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------- Twitch verbinden ----------

def test_connect_twitch_redirects_with_marker_scope(context, base_url):
    twitch = TwitchFake(context)
    page, errors = open_marker(context, base_url)
    assert "Noch nicht bereit" in page.locator("#mk-ready").text_content()
    with page.expect_request("https://id.twitch.tv/oauth2/authorize**") as request:
        page.click("#mk-twitch-connect")
    query = parse_qs(urlparse(request.value.url).query, keep_blank_values=True)
    assert query["response_type"] == ["token"]
    assert query["scope"] == [SCOPE]
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [f"{base_url}/marker.html"]
    assert query["force_verify"] == ["true"]
    saved = json.loads(page.evaluate("sessionStorage.getItem('sge-marker-state')"))
    assert saved["state"] == query["state"][0] and len(saved["state"]) == 32
    assert twitch.authorize and errors == []


def return_from_twitch(page, base_url, fragment="", query="", state=STATE):
    page.evaluate("s => sessionStorage.setItem('sge-marker-state', JSON.stringify({ state: s, at: Date.now() }))", state)
    # Erst woandershin (gleiche Herkunft), sonst wäre es nur ein Sprung innerhalb derselben Seite
    page.goto(f"{base_url}/css/marker.css")
    page.goto(f"{base_url}/marker.html{query}{fragment}", wait_until="load")


def test_return_from_twitch_stores_token_and_cleans_address(context, base_url):
    twitch = TwitchFake(context)
    page, errors = open_marker(context, base_url)
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&scope={SCOPE}&state={STATE}&token_type=bearer")
    wait_status(page, twitch=True, live=True)
    assert TOKEN not in page.url and "#" not in page.url
    assert twitch.validated == [f"OAuth {TOKEN}"]
    stored = json.loads(page.evaluate("localStorage.getItem('sge-marker-twitch')"))
    assert stored["token"] == TOKEN and stored["userId"] == "4711" and stored["login"] == "anna_tv"
    assert "Verbunden als anna_tv" in page.locator("#mk-twitch-body").text_content()
    assert twitch.streams and "user_id=4711" in twitch.streams[0]
    assert twitch.revoked == []
    assert all(TOKEN not in e for e in errors) and errors == []


def test_wrong_state_revokes_and_stores_nothing(context, base_url):
    twitch = TwitchFake(context)
    page, errors = open_marker(context, base_url)
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&state={'c3' * 16}", state=STATE)
    page.wait_for_selector("#mk-twitch-message[data-code=state]")
    page.wait_for_function("() => true")
    page.wait_for_timeout(200)
    assert any(f"token={TOKEN}" in body for body in twitch.revoked)
    assert page.evaluate("localStorage.getItem('sge-marker-twitch')") is None
    assert not status(page)["twitch"] and errors == []


def test_denied_at_twitch(context, base_url):
    TwitchFake(context)
    page, _ = open_marker(context, base_url)
    return_from_twitch(page, base_url, query=f"?error=access_denied&error_description=x&state={STATE}")
    text = page.locator("#mk-twitch-message[data-code=denied]").text_content()
    assert "abgebrochen" in text and "error" not in page.url


def test_missing_scope_is_rejected(context, base_url):
    twitch = TwitchFake(context, scopes=[])
    page, _ = open_marker(context, base_url)
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&state={STATE}")
    page.wait_for_selector("#mk-twitch-message[data-code=scope]")
    page.wait_for_timeout(200)
    assert page.evaluate("localStorage.getItem('sge-marker-twitch')") is None
    assert any(f"token={TOKEN}" in body for body in twitch.revoked)


def test_xss_login_from_twitch_is_rejected(context, base_url):
    TwitchFake(context, login=XSS)
    page, errors = open_marker(context, base_url)
    return_from_twitch(page, base_url, f"#access_token={TOKEN}&state={STATE}")
    page.wait_for_selector("#mk-twitch-message[data-code=invalid]")
    assert page.evaluate("window.__xss") is None and errors == []


def test_expired_token_is_dropped_on_load(context, base_url):
    twitch = TwitchFake(context, validate_status=401)
    seed_token(context)
    page, errors = open_marker(context, base_url)
    text = page.locator("#mk-twitch-message[data-code=expired]").text_content()
    assert "neu" in text
    assert page.evaluate("localStorage.getItem('sge-marker-twitch')") is None
    assert twitch.validated == [f"OAuth {TOKEN}"]
    assert [e for e in errors if "Failed to load resource" not in e] == []  # 401 meldet Chrome selbst


def test_token_validated_on_load_and_hourly(context, base_url):
    twitch = TwitchFake(context)
    seed_token(context)
    set_language(context, "de")
    page = context.new_page()
    page.clock.install()
    page.goto(f"{base_url}/marker.html", wait_until="load")
    wait_status(page, twitch=True, live=True)
    assert len(twitch.validated) == 1
    page.clock.run_for("01:00:05")
    page.wait_for_function("() => true")
    page.wait_for_timeout(300)
    assert len(twitch.validated) == 2
    assert len(twitch.streams) >= 2  # Live-Status wird regelmäßig nachgefragt


def test_disconnect_twitch_revokes_and_forgets(context, base_url):
    twitch = TwitchFake(context)
    seed_token(context)
    page, _ = open_marker(context, base_url)
    wait_status(page, twitch=True)
    page.click("#mk-twitch-disconnect")
    wait_status(page, twitch=False)
    page.wait_for_timeout(200)
    assert any(f"token={TOKEN}" in body for body in twitch.revoked)
    assert page.evaluate("localStorage.getItem('sge-marker-twitch')") is None
    assert page.locator("#mk-twitch-connect").is_visible()


# ---------- OBS verbinden ----------

def test_obs_connect_with_password_and_remember(context, base_url):
    obs = ObsFake(context)
    TwitchFake(context)
    seed_token(context)
    page, errors = open_marker(context, base_url)
    connect_obs(page)
    wait_status(page, obs="on", live=True)
    assert obs.identified == 1
    identify = next(m for m in obs.received if m["op"] == 1)["d"]
    assert identify["rpcVersion"] == 1 and identify["eventSubscriptions"] == (1 << 6) | (1 << 10)
    assert PASSWORD not in json.dumps(obs.received)  # nur die berechnete Antwort geht an OBS
    assert page.locator("#mk-ready").text_content() == "Bereit: Drück dein Tastenkürzel in OBS."
    assert page.locator("#mk-ready").get_attribute("data-state") == "ready"
    saved = json.loads(page.evaluate("localStorage.getItem('sge-marker-obs')"))
    assert saved == {"host": "localhost", "port": 4455, "password": PASSWORD}
    # Neu laden: verbindet sich automatisch wieder
    page.reload(wait_until="load")
    wait_status(page, obs="on")
    assert obs.identified == 2 and errors == []


def test_obs_without_remember_stores_nothing(context, base_url):
    ObsFake(context)
    page, _ = open_marker(context, base_url)
    connect_obs(page, remember=False)
    wait_status(page, obs="on")
    assert page.evaluate("localStorage.getItem('sge-marker-obs')") is None


def test_obs_wrong_password(context, base_url):
    ObsFake(context)
    page, errors = open_marker(context, base_url)
    connect_obs(page, password="falsch")
    page.wait_for_selector("#mk-obs-message[data-code=auth]")
    assert "Passwort stimmt nicht" in page.locator("#mk-obs-message").text_content()
    assert "Neuer Versuch" not in page.locator("#mk-obs-message").text_content()
    assert status(page)["obs"] == "off" and errors == []


def test_obs_password_missing(context, base_url):
    ObsFake(context)
    page, _ = open_marker(context, base_url)
    connect_obs(page, password="")
    page.wait_for_selector("#mk-obs-message[data-code=password-missing]")


def test_obs_without_authentication(context, base_url):
    obs = ObsFake(context, password=None)
    page, _ = open_marker(context, base_url)
    connect_obs(page, password="")
    wait_status(page, obs="on")
    identify = next(m for m in obs.received if m["op"] == 1)["d"]
    assert "authentication" not in identify


def test_obs_unreachable_and_retry_message(context, base_url):
    port = free_port()  # dort lauscht niemand
    page, errors = open_marker(context, base_url)
    connect_obs(page, port=str(port))
    page.wait_for_selector("#mk-obs-message[data-code=unreachable]", timeout=15000)
    text = page.locator("#mk-obs-message").text_content()
    assert "nicht erreichbar" in text and "Neuer Versuch in 10 Sekunden" in text
    assert status(page)["obs"] == "off"
    assert [e for e in errors if "WebSocket" not in e] == []


def test_obs_invalid_fields(context, base_url):
    page, errors = open_marker(context, base_url)
    page.fill("#mk-host", XSS)
    page.fill("#mk-port", "70000")
    page.click("#mk-obs-connect")
    assert page.locator("#mk-host-error").is_visible() and page.locator("#mk-port-error").is_visible()
    assert page.locator("#mk-host").get_attribute("aria-invalid") == "true"
    assert page.evaluate("window.__xss") is None
    assert status(page)["obs"] == "off" and errors == []


def test_old_obs_version_warns(context, base_url):
    ObsFake(context, version="5.0.1")
    page, _ = open_marker(context, base_url)
    connect_obs(page)
    page.wait_for_selector("#mk-obs-message[data-code=old]")
    assert "OBS Studio 29" in page.locator("#mk-obs-message").text_content()


# ---------- Marker setzen ----------

def test_hotkey_in_obs_sets_marker_and_blocks_double_press(context, base_url):
    obs = ObsFake(context)
    twitch = TwitchFake(context, position=3723)
    seed_token(context)
    page, errors = open_marker(context, base_url)
    connect_obs(page)
    wait_status(page, obs="on", live=True, twitch=True)
    obs.screenshot()
    text = feedback(page, "set")
    assert text == "✓ Marker gesetzt – Stelle 1:02:03 · Clip-Länge 1 min"
    # Standard: 1 min → „SGE 60“
    assert twitch.markers == [{"user_id": "4711", "description": "SGE 60"}]
    headers = twitch.marker_headers[0]
    assert headers["authorization"] == f"Bearer {TOKEN}" and headers["client-id"] == CLIENT_ID
    assert page.title().startswith("✓")
    # Doppeldruck: innerhalb von 10 s kein zweiter Marker
    obs.screenshot()
    assert "nächste Marker geht in" in feedback(page, "cooldown")
    page.click("#mk-set")
    page.wait_for_timeout(300)
    assert len(twitch.markers) == 1
    items = page.locator("#mk-log .mk-log-item")
    assert items.count() == 1
    assert "Stelle 1:02:03" in items.first.text_content() and "Per Tastenkürzel" in items.first.text_content()
    assert "Clip-Länge 1 min" in items.first.text_content()
    log = json.loads(page.evaluate("localStorage.getItem('sge-marker-log')"))
    assert log[0]["position"] == 3723 and log[0]["source"] == "obs" and log[0]["length"] == 60
    assert errors == []


def test_cooldown_ends_after_ten_seconds(context, base_url):
    twitch = TwitchFake(context)
    seed_token(context)
    set_language(context, "de")
    page = context.new_page()
    page.clock.install()
    page.goto(f"{base_url}/marker.html", wait_until="load")
    wait_status(page, twitch=True, live=True)
    page.click("#mk-set")
    feedback(page, "set")
    page.clock.run_for(5000)
    page.click("#mk-set")
    feedback(page, "cooldown")
    page.clock.run_for(5500)
    page.click("#mk-set")
    page.wait_for_function("n => document.querySelectorAll('#mk-log .mk-log-item').length === n", arg=2)
    assert len(twitch.markers) == 2


def test_two_tabs_set_only_one_marker(context, base_url):
    obs = ObsFake(context)
    twitch = TwitchFake(context)
    seed_token(context)
    seed_obs(context)
    first, _ = open_marker(context, base_url)
    second = context.new_page()
    second.goto(f"{base_url}/marker.html", wait_until="load")
    for page in (first, second):
        wait_status(page, obs="on", twitch=True, live=True)
    obs.screenshot()
    first.wait_for_timeout(800)
    assert len(twitch.markers) == 1


def test_button_without_twitch(context, base_url):
    page, errors = open_marker(context, base_url)
    page.click("#mk-set")
    assert "Verbinde zuerst Twitch" in feedback(page, "no-twitch")
    assert errors == []


def test_button_works_without_obs(context, base_url):
    twitch = TwitchFake(context, position=65)
    seed_token(context)
    page, _ = open_marker(context, base_url)
    wait_status(page, twitch=True, live=True)
    assert "Verbinde OBS" in page.locator("#mk-ready").text_content()
    page.click("#mk-set")
    assert feedback(page, "set") == "✓ Marker gesetzt – Stelle 1:05 · Clip-Länge 1 min"
    assert "Per Knopf" in page.locator("#mk-log").text_content()
    assert len(twitch.markers) == 1


@pytest.mark.parametrize(("marker_status", "live", "code", "snippet"), [
    (404, False, "offline", "nicht live"),
    (404, True, "vod-or-early", "VODs"),
    (400, True, "rerun", "Wiederholungen"),
    (403, True, "forbidden", "keine Marker"),
    (429, True, "rate", "kurz warten"),
    (500, True, "twitch", "gleich noch einmal"),
    ("abort", True, "network", "nicht erreichbar"),
])
def test_marker_errors_are_friendly(context, base_url, marker_status, live, code, snippet):
    twitch = TwitchFake(context, live=live, marker_status=marker_status)
    seed_token(context)
    page, errors = open_marker(context, base_url)
    wait_status(page, twitch=True, live=live)
    page.click("#mk-set")
    assert snippet in feedback(page, code)
    assert page.locator("#mk-log .mk-log-item").count() == 0
    # Nach einem Fehler gilt keine Sperre: erneut versuchen geht sofort
    page.click("#mk-set")
    page.wait_for_function("n => document.querySelectorAll('#mk-log .mk-log-item').length === 0", arg=0)
    page.wait_for_timeout(200)
    assert len(twitch.markers) == 2
    assert [e for e in errors if "Failed to load resource" not in e] == []


def test_marker_with_expired_token_asks_to_reconnect(context, base_url):
    twitch = TwitchFake(context, marker_status=401)
    seed_token(context)
    page, _ = open_marker(context, base_url)
    wait_status(page, twitch=True)
    page.click("#mk-set")
    feedback(page, "token")
    wait_status(page, twitch=False)
    assert page.evaluate("localStorage.getItem('sge-marker-twitch')") is None
    assert page.locator("#mk-twitch-connect").is_visible()
    assert len(twitch.markers) == 1


def test_obs_stream_start_refreshes_live_status(context, base_url):
    obs = ObsFake(context, streaming=False)
    twitch = TwitchFake(context, live=False)
    seed_token(context)
    set_language(context, "de")
    page = context.new_page()
    page.clock.install()
    page.goto(f"{base_url}/marker.html", wait_until="load")
    connect_obs(page)
    wait_status(page, obs="on", live=False)
    assert "Sobald du live bist" in page.locator("#mk-ready").text_content()
    twitch.live = True
    before = len(twitch.streams)
    obs.event("StreamStateChanged", {"outputActive": True, "outputState": "OBS_WEBSOCKET_OUTPUT_STARTED"})
    page.wait_for_timeout(200)
    page.clock.run_for(21_000)
    wait_status(page, live=True)
    assert len(twitch.streams) > before


def test_log_from_storage_is_text_and_only_today(context, base_url):
    entries = [
        {"at": 0, "position": 10, "source": "obs"},  # 1970 – nicht heute
        {"at": "__NOW__", "position": XSS, "source": XSS},  # ungültige Stelle → verworfen
        {"at": "__NOW__", "position": 125, "source": XSS},  # unbekannte Quelle → „Knopf“
    ]
    script = ("const now = Date.now(); const e = " + json.dumps(entries).replace('"__NOW__"', "now")
              + "; localStorage.setItem('sge-marker-log', JSON.stringify(e));")
    context.add_init_script(script)
    page, errors = open_marker(context, base_url)
    items = page.locator("#mk-log .mk-log-item")
    page.wait_for_function("() => document.querySelectorAll('#mk-log .mk-log-item').length === 1")
    assert "Stelle 2:05" in items.first.text_content() and "Per Knopf" in items.first.text_content()
    assert page.evaluate("window.__xss") is None and errors == []


# ---------- Sprache, Handy, Barrierefreiheit ----------

def test_english_connected_state(context, base_url):
    obs = ObsFake(context)
    TwitchFake(context)
    seed_token(context)
    page, errors = open_marker(context, base_url, language="en")
    connect_obs(page)
    wait_status(page, obs="on", live=True)
    obs.screenshot()
    assert feedback(page, "set") == "✓ Marker set – at 1:02:03 · Clip length 1 min"
    main = page.locator("main").inner_text()
    for english in ["Ready: press your hotkey in OBS.", "Connected as", "Connected to OBS.", "via hotkey",
                    "Clip length", "YouTube Shorts can be at most 3 minutes long", "e.g. “SGE 90”",
                    "1. Connect Twitch", "2. Connect OBS", "3. Set markers", "Set today"]:
        assert english in main, english
    for german in ["Verbunden", "Bereit", "Marker setzen", "Tastenkürzel", "Stelle", "Heute", "verbinden",
                   "Länge", "dürfen", "z. B."]:
        assert german not in main, german
    assert page.title().startswith("✓ Marker set") or page.title().startswith("Set markers")
    # Zurück auf Deutsch
    page.select_option("[data-sge-language]", "de")
    assert "Bereit: Drück dein Tastenkürzel in OBS." in page.locator("main").inner_text()
    assert errors == []


def test_obs_guide_names_real_menu_entries(context, base_url):
    page, _ = open_marker(context, base_url)
    page.click("#mk-obs-guide summary")
    text = page.locator("#mk-obs-guide").inner_text()
    for part in ["Werkzeuge → WebSocket-Servereinstellungen", "WebSocket-Server aktivieren",
                 "Verbindungsinformationen anzeigen", "Screenshot von Ausgabe erstellen", "4455"]:
        assert part in text, part
    page.select_option("[data-sge-language]", "en")
    text = page.locator("#mk-obs-guide").inner_text()
    for part in ["Tools → WebSocket Server Settings", "Enable WebSocket server", "Show Connect Info",
                 "Screenshot Output"]:
        assert part in text, part


@pytest.mark.parametrize("width", [390, 360])
@pytest.mark.parametrize("language", ["de", "en"])
def test_phone_connected_state_without_horizontal_scroll(make_context, base_url, width, language):
    context = make_context(viewport={"width": width, "height": 844}, is_mobile=True, has_touch=True)
    obs = ObsFake(context)
    TwitchFake(context, login="ein_sehr_langer_name_abc")
    seed_token(context, login="ein_sehr_langer_name_abc")
    page, errors = open_marker(context, base_url, language=language)
    connect_obs(page)
    wait_status(page, obs="on", live=True)
    obs.screenshot()
    feedback(page, "set")
    page.evaluate("document.getElementById('mk-obs-guide').open = true")
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(300)
    widths = page.evaluate("({ s: document.documentElement.scrollWidth, c: document.documentElement.clientWidth })")
    assert widths["s"] <= widths["c"], widths
    assert errors == []


@pytest.mark.parametrize("language", ["de", "en"])
def test_axe_connected_and_error_states(make_context, base_url, language):
    context = make_context(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
    obs = ObsFake(context)
    TwitchFake(context, marker_status=404, live=False)
    seed_token(context)
    page, _ = open_marker(context, base_url, language=language)
    connect_obs(page)
    wait_status(page, obs="on", live=False)
    obs.screenshot()
    feedback(page, "offline")
    page.fill("#mk-port", "0")
    page.click("#mk-obs-connect")
    page.evaluate("document.getElementById('mk-obs-guide').open = true")
    blocking, _ = audit(page, "marker.html")
    assert blocking == [], "\n".join(blocking)


@pytest.mark.parametrize("language", ["de", "en"])
def test_guide_marker_section(context, base_url, language):
    page, errors = open_marker(context, base_url, language=language, path="guides.html#marker")
    guide = page.locator("article#marker")
    guide.wait_for()
    text = guide.text_content()
    expected = {
        "de": ["Marker setzen", "Add Stream Marker", "/marker", "Screenshot von Ausgabe erstellen",
               "Stream Deck", "VODs", "Clip-Länge wählen", "„SGE 90“", "bis zu 3 Minuten",
               "Und danach: fertige Clips", "„Als Datei speichern“", "TwitchDownloader",
               "Kommandozeile", "eigenem Server"],
        "en": ["Setting stream markers", "Add Stream Marker", "/marker", "Screenshot Output",
               "Stream Deck", "VODs", "Choosing the clip length", "“SGE 90”", "up to 3 minutes",
               "And then: finished clips", "“Save as file”", "TwitchDownloader", "command line",
               "our own server"],
    }[language]
    for part in expected:
        assert part in text, part
    assert guide.locator('a.guide-link[href="marker.html"]').count() == 1
    sources = guide.locator(".guide-sources a").evaluate_all("els => els.map(e => e.href)")
    assert any(s.startswith("https://help.twitch.tv/") for s in sources)
    assert any(s.startswith("https://dev.twitch.tv/") for s in sources)
    assert any(s.startswith("https://support.google.com/youtube/") for s in sources)
    assert errors == []


# ---------- Clip-Länge ----------

def length_choice(page) -> str:
    return page.evaluate("document.querySelector('input[name=\"mk-length\"]:checked').value")


def test_clip_length_default_is_one_minute_and_visible(context, base_url):
    page, errors = open_marker(context, base_url)
    box = page.locator("#mk-length")
    assert box.is_visible()
    assert box.locator("legend").text_content().strip() == "Clip-Länge"
    labels = [text.strip() for text in box.locator(".mk-segment span").all_text_contents()]
    assert labels == ["30 s", "1 min", "1:30", "2 min", "5 min"]
    assert length_choice(page) == "60" and status(page)["length"] == 60
    # Die Auswahl liegt vor dem Knopf „Marker setzen“
    assert page.evaluate("document.getElementById('mk-length').compareDocumentPosition("
                         "document.getElementById('mk-set')) & Node.DOCUMENT_POSITION_FOLLOWING")
    assert page.evaluate("localStorage.getItem('sge-marker-length')") is None
    assert "YouTube Shorts dürfen höchstens 3 Minuten" in page.locator("#mk-length").text_content()
    assert errors == []


@pytest.mark.parametrize(("label", "seconds"), [("30 s", 30), ("1:30", 90), ("2 min", 120), ("5 min", 300)])
def test_chosen_length_is_saved_and_sent_with_button(context, base_url, label, seconds):
    twitch = TwitchFake(context, position=65)
    seed_token(context)
    page, errors = open_marker(context, base_url)
    wait_status(page, twitch=True, live=True)
    page.locator(".mk-segment", has_text=label).click()
    wait_status(page, length=seconds)
    assert page.evaluate("localStorage.getItem('sge-marker-length')") == str(seconds)
    page.click("#mk-set")
    text = feedback(page, "set")
    assert twitch.markers == [{"user_id": "4711", "description": f"SGE {seconds}"}]
    pretty = {30: "30 s", 90: "1:30 min", 120: "2 min", 300: "5 min"}[seconds]
    assert text.endswith(f"Clip-Länge {pretty}")
    assert f"Clip-Länge {pretty}" in page.locator("#mk-log .mk-log-item").first.text_content()
    log = json.loads(page.evaluate("localStorage.getItem('sge-marker-log')"))
    assert log[0]["length"] == seconds
    # Nach dem Neuladen ist die Wahl noch da
    page.reload(wait_until="load")
    assert length_choice(page) == str(seconds)
    assert errors == []


def test_chosen_length_applies_to_obs_hotkey(context, base_url):
    obs = ObsFake(context)
    twitch = TwitchFake(context)
    seed_token(context)
    page, errors = open_marker(context, base_url)
    connect_obs(page)
    wait_status(page, obs="on", live=True, twitch=True)
    page.locator(".mk-segment", has_text="5 min").click()
    wait_status(page, length=300)
    obs.screenshot()
    feedback(page, "set")
    assert twitch.markers == [{"user_id": "4711", "description": "SGE 300"}]
    assert len(twitch.markers[0]["description"]) <= 140
    assert errors == []


def test_keyboard_selects_length(context, base_url):
    page, _ = open_marker(context, base_url)
    page.focus('input[name="mk-length"][value="60"]')
    page.keyboard.press("ArrowRight")
    wait_status(page, length=90)
    assert page.evaluate("localStorage.getItem('sge-marker-length')") == "90"


@pytest.mark.parametrize("stored", ["45", "abc", "<img src=x onerror=window.__xss=1>", "", "3000", "90.5"])
def test_invalid_stored_length_falls_back_to_default(context, base_url, stored):
    twitch = TwitchFake(context)
    seed_token(context)
    context.add_init_script(f"localStorage.setItem('sge-marker-length', {json.dumps(stored)});")
    page, errors = open_marker(context, base_url)
    wait_status(page, twitch=True, live=True)
    assert length_choice(page) == "60"
    page.click("#mk-set")
    feedback(page, "set")
    assert twitch.markers[0]["description"] == "SGE 60"
    assert page.evaluate("window.__xss") is None and errors == []


def test_old_log_entries_without_length_still_show(context, base_url):
    context.add_init_script(
        "localStorage.setItem('sge-marker-log', JSON.stringify(["
        "{at: Date.now(), position: 125, source: 'obs'},"
        "{at: Date.now() - 1, position: 60, source: 'obs', length: 45}]));")
    page, errors = open_marker(context, base_url)
    page.wait_for_function("() => document.querySelectorAll('#mk-log .mk-log-item').length === 2")
    texts = page.locator("#mk-log .mk-log-item").all_text_contents()
    assert all("Clip-Länge" not in text for text in texts)
    assert errors == []


def test_length_choice_syncs_between_tabs(context, base_url):
    first, _ = open_marker(context, base_url)
    second = context.new_page()
    second.goto(f"{base_url}/marker.html", wait_until="load")
    first.locator(".mk-segment", has_text="2 min").click()
    second.wait_for_function("() => window.SGE_MARKER.status().length === 120")
    assert length_choice(second) == "120"


@pytest.mark.parametrize("width", [390, 360])
@pytest.mark.parametrize("language", ["de", "en"])
def test_length_segments_fit_on_phone(make_context, base_url, width, language):
    context = make_context(viewport={"width": width, "height": 844}, is_mobile=True, has_touch=True)
    page, errors = open_marker(context, base_url, language=language)
    page.locator("#mk-length").scroll_into_view_if_needed()
    boxes = page.locator(".mk-segment span").evaluate_all(
        "els => els.map(e => { const r = e.getBoundingClientRect();"
        " return {l: r.left, r: r.right, t: r.top, h: r.height, sw: e.scrollWidth, cw: e.clientWidth}; })")
    assert len({round(b["t"]) for b in boxes}) == 1, boxes  # alle in einer Zeile
    assert all(b["sw"] <= b["cw"] for b in boxes), boxes  # nichts abgeschnitten
    assert all(b["h"] >= 40 for b in boxes), boxes  # groß genug zum Tippen
    page.locator(".mk-segment", has_text="1:30").tap()
    wait_status(page, length=90)
    widths = page.evaluate("({ s: document.documentElement.scrollWidth, c: document.documentElement.clientWidth })")
    assert widths["s"] <= widths["c"], widths
    title = page.locator("#mk-length legend").text_content().strip()
    assert title == ("Clip-Länge" if language == "de" else "Clip length")
    assert errors == []


@pytest.mark.parametrize("language", ["de", "en"])
def test_axe_length_choice(make_context, base_url, language):
    context = make_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    TwitchFake(context)
    seed_token(context)
    page, _ = open_marker(context, base_url, language=language)
    wait_status(page, twitch=True, live=True)
    page.locator(".mk-segment", has_text="5 min").click()
    page.click("#mk-set")
    feedback(page, "set")
    blocking, _ = audit(page, "marker.html")
    assert blocking == [], "\n".join(blocking)


# ---------- Als Datei speichern (für make-clips --marks-file) ----------

def set_marker_by_button(page, twitch):
    page.click("#mk-set")
    feedback(page, "set")
    return len(twitch.markers)


def download_export(page) -> tuple[str, dict]:
    with page.expect_download() as info:
        page.click("#mk-export-btn")
    download = info.value
    text = Path(download.path()).read_text(encoding="utf-8")
    return download.suggested_filename, text


def test_export_hidden_without_markers(context, base_url):
    page, errors = open_marker(context, base_url)
    page.wait_for_function("() => document.querySelector('#mk-log .mk-log-empty')")
    assert page.locator("#mk-export").is_hidden()
    assert errors == []


def test_export_file_has_markers_and_no_token(context, base_url):
    twitch = TwitchFake(context, position=192)
    seed_token(context)
    # Ein früherer Marker von heute (ohne Stream-Angaben) und einer ohne Stelle
    context.add_init_script(
        "if (!sessionStorage.getItem('__mkLog')) { const now = Date.now();"
        " localStorage.setItem('sge-marker-log', JSON.stringify(["
        "  {at: now - 60000, position: 75, source: 'obs', length: 90},"
        "  {at: now - 50000, position: null, source: 'button', length: 60}]));"
        " sessionStorage.setItem('__mkLog', '1'); }")
    page, errors = open_marker(context, base_url)
    wait_status(page, twitch=True, live=True)
    assert page.locator("#mk-export").is_visible()
    assert set_marker_by_button(page, twitch) == 1
    name, text = download_export(page)
    assert re.fullmatch(r"sge-marker-\d{4}-\d{2}-\d{2}\.json", name)
    assert TOKEN not in text and "token" not in text.lower() and "password" not in text.lower()
    data = json.loads(text)
    assert data["format"] == "sge-marker-datei" and data["version"] == 1
    assert data["channel"] == "anna_tv"
    assert [s["started_at"] for s in data["streams"]] == ["2026-12-23T17:00:00Z", None]
    live, earlier = data["streams"]
    assert live["game"] == "VALORANT"
    assert [(m["position_seconds"], m["clip_seconds"], m["source"]) for m in live["markers"]] == [
        (192, 60, "button")]
    assert [(m["position_seconds"], m["clip_seconds"]) for m in earlier["markers"]] == [(75, 90)]
    assert re.fullmatch(r"\d{2}:\d{2}:\d{2}", live["markers"][0]["time_local"])
    assert page.locator("#mk-export-status").text_content() == "Datei gespeichert."
    assert errors == []


def test_export_game_name_from_twitch_is_text(context, base_url):
    twitch = TwitchFake(context, game=XSS, started_at="kein Datum")
    seed_token(context)
    page, errors = open_marker(context, base_url)
    wait_status(page, twitch=True, live=True)
    set_marker_by_button(page, twitch)
    _, text = download_export(page)
    stream = json.loads(text)["streams"][0]
    assert stream["started_at"] is None and stream["game"] == XSS[:80]
    assert page.evaluate("window.__xss") is None and errors == []


def test_export_in_english(context, base_url):
    twitch = TwitchFake(context)
    seed_token(context)
    page, errors = open_marker(context, base_url, language="en")
    wait_status(page, twitch=True, live=True)
    set_marker_by_button(page, twitch)
    box = page.locator("#mk-export")
    assert page.locator("#mk-export-btn").text_content().strip() == "Save as file"
    download_export(page)
    assert page.locator("#mk-export-status").text_content() == "File saved."
    text = box.inner_text()
    assert "turns every marker into a finished clip" in text and "no access key" in text
    for german in ["Datei", "Für den", "Zugangsschlüssel", "gespeichert"]:
        assert german not in text, german
    page.select_option("[data-sge-language]", "de")
    assert page.locator("#mk-export-status").text_content() == "Datei gespeichert."
    assert errors == []


@pytest.mark.parametrize("width", [390, 360])
@pytest.mark.parametrize("language", ["de", "en"])
def test_export_fits_on_phone(make_context, base_url, width, language):
    context = make_context(viewport={"width": width, "height": 844}, is_mobile=True, has_touch=True)
    twitch = TwitchFake(context)
    seed_token(context)
    page, errors = open_marker(context, base_url, language=language)
    wait_status(page, twitch=True, live=True)
    set_marker_by_button(page, twitch)
    button = page.locator("#mk-export-btn")
    button.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    box = button.bounding_box()
    assert box and box["x"] >= 0 and box["x"] + box["width"] <= width
    widths = page.evaluate("({ s: document.documentElement.scrollWidth,"
                           " c: document.documentElement.clientWidth })")
    assert widths["s"] <= widths["c"], widths
    assert errors == []


@pytest.mark.parametrize("language", ["de", "en"])
def test_axe_export(make_context, base_url, language):
    context = make_context(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
    twitch = TwitchFake(context)
    seed_token(context)
    page, _ = open_marker(context, base_url, language=language)
    wait_status(page, twitch=True, live=True)
    set_marker_by_button(page, twitch)
    download_export(page)
    blocking, _ = audit(page, "marker.html")
    assert blocking == [], "\n".join(blocking)
