# "Double bottom" (paper trial)

Intraday mean reversion. In the morning, it buys QBTS when the price bounces off the day's low and then comes back down to it. It sells most of the way back up the bounce, at its stop, or after 3 hours. One position at a time. Never add to an open position.

It uses daily ATR14, day low so far and leg high from `irrm-indicators`. P is the latest completed 1-minute regular-hours close.

## Extra state fields
- `last_entry_date`: the Pacific trading date of the last buy. Default null.

## Extra position fields
- `atr_at_entry`: daily ATR14 at the buy.
- `target`: the take-profit price, fixed at the buy.
- `stops`: `{initial}`
- `stop_reason`: "initial".

## BUY rule
1. Only when the strategy has no open position.
2. Only at a check from 06:50 up to but not including 09:04 Pacific. On half days, which close at 10:00 Pacific, it does not buy.
3. Only if last_entry_date is not today. That is at most one buy per day.
4. BUY when all three are true:
   - the latest completed 1-minute bar is not the bar that set the day low so far
   - leg high − day low so far ≥ 0.15 × daily ATR14
   - P ≤ day low so far + 0.05 × daily ATR14
5. target = day low so far + 0.8 × (leg high − day low so far). Skip the buy if target ≤ the current ask, because the rebound has already happened. A skipped buy does not count toward the daily limit.
6. Make a paper BUY. Record atr_at_entry and target, and set last_entry_date.

## SELL rule
1. Only when the strategy has an open position.
2. **initial** = cost_price − 0.9 × atr_at_entry. This stop is fixed and does not trail. stop_price is the trigger of the position's resting stop-loss order. SELL when that order fills, at its fill price.
3. At each check, SELL at the current bid when the first of these is true:
   - **take_profit:** P ≥ target.
   - **time:** at least 178 minutes have passed since entry_time. That is the check 3 hours after the buy, with 2 minutes' allowance for a check that runs a little early.

## End-of-day liquidation
Applies. Positions are not held overnight.

## Log line additions
- After the MACD section, add `| ATR14d $x.xx, day low $x.xx, leg high $x.xx`.
- The Pos part shows the stop, the target and the time exit.

## Backtest evidence (conventions v2)

QBTS, 2025-01-02 to 2026-12-23 (496 sessions, just under 2 years), $5.00 start, c = the larger of 5 bp or (half a cent + 0.5 bp) per side. The settings are the ones chosen on 2025-01-02 to 2025-09-30, kept fixed for the rest.

| | Double bottom | QBTS buy & hold |
|---|---|---|
| Total return | +196.50% | +5.40% |
| Design period (2025-01-02 to 2025-09-30) | +148.51% (Sharpe 4.11) | +190.52% |
| Test period (2025-10-01 to 2026-12-23) | +19.31% (Sharpe 0.57) | −63.72% |
| Sharpe | 2.11 | — |
| Largest drawdown | −19.23%, inside the test period | −85.44% |
| Trades / hit rate / profit factor | 193 / 64.2% / 1.82 | — |
| Mean trade (t) | +0.60% (3.22) | — |

The stop never filled. The research page's headline figure, +168.43% (test +8.02%), re-chose the settings every month. A live rule set needs fixed settings, so this file uses the fixed ones, which it reports as +196.50%. Six research runs tried more than 42,000 variants on this one stock, which inflates the best results.

## Paper trial
Run it on QBTS for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.

In the backtest, 223 of 371 six-month windows (60%) met this bar.
