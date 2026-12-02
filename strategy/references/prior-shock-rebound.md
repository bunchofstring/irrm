# "Prior-shock rebound" (draft, not live)

Intraday mean reversion of a daily shock. When AMZN fell at least 2% in the previous session and has not already bounced more than 1% overnight, it buys at the first check after the open. It sells at a take-profit of 0.75 daily ATRs above the cost price, or at the end of the day. One position at a time. Never add to an open position.

It uses two daily indicators that `irrm-indicators` does not yet define. Add them there before this rule set goes live:
- **Previous-session return** = (previous session's official close) ÷ (official close two sessions ago) − 1.
- **Daily ATR14** = the simple average of the true range of the 14 sessions before today, from official daily bars. True range = max(high − low, |high − previous close|, |low − previous close|).

It also uses the opening gap from the "Daily indicators" section of `irrm-indicators`.

## Extra state fields
- `last_entry_date`: the Pacific trading date of the last buy. Default null.

## Extra position fields
- `prev_return`, `gap`: the signal values at the buy.
- `target`: cost_price + 0.75 × daily ATR14.

It defines no stop levels, so it places no resting stop order.

## BUY rule
1. Only when the strategy has no open position.
2. Only at the first check at or after 06:34 Pacific, and before 06:38. That is one chance per session.
3. Only if last_entry_date is not today.
4. BUY when both are true:
   - the previous-session return ≤ −2.00%
   - the opening gap ≤ +1.00%
5. Make a paper BUY. Record prev_return, gap and target, and set last_entry_date.

## SELL rule
1. Only when the strategy has an open position.
2. **take_profit:** at a check where the current BID ≥ target, SELL at the current bid. The reason is "take_profit".
3. There is no stop-loss. In the backtest the largest loss on a trade was −1.90%, and a 1.5 × daily ATR14 stop never triggered.

## End-of-day liquidation
Applies. Positions are not held overnight.

## Log line additions
- After the MACD section, add `| Prev session -0.00%, gap +0.00%, dATR14 $x.xx`.
- The Pos part shows the target.

## Backtest evidence (conventions v1)

AMZN, 2024-11-26 to 2026-12-01 (504 sessions, just over 2 years), $5.00 start, c = 1 bp per side. It was selected in generation 5 of a 5-generation search over 119 variants, using the in-sample period only (2024-11-26 to 2026-04-27).

| | Prior-shock rebound | AMZN buy & hold |
|---|---|---|
| Total return | +53.34% | +29.99% |
| In-sample (2024-11-26 to 2026-04-27) | +44.97% (Sharpe 2.49) | +29.32% |
| Out-of-sample (2026-04-28 to 2026-12-01) | +5.77% (Sharpe 0.87) | +1.57% |
| Sharpe / Sortino | 2.09 / 7.93 | 0.43 / 0.67 |
| Largest drawdown | −3.05% | −30.88% |
| Trades / hit rate / profit factor | 49 / 67.3% / 4.79 | — |
| Mean trade (t) | +0.89% (4.14) | — |
| Break-even cost per side | 44.6 bp (18.0 bp against buy & hold) | — |
| Time in market | 8.3% of session minutes, no nights | 100% |

The out-of-sample Sharpe (0.87) is well below the in-sample Sharpe (2.49), so expect the edge to be smaller than the full-range figures suggest. The take-profit (0.75 ATR) was the last refinement and adds little: the same rule set without a take-profit returned +52.3% in-sample and +5.4% out-of-sample. Fewer than 100 trades make this weak evidence, and trying 119 variants inflates the best results.

## Paper trial
Run it on AMZN beside the AMZN buy-and-hold strategy for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.
