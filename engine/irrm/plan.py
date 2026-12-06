"""What market data this check must fetch, given the state docs, the clock and the cache.

Fetch only what the check uses (procedure "Keep data out of your context"):
- each rule set says what it needs now (rules/*.py `needs`); a symbol that needs nothing
  at this check gets no quote and no bars (an EDP symbol off its reaction day, a
  buy-and-hold position, a strategy outside its window);
- earnings results once per day for every symbol whose rule set uses report dates. They
  come first, in a phase of their own ("PLAN AGAIN"), because they decide what the
  earnings-day strategies need;
- 5-minute bars: the new bars since the last cached bar, or, when the day's cache is
  empty, enough history in one call; EDP needs only today's opening-range bars;
- 1-minute bars for symbols that hold a resting stop or need P / today's range now;
- official daily bars once per day, when a rule set needs them.
The quote comes last. Small results are saved unchanged (raw JSON), never retyped as CSV.
History and catch-up calls reach back far enough (16 days of 5-minute bars, 4 days of
extended-hours 1-minute bars, 3 years of daily bars) that the result is large: in Claude
Code a result that large is saved to a file and only its path comes back. The engine
keeps only regular-session bars.
"""
from __future__ import annotations

import glob
import json
import os
from datetime import timedelta

from . import indicators
from .check import Ctx, compute_needs, default_state, parse_active
from .clock import at_pt, iso, parse_ts, pt_date
from .data import Cache, load_docs, parse_market_file
from .rules import REGISTRY

RAW = "save the result unchanged to {}"


def make_plan(repo, docs_dir, cache_dir, ses, data_dir, wall=None):
    active = parse_active(repo)
    docs = load_docs(docs_dir)
    cache = Cache(cache_dir)
    # earnings results saved by an earlier phase of this plan
    for f in sorted(glob.glob(os.path.join(data_dir, "earnings_*.json"))):
        cache.ingest(parse_market_file(f), ses.today, wall or ses.now)
    cache.save()
    states = {}
    for row in active:
        rs = REGISTRY.get(row["rule set"])
        if rs is None:
            return [], f"ESCALATE: unknown rule set '{row['rule set']}'"
        d = docs.get(row["state doc"])
        states[row["id"]] = d["data"] if d else default_state(row, rs())

    # phase 1: earnings, once per day
    e = cache.earnings if (cache.earnings and cache.earnings.get("checked") == str(ses.today)) else {}
    esyms = sorted({r["symbol"] for r in active if REGISTRY[r["rule set"]].USES_EARNINGS})
    missing = [s for s in esyms if s not in e.get("by_symbol", {})]
    if missing:
        calls = [("get_earnings_results", {"symbol": s}, RAW.format(f"{data_dir}/earnings_{s}.json")) for s in missing]
        return calls, None

    chk = docs.get("bot/check")
    prev = parse_ts(chk["data"]["updated_at"]) if chk and chk["data"].get("updated_at") else None
    ctx = Ctx(ses, cache, {}, prev, repo)
    needs = compute_needs(ctx, active, states)
    calls = []
    big = "(large: saved to a file; keep its path)"

    s5 = sorted(s for s, k in needs.items() if "5m" in k)
    hist5 = [s for s in s5 if len(ctx.bars5(s)) < indicators.MIN_5M_BARS]
    if hist5:
        calls.append(("get_equity_historicals",
                      {"symbols": hist5, "interval": "5minute",
                       "start_time": str(ses.today - timedelta(days=16))}, big))
    s5 = [s for s in s5 if s not in hist5]
    # EDP: only today's six opening-range bars (06:30-06:55), once
    for s in sorted(s for s, k in needs.items() if "or5m" in k and s not in s5 and s not in hist5):
        have = cache.frame(s, "5m")
        n_or = int(sum(1 for t in have["t"] if pt_date(t) == ses.today and t < at_pt(ses.today, 7 * 60))) \
            if len(have) else 0
        if n_or < 6:
            calls.append(("get_equity_historicals",
                          {"symbols": [s], "interval": "5minute", "start_time": iso(at_pt(ses.today, 6 * 60 + 30)),
                           "end_time": iso(at_pt(ses.today, 7 * 60))}, RAW.format(f"{data_dir}/or5_{s}.json")))
    if s5:
        start = min(cache.last_bar_time(s, "5m", ses.today) for s in s5)
        calls.append(("get_equity_historicals", {"symbols": s5, "interval": "5minute", "start_time": iso(start)},
                      RAW.format(f"{data_dir}/bars5.json")))

    s1 = sorted(s for s, k in needs.items() if "1m" in k)
    if s1:
        # a resting stop set on an earlier day is tested on every bar since its modified_at
        since = {}
        for row in active:
            pos = states[row["id"]].get("position") or {}
            so = pos.get("stop_order")
            if so and row["symbol"] in s1:
                since[row["symbol"]] = min(since.get(row["symbol"], parse_ts(so["modified_at"])),
                                           parse_ts(so["modified_at"]))
        catch = []
        inc = []
        for sym in s1:
            last = cache.last_bar_time(sym, "1m", ses.today)
            old = since.get(sym)
            if last is None or (old is not None and old < ses.open_dt and not _covered(cache, sym, old)):
                catch.append(sym)
            else:
                inc.append((sym, last))
        if catch:
            start = at_pt(ses.today - timedelta(days=4), 60)
            for sym in catch:
                if since.get(sym) is not None and since[sym] < start:
                    start = since[sym]
            calls.append(("get_equity_historicals",
                          {"symbols": catch, "interval": "minute", "bounds": "extended", "start_time": iso(start)},
                          big))
        if inc:
            calls.append(("get_equity_historicals",
                          {"symbols": [s for s, _ in inc], "interval": "minute",
                           "start_time": iso(min(t for _, t in inc))}, RAW.format(f"{data_dir}/bars1.json")))

    sd = sorted(s for s, k in needs.items() if "day" in k and len(ctx.daily_bars(s)) < indicators.MIN_DAILY_FOR_RSI2)
    if sd:
        calls.append(("get_equity_historicals",
                      {"symbols": sd, "interval": "day", "start_time": str(ses.today.replace(year=ses.today.year - 3))},
                      big))

    # the quote last, so it is as fresh as possible when `run` starts (review finding 5)
    qs = sorted(s for s, k in needs.items() if "quote" in k)
    if qs:
        calls.append(("get_equity_quotes", {"symbols": qs}, RAW.format(f"{data_dir}/quotes.json")))
    return calls, None


def _covered(cache, sym, since):
    """The cache holds 1-minute bars from the day of `since` onward."""
    df = cache.frame(sym, "1m")
    return bool(len(df)) and df["t"].iloc[0] <= since


def format_plan(calls):
    out = [f"FETCH {i}: {tool} {json.dumps(args, separators=(',', ':'))} -> {dest}"
           for i, (tool, args, dest) in enumerate(calls, 1)]
    if calls and all(t == "get_earnings_results" for t, _, _ in calls):
        out.append("PLAN AGAIN: after these calls, run plan again for the rest of this check")
    return out
