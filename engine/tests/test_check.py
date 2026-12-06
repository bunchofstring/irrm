"""Check-level rules: guardrail 6, Close and half days, missed checks, holidays,
error counting, escalation, the batch, and the command line on provider files."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

import helpers  # noqa: F401
from helpers import World
from irrm.errors import Escalate

ENGINE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "irrm_check.py")


class TestGuardrail6(unittest.TestCase):
    def test_stale_quote_no_action_for_all(self):
        w = World(["bnh", "qon"])
        w.state("bnh")
        w.state("qon")
        line, res, docs = w.run("07:00", {"AMZN": (100.0, 100.02), "QQQ": (600.0, 600.02)}, quote_age_s=150)
        self.assertIsNone(docs["bot/state_bnh"]["position"])        # bnh would otherwise buy
        self.assertEqual(docs["bot/check"]["consecutive_errors"], 1)
        self.assertIn("guardrail 6", docs["days/2026-12-09"]["lines_qon"][-1])
        self.assertIn("stale", line)
        self.assertTrue(line.endswith("CONTINUE"))
        w.cleanup()

    def test_contradictory_quote(self):
        w = World(["bnh"])
        w.state("bnh")
        line, res, docs = w.run("07:00", {"AMZN": (100.05, 100.0)})
        self.assertIsNone(docs["bot/state_bnh"]["position"])
        self.assertIn("contradictory", line)
        w.cleanup()

    def test_missing_5m_history_is_missing_data(self):
        w = World(["main", "bnh"])
        w.state("main")
        w.state("bnh")
        line, res, docs = w.run("07:00", {"CBRS": (100.0, 100.02), "AMZN": (100.0, 100.02)})
        self.assertIsNone(docs["bot/state_bnh"]["position"])
        self.assertIn("5-minute bars missing", line)
        w.cleanup()

    def test_quote_from_before_open_is_stale(self):
        w = World(["bnh"])
        w.state("bnh")
        line, res, docs = w.run("06:30", {"AMZN": (100.0, 100.02)}, sec=40, quote_age_s=60)
        self.assertIsNone(docs["bot/state_bnh"]["position"])
        self.assertIn("outside regular hours", line)
        w.cleanup()

    def test_three_errors_end_run_and_reset(self):
        w = World(["bnh"])
        w.state("bnh")
        w.put("bot/check", {"updated_at": "2026-12-09T15:56:00Z", "consecutive_errors": 2})
        line, res, docs = w.run("08:00", {"AMZN": (100.0, 100.02)}, fetch_error="quotes call failed twice")
        self.assertEqual(docs["bot/check"]["consecutive_errors"], 3)
        self.assertTrue(line.endswith("END RUN (3 consecutive data errors)"))
        w.put("bot/check", {"updated_at": "2026-12-09T16:00:00Z", "consecutive_errors": 2})
        line, res, docs = w.run("08:04", {"AMZN": (100.0, 100.02)})
        self.assertEqual(docs["bot/check"]["consecutive_errors"], 0)
        w.cleanup()


class TestStopWithoutMinuteBars(unittest.TestCase):
    def test_escalates(self):
        # stop-orders.md "Missing 1-minute bars" and guardrail 6 disagree: the engine escalates
        w = World(["gfo"])
        e = "2026-12-09T14:34:00Z"
        w.state("gfo", last_entry_date="2026-12-09", position={
            "shares": 0.05, "cost_price": 99.0, "cost_basis": 4.95, "entry_time": e, "peak_price": 99.0, "last_bid": 99.0,
            "gap_abs": 1.0, "target": 100.25, "stops": {"initial": 98.0}, "stop_price": 98.0, "stop_reason": "initial",
            "stop_order": {"type": "stop", "trigger": 98.0, "placed_at": e, "modified_at": e}})
        w.flat1("AMZN", "06:30", "07:00", 99.2)                     # nothing after 07:00
        with self.assertRaises(Escalate):
            w.run("08:00", {"AMZN": (99.1, 99.12)})
        w.cleanup()


class TestCloseAndHalfDay(unittest.TestCase):
    def test_after_close_no_action_no_batch(self):
        w = World(["bnh"])
        w.state("bnh")
        line, res, docs = w.run("10:01", {"AMZN": (100.0, 100.02)}, close="10:00")
        self.assertEqual(docs, {})
        self.assertIn("outside regular hours (06:30-10:00 PT)", line)
        w.cleanup()

    def test_half_day_eod_window_and_bars_after_close_dropped(self):
        w = World(["gfo", "bnh"])
        entry = "2026-12-09T14:34:00Z"
        pos = {"shares": 0.05, "cost_price": 99.0, "cost_basis": 4.95, "entry_time": entry, "peak_price": 99.0,
               "last_bid": 99.0, "gap_abs": 1.0, "target": 100.25, "stops": {"initial": 98.0}, "stop_price": 98.0,
               "stop_reason": "initial", "stop_order": {"type": "stop", "trigger": 98.0, "placed_at": entry, "modified_at": entry}}
        w.state("gfo", position=pos, last_entry_date="2026-12-09")
        w.state("bnh")
        w.daily("AMZN", [100.0] * 300)
        w.flat1("AMZN", "06:30", "09:50", 99.5)
        w.bars1("AMZN", [("10:00", 99.5, 99.6, 90.0, 99.5)])        # after Close: must be ignored
        line, res, docs = w.run("09:50", {"AMZN": (99.4, 99.42)}, close="10:00")
        t = docs["trades/20261209-0950-gfo-sell"]
        self.assertEqual((t["reason"], t["price"]), ("EOD liquidation", 99.4))
        self.assertIsNone(docs["bot/state_bnh"]["position"])        # no new positions from Close - 10
        self.assertIn("no new positions from 09:50", docs["days/2026-12-09"]["lines_bnh"][-1])
        w.cleanup()

    def test_missing_close_assumes_1300(self):
        w = World(["bnh"])
        w.state("bnh", position={"shares": 0.05, "cost_price": 100, "cost_basis": 5, "entry_time": "2026-11-01T15:00:00Z",
                                 "peak_price": 100, "last_bid": 100})
        line, res, docs = w.run("12:00", {"AMZN": (100.0, 100.02)}, close=None)
        self.assertIn("Close missing, assumed 13:00 PT", line)
        w.cleanup()


class TestMissedChecksAndHoliday(unittest.TestCase):
    def _lines(self, prev, now, prev_day=None):
        w = World(["bnh"])
        w.state("bnh", balance=0.0, position={"shares": 0.05, "cost_price": 100, "cost_basis": 5,
                                              "entry_time": "2026-11-01T15:00:00Z", "peak_price": 100, "last_bid": 100})
        if prev:
            w.prev_check(prev, day=prev_day)
        line, res, docs = w.run(now, {"AMZN": (100.0, 100.02)})
        w.cleanup()
        return docs["days/2026-12-09"]["lines_bnh"]

    def test_counted_within_today_only(self):
        from datetime import date
        self.assertEqual(self._lines("12:59", "09:27", prev_day=date(2026, 12, 8))[0],
                         "MISSED CHECKS from 06:30 to 09:27 PT")
        self.assertEqual(self._lines("09:10", "09:27")[0], "MISSED CHECKS from 09:10 to 09:27 PT")
        self.assertNotIn("MISSED", self._lines("09:23", "09:27")[0])
        self.assertNotIn("MISSED", self._lines("12:59", "06:34", prev_day=date(2026, 12, 8))[0])

    def test_holiday_end_run(self):
        w = World(["bnh"])
        w.state("bnh")
        line, res, docs = w.run("07:00", {"AMZN": (100.0, 100.02, "2026-12-08T20:59:59Z")})
        self.assertTrue(line.endswith("END RUN (market holiday)"))
        self.assertIn("MARKET CLOSED (holiday) — no action", docs["days/2026-12-09"]["lines_bnh"][-1])
        w.cleanup()


class TestEscalation(unittest.TestCase):
    def test_unknown_rule_set(self):
        w = World([], extra_rows=[("zz", "ZZ new", "AMZN", "mystery-rules", "bot/state_zz", "lines_zz")])
        with self.assertRaises(Escalate):
            w.run("07:00", {"AMZN": (100.0, 100.02)})
        w.cleanup()

    def test_no_bot_docs(self):
        w = World(["bnh"])
        os.remove(os.path.join(w.docs, "bot__check.json"))
        with self.assertRaises(Escalate):
            w.run("07:00", {"AMZN": (100.0, 100.02)})
        w.cleanup()

    def test_unexplained_balance_escalates(self):
        w = World(["bnh"])
        w.state("bnh", balance=2.5, position={"shares": 0.05, "cost_price": 100, "cost_basis": 5,
                                              "entry_time": "2026-11-01T15:00:00Z", "peak_price": 100, "last_bid": 100})
        with self.assertRaises(Escalate):
            w.run("07:00", {"AMZN": (100.0, 100.02)})
        w.cleanup()


class TestBatch(unittest.TestCase):
    def test_one_batch_with_versions_and_new_docs(self):
        w = World(["bnh", "qon"])
        w.state("bnh")
        w.put("days/2026-12-09", {"date": "2026-12-09", "summary": "", "lines_bnh": ["earlier"]}, version=7)
        line, res, docs = w.run("07:00", {"AMZN": (100.0, 100.02), "QQQ": (600.0, 600.02)})
        man = json.load(open(os.path.join(w.out, "batch.json")))
        byp = {o["path"]: o for o in man}
        self.assertEqual(byp["days/2026-12-09"]["if_version"], 7)
        self.assertIsNone(byp["bot/state_qon"]["if_version"])          # created, state doc was missing
        self.assertIsNone(byp["trades/20261209-0700-bnh-buy"]["if_version"])
        day = docs["days/2026-12-09"]
        self.assertEqual(day["lines_bnh"][0], "earlier")
        self.assertEqual(len(day["lines_qon"]), 1)                      # field added
        st = docs["bot/state_qon"]
        self.assertEqual((st["balance"], st["check_count"], st["last_used_signal_bar"]), (5.0, 1, None))
        w.cleanup()


class TestCommandLine(unittest.TestCase):
    """start -> plan -> run with a raw provider JSON quote file and a bars CSV."""

    def test_cli_flow(self):
        w = World(["bnh"])
        w.state("bnh")
        root = tempfile.mkdtemp()
        env = dict(os.environ)
        now = "2026-12-09T15:00:20Z"            # 07:00:20 PT
        common = ["--now", now, "--repo", w.repo, "--root", root]
        out = subprocess.run([sys.executable, ENGINE, "start", "--close", "13:00"] + common,
                             capture_output=True, text=True, env=env).stdout
        d = out.split()[1]
        for f in os.listdir(w.docs):
            os.replace(os.path.join(w.docs, f), os.path.join(d, "docs", f))
        plan = subprocess.run([sys.executable, ENGINE, "plan", d] + common, capture_output=True, text=True).stdout
        self.assertIn('FETCH 1: get_equity_quotes {"symbols":["AMZN"]}', plan)
        self.assertEqual(plan.count("FETCH"), 1)                            # bnh needs only a quote
        raw = {"data": {"results": [{"symbol": "AMZN", "quote": {
            "symbol": "AMZN", "last_trade_price": "100.010000", "venue_last_trade_time": "2026-12-09T15:00:10.1234567Z",
            "bid_price": "100.000000", "venue_bid_time": "2026-12-09T15:00:12Z", "ask_price": "100.020000",
            "venue_ask_time": "2026-12-09T15:00:12Z", "has_traded": True, "state": "active"}}]}, "guide": "..."}
        q = os.path.join(root, "q.json")
        json.dump(raw, open(q, "w"))
        r = subprocess.run([sys.executable, ENGINE, "run", d, q] + common, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("07:00 PT — bnh BUY 0.049990 @ $100.02 — no errors — CONTINUE", r.stdout)
        self.assertIn("BATCH ", r.stdout)
        w.cleanup()

    def test_cli_escalates_on_engine_error(self):
        root = tempfile.mkdtemp()
        r = subprocess.run([sys.executable, ENGINE, "run", os.path.join(root, "nope"), "--now",
                            "2026-12-09T15:00:20Z", "--root", root], capture_output=True, text=True)
        self.assertEqual(r.returncode, 4)
        self.assertIn("ESCALATE: engine error", r.stdout)

    def test_extended_and_interpolated_bars_dropped(self):
        from irrm.data import Cache, parse_market_file
        from datetime import date
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "b.json")
        bar = lambda t, s, i=False: {"begins_at": t, "open_price": "1", "high_price": "1", "low_price": "1",
                                     "close_price": "1", "session": s, "interpolated": i}
        json.dump({"data": {"results": [{"symbol": "AMZN", "interval": "minute", "bars": [
            bar("2026-12-09T14:29:00Z", "pre"), bar("2026-12-09T14:30:00Z", "reg"),
            bar("2026-12-09T14:31:00Z", "reg", True), bar("2026-12-09T21:00:00Z", "post")]}]}}, open(p, "w"))
        c = Cache(os.path.join(tmp, "cache"))
        c.ingest(parse_market_file(p), date(2026, 12, 9), None)
        self.assertEqual(list(c.bars["1m"]["AMZN"]), ["2026-12-09T14:30:00Z"])


if __name__ == "__main__":
    unittest.main()
