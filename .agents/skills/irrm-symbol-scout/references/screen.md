# Symbol screen (v1)

Why these criteria: every strategy runs a $5.00 paper account with fractional shares, checks every 4 minutes on 5-minute bars in regular hours only, and exits on resting stops. That needs tight spreads (stops fill near their price), enough intraday range to trigger rules, but not so much that a ~1% stop is hit by noise.

## Data

Per symbol, from read-only tools or the web:
- last close, and 15 or more recent daily regular-hours bars (open, high, low, close, volume)
- 30-day average volume
- bid and ask during regular hours when you can get them (see Spread)
- next earnings date (earnings calendar, next 31 days) and next ex-dividend date
- sector or type (stock, ETF), for diversity in the shortlist

Prefer 20 or more daily bars, and 5-minute bars for the finalists, when the tools and output size allow.

## Measures and gates

A symbol must pass every gate to be ranked as a candidate. A failed symbol is still listed with its failed gate.

| Measure | How | Gate |
|---|---|---|
| Price | last official close | at least $20. Fractional shares make a high price fine. |
| Dollar volume | 30-day average volume x last close | at least $1B per day |
| Spread (bps) | median of (ask - bid) / mid at check times in regular hours, in bps. If you only have an after-hours or single snapshot, use the tick floor $0.01 / price in bps and say so. | at most 3 bps. Snapshot spreads outside regular hours do not count. |
| 5-minute range (bps) | median 5-minute bar (high - low) / open over recent sessions, regular hours. Without 5-minute bars, estimate as median daily (high - low) / open ÷ √78 and say it is an estimate. | 8 to 40 bps. Below 8, rules rarely trigger. Above 40, a 1% stop is within about 2.5 bars of noise. |
| Earnings | date from the earnings calendar | Date known, or none in 31 days. A report within 5 sessions is flagged, not failed. Rule sets that name earnings-day rules need the date, so an unknown date is flagged. |

Measures that are reported, not gated:
- **Gap frequency:** share of sessions where open versus the prior close is at least 0.5% in either direction, and at least 0.5% down. Note the window's market regime; a sell-off inflates both.
- **Ex-dividend date** in the next 31 days. Backtest conventions credit dividends only to positions held through the ex-date.
- **Half days** in the next 31 days (close 10:00 Pacific). Rule sets that buy late do not buy on them.

## Score (0 to 100) for symbols that pass

Four parts, 25 points each:
1. **Liquidity:** log scale, $1B = 0, $50B = 25.
2. **Spread:** 25 at 0.2 bps or less, 0 at 2 bps or more, linear between (uses the tick floor if no measured spread).
3. **Range fit:** 25 for 18 to 30 bps (5-minute range). Falls linearly to 0 at 8 bps and at 40 bps.
4. **Event risk:** 25 if no earnings in 31 days. 12 if earnings are 6 or more sessions out, or the date is unknown. 0 if earnings are within 5 sessions.

The score ranks symbols. It is not a forecast of returns. Say the scale choices are judgment calls.

## Rule set to backtest with

Match each candidate to existing files in `strategy/references/`. Suggest at most 3, with the reason. Always include `buy-and-hold` as the benchmark.

| Trait | Rule sets to try |
|---|---|
| 5-minute range 24 bps or more | `original`, `regime-switch` (MACD based, intraday) |
| Gap-down at least 0.5% in 30% or more of sessions | `gap-fill-overshoot` (it is tuned on AMZN, so test it, do not assume it) |
| Lower range, large and liquid | `weak-close-swing`, `overnight-hold` (daily or overnight, no resting stop) |
| Earnings within 5 sessions | do not start a trial before the report, or say how the rule set treats earnings days |

Existing rule sets were tuned on CBRS, AMZN and QQQ, so a match is a starting point for a backtest, not evidence.

## Report format

1. **Methodology:** universe and how it was built, the gates, the score, data sources.
2. **Data timestamp:** date and time of the data and which session it covers.
3. **Ranked table** (8 to 12 rows): rank, symbol, score, price, dollar volume, spread (bps and whether measured or tick floor), 5-minute range (bps, measured or estimated), gap frequency, next earnings, rule sets to backtest.
4. **Active symbols:** the same row for each, with any failed gate and the strategies that use it.
5. **Symbols that failed a gate**, with the gate.
6. **Limitations:** every estimate, snapshot or missing measure, the market regime of the window, and how short the history is.
7. The closing line: "Research input for paper-trading trials only. Not financial advice."

Change this screen only with a human maintainer's approval, and bump the version so older shortlists can be told apart.
