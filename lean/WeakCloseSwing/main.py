# region imports
from AlgorithmImports import *
# endregion
"""IRRM "Weak-close swing" (strategy/references/weak-close-swing.md) as a LEAN algorithm.

Paper/backtest only. Every rule below comes from the rule-set file; change the rule set
there first (with a maintainer's approval), then here. In live mode, deploy it only with
LEAN's "Paper Trading" brokerage: any other brokerage places real orders, which needs a
human's authorization (AGENTS.md).

The same code runs a backtest and a live paper deployment:
- Checks are scheduled events at IRRM's check times: every 4 minutes from 06:30 PT
  (09:30 ET), plus 12:40 PT, up to the last grid time before the close (13:00 PT, or
  10:00 PT on half days, read from LEAN's exchange hours).
- At a check, P is the security's latest price: the close of the latest completed 1-minute
  bar. At the 06:30 check no bar of the day has completed, so P is the previous close.
- RSI2 (LEAN's Wilder RSI(2), at least 250 closes of seed) and SMA3 now = (last 2 daily
  closes + P) / 3 use daily closes up to the previous session, fetched with LEAN's history
  API once a day. In a backtest they come from <data>/equity/usa/daily/<symbol>.zip.
- Fills, backtest: at the OPEN of the first 1-minute bar that starts at or after the check,
  times (1 + c) for a buy or (1 - c) for a sell (irrm-backtest conventions v1).
  Fills, live paper: LEAN's paper brokerage fills at the current price, times (1 +/- c).
- Sizing: whole shares with all available cash. A backtest scales the $5.00 principal by
  1,000,000; a live paper deployment uses the cash balance it is started with.
"""
import math
from datetime import datetime, time, timedelta

COST = 0.0001                 # c per side
SCALE = 1_000_000             # backtest: $5 principal x 1e6
ENTRY_OFF = 370               # 12:40 PT = 15:40 ET, minutes after 09:30 ET
CHECKS_FULL = sorted(set(range(0, 389, 4)) | {ENTRY_OFF})
CHECKS_HALF = list(range(0, 209, 4))
RSI_SEED = 250
DAILY_LOOKBACK = 400          # daily bars fetched each morning


class CostFillModel(FillModel):
    """Market orders fill at `open_price` when the algorithm sets it (backtest: the open of
    the bar that starts at or after the check), else at LEAN's usual price; then +/- c."""

    def __init__(self, cost):
        super().__init__()
        self.cost = cost
        self.open_price = None

    def market_fill(self, asset, order):
        fill = super().market_fill(asset, order)
        if fill.status == OrderStatus.FILLED:
            base = self.open_price if self.open_price else fill.fill_price
            k = 1 + self.cost if order.direction == OrderDirection.BUY else 1 - self.cost
            fill.fill_price = base * k
        self.open_price = None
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
        self.set_cash(5.0 * SCALE)    # ignored live: the paper account's balance applies
        ticker = self.get_parameter("symbol", "AMZN")
        eq = self.add_equity(ticker, Resolution.MINUTE, fill_forward=False,
                             data_normalization_mode=DataNormalizationMode.RAW)
        self.fills = CostFillModel(self.cost)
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

        # One scheduled event per check time; check() skips times after a half day's close.
        for off in CHECKS_FULL:
            h, m = divmod(9 * 60 + 30 + off, 60)
            self.schedule.on(self.date_rules.every_day(self.sym), self.time_rules.at(h, m),
                             lambda off=off: self.check(off))

        self.day = None
        self.entry = None             # dict(date, time, price, qty, why)
        self.last_entry_date = None
        self.pending = None           # backtest: (off, side, reason, time) waiting for the next bar
        self.in_flight = None         # the order sent and not yet filled
        self.trades = []
        self.day_equity = {}          # portfolio value at each session's last bar

    # ---------------------------------------------------------------- daily inputs
    def start_day(self, d):
        self.day = d
        close = self.securities[self.sym].exchange.hours.get_next_market_close(
            datetime.combine(d, time(9, 31)), False)
        self.is_half = close.hour < 16
        self.checks = set(CHECKS_HALF if self.is_half else CHECKS_FULL)
        bars = [b for b in self.history[TradeBar](self.sym, DAILY_LOOKBACK, Resolution.DAILY)
                if b.time.date() < d]
        self.dates = [b.time.date() for b in bars]
        self.closes = [float(b.close) for b in bars]
        rsi = RelativeStrengthIndex(2, MovingAverageType.WILDERS)
        for b in bars:
            rsi.update(b.end_time, b.close)
        self.rsi2 = rsi.current.value if rsi.samples >= RSI_SEED else None

    # ---------------------------------------------------------------- checks
    def check(self, off):
        d = self.time.date()
        if d != self.day:
            self.start_day(d)
        if off not in self.checks or self.pending or self.in_flight or len(self.closes) < 2:
            return
        p = float(self.securities[self.sym].price)
        if p <= 0:
            return
        sma3 = (self.closes[-2] + self.closes[-1] + p) / 3
        decision = None
        if self.entry:
            if d > self.entry["date"]:
                sessions = sum(1 for x in self.dates if x > self.entry["date"]) + 1
                if p > sma3:
                    decision = ("sell", "above_sma3")
                elif sessions >= 3:
                    decision = ("sell", "time")
        elif (off == ENTRY_OFF and not self.is_half and self.last_entry_date != d
              and self.rsi2 is not None and self.rsi2 < 25):
            decision = ("buy", f"rsi2={self.rsi2:.2f}")
        if self.live_mode:
            rsi = f"{self.rsi2:.1f}" if self.rsi2 is not None else "n/a"
            pos = f"holding since {self.entry['date']}" if self.entry else "flat"
            self.log(f"CHECK {self.time:%Y-%m-%d %H:%M} ET | P ${p:.2f} | RSI2 {rsi}, SMA3 now "
                     f"${sma3:.2f} | {pos} | {decision[0].upper() + ' ' + decision[1] if decision else 'no action'}")
        if decision is None:
            return
        if self.live_mode:
            self.execute(decision[0], decision[1], None, self.time)
        else:
            self.pending = (off, decision[0], decision[1], self.time)

    def on_data(self, slice: Slice):
        bar = slice.bars.get(self.sym)
        if bar is None:
            return
        if self.pending and bar.time.date() == self.day:
            k = (bar.time.hour - 9) * 60 + bar.time.minute - 30
            if k >= self.pending[0]:
                _, side, reason, at = self.pending
                self.pending = None
                self.execute(side, reason, bar.open, at)
        self.day_equity[bar.time.date()] = self.portfolio.total_portfolio_value

    # ---------------------------------------------------------------- orders
    def execute(self, side, reason, open_price, at):
        """Send the order; the trade is recorded in on_order_event when it fills, which
        in live mode can be after this returns."""
        price = open_price or float(self.securities[self.sym].price)
        d = self.time.date()
        if side == "buy":
            qty = math.floor(self.portfolio.cash / (price * (1 + self.cost)))
            if qty <= 0:
                return
            self.entry = dict(date=d, time=at, price=None, qty=qty, why=reason.split("=")[-1])
            self.last_entry_date = d
        else:
            qty = -self.entry["qty"]
        self.in_flight = dict(side=side, reason=reason, date=d, time=at)
        self.fills.open_price = open_price
        self.market_order(self.sym, qty, tag=reason)

    def on_order_event(self, ev: OrderEvent):
        f = self.in_flight
        if f is None or ev.status != OrderStatus.FILLED:
            return
        self.in_flight = None
        fill = float(ev.fill_price)
        e = self.entry
        if f["side"] == "buy":
            e["price"] = fill
            self.log(f"BUY {e['qty']} {self.sym.value} at {fill:.4f} ({f['reason']})")
            return
        ret = fill / e["price"] - 1
        self.trades.append(ret)
        self.log(f"TRADE,{e['date']},{e['time']:%H:%M},{f['date']},{f['time']:%H:%M},{e['price']:.6f},"
                 f"{fill:.6f},{e['qty']},{ret:.8f},{e['qty'] * (fill - e['price']):.4f},{f['reason']},{e['why']}")
        self.entry = None

    # ---------------------------------------------------------------- results
    def conventions_ratios(self):
        """Sharpe and Sortino as irrm-backtest conventions define them: on excess returns
        over trading days (equity at each session's close), annualized with 252.
        LEAN's built-in ratios use calendar-day samples and other formulas."""
        days = sorted(self.day_equity)
        prev, ex = self.day_equity[days[0]] if self.live_mode else 5.0 * SCALE, []
        for d in days:
            e = self.day_equity[d]
            rf = self.rf_model.get_interest_rate(d) / 252 if self.rf_model else 0.0
            ex.append(e / prev - 1 - rf)
            prev = e
        n = len(ex)
        if n < 3:
            return n, None, None
        m = sum(ex) / n
        sd = (sum((x - m) ** 2 for x in ex) / (n - 1)) ** 0.5
        down = (sum(min(x, 0) ** 2 for x in ex) / n) ** 0.5
        return n, (m / sd * 252 ** 0.5 if sd else None), (m / down * 252 ** 0.5 if down else None)

    def on_end_of_algorithm(self):
        if self.day_equity:
            n, sharpe, sortino = self.conventions_ratios()
            if sharpe is not None:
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
