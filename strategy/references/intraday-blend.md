# "Intraday blend" (paper trial)

Two rules share one QBTS account: buy a deep intraday drop, or buy a stretched downtrend for the day. It is always in cash by the close. One position at a time. Never add to an open position. The rule that bought is the only one that can sell.

It uses daily ATR14, SMA50 and day high so far from `irrm-indicators`. P is the latest completed 1-minute regular-hours close.

## Extra state fields
- `buys_date`: the Pacific trading date that buys_today counts. Default null.
- `buys_today`: `{drop, stretch}`, the number of buys each rule made on buys_date. Default null, which counts as 0 for every rule.

## Extra position fields
- `mode`: "drop" or "stretch": the rule that made the buy.
- `entry_date`: the Pacific trading date of the buy.
- `atr_at_entry`: daily ATR14 at the buy.
- `target`: the take-profit price, fixed at the buy. Null in stretch mode.
- `stops`: `{initial}`.
- `stop_reason`: "initial".

## Mode
- The mode is the rule that made the buy. An open position keeps it until it is sold.
- **Only the rule that bought can sell.** Apply only the exits listed for the position's mode in the SELL rule. Never apply another mode's exits, whatever the other rules' conditions say.
- While a position is open, no other rule can buy.

## BUY rule
1. Only when the strategy has no open position. On half days, which close at 10:00 Pacific, it does not buy.
2. Test the rules in this order: drop, stretch. The first one that is met makes the buy, and the rest are not used at this check:
   - **DROP:** the check is from 06:46 up to but not including 10:34 Pacific, AND day high so far − P ≥ 0.9 × daily ATR14. At most 2 drop buys per day. target = P + 0.5 × (day high so far − P).
   - **STRETCH:** this is the first check at or after 07:30 and before 07:34 Pacific, AND the previous official close ≤ SMA50, AND the last two official closes were both down (the previous close is below the one before it, and that one is below the one before it). At most 1 stretch buy per day. No target.
3. If buys_date is not today, count every rule's buys today as 0.
4. Make a paper BUY. Record mode, entry_date, atr_at_entry and target. Set buys_date to today and add 1 to that rule's count in buys_today.

## SELL rule
1. Only when the strategy has an open position. Look at the position's mode, and apply only that mode's exits:
   - **DROP:**
     - stop: initial = cost_price − 1.0 × atr_at_entry.
     - take_profit: at a check where P ≥ target, SELL at the current bid.
     - end-of-day liquidation from 12:50.
   - **STRETCH:**
     - stop: initial = cost_price − 1.0 × atr_at_entry.
     - end-of-day liquidation from 12:50.
2. The stop is fixed and does not trail. stop_price is the trigger of the position's resting stop-loss order. SELL when that order fills, at its fill price.
3. Put the mode in every sell's reason, for example "take_profit (drop)".

## End-of-day liquidation
Applies. Positions are not held overnight.

## Log line additions
- After the MACD section, add `| ATR14d $x.xx, day high −0.00 ATR, SMA50 $x.xx, buys today drop n / stretch n`.
- The Pos part shows the mode, the stop and the target.

## Backtest evidence (conventions v2)

QBTS, 2025-01-02 to 2026-12-23 (496 sessions, just under 2 years), $5.00 start, c = the larger of 5 bp or (half a cent + 0.5 bp) per side. The settings were chosen on 2025-01-02 to 2026-05-21 and then tested once on the rest.

| | Intraday blend | QBTS buy & hold |
|---|---|---|
| Total return | +320.40% | +5.40% |
| Design period (2025-01-02 to 2026-05-21) | +495.88% (Sharpe 2.90) | +202.63% |
| Test period (2026-05-22 to 2026-12-23) | **−29.45%** (Sharpe −2.20) | −65.17% |
| Sharpe | 1.83 | — |
| Largest drawdown | −38.32%, inside the test period | −85.44% |
| Trades / hit rate / profit factor | 169 / 58.6% / 1.84 | — |
| Mean trade (t) | +0.95% (2.83) | — |

| Rule | Trades | Mean trade | Test trades | Test mean trade |
|---|---|---|---|---|
| drop | 87 | +1.06% | 12 | −0.89% |
| stretch | 82 | +0.82% | 38 | −0.57% |

**It lost money out of sample.** Both of its rules lost in the test period. Six research runs tried more than 42,000 variants on this one stock, which inflates the best results.

## Paper trial
Run it on QBTS for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.

In the backtest, 116 of 371 six-month windows (31%) met this bar.
