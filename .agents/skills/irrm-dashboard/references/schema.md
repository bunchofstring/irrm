# Dashboard database schema

This schema does not name any particular strategy or symbol. "Each active strategy" means each row of the active strategies list. That row gives the strategy's id, symbol, rule set and state doc.

## Versioning

- Keep each doc's `version`, and pass it as `if_version` on every write. Use the new version that each write returns.
- If a write fails on version, re-read the doc and redo the write.
- When creating a doc, pass no `if_version`.

## Collection "bot"

### Doc "check": bot-wide fields
- `updated_at`: ISO UTC time of the last completed check. Used to detect missed checks.
- `consecutive_errors`: the number of data errors in a row. Reset to 0 after a good check.

If the doc is missing, create it with `updated_at` null and `consecutive_errors` 0. While `updated_at` is null, there are no missed checks to log.

### One state doc per active strategy (named in its row)

Common fields:
- `symbol`
- `phase` ("paper")
- `balance`
- `principal` (5.00)
- `realized_pnl`
- `position` (null or an object, see below)
- `check_count`
- `last_sell_time` (ISO, null if none)
- `updated_at` (ISO UTC)

The strategy's rule set may add more fields.

If an active strategy's state doc is missing, create it with:
- the symbol from its row
- phase "paper"
- balance 5.00 and principal 5.00
- realized_pnl 0
- position null
- check_count 0
- last_sell_time null
- each extra field the rule set defines, set to null

### Position object

Common fields:
- `shares`
- `cost_price`
- `cost_basis`
- `entry_time`
- `peak_price`
- `last_bid`

Fields for rule sets that keep stops:
- `stop_price`
- `stop_reason`
- `stops` (every stop level)
- `stop_order: {type: "stop", trigger, placed_at, modified_at}`

The rule set defines its extra position fields, the keys of `stops`, and the values of `stop_reason`.

Definitions:
- cost_price = the per-share price paid (the ask at the paper fill).
- cost_basis = the total dollars spent (shares × cost_price).
- All stop levels are per-share prices derived from cost_price. The highest active level is the resting stop order's trigger.

### Updating a state doc each check

Update:
- check_count
- updated_at
- position, with all stop levels and last_bid
- balance
- realized_pnl
- last_sell_time
- the rule set's extra fields

## Collection "days": each day's logs and summary

Each trading day has one day doc per active strategy, and one summary doc. Dates are Pacific, as YYYY-MM-DD.

| Doc | Doc id | Fields |
|---|---|---|
| A strategy's day doc | `<date>-<strategy id>`, for example `2026-10-19-main` | `{date, strategy, lines: []}` |
| The day's summary doc | `<date>`, for example `2026-10-19` | `{date, summary: ""}` |

- `strategy` is the strategy id. `lines` holds that strategy's per-check lines for the day, and no other strategy's.
- Create any that are missing at each check, with the fields above. Never put log lines in the summary doc: the database refuses a doc over 256 KiB, and one doc cannot hold a full day of every strategy's lines.
- To read a whole day in one call, query the collection for `date` equal to that day.
- **Older days** have no strategy day docs. Their lines are in the `<date>` doc, in a field `lines_<strategy id>` per strategy (just `lines` for the original strategy). Leave those fields as they are, even if today's `<date>` doc has them, and do not copy them.

## Collection "trades": one doc per paper trade

- **Doc id:** `YYYYMMDD-HHMM-<strategy id>-<side>`, for example `20261019-0712-main-buy`.
- **Fields:**
  - `ts` (ISO UTC)
  - `strategy` (the strategy id)
  - `side` ("buy" or "sell")
  - `price`
  - `shares`
  - `amount`
  - `pnl` (sells only)
  - `reason`
  - `gap` (bool)

Trades are kept forever. The dashboard chart and the end-of-day summary build the cumulative P&L record from them.

## One batch per check

Write each check's changes in ONE `batch` call:
- `bot/check`
- every active strategy's state doc
- every active strategy's day doc, with its full updated `lines`
- any trade docs

The dashboard's CSV files and their dataset docs are not part of a check's batch. They change only at the end-of-day step (see `csv.md`).

Pin each existing doc with its `if_version`. Build each doc as a JSON file and send it with `file_path`, so large fields such as a day doc's `lines` are never retyped.
