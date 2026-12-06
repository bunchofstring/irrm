"""strategy/references/overnight-hold.md — buy 12:40-12:49, sell from 09:00 next trading day."""
from __future__ import annotations

from .base import RuleSet, Signal


class OvernightHold(RuleSet):
    ID = "overnight-hold"
    SOURCE = "strategy/references/overnight-hold.md"
    EOD = False                                  # "Does NOT apply"
    STOPS = False
    EXTRA_STATE = ("last_used_signal_bar",)

    def needs(self, ctx, st):
        pos = st.get("position")
        if pos:
            later = str(ctx.ses.today) > pos["entry_date"] and ctx.ses.minute >= 9 * 60
            return {"quote"} if later else set()
        in_window = (not ctx.ses.half_day) and 12 * 60 + 40 <= ctx.ses.minute <= 12 * 60 + 49
        return {"quote"} if in_window else set()

    def idle_reason(self, ctx, st):
        if st.get("position"):
            return "holding overnight, sell from 09:00 next trading day"
        return "buy window is 12:40-12:49" + (" (none on half days)" if ctx.ses.half_day else "")

    def buy(self, ctx, st):
        # BUY rule 2: a check between 12:40 and 12:49 PT inclusive; none on half days
        if ctx.ses.half_day:
            return None, "half day: no buy"
        if not (12 * 60 + 40 <= ctx.ses.minute <= 12 * 60 + 49):
            return None, "buy window is 12:40-12:49"
        # BUY rule 3: never reuse a signal bar (the latest completed 5-minute bar)
        bar_end = ctx.iso(ctx.latest_5m_end())
        if st.get("last_used_signal_bar") == bar_end:
            return None, "signal bar already used"
        # BUY rule 4: record entry_date and entry_bar_end, set last_used_signal_bar
        return Signal("overnight-hold entry",
                      pos_extra={"entry_date": str(ctx.ses.today), "entry_bar_end": bar_end},
                      state_extra={"last_used_signal_bar": bar_end},
                      detail="overnight-hold buy window 12:40-12:49"), ""

    def other_exit(self, ctx, st, pos, bid):
        # SELL rule 2: first check at or after 09:00 PT on a trading day after entry_date
        if str(ctx.ses.today) > pos["entry_date"] and ctx.ses.minute >= 9 * 60:
            return "morning_exit", bid
        return None

    def pos_text(self, ctx, st, pos):
        return f", entry {pos.get('entry_date')}, sell from 09:00 next day"
