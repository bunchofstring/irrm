# "Weak-close swing" (paper trial)

Daily mean reversion. Buys AMZN late in the session after a short run of weak closes, holds overnight, and sells when the price climbs back above its 3-day average or after 3 sessions. One position at a time. Never add to an open position.

It uses the daily indicators in the "Daily indicators" section of `irrm-indicators`: RSI2 and SMA3 now. RSI2 uses only closes known before today's open, so it is the same at every check of the day.

## Extra state fields
- `last_entry_date`: the Pacific trading date of the last buy. Default null.

## Extra position fields
- `entry_date`: the Pacific trading date of the buy.
- `entry_rsi2`: the RSI2 value at the buy.

It defines no stop levels, so it places no resting stop order.

## BUY rule
1. Only when the strategy has no open position.
2. Only at the first check at or after 12:40 Pacific, and before 12:50. On half days, which close at 10:00 Pacific, it does not buy.
3. Only if last_entry_date is not today.
4. BUY when RSI2 < 25.
5. Make a paper BUY. Record entry_date and entry_rsi2, and set last_entry_date.

There is no IBS filter, and no SMA200 or other trend filter.

## SELL rule
1. Only when the strategy has an open position, and only at checks on a trading day after entry_date.
2. Let P be the latest completed 1-minute close. At each check, SELL at the current bid when the first of these is true:
   - **above_sma3:** P > SMA3 now.
   - **time:** this is the 3rd trading session after entry_date or later.
3. There is no stop-loss. In the six-year backtest the largest loss on a trade was −10.89%.

## End-of-day liquidation
Does NOT apply. Positions are held overnight by design.

## Log line additions
- After the MACD section, add `| RSI2 00.0, SMA3 now $x.xx`.
- The Pos part shows entry_date and "exit > SMA3 or day 3".

## Backtest evidence (conventions v1)

AMZN, 2020-11-02 to 2026-11-30 (1,526 sessions, about 6 years), $5.00 start, c = 1 bp per side. Data: BigQuery `irrm-515119.irrm_market_data` 1-minute and daily bars; 3-month T-bill yields from Alpha Vantage (November 2026 reuses October). The engine reproduces the six-year result of the previous entry rule exactly.

| | Weak-close swing | AMZN buy & hold |
|---|---|---|
| Total return | +98.97% | +69.05% |
| Annualized return | +12.03% | +9.06% |
| 2020-11-02 to 2024-11-25 (before the design data) | +35.09% (Sharpe 0.35) | +31.62% |
| 2024-11-26 to 2026-11-30 (the design data) | +47.29% (Sharpe 1.02, largest drawdown −10.67%) | +28.44% |
| Sharpe / Sortino | 0.57 / 0.86 | 0.33 / 0.48 |
| Largest drawdown | −33.85% (2022-01-14 to 2022-11-03, recovered 2024-02-22) | −56.14% |
| Trades / hit rate / profit factor | 358 / 60.9% / 1.41 | — |
| Average win / average loss | +1.20% / −1.32% | — |
| Mean trade (t) | +0.21% (1.99) | — |
| Exits | 343 above_sma3, 15 time | — |
| Break-even cost per side | 10.6 bp (3.3 bp against buy & hold) | — |
| Time in market | 6.8% of session minutes, 27.9% of nights | 100% |

By calendar year: 2020 (Nov–Dec) +9.2%, 2021 +9.6%, 2022 −23.5%, 2023 +25.1%, 2024 +15.1%, 2025 +28.6%, 2026 (to Nov 30) +17.3%.

Over the same range, the previous entry rule (RSI2 now < 25 and IBS now ≤ 0.30) earned +49.85% with a −38.81% largest drawdown, and +2.71% before 2024-11-26.

This entry rule was chosen after the six-year results were seen. It was one of 5 entry filters compared on the full range, on top of the 87 variants of the original search, so no part of the range is out-of-sample and the result is inflated. The mean-trade t-statistic of 1.99 is just under the conventions' threshold of 2. The −33.85% drawdown in 2022 is more than three times the paper trial's 10% limit.

## Paper trial
Run it on AMZN beside the AMZN buy-and-hold strategy for 6 months. A human maintainer then reviews it:
- **Keep** it if its return is positive and its largest drawdown is under 10%.
- **Otherwise remove** it from `strategy/ACTIVE.md`.
