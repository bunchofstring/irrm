"""strategy/references/earnings-day-purchase.md — "Earnings Day Purchase": opening-range
breakout on the first session after a confirmed earnings report."""
from __future__ import annotations

from datetime import date

from ..clock import OPEN_MIN, at_pt
from ..tradingdays import sessions_between
from .base import RuleSet, Signal

M = 60
OR_STARTS = [OPEN_MIN + 5 * i for i in range(6)]       # "Opening range": bars beginning 06:30-06:55


class EarningsDayPurchase(RuleSet):
    ID = "earnings-day-purchase"
    SOURCE = "strategy/references/earnings-day-purchase.md"
    EOD = False                                   # "Does NOT apply"
    STOPS = True
    EXTRA_STATE = ("last_entry_date",)
    USES_EARNINGS = True

    @staticmethod
    def window_end(ctx):
        # BUY rule 4: 07:00 <= t < 12:00 PT; on half days only before 09:00
        return 9 * M if ctx.ses.half_day else 12 * M

    def in_window(self, ctx):
        return 7 * M <= ctx.ses.minute < self.window_end(ctx)

    def needs(self, ctx, st):
        if st.get("position"):
            return {"quote", "1m"}                # the resting stop is tested at every check
        if st.get("last_entry_date") == str(ctx.ses.today) or not self.in_window(ctx):
            return set()
        state, _, _ = ctx.reaction(st["symbol"])
        return {"quote", "1m", "or5m"} if state == "yes" else set()

    def idle_reason(self, ctx, st):
        state, r, text = ctx.reaction(st["symbol"])
        if state == "unconfirmed" and r is not None:
            return f"{text}: no buy"
        if state != "yes":
            return text
        if st.get("last_entry_date") == str(ctx.ses.today):
            return "already bought on this reaction day"
        return f"{text}; buy window 07:00-{self.window_end(ctx) // M:02d}:00"

    def opening_range(self, ctx, sym):
        b = ctx.cache.frame(sym, "5m")
        if b.empty:
            return None
        starts = {at_pt(ctx.ses.today, m) for m in OR_STARTS}
        sel = b[[t in starts for t in b["t"]]]
        if len(sel) != 6:
            return None
        return float(sel["h"].max()), float(sel["l"].min())

    def buy(self, ctx, st):
        sym = st["symbol"]
        state, r, text = ctx.reaction(sym)                         # BUY rule 2
        if state != "yes":
            return None, text + ("" if state == "no" else ": do not buy")
        if st.get("last_entry_date") == str(ctx.ses.today):        # BUY rule 3
            return None, "already bought on this reaction day"
        if not self.in_window(ctx):                                 # BUY rule 4
            return None, f"buy window 07:00-{self.window_end(ctx) // M:02d}:00"
        orr = self.opening_range(ctx, sym)                          # BUY rule 5
        if orr is None:
            return None, "opening-range bars 06:30-06:55 incomplete: no buy"
        hi, lo = orr
        P = ctx.dind(sym, required=("P",))["P"]
        if not P > hi:                                              # BUY rule 6
            return None, f"P ${P:.2f} not above OR high ${hi:.2f}"
        # BUY rule 7
        return Signal("earnings-day breakout",
                      pos_extra={"entry_date": str(ctx.ses.today), "or_high": hi, "or_low": lo,
                                 "report_date": r["date"]},
                      state_extra={"last_entry_date": str(ctx.ses.today)},
                      detail=f"P ${P:.2f} > OR high ${hi:.2f} ({text})"), ""

    def stop_levels(self, ctx, st, pos, bid):
        # SELL rule 2
        cost, peak = pos["cost_price"], pos["peak_price"]
        levels = {"initial": pos["or_low"] - 0.01}
        stops = {"initial": round(levels["initial"], 6), "breakeven_plus": None, "trailing": None}
        if peak >= cost * 1.005:
            levels["breakeven_plus"] = cost * 1.0025
            levels["trailing"] = peak * 0.97
            stops["breakeven_plus"] = round(levels["breakeven_plus"], 6)
            stops["trailing"] = round(levels["trailing"], 6)
        reason = max(levels, key=lambda k: levels[k])
        return round(levels[reason], 6), reason, stops

    def additions(self, ctx, st):
        state, r, _ = ctx.reaction(st["symbol"])
        if state != "yes":
            return None
        orr = self.opening_range(ctx, st["symbol"])
        rng = f"${orr[1]:.2f}–${orr[0]:.2f}" if orr else "n/a"
        return f"Earnings day (report {r['date']} {r.get('timing')}), OR {rng}"

    def pos_text(self, ctx, st, pos):
        if ctx is None or ctx.repo is None:
            return ""
        d0 = date.fromisoformat(pos["entry_date"])
        held = 0 if ctx.ses.today == d0 else sessions_between(ctx.repo, d0, ctx.ses.today) + 1
        return f", held {held} session(s)"
