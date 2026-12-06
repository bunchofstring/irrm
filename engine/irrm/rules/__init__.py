"""Rule set registry: the "rule set" column of strategy/ACTIVE.md -> module.
An id not listed here makes the engine escalate (it never guesses rules)."""
from .buy_and_hold import BuyAndHold
from .early import Early
from .earnings_day_purchase import EarningsDayPurchase
from .gap_fill_overshoot import GapFillOvershoot
from .multi_day_stretch import MultiDayStretch
from .original import Original
from .overnight_hold import OvernightHold
from .regime_switch import RegimeSwitch
from .support_sweep_swing import SupportSweepSwing
from .weak_close_swing import WeakCloseSwing

REGISTRY = {cls.ID: cls for cls in (Original, Early, RegimeSwitch, BuyAndHold, OvernightHold,
                                    WeakCloseSwing, GapFillOvershoot, SupportSweepSwing, MultiDayStretch,
                                    EarningsDayPurchase)}
