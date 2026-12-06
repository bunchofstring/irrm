"""Shared parts of the rule sets that use the daily indicators of irrm-indicators
(weak-close-swing, gap-fill-overshoot, support-sweep-swing, multi-day-stretch).
P is the latest completed 1-minute regular-hours close.
"""
from __future__ import annotations

from .base import RuleSet, Signal

M = 60


def _pct(x):
    return "n/a" if x is None else f"{x * 100:+.2f}%"


def _num(x, fmt):
    return "n/a" if x is None else format(x, fmt)


class _Daily(RuleSet):
    USES_DAILY = True
    EXTRA_STATE = ("last_entry_date",)

    def later_day(self, ctx, pos):
        return str(ctx.ses.today) > pos["entry_date"]

    def needs(self, ctx, st):
        n = set()
        pos = st.get("position")
        if pos is not None and pos.get("stop_order"):
            n |= {"quote", "1m"}
        if pos is None and self.in_buy_window(ctx, st):
            n |= {"quote", "1m", "day"}
        elif pos is not None and self.needs_while_holding(ctx, st, pos):
            n |= {"quote"} | self.holding_data
        return n

    holding_data = {"1m", "day"}

    def idle_reason(self, ctx, st):
        if st.get("position"):
            return "holding; no exit can apply at this check"
        if st.get("last_entry_date") == str(ctx.ses.today):
            return "already bought today"
        return "outside its buy window"

    def in_buy_window(self, ctx, st):
        return False

    def needs_while_holding(self, ctx, st, pos):
        return False

    def earnings_block(self, ctx, sym):
        e = ctx.earnings_today(sym)
        if e is None:
            return f"next {sym} report date not confirmed from a read-only source"
        if e:
            return f"today is a {sym} earnings report day"
        return None
