# "Multi-day stretch" (draft, not live)

Multi-day mean reversion. Late in a session, it buys AMZN when the price is stretched far below its 18-day average, measured as a z-score. It never buys on an earnings report day. It holds until the price climbs back above its 5-day average, or for at most 5 sessions. One position at a time. Never add to an open position.

It uses one daily indicator that `irrm-indicators` does not yet define, and one that generalizes SMA3 now. Add them there before this rule set goes live:
- **Z18 now** = (P − m) ÷ s, where the window is the last 17 official daily closes plus P, m is the window's mean, and s is its population standard deviation.
- **SMA5 now** = (the last 4 official daily closes + P) ÷ 5.

P is the latest completed 1-minute regular-hours close.

## Extra state fields
- `last_entry_date`: the Pacific trading date of the last buy. Default null.

## Extra position fields
- `entry_date`: the Pacific trading date of the buy.
- `entry_z18`: the signal value at the buy.

It defines no stop levels, so it places no resting stop order.

## BUY rule
1. Only when the strategy has no open position.
2. Only at the first check at or after 12:40 Pacific, and before 12:50. That is one chance per session. On half days, which close at 10:00 Pacific, it does not buy.
3. Only if last_entry_date is not today.
4. Only if today is not an AMZN earnings report day (a `report_date` in `earnings_dates`). AMZN reports after the close, so a buy on that day would hold through the report.
5. BUY when Z18 now ≤ −1.50.
6. Make a paper BUY. Record entry_date and entry_z18, and set last_entry_date.

There is no trend filter. A filter requiring P above its 100-day average made it worse in-sample.

## SELL rule
1. Only when the strategy has an open position, and only at checks on a trading day after entry_date.
2. At each check, SELL at the current bid when the first of these is true:
   - **mean:** P > SMA5 now.
   - **time:** this is the 5th trading session after entry_date or later.
3. There is no stop-loss. In the backtest the largest loss on a trade was −4.52%. A 2.0 × or 3.0 × daily ATR14 stop made the results worse.

## End-of-day liquidation
Does NOT apply. Positions are held overnight by design.

## Log line additions
- After the MACD section, add `| Z18 now −0.00, SMA5 now $x.xx`.
- The Pos part shows entry_date and "exit > SMA5 or day 5".

## Backtest evidence (conventions v1)

AMZN, 2024-11-26 to 2026-12-01 (504 sessions, just over 2 years), $5.00 start, c = 1 bp per side. It was selected in generation 5 of a 5-generation search over 119 variants, using the in-sample period only (2024-11-26 to 2026-04-27). The earnings-day skip was added afterwards in a follow-up test of 3 more variants (123 in all).

| | Multi-day stretch | AMZN buy & hold |
|---|---|---|
| Total return | +74.24% | +29.99% |
| In-sample (2024-11-26 to 2026-04-27) | +40.92% (Sharpe 1.94) | +29.32% |
| Out-of-sample (2026-04-28 to 2026-12-01) | +23.65% (Sharpe 2.61) | +1.57% |
| Sharpe / Sortino | 2.16 / 4.42 | 0.43 / 0.67 |
| Largest drawdown | −5.23% (2026-02-06 to 2026-02-13, recovered 2026-03-30) | −30.88% |
| Trades / hit rate / profit factor | 37 / 86.5% / 7.15 | — |
| Mean trade (t) | +1.53% (5.26) | — |
| Break-even cost per side | 76.0 bp (41.1 bp against buy & hold) | — |
| Time in market | 9.0% of session minutes, 14.9% of nights | 100% |

Without the earnings-day skip, the same rules returned +62.63% (in-sample +34.48%, Sharpe 1.53; out-of-sample +20.94%, Sharpe 2.28) with a −8.59% drawdown. That drawdown was a single trade bought at 12:40 on the 2026-02-05 report day and held through the report. The skip only removes buys on the two report days that met the signal (2026-02-05 and 2026-10-29). The strategy then bought the next session instead, which lost −4.52% in February and did better than the skipped trade in October. The skip improved the in-sample results, where the decision can be justified. Its out-of-sample effect rests on one trade. Two alternatives did no better: skipping any buy with a report inside the 5-session holding window (+71.13%), and also selling at 12:40 on a report day (identical to the skip, since no position was ever held into a report day otherwise).

Only 37 trades make this weak evidence, and trying 123 variants inflates the best results. Its 18-day window was the last refinement. The 20-day version it replaced returned +11.4% out-of-sample (Sharpe 1.35).

## Paper trial
Run it on AMZN beside the AMZN buy-and-hold strategy for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.
