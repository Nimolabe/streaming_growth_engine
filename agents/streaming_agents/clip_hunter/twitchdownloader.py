"""Import von Chat-Dateien aus TwitchDownloader (Windows-App oder TwitchDownloaderCLI, JSON).

TwitchDownloader speichert den Chat eines VODs als eine JSON-Datei mit ``video.created_at``
(VOD-Start) und einer Liste ``comments``. Jeder Kommentar hat ``content_offset_seconds``
(Sekunden ab VOD-Beginn), den Absender (``commenter``) und die Nachricht (``message``).

Abos, Geschenk-Abos und Raids stehen in aktuellen Versionen (Datei-Format 1.4, geprüft am
09.12.2026 mit TwitchDownloaderCLI 1.56.6 an echten VODs) **nicht** als eigenes Feld in der
Datei, sondern als normaler Kommentartext der Systemmeldung, z. B.
„name subscribed with Prime. …“, „name is gifting 5 Tier 1 Subs to …'s community!“,
„name gifted a Tier 1 sub to other!“, „22 raiders from name have joined!“ oder
„name watched 5 consecutive streams and sparked a watch streak!“.
Bits stehen in ``message.bits_spent``. Ältere Dateien können ``user_notice_params``
mit ``msg-id`` enthalten; beides wird erkannt.

Klarnamen werden nicht übernommen: Nutzer werden wie beim Live-Mitschnitt mit einem
zufälligen, nicht gespeicherten Schlüssel pseudonymisiert.
"""
import gzip
import json
import re
from collections.abc import Callable, Collection, Iterable
from datetime import UTC, datetime
from pathlib import Path

from .chat_log import ChatLogError, read_chat_log
from .models import MAX_CHAT_MESSAGES, ChatLog, ChatLogHeader, ChatMessage, EventKind
from .twitch_irc import _USERNOTICE_KINDS, KNOWN_BOTS, Pseudonymizer

MAX_FILE_BYTES = 1_500_000_000
SOURCE = "twitchdownloader"

# Systemmeldungen von Twitch, wie TwitchDownloader sie als Kommentartext speichert.
# Nur am Anfang der Nachricht prüfen: „gifted“ mitten in einem Satz ist kein Alarm.
_NAME = r"[\w.\-]{1,40}"
_NOTICE_PATTERNS: tuple[tuple[EventKind, re.Pattern[str]], ...] = (
    ("raid", re.compile(r"^\d[\d,.]*\s+raiders?\s+from\s+" + _NAME + r"\s+ha(ve|s)\s+joined",
                        re.IGNORECASE)),
    ("gift", re.compile(r"^(an\s+anonymous\s+(user|gifter)|anonymous|" + _NAME + r")\s+"
                        r"(is\s+gifting\s+\d+|gifted\s+(a|an|\d+)\b.*\bsubs?\b|"
                        r"gifted\s+\d+\s+months?\s+of)", re.IGNORECASE)),
    ("gift", re.compile(r"^" + _NAME + r"\s+is\s+(continuing\s+the\s+gift\s+sub|"
                        r"paying\s+forward\s+the\s+gift)", re.IGNORECASE)),
    ("sub", re.compile(r"^" + _NAME + r"\s+(subscribed\s+(with\s+prime|at\s+tier\s+\d)|"
                       r"converted\s+from\s+a\s+prime\s+sub|"
                       r"is\s+continuing\s+the\s+(prime\s+)?sub)", re.IGNORECASE)),
    ("announcement", re.compile(r"^announcement\b", re.IGNORECASE)),
    # Zuschauer-Meilenstein (Twitch „Watch Streak“), kein Stream-Moment
    ("event", re.compile(r"^" + _NAME + r"\s+watched\s+\d+\s+consecutive\s+streams",
                         re.IGNORECASE)),
)


def notice_kind(text: str) -> EventKind | None:
    """Erkennt eine als Text gespeicherte Twitch-Systemmeldung (Abo, Geschenk, Raid)."""
    stripped = text.strip()
    for kind, pattern in _NOTICE_PATTERNS:
        if pattern.match(stripped):
            return kind
    return None


def looks_like_twitchdownloader(payload: object) -> bool:
    return (isinstance(payload, dict) and isinstance(payload.get("comments"), list)
            and isinstance(payload.get("video"), dict))


def _badges(message: dict) -> set[str]:
    badges = message.get("user_badges") or []
    if not isinstance(badges, list):
        return set()
    return {str(item.get("_id", "")) for item in badges if isinstance(item, dict)}


def _parse_time(value: object) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ChatLogError("Die TwitchDownloader-Datei enthält keine VOD-Startzeit "
                           "(video.created_at).")
    try:
        moment = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ChatLogError("Die VOD-Startzeit in der TwitchDownloader-Datei ist ungültig.") from exc
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment


def _channel(payload: dict) -> str:
    streamer = payload.get("streamer") or {}
    for value in (streamer.get("login"), streamer.get("name")):
        if isinstance(value, str) and value.strip():
            return value.strip().casefold()[:40]
    return "unbekannt"


def _own_notice(text: str, names: set[str]) -> bool:
    """Systemmeldungen nennen den Absender selbst (oder „anonymous“) in den ersten Wörtern.

    So zählt ein normaler Satz wie „lol gifted a sub to me“ nicht als Alarm.
    """
    words = {word.strip("!.,:@").casefold() for word in text.split()[:6]}
    return bool(words & names) or "anonymous" in words


def _kind(message: dict, text: str, names: set[str]) -> EventKind:
    params = message.get("user_notice_params") or {}
    if isinstance(params, dict) and params.get("msg-id"):
        return _USERNOTICE_KINDS.get(str(params["msg-id"]), "event")
    try:
        if int(message.get("bits_spent") or 0) > 0:
            return "cheer"
    except (TypeError, ValueError):
        pass
    kind = notice_kind(text)
    if kind is not None and _own_notice(text, names):
        return kind
    return "message"


def convert(payload: dict, *, pseudonymize: Callable[[str], str] | None = None,
            bot_names: Collection[str] = KNOWN_BOTS,
            extra_bot_names: Iterable[str] = ()) -> ChatLog:
    """Wandelt eine geladene TwitchDownloader-Datei in einen datensparsamen Chat-Mitschnitt."""
    if not looks_like_twitchdownloader(payload):
        raise ChatLogError("Das ist keine Chat-Datei von TwitchDownloader (JSON mit "
                           "„video“ und „comments“).")
    pseudonymize = pseudonymize or Pseudonymizer()
    bots = {name.casefold() for name in bot_names} | {
        name.strip().casefold() for name in extra_bot_names if name.strip()}
    video = payload["video"]
    started = _parse_time(video.get("created_at"))
    start_ts = started.timestamp()
    streamer_id = str((payload.get("streamer") or {}).get("id") or "")
    messages: list[ChatMessage] = []
    skipped = 0
    for item in payload["comments"]:
        if not isinstance(item, dict):
            skipped += 1
            continue
        commenter = item.get("commenter") or {}
        message = item.get("message") or {}
        if not isinstance(commenter, dict) or not isinstance(message, dict):
            skipped += 1
            continue
        try:
            offset = float(item["content_offset_seconds"])
        except (KeyError, TypeError, ValueError):
            skipped += 1
            continue
        login = str(commenter.get("name") or commenter.get("display_name") or "").casefold()
        identity = str(commenter.get("_id") or login)
        if not identity or offset < 0:
            skipped += 1
            continue
        text = str(message.get("body") or "")[:600]
        badges = _badges(message)
        messages.append(ChatMessage(
            ts=start_ts + offset,
            user=pseudonymize(identity),
            text=text,
            kind=_kind(message, text, {login, str(commenter.get("display_name") or "")
                                        .casefold()} - {""}),
            bot=login in bots or "bot-badge" in badges,
            mod="moderator" in badges,
            broadcaster="broadcaster" in badges or (bool(streamer_id)
                                                     and identity == streamer_id),
            subscriber=bool({"subscriber", "founder"} & badges),
        ))
        if len(messages) > MAX_CHAT_MESSAGES:
            raise ChatLogError(f"Der Chat ist zu groß (mehr als {MAX_CHAT_MESSAGES:,} "
                               "Nachrichten).")
    messages.sort(key=lambda entry: entry.ts)
    header = ChatLogHeader(channel=_channel(payload), started_at=start_ts, source=SOURCE)
    return ChatLog(header=header, messages=messages, skipped_lines=skipped)


def load_json(path: str | Path) -> object:
    source = Path(path)
    if not source.is_file():
        raise ChatLogError(f"Chat-Datei {source} wurde nicht gefunden.")
    if source.stat().st_size > MAX_FILE_BYTES:
        raise ChatLogError("Die Chat-Datei ist zu groß.")
    opener = gzip.open if source.suffix.casefold() == ".gz" else open
    try:
        with opener(source, "rt", encoding="utf-8-sig", errors="replace") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError, EOFError) as exc:
        raise ChatLogError(f"{source} ist keine lesbare JSON-Datei.") from exc


def read_twitchdownloader(path: str | Path, *, extra_bot_names: Iterable[str] = ()) -> ChatLog:
    return convert(load_json(path), extra_bot_names=extra_bot_names)


def load_chat_file(path: str | Path, *, extra_bot_names: Iterable[str] = ()) -> ChatLog:
    """Liest einen sge-chat-log-Mitschnitt (.jsonl) oder eine TwitchDownloader-Datei (.json)."""
    if is_twitchdownloader_file(path):
        return read_twitchdownloader(path, extra_bot_names=extra_bot_names)
    return read_chat_log(path)


def is_twitchdownloader_file(path: str | Path) -> bool:
    """Schneller Blick in den Dateianfang: JSON-Objekt statt sge-chat-log-Zeilen?"""
    source = Path(path)
    if source.suffix.casefold() == ".gz":
        return True
    try:
        with source.open("r", encoding="utf-8-sig", errors="replace") as handle:
            start = handle.read(4096)
    except OSError:
        return False
    first_line = start.split("\n", 1)[0]
    return '"sge-chat-log"' not in first_line and start.lstrip().startswith("{") and (
        '"FileInfo"' in start or '"streamer"' in start or '"comments"' in start
        or '"video"' in start)
