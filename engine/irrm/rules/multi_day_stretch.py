"""strategy/references/multi-day-stretch.md"""
from __future__ import annotations

from .base import Signal
from .daily_base import M, _Daily, _num, _pct


class MultiDayStretch(_Daily):
    ID = "multi-day-stretch"
    SOURCE = "strategy/references/multi-day-stretch.md"
    EOD = False                                   # "Does NOT apply"
    USES_EARNINGS = True

    def in_buy_window(self, ctx, st):
        # BUY rule 2: first check at or after 12:40 PT, before 12:50; none on half days
        return (not ctx.ses.half_day) and ctx.first_check_in(12 * M + 40, 12 * M + 50) \
            and st.get("last_entry_date") != str(ctx.ses.today)

    def needs_while_holding(self, ctx, st, pos):
        return self.later_day(ctx, pos)

    def buy(self, ctx, st):
        if ctx.ses.half_day:
            return None, "half day: no buy"
        if not ctx.first_check_in(12 * M + 40, 12 * M + 50):
            return None, "buy only at the first check from 12:40 (before 12:50)"
        if st.get("last_entry_date") == str(ctx.ses.today):          # BUY rule 3
            return None, "already bought today"
        block = self.earnings_block(ctx, st["symbol"])                # BUY rule 4
        if block:
            return None, f"no buy: {block}"
        d = ctx.dind(st["symbol"], required=("z18",))
        # BUY rule 5: Z18 now <= -1.50
        if not d["z18"] <= -1.50:
            return None, f"Z18 {d['z18']:.2f} > -1.50"
        return Signal("multi-day stretch entry",
                      pos_extra={"entry_date": str(ctx.ses.today), "entry_z18": round(d["z18"], 4)},
                      state_extra={"last_entry_date": str(ctx.ses.today)},
                      detail=f"Z18 {d['z18']:.2f} <= -1.50"), ""

    def other_exit(self, ctx, st, pos, bid):
        # SELL rule 1-2: only on a trading day after entry_date; first true of mean, time
        if not self.later_day(ctx, pos):
            return None
        d = ctx.dind(st["symbol"], required=("P", "sma5"))
        if d["P"] > d["sma5"]:
            return "mean", bid
        if ctx.sessions_after(st["symbol"], pos["entry_date"]) >= 5:
            return "time", bid
        return None

    def additions(self, ctx, st):
        d = ctx.dind_if_ready(st["symbol"])
        return f"Z18 now {_num(d.get('z18'), '.2f')}, SMA5 now ${_num(d.get('sma5'), '.2f')}"

    def pos_text(self, ctx, st, pos):
        return f", entry {pos.get('entry_date')}, exit > SMA5 or day 5"
