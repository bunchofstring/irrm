"""strategy/references/gap-fill-overshoot.md"""
from __future__ import annotations

from .base import Signal
from .daily_base import M, _Daily, _num, _pct


class GapFillOvershoot(_Daily):
    ID = "gap-fill-overshoot"
    SOURCE = "strategy/references/gap-fill-overshoot.md"
    EOD = True                                    # "Applies."
    STOPS = True

    def in_buy_window(self, ctx, st):
        # BUY rule 2: first check at or after 06:34 PT, before 06:38
        return ctx.first_check_in(6 * M + 34, 6 * M + 38) and st.get("last_entry_date") != str(ctx.ses.today)

    def buy(self, ctx, st):
        if not ctx.first_check_in(6 * M + 34, 6 * M + 38):
            return None, "buy window 06:34-06:38 (first check) not open"
        if st.get("last_entry_date") == str(ctx.ses.today):          # BUY rule 3
            return None, "already bought today"
        d = ctx.dind(st["symbol"], required=("gap", "ret20", "open", "prev_close"))
        # BUY rule 4: gap <= -0.50% AND 20-session return <= +5.00%
        if not (d["gap"] <= -0.005 and d["ret20"] <= 0.05):
            return None, f"gap {_pct(d['gap'])}, 20d return {_pct(d['ret20'])}: no signal"
        gap_abs = d["prev_close"] - d["open"]
        return Signal("gap-fill entry",
                      pos_extra={"gap_abs": round(gap_abs, 6), "target": round(d["open"] + 1.25 * gap_abs, 6)},
                      state_extra={"last_entry_date": str(ctx.ses.today)},
                      detail=f"gap {_pct(d['gap'])} <= -0.50%, 20d return {_pct(d['ret20'])} <= +5.00%"), ""

    def stop_levels(self, ctx, st, pos, bid):
        # SELL rule 2: initial = cost_price - 1.0 x gap_abs, fixed
        initial = round(pos["cost_price"] - pos["gap_abs"], 6)
        return initial, "initial", {"initial": initial}

    def other_exit(self, ctx, st, pos, bid):
        # SELL rule 4: take_profit when the current BID >= target, at the bid
        if bid >= pos["target"]:
            return "take_profit", bid
        return None

    def additions(self, ctx, st):
        d = ctx.dind_if_ready(st["symbol"])
        return f"Gap {_pct(d.get('gap'))}, 20d return {_pct(d.get('ret20'))}"

    def pos_text(self, ctx, st, pos):
        return f", target ${pos['target']:.2f}"
