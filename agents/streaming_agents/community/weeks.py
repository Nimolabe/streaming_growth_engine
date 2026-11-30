"""ISO-Wochen in deutscher Zeit (Europe/Berlin) – Schlüssel wie „2026-W49“.

Eine Woche beginnt Montag 00:00 Ortszeit und endet vor dem nächsten Montag 00:00. Sommer- und
Winterzeit regelt ``zoneinfo``. Unter Windows fehlt oft die IANA-Datenbank (Fallstrick 5):
dann hilft ``pip install tzdata`` (im Extra ``community`` für Windows enthalten).
"""
import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")


def berlin() -> ZoneInfo:
    try:
        return ZoneInfo("Europe/Berlin")
    except ZoneInfoNotFoundError as exc:  # pragma: no cover - nur ohne IANA-Datenbank
        raise RuntimeError("Zeitzone Europe/Berlin fehlt. Bitte `pip install tzdata`.") from exc


def local(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise ValueError("Zeitpunkt ohne Zeitzone")
    return moment.astimezone(berlin())


def week_key(moment: datetime) -> str:
    year, week, _ = local(moment).isocalendar()
    return f"{year}-W{week:02d}"


def weekday(moment: datetime) -> int:
    """1 = Montag … 7 = Sonntag (Ortszeit)."""
    return local(moment).isoweekday()


def parse_week(key: str) -> tuple[int, int]:
    match = WEEK_RE.fullmatch(key.strip())
    if not match:
        raise ValueError(f"Ungültige Woche „{key}“ (Format: 2026-W49).")
    year, week = int(match.group(1)), int(match.group(2))
    try:
        date.fromisocalendar(year, week, 1)
    except ValueError:
        raise ValueError(f"Die Woche „{key}“ gibt es nicht.") from None
    return year, week


def week_bounds(key: str) -> tuple[datetime, datetime]:
    """Beginn (inklusive) und Ende (exklusive) der Woche, in UTC."""
    year, week = parse_week(key)
    monday = date.fromisocalendar(year, week, 1)
    tz = berlin()
    start = datetime(monday.year, monday.month, monday.day, tzinfo=tz)
    nxt = monday + timedelta(days=7)
    end = datetime(nxt.year, nxt.month, nxt.day, tzinfo=tz)
    return start.astimezone(UTC), end.astimezone(UTC)


def shift_week(key: str, weeks: int) -> str:
    start, _ = week_bounds(key)
    # Mittag statt Mitternacht: robust gegen Sommer-/Winterzeit
    return week_key(start + timedelta(days=7 * weeks, hours=12))


def previous_weeks(key: str, count: int) -> list[str]:
    """Die ``count`` Wochen vor ``key``, die jüngste zuerst."""
    return [shift_week(key, -n) for n in range(1, count + 1)]
