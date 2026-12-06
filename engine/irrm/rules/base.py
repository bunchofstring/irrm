"""Common shape of a rule set module. Each module encodes one file in
strategy/references/ and names it in SOURCE; comments cite the section.

The check (engine/irrm/check.py) applies, per strategy, the order in
tasks/irrm-check-procedure.md: missed liquidation, stop fill test, other exits,
end-of-day liquidation, raise the trigger, BUY.
"""
from __future__ import annotations


class Signal:
    """A BUY decision: reason text, extra position fields, extra state updates."""

    def __init__(self, reason, pos_extra=None, state_extra=None, detail=""):
        self.reason = reason
        self.pos_extra = pos_extra or {}
        self.state_extra = state_extra or {}
        self.detail = detail


class RuleSet:
    ID = ""
    SOURCE = ""
    EOD = False                # "End-of-day liquidation" section
    STOPS = False              # defines stop levels (resting stop order)
    EXTRA_STATE: tuple = ()    # "Extra state fields", default null
    USES_5M = False            # needs 5-minute indicators at every check
    USES_DAILY = False         # needs daily indicators (some checks only)
    USES_EARNINGS = False

    def needs(self, ctx, st) -> set:
        """Data this strategy needs at this check: 'quote', '5m', 'or5m', '1m', 'day'.
        An empty set means the strategy cannot act now, so nothing is fetched for it
        (earnings data is read once a day, separately)."""
        n = {"quote"}
        if self.USES_5M:
            n.add("5m")
        pos = st.get("position")
        if pos and pos.get("stop_order"):
            n.add("1m")
        return n

    def idle_reason(self, ctx, st):
        """Log reason when the strategy needed no data at this check."""
        return "holding; nothing to check now" if st.get("position") else "outside its buy window"

    def stop_levels(self, ctx, st, pos, bid):
        """Return (stop_price, stop_reason, stops) computed from the SELL rule."""
        raise NotImplementedError

    def other_exit(self, ctx, st, pos, bid):
        """Return (reason, price) for an exit other than the stop order, or None."""
        return None

    def buy(self, ctx, st):
        """Return (Signal or None, why-not text)."""
        raise NotImplementedError

    def additions(self, ctx, st):
        """Log line text after the MACD section, or None."""
        return None

    def pos_text(self, ctx, st, pos):
        """Extra text in the Pos part."""
        return ""
