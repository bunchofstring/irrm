"""Paper fills: $100 cap, 6-decimal share rounding, sell bookkeeping, stop orders, GAP,
end-of-day liquidation and missed liquidation (irrm-paper-trading)."""
import unittest

import pandas as pd

from helpers import World
from irrm.clock import at_pt, iso, parse_ts
from irrm.paper import fill_test, paper_buy, shares_for


class TestSizing(unittest.TestCase):
    def test_cap_and_rounding(self):
        # guardrail 5: amount = min(balance, 100.00); shares rounded DOWN to 6 decimals
        pos = paper_buy({"balance": 250.0}, 254.07, parse_ts("2026-12-09T20:44:00Z"))
        self.assertEqual(pos["shares"], 0.393592)          # 100/254.07 = 0.39359231... -> down
        self.assertAlmostEqual(pos["cost_basis"], 99.999919, places=6)
        self.assertLessEqual(pos["cost_basis"], 100.0)
        pos = paper_buy({"balance": 5.0}, 254.07, parse_ts("2026-12-09T20:44:00Z"))
        self.assertEqual(pos["shares"], 0.019679)          # dashboard trade 20261204-1244-wcs-buy
        self.assertEqual(pos["cost_basis"], 4.999844)

    def test_round_down_not_nearest(self):
        self.assertEqual(shares_for(5.0, 3.0), 1.666666)   # nearest would be 1.666667

    def test_buy_and_hold_via_check(self):
        w = World(["bnh"])
        w.state("bnh", balance=137.5)
        line, res, docs = w.run("07:00", {"AMZN": (99.98, 100.0)})
        st = docs["bot/state_bnh"]
        self.assertEqual(st["position"]["shares"], 1.0)    # capped at $100 / $100.00
        self.assertEqual(st["balance"], 37.5)              # balance is uninvested cash (schema.md)
        self.assertEqual(st["value"], 137.48)              # value = cash + shares x bid
        self.assertIn("bnh BUY 1.000000 @ $100.00", line)
        trade = docs["trades/20261209-0700-bnh-buy"]
        self.assertEqual(trade["amount"], 100.0)
        w.cleanup()


class TestStops(unittest.TestCase):
    def _pos(self, trig, modified):
        return {"stop_order": {"type": "stop", "trigger": trig, "placed_at": modified, "modified_at": modified}}

    def _bars(self, rows):
        return pd.DataFrame([{"t": parse_ts(t), "o": o, "h": h, "l": l, "c": c} for t, o, h, l, c in rows])

    def test_fill_at_trigger(self):
        b = self._bars([("2026-12-09T18:00:00Z", 101, 101.2, 100.5, 101), ("2026-12-09T18:01:00Z", 100.9, 101, 99.9, 100.2)])
        f = fill_test(self._pos(100.0, "2026-12-09T17:59:30Z"), b, 100.5, parse_ts("2026-12-09T18:03:00Z"))
        self.assertEqual(f["price"], 100.0)
        self.assertEqual(iso(f["exit_time"]), "2026-12-09T18:01:00Z")
        self.assertFalse(f["gap"])

    def test_gap_fill_at_open(self):
        # stop-orders.md: the bar opened below the trigger -> fill at that bar's open; GAP if > 1 cent below
        b = self._bars([("2026-12-09T18:01:00Z", 99.5, 99.8, 99.2, 99.4)])
        f = fill_test(self._pos(100.0, "2026-12-09T18:00:10Z"), b, 99.4, parse_ts("2026-12-09T18:03:00Z"))
        self.assertEqual(f["price"], 99.5)
        self.assertTrue(f["gap"])

    def test_bars_before_modified_at_ignored(self):
        b = self._bars([("2026-12-09T18:00:00Z", 101, 101, 99.0, 101)])
        self.assertIsNone(fill_test(self._pos(100.0, "2026-12-09T18:00:30Z"), b, 100.5, parse_ts("2026-12-09T18:03:00Z")))

    def test_bid_below_trigger_fills_at_trigger_now(self):
        f = fill_test(self._pos(100.0, "2026-12-09T18:00:30Z"), self._bars([]), 99.9, parse_ts("2026-12-09T18:03:00Z"))
        self.assertEqual(f["price"], 100.0)


class TestEndOfDay(unittest.TestCase):
    def _gfo_pos(self, w, entry, cost=100.0, gap_abs=1.0, trig=99.0):
        return {"shares": 0.05, "cost_price": cost, "cost_basis": round(0.05 * cost, 6), "entry_time": entry,
                "peak_price": cost, "last_bid": cost, "gap_abs": gap_abs, "target": cost + 2,
                "stops": {"initial": trig}, "stop_price": trig, "stop_reason": "initial",
                "stop_order": {"type": "stop", "trigger": trig, "placed_at": entry, "modified_at": entry}}

    def test_eod_liquidation_at_bid(self):
        w = World(["gfo"])
        w.state("gfo", position=self._gfo_pos(w, iso(at_pt(w.today, 6 * 60 + 35))), last_entry_date=str(w.today))
        w.prev_check("12:47")
        w.flat1("AMZN", "06:30", "12:50", 100.5)
        w.daily("AMZN", [100.0] * 300)
        line, res, docs = w.run("12:50", {"AMZN": (100.4, 100.45)}, sec=30)
        st = docs["bot/state_gfo"]
        self.assertIsNone(st["position"])
        t = docs["trades/20261209-1250-gfo-sell"]
        self.assertEqual((t["price"], t["reason"]), (100.4, "EOD liquidation"))
        self.assertAlmostEqual(t["pnl"], 0.02, places=6)
        self.assertAlmostEqual(st["balance"], 5.02, places=6)
        w.cleanup()

    def test_no_buy_from_close_minus_10(self):
        w = World(["bnh"])
        w.state("bnh")
        line, res, docs = w.run("12:51", {"AMZN": (100.0, 100.02)})
        self.assertIsNone(docs["bot/state_bnh"]["position"])
        self.assertIn("no new positions from 12:50", docs["days/2026-12-09"]["lines_bnh"][-1])
        w.cleanup()

    def test_missed_liquidation_sold_at_next_open(self):
        w = World(["gfo"])
        yday = "2026-12-08T14:35:00Z"
        w.state("gfo", position=self._gfo_pos(w, yday), last_entry_date="2026-12-08")
        w.prev_check("12:59", day=w.today.replace(day=8))
        w.bars1("AMZN", [("06:30", 97.0, 97.5, 96.8, 97.2), ("06:31", 97.2, 97.4, 97.0, 97.3)])
        w.daily("AMZN", [100.0] * 300)
        line, res, docs = w.run("06:32", {"AMZN": (97.25, 97.3)}, sec=40)
        t = docs["trades/20261209-0630-gfo-sell"]
        self.assertEqual(t["price"], 97.0)                   # today's first 1-minute open, GAP rule not applied
        self.assertEqual(t["reason"], "EOD liquidation (missed — sold at next open)")
        self.assertFalse(t["gap"])
        self.assertEqual(t["ts"], "2026-12-09T14:30:00Z")
        w.cleanup()

    def test_missed_liquidation_waits_for_opening_bar(self):
        w = World(["gfo"])
        w.state("gfo", position=self._gfo_pos(w, "2026-12-08T14:35:00Z"), last_entry_date="2026-12-08")
        w.daily("AMZN", [100.0] * 300)
        line, res, docs = w.run("06:30", {"AMZN": (97.25, 97.3)}, sec=40)
        self.assertIsNotNone(docs["bot/state_gfo"]["position"])
        self.assertIn("waiting for today's opening", docs["days/2026-12-09"]["lines_gfo"][-1])
        w.cleanup()


if __name__ == "__main__":
    unittest.main()
