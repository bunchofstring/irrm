"""Export IRRM's BigQuery market data into LEAN's local data format.

Read-only: it only runs SELECT queries. It writes:

  <data>/equity/usa/minute/<sym>/<yyyymmdd>_trade.zip   1-minute trade bars
  <data>/equity/usa/daily/<sym>.zip                     daily trade bars
  <data>/equity/usa/map_files/<sym>.csv                 identity map file (only if missing)
  <data>/equity/usa/factor_files/<sym>.csv              identity factor file (only if missing)
  <data>/custom/irrm/earnings_dates.csv                 earnings report dates, for custom data

LEAN's equity format: prices are integers in deci-cents (price x 10000), and
minute rows start with milliseconds since midnight New York time (the bar's
START time). IRRM's bars are already split-adjusted, so the algorithms use
DataNormalizationMode.RAW and the factor files are identity (all 1s).

minute_bars has no volume column, so minute volume is written as 0.

Usage (needs `pip install google-cloud-bigquery` and
`gcloud auth application-default login`):

  python export_bigquery_to_lean.py --data ./data --symbols AMZN QQQ \
      --start 2024-11-01 --end 2026-11-30
"""

import argparse
import csv
import io
import os
import zipfile
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo

PROJECT = "irrm-515119"
DATASET = "irrm_market_data"
NY = ZoneInfo("America/New_York")


def px(value: float) -> int:
    """Price in LEAN deci-cents."""
    return int(round(value * 10000))


def write_zip(path: str, inner_name: str, lines: list[str]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(inner_name, "\n".join(lines) + "\n")


def write_minute(data_dir: str, symbol: str, rows) -> int:
    """rows: iterable of (ts_utc: datetime, open, high, low, close). Returns days written."""
    sym = symbol.lower()
    by_day = defaultdict(list)
    for ts, o, h, l, c in rows:
        local = ts.astimezone(NY)
        ms = (local.hour * 3600 + local.minute * 60 + local.second) * 1000
        by_day[local.strftime("%Y%m%d")].append((ms, o, h, l, c))
    for day, bars in by_day.items():
        bars.sort()
        lines = [f"{ms},{px(o)},{px(h)},{px(l)},{px(c)},0" for ms, o, h, l, c in bars]
        write_zip(
            os.path.join(data_dir, "equity", "usa", "minute", sym, f"{day}_trade.zip"),
            f"{day}_{sym}_minute_trade.csv",
            lines,
        )
    return len(by_day)


def write_daily(data_dir: str, symbol: str, rows) -> int:
    """rows: iterable of (date, open, high, low, close, volume)."""
    sym = symbol.lower()
    lines = [
        f"{d.strftime('%Y%m%d')} 00:00,{px(o)},{px(h)},{px(l)},{px(c)},{int(v or 0)}"
        for d, o, h, l, c, v in sorted(rows)
    ]
    write_zip(os.path.join(data_dir, "equity", "usa", "daily", f"{sym}.zip"), f"{sym}.csv", lines)
    return len(lines)


def write_identity_map_and_factor(data_dir: str, symbol: str) -> None:
    sym = symbol.lower()
    base = os.path.join(data_dir, "equity", "usa")
    files = {
        os.path.join(base, "map_files", f"{sym}.csv"): f"19980102,{sym}\n20501231,{sym}\n",
        os.path.join(base, "factor_files", f"{sym}.csv"): "19980102,1,1,1\n20501231,1,1,0\n",
    }
    for path, text in files.items():
        if os.path.exists(path):
            continue  # keep LEAN's real file if the data folder already has one
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)


def write_earnings(data_dir: str, rows) -> int:
    """rows: iterable of (symbol, report_date: date, report_time: str)."""
    path = os.path.join(data_dir, "custom", "irrm", "earnings_dates.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    n = 0
    for sym, d, when in sorted(rows):
        w.writerow([d.strftime("%Y%m%d"), sym, when or ""])
        n += 1
    with open(path, "w") as f:
        f.write(buf.getvalue())
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", required=True, help="LEAN data folder (the one with equity/, market-hours/ ...)")
    ap.add_argument("--symbols", nargs="+", default=["AMZN", "QQQ"])
    ap.add_argument("--start", type=date.fromisoformat, required=True)
    ap.add_argument("--end", type=date.fromisoformat, required=True)
    ap.add_argument("--project", default=PROJECT)
    args = ap.parse_args()

    from google.cloud import bigquery  # imported here so the writers can be tested without it

    client = bigquery.Client(project=args.project)
    t = f"`{args.project}.{DATASET}"

    for symbol in args.symbols:
        params = [
            bigquery.ScalarQueryParameter("sym", "STRING", symbol),
            bigquery.ScalarQueryParameter("start", "DATE", args.start),
            bigquery.ScalarQueryParameter("end", "DATE", args.end),
        ]
        cfg = bigquery.QueryJobConfig(query_parameters=params)

        # One row per bar even if two sources supplied the same minute.
        minute_sql = f"""
            SELECT ts, open, high, low, close FROM {t}.minute_bars`
            WHERE symbol = @sym
              AND DATE(ts, 'America/New_York') BETWEEN @start AND @end
            QUALIFY ROW_NUMBER() OVER (PARTITION BY ts ORDER BY source) = 1
            ORDER BY ts"""
        rows = ((r.ts, r.open, r.high, r.low, r.close) for r in client.query(minute_sql, job_config=cfg).result())
        print(symbol, "minute days:", write_minute(args.data, symbol, rows))

        # Daily bars: all history, so indicators such as RSI2 can warm up.
        daily_sql = f"""
            SELECT date, open, high, low, close, volume FROM {t}.daily_bars`
            WHERE symbol = @sym AND date <= @end
            QUALIFY ROW_NUMBER() OVER (PARTITION BY date ORDER BY source) = 1"""
        rows = [(r.date, r.open, r.high, r.low, r.close, r.volume) for r in client.query(daily_sql, job_config=cfg).result()]
        print(symbol, "daily bars:", write_daily(args.data, symbol, rows))

        write_identity_map_and_factor(args.data, symbol)

    earn_sql = f"SELECT symbol, report_date, report_time FROM {t}.earnings_dates` ORDER BY report_date"
    rows = [(r.symbol, r.report_date, r.report_time) for r in client.query(earn_sql).result()]
    print("earnings dates:", write_earnings(args.data, rows))


if __name__ == "__main__":
    main()
