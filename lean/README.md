# LEAN in 5 minutes, for IRRM

[QuantConnect LEAN](https://github.com/QuantConnect/Lean) is an open-source backtesting and trading engine. You write one Python class; the engine streams data into it, keeps your indicators up to date, simulates fills, fees and slippage, and reports the statistics.

**Paper only.** This folder is for backtesting. Don't connect LEAN to a real-money brokerage. `AGENTS.md` requires a human's authorization for that.

## 1. The mental model (1 minute)

```
data files / cloud data ──► subscription (add_equity, minute bars)
                               │
                               ├─► consolidator (5-min bars) ──► indicators (MACD, EMA200, RSI, ATR)
                               │
                               └─► on_data(slice)  ◄── your rules run here
                                        │
                                        └─► orders (market_order, stop_market_order) ──► fill model ──► portfolio
```

| IRRM concept | LEAN equivalent |
|---|---|
| A rule-set file | A `QCAlgorithm` subclass (`RegimeSwitch/main.py`) |
| Pacific times in the rules | `self.set_time_zone("America/Los_Angeles")`: `self.time` is then Pacific |
| 5-minute bars built from 1-minute bars | `self.consolidate(symbol, timedelta(minutes=5), handler)` |
| `irrm-indicators` definitions | `MovingAverageConvergenceDivergence`, `ExponentialMovingAverage`, `RelativeStrengthIndex(14, WILDERS)`, `AverageTrueRange(14, SIMPLE)` |
| The check every 4 minutes | `on_data` runs every minute; it acts only at grid times |
| Resting stop-loss (`stop-orders.md`) | `self.stop_market_order(...)`, raised with `ticket.update_stop_price(...)` |
| End-of-day liquidation | Exit when 10 minutes or less remain before the close |
| c = 1 bp per side, $0 commission | `ConstantSlippageModel(0.0001)`, `ConstantFeeModel(0)` |
| Benchmark buy & hold | `self.set_benchmark(symbol)` |
| `strategy/ACTIVE.md` symbol | Parameter `symbol` (`self.get_parameter`) |

Three timing facts that took a test to pin down:
- **`bar.end_time` is in New York (exchange) time; `self.time` is Pacific.** Compare times using `self.time`.
- At the minute a 5-minute bar completes, the consolidator runs **before** `on_data`. A check at 06:35 already sees the 06:30–06:35 bar. That bar is the "latest completed bar", with no look-ahead and no lag.
- A market order placed in `on_data` fills at that minute's close: the price at check time.

## 2. Connect your data sources (2 minutes)

Pick one route per source.

### A. QuantConnect Cloud data (easiest)
In the QuantConnect web IDE, US equity minute data for AMZN, QQQ, CBRS and others is built in. Paste `RegimeSwitch/main.py` into a new Python project and set the project parameter `cloud_data` = `true`. That parameter switches to split-adjusted prices, because cloud data isn't pre-adjusted. Then click Backtest.

### B. Your BigQuery tables, locally (`export_bigquery_to_lean.py`)
Your `irrm-515119.irrm_market_data` tables have AMZN and QQQ (no CBRS). Minute bars run from 2020-11-02 to 2026-12-01. The exporter only runs SELECT queries. It writes LEAN's native format: zipped CSVs with prices × 10000, and minute rows keyed by milliseconds since midnight New York time.

```bash
pip install lean google-cloud-bigquery
```
```bash
gcloud auth application-default login
```
```bash
lean login
```
```bash
mkdir irrm-lean && cd irrm-lean && lean init
```
```bash
python /path/to/irrm/lean/export_bigquery_to_lean.py --data ./data --symbols AMZN QQQ --start 2024-11-01 --end 2026-11-30
```
```bash
lean project-create --language python RegimeSwitch
```
```bash
cp /path/to/irrm/lean/RegimeSwitch/main.py RegimeSwitch/main.py
```
```bash
lean backtest RegimeSwitch
```

`lean backtest` runs the engine in Docker. To change the symbol or dates, edit `"parameters"` in `RegimeSwitch/config.json`, for example `{"symbol": "QQQ", "start": "2025-01-02", "end": "2026-11-17"}`. Start the export about 3 weeks before `start`, because the algorithm warms up its indicators over 14 calendar days.

Notes:
- The bars are already split-adjusted, so the algorithm reads them `RAW`.
- `minute_bars` has no volume, so minute volume is 0. Nothing in the rule sets uses volume.
- There is no bid/ask data, so LEAN fills on trade prices. IRRM fills buys at the ask, so this is slightly kinder. The 1 bp cost covers the difference.

### C. Anything else: a custom data class
This is LEAN's general plug: tell it where the file or URL is (`get_source`) and how to parse one line (`reader`). This one reads the earnings dates the exporter writes. multi-day-stretch and support-sweep-swing need them. It was tested in LEAN.

```python
class EarningsDate(PythonData):
    def get_source(self, config, date, is_live):
        path = os.path.join(Globals.data_folder, "custom", "irrm", "earnings_dates.csv")
        return SubscriptionDataSource(path, SubscriptionTransportMedium.LOCAL_FILE, FileFormat.CSV)

    def reader(self, config, line, date, is_live):
        day, symbol, when = line.split(",")
        if symbol != config.symbol.value:
            return None
        row = EarningsDate()
        row.symbol, row.time, row.value = config.symbol, datetime.strptime(day, "%Y%m%d"), 1
        row["report_time"] = when
        return row

# in initialize():   self.earnings = self.add_data(EarningsDate, "AMZN", Resolution.DAILY).symbol
# in on_data():      if data.contains_key(self.earnings): ...   # arrives at the start of the report day
```

For an HTTP source such as Alpha Vantage's T-bill yield, return a URL with `SubscriptionTransportMedium.REMOTE_FILE`. Pass the API key in with `self.get_parameter("av_key")` so it never sits in the code.

## 3. The most complex strategy: regime switch (2 minutes)

`RegimeSwitch/main.py` ports `strategy/references/regime-switch.md`. Read it top to bottom; it is about 200 lines.

1. **`initialize`**: time zone, dates, $5 principal and $100 cap (scaled; see below), costs, indicators, the 5-minute consolidator and a 14-day warm-up.
2. **`on_five_minute_bar`**: updates the four indicators, and keeps the latest and previous bar's MACD, signal, RSI and ATR. The crossover and the RSI cross each need two bars.
3. **`on_data`**: end-of-day liquidation first, then `check()` at grid times (06:30 + every 4 minutes, plus 07:05).
4. **`check`**: mode = TREND if close > EMA200, else BOUNCE. TREND buys a bullish MACD crossover with MACD > 0 when the signal bar ends 07:05–11:00. BOUNCE buys RSI14 crossing up through 30 when the signal bar ends 06:50–12:15. It never reuses a signal bar.
5. **`buy`**: market buy, then place a resting stop at max(initial, trailing), using ATR at entry: TREND 1.5×/4×, BOUNCE 1×/3× plus a take-profit at 2×.
6. **`manage`**: on each check, raise the peak and the trailing level, and **only ever raise** the stop. In BOUNCE mode, take profit at a check.
7. **`on_order_event`**: catches the stop fill between checks. **`on_end_of_algorithm`**: prints IRRM's trade stats (hit rate, mean trade and t, profit factor, exits by reason). LEAN's report adds Sharpe, drawdown, alpha and beta.

To port another rule set, copy this file and change `check` (entry), `buy` (stop levels) and `manage` (exits). Two of them:
- **original:** the stop is the highest of five levels.
- **weak-close-swing:** daily RSI2, from a second consolidator, or `self.add_equity(..., Resolution.DAILY)` plus `RelativeStrengthIndex(2, WILDERS)`. It has no end-of-day exit.

### Where this differs from IRRM's backtest conventions (v1)
- **Sizing:** LEAN trades whole shares, and $100 buys no AMZN shares. So principal and cap are both × 10,000 ($50,000 and $1,000,000). Percent returns are the same, apart from rounding of under 0.5% per buy.
- **Fill prices:** buys fill at the check minute's close, not the next minute's open. The peak is tracked on trade prices, not the bid. Gap fills of the stop follow LEAN's equity fill model, which may differ from `stop-orders.md` on a gapping bar.
- **Half days:** the end-of-day exit runs 10 minutes before *that day's* close (09:50 PT on half days). IRRM's 12:50 rule would hold the position overnight there.
- **Indicator seeds:** LEAN seeds each EMA with an SMA and runs it continuously. IRRM's checks recompute it over a 400-bar window. After warm-up, the difference is tiny.

## Verified here
In this repo's cloud session (LEAN engine `quantconnect/lean:latest`, Docker):
- The exporter's writers passed unit tests: format, New York time with daylight saving, daily rows, and an existing map file left alone.
- The strategy ran end to end on **synthetic** AMZN-shaped minute bars written by those same writers (2025-01-21 to 2025-06-30). That gave 160 trades (106 BOUNCE, 54 TREND). Exits by reason: 106 initial stop, 4 trailing stop, 26 take-profit and 24 end-of-day. Orders reconciled: 160 buys + 160 stops + 50 market exits = 370.
- The synthetic numbers say nothing about the strategy's edge. The session had no BigQuery credentials for the export, so a real-data run is the first thing to do on your machine.

## Also here: weak-close swing on real data
`WeakCloseSwing/` ports `strategy/references/weak-close-swing.md`. It fills at the next 1-minute open as conventions v1 require, and includes `report.py` for the conventions report. On real AMZN data from BigQuery (2020-11-02 to 2026-11-30), it reproduces the original backtest: 358 trades, t 1.99, the −33.86% drawdown on the same dates, and +98.75% total against +98.97%. See `WeakCloseSwing/README.md`.
