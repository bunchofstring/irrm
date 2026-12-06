"""Synthetic world for engine tests: a temp repo with an ACTIVE.md, dashboard docs,
a day cache with bars, and quotes. Times are Pacific; December dates (UTC-8)."""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import tempfile
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from irrm.check import run_check            # noqa: E402
from irrm.clock import at_pt, iso, parse_hhmm   # noqa: E402
from irrm.data import Cache                  # noqa: E402

ROWS = {
    "main": ("CBRS Donovan's original", "CBRS", "original", "bot/state", "lines"),
    "early": ("CBRS early", "CBRS", "early", "bot/state_early", "lines_early"),
    "regime": ("CBRS regime switch", "CBRS", "regime-switch", "bot/state_regime", "lines_regime"),
    "bnh": ("AMZN buy & hold", "AMZN", "buy-and-hold", "bot/state_bnh", "lines_bnh"),
    "qon": ("QQQ overnight hold", "QQQ", "overnight-hold", "bot/state_qon", "lines_qon"),
    "wcs": ("AMZN weak-close swing", "AMZN", "weak-close-swing", "bot/state_wcs", "lines_wcs"),
    "gfo": ("AMZN gap-fill overshoot", "AMZN", "gap-fill-overshoot", "bot/state_gfo", "lines_gfo"),
    "sss": ("AMZN support-sweep swing", "AMZN", "support-sweep-swing", "bot/state_sss", "lines_sss"),
    "mds": ("AMZN multi-day stretch", "AMZN", "multi-day-stretch", "bot/state_mds", "lines_mds"),
    "edp_aapl": ("AAPL earnings day purchase", "AAPL", "earnings-day-purchase", "bot/state_edp_aapl", "lines_edp_aapl"),
    "edp_amzn": ("AMZN earnings day purchase", "AMZN", "earnings-day-purchase", "bot/state_edp_amzn", "lines_edp_amzn"),
}
CALENDAR = os.path.join(os.path.dirname(os.path.dirname(HERE)), "tasks", "market-calendar.md")
TODAY = date(2026, 12, 9)   # a Wednesday


def m(hhmm):
    return parse_hhmm(hhmm)


def sessions_before(today, n):
    out, d = [], today
    while len(out) < n:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            out.append(d)
    return sorted(out)


class World:
    def __init__(self, ids, today=TODAY, extra_rows=()):
        self.tmp = tempfile.mkdtemp(prefix="irrm-test-")
        self.repo = os.path.join(self.tmp, "repo")
        self.docs = os.path.join(self.tmp, "docs")
        self.cache_dir = os.path.join(self.tmp, "cache")
        self.out = os.path.join(self.tmp, "batch")
        os.makedirs(os.path.join(self.repo, "strategy"))
        os.makedirs(os.path.join(self.docs, "bot"))
        self.today = today
        rows = [(i,) + ROWS[i] for i in ids] + list(extra_rows)
        table = ["| id | name | symbol | rule set | state doc | log field |", "|---|---|---|---|---|---|"]
        table += ["| " + " | ".join(r) + " |" for r in rows]
        with open(os.path.join(self.repo, "strategy", "ACTIVE.md"), "w") as fh:
            fh.write("# Active strategies\n\n" + "\n".join(table) + "\n")
        self.rows = {r[0]: r for r in rows}
        if os.path.exists(CALENDAR):
            os.makedirs(os.path.join(self.repo, "tasks"))
            shutil.copy(CALENDAR, os.path.join(self.repo, "tasks", "market-calendar.md"))
        self.put("bot/check", {"updated_at": None, "consecutive_errors": 0})
        self.cache = Cache(self.cache_dir)

    def cleanup(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- docs
    def put(self, path, data, version=1):
        with open(os.path.join(self.docs, path.replace("/", "__") + ".json"), "w") as fh:
            json.dump({"path": path, "data": data, "version": version}, fh)

    def state(self, sid, **fields):
        r = self.rows[sid]
        st = {"symbol": r[2], "phase": "paper", "balance": 5.0, "principal": 5.0, "realized_pnl": 0,
              "position": None, "check_count": 0, "last_sell_time": None, "updated_at": None}
        st.update(fields)
        self.put(r[4], st)
        return st

    def prev_check(self, hhmm, day=None):
        self.put("bot/check", {"updated_at": iso(at_pt(day or self.today, m(hhmm))), "consecutive_errors": 0})

    # ---- bars
    def _ingest(self, recs):
        self.cache.ingest({"quotes": {}, "bars": recs, "earnings": None}, self.today, None)  # fixture: no time filter
        self.cache.save()

    def bars5(self, sym, prior_closes, today_closes):
        """prior_closes: 6*78 closes for the 6 earlier sessions; today_closes: today's 5-minute closes."""
        days = sessions_before(self.today, 6)
        recs, k = [], 0
        prev = prior_closes[0]
        for d in days:
            for i in range(78):
                c = prior_closes[k]
                k += 1
                recs.append((sym, "5m", _bar(at_pt(d, m("06:30") + 5 * i), prev, c)))
                prev = c
        for i, c in enumerate(today_closes):
            recs.append((sym, "5m", _bar(at_pt(self.today, m("06:30") + 5 * i), prev, c)))
            prev = c
        self._ingest(recs)

    def bars1(self, sym, bars):
        """bars: list of (HH:MM, o, h, l, c) for today."""
        self._ingest([(sym, "1m", {"t": iso(at_pt(self.today, m(t))), "o": o, "h": h, "l": lo, "c": c})
                      for t, o, h, lo, c in bars])

    def flat1(self, sym, start, end, price, low=None):
        """Flat 1-minute bars from start to end (exclusive) at price."""
        out = []
        for x in range(m(start), m(end)):
            out.append((f"{x // 60:02d}:{x % 60:02d}", price, price + 0.05, low if low is not None else price - 0.05, price))
        self.bars1(sym, out)

    def daily(self, sym, closes, lows=None, highs=None):
        days = sessions_before(self.today, len(closes))
        recs = []
        for i, (d, c) in enumerate(zip(days, closes)):
            lo = lows[i] if lows else c - 1
            hi = highs[i] if highs else c + 1
            recs.append((sym, "day", {"t": f"{d}T00:00:00Z", "o": c, "h": hi, "l": lo, "c": c}))
        self._ingest(recs)

    def earnings(self, dates_by_sym, checked=None, next_date="2027-02-04"):
        """Earnings result read today: report dates per symbol; `next_date` is the next upcoming one
        when today is not in the list (None = no upcoming date known)."""
        by = {}
        for sym, dates in dates_by_sym.items():
            nxt = str(self.today) if str(self.today) in dates else next_date
            by[sym] = {"dates": sorted(dates), "next": nxt, "next_verified": True,
                       "entries": [{"date": d, "timing": "pm", "verified": True, "actual": None} for d in sorted(dates)]}
        self.cache.earnings = {"checked": str(checked or self.today), "by_symbol": by}
        self.cache.save()

    def earnings_entries(self, by_symbol):
        """by_symbol: {sym: [(date, timing, verified), ...]} as read from get_earnings_results today."""
        e = {"checked": str(self.today), "by_symbol": {}}
        for sym, ents in by_symbol.items():
            entries = [{"date": d, "timing": t, "verified": v, "actual": None} for d, t, v in ents]
            up = sorted(x for x in entries if x["date"] >= str(self.today))
            e["by_symbol"][sym] = {"dates": sorted(x["date"] for x in entries),
                                   "next": up[0]["date"] if up else None,
                                   "next_verified": up[0]["verified"] if up else None, "entries": entries}
        self.cache.earnings = e
        self.cache.save()

    def or_bars(self, sym, bars):
        """Today's 5-minute bars: list of (HH:MM, o, h, l, c)."""
        self._ingest([(sym, "5m", {"t": iso(at_pt(self.today, m(t))), "o": o, "h": h, "l": lo, "c": c})
                      for t, o, h, lo, c in bars])

    # ---- run
    def run(self, hhmm, quotes, close="13:00", sec=20, quote_age_s=10, fetch_error=None, day=None):
        day = day or self.today
        now = at_pt(day, m(hhmm)) + timedelta(seconds=sec)
        qt = iso(now - timedelta(seconds=quote_age_s))
        q = {}
        for sym, v in quotes.items():
            bid, ask = v[0], v[1]
            q[sym] = {"bid": bid, "ask": ask, "last": (bid + ask) / 2, "bid_time": qt, "ask_time": qt,
                      "last_time": v[2] if len(v) > 2 else qt, "state": "active"}
        line, res, manifest = run_check(self.repo, self.docs, self.cache_dir, now,
                                        parse_hhmm(close) if close else None, quotes=q,
                                        fetch_error=fetch_error, out_dir=self.out)
        docs = {}
        if manifest:
            for op in json.load(open(manifest)):
                docs[op["path"]] = json.load(open(op["file"]))
        return line, res, docs

    def apply(self, docs):
        """Make the batch the new dashboard state (versions bumped), for multi-check tests."""
        for p, d in docs.items():
            if p.startswith("bot/") or p.startswith("days/"):
                self.put(p, d, version=2)


def _bar(t, o, c):
    return {"t": iso(t), "o": o, "h": max(o, c) + 0.02, "l": min(o, c) - 0.02, "c": c}


def wave(n, base=100.0, amp=1.0, period=40, drift=0.0):
    return [base + drift * i + amp * math.sin(2 * math.pi * i / period) for i in range(n)]
