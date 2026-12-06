"""strategy/references/early.md — "Early": any bullish crossover, even below zero.
Same as original.md except the BUY condition."""
from __future__ import annotations

from .original import Original


class Early(Original):
    ID = "early"
    SOURCE = "strategy/references/early.md (+ original.md)"
    BUY_REASON = "bullish crossover (MACD below zero allowed)"

    def buy_condition(self, ind):
        # early.md BUY rule: the latest completed bar has a bullish crossover; MACD any sign
        if not ind["cross"]:
            return False, "no bullish crossover"
        return True, ""
