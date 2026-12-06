"""Trading days from tasks/market-calendar.md (full holidays) plus weekends.
Used to find the session after an earnings report (earnings-day-purchase.md, "Reaction day")."""
from __future__ import annotations

import os
import re
from datetime import date, timedelta

MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}

_CACHE = {}


def holidays(repo: str) -> set:
    path = os.path.join(repo, "tasks", "market-calendar.md")
    if path in _CACHE:
        return _CACHE[path]
    out, years = set(), []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        sect = text.split("## Full holidays", 1)[-1].split("\n## ", 1)[0]
        for ln in sect.splitlines():
            cells = [c.strip() for c in ln.strip().strip("|").split("|")] if ln.strip().startswith("|") else []
            if cells and all(re.fullmatch(r"\d{4}", c) for c in cells):
                years = [int(c) for c in cells]
                continue
            for y, c in zip(years, cells):
                m = re.match(r"[A-Z][a-z]{2} ([A-Z][a-z]{2}) (\d{1,2})", c)
                if m:
                    out.add(date(y, MONTHS[m.group(1)], int(m.group(2))))
    _CACHE[path] = out
    return out


def is_trading_day(repo: str, d: date) -> bool:
    return d.weekday() < 5 and d not in holidays(repo)


def sessions_between(repo: str, a: date, b: date) -> int:
    """Trading days strictly between a and b."""
    n, d = 0, a + timedelta(days=1)
    while d < b:
        n += is_trading_day(repo, d)
        d += timedelta(days=1)
    return n
