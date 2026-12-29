# "First-signal blend" (paper trial)

Three intraday mean-reversion rules share one QBTS account, and whichever signals first makes the buy: a sharp fall in a choppy market, a double bottom, or a losing run. One position at a time. Never add to an open position. The rule that bought is the only one that can sell.

It uses daily ATR14, day low so far, leg high, the closes 8, 16, 24 and 32 minutes ago, and the 32-minute reversal correlation from `irrm-indicators`. P is the latest completed 1-minute regular-hours close.

## Extra state fields
- `buys_date`: the Pacific trading date that buys_today counts. Default null.
- `buys_today`: the number of buys made on buys_date, by all three rules together. Default null, which counts as 0.

## Extra position fields
- `mode`: "chop", "double_bottom" or "losing_run": the rule that made the buy.
- `atr_at_entry`: daily ATR14 at the buy.
- `target`: the take-profit price, fixed at the buy.
- `stops`: `{initial}`
- `stop_reason`: "initial".

## Mode
- The mode is the rule that made the buy. An open position keeps it until it is sold.
- **Only the rule that bought can sell.** The target is the one that rule set at the buy. Never replace it with another rule's target, and never sell or change the stop because another rule signals.
- While a position is open, no other rule can buy.

## BUY rule
1. Only when the strategy has no open position. On half days, which close at 10:00 Pacific, it does not buy.
2. At most 3 buys per day, all rules together. If buys_date is not today, count buys_today as 0.
3. Test the rules in this order. The first one that is met decides, and the rest are not used at this check:
   - **CHOP:** the check is from 07:06 up to but not including 12:04 Pacific, AND fall ≥ 0.4 × daily ATR14, where fall = close 32 minutes ago − P, AND the 32-minute reversal correlation ≤ 0. target = P + 0.75 × fall.
   - **DOUBLE_BOTTOM:** the check is from 06:50 up to but not including 09:04 Pacific, AND the latest completed 1-minute bar is not the bar that set the day low so far, AND leg high − day low so far ≥ 0.15 × daily ATR14, AND P ≤ day low so far + 0.05 × daily ATR14. target = day low so far + 0.75 × (leg high − day low so far).
   - **LOSING_RUN:** the check is from 06:58 up to but not including 11:34 Pacific, AND close 24 minutes ago > close 16 minutes ago > close 8 minutes ago > P, AND fall ≥ 0.35 × daily ATR14, where fall = close 24 minutes ago − P. target = P + 0.75 × fall.
4. Skip the buy if target ≤ the current ask, because the rebound has already happened. A skipped buy does not count toward the daily limit.
5. Make a paper BUY. Record mode, atr_at_entry and target, set buys_date to today and add 1 to buys_today.

## SELL rule
1. Only when the strategy has an open position.
2. **initial** = cost_price − 0.6 × atr_at_entry. This stop is fixed and does not trail. stop_price is the trigger of the position's resting stop-loss order. SELL when that order fills, at its fill price.
3. At each check, SELL at the current bid when the first of these is true:
   - **take_profit:** P ≥ target.
   - **time:** at least 178 minutes have passed since entry_time. That is the check 3 hours after the buy, with 2 minutes' allowance for a check that runs a little early.
4. The three modes share these stop and time limits, and differ only in their target. Put the mode in every sell's reason, for example "take_profit (chop)".

## End-of-day liquidation
Applies. Positions are not held overnight.

## Log line additions
- After the MACD section, add `| ATR14d $x.xx, day low $x.xx, leg high $x.xx, closes 32/24/16/8 min ago $x.xx/$x.xx/$x.xx/$x.xx, buys today n`. Add `, RevCorr −0.00` at a check that needed it.
- The Pos part shows the mode, the stop, the target and the time exit.

## Backtest evidence (conventions v2)

QBTS, 2025-01-02 to 2026-12-23 (496 sessions, just under 2 years), $5.00 start, c = the larger of 5 bp or (half a cent + 0.5 bp) per side. The settings are the ones chosen on 2025-01-02 to 2025-09-30, kept fixed for the rest.

| | First-signal blend | QBTS buy & hold |
|---|---|---|
| Total return | +285.77% | +5.40% |
| Design period (2025-01-02 to 2025-09-30) | +377.22% (Sharpe 4.72) | +190.52% |
| Test period (2025-10-01 to 2026-12-23) | **−19.16%** (Sharpe −0.52) | −63.72% |
| Sharpe | 1.88 | — |
| Largest drawdown | −28.87%, inside the test period | −85.44% |
| Trades / hit rate / profit factor | 321 / 58.6% / 1.49 | — |
| Mean trade (t) | +0.47% (2.77) | — |

| Rule | Trades | Mean trade | Test trades | Test mean trade |
|---|---|---|---|---|
| chop | 49 | +1.06% | 22 | +0.04% |
| double_bottom | 151 | +0.40% | 93 | +0.20% |
| losing_run | 121 | +0.31% | 65 | −0.53% |

**It lost money out of sample.** The research page's headline figure, +316.31% (test −13.40%), re-chose the settings every month. A live rule set needs fixed settings, so this file uses the fixed ones, which it reports as +288.59%. The replay of this file gave +285.77%, with the same 321 trades and the same test-period return. The small difference is in the design period and was not traced. Six research runs tried more than 42,000 variants on this one stock, which inflates the best results.

## Paper trial
Run it on QBTS for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.

In the backtest, 48 of 371 six-month windows (13%) met this bar.
