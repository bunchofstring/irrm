"""Pacific clock, session times and Close.

Sources: tasks/irrm-check-procedure.md (regular hours 06:30 to Close, the
end-of-day window Close - 10 min to Close, no new positions from Close - 10 min),
tasks/irrm-check.md (`Close: HH:MM PT` in the sub-agent prompt).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

PT = ZoneInfo("America/Los_Angeles")
UTC = timezone.utc
OPEN_MIN = 6 * 60 + 30          # 06:30 PT
REGULAR_CLOSE_MIN = 13 * 60     # 13:00 PT
EOD_OFFSET_MIN = 10             # 12:50 on a regular day = Close - 10 min


def parse_ts(s) -> datetime:
    """Parse an ISO timestamp (any precision, 'Z' or offset) to aware UTC."""
    if isinstance(s, datetime):
        return s.astimezone(UTC) if s.tzinfo else s.replace(tzinfo=UTC)
    s = str(s).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    # trim fractional seconds beyond microseconds (Robinhood gives nanoseconds)
    if "." in s:
        head, rest = s.split(".", 1)
        frac = ""
        i = 0
        while i < len(rest) and rest[i].isdigit():
            frac += rest[i]
            i += 1
        s = head + "." + (frac[:6] or "0") + rest[i:]
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_pt(dt: datetime) -> datetime:
    return dt.astimezone(PT)


def pt_date(dt: datetime) -> date:
    return to_pt(dt).date()


def minute_of_day(dt: datetime) -> int:
    p = to_pt(dt)
    return p.hour * 60 + p.minute


def hhmm(dt: datetime) -> str:
    return to_pt(dt).strftime("%H:%M")


def parse_hhmm(s: str) -> int:
    s = s.strip().upper().replace("PT", "").strip()
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def fmt_min(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def at_pt(d: date, minute: int) -> datetime:
    return datetime.combine(d, time(minute // 60, minute % 60), tzinfo=PT).astimezone(UTC)


def floor_minutes(dt: datetime, n: int) -> datetime:
    dt = dt.astimezone(UTC).replace(second=0, microsecond=0)
    return dt - timedelta(minutes=dt.minute % n)


class Session:
    """One trading day as seen by a check at `now`."""

    def __init__(self, now: datetime, close_min: int):
        self.now = now.astimezone(UTC)
        self.today = pt_date(self.now)
        self.minute = minute_of_day(self.now)
        self.close_min = close_min
        self.eod_min = close_min - EOD_OFFSET_MIN
        self.half_day = close_min < REGULAR_CLOSE_MIN
        self.open_dt = at_pt(self.today, OPEN_MIN)
        self.close_dt = at_pt(self.today, close_min)

    @property
    def in_hours(self) -> bool:
        return OPEN_MIN <= self.minute < self.close_min

    @property
    def eod(self) -> bool:
        """End-of-day check: from Close - 10 min (end-of-day.md, procedure)."""
        return self.minute >= self.eod_min

    def label(self) -> str:
        return hhmm(self.now)
