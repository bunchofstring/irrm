---
name: irrm-indicators
description: Where IRRM gets its indicator values (connected indicator tools first, then the dashboard's daily cache, then raw bars) and how it defines and computes MACD, the bullish crossover, EMA200, RSI14 and ATR14 on 5-minute bars, and the daily indicators (opening gap, 20-session return, RSI2, IBS, SMA3). Use whenever an IRRM check, backtest or analysis needs indicator values.
---

# IRRM indicators

## Getting the values

A check needs only the latest values, so it does not have to compute them from hundreds of raw bars. Get each indicator from the first source below that can supply it. The definitions in the later sections still decide what a value means: a source is good only if it matches them.

1. **A connected indicator tool** (read tools only). For example Robinhood's `get_equity_technical_indicators`, with `bounds: "regular"`, the interval the definition uses and `output: "last:N"`, so only the values the rules read come back. Massive's `/v1/indicators/{rsi,sma,ema,macd}` endpoints work for daily values; they have no 5-minute timespan.
2. **The daily cache** in the dashboard database (`indicators/<SYMBOL>`, see `irrm-dashboard`). It holds values that are fixed for the whole session, built at the first check of the day.
3. **Derive them** in Python from raw bars, as the later sections describe. This is the fallback, and the way backtests always work.

Rules for a tool value:
- **Completed bars only.** The newest value must belong to the latest completed bar (5-minute) or the previous session (daily). Drop a value for a bar that is still forming or for today's unfinished daily bar.
- **Enough warm-up.** Request a start time that gives the tool at least as much history as the definition asks for. For EMA200, request at least 1,000 bars (about 13 sessions), so a different seed changes the value by less than a cent.
- **Same definition.** If a tool's method differs from the definition (for example a Wilder-smoothed ATR instead of a simple average), do not use it for that indicator.
- **Check once a session.** At the first check of the day, derive each tool-sourced indicator once from bars over the same range the tool was given, and compare. If they differ by more than the tolerance below, use the derived value for the rest of the day and log which tool and indicator disagreed. Tolerances: MACD, signal and histogram 0.0005; EMA200 $0.01; RSI 0.5 points.
- **Fall back per indicator.** If a tool fails, is missing or breaks a rule above, fall back to the next source for that indicator only, and log the fallback once a day. It is a data error (guardrail 6) only if every source fails.

| Indicator | Interval | First source | Then |
|---|---|---|---|
| MACD, signal, histogram, crossover | 5-minute | Tool `macd` (12, 26, 9), `last:2` (the crossover needs the previous bar) | Derive |
| EMA200 | 5-minute | Tool `ema`, period 200, `latest` | Derive |
| RSI14 | 5-minute | Tool `rsi`, period 14, `last:2` (BOUNCE needs the previous bar) | Derive |
| ATR14 | 5-minute | Derive from the last 15 completed bars. Tools usually smooth ATR the Wilder way, which is not this definition. | — |
| Opening gap | daily | Cache (previous official close) + today's first 1-minute bar | Derive |
| 20-session return | daily | Cache | Derive |
| RSI2 now | daily + P | Cache (Wilder averages after the previous session) + one Wilder step with P. A tool's daily RSI2 stops at the previous session, so it cannot give "now"; use it to check the cache when the cache is built. | Derive |
| IBS now | today + P | Today's completed 1-minute bars (high, low, P) | — |
| SMA3 now | daily + P | Cache (last 2 official closes) + P | Derive |

A rule set that needs an indicator with a common definition (for example SMA200 of daily closes) follows the same order: tool `sma`, period 200, on day bars, then derive.

## Computing them

Compute indicators in Python (through Bash). Use only the closes and ranges of **completed** 5-minute regular-hours bars (6:30am–1:00pm Pacific). Never use the bar that is still forming. Use at least 400 completed bars, which is about 5 sessions; span previous sessions as needed.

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

They use split-adjusted **official daily closes** from earlier sessions, plus today's data. P is the latest completed 1-minute regular-hours close. "Now" means today's close is replaced by P.

- **Opening gap** = (open of today's first regular-hours 1-minute bar) ÷ (previous session's official close) − 1.
- **20-session return** = (previous session's official close) ÷ (official close 21 sessions ago) − 1. It uses only closes known before today's open.
- **RSI2 now:** Wilder's RSI with n = 2, on official daily closes. Seed it over at least 250 sessions of history, then take one more Wilder step with P as today's close.
- **IBS now** (internal bar strength) = (P − today's low) ÷ (today's high − today's low). The high and low come from today's completed 1-minute bars. If high = low, IBS now = 0.5.
- **SMA3 now** = (the last 2 official daily closes + P) ÷ 3.

### The daily cache

Everything above except P, today's open and today's high and low is fixed for the whole session. So build it once, at the first check of the day for each symbol that a daily rule set trades, and store it in `indicators/<SYMBOL>`:
- `closes`: the last 21 official daily closes, oldest first (enough for the 20-session return, SMA3 and the previous close).
- `rsi2_avg_gain`, `rsi2_avg_loss`: the Wilder averages after the previous session, seeded over at least 250 sessions.

Check it once when it is built: RSI2 from those averages must match a tool's daily RSI2 for the previous session within 0.5 points, if a tool gives one. Later checks that day read the cache and need only today's 1-minute bars.
