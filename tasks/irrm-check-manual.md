# IRRM check — manual (escalated) procedure

The sub-agent opens this file only when its prompt says `Escalated: <reason>`: the check engine could not decide, so the larger model runs this one check by hand under the full markdown rules. `tasks/irrm-check-procedure.md` still applies: its inputs, guardrails (section 2) and end of day. Before anything else:
1. If the prompt also names an unwritten batch, write that batch first, as `tasks/irrm-check-procedure.md` section 4, step 6 describes.
2. If it is now at or after `Close` (or before 6:30am Pacific), do nothing else: return `HH:MM PT — after Close, no action — CONTINUE`.
3. Read the escalation reason and deal with its cause.

## 1. Dependencies and sources

| Need | Required | Suggested connector or tool | Skill |
|---|---|---|---|
| Active strategies and symbols | yes | `strategy/ACTIVE.md` | — |
| Market data: quotes and 1- and 5-minute bars for each active symbol | yes | Any read-only market-data connector (read tools only) | — |
| Dashboard database | yes | The ArtifactData tool, plus the dashboard URL from the prompt | `.agents/skills/irrm-dashboard/` |
| Clock in Pacific time | yes | Bash: `TZ=America/Los_Angeles date` | — |
| Indicators | yes | A read-only tool that supplies them, or Python on fetched bars | `.agents/skills/irrm-indicators/` |
| Strategy rules | yes | The rule set file named in each row of `strategy/ACTIVE.md` | — |
| Earnings report dates with timing (before the open / after the close) and confirmation, including the most recent past report, for rule sets that use them | no: such a rule set says what to do without them. Only a company-confirmed (verified) date counts | Any read-only earnings source, for example Robinhood earnings results | — |
| Paper fills, stops and liquidation | yes | — | `.agents/skills/irrm-paper-trading/` |

The escalated check's folder (`/tmp/irrm/<date>/<time>/`, named in the reason) and the day cache (`/tmp/irrm/<date>/cache/`) hold the docs and bars already fetched. You may use them as data. Decide by the markdown rules, not by the engine's code.

## 2. Times

**Regular hours** are 6:30am Pacific to `Close` (13:00, or 10:00 on an early close). The **end-of-day window** is Close − 10 minutes to Close (12:50–13:00 on a regular day): end-of-day liquidation happens there, and no strategy opens a position from its start. No trade, quote or bar stamped after Close may be used or recorded; bid/ask that update after Close are extended-hours prices and count as stale. A rule set that mentions half days uses this same Close.

## 3. One check

Work on files, not on text in the conversation: read docs to JSON files (ArtifactData's `out_dir`), compute in Python, and send the write batch from JSON files (`file_path`).

1. **Read state.** Read `bot/check`, each active strategy's state doc and today's day doc, as `irrm-dashboard` describes. Create any doc that is missing. If a state doc's symbol differs from its row, follow `schema.md` (switch when flat; otherwise sell at the old symbol's bid first, and buy nothing that check).
2. **Fetch data once**, per active symbol, from read-only tools: the current quote (bid, ask, last price and timestamps); the 5-minute regular-hours bars the rule sets read, from the first bar of the 6th session before today (`irrm-indicators`); 1-minute regular-hours bars since `stop_order.modified_at` while a position has a stop; for rule sets with daily indicators, official daily bars (at least 260 sessions) and today's 1-minute bars; for rule sets with earnings days, the report dates; on a reaction day, the opening-range 5-minute bars (`earnings-day-purchase.md`). Skip a symbol whose strategies cannot act at this check (no position, outside every window, not a reaction day). If data is missing, stale or contradictory, apply guardrail 6.
3. **Market holiday.** If it is 6:45am or later and no active symbol's quote has a trade timestamp from today, log "MARKET CLOSED (holiday) — no action" in every active strategy's log field, write it, and return that line with END RUN.
4. **Missed checks.** Only within today: if `bot/check.updated_at` is from today and more than 6 minutes old, log "MISSED CHECKS from HH:MM to HH:MM PT" in every log field. If it is from an earlier day, count from 06:30 PT. If it is null, log nothing. Resting stop orders still fill at the right prices for the gap.
5. **Get indicators** per symbol, as `irrm-indicators` describes, on the latest completed bar and price. Every strategy on a symbol uses the same values.
6. **Run each active strategy** under its rule set, independently, in this order:
   1. Sell any position held overnight because end-of-day liquidation was missed.
   2. Run the resting stop fill test.
   3. Apply any other exit in the rule set's SELL rule.
   4. In the end-of-day window, apply end-of-day liquidation if the rule set uses it.
   5. Recompute stop levels and raise the stop order's trigger.
   6. Apply the BUY rule. No new positions in the end-of-day window.

   `irrm-paper-trading` has the fill, stop and liquidation mechanics.
7. **Log** one line per active strategy (section 4).
8. **Write** `bot/check` (`updated_at`, `consecutive_errors`), every state doc with its `value` updated, the day doc's full updated log fields and any trade docs in ONE batch, as `irrm-dashboard` describes.
9. **Return** ONE line: the check's time, any trades (strategy, side, shares, price), any error, and CONTINUE or END RUN with the reason (market holiday, or 3 consecutive data errors). If the escalation cause still blocks a decision, take NO ACTION for all strategies, log why and say so in the line.

## 4. Per-check lines

Log every check, one line per active strategy, including when it takes no action:

`[HH:MM PT] SYMBOL bid/ask $x.xx/$x.xx | MACD 0.0000 / Sig 0.0000 / Hist ±0.0000 | Pos: none OR n sh @ $cost, peak $p, stop $s (reason) | Bal $x.xx, Value $x.xx (P&L ±$x.xx) | ACTION: BUY / SELL / NO ACTION — one-sentence reason`

- A rule set may add fields to this line. Its file says where. A symbol without 5-minute rule sets shows `MACD n/a (not used)`.
- On a BUY or SELL, append a second line to that strategy's log field. It explains which signal or stop triggered, and gives the trade's P&L.

## 5. Errors

- **Failed MCP or API call:** retry once. If it still fails, log the error message and increment `consecutive_errors` in `bot/check`. Reset it to 0 after a good check. Guardrail 6 also counts as a data error.
- **3 consecutive data errors:** log it, write the state, and return END RUN with a short message saying the bot stopped and why.
- **Failed ArtifactData write:** re-read and retry once. If it still fails, log the issue, keep the batch's JSON files on disk, and put their folder in the returned line. The loop passes that folder to the next check's sub-agent as `Unwritten batch: <folder>`.
