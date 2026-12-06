"""Paper fills, as `.agents/skills/irrm-paper-trading/` defines them.

- SKILL.md "Paper BUY" and "Paper SELL bookkeeping"
- references/stop-orders.md: resting stop order, fill test, GAP rule, raising the trigger
- references/end-of-day.md: liquidation and missed liquidation
Guardrail 5 (procedure section 2): size = min(balance, 100.00).
"""
from __future__ import annotations

from datetime import datetime
from decimal import ROUND_DOWN, Decimal

import pandas as pd

from .clock import iso, parse_ts

CAP = 100.00          # guardrail 5: hard cap per strategy
MONEY_DP = 6          # dashboard money is kept to 6 decimals (csv.md)


def r6(x: float) -> float:
    return round(float(x) + 0.0, MONEY_DP)


def shares_for(amount: float, ask: float) -> float:
    """shares = amount / ask, rounded DOWN to 6 decimals (irrm-paper-trading SKILL.md)."""
    q = (Decimal(repr(amount)) / Decimal(repr(ask))).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
    return float(q)


def paper_buy(state: dict, ask: float, now: datetime) -> dict:
    """Return a new position object (common fields only) and take its cost out of the
    balance, which is uninvested cash (schema.md). Sizing is unchanged: when flat,
    balance = principal + realized_pnl."""
    amount = min(float(state["balance"]), CAP)
    shares = shares_for(amount, ask)
    if shares <= 0:
        return None
    state["balance"] = r6(float(state["balance"]) - r6(shares * ask))
    return {
        "shares": shares,
        "cost_price": ask,
        "cost_basis": r6(shares * ask),
        "entry_time": iso(now),
        "peak_price": ask,
        "last_bid": None,
    }


def paper_sell(state: dict, price: float, exit_time: datetime) -> dict:
    """SELL bookkeeping. Mutates state; returns the trade facts."""
    pos = state["position"]
    proceeds = r6(pos["shares"] * price)
    pnl = r6(proceeds - pos["cost_basis"])
    state["balance"] = r6(float(state["balance"]) + proceeds)   # cash back; flat => principal + realized
    state["realized_pnl"] = r6(float(state.get("realized_pnl") or 0) + pnl)
    state["position"] = None
    state["last_sell_time"] = iso(exit_time)
    return {"shares": pos["shares"], "price": price, "amount": proceeds, "pnl": pnl}


def place_stop(pos: dict, stop_price: float, reason: str, stops: dict):
    """stop-orders.md "At the BUY"."""
    pos["stops"] = stops
    pos["stop_price"] = stop_price
    pos["stop_reason"] = reason
    pos["stop_order"] = {"type": "stop", "trigger": stop_price,
                         "placed_at": pos["entry_time"], "modified_at": pos["entry_time"]}


def fill_test(pos: dict, bars_1m: pd.DataFrame, bid: float, now: datetime):
    """stop-orders.md "Fill test". bars_1m: completed regular 1-minute bars (any days),
    oldest first. Uses bars that start at or after stop_order.modified_at.
    Returns None or {"price", "exit_time", "gap"}."""
    so = pos.get("stop_order")
    if not so:
        return None
    trig = float(so["trigger"])
    since = parse_ts(so["modified_at"])
    if len(bars_1m):
        sel = bars_1m[bars_1m["t"] >= since]
        for _, b in sel.iterrows():
            if b["l"] <= trig:
                price = float(b["o"]) if b["o"] < trig else trig
                return {"price": price, "exit_time": b["t"].to_pydatetime(),
                        "gap": price < trig - 0.01}
    if bid is not None and bid <= trig:
        return {"price": trig, "exit_time": now, "gap": False}
    return None


def raise_trigger(pos: dict, new_stop: float, reason: str, stops: dict, now: datetime):
    """stop-orders.md "Raising the trigger": the trigger never moves down."""
    pos["stops"] = stops
    old = pos.get("stop_price")
    if old is None or new_stop > old:
        pos["stop_price"] = new_stop
        pos["stop_reason"] = reason
        pos["stop_order"]["trigger"] = new_stop
        pos["stop_order"]["modified_at"] = iso(now)


def first_bar_gap_check(bars_1m: pd.DataFrame, since: datetime, until: datetime) -> list:
    """Minutes in [since, until) with no completed 1-minute bar (data gap)."""
    if until <= since:
        return []
    start = since.replace(second=0, microsecond=0)
    if start < since:
        start = start + pd.Timedelta(minutes=1)
    have = set(bars_1m["t"]) if len(bars_1m) else set()
    missing = []
    t = pd.Timestamp(start)
    while t < until:
        if t not in have:
            missing.append(t)
        t = t + pd.Timedelta(minutes=1)
    return missing


def value(state: dict) -> float:
    """schema.md `value` = balance + shares x last_bid of the open position (= balance when flat)."""
    pos = state.get("position")
    v = float(state["balance"])
    if pos:
        v += float(pos["shares"]) * float(pos.get("last_bid") or pos["cost_price"])
    return r6(v)


def normalize_cash(state: dict):
    """Older state docs kept balance = principal + realized_pnl while holding. Convert such a doc
    to cash once (balance -= cost_basis). Returns a log note or None; raises ValueError if the
    balance fits neither meaning."""
    pos = state.get("position")
    if not pos:
        return None
    bal = float(state["balance"])
    full = float(state.get("principal") or 5.0) + float(state.get("realized_pnl") or 0)
    cash = full - float(pos["cost_basis"])
    if abs(bal - cash) <= 0.01:
        return None
    if abs(bal - full) <= 0.01:
        state["balance"] = r6(bal - float(pos["cost_basis"]))
        return f"balance converted to uninvested cash: {bal:.6f} -> {state['balance']:.6f}"
    raise ValueError(f"balance {bal} fits neither cash {cash:.6f} nor principal+realized {full:.6f}")

