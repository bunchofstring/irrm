# "Support-sweep swing" (draft, not live)

Price-level mean reversion. When AMZN trades below its lowest low of the previous 5 sessions in the first hour, it buys the sweep of that support level. It holds overnight and sells at 09:00 Pacific on the next trading session. One position at a time. Never add to an open position.

It uses one daily indicator that `irrm-indicators` does not yet define. Add it there before this rule set goes live:
- **5-session low** = the lowest official daily low of the 5 sessions before today, from split-adjusted official daily bars.

P is the latest completed 1-minute regular-hours close.

## Extra state fields
- `last_entry_date`: the Pacific trading date of the last buy. Default null.

## Extra position fields
- `entry_date`: the Pacific trading date of the buy.
- `low5`: the 5-session low at the buy.

It defines no stop levels, so it places no resting stop order.

## BUY rule
1. Only when the strategy has no open position.
2. Only at checks from 06:34 through 07:30 Pacific.
3. Only if last_entry_date is not today.
4. BUY at the first such check where P < the 5-session low. This includes a session that opens below the 5-session low.
5. Make a paper BUY. Record entry_date and low5, and set last_entry_date.

## SELL rule
1. Only when the strategy has an open position, and only at checks on a trading day after entry_date.
2. **time:** at the first check at or after 09:00 Pacific, SELL at the current bid. The reason is "time".
3. There is no stop-loss and no take-profit. In the backtest the largest loss on a trade was −4.39%. A 1.5 × daily ATR14 stop and 1.0 or 1.5 × daily ATR14 take-profits all made it worse.

## End-of-day liquidation
Does NOT apply. Positions are held overnight by design, for exactly one night.

## Log line additions
- After the MACD section, add `| 5-session low $x.xx (P −0.00% vs low)`.
- The Pos part shows entry_date and "exit next session 09:00".

## Backtest evidence (conventions v1)

AMZN, 2024-11-26 to 2026-12-01 (504 sessions, just over 2 years), $5.00 start, c = 1 bp per side. It was selected in generation 5 of a 5-generation search over 119 variants, using the in-sample period only (2024-11-26 to 2026-04-27).

| | Support-sweep swing | AMZN buy & hold |
|---|---|---|
| Total return | +84.09% | +29.99% |
| In-sample (2024-11-26 to 2026-04-27) | +59.32% (Sharpe 2.20) | +29.32% |
| Out-of-sample (2026-04-28 to 2026-12-01) | +15.54% (Sharpe 1.55) | +1.57% |
| Sharpe / Sortino | 2.01 / 3.94 | 0.43 / 0.67 |
| Largest drawdown | −7.58% (2026-10-15 to 2026-11-20, recovered 2026-11-27) | −30.88% |
| Trades / hit rate / profit factor | 69 / 68.1% / 2.45 | — |
| Mean trade (t) | +0.92% (3.09) | — |
| Break-even cost per side | 45.2 bp (26.4 bp against buy & hold) | — |
| Time in market | 18.7% of session minutes, 13.7% of nights | 100% |

Most of the edge comes from sessions that open below the 5-session low. Requiring the break to happen after the open (not at it) turned the result negative in-sample. The in-sample neighbours (N = 4 to 7 sessions, exits from 08:00 to 12:40 the next day) were all profitable, with the 5-session low and a 09:00 exit the strongest. Fewer than 100 trades make this weak evidence, and trying 119 variants inflates the best results.

## Paper trial
Run it on AMZN beside the AMZN buy-and-hold strategy for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.
