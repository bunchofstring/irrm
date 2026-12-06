"""Round 2: earnings-day-purchase, verified-only earnings, used crossover bar, `value`,
symbol change, and fetching nothing for symbols that need nothing."""
import unittest
from datetime import date

import helpers  # noqa: F401
from helpers import World, m
from irrm.check import Ctx
from irrm.clock import Session, at_pt, iso
from irrm.data import Cache
from irrm.plan import make_plan
from irrm.rules.earnings_day_purchase import EarningsDayPurchase

OR = [("06:30", 100, 101.0, 99.5, 100.5), ("06:35", 100.5, 101.2, 100.2, 101.0), ("06:40", 101, 101.5, 100.8, 101.2),
      ("06:45", 101.2, 101.4, 100.6, 100.9), ("06:50", 100.9, 101.3, 100.4, 101.1), ("06:55", 101.1, 101.6, 100.9, 101.5)]


def edp_world(entries=(("2026-12-08", "pm", True),), sid="edp_aapl", sym="AAPL"):
    w = World([sid])
    w.state(sid, last_entry_date=None)
    w.earnings_entries({sym: list(entries) + [("2027-01-28", "pm", False)]})
    return w


class TestReactionDay(unittest.TestCase):
    def _state(self, today, entries):
        w = World(["edp_aapl"], today=today)
        w.earnings_entries({"AAPL": entries})
        ctx = Ctx(Session(at_pt(today, m("07:30")), 780), Cache(w.cache_dir), {}, None, w.repo)
        r = ctx.reaction("AAPL")[0]
        w.cleanup()
        return r

    def test_rules(self):
        wed = date(2026, 12, 9)
        self.assertEqual(self._state(wed, [("2026-12-08", "pm", True)]), "yes")      # pm -> next session
        self.assertEqual(self._state(wed, [("2026-12-09", "am", True)]), "yes")      # am -> same day
        self.assertEqual(self._state(wed, [("2026-12-09", "pm", True)]), "no")       # pm today -> tomorrow
        self.assertEqual(self._state(wed, [("2026-12-08", "dmh", True)]), "no")      # during hours -> none
        self.assertEqual(self._state(wed, [("2026-12-07", "pm", True)]), "no")       # a session in between
        self.assertEqual(self._state(wed, [("2026-12-08", "pm", False)]), "unconfirmed")
        self.assertEqual(self._state(date(2026, 12, 7), [("2026-12-04", "pm", True)]), "yes")   # Fri pm -> Mon
        self.assertEqual(self._state(date(2026, 11, 27), [("2026-11-25", "pm", True)]), "yes")  # over Thanksgiving


class TestEarningsDayPurchase(unittest.TestCase):
    def _buy_world(self, t="07:30", close="13:00", or_bars=OR, entries=(("2026-12-08", "pm", True),)):
        w = edp_world(entries)
        w.or_bars("AAPL", or_bars)
        w.flat1("AAPL", "06:30", t, 101.8)                      # P above OR high 101.6
        line, res, docs = w.run(t, {"AAPL": (101.79, 101.81)}, close=close)
        return w, docs

    def test_breakout_buy_and_initial_stop(self):
        w, docs = self._buy_world()
        pos = docs["bot/state_edp_aapl"]["position"]
        self.assertIsNotNone(pos, docs["days/2026-12-09"]["lines_edp_aapl"])
        self.assertEqual((pos["or_high"], pos["or_low"], pos["report_date"]), (101.6, 99.5, "2026-12-08"))
        self.assertEqual((pos["stop_price"], pos["stop_reason"]), (99.49, "initial"))
        self.assertEqual(pos["stops"], {"initial": 99.49, "breakeven_plus": None, "trailing": None})
        self.assertIn("Earnings day (report 2026-12-08 pm), OR $99.50–$101.60", docs["days/2026-12-09"]["lines_edp_aapl"][0])
        w.cleanup()

    def test_window_and_half_day(self):
        for t, close, ok in (("06:58", "13:00", False), ("07:00", "13:00", True), ("11:59", "13:00", True),
                             ("12:00", "13:00", False), ("08:59", "10:00", True), ("09:00", "10:00", False)):
            w, docs = self._buy_world(t, close)
            self.assertEqual(docs["bot/state_edp_aapl"]["position"] is not None, ok, f"{t} close {close}")
            w.cleanup()

    def test_no_buy_cases(self):
        w, docs = self._buy_world(or_bars=OR[:5])                 # a missing opening-range bar
        self.assertIsNone(docs["bot/state_edp_aapl"]["position"])
        w.cleanup()
        w, docs = self._buy_world(entries=(("2026-12-08", "pm", False),))   # unverified report
        self.assertIsNone(docs["bot/state_edp_aapl"]["position"])
        self.assertIn("not confirmed", docs["days/2026-12-09"]["lines_edp_aapl"][-1])
        w.cleanup()
        w = edp_world()
        w.state("edp_aapl", last_entry_date="2026-12-09")       # stopped out earlier today
        w.or_bars("AAPL", OR)
        w.flat1("AAPL", "06:30", "08:00", 101.8)
        line, res, docs = w.run("08:00", {"AAPL": (101.79, 101.81)})
        self.assertIsNone(docs["bot/state_edp_aapl"]["position"])
        w.cleanup()

    def test_levels(self):
        rs = EarningsDayPurchase()
        pos = {"cost_price": 100.0, "peak_price": 100.4, "or_low": 98.0}
        self.assertEqual(rs.stop_levels(None, {}, pos, 100.4)[:2], (97.99, "initial"))
        pos["peak_price"] = 100.5
        self.assertEqual(rs.stop_levels(None, {}, pos, 100.5)[:2], (100.25, "breakeven_plus"))
        pos["peak_price"] = 104.0
        self.assertEqual(rs.stop_levels(None, {}, pos, 104.0)[:2], (100.88, "trailing"))

    def _held(self, w, trig=99.49, reason="initial", entry="2026-12-08T15:30:00Z"):
        pos = {"shares": 0.049, "cost_price": 101.81, "cost_basis": 4.98869, "entry_time": entry, "peak_price": 101.9,
               "last_bid": 101.9, "entry_date": entry[:10], "or_high": 101.6, "or_low": 99.5, "report_date": "2026-12-07",
               "stops": {"initial": 99.49, "breakeven_plus": None, "trailing": None}, "stop_price": trig,
               "stop_reason": reason, "stop_order": {"type": "stop", "trigger": trig, "placed_at": entry, "modified_at": entry}}
        w.state("edp_aapl", balance=0.01131, position=pos, last_entry_date=entry[:10])

    def test_overnight_gap_fill_at_open_and_no_eod(self):
        w = edp_world(entries=(("2026-10-30", "pm", True),))
        self._held(w, entry="2026-12-08T20:50:00Z")
        w.prev_check("12:59", day=date(2026, 12, 8))
        w.bars1("AAPL", [("06:30", 98.0, 98.4, 97.8, 98.2), ("06:31", 98.2, 98.3, 98.0, 98.1)])
        line, res, docs = w.run("06:32", {"AAPL": (98.1, 98.12)}, sec=40)
        t = docs["trades/20261209-0630-edp_aapl-sell"]
        self.assertEqual((t["price"], t["gap"], t["reason"]), (98.0, True, "initial"))
        w.cleanup()
        # held through the end-of-day window: no liquidation
        w = edp_world(entries=(("2026-10-30", "pm", True),))
        self._held(w)
        w.flat1("AAPL", "06:30", "12:55", 101.5)
        line, res, docs = w.run("12:55", {"AAPL": (101.5, 101.52)})
        self.assertIsNotNone(docs["bot/state_edp_aapl"]["position"])
        self.assertEqual(res.trades, [])
        w.cleanup()

    def test_stop_only_moves_up(self):
        w = edp_world(entries=(("2026-10-30", "pm", True),))
        self._held(w, trig=101.5, reason="trailing")             # set when the peak was higher
        w.flat1("AAPL", "06:30", "09:00", 102.0)
        line, res, docs = w.run("09:00", {"AAPL": (102.0, 102.02)})
        p = docs["bot/state_edp_aapl"]["position"]
        self.assertEqual((p["stop_price"], p["stop_order"]["trigger"]), (101.5, 101.5))
        w.cleanup()


class TestValueAndCash(unittest.TestCase):
    def test_value_written_every_check(self):
        w = World(["bnh", "qon"])
        w.state("bnh", balance=0.000132, realized_pnl=-0.101081, position={
            "shares": 0.019846, "cost_price": 246.84, "cost_basis": 4.898787, "entry_time": "2026-10-29T13:33:00Z",
            "peak_price": 262.43, "last_bid": 254.66})
        w.state("qon")
        line, res, docs = w.run("07:00", {"QQQ": (600.0, 600.02)})
        self.assertAlmostEqual(docs["bot/state_bnh"]["value"], round(0.000132 + 0.019846 * 254.66, 6), places=6)
        self.assertEqual(docs["bot/state_qon"]["value"], 5.0)
        w.cleanup()

    def test_old_balance_meaning_converted(self):
        w = World(["bnh"])
        w.state("bnh", balance=5.0, position={"shares": 0.007587, "cost_price": 658.97, "cost_basis": 4.999605,
                                              "entry_time": "2026-11-30T17:28:00Z", "peak_price": 675.1, "last_bid": 655.24})
        line, res, docs = w.run("07:00", {})
        st = docs["bot/state_bnh"]
        self.assertEqual(st["balance"], 0.000395)
        self.assertAlmostEqual(st["value"], round(0.000395 + 0.007587 * 655.24, 6), places=6)
        self.assertIn("balance converted to uninvested cash", docs["days/2026-12-09"]["lines_bnh"][0])
        w.cleanup()

    def test_sell_returns_proceeds(self):
        w = World(["qon"])
        w.state("qon", balance=0.4, position={"shares": 0.008, "cost_price": 600.0, "cost_basis": 4.8,
                                              "entry_time": "2026-12-08T20:44:00Z", "peak_price": 600.0, "last_bid": 600.0,
                                              "entry_date": "2026-12-08", "entry_bar_end": "2026-12-08T20:40:00Z"},
                last_used_signal_bar="2026-12-08T20:40:00Z", principal=5.0, realized_pnl=0.2)
        line, res, docs = w.run("09:01", {"QQQ": (610.0, 610.02)})
        st = docs["bot/state_qon"]
        self.assertEqual((st["balance"], st["realized_pnl"], st["value"]), (5.28, 0.28, 5.28))   # = principal + realized
        w.cleanup()


class TestSymbolChange(unittest.TestCase):
    def test_flat_switch(self):
        w = World(["main"])
        w.state("main", symbol="CBRS", balance=5.053428, realized_pnl=0.053481, last_used_cross_bar="2026-12-02T20:40:00Z")
        w.rows["main"] = ("main",) + helpers.ROWS["main"]
        line, res, docs = w.run("07:00", {"CBRS": (100.0, 100.02)})   # data for the new symbol is missing
        st = docs["bot/state"]
        self.assertEqual((st["symbol"], st["balance"]), ("CBRS", 5.053428))     # helper row is CBRS: no change
        w.cleanup()
        w = World([], extra_rows=[("main", "MSFT original", "MSFT", "original", "bot/state", "lines")])
        w.put("bot/state", {"symbol": "CBRS", "phase": "paper", "balance": 5.053428, "principal": 5.0,
                            "realized_pnl": 0.053481, "position": None, "check_count": 776, "last_sell_time": None,
                            "last_used_cross_bar": "2026-12-02T20:40:00Z"})
        line, res, docs = w.run("07:00", {"MSFT": (400.0, 400.02)})
        st = docs["bot/state"]
        self.assertEqual((st["symbol"], st["balance"], st["value"]), ("MSFT", 5.053428, 5.053428))
        self.assertIn("symbol changed from CBRS to MSFT", docs["days/2026-12-09"]["lines"][0])
        w.cleanup()

    def test_open_position_sold_at_old_bid_no_buy(self):
        w = World([], extra_rows=[("bnh", "MSFT hold", "MSFT", "buy-and-hold", "bot/state_bnh", "lines_bnh")])
        w.put("bot/state_bnh", {"symbol": "CBRS", "phase": "paper", "balance": 0.0, "principal": 5.0, "realized_pnl": 0,
                                "position": {"shares": 0.05, "cost_price": 100.0, "cost_basis": 5.0,
                                             "entry_time": "2026-12-01T15:00:00Z", "peak_price": 100, "last_bid": 100},
                                "check_count": 1, "last_sell_time": None})
        calls, _ = make_plan(w.repo, w.docs, w.cache_dir, Session(at_pt(w.today, m("07:00")), 780), "/x")
        self.assertEqual(calls, [("get_equity_quotes", {"symbols": ["CBRS"]}, "save the result unchanged to /x/quotes.json")])
        line, res, docs = w.run("07:00", {"CBRS": (102.0, 102.05)})
        st = docs["bot/state_bnh"]
        self.assertEqual((st["symbol"], st["position"], st["balance"]), ("MSFT", None, 5.1))
        t = docs["trades/20261209-0700-bnh-sell"]
        self.assertEqual((t["price"], t["reason"]), (102.0, "symbol changed"))
        self.assertEqual(len(res.trades), 1)                    # no buy of MSFT this check
        w.cleanup()


class TestFetchOnlyWhatIsNeeded(unittest.TestCase):
    def _calls(self, w, t):
        calls, _ = make_plan(w.repo, w.docs, w.cache_dir, Session(at_pt(w.today, m(t)), 780), "/x")
        return calls

    def test_edp_off_reaction_day_fetches_nothing(self):
        w = World(["edp_aapl", "qon"])
        w.state("edp_aapl")
        w.state("qon")
        self.assertEqual([c[1] for c in self._calls(w, "07:30")], [{"symbol": "AAPL"}])   # earnings, once a day
        w.earnings_entries({"AAPL": [("2026-10-30", "pm", True), ("2027-01-28", "pm", True)]})
        self.assertEqual(self._calls(w, "07:30"), [])                                       # nothing at all
        calls = self._calls(w, "12:41")
        self.assertEqual(calls[-1][1], {"symbols": ["QQQ"]})                                # qon window: QQQ only
        line, res, docs = w.run("07:30", {})
        self.assertIn("(not fetched)", docs["days/2026-12-09"]["lines_edp_aapl"][-1])
        self.assertIn("not a reaction day", docs["days/2026-12-09"]["lines_edp_aapl"][-1])
        w.cleanup()

    def test_edp_reaction_day_fetches_quote_bars_and_or(self):
        w = edp_world()
        calls = self._calls(w, "07:30")
        tools = [(c[0], c[1].get("interval"), tuple(c[1].get("symbols", []))) for c in calls]
        self.assertEqual(tools, [("get_equity_historicals", "5minute", ("AAPL",)),
                                 ("get_equity_historicals", "minute", ("AAPL",)),
                                 ("get_equity_quotes", None, ("AAPL",))])
        self.assertEqual(calls[0][1]["end_time"], iso(at_pt(w.today, m("07:00"))))
        self.assertEqual(self._calls(w, "06:50"), [])          # before the buy window
        w.cleanup()

    def test_holding_buy_and_hold_fetches_nothing(self):
        w = World(["bnh"])
        w.state("bnh", balance=0.0, position={"shares": 0.05, "cost_price": 100, "cost_basis": 5,
                                              "entry_time": "2026-11-01T15:00:00Z", "peak_price": 100, "last_bid": 100})
        self.assertEqual(self._calls(w, "10:00"), [])
        w.cleanup()


if __name__ == "__main__":
    unittest.main()
