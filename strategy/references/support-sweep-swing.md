# "Support-sweep swing"

Price-level mean reversion. When AMZN trades below its lowest low of the previous 5 sessions in the first hour, it buys the sweep of that support level. It never buys on an earnings report day. It holds overnight and sells at 09:00 Pacific on the next trading session. One position at a time. Never add to an open position.

It uses the daily indicator 5-session low from `irrm-indicators`, and AMZN's earnings report dates. P is the latest completed 1-minute regular-hours close.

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
4. Only if today is not an AMZN earnings report day. AMZN reports after the close, so a buy on that day would hold through the report. If the next report date cannot be confirmed from a read-only source, do not buy. Only a date the company has confirmed counts (for example `verified: true` in Robinhood's earnings data); an estimated or unconfirmed date counts as not confirmed. So do not buy, and log why.
5. BUY at the first such check where P < the 5-session low. This includes a session that opens below the 5-session low.
6. Make a paper BUY. Record entry_date and low5, and set last_entry_date.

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

AMZN, 2024-11-26 to 2026-12-01 (504 sessions, just over 2 years), $5.00 start, c = 1 bp per side. It was selected in generation 5 of a 5-generation search over 119 variants, using the in-sample period only (2024-11-26 to 2026-04-27). The earnings-day skip was added afterwards in a follow-up test of 2 more variants.

| | Support-sweep swing | AMZN buy & hold |
|---|---|---|
| Total return | +104.20% | +29.99% |
| In-sample (2024-11-26 to 2026-04-27) | +59.32% (Sharpe 2.20) | +29.32% |
| Out-of-sample (2026-04-28 to 2026-12-01) | +28.17% (Sharpe 2.59) | +1.57% |
| Sharpe / Sortino | 2.33 / 4.83 | 0.43 / 0.67 |
| Largest drawdown | −6.82% (2025-02-13 to 2025-02-25, recovered 2025-04-01) | −30.88% |
| Trades / hit rate / profit factor | 69 / 69.6% / 2.94 | — |
| Mean trade (t) | +1.07% (3.47) | — |
| Break-even cost per side | 52.7 bp (34.0 bp against buy & hold) | — |
| Time in market | 18.7% of session minutes, 13.7% of nights | 100% |

Without the earnings-day skip, the same rules returned +84.09% (out-of-sample +15.54%, Sharpe 1.55) with a −7.58% drawdown (2026-10-15 to 2026-11-20). No in-sample buy fell on a report day, so the in-sample results are unchanged and the skip rests on one out-of-sample trade. It skips the 2026-10-29 report-day buy (−2.74%), and the strategy bought the next session instead (+7.88%). The skip is a precaution against holding through a report, not a fitted edge. Also skipping the session after a report did worse (+83.51%), because the post-report sweeps were mostly winners.

Most of the edge comes from sessions that open below the 5-session low. Requiring the break to happen after the open (not at it) turned the result negative in-sample. The in-sample neighbours (N = 4 to 7 sessions, exits from 08:00 to 12:40 the next day) were all profitable, with the 5-session low and a 09:00 exit the strongest. Fewer than 100 trades make this weak evidence, and trying 119 variants inflates the best results.

## Paper trial
Run it on AMZN beside the AMZN buy-and-hold strategy for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.
