# QQQ intraday strategy evolution — 8 generations (Dec 2026)

Research draft from an `irrm-strategy` session. **Nothing here is live.** No rule set was added to `strategy/ACTIVE.md`, and none should be on this evidence (see Verdict).

![Cumulative % return of the final 8 strategies, in-sample shaded](results/strategy_returns.png)

## Brief

- QQQ only. Long only: **no short selling**. Intraday preferred: every strategy is flat by 12:50 PT.
- Start with 8 very different strategies. Run 8 generations of learn → refactor → select → replace.
- Fitness: in-sample Sharpe.
- Death: each generation, the bottom 2 die, plus any strategy with Sharpe < 0 or a drawdown worse than 30%. The top 2 are protected. Each dead slot is refilled at once from the current leaders.
- In-sample: the first 70% of days. Sizing: IRRM default, $5.00 start, $100 cap per trade.
- **Options were allowed but are not included.** No connected source has historical QQQ option prices:
  - Massive: `NOT_ENTITLED` on this plan.
  - Alpha Vantage `HISTORICAL_OPTIONS`: premium endpoint.
  - Robinhood option historicals: options trading is not enabled on the account.
  
  No option prices were modeled or invented.

## Setup

| | |
|---|---|
| Data | BigQuery `irrm-515119.irrm_market_data`: `minute_bars` (QQQ) aggregated to 5-minute bars; `daily_bars` (QQQ, from 2019 for warm-up). 1,537 sessions, 13 half days |
| In-sample | 2020-11-02 → 2025-02-13 (1,076 sessions) |
| Out-of-sample | 2025-02-14 → 2026-12-15 (461 sessions). The search never saw these days |
| Costs | c = 1 bp per side (IRRM default for QQQ). Sensitivity at 0/1/2/5 bp below |
| Risk-free | 3-month T-bill, monthly (Alpha Vantage `TREASURY_YIELD`), ÷ 252 per day |
| Benchmark | QQQ buy & hold from the first open, same $5 start and costs. Price return: dividends ignored, about 0.6%/yr |
| Variants evaluated | **1,238**. The best in-sample Sharpe is inflated by this much search |

Departures from backtest conventions v2:
- Checks run every 5 minutes on 5-minute bars, not every 4 minutes on 1-minute bars. A decision at a bar's close fills at the next bar's open. Stops are tested against 5-minute highs and lows.
- When a stop and a target are hit in the same bar, the stop is assumed to fill first (conservative).
- Trailing-stop peaks update on completed-bar closes.
- No dividends are earned, because nothing is held at a close.
- The engine was cross-checked against a hand calculation (always long 06:35 → 12:50): it matches to the cent. That baseline, holding QQQ intraday every day, returned **−9%** over the six years. QQQ's gains came overnight.

## The 8 starting strategies (generation 0)

1. Opening-range breakout
2. EMA-stretch dip buy
3. MACD momentum (IRRM-original style)
4. Short RSI bounce
5. Gap-down fill
6. Afternoon trend-follow
7. Bollinger squeeze breakout
8. Daily-oversold open-to-close (yesterday's daily RSI2 low → long today)

All 8 had negative in-sample Sharpe after costs and the T-bill hurdle (−0.26 to −2.20).

## Each generation

1. **Learn:** score every gene value in the archive of all variants tried. Mutations favour values that have ranked well.
2. **Refactor:** each living strategy tries 16 mutations. It keeps the best one if that raises in-sample Sharpe by at least 0.02.
3. **Select:** rank by in-sample Sharpe and kill per the death rule. The top 2 never die.
4. **Replace:** fill each dead slot with the best of 32 children of the top 3 leaders. A child is a mutation, a crossover, or a *graft* (the leader's filters and exits on another family's entry rule). A child whose daily returns correlate ≥ 0.95 with a living strategy is rejected as a clone.

Full event log: `results/ga_stdout.txt` and `results/ga_log.json`.

## What happened

![Sharpe by generation](results/generations.png)

- **Generation 1:** refactoring lifted two families above zero:
  - Daily-oversold: by widening the RSI2 trigger and adding a volatility floor.
  - Opening-range breakout: with a low-volatility filter.

  The other six were still below zero and died. All six replacements were bred from the daily-oversold leaders, because they beat every graft and crossover onto other families.
- **Generations 2–8:** the population was one family. It refined its entry window (first 1–5 hours), its exits (2% trail, 3×ATR stop, 4–8×ATR target) and the volatility floor (20-day vol > 0.8%).
  - Best in-sample Sharpe rose from 0.85 to 1.18.
  - Out-of-sample Sharpe of the leader **fell** from −0.41 to −0.81.

  This is overfitting.

The lesson the search learned: **"buy QQQ in the morning after a weak day (daily RSI2 < 35) when volatility isn't dead"**. It worked from 2021 to early 2025, then stopped working.

## Final population (after generation 8), ranked by in-sample Sharpe

| # | id | IS Sharpe | IS return | IS max DD | IS trades | IS t-stat | **OOS Sharpe** | **OOS return** | OOS max DD | Full-period return | @0 / 2 / 5 bp |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | S25 | 1.18 | +80.4% | −8.8% | 566 | 3.02 | **−0.81** | **−7.2%** | −14.2% | +67.3% | +96.5% / +42.5% / −12.0% |
| 2 | S17 | 1.12 | +81.3% | −9.8% | 477 | 2.88 | **−0.24** | **+0.5%** | −16.2% | +82.2% | +108.9% / +59.0% / +5.5% |
| 3 | S19 | 1.07 | +76.0% | −6.1% | 435 | 2.92 | **−0.56** | **−3.3%** | −12.3% | +70.2% | +92.5% / +50.5% / +4.1% |
| 4 | S11 | 1.02 | +77.1% | −7.3% | 323 | 2.72 | **−0.30** | **−2.1%** | −15.9% | +73.4% | +89.9% / +58.3% / +20.4% |
| 5 | S18 | 1.02 | +43.7% | −5.0% | 167 | 3.34 | **−2.04** | **−13.5%** | −13.5% | +24.4% | +30.3% / +18.7% / +3.2% |
| 6 | S24 | 1.01 | +70.8% | −6.9% | 368 | 2.75 | **−0.88** | **−9.1%** | −17.9% | +55.3% | +72.3% / +39.9% / +2.3% |
| 7 | S27 | 1.00 | +67.0% | −10.2% | 556 | 2.66 | **−0.92** | **−9.3%** | −16.3% | +51.5% | +77.4% / +29.4% / −19.4% |
| 8 | S28 | 0.94 | +58.0% | −5.4% | 593 | 2.63 | **−1.35** | **−12.4%** | −13.2% | +38.4% | +63.6% / +17.0% / −29.2% |
| — | QQQ buy & hold | 0.69 | +97.2% | −35.6% | 1 | — | **0.31** | **+16.9%** | −22.9% | +130.5% | — |

All 8 rules use the same entry: long QQQ when the **previous session's daily RSI2 < 35** and **20-day daily volatility > 0.8%**. They differ in filters, window and exits:
- **S25:** entries 06:30–11:30 PT; 3×ATR stop, 4×ATR target, 2% trail; up to 2 entries a day.
- **S17:** entries 06:40–11:40; 3×ATR stop, 8×ATR target, 2% trail; up to 2 a day.
- **S19:** entries 06:30–09:30; 4×ATR target, 2% trail; up to 2 a day.
- **S11:** entries 06:30–08:30; no stop, held to 12:50; up to 2 a day.
- **S18:** adds prev close > SMA100 and gap ≥ −1%; entries 06:30–09:30; 8×ATR target, 2% trail; 1 a day.
- **S24:** entries 06:40–09:40; 6×ATR target, 2% trail.
- **S27:** like S25 with a 06:40 start.
- **S28:** like S25 with a 1% trail.

Exact parameters are in `results/final_population_metrics.csv`.

## Best variant found for each starting family

![Best per family](results/best_per_family_returns.png)

| Family | IS Sharpe | IS return | OOS Sharpe | OOS return |
|---|---|---|---|---|
| Daily-oversold open-to-close | 1.18 | +80.4% | −0.81 | −7.2% |
| Gap-down fill | 0.39 | +23.8% | −1.63 | −7.3% |
| Opening-range breakout | 0.24 | +20.3% | −1.28 | −5.2% |
| MACD momentum | 0.10 | +16.4% | **+0.03** | +7.6% |
| EMA-stretch dip buy | 0.07 | +14.8% | −0.33 | +3.6% |
| Bollinger squeeze breakout | 0.05 | +14.6% | **+0.14** | +8.5% |
| Afternoon trend-follow | −0.33 | +8.7% | −0.74 | +3.4% |
| Short RSI bounce | −0.42 | +3.2% | −0.77 | −2.6% |

Only MACD momentum and Bollinger squeeze held a positive out-of-sample Sharpe, and both were barely positive (≈0). Neither beat buy & hold.

## Verdict

- **No strategy found here should go live.** Each of the 8 finalists beat QQQ buy & hold in-sample on Sharpe (0.94–1.18 vs 0.69), with a quarter of the drawdown. Each one has **negative out-of-sample Sharpe**, and 6 of 8 lost money out-of-sample, while buy & hold made +16.9%.
- The in-sample t-stats (2.6–3.3) look significant, but they come from 1,238 variants. The out-of-sample decline from generation 3 onward shows selection pressure fitting noise.
- Two structural facts limit any long-only intraday QQQ rule:
  - Being long intraday every day lost 9% over the period.
  - Short selling is forbidden, so falling days can only be sat out.
- The most robust finding is negative: **intraday long-only QQQ timing did not add value over these six years after realistic costs.** The one family idea worth keeping is the daily-RSI2 regime filter, and it now needs fresh out-of-sample time.

## Possible next steps

- **Options:** real option-chain history (for example a Massive options plan) would allow defined-risk long calls or call spreads on the same signals. Long calls are long-only.
- **Robustness:** walk-forward re-selection, or protect each family from death for its first 2–3 generations so it can develop.
- **Fitness:** penalise complexity, or use the deflated Sharpe ratio, instead of raw in-sample Sharpe.

## Reproduce

1. Export QQQ 5-minute bars and daily bars from BigQuery. The queries are in `code/parse_bigquery_export.py`; it expects the saved query results.
2. Run `python3 ga.py`, then `python3 report.py` from `code/`. Seed 20261217; the run is deterministic.
