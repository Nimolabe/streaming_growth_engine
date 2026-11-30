"""Kommandozeile: ``python -m streaming_agents.community collect|weekly|check``.

- ``collect``: eine Stichprobe (der Workflow ruft das alle 15 Minuten auf).
- ``weekly [--week 2026-W48]``: Wochenauswertung (montags für die beendete Woche).
- ``check LOGIN …``: echter Test von Get Users, Get Streams und Get Videos ohne Datenbank;
  gibt nur Zahlen aus und speichert nichts.

Zugangsdaten nur über Umgebungsvariablen: ``TWITCH_CLIENT_ID``, ``TWITCH_CLIENT_SECRET``,
``FIREBASE_SERVICE_ACCOUNT`` (optional ``FIREBASE_DATABASE_URL``). Mit
``--skip-without-secrets`` endet der Befehl ohne Fehler, wenn sie fehlen (für den Workflow).
"""
import argparse
import os
import sys
from datetime import UTC, datetime, timedelta

from ..clip_hunter.twitch_api import HelixClient, TwitchApiError
from .jobs import collect, weekly
from .store import FirebaseRestStore, StoreError
from .twitch import RetryingClient, live_streams, past_broadcasts

SECRETS = ("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET", "FIREBASE_SERVICE_ACCOUNT")


def missing_secrets(names=SECRETS) -> list[str]:
    return [name for name in names if not os.environ.get(name, "").strip()]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m streaming_agents.community",
                                     description="Twitch-Zahlen der Community sammeln.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("collect", "Eine Stichprobe (Get Streams)"),
                       ("weekly", "Wochenauswertung (Get Videos + Stichproben)")):
        cmd = sub.add_parser(name, help=text)
        cmd.add_argument("--skip-without-secrets", action="store_true",
                         help="Ohne Zugangsdaten freundlich beenden (Exit-Code 0)")
        if name == "weekly":
            cmd.add_argument("--week", help="ISO-Woche, z. B. 2026-W48 (Standard: letzte Woche)")
    check = sub.add_parser("check", help="Echter Twitch-Test ohne Datenbank (nur Ausgabe)")
    check.add_argument("logins", nargs="+", help="Öffentliche Twitch-Kanäle (Login-Namen)")
    return parser


def run_check(client, logins: list[str]) -> list[str]:
    logins = [login.strip().lower() for login in logins if login.strip()][:10]
    users = client.get("users", [("login", login) for login in logins]).get("data") or []
    lines = [f"Get Users: {len(users)} von {len(logins)} Kanälen gefunden."]
    ids = {str(u.get("id")): str(u.get("login")) for u in users if u.get("id")}
    streams = live_streams(client, ids)
    lines.append(f"Get Streams: {len(streams)} live.")
    for twitch_id, stream in streams.items():
        lines.append(f"  {ids[twitch_id]}: {stream.viewers} Zuschauer, {stream.game_name}")
    now = datetime.now(UTC)
    for twitch_id, login in ids.items():
        vods = past_broadcasts(client, twitch_id, now - timedelta(days=7), now)
        hours = sum(v.duration_seconds for v in vods) / 3600
        lines.append(f"Get Videos {login}: {len(vods)} VODs in 7 Tagen, {hours:.1f} Stunden.")
    lines.append(f"Anfragen an Twitch: {getattr(client, 'requests', '?')}")
    return lines


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    needed = SECRETS[:2] if args.command == "check" else SECRETS
    missing = missing_secrets(needed)
    if missing:
        text = ("Zugangsdaten fehlen: " + ", ".join(missing) + ". Anleitung: "
                "agents/docs/community.md.")
        if getattr(args, "skip_without_secrets", False):
            print(f"Übersprungen – {text}")
            return 0
        print(text, file=sys.stderr)
        return 2
    try:
        client = RetryingClient(HelixClient.from_env())
        if args.command == "check":
            for line in run_check(client, args.logins):
                print(line)
            return 0
        store = FirebaseRestStore.from_env()
        if args.command == "collect":
            result = collect(store, client)
        else:
            result = weekly(store, client, week=args.week)
    except (TwitchApiError, StoreError, ValueError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    for line in result.lines():
        print(line)
    return 1 if result.errors and not result.written else 0
