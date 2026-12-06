"""Rule sets: crossover buys, every stop type, take-profits and every time window."""
import unittest

import numpy as np

import helpers  # noqa: F401  (sys.path)
from helpers import World, wave
from irrm import indicators
from irrm.clock import at_pt, iso
from irrm.rules.original import Original
from irrm.rules.regime_switch import RegimeSwitch

N_PRIOR = 6 * 78


def find_cross(prior, today, want_pos):
    """First today index i where bar i has a bullish crossover with MACD >0 (want_pos) or <0."""
    import pandas as pd
    allc = prior + today
    for i in range(5, len(today)):
        c = np.array(allc[: N_PRIOR + i + 1])
        df = pd.DataFrame({"t": pd.date_range("2026-12-01", periods=len(c), freq="5min", tz="UTC"), "o": c, "h": c + .02, "l": c - .02, "c": c})
        r = indicators.five_minute(df)
        if r["cross"] and (r["macd"] > 0) == want_pos:
            return i
    raise AssertionError("no crossover in synthetic data")


def hm(i):
    x = 6 * 60 + 30 + 5 * (i + 1)          # end of today's bar i
    return f"{x // 60:02d}:{x % 60:02d}"


class TestCrossover(unittest.TestCase):
    def _world(self, drift):
        prior = wave(N_PRIOR, 100, 0.6, 30, drift)
        today = wave(78, prior[-1], 0.6, 30, drift)
        return prior, today

    def test_original_buys_crossover_above_zero(self):
        prior, today = self._world(0.02)
        i = find_cross(prior, today, True)
        w = World(["main", "early"])
        w.bars5("CBRS", prior, today)
        w.state("main", realized_pnl=0.05, balance=5.05)
        w.state("early")
        w.flat1("CBRS", "06:30", hm(i), today[i])
        p = today[i]
        line, res, docs = w.run(hm(i), {"CBRS": (p - 0.01, p + 0.01)}, sec=20)
        pos = docs["bot/state"]["position"]
        self.assertIsNotNone(pos, docs["days/2026-12-09"]["lines"])
        self.assertEqual(pos["cost_price"], round(p + 0.01, 6))
        self.assertEqual(pos["realized_pnl_before_trade"], 0.05)
        self.assertEqual(docs["bot/state"]["last_used_cross_bar"], iso(at_pt(w.today, 6 * 60 + 35 + 5 * i)))
        # resting stop placed at the buy. realized_pnl_before_trade > 0 activates the principal
        # floor (5.00 / shares), which sits just above initial (cost - 1%) here
        self.assertEqual(pos["stop_reason"], "principal")
        self.assertAlmostEqual(pos["stop_order"]["trigger"], round(5.0 / pos["shares"], 6), places=6)
        self.assertGreater(pos["stops"]["principal_floor"], pos["stops"]["initial"])
        self.assertEqual(pos["stop_order"]["placed_at"], pos["entry_time"])
        self.assertIsNotNone(docs["bot/state_early"]["position"])   # early buys any crossover
        w.cleanup()

    def test_original_skips_below_zero_early_buys(self):
        prior, today = self._world(0.0)
        i = find_cross(prior, today, False)
        w = World(["main", "early"])
        w.bars5("CBRS", prior, today)
        w.state("main")
        w.state("early")
        w.flat1("CBRS", "06:30", hm(i), today[i])
        p = today[i]
        line, res, docs = w.run(hm(i), {"CBRS": (p - 0.01, p + 0.01)}, sec=20)
        self.assertIsNone(docs["bot/state"]["position"])
        self.assertIn("MACD<=0", docs["days/2026-12-09"]["lines"][-1])
        self.assertIsNotNone(docs["bot/state_early"]["position"])
        w.cleanup()


    def test_reused_crossover_bar_no_buy(self):
        # original.md BUY rule 3 (Donovan's decision 2): a used crossover bar means no buy
        prior, today = self._world(0.02)
        i = find_cross(prior, today, True)
        w = World(["main"])
        w.bars5("CBRS", prior, today)
        w.state("main", last_used_cross_bar=iso(at_pt(w.today, 6 * 60 + 35 + 5 * i)))
        w.flat1("CBRS", "06:30", hm(i), today[i])
        line, res, docs = w.run(hm(i), {"CBRS": (today[i] - 0.01, today[i] + 0.01)}, sec=20)
        self.assertIsNone(docs["bot/state"]["position"])
        self.assertIn("already used for a buy", docs["days/2026-12-09"]["lines"][-1])
        w.cleanup()


class TestOriginalStops(unittest.TestCase):
    rs = Original()

    def levels(self, peak, realized_before=0.0, cost=100.0, shares=0.05):
        pos = {"cost_price": cost, "shares": shares, "peak_price": peak, "realized_pnl_before_trade": realized_before}
        return self.rs.stop_levels(None, {"principal": 5.0}, pos, peak)

    def test_each_level(self):
        self.assertEqual(self.levels(100.0)[:2], (99.0, "initial"))
        self.assertEqual(self.levels(100.2)[:2], (100.0, "breakeven"))
        self.assertEqual(self.levels(100.6)[:2], (100.25, "breakeven_plus"))
        stop, reason, _ = self.levels(110.0)
        self.assertEqual((stop, reason), (107.8, "trailing"))
        # principal floor = principal / shares, active only after a profitable history
        stop, reason, _ = self.levels(100.0, realized_before=0.1, shares=0.0499)
        self.assertEqual(reason, "principal")
        self.assertAlmostEqual(stop, 5.0 / 0.0499, places=5)
        # $1 cap per position: 1% of cost exceeds $1/shares on a big position
        self.assertEqual(self.levels(100.0, shares=2.0)[0], 99.5)

    def test_initial_stop_fills_through_check_and_never_moves_down(self):
        w = World(["main"])
        prior = wave(N_PRIOR, 100, 0.6, 30, 0.0)
        today = wave(40, prior[-1], 0.6, 30, 0.0)
        w.bars5("CBRS", prior, today)
        entry = iso(at_pt(w.today, 8 * 60 + 2))
        pos = {"shares": 0.05, "cost_price": 100.0, "cost_basis": 5.0, "entry_time": entry, "peak_price": 100.4,
               "last_bid": 100.3, "realized_pnl_before_trade": 0, "entry_bar_end": entry,
               "stops": {}, "stop_price": 100.0, "stop_reason": "breakeven",
               "stop_order": {"type": "stop", "trigger": 100.0, "placed_at": entry, "modified_at": entry}}
        w.state("main", position=pos)
        w.prev_check("08:02")
        # bid now below cost: recomputed levels would be lower, trigger must stay 100.0
        w.flat1("CBRS", "06:30", "08:05", 100.3, low=100.2)
        line, res, docs = w.run("08:05", {"CBRS": (100.1, 100.12)}, sec=30)
        p = docs["bot/state"]["position"]
        self.assertEqual(p["stop_order"]["trigger"], 100.0)
        self.assertEqual(p["stop_reason"], "breakeven")
        # next minute trades through the stop
        w.apply(docs)
        w.bars1("CBRS", [("08:05", 100.05, 100.1, 99.8, 99.9), ("08:06", 99.9, 99.95, 99.85, 99.9),
                         ("08:07", 99.9, 99.95, 99.85, 99.9)])
        line, res, docs = w.run("08:08", {"CBRS": (99.9, 99.92)}, sec=30)
        t = docs["trades/20261209-0805-main-sell"]
        self.assertEqual((t["price"], t["reason"], t["gap"]), (100.0, "breakeven", False))
        self.assertAlmostEqual(t["pnl"], 0.0, places=6)
        w.cleanup()


class TestRegime(unittest.TestCase):
    rs = RegimeSwitch()

    def test_levels_and_take_profit(self):
        pos = {"cost_price": 100.0, "peak_price": 101.0, "atr_at_entry": 0.5, "mode": "trend"}
        self.assertEqual(self.rs.stop_levels(None, {}, pos, 101)[:2], (99.25, "initial"))
        pos["peak_price"] = 103.0
        self.assertEqual(self.rs.stop_levels(None, {}, pos, 103)[:2], (101.0, "trailing"))
        pos = {"cost_price": 100.0, "peak_price": 100.0, "atr_at_entry": 0.5, "mode": "bounce"}
        stop, reason, stops = self.rs.stop_levels(None, {}, pos, 100)
        self.assertEqual((stop, reason, stops["take_profit"]), (99.5, "initial", 101.0))
        pos["stops"] = stops
        self.assertEqual(self.rs.other_exit(None, {}, pos, 101.0), ("take_profit", 101.0))
        self.assertIsNone(self.rs.other_exit(None, {}, pos, 100.99))

    def test_windows(self):
        class C:  # minimal ctx
            def __init__(s, ind):
                s._i = ind
            def ind5(s, sym): return s._i
            def iso(s, t): return str(t)
            def minute(s, t): return t
        base = {"close": 101, "ema200": 100, "cross": True, "macd": 0.1, "rsi14": 31, "rsi14_prev": 29,
                "atr14": 0.4, "today_bars": 5}
        st = {"symbol": "CBRS", "last_used_signal_bar": None}
        for end, ok in ((7 * 60 + 4, False), (7 * 60 + 5, True), (11 * 60, True), (11 * 60 + 5, False)):
            sig, _ = self.rs.buy(C(dict(base, bar_end=end)), st)
            self.assertEqual(sig is not None, ok, f"TREND bar end {end}")
        bounce = dict(base, close=99)
        for end, ok in ((6 * 60 + 45, False), (6 * 60 + 50, True), (12 * 60 + 15, True), (12 * 60 + 20, False)):
            sig, _ = self.rs.buy(C(dict(bounce, bar_end=end)), st)
            self.assertEqual(sig is not None, ok, f"BOUNCE bar end {end}")
        sig, why = self.rs.buy(C(dict(bounce, bar_end=7 * 60)), {"symbol": "CBRS", "last_used_signal_bar": "420"})
        self.assertIsNone(sig)                                   # never reuse a signal bar


def amzn_daily(w, n=300, last=100.0, lows=None):
    closes = [last] * n
    w.daily("AMZN", closes, lows=lows)
    return closes


class TestGapFill(unittest.TestCase):
    def _w(self):
        w = World(["gfo"])
        w.state("gfo", last_entry_date=None)
        amzn_daily(w)                                            # prev close 100, 20d return 0
        return w

    def test_window_first_check_only(self):
        for t, prev, ok in (("06:33", None, False), ("06:34", None, True), ("06:37", "06:34", False),
                            ("06:37", "06:33", True), ("06:38", None, False)):
            w = self._w()
            if prev:
                w.prev_check(prev)
            w.flat1("AMZN", "06:30", t, 99.0)                     # opens at 99.0: gap -1.00%
            line, res, docs = w.run(t, {"AMZN": (98.98, 99.0)}, sec=20)
            self.assertEqual(docs["bot/state_gfo"]["position"] is not None, ok, f"{t} prev {prev}")
            w.cleanup()

    def test_stop_and_target(self):
        w = self._w()
        w.flat1("AMZN", "06:30", "06:34", 99.0)
        line, res, docs = w.run("06:34", {"AMZN": (98.98, 99.0)}, sec=20)
        pos = docs["bot/state_gfo"]["position"]
        self.assertEqual((pos["gap_abs"], pos["target"]), (1.0, 100.25))
        self.assertEqual((pos["stop_price"], pos["stop_reason"]), (98.0, "initial"))
        w.apply(docs)
        w.flat1("AMZN", "06:34", "06:38", 99.8)
        line, res, docs = w.run("06:38", {"AMZN": (100.25, 100.27)}, sec=20)
        t = docs["trades/20261209-0638-gfo-sell"]
        self.assertEqual((t["reason"], t["price"]), ("take_profit", 100.25))
        w.cleanup()

    def test_no_signal_when_20d_return_high(self):
        w = World(["gfo"])
        w.state("gfo")
        w.daily("AMZN", [90.0] * 280 + [100.0] * 20)            # 20-session return +11%
        w.flat1("AMZN", "06:30", "06:34", 99.0)
        line, res, docs = w.run("06:34", {"AMZN": (98.98, 99.0)}, sec=20)
        self.assertIsNone(docs["bot/state_gfo"]["position"])
        w.cleanup()


class TestSupportSweep(unittest.TestCase):
    def _w(self, earn=True, report_today=False):
        w = World(["sss"])
        w.state("sss")
        amzn_daily(w, lows=[99.0] * 300)                         # 5-session low 99.0
        if earn:
            w.earnings({"AMZN": [str(w.today)] if report_today else []})
        return w

    def test_window(self):
        for t, ok in (("06:33", False), ("06:34", True), ("07:30", True), ("07:31", False)):
            w = self._w()
            w.flat1("AMZN", "06:30", t, 98.5)
            line, res, docs = w.run(t, {"AMZN": (98.48, 98.5)}, sec=20)
            self.assertEqual(docs["bot/state_sss"]["position"] is not None, ok, t)
            w.cleanup()

    def test_earnings_rules(self):
        w = self._w(earn=False)
        w.flat1("AMZN", "06:30", "06:40", 98.5)
        line, res, docs = w.run("06:40", {"AMZN": (98.48, 98.5)}, sec=20)
        self.assertIsNone(docs["bot/state_sss"]["position"])
        self.assertIn("not confirmed", docs["days/2026-12-09"]["lines_sss"][-1])
        w.cleanup()
        w = self._w(report_today=True)
        w.flat1("AMZN", "06:30", "06:40", 98.5)
        line, res, docs = w.run("06:40", {"AMZN": (98.48, 98.5)}, sec=20)
        self.assertIsNone(docs["bot/state_sss"]["position"])
        w.cleanup()

    def test_time_exit_next_session_0900(self):
        w = World(["sss"])
        pos = {"shares": 0.05, "cost_price": 98.5, "cost_basis": 4.925, "entry_time": "2026-12-08T14:40:00Z",
               "peak_price": 98.5, "last_bid": 98.4, "entry_date": "2026-12-08", "low5": 99.0}
        w.state("sss", position=pos, last_entry_date="2026-12-08")
        w.prev_check("08:57")
        line, res, docs = w.run("08:59", {"AMZN": (99.5, 99.52)})
        self.assertIsNotNone(docs["bot/state_sss"]["position"])
        w.apply(docs)
        line, res, docs = w.run("09:00", {"AMZN": (99.6, 99.62)})
        t = docs["trades/20261209-0900-sss-sell"]
        self.assertEqual((t["reason"], t["price"]), ("time", 99.6))
        w.cleanup()


class TestLateDayRules(unittest.TestCase):
    def test_wcs_first_check_1240_and_half_day(self):
        for t, prev, close, ok in (("12:39", None, "13:00", False), ("12:40", "12:36", "13:00", True),
                                   ("12:44", "12:41", "13:00", False), ("12:49", "12:38", "13:00", True),
                                   ("09:45", None, "10:00", False)):
            w = World(["wcs"])
            w.state("wcs")
            w.daily("AMZN", [100.0 + (i % 2) for i in range(299)] + [104.0])
            w.bars1("AMZN", [("06:30", 104, 104.5, 95.0, 104)])
            w.flat1("AMZN", "06:31", t, 96.0)                    # weak close: IBS ~0.11, RSI2 low
            if prev:
                w.prev_check(prev)
            line, res, docs = w.run(t, {"AMZN": (95.98, 96.0)}, close=close, sec=20)
            self.assertEqual(docs["bot/state_wcs"]["position"] is not None, ok, f"{t} {close}")
            w.cleanup()

    def test_mds_buy_and_exits(self):
        w = World(["mds"])
        w.state("mds")
        w.daily("AMZN", [100.0 + (i % 3) for i in range(300)])
        w.earnings({"AMZN": []})
        w.flat1("AMZN", "06:30", "12:40", 95.0)                 # far below the 18-day mean
        line, res, docs = w.run("12:40", {"AMZN": (94.98, 95.0)}, sec=20)
        pos = docs["bot/state_mds"]["position"]
        self.assertIsNotNone(pos)
        self.assertLessEqual(pos["entry_z18"], -1.5)
        w.cleanup()
        # held from 5 sessions ago with P below SMA5: the time exit fires
        w = World(["mds"])
        pos = {"shares": 0.05, "cost_price": 95.0, "cost_basis": 4.75, "entry_time": "2026-12-02T20:40:00Z",
               "peak_price": 95.0, "last_bid": 95.0, "entry_date": "2026-12-02", "entry_z18": -2.0}
        w.state("mds", position=pos, last_entry_date="2026-12-02")
        w.daily("AMZN", [100.0] * 300)
        w.flat1("AMZN", "06:30", "06:40", 95.0)
        line, res, docs = w.run("06:40", {"AMZN": (94.98, 95.0)}, sec=20)
        self.assertEqual(docs["trades/20261209-0640-mds-sell"]["reason"], "time")
        w.cleanup()

    def test_qon_window_and_morning_exit(self):
        for t, ok in (("12:39", False), ("12:40", True), ("12:49", True), ("12:50", False)):
            w = World(["qon"])
            w.state("qon", last_used_signal_bar=None)
            line, res, docs = w.run(t, {"QQQ": (600.0, 600.02)})
            self.assertEqual(docs["bot/state_qon"]["position"] is not None, ok, t)
            if ok:
                self.assertEqual(docs["bot/state_qon"]["position"]["entry_date"], "2026-12-09")
            w.cleanup()
        w = World(["qon"])
        pos = {"shares": 0.008, "cost_price": 600.0, "cost_basis": 4.8, "entry_time": "2026-12-08T20:44:00Z",
               "peak_price": 600.0, "last_bid": 600.0, "entry_date": "2026-12-08", "entry_bar_end": "2026-12-08T20:40:00Z"}
        w.state("qon", position=pos, last_used_signal_bar="2026-12-08T20:40:00Z")
        line, res, docs = w.run("08:58", {"QQQ": (601.0, 601.02)})
        self.assertIsNotNone(docs["bot/state_qon"]["position"])
        line, res, docs = w.run("09:01", {"QQQ": (601.0, 601.02)})
        self.assertEqual(docs["trades/20261209-0901-qon-sell"]["reason"], "morning_exit")
        w.cleanup()


if __name__ == "__main__":
    unittest.main()
