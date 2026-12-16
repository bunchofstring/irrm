# IRRM check

This is the scheduled task: a loop that runs at exact 4-minute ticks until the 1:00pm Pacific close. A bash ticker (`tasks/irrm-tick.sh`) times the loops. The task's only responsibilities are repetition, determining when a check is warranted, and triggering that check. It is intentionally ignorant of analysis, dashboards and trading. Work unattended.

**Open `tasks/irrm-check-procedure.md` only when a check (or the end-of-day step) is warranted** (section 4).

## 1. Setup (main thread, once per session)

Do these steps in order at the start of every scheduled session. Do not skip one. Setup runs once per session: a loop skips this section.

1. **Start the keep-alive** (section 6).
2. **Start the ticker** (section 5). Do not wait for the open and do not run a loop yourself: the ticker's first line arrives at exactly 6:30:00am Pacific, or at the next tick time if the session starts later.
3. **Print the ticker status** once: `Ticker started — task <id>, every 4 min from 06:30 PT`. Write no state for it.
4. **Let the ticker drive every loop.** Never run one without a tick line.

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
| Ticker: a background command whose stdout lines reach the main thread as events, and that can be stopped | yes | `tasks/irrm-tick.sh`, run by the Monitor tool; stop it with TaskStop (section 5) |
| Keep-alive between loops | yes | A background command (section 6) |
| Sub-agents | no | In Claude Code, the Agent tool. Without it, the session opens `tasks/irrm-check-procedure.md` and performs each warranted check itself. |

Load a tool's schema before calling it (in Claude Code, with ToolSearch).

## 4. When a check is warranted

**Regular hours** are weekdays 6:30am–1:00pm Pacific (America/Los_Angeles). A **check** is the trading work: one pass over every active strategy.
- **A check is warranted** in a loop within regular hours, if the prompt gives a dashboard URL and every required dependency in section 3 is available.
- **The end-of-day step is warranted** in the first loop at or after the 1:00pm close, if today had regular hours and the prompt gives a dashboard URL.

## 5. The ticker and one loop

**Ticker:** `tasks/irrm-tick.sh` prints one line at the exact time of each loop: 6:30:00am Pacific (T0) plus a whole multiple of 4 minutes, so 6:30:00, 6:34:00, … 12:58:00, 1:02:00pm. Every tick time is computed from T0, never from the previous tick, so there is no drift and no jitter. The ticker has no end of its own: it keeps ticking until the run ends (section 6). It replaces the scheduler's recurring job; do not use the `loop` skill or `CronCreate` for this task.

- **Start it:** in Claude Code, the Monitor tool with `command: "/home/user/irrm/tasks/irrm-tick.sh"`, `description: "IRRM ticker"` and `timeout_ms: 1800000`. The defaults are T0 06:30 Pacific today, every 240 seconds. Keep its task id.
- **Re-arm it:** a watch lasts at most 30 minutes, so the script ends itself after about 28 minutes. Its last tick line ends in `last`, or, if no tick fell in that time, it prints `rearm`. Then start it again with the same command, **before** anything else in that turn, including the loop for a `last` tick. Also start it again if its task ends or expires any other way. Start it with exactly the same command every time: it remembers the last tick it emitted, so a restart keeps the same 4-minute grid and never repeats a tick. Keep exactly one ticker running.
- **Stop it:** TaskStop with its task id.

**What the ticker prints:**
- `tick <n> <time>`, optionally followed by `late=<s>s` and `last`: a loop is due. Run one loop (below). A tick that arrives while a loop is still running waits for it to finish; then run its loop.
- `rearm`: start the ticker again (above). No loop.
- `missed <first>-<last>`: ticks were skipped while no ticker was running, for example because a check outlasted the watch. Post this line as an error. No loop for the skipped ticks.
- The ticker's task ending with a non-zero exit code: post the error, then start it again once. If it fails again, end the run (section 6).

Each loop has two steps. The second starts only after the first finishes.
1. The main thread (the scheduled session) gets the current Pacific time (Bash: `TZ=America/Los_Angeles date +'%H:%M:%S PT'`) and prints it as one line, for example `08:34:00 PT`.
2. If a check or the end-of-day step is warranted, it starts a sub-agent to perform it. Then, if section 6 says the run ends, it ends the run.

**Starting a sub-agent:** start a fresh general-purpose sub-agent on the Sonnet model, whatever model the session runs, naming both explicitly instead of relying on defaults. Start it in blocking mode, never in the background, so the main thread does nothing else until it finishes and gets its report within the loop's own turn. In Claude Code: the Agent tool with `subagent_type: "general-purpose"`, `model: "sonnet"` and `run_in_background: false`. Give it this prompt:

> Run ONE IRRM check as `tasks/irrm-check-procedure.md` describes. Dashboard artifact: `<url>`. Do not sleep, start background commands or change the loop.

For the end-of-day step, replace "ONE IRRM check" with "the IRRM end-of-day step". For a check, if the previous check's line named a folder of unwritten JSON files, add "Unwritten batch: `<folder>`."

**What comes back:** a check returns ONE line that ends in CONTINUE or END RUN, for example `08:37 PT — no trades, no errors — CONTINUE`. The end-of-day step returns the day's summary, which becomes the final message.

## 6. Keep-alive and ending the run

- **Keep-alive:** if no turn and no background command is running, the cloud container can be shut down, and the ticker dies with it. So keep exactly one long background command running between loops, instead of a sleep in every loop. Start it in setup (section 1, step 1), and start a new one only when the previous one ends (about 3 times a day): a background command labeled "Keep-alive" that sleeps for just under 2 hours. In Claude Code: Bash `sleep 7080` with `run_in_background: true` and `timeout: 7200000` (2 hours, the most a background command may run).
- **The run ends** in the first loop at or after 1:00pm, on a day with no regular hours, or when a check returns END RUN (a market holiday, or 3 consecutive data errors). End it gracefully: stop the ticker and the keep-alive (in Claude Code, TaskStop for each), and post the final message.

## 7. Silence

Every line the main thread writes is re-read at each later loop, so it displays text only:
- **once at setup,** the ticker status line (section 1, step 3).
- **once per tick,** the current time (section 5, loop step 1).
- **to report an error:** a ticker that could not be started or that failed, missed ticks, a missing dashboard URL or dependency (and why), a sub-agent that fails, or a sub-agent line that reports an error or END RUN (post the reason).
- **in the final message,** which names any missing dependency, including any a check reported.

Apart from the time line, a loop that goes as planned ends its turn with no text at all: no summary of the check, no note about the ticker or the keep-alive.
