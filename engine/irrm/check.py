"""One IRRM check, as tasks/irrm-check-procedure.md (section "One check") and the
manual procedure tasks/irrm-check-manual.md define it.

Inputs: dashboard docs (folder), market data (cache + files), now, Close.
Output: updated docs, log lines, trade docs, one write batch (JSON files + manifest)
and one result line.
"""
from __future__ import annotations

import copy
import json
import os
import re
from datetime import date, datetime, timedelta

import pandas as pd

from . import indicators
from .clock import (OPEN_MIN, REGULAR_CLOSE_MIN, Session, at_pt, floor_minutes, fmt_min, hhmm, iso,
                    minute_of_day, parse_ts, pt_date, to_pt)
from .data import Cache, load_docs, session_bars
from .errors import Escalate
from .paper import (fill_test, first_bar_gap_check, normalize_cash, paper_buy, paper_sell, place_stop, r6,
                    raise_trigger, value)
from .tradingdays import sessions_between
from .rules import REGISTRY

QUOTE_MAX_AGE_S = 120          # guardrail 6: quote older than 2 minutes is stale
PUBLISH_LAG_S = 60             # a completed bar may take up to 60 s to be served
MISSED_GAP_MIN = 6             # procedure: more than 6 minutes since the previous check
MAX_LAST_VS_MID = 0.05         # last trade more than 5% from the bid/ask midpoint = contradictory
MAX_ERRORS = 3                 # 3 consecutive data errors
# Donovan's decision 1: only a company-confirmed (verified) report date counts. An estimated
# or unverified date is "cannot be confirmed" (multi-day-stretch.md, support-sweep-swing.md,
# earnings-day-purchase.md BUY rules).
ACCEPT_UNVERIFIED_NEXT_DATE = False


# --------------------------------------------------------------------------- active list

def parse_active(repo: str) -> list[dict]:
    """strategy/ACTIVE.md table -> rows (the only place that names strategies)."""
    path = os.path.join(repo, "strategy", "ACTIVE.md")
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    rows, header = [], None
    for ln in lines:
        if not ln.strip().startswith("|"):
            if header and rows:
                break
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        rows.append(dict(zip(header, cells)))
    need = {"id", "name", "symbol", "rule set", "state doc", "log field"}
    if not rows or not need <= set(header or []):
        raise Escalate("strategy/ACTIVE.md: active strategies table not found")
    for r in rows:
        if not re.fullmatch(r"bot/[A-Za-z0-9_]+", r["state doc"]) or not re.fullmatch(r"[A-Za-z0-9_]+", r["log field"]):
            raise Escalate(f"strategy/ACTIVE.md: bad row {r['id']}")
    return rows


# --------------------------------------------------------------------------- context

class Ctx:
    def __init__(self, ses: Session, cache: Cache, quotes: dict, prev_check, repo=None):
        self.repo = repo
        self.ses = ses
        self.cache = cache
        self.quotes = quotes
        self.prev_check = prev_check
        self._ind5 = {}
        self._dind = {}
        self.macd_symbols = set()      # symbols whose rule sets use 5-minute indicators

    # time helpers
    @staticmethod
    def iso(dt):
        return iso(dt)

    @staticmethod
    def hm(dt):
        return hhmm(dt)

    @staticmethod
    def minute(dt):
        return minute_of_day(dt)

    def first_check_in(self, start_min, end_min):
        """True at the first check at or after start, before end (one chance per session)."""
        if not (start_min <= self.ses.minute < end_min):
            return False
        p = self.prev_check
        return p is None or pt_date(p) != self.ses.today or minute_of_day(p) < start_min

    def latest_5m_end(self):
        """End time of the latest completed 5-minute bar by the clock (capped at Close)."""
        end = floor_minutes(self.ses.now, 5)
        return min(end, self.ses.close_dt)

    # data views
    def bars5(self, sym):
        df = self.cache.frame(sym, "5m")
        df = session_bars(df, 5, self.ses.now, self.ses.today, self.ses.close_min)
        if df.empty:
            return df
        days = sorted({pt_date(t) for t in df["t"]})
        prior = [d for d in days if d < self.ses.today]
        if len(prior) < indicators.HISTORY_SESSIONS:
            return df.iloc[0:0]
        start_day = prior[-indicators.HISTORY_SESSIONS]
        return df[[pt_date(t) >= start_day for t in df["t"]]].reset_index(drop=True)

    def bars1_today(self, sym):
        df = self.cache.frame(sym, "1m")
        df = session_bars(df, 1, self.ses.now, self.ses.today, self.ses.close_min)
        if df.empty:
            return df
        return df[[pt_date(t) == self.ses.today for t in df["t"]]].reset_index(drop=True)

    def bars1_since(self, sym, since):
        """Completed regular 1-minute bars of any cached day that start at or after `since`."""
        df = self.cache.frame(sym, "1m")
        df = session_bars(df, 1, self.ses.now, self.ses.today, self.ses.close_min)
        if df.empty:
            return df
        return df[df["t"] >= since].reset_index(drop=True)

    def earnings_entries(self, sym):
        """Today's earnings result for sym (list of {date, timing, verified, actual}) or None."""
        e = self.cache.earnings
        if not e or e.get("checked") != str(self.ses.today):
            return None
        rec = e.get("by_symbol", {}).get(sym)
        return None if rec is None else rec.get("entries", [])

    def reaction(self, sym):
        """earnings-day-purchase.md "Reaction day". Returns (state, report, text) with state
        "yes" (today is a reaction day on a verified report), "no", or "unconfirmed"."""
        entries = self.earnings_entries(sym)
        if entries is None:
            return "unconfirmed", None, f"no {sym} earnings data read today"
        today = str(self.ses.today)
        past = [x for x in entries if x["date"] <= today]
        if not past:
            return "no", None, "no past report"
        r = past[-1]
        tm = (r.get("timing") or "").lower()
        if r["date"] == today and tm == "am":
            pass
        elif r["date"] < today and tm == "pm" and \
                sessions_between(self.repo, date.fromisoformat(r["date"]), self.ses.today) == 0:
            pass
        else:
            return "no", r, f"not a reaction day (latest report {r['date']} {tm or 'timing n/a'})"
        if r.get("verified") is not True:
            return "unconfirmed", r, f"report {r['date']} {tm} not confirmed by the company"
        return "yes", r, f"reaction day for report {r['date']} {tm}"

    def daily_bars(self, sym):
        df = self.cache.frame(sym, "day")
        if df.empty:
            return df
        return df[df["d"] < self.ses.today].reset_index(drop=True)

    def ind5(self, sym):
        if sym not in self._ind5:
            b = self.bars5(sym)
            ind = indicators.five_minute(b) if len(b) else None
            if ind is not None:
                ind["today_bars"] = int(sum(pt_date(t) == self.ses.today for t in b["t"]))
            self._ind5[sym] = ind
        return self._ind5[sym]

    def dind_if_ready(self, sym):
        if sym not in self._dind:
            self._dind[sym] = indicators.daily(self.daily_bars(sym), self.bars1_today(sym))
        return self._dind[sym]

    def dind(self, sym, required=()):
        d = self.dind_if_ready(sym)
        missing = [k for k in required if d.get(k) is None]
        if missing:
            raise Escalate(f"{sym}: daily indicator(s) {', '.join(missing)} not computable after data checks passed")
        return d

    def earnings_today(self, sym):
        """True: today is a report day. False: the next report date is known and is not today.
        None: cannot confirm (no earnings result read today, or it names no upcoming date):
        the rule sets' "cannot be confirmed ... do not buy" branch."""
        e = self.cache.earnings
        if not e or e.get("checked") != str(self.ses.today):
            return None
        rec = e.get("by_symbol", {}).get(sym)
        if not rec:
            return None
        if str(self.ses.today) in rec.get("dates", []):
            return True
        if rec.get("next") is None:
            return None
        if rec.get("next_verified") is not True and not ACCEPT_UNVERIFIED_NEXT_DATE:
            return None
        return False

    def sessions_after(self, sym, entry_date: str):
        """Trading sessions after entry_date up to and including today (daily bars + today)."""
        df = self.daily_bars(sym)
        n = int(sum(str(d) > entry_date for d in df["d"])) if len(df) else 0
        return n + 1


# --------------------------------------------------------------------------- data checks (guardrail 6)

def quote_problem(sym, q, ses: Session, wall=None):
    """Guardrail 6 for one quote, with the lead's finding 1: a quote stamped outside
    [06:30, Close) PT today, or older than 2 minutes, is stale. Age is measured on the
    wall clock when the engine runs (`wall`), which may be a little after the check's
    decision time (`ses.now`, fixed when `plan` ran)."""
    wall = wall or ses.now
    if not q:
        return f"{sym} quote missing"
    bid, ask = q.get("bid"), q.get("ask")
    if bid is None or ask is None or bid <= 0 or ask <= 0:
        return f"{sym} bid/ask missing"
    if bid > ask:
        return f"{sym} bid {bid} > ask {ask} (contradictory)"
    times = [parse_ts(t) for t in (q.get("bid_time"), q.get("ask_time")) if t]
    if not times and q.get("last_time"):
        times = [parse_ts(q["last_time"])]
    if not times:
        return f"{sym} quote has no timestamp"
    qt = max(times)
    if not (ses.open_dt <= qt < ses.close_dt):
        return f"{sym} quote time {hhmm(qt)} PT outside regular hours (06:30-{fmt_min(ses.close_min)})"
    age = (wall - qt).total_seconds()
    if age > QUOTE_MAX_AGE_S:
        return f"{sym} quote is {int(age)} s old (stale)"
    if age < -5:
        return f"{sym} quote time is in the future (contradictory)"
    if q.get("state") not in (None, "active"):
        return f"{sym} quote state {q.get('state')}"
    last, lt = q.get("last"), q.get("last_time")
    if last and lt and pt_date(parse_ts(lt)) == ses.today:
        mid = (bid + ask) / 2
        if abs(last - mid) / mid > MAX_LAST_VS_MID:
            return f"{sym} last trade {last} far from bid/ask {bid}/{ask} (contradictory)"
    return None


def data_problems(ctx: Ctx, needs: dict) -> list[str]:
    """Guardrail 6 for the bars each symbol needs at this check."""
    ses, out = ctx.ses, []
    for sym, kinds in needs.items():
        if "5m" in kinds:
            b = ctx.bars5(sym)
            if len(b) < indicators.MIN_5M_BARS:
                out.append(f"{sym} 5-minute bars missing (need {indicators.HISTORY_SESSIONS} earlier sessions, >= 400 bars)")
            else:
                expected = floor_minutes(ses.now - timedelta(seconds=PUBLISH_LAG_S), 5)
                expected = min(expected, ses.close_dt)
                last_end = b["t"].iloc[-1] + pd.Timedelta(minutes=5)
                if expected > ses.open_dt and last_end < expected:
                    out.append(f"{sym} latest 5-minute bar ends {hhmm(last_end)} PT, expected {hhmm(expected)} (stale)")
        if "1m" in kinds:
            b = ctx.bars1_today(sym)
            expected = floor_minutes(ses.now - timedelta(seconds=PUBLISH_LAG_S), 1)
            if expected > ses.open_dt:
                last_end = (b["t"].iloc[-1] + pd.Timedelta(minutes=1)) if len(b) else None
                if last_end is None or last_end < expected:
                    out.append(f"{sym} 1-minute bars stale or missing")
                elif first_bar_gap_check(b, ses.open_dt, b["t"].iloc[-1]):
                    out.append(f"{sym} 1-minute bars have gaps today")
        if "day" in kinds:
            d = ctx.daily_bars(sym)
            if len(d) < indicators.MIN_DAILY_FOR_RSI2:
                out.append(f"{sym} daily bars missing (need >= {indicators.MIN_DAILY_FOR_RSI2} sessions)")
            elif (ses.today - d["d"].iloc[-1]).days > 5:
                out.append(f"{sym} daily bars stale (last {d['d'].iloc[-1]})")
            else:
                q = ctx.quotes.get(sym) or {}
                b1 = ctx.bars1_today(sym)
                if len(b1):
                    mid = ((q.get("bid") or 0) + (q.get("ask") or 0)) / 2
                    P = float(b1["c"].iloc[-1])
                    if mid and abs(P - mid) / mid > MAX_LAST_VS_MID:
                        out.append(f"{sym} latest 1-minute close {P} far from quote (contradictory)")
    return out


# --------------------------------------------------------------------------- formatting

def money(x):
    return f"${x:,.2f}"


def signed_money(x):
    return ("+" if x >= 0 else "-") + f"${abs(x):.2f}"


def macd_part(ctx, sym):
    ind = ctx.ind5(sym) if ctx and sym in ctx.macd_symbols else None
    if not ind:
        return "MACD n/a (not used)"
    return f"MACD {ind['macd']:.4f} / Sig {ind['signal']:.4f} / Hist {ind['hist']:+.4f}"


def bal_part(st):
    return (f"Bal {money(float(st['balance']))}, Value {money(value(st))} "
            f"(P&L {signed_money(float(st.get('realized_pnl') or 0))})")


def pos_part(rs, ctx, st):
    pos = st.get("position")
    if not pos:
        return "Pos: none"
    s = f"Pos: {pos['shares']:.6f} sh @ {money(pos['cost_price'])}, peak {money(pos['peak_price'])}"
    if pos.get("stop_price") is not None:
        s += f", stop {money(pos['stop_price'])} ({pos.get('stop_reason')})"
    return s + rs.pos_text(ctx, st, pos)


# --------------------------------------------------------------------------- the check

class Result:
    def __init__(self):
        self.trades = []        # trade docs (id, data)
        self.errors = []
        self.end_run = None
        self.escalate = None
        self.notes = []


def default_state(row, rs):
    st = {"symbol": row["symbol"], "phase": "paper", "balance": 5.00, "value": 5.00, "principal": 5.00,
          "realized_pnl": 0, "position": None, "check_count": 0, "last_sell_time": None,
          "updated_at": None}
    for f in rs.EXTRA_STATE:
        st[f] = None
    return st


def compute_needs(ctx, active, states):
    """Data each symbol needs at this check: 'quote', '5m', 'or5m', '1m', 'day'. A symbol
    with an empty set is not fetched at all (no quote, no bars)."""
    needs = {r["symbol"]: set() for r in active}
    for row in active:
        rs = REGISTRY[row["rule set"]]()
        st = states[row["id"]]
        pos = st.get("position")
        if st.get("symbol") != row["symbol"]:
            if pos:   # schema.md: sell at the old symbol's bid first; nothing else this check
                needs.setdefault(st["symbol"], set()).add("quote")
                continue
            st = dict(st, symbol=row["symbol"])
        n = set(rs.needs(ctx, st))
        if rs.EOD and pos and pt_date(parse_ts(pos["entry_time"])) < ctx.ses.today:
            n |= {"1m", "quote"}   # missed liquidation sells at today's first 1-minute bar's open
        needs[row["symbol"]].update(n)
    return needs


def run_check(repo, docs_dir, cache_dir, now: datetime, close_min: int | None, quotes: dict | None = None,
              fetch_error: str | None = None, out_dir: str | None = None, fresh: bool = False, wall=None):
    """Run one check. `now` is the decision time: the time `plan` chose the data, so windows
    and needs are the same in plan and run (review finding 1). `wall` is the clock when run
    starts, used only for the quote's age. Returns (line, result, batch_manifest_path or None)."""
    wall = wall or now
    notes = []
    if close_min is None:
        close_min = REGULAR_CLOSE_MIN
        notes.append("Close missing, assumed 13:00 PT")
    ses = Session(now, close_min)
    label = f"{ses.label()} PT"
    active = parse_active(repo)
    for row in active:
        if row["rule set"] not in REGISTRY:
            raise Escalate(f"unknown rule set '{row['rule set']}' for strategy {row['id']}")
    if not ses.in_hours:
        return f"{label} — outside regular hours (06:30-{fmt_min(close_min)} PT), no action — CONTINUE", Result(), None

    docs = load_docs(docs_dir)
    bot_docs = [p for p in docs if p.startswith("bot/")]
    if not bot_docs and not fresh:
        raise Escalate("no bot docs were read (dashboard read failed or empty dashboard)")
    for p, d in docs.items():
        if d["version"] is None:
            raise Escalate(f"doc {p} has no version to pin")

    cache = Cache(cache_dir)
    quotes = quotes or {}

    check_doc = copy.deepcopy(docs.get("bot/check", {"data": {"updated_at": None, "consecutive_errors": 0},
                                                     "version": None}))
    prev_check = parse_ts(check_doc["data"]["updated_at"]) if check_doc["data"].get("updated_at") else None
    if prev_check and prev_check > ses.now + timedelta(seconds=5):
        raise Escalate("bot/check updated_at is later than now (clock or data contradiction)")

    states, state_versions, pre_lines = {}, {}, {}
    for row in active:
        rs = REGISTRY[row["rule set"]]()
        d = docs.get(row["state doc"])
        if d is None:
            st = default_state(row, rs)
            state_versions[row["id"]] = None
        else:
            st = copy.deepcopy(d["data"])
            state_versions[row["id"]] = d["version"]
            for f in rs.EXTRA_STATE:
                st.setdefault(f, None)
            try:
                note = normalize_cash(st)
            except ValueError as e:
                raise Escalate(f"{row['state doc']}: {e}")
            if note:
                pre_lines.setdefault(row["id"], []).append(note)
            if st.get("symbol") != row["symbol"] and not st.get("position"):
                # schema.md: flat -> switch to the row's symbol, keep balance and history
                pre_lines.setdefault(row["id"], []).append(
                    f"symbol changed from {st.get('symbol')} to {row['symbol']}")
                st["symbol"] = row["symbol"]
        states[row["id"]] = st

    day_path = f"days/{ses.today}"
    day = docs.get(day_path)
    day_data = copy.deepcopy(day["data"]) if day else {"date": str(ses.today), "summary": ""}
    day_version = day["version"] if day else None
    for row in active:
        day_data.setdefault(row["log field"], [])
        if not isinstance(day_data[row["log field"]], list):
            raise Escalate(f"day doc field {row['log field']} is not a list")

    ctx = Ctx(ses, cache, quotes, prev_check, repo)
    ctx.macd_symbols = {r["symbol"] for r in active if REGISTRY[r["rule set"]].USES_5M}
    res = Result()
    res.notes = notes
    lines = {row["id"]: [] for row in active}
    for sid, notes_ in pre_lines.items():
        lines[sid].extend(f"[{label}] {n}" for n in notes_)

    # Missed checks: only within today's trading day (schedule notes, paragraph 2)
    # (schema.md: while bot/check.updated_at is null there are no missed checks to log)
    since = prev_check if (prev_check and pt_date(prev_check) == ses.today) else ses.open_dt
    if prev_check and (ses.now - since) > timedelta(minutes=MISSED_GAP_MIN):
        for row in active:
            lines[row["id"]].append(f"MISSED CHECKS from {hhmm(since)} to {hhmm(ses.now)} PT")

    errors = int(check_doc["data"].get("consecutive_errors") or 0)
    syms = sorted({r["symbol"] for r in active})

    def no_action_all(reason):
        for row in active:
            st = states[row["id"]]
            q = quotes.get(row["symbol"]) or {}
            ba = (f"bid/ask {money(q['bid'])}/{money(q['ask'])}" if q.get("bid") and q.get("ask") else "bid/ask n/a")
            lines[row["id"]].append(
                f"[{label}] {st['symbol']} {ba} | MACD n/a | {pos_part(REGISTRY[row['rule set']](), None, st)} | "
                f"{bal_part(st)} | ACTION: NO ACTION — {reason}")

    good = False
    if fetch_error:
        errors += 1
        res.errors.append(fetch_error)
        no_action_all(f"data error: {fetch_error}")
    else:
        needs = compute_needs(ctx, active, states)
        qsyms = sorted(s for s, k in needs.items() if "quote" in k)
        # procedure "Market holiday": from 06:45, no fetched symbol has a trade from today
        lts = [(quotes.get(s) or {}).get("last_time") for s in qsyms]
        holiday = ses.minute >= 6 * 60 + 45 and bool(lts) and all(lts) and not any(
            pt_date(parse_ts(t)) == ses.today for t in lts)
        if holiday:
            for row in active:
                lines[row["id"]].append(f"[{label}] MARKET CLOSED (holiday) — no action")
            res.end_run = "market holiday"
        else:
            probs = [p for s in qsyms for p in [quote_problem(s, quotes.get(s), ses, wall)] if p]
            if not probs:
                probs = data_problems(ctx, needs)
            if probs:
                stop_only = all("1-minute" in p for p in probs) and any(
                    (states[r["id"]].get("position") or {}).get("stop_order") for r in active)
                if stop_only:
                    # stop-orders.md "Missing 1-minute bars" conflicts with guardrail 6 here
                    raise Escalate("1-minute bars missing while a stop order rests: " + "; ".join(probs))
                errors += 1
                res.errors.extend(probs)
                no_action_all("guardrail 6: " + "; ".join(probs))
            else:
                good = True
                for row in active:
                    st = states[row["id"]]
                    if st["symbol"] != row["symbol"]:
                        _switch_symbol(ctx, row, st, lines[row["id"]], res, label)
                    elif "quote" in needs.get(row["symbol"], set()):
                        _run_strategy(ctx, row, st, lines[row["id"]], res, label)
                    else:
                        _idle_line(ctx, row, st, lines[row["id"]], label)
    if good:
        errors = 0
    if errors >= MAX_ERRORS and not res.end_run:
        res.end_run = "3 consecutive data errors"
        for row in active:
            lines[row["id"]].append(f"[{label}] 3 consecutive data errors — the bot stopped checking")

    # ---- updated docs
    now_iso = iso(ses.now)
    for row in active:
        st = states[row["id"]]
        st["check_count"] = int(st.get("check_count") or 0) + 1
        st["updated_at"] = now_iso
        st["value"] = value(st)        # Donovan's decision 3 (schema.md `value`)
        day_data[row["log field"]].extend(lines[row["id"]])
    check_doc["data"]["updated_at"] = now_iso
    check_doc["data"]["consecutive_errors"] = errors

    ops = [("bot/check", check_doc["data"], check_doc["version"])]
    for row in active:
        ops.append((row["state doc"], states[row["id"]], state_versions[row["id"]]))
    ops.append((day_path, day_data, day_version))
    for tid, tdata in res.trades:
        ops.append((f"trades/{tid}", tdata, None))
    manifest = write_batch(out_dir, ops) if out_dir else None
    return result_line(label, res), res, manifest


def _run_strategy(ctx: Ctx, row, st, out_lines, res: Result, label):
    rs = REGISTRY[row["rule set"]]()
    sym, ses = row["symbol"], ctx.ses
    q = ctx.quotes[sym]
    bid, ask = float(q["bid"]), float(q["ask"])
    actions, extra = [], []

    def sell(price, exit_time, reason, gap=False, note=""):
        pos = st["position"]
        t = paper_sell(st, price, exit_time)
        tid = f"{to_pt(exit_time).strftime('%Y%m%d-%H%M')}-{row['id']}-sell"
        res.trades.append((tid, {"ts": iso(exit_time), "strategy": row["id"], "side": "sell", "price": price,
                                 "shares": t["shares"], "amount": t["amount"], "pnl": t["pnl"],
                                 "reason": reason, "gap": bool(gap)}))
        actions.append(("SELL", f"{reason}" + (" (GAP)" if gap else "")))
        extra.append(f"[{label}] SELL {t['shares']:.6f} sh {sym} @ {money(price)} at {hhmm(exit_time)} PT, "
                     f"reason {reason}{' — GAP' if gap else ''}{note}; cost {money(pos['cost_basis'])}, "
                     f"proceeds {money(t['amount'])}, trade P&L {signed_money(t['pnl'])}")

    pos = st.get("position")
    # 1. Missed end-of-day liquidation (end-of-day.md "Missed liquidation")
    if rs.EOD and pos and pt_date(parse_ts(pos["entry_time"])) < ses.today:
        b1 = ctx.bars1_today(sym)
        first = b1[b1["t"] == ses.open_dt] if len(b1) else b1
        if len(first) == 0:
            if ses.now < ses.open_dt + timedelta(minutes=2, seconds=PUBLISH_LAG_S):
                out_lines.append(f"[{label}] {sym} bid/ask {money(bid)}/{money(ask)} | {pos_part(rs, ctx, st)} | "
                                 f"ACTION: NO ACTION — EOD liquidation was missed; waiting for today's opening "
                                 f"1-minute bar to sell at the open")
                return
            raise Escalate(f"{row['id']}: missed liquidation but today's opening 1-minute bar is missing")
        sell(float(first["o"].iloc[0]), ses.open_dt, "EOD liquidation (missed — sold at next open)",
             note=" (EOD liquidation missed — position held overnight)")
        pos = None
    # 2. Resting stop fill test (stop-orders.md "Fill test")
    if pos and rs.STOPS and pos.get("stop_order"):
        b1 = ctx.bars1_today(sym)
        modified = parse_ts(pos["stop_order"]["modified_at"])
        since = max(modified, ses.open_dt)
        if len(b1) and first_bar_gap_check(b1, since, b1["t"].iloc[-1]):
            raise Escalate(f"{row['id']}: 1-minute bars have gaps since the stop was set")
        # the order rests across days (earnings-day-purchase.md): test every bar since modified_at
        f = fill_test(pos, ctx.bars1_since(sym, modified), bid, ses.now)
        if f:
            sell(f["price"], f["exit_time"], pos.get("stop_reason") or "stop", gap=f["gap"])
            pos = None
    # 3. Other exits in the SELL rule
    if pos:
        ex = rs.other_exit(ctx, st, pos, bid)
        if ex:
            sell(ex[1], ses.now, ex[0])
            pos = None
    # 4. End-of-day liquidation from Close - 10 min (end-of-day.md "Liquidation")
    if pos and rs.EOD and ses.eod:
        sell(bid, ses.now, "EOD liquidation")
        pos = None
    # 5. Recompute stop levels and raise the trigger; common position fields
    if pos:
        pos["peak_price"] = max(float(pos["peak_price"]), bid)
        pos["last_bid"] = bid
        if rs.STOPS:
            stop, reason, stops = rs.stop_levels(ctx, st, pos, bid)
            raise_trigger(pos, stop, reason, stops, ses.now)
    why = ""
    # 6. BUY (no new positions from Close - 10 min)
    if not st.get("position"):
        if ses.eod:
            why = f"no new positions from {fmt_min(ses.eod_min)}"
        else:
            sig, why = rs.buy(ctx, st)
            if sig:
                newpos = paper_buy(st, ask, ses.now)
                if newpos is None:
                    why = "balance too small to buy"
                else:
                    newpos.update(sig.pos_extra)
                    newpos["last_bid"] = bid
                    st["position"] = newpos
                    st.update(sig.state_extra)
                    if rs.STOPS:
                        stop, reason, stops = rs.stop_levels(ctx, st, newpos, bid)
                        place_stop(newpos, stop, reason, stops)
                    tid = f"{to_pt(ses.now).strftime('%Y%m%d-%H%M')}-{row['id']}-buy"
                    res.trades.append((tid, {"ts": iso(ses.now), "strategy": row["id"], "side": "buy",
                                             "price": ask, "shares": newpos["shares"],
                                             "amount": newpos["cost_basis"], "reason": sig.reason, "gap": False}))
                    actions.append(("BUY", sig.reason))
                    stop_txt = f", stop {money(newpos['stop_price'])} ({newpos['stop_reason']})" if rs.STOPS else ""
                    extra.append(f"[{label}] BUY {newpos['shares']:.6f} sh {sym} @ {money(ask)} (ask), cost "
                                 f"{money(newpos['cost_basis'])}; {sig.detail or sig.reason}{stop_txt}; no P&L yet")
    elif not actions:
        why = "holding"
    act = " + ".join(a for a, _ in actions) if actions else "NO ACTION"
    reason = "; ".join(r for _, r in actions) if actions else why
    adds = rs.additions(ctx, st)
    parts = [f"[{label}] {sym} bid/ask {money(bid)}/{money(ask)}", macd_part(ctx, sym)]
    if adds:
        parts.append(adds)
    parts += [pos_part(rs, ctx, st),
              bal_part(st),
              f"ACTION: {act} — {reason}"]
    out_lines.append(" | ".join(parts))
    out_lines.extend(extra)


def result_line(label, res: Result):
    if res.trades:
        tr = "; ".join(f"{d['strategy']} {d['side'].upper()} {d['shares']:.6f} @ {money(d['price'])}"
                       + (f" ({d['reason']})" if d['side'] == 'sell' else "") for _, d in res.trades)
    else:
        tr = "no trades"
    err = "; ".join(res.errors) if res.errors else "no errors"
    note = (" — " + "; ".join(res.notes)) if res.notes else ""
    end = f"END RUN ({res.end_run})" if res.end_run else "CONTINUE"
    return f"{label} — {tr} — {err}{note} — {end}"


def write_batch(out_dir, ops):
    """One JSON file per doc plus batch.json: [{path, file, if_version}] (if_version null = create)."""
    os.makedirs(out_dir, exist_ok=True)
    manifest = []
    for path, data, version in ops:
        fname = path.replace("/", "__") + ".json"
        with open(os.path.join(out_dir, fname), "w", encoding="utf-8") as fh:
            json.dump(_clean(data), fh, ensure_ascii=False, indent=1)
        manifest.append({"path": path, "file": os.path.join(out_dir, fname), "if_version": version})
    mpath = os.path.join(out_dir, "batch.json")
    with open(mpath, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1)
    return mpath


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, float):
        return round(o, 6)
    return o


def _idle_line(ctx, row, st, out_lines, label):
    """A strategy whose symbol needs no data at this check: no quote, no action."""
    rs = REGISTRY[row["rule set"]]()
    out_lines.append(f"[{label}] {row['symbol']} (not fetched) | {pos_part(rs, ctx, st)} | {bal_part(st)} | "
                     f"ACTION: NO ACTION — {rs.idle_reason(ctx, st)}")


def _switch_symbol(ctx, row, st, out_lines, res, label):
    """schema.md: the state doc's symbol differs from its row and a position is open: sell it at
    the old symbol's current bid, then switch. Never buy the new symbol in the same check."""
    old, new, ses = st["symbol"], row["symbol"], ctx.ses
    q = ctx.quotes[old]
    bid = float(q["bid"])
    pos = st["position"]
    t = paper_sell(st, bid, ses.now)
    tid = f"{to_pt(ses.now).strftime('%Y%m%d-%H%M')}-{row['id']}-sell"
    res.trades.append((tid, {"ts": iso(ses.now), "strategy": row["id"], "side": "sell", "price": bid,
                             "shares": t["shares"], "amount": t["amount"], "pnl": t["pnl"],
                             "reason": "symbol changed", "gap": False}))
    st["symbol"] = new
    out_lines.append(f"[{label}] {old} bid/ask {money(bid)}/{money(float(q['ask']))} | Pos: none | {bal_part(st)} | "
                     f"ACTION: SELL — symbol changed from {old} to {new}; no buy of {new} this check")
    out_lines.append(f"[{label}] SELL {t['shares']:.6f} sh {old} @ {money(bid)}, reason symbol changed; cost "
                     f"{money(pos['cost_basis'])}, proceeds {money(t['amount'])}, trade P&L {signed_money(t['pnl'])}")

