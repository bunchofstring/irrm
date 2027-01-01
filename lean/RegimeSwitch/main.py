# region imports
from AlgorithmImports import *
# endregion
"""IRRM "Regime switch" (strategy/references/regime-switch.md) as a LEAN algorithm.

Paper/backtest only. Every number below comes from the rule-set file; change the
rule set there first (with a maintainer's approval), then here.

How it maps onto LEAN
- Algorithm time zone is Pacific, so every time in the rule file is used as written.
- 1-minute AMZN bars come in; a 5-minute consolidator builds the bars the
  indicators use (MACD 12/26/9, EMA200, Wilder RSI14, simple ATR14).
- A "check" runs in on_data at IRRM's grid times (06:30 + every 4 min, plus 07:05).
  on_data runs after the consolidator, so the 5-minute bar that ends at the check
  time is already counted: "latest completed bar", no look-ahead.
- The resting stop-loss is a real LEAN StopMarketOrder. Its trigger only moves up
  (ticket.update_stop_price), so a stop between checks fills on the 1-minute bars.
- Sizing: IRRM's $5 principal and $100 cap, multiplied by SCALE so that LEAN's whole
  shares round off very little. Returns in percent are unchanged by the scaling.
"""

import math
from datetime import datetime, time as dtime, timedelta

SCALE = 10_000
PRINCIPAL = 5.00 * SCALE
CAP = 100.00 * SCALE
COST = 0.0001  # c = 1 bp per side (backtest conventions v1)

TREND_WINDOW = (dtime(7, 5), dtime(11, 0))     # signal bar end, inclusive
BOUNCE_WINDOW = (dtime(6, 50), dtime(12, 15))
TREND_STOPS = dict(initial=1.5, trailing=4.0, take_profit=None)  # multiples of ATR at entry
BOUNCE_STOPS = dict(initial=1.0, trailing=3.0, take_profit=2.0)


def check_grid():
    first = datetime(2000, 1, 1, 6, 30)
    grid = {(first + timedelta(minutes=4 * k)).time() for k in range(98)}  # 06:30 .. 12:58
    grid.add(dtime(7, 5))  # start of the trend window
    return grid


class IrrmRegimeSwitch(QCAlgorithm):

    def initialize(self):
        self.set_time_zone("America/Los_Angeles")
        self.set_start_date(datetime.strptime(self.get_parameter("start", "2024-11-26"), "%Y-%m-%d"))
        self.set_end_date(datetime.strptime(self.get_parameter("end", "2026-11-17"), "%Y-%m-%d"))
        self.set_cash(PRINCIPAL)

        # IRRM's BigQuery bars are already split-adjusted, so read them RAW. QuantConnect's
        # own cloud data is not, so set the parameter cloud_data=true there.
        adjust = (DataNormalizationMode.SPLIT_ADJUSTED if self.get_parameter("cloud_data", "false") == "true"
                  else DataNormalizationMode.RAW)
        equity = self.add_equity(self.get_parameter("symbol", "AMZN"), Resolution.MINUTE,
                                 data_normalization_mode=adjust)
        equity.set_fee_model(ConstantFeeModel(0))
        equity.set_slippage_model(ConstantSlippageModel(COST))
        equity.set_leverage(1)
        self.symbol = equity.symbol
        self.set_benchmark(self.symbol)  # buy & hold the same symbol

        # Indicators, fed by hand from the 5-minute consolidator.
        self.macd = MovingAverageConvergenceDivergence(12, 26, 9, MovingAverageType.EXPONENTIAL)
        self.ema200 = ExponentialMovingAverage(200)
        self.rsi = RelativeStrengthIndex(14, MovingAverageType.WILDERS)
        self.atr = AverageTrueRange(14, MovingAverageType.SIMPLE)
        self.consolidate(self.symbol, timedelta(minutes=5), self.on_five_minute_bar)
        self.set_warm_up(timedelta(days=14))  # >= 400 five-minute bars

        self.grid = check_grid()
        self.bar = None              # latest completed 5-minute bar: end, close, macd, signal, rsi, atr, ema
        self.prev = None             # the bar before it
        self.last_used_signal_bar = None
        self.pos = None              # open position (dict), or None
        self.trades = []             # closed trades, for the summary

    # ---------- data ----------

    def on_five_minute_bar(self, bar: TradeBar):
        for ind in (self.macd, self.ema200, self.rsi):
            ind.update(bar.end_time, bar.close)
        self.atr.update(bar)
        if not all(i.is_ready for i in (self.macd, self.ema200, self.rsi, self.atr)):
            return
        self.prev = self.bar
        self.bar = dict(end=self.time, close=bar.close,  # self.time is Pacific, = the bar's end
                        macd=self.macd.current.value, signal=self.macd.signal.current.value,
                        rsi=self.rsi.current.value, atr=self.atr.current.value,
                        ema=self.ema200.current.value)

    def on_data(self, data: Slice):
        if self.is_warming_up or not data.bars.contains_key(self.symbol):
            return
        if self.minutes_to_close() <= 10:
            self.end_of_day()  # 12:50 PT on a normal day (see README: half days)
            return
        if self.time.time() in self.grid:
            self.check()

    def minutes_to_close(self):
        sec = self.securities[self.symbol]
        close = sec.exchange.hours.get_next_market_close(sec.local_time, False)
        return (close - sec.local_time).total_seconds() / 60

    # ---------- the check ----------

    def check(self):
        price = self.securities[self.symbol].price
        if self.pos:
            self.manage(price)
            return
        b, p = self.bar, self.prev
        if b is None or p is None or b["end"].date() != self.time.date():
            return  # waiting for today's first bar
        if b["end"] == self.last_used_signal_bar:
            return  # never reuse a signal bar

        mode = "trend" if b["close"] > b["ema"] else "bounce"
        t = b["end"].time()
        if mode == "trend":
            crossover = p["macd"] <= p["signal"] and b["macd"] > b["signal"]
            go = crossover and b["macd"] > 0 and TREND_WINDOW[0] <= t <= TREND_WINDOW[1]
        else:
            go = p["rsi"] < 30 <= b["rsi"] and BOUNCE_WINDOW[0] <= t <= BOUNCE_WINDOW[1]
        if go:
            self.buy(mode, price, b)

    def buy(self, mode, price, bar):
        amount = min(self.portfolio.cash, CAP)
        qty = math.floor(amount / (price * (1 + COST)))
        if qty <= 0:
            return
        ticket = self.market_order(self.symbol, qty, tag=f"BUY {mode}")
        cost = ticket.average_fill_price
        k = TREND_STOPS if mode == "trend" else BOUNCE_STOPS
        atr = bar["atr"]
        initial = cost - k["initial"] * atr
        trailing = cost - k["trailing"] * atr  # peak = cost at the buy
        stop, reason = (initial, "initial") if initial >= trailing else (trailing, "trailing")
        stop = round(stop, 2)
        self.pos = dict(mode=mode, qty=qty, cost=cost, entry=self.time, atr=atr, peak=cost,
                        stop=stop, reason=reason,
                        take_profit=cost + k["take_profit"] * atr if k["take_profit"] else None,
                        stop_ticket=self.stop_market_order(self.symbol, -qty, stop, tag=f"STOP {reason}"))
        self.last_used_signal_bar = bar["end"]
        self.log(f"BUY {mode} {qty} @ {cost:.2f} ATR {atr:.2f} stop {stop:.2f} "
                 f"tp {self.pos['take_profit'] or 0:.2f} | close {bar['close']:.2f} EMA200 {bar['ema']:.2f} RSI {bar['rsi']:.1f}")

    def manage(self, price):
        pos = self.pos
        k = TREND_STOPS if pos["mode"] == "trend" else BOUNCE_STOPS
        pos["peak"] = max(pos["peak"], price)
        levels = {"initial": pos["cost"] - k["initial"] * pos["atr"],
                  "trailing": pos["peak"] - k["trailing"] * pos["atr"]}
        reason = max(levels, key=levels.get)
        new_stop = round(levels[reason], 2)

        if pos["take_profit"] is not None and price >= pos["take_profit"]:
            self.exit_now("take_profit")
            return
        if new_stop > pos["stop"]:  # the trigger only moves up
            pos["stop"], pos["reason"] = new_stop, reason
            pos["stop_ticket"].update_stop_price(new_stop, f"STOP {reason}")

    def end_of_day(self):
        if self.pos:
            self.exit_now("EOD liquidation")

    def exit_now(self, reason):
        self.pos["stop_ticket"].cancel()
        ticket = self.market_order(self.symbol, -self.pos["qty"], tag=reason)
        self.close_trade(ticket.average_fill_price, reason)

    # ---------- bookkeeping ----------

    def on_order_event(self, event: OrderEvent):
        if (self.pos and event.status == OrderStatus.FILLED
                and event.order_id == self.pos["stop_ticket"].order_id):
            self.close_trade(event.fill_price, self.pos["reason"])

    def close_trade(self, fill, reason):
        pos, self.pos = self.pos, None
        ret = fill / pos["cost"] - 1
        self.trades.append(dict(mode=pos["mode"], reason=reason, ret=ret))
        self.log(f"SELL {reason} {pos['qty']} @ {fill:.2f} ({ret:+.2%}) bought {pos['entry']:%Y-%m-%d %H:%M}")

    def on_end_of_algorithm(self):
        n = len(self.trades)
        if n == 0:
            self.log("No trades.")
            return
        rets = [t["ret"] for t in self.trades]
        mean = sum(rets) / n
        sd = (sum((r - mean) ** 2 for r in rets) / (n - 1)) ** 0.5 if n > 1 else 0
        wins = [r for r in rets if r > 0]
        losses = [r for r in rets if r <= 0]
        pf = sum(wins) / -sum(losses) if losses and sum(losses) < 0 else float("inf")
        by = lambda key: {v: sum(1 for t in self.trades if t[key] == v) for v in sorted({t[key] for t in self.trades})}
        self.log(f"IRRM summary: trades {n}, hit rate {len(wins) / n:.1%}, mean trade {mean:+.3%}, "
                 f"t {mean / (sd / n ** 0.5) if sd else 0:.2f}, profit factor {pf:.2f}, "
                 f"modes {by('mode')}, exits {by('reason')}")
