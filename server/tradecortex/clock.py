"""Time source. Everything stores time as epoch milliseconds (UTC), like ccxt."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

MINUTE = 60_000
HOUR = 60 * MINUTE
DAY = 24 * HOUR


class Clock:
    def now_ms(self) -> int:
        return int(time.time() * 1000)


class FakeClock(Clock):
    """Test clock: time moves only when the test says so."""

    def __init__(self, start_ms: int = 1_796_000_000_000) -> None:
        self.t = start_ms

    def now_ms(self) -> int:
        return self.t

    def advance(self, ms: int) -> None:
        self.t += ms


def utc_day(ms: int) -> str:
    """'YYYY-MM-DD' of the UTC day containing ms."""
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d")


def next_midnight_ms(ms: int, tz: str) -> int:
    """First midnight strictly after ms in the given time zone (for daily quota resets)."""
    zone = ZoneInfo(tz)
    local = datetime.fromtimestamp(ms / 1000, zone)
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(midnight.timestamp() * 1000)
