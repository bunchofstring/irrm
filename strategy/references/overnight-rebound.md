# "Overnight rebound" (paper trial)

Overnight mean reversion. Just before the close, it buys QBTS when the price has fallen well below the previous close and sits near the low of the day. It sells the next morning at 10:30. It never holds through an earnings report. One position at a time. Never add to an open position.

It uses daily ATR14, day high so far and day low so far from `irrm-indicators`, and QBTS's earnings report dates. P is the latest completed 1-minute regular-hours close.

## Extra state fields
- `last_entry_date`: the Pacific trading date of the last buy. Default null.

## Extra position fields
- `entry_date`: the Pacific trading date of the buy.
- `atr_at_entry`: daily ATR14 at the buy.

It defines no stop levels, so it places no resting stop order.

## BUY rule
1. Only when the strategy has no open position.
2. Only at the first check at or after 12:54 Pacific, and before 12:58. That is one chance per session. This is later than the usual 12:50 cutoff on purpose: the position is meant to be held overnight. On half days, which close at 10:00 Pacific, it does not buy.
3. Only if last_entry_date is not today.
4. Only if the next trading session is not a QBTS earnings report day. QBTS reports before the open, so a buy the day before would hold through the report. Also skip today if it is a report day with the report due after the close. A tentative report date counts as a report date: skip the buy just as for a confirmed date, and log that the date was tentative. If no read-only source gives a next report date, this rule does not block the buy: buy as the other rules say, and log that no date was found.
5. BUY when both are true:
   - P ≤ previous official close − 0.4 × daily ATR14
   - (P − day low so far) ÷ (day high so far − day low so far) ≤ 0.20
6. Make a paper BUY. Record entry_date and atr_at_entry, and set last_entry_date.

## SELL rule
1. Only when the strategy has an open position, and only on a trading day after entry_date.
2. At the first check at or after 10:30 Pacific, SELL at the current bid. On a half day, use the first check at or after 09:58 instead. The reason is "morning_exit".
3. There is no other exit. There is no stop-loss, so an overnight gap down is taken in full. The largest loss on a trade in the backtest was −10.67%.

## End-of-day liquidation
Does NOT apply. Positions are held overnight by design.

## Log line additions
- After the MACD section, add `| ATR14d $x.xx, vs prev close −0.00 ATR, range pos 0.00`.
- The Pos part shows entry_date and "sell from 10:30 next day".

## Backtest evidence (conventions v2)

QBTS, 2025-01-02 to 2026-12-23 (496 sessions, just under 2 years), $5.00 start, c = the larger of 5 bp or (half a cent + 0.5 bp) per side. The settings were chosen on 2025-01-02 to 2026-05-21 and then tested once on the rest.

| | Overnight rebound | QBTS buy & hold |
|---|---|---|
| Total return | +174.03% | +5.40% |
| Design period (2025-01-02 to 2026-05-21) | +130.44% (Sharpe 1.43) | +202.63% |
| Test period (2026-05-22 to 2026-12-23) | +18.91% (Sharpe 0.89) | −65.17% |
| Sharpe | 1.29 | — |
| Largest drawdown | −17.64% | −85.44% |
| Trades / hit rate / profit factor | 84 / 53.6% / 1.85 | — |
| Mean trade (t) | +1.41% (1.95) | — |

The mean trade is just short of statistically meaningful. Six research runs tried more than 42,000 variants on this one stock, which inflates the best results. This is one of the two strategies the research suggested for a paper trial.

## Paper trial
Run it on QBTS beside the QBTS buy-and-hold strategy for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.

In the backtest, 93 of 371 six-month windows (25%) met this bar.
