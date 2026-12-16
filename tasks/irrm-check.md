# IRRM check

This is the scheduled task: a loop that runs at exact 4-minute ticks, indefinitely. A bash ticker (`tasks/irrm-tick.sh`) times the loops. The task's only responsibilities are repetition, determining when a check is warranted, and triggering that check. It is intentionally ignorant of analysis, dashboards and trading. Work unattended.

**Open `tasks/irrm-check-procedure.md` only when a check (or the end-of-day step) is warranted** (section 4).

## 1. Setup (main thread, once per session)

Do these steps in order at the start of every scheduled session. Do not skip one. Setup runs once per session: a loop skips this section.

1. **Start the keep-alive** (section 6).
2. **Wait until the market opens.** Do a foreground sleep until market open. This sleep is allowed. After the sleep ends, continue the steps below.
3. **Fix T0** once: today's 6:30:00am Pacific as epoch seconds (Bash: `TZ=America/Los_Angeles date -d 06:30 +%s`). Use this same value for the whole session, every later day included.
4. **Start the ticker** (section 5). Do not run a loop yourself. A tick time that has passed in the last 4 minutes is sent at once: normally the 6:30:00am tick, just after the open. Otherwise the first tick arrives at the next tick time.
5. **Print the ticker status** once: `Ticker started — task <id>, every 4 min from 06:30 PT`. Write no state for it.
6. **Let the ticker drive every loop.** Never run one without a tick line.

## 2. Inputs

The dashboard artifact URL is given in the scheduled task's prompt as `Dashboard artifact: <url>`. If the prompt gives no URL, or gives `<TBD>`, display these setup instructions at the start of the run and repeat them once a day, in the first loop at or after the 1:00pm close:

> **IRRM needs a dashboard.** No dashboard artifact URL was given, so no trades were checked or recorded.
> 1. In an interactive session in this repository, ask the agent to set up the IRRM dashboard (skill `irrm-dashboard`).
> 2. Copy the new dashboard artifact's URL.
> 3. Edit this scheduled task's prompt and replace `<TBD>` after `Dashboard artifact:` with that URL. A human must approve this change.

## 3. Dependencies

Before the first loop, confirm that each dependency below is available. The check confirms its own dependencies each time it runs.

| Need | Required | Suggested connector or tool |
|---|---|---|
| Clock in Pacific time | yes | Bash: `TZ=America/Los_Angeles date` |
| Bash execution that can be monitored and stopped: a long-running command whose each stdout line reaches the main thread as an event, and that the main thread can stop. The ticker needs it (section 5) | yes | In Claude Code, the Monitor tool runs `tasks/irrm-tick.sh` and delivers its lines; TaskStop stops it |
| Keep-alive between loops | yes | A background command (section 6) |
| Sub-agents | no | In Claude Code, the Agent tool. Without it, the session opens `tasks/irrm-check-procedure.md` and performs each warranted check itself. |

Load a tool's schema before calling it (in Claude Code, with ToolSearch).

## 4. When a check is warranted

**Regular hours** are weekdays 6:30am–1:00pm Pacific (America/Los_Angeles). A **check** is the trading work: one pass over every active strategy.
- **A check is warranted** in a loop within regular hours, if the prompt gives a dashboard URL and every required dependency in section 3 is available.
- **The end-of-day step is warranted** in the first loop at or after the 1:00pm close, if today had regular hours and the prompt gives a dashboard URL. It runs at most once a day.
- **After a check returns END RUN** (a market holiday, or 3 consecutive data errors), no further check is warranted that day. The end-of-day step is still warranted if today had regular hours. Checks resume on the next day with regular hours.

Outside these cases a loop does nothing. Nights, weekends and holidays are ordinary loops in which nothing is warranted.

## 5. The ticker and one loop

**Ticker:** `tasks/irrm-tick.sh` prints one line at the exact time of each loop: T0 (6:30:00am Pacific on the first day) plus a whole multiple of 4 minutes, around the clock: … 6:30:00, 6:34:00, … 12:58:00, 1:02:00pm, 1:06:00pm, … Every tick time is computed from T0, never from the previous tick, so there is no drift and no jitter. Because an hour and a day are whole multiples of 4 minutes, the ticks stay on the same clock times every day, across daylight-saving changes too. The ticker and the loop never stop on their own: keep the ticks going for as long as the session runs. It replaces the scheduler's recurring job; do not use the `loop` skill or `CronCreate` for this task.

The script only emits ticks. It knows nothing about the market, keeps no state and never ends on its own. Keeping it running is the main thread's job.

- **Start it:** in Claude Code, the Monitor tool with `command: "/home/user/irrm/tasks/irrm-tick.sh --t0 <T0> --every 240 --after $(( $(date +%s) - 240 ))"` (T0 from setup, section 1 step 3), `description: "IRRM ticker"` and `timeout_ms: 1800000`. Keep its task id.
- **Re-arm it:** the main thread keeps the ticker running. Whenever the ticker's task ends, for any reason, start it again at once, **before** anything else in that turn, including the loop for a tick that arrived in the same turn. The usual reason is the watch's time limit: a Monitor watch lasts at most 30 minutes, after which its command is killed and a notice says it ended or expired. Restart it with the same `--t0` and `--every`, plus `--after <time>`, where `<time>` is the time from the last tick line received. The grid stays the same, and no tick is repeated. Every tick that fell due while no ticker was running is emitted at once, in order; the stale-tick step (below) decides which of them to skip. If you no longer know the last tick's time, use `--after $(( $(date +%s) - 240 ))`, as at the first start. Keep exactly one ticker running: if more than one is running, stop the newer ones with TaskStop.

**What the ticker prints:**
- `tick <n> <time>`: a loop is due at `<time>`, in epoch seconds. Run one loop (below).
- The ticker's task ending with exit code 2: the command was wrong, and the error message is in the task's output. Post the error once, fix the command, and start the ticker again. The watch's own expiry is not an error: just re-arm (above).

Each loop has these steps, in order. Each starts only after the one before it finishes.
1. The main thread (the scheduled session) gets the current Pacific time.
2. **Skip a stale tick.** A tick can be handled late: it waited while a check was still running, or the ticker sent it at once on a restart. If the current epoch time (Bash: `date +%s`) is already at least the tick's time plus 240, the tick is stale: a newer tick is already due and waiting. Do nothing more for a stale tick. It is not a loop, and it writes no text.
3. If a check or the end-of-day step is warranted, it starts a sub-agent to perform it.

**Starting a sub-agent:** start a fresh general-purpose sub-agent on the Sonnet model, whatever model the session runs, naming both explicitly instead of relying on defaults. Start it in blocking mode, never in the background, so the main thread does nothing else until it finishes and gets its report within the loop's own turn. In Claude Code: the Agent tool with `subagent_type: "general-purpose"`, `model: "sonnet"` and `run_in_background: false`. Give it this prompt:

> Run ONE IRRM check as `tasks/irrm-check-procedure.md` describes. Dashboard artifact: `<url>`. Do not sleep, start background commands or change the loop.

For the end-of-day step, replace "ONE IRRM check" with "the IRRM end-of-day step". For a check, if the previous check's line named a folder of unwritten JSON files, add "Unwritten batch: `<folder>`."

**What comes back:** a check returns ONE line that ends in CONTINUE or END RUN, for example `08:37 PT — no trades, no errors — CONTINUE`. END RUN stops checks for the rest of that day only (section 4); the ticker keeps going. The end-of-day step returns the day's summary, which the main thread posts.

## 6. Keep-alive

- **Keep-alive:** if no turn and no background command is running, the cloud container can be shut down, and the ticker dies with it. So keep exactly one long background command running between loops, instead of a sleep in every loop. Start it in setup (section 1, step 1), and start a new one whenever the previous one ends (about 12 times a day): a background command labeled "Keep-alive" that sleeps for just under 2 hours. In Claude Code: Bash `sleep 7080` with `run_in_background: true` and `timeout: 7200000` (2 hours, the most a background command may run).

## 7. Silence

Every line the main thread writes is re-read at each later loop, so it displays text only:
- **once at setup,** the ticker status line (section 1, step 5).
- **to report an error:** a ticker that could not be started or that failed, a missing dashboard URL or dependency (and why), a sub-agent that fails, or a sub-agent line that reports an error or END RUN (post the reason).
- **in the end-of-day summary,** which names any missing dependency, including any a check reported.

A loop that goes as planned ends its turn with no text at all: no status line, no summary of the check, no note about the ticker or the keep-alive.
