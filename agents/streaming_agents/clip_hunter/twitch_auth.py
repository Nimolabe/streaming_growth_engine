"""Anmeldung des Streamers bei Twitch (Device Code Flow) und Abruf seiner Stream-Marker.

Stream-Marker lassen sich laut Twitch-Doku nur mit einem *Nutzer*-Token lesen
(Get Stream Markers, Scope ``user:read:broadcast`` oder ``channel:manage:broadcast``; der
Nutzer muss das Video besitzen oder Editor sein). Für Kommandozeilen-Programme bietet Twitch
den Device Code Grant Flow an (https://dev.twitch.tv/docs/authentication/getting-tokens-oauth/):

1. Das Programm fragt einen Code an (``POST /oauth2/device``),
2. der Streamer öffnet die angezeigte Adresse im Browser und bestätigt den Code,
3. das Programm holt das Token ab (``POST /oauth2/token`` mit
   ``grant_type=urn:ietf:params:oauth:grant-type:device_code``).

Für diesen Weg ohne Client-Secret muss die Twitch-App als **„Öffentlich“ (Public)** angelegt
sein. Tokens werden nie ausgegeben oder geloggt. Gespeichert wird nur auf ausdrücklichen
Wunsch (``--save``): das Erneuerungs-Token im eigenen Nutzerordner, nur für den eigenen
Benutzer lesbar – nie im Projektordner.
"""
import json
import os
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .twitch_api import HELIX_URL, TwitchApiError, parse_video_id

DEVICE_URL = "https://id.twitch.tv/oauth2/device"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"
VALIDATE_URL = "https://id.twitch.tv/oauth2/validate"
REVOKE_URL = "https://id.twitch.tv/oauth2/revoke"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
# Nur lesen: reicht für Get Stream Markers.
MARKER_SCOPE = "user:read:broadcast"
READ_SCOPES = {"user:read:broadcast", "channel:manage:broadcast"}


class TwitchLoginRequired(TwitchApiError):
    """Keine (gültige) Anmeldung vorhanden – Stream-Marker werden übersprungen."""


@dataclass(frozen=True)
class DeviceCode:
    device_code: str
    user_code: str
    verification_uri: str
    expires_in: int
    interval: int


@dataclass
class UserToken:
    access_token: str
    refresh_token: str | None
    expires_at: float
    scopes: list[str]
    login: str = ""
    user_id: str = ""

    def __repr__(self) -> str:  # Tokens nie versehentlich ausgeben
        return f"UserToken(login={self.login!r}, scopes={self.scopes!r})"


def device_client_id() -> str:
    """Client-ID der öffentlichen Twitch-App (kein Geheimnis)."""
    value = (os.environ.get("SGE_TWITCH_DEVICE_CLIENT_ID")
             or os.environ.get("TWITCH_CLIENT_ID") or "").strip()
    if not value:
        raise TwitchLoginRequired(
            "Für die Anmeldung wird die Client-ID einer öffentlichen Twitch-App benötigt "
            "(SGE_TWITCH_DEVICE_CLIENT_ID oder TWITCH_CLIENT_ID).")
    return value


def login_file() -> Path:
    """Ort der optional gespeicherten Anmeldung – immer außerhalb des Projekts."""
    override = os.environ.get("SGE_TWITCH_LOGIN_FILE", "").strip()
    if override:
        return Path(override).expanduser()
    base = os.environ.get("APPDATA") or os.environ.get("XDG_CONFIG_HOME") or str(
        Path.home() / ".config")
    return Path(base) / "streaming-growth-engine" / "twitch-login.json"


class TwitchUserAuth:
    def __init__(self, client_id: str, *, opener: Callable[..., object] = urlopen,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.time, timeout: float = 20):
        self.client_id = client_id
        self._open = opener
        self._sleep = sleep
        self._clock = clock
        self._timeout = timeout

    # ---------- HTTP ----------
    def _call(self, request: Request) -> tuple[int, dict]:
        try:
            with self._open(request, timeout=self._timeout) as response:
                body = response.read().decode("utf-8")
                return 200, json.loads(body) if body.strip() else {}
        except HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8") or "{}")
            except (ValueError, OSError, AttributeError):
                payload = {}
            return exc.code, payload if isinstance(payload, dict) else {}
        except (URLError, TimeoutError, OSError) as exc:
            raise TwitchApiError(f"Twitch nicht erreichbar ({type(exc).__name__}).") from None
        except json.JSONDecodeError:
            raise TwitchApiError("Unerwartete Antwort von Twitch.") from None

    def _post(self, url: str, fields: dict[str, str]) -> tuple[int, dict]:
        return self._call(Request(url, data=urlencode(fields).encode(), method="POST",
                                  headers={"Content-Type": "application/x-www-form-urlencoded"}))

    # ---------- Device Code Flow ----------
    def start(self, scopes: str = MARKER_SCOPE) -> DeviceCode:
        status, payload = self._post(DEVICE_URL, {"client_id": self.client_id,
                                                  "scopes": scopes})
        if status != 200:
            raise TwitchApiError(
                "Twitch hat die Anmeldung abgelehnt (HTTP "
                f"{status}). Ist die Twitch-App als „Öffentlich“ (Public) angelegt?")
        try:
            return DeviceCode(device_code=str(payload["device_code"]),
                              user_code=str(payload["user_code"]),
                              verification_uri=str(payload["verification_uri"]),
                              expires_in=int(payload.get("expires_in") or 1800),
                              interval=max(1, int(payload.get("interval") or 5)))
        except (KeyError, TypeError, ValueError):
            raise TwitchApiError("Unerwartete Antwort von Twitch (Device Code).") from None

    def wait_for_token(self, code: DeviceCode, scopes: str = MARKER_SCOPE) -> UserToken:
        """Fragt im angegebenen Abstand nach, bis der Streamer bestätigt hat."""
        deadline = self._clock() + code.expires_in
        interval = code.interval
        while self._clock() < deadline:
            self._sleep(interval)
            status, payload = self._post(TOKEN_URL, {
                "client_id": self.client_id, "scopes": scopes,
                "device_code": code.device_code, "grant_type": DEVICE_GRANT})
            if status == 200:
                return self._token(payload)
            message = str(payload.get("message") or payload.get("error") or "").casefold()
            if "authorization_pending" in message:
                continue
            if "slow_down" in message:
                interval += 5
                continue
            if "denied" in message:
                raise TwitchApiError("Die Anmeldung wurde im Browser abgelehnt.")
            if "invalid device code" in message or "expired" in message:
                raise TwitchApiError("Der Code ist abgelaufen; bitte neu anmelden.")
            raise TwitchApiError(f"Anmeldung fehlgeschlagen (HTTP {status}).")
        raise TwitchApiError("Der Code ist abgelaufen; bitte neu anmelden.")

    def refresh(self, refresh_token: str) -> UserToken:
        """Öffentliche Clients erneuern ohne Secret; das Erneuerungs-Token gilt nur einmal."""
        status, payload = self._post(TOKEN_URL, {
            "client_id": self.client_id, "grant_type": "refresh_token",
            "refresh_token": refresh_token})
        if status != 200:
            raise TwitchLoginRequired(
                "Die gespeicherte Twitch-Anmeldung ist abgelaufen; bitte neu anmelden "
                "(twitch-login).")
        return self._token(payload)

    def _token(self, payload: dict) -> UserToken:
        token = payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise TwitchApiError("Twitch hat kein Zugriffstoken geliefert.")
        scopes = payload.get("scope") or []
        if isinstance(scopes, str):
            scopes = scopes.split()
        refresh = payload.get("refresh_token")
        return UserToken(access_token=token,
                         refresh_token=refresh if isinstance(refresh, str) and refresh else None,
                         expires_at=self._clock() + float(payload.get("expires_in") or 0),
                         scopes=[str(scope) for scope in scopes])

    def validate(self, token: UserToken) -> UserToken:
        """Prüft das Token (Twitch verlangt das beim Start) und liefert Login und Nutzer-ID."""
        status, payload = self._call(Request(VALIDATE_URL, headers={
            "Authorization": f"OAuth {token.access_token}"}))
        if status != 200:
            raise TwitchLoginRequired("Die Twitch-Anmeldung ist nicht (mehr) gültig.")
        if payload.get("client_id") and payload["client_id"] != self.client_id:
            raise TwitchLoginRequired("Das Token gehört zu einer anderen Twitch-App.")
        token.login = str(payload.get("login") or "")
        token.user_id = str(payload.get("user_id") or "")
        token.scopes = [str(scope) for scope in payload.get("scopes") or token.scopes]
        return token

    def revoke(self, token: str) -> bool:
        status, _ = self._post(REVOKE_URL, {"client_id": self.client_id, "token": token})
        return status == 200

    # ---------- Stream-Marker ----------
    def get_stream_markers(self, token: UserToken, video_id: str,
                           max_pages: int = 20) -> list[dict]:
        """Marker eines VODs (Get Stream Markers mit ``video_id``), aufsteigend nach Position."""
        if not READ_SCOPES & set(token.scopes):
            raise TwitchLoginRequired(
                "Der Anmeldung fehlt die Berechtigung user:read:broadcast; bitte neu anmelden.")
        video_id = parse_video_id(video_id)
        markers: list[dict] = []
        cursor = None
        for _ in range(max_pages):
            params = [("video_id", video_id), ("first", "100")]
            if cursor:
                params.append(("after", cursor))
            status, payload = self._call(Request(
                f"{HELIX_URL}/streams/markers?{urlencode(params)}", headers={
                    "Authorization": f"Bearer {token.access_token}",
                    "Client-Id": self.client_id}))
            if status == 401:
                raise TwitchLoginRequired("Die Twitch-Anmeldung ist abgelaufen; bitte neu "
                                          "anmelden (twitch-login).")
            if status == 403:
                raise TwitchApiError(
                    "Twitch gibt die Marker nicht heraus: Nur der Streamer selbst oder seine "
                    "Editoren dürfen sie lesen.")
            if status == 404:
                return []  # Video ohne Marker oder nicht gefunden
            if status != 200:
                raise TwitchApiError(f"Twitch-API-Fehler (HTTP {status}).")
            for user in payload.get("data") or []:
                for video in user.get("videos") or []:
                    if str(video.get("video_id")) != video_id:
                        continue
                    for marker in video.get("markers") or []:
                        if isinstance(marker, dict):
                            markers.append({
                                "id": str(marker.get("id", "")),
                                "created_at": str(marker.get("created_at", "")),
                                "description": str(marker.get("description") or "")[:140],
                                "position_seconds": marker.get("position_seconds"),
                            })
            cursor = (payload.get("pagination") or {}).get("cursor")
            if not cursor:
                break
        return sorted(markers, key=lambda item: float(item.get("position_seconds") or 0))


# ---------- gespeicherte Anmeldung ----------
def save_login(token: UserToken, client_id: str, path: Path | None = None) -> Path:
    """Speichert nur das Erneuerungs-Token (kein Zugriffstoken), nur für den eigenen Benutzer."""
    if not token.refresh_token:
        raise TwitchApiError("Twitch hat kein Erneuerungs-Token geliefert; Speichern nicht möglich.")
    target = path or login_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps({"client_id": client_id, "login": token.login, "user_id": token.user_id,
                       "scopes": token.scopes, "refresh_token": token.refresh_token,
                       "saved_at": int(time.time())}, indent=2)
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(data + "\n")
    try:
        os.chmod(target, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    return target


def read_login(path: Path | None = None) -> dict | None:
    target = path or login_file()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("refresh_token"), str):
        return None
    return data


def delete_login(path: Path | None = None) -> bool:
    target = path or login_file()
    try:
        target.unlink()
        return True
    except FileNotFoundError:
        return False


def saved_token(auth: TwitchUserAuth, path: Path | None = None) -> UserToken:
    """Erneuert die gespeicherte Anmeldung. Das alte Erneuerungs-Token gilt danach nicht mehr,
    darum wird das neue sofort gespeichert."""
    data = read_login(path)
    if data is None:
        raise TwitchLoginRequired("Nicht bei Twitch angemeldet.")
    if data.get("client_id") and data["client_id"] != auth.client_id:
        raise TwitchLoginRequired("Die gespeicherte Anmeldung gehört zu einer anderen Twitch-App.")
    token = auth.validate(auth.refresh(data["refresh_token"]))
    save_login(token, auth.client_id, path)
    return token
