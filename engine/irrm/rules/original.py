"""strategy/references/original.md — "Donovan's original": MACD above zero + bullish crossover."""
from __future__ import annotations

from .base import RuleSet, Signal


class Original(RuleSet):
    ID = "original"
    SOURCE = "strategy/references/original.md"
    EOD = True                                   # "End-of-day liquidation: Applies."
    STOPS = True
    EXTRA_STATE = ("last_used_cross_bar",)       # "Extra state fields"
    USES_5M = True
    BUY_REASON = "bullish crossover + MACD>0"

    def buy_condition(self, ind):
        # original.md BUY rule 2: bullish crossover AND MACD line > 0
        if not ind["cross"]:
            return False, "no bullish crossover"
        if not ind["macd"] > 0:
            return False, "crossover but MACD<=0"
        return True, ""

    def buy(self, ctx, st):
        sym = st["symbol"]
        ind = ctx.ind5(sym)
        if ind is None or ind.get("today_bars", 1) == 0:
            return None, "no completed 5-minute bar today yet"
        ok, why = self.buy_condition(ind)
        if not ok:
            return None, why
        bar_end = ctx.iso(ind["bar_end"])
        if st.get("last_used_cross_bar") == bar_end:
            # BUY rule 3: each crossover can be used for at most one buy
            return None, f"crossover on bar ending {ctx.hm(ind['bar_end'])} PT was already used for a buy"
        # BUY rule 4: record realized_pnl_before_trade, set last_used_cross_bar
        return Signal(self.BUY_REASON,
                      pos_extra={"realized_pnl_before_trade": float(st.get("realized_pnl") or 0),
                                 "entry_bar_end": bar_end},
                      state_extra={"last_used_cross_bar": bar_end},
                      detail=f"crossover on bar ending {ctx.hm(ind['bar_end'])} PT, MACD {ind['macd']:+.4f}"), ""

    def stop_levels(self, ctx, st, pos, bid):
        # original.md SELL rule 2
        cost = pos["cost_price"]
        shares = pos["shares"]
        peak = pos["peak_price"]
        levels = {"initial": cost - min(0.01 * cost, 1.00 / shares)}
        stops = {"initial": levels["initial"], "breakeven": None, "breakeven_plus": None,
                 "trailing": peak * 0.98, "principal_floor": None}
        if peak > cost:                                   # breakeven active
            stops["breakeven"] = levels["breakeven"] = cost
        if peak >= cost * 1.005:                          # breakeven_plus active
            stops["breakeven_plus"] = levels["breakeven_plus"] = cost * 1.0025
        levels["trailing"] = stops["trailing"]
        if float(pos.get("realized_pnl_before_trade") or 0) > 0:   # principal floor
            stops["principal_floor"] = levels["principal_floor"] = float(st["principal"]) / shares
        reason = max(levels, key=lambda k: levels[k])
        stop = levels[reason]
        stops = {k: (None if v is None else round(v, 6)) for k, v in stops.items()}
        return round(stop, 6), _reason_name(reason), stops


def _reason_name(k):
    return "principal" if k == "principal_floor" else k
