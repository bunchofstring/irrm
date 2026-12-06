#!/usr/bin/env python3
"""IRRM check engine — command line. Python 3 stdlib + pandas/numpy.

  start [--close HH:MM]          make today's check folder; say which docs to read
  plan  DIR                      list the market-data calls this check needs
  run   DIR [FILE ...] [--fetch-error MSG]
                                 ingest the fetched files, run the check, write the batch

Every command takes --now ISO (default: the system clock) and --repo (default: the
repository that holds this file). Files live under /tmp/irrm/<YYYY-MM-DD>/ (Pacific
date): cache/ holds what does not change during the day; each check gets its own folder.

Exit codes: 0 done (one result line printed), 3 ESCALATE (the engine cannot decide),
4 ESCALATE (engine error). See tasks/irrm-check-procedure.md.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
import traceback
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from irrm.check import run_check                       # noqa: E402
from irrm.clock import Session, hhmm, parse_hhmm, parse_ts, pt_date, to_pt   # noqa: E402
from irrm.data import Cache, parse_market_file         # noqa: E402
from irrm.errors import Escalate                        # noqa: E402
from irrm.plan import format_plan, make_plan            # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.environ.get("IRRM_TMP", "/tmp/irrm")


def _now(a):
    return parse_ts(a.now) if a.now else datetime.now(timezone.utc)


def _meta(d):
    with open(os.path.join(d, "check.json"), encoding="utf-8") as fh:
        return json.load(fh)


def cmd_start(a):
    now = _now(a)
    close = parse_hhmm(a.close) if a.close else None
    day = str(pt_date(now))
    d = os.path.join(a.root, day, to_pt(now).strftime("%H%M%S"))
    for sub in ("docs", "data", "batch"):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    os.makedirs(os.path.join(a.root, day, "cache"), exist_ok=True)
    with open(os.path.join(d, "check.json"), "w", encoding="utf-8") as fh:
        json.dump({"close_min": close, "cache": os.path.join(a.root, day, "cache"), "date": day}, fh)
    print(f"CHECK {d}")
    print(f"NOW {hhmm(now)} PT, Close {a.close or 'missing (13:00 assumed)'}")
    print(f"READ the whole bot collection and the doc days/{day} into {d}/docs (missing day doc is normal)")
    return 0


def cmd_plan(a):
    m = _meta(a.dir)
    now = _now(a)
    ses = Session(now, m["close_min"] or 13 * 60)
    if not ses.in_hours:
        print(f"{hhmm(now)} PT — outside regular hours, no data needed")
        return 0
    calls, err = make_plan(a.repo, os.path.join(a.dir, "docs"), m["cache"], ses, os.path.join(a.dir, "data"),
                           wall=now)
    if err:
        print(err)
        return 3
    m["plan_now"] = now.isoformat()          # run decides on this same time (review finding 1)
    with open(os.path.join(a.dir, "check.json"), "w", encoding="utf-8") as fh:
        json.dump(m, fh)
    print("\n".join(format_plan(calls)) if calls else "NO FETCH: run the engine now")
    return 0


def cmd_run(a):
    m = _meta(a.dir)
    wall = _now(a)
    now = parse_ts(m["plan_now"]) if m.get("plan_now") else wall
    cache = Cache(m["cache"])
    quotes = {}
    files = list(a.files) + sorted(glob.glob(os.path.join(a.dir, "data", "*")))
    seen = set()
    for f in files:
        f = os.path.abspath(f)
        if f in seen or not os.path.isfile(f):
            continue
        seen.add(f)
        parsed = parse_market_file(f)
        quotes.update(parsed["quotes"])
        cache.ingest(parsed, pt_date(now), wall)
    cache.save()
    line, res, manifest = run_check(a.repo, os.path.join(a.dir, "docs"), m["cache"], now, m["close_min"],
                                    quotes=quotes, fetch_error=a.fetch_error,
                                    out_dir=os.path.join(a.dir, "batch"), fresh=a.fresh, wall=wall)
    print(line)
    if manifest:
        print(f"BATCH {manifest}")
    return 0


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--now")
    common.add_argument("--repo", default=REPO)
    common.add_argument("--root", default=ROOT)
    p = argparse.ArgumentParser(prog="irrm_check")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start", parents=[common])
    s.add_argument("--close")
    s = sub.add_parser("plan", parents=[common])
    s.add_argument("dir")
    s = sub.add_parser("run", parents=[common])
    s.add_argument("dir")
    s.add_argument("files", nargs="*")
    s.add_argument("--fetch-error")
    s.add_argument("--fresh", action="store_true", help="allow creating every bot doc (new dashboard)")
    a = p.parse_args(argv)
    label = hhmm(_now(a)) + " PT"
    try:
        return {"start": cmd_start, "plan": cmd_plan, "run": cmd_run}[a.cmd](a)
    except Escalate as e:
        print(f"{label} — ESCALATE: {e}")
        return 3
    except Exception as e:  # noqa: BLE001 - any engine failure escalates
        print(f"{label} — ESCALATE: engine error {type(e).__name__}: {e}")
        where = getattr(a, "dir", None) or a.root
        try:
            with open(os.path.join(where, "engine-error.txt"), "w", encoding="utf-8") as fh:
                traceback.print_exc(file=fh)
        except OSError:
            pass
        return 4


if __name__ == "__main__":
    sys.exit(main())
