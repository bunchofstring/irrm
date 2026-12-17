# region imports
from AlgorithmImports import *
# endregion
"""IRRM "Weak-close swing" (strategy/references/weak-close-swing.md) as a LEAN algorithm.

Paper/backtest only. Every rule below comes from the rule-set file; change the rule set
there first (with a maintainer's approval), then here.

How it follows irrm-backtest conventions v1
- Checks run every 4 minutes from 06:30 PT (09:30 ET), plus 12:40 PT, up to the last grid
  time before the close (13:00 PT, or 10:00 PT on half days).
- A check at T uses P = the close of the latest 1-minute bar that started before T. At the
  06:30 check no bar of the day has completed, so P is the previous session's close.
- A decision at T fills at the OPEN of the first 1-minute bar that starts at or after T,
  times (1 + c) for a buy or (1 - c) for a sell (NextOpenFillModel). Commissions are $0.
- RSI2 is LEAN's Wilder RSI(2) on official daily closes up to the previous session
  (at least 250 closes of seed). SMA3 now = (last 2 official closes + P) / 3.
- Sizing: LEAN trades whole shares, so the $5.00 principal is scaled by 1,000,000. The
  $100 cap never binds at this balance. Percent returns match to about 0.003% per trade.

Data: minute bars in <data>/equity/usa/minute/amzn/ and official daily closes in
<data>/equity/usa/daily/amzn.zip, both as written by ../export_bigquery_to_lean.py.
"""
import math
import zipfile
from datetime import datetime, date, time

COST = 0.0001                 # c per side
SCALE = 1_000_000             # $5 principal x 1e6
ENTRY_OFF = 370               # 12:40 PT = 15:40 ET, minutes after 09:30 ET
CHECKS_FULL = sorted(set(range(0, 389, 4)) | {ENTRY_OFF})
CHECKS_HALF = list(range(0, 209, 4))
RSI_SEED = 250


class NextOpenFillModel(FillModel):
    """Market orders fill at the open of the current bar, +/- c. The algorithm sends the
    order while handling the first bar that starts at or after the check time."""

    def __init__(self, cost):
        super().__init__()
        self.cost = cost
        self.open_price = None

    def market_fill(self, asset, order):
        fill = super().market_fill(asset, order)
        if fill.status == OrderStatus.FILLED and self.open_price:
            k = 1 + self.cost if order.direction == OrderDirection.BUY else 1 - self.cost
            fill.fill_price = self.open_price * k
        return fill


class MonthlyRateModel:
    """Risk-free rate from a monthly yield table; a month missing from the table reuses
    the latest month before it."""

    def __init__(self, path):
        self.rates = {}
        for line in open(path):
            f = line.strip().split(",")
            if len(f) == 2 and f[0][:4].isdigit():
                self.rates[f[0][:7]] = float(f[1]) / 100
        self.months = sorted(self.rates)

    def get_interest_rate(self, date):
        m = f"{date.year:04d}-{date.month:02d}"
        known = [x for x in self.months if x <= m]
        return self.rates[known[-1]] if known else 0.0


class IrrmWeakCloseSwing(QCAlgorithm):

    def initialize(self):
        self.set_time_zone("America/New_York")
        self.set_start_date(datetime.strptime(self.get_parameter("start", "2020-11-02"), "%Y-%m-%d"))
        self.set_end_date(datetime.strptime(self.get_parameter("end", "2026-11-30"), "%Y-%m-%d"))
        self.cost = float(self.get_parameter("cost", str(COST)))
        self.set_cash(5.0 * SCALE)
        ticker = self.get_parameter("symbol", "AMZN")
        eq = self.add_equity(ticker, Resolution.MINUTE, fill_forward=False,
                             data_normalization_mode=DataNormalizationMode.RAW)
        self.fills = NextOpenFillModel(self.cost)
        eq.set_fill_model(self.fills)
        eq.set_fee_model(ConstantFeeModel(0))
        eq.set_slippage_model(NullSlippageModel())
        eq.set_leverage(1)
        self.sym = eq.symbol
        self.set_benchmark(self.sym)
        # Risk-free rate for LEAN's Sharpe/Sortino: 3-month T-bill yields, as the conventions
        # use (an Alpha Vantage TREASURY_YIELD csv: timestamp,value in percent, monthly).
        # Without it LEAN uses its default, the Fed primary credit rate.
        tbill = self.get_parameter("tbill_csv", "")
        self.rf_model = MonthlyRateModel(tbill) if tbill else None
        if self.rf_model:
            self.set_risk_free_interest_rate_model(self.rf_model)
        self.day_equity = {}          # LEAN's portfolio value at each session's last bar

        # Official daily closes from the exporter's daily file.
        path = self.get_parameter("daily_zip", f"{Globals.data_folder}/equity/usa/daily/{ticker.lower()}.zip")
        with zipfile.ZipFile(path) as z:
            rows = z.read(z.namelist()[0]).decode().splitlines()
        self.dates, self.close = [], {}
        for line in filter(None, rows):
            f = line.replace(" 00:00", "").split(",")
            d = datetime.strptime(f[0], "%Y%m%d").date()
            self.dates.append(d)
            self.close[d] = int(f[4]) / 10000
        self.idx = {d: i for i, d in enumerate(self.dates)}
        rsi = RelativeStrengthIndex(2, MovingAverageType.WILDERS)
        self.rsi_before = {}
        for d in self.dates:
            self.rsi_before[d] = rsi.current.value if rsi.samples >= RSI_SEED else None
            rsi.update(datetime.combine(d, time()), self.close[d])

        self.day = None
        self.entry = None             # dict(date, time, price, qty, why)
        self.last_entry_date = None
        self.trades = []

    # ---------------------------------------------------------------- helpers
    def prior_close(self, d, back):
        return self.close[self.dates[self.idx[d] - back]]

    def start_day(self, d):
        self.day = d
        close = self.securities[self.sym].exchange.hours.get_next_market_close(
            datetime.combine(d, time(9, 31)), False)
        self.is_half = close.hour < 16
        self.todo = list(CHECKS_HALF if self.is_half else CHECKS_FULL)
        self.last_close = None

    # ---------------------------------------------------------------- data
    def on_data(self, slice: Slice):
        bar = slice.bars.get(self.sym)
        if bar is None:
            return
        d = bar.time.date()
        if d != self.day:
            self.start_day(d)
        k = (bar.time.hour - 9) * 60 + bar.time.minute - 30      # bar start, minutes after 09:30 ET
        # Every check at or before this bar's start uses only bars that started before it,
        # and fills at this bar's open: the first bar that starts at or after the check.
        while self.todo and self.todo[0] <= k:
            off = self.todo.pop(0)
            p = self.last_close if self.last_close is not None else self.prior_close(d, 1)
            self.check(d, off, p, bar)
        self.last_close = bar.close
        self.day_equity[d] = self.portfolio.total_portfolio_value

    def check(self, d, off, p, bar):
        if self.entry:
            if d <= self.entry["date"]:
                return
            sma3 = (self.prior_close(d, 2) + self.prior_close(d, 1) + p) / 3
            if p > sma3:
                self.sell(d, bar, "above_sma3")
            elif self.idx[d] - self.idx[self.entry["date"]] >= 3:
                self.sell(d, bar, "time")
            return
        if off != ENTRY_OFF or self.is_half or self.last_entry_date == d:
            return
        r = self.rsi_before.get(d)
        if r is not None and r < 25:
            self.buy(d, bar, r)

    # ---------------------------------------------------------------- orders
    def buy(self, d, bar, r):
        self.fills.open_price = bar.open
        qty = math.floor(self.portfolio.cash / (bar.open * (1 + self.cost)))
        t = self.market_order(self.sym, qty, tag=f"rsi2={r:.2f}")
        self.entry = dict(date=d, time=bar.time, price=t.average_fill_price, qty=qty, why=f"{r:.2f}")
        self.last_entry_date = d

    def sell(self, d, bar, reason):
        self.fills.open_price = bar.open
        e = self.entry
        t = self.market_order(self.sym, -e["qty"], tag=reason)
        fill = t.average_fill_price
        ret = fill / e["price"] - 1
        self.trades.append(ret)
        self.log(f"TRADE,{e['date']},{e['time']:%H:%M},{d},{bar.time:%H:%M},{e['price']:.6f},"
                 f"{fill:.6f},{e['qty']},{ret:.8f},{e['qty'] * (fill - e['price']):.4f},{reason},{e['why']}")
        self.entry = None

    def conventions_ratios(self):
        """Sharpe and Sortino as irrm-backtest conventions define them: on excess returns
        over trading days (equity at each session's close), annualized with 252.
        LEAN's built-in ratios use calendar-day samples and other formulas."""
        days = sorted(self.day_equity)
        prev, ex = 5.0 * SCALE, []
        for d in days:
            e = self.day_equity[d]
            rf = self.rf_model.get_interest_rate(d) / 252 if self.rf_model else 0.0
            ex.append(e / prev - 1 - rf)
            prev = e
        n = len(ex)
        m = sum(ex) / n
        sd = (sum((x - m) ** 2 for x in ex) / (n - 1)) ** 0.5
        down = (sum(min(x, 0) ** 2 for x in ex) / n) ** 0.5
        return n, m / sd * 252 ** 0.5, m / down * 252 ** 0.5

    def on_end_of_algorithm(self):
        n, sharpe, sortino = self.conventions_ratios()
        self.log(f"CONVENTIONS sessions={n} sharpe={sharpe:.3f} sortino={sortino:.3f} "
                 f"risk_free={'T-bill csv' if self.rf_model else 'none'}")
        if self.entry:
            self.log(f"OPEN,{self.entry}")
        n = len(self.trades)
        if n > 1:
            m = sum(self.trades) / n
            sd = (sum((x - m) ** 2 for x in self.trades) / (n - 1)) ** 0.5
            self.log(f"SUMMARY trades={n} mean={m * 100:.4f}% t={m / (sd / n ** 0.5):.2f} "
                     f"equity={self.portfolio.total_portfolio_value / SCALE:.4f}")
