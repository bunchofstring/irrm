"""Review fixes: 1 plan/run time straddle, 2 forming bars never cached, 3 earnings only
from the earnings file, 4 quotes only from the tool's raw JSON, fetched last."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta

import helpers  # noqa: F401
from helpers import World, m
from irrm.clock import at_pt, iso
from irrm.data import Cache, parse_market_file
from irrm.errors import Escalate

ENGINE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "irrm_check.py")
TODAY = date(2026, 12, 9)


def raw_quote(path, sym, bid, ask, t):
    json.dump({"data": {"results": [{"symbol": sym, "quote": {
        "symbol": sym, "bid_price": f"{bid:.6f}", "ask_price": f"{ask:.6f}", "last_trade_price": f"{bid:.6f}",
        "venue_bid_time": t, "venue_ask_time": t, "venue_last_trade_time": t, "has_traded": True,
        "state": "active"}}]}, "guide": "..."}, open(path, "w"))


def cli(*args):
    r = subprocess.run([sys.executable, ENGINE] + list(args), capture_output=True, text=True)
    return r.returncode, r.stdout


class TestStraddle(unittest.TestCase):
    """Fix 1: run decides on the time plan used, so a plan at 12:39:50 and a run at 12:40:20
    is a 12:39 check: no data error, and the 12:40 window stays open for the next check."""

    def _check(self, w, root, plan_t, run_t, bid):
        common = ["--repo", w.repo, "--root", root]
        _, out = cli("start", "--close", "13:00", "--now", plan_t, *common)
        d = out.split()[1]
        meta = json.load(open(os.path.join(d, "check.json")))
        meta["cache"] = w.cache_dir
        json.dump(meta, open(os.path.join(d, "check.json"), "w"))
        for f in os.listdir(w.docs):
            os.replace(os.path.join(w.docs, f), os.path.join(d, "docs", f))
        _, plan = cli("plan", d, "--now", plan_t, *common)
        raw_quote(os.path.join(d, "data", "quotes.json"), "AMZN", bid, bid + 0.02, run_t)
        code, out = cli("run", d, "--now", run_t, *common)
        self.assertEqual(code, 0, out)
        man = json.load(open(os.path.join(d, "batch", "batch.json")))
        docs = {o["path"]: json.load(open(o["file"])) for o in man}
        return plan, out, docs

    def test_window_not_lost(self):
        w = World(["wcs"])
        w.state("wcs")
        w.prev_check("12:36")
        root = tempfile.mkdtemp()
        plan, out, docs = self._check(w, root, "2026-12-09T20:39:50Z", "2026-12-09T20:40:20Z", 96.0)
        self.assertNotIn("get_equity_historicals", plan)          # outside the window at plan time
        self.assertIn("12:39 PT — no trades — no errors", out)
        self.assertEqual(docs["bot/check"]["consecutive_errors"], 0)
        self.assertEqual(docs["bot/check"]["updated_at"], "2026-12-09T20:39:50Z")
        w.apply(docs)
        # next check at 12:43:50: the data is there and this is still the first check from 12:40
        w.daily("AMZN", [100.0 + (i % 2) for i in range(299)] + [104.0])
        w.bars1("AMZN", [("06:30", 104, 104.5, 95.0, 104)])
        w.flat1("AMZN", "06:31", "12:43", 96.0)
        plan, out, docs = self._check(w, root, "2026-12-09T20:43:50Z", "2026-12-09T20:44:15Z", 95.98)
        self.assertIsNotNone(docs["bot/state_wcs"]["position"], out)
        w.cleanup()


class TestFormingBars(unittest.TestCase):
    """Fix 2: a bar that has not ended when it is ingested is never cached."""

    def test_partial_bar_dropped_then_refetched(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "bars1.json")
        bar = lambda t, lo: {"begins_at": t, "open_price": "100", "high_price": "100", "low_price": str(lo),
                             "close_price": "99.6", "session": "reg"}
        json.dump({"data": {"results": [{"symbol": "CBRS", "interval": "minute", "bars": [
            bar("2026-12-09T17:59:00Z", 99.8), bar("2026-12-09T18:00:00Z", 99.5)]}]}}, open(p, "w"))
        c = Cache(os.path.join(tmp, "cache"))
        c.ingest(parse_market_file(p), TODAY, at_pt(TODAY, m("10:00")) + timedelta(seconds=40))
        self.assertEqual(sorted(c.bars["1m"]["CBRS"]), ["2026-12-09T17:59:00Z"])
        # the plan's next increment starts at the last cached bar, so 10:00 comes back complete
        self.assertEqual(iso(c.last_bar_time("CBRS", "1m", TODAY)), "2026-12-09T17:59:00Z")
        json.dump({"data": {"results": [{"symbol": "CBRS", "interval": "minute", "bars": [
            bar("2026-12-09T18:00:00Z", 98.7)]}]}}, open(p, "w"))
        c.ingest(parse_market_file(p), TODAY, at_pt(TODAY, m("10:02")) + timedelta(seconds=20))
        self.assertEqual(c.bars["1m"]["CBRS"]["2026-12-09T18:00:00Z"]["l"], 98.7)

    def test_todays_daily_bar_not_cached(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "day.json")
        b = lambda d: {"begins_at": f"{d}T00:00:00Z", "open_price": "1", "high_price": "1", "low_price": "1",
                       "close_price": "1", "session": "reg"}
        json.dump({"data": {"results": [{"symbol": "AMZN", "interval": "day", "bars": [b("2026-12-08"), b("2026-12-09")]}]}},
                  open(p, "w"))
        c = Cache(os.path.join(tmp, "cache"))
        c.ingest(parse_market_file(p), TODAY, at_pt(TODAY, m("12:00")))
        self.assertEqual(list(c.bars["day"]["AMZN"]), ["2026-12-08"])


class TestEarnings(unittest.TestCase):
    """Fix 3: only the earnings file sets earnings; empty means 'cannot confirm'."""

    def _file(self, tmp, name, results):
        p = os.path.join(tmp, name)
        json.dump({"data": {"results": results}, "guide": "..."}, open(p, "w"))
        return p

    def test_empty_other_result_cannot_clear(self):
        tmp = tempfile.mkdtemp()
        c = Cache(os.path.join(tmp, "cache"))
        e = self._file(tmp, "earnings_AMZN.json", [{"symbol": "AMZN", "eps": {"actual": None},
                                                   "report": {"date": "2026-12-09", "verified": True}}])
        h = self._file(tmp, "bars1.json", [])
        for f in (e, h):
            c.ingest(parse_market_file(f), TODAY, None)
        self.assertEqual(c.earnings["by_symbol"]["AMZN"]["dates"], ["2026-12-09"])
        c.ingest(parse_market_file(self._file(tmp, "earnings_AMZN.json", [])), TODAY, None)
        self.assertEqual(c.earnings["by_symbol"]["AMZN"]["dates"], ["2026-12-09"])   # not replaced by empty
        with self.assertRaises(Escalate):                                              # reports outside an earnings file
            parse_market_file(self._file(tmp, "x.json", [{"symbol": "AMZN", "report": {"date": "2026-12-09"}}]))

    def _sss(self, results):
        w = World(["sss"])
        w.state("sss")
        w.daily("AMZN", [100.0] * 300, lows=[99.0] * 300)
        w.flat1("AMZN", "06:30", "06:40", 98.5)
        p = self._file(w.tmp, "earnings_AMZN.json", results)
        w.cache.ingest(parse_market_file(p), w.today, None)
        w.cache.save()
        line, res, docs = w.run("06:40", {"AMZN": (98.48, 98.5)})
        w.cleanup()
        return docs["bot/state_sss"]["position"], docs["days/2026-12-09"]["lines_sss"][-1]

    def test_empty_result_follows_cannot_confirm(self):
        pos, line = self._sss([])
        self.assertIsNone(pos)
        self.assertIn("not confirmed", line)

    def test_next_date_known_allows_buy(self):
        pos, line = self._sss([{"symbol": "AMZN", "eps": {"actual": "1.89"}, "report": {"date": "2026-10-29", "verified": True}},
                               {"symbol": "AMZN", "eps": {"actual": None}, "report": {"date": "2027-02-04", "verified": True}}])
        self.assertIsNotNone(pos, line)

    def test_unverified_next_date_cannot_confirm(self):
        # Donovan's decision 1: an estimated (unverified) date counts as not confirmed
        pos, line = self._sss([{"symbol": "AMZN", "eps": {"actual": None}, "report": {"date": "2027-02-04", "verified": False}}])
        self.assertIsNone(pos)
        self.assertIn("not confirmed", line)

    def test_only_past_reports_cannot_confirm(self):
        pos, line = self._sss([{"symbol": "AMZN", "eps": {"actual": "1.89"}, "report": {"date": "2026-10-29", "verified": True}}])
        self.assertIsNone(pos)
        self.assertIn("not confirmed", line)

    def test_report_day_blocks(self):
        pos, line = self._sss([{"symbol": "AMZN", "eps": {"actual": None}, "report": {"date": "2026-12-09", "verified": True}}])
        self.assertIsNone(pos)
        self.assertIn("earnings report day", line)


class TestQuotes(unittest.TestCase):
    """Fix 4: quotes come only from the tool's raw JSON, and the quote is fetched last."""

    def test_csv_quotes_rejected(self):
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "quotes.csv")
        open(p, "w").write("symbol,bid,ask,last,bid_time,ask_time,last_time\nAMZN,1,1.01,1,2026-12-09T15:00:00Z,,\n")
        with self.assertRaises(Escalate):
            parse_market_file(p)

    def test_raw_quote_fields_and_order(self):
        w = World(["sss", "main"])
        w.state("sss")
        w.state("main")
        from irrm.clock import Session
        from irrm.plan import make_plan
        ses = Session(at_pt(TODAY, m("06:40")), 780)
        calls, _ = make_plan(w.repo, w.docs, w.cache_dir, ses, "/x")
        self.assertEqual([(c[0], c[1]) for c in calls], [("get_earnings_results", {"symbol": "AMZN"})])  # phase 1
        w.earnings({"AMZN": []})
        calls, _ = make_plan(w.repo, w.docs, w.cache_dir, ses, "/x")
        self.assertEqual(calls[-1][0], "get_equity_quotes")
        self.assertIn("unchanged", calls[-1][2])
        p = os.path.join(w.tmp, "quotes.json")
        raw_quote(p, "AMZN", 100.0, 100.02, "2026-12-09T14:40:05.123456789Z")
        q = parse_market_file(p)["quotes"]["AMZN"]
        self.assertEqual((q["bid"], q["ask"], q["bid_time"], q["state"]),
                         (100.0, 100.02, "2026-12-09T14:40:05.123456789Z", "active"))
        w.cleanup()

    def test_stale_venue_time_is_stale(self):
        w = World(["bnh"])
        w.state("bnh")
        line, res, docs = w.run("07:00", {"AMZN": (100.0, 100.02)}, quote_age_s=130)
        self.assertIn("stale", line)
        w.cleanup()


if __name__ == "__main__":
    unittest.main()
