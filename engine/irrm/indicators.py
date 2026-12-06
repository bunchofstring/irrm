"""Indicators, exactly as `.agents/skills/irrm-indicators/SKILL.md` defines them.

5-minute: MACD(12,26,9) and bullish crossover, EMA200, RSI14 (Wilder), ATR14 (simple).
Daily: opening gap, 20-session return, RSI2 now, IBS now, SMA3 now, SMA5 now,
Z18 now, 5-session low.

Engine convention (the skill says "at least 400 completed bars ... seeded with the
first close fetched"): the 5-minute series starts at the first bar of the 6th
session before today, so values do not depend on when a check fetched its data
(6 sessions = 468 bars, 432 with one half day).
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

HISTORY_SESSIONS = 6
MIN_5M_BARS = 400
MIN_DAILY_FOR_RSI2 = 250


def ema(values: np.ndarray, n: int) -> np.ndarray:
    """Standard EMA, alpha = 2/(n+1), seeded with the first value (irrm-indicators: EMA200)."""
    a = 2.0 / (n + 1)
    out = np.empty(len(values))
    acc = values[0]
    for i, v in enumerate(values):
        acc = v if i == 0 else a * v + (1 - a) * acc
        out[i] = acc
    return out


def wilder_rsi(closes: np.ndarray, n: int) -> np.ndarray:
    """Wilder's RSI: average the first n gains and losses, then (prev*(n-1)+new)/n.
    Returns an array aligned with closes; NaN until index n."""
    out = np.full(len(closes), np.nan)
    if len(closes) <= n:
        return out
    d = np.diff(closes)
    gains = np.where(d > 0, d, 0.0)
    losses = np.where(d < 0, -d, 0.0)
    ag = gains[:n].mean()
    al = losses[:n].mean()
    out[n] = _rsi(ag, al)
    for i in range(n, len(d)):
        ag = (ag * (n - 1) + gains[i]) / n
        al = (al * (n - 1) + losses[i]) / n
        out[i + 1] = _rsi(ag, al)
    return out


def _rsi(ag, al):
    if al == 0:
        return 100.0 if ag > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + ag / al)


def five_minute(bars: pd.DataFrame) -> dict | None:
    """Indicators on the latest completed 5-minute bar (bars already filtered to completed
    regular-hours bars, oldest first). Returns None when fewer than 400 bars."""
    if len(bars) < MIN_5M_BARS:
        return None
    c = bars["c"].to_numpy(float)
    h = bars["h"].to_numpy(float)
    lo = bars["l"].to_numpy(float)
    macd = ema(c, 12) - ema(c, 26)
    sig = ema(macd, 9)
    hist = macd - sig
    e200 = ema(c, 200)
    rsi = wilder_rsi(c, 14)
    tr = np.maximum.reduce([h[1:] - lo[1:], np.abs(h[1:] - c[:-1]), np.abs(lo[1:] - c[:-1])])
    atr = tr[-14:].mean()
    t_end = bars["t"].iloc[-1] + pd.Timedelta(minutes=5)
    return {
        "bar_end": t_end, "close": c[-1],
        "macd": macd[-1], "signal": sig[-1], "hist": hist[-1],
        "macd_prev": macd[-2], "signal_prev": sig[-2],
        # bullish crossover: prev MACD <= signal AND now MACD > signal
        "cross": bool(macd[-2] <= sig[-2] and macd[-1] > sig[-1]),
        "ema200": e200[-1], "rsi14": rsi[-1], "rsi14_prev": rsi[-2], "atr14": atr,
    }


def daily(daily_bars: pd.DataFrame, today_1m: pd.DataFrame) -> dict:
    """Daily indicators. daily_bars: official daily bars of sessions before today (oldest
    first, columns d,o,h,l,c). today_1m: today's completed 1-minute bars (oldest first).
    Values that cannot be computed are None."""
    out = {k: None for k in ("P", "open", "high", "low", "prev_close", "gap", "ret20",
                             "rsi2", "ibs", "sma3", "sma5", "z18", "low5")}
    closes = daily_bars["c"].to_numpy(float) if len(daily_bars) else np.array([])
    lows = daily_bars["l"].to_numpy(float) if len(daily_bars) else np.array([])
    if len(closes):
        out["prev_close"] = closes[-1]
    if len(closes) >= 21:
        out["ret20"] = closes[-1] / closes[-21] - 1
    if len(lows) >= 5:
        out["low5"] = lows[-5:].min()
    if len(today_1m) == 0:
        return out
    P = float(today_1m["c"].iloc[-1])
    out["P"] = P
    out["open"] = float(today_1m["o"].iloc[0])
    out["high"] = float(today_1m["h"].max())
    out["low"] = float(today_1m["l"].min())
    if out["prev_close"]:
        out["gap"] = out["open"] / out["prev_close"] - 1
    hi, lo = out["high"], out["low"]
    out["ibs"] = 0.5 if hi == lo else (P - lo) / (hi - lo)
    if len(closes) >= 2:
        out["sma3"] = (closes[-2:].sum() + P) / 3
    if len(closes) >= 4:
        out["sma5"] = (closes[-4:].sum() + P) / 5
    if len(closes) >= 17:
        w = np.append(closes[-17:], P)
        s = w.std(ddof=0)
        out["z18"] = (P - w.mean()) / s if s > 0 else None
    if len(closes) >= MIN_DAILY_FOR_RSI2:
        seeded = np.append(closes[-260:], P)  # >= 250 sessions of seeding, fixed window
        r = wilder_rsi(seeded, 2)
        out["rsi2"] = None if math.isnan(r[-1]) else r[-1]
    return out
