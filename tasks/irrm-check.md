# IRRM check

This is the scheduled task: a loop that repeats every 4 minutes until the 1:00pm Pacific close. Its only responsibilities are repetition, determining when a check is warranted, and triggering that check. It is intentionally ignorant of analysis, dashboards and trading. Work unattended.

**Open `tasks/irrm-check-procedure.md` only when a check (or the end-of-day step) is warranted** (section 4).

## 1. Setup (main thread, once per session)

Do these steps in order at the start of every scheduled session. Do not skip one. Setup runs once per session: a loop iteration skips this section.

1. **Start the keep-alive** (section 6).
2. **Wait until T_WARMUP.** T_WARMUP is the market open minus half the loop period: 6:30am − 2 minutes = 6:28:00am Pacific. Do a foreground sleep until T_WARMUP. This sleep is allowed. If T_WARMUP has already passed, do not sleep. After the sleep ends, continue the steps below.
3. **Fix ALIGN** (section 5): today's 06:30:00 in the machine's default time zone (UTC), in epoch seconds.
4. **Start the ticker** (section 5). Do not run a loop yourself: the first tick arrives at the next upcoming tick time, which is the 6:30:00am Pacific open when setup starts by T_WARMUP.
5. **Print the ticker status** once: `Ticker started — task <id>, every 4 min from 06:30 PT`. Write no state for it.
6. **Let the ticker drive every loop.** Never run one without a tick line.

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
| Bash execution that can be monitored and stopped: a long-running command whose each stdout line reaches the main thread as an event, and that the main thread can stop. The ticker needs it (section 5) | yes | In Claude Code, the Monitor tool runs `tasks/irrm-tick.sh` and delivers its lines; TaskStop stops it |
| Keep-alive between loops | yes | A background command (section 6) |
| Sub-agents | no | In Claude Code, the Agent tool. Without it, the session opens `tasks/irrm-check-procedure.md` and performs each warranted check itself. |

Load a tool's schema before calling it (in Claude Code, with ToolSearch).

## 4. When a check is warranted

**Regular hours** are weekdays 6:30am–1:00pm Pacific (America/Los_Angeles). A **check** is the trading work: one pass over every active strategy.
- **A check is warranted** in a loop within regular hours, if the prompt gives a dashboard URL and every required dependency in section 3 is available.
- **The end-of-day step is warranted** in the first loop at or after the 1:00pm close, if today had regular hours and the prompt gives a dashboard URL.

## 5. The ticker and one loop

**Ticker:** `tasks/irrm-tick.sh 240 <ALIGN>` prints `tick HH:MM ZONE` in the machine's default time zone (for example `tick 14:30 UTC`) at ALIGN plus each whole multiple of 240 seconds (4 minutes). ALIGN only sets the grid: Pacific and UTC differ by whole hours, so with ALIGN at 06:30 UTC the ticks fall on minutes 2, 6, … 58 of every hour in both zones, which in Pacific time is 6:30, 6:34, … 12:58, 1:02pm. The script computes the times itself and knows nothing else: not the market, and no state. The first tick is the first upcoming time, so a restart with the same arguments never repeats a tick. It never ends on its own. Keeping it running until the run ends (section 6), and stopping it then, is the main thread's job. It replaces the scheduler's recurring job; do not use the `loop` skill or `CronCreate` for this task.

- **Fix ALIGN** once, in setup (Bash): `date -d 06:30 +%s`. Use the same value for every start and re-arm.
- **Start it:** run `tasks/irrm-tick.sh 240 <ALIGN>` as a long-running command whose output lines each reach the main thread as an event, set to stop 10 seconds after its last tick, and keep its task id so it can be stopped later. In Claude Code: the Monitor tool with `command: "/home/user/irrm/tasks/irrm-tick.sh 240 <ALIGN>"`, `description: "IRRM ticker"` and `timeout_ms` set so the watch expires 10 seconds after its last tick.
- **Set the watch's timeout** each time you start the ticker, so the watch ends 10 seconds after a tick and leaves almost a whole period to re-arm before the next one. Take the latest tick time `t` that fits within the watch's maximum length, and set the timeout to `t + 10 − now`. For example, in Claude Code, where a watch lasts at most 30 minutes, `timeout_ms` is `now=$(date +%s); t=$(( ALIGN + (now + 1790 - ALIGN) / 240 * 240 )); echo $(( (t + 10 - now) * 1000 ))` in Bash, with ALIGN filled in.
- **Re-arm it:** whenever the ticker's watch times out before the run ends (its command is killed and a notice says it expired, just after its last tick), start it again at once with the same command and a newly set timeout, **before** anything else in that turn, including the loop for a tick that arrived in the same turn. A tick time that passes while no ticker is running gets no tick. Keep exactly one ticker running: if more than one is running, stop the newer ones (in Claude Code, TaskStop).
- **A ticker error:** if the ticker ends with an error rather than a timeout, do not try to fix or restart it. Post one message with the error, saying the ticker has stopped and corrective action is needed. Do not end the run or stop the keep-alive; wait for the user.

Each loop has these steps, in order. Each starts only after the one before it finishes.
1. The main thread (the scheduled session) gets the current Pacific time.
2. **Skip a stale tick.** A tick can be handled late, because it waited while a check was still running. If the current time in the tick's time zone (Bash: `date +%H:%M`) is already at least 4 minutes after the tick's time, the tick is stale: a newer tick is already due and waiting. Do nothing more for a stale tick. It is not a loop, and it writes no text.
3. If a check or the end-of-day step is warranted, it starts a sub-agent to perform it. Then, if section 6 says the run ends, it ends the run.

**Starting a sub-agent:** start a fresh general-purpose sub-agent on the Sonnet model, whatever model the session runs, naming both explicitly instead of relying on defaults. Start it in blocking mode, never in the background, so the main thread does nothing else until it finishes and gets its report within the loop's own turn. In Claude Code: the Agent tool with `subagent_type: "general-purpose"`, `model: "sonnet"` and `run_in_background: false`. Give it this prompt:

> Run ONE IRRM check as `tasks/irrm-check-procedure.md` describes. Dashboard artifact: `<url>`. Do not sleep, start background commands or change the loop.

For the end-of-day step, replace "ONE IRRM check" with "the IRRM end-of-day step". For a check, if the previous check's line named a folder of unwritten JSON files, add "Unwritten batch: `<folder>`."

**What comes back:** a check returns ONE line that ends in CONTINUE or END RUN, for example `08:37 PT — no trades, no errors — CONTINUE`. The end-of-day step returns the day's summary, which becomes the final message.

## 6. Keep-alive and ending the run

- **Keep-alive:** if no turn and no background command is running, the cloud container can be shut down, and the ticker dies with it. So keep exactly one long background command running between loops, instead of a sleep in every loop. Start it in setup (section 1, step 1), and start a new one only when the previous one ends (about 3 times a day): a background command labeled "Keep-alive" that sleeps for just under 2 hours. In Claude Code: Bash `sleep 7080` with `run_in_background: true` and `timeout: 7200000` (2 hours, the most a background command may run).
- **The run ends** in the first loop at or after 1:00pm, after the end-of-day step, on a day with no regular hours, or when a check returns END RUN (a market holiday, or 3 consecutive data errors). End it gracefully: stop the ticker and the keep-alive (in Claude Code, TaskStop for each), and post the final message.

## 7. Silence

Every line the main thread writes is re-read at each later loop, so it displays text only:
- **once at setup,** the ticker status line (section 1, step 5).
- **to report an error:** a ticker that could not be started or that failed, a missing dashboard URL or dependency (and why), a sub-agent that fails, or a sub-agent line that reports an error or END RUN (post the reason).
- **in the final message,** which names any missing dependency, including any a check reported.

A loop that goes as planned ends its turn with no text at all: no status line, no summary of the check, no note about the ticker or the keep-alive.

Show every time in Pacific time (PT), including tick times: the ticker prints UTC only because it is internal machinery.
