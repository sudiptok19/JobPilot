"""Helpers shared by the collectors."""

from datetime import UTC, datetime


class BoardError(Exception):
    """A board couldn't be read (wrong name, timeouts). The message is shown to you."""


def to_utc(value: datetime) -> datetime:
    """Timezone-aware UTC (a value without a timezone is taken to be UTC)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def parse_iso(value: object) -> datetime | None:
    """'2026-11-19T12:12:23-05:00' -> UTC datetime; None if missing/invalid."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return to_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


def parse_epoch_ms(value: object) -> datetime | None:
    """Lever's createdAt: milliseconds since 1970 -> UTC datetime."""
    try:
        return datetime.fromtimestamp(int(value) / 1000, UTC)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
