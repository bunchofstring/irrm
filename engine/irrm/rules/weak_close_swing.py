"""strategy/references/weak-close-swing.md"""
from __future__ import annotations

from .base import Signal
from .daily_base import M, _Daily, _num, _pct


class WeakCloseSwing(_Daily):
    ID = "weak-close-swing"
    SOURCE = "strategy/references/weak-close-swing.md"
    EOD = False                                   # "Does NOT apply"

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
        d = ctx.dind(st["symbol"], required=("rsi2", "ibs"))
        # BUY rule 4: RSI2 now < 25 AND IBS now <= 0.30
        if not (d["rsi2"] < 25 and d["ibs"] <= 0.30):
            return None, f"RSI2 {d['rsi2']:.1f}, IBS {d['ibs']:.2f}: no weak close"
        # BUY rule 5
        return Signal(f"weak-close signal RSI2 {d['rsi2']:.1f}, IBS {d['ibs']:.2f}",
                      pos_extra={"entry_date": str(ctx.ses.today), "entry_rsi2": round(d["rsi2"], 4),
                                 "entry_ibs": round(d["ibs"], 4)},
                      state_extra={"last_entry_date": str(ctx.ses.today)},
                      detail=f"RSI2 {d['rsi2']:.1f} < 25 and IBS {d['ibs']:.2f} <= 0.30"), ""

    def other_exit(self, ctx, st, pos, bid):
        # SELL rule 1-2: only on a trading day after entry_date; first true of above_sma3, time
        if not self.later_day(ctx, pos):
            return None
        d = ctx.dind(st["symbol"], required=("P", "sma3"))
        if d["P"] > d["sma3"]:
            return "above_sma3", bid
        if ctx.sessions_after(st["symbol"], pos["entry_date"]) >= 3:
            return "time", bid
        return None

    def additions(self, ctx, st):
        d = ctx.dind_if_ready(st["symbol"])
        return (f"RSI2 now {_num(d.get('rsi2'), '.1f')}, IBS now {_num(d.get('ibs'), '.2f')}, "
                f"SMA3 now ${_num(d.get('sma3'), '.2f')}")

    def pos_text(self, ctx, st, pos):
        return f", entry {pos.get('entry_date')}, exit > SMA3 or day 3"
