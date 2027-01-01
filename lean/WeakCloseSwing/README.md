# Weak-close swing in LEAN

`main.py` ports `strategy/references/weak-close-swing.md` to a LEAN algorithm (`IrrmWeakCloseSwing`), following irrm-backtest conventions v1. The same code runs a backtest and a live paper deployment. `report.py` turns a backtest's log into the conventions report.

Paper/backtest only. Change the rule set in `strategy/references/` first, with a maintainer's approval, then here.

## Run it

1. Export AMZN minute and daily bars from BigQuery into your LEAN data folder (see `../README.md`, section 2B):
   ```bash
   python3 lean/export_bigquery_to_lean.py --data ~/lean-data --symbols AMZN --start 2019-06-03 --end 2026-11-30
   ```
   The daily bars must start at least 250 sessions before the backtest start, because RSI2 needs a 250-close seed.
2. Copy `main.py` into a LEAN project and run `lean backtest WeakCloseSwing`. Parameters: `start`, `end`, `cost` (c per side, default `0.0001`), `symbol` (default `AMZN`) and `tbill_csv` (an Alpha Vantage `TREASURY_YIELD` csv, 3-month and monthly, used as the risk-free rate). At the end the log has a `CONVENTIONS` line: Sharpe and Sortino as the conventions define them, from LEAN's portfolio value at every session's close.
3. Build the report, with an Alpha Vantage `TREASURY_YIELD` csv (3-month, monthly) for Sharpe and Sortino:
   ```bash
   python3 lean/WeakCloseSwing/report.py --log <Results>/IrrmWeakCloseSwing-log.txt --daily-zip ~/lean-data/equity/usa/daily/amzn.zip --tbill tbill.csv
   ```
   Pass one log per cost (0, 1, 2 and 5 bp) to `--log` to get the cost table as well.

Use the `CONVENTIONS` line or `report.py`, not LEAN's built-in Sharpe and Sortino. Those differ by design, even with data on every session and the T-bill rate set:
- they sample equity on calendar days, weekends included, which lowers volatility by √(252/365);
- they annualize the mean daily return as (1 + mean)^252 − 1 before subtracting the risk-free rate;
- the Sortino uses the variance of the negative daily returns only.

On the run below, LEAN reports a Sharpe of 0.42 and a Sortino of 0.27, against the conventions' 0.57 and 0.86. Without `tbill_csv`, LEAN uses the Fed primary credit rate, and its Sharpe drops to 0.38.

## Run it live, on paper

A live deployment runs every check on its own, at IRRM's check times, with no inputs. Deploy it only with LEAN's **Paper Trading** brokerage, which fills orders inside LEAN and contacts no broker. Any other brokerage places real orders, which needs a human's authorization (`AGENTS.md`).

```bash
lean live deploy WeakCloseSwing --brokerage "Paper Trading" --live-cash-balance "USD:100000"
```

- **Live data:** the CLI asks for a live data provider, which must also supply daily history (for RSI2 and SMA3). Your BigQuery tables hold history only, so they can't feed live mode. Most live providers are paid.
- **Log:** each check logs one line, for example `CHECK 2025-01-02 15:40 ET | P $219.94 | RSI2 6.7, SMA3 now $220.21 | flat | BUY rsi2=6.73`, then a `BUY` line or a `TRADE` line when the order fills.
- **Fills:** the paper brokerage fills at the current price × (1 ± c), not at the next bar's open as the backtest does.
- **Sizing:** whole shares with all the paper cash. IRRM's $5 balance can't buy one AMZN share, so the command starts with $100,000 of paper money; percent returns are what compare with IRRM.
- **Restarts:** the position's entry date is kept in memory only. If you stop and redeploy while holding, the algorithm starts flat and won't manage the old position.
- **Not the IRRM bot:** it keeps its own paper position. It does not read or write the dashboard's state docs, so its trades can differ from your IRRM paper trades.
- **Tested here only as a simulation:** this session has no live data feed and can't reach the CLI's module list, so the command's flags weren't checked against your `lean` version (`lean live deploy --help` lists them). The live code path was run on 2025 data in the backtest engine with live mode forced on: it made the same 58 trades on the same days as the backtest, ending at $6.3578 against $6.3626, the gap coming from filling at the check price instead of the next open.

## How the conventions map onto LEAN
- **Checks:** scheduled events every 4 minutes from 06:30 PT, plus 12:40 PT, up to 13:00 PT (10:00 PT on half days, read from LEAN's exchange hours).
- **P:** the security's price at the check: the close of the latest completed 1-minute bar. At 06:30 no bar of the day has finished, so P is the previous session's official close. This choice reproduces the original engine; skipping the SMA3 test at 06:30 instead gives 351 trades, not 358.
- **Fills:** at the open of the first 1-minute bar that starts at or after the check, × (1 ± c), through `CostFillModel`. Commissions are $0. Trades are recorded when LEAN reports the fill.
- **RSI2 and SMA3:** LEAN's `RelativeStrengthIndex(2, WILDERS)` and the last two closes, on daily bars up to the previous session, fetched once a day with LEAN's history API (in a backtest, from `<data>/equity/usa/daily/<symbol>.zip`).
- **Sizing:** whole shares on a principal scaled ×1,000,000 ($5,000,000). The $100 cap never binds at this balance. The rounding effect is about 0.003% per trade.
- **Time in market** in `report.py` counts every session as 390 minutes, so it reads slightly low on ranges with half days (6.77% against 6.80%).

## Verified here
This was run in this repo's cloud session (engine `quantconnect/lean:latest`, Docker) on real AMZN data from BigQuery `irrm-515119.irrm_market_data`, for 2020-11-02 to 2026-11-30. The session had no BigQuery credentials, only the read-only BigQuery tool. So it did not download every minute bar. It fetched only the check-time prices (P and the next open, rounded to cents) for the 917 sessions where the strategy could be in the market, and wrote them as minute bars, with checksums verified. The other 609 sessions got one bar carrying the official close, so LEAN values the portfolio on all 1,526 sessions. The official daily closes were written with the exporter's `write_daily`.

| | Original engine (`weak-close-swing.md`) | LEAN |
|---|---|---|
| Total return (1 bp) | +98.97% | +98.75% |
| Annualized / volatility | +12.03% / 16.39% | +12.01% / 16.39% |
| Sharpe / Sortino | 0.57 / 0.86 | 0.570 / 0.863 (`CONVENTIONS` line) |
| Largest drawdown | −33.85%, 2022-01-14 → 2022-11-03, recovered 2024-02-22 | −33.86%, same dates |
| Trades / hit rate / profit factor | 358 / 60.9% / 1.41 | 358 / 60.9% / 1.41 |
| Mean trade (t) | +0.21% (1.99) | +0.21% (1.99) |
| Exits | 343 above_sma3, 15 time | 343 above_sma3, 15 time |
| Before 2024-11-26 / from 2024-11-26 | +35.09% / +47.29% | +34.94% / +47.29% |
| Cost 0 / 2 / 5 bp | +113.74% / +85.22% / +49.42% | +113.51% / +85.02% / +49.26% |
| Break-even cost | 10.6 bp | 10.6 bp |

Every calendar year matches within 0.04 points. The small gap comes from rounding prices to cents in this session's download: before 2025, many of the table's AMZN prices have fractions of a cent, and 2025, which has none, matches exactly. A run on the exporter's full minute bars has not been done here. On that data shape the algorithm uses the same rules, but the result is not yet verified.
