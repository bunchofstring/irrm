"""Inputs: dashboard docs, market data files and the dated cache.

Market data comes as the provider's raw JSON, saved unchanged (Robinhood
get_equity_quotes, get_equity_historicals, get_earnings_results or
get_earnings_calendar). Bars may also come as a neutral CSV:

  bars CSV: symbol,interval,begins_at,open,high,low,close[,session]
            interval is one of minute, 5minute, day

Quotes and earnings are read only from raw JSON: the engine takes bid, ask, last
and the venue times itself, so nothing is transcribed by hand.
Earnings are read only from a file whose name starts with "earnings" (the name
`plan` gives it), so an empty result of another call can never clear them.
Only regular-session, non-interpolated bars are kept (lead finding 2: drop any
bar whose `session` is present and not "reg"), and only bars that had ended when
they were ingested (review finding 2: a forming bar is never cached).
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import date, timedelta

import pandas as pd

from .clock import OPEN_MIN, REGULAR_CLOSE_MIN, at_pt, parse_ts, pt_date, minute_of_day
from .errors import Escalate

INTERVALS = {"minute": "1m", "1minute": "1m", "1m": "1m", "5minute": "5m", "5m": "5m",
             "day": "day", "1d": "day", "daily": "day"}
BAR_MINUTES = {"1m": 1, "5m": 5}


# --------------------------------------------------------------------------- market data

def _f(x):
    if x is None or x == "":
        return None
    return float(x)


def parse_market_file(path: str) -> dict:
    """Return {"quotes": {sym: {...}}, "bars": [(sym, kind, rec)],
    "earnings": {sym: [{"date", "actual", "verified"}]} | None}.
    Earnings is None unless this is an earnings file."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    name = os.path.basename(path).lower()
    is_earn = name.startswith("earnings")
    out = {"quotes": {}, "bars": [], "earnings": {} if is_earn else None}
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        obj = json.loads(stripped)
        _parse_json(obj, out, is_earn)
        if is_earn:
            m = re.match(r"earnings_([A-Za-z.]+)\.", os.path.basename(path))
            if m:
                out["earnings"].setdefault(m.group(1).upper(), [])
    else:
        if is_earn:
            raise Escalate("earnings file is not the tool's raw JSON")
        _parse_csv(stripped, out)
    return out


def _parse_json(obj, out, is_earn):
    results = obj
    if isinstance(obj, dict):
        results = obj.get("data", obj)
        if isinstance(results, dict):
            results = results.get("results", [])
    if not isinstance(results, list):
        raise Escalate("market data file: unknown JSON shape")
    for r in results:
        if "quote" in r:
            q = r["quote"] or {}
            out["quotes"][q.get("symbol") or r.get("symbol")] = {
                "bid": _f(q.get("bid_price")), "ask": _f(q.get("ask_price")),
                "last": _f(q.get("last_trade_price")),
                "bid_time": q.get("venue_bid_time"), "ask_time": q.get("venue_ask_time"),
                "last_time": q.get("venue_last_trade_time"),
                "state": q.get("state"), "has_traded": q.get("has_traded"),
            }
        elif "bars" in r:
            kind = INTERVALS.get(str(r.get("interval")), None)
            if kind is None:
                raise Escalate(f"bars with unknown interval {r.get('interval')}")
            for b in r["bars"]:
                out["bars"].append((r["symbol"], kind, {
                    "t": b["begins_at"], "o": _f(b["open_price"]), "h": _f(b["high_price"]),
                    "l": _f(b["low_price"]), "c": _f(b["close_price"]),
                    "session": b.get("session"), "interpolated": bool(b.get("interpolated", False)),
                }))
        elif "report" in r:
            if not is_earn:
                raise Escalate("earnings entries in a file not named earnings_*")
            out["earnings"].setdefault(r["symbol"], []).append({
                "date": r["report"]["date"], "verified": r["report"].get("verified"),
                "timing": r["report"].get("timing"), "actual": (r.get("eps") or {}).get("actual")})
        else:
            raise Escalate("market data file: unknown result entry")


def _parse_csv(text, out):
    rows = list(csv.DictReader(io.StringIO(text)))
    header = text.splitlines()[0].replace(" ", "").lower() if text.strip() else ""
    if header.startswith("symbol,interval,begins_at"):
        for r in rows:
            kind = INTERVALS.get(r["interval"].strip())
            if kind is None:
                raise Escalate(f"bars CSV: unknown interval {r['interval']}")
            out["bars"].append((r["symbol"].strip(), kind, {
                "t": r["begins_at"].strip(), "o": _f(r["open"]), "h": _f(r["high"]),
                "l": _f(r["low"]), "c": _f(r["close"]),
                "session": (r.get("session") or "").strip() or None, "interpolated": False,
            }))
    else:
        raise Escalate(f"market data file: not raw JSON and not a bars CSV ('{header[:40]}')")


# --------------------------------------------------------------------------- cache

class Cache:
    """Per-day cache in the session container: /tmp/irrm/<YYYY-MM-DD>/.

    Holds what does not change once completed: daily bars, earlier sessions'
    5-minute bars, today's completed 1- and 5-minute bars, and the earnings
    calendar result read today. Quotes are never cached.
    """

    def __init__(self, root: str):
        self.root = root
        os.makedirs(root, exist_ok=True)
        self.bars = {k: self._load(f"bars_{k}.json") for k in ("1m", "5m", "day")}
        self.earnings = self._load("earnings.json", default=None)

    def _load(self, name, default=None):
        p = os.path.join(self.root, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                return json.load(fh)
        return {} if default is None and name != "earnings.json" else default

    def save(self):
        for k, v in self.bars.items():
            _dump(os.path.join(self.root, f"bars_{k}.json"), v)
        if self.earnings is not None:
            _dump(os.path.join(self.root, "earnings.json"), self.earnings)

    def ingest(self, parsed: dict, today: date, now):
        """Merge bars and earnings. `now` (wall clock at ingest) drops every bar that had not
        ended yet, and today's daily bar; None only for test fixtures and replays."""
        for sym, kind, rec in parsed["bars"]:
            if rec.get("interpolated"):
                continue
            if rec.get("session") not in (None, "", "reg"):
                continue
            t = parse_ts(rec["t"])
            if now is not None:
                if kind == "day" and t.date() >= today:
                    continue
                if kind != "day" and t + timedelta(minutes=BAR_MINUTES[kind]) > now:
                    continue
            book = self.bars[kind].setdefault(sym, {})
            key = rec["t"] if kind != "day" else str(t.date())
            book[key] = {k: rec[k] for k in ("t", "o", "h", "l", "c")}
        if parsed["earnings"] is not None:
            e = self.earnings if (self.earnings and self.earnings.get("checked") == str(today)) else \
                {"checked": str(today), "by_symbol": {}}
            for sym, entries in parsed["earnings"].items():
                old = e["by_symbol"].get(sym)
                if not entries and old and old.get("dates"):
                    continue          # never replace a real result read today with an empty one
                dates = sorted({x["date"] for x in entries})
                upcoming = sorted(x["date"] for x in entries if x["date"] >= str(today))
                e["by_symbol"][sym] = {"dates": dates, "next": upcoming[0] if upcoming else None,
                                       "next_verified": next((x.get("verified") for x in entries
                                                              if upcoming and x["date"] == upcoming[0]), None),
                                       "entries": sorted(entries, key=lambda x: x["date"])}
            self.earnings = e

    # ---- views
    def frame(self, sym: str, kind: str) -> pd.DataFrame:
        book = self.bars[kind].get(sym, {})
        if not book:
            return pd.DataFrame(columns=["t", "o", "h", "l", "c"])
        df = pd.DataFrame(list(book.values()))
        if kind == "day":
            df["d"] = [parse_ts(t).date() for t in df["t"]]
            df = df.sort_values("d").reset_index(drop=True)
        else:
            df["t"] = [parse_ts(t) for t in df["t"]]
            df = df.sort_values("t").reset_index(drop=True)
        return df

    def last_bar_time(self, sym, kind, today):
        df = self.frame(sym, kind)
        if df.empty:
            return None
        if kind == "1m":
            df = df[[pt_date(t) == today for t in df["t"]]]
            if df.empty:
                return None
        return df["t"].iloc[-1]


def _dump(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=0, sort_keys=True)
    os.replace(tmp, path)


def session_bars(df: pd.DataFrame, minutes: int, now, today, close_min: int) -> pd.DataFrame:
    """Completed regular-hours bars: begin in [06:30, Close) PT and end <= now."""
    if df.empty:
        return df
    td = pd.Timedelta(minutes=minutes)
    keep = []
    for t in df["t"]:
        m = minute_of_day(t)
        d = pt_date(t)
        cm = close_min if d == today else REGULAR_CLOSE_MIN
        ok = d <= today and m >= OPEN_MIN and m + minutes <= cm and t + td <= now
        keep.append(ok)
    return df[keep].reset_index(drop=True)


# --------------------------------------------------------------------------- dashboard docs

def load_docs(folder: str) -> dict:
    """Read docs saved by the dashboard tool into {"bot/check": {"data":..,"version":..}, ...}.

    Accepted per file: {"path"|"collection"+"id", "data", "version"}; {"id","data","version"}
    with the collection taken from the parent folder or a `<collection>__<id>.json` name;
    JSON lines of such objects; {"exists": false} marks a missing doc.
    """
    docs = {}
    if not os.path.isdir(folder):
        return docs
    for dirpath, _, files in os.walk(folder):
        for name in sorted(files):
            if not (name.endswith(".json") or name.endswith(".jsonl")):
                continue
            p = os.path.join(dirpath, name)
            with open(p, encoding="utf-8") as fh:
                text = fh.read().strip()
            if not text:
                continue
            try:
                objs = [json.loads(text)]
            except json.JSONDecodeError:
                objs = [json.loads(line) for line in text.splitlines() if line.strip()]
            if len(objs) == 1 and isinstance(objs[0], list):
                objs = objs[0]
            stem = name.rsplit(".", 1)[0]
            parent = os.path.basename(dirpath)
            for o in objs:
                if not isinstance(o, dict):
                    raise Escalate(f"doc file {name}: not an object")
                if o.get("exists") is False:
                    continue
                path = o.get("path")
                if not path and o.get("collection") and o.get("id"):
                    path = f"{o['collection']}/{o['id']}"
                if not path and o.get("id"):
                    if parent in ("bot", "days", "trades"):
                        path = f"{parent}/{o['id']}"
                    elif "__" in stem:
                        path = f"{stem.split('__')[0]}/{o['id']}"
                    elif stem in ("bot", "days", "trades"):
                        path = f"{stem}/{o['id']}"
                if not path and "__" in stem:
                    path = stem.replace("__", "/")
                if not path and parent in ("bot", "days"):
                    path = f"{parent}/{stem}"
                if not path:
                    raise Escalate(f"doc file {name}: cannot tell which doc it is")
                data = o["data"] if "data" in o else {k: v for k, v in o.items()
                                                       if k not in ("version", "path", "id", "collection", "updatedAt")}
                version = o.get("version")
                if path in docs:
                    raise Escalate(f"doc {path} read twice")
                docs[path] = {"data": data, "version": version}
    return docs
