"""Zugriff auf die Firebase Realtime Database – für den Workflow per REST mit Dienstkonto.

Das Dienstkonto (JSON-Schlüssel aus der Firebase-Konsole) kommt aus der Umgebungsvariable
``FIREBASE_SERVICE_ACCOUNT`` (Inhalt der JSON-Datei, im Workflow ein GitHub-Secret). Es wird nie
ausgegeben oder gespeichert. Mit Dienstkonto gelten die Sicherheitsregeln nicht (Admin-Zugriff),
darum schreibt dieses Modul nur unter ``twitchStats`` und liest nur ``twitchLinks``/``twitchStats``.

Für Tests gibt es ``MemoryStore`` mit demselben Verhalten wie Firebase (leere Knoten
verschwinden, ``None`` löscht).
"""
import copy
import json
import os
from collections.abc import Callable
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

# Öffentlich, steht auch in js/firebase-config.js
DEFAULT_DATABASE_URL = "https://streaminggrowthengine-default-rtdb.europe-west1.firebasedatabase.app"
SCOPES = (
    "https://www.googleapis.com/auth/firebase.database",
    "https://www.googleapis.com/auth/userinfo.email",
)


class StoreError(RuntimeError):
    """Datenbankfehler ohne Zugangsdaten im Text."""


class Store(Protocol):
    def get(self, path: str) -> Any: ...
    def keys(self, path: str) -> list[str]: ...
    def update(self, path: str, values: dict[str, Any]) -> None: ...
    def delete(self, path: str) -> None: ...


def _parts(path: str) -> list[str]:
    parts = [p for p in path.split("/") if p]
    for part in parts:
        if any(c in part for c in ".#$[]") or part != part.strip():
            raise StoreError(f"Ungültiger Datenbank-Schlüssel: {part!r}")
    return parts


def _clean(value: Any) -> Any:
    """Wie Firebase: None und leere Objekte verschwinden."""
    if isinstance(value, dict):
        out = {k: _clean(v) for k, v in value.items()}
        out = {k: v for k, v in out.items() if v is not None}
        return out or None
    return value


class MemoryStore:
    def __init__(self, data: dict | None = None):
        self.data: dict = copy.deepcopy(data or {})
        self.writes: list[tuple[str, str]] = []  # (Art, Pfad) – für Tests

    def get(self, path: str) -> Any:
        node: Any = self.data
        for part in _parts(path):
            if not isinstance(node, dict) or part not in node:
                return None
            node = node[part]
        return copy.deepcopy(node)

    def keys(self, path: str) -> list[str]:
        node = self.get(path)
        return sorted(node) if isinstance(node, dict) else []

    def _set(self, parts: list[str], value: Any) -> None:
        value = _clean(copy.deepcopy(value))
        if not parts:
            self.data = value or {}
            return
        chain = [self.data]
        node = self.data
        for part in parts[:-1]:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
            chain.append(node)
        if value is None:
            node.pop(parts[-1], None)
        else:
            node[parts[-1]] = value
        for i in range(len(parts) - 2, -1, -1):
            if chain[i + 1]:
                break
            chain[i].pop(parts[i], None)

    def update(self, path: str, values: dict[str, Any]) -> None:
        self.writes.append(("update", path))
        base = _parts(path)
        for key, value in values.items():
            self._set(base + _parts(key), value)

    def delete(self, path: str) -> None:
        self.writes.append(("delete", path))
        self._set(_parts(path), None)


class FirebaseRestStore:
    """REST-Zugriff (``<url>/<pfad>.json``) mit OAuth-Token des Dienstkontos."""

    def __init__(self, database_url: str, token_provider: Callable[[], str], *,
                 opener: Callable[..., Any] = urlopen, timeout: float = 30):
        if not database_url.startswith("https://"):
            raise StoreError("Die Datenbank-Adresse muss mit https:// beginnen.")
        self._url = database_url.rstrip("/")
        self._token = token_provider
        self._open = opener
        self._timeout = timeout

    @classmethod
    def from_env(cls, **kwargs) -> "FirebaseRestStore":
        raw = os.environ.get("FIREBASE_SERVICE_ACCOUNT", "").strip()
        if not raw:
            raise StoreError("FIREBASE_SERVICE_ACCOUNT fehlt (Inhalt der JSON-Schlüsseldatei).")
        url = os.environ.get("FIREBASE_DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL
        return cls(url, service_account_token_provider(raw), **kwargs)

    def _request(self, method: str, path: str, body: Any = None,
                 params: dict[str, str] | None = None) -> Any:
        encoded = "/".join(quote(p, safe="") for p in _parts(path))
        url = f"{self._url}/{encoded}.json"
        if params:
            url += "?" + urlencode(params)
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {self._token()}",
            "Content-Type": "application/json",
        })
        try:
            with self._open(request, timeout=self._timeout) as response:
                text = response.read().decode("utf-8")
        except HTTPError as exc:
            if exc.code in (401, 403):
                raise StoreError("Firebase hat den Zugriff abgelehnt (Dienstkonto prüfen).") \
                    from None
            raise StoreError(f"Firebase-Fehler (HTTP {exc.code}).") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise StoreError(f"Firebase nicht erreichbar ({type(exc).__name__}).") from None
        try:
            return json.loads(text) if text else None
        except json.JSONDecodeError:
            raise StoreError("Unerwartete Antwort von Firebase.") from None

    def get(self, path: str) -> Any:
        return self._request("GET", path)

    def keys(self, path: str) -> list[str]:
        value = self._request("GET", path, params={"shallow": "true"})
        return sorted(value) if isinstance(value, dict) else []

    def update(self, path: str, values: dict[str, Any]) -> None:
        if values:
            self._request("PATCH", path, values)

    def delete(self, path: str) -> None:
        self._request("DELETE", path)


def service_account_token_provider(raw_json: str) -> Callable[[], str]:
    """OAuth-Zugriffstoken aus dem Dienstkonto (google-auth, Extra ``community``)."""
    try:
        info = json.loads(raw_json)
    except json.JSONDecodeError:
        raise StoreError("FIREBASE_SERVICE_ACCOUNT ist kein gültiges JSON.") from None
    if not isinstance(info, dict) or info.get("type") != "service_account":
        raise StoreError("FIREBASE_SERVICE_ACCOUNT ist kein Dienstkonto-Schlüssel.")
    try:
        from google.auth.transport.requests import Request as GoogleRequest
        from google.oauth2 import service_account
    except ImportError:
        raise StoreError('Bitte `pip install -e ".[community]"` ausführen (google-auth).') \
            from None
    credentials = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)

    def token() -> str:
        if not credentials.valid:
            try:
                credentials.refresh(GoogleRequest())
            except Exception as exc:  # noqa: BLE001 - Text kann Schlüsselteile enthalten
                raise StoreError(
                    f"Anmeldung mit dem Dienstkonto fehlgeschlagen ({type(exc).__name__})."
                ) from None
        return credentials.token

    return token
