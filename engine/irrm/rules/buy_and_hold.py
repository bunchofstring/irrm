"""strategy/references/buy-and-hold.md — buy at the ask when flat, hold until further notice."""
from __future__ import annotations

from .base import RuleSet, Signal


class BuyAndHold(RuleSet):
    ID = "buy-and-hold"
    SOURCE = "strategy/references/buy-and-hold.md"
    EOD = False          # "Does NOT apply"
    STOPS = False        # "It defines no stop levels"

    def needs(self, ctx, st):
        # holding: the SELL rule is "hold until further notice", so nothing to fetch
        return set() if st.get("position") else {"quote"}

    def idle_reason(self, ctx, st):
        return "buy and hold, holding"

    def buy(self, ctx, st):
        # BUY rule: buy at the asking price when the strategy has no open position
        return Signal("buy and hold entry"), ""

    def pos_text(self, ctx, st, pos):
        return " (hold)"
