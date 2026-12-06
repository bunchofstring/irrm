"""strategy/references/support-sweep-swing.md"""
from __future__ import annotations

from .base import Signal
from .daily_base import M, _Daily, _num, _pct


class SupportSweepSwing(_Daily):
    ID = "support-sweep-swing"
    SOURCE = "strategy/references/support-sweep-swing.md"
    EOD = False                                   # "Does NOT apply"
    USES_EARNINGS = True

    def in_buy_window(self, ctx, st):
        # BUY rule 2: checks from 06:34 through 07:30 PT
        return 6 * M + 34 <= ctx.ses.minute <= 7 * M + 30 and st.get("last_entry_date") != str(ctx.ses.today)

    holding_data = set()

    def needs_while_holding(self, ctx, st, pos):
        # SELL rule 2: only the 09:00 time exit on a later trading day (sells at the bid)
        return self.later_day(ctx, pos) and ctx.ses.minute >= 9 * M

    def buy(self, ctx, st):
        if not (6 * M + 34 <= ctx.ses.minute <= 7 * M + 30):
            return None, "buy window 06:34-07:30"
        if st.get("last_entry_date") == str(ctx.ses.today):          # BUY rule 3
            return None, "already bought today"
        block = self.earnings_block(ctx, st["symbol"])                # BUY rule 4
        if block:
            return None, f"no buy: {block}"
        d = ctx.dind(st["symbol"], required=("P", "low5"))
        # BUY rule 5: P < the 5-session low
        if not d["P"] < d["low5"]:
            return None, f"P ${d['P']:.2f} not below 5-session low ${d['low5']:.2f}"
        return Signal("support sweep entry",
                      pos_extra={"entry_date": str(ctx.ses.today), "low5": round(d["low5"], 6)},
                      state_extra={"last_entry_date": str(ctx.ses.today)},
                      detail=f"P ${d['P']:.2f} < 5-session low ${d['low5']:.2f}"), ""

    def other_exit(self, ctx, st, pos, bid):
        # SELL rule 2: on a trading day after entry_date, first check at or after 09:00 PT
        if self.later_day(ctx, pos) and ctx.ses.minute >= 9 * M:
            return "time", bid
        return None

    def additions(self, ctx, st):
        d = ctx.dind_if_ready(st["symbol"])
        if d.get("low5") is None or d.get("P") is None:
            return "5-session low n/a"
        return f"5-session low ${d['low5']:.2f} (P {(d['P'] / d['low5'] - 1) * 100:+.2f}% vs low)"

    def pos_text(self, ctx, st, pos):
        return f", entry {pos.get('entry_date')}, exit next session 09:00"
