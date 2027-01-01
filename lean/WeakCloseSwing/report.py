"""Conventions-v1 report for a LEAN run of IrrmWeakCloseSwing.

LEAN's own statistics sample equity only on days that have minute data and use LEAN's
risk-free model, so they do not follow irrm-backtest conventions. This script rebuilds
daily equity from the TRADE lines in LEAN's log, values it at the official close of every
trading day in the range, and prints the conventions metrics as JSON.

  python3 report.py --log <Results>/IrrmWeakCloseSwing-log.txt \
      --daily-zip <data>/equity/usa/daily/amzn.zip \
      --tbill tbill_3month_monthly.csv          # optional: Alpha Vantage TREASURY_YIELD csv
      [--start 2020-11-02 --end 2026-11-30 --split 2024-11-26]

Several logs (one per cost) can be given to --log; the first is reported in full and the
rest as a cost table.
"""
import argparse
import json
import zipfile

SCALE = 1_000_000


def load_daily(path):
    with zipfile.ZipFile(path) as z:
        rows = z.read(z.namelist()[0]).decode().split("\n")
    out = []
    for line in rows:
        if not line.strip():
            continue
        f = line.replace(" 00:00", "").split(",")
        d = f"{f[0][:4]}-{f[0][4:6]}-{f[0][6:]}"
        out.append((d, int(f[4]) / 10000))
    return out


def load_tbill(path):
    """Monthly 3-month yields in percent, keyed YYYY-MM. Missing months reuse the last known."""
    if not path:
        return None
    tb = {}
    for line in open(path):
        f = line.strip().split(",")
        if len(f) == 2 and f[0][:4].isdigit():
            tb[f[0][:7]] = float(f[1])
    return tb


def rf_for(tb, month):
    if not tb:
        return 0.0
    known = [m for m in tb if m <= month]
    return tb[max(known)] / 100 / 252 if known else 0.0


def load_trades(path):
    trades = []
    for line in open(path):
        i = line.find("TRADE,")
        if i < 0:
            continue
        f = line[i:].strip().split(",")
        trades.append(dict(entry=f[1], entry_time=f[2], exit=f[3], exit_time=f[4], entry_px=float(f[5]),
                           exit_px=float(f[6]), qty=int(float(f[7])), ret=float(f[8]), reason=f[10]))
    return trades


def minutes_after_open(hhmm):
    h, m = map(int, hhmm.split(":"))
    return (h - 9) * 60 + m - 30


def daily_equity(trades, closes, start, end, cash):
    by_entry, by_exit = {}, {}
    for t in trades:
        by_entry.setdefault(t["entry"], []).append(t)
        by_exit.setdefault(t["exit"], []).append(t)
    held, eq, nights, held_min, all_min = None, [], 0, 0, 0
    days = [(d, c) for d, c in closes if start <= d <= end]
    for d, c in days:
        # A day's session length is unknown from daily bars; 390 minutes is used for all days.
        all_min += 390
        exited = by_exit.get(d, [])
        for t in exited:
            cash += t["qty"] * t["exit_px"]
            held = None
            held_min += minutes_after_open(t["exit_time"])
        for t in by_entry.get(d, []):
            cash -= t["qty"] * t["entry_px"]
            held = t
            held_min += 390 - minutes_after_open(t["entry_time"])
        if held and held["entry"] != d and not exited:
            held_min += 390
        eq.append((d, cash + (held["qty"] * c if held else 0)))
        nights += 1 if held else 0
    return eq, held_min / all_min, nights / len(days)


def equity_metrics(eq, base, tb):
    rets, prev = [], base
    for d, e in eq:
        rets.append((d, e / prev - 1))
        prev = e
    n = len(rets)
    total = eq[-1][1] / base - 1
    mu = sum(r for _, r in rets) / n
    vol = (sum((r - mu) ** 2 for _, r in rets) / (n - 1)) ** 0.5 * 252 ** 0.5
    ex = [r - rf_for(tb, d[:7]) for d, r in rets]
    me = sum(ex) / n
    sde = (sum((x - me) ** 2 for x in ex) / (n - 1)) ** 0.5
    down = (sum(min(x, 0) ** 2 for x in ex) / n) ** 0.5
    peak, peak_d, mdd, dd = base, eq[0][0], 0.0, None
    for d, e in eq:
        if e > peak:
            peak, peak_d = e, d
        if e / peak - 1 < mdd:
            mdd, dd = e / peak - 1, (peak_d, d, peak)
    recovered = "not recovered"
    if dd:
        recovered = next((d for d, e in eq if d > dd[1] and e >= dd[2]), "not recovered")
    out = dict(sessions=n, total_pct=total * 100, volatility_pct=vol * 100,
               sharpe=me / sde * 252 ** 0.5, sortino=me / down * 252 ** 0.5 if down else None,
               max_drawdown_pct=mdd * 100, drawdown_peak=dd and dd[0], drawdown_trough=dd and dd[1],
               recovered=recovered, worst_day_pct=min(r for _, r in rets) * 100)
    if n >= 252:
        out["annualized_pct"] = ((1 + total) ** (252 / n) - 1) * 100
    return out


def trade_metrics(trades):
    r = [t["ret"] for t in trades]
    n = len(r)
    if n < 2:
        return dict(trades=n)
    m = sum(r) / n
    sd = (sum((x - m) ** 2 for x in r) / (n - 1)) ** 0.5
    wins = [x for x in r if x > 0]
    losses = [x for x in r if x <= 0]
    exits = {}
    for t in trades:
        exits[t["reason"]] = exits.get(t["reason"], 0) + 1
    return dict(trades=n, hit_rate_pct=len(wins) / n * 100,
                avg_win_pct=sum(wins) / len(wins) * 100 if wins else None,
                avg_loss_pct=sum(losses) / len(losses) * 100 if losses else None,
                profit_factor=sum(wins) / -sum(losses) if losses and sum(losses) else None,
                worst_trade_pct=min(r) * 100, mean_trade_pct=m * 100, t_stat=m / (sd / n ** 0.5),
                exits=exits)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", nargs="+", required=True)
    ap.add_argument("--daily-zip", required=True)
    ap.add_argument("--tbill")
    ap.add_argument("--start", default="2020-11-02")
    ap.add_argument("--end", default="2026-11-30")
    ap.add_argument("--split", default="2024-11-26", help="first day of the second sub-period")
    args = ap.parse_args()
    closes, tb = load_daily(args.daily_zip), load_tbill(args.tbill)
    cash0 = 5.0 * SCALE
    report = {}
    for i, log in enumerate(args.log):
        trades = load_trades(log)
        eq, tim, nights = daily_equity(trades, closes, args.start, args.end, cash0)
        r = dict(log=log, **equity_metrics(eq, cash0, tb), **trade_metrics(trades),
                 time_in_market_pct=tim * 100, nights_held_pct=nights * 100, end_balance=eq[-1][1] / SCALE)
        if i == 0:
            years = sorted({d[:4] for d, _ in eq})
            r["years_pct"] = {}
            prev = cash0
            for y in years:
                g = 1.0
                for d, e in eq:
                    if d[:4] == y:
                        g *= e / prev
                    if d[:4] <= y:
                        prev = e
                prev = next(e for d, e in reversed(eq) if d[:4] <= y)
                r["years_pct"][y] = (g - 1) * 100
            pre = [(d, e) for d, e in eq if d < args.split]
            post = [(d, e) for d, e in eq if d >= args.split]
            if pre and post:
                r["before_split"] = dict(**equity_metrics(pre, cash0, tb),
                                         **trade_metrics([t for t in trades if t["exit"] < args.split]))
                r["from_split"] = dict(**equity_metrics(post, pre[-1][1], tb),
                                       **trade_metrics([t for t in trades if t["exit"] >= args.split]))
        report[log] = r
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
