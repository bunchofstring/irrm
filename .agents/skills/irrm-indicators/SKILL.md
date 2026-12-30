---
name: irrm-indicators
description: How IRRM gets its indicator values (from a connected tool first, otherwise computed from fetched bars), when to refresh them, and how it defines MACD, the bullish crossover, EMA200, RSI14 and ATR14 on 5-minute bars, the daily indicators (opening gap, 20-session return, RSI2, SMA3, SMA5, Z18, 5-session low, daily ATR14) on official daily bars, and the day high and low so far and the close N minutes ago on 1-minute bars. Use whenever an IRRM check, backtest or analysis needs indicator values.
---

# IRRM indicators

The definitions in this file are the standard for every IRRM indicator, however a value is obtained.

## Refresh at every check

**Fixed once the session opens.** These keep the same value for the whole session:
- Opening gap
- 20-session return
- RSI2
- 5-session low
- Daily ATR14

**Recalculated during the session.** Refresh these at every check, so that each check decides on the latest data. Never carry a value over from an earlier check:
- MACD, with its signal, histogram and crossover: changes with each completed 5-minute bar
- EMA200: changes with each completed 5-minute bar
- RSI14: changes with each completed 5-minute bar
- ATR14: changes with each completed 5-minute bar
- SMA3 now, SMA5 now and Z18 now: change with the latest price, P
- Day high so far and day low so far: change with each completed 1-minute bar
- Close N minutes ago: changes with each completed 1-minute bar

## Getting the values

When a check or an analysis needs current values, get each indicator a rule set uses this way:
1. **From a connected tool first.** Use a read-only connected tool that supplies the indicator directly, for example a market-data connector's technical-indicators tool. Use its value only if it matches the definition below: the same indicator and periods, the same bar size (5-minute or daily), regular-hours bars only, and the latest completed bar, not the one still forming. Where a rule also needs the previous bar's value (the crossover, or RSI14 in a rule that looks at two bars), the tool must supply that too.
2. **Otherwise, compute it.** If a required indicator is not available from a connected tool for any reason (no such tool, the call fails, the tool lacks that indicator or its periods, or its value is stale, from the forming bar or otherwise not a match), fetch the bars it needs and compute it in Python (through Bash), as the rest of this file describes.

**RSI2 from a tool.** A tool seeds RSI over the range it is given, so ask for a range that gives RSI2 at least 250 sessions of warm-up: RSI with period 2 on split-adjusted, regular-hours day bars, with the range starting at least 400 calendar days before today (about 275 sessions). For example, Robinhood's `get_equity_technical_indicators` with type `rsi`, period 2, interval `day`, bounds `regular`, adjustment_type `split`, start_time 400 days ago and output `last:1`. Use the value only if its bar is the previous session; today's daily bar is still forming. The provider computes RSI over that range from its own stored daily history, so the warm-up is built into the response: the check does not fetch the warm-up bars itself.

Decide per indicator: some values may come from a tool and the rest be computed. Every strategy on a symbol uses the same value of each indicator.

## Computing from bars

Compute indicators in Python (through Bash). Use only the closes and ranges of **completed** 5-minute regular-hours bars (6:30am–1:00pm Pacific). Never use the bar that is still forming. Use at least 400 completed bars, which is about 5 sessions; span previous sessions as needed. At the open, before today's first 5-minute bar completes (06:35 Pacific), the 5-minute indicators are not available yet. Do not use the previous session's last bar in their place. A rule that reads them is not met at that check: log "waiting for today's first bar". That is not missing data (guardrail 6 in `tasks/irrm-check-procedure.md`).

Every EMA is a standard EMA with alpha = 2/(n+1).

## MACD and crossover

- MACD line = EMA12 − EMA26 of closes.
- Signal = the 9-period EMA of the MACD line.
- Histogram = MACD − signal.
- **Bullish crossover on the latest completed bar:** on the previous bar, MACD ≤ signal, AND on this bar, MACD > signal.

## EMA200

The 200-period EMA of closes (alpha = 2/201), seeded with the first close fetched.

## RSI14

Wilder's RSI of closes:
1. Average the first 14 gains and the first 14 losses.
2. Then smooth each one: (previous × 13 + new) ÷ 14.

## ATR14

The simple average of the true range of the last 14 completed bars.

True range = max(high − low, |high − previous close|, |low − previous close|).

## Daily indicators

They use split-adjusted **official daily bars** (closes and lows where stated) from earlier sessions, plus today's data. P is the latest completed 1-minute regular-hours close. "Now" means today's close is replaced by P.

- **Opening gap** = (open of today's first regular-hours 1-minute bar) ÷ (previous session's official close) − 1.
- **20-session return** = (previous session's official close) ÷ (the official close 20 sessions before the previous session) − 1. It compares two closes 20 sessions apart (`closes[-1] ÷ closes[-21] − 1`, with the closes of completed sessions oldest first). This is how the backtest measured it. It uses only closes known before today's open.
- **RSI2:** Wilder's RSI with n = 2, on official daily closes up to and including the previous session's close. Seed it over at least 250 sessions of history. It uses only closes known before today's open, so it does not change during the session.
- **SMA3 now** = (the last 2 official daily closes + P) ÷ 3.
- **SMA5 now** = (the last 4 official daily closes + P) ÷ 5.
- **Z18 now** = (P − m) ÷ s. The window is the last 17 official daily closes plus P; m is the window's mean and s is its population standard deviation.
- **5-session low** = the lowest official daily low of the 5 sessions before today. It uses only lows known before today's open.
- **Daily ATR14** = the simple average of the true range of the last 14 completed sessions, from official daily bars (15 sessions are needed, for the first previous close). It does not include today. True range is defined under ATR14. Many tools smooth ATR with Wilder's method instead, which does not match. It is not the 5-minute ATR14: a rule set that uses it says "daily".

## From 1-minute bars

These use today's completed 1-minute regular-hours bars. P is the latest completed 1-minute close, as above.

- **Day high so far** and **day low so far** = the highest high and the lowest low of today's completed 1-minute bars.
- **Close N minutes ago** = the close of the 1-minute bar that ended N minutes before the latest completed bar ended. If that minute has no bar, use the latest earlier bar of today. If today has none that early, the value is not available yet, and a rule that reads it is not met.
