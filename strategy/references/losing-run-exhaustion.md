# "Losing-run exhaustion" (paper trial)

Intraday mean reversion. It buys QBTS after the price has fallen in three straight 8-minute steps. It sells when half of that fall is regained, at its stop, or after 3 hours. One position at a time. Never add to an open position.

It uses daily ATR14 and the closes 8, 16 and 24 minutes ago from `irrm-indicators`. P is the latest completed 1-minute regular-hours close.

## Extra state fields
- `buys_date`: the Pacific trading date that buys_today counts. Default null.
- `buys_today`: the number of buys made on buys_date. Default null, which counts as 0.

## Extra position fields
- `atr_at_entry`: daily ATR14 at the buy.
- `target`: the take-profit price, fixed at the buy.
- `stops`: `{initial}`
- `stop_reason`: "initial".

## BUY rule
1. Only when the strategy has no open position.
2. Only at a check from 06:58 up to but not including 11:34 Pacific. On half days, which close at 10:00 Pacific, it does not buy.
3. At most 2 buys per day. If buys_date is not today, count buys_today as 0.
4. BUY when both are true:
   - close 24 minutes ago > close 16 minutes ago > close 8 minutes ago > P
   - fall = close 24 minutes ago − P, and fall ≥ 0.35 × daily ATR14
5. target = P + 0.5 × fall. Skip the buy if target ≤ the current ask, because the rebound has already happened. A skipped buy does not count toward the daily limit.
6. Make a paper BUY. Record atr_at_entry and target, set buys_date to today and add 1 to buys_today.

## SELL rule
1. Only when the strategy has an open position.
2. **initial** = cost_price − 0.8 × atr_at_entry. This stop is fixed and does not trail. stop_price is the trigger of the position's resting stop-loss order. SELL when that order fills, at its fill price.
3. At each check, SELL at the current bid when the first of these is true:
   - **take_profit:** P ≥ target.
   - **time:** at least 178 minutes have passed since entry_time. That is the check 3 hours after the buy, with 2 minutes' allowance for a check that runs a little early.

## End-of-day liquidation
Applies. Positions are not held overnight.

## Log line additions
- After the MACD section, add `| ATR14d $x.xx, closes 24/16/8 min ago $x.xx/$x.xx/$x.xx, P $x.xx`.
- The Pos part shows the stop, the target and the time exit.

## Backtest evidence (conventions v2)

QBTS, 2025-01-02 to 2026-12-23 (496 sessions, just under 2 years), $5.00 start, c = the larger of 5 bp or (half a cent + 0.5 bp) per side. The settings are the ones chosen on 2025-01-02 to 2025-09-30, kept fixed for the rest.

| | Losing-run exhaustion | QBTS buy & hold |
|---|---|---|
| Total return | +239.55% | +5.40% |
| Design period (2025-01-02 to 2025-09-30) | +171.15% (Sharpe 4.51) | +190.52% |
| Test period (2025-10-01 to 2026-12-23) | +25.23% (Sharpe 0.78) | −63.72% |
| Sharpe | 2.43 | — |
| Largest drawdown | −11.77%, inside the test period | −85.44% |
| Trades / hit rate / profit factor | 176 / 69.3% / 2.02 | — |
| Mean trade (t) | +0.73% (3.92) | — |

The research page's headline figure, +182.63% (test +4.23%), re-chose the settings every month. A live rule set needs fixed settings, so this file uses the fixed ones, which it reports as +239.55%. Six research runs tried more than 42,000 variants on this one stock, which inflates the best results. This is one of the two strategies the research suggested for a paper trial.

## Paper trial
Run it on QBTS beside the QBTS buy-and-hold strategy for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.

In the backtest, 140 of 371 six-month windows (38%) met this bar.
