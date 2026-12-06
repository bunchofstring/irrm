"""strategy/references/regime-switch.md — trend rule above EMA200, oversold bounce below."""
from __future__ import annotations

from .base import RuleSet, Signal


class RegimeSwitch(RuleSet):
    ID = "regime-switch"
    SOURCE = "strategy/references/regime-switch.md"
    EOD = True                                   # "End-of-day liquidation: Applies."
    STOPS = True
    EXTRA_STATE = ("last_used_signal_bar",)
    USES_5M = True

    @staticmethod
    def mode(ind):
        # "Mode": TREND if the latest completed bar's close > EMA200, else BOUNCE
        return "trend" if ind["close"] > ind["ema200"] else "bounce"

    def buy(self, ctx, st):
        sym = st["symbol"]
        ind = ctx.ind5(sym)
        if ind is None or ind.get("today_bars", 1) == 0:
            return None, "no completed 5-minute bar today yet"
        mode = self.mode(ind)
        end_min = ctx.minute(ind["bar_end"])
        if mode == "trend":
            # BUY rule 2: crossover AND MACD > 0, bar ended 07:05-11:00 PT inclusive
            if not (ind["cross"] and ind["macd"] > 0):
                return None, "TREND mode, no crossover with MACD>0"
            if not (7 * 60 + 5 <= end_min <= 11 * 60):
                return None, "TREND signal outside 07:05-11:00"
            why = f"TREND: crossover, MACD {ind['macd']:+.4f}"
        else:
            # BUY rule 3: RSI14 prev < 30 AND latest >= 30, bar ended 06:50-12:15 PT inclusive
            if not (ind["rsi14_prev"] < 30 <= ind["rsi14"]):
                return None, f"BOUNCE mode, RSI14 {ind['rsi14_prev']:.1f} -> {ind['rsi14']:.1f} not crossing up through 30"
            if not (6 * 60 + 50 <= end_min <= 12 * 60 + 15):
                return None, "BOUNCE signal outside 06:50-12:15"
            why = f"BOUNCE: RSI14 {ind['rsi14_prev']:.1f} -> {ind['rsi14']:.1f}"
        bar_end = ctx.iso(ind["bar_end"])
        # BUY rule 4: never reuse a signal bar
        if st.get("last_used_signal_bar") == bar_end:
            return None, "signal bar already used"
        # BUY rule 5: record mode and atr_at_entry, set last_used_signal_bar
        return Signal(f"{mode} signal", pos_extra={"mode": mode, "atr_at_entry": round(float(ind["atr14"]), 6),
                                                   "entry_bar_end": bar_end},
                      state_extra={"last_used_signal_bar": bar_end}, detail=why), ""

    def stop_levels(self, ctx, st, pos, bid):
        # SELL rule 2: levels use atr_at_entry (fixed for the life of the position)
        atr = float(pos["atr_at_entry"])
        cost, peak = pos["cost_price"], pos["peak_price"]
        if pos["mode"] == "trend":
            initial, trailing, tp = cost - 1.5 * atr, peak - 4 * atr, None
        else:
            initial, trailing, tp = cost - 1 * atr, peak - 3 * atr, cost + 2 * atr
        reason = "initial" if initial >= trailing else "trailing"
        stop = max(initial, trailing)
        stops = {"initial": round(initial, 6), "trailing": round(trailing, 6),
                 "take_profit": None if tp is None else round(tp, 6)}
        return round(stop, 6), reason, stops

    def other_exit(self, ctx, st, pos, bid):
        # SELL rule 3: BOUNCE take-profit when the current BID >= take_profit, at the bid
        tp = (pos.get("stops") or {}).get("take_profit")
        if pos.get("mode") == "bounce" and tp is not None and bid >= tp:
            return "take_profit", bid
        return None

    def additions(self, ctx, st):
        ind = ctx.ind5(st["symbol"])
        if ind is None:
            return "Mode n/a"
        mode = (st.get("position") or {}).get("mode") or self.mode(ind)
        return (f"Mode {mode.upper()}, Close ${ind['close']:.2f} vs EMA200 ${ind['ema200']:.2f}, "
                f"RSI14 {ind['rsi14']:.1f}, ATR14 ${ind['atr14']:.2f}")

    def pos_text(self, ctx, st, pos):
        tp = (pos.get("stops") or {}).get("take_profit")
        return f", mode {pos.get('mode')}, TP " + ("none" if tp is None else f"${tp:.2f}")
