# "Multi-day stretch" (draft, not live)

Multi-day mean reversion. Late in a session, it buys AMZN when the price is stretched far below its 18-day average, measured as a z-score. It holds until the price climbs back above its 5-day average, or for at most 5 sessions. One position at a time. Never add to an open position.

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
4. BUY when Z18 now ≤ −1.50.
5. Make a paper BUY. Record entry_date and entry_z18, and set last_entry_date.

There is no trend filter. A filter requiring P above its 100-day average made it worse in-sample.

## SELL rule
1. Only when the strategy has an open position, and only at checks on a trading day after entry_date.
2. At each check, SELL at the current bid when the first of these is true:
   - **mean:** P > SMA5 now.
   - **time:** this is the 5th trading session after entry_date or later.
3. There is no stop-loss. In the backtest the largest loss on a trade was −8.59%. A 2.0 × or 3.0 × daily ATR14 stop made the results worse.

## End-of-day liquidation
Does NOT apply. Positions are held overnight by design.

## Log line additions
- After the MACD section, add `| Z18 now −0.00, SMA5 now $x.xx`.
- The Pos part shows entry_date and "exit > SMA5 or day 5".

## Backtest evidence (conventions v1)

AMZN, 2024-11-26 to 2026-12-01 (504 sessions, just over 2 years), $5.00 start, c = 1 bp per side. It was selected in generation 5 of a 5-generation search over 119 variants, using the in-sample period only (2024-11-26 to 2026-04-27).

| | Multi-day stretch | AMZN buy & hold |
|---|---|---|
| Total return | +62.63% | +29.99% |
| In-sample (2024-11-26 to 2026-04-27) | +34.48% (Sharpe 1.53) | +29.32% |
| Out-of-sample (2026-04-28 to 2026-12-01) | +20.94% (Sharpe 2.28) | +1.57% |
| Sharpe / Sortino | 1.76 / 3.14 | 0.43 / 0.67 |
| Largest drawdown | −8.59% (2026-02-05 to 2026-02-13, recovered 2026-05-20) | −30.88% |
| Trades / hit rate / profit factor | 37 / 86.5% / 4.58 | — |
| Mean trade (t) | +1.35% (3.74) | — |
| Break-even cost per side | 66.7 bp (31.7 bp against buy & hold) | — |
| Time in market | 9.4% of session minutes, 15.3% of nights | 100% |

Its losses are rare but large: the average loss (−2.71%) is bigger than the average win (+1.98%). One trade caused the whole largest drawdown. It bought at 12:40 on 2026-02-05, an earnings report day, held through the after-hours report and lost −8.59%. Skipping buys on earnings report days is an obvious refinement, but it was not tested within the 5-generation search, so it is not part of this rule set. Only 37 trades make this weak evidence, and trying 119 variants inflates the best results. Its 18-day window was the last refinement. The 20-day version it replaced returned +11.4% out-of-sample (Sharpe 1.35).

## Paper trial
Run it on AMZN beside the AMZN buy-and-hold strategy for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.
