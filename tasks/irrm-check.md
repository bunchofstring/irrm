# IRRM check

This is the scheduled task: a loop that repeats every 4 minutes until the close (1:00pm Pacific, or 10:00am on an early-close day). Its only responsibilities are repetition, determining when a check is warranted, and triggering that check. It is intentionally ignorant of analysis, dashboards and trading. Work unattended.

**Open `tasks/irrm-check-procedure.md` only when a check (or the end-of-day step) is warranted** (section 4).

## 1. Setup (main thread, once per session)

The session starts before the open, or late (after the open, up to the close). Never wait for the open: the loop fires before it and does nothing. Do these steps in order. Do not skip one. A loop iteration skips this section.

1. **Decide whether today is a trading day.** Read `tasks/market-calendar.md` and apply its rules to today's Pacific date. If today is not a trading day, post one line (`Market closed today — <reason>. No check.`) and end the run now: no keep-alive, no loop. Otherwise note today's `Close` (`HH:MM PT`).
2. **Start the keep-alive** (section 6).
3. **Start the loop** (section 5). Its first iteration runs at once, so a session that starts late is checked immediately.
4. **Confirm the loop.** Expect exactly one loop job.
   - If there is none, start the loop once more and confirm again.
   - If there is still none, post an error line that says the loop could not be started, and end the run (section 6).
   - If there is more than one, delete the newer duplicates and keep the oldest.
5. **Print the loop status** once: `Loop started — job <id>, cron <cron>, Close <HH:MM> PT, next run <time>`. Omit the next run if it is not known. Write no state for it. Later loops read `Close` from this line instead of reopening the calendar.
6. **Let the loop fire the rest of the iterations.** Any wait is the loop's own timing; never run a foreground sleep.

## 2. Inputs

The dashboard artifact URL is given in the scheduled task's prompt as `Dashboard artifact: <url>`. If the prompt gives no URL, or gives `<TBD>`, display these setup instructions at the start of the run and repeat them in the final message:

> **IRRM needs a dashboard.** No dashboard artifact URL was given, so no trades were checked or recorded.
> 1. In an interactive session in this repository, ask the agent to set up the IRRM dashboard (skill `irrm-dashboard`).
> 2. Copy the new dashboard artifact's URL.
> 3. Edit this scheduled task's prompt and replace `<TBD>` after `Dashboard artifact:` with that URL. A human must approve this change.

## 3. Dependencies

Before the first loop, confirm that each dependency below is available. The check confirms its own dependencies each time it runs.

| Need | Required | Suggested connector or tool |
|---|---|---|
| Clock in Pacific time | yes | Bash: `TZ=America/Los_Angeles date` |
| Market calendar | yes | `tasks/market-calendar.md` |
| Recurring loop that can be started, listed and deleted | yes | In Claude Code, the `loop` skill, `CronList` and `CronDelete` (section 5) |
| Keep-alive between loops | yes | A background command (section 6) |
| Sub-agents | no | In Claude Code, the Agent tool. Without it, the session opens `tasks/irrm-check-procedure.md` and performs each warranted check itself. |

Load a tool's schema before calling it (in Claude Code, with ToolSearch).

## 4. When a check is warranted

**Regular hours** are trading days (section 1, step 1) from 6:30am Pacific (America/Los_Angeles) to `Close`. A **check** is the trading work: one pass over every active strategy.
- **A check is warranted** in a loop within regular hours, if the prompt gives a dashboard URL and every required dependency in section 3 is available.
- **The end-of-day step is warranted** in the first loop at or after `Close`, if today had regular hours and the prompt gives a dashboard URL. A late session that starts after `Close` runs it once, in its first loop.
- Before the open, and after the end-of-day step, a loop does nothing.

## 5. One loop

**Loop:** a recurring job, for this session only, that fires every 4 minutes on minutes 2-58 of each hour with the prompt `run one IRRM loop`. Setup (section 1) starts it, runs its first iteration immediately and confirms it. The loop fires the rest, including outside regular hours and after an error, until the run ends (section 6). In Claude Code, start it with the `loop` skill through the Skill tool, with `args: "4m on minutes 2-58 run one IRRM loop"` (the slash command `/loop 4m on minutes 2-58 run one IRRM loop`).
- **Confirm it:** list the session's recurring jobs and keep those whose prompt contains `run one IRRM loop`, ignoring case.
- **Delete it as needed:** remove a job by its id. In Claude Code: `CronDelete`.

Each loop has two steps. The second starts only after the first finishes.
1. The main thread (the scheduled session) gets the current Pacific time, with one short command (`TZ=America/Los_Angeles date +%H:%M`).
2. If a check or the end-of-day step is warranted, it starts a sub-agent to perform it. Then, if section 6 says the run ends, it ends the run.

**Overlap and lateness:** the sub-agent is blocking, so loops never overlap, and a slow check (over 4 minutes) simply delays the next fire. Never start a second sub-agent while one is running. If a loop fires late or several fires were missed, run one check now and do not catch up. Missed checks are the procedure's concern, not the loop's.

**Starting a sub-agent:** start a fresh general-purpose sub-agent, naming the type and model explicitly instead of relying on defaults. Start it in blocking mode, never in the background, so the main thread does nothing else until it finishes and gets its report within the loop's own turn. In Claude Code: the Agent tool with `subagent_type: "general-purpose"`, `run_in_background: false` and the model below. Give it this prompt:

> Run ONE IRRM check as `tasks/irrm-check-procedure.md` describes. Dashboard artifact: `<url>`. Close: `<HH:MM> PT`. Do not sleep, start background commands or change the loop.

For a check, if the previous check's line named a folder of unwritten JSON files, add "Unwritten batch: `<folder>`."

**Which model:**
- **A routine check** runs on the small model (in Claude Code, `model: "haiku"`). The check engine does the trading arithmetic, so the sub-agent only fetches data, runs the engine and writes the batch.
- **An escalated check:** if the line that comes back contains `ESCALATE`, start ONE more sub-agent for the same check, in the same loop, on the larger model (in Claude Code, `model: "sonnet"`), and add "Escalated: `<reason from the line>`." to its prompt. Never escalate the same check twice. If the escalated check also fails, post the reason and let the next loop try again.
- **The end-of-day step** runs on the larger model. Replace "ONE IRRM check" with "the IRRM end-of-day step".

**What comes back:** a check returns ONE line that ends in CONTINUE or END RUN, or that contains ESCALATE, for example `08:37 PT — no trades, no errors — CONTINUE`. The end-of-day step returns the day's summary, which becomes the final message.

## 6. Keep-alive and ending the run

- **Keep-alive:** if no turn and no background command is running, the cloud container can be shut down, and the loop dies with it. So keep exactly one long background command running between loops, instead of a sleep in every loop. Start it in setup (section 1, step 2), and start a new one only when the previous one ends (about 3 times a day): a background command labeled "Keep-alive" that sleeps for just under 2 hours. In Claude Code: Bash `sleep 7080` with `run_in_background: true` and `timeout: 7200000` (2 hours, the most a background command may run).
- **The run ends** only in one of these cases: today is not a trading day (setup), a check returns END RUN for a market holiday, or the end-of-day step has returned its summary. The run never ends before the end-of-day step on a trading day: if a check returns END RUN for 3 consecutive data errors, post the reason and stop starting checks until the end-of-day window (`Close` minus 10 minutes). In that window, start a check in every loop again, so open positions can still be liquidated if data has come back. Then run the end-of-day step in the first loop at or after `Close`. A position that still could not be sold is handled by the missed-liquidation rule at the next open. End gracefully: delete the loop, stop the keep-alive (in Claude Code, TaskStop), and post the final message.

## 7. Silence

Every line the main thread writes is re-read at each later loop, so it displays text only:
- **once at setup,** the loop status line (section 1, step 5), or the one-line "market closed" message (step 1).
- **to report an error:** a loop that could not be started, a missing dashboard URL or dependency (and why), a sub-agent that fails, or a sub-agent line that reports an error or END RUN (post the reason).
- **in the final message,** which names any missing dependency, including any a check reported.

A loop that goes as planned ends its turn with no text at all: no status line, no summary of the check, no note about the keep-alive. Before the open, a loop only reads the time and ends its turn. Keep tool calls minimal too (the time command, then the sub-agent), because they also stay in the context for the whole day.
